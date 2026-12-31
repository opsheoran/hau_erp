import os
from werkzeug.utils import secure_filename
from flask import Blueprint, render_template, request, jsonify, session, redirect, url_for, flash, make_response, send_file, current_app, abort
import math
import io
from datetime import datetime
import pandas as pd
from app.db import DB
from app.models import (
    AcademicsModel, NavModel, InfrastructureModel, ClassificationModel, 
    CourseModel, ActivityCertificateModel, StudentConfigModel, 
    CourseActivityModel, PackageMasterModel, BoardMasterModel, 
    CertificateMasterModel, PgsCourseLimitModel, SeatDetailModel, 
    AdmissionModel, AdvisoryModel, StudentModel, CourseAllocationModel, ResearchModel, ThesisModel,
    AdvisoryStatusModel, IGradeModel, BatchModel, EmployeeModel, AdvisorApprovalModel, TeacherApprovalModel, DswApprovalModel, LibraryApprovalModel, FeeApprovalModel, DeanApprovalModel, SyllabusModel, AdvisorAllocationModel
)
from functools import wraps
from app.utils import get_page_url, get_pagination, get_pagination_range, clean_json_data, english_to_hindi

academics_bp = Blueprint('academics', __name__)

def _has_academics_access(allow_exam_lookup=False):
    """Verify authenticated user has Module 55 (Academics) rights (OWASP A01)."""
    uid = session.get('user_id')
    if not uid:
        return False
    from app.security import is_portal_admin
    if is_portal_admin(uid):
        return True
    loc_id = session.get('selected_loc') or ''
    allowed_mods = {'55', '56'} if allow_exam_lookup else {'55'}
    try:
        rights = NavModel.get_user_page_rights(uid, loc_id)
        for r in rights:
            if str(r.get('fk_moduleId')) in allowed_mods and r.get('AllowView'):
                return True
    except Exception:
        pass
    return False

@academics_bp.before_request
def ensure_module():
    is_api = request.path.startswith('/academics/api/') or request.is_json
    if 'user_id' not in session:
        if is_api:
            return jsonify({'error': 'Unauthorized'}), 401
        return redirect(url_for('auth.login'))
    if is_api:
        # Read-only lookup APIs may be shared with Examination (Module 56); write APIs require Module 55.
        allow_exam = (request.method == 'GET')
        if not _has_academics_access(allow_exam_lookup=allow_exam):
            return jsonify({'error': 'Forbidden: Academics access required'}), 403
    session['current_module_id'] = 55

# --- THE DEFINITIVE HIERARCHY AS PER USER INSTRUCTION ---
ACADEMIC_MENU_CONFIG = {
    'Masters and Config.': {
        'Common Masters': {
            'Common Masters preparation': [
                'Academic Session Master', 'Faculty Master', 'Degree Year Master', 
                'Semester Master [Add Semester]', 'Specialization Master [PG/PHD]', 
                'College Type Master', 'Degree Type Master', 'Qualifying/Institution Quota', 
                'Employee- Degree Map'
            ]
        },
        'Administrative Configurations': {
            'Academic Configurations Management': [
                'College Master [Create College]', 'Degree Master [Create Degree]', 
                'Degree Cycle Master', 'Col-Deg-Specialization Master', 'Degree wise Credit Hours', 'Class - Batch Master', 
                'Moderation Marks Detail', 'Degree Wise Credit Hours(Course Plan)'
            ]
        }
    },
    'Course Details': {
        'Course Details': {
            'Course Management': [
                'Course Type Master', 'Paper/Course Title Master', 'Course/Subject Master', 
                'Activity Course Master', 'Activity Master', 'Package Master', 
                'Course Detail Report', 'Syllabus Creation [Master]', 'PGS Course Limit [Master]'
            ]
        }
    },
    'Admission': {
        'Admission Masters': {
            'Admission Masters Management': [
                'Nationality Master', 'Entitlement Master', 'Category Master', 'Board Master', 
                'Certificates Master', 'College Degree Wise Seat Detail', 'Student Registration', 
                'Student Password', 'View Student Password', 'Back Course Entry', 'College Degree Seat Report'
            ]
        },
        'Post Admission Activities': {
            'Admission No. Generation and Management': [
                'Admission No Configuration', 'Admission No Generation', 'Batch Assignment', 'Degree Complete Detail'
            ],
            'Student Bio Data Management': [
                'Student BioData', 'Student Biodata Updation', 'Achievement/ Disciplinary ', 
                'Achievement / Disciplinary Approval', 'Student Activity Management', 'Student Personal Detail Report'
            ],
            'Advisory Committee Management for PG/PHD Programme': [
                'Limit Assignment', 'Major Advisor', 'Specialization Assignment', 'Member of Minor and supporting', 
                'Dean PGS approval (advisory committee)', 'HOD Approval', 'College Dean Approval', 'Prepare Course Plan', 
                'Dean PGS approval (Course plan)', 'Course Allocation(For PG)', 'PG Mandates Submission by HOD',
                'Programme of work(PG)', 'Addition/withdrawal Approval by Teacher', 'Addition/withdrawal Approval by Major Advisor',
                'Student Thesis Detail', 'Addition/Withdrawal Approval Status', 'Advisory Creation And Approval Status',
                'I-Grade Approval by Teacher', 'I-Grade Approval By Dean Pgs', 'I Grade Approval Status'
            ]
        }
    },
    'Academics': {
        'Academics Masters and Cofiguration': {
            'Calender Event/Notification Management': ['Event Master', 'Event Assignment'],
            'Academic Miscellaneous Activities': [
                'Semester Registration', 'Academic Counselling Meeting', 'Previous Question Paper Uploads', 
                'SMS And Mail', 'Student Extension', 'Extension Management', 'Student Transfer Details', 
                'Registration Cancel', 'Student Semester Change', 'Course Approval Status', 
                'rechecking Approval By Hod(PG)', 'Rechecking Approval By Advisor[UG]', 
                'Rechecking Approval By Dean[UG]', 'Revised Result'
            ]
        },
        'Student Course Allocation': {
            'Student Subject/Course Allocation and Management': [
                'Course Offer (By HOD)', 'Course Allocation For UG[Reguler]', 'Advisor Allocation(For UG)', 
                'Teacher Course Assignment', 'Course Allocation Approval For UG/PG[By Advisor]', 
                'Course Allocation Approval For UG/PG[By Teacher]', 'Course Allocation Approval For UG/PG[By DSW]', 
                'Course Allocation Approval For UG/PG[By Library]', 'Course Allocation Fee Approval For UG/PG', 
                'Course Allocation Approval For UG/PG [By Dean]', 'Course Allocation Approval For PG [By DeanPGS]', 
                'Course Allocation Approval For UG/PG [By Registrar]', 'Course Allocation(HOD on Request)', 
                'Compartment & Year Back', 'Course Allocation Report-Regular', 'Activity Allocation', 
                'Course Allocation Report-Regular(Consolidate)', 'Course Allocation Re-Appear', 
                'Course Allocation Report-Compart', 'Course Offer And Teacher Course Assignment Report(For HOD)', 
                'Course Allocation Report-Regular(Consolidate-PG)', 'NSS/NCC Course updation'
            ]
        }
    },
    'Reports': {
        'Admission Reports': {
            'Admission miscellaneous Reports': [
                'Registration Number Generation',
                'Registration No. Certificate',
                'Admission No Certificate',
                'Admission Register',
                'Registration Cancel [Report]',
                'Student Registration [Report]',
                'Student Enrolled Summary(For Teacher)',
                'Course Assignment Report(Card Entry)',
                'Student List CourseWise',
                'Fee Payment Status Report',
            ]
        },
        'Academics Reports': {
            'Academic miscellaneous Reports': [
                'counsellor or Advisory',
                'Student Count Report',
                'Game Wise Student List(Regular/Back)',
                'Teacher Course Allocation(on Hod login)',
                'Student Count List(CourseCodeWise)',
                'Student Registration Card',
                'Back course (Course wise/Student wise)',
                'student Count Categorywise Report',
                'Student Back Course List',
                'HOD Department Student List',
                'Course Master Log Report',
            ],
            'Course content upload report': [
                'Course content upload report',
            ],
        }
    }
}

def permission_required(page_caption):
    def decorator(f):
        @wraps(f)
        def decorated_function(*args, **kwargs):
            if 'user_id' not in session:
                return redirect(url_for('auth.login'))
            user_id = session.get('user_id')
            loc_id = session.get('selected_loc')
            perm = NavModel.check_permission(user_id, loc_id, page_caption)
            if not perm or not perm.get('AllowView'):
                flash(f'Access Denied: You do not have View right for "{page_caption}" at this location.', 'perm_denied')
                return redirect(url_for('main.index'))
            # Write protection (only when action indicates a write).
            if request.method == 'POST':
                action = (request.form.get('action') or '').strip().upper()
                write_actions = {
                    'SAVE', 'SUBMIT', 'ADD', 'CREATE', 'INSERT', 'UPDATE', 'EDIT',
                    'DELETE', 'REMOVE', 'DEALLOCATE', 'ALLOCATE',
                    'APPROVE', 'HOLD', 'REJECT', 'CANCEL', 'PROCESS', 'UNPROCESS'
                }
                if action in write_actions:
                    if action in {'DELETE', 'REMOVE'} and not perm.get('AllowDelete'):
                        flash(f'Access Denied: You do not have Delete right for "{page_caption}".', 'perm_denied')
                        return redirect(url_for('main.index'))
                    if action in {'ADD', 'CREATE', 'INSERT'} and not perm.get('AllowAdd'):
                        flash(f'Access Denied: You do not have Add right for "{page_caption}".', 'perm_denied')
                        return redirect(url_for('main.index'))
                    if action in {'SAVE', 'SUBMIT', 'UPDATE', 'EDIT', 'APPROVE', 'HOLD', 'REJECT', 'DEALLOCATE', 'ALLOCATE', 'PROCESS', 'UNPROCESS', 'CANCEL'} and not (perm.get('AllowAdd') or perm.get('AllowUpdate')):
                        flash(f'Access Denied: You do not have Add/Update right for "{page_caption}".', 'perm_denied')
                        return redirect(url_for('main.index'))
            return f(*args, **kwargs)
        return decorated_function
    return decorator

# --- CLEAN ROUTES ---

@academics_bp.route('/session_master', methods=['GET', 'POST'])
@permission_required('Academic Session Master')
def session_master():
    if request.method == 'POST':
        action = request.form.get('action')
        if action == 'DELETE':
            if InfrastructureModel.delete_session(request.form.get('id')):
                flash('Session deleted successfully!', 'success')
            else:
                flash('Error deleting session.', 'danger')
        else:
            if InfrastructureModel.save_session(request.form):
                flash('Session saved successfully!', 'success')
            else:
                flash('Error saving session.', 'danger')
        return redirect(url_for('academics.session_master'))
    
    page = request.args.get('page', 1, type=int)
    per_page = 10
    sessions, total = InfrastructureModel.get_sessions_paginated(page=page, per_page=per_page)
    
    pagination = {
        'page': page,
        'per_page': per_page,
        'total': total,
        'total_pages': math.ceil(total / per_page) if total else 1,
        'has_prev': page > 1,
        'has_next': page < (math.ceil(total / per_page) if total else 1)
    }

    page_range = get_pagination_range(page, pagination['total_pages'])

    # clean_json_data converts datetimes to 'DD/MM/YYYY' strings that the frontend can safely handle
    sessions = clean_json_data(sessions)

    return render_template('academics/session_master.html',
                           sessions=sessions,
                           sessions_json=sessions,
                           pagination=pagination,
                           page_range=page_range)

@academics_bp.route('/faculty_master', methods=['GET', 'POST'])
@permission_required('Faculty Master')
def faculty_master():
    if request.method == 'POST':
        action = request.form.get('action')
        if action == 'DELETE':
            if AcademicsModel.delete_faculty(request.form.get('id')):
                flash('Faculty deleted successfully!', 'success')
            else:
                flash('Error deleting faculty.', 'danger')
        else:
            if AcademicsModel.save_faculty(request.form):
                flash('Faculty saved successfully!', 'success')
            else:
                flash('Error saving faculty.', 'danger')
        return redirect(url_for('academics.faculty_master'))
    faculties = AcademicsModel.get_faculties()
    return render_template('academics/faculty_master.html', faculties=faculties)

@academics_bp.route('/degree_year_master', methods=['GET', 'POST'])
@permission_required('Degree Year Master')
def degree_year_master():
    if request.method == 'POST':
        action = request.form.get('action')
        if action == 'DELETE':
            if AcademicsModel.delete_degree_year(request.form.get('id')):
                flash('Degree Year deleted successfully!', 'success')
            else:
                flash('Error deleting degree year.', 'danger')
        else:
            if AcademicsModel.save_degree_year(request.form):
                flash('Degree Year saved successfully!', 'success')
            else:
                flash('Error saving degree year.', 'danger')
        return redirect(url_for('academics.degree_year_master'))
    
    page = request.args.get('page', 1, type=int)
    per_page = 10
    years, total = AcademicsModel.get_degree_years_paginated(page=page, per_page=per_page)
    
    pagination = {
        'page': page,
        'per_page': per_page,
        'total': total,
        'total_pages': math.ceil(total / per_page) if total else 1,
        'has_prev': page > 1,
        'has_next': page < (math.ceil(total / per_page) if total else 1)
    }
    
    page_range = get_pagination_range(page, pagination['total_pages'])

    return render_template('academics/degree_year_master.html', 
                           years=years, 
                           pagination=pagination,
                           page_range=page_range)

@academics_bp.route('/semester_master', methods=['GET', 'POST'])
@permission_required('Semester Master [Add Semester]')
def semester_master():
    if request.method == 'POST':
        action = request.form.get('action')
        if action == 'DELETE':
            if InfrastructureModel.delete_semester(request.form.get('id')):
                flash('Semester deleted successfully!', 'success')
            else:
                flash('Error deleting semester.', 'danger')
        else:
            if InfrastructureModel.save_semester(request.form):
                flash('Semester saved successfully!', 'success')
            else:
                flash('Error saving semester.', 'danger')
        return redirect(url_for('academics.semester_master'))
    
    page = request.args.get('page', 1, type=int)
    per_page = 10
    semesters, total = InfrastructureModel.get_semesters_paginated(page=page, per_page=per_page)
    years = AcademicsModel.get_degree_years()
    
    pagination = {
        'page': page,
        'per_page': per_page,
        'total': total,
        'total_pages': math.ceil(total / per_page) if total else 1,
        'has_prev': page > 1,
        'has_next': page < (math.ceil(total / per_page) if total else 1)
    }
    
    page_range = get_pagination_range(page, pagination['total_pages'])
    
    return render_template('academics/semester_master.html', 
                           semesters=semesters, 
                           years=years,
                           pagination=pagination,
                           page_range=page_range)

@academics_bp.route('/branch_master', methods=['GET', 'POST'])
@permission_required('Specialization Master [PG/PHD]')
def branch_master():
    if request.method == 'POST':
        action = request.form.get('action')
        if action == 'DELETE':
            if AcademicsModel.delete_branch(request.form.get('id')):
                flash('Specialization deleted successfully!', 'success')
            else:
                flash('Error deleting specialization.', 'danger')
        else:
            if AcademicsModel.save_branch(request.form):
                flash('Specialization saved successfully!', 'success')
            else:
                flash('Error saving specialization.', 'danger')
        return redirect(url_for('academics.branch_master'))
    
    page = request.args.get('page', 1, type=int)
    per_page = 10
    branches, total = AcademicsModel.get_branches_paginated(page=page, per_page=per_page)
    faculties = AcademicsModel.get_faculties()
    hr_departments = DB.fetch_all("SELECT pk_deptid as id, LTRIM(RTRIM(description)) as name FROM Department_Mst ORDER BY description")
    
    pagination = {
        'page': page,
        'per_page': per_page,
        'total': total,
        'total_pages': math.ceil(total / per_page) if total else 1,
        'has_prev': page > 1,
        'has_next': page < (math.ceil(total / per_page) if total else 1)
    }
    
    page_range = get_pagination_range(page, pagination['total_pages'])
    
    return render_template('academics/branch_master.html', 
                           branches=branches, 
                           faculties=faculties,
                           hr_departments=hr_departments,
                           pagination=pagination,
                           page_range=page_range)

@academics_bp.route('/college_type_master', methods=['GET', 'POST'])
@permission_required('College Type Master')
def college_type_master():
    if request.method == 'POST':
        action = request.form.get('action')
        if action == 'DELETE':
            if ClassificationModel.delete_college_type(request.form.get('id')):
                flash('College Type deleted successfully!', 'success')
            else:
                flash('Error deleting college type.', 'danger')
        else:
            if ClassificationModel.save_college_type(request.form):
                flash('College Type saved successfully!', 'success')
            else:
                flash('Error saving college type.', 'danger')
        return redirect(url_for('academics.college_type_master'))
    
    page = request.args.get('page', 1, type=int)
    per_page = 10
    types, total = ClassificationModel.get_college_types_paginated(page=page, per_page=per_page)
    
    pagination = {
        'page': page,
        'per_page': per_page,
        'total': total,
        'total_pages': math.ceil(total / per_page) if total else 1,
        'has_prev': page > 1,
        'has_next': page < (math.ceil(total / per_page) if total else 1)
    }
    
    page_range = get_pagination_range(page, pagination['total_pages'])
    
    return render_template('academics/college_type_master.html', types=types, pagination=pagination, page_range=page_range)
@academics_bp.route('/degree_type_master', methods=['GET', 'POST'])
@permission_required('Degree Type Master')
def degree_type_master():
    if request.method == 'POST':
        action = request.form.get('action')
        if action == 'DELETE':
            if ClassificationModel.delete_degree_type(request.form.get('id')):
                flash('Degree Type deleted successfully!', 'success')
            else:
                flash('Error deleting degree type.', 'danger')
        else:
            if ClassificationModel.save_degree_type(request.form):
                flash('Degree Type saved successfully!', 'success')
            else:
                flash('Error saving degree type.', 'danger')
        return redirect(url_for('academics.degree_type_master'))
    
    page = request.args.get('page', 1, type=int)
    per_page = 10
    types, total = ClassificationModel.get_degree_types_paginated(page=page, per_page=per_page)
    
    pagination = {
        'page': page,
        'per_page': per_page,
        'total': total,
        'total_pages': math.ceil(total / per_page) if total else 1,
        'has_prev': page > 1,
        'has_next': page < (math.ceil(total / per_page) if total else 1)
    }
    
    page_range = get_pagination_range(page, pagination['total_pages'])
    
    return render_template('academics/degree_type_master.html', 
                           types=types, 
                           pagination=pagination,
                           page_range=page_range)

@academics_bp.route('/rank_master', methods=['GET', 'POST'])
@permission_required('Qualifying/Institution Quota')
def rank_master():
    if request.method == 'POST':
        action = request.form.get('action')
        if action == 'DELETE':
            if StudentConfigModel.delete_rank(request.form.get('id')):
                flash('Quota deleted successfully!', 'success')
            else:
                flash('Error deleting quota.', 'danger')
        else:
            if StudentConfigModel.save_rank(request.form):
                flash('Quota saved successfully!', 'success')
            else:
                flash('Error saving quota.', 'danger')
        return redirect(url_for('academics.rank_master'))
    
    page = request.args.get('page', 1, type=int)
    per_page = 10
    items, total = StudentConfigModel.get_ranks(page=page, per_page=per_page)
    
    pagination = {
        'page': page,
        'per_page': per_page,
        'total': total,
        'total_pages': math.ceil(total / per_page) if total else 1,
        'has_prev': page > 1,
        'has_next': page < (math.ceil(total / per_page) if total else 1)
    }
    
    page_range = get_pagination_range(page, pagination['total_pages'])
    
    return render_template('academics/rank_master.html', items=items, pagination=pagination, page_range=page_range)

@academics_bp.route('/api/transliterate_hindi', methods=['POST'])
def api_transliterate_hindi():
    """Convert English text to Hindi (Devanagari) transliteration.

    POST JSON: {"text": "Ramesh Kumar"}
    Response:  {"hindi": "रमेश कुमार"}
    """
    data = request.get_json(silent=True) or {}
    text = data.get('text', '')
    return jsonify({'hindi': english_to_hindi(text)})


@academics_bp.route('/api/college/<college_id>/degrees')
def get_college_degrees_api(college_id):
    from app.utils import clean_json_data
    from app.db import DB
    
    is_pg_phd = request.args.get('is_pg_phd') == '1'
    if is_pg_phd:
        degrees = DB.fetch_all("""
            SELECT DISTINCT D.pk_degreeid as id, D.degreename as name
            FROM SMS_CollegeDegreeBranchMap_Mst M
            INNER JOIN SMS_Degree_Mst D ON M.fk_degreeid = D.pk_degreeid
            WHERE M.fk_collegeid = ? AND D.degreename NOT LIKE '%---%' AND D.fk_degreetypeid IN (1, 2, 4)
            ORDER BY D.degreename
        """, [college_id])
    else:
        degrees = AcademicsModel.get_college_degrees(college_id)
    return jsonify(clean_json_data(degrees))

@academics_bp.route('/api/search_teachers')
def search_teachers_api():
    term = request.args.get('q', '').strip()
    desig = request.args.get('desig', '').strip().lower()
    include_all = request.args.get('all') == '1'
    emp_id = session.get('emp_id')
    loc_id = session.get('selected_loc')
    
    # Use EmployeeModel.search_employees with only_teachers=True
    results = EmployeeModel.search_employees(term, only_teachers=True)
    if desig:
        results = [r for r in results if desig in str(r.get('designation') or '').lower()]
    
    # Filter by department if not include_all (for departmental dropdown population).
    # For shared offices like Dean_Office (HA-131) that have 0 employees in Department_Mst,
    # automatically fall back to teachers at the active college location (and then all teachers).
    if not include_all and emp_id:
        ctx = AcademicsModel.get_hod_department_context(emp_id)
        hod_dept_ids = {str(d['id']).strip() for d in ctx.get('hr_departments', [])}
        filtered = [r for r in results if str(r.get('fk_deptid') or '').strip() in hod_dept_ids]
        if filtered:
            results = filtered
        elif loc_id:
            loc_filtered = [r for r in results if str(r.get('fk_locid') or '').strip() == str(loc_id).strip()]
            if loc_filtered:
                results = loc_filtered

    # Ensure format matches what ddlEmployee expect: {id, name}
    formatted = []
    for r in results:
        formatted.append({
            'id': r.get('id') or r.get('pk_empid'),
            'name': r.get('name') or (f"{r.get('empname')} || {r.get('empcode')}")
        })

    return jsonify(clean_json_data(formatted))

@academics_bp.route('/employee_degree_map', methods=['GET', 'POST'])
@permission_required('Employee- Degree Map')
def employee_degree_map():
    if request.method == 'POST':
        action = request.form.get('action')
        if action == 'DELETE':
            if AcademicsModel.delete_employee_degree_mapping(request.form.get('id')):
                flash('Mapping deleted successfully!', 'success')
            else:
                flash('Error deleting mapping.', 'danger')
        else:
            if AcademicsModel.save_employee_degree_mapping(request.form):
                flash('Employee-Degree mapping saved successfully!', 'success')
            else:
                flash('Error saving mapping.', 'danger')
        return redirect(url_for('academics.employee_degree_map'))
    
    page = request.args.get('page', 1, type=int)
    per_page = 10
    items, total = AcademicsModel.get_employee_degree_mappings_paginated(page=page, per_page=per_page)
    
    pagination = {
        'page': page,
        'per_page': per_page,
        'total': total,
        'total_pages': math.ceil(total / per_page) if total else 1,
        'has_prev': page > 1,
        'has_next': page < (math.ceil(total / per_page) if total else 1)
    }
    
    page_range = get_pagination_range(page, pagination['total_pages'])

    lookups = {
        'colleges': AcademicsModel.get_colleges_simple(),
        'degrees': AcademicsModel.get_all_degrees(),
        'employees': DB.fetch_all("""
            SELECT U.pk_userId AS id,
                   LTRIM(RTRIM(COALESCE(NULLIF(LTRIM(RTRIM(E.empname)), ''), U.name, U.loginname)))
                   + ' [ User Name -{ ' + LTRIM(RTRIM(ISNULL(U.loginname, ''))) + ' } ]' AS name
            FROM UM_Users_Mst U
            LEFT JOIN SAL_Employee_Mst E ON U.fk_empId = E.pk_empid
            WHERE ISNULL(U.active, 1) = 1
            ORDER BY name
        """)
    }
    
    return render_template('academics/employee_degree_map.html', items=items, lookups=lookups, pagination=pagination, page_range=page_range)

@academics_bp.route('/college_master', methods=['GET', 'POST'])
@permission_required('College Master [Create College]')
def college_master():
    if request.method == 'POST':
        action = request.form.get('action')
        if action == 'DELETE':
            if AcademicsModel.delete_college(request.form.get('id')):
                flash('College deleted successfully!', 'success')
            else:
                flash('Error deleting college.', 'danger')
        else:
            if AcademicsModel.save_college(request.form):
                flash('College saved successfully!', 'success')
            else:
                flash('Error saving college.', 'danger')
        return redirect(url_for('academics.college_master'))
    
    page = request.args.get('page', 1, type=int)
    per_page = 10
    items, total = AcademicsModel.get_colleges(page=page, per_page=per_page)
    
    pagination = {
        'page': page,
        'per_page': per_page,
        'total': total,
        'total_pages': math.ceil(total / per_page) if total else 1,
        'has_prev': page > 1,
        'has_next': page < (math.ceil(total / per_page) if total else 1)
    }
    
    page_range = get_pagination_range(page, pagination['total_pages'])

    lookups = {
        'types': ClassificationModel.get_college_types(),
        'cities': AcademicsModel.get_cities(),
        'locations': DB.fetch_all("SELECT pk_locid as id, locname as name, * FROM Location_Mst ORDER BY locname")
    }
    
    return render_template('academics/college_master.html', items=items, lookups=lookups, pagination=pagination, page_range=page_range)

@academics_bp.route('/api/get_college_details/<int:college_id>')
def get_college_details_data_api(college_id):
    data = AcademicsModel.get_college_full_details(college_id)
    return jsonify(clean_json_data(data))

@academics_bp.route('/api/get_last_college_entry')
def get_last_college_entry_api():
    row = DB.fetch_one("SELECT TOP 1 pk_collegeid FROM SMS_College_Mst ORDER BY pk_collegeid DESC")
    if not row:
        return jsonify({})
    data = AcademicsModel.get_college_full_details(row['pk_collegeid'])
    return jsonify(clean_json_data(data or {}))

@academics_bp.route('/api/search_deans')
def search_deans_api():
    q = (request.args.get('q') or '').strip()
    if not q:
        sql = """
            SELECT pk_empid AS id,
                   LTRIM(RTRIM(empname)) + CASE WHEN ISNULL(LTRIM(RTRIM(empcode)), '') <> '' THEN ' || ' + LTRIM(RTRIM(empcode)) ELSE '' END AS name
            FROM SAL_Employee_Mst
            WHERE employeeleftstatus = 'N' AND stopsalary = 0
            ORDER BY empname
        """
        return jsonify(clean_json_data(DB.fetch_all(sql)))
    like = f"%{q}%"
    sql = """
        SELECT pk_empid AS id,
               LTRIM(RTRIM(empname)) + CASE WHEN ISNULL(LTRIM(RTRIM(empcode)), '') <> '' THEN ' || ' + LTRIM(RTRIM(empcode)) ELSE '' END AS name
        FROM SAL_Employee_Mst
        WHERE employeeleftstatus = 'N'
          AND (empname LIKE ? OR empcode LIKE ?)
        ORDER BY empname
    """
    return jsonify(clean_json_data(DB.fetch_all(sql, [like, like])))

@academics_bp.route('/api/get_all_employees')
def get_all_employees_api():
    sql = "SELECT pk_empid as id, empname + ' || ' + ISNULL(empcode, '') as name FROM SAL_Employee_Mst WHERE employeeleftstatus='N' AND stopsalary=0 ORDER BY empname"
    emps = DB.fetch_all(sql)
    return jsonify(clean_json_data(emps))

@academics_bp.route('/api/degree_config_details/<int:degree_id>')
def api_degree_config_details(degree_id):
    return jsonify(clean_json_data(AcademicsModel.get_degree_config_details(degree_id)))

@academics_bp.route('/degree_master', methods=['GET', 'POST'])
@permission_required('Degree Master [Create Degree]')
def degree_master():
    if request.method == 'POST':
        action = request.form.get('action')
        if action == 'DELETE':
            if AcademicsModel.delete_degree(request.form.get('id')):
                flash('Degree deleted successfully!', 'success')
            else:
                flash('Error deleting degree.', 'danger')
        elif action == 'SAVE_CONFIG':
            deg_id = request.form.get('cfg_degree_id')
            if AcademicsModel.save_degree_config_details(deg_id, request.form):
                flash('Degree configuration details saved successfully!', 'success')
            else:
                flash('Error saving degree configuration details.', 'danger')
        else:
            if AcademicsModel.save_degree(request.form):
                flash('Degree saved successfully!', 'success')
            else:
                flash('Error saving degree.', 'danger')
        return redirect(url_for('academics.degree_master'))
    
    page = request.args.get('page', 1, type=int)
    per_page = 10
    items, total = AcademicsModel.get_degrees_paginated(page=page, per_page=per_page)
    
    pagination = {
        'page': page,
        'per_page': per_page,
        'total': total,
        'total_pages': math.ceil(total / per_page) if total else 1,
        'has_prev': page > 1,
        'has_next': page < (math.ceil(total / per_page) if total else 1)
    }
    
    page_range = get_pagination_range(page, pagination['total_pages'])

    lookups = {
        'types': ClassificationModel.get_degree_types(),
        'sessions': InfrastructureModel.get_sessions(),
    }
    
    return render_template('academics/degree_master.html', items=clean_json_data(items), lookups=lookups, pagination=pagination, page_range=page_range)

@academics_bp.route('/degree_cycle_master', methods=['GET', 'POST'])
@permission_required('Degree Cycle Master')
def degree_cycle_master():
    if request.method == 'POST':
        action = request.form.get('action')
        if action == 'DELETE':
            if AcademicsModel.delete_degree_cycle(request.form.get('id')):
                flash('Degree cycle deleted successfully!', 'success')
            else:
                flash('Error deleting cycle.', 'danger')
        else:
            if AcademicsModel.save_degree_cycle(request.form):
                flash('Degree cycle saved successfully!', 'success')
            else:
                flash('Error saving cycle.', 'danger')
        return redirect(url_for('academics.degree_cycle_master'))
    
    page = request.args.get('page', 1, type=int)
    per_page = 10
    items, total = AcademicsModel.get_degree_cycles_paginated(page=page, per_page=per_page)
    
    pagination = {
        'page': page,
        'per_page': per_page,
        'total': total,
        'total_pages': math.ceil(total / per_page) if total else 1,
        'has_prev': page > 1,
        'has_next': page < (math.ceil(total / per_page) if total else 1)
    }
    
    page_range = get_pagination_range(page, pagination['total_pages'])

    lookups = {
        'degrees': AcademicsModel.get_all_degrees(),
        'branches': AcademicsModel.get_branches(),
        'years': AcademicsModel.get_degree_years(),
        'semesters': InfrastructureModel.get_all_semesters()
    }
    
    return render_template('academics/degree_cycle_master.html', items=items, lookups=lookups, pagination=pagination, page_range=page_range)

@academics_bp.route('/course_type_master', methods=['GET', 'POST'])
@permission_required('Course Type Master')
def course_type_master():
    if request.method == 'POST':
        action = request.form.get('action')
        if action == 'DELETE':
            if ClassificationModel.delete_course_type(request.form.get('id')):
                flash('Course Type deleted successfully!', 'success')
            else:
                flash('Error deleting course type.', 'danger')
        else:
            if ClassificationModel.save_course_type(request.form):
                flash('Course Type saved successfully!', 'success')
            else:
                flash('Error saving course type.', 'danger')
        return redirect(url_for('academics.course_type_master'))
    
    page = request.args.get('page', 1, type=int)
    per_page = 10
    types, total = ClassificationModel.get_course_types_paginated(page=page, per_page=per_page)
    
    pagination = {
        'page': page,
        'per_page': per_page,
        'total': total,
        'total_pages': math.ceil(total / per_page) if total else 1,
        'has_prev': page > 1,
        'has_next': page < (math.ceil(total / per_page) if total else 1)
    }
    
    page_range = get_pagination_range(page, pagination['total_pages'])
    
    return render_template('academics/course_type_master.html', types=types, pagination=pagination, page_range=page_range)

@academics_bp.route('/paper_title_master', methods=['GET', 'POST'])
@permission_required('Paper/Course Title Master')
def paper_title_master():
    if request.method == 'POST':
        action = request.form.get('action')
        if action == 'DELETE':
            if CourseModel.delete_paper_title(request.form.get('id')):
                flash('Paper Title deleted successfully!', 'success')
            else:
                flash('Error deleting paper title.', 'danger')
        else:
            if CourseModel.save_paper_title(request.form):
                flash('Paper Title saved successfully!', 'success')
            else:
                flash('Error saving paper title.', 'danger')
        return redirect(url_for('academics.paper_title_master'))
    
    page = request.args.get('page', 1, type=int)
    per_page = 10
    titles, total = CourseModel.get_paper_titles(page=page, per_page=per_page)
    
    pagination = {
        'page': page,
        'per_page': per_page,
        'total': total,
        'total_pages': math.ceil(total / per_page) if total else 1,
        'has_prev': page > 1,
        'has_next': page < (math.ceil(total / per_page) if total else 1)
    }
    
    page_range = get_pagination_range(page, pagination['total_pages'])
    
    return render_template('academics/paper_title_master.html', titles=titles, pagination=pagination, page_range=page_range)

@academics_bp.route('/course_master', methods=['GET', 'POST'])
@permission_required('Course/Subject Master')
def course_master():
    user_id = session['user_id']
    filter_keys = ('dept_id', 'degree_id', 'semester_id', 'branch_id', 'course_name', 'course_code', 'term', 'page')
    if request.method == 'POST':
        action = request.form.get('action')
        if action == 'DELETE':
            if CourseModel.delete_course(request.form.get('id')):
                flash('Course deleted successfully!', 'success')
            else:
                flash('Error deleting course.', 'danger')
        else:
            try:
                if CourseModel.save_course(request.form, user_id):
                    flash('Course saved successfully!', 'success')
                else:
                    flash('Error saving course.', 'danger')
            except Exception as ex:
                flash(f'Error saving course: {ex}', 'danger')
        redir_args = {k: request.form.get(f'keep_{k}', '').strip() for k in filter_keys if request.form.get(f'keep_{k}', '').strip()}
        return redirect(url_for('academics.course_master', **redir_args))

    page = request.args.get('page', 1, type=int)
    per_page = 10
    filters = {
        'dept_id': request.args.get('dept_id', '').strip(),
        'degree_id': request.args.get('degree_id', '').strip(),
        'semester_id': request.args.get('semester_id', '').strip(),
        'branch_id': request.args.get('branch_id', '').strip(),
        'course_name': request.args.get('course_name', '').strip(),
        'course_code': request.args.get('course_code', '').strip(),
        'term': request.args.get('term', '').strip()
    }
    courses, total = CourseModel.get_courses(filters, page=page, per_page=per_page)
    
    pagination = {
        'page': page,
        'per_page': per_page,
        'total': total,
        'total_pages': math.ceil(total / per_page) if total else 1,
        'has_prev': page > 1,
        'has_next': page < (math.ceil(total / per_page) if total else 1)
    }
    
    page_range = get_pagination_range(page, pagination['total_pages'])

    lookups = {
        'depts': AcademicsModel.get_hr_departments(),
        'titles': CourseModel.get_all_paper_titles(),
        'types': ClassificationModel.get_course_types(),
        'sessions': InfrastructureModel.get_sessions(),
        'degrees': AcademicsModel.get_all_degrees(),
        'semesters': InfrastructureModel.get_all_semesters_full(),
        'branches': AcademicsModel.get_branches()
    }
    
    return render_template('academics/course_master.html', 
                           courses=courses, 
                           lookups=clean_json_data(lookups), 
                           filters=filters,
                           pagination=pagination,
                           page_range=page_range)

@academics_bp.route('/api/get_course_details/<int:course_id>')
def get_course_details_api(course_id):
    details = CourseModel.get_course_details(course_id)
    return jsonify(clean_json_data(details))

@academics_bp.route('/entitlement_master', methods=['GET', 'POST'])
@permission_required('Entitlement Master')
def entitlement_master():
    if request.method == 'POST':
        action = request.form.get('action')
        if action == 'DELETE':
            if StudentConfigModel.delete_entitlement(request.form.get('id')):
                flash('Entitlement deleted successfully!', 'success')
            else:
                flash('Error deleting entitlement.', 'danger')
        else:
            try:
                if StudentConfigModel.save_entitlement(request.form):
                    flash('Entitlement saved successfully!', 'success')
                else:
                    flash('Error saving entitlement.', 'danger')
            except Exception as e:
                err_s = str(e).lower()
                if '2627' in err_s or '2601' in err_s or 'unique' in err_s or 'duplicate' in err_s:
                    flash('Duplicate record cannot be saved!', 'danger')
                else:
                    flash(f'Error saving entitlement: {e}', 'danger')
        return redirect(url_for('academics.entitlement_master'))

    page = request.args.get('page', 1, type=int)
    per_page = 10
    items, total = StudentConfigModel.get_entitlements(page=page, per_page=per_page)
    
    pagination = {
        'page': page,
        'per_page': per_page,
        'total': total,
        'total_pages': math.ceil(total / per_page) if total else 1,
        'has_prev': page > 1,
        'has_next': page < (math.ceil(total / per_page) if total else 1)
    }
    
    page_range = get_pagination_range(page, pagination['total_pages'])
    
    return render_template('academics/entitlement_master.html', items=items, pagination=pagination, page_range=page_range)

@academics_bp.route('/category_master', methods=['GET', 'POST'])
@permission_required('Category Master')
def category_master():
    if request.method == 'POST':
        action = request.form.get('action')
        if action == 'DELETE':
            if ClassificationModel.delete_category(request.form.get('id')):
                flash('Category deleted successfully!', 'success')
            else:
                flash('Error deleting category.', 'danger')
        else:
            ok, msg = ClassificationModel.save_category(request.form)
            flash(msg, 'success' if ok else 'danger')
        return redirect(url_for('academics.category_master'))

    page = request.args.get('page', 1, type=int)
    per_page = 10
    items, total = ClassificationModel.get_categories(page=page, per_page=per_page)
    
    pagination = {
        'page': page,
        'per_page': per_page,
        'total': total,
        'total_pages': math.ceil(total / per_page) if total else 1,
        'has_prev': page > 1,
        'has_next': page < (math.ceil(total / per_page) if total else 1)
    }
    
    page_range = get_pagination_range(page, pagination['total_pages'])
    
    return render_template('academics/category_master.html', items=items, pagination=pagination, page_range=page_range)

@academics_bp.route('/nationality_master', methods=['GET', 'POST'])
@permission_required('Nationality Master')
def nationality_master():
    if request.method == 'POST':
        action = request.form.get('action')
        if action == 'DELETE':
            if ClassificationModel.delete_nationality(request.form.get('id')):
                flash('Nationality deleted successfully!', 'success')
            else:
                flash('Error deleting nationality.', 'danger')
        else:
            try:
                ok, msg = ClassificationModel.save_nationality(request.form)
                flash(msg, 'success' if ok else 'danger')
            except Exception as e:
                err_s = str(e).lower()
                if '2627' in err_s or '2601' in err_s or 'unique' in err_s or 'duplicate' in err_s:
                    flash('Duplicate record cannot be saved!', 'danger')
                else:
                    flash(f'Error saving nationality: {e}', 'danger')
        return redirect(url_for('academics.nationality_master'))
    nationalities = ClassificationModel.get_nationalities()
    return render_template('academics/nationality_master.html', nationalities=nationalities)

@academics_bp.route('/certificate_master', methods=['GET', 'POST'])
@permission_required('Certificates Master')
def certificate_master():
    if request.method == 'POST':
        action = request.form.get('action')
        if action == 'DELETE':
            DB.execute("DELETE FROM SMS_Certificate_Mst WHERE pk_certificateid = ?", [request.form.get('id')])
            flash('Certificate deleted successfully!', 'success')
        else:
            if AdmissionModel.save_certificate(request.form):
                flash('Certificate saved successfully!', 'success')
            else:
                flash('Error saving certificate.', 'danger')
        return redirect(url_for('academics.certificate_master'))

    page = request.args.get('page', 1, type=int)
    per_page = 10
    items, total = AdmissionModel.get_certificates(page=page, per_page=per_page)
    
    pagination = {
        'page': page, 'per_page': per_page, 'total': total,
        'total_pages': math.ceil(total / per_page) if total else 1,
        'has_prev': page > 1,
        'has_next': page < (math.ceil(total / per_page) if total else 1)
    }
    page_range = get_pagination_range(page, pagination['total_pages'])
    return render_template('academics/certificate_master.html', items=items, pagination=pagination, page_range=page_range)

@academics_bp.route('/api/student/profile_basic/<int:sid>')
def api_get_student_profile_basic(sid):
    data = StudentModel.get_student_profile_basic(sid)
    if data:
        return jsonify(clean_json_data(data))
    return jsonify({'error': 'Student not found'}), 404

@academics_bp.route('/student_biodata', methods=['GET', 'POST'])
@academics_bp.route('/student_biodata/<int:sid>', methods=['GET', 'POST'])
@permission_required('Student BioData')
def student_biodata(sid=None):
    if request.method == 'POST':
        if StudentModel.save_student_biodata(request.form, session['user_id']):
            flash('Student BioData saved successfully!', 'success')
        else:
            flash('Error saving student BioData.', 'danger')
        return redirect(url_for('academics.student_biodata', sid=request.form.get('pk_sid')))
    
    if not sid:
        sid = request.args.get('sid')
        
    student_data = clean_json_data(StudentModel.get_student_all_details(sid)) if sid else None
    lookups = StudentModel.get_student_lookups()
    
    return render_template('academics/student_biodata.html', student_data=student_data, lookups=lookups)

@academics_bp.route('/api/student/get_full_details')
def api_get_student_details():
    sid = request.args.get('sid')
    enrollment_no = request.args.get('enrollment_no')
    
    if enrollment_no:
        basic = StudentModel.get_student_by_enrollment(enrollment_no)
        if basic:
            sid = basic['pk_sid']
        else:
            return jsonify({'error': 'Student not found'}), 404
            
    if not sid:
        return jsonify({'error': 'No student identifier provided'}), 400
        
    data = StudentModel.get_student_all_details(sid)
    if data:
        # Format dates for JSON (clean_json_data also handles this, but keeping for explicitness)
        if data['basic'].get('dob'): data['basic']['dob'] = data['basic']['dob'].isoformat()
        if data['basic'].get('FatherDOB'): data['basic']['FatherDOB'] = data['basic']['FatherDOB'].isoformat()
        if data['basic'].get('MotherDOB'): data['basic']['MotherDOB'] = data['basic']['MotherDOB'].isoformat()
        if data['basic'].get('PerentMarriedDate'): data['basic']['PerentMarriedDate'] = data['basic']['PerentMarriedDate'].isoformat()
        
        return jsonify(clean_json_data(data))
    return jsonify({'error': 'Student details not found'}), 404

@academics_bp.route('/upload_certificate', methods=['POST'])
@permission_required('Student Registration')
def upload_certificate():
    if 'cert_file' not in request.files:
        return jsonify({'success': False, 'message': 'No file part'})
    
    file = request.files['cert_file']
    cert_id = request.form.get('upload_cert_id')
    sid = request.form.get('sid') # Optional, for new reg we might use session or temp ID
    
    if file.filename == '':
        return jsonify({'success': False, 'message': 'No selected file'})
    
    if file:
        filename = secure_filename(file.filename)
        # Store in temp directory or final path
        upload_path = os.path.join('app/static/uploads/certificates', filename)
        os.makedirs(os.path.dirname(upload_path), exist_ok=True)
        file.save(upload_path)
        
        # Save to DB if sid is present
        if sid:
            sql = """INSERT INTO Sms_StudentCertificateUpload_Dtl (fk_sid, UploadCertificateFileName, OriginalFileName, FilePath, fk_certificateId)
                     VALUES (?, ?, ?, ?, ?)"""
            DB.execute(sql, [sid, filename, file.filename, upload_path, cert_id])
            
        return jsonify({'success': True, 'filename': filename})

@academics_bp.route('/api/search_students')
@permission_required('Student Registration')
def api_search_students():
    filters = {
        'name': request.args.get('name', '').strip(),
        'gender': request.args.get('gender', '').strip(),
        'college_id': request.args.get('college_id', '').strip(),
        'session_id': request.args.get('session_id', '').strip(),
        'degree_id': request.args.get('degree_id', '').strip(),
        'semester_id': request.args.get('semester_id', '').strip(),
        'branch_id': request.args.get('branch_id', '').strip(),
        'seat_type_id': request.args.get('seat_type_id', '').strip(),
        'cat_id': request.args.get('cat_id', '').strip(),
        'admission_no': request.args.get('admission_no', '').strip(),
        'reg_status': request.args.get('reg_status', '').strip(),
    }
    # Remove empty values
    filters = {k: v for k, v in filters.items() if v}
    if not filters:
        return jsonify([])
    rows = StudentModel.get_students_by_filter(filters)
    result = []
    for r in rows:
        result.append({
            'pk_sid': r['pk_sid'],
            'fullname': r.get('fullname') or '',
            'AdmissionNo': r.get('AdmissionNo') or '',
            'enrollmentno': r.get('enrollmentno') or '',
            'collegename': r.get('collegename') or '',
            'degreename': r.get('degreename') or '',
            'semester_roman': (r.get('semester_roman') or '').strip(),
            'branchname': r.get('branchname') or '',
            'seatype': r.get('seatype') or '',
            'category': r.get('category') or '',
            'reg_status': r.get('reg_status') or '',
            'adm_session_name': r.get('adm_session_name') or '',
        })
    return jsonify(result)

@academics_bp.route('/student_registration', methods=['GET', 'POST'])
@permission_required('Student Registration')
def student_registration():
    import decimal as _decimal
    if request.method == 'POST':
        form_data = request.form.to_dict()
        pk_sid = form_data.get('pk_sid', '').strip()
        action = form_data.get('action', 'SAVE_BASIC').upper()

        if action == 'DELETE_STUDENT':
            del_sid = (form_data.get('del_sid') or '').strip()
            if del_sid:
                ok, msg = StudentModel.delete_student(del_sid)
                flash(msg, 'success' if ok else 'danger')
            return redirect(url_for('academics.student_registration'))

        if action == 'SAVE_QUALIFICATION':
            if not pk_sid:
                flash('Please save basic details first before saving qualifications.', 'warning')
            else:
                exam_ids   = request.form.getlist('exam_id[]')
                exam_names = request.form.getlist('exam_name[]')
                boards     = request.form.getlist('board[]')
                years      = request.form.getlist('year[]')
                roll_nos   = request.form.getlist('roll_no[]')
                add_insts  = request.form.getlist('addofinst[]')
                cgpas      = request.form.getlist('cgpa[]')
                pers       = request.form.getlist('per[]')
                subjects   = request.form.getlist('subjects[]')
                qual_rows = []
                for i in range(max(len(exam_ids), len(boards), len(years))):
                    qual_rows.append({
                        'exam_id':   exam_ids[i] if i < len(exam_ids) else '',
                        'exam_name': exam_names[i] if i < len(exam_names) else '',
                        'board':     boards[i] if i < len(boards) else '',
                        'year':      years[i] if i < len(years) else '',
                        'roll_no':   roll_nos[i] if i < len(roll_nos) else '',
                        'addofinst': add_insts[i] if i < len(add_insts) else '',
                        'cgpa':      cgpas[i] if i < len(cgpas) else '',
                        'per':       pers[i] if i < len(pers) else '',
                        'subjects':  subjects[i] if i < len(subjects) else '',
                    })
                if StudentModel.save_student_qualifications(pk_sid, qual_rows):
                    flash('Qualifications saved successfully!', 'success')
                else:
                    flash('Error saving qualifications.', 'danger')
            return redirect(url_for('academics.student_registration') + (f'?sid={pk_sid}&tab=qualification' if pk_sid else '?tab=qualification'))

        if action == 'SAVE_MEDIA':
            if not pk_sid:
                flash('Please save basic details first before uploading photo/signature.', 'warning')
                return redirect(url_for('academics.student_registration', tab='certificate'))
            photo_f = request.files.get('student_photo')
            sign_f = request.files.get('student_signature')
            p_bytes = p_ct = p_fn = s_bytes = s_ct = s_fn = None
            if photo_f and photo_f.filename:
                p_bytes = photo_f.read()
                if len(p_bytes) > 51200:
                    flash('Student photo size must not exceed 50 KB.', 'danger')
                    return redirect(url_for('academics.student_registration', sid=pk_sid, tab='certificate'))
                p_ct = photo_f.mimetype or 'image/jpeg'
                p_fn = secure_filename(photo_f.filename)
            if sign_f and sign_f.filename:
                s_bytes = sign_f.read()
                if len(s_bytes) > 1048576:
                    flash('Signature size must not exceed 1 MB.', 'danger')
                    return redirect(url_for('academics.student_registration', sid=pk_sid, tab='certificate'))
                s_ct = sign_f.mimetype or 'image/jpeg'
                s_fn = secure_filename(sign_f.filename)
            StudentModel.save_student_photo_signature(pk_sid, p_bytes, p_ct, p_fn, s_bytes, s_ct, s_fn)
            flash('Student photo/signature saved successfully!', 'success')
            return redirect(url_for('academics.student_registration', sid=pk_sid, tab='certificate'))

        if action == 'SAVE_CANCEL':
            if not pk_sid:
                flash('Please select a student first before saving registration cancellation.', 'warning')
                return redirect(url_for('academics.student_registration', tab='cancel'))
            StudentModel.save_registration_cancel(pk_sid, form_data, session.get('user_id'))
            flash('Registration cancellation details updated successfully!', 'success')
            return redirect(url_for('academics.student_registration', sid=pk_sid, tab='cancel'))

        # Default: save basic details
        if pk_sid:
            form_data['pk_sid'] = pk_sid
        result = StudentModel.save_student(form_data)
        if isinstance(result, int) and not isinstance(result, bool) and result > 0:
            flash('Student saved successfully!', 'success')
            sid = pk_sid or str(result)
        elif result is True:
            flash('Student saved successfully!', 'success')
            sid = pk_sid or ''
        else:
            flash(f'Error saving student: {result}', 'danger')
            sid = pk_sid or ''
        return redirect(url_for('academics.student_registration') + (f'?sid={sid}' if sid else ''))

    sd = None
    qualifications = []
    certificates = []
    sid = request.args.get('sid', '').strip()
    active_tab = request.args.get('tab', 'basic')
    copy_last = request.args.get('copy_last') == '1'
    if not sid:
        enroll = request.args.get('enroll', '').strip()
        if enroll:
            row = StudentModel.get_student_by_enrollment(enroll)
            if row:
                sid = str(row['pk_sid'])
    if sid:
        details = StudentModel.get_student_all_details(sid)
        if details and details.get('basic'):
            sd = dict(details['basic'])
            sd['has_photo'] = bool(sd.get('photoimage') or sd.get('photobind'))
            sd['has_sign'] = bool(sd.get('imgattach_s'))
            for k, v in list(sd.items()):
                if hasattr(v, 'strftime'):
                    sd[k] = v.strftime('%d/%m/%Y')
                elif isinstance(v, _decimal.Decimal):
                    sd[k] = int(v) if v == int(v) else float(v)
                elif isinstance(v, (bytes, bytearray, memoryview)):
                    sd[k] = None
        qualifications = StudentModel.get_student_qualifications(sid)
        certificates   = StudentModel.get_student_certificates(sid)
    elif copy_last:
        last_row = StudentModel.get_last_student_entry()
        if last_row:
            sd = dict(last_row)
            for k, v in list(sd.items()):
                if hasattr(v, 'strftime'):
                    sd[k] = v.strftime('%d/%m/%Y')
            sd['is_copy_template'] = True

    lookups = StudentModel.get_student_lookups()
    return render_template('academics/student_registration.html',
                           lookups=lookups, sd=sd,
                           qualifications=qualifications,
                           certificates=certificates,
                           active_tab=active_tab)


@academics_bp.route('/api/state/<int:state_id>/districts')
def api_state_districts(state_id):
    rows = DB.fetch_all("""
        SELECT D.pk_districid AS id, D.Description AS name
        FROM SMS_StateDistrict_Map M
        INNER JOIN distric_mst D ON M.fk_districtid = D.pk_districid
        WHERE M.fk_stateid = ?
        ORDER BY D.Description
    """, [state_id])
    if not rows:
        rows = DB.fetch_all("SELECT pk_districid AS id, Description AS name FROM distric_mst ORDER BY Description")
    return jsonify(clean_json_data(rows))


@academics_bp.route('/student_media/<int:sid>/<kind>')
@permission_required('Student Registration')
def student_media(sid, kind):
    if kind == 'photo':
        row = DB.fetch_one("SELECT COALESCE(photoimage, photobind) AS blob, contenttype_p AS ct FROM SMS_Student_Mst WHERE pk_sid = ?", [sid])
    else:
        row = DB.fetch_one("SELECT imgattach_s AS blob, contenttype_s AS ct FROM SMS_Student_Mst WHERE pk_sid = ?", [sid])
    if not row or not row.get('blob'):
        abort(404)
    b = bytes(row['blob'])
    ct = (row.get('ct') or '').strip()
    if not ct:
        ct = 'image/png' if b[:4] == b'\x89PNG' else ('image/gif' if b[:3] == b'GIF' else 'image/jpeg')
    resp = make_response(b)
    resp.headers['Content-Type'] = ct
    resp.headers['Cache-Control'] = 'no-store, no-cache, must-revalidate, private, max-age=0'
    return resp

@academics_bp.route('/student_password', methods=['GET', 'POST'])
@permission_required('Student Password')
def student_password():
    if request.method == 'POST':
        en = (request.form.get('enrollment_no') or '').strip()
        new_pwd = (request.form.get('new_password') or '').strip()
        conf_pwd = (request.form.get('confirm_password') or '').strip()
        if not en or not new_pwd or not conf_pwd:
            flash('Enrollment No., New Password and Confirm New Password are required.', 'warning')
        elif len(new_pwd) > 10:
            flash('New Password cannot exceed 10 characters.', 'warning')
        elif new_pwd != conf_pwd:
            flash('New Password and Confirm New Password do not match.', 'danger')
        else:
            ok, msg = StudentModel.update_student_password(en, new_pwd, session.get('user_id') or session.get('username') or 'Admin')
            flash(msg, 'success' if ok else 'danger')
        return redirect(url_for('academics.student_password'))

    return render_template('academics/student_password.html')

@academics_bp.route('/view_student_password', methods=['GET', 'POST'])
@permission_required('View Student Password')
def view_student_password():
    student_password = None
    enrollment_no = None
    action = None
    if request.method == 'POST':
        enrollment_no = (request.form.get('enrollment_no') or '').strip()
        action = (request.form.get('action') or '').strip()

        if not enrollment_no:
            flash('Please enter Enrollment No.', 'warning')
        elif action == 'Get Password':
            student_password = StudentModel.get_student_password(enrollment_no)
            if not student_password:
                flash('Student not found or password not available.', 'warning')
        elif action == 'Unprocess':
            if StudentModel.unprocess_student(enrollment_no):
                flash('Student unprocessed successfully for ' + enrollment_no, 'success')
            else:
                flash('Student not found for Enrollment No.: ' + enrollment_no, 'danger')
        elif action == 'Unlock Biodata':
            if StudentModel.unlock_student_biodata(enrollment_no):
                flash('Biodata unlocked successfully for ' + enrollment_no, 'success')
            else:
                flash('Student not found or could not unlock biodata.', 'danger')
        elif action == 'Card Entry Submit':
            if StudentModel.update_card_entry_status(enrollment_no):
                flash('Card entry status updated for ' + enrollment_no, 'success')
            else:
                flash('Student not found for Enrollment No.: ' + enrollment_no, 'danger')

    return render_template('academics/view_student_password.html',
                           student_password=student_password,
                           enrollment_no=enrollment_no,
                           action=action)

@academics_bp.route('/validate_student/<enrollment_no>')
@permission_required('Back Course Entry')
def validate_student(enrollment_no):
    student = StudentModel.get_student_by_enrollment(enrollment_no)
    if student:
        info = DB.fetch_one("""
            SELECT S.pk_sid, S.fullname,
                   ISNULL(C.collegename, '') AS collegename,
                   ISNULL(D.degreename, '') AS degreename,
                   ISNULL(LTRIM(RTRIM(SEM.semester_roman)), '') AS semester_roman
            FROM SMS_Student_Mst S
            LEFT JOIN SMS_College_Mst C ON S.fk_collegeid = C.pk_collegeid
            LEFT JOIN SMS_Degree_Mst D ON S.fk_degreeid = D.pk_degreeid
            LEFT JOIN SMS_DegreeCycle_Mst DC ON S.fk_degreecycleidcurrent = DC.pk_degreecycleid
            LEFT JOIN SMS_Semester_Mst SEM ON DC.fk_semesterid = SEM.pk_semesterid
            WHERE S.pk_sid = ?
        """, [student['pk_sid']]) or {}
        return jsonify({
            'success': True,
            'name': (info.get('fullname') or student['fullname'] or '').strip(),
            'sid': student['pk_sid'],
            'college': (info.get('collegename') or '').strip(),
            'degree': (info.get('degreename') or '').strip(),
            'semester': (info.get('semester_roman') or '').strip(),
        })
    return jsonify({'success': False, 'message': 'Student not found.'})

@academics_bp.route('/search_courses')
@permission_required('Back Course Entry')
def search_courses():
    code = request.args.get('code', '')
    query = "SELECT pk_courseid as id, coursecode + ' - ' + coursename as name FROM SMS_Course_Mst WHERE coursecode LIKE ? ORDER BY coursecode"
    courses = DB.fetch_all(query, [f'%{code}%'])
    return jsonify(courses)

@academics_bp.route('/api/back_courses/<enrollment_no>')
@permission_required('Back Course Entry')
def api_back_courses(enrollment_no):
    rows = StudentModel.get_back_courses(enrollment_no)
    return jsonify(clean_json_data(rows))


@academics_bp.route('/back_course_entry', methods=['GET', 'POST'])
@permission_required('Back Course Entry')
def back_course_entry():
    if request.method == 'POST':
        action = (request.form.get('action') or 'SAVE').upper()
        if action == 'DELETE':
            b_id = request.form.get('b_id')
            if b_id and StudentModel.delete_back_course(b_id):
                flash('Back course entry deleted successfully!', 'success')
            else:
                flash('Could not delete back course entry.', 'warning')
            return redirect(url_for('academics.back_course_entry'))
        en = (request.form.get('enrollment_no') or '').strip()
        course_id = request.form.get('course_id')
        semester_id = request.form.get('semester_id')
        ok, msg = StudentModel.save_back_course(en, course_id, semester_id)
        flash(msg, 'success' if ok else 'warning')
        return redirect(url_for('academics.back_course_entry'))

    lookups = {
        'semesters': InfrastructureModel.get_all_semesters(),
    }
    return render_template('academics/back_course_entry.html', lookups=lookups)


@academics_bp.route('/api/seat_report/degrees')
def api_seat_report_degrees():
    college_id = request.args.get('college_id', '').strip()
    if not college_id:
        return jsonify([])
    rows = AcademicsModel.get_college_all_degrees(college_id)
    return jsonify(clean_json_data(rows))


@academics_bp.route('/college_degree_seat_report', methods=['GET', 'POST'])
@permission_required('College Degree Seat Report')
def college_degree_seat_report():
    filters = {
        'session_id': (request.args.get('session_id') or '').strip(),
        'college_id': (request.args.get('college_id') or '').strip(),
        'degree_id': (request.args.get('degree_id') or '').strip(),
        'branch_id': (request.args.get('branch_id') or '').strip(),
        'fmt': (request.args.get('fmt') or 'pdf').strip().lower(),
    }
    is_view = (request.args.get('view') == '1') or bool(request.args.get('fmt'))

    data, seat_types = [], []
    if is_view and filters['session_id'] and filters['college_id']:
        data, seat_types = SeatDetailModel.get_seat_report(filters)
        if not data:
            flash('No Record Found!', 'warning')

    fmt = filters['fmt'] if is_view else ''
    if fmt and data:
        col_nm = (data[0].get('collegename') or '').strip()
        deg_nm = (data[0].get('degreename') or '').strip()
        sess_nm = (data[0].get('sessionname') or '').strip()
        today_str = datetime.now().strftime('%m/%d/%Y')

        if fmt == 'excel':
            import xlsxwriter
            output = io.BytesIO()
            wb = xlsxwriter.Workbook(output, {'in_memory': True})
            ws = wb.add_worksheet('College Degree Seat Report')

            border = {'border': 1, 'border_color': '#000000'}
            fmt_univ = wb.add_format({'bold': True, 'font_size': 12, 'align': 'center', 'valign': 'vcenter', 'font_name': 'Arial'})
            fmt_rpt = wb.add_format({'bold': True, 'font_size': 10, 'align': 'center', 'valign': 'vcenter', 'font_name': 'Arial'})
            fmt_meta_l = wb.add_format({'bold': True, 'font_size': 9.5, 'align': 'left', 'valign': 'vcenter', 'font_name': 'Arial'})
            fmt_meta_r = wb.add_format({'bold': True, 'font_size': 9.5, 'align': 'right', 'valign': 'vcenter', 'font_name': 'Arial'})
            fmt_sec = wb.add_format({'bold': True, 'underline': 1, 'font_size': 9.5, 'align': 'left', 'valign': 'vcenter', 'font_name': 'Arial'})
            fmt_hdr = wb.add_format({'bold': True, 'font_size': 9.5, 'align': 'center', 'valign': 'vcenter', 'text_wrap': True, 'font_name': 'Arial', **border})
            fmt_cell_l = wb.add_format({'font_size': 9.5, 'align': 'left', 'valign': 'vcenter', 'font_name': 'Arial', **border})
            fmt_cell_c = wb.add_format({'font_size': 9.5, 'align': 'center', 'valign': 'vcenter', 'font_name': 'Arial', **border})
            fmt_sign = wb.add_format({'bold': True, 'font_size': 9.5, 'align': 'center', 'valign': 'vcenter', 'text_wrap': True, 'font_name': 'Arial'})

            ws.merge_range(0, 0, 0, 4, 'CHAUDHARY CHARAN SINGH HARYANA AGRICULTURAL UNIVERSITY, HISAR', fmt_univ)
            ws.merge_range(1, 0, 1, 4, 'College Degree Seat Report', fmt_rpt)
            ws.merge_range(3, 0, 3, 4, f'College Name : {col_nm}', fmt_meta_l)
            ws.merge_range(4, 0, 4, 2, f'Degree Name : {deg_nm}', fmt_meta_l)
            ws.merge_range(4, 3, 4, 4, f'Academic Session : {sess_nm}', fmt_meta_r)
            ws.merge_range(5, 0, 5, 4, 'Seat Detail', fmt_sec)

            HDR_ROW = 7
            headers = ['S. No.', 'Department', 'Total Number\nof Seats', 'Filled', 'Vacant']
            for ci, h in enumerate(headers):
                ws.write(HDR_ROW, ci, h, fmt_hdr)
            ws.set_row(HDR_ROW, 28)

            ws.set_column(0, 0, 8)
            ws.set_column(1, 1, 44)
            ws.set_column(2, 2, 16)
            ws.set_column(3, 3, 12)
            ws.set_column(4, 4, 12)

            for i, row in enumerate(data, 1):
                r = HDR_ROW + i
                ws.write(r, 0, i, fmt_cell_c)
                ws.write(r, 1, row.get('Branchname') or '', fmt_cell_l)
                ws.write(r, 2, int(row.get('totseat') or 0), fmt_cell_c)
                ws.write(r, 3, int(row.get('filled') or 0), fmt_cell_c)
                ws.write(r, 4, int(row.get('vacant') or 0), fmt_cell_c)
                ws.set_row(r, 20)

            fr = HDR_ROW + len(data) + 2
            ws.merge_range(fr, 0, fr, 1, f'Date : {today_str}', fmt_meta_l)
            ws.write(fr + 1, 0, 'Place :', fmt_meta_l)
            ws.write(fr + 1, 2, 'REGISTRAR', fmt_sign)
            ws.merge_range(fr + 1, 3, fr + 1, 4, 'DIRECTOR OF ACADEMICS AND\nRESEARCH', fmt_sign)
            ws.set_row(fr + 1, 26)

            wb.close()
            output.seek(0)
            return send_file(output, download_name='College_Degree_Seat_Report.xlsx',
                             as_attachment=True,
                             mimetype='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet')

        elif fmt == 'word':
            from html import escape as html_esc
            rows_html = []
            for i, row in enumerate(data, 1):
                rows_html.append(
                    f"<tr>"
                    f"<td align='center'>{i}</td>"
                    f"<td>{html_esc(str(row.get('Branchname') or ''))}</td>"
                    f"<td align='center'>{int(row.get('totseat') or 0)}</td>"
                    f"<td align='center'>{int(row.get('filled') or 0)}</td>"
                    f"<td align='center'>{int(row.get('vacant') or 0)}</td>"
                    f"</tr>"
                )
            doc_html = (
                "<html><head><meta charset='utf-8'><style>"
                "body{font-family:Arial,Helvetica,sans-serif;font-size:10pt;color:#000;}"
                "table.grid{width:100%;border-collapse:collapse;margin-top:8px;}"
                "table.grid th,table.grid td{border:1px solid #000;padding:5px 8px;font-size:9.5pt;}"
                "table.grid th{font-weight:bold;text-align:center;background:#fff;}"
                "</style></head><body>"
                "<h3 style='text-align:center;margin:2px 0;'>CHAUDHARY CHARAN SINGH HARYANA AGRICULTURAL<br/>UNIVERSITY, HISAR</h3>"
                "<h4 style='text-align:center;margin:6px 0 14px 0;'>College Degree Seat Report</h4>"
                f"<p style='margin:4px 0;'><b>College Name : {html_esc(col_nm)}</b></p>"
                f"<table width='100%' style='border:0;margin:4px 0;'><tr>"
                f"<td><b>Degree Name : {html_esc(deg_nm)}</b></td>"
                f"<td align='right'><b>Academic Session : {html_esc(sess_nm)}</b></td>"
                f"</tr></table>"
                "<p style='margin:8px 0 4px 0;'><b><u>Seat Detail</u></b></p>"
                "<table class='grid'><thead><tr>"
                "<th width='8%'>S. No.</th>"
                "<th width='52%'>Department</th>"
                "<th width='16%'>Total Number<br/>of Seats</th>"
                "<th width='12%'>Filled</th>"
                "<th width='12%'>Vacant</th>"
                f"</tr></thead><tbody>{''.join(rows_html)}</tbody></table>"
                f"<p style='margin-top:18px;'><b>Date :</b> &nbsp; {today_str}</p>"
                "<table width='100%' style='border:0;margin-top:6px;'><tr>"
                "<td width='30%'><b>Place :</b></td>"
                "<td width='35%' align='center'><b>REGISTRAR</b></td>"
                "<td width='35%' align='center'><b>DIRECTOR OF ACADEMICS AND<br/>RESEARCH</b></td>"
                "</tr></table></body></html>"
            )
            response = make_response(doc_html.encode('utf-8'))
            response.headers['Content-Type'] = 'application/msword; charset=utf-8'
            response.headers['Content-Disposition'] = 'attachment; filename=College_Degree_Seat_Report.doc'
            return response

        elif fmt == 'pdf':
            from reportlab.lib.pagesizes import A4
            from reportlab.lib import colors
            from reportlab.lib.styles import ParagraphStyle
            from reportlab.lib.enums import TA_CENTER, TA_LEFT, TA_RIGHT
            from reportlab.platypus import SimpleDocTemplate, Table, TableStyle, Paragraph, Spacer, Image as RLImage

            pdf_buf = io.BytesIO()
            doc = SimpleDocTemplate(
                pdf_buf,
                pagesize=A4,
                leftMargin=26,
                rightMargin=26,
                topMargin=20,
                bottomMargin=26,
                title='College Degree Seat Report',
            )
            usable_w = A4[0] - 52  # ~543pt

            st_univ = ParagraphStyle('univ', fontName='Helvetica-Bold', fontSize=12.5, leading=16, alignment=TA_CENTER, textColor=colors.black)
            st_rpt = ParagraphStyle('rpt', fontName='Helvetica-Bold', fontSize=10.5, leading=14, alignment=TA_CENTER, textColor=colors.black)
            st_meta_l = ParagraphStyle('ml', fontName='Helvetica-Bold', fontSize=9.5, leading=13, alignment=TA_LEFT, textColor=colors.black)
            st_meta_r = ParagraphStyle('mr', fontName='Helvetica-Bold', fontSize=9.5, leading=13, alignment=TA_RIGHT, textColor=colors.black)
            st_th = ParagraphStyle('th', fontName='Helvetica-Bold', fontSize=9.5, leading=12, alignment=TA_CENTER, textColor=colors.black)
            st_td_l = ParagraphStyle('tdl', fontName='Helvetica', fontSize=9.5, leading=12, alignment=TA_LEFT, textColor=colors.black)
            st_td_c = ParagraphStyle('tdc', fontName='Helvetica', fontSize=9.5, leading=12, alignment=TA_CENTER, textColor=colors.black)
            st_dt = ParagraphStyle('dt', fontName='Helvetica', fontSize=9.5, leading=13, alignment=TA_LEFT, textColor=colors.black)
            st_sign_c = ParagraphStyle('sc', fontName='Helvetica-Bold', fontSize=9.5, leading=13, alignment=TA_CENTER, textColor=colors.black)

            from xml.sax.saxutils import escape as xml_esc
            story = []

            # Logo + University Header (exact live layout)
            logo_path = os.path.join(current_app.root_path, 'static', 'images', 'logo.png')
            logo_flow = RLImage(logo_path, width=72, height=72) if os.path.exists(logo_path) else Paragraph('', st_univ)
            title_block = [
                Paragraph('CHAUDHARY CHARAN SINGH HARYANA AGRICULTURAL<br/>UNIVERSITY, HISAR', st_univ),
                Spacer(1, 10),
                Paragraph('College Degree Seat Report', st_rpt),
            ]
            hdr_tbl = Table([[logo_flow, title_block]], colWidths=[80, usable_w - 80])
            hdr_tbl.setStyle(TableStyle([
                ('VALIGN', (0, 0), (-1, -1), 'TOP'),
                ('LEFTPADDING', (0, 0), (-1, -1), 0),
                ('RIGHTPADDING', (0, 0), (-1, -1), 0),
                ('TOPPADDING', (0, 0), (-1, -1), 0),
                ('BOTTOMPADDING', (0, 0), (-1, -1), 0),
            ]))
            story.append(hdr_tbl)
            story.append(Spacer(1, 14))

            # Metadata block
            story.append(Paragraph(f'College Name : {xml_esc(col_nm)}', st_meta_l))
            story.append(Spacer(1, 8))

            meta2 = Table(
                [[Paragraph(f'Degree Name : {xml_esc(deg_nm)}', st_meta_l),
                  Paragraph(f'Academic Session : {xml_esc(sess_nm)}', st_meta_r)]],
                colWidths=[usable_w * 0.62, usable_w * 0.38],
            )
            meta2.setStyle(TableStyle([
                ('LEFTPADDING', (0, 0), (-1, -1), 0),
                ('RIGHTPADDING', (0, 0), (-1, -1), 0),
                ('TOPPADDING', (0, 0), (-1, -1), 0),
                ('BOTTOMPADDING', (0, 0), (-1, -1), 0),
            ]))
            story.append(meta2)
            story.append(Spacer(1, 10))
            story.append(Paragraph('<u>Seat Detail</u>', st_meta_l))
            story.append(Spacer(1, 10))

            # 5-column Seat Detail table
            tbl_data = [[
                Paragraph('S. No.', st_th),
                Paragraph('Department', st_th),
                Paragraph('Total Number<br/>of Seats', st_th),
                Paragraph('Filled', st_th),
                Paragraph('Vacant', st_th),
            ]]
            for i, row in enumerate(data, 1):
                tbl_data.append([
                    Paragraph(str(i), st_td_c),
                    Paragraph(xml_esc(str(row.get('Branchname') or '')), st_td_l),
                    Paragraph(str(int(row.get('totseat') or 0)), st_td_c),
                    Paragraph(str(int(row.get('filled') or 0)), st_td_c),
                    Paragraph(str(int(row.get('vacant') or 0)), st_td_c),
                ])

            seat_tbl = Table(tbl_data, colWidths=[44, usable_w - 246, 78, 62, 62], repeatRows=1)
            seat_tbl.setStyle(TableStyle([
                ('GRID', (0, 0), (-1, -1), 0.7, colors.black),
                ('VALIGN', (0, 0), (-1, -1), 'MIDDLE'),
                ('TOPPADDING', (0, 0), (-1, 0), 6),
                ('BOTTOMPADDING', (0, 0), (-1, 0), 6),
                ('TOPPADDING', (0, 1), (-1, -1), 5),
                ('BOTTOMPADDING', (0, 1), (-1, -1), 5),
                ('LEFTPADDING', (0, 0), (-1, -1), 6),
                ('RIGHTPADDING', (0, 0), (-1, -1), 6),
            ]))
            story.append(seat_tbl)
            story.append(Spacer(1, 18))

            # Footer: Date, Place, REGISTRAR, DIRECTOR OF ACADEMICS AND RESEARCH
            story.append(Paragraph(f'<b>Date :</b> &nbsp;&nbsp;{today_str}', st_dt))
            story.append(Spacer(1, 6))
            sign_tbl = Table(
                [[
                    Paragraph('<b>Place :</b>', st_meta_l),
                    Paragraph('REGISTRAR', st_sign_c),
                    Paragraph('DIRECTOR OF ACADEMICS AND<br/>RESEARCH', st_sign_c),
                ]],
                colWidths=[usable_w * 0.30, usable_w * 0.35, usable_w * 0.35],
            )
            sign_tbl.setStyle(TableStyle([
                ('VALIGN', (0, 0), (-1, -1), 'TOP'),
                ('LEFTPADDING', (0, 0), (-1, -1), 0),
                ('RIGHTPADDING', (0, 0), (-1, -1), 0),
                ('TOPPADDING', (0, 0), (-1, -1), 0),
                ('BOTTOMPADDING', (0, 0), (-1, -1), 0),
            ]))
            story.append(sign_tbl)

            doc.build(story)
            pdf_buf.seek(0)
            response = make_response(pdf_buf.getvalue())
            response.headers['Content-Type'] = 'application/pdf'
            response.headers['Content-Disposition'] = 'inline; filename=College_Degree_Seat_Report.pdf'
            return response

    loc_id = session.get('selected_loc')
    colleges_coded = DB.fetch_all("""
        SELECT pk_collegeid AS id,
               LTRIM(RTRIM(collegename)) + CASE WHEN ISNULL(LTRIM(RTRIM(collegecode)), '') <> ''
                    THEN ' ( ' + LTRIM(RTRIM(collegecode)) + ' )' ELSE '' END AS name
        FROM SMS_College_Mst WHERE fk_locid = ? ORDER BY collegename ASC
    """, [loc_id]) if loc_id else []
    if not colleges_coded:
        colleges_coded = DB.fetch_all("""
            SELECT pk_collegeid AS id,
                   LTRIM(RTRIM(collegename)) + CASE WHEN ISNULL(LTRIM(RTRIM(collegecode)), '') <> ''
                        THEN ' ( ' + LTRIM(RTRIM(collegecode)) + ' )' ELSE '' END AS name
            FROM SMS_College_Mst ORDER BY collegename ASC
        """)
    degrees_list = []
    branches_list = []
    if filters['college_id'] and filters['session_id']:
        degrees_list = AcademicsModel.get_college_all_degrees(filters['college_id'])
        if filters['degree_id']:
            branches_list = AcademicsModel.get_college_degree_specializations(filters['college_id'], filters['degree_id'])

    lookups = {
        'sessions': InfrastructureModel.get_sessions(),
        'colleges': colleges_coded,
        'degrees': degrees_list,
        'branches': branches_list,
    }
    return render_template('academics/college_degree_seat_report.html',
                           lookups=lookups, filters=filters,
                           data=data, seat_types=seat_types)

@academics_bp.route('/student_biodata_updation', methods=['GET', 'POST'])
@permission_required('Student Biodata Updation')
def student_biodata_updation():
    filters = {
        'college_id': request.args.get('college_id', '').strip(),
        'session_id': request.args.get('session_id', '').strip(),
        'degree_id': request.args.get('degree_id', '').strip(),
        'admission_no': request.args.get('admission_no', '').strip()
    }

    students = []
    if any(filters.values()):
        where = ["ISNULL(B.Submitstatus, 0) = 0"]
        params = []
        if filters['college_id']:
            where.append("B.fk_collegeid = ?")
            params.append(filters['college_id'])
        if filters['session_id']:
            where.append("B.fk_sessionid = ?")
            params.append(filters['session_id'])
        if filters['degree_id']:
            where.append("B.fk_degreeid = ?")
            params.append(filters['degree_id'])
        if filters['admission_no']:
            where.append("B.AdmissionNo LIKE ?")
            params.append(f"%{filters['admission_no']}%")
        students = DB.fetch_all(f"""
            SELECT B.PK_BDid,
                   LTRIM(RTRIM(ISNULL(B.FullName, ''))) AS fullname,
                   LTRIM(RTRIM(ISNULL(B.AdmissionNo, ''))) AS enrollmentno,
                   ISNULL(S.pk_sid, B.fk_Sid) AS pk_sid
            FROM SMS_StuBioData_DTL B
            OUTER APPLY (
                SELECT TOP 1 S1.pk_sid
                FROM SMS_Student_Mst S1
                WHERE (B.fk_Sid IS NOT NULL AND S1.pk_sid = B.fk_Sid)
                   OR (B.AdmissionNo IS NOT NULL AND LTRIM(RTRIM(S1.enrollmentno)) = LTRIM(RTRIM(B.AdmissionNo)))
                ORDER BY ISNULL(S1.IsRegCancel, 0) ASC, S1.pk_sid DESC
            ) S
            WHERE {' AND '.join(where)}
            ORDER BY B.PK_BDid ASC
        """, params)

    loc_id = session.get('selected_loc')
    colleges = []
    if loc_id:
        colleges = DB.fetch_all("""
            SELECT pk_collegeid as id,
                   CASE WHEN ISNULL(collegecode, '') <> '' THEN LTRIM(RTRIM(collegename)) + ' ( ' + LTRIM(RTRIM(collegecode)) + ' )'
                        ELSE LTRIM(RTRIM(collegename)) END as name
            FROM SMS_College_Mst
            WHERE fk_locid = ?
            ORDER BY collegename
        """, [loc_id])
    if not colleges:
        colleges = AcademicsModel.get_colleges_simple()

    lookups = {
        'colleges': colleges,
        'sessions': InfrastructureModel.get_sessions(),
        'degrees': AcademicsModel.get_college_all_degrees(filters['college_id']) if filters['college_id'] else []
    }

    return render_template('academics/student_biodata_updation.html',
                           lookups=lookups, filters=filters, students=students)

@academics_bp.route('/achievement_disciplinary', methods=['GET', 'POST'])
@permission_required('Achievement/ Disciplinary ')
def achievement_disciplinary():
    if request.method == 'POST':
        sid = request.form.get('sid')
        ach_dis = request.form.get('ach_dis', 'A')
        user_id = session.get('user_id', 'Admin')
        if sid:
            if ach_dis == 'A':
                activities = request.form.getlist('activity[]')
                act_types = request.form.getlist('activity_type[]')
                prizes = request.form.getlist('prize_type[]')
                saved = 0
                for i in range(len(activities)):
                    act_txt = (activities[i] or '').strip()
                    if act_txt:
                        at_id = act_types[i] if i < len(act_types) and act_types[i] else None
                        pr_id = prizes[i] if i < len(prizes) and prizes[i] else None
                        DB.execute("""
                            INSERT INTO SMS_StudentSportsRecreation_dtl
                            (FK_Sturegid, fk_activitytypeid, Activity, fk_prizeid, LastUpdatedBy, LastUpdated, apprv_status_dean)
                            VALUES (?, ?, ?, ?, ?, GETDATE(), 0)
                        """, [sid, at_id, act_txt, pr_id, user_id])
                        saved += 1
                flash(f'Saved {saved} achievement record(s).' if saved else 'Please enter at least one achievement.', 'success' if saved else 'warning')
            elif ach_dis == 'D':
                complaints = request.form.getlist('complaint[]')
                reported = request.form.getlist('reported_by[]')
                levels = request.form.getlist('complaint_level[]')
                actions = request.form.getlist('action_taken[]')
                saved = 0
                for i in range(len(complaints)):
                    cmp_txt = (complaints[i] or '').strip()
                    if cmp_txt:
                        rep_txt = (reported[i] or '').strip() if i < len(reported) else ''
                        lvl_id = levels[i] if i < len(levels) and levels[i] else None
                        act_txt = (actions[i] or '').strip() if i < len(actions) else ''
                        DB.execute("""
                            INSERT INTO SMS_StuDisciplinary_Dtl
                            (fk_sturegid, ComplaintDetail, ReportedByAndDate, fk_complaintlevelid, DisciplinaryActionTaken, LastUpdatedBy, LastUpdated, apprv_statusDis_dean)
                            VALUES (?, ?, ?, ?, ?, ?, GETDATE(), 0)
                        """, [sid, cmp_txt, rep_txt, lvl_id, act_txt, user_id])
                        saved += 1
                flash(f'Saved {saved} disciplinary record(s).' if saved else 'Please enter at least one disciplinary record.', 'success' if saved else 'warning')
        return redirect(url_for('academics.achievement_disciplinary',
                                enrollment_no=request.form.get('enrollment_no', ''),
                                search_by=request.form.get('search_by', 'R'),
                                ach_dis=ach_dis, show=1))

    enrollment_no = (request.args.get('enrollment_no') or '').strip()
    search_by = request.args.get('search_by', 'R')
    ach_dis = request.args.get('ach_dis', '')
    show = request.args.get('show', '')
    student = None
    existing_records = []
    if enrollment_no and show:
        if search_by == 'A':
            student = DB.fetch_one("SELECT TOP 1 * FROM SMS_Student_Mst WHERE LTRIM(RTRIM(enrollmentno)) = ? OR LTRIM(RTRIM(AdmissionNo)) = ?", [enrollment_no, enrollment_no])
        else:
            student = StudentModel.get_student_by_enrollment(enrollment_no)
        if student:
            if ach_dis == 'A':
                existing_records = DB.fetch_all("""
                    SELECT A.Pk_SsrId, A.Activity, A.fk_activitytypeid, A.fk_prizeid,
                           ISNULL(AT.ActivityName, '') AS activity_type_name,
                           ISNULL(P.prize, '') AS prize_name
                    FROM SMS_StudentSportsRecreation_dtl A
                    LEFT JOIN SMS_ActivityType_Mst AT ON A.fk_activitytypeid = AT.pk_activitytypeid
                    LEFT JOIN SMS_Prize_Mst P ON A.fk_prizeid = P.pk_prizeid
                    WHERE A.FK_Sturegid = ?
                    ORDER BY A.Pk_SsrId ASC
                """, [student['pk_sid']])
            elif ach_dis == 'D':
                existing_records = DB.fetch_all("""
                    SELECT D.pk_discid, D.ComplaintDetail, D.ReportedByAndDate, D.fk_complaintlevelid, D.DisciplinaryActionTaken
                    FROM SMS_StuDisciplinary_Dtl D
                    WHERE D.fk_sturegid = ?
                    ORDER BY D.pk_discid ASC
                """, [student['pk_sid']])

    activity_types = DB.fetch_all("SELECT pk_activitytypeid AS id, ActivityName AS name FROM SMS_ActivityType_Mst ORDER BY pk_activitytypeid")
    prizes = DB.fetch_all("SELECT pk_prizeid AS id, prize AS name FROM SMS_Prize_Mst ORDER BY pk_prizeid")
    try:
        complaint_levels = DB.fetch_all("SELECT pk_complaintlevelid AS id, LevelName AS name FROM SMS_LevelOfComplaint_Mst ORDER BY pk_complaintlevelid")
    except Exception:
        complaint_levels = [{'id': 1, 'name': 'Level1'}, {'id': 2, 'name': 'Level2'}, {'id': 9, 'name': 'Level3'}, {'id': 11, 'name': 'Level4'}, {'id': 12, 'name': 'Level5'}]

    return render_template('academics/achievement_disciplinary.html',
                           student=student, enrollment_no=enrollment_no, search_by=search_by,
                           ach_dis=ach_dis, show=show, existing_records=existing_records,
                           activity_types=activity_types, prizes=prizes, complaint_levels=complaint_levels)

@academics_bp.route('/achievement_disciplinary_approval', methods=['GET', 'POST'])
@permission_required('Achievement / Disciplinary Approval')
def achievement_disciplinary_approval():
    if request.method == 'POST':
        target = request.form.get('target', '')
        if target == 'achievement':
            _ok, _cat, _msg = StudentModel.update_achievement_approvals(
                request.form.getlist('all_ach_ids[]'),
                request.form.getlist('ach_approved[]'),
            )
            flash(_msg, _cat)
        elif target == 'disciplinary':
            _ok, _cat, _msg = StudentModel.update_disciplinary_approvals(
                request.form.getlist('all_disc_ids[]'),
                request.form.getlist('disc_approved[]'),
            )
            flash(_msg, _cat)
        else:
            flash('No records selected to submit.', 'warning')
        return redirect(url_for('academics.achievement_disciplinary_approval'))

    achievements = StudentModel.get_achievement_approvals()
    disciplinaries = StudentModel.get_disciplinary_approvals()
    return render_template('academics/achievement_disciplinary_approval.html',
                           achievements=achievements, disciplinaries=disciplinaries)

@academics_bp.route('/student_activity_management', methods=['GET', 'POST'])
@permission_required('Student Activity Management')
def student_activity_management():
    # Placeholder for student activity management
    return render_template('academics/student_activity_management.html')

@academics_bp.route('/student_personal_detail_report', methods=['GET', 'POST'])
@permission_required('Student Personal Detail Report')
def student_personal_detail_report():
    loc_id = session.get('selected_loc')
    colleges = []
    if loc_id:
        colleges = DB.fetch_all("""
            SELECT pk_collegeid as id,
                   CASE WHEN ISNULL(collegecode, '') <> '' THEN LTRIM(RTRIM(collegename)) + ' ( ' + LTRIM(RTRIM(collegecode)) + ' )'
                        ELSE LTRIM(RTRIM(collegename)) END as name
            FROM SMS_College_Mst WHERE fk_locid = ? ORDER BY collegename
        """, [loc_id])
    if not colleges:
        colleges = AcademicsModel.get_colleges_simple()

    lookups = {
        'colleges': colleges,
        'sessions': InfrastructureModel.get_sessions(),
        'degrees': AcademicsModel.get_college_all_degrees(colleges[0]['id']) if len(colleges) == 1 else AcademicsModel.get_all_degrees(),
        'semesters': InfrastructureModel.get_all_semesters()
    }

    if request.method == 'POST':
        filters = {
            'college_id': request.form.get('college_id', '0'),
            'session_id': request.form.get('session_id', '0'),
            'degree_id': request.form.get('degree_id', '0'),
            'semester_id': request.form.get('semester_id', '0'),
            'branch_id': request.form.get('branch_id', '0'),
            'rpt_type': request.form.get('rpt_type', '1'),
            'rpt_format': request.form.get('rpt_format', 'PDF'),
        }

        def fmt_date(val):
            if not val:
                return ''
            try:
                if hasattr(val, 'strftime'):
                    return val.strftime('%d/%m/%Y')
                return str(val)[:10]
            except Exception:
                return str(val) if val else ''

        try:
            data = StudentModel.get_student_personal_detail_report(filters)
        except Exception as e:
            import traceback; traceback.print_exc()
            flash(f'Error fetching data: {e}', 'danger')
            return render_template('academics/student_personal_detail_report.html', lookups=lookups)

        if not data:
            flash('No records found for the selected filters.', 'warning')
            return render_template('academics/student_personal_detail_report.html', lookups=lookups)

        # ========== WORD ==========
        if filters['rpt_format'] == 'Word':
            from html import escape as html_esc
            hdrs = ['S.No.', 'Admission No', 'Full Name', "Father's Name", "Mother's Name", 'DOB', 'Gender', 'College', 'Degree', 'Class', 'Category', 'Phone No', 'Status']
            th = ''.join(f"<th>{html_esc(h)}</th>" for h in hdrs)
            rows_html = []
            for idx, row in enumerate(data, 1):
                vals = [
                    str(idx), str(row.get('AdmissionNo') or row.get('enrollmentno') or ''),
                    str(row.get('fullname') or ''), str(row.get('fname') or ''), str(row.get('mname') or ''),
                    fmt_date(row.get('dob')), str(row.get('gender') or ''), str(row.get('collegename') or ''),
                    str(row.get('degreename') or ''), str(row.get('semester_roman') or ''),
                    str(row.get('category') or ''), str(row.get('phoneno') or ''), str(row.get('reg_status') or ''),
                ]
                rows_html.append('<tr>' + ''.join(f"<td>{html_esc(v)}</td>" for v in vals) + '</tr>')
            doc_html = (
                "<html><head><meta charset='utf-8'><style>"
                "body{font-family:Verdana,Arial,sans-serif;font-size:9pt;}h2,h4{text-align:center;margin:4px 0;}"
                "table{width:100%;border-collapse:collapse;margin-top:10px;}th,td{border:1px solid #000;padding:3px 5px;font-size:8pt;}"
                "th{background:#f0f0f0;}</style></head><body>"
                "<h2>CHAUDHARY CHARAN SINGH HARYANA AGRICULTURAL UNIVERSITY, HISAR</h2>"
                "<h4>STUDENT PERSONAL DETAIL REPORT</h4>"
                f"<table><thead><tr>{th}</tr></thead><tbody>{''.join(rows_html)}</tbody></table></body></html>"
            )
            response = make_response(doc_html.encode('utf-8'))
            response.headers['Content-Type'] = 'application/msword; charset=utf-8'
            response.headers['Content-Disposition'] = 'attachment; filename=Student_Personal_Detail_Report.doc'
            return response

        # ========== EXCEL ==========
        if filters['rpt_format'] == 'Excel':
            try:
                from openpyxl import Workbook
                from openpyxl.styles import PatternFill, Font, Alignment, Border, Side
                from openpyxl.utils import get_column_letter

                wb = Workbook()
                ws = wb.active
                ws.title = 'Student Personal Detail'

                navy   = PatternFill('solid', fgColor='1F3864')
                blue   = PatternFill('solid', fgColor='2E75B6')
                pale   = PatternFill('solid', fgColor='D9E1F2')
                white  = PatternFill('solid', fgColor='FFFFFF')
                alt    = PatternFill('solid', fgColor='EBF3FF')
                bold_white    = Font(name='Calibri', bold=True, color='FFFFFF', size=13)
                bold_white_sm = Font(name='Calibri', bold=True, color='FFFFFF', size=11)
                bold_dark     = Font(name='Calibri', bold=True, color='1F3864', size=10)
                normal        = Font(name='Calibri', size=10)
                center        = Alignment(horizontal='center', vertical='center', wrap_text=True)
                left          = Alignment(horizontal='left',   vertical='center', wrap_text=True)
                thin          = Side(style='thin',   color='8EA9C1')
                thick         = Side(style='medium', color='1F3864')
                thin_border   = Border(left=thin, right=thin, top=thin, bottom=thin)

                num_cols = 22
                last_col = get_column_letter(num_cols)

                ws.append(['CHAUDHARY CHARAN SINGH HARYANA AGRICULTURAL UNIVERSITY, HISAR'])
                ws.merge_cells(f'A1:{last_col}1')
                ws['A1'].fill = navy
                ws['A1'].font = bold_white
                ws['A1'].alignment = center
                ws.row_dimensions[1].height = 28

                ws.append(['Student Personal Detail Report'])
                ws.merge_cells(f'A2:{last_col}2')
                ws['A2'].fill = blue
                ws['A2'].font = bold_white_sm
                ws['A2'].alignment = center
                ws.row_dimensions[2].height = 20

                ws.append([f'Generated on: {datetime.now().strftime("%d/%m/%Y %H:%M")}'])
                ws.merge_cells(f'A3:{last_col}3')
                ws['A3'].fill = pale
                ws['A3'].font = Font(name='Calibri', italic=True, size=9, color='1F3864')
                ws['A3'].alignment = center
                ws.row_dimensions[3].height = 16

                headers = [
                    'S.No.', 'Admission No', 'Enrollment No', 'Full Name', "Father's Name",
                    "Mother's Name", 'Date of Birth', 'Date of Admission', 'Gender',
                    'Qualifying Exam', 'Board / University', 'Postal Address',
                    'College', 'Degree', 'Specialization', 'Class', 'Session', 'Seat Type',
                    'Category', 'Phone No', 'Is Resident', 'Reg. Status'
                ]
                col_widths = [6, 14, 14, 25, 22, 22, 14, 16, 9, 25, 28, 35,
                              30, 25, 25, 8, 18, 14, 14, 14, 11, 12]
                ws.append(headers)
                for ci, (h, w) in enumerate(zip(headers, col_widths), start=1):
                    cell = ws.cell(row=4, column=ci)
                    cell.fill = pale
                    cell.font = bold_dark
                    cell.alignment = center
                    cell.border = Border(left=thick, right=thick, top=thick, bottom=thick)
                    ws.column_dimensions[get_column_letter(ci)].width = w
                ws.row_dimensions[4].height = 28
                ws.auto_filter.ref = f'A4:{last_col}4'
                ws.freeze_panes = 'A5'

                center_cols = {1, 7, 8, 9, 16, 20, 21, 22}
                for idx, row in enumerate(data, start=1):
                    fill = white if idx % 2 == 0 else alt
                    values = [
                        idx,
                        row.get('AdmissionNo', ''),
                        row.get('enrollmentno', ''),
                        row.get('fullname', ''),
                        row.get('fname', ''),
                        row.get('mname', ''),
                        fmt_date(row.get('dob')),
                        fmt_date(row.get('DateOfAdmission')),
                        row.get('gender', ''),
                        row.get('qual_exam', ''),
                        row.get('board_university', ''),
                        row.get('address', ''),
                        row.get('collegename', ''),
                        row.get('degreename', ''),
                        row.get('specialization', ''),
                        row.get('semester_roman', ''),
                        row.get('sessionname', ''),
                        row.get('seatype', ''),
                        row.get('category', ''),
                        row.get('phoneno', ''),
                        'YES' if row.get('is_resident') else 'NO',
                        row.get('reg_status', ''),
                    ]
                    ws.append(values)
                    r = 4 + idx
                    for ci in range(1, num_cols + 1):
                        cell = ws.cell(row=r, column=ci)
                        cell.fill = fill
                        cell.font = normal
                        cell.alignment = center if ci in center_cols else left
                        cell.border = thin_border

                footer_row = 5 + len(data)
                ws.append([f'Total Records: {len(data)}  |  HAU ERP System'])
                ws.merge_cells(f'A{footer_row}:{last_col}{footer_row}')
                ws[f'A{footer_row}'].fill = pale
                ws[f'A{footer_row}'].font = Font(name='Calibri', bold=True, size=9, color='1F3864')
                ws[f'A{footer_row}'].alignment = center
                ws.sheet_properties.pageSetUpPr.fitToPage = True
                ws.page_setup.orientation = 'landscape'
                ws.page_setup.fitToWidth = 1

                output = io.BytesIO()
                wb.save(output)
                output.seek(0)
                return send_file(output,
                                 download_name='Student_Personal_Detail_Report.xlsx',
                                 as_attachment=True,
                                 mimetype='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet')
            except Exception as e:
                import traceback; traceback.print_exc()
                flash(f'Excel error: {e}', 'danger')
                return render_template('academics/student_personal_detail_report.html', lookups=lookups)

        # ========== PDF ==========
        try:
            from reportlab.lib.pagesizes import A4
            from reportlab.platypus import SimpleDocTemplate, Table, TableStyle, Paragraph, Spacer, Image, PageBreak
            from reportlab.lib import colors
            from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle
            from reportlab.lib.units import inch, mm

            navy_color = colors.HexColor('#1F3864')
            blue_color = colors.HexColor('#2E75B6')
            pale_color = colors.HexColor('#D9E1F2')
            alt_color  = colors.HexColor('#EBF3FF')

            buffer = io.BytesIO()
            doc = SimpleDocTemplate(buffer, pagesize=A4,
                                    rightMargin=18*mm, leftMargin=18*mm,
                                    topMargin=20*mm, bottomMargin=25*mm)
            elements = []
            styles = getSampleStyleSheet()

            title_style   = ParagraphStyle('T', parent=styles['Normal'],
                                           fontName='Helvetica-Bold', fontSize=12, alignment=1,
                                           textColor=colors.white, spaceAfter=2)
            label_style   = ParagraphStyle('L', parent=styles['Normal'],
                                           fontName='Helvetica-Bold', fontSize=9,
                                           textColor=navy_color)
            value_style   = ParagraphStyle('V', parent=styles['Normal'],
                                           fontName='Helvetica', fontSize=9,
                                           textColor=colors.black)
            heading_style = ParagraphStyle('H', parent=styles['Normal'],
                                           fontName='Helvetica-Bold', fontSize=10,
                                           textColor=navy_color, alignment=1, spaceAfter=4)

            logo_path = os.path.join(current_app.root_path, 'static', 'images', 'logo.png')

            def page_footer(canvas, doc):
                canvas.saveState()
                canvas.setFont('Helvetica', 8)
                canvas.setFillColor(colors.grey)
                canvas.drawCentredString(A4[0] / 2.0, 12*mm,
                                         f'Page {canvas.getPageNumber()}  |  HAU ERP System  |  Confidential')
                canvas.restoreState()

            if os.path.exists(logo_path):
                img = Image(logo_path, width=0.75*inch, height=0.75*inch)
                hdr_data = [[img, Paragraph('CHAUDHARY CHARAN SINGH<br/>HARYANA AGRICULTURAL UNIVERSITY, HISAR', title_style)]]
            else:
                hdr_data = [['', Paragraph('CHAUDHARY CHARAN SINGH<br/>HARYANA AGRICULTURAL UNIVERSITY, HISAR', title_style)]]

            hdr_table = Table(hdr_data, colWidths=[0.9*inch, 4.8*inch])
            hdr_table.setStyle(TableStyle([
                ('BACKGROUND', (0, 0), (-1, -1), navy_color),
                ('VALIGN',     (0, 0), (-1, -1), 'MIDDLE'),
                ('ALIGN',      (0, 0), (0,  0),  'CENTER'),
                ('TOPPADDING',    (0, 0), (-1, -1), 8),
                ('BOTTOMPADDING', (0, 0), (-1, -1), 8),
            ]))
            elements.append(hdr_table)
            elements.append(Spacer(1, 6))
            elements.append(Paragraph('STUDENT PERSONAL DETAIL REPORT', heading_style))
            elements.append(Spacer(1, 4))

            pw = doc.width

            def lv(label, value):
                return [Paragraph(label, label_style),
                        Paragraph(str(value) if value else '---', value_style)]

            for i, row in enumerate(data):
                dob_str  = fmt_date(row.get('dob'))
                doa_str  = fmt_date(row.get('DateOfAdmission'))
                resident = 'YES' if row.get('is_resident') else 'NO'
                adm_no   = row.get('AdmissionNo') or row.get('enrollmentno') or ''

                card_hdr = Table(
                    [[Paragraph(f"Admission No: {adm_no}", label_style),
                      Paragraph(f"Status: {row.get('reg_status', '')}", label_style)]],
                    colWidths=[pw * 0.5, pw * 0.5]
                )
                card_hdr.setStyle(TableStyle([
                    ('BACKGROUND',    (0, 0), (-1, -1), pale_color),
                    ('TOPPADDING',    (0, 0), (-1, -1), 4),
                    ('BOTTOMPADDING', (0, 0), (-1, -1), 4),
                    ('LEFTPADDING',   (0, 0), (-1, -1), 6),
                    ('RIGHTPADDING',  (0, 0), (-1, -1), 6),
                    ('LINEBELOW',     (0, 0), (-1, -1), 0.8, blue_color),
                ]))
                elements.append(card_hdr)

                left_col  = pw * 0.22
                right_col = pw * 0.28

                detail_data = [
                    lv('Full Name (Block Letters):', row.get('fullname', '')) +
                    lv('College:', row.get('collegename', '')),
                    lv("Father's Name:", row.get('fname', '')) +
                    lv('Degree:', row.get('degreename', '')),
                    lv("Mother's Name:", row.get('mname', '')) +
                    lv('Specialization:', row.get('specialization', '')),
                    lv('Date of Birth:', dob_str) +
                    lv('Class (Semester):', row.get('semester_roman', '')),
                    lv('Date of Admission:', doa_str) +
                    lv('Session:', row.get('sessionname', '')),
                    lv('Gender:', row.get('gender', '')) +
                    lv('Seat Type:', row.get('seatype', '')),
                    lv('Qualifying Examination:', row.get('qual_exam', '')) +
                    lv('Category:', row.get('category', '')),
                    lv('Board / University:', row.get('board_university', '')) +
                    lv('Phone No:', row.get('phoneno', '')),
                    lv('Is Resident:', resident) +
                    lv('Postal Address:', row.get('address', '')),
                ]

                card_tbl = Table(detail_data, colWidths=[left_col, right_col, left_col, right_col])
                card_tbl.setStyle(TableStyle([
                    ('FONTNAME',       (0, 0), (-1, -1), 'Helvetica'),
                    ('FONTSIZE',       (0, 0), (-1, -1), 9),
                    ('VALIGN',         (0, 0), (-1, -1), 'TOP'),
                    ('TOPPADDING',     (0, 0), (-1, -1), 3),
                    ('BOTTOMPADDING',  (0, 0), (-1, -1), 3),
                    ('LEFTPADDING',    (0, 0), (-1, -1), 5),
                    ('RIGHTPADDING',   (0, 0), (-1, -1), 5),
                    ('ROWBACKGROUNDS', (0, 0), (-1, -1), [colors.white, alt_color]),
                    ('GRID',           (0, 0), (-1, -1), 0.4, colors.HexColor('#B8CCE4')),
                    ('LINEBELOW',      (0, -1), (-1, -1), 1.2, navy_color),
                ]))
                elements.append(card_tbl)
                elements.append(Spacer(1, 8))

                if (i + 1) % 3 == 0 and i + 1 < len(data):
                    elements.append(PageBreak())

            doc.build(elements, onFirstPage=page_footer, onLaterPages=page_footer)
            buffer.seek(0)
            response = make_response(buffer.getvalue())
            response.headers['Content-Type'] = 'application/pdf'
            response.headers['Content-Disposition'] = 'inline; filename=Student_Personal_Detail_Report.pdf'
            return response
        except Exception as e:
            import traceback; traceback.print_exc()
            flash(f'PDF error: {e}', 'danger')
            return render_template('academics/student_personal_detail_report.html', lookups=lookups)

    return render_template('academics/student_personal_detail_report.html', lookups=lookups)

@academics_bp.route('/moderation_marks', methods=['GET', 'POST'])
@permission_required('Moderation Marks Detail')
def moderation_marks():
    if request.method == 'POST':
        action = request.form.get('action')
        if action == 'DELETE':
            if AcademicsModel.delete_moderation_marks(request.form.get('id')):
                flash('Moderation marks deleted successfully!', 'success')
            else:
                flash('Error deleting record.', 'danger')
        else:
            if AcademicsModel.save_moderation_marks(request.form):
                flash('Moderation marks saved successfully!', 'success')
            else:
                flash('Error saving record. Make sure a Degree Cycle exists for the selected degree/semester.', 'danger')
        return redirect(url_for('academics.moderation_marks'))
    
    page = request.args.get('page', 1, type=int)
    per_page = 10
    items, total = AcademicsModel.get_moderation_marks(page=page, per_page=per_page)
    
    pagination = {
        'page': page,
        'per_page': per_page,
        'total': total,
        'total_pages': math.ceil(total / per_page) if total else 1,
        'has_prev': page > 1,
        'has_next': page < (math.ceil(total / per_page) if total else 1)
    }
    
    page_range = get_pagination_range(page, pagination['total_pages'])

    loc_id = session.get('selected_loc')
    colleges_coded = DB.fetch_all("""
        SELECT pk_collegeid AS id,
               LTRIM(RTRIM(collegename)) + CASE WHEN ISNULL(LTRIM(RTRIM(collegecode)), '') <> ''
                    THEN ' ( ' + LTRIM(RTRIM(collegecode)) + ' )' ELSE '' END AS name
        FROM SMS_College_Mst WHERE fk_locid = ? ORDER BY pk_collegeid ASC
    """, [loc_id]) if loc_id else []
    if not colleges_coded:
        colleges_coded = DB.fetch_all("""
            SELECT pk_collegeid AS id,
                   LTRIM(RTRIM(collegename)) + CASE WHEN ISNULL(LTRIM(RTRIM(collegecode)), '') <> ''
                        THEN ' ( ' + LTRIM(RTRIM(collegecode)) + ' )' ELSE '' END AS name
            FROM SMS_College_Mst ORDER BY pk_collegeid ASC
        """)
    lookups = {
        'colleges': colleges_coded,
        'sessions': InfrastructureModel.get_sessions(),
        'degrees': [],
        'years': AcademicsModel.get_degree_years(),
    }
    
    return render_template('academics/moderation_marks.html', items=clean_json_data(items), lookups=lookups, pagination=pagination, page_range=page_range)

@academics_bp.route('/limit_assignment', methods=['GET', 'POST'])
@permission_required('Limit Assignment')
def limit_assignment():
    if request.method == 'POST':
        action = request.form.get('action')
        if action == 'DELETE':
            DB.execute("DELETE FROM SMS_AdvisoryStudentLimit_mst WHERE pk_limitid = ?", [request.form.get('id')])
            flash('Limit assignment deleted successfully!', 'success')
        else:
            if AdvisoryModel.save_student_limit(request.form):
                flash('Limit assignment saved successfully!', 'success')
            else:
                flash('Error saving limit assignment.', 'danger')
        return redirect(url_for('academics.limit_assignment'))

    page = request.args.get('page', 1, type=int)
    per_page = 10
    loc_id = session.get('selected_loc')
    filters = {
        'college_id': request.args.get('college_id', ''),
        'session_id': request.args.get('session_id', ''),
        'degree_id': request.args.get('degree_id', ''),
        'branch_id': request.args.get('branch_id', ''),
        'student_limit': request.args.get('student_limit', '')
    }
    items, total = AdvisoryModel.get_student_limits(page=page, per_page=per_page, loc_id=loc_id, filters=filters)
    
    pagination = {
        'page': page, 'per_page': per_page, 'total': total,
        'total_pages': math.ceil(total / per_page) if total else 1,
        'has_prev': page > 1,
        'has_next': page < (math.ceil(total / per_page) if total else 1)
    }
    page_range = get_pagination_range(page, pagination['total_pages'])

    colleges = []
    if loc_id:
        colleges = DB.fetch_all("""
            SELECT pk_collegeid as id,
                   CASE WHEN ISNULL(collegecode, '') <> '' THEN LTRIM(RTRIM(collegename)) + ' ( ' + LTRIM(RTRIM(collegecode)) + ' )'
                        ELSE LTRIM(RTRIM(collegename)) END as name
            FROM SMS_College_Mst WHERE fk_locid = ? ORDER BY collegename
        """, [loc_id])
    if not colleges:
        colleges = AcademicsModel.get_colleges_simple()

    lookups = {
        'colleges': colleges,
        'sessions': InfrastructureModel.get_sessions(),
        'degrees': AcademicsModel.get_college_pg_degrees(colleges[0]['id']) if len(colleges) == 1 else AcademicsModel.get_all_degrees(),
        'branches': AcademicsModel.get_branches()
    }
    return render_template(
        'academics/limit_assignment.html',
        items=items,
        lookups=lookups,
        pagination=pagination,
        page_range=page_range,
        filters=filters
    )

@academics_bp.route('/major_advisor', methods=['GET', 'POST'])
@permission_required('Major Advisor')
def major_advisor():
    user_id = session.get('user_id')
    
    if request.method == 'POST':
        action = request.form.get('action')
        sid = request.form.get('sid')
        
        if action == 'delete' and sid:
            success, msg = AdvisoryModel.delete_major_advisor(sid)
            if success:
                flash(msg, 'success')
            else:
                flash(msg, 'danger')
            return redirect(url_for('academics.major_advisor', **request.args))
            
        advisor_id = request.form.get('advisor_id')
        if sid and advisor_id:
            if AdvisoryModel.save_major_advisor(sid, advisor_id, user_id):
                flash('Major Advisor assigned successfully.', 'success')
            else:
                flash('Error assigning Major Advisor.', 'danger')
        return redirect(url_for('academics.major_advisor', **request.args))

    # Filters for Student Selection
    college_id = request.args.get('college_id')
    loc_id = session.get('selected_loc')
    colleges = DB.fetch_all("SELECT pk_collegeid as id, collegename as name FROM SMS_College_Mst WHERE fk_locid = ? ORDER BY collegename", [loc_id]) if loc_id else AcademicsModel.get_colleges_simple()
    
    if not college_id and colleges:
        college_id = str(colleges[0]['id'])
        
    session_id = request.args.get('session_id')
    if not session_id:
        curr_session = InfrastructureModel.get_current_session_id()
        session_id = str(curr_session) if curr_session else None
        
    degree_id = request.args.get('degree_id')
    branch_id = request.args.get('branch_id')
    
    # Filters for Bottom Grid (scoped to HOD department for faculty logins, matching live)
    emp_id = (session.get('emp_id') or '').strip()
    from app.security import is_portal_admin
    hod_dept_ids = []
    hod_branch_ids = []
    if emp_id and not is_portal_admin(user_id):
        _dctx = AcademicsModel.get_hod_department_context(emp_id)
        hod_dept_ids = [d['id'] for d in _dctx.get('hr_departments', [])]
        hod_branch_ids = _dctx.get('branch_ids', [])

    page = request.args.get('page', 1, type=int)
    college_id_f = request.args.get('college_id_f', college_id)
    session_id_f = request.args.get('session_id_f')  # Auto-load all sessions in bottom grid (matching live 9 pages)
    degree_id_f = request.args.get('degree_id_f')
    branch_id_f = request.args.get('branch_id_f')
    admission_no_f = request.args.get('admission_no_f')
    status_f = request.args.get('status_f', '-1')

    students = []
    if college_id and session_id and degree_id:
        stu_sql = (
            "SELECT pk_sid, fullname, AdmissionNo, enrollmentno FROM SMS_Student_Mst "
            "WHERE fk_collegeid=? AND fk_adm_session=? AND fk_degreeid=? AND ISNULL(IsRegCancel, 0) = 0 "
        )
        stu_params = [college_id, session_id, degree_id]
        if branch_id and str(branch_id) != '0':
            stu_sql += " AND fk_branchid=?"
            stu_params.append(branch_id)
        elif hod_branch_ids:
            ph = ",".join(["?"] * len(hod_branch_ids))
            stu_sql += f" AND fk_branchid IN ({ph})"
            stu_params.extend(hod_branch_ids)
        stu_sql += " ORDER BY fullname"
        students = DB.fetch_all(stu_sql, stu_params)

    # Bottom Grid Students (only students with Advisory Committee records, scoped to HOD dept)
    filters_f = {
        'college_id': college_id_f,
        'session_id': session_id_f,
        'degree_id': degree_id_f,
        'branch_id': branch_id_f,
        'dept_ids': hod_dept_ids if hod_dept_ids else None,
        'admission_no': admission_no_f,
        'status': status_f,
        'only_with_advisory': True,
    }
    per_page = 10
    grid_students, total_f = AdvisoryModel.get_students_for_advisory(filters_f, page=page, per_page=per_page)
    
    import math
    total_pages_f = math.ceil(total_f / per_page) if total_f else 1
    pagination = {
        'page': page,
        'per_page': per_page,
        'total': total_f,
        'total_pages': total_pages_f,
        'has_prev': page > 1,
        'has_next': page < total_pages_f
    }
    page_range = get_pagination_range(page, total_pages_f)

    # For auto-filling the advisor dropdown if edited
    edit_sid = request.args.get('edit_sid')
    edit_advisor = None
    if edit_sid:
        conn = DB.get_connection()
        try:
            mst = conn.execute("SELECT pk_adcid FROM SMS_Advisory_Committee_Mst WHERE fk_stid=?", [edit_sid]).fetchone()
            if mst:
                dtl = conn.execute("SELECT D.fk_empid, E.empname, E.empcode FROM SMS_Advisory_Committee_Dtl D JOIN SAL_Employee_Mst E ON D.fk_empid = E.pk_empid WHERE D.fk_adcid=? AND D.fk_statusid=1", [mst[0]]).fetchone()
                if dtl:
                    edit_advisor = {'id': dtl[0], 'name': f"{dtl[1]} || {dtl[2]}"}
        finally:
            conn.close()

    employees = []
    if branch_id and branch_id != '0' and branch_id != 'None':
        employees = DB.fetch_all("""
            SELECT E.pk_empid as id, E.empname + ' || ' + ISNULL(E.empcode, '') + ' (' + ISNULL(D.description, 'No Dept') + ')' as name 
            FROM SAL_Employee_Mst E 
            LEFT JOIN Department_Mst D ON E.fk_deptid = D.pk_deptid 
            JOIN SMS_BranchMst B ON E.fk_deptid = B.fk_deptidDdo 
            WHERE E.employeeleftstatus = 'N' AND B.Pk_BranchId = ? 
            ORDER BY E.empname
        """, [branch_id])
    else:
        employees = DB.fetch_all("""
            SELECT E.pk_empid as id, E.empname + ' || ' + ISNULL(E.empcode, '') + ' (' + ISNULL(D.description, 'No Dept') + ')' as name 
            FROM SAL_Employee_Mst E 
            LEFT JOIN Department_Mst D ON E.fk_deptid = D.pk_deptid 
            WHERE E.employeeleftstatus = 'N' 
            ORDER BY E.empname
        """)

    _raw_br = AcademicsModel.get_college_degree_specializations(college_id, degree_id) if (college_id and degree_id) else []
    _raw_br_f = AcademicsModel.get_college_degree_specializations(college_id_f, degree_id_f) if (college_id_f and degree_id_f) else []
    if hod_branch_ids and AcademicsModel.get_user_specialization_scope() is not None:
        _hb_set = set(hod_branch_ids)
        _raw_br = [b for b in _raw_br if b.get('id') in _hb_set]
        _raw_br_f = [b for b in _raw_br_f if b.get('id') in _hb_set]

    lookups = {
        'colleges': colleges,
        'sessions': InfrastructureModel.get_sessions(),
        'degrees': AcademicsModel.get_college_pg_degrees(college_id) if college_id else [],
        'branches': _raw_br,
        'degrees_f': AcademicsModel.get_college_pg_degrees(college_id_f) if college_id_f else [],
        'branches_f': _raw_br_f,
        'employees': employees
    }
    
    active_filters = {
        'college_id': college_id,
        'session_id': session_id,
        'degree_id': degree_id,
        'branch_id': branch_id,
        'college_id_f': college_id_f,
        'session_id_f': session_id_f,
        'degree_id_f': degree_id_f,
        'branch_id_f': branch_id_f,
        'admission_no_f': admission_no_f,
        'status_f': status_f
    }
    
    return render_template('academics/major_advisor.html', 
                           lookups=lookups,
                           students=clean_json_data(students),
                           grid_students=clean_json_data(grid_students),
                           pagination=pagination,
                           page_range=page_range,
                           edit_advisor=edit_advisor,
                           edit_sid=edit_sid,
                           filters=active_filters)

@academics_bp.route('/dean_pgs_approval', methods=['GET', 'POST'])
@permission_required('Dean PGS approval (advisory committee)')
def dean_pgs_approval():
    if request.method == 'POST':
        action = request.form.get('action')
        user_id = session['user_id']

        if action == 'ADD_NOMINEE':
            adcid = request.form.get('adcid')
            advisor_id = request.form.get('advisor_id')
            if adcid and advisor_id:
                AdvisoryModel.save_nominee(adcid, advisor_id)
                flash('Nominee added successfully.', 'success')
            return redirect(url_for('academics.dean_pgs_approval', **request.args))

        elif action in ['APPROVE', 'REJECT']:
            adcid = request.form.get('adcid')
            status = 'A' if action == 'APPROVE' else 'R'
            remarks = request.form.get('remarks')
            _ok, _cat, _msg = AdvisoryModel.approve_advisory(adcid, status, user_id, level='PGS', remarks=remarks)
            flash(_msg, _cat)
            return redirect(url_for('academics.dean_pgs_approval', **request.args))

    college_id = request.args.get('college_id')
    loc_id = session.get('selected_loc')
    colleges = DB.fetch_all("""
        SELECT pk_collegeid as id,
               CASE WHEN ISNULL(collegecode, '') <> '' THEN LTRIM(RTRIM(collegename)) + ' ( ' + LTRIM(RTRIM(collegecode)) + ' )'
                    ELSE LTRIM(RTRIM(collegename)) END as name
        FROM SMS_College_Mst WHERE fk_locid = ? ORDER BY collegename
    """, [loc_id]) if loc_id else AcademicsModel.get_colleges_simple()

    if not college_id and colleges:
        college_id = str(colleges[0]['id'])

    session_id = request.args.get('session_id')
    if not session_id:
        curr_session = InfrastructureModel.get_current_session_id()
        session_id = str(curr_session) if curr_session else None

    degree_id = request.args.get('degree_id')
    branch_id = request.args.get('branch_id')
    page = request.args.get('page', 1, type=int)
    per_page = 10

    students = []
    total_students = 0
    session_id_f = request.args.get('session_id_f')
    if college_id:
        filters = {
            'college_id': college_id,
            'session_id': session_id_f,
            'degree_id': degree_id,
            'branch_id': branch_id,
            'only_with_advisory': True,
        }
        students, total_students = AdvisoryModel.get_students_for_advisory(filters, page=page, per_page=per_page)

    pagination = {
        'page': page,
        'per_page': per_page,
        'total': total_students,
        'total_pages': math.ceil(total_students / per_page) if total_students else 1,
        'has_prev': page > 1,
        'has_next': page < (math.ceil(total_students / per_page) if total_students else 1)
    }
    page_range = get_pagination_range(page, pagination['total_pages'])

    sid = request.args.get('sid')
    advisory_details = []
    current_adcid = None

    if sid:
        advisory_info = AdvisoryModel.get_student_advisory_committee(sid)
        if advisory_info:
            advisory_details = advisory_info.get('details', [])
            current_adcid = advisory_info.get('adcid')

    lookups = {
        'colleges': colleges,
        'sessions': InfrastructureModel.get_sessions(),
        'degrees': AcademicsModel.get_college_pg_degrees(college_id) if college_id else [],
        'branches': AcademicsModel.get_college_degree_specializations(college_id, degree_id) if (college_id and degree_id and str(degree_id) != '0') else [],
        'employees': DB.fetch_all("SELECT E.pk_empid as id, E.empname + ' || ' + ISNULL(E.empcode, '') + ' (' + ISNULL(D.description, 'No Dept') + ')' as name FROM SAL_Employee_Mst E LEFT JOIN Department_Mst D ON E.fk_deptid = D.pk_deptid WHERE E.employeeleftstatus = 'N' ORDER BY E.empname"),
        'advisory_types': [{'id': 5, 'name': 'Dean PGS Nominee'}]
    }

    active_filters = {
        'college_id': college_id,
        'session_id': session_id,
        'degree_id': degree_id,
        'branch_id': branch_id
    }

    return render_template('academics/dean_pgs_approval.html', 
                           lookups=lookups, 
                           filters=active_filters, 
                           students=clean_json_data(students), 
                           pagination=pagination,
                           page_range=page_range,
                           advisory_details=advisory_details,
                           current_adcid=current_adcid,
                           sid=sid)
@academics_bp.route('/hod_approval', methods=['GET', 'POST'])
@permission_required('HOD Approval')
def hod_approval():
    if request.method == 'POST':
        action = request.form.get('action')
        user_id = session['user_id']
        adcid = request.form.get('adcid')
        
        if action in ['APPROVE', 'REJECT']:
            status = 'A' if action == 'APPROVE' else 'R'
            remarks = request.form.get('remarks')
            _ok, _cat, _msg = AdvisoryModel.approve_advisory(adcid, status, user_id, level='HOD', remarks=remarks)
            flash(_msg, _cat)
            return redirect(url_for('academics.hod_approval', **request.args))

    filters = {
        'college_id': request.args.get('college_id'),
        'session_id': request.args.get('session_id'),
        'degree_id': request.args.get('degree_id'),
        'branch_id': request.args.get('branch_id')
    }
    
    sid = request.args.get('sid')
    students = []
    advisory_details = []
    current_adcid = None
    
    if all([filters['college_id'], filters['session_id'], filters['degree_id']]):
        students = AdvisoryModel.get_students_for_advisory(filters)
        
    if sid:
        advisory_info = AdvisoryModel.get_student_advisory_committee(sid)
        if advisory_info:
            advisory_details = advisory_info.get('details', [])
            current_adcid = advisory_info.get('adcid')

    lookups = AdvisoryModel.get_advisory_lookups(filters['college_id'], filters['degree_id'])
    
    return render_template('academics/hod_approval.html', 
                           lookups=lookups, 
                           filters=filters, 
                           students=students, 
                           advisory_details=advisory_details,
                           current_adcid=current_adcid,
                           sid=sid)

@academics_bp.route('/college_dean_approval', methods=['GET', 'POST'])
@permission_required('College Dean Approval')
def college_dean_approval():
    if request.method == 'POST':
        action = request.form.get('action')
        user_id = session['user_id']
        adcid = request.form.get('adcid')
        
        if action in ['APPROVE', 'REJECT']:
            status = 'A' if action == 'APPROVE' else 'R'
            remarks = request.form.get('remarks')
            _ok, _cat, _msg = AdvisoryModel.approve_advisory(adcid, status, user_id, level='DEAN', remarks=remarks)
            flash(_msg, _cat)
            return redirect(url_for('academics.college_dean_approval', **request.args))

    loc_id = session.get('selected_loc')
    colleges = DB.fetch_all("""
        SELECT pk_collegeid as id,
               CASE WHEN ISNULL(collegecode, '') <> '' THEN LTRIM(RTRIM(collegename)) + ' ( ' + LTRIM(RTRIM(collegecode)) + ' )'
                    ELSE LTRIM(RTRIM(collegename)) END as name
        FROM SMS_College_Mst WHERE fk_locid = ? ORDER BY collegename
    """, [loc_id]) if loc_id else AcademicsModel.get_colleges_simple()

    college_id = request.args.get('college_id')
    if not college_id and colleges:
        college_id = str(colleges[0]['id'])
    session_id = request.args.get('session_id')
    if not session_id:
        curr_session = InfrastructureModel.get_current_session_id()
        session_id = str(curr_session) if curr_session else None

    filters = {
        'college_id': college_id,
        'session_id': session_id,
        'degree_id': request.args.get('degree_id'),
        'branch_id': request.args.get('branch_id')
    }

    page = request.args.get('page', 1, type=int)
    per_page = 10
    sid = request.args.get('sid')
    students = []
    total_students = 0
    advisory_details = []
    current_adcid = None

    if college_id:
        students, total_students = AdvisoryModel.get_students_for_advisory(filters, page=page, per_page=per_page)

    pagination = {
        'page': page, 'per_page': per_page, 'total': total_students,
        'total_pages': math.ceil(total_students / per_page) if total_students else 1,
        'has_prev': page > 1,
        'has_next': page < (math.ceil(total_students / per_page) if total_students else 1)
    }
    page_range = get_pagination_range(page, pagination['total_pages'])

    if sid:
        advisory_info = AdvisoryModel.get_student_advisory_committee(sid)
        if advisory_info:
            advisory_details = advisory_info.get('details', [])
            current_adcid = advisory_info.get('adcid')

    lookups = AdvisoryModel.get_advisory_lookups(filters['college_id'], filters['degree_id'])
    lookups['colleges'] = colleges

    return render_template('academics/college_dean_approval.html', 
                           lookups=lookups, 
                           filters=filters, 
                           students=clean_json_data(students),
                           pagination=pagination,
                           page_range=page_range,
                           advisory_details=advisory_details,
                           current_adcid=current_adcid,
                           sid=sid)

@academics_bp.app_context_processor
def inject_academic_menu():
    if 'user_id' not in session:
        return dict(ACADEMIC_MENU_CONFIG=ACADEMIC_MENU_CONFIG, academic_tabs=[], academics_breadcrumb=[])

    curr_path = request.path.rstrip('/').lower()

    # Get user permissions for tab filtering
    from app.models import NavModel as _NavModel
    _user_id = session.get('user_id')
    _is_super = _NavModel._is_super_admin(_user_id)
    _all_rights = session.get('current_user_rights')
    if not _all_rights:
        _all_rights = _NavModel.get_user_page_rights(_user_id, session.get('selected_loc') or '')
    _allowed_norm = {' '.join(str(r.get('PageName') or '').strip().lower().split())
                     for r in _all_rights if r.get('AllowView') and str(r.get('fk_moduleId')) == '55'}

    def _n(s):
        return ' '.join(str(s or '').strip().lower().split())

    academic_tabs = []
    academic_breadcrumb = []

    for main_cat, subs in ACADEMIC_MENU_CONFIG.items():
        for sub_cat, sub_subs in subs.items():
            for folder_name, pages in sub_subs.items():
                if not pages:
                    continue

                is_active_group = False
                tab_list = []
                for p_name in pages:
                    p_url = get_page_url(p_name).rstrip('/')
                    is_current = (curr_path == p_url.lower())

                    if _is_super or _n(p_name) in _allowed_norm:
                        tab_list.append({'name': p_name, 'url': p_url, 'active': is_current})

                    if is_current:
                        is_active_group = True
                        academic_breadcrumb = [main_cat, sub_cat, folder_name, p_name]

                if is_active_group and tab_list:
                    academic_tabs = tab_list
                    break
            if academic_tabs:
                break
        if academic_tabs:
            break

    return dict(
        ACADEMIC_MENU_CONFIG=ACADEMIC_MENU_CONFIG,
        academic_tabs=academic_tabs,
        academic_breadcrumb=academic_breadcrumb,
        academics_breadcrumb=academic_breadcrumb,
    )

@academics_bp.route('/api/courses')
def get_all_courses_api():
    courses = CourseModel.get_all_courses()
    return jsonify(clean_json_data(courses))

@academics_bp.route('/api/student/<int:sid>/course_plan_data')
def get_student_course_plan_data_api(sid):
    current_plan = AdvisoryModel.get_student_course_plan(sid)
    available_courses = AdvisoryModel.get_available_courses(sid)
    credit_load = AdvisoryModel.get_credit_load(sid)
    required_load = AdvisoryModel.get_required_credit_load(sid)
    
    return jsonify(clean_json_data({
        'current_plan': current_plan,
        'available_courses': available_courses,
        'credit_load': credit_load,
        'required_load': required_load
    }))

@academics_bp.route('/course_plan', methods=['GET', 'POST'])
@permission_required('Prepare Course Plan')
def course_plan():
    if request.method == 'POST':
        sid = request.form.get('sid')
        # Expecting JSON-like structure or multiple arrays from form
        course_ids = request.form.getlist('course_id[]')
        types = request.form.getlist('type[]')
        
        courses = []
        for i in range(len(course_ids)):
            if course_ids[i] and str(course_ids[i]) != '0':
                courses.append({
                    'course_id': course_ids[i],
                    'type': types[i]
                })
        
        if sid and AdvisoryModel.save_course_plan(sid, courses, session['user_id']):
            flash('Course plan saved successfully.', 'success')
        else:
            flash('Error saving course plan.', 'danger')
        return redirect(url_for('academics.course_plan', **request.args))

    filters = {
        'college_id': request.args.get('college_id'),
        'session_id': request.args.get('session_id'),
        'degree_id': request.args.get('degree_id'),
        'branch_id': request.args.get('branch_id')
    }
    
    students = []
    if all([filters['college_id'], filters['session_id'], filters['degree_id']]):
        students = AdvisoryModel.get_students_for_advisory(filters)

    lookups = AdvisoryModel.get_advisory_lookups(filters['college_id'], filters['degree_id'])
    
    return render_template('academics/course_plan.html', 
                           lookups=lookups, 
                           filters=filters, 
                           students=students)

@academics_bp.route('/dean_pgs_course_plan_approval', methods=['GET', 'POST'])
@permission_required('Dean PGS approval (Course plan)')
def dean_pgs_course_plan_approval():
    if request.method == 'POST':
        action = request.form.get('action')
        sid = request.form.get('sid')
        user_id = session['user_id']
        
        if action in ['APPROVE', 'REJECT']:
            status = 'A' if action == 'APPROVE' else 'R'
            _ok, _cat, _msg = AdvisoryModel.approve_course_plan(sid, status, user_id, level='PGS')
            flash(_msg, _cat)
            return redirect(url_for('academics.dean_pgs_course_plan_approval', **request.args))

    loc_id = session.get('selected_loc')
    colleges = DB.fetch_all("""
        SELECT pk_collegeid as id,
               CASE WHEN ISNULL(collegecode, '') <> '' THEN LTRIM(RTRIM(collegename)) + ' ( ' + LTRIM(RTRIM(collegecode)) + ' )'
                    ELSE LTRIM(RTRIM(collegename)) END as name
        FROM SMS_College_Mst WHERE fk_locid = ? ORDER BY collegename
    """, [loc_id]) if loc_id else AcademicsModel.get_colleges_simple()

    college_id = request.args.get('college_id') or (str(colleges[0]['id']) if colleges else '')
    session_id = request.args.get('session_id')
    if not session_id:
        curr_session = InfrastructureModel.get_current_session_id()
        session_id = str(curr_session) if curr_session else ''

    filters = {
        'college_id': college_id,
        'session_id': session_id,
        'degree_id': request.args.get('degree_id', ''),
        'branch_id': request.args.get('branch_id', '')
    }
    
    students = []
    if all([filters['college_id'], filters['session_id'], filters['degree_id']]):
        students = AdvisoryModel.get_pending_course_plan_approvals(filters, level='PGS')

    page = request.args.get('page', 1, type=int)
    per_page = 10
    grid_students, total_grid = AdvisoryModel.get_students_for_advisory(filters, page=page, per_page=per_page) if college_id else ([], 0)
    pagination = {
        'page': page, 'per_page': per_page, 'total': total_grid,
        'total_pages': math.ceil(total_grid / per_page) if total_grid else 1,
        'has_prev': page > 1,
        'has_next': page < (math.ceil(total_grid / per_page) if total_grid else 1)
    }
    page_range = get_pagination_range(page, pagination['total_pages'])
    
    sid = request.args.get('sid')
    course_plan = []
    student_dtl = None
    if sid:
        course_plan = AdvisoryModel.get_student_course_plan(sid)
        student_dtl = AdvisoryModel.get_student_advisory_committee(sid)

    lookups = AdvisoryModel.get_advisory_lookups(filters['college_id'], filters['degree_id'])
    lookups['colleges'] = colleges
    return render_template('academics/dean_pgs_course_plan_approval.html', 
                           lookups=lookups, filters=filters, students=students,
                           grid_students=clean_json_data(grid_students),
                           pagination=pagination, page_range=page_range,
                           course_plan=course_plan, sid=sid, student=student_dtl)

@academics_bp.route('/pg_mandates_submission', methods=['GET', 'POST'])
@permission_required('PG Mandates Submission by HOD')
def pg_mandates_submission():
    user_id = session.get('user_id')
    emp_id = (session.get('emp_id') or '').strip()
    from app.security import is_portal_admin
    hod_branch_ids = []
    if emp_id and not is_portal_admin(user_id):
        _dctx = AcademicsModel.get_hod_department_context(emp_id)
        hod_branch_ids = _dctx.get('branch_ids', [])

    filters = {
        'college_id': request.args.get('college_id'),
        'session_id': request.args.get('session_id'),
        'degree_id': request.args.get('degree_id'),
        'semester_id': request.args.get('semester_id'),
        'branch_id': request.args.get('branch_id'),
        'hod_branch_ids': hod_branch_ids if hod_branch_ids else None,
    }

    if request.method == 'POST':
        action = request.form.get('action')
        user_id = session['user_id']
        
        if action == 'UPDATE_SINGLE':
            sid = request.form.get('sid')
            mandate_id = request.form.get('mandate_id')
            remarks = request.form.get('remarks')
            sub_date = request.form.get('sub_date')
            is_submitted = request.form.get('is_submitted') == '1'
            if sid and mandate_id:
                ResearchModel.update_mandate(sid, mandate_id, remarks, sub_date, is_submitted, user_id, filters)
                flash('Mandate updated successfully.', 'success')
            return redirect(url_for('academics.pg_mandates_submission', **request.args))

    students = []
    if all([filters['college_id'], filters['session_id'], filters['degree_id']]):
        students = ResearchModel.get_students_for_mandates(filters)

    # Use centralized AdvisoryModel lookups for correct discipline mapping (Int IDs)
    lookups = AdvisoryModel.get_advisory_lookups(filters['college_id'], filters['degree_id'])
    if hod_branch_ids and lookups.get('branches') and AcademicsModel.get_user_specialization_scope() is not None:
        _hb_set = set(hod_branch_ids)
        lookups['branches'] = [b for b in lookups['branches'] if b.get('id') in _hb_set]
    
    # Override colleges based on location (campus) from session
    loc_id = session.get('selected_loc')
    if loc_id:
        lookups['colleges'] = DB.fetch_all("""
            SELECT pk_collegeid as id,
                   CASE WHEN ISNULL(collegecode, '') <> '' THEN LTRIM(RTRIM(collegename)) + ' ( ' + LTRIM(RTRIM(collegecode)) + ' )'
                        ELSE LTRIM(RTRIM(collegename)) END as name
            FROM SMS_College_Mst WHERE fk_locid = ? ORDER BY collegename
        """, [loc_id])

    # Ensure degrees are filtered for PG/PhD specifically
    if filters['college_id'] and str(filters['college_id']) != '0':
        lookups['degrees'] = AcademicsModel.get_college_pg_degrees(filters['college_id'])

    # Standard class list (I to VIII)
    all_semesters = InfrastructureModel.get_all_semesters()
    lookups['semesters'] = [s for s in all_semesters if s.get('semesterorder', 0) <= 8]
    
    return render_template('academics/pg_mandates_submission.html', 
                           lookups=lookups, filters=filters, students=students)

@academics_bp.route('/pg_mandate_report')
@permission_required('PG Mandates Submission by HOD')
def pg_mandate_report():
    filters = {
        'college_id': request.args.get('college_id'),
        'session_id': request.args.get('session_id'),
        'degree_id': request.args.get('degree_id'),
        'branch_id': request.args.get('branch_id'),
        'format': request.args.get('format', 'pdf')
    }
    
    if not all([filters['college_id'], filters['session_id'], filters['degree_id']]):
        flash('Please apply filters first.', 'warning')
        return redirect(url_for('academics.pg_mandates_submission'))

    students = ResearchModel.get_students_for_mandates(filters)
    
    # Simple HTML-based report structure that mimics the .rpt layout
    html = render_template('reports/pg_mandates_report.html', students=students, filters=filters, 
                           now=datetime.now())

    if filters['format'] == 'excel':
        response = make_response(html)
        response.headers["Content-Disposition"] = "attachment; filename=PG_Mandates_Report.xls"
        response.headers["Content-Type"] = "application/vnd.ms-excel"
        return response
    elif filters['format'] == 'word':
        response = make_response(html)
        response.headers["Content-Disposition"] = "attachment; filename=PG_Mandates_Report.doc"
        response.headers["Content-Type"] = "application/msword"
        return response
    else:
        # Default PDF (browser print-friendly HTML)
        return html

@academics_bp.route('/add_with_approval_major_advisor', methods=['GET', 'POST'])
@permission_required('Addition/withdrawal Approval by Major Advisor')
def add_with_approval_major_advisor():
    from app.models.academics import AddWithModel
    user_id = session['user_id']
    
    if request.method == 'POST':
        action = request.form.get('action')
        pk_id = request.form.get('pk_id')
        remarks = request.form.get('remarks')
        
        if action in ['APPROVE', 'REJECT']:
            status = 'A' if action == 'APPROVE' else 'R'
            _ok, _cat, _msg = AddWithModel.approve_by_major_advisor(pk_id, status, remarks, user_id)
            flash(_msg, _cat)
        else:
            flash('No valid action submitted.', 'warning')
        
        redir_args = dict(request.args)
        if request.form.get('session_id'):
            redir_args['session_id'] = request.form.get('session_id')
        return redirect(url_for('academics.add_with_approval_major_advisor', **redir_args))

    filters = {
        'session_id': request.args.get('session_id', InfrastructureModel.get_current_session_id())
    }
    
    pending_requests = []
    processed_requests = []
    
    if filters['session_id']:
        pending_requests = AddWithModel.get_major_advisor_requests(filters, user_id, processed=False)
        processed_requests = AddWithModel.get_major_advisor_requests(filters, user_id, processed=True)

    lookups = {
        'sessions': InfrastructureModel.get_sessions()
    }
    
    return render_template('academics/add_with_approval_major_advisor.html', 
                           pending=pending_requests, 
                           processed=processed_requests,
                           lookups=lookups, filters=filters)

@academics_bp.route('/add_with_approval_teacher', methods=['GET', 'POST'])
@permission_required('Addition/withdrawal Approval by Teacher')
def add_with_approval_teacher():
    from app.models.academics import AddWithModel
    user_id = session['user_id']
    
    if request.method == 'POST':
        action = request.form.get('action')
        pk_id = request.form.get('pk_id')
        remarks = request.form.get('remarks')
        
        if action in ['APPROVE', 'REJECT']:
            status = 'A' if action == 'APPROVE' else 'R'
            _ok, _cat, _msg = AddWithModel.approve_by_teacher(pk_id, status, remarks, user_id)
            flash(_msg, _cat)
        else:
            flash('No valid action submitted.', 'warning')
        
        redir_args = dict(request.args)
        if request.form.get('session_id'):
            redir_args['session_id'] = request.form.get('session_id')
        return redirect(url_for('academics.add_with_approval_teacher', **redir_args))

    filters = {
        'session_id': request.args.get('session_id', InfrastructureModel.get_current_session_id())
    }
    
    pending_requests = []
    processed_requests = []
    
    if filters['session_id']:
        pending_requests = AddWithModel.get_teacher_requests(filters, user_id, processed=False)
        processed_requests = AddWithModel.get_teacher_requests(filters, user_id, processed=True)

    lookups = {
        'sessions': InfrastructureModel.get_sessions()
    }
    
    return render_template('academics/add_with_approval_teacher.html', 
                           pending=pending_requests, 
                           processed=processed_requests,
                           lookups=lookups, filters=filters)

@academics_bp.route('/student_thesis_detail', methods=['GET', 'POST'])
@permission_required('Student Thesis Detail')
def student_thesis_detail():
    filters = {
        'college_id': request.args.get('college_id'),
        'session_id': request.args.get('session_id'),
        'degree_id': request.args.get('degree_id'),
        'semester_id': request.args.get('semester_id'),
        'branch_id': request.args.get('branch_id')
    }

    if request.method == 'POST':
        action = request.form.get('action')
        user_id = session['user_id']
        
        if action == 'UPDATE_SINGLE':
            sid = request.form.get('sid')
            if sid:
                # Collect all fields for this sid
                data = {
                    'is_fee_remitted': request.form.get('is_fee_remitted') == '1',
                    'total_sem': request.form.get('total_sem'),
                    'thesis_sub_date': request.form.get('thesis_sub_date'),
                    'mc_date': request.form.get('mc_date'),
                    'viva_date': request.form.get('viva_date'),
                    'result_date': request.form.get('result_date'),
                    'thesis_not_no': request.form.get('thesis_not_no'),
                    'viva_not_no': request.form.get('viva_not_no'),
                    'result_not_no': request.form.get('result_not_no'),
                    'thesis_title': request.form.get('thesis_title'),
                    'adjudicator_remarks': request.form.get('adjudicator_remarks'),
                    'resubmission': request.form.get('resubmission'),
                    'remarks': request.form.get('remarks')
                }
                if ThesisModel.update_thesis_detail(sid, data, user_id):
                    flash('Thesis details updated successfully.', 'success')
                else:
                    flash('Error updating thesis details.', 'danger')
            return redirect(url_for('academics.student_thesis_detail', **request.args))

    students = []
    if all([filters['college_id'], filters['session_id'], filters['degree_id']]):
        students = ThesisModel.get_students_for_thesis(filters)

    lookups = AdvisoryModel.get_advisory_lookups(filters['college_id'], filters['degree_id'])
    
    # Campus-based college filter
    loc_id = session.get('selected_loc')
    if loc_id:
        lookups['colleges'] = DB.fetch_all("""
            SELECT pk_collegeid as id,
                   CASE WHEN ISNULL(collegecode, '') <> '' THEN LTRIM(RTRIM(collegename)) + ' ( ' + LTRIM(RTRIM(collegecode)) + ' )'
                        ELSE LTRIM(RTRIM(collegename)) END as name
            FROM SMS_College_Mst WHERE fk_locid = ? ORDER BY collegename
        """, [loc_id])

    # Filter for PG/PhD degrees
    if filters['college_id'] and str(filters['college_id']) != '0':
        lookups['degrees'] = AcademicsModel.get_college_pg_degrees(filters['college_id'])

    lookups['semesters'] = InfrastructureModel.get_all_semesters()
    
    return render_template('academics/student_thesis_detail.html', 
                           lookups=lookups, filters=filters, students=students)

@academics_bp.route('/student_thesis_report')
@permission_required('Student Thesis Detail')
def student_thesis_report():
    filters = {
        'college_id': request.args.get('college_id'),
        'session_id': request.args.get('session_id'),
        'degree_id': request.args.get('degree_id'),
        'branch_id': request.args.get('branch_id'),
        'format': request.args.get('format', 'pdf')
    }
    
    if not all([filters['college_id'], filters['session_id'], filters['degree_id']]):
        flash('Please apply filters first.', 'warning')
        return redirect(url_for('academics.student_thesis_detail'))

    students = ThesisModel.get_students_for_thesis(filters)
    
    # Get human-readable filter info for report header
    filters_info = {
        'college': DB.fetch_scalar("SELECT collegename FROM SMS_College_Mst WHERE pk_collegeid = ?", [filters['college_id']]),
        'session': DB.fetch_scalar("SELECT sessionname FROM SMS_AcademicSession_Mst WHERE pk_sessionid = ?", [filters['session_id']]),
        'degree': DB.fetch_scalar("SELECT degreename FROM SMS_Degree_Mst WHERE pk_degreeid = ?", [filters['degree_id']])
    }
    
    if filters['format'] == 'excel':
        html = render_template('reports/thesis_detail_report.html', students=students, filters=filters, now=datetime.now(), filters_info=filters_info)
        response = make_response(html)
        response.headers["Content-Disposition"] = "attachment; filename=Thesis_Detail_Report.xls"
        response.headers["Content-Type"] = "application/vnd.ms-excel"
        return response
    elif filters['format'] == 'word':
        html = render_template('reports/thesis_detail_report.html', students=students, filters=filters, now=datetime.now(), filters_info=filters_info)
        response = make_response(html)
        response.headers["Content-Disposition"] = "attachment; filename=Thesis_Detail_Report.doc"
        response.headers["Content-Type"] = "application/msword"
        return response
    else:
        from app.utils import generate_thesis_detail_pdf
        pdf_content = generate_thesis_detail_pdf(students, filters_info)
        return send_file(pdf_content, download_name="Thesis_Detail_Report.pdf", as_attachment=True, mimetype='application/pdf')

@academics_bp.route('/addition_withdrawal_approval_status', methods=['GET', 'POST'])
@permission_required('Addition/Withdrawal Approval Status')
def addition_withdrawal_approval_status():
    from app.models.academics import AddWithModel
    filters = {
        'college_id': request.args.get('college_id'),
        'session_id': request.args.get('session_id'),
        'degree_id': request.args.get('degree_id'),
        'semester_id': request.args.get('semester_id'),
        'branch_id': request.args.get('branch_id')
    }

    status_list = []
    if all([filters['session_id'], filters['degree_id']]):
        status_list = AddWithModel.get_add_with_status(filters)

    lookups = AdvisoryModel.get_advisory_lookups(filters['college_id'], filters['degree_id'])
    
    # Load colleges based on location (campus) from session if available
    loc_id = session.get('selected_loc')
    if loc_id:
        lookups['colleges'] = DB.fetch_all("SELECT pk_collegeid as id, collegename as name FROM SMS_College_Mst WHERE fk_locid = ? ORDER BY collegename", [loc_id])

    # Ensure degrees are filtered for PG/PhD specifically
    if filters['college_id'] and str(filters['college_id']) != '0':
        lookups['degrees'] = AcademicsModel.get_college_pg_degrees(filters['college_id'])

    lookups['semesters'] = InfrastructureModel.get_all_semesters()
    
    return render_template('academics/addition_withdrawal_approval_status.html', 
                           lookups=lookups, filters=filters, status_list=status_list)

@academics_bp.route('/add_with_status_report')
@permission_required('Addition/Withdrawal Approval Status')
def add_with_status_report():
    from app.models.academics import AddWithModel
    filters = {
        'session_id': request.args.get('session_id'),
        'degree_id': request.args.get('degree_id'),
        'semester_id': request.args.get('semester_id'),
        'branch_id': request.args.get('branch_id'),
        'format': request.args.get('format', 'pdf')
    }
    
    if not all([filters['session_id'], filters['degree_id']]):
        flash('Please apply filters first.', 'warning')
        return redirect(url_for('academics.addition_withdrawal_approval_status'))

    status_list = AddWithModel.get_add_with_status(filters)
    
    # Get human-readable filter info for report header
    filters_info = {
        'session': DB.fetch_scalar("SELECT sessionname FROM SMS_AcademicSession_Mst WHERE pk_sessionid = ?", [filters['session_id']]),
        'degree': DB.fetch_scalar("SELECT degreename FROM SMS_Degree_Mst WHERE pk_degreeid = ?", [filters['degree_id']])
    }
    
    if filters['format'] == 'excel':
        html = render_template('reports/add_with_status_report.html', status_list=status_list, filters=filters, now=datetime.now(), filters_info=filters_info)
        response = make_response(html)
        response.headers["Content-Disposition"] = "attachment; filename=Add_With_Status_Report.xls"
        response.headers["Content-Type"] = "application/vnd.ms-excel"
        return response
    elif filters['format'] == 'word':
        html = render_template('reports/add_with_status_report.html', status_list=status_list, filters=filters, now=datetime.now(), filters_info=filters_info)
        response = make_response(html)
        response.headers["Content-Disposition"] = "attachment; filename=Add_With_Status_Report.doc"
        response.headers["Content-Type"] = "application/msword"
        return response
    else:
        from app.utils import generate_add_with_status_pdf
        pdf_content = generate_add_with_status_pdf(status_list, filters_info)
        return send_file(pdf_content, download_name="Add_With_Status_Report.pdf", as_attachment=True, mimetype='application/pdf')

@academics_bp.route('/advisory_creation_approval_status', methods=['GET', 'POST'])
@permission_required('Advisory Creation And Approval Status')
def advisory_creation_approval_status():
    filters = {
        'college_id': request.args.get('college_id'),
        'session_id': request.args.get('session_id'),
        'degree_id': request.args.get('degree_id'),
        'semester_id': request.args.get('semester_id'),
        'branch_id': request.args.get('branch_id')
    }

    status_list = []
    if all([filters['college_id'], filters['session_id'], filters['degree_id']]):
        status_list = AdvisoryStatusModel.get_advisory_approval_status(filters)

    lookups = AdvisoryModel.get_advisory_lookups(filters['college_id'], filters['degree_id'])
    loc_id = session.get('selected_loc')
    if loc_id:
        lookups['colleges'] = DB.fetch_all("SELECT pk_collegeid as id, collegename as name FROM SMS_College_Mst WHERE fk_locid = ? ORDER BY collegename", [loc_id])
    if filters['college_id'] and str(filters['college_id']) != '0':
        lookups['degrees'] = AcademicsModel.get_college_pg_degrees(filters['college_id'])
    lookups['semesters'] = InfrastructureModel.get_all_semesters()
    
    return render_template('academics/advisory_creation_approval_status.html', 
                           lookups=lookups, filters=filters, status_list=status_list)


@academics_bp.route('/dean_pgs_approval_advisory', methods=['GET', 'POST'])
@permission_required('Dean PGS approval (advisory committee)')
def dean_pgs_approval_advisory():
    user_id = session.get('user_id')
    loc_id = session.get('selected_loc')
    
    # Force default session to '0' on page load if not specified
    lookups = AdvisoryModel.get_academic_context_lookups(user_id, loc_id, 'DEAN_PGS', request.args)
    if not request.args.get('session_id'):
        lookups['session_id'] = '0'

    filters = {
        'college_id': lookups.get('college_id', '0'),
        'session_id': lookups.get('session_id', '0'),
        'degree_id': lookups.get('degree_id', '0'),
        'branch_id': lookups.get('branch_id', '0'),
        'user_dept': lookups.get('user_dept')
    }
    
    if request.method == 'POST':
        action = request.form.get('action')
        selected_students = request.form.getlist('selected_students')
        if not action:
            flash('No action specified.', 'warning')
        elif not selected_students:
            flash('Please select at least one advisory committee record to submit.', 'warning')
        else:
            _ok, _cat, _msg = AdvisoryModel.update_approval_status(selected_students, 'dean_pgs', action, session.get('emp_id'))
            flash(_msg, _cat)
        return redirect(url_for('academics.dean_pgs_approval_advisory', **filters))
    
    pending_students = AdvisoryModel.get_pending_approvals(filters, 'dean_pgs', session.get('emp_id'))
        
    return render_template('academics/dean_pgs_approval_advisory.html', lookups=lookups, filters=filters, pending_students=pending_students)

@academics_bp.route('/hod_approval_advisory', methods=['GET', 'POST'])
@permission_required('HOD Approval')
def hod_approval_advisory():
    user_id = session.get('user_id')
    loc_id = session.get('selected_loc')
    
    # Force default session to '0' on page load if not specified
    lookups = AdvisoryModel.get_academic_context_lookups(user_id, loc_id, 'HOD', request.args)
    if not request.args.get('session_id'):
        lookups['session_id'] = '0'
    
    filters = {
        'college_id': lookups.get('college_id', '0'),
        'session_id': lookups.get('session_id', '0'),
        'degree_id': lookups.get('degree_id', '0'),
        'branch_id': lookups.get('branch_id', '0'),
        'user_dept': lookups.get('user_dept')
    }
    
    edit_sid = request.args.get('edit_sid')
    edit_adcid = request.args.get('edit_adcid')
    
    if request.method == 'POST':
        action = request.form.get('action')
        adcid = request.form.get('adcid')
        remarks = (request.form.get('remarks') or '').strip()
        
        if not action or not adcid:
            flash('Please select a student advisory committee record first.', 'warning')
        elif not remarks:
            flash('Please enter remarks before approving or rejecting.', 'warning')
        else:
            _ok, _cat, _msg = AdvisoryModel.update_approval_status(adcid, 'hod', action, session.get('emp_id'), remarks)
            flash(_msg, _cat)
        return redirect(url_for('academics.hod_approval_advisory', **filters))
    
    # Pagination
    page = request.args.get('page', 1, type=int)
    per_page = 10
    
    grid_students, total = AdvisoryModel.get_advisory_approvals_list(filters, 'hod', page=page, per_page=per_page)
    total_pages = math.ceil(total / per_page) if total else 1
    pagination = {
        'page': page,
        'per_page': per_page,
        'total': total,
        'total_pages': total_pages,
        'has_prev': page > 1,
        'has_next': page < total_pages,
    }
    page_range = get_pagination_range(page, total_pages)
    
    edit_student = None
    advisory_details = []
    
    if edit_sid:
        # Find student info
        from app.db import DB
        edit_student = DB.fetch_one("SELECT S.pk_sid, S.fullname, S.enrollmentno, S.AdmissionNo FROM SMS_Student_Mst S WHERE pk_sid = ?", [edit_sid])
        
        # Get advisory committee details
        advisory_details = DB.fetch_all('''
            SELECT 
                RM.statusname as role_name,
                E.pk_empid as fk_empid,
                E.empname as advisor_name,
                ISNULL(DES.designation, '') as designation,
                ISNULL(DEPT.description, '') as department
            FROM SMS_Advisory_Committee_Dtl D
            JOIN SMS_AdvisoryStatus_Mst RM ON D.fk_statusid = RM.pk_stid
            JOIN SAL_Employee_Mst E ON D.fk_empid = E.pk_empid
            LEFT JOIN SAL_Designation_Mst DES ON E.fk_desgid = DES.pk_desgid
            LEFT JOIN Department_Mst DEPT ON E.fk_deptid = DEPT.pk_deptid
            WHERE D.fk_adcid = ?
            ORDER BY RM.pk_stid
        ''', [edit_adcid])
        
    return render_template('academics/hod_approval_advisory.html', 
                           lookups=lookups, 
                           filters=filters, 
                           grid_students=clean_json_data(grid_students),
                           pagination=pagination,
                           page_range=page_range,
                           edit_student=edit_student,
                           edit_adcid=edit_adcid,
                           advisory_details=advisory_details)

@academics_bp.route('/college_dean_approval_advisory', methods=['GET', 'POST'])
@permission_required('College Dean Approval')
def college_dean_approval_advisory():
    user_id = session.get('user_id')
    loc_id = session.get('selected_loc')
    
    lookups = AdvisoryModel.get_academic_context_lookups(user_id, loc_id, 'DEAN', request.args)
    if not request.args.get('session_id'):
        lookups['session_id'] = '0'
    
    filters = {
        'college_id': lookups.get('college_id', '0'),
        'session_id': lookups.get('session_id', '0'),
        'degree_id': lookups.get('degree_id', '0'),
        'branch_id': lookups.get('branch_id', '0'),
        'user_dept': lookups.get('user_dept')
    }
    
    if request.method == 'POST':
        action = request.form.get('action')
        selected_students = request.form.getlist('selected_students')
        if not action:
            flash('No action specified.', 'warning')
        elif not selected_students:
            flash('Please select at least one advisory committee record to submit.', 'warning')
        else:
            _ok, _cat, _msg = AdvisoryModel.update_approval_status(selected_students, 'dean', action, session.get('emp_id'))
            flash(_msg, _cat)
        return redirect(url_for('academics.college_dean_approval_advisory', **filters))
    
    pending_students = AdvisoryModel.get_pending_approvals(filters, 'dean', session.get('emp_id'))
        
    return render_template('academics/college_dean_approval_advisory.html', lookups=lookups, filters=filters, pending_students=pending_students)

@academics_bp.route('/prepare_course_plan', methods=['GET', 'POST'])
@permission_required('Prepare Course Plan')
def prepare_course_plan():
    user_id = session.get('user_id')
    loc_id = session.get('selected_loc')
    
    filters = {
        'college_id': request.args.get('college_id'),
        'session_id': request.args.get('session_id'),
        'degree_id': request.args.get('degree_id'),
        'branch_id': request.args.get('branch_id'),
        'sid': request.args.get('sid')
    }
    
    if request.method == 'POST':
        sid = filters.get('sid')
        course_ids = request.form.getlist('course_ids[]')
        if sid and course_ids:
            AdvisoryModel.save_course_plan(sid, course_ids, session.get('emp_id'))
            flash("Course plan saved successfully.", 'success')
        return redirect(url_for('academics.prepare_course_plan', **filters))
    
    lookups = AdvisoryModel.get_academic_context_lookups(user_id, loc_id, 'TEACHER', request.args)
    students = []
    current_plan = []
    
    if filters['college_id'] and filters['degree_id'] and filters['branch_id']:
        students = AdvisoryModel.get_students_for_course_plan(filters)
        
    if filters['sid'] and filters['sid'] != '0':
        current_plan = AdvisoryModel.get_student_course_plan_advisory(filters['sid'])
        
    return render_template('academics/prepare_course_plan.html', lookups=lookups, filters=filters, students=students, current_plan=current_plan)

@academics_bp.route('/advisory_status_report')
@permission_required('Advisory Creation And Approval Status')
def advisory_status_report():
    filters = {
        'college_id': request.args.get('college_id'),
        'session_id': request.args.get('session_id'),
        'degree_id': request.args.get('degree_id'),
        'semester_id': request.args.get('semester_id'),
        'branch_id': request.args.get('branch_id'),
        'format': request.args.get('format', 'pdf')
    }
    
    if not all([filters['college_id'], filters['session_id'], filters['degree_id']]):
        flash('Please apply filters first.', 'warning')
        return redirect(url_for('academics.advisory_creation_approval_status'))

    status_list = AdvisoryStatusModel.get_advisory_approval_status(filters)
    
    filters_info = {
        'college': DB.fetch_scalar("SELECT collegename FROM SMS_College_Mst WHERE pk_collegeid = ?", [filters['college_id']]),
        'session': DB.fetch_scalar("SELECT sessionname FROM SMS_AcademicSession_Mst WHERE pk_sessionid = ?", [filters['session_id']]),
        'degree': DB.fetch_scalar("SELECT degreename FROM SMS_Degree_Mst WHERE pk_degreeid = ?", [filters['degree_id']])
    }

    if filters['format'] == 'excel':
        html = render_template('reports/advisory_status_report.html', status_list=status_list, filters=filters, now=datetime.now(), filters_info=filters_info)
        response = make_response(html)
        response.headers["Content-Disposition"] = "attachment; filename=Advisory_Status_Report.xls"
        response.headers["Content-Type"] = "application/vnd.ms-excel"
        return response
    elif filters['format'] == 'word':
        html = render_template('reports/advisory_status_report.html', status_list=status_list, filters=filters, now=datetime.now(), filters_info=filters_info)
        response = make_response(html)
        response.headers["Content-Disposition"] = "attachment; filename=Advisory_Status_Report.doc"
        response.headers["Content-Type"] = "application/msword"
        return response
    else:
        from app.utils import generate_advisory_status_pdf
        pdf_content = generate_advisory_status_pdf(status_list, filters_info)
        return send_file(pdf_content, download_name="Advisory_Status_Report.pdf", as_attachment=True, mimetype='application/pdf')

@academics_bp.route('/programme_of_work_pg', methods=['GET', 'POST'])
@permission_required('Programme of work(PG)')
def programme_of_work_pg():
    filters = {
        'college_id': request.args.get('college_id'),
        'session_id': request.args.get('session_id'),
        'degree_id': request.args.get('degree_id'),
        'semester_id': request.args.get('semester_id'),
        'branch_id': request.args.get('branch_id'),
        'year': request.args.get('year')
    }

    if request.method == 'POST':
        # Handle report generation
        return redirect(url_for('academics.programme_of_work_report', **request.form))

    # Lookups
    loc_id = session.get('selected_loc')
    if loc_id:
        colleges = DB.fetch_all("SELECT pk_collegeid as id, collegename as name FROM SMS_College_Mst WHERE fk_locid = ? ORDER BY collegename", [loc_id])
    else:
        colleges = AcademicsModel.get_colleges_simple()

    lookups = {
        'colleges': colleges,
        'sessions': InfrastructureModel.get_sessions(),
        'degrees': [],
        'branches': [],
        'semesters': InfrastructureModel.get_all_semesters()
    }

    if filters['college_id']:
        lookups['degrees'] = AcademicsModel.get_college_pg_degrees(filters['college_id'])

    if filters['college_id'] and filters['degree_id']:
         lookups['branches'] = DB.fetch_all("""
            SELECT DISTINCT B.Pk_BranchId as id, B.Branchname as name
            FROM SMS_BranchMst B
            INNER JOIN (
                SELECT branchid, fk_Coldgbrmapnewid as mapid FROM SMS_CollegeDegreeBranchMap_dtlnew
                UNION ALL
                SELECT fk_branchid as branchid, fk_Coldgbrmapid as mapid FROM SMS_CollegeDegreeBranchMap_dtl
            ) D ON B.Pk_BranchId = D.branchid
            INNER JOIN SMS_CollegeDegreeBranchMap_Mst MST ON D.mapid = MST.PK_Coldgbrid
            WHERE MST.fk_CollegeId = ? AND MST.fk_Degreeid = ?
            ORDER BY B.Branchname
        """, [filters['college_id'], filters['degree_id']])

    return render_template('academics/programme_of_work_pg.html', lookups=lookups, filters=filters)

@academics_bp.route('/programme_of_work_report')
@permission_required('Programme of work(PG)')
def programme_of_work_report():
    filters = {
        'college_id': request.args.get('college_id'),
        'session_id': request.args.get('session_id'),
        'degree_id': request.args.get('degree_id'),
        'branch_id': request.args.get('branch_id'),
        'semester_id': request.args.get('semester_id'),
        'format': request.args.get('format', 'pdf')
    }
    
    if not all([filters['college_id'], filters['session_id'], filters['degree_id']]):
        return "Please select College, Session and Degree to view report."

    # Fetch detailed students matching criteria using improved model method
    detailed_students = ResearchModel.get_students_for_work_programme(filters)
    
    if filters['format'] == 'excel':
        html = render_template('reports/programme_of_work_detailed.html', students=detailed_students, filters=filters, now=datetime.now())
        response = make_response(html)
        response.headers["Content-Disposition"] = "attachment; filename=Programme_of_Work.xls"
        response.headers["Content-Type"] = "application/vnd.ms-excel"
        return response
    elif filters['format'] == 'word':
        html = render_template('reports/programme_of_work_detailed.html', students=detailed_students, filters=filters, now=datetime.now())
        response = make_response(html)
        response.headers["Content-Disposition"] = "attachment; filename=Programme_of_Work.doc"
        response.headers["Content-Type"] = "application/msword"
        return response
    else:
        # PROFESSIONAL PDF GENERATION USING REPORTLAB
        from app.utils import generate_programme_of_work_pdf
        pdf_content = generate_programme_of_work_pdf(detailed_students)
        return send_file(pdf_content, download_name="Programme_of_Work.pdf", as_attachment=True, mimetype='application/pdf')

@academics_bp.route('/igrade_approval_teacher', methods=['GET', 'POST'])
@permission_required('I-Grade Approval by Teacher')
def igrade_approval_teacher():
    user_id = session['user_id']
    if request.method == 'POST':
        action = request.form.get('action') # 'A' or 'R' from radio/button
        pk_id = request.form.get('pk_id')
        remarks = request.form.get('remarks')
        _ok, _cat, _msg = IGradeModel.approve_by_teacher(pk_id, action, remarks, user_id)
        flash(_msg, _cat)
        return redirect(url_for('academics.igrade_approval_teacher', **request.args))

    filters = {
        'session_id': request.args.get('session_id', InfrastructureModel.get_current_session_id())
    }
    
    pending = []
    processed = []
    if filters['session_id']:
        pending = IGradeModel.get_teacher_requests(filters, user_id, processed=False)
        processed = IGradeModel.get_teacher_requests(filters, user_id, processed=True)

    lookups = {'sessions': InfrastructureModel.get_sessions()}
    return render_template('academics/igrade_approval_teacher.html', 
                           lookups=lookups, filters=filters, pending=pending, processed=processed)

@academics_bp.route('/igrade_approval_dean_pgs', methods=['GET', 'POST'])
@permission_required('I-Grade Approval By Dean Pgs')
def igrade_approval_dean_pgs():
    user_id = session['user_id']
    if request.method == 'POST':
        action = request.form.get('action')
        pk_id = request.form.get('pk_id')
        remarks = request.form.get('remarks')
        _ok, _cat, _msg = IGradeModel.approve_by_dean(pk_id, action, remarks, user_id)
        flash(_msg, _cat)
        return redirect(url_for('academics.igrade_approval_dean_pgs', **request.args))

    filters = {
        'session_id': request.args.get('session_id', InfrastructureModel.get_current_session_id())
    }
    
    pending = []
    processed = []
    if filters['session_id']:
        pending = IGradeModel.get_dean_requests(filters, processed=False)
        processed = IGradeModel.get_dean_requests(filters, processed=True)

    lookups = {'sessions': InfrastructureModel.get_sessions()}
    return render_template('academics/igrade_approval_dean_pgs.html', 
                           lookups=lookups, filters=filters, pending=pending, processed=processed)

@academics_bp.route('/igrade_approval_status', methods=['GET'])
@permission_required('I Grade Approval Status')
def igrade_approval_status():
    loc_id = session.get('selected_loc')
    colleges = DB.fetch_all("""
        SELECT pk_collegeid as id,
               CASE WHEN ISNULL(collegecode, '') <> '' THEN LTRIM(RTRIM(collegename)) + ' ( ' + LTRIM(RTRIM(collegecode)) + ' )'
                    ELSE LTRIM(RTRIM(collegename)) END as name
        FROM SMS_College_Mst WHERE fk_locid = ? ORDER BY collegename
    """, [loc_id]) if loc_id else AcademicsModel.get_colleges_simple()

    filters = {
        'college_id': request.args.get('college_id') or (str(colleges[0]['id']) if len(colleges) == 1 else ''),
        'session_id': request.args.get('session_id'),
        'degree_id': request.args.get('degree_id'),
        'semester_id': request.args.get('semester_id'),
        'branch_id': request.args.get('branch_id')
    }

    status_list = []
    if all([filters['session_id'], filters['degree_id']]):
        status_list = IGradeModel.get_igrade_status(filters)

    lookups = AdvisoryModel.get_advisory_lookups(filters['college_id'], filters['degree_id'])
    lookups['colleges'] = colleges
    if filters['college_id'] and str(filters['college_id']) != '0':
        lookups['degrees'] = AcademicsModel.get_college_all_degrees(filters['college_id'])
    else:
        lookups['degrees'] = AcademicsModel.get_all_degrees()

    lookups['semesters'] = InfrastructureModel.get_all_semesters()
    
    return render_template('academics/igrade_approval_status.html', 
                           lookups=lookups, filters=filters, status_list=status_list)

@academics_bp.route('/igrade_status_report')
@permission_required('I Grade Approval Status')
def igrade_status_report():
    filters = {
        'college_id': request.args.get('college_id'),
        'session_id': request.args.get('session_id'),
        'degree_id': request.args.get('degree_id'),
        'branch_id': request.args.get('branch_id'),
        'format': request.args.get('format', 'pdf')
    }
    
    if not all([filters['college_id'], filters['session_id'], filters['degree_id']]):
        flash('Please apply filters first.', 'warning')
        return redirect(url_for('academics.igrade_approval_status'))

    status_list = IGradeModel.get_igrade_status(filters)
    
    filters_info = {
        'college': DB.fetch_scalar("SELECT collegename FROM SMS_College_Mst WHERE pk_collegeid = ?", [filters['college_id']]),
        'session': DB.fetch_scalar("SELECT sessionname FROM SMS_AcademicSession_Mst WHERE pk_sessionid = ?", [filters['session_id']]),
        'degree': DB.fetch_scalar("SELECT degreename FROM SMS_Degree_Mst WHERE pk_degreeid = ?", [filters['degree_id']])
    }

    if filters['format'] == 'excel':
        html = render_template('reports/igrade_status_report.html', status_list=status_list, filters=filters, now=datetime.now(), filters_info=filters_info)
        response = make_response(html)
        response.headers["Content-Disposition"] = "attachment; filename=IGrade_Status_Report.xls"
        response.headers["Content-Type"] = "application/vnd.ms-excel"
        return response
    elif filters['format'] == 'word':
        html = render_template('reports/igrade_status_report.html', status_list=status_list, filters=filters, now=datetime.now(), filters_info=filters_info)
        response = make_response(html)
        response.headers["Content-Disposition"] = "attachment; filename=IGrade_Status_Report.doc"
        response.headers["Content-Type"] = "application/msword"
        return response
    else:
        from app.utils import generate_igrade_status_pdf
        pdf_content = generate_igrade_status_pdf(status_list, filters_info)
        return send_file(pdf_content, download_name="IGrade_Status_Report.pdf", as_attachment=True, mimetype='application/pdf')

@academics_bp.route('/course_allocation_pg', methods=['GET', 'POST'])
@permission_required('Course Allocation(For PG)')
def course_allocation_pg():
    if request.method == 'POST':
        action = request.form.get('action')
        sid = request.form.get('sid')
        exconfig_id = request.form.get('exconfig_id')
        user_id = session['user_id']
        
        if action == 'ALLOCATE':
            course_ids = request.form.getlist('course_id[]')
            semester_id = request.args.get('semester_id')
            if sid and exconfig_id and course_ids and semester_id:
                CourseAllocationModel.allocate_courses(sid, course_ids, exconfig_id, user_id, semester_id)
                flash('Courses allocated successfully.', 'success')
            return redirect(url_for('academics.course_allocation_pg', **request.args))
            
        elif action == 'DELETE':
            alloc_ids = request.form.getlist('alloc_id[]')
            if sid and alloc_ids:
                CourseAllocationModel.delete_allocated_courses(sid, alloc_ids)
                flash('Selected allocations deleted.', 'success')
            return redirect(url_for('academics.course_allocation_pg', **request.args))
            
        elif action == 'ADD_EXTERNAL':
            course_id = request.form.get('external_course_id')
            semester_id = request.args.get('semester_id')
            if sid and exconfig_id and course_id and semester_id:
                CourseAllocationModel.allocate_courses(sid, [course_id], exconfig_id, user_id, semester_id)
                flash('Course allocated successfully.', 'success')
            return redirect(url_for('academics.course_allocation_pg', **request.args))

    filters = {
        'college_id': request.args.get('college_id'),
        'session_id': request.args.get('session_id'),
        'degree_id': request.args.get('degree_id'),
        'semester_id': request.args.get('semester_id'),
        'branch_id': request.args.get('branch_id'),
        'exconfig_id': request.args.get('exconfig_id')
    }
    
    students = []
    exam_configs = []
    if filters['degree_id']:
        exam_configs = CourseAllocationModel.get_exam_configs(
            filters['degree_id'], 
            session_id=filters.get('session_id'), 
            semester_id=filters.get('semester_id')
        )
        
    if all([filters['college_id'], filters['session_id'], filters['degree_id'], filters['semester_id']]):
        students = CourseAllocationModel.get_pg_students_for_allocation(filters)
        
    sid = request.args.get('sid')
    allocated_courses = []
    course_plan = []
    external_courses = []
    if sid:
        if filters['exconfig_id']:
            allocated_courses = CourseAllocationModel.get_allocated_courses(sid, filters['exconfig_id'])
        course_plan = CourseAllocationModel.get_student_course_plan_for_allocation(sid)
        external_courses = CourseAllocationModel.get_courses_not_in_plan(sid)

    lookups = AdvisoryModel.get_advisory_lookups(filters['college_id'], filters['degree_id'])
    # Load colleges based on location (campus) from session if available
    loc_id = session.get('selected_loc')
    if loc_id:
        lookups['colleges'] = DB.fetch_all("""
            SELECT pk_collegeid as id,
                   CASE WHEN ISNULL(collegecode, '') <> '' THEN LTRIM(RTRIM(collegename)) + ' ( ' + LTRIM(RTRIM(collegecode)) + ' )'
                        ELSE LTRIM(RTRIM(collegename)) END as name
            FROM SMS_College_Mst WHERE fk_locid = ? ORDER BY collegename
        """, [loc_id])
    else:
        lookups['colleges'] = AcademicsModel.get_colleges_simple()

    # Filter semesters to only show I to VIII as requested
    all_semesters = InfrastructureModel.get_all_semesters()
    lookups['semesters'] = [s for s in all_semesters if s.get('semesterorder', 0) <= 8]
    
    return render_template('academics/course_allocation_pg.html', 
                           lookups=lookups, filters=filters, students=students,
                           exam_configs=exam_configs, allocated_courses=allocated_courses,
                           course_plan=course_plan, external_courses=external_courses, sid=sid)

@academics_bp.route('/student/<int:sid>/alert')
@permission_required('Student BioData')
def student_alert(sid):
    # Fetch alerts/achievements/disciplinary actions for this student
    # For now, fetching basic info + any achievements
    info = StudentModel.get_student_info(sid)
    achievements = []
    disciplinary = DB.fetch_all("""
        SELECT pk_discid,
               ISNULL(DisciplinaryActionTaken, '') AS ActionType,
               ISNULL(ComplaintDetail, '') AS Reason,
               CONVERT(VARCHAR(10), COALESCE(punishment_date, LastUpdated), 103) AS ActionDate
        FROM SMS_StuDisciplinary_Dtl
        WHERE fk_sturegid = ?
        ORDER BY pk_discid DESC
    """, [sid])
    
    return render_template('academics/student_alert.html', info=info, achievements=achievements, disciplinary=disciplinary)

@academics_bp.route('/student/<int:sid>/advisors_popup')
@permission_required('Dean PGS approval (Course plan)')
def advisors_popup(sid):
    data = AdvisoryModel.get_student_advisory_committee(sid)
    return render_template('academics/advisors_popup.html', data=data)

@academics_bp.route('/course_offer_hod', methods=['GET', 'POST'])
@permission_required('Course Offer (By HOD)')
def course_offer_hod():
    user_id = session.get('user_id')
    emp_id = session.get('emp_id')
    dept_ctx = AcademicsModel.get_hod_department_context(emp_id) if emp_id else {'branch_ids': [], 'hr_departments': [], 'sms_dept_ids': []}
    hod_branch_ids = dept_ctx.get('branch_ids', [])
    hod_hr_dept_ids = [d['id'] for d in dept_ctx.get('hr_departments', [])]
    sms_dept_ids = dept_ctx.get('sms_dept_ids', [])
    code_prefixes = dept_ctx.get('code_prefixes', [])

    if request.method == 'POST':
        filters = {
            'college_id': request.form.get('college_id', type=int),
            'session_id': request.form.get('session_id', type=int),
            'degree_id': request.form.get('degree_id', type=int),
            'semester_id': request.form.get('semester_id', type=int),
            'year_id': request.form.get('year_id', type=int),
            'exconfig_id': request.form.get('exconfig_id', type=int),
            'branch_id': request.form.get('branch_id', type=int) or 0
        }
        course_ids = request.form.getlist('course_ids[]')
        all_course_ids = request.form.getlist('all_course_ids[]')
        try:
            AcademicsModel.save_course_offer_by_hod(
                filters, course_ids, user_id, emp_id,
                hod_hr_dept_ids=hod_hr_dept_ids,
                all_course_ids=all_course_ids,
            )
            flash('Course offer updated successfully!', 'success')
        except Exception:
            flash('Error updating course offer.', 'danger')
        return redirect(url_for('academics.course_offer_hod', **{k: v for k, v in filters.items() if v}))

    filters = {
        'college_id': request.args.get('college_id', type=int),
        'session_id': request.args.get('session_id', type=int),
        'degree_id': request.args.get('degree_id', type=int),
        'semester_id': request.args.get('semester_id', type=int),
        'year_id': request.args.get('year_id', type=int),
        'exconfig_id': request.args.get('exconfig_id', type=int),
        'branch_id': request.args.get('branch_id', type=int)
    }

    loc_id = session.get('selected_loc')
    loc_colleges = DB.fetch_all("""
        SELECT pk_collegeid as id,
               CASE WHEN ISNULL(collegecode, '') <> '' THEN LTRIM(RTRIM(collegename)) + ' ( ' + LTRIM(RTRIM(collegecode)) + ' )'
                    ELSE LTRIM(RTRIM(collegename)) END as name
        FROM SMS_College_Mst WHERE fk_locid = ? ORDER BY collegename
    """, [loc_id]) if loc_id else AcademicsModel.get_colleges_simple()

    # Auto-select college based on selected location
    if not filters['college_id'] and len(loc_colleges) == 1:
        filters['college_id'] = loc_colleges[0]['id']

    # Auto-select current session by sessionorder
    if not filters['session_id']:
        sess = DB.fetch_one("SELECT TOP 1 pk_sessionid FROM SMS_AcademicSession_Mst ORDER BY sessionorder DESC, pk_sessionid DESC")
        if sess:
            filters['session_id'] = sess['pk_sessionid']

    lookups = {
        'colleges': loc_colleges,
        'sessions': InfrastructureModel.get_sessions(),
        'degrees': [],
        'semesters': [],
        'years': AcademicsModel.get_degree_years(),
        'exam_configs': []
    }

    if filters['college_id']:
        lookups['degrees'] = AcademicsModel.get_college_all_degrees(filters['college_id'])
    if filters['degree_id']:
        lookups['semesters'] = AcademicsModel.get_degree_semesters_for_degree(filters['degree_id'])
        if filters['semester_id']:
            # Auto-calculate year if not provided but semester is
            if not filters['year_id']:
                year_row = DB.fetch_one("SELECT fk_degreeyearid FROM SMS_Semester_Mst WHERE pk_semesterid = ?", [filters['semester_id']])
                if year_row:
                    filters['year_id'] = year_row['fk_degreeyearid']
            
        lookups['exam_configs'] = CourseAllocationModel.get_exam_configs(
            filters['degree_id'], filters['session_id'], filters['semester_id']
        )

    courses = []
    selected_ids = set()
    has_existing_offer = False
    if filters['degree_id'] and filters['semester_id']:
        degree_info = DB.fetch_one("SELECT fk_degreetypeid FROM SMS_Degree_Mst WHERE pk_degreeid = ?", [filters['degree_id']])
        is_ug = False
        if degree_info:
            dtype = DB.fetch_one("SELECT isug FROM SMS_DegreeType_Mst WHERE pk_degreetypeid = ?", [degree_info['fk_degreetypeid']])
            is_ug = (dtype and dtype.get('isug') == 'B')

        from app.security import is_portal_admin
        use_hod_filter = (not is_portal_admin(user_id)) and bool(hod_hr_dept_ids or sms_dept_ids)
        raw_courses = AcademicsModel.get_courses_for_degree_semester(
            filters['degree_id'],
            filters['semester_id'],
            None,
            sms_dept_ids if use_hod_filter else None,
            code_prefixes,
            is_hod_view=use_hod_filter,
            hod_hr_dept_ids=hod_hr_dept_ids if use_hod_filter else None,
            is_ug=is_ug,
        )

        seen = set()
        for c in raw_courses:
            th = c.get('crhr_theory') or 0
            pr = c.get('crhr_practical') or 0
            code = (c.get('coursecode') or '').strip()
            name = (c.get('coursename') or '').strip()
            key = (code.upper(), name.upper(), th, pr)
            if key not in seen:
                seen.add(key)
                c['display_name'] = f"{code},({th}+{pr}), /{name}"
                courses.append(c)

        master = AcademicsModel.get_course_offer_master(filters, emp_id=emp_id, hod_hr_dept_ids=hod_hr_dept_ids)
        if master:
            has_existing_offer = True
            selected_ids = set(AcademicsModel.get_course_offer_selected_course_ids(master['Pk_courseallocid']))
        elif is_ug:
            # For new UG offerings, pre-check active compulsory syllabus courses for this semester
            branch_filter = " AND fk_branchid = ?" if filters.get('branch_id') else ""
            b_params = [filters.get('degree_id'), filters.get('semester_id')] + ([filters.get('branch_id')] if filters.get('branch_id') else [])
            default_courses = DB.fetch_all(f"SELECT fk_courseid FROM SMS_Course_Mst_Dtl WHERE fk_degreeid = ? AND fk_semesterid = ? AND ISNULL(isactive, 1) = 1{branch_filter}", b_params)
            selected_ids = set(c['fk_courseid'] for c in default_courses)

    return render_template('academics/course_offer_hod.html',
                           lookups=lookups,
                           filters=filters,
                           courses=courses,
                           selected_ids=selected_ids,
                           has_existing_offer=has_existing_offer,
                           hod_departments=dept_ctx.get('hr_departments', []))

@academics_bp.route('/teacher_course_assignment', methods=['GET', 'POST'])
@permission_required('Teacher Course Assignment')
def teacher_course_assignment():
    user_id = session.get('user_id')
    emp_id = session.get('emp_id')
    dept_ctx = AcademicsModel.get_hod_department_context(emp_id) if emp_id else {'branch_ids': [], 'hr_departments': [], 'sms_dept_ids': []}
    hod_hr_dept_ids = [d['id'] for d in dept_ctx.get('hr_departments', [])]
    code_prefixes = dept_ctx.get('code_prefixes', [])
    include_all = request.args.get('include_all') == '1'

    if request.method == 'POST':
        action = request.form.get('action', 'SAVE')
        filters = {
            'college_id': request.form.get('college_id', type=int),
            'session_id': request.form.get('session_id', type=int),
            'degree_id': request.form.get('degree_id', type=int),
            'semester_id': request.form.get('semester_id', type=int),
            'year_id': request.form.get('year_id', type=int),
            'employee_id': request.form.get('employee_id'),
            'exconfig_id': request.form.get('exconfig_id', type=int),
            'coursetype': request.form.get('coursetype'),
            'batch_id': request.form.get('batch_id', type=int),
            'branch_id': request.form.get('branch_id', type=int) or 0
        }
        if filters.get('coursetype') == '0':
            filters['coursetype'] = None
        course_ids = request.form.getlist('course_ids[]')
        main_ids = request.form.getlist('main_course_ids[]')
        try:
            if action == 'DELETE':
                AcademicsModel.delete_teacher_course_assignment_courses(filters, course_ids)
                flash('Selected courses deleted.', 'success')
            else:
                AcademicsModel.save_teacher_course_assignment(filters, course_ids, main_ids, user_id)
                flash('Teacher course assignment saved successfully!', 'success')
        except Exception:
            flash('Error saving teacher course assignment.', 'danger')
        return redirect(url_for('academics.teacher_course_assignment', **{k: v for k, v in filters.items() if v}))

    filters = {
        'college_id': request.args.get('college_id', type=int),
        'session_id': request.args.get('session_id', type=int),
        'degree_id': request.args.get('degree_id', type=int),
        'semester_id': request.args.get('semester_id', type=int),
        'year_id': request.args.get('year_id', type=int),
        'employee_id': request.args.get('employee_id'),
        'exconfig_id': request.args.get('exconfig_id', type=int),
        'coursetype': request.args.get('coursetype'),
        'batch_id': request.args.get('batch_id', type=int),
        'branch_id': request.args.get('branch_id', type=int)
    }
    if filters.get('coursetype') == '0':
        filters['coursetype'] = None

    loc_id = session.get('selected_loc')
    loc_colleges = DB.fetch_all("""
        SELECT pk_collegeid as id,
               CASE WHEN ISNULL(collegecode, '') <> '' THEN LTRIM(RTRIM(collegename)) + ' ( ' + LTRIM(RTRIM(collegecode)) + ' )'
                    ELSE LTRIM(RTRIM(collegename)) END as name
        FROM SMS_College_Mst WHERE fk_locid = ? ORDER BY collegename
    """, [loc_id]) if loc_id else AcademicsModel.get_colleges_simple()

    # Auto-select college based on active session location
    if not filters['college_id'] and len(loc_colleges) == 1:
        filters['college_id'] = loc_colleges[0]['id']

    # Auto-select current session by sessionorder
    if not filters['session_id']:
        sess = DB.fetch_one("SELECT TOP 1 pk_sessionid FROM SMS_AcademicSession_Mst ORDER BY sessionorder DESC, pk_sessionid DESC")
        if sess:
            filters['session_id'] = sess['pk_sessionid']

    teachers_list = AcademicsModel.get_teaching_employees(
        None if include_all else hod_hr_dept_ids,
        include_left=bool(hod_hr_dept_ids),
        loc_id=None if include_all else loc_id,
    )
    if not teachers_list and not include_all:
        # Fallback for virtual offices like Dean_Office (HA-131) that have 0 direct HR employees
        teachers_list = AcademicsModel.get_teaching_employees(None, include_left=False, loc_id=loc_id)
    if not teachers_list:
        teachers_list = AcademicsModel.get_teaching_employees(None, include_left=False, loc_id=None)

    lookups = {
        'colleges': loc_colleges,
        'sessions': InfrastructureModel.get_sessions(),
        'degrees': [],
        'semesters': [],
        'years': AcademicsModel.get_degree_years(),
        'employees': teachers_list,
        'exam_configs': [],
        'batches': []
    }

    if filters['college_id']:
        lookups['degrees'] = AcademicsModel.get_college_degrees(filters['college_id'])
    if filters['degree_id']:
        lookups['semesters'] = AcademicsModel.get_degree_semesters_for_degree(filters['degree_id'])
        lookups['exam_configs'] = CourseAllocationModel.get_exam_configs(
            filters['degree_id'], filters['session_id'], filters['semester_id']
        )
    if filters['college_id'] and filters['degree_id'] and filters['semester_id'] and filters.get('coursetype'):
        lookups['batches'] = BatchModel.get_batches(
            filters['college_id'], filters['degree_id'], filters['semester_id'], filters['coursetype'],
            session_id=filters.get('session_id'),
        )

    courses = []
    selected_ids = set()
    main_ids = set()
    if filters['degree_id'] and filters['semester_id'] and filters.get('coursetype'):
        sms_dept_ids = dept_ctx.get('sms_dept_ids', [])
        raw_courses = []
        if filters.get('exconfig_id'):
            raw_courses = AcademicsModel.get_courses_assigned_to_hod_offering(
                filters, emp_id=emp_id, hod_hr_dept_ids=hod_hr_dept_ids
            )
        if not raw_courses:
            raw_courses = AcademicsModel.get_courses_offered_by_hod(
                filters, filters.get('coursetype'), sms_dept_ids, code_prefixes, hod_hr_dept_ids=hod_hr_dept_ids
            )
        
        # Uniqueness and formatting
        seen = set()
        for c in raw_courses:
            th = c.get('crhr_theory') or 0
            pr = c.get('crhr_practical') or 0
            code = (c.get('coursecode') or '').strip()
            name = (c.get('coursename') or '').strip()
            key = (code.upper(), name.upper(), th, pr)
            if key not in seen:
                seen.add(key)
                c['display_name'] = f"{code},({th}+{pr}), /{name}"
                courses.append(c)

        # Fetch LATEST assignment for this specific combination
        master = AcademicsModel.get_teacher_course_assignment_master(filters)
        if master:
            selected_ids, main_ids = AcademicsModel.get_teacher_course_assignment_details(master['pk_tcourseallocid'])

    return render_template('academics/teacher_course_assignment.html',
                           lookups=lookups,
                           filters=filters,
                           courses=courses,
                           selected_ids=selected_ids,
                           main_ids=main_ids,
                           include_all=include_all,
                           hod_departments=dept_ctx.get('hr_departments', []))

@academics_bp.route('/teacher_course_assignment_report')
@permission_required('Teacher Course Assignment')
def teacher_course_assignment_report():
    filters = {
        'college_id': request.args.get('college_id', type=int),
        'session_id': request.args.get('session_id', type=int),
        'degree_id': request.args.get('degree_id', type=int),
        'semester_id': request.args.get('semester_id', type=int),
        'exconfig_id': request.args.get('exconfig_id', type=int),
        'branch_id': request.args.get('branch_id', type=int)
    }

    if not all([filters['college_id'], filters['session_id'], filters['degree_id'], filters['semester_id']]):
        flash('Please select all mandatory filters to print report.', 'warning')
        return redirect(url_for('academics.teacher_course_assignment', **{k: v for k, v in filters.items() if v}))

    report_data = AcademicsModel.get_teacher_course_assignment_report_data(filters)

    if not report_data:
        flash('No data found for the selected filters.', 'info')
        return redirect(url_for('academics.teacher_course_assignment', **{k: v for k, v in filters.items() if v}))

    from app.utils import generate_teacher_course_assignment_pdf
    pdf_out = generate_teacher_course_assignment_pdf(report_data)

    response = make_response(pdf_out.getvalue())
    response.headers['Content-Type'] = 'application/pdf'
    response.headers['Content-Disposition'] = f'inline; filename=Teacher_Course_Assignment_{datetime.now().strftime("%Y%m%d%H%M")}.pdf'
    return response

@academics_bp.route('/course_teacher_assignment_report_page', methods=['GET', 'POST'])
@permission_required('Course Offer And Teacher Course Assignment Report(For HOD)')
def course_teacher_assignment_report_page():
    user_id = session.get('user_id')
    emp_id = session.get('emp_id')

    if request.method == 'POST':
        filters = {
            'college_id': request.form.get('college_id', type=int),
            'session_id': request.form.get('session_id', type=int),
            'degree_id': request.form.get('degree_id', type=int),
            'semester_id': request.form.get('semester_id', type=int),
            'branch_id': request.form.get('branch_id', type=int),
            'coursetype': request.form.get('coursetype'),
            'action': request.form.get('action'),
            'rpt_format': request.form.get('rpt_format', 'pdf')
        }
    else:
        filters = {
            'college_id': request.args.get('college_id', type=int),
            'session_id': request.args.get('session_id', type=int),
            'degree_id': request.args.get('degree_id', type=int),
            'semester_id': request.args.get('semester_id', type=int),
            'branch_id': request.args.get('branch_id', type=int),
            'coursetype': request.args.get('coursetype')
        }

    # Auto-select college based on selected location if not set
    if not filters['college_id']:
        loc_id = session.get('selected_loc')
        if loc_id:
            colleges = DB.fetch_all("SELECT pk_collegeid as id FROM SMS_College_Mst WHERE fk_locid = ?", [loc_id])
            if len(colleges) == 1:
                filters['college_id'] = colleges[0]['id']

    # Auto-select current session by sessionorder if not set
    if not filters['session_id']:
        sess = DB.fetch_one("SELECT TOP 1 pk_sessionid FROM SMS_AcademicSession_Mst ORDER BY sessionorder DESC, pk_sessionid DESC")
        if sess:
            filters['session_id'] = sess['pk_sessionid']

    lookups = {
        'colleges': AcademicsModel.get_colleges_simple(),
        'sessions': InfrastructureModel.get_sessions(),
        'degrees': [],
        'semesters': [],
        'branches': []
    }

    if filters['college_id']:
        lookups['degrees'] = AcademicsModel.get_college_degrees(filters['college_id'])
    if filters['degree_id']:
        lookups['semesters'] = AcademicsModel.get_degree_semesters_for_degree(filters['degree_id'])
        lookups['branches'] = AcademicsModel.get_degree_branches(filters['degree_id'])

    report_data = []
    grouped_data = {}

    # Process View or Export
    if all([filters['college_id'], filters['session_id'], filters['degree_id'], filters['semester_id']]):
        if request.method == 'POST' and filters.get('action') == 'VIEW':
            report_data = AcademicsModel.get_teacher_course_assignment_report_data(filters)

            if filters.get('coursetype') and filters['coursetype'] != '0':
                report_data = [r for r in report_data if (r.get('coursetype') or '').strip() == filters['coursetype']]

            if filters['rpt_format'] == 'pdf':
                from app.utils import generate_teacher_course_assignment_pdf
                pdf_out = generate_teacher_course_assignment_pdf(report_data)
                response = make_response(pdf_out.getvalue())
                response.headers['Content-Type'] = 'application/pdf'
                response.headers['Content-Disposition'] = f'inline; filename=Teacher_Course_Assignment_{datetime.now().strftime("%Y%m%d%H%M")}.pdf'
                return response
            elif filters['rpt_format'] == 'excel':
                from app.utils import generate_teacher_course_assignment_excel
                excel_out = generate_teacher_course_assignment_excel(report_data)
                response = make_response(excel_out.getvalue())
                response.headers['Content-Type'] = 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet'
                response.headers['Content-Disposition'] = f'attachment; filename=Teacher_Course_Assignment_{datetime.now().strftime("%Y%m%d%H%M")}.xlsx'
                return response
            elif filters['rpt_format'] == 'word':
                from app.utils import generate_teacher_course_assignment_word
                word_out = generate_teacher_course_assignment_word(report_data)
                response = make_response(word_out.getvalue())
                response.headers['Content-Type'] = 'application/vnd.openxmlformats-officedocument.wordprocessingml.document'
                response.headers['Content-Disposition'] = f'attachment; filename=Teacher_Course_Assignment_{datetime.now().strftime("%Y%m%d%H%M")}.docx'
                return response

            # Re-group for grid display
            for row in report_data:
                t_key = (row['teacher_code'], row['teacher_name'])
                if t_key not in grouped_data:
                    grouped_data[t_key] = []
                grouped_data[t_key].append(row)

    return render_template('academics/reports/course_teacher_assignment_report_page.html',
                           lookups=lookups,
                           filters=filters,
                           grouped_data=grouped_data)

@academics_bp.route('/batch_master', methods=['GET', 'POST'])
@permission_required('Class - Batch Master')
def batch_master():
    if request.method == 'POST':
        action = request.form.get('action')
        if action == 'DELETE':
            if AcademicsModel.delete_batch(request.form.get('id')):
                flash('Batch record deleted successfully!', 'success')
            else:
                flash('Error deleting record.', 'danger')
        else:
            if AcademicsModel.save_batch(request.form):
                flash('Batch record saved successfully!', 'success')
            else:
                flash('Error saving record.', 'danger')
        return redirect(url_for('academics.batch_master'))
    
    page = request.args.get('page', 1, type=int)
    per_page = 10
    f_college = request.args.get('college_id', '').strip()
    f_session = request.args.get('session_id', '').strip()
    f_degree = request.args.get('degree_id', '').strip()
    items, total = AcademicsModel.get_batches(
        page=page, per_page=per_page,
        college_id=f_college or None, session_id=f_session or None, degree_id=f_degree or None,
    )
    
    pagination = {
        'page': page,
        'per_page': per_page,
        'total': total,
        'total_pages': math.ceil(total / per_page) if total else 1,
        'has_prev': page > 1,
        'has_next': page < (math.ceil(total / per_page) if total else 1)
    }
    
    page_range = get_pagination_range(page, pagination['total_pages'])

    lookups = {
        'colleges': AcademicsModel.get_colleges_simple(),
        'sessions': InfrastructureModel.get_sessions(),
        'degrees': AcademicsModel.get_all_degrees(),
        'semesters': InfrastructureModel.get_all_semesters(),
        'branches': AcademicsModel.get_branches(),
        'batch_types': AcademicsModel.get_batch_type_lookup()
    }
    
    return render_template('academics/batch_master.html', items=items, lookups=lookups, pagination=pagination, page_range=page_range)

@academics_bp.route('/api/batch_details/<int:batch_id>')
def api_batch_details(batch_id):
    return jsonify(clean_json_data(AcademicsModel.get_batch_details(batch_id)))

@academics_bp.route('/api/degree_crhr/<int:crhr_id>')
def api_degree_crhr_details(crhr_id):
    master, details = AcademicsModel.get_degree_crhr_details(crhr_id)
    return jsonify(clean_json_data({'master': master, 'details': details}))

@academics_bp.route('/degree_crhr', methods=['GET', 'POST'])
@permission_required('Degree wise Credit Hours')
def degree_crhr():
    if request.method == 'POST':
        action = request.form.get('action')
        if action == 'DELETE':
            if AcademicsModel.delete_degree_crhr(request.form.get('id')):
                flash('Credit hour record deleted successfully!', 'success')
            else:
                flash('Error deleting record.', 'danger')
        else:
            if AcademicsModel.save_degree_crhr(request.form):
                flash('Credit hour record saved successfully!', 'success')
            else:
                flash('Error saving record.', 'danger')
        return redirect(url_for('academics.degree_crhr'))
    
    page = request.args.get('page', 1, type=int)
    per_page = 20
    items, total = AcademicsModel.get_degree_crhr(page=page, per_page=per_page)
    
    pagination = {
        'page': page,
        'per_page': per_page,
        'total': total,
        'total_pages': math.ceil(total / per_page) if total else 1,
        'has_prev': page > 1,
        'has_next': page < (math.ceil(total / per_page) if total else 1)
    }
    
    page_range = get_pagination_range(page, pagination['total_pages'])

    lookups = {
        'degrees': AcademicsModel.get_all_degrees(),
        'semesters': InfrastructureModel.get_all_semesters()
    }

    return render_template('academics/degree_crhr.html', items=clean_json_data(items), lookups=lookups, pagination=pagination, page_range=page_range)

@academics_bp.route('/degree_crhr_courseplan', methods=['GET', 'POST'])
@permission_required('Degree Wise Credit Hours(Course Plan)')
def degree_crhr_courseplan():
    if request.method == 'POST':
        action = request.form.get('action')
        if action == 'DELETE':
            if AcademicsModel.delete_degree_crhr_courseplan(request.form.get('id')):
                flash('Course Plan record deleted successfully!', 'success')
            else:
                flash('Error deleting record.', 'danger')
        else:
            if AcademicsModel.save_degree_crhr_courseplan(request.form):
                flash('Course Plan record saved successfully!', 'success')
            else:
                flash('Error saving record.', 'danger')
        return redirect(url_for('academics.degree_crhr_courseplan'))

    page = request.args.get('page', 1, type=int)
    per_page = 5
    items, total = AcademicsModel.get_degree_crhr_courseplan_paginated(page=page, per_page=per_page)

    pagination = {
        'page': page,
        'per_page': per_page,
        'total': total,
        'total_pages': math.ceil(total / per_page) if total else 1,
        'has_prev': page > 1,
        'has_next': page < (math.ceil(total / per_page) if total else 1)
    }

    page_range = get_pagination_range(page, pagination['total_pages'])

    lookups = {
        'degrees': AcademicsModel.get_all_degrees(),
        'course_types': ClassificationModel.get_course_types()
    }

    return render_template('academics/degree_crhr_courseplan.html', items=clean_json_data(items), lookups=lookups, pagination=pagination, page_range=page_range)

@academics_bp.route('/api/degree_crhr_courseplan/<int:plan_id>')
def get_degree_crhr_courseplan_details_api(plan_id):
    master, details = AcademicsModel.get_degree_crhr_courseplan_details(plan_id)
    return jsonify({'master': master, 'details': details})

@academics_bp.route('/api/mapping/<map_id>/details')
def get_mapping_details_api(map_id):
    master = DB.fetch_one("SELECT * FROM SMS_CollegeDegreeBranchMap_Mst WHERE PK_Coldgbrid = ?", [map_id])
    details = AcademicsModel.get_mapping_details(map_id)
    return jsonify(clean_json_data({'master': master, 'details': details}))

@academics_bp.route('/col_deg_spec_master', methods=['GET', 'POST'])
@permission_required('Col-Deg-Specialization Master')
def col_deg_spec_master():
    if request.method == 'POST':
        action = request.form.get('action')
        if action == 'DELETE':
            if AcademicsModel.delete_mapping(request.form.get('id')):
                flash('Mapping deleted successfully!', 'success')
            else:
                flash('Error deleting mapping.', 'danger')
        else:
            if AcademicsModel.save_mapping(request.form):
                flash('College-Degree-Specialization mapping saved successfully!', 'success')
            else:
                flash('Error saving mapping.', 'danger')
        return redirect(url_for('academics.col_deg_spec_master'))
    
    page = request.args.get('page', 1, type=int)
    per_page = 10
    items, total = AcademicsModel.get_college_degree_mappings_paginated(page=page, per_page=per_page)
    
    pagination = {
        'page': page,
        'per_page': per_page,
        'total': total,
        'total_pages': math.ceil(total / per_page) if total else 1,
        'has_prev': page > 1,
        'has_next': page < (math.ceil(total / per_page) if total else 1)
    }
    
    page_range = get_pagination_range(page, pagination['total_pages'])

    colleges_coded = DB.fetch_all("""
        SELECT pk_collegeid AS id,
               LTRIM(RTRIM(collegename)) + CASE WHEN ISNULL(LTRIM(RTRIM(collegecode)), '') <> ''
                    THEN ' ( ' + LTRIM(RTRIM(collegecode)) + ' )' ELSE '' END AS name
        FROM SMS_College_Mst ORDER BY pk_collegeid ASC
    """)
    lookups = {
        'colleges': colleges_coded,
        'degrees': AcademicsModel.get_all_degrees(),
        'branches': AcademicsModel.get_branches(),
        'spec_types': [{'id': 'Major', 'name': 'Major'}, {'id': 'Minor', 'name': 'Minor'}, {'id': 'Supporting', 'name': 'Supporting'}]
    }
    
    return render_template('academics/col_deg_spec_master.html', items=items, lookups=lookups, pagination=pagination, page_range=page_range)

@academics_bp.route('/generic/<path:page_name>')
def generic_page_handler(page_name):
    if not _has_academics_access(allow_exam_lookup=False):
        return redirect(url_for('main.index'))
    perm = NavModel.check_permission(session.get('user_id'), session.get('selected_loc') or '', page_name, module_id=55)
    if not perm or not perm.get('AllowView'):
        flash('You do not have permission to access this page at this location.', 'danger')
        return redirect(url_for('main.index'))
    import re as _re
    safe_base = _re.sub(r'[^a-z0-9_]+', '_', page_name.lower().replace('[', '').replace(']', '')).strip('_')
    if not safe_base or '..' in page_name or '\\' in page_name:
        return render_template('academics/generic_page.html', title=page_name)
    template_name = safe_base + '.html'
    try:
        # Check if template exists in academics folder
        return render_template(f'academics/{template_name}', title=page_name)
    except Exception:
        return render_template('academics/generic_page.html', title=page_name)

@academics_bp.route('/activity_course_master', methods=['GET', 'POST'])
@permission_required('Activity Course Master')
def activity_course_master():
    if request.method == 'POST':
        action = request.form.get('action')
        if action == 'DELETE':
            if CourseActivityModel.delete_course_activity(request.form.get('id')):
                flash('Activity Course deleted successfully!', 'success')
            else:
                flash('Error deleting activity course.', 'danger')
        else:
            if CourseActivityModel.save_course_activity(request.form):
                flash('Activity Course saved successfully!', 'success')
            else:
                flash('Error saving activity course.', 'danger')
        return redirect(url_for('academics.activity_course_master'))

    page = request.args.get('page', 1, type=int)
    per_page = 10
    items, total = CourseActivityModel.get_course_activities(page=page, per_page=per_page)
    
    pagination = {
        'page': page,
        'per_page': per_page,
        'total': total,
        'total_pages': math.ceil(total / per_page) if total else 1,
        'has_prev': page > 1,
        'has_next': page < (math.ceil(total / per_page) if total else 1)
    }
    
    page_range = get_pagination_range(page, pagination['total_pages'])

    lookups = {
        'sessions': InfrastructureModel.get_sessions(),
        'semesters': InfrastructureModel.get_all_semesters(),
        'activities': ActivityCertificateModel.get_activities(),
        'categories': CourseActivityModel.get_activity_categories()
    }
    
    return render_template('academics/activity_course_master.html', items=items, lookups=lookups, pagination=pagination, page_range=page_range)

@academics_bp.route('/activity_master', methods=['GET', 'POST'])
@permission_required('Activity Master')
def activity_master():
    if request.method == 'POST':
        action = request.form.get('action')
        if action == 'DELETE':
            if ActivityCertificateModel.delete_activity(request.form.get('id')):
                flash('Activity deleted successfully!', 'success')
            else:
                flash('Error deleting activity.', 'danger')
        else:
            if ActivityCertificateModel.save_activity(request.form):
                flash('Activity saved successfully!', 'success')
            else:
                flash('Error saving activity.', 'danger')
        return redirect(url_for('academics.activity_master'))

    page = request.args.get('page', 1, type=int)
    per_page = 10
    items, total = ActivityCertificateModel.get_activities_paginated(page=page, per_page=per_page)
    
    pagination = {
        'page': page,
        'per_page': per_page,
        'total': total,
        'total_pages': math.ceil(total / per_page) if total else 1,
        'has_prev': page > 1,
        'has_next': page < (math.ceil(total / per_page) if total else 1)
    }
    
    page_range = get_pagination_range(page, pagination['total_pages'])
    
    return render_template('academics/activity_master.html', items=items, pagination=pagination, page_range=page_range)

@academics_bp.route('/api/get_activity_course_details/<int:ca_id>')
def get_activity_course_details_api(ca_id):
    details = CourseActivityModel.get_course_activity_details(ca_id)
    from app.utils import clean_json_data
    return jsonify(clean_json_data(details))

@academics_bp.route('/package_master', methods=['GET', 'POST'])
@permission_required('Package Master')
def package_master():
    if request.method == 'POST':
        action = request.form.get('action')
        if action == 'DELETE':
            if PackageMasterModel.delete_package(request.form.get('id')):
                flash('Package deleted successfully!', 'success')
            else:
                flash('Error deleting package.', 'danger')
        else:
            if PackageMasterModel.save_package(request.form):
                flash('Package saved successfully!', 'success')
            else:
                flash('Error saving package.', 'danger')
        return redirect(url_for('academics.package_master'))

    page = request.args.get('page', 1, type=int)
    per_page = 10
    filters = {
        'degree_id': request.args.get('degree_id', ''),
        'package_name': request.args.get('package_name', '')
    }
    items, total = PackageMasterModel.get_packages(page=page, per_page=per_page, filters=filters)
    
    pagination = {
        'page': page,
        'per_page': per_page,
        'total': total,
        'total_pages': math.ceil(total / per_page) if total else 1,
        'has_prev': page > 1,
        'has_next': page < (math.ceil(total / per_page) if total else 1)
    }
    
    page_range = get_pagination_range(page, pagination['total_pages'])

    lookups = {
        'degrees': AcademicsModel.get_all_degrees(),
        'semesters': InfrastructureModel.get_all_semesters(),
        'sessions': InfrastructureModel.get_sessions(),
        'courses': DB.fetch_all("SELECT pk_courseid as id, coursecode + ' - ' + coursename as name FROM SMS_Course_Mst ORDER BY coursecode")
    }
    
    return render_template('academics/package_master.html', items=items, lookups=lookups, filters=filters, pagination=pagination, page_range=page_range)

@academics_bp.route('/api/get_degree_semesters/<int:degree_id>')
def get_degree_semesters_api(degree_id):
    from app.models.academics import InfrastructureModel
    from app.utils import clean_json_data
    semesters = DB.fetch_all("""
        SELECT DISTINCT
            S.pk_semesterid AS id,
            LTRIM(RTRIM(S.semester_roman)) AS name,
            S.pk_semesterid,
            LTRIM(RTRIM(S.semester_roman)) AS semester_roman,
            LTRIM(RTRIM(S.semester_char)) AS semester_char,
            S.semesterorder,
            S.fk_degreeyearid
        FROM SMS_DegreeCycle_Mst C
        INNER JOIN SMS_Semester_Mst S ON C.fk_semesterid = S.pk_semesterid
        WHERE C.fk_degreeid = ?
        ORDER BY S.semesterorder
    """, [degree_id])
    if not semesters:
        semesters = InfrastructureModel.get_all_semesters_full()
    return jsonify(clean_json_data(semesters))
@academics_bp.route('/api/get_package_details/<int:pid>')
def get_package_details_api(pid):
    details = PackageMasterModel.get_package_details(pid)
    from app.utils import clean_json_data
    return jsonify(clean_json_data(details))

@academics_bp.route('/board_master', methods=['GET', 'POST'])
@permission_required('Board Master')
def board_master():
    if request.method == 'POST':
        action = request.form.get('action')
        if action == 'DELETE':
            if BoardMasterModel.delete_board(request.form.get('id')):
                flash('Board deleted successfully!', 'success')
            else:
                flash('Error deleting board.', 'danger')
        else:
            if BoardMasterModel.save_board(request.form):
                flash('Board saved successfully!', 'success')
            else:
                flash('Error saving board.', 'danger')
        return redirect(url_for('academics.board_master'))

    page = request.args.get('page', 1, type=int)
    per_page = 10
    items, total = BoardMasterModel.get_boards(page=page, per_page=per_page)
    
    pagination = {
        'page': page,
        'per_page': per_page,
        'total': total,
        'total_pages': math.ceil(total / per_page) if total else 1,
        'has_prev': page > 1,
        'has_next': page < (math.ceil(total / per_page) if total else 1)
    }
    
    page_range = get_pagination_range(page, pagination['total_pages'])
    
    return render_template('academics/board_master.html', items=items, pagination=pagination, page_range=page_range)

@academics_bp.route('/certificates_master', methods=['GET', 'POST'])
@permission_required('Certificates Master')
def certificates_master():
    if request.method == 'POST':
        action = request.form.get('action')
        if action == 'DELETE':
            if CertificateMasterModel.delete_certificate(request.form.get('id')):
                flash('Certificate deleted successfully!', 'success')
            else:
                flash('Error deleting certificate.', 'danger')
        else:
            if CertificateMasterModel.save_certificate(request.form):
                flash('Certificate saved successfully!', 'success')
            else:
                flash('Error saving certificate.', 'danger')
        return redirect(url_for('academics.certificates_master'))

    page = request.args.get('page', 1, type=int)
    per_page = 10
    items, total = CertificateMasterModel.get_certificates(page=page, per_page=per_page)
    
    pagination = {
        'page': page,
        'per_page': per_page,
        'total': total,
        'total_pages': math.ceil(total / per_page) if total else 1,
        'has_prev': page > 1,
        'has_next': page < (math.ceil(total / per_page) if total else 1)
    }
    
    page_range = get_pagination_range(page, pagination['total_pages'])
    
    return render_template('academics/certificates_master.html', items=items, pagination=pagination, page_range=page_range)

@academics_bp.route('/syllabus_creation', methods=['GET', 'POST'])
@permission_required('Syllabus Creation [Master]')
def syllabus_creation():
    if request.method == 'POST':
        action = request.form.get('action')
        if action == 'SAVE':
            if SyllabusModel.save_syllabus(request.form):
                flash('Syllabus saved successfully!', 'success')
            else:
                flash('Error saving syllabus.', 'danger')
        return redirect(url_for('academics.syllabus_creation'))

    sessions = InfrastructureModel.get_sessions()
    degrees = AcademicsModel.get_all_degrees()

    return render_template('academics/syllabus_creation.html',
                           sessions=sessions,
                           degrees=degrees)

@academics_bp.route('/api/get_syllabus_courses', methods=['POST'])
def get_syllabus_courses_api():
    filters = request.json
    courses = SyllabusModel.get_syllabus_courses(filters)
    return jsonify(clean_json_data(courses))

@academics_bp.route('/api/get_syllabus', methods=['POST'])
def get_syllabus_api():
    data = request.json
    syllabus = SyllabusModel.get_syllabus(data.get('degree_id'), data.get('session_from'), data.get('session_to'), data.get('course_id'))
    return jsonify({'syllabus': syllabus})
@academics_bp.route('/course_detail_report', methods=['GET', 'POST'])
@permission_required('Course Detail Report')
def course_detail_report():
    if request.method == 'POST':
        rpt_format = request.form.get('rpt_format', '3')  # 1: Word, 2: Excel, 3: PDF
        filters = {
            'session_from': request.form.get('session_from'),
            'session_upto': request.form.get('session_upto'),
            'degree_id': request.form.get('degree_id'),
            'dept_id': request.form.get('dept_id'),
            'semester_id': request.form.get('semester_id'),
            'year_id': request.form.get('year_id'),
            'rpt_format': rpt_format,
        }

        data = CourseModel.get_course_report_data(filters)

        filter_names = {
            'session': DB.fetch_scalar("SELECT sessionname FROM SMS_AcademicSession_Mst WHERE pk_sessionid = ?", [filters['session_from']]) if filters.get('session_from') and str(filters['session_from']) != '0' else 'All',
            'degree': DB.fetch_scalar("SELECT degreename FROM SMS_Degree_Mst WHERE pk_degreeid = ?", [filters['degree_id']]) if filters.get('degree_id') and str(filters['degree_id']) != '0' else 'All',
            'year': DB.fetch_scalar("SELECT degreeyear_char FROM SMS_DegreeYear_Mst WHERE pk_degreeyearid = ?", [filters['year_id']]) if filters.get('year_id') and str(filters['year_id']) != '0' else 'All',
            'semester': DB.fetch_scalar("SELECT semester_roman FROM SMS_Semester_Mst WHERE pk_semesterid = ?", [filters['semester_id']]) if filters.get('semester_id') and str(filters['semester_id']) != '0' else 'All',
        }

        if rpt_format == '2':  # Excel Format
            if not data:
                flash('No data found for selected filters', 'warning')
                return redirect(url_for('academics.course_detail_report'))
            from app.blueprints.budget_reports_pdf import build_styled_excel_bytes
            from app.security import safe_excel_cell
            col_spec = [
                ('coursecode', 'Course Code'), ('coursename', 'Course Name'),
                ('crhr_theory', 'Cr Hr Theory'), ('crhr_practical', 'Cr Hr Practical'),
                ('total_crhr', 'Total Credits'), ('coursetype', 'Course Type'),
                ('dept_name', 'Department'), ('degreename', 'Degree'),
                ('semester_roman', 'Semester'), ('compulsory', 'Compulsory'),
                ('status', 'Status'), ('session_from', 'Session From'), ('session_upto', 'Session Upto'),
            ]
            headers_xl = ['S.No.'] + [lbl for _, lbl in col_spec]
            rows_xl = [
                [i] + [safe_excel_cell(r.get(k, '')) for k, _ in col_spec]
                for i, r in enumerate(data, 1)
            ]
            sub_txt = f"Session: {filter_names['session']} | Degree: {filter_names['degree']} | Year: {filter_names['year']} | Semester: {filter_names['semester']}"
            raw_xl = build_styled_excel_bytes(
                headers=headers_xl,
                rows=rows_xl,
                title='COURSE DETAIL REPORT',
                subtitle=sub_txt,
                sheet_name='CourseDetails',
            )
            response = make_response(raw_xl)
            response.headers['Content-Type'] = 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet'
            response.headers['Content-Disposition'] = 'attachment; filename=Course_Detail_Report.xlsx'
            return response

        elif rpt_format == '1':  # Word Format (.doc)
            from html import escape as html_esc
            subtitle_txt = f"Courses For Session {filter_names['session']}, Degree {filter_names['degree']}, Year {filter_names['year']}, Semester {filter_names['semester']}"
            rows_html = []
            for i, row in enumerate(data, 1):
                rows_html.append(
                    f"<tr>"
                    f"<td align='center'>{i}</td>"
                    f"<td>{html_esc(str(row.get('coursecode') or ''))}</td>"
                    f"<td>{html_esc(str(row.get('coursename') or ''))}</td>"
                    f"<td align='center'>{html_esc(str(row.get('crhr_theory') if row.get('crhr_theory') is not None else 0))}</td>"
                    f"<td align='center'>{html_esc(str(row.get('crhr_practical') if row.get('crhr_practical') is not None else 0))}</td>"
                    f"</tr>"
                )
            if not rows_html:
                rows_html.append("<tr><td colspan='5' align='center'>No records found.</td></tr>")
            doc_html = (
                "<html><head><meta charset='utf-8'><style>"
                "body{font-family:Verdana,Arial,sans-serif;font-size:10pt;}"
                "h2,h4{text-align:center;margin:4px 0;}"
                "table{width:100%;border-collapse:collapse;margin-top:12px;}"
                "th,td{border:1px solid #000;padding:4px 6px;font-size:9pt;}"
                "th{background:#f0f0f0;}"
                "</style></head><body>"
                "<h2>CHAUDHARY CHARAN SINGH HARYANA AGRICULTURAL UNIVERSITY, HISAR</h2>"
                "<h4>COURSE DETAIL REPORT</h4>"
                f"<p style='text-align:center;'>{html_esc(subtitle_txt)}</p>"
                "<table><thead><tr>"
                "<th>S.No.</th><th>Course Code</th><th>Course Name</th><th>Cr Hr Theory</th><th>Cr Hr Practical</th>"
                "</tr></thead><tbody>" + "".join(rows_html) + "</tbody></table>"
                "</body></html>"
            )
            response = make_response(doc_html.encode('utf-8'))
            response.headers['Content-Type'] = 'application/msword; charset=utf-8'
            response.headers['Content-Disposition'] = 'attachment; filename=Course_Detail_Report.doc'
            return response

        else:  # '3' PDF Format (Exact Crystal Reports Engine with TrueType Verdana/Arial + logo.png)
            from app.report_engine import generate_crystal_pdf
            subtitle_txt = f"Courses For Session {filter_names['session']}, Degree {filter_names['degree']}, Year {filter_names['year']}, Semester {filter_names['semester']}"
            pdf_rows = [
                [
                    str(i),
                    str(row.get('coursecode') or ''),
                    str(row.get('coursename') or ''),
                    str(row.get('crhr_theory') if row.get('crhr_theory') is not None else 0),
                    str(row.get('crhr_practical') if row.get('crhr_practical') is not None else 0),
                ]
                for i, row in enumerate(data, 1)
            ]
            pdf_buf = generate_crystal_pdf(
                title='COURSE DETAIL REPORT',
                subtitle=subtitle_txt,
                filters_meta={
                    'Session': filter_names['session'],
                    'Degree': filter_names['degree'],
                    'Year': filter_names['year'],
                    'Semester': filter_names['semester'],
                },
                headers=['S.No.', 'Course Code', 'Course Name', 'Cr Hr Theory', 'Cr Hr Practical'],
                rows=pdf_rows,
                landscape_mode=False,
                right_align_cols={3, 4},
                signature_labels=['REGISTRAR', 'DIRECTOR OF ACADEMICS AND RESEARCH'],
                page_size='A4',
                show_logo=True,
                col_width_ratios=[0.08, 0.20, 0.48, 0.12, 0.12],
            )
            response = make_response(pdf_buf.getvalue())
            response.headers['Content-Type'] = 'application/pdf'
            response.headers['Content-Disposition'] = 'inline; filename=Course_Detail_Report.pdf'
            return response

    sessions = InfrastructureModel.get_sessions()
    degrees = AcademicsModel.get_all_degrees()
    years = AcademicsModel.get_degree_years()
    semesters = InfrastructureModel.get_all_semesters()
    return render_template('academics/course_detail_report.html',
                           sessions=sessions, degrees=degrees, years=years, semesters=semesters)

@academics_bp.route('/api/get_degree_details/<int:degree_id>')
def get_degree_details_api(degree_id):
    # Returns minsem, maxsem, type (UG/PG), isdepartmentreq
    sql = """
    SELECT d.minsem, d.maxsem, dt.degreetype, d.isdepartmentreq, dt.isug
    FROM SMS_Degree_Mst d
    LEFT JOIN SMS_DegreeType_Mst dt ON d.fk_degreetypeid = dt.pk_degreetypeid
    WHERE d.pk_degreeid = ?
    """
    row = DB.fetch_one(sql, [degree_id])
    if row:
        return jsonify(row)
    return jsonify({})

@academics_bp.route('/api/degree/<int:degree_id>/branches')
def get_degree_branches_api(degree_id):
    college_id = request.args.get('college_id', type=int)
    unscoped = request.args.get('unscoped') == '1'
    if college_id:
        branches = AcademicsModel.get_college_degree_specializations(college_id, degree_id, scope_for_user=False)
        if not branches:
            branches = AcademicsModel.get_degree_branches(degree_id, scope_for_user=False)
        if not unscoped:
            branches = AcademicsModel.filter_branches_for_current_user(branches)
    else:
        branches = AcademicsModel.get_degree_branches(degree_id, scope_for_user=(not unscoped))
    from app.utils import clean_json_data
    return jsonify(clean_json_data(branches))

@academics_bp.route('/api/college/<int:college_id>/degree/<int:degree_id>/specializations')
def get_college_degree_specializations_api(college_id, degree_id):
    # Try the specific college-degree mapping first (unscoped during fallback resolution)
    branches = AcademicsModel.get_college_degree_specializations(college_id, degree_id, scope_for_user=False)
    if not branches:
        # Fallback to degree branches
        branches = AcademicsModel.get_degree_branches(degree_id, scope_for_user=False)
    if not branches:
        # Final fallback: return all branches to ensure the dropdown works
        from app.db import DB
        branches = DB.fetch_all("SELECT Pk_BranchId as id, Branchname as name, fk_deptidDdo FROM SMS_BranchMst ORDER BY Branchname")
    # Apply HOD department-to-specialization scoping after fallback resolution
    branches = AcademicsModel.filter_branches_for_current_user(branches)
    from app.utils import clean_json_data
    return jsonify(clean_json_data(branches))

@academics_bp.route('/api/college/<int:college_id>/degree/<int:degree_id>/branches')
def get_college_degree_branches_api(college_id, degree_id):
    branches = AcademicsModel.get_college_degree_specializations(college_id, degree_id, scope_for_user=False)
    if not branches:
        branches = AcademicsModel.get_degree_branches(degree_id, scope_for_user=False)
    branches = AcademicsModel.filter_branches_for_current_user(branches or [])
    from app.utils import clean_json_data
    return jsonify(clean_json_data(branches or []))

@academics_bp.route('/api/student_courses/<int:sid>')
def get_student_courses_api(sid):
    session_id = request.args.get('session_id', type=int)
    params = [sid]
    sess_sql = ""
    if session_id:
        sess_sql = " AND A.fk_dgacasessionid = ?"
        params.append(session_id)
    rows = DB.fetch_all(f"""
        SELECT A.Pk_stucourseallocid,
               C.coursecode AS CourseCode,
               C.coursename AS CourseName,
               ISNULL(C.crhr_theory, 0) AS crhrth,
               ISNULL(C.crhr_practical, 0) AS crhrpr,
               ISNULL(CT.coursetype, '') AS coursetype,
               CASE WHEN ISNULL(SW.Teacher_AprrovalStatus, 0) = 1 THEN 'A' ELSE 'P' END AS Teacher_AprrovalStatus
        FROM SMS_StuCourseAllocation A
        INNER JOIN SMS_Course_Mst C ON A.fk_courseid = C.pk_courseid
        LEFT JOIN SMS_CourseType_Mst CT ON C.fk_coursetypeid = CT.pk_coursetypeid
        LEFT JOIN SMS_StuCourseAllocation_Approval_staffwise SW ON SW.fk_stucourseallocid = A.Pk_stucourseallocid
        WHERE A.fk_sturegid = ? {sess_sql}
        ORDER BY C.coursecode
    """, params)
    from app.utils import clean_json_data
    return jsonify(clean_json_data(rows or []))

@academics_bp.route('/api/approve_courses', methods=['POST'])
def approve_student_courses_api():
    if 'user_id' not in session:
        return jsonify({'success': False, 'error': 'Unauthorized'}), 401
    sid = request.form.get('student_id', type=int)
    session_id = request.form.get('session_id', type=int)
    if not sid:
        return jsonify({'success': False, 'error': 'Missing student_id'}), 400
    emp_id = session.get('emp_id')
    params = [emp_id, sid]
    sess_sql = ""
    if session_id:
        sess_sql = " AND fk_dgacasessionid = ?"
        params.append(session_id)
    DB.execute(f"""
        UPDATE SMS_StuCourseAllocation_Approval_staffwise
        SET Teacher_AprrovalStatus = 1, fk_Teaid = ?, lastupdated_teacher = GETDATE()
        WHERE fk_sturegid = ? {sess_sql}
    """, params)
    return jsonify({'success': True})

@academics_bp.route('/api/student/<int:sid>/courses')
def get_student_courses_by_category_api(sid):
    cat_id = request.args.get('category', type=int)
    stu = DB.fetch_one("SELECT fk_degreeid, fk_branchid FROM SMS_Student_Mst WHERE pk_sid = ?", [sid])
    params = []
    where = ["ISNULL(C.isobsolete, 0) = 0"]
    if cat_id:
        where.append("C.fk_coursetypeid = ?")
        params.append(cat_id)
    if stu and stu.get('fk_degreeid'):
        where.append("""(
            C.fk_degreecycleid IN (SELECT pk_degreecycleid FROM SMS_DegreeCycle_Mst WHERE fk_degreeid = ?)
            OR C.fk_degreecycleid IS NULL
        )""")
        params.append(stu['fk_degreeid'])
    rows = DB.fetch_all(f"""
        SELECT DISTINCT TOP 500
               C.pk_courseid AS id,
               LTRIM(RTRIM(ISNULL(C.coursecode, ''))) AS code,
               LTRIM(RTRIM(ISNULL(C.coursename, ''))) AS name,
               CAST(ISNULL(C.crhr_theory, 0) + ISNULL(C.crhr_practical, 0) AS VARCHAR(20)) AS credits
        FROM SMS_Course_Mst C
        WHERE {' AND '.join(where)}
        ORDER BY LTRIM(RTRIM(ISNULL(C.coursecode, '')))
    """, params)
    from app.utils import clean_json_data
    return jsonify(clean_json_data(rows or []))

@academics_bp.route('/api/degree/<int:degree_id>/departments')
def get_degree_departments_api(degree_id):
    college_id = request.args.get('college_id', type=int)
    if college_id:
        depts = AcademicsModel.get_college_degree_specializations(college_id, degree_id, scope_for_user=False)
        if not depts:
            depts = AcademicsModel.get_degree_departments(degree_id, scope_for_user=False)
        depts = AcademicsModel.filter_branches_for_current_user(depts)
    else:
        depts = AcademicsModel.get_degree_departments(degree_id)
    from app.utils import clean_json_data
    return jsonify(clean_json_data(depts))

@academics_bp.route('/api/get_semesters_range/<int:min_sem>/<int:max_sem>')
def get_semesters_range_api(min_sem, max_sem):
    sql = "SELECT pk_semesterid, semester_roman, semester_char FROM SMS_Semester_Mst WHERE semesterorder BETWEEN ? AND ? ORDER BY semesterorder"
    rows = DB.fetch_all(sql, [min_sem, max_sem])
    from app.utils import clean_json_data
    return jsonify(clean_json_data(rows))

@academics_bp.route('/api/get_semester_year/<int:semester_id>')
def get_semester_year_api(semester_id):
    sql = """
    SELECT dy.degreeyear_char, dy.pk_degreeyearid
    FROM SMS_Semester_Mst s
    INNER JOIN SMS_DegreeYear_Mst dy ON s.fk_degreeyearid = dy.pk_degreeyearid
    WHERE s.pk_semesterid = ?
    """
    row = DB.fetch_one(sql, [semester_id])
    from app.utils import clean_json_data
    return jsonify(clean_json_data(row if row else {}))

@academics_bp.route('/api/get_courses_filtered')
def get_courses_filtered_api():
    filters = {
        'degree_id': request.args.get('degree_id'),
        'semester_id': request.args.get('semester_id'),
        'branch_id': request.args.get('branch_id'),
        'session_id': request.args.get('session_id')
    }
    courses = CourseModel.get_courses_filtered(filters)
    from app.utils import clean_json_data
    return jsonify(clean_json_data(courses))

@academics_bp.route('/api/get_exam_configs')
def get_exam_configs_api():
    degree_id = request.args.get('degree_id', type=int)
    session_id = request.args.get('session_id', type=int)
    semester_id = request.args.get('semester_id', type=int)
    if not degree_id:
        return jsonify([])
    configs = CourseAllocationModel.get_exam_configs(degree_id, session_id, semester_id)
    return jsonify(clean_json_data(configs))

@academics_bp.route('/api/get_batches')
def get_batches_with_type_api():
    college_id = request.args.get('college_id', type=int)
    degree_id = request.args.get('degree_id', type=int)
    semester_id = request.args.get('semester_id', type=int)
    session_id = request.args.get('session_id', type=int)
    type_tp = request.args.get('type_tp') or 'T'
    if not college_id or not degree_id or not semester_id:
        return jsonify([])
    batches = BatchModel.get_batches(college_id, degree_id, semester_id, type_tp, session_id=session_id)
    return jsonify(clean_json_data(batches))

@academics_bp.route('/api/get_all_departments')
def get_all_departments_api():
    depts = DB.fetch_all("SELECT Pk_BranchId as id, Branchname as name FROM SMS_BranchMst ORDER BY Branchname")
    return jsonify(depts)

@academics_bp.route('/minor_advisor', methods=['GET', 'POST'])
@permission_required('Member of Minor and supporting')
def minor_advisor():
    if request.method == 'POST':
        action = request.form.get('action')
        sid = request.form.get('sid')
        advisor_id = request.form.get('advisor_id')
        role_id = request.form.get('role_id')
        user_id = session['user_id']

        if action == 'SUBMIT' and sid:
            DB.execute("UPDATE SMS_Advisory_Committee_Mst SET submitdate = GETDATE() WHERE fk_stid = ?", [sid])
            flash('Committee submitted successfully!', 'success')
            return redirect(url_for('academics.minor_advisor', **request.args))

        if sid and advisor_id and role_id:
            # Upsert into unified committee structure
            mst = DB.fetch_one("SELECT pk_adcid FROM SMS_Advisory_Committee_Mst WHERE fk_stid = ?", [sid])
            if not mst:
                stu = DB.fetch_one("SELECT fk_collegeid, fk_adm_session, fk_degreeid, fk_branchid FROM SMS_Student_Mst WHERE pk_sid=?", [sid])
                if stu:
                    res = DB.execute("""
                        INSERT INTO SMS_Advisory_Committee_Mst (fk_colgid, fk_sessionid, fk_degreeid, fk_branchid, fk_stid, createdby, creationdate, approvalstatus)
                        VALUES (?, ?, ?, ?, ?, ?, GETDATE(), 'P')
                    """, [stu['fk_collegeid'], stu['fk_adm_session'], stu['fk_degreeid'], stu['fk_branchid'], sid, user_id])
                    mst = DB.fetch_one("SELECT pk_adcid FROM SMS_Advisory_Committee_Mst WHERE fk_stid = ?", [sid])

            if mst:
                adcid = mst['pk_adcid']
                DB.execute("DELETE FROM SMS_Advisory_Committee_Dtl WHERE fk_adcid=? AND fk_statusid=?", [adcid, role_id])
                DB.execute("INSERT INTO SMS_Advisory_Committee_Dtl (fk_adcid, fk_statusid, fk_empid) VALUES (?, ?, ?)",
                           [adcid, role_id, advisor_id])
                if action == 'UPDATE':
                    flash('Committee member updated successfully!', 'success')
                else:
                    flash('Committee member assigned successfully!', 'success')
            else:
                flash('Error creating advisory master.', 'danger')
        return redirect(url_for('academics.minor_advisor', **request.args))
    college_id = request.args.get('college_id')
    loc_id = session.get('selected_loc')
    colleges = DB.fetch_all("SELECT pk_collegeid as id, collegename as name FROM SMS_College_Mst WHERE fk_locid = ? ORDER BY collegename", [loc_id]) if loc_id else AcademicsModel.get_colleges_simple()
    
    if not college_id and colleges:
        college_id = str(colleges[0]['id'])

    session_id = request.args.get('session_id')
    if not session_id:
        curr_session = InfrastructureModel.get_current_session_id()
        session_id = str(curr_session) if curr_session else None

    degree_id = request.args.get('degree_id')
    branch_id = request.args.get('branch_id')
    page = request.args.get('page', 1, type=int)
    per_page = 10
    
    students = []
    total_students = 0
    user_id = session.get('user_id')
    emp_id = (session.get('emp_id') or '').strip()
    from app.security import is_portal_admin
    advisor_emp_filter = emp_id if (emp_id and not is_portal_admin(user_id)) else None
    session_id_f = request.args.get('session_id_f')
    if college_id:
        filters = {
            'college_id': college_id,
            'session_id': session_id_f,
            'degree_id': degree_id,
            'branch_id': branch_id,
            'major_advisor_emp_id': advisor_emp_filter,
            'only_with_advisory': True,
        }
        students, total_students = AdvisoryModel.get_students_for_advisory(filters, page=page, per_page=per_page)

    import math
    total_pages_m = math.ceil(total_students / per_page) if total_students else 1
    pagination = {
        'page': page,
        'per_page': per_page,
        'total': total_students,
        'total_pages': total_pages_m,
        'has_prev': page > 1,
        'has_next': page < total_pages_m
    }
    page_range = get_pagination_range(page, total_pages_m)

    lookups = {
        'colleges': colleges,
        'sessions': InfrastructureModel.get_sessions(),
        'degrees': AcademicsModel.get_college_pg_degrees(college_id) if college_id else [],
        'branches': AcademicsModel.get_college_degree_specializations(college_id, degree_id) if (college_id and degree_id and str(degree_id) != '0') else [],
        'employees': DB.fetch_all("SELECT E.pk_empid as id, E.empname + ' || ' + ISNULL(E.empcode, '') + ' (' + ISNULL(D.description, 'No Dept') + ')' as name FROM SAL_Employee_Mst E LEFT JOIN Department_Mst D ON E.fk_deptid = D.pk_deptid WHERE E.employeeleftstatus = 'N' ORDER BY E.empname")
    }

    active_filters = {
        'college_id': college_id,
        'session_id': session_id,
        'degree_id': degree_id,
        'branch_id': branch_id
    }
    
    return render_template('academics/minor_advisor.html',
                           lookups=lookups,
                           students=clean_json_data(students),
                           grid_students=clean_json_data(students),
                           pagination=pagination,
                           page_range=page_range,
                           filters=active_filters)
@academics_bp.route('/minor_advisor_report/<int:sid>')
@permission_required('Member of Minor and supporting')
def minor_advisor_report(sid):
    from flask import make_response
    from app.utils_pdf import generate_advisory_committee_report
    
    # 1. Fetch Student Details
    stu_query = """
        SELECT S.fullname, S.AdmissionNo, S.enrollmentno, 
               CLG.collegename, DEPT.description as department_name,
               B_MAJ.Branchname as major_name, B_MIN.Branchname as minor_name, B_SUP.Branchname as supporting_name,
               ACM.hod_date, ACM.Collegedean_date, ACM.deanpgs_date,
               E_HOD.empname as hod_name, E_DEAN.empname as dean_name, E_PGS.empname as deanpgs_name
        FROM SMS_Student_Mst S
        LEFT JOIN SMS_College_Mst CLG ON S.fk_collegeid = CLG.pk_collegeid
        LEFT JOIN SMS_stuDiscipline_dtl SD ON S.pk_sid = SD.fk_sturegid
        LEFT JOIN SMS_BranchMst B_MAJ ON SD.fk_desciplineidMajor = B_MAJ.Pk_BranchId
        LEFT JOIN Department_Mst DEPT ON B_MAJ.fk_deptidDdo = DEPT.pk_deptid
        LEFT JOIN SMS_BranchMst B_MIN ON SD.fk_desciplineidMinor = B_MIN.Pk_BranchId
        LEFT JOIN SMS_BranchMst B_SUP ON SD.fk_desciplineidSupporting = B_SUP.Pk_BranchId
        LEFT JOIN SMS_Advisory_Committee_Mst ACM ON S.pk_sid = ACM.fk_stid
        LEFT JOIN SAL_Employee_Mst E_HOD ON ACM.hod_id = E_HOD.pk_empid
        LEFT JOIN SAL_Employee_Mst E_DEAN ON ACM.collegedean_id = E_DEAN.pk_empid
        LEFT JOIN SAL_Employee_Mst E_PGS ON ACM.deanpgs_id = E_PGS.pk_empid
        WHERE S.pk_sid = ?
    """
    student_info = DB.fetch_one(stu_query, [sid])
    if not student_info:
        flash("Student not found for report.", "danger")
        return redirect(url_for('academics.minor_advisor'))

    # 2. Fetch Committee Details
    com_query = """
        SELECT ACD.*, E.empname + ' || ' + ISNULL(E.empcode, '') as advisor_name,
               DEPT.description as department, DESG.designation,
               (SELECT TOP 1 B.Branchname FROM SMS_BranchMst B WHERE B.fk_deptidDdo = E.fk_deptid) as specialization,
               CASE ACD.fk_statusid
                    WHEN 1 THEN 'Major Advisor' WHEN 2 THEN 'Co-Advisor'
                    WHEN 3 THEN 'Member From Minor Subject' WHEN 4 THEN 'Member From Supporting Subject'
                    WHEN 5 THEN 'Dean PGS Nominee' WHEN 6 THEN 'Member From Major Subject'
                    ELSE 'Member'
               END as role_name
        FROM SMS_Advisory_Committee_Dtl ACD
        INNER JOIN SMS_Advisory_Committee_Mst ACM ON ACD.fk_adcid = ACM.pk_adcid
        INNER JOIN SAL_Employee_Mst E ON ACD.fk_empid = E.pk_empid
        LEFT JOIN Department_Mst DEPT ON E.fk_deptid = DEPT.pk_deptid
        LEFT JOIN SAL_Designation_Mst DESG ON E.fk_desgid = DESG.pk_desgid
        WHERE ACM.fk_stid = ?
    """
    committee_data = DB.fetch_all(com_query, [sid])
    
    buffer = generate_advisory_committee_report(student_info, committee_data)
    response = make_response(buffer.getvalue())
    response.headers['Content-Type'] = 'application/pdf'
    response.headers['Content-Disposition'] = f'attachment; filename=Committee_Report_{sid}.pdf'
    return response

@academics_bp.route('/api/student/<int:sid>/advisory_committee')
def get_student_advisory_committee_api(sid):
    info = AdvisoryModel.get_student_advisory_committee(sid)
    if not info:
        return jsonify({'error': 'Not found'}), 404
    return jsonify(clean_json_data(info))

@academics_bp.route('/api/student/<int:sid>/specializations')
def get_student_specializations_api(sid):
    # Fetch Disciplines (Major, Minor, Supporting)
    disc_sql = """
        SELECT fk_desciplineidMajor as major_id, fk_desciplineidMinor as minor_id, 
               fk_desciplineidSupporting as supporting_id
        FROM SMS_stuDiscipline_dtl
        WHERE fk_sturegid = ?
    """
    disc = DB.fetch_one(disc_sql, [sid])
    
    # Fetch Major Advisor (statusid = 1)
    adv_sql = """
        SELECT ACD.fk_empid as advisor_id
        FROM SMS_Advisory_Committee_Dtl ACD
        INNER JOIN SMS_Advisory_Committee_Mst ACM ON ACD.fk_adcid = ACM.pk_adcid
        WHERE ACM.fk_stid = ? AND ACD.fk_statusid = 1
    """
    adv = DB.fetch_one(adv_sql, [sid])
    
    res = {
        'major_id': disc['major_id'] if disc else None,
        'minor_id': disc['minor_id'] if disc else None,
        'supporting_id': disc['supporting_id'] if disc else None,
        'advisor_id': adv['advisor_id'] if adv else None
    }
    return jsonify(res)

@academics_bp.route('/api/student/<int:sid>/committee')
def get_student_committee_api(sid):
    filter_type = request.args.get('type', 'all')
    sql = """
        SELECT ACD.*, S.fullname as student_name, 
               E.empname + ' || ' + E.empcode as advisor_name,
               DESG.designation as designation, DEPT.description as department,
               B.Branchname as specialization,
               CASE ACD.fk_statusid
                    WHEN 1 THEN 'Major Advisor' WHEN 2 THEN 'Co-Advisor'
                    WHEN 3 THEN 'Member From Minor Subject' WHEN 4 THEN 'Member From Supporting Subject'
                    WHEN 5 THEN 'Dean PGS Nominee' WHEN 6 THEN 'Member From Major Subject'
                    ELSE 'Member'
               END as role_name
        FROM SMS_Advisory_Committee_Dtl ACD
        INNER JOIN SMS_Advisory_Committee_Mst ACM ON ACD.fk_adcid = ACM.pk_adcid
        INNER JOIN SMS_Student_Mst S ON ACM.fk_stid = S.pk_sid
        INNER JOIN SAL_Employee_Mst E ON ACD.fk_empid = E.pk_empid
        LEFT JOIN SAL_Designation_Mst DESG ON E.fk_desgid = DESG.pk_desgid
        LEFT JOIN Department_Mst DEPT ON E.fk_deptid = DEPT.pk_deptid
        LEFT JOIN SMS_BranchMst B ON S.fk_branchid = B.Pk_BranchId
        WHERE ACM.fk_stid = ?
    """
    if filter_type == 'major':
        sql += " AND ACD.fk_statusid = 1"
    elif filter_type == 'minor':
        sql += " AND ACD.fk_statusid != 5"
        
    sql += " ORDER BY ACD.fk_statusid"
    rows = DB.fetch_all(sql, [sid])
    return jsonify(clean_json_data(rows))

@academics_bp.route('/api/advisor/<string:advisor_id>/students')
def get_advisor_students_api(advisor_id):
    session_id = request.args.get('session_id')
    sql = """
        SELECT S.fullname, S.AdmissionNo, S.enrollmentno, DEG.degreename, B.Branchname
        FROM SMS_Advisory_Committee_Dtl ACD
        JOIN SMS_Advisory_Committee_Mst ACM ON ACD.fk_adcid = ACM.pk_adcid
        JOIN SMS_Student_Mst S ON ACM.fk_stid = S.pk_sid
        LEFT JOIN SMS_Degree_Mst DEG ON S.fk_degreeid = DEG.pk_degreeid
        LEFT JOIN SMS_BranchMst B ON S.fk_branchid = B.Pk_BranchId
        WHERE ACD.fk_empid = ?
    """
    params = [advisor_id]
    
    if session_id and session_id != '0':
        sql += " AND ACM.fk_sessionid = ?"
        params.append(session_id)
        
    sql += " ORDER BY S.fullname"
    
    rows = DB.fetch_all(sql, params)
    return jsonify(clean_json_data(rows))

@academics_bp.route('/specialization_assignment', methods=['GET', 'POST'])
@permission_required('Specialization Assignment')
def specialization_assignment():
    if request.method == 'POST':
        if AdvisoryModel.save_student_discipline(request.form, session['user_id']):
            flash('Specialization assigned successfully!', 'success')
        else:
            flash('Error assigning specialization. Please check all fields.', 'danger')
        return redirect(url_for('academics.specialization_assignment', **request.args))

    college_id = request.args.get('college_id')
    loc_id = session.get('selected_loc')
    colleges = DB.fetch_all("SELECT pk_collegeid as id, collegename as name FROM SMS_College_Mst WHERE fk_locid = ? ORDER BY collegename", [loc_id]) if loc_id else AcademicsModel.get_colleges_simple()

    if not college_id and colleges:
        college_id = str(colleges[0]['id'])

    session_id = request.args.get('session_id')
    if not session_id:
        curr_session = InfrastructureModel.get_current_session_id()
        session_id = str(curr_session) if curr_session else None

    degree_id = request.args.get('degree_id')
    branch_id = request.args.get('filter_branch_id')
    page = request.args.get('page', 1, type=int)
    per_page = 10

    students = []
    total_students = 0
    user_id = session.get('user_id')
    emp_id = (session.get('emp_id') or '').strip()
    from app.security import is_portal_admin
    hod_dept_ids = []
    hod_branch_ids = []
    if emp_id and not is_portal_admin(user_id):
        _dctx = AcademicsModel.get_hod_department_context(emp_id)
        hod_dept_ids = [d['id'] for d in _dctx.get('hr_departments', [])]
        hod_branch_ids = _dctx.get('branch_ids', [])

    session_id_f = request.args.get('session_id_f')
    if college_id:
        filters = {
            'college_id': college_id,
            'session_id': session_id_f,
            'degree_id': degree_id,
            'branch_id': branch_id,
            'dept_ids': hod_dept_ids if hod_dept_ids else None,
            'only_with_discipline': True,
        }
        students, total_students = AdvisoryModel.get_students_for_advisory(filters, page=page, per_page=per_page)

    import math
    total_pages_s = math.ceil(total_students / per_page) if total_students else 1
    pagination = {
        'page': page,
        'per_page': per_page,
        'total': total_students,
        'total_pages': total_pages_s,
        'has_prev': page > 1,
        'has_next': page < total_pages_s
    }
    page_range = get_pagination_range(page, total_pages_s)

    _sp_branches = AcademicsModel.get_college_degree_specializations(college_id, degree_id) if (college_id and degree_id and str(degree_id) != '0') else []
    if hod_branch_ids and AcademicsModel.get_user_specialization_scope() is not None:
        _hb_set = set(hod_branch_ids)
        _sp_branches = [b for b in _sp_branches if b.get('id') in _hb_set]

    lookups = {
        'colleges': colleges,
        'sessions': InfrastructureModel.get_sessions(),
        'degrees': AcademicsModel.get_college_pg_degrees(college_id) if college_id else [],
        'branches': _sp_branches,
        'all_branches': AcademicsModel.get_branches()
    }

    # Context info for grid labels
    degree_name = ''
    session_name = ''
    if degree_id:
        deg = next((d for d in lookups['degrees'] if str(d['id']) == str(degree_id)), None)
        degree_name = deg['name'] if deg else ''
    if session_id:
        sess = next((s for s in lookups['sessions'] if str(s['id']) == str(session_id)), None)
        session_name = sess['name'] if sess else ''

    active_filters = {
        'college_id': college_id,
        'session_id': session_id,
        'degree_id': degree_id,
        'filter_branch_id': branch_id
    }

    return render_template('academics/specialization_assignment.html',
                           lookups=lookups,
                           students=clean_json_data(students),
                           pagination=pagination,
                           page_range=page_range,
                           filters=active_filters,
                           degree_name=degree_name,
                           session_name=session_name)
@academics_bp.route('/admission_no_configuration', methods=['GET', 'POST'])
@permission_required('Admission No Configuration')
def admission_no_configuration():
    if request.method == 'POST':
        action = request.form.get('action')
        if action == 'DELETE':
            if AdmissionModel.delete_admission_config(request.form.get('id')):
                flash('Configuration deleted successfully!', 'success')
            else:
                flash('Error deleting configuration.', 'danger')
        else:
            if AdmissionModel.save_admission_config(request.form):
                flash('Configuration saved successfully!', 'success')
            else:
                flash('Error saving configuration.', 'danger')
        return redirect(url_for('academics.admission_no_configuration'))

    page = request.args.get('page', 1, type=int)
    per_page = 500
    loc_id = session.get('selected_loc')
    items, total = AdmissionModel.get_all_configs(page=page, per_page=per_page, loc_id=loc_id)
    
    pagination = {
        'page': page,
        'per_page': per_page,
        'total': total,
        'total_pages': math.ceil(total / per_page) if total else 1,
        'has_prev': page > 1,
        'has_next': page < (math.ceil(total / per_page) if total else 1)
    }
    
    page_range = get_pagination_range(page, pagination['total_pages'])

    if loc_id:
        colleges = DB.fetch_all("""
            SELECT pk_collegeid as id,
                   CASE WHEN ISNULL(collegecode, '') <> '' THEN LTRIM(RTRIM(collegename)) + ' ( ' + LTRIM(RTRIM(collegecode)) + ' )'
                        ELSE LTRIM(RTRIM(collegename)) END as name
            FROM SMS_College_Mst WHERE fk_locid = ? ORDER BY collegename
        """, [loc_id])
    else:
        colleges = AcademicsModel.get_colleges_simple()

    college_id = request.args.get('college_id')
    filters = {
        'college_id': college_id
    }
    lookups = {
        'colleges': colleges,
        'degrees': AcademicsModel.get_college_all_degrees(college_id) if college_id else AcademicsModel.get_all_degrees(),
        'sessions': InfrastructureModel.get_sessions()
    }
    
    return render_template('academics/admission_no_configuration.html', items=items, lookups=lookups, pagination=pagination, page_range=page_range, filters=filters)

@academics_bp.route('/api/admission/get_config')
def api_get_admission_config():
    college_id = request.args.get('college_id')
    degree_id = request.args.get('degree_id')
    session_id = request.args.get('session_id')
    if not all([college_id, degree_id, session_id]):
        return jsonify({'error': 'Missing parameters'}), 400

    configs = AdmissionModel.get_admission_configs_for_degree(college_id, degree_id, session_id)
    if configs:
        first = configs[0]
        seps = []
        seen = set()
        for c in configs:
            s = c.get('separator') or ''
            if s not in seen:
                seen.add(s)
                seps.append(s)
        return jsonify({
            'found': True,
            'prefix': first.get('prefix') or '',
            'suffix': first.get('suffix') or '',
            'separator': first.get('separator') or '',
            'separators': seps,
            'configs': configs,
        })
    return jsonify({'found': False, 'prefix': '', 'suffix': '', 'separator': '', 'separators': [], 'configs': []})

@academics_bp.route('/admission_no_generation', methods=['GET', 'POST'])
@permission_required('Admission No Generation')
def admission_no_generation():
    def _build_notification_export(students_list, rpt_format):
        from html import escape as html_esc
        from xml.sax.saxutils import escape as xml_esc
        ordered = sorted(
            students_list,
            key=lambda r: (
                len((r.get('enrollmentno') or r.get('AdmissionNo') or '').strip()),
                (r.get('enrollmentno') or r.get('AdmissionNo') or '').strip(),
                (r.get('fullname') or '').strip(),
            )
        )
        rows_out = [
            {
                'fullname': (r.get('fullname') or '').strip(),
                'reg_no': (r.get('manualRegno') or r.get('enrollmentno') or '').strip(),
                'adm_no': (r.get('enrollmentno') or r.get('AdmissionNo') or '').strip(),
            }
            for r in ordered
        ]
        if rpt_format == 'excel':
            import xlsxwriter
            out = io.BytesIO()
            wb = xlsxwriter.Workbook(out, {'in_memory': True})
            ws = wb.add_worksheet('Admission No Notification')
            bdr = {'border': 1, 'border_color': '#000000'}
            f_u = wb.add_format({'bold': True, 'font_size': 13, 'align': 'center', 'valign': 'vcenter', 'font_name': 'Verdana'})
            f_t = wb.add_format({'bold': True, 'font_size': 10.5, 'align': 'center', 'valign': 'vcenter', 'font_name': 'Verdana'})
            f_h = wb.add_format({'bold': True, 'font_size': 9.5, 'align': 'center', 'valign': 'vcenter', 'font_name': 'Verdana', **bdr})
            f_c = wb.add_format({'font_size': 9.5, 'align': 'center', 'valign': 'vcenter', 'font_name': 'Verdana', **bdr})
            f_l = wb.add_format({'font_size': 9.5, 'align': 'left', 'valign': 'vcenter', 'font_name': 'Verdana', **bdr})
            ws.merge_range(0, 0, 0, 3, 'CHAUDHARY CHARAN SINGH HARYANA AGRICULTURE UNIVERSITY', f_u)
            ws.merge_range(1, 0, 1, 3, 'ADMISSION NO. NOTIFICATION', f_t)
            for ci, h in enumerate(['S.No.', 'Student Name', 'Reg. No.', 'Admission No.']):
                ws.write(3, ci, h, f_h)
            ws.set_row(3, 24)
            for ci, w in enumerate([8, 34, 20, 24]):
                ws.set_column(ci, ci, w)
            for idx, r in enumerate(rows_out, 1):
                rr = 3 + idx
                ws.write(rr, 0, idx, f_c)
                ws.write(rr, 1, r['fullname'], f_l)
                ws.write(rr, 2, r['reg_no'], f_c)
                ws.write(rr, 3, r['adm_no'], f_c)
                ws.set_row(rr, 22)
            wb.close()
            out.seek(0)
            return send_file(out, as_attachment=True, download_name='Admission_No_Notification.xlsx',
                             mimetype='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet')

        if rpt_format == 'word':
            trs = ''.join(
                f"<tr><td align='center'>{idx}</td><td>{html_esc(r['fullname'])}</td>"
                f"<td align='center'>{html_esc(r['reg_no'])}</td><td align='center'>{html_esc(r['adm_no'])}</td></tr>"
                for idx, r in enumerate(rows_out, 1)
            )
            doc_html = (
                "<html><head><meta charset='utf-8'><style>"
                "body{font-family:Verdana,Arial,sans-serif;font-size:10pt;color:#000;}"
                "table{width:100%;border-collapse:collapse;margin-top:12px;}"
                "th,td{border:1px solid #000;padding:8px 6px;font-size:9.5pt;}"
                "th{font-weight:bold;text-align:center;background:#fff;}"
                "</style></head><body>"
                "<h3 style='text-align:center;margin:2px 0;'>CHAUDHARY CHARAN SINGH HARYANA<br/>AGRICULTURE UNIVERSITY</h3>"
                "<h4 style='text-align:center;margin:10px 0;'>ADMISSION NO. NOTIFICATION</h4>"
                "<table><thead><tr>"
                "<th width='9%'>S.No.</th><th width='37%'>Student Name</th>"
                "<th width='20%'>Reg. No.</th><th width='34%'>Admission No.</th>"
                f"</tr></thead><tbody>{trs}</tbody></table></body></html>"
            )
            resp = make_response(doc_html.encode('utf-8'))
            resp.headers['Content-Type'] = 'application/msword; charset=utf-8'
            resp.headers['Content-Disposition'] = 'attachment; filename="Admission_No_Notification.doc"'
            return resp

        from reportlab.lib.pagesizes import A4
        from reportlab.lib import colors
        from reportlab.lib.styles import ParagraphStyle
        from reportlab.lib.enums import TA_CENTER, TA_LEFT
        from reportlab.platypus import SimpleDocTemplate, Table, TableStyle, Paragraph, Spacer, Image as RLImage

        pdf_buf = io.BytesIO()
        doc = SimpleDocTemplate(pdf_buf, pagesize=A4, leftMargin=18, rightMargin=18, topMargin=18, bottomMargin=18, title='ADMISSION NO. NOTIFICATION')
        usable_w = A4[0] - 36
        st_univ = ParagraphStyle('univ', fontName='Helvetica-Bold', fontSize=14, leading=19, alignment=TA_LEFT, textColor=colors.black)
        st_sub = ParagraphStyle('sub', fontName='Helvetica-Bold', fontSize=11, leading=15, alignment=TA_CENTER, textColor=colors.black)
        st_th = ParagraphStyle('th', fontName='Helvetica-Bold', fontSize=10, leading=13, alignment=TA_CENTER, textColor=colors.black)
        st_td_l = ParagraphStyle('tdl', fontName='Helvetica', fontSize=10, leading=13, alignment=TA_LEFT, textColor=colors.black)
        st_td_c = ParagraphStyle('tdc', fontName='Helvetica', fontSize=10, leading=13, alignment=TA_CENTER, textColor=colors.black)
        story = []
        logo_path = os.path.join(current_app.root_path, 'static', 'images', 'logo.png')
        logo_flow = RLImage(logo_path, width=102, height=102) if os.path.exists(logo_path) else Paragraph('', st_univ)
        hdr_tbl = Table([[logo_flow, [
            Spacer(1, 10),
            Paragraph('CHAUDHARY CHARAN SINGH HARYANA<br/>AGRICULTURE UNIVERSITY', st_univ),
            Spacer(1, 22),
            Paragraph('ADMISSION NO. NOTIFICATION', st_sub),
        ]]], colWidths=[116, usable_w - 116])
        hdr_tbl.setStyle(TableStyle([
            ('VALIGN', (0, 0), (-1, -1), 'TOP'),
            ('LEFTPADDING', (0, 0), (-1, -1), 0), ('RIGHTPADDING', (0, 0), (-1, -1), 0),
            ('TOPPADDING', (0, 0), (-1, -1), 0), ('BOTTOMPADDING', (0, 0), (-1, -1), 0),
        ]))
        story.append(hdr_tbl)
        story.append(Spacer(1, 14))
        tbl_data = [[Paragraph('S.No.', st_th), Paragraph('Student Name', st_th), Paragraph('Reg. No.', st_th), Paragraph('Admission No.', st_th)]]
        for idx, r in enumerate(rows_out, 1):
            tbl_data.append([
                Paragraph(str(idx), st_td_c),
                Paragraph(xml_esc(r['fullname']), st_td_l),
                Paragraph(xml_esc(r['reg_no']), st_td_c),
                Paragraph(xml_esc(r['adm_no']), st_td_c),
            ])
        grid_tbl = Table(tbl_data, colWidths=[52, 205, 112, usable_w - 369], repeatRows=1)
        grid_tbl.setStyle(TableStyle([
            ('GRID', (0, 0), (-1, -1), 0.7, colors.black),
            ('VALIGN', (0, 0), (-1, -1), 'MIDDLE'),
            ('TOPPADDING', (0, 0), (-1, 0), 7), ('BOTTOMPADDING', (0, 0), (-1, 0), 7),
            ('TOPPADDING', (0, 1), (-1, -1), 11), ('BOTTOMPADDING', (0, 1), (-1, -1), 11),
            ('LEFTPADDING', (0, 0), (-1, -1), 6), ('RIGHTPADDING', (0, 0), (-1, -1), 6),
        ]))
        story.append(grid_tbl)
        doc.build(story)
        pdf_buf.seek(0)
        resp = make_response(pdf_buf.getvalue())
        resp.headers['Content-Type'] = 'application/pdf'
        resp.headers['Content-Disposition'] = 'inline; filename="Admission_No_Notification.pdf"'
        return resp

    if request.method == 'POST':
        action = (request.form.get('action') or '').strip().upper()
        f_col = (request.form.get('college_id') or request.args.get('college_id') or '').strip()
        f_ses = (request.form.get('session_id') or request.args.get('session_id') or '').strip()
        f_deg = (request.form.get('degree_id') or request.args.get('degree_id') or '').strip()
        f_br = (request.form.get('branch_id') or request.args.get('branch_id') or '').strip()
        f_sep = request.form.get('separator') if 'separator' in request.form else (request.args.get('separator') or '')

        if action == 'VIEW':
            if f_col and f_ses and f_deg:
                stu_list = AdmissionModel.get_students_for_generation({
                    'college_id': f_col, 'session_id': f_ses, 'degree_id': f_deg, 'branch_id': f_br
                })
                if stu_list:
                    rpt_fmt = (request.form.get('rpt_format') or 'pdf').strip().lower()
                    return _build_notification_export(stu_list, rpt_fmt)
            flash('No student records found to view.', 'warning')

        elif action in ('SAVE', 'SAVE_LOCK'):
            selected_ids = set(request.form.getlist('selected_ids'))
            lock_flag = (action == 'SAVE_LOCK')
            success_count = 0
            for sid in selected_ids:
                adm_no = (request.form.get(f'adm_no_{sid}') or '').strip()
                if adm_no and AdmissionModel.save_admission_no(sid, adm_no, lock=lock_flag):
                    success_count += 1
            if success_count > 0:
                verb = 'saved and locked' if lock_flag else 'saved'
                flash(f'Successfully {verb} {success_count} admission number(s)!', 'success')
            else:
                flash('Please select at least one unlocked student to save.', 'warning')

        elif action == 'UNPROCESS':
            if f_col and f_ses and f_deg:
                AdmissionModel.unprocess_admission_nos(f_col, f_ses, f_deg, f_br)
                flash('Admission numbers unprocessed successfully!', 'success')
            else:
                flash('Please select College, Session and Degree to unprocess.', 'warning')

        return redirect(url_for(
            'academics.admission_no_generation',
            college_id=f_col, session_id=f_ses, degree_id=f_deg,
            branch_id=f_br, separator=f_sep, generate='1' if (f_col and f_ses and f_deg) else ''
        ))

    filters = {
        'college_id': (request.args.get('college_id') or '').strip(),
        'session_id': (request.args.get('session_id') or '').strip(),
        'degree_id': (request.args.get('degree_id') or '').strip(),
        'branch_id': (request.args.get('branch_id') or '').strip(),
        'separator': request.args.get('separator', None),
        'generate': (request.args.get('generate') or '').strip(),
    }

    students = []
    config = None
    separators = []
    next_serial = 1

    if filters['college_id'] and filters['session_id'] and filters['degree_id']:
        configs = AdmissionModel.get_admission_configs_for_degree(
            filters['college_id'], filters['degree_id'], filters['session_id']
        )
        if configs:
            seen_s = set()
            for c in configs:
                sv = c.get('separator') or ''
                if sv not in seen_s:
                    seen_s.add(sv)
                    separators.append(sv)
            chosen_sep = filters['separator'] if filters['separator'] is not None else configs[0].get('separator', '')
            matched = next((c for c in configs if (c.get('separator') or '') == (chosen_sep or '')), configs[0])
            config = {
                'prefix': matched.get('prefix') or '',
                'suffix': matched.get('suffix') or '',
                'separator': matched.get('separator') or '',
            }
            next_serial = AdmissionModel.get_next_serial(
                filters['college_id'], filters['degree_id'], filters['session_id'],
                config['prefix'], config['suffix'], config['separator']
            )
        elif filters['generate'] == '1':
            flash('No admission number configuration found for this selection.', 'warning')

        if filters['generate'] == '1':
            raw_students = AdmissionModel.get_students_for_generation(filters)
            pref = config['prefix'] if config else ''
            suf = config['suffix'] if config else ''
            sep = config['separator'] if config else ''
            serial = next_serial
            for s in raw_students:
                d = dict(s)
                is_locked = bool(d.get('isEnrollmentLocked'))
                is_saved = bool(d.get('isSubmit')) or is_locked
                d['is_locked'] = is_locked
                d['is_saved'] = is_saved
                if is_saved:
                    d['display_no'] = (d.get('enrollmentno') or d.get('AdmissionNo') or '').strip()
                else:
                    if pref or suf:
                        d['display_no'] = f"{pref}{sep}{serial:02d}{sep}{suf}"
                        serial += 1
                    else:
                        d['display_no'] = (d.get('enrollmentno') or '').strip()
                students.append(d)

    # Colleges formatted as "College Name ( 02 )" matching live; fallback to all colleges for University Admin
    loc_id = session.get('selected_loc')
    colleges = []
    if loc_id:
        colleges = DB.fetch_all("""
            SELECT pk_collegeid AS id,
                   LTRIM(RTRIM(collegename)) + CASE WHEN ISNULL(LTRIM(RTRIM(collegecode)), '') <> ''
                        THEN ' ( ' + LTRIM(RTRIM(collegecode)) + ' )' ELSE '' END AS name
            FROM SMS_College_Mst
            WHERE fk_locid = ?
            ORDER BY collegename ASC
        """, [loc_id])
    if not colleges:
        colleges = DB.fetch_all("""
            SELECT pk_collegeid AS id,
                   LTRIM(RTRIM(collegename)) + CASE WHEN ISNULL(LTRIM(RTRIM(collegecode)), '') <> ''
                        THEN ' ( ' + LTRIM(RTRIM(collegecode)) + ' )' ELSE '' END AS name
            FROM SMS_College_Mst
            ORDER BY collegename ASC
        """)

    degrees_list = []
    branches_list = []
    if filters['college_id'] and filters['session_id']:
        degrees_list = AcademicsModel.get_college_all_degrees(filters['college_id'])
        if filters['degree_id']:
            branches_list = AcademicsModel.get_college_degree_specializations(filters['college_id'], filters['degree_id']) or []

    lookups = {
        'colleges': colleges,
        'sessions': InfrastructureModel.get_sessions(),
        'degrees': degrees_list,
        'branches': branches_list,
        'separators': separators,
    }

    return render_template(
        'academics/admission_no_generation.html',
        lookups=lookups,
        filters=filters,
        students=students,
        config=config,
        next_serial=next_serial,
    )

@academics_bp.route('/college_degree_seat_detail', methods=['GET', 'POST'])
@permission_required('College Degree Wise Seat Detail')
def college_degree_seat_detail():
    if request.method == 'POST':
        action = request.form.get('action')
        if action == 'DELETE':
            if SeatDetailModel.delete_seat_detail(request.form.get('id')):
                flash('Seat detail deleted successfully!', 'success')
            else:
                flash('Error deleting seat detail.', 'danger')
        else:
            if SeatDetailModel.save_seat_detail(request.form):
                flash('Seat detail saved successfully!', 'success')
            else:
                flash('Error saving seat detail.', 'danger')
        return redirect(url_for(
            'academics.college_degree_seat_detail',
            college_id=request.form.get('filter_college_id', ''),
            session_id=request.form.get('filter_session_id', ''),
            degree_id=request.form.get('filter_degree_id', ''),
            branch_id=request.form.get('filter_branch_id', ''),
        ))

    filters = {
        'college_id': request.args.get('college_id', ''),
        'session_id': request.args.get('session_id', ''),
        'degree_id': request.args.get('degree_id', ''),
        'branch_id': request.args.get('branch_id', ''),
    }

    fmt = (request.args.get('fmt') or '').strip().lower()
    if fmt in ('pdf', 'excel', 'word'):
        all_rows = SeatDetailModel.get_seat_details_all(filters)
        col_title = ''
        if filters.get('college_id') and str(filters['college_id']).isdigit() and int(filters['college_id']) > 0:
            col_title = (all_rows[0].get('collegename') or '').strip() if all_rows else (
                DB.fetch_scalar("SELECT LTRIM(RTRIM(collegename)) FROM SMS_College_Mst WHERE pk_collegeid = ?", [int(filters['college_id'])]) or ''
            )
        headers = ['SNo.', 'College', 'Degree', 'Department', 'Session', 'Total Seat', 'Seat Left']
        table_data = [
            [
                i,
                (r.get('collegename') or '').strip(),
                (r.get('degreename') or '').strip(),
                (r.get('Branchname') or '').strip(),
                (r.get('sessionname') or '').strip(),
                str(r.get('totseat') if r.get('totseat') is not None else 0),
                str(r.get('seat_left') if r.get('seat_left') is not None else 0),
            ]
            for i, r in enumerate(all_rows, 1)
        ]
        if fmt == 'pdf':
            from xml.sax.saxutils import escape as xml_esc
            from reportlab.lib.pagesizes import A4
            from reportlab.lib import colors
            from reportlab.lib.styles import ParagraphStyle
            from reportlab.lib.enums import TA_CENTER, TA_LEFT, TA_RIGHT
            from reportlab.platypus import SimpleDocTemplate, Table, TableStyle, Paragraph

            buf = io.BytesIO()
            page_w, page_h = A4
            logo_path = os.path.join(current_app.root_path, 'static', 'images', 'logo.png')
            has_logo = os.path.exists(logo_path)

            def _draw_seat_dtl_chrome(canvas, doc_obj):
                canvas.saveState()
                if has_logo:
                    canvas.drawImage(logo_path, 26, page_h - 86, width=66, height=66, preserveAspectRatio=True, mask='auto')
                canvas.setFillColor(colors.black)
                canvas.setFont('Helvetica-Bold', 10.5)
                canvas.drawString(98, page_h - 42, 'CHAUDHARY CHARAN SINGH HARYANA AGRICULTURAL UNIVERSITY, HISAR')
                canvas.setFont('Helvetica-Bold', 9.5)
                canvas.drawCentredString(page_w * 0.46, page_h - 66, 'College Degree Wise Seat Detail')
                if col_title:
                    canvas.setFont('Helvetica-Bold', 9.5)
                    canvas.drawCentredString(page_w * 0.50, page_h - 90, col_title)
                # Bottom centered page number
                canvas.setFont('Helvetica', 9)
                canvas.drawCentredString(page_w / 2.0, 26, str(doc_obj.page))
                canvas.restoreState()

            top_m = 108 if col_title else 86
            doc = SimpleDocTemplate(
                buf,
                pagesize=A4,
                leftMargin=24,
                rightMargin=24,
                topMargin=top_m,
                bottomMargin=44,
                title='College Degree Wise Seat Detail',
            )
            usable_w = page_w - 48  # ~547pt

            st_th = ParagraphStyle('th', fontName='Helvetica-Bold', fontSize=9.5, leading=12, alignment=TA_CENTER, textColor=colors.black)
            st_th_l = ParagraphStyle('thl', fontName='Helvetica-Bold', fontSize=9.5, leading=12, alignment=TA_LEFT, textColor=colors.black)
            st_td_l = ParagraphStyle('tdl', fontName='Helvetica', fontSize=9.5, leading=12.5, alignment=TA_LEFT, textColor=colors.black)
            st_td_r = ParagraphStyle('tdr', fontName='Helvetica', fontSize=9.5, leading=12.5, alignment=TA_RIGHT, textColor=colors.black)

            tbl_rows = [[
                Paragraph('SNo.', st_th_l),
                Paragraph('College', st_th),
                Paragraph('Degree', st_th),
                Paragraph('Department', st_th),
                Paragraph('Session', st_th),
                Paragraph('Total Seat', st_th),
                Paragraph('Seat Left', st_th),
            ]]
            for row_vals in table_data:
                tbl_rows.append([
                    Paragraph(str(row_vals[0]), st_td_r),
                    Paragraph(xml_esc(str(row_vals[1])), st_td_l),
                    Paragraph(xml_esc(str(row_vals[2])), st_td_l),
                    Paragraph(xml_esc(str(row_vals[3])), st_td_l),
                    Paragraph(xml_esc(str(row_vals[4])), st_td_l),
                    Paragraph(xml_esc(str(row_vals[5])), st_td_r),
                    Paragraph(xml_esc(str(row_vals[6])), st_td_r),
                ])
            if len(tbl_rows) == 1:
                tbl_rows.append([Paragraph('No records found.', st_td_l)] + [Paragraph('', st_td_l)] * 6)

            col_widths = [36, 112, 108, 108, 65, 60, usable_w - 489]
            grid_tbl = Table(tbl_rows, colWidths=col_widths, repeatRows=1)
            grid_tbl.setStyle(TableStyle([
                ('GRID', (0, 0), (-1, -1), 0.7, colors.black),
                ('VALIGN', (0, 0), (-1, 0), 'MIDDLE'),
                ('VALIGN', (0, 1), (-1, -1), 'MIDDLE'),
                ('TOPPADDING', (0, 0), (-1, 0), 7),
                ('BOTTOMPADDING', (0, 0), (-1, 0), 7),
                ('TOPPADDING', (0, 1), (-1, -1), 8),
                ('BOTTOMPADDING', (0, 1), (-1, -1), 8),
                ('LEFTPADDING', (0, 0), (-1, -1), 5),
                ('RIGHTPADDING', (0, 0), (-1, -1), 5),
            ]))
            doc.build([grid_tbl], onFirstPage=_draw_seat_dtl_chrome, onLaterPages=_draw_seat_dtl_chrome)
            buf.seek(0)
            return send_file(buf, mimetype='application/pdf', as_attachment=False, download_name='College_Degree_Wise_Seat_Detail.pdf')

        elif fmt == 'excel':
            import xlsxwriter
            out = io.BytesIO()
            wb = xlsxwriter.Workbook(out, {'in_memory': True})
            ws = wb.add_worksheet('Seat Detail')
            bdr = {'border': 1, 'border_color': '#000000'}
            f_u = wb.add_format({'bold': True, 'font_size': 11, 'align': 'center', 'valign': 'vcenter', 'font_name': 'Arial'})
            f_s = wb.add_format({'bold': True, 'font_size': 10, 'align': 'center', 'valign': 'vcenter', 'font_name': 'Arial'})
            hdr_f = wb.add_format({'bold': True, 'align': 'center', 'valign': 'vcenter', 'font_name': 'Arial', 'font_size': 9.5, **bdr})
            cell_l = wb.add_format({'align': 'left', 'valign': 'vcenter', 'text_wrap': True, 'font_name': 'Arial', 'font_size': 9.5, **bdr})
            cell_r = wb.add_format({'align': 'right', 'valign': 'vcenter', 'font_name': 'Arial', 'font_size': 9.5, **bdr})
            ws.merge_range(0, 0, 0, 6, 'CHAUDHARY CHARAN SINGH HARYANA AGRICULTURAL UNIVERSITY, HISAR', f_u)
            ws.merge_range(1, 0, 1, 6, 'College Degree Wise Seat Detail', f_s)
            if col_title:
                ws.merge_range(2, 0, 2, 6, col_title, f_s)
            hdr_r = 4 if col_title else 3
            for ci, h in enumerate(headers):
                ws.write(hdr_r, ci, h, hdr_f)
            ws.set_row(hdr_r, 22)
            for ci, w in enumerate([8, 30, 26, 24, 14, 12, 12]):
                ws.set_column(ci, ci, w)
            for ri, row_vals in enumerate(table_data, hdr_r + 1):
                for ci, val in enumerate(row_vals):
                    ws.write(ri, ci, int(val) if ci in (0, 5, 6) and str(val).lstrip('-').isdigit() else val, cell_r if ci in (0, 5, 6) else cell_l)
            wb.close()
            out.seek(0)
            return send_file(out, as_attachment=True, download_name='College_Degree_Wise_Seat_Detail.xlsx',
                             mimetype='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet')
        else:
            from html import escape as html_esc
            th_html = ''.join(f'<th>{html_esc(h)}</th>' for h in headers)
            tr_html = ''.join(
                '<tr>' + ''.join(
                    f'<td align="{"right" if ci in (0, 5, 6) else "left"}">{html_esc(str(v))}</td>'
                    for ci, v in enumerate(row_vals)
                ) + '</tr>'
                for row_vals in table_data
            )
            sub_col = f'<h4 style="text-align:center;margin:4px 0;">{html_esc(col_title)}</h4>' if col_title else ''
            doc_html = (
                '<html><head><meta charset="utf-8"><style>'
                'body{font-family:Arial,Helvetica,sans-serif;font-size:10pt;color:#000;}'
                'table{border-collapse:collapse;width:100%;margin-top:8px;}th,td{border:1px solid #000;padding:6px 6px;font-size:9.5pt;}'
                'th{background:#fff;font-weight:bold;text-align:center;}'
                '</style></head><body>'
                '<h3 style="text-align:center;margin:2px 0;">CHAUDHARY CHARAN SINGH HARYANA AGRICULTURAL UNIVERSITY, HISAR</h3>'
                '<h4 style="text-align:center;margin:4px 0;">College Degree Wise Seat Detail</h4>'
                f'{sub_col}'
                f'<table><thead><tr>{th_html}</tr></thead><tbody>{tr_html}</tbody></table></body></html>'
            )
            resp = make_response(doc_html.encode('utf-8'))
            resp.headers['Content-Type'] = 'application/msword; charset=utf-8'
            resp.headers['Content-Disposition'] = 'attachment; filename="College_Degree_Wise_Seat_Detail.doc"'
            return resp

    page = request.args.get('page', 1, type=int)
    has_filter = any(
        filters.get(k) and str(filters.get(k)).isdigit() and int(filters.get(k)) > 0
        for k in ('college_id', 'session_id', 'degree_id', 'branch_id')
    )
    if has_filter:
        items = SeatDetailModel.get_seat_details_all(filters)
        total = len(items)
        per_page = max(total, 1)
        page = 1
    else:
        per_page = 10
        items, total = SeatDetailModel.get_seat_details(page=page, per_page=per_page, filters=filters)

    pagination = {
        'page': page,
        'per_page': per_page,
        'total': total,
        'total_pages': math.ceil(total / per_page) if total else 1,
        'has_prev': page > 1,
        'has_next': page < (math.ceil(total / per_page) if total else 1)
    }

    page_range = get_pagination_range(page, pagination['total_pages'])

    loc_id = session.get('selected_loc')
    colleges = DB.fetch_all("""
        SELECT pk_collegeid AS id,
               LTRIM(RTRIM(collegename)) + CASE WHEN ISNULL(LTRIM(RTRIM(collegecode)), '') <> ''
                    THEN ' ( ' + LTRIM(RTRIM(collegecode)) + ' )' ELSE '' END AS name
        FROM SMS_College_Mst
        WHERE fk_locid = ?
        ORDER BY collegename ASC
    """, [loc_id]) if loc_id else []
    if not colleges:
        colleges = DB.fetch_all("""
            SELECT pk_collegeid AS id,
                   LTRIM(RTRIM(collegename)) + CASE WHEN ISNULL(LTRIM(RTRIM(collegecode)), '') <> ''
                        THEN ' ( ' + LTRIM(RTRIM(collegecode)) + ' )' ELSE '' END AS name
            FROM SMS_College_Mst
            ORDER BY collegename ASC
        """)
    if filters['college_id'] and str(filters['college_id']).isdigit() and int(filters['college_id']) > 0:
        degrees = AcademicsModel.get_college_degrees(int(filters['college_id'])) or AcademicsModel.get_all_degrees()
    else:
        degrees = AcademicsModel.get_all_degrees()
    if filters['college_id'] and filters['degree_id'] and str(filters['college_id']).isdigit() and str(filters['degree_id']).isdigit():
        branches = AcademicsModel.get_college_degree_specializations(int(filters['college_id']), int(filters['degree_id'])) or AcademicsModel.get_degree_branches(int(filters['degree_id'])) or []
    else:
        branches = AcademicsModel.get_branches()

    lookups = {
        'colleges': colleges,
        'degrees': degrees,
        'branches': branches,
        'sessions': InfrastructureModel.get_sessions()
    }

    return render_template(
        'academics/college_degree_seat_detail.html',
        items=items,
        lookups=lookups,
        filters=filters,
        pagination=pagination,
        page_range=page_range,
    )

@academics_bp.route('/api/get_pgs_limit/<int:limit_id>')
def get_pgs_limit_api(limit_id):
    record = PgsCourseLimitModel.get_limit_by_id(limit_id)
    if record:
        return jsonify(clean_json_data(record))
    return jsonify({'error': 'Record not found'}), 404

@academics_bp.route('/pgs_course_limit_master', methods=['GET', 'POST'])
@permission_required('PGS Course Limit [Master]')
def pgs_course_limit_master():
    if request.method == 'POST':
        action = request.form.get('action')
        if action == 'DELETE':
            if PgsCourseLimitModel.delete_limit(request.form.get('id')):
                flash('Limit deleted successfully!', 'success')
            else:
                flash('Error deleting limit.', 'danger')
        else:
            data = request.form.to_dict()
            data['user_id'] = session['user_id']
            if PgsCourseLimitModel.save_limit(data):
                flash('Course limit saved successfully!', 'success')
            else:
                flash('Error saving course limit. Check all fields.', 'danger')
        return redirect(url_for('academics.pgs_course_limit_master'))

    page = request.args.get('page', 1, type=int)
    per_page = 10

    # Scope colleges & list to user's selected location (matching live D_ddlColleges)
    loc_id = session.get('selected_loc')
    colleges = []
    if loc_id:
        colleges = DB.fetch_all("""
            SELECT pk_collegeid as id,
                   CASE WHEN ISNULL(collegecode, '') <> '' THEN LTRIM(RTRIM(collegename)) + ' ( ' + LTRIM(RTRIM(collegecode)) + ' )'
                        ELSE LTRIM(RTRIM(collegename)) END as name
            FROM SMS_College_Mst
            WHERE fk_locid = ?
            ORDER BY collegename
        """, [loc_id])
    if not colleges:
        colleges = AcademicsModel.get_colleges_simple()
        college_ids = None
    else:
        college_ids = [c['id'] for c in colleges]

    items, total = PgsCourseLimitModel.get_limits(page=page, per_page=per_page, college_ids=college_ids)
    
    pagination = {
        'page': page,
        'per_page': per_page,
        'total': total,
        'total_pages': math.ceil(total / per_page) if total else 1,
        'has_prev': page > 1,
        'has_next': page < (math.ceil(total / per_page) if total else 1)
    }
    
    page_range = get_pagination_range(page, pagination['total_pages'])

    # Restricted to only FIVE PGS courses matching live D_ddlCourseName
    courses = DB.fetch_all("""
        SELECT pk_courseid as id, '[' + coursecode + ']~' + coursename as name
        FROM SMS_Course_Mst
        WHERE pk_courseid IN (1142, 1147, 1144, 1145, 1143)
        ORDER BY coursecode
    """)

    sessions = InfrastructureModel.get_sessions()
    return render_template('academics/pgs_course_limit_master.html', 
                           items=items, 
                           colleges=colleges, 
                           courses=courses, 
                           sessions=sessions,
                           pagination=pagination,
                           page_range=page_range)

@academics_bp.route('/batch_assignment', methods=['GET', 'POST'])
@permission_required('Batch Assignment')
def batch_assignment():
    if request.method == 'POST':
        student_ids = request.form.getlist('chk_student')
        # batch_id comes from the "Assign to Batch" select; assign_batch_id is the hidden fallback
        batch_id = request.form.get('batch_id') or request.form.get('assign_batch_id')
        type_tp = request.form.get('type_tp')
        if student_ids and batch_id and batch_id not in ('0', '') and type_tp:
            BatchModel.assign_batch(student_ids, batch_id, type_tp)
            flash('Batch assigned successfully.', 'success')
        elif student_ids and not batch_id:
            flash('Please select a batch to assign.', 'warning')
        return redirect(url_for('academics.batch_assignment', **request.args))

    filters = {
        'college_id': request.args.get('college_id'),
        'session_id': request.args.get('session_id'),
        'degree_id': request.args.get('degree_id'),
        'semester_id': request.args.get('semester_id'),
        'type_tp': request.args.get('type_tp', 'T'),
        'branch_id': request.args.get('branch_id'),
        'batch_id': request.args.get('batch_id')
    }

    # Lookups
    loc_id = session.get('selected_loc')
    if loc_id:
        colleges = DB.fetch_all("SELECT pk_collegeid as id, collegename as name FROM SMS_College_Mst WHERE fk_locid = ? ORDER BY collegename", [loc_id])
        if not colleges:
            colleges = AcademicsModel.get_colleges_simple()
    else:
        colleges = AcademicsModel.get_colleges_simple()

    if not filters['college_id'] and len(colleges) == 1:
        filters['college_id'] = str(colleges[0]['id'])

    students = []
    batches = []
    if all([filters['college_id'], filters['session_id'], filters['degree_id']]):
        students = BatchModel.get_students_for_batch(filters)
        if filters['semester_id']:
            batches = BatchModel.get_batches(
                filters['college_id'], filters['degree_id'], filters['semester_id'],
                filters['type_tp'], session_id=filters.get('session_id'),
            )

    lookups = {
        'colleges': colleges,
        'sessions': InfrastructureModel.get_sessions(),
        'degrees': AcademicsModel.get_college_all_degrees(filters['college_id']) if filters['college_id'] else [],
        'semesters': InfrastructureModel.get_all_semesters(),
        'branches': AcademicsModel.get_college_degree_specializations(filters['college_id'], filters['degree_id']) if (filters['college_id'] and filters['degree_id']) else [],
        'batches': batches
    }

    return render_template('academics/batch_assignment.html', lookups=lookups, filters=filters, students=students, now=datetime.now())

@academics_bp.route('/batch_assignment_report')
@permission_required('Batch Assignment')
def batch_assignment_report():
    filters = {
        'college_id': request.args.get('college_id'),
        'session_id': request.args.get('session_id'),
        'degree_id': request.args.get('degree_id'),
        'semester_id': request.args.get('semester_id'),
        'type_tp': request.args.get('type_tp', 'T'),
        'batch_id': request.args.get('batch_id'),
        'format': request.args.get('format', 'pdf')
    }
    
    if not all([filters['college_id'], filters['session_id'], filters['degree_id']]):
        flash('Please apply filters first.', 'warning')
        return redirect(url_for('academics.batch_assignment'))

    report_data = BatchModel.get_batch_report(filters)
    
    filters_info = {
        'college': DB.fetch_scalar("SELECT collegename FROM SMS_College_Mst WHERE pk_collegeid = ?", [filters['college_id']]),
        'session': DB.fetch_scalar("SELECT sessionname FROM SMS_AcademicSession_Mst WHERE pk_sessionid = ?", [filters['session_id']]),
        'degree': DB.fetch_scalar("SELECT degreename FROM SMS_Degree_Mst WHERE pk_degreeid = ?", [filters['degree_id']]),
        'type': 'Theory' if filters['type_tp'] == 'T' else 'Practical'
    }

    if filters['format'] == 'excel':
        html = render_template('reports/batch_assignment_report.html', report_data=report_data, filters=filters, now=datetime.now(), filters_info=filters_info)
        response = make_response(html)
        response.headers["Content-Disposition"] = "attachment; filename=Batch_Assignment_Report.xls"
        response.headers["Content-Type"] = "application/vnd.ms-excel"
        return response
    elif filters['format'] == 'word':
        html = render_template('reports/batch_assignment_report.html', report_data=report_data, filters=filters, now=datetime.now(), filters_info=filters_info)
        response = make_response(html)
        response.headers["Content-Disposition"] = "attachment; filename=Batch_Assignment_Report.doc"
        response.headers["Content-Type"] = "application/msword"
        return response
    else:
        from app.report_engine import generate_crystal_pdf
        pdf_rows = [
            [
                str(i),
                str(r.get('fullname') or ''),
                str(r.get('enrollmentno') or ''),
                str(r.get('AdmissionNo') or ''),
                str(r.get('BatchName') or ''),
            ]
            for i, r in enumerate(report_data or [], 1)
        ]
        pdf_buf = generate_crystal_pdf(
            title='BATCH ASSIGNMENT REPORT',
            subtitle=f"{filters_info.get('college') or ''} — {filters_info.get('degree') or ''} ({filters_info.get('type') or ''})",
            filters_meta={
                'College': filters_info.get('college') or '',
                'Session': filters_info.get('session') or '',
                'Degree': filters_info.get('degree') or '',
                'Type': filters_info.get('type') or '',
            },
            headers=['S.No.', 'Student Name', 'Enrollment No.', 'Admission No.', 'Batch Name'],
            rows=pdf_rows,
            landscape_mode=False,
            page_size='A4',
            show_logo=True,
            col_width_ratios=[0.08, 0.34, 0.20, 0.20, 0.18],
        )
        response = make_response(pdf_buf.getvalue())
        response.headers['Content-Type'] = 'application/pdf'
        response.headers['Content-Disposition'] = 'inline; filename=Batch_Assignment_Report.pdf'
        return response

@academics_bp.route('/api/admission/get_batches')
def api_get_batches():
    college_id = request.args.get('college_id')
    degree_id = request.args.get('degree_id')
    semester_id = request.args.get('semester_id')
    session_id = request.args.get('session_id')
    type_tp = request.args.get('type_tp')
    
    if not all([college_id, degree_id, semester_id, type_tp]):
        return jsonify([])
        
    batches = BatchModel.get_batches(college_id, degree_id, semester_id, type_tp, session_id=session_id)
    return jsonify(batches)

def _get_approval_colleges(loc_id, include_college_id=None):
    if loc_id:
        colleges = DB.fetch_all("""
            SELECT pk_collegeid as id,
                   CASE WHEN ISNULL(collegecode, '') <> '' THEN LTRIM(RTRIM(collegename)) + ' ( ' + LTRIM(RTRIM(collegecode)) + ' )'
                        ELSE LTRIM(RTRIM(collegename)) END as name
            FROM SMS_College_Mst WHERE fk_locid = ? ORDER BY collegename
        """, [loc_id])
        if include_college_id and str(include_college_id).isdigit():
            cid_int = int(include_college_id)
            if not any(int(c['id']) == cid_int for c in colleges):
                extra = DB.fetch_one("""
                    SELECT pk_collegeid as id,
                           CASE WHEN ISNULL(collegecode, '') <> '' THEN LTRIM(RTRIM(collegename)) + ' ( ' + LTRIM(RTRIM(collegecode)) + ' )'
                                ELSE LTRIM(RTRIM(collegename)) END as name
                    FROM SMS_College_Mst WHERE pk_collegeid = ?
                """, [cid_int])
                if extra:
                    colleges = list(colleges) + [extra]
        return colleges
    return AcademicsModel.get_colleges_simple()


@academics_bp.route('/student_course_approval_advisor', methods=['GET', 'POST'])
@permission_required('Course Allocation Approval For UG/PG[By Advisor]')
def student_course_approval_advisor():
    from app.models.academics import StaffwiseApprovalHelper
    from app.security import is_portal_admin
    user_id = session.get('user_id')
    emp_id = session.get('emp_id')
    
    if request.method == 'POST':
        _ok, _cat, _msg = StaffwiseApprovalHelper.save_with_feedback(
            AdvisorApprovalModel,
            ('adv_aprrovalstatus', 'adv_approvalstatus', 'advisor_approvalstatus'),
            request.form, emp_id, user_id,
            label='Advisor Approval'
        )
        flash(_msg, _cat)
        return redirect(url_for('academics.student_course_approval_advisor', **request.args))

    filters = {
        'college_id': request.args.get('college_id', type=int),
        'session_id': request.args.get('session_id', type=int),
        'degree_id': request.args.get('degree_id', type=int),
        'semester_id': request.args.get('semester_id', type=int),
        'branch_id': request.args.get('branch_id', type=int),
        'exconfig_id': request.args.get('exconfig_id', type=int),
        'view': request.args.get('view')
    }

    students = []
    if filters['view'] == '1' and all([filters['college_id'], filters['session_id'], filters['degree_id'], filters['exconfig_id']]):
        students = AdvisorApprovalModel.get_students_for_approval(filters, emp_id)

    # Lookups
    colleges = _get_approval_colleges(session.get('selected_loc'), filters.get('college_id'))

    lookups = {
        'colleges': colleges,
        'sessions': InfrastructureModel.get_sessions(),
        'degrees': AcademicsModel.get_college_all_degrees(filters['college_id']) if filters['college_id'] else [],
        'semesters': InfrastructureModel.get_all_semesters(),
        'branches': AcademicsModel.get_college_degree_specializations(filters['college_id'], filters['degree_id']) if (filters['college_id'] and filters['degree_id']) else [],
        'exam_configs': CourseAllocationModel.get_exam_configs(filters['degree_id'], filters['session_id'], filters['semester_id']) if filters['degree_id'] else [],
        'years': AcademicsModel.get_degree_years()
    }

    return render_template('academics/student_course_approval_advisor.html', 
                           lookups=lookups, filters=filters, students=clean_json_data(students))

@academics_bp.route('/course_allocation_approval', methods=['GET', 'POST'])
@permission_required('Course Allocation Approval For UG/PG[By Teacher]')
def course_allocation_approval():
    from app.models.academics import StaffwiseApprovalHelper
    from app.security import is_portal_admin
    user_id = session.get('user_id')
    emp_id = session.get('emp_id')

    if request.method == 'POST':
        _ok, _cat, _msg = StaffwiseApprovalHelper.save_with_feedback(
            TeacherApprovalModel,
            ('teach_aprrovalstatus', 'teach_approvalstatus', 'teacher_approvalstatus', 'teacherstatus',
             'teacher_aprrovalstatus', 'teacheraprrovalstatus', 'teach_appr_status'),
            request.form, emp_id, user_id,
            label='Teacher Approval',
            teacher_emp_id=emp_id
        )
        flash(_msg, _cat)
        return redirect(url_for('academics.course_allocation_approval', **request.args))

    filters = {
        'college_id': request.args.get('college_id', type=int),
        'session_id': request.args.get('session_id', type=int),
        'degree_id': request.args.get('degree_id', type=int),
        'semester_id': request.args.get('semester_id', type=int),
        'branch_id': request.args.get('branch_id', type=int),
        'exconfig_id': request.args.get('exconfig_id', type=int),
        'view': request.args.get('view'),
    }

    students = []
    if filters['view'] == '1' and all([filters['college_id'], filters['session_id'], filters['degree_id'], filters['exconfig_id']]):
        students = TeacherApprovalModel.get_students_for_approval(filters, emp_id)

    # Lookups
    colleges = _get_approval_colleges(session.get('selected_loc'), filters.get('college_id'))

    lookups = {
        'colleges': colleges,
        'sessions': InfrastructureModel.get_sessions(),
        'degrees': AcademicsModel.get_college_all_degrees(filters['college_id']) if filters['college_id'] else [],
        'semesters': InfrastructureModel.get_all_semesters(),
        'branches': AcademicsModel.get_college_degree_specializations(filters['college_id'], filters['degree_id']) if (filters['college_id'] and filters['degree_id']) else [],
        'exam_configs': CourseAllocationModel.get_exam_configs(filters['degree_id'], filters['session_id'], filters['semester_id']) if filters['degree_id'] else [],
        'years': AcademicsModel.get_degree_years(),
    }

    return render_template(
        'academics/student_course_approval_teacher.html',
        lookups=lookups,
        filters=filters,
        students=clean_json_data(students),
    )

@academics_bp.route('/student_course_approval_dsw', methods=['GET', 'POST'])
@permission_required('Course Allocation Approval For UG/PG[By DSW]')
def student_course_approval_dsw():
    from app.models.academics import StaffwiseApprovalHelper
    from app.security import is_portal_admin
    user_id = session.get('user_id')
    emp_id = session.get('emp_id')

    if request.method == 'POST':
        _ok, _cat, _msg = StaffwiseApprovalHelper.save_with_feedback(
            DswApprovalModel,
            ('dsw_aprrovalstatus', 'dsw_approvalstatus', 'dsw_approval_status', 'dswstatus',
             'dswaprrovalstatus', 'dswapprovalstatus'),
            request.form, emp_id, user_id,
            label='DSW Approval'
        )
        flash(_msg, _cat)
        return redirect(url_for('academics.student_course_approval_dsw', **request.args))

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
    if filters['view'] == '1' and all([filters['college_id'], filters['session_id'], filters['degree_id'], filters['semester_id'], filters['exconfig_id']]):
        students = DswApprovalModel.get_students_for_approval(filters, emp_id)

    colleges = _get_approval_colleges(session.get('selected_loc'), filters.get('college_id'))

    lookups = {
        'colleges': colleges,
        'sessions': InfrastructureModel.get_sessions(),
        'degrees': AcademicsModel.get_college_all_degrees(filters['college_id']) if filters['college_id'] else [],
        'semesters': InfrastructureModel.get_all_semesters(),
        'branches': AcademicsModel.get_college_degree_specializations(filters['college_id'], filters['degree_id']) if (filters['college_id'] and filters['degree_id']) else [],
        'exam_configs': CourseAllocationModel.get_exam_configs(filters['degree_id'], filters['session_id'], filters['semester_id']) if filters['degree_id'] else [],
        'years': AcademicsModel.get_degree_years(),
    }

    return render_template(
        'academics/student_course_approval_dsw.html',
        lookups=lookups,
        filters=filters,
        students=clean_json_data(students),
    )

@academics_bp.route('/api/student_course_approval_dsw_pending')
@permission_required('Course Allocation Approval For UG/PG[By DSW]')
def student_course_approval_dsw_pending():
    emp_id = session.get('emp_id')
    filters = {
        'college_id': request.args.get('college_id', type=int),
        'session_id': request.args.get('session_id', type=int),
        'degree_id': request.args.get('degree_id', type=int),
        'semester_id': request.args.get('semester_id', type=int),
        'branch_id': request.args.get('branch_id', type=int),
        'exconfig_id': request.args.get('exconfig_id', type=int),
    }
    
    if not all([filters['college_id'], filters['session_id'], filters['degree_id'], filters['semester_id'], filters['exconfig_id']]):
        return jsonify([])
        
    students = DswApprovalModel.get_pending_students(filters, emp_id)
    return jsonify(clean_json_data(students))

@academics_bp.route('/student_course_approval_library', methods=['GET', 'POST'])
@permission_required('Course Allocation Approval For UG/PG[By Library]')
def student_course_approval_library():
    from app.models.academics import StaffwiseApprovalHelper
    from app.security import is_portal_admin
    user_id = session.get('user_id')
    emp_id = session.get('emp_id')

    if request.method == 'POST':
        _ok, _cat, _msg = StaffwiseApprovalHelper.save_with_feedback(
            LibraryApprovalModel,
            ('lib_aprrovalstatus', 'lib_approvalstatus', 'library_aprrovalstatus', 'library_approvalstatus',
             'librarian_aprrovalstatus', 'librarian_approvalstatus', 'libstatus', 'librarystatus'),
            request.form, emp_id, user_id,
            label='Library Approval'
        )
        flash(_msg, _cat)
        return redirect(url_for('academics.student_course_approval_library', **request.args))

    filters = {
        'college_id': request.args.get('college_id', type=int),
        'session_id': request.args.get('session_id', type=int),
        'degree_id': request.args.get('degree_id', type=int),
        'semester_id': request.args.get('semester_id', type=int),
        'branch_id': request.args.get('branch_id', type=int),
        'exconfig_id': request.args.get('exconfig_id', type=int),
        'view': request.args.get('view'),
    }

    students = []
    if filters['view'] == '1' and all([filters['college_id'], filters['session_id'], filters['degree_id'], filters['semester_id'], filters['exconfig_id']]):
        students = LibraryApprovalModel.get_students_for_approval(filters, emp_id)

    colleges = _get_approval_colleges(session.get('selected_loc'), filters.get('college_id'))

    lookups = {
        'colleges': colleges,
        'sessions': InfrastructureModel.get_sessions(),
        'degrees': AcademicsModel.get_college_all_degrees(filters['college_id']) if filters['college_id'] else [],
        'semesters': InfrastructureModel.get_all_semesters(),
        'branches': AcademicsModel.get_college_degree_specializations(filters['college_id'], filters['degree_id']) if (filters['college_id'] and filters['degree_id']) else [],
        'exam_configs': CourseAllocationModel.get_exam_configs(filters['degree_id'], filters['session_id'], filters['semester_id']) if filters['degree_id'] else [],
        'years': AcademicsModel.get_degree_years(),
    }

    return render_template(
        'academics/student_course_approval_library.html',
        lookups=lookups,
        filters=filters,
        students=clean_json_data(students),
    )

@academics_bp.route('/api/student_course_approval_library_pending')
@permission_required('Course Allocation Approval For UG/PG[By Library]')
def student_course_approval_library_pending():
    emp_id = session.get('emp_id')
    filters = {
        'college_id': request.args.get('college_id', type=int),
        'session_id': request.args.get('session_id', type=int),
        'degree_id': request.args.get('degree_id', type=int),
        'semester_id': request.args.get('semester_id', type=int),
        'branch_id': request.args.get('branch_id', type=int),
        'exconfig_id': request.args.get('exconfig_id', type=int),
    }
    
    if not all([filters['college_id'], filters['session_id'], filters['degree_id'], filters['semester_id'], filters['exconfig_id']]):
        return jsonify([])
        
    students = LibraryApprovalModel.get_pending_students(filters, emp_id)
    return jsonify(clean_json_data(students))

@academics_bp.route('/student_course_approval_fee', methods=['GET', 'POST'])
@permission_required('Course Allocation Fee Approval For UG/PG')
def student_course_approval_fee():
    from app.models.academics import StaffwiseApprovalHelper
    from app.security import is_portal_admin
    user_id = session.get('user_id')
    emp_id = session.get('emp_id')

    if request.method == 'POST':
        _ok, _cat, _msg = StaffwiseApprovalHelper.save_with_feedback(
            FeeApprovalModel,
            ('fee_aprrovalstatus', 'fee_approvalstatus', 'fee_approval_status',
             'feeemp_aprrovalstatus', 'feeemp_approvalstatus', 'feeemp_approval_status',
             'fee_emp_aprrovalstatus', 'fee_emp_approvalstatus', 'fee_emp_approval_status',
             'feestatus', 'fee_status'),
            request.form, emp_id, user_id,
            label='Fee Approval'
        )
        flash(_msg, _cat)
        return redirect(url_for('academics.student_course_approval_fee', **request.args))

    filters = {
        'college_id': request.args.get('college_id', type=int),
        'session_id': request.args.get('session_id', type=int),
        'degree_id': request.args.get('degree_id', type=int),
        'semester_id': request.args.get('semester_id', type=int),
        'branch_id': request.args.get('branch_id', type=int),
        'exconfig_id': request.args.get('exconfig_id', type=int),
        'view': request.args.get('view'),
    }

    students = []
    if filters['view'] == '1' and all([filters['college_id'], filters['session_id'], filters['degree_id'], filters['semester_id'], filters['exconfig_id']]):
        students = FeeApprovalModel.get_students_for_approval(filters, emp_id)

    colleges = _get_approval_colleges(session.get('selected_loc'), filters.get('college_id'))

    lookups = {
        'colleges': colleges,
        'sessions': InfrastructureModel.get_sessions(),
        'degrees': AcademicsModel.get_college_all_degrees(filters['college_id']) if filters['college_id'] else [],
        'semesters': InfrastructureModel.get_all_semesters(),
        'branches': AcademicsModel.get_college_degree_specializations(filters['college_id'], filters['degree_id']) if (filters['college_id'] and filters['degree_id']) else [],
        'exam_configs': CourseAllocationModel.get_exam_configs(filters['degree_id'], filters['session_id'], filters['semester_id']) if filters['degree_id'] else [],
        'years': AcademicsModel.get_degree_years(),
    }

    return render_template(
        'academics/student_course_approval_fee.html',
        lookups=lookups,
        filters=filters,
        students=clean_json_data(students),
    )

@academics_bp.route('/api/student_course_approval_fee_pending')
@permission_required('Course Allocation Fee Approval For UG/PG')
def student_course_approval_fee_pending():
    emp_id = session.get('emp_id')
    filters = {
        'college_id': request.args.get('college_id', type=int),
        'session_id': request.args.get('session_id', type=int),
        'degree_id': request.args.get('degree_id', type=int),
        'semester_id': request.args.get('semester_id', type=int),
        'branch_id': request.args.get('branch_id', type=int),
        'exconfig_id': request.args.get('exconfig_id', type=int),
    }
    
    if not all([filters['college_id'], filters['session_id'], filters['degree_id'], filters['semester_id'], filters['exconfig_id']]):
        return jsonify([])
        
    students = FeeApprovalModel.get_pending_students(filters, emp_id)
    return jsonify(clean_json_data(students))

@academics_bp.route('/student_course_approval_dean', methods=['GET', 'POST'])
@permission_required('Course Allocation Approval For UG/PG [By Dean]')
def student_course_approval_dean():
    from app.models import DeanApprovalModel
    from app.models.academics import StaffwiseApprovalHelper
    from app.security import is_portal_admin
    user_id = session.get('user_id')
    emp_id = session.get('emp_id')

    if request.method == 'POST':
        _ok, _cat, _msg = StaffwiseApprovalHelper.save_with_feedback(
            DeanApprovalModel,
            ('dean_aprrovalstatus', 'dean_approvalstatus', 'dean_approval_status',
             'deanapprovalstatus', 'deanstatus', 'dean_status'),
            request.form, emp_id, user_id,
            label='College Dean Approval'
        )
        flash(_msg, _cat)
        return redirect(url_for('academics.student_course_approval_dean', **request.args))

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
        students = DeanApprovalModel.get_students_for_approval(filters, emp_id)
        if filters.get('pending') == '1':
            pending_students = DeanApprovalModel.get_pending_students(filters, emp_id)

    colleges = _get_approval_colleges(session.get('selected_loc'), filters.get('college_id'))

    lookups = {
        'colleges': colleges,
        'sessions': InfrastructureModel.get_sessions(),
        'degrees': AcademicsModel.get_college_all_degrees(filters['college_id']) if filters['college_id'] else [],
        'semesters': InfrastructureModel.get_all_semesters(),
        'branches': AcademicsModel.get_college_degree_specializations(filters['college_id'], filters['degree_id']) if (filters['college_id'] and filters['degree_id']) else [],
        'exam_configs': CourseAllocationModel.get_exam_configs(filters['degree_id'], filters['session_id'], filters['semester_id']) if filters['degree_id'] else [],
        'years': AcademicsModel.get_degree_years(),
    }

    return render_template(
        'academics/student_course_approval_dean.html',
        lookups=lookups,
        filters=filters,
        students=clean_json_data(students),
        pending_students=clean_json_data(pending_students),
    )

@academics_bp.route('/student_course_approval_deanpgs', methods=['GET', 'POST'])
@permission_required('Course Allocation Approval For PG [By DeanPGS]')
def student_course_approval_deanpgs():
    from app.models import DeanPgsApprovalModel
    from app.models.academics import StaffwiseApprovalHelper
    from app.security import is_portal_admin
    user_id = session.get('user_id')
    emp_id = session.get('emp_id')

    if request.method == 'POST':
        _ok, _cat, _msg = StaffwiseApprovalHelper.save_with_feedback(
            DeanPgsApprovalModel,
            ('deanpgs_aprrovalstatus', 'deanpgs_approvalstatus', 'deanpgs_approval_status',
             'dean_pgs_aprrovalstatus', 'dean_pgs_approvalstatus', 'dean_pgs_approval_status',
             'pgsdean_aprrovalstatus', 'pgsdean_approvalstatus', 'deanpgsstatus', 'deanpgs_status'),
            request.form, emp_id, user_id,
            label='Dean PGS Approval'
        )
        flash(_msg, _cat)
        return redirect(url_for('academics.student_course_approval_deanpgs', **request.args))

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
        students = DeanPgsApprovalModel.get_students_for_approval(filters, emp_id)
        if filters.get('pending') == '1':
            pending_students = DeanPgsApprovalModel.get_pending_students(filters, emp_id)

    colleges = _get_approval_colleges(session.get('selected_loc'), filters.get('college_id'))

    lookups = {
        'colleges': colleges,
        'sessions': InfrastructureModel.get_sessions(),
        'degrees': AcademicsModel.get_college_pg_degrees(filters['college_id']) if filters['college_id'] else [],
        'semesters': InfrastructureModel.get_all_semesters(),
        'branches': AcademicsModel.get_college_degree_specializations(filters['college_id'], filters['degree_id']) if (filters['college_id'] and filters['degree_id']) else [],
        'exam_configs': CourseAllocationModel.get_exam_configs(filters['degree_id'], filters['session_id'], filters['semester_id']) if filters['degree_id'] else [],
        'years': AcademicsModel.get_degree_years(),
    }

    return render_template(
        'academics/student_course_approval_deanpgs.html',
        lookups=lookups,
        filters=filters,
        students=clean_json_data(students),
        pending_students=clean_json_data(pending_students),
    )


@academics_bp.route('/degree_complete_detail', methods=['GET', 'POST'])
@permission_required('Degree Complete Detail')
def degree_complete_detail():
    from datetime import datetime
    today_dmy = datetime.now().strftime('%d/%m/%Y')
    first_dmy = datetime.now().strftime('01/%m/%Y')
    filters = {
        'college_id': request.args.get('college_id', ''),
        'session_id': request.args.get('session_id', ''),
        'degree_id': request.args.get('degree_id', ''),
        'semester_id': request.args.get('semester_id', ''),
        'completion_date': request.args.get('completion_date', today_dmy),
        'from_date': request.args.get('from_date', first_dmy),
        'to_date': request.args.get('to_date', today_dmy),
        'view': request.args.get('view')
    }

    if request.method == 'POST':
        action = request.form.get('action')
        if action == 'DELETE':
            sdc_id = request.form.get('id')
            if sdc_id and AdmissionModel.delete_degree_complete_master(sdc_id):
                flash('Degree complete record deleted successfully.', 'success')
            else:
                flash('Error deleting degree complete record.', 'danger')
            return redirect(url_for('academics.degree_complete_detail'))
        if action == 'SAVE':
            student_ids = request.form.getlist('chk_student')
            comp_date = request.form.get('completion_date')
            if student_ids and comp_date:
                count = AdmissionModel.save_degree_complete(student_ids, comp_date, filters['college_id'], filters['degree_id'], filters['session_id'], filters['semester_id'], session.get('user_id', 'Admin'))
                flash(f'Degree complete updated for {count} students.', 'success')
            else:
                flash('Please select students and provide a date.', 'warning')
            return redirect(url_for('academics.degree_complete_detail', **request.args))

    students = []
    if filters['college_id'] and filters['session_id'] and filters['degree_id'] and filters['semester_id']:
        if filters['view'] == '1':
            students = AdmissionModel.get_students_for_degree_complete(filters, is_completed=False)

    loc_id = session.get('selected_loc')
    completed_batches = AdmissionModel.get_degree_completed_master_list(
        user_id=session.get('user_id'), loc_id=loc_id
    )
    if loc_id:
        colleges = DB.fetch_all("""
            SELECT pk_collegeid as id,
                   CASE WHEN ISNULL(collegecode, '') <> '' THEN LTRIM(RTRIM(collegename)) + ' ( ' + LTRIM(RTRIM(collegecode)) + ' )'
                        ELSE LTRIM(RTRIM(collegename)) END as name
            FROM SMS_College_Mst WHERE fk_locid = ? ORDER BY collegename
        """, [loc_id])
    else:
        colleges = AcademicsModel.get_colleges_simple()

    lookups = {
        'colleges': colleges,
        'sessions': InfrastructureModel.get_sessions(),
        'degrees': AcademicsModel.get_college_all_degrees(filters['college_id']) if filters['college_id'] else [],
        'semesters': DB.fetch_all("SELECT pk_semesterid, semester_roman FROM SMS_Semester_Mst ORDER BY pk_semesterid")
    }

    return render_template('academics/degree_complete_detail.html', lookups=lookups, filters=filters, students=students, completed_batches=completed_batches, now=datetime.now())

@academics_bp.route('/degree_complete_report')
@permission_required('Degree Complete Detail')
def degree_complete_report():
    import io
    from datetime import datetime
    filters = {
        'college_id': request.args.get('college_id', ''),
        'degree_id': request.args.get('degree_id', ''),
        'from_date': request.args.get('from_date', datetime.now().strftime('%d/%m/%Y')),
        'to_date': request.args.get('to_date', datetime.now().strftime('%d/%m/%Y'))
    }
    
    if not all([filters['college_id'], filters['degree_id'], filters['from_date'], filters['to_date']]):
        flash('Please select all filters for the report.', 'warning')
        return redirect(url_for('academics.degree_complete_detail'))
        
    report_data = AdmissionModel.get_degree_complete_report(filters)
    
    if not report_data:
        flash('No Record Found!', 'warning')
        return redirect(url_for('academics.degree_complete_detail', **request.args))
        
    HINDI_MONTHS = {
        1: 'जनवरी', 2: 'फरवरी', 3: 'मार्च', 4: 'अप्रैल',
        5: 'मई',    6: 'जून',   7: 'जुलाई', 8: 'अगस्त',
        9: 'सितम्बर', 10: 'अक्तूबर', 11: 'नवम्बर', 12: 'दिसम्बर'
    }

    def get_division(cgpa):
        if cgpa is None or cgpa == '':
            return '', ''
        try:
            v = float(cgpa)
        except (ValueError, TypeError):
            return '', ''
        if v >= 7.5:
            return 'First Division with Distinction', 'प्रथम श्रेणी श्रेष्ठता के साथ'
        elif v >= 6.0:
            return 'First Division', 'प्रथम श्रेणी '
        elif v >= 5.0:
            return 'Second Division', 'द्वितीय श्रेणी'
        else:
            return 'Third Division', 'तृतीय श्रेणी'

    expected_cols = ['SrNo', 'DegreeNo', 'AdmissionNo', 'StudentName', 'StudentNameHindi', 'SonDaughter', 'HisHer', 'सुपुत्री सुपुत्र', 'FatherName', 'FatherNameHindi', 'MotherName', 'MotherNameHindi', 'Completion', 'Completion1', 'पूर्णता की तिथि', 'Discipline', 'DegreeNameHindi', 'MarksObtain', 'MaxMarks', 'Division', 'श्रेणी', 'AadharNumber', 'PhotoFileName', 'Percentages', 'MajorField', 'Branchname_hindi']

    import pandas as pd
    out_df = pd.DataFrame(columns=expected_cols)
    for i, row in enumerate(report_data):
        dt = row.get('dgcompleteddate', '')
        if hasattr(dt, 'strftime'):
            comp_date    = dt.strftime('%d/%m/%Y')
            completion1  = dt.strftime('%B, %Y')
            hindi_date   = f"{HINDI_MONTHS.get(dt.month, '')}, {dt.year}"
        else:
            comp_date   = str(dt) if dt else ''
            completion1 = comp_date
            hindi_date  = comp_date

        cgpa = row.get('final_cgpa', '')
        try:
            cgpa_val = round(float(cgpa), 2) if cgpa != '' else ''
        except (ValueError, TypeError):
            cgpa_val = ''
        pct = round(float(cgpa_val) * 10, 2) if cgpa_val != '' else ''
        div_en, div_hi = get_division(cgpa_val)

        out_df.loc[i] = {
            'SrNo':               i + 1,
            'DegreeNo':           '',
            'AdmissionNo':        row.get('AdmissionNo', ''),
            'StudentName':        row.get('fullname', ''),
            'StudentNameHindi':   row.get('fullname_h', '') or english_to_hindi(row.get('fullname', '')),
            'SonDaughter':        'Daughter' if row.get('gender') == 'F' else 'Son',
            'HisHer':             'her'       if row.get('gender') == 'F' else 'his',
            'सुपुत्री सुपुत्र':  'सुपुत्री'  if row.get('gender') == 'F' else 'सुपुत्र',
            'FatherName':         row.get('fname', ''),
            'FatherNameHindi':    row.get('Fnamehindi', '') or english_to_hindi(row.get('fname', '')),
            'MotherName':         row.get('mname', ''),
            'MotherNameHindi':    row.get('Mnamehindi', '') or english_to_hindi(row.get('mname', '')),
            'Completion':         comp_date,
            'Completion1':        completion1,
            'पूर्णता की तिथि':   hindi_date,
            'Discipline':         row.get('degreename', ''),
            'DegreeNameHindi':    row.get('degreename_hindi', '') or english_to_hindi(row.get('degreename', '')),
            'MarksObtain':        cgpa_val,
            'MaxMarks':           10 if cgpa_val != '' else '',
            'Division':           div_en,
            'श्रेणी':             div_hi,
            'AadharNumber':       row.get('AdharNo', ''),
            'PhotoFileName':      row.get('StuImage', ''),
            'Percentages':        pct,
            'MajorField':         row.get('Branchname', ''),
            'Branchname_hindi':   row.get('Branchname_hindi', '') or english_to_hindi(row.get('Branchname', '')),
        }
        
    # --- Professional Excel Report with openpyxl ---
    import openpyxl
    from openpyxl.styles import (PatternFill, Font, Alignment, Border, Side,
                                  GradientFill)
    from openpyxl.utils import get_column_letter

    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = 'Degree Complete'

    # ── Color palette ──────────────────────────────────────────────
    CLR_HEADER_BG   = '1F3864'   # deep navy
    CLR_HEADER_FG   = 'FFFFFF'   # white
    CLR_TITLE_BG    = '2E75B6'   # medium blue
    CLR_TITLE_FG    = 'FFFFFF'
    CLR_SUBHDR_BG   = 'D6E4F0'   # pale blue
    CLR_SUBHDR_FG   = '1F3864'
    CLR_ROW_ODD     = 'FFFFFF'
    CLR_ROW_EVEN    = 'EBF5FB'
    CLR_FOOTER_BG   = 'F2F2F2'
    CLR_ACCENT      = 'F39C12'   # golden accent for distinction rows

    # ── Border helper ──────────────────────────────────────────────
    thin  = Side(style='thin',   color='AAAAAA')
    thick = Side(style='medium', color='1F3864')
    def mk_border(left=thin, right=thin, top=thin, bottom=thin):
        return Border(left=left, right=right, top=top, bottom=bottom)

    outer_border = Border(left=thick, right=thick, top=thick, bottom=thick)

    # ── Column definitions ─────────────────────────────────────────
    # (header label, field key in out_df, width, alignment)
    columns = [
        ('Sr.No',             'SrNo',              6,  'center'),
        ('Degree No',         'DegreeNo',           12, 'center'),
        ('Admission No',      'AdmissionNo',        16, 'center'),
        ('Student Name',      'StudentName',        22, 'left'),
        ('Name (Hindi)',       'StudentNameHindi',   22, 'left'),
        ('Son/Daughter',      'SonDaughter',        12, 'center'),
        ('His/Her',           'HisHer',              8, 'center'),
        ('सुपुत्री/सुपुत्र', 'सुपुत्री सुपुत्र',  14, 'center'),
        ('Father Name',       'FatherName',         22, 'left'),
        ('Father (Hindi)',    'FatherNameHindi',    22, 'left'),
        ('Mother Name',       'MotherName',         22, 'left'),
        ('Mother (Hindi)',    'MotherNameHindi',    22, 'left'),
        ('Completion Date',   'Completion',         16, 'center'),
        ('Completion1',       'Completion1',        16, 'center'),
        ('पूर्णता की तिथि',   'पूर्णता की तिथि',   18, 'center'),
        ('Discipline',        'Discipline',         22, 'left'),
        ('Degree (Hindi)',    'DegreeNameHindi',    22, 'left'),
        ('Marks Obtained',    'MarksObtain',        14, 'center'),
        ('Max Marks',         'MaxMarks',           10, 'center'),
        ('Division',          'Division',           28, 'left'),
        ('श्रेणी',            'श्रेणी',             24, 'left'),
        ('Aadhar Number',     'AadharNumber',       18, 'center'),
        ('Photo File',        'PhotoFileName',      26, 'left'),
        ('Percentage',        'Percentages',        12, 'center'),
        ('Major Field',       'MajorField',         20, 'left'),
        ('Branch (Hindi)',    'Branchname_hindi',   22, 'left'),
    ]
    num_cols = len(columns)

    # ── ROW 1 : Main Title (merged) ────────────────────────────────
    ws.row_dimensions[1].height = 36
    ws.merge_cells(start_row=1, start_column=1, end_row=1, end_column=num_cols)
    c = ws.cell(1, 1,
        value='HARYANA AGRICULTURAL UNIVERSITY, HISAR')
    c.font      = Font(name='Calibri', bold=True, size=18, color=CLR_HEADER_FG)
    c.fill      = PatternFill('solid', fgColor=CLR_HEADER_BG)
    c.alignment = Alignment(horizontal='center', vertical='center')
    c.border    = mk_border(left=thick, right=thick, top=thick, bottom=thin)

    # ── ROW 2 : Sub-Title ─────────────────────────────────────────
    ws.row_dimensions[2].height = 26
    ws.merge_cells(start_row=2, start_column=1, end_row=2, end_column=num_cols)
    c = ws.cell(2, 1, value='Student Degree Complete Report')
    c.font      = Font(name='Calibri', bold=True, size=14, color=CLR_TITLE_FG)
    c.fill      = PatternFill('solid', fgColor=CLR_TITLE_BG)
    c.alignment = Alignment(horizontal='center', vertical='center')
    c.border    = mk_border(left=thick, right=thick, top=thin, bottom=thin)

    # ── ROW 3 : Date range info ────────────────────────────────────
    ws.row_dimensions[3].height = 18
    ws.merge_cells(start_row=3, start_column=1, end_row=3, end_column=num_cols)
    date_info = f"Period: {filters['from_date']}  to  {filters['to_date']}     |     Generated on: {datetime.now().strftime('%d %B %Y  %I:%M %p')}"
    c = ws.cell(3, 1, value=date_info)
    c.font      = Font(name='Calibri', italic=True, size=10, color='555555')
    c.fill      = PatternFill('solid', fgColor='EAF2FF')
    c.alignment = Alignment(horizontal='center', vertical='center')
    c.border    = mk_border(left=thick, right=thick, top=thin, bottom=thick)

    # ── ROW 4 : Column Headers ────────────────────────────────────
    ws.row_dimensions[4].height = 30
    for col_idx, (label, _, width, _align) in enumerate(columns, start=1):
        ws.column_dimensions[get_column_letter(col_idx)].width = width
        c = ws.cell(4, col_idx, value=label)
        c.font      = Font(name='Calibri', bold=True, size=10, color=CLR_SUBHDR_FG)
        c.fill      = PatternFill('solid', fgColor=CLR_SUBHDR_BG)
        c.alignment = Alignment(horizontal='center', vertical='center',
                                wrap_text=True)
        lft = thick if col_idx == 1        else thin
        rgt = thick if col_idx == num_cols else thin
        c.border = Border(left=lft, right=rgt, top=thick, bottom=thick)

    # ── DATA ROWS ─────────────────────────────────────────────────
    for row_idx, (_, row_data) in enumerate(out_df.iterrows(), start=5):
        ws.row_dimensions[row_idx].height = 17
        is_even      = (row_idx % 2 == 0)
        is_distinct  = 'distinction' in str(row_data.get('Division', '')).lower()
        row_bg = 'FFF8E7' if is_distinct else (CLR_ROW_EVEN if is_even else CLR_ROW_ODD)

        for col_idx, (_, field, _, align) in enumerate(columns, start=1):
            val = row_data.get(field, '')
            c   = ws.cell(row_idx, col_idx, value=val)
            c.font      = Font(name='Calibri', size=9,
                               bold=(col_idx == 1),
                               color='1A1A1A')
            c.fill      = PatternFill('solid', fgColor=row_bg)
            c.alignment = Alignment(horizontal=align, vertical='center',
                                    wrap_text=False)
            lft = thick if col_idx == 1        else thin
            rgt = thick if col_idx == num_cols else thin
            c.border = Border(left=lft, right=rgt, top=thin, bottom=thin)

    # ── FOOTER ROW ────────────────────────────────────────────────
    last_row = 5 + len(out_df)
    ws.row_dimensions[last_row].height = 18
    ws.merge_cells(start_row=last_row, start_column=1,
                   end_row=last_row, end_column=num_cols)
    c = ws.cell(last_row, 1,
        value=f'Total Records: {len(out_df)}     |     HAU ERP System  —  Confidential')
    c.font      = Font(name='Calibri', bold=True, size=9, color='555555')
    c.fill      = PatternFill('solid', fgColor=CLR_FOOTER_BG)
    c.alignment = Alignment(horizontal='right', vertical='center')
    c.border    = mk_border(left=thick, right=thick, top=thick, bottom=thick)

    # ── Freeze panes below header row ────────────────────────────
    ws.freeze_panes = 'A5'

    # ── Auto-filter on header row ─────────────────────────────────
    ws.auto_filter.ref = (
        f'A4:{get_column_letter(num_cols)}{4 + len(out_df)}'
    )

    # ── Print settings ────────────────────────────────────────────
    ws.page_setup.orientation = 'landscape'
    ws.page_setup.fitToWidth  = 1
    ws.print_title_rows       = '1:4'

    output = io.BytesIO()
    wb.save(output)
    output.seek(0)
    return send_file(output, download_name="DegreeComplete Report (5).xlsx", as_attachment=True, mimetype='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet')

@academics_bp.route('/api/get_college_degrees')
def get_college_degrees_query_api():
    college_id = request.args.get('college_id')
    type_tp = request.args.get('type_tp')
    if not college_id:
        return jsonify([])
    if type_tp == 'U':
        degrees = AcademicsModel.get_college_ug_degrees(college_id)
    else:
        degrees = AcademicsModel.get_college_degrees(college_id)
    return jsonify(clean_json_data(degrees))

@academics_bp.route('/api/get_degree_branches')
def get_degree_branches_query_api():
    college_id = request.args.get('college_id')
    degree_id = request.args.get('degree_id')
    if not degree_id:
        return jsonify([])
    branches = AcademicsModel.get_degree_branches(degree_id)
    return jsonify(clean_json_data(branches))

@academics_bp.route('/api/get_teachers')
def get_teachers_api():
    college_id = request.args.get('college_id')
    if not college_id:
        return jsonify([])
    teachers = AdvisorAllocationModel.get_teachers_for_dropdown(college_id)
    return jsonify(clean_json_data(teachers))

@academics_bp.route('/api/employee_mapped_degrees')
def get_employee_mapped_degrees():
    """Return degree IDs already mapped to a given user."""
    user_id = request.args.get('user_id')
    if not user_id:
        return jsonify([])
    rows = DB.fetch_all("""
        SELECT FK_DegreeID AS degree_id
        FROM SMS_EmployeeDegreeMap
        WHERE FK_USERID = ?
    """, [user_id])
    return jsonify([r['degree_id'] for r in rows])

@academics_bp.route('/course_offered_by_hod', methods=['GET', 'POST'])
@permission_required('Course Offer (By HOD)')
def course_offered_by_hod():
    loc_id = session.get('selected_loc', '')
    lookups = {
        'colleges': DB.fetch_all("SELECT pk_collegeid as id, collegename + ' (' + ISNULL(collegecode, '') + ')' as name FROM SMS_College_Mst WHERE fk_locid = ?", [loc_id]),
        'sessions': InfrastructureModel.get_sessions(),
        'semesters': DB.fetch_all("SELECT pk_semesterid as id, semester_roman as name FROM SMS_Semester_Mst ORDER BY semesterorder"),
        'years': DB.fetch_all("SELECT pk_degreeyearid as id, degreeyear_char as name FROM SMS_DegreeYear_Mst ORDER BY dgyearorder")
    }
    filters = {
        'college_id': request.args.get('college_id') or request.form.get('college_id', ''),
        'session_id': request.args.get('session_id') or request.form.get('session_id', ''),
        'degree_id': request.args.get('degree_id') or request.form.get('degree_id', ''),
        'semester_id': request.args.get('semester_id') or request.form.get('semester_id', ''),
        'year_id': request.args.get('year_id') or request.form.get('year_id', '')
    }
    courses = []
    if request.method == 'POST':
        action = request.form.get('action')
        if action == 'GET_COURSES':
            if all([filters['college_id'], filters['session_id'], filters['degree_id'], filters['semester_id'], filters['year_id']]):
                courses = DB.fetch_all("""
                    SELECT pk_courseid as id, coursecode, coursename, crhr_theory, crhr_practical, 0 as is_offered
                    FROM SMS_Course_Mst
                    WHERE ISNULL(isobsolete, 0) = 0
                    ORDER BY coursecode
                """)
    return render_template('academics/course_offered_by_hod.html', lookups=lookups, filters=filters, courses=courses)


# ==============================================================================
# ADMISSION & ACADEMICS HOME DASHBOARD (ROLE-BASED 6-CHART STATISTICS - MID 55)
# ==============================================================================
@academics_bp.route('/dashboard')
def dashboard():
    from app.models.academics import AcademicsDashboardModel
    from app.models.dashboard_scope import DashboardScopeModel

    view_as = (request.args.get('view_as') or '').strip().lower()
    scope = DashboardScopeModel.resolve(
        session.get('user_id'), session.get('emp_id'), session.get('selected_loc'), view_as=view_as
    )
    sessions, colleges, degrees = AcademicsDashboardModel.get_filter_lookups(scope=scope)
    session_id = request.args.get('session_id', type=int) or AcademicsDashboardModel.get_default_session_id(scope=scope)
    college_id = request.args.get('college_id', type=int) or 0
    degree_id = request.args.get('degree_id', type=int) or 0
    stats = AcademicsDashboardModel.get_dashboard_stats(
        session_id=session_id,
        college_id=college_id or None,
        degree_id=degree_id or None,
        scope=scope,
    )
    return render_template(
        'academics/dashboard.html',
        sessions=sessions,
        colleges=colleges,
        degrees=degrees,
        stats=stats,
        dash_scope=scope,
        view_as=view_as,
        selected_session_id=stats['session_id'],
        selected_college_id=int(stats.get('college_id') or 0),
        selected_degree_id=int(stats.get('degree_id') or 0),
    )


@academics_bp.route('/api/dashboard_stats')
def dashboard_stats_api():
    from app.models.academics import AcademicsDashboardModel
    from app.models.dashboard_scope import DashboardScopeModel

    view_as = (request.args.get('view_as') or '').strip().lower()
    scope = DashboardScopeModel.resolve(
        session.get('user_id'), session.get('emp_id'), session.get('selected_loc'), view_as=view_as
    )
    session_id = request.args.get('session_id', type=int)
    college_id = request.args.get('college_id', type=int) or None
    degree_id = request.args.get('degree_id', type=int) or None
    stats = AcademicsDashboardModel.get_dashboard_stats(
        session_id=session_id,
        college_id=college_id,
        degree_id=degree_id,
        scope=scope,
    )
    return jsonify(clean_json_data(stats))
