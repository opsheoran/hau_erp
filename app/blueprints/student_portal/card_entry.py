from flask import render_template, request, session, redirect, url_for, flash
from app.blueprints.student_portal import student_portal_bp, student_login_required
from app.db import DB


def _resolve_active_exconfig(degree_id, session_id, semester_id, student_id=None):
    """Resolve the active Exam Config ID for this student's degree/session/semester."""
    if student_id:
        existing = DB.fetch_scalar("""
            SELECT TOP 1 fk_exconfigid
            FROM SMS_StuCourseAllocation
            WHERE fk_sturegid = ? AND fk_dgacasessionid = ? AND fk_exconfigid IS NOT NULL
            ORDER BY Pk_stucourseallocid DESC
        """, [student_id, session_id])
        if existing:
            return int(existing)

    # Check peers in the exact same degree + session + semester
    if degree_id and session_id and semester_id:
        peer = DB.fetch_scalar("""
            SELECT TOP 1 A.fk_exconfigid
            FROM SMS_StuCourseAllocation A
            INNER JOIN SMS_DegreeCycle_Mst DC ON A.fk_degreecycleid = DC.pk_degreecycleid
            WHERE A.fk_dgacasessionid = ? AND DC.fk_degreeid = ? AND DC.fk_semesterid = ?
              AND A.fk_exconfigid IS NOT NULL
            GROUP BY A.fk_exconfigid
            ORDER BY COUNT(*) DESC
        """, [session_id, degree_id, semester_id])
        if peer:
            return int(peer)

    # Fallback to SMS_ExamConfig_Mst (odd semester -> Jul-Dec / Aug-Jan, even -> Jan-Jun / Feb-Jul)
    if degree_id and session_id:
        is_odd = bool(int(semester_id or 1) % 2 == 1)
        cfg = DB.fetch_scalar("""
            SELECT TOP 1 pk_exconfigid
            FROM SMS_ExamConfig_Mst
            WHERE fk_degreeid = ? AND fk_sessionid = ? AND ISNULL(isactive, 1) = 1
            ORDER BY CASE
                WHEN ? = 1 AND fk_monthid_from >= 7 THEN 0
                WHEN ? = 0 AND fk_monthid_from <= 6 THEN 0
                ELSE 1
            END, pk_exconfigid DESC
        """, [degree_id, session_id, 1 if is_odd else 0, 1 if is_odd else 0])
        if cfg:
            return int(cfg)
    return 0


def _get_credit_limits(degree_id, semester_id):
    row = DB.fetch_one("""
        SELECT TOP 1 T.crhrmin, T.crhrmax
        FROM SMS_Degreewise_crhr DC
        INNER JOIN SMS_Degreewise_crhr_Trn T ON DC.pk_degreewise_crhr = T.fk_degreewise_crhr
        WHERE DC.fk_degreeid = ? AND DC.fk_semesterid = ?
    """, [degree_id, semester_id])
    min_cr = int(row['crhrmin']) if (row and row.get('crhrmin') is not None) else 9
    max_cr = int(row['crhrmax']) if (row and row.get('crhrmax') is not None) else 22
    return min_cr, max_cr


def _get_card_approval_summary(student_id, session_id, degcycle_id, is_pg):
    """Aggregate approval progress across ALL current-semester allocated courses."""
    row = DB.fetch_one("""
        SELECT
            COUNT(DISTINCT A.Pk_stucourseallocid) AS total_courses,
            SUM(CASE WHEN ISNULL(APP.Adv_AprrovalStatus, 0) = 1 THEN 1 ELSE 0 END) AS adv_ok,
            SUM(CASE WHEN ISNULL(APP.Teacher_AprrovalStatus, 0) = 1 THEN 1 ELSE 0 END) AS teach_ok,
            SUM(CASE WHEN ISNULL(APP.DSW_AprrovalStatus, 0) = 1 THEN 1 ELSE 0 END) AS dsw_ok,
            SUM(CASE WHEN ISNULL(APP.Lib_AprrovalStatus, 0) = 1 THEN 1 ELSE 0 END) AS lib_ok,
            SUM(CASE WHEN ISNULL(APP.fee_AprrovalStatus, 0) = 1 THEN 1 ELSE 0 END) AS fee_ok,
            SUM(CASE WHEN ISNULL(APP.Dean_AprrovalStatus, 0) = 1 THEN 1 ELSE 0 END) AS dean_ok,
            SUM(CASE WHEN ISNULL(APP.Deanpgs_AprrovalStatus, 0) = 1 THEN 1 ELSE 0 END) AS deanpgs_ok,
            SUM(CASE WHEN ISNULL(APP.Registrar_AprrovalStatus, 0) = 1 THEN 1 ELSE 0 END) AS reg_ok
        FROM SMS_StuCourseAllocation A
        OUTER APPLY (
            SELECT TOP 1 *
            FROM SMS_StuCourseAllocation_Approval_staffwise S
            WHERE S.fk_stucourseallocid = A.Pk_stucourseallocid
               OR (S.fk_sturegid = A.fk_sturegid AND S.fk_courseid = A.fk_courseid AND S.fk_exconfigid = A.fk_exconfigid)
            ORDER BY CASE WHEN S.fk_stucourseallocid = A.Pk_stucourseallocid THEN 0 ELSE 1 END,
                     S.Pk_stucoursealloc_staffid DESC
        ) APP
        WHERE A.fk_sturegid = ? AND A.fk_dgacasessionid = ?
          AND (? IS NULL OR A.fk_degreecycleid_alloc = ?)
    """, [student_id, session_id, degcycle_id, degcycle_id]) or {}

    tot = int(row.get('total_courses') or 0)

    def _stage(label, ok_cnt, na=False):
        if na:
            return {'label': label, 'status': 'N/A', 'cls': 'na'}
        if tot > 0 and ok_cnt >= tot:
            return {'label': label, 'status': 'Approved', 'cls': 'approved'}
        if ok_cnt > 0:
            return {'label': label, 'status': f'Partial ({ok_cnt}/{tot})', 'cls': 'partial'}
        return {'label': label, 'status': 'Pending', 'cls': 'pending'}

    return [
        _stage('Advisor', int(row.get('adv_ok') or 0)),
        _stage('Teacher', int(row.get('teach_ok') or 0)),
        _stage('DSW', int(row.get('dsw_ok') or 0)),
        _stage('Library', int(row.get('lib_ok') or 0)),
        _stage('Fee', int(row.get('fee_ok') or 0)),
        _stage('College Dean', int(row.get('dean_ok') or 0)),
        _stage('Dean PGS', int(row.get('deanpgs_ok') or 0), na=(not is_pg)),
        _stage('Registrar', int(row.get('reg_ok') or 0)),
    ]


def _load_card_entry_courses(student_id, student):
    """Build categorized course lists for Card Entry (supports both PG POW and UG offered/allocated)."""
    curr_session = student['fk_curr_session']
    curr_dc = student['fk_degreecycleidcurrent']
    major_college = student['fk_collegeid']
    degree_id = student['fk_degreeid']
    sem_id = student['fk_semesterid']

    advisory = DB.fetch_all('''
        SELECT D.fk_statusid, D.fk_deptid
        FROM SMS_Advisory_Committee_Mst M
        INNER JOIN SMS_Advisory_Committee_Dtl D ON M.pk_adcid = D.fk_adcid
        WHERE M.fk_stid = ?
    ''', [student_id])

    minor_dept = next((a['fk_deptid'] for a in advisory if a['fk_statusid'] == 3), None)
    support_dept = next((a['fk_deptid'] for a in advisory if a['fk_statusid'] == 4), None)

    def get_dept_college(dept_id):
        if not dept_id:
            return None
        branch = DB.fetch_one('SELECT Pk_BranchId FROM SMS_BranchMst WHERE fk_deptidDdo = ?', [dept_id])
        if branch:
            col = DB.fetch_one('''
                SELECT TOP 1 M.fk_CollegeId
                FROM SMS_CollegeDegreeBranchMap_dtl D
                INNER JOIN SMS_CollegeDegreeBranchMap_Mst M ON D.fk_Coldgbrmapid = M.PK_Coldgbrid
                WHERE D.fk_branchid = ? AND M.fk_Degreeid = ?
            ''', [branch['Pk_BranchId'], degree_id])
            if col:
                return col['fk_CollegeId']
        return None

    minor_college = get_dept_college(minor_dept) or major_college
    support_college = get_dept_college(support_dept) or major_college

    # 1. Courses defined in student's approved Programme of Work (PG/PhD)
    pow_courses = DB.fetch_all('''
        SELECT SCA.pk_stucourseapprove, C.pk_courseid, C.coursecode, C.coursename,
               SCA.crhrth AS master_th, SCA.crhrpr AS master_pr,
               LTRIM(RTRIM(ISNULL(SCA.courseplan, ''))) AS courseplan,
               ISNULL(C.isNC, 0) AS isNC
        FROM Sms_course_Approval SCA
        INNER JOIN SMS_Course_Mst C ON SCA.fk_courseid = C.pk_courseid
        WHERE SCA.fk_sturegid = ? AND LTRIM(RTRIM(ISNULL(SCA.courseplan, ''))) != 'CP'
    ''', [student_id])

    # 2. Student's current-session allocations
    allocations = DB.fetch_all('''
        SELECT A.Pk_stucourseallocid, A.fk_courseid, A.isbacklog, A.isstudentApproved, A.fk_coursetypeid,
               A.crhrth, A.crhrpr, A.crhrth1, A.crhrpr1
        FROM SMS_StuCourseAllocation A
        WHERE A.fk_sturegid = ? AND A.fk_dgacasessionid = ?
          AND (? IS NULL OR A.fk_degreecycleid_alloc = ?)
    ''', [student_id, curr_session, curr_dc, curr_dc])

    alloc_map = {int(a['fk_courseid']): a for a in allocations}

    # Courses already passed in previous attempts (cannot re-register unless already allocated)
    passed_rows = DB.fetch_all(
        "SELECT DISTINCT fk_courseid FROM SMS_StuCourseAllocation WHERE fk_sturegid = ? AND ISNULL(ispassed, 0) = 1",
        [student_id],
    )
    passed_ids = {int(r['fk_courseid']) for r in passed_rows}

    major_courses = []
    minor_courses = []
    support_courses = []
    nc_courses = []
    deficiency_courses = []
    back_courses = []

    processed_course_ids = set()
    course_meta_map = {}  # course_id -> metadata needed for INSERT/UPDATE on POST

    cp_to_type = {'MA': 1, 'MI': 2, 'SU': 7, 'NC': 9, 'CP': 9, 'DF': 36}

    for p in pow_courses:
        c_id = int(p['pk_courseid'])
        cp = (p['courseplan'] or '').strip().upper()
        alloc = alloc_map.get(c_id)

        if c_id in passed_ids and not alloc and 'thesis' not in (p['coursecode'] or '').lower():
            continue

        target_college = major_college
        if cp == 'MI':
            target_college = minor_college
        elif cp == 'SU':
            target_college = support_college

        is_offered = DB.fetch_one('''
            SELECT TOP 1 1
            FROM SMS_CourseAllocationSemesterwiseByHOD M
            INNER JOIN SMS_CourseAllocationSemesterwiseByHOD_Dtl D ON M.Pk_courseallocid = D.fk_courseallocid
            LEFT JOIN SMS_Course_Mst_Dtl CDTL ON D.fk_courseid = CDTL.fk_courseid AND CDTL.fk_degreeid = ?
            WHERE M.fk_dgacasessionid = ? AND M.fk_collegeid = ? AND D.fk_courseid = ?
              AND ISNULL(D.courseActive, 0) = 1
              AND (? IS NULL OR CDTL.fk_semesterid IS NULL OR (CDTL.fk_semesterid % 2) = (? % 2))
        ''', [degree_id, curr_session, target_college, c_id, sem_id, sem_id])

        is_thesis = 'thesis' in (p['coursecode'] or '').lower() or 'thesis' in (p['coursename'] or '').lower()
        if not is_offered and not alloc and not is_thesis:
            continue

        processed_course_ids.add(c_id)

        crhr_th = p['master_th'] if p['master_th'] is not None else 0
        crhr_pr = p['master_pr'] if p['master_pr'] is not None else 0
        if alloc and alloc.get('crhrth1') is not None:
            crhr_th = alloc['crhrth1']
        if alloc and alloc.get('crhrpr1') is not None:
            crhr_pr = alloc['crhrpr1']

        is_nc = False if is_thesis else bool(p['isNC'])
        ctype_id = (alloc['fk_coursetypeid'] if (alloc and alloc.get('fk_coursetypeid')) else cp_to_type.get(cp, 1))
        is_checked = bool(alloc and (alloc.get('isstudentApproved') in (1, True, None)))

        c = {
            'pk_courseid': c_id,
            'Pk_stucourseallocid': alloc['Pk_stucourseallocid'] if alloc else None,
            'coursecode': p['coursecode'],
            'coursename': p['coursename'],
            'crhr_theory': int(crhr_th or 0),
            'crhr_practical': int(crhr_pr or 0),
            'master_th': int(p['master_th'] or 0),
            'master_pr': int(p['master_pr'] or 0),
            'fk_coursetypeid': ctype_id,
            'isbacklog': bool(alloc['isbacklog']) if alloc else False,
            'isstudentApproved': bool(alloc['isstudentApproved']) if alloc else False,
            'isNC': is_nc,
            'is_thesis': is_thesis,
            'cr_text': f"{int(crhr_th or 0)} + {int(crhr_pr or 0)}",
            'total_cr': 0 if is_nc else (int(crhr_th or 0) + int(crhr_pr or 0)),
            'checked': 'checked' if is_checked else '',
        }
        course_meta_map[c_id] = c

        if c['isbacklog']:
            back_courses.append(c)
        elif cp == 'MA' or is_thesis:
            major_courses.append(c)
        elif cp == 'MI':
            minor_courses.append(c)
        elif cp == 'SU':
            support_courses.append(c)
        elif is_nc or cp in ('NC', 'CP'):
            nc_courses.append(c)
        elif cp == 'DF':
            deficiency_courses.append(c)
        else:
            major_courses.append(c)

    # 3. Guarantee display of any allocated courses for THIS session that weren't in POW (covers all UG students + extra PG courses)
    for a in allocations:
        c_id = int(a['fk_courseid'])
        if c_id in processed_course_ids:
            continue
        cd = DB.fetch_one(
            "SELECT coursecode, coursename, crhr_theory, crhr_practical, ISNULL(isNC, 0) AS isNC FROM SMS_Course_Mst WHERE pk_courseid = ?",
            [c_id],
        )
        if not cd:
            continue
        processed_course_ids.add(c_id)
        crhr_th = a['crhrth1'] if a.get('crhrth1') is not None else (a['crhrth'] if a.get('crhrth') is not None else cd['crhr_theory'])
        crhr_pr = a['crhrpr1'] if a.get('crhrpr1') is not None else (a['crhrpr'] if a.get('crhrpr') is not None else cd['crhr_practical'])
        is_thesis = 'thesis' in (cd['coursecode'] or '').lower() or 'thesis' in (cd['coursename'] or '').lower()
        is_nc = False if is_thesis else bool(cd['isNC'])
        is_checked = a.get('isstudentApproved') in (1, True, None)

        c = {
            'pk_courseid': c_id,
            'Pk_stucourseallocid': a['Pk_stucourseallocid'],
            'coursecode': cd['coursecode'],
            'coursename': cd['coursename'],
            'crhr_theory': int(crhr_th or 0),
            'crhr_practical': int(crhr_pr or 0),
            'master_th': int(cd['crhr_theory'] or 0),
            'master_pr': int(cd['crhr_practical'] or 0),
            'fk_coursetypeid': a['fk_coursetypeid'] or (9 if is_nc else 1),
            'isbacklog': bool(a['isbacklog']),
            'isstudentApproved': bool(a['isstudentApproved']),
            'isNC': is_nc,
            'is_thesis': is_thesis,
            'cr_text': f"{int(crhr_th or 0)} + {int(crhr_pr or 0)}",
            'total_cr': 0 if is_nc else (int(crhr_th or 0) + int(crhr_pr or 0)),
            'checked': 'checked' if is_checked else '',
        }
        course_meta_map[c_id] = c

        if c['isbacklog']:
            back_courses.append(c)
        elif c['fk_coursetypeid'] == 1 or is_thesis:
            major_courses.append(c)
        elif c['fk_coursetypeid'] == 2:
            minor_courses.append(c)
        elif c['fk_coursetypeid'] == 7:
            support_courses.append(c)
        elif c['fk_coursetypeid'] == 36:
            deficiency_courses.append(c)
        elif c['fk_coursetypeid'] == 9 or is_nc:
            nc_courses.append(c)
        else:
            major_courses.append(c)

    # 4. UG fallback: if student has no POW and no pre-allocated courses yet, load HOD-offered courses for this college/degree/semester
    if not pow_courses and not allocations and major_college and degree_id and curr_session and sem_id:
        ug_offered = DB.fetch_all('''
            SELECT DISTINCT C.pk_courseid, C.coursecode, C.coursename,
                   ISNULL(C.crhr_theory, 0) AS crhr_theory,
                   ISNULL(C.crhr_practical, 0) AS crhr_practical,
                   ISNULL(C.isNC, 0) AS isNC
            FROM SMS_CourseAllocationSemesterwiseByHOD M
            INNER JOIN SMS_CourseAllocationSemesterwiseByHOD_Dtl D ON M.Pk_courseallocid = D.fk_courseallocid
            INNER JOIN SMS_Course_Mst C ON D.fk_courseid = C.pk_courseid
            INNER JOIN SMS_Course_Mst_Dtl CDTL ON C.pk_courseid = CDTL.fk_courseid
            WHERE M.fk_dgacasessionid = ? AND M.fk_collegeid = ?
              AND CDTL.fk_degreeid = ? AND CDTL.fk_semesterid = ?
              AND ISNULL(D.courseActive, 0) = 1
              AND ISNULL(CDTL.isactive, 1) = 1
            ORDER BY C.coursecode ASC
        ''', [curr_session, major_college, degree_id, sem_id])
        for u in ug_offered:
            c_id = int(u['pk_courseid'])
            if c_id in processed_course_ids or c_id in passed_ids:
                continue
            processed_course_ids.add(c_id)
            is_nc = bool(u['isNC'])
            th = int(u['crhr_theory'] or 0)
            pr = int(u['crhr_practical'] or 0)
            c = {
                'pk_courseid': c_id,
                'Pk_stucourseallocid': None,
                'coursecode': u['coursecode'],
                'coursename': u['coursename'],
                'crhr_theory': th,
                'crhr_practical': pr,
                'master_th': th,
                'master_pr': pr,
                'fk_coursetypeid': 9 if is_nc else 1,
                'isbacklog': False,
                'isstudentApproved': False,
                'isNC': is_nc,
                'is_thesis': False,
                'cr_text': f"{th} + {pr}",
                'total_cr': 0 if is_nc else (th + pr),
                'checked': '',
            }
            course_meta_map[c_id] = c
            if is_nc:
                nc_courses.append(c)
            else:
                major_courses.append(c)

    return {
        'major_courses': major_courses,
        'minor_courses': minor_courses,
        'support_courses': support_courses,
        'nc_courses': nc_courses,
        'deficiency_courses': deficiency_courses,
        'back_courses': back_courses,
        'course_meta_map': course_meta_map,
        'alloc_map': alloc_map,
    }


@student_portal_bp.route('/card_entry', methods=['GET', 'POST'])
@student_login_required
def card_entry():
    student_id = session.get('student_id')

    student = DB.fetch_one("""
        SELECT S.CardEntrySubmit, S.fullname, S.enrollmentno,
               D.degreename, ISNULL(DT.isug, 'B') AS isug,
               B.branchname, SM.semester_roman,
               LTRIM(RTRIM(ISNULL(SM.semester_char, SM.semester_roman))) AS semester_char,
               S.fk_curr_session, S.fk_degreecycleidcurrent,
               S.fk_collegeid, S.fk_degreeid, DC.fk_semesterid, S.fk_branchid
        FROM SMS_Student_Mst S
        LEFT JOIN SMS_DegreeCycle_Mst DC ON S.fk_degreecycleidcurrent = DC.pk_degreecycleid
        LEFT JOIN SMS_Degree_Mst D ON S.fk_degreeid = D.pk_degreeid
        LEFT JOIN SMS_DegreeType_Mst DT ON D.fk_degreetypeid = DT.pk_degreetypeid
        LEFT JOIN SMS_BranchMst B ON S.fk_branchid = B.Pk_BranchId
        LEFT JOIN SMS_Semester_Mst SM ON DC.fk_semesterid = SM.pk_semesterid
        WHERE S.pk_sid = ?
    """, [student_id])

    if not student:
        flash('Student details not found.', 'danger')
        return redirect(url_for('student_portal.dashboard'))

    curr_session = student['fk_curr_session']
    curr_dc = student['fk_degreecycleidcurrent']
    is_pg = (student.get('isug') or 'B').strip().upper() in ('M', 'P')
    is_submitted = bool(student.get('CardEntrySubmit') == 1)
    min_cr, max_cr = _get_credit_limits(student['fk_degreeid'], student['fk_semesterid'])

    data = _load_card_entry_courses(student_id, student)

    if request.method == 'POST':
        if is_submitted:
            flash('Card Entry has already been submitted and is locked.', 'warning')
            return redirect(url_for('student_portal.card_entry'))

        action = (request.form.get('action') or 'SAVE').strip().upper()
        raw_selected = request.form.getlist('chkcourse')
        selected_cids = []
        for v in raw_selected:
            try:
                cid = int(v)
                if cid in data['course_meta_map'] and cid not in selected_cids:
                    selected_cids.append(cid)
            except (TypeError, ValueError):
                continue

        if not selected_cids:
            flash('Please select at least one course before saving or submitting Card Entry.', 'warning')
            return redirect(url_for('student_portal.card_entry'))

        # Parse edited credit hours for thesis/custom credit courses & compute credit total
        parsed_credits = {}
        total_credits = 0
        has_thesis_selected = False
        for cid in selected_cids:
            meta = data['course_meta_map'][cid]
            th = meta['crhr_theory']
            pr = meta['crhr_practical']
            raw_cr = (request.form.get(f'crhr_{cid}') or '').strip()
            if raw_cr and '+' in raw_cr:
                parts = raw_cr.split('+', 1)
                try:
                    th = max(0, int(float(parts[0].strip())))
                    pr = max(0, int(float(parts[1].strip())))
                except (TypeError, ValueError):
                    pass
            parsed_credits[cid] = (th, pr)
            if meta.get('is_thesis'):
                has_thesis_selected = True
            if not meta.get('isNC'):
                total_credits += (th + pr)

        # Enforce credit hour limits on final submit (allow PG thesis-only semesters below min_cr)
        if action == 'SUBMIT' and not has_thesis_selected:
            if total_credits < min_cr or total_credits > max_cr:
                flash(
                    f'Selected Credit Hours ({total_credits}) must be between Min ({min_cr}) and Max ({max_cr}) Credit Hours before final submission.',
                    'danger',
                )
                return redirect(url_for('student_portal.card_entry'))

        exconfig_id = _resolve_active_exconfig(student['fk_degreeid'], curr_session, student['fk_semesterid'], student_id)
        if not exconfig_id and any(cid not in data['alloc_map'] for cid in selected_cids):
            flash('Active Exam Configuration is not set for your degree and session. Please contact the Dean Office.', 'danger')
            return redirect(url_for('student_portal.card_entry'))

        selected_set = set(selected_cids)
        stu_tag = str(student_id)[:8]

        # 1. Insert or Update selected courses in SMS_StuCourseAllocation
        for cid in selected_cids:
            meta = data['course_meta_map'][cid]
            th, pr = parsed_credits[cid]
            alloc = data['alloc_map'].get(cid)
            if alloc:
                DB.execute("""
                    UPDATE SMS_StuCourseAllocation
                    SET isstudentApproved = 1,
                        stuapprovedDate = GETDATE(),
                        crhrth1 = ?,
                        crhrpr1 = ?,
                        LastUpdated = GETDATE(),
                        Lastupdatedby = ?
                    WHERE Pk_stucourseallocid = ? AND fk_sturegid = ?
                """, [th, pr, stu_tag, alloc['Pk_stucourseallocid'], student_id])
            else:
                DB.execute("""
                    INSERT INTO SMS_StuCourseAllocation (
                        fk_sturegid, fk_courseid, fk_degreecycleid_alloc, fk_degreecycleid,
                        fk_dgacasessionid_alloc, fk_dgacasessionid,
                        ispassed, isbacklog, isyearback, trialorder, AllocDate,
                        fk_exconfigid, isstudentApproved, stuapprovedDate,
                        IsCollegeApproved, IsAllowed, Remarks,
                        LastUpdated, Lastupdatedby, fk_coursetypeid,
                        crhrth, crhrpr, Allocated_By_Stud, crhrth1, crhrpr1
                    ) VALUES (
                        ?, ?, ?, ?,
                        ?, ?,
                        0, ?, 0, 0, GETDATE(),
                        ?, 1, GETDATE(),
                        0, 0, '',
                        GETDATE(), ?, ?,
                        ?, ?, ?, ?, ?
                    )
                """, [
                    student_id, cid, curr_dc, curr_dc,
                    curr_session, curr_session,
                    1 if meta.get('isbacklog') else 0,
                    exconfig_id,
                    stu_tag, meta.get('fk_coursetypeid') or 1,
                    meta.get('master_th', th), meta.get('master_pr', pr),
                    stu_tag, th, pr,
                ])

        # 2. Remove unchecked courses (only if no marks are entered yet)
        for cid, alloc in data['alloc_map'].items():
            if cid not in selected_set:
                alloc_id = alloc['Pk_stucourseallocid']
                has_marks = DB.fetch_scalar(
                    "SELECT COUNT(*) FROM SMS_StuExamMarks_Dtl WHERE fk_stucourseallocid = ?",
                    [alloc_id],
                ) or 0
                if not has_marks:
                    DB.execute(
                        "DELETE FROM SMS_StuCourseAllocation_Approval_staffwise WHERE fk_stucourseallocid = ?",
                        [alloc_id],
                    )
                    DB.execute(
                        "DELETE FROM SMS_StuCourseAllocation WHERE Pk_stucourseallocid = ? AND fk_sturegid = ?",
                        [alloc_id, student_id],
                    )
                else:
                    DB.execute(
                        "UPDATE SMS_StuCourseAllocation SET isstudentApproved = 0, stuapprovedDate = NULL WHERE Pk_stucourseallocid = ? AND fk_sturegid = ?",
                        [alloc_id, student_id],
                    )

        if action == 'SUBMIT':
            DB.execute("UPDATE SMS_Student_Mst SET CardEntrySubmit = 1 WHERE pk_sid = ?", [student_id])
            flash('Card Entry submitted successfully! Your courses are now routed for Advisor, Teacher, DSW, Library, Fee, Dean & Registrar approval.', 'success')
        else:
            flash('Card Entry saved as draft successfully! Review your selections and click Submit when ready.', 'success')
        return redirect(url_for('student_portal.card_entry'))

    approval_stages = _get_card_approval_summary(student_id, curr_session, curr_dc, is_pg)

    return render_template(
        'student_portal/card_entry.html',
        student=student,
        is_submitted=is_submitted,
        is_pg=is_pg,
        min_cr=min_cr,
        max_cr=max_cr,
        approval_stages=approval_stages,
        major_courses=data['major_courses'],
        minor_courses=data['minor_courses'],
        support_courses=data['support_courses'],
        nc_courses=data['nc_courses'],
        deficiency_courses=data['deficiency_courses'],
        back_courses=data['back_courses'],
    )
