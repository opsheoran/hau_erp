import os
from datetime import datetime
from functools import wraps
from flask import Blueprint, render_template, request, redirect, url_for, flash, session, make_response
from app.db import DB
from app.models import NavModel, SARModel
from app.models.establishment_ext import EstablishmentExtModel, SAR_ACTIVITY_TYPES
from app.security import is_portal_admin, safe_filename, safe_int, safe_str

sar_admin_bp = Blueprint('sar_admin', __name__)

# Exact live menu hierarchy captured from https://hauiums.in/UMM/Admin_Home.aspx?MID=ODE= (Module 81)
SAR_ADMIN_MENU_CONFIG = {
    'Masters': {
        'Masters': {
            'Masters': [
                'Category Master',
                'Activity Master',
                'Employee Master',
                'Grade Master',
            ]
        }
    },
    'Transactions': {
        'Transactions': {
            'Transactions': [
                'SAR Admin Transaction',
            ]
        }
    }
}


def _check_sar_admin_perm(page_caption, fallback_caption=None):
    uid = session.get('user_id')
    if not uid:
        return None
    if is_portal_admin(uid):
        return {'AllowView': 1, 'AllowAdd': 1, 'AllowUpdate': 1, 'AllowDelete': 1}
    loc_id = session.get('selected_loc') or ''
    for cap in (page_caption, fallback_caption):
        if not cap:
            continue
        p = NavModel.check_permission(uid, loc_id, cap)
        if p and p.get('AllowView'):
            return p
    return None


def _sar_perm(page_caption, fallback_caption=None):
    def decorator(f):
        @wraps(f)
        def wrapped(*args, **kwargs):
            if 'user_id' not in session:
                return redirect(url_for('auth.login'))
            perm = _check_sar_admin_perm(page_caption, fallback_caption)
            if not perm:
                flash('You do not have permission to access this SAR Module page.', 'danger')
                return redirect(url_for('main.index'))
            request.page_perms = perm
            return f(*args, **kwargs)
        return wrapped
    return decorator


@sar_admin_bp.before_request
def ensure_sar_admin_module():
    if 'user_id' not in session:
        return redirect(url_for('auth.login'))
    session['current_module_id'] = 81
    session['ui_mode'] = 'standard'


def _make_pagination(page, total, per_page=15):
    total_pages = max(1, (total + per_page - 1) // per_page)
    return {
        'page': page, 'per_page': per_page, 'total': total, 'total_pages': total_pages,
        'has_prev': page > 1, 'has_next': page < total_pages,
    }


@sar_admin_bp.route('/category_master', methods=['GET', 'POST'])
@_sar_perm('Category Master', 'SAR Category Master')
def category_master():
    perm = request.page_perms
    if request.method == 'POST':
        act = (request.form.get('action') or 'SAVE').strip().upper()
        if act == 'RESET':
            return redirect(url_for('sar_admin.category_master'))
        if act == 'DELETE':
            if not perm.get('AllowDelete'):
                flash('Delete permission denied.', 'danger')
            else:
                EstablishmentExtModel.delete_sar_category(request.form.get('delete_id'))
                flash('SAR Category deleted.', 'success')
            return redirect(url_for('sar_admin.category_master'))
        if not (perm.get('AllowAdd') or perm.get('AllowUpdate')):
            flash('Permission denied.', 'danger')
            return redirect(url_for('sar_admin.category_master'))
        try:
            EstablishmentExtModel.save_sar_category(request.form)
            flash('SAR Category saved successfully.', 'success')
        except ValueError as ve:
            flash(str(ve), 'warning')
        except Exception:
            flash('Unable to save SAR Category.', 'danger')
        return redirect(url_for('sar_admin.category_master'))

    categories = EstablishmentExtModel.get_sar_categories()
    edit_id = safe_int(request.args.get('edit_id'), 0)
    edit_data = EstablishmentExtModel.get_sar_category_by_id(edit_id) if edit_id else None
    designations = DB.fetch_all("SELECT pk_desgid as id, designation as name FROM SAL_Designation_Mst ORDER BY designation")
    return render_template('establishment/sar_category_master.html',
                           categories=categories, edit_data=edit_data, designations=designations, perm=perm)


@sar_admin_bp.route('/activity_master', methods=['GET', 'POST'])
@_sar_perm('Activity Master', 'SAR Activity Master')
def activity_master():
    perm = request.page_perms
    if request.method == 'POST':
        act = (request.form.get('action') or 'SAVE').strip().upper()
        if act == 'RESET':
            return redirect(url_for('sar_admin.activity_master'))
        if act == 'DELETE':
            if not perm.get('AllowDelete'):
                flash('Delete permission denied.', 'danger')
            else:
                EstablishmentExtModel.delete_sar_activity(request.form.get('delete_id'))
                flash('SAR Activity deleted.', 'success')
            return redirect(url_for('sar_admin.activity_master'))
        if not (perm.get('AllowAdd') or perm.get('AllowUpdate')):
            flash('Permission denied.', 'danger')
            return redirect(url_for('sar_admin.activity_master'))
        try:
            EstablishmentExtModel.save_sar_activity(request.form)
            flash('SAR Activity saved successfully.', 'success')
        except ValueError as ve:
            flash(str(ve), 'warning')
        except Exception:
            flash('Unable to save SAR Activity.', 'danger')
        return redirect(url_for('sar_admin.activity_master'))

    rows = EstablishmentExtModel.get_sar_activities()
    categories = DB.fetch_all("SELECT pk_categoryid as id, description as name FROM SAR_Category_Mst ORDER BY description")
    edit_id = safe_int(request.args.get('edit_id'), 0)
    edit_data = EstablishmentExtModel.get_sar_activity_by_id(edit_id) if edit_id else None
    return render_template('establishment/sar_activity_master.html',
                           rows=rows, categories=categories, act_types=SAR_ACTIVITY_TYPES, edit_data=edit_data, perm=perm)


@sar_admin_bp.route('/grade_master', methods=['GET', 'POST'])
@_sar_perm('Grade Master', 'SAR Grade Master')
def grade_master():
    perm = request.page_perms
    if request.method == 'POST':
        act = (request.form.get('action') or 'SAVE').strip().upper()
        if act == 'RESET':
            return redirect(url_for('sar_admin.grade_master'))
        if act == 'DELETE':
            if not perm.get('AllowDelete'):
                flash('Delete permission denied.', 'danger')
            else:
                EstablishmentExtModel.delete_sar_grade(request.form.get('delete_id'))
                flash('SAR Grade deleted.', 'success')
            return redirect(url_for('sar_admin.grade_master'))
        if not (perm.get('AllowAdd') or perm.get('AllowUpdate')):
            flash('Permission denied.', 'danger')
            return redirect(url_for('sar_admin.grade_master'))
        try:
            EstablishmentExtModel.save_sar_grade(request.form)
            flash('SAR Grade saved successfully.', 'success')
        except ValueError as ve:
            flash(str(ve), 'warning')
        except Exception:
            flash('Unable to save SAR Grade.', 'danger')
        return redirect(url_for('sar_admin.grade_master'))

    rows = EstablishmentExtModel.get_sar_grades()
    edit_id = safe_int(request.args.get('edit_id'), 0)
    edit_data = EstablishmentExtModel.get_sar_grade_by_id(edit_id) if edit_id else None
    return render_template('establishment/sar_grade_master.html', rows=rows, edit_data=edit_data, perm=perm)


@sar_admin_bp.route('/employee_master', methods=['GET', 'POST'])
@_sar_perm('Employee Master', 'SAR Employee Master')
def employee_master():
    perm = request.page_perms
    user_id = session['user_id']
    if request.method == 'POST':
        act = (request.form.get('action') or 'SAVE').strip().upper()
        if act == 'RESET':
            return redirect(url_for('sar_admin.employee_master'))
        if act == 'DELETE':
            if not perm.get('AllowDelete'):
                flash('Delete permission denied.', 'danger')
            else:
                EstablishmentExtModel.delete_sar_employee(request.form.get('delete_id'))
                flash('SAR Employee mapping deleted.', 'success')
            return redirect(url_for('sar_admin.employee_master'))
        if not (perm.get('AllowAdd') or perm.get('AllowUpdate')):
            flash('Permission denied.', 'danger')
            return redirect(url_for('sar_admin.employee_master'))
        uploaded_filename = None
        sar_file = request.files.get('sar_file')
        if sar_file and sar_file.filename:
            uploaded_filename = safe_filename(f"SAR_{datetime.now().strftime('%Y%m%d%H%M%S')}_{sar_file.filename}")
            upload_dir = os.path.join('app', 'static', 'uploads', 'sar_files')
            os.makedirs(upload_dir, exist_ok=True)
            sar_file.save(os.path.join(upload_dir, uploaded_filename))
        try:
            EstablishmentExtModel.save_sar_employee(request.form, user_id, uploaded_filename=uploaded_filename)
            flash('SAR Employee Master saved successfully.', 'success')
        except ValueError as ve:
            flash(str(ve), 'warning')
        except Exception as ex:
            flash(f'Unable to save SAR Employee mapping: {str(ex)}', 'danger')
        return redirect(url_for('sar_admin.employee_master'))

    f_ddo = safe_str(request.args.get('f_ddo'), 30)
    f_fin = safe_str(request.args.get('f_fin'), 20)
    f_cat = safe_str(request.args.get('f_cat'), 10)
    f_search = safe_str(request.args.get('f_search'), 100)
    page = safe_int(request.args.get('page'), 1, 1, 1000)

    rows, total = EstablishmentExtModel.get_sar_employees(
        ddo_id=f_ddo or None, fin_id=f_fin or None, cat_id=f_cat or None,
        search=f_search or None, page=page, per_page=15
    )
    pagination = _make_pagination(page, total, 15)
    edit_id = safe_int(request.args.get('edit_id'), 0)
    edit_data = EstablishmentExtModel.get_sar_employee_by_id(edit_id) if edit_id else None

    ddos = DB.fetch_all("""
        SELECT pk_ddoid as id,
               CASE WHEN ISNULL(Code, '') <> '' THEN '[ ' + Code + ' ] ' + Description ELSE Description END as name
        FROM DDO_Mst ORDER BY Code, Description
    """)
    fin_years = DB.fetch_all("""
        SELECT pk_finid as id,
               CAST(YEAR(date1) AS VARCHAR) + ' -- ' + CAST(YEAR(date2) AS VARCHAR) as name,
               ISNULL(active, 'N') as active
        FROM SAL_Financial_Year ORDER BY date1 ASC
    """)
    default_fin = next((fy['id'] for fy in fin_years if str(fy.get('active')).upper() == 'Y'), '')
    if not default_fin and fin_years:
        default_fin = fin_years[-1]['id']
    categories = DB.fetch_all("SELECT pk_categoryid as id, description as name FROM SAR_Category_Mst ORDER BY description")
    employees = DB.fetch_all("""
        SELECT pk_empid as id, empname + ' | ' + empcode as name
        FROM SAL_Employee_Mst WHERE employeeleftstatus = 'N' ORDER BY empname
    """)
    return render_template('establishment/sar_employee_master.html',
                           rows=rows, pagination=pagination, edit_data=edit_data,
                           ddos=ddos, fin_years=fin_years, default_fin=default_fin,
                           categories=categories, employees=employees,
                           filters={'f_ddo': f_ddo, 'f_fin': f_fin, 'f_cat': f_cat, 'f_search': f_search},
                           perm=perm)


@sar_admin_bp.route('/admin_transaction', methods=['GET', 'POST'])
@_sar_perm('SAR Admin Transaction', 'SAR/ACR Admin Transaction')
def admin_transaction():
    perm = request.page_perms
    category = request.args.get('category', 'T')
    session_id = request.args.get('session_id')
    dept_id = request.args.get('dept_id')
    sar_data = SARModel.get_sar_lists(category, fin_id=session_id, dept_id=dept_id)
    lookups = {
        'sessions': DB.fetch_all("SELECT pk_finid as id, CAST(YEAR(date1) AS varchar) + '-' + CAST(YEAR(date2) AS varchar) as name FROM SAL_Financial_Year ORDER BY date1 DESC"),
        'departments': DB.fetch_all("SELECT pk_deptid, description as dept_name FROM Department_Mst ORDER BY description"),
        'categories': [
            {'id': 'T', 'name': 'Teaching'},
            {'id': 'N', 'name': 'Non Teaching'},
            {'id': 'F', 'name': 'Fourth Class'},
        ]
    }
    return render_template('establishment/sar_admin_transaction.html',
                           sar_data=sar_data, category=category, lookups=lookups, perm=perm)


@sar_admin_bp.route('/details/<int:sar_id>')
@_sar_perm('SAR Admin Transaction', 'SAR/ACR Admin Transaction')
def sar_details(sar_id):
    from app.models.portal_ext import PortalExtModel
    dossier = PortalExtModel.get_sar_full_dossier(sar_id)
    if not dossier:
        return "<div style='color:red; text-align:center; padding:20px;'>No SAR details found for this record.</div>", 404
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
        resp = make_response(buf.getvalue())
        resp.headers['Content-Type'] = 'application/pdf'
        resp.headers['Content-Disposition'] = f'inline; filename="SAR_Employee_Detail_{sar_id}.pdf"'
        return resp
    return render_template('establishment/sar_details_popup.html', dossier=dossier, main=mst)
