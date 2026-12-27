from flask import render_template, request, session, redirect, url_for, jsonify, flash
from app.blueprints.examination import examination_bp, permission_required
from app.blueprints.examination.marks_process_ug_mba import _compute_cumulative_ogpa
from app.models.examination import ExaminationModel
from app.models.academics import InfrastructureModel
from app.db import DB
from .student_marks_entry_coe import _get_coe_colleges, _get_coe_branches
from .student_marks_entry_pg_phd import _get_pg_degrees
from .student_marks_entry_re_evaluation import _get_all_college_degrees


def _special_flag_sql(mode):
    if mode == 'summer':
        return "ISNULL(A.IsSummer, 0) = 1"
    return "(ISNULL(A.IsSupplementary, 0) = 1 OR ISNULL(A.IsSummer, 0) = 1)"


def _load_special_student_lists(mode, filters):
    students, locked_students = [], []
    if not all([filters['college_id'], filters['session_id'], filters['degree_id'], filters['class_id'], filters['year_id']]):
        return students, locked_students

    flag_sql = _special_flag_sql(mode)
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

    rows = DB.fetch_all(f"""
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
            ORDER BY CASE WHEN RM.fk_exconfigid = A.fk_exconfigid THEN 0
                          WHEN RM.fk_sessionid = A.fk_dgacasessionid THEN 1 ELSE 2 END,
                     RD.pk_rollnodtlid DESC
        ) RND
        WHERE S.fk_collegeid = ? AND A.fk_dgacasessionid = ? AND DC.fk_degreeid = ?
          AND DC.fk_semesterid = ? AND DC.fk_degreeyearid = ?
          AND ISNULL(S.IsRegCancel, 0) = 0
          AND {flag_sql}
          {cfg_clause}
          {branch_clause}
        GROUP BY S.pk_sid, S.fullname, S.enrollmentno, S.AdmissionNo, RND.RollNumber
        ORDER BY ISNULL(RND.RollNumber, 999999), S.pk_sid
    """, params)

    fail_cnt, locked_fail_cnt = 0, 0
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
                locked_fail_cnt += 1
            locked_students.append(item)
        else:
            if is_fail:
                fail_cnt += 1
            students.append(item)

    filters['total_students'] = len(students)
    filters['fail_students'] = fail_cnt
    filters['total_locked_students'] = len(locked_students)
    filters['locked_fail_students'] = locked_fail_cnt
    return students, locked_students


def _handle_special_marks_process_view(mode):
    flag_sql = _special_flag_sql(mode)
    endpoint = f'examination.marks_process_{mode}'
    template_name = f'examination/marks_process_{mode}.html'

    filters = {
        'college_id': (request.form.get('college_id') or request.args.get('college_id', '')).strip(),
        'session_id': (request.form.get('session_id') or request.args.get('session_id', '')).strip(),
        'degree_id': (request.form.get('degree_id') or request.args.get('degree_id', '')).strip(),
        'class_id': (request.form.get('class_id') or request.args.get('class_id', '')).strip(),
        'branch_id': (request.form.get('branch_id') or request.args.get('branch_id', '')).strip(),
        'year_id': (request.form.get('year_id') or request.args.get('year_id', '')).strip(),
        'exam_config_id': (request.form.get('exam_config_id') or request.args.get('exam_config_id', '')).strip(),
        'report_format': (request.form.get('report_format') or request.args.get('report_format', 'pdf')).strip(),
    }

    students, locked_students = [], []
    show_grids = False

    if request.method == 'POST':
        action = (request.form.get('action') or '').strip().upper()

        if action == 'GET_STUDENTS':
            show_grids = True
            students, locked_students = _load_special_student_lists(mode, filters)
            if not students and not locked_students:
                flash("No Student Found !", "warning")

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
                          AND {flag_sql} {cfg_sql}
                    """, c_params)
                    if not courses:
                        continue

                    alloc_ids = [str(c['Pk_stucourseallocid']) for c in courses]
                    ph = ','.join(['?'] * len(alloc_ids))
                    marks = DB.fetch_all(f"""
                        SELECT D.fk_stucourseallocid, D.marks_obt, D.maxmarks, D.isabsentt,
                               E.pk_examid, E.isinternal, E.istheory, E.ispractical
                        FROM SMS_StuExamMarks_Dtl D
                        INNER JOIN SMS_DgExam_Mst DEM ON D.fk_dgexammapid = DEM.pk_dgexammapid
                        INNER JOIN SMS_Exam_Mst E ON DEM.fk_examid = E.pk_examid
                        WHERE D.fk_stucourseallocid IN ({ph})
                    """, alloc_ids)

                    marks_dict = {}
                    for m in marks:
                        aid = m['fk_stucourseallocid']
                        ent = marks_dict.setdefault(aid, {
                            'ith': 0.0, 'ith_m': 0.0, 'ith_a': 0,
                            'ipr': 0.0, 'ipr_m': 0.0, 'ipr_a': 0,
                            'eth': 0.0, 'eth_m': 0.0, 'eth_a': 0,
                            'epr': 0.0, 'epr_m': 0.0, 'epr_a': 0,
                        })
                        mv = float(m['marks_obt'] or 0)
                        mx = float(m['maxmarks'] or 0)
                        ab = 1 if m['isabsentt'] == 1 else 0
                        if m['isinternal']:
                            if m['istheory']:
                                ent['ith'] += mv; ent['ith_m'] += mx
                                if ab: ent['ith_a'] = 1
                            else:
                                ent['ipr'] += mv; ent['ipr_m'] += mx
                                if ab: ent['ipr_a'] = 1
                        else:
                            if m['istheory']:
                                ent['eth'] += mv; ent['eth_m'] += mx
                                if ab: ent['eth_a'] = 1
                            else:
                                ent['epr'] += mv; ent['epr_m'] += mx
                                if ab: ent['epr_a'] = 1

                    total_cp, total_cr, total_nc_cr = 0.0, 0, 0
                    for c in courses:
                        aid = c['Pk_stucourseallocid']
                        md = marks_dict.get(aid)
                        if not md:
                            continue
                        cr_th = int(round(float(c['crhr_theory'] or 0)))
                        cr_pr = int(round(float(c['crhr_practical'] or 0)))
                        is_nc = bool(c['isNC'])

                        tot_obt = md['ith'] + md['ipr'] + md['eth'] + md['epr']
                        tot_max = md['ith_m'] + md['ipr_m'] + md['eth_m'] + md['epr_m']
                        gp = round((tot_obt / tot_max) * 10.0, 4) if (tot_max > 0 and not is_nc) else 0.0
                        cp = round(gp * (cr_th + cr_pr), 4) if not is_nc else 0.0

                        th_fail = bool((md['ith_m'] > 0 and (md['ith_a'] or md['ith'] / md['ith_m'] < 0.5)) or
                                       (md['eth_m'] > 0 and (md['eth_a'] or md['eth'] / md['eth_m'] < 0.5)))
                        pr_fail = bool((md['ipr_m'] > 0 and (md['ipr_a'] or md['ipr'] / md['ipr_m'] < 0.5)) or
                                       (md['epr_m'] > 0 and (md['epr_a'] or md['epr'] / md['epr_m'] < 0.5)))
                        is_passed = not (th_fail or pr_fail)
                        th_pf = 'F' if th_fail else 'P'
                        pr_pf = 'F' if pr_fail else 'P'

                        cld = DB.fetch_one("SELECT ID FROM SMS_StuExamMarks_Cld WHERE fk_stucourseallocid = ?", [aid])
                        if cld:
                            DB.execute("""
                                UPDATE SMS_StuExamMarks_Cld
                                SET gp=?, CP=?, ispassed=?, ThPassFail=?, PrPassFail=?,
                                    ith=?, ith_max=?, ipr=?, ipr_max=?, eth=?, eth_max=?, epr=?, epr_max=?,
                                    crhrth=?, crhrpr=?, IsSupplySummerMarksProcess=1,
                                    fk_userid=?, feeddate=GETDATE(), DateTime=GETDATE(), isStudentProcessLocked=1
                                WHERE fk_stucourseallocid=?
                            """, [gp, cp, 1 if is_passed else 0, th_pf, pr_pf,
                                  md['ith'], md['ith_m'], md['ipr'], md['ipr_m'],
                                  md['eth'], md['eth_m'], md['epr'], md['epr_m'],
                                  cr_th, cr_pr, user_id, aid])
                        else:
                            DB.execute("""
                                INSERT INTO SMS_StuExamMarks_Cld
                                (fk_stucourseallocid, gp, CP, ispassed, ThPassFail, PrPassFail,
                                 ith, ith_max, ipr, ipr_max, eth, eth_max, epr, epr_max,
                                 crhrth, crhrpr, IsSupplySummerMarksProcess,
                                 fk_userid, feeddate, DateTime, isStudentProcessLocked)
                                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 1, ?, GETDATE(), GETDATE(), 1)
                            """, [aid, gp, cp, 1 if is_passed else 0, th_pf, pr_pf,
                                  md['ith'], md['ith_m'], md['ipr'], md['ipr_m'],
                                  md['eth'], md['eth_m'], md['epr'], md['epr_m'],
                                  cr_th, cr_pr, user_id])

                        DB.execute("UPDATE SMS_StuCourseAllocation SET ispassed=?, isbacklog=? WHERE Pk_stucourseallocid=?",
                                   [1 if is_passed else 0, 0 if is_passed else 1, aid])
                        if is_nc:
                            total_nc_cr += (cr_th + cr_pr)
                        else:
                            total_cp += cp
                            total_cr += (cr_th + cr_pr)

                    gpa = (total_cp / total_cr) if total_cr > 0 else 0.0
                    ov_cp, ov_cr, ogpa = _compute_cumulative_ogpa(sid, session_id, class_id)
                    for c in courses:
                        DB.execute("""
                            UPDATE SMS_StuExamMarks_Cld
                            SET gpa=?, TotCP_Earned=?, TotCrHr_Earned=?, TotCrHr_Earned_NC=?,
                                Overall_CreditPoint=?, Overall_CrHr=?, OGPA=?
                            WHERE fk_stucourseallocid=?
                        """, [gpa, total_cp, total_cr, total_nc_cr, ov_cp, ov_cr, ogpa, c['Pk_stucourseallocid']])
                    count += 1
                flash(f"Marks successfully processed for {count} {mode} student(s).", "success")
            return redirect(url_for(endpoint, auto_load='1', **filters))

        elif action == 'UNLOCK':
            locked_ids = request.form.getlist('chk_locked_student[]')
            if not locked_ids:
                flash("Please select at least one locked student to unlock.", "warning")
            else:
                for sid in locked_ids:
                    DB.execute(f"""
                        UPDATE CLD
                        SET CLD.isStudentProcessLocked = 0
                        FROM SMS_StuExamMarks_Cld CLD
                        INNER JOIN SMS_StuCourseAllocation A ON CLD.fk_stucourseallocid = A.Pk_stucourseallocid
                        INNER JOIN SMS_DegreeCycle_Mst DC ON A.fk_degreecycleid = DC.pk_degreecycleid
                        WHERE A.fk_sturegid = ? AND A.fk_dgacasessionid = ? AND DC.fk_semesterid = ?
                          AND {flag_sql}
                    """, [sid, filters['session_id'], filters['class_id']])
                flash(f"Unlocked {len(locked_ids)} student(s).", "success")
            return redirect(url_for(endpoint, auto_load='1', **filters))

    elif request.args.get('auto_load') == '1':
        show_grids = True
        students, locked_students = _load_special_student_lists(mode, filters)

    if filters['college_id'] and filters['session_id']:
        degrees = _get_pg_degrees(filters['college_id']) if mode == 'summer' else _get_all_college_degrees(filters['college_id'])
    else:
        degrees = []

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
        template_name,
        lookups=lookups,
        filters=filters,
        students=students,
        locked_students=locked_students,
        show_grids=show_grids,
    )


@examination_bp.route('/marks_process_summer', methods=['GET', 'POST'])
@permission_required('Marks Process for Summer')
def marks_process_summer():
    return _handle_special_marks_process_view('summer')


@examination_bp.route('/marks_process_supplementary', methods=['GET', 'POST'])
@permission_required('Marks Process for Supplementary')
def marks_process_supplementary():
    return _handle_special_marks_process_view('supplementary')


@examination_bp.route('/api/get_student_courses_special')
def get_student_courses_special():
    mode = request.args.get('mode', 'supplementary').strip().lower()
    student_id = request.args.get('student_id', '').strip()
    session_id = request.args.get('session_id', '').strip()
    semester_id = request.args.get('semester_id', '').strip()
    exam_config_id = request.args.get('exam_config_id', '').strip()

    if not all([student_id, session_id, semester_id]):
        return jsonify([])

    flag_sql = _special_flag_sql(mode)
    cfg_sql = " AND A.fk_exconfigid = ?" if exam_config_id else ""
    params = [student_id, session_id, semester_id] + ([exam_config_id] if exam_config_id else [])

    rows = DB.fetch_all(f"""
        SELECT A.Pk_stucourseallocid,
               LTRIM(RTRIM(C.coursecode)) as coursecode,
               LTRIM(RTRIM(C.coursename)) as coursename,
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
          AND {flag_sql} {cfg_sql}
        ORDER BY A.Pk_stucourseallocid
    """, params)

    # On Summer, if processed CLD rows exist, match live by showing processed CLD rows (e.g. ADITYA 4 courses)
    processed_rows = [r for r in rows if r['cld_id'] is not None]
    if processed_rows:
        rows = processed_rows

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
    for c in rows:
        gp = c['gp']
        cp = c['CP']
        gpa = c['gpa']
        ogpa = c['OGPA']
        ispassed = c['ispassed']
        th_pf = (c['ThPassFail'] or '').strip()
        pr_pf = (c['PrPassFail'] or '').strip()

        is_fail = (ispassed is not None and not bool(ispassed))
        if ispassed is None:
            passed_str = 'Pending'
        elif mode == 'summer':
            passed_str = 'P' if ispassed else 'F'
        else:
            passed_str = f"{th_pf} + {pr_pf} = {'P' if ispassed else 'F'}" if (th_pf and pr_pf) else ('P' if ispassed else 'F')

        result.append({
            'alloc_id': c['Pk_stucourseallocid'],
            'coursecode': c['coursecode'],
            'coursename': c['coursename'],
            'is_umc': bool(c['is_umc']),
            'in_th': fmt_cld(c['ith'], c['ith_max'], c['ithabsent']),
            'in_pr': fmt_cld(c['ipr'], c['ipr_max'], c['iprabsent']),
            'ex_th': fmt_cld(c['eth'], c['eth_max'], c['ethabsent']),
            'ex_pr': fmt_cld(c['epr'], c['epr_max'], c['eprabsent']),
            'ith_grade': c['ith_grade'],
            'ipr_grade': c['ipr_grade'],
            'eth_grade': c['eth_grade'],
            'epr_grade': c['epr_grade'],
            'gp': f"{float(gp):.3f}" if gp is not None else '',
            'cp': f"{float(cp):.2f}" if cp is not None else '',
            'gpa': f"{round(float(gpa), 2):.3f}" if gpa is not None else '0.000',
            'ogpa': f"{round(float(ogpa), 2):.3f}" if ogpa is not None else '0.000',
            'passed': passed_str,
            'is_fail': is_fail,
        })
    return jsonify(result)
