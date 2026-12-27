from flask import render_template, request, session, redirect, url_for, jsonify, flash
from app.blueprints.examination import examination_bp, permission_required
from app.models.examination import ExaminationModel
from app.models.academics import InfrastructureModel
from app.db import DB
from app.utils import clean_json_data
from .student_marks_entry_coe import _get_coe_colleges, _get_coe_degrees, _get_coe_branches


def _load_ug_mba_student_lists(filters):
    """Fetch unlocked (Student List) and locked (Locked Student) grids for UG/MBA matching live SMS_ExamMarksProcess_Lock.aspx."""
    students = []
    locked_students = []
    if not all([filters['college_id'], filters['session_id'], filters['degree_id'], filters['class_id'], filters['year_id']]):
        return students, locked_students

    exam_type = str(filters.get('exam_type') or '1')
    extra_filter = ""
    if exam_type == '2':
        extra_filter = " AND ISNULL(A.IsRe_Evaluation, 0) = 1"
    elif exam_type == '3':
        extra_filter = " AND ISNULL(A.IsRevised, 0) = 1"

    params = [
        filters['college_id'], filters['session_id'], filters['degree_id'],
        filters['class_id'], filters['year_id'],
    ]

    cfg_clause = ""
    if filters.get('exam_config_id'):
        cfg_clause = " AND A.fk_exconfigid = ?"
        params.append(filters['exam_config_id'])

    branch_clause = ""
    if filters.get('branch_id'):
        branch_clause = " AND S.fk_branchid = ?"
        params.append(filters['branch_id'])

    query = f"""
        SELECT S.pk_sid,
               LTRIM(RTRIM(ISNULL(S.fullname, ''))) AS fullname,
               LTRIM(RTRIM(ISNULL(S.enrollmentno, ''))) AS enrollmentno,
               LTRIM(RTRIM(ISNULL(S.AdmissionNo, ''))) AS AdmissionNo,
               RND.RollNumber,
               MAX(COALESCE(CLD.DateTime, CLD.feeddate)) AS last_proc_dt,
               MAX(CASE WHEN ISNULL(CLD.isStudentProcessLocked, 0) = 1 THEN 1 ELSE 0 END) AS is_locked,
               SUM(CASE WHEN CLD.ispassed = 0 THEN 1 ELSE 0 END) AS fail_cnt,
               COUNT(CLD.ID) AS cld_cnt
        FROM SMS_Student_Mst S
        INNER JOIN SMS_StuCourseAllocation A ON S.pk_sid = A.fk_sturegid
        INNER JOIN SMS_DegreeCycle_Mst DC ON A.fk_degreecycleid = DC.pk_degreecycleid
        LEFT JOIN SMS_StuExamMarks_Cld CLD ON A.Pk_stucourseallocid = CLD.fk_stucourseallocid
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
        WHERE S.fk_collegeid = ? AND A.fk_dgacasessionid = ? AND DC.fk_degreeid = ?
          AND DC.fk_semesterid = ? AND DC.fk_degreeyearid = ?
          AND ISNULL(S.IsRegCancel, 0) = 0
          AND ISNULL(A.IsSummer, 0) = 0 AND ISNULL(A.IsSupplementary, 0) = 0
          AND (CLD.ID IS NOT NULL OR EXISTS (
              SELECT 1 FROM SMS_StuExamMarks_Dtl D WHERE D.fk_stucourseallocid = A.Pk_stucourseallocid
          ))
          {cfg_clause}
          {extra_filter}
          {branch_clause}
        GROUP BY S.pk_sid, S.fullname, S.enrollmentno, S.AdmissionNo, RND.RollNumber
        ORDER BY ISNULL(RND.RollNumber, 999999), S.enrollmentno
    """
    rows = DB.fetch_all(query, params)

    fail_count = 0
    locked_fail_count = 0
    for r in rows:
        is_fail = (r['fail_cnt'] or 0) > 0
        dt_val = r['last_proc_dt']
        dt_str = dt_val.strftime('%d/%m/%Y %I:%M %p') if hasattr(dt_val, 'strftime') else (str(dt_val) if dt_val else '')
        enr = r['enrollmentno'] or r['AdmissionNo'] or ''
        item = {
            'id': r['pk_sid'],
            'name': f"{r['fullname']}|{enr}",
            'last_process_date': dt_str,
            'is_fail': is_fail,
            'is_processed': (r['cld_cnt'] or 0) > 0,
        }
        if r['is_locked'] == 1:
            if is_fail:
                locked_fail_count += 1
            locked_students.append(item)
        else:
            if is_fail:
                fail_count += 1
            students.append(item)

    filters['total_students'] = len(students)
    filters['fail_students'] = fail_count
    filters['total_locked_students'] = len(locked_students)
    filters['locked_fail_students'] = locked_fail_count
    return students, locked_students


def _compute_cumulative_ogpa(sid, current_session_id, current_semester_id):
    """Compute cumulative Overall_CreditPoint, Overall_CrHr, and OGPA across all semesters up to current session/semester."""
    cur_meta = DB.fetch_one("""
        SELECT ISNULL(SES.sessionorder, 0) AS s_ord, ISNULL(SM.semesterorder, 0) AS sem_ord
        FROM SMS_AcademicSession_Mst SES, SMS_Semester_Mst SM
        WHERE SES.pk_sessionid = ? AND SM.pk_semesterid = ?
    """, [current_session_id, current_semester_id])
    s_ord = int(cur_meta['s_ord']) if cur_meta else 9999
    sem_ord = int(cur_meta['sem_ord']) if cur_meta else 9999

    agg = DB.fetch_one("""
        SELECT SUM(ISNULL(CLD.CP, 0)) AS sum_cp,
               SUM(ISNULL(CLD.crhrth, ISNULL(C.crhr_theory, 0)) + ISNULL(CLD.crhrpr, ISNULL(C.crhr_practical, 0))) AS sum_cr
        FROM SMS_StuExamMarks_Cld CLD
        INNER JOIN SMS_StuCourseAllocation A ON CLD.fk_stucourseallocid = A.Pk_stucourseallocid
        INNER JOIN SMS_Course_Mst C ON A.fk_courseid = C.pk_courseid
        INNER JOIN SMS_DegreeCycle_Mst DC ON A.fk_degreecycleid = DC.pk_degreecycleid
        LEFT JOIN SMS_AcademicSession_Mst SES ON A.fk_dgacasessionid = SES.pk_sessionid
        LEFT JOIN SMS_Semester_Mst SM ON DC.fk_semesterid = SM.pk_semesterid
        WHERE A.fk_sturegid = ?
          AND ISNULL(C.isNC, 0) = 0
          AND CLD.CP IS NOT NULL
          AND (ISNULL(SES.sessionorder, 0) < ? OR (ISNULL(SES.sessionorder, 0) = ? AND ISNULL(SM.semesterorder, 0) <= ?))
    """, [sid, s_ord, s_ord, sem_ord])
    ov_cp = float(agg['sum_cp'] or 0.0) if agg else 0.0
    ov_cr = int(round(float(agg['sum_cr'] or 0.0))) if agg else 0
    ogpa = (ov_cp / ov_cr) if ov_cr > 0 else 0.0
    return ov_cp, ov_cr, ogpa


@examination_bp.route('/marks_process_ug_mba', methods=['GET', 'POST'])
@permission_required('Marks Process for UG and MBA')
def marks_process_ug_mba():
    filters = {
        'college_id': (request.form.get('college_id') or request.args.get('college_id', '')).strip(),
        'session_id': (request.form.get('session_id') or request.args.get('session_id', '')).strip(),
        'degree_id': (request.form.get('degree_id') or request.args.get('degree_id', '')).strip(),
        'class_id': (request.form.get('class_id') or request.args.get('class_id', '')).strip(),
        'branch_id': (request.form.get('branch_id') or request.args.get('branch_id', '')).strip(),
        'year_id': (request.form.get('year_id') or request.args.get('year_id', '')).strip(),
        'exam_config_id': (request.form.get('exam_config_id') or request.args.get('exam_config_id', '')).strip(),
        'exam_type': (request.form.get('exam_type') or request.args.get('exam_type', '1')).strip(),
        'report_format': (request.form.get('report_format') or request.args.get('report_format', 'pdf')).strip(),
    }

    students = []
    locked_students = []
    show_grids = False

    if request.method == 'POST':
        action = (request.form.get('action') or '').strip().upper()

        if action == 'GET_STUDENTS':
            show_grids = True
            students, locked_students = _load_ug_mba_student_lists(filters)
            if not students and not locked_students:
                flash("No students found for the selected criteria.", "warning")

        elif action == 'PROCESS':
            student_ids = request.form.getlist('chk_student[]')
            if not student_ids:
                flash("Please select at least one student to process marks.", "danger")
            else:
                user_id = str(session.get('user_id') or '')
                session_id = filters['session_id']
                class_id = filters['class_id']
                exam_config_id = filters['exam_config_id']
                count = 0
                for sid in student_ids:
                    cfg_sql = " AND A.fk_exconfigid = ?" if exam_config_id else ""
                    c_params = [sid, session_id, class_id] + ([exam_config_id] if exam_config_id else [])
                    courses = DB.fetch_all(f"""
                        SELECT A.Pk_stucourseallocid,
                               ISNULL(A.crhrth, ISNULL(C.crhr_theory, 0)) AS crhr_theory,
                               ISNULL(A.crhrpr, ISNULL(C.crhr_practical, 0)) AS crhr_practical,
                               ISNULL(C.isNC, 0) AS isNC
                        FROM SMS_StuCourseAllocation A
                        INNER JOIN SMS_Course_Mst C ON A.fk_courseid = C.pk_courseid
                        INNER JOIN SMS_DegreeCycle_Mst DC ON A.fk_degreecycleid = DC.pk_degreecycleid
                        WHERE A.fk_sturegid = ? AND A.fk_dgacasessionid = ? AND DC.fk_semesterid = ?
                          AND ISNULL(A.IsSummer, 0) = 0 AND ISNULL(A.IsSupplementary, 0) = 0
                          {cfg_sql}
                    """, c_params)

                    if not courses:
                        continue

                    alloc_ids = [str(c['Pk_stucourseallocid']) for c in courses]
                    placeholders = ','.join(['?'] * len(alloc_ids))

                    marks = DB.fetch_all(f"""
                        SELECT D.fk_stucourseallocid, D.marks_obt, D.maxmarks, D.isabsentt, E.pk_examid
                        FROM SMS_StuExamMarks_Dtl D
                        INNER JOIN SMS_DgExam_Mst DEM ON D.fk_dgexammapid = DEM.pk_dgexammapid
                        INNER JOIN SMS_Exam_Mst E ON DEM.fk_examid = E.pk_examid
                        WHERE D.fk_stucourseallocid IN ({placeholders})
                    """, alloc_ids)

                    marks_dict = {}
                    for m in marks:
                        aid = m['fk_stucourseallocid']
                        marks_dict.setdefault(aid, {})[m['pk_examid']] = {
                            'val': float(m['marks_obt']) if m['marks_obt'] is not None else 0.0,
                            'max': float(m['maxmarks']) if m['maxmarks'] is not None else 0.0,
                            'absent': 1 if m['isabsentt'] == 1 else 0,
                        }

                    total_cp = 0.0
                    total_cr = 0
                    total_nc_cr = 0

                    for c in courses:
                        aid = c['Pk_stucourseallocid']
                        m_data = marks_dict.get(aid, {})

                        ith = m_data.get(1) or m_data.get(14) or m_data.get(18) or {'val': 0.0, 'max': 0.0, 'absent': 0}
                        ipr_base = m_data.get(2) or m_data.get(16) or {'val': 0.0, 'max': 0.0, 'absent': 0}
                        asgn = m_data.get(13) or {'val': 0.0, 'max': 0.0, 'absent': 0}
                        ipr = {
                            'val': ipr_base['val'] + asgn['val'],
                            'max': ipr_base['max'] + asgn['max'],
                            'absent': 1 if (ipr_base['absent'] and ipr_base['max'] > 0) else 0,
                        }
                        eth = m_data.get(3) or m_data.get(15) or {'val': 0.0, 'max': 0.0, 'absent': 0}
                        epr = m_data.get(7) or {'val': 0.0, 'max': 0.0, 'absent': 0}

                        crhr_th = int(round(float(c['crhr_theory'] or 0)))
                        crhr_pr = int(round(float(c['crhr_practical'] or 0)))
                        is_nc = bool(c['isNC'])

                        total_obt = ith['val'] + ipr['val'] + eth['val'] + epr['val']
                        total_max = ith['max'] + ipr['max'] + eth['max'] + epr['max']

                        gp = round((total_obt / total_max) * 10.0, 4) if total_max > 0 else 0.0
                        cp = round(gp * (crhr_th + crhr_pr), 4) if not is_nc else 0.0

                        th_fail = False
                        if ith['max'] > 0 and (ith['absent'] or (ith['val'] / ith['max']) < 0.5):
                            th_fail = True
                        if eth['max'] > 0 and (eth['absent'] or (eth['val'] / eth['max']) < 0.5):
                            th_fail = True

                        pr_fail = False
                        if ipr['max'] > 0 and (ipr['absent'] or (ipr['val'] / ipr['max']) < 0.5):
                            pr_fail = True
                        if epr['max'] > 0 and (epr['absent'] or (epr['val'] / epr['max']) < 0.5):
                            pr_fail = True

                        is_passed = not (th_fail or pr_fail)
                        th_pf = 'F' if th_fail else 'P'
                        pr_pf = 'F' if pr_fail else 'P'
                        ith_ipr = ith['val'] + ipr['val']
                        eth_epr = eth['val'] + epr['val']

                        cld_exists = DB.fetch_one("SELECT ID FROM SMS_StuExamMarks_Cld WHERE fk_stucourseallocid = ?", [aid])
                        if cld_exists:
                            DB.execute("""
                                UPDATE SMS_StuExamMarks_Cld
                                SET gp = ?, CP = ?, ispassed = ?, ThPassFail = ?, PrPassFail = ?,
                                    ith = ?, ith_max = ?, ipr = ?, ipr_max = ?,
                                    eth = ?, eth_max = ?, epr = ?, epr_max = ?,
                                    ithipr = ?, ethepr = ?, crhrth = ?, crhrpr = ?,
                                    fk_userid = ?, feeddate = GETDATE(), DateTime = GETDATE(),
                                    isStudentProcessLocked = 1
                                WHERE fk_stucourseallocid = ?
                            """, [gp, cp, 1 if is_passed else 0, th_pf, pr_pf,
                                  ith['val'], ith['max'], ipr['val'], ipr['max'],
                                  eth['val'], eth['max'], epr['val'], epr['max'],
                                  ith_ipr, eth_epr, crhr_th, crhr_pr, user_id, aid])
                        else:
                            DB.execute("""
                                INSERT INTO SMS_StuExamMarks_Cld
                                (fk_stucourseallocid, gp, CP, ispassed, ThPassFail, PrPassFail,
                                 ith, ith_max, ipr, ipr_max, eth, eth_max, epr, epr_max,
                                 ithipr, ethepr, crhrth, crhrpr,
                                 fk_userid, feeddate, DateTime, isStudentProcessLocked)
                                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, GETDATE(), GETDATE(), 1)
                            """, [aid, gp, cp, 1 if is_passed else 0, th_pf, pr_pf,
                                  ith['val'], ith['max'], ipr['val'], ipr['max'],
                                  eth['val'], eth['max'], epr['val'], epr['max'],
                                  ith_ipr, eth_epr, crhr_th, crhr_pr, user_id])

                        DB.execute(
                            "UPDATE SMS_StuCourseAllocation SET ispassed = ?, isbacklog = ? WHERE Pk_stucourseallocid = ?",
                            [1 if is_passed else 0, 0 if is_passed else 1, aid],
                        )

                        if is_nc:
                            total_nc_cr += (crhr_th + crhr_pr)
                        else:
                            total_cp += cp
                            total_cr += (crhr_th + crhr_pr)

                    gpa = (total_cp / total_cr) if total_cr > 0 else 0.0
                    ov_cp, ov_cr, ogpa = _compute_cumulative_ogpa(sid, session_id, class_id)

                    for c in courses:
                        DB.execute("""
                            UPDATE SMS_StuExamMarks_Cld
                            SET gpa = ?, TotCP_Earned = ?, TotCrHr_Earned = ?, TotCrHr_Earned_NC = ?,
                                Overall_CreditPoint = ?, Overall_CrHr = ?, OGPA = ?
                            WHERE fk_stucourseallocid = ?
                        """, [gpa, total_cp, total_cr, total_nc_cr, ov_cp, ov_cr, ogpa, c['Pk_stucourseallocid']])

                    count += 1

                flash(f"Marks successfully processed for {count} student(s).", "success")

            return redirect(url_for('examination.marks_process_ug_mba', auto_load='1', **filters))

        elif action == 'UNLOCK':
            locked_ids = request.form.getlist('chk_locked_student[]')
            if not locked_ids:
                flash("Please select at least one locked student to unlock/unprocess.", "warning")
            else:
                session_id = filters['session_id']
                class_id = filters['class_id']
                unlocked = 0
                for sid in locked_ids:
                    DB.execute("""
                        UPDATE CLD
                        SET CLD.isStudentProcessLocked = 0
                        FROM SMS_StuExamMarks_Cld CLD
                        INNER JOIN SMS_StuCourseAllocation A ON CLD.fk_stucourseallocid = A.Pk_stucourseallocid
                        INNER JOIN SMS_DegreeCycle_Mst DC ON A.fk_degreecycleid = DC.pk_degreecycleid
                        WHERE A.fk_sturegid = ? AND A.fk_dgacasessionid = ? AND DC.fk_semesterid = ?
                    """, [sid, session_id, class_id])
                    unlocked += 1
                flash(f"Unlocked {unlocked} student(s).", "success")

            return redirect(url_for('examination.marks_process_ug_mba', auto_load='1', **filters))

    elif request.args.get('auto_load') == '1':
        show_grids = True
        students, locked_students = _load_ug_mba_student_lists(filters)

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
    branches = _get_coe_branches(filters['college_id'], filters['degree_id']) if (filters['college_id'] and filters['degree_id']) else []
    exam_configs = ExaminationModel.get_formatted_exam_configs(filters['degree_id'], filters['session_id']) if (filters['degree_id'] and filters['session_id']) else []

    lookups = {
        'colleges': _get_coe_colleges(session.get('selected_loc')),
        'sessions': InfrastructureModel.get_sessions(),
        'degrees': degrees,
        'classes': classes,
        'branches': branches,
        'years': DB.fetch_all("SELECT pk_degreeyearid as id, degreeyear_char as name FROM SMS_DegreeYear_Mst ORDER BY dgyearorder"),
        'exam_configs': exam_configs,
    }

    return render_template(
        'examination/marks_process_ug_mba.html',
        lookups=lookups,
        filters=filters,
        students=students,
        locked_students=locked_students,
        show_grids=show_grids,
    )


@examination_bp.route('/api/get_student_courses_ug_mba')
def get_student_courses_ug_mba():
    student_id = request.args.get('student_id', '').strip()
    session_id = request.args.get('session_id', '').strip()
    semester_id = request.args.get('semester_id', '').strip()
    degreeyear_id = request.args.get('year_id', '').strip()
    exam_config_id = request.args.get('exam_config_id', '').strip()

    if not all([student_id, session_id, semester_id, degreeyear_id]):
        return jsonify([])

    cfg_sql = " AND A.fk_exconfigid = ?" if exam_config_id else ""
    params = [student_id, session_id, semester_id] + ([exam_config_id] if exam_config_id else [])

    courses = DB.fetch_all(f"""
        SELECT A.Pk_stucourseallocid,
               LTRIM(RTRIM(C.coursecode)) as coursecode,
               LTRIM(RTRIM(C.coursename)) as coursename,
               C.crhr_theory, C.crhr_practical,
               CLD.ID as cld_id,
               CLD.ith, CLD.ith_max, CLD.ithabsent,
               CLD.ipr, CLD.ipr_max, CLD.iprabsent,
               CLD.eth, CLD.eth_max, CLD.ethabsent,
               CLD.epr, CLD.epr_max, CLD.eprabsent,
               CLD.gp, CLD.CP, CLD.gpa, CLD.OGPA,
               CLD.ispassed, CLD.ThPassFail, CLD.PrPassFail,
               LTRIM(RTRIM(ISNULL(G1.marksgrade, ''))) AS ith_grade,
               LTRIM(RTRIM(ISNULL(G2.marksgrade, ''))) AS ipr_grade,
               LTRIM(RTRIM(ISNULL(G3.marksgrade, ''))) AS eth_grade,
               LTRIM(RTRIM(ISNULL(G4.marksgrade, ''))) AS epr_grade,
               ISNULL((SELECT TOP 1 CAST(ISNULL(U.IsUnfareMeans, 0) AS INT)
                       FROM sms_CourseUnFairMeans_dtl U
                       WHERE U.fk_stucourseallocid = A.Pk_stucourseallocid
                       ORDER BY U.pk_UnfairMeans DESC), 0) AS is_umc
        FROM SMS_StuCourseAllocation A
        INNER JOIN SMS_Course_Mst C ON A.fk_courseid = C.pk_courseid
        INNER JOIN SMS_DegreeCycle_Mst DC ON A.fk_degreecycleid = DC.pk_degreecycleid
        LEFT JOIN SMS_StuExamMarks_Cld CLD ON A.Pk_stucourseallocid = CLD.fk_stucourseallocid
        LEFT JOIN SMS_MarksGrade_Mst G1 ON CLD.ithgradeid = G1.pk_marksgradeid
        LEFT JOIN SMS_MarksGrade_Mst G2 ON CLD.iprgradeid = G2.pk_marksgradeid
        LEFT JOIN SMS_MarksGrade_Mst G3 ON CLD.ethgradeid = G3.pk_marksgradeid
        LEFT JOIN SMS_MarksGrade_Mst G4 ON CLD.eprgradeid = G4.pk_marksgradeid
        WHERE A.fk_sturegid = ? AND A.fk_dgacasessionid = ? AND DC.fk_semesterid = ?
          AND ISNULL(A.IsSummer, 0) = 0 AND ISNULL(A.IsSupplementary, 0) = 0
          {cfg_sql}
        ORDER BY C.coursecode
    """, params)

    # Fallback to DTL only for courses without a CLD row yet
    missing_alloc_ids = [c['Pk_stucourseallocid'] for c in courses if not c['cld_id']]
    dtl_by_alloc = {}
    if missing_alloc_ids:
        ph = ','.join(['?'] * len(missing_alloc_ids))
        raw_dtl = DB.fetch_all(f"""
            SELECT D.fk_stucourseallocid, D.marks_obt, D.maxmarks, D.isabsentt, E.pk_examid
            FROM SMS_StuExamMarks_Dtl D
            INNER JOIN SMS_DgExam_Mst DEM ON D.fk_dgexammapid = DEM.pk_dgexammapid
            INNER JOIN SMS_Exam_Mst E ON DEM.fk_examid = E.pk_examid
            WHERE D.fk_stucourseallocid IN ({ph})
        """, missing_alloc_ids)
        for m in raw_dtl:
            dtl_by_alloc.setdefault(m['fk_stucourseallocid'], {})[m['pk_examid']] = m

    def fmt_cld(val, max_v, is_abs):
        if is_abs:
            return 'A'
        if val is None and (max_v is None or float(max_v or 0) == 0):
            return '0.000/0'
        fv = float(val or 0)
        fm = float(max_v or 0)
        if fv == 0 and fm == 0:
            return '0.000/0'
        m_str = f"{int(fm)}" if fm.is_integer() else f"{fm:g}"
        return f"{fv:.2f}/{m_str}"

    result = []
    for c in courses:
        aid = c['Pk_stucourseallocid']
        if c['cld_id']:
            in_th = fmt_cld(c['ith'], c['ith_max'], c['ithabsent'])
            in_pr = fmt_cld(c['ipr'], c['ipr_max'], c['iprabsent'])
            ex_th = fmt_cld(c['eth'], c['eth_max'], c['ethabsent'])
            ex_pr = fmt_cld(c['epr'], c['epr_max'], c['eprabsent'])
        else:
            md = dtl_by_alloc.get(aid, {})
            d_ith = md.get(1) or md.get(14) or md.get(18)
            d_ipr = md.get(2) or md.get(16)
            d_eth = md.get(3) or md.get(15)
            d_epr = md.get(7)
            in_th = fmt_cld(d_ith['marks_obt'], d_ith['maxmarks'], d_ith['isabsentt']) if d_ith else '0.000/0'
            in_pr = fmt_cld(d_ipr['marks_obt'], d_ipr['maxmarks'], d_ipr['isabsentt']) if d_ipr else '0.000/0'
            ex_th = fmt_cld(d_eth['marks_obt'], d_eth['maxmarks'], d_eth['isabsentt']) if d_eth else '0.000/0'
            ex_pr = fmt_cld(d_epr['marks_obt'], d_epr['maxmarks'], d_epr['isabsentt']) if d_epr else '0.000/0'

        gp = c['gp']
        cp = c['CP']
        gpa = c['gpa']
        ogpa = c['OGPA']
        ispassed = c['ispassed']
        th_pf = (c['ThPassFail'] or '').strip()
        pr_pf = (c['PrPassFail'] or '').strip()

        passed_str = 'Pending'
        is_fail = False
        if ispassed is not None:
            is_fail = not bool(ispassed)
            if th_pf and pr_pf:
                passed_str = f"{th_pf} + {pr_pf} = {'P' if ispassed else 'F'}"
            else:
                passed_str = 'P' if ispassed else 'F'

        result.append({
            'alloc_id': aid,
            'coursecode': c['coursecode'],
            'coursename': c['coursename'],
            'is_umc': bool(c['is_umc']),
            'in_th': in_th,
            'in_pr': in_pr,
            'ex_th': ex_th,
            'ex_pr': ex_pr,
            'ith_grade': c['ith_grade'],
            'ipr_grade': c['ipr_grade'],
            'eth_grade': c['eth_grade'],
            'epr_grade': c['epr_grade'],
            'gp': f"{float(gp):.3f}" if gp is not None else '',
            'cp': f"{float(cp):.2f}" if cp is not None else '',
            'gpa': f"{round(float(gpa), 2):.3f}" if gpa is not None else '',
            'ogpa': f"{round(float(ogpa), 2):.3f}" if ogpa is not None else '0.000',
            'passed': passed_str,
            'is_fail': is_fail,
        })
    return jsonify(result)


@examination_bp.route('/api/save_umc_ug_mba', methods=['POST'])
def save_umc_ug_mba():
    data = request.get_json(silent=True) or {}
    alloc_ids = data.get('alloc_ids') or []
    if not alloc_ids:
        return jsonify({'error': 'Please select at least one course for Unfair Mean action.'}), 400
    try:
        for aid in alloc_ids:
            existing = DB.fetch_one("SELECT TOP 1 pk_UnfairMeans FROM sms_CourseUnFairMeans_dtl WHERE fk_stucourseallocid = ? ORDER BY pk_UnfairMeans DESC", [aid])
            if existing:
                DB.execute("UPDATE sms_CourseUnFairMeans_dtl SET IsUnfareMeans = 1, LastUpdated = GETDATE() WHERE pk_UnfairMeans = ?", [existing['pk_UnfairMeans']])
            else:
                DB.execute("INSERT INTO sms_CourseUnFairMeans_dtl (fk_stucourseallocid, IsUnfareMeans, LastUpdated) VALUES (?, 1, GETDATE())", [aid])
        return jsonify({'ok': True, 'message': f'Unfair Mean action recorded for {len(alloc_ids)} course(s).'})
    except Exception:
        return jsonify({'error': 'Unable to record Unfair Mean action. Please try again.'}), 500


@examination_bp.route('/api/get_college_ug_mba_degrees')
def get_college_ug_mba_degrees():
    college_id = request.args.get('college_id', '').strip()
    return jsonify(clean_json_data(_get_coe_degrees(college_id)))
