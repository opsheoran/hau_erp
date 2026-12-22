from flask import Blueprint, render_template, request, session, redirect, url_for, flash, jsonify

from app.utils import get_page_url

from app.models import NavModel

from functools import wraps



examination_bp = Blueprint('examination', __name__, template_folder='../../templates/examination')


def _has_examination_access():
    """Verify authenticated user has Module 56 (Examination & Results) rights (OWASP A01)."""
    uid = session.get('user_id')
    if not uid:
        return False
    from app.security import is_portal_admin
    if is_portal_admin(uid):
        return True
    loc_id = session.get('selected_loc') or ''
    try:
        rights = NavModel.get_user_page_rights(uid, loc_id)
        for r in rights:
            if str(r.get('fk_moduleId')) == '56' and r.get('AllowView'):
                return True
    except Exception:
        pass
    return False


@examination_bp.before_request
def ensure_module():
    is_api = request.path.startswith('/examination/api/') or request.is_json
    if 'user_id' not in session:
        if is_api:
            return jsonify({'error': 'Unauthorized'}), 401
        return redirect(url_for('auth.login'))
    if is_api:
        if not _has_examination_access():
            return jsonify({'error': 'Forbidden: Examination access required'}), 403
    session['current_module_id'] = 56


def permission_required(page_caption):
    def decorator(f):
        @wraps(f)
        def decorated_function(*args, **kwargs):
            if 'user_id' not in session:
                return redirect(url_for('auth.login'))
            perm = NavModel.check_permission(session.get('user_id'), session.get('selected_loc'), page_caption)
            if not perm or not perm.get('AllowView'):
                return redirect(url_for('main.index'))
            if request.method == 'POST':
                action = (request.form.get('action') or request.form.get('btnAction') or '').strip().upper()
                write_actions = {
                    'SAVE', 'SUBMIT', 'ADD', 'CREATE', 'INSERT', 'UPDATE', 'EDIT',
                    'DELETE', 'REMOVE', 'APPROVE', 'APPROVE & SUBMIT', 'UNLOCK',
                    'LOCK', 'PROCESS', 'GENERATE', 'SEND', 'COPY', 'SAVE_COURSE',
                    'DELETE_COURSE', 'SAVE_WEIGHTAGE', 'UPDATE_WEIGHTAGE'
                }
                if action in write_actions:
                    if action in {'DELETE', 'REMOVE', 'DELETE_COURSE'} and not perm.get('AllowDelete'):
                        flash('You do not have Delete permission for this page.', 'danger')
                        return redirect(url_for('main.index'))
                    if action in {'ADD', 'CREATE', 'INSERT'} and not perm.get('AllowAdd'):
                        flash('You do not have Add permission for this page.', 'danger')
                        return redirect(url_for('main.index'))
                    if action not in {'DELETE', 'REMOVE', 'DELETE_COURSE', 'ADD', 'CREATE', 'INSERT'} and not (perm.get('AllowAdd') or perm.get('AllowUpdate')):
                        flash('You do not have permission to perform this action.', 'danger')
                        return redirect(url_for('main.index'))
            return f(*args, **kwargs)
        return decorated_function
    return decorator



# --- EXAMINATION MODULE MENU CONFIGURATION ---

EXAMINATION_MENU_CONFIG = {

    'Examination Masters & Config': {

        'Config': {

            'Master and Configuration Management': [

                'Exam Master', 'Degree Exam Master', 'Degree Exam Wise Weightage',

                'Exam Config Master', 'External Examiner Detail', 'External Examiner Communication',

                'Update Weightage Post Marks Entry'

            ]

        }

    },

    'Marks Entries': {

        'Marks': {

            'Student Marks Entry(@COE)': [

                'Student Marks Entry(@COE)', 'Student Marks Entry(UG and MBA)', 

                'Student Marks Entry(ExternalUser)', 'Teacher Assigned Courses for Student Marks Entry(PG/PHD)',

                'Student Marks Entry(PG/PHD) By Teacher', 'Student Marks Entry(Re-Evaluation)',

                'Student Marks Entry (Supplementary)', 'Student Marks Entry(Revised)',

                'Student Marks Entry(Igrade)', 'Student Marks Entry(Revised PG/PHD)',

                'Student Marks Entry PG/PhD Summer', 'Student Grading (NCC/NSS)'

            ]

        }

    },

    'Post Examination Activities': {

        'Activities': {

            'Marks Entry Approval': [

                'HOD Marks Approval', 'COE Marks Approval', 'Registrar Approval',

                'DeanPGS Marks Approval'

            ],

            'Marks Process': [

                'Marks Process for UG and MBA', 'Marks Process for PG',

                'Marks Process for Summer', 'Marks Process for Supplementary'

            ],

            'Others': [

                'Grace Marks', 'RollNumber Encryption', 'Print Result Report',

                'Encrypted Roll Number Report', 'Grace Marks(Supplementary/Summer)',

                'Rechecking Status'

            ]

        }

    },

    'Results & Grade Reports': {

        'Reports': {

            'Marks Entry Status': [

                'Marks Entry Status for UG and MBA', 'Marks Entry Status For PG/PHD',

                'Marks Entry Status for Supplementary/Summer'

            ],

            'Results': [

                'Student Result for UG', 'Student Result for Supplementary',

                'Student Result for PG and MBA', 'Student Result for Summer'

            ],

            'Others': [

                'Consolidate Results', 'DMC & Notification Report', 

                'Print Degree Certificates for UG', 'Print Degree Certificates for PG',

                'Weightage Consolidate Report', 'College/Subject Wise Topper List',

                'Student Certificate Report', 'Revised & ReChecking Old_New Marks Report',

                'UMC Report'

            ]

        }

    }

}



@examination_bp.app_context_processor

def inject_examination_navigation():

    if 'user_id' not in session or str(session.get('current_module_id')) != '56':

        return dict(examination_tabs=[], examination_breadcrumb=[])



    rights = session.get('current_user_rights', [])

    allowed_pages = {r['PageName'] for r in rights if r['AllowView']}

    curr_path = request.path.rstrip('/').lower()

    

    examination_tabs = []

    examination_breadcrumb = []



    # Detect position in 4-tier structure

    for main_cat, subs in EXAMINATION_MENU_CONFIG.items():

        for sub_cat, sub_subs in subs.items():

            for folder_name, pages in sub_subs.items():

                if not pages: continue

                

                is_active_group = False

                tab_list = []

                for p_name in pages:

                    # if p_name not in allowed_pages: continue 

                    p_url = get_page_url(p_name).rstrip('/')

                    

                    # Custom alias logic for background pages

                    is_current = (curr_path == p_url.lower())

                    if not is_current and p_name == 'COE Marks Approval' and 'coe_approval_form' in curr_path:

                        is_current = True

                    if not is_current and p_name == 'DeanPGS Marks Approval' and 'deanpgs_approval_form' in curr_path:

                        is_current = True

                        

                    active = is_current

                    tab_list.append({'name': p_name, 'url': p_url, 'active': active})

                    if active:

                        is_active_group = True

                        examination_breadcrumb = [main_cat, folder_name, p_name]

                

                if is_active_group:

                    examination_tabs = tab_list

                    break

            if examination_tabs: break

        if examination_tabs: break



    return dict(examination_tabs=examination_tabs, examination_breadcrumb=examination_breadcrumb)



@examination_bp.route('/exam_generic/<path:page_name>')
def generic_page_handler(page_name):
    if not _has_examination_access():
        return redirect(url_for('main.index'))
    return render_template('examination/generic_page.html', title=page_name)



# Import routes down here to avoid circular dependencies

from app.blueprints.examination import exam_master

from app.blueprints.examination import degree_exam_master

from app.blueprints.examination import exam_config_master

from app.blueprints.examination import degree_exam_wise_weightage

from app.blueprints.examination import external_examiner_detail

from app.blueprints.examination import update_weightage_post_marks_entry

from app.blueprints.examination import external_examiner_communication

from app.blueprints.examination import student_marks_entry_coe

from app.blueprints.examination import student_marks_entry_ug

from app.blueprints.examination import student_marks_entry_pg_phd

from app.blueprints.examination import student_marks_entry_re_evaluation

from app.blueprints.examination import student_marks_entry_supplementary

from app.blueprints.examination import student_marks_entry_external_user

from app.blueprints.examination import teacher_assigned_courses_pgphd

from app.blueprints.examination import student_marks_entry_revised

from app.blueprints.examination import student_marks_entry_igrade

from app.blueprints.examination import student_marks_entry_revised_pg_phd

from app.blueprints.examination import student_marks_entry_pg_phd_summer

from app.blueprints.examination import student_marks_entry_ncc_nss

from app.blueprints.examination import hod_marks_approval

from app.blueprints.examination import coe_marks_approval

from app.blueprints.examination import registrar_marks_approval

from app.blueprints.examination import deanpgs_marks_approval

from app.blueprints.examination import marks_process_ug_mba


from app.blueprints.examination import marks_process_pg_phd

def _handle_special_marks_process(mode):
    """Shared handler for Summer (A.IsSummer=1) and Supplementary (A.IsSupplementary=1) marks processing."""
    from app.db import DB
    loc_id = session.get('selected_loc', '')
    flag_col = 'IsSummer' if mode == 'summer' else 'IsSupplementary'
    colleges = DB.fetch_all(
        "SELECT pk_collegeid as id, collegename + ' (' + ISNULL(collegecode, '') + ')' as name FROM SMS_College_Mst WHERE fk_locid = ? ORDER BY collegename",
        [loc_id]
    ) if loc_id else DB.fetch_all(
        "SELECT pk_collegeid as id, collegename + ' (' + ISNULL(collegecode, '') + ')' as name FROM SMS_College_Mst ORDER BY collegename"
    )
    filters = {
        'college_id': request.args.get('college_id') or request.form.get('college_id', ''),
        'session_id': request.args.get('session_id') or request.form.get('session_id', ''),
        'degree_id': request.args.get('degree_id') or request.form.get('degree_id', ''),
        'class_id': request.args.get('class_id') or request.form.get('class_id', ''),
        'department_id': request.args.get('department_id') or request.form.get('department_id', ''),
        'year_id': request.args.get('year_id') or request.form.get('year_id', ''),
        'exam_config_id': request.args.get('exam_config_id') or request.form.get('exam_config_id', ''),
        'rpt_format': request.args.get('rpt_format') or request.form.get('rpt_format', 'pdf'),
    }
    degrees = []
    if filters['college_id']:
        degrees = DB.fetch_all("""
            SELECT DISTINCT D.pk_degreeid as id, D.degreename as name
            FROM SMS_CollegeDegreeBranchMap_Mst M
            INNER JOIN SMS_Degree_Mst D ON M.fk_degreeid = D.pk_degreeid
            WHERE M.fk_collegeid = ? AND D.degreename NOT LIKE '%---%'
            ORDER BY D.degreename
        """, [filters['college_id']])
    exam_configs = []
    if filters['degree_id'] and filters['session_id']:
        from app.models.examination import ExaminationModel
        exam_configs = ExaminationModel.get_formatted_exam_configs(filters['degree_id'], filters['session_id'])
    lookups = {
        'colleges': colleges,
        'sessions': DB.fetch_all("SELECT pk_sessionid as id, sessionname as name FROM SMS_AcademicSession_Mst ORDER BY sessionorder DESC"),
        'degrees': degrees,
        'classes': DB.fetch_all("SELECT pk_semesterid as id, semester_roman as name FROM SMS_Semester_Mst ORDER BY semesterorder"),
        'semesters': DB.fetch_all("SELECT pk_semesterid as id, semester_roman as name FROM SMS_Semester_Mst ORDER BY semesterorder"),
        'departments': DB.fetch_all("SELECT pk_deptid as id, description as name FROM Department_Mst ORDER BY description"),
        'years': DB.fetch_all("SELECT pk_degreeyearid as id, degreeyear_char as name FROM SMS_DegreeYear_Mst ORDER BY dgyearorder"),
        'exam_configs': exam_configs,
    }
    students = []
    if request.method == 'POST':
        action = (request.form.get('action') or '').strip().upper()
        if action == 'GET_STUDENTS':
            if all([filters['college_id'], filters['session_id'], filters['degree_id'], filters['class_id'], filters['year_id']]):
                rows = DB.fetch_all(f"""
                    SELECT DISTINCT S.pk_sid, S.fullname, S.enrollmentno, S.AdmissionNo
                    FROM SMS_Student_Mst S
                    INNER JOIN SMS_StuCourseAllocation A ON S.pk_sid = A.fk_sturegid
                    INNER JOIN SMS_DegreeCycle_Mst DC ON A.fk_degreecycleid = DC.pk_degreecycleid
                    WHERE S.fk_collegeid = ? AND A.fk_dgacasessionid = ? AND DC.fk_degreeid = ?
                      AND DC.fk_semesterid = ? AND DC.fk_degreeyearid = ?
                      AND ISNULL(A.{flag_col}, 0) = 1
                    ORDER BY S.fullname, S.enrollmentno
                """, [filters['college_id'], filters['session_id'], filters['degree_id'], filters['class_id'], filters['year_id']])
                for r in rows:
                    fail_row = DB.fetch_one(f"""
                        SELECT COUNT(*) as c
                        FROM SMS_StuCourseAllocation A
                        INNER JOIN SMS_DegreeCycle_Mst DC ON A.fk_degreecycleid = DC.pk_degreecycleid
                        LEFT JOIN SMS_StuExamMarks_Cld CLD ON A.Pk_stucourseallocid = CLD.fk_stucourseallocid
                        WHERE A.fk_sturegid = ? AND A.fk_dgacasessionid = ? AND DC.fk_degreeid = ?
                          AND DC.fk_semesterid = ? AND ISNULL(A.{flag_col}, 0) = 1
                          AND ISNULL(CLD.ispassed, 0) = 0
                    """, [r['pk_sid'], filters['session_id'], filters['degree_id'], filters['class_id']])
                    students.append({
                        'id': r['pk_sid'],
                        'name': f"{r['fullname']} | {r['enrollmentno'] or r['AdmissionNo'] or ''}",
                        'is_fail': (fail_row['c'] > 0) if fail_row else False,
                    })
        elif action == 'PROCESS':
            student_ids = request.form.getlist('chk_student[]')
            if not student_ids:
                flash('Please select at least one student to process marks.', 'danger')
            else:
                count = 0
                for sid in student_ids:
                    courses = DB.fetch_all(f"""
                        SELECT A.Pk_stucourseallocid, C.crhr_theory, C.crhr_practical, ISNULL(C.isNC, 0) as isNC
                        FROM SMS_StuCourseAllocation A
                        INNER JOIN SMS_Course_Mst C ON A.fk_courseid = C.pk_courseid
                        WHERE A.fk_sturegid = ? AND A.fk_dgacasessionid = ? AND ISNULL(A.{flag_col}, 0) = 1
                    """, [sid, filters['session_id']])
                    if not courses:
                        continue
                    alloc_ids = [str(c['Pk_stucourseallocid']) for c in courses]
                    ph = ','.join(['?'] * len(alloc_ids))
                    marks = DB.fetch_all(f"""
                        SELECT D.fk_stucourseallocid, D.marks_obt, D.maxmarks, E.pk_examid
                        FROM SMS_StuExamMarks_Dtl D
                        INNER JOIN SMS_DgExam_Mst DEM ON D.fk_dgexammapid = DEM.pk_dgexammapid
                        INNER JOIN SMS_Exam_Mst E ON DEM.fk_examid = E.pk_examid
                        WHERE D.fk_stucourseallocid IN ({ph})
                    """, alloc_ids)
                    marks_dict = {}
                    for m in marks:
                        marks_dict.setdefault(m['fk_stucourseallocid'], {})[m['pk_examid']] = {
                            'val': float(m['marks_obt'] or 0.0),
                            'max': float(m['maxmarks'] or 0.0),
                        }
                    total_cp, total_cr = 0.0, 0.0
                    for c in courses:
                        aid = c['Pk_stucourseallocid']
                        md = marks_dict.get(aid, {})
                        ith = md.get(1) or md.get(14) or md.get(18) or md.get(13) or {'val': 0.0, 'max': 0.0}
                        ipr = md.get(2) or md.get(16) or {'val': 0.0, 'max': 0.0}
                        eth = md.get(3) or md.get(15) or {'val': 0.0, 'max': 0.0}
                        epr = md.get(7) or {'val': 0.0, 'max': 0.0}
                        cr_th = float(c['crhr_theory'] or 0)
                        cr_pr = float(c['crhr_practical'] or 0)
                        tot_obt = ith['val'] + ipr['val'] + eth['val'] + epr['val']
                        tot_max = ith['max'] + ipr['max'] + eth['max'] + epr['max']
                        gp = (tot_obt / tot_max * 10.0) if tot_max > 0 else 0.0
                        cp = gp * (cr_th + cr_pr)
                        th_fail = (ith['max'] > 0 and ith['val'] / ith['max'] < 0.5) or (eth['max'] > 0 and eth['val'] / eth['max'] < 0.5)
                        pr_fail = (ipr['max'] > 0 and ipr['val'] / ipr['max'] < 0.5) or (epr['max'] > 0 and epr['val'] / epr['max'] < 0.5)
                        is_passed = not (th_fail or pr_fail)
                        th_pf, pr_pf = ('F' if th_fail else 'P'), ('F' if pr_fail else 'P')
                        cld = DB.fetch_one("SELECT ID FROM SMS_StuExamMarks_Cld WHERE fk_stucourseallocid = ?", [aid])
                        if cld:
                            DB.execute("""
                                UPDATE SMS_StuExamMarks_Cld
                                SET gp=?, CP=?, ispassed=?, ThPassFail=?, PrPassFail=?,
                                    ith=?, ith_max=?, ipr=?, ipr_max=?, eth=?, eth_max=?, epr=?, epr_max=?,
                                    IsSupplySummerMarksProcess=1
                                WHERE fk_stucourseallocid=?
                            """, [gp, cp, 1 if is_passed else 0, th_pf, pr_pf,
                                  ith['val'], ith['max'], ipr['val'], ipr['max'], eth['val'], eth['max'], epr['val'], epr['max'], aid])
                        else:
                            DB.execute("""
                                INSERT INTO SMS_StuExamMarks_Cld
                                    (fk_stucourseallocid, gp, CP, ispassed, ThPassFail, PrPassFail,
                                     ith, ith_max, ipr, ipr_max, eth, eth_max, epr, epr_max, IsSupplySummerMarksProcess)
                                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 1)
                            """, [aid, gp, cp, 1 if is_passed else 0, th_pf, pr_pf,
                                  ith['val'], ith['max'], ipr['val'], ipr['max'], eth['val'], eth['max'], epr['val'], epr['max']])
                        DB.execute("UPDATE SMS_StuCourseAllocation SET ispassed=?, isbacklog=? WHERE Pk_stucourseallocid=?",
                                   [1 if is_passed else 0, 0 if is_passed else 1, aid])
                        if not c['isNC']:
                            total_cp += cp
                            total_cr += (cr_th + cr_pr)
                    gpa = (total_cp / total_cr) if total_cr > 0 else 0.0
                    for c in courses:
                        DB.execute("UPDATE SMS_StuExamMarks_Cld SET gpa=? WHERE fk_stucourseallocid=?", [gpa, c['Pk_stucourseallocid']])
                    count += 1
                flash(f'Marks processed successfully for {count} {mode} student(s).', 'success')
            return redirect(url_for(f'examination.marks_process_{mode}', **filters))
    return render_template(f'examination/marks_process_{mode}.html', lookups=lookups, filters=filters, students=students)


@examination_bp.route('/marks_process_summer', methods=['GET', 'POST'])
@permission_required('Marks Process for Summer')
def marks_process_summer():
    return _handle_special_marks_process('summer')


@examination_bp.route('/marks_process_supplementary', methods=['GET', 'POST'])
@permission_required('Marks Process for Supplementary')
def marks_process_supplementary():
    return _handle_special_marks_process('supplementary')

from app.blueprints.examination import rollno_encryption
from app.blueprints.examination import exam_reports_ext
