from flask import render_template, request, session, redirect, url_for, jsonify, flash
from app.blueprints.examination import examination_bp, permission_required
from app.models.academics import InfrastructureModel
from app.db import DB
from app.utils import clean_json_data


def _load_ug_mba_student_lists(filters):
    """Fetch both unlocked (Student List) and locked/processed (Locked Student) grids for UG/MBA."""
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

    branch_clause = ""
    params = [
        filters['college_id'], filters['session_id'], filters['degree_id'],
        filters['class_id'], filters['year_id'],
    ]
    if filters['branch_id']:
        branch_clause = " AND DC.fk_branchid = ?"
        params.append(filters['branch_id'])

    # Include students who have either processed marks (CLD) OR entered marks (DTL)
    query = f"""
        SELECT S.pk_sid, S.fullname, S.enrollmentno, S.AdmissionNo,
               MAX(COALESCE(CLD.DateTime, CLD.feeddate)) AS last_proc_dt,
               MAX(CASE WHEN ISNULL(CLD.isStudentProcessLocked, 0) = 1 THEN 1 ELSE 0 END) AS is_locked,
               SUM(CASE WHEN CLD.ispassed = 0 THEN 1 ELSE 0 END) AS fail_cnt,
               COUNT(CLD.ID) AS cld_cnt
        FROM SMS_Student_Mst S
        INNER JOIN SMS_StuCourseAllocation A ON S.pk_sid = A.fk_sturegid
        INNER JOIN SMS_DegreeCycle_Mst DC ON A.fk_degreecycleid = DC.pk_degreecycleid
        LEFT JOIN SMS_StuExamMarks_Cld CLD ON A.Pk_stucourseallocid = CLD.fk_stucourseallocid
        WHERE S.fk_collegeid = ? AND A.fk_dgacasessionid = ? AND DC.fk_degreeid = ?
          AND DC.fk_semesterid = ? AND DC.fk_degreeyearid = ?
          AND ISNULL(A.IsSummer, 0) = 0 AND ISNULL(A.IsSupplementary, 0) = 0
          AND (CLD.ID IS NOT NULL OR EXISTS (
              SELECT 1 FROM SMS_StuExamMarks_Dtl D WHERE D.fk_stucourseallocid = A.Pk_stucourseallocid
          ))
          {extra_filter}
          {branch_clause}
        GROUP BY S.pk_sid, S.fullname, S.enrollmentno, S.AdmissionNo
        ORDER BY S.fullname, S.enrollmentno
    """
    rows = DB.fetch_all(query, params)

    fail_count = 0
    locked_fail_count = 0
    for r in rows:
        is_fail = (r['fail_cnt'] or 0) > 0
        dt_val = r['last_proc_dt']
        dt_str = dt_val.strftime('%d/%m/%Y %I:%M %p') if hasattr(dt_val, 'strftime') else (str(dt_val) if dt_val else '')
        item = {
            'id': r['pk_sid'],
            'name': f"{r['fullname']}|{r['enrollmentno']}",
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
    loc_id = session.get('selected_loc', '')
    lookups = {
        'colleges': DB.fetch_all("SELECT pk_collegeid as id, collegename + ' (' + ISNULL(collegecode, '') + ')' as name FROM SMS_College_Mst WHERE fk_locid = ?", [loc_id]),
        'sessions': InfrastructureModel.get_sessions(),
        'classes': DB.fetch_all("SELECT pk_semesterid as id, semester_roman as name, semesterorder FROM SMS_Semester_Mst WHERE semesterorder <= 8 ORDER BY semesterorder"),
        'years': DB.fetch_all("SELECT pk_degreeyearid as id, degreeyear_char as name FROM SMS_DegreeYear_Mst ORDER BY dgyearorder")
    }

    filters = {
        'college_id': request.args.get('college_id') or request.form.get('college_id', ''),
        'session_id': request.args.get('session_id') or request.form.get('session_id', ''),
        'degree_id': request.args.get('degree_id') or request.form.get('degree_id', ''),
        'class_id': request.args.get('class_id') or request.form.get('class_id', ''),
        'branch_id': request.args.get('branch_id') or request.form.get('branch_id', ''),
        'year_id': request.args.get('year_id') or request.form.get('year_id', ''),
        'exam_config_id': request.args.get('exam_config_id') or request.form.get('exam_config_id', ''),
        'exam_type': request.args.get('exam_type') or request.form.get('exam_type', '1'),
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
                count = 0
                for sid in student_ids:
                    # Fetch allocated courses for this student in this session & semester
                    courses = DB.fetch_all('''
                        SELECT A.Pk_stucourseallocid,
                               ISNULL(A.crhrth, ISNULL(C.crhr_theory, 0)) AS crhr_theory,
                               ISNULL(A.crhrpr, ISNULL(C.crhr_practical, 0)) AS crhr_practical,
                               ISNULL(C.isNC, 0) AS isNC
                        FROM SMS_StuCourseAllocation A
                        INNER JOIN SMS_Course_Mst C ON A.fk_courseid = C.pk_courseid
                        INNER JOIN SMS_DegreeCycle_Mst DC ON A.fk_degreecycleid = DC.pk_degreecycleid
                        WHERE A.fk_sturegid = ? AND A.fk_dgacasessionid = ? AND DC.fk_semesterid = ?
                          AND ISNULL(A.IsSummer, 0) = 0 AND ISNULL(A.IsSupplementary, 0) = 0
                    ''', [sid, session_id, class_id])

                    if not courses:
                        continue

                    alloc_ids = [str(c['Pk_stucourseallocid']) for c in courses]
                    placeholders = ','.join(['?'] * len(alloc_ids))

                    marks = DB.fetch_all(f'''
                        SELECT D.fk_stucourseallocid, D.marks_obt, D.maxmarks, D.isabsentt, E.pk_examid
                        FROM SMS_StuExamMarks_Dtl D
                        INNER JOIN SMS_DgExam_Mst DEM ON D.fk_dgexammapid = DEM.pk_dgexammapid
                        INNER JOIN SMS_Exam_Mst E ON DEM.fk_examid = E.pk_examid
                        WHERE D.fk_stucourseallocid IN ({placeholders})
                    ''', alloc_ids)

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

                        ith = m_data.get(1) or m_data.get(14) or m_data.get(18) or m_data.get(13) or {'val': 0.0, 'max': 0.0, 'absent': 0}
                        ipr = m_data.get(2) or m_data.get(16) or {'val': 0.0, 'max': 0.0, 'absent': 0}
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
                            DB.execute('''
                                UPDATE SMS_StuExamMarks_Cld
                                SET gp = ?, CP = ?, ispassed = ?, ThPassFail = ?, PrPassFail = ?,
                                    ith = ?, ith_max = ?, ipr = ?, ipr_max = ?,
                                    eth = ?, eth_max = ?, epr = ?, epr_max = ?,
                                    ithipr = ?, ethepr = ?, crhrth = ?, crhrpr = ?,
                                    fk_userid = ?, feeddate = GETDATE(), DateTime = GETDATE(),
                                    isStudentProcessLocked = 1
                                WHERE fk_stucourseallocid = ?
                            ''', [gp, cp, 1 if is_passed else 0, th_pf, pr_pf,
                                  ith['val'], ith['max'], ipr['val'], ipr['max'],
                                  eth['val'], eth['max'], epr['val'], epr['max'],
                                  ith_ipr, eth_epr, crhr_th, crhr_pr,
                                  user_id, aid])
                        else:
                            DB.execute('''
                                INSERT INTO SMS_StuExamMarks_Cld
                                (fk_stucourseallocid, gp, CP, ispassed, ThPassFail, PrPassFail,
                                 ith, ith_max, ipr, ipr_max, eth, eth_max, epr, epr_max,
                                 ithipr, ethepr, crhrth, crhrpr,
                                 fk_userid, feeddate, DateTime, isStudentProcessLocked)
                                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, GETDATE(), GETDATE(), 1)
                            ''', [aid, gp, cp, 1 if is_passed else 0, th_pf, pr_pf,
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
                        DB.execute('''
                            UPDATE SMS_StuExamMarks_Cld
                            SET gpa = ?, TotCP_Earned = ?, TotCrHr_Earned = ?, TotCrHr_Earned_NC = ?,
                                Overall_CreditPoint = ?, Overall_CrHr = ?, OGPA = ?
                            WHERE fk_stucourseallocid = ?
                        ''', [gpa, total_cp, total_cr, total_nc_cr, ov_cp, ov_cr, ogpa, c['Pk_stucourseallocid']])

                    count += 1

                flash(f"Marks successfully processed and locked for {count} student(s). Processed students are listed under Locked Student below.", "success")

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
                    DB.execute('''
                        UPDATE CLD
                        SET CLD.isStudentProcessLocked = 0
                        FROM SMS_StuExamMarks_Cld CLD
                        INNER JOIN SMS_StuCourseAllocation A ON CLD.fk_stucourseallocid = A.Pk_stucourseallocid
                        INNER JOIN SMS_DegreeCycle_Mst DC ON A.fk_degreecycleid = DC.pk_degreecycleid
                        WHERE A.fk_sturegid = ? AND A.fk_dgacasessionid = ? AND DC.fk_semesterid = ?
                    ''', [sid, session_id, class_id])
                    unlocked += 1
                flash(f"Unlocked {unlocked} student(s). They are now available in Student List for re-processing.", "success")

            return redirect(url_for('examination.marks_process_ug_mba', auto_load='1', **filters))

    elif request.args.get('auto_load') == '1':
        show_grids = True
        students, locked_students = _load_ug_mba_student_lists(filters)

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
    student_id = request.args.get('student_id')
    session_id = request.args.get('session_id')
    semester_id = request.args.get('semester_id')
    degreeyear_id = request.args.get('year_id')

    if not all([student_id, session_id, semester_id, degreeyear_id]):
        return jsonify([])

    query = '''
        SELECT A.Pk_stucourseallocid, C.coursecode, C.coursename, C.crhr_theory, C.crhr_practical
        FROM SMS_StuCourseAllocation A
        INNER JOIN SMS_Course_Mst C ON A.fk_courseid = C.pk_courseid
        INNER JOIN SMS_DegreeCycle_Mst DC ON A.fk_degreecycleid = DC.pk_degreecycleid
        WHERE A.fk_sturegid = ? AND A.fk_dgacasessionid = ? AND DC.fk_semesterid = ?
    '''
    courses = DB.fetch_all(query, [student_id, session_id, semester_id])

    alloc_ids = [str(c['Pk_stucourseallocid']) for c in courses]

    marks_dict = {}
    cld_dict = {}
    if alloc_ids:
        placeholders = ','.join(['?'] * len(alloc_ids))
        marks = DB.fetch_all(f'''
            SELECT D.fk_stucourseallocid, D.marks_obt, D.maxmarks, D.isabsentt, E.pk_examid
            FROM SMS_StuExamMarks_Dtl D
            INNER JOIN SMS_DgExam_Mst DEM ON D.fk_dgexammapid = DEM.pk_dgexammapid
            INNER JOIN SMS_Exam_Mst E ON DEM.fk_examid = E.pk_examid
            WHERE D.fk_stucourseallocid IN ({placeholders})
        ''', alloc_ids)

        for m in marks:
            alloc_id = m['fk_stucourseallocid']
            marks_dict.setdefault(alloc_id, {})[m['pk_examid']] = {
                'val': m['marks_obt'],
                'absent': m['isabsentt'] == 1,
                'max': m['maxmarks'],
            }

        clds = DB.fetch_all(f'''
            SELECT CLD.fk_stucourseallocid, CLD.gp, CLD.CP, CLD.gpa, CLD.OGPA,
                   CLD.ispassed, CLD.ThPassFail, CLD.PrPassFail,
                   G1.marksgrade AS ith_grade, G2.marksgrade AS ipr_grade,
                   G3.marksgrade AS eth_grade, G4.marksgrade AS epr_grade
            FROM SMS_StuExamMarks_Cld CLD
            LEFT JOIN SMS_MarksGrade_Mst G1 ON CLD.ithgradeid = G1.pk_marksgradeid
            LEFT JOIN SMS_MarksGrade_Mst G2 ON CLD.iprgradeid = G2.pk_marksgradeid
            LEFT JOIN SMS_MarksGrade_Mst G3 ON CLD.ethgradeid = G3.pk_marksgradeid
            LEFT JOIN SMS_MarksGrade_Mst G4 ON CLD.eprgradeid = G4.pk_marksgradeid
            WHERE CLD.fk_stucourseallocid IN ({placeholders})
        ''', alloc_ids)
        for cld in clds:
            cld_dict[cld['fk_stucourseallocid']] = cld

    result = []
    for c in courses:
        alloc_id = c['Pk_stucourseallocid']
        m_data = marks_dict.get(alloc_id, {})
        cld_data = cld_dict.get(alloc_id, {})

        in_th = m_data.get(1) or m_data.get(14) or m_data.get(18) or m_data.get(13)
        in_pr = m_data.get(2) or m_data.get(16)
        ex_th = m_data.get(3) or m_data.get(15)
        ex_pr = m_data.get(7)

        def format_mark(m_obj):
            if m_obj and m_obj.get('absent'):
                return "A"
            if m_obj and m_obj['val'] is not None:
                val = float(m_obj['val'])
                max_val = float(m_obj['max'] or 0)
                if val == 0 and max_val == 0:
                    return "0.000/0"
                max_str = f"{int(max_val)}" if max_val.is_integer() else f"{max_val}"
                return f"{val:.2f}/{max_str}"
            return '0.000/0'

        gp = cld_data.get('gp')
        cp = cld_data.get('CP')
        gpa = cld_data.get('gpa')
        ogpa = cld_data.get('OGPA')
        ispassed = cld_data.get('ispassed')

        th_pf = cld_data.get('ThPassFail') or ''
        pr_pf = cld_data.get('PrPassFail') or ''
        passed_str = 'Pending'
        is_fail = False
        if ispassed is not None:
            is_fail = not bool(ispassed)
            if th_pf and pr_pf:
                passed_str = f"{th_pf} + {pr_pf} = {'P' if ispassed else 'F'}"
            else:
                passed_str = 'P' if ispassed else 'F'

        result.append({
            'coursecode': c['coursecode'],
            'coursename': c['coursename'],
            'in_th': format_mark(in_th),
            'in_pr': format_mark(in_pr),
            'ex_th': format_mark(ex_th),
            'ex_pr': format_mark(ex_pr),
            'ith_grade': (cld_data.get('ith_grade') or '').strip(),
            'ipr_grade': (cld_data.get('ipr_grade') or '').strip(),
            'eth_grade': (cld_data.get('eth_grade') or '').strip(),
            'epr_grade': (cld_data.get('epr_grade') or '').strip(),
            'gp': f"{float(gp):.3f}" if gp is not None and str(gp).strip() != '' else '',
            'cp': f"{float(cp):.2f}" if cp is not None and str(cp).strip() != '' else '',
            'gpa': f"{float(gpa):.3f}" if gpa is not None and str(gpa).strip() != '' else '',
            'ogpa': f"{float(ogpa):.3f}" if ogpa is not None and str(ogpa).strip() != '' else '0.000',
            'passed': passed_str,
            'is_fail': is_fail,
        })
    return jsonify(result)


@examination_bp.route('/api/get_college_ug_mba_degrees')
def get_college_ug_mba_degrees():
    college_id = request.args.get('college_id')
    if not college_id:
        return jsonify([])
    query = '''
        SELECT DISTINCT D.pk_degreeid as id, D.degreename as name
        FROM SMS_CollegeDegreeBranchMap_Mst M
        INNER JOIN SMS_Degree_Mst D ON M.fk_degreeid = D.pk_degreeid
        WHERE M.fk_collegeid = ? AND (D.fk_degreetypeid IN (1, 3, 5) OR D.degreename LIKE '%MBA%' OR D.degreename LIKE '%M.B.A%')
        ORDER BY D.degreename
    '''
    degrees = DB.fetch_all(query, [college_id])
    return jsonify(clean_json_data(degrees))
