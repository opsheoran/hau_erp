import os
from datetime import datetime
from functools import wraps
from flask import Blueprint, render_template, request, redirect, url_for, flash, session, make_response
from app.db import DB
from app.models import NavModel, SARModel
from app.models.establishment_ext import EstablishmentExtModel, SAR_ACTIVITY_TYPES
from app.security import is_portal_admin, safe_filename, safe_int, safe_str
from app.utils import get_pagination_range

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
        redir_ddo = safe_str(request.args.get('ddo_id') or request.form.get('ret_ddo') or request.form.get('fk_ddoid'), 30)
        redir_fin = safe_str(request.args.get('fin_id') or request.form.get('ret_fin') or request.form.get('fk_finid'), 20)
        redir_cat = safe_str(request.args.get('cat_id') or request.form.get('ret_cat'), 10)
        redir_page = safe_int(request.args.get('page'), 1, 1, 1000)
        rargs = {'ddo_id': redir_ddo, 'fin_id': redir_fin, 'page': redir_page}
        if redir_cat:
            rargs['cat_id'] = redir_cat
        if act == 'DELETE':
            if not perm.get('AllowDelete'):
                flash('Delete permission denied.', 'danger')
            else:
                EstablishmentExtModel.delete_sar_employee(request.form.get('delete_id'))
                flash('SAR Employee mapping deleted.', 'success')
            return redirect(url_for('sar_admin.employee_master', **rargs))
        if not (perm.get('AllowAdd') or perm.get('AllowUpdate')):
            flash('Permission denied.', 'danger')
            return redirect(url_for('sar_admin.employee_master', **rargs))
        try:
            EstablishmentExtModel.save_sar_employee(request.form, user_id)
            flash('SAR Employee Master saved successfully.', 'success')
        except ValueError as ve:
            flash(str(ve), 'warning')
        except Exception:
            flash('Unable to save SAR Employee mapping.', 'danger')
        return redirect(url_for('sar_admin.employee_master', **rargs))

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
    default_ddo = 'VC-37'
    sel_loc = (session.get('selected_loc') or '').strip()
    if sel_loc:
        loc_ddo = DB.fetch_scalar("SELECT TOP 1 fk_ddoid FROM DDO_Loc_Mapping WHERE fk_locid = ?", [sel_loc])
        if loc_ddo:
            default_ddo = str(loc_ddo).strip()

    edit_id = safe_int(request.args.get('edit_id'), 0)
    edit_data = EstablishmentExtModel.get_sar_employee_by_id(edit_id) if edit_id else None

    sel_ddo = safe_str(request.args.get('ddo_id'), 30) or (str(edit_data['fk_ddoid']) if edit_data and edit_data.get('fk_ddoid') else default_ddo)
    sel_fin = safe_str(request.args.get('fin_id'), 20) or (str(edit_data['fk_finid']) if edit_data and edit_data.get('fk_finid') else default_fin)
    sel_cat = safe_str(request.args.get('cat_id'), 10) or (str(edit_data['fk_categoryid']) if edit_data and edit_data.get('fk_categoryid') else '')
    page = safe_int(request.args.get('page'), 1, 1, 1000)

    rows, total = EstablishmentExtModel.get_sar_employees(
        ddo_id=sel_ddo or None, fin_id=sel_fin or None, cat_id=sel_cat or None,
        page=page, per_page=10
    )
    pagination = _make_pagination(page, total, 10)
    page_range = get_pagination_range(pagination['page'], pagination['total_pages'])
    categories = DB.fetch_all("SELECT pk_categoryid as id, description as name FROM SAR_Category_Mst ORDER BY description")
    ddo_employees = EstablishmentExtModel.get_sar_ddo_employees(
        ddo_id=sel_ddo, cat_id=sel_cat,
        include_emp_id=edit_data['fk_empid'] if edit_data else None,
    )
    officers = EstablishmentExtModel.get_all_sar_officers()
    return render_template('establishment/sar_employee_master.html',
                           rows=rows, pagination=pagination, page_range=page_range,
                           edit_data=edit_data, ddos=ddos, fin_years=fin_years,
                           categories=categories, ddo_employees=ddo_employees, officers=officers,
                           sel_ddo=sel_ddo, sel_fin=sel_fin, sel_cat=sel_cat, perm=perm)


@sar_admin_bp.route('/admin_transaction', methods=['GET', 'POST'])
@_sar_perm('SAR Admin Transaction', 'SAR/ACR Admin Transaction')
def admin_transaction():
    from app.security import safe_int
    from app.blueprints.establishment import _paginate_list
    perm = request.page_perms
    category = (request.args.get('category') or '').strip().upper()
    if category not in ('T', 'N', 'F'):
        category = ''
    session_id = request.args.get('session_id')
    dept_id = request.args.get('dept_id')
    sar_data = {'to_report': [], 'to_forward': [], 'to_accept': [], 'submitted': []}
    pagers = {}
    if category:
        raw = SARModel.get_sar_lists(category, fin_id=session_id, dept_id=dept_id)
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
    return render_template('establishment/sar_admin_transaction.html',
                           sar_data=sar_data, pagers=pagers, category=category, lookups=lookups, perm=perm)


def can_view_sar_admin_dossier(dossier):
    """
    Live SAR_Admin_Transaction.aspx binds the View popup using the logged-in
    officer's real emp_id against the SAR's reporting/reviewing/accepting chain.
    System accounts without a real employee profile (e.g. hauadmin, even if
    portal_emp_emulated was set on Employee Portal) or users outside this SAR's
    approval chain cannot view confidential teacher SAR contents — live renders
    the blank supervisory form with 'There is no row at position 0.'.
    """
    if session.get('portal_emp_emulated'):
        return False
    emp_id = (session.get('emp_id') or '').strip()
    if not emp_id or not dossier:
        return False
    mst = dossier.get('mst') or {}
    if str(mst.get('fk_empid') or '').strip() == emp_id:
        return True
    for fld in ('fk_empid1', 'fk_empid2', 'fk_empid3', 'fk_empid4', 'fk_empid5'):
        if str(mst.get(fld) or '').strip() == emp_id:
            return True
    for t in (dossier.get('trns') or []):
        if str(t.get('fk_approverid') or '').strip() == emp_id:
            return True
    return False


@sar_admin_bp.route('/details/<int:sar_id>')
@_sar_perm('SAR Admin Transaction', 'SAR/ACR Admin Transaction')
def sar_details(sar_id):
    from app.models.portal_ext import PortalExtModel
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


def _has_sar_module_access():
    uid = session.get('user_id')
    if not uid:
        return False
    if is_portal_admin(uid):
        return True
    loc_id = session.get('selected_loc') or ''
    for cap in ('Category Master', 'Activity Master', 'Employee Master', 'Grade Master', 'SAR Admin Transaction'):
        p = NavModel.check_permission(uid, loc_id, cap)
        if p and p.get('AllowView'):
            return True
    return False


# ==============================================================================
# SAR MODULE ANALYTICS DASHBOARD (Module 81)
# ==============================================================================

@sar_admin_bp.route('/')
@sar_admin_bp.route('/dashboard')
def dashboard():
    if not _has_sar_module_access():
        flash('You do not have permission to access the SAR Module.', 'danger')
        return redirect(url_for('main.index'))
    fin_years = DB.fetch_all("""
        SELECT DISTINCT e.fk_finid AS id,
               ISNULL(CAST(f.Lyear - 1 AS varchar) + '-' + CAST(f.Lyear AS varchar), e.fk_finid) AS name,
               ISNULL(f.Lyear, 0) AS yr
        FROM SAR_Employee_Mst e
        LEFT JOIN SAL_Financial_Year f ON e.fk_finid = f.pk_finid
        WHERE e.fk_finid IS NOT NULL
        ORDER BY yr DESC
    """)
    categories = DB.fetch_all("SELECT pk_categoryid AS id, LTRIM(RTRIM(description)) AS name FROM SAR_Category_Mst ORDER BY description")
    default_fin = fin_years[0]['id'] if fin_years else ''
    return render_template('sar_admin/dashboard.html', fin_years=fin_years, categories=categories, default_fin=default_fin)


@sar_admin_bp.route('/api/dashboard_stats')
def api_sar_dashboard_stats():
    from flask import jsonify
    from app.cache import data_cache
    if not _has_sar_module_access():
        return jsonify({'error': 'Forbidden'}), 403
    fin_id = safe_str(request.args.get('fin_id'), 20)
    cat_id = safe_int(request.args.get('cat_id'), 0)

    cache_key = ('sar_dash_v1', fin_id, cat_id)
    cached, hit = data_cache.get(cache_key)
    if hit:
        return jsonify(cached)

    where = ["1=1"]
    params = []
    if fin_id:
        where.append("e.fk_finid = ?")
        params.append(fin_id)
    if cat_id:
        where.append("e.fk_categoryid = ?")
        params.append(cat_id)
    w_sql = " AND ".join(where)

    total_sar = DB.fetch_scalar(f"SELECT COUNT(*) FROM SAR_Employee_Mst e WHERE {w_sql}", params) or 0
    unique_emp = DB.fetch_scalar(f"SELECT COUNT(DISTINCT e.fk_empid) FROM SAR_Employee_Mst e WHERE {w_sql}", params) or 0
    nt_cnt = DB.fetch_scalar(f"""
        SELECT COUNT(*) FROM SAR_NonTeaching_Employee nt
        INNER JOIN SAR_Employee_Mst e ON nt.fk_sarid = e.pk_sarid
        WHERE {w_sql}
    """, params) or 0

    txn_rows = DB.fetch_all(f"""
        SELECT ISNULL(t.Status, 'Pending') AS st, COUNT(*) AS cnt
        FROM SAR_Emp_Transaction_Details t
        INNER JOIN SAR_Employee_Mst e ON t.fk_sarid = e.pk_sarid
        WHERE {w_sql}
        GROUP BY t.Status
    """, params)
    st_map = {str(r['st']).strip().lower(): int(r['cnt'] or 0) for r in txn_rows}
    ok_txn = st_map.get('success', 0)
    pend_txn = st_map.get('pending', 0)

    # Academic activity volumes (overall across SAR tables)
    c_courses = DB.fetch_scalar("SELECT COUNT(*) FROM SAR_Employee_Courses") or 0
    c_research = DB.fetch_scalar("SELECT COUNT(*) FROM SAR_Employee_Research") or 0
    c_ext = DB.fetch_scalar("SELECT COUNT(*) FROM SAR_Employee_Extension") or 0
    c_pub = DB.fetch_scalar("SELECT COUNT(*) FROM SAR_Employee_PublicationNASS") or 0
    c_cmerib = DB.fetch_scalar("SELECT COUNT(*) FROM SAR_Employee_CMERIB") or 0
    c_nissw = DB.fetch_scalar("SELECT COUNT(*) FROM SAR_Employee_NISSW") or 0

    # FY trend
    fy_rows = DB.fetch_all("""
        SELECT TOP 8
            ISNULL(CAST(f.Lyear - 1 AS varchar) + '-' + RIGHT(CAST(f.Lyear AS varchar), 2), e.fk_finid) AS fy_lbl,
            ISNULL(f.Lyear, 0) AS yr,
            COUNT(*) AS cnt
        FROM SAR_Employee_Mst e
        LEFT JOIN SAL_Financial_Year f ON e.fk_finid = f.pk_finid
        WHERE e.fk_finid IS NOT NULL
        GROUP BY e.fk_finid, f.Lyear
        ORDER BY yr DESC
    """)
    fy_rows = list(reversed(fy_rows))

    # Category split
    cat_rows = DB.fetch_all(f"""
        SELECT LTRIM(RTRIM(ISNULL(c.description, 'Other'))) AS name, COUNT(*) AS cnt
        FROM SAR_Employee_Mst e
        LEFT JOIN SAR_Category_Mst c ON e.fk_categoryid = c.pk_categoryid
        WHERE {w_sql}
        GROUP BY c.description ORDER BY cnt DESC
    """, params)

    # Grade distribution
    grade_rows = DB.fetch_all(f"""
        SELECT LTRIM(RTRIM(ISNULL(g.description, 'Ungraded'))) AS name, COUNT(*) AS cnt
        FROM SAR_Employee_Mst e
        LEFT JOIN SAR_Grade_Mst g ON e.fk_sgradeid1 = g.pk_sgradeid
        WHERE {w_sql}
        GROUP BY g.description ORDER BY cnt DESC
    """, params)

    # Top DDOs
    ddo_rows = DB.fetch_all(f"""
        SELECT TOP 10
            LTRIM(RTRIM(ISNULL(d.Description, ISNULL(e.fk_ddoid, 'Unassigned')))) AS ddo_name,
            COUNT(*) AS cnt,
            COUNT(DISTINCT e.fk_empid) AS emps
        FROM SAR_Employee_Mst e
        LEFT JOIN DDO_Mst d ON e.fk_ddoid = d.pk_ddoid
        WHERE {w_sql}
        GROUP BY d.Description, e.fk_ddoid
        ORDER BY cnt DESC
    """, params)

    payload = {
        'kpi': {
            'total_sar': int(total_sar),
            'unique_emp': int(unique_emp),
            'nt_cnt': int(nt_cnt),
            'ok_txn': ok_txn,
            'pend_txn': pend_txn,
            'total_activities': int(c_courses + c_research + c_ext + c_pub + c_cmerib + c_nissw),
            'pub_cnt': int(c_pub),
        },
        'fy_trend': {
            'categories': [r['fy_lbl'] for r in fy_rows],
            'counts': [int(r['cnt'] or 0) for r in fy_rows],
        },
        'status_pie': [
            {'name': 'Approved / Success', 'y': ok_txn, 'color': '#16a34a'},
            {'name': 'Pending Review', 'y': pend_txn, 'color': '#d97706'},
        ],
        'activities': [
            {'name': 'CMERIB', 'y': int(c_cmerib), 'color': '#2563eb'},
            {'name': 'Extension', 'y': int(c_ext), 'color': '#0d9488'},
            {'name': 'NAAS Publications', 'y': int(c_pub), 'color': '#4f46e5'},
            {'name': 'Courses Taught', 'y': int(c_courses), 'color': '#16a34a'},
            {'name': 'Research', 'y': int(c_research), 'color': '#d97706'},
            {'name': 'NISSW', 'y': int(c_nissw), 'color': '#e11d48'},
        ],
        'categories': {
            'categories': [r['name'] for r in cat_rows],
            'counts': [int(r['cnt'] or 0) for r in cat_rows],
        },
        'grades': {
            'categories': [r['name'] for r in grade_rows],
            'counts': [int(r['cnt'] or 0) for r in grade_rows],
        },
        'ddos': {
            'categories': [r['ddo_name'] for r in ddo_rows],
            'counts': [int(r['cnt'] or 0) for r in ddo_rows],
        },
        'ddo_table': [
            {'ddo_name': r['ddo_name'], 'sar_cnt': int(r['cnt'] or 0), 'emp_cnt': int(r['emps'] or 0)}
            for r in ddo_rows
        ],
    }
    data_cache.set(cache_key, payload, ttl=120)
    return jsonify(payload)
