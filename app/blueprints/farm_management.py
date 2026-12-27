import math
from datetime import datetime
from flask import Blueprint, abort, current_app, render_template, request, session, redirect, url_for, flash, make_response
from app.blueprints.budget_reports_pdf import build_styled_excel_bytes
from app.models import NavModel
from app.models.farm_management import FarmManagementModel
from app.report_engine import generate_crystal_pdf
from app.security import is_portal_admin, safe_excel_cell, safe_filename, safe_int
from app.utils import get_pagination_range

farm_bp = Blueprint('farm', __name__, template_folder='../templates/farm_management')

# Exact 4 Top Menus / 24 Leaf Pages captured from Live https://hauiums.in/UMM/Admin_Home.aspx?MID=ODg=
FARM_MENU_CONFIG = {
    'Masters Configuration': {
        'Masters Configuration': {
            'Seed Masters': [
                'Seed Catagory Master',
                'Crop Master',
                'Customer Type Master',
                'Seed Master',
                'Seeds Rate Fixing Details',
                'Farm Expense Head Master',
                'Class Type Master',
            ],
            'Field Masters': [
                'Farm Details',
            ],
        }
    },
    'Transaction': {
        'Transaction': {
            'Seed': [
                'Inward Seed',
                'Seed Issue Detail',
                'Seed Issue Stock Entry',
                'Seed Result',
                'Farm Expense Detail',
                'Crop Convertion Detail',
                'Seed Issue For Packing',
            ],
            'Field': [
                'Seed Sowing Details',
                'Seed Harvesting Details',
            ],
        }
    },
    'Fuel Management': {
        'Fuel Management': {
            'Fuel Management': [
                'Inward Fuel',
                'Fuel Issue',
            ],
        }
    },
    'Reports': {
        'Reports': {
            'Seed Report': [
                'Seed Details Report',
                'Farm Expense Detail Report',
            ],
            'Fuel Report': [
                'Fuel Details Report',
            ],
            'Field Report': [
                'Crop Summary',
                'Crop Yield Assessment Report',
            ],
        }
    },
}


def _has_farm_access():
    uid = session.get('user_id')
    if not uid:
        return False
    if is_portal_admin(uid) or NavModel._is_super_admin(uid):
        return True
    try:
        mods = NavModel.get_user_modules(uid, session.get('selected_loc') or '') or []
        return any(str(m.get('pk_moduleId')) == '88' for m in mods)
    except Exception:
        return False


@farm_bp.before_request
def ensure_farm_module():
    if 'user_id' not in session:
        return redirect(url_for('auth.login'))
    if not _has_farm_access():
        return redirect(url_for('main.index'))
    session['current_module_id'] = 88
    session['ui_mode'] = 'standard'


def _paginate(page, per_page, total):
    tp = max(1, math.ceil(total / per_page))
    return (
        {'page': page, 'per_page': per_page, 'total': total, 'total_pages': tp, 'has_prev': page > 1, 'has_next': page < tp},
        get_pagination_range(page, tp),
    )


FARM_MASTER_CAPTIONS = {
    'seed_category': 'Seed Catagory Master',
    'crop_master': 'Crop Master',
    'customer_type': 'Customer Type Master',
    'seed_master': 'Seed Master',
    'rate_fixing': 'Seeds Rate Fixing Details',
    'expense_head': 'Farm Expense Head Master',
    'class_type': 'Class Type Master',
    'farm_details': 'Farm Details',
}

FARM_FUEL_CAPTIONS = {
    'inward_fuel': 'Inward Fuel',
    'fuel_issue': 'Fuel Issue',
}

FARM_TXN_CAPTIONS = {
    'inward_seed': 'Inward Seed',
    'seed_issue': 'Seed Issue Detail',
    'seed_issue_stock': 'Seed Issue Stock Entry',
    'seed_result': 'Seed Result',
    'farm_expense': 'Farm Expense Detail',
    'crop_conversion': 'Crop Convertion Detail',
    'seed_packing': 'Seed Issue For Packing',
    'seed_sowing': 'Seed Sowing Details',
    'seed_harvesting': 'Seed Harvesting Details',
}

FARM_REPORT_CAPTIONS = {
    'seed_report': 'Seed Details Report',
    'expense_report': 'Farm Expense Detail Report',
    'fuel_report': 'Fuel Details Report',
    'crop_summary': 'Crop Summary',
    'crop_yield': 'Crop Yield Assessment Report',
}


def _require_farm_perm(slug, caption_map, write_action=None):
    """OWASP A01: Enforce per-page UM_UserPageRights/RolePageRights on every Farm Management slug."""
    caption = caption_map.get(slug)
    if not caption:
        abort(404)
    uid = session.get('user_id')
    if is_portal_admin(uid) or NavModel._is_super_admin(uid):
        return {'AllowView': 1, 'AllowAdd': 1, 'AllowUpdate': 1, 'AllowDelete': 1}
    loc_id = session.get('selected_loc') or ''
    perm = NavModel.check_permission(uid, loc_id, caption)
    if not (perm and perm.get('AllowView')):
        abort(403)
    if write_action == 'DELETE' and not perm.get('AllowDelete'):
        abort(403)
    if write_action and write_action != 'DELETE' and not (perm.get('AllowAdd') or perm.get('AllowUpdate')):
        abort(403)
    return perm


def _excel_safe_val(v):
    if isinstance(v, (int, float)):
        return v
    s = str(v if v is not None else '').strip()
    if not s:
        return ''
    try:
        float(s.replace(',', ''))
        return s
    except ValueError:
        return safe_excel_cell(s)


def _export_excel(filename, headers, rows, title='AGRICULTURE FARM REPORT', subtitle=''):
    safe_headers = [safe_excel_cell(h) for h in (headers or ['Details'])]
    safe_rows = [[_excel_safe_val(v) for v in r] for r in (rows or [])]
    data_bytes = build_styled_excel_bytes(
        headers=safe_headers,
        rows=safe_rows,
        title=title or 'AGRICULTURE FARM MANAGEMENT REPORT',
        subtitle=subtitle or '',
        sheet_name='Farm Report',
    )
    fname = safe_filename(filename or 'farm_report.xlsx')
    if not fname.lower().endswith('.xlsx'):
        fname += '.xlsx'
    resp = make_response(data_bytes)
    resp.headers['Content-Type'] = 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet'
    resp.headers['Content-Disposition'] = f'attachment; filename="{fname}"'
    return resp


@farm_bp.route('/')
@farm_bp.route('/dashboard')
def dashboard():
    return redirect(url_for('main.analytics_module_dashboard', mod_id=88))


@farm_bp.route('/master/<slug>', methods=['GET', 'POST'])
def master_page(slug):
    act_req = (request.form.get('action') or 'SAVE').strip().upper() if request.method == 'POST' else None
    _require_farm_perm(slug, FARM_MASTER_CAPTIONS, write_action=act_req)
    if request.method == 'POST':
        try:
            if act_req == 'DELETE':
                ok = FarmManagementModel.delete_master(slug, request.form.get('id'))
                flash('Record deleted successfully.' if ok else 'Unable to delete record.', 'success' if ok else 'danger')
            else:
                ok, msg = FarmManagementModel.save_master(slug, request.form, session.get('user_id'), session.get('selected_loc'))
                flash(msg, 'success' if ok else 'danger')
        except Exception:
            current_app.logger.exception('Farm master action failed for slug=%s', slug)
            flash('Unable to process the request. Please verify the entered values and try again.', 'danger')
        return redirect(url_for('farm.master_page', slug=slug))

    titles = {
        'seed_category': ('Seed Catagory Master', 'Seed Catagory List'),
        'crop_master': ('Crop Master', 'Crop List'),
        'customer_type': ('Customer Type Master', 'Customer Type List'),
        'seed_master': ('Seed Master', 'List of Seeds'),
        'rate_fixing': ('Seed Rate Fixing Details', 'List of Rate Fixing Details'),
        'expense_head': ('Farm Expense Head Master', 'Head Master List'),
        'class_type': ('Class Type Master', 'Class Type List'),
        'farm_details': ('Farm Details', 'List of Field Details'),
    }
    heading, grid_heading = titles.get(slug, ('Farm Master', 'List'))
    page = max(1, safe_int(request.args.get('page'), 1))
    rows, total = FarmManagementModel.get_master_rows(slug, page, 15)
    pagination, page_range = _paginate(page, 15, total)
    return render_template(
        'farm_management/master.html',
        slug=slug, heading=heading, grid_heading=grid_heading,
        rows=rows, pagination=pagination, page_range=page_range,
        today_dmy=datetime.now().strftime('%d/%m/%Y'),
        seed_types=FarmManagementModel.get_seed_types() if slug == 'seed_master' else [],
        crops=FarmManagementModel.get_crops() if slug == 'seed_master' else [],
        units=FarmManagementModel.get_units() if slug == 'seed_master' else [],
        fin_years=FarmManagementModel.get_fin_years() if slug == 'expense_head' else [],
    )


@farm_bp.route('/fuel/<slug>', methods=['GET', 'POST'])
def fuel_page(slug):
    act_req = (request.form.get('action') or 'SAVE').strip().upper() if request.method == 'POST' else None
    _require_farm_perm(slug, FARM_FUEL_CAPTIONS, write_action=act_req)
    if request.method == 'POST':
        try:
            if act_req == 'DELETE':
                ok = FarmManagementModel.delete_fuel(slug, request.form.get('id'))
                flash('Fuel record deleted successfully.' if ok else 'Unable to delete fuel record.', 'success' if ok else 'danger')
            else:
                ok, msg = FarmManagementModel.save_fuel(slug, request.form, session.get('user_id'), session.get('selected_loc'))
                flash(msg, 'success' if ok else 'danger')
        except Exception:
            current_app.logger.exception('Farm fuel action failed for slug=%s', slug)
            flash('Unable to save fuel record. Please verify the entered values and try again.', 'danger')
        return redirect(url_for('farm.fuel_page', slug=slug))

    titles = {'inward_fuel': 'Inward Fuel', 'fuel_issue': 'Fuel Issue'}
    page = max(1, safe_int(request.args.get('page'), 1))
    cols, rows, total = FarmManagementModel.get_fuel_rows(slug, page, 15)
    pagination, page_range = _paginate(page, 15, total)
    return render_template(
        'farm_management/fuel.html',
        slug=slug, heading=titles.get(slug, 'Fuel Management'),
        cols=cols, rows=rows, pagination=pagination, page_range=page_range,
        today_dmy=datetime.now().strftime('%d/%m/%Y'),
        fuels=FarmManagementModel.get_fuels(),
        paymodes=FarmManagementModel.get_paymodes(),
    )


@farm_bp.route('/txn/<slug>')
def txn_page(slug):
    _require_farm_perm(slug, FARM_TXN_CAPTIONS)
    titles = {
        'inward_seed': 'Inward Seed',
        'seed_issue': 'Seed Issue Details',
        'seed_issue_stock': 'Seed Issue Stock Entry',
        'seed_result': 'Seed Result',
        'farm_expense': 'Farm Expense Detail',
        'crop_conversion': 'Crop Conversion Detail',
        'seed_packing': 'Issue Seed for Packing',
        'seed_sowing': 'Seed Sowing Details',
        'seed_harvesting': 'Seed Harvesting Details',
    }
    page = max(1, safe_int(request.args.get('page'), 1))
    cols, rows, total = FarmManagementModel.get_txn_rows(slug, page, 15)
    pagination, page_range = _paginate(page, 15, total)
    return render_template(
        'farm_management/transaction.html',
        slug=slug, heading=titles.get(slug, 'Farm Transaction'),
        cols=cols, rows=rows, pagination=pagination, page_range=page_range,
        today_dmy=datetime.now().strftime('%d/%m/%Y'),
        seeds=FarmManagementModel.get_seeds(),
        fields=FarmManagementModel.get_fields(),
        customer_types=FarmManagementModel.get_customer_types(),
    )


@farm_bp.route('/report/<slug>')
def report_page(slug):
    _require_farm_perm(slug, FARM_REPORT_CAPTIONS)
    titles = {
        'seed_report': 'Seed Details Report',
        'expense_report': 'Expense Details Report',
        'fuel_report': 'Fuel Details Report',
        'crop_summary': 'Crop Summary Report',
        'crop_yield': 'Crop Yield Assessment Report',
    }
    heading = titles.get(slug, 'Farm Report')
    filters = request.args.to_dict()
    viewed = (request.args.get('view') == '1')
    exp = (request.args.get('export') or '').lower()
    headers, data = ([], [])
    if viewed or exp in ('pdf', 'excel'):
        headers, data = FarmManagementModel.get_report_data(slug, filters)
    if exp == 'excel':
        rep_title = (filters.get('report_type') or heading).upper()
        return _export_excel(
            f'farm_{slug}.xlsx', headers, data,
            title=rep_title,
            subtitle=f'Directorate of Farms — CCS HAU, Hisar | Records: {len(data)}',
        )
    if exp == 'pdf':
        buf = generate_crystal_pdf(
            title=(filters.get('report_type') or heading).upper(),
            subtitle=f'Directorate of Farms — CCS HAU, Hisar | Records: {len(data)}',
            filters_meta={'Report': filters.get('report_type') or heading, 'Records': len(data)},
            headers=headers or ['S.No.', 'Details'], rows=data, landscape_mode=True,
            signature_labels=['Farm Manager', 'Senior Seed Production Officer', 'Director of Farms'],
        )
        resp = make_response(buf.getvalue())
        resp.headers['Content-Type'] = 'application/pdf'
        resp.headers['Content-Disposition'] = f'inline; filename="{safe_filename(f"farm_{slug}.pdf")}"'
        return resp

    return render_template(
        'farm_management/report.html',
        slug=slug, heading=heading, filters=filters, viewed=viewed,
        headers=headers, data=data, fuels=FarmManagementModel.get_fuels(),
    )
