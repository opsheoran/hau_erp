from flask import Blueprint, render_template, request, jsonify, session, redirect, url_for, flash
from app.db import DB
from app.models import AcademicsModel, InfrastructureModel, CourseAllocationModel, StudentModel, NavModel, RegistrarApprovalModel
from app.utils import clean_json_data
from app.blueprints.academics_report_utils import export_academic_report
from functools import wraps

course_allocation_bp = Blueprint('course_allocation', __name__)

@course_allocation_bp.before_request
def ensure_module():
    if 'user_id' not in session:
        if request.path.startswith('/academics/api/') or request.is_json:
            return jsonify({'error': 'Unauthorized'}), 401
        return redirect(url_for('auth.login'))
    session['current_module_id'] = 55

def permission_required(page_caption):
    def decorator(f):
        @wraps(f)
        def decorated_function(*args, **kwargs):
            if 'user_id' not in session:
                return redirect(url_for('auth.login'))
            perm = NavModel.check_permission(session['user_id'], session.get('selected_loc'), page_caption)
            if not perm or not perm.get('AllowView'):
                flash(f'Access Denied: You do not have View right for "{page_caption}" at this location.', 'perm_denied')
                return redirect(url_for('main.index'))
            if request.method == 'POST':
                action = (request.form.get('action') or '').strip().upper()
                write_actions = {
                    'SAVE', 'SUBMIT', 'ADD', 'CREATE', 'INSERT', 'UPDATE', 'EDIT',
                    'DELETE', 'REMOVE', 'DEALLOCATE', 'ALLOCATE', 'PROCESS', 'UNPROCESS',
                    'CANCEL', 'APPROVE', 'HOLD', 'REJECT'
                }
                if action in write_actions:
                    if action in {'DELETE', 'REMOVE'} and not perm.get('AllowDelete'):
                        flash(f'Access Denied: You do not have Delete right for "{page_caption}".', 'perm_denied')
                        return redirect(url_for('main.index'))
                    if action in {'ADD', 'CREATE', 'INSERT'} and not perm.get('AllowAdd'):
                        flash(f'Access Denied: You do not have Add right for "{page_caption}".', 'perm_denied')
                        return redirect(url_for('main.index'))
                    if action in {'SAVE', 'SUBMIT', 'UPDATE', 'EDIT', 'DEALLOCATE', 'ALLOCATE', 'PROCESS', 'UNPROCESS', 'CANCEL', 'APPROVE', 'HOLD', 'REJECT'} and not (perm.get('AllowAdd') or perm.get('AllowUpdate')):
                        flash(f'Access Denied: You do not have Add/Update right for "{page_caption}".', 'perm_denied')
                        return redirect(url_for('main.index'))
            return f(*args, **kwargs)
        return decorated_function
    return decorator

@course_allocation_bp.route('/course_allocation_ug_regular', methods=['GET', 'POST'])
@permission_required('Course Allocation For UG[Reguler]')
def course_allocation_ug_regular():
    if request.method == 'POST':
        action = request.form.get('action')
        
        if action == 'SAVE':
            filters = {
                'college_id': request.form.get('college_id'),
                'session_id': request.form.get('session_id'),
                'degree_id': request.form.get('degree_id'),
                'branch_id': request.form.get('branch_id'),
                'semester_id': request.form.get('semester_id'),
                'year': request.form.get('year'),
                'exconfig_id': request.form.get('exconfig_id')
            }
            
            # student_ids is list of selected students
            # course_ids is list of selected courses
            student_ids = request.form.getlist('student_ids')
            course_ids = request.form.getlist('course_ids')
            
            if not student_ids or not course_ids:
                flash('Please select at least one student and one course.', 'warning')
            else:
                user_id = session.get('user_id')
                success, msg = CourseAllocationModel.save_ug_regular_allocation(filters, student_ids, course_ids, user_id)
                if success:
                    flash(msg, 'success')
                else:
                    flash(msg, 'danger')

            filters['fetch'] = '1'
            return redirect(url_for('course_allocation.course_allocation_ug_regular', **filters))
            
        elif action == 'DEALLOCATE':
            sid = request.form.get('deallocate_sid')
            exconfig_id = request.form.get('exconfig_id')
            session_id = request.form.get('session_id')
            semester_id = request.form.get('semester_id')
            if sid:
                user_id = session.get('user_id')
                if CourseAllocationModel.deallocate_student_courses(
                    sid, exconfig_id, user_id, session_id=session_id, semester_id=semester_id
                ):
                    flash('Student courses deallocated successfully.', 'success')
                else:
                    flash('Error deallocating courses.', 'danger')

            redirect_filters = {
                'college_id': request.form.get('college_id'),
                'session_id': request.form.get('session_id'),
                'degree_id': request.form.get('degree_id'),
                'branch_id': request.form.get('branch_id'),
                'semester_id': request.form.get('semester_id'),
                'year': request.form.get('year'),
                'exconfig_id': request.form.get('exconfig_id'),
                'fetch': request.form.get('fetch') or '1',
            }
            return redirect(url_for('course_allocation.course_allocation_ug_regular', **{k: v for k, v in redirect_filters.items() if v}))

    filters = {
        'college_id': request.values.get('college_id') or '',
        'session_id': request.values.get('session_id') or '',
        'degree_id': request.values.get('degree_id') or '',
        'branch_id': request.values.get('branch_id') or '',
        'semester_id': request.values.get('semester_id') or '',
        'year': request.values.get('year') or '',
        'exconfig_id': request.values.get('exconfig_id') or '',
        'fetch': request.values.get('fetch') or '',
    }

    # Match live behavior: Year is derived from selected Class (Semester)
    if filters.get('semester_id') and str(filters['semester_id']) not in ('0', ''):
        year_row = DB.fetch_one("SELECT fk_degreeyearid FROM SMS_Semester_Mst WHERE pk_semesterid = ?", [filters['semester_id']])
        if year_row and year_row.get('fk_degreeyearid'):
            filters['year'] = str(year_row['fk_degreeyearid'])

    students = []
    courses = []
    allocated_students = []

    if filters.get('fetch') == '1' and all([
        filters['college_id'], filters['session_id'], filters['degree_id'], filters['semester_id']
    ]):
        students = CourseAllocationModel.get_students_for_allocation(filters)
        courses = CourseAllocationModel.get_courses_for_allocation(filters)
        allocated_students = CourseAllocationModel.get_allocated_students(filters)

    colleges = _get_colleges_for_user()

    if filters.get('degree_id') and str(filters['degree_id']) not in ('0', ''):
        semesters = DB.fetch_all("""
            SELECT DISTINCT SM.pk_semesterid AS id, LTRIM(RTRIM(SM.semester_roman)) AS name,
                   SM.semesterorder, SM.fk_degreeyearid AS year_id
            FROM SMS_DegreeCycle_Mst DC
            INNER JOIN SMS_Semester_Mst SM ON DC.fk_semesterid = SM.pk_semesterid
            WHERE DC.fk_degreeid = ?
            ORDER BY SM.semesterorder
        """, [filters['degree_id']])
    else:
        semesters = DB.fetch_all("""
            SELECT pk_semesterid AS id, LTRIM(RTRIM(semester_roman)) AS name,
                   semesterorder, fk_degreeyearid AS year_id
            FROM SMS_Semester_Mst
            WHERE semesterorder <= 8
            ORDER BY semesterorder
        """)

    years = AcademicsModel.get_degree_years()

    lookups = {
        'colleges': colleges,
        'sessions': InfrastructureModel.get_sessions(),
        'degrees': AcademicsModel.get_college_all_degrees(filters['college_id']) if filters['college_id'] else [],
        'semesters': semesters,
        'branches': AcademicsModel.get_college_degree_specializations(filters['college_id'], filters['degree_id']) if (filters['college_id'] and filters['degree_id']) else [],
        'years': years,
        'exam_configs': CourseAllocationModel.get_exam_configs(filters['degree_id'], filters['session_id'], filters['semester_id']) if filters['degree_id'] else []
    }

    return render_template('academics/course_allocation_ug_regular.html', 
                           lookups=lookups, 
                           filters=filters, 
                           students=clean_json_data(students), 
                           courses=clean_json_data(courses),
                           allocated_students=clean_json_data(allocated_students))


# ---------------------------------------------------------------------------
# Helpers for Course Allocation Tabs 12–22
# ---------------------------------------------------------------------------
def _get_colleges_for_user():
    loc_id = session.get('selected_loc')
    if loc_id:
        rows = DB.fetch_all(
            "SELECT pk_collegeid as id, collegename + ' (' + ISNULL(collegecode, '') + ')' as name FROM SMS_College_Mst WHERE fk_locid = ? ORDER BY collegename",
            [loc_id],
        )
        if rows:
            return rows
    return DB.fetch_all(
        "SELECT pk_collegeid as id, collegename + ' (' + ISNULL(collegecode, '') + ')' as name FROM SMS_College_Mst ORDER BY collegename"
    )


def _lookup_names(filters):
    def _one(sql, val):
        if not val:
            return 'All'
        r = DB.fetch_one(sql, [val])
        return (list(r.values())[0] if r else 'All') or 'All'
    return {
        'College': _one("SELECT collegename FROM SMS_College_Mst WHERE pk_collegeid = ?", filters.get('college_id')),
        'Session': _one("SELECT sessionname FROM SMS_AcademicSession_Mst WHERE pk_sessionid = ?", filters.get('session_id')),
        'Degree': _one("SELECT degreename FROM SMS_Degree_Mst WHERE pk_degreeid = ?", filters.get('degree_id')),
        'Semester': _one("SELECT semester_roman FROM SMS_Semester_Mst WHERE pk_semesterid = ?", filters.get('semester_id')),
        'Specialization': _one("SELECT Branchname FROM SMS_BranchMst WHERE Pk_BranchId = ?", filters.get('branch_id')),
        'Year': _one("SELECT degreeyear_char FROM SMS_DegreeYear_Mst WHERE pk_degreeyearid = ?", filters.get('year_id') or filters.get('year')),
    }


def _common_lookups(filters, pg_only=False):
    colleges = _get_colleges_for_user()
    cid = filters.get('college_id')
    if cid and str(cid).isdigit() and not any(int(c['id']) == int(cid) for c in colleges):
        extra = DB.fetch_one("""
            SELECT pk_collegeid as id,
                   CASE WHEN ISNULL(collegecode, '') <> '' THEN LTRIM(RTRIM(collegename)) + ' ( ' + LTRIM(RTRIM(collegecode)) + ' )'
                        ELSE LTRIM(RTRIM(collegename)) END as name
            FROM SMS_College_Mst WHERE pk_collegeid = ?
        """, [int(cid)])
        if extra:
            colleges = list(colleges) + [extra]
    did = filters.get('degree_id')
    sid = filters.get('session_id')
    semid = filters.get('semester_id')
    if cid:
        degrees = AcademicsModel.get_college_pg_degrees(cid) if pg_only else AcademicsModel.get_college_all_degrees(cid)
    else:
        degrees = []
    return {
        'colleges': colleges,
        'sessions': InfrastructureModel.get_sessions(),
        'degrees': degrees,
        'semesters': InfrastructureModel.get_all_semesters(),
        'branches': AcademicsModel.get_college_degree_specializations(cid, did) if (cid and did) else [],
        'years': AcademicsModel.get_degree_years(),
        'exam_configs': CourseAllocationModel.get_exam_configs(did, sid, semid) if did else [],
    }


# ---------------------------------------------------------------------------
# Lookup APIs for Tabs 16 & 22
# ---------------------------------------------------------------------------
@course_allocation_bp.route('/api/activity_courses/<int:act_id>')
def api_activity_courses(act_id):
    rows = DB.fetch_all(
        """
        SELECT pk_CourseActivity_Dtl_ID as id,
               ISNULL(CourseCode, '') + ' - ' + ISNULL(CourseName, '') as name,
               capacity
        FROM SMS_CourseActivity_Dtl
        WHERE fk_CourseActivityID = ?
        ORDER BY CourseOrder, CourseName
        """,
        [act_id],
    )
    return jsonify(clean_json_data(rows))


@course_allocation_bp.route('/api/nss_ncc_courses')
def api_nss_ncc_courses():
    rows = DB.fetch_all(
        """
        SELECT pk_courseid as id,
               ISNULL(coursecode, '') + ' - ' + ISNULL(coursename, '') as name
        FROM SMS_Course_Mst
        WHERE ISNULL(isobsolete, 0) = 0
          AND (coursecode LIKE '%NSS%' OR coursecode LIKE '%NCC%'
               OR coursename LIKE '%NSS%' OR coursename LIKE '%NCC%'
               OR ISNULL(isNC, 0) = 1)
        ORDER BY coursecode, coursename
        """
    )
    return jsonify(clean_json_data(rows))


# ---------------------------------------------------------------------------
# Tab 12: Course Allocation Approval For UG/PG [By Registrar]
# ---------------------------------------------------------------------------
@course_allocation_bp.route('/student_course_approval_registrar', methods=['GET', 'POST'])
@permission_required('Course Allocation Approval For UG/PG [By Registrar]')
def student_course_approval_registrar():
    user_id = session.get('user_id')
    emp_id = session.get('emp_id')

    if request.method == 'POST':
        from app.models.academics import StaffwiseApprovalHelper
        _ok, _cat, _msg = StaffwiseApprovalHelper.save_with_feedback(
            RegistrarApprovalModel,
            ('registrar_aprrovalstatus', 'registrar_approvalstatus'),
            request.form, emp_id, user_id,
            label='Registrar Approval'
        )
        flash(_msg, _cat)
        return redirect(url_for('course_allocation.student_course_approval_registrar', **request.args))

    filters = {
        'college_id': request.args.get('college_id', type=int),
        'session_id': request.args.get('session_id', type=int),
        'degree_id': request.args.get('degree_id', type=int),
        'semester_id': request.args.get('semester_id', type=int),
        'branch_id': request.args.get('branch_id', type=int),
        'exconfig_id': request.args.get('exconfig_id', type=int),
        'view': request.args.get('view'),
        'pending': request.args.get('pending'),
    }

    students = []
    pending_students = []
    if filters['view'] == '1' and all([filters['college_id'], filters['session_id'], filters['degree_id'], filters['semester_id'], filters['exconfig_id']]):
        students = RegistrarApprovalModel.get_students_for_approval(filters, emp_id)
        if filters.get('pending') == '1':
            pending_students = RegistrarApprovalModel.get_pending_students(filters, emp_id)

    lookups = _common_lookups(filters)
    return render_template(
        'academics/student_course_approval_registrar.html',
        lookups=lookups,
        filters=filters,
        students=clean_json_data(students),
        pending_students=clean_json_data(pending_students),
    )


# ---------------------------------------------------------------------------
# Tab 13: Course Allocation(HOD on Request)
# ---------------------------------------------------------------------------
@course_allocation_bp.route('/course_allocation_hod_request', methods=['GET', 'POST'])
@permission_required('Course Allocation(HOD on Request)')
def course_allocation_hod_request():
    if request.method == 'POST':
        action = (request.form.get('action') or '').strip().upper()
        filters = {
            'college_id': request.form.get('college_id'),
            'session_id': request.form.get('session_id'),
            'degree_id': request.form.get('degree_id'),
            'branch_id': request.form.get('branch_id'),
            'semester_id': request.form.get('semester_id'),
            'year': request.form.get('year'),
            'exconfig_id': request.form.get('exconfig_id'),
            'fetch': '1',
        }
        if action == 'SAVE':
            student_ids = request.form.getlist('student_ids')
            course_ids = request.form.getlist('course_ids')
            if not student_ids or not course_ids:
                flash('Please select at least one student and one course.', 'warning')
            else:
                success, msg = CourseAllocationModel.save_ug_regular_allocation(
                    filters, student_ids, course_ids, session.get('user_id')
                )
                flash(msg, 'success' if success else 'danger')
        return redirect(url_for('course_allocation.course_allocation_hod_request', **filters))

    filters = {
        'college_id': request.values.get('college_id'),
        'session_id': request.values.get('session_id'),
        'degree_id': request.values.get('degree_id'),
        'branch_id': request.values.get('branch_id'),
        'semester_id': request.values.get('semester_id'),
        'year': request.values.get('year'),
        'exconfig_id': request.values.get('exconfig_id'),
        'fetch': request.values.get('fetch'),
    }
    if filters.get('semester_id'):
        yr = DB.fetch_one("SELECT fk_degreeyearid FROM SMS_Semester_Mst WHERE pk_semesterid = ?", [filters['semester_id']])
        if yr and yr.get('fk_degreeyearid'):
            filters['year'] = str(yr['fk_degreeyearid'])

    students, courses = [], []
    if filters.get('fetch') == '1' and all([filters['college_id'], filters['session_id'], filters['degree_id']]):
        if filters.get('semester_id'):
            students = CourseAllocationModel.get_students_for_allocation(filters)
            courses = CourseAllocationModel.get_courses_for_allocation(filters)
        else:
            st_sql = """
                SELECT S.pk_sid, S.fullname,
                       COALESCE(NULLIF(LTRIM(RTRIM(S.enrollmentno)), ''), NULLIF(LTRIM(RTRIM(S.AdmissionNo)), '')) AS enrollmentno,
                       S.AdmissionNo
                FROM SMS_Student_Mst S
                WHERE S.fk_collegeid = ? AND S.fk_adm_session = ? AND S.fk_degreeid = ?
                  AND ISNULL(S.IsRegCancel, 0) = 0 AND ISNULL(S.isdgcompleted, 0) = 0
            """
            st_p = [filters['college_id'], filters['session_id'], filters['degree_id']]
            if filters.get('branch_id') and str(filters['branch_id']) != '0':
                st_sql += " AND S.fk_branchid = ?"
                st_p.append(filters['branch_id'])
            st_sql += " ORDER BY S.enrollmentno ASC, S.fullname ASC"
            students = DB.fetch_all(st_sql, st_p)
            courses = DB.fetch_all("""
                SELECT DISTINCT C.pk_courseid, LTRIM(RTRIM(C.coursecode)) AS coursecode,
                       LTRIM(RTRIM(C.coursename)) AS coursename,
                       ISNULL(C.crhr_theory, 0) AS crhr_theory,
                       ISNULL(C.crhr_practical, 0) AS crhr_practical
                FROM SMS_Course_Mst C
                INNER JOIN SMS_Course_Mst_Dtl D ON C.pk_courseid = D.fk_courseid
                WHERE D.fk_degreeid = ? AND ISNULL(C.isobsolete, 0) = 0
                  AND C.coursecode NOT LIKE '%deleted%'
                ORDER BY coursecode ASC
            """, [filters['degree_id']])

    lookups = _common_lookups(filters)
    return render_template(
        'academics/course_allocation_hod_request.html',
        lookups=lookups,
        filters=filters,
        students=clean_json_data(students),
        courses=clean_json_data(courses),
    )


# ---------------------------------------------------------------------------
# Tab 14: Compartment & Year Back
# ---------------------------------------------------------------------------
@course_allocation_bp.route('/compartment_year_back', methods=['GET', 'POST'])
@permission_required('Compartment & Year Back')
def compartment_year_back():
    if request.method == 'POST':
        action = (request.form.get('action') or '').strip().upper()
        if action == 'SAVE':
            target_session = request.form.get('target_session_id')
            target_sem = request.form.get('target_semester_id')
            target_exconfig = request.form.get('target_exconfig_id')
            exam_type = (request.form.get('exam_type') or 'Compartmental').strip()
            src_session = request.form.get('session_id')
            pairs = request.form.getlist('stu_course_pairs')
            user_id = session.get('user_id')

            if not all([target_session, target_sem, target_exconfig]) or not pairs:
                flash('Please select target Session, Class, Exam Config and at least one student course.', 'warning')
            else:
                dc = DB.fetch_one(
                    "SELECT TOP 1 pk_degreecycleid FROM SMS_DegreeCycle_Mst WHERE fk_degreeid = ? AND fk_semesterid = ? ORDER BY pk_degreecycleid DESC",
                    [request.form.get('degree_id'), target_sem],
                )
                dc_id = dc['pk_degreecycleid'] if dc else None
                is_yb = 1 if exam_type.lower() == 'yearback' else 0
                is_bl = 1 if not is_yb else 0
                saved = 0
                for pair in pairs:
                    parts = pair.split(':')
                    if len(parts) != 2:
                        continue
                    sid, cid = parts[0], parts[1]
                    exists = DB.fetch_one(
                        "SELECT Pk_stucourseallocid FROM SMS_StuCourseAllocation WHERE fk_sturegid = ? AND fk_courseid = ? AND fk_dgacasessionid = ? AND fk_exconfigid = ?",
                        [sid, cid, target_session, target_exconfig],
                    )
                    if not exists:
                        cinfo = DB.fetch_one(
                            "SELECT ISNULL(crhr_theory,0) th, ISNULL(crhr_practical,0) pr, fk_coursetypeid FROM SMS_Course_Mst WHERE pk_courseid = ?",
                            [cid],
                        ) or {}
                        DB.execute(
                            """
                            INSERT INTO SMS_StuCourseAllocation (
                                fk_sturegid, fk_courseid, fk_degreecycleid_alloc, fk_degreecycleid,
                                fk_dgacasessionid_alloc, fk_dgacasessionid, backlogfor_sessionid,
                                isbacklog, isyearback, AllocDate, fk_exconfigid,
                                crhrth, crhrpr, fk_coursetypeid, LastUpdated, Lastupdatedby
                            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, GETDATE(), ?, ?, ?, ?, GETDATE(), ?)
                            """,
                            [
                                sid, cid, dc_id, dc_id,
                                target_session, target_session, src_session,
                                is_bl, is_yb, target_exconfig,
                                cinfo.get('th', 0), cinfo.get('pr', 0), cinfo.get('fk_coursetypeid'), user_id,
                            ],
                        )
                        saved += 1
                flash(f'Saved {saved} {exam_type} course allocation(s) successfully!', 'success')

        return redirect(url_for(
            'course_allocation.compartment_year_back',
            college_id=request.form.get('college_id', ''),
            session_id=request.form.get('session_id', ''),
            degree_id=request.form.get('degree_id', ''),
            semester_id=request.form.get('semester_id', ''),
            branch_id=request.form.get('branch_id', ''),
            exconfig_id=request.form.get('exconfig_id', ''),
            exam_type=request.form.get('exam_type', ''),
            view='1',
        ))

    filters = {
        'college_id': request.args.get('college_id', type=int),
        'session_id': request.args.get('session_id', type=int),
        'degree_id': request.args.get('degree_id', type=int),
        'semester_id': request.args.get('semester_id', type=int),
        'branch_id': request.args.get('branch_id', type=int),
        'exconfig_id': request.args.get('exconfig_id', type=int),
        'exam_type': request.args.get('exam_type', ''),
        'view': request.args.get('view', ''),
    }

    records = []
    if filters['view'] == '1' and all([filters['college_id'], filters['session_id'], filters['degree_id'], filters['semester_id']]):
        sql = """
            SELECT TOP 250
                S.pk_sid,
                COALESCE(NULLIF(LTRIM(RTRIM(S.enrollmentno)), ''), NULLIF(LTRIM(RTRIM(S.AdmissionNo)), '')) AS AdmissionNo,
                S.fullname,
                C.pk_courseid,
                C.coursecode,
                C.coursename,
                ISNULL(SCA.isbacklog, 0) AS isbacklog,
                ISNULL(SCA.isyearback, 0) AS isyearback,
                ISNULL(SCA.ispassed, 0) AS ispassed
            FROM SMS_StuCourseAllocation SCA
            INNER JOIN SMS_Student_Mst S ON SCA.fk_sturegid = S.pk_sid
            INNER JOIN SMS_Course_Mst C ON SCA.fk_courseid = C.pk_courseid
            LEFT JOIN SMS_DegreeCycle_Mst DC ON SCA.fk_degreecycleid = DC.pk_degreecycleid
            WHERE S.fk_collegeid = ? AND SCA.fk_dgacasessionid = ? AND S.fk_degreeid = ?
              AND DC.fk_semesterid = ?
              AND (ISNULL(SCA.ispassed, 0) = 0 OR ISNULL(SCA.isbacklog, 0) = 1 OR ISNULL(SCA.isyearback, 0) = 1)
        """
        params = [filters['college_id'], filters['session_id'], filters['degree_id'], filters['semester_id']]
        if filters.get('branch_id'):
            sql += " AND S.fk_branchid = ?"
            params.append(filters['branch_id'])
        if filters.get('exconfig_id'):
            sql += " AND SCA.fk_exconfigid = ?"
            params.append(filters['exconfig_id'])
        sql += " ORDER BY S.fullname, C.coursecode"
        records = DB.fetch_all(sql, params)

    lookups = _common_lookups(filters)
    return render_template(
        'academics/compartment_year_back.html',
        lookups=lookups,
        filters=filters,
        records=clean_json_data(records),
    )


# ---------------------------------------------------------------------------
# Tab 15: Course Allocation Report-Regular
# ---------------------------------------------------------------------------
@course_allocation_bp.route('/course_allocation_report_regular', methods=['GET', 'POST'])
@permission_required('Course Allocation Report-Regular')
def course_allocation_report_regular():
    filters = {
        'college_id': request.values.get('college_id', type=int),
        'session_id': request.values.get('session_id', type=int),
        'degree_id': request.values.get('degree_id', type=int),
        'semester_id': request.values.get('semester_id', type=int),
        'branch_id': request.values.get('branch_id', type=int),
        'year_id': request.values.get('year_id', type=int),
        'rpt_format': request.values.get('rpt_format', '3'),
    }

    if request.method == 'POST' or request.args.get('export') == '1':
        sql = """
            SELECT TOP 1500
                COALESCE(NULLIF(LTRIM(RTRIM(S.enrollmentno)), ''), NULLIF(LTRIM(RTRIM(S.AdmissionNo)), '')) AS AdmissionNo,
                S.fullname,
                ISNULL(B.Branchname, '-') AS Branchname,
                C.coursecode,
                C.coursename,
                CAST(ISNULL(SCA.crhrth, 0) AS VARCHAR) + '+' + CAST(ISNULL(SCA.crhrpr, 0) AS VARCHAR) AS credits
            FROM SMS_StuCourseAllocation SCA
            INNER JOIN SMS_Student_Mst S ON SCA.fk_sturegid = S.pk_sid
            INNER JOIN SMS_Course_Mst C ON SCA.fk_courseid = C.pk_courseid
            LEFT JOIN SMS_DegreeCycle_Mst DC ON SCA.fk_degreecycleid = DC.pk_degreecycleid
            LEFT JOIN SMS_BranchMst B ON S.fk_branchid = B.Pk_BranchId
            WHERE ISNULL(SCA.isbacklog, 0) = 0 AND ISNULL(SCA.isyearback, 0) = 0
        """
        params = []
        if filters['college_id']:
            sql += " AND S.fk_collegeid = ?"
            params.append(filters['college_id'])
        if filters['session_id']:
            sql += " AND SCA.fk_dgacasessionid = ?"
            params.append(filters['session_id'])
        if filters['degree_id']:
            sql += " AND S.fk_degreeid = ?"
            params.append(filters['degree_id'])
        if filters['semester_id']:
            sql += " AND DC.fk_semesterid = ?"
            params.append(filters['semester_id'])
        if filters['branch_id']:
            sql += " AND S.fk_branchid = ?"
            params.append(filters['branch_id'])
        sql += " ORDER BY S.fullname, C.coursecode"
        data = DB.fetch_all(sql, params)
        meta = _lookup_names(filters)
        rows = [
            [i, r['AdmissionNo'] or '', r['fullname'] or '', r['Branchname'] or '', r['coursecode'] or '', r['coursename'] or '', r['credits'] or '0+0']
            for i, r in enumerate(data, 1)
        ]
        return export_academic_report(
            title='STUDENT COURSE ALLOCATION REPORT (REGULAR)',
            subtitle=f"College: {meta['College']} | Session: {meta['Session']} | Degree: {meta['Degree']} | Class: {meta['Semester']}",
            filters_meta=meta,
            headers=['S.No.', 'Admission No.', 'Student Name', 'Specialization', 'Course Code', 'Course Name', 'Cr Hr (T+P)'],
            rows=rows,
            rpt_format=filters['rpt_format'],
            filename_base='Course_Allocation_Report_Regular',
            landscape_mode=True,
            col_width_ratios=[0.06, 0.13, 0.20, 0.16, 0.11, 0.25, 0.09],
        )

    lookups = _common_lookups(filters)
    return render_template('academics/course_allocation_report_regular.html', lookups=lookups, filters=filters)


# ---------------------------------------------------------------------------
# Tab 16: Activity Allocation
# ---------------------------------------------------------------------------
@course_allocation_bp.route('/activity_allocation', methods=['GET', 'POST'])
@permission_required('Activity Allocation')
def activity_allocation():
    if request.method == 'POST':
        action = (request.form.get('action') or '').strip().upper()
        filters = {
            'college_id': request.form.get('college_id', type=int),
            'session_id': request.form.get('session_id', type=int),
            'degree_id': request.form.get('degree_id', type=int),
            'semester_id': request.form.get('semester_id', type=int),
            'branch_id': request.form.get('branch_id', type=int),
            'activity_id': request.form.get('activity_id', type=int),
            'course_act_id': request.form.get('course_act_id', type=int),
            'exconfig_id': request.form.get('exconfig_id', type=int),
            'view': '1',
        }
        if action == 'SAVE':
            student_ids = request.form.getlist('student_ids')
            selected_ids = set(request.form.getlist('alloc_ids'))
            user_id = str(session.get('user_id') or '')
            if not all([filters['course_act_id'], filters['semester_id'], filters['session_id']]):
                flash('Please select Activity, Course Activity, Session and Class.', 'warning')
            else:
                for sid in student_ids:
                    exists = DB.fetch_one(
                        """
                        SELECT TOP 1 fk_sid FROM SMS_StuCourseAcitivity_Alloc
                        WHERE fk_sid = ? AND fk_CourseActivity_Dtl_ID = ? AND fk_Semid = ? AND fk_sessionid = ?
                        """,
                        [sid, filters['course_act_id'], filters['semester_id'], filters['session_id']],
                    )
                    if sid in selected_ids and not exists:
                        DB.execute(
                            """
                            INSERT INTO SMS_StuCourseAcitivity_Alloc
                                (fk_sid, fk_CourseActivity_Dtl_ID, fk_Semid, fk_sessionid, fk_exconfigid, Inserted_Date, fk_userid, fk_stuid)
                            VALUES (?, ?, ?, ?, ?, GETDATE(), ?, ?)
                            """,
                            [sid, filters['course_act_id'], filters['semester_id'], filters['session_id'], filters['exconfig_id'], user_id, str(sid)],
                        )
                    elif sid not in selected_ids and exists:
                        DB.execute(
                            """
                            DELETE FROM SMS_StuCourseAcitivity_Alloc
                            WHERE fk_sid = ? AND fk_CourseActivity_Dtl_ID = ? AND fk_Semid = ? AND fk_sessionid = ?
                            """,
                            [sid, filters['course_act_id'], filters['semester_id'], filters['session_id']],
                        )
                flash('Activity allocation updated successfully!', 'success')
        return redirect(url_for('course_allocation.activity_allocation', **{k: v for k, v in filters.items() if v is not None}))

    filters = {
        'college_id': request.args.get('college_id', type=int),
        'session_id': request.args.get('session_id', type=int),
        'degree_id': request.args.get('degree_id', type=int),
        'semester_id': request.args.get('semester_id', type=int),
        'branch_id': request.args.get('branch_id', type=int),
        'activity_id': request.args.get('activity_id', type=int),
        'course_act_id': request.args.get('course_act_id', type=int),
        'exconfig_id': request.args.get('exconfig_id', type=int),
        'view': request.args.get('view', ''),
        'print': request.args.get('print', ''),
    }

    students = []
    if (filters['view'] == '1' or filters['print'] == '1') and all([filters['college_id'], filters['session_id'], filters['degree_id'], filters['semester_id']]):
        sql = """
            SELECT DISTINCT TOP 500
                S.pk_sid,
                COALESCE(NULLIF(LTRIM(RTRIM(S.enrollmentno)), ''), NULLIF(LTRIM(RTRIM(S.AdmissionNo)), '')) AS AdmissionNo,
                LTRIM(RTRIM(ISNULL(S.fullname, ''))) AS fullname,
                ISNULL(B.Branchname, '-') AS Branchname,
                CASE WHEN ACT_SEL.fk_sid IS NOT NULL THEN 1 ELSE 0 END AS is_allocated,
                ISNULL(CUR_ACT.act_label, '') AS current_activity
            FROM SMS_Student_Mst S
            INNER JOIN SMS_StuCourseAllocation SCA ON S.pk_sid = SCA.fk_sturegid
            LEFT JOIN SMS_DegreeCycle_Mst DC ON SCA.fk_degreecycleid = DC.pk_degreecycleid
            LEFT JOIN SMS_BranchMst B ON S.fk_branchid = B.Pk_BranchId
            LEFT JOIN SMS_StuCourseAcitivity_Alloc ACT_SEL
              ON ACT_SEL.fk_sid = S.pk_sid
             AND ACT_SEL.fk_sessionid = ?
             AND ACT_SEL.fk_Semid = ?
             AND (? IS NULL OR ACT_SEL.fk_CourseActivity_Dtl_ID = ?)
            OUTER APPLY (
                SELECT TOP 1 LTRIM(RTRIM(ISNULL(D.CourseCode, ''))) + ' || ' + LTRIM(RTRIM(ISNULL(D.CourseName, ''))) AS act_label
                FROM SMS_StuCourseAcitivity_Alloc A2
                INNER JOIN SMS_CourseActivity_Dtl D ON A2.fk_CourseActivity_Dtl_ID = D.pk_CourseActivity_Dtl_ID
                WHERE A2.fk_sid = S.pk_sid AND A2.fk_sessionid = ? AND A2.fk_Semid = ?
                ORDER BY A2.Inserted_Date DESC
            ) CUR_ACT
            WHERE S.fk_collegeid = ? AND SCA.fk_dgacasessionid = ? AND S.fk_degreeid = ?
              AND DC.fk_semesterid = ?
        """
        params = [
            filters['session_id'], filters['semester_id'],
            filters['course_act_id'], filters['course_act_id'],
            filters['session_id'], filters['semester_id'],
            filters['college_id'], filters['session_id'], filters['degree_id'], filters['semester_id'],
        ]
        if filters.get('branch_id'):
            sql += " AND S.fk_branchid = ?"
            params.append(filters['branch_id'])
        if filters.get('exconfig_id'):
            sql += " AND SCA.fk_exconfigid = ?"
            params.append(filters['exconfig_id'])
        sql += " ORDER BY AdmissionNo ASC, fullname ASC"
        students = DB.fetch_all(sql, params)

    if filters['print'] == '1':
        meta = _lookup_names(filters)
        act_name = ''
        if filters.get('course_act_id'):
            ar = DB.fetch_one("SELECT CourseCode + ' - ' + CourseName AS nm FROM SMS_CourseActivity_Dtl WHERE pk_CourseActivity_Dtl_ID = ?", [filters['course_act_id']])
            act_name = ar['nm'] if ar else ''
        meta['Course Activity'] = act_name or 'All'
        rows = [
            [i, s['AdmissionNo'] or '', s['fullname'] or '', s['Branchname'] or '', 'Allocated' if s['is_allocated'] else 'Not Allocated']
            for i, s in enumerate(students, 1)
        ]
        return export_academic_report(
            title='STUDENT ACTIVITY ALLOCATION LIST',
            subtitle=f"College: {meta['College']} | Session: {meta['Session']} | Activity: {meta['Course Activity']}",
            filters_meta=meta,
            headers=['S.No.', 'Admission No.', 'Student Name', 'Specialization', 'Status'],
            rows=rows,
            rpt_format='3',
            filename_base='Student_Activity_Allocation',
            col_width_ratios=[0.08, 0.18, 0.34, 0.24, 0.16],
        )

    lookups = _common_lookups(filters)
    lookups['activities'] = DB.fetch_all(
        """
        SELECT M.pk_CourseActivityID as id,
               ISNULL(M.CourseActivity_Name, '') + ' (' + ISNULL(SES.sessionname, '') + ' - ' + ISNULL(SEM.semester_roman, '') + ')' as name
        FROM SMS_CourseActivity_Mst M
        LEFT JOIN SMS_AcademicSession_Mst SES ON M.sessionid = SES.pk_sessionid
        LEFT JOIN SMS_Semester_Mst SEM ON M.semesterid = SEM.pk_semesterid
        ORDER BY M.sessionid DESC, M.semesterid, M.CourseActivity_Name
        """
    )
    lookups['course_activities'] = (
        DB.fetch_all(
            "SELECT pk_CourseActivity_Dtl_ID as id, ISNULL(CourseCode,'') + ' - ' + ISNULL(CourseName,'') as name FROM SMS_CourseActivity_Dtl WHERE fk_CourseActivityID = ? ORDER BY CourseOrder, CourseName",
            [filters['activity_id']],
        )
        if filters.get('activity_id')
        else []
    )
    return render_template(
        'academics/activity_allocation.html',
        lookups=lookups,
        filters=filters,
        students=clean_json_data(students),
    )


# ---------------------------------------------------------------------------
# Tab 17: Course Allocation Report-Regular(Consolidate)
# ---------------------------------------------------------------------------
@course_allocation_bp.route('/course_allocation_report_consolidate', methods=['GET', 'POST'])
@permission_required('Course Allocation Report-Regular(Consolidate)')
def course_allocation_report_consolidate():
    filters = {
        'college_id': request.values.get('college_id', type=int),
        'session_id': request.values.get('session_id', type=int),
        'degree_id': request.values.get('degree_id', type=int),
        'semester_id': request.values.get('semester_id', type=int),
        'branch_id': request.values.get('branch_id', type=int),
        'year_id': request.values.get('year_id', type=int),
        'rpt_format': request.values.get('rpt_format', '3'),
        'report_mode': request.values.get('report_mode', 'CONSOLIDATE'),
    }

    if request.method == 'POST' or request.args.get('export') == '1':
        is_supp = filters['report_mode'].upper() == 'SUPPLEMENTARY'
        cond = "(ISNULL(SCA.IsSupplementary, 0) = 1 OR ISNULL(SCA.isbacklog, 0) = 1)" if is_supp else "(ISNULL(SCA.isbacklog, 0) = 0 AND ISNULL(SCA.isyearback, 0) = 0)"
        sql = f"""
            SELECT
                C.coursecode,
                C.coursename,
                CAST(ISNULL(C.crhr_theory, 0) AS VARCHAR) + '+' + CAST(ISNULL(C.crhr_practical, 0) AS VARCHAR) AS credits,
                COUNT(DISTINCT SCA.fk_sturegid) AS student_count,
                SUM(CASE WHEN ISNULL(APP.Registrar_AprrovalStatus, 0) = 1 THEN 1 ELSE 0 END) AS approved_count
            FROM SMS_StuCourseAllocation SCA
            INNER JOIN SMS_Student_Mst S ON SCA.fk_sturegid = S.pk_sid
            INNER JOIN SMS_Course_Mst C ON SCA.fk_courseid = C.pk_courseid
            LEFT JOIN SMS_DegreeCycle_Mst DC ON SCA.fk_degreecycleid = DC.pk_degreecycleid
            LEFT JOIN SMS_StuCourseAllocation_Approval_staffwise APP
              ON SCA.fk_sturegid = APP.fk_sturegid AND SCA.fk_courseid = APP.fk_courseid AND SCA.fk_exconfigid = APP.fk_exconfigid
            WHERE {cond}
        """
        params = []
        if filters['college_id']:
            sql += " AND S.fk_collegeid = ?"
            params.append(filters['college_id'])
        if filters['session_id']:
            sql += " AND SCA.fk_dgacasessionid = ?"
            params.append(filters['session_id'])
        if filters['degree_id']:
            sql += " AND S.fk_degreeid = ?"
            params.append(filters['degree_id'])
        if filters['semester_id']:
            sql += " AND DC.fk_semesterid = ?"
            params.append(filters['semester_id'])
        if filters['branch_id']:
            sql += " AND S.fk_branchid = ?"
            params.append(filters['branch_id'])
        sql += " GROUP BY C.coursecode, C.coursename, C.crhr_theory, C.crhr_practical ORDER BY C.coursecode"
        data = DB.fetch_all(sql, params)
        meta = _lookup_names(filters)
        total_stu = sum(int(r['student_count'] or 0) for r in data)
        total_app = sum(int(r['approved_count'] or 0) for r in data)
        rows = [
            [i, r['coursecode'] or '', r['coursename'] or '', r['credits'] or '0+0', r['student_count'] or 0, r['approved_count'] or 0]
            for i, r in enumerate(data, 1)
        ]
        ttl = 'STUDENT COURSE ALLOCATION SUMMARY (SUPPLEMENTARY)' if is_supp else 'STUDENT COURSE ALLOCATION SUMMARY (CONSOLIDATE)'
        return export_academic_report(
            title=ttl,
            subtitle=f"College: {meta['College']} | Session: {meta['Session']} | Degree: {meta['Degree']} | Class: {meta['Semester']}",
            filters_meta=meta,
            headers=['S.No.', 'Course Code', 'Course Name', 'Cr Hr (T+P)', 'Students Allocated', 'Registrar Approved'],
            rows=rows,
            totals_row=['', '', 'TOTAL', '', total_stu, total_app],
            rpt_format=filters['rpt_format'],
            filename_base='Course_Allocation_Consolidate_Report',
            right_align_cols={4, 5},
            col_width_ratios=[0.08, 0.16, 0.42, 0.12, 0.11, 0.11],
        )

    lookups = _common_lookups(filters)
    return render_template('academics/course_allocation_report_consolidate.html', lookups=lookups, filters=filters)


# ---------------------------------------------------------------------------
# Tab 18: Course Allocation Re-Appear
# ---------------------------------------------------------------------------
@course_allocation_bp.route('/course_allocation_reappear', methods=['GET', 'POST'])
@permission_required('Course Allocation Re-Appear')
def course_allocation_reappear():
    if request.method == 'POST':
        action = (request.form.get('action') or '').strip().upper()
        if action == 'SAVE':
            target_session = request.form.get('target_session_id')
            target_sem = request.form.get('target_semester_id')
            target_exconfig = request.form.get('target_exconfig_id')
            exam_type = (request.form.get('exam_type') or 'ReExamination/compartment').strip()
            src_session = request.form.get('session_id')
            pairs = request.form.getlist('stu_course_pairs')
            user_id = session.get('user_id')

            if not all([target_session, target_sem, target_exconfig]) or not pairs:
                flash('Please select target Session, Class, Exam Config and at least one student course.', 'warning')
            else:
                dc = DB.fetch_one(
                    "SELECT TOP 1 pk_degreecycleid FROM SMS_DegreeCycle_Mst WHERE fk_degreeid = ? AND fk_semesterid = ? ORDER BY pk_degreecycleid DESC",
                    [request.form.get('degree_id'), target_sem],
                )
                dc_id = dc['pk_degreecycleid'] if dc else None
                is_imp = 1 if exam_type.lower() == 'improvement' else 0
                is_reexam = 0 if is_imp else 1
                saved = 0
                for pair in pairs:
                    parts = pair.split(':')
                    if len(parts) != 2:
                        continue
                    sid, cid = parts[0], parts[1]
                    exists = DB.fetch_one(
                        "SELECT Pk_stucourseallocid FROM SMS_StuCourseAllocation WHERE fk_sturegid = ? AND fk_courseid = ? AND fk_dgacasessionid = ? AND fk_exconfigid = ?",
                        [sid, cid, target_session, target_exconfig],
                    )
                    if not exists:
                        cinfo = DB.fetch_one(
                            "SELECT ISNULL(crhr_theory,0) th, ISNULL(crhr_practical,0) pr, fk_coursetypeid FROM SMS_Course_Mst WHERE pk_courseid = ?",
                            [cid],
                        ) or {}
                        DB.execute(
                            """
                            INSERT INTO SMS_StuCourseAllocation (
                                fk_sturegid, fk_courseid, fk_degreecycleid_alloc, fk_degreecycleid,
                                fk_dgacasessionid_alloc, fk_dgacasessionid, backlogfor_sessionid,
                                isbacklog, IsReExamination, IsImprovement, AllocDate, fk_exconfigid,
                                crhrth, crhrpr, fk_coursetypeid, LastUpdated, Lastupdatedby
                            ) VALUES (?, ?, ?, ?, ?, ?, ?, 1, ?, ?, GETDATE(), ?, ?, ?, ?, GETDATE(), ?)
                            """,
                            [
                                sid, cid, dc_id, dc_id,
                                target_session, target_session, src_session,
                                is_reexam, is_imp, target_exconfig,
                                cinfo.get('th', 0), cinfo.get('pr', 0), cinfo.get('fk_coursetypeid'), user_id,
                            ],
                        )
                        saved += 1
                flash(f'Saved {saved} Re-Appear/Re-Examination course allocation(s) successfully!', 'success')

        return redirect(url_for(
            'course_allocation.course_allocation_reappear',
            college_id=request.form.get('college_id', ''),
            session_id=request.form.get('session_id', ''),
            degree_id=request.form.get('degree_id', ''),
            semester_id=request.form.get('semester_id', ''),
            branch_id=request.form.get('branch_id', ''),
            exam_type=request.form.get('exam_type', ''),
            view='1',
        ))

    filters = {
        'college_id': request.args.get('college_id', type=int),
        'session_id': request.args.get('session_id', type=int),
        'degree_id': request.args.get('degree_id', type=int),
        'semester_id': request.args.get('semester_id', type=int),
        'branch_id': request.args.get('branch_id', type=int),
        'exam_type': request.args.get('exam_type', ''),
        'view': request.args.get('view', ''),
    }

    records = []
    if filters['view'] == '1' and all([filters['college_id'], filters['session_id'], filters['degree_id'], filters['semester_id']]):
        exam_cond = " AND SCA.ispassed = 0" if (filters.get('exam_type') or '').lower() != 'improvement' else " AND SCA.ispassed = 1"
        sql = f"""
            SELECT TOP 250
                S.pk_sid,
                COALESCE(NULLIF(LTRIM(RTRIM(S.enrollmentno)), ''), NULLIF(LTRIM(RTRIM(S.AdmissionNo)), '')) AS AdmissionNo,
                LTRIM(RTRIM(ISNULL(S.fullname, ''))) AS fullname,
                C.pk_courseid,
                LTRIM(RTRIM(C.coursecode)) AS coursecode,
                LTRIM(RTRIM(C.coursename)) AS coursename,
                ISNULL(SCA.isbacklog, 0) AS isbacklog,
                ISNULL(SCA.IsReExamination, 0) AS isreexam,
                ISNULL(SCA.IsImprovement, 0) AS isimprove
            FROM SMS_StuCourseAllocation SCA
            INNER JOIN SMS_Student_Mst S ON SCA.fk_sturegid = S.pk_sid
            INNER JOIN SMS_Course_Mst C ON SCA.fk_courseid = C.pk_courseid
            LEFT JOIN SMS_DegreeCycle_Mst DC ON SCA.fk_degreecycleid = DC.pk_degreecycleid
            WHERE S.fk_collegeid = ? AND SCA.fk_dgacasessionid = ? AND S.fk_degreeid = ?
              AND DC.fk_semesterid = ?
              {exam_cond}
        """
        params = [filters['college_id'], filters['session_id'], filters['degree_id'], filters['semester_id']]
        if filters.get('branch_id'):
            sql += " AND S.fk_branchid = ?"
            params.append(filters['branch_id'])
        sql += " ORDER BY AdmissionNo ASC, C.coursecode ASC"
        records = DB.fetch_all(sql, params)

    lookups = _common_lookups(filters, pg_only=True)
    return render_template(
        'academics/course_allocation_reappear.html',
        lookups=lookups,
        filters=filters,
        records=clean_json_data(records),
    )


# ---------------------------------------------------------------------------
# Tab 19: Course Allocation Report-Compart
# ---------------------------------------------------------------------------
@course_allocation_bp.route('/course_allocation_report_compart', methods=['GET', 'POST'])
@permission_required('Course Allocation Report-Compart')
def course_allocation_report_compart():
    filters = {
        'college_id': request.values.get('college_id', type=int),
        'session_id': request.values.get('session_id', type=int),
        'degree_id': request.values.get('degree_id', type=int),
        'semester_id': request.values.get('semester_id', type=int),
        'branch_id': request.values.get('branch_id', type=int),
        'year_id': request.values.get('year_id', type=int),
        'rpt_format': request.values.get('rpt_format', '3'),
    }

    if request.method == 'POST' or request.args.get('export') == '1':
        sql = """
            SELECT TOP 1500
                COALESCE(NULLIF(LTRIM(RTRIM(S.enrollmentno)), ''), NULLIF(LTRIM(RTRIM(S.AdmissionNo)), '')) AS AdmissionNo,
                S.fullname,
                ISNULL(B.Branchname, '-') AS Branchname,
                C.coursecode,
                C.coursename,
                CASE
                    WHEN ISNULL(SCA.isyearback, 0) = 1 THEN 'Year Back'
                    WHEN ISNULL(SCA.IsSupplementary, 0) = 1 THEN 'Supplementary'
                    WHEN ISNULL(SCA.IsImprovement, 0) = 1 THEN 'Improvement'
                    ELSE 'Compartment / Back'
                END AS alloc_type
            FROM SMS_StuCourseAllocation SCA
            INNER JOIN SMS_Student_Mst S ON SCA.fk_sturegid = S.pk_sid
            INNER JOIN SMS_Course_Mst C ON SCA.fk_courseid = C.pk_courseid
            LEFT JOIN SMS_DegreeCycle_Mst DC ON SCA.fk_degreecycleid = DC.pk_degreecycleid
            LEFT JOIN SMS_BranchMst B ON S.fk_branchid = B.Pk_BranchId
            WHERE (ISNULL(SCA.isbacklog, 0) = 1 OR ISNULL(SCA.isyearback, 0) = 1
                   OR ISNULL(SCA.IsReExamination, 0) = 1 OR ISNULL(SCA.IsSupplementary, 0) = 1)
        """
        params = []
        if filters['college_id']:
            sql += " AND S.fk_collegeid = ?"
            params.append(filters['college_id'])
        if filters['session_id']:
            sql += " AND SCA.fk_dgacasessionid = ?"
            params.append(filters['session_id'])
        if filters['degree_id']:
            sql += " AND S.fk_degreeid = ?"
            params.append(filters['degree_id'])
        if filters['semester_id']:
            sql += " AND DC.fk_semesterid = ?"
            params.append(filters['semester_id'])
        if filters['branch_id']:
            sql += " AND S.fk_branchid = ?"
            params.append(filters['branch_id'])
        sql += " ORDER BY S.fullname, C.coursecode"
        data = DB.fetch_all(sql, params)
        meta = _lookup_names(filters)
        rows = [
            [i, r['AdmissionNo'] or '', r['fullname'] or '', r['Branchname'] or '', r['coursecode'] or '', r['coursename'] or '', r['alloc_type'] or '']
            for i, r in enumerate(data, 1)
        ]
        return export_academic_report(
            title='STUDENT COURSE ALLOCATION REPORT (COMPARTMENTAL / YEAR BACK)',
            subtitle=f"College: {meta['College']} | Session: {meta['Session']} | Degree: {meta['Degree']} | Class: {meta['Semester']}",
            filters_meta=meta,
            headers=['S.No.', 'Admission No.', 'Student Name', 'Specialization', 'Course Code', 'Course Name', 'Category'],
            rows=rows,
            rpt_format=filters['rpt_format'],
            filename_base='Course_Allocation_Report_Compart',
            landscape_mode=True,
            col_width_ratios=[0.06, 0.13, 0.20, 0.16, 0.11, 0.22, 0.12],
        )

    lookups = _common_lookups(filters)
    return render_template('academics/course_allocation_report_compart.html', lookups=lookups, filters=filters)


# ---------------------------------------------------------------------------
# Tab 20: Course Offer And Teacher Course Assignment Report(For HOD)
# ---------------------------------------------------------------------------
@course_allocation_bp.route('/teacher_course_assignment_report_hod', methods=['GET', 'POST'])
@permission_required('Course Offer And Teacher Course Assignment Report(For HOD)')
def teacher_course_assignment_report_hod():
    filters = {
        'college_id': request.values.get('college_id', type=int),
        'session_id': request.values.get('session_id', type=int),
        'degree_id': request.values.get('degree_id', type=int),
        'semester_id': request.values.get('semester_id', type=int),
        'branch_id': request.values.get('branch_id', type=int),
        'coursetype': (request.values.get('coursetype') or '').strip(),
        'batch_id': request.values.get('batch_id', type=int),
        'rpt_format': request.values.get('rpt_format', '3'),
    }

    if request.method == 'POST' or request.args.get('export') == '1':
        sql = """
            SELECT TOP 1500
                ISNULL(E.empcode, '') AS empcode,
                ISNULL(E.empname, ISNULL(M.otherteacher, '-')) AS teacher_name,
                C.coursecode,
                C.coursename,
                CAST(ISNULL(C.crhr_theory, 0) AS VARCHAR) + '+' + CAST(ISNULL(C.crhr_practical, 0) AS VARCHAR) AS credits,
                CASE WHEN M.coursetype = 'P' THEN 'Practical' ELSE 'Theory' END AS ctype,
                ISNULL(BD.name_of_batch, 'ALL') AS batch_name,
                CASE WHEN ISNULL(D.IsMainTeacher, 0) = 1 THEN 'Main Teacher' ELSE 'Co-Teacher' END AS role_name
            FROM SMS_TCourseAlloc_Mst M
            INNER JOIN SMS_TCourseAlloc_Dtl D ON M.pk_tcourseallocid = D.fk_tcourseallocid
            INNER JOIN SMS_Course_Mst C ON D.fk_courseid = C.pk_courseid
            LEFT JOIN SAL_Employee_Mst E ON M.fk_employeeid = E.pk_empid
            LEFT JOIN SMS_Batch_Dtl BD ON M.fk_batchdtlid = BD.pk_batchdtl
            WHERE ISNULL(D.Isactive, 1) = 1
        """
        params = []
        if filters['college_id']:
            sql += " AND M.fk_collegeid = ?"
            params.append(filters['college_id'])
        if filters['session_id']:
            sql += " AND M.fk_sessionid = ?"
            params.append(filters['session_id'])
        if filters['degree_id']:
            sql += " AND M.fk_degreeid = ?"
            params.append(filters['degree_id'])
        if filters['semester_id']:
            sql += " AND M.fk_semesterid = ?"
            params.append(filters['semester_id'])
        if filters['branch_id']:
            sql += " AND M.fk_branchid = ?"
            params.append(filters['branch_id'])
        if filters['coursetype'] in ('T', 'P'):
            sql += " AND M.coursetype = ?"
            params.append(filters['coursetype'])
        if filters['batch_id']:
            sql += " AND M.fk_batchdtlid = ?"
            params.append(filters['batch_id'])
        sql += " ORDER BY E.empname, C.coursecode"
        data = DB.fetch_all(sql, params)
        meta = _lookup_names(filters)
        if filters['coursetype']:
            meta['Type'] = 'Theory' if filters['coursetype'] == 'T' else 'Practical'
        rows = [
            [
                i,
                f"{r['empcode']} - {r['teacher_name']}".strip(' -'),
                r['coursecode'] or '',
                r['coursename'] or '',
                r['credits'] or '0+0',
                r['ctype'] or '',
                r['batch_name'] or 'ALL',
                r['role_name'] or '',
            ]
            for i, r in enumerate(data, 1)
        ]
        return export_academic_report(
            title='COURSE OFFER AND TEACHER COURSE ASSIGNMENT REPORT',
            subtitle=f"College: {meta['College']} | Session: {meta['Session']} | Degree: {meta['Degree']} | Class: {meta['Semester']}",
            filters_meta=meta,
            headers=['S.No.', 'Teacher', 'Course Code', 'Course Name', 'Cr Hr', 'Type', 'Batch', 'Role'],
            rows=rows,
            rpt_format=filters['rpt_format'],
            filename_base='Teacher_Course_Assignment_Report_HOD',
            landscape_mode=True,
            col_width_ratios=[0.05, 0.22, 0.11, 0.27, 0.08, 0.08, 0.09, 0.10],
        )

    lookups = _common_lookups(filters)
    return render_template('academics/teacher_course_assignment_report_hod.html', lookups=lookups, filters=filters)


# ---------------------------------------------------------------------------
# Tab 21: Course Allocation Report-Regular(Consolidate-PG)
# ---------------------------------------------------------------------------
@course_allocation_bp.route('/course_allocation_report_consolidate_pg', methods=['GET', 'POST'])
@permission_required('Course Allocation Report-Regular(Consolidate-PG)')
def course_allocation_report_consolidate_pg():
    filters = {
        'college_id': request.values.get('college_id', type=int),
        'session_id': request.values.get('session_id', type=int),
        'degree_id': request.values.get('degree_id', type=int),
        'semester_id': request.values.get('semester_id', type=int),
        'branch_id': request.values.get('branch_id', type=int),
        'year_id': request.values.get('year_id', type=int),
        'courseplan': (request.values.get('courseplan') or '1').strip(),
        'rpt_format': request.values.get('rpt_format', '3'),
    }

    if request.method == 'POST' or request.args.get('export') == '1':
        cp_mode = filters['courseplan']
        cp_clause = (
            "AND EXISTS (SELECT 1 FROM Sms_course_Approval CA WHERE CA.fk_sturegid = S.pk_sid)"
            if cp_mode == '1'
            else "AND NOT EXISTS (SELECT 1 FROM Sms_course_Approval CA WHERE CA.fk_sturegid = S.pk_sid)"
        )
        sql = f"""
            SELECT
                C.coursecode,
                C.coursename,
                ISNULL(B.Branchname, '-') AS Branchname,
                CAST(ISNULL(C.crhr_theory, 0) AS VARCHAR) + '+' + CAST(ISNULL(C.crhr_practical, 0) AS VARCHAR) AS credits,
                COUNT(DISTINCT SCA.fk_sturegid) AS student_count
            FROM SMS_StuCourseAllocation SCA
            INNER JOIN SMS_Student_Mst S ON SCA.fk_sturegid = S.pk_sid
            INNER JOIN SMS_Degree_Mst DEG ON S.fk_degreeid = DEG.pk_degreeid
            LEFT JOIN SMS_DegreeType_Mst DT ON DEG.fk_degreetypeid = DT.pk_degreetypeid
            INNER JOIN SMS_Course_Mst C ON SCA.fk_courseid = C.pk_courseid
            LEFT JOIN SMS_DegreeCycle_Mst DC ON SCA.fk_degreecycleid = DC.pk_degreecycleid
            LEFT JOIN SMS_BranchMst B ON S.fk_branchid = B.Pk_BranchId
            WHERE (ISNULL(DEG.isphd, 0) = 1 OR UPPER(ISNULL(DT.isug, '')) IN ('M', 'P'))
              AND ISNULL(SCA.isbacklog, 0) = 0
              {cp_clause}
        """
        params = []
        if filters['college_id']:
            sql += " AND S.fk_collegeid = ?"
            params.append(filters['college_id'])
        if filters['session_id']:
            sql += " AND SCA.fk_dgacasessionid = ?"
            params.append(filters['session_id'])
        if filters['degree_id']:
            sql += " AND S.fk_degreeid = ?"
            params.append(filters['degree_id'])
        if filters['semester_id']:
            sql += " AND DC.fk_semesterid = ?"
            params.append(filters['semester_id'])
        if filters['branch_id']:
            sql += " AND S.fk_branchid = ?"
            params.append(filters['branch_id'])
        sql += " GROUP BY C.coursecode, C.coursename, B.Branchname, C.crhr_theory, C.crhr_practical ORDER BY B.Branchname, C.coursecode"
        data = DB.fetch_all(sql, params)
        meta = _lookup_names(filters)
        meta['Course Plan'] = 'Course Plan' if cp_mode == '1' else 'No Course Plan'
        total_stu = sum(int(r['student_count'] or 0) for r in data)
        rows = [
            [i, r['Branchname'] or '', r['coursecode'] or '', r['coursename'] or '', r['credits'] or '0+0', r['student_count'] or 0]
            for i, r in enumerate(data, 1)
        ]
        return export_academic_report(
            title='PG/PHD STUDENT COURSE ALLOCATION SUMMARY (CONSOLIDATE)',
            subtitle=f"College: {meta['College']} | Session: {meta['Session']} | Mode: {meta['Course Plan']}",
            filters_meta=meta,
            headers=['S.No.', 'Specialization', 'Course Code', 'Course Name', 'Cr Hr (T+P)', 'Students Allocated'],
            rows=rows,
            totals_row=['', '', '', 'TOTAL', '', total_stu],
            rpt_format=filters['rpt_format'],
            filename_base='Course_Allocation_Consolidate_PG_Report',
            right_align_cols={5},
            col_width_ratios=[0.07, 0.22, 0.14, 0.35, 0.10, 0.12],
        )

    lookups = _common_lookups(filters, pg_only=True)
    return render_template('academics/course_allocation_report_consolidate_pg.html', lookups=lookups, filters=filters)


# ---------------------------------------------------------------------------
# Tab 22: NSS/NCC Course updation
# ---------------------------------------------------------------------------
@course_allocation_bp.route('/nss_ncc_course_updation', methods=['GET', 'POST'])
@permission_required('NSS/NCC Course updation')
def nss_ncc_course_updation():
    if request.method == 'POST':
        action = (request.form.get('action') or '').strip().upper()
        filters = {
            'college_id': request.form.get('college_id', type=int),
            'session_id': request.form.get('session_id', type=int),
            'degree_id': request.form.get('degree_id', type=int),
            'semester_id': request.form.get('semester_id', type=int),
            'exconfig_id': request.form.get('exconfig_id', type=int),
            'course_id': request.form.get('course_id', type=int),
            'view': '1',
        }
        if action in ('SAVE', 'UPDATE'):
            student_ids = request.form.getlist('student_ids')
            checked_ids = set(request.form.getlist('assigned_ids'))
            user_id = session.get('user_id')
            cid = filters['course_id']
            if not all([cid, filters['session_id'], filters['degree_id'], filters['semester_id'], filters['exconfig_id']]):
                flash('Please select all mandatory filters including NSS/NCC Course.', 'warning')
            else:
                dc = DB.fetch_one(
                    "SELECT TOP 1 pk_degreecycleid FROM SMS_DegreeCycle_Mst WHERE fk_degreeid = ? AND fk_semesterid = ? ORDER BY pk_degreecycleid DESC",
                    [filters['degree_id'], filters['semester_id']],
                )
                dc_id = dc['pk_degreecycleid'] if dc else None
                cinfo = DB.fetch_one(
                    "SELECT ISNULL(crhr_theory,0) th, ISNULL(crhr_practical,0) pr, fk_coursetypeid FROM SMS_Course_Mst WHERE pk_courseid = ?",
                    [cid],
                ) or {}
                added, removed = 0, 0
                for sid in student_ids:
                    exists = DB.fetch_one(
                        "SELECT Pk_stucourseallocid FROM SMS_StuCourseAllocation WHERE fk_sturegid = ? AND fk_courseid = ? AND fk_dgacasessionid = ? AND fk_exconfigid = ?",
                        [sid, cid, filters['session_id'], filters['exconfig_id']],
                    )
                    if sid in checked_ids and not exists:
                        DB.execute(
                            """
                            INSERT INTO SMS_StuCourseAllocation (
                                fk_sturegid, fk_courseid, fk_degreecycleid_alloc, fk_degreecycleid,
                                fk_dgacasessionid_alloc, fk_dgacasessionid, AllocDate, fk_exconfigid,
                                crhrth, crhrpr, fk_coursetypeid, LastUpdated, Lastupdatedby
                            ) VALUES (?, ?, ?, ?, ?, ?, GETDATE(), ?, ?, ?, ?, GETDATE(), ?)
                            """,
                            [
                                sid, cid, dc_id, dc_id,
                                filters['session_id'], filters['session_id'], filters['exconfig_id'],
                                cinfo.get('th', 0), cinfo.get('pr', 0), cinfo.get('fk_coursetypeid'), user_id,
                            ],
                        )
                        added += 1
                    elif sid not in checked_ids and exists:
                        DB.execute(
                            "DELETE FROM SMS_StuCourseAllocation WHERE Pk_stucourseallocid = ?",
                            [exists['Pk_stucourseallocid']],
                        )
                        removed += 1
                flash(f'NSS/NCC course assignment updated (Added: {added}, Removed: {removed}).', 'success')
        return redirect(url_for('course_allocation.nss_ncc_course_updation', **{k: v for k, v in filters.items() if v is not None}))

    filters = {
        'college_id': request.args.get('college_id', type=int),
        'session_id': request.args.get('session_id', type=int),
        'degree_id': request.args.get('degree_id', type=int),
        'semester_id': request.args.get('semester_id', type=int),
        'exconfig_id': request.args.get('exconfig_id', type=int),
        'course_id': request.args.get('course_id', type=int),
        'view': request.args.get('view', ''),
    }

    students = []
    if filters['view'] == '1' and all([filters['college_id'], filters['session_id'], filters['degree_id'], filters['semester_id'], filters['exconfig_id'], filters['course_id']]):
        students = DB.fetch_all(
            """
            SELECT DISTINCT TOP 300
                S.pk_sid,
                COALESCE(NULLIF(LTRIM(RTRIM(S.enrollmentno)), ''), NULLIF(LTRIM(RTRIM(S.AdmissionNo)), '')) AS AdmissionNo,
                S.fullname,
                CASE WHEN NC.Pk_stucourseallocid IS NOT NULL THEN 1 ELSE 0 END AS is_assigned
            FROM SMS_Student_Mst S
            INNER JOIN SMS_StuCourseAllocation SCA ON S.pk_sid = SCA.fk_sturegid
            LEFT JOIN SMS_DegreeCycle_Mst DC ON SCA.fk_degreecycleid = DC.pk_degreecycleid
            LEFT JOIN SMS_StuCourseAllocation NC
              ON NC.fk_sturegid = S.pk_sid
             AND NC.fk_courseid = ?
             AND NC.fk_dgacasessionid = ?
             AND NC.fk_exconfigid = ?
            WHERE S.fk_collegeid = ? AND SCA.fk_dgacasessionid = ? AND S.fk_degreeid = ?
              AND DC.fk_semesterid = ? AND SCA.fk_exconfigid = ?
            ORDER BY S.fullname
            """,
            [
                filters['course_id'], filters['session_id'], filters['exconfig_id'],
                filters['college_id'], filters['session_id'], filters['degree_id'],
                filters['semester_id'], filters['exconfig_id'],
            ],
        )

    lookups = _common_lookups(filters)
    lookups['nss_courses'] = DB.fetch_all(
        """
        SELECT pk_courseid as id, ISNULL(coursecode,'') + ' - ' + ISNULL(coursename,'') as name
        FROM SMS_Course_Mst
        WHERE ISNULL(isobsolete, 0) = 0
          AND (coursecode LIKE '%NSS%' OR coursecode LIKE '%NCC%'
               OR coursename LIKE '%NSS%' OR coursename LIKE '%NCC%'
               OR ISNULL(isNC, 0) = 1)
        ORDER BY coursecode, coursename
        """
    )
    return render_template(
        'academics/nss_ncc_course_updation.html',
        lookups=lookups,
        filters=filters,
        students=clean_json_data(students),
    )
