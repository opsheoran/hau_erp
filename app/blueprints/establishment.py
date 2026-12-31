from flask import Blueprint, render_template, request, jsonify, session, redirect, url_for, flash
from app.models import (
    EstablishmentModel, NavModel, EmployeeModel, DesignationCategoryModel, 
    EmployeeDocumentModel, EmployeeQualificationModel, EmployeePermissionModel, 
    EmployeeFamilyModel, EmployeeNomineeModel, EmployeeBookModel, LTCModel, 
    PreviousJobModel, ForeignVisitModel, TrainingModel, DeptExamModel, 
    ServiceVerificationModel, SARModel, FirstAppointmentModel, IncrementModel, 
    NoDuesModel, EarnedLeaveModel, DisciplinaryModel, LoanModel, EmployeeLoanModel, BookGrantModel, BonusModel, AppointingAuthorityModel, NonTeachingPromotionModel
)
from app.db import DB
from app.security import safe_int
from app.utils import get_pagination, to_int
from functools import wraps
import math

establishment_bp = Blueprint('establishment', __name__)

ESTABLISHMENT_MENU_CONFIG = {
    'Masters': {
        'Masters': {
            'Establishment Masters': [
                'City-Category Master', 'City Master', 'Salutation Master', 'Religion Master',
                'Relation Master', 'Category Master', 'Gad-Nongad Master', 'Class Master', 'Discipline Master',
                'Marital Status Master', 'Funds Sponsor Master', 'ExamType Master', 'Designation Category',
                'Check List Master', 'Create Committee Member'
            ],
            'Employee Masters': [
                'Department Master', 'Section Master', 'Designation Master', 'Employee Master',
                'Employee Master Scheme Wise', 'Recruitment Employee Import'
            ],
            'SAR Masters': [
                'SAR Category Master', 'SAR Activity Master', 'SAR Grade Master', 'SAR Employee Master'
            ]
        }
    },
    'Transactions': {
        'Transactions': {
            'Personal Details': [
                'Employee Demographic Details', 'Employee Document Details', 'Education Qualification Details',
                'Employee Permission of Qualification Details', 'Employee Family Details',
                'Employee Nominee Details', 'Employee Books Details', 'LTC Detail',
                'Earned Leave Details', 'Check List Details'
            ],
            'Job Details': [
                'Employee Previous Job Details', 'Employee Foreign Visit Details', 'Employee Training Details',
                'Employee Departmental Exam Details', 'Employee Service Verification Details',
                'Disciplinary Action/Reward Details', 'Employee Loan Details', 'Employee Book Grant Amount Details',
                'Employee Bonus Amount Details'
            ],
            'Increment/Promotion': [
                'SAR/ACR Admin Transaction', 'Employee First Appointment Details', 'Emp Increment Payrevision',
                'Employee Promotion/Financial Up-gradation', 'Service Book Payroll Sync', 'Employee No-Dues Detail',
                'Appointing Authority', 'Controlling DDO Department Reliving', 'Controlling DDO Department Joining',
                'Non Teaching Employee Promotion Verification', 'Non Teaching Employee Promotion Approval',
                'Non Teaching VC Promotion Approval'
            ]
        }
    },
    'Reports': {
        'Reports': {
            'Reports': [
                'Employee Service Book Report', 'Establishment OfficeWise Report', 'Organisation Data',
                'Generate Seniority List'
            ]
        }
    }
}

def _has_establishment_access():
    """Verify user has Establishment administrative page permission (OWASP A01)."""
    uid = session.get('user_id')
    if not uid:
        return False
    from app.security import is_portal_admin
    if is_portal_admin(uid):
        return True
    loc_id = session.get('selected_loc')
    for cap in ('Employee Master', 'SAR Employee Master', 'SAR/ACR Admin Transaction', 'Employee Demographic Details', 'Check List Details'):
        try:
            p = NavModel.check_permission(uid, loc_id, cap)
            if p and p.get('AllowView'):
                return True
        except Exception:
            continue
    return False


_SHARED_ESTABLISHMENT_MODULES = {
    '/establishment/class_master': {30, 72},
    '/establishment/department_master': {30, 72},
    '/establishment/designation_master': {30, 70, 72},
    '/establishment/religion_master': {30, 72},
    '/establishment/section_master': {30, 72},
    '/establishment/category_master': {30, 72},
    '/establishment/discipline_master': {70, 72},
    '/establishment/employee_master': {13, 72},
    '/establishment/employee_master_scheme_wise': {13, 72},
    '/establishment/employee_demographic_details': {13, 72},
    '/establishment/employee_previous_job_details': {13, 72},
    '/establishment/employee_nominee_details': {13, 51, 72},
    '/establishment/employee_book_details': {63, 72},
    '/establishment/sar_category_master': {72, 81},
    '/establishment/sar_activity_master': {72, 81},
    '/establishment/sar_grade_master': {72, 81},
    '/establishment/sar_employee_master': {72, 81},
    '/establishment/sar_admin_transaction': {72, 81},
}


@establishment_bp.before_request
def ensure_establishment_module():
    is_api = request.path.startswith('/establishment/api/')
    if 'user_id' not in session:
        if is_api:
            return jsonify({'error': 'Unauthorized'}), 401
        return redirect(url_for('auth.login'))
    if is_api and not request.path.startswith('/establishment/api/employee/search'):
        has_access = _has_establishment_access()
        if not has_access and request.path.startswith('/establishment/api/emp_cascade'):
            try:
                from app.blueprints.payroll import _has_payroll_access
                has_access = _has_payroll_access()
            except Exception:
                has_access = False
        if not has_access:
            return jsonify({'error': 'Forbidden: Establishment privileges required'}), 403
    if not is_api:
        allowed_mods = _SHARED_ESTABLISHMENT_MODULES.get(request.path)
        curr_mod = to_int(session.get('current_module_id') or 0)
        if not (allowed_mods and curr_mod in allowed_mods):
            session['current_module_id'] = 72
        session['ui_mode'] = 'standard'


@establishment_bp.route('/api/emp_cascade')
def api_emp_cascade():
    """Shared cascading lookups (Controlling->DDO->Location, DDO->Mapped Depts, Dept->Section, Fund->Scheme, PayMatrix)."""
    from app.models.hrms_payroll import HrmsPayrollModel
    kind = (request.args.get('kind') or '').strip().lower()
    if kind == 'ddos':
        return jsonify(HrmsPayrollModel.get_ddos_by_controlling(request.args.get('controlling_id', '')))
    if kind == 'locations':
        return jsonify(HrmsPayrollModel.get_locations_by_office(
            request.args.get('controlling_id', ''), request.args.get('ddo_id', '')
        ))
    if kind == 'departments':
        return jsonify(HrmsPayrollModel.get_depts_by_ddo(request.args.get('ddo_id', '')))
    if kind == 'sections':
        return jsonify(HrmsPayrollModel.get_sections_by_dept(request.args.get('dept_id', '')))
    if kind == 'scheme_groups':
        return jsonify(HrmsPayrollModel.get_scheme_groups_by_fund(request.args.get('fund_id', '')))
    if kind == 'scheme_codes':
        return jsonify(HrmsPayrollModel.get_scheme_codes(
            request.args.get('fund_id', ''), request.args.get('group_id', '')
        ))
    if kind == 'paymatrix_basic':
        lt = (request.args.get('level_type') or '').strip()
        gid = (request.args.get('grade_id') or '').strip()
        hl = (request.args.get('hl') or '').strip()
        vl = (request.args.get('vl') or '').strip()
        if lt and hl and vl:
            where = " WHERE LevelType = ? AND HLevel = ? AND VLevel = ? "
            params = [lt, hl, vl]
            if gid:
                where += " AND fk_gradeid = ? "
                params.append(gid)
            row = DB.fetch_one(f"SELECT TOP 1 PayAmount, fk_gradeid FROM SAL_PayMatrix_mst {where}", params)
            if not row and gid:
                row = DB.fetch_one(
                    "SELECT TOP 1 PayAmount, fk_gradeid FROM SAL_PayMatrix_mst WHERE LevelType = ? AND HLevel = ? AND VLevel = ?",
                    [lt, hl, vl],
                )
            if row and row.get('PayAmount') is not None:
                return jsonify({'found': True, 'basic': str(row['PayAmount'])})
        return jsonify({'found': False, 'basic': ''})
    return jsonify([])

_CAPTION_ALIASES = {
    'City-Category Master': ('City-Category Master', 'City Category Master'),
    'City Category Master': ('City-Category Master', 'City Category Master'),
    'Designation Category': ('Designation Category', 'Designation Category Master'),
    'Designation Category Master': ('Designation Category', 'Designation Category Master'),
}

def permission_required(page_caption):
    def decorator(f):
        @wraps(f)
        def decorated_function(*args, **kwargs):
            if 'user_id' not in session: return redirect(url_for('auth.login'))
            user_id = session['user_id']
            loc_id = session.get('selected_loc')
            captions = _CAPTION_ALIASES.get(page_caption, (page_caption,))
            perm = None
            for cap in captions:
                p = NavModel.check_permission(user_id, loc_id, cap)
                if p and p.get('AllowView'):
                    perm = p
                    break
            if not perm:
                flash(f'Access Denied: You do not have View right for "{page_caption}" at this location.', 'perm_denied')
                return redirect(url_for('main.index'))
            request.page_perms = perm
            return f(*args, **kwargs)
        return decorated_function
    return decorator

@establishment_bp.route('/api/employee/search')
def api_employee_search():
    term = request.args.get('term', '')
    if len(term) < 2: return jsonify([])
    retired = str(request.args.get('retired') or '').strip() == '1'
    left_flag = 'Y' if retired else 'N'
    query = """
        SELECT TOP 100
            E.pk_empid as id, 
            E.empname as name, 
            E.empcode as code, 
            ISNULL(D.designation, '') as designation,
            ISNULL(DP.description, '') as department
        FROM SAL_Employee_Mst E
        LEFT JOIN SAL_Designation_Mst D ON E.fk_desgid = D.pk_desgid
        LEFT JOIN Department_Mst DP ON E.fk_deptid = DP.pk_deptid
        WHERE (E.empname LIKE ? OR E.empcode LIKE ?) AND ISNULL(E.employeeleftstatus, 'N') = ?
        ORDER BY E.empname
    """
    return jsonify(DB.fetch_all(query, [f'%{term}%', f'%{term}%', left_flag]))

@establishment_bp.route('/api/location/ddos')
def api_location_ddos():
    loc_id = (request.args.get('loc') or request.args.get('loc_id') or '').strip()
    if not loc_id:
        return jsonify([])
    rows = DB.fetch_all("""
        SELECT DISTINCT D.pk_ddoid AS id, LTRIM(RTRIM(D.Description)) AS name, LTRIM(RTRIM(ISNULL(D.Code, ''))) AS code
        FROM DDO_Mst D
        INNER JOIN DDO_Loc_Mapping M ON D.pk_ddoid = M.fk_ddoid
        WHERE M.fk_locid = ?
        ORDER BY LTRIM(RTRIM(D.Description))
    """, [loc_id])
    return jsonify(rows or [])

@establishment_bp.route('/api/employee/details/<emp_id>')
def api_employee_details(emp_id):
    row = DB.fetch_one("""
        SELECT TOP 1 pk_empid, empcode, empname, fk_deptid, fk_desgid, fk_locid, fk_ddoid
        FROM SAL_Employee_Mst
        WHERE pk_empid = ?
    """, [emp_id])
    return jsonify(row or {})

@establishment_bp.route('/api/student/search')
def api_student_search():
    term = (request.args.get('term') or '').strip()
    if len(term) < 2:
        return jsonify([])
    rows = DB.fetch_all("""
        SELECT TOP 100
            S.pk_sid AS id,
            LTRIM(RTRIM(ISNULL(S.fullname, ''))) AS name,
            LTRIM(RTRIM(ISNULL(S.enrollmentno, ISNULL(S.AdmissionNo, '')))) AS code,
            ISNULL(D.degreename, '') AS designation,
            ISNULL(C.collegename, '') AS department
        FROM SMS_Student_Mst S
        LEFT JOIN SMS_Degree_Mst D ON S.fk_degreeid = D.pk_degreeid
        LEFT JOIN SMS_College_Mst C ON S.fk_collegeid = C.pk_collegeid
        WHERE S.fullname LIKE ? OR S.enrollmentno LIKE ? OR S.AdmissionNo LIKE ?
        ORDER BY S.fullname
    """, [f'%{term}%', f'%{term}%', f'%{term}%'])
    return jsonify(rows or [])

@establishment_bp.route('/api/student/details/<sid>')
def api_student_details(sid):
    row = DB.fetch_one("""
        SELECT TOP 1 pk_sid, fullname, enrollmentno, AdmissionNo, fk_collegeid, fk_degreeid, fk_branchid
        FROM SMS_Student_Mst
        WHERE pk_sid = ?
    """, [sid])
    return jsonify(row or {})

@establishment_bp.route('/employee_demographic_details', methods=['GET', 'POST'])
@permission_required('Employee Demographic Details')
def employee_demographic_details():
    from flask import make_response
    from app.security import safe_str
    user_id = session.get('user_id'); perm = request.page_perms
    emp_id = safe_str(request.args.get('emp_id'), 15)
    edit_id = safe_str(request.args.get('edit_id'), 15)

    if request.method == 'POST':
        action = (request.form.get('action') or '').strip().upper()
        if action == 'RESET':
            return redirect(url_for('establishment.employee_demographic_details'))
        if not perm.get('AllowAdd') and not perm.get('AllowUpdate'):
            flash('You do not have permission to save.', 'danger')
            return redirect(url_for('establishment.employee_demographic_details'))

        target_emp_id = safe_str(request.form.get('emp_id'), 15)
        if not target_emp_id:
            flash('Please select an employee first.', 'warning')
            return redirect(url_for('establishment.employee_demographic_details'))

        try:
            EmployeeModel.save_demographic_details(request.form, user_id)
            flash('Data updated successfully.', 'success')
            return redirect(url_for('establishment.employee_demographic_details', edit_id=target_emp_id))
        except Exception as e:
            flash(f'Error: {str(e)}', 'danger')
            return redirect(url_for('establishment.employee_demographic_details', edit_id=target_emp_id))

    has_filter_args = any(
        k in request.args for k in (
            's_emp_code', 's_manual_code', 's_emp_name', 's_ddo_id', 's_loc_id',
            's_dept_id', 's_desg_id', 's_nature_id', 's_city_id', 's_fund_id',
        )
    )
    default_ddo_id = ''
    if not has_filter_args:
        sel_loc = safe_str(session.get('selected_loc'), 20)
        if sel_loc:
            mapped_ddo = DB.fetch_scalar("SELECT TOP 1 fk_ddoid FROM DDO_Loc_Mapping WHERE fk_locid = ?", [sel_loc])
            if mapped_ddo:
                default_ddo_id = str(mapped_ddo).strip()

    filters = {
        's_emp_code': safe_str(request.args.get('s_emp_code'), 25),
        's_manual_code': safe_str(request.args.get('s_manual_code'), 50),
        's_emp_name': safe_str(request.args.get('s_emp_name'), 255),
        's_ddo_id': safe_str(request.args.get('s_ddo_id'), 15) if has_filter_args else default_ddo_id,
        's_loc_id': safe_str(request.args.get('s_loc_id'), 15),
        's_dept_id': safe_str(request.args.get('s_dept_id'), 15),
        's_desg_id': safe_str(request.args.get('s_desg_id'), 15),
        's_nature_id': safe_str(request.args.get('s_nature_id'), 15),
        's_city_id': safe_str(request.args.get('s_city_id'), 15),
        's_fund_id': safe_str(request.args.get('s_fund_id'), 15),
        's_sort_by': safe_str(request.args.get('s_sort_by'), 30) or 'manualempcode',
    }

    where = " WHERE 1=1"
    params = []
    if filters['s_emp_code']: where += ' AND E.empcode LIKE ?'; params.append(f"%{filters['s_emp_code']}%")
    if filters['s_manual_code']: where += ' AND E.manualempcode LIKE ?'; params.append(f"%{filters['s_manual_code']}%")
    if filters['s_emp_name']: where += ' AND E.empname LIKE ?'; params.append(f"%{filters['s_emp_name']}%")
    if filters['s_ddo_id']: where += ' AND E.fk_ddoid = ?'; params.append(filters['s_ddo_id'])
    if filters['s_loc_id']: where += ' AND E.fk_locid = ?'; params.append(filters['s_loc_id'])
    if filters['s_dept_id']: where += ' AND E.fk_deptid = ?'; params.append(filters['s_dept_id'])
    if filters['s_desg_id']: where += ' AND E.fk_desgid = ?'; params.append(filters['s_desg_id'])
    if filters['s_nature_id']: where += ' AND E.fk_natureid = ?'; params.append(filters['s_nature_id'])
    if filters['s_city_id']: where += ' AND E.fk_cityid = ?'; params.append(filters['s_city_id'])
    if filters['s_fund_id']: where += ' AND E.fk_fundid = ?'; params.append(filters['s_fund_id'])

    sort_map = {
        'manualempcode': 'E.manualempcode, E.empname',
        'manual': 'E.manualempcode, E.empname',
        'empname': 'E.empname',
        'name': 'E.empname',
        'fk_locid': 'LOC.locname, E.empname',
        'fk_deptid': 'D.description, E.empname',
        'fk_desgid': 'DS.designation, E.empname',
        'fk_natureid': 'E.fk_natureid, E.empname',
        'fk_cityid': 'E.fk_cityid, E.empname',
    }
    order_by = sort_map.get(filters['s_sort_by'], 'E.manualempcode, E.empname')

    if (request.args.get('export') or '').lower() == 'pdf':
        from app.report_engine import generate_crystal_pdf
        pdf_rows = DB.fetch_all(f'''
            SELECT TOP 500 E.manualempcode, E.empcode, E.empname,
                   ISNULL(LOC.locname, '') as location_name,
                   ISNULL(D.description, '') as dept_name,
                   ISNULL(DS.designation, '') as desg_name,
                   ISNULL(ST.saltype, '') as salary_type
            FROM SAL_Employee_Mst E
            LEFT JOIN Department_Mst D ON E.fk_deptid = D.pk_deptid
            LEFT JOIN SAL_Designation_Mst DS ON E.fk_desgid = DS.pk_desgid
            LEFT JOIN Location_Mst LOC ON E.fk_locid = LOC.pk_locid
            LEFT JOIN SAL_SalaryType_Mst ST ON E.fk_saltypeid = ST.pk_saltypeid
            {where} ORDER BY {order_by}
        ''', params)
        headers = ['S. No.', 'Employee Code(M)', 'Employee Name', 'Location', 'Department', 'Designation', 'Salary Type']
        rows = [[i + 1, r['manualempcode'] or r['empcode'], r['empname'], r['location_name'], r['dept_name'], r['desg_name'], r['salary_type']] for i, r in enumerate(pdf_rows)]
        buf = generate_crystal_pdf(
            title='LIST OF EMPLOYEE DEMOGRAPHIC DETAILS',
            subtitle='CCS HAU Establishment Personal Details Directory',
            filters_meta={'Total Records (Top 500)': len(rows)},
            headers=headers,
            rows=rows,
            landscape_mode=True,
            signature_labels=['Prepared By', 'Verified By'],
        )
        resp = make_response(buf.getvalue())
        resp.headers['Content-Type'] = 'application/pdf'
        resp.headers['Content-Disposition'] = 'inline; filename="Employee_Demographic_Details.pdf"'
        return resp

    page = to_int(request.args.get('page', 1))
    pagination, sql_limit = get_pagination(
        "SAL_Employee_Mst E LEFT JOIN Department_Mst D ON E.fk_deptid = D.pk_deptid LEFT JOIN SAL_Designation_Mst DS ON E.fk_desgid = DS.pk_desgid LEFT JOIN Location_Mst LOC ON E.fk_locid = LOC.pk_locid",
        page, per_page=10, where=where, params=params, order_by=f"ORDER BY {order_by}"
    )

    employees = DB.fetch_all(f'''
        SELECT E.pk_empid as id, E.empcode, E.manualempcode, E.empname,
               D.description as dept_name, DS.designation as desg_name,
               LOC.locname as location_name, ST.saltype as salary_type
        FROM SAL_Employee_Mst E
        LEFT JOIN Department_Mst D ON E.fk_deptid = D.pk_deptid
        LEFT JOIN SAL_Designation_Mst DS ON E.fk_desgid = DS.pk_desgid
        LEFT JOIN Location_Mst LOC ON E.fk_locid = LOC.pk_locid
        LEFT JOIN SAL_SalaryType_Mst ST ON E.fk_saltypeid = ST.pk_saltypeid
        {where} {sql_limit}
    ''', params)

    for emp in employees:
        emp['edit_url'] = url_for('establishment.employee_demographic_details', edit_id=emp['id'], page=pagination['page'], **filters)

    edit_data = EmployeeModel.get_employee_full_details(edit_id or emp_id) if (edit_id or emp_id) else None
    lookups = EmployeeModel.get_full_lookups()
    lookups['ddos_coded'] = DB.fetch_all("""
        SELECT pk_ddoid as id,
               CASE WHEN ISNULL(Code, '') <> '' THEN '[ ' + Code + ' ] ' + Description ELSE Description END as name
        FROM DDO_Mst ORDER BY Code, Description
    """)

    return render_template('establishment/employee_demographic_details.html',
                         edit_data=edit_data, lookups=lookups, perm=perm,
                         employees=employees, filters=filters,
                         pagination=pagination)

@establishment_bp.route('/employee_document_details', methods=['GET', 'POST'])
@permission_required('Employee Document Details')
def employee_document_details():
    import os
    from app.security import safe_str, safe_filename
    user_id = session.get('user_id'); perm = request.page_perms
    emp_id = safe_str(request.args.get('emp_id'), 15)
    edit_id = safe_str(request.args.get('edit_id'), 15)

    if request.method == 'POST':
        action = (request.form.get('action') or 'SAVE').strip().upper()
        if action == 'RESET':
            return redirect(url_for('establishment.employee_document_details'))

        target_emp_id = safe_str(request.form.get('target_emp_id') or emp_id, 15)
        if action == 'DELETE':
            if not perm.get('AllowDelete'):
                flash('You do not have permission to delete.', 'danger')
            else:
                del_id = safe_str(request.form.get('delete_id'), 15)
                try:
                    EmployeeDocumentModel.delete(del_id)
                    flash('Document deleted successfully.', 'success')
                except Exception as e:
                    flash(f'Error deleting document: {str(e)}', 'danger')
            return redirect(url_for('establishment.employee_document_details', emp_id=target_emp_id))

        if not perm.get('AllowAdd') and not perm.get('AllowUpdate'):
            flash('Permission denied.', 'danger')
            return redirect(url_for('establishment.employee_document_details', emp_id=target_emp_id))

        if not target_emp_id:
            flash('Please select an employee first.', 'warning')
            return redirect(url_for('establishment.employee_document_details'))

        doc_id = safe_str(request.form.get('doc_id'), 15)
        cat_id = request.form.get('doc_cat_id')
        att_desig = safe_str(request.form.get('att_designation'), 100)

        file = request.files.get('document_file')
        filename = None
        if file and file.filename:
            ext = os.path.splitext(file.filename)[1].lower()
            if ext not in ['.jpg', '.jpeg', '.pjpeg', '.bmp', '.gif', '.png', '.pdf']:
                flash('Invalid file type.', 'danger')
                return redirect(url_for('establishment.employee_document_details', emp_id=target_emp_id))
            max_size = 5 * 1024 * 1024 if ext == '.pdf' else 2 * 1024 * 1024
            file.seek(0, os.SEEK_END); size = file.tell(); file.seek(0)
            if size > max_size:
                flash(f'File size exceeds limit ({max_size//(1024*1024)}MB).', 'danger')
                return redirect(url_for('establishment.employee_document_details', emp_id=target_emp_id))
            filename = safe_filename(f"{target_emp_id}_{cat_id}_{file.filename}")
            upload_path = os.path.join('app', 'static', 'uploads', 'employee_docs')
            os.makedirs(upload_path, exist_ok=True)
            file.save(os.path.join(upload_path, filename))

        try:
            EmployeeDocumentModel.save({
                'emp_id': target_emp_id, 'doc_id': doc_id, 'cat_id': cat_id,
                'filename': filename, 'att_desig': att_desig
            }, user_id)
            flash('Document saved successfully.', 'success')
        except Exception as e:
            flash(f'Error saving document: {str(e)}', 'danger')
        return redirect(url_for('establishment.employee_document_details', emp_id=target_emp_id))

    employee_info = EmployeeModel.get_employee_full_details(emp_id) if emp_id else None
    documents = EmployeeDocumentModel.get_employee_documents(emp_id) if emp_id else []
    edit_data = EmployeeDocumentModel.get_by_id(edit_id) if edit_id else None
    lookups = {'doc_categories': EmployeeDocumentModel.get_categories()}
    return render_template('establishment/employee_document_details.html',
                         employee_info=employee_info, documents=documents,
                         edit_data=edit_data, lookups=lookups, perm=perm, emp_id=emp_id)

@establishment_bp.route('/employee_qualification_details', methods=['GET', 'POST'])
@permission_required('Education Qualification Details')
def employee_qualification_details():
    import os
    from app.security import safe_str, safe_filename
    user_id = session.get('user_id'); perm = request.page_perms
    emp_id = safe_str(request.args.get('emp_id'), 15)
    edit_id = safe_str(request.args.get('edit_id'), 15)

    if request.method == 'POST':
        action = (request.form.get('action') or 'SAVE').strip().upper()
        if action == 'RESET':
            return redirect(url_for('establishment.employee_qualification_details'))

        target_emp_id = safe_str(request.form.get('target_emp_id') or emp_id, 15)
        if action == 'DELETE':
            if not perm.get('AllowDelete'):
                flash('You do not have permission to delete.', 'danger')
            else:
                try:
                    EmployeeQualificationModel.delete(safe_str(request.form.get('delete_id'), 15))
                    flash('Qualification deleted successfully.', 'success')
                except Exception as e:
                    flash(f'Error: {str(e)}', 'danger')
            return redirect(url_for('establishment.employee_qualification_details', emp_id=target_emp_id))

        if not perm.get('AllowAdd') and not perm.get('AllowUpdate'):
            flash('Permission denied.', 'danger')
            return redirect(url_for('establishment.employee_qualification_details', emp_id=target_emp_id))

        if not target_emp_id:
            flash('Please select an employee first.', 'warning')
            return redirect(url_for('establishment.employee_qualification_details'))

        file = request.files.get('document_file')
        filename = None
        if file and file.filename:
            filename = safe_filename(f"QUAL_{target_emp_id}_{file.filename}")
            upload_path = os.path.join('app', 'static', 'uploads', 'employee_qualifications')
            os.makedirs(upload_path, exist_ok=True)
            file.save(os.path.join(upload_path, filename))

        try:
            data = request.form.to_dict()
            data['emp_id'] = target_emp_id
            data['filename'] = filename
            data['quali_id'] = safe_str(request.form.get('quali_id'), 15)
            EmployeeQualificationModel.save(data, user_id)
            flash('Qualification saved successfully.', 'success')
        except Exception as e:
            flash(f'Error: {str(e)}', 'danger')
        return redirect(url_for('establishment.employee_qualification_details', emp_id=target_emp_id))

    employee_info = EmployeeModel.get_employee_full_details(emp_id) if emp_id else None
    qualifications = EmployeeQualificationModel.get_employee_qualifications(emp_id) if emp_id else []
    edit_data = EmployeeQualificationModel.get_by_id(edit_id) if edit_id else None
    ddos, selected_ddo_id = _get_job_ddo_context(employee_info)
    return render_template('establishment/employee_qualification_details.html',
                         employee_info=employee_info, qualifications=qualifications,
                         edit_data=edit_data, perm=perm, emp_id=emp_id,
                         ddos=ddos, selected_ddo_id=selected_ddo_id)

@establishment_bp.route('/employee_permission_details', methods=['GET', 'POST'])
@permission_required('Employee Permission of Qualification Details')
def employee_permission_details():
    import os
    from app.security import safe_str, safe_int, safe_filename
    user_id = session.get('user_id'); perm = request.page_perms
    emp_id = safe_str(request.args.get('emp_id'), 15)
    edit_id = safe_int(request.args.get('edit_id'), 0)

    if request.method == 'POST':
        action = (request.form.get('action') or 'SAVE').strip().upper()
        if action == 'RESET':
            return redirect(url_for('establishment.employee_permission_details'))

        target_emp_id = safe_str(request.form.get('target_emp_id') or emp_id, 15)
        if action == 'DELETE':
            if not perm.get('AllowDelete'):
                flash('You do not have permission to delete.', 'danger')
            else:
                try:
                    EmployeePermissionModel.delete(safe_int(request.form.get('delete_id'), 0))
                    flash('Record deleted successfully.', 'success')
                except Exception as e:
                    flash(f'Error: {str(e)}', 'danger')
            return redirect(url_for('establishment.employee_permission_details', emp_id=target_emp_id))

        if not perm.get('AllowAdd') and not perm.get('AllowUpdate'):
            flash('Permission denied.', 'danger')
            return redirect(url_for('establishment.employee_permission_details', emp_id=target_emp_id))

        if not target_emp_id:
            flash('Please select an employee first.', 'warning')
            return redirect(url_for('establishment.employee_permission_details'))

        file = request.files.get('document_file')
        filename = None
        if file and file.filename:
            filename = safe_filename(f"PERM_{target_emp_id}_{file.filename}")
            upload_path = os.path.join('app', 'static', 'uploads', 'employee_permissions')
            os.makedirs(upload_path, exist_ok=True)
            file.save(os.path.join(upload_path, filename))

        try:
            data = request.form.to_dict()
            data['emp_id'] = target_emp_id
            data['filename'] = filename
            data['edu_id'] = safe_str(request.form.get('edu_id'), 15)
            EmployeePermissionModel.save(data, user_id)
            flash('Record saved successfully.', 'success')
        except Exception as e:
            flash(f'Error: {str(e)}', 'danger')
        return redirect(url_for('establishment.employee_permission_details', emp_id=target_emp_id))

    employee_info = EmployeeModel.get_employee_full_details(emp_id) if emp_id else None
    permissions = EmployeePermissionModel.get_employee_permissions(emp_id) if emp_id else []
    edit_data = EmployeePermissionModel.get_by_id(edit_id) if edit_id else None
    return render_template('establishment/employee_permission_details.html',
                         employee_info=employee_info, permissions=permissions,
                         edit_data=edit_data, perm=perm, emp_id=emp_id)

@establishment_bp.route('/employee_family_details', methods=['GET', 'POST'])
@permission_required('Employee Family Details')
def employee_family_details():
    import os
    from app.security import safe_str, safe_filename
    user_id = session.get('user_id'); perm = request.page_perms
    emp_id = safe_str(request.args.get('emp_id'), 15)
    edit_id = safe_str(request.args.get('edit_id'), 15)

    if request.method == 'POST':
        action = (request.form.get('action') or 'SAVE').strip().upper()
        if action == 'RESET':
            return redirect(url_for('establishment.employee_family_details'))

        target_emp_id = safe_str(request.form.get('target_emp_id') or emp_id, 15)
        if action == 'DELETE':
            if not perm.get('AllowDelete'):
                flash('You do not have permission to delete.', 'danger')
            else:
                try:
                    EmployeeFamilyModel.delete(safe_str(request.form.get('delete_id'), 15))
                    flash('Family member deleted successfully.', 'success')
                except Exception as e:
                    flash(f'Error: {str(e)}', 'danger')
            return redirect(url_for('establishment.employee_family_details', emp_id=target_emp_id))

        if not perm.get('AllowAdd') and not perm.get('AllowUpdate'):
            flash('Permission denied.', 'danger')
            return redirect(url_for('establishment.employee_family_details', emp_id=target_emp_id))

        if not target_emp_id:
            flash('Please select an employee first.', 'warning')
            return redirect(url_for('establishment.employee_family_details'))

        file = request.files.get('document_file')
        filename = None
        if file and file.filename:
            filename = safe_filename(f"FAM_{target_emp_id}_{file.filename}")
            upload_path = os.path.join('app', 'static', 'uploads', 'employee_family')
            os.makedirs(upload_path, exist_ok=True)
            file.save(os.path.join(upload_path, filename))

        try:
            data = request.form.to_dict()
            data['emp_id'] = target_emp_id
            data['filename'] = filename
            data['family_id'] = safe_str(request.form.get('family_id'), 15)
            EmployeeFamilyModel.save(data, user_id)
            flash('Family details saved successfully.', 'success')
        except Exception as e:
            flash(f'Error: {str(e)}', 'danger')
        return redirect(url_for('establishment.employee_family_details', emp_id=target_emp_id))

    employee_info = EmployeeModel.get_employee_full_details(emp_id) if emp_id else None
    family = EmployeeFamilyModel.get_employee_family(emp_id) if emp_id else []
    edit_data = EmployeeFamilyModel.get_by_id(edit_id) if edit_id else None
    lookups = {
        'relations': DB.fetch_all("SELECT Pk_Relid as id, Relation_name as name FROM Relation_MST ORDER BY Relation_name")
    }
    return render_template('establishment/employee_family_details.html',
                         employee_info=employee_info, family=family,
                         edit_data=edit_data, lookups=lookups, perm=perm, emp_id=emp_id)

@establishment_bp.route('/employee_nominee_details', methods=['GET', 'POST'])
@permission_required('Employee Nominee Details')
def employee_nominee_details():
    import os
    from app.security import safe_str, safe_filename
    user_id = session.get('user_id'); perm = request.page_perms
    emp_id = safe_str(request.args.get('emp_id'), 15)
    edit_name = safe_str(request.args.get('edit_name'), 255)

    if request.method == 'POST':
        action = (request.form.get('action') or 'SAVE').strip().upper()
        if action == 'RESET':
            return redirect(url_for('establishment.employee_nominee_details'))

        target_emp_id = safe_str(request.form.get('target_emp_id') or emp_id, 15)
        if action == 'DELETE':
            if not perm.get('AllowDelete'):
                flash('You do not have permission to delete.', 'danger')
            else:
                del_name = safe_str(request.form.get('delete_name'), 255)
                try:
                    EmployeeNomineeModel.delete(target_emp_id, del_name)
                    flash('Nominee deleted successfully.', 'success')
                except Exception as e:
                    flash(f'Error: {str(e)}', 'danger')
            return redirect(url_for('establishment.employee_nominee_details', emp_id=target_emp_id))

        if not perm.get('AllowAdd') and not perm.get('AllowUpdate'):
            flash('Permission denied.', 'danger')
            return redirect(url_for('establishment.employee_nominee_details', emp_id=target_emp_id))

        if not target_emp_id:
            flash('Please select an employee first.', 'warning')
            return redirect(url_for('establishment.employee_nominee_details'))

        file = request.files.get('document_file')
        filename = None
        if file and file.filename:
            filename = safe_filename(f"NOM_{target_emp_id}_{file.filename}")
            upload_path = os.path.join('app', 'static', 'uploads', 'employee_nominees')
            os.makedirs(upload_path, exist_ok=True)
            file.save(os.path.join(upload_path, filename))

        try:
            data = request.form.to_dict()
            data['emp_id'] = target_emp_id
            data['filename'] = filename
            data['old_nominee_name'] = safe_str(request.form.get('old_nominee_name'), 255)
            EmployeeNomineeModel.save(data, user_id)
            flash('Nominee details saved successfully.', 'success')
        except Exception as e:
            flash(f'Error: {str(e)}', 'danger')
        return redirect(url_for('establishment.employee_nominee_details', emp_id=target_emp_id))

    employee_info = EmployeeModel.get_employee_full_details(emp_id) if emp_id else None
    if employee_info:
        if not employee_info.get('pftype_desc'):
            pf_type_map = {10: 'GPF', 125: 'CPF', 107: 'NPS'}
            employee_info['pftype_desc'] = pf_type_map.get(employee_info.get('fk_fundid'), 'N/A')
        employee_info['pfileno_display'] = employee_info.get('gpfno') or employee_info.get('pfileno') or 'N/A'

    nominees = EmployeeNomineeModel.get_employee_nominees(emp_id) if emp_id else []
    edit_data = EmployeeNomineeModel.get_by_name(emp_id, edit_name) if (emp_id and edit_name) else None

    page = to_int(request.args.get('page', 1))
    from app.security import is_portal_admin
    nom_where = " WHERE E.employeeleftstatus = 'N'"
    nom_params = []
    sel_loc = safe_str(session.get('selected_loc'), 20)
    if sel_loc and not is_portal_admin(user_id):
        mapped_ddo = DB.fetch_scalar("SELECT TOP 1 fk_ddoid FROM DDO_Loc_Mapping WHERE fk_locid = ?", [sel_loc])
        if mapped_ddo:
            nom_where += " AND E.fk_ddoid = ?"
            nom_params.append(str(mapped_ddo).strip())
    pagination, sql_limit = get_pagination("SAL_Employee_Mst E", page, per_page=10, where=nom_where, params=nom_params, order_by="ORDER BY E.empname")
    emp_list = DB.fetch_all(f"""
        SELECT E.pk_empid as id, E.empcode, E.empname,
               ISNULL(D.description, '') as dept_name,
               ISNULL(DS.designation, '') as desg_name
        FROM SAL_Employee_Mst E
        LEFT JOIN Department_Mst D ON E.fk_deptid = D.pk_deptid
        LEFT JOIN SAL_Designation_Mst DS ON E.fk_desgid = DS.pk_desgid
        {nom_where}
        {sql_limit}
    """, nom_params)

    lookups = {
        'relations': DB.fetch_all("SELECT Pk_Relid as id, Relation_name as name FROM Relation_MST ORDER BY Relation_name"),
        'nominee_types': DB.fetch_all("SELECT pk_headid as id, description as name FROM SAL_Head_Mst WHERE pk_headid IN (10, 14, 15, 27, 92, 94, 107, 125, 137, 138) ORDER BY pk_headid")
    }
    return render_template('establishment/employee_nominee_details.html',
                         employee_info=employee_info, nominees=nominees,
                         edit_data=edit_data, lookups=lookups, perm=perm, emp_id=emp_id,
                         emp_list=emp_list, pagination=pagination)

@establishment_bp.route('/employee_book_details', methods=['GET', 'POST'])
@permission_required('Employee Books Details')
def employee_book_details():
    import os
    from app.security import safe_str, safe_filename
    user_id = session.get('user_id'); perm = request.page_perms
    emp_id = safe_str(request.args.get('emp_id'), 15)
    edit_id = safe_str(request.args.get('edit_id'), 15)

    if request.method == 'POST':
        action = (request.form.get('action') or 'SAVE').strip().upper()
        if action == 'RESET':
            return redirect(url_for('establishment.employee_book_details'))

        target_emp_id = safe_str(request.form.get('target_emp_id') or emp_id, 15)
        if action == 'DELETE':
            if not perm.get('AllowDelete'):
                flash('You do not have permission to delete.', 'danger')
            else:
                try:
                    EmployeeBookModel.delete(safe_str(request.form.get('delete_id'), 15))
                    flash('Record deleted successfully.', 'success')
                except Exception as e:
                    flash(f'Error: {str(e)}', 'danger')
            return redirect(url_for('establishment.employee_book_details', emp_id=target_emp_id))

        if not perm.get('AllowAdd') and not perm.get('AllowUpdate'):
            flash('Permission denied.', 'danger')
            return redirect(url_for('establishment.employee_book_details', emp_id=target_emp_id))

        if not target_emp_id:
            flash('Please select an employee first.', 'warning')
            return redirect(url_for('establishment.employee_book_details'))

        file = request.files.get('document_file')
        filename = None
        if file and file.filename:
            filename = safe_filename(f"BOOK_{target_emp_id}_{file.filename}")
            upload_path = os.path.join('app', 'static', 'uploads', 'employee_books')
            os.makedirs(upload_path, exist_ok=True)
            file.save(os.path.join(upload_path, filename))

        try:
            data = request.form.to_dict()
            data['emp_id'] = target_emp_id
            data['filename'] = filename
            data['issue_id'] = safe_str(request.form.get('issue_id'), 15)
            EmployeeBookModel.save(data, user_id)
            flash('Book details saved successfully.', 'success')
        except Exception as e:
            flash(f'Error: {str(e)}', 'danger')
        return redirect(url_for('establishment.employee_book_details', emp_id=target_emp_id))

    employee_info = EmployeeModel.get_employee_full_details(emp_id) if emp_id else None
    books = EmployeeBookModel.get_employee_books(emp_id) if emp_id else []
    edit_data = EmployeeBookModel.get_by_id(edit_id) if edit_id else None
    ddos, selected_ddo_id = _get_job_ddo_context(employee_info)
    return render_template('establishment/employee_book_details.html',
                         employee_info=employee_info, books=books,
                         edit_data=edit_data, perm=perm, emp_id=emp_id,
                         ddos=ddos, selected_ddo_id=selected_ddo_id)

@establishment_bp.route('/employee_ltc_details', methods=['GET', 'POST'])
@permission_required('LTC Detail')
def employee_ltc_details():
    from app.security import safe_str, safe_int
    user_id = session.get('user_id'); perm = request.page_perms
    emp_id = safe_str(request.args.get('emp_id'), 15)
    edit_id = safe_int(request.args.get('edit_id'), 0)

    if request.method == 'POST':
        action = (request.form.get('action') or 'SAVE').strip().upper()
        if action == 'RESET':
            return redirect(url_for('establishment.employee_ltc_details'))

        target_emp_id = safe_str(request.form.get('emp_id') or request.form.get('target_emp_id') or emp_id, 15)
        if action == 'DELETE':
            if not perm.get('AllowDelete'):
                flash('You do not have permission to delete.', 'danger')
            else:
                try:
                    LTCModel.delete(safe_int(request.form.get('delete_id'), 0))
                    flash('LTC record deleted successfully.', 'success')
                except Exception as e:
                    flash(f'Error: {str(e)}', 'danger')
            return redirect(url_for('establishment.employee_ltc_details', emp_id=target_emp_id))

        if not perm.get('AllowAdd') and not perm.get('AllowUpdate'):
            flash('Permission denied.', 'danger')
            return redirect(url_for('establishment.employee_ltc_details', emp_id=target_emp_id))

        if not target_emp_id:
            flash('Please select an employee first.', 'warning')
            return redirect(url_for('establishment.employee_ltc_details'))

        try:
            data = request.form.to_dict()
            data['emp_id'] = target_emp_id
            data['ltc_id'] = safe_str(request.form.get('ltc_id'), 15)
            LTCModel.save(data, user_id)
            flash('LTC details saved successfully.', 'success')
        except Exception as e:
            flash(f'Error: {str(e)}', 'danger')
        return redirect(url_for('establishment.employee_ltc_details', emp_id=target_emp_id))

    employee_info = EmployeeModel.get_employee_full_details(emp_id) if emp_id else None
    ltc_records = LTCModel.get_employee_ltc(emp_id) if emp_id else []
    edit_data = LTCModel.get_by_id(edit_id) if edit_id else None
    return render_template('establishment/ltc_detail.html',
                         emp=employee_info, ltc_records=ltc_records,
                         edit_data=edit_data, perm=perm, emp_id=emp_id)

@establishment_bp.route('/api/el_employees')
def api_el_employees():
    from app.security import safe_str
    q = safe_str(request.args.get('q'), 80)
    return jsonify(EarnedLeaveModel.search_employees_dropdown(q, limit=150))

@establishment_bp.route('/employee_earned_leave_details', methods=['GET', 'POST'])
@permission_required('Earned Leave Details')
def employee_earned_leave_details():
    import math
    from flask import make_response
    from app.security import safe_str, safe_int
    from app.report_engine import generate_crystal_pdf
    from app.utils import get_pagination_range
    user_id = session.get('user_id'); perm = request.page_perms
    emp_id = safe_str(request.args.get('emp_id'), 25)
    emp_search = safe_str(request.args.get('q'), 80)
    page = max(1, safe_int(request.args.get('page'), 1))

    if (request.args.get('export') or '').lower() in ('pdf', 'excel') and emp_id:
        emp_obj = EmployeeModel.get_employee_full_details(emp_id)
        recs = EarnedLeaveModel.get_employee_el_details(emp_id)
        headers = [
            'S.No.', 'Duty From', 'Duty To', 'Duty Days', 'Leave Earned', 'Leave at Credit',
            'Leave Taken From', 'Leave Taken To', 'Leave Days', 'Balance on Return',
            'ML', 'EOL', 'HPL', 'MT.L/PL', 'CCL', 'SL',
        ]
        rows = [[
            i + 1, r.get('duty_from_fmt') or '', r.get('duty_to_fmt') or '',
            f"{float(r.get('display_days') or 0):.2f}", f"{float(r.get('el_earned') or 0):.2f}",
            f"{float(r.get('el_total') or 0):.2f}", r.get('leave_from_fmt') or '',
            r.get('leave_to_fmt') or '', f"{float(r.get('leave_days') or 0):.2f}",
            f"{float(r.get('el_balance') or 0):.2f}", f"{float(r.get('ML') or 0):.2f}",
            f"{float(r.get('EOL') or 0):.2f}", f"{float(r.get('HPL') or 0):.2f}",
            f"{float(r.get('MTL') or 0):.2f}", f"{float(r.get('CCL') or 0):.2f}",
            f"{float(r.get('SL') or 0):.2f}",
        ] for i, r in enumerate(recs)]
        if (request.args.get('export') or '').lower() == 'excel':
            from app.blueprints.establishment_ext import _export_excel_rows
            title = f"Earned Leave Account - {(emp_obj['empname'] + ' (' + emp_obj['empcode'] + ')') if emp_obj else emp_id}"
            return _export_excel_rows(title, headers, rows, f"EarnedLeave_{emp_id}")
        emp_lbl = f"{emp_obj['empname']} ({emp_obj['empcode']})" if emp_obj else emp_id
        buf = generate_crystal_pdf(
            title='EARNED LEAVE ACCOUNT DETAILS',
            subtitle=f"Employee: {emp_lbl} | Dept: {(emp_obj or {}).get('dept_name', '')} | DOJ: {(emp_obj or {}).get('doj_dmy', '')}",
            filters_meta={
                'Employee': emp_lbl,
                'Designation': (emp_obj or {}).get('designation', ''),
                'Department': (emp_obj or {}).get('dept_name', ''),
                'Date of Joining': (emp_obj or {}).get('doj_dmy', ''),
            },
            headers=headers, rows=rows, landscape_mode=True,
            signature_labels=['Dealing Assistant', 'Superintendent', 'Head of Department / DDO'],
        )
        resp = make_response(buf.getvalue())
        resp.headers['Content-Type'] = 'application/pdf'
        resp.headers['Content-Disposition'] = f'inline; filename="EarnedLeave_{emp_id}.pdf"'
        return resp

    if request.method == 'POST':
        action = (request.form.get('action') or 'SAVE').strip().upper()
        if action == 'RESET':
            return redirect(url_for('establishment.employee_earned_leave_details'))

        target_emp_id = safe_str(request.form.get('target_emp_id') or request.form.get('emp_id') or emp_id, 25)
        if action == 'DELETE':
            if not perm.get('AllowDelete'):
                flash('You do not have permission to delete.', 'danger')
            else:
                try:
                    EarnedLeaveModel.delete(safe_int(request.form.get('delete_id'), 0))
                    flash('Record deleted successfully.', 'success')
                except Exception as e:
                    flash(f'Error: {str(e)}', 'danger')
            return redirect(url_for('establishment.employee_earned_leave_details', emp_id=target_emp_id, q=emp_search))

        if not perm.get('AllowAdd') and not perm.get('AllowUpdate'):
            flash('Permission denied.', 'danger')
            return redirect(url_for('establishment.employee_earned_leave_details', emp_id=target_emp_id, q=emp_search))

        if not target_emp_id:
            flash('Please select an employee first.', 'warning')
            return redirect(url_for('establishment.employee_earned_leave_details'))

        try:
            data = request.form.to_dict()
            data['emp_id'] = target_emp_id
            EarnedLeaveModel.save(data, user_id)
            flash('Earned leave details saved successfully.', 'success')
        except Exception as e:
            flash(f'Error: {str(e)}', 'danger')
        return redirect(url_for('establishment.employee_earned_leave_details', emp_id=target_emp_id, q=emp_search))

    employee_info = EmployeeModel.get_employee_full_details(emp_id) if emp_id else None
    if employee_info and not emp_search:
        emp_search = employee_info.get('empcode') or ''
    employees_list = EarnedLeaveModel.search_employees_dropdown(emp_search, limit=150)
    if employee_info and not any(str(e['id']) == str(emp_id) for e in employees_list):
        employees_list.insert(0, {
            'id': employee_info['pk_empid'],
            'name': f"{employee_info.get('empname', '')} | {employee_info.get('empcode', '')}",
        })

    if emp_id:
        el_records, total = EarnedLeaveModel.get_employee_el_details(emp_id, page=page, per_page=10)
    else:
        el_records, total = [], 0
    total_pages = max(1, math.ceil(total / 10)) if total else 1
    pagination = {
        'page': min(page, total_pages), 'per_page': 10, 'total': total, 'total_pages': total_pages,
        'has_prev': page > 1, 'has_next': page < total_pages,
    }
    page_range = get_pagination_range(pagination['page'], total_pages)

    return render_template('establishment/earned_leave_details.html',
                         emp=employee_info, el_records=el_records,
                         employees_list=employees_list, emp_search=emp_search,
                         pagination=pagination, page_range=page_range,
                         perm=perm, emp_id=emp_id)

def _get_job_ddo_context(employee_info=None):
    """Return all DDOs in live '[ Code ] Description' format and the active/employee DDO ID."""
    ddos = DB.fetch_all("""
        SELECT pk_ddoid as id,
               CASE WHEN NULLIF(LTRIM(RTRIM(ISNULL(Code, ''))), '') IS NOT NULL
                    THEN '[ ' + LTRIM(RTRIM(Code)) + ' ] ' + Description
                    ELSE Description END as name
        FROM DDO_Mst
        ORDER BY Description
    """)
    selected_ddo_id = ''
    if employee_info and employee_info.get('fk_ddoid'):
        selected_ddo_id = str(employee_info['fk_ddoid'])
    else:
        loc_id = session.get('selected_loc')
        if loc_id:
            row = DB.fetch_one("SELECT TOP 1 fk_ddoid FROM DDO_Loc_Mapping WHERE fk_locid = ?", [loc_id])
            if row and row.get('fk_ddoid'):
                selected_ddo_id = str(row['fk_ddoid'])
    return ddos, selected_ddo_id


def _paginate_list(items, page, per_page=10):
    total = len(items)
    total_pages = max(1, (total + per_page - 1) // per_page)
    page = max(1, min(page, total_pages))
    start = (page - 1) * per_page
    paged = items[start:start + per_page]
    pagination = {
        'page': page,
        'per_page': per_page,
        'total': total,
        'total_pages': total_pages,
        'has_prev': page > 1,
        'has_next': page < total_pages,
    }
    return paged, pagination, start


@establishment_bp.route('/employee_previous_job_details', methods=['GET', 'POST'])
@permission_required('Employee Previous Job Details')
def employee_previous_job_details():
    from app.security import safe_str, safe_int
    user_id = session.get('user_id'); perm = request.page_perms
    emp_id = safe_str(request.args.get('emp_id'), 15)
    edit_id = safe_str(request.args.get('edit_id'), 15)
    page = safe_int(request.args.get('page'), 1, 1)

    if request.method == 'POST':
        action = (request.form.get('action') or 'SAVE').strip().upper()
        if action == 'RESET':
            return redirect(url_for('establishment.employee_previous_job_details'))

        target_emp_id = safe_str(request.form.get('target_emp_id') or emp_id, 15)
        if action == 'DELETE':
            if not perm.get('AllowDelete'):
                flash('You do not have permission to delete.', 'danger')
            else:
                try:
                    PreviousJobModel.delete(safe_str(request.form.get('delete_id'), 15))
                    flash('Record deleted successfully.', 'success')
                except Exception as e:
                    flash(f'Error: {str(e)}', 'danger')
            return redirect(url_for('establishment.employee_previous_job_details', emp_id=target_emp_id))

        if not perm.get('AllowAdd') and not perm.get('AllowUpdate'):
            flash('Permission denied.', 'danger')
            return redirect(url_for('establishment.employee_previous_job_details', emp_id=target_emp_id))

        if not target_emp_id:
            flash('Please select an employee first.', 'warning')
            return redirect(url_for('establishment.employee_previous_job_details'))

        try:
            data = request.form.to_dict()
            data['emp_id'] = target_emp_id
            data['job_id'] = safe_str(request.form.get('job_id'), 15)
            PreviousJobModel.save(data, user_id)
            flash('Previous job details saved successfully.', 'success')
        except Exception as e:
            flash(f'Error: {str(e)}', 'danger')
        return redirect(url_for('establishment.employee_previous_job_details', emp_id=target_emp_id))

    employee_info = EmployeeModel.get_employee_full_details(emp_id) if emp_id else None
    all_jobs = PreviousJobModel.get_employee_previous_jobs(emp_id) if emp_id else []
    jobs, pagination, row_offset = _paginate_list(all_jobs, page, 10)
    edit_data = PreviousJobModel.get_by_id(edit_id) if edit_id else None
    ddos, selected_ddo_id = _get_job_ddo_context(employee_info)
    return render_template('establishment/employee_previous_job_details.html',
                         employee_info=employee_info, jobs=jobs,
                         pagination=pagination, row_offset=row_offset,
                         ddos=ddos, selected_ddo_id=selected_ddo_id,
                         edit_data=edit_data, perm=perm, emp_id=emp_id)

@establishment_bp.route('/employee_foreign_visit_details', methods=['GET', 'POST'])
@permission_required('Employee Foreign Visit Details')
def employee_foreign_visit_details():
    from app.security import safe_str, safe_int
    user_id = session.get('user_id'); perm = request.page_perms
    emp_id = safe_str(request.args.get('emp_id'), 15)
    edit_id = safe_str(request.args.get('edit_id'), 15)
    page = safe_int(request.args.get('page'), 1, 1)

    if request.method == 'POST':
        action = (request.form.get('action') or 'SAVE').strip().upper()
        if action == 'RESET':
            return redirect(url_for('establishment.employee_foreign_visit_details'))

        target_emp_id = safe_str(request.form.get('target_emp_id') or emp_id, 15)
        if action == 'DELETE':
            if not perm.get('AllowDelete'):
                flash('You do not have permission to delete.', 'danger')
            else:
                try:
                    ForeignVisitModel.delete(safe_str(request.form.get('delete_id'), 15))
                    flash('Record deleted successfully.', 'success')
                except Exception as e:
                    flash(f'Error: {str(e)}', 'danger')
            return redirect(url_for('establishment.employee_foreign_visit_details', emp_id=target_emp_id))

        if not perm.get('AllowAdd') and not perm.get('AllowUpdate'):
            flash('Permission denied.', 'danger')
            return redirect(url_for('establishment.employee_foreign_visit_details', emp_id=target_emp_id))

        if not target_emp_id:
            flash('Please select an employee first.', 'warning')
            return redirect(url_for('establishment.employee_foreign_visit_details'))

        try:
            data = request.form.to_dict()
            data['emp_id'] = target_emp_id
            data['visit_id'] = safe_str(request.form.get('visit_id'), 15)
            ForeignVisitModel.save(data, user_id)
            flash('Visit details saved successfully.', 'success')
        except Exception as e:
            flash(f'Error: {str(e)}', 'danger')
        return redirect(url_for('establishment.employee_foreign_visit_details', emp_id=target_emp_id))

    employee_info = EmployeeModel.get_employee_full_details(emp_id) if emp_id else None
    all_visits = ForeignVisitModel.get_employee_foreign_visits(emp_id) if emp_id else []
    visits, pagination, row_offset = _paginate_list(all_visits, page, 10)
    edit_data = ForeignVisitModel.get_by_id(edit_id) if edit_id else None
    ddos, selected_ddo_id = _get_job_ddo_context(employee_info)
    lookups = {
        'sponsors': DB.fetch_all("SELECT PK_FSponsor_Id as id, FName as name FROM SAL_FundSponsor_Mst ORDER BY FName ASC")
    }
    return render_template('establishment/employee_foreign_visit_details.html',
                         employee_info=employee_info, visits=visits,
                         pagination=pagination, row_offset=row_offset,
                         ddos=ddos, selected_ddo_id=selected_ddo_id,
                         edit_data=edit_data, lookups=lookups, perm=perm, emp_id=emp_id)

@establishment_bp.route('/employee_training_details', methods=['GET', 'POST'])
@permission_required('Employee Training Details')
def employee_training_details():
    from app.security import safe_str, safe_int
    user_id = session.get('user_id'); perm = request.page_perms
    emp_id = safe_str(request.args.get('emp_id'), 15)
    edit_id = safe_str(request.args.get('edit_id'), 15)
    page = safe_int(request.args.get('page'), 1, 1)

    if request.method == 'POST':
        action = (request.form.get('action') or 'SAVE').strip().upper()
        if action == 'RESET':
            return redirect(url_for('establishment.employee_training_details'))

        target_emp_id = safe_str(request.form.get('target_emp_id') or emp_id, 15)
        if action == 'DELETE':
            if not perm.get('AllowDelete'):
                flash('You do not have permission to delete.', 'danger')
            else:
                try:
                    TrainingModel.delete(safe_str(request.form.get('delete_id'), 15))
                    flash('Record deleted successfully.', 'success')
                except Exception as e:
                    flash(f'Error: {str(e)}', 'danger')
            return redirect(url_for('establishment.employee_training_details', emp_id=target_emp_id))

        if not perm.get('AllowAdd') and not perm.get('AllowUpdate'):
            flash('Permission denied.', 'danger')
            return redirect(url_for('establishment.employee_training_details', emp_id=target_emp_id))

        if not target_emp_id:
            flash('Please select an employee first.', 'warning')
            return redirect(url_for('establishment.employee_training_details'))

        try:
            data = request.form.to_dict()
            data['emp_id'] = target_emp_id
            data['training_id'] = safe_str(request.form.get('training_id'), 15)
            TrainingModel.save(data, user_id)
            flash('Training details saved successfully.', 'success')
        except Exception as e:
            flash(f'Error: {str(e)}', 'danger')
        return redirect(url_for('establishment.employee_training_details', emp_id=target_emp_id))

    employee_info = EmployeeModel.get_employee_full_details(emp_id) if emp_id else None
    all_trainings = TrainingModel.get_employee_trainings(emp_id) if emp_id else []
    trainings, pagination, row_offset = _paginate_list(all_trainings, page, 10)
    edit_data = TrainingModel.get_by_id(edit_id) if edit_id else None
    ddos, selected_ddo_id = _get_job_ddo_context(employee_info)
    lookups = {
        'sponsors': DB.fetch_all("SELECT PK_FSponsor_Id as id, FName as name FROM SAL_FundSponsor_Mst ORDER BY FName ASC")
    }
    return render_template('establishment/employee_training_details.html',
                         employee_info=employee_info, trainings=trainings,
                         pagination=pagination, row_offset=row_offset,
                         ddos=ddos, selected_ddo_id=selected_ddo_id,
                         edit_data=edit_data, lookups=lookups, perm=perm, emp_id=emp_id)

@establishment_bp.route('/employee_departmental_exam_details', methods=['GET', 'POST'])
@permission_required('Employee Departmental Exam Details')
def employee_departmental_exam_details():
    from app.security import safe_str, safe_int
    user_id = session.get('user_id'); perm = request.page_perms
    emp_id = safe_str(request.args.get('emp_id'), 15)
    edit_id = safe_str(request.args.get('edit_id'), 15)
    page = safe_int(request.args.get('page'), 1, 1)

    if request.method == 'POST':
        action = (request.form.get('action') or 'SAVE').strip().upper()
        if action == 'RESET':
            return redirect(url_for('establishment.employee_departmental_exam_details'))

        target_emp_id = safe_str(request.form.get('target_emp_id') or emp_id, 15)
        if action == 'DELETE':
            if not perm.get('AllowDelete'):
                flash('You do not have permission to delete.', 'danger')
            else:
                try:
                    DeptExamModel.delete(safe_str(request.form.get('delete_id'), 15))
                    flash('Record deleted successfully.', 'success')
                except Exception as e:
                    flash(f'Error: {str(e)}', 'danger')
            return redirect(url_for('establishment.employee_departmental_exam_details', emp_id=target_emp_id))

        if not perm.get('AllowAdd') and not perm.get('AllowUpdate'):
            flash('Permission denied.', 'danger')
            return redirect(url_for('establishment.employee_departmental_exam_details', emp_id=target_emp_id))

        if not target_emp_id:
            flash('Please select an employee first.', 'warning')
            return redirect(url_for('establishment.employee_departmental_exam_details'))

        try:
            data = request.form.to_dict()
            data['emp_id'] = target_emp_id
            data['exam_id'] = safe_str(request.form.get('exam_id'), 15)
            DeptExamModel.save(data, user_id)
            flash('Exam details saved successfully.', 'success')
        except Exception as e:
            flash(f'Error: {str(e)}', 'danger')
        return redirect(url_for('establishment.employee_departmental_exam_details', emp_id=target_emp_id))

    employee_info = EmployeeModel.get_employee_full_details(emp_id) if emp_id else None
    all_exams = DeptExamModel.get_employee_exams(emp_id) if emp_id else []
    exams, pagination, row_offset = _paginate_list(all_exams, page, 10)
    edit_data = DeptExamModel.get_by_id(edit_id) if edit_id else None
    ddos, selected_ddo_id = _get_job_ddo_context(employee_info)
    lookups = {
        'exam_types': DB.fetch_all("SELECT Pk_EType_Id as id, ExamType as name FROM SAL_ExamType_Mst ORDER BY ISNULL(DisplayOrder, 999999), Pk_EType_Id")
    }
    return render_template('establishment/employee_departmental_exam_details.html',
                         employee_info=employee_info, exams=exams,
                         pagination=pagination, row_offset=row_offset,
                         ddos=ddos, selected_ddo_id=selected_ddo_id,
                         edit_data=edit_data, lookups=lookups, perm=perm, emp_id=emp_id)

@establishment_bp.route('/employee_service_verification_details', methods=['GET', 'POST'])
@permission_required('Employee Service Verification Details')
def employee_service_verification_details():
    from app.security import safe_str, safe_int
    user_id = session.get('user_id'); perm = request.page_perms
    emp_id = safe_str(request.args.get('emp_id'), 15)
    edit_id = safe_int(request.args.get('edit_id'), 0)
    page = safe_int(request.args.get('page'), 1, 1)

    if request.method == 'POST':
        action = (request.form.get('action') or 'SAVE').strip().upper()
        if action == 'RESET':
            return redirect(url_for('establishment.employee_service_verification_details'))

        target_emp_id = safe_str(request.form.get('target_emp_id') or emp_id, 15)
        if action == 'DELETE':
            if not perm.get('AllowDelete'):
                flash('You do not have permission to delete.', 'danger')
            else:
                try:
                    ServiceVerificationModel.delete(safe_int(request.form.get('delete_id'), 0))
                    flash('Record deleted successfully.', 'success')
                except Exception as e:
                    flash(f'Error: {str(e)}', 'danger')
            return redirect(url_for('establishment.employee_service_verification_details', emp_id=target_emp_id))

        if not perm.get('AllowAdd') and not perm.get('AllowUpdate'):
            flash('Permission denied.', 'danger')
            return redirect(url_for('establishment.employee_service_verification_details', emp_id=target_emp_id))

        if not target_emp_id:
            flash('Please select an employee first.', 'warning')
            return redirect(url_for('establishment.employee_service_verification_details'))

        try:
            data = request.form.to_dict()
            data['emp_id'] = target_emp_id
            data['ver_id'] = safe_str(request.form.get('ver_id'), 15)
            ServiceVerificationModel.save(data, user_id)
            flash('Service verification details saved successfully.', 'success')
        except Exception as e:
            flash(f'Error: {str(e)}', 'danger')
        return redirect(url_for('establishment.employee_service_verification_details', emp_id=target_emp_id))

    employee_info = EmployeeModel.get_employee_full_details(emp_id) if emp_id else None
    all_verifications = ServiceVerificationModel.get_employee_service_verifications(emp_id) if emp_id else []
    verifications, pagination, row_offset = _paginate_list(all_verifications, page, 10)
    edit_data = ServiceVerificationModel.get_by_id(edit_id) if edit_id else None
    ddos, selected_ddo_id = _get_job_ddo_context(employee_info)
    lookups = {
        'natures': DB.fetch_all("SELECT pk_natureid as id, nature as name FROM SAL_Nature_Mst ORDER BY nature")
    }
    return render_template('establishment/employee_service_verification_details.html',
                         employee_info=employee_info, verifications=verifications,
                         pagination=pagination, row_offset=row_offset,
                         ddos=ddos, selected_ddo_id=selected_ddo_id,
                         edit_data=edit_data, lookups=lookups, perm=perm, emp_id=emp_id)

@establishment_bp.route('/employee_disciplinary_details', methods=['GET', 'POST'])
@permission_required('Disciplinary Action/Reward Details')
def employee_disciplinary_details():
    import os
    from app.security import safe_str, safe_int, safe_filename
    user_id = session.get('user_id'); perm = request.page_perms
    emp_id = safe_str(request.args.get('emp_id'), 15)
    edit_id = safe_str(request.args.get('edit_id'), 15)
    page = safe_int(request.args.get('page'), 1, 1)

    if request.method == 'POST':
        action = (request.form.get('action') or 'SAVE').strip().upper()
        if action == 'RESET':
            return redirect(url_for('establishment.employee_disciplinary_details'))

        target_emp_id = safe_str(request.form.get('target_emp_id') or emp_id, 15)
        if action == 'DELETE':
            if not perm.get('AllowDelete'):
                flash('You do not have permission to delete.', 'danger')
            else:
                try:
                    DisciplinaryModel.delete(safe_str(request.form.get('delete_id'), 15))
                    flash('Record deleted successfully.', 'success')
                except Exception as e:
                    flash(f'Error: {str(e)}', 'danger')
            return redirect(url_for('establishment.employee_disciplinary_details', emp_id=target_emp_id))

        if not perm.get('AllowAdd') and not perm.get('AllowUpdate'):
            flash('Permission denied.', 'danger')
            return redirect(url_for('establishment.employee_disciplinary_details', emp_id=target_emp_id))

        if not target_emp_id:
            flash('Please select an employee first.', 'warning')
            return redirect(url_for('establishment.employee_disciplinary_details'))

        file = request.files.get('document_file')
        filename = None
        if file and file.filename:
            filename = safe_filename(f"DISC_{target_emp_id}_{file.filename}")
            upload_path = os.path.join('app', 'static', 'uploads', 'employee_disciplinary')
            os.makedirs(upload_path, exist_ok=True)
            file.save(os.path.join(upload_path, filename))

        try:
            data = request.form.to_dict()
            data['emp_id'] = target_emp_id
            data['filename'] = filename
            data['disc_id'] = safe_str(request.form.get('disc_id'), 15)
            DisciplinaryModel.save(data, user_id)
            flash('Disciplinary record saved successfully.', 'success')
        except Exception as e:
            flash(f'Error: {str(e)}', 'danger')
        return redirect(url_for('establishment.employee_disciplinary_details', emp_id=target_emp_id))

    employee_info = EmployeeModel.get_employee_full_details(emp_id) if emp_id else None
    all_records = DisciplinaryModel.get_employee_records(emp_id) if emp_id else []
    records, pagination, row_offset = _paginate_list(all_records, page, 10)
    edit_data = DisciplinaryModel.get_by_id(edit_id) if edit_id else None
    return render_template('establishment/disciplinary_action_details.html',
                         emp=employee_info, records=records,
                         pagination=pagination, row_offset=row_offset,
                         edit_data=edit_data, perm=perm, emp_id=emp_id)

@establishment_bp.route('/employee_loan_details', methods=['GET', 'POST'])
@permission_required('Employee Loan Details')
def employee_loan_details():
    from app.security import safe_str, safe_int
    user_id = session.get('user_id'); perm = request.page_perms
    emp_id = safe_str(request.args.get('emp_id'), 15)
    edit_id = safe_int(request.args.get('edit_id'), 0)
    page = safe_int(request.args.get('page'), 1, 1)

    if request.method == 'POST':
        action = (request.form.get('action') or 'SAVE').strip().upper()
        if action == 'RESET':
            return redirect(url_for('establishment.employee_loan_details'))

        target_emp_id = safe_str(request.form.get('target_emp_id') or emp_id, 15)
        if action == 'DELETE':
            if not perm.get('AllowDelete'):
                flash('You do not have permission to delete.', 'danger')
            else:
                try:
                    EmployeeLoanModel.delete(safe_int(request.form.get('delete_id'), 0))
                    flash('Record deleted successfully.', 'success')
                except Exception as e:
                    flash(f'Error: {str(e)}', 'danger')
            return redirect(url_for('establishment.employee_loan_details', emp_id=target_emp_id))

        if not perm.get('AllowAdd') and not perm.get('AllowUpdate'):
            flash('Permission denied.', 'danger')
            return redirect(url_for('establishment.employee_loan_details', emp_id=target_emp_id))

        if not target_emp_id:
            flash('Please select an employee first.', 'warning')
            return redirect(url_for('establishment.employee_loan_details'))

        try:
            data = request.form.to_dict()
            data['emp_id'] = target_emp_id
            data['loan_id'] = safe_str(request.form.get('loan_id'), 15)
            EmployeeLoanModel.save(data, user_id)
            flash('Loan details saved successfully.', 'success')
        except Exception as e:
            flash(f'Error: {str(e)}', 'danger')
        return redirect(url_for('establishment.employee_loan_details', emp_id=target_emp_id))

    employee_info = EmployeeModel.get_employee_full_details(emp_id) if emp_id else None
    all_loans = EmployeeLoanModel.get_employee_loans(emp_id) if emp_id else []
    loans, pagination, row_offset = _paginate_list(all_loans, page, 10)
    edit_data = EmployeeLoanModel.get_by_id(edit_id) if edit_id else None
    return render_template('establishment/employee_loan_details.html',
                         employee_info=employee_info, loans=loans,
                         pagination=pagination, row_offset=row_offset,
                         edit_data=edit_data, perm=perm, emp_id=emp_id)

@establishment_bp.route('/employee_book_grant_details', methods=['GET', 'POST'])
@permission_required('Employee Book Grant Amount Details')
def employee_book_grant_details():
    from app.security import safe_str, safe_int
    user_id = session.get('user_id'); perm = request.page_perms
    emp_id = safe_str(request.args.get('emp_id'), 15)
    edit_id = safe_int(request.args.get('edit_id'), 0)
    page = safe_int(request.args.get('page'), 1, 1)

    if request.method == 'POST':
        action = (request.form.get('action') or 'SAVE').strip().upper()
        if action == 'RESET':
            return redirect(url_for('establishment.employee_book_grant_details'))

        target_emp_id = safe_str(request.form.get('target_emp_id') or emp_id, 15)
        if action == 'DELETE':
            if not perm.get('AllowDelete'):
                flash('You do not have permission to delete.', 'danger')
            else:
                try:
                    BookGrantModel.delete(safe_int(request.form.get('delete_id'), 0))
                    flash('Record deleted successfully.', 'success')
                except Exception as e:
                    flash(f'Error: {str(e)}', 'danger')
            return redirect(url_for('establishment.employee_book_grant_details', emp_id=target_emp_id))

        if not perm.get('AllowAdd') and not perm.get('AllowUpdate'):
            flash('Permission denied.', 'danger')
            return redirect(url_for('establishment.employee_book_grant_details', emp_id=target_emp_id))

        if not target_emp_id:
            flash('Please select an employee first.', 'warning')
            return redirect(url_for('establishment.employee_book_grant_details'))

        try:
            data = request.form.to_dict()
            data['emp_id'] = target_emp_id
            data['grant_id'] = safe_str(request.form.get('grant_id'), 15)
            BookGrantModel.save(data, user_id)
            flash('Grant details saved successfully.', 'success')
        except Exception as e:
            flash(f'Error: {str(e)}', 'danger')
        return redirect(url_for('establishment.employee_book_grant_details', emp_id=target_emp_id))

    employee_info = EmployeeModel.get_employee_full_details(emp_id) if emp_id else None
    all_grants = BookGrantModel.get_employee_grants(emp_id) if emp_id else []
    grants, pagination, row_offset = _paginate_list(all_grants, page, 10)
    edit_data = BookGrantModel.get_by_id(edit_id) if edit_id else None
    return render_template('establishment/employee_book_grant_details.html',
                         employee_info=employee_info, grants=grants,
                         pagination=pagination, row_offset=row_offset,
                         edit_data=edit_data, perm=perm, emp_id=emp_id)

@establishment_bp.route('/employee_bonus_details', methods=['GET', 'POST'])
@permission_required('Employee Bonus Amount Details')
def employee_bonus_details():
    from app.security import safe_str, safe_int
    user_id = session.get('user_id'); perm = request.page_perms
    emp_id = safe_str(request.args.get('emp_id'), 15)
    edit_id = safe_int(request.args.get('edit_id'), 0)
    page = safe_int(request.args.get('page'), 1, 1)

    if request.method == 'POST':
        action = (request.form.get('action') or 'SAVE').strip().upper()
        if action == 'RESET':
            return redirect(url_for('establishment.employee_bonus_details'))

        target_emp_id = safe_str(request.form.get('target_emp_id') or emp_id, 15)
        if action == 'DELETE':
            if not perm.get('AllowDelete'):
                flash('You do not have permission to delete.', 'danger')
            else:
                try:
                    BonusModel.delete(safe_int(request.form.get('delete_id'), 0))
                    flash('Record deleted successfully.', 'success')
                except Exception as e:
                    flash(f'Error: {str(e)}', 'danger')
            return redirect(url_for('establishment.employee_bonus_details', emp_id=target_emp_id))

        if not perm.get('AllowAdd') and not perm.get('AllowUpdate'):
            flash('Permission denied.', 'danger')
            return redirect(url_for('establishment.employee_bonus_details', emp_id=target_emp_id))

        if not target_emp_id:
            flash('Please select an employee first.', 'warning')
            return redirect(url_for('establishment.employee_bonus_details'))

        try:
            data = request.form.to_dict()
            data['emp_id'] = target_emp_id
            data['bonus_id'] = safe_str(request.form.get('bonus_id'), 15)
            BonusModel.save(data, user_id)
            flash('Bonus details saved successfully.', 'success')
        except Exception as e:
            flash(f'Error: {str(e)}', 'danger')
        return redirect(url_for('establishment.employee_bonus_details', emp_id=target_emp_id))

    employee_info = EmployeeModel.get_employee_full_details(emp_id) if emp_id else None
    all_bonuses = BonusModel.get_employee_bonuses(emp_id) if emp_id else []
    bonuses, pagination, row_offset = _paginate_list(all_bonuses, page, 10)
    edit_data = BonusModel.get_by_id(edit_id) if edit_id else None
    return render_template('establishment/employee_bonus_details.html',
                         emp=employee_info, bonuses=bonuses,
                         pagination=pagination, row_offset=row_offset,
                         edit_data=edit_data, perm=perm, emp_id=emp_id)

@establishment_bp.route('/api/sar/details/<int:sar_id>')
@permission_required('SAR/ACR Admin Transaction')
def api_sar_details(sar_id):
    from flask import make_response
    from app.models.portal_ext import PortalExtModel
    from app.blueprints.sar_admin import can_view_sar_admin_dossier
    from app.security import safe_filename
    dossier = PortalExtModel.get_sar_full_dossier(sar_id)
    grades = PortalExtModel.get_sar_grades()
    if not dossier or not can_view_sar_admin_dossier(dossier):
        if (request.args.get('export') or '').lower() == 'pdf' or request.args.get('print') == '1':
            return (
                "<div style='font-family:Verdana,Arial,sans-serif;font-size:12px;color:#c9302c;"
                "text-align:center;padding:28px;'>There is no row at position 0.</div>",
                200,
            )
        return render_template(
            'establishment/sar_details_popup.html',
            dossier=None,
            main=None,
            grades=grades,
            blank_view=True,
        )
    mst = dossier['mst']
    if (request.args.get('export') or '').lower() == 'pdf' or request.args.get('print') == '1':
        from app.sar_pdf_engine import generate_official_sar_pdf
        from app.report_engine import generate_crystal_pdf
        if mst.get('fk_categoryid') == 2 and dossier.get('nt_eval'):
            ev = dossier['nt_eval']
            rows = [
                ['1', 'Assessment Period', f"{ev.get('from_fmt') or '-'} to {ev.get('to_fmt') or '-'}"],
                ['2', 'Industry and conscientiousness', ev.get('industry') or '-'],
                ['3', 'Neatness in work', ev.get('workneatness') or '-'],
                ['4', 'Capacity and intelligence', ev.get('capacity') or '-'],
                ['5', 'Devotion to duty', ev.get('dutydevotion') or '-'],
                ['6', 'Quickness in disposal of work', ev.get('workdisposalquickness') or '-'],
                ['7', 'Amenability to discipline', ev.get('discipline') or '-'],
                ['8', 'Attitude (Seniors / Equals / Juniors)', f"{ev.get('attitudetoseniors') or '-'} / {ev.get('attitudetoequals') or '-'} / {ev.get('attitudetojuniors') or '-'}"],
                ['9', 'Punctuality & Integrity', f"{ev.get('punctuality') or '-'} | {ev.get('integrity') or '-'}"],
                ['10', 'Available on off-days / Fitness for Promotion / Timely Services', f"{ev.get('availableonoffdays') or '-'} / {ev.get('fitforpromotion') or '-'} / {ev.get('timelyservices') or '-'}"],
                ['11', 'Defects / Audit Settlement Progress', f"{ev.get('defects') or '-'} | {ev.get('progressmade') or '-'}"],
                ['12', 'Overall Grading', ev.get('grade_desc') or ev.get('grade_rpt_desc') or mst.get('grade_reporting') or 'Pending'],
            ]
            buf = generate_crystal_pdf(
                title='ANNUAL CONFIDENTIAL REPORT (NON-TEACHING EMPLOYEE)',
                subtitle=f"SAR YEAR : {mst.get('fin_year') or '-'}",
                filters_meta=[('Employee', f"[{mst.get('empcode') or ''}] {mst.get('empname') or ''}"), ('Designation', mst.get('designation') or '-'), ('Department', mst.get('department') or '-')],
                headers=['S.No.', 'Evaluation Parameter', 'Assessment'],
                rows=rows, landscape_mode=False, page_size='A4',
                col_width_ratios=[0.08, 0.42, 0.50],
                signature_labels=['Reporting Officer', 'Reviewing Officer', 'Accepting Authority'],
            )
        else:
            buf = generate_official_sar_pdf(dossier)
        fname = safe_filename(f"SAR_Employee_Detail_{sar_id}.pdf", default="SAR_Employee_Detail.pdf", ext=".pdf")
        resp = make_response(buf.getvalue())
        resp.headers['Content-Type'] = 'application/pdf'
        resp.headers['Content-Disposition'] = f'inline; filename="{fname}"'
        return resp
    return render_template('establishment/sar_details_popup.html', dossier=dossier, main=mst, grades=grades, blank_view=False)

@establishment_bp.route('/sar_admin_transaction', methods=['GET', 'POST'])
@permission_required('SAR/ACR Admin Transaction')
def sar_admin_transaction():
    from app.security import safe_int
    perm = request.page_perms
    # Match live SAR_Admin_Transaction.aspx: none selected initially; grids appear only after selecting a category radio
    category = (request.args.get('category') or '').strip().upper()
    if category not in ('T', 'N', 'F'):
        category = ''

    sar_data = {'to_report': [], 'to_forward': [], 'to_accept': [], 'submitted': []}
    pagers = {}
    if category:
        raw = SARModel.get_sar_lists(category)
        for key, param in [('to_report', 'page_r'), ('to_forward', 'page_f'), ('to_accept', 'page_a'), ('submitted', 'page_s')]:
            pg = safe_int(request.args.get(param), 1, 1)
            sliced, pag, offset = _paginate_list(raw.get(key, []), pg, 25)
            sar_data[key] = sliced
            pagers[key] = {'pagination': pag, 'offset': offset, 'param': param, 'total': len(raw.get(key, []))}

    lookups = {
        'categories': [
            {'id': 'T', 'name': 'Teaching'},
            {'id': 'N', 'name': 'Non Teaching'},
            {'id': 'F', 'name': 'Fourth Class'},
        ]
    }
    return render_template(
        'establishment/sar_admin_transaction.html',
        sar_data=sar_data,
        pagers=pagers,
        category=category,
        lookups=lookups,
        perm=perm,
    )

@establishment_bp.route('/employee_first_appointment_details', methods=['GET', 'POST'])
@permission_required('Employee First Appointment Details')
def employee_first_appointment_details():
    from app.security import safe_str, safe_date_iso
    user_id = session.get('user_id'); perm = request.page_perms
    emp_id = request.args.get('emp_id'); edit_id = request.args.get('edit')
    ddos = EmployeeModel.get_all_ddos()
    if request.method == 'POST':
        action = (request.form.get('action') or 'SAVE').strip().upper()
        target_emp_id = safe_str(request.form.get('emp_id') or emp_id, 20)
        if action == 'RESET':
            return redirect(url_for('establishment.employee_first_appointment_details'))
        if action == 'DELETE':
            if not perm.get('AllowDelete'):
                flash('You do not have permission to delete.', 'danger')
                return redirect(url_for('establishment.employee_first_appointment_details', emp_id=target_emp_id))
            del_id = safe_str(request.form.get('delete_id') or request.form.get('edit_id'), 20)
            if del_id:
                try:
                    FirstAppointmentModel.delete(del_id)
                    flash("Record Deleted Successfully !", "success")
                except Exception as e:
                    flash(f'Error: {str(e)}', 'danger')
            return redirect(url_for('establishment.employee_first_appointment_details', emp_id=target_emp_id))
        if not target_emp_id:
            flash('Please select an employee first.', 'warning')
            return redirect(url_for('establishment.employee_first_appointment_details'))
        existing = DB.fetch_one("SELECT pk_appointmentid FROM SAL_FirstAppointment_Details WHERE fk_empid = ?", [target_emp_id])
        if existing and not perm.get('AllowUpdate'):
            flash('You do not have permission to update.', 'danger')
            return redirect(url_for('establishment.employee_first_appointment_details', emp_id=target_emp_id))
        if not existing and not perm.get('AllowAdd'):
            flash('You do not have permission to add.', 'danger')
            return redirect(url_for('establishment.employee_first_appointment_details', emp_id=target_emp_id))
        form_data = {
            'emp_id': target_emp_id,
            'title': safe_str(request.form.get('title'), 300),
            'remarks': safe_str(request.form.get('remarks'), 500),
            'joining_date': safe_date_iso(request.form.get('joining_date')),
            'order_no': safe_str(request.form.get('order_no'), 100),
            'appointment_date': safe_date_iso(request.form.get('appointment_date')),
            'ddo': safe_str(request.form.get('appointment_ddo'), 100),
            'designation': safe_str(request.form.get('appointment_designation'), 100),
            'department': safe_str(request.form.get('appointment_department'), 100),
            'basic': safe_str(request.form.get('basic'), 100) or None,
            'pay_scale': safe_str(request.form.get('pay_scale'), 100),
            'probation_date': safe_date_iso(request.form.get('probation_date')),
            'due_date_pp': safe_date_iso(request.form.get('due_date_pp')),
            'joining_time': safe_str(request.form.get('joining_time'), 20) or 'Fore Noon',
            'sr_no': safe_str(request.form.get('sr_no'), 15),
        }
        try:
            if existing:
                current_app_id = FirstAppointmentModel.update(existing['pk_appointmentid'], form_data, user_id)
                flash('Record Updated Successfully !', 'success')
            else:
                current_app_id = FirstAppointmentModel.save(form_data, user_id)
                flash('Record Saved Successfully !', 'success')
            terms = request.form.getlist('prob_term[]')
            fulfills = request.form.getlist('prob_fulfill[]')
            FirstAppointmentModel.save_probation_terms(current_app_id, terms, fulfills)
            FirstAppointmentModel.sync_first_appointment_proinc(form_data, user_id)
            return redirect(url_for('establishment.employee_first_appointment_details', emp_id=target_emp_id))
        except Exception as e:
            flash(f'Error: {str(e)}', 'danger')
    employee_info = None; appointments = []; edit_data = None; terms = []
    if emp_id:
        employee_info = DB.fetch_one(
            """
            SELECT
                E.*,
                D.description as dept_name,
                DS.designation,
                DD.Description as ddo_name,
                COALESCE(CG.gradedetails, G.gradedetails) as grade_details
            FROM SAL_Employee_Mst E
            LEFT JOIN Department_Mst D ON E.fk_deptid = D.pk_deptid
            LEFT JOIN SAL_Designation_Mst DS ON E.fk_desgid = DS.pk_desgid
            LEFT JOIN DDO_Mst DD ON E.fk_ddoid = DD.pk_ddoid
            LEFT JOIN SAL_Grade_Mst G ON E.fk_gradeid = G.pk_gradeid
            LEFT JOIN SAL_Grade_Mst CG ON E.fk_cgradeid = CG.pk_gradeid
            WHERE E.pk_empid = ?
            """,
            [emp_id],
        )
        edit_data = FirstAppointmentModel.get_appointment_by_id(edit_id) if edit_id else None
        if not edit_data:
            existing = DB.fetch_one("SELECT pk_appointmentid FROM SAL_FirstAppointment_Details WHERE fk_empid = ?", [emp_id])
            if existing: edit_data = FirstAppointmentModel.get_appointment_by_id(existing['pk_appointmentid'])

        def _blank(v):
            if v is None:
                return True
            if isinstance(v, (int, float)) and v == 0:
                return True
            return str(v).strip() == ''

        # Backfill from SAL_EmployeeOther_Details (dates are reliable for old employees)
        other_dates = None
        try:
            other_dates = DB.fetch_one(
                """
                SELECT TOP 1
                    CONVERT(varchar, dateofjoining, 103) as joining_date_fmt,
                    CONVERT(varchar, dateofappointment, 103) as appointment_date_fmt,
                    AppointmentTime
                FROM SAL_EmployeeOther_Details
                WHERE fk_empid = ?
                ORDER BY ISNULL(fk_updDateID, fk_insDateID) DESC
                """,
                [emp_id],
            )
        except Exception:
            other_dates = DB.fetch_one(
                """
                SELECT TOP 1
                    CONVERT(varchar, dateofjoining, 103) as joining_date_fmt,
                    CONVERT(varchar, dateofappointment, 103) as appointment_date_fmt,
                    AppointmentTime
                FROM SAL_EmployeeOther_Details
                WHERE fk_empid = ?
                """,
                [emp_id],
            )

        target_join_date = None
        target_appointment_date = None
        try:
            target_join_date = DB.fetch_scalar(
                "SELECT TOP 1 dateofjoining FROM SAL_EmployeeOther_Details WHERE fk_empid = ? AND dateofjoining IS NOT NULL ORDER BY ISNULL(fk_updDateID, fk_insDateID) DESC",
                [emp_id],
            )
            target_appointment_date = DB.fetch_scalar(
                "SELECT TOP 1 dateofappointment FROM SAL_EmployeeOther_Details WHERE fk_empid = ? AND dateofappointment IS NOT NULL ORDER BY ISNULL(fk_updDateID, fk_insDateID) DESC",
                [emp_id],
            )
        except Exception:
            target_join_date = DB.fetch_scalar(
                "SELECT TOP 1 dateofjoining FROM SAL_EmployeeOther_Details WHERE fk_empid = ? AND dateofjoining IS NOT NULL",
                [emp_id],
            )
            target_appointment_date = DB.fetch_scalar(
                "SELECT TOP 1 dateofappointment FROM SAL_EmployeeOther_Details WHERE fk_empid = ? AND dateofappointment IS NOT NULL",
                [emp_id],
            )


        other_ord = None
        try:
            other_ord = DB.fetch_one(
                """
                SELECT TOP 1 OrderNo
                FROM SAL_EmployeeOther_Details
                WHERE fk_empid = ?
                  AND NULLIF(LTRIM(RTRIM(OrderNo)), '') IS NOT NULL
                ORDER BY
                  CASE WHEN ? IS NOT NULL AND dateofjoining = ? THEN 0 ELSE 1 END,
                  CASE WHEN ? IS NOT NULL AND dateofappointment = ? THEN 0 ELSE 1 END,
                  ISNULL(fk_updDateID, fk_insDateID) DESC
                """,
                [emp_id, target_join_date, target_join_date, target_appointment_date, target_appointment_date],
            )
        except Exception:
            other_ord = DB.fetch_one(
                """
                SELECT TOP 1 OrderNo
                FROM SAL_EmployeeOther_Details
                WHERE fk_empid = ?
                  AND NULLIF(LTRIM(RTRIM(OrderNo)), '') IS NOT NULL
                ORDER BY
                  CASE WHEN ? IS NOT NULL AND dateofjoining = ? THEN 0 ELSE 1 END,
                  CASE WHEN ? IS NOT NULL AND dateofappointment = ? THEN 0 ELSE 1 END
                """,
                [emp_id, target_join_date, target_join_date, target_appointment_date, target_appointment_date],
            )

        if other_ord:
            if not edit_data:
                edit_data = {}
            if _blank(edit_data.get('OrderNo')) and not _blank(other_ord.get('OrderNo')):
                edit_data['OrderNo'] = other_ord.get('OrderNo')

        if other_dates:
            if not edit_data:
                edit_data = {}
            if _blank(edit_data.get('joining_date_fmt')) and not _blank(other_dates.get('joining_date_fmt')):
                edit_data['joining_date_fmt'] = other_dates.get('joining_date_fmt')
            if _blank(edit_data.get('appointment_date_fmt')) and not _blank(other_dates.get('appointment_date_fmt')):
                edit_data['appointment_date_fmt'] = other_dates.get('appointment_date_fmt')
            if _blank(edit_data.get('JoiningTime')):
                at = (other_dates.get('AppointmentTime') or '').strip().upper()
                if at == 'F':
                    edit_data['JoiningTime'] = 'Fore Noon'
                elif at == 'A':
                    edit_data['JoiningTime'] = 'After Noon'

        # Backfill from current employee master (matches live display)
        if employee_info:
            if not edit_data:
                edit_data = {}
            if _blank(edit_data.get('DDO')) and not _blank(employee_info.get('ddo_name')):
                edit_data['DDO'] = employee_info.get('ddo_name')
            if _blank(edit_data.get('Department')) and not _blank(employee_info.get('dept_name')):
                edit_data['Department'] = employee_info.get('dept_name')
            if _blank(edit_data.get('Designation')) and not _blank(employee_info.get('designation')):
                edit_data['Designation'] = employee_info.get('designation')

        # Backfill from promotion/increment/payrevision history (latest)
        hist = None
        try:
            hist = DB.fetch_one(
                """
                SELECT TOP 1
                    P.pk_proincid,
                    P.OrdeNo as OrderNo,
                    CONVERT(varchar, P.DateofJoinning, 103) as joining_date_fmt,
                    CONVERT(varchar, P.DateofAppointment, 103) as appointment_date_fmt,
                    CONVERT(varchar, P.ProbationCompleted, 103) as probation_date_fmt,
                    CONVERT(varchar, P.DueDatePP, 103) as due_date_pp_fmt,
                    P.JoiningTime,
                    P.SrNo,
                    COALESCE(DDO.Description, CAST(P.NewDDO AS varchar(200))) as DDO,
                    COALESCE(DP.description, CAST(P.NewDepartment AS varchar(200))) as Department,
                    COALESCE(DS.designation, CAST(P.NewDesignation AS varchar(200))) as Designation,
                    P.NewBasic as BasicPay,
                    P.NewPayScale as PayScale,
                    P.PromotionTittle as title,
                    P.Remarks as remarks
                FROM sal_emp_promotion_increment_payrevision_detail P
                LEFT JOIN DDO_Mst DDO ON TRY_CONVERT(int, P.NewDDO) = DDO.pk_ddoid
                LEFT JOIN Department_Mst DP ON TRY_CONVERT(int, P.NewDepartment) = DP.pk_deptid
                LEFT JOIN SAL_Designation_Mst DS ON TRY_CONVERT(int, P.NewDesignation) = DS.pk_desgid
                WHERE P.fk_empid = ?
                ORDER BY
                      CASE WHEN ? IS NOT NULL AND P.DateofJoinning = ? THEN 0 ELSE 1 END,
                      CASE WHEN ? IS NOT NULL AND P.DateofAppointment = ? THEN 0 ELSE 1 END,
                      CASE WHEN P.DateofJoinning IS NOT NULL OR P.DateofAppointment IS NOT NULL THEN 0 ELSE 1 END,
                      P.pk_proincid DESC
                """
                ,
                [emp_id, target_join_date, target_join_date, target_appointment_date, target_appointment_date],
            )
        except Exception:
            hist = None

        if edit_data and _blank(edit_data.get('OrderNo')):
            hist_ord = None
            try:
                hist_ord = DB.fetch_one(
                    """
                    SELECT TOP 1
                        P.OrdeNo as OrderNo,
                        P.NewBasic as BasicPay,
                        P.NewPayScale as PayScale
                    FROM sal_emp_promotion_increment_payrevision_detail P
                    WHERE P.fk_empid = ?
                      AND NULLIF(LTRIM(RTRIM(P.OrdeNo)), '') IS NOT NULL
                      AND (P.DateofJoinning IS NOT NULL OR P.DateofAppointment IS NOT NULL)
                    ORDER BY
                      CASE WHEN ? IS NOT NULL AND P.DateofJoinning = ? THEN 0 ELSE 1 END,
                      CASE WHEN ? IS NOT NULL AND P.DateofAppointment = ? THEN 0 ELSE 1 END,
                      P.pk_proincid DESC
                    """,
                    [emp_id, target_join_date, target_join_date, target_appointment_date, target_appointment_date],
                )
            except Exception:
                hist_ord = None

            # If no dated record exists, fallback to any non-blank OrdeNo
            if not hist_ord:
                try:
                    hist_ord = DB.fetch_one(
                        """
                        SELECT TOP 1
                            P.OrdeNo as OrderNo,
                            P.NewBasic as BasicPay,
                            P.NewPayScale as PayScale
                        FROM sal_emp_promotion_increment_payrevision_detail P
                        WHERE P.fk_empid = ? AND NULLIF(LTRIM(RTRIM(P.OrdeNo)), '') IS NOT NULL
                        ORDER BY P.pk_proincid DESC
                        """,
                        [emp_id],
                    )
                except Exception:
                    hist_ord = None

            if hist_ord and not _blank(hist_ord.get('OrderNo')):
                edit_data['OrderNo'] = hist_ord.get('OrderNo')
            if hist_ord and _blank(edit_data.get('BasicPay')) and not _blank(hist_ord.get('BasicPay')):
                edit_data['BasicPay'] = hist_ord.get('BasicPay')
            if hist_ord and _blank(edit_data.get('PayScale')) and not _blank(hist_ord.get('PayScale')):
                edit_data['PayScale'] = hist_ord.get('PayScale')

        if edit_data and _blank(edit_data.get('probation_date_fmt')):
            hist_prob = None
            try:
                hist_prob = DB.fetch_one(
                    """
                    SELECT TOP 1 CONVERT(varchar, P.ProbationCompleted, 103) as probation_date_fmt
                    FROM sal_emp_promotion_increment_payrevision_detail P
                    WHERE P.fk_empid = ?
                      AND P.ProbationCompleted IS NOT NULL
                      AND (P.DateofJoinning IS NOT NULL OR P.DateofAppointment IS NOT NULL)
                    ORDER BY
                      CASE WHEN ? IS NOT NULL AND P.DateofJoinning = ? THEN 0 ELSE 1 END,
                      CASE WHEN ? IS NOT NULL AND P.DateofAppointment = ? THEN 0 ELSE 1 END,
                      P.pk_proincid DESC
                    """,
                    [emp_id, target_join_date, target_join_date, target_appointment_date, target_appointment_date],
                )
            except Exception:
                hist_prob = None
            if hist_prob and not _blank(hist_prob.get('probation_date_fmt')):
                edit_data['probation_date_fmt'] = hist_prob.get('probation_date_fmt')

        if edit_data and _blank(edit_data.get('due_date_pp_fmt')):
            hist_due = None
            try:
                hist_due = DB.fetch_one(
                    """
                    SELECT TOP 1 CONVERT(varchar, P.DueDatePP, 103) as due_date_pp_fmt
                    FROM sal_emp_promotion_increment_payrevision_detail P
                    WHERE P.fk_empid = ?
                      AND P.DueDatePP IS NOT NULL
                      AND (P.DateofJoinning IS NOT NULL OR P.DateofAppointment IS NOT NULL)
                    ORDER BY
                      CASE WHEN ? IS NOT NULL AND P.DateofJoinning = ? THEN 0 ELSE 1 END,
                      CASE WHEN ? IS NOT NULL AND P.DateofAppointment = ? THEN 0 ELSE 1 END,
                      P.pk_proincid DESC
                    """,
                    [emp_id, target_join_date, target_join_date, target_appointment_date, target_appointment_date],
                )
            except Exception:
                hist_due = None
            if hist_due and not _blank(hist_due.get('due_date_pp_fmt')):
                edit_data['due_date_pp_fmt'] = hist_due.get('due_date_pp_fmt')


        if hist:
            if not edit_data:
                edit_data = hist
            else:
                for k in [
                    'OrderNo', 'joining_date_fmt', 'appointment_date_fmt',
                    'probation_date_fmt', 'due_date_pp_fmt',
                    'DDO', 'Department', 'Designation',
                    'BasicPay', 'PayScale', 'JoiningTime', 'SrNo',
                    'title', 'remarks'
                ]:
                    if _blank(edit_data.get(k)) and not _blank(hist.get(k)):
                        edit_data[k] = hist.get(k)

        # Fallback BasicPay/PayScale from current employee master only if appointment sources didn't provide them.
        if employee_info and edit_data:
            if _blank(edit_data.get('BasicPay')) and not _blank(employee_info.get('curbasic')):
                edit_data['BasicPay'] = employee_info.get('curbasic')
            if _blank(edit_data.get('PayScale')) and not _blank(employee_info.get('grade_details')):
                edit_data['PayScale'] = employee_info.get('grade_details')

        if edit_data and edit_data.get('pk_appointmentid'):
            terms = FirstAppointmentModel.get_probation_terms(edit_data['pk_appointmentid'])
        proinc_f = FirstAppointmentModel.get_first_appointment_proinc(emp_id)
        if proinc_f:
            if not edit_data:
                edit_data = {}
            for k in ('joining_date_fmt', 'appointment_date_fmt', 'OrderNo', 'DDO', 'Department', 'Designation', 'BasicPay', 'PayScale', 'probation_date_fmt', 'due_date_pp_fmt', 'SrNo', 'JoiningTime'):
                if proinc_f.get(k) not in (None, '') and edit_data.get(k) in (None, ''):
                    edit_data[k] = proinc_f[k]
        appointments = FirstAppointmentModel.get_employee_appointments(emp_id)
    ddos_fmt, selected_ddo_id = _get_job_ddo_context(employee_info)
    return render_template(
        'establishment/employee_first_appointment_details.html',
        emp=employee_info,
        appointments=appointments,
        record=edit_data,
        terms=terms,
        ddos=ddos_fmt,
        selected_ddo_id=selected_ddo_id,
        perm=perm,
    )

@establishment_bp.route('/employee_increment_payrevision', methods=['GET', 'POST'])
@permission_required('Emp Increment Payrevision')
def employee_increment_payrevision():
    from app.security import safe_str, safe_int
    user_id = session.get('user_id'); perm = request.page_perms
    emp_id = request.args.get('emp_id')
    edit_id = request.args.get('edit_id')
    page = safe_int(request.args.get('page'), 1, 1)

    if request.method == 'POST':
        action = (request.form.get('action') or 'SAVE').strip().upper()
        target_emp_id = safe_str(request.form.get('target_emp_id') or emp_id, 20)
        if action == 'RESET':
            return redirect(url_for('establishment.employee_increment_payrevision'))

        if action == 'DELETE':
            if not perm.get('AllowDelete'):
                flash('You do not have permission to delete.', 'danger')
                return redirect(url_for('establishment.employee_increment_payrevision', emp_id=target_emp_id))
            del_id = safe_str(request.form.get('delete_id'), 20)
            if del_id:
                try:
                    IncrementModel.delete(del_id)
                    flash('Record deleted successfully.', 'success')
                except Exception as e:
                    flash(f'Error: {str(e)}', 'danger')
            return redirect(url_for('establishment.employee_increment_payrevision', emp_id=target_emp_id))

        if not target_emp_id:
            flash('Please select an employee first.', 'warning')
            return redirect(url_for('establishment.employee_increment_payrevision'))

        pid = safe_str(request.form.get('pid'), 20)
        if pid and not perm.get('AllowUpdate'):
            flash('You do not have permission to update.', 'danger')
            return redirect(url_for('establishment.employee_increment_payrevision', emp_id=target_emp_id))
        if not pid and not perm.get('AllowAdd'):
            flash('You do not have permission to add.', 'danger')
            return redirect(url_for('establishment.employee_increment_payrevision', emp_id=target_emp_id))

        try:
            data = request.form.to_dict()
            data['emp_id'] = target_emp_id
            data['pid'] = pid
            data['promo_type'] = safe_str(request.form.get('status') or 'A', 2)
            IncrementModel.save(data, user_id)
            flash('Increment details updated successfully.' if pid else 'Increment details saved successfully.', 'success')
            return redirect(url_for('establishment.employee_increment_payrevision', emp_id=target_emp_id))
        except Exception as e:
            flash(f'Error: {str(e)}', 'danger')
            return redirect(url_for('establishment.employee_increment_payrevision', emp_id=target_emp_id))

    employee_info = EmployeeModel.get_employee_full_details(emp_id) if emp_id else None
    latest_state = IncrementModel.get_latest_career_state(emp_id) if emp_id else None
    all_increments = IncrementModel.get_employee_increments(emp_id, 'I') if emp_id else []
    increments, pagination, row_offset = _paginate_list(all_increments, page, 10)
    edit_data = IncrementModel.get_by_id(edit_id) if edit_id else None

    return render_template('establishment/employee_increment_payrevision.html',
                         employee_info=employee_info, latest_state=latest_state, increments=increments,
                         pagination=pagination, row_offset=row_offset,
                         edit_data=edit_data, perm=perm, emp_id=emp_id)

@establishment_bp.route('/employee_promotion_details', methods=['GET', 'POST'])
@permission_required('Employee Promotion/Financial Up-gradation')
def employee_promotion_details():
    from app.security import safe_str, safe_int
    user_id = session.get('user_id'); perm = request.page_perms
    emp_id = request.args.get('emp_id')
    edit_id = request.args.get('edit_id')
    page = safe_int(request.args.get('page'), 1, 1)

    if request.method == 'POST':
        action = (request.form.get('action') or 'SAVE').strip().upper()
        target_emp_id = safe_str(request.form.get('target_emp_id') or emp_id, 20)
        if action == 'RESET':
            return redirect(url_for('establishment.employee_promotion_details'))

        if action == 'DELETE':
            if not perm.get('AllowDelete'):
                flash('You do not have permission to delete.', 'danger')
                return redirect(url_for('establishment.employee_promotion_details', emp_id=target_emp_id))
            del_id = safe_str(request.form.get('delete_id'), 20)
            if del_id:
                try:
                    IncrementModel.delete(del_id)
                    flash('Record deleted successfully.', 'success')
                except Exception as e:
                    flash(f'Error: {str(e)}', 'danger')
            return redirect(url_for('establishment.employee_promotion_details', emp_id=target_emp_id))

        if not target_emp_id:
            flash('Please select an employee first.', 'warning')
            return redirect(url_for('establishment.employee_promotion_details'))

        pid = safe_str(request.form.get('pid'), 20)
        if pid and not perm.get('AllowUpdate'):
            flash('You do not have permission to update.', 'danger')
            return redirect(url_for('establishment.employee_promotion_details', emp_id=target_emp_id))
        if not pid and not perm.get('AllowAdd'):
            flash('You do not have permission to add.', 'danger')
            return redirect(url_for('establishment.employee_promotion_details', emp_id=target_emp_id))

        try:
            data = request.form.to_dict()
            data['emp_id'] = target_emp_id
            data['pid'] = pid
            data['promo_type'] = safe_str(request.form.get('status') or 'P', 2)
            saved_pid = IncrementModel.save(data, user_id)
            IncrementModel.save_promotion_terms(
                saved_pid,
                target_emp_id,
                request.form.getlist('promo_term[]'),
                request.form.getlist('promo_fulfill[]'),
            )
            flash('Promotion details updated successfully.' if pid else 'Promotion details saved successfully.', 'success')
            return redirect(url_for('establishment.employee_promotion_details', emp_id=target_emp_id))
        except Exception as e:
            flash(f'Error: {str(e)}', 'danger')
            return redirect(url_for('establishment.employee_promotion_details', emp_id=target_emp_id))

    employee_info = EmployeeModel.get_employee_full_details(emp_id) if emp_id else None
    latest_state = IncrementModel.get_latest_career_state(emp_id) if emp_id else None
    all_promotions = IncrementModel.get_employee_increments(emp_id, promo_type='P') if emp_id else []
    promotions, pagination, row_offset = _paginate_list(all_promotions, page, 10)
    edit_data = IncrementModel.get_by_id(edit_id) if edit_id else None
    promo_terms = IncrementModel.get_promotion_terms(edit_id) if edit_id else []

    return render_template('establishment/employee_promotion_details.html',
                         employee_info=employee_info, latest_state=latest_state, promotions=promotions,
                         pagination=pagination, row_offset=row_offset,
                         edit_data=edit_data, promo_terms=promo_terms, perm=perm, emp_id=emp_id)

@establishment_bp.route('/employee_no_dues_details', methods=['GET', 'POST'])
@permission_required('Employee No-Dues Detail')
def employee_no_dues_details():
    from flask import make_response
    from app.security import safe_str
    user_id = session.get('user_id'); perm = request.page_perms
    emp_id = request.args.get('emp_id')
    edit_id = request.args.get('edit_id')

    if request.args.get('preview') == '1' and emp_id:
        from app.report_engine import generate_crystal_pdf
        emp_meta = EmployeeModel.get_employee_full_details(emp_id) or {}
        emp_dues = NoDuesModel.get_employee_dues(emp_id)
        rows = [
            [
                i + 1,
                emp_meta.get('empcode') or '-',
                emp_meta.get('empname') or '-',
                emp_meta.get('designation') or '-',
                d.get('dept_name') or emp_meta.get('dept_name') or '-',
                'Yes' if d.get('DuePending') in ('Y', 'Yes') else 'No',
                d.get('Remarks') or '-',
            ]
            for i, d in enumerate(emp_dues)
        ]
        buf = generate_crystal_pdf(
            title='EMPLOYEE NO-DUES CERTIFICATE / DETAIL',
            subtitle='CCS HAU Establishment — Retirement No-Dues Clearance',
            filters_meta={'Employee': f"{emp_meta.get('empcode','')} - {emp_meta.get('empname','')}", 'Date of Retirement': emp_meta.get('dor_dmy') or '-'},
            headers=['S.No.', 'Employee Code', 'Employee Name', 'Designation', 'Department', 'Due Pending', 'Remarks'],
            rows=rows,
            signature_labels=['Dealing Assistant', 'Head of Department', 'Registrar'],
        )
        resp = make_response(buf.getvalue())
        resp.headers['Content-Type'] = 'application/pdf'
        resp.headers['Content-Disposition'] = f'inline; filename="NoDues_{emp_meta.get("empcode", emp_id)}.pdf"'
        return resp

    if request.method == 'POST':
        action = (request.form.get('action') or 'SUBMIT').strip().upper()
        target_emp_id = safe_str(request.form.get('target_emp_id') or emp_id, 20)
        if action == 'RESET':
            return redirect(url_for('establishment.employee_no_dues_details'))

        if action == 'DELETE':
            if not perm.get('AllowDelete'):
                flash('You do not have permission to delete.', 'danger')
                return redirect(url_for('establishment.employee_no_dues_details', emp_id=target_emp_id))
            del_id = safe_str(request.form.get('delete_id'), 20)
            if del_id:
                try:
                    NoDuesModel.delete(del_id)
                    flash('Record deleted successfully.', 'success')
                except Exception as e:
                    flash(f'Error: {str(e)}', 'danger')
            return redirect(url_for('establishment.employee_no_dues_details', emp_id=target_emp_id))

        if not target_emp_id:
            flash('Please select an employee from the retiring list first.', 'warning')
            return redirect(url_for('establishment.employee_no_dues_details'))

        due_id = safe_str(request.form.get('due_id'), 20)
        if due_id and not perm.get('AllowUpdate'):
            flash('You do not have permission to update.', 'danger')
            return redirect(url_for('establishment.employee_no_dues_details', emp_id=target_emp_id))
        if not due_id and not perm.get('AllowAdd'):
            flash('You do not have permission to add.', 'danger')
            return redirect(url_for('establishment.employee_no_dues_details', emp_id=target_emp_id))

        try:
            emp_meta = EmployeeModel.get_employee_full_details(target_emp_id) or {}
            data = request.form.to_dict()
            data['emp_id'] = target_emp_id
            data['due_id'] = due_id
            if not data.get('dept_id'):
                data['dept_id'] = emp_meta.get('fk_deptid') or ''
            NoDuesModel.save(data, user_id)
            flash('No-dues details updated successfully.' if due_id else 'No-dues details saved successfully.', 'success')
            return redirect(url_for('establishment.employee_no_dues_details', emp_id=target_emp_id))
        except Exception as e:
            flash(f'Error: {str(e)}', 'danger')
            return redirect(url_for('establishment.employee_no_dues_details', emp_id=target_emp_id))

    employee_info = EmployeeModel.get_employee_full_details(emp_id) if emp_id else None
    dues = NoDuesModel.get_employee_dues(emp_id) if emp_id else []
    edit_data = NoDuesModel.get_by_id(edit_id) if edit_id else None

    # Match live SAL_Emp_NoDues_Detail.aspx: employees retiring in the 6th month ahead (e.g., June 2027 when today is Dec 2026)
    retiring_employees = DB.fetch_all("""
        SELECT E.pk_empid, E.empcode,
               LTRIM(RTRIM(ISNULL(S.Salutation_Name, '') + ' ' + ISNULL(E.empname, ''))) as empname,
               DS.designation, D.description as dept_name,
               CONVERT(varchar, O.dateofretirement, 103) as dor_fmt
        FROM SAL_Employee_Mst E
        INNER JOIN SAL_EmployeeOther_Details O ON E.pk_empid = O.fk_empid
        LEFT JOIN SAL_Salutation_Mst S ON E.fk_salutation_id = S.PK_Salutation_ID
        LEFT JOIN SAL_Designation_Mst DS ON E.fk_desgid = DS.pk_desgid
        LEFT JOIN Department_Mst D ON E.fk_deptid = D.pk_deptid
        WHERE ISNULL(E.employeeleftstatus, 'N') = 'N'
          AND MONTH(O.dateofretirement) = MONTH(DATEADD(month, 6, GETDATE()))
          AND YEAR(O.dateofretirement) = YEAR(DATEADD(month, 6, GETDATE()))
        ORDER BY O.dateofretirement, E.empcode
    """)

    return render_template('establishment/employee_no_dues_details.html',
                         employee_info=employee_info, dues=dues,
                         retiring_employees=retiring_employees,
                         edit_data=edit_data, perm=perm, emp_id=emp_id)


# --- RESTORED MASTERS ---
def list_masters():
    user_id = session['user_id']
    loc_id = session.get('selected_loc')
    
    # Map of key -> Page Caption
    masters_list = [
        ('Department', 'department'), ('Designation', 'designation'), 
        ('District', 'district'), ('Location', 'location'),
        ('DDO', 'ddo'), ('Section', 'section'), ('Grade', 'grade'),
        ('Class', 'class'), ('Religion', 'religion'),
        ('Controlling Office', 'controlling_office'),
        ('Office Type', 'office_type')
    ]
    
    allowed = {}
    for caption, key in masters_list:
        p = NavModel.check_permission(user_id, loc_id, f"{caption} Master")
        if p and p.get('AllowView'):
            allowed[key] = EstablishmentModel.MASTER_TABLES.get(key)
            
    return render_template('establishment/list.html', masters=allowed)

@establishment_bp.route('/manage/<key>', methods=['GET', 'POST'])
def manage_master(key):
    # Mapping logic
    page_map = {
        'department': 'Department Master', 'designation': 'Designation Master',
        'district': 'District Master', 'location': 'Location Master',
        'ddo': 'DDO Master', 'section': 'Section Master', 'grade': 'Grade Master',
        'class': 'Class Master', 'religion': 'Religion Master',
        'controlling_office': 'Controlling Office Master',
        'office_type': 'Office Type Master',
        'city_category': 'City-Category Master', 'city': 'City Master',
        'salutation': 'Salutation Master', 'relation': 'Relation Master',
        'category': 'Category Master', 'gad_nongad': 'Gad-Nongad Master',
        'discipline': 'Discipline Master'
    }
    
    page_name = page_map.get(key)
    if not page_name: return redirect(url_for('main.index'))

    user_id = session['user_id']
    loc_id = session.get('selected_loc')
    perms = NavModel.check_permission(user_id, loc_id, page_name)
    
    if not perms or not perms.get('AllowView'):
        flash(f"Access denied to {page_name}.", "danger")
        return redirect(url_for('main.index'))

    cfg = EstablishmentModel.MASTER_TABLES.get(key)
    
    if request.method == 'POST':
        if not perms.get('AllowAdd') and not perms.get('AllowUpdate'):
            flash("Permission denied.", "danger")
        else:
            try:
                if EstablishmentModel.save_record(key, request.form, user_id=user_id):
                    flash("Record saved successfully.", "success")
                else:
                    flash("Save failed.", "danger")
            except Exception as e:
                flash(f"Error: {str(e)}", "danger")
        return redirect(url_for(f'establishment.{key}_master'))

    # Pagination Logic
    from app.security import safe_int
    page = safe_int(request.args.get('page'), 1, 1, 10000)
    pagination, sql_limit = get_pagination(cfg['table'], page, order_by=f"ORDER BY {cfg['name']}")
    
    data = DB.fetch_all(f"SELECT * FROM {cfg['table']} {sql_limit}")
    
    record = None
    edit_id = request.args.get('id')
    if edit_id:
        record = EstablishmentModel.get_record(key, edit_id)

    return render_template('establishment/manage.html', 
                           key=key, cfg=cfg, data=data, record=record, 
                           perms=perms, pagination=pagination)

@establishment_bp.route('/delete/<key>/<id>', methods=['POST'])
def delete_generic_master(key, id):
    page_map = {
        'department': 'Department Master', 'designation': 'Designation Master',
        'district': 'District Master', 'location': 'Location Master',
        'ddo': 'DDO Master', 'section': 'Section Master', 'grade': 'Grade Master',
        'class': 'Class Master', 'religion': 'Religion Master',
        'controlling_office': 'Controlling Office Master',
        'office_type': 'Office Type Master',
        'city_category': 'City-Category Master', 'city': 'City Master',
        'salutation': 'Salutation Master', 'relation': 'Relation Master',
        'category': 'Category Master', 'gad_nongad': 'Gad-Nongad Master',
        'discipline': 'Discipline Master'
    }
    perms = NavModel.check_permission(session['user_id'], session.get('selected_loc'), page_map.get(key))
    
    if perms and perms.get('AllowDelete'):
        EstablishmentModel.delete_record(key, id)
        flash("Record deleted.", "success")
    else:
        flash("Delete permission denied.", "danger")
    return redirect(url_for(f'establishment.{key}_master'))

@establishment_bp.route('/city_category_master', methods=['GET', 'POST'])
@permission_required('City-Category Master')
def city_category_master(): return manage_master('city_category')

@establishment_bp.route('/city_master', methods=['GET', 'POST'])
@permission_required('City Master')
def city_master():
    from app.security import safe_str, next_prefixed_id, date_id_15
    user_id = session['user_id']; perm = request.page_perms

    if request.method == 'POST':
        action = (request.form.get('action') or '').strip().upper()
        if action == 'RESET':
            return redirect(url_for('establishment.city_master'))

        if action == 'DELETE':
            if not perm.get('AllowDelete'):
                flash("You do not have permission to delete.", "danger")
                return redirect(url_for('establishment.city_master'))
            delete_id = safe_str(request.form.get('delete_id'), 15)
            try:
                DB.execute("DELETE FROM SAL_City_Mst WHERE pk_cityid = ?", [delete_id])
                flash("City deleted successfully.", "success")
            except Exception as e:
                flash(f"Error: {str(e)}", "danger")
            return redirect(url_for('establishment.city_master'))

        if action in ('SAVE', 'UPDATE'):
            edit_id = safe_str(request.form.get('edit_id'), 15)
            fk_ccid = safe_str(request.form.get('fk_ccid'), 15)
            cityname = safe_str(request.form.get('cityname'), 50)
            address1 = safe_str(request.form.get('address1'), 255)
            address2 = safe_str(request.form.get('address2'), 255)
            metro = 'Y' if request.form.get('metro') else 'N'
            other = 1 if request.form.get('other') else 0

            if edit_id and not perm.get('AllowUpdate'):
                flash("You do not have permission to update.", "danger")
                return redirect(url_for('establishment.city_master'))
            if not edit_id and not perm.get('AllowAdd'):
                flash("You do not have permission to add.", "danger")
                return redirect(url_for('establishment.city_master'))
            if not fk_ccid or not cityname:
                flash("City Category and City Name are required.", "warning")
                return redirect(url_for('establishment.city_master'))

            uid = safe_str(user_id, 15)
            did = date_id_15()
            try:
                if edit_id:
                    DB.execute("""
                        UPDATE SAL_City_Mst
                        SET fk_ccid = ?, cityname = ?, address1 = ?, address2 = ?, metro = ?, other = ?,
                            fk_updUserID = ?, fk_updDateID = ?
                        WHERE pk_cityid = ?
                    """, [fk_ccid, cityname, address1, address2, metro, other, uid, did, edit_id])
                    flash("Record Updated Successfully !", "success")
                else:
                    new_id = next_prefixed_id('SAL_City_Mst', 'pk_cityid', 'CO-')
                    DB.execute("""
                        INSERT INTO SAL_City_Mst
                            (pk_cityid, fk_ccid, cityname, address1, address2, metro, other,
                             fk_insUserID, fk_updUserID, fk_insDateID, fk_updDateID)
                        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """, [new_id, fk_ccid, cityname, address1, address2, metro, other, uid, uid, did, did])
                    flash("Record Saved Successfully !", "success")
            except Exception as e:
                flash(f"Error: {str(e)}", "danger")
            return redirect(url_for('establishment.city_master'))

    page = to_int(request.args.get('page', 1))
    pagination, sql_limit = get_pagination("SAL_City_Mst C", page, order_by="ORDER BY C.cityname")

    cities = DB.fetch_all(f"""
        SELECT C.pk_cityid as id, CC.citycategory as category_name, C.cityname,
               UPPER(LTRIM(RTRIM(ISNULL(C.metro, 'N')))) as metro,
               CAST(ISNULL(C.other, 0) AS INT) as other
        FROM SAL_City_Mst C
        LEFT JOIN SAL_CityCategory_Mst CC ON C.fk_ccid = CC.pk_ccid
        {sql_limit}
    """)

    categories = DB.fetch_all("SELECT pk_ccid as id, citycategory as name FROM SAL_CityCategory_Mst ORDER BY citycategory")

    edit_data = None
    edit_id = request.args.get('edit_id')
    if edit_id:
        edit_data = DB.fetch_one("""
            SELECT pk_cityid as id, fk_ccid, cityname, ISNULL(address1,'') as address1,
                   ISNULL(address2,'') as address2,
                   UPPER(LTRIM(RTRIM(ISNULL(metro, 'N')))) as metro,
                   CAST(ISNULL(other, 0) AS INT) as other
            FROM SAL_City_Mst WHERE pk_cityid = ?
        """, [edit_id])

    return render_template('establishment/city_master.html',
                           cities=cities, categories=categories,
                           edit_data=edit_data, perm=perm, pagination=pagination)

@establishment_bp.route('/salutation_master', methods=['GET', 'POST'])
@permission_required('Salutation Master')
def salutation_master(): return manage_master('salutation')

@establishment_bp.route('/relation_master', methods=['GET', 'POST'])
@permission_required('Relation Master')
def relation_master():
    from app.security import safe_str, safe_int
    user_id = session['user_id']; perm = request.page_perms

    if request.method == 'POST':
        action = (request.form.get('action') or '').strip().upper()
        if action == 'RESET':
            return redirect(url_for('establishment.relation_master'))

        if action == 'DELETE':
            if not perm.get('AllowDelete'):
                flash("You do not have permission to delete.", "danger")
                return redirect(url_for('establishment.relation_master'))
            delete_id = safe_int(request.form.get('delete_id'), 0)
            try:
                DB.execute("DELETE FROM Relation_MST WHERE Pk_Relid = ?", [delete_id])
                flash("Relation deleted successfully.", "success")
            except Exception as e:
                flash(f"Error: {str(e)}", "danger")
            return redirect(url_for('establishment.relation_master'))

        if action in ('SAVE', 'UPDATE'):
            edit_id = safe_int(request.form.get('edit_id'), 0)
            relation_name = safe_str(request.form.get('relation_name'), 50)
            remarks = safe_str(request.form.get('remarks'), 250)

            if edit_id and not perm.get('AllowUpdate'):
                flash("You do not have permission to update.", "danger")
                return redirect(url_for('establishment.relation_master'))
            if not edit_id and not perm.get('AllowAdd'):
                flash("You do not have permission to add.", "danger")
                return redirect(url_for('establishment.relation_master'))
            if not relation_name:
                flash("Relation is required.", "warning")
                return redirect(url_for('establishment.relation_master'))

            try:
                if edit_id:
                    DB.execute("""
                        UPDATE Relation_MST SET Relation_name = ?, Remarks = ? WHERE Pk_Relid = ?
                    """, [relation_name, remarks, edit_id])
                    flash("Record Updated Successfully !", "success")
                else:
                    DB.execute("""
                        INSERT INTO Relation_MST (Relation_name, Remarks, CreatedBy, Createddate)
                        VALUES (?, ?, ?, GETDATE())
                    """, [relation_name, remarks, safe_str(user_id, 150)])
                    flash("Record Saved Successfully !", "success")
            except Exception as e:
                flash(f"Error: {str(e)}", "danger")
            return redirect(url_for('establishment.relation_master'))

    page = to_int(request.args.get('page', 1))
    pagination, sql_limit = get_pagination("Relation_MST", page, order_by="ORDER BY Relation_name")
    relations = DB.fetch_all(f"SELECT Pk_Relid as id, Relation_name as name, ISNULL(Remarks,'') as Remarks FROM Relation_MST {sql_limit}")

    edit_data = None
    edit_id = request.args.get('edit_id')
    if edit_id:
        edit_data = DB.fetch_one("SELECT Pk_Relid as id, Relation_name as name, ISNULL(Remarks,'') as Remarks FROM Relation_MST WHERE Pk_Relid = ?", [safe_int(edit_id, 0)])

    return render_template('establishment/relation_master.html',
                           relations=relations, edit_data=edit_data,
                           perm=perm, pagination=pagination)

@establishment_bp.route('/category_master', methods=['GET', 'POST'])
@permission_required('Category Master')
def category_master():
    from app.security import safe_str, next_prefixed_id, date_id_15
    user_id = session['user_id']; perm = request.page_perms

    if request.method == 'POST':
        action = (request.form.get('action') or '').strip().upper()
        if action == 'RESET':
            return redirect(url_for('establishment.category_master'))

        if action == 'DELETE':
            if not perm.get('AllowDelete'):
                flash("You do not have permission to delete.", "danger")
                return redirect(url_for('establishment.category_master'))
            delete_id = safe_str(request.form.get('delete_id'), 15)
            try:
                DB.execute("DELETE FROM SAL_Category_Mst WHERE pk_catid = ?", [delete_id])
                flash("Category deleted successfully.", "success")
            except Exception as e:
                flash(f"Error: {str(e)}", "danger")
            return redirect(url_for('establishment.category_master'))

        if action in ('SAVE', 'UPDATE'):
            edit_id = safe_str(request.form.get('edit_id'), 15)
            cat_name = safe_str(request.form.get('category_name'), 50)

            if edit_id and not perm.get('AllowUpdate'):
                flash("You do not have permission to update.", "danger")
                return redirect(url_for('establishment.category_master'))
            if not edit_id and not perm.get('AllowAdd'):
                flash("You do not have permission to add.", "danger")
                return redirect(url_for('establishment.category_master'))
            if not cat_name:
                flash("Category Name is required.", "warning")
                return redirect(url_for('establishment.category_master'))

            uid = safe_str(user_id, 15)
            did = date_id_15()
            try:
                if edit_id:
                    DB.execute("""
                        UPDATE SAL_Category_Mst SET category = ?, fk_updUserID = ?, fk_updDateID = ?
                        WHERE pk_catid = ?
                    """, [cat_name, uid, did, edit_id])
                    flash("Record Updated Successfully !", "success")
                else:
                    new_id = next_prefixed_id('SAL_Category_Mst', 'pk_catid', 'CA-')
                    DB.execute("""
                        INSERT INTO SAL_Category_Mst (pk_catid, category, fk_insUserID, fk_updUserID, fk_insDateID, fk_updDateID)
                        VALUES (?, ?, ?, ?, ?, ?)
                    """, [new_id, cat_name, uid, uid, did, did])
                    flash("Record Saved Successfully !", "success")
            except Exception as e:
                flash(f"Error: {str(e)}", "danger")
            return redirect(url_for('establishment.category_master'))

    page = to_int(request.args.get('page', 1))
    pagination, sql_limit = get_pagination("SAL_Category_Mst", page, order_by="ORDER BY category")
    categories = DB.fetch_all(f"SELECT pk_catid as id, category as name FROM SAL_Category_Mst {sql_limit}")

    edit_data = None
    edit_id = request.args.get('edit_id')
    if edit_id:
        edit_data = DB.fetch_one("SELECT pk_catid as id, category as name FROM SAL_Category_Mst WHERE pk_catid = ?", [edit_id])

    return render_template('establishment/category_master.html',
                           categories=categories, edit_data=edit_data,
                           perm=perm, pagination=pagination)

@establishment_bp.route('/gad_nongad_master', methods=['GET', 'POST'])
@permission_required('Gad-Nongad Master')
def gad_nongad_master(): return manage_master('gad_nongad')

@establishment_bp.route('/discipline_master', methods=['GET', 'POST'])
@permission_required('Discipline Master')
def discipline_master(): return manage_master('discipline')

@establishment_bp.route('/department_master', methods=['GET', 'POST'])
@permission_required('Department Master')
def department_master():
    from flask import make_response
    from app.security import safe_str, next_prefixed_id, date_id_15
    user_id = session['user_id']; perm = request.page_perms

    if (request.args.get('export') or '').lower() == 'pdf':
        from app.report_engine import generate_crystal_pdf
        all_depts = DB.fetch_all("""
            SELECT D.description as dept_name,
                   ISNULL(E.empcode + ' ~ ' + E.empname, '') as hod_name,
                   ISNULL(D.Email_Id, '') as email,
                   ISNULL(D.DeptAlias, '') as alias
            FROM Department_Mst D
            LEFT JOIN SAL_Employee_Mst E ON D.Hod_Id = E.pk_empid
            ORDER BY D.description
        """)
        headers = ['S. No.', 'Department', 'HOD Name', 'Email Id', 'Alias']
        rows = [[i + 1, d['dept_name'], d['hod_name'], d['email'], d['alias']] for i, d in enumerate(all_depts)]
        buf = generate_crystal_pdf(
            title='LIST OF DEPARTMENTS',
            subtitle='CCS HAU Establishment Master Directory',
            filters_meta={'Total Departments': len(rows)},
            headers=headers,
            rows=rows,
            landscape_mode=True,
            signature_labels=['Prepared By', 'Verified By'],
        )
        resp = make_response(buf.getvalue())
        resp.headers['Content-Type'] = 'application/pdf'
        resp.headers['Content-Disposition'] = 'inline; filename="Department_Master.pdf"'
        return resp

    if request.method == 'POST':
        action = (request.form.get('action') or '').strip().upper()
        if action == 'RESET':
            return redirect(url_for('establishment.department_master'))

        if action == 'DELETE':
            if not perm.get('AllowDelete'):
                flash("You do not have permission to delete.", "danger")
                return redirect(url_for('establishment.department_master'))
            delete_id = safe_str(request.form.get('delete_id'), 15)
            try:
                DB.execute("DELETE FROM Department_Mst WHERE pk_deptid = ?", [delete_id])
                flash("Department deleted successfully.", "success")
            except Exception as e:
                flash(f"Error: {str(e)}", "danger")
            return redirect(url_for('establishment.department_master'))

        elif action in ('SAVE', 'UPDATE'):
            edit_id = safe_str(request.form.get('edit_id'), 15)
            dept_name = safe_str(request.form.get('department'), 50)
            hod_id = safe_str(request.form.get('hod_id'), 15) or None
            email = safe_str(request.form.get('email'), 50) or None
            alias = safe_str(request.form.get('alias'), 4) or None

            if not dept_name:
                flash("Department is required.", "warning")
                return redirect(url_for('establishment.department_master'))
            if edit_id and not perm.get('AllowUpdate'):
                flash("You do not have permission to update.", "danger")
                return redirect(url_for('establishment.department_master'))
            if not edit_id and not perm.get('AllowAdd'):
                flash("You do not have permission to add.", "danger")
                return redirect(url_for('establishment.department_master'))

            d_id = date_id_15()
            try:
                if edit_id:
                    DB.execute("""
                        UPDATE Department_Mst
                        SET description = ?, Hod_Id = ?, Email_Id = ?, DeptAlias = ?,
                            fk_updUserID = ?, fk_updDateID = ?
                        WHERE pk_deptid = ?
                    """, [dept_name, hod_id, email, alias, user_id, d_id, edit_id])
                    flash("Record Updated Successfully !", "success")
                else:
                    new_id = next_prefixed_id('Department_Mst', 'pk_deptid', 'CO-')
                    DB.execute("""
                        INSERT INTO Department_Mst
                            (pk_deptid, description, Hod_Id, Email_Id, DeptAlias,
                             fk_insUserID, fk_updUserID, fk_insDateID, fk_updDateID)
                        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """, [new_id, dept_name, hod_id, email, alias, user_id, user_id, d_id, d_id])
                    flash("Record Saved Successfully !", "success")
            except Exception as e:
                flash(f"Error: {str(e)}", "danger")
            return redirect(url_for('establishment.department_master'))

    s_type = safe_str(request.args.get('s_type'), 20) or '--Select--'
    s_val = safe_str(request.args.get('s_val'), 100)
    where = " WHERE 1=1"
    params = []
    if s_val and s_type == 'Department':
        where += " AND D.description LIKE ?"
        params.append(f"%{s_val}%")

    page = to_int(request.args.get('page', 1))
    pagination, sql_limit = get_pagination("Department_Mst D", page, where=where, params=params, order_by="ORDER BY D.description")
    departments = DB.fetch_all(f"""
        SELECT D.pk_deptid as id, D.description as dept_name,
               E.empcode + ' ~ ' + E.empname as hod_name, D.DeptAlias as alias
        FROM Department_Mst D
        LEFT JOIN SAL_Employee_Mst E ON D.Hod_Id = E.pk_empid
        {where}
        {sql_limit}
    """, params)

    edit_data = None
    edit_id = safe_str(request.args.get('edit_id'), 15)
    if edit_id:
        edit_data = DB.fetch_one("""
            SELECT D.pk_deptid as id, D.description as department, D.Hod_Id as hod_id,
                   E.empcode + ' ~ ' + E.empname as hod_text, D.Email_Id as email, D.DeptAlias as alias
            FROM Department_Mst D
            LEFT JOIN SAL_Employee_Mst E ON D.Hod_Id = E.pk_empid
            WHERE D.pk_deptid = ?
        """, [edit_id])

    return render_template('establishment/department_master.html',
                           departments=departments, edit_data=edit_data,
                           perm=perm, pagination=pagination,
                           s_type=s_type, s_val=s_val)

@establishment_bp.route('/designation_master', methods=['GET', 'POST'])
@permission_required('Designation Master')
def designation_master():
    from flask import make_response
    from app.security import safe_str, safe_int, next_prefixed_id, date_id_15
    user_id = session['user_id']; perm = request.page_perms

    if (request.args.get('export') or '').lower() == 'pdf':
        from app.report_engine import generate_crystal_pdf
        all_desgs = DB.fetch_all("""
            SELECT D.designation, ISNULL(C.description, '') as cat_name,
                   ISNULL(CL.classname, '') as class_name,
                   ISNULL(G.gradedetails, '') as grade_name,
                   D.senioritylevel, D.retireage
            FROM SAL_Designation_Mst D
            LEFT JOIN SAL_DesignationCat_Mst C ON D.fk_desgcat = C.pk_desgcat
            LEFT JOIN SAL_Class_Mst CL ON D.fk_classId = CL.pk_classid
            LEFT JOIN SAL_Grade_Mst G ON D.fk_gradeid = G.pk_gradeid
            ORDER BY D.designation
        """)
        headers = ['S. No.', 'Designation Name', 'Designation Category', 'Class', 'Grade', 'Seniority Level', 'Retirement Age']
        rows = [[i + 1, d['designation'], d['cat_name'], d['class_name'], d['grade_name'], d['senioritylevel'], d['retireage']] for i, d in enumerate(all_desgs)]
        buf = generate_crystal_pdf(
            title='LIST OF DESIGNATIONS',
            subtitle='CCS HAU Establishment Master Directory',
            filters_meta={'Total Designations': len(rows)},
            headers=headers,
            rows=rows,
            landscape_mode=True,
            signature_labels=['Prepared By', 'Verified By'],
        )
        resp = make_response(buf.getvalue())
        resp.headers['Content-Type'] = 'application/pdf'
        resp.headers['Content-Disposition'] = 'inline; filename="Designation_Master.pdf"'
        return resp

    if request.method == 'POST':
        action = (request.form.get('action') or '').strip().upper()
        if action == 'RESET':
            return redirect(url_for('establishment.designation_master'))

        if action == 'DELETE':
            if not perm.get('AllowDelete'):
                flash("You do not have permission to delete.", "danger")
                return redirect(url_for('establishment.designation_master'))
            delete_id = safe_str(request.form.get('delete_id'), 15)
            try:
                DB.execute("DELETE FROM SAL_Designation_Mst WHERE pk_desgid = ?", [delete_id])
                flash("Designation deleted successfully.", "success")
            except Exception as e:
                flash(f"Error: {str(e)}", "danger")
            return redirect(url_for('establishment.designation_master'))

        if action in ('SAVE', 'UPDATE'):
            edit_id = safe_str(request.form.get('edit_id'), 15)
            designation = safe_str(request.form.get('designation'), 100)
            grade_id = safe_str(request.form.get('grade_id'), 15) or None
            desg_cat_id = safe_int(request.form.get('desg_cat_id'), 0) or None
            class_id = safe_str(request.form.get('class_id'), 15) or None
            retire_age = safe_int(request.form.get('retire_age'), 60, 18, 99)
            seniority_level = safe_int(request.form.get('seniority_level'), 1, 0, 999)
            qualification = safe_str(request.form.get('qualification'), 255) or None
            remarks = safe_str(request.form.get('remarks'), 255) or None
            is_authority = 1 if request.form.get('is_authority') else 0
            next_desg_id = safe_str(request.form.get('next_desg_id'), 15) or None
            appointing_auth_id = safe_str(request.form.get('appointing_auth_id'), 25) or None

            if not designation or not desg_cat_id or not class_id:
                flash("Designation, Designation Category, and Class are required.", "warning")
                return redirect(url_for('establishment.designation_master'))

            is_teaching = 1 if str(desg_cat_id) == '9' else 0
            grade_pay = None
            if grade_id:
                grade_pay = DB.fetch_scalar("SELECT gradepay FROM SAL_Grade_Mst WHERE pk_gradeid = ?", [grade_id])

            if edit_id and not perm.get('AllowUpdate'):
                flash("You do not have permission to update.", "danger")
                return redirect(url_for('establishment.designation_master'))
            if not edit_id and not perm.get('AllowAdd'):
                flash("You do not have permission to add.", "danger")
                return redirect(url_for('establishment.designation_master'))

            d_id = date_id_15()
            try:
                if edit_id:
                    DB.execute("""
                        UPDATE SAL_Designation_Mst
                        SET designation = ?, fk_gradeid = ?, gradepay = ?, fk_desgcat = ?, fk_classId = ?,
                            retireage = ?, senioritylevel = ?, qualification = ?, remarks = ?,
                            Chk_AppointingAuth = ?, fk_Prodesig = ?, nextdesig = ?, Appointing_Auth = ?, isteaching = ?,
                            fk_updUserID = ?, fk_updDateID = ?
                        WHERE pk_desgid = ?
                    """, [designation, grade_id, grade_pay, desg_cat_id, class_id,
                          retire_age, seniority_level, qualification, remarks,
                          is_authority, next_desg_id, next_desg_id, appointing_auth_id, is_teaching,
                          user_id, d_id, edit_id])
                    flash("Record Updated Successfully !", "success")
                else:
                    new_id = next_prefixed_id('SAL_Designation_Mst', 'pk_desgid', 'DS-')
                    DB.execute("""
                        INSERT INTO SAL_Designation_Mst
                            (pk_desgid, designation, fk_gradeid, gradepay, fk_desgcat, fk_classId,
                             retireage, senioritylevel, qualification, remarks,
                             Chk_AppointingAuth, fk_Prodesig, nextdesig, Appointing_Auth, isteaching,
                             fk_insUserID, fk_updUserID, fk_insDateID, fk_updDateID)
                        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """, [new_id, designation, grade_id, grade_pay, desg_cat_id, class_id,
                          retire_age, seniority_level, qualification, remarks,
                          is_authority, next_desg_id, next_desg_id, appointing_auth_id, is_teaching,
                          user_id, user_id, d_id, d_id])
                    flash("Record Saved Successfully !", "success")
            except Exception as e:
                flash(f"Error: {str(e)}", "danger")
            return redirect(url_for('establishment.designation_master'))

    page = to_int(request.args.get('page', 1))
    pagination, sql_limit = get_pagination("SAL_Designation_Mst D", page, order_by="ORDER BY D.designation")

    designations = DB.fetch_all(f"""
        SELECT D.pk_desgid as id, D.designation, C.description as cat_name, CL.classname as class_name,
               G.gradedetails as grade_name, D.senioritylevel, D.retireage
        FROM SAL_Designation_Mst D
        LEFT JOIN SAL_DesignationCat_Mst C ON D.fk_desgcat = C.pk_desgcat
        LEFT JOIN SAL_Class_Mst CL ON D.fk_classId = CL.pk_classid
        LEFT JOIN SAL_Grade_Mst G ON D.fk_gradeid = G.pk_gradeid
        {sql_limit}
    """)

    grades = DB.fetch_all("""
        SELECT pk_gradeid as id,
               ISNULL(gradedetails, '') + '(' + CAST(CAST(ISNULL(gradepay, 0) AS BIGINT) AS VARCHAR(20)) + ')' as name,
               CAST(CAST(ISNULL(gradepay, 0) AS BIGINT) AS VARCHAR(20)) as gradepay
        FROM SAL_Grade_Mst
        ORDER BY gradedetails
    """)
    categories = DB.fetch_all("SELECT pk_desgcat as id, description as name FROM SAL_DesignationCat_Mst ORDER BY description")
    classes = DB.fetch_all("SELECT pk_classid as id, classname as name FROM SAL_Class_Mst ORDER BY classname")
    all_designations = DB.fetch_all("SELECT pk_desgid as id, designation as name FROM SAL_Designation_Mst ORDER BY designation")
    appointing_authorities = DB.fetch_all("""
        SELECT pk_desgid as id, designation as name
        FROM SAL_Designation_Mst
        WHERE Chk_AppointingAuth = 1
        ORDER BY designation
    """)

    edit_data = None
    edit_id = safe_str(request.args.get('edit_id'), 15)
    if edit_id:
        edit_data = DB.fetch_one("""
            SELECT D.*, CAST(CAST(ISNULL(G.gradepay, ISNULL(D.gradepay, 0)) AS BIGINT) AS VARCHAR(20)) as grade_pay_disp
            FROM SAL_Designation_Mst D
            LEFT JOIN SAL_Grade_Mst G ON D.fk_gradeid = G.pk_gradeid
            WHERE D.pk_desgid = ?
        """, [edit_id])

    return render_template('establishment/designation_master.html',
                           designations=designations, grades=grades, categories=categories,
                           classes=classes, all_designations=all_designations,
                           appointing_authorities=appointing_authorities,
                           edit_data=edit_data, perm=perm, pagination=pagination)

@establishment_bp.route('/district_master', methods=['GET', 'POST'])
@permission_required('District Master')
def district_master(): return manage_master('district')

@establishment_bp.route('/location_master', methods=['GET', 'POST'])
@permission_required('Location Master')
def location_master(): return manage_master('location')

@establishment_bp.route('/ddo_master', methods=['GET', 'POST'])
@permission_required('DDO Master')
def ddo_master(): return manage_master('ddo')

@establishment_bp.route('/class_master', methods=['GET', 'POST'])
@permission_required('Class Master')
def class_master():
    from flask import make_response
    from app.security import safe_str, next_prefixed_id, date_id_15
    user_id = session['user_id']; perm = request.page_perms

    if (request.args.get('export') or '').lower() == 'pdf':
        from app.report_engine import generate_crystal_pdf
        all_cls = DB.fetch_all("""
            SELECT C.classname, ISNULL(G.gadnongad, '-') as gad_name, C.isTeaching, C.isOfficer
            FROM SAL_Class_Mst C
            LEFT JOIN SAL_GadNongad_Mst G ON C.fk_gadid = G.pk_gadid
            ORDER BY C.classname
        """)
        headers = ['S. No.', 'Class Name', 'Gad-Nongad', 'Is Teaching?', 'Is Non Teaching?']
        rows = [[i + 1, c['classname'], c['gad_name'], 'Yes' if c['isTeaching'] else 'No', 'Yes' if c['isOfficer'] else 'No'] for i, c in enumerate(all_cls)]
        buf = generate_crystal_pdf(
            title='LIST OF CLASS DETAILS',
            subtitle='CCS HAU Establishment Master Directory',
            filters_meta={'Total Classes': len(rows)},
            headers=headers,
            rows=rows,
            landscape_mode=False,
            signature_labels=['Prepared By', 'Verified By'],
        )
        resp = make_response(buf.getvalue())
        resp.headers['Content-Type'] = 'application/pdf'
        resp.headers['Content-Disposition'] = 'inline; filename="class_master.pdf"'
        return resp

    if request.method == 'POST':
        action = (request.form.get('action') or '').strip().upper()
        if action == 'RESET':
            return redirect(url_for('establishment.class_master'))

        if action == 'DELETE':
            if not perm.get('AllowDelete'):
                flash("You do not have permission to delete.", "danger")
                return redirect(url_for('establishment.class_master'))
            delete_id = safe_str(request.form.get('delete_id'), 15)
            try:
                DB.execute("DELETE FROM SAL_Class_Mst WHERE pk_classid = ?", [delete_id])
                flash("Class deleted successfully.", "success")
            except Exception as e:
                flash(f"Error: {str(e)}", "danger")
            return redirect(url_for('establishment.class_master'))

        if action in ('SAVE', 'UPDATE'):
            edit_id = safe_str(request.form.get('edit_id'), 15)
            name = safe_str(request.form.get('name'), 50)
            gad_id = safe_str(request.form.get('gad_id'), 15)
            is_teaching = 1 if request.form.get('is_teaching') else 0
            is_officer = 1 if request.form.get('is_officer') else 0

            if edit_id and not perm.get('AllowUpdate'):
                flash("You do not have permission to update.", "danger")
                return redirect(url_for('establishment.class_master'))
            if not edit_id and not perm.get('AllowAdd'):
                flash("You do not have permission to add.", "danger")
                return redirect(url_for('establishment.class_master'))
            if not name or not gad_id:
                flash("Class Name and Gad-Nongad are required.", "warning")
                return redirect(url_for('establishment.class_master'))

            uid = safe_str(user_id, 15)
            did = date_id_15()
            try:
                if edit_id:
                    DB.execute("""
                        UPDATE SAL_Class_Mst
                        SET classname = ?, fk_gadid = ?, isTeaching = ?, isOfficer = ?,
                            fk_updUserID = ?, fk_updDateID = ?
                        WHERE pk_classid = ?
                    """, [name, gad_id, is_teaching, is_officer, uid, did, edit_id])
                    flash("Record Updated Successfully !", "success")
                else:
                    new_id = next_prefixed_id('SAL_Class_Mst', 'pk_classid', 'CL-')
                    DB.execute("""
                        INSERT INTO SAL_Class_Mst
                            (pk_classid, classname, fk_gadid, isTeaching, isOfficer,
                             fk_insUserID, fk_updUserID, fk_insDateID, fk_updDateID)
                        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """, [new_id, name, gad_id, is_teaching, is_officer, uid, uid, did, did])
                    flash("Record Saved Successfully !", "success")
            except Exception as e:
                flash(f"Error: {str(e)}", "danger")
            return redirect(url_for('establishment.class_master'))

    page = to_int(request.args.get('page', 1))
    pagination, sql_limit = get_pagination("SAL_Class_Mst C", page, order_by="ORDER BY C.classname")

    classes = DB.fetch_all(f"""
        SELECT C.pk_classid as id, C.classname, G.gadnongad as gad_name, C.isTeaching, C.isOfficer
        FROM SAL_Class_Mst C
        LEFT JOIN SAL_GadNongad_Mst G ON C.fk_gadid = G.pk_gadid
        {sql_limit}
    """)

    gad_list = DB.fetch_all("SELECT pk_gadid as id, gadnongad as name FROM SAL_GadNongad_Mst ORDER BY gadnongad")

    edit_data = None
    edit_id = request.args.get('edit_id')
    if edit_id:
        edit_data = DB.fetch_one("SELECT pk_classid as id, classname as name, fk_gadid as gad_id, isTeaching as is_teaching, isOfficer as is_officer FROM SAL_Class_Mst WHERE pk_classid = ?", [edit_id])

    return render_template('establishment/class_master.html',
                           classes=classes, gad_list=gad_list,
                           edit_data=edit_data, perm=perm, pagination=pagination)

@establishment_bp.route('/grade_master', methods=['GET', 'POST'])
@permission_required('Grade Master')
def grade_master(): return manage_master('grade')

@establishment_bp.route('/section_master', methods=['GET', 'POST'])
@permission_required('Section Master')
def section_master():
    from flask import make_response
    from app.security import safe_str, next_prefixed_id
    perm = request.page_perms

    if (request.args.get('export') or '').lower() == 'pdf':
        from app.report_engine import generate_crystal_pdf
        all_secs = DB.fetch_all("""
            SELECT ISNULL(D.description, '') as dept_name, S.description,
                   ISNULL(E.empcode + ' ~ ' + E.empname, '') as so_name,
                   ISNULL(S.Email_Id, '') as email,
                   ISNULL(S.SectionAlias, '') as alias
            FROM SAL_Section_Mst S
            LEFT JOIN Department_Mst D ON S.fk_deptid = D.pk_deptid
            LEFT JOIN SAL_Employee_Mst E ON S.SOD_Id = E.pk_empid
            ORDER BY S.description
        """)
        headers = ['S. No.', 'Department', 'Section', 'Section Officer', 'Email Id', 'Alias']
        rows = [[i + 1, s['dept_name'], s['description'], s['so_name'], s['email'], s['alias']] for i, s in enumerate(all_secs)]
        buf = generate_crystal_pdf(
            title='LIST OF SECTIONS',
            subtitle='CCS HAU Establishment Master Directory',
            filters_meta={'Total Sections': len(rows)},
            headers=headers,
            rows=rows,
            landscape_mode=True,
            signature_labels=['Prepared By', 'Verified By'],
        )
        resp = make_response(buf.getvalue())
        resp.headers['Content-Type'] = 'application/pdf'
        resp.headers['Content-Disposition'] = 'inline; filename="Section_Master.pdf"'
        return resp

    if request.method == 'POST':
        action = (request.form.get('action') or '').strip().upper()
        if action == 'RESET':
            return redirect(url_for('establishment.section_master'))

        if action == 'DELETE':
            if not perm.get('AllowDelete'):
                flash("You do not have permission to delete.", "danger")
                return redirect(url_for('establishment.section_master'))
            delete_id = safe_str(request.form.get('delete_id'), 15)
            try:
                DB.execute("DELETE FROM SAL_Section_Mst WHERE pk_sectionid = ?", [delete_id])
                flash("Section deleted successfully.", "success")
            except Exception as e:
                flash(f"Error: {str(e)}", "danger")
            return redirect(url_for('establishment.section_master'))

        elif action in ('SAVE', 'UPDATE'):
            edit_id = safe_str(request.form.get('edit_id'), 15)
            dept_id = safe_str(request.form.get('dept_id'), 15) or None
            description = safe_str(request.form.get('description'), 100)
            so_id = safe_str(request.form.get('so_id'), 15) or None
            email = safe_str(request.form.get('email'), 50) or None
            alias = safe_str(request.form.get('alias'), 4) or None

            if not dept_id or not description:
                flash("Department and Section are required.", "warning")
                return redirect(url_for('establishment.section_master'))
            if edit_id and not perm.get('AllowUpdate'):
                flash("You do not have permission to update.", "danger")
                return redirect(url_for('establishment.section_master'))
            if not edit_id and not perm.get('AllowAdd'):
                flash("You do not have permission to add.", "danger")
                return redirect(url_for('establishment.section_master'))

            try:
                if edit_id:
                    DB.execute("""
                        UPDATE SAL_Section_Mst
                        SET description = ?, fk_deptid = ?, SOD_Id = ?, Email_Id = ?, SectionAlias = ?
                        WHERE pk_sectionid = ?
                    """, [description, dept_id, so_id, email, alias, edit_id])
                    flash("Record Updated Successfully !", "success")
                else:
                    new_id = next_prefixed_id('SAL_Section_Mst', 'pk_sectionid', 'SE-')
                    DB.execute("""
                        INSERT INTO SAL_Section_Mst (pk_sectionid, description, fk_deptid, SOD_Id, Email_Id, SectionAlias)
                        VALUES (?, ?, ?, ?, ?, ?)
                    """, [new_id, description, dept_id, so_id, email, alias])
                    flash("Record Saved Successfully !", "success")
            except Exception as e:
                flash(f"Error: {str(e)}", "danger")
            return redirect(url_for('establishment.section_master'))

    page = to_int(request.args.get('page', 1))
    pagination, sql_limit = get_pagination("SAL_Section_Mst S", page, order_by="ORDER BY S.description")
    sections = DB.fetch_all(f"""
        SELECT S.pk_sectionid as id, S.description, D.description as dept_name,
               E.empcode + ' ~ ' + E.empname as so_name, S.SectionAlias as alias
        FROM SAL_Section_Mst S
        LEFT JOIN Department_Mst D ON S.fk_deptid = D.pk_deptid
        LEFT JOIN SAL_Employee_Mst E ON S.SOD_Id = E.pk_empid
        {sql_limit}
    """)

    departments = DB.fetch_all("SELECT pk_deptid as id, description as name FROM Department_Mst ORDER BY description")

    edit_data = None
    edit_id = safe_str(request.args.get('edit_id'), 15)
    if edit_id:
        edit_data = DB.fetch_one("""
            SELECT S.pk_sectionid as id, S.description, S.fk_deptid as dept_id, S.SOD_Id as so_id,
                   E.empcode + ' ~ ' + E.empname as so_text, S.Email_Id as email, S.SectionAlias as alias
            FROM SAL_Section_Mst S
            LEFT JOIN SAL_Employee_Mst E ON S.SOD_Id = E.pk_empid
            WHERE S.pk_sectionid = ?
        """, [edit_id])

    return render_template('establishment/section_master.html',
                           sections=sections, departments=departments, edit_data=edit_data,
                           perm=perm, pagination=pagination)

@establishment_bp.route('/religion_master', methods=['GET', 'POST'])
@permission_required('Religion Master')
def religion_master(): return manage_master('religion')

@establishment_bp.route('/controlling_office_master', methods=['GET', 'POST'])
@permission_required('Controlling Office Master')
def controlling_office_master(): return manage_master('controlling_office')

@establishment_bp.route('/office_type_master', methods=['GET', 'POST'])
@permission_required('Office Type Master')
def office_type_master():
    user_id = session['user_id']; loc_id = session.get('selected_loc'); perm = NavModel.check_permission(user_id, loc_id, 'Office Type Master')
    
    if request.method == 'POST':
        action = (request.form.get('action') or '').strip().upper()
        if action == 'RESET':
            return redirect(url_for('establishment.office_type_master'))
            
        if action == 'DELETE':
            if not perm.get('AllowDelete'):
                flash("You do not have permission to delete.", "danger")
                return redirect(url_for('establishment.office_type_master'))
            delete_id = request.form.get('delete_id')
            try:
                DB.execute("DELETE FROM OfficeTypeMaster WHERE OfficeTypeID = ?", [delete_id])
                flash("Office Type deleted successfully.", "success")
            except Exception as e: flash(f"Error: {str(e)}", "danger")
            return redirect(url_for('establishment.office_type_master'))
            
        if action == 'SAVE' or action == 'UPDATE':
            edit_id = request.form.get('edit_id')
            code = request.form.get('code')
            name = request.form.get('name')
            
            if edit_id and not perm.get('AllowUpdate'):
                flash("You do not have permission to update.", "danger")
                return redirect(url_for('establishment.office_type_master'))
            if not edit_id and not perm.get('AllowAdd'):
                flash("You do not have permission to add.", "danger")
                return redirect(url_for('establishment.office_type_master'))
                
            try:
                if edit_id:
                    DB.execute("""
                        UPDATE OfficeTypeMaster SET code = ?, OfficeName = ? WHERE OfficeTypeID = ?
                    """, [code, name, edit_id])
                    flash("Record Updated Successfully !", "success")
                else:
                    DB.execute("""
                        INSERT INTO OfficeTypeMaster (code, OfficeName) VALUES (?, ?)
                    """, [code, name])
                    flash("Record Saved Successfully !", "success")
            except Exception as e: flash(f"Error: {str(e)}", "danger")
            return redirect(url_for('establishment.office_type_master'))
            
    page = to_int(request.args.get('page', 1)); pagination, sql_limit = get_pagination("OfficeTypeMaster", page, order_by="ORDER BY OfficeName")
    types = DB.fetch_all(f"SELECT OfficeTypeID as id, code, OfficeName as name FROM OfficeTypeMaster {sql_limit}")
    
    edit_data = None; edit_id = request.args.get('edit_id')
    if edit_id:
        edit_data = DB.fetch_one("SELECT OfficeTypeID as id, code, OfficeName as name FROM OfficeTypeMaster WHERE OfficeTypeID = ?", [edit_id])
        
    return render_template('establishment/office_type_master.html', 
                           types=types, edit_data=edit_data, 
                           perm=perm, pagination=pagination)

@establishment_bp.route('/employee_master')
def _handle_employee_master(endpoint_name='establishment.employee_master', extra_ctx=None, perm_override=None, retired_only=False):
    from app.models.hrms import EmployeeModel
    from app.models.hrms_payroll import HrmsPayrollModel
    from app.security import date_id_15, next_prefixed_id, safe_date_iso, safe_float, safe_int, safe_str
    from app.utils import get_pagination_range

    user_id = session['user_id']
    loc_id = session.get('selected_loc')
    perm = perm_override if perm_override is not None else NavModel.check_permission(user_id, loc_id, 'Employee Master')

    def get_action():
        vals = [(v or '').strip().upper() for v in request.form.getlist('action')]
        vals = [v for v in vals if v]
        return vals[-1] if vals else ''

    def sval(name, max_len=255):
        return safe_str(request.form.get(name), max_len)

    def sid(name, max_len=50):
        v = safe_str(request.form.get(name), max_len)
        return v or None

    def sbit(name):
        v = (request.form.get(name) or '').strip().lower()
        return 1 if v in ('1', 'on', 'true', 'yes', 'y') else 0

    def sdate(name):
        return safe_date_iso(request.form.get(name))

    def _collect_filter_args(source):
        keys = (
            's_emp_code', 's_manual_emp_code', 's_emp_name', 's_ctrl_id', 's_loc_id',
            's_ddo_id', 's_desg_id', 's_dept_id', 's_nature_id', 's_section_id',
            's_fund_id', 's_city_id', 's_scheme_group', 's_status', 's_scheme_id',
            's_sort_by', 's_med_type',
        )
        args = {}
        for k in keys:
            v = safe_str(source.get(k), 60)
            if v:
                args[k] = v
        return args

    show_heads = str(request.args.get('show_heads') or '').strip() == '1'

    if request.method == 'POST':
        action = get_action()

        if action == 'RESET':
            return redirect(url_for(endpoint_name))

        if action in ('SEARCH', 'VIEW'):
            args = _collect_filter_args(request.form)
            args['page'] = 1
            return redirect(url_for(endpoint_name, **args))

        if action == 'DELETE':
            if not perm.get('AllowDelete'):
                flash('You do not have permission to delete.', 'danger')
                return redirect(url_for(endpoint_name))
            del_id = sval('del_emp_id', 30)
            ok, msg = EmployeeModel.delete_employee(del_id)
            flash(msg, 'success' if ok else 'danger')
            args = _collect_filter_args(request.form)
            return redirect(url_for(endpoint_name, **args))

        if action == 'HEADS':
            emp_id = sval('edit_id', 30)
            args = _collect_filter_args(request.form)
            if emp_id:
                args['edit_id'] = emp_id
            args['show_heads'] = '1'
            return redirect(url_for(endpoint_name, **args) + '#heads_section')

        if action in ('SAVE', 'UPDATE'):
            emp_id = sval('edit_id', 30)
            is_new = not emp_id

            if is_new and action == 'UPDATE':
                flash('Please select an employee to update.', 'danger')
                return redirect(url_for(endpoint_name))

            if is_new and not perm.get('AllowAdd'):
                flash('You do not have permission to add.', 'danger')
                return redirect(url_for(endpoint_name))

            if (not is_new) and not perm.get('AllowUpdate'):
                flash('You do not have permission to update.', 'danger')
                return redirect(url_for(endpoint_name, edit_id=emp_id))

            empname_val = sval('empname', 250)
            if not empname_val:
                flash('Employee Name is required.', 'danger')
                return redirect(url_for(endpoint_name, edit_id=emp_id) if emp_id else url_for(endpoint_name))

            dt_id = date_id_15()

            try:
                scheme_group_val = sid('scheme_id', 15) or sid('scheme_group_id', 15)
                scheme_code_raw = sid('scheme_code_id', 20)
                scheme_code_int = safe_int(scheme_code_raw, 0, 1) if (scheme_code_raw and scheme_code_raw.isdigit()) else None

                if is_new:
                    empcode = sval('empcode', 25) or EmployeeModel.get_next_empcode()
                    ddo_req = sid('actual_ddo_id', 15)
                    loc_req = sid('actual_loc_id', 15)
                    city_req = sid('posting_city_id', 15)
                    dept_req = sid('actual_dept_id', 15)
                    desg_req = sid('post_desg_id', 15) or sid('working_desg_id', 15)
                    nat_req = sid('nature_id', 15)
                    grd_req = sid('grade_id', 15)
                    fnd_req = sid('fund_id', 15)
                    sal_type_req = safe_int(request.form.get('sal_type_id'), 0, 1, 99)

                    missing = [lbl for lbl, val in (
                        ('Actual DDO', ddo_req), ('Actual Location', loc_req), ('Posting Station', city_req),
                        ('Actual Department', dept_req), ('Post', desg_req), ('Nature Type', nat_req),
                        ('Grade', grd_req), ('Fund Type', fnd_req), ('Scheme Code', scheme_code_int),
                        ('Salary Type', sal_type_req or None),
                    ) if not val]
                    if missing:
                        flash('Required fields missing: ' + ', '.join(missing) + '.', 'danger')
                        return redirect(url_for(endpoint_name))

                    dup = DB.fetch_scalar("SELECT COUNT(*) FROM SAL_Employee_Mst WHERE empcode = ?", [empcode]) or 0
                    if dup:
                        empcode = EmployeeModel.get_next_empcode()

                    emp_id = next_prefixed_id('SAL_Employee_Mst', 'pk_empid', 'CO-')
                    new_empid_num = to_int(DB.fetch_scalar('SELECT ISNULL(MAX(empid), 0) FROM SAL_Employee_Mst') or 0) + 1
                    DB.execute('''
                        INSERT INTO SAL_Employee_Mst (
                            pk_empid, empid, empcode, empname,
                            fk_ddoid, fk_locid, fk_cityid, fk_deptid, fk_desgid,
                            fk_natureid, fk_gradeid, fk_fundid, fk_anc, fk_saltypeid,
                            paymode, curbasic, gradepay, nextincamount,
                            employeeleftstatus, leftreason,
                            proftax_app, transferstatus, stopsalary, stoppf, suspended, ishandicap, ondeputation,
                            fk_insUserID, fk_updUserID, fk_insDateID, fk_updDateID, lastupdateddate
                        ) VALUES (
                            ?, ?, ?, ?,
                            ?, ?, ?, ?, ?,
                            ?, ?, ?, ?, ?,
                            ?, ?, ?, ?,
                            'N', 'N',
                            0, 0, 0, 0, 0, 0, 0,
                            ?, ?, ?, ?, GETDATE()
                        )
                    ''', [
                        emp_id, new_empid_num, empcode, empname_val,
                        ddo_req, loc_req, city_req, dept_req, desg_req,
                        nat_req, grd_req, fnd_req, scheme_code_int, sal_type_req,
                        sid('paymode', 1) or 'B',
                        safe_float(request.form.get('basic'), 0.0, 0.0),
                        safe_float(request.form.get('gradepay'), 0.0, 0.0),
                        safe_float(request.form.get('inc_percentage'), 3.0, 0.0),
                        user_id, user_id, dt_id, dt_id,
                    ])

                sal_type_val = sid('sal_type_id', 10)
                sal_type_int = safe_int(sal_type_val, 0, 1, 99) if (sal_type_val and sal_type_val.isdigit()) else None
                asso_raw = sid('asso_id', 10)
                asso_int = safe_int(asso_raw, 0, 1) if (asso_raw and asso_raw.isdigit()) else None
                salut_raw = sid('salutation_id', 10)
                salut_int = safe_int(salut_raw, 0, 1) if (salut_raw and salut_raw.isdigit()) else None
                spec_raw = sid('spec_id', 10)
                spec_int = safe_int(spec_raw, 0, 1) if (spec_raw and spec_raw.isdigit()) else None
                pspec_raw = sid('posted_spec_id', 10)
                pspec_int = safe_int(pspec_raw, 0, 1) if (pspec_raw and pspec_raw.isdigit()) else None

                DB.execute('''
                    UPDATE SAL_Employee_Mst
                    SET manualempcode = ?,
                        fK_Salutation_ID = ?,
                        empname = ?,
                        fathername = ?,
                        idcard = ?,
                        panno = ?,
                        ecrno = TRY_CONVERT(numeric(18,0), NULLIF(?, '')),
                        AadhaarNo = ?,
                        ecrpageno = TRY_CONVERT(numeric(18,0), NULLIF(?, '')),
                        LibraryCardNo = ?,
                        remarks = ?,
                        martialstatus = ?,
                        paymode = COALESCE(?, paymode),
                        bankaccountno = ?,
                        fk_bankid = ?,
                        fk_controllingid = ?,
                        fk_postedcontrollingid = ?,
                        fk_ddoid = COALESCE(?, fk_ddoid),
                        postingddo = ?,
                        fk_locid = COALESCE(?, fk_locid),
                        postinglocation = ?,
                        fk_deptid = COALESCE(?, fk_deptid),
                        fk_Pdeptid = ?,
                        fk_sectionid = ?,
                        fk_postedsectionid = ?,
                        fk_disid = ?,
                        fk_natureid = COALESCE(?, fk_natureid),
                        fk_fundid = COALESCE(?, fk_fundid),
                        fk_SubGroupId = ?,
                        fk_anc = COALESCE(?, fk_anc),
                        leftdate = TRY_CONVERT(datetime, NULLIF(?, ''), 23),
                        employeeleftstatus = COALESCE(?, employeeleftstatus),
                        leftreason = COALESCE(?, leftreason),
                        leftremarks = ?,
                        reportingto = ?,
                        incdate = TRY_CONVERT(datetime, NULLIF(?, ''), 23),
                        pfileno = ?,
                        mbfno = ?,
                        fromddo = ?,
                        pgteachercode = ?,
                        sipremno = ?,
                        fK_Asso_ID = ?,
                        addcharge = ?,
                        typeofallowance = ?,
                        stopsalary = ?,
                        StopSalEffecDate = TRY_CONVERT(datetime, NULLIF(?, ''), 23),
                        ishandicap = ?,
                        stoppf = ?,
                        stopattendance = ?,
                        hrahrdnotapplicable = ?,
                        isgazetted = ?,
                        ondeputation = ?,
                        workdetails = ?,
                        fk_saltypeid = COALESCE(?, fk_saltypeid),
                        fk_cityid = COALESCE(?, fk_cityid),
                        fk_desgid = COALESCE(?, fk_desgid),
                        fk_pdesgid = ?,
                        fK_DesignspecId = ?,
                        fK_PDesignspecId = ?,
                        fk_gradeid = COALESCE(?, fk_gradeid),
                        fk_cgradeid = ?,
                        level_type = ?,
                        level_name = ?,
                        cell_number = ?,
                        gradepay = COALESCE(TRY_CONVERT(numeric(18,2), NULLIF(?, '')), gradepay),
                        cgradepay = TRY_CONVERT(numeric(18,2), NULLIF(?, '')),
                        curbasic = COALESCE(TRY_CONVERT(numeric(18,2), NULLIF(?, '')), curbasic),
                        nextincamount = COALESCE(TRY_CONVERT(numeric(18,2), NULLIF(?, '')), nextincamount),
                        specialpay = COALESCE(TRY_CONVERT(numeric(18,2), NULLIF(?, '')), specialpay),
                        cspecialpay = TRY_CONVERT(numeric(18,2), NULLIF(?, '')),
                        ca = COALESCE(TRY_CONVERT(numeric(18,2), NULLIF(?, '')), ca),
                        cuca = TRY_CONVERT(numeric(18,2), NULLIF(?, '')),
                        specialallowance = COALESCE(TRY_CONVERT(numeric(18,2), NULLIF(?, '')), specialallowance),
                        cspecialallowance = TRY_CONVERT(numeric(18,2), NULLIF(?, '')),
                        personalpay = COALESCE(TRY_CONVERT(numeric(18,2), NULLIF(?, '')), personalpay),
                        PhdAllowance = TRY_CONVERT(numeric(18,2), NULLIF(?, '')),
                        email = ?,
                        fk_updUserID = ?,
                        fk_updDateID = ?,
                        lastupdateddate = GETDATE()
                    WHERE pk_empid = ?
                ''', [
                    sid('manualcode', 50), salut_int, empname_val, sid('fathername', 255), sid('idcard', 255),
                    sid('panno', 25), sval('ecrno', 30), sid('aadhaarno', 50), sval('ecrpageno', 30), sid('libcardno', 20),
                    sid('remarks', 255), sid('marital_id', 50),
                    sid('paymode', 1), sid('accno', 50), sid('bank_id', 15),
                    sid('actual_ctrl_id', 15), sid('posted_ctrl_id', 15), sid('actual_ddo_id', 15), sid('posted_ddo_id', 15),
                    sid('actual_loc_id', 15), sid('posted_loc_id', 15), sid('actual_dept_id', 15), sid('posted_dept_id', 15),
                    sid('section_id', 15), sid('posted_section_id', 15),
                    sid('discipline_id', 15), sid('nature_id', 15), sid('fund_id', 15),
                    scheme_group_val, scheme_code_int,
                    sdate('left_date') or '', sid('left_status', 1), sid('left_reason', 1), sid('left_remarks', 255), sid('reporting_to', 15),
                    sdate('inc_date') or '', sid('pf_no', 100), sid('welfare_no', 50), sid('from_ddo', 100), sid('pg_teacher_code', 20),
                    sid('si_prem_no', 20), asso_int, sid('add_charge', 255), sid('medical_allowance_type', 1),
                    sbit('stop_salary'), sdate('stop_sal_date') or '', sbit('is_handicap'), sbit('stop_gpf'), sbit('stop_attendance'),
                    sbit('hra_not_app'), sbit('is_gazetted'), sbit('on_deputation'), sid('work_details', 255),
                    sal_type_int, sid('posting_city_id', 15), sid('post_desg_id', 15), sid('working_desg_id', 30),
                    spec_int, pspec_int, sid('grade_id', 15), sid('current_grade_id', 15),
                    sid('level_type', 50) if sval('level_type', 50) not in ('', '0') else None,
                    sid('level_name', 50), sid('cell_number', 50),
                    sval('gradepay', 20), sval('cgradepay', 20), sval('basic', 20),
                    sval('inc_percentage', 20), sval('specialpay', 20), sval('cspecialpay', 20),
                    sval('ca', 20), sval('cuca', 20), sval('specialallowance', 20), sval('cspecialallowance', 20),
                    sval('personalpay', 20), sval('phd_allowance', 20),
                    sid('email', 100), user_id, dt_id, emp_id
                ])

                other_exists = int(DB.fetch_scalar('SELECT COUNT(*) FROM SAL_EmployeeOther_Details WHERE fk_empid = ?', [emp_id]) or 0) > 0
                dob_iso = sdate('dob') or ''
                doa_iso = sdate('doa') or ''
                doj_iso = sdate('doj') or ''
                dor_iso = sdate('dor') or ''
                last_doa_iso = sdate('last_doa') or ''
                last_doj_iso = sdate('last_doj') or ''
                qtr_eff_iso = sdate('qtr_eff_date') or ''

                if other_exists:
                    DB.execute('''
                        UPDATE SAL_EmployeeOther_Details
                        SET gender = ?,
                            fk_catid = COALESCE(?, fk_catid),
                            fk_religionid = COALESCE(?, fk_religionid),
                            dateofbirth = COALESCE(TRY_CONVERT(datetime, NULLIF(?, ''), 23), dateofbirth),
                            dateofappointment = TRY_CONVERT(datetime, NULLIF(?, ''), 23),
                            dateofjoining = TRY_CONVERT(datetime, NULLIF(?, ''), 23),
                            dateofretirement = TRY_CONVERT(datetime, NULLIF(?, ''), 23),
                            dateoflastappointment = TRY_CONVERT(datetime, NULLIF(?, ''), 23),
                            dateoflastjoining = TRY_CONVERT(datetime, NULLIF(?, ''), 23),
                            OrderNo = ?,
                            fk_quarterid = ?,
                            QuarterEffecDate = TRY_CONVERT(datetime, NULLIF(?, ''), 23),
                            AppointmentTime = ?,
                            NonHau = ?,
                            remarks = ?,
                            fk_updUserID = ?,
                            fk_updDateID = ?
                        WHERE fk_empid = ?
                    ''', [
                        sid('gender', 10), sid('cat_id', 15), sid('rel_id', 15),
                        dob_iso, doa_iso, doj_iso, dor_iso, last_doa_iso, last_doj_iso,
                        sid('orderno', 50), sid('quarter_id', 15), qtr_eff_iso,
                        sid('joining_time', 15), sid('emp_type', 20) or 'H', sid('remarks', 255),
                        user_id, dt_id, emp_id
                    ])
                else:
                    default_rel = sid('rel_id', 15) or DB.fetch_scalar("SELECT TOP 1 pk_religionid FROM Religion_Mst ORDER BY religiontype") or 'KG-1'
                    default_cat = sid('cat_id', 15) or DB.fetch_scalar("SELECT TOP 1 pk_catid FROM SAL_Category_Mst ORDER BY category") or 'VC-7'
                    DB.execute('''
                        INSERT INTO SAL_EmployeeOther_Details (
                            fk_empid, gender, fk_catid, fk_religionid,
                            dateofbirth, dateofappointment, dateofjoining, dateofretirement,
                            dateoflastappointment, dateoflastjoining,
                            OrderNo, fk_quarterid, QuarterEffecDate, AppointmentTime, NonHau, remarks,
                            fk_updUserID, fk_updDateID
                        ) VALUES (
                            ?, ?, ?, ?,
                            ISNULL(TRY_CONVERT(datetime, NULLIF(?, ''), 23), '1980-01-01'),
                            TRY_CONVERT(datetime, NULLIF(?, ''), 23),
                            TRY_CONVERT(datetime, NULLIF(?, ''), 23),
                            TRY_CONVERT(datetime, NULLIF(?, ''), 23),
                            TRY_CONVERT(datetime, NULLIF(?, ''), 23),
                            TRY_CONVERT(datetime, NULLIF(?, ''), 23),
                            ?, ?,
                            TRY_CONVERT(datetime, NULLIF(?, ''), 23),
                            ?, ?, ?,
                            ?, ?
                        )
                    ''', [
                        emp_id, sid('gender', 10), default_cat, default_rel,
                        dob_iso, doa_iso, doj_iso, dor_iso, last_doa_iso, last_doj_iso,
                        sid('orderno', 50), sid('quarter_id', 15), qtr_eff_iso,
                        sid('joining_time', 15), sid('emp_type', 20) or 'H', sid('remarks', 255),
                        user_id, dt_id
                    ])

                # Upsert gpf_employee_details (PF Type, PF/PRAN No, PF Bank, PF Balance)
                gpf_exists = int(DB.fetch_scalar('SELECT COUNT(*) FROM gpf_employee_details WHERE fk_empid = ?', [emp_id]) or 0) > 0
                pf_type_input = sid('pf_type', 1)
                pf_no_input = sid('pf_no', 50)
                pf_bank_input = sid('pf_bank_id', 15)
                pf_bal_input = sval('pf_balance', 20)
                if gpf_exists:
                    DB.execute('''
                        UPDATE gpf_employee_details
                        SET PFType = ?, gpfno = ?, fk_bankid = ?,
                            gpfbal = TRY_CONVERT(numeric(18,2), NULLIF(?, '')),
                            fk_updUserID = ?, fk_updDateID = ?, Dated = GETDATE()
                        WHERE fk_empid = ?
                    ''', [pf_type_input, pf_no_input, pf_bank_input, pf_bal_input, user_id, dt_id, emp_id])
                elif pf_type_input or pf_no_input or pf_bank_input or (pf_bal_input and pf_bal_input != '0'):
                    DB.execute('''
                        INSERT INTO gpf_employee_details (fk_empid, PFType, gpfno, fk_bankid, gpfbal, fk_updUserID, fk_updDateID, Dated)
                        VALUES (?, ?, ?, ?, TRY_CONVERT(numeric(18,2), NULLIF(?, '')), ?, ?, GETDATE())
                    ''', [emp_id, pf_type_input, pf_no_input, pf_bank_input, pf_bal_input, user_id, dt_id])

                # Upsert Medical Allowance Effective Date in SAL_FMAeffective_Trn when provided
                med_eff_iso = sdate('med_eff_date')
                if med_eff_iso:
                    latest_fma = DB.fetch_one(
                        "SELECT TOP 1 pk_FMAID, CONVERT(varchar, EffectiveDate, 23) as eff FROM SAL_FMAeffective_Trn WHERE fk_empid = ? ORDER BY EffectiveDate DESC",
                        [emp_id],
                    )
                    if not latest_fma:
                        DB.execute('''
                            INSERT INTO SAL_FMAeffective_Trn (fk_empid, EffectiveDate, fk_InsUserId, fk_UpdUserId, fk_InsDateId, fk_UpdDateId)
                            VALUES (?, TRY_CONVERT(datetime, ?, 23), ?, ?, ?, ?)
                        ''', [emp_id, med_eff_iso, user_id, user_id, dt_id, dt_id])
                    elif latest_fma.get('eff') != med_eff_iso:
                        DB.execute('''
                            UPDATE SAL_FMAeffective_Trn
                            SET EffectiveDate = TRY_CONVERT(datetime, ?, 23), fk_UpdUserId = ?, fk_UpdDateId = ?
                            WHERE pk_FMAID = ?
                        ''', [med_eff_iso, user_id, dt_id, latest_fma['pk_FMAID']])

                # Upsert GPF Optional Share for active Financial Year only
                gpf_share_raw = sval('gpf_share', 20)
                if gpf_share_raw:
                    try:
                        share_val = float(gpf_share_raw)
                        fin_id = HrmsPayrollModel.get_active_fin_id() or 'CO-19'
                        latest_share = DB.fetch_one(
                            "SELECT TOP 1 pk_Id, SharePerc FROM Employee_GPF_Optional_Share WHERE fk_empid = ? AND fk_finid = ? AND ISNULL(Status, 0) = 1 ORDER BY pk_Id DESC",
                            [emp_id, fin_id],
                        )
                        if latest_share:
                            if float(latest_share.get('SharePerc') or 0) != share_val:
                                DB.execute(
                                    "UPDATE Employee_GPF_Optional_Share SET SharePerc = ?, ChangeDate = GETDATE(), fk_updUserID = ?, fk_updDateID = ? WHERE pk_Id = ?",
                                    [share_val, user_id, dt_id, latest_share['pk_Id']],
                                )
                        elif share_val > 0:
                            DB.execute('''
                                INSERT INTO Employee_GPF_Optional_Share (fk_empid, fk_finid, SharePerc, Status, ChangeDate, InsDate, fk_insUserID, fk_updUserID, fk_insDateID, fk_updDateID)
                                VALUES (?, ?, ?, 1, GETDATE(), GETDATE(), ?, ?, ?, ?)
                            ''', [emp_id, fin_id, share_val, user_id, user_id, dt_id, dt_id])
                    except ValueError:
                        pass

                # Save Salary Heads (Earnings/Deductions)
                try:
                    def upsert_head(head_id, amount_str, effect_str, is_manual):
                        eff_iso = safe_date_iso(effect_str) or ''
                        amt_val = safe_float(amount_str, 0.0)
                        exists_hd = int(DB.fetch_scalar('SELECT COUNT(*) FROM SAL_EmployeeHead_Details WHERE fk_empid = ? AND fk_headid = ?', [emp_id, head_id]) or 0) > 0
                        if exists_hd:
                            DB.execute('''
                                UPDATE SAL_EmployeeHead_Details
                                SET amount = ?,
                                    effectdate = COALESCE(TRY_CONVERT(datetime, NULLIF(?, ''), 23), effectdate),
                                    ismanual = ?,
                                    fk_updUserID = ?,
                                    fk_updDateID = ?
                                WHERE fk_empid = ? AND fk_headid = ?
                            ''', [amt_val, eff_iso, 1 if is_manual else 0, user_id, dt_id, emp_id, head_id])
                        else:
                            if amt_val == 0.0 and not eff_iso and not is_manual:
                                return
                            DB.execute('''
                                INSERT INTO SAL_EmployeeHead_Details (fk_empid, fk_headid, amount, effectdate, ismanual, fk_updUserID, fk_updDateID)
                                VALUES (?, ?, ?, ISNULL(TRY_CONVERT(datetime, NULLIF(?, ''), 23), GETDATE()), ?, ?, ?)
                            ''', [emp_id, head_id, amt_val, eff_iso, 1 if is_manual else 0, user_id, dt_id])

                    for hid in request.form.getlist('earn_head_id'):
                        hid = (hid or '').strip()
                        if not hid or not hid.isdigit():
                            continue
                        amt = (request.form.get(f'earn_amount_{hid}') or '').strip()
                        eff = (request.form.get(f'earn_effect_{hid}') or '').strip()
                        man = request.form.get(f'earn_manual_{hid}') is not None
                        if amt or eff or man:
                            upsert_head(int(hid), amt, eff, man)

                    managed_ded_ids = {
                        int(r['pk_headid'])
                        for r in DB.fetch_all("SELECT pk_headid FROM SAL_Head_Mst WHERE headtype = 'D' AND LTRIM(RTRIM(ISNULL(deductiontype, ''))) IN ('A', 'L', 'I')")
                    }
                    for hid in request.form.getlist('ded_head_id'):
                        hid = (hid or '').strip()
                        if not hid or not hid.isdigit():
                            continue
                        if int(hid) in managed_ded_ids:
                            continue
                        amt = (request.form.get(f'ded_amount_{hid}') or '').strip()
                        eff = (request.form.get(f'ded_effect_{hid}') or '').strip()
                        man = request.form.get(f'ded_manual_{hid}') is not None
                        if amt or eff or man:
                            upsert_head(int(hid), amt, eff, man)
                except Exception:
                    pass

                flash('Record Saved Successfully !' if is_new else 'Record Updated Successfully !', 'success')
            except Exception as e:
                flash(f'Error: {str(e)}', 'danger')

            return redirect(url_for(endpoint_name, edit_id=emp_id, show_heads='1'))

    filters = {
        'empcode': safe_str(request.args.get('s_emp_code') or request.form.get('s_emp_code'), 40),
        'manual_empcode': safe_str(request.args.get('s_manual_emp_code') or request.form.get('s_manual_emp_code'), 40),
        'empname': safe_str(request.args.get('s_emp_name') or request.form.get('s_emp_name'), 80),
        'dept_id': safe_str(request.args.get('s_dept_id') or request.form.get('s_dept_id'), 20),
        'desg_id': safe_str(request.args.get('s_desg_id') or request.form.get('s_desg_id'), 20),
        'ctrl_id': safe_str(request.args.get('s_ctrl_id') or request.form.get('s_ctrl_id'), 20),
        'loc_id': safe_str(request.args.get('s_loc_id') or request.form.get('s_loc_id'), 20),
        'ddo_id': safe_str(request.args.get('s_ddo_id') or request.form.get('s_ddo_id'), 20),
        'nature_id': safe_str(request.args.get('s_nature_id') or request.form.get('s_nature_id'), 20),
        'section_id': safe_str(request.args.get('s_section_id') or request.form.get('s_section_id'), 20),
        'fund_id': safe_str(request.args.get('s_fund_id') or request.form.get('s_fund_id'), 20),
        'city_id': safe_str(request.args.get('s_city_id') or request.form.get('s_city_id'), 20),
        'scheme_group': safe_str(request.args.get('s_scheme_group') or request.form.get('s_scheme_group'), 20),
        'status': safe_str(request.args.get('s_status') or request.form.get('s_status') or 'A', 5) or 'A',
        'scheme_id': safe_str(request.args.get('s_scheme_id') or request.form.get('s_scheme_id'), 20),
        'sort_by': safe_str(request.args.get('s_sort_by') or request.form.get('s_sort_by') or 'manualempcode', 30) or 'manualempcode',
        'med_type': safe_str(request.args.get('s_med_type') or request.form.get('s_med_type'), 5),
    }

    # Live parity: scope Employee Master grid on initial load to user's own Controlling Office/DDO (employee users like HAU03270 -> KV-3/VC-23)
    # or active location DDO (non-employee station users like pay_cobsh at VC-3 -> ES-2/VC-32)
    from app.security import is_portal_admin
    has_explicit_search = any(
        (request.args.get(k) or request.form.get(k))
        for k in ('s_emp_code', 's_manual_emp_code', 's_emp_name', 's_ctrl_id', 's_loc_id', 's_ddo_id', 's_dept_id', 's_desg_id', 's_fund_id', 's_scheme_id')
    )
    if not is_portal_admin(user_id) and not has_explicit_search and not retired_only:
        emp_sess_id = safe_str(session.get('emp_id'), 20)
        if emp_sess_id:
            u_emp = DB.fetch_one(
                "SELECT fk_controllingid, fk_ddoid FROM SAL_Employee_Mst WHERE pk_empid = ?",
                [emp_sess_id],
            )
            if u_emp and u_emp.get('fk_ddoid'):
                filters['ddo_id'] = str(u_emp['fk_ddoid']).strip()
                if u_emp.get('fk_controllingid'):
                    filters['ctrl_id'] = str(u_emp['fk_controllingid']).strip()
        elif loc_id:
            central_locs = {'VC-7', 'VC-52', 'VC-55', 'VC-58', 'VC-4'}  # VC Office, Comptroller, Registrar, HRM, Paycell
            if str(loc_id) not in central_locs:
                user_loc_cnt = DB.fetch_scalar(
                    "SELECT COUNT(DISTINCT fk_locid) FROM UM_UserModuleDetails WHERE fk_userId = ? AND fk_moduleId IN (13, 72)",
                    [str(user_id)],
                ) or 0
                if int(user_loc_cnt) <= 1:
                    loc_ddo = DB.fetch_one(
                        """SELECT TOP 1 D.pk_ddoid, D.fk_Controllid
                           FROM DDO_Loc_Mapping M INNER JOIN DDO_Mst D ON M.fk_ddoid = D.pk_ddoid
                           WHERE M.fk_locid = ?""",
                        [str(loc_id)],
                    )
                    if loc_ddo:
                        filters['ddo_id'] = str(loc_ddo['pk_ddoid']).strip()
                        if loc_ddo.get('fk_Controllid'):
                            filters['ctrl_id'] = str(loc_ddo['fk_Controllid']).strip()
                    else:
                        filters['loc_id'] = str(loc_id)

    page = safe_int(request.args.get('page'), 1, 1, 100000)
    edit_id = safe_str(request.args.get('edit_id'), 30)

    total = to_int(EmployeeModel.count_employees_detailed(filters, retired_only=retired_only) or 0)
    total_pages = max(1, (total + 9) // 10)
    if page > total_pages:
        page = total_pages
    pagination = {
        'page': page,
        'per_page': 10,
        'total': total,
        'total_pages': total_pages,
        'has_prev': page > 1,
        'has_next': page < total_pages,
    }
    page_range = get_pagination_range(page, total_pages)
    sql_limit = f"OFFSET {(page-1)*10} ROWS FETCH NEXT 10 ROWS ONLY"

    employees = EmployeeModel.search_employees_detailed(filters, sql_limit, retired_only=retired_only)
    lookups = EmployeeModel.get_full_lookups()
    curr_month, curr_year = EmployeeModel.get_current_month_year()
    next_empcode = EmployeeModel.get_next_empcode()

    edit_data = None
    earning_heads = []
    deduction_heads = []
    total_earnings = 0.0
    total_deductions = 0.0
    net_pay = 0.0
    income_tax = 0.0

    if edit_id:
        edit_data = EmployeeModel.get_employee_full_details(edit_id)
        if edit_data:
            show_heads = True
            earning_heads, deduction_heads, total_earnings, total_deductions, income_tax, net_pay = (
                EmployeeModel.get_employee_salary_heads(edit_id, edit_data)
            )
    elif show_heads:
        earning_heads, deduction_heads, total_earnings, total_deductions, income_tax, net_pay = (
            EmployeeModel.get_employee_salary_heads(None, None)
        )

    # Auto-fill search panel display fields from exact code search or selected edit_data
    auto_emp = None
    if edit_data:
        auto_emp = edit_data
    elif (filters['empcode'] or filters['manual_empcode']) and len(employees) == 1:
        auto_emp = EmployeeModel.get_employee_full_details(employees[0]['id'])

    if auto_emp:
        auto_map = (
            ('empcode', auto_emp.get('empcode')),
            ('manual_empcode', auto_emp.get('manualempcode')),
            ('empname', auto_emp.get('empname')),
            ('ctrl_id', auto_emp.get('fk_controllingid')),
            ('loc_id', auto_emp.get('fk_locid')),
            ('ddo_id', auto_emp.get('fk_ddoid')),
            ('desg_id', auto_emp.get('fk_desgid')),
            ('dept_id', auto_emp.get('fk_deptid')),
            ('nature_id', auto_emp.get('fk_natureid')),
            ('section_id', auto_emp.get('fk_sectionid')),
            ('fund_id', auto_emp.get('fk_fundid')),
            ('city_id', auto_emp.get('fk_cityid')),
            ('scheme_group', auto_emp.get('scheme_group_id') or auto_emp.get('fk_SubGroupId')),
            ('scheme_id', auto_emp.get('scheme_code_id') or auto_emp.get('fk_anc')),
            ('med_type', auto_emp.get('typeofallowance')),
        )
        for fk, fval in auto_map:
            if not filters.get(fk) and fval is not None and str(fval).strip() != '':
                filters[fk] = str(fval).strip()

    # Pre-filter search cascading dropdowns (fall back to full lookup lists when parent is unselected so dropdowns are always populated)
    search_ddos = (HrmsPayrollModel.get_ddos_by_controlling(filters['ctrl_id']) if filters['ctrl_id'] else []) or lookups['ddos']
    search_locs = (HrmsPayrollModel.get_locations_by_office(filters['ctrl_id'], filters['ddo_id']) if (filters['ctrl_id'] or filters['ddo_id']) else []) or lookups['locations']
    search_depts = (HrmsPayrollModel.get_depts_by_ddo(filters['ddo_id']) if filters['ddo_id'] else []) or lookups['departments']
    search_secs = (HrmsPayrollModel.get_sections_by_dept(filters['dept_id']) if filters['dept_id'] else []) or lookups['sections']
    search_sgroups = (HrmsPayrollModel.get_scheme_groups_by_fund(filters['fund_id']) if filters['fund_id'] else []) or lookups['scheme_groups']
    search_scodes = (HrmsPayrollModel.get_scheme_codes(filters['fund_id'], filters['scheme_group']) if (filters['fund_id'] or filters['scheme_group']) else []) or lookups['schemes']

    filter_query_args = _collect_filter_args(request.args)

    ctx = {
        'employees': employees,
        'lookups': lookups,
        'edit_data': edit_data,
        'perm': perm,
        'pagination': pagination,
        'page_range': page_range,
        'filters': filters,
        'filter_query_args': filter_query_args,
        'earning_heads': earning_heads,
        'deduction_heads': deduction_heads,
        'total_earnings': total_earnings,
        'total_deductions': total_deductions,
        'income_tax': income_tax,
        'net_pay': net_pay,
        'curr_month': curr_month,
        'curr_year': curr_year,
        'next_empcode': next_empcode,
        'edit_id': edit_id,
        'show_heads': show_heads,
        'form_endpoint': endpoint_name,
        'is_retired_mode': retired_only,
        'page_heading': 'Retired Employee Master' if retired_only else 'Employee Master',
        'search_ddos': search_ddos,
        'search_locs': search_locs,
        'search_depts': search_depts,
        'search_secs': search_secs,
        'search_sgroups': search_sgroups,
        'search_scodes': search_scodes,
    }
    if extra_ctx:
        ctx.update(extra_ctx)
    return render_template('establishment/employee_master.html', **ctx)


@establishment_bp.route('/employee_master', methods=['GET', 'POST'])
@permission_required('Employee Master')
def employee_master():
    return _handle_employee_master(endpoint_name='establishment.employee_master')


@establishment_bp.route('/designation_spec')
@permission_required('Designation Specialization Master')
def designation_spec_master():
    cfg = {'title': 'Designation Specialization', 'table': 'SMS_BranchMst', 'pk': 'Pk_BranchId', 'name': 'Branchname'}
    # Reusing generic logic for specific branch table
    page = safe_int(request.args.get('page'), 1, 1, 100000)
    pagination, sql_limit = get_pagination(cfg['table'], page, order_by=f"ORDER BY {cfg['name']}")
    data = DB.fetch_all(f"SELECT * FROM {cfg['table']} {sql_limit}")
    return render_template('establishment/designation_spec_master.html', data=data, pagination=pagination)

def _handle_employee_master_scheme_wise(endpoint_name='establishment.employee_master_scheme_wise', extra_ctx=None, perm_override=None):
    from app.models.hrms import EmployeeModel
    from app.models.hrms_payroll import HrmsPayrollModel
    from app.security import date_id_15, next_prefixed_id, safe_date_iso, safe_float, safe_int, safe_str
    from app.utils import get_pagination_range

    user_id = session['user_id']
    loc_id = session.get('selected_loc')
    perm = perm_override if perm_override is not None else NavModel.check_permission(user_id, loc_id, 'Employee Master Scheme Wise')

    def get_action():
        vals = [(v or '').strip().upper() for v in request.form.getlist('action')]
        vals = [v for v in vals if v]
        return vals[-1] if vals else ''

    def sval(name, max_len=255):
        return safe_str(request.form.get(name), max_len)

    def sid(name, max_len=50):
        v = safe_str(request.form.get(name), max_len)
        return v or None

    def sbit(name):
        v = (request.form.get(name) or '').strip().lower()
        return 1 if v in ('1', 'on', 'true', 'yes', 'y') else 0

    def sdate(name):
        return safe_date_iso(request.form.get(name))

    def _collect_filter_args(source):
        keys = (
            's_emp_code', 's_manual_emp_code', 's_emp_name', 's_ctrl_id', 's_loc_id',
            's_ddo_id', 's_desg_id', 's_dept_id', 's_nature_id', 's_section_id',
            's_fund_id', 's_city_id', 's_scheme_group', 's_status', 's_scheme_id',
            's_sort_by', 's_med_type',
        )
        args = {}
        for k in keys:
            v = safe_str(source.get(k), 60)
            if v:
                args[k] = v
        return args

    show_heads = str(request.args.get('show_heads') or '').strip() == '1'

    if request.method == 'POST':
        action = get_action()

        if action == 'RESET':
            return redirect(url_for(endpoint_name))

        if action in ('SEARCH', 'VIEW'):
            args = _collect_filter_args(request.form)
            args['page'] = 1
            return redirect(url_for(endpoint_name, **args))

        if action == 'DELETE':
            if not perm.get('AllowDelete'):
                flash('You do not have permission to delete.', 'danger')
                return redirect(url_for(endpoint_name))
            del_id = sval('del_emp_id', 30)
            del_anc = sval('del_scheme_anc', 20)
            ok, msg = EmployeeModel.delete_employee_scheme(del_id, del_anc)
            flash(msg, 'success' if ok else 'danger')
            args = _collect_filter_args(request.form)
            return redirect(url_for(endpoint_name, **args))

        if action == 'HEADS':
            emp_id = sval('edit_id', 30)
            chosen_anc = sval('head_scheme_code_id', 20) or sval('scheme_anc', 20) or sval('scheme_id', 20)
            args = _collect_filter_args(request.form)
            if emp_id:
                args['edit_id'] = emp_id
            if chosen_anc:
                args['scheme_anc'] = chosen_anc
            args['show_heads'] = '1'
            return redirect(url_for(endpoint_name, **args) + '#heads_section')

        if action in ('SAVE', 'UPDATE'):
            emp_id = sval('edit_id', 30)
            is_new = not emp_id

            if is_new and action == 'UPDATE':
                flash('Please select an employee to update.', 'danger')
                return redirect(url_for(endpoint_name))

            if is_new and not perm.get('AllowAdd'):
                flash('You do not have permission to add.', 'danger')
                return redirect(url_for(endpoint_name))

            if (not is_new) and not perm.get('AllowUpdate'):
                flash('You do not have permission to update.', 'danger')
                return redirect(url_for(endpoint_name, edit_id=emp_id))

            empname_val = sval('empname', 250)
            if not empname_val:
                flash('Employee Name is required.', 'danger')
                return redirect(url_for(endpoint_name, edit_id=emp_id) if emp_id else url_for(endpoint_name))

            dt_id = date_id_15()
            scheme1_raw = sid('scheme_id', 20)
            scheme1_int = safe_int(scheme1_raw, 0, 1) if (scheme1_raw and scheme1_raw.isdigit()) else None
            scheme2_raw = sid('scheme_id_2', 20)
            scheme2_int = safe_int(scheme2_raw, 0, 1) if (scheme2_raw and scheme2_raw.isdigit()) else None
            head_anc_raw = sid('head_scheme_code_id', 20) or sid('scheme_anc', 20)
            head_anc_int = safe_int(head_anc_raw, 0, 1) if (head_anc_raw and head_anc_raw.isdigit()) else None

            if scheme1_int and scheme2_int and scheme1_int == scheme2_int:
                flash('First Sub Scheme and Second Sub Scheme cannot be identical.', 'danger')
                return redirect(url_for(endpoint_name, edit_id=emp_id, scheme_anc=head_anc_int or scheme1_int) if emp_id else url_for(endpoint_name))

            try:
                if is_new:
                    empcode = sval('empcode', 25) or EmployeeModel.get_next_empcode()
                    ddo_req = sid('actual_ddo_id', 15)
                    loc_req = sid('actual_loc_id', 15)
                    city_req = sid('posting_city_id', 15)
                    dept_req = sid('actual_dept_id', 15)
                    desg_req = sid('post_desg_id', 15) or sid('working_desg_id', 15)
                    nat_req = sid('nature_id', 15)
                    grd_req = sid('grade_id', 15)
                    fnd_req = sid('fund_id', 15)
                    sal_type_req = safe_int(request.form.get('sal_type_id'), 0, 1, 99)

                    missing = [lbl for lbl, val in (
                        ('Actual DDO', ddo_req), ('Actual Location', loc_req), ('Posting Station', city_req),
                        ('Actual Department', dept_req), ('Post', desg_req), ('Nature Type', nat_req),
                        ('Grade', grd_req), ('First Fund Type', fnd_req), ('First Sub Scheme', scheme1_int),
                        ('Salary Type', sal_type_req or None),
                    ) if not val]
                    if missing:
                        flash('Required fields missing: ' + ', '.join(missing) + '.', 'danger')
                        return redirect(url_for(endpoint_name))

                    dup = DB.fetch_scalar("SELECT COUNT(*) FROM SAL_Employee_Mst WHERE empcode = ?", [empcode]) or 0
                    if dup:
                        empcode = EmployeeModel.get_next_empcode()

                    emp_id = next_prefixed_id('SAL_Employee_Mst', 'pk_empid', 'CO-')
                    new_empid_num = to_int(DB.fetch_scalar('SELECT ISNULL(MAX(empid), 0) FROM SAL_Employee_Mst') or 0) + 1
                    DB.execute('''
                        INSERT INTO SAL_Employee_Mst (
                            pk_empid, empid, empcode, empname,
                            fk_ddoid, fk_locid, fk_cityid, fk_deptid, fk_desgid,
                            fk_natureid, fk_gradeid, fk_fundid, fk_anc, fk_saltypeid,
                            paymode, curbasic, gradepay, nextincamount,
                            employeeleftstatus, leftreason,
                            proftax_app, transferstatus, stopsalary, stoppf, suspended, ishandicap, ondeputation,
                            fk_insUserID, fk_updUserID, fk_insDateID, fk_updDateID, lastupdateddate
                        ) VALUES (
                            ?, ?, ?, ?,
                            ?, ?, ?, ?, ?,
                            ?, ?, ?, ?, ?,
                            ?, ?, ?, ?,
                            'N', 'N',
                            0, 0, 0, 0, 0, 0, 0,
                            ?, ?, ?, ?, GETDATE()
                        )
                    ''', [
                        emp_id, new_empid_num, empcode, empname_val,
                        ddo_req, loc_req, city_req, dept_req, desg_req,
                        nat_req, grd_req, fnd_req, scheme1_int, sal_type_req,
                        sid('paymode', 1) or 'B',
                        safe_float(request.form.get('basic'), 0.0, 0.0),
                        safe_float(request.form.get('gradepay'), 0.0, 0.0),
                        safe_float(request.form.get('inc_percentage'), 3.0, 0.0),
                        user_id, user_id, dt_id, dt_id,
                    ])

                existing_emp = DB.fetch_one("SELECT fk_anc, fk_anc_child, curbasic FROM SAL_Employee_Mst WHERE pk_empid = ?", [emp_id]) or {}
                eff_primary_anc = scheme1_int or existing_emp.get('fk_anc')
                active_head_anc = head_anc_int or eff_primary_anc
                is_editing_secondary = bool(
                    (not is_new) and active_head_anc and eff_primary_anc and int(active_head_anc) != int(eff_primary_anc)
                )

                # Resolve fund2/group2 cleanly (allow clearing if second sub scheme is cleared)
                fund2_val = sid('fund_id_2', 15) if scheme2_int else None
                group2_val = sid('scheme_group_id_2', 15) if scheme2_int else None

                sal_type_val = sid('sal_type_id', 10)
                sal_type_int = safe_int(sal_type_val, 0, 1, 99) if (sal_type_val and sal_type_val.isdigit()) else None
                asso_raw = sid('asso_id', 10)
                asso_int = safe_int(asso_raw, 0, 1) if (asso_raw and asso_raw.isdigit()) else None
                salut_raw = sid('salutation_id', 10)
                salut_int = safe_int(salut_raw, 0, 1) if (salut_raw and salut_raw.isdigit()) else None
                spec_raw = sid('spec_id', 10)
                spec_int = safe_int(spec_raw, 0, 1) if (spec_raw and spec_raw.isdigit()) else None
                pspec_raw = sid('posted_spec_id', 10)
                pspec_int = safe_int(pspec_raw, 0, 1) if (pspec_raw and pspec_raw.isdigit()) else None

                # Do NOT clobber primary curbasic in SAL_Employee_Mst when editing Scheme 2's partial Basic!
                mst_basic_str = '' if is_editing_secondary else sval('basic', 20)

                DB.execute('''
                    UPDATE SAL_Employee_Mst
                    SET manualempcode = ?,
                        fK_Salutation_ID = ?,
                        empname = ?,
                        fathername = ?,
                        idcard = ?,
                        panno = ?,
                        ecrno = TRY_CONVERT(numeric(18,0), NULLIF(?, '')),
                        AadhaarNo = ?,
                        ecrpageno = TRY_CONVERT(numeric(18,0), NULLIF(?, '')),
                        LibraryCardNo = ?,
                        remarks = ?,
                        martialstatus = ?,
                        paymode = COALESCE(?, paymode),
                        bankaccountno = ?,
                        fk_bankid = ?,
                        fk_controllingid = ?,
                        fk_postedcontrollingid = ?,
                        fk_ddoid = COALESCE(?, fk_ddoid),
                        postingddo = ?,
                        fk_locid = COALESCE(?, fk_locid),
                        postinglocation = ?,
                        fk_deptid = COALESCE(?, fk_deptid),
                        fk_Pdeptid = ?,
                        fk_sectionid = ?,
                        fk_postedsectionid = ?,
                        fk_disid = ?,
                        fk_natureid = COALESCE(?, fk_natureid),
                        fk_fundid = COALESCE(?, fk_fundid),
                        fk_SubGroupId = ?,
                        fk_anc = COALESCE(?, fk_anc),
                        fk_cfundid = ?,
                        fk_cSubGroupId = ?,
                        fk_anc_child = ?,
                        leftdate = TRY_CONVERT(datetime, NULLIF(?, ''), 23),
                        employeeleftstatus = COALESCE(?, employeeleftstatus),
                        leftreason = COALESCE(?, leftreason),
                        leftremarks = ?,
                        reportingto = ?,
                        incdate = TRY_CONVERT(datetime, NULLIF(?, ''), 23),
                        pfileno = ?,
                        mbfno = ?,
                        fromddo = ?,
                        pgteachercode = ?,
                        sipremno = ?,
                        fK_Asso_ID = ?,
                        addcharge = ?,
                        typeofallowance = ?,
                        stopsalary = ?,
                        StopSalEffecDate = TRY_CONVERT(datetime, NULLIF(?, ''), 23),
                        ishandicap = ?,
                        stoppf = ?,
                        stopattendance = ?,
                        hrahrdnotapplicable = ?,
                        isgazetted = ?,
                        ondeputation = ?,
                        workdetails = ?,
                        fk_saltypeid = COALESCE(?, fk_saltypeid),
                        fk_cityid = COALESCE(?, fk_cityid),
                        fk_desgid = COALESCE(?, fk_desgid),
                        fk_pdesgid = ?,
                        fK_DesignspecId = ?,
                        fK_PDesignspecId = ?,
                        fk_gradeid = COALESCE(?, fk_gradeid),
                        fk_cgradeid = ?,
                        level_type = ?,
                        level_name = ?,
                        cell_number = ?,
                        gradepay = COALESCE(TRY_CONVERT(numeric(18,2), NULLIF(?, '')), gradepay),
                        cgradepay = TRY_CONVERT(numeric(18,2), NULLIF(?, '')),
                        curbasic = COALESCE(TRY_CONVERT(numeric(18,2), NULLIF(?, '')), curbasic),
                        nextincamount = COALESCE(TRY_CONVERT(numeric(18,2), NULLIF(?, '')), nextincamount),
                        cspecialpay = TRY_CONVERT(numeric(18,2), NULLIF(?, '')),
                        cuca = TRY_CONVERT(numeric(18,2), NULLIF(?, '')),
                        cspecialallowance = TRY_CONVERT(numeric(18,2), NULLIF(?, '')),
                        PhdAllowance = TRY_CONVERT(numeric(18,2), NULLIF(?, '')),
                        email = ?,
                        fk_updUserID = ?,
                        fk_updDateID = ?,
                        lastupdateddate = GETDATE()
                    WHERE pk_empid = ?
                ''', [
                    sid('manualcode', 50), salut_int, empname_val, sid('fathername', 255), sid('idcard', 255),
                    sid('panno', 25), sval('ecrno', 30), sid('aadhaarno', 50), sval('ecrpageno', 30), sid('libcardno', 20),
                    sid('remarks', 255), sid('marital_id', 50),
                    sid('paymode', 1), sid('accno', 50), sid('bank_id', 15),
                    sid('actual_ctrl_id', 15), sid('posted_ctrl_id', 15), sid('actual_ddo_id', 15), sid('posted_ddo_id', 15),
                    sid('actual_loc_id', 15), sid('posted_loc_id', 15), sid('actual_dept_id', 15), sid('posted_dept_id', 15),
                    sid('section_id', 15), sid('posted_section_id', 15),
                    sid('discipline_id', 15), sid('nature_id', 15),
                    sid('fund_id', 15), sid('scheme_group_id', 15), scheme1_int,
                    fund2_val, group2_val, scheme2_int,
                    sdate('left_date') or '', sid('left_status', 1), sid('left_reason', 1), sid('left_remarks', 255), sid('reporting_to', 15),
                    sdate('inc_date') or '', sid('pf_no', 100), sid('welfare_no', 50), sid('from_ddo', 100), sid('pg_teacher_code', 20),
                    sid('si_prem_no', 20), asso_int, sid('add_charge', 255), sid('medical_allowance_type', 1),
                    sbit('stop_salary'), sdate('stop_sal_date') or '', sbit('is_handicap'), sbit('stop_gpf'), sbit('stop_attendance'),
                    sbit('hra_not_app'), sbit('is_gazetted'), sbit('on_deputation'), sid('work_details', 255),
                    sal_type_int, sid('posting_city_id', 15), sid('post_desg_id', 15), sid('working_desg_id', 30),
                    spec_int, pspec_int, sid('grade_id', 15), sid('current_grade_id', 15),
                    sid('level_type', 50) if sval('level_type', 50) not in ('', '0') else None,
                    sid('level_name', 50), sid('cell_number', 50),
                    sval('gradepay', 20), sval('cgradepay', 20), mst_basic_str,
                    sval('inc_percentage', 20), sval('cspecialpay', 20), sval('cuca', 20), sval('cspecialallowance', 20), sval('phd_allowance', 20),
                    sid('email', 100), user_id, dt_id, emp_id
                ])

                other_exists = int(DB.fetch_scalar('SELECT COUNT(*) FROM SAL_EmployeeOther_Details WHERE fk_empid = ?', [emp_id]) or 0) > 0
                dob_iso = sdate('dob') or ''
                doa_iso = sdate('doa') or ''
                doj_iso = sdate('doj') or ''
                dor_iso = sdate('dor') or ''
                last_doa_iso = sdate('last_doa') or ''
                last_doj_iso = sdate('last_doj') or ''
                qtr_eff_iso = sdate('qtr_eff_date') or ''

                if other_exists:
                    DB.execute('''
                        UPDATE SAL_EmployeeOther_Details
                        SET gender = ?,
                            fk_catid = COALESCE(?, fk_catid),
                            fk_religionid = COALESCE(?, fk_religionid),
                            dateofbirth = COALESCE(TRY_CONVERT(datetime, NULLIF(?, ''), 23), dateofbirth),
                            dateofappointment = TRY_CONVERT(datetime, NULLIF(?, ''), 23),
                            dateofjoining = TRY_CONVERT(datetime, NULLIF(?, ''), 23),
                            dateofretirement = TRY_CONVERT(datetime, NULLIF(?, ''), 23),
                            dateoflastappointment = TRY_CONVERT(datetime, NULLIF(?, ''), 23),
                            dateoflastjoining = TRY_CONVERT(datetime, NULLIF(?, ''), 23),
                            OrderNo = ?,
                            fk_quarterid = ?,
                            QuarterEffecDate = TRY_CONVERT(datetime, NULLIF(?, ''), 23),
                            AppointmentTime = ?,
                            NonHau = ?,
                            remarks = ?,
                            fk_updUserID = ?,
                            fk_updDateID = ?
                        WHERE fk_empid = ?
                    ''', [
                        sid('gender', 10), sid('cat_id', 15), sid('rel_id', 15),
                        dob_iso, doa_iso, doj_iso, dor_iso, last_doa_iso, last_doj_iso,
                        sid('orderno', 50), sid('quarter_id', 15), qtr_eff_iso,
                        sid('joining_time', 15), sid('emp_type', 20) or 'H', sid('remarks', 255),
                        user_id, dt_id, emp_id
                    ])
                else:
                    default_rel = sid('rel_id', 15) or DB.fetch_scalar("SELECT TOP 1 pk_religionid FROM Religion_Mst ORDER BY religiontype") or 'KG-1'
                    default_cat = sid('cat_id', 15) or DB.fetch_scalar("SELECT TOP 1 pk_catid FROM SAL_Category_Mst ORDER BY category") or 'VC-7'
                    DB.execute('''
                        INSERT INTO SAL_EmployeeOther_Details (
                            fk_empid, gender, fk_catid, fk_religionid,
                            dateofbirth, dateofappointment, dateofjoining, dateofretirement,
                            dateoflastappointment, dateoflastjoining,
                            OrderNo, fk_quarterid, QuarterEffecDate, AppointmentTime, NonHau, remarks,
                            fk_updUserID, fk_updDateID
                        ) VALUES (
                            ?, ?, ?, ?,
                            ISNULL(TRY_CONVERT(datetime, NULLIF(?, ''), 23), '1980-01-01'),
                            TRY_CONVERT(datetime, NULLIF(?, ''), 23),
                            TRY_CONVERT(datetime, NULLIF(?, ''), 23),
                            TRY_CONVERT(datetime, NULLIF(?, ''), 23),
                            TRY_CONVERT(datetime, NULLIF(?, ''), 23),
                            TRY_CONVERT(datetime, NULLIF(?, ''), 23),
                            ?, ?,
                            TRY_CONVERT(datetime, NULLIF(?, ''), 23),
                            ?, ?, ?,
                            ?, ?
                        )
                    ''', [
                        emp_id, sid('gender', 10), default_cat, default_rel,
                        dob_iso, doa_iso, doj_iso, dor_iso, last_doa_iso, last_doj_iso,
                        sid('orderno', 50), sid('quarter_id', 15), qtr_eff_iso,
                        sid('joining_time', 15), sid('emp_type', 20) or 'H', sid('remarks', 255),
                        user_id, dt_id
                    ])

                # Upsert gpf_employee_details
                gpf_exists = int(DB.fetch_scalar('SELECT COUNT(*) FROM gpf_employee_details WHERE fk_empid = ?', [emp_id]) or 0) > 0
                pf_type_input = sid('pf_type', 1)
                pf_no_input = sid('pf_no', 50)
                pf_bank_input = sid('pf_bank_id', 15)
                pf_bal_input = sval('pf_balance', 20)
                if gpf_exists:
                    DB.execute('''
                        UPDATE gpf_employee_details
                        SET PFType = ?, gpfno = ?, fk_bankid = ?,
                            gpfbal = TRY_CONVERT(numeric(18,2), NULLIF(?, '')),
                            fk_updUserID = ?, fk_updDateID = ?, Dated = GETDATE()
                        WHERE fk_empid = ?
                    ''', [pf_type_input, pf_no_input, pf_bank_input, pf_bal_input, user_id, dt_id, emp_id])
                elif pf_type_input or pf_no_input or pf_bank_input or (pf_bal_input and pf_bal_input != '0'):
                    DB.execute('''
                        INSERT INTO gpf_employee_details (fk_empid, PFType, gpfno, fk_bankid, gpfbal, fk_updUserID, fk_updDateID, Dated)
                        VALUES (?, ?, ?, ?, TRY_CONVERT(numeric(18,2), NULLIF(?, '')), ?, ?, GETDATE())
                    ''', [emp_id, pf_type_input, pf_no_input, pf_bank_input, pf_bal_input, user_id, dt_id])

                # Upsert Medical Allowance Effective Date in SAL_FMAeffective_Trn
                med_eff_iso = sdate('med_eff_date')
                if med_eff_iso:
                    latest_fma = DB.fetch_one(
                        "SELECT TOP 1 pk_FMAID, CONVERT(varchar, EffectiveDate, 23) as eff FROM SAL_FMAeffective_Trn WHERE fk_empid = ? ORDER BY EffectiveDate DESC",
                        [emp_id],
                    )
                    if not latest_fma:
                        DB.execute('''
                            INSERT INTO SAL_FMAeffective_Trn (fk_empid, EffectiveDate, fk_InsUserId, fk_UpdUserId, fk_InsDateId, fk_UpdDateId)
                            VALUES (?, TRY_CONVERT(datetime, ?, 23), ?, ?, ?, ?)
                        ''', [emp_id, med_eff_iso, user_id, user_id, dt_id, dt_id])
                    elif latest_fma.get('eff') != med_eff_iso:
                        DB.execute('''
                            UPDATE SAL_FMAeffective_Trn
                            SET EffectiveDate = TRY_CONVERT(datetime, ?, 23), fk_UpdUserId = ?, fk_UpdDateId = ?
                            WHERE pk_FMAID = ?
                        ''', [med_eff_iso, user_id, dt_id, latest_fma['pk_FMAID']])

                # Upsert Scheme-Scoped Salary Heads strictly keyed by (fk_empid, fk_headid, fk_anc)
                if active_head_anc:
                    def upsert_scheme_head(head_id, amount_str, effect_str, is_manual):
                        eff_iso = safe_date_iso(effect_str) or ''
                        amt_val = safe_float(amount_str, 0.0)
                        existing_row = DB.fetch_one(
                            'SELECT TOP 1 Pk_EmpHeadId FROM SAL_EmployeeHead_Details WHERE fk_empid = ? AND fk_headid = ? AND fk_anc = ? ORDER BY Pk_EmpHeadId DESC',
                            [emp_id, head_id, active_head_anc],
                        )
                        if existing_row:
                            DB.execute('''
                                UPDATE SAL_EmployeeHead_Details
                                SET amount = ?,
                                    effectdate = COALESCE(TRY_CONVERT(datetime, NULLIF(?, ''), 23), effectdate),
                                    ismanual = ?,
                                    fk_updUserID = ?,
                                    fk_updDateID = ?
                                WHERE Pk_EmpHeadId = ?
                            ''', [amt_val, eff_iso, 1 if is_manual else 0, user_id, dt_id, existing_row['Pk_EmpHeadId']])
                        else:
                            if amt_val == 0.0 and not eff_iso and not is_manual:
                                return
                            DB.execute('''
                                INSERT INTO SAL_EmployeeHead_Details (fk_empid, fk_headid, amount, effectdate, ismanual, fk_updUserID, fk_updDateID, fk_anc)
                                VALUES (?, ?, ?, ISNULL(TRY_CONVERT(datetime, NULLIF(?, ''), 23), GETDATE()), ?, ?, ?, ?)
                            ''', [emp_id, head_id, amt_val, eff_iso, 1 if is_manual else 0, user_id, dt_id, active_head_anc])

                    for hid in request.form.getlist('earn_head_id'):
                        hid = (hid or '').strip()
                        if not hid or not hid.isdigit():
                            continue
                        amt = (request.form.get(f'earn_amount_{hid}') or '').strip()
                        eff = (request.form.get(f'earn_effect_{hid}') or '').strip()
                        man = request.form.get(f'earn_manual_{hid}') is not None
                        if amt != '' or eff or man:
                            upsert_scheme_head(int(hid), amt, eff, man)

                    managed_ded_ids = {
                        int(r['pk_headid'])
                        for r in DB.fetch_all("SELECT pk_headid FROM SAL_Head_Mst WHERE headtype = 'D' AND LTRIM(RTRIM(ISNULL(deductiontype, ''))) IN ('A', 'L', 'I')")
                    }
                    for hid in request.form.getlist('ded_head_id'):
                        hid = (hid or '').strip()
                        if not hid or not hid.isdigit():
                            continue
                        if int(hid) in managed_ded_ids:
                            continue
                        amt = (request.form.get(f'ded_amount_{hid}') or '').strip()
                        eff = (request.form.get(f'ded_effect_{hid}') or '').strip()
                        man = request.form.get(f'ded_manual_{hid}') is not None
                        if amt != '' or eff or man:
                            upsert_scheme_head(int(hid), amt, eff, man)

                flash('Scheme-Wise Record Saved Successfully !' if is_new else 'Scheme-Wise Record Updated Successfully !', 'success')
            except Exception as e:
                flash(f'Error: {str(e)}', 'danger')

            return redirect(url_for(endpoint_name, edit_id=emp_id, scheme_anc=active_head_anc or '', show_heads='1'))

    filters = {
        'empcode': safe_str(request.args.get('s_emp_code') or request.form.get('s_emp_code'), 40),
        'manual_empcode': safe_str(request.args.get('s_manual_emp_code') or request.form.get('s_manual_emp_code'), 40),
        'empname': safe_str(request.args.get('s_emp_name') or request.form.get('s_emp_name'), 80),
        'dept_id': safe_str(request.args.get('s_dept_id') or request.form.get('s_dept_id'), 20),
        'desg_id': safe_str(request.args.get('s_desg_id') or request.form.get('s_desg_id'), 20),
        'ctrl_id': safe_str(request.args.get('s_ctrl_id') or request.form.get('s_ctrl_id'), 20),
        'loc_id': safe_str(request.args.get('s_loc_id') or request.form.get('s_loc_id'), 20),
        'ddo_id': safe_str(request.args.get('s_ddo_id') or request.form.get('s_ddo_id'), 20),
        'nature_id': safe_str(request.args.get('s_nature_id') or request.form.get('s_nature_id'), 20),
        'section_id': safe_str(request.args.get('s_section_id') or request.form.get('s_section_id'), 20),
        'fund_id': safe_str(request.args.get('s_fund_id') or request.form.get('s_fund_id'), 20),
        'city_id': safe_str(request.args.get('s_city_id') or request.form.get('s_city_id'), 20),
        'scheme_group': safe_str(request.args.get('s_scheme_group') or request.form.get('s_scheme_group'), 20),
        'status': safe_str(request.args.get('s_status') or request.form.get('s_status') or 'A', 5) or 'A',
        'scheme_id': safe_str(request.args.get('s_scheme_id') or request.form.get('s_scheme_id'), 20),
        'sort_by': safe_str(request.args.get('s_sort_by') or request.form.get('s_sort_by') or 'manualempcode', 30) or 'manualempcode',
        'med_type': safe_str(request.args.get('s_med_type') or request.form.get('s_med_type'), 5),
    }

    # Live parity: Employee Master Scheme Wise shows all active two-scheme rows across university (34 rows / 4 pages) unless filtered
    page = safe_int(request.args.get('page'), 1, 1, 100000)
    edit_id = safe_str(request.args.get('edit_id'), 30)
    req_scheme_anc = safe_str(request.args.get('scheme_anc'), 20)

    total = to_int(EmployeeModel.count_employees_scheme_wise(filters) or 0)
    total_pages = max(1, (total + 9) // 10)
    if page > total_pages:
        page = total_pages
    pagination = {
        'page': page,
        'per_page': 10,
        'total': total,
        'total_pages': total_pages,
        'has_prev': page > 1,
        'has_next': page < total_pages,
    }
    page_range = get_pagination_range(page, total_pages)
    sql_limit = f"OFFSET {(page-1)*10} ROWS FETCH NEXT 10 ROWS ONLY"

    employees = EmployeeModel.search_employees_scheme_wise(filters, sql_limit)
    lookups = EmployeeModel.get_full_lookups()
    curr_month, curr_year = EmployeeModel.get_current_month_year()
    next_empcode = EmployeeModel.get_next_empcode()

    edit_data = None
    earning_heads = []
    deduction_heads = []
    total_earnings = 0.0
    total_deductions = 0.0
    net_pay = 0.0
    income_tax = 0.0
    active_scheme_anc = None
    active_scheme_meta = None
    head_fund_id = ''
    head_group_id = ''
    display_basic = '0'

    if edit_id:
        edit_data = EmployeeModel.get_employee_full_details(edit_id)
        if edit_data:
            show_heads = True
            active_scheme_anc = req_scheme_anc or (str(edit_data.get('fk_anc') or ''))
            active_scheme_meta = EmployeeModel.get_scheme_meta(active_scheme_anc) if active_scheme_anc else None
            if active_scheme_meta:
                head_fund_id = str(active_scheme_meta.get('fk_fundid') or '')
                head_group_id = str(active_scheme_meta.get('fk_SchemeGroupId') or '')
            else:
                head_fund_id = str(edit_data.get('fk_fundid') or '')
                head_group_id = str(edit_data.get('first_scheme_group_id') or '')

            earning_heads, deduction_heads, total_earnings, total_deductions, income_tax, net_pay, scheme_basic = (
                EmployeeModel.get_employee_scheme_heads(edit_id, active_scheme_anc, edit_data)
            )
            if scheme_basic is not None:
                display_basic = f"{scheme_basic:.2f}"
            elif edit_data.get('curbasic') is not None:
                display_basic = f"{float(edit_data['curbasic']):.2f}"
    elif show_heads:
        active_scheme_anc = req_scheme_anc
        active_scheme_meta = EmployeeModel.get_scheme_meta(active_scheme_anc) if active_scheme_anc else None
        if active_scheme_meta:
            head_fund_id = str(active_scheme_meta.get('fk_fundid') or '')
            head_group_id = str(active_scheme_meta.get('fk_SchemeGroupId') or '')
        earning_heads, deduction_heads, total_earnings, total_deductions, income_tax, net_pay, _ = (
            EmployeeModel.get_employee_scheme_heads(None, None, None)
        )

    # Auto-fill search panel display fields from exact code search or selected edit_data
    auto_emp_sw = None
    if edit_data:
        auto_emp_sw = edit_data
    elif (filters['empcode'] or filters['manual_empcode']) and len(employees) >= 1:
        uniq_ids = {str(e.get('id') or '') for e in employees if e.get('id')}
        if len(uniq_ids) == 1:
            auto_emp_sw = EmployeeModel.get_employee_full_details(next(iter(uniq_ids)))

    if auto_emp_sw:
        # Do NOT auto-fill fund_id / scheme_group / scheme_id on Scheme Wise screen,
        # otherwise searching a 2-scheme employee (e.g. HAU00207) locks to Scheme 1 and hides Scheme 2!
        auto_map_sw = (
            ('empcode', auto_emp_sw.get('empcode')),
            ('manual_empcode', auto_emp_sw.get('manualempcode')),
            ('empname', auto_emp_sw.get('empname')),
            ('ctrl_id', auto_emp_sw.get('fk_controllingid')),
            ('loc_id', auto_emp_sw.get('fk_locid')),
            ('ddo_id', auto_emp_sw.get('fk_ddoid')),
            ('desg_id', auto_emp_sw.get('fk_desgid')),
            ('dept_id', auto_emp_sw.get('fk_deptid')),
            ('nature_id', auto_emp_sw.get('fk_natureid')),
            ('section_id', auto_emp_sw.get('fk_sectionid')),
            ('city_id', auto_emp_sw.get('fk_cityid')),
            ('med_type', auto_emp_sw.get('typeofallowance')),
        )
        for fk, fval in auto_map_sw:
            if not filters.get(fk) and fval is not None and str(fval).strip() != '':
                filters[fk] = str(fval).strip()

    # Pre-filter search cascading dropdowns (fall back to full lookup lists when parent is unselected)
    search_ddos = (HrmsPayrollModel.get_ddos_by_controlling(filters['ctrl_id']) if filters['ctrl_id'] else []) or lookups['ddos']
    search_locs = (HrmsPayrollModel.get_locations_by_office(filters['ctrl_id'], filters['ddo_id']) if (filters['ctrl_id'] or filters['ddo_id']) else []) or lookups['locations']
    search_depts = (HrmsPayrollModel.get_depts_by_ddo(filters['ddo_id']) if filters['ddo_id'] else []) or lookups['departments']
    search_secs = (HrmsPayrollModel.get_sections_by_dept(filters['dept_id']) if filters['dept_id'] else []) or lookups['sections']
    search_sgroups = (HrmsPayrollModel.get_scheme_groups_by_fund(filters['fund_id']) if filters['fund_id'] else []) or lookups['scheme_groups']
    search_scodes = (HrmsPayrollModel.get_scheme_codes(filters['fund_id'], filters['scheme_group']) if (filters['fund_id'] or filters['scheme_group']) else []) or lookups['schemes']

    # Pre-filter Scheme 1, Scheme 2, and Define Salary Structure scheme dropdowns
    f1_id = str(edit_data.get('fk_fundid') or '') if edit_data else ''
    g1_id = str(edit_data.get('first_scheme_group_id') or '') if edit_data else ''
    f2_id = str(edit_data.get('fk_cfundid') or '') if edit_data else ''
    g2_id = str(edit_data.get('second_scheme_group_id') or '') if edit_data else ''

    sch1_groups = HrmsPayrollModel.get_scheme_groups_by_fund(f1_id) if f1_id else lookups['scheme_groups']
    sch1_codes = HrmsPayrollModel.get_scheme_codes(f1_id, g1_id) if (f1_id or g1_id) else lookups['schemes']
    sch2_groups = HrmsPayrollModel.get_scheme_groups_by_fund(f2_id) if f2_id else lookups['scheme_groups']
    sch2_codes = HrmsPayrollModel.get_scheme_codes(f2_id, g2_id) if (f2_id or g2_id) else lookups['schemes']
    head_groups = HrmsPayrollModel.get_scheme_groups_by_fund(head_fund_id) if head_fund_id else lookups['scheme_groups']
    head_codes = HrmsPayrollModel.get_scheme_codes(head_fund_id, head_group_id) if (head_fund_id or head_group_id) else lookups['schemes']

    filter_query_args = _collect_filter_args(request.args)

    ctx = {
        'employees': employees,
        'lookups': lookups,
        'edit_data': edit_data,
        'perm': perm,
        'pagination': pagination,
        'page_range': page_range,
        'filters': filters,
        'filter_query_args': filter_query_args,
        'earning_heads': earning_heads,
        'deduction_heads': deduction_heads,
        'total_earnings': total_earnings,
        'total_deductions': total_deductions,
        'income_tax': income_tax,
        'net_pay': net_pay,
        'curr_month': curr_month,
        'curr_year': curr_year,
        'next_empcode': next_empcode,
        'edit_id': edit_id,
        'show_heads': show_heads,
        'form_endpoint': endpoint_name,
        'active_scheme_anc': str(active_scheme_anc or ''),
        'active_scheme_meta': active_scheme_meta,
        'head_fund_id': head_fund_id,
        'head_group_id': head_group_id,
        'display_basic': display_basic,
        'search_ddos': search_ddos,
        'search_locs': search_locs,
        'search_depts': search_depts,
        'search_secs': search_secs,
        'search_sgroups': search_sgroups,
        'search_scodes': search_scodes,
        'sch1_groups': sch1_groups,
        'sch1_codes': sch1_codes,
        'sch2_groups': sch2_groups,
        'sch2_codes': sch2_codes,
        'head_groups': head_groups,
        'head_codes': head_codes,
    }
    if extra_ctx:
        ctx.update(extra_ctx)
    return render_template('establishment/employee_master_scheme_wise.html', **ctx)


@establishment_bp.route('/employee_master_scheme_wise', methods=['GET', 'POST'])
@permission_required('Employee Master Scheme Wise')
def employee_master_scheme_wise():
    return _handle_employee_master_scheme_wise(endpoint_name='establishment.employee_master_scheme_wise')


def manage_standard_master(key, title, table, pk, name_col, order_col=None,
                           field_label='Name', order_label='Display Order',
                           sno_header='S. No.', grid_name_header=None, grid_order_header=None,
                           list_heading=None, max_len=100, order_required=False,
                           show_order_in_grid=True, has_audit=False):
    from app.security import safe_str, safe_int, date_id_15
    user_id = session['user_id']; loc_id = session.get('selected_loc'); perm = request.page_perms
    if request.method == 'POST':
        action = (request.form.get('action') or '').strip().upper()
        if action == 'RESET':
            return redirect(url_for(f'establishment.{key}_master'))
        if action == 'DELETE':
            if not perm.get('AllowDelete'):
                flash("No permission to delete.", "danger")
            else:
                try:
                    DB.execute(f"DELETE FROM {table} WHERE {pk} = ?", [safe_int(request.form.get('delete_id'), 0)])
                    flash("Deleted Successfully.", "success")
                except Exception as e:
                    flash(str(e), "danger")
            return redirect(url_for(f'establishment.{key}_master'))
        if action in ['SAVE', 'UPDATE']:
            eid = safe_int(request.form.get('edit_id'), 0, 0)
            val = safe_str(request.form.get('name'), max_len)
            ord_val = safe_int(request.form.get('order_no'), 0, 0, 99999)
            if eid and not perm.get('AllowUpdate'):
                flash("No permission to update.", "danger")
            elif not eid and not perm.get('AllowAdd'):
                flash("No permission to add.", "danger")
            elif not val:
                flash(f"{field_label} is required.", "warning")
            else:
                uid = safe_str(user_id, 15)
                did = date_id_15()
                lid = safe_str(loc_id, 15) or 'VC-1'
                try:
                    if eid:
                        sets = [f"{name_col} = ?"]
                        params = [val]
                        if order_col:
                            sets.append(f"{order_col} = ?")
                            params.append(ord_val)
                        if has_audit:
                            sets.extend(["fk_updUserID = ?", "fk_UpdDateID = ?"])
                            params.extend([uid, did])
                        params.append(eid)
                        DB.execute(f"UPDATE {table} SET {', '.join(sets)} WHERE {pk} = ?", params)
                        flash("Updated Successfully.", "success")
                    else:
                        cols = [name_col]
                        vals = [val]
                        if order_col:
                            cols.append(order_col)
                            vals.append(ord_val)
                        if has_audit:
                            cols.extend(["fk_insUserID", "fk_updUserID", "fk_InsDateID", "fk_UpdDateID", "fk_LocId"])
                            vals.extend([uid, uid, did, did, lid])
                        ph = ', '.join(['?'] * len(cols))
                        DB.execute(f"INSERT INTO {table} ({', '.join(cols)}) VALUES ({ph})", vals)
                        flash("Saved Successfully.", "success")
                except Exception as e:
                    flash(str(e), "danger")
            return redirect(url_for(f'establishment.{key}_master'))

    page = to_int(request.args.get('page', 1))
    order_by = f"ISNULL({order_col}, 9999), {name_col}" if order_col else name_col
    pagination, sql_limit = get_pagination(table, page, order_by=f"ORDER BY {order_by}")

    data = DB.fetch_all(f"SELECT {pk} as id, {name_col} as name" + (f", ISNULL({order_col}, 0) as order_no" if order_col else "") + f" FROM {table} {sql_limit}")
    edit_data = DB.fetch_one(f"SELECT {pk} as id, {name_col} as name" + (f", ISNULL({order_col}, 0) as order_no" if order_col else "") + f" FROM {table} WHERE {pk} = ?", [safe_int(request.args.get('edit_id'), 0)]) if request.args.get('edit_id') else None
    return render_template(
        'establishment/standard_master.html',
        key=key, title=title, list_heading=list_heading or f'List of {title}',
        data=data, edit_data=edit_data, perm=perm,
        pagination=pagination, has_order=(order_col is not None),
        show_order_in_grid=(order_col is not None and show_order_in_grid),
        order_required=order_required, max_len=max_len,
        field_label=field_label, order_label=order_label,
        sno_header=sno_header, grid_name_header=grid_name_header or field_label,
        grid_order_header=grid_order_header or order_label
    )

@establishment_bp.route('/marital_status_master', methods=['GET', 'POST'])
@permission_required('Marital Status Master')
def marital_status_master():
    return manage_standard_master(
        'marital_status', 'Marital Status Master', 'GIS_Marital_Status_Mst', 'PK_MS_ID', 'Marital_Status',
        field_label='Marital Status', sno_header='S.No.', grid_name_header='Marital Status',
        list_heading='List of Marital Status', max_len=10
    )

@establishment_bp.route('/fund_sponsor_master', methods=['GET', 'POST'])
@permission_required('Funds Sponsor Master')
def fund_sponsor_master():
    return manage_standard_master(
        'fund_sponsor', 'Fund Sponsor Master', 'SAL_FundSponsor_Mst', 'PK_FSponsor_Id', 'FName', 'DisplayOrder',
        field_label='Name', order_label='Display Order', sno_header='S.No.', grid_name_header='Name',
        list_heading='List of Orders', max_len=100, order_required=True, show_order_in_grid=False, has_audit=True
    )

@establishment_bp.route('/exam_type_master', methods=['GET', 'POST'])
@permission_required('ExamType Master')
def exam_type_master():
    return manage_standard_master(
        'exam_type', 'Exam Type Master', 'SAL_ExamType_Mst', 'PK_EType_Id', 'ExamType', 'DisplayOrder',
        field_label='Exam Type', order_label='Order', sno_header='S. No.', grid_name_header='Exam Type',
        grid_order_header='Order', list_heading='List of Exam Types', max_len=100, order_required=False,
        show_order_in_grid=True, has_audit=True
    )

    def nval(v):
        v = (v or '').strip()
        return v if v else None

    def nid(v):
        v = (v or '').strip()
        return v if v else None

    if request.method == 'POST':
        action = (request.form.get('action') or '').strip().upper()
        if action == 'RESET':
            return redirect(url_for('establishment.employee_demographic_details'))

        if action in ('SAVE', 'UPDATE'):
            emp_id = (request.form.get('emp_id') or '').strip()
            if not emp_id:
                flash('Please select an employee to update.', 'danger')
                return redirect(url_for('establishment.employee_demographic_details'))

            if not perm.get('AllowAdd') and not perm.get('AllowUpdate'):
                flash('You do not have permission to add/update.', 'danger')
                return redirect(url_for('establishment.employee_demographic_details', edit_id=emp_id))

            payload = {
                'fk_quarterid': nid(request.form.get('quarter_id')),
                'joininglocation': nval(request.form.get('joining_location')),
                'fk_desgid_j': nid(request.form.get('joining_desg_id')),
                'fk_religionid': nid(request.form.get('religion_id')),
                'gender': nval(request.form.get('gender')),
                'fk_catid': nid(request.form.get('category_id')),
                'dateofappointment': nval(request.form.get('doa')),
                'dateofjoining': nval(request.form.get('doj')),
                'dateOfConfirmation': nval(request.form.get('doc')),
                'dateofretirement': nval(request.form.get('dor')),
                'dateoflastappointment': nval(request.form.get('dola')),
                'dateoflastjoining': nval(request.form.get('dolj')),
                'corresContactNo': nval(request.form.get('contact1')),
                'permanentContactNo': nval(request.form.get('contact2')),
                'econtactnum': nval(request.form.get('mobile')),
                'PersonalEmail': nval(request.form.get('personal_email')),
                'voteridnumber': nval(request.form.get('voter_id')),
                'uidnumber': nval(request.form.get('uid_no')),
                'technicalQualifications': nval(request.form.get('tech_qualification')),
                'scholarships': nval(request.form.get('scholarship')),
                'height': nval(request.form.get('height')),
                'IdentificationMarks': nval(request.form.get('identification_mark')),
                'remarks': nval(request.form.get('remarks')),
                'reference': nval(request.form.get('reference')),
                'mothername': nval(request.form.get('mother_name')),
                'txtHusbWifeName': nval(request.form.get('spouse_name')),
            }

            official_email = nval(request.form.get('official_email'))

            try:
                exists = to_int(DB.fetch_scalar('SELECT COUNT(*) FROM SAL_EmployeeOther_Details WHERE fk_empid = ?', [emp_id])) > 0
                if exists:
                    DB.execute('''
                        UPDATE SAL_EmployeeOther_Details
                        SET fk_quarterid = ?, joininglocation = ?, fk_desgid_j = ?, fk_religionid = ?, gender = ?, fk_catid = ?,
                            dateofappointment = TRY_CONVERT(date, NULLIF(?, ''), 23),
                            dateofjoining = TRY_CONVERT(date, NULLIF(?, ''), 23),
                            dateOfConfirmation = TRY_CONVERT(date, NULLIF(?, ''), 23),
                            dateofretirement = TRY_CONVERT(date, NULLIF(?, ''), 23),
                            dateoflastappointment = TRY_CONVERT(date, NULLIF(?, ''), 23),
                            dateoflastjoining = TRY_CONVERT(date, NULLIF(?, ''), 23),
                            corresContactNo = ?, permanentContactNo = ?, econtactnum = ?, PersonalEmail = ?,
                            voteridnumber = ?, uidnumber = ?, technicalQualifications = ?, scholarships = ?, height = ?,
                            IdentificationMarks = ?, remarks = ?, reference = ?, mothername = ?, txtHusbWifeName = ?,
                            fk_updUserID = ?, fk_updDateID = GETDATE()
                        WHERE fk_empid = ?
                    ''', [
                        payload['fk_quarterid'], payload['joininglocation'], payload['fk_desgid_j'], payload['fk_religionid'], payload['gender'], payload['fk_catid'],
                        payload['dateofappointment'], payload['dateofjoining'], payload['dateOfConfirmation'], payload['dateofretirement'], payload['dateoflastappointment'], payload['dateoflastjoining'],
                        payload['corresContactNo'], payload['permanentContactNo'], payload['econtactnum'], payload['PersonalEmail'],
                        payload['voteridnumber'], payload['uidnumber'], payload['technicalQualifications'], payload['scholarships'], payload['height'],
                        payload['IdentificationMarks'], payload['remarks'], payload['reference'], payload['mothername'], payload['txtHusbWifeName'],
                        user_id, emp_id
                    ])
                else:
                    DB.execute('''
                        INSERT INTO SAL_EmployeeOther_Details (
                            fk_empid, fk_quarterid, joininglocation, fk_desgid_j, fk_religionid, gender, fk_catid,
                            dateofappointment, dateofjoining, dateOfConfirmation, dateofretirement,
                            dateoflastappointment, dateoflastjoining,
                            corresContactNo, permanentContactNo, econtactnum, PersonalEmail,
                            voteridnumber, uidnumber, technicalQualifications, scholarships,
                            height, IdentificationMarks, remarks, reference, mothername, txtHusbWifeName,
                            fk_updUserID, fk_updDateID
                        ) VALUES (
                            ?, ?, ?, ?, ?, ?, ?,
                            TRY_CONVERT(date, NULLIF(?, ''), 23),
                            TRY_CONVERT(date, NULLIF(?, ''), 23),
                            TRY_CONVERT(date, NULLIF(?, ''), 23),
                            TRY_CONVERT(date, NULLIF(?, ''), 23),
                            TRY_CONVERT(date, NULLIF(?, ''), 23),
                            TRY_CONVERT(date, NULLIF(?, ''), 23),
                            ?, ?, ?, ?,
                            ?, ?, ?, ?,
                            ?, ?, ?, ?,
                            ?, GETDATE()
                        )
                    ''', [
                        emp_id, payload['fk_quarterid'], payload['joininglocation'], payload['fk_desgid_j'], payload['fk_religionid'], payload['gender'], payload['fk_catid'],
                        payload['dateofappointment'], payload['dateofjoining'], payload['dateOfConfirmation'], payload['dateofretirement'], payload['dateoflastappointment'], payload['dateoflastjoining'],
                        payload['corresContactNo'], payload['permanentContactNo'], payload['econtactnum'], payload['PersonalEmail'],
                        payload['voteridnumber'], payload['uidnumber'], payload['technicalQualifications'], payload['scholarships'],
                        payload['height'], payload['IdentificationMarks'], payload['remarks'], payload['reference'], payload['mothername'], payload['txtHusbWifeName'],
                        user_id
                    ])

                if official_email is not None:
                    DB.execute('UPDATE SAL_Employee_Mst SET email = ?, fk_updUserID = ?, fk_updDateID = GETDATE() WHERE pk_empid = ?', [official_email, user_id, emp_id])

                flash('Record Processed Successfully !', 'success')
            except Exception as e:
                flash(f'Error: {str(e)}', 'danger')

            return redirect(url_for('establishment.employee_demographic_details', edit_id=emp_id))

    filters = {
        's_emp_code': (request.args.get('s_emp_code') or '').strip(),
        's_manual_code': (request.args.get('s_manual_code') or '').strip(),
        's_emp_name': (request.args.get('s_emp_name') or '').strip(),
        's_ddo_id': (request.args.get('s_ddo_id') or '').strip(),
        's_loc_id': (request.args.get('s_loc_id') or '').strip(),
        's_dept_id': (request.args.get('s_dept_id') or '').strip(),
        's_desg_id': (request.args.get('s_desg_id') or '').strip(),
        's_sort_by': ((request.args.get('s_sort_by') or 'name').strip().lower())
    }

    where = " WHERE E.employeeleftstatus = 'N'"
    params = []
    if filters['s_emp_code']:
        where += ' AND E.empcode LIKE ?'; params.append(f"%{filters['s_emp_code']}%")
    if filters['s_manual_code']:
        where += ' AND E.manualempcode LIKE ?'; params.append(f"%{filters['s_manual_code']}%")
    if filters['s_emp_name']:
        where += ' AND E.empname LIKE ?'; params.append(f"%{filters['s_emp_name']}%")
    if filters['s_ddo_id']:
        where += ' AND E.fk_ddoid = ?'; params.append(filters['s_ddo_id'])
    if filters['s_loc_id']:
        where += ' AND E.fk_locid = ?'; params.append(filters['s_loc_id'])
    if filters['s_dept_id']:
        where += ' AND E.fk_deptid = ?'; params.append(filters['s_dept_id'])
    if filters['s_desg_id']:
        where += ' AND E.fk_desgid = ?'; params.append(filters['s_desg_id'])

    sort_col = 'E.empname' if filters['s_sort_by'] != 'manual' else 'E.manualempcode'

    page = to_int(request.args.get('page', 1))
    per_page = 10
    total_count = to_int(DB.fetch_scalar(f"SELECT COUNT(*) FROM SAL_Employee_Mst E {where}", params) or 0)
    total_pages = max(1, math.ceil(total_count / per_page)) if total_count else 1
    page = max(1, min(page, total_pages))
    offset = (page - 1) * per_page

    employees = DB.fetch_all(f'''
        SELECT E.pk_empid as id, E.manualempcode, E.empname,
               L.locname as location_name, D.description as dept_name,
               DS.designation as desg_name, ST.saltype as salary_type
        FROM SAL_Employee_Mst E
        LEFT JOIN Location_Mst L ON E.fk_locid = L.pk_locid
        LEFT JOIN Department_Mst D ON E.fk_deptid = D.pk_deptid
        LEFT JOIN SAL_Designation_Mst DS ON E.fk_desgid = DS.pk_desgid
        LEFT JOIN SAL_SalaryType_Mst ST ON E.fk_saltypeid = ST.pk_saltypeid
        {where}
        ORDER BY {sort_col}
        OFFSET {offset} ROWS FETCH NEXT {per_page} ROWS ONLY
    ''', params)

    edit_id = request.args.get('edit_id')
    edit_data = None
    if edit_id:
        edit_data = EmployeeModel.get_employee_full_details(edit_id)

    lookups = EmployeeModel.get_full_lookups()
    lookups['quarters'] = DB.fetch_all("SELECT pk_quarterid as id, quarterno + ' || ' + (SELECT TOP 1 cityname FROM SAL_City_Mst WHERE pk_cityid=fk_cityid) as name FROM SAL_Quarter_Mst ORDER BY quarterno")
    lookups['genders'] = [{'id': 'M', 'name': 'MALE'}, {'id': 'F', 'name': 'FEMALE'}, {'id': 'O', 'name': 'OTHER'}]

    base_args = {k: v for k, v in filters.items() if v}
    prev_url = url_for('establishment.employee_demographic_details', page=page - 1, **base_args) if page > 1 else None
    next_url = url_for('establishment.employee_demographic_details', page=page + 1, **base_args) if page < total_pages else None

    page_links = []
    if total_pages > 1:
        start_page = max(1, page - 2)
        end_page = min(total_pages, start_page + 4)
        if end_page == total_pages:
            start_page = max(1, end_page - 4)
        for p in range(start_page, end_page + 1):
            page_links.append({'page': p, 'url': url_for('establishment.employee_demographic_details', page=p, **base_args), 'active': (p == page)})

    for e in employees:
        e['edit_url'] = url_for('establishment.employee_demographic_details', edit_id=e['id'], page=page, **base_args)

    return render_template('establishment/employee_demographic_details.html', edit_data=edit_data, lookups=lookups, perm=perm,
                          employees=employees, filters=filters, page=page, total_pages=total_pages, total_count=total_count,
                          prev_url=prev_url, next_url=next_url, page_links=page_links)

@establishment_bp.route('/designation_category', methods=['GET', 'POST'])
@permission_required('Designation Category Master')
def designation_category_master():
    from app.security import safe_int
    perm = request.page_perms
    user_id = session.get('user_id')
    loc_id = session.get('selected_loc')
    edit_id = safe_int(request.args.get('edit_id'), 0)

    if request.method == 'POST':
        action = (request.form.get('action') or 'SAVE').strip().upper()
        if action == 'RESET':
            return redirect(url_for('establishment.designation_category_master'))
        if action == 'DELETE':
            if not perm.get('AllowDelete'):
                flash('You do not have permission to delete.', 'danger')
            else:
                try:
                    DesignationCategoryModel.delete(request.form.get('delete_id'))
                    flash('Record Deleted Successfully !', 'success')
                except Exception as e:
                    flash(f'Error: {str(e)}', 'danger')
            return redirect(url_for('establishment.designation_category_master'))

        post_edit_id = safe_int(request.form.get('edit_id'), 0) or edit_id
        if post_edit_id and not perm.get('AllowUpdate'):
            flash('You do not have permission to update.', 'danger')
            return redirect(url_for('establishment.designation_category_master'))
        if not post_edit_id and not perm.get('AllowAdd'):
            flash('You do not have permission to add.', 'danger')
            return redirect(url_for('establishment.designation_category_master'))

        data = {
            'description': (request.form.get('description') or '').strip(),
            'order_no': (request.form.get('order_no') or '').strip(),
            'using_recruitment': 1 if request.form.get('using_recruitment') else 0,
        }
        try:
            if post_edit_id:
                DesignationCategoryModel.update(post_edit_id, data, user_id)
                flash('Record Updated Successfully !', 'success')
            else:
                DesignationCategoryModel.save(data, user_id, loc_id=loc_id)
                flash('Record Saved Successfully !', 'success')
        except Exception as e:
            flash(f'Error: {str(e)}', 'danger')
        return redirect(url_for('establishment.designation_category_master'))

    edit_data = DesignationCategoryModel.get_by_id(edit_id) if edit_id else None
    categories = DesignationCategoryModel.get_all()
    return render_template('establishment/designation_category.html', categories=categories, edit_data=edit_data, perm=perm)

@establishment_bp.route('/earned_leave_details', methods=['GET', 'POST'])
@permission_required('Earned Leave Details')
def earned_leave_details():
    return redirect(url_for('establishment.employee_earned_leave_details', emp_id=request.args.get('emp_id')))

@establishment_bp.route('/employee_dept_exam_details', methods=['GET', 'POST'])
@permission_required('Employee Departmental Exam Details')
def employee_dept_exam_details():
    return redirect(url_for('establishment.employee_departmental_exam_details', emp_id=request.args.get('emp_id')))

@establishment_bp.route('/disciplinary_action_details', methods=['GET', 'POST'])
@permission_required('Disciplinary Action/Reward Details')
def disciplinary_action_details():
    return redirect(url_for('establishment.employee_disciplinary_details', emp_id=request.args.get('emp_id')))


# --- INCREMENT / PROMOTION (LIVE TEMPLATE MIMIC) ---

@establishment_bp.route('/appointing_authority', methods=['GET', 'POST'])
@permission_required('Appointing Authority')
def appointing_authority():
    from datetime import datetime
    from flask import make_response
    from app.security import safe_str
    user_id = session.get('user_id'); perm = request.page_perms
    emp_id = request.args.get('emp_id')
    edit_id = request.args.get('edit_id')
    status_filter = (request.args.get('status_filter') or 'Promotion').strip()

    if (request.args.get('export') or '').lower() == 'pdf':
        from app.report_engine import generate_crystal_pdf
        single_auth_id = (request.args.get('auth_id') or '').strip()
        recs = AppointingAuthorityModel.list_records(status_filter or None, limit=500)
        if single_auth_id:
            recs = [r for r in recs if str(r.get('auth_id')) == single_auth_id]
        headers = ['S. No.', 'Order No', 'Order Date', 'Employee Name', 'Emp Code', 'Status', 'Designation', 'Department', 'New Department']
        rows = [
            [
                i + 1,
                r.get('OrderNo') or '-',
                r.get('order_date_fmt') or '-',
                r.get('empname') or '-',
                r.get('EmpCode') or '-',
                r.get('Status') or '-',
                r.get('designation') or '-',
                r.get('dept_name') or '-',
                r.get('new_dept_name') or '-',
            ]
            for i, r in enumerate(recs)
        ]
        buf = generate_crystal_pdf(
            title='APPOINTING AUTHORITY ORDER DETAILS',
            subtitle='CCS HAU Establishment — Office Order / Transfer & Promotion Register',
            filters_meta={'Status Filter': status_filter or 'All', 'Total Orders': len(rows)},
            headers=headers,
            rows=rows,
            landscape_mode=True,
            signature_labels=['Prepared By', 'Verified By', 'Appointing Authority'],
        )
        resp = make_response(buf.getvalue())
        resp.headers['Content-Type'] = 'application/pdf'
        resp.headers['Content-Disposition'] = 'inline; filename="appointing_authority.pdf"'
        return resp

    edit_data = AppointingAuthorityModel.get_by_id(edit_id) if edit_id else None
    if edit_data and not emp_id:
        emp_id = edit_data.get('fk_EmpId')

    if request.method == 'POST':
        action = (request.form.get('action') or 'SAVE').strip().upper()
        if action == 'RESET':
            return redirect(url_for('establishment.appointing_authority'))

        if action == 'DELETE':
            if not perm.get('AllowDelete'):
                flash('You do not have permission to delete.', 'danger')
                return redirect(url_for('establishment.appointing_authority', status_filter=status_filter or None))
            del_id = safe_str(request.form.get('delete_id'), 20)
            if del_id:
                try:
                    AppointingAuthorityModel.delete(del_id)
                    flash('Record deleted successfully.', 'success')
                except Exception as e:
                    flash(f'Error: {str(e)}', 'danger')
            return redirect(url_for('establishment.appointing_authority', status_filter=status_filter or None))

        target_emp_id = safe_str(request.form.get('target_emp_id') or emp_id, 20)
        if not target_emp_id:
            flash('Please select an employee first.', 'warning')
            return redirect(url_for('establishment.appointing_authority'))

        auth_id = safe_str(request.form.get('auth_id'), 20)
        if auth_id and not perm.get('AllowUpdate'):
            flash('You do not have permission to update.', 'danger')
            return redirect(url_for('establishment.appointing_authority', emp_id=target_emp_id))
        if not auth_id and not perm.get('AllowAdd'):
            flash('You do not have permission to add.', 'danger')
            return redirect(url_for('establishment.appointing_authority', emp_id=target_emp_id))

        try:
            data = request.form.to_dict()
            data['emp_id'] = target_emp_id
            AppointingAuthorityModel.save(data, user_id)
            flash('Data updated successfully.' if auth_id else 'Data saved successfully.', 'success')
            return redirect(url_for('establishment.appointing_authority', emp_id=target_emp_id))
        except Exception as e:
            flash(f'Error: {str(e)}', 'danger')
            return redirect(url_for('establishment.appointing_authority', emp_id=target_emp_id))

    employee_info = EmployeeModel.get_employee_full_details(emp_id) if emp_id else None
    lookups = EmployeeModel.get_full_lookups()
    records = AppointingAuthorityModel.list_records(status_filter or None)

    def to_dmy_str(v):
        if not v:
            return ''
        if hasattr(v, 'strftime'):
            return v.strftime('%d/%m/%Y')
        s = str(v).strip()
        for fmt in ('%Y-%m-%d', '%d/%m/%Y'):
            try:
                return datetime.strptime(s[:10], fmt).strftime('%d/%m/%Y')
            except Exception:
                continue
        return s[:10]

    today_dmy = datetime.now().strftime('%d/%m/%Y')
    if edit_data:
        edit_data['order_date_fmt'] = to_dmy_str(edit_data.get('OrderDate'))

    return render_template(
        'establishment/appointing_authority.html',
        employee_info=employee_info,
        lookups=lookups,
        records=records,
        edit_data=edit_data,
        perm=perm,
        emp_id=emp_id,
        status_filter=status_filter,
        today_dmy=today_dmy,
    )


@establishment_bp.route('/controlling_ddo_department_reliving', methods=['GET', 'POST'])
@permission_required('Controlling DDO Department Reliving')
def controlling_ddo_department_reliving():
    from app.security import safe_str
    user_id = session.get('user_id'); perm = request.page_perms
    emp_id = request.args.get('emp_id')

    if request.method == 'POST':
        action = (request.form.get('action') or 'SUBMIT').strip().upper()
        if action == 'RESET':
            return redirect(url_for('establishment.controlling_ddo_department_reliving'))

        if not perm.get('AllowAdd') and not perm.get('AllowUpdate'):
            flash('You do not have permission to submit relieving details.', 'danger')
            return redirect(url_for('establishment.controlling_ddo_department_reliving'))

        target_emp_id = safe_str(request.form.get('target_emp_id') or emp_id, 20)
        if not target_emp_id:
            flash('Please select an employee first.', 'warning')
            return redirect(url_for('establishment.controlling_ddo_department_reliving'))

        try:
            data = request.form.to_dict()
            data['emp_id'] = target_emp_id
            AppointingAuthorityModel.save_reliving(data, user_id)
            flash('Relieving details submitted successfully.', 'success')
            return redirect(url_for('establishment.controlling_ddo_department_reliving', emp_id=target_emp_id))
        except Exception as e:
            flash(f'Error: {str(e)}', 'danger')
            return redirect(url_for('establishment.controlling_ddo_department_reliving', emp_id=target_emp_id))

    employee_info = EmployeeModel.get_employee_full_details(emp_id) if emp_id else None
    lookups = EmployeeModel.get_full_lookups()
    all_auth = AppointingAuthorityModel.list_records(limit=200)
    pending_list = [r for r in all_auth if not r.get('relieving_date_fmt')]
    approved_list = [r for r in all_auth if r.get('relieving_date_fmt')]
    return render_template(
        'establishment/controlling_ddo_department_reliving.html',
        employee_info=employee_info,
        lookups=lookups,
        pending_list=pending_list,
        approved_list=approved_list,
        perm=perm,
        emp_id=emp_id,
    )


@establishment_bp.route('/controlling_ddo_department_joining', methods=['GET', 'POST'])
@permission_required('Controlling DDO Department Joining')
def controlling_ddo_department_joining():
    from app.security import safe_str
    user_id = session.get('user_id'); perm = request.page_perms
    emp_id = request.args.get('emp_id')

    if request.method == 'POST':
        action = (request.form.get('action') or 'SUBMIT').strip().upper()
        if action == 'RESET':
            return redirect(url_for('establishment.controlling_ddo_department_joining'))

        if not perm.get('AllowAdd') and not perm.get('AllowUpdate'):
            flash('You do not have permission to submit joining details.', 'danger')
            return redirect(url_for('establishment.controlling_ddo_department_joining'))

        target_emp_id = safe_str(request.form.get('target_emp_id') or emp_id, 20)
        if not target_emp_id:
            flash('Please select an employee first.', 'warning')
            return redirect(url_for('establishment.controlling_ddo_department_joining'))

        try:
            approve_date = request.form.get('approve_date')
            affected = AppointingAuthorityModel.set_approve_date(target_emp_id, approve_date, user_id)
            if affected:
                flash('Joining (approve) date submitted successfully.', 'success')
            else:
                flash('No pending record found for this employee.', 'warning')
            return redirect(url_for('establishment.controlling_ddo_department_joining', emp_id=target_emp_id))
        except Exception as e:
            flash(f'Error: {str(e)}', 'danger')
            return redirect(url_for('establishment.controlling_ddo_department_joining', emp_id=target_emp_id))

    employee_info = EmployeeModel.get_employee_full_details(emp_id) if emp_id else None
    lookups = EmployeeModel.get_full_lookups()
    all_auth = AppointingAuthorityModel.list_records(limit=200)
    pending_list = [r for r in all_auth if not r.get('approve_date_fmt')]
    approved_list = [r for r in all_auth if r.get('approve_date_fmt')]
    latest_auth = None
    if emp_id:
        latest_auth = DB.fetch_one("""
            SELECT TOP 1 CONVERT(varchar, A.OrderDate, 103) as order_date_fmt,
                   NC.description as new_ctrl_name, NDDO.Description as new_ddo_name,
                   NDP.description as new_dept_name, NS.description as new_section_name,
                   NDS.designation as new_desg_name
            FROM SAL_Appointing_Authority A
            LEFT JOIN Sal_ControllingOffice_Mst NC ON A.New_fk_controllingid = NC.pk_Controllid
            LEFT JOIN DDO_Mst NDDO ON A.New_fk_ddoid = NDDO.pk_ddoid
            LEFT JOIN Department_Mst NDP ON A.New_fk_deptid = NDP.pk_deptid
            LEFT JOIN SAL_Section_Mst NS ON A.New_fk_sectionid = NS.pk_sectionid
            LEFT JOIN SAL_Designation_Mst NDS ON A.New_fk_desgid = NDS.pk_desgid
            WHERE A.fk_EmpId = ?
            ORDER BY A.Pk_AuthId DESC
        """, [emp_id])
    return render_template(
        'establishment/controlling_ddo_department_joining.html',
        employee_info=employee_info,
        latest_auth=latest_auth,
        pending_list=pending_list,
        approved_list=approved_list,
        lookups=lookups,
        perm=perm,
        emp_id=emp_id,
    )


@establishment_bp.route('/non_teaching_promotion_verification', methods=['GET', 'POST'])
@permission_required('Non Teaching Employee Promotion Verification')
def non_teaching_promotion_verification():
    from datetime import datetime
    from app.security import safe_str, safe_int
    user_id = session.get('user_id'); perm = request.page_perms
    emp_id = safe_str(request.args.get('emp_id'), 20)
    edit_id = safe_int(request.args.get('edit_id'), 0)
    page = safe_int(request.args.get('page'), 1, 1)
    chair_status = (request.args.get('chair_status') or 'P').strip()
    vc_status = (request.args.get('vc_status') or 'A').strip()

    if request.method == 'POST':
        action = (request.form.get('action') or 'SAVE').strip().upper()
        if action == 'RESET':
            return redirect(url_for('establishment.non_teaching_promotion_verification'))
        if not perm.get('AllowAdd') and not perm.get('AllowUpdate'):
            flash('Permission denied.', 'danger')
            return redirect(url_for('establishment.non_teaching_promotion_verification'))
        try:
            NonTeachingPromotionModel.save_verify_entry(request.form.to_dict(), user_id)
            flash('Verification details saved successfully.', 'success')
        except ValueError as ve:
            flash(str(ve), 'warning')
        except Exception as e:
            flash(f'Error: {str(e)}', 'danger')
        return redirect(url_for('establishment.non_teaching_promotion_verification'))

    from app.security import is_portal_admin
    is_adm = is_portal_admin(user_id)
    scope_emp = None if is_adm else safe_str(session.get('emp_id'), 20)
    scope_uid = None if is_adm else safe_str(user_id, 20)
    edit_data = NonTeachingPromotionModel.get_verify_by_id(edit_id) if edit_id else None
    if edit_data and not emp_id:
        emp_id = str(edit_data.get('fk_EmpId') or '')
    employee_info = EmployeeModel.get_employee_full_details(emp_id) if emp_id else None
    lookups = EmployeeModel.get_full_lookups()
    all_rows = NonTeachingPromotionModel.list_verify_live(user_id=scope_uid, emp_id=scope_emp)
    rows, pagination, row_offset = _paginate_list(all_rows, page, 10)
    reg_due = NonTeachingPromotionModel.list_by_level(2, 2, status='P', limit=50, approver_emp_id=scope_emp)
    ver_due = NonTeachingPromotionModel.list_by_level(3, 5, status='P', limit=50, approver_emp_id=scope_emp)
    chair_rows = NonTeachingPromotionModel.list_by_level(6, 7, status=chair_status, limit=50, approver_emp_id=scope_emp)
    vc_rows = NonTeachingPromotionModel.list_by_level(8, 9, status=vc_status, limit=50, approver_emp_id=scope_emp) if is_adm else []
    today_dmy = datetime.now().strftime('%d/%m/%Y')

    return render_template(
        'establishment/non_teaching_promotion_verification.html',
        perm=perm,
        employee_info=employee_info,
        edit_data=edit_data,
        lookups=lookups,
        rows=rows,
        pagination=pagination,
        row_offset=row_offset,
        reg_due=reg_due,
        ver_due=ver_due,
        chair_rows=chair_rows,
        vc_rows=vc_rows,
        chair_status=chair_status,
        vc_status=vc_status,
        today_dmy=today_dmy,
        emp_id=emp_id,
    )

@establishment_bp.route('/non_teaching_promotion_approval', methods=['GET', 'POST'])
@permission_required('Non Teaching Employee Promotion Approval')
def non_teaching_promotion_approval():
    perm = request.page_perms
    r_status = (request.args.get('r_status') or 'P').strip()
    f_status = (request.args.get('f_status') or 'P').strip()
    a_status = (request.args.get('a_status') or 'P').strip()

    if request.method == 'POST' and perm.get('AllowUpdate'):
        row_id = request.form.get('row_id')
        new_status = request.form.get('new_status')
        try:
            _ok, _cat, _msg = NonTeachingPromotionModel.set_approval_status(row_id, new_status)
            flash(_msg, _cat)
        except Exception as e:
            flash(f'Error: {str(e)}', 'danger')
        return redirect(url_for('establishment.non_teaching_promotion_approval', r_status=r_status, f_status=f_status, a_status=a_status))

    from app.security import is_portal_admin, safe_str
    scope_emp = None if is_portal_admin(session.get('user_id')) else safe_str(session.get('emp_id'), 20)
    pending_rows = NonTeachingPromotionModel.list_by_level(1, 1, status='P', limit=50, approver_emp_id=scope_emp)
    approved_rows = NonTeachingPromotionModel.list_by_level(1, 1, status='A', limit=50, approver_emp_id=scope_emp)
    reg_rows = NonTeachingPromotionModel.list_by_level(2, 2, status=r_status, limit=50, approver_emp_id=scope_emp)
    file_rows = NonTeachingPromotionModel.list_by_level(3, 5, status=f_status, limit=50, approver_emp_id=scope_emp)
    app_auth_rows = NonTeachingPromotionModel.list_by_level(6, 7, status=a_status, limit=50, approver_emp_id=scope_emp)

    return render_template(
        'establishment/non_teaching_promotion_approval.html',
        perm=perm,
        pending_rows=pending_rows,
        approved_rows=approved_rows,
        reg_rows=reg_rows,
        file_rows=file_rows,
        app_auth_rows=app_auth_rows,
        r_status=r_status,
        f_status=f_status,
        a_status=a_status,
    )

@establishment_bp.route('/non_teaching_vc_promotion_approval', methods=['GET', 'POST'])
@permission_required('Non Teaching VC Promotion Approval')
def non_teaching_vc_promotion_approval():
    perm = request.page_perms
    status_filter = (request.args.get('status_filter') or 'P').strip()

    if request.method == 'POST' and perm.get('AllowUpdate'):
        row_id = request.form.get('row_id')
        new_status = request.form.get('new_status')
        try:
            _ok, _cat, _msg = NonTeachingPromotionModel.set_vc_approval_status(row_id, new_status)
            flash(_msg, _cat)
        except Exception as e:
            flash(f'Error: {str(e)}', 'danger')
        return redirect(url_for('establishment.non_teaching_vc_promotion_approval', status_filter=status_filter))

    from app.security import is_portal_admin, safe_str
    scope_emp = None if is_portal_admin(session.get('user_id')) else safe_str(session.get('emp_id'), 20)
    rows = NonTeachingPromotionModel.list_vc_approval(status_filter if status_filter != '0' else None, limit=100, approver_emp_id=scope_emp)
    return render_template(
        'establishment/non_teaching_vc_promotion_approval.html',
        perm=perm,
        rows=rows,
        status_filter=status_filter,
    )

# Register all 12 extended Establishment live-parity routes (Masters, Transactions, Reports)
from app.blueprints.establishment_ext import register_establishment_ext_routes
register_establishment_ext_routes(establishment_bp, permission_required)


@establishment_bp.route('/dashboard')
def dashboard():
    if 'user_id' not in session:
        return redirect(url_for('auth.login'))
    session['current_module_id'] = '72'
    session['ui_mode'] = 'standard'
    from app.models.dashboard_scope import DashboardScopeModel
    scope = DashboardScopeModel.resolve(session.get('user_id'), session.get('emp_id'), session.get('selected_loc'))
    role = scope['role']

    if role == 'university':
        controlling_offices = DB.fetch_all("""
            SELECT pk_Controllid AS id, LTRIM(RTRIM(description)) AS name
            FROM SAL_ControllingOffice_Mst
            ORDER BY LTRIM(RTRIM(description))
        """) or []
        departments = DB.fetch_all("""
            SELECT pk_deptid AS id, LTRIM(RTRIM(description)) AS name
            FROM Department_Mst
            ORDER BY LTRIM(RTRIM(description))
        """) or []
    else:
        c_ids = scope.get('controlling_ids') or []
        controlling_offices = DB.fetch_all(
            f"SELECT pk_Controllid AS id, LTRIM(RTRIM(description)) AS name FROM SAL_ControllingOffice_Mst WHERE pk_Controllid IN ({','.join(['?'] * len(c_ids))}) ORDER BY LTRIM(RTRIM(description))",
            c_ids,
        ) if c_ids and role not in ('hod', 'teacher') else []
        d_ids = scope.get('hr_dept_ids') or []
        departments = DB.fetch_all(
            f"SELECT pk_deptid AS id, LTRIM(RTRIM(description)) AS name FROM Department_Mst WHERE pk_deptid IN ({','.join(['?'] * len(d_ids))}) ORDER BY LTRIM(RTRIM(description))",
            d_ids,
        ) if d_ids and role == 'hod' else []
    natures = DB.fetch_all("""
        SELECT pk_natureid AS id, LTRIM(RTRIM(nature)) AS name
        FROM SAL_Nature_Mst
        ORDER BY LTRIM(RTRIM(nature))
    """) or []
    return render_template(
        'establishment/dashboard.html',
        controlling_offices=controlling_offices,
        departments=departments,
        natures=natures,
        dash_scope=scope,
    )


@establishment_bp.route('/api/dashboard_stats')
def dashboard_stats_api():
    if 'user_id' not in session:
        return jsonify({'error': 'Unauthorized'}), 401

    from app.models.dashboard_scope import DashboardScopeModel
    scope = DashboardScopeModel.resolve(session.get('user_id'), session.get('emp_id'), session.get('selected_loc'))
    role = scope['role']

    ctrl_id = (request.args.get('ctrl_id') or '').strip()
    dept_id = (request.args.get('dept_id') or '').strip()
    nature_id = (request.args.get('nature_id') or '').strip()
    status = (request.args.get('status') or 'active').strip().lower()

    if role != 'university':
        if ctrl_id and ctrl_id not in (scope.get('controlling_ids') or []):
            ctrl_id = ''
        if dept_id and dept_id not in (scope.get('hr_dept_ids') or []):
            dept_id = ''

    from app.cache import data_cache
    cache_key = ('est_dash_stats_v2', scope['cache_tag'], ctrl_id, dept_id, nature_id, status)
    cached_payload, hit = data_cache.get(cache_key)
    if hit:
        return jsonify(cached_payload)

    where = ["1=1"]
    params = []
    if status == 'active':
        where.append("ISNULL(E.employeeleftstatus, 'N') = 'N'")
    elif status == 'left':
        where.append("E.employeeleftstatus = 'Y'")

    # Server-side role scoping (OWASP A01)
    if role == 'teacher':
        if scope.get('emp_id'):
            where.append("E.pk_empid = ?")
            params.append(scope['emp_id'])
        else:
            where.append("1=0")
    elif role == 'hod':
        d_ids = scope.get('hr_dept_ids') or []
        if d_ids:
            where.append(f"E.fk_deptid IN ({','.join(['?'] * len(d_ids))})")
            params.extend(d_ids)
        else:
            where.append("1=0")
    elif role in ('dean', 'dean_pgs', 'office_loc'):
        c_conds = []
        if scope.get('loc_id'):
            c_conds.append("E.fk_locid = ?")
            params.append(scope['loc_id'])
        if scope.get('controlling_ids'):
            c_conds.append(f"DDO.fk_Controllid IN ({','.join(['?'] * len(scope['controlling_ids']))})")
            params.extend(scope['controlling_ids'])
        where.append(f"({' OR '.join(c_conds)})" if c_conds else "1=0")

    if ctrl_id:
        where.append("DDO.fk_Controllid = ?")
        params.append(ctrl_id)
    if dept_id:
        where.append("E.fk_deptid = ?")
        params.append(dept_id)
    if nature_id:
        where.append("E.fk_natureid = ?")
        params.append(nature_id)

    w_sql = " AND ".join(where)
    base_from = """
        FROM SAL_Employee_Mst E
        LEFT JOIN SAL_EmployeeOther_Details O ON E.pk_empid = O.fk_empid
        LEFT JOIN SAL_Designation_Mst DG ON E.fk_desgid = DG.pk_desgid
        LEFT JOIN SAL_Class_Mst CL ON DG.fk_classId = CL.pk_classid
        LEFT JOIN SAL_Nature_Mst N ON E.fk_natureid = N.pk_natureid
        LEFT JOIN SAL_Category_Mst CAT ON O.fk_catid = CAT.pk_catid
        LEFT JOIN Department_Mst D ON E.fk_deptid = D.pk_deptid
        LEFT JOIN DDO_Mst DDO ON E.fk_ddoid = DDO.pk_ddoid
        LEFT JOIN SAL_ControllingOffice_Mst CO ON DDO.fk_Controllid = CO.pk_Controllid
    """

    kpi_row = DB.fetch_one(f"""
        SELECT
            COUNT(*) AS filtered_total,
            SUM(CASE WHEN ISNULL(DG.isteaching, 0) = 1 THEN 1 ELSE 0 END) AS teaching,
            SUM(CASE WHEN ISNULL(DG.isteaching, 0) = 0 THEN 1 ELSE 0 END) AS non_teaching,
            SUM(CASE WHEN UPPER(LTRIM(RTRIM(ISNULL(O.gender, '')))) = 'M' THEN 1 ELSE 0 END) AS male,
            SUM(CASE WHEN UPPER(LTRIM(RTRIM(ISNULL(O.gender, '')))) = 'F' THEN 1 ELSE 0 END) AS female,
            SUM(CASE WHEN UPPER(LTRIM(RTRIM(ISNULL(N.nature, '')))) = 'PERMANENT' THEN 1 ELSE 0 END) AS permanent,
            SUM(CASE WHEN O.dateofretirement IS NOT NULL AND YEAR(O.dateofretirement) IN (YEAR(GETDATE()), YEAR(GETDATE()) + 1) THEN 1 ELSE 0 END) AS retiring_2yr,
            COUNT(DISTINCT D.pk_deptid) AS dept_count,
            COUNT(DISTINCT CO.pk_Controllid) AS ctrl_count
        {base_from}
        WHERE {w_sql}
    """, params) or {}

    overall = DB.fetch_one("""
        SELECT
            COUNT(*) AS all_total,
            SUM(CASE WHEN ISNULL(employeeleftstatus, 'N') = 'N' THEN 1 ELSE 0 END) AS active_total,
            SUM(CASE WHEN employeeleftstatus = 'Y' THEN 1 ELSE 0 END) AS left_total
        FROM SAL_Employee_Mst
    """) or {}

    filtered_total = int(kpi_row.get('filtered_total') or 0)
    permanent = int(kpi_row.get('permanent') or 0)
    kpi = {
        'filtered_total': filtered_total,
        'all_total': int(overall.get('all_total') or 0),
        'active_total': int(overall.get('active_total') or 0),
        'left_total': int(overall.get('left_total') or 0),
        'teaching': int(kpi_row.get('teaching') or 0),
        'non_teaching': int(kpi_row.get('non_teaching') or 0),
        'male': int(kpi_row.get('male') or 0),
        'female': int(kpi_row.get('female') or 0),
        'permanent': permanent,
        'other_nature': max(0, filtered_total - permanent),
        'retiring_2yr': int(kpi_row.get('retiring_2yr') or 0),
        'dept_count': int(kpi_row.get('dept_count') or 0),
        'ctrl_count': int(kpi_row.get('ctrl_count') or 0),
    }

    office_rows = DB.fetch_all(f"""
        SELECT TOP 12
            ISNULL(NULLIF(LTRIM(RTRIM(CO.description)), ''), 'Unspecified') AS office,
            SUM(CASE WHEN ISNULL(DG.isteaching, 0) = 1 THEN 1 ELSE 0 END) AS teaching,
            SUM(CASE WHEN ISNULL(DG.isteaching, 0) = 0 THEN 1 ELSE 0 END) AS non_teaching,
            SUM(CASE WHEN UPPER(LTRIM(RTRIM(ISNULL(O.gender, '')))) = 'M' THEN 1 ELSE 0 END) AS male,
            SUM(CASE WHEN UPPER(LTRIM(RTRIM(ISNULL(O.gender, '')))) = 'F' THEN 1 ELSE 0 END) AS female,
            SUM(CASE WHEN UPPER(LTRIM(RTRIM(ISNULL(N.nature, '')))) = 'PERMANENT' THEN 1 ELSE 0 END) AS permanent,
            COUNT(*) AS total
        {base_from}
        WHERE {w_sql}
        GROUP BY ISNULL(NULLIF(LTRIM(RTRIM(CO.description)), ''), 'Unspecified')
        ORDER BY total DESC
    """, params) or []

    class_rows = DB.fetch_all(f"""
        SELECT
            ISNULL(NULLIF(LTRIM(RTRIM(CL.classname)), ''), 'Unspecified') AS name,
            COUNT(*) AS cnt
        {base_from}
        WHERE {w_sql}
        GROUP BY ISNULL(NULLIF(LTRIM(RTRIM(CL.classname)), ''), 'Unspecified')
        ORDER BY cnt DESC
    """, params) or []

    cat_rows = DB.fetch_all(f"""
        SELECT
            ISNULL(NULLIF(LTRIM(RTRIM(CAT.category)), ''), 'Unspecified') AS name,
            COUNT(*) AS cnt
        {base_from}
        WHERE {w_sql}
        GROUP BY ISNULL(NULLIF(LTRIM(RTRIM(CAT.category)), ''), 'Unspecified')
        ORDER BY cnt DESC
    """, params) or []

    nature_rows = DB.fetch_all(f"""
        SELECT TOP 10
            ISNULL(NULLIF(LTRIM(RTRIM(N.nature)), ''), 'Unspecified') AS name,
            COUNT(*) AS cnt
        {base_from}
        WHERE {w_sql}
        GROUP BY ISNULL(NULLIF(LTRIM(RTRIM(N.nature)), ''), 'Unspecified')
        ORDER BY cnt DESC
    """, params) or []

    dept_rows = DB.fetch_all(f"""
        SELECT TOP 10
            ISNULL(NULLIF(LTRIM(RTRIM(D.description)), ''), 'Unspecified') AS dept,
            SUM(CASE WHEN UPPER(LTRIM(RTRIM(ISNULL(O.gender, '')))) = 'M' THEN 1 ELSE 0 END) AS male,
            SUM(CASE WHEN UPPER(LTRIM(RTRIM(ISNULL(O.gender, '')))) = 'F' THEN 1 ELSE 0 END) AS female,
            COUNT(*) AS total
        {base_from}
        WHERE {w_sql}
        GROUP BY ISNULL(NULLIF(LTRIM(RTRIM(D.description)), ''), 'Unspecified')
        ORDER BY total DESC
    """, params) or []

    # Retirement forecast across 2025-2032 for active filtered scope
    ret_where = [w for w in where if "employeeleftstatus" not in w]
    ret_where.append("ISNULL(E.employeeleftstatus, 'N') = 'N'")
    ret_where.append("O.dateofretirement IS NOT NULL")
    ret_where.append("YEAR(O.dateofretirement) BETWEEN 2025 AND 2032")
    ret_rows = DB.fetch_all(f"""
        SELECT YEAR(O.dateofretirement) AS yr, COUNT(*) AS cnt
        {base_from}
        WHERE {' AND '.join(ret_where)}
        GROUP BY YEAR(O.dateofretirement)
        ORDER BY yr
    """, params) or []

    payload = {
        'kpi': kpi,
        'office_wise': [
            {
                'office': r['office'],
                'teaching': int(r['teaching'] or 0),
                'non_teaching': int(r['non_teaching'] or 0),
                'male': int(r['male'] or 0),
                'female': int(r['female'] or 0),
                'permanent': int(r['permanent'] or 0),
                'total': int(r['total'] or 0),
            } for r in office_rows
        ],
        'class_wise': [{'name': r['name'], 'count': int(r['cnt'] or 0)} for r in class_rows],
        'category_wise': [{'name': r['name'], 'count': int(r['cnt'] or 0)} for r in cat_rows],
        'nature_wise': [{'name': r['name'], 'count': int(r['cnt'] or 0)} for r in nature_rows],
        'dept_wise': [
            {
                'dept': r['dept'],
                'male': int(r['male'] or 0),
                'female': int(r['female'] or 0),
                'total': int(r['total'] or 0),
            } for r in dept_rows
        ],
        'retirement_trend': [{'year': str(r['yr']), 'count': int(r['cnt'] or 0)} for r in ret_rows],
    }
    data_cache.set(cache_key, payload, ttl=60.0)
    return jsonify(payload)
