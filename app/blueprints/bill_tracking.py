import io
import math
from datetime import datetime
from flask import Blueprint, render_template, request, jsonify, session, redirect, url_for, flash, make_response
from openpyxl import Workbook
from app.db import DB
from app.models import NavModel
from app.models.bill_tracking import BillTrackingModel
from app.report_engine import generate_crystal_pdf
from app.security import is_portal_admin, safe_excel_cell, safe_float, safe_int, safe_str
from app.utils import get_pagination_range

bill_tracking_bp = Blueprint('bill_tracking', __name__, template_folder='../templates/bill_tracking')

# Exact live menu hierarchy captured from https://hauiums.in/UMM/Admin_Home.aspx?MID=ODI= (Module 82)
BILL_TRACKING_MENU_CONFIG = {
    'Masters': {
        'Masters': {
            'Masters': [
                'Approval Level Master',
                'Approval Level & Employee Mapping',
                'Party Category Master',
                'Party Master',
                'Party Ledger Mapping',
                'Auditor Master',
                'Party Search',
                'Station Master',
                'Change Financial Year',
                'Tax/Other Deduction Master',
                'Approval Level Hierarchy',
                'METACON Approval Hierarchy',
                'DA Rate Master',
                'Student Stipend Marking',
            ]
        }
    },
    'Bills': {
        'Bills': {
            'Bills': [
                'Temporary Advance Bill',
                'Imprest Advance Bill',
                'Imprest Bill',
                'Contingent Bill',
                'Refund Security Bill',
                'Medical Bill',
                'Travelling Allowance',
                'Salary Deduction/Tax Bill',
                'HRMS Bill',
                'Transfer Bill',
                'Income Transfer Bill',
                'Expenditure Provision',
                'Budget Expenditure Transfer',
                'GST Deduction Bill',
                'TDS/TCS Deduction Bill',
                'Water Deduction Bill',
                'Electricity Deduction Bill',
                'Security Deduction Bill',
                'Labour Cess Deduction Bill',
                'Student Stipend/Scholorship Bill',
                'Recovery Deduction Bill',
            ]
        }
    },
    'Approval Process': {
        'Approval Process': {
            'Approval Process': [
                'Approval Bills',
                'Approve Internal Auditor',
                'Approve RSA/JD Auditor',
                'Approve External Auditor',
                'Pay Cell Approval',
            ]
        }
    },
    'Reports': {
        'Reports': {
            'Reports': [
                'Budget Register',
                'Salary Slip / Pay Sheet',
                'Bill Cycle Report',
                'Deductions Pay Sheet',
                'Bill Receipt Register',
                'Medical Bill Register (Employee Wise)',
                'Bill Approval Report',
            ]
        }
    },
    'Bill Configurations': {
        'Bill Configurations': {
            'Bill Configurations': [
                'Bill Configuration',
            ]
        }
    },
    'TTP/RTP Program': {
        'TTP/RTP Program': {
            'TTP/RTP Program': ['RTP', 'TTP'],
            'TTP/RTP Masters': [
                'TTP/RTP Approval Level Master',
                'TTP/RTP Approval Level User Mapping',
                'AD(FAS) Mapping With Subject',
            ],
            'TTP/RTP Approval Process': [
                'TTP/RTP Assistant Approval',
                'TTP/RTP HOD Approval',
                'TTP/RTP Controlling Officer Approval',
                'TTP/RTP VC Approval',
            ],
        }
    },
}

# Mapping of all 21 Bill Entry pages -> (live_heading, default_bill_type_id, filter_type_ids, extra_mode)
BILL_PAGE_SPECS = {
    'temporary_advance': ('Advance Bill', 2, [2, 5, 6], 'advance'),
    'imprest_advance': ('Imprest Advance Bill', 13, [13], 'imprest_adv'),
    'imprest_bill': ('Imprest Bill', 14, [14], 'imprest'),
    'contingent_bill': ('Contingent Bill', 1, [1], 'contingent'),
    'refund_security': ('Refund Security Bill', 22, [22], 'security'),
    'medical_bill': ('Medical Bill', 3, [3], 'medical'),
    'travelling_allowance': ('Travelling Allowance Bill', 4, [4], 'ta'),
    'salary_deduction_tax': ('Salary Deduction/Tax Bill', 15, [15], 'sal_ded'),
    'hrms_bill': ('HRMS Bill', 7, [7, 8, 34, 39, 41], 'hrms'),
    'transfer_bill': ('Bill Transfer', 27, [27], 'transfer'),
    'income_transfer': ('Income Transfer Bill', 31, [31], 'income_transfer'),
    'expenditure_provision': ('Expenditure Provision', 1, None, 'provision'),
    'expenditure_transfer': ('Expenditure Transfer', 30, [30], 'exp_transfer'),
    'gst_deduction': ('GST Bill', 42, [42], 'gst'),
    'tds_deduction': ('TDS/TCS Deduction Bill', 46, [46], 'deduction'),
    'water_deduction': ('Water Deduction Bill', 47, [47], 'deduction'),
    'electricity_deduction': ('Electricity Deduction Bill', 48, [48], 'deduction'),
    'security_deduction': ('Security Deduction Bill', 49, [49], 'deduction'),
    'labour_cess_deduction': ('Labour Cess Deduction Bill', 50, [50], 'deduction'),
    'student_stipend': ('Student Scholorship / Stipend Bill', 51, [51], 'stipend'),
    'recovery_deduction': ('Recovery Deduction Bill', 52, [52], 'deduction'),
}


def _has_bt_access():
    uid = session.get('user_id')
    if not uid:
        return False
    if is_portal_admin(uid):
        return True
    loc_id = session.get('selected_loc') or ''
    try:
        mods = NavModel.get_user_modules(uid, loc_id) or []
        if any(str(m.get('pk_moduleId')) == '82' for m in mods):
            return True
    except Exception:
        pass
    return False


@bill_tracking_bp.before_request
def ensure_bt_module():
    is_api = request.path.startswith('/bill_tracking/api/') or request.is_json
    if 'user_id' not in session:
        if is_api:
            return jsonify({'error': 'Unauthorized'}), 401
        return redirect(url_for('auth.login'))
    if not _has_bt_access():
        if is_api:
            return jsonify({'error': 'Forbidden'}), 403
        return redirect(url_for('main.index'))
    session['current_module_id'] = 82
    session['ui_mode'] = 'standard'


def _paginate(page, per_page, total):
    tp = max(1, math.ceil(total / per_page))
    return (
        {'page': page, 'per_page': per_page, 'total': total, 'total_pages': tp, 'has_prev': page > 1, 'has_next': page < tp},
        get_pagination_range(page, tp),
    )


def _export_excel(filename, headers, rows):
    wb = Workbook()
    ws = wb.active
    ws.append([safe_excel_cell(h) for h in headers])
    for r in rows:
        ws.append([safe_excel_cell(v) for v in r])
    buf = io.BytesIO()
    wb.save(buf)
    buf.seek(0)
    resp = make_response(buf.getvalue())
    resp.headers['Content-Type'] = 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet'
    resp.headers['Content-Disposition'] = f'attachment; filename="{filename}"'
    return resp


# ------------------------------------------------------------------
# DASHBOARD (2 LIVE HIGHCHARTS CARDS ON Admin_Home.aspx?MID=ODI=)
# ------------------------------------------------------------------
@bill_tracking_bp.route('/dashboard')
def dashboard():
    uid = session.get('user_id')
    fin_years = BillTrackingModel.get_fin_years()
    selected_fin_id = (request.args.get('fin_id') or '').strip() or BillTrackingModel.get_default_dashboard_fin_id()
    default_ddo_id = BillTrackingModel.get_user_default_ddo(uid)
    c1_data = BillTrackingModel.get_dashboard_bill_details(fin_id=selected_fin_id, ddo_id=default_ddo_id, sector_id='1')
    c2_data = BillTrackingModel.get_dashboard_bill_process(fin_id=selected_fin_id, ddo_id=default_ddo_id, sector_id='1')
    return render_template(
        'bill_tracking/dashboard.html',
        fin_years=fin_years,
        selected_fin_id=selected_fin_id,
        default_ddo_id=default_ddo_id,
        ddos=BillTrackingModel.get_ddos(),
        sectors=BillTrackingModel.get_sectors(),
        bill_types=BillTrackingModel.get_bill_types(False),
        c1_data=c1_data,
        c2_data=c2_data,
    )


@bill_tracking_bp.route('/api/dashboard_stats')
def api_dashboard_stats():
    card = request.args.get('card', '1')
    if card == '2':
        return jsonify(BillTrackingModel.get_dashboard_bill_process(
            fin_id=request.args.get('fin_id', ''),
            ddo_id=request.args.get('ddo_id', ''),
            sector_id=request.args.get('sector_id', ''),
            bill_type_id=request.args.get('bill_type_id', ''),
        ))
    return jsonify(BillTrackingModel.get_dashboard_bill_details(
        fin_id=request.args.get('fin_id', ''),
        ddo_id=request.args.get('ddo_id', ''),
        sector_id=request.args.get('sector_id', ''),
        month=request.args.get('month', ''),
    ))


# ------------------------------------------------------------------
# CASCADING JSON APIS
# ------------------------------------------------------------------
@bill_tracking_bp.route('/api/approval_levels')
def api_approval_levels():
    return jsonify(BillTrackingModel.get_approval_levels_filtered(
        request.args.get('ddo_id', ''), request.args.get('sector_id', ''), request.args.get('bill_type_id', '')
    ))


@bill_tracking_bp.route('/api/users')
def api_users():
    return jsonify(BillTrackingModel.search_users(request.args.get('q', ''), limit=100))


@bill_tracking_bp.route('/api/schemes')
def api_schemes():
    return jsonify(BillTrackingModel.get_schemes(request.args.get('fund_id')))


@bill_tracking_bp.route('/api/parties')
def api_parties():
    return jsonify(BillTrackingModel.get_parties(request.args.get('cat_id')))


@bill_tracking_bp.route('/api/ledgers')
def api_ledgers():
    return jsonify(BillTrackingModel.get_ledgers(request.args.get('group_id')))


@bill_tracking_bp.route('/api/budget_counters')
def api_budget_counters():
    fy = BillTrackingModel.get_active_fin_year(session.get('user_id'))
    return jsonify(BillTrackingModel.get_budget_counters(
        request.args.get('fin_id') or fy['id'],
        request.args.get('ddo_id') or '',
        request.args.get('sector_id'),
        request.args.get('fund_id'),
        request.args.get('anc_id'),
        request.args.get('soe_id'),
    ))


@bill_tracking_bp.route('/api/employees')
def api_employees():
    return jsonify(BillTrackingModel.search_employees(
        code=request.args.get('code', ''),
        name=request.args.get('name', ''),
        loc_id=request.args.get('loc_id', ''),
        dept_id=request.args.get('dept_id', ''),
        desig_id=request.args.get('desig_id', ''),
    ))


@bill_tracking_bp.route('/api/stipend_students')
def api_stipend_students():
    deg_id = safe_int(request.args.get('degree_id'), 0)
    if not deg_id:
        return jsonify([])
    return jsonify(BillTrackingModel.get_students_for_stipend_marking(deg_id))


@bill_tracking_bp.route('/api/pending_deductions')
def api_pending_deductions():
    return jsonify(BillTrackingModel.get_pending_deduction_bills(
        ddo_id=request.args.get('ddo_id', ''),
        tax_keyword=request.args.get('keyword', ''),
    ))


# ------------------------------------------------------------------
# MASTERS (14 PAGES) + BILL CONFIGURATION (1 PAGE)
# ------------------------------------------------------------------
@bill_tracking_bp.route('/master/<slug>', methods=['GET', 'POST'])
def master_page(slug):
    page = max(1, safe_int(request.args.get('page'), 1))
    per_page = 10  # Exact live GridView PageSize = 10
    fy = BillTrackingModel.get_active_fin_year(session.get('user_id'))
    uid = session.get('user_id')
    loc_id = session.get('selected_loc') or ''
    default_ddo_id = BillTrackingModel.get_user_default_ddo(uid)

    if request.method == 'POST':
        act = (request.form.get('action') or 'SAVE').strip().upper()
        ok, msg = False, 'Unsupported action.'
        try:
            if slug == 'approval_level':
                ok, msg = (True, 'Approval level deleted.') if act == 'DELETE' and BillTrackingModel.delete_approval_level(request.form.get('id')) else BillTrackingModel.save_approval_level(request.form, uid)
            elif slug == 'approval_emp_map':
                ok, msg = (True, 'Mapping deleted.') if act == 'DELETE' and BillTrackingModel.delete_approval_emp_mapping(request.form.get('id')) else BillTrackingModel.save_approval_emp_mapping(request.form)
            elif slug == 'party_category':
                ok, msg = (True, 'Party category deleted.') if act == 'DELETE' and BillTrackingModel.delete_party_category(request.form.get('id')) else BillTrackingModel.save_party_category(request.form)
            elif slug == 'party_master':
                ok, msg = (True, 'Party deleted.') if act == 'DELETE' and BillTrackingModel.delete_party(request.form.get('id')) else BillTrackingModel.save_party(request.form, loc_id)
            elif slug == 'party_ledger_map':
                if act == 'DELETE':
                    BillTrackingModel.delete_party_ledger_map(request.form.get('id'))
                    ok, msg = True, 'Party ledger mapping removed.'
                else:
                    ok, msg = BillTrackingModel.save_party_ledger_map(request.form.get('party_id'), request.form.get('ledger_id'))
            elif slug == 'auditor_master':
                ok, msg = (True, 'Auditor deleted.') if act == 'DELETE' and BillTrackingModel.delete_auditor(request.form.get('id')) else BillTrackingModel.save_auditor(request.form, loc_id)
            elif slug == 'station_master':
                ok, msg = (True, 'Station deleted.') if act == 'DELETE' and BillTrackingModel.delete_station(request.form.get('id')) else BillTrackingModel.save_station(request.form)
            elif slug == 'change_fin_year':
                ok, msg = BillTrackingModel.change_user_fin_year(uid, request.form.get('fin_id'))
            elif slug == 'tax_master':
                ok, msg = (True, 'Tax deleted.') if act == 'DELETE' and BillTrackingModel.delete_tax(request.form.get('id')) else BillTrackingModel.save_tax(request.form)
            elif slug in ('approval_hierarchy', 'metacon_hierarchy'):
                is_m = (slug == 'metacon_hierarchy')
                ok, msg = (True, 'Hierarchy row deleted.') if act == 'DELETE' and BillTrackingModel.delete_hierarchy(request.form.get('id'), is_m) else BillTrackingModel.save_hierarchy(request.form, uid, is_m)
            elif slug == 'da_rate':
                ok, msg = (True, 'DA Rate deleted.') if act == 'DELETE' and BillTrackingModel.delete_da_rate(request.form.get('id')) else BillTrackingModel.save_da_rate(request.form)
            elif slug == 'stipend_marking':
                if act == 'DELETE':
                    BillTrackingModel.delete_stipend_student(request.form.get('id'))
                    ok, msg = True, 'Student removed from stipend marking.'
                else:
                    ok, msg = BillTrackingModel.save_stipend_markings(request.form.getlist('student_ids'), uid)
            elif slug == 'bill_config':
                ok, msg = (True, 'Configuration deleted.') if act == 'DELETE' and BillTrackingModel.delete_bill_config(request.form.get('id')) else BillTrackingModel.save_bill_config(request.form, fy['id'])
        except Exception as ex:
            ok, msg = False, f'Error: {ex}'
        flash(msg, 'success' if ok else 'danger')
        return redirect(url_for('bill_tracking.master_page', slug=slug, **request.args.to_dict()))

    titles = {
        'approval_level': 'Approval Level Master',
        'approval_emp_map': 'Approval Level & Employee Mapping',
        'party_category': 'Party Category Master',
        'party_master': 'Party Master',
        'party_ledger_map': 'Party Ledger Mapping',
        'auditor_master': 'Auditor Master',
        'party_search': 'Party Search',
        'station_master': 'Station Master',
        'change_fin_year': 'Change Financial Year',
        'tax_master': 'Tax/Other Deduction',
        'approval_hierarchy': 'Approval Hierarchy Master',
        'metacon_hierarchy': 'METACON Approval Hierarchy',
        'da_rate': 'DA Rate Master',
        'stipend_marking': 'Student Marking',
        'bill_config': 'Bill Configuration',
    }
    heading = titles.get(slug, 'Bill Tracking Master')
    rows, total = [], 0
    ctx = {'slug': slug, 'heading': heading, 'fy': fy, 'default_ddo_id': default_ddo_id, 'filters': request.args.to_dict()}

    if slug == 'approval_level':
        rows, total = BillTrackingModel.get_approval_levels(page, per_page, request.args.get('ddo_id', ''), request.args.get('bill_type_id', ''))
        ctx.update(ddos=BillTrackingModel.get_ddos(), sectors=BillTrackingModel.get_sectors(), bill_types=BillTrackingModel.get_bill_types(False))
    elif slug == 'approval_emp_map':
        rows, total = BillTrackingModel.get_approval_emp_mappings(page, per_page, request.args.get('ddo_id', ''), request.args.get('bill_type_id', ''))
        lvls = BillTrackingModel.get_approval_levels_filtered()
        ctx.update(ddos=BillTrackingModel.get_ddos(), sectors=BillTrackingModel.get_sectors(), bill_types=BillTrackingModel.get_bill_types(False), levels=lvls, users=BillTrackingModel.search_users('', 150))
    elif slug == 'party_category':
        rows = BillTrackingModel.get_party_categories()
        total = len(rows)
    elif slug in ('party_master', 'party_search'):
        searched = any((request.args.get(k) or '').strip() for k in ('party_name', 'cat_id', 'pan', 'tin')) or (request.args.get('searched') == '1')
        if searched:
            rows, total = BillTrackingModel.get_parties_paginated(
                page, per_page, request.args.get('party_name', '').strip(), request.args.get('cat_id', '').strip(),
                request.args.get('pan', '').strip(), request.args.get('tin', '').strip()
            )
        ctx.update(searched=searched, party_cats=BillTrackingModel.get_party_categories())
    elif slug == 'party_ledger_map':
        rows, total = BillTrackingModel.get_party_ledger_mappings_paginated(
            page, per_page,
            request.args.get('group_q', '').strip(), request.args.get('ledger_q', '').strip(),
            request.args.get('cat_q', '').strip(), request.args.get('party_q', '').strip(),
        )
        ctx.update(party_cats=BillTrackingModel.get_party_categories(), groups=BillTrackingModel.get_groups(), ledgers=BillTrackingModel.get_ledgers(), parties=BillTrackingModel.get_parties(limit=500))
    elif slug == 'auditor_master':
        all_aud = BillTrackingModel.get_auditors()
        total = len(all_aud)
        rows = all_aud[(page - 1) * per_page : page * per_page]
        ctx.update(users=BillTrackingModel.search_users('', 150))
    elif slug == 'station_master':
        rows = BillTrackingModel.get_stations()
        total = len(rows)
    elif slug == 'change_fin_year':
        loc_name = DB.fetch_scalar("SELECT locname FROM Location_Mst WHERE pk_locid = ?", [loc_id]) or 'Comptroller, Hisar'
        ddo_name = DB.fetch_scalar("SELECT Description FROM DDO_Mst WHERE pk_ddoid = ?", [default_ddo_id]) or 'Comptroller'
        ctx.update(fin_years=BillTrackingModel.get_fin_years(), loc_name=loc_name, ddo_name=ddo_name)
    elif slug == 'tax_master':
        rows = BillTrackingModel.get_taxes()
        total = len(rows)
        ctx.update(groups=BillTrackingModel.get_groups(), ledgers=BillTrackingModel.get_ledgers(), parties=BillTrackingModel.get_parties(limit=400))
    elif slug in ('approval_hierarchy', 'metacon_hierarchy'):
        rows, total = BillTrackingModel.get_hierarchies(page, per_page, slug == 'metacon_hierarchy', request.args.get('ddo_id', ''), request.args.get('bill_type_id', ''))
        lvls = BillTrackingModel.get_approval_levels_filtered()
        ctx.update(ddos=BillTrackingModel.get_ddos(), sectors=BillTrackingModel.get_sectors(), bill_types=BillTrackingModel.get_bill_types(False),
                   levels=lvls, auditors=BillTrackingModel.get_auditors(), paycells=BillTrackingModel.get_paycells())
    elif slug == 'da_rate':
        rows = BillTrackingModel.get_da_rates()
        total = len(rows)
    elif slug == 'stipend_marking':
        deg_id = safe_int(request.args.get('degree_id'), 0)
        rows, total = BillTrackingModel.get_stipend_marked_students(0, page, per_page)
        search_students = BillTrackingModel.get_students_for_stipend_marking(deg_id) if deg_id else []
        ctx.update(degrees=DB.fetch_all("SELECT pk_degreeid AS id, degreename AS name FROM SMS_Degree_Mst WHERE degreename NOT LIKE '%---%' ORDER BY degreename"),
                   search_students=search_students, selected_degree_id=deg_id)
    elif slug == 'bill_config':
        rows = BillTrackingModel.get_bill_configs()
        total = len(rows)
        ctx.update(ddos=BillTrackingModel.get_ddos(), sectors=BillTrackingModel.get_sectors(), bill_types=BillTrackingModel.get_bill_types(False), users=BillTrackingModel.search_users('', 150))

    pagination, page_range = _paginate(page, per_page, total)
    ctx.update(rows=rows, pagination=pagination, page_range=page_range)
    return render_template('bill_tracking/master.html', **ctx)


# ------------------------------------------------------------------
# BILLS — ALL 21 LIVE BILL TYPES + INDIVIDUAL BILL PRINT PDF
# ------------------------------------------------------------------
@bill_tracking_bp.route('/bill/<slug>', methods=['GET', 'POST'])
def bill_entry(slug):
    spec = BILL_PAGE_SPECS.get(slug)
    if not spec:
        return redirect(url_for('bill_tracking.bill_entry', slug='contingent_bill'))
    heading, default_bt_id, filter_bt_ids, mode = spec
    uid = session.get('user_id')
    loc_id = session.get('selected_loc') or ''
    fy = BillTrackingModel.get_active_fin_year(uid)
    default_ddo_id = BillTrackingModel.get_user_default_ddo(uid)

    if request.method == 'POST':
        act = (request.form.get('action') or 'SAVE').strip().upper()
        ok, msg = False, 'Unsupported action.'
        try:
            if mode == 'imprest_adv':
                if act == 'DELETE':
                    ok, msg = BillTrackingModel.delete_imprest_advance(request.form.get('id'))
                else:
                    ok, msg = BillTrackingModel.save_imprest_advance(request.form, uid, loc_id, fy['id'])
            elif mode == 'provision':
                ok, msg = BillTrackingModel.save_expenditure_provision(request.form, uid, loc_id, fy['id'])
            elif mode in ('transfer', 'exp_transfer'):
                ok, msg = BillTrackingModel.save_bill_transfer(request.form, uid, loc_id, fy['id'])
            elif act == 'DELETE':
                ok, msg = BillTrackingModel.delete_bill(request.form.get('id'))
            elif act == 'UNDO_SUBMIT':
                ok, msg = BillTrackingModel.undo_submit_bill(request.form.get('id'))
            else:
                bt_id = safe_int(request.form.get('bill_type_id'), default_bt_id) or default_bt_id
                ok, msg, _ = BillTrackingModel.save_bill(request.form, bt_id, uid, loc_id)
        except Exception as ex:
            ok, msg = False, f'Error: {ex}'
        flash(msg, 'success' if ok else 'danger')
        return redirect(url_for('bill_tracking.bill_entry', slug=slug, **request.args.to_dict()))

    page = max(1, safe_int(request.args.get('page'), 1))
    searched = request.args.get('searched') == '1'
    filters = {
        'fin_id': request.args.get('fin_id', ''),
        'ddo_id': request.args.get('ddo_id', default_ddo_id if mode != 'provision' else '') if not searched else request.args.get('ddo_id', ''),
        'sector_id': request.args.get('sector_id', ''),
        'fund_id': request.args.get('fund_id', ''),
        'anc_id': request.args.get('anc_id', ''),
        'soe_id': request.args.get('soe_id', ''),
        'bill_no': request.args.get('bill_no', ''),
        'manual_bill_no': request.args.get('manual_bill_no', ''),
        'gross_amt': request.args.get('gross_amt', ''),
        'file_no': request.args.get('file_no', ''),
        'file_name': request.args.get('file_name', ''),
        'from_date': request.args.get('from_date', fy.get('from_dmy', '01/04/2026')),
        'to_date': request.args.get('to_date', fy.get('to_dmy', '31/03/2027')),
    }

    rows, total = [], 0
    auto_no_label = ''
    if mode == 'imprest_adv':
        rows, total, auto_no_label = BillTrackingModel.get_imprest_advances_paginated(fy['id'], page, 10)
    elif mode in ('transfer', 'exp_transfer'):
        rows, total = BillTrackingModel.get_bill_transfers(fy['id'], mode == 'exp_transfer', page, 10)
    elif mode == 'provision':
        prov_rows, prov_total, auto_no_label = BillTrackingModel.get_expenditure_provisions(filters, page, 10)
        if searched:
            rows, total = prov_rows, prov_total
    elif searched:
        rows, total = BillTrackingModel.get_bills(filters, bill_type_ids=filter_bt_ids, page=page, per_page=10)

    pagination, page_range = _paginate(page, 10, total)
    extra_ctx = {}
    if mode in ('medical', 'ta'):
        extra_ctx.update(
            locations=BillTrackingModel.get_locations(),
            departments=BillTrackingModel.get_departments(),
            designations=BillTrackingModel.get_designations(),
        )
    elif mode == 'sal_ded':
        extra_ctx.update(deduction_heads=BillTrackingModel.get_deduction_heads())
    elif mode == 'stipend':
        extra_ctx.update(
            degrees=DB.fetch_all("SELECT pk_degreeid AS id, degreename AS name FROM SMS_Degree_Mst WHERE degreename NOT LIKE '%---%' ORDER BY degreename"),
            acad_sessions=BillTrackingModel.get_academic_sessions(),
        )

    return render_template(
        'bill_tracking/bill_entry.html',
        slug=slug, heading=heading, mode=mode, default_bt_id=default_bt_id,
        fy=fy, default_ddo_id=default_ddo_id, auto_no_label=auto_no_label,
        today_dmy=datetime.now().strftime('%d/%m/%Y'),
        filters=filters, searched=searched, rows=rows, pagination=pagination, page_range=page_range,
        ddos=BillTrackingModel.get_ddos(), sectors=BillTrackingModel.get_sectors(),
        fund_types=BillTrackingModel.get_fund_types(), schemes=BillTrackingModel.get_schemes(filters['fund_id'] or None),
        soes=BillTrackingModel.get_soes(), bill_types=BillTrackingModel.get_bill_types(),
        party_cats=BillTrackingModel.get_party_categories(), parties=BillTrackingModel.get_parties(limit=250),
        auditors=BillTrackingModel.get_auditors(), taxes=BillTrackingModel.get_taxes(),
        objection_bills=BillTrackingModel.get_objection_bills(default_ddo_id, filter_bt_ids),
        provision_files=BillTrackingModel.get_provision_files(default_ddo_id, fy['id']),
        **extra_ctx,
    )


@bill_tracking_bp.route('/bill_print/<bill_id>')
def bill_print_pdf(bill_id):
    detail = BillTrackingModel.get_bill_full_detail(bill_id)
    if not detail:
        flash('Bill record not found.', 'warning')
        return redirect(url_for('bill_tracking.report_page', slug='bill_cycle'))
    m = detail['mst']
    pmode = (request.args.get('mode') or '').strip().lower()
    headers = ['S.No.', 'Particulars / Party', 'Firm Bill No.', 'Date', 'Amount (Rs.)']
    rows = []
    for i, f in enumerate(detail['fvc'], 1):
        rows.append([i, f"{f['party_name'] or ''} - {f['Description'] or ''}".strip(' -'), f['FarmBillNo'] or '-', f['firm_date'] or '-', f"{float(f['amount'] or 0):,.2f}"])
    if not rows:
        rows.append([1, f"{m.get('in_favour_of') or m.get('InFavourOf') or m.get('ddo_name') or ''} — {m.get('Remarks') or m.get('bill_type')}", m.get('ManualBillNo') or '-', m.get('bill_date_fmt') or '-', f"{float(m.get('GrossBillAmount') or m.get('BillAmount') or 0):,.2f}"])
    for t in detail['taxes']:
        rows.append(['', f"Deduction: {t['tax_name']} ({t['pct']}%)", '-', '-', f"-{float(t['amount'] or 0):,.2f}"])
    net = float(m.get('BillAmount') or 0)
    title_prefix = 'BANK SCROLL — ' if pmode == 'bank_scroll' else ('BILL VOUCHER (WITHOUT BUDGET) — ' if pmode == 'no_budget' else 'BILL VOUCHER — ')
    meta = {'DDO / Dept': m.get('ddo_name') or '-', 'Gross / Net': f"Rs. {float(m.get('GrossBillAmount') or net):,.2f} / Rs. {net:,.2f}"}
    if pmode != 'no_budget':
        meta['Fund / Scheme'] = f"{m.get('fund_type') or '-'} / {m.get('scheme_name') or '-'}"
        meta['SOE'] = m.get('soe_name') or '-'
    buf = generate_crystal_pdf(
        title=f"{title_prefix}{(m.get('bill_type') or 'BILL').upper()}",
        subtitle=f"Bill No: {m.get('AutogenerateBillNo') or m.get('ManualBillNo')} | Date: {m.get('bill_date_fmt')} | F.Y.: {m.get('fin_year')}",
        filters_meta=meta,
        headers=headers, rows=rows,
        totals_row=['', 'NET PAYABLE AMOUNT', '', '', f'{net:,.2f}'],
        landscape_mode=False, amount_in_words_value=net,
        signature_labels=['Prepared By / Clerk', 'Drawing & Disbursing Officer', 'Auditor / Pay Cell'],
    )
    resp = make_response(buf.getvalue())
    resp.headers['Content-Type'] = 'application/pdf'
    resp.headers['Content-Disposition'] = f'inline; filename="Bill_{bill_id}.pdf"'
    return resp


# ------------------------------------------------------------------
# APPROVAL PROCESS (ALL 5 LIVE PAGES)
# ------------------------------------------------------------------
@bill_tracking_bp.route('/approval/<stage>', methods=['GET', 'POST'])
def approval_page(stage):
    titles = {
        'bills': 'Approval Bills',
        'internal': 'Approve Internal Auditor',
        'rsa': 'Approve RSA/JD Auditor',
        'external': 'Approve External Auditor',
        'paycell': 'Pay Cell Approval',
    }
    heading = titles.get(stage, 'Approval Bills')
    uid = session.get('user_id')
    fy = BillTrackingModel.get_active_fin_year(uid)
    default_ddo_id = BillTrackingModel.get_user_default_ddo(uid)

    if request.method == 'POST':
        bill_ids = [b.strip() for b in request.form.getlist('bill_ids') if (b or '').strip()]
        single_id = (request.form.get('bill_id') or '').strip()
        if single_id and single_id not in bill_ids:
            bill_ids.append(single_id)
        if not bill_ids:
            flash('Please select at least one bill to process.', 'warning')
        else:
            st = request.form.get('action_status') or 'A'
            rem = request.form.get('remarks') or ''
            sent = bool(request.form.get('send_to_acct'))
            ok_cnt, msgs = 0, []
            for bid in bill_ids:
                ok, cat, msg = BillTrackingModel.approve_bill(bid, stage, st, rem, uid, send_to_acct=sent)
                if ok:
                    ok_cnt += 1
                else:
                    msgs.append(msg)
            if ok_cnt:
                flash(f"Processed {ok_cnt} bill(s) successfully.", 'success')
            elif msgs:
                flash(msgs[0], 'warning')
        return redirect(url_for('bill_tracking.approval_page', stage=stage, **request.args.to_dict()))

    searched = request.args.get('searched') == '1'
    default_ddo_val = default_ddo_id if stage in ('bills', 'paycell') else ''
    default_status = 'A' if stage == 'bills' else 'P'
    filters = {
        'fin_id': request.args.get('fin_id', ''),
        'ddo_id': request.args.get('ddo_id', default_ddo_val) if not searched else request.args.get('ddo_id', ''),
        'sector_id': request.args.get('sector_id', ''),
        'fund_id': request.args.get('fund_id', ''),
        'anc_id': request.args.get('anc_id', ''),
        'soe_id': request.args.get('soe_id', ''),
        'bill_type_id': request.args.get('bill_type_id', ''),
        'approval_level_id': request.args.get('approval_level_id', ''),
        'pay_cell_id': request.args.get('pay_cell_id', ''),
        'status': default_status if stage == 'bills' else request.args.get('status', default_status),
        'from_date': request.args.get('from_date', fy.get('from_dmy', '01/04/2026')),
        'to_date': request.args.get('to_date', fy.get('to_dmy', '31/03/2027')),
        'bill_no': request.args.get('bill_no', ''),
        'manual_bill_no': request.args.get('manual_bill_no', ''),
        'scroll_no': request.args.get('scroll_no', ''),
        'gross_amt': request.args.get('gross_amt', ''),
        'net_amt': request.args.get('net_amt', ''),
    }
    page = max(1, safe_int(request.args.get('page'), 1))
    rows, total = ([], 0)
    if searched:
        rows, total = BillTrackingModel.get_bills(filters, page=page, per_page=25)
    pagination, page_range = _paginate(page, 25, total)
    levels = BillTrackingModel.get_approval_levels_filtered(filters['ddo_id'], filters['sector_id'], filters['bill_type_id']) if stage == 'bills' else []
    return render_template(
        'bill_tracking/approval.html',
        stage=stage, heading=heading, fy=fy, filters=filters, searched=searched,
        today_dmy=datetime.now().strftime('%d/%m/%Y'),
        rows=rows, pagination=pagination, page_range=page_range,
        ddos=BillTrackingModel.get_ddos(), sectors=BillTrackingModel.get_sectors(),
        fund_types=BillTrackingModel.get_fund_types(), schemes=BillTrackingModel.get_schemes(filters['fund_id'] or None),
        soes=BillTrackingModel.get_soes(), bill_types=BillTrackingModel.get_bill_types(False),
        levels=levels, paycells=BillTrackingModel.get_paycells(),
    )


# ------------------------------------------------------------------
# REPORTS (ALL 7 LIVE PAGES)
# ------------------------------------------------------------------
@bill_tracking_bp.route('/report/medical_emp_pdf/<emp_id>')
def medical_emp_pdf(emp_id):
    from_date = request.args.get('from_date', '')
    to_date = request.args.get('to_date', '')
    rows = BillTrackingModel.get_medical_employee_bills(emp_id, from_date, to_date)
    emp_label = f"{rows[0]['empcode']} - {rows[0]['empname']} ({rows[0]['designation']})" if rows else emp_id
    headers = ['S.No.', 'Bill Date', 'Bill No.', 'From Date', 'To Date', 'Amount (Rs.)', 'Remarks']
    data = [[i + 1, r['bill_date'], r['bill_no'], r['from_date'] or '-', r['to_date'] or '-', f"{float(r['amount'] or 0):,.2f}", r['remarks'] or ''] for i, r in enumerate(rows)]
    tot = sum(float(r['amount'] or 0) for r in rows)
    buf = generate_crystal_pdf(
        title='MEDICAL BILL REGISTER (EMPLOYEE WISE)',
        subtitle=f"Employee: {emp_label} | Period: {from_date or '-'} to {to_date or '-'}",
        filters_meta={'Employee': emp_label, 'Records': len(rows)},
        headers=headers, rows=data,
        totals_row=['', '', '', '', 'TOTAL', f"{tot:,.2f}", ''],
        landscape_mode=True,
        signature_labels=['Bill Clerk', 'Accounts Officer', 'Comptroller'],
    )
    resp = make_response(buf.getvalue())
    resp.headers['Content-Type'] = 'application/pdf'
    resp.headers['Content-Disposition'] = f'inline; filename="Medical_Register_{emp_id}.pdf"'
    return resp


@bill_tracking_bp.route('/report/<slug>')
def report_page(slug):
    if slug == 'salary_slip':
        return redirect(url_for('payroll.salary_slip'))
    if slug == 'deductions_pay_sheet':
        return redirect(url_for('payroll.deductions_pay_sheet'))

    titles = {
        'budget_register': 'Budget Register',
        'bill_cycle': 'Bill Cycle Report',
        'bill_receipt_register': 'Bill Receipt Register',
        'medical_register': 'Medical Bill Register (Employee Wise)',
        'bill_approval_report': 'Bill Report',
    }
    heading = titles.get(slug, 'Bill Tracking Report')
    uid = session.get('user_id')
    fy = BillTrackingModel.get_active_fin_year(uid)
    default_ddo_id = BillTrackingModel.get_user_default_ddo(uid)
    fetched = request.args.get('fetch') == '1'
    filters = {
        'fin_id': request.args.get('fin_id', fy['id'] if slug == 'budget_register' else ''),
        'ddo_id': request.args.get('ddo_id', default_ddo_id) if not fetched else request.args.get('ddo_id', ''),
        'sector_id': request.args.get('sector_id', ''),
        'fund_id': request.args.get('fund_id', ''),
        'anc_id': request.args.get('anc_id', ''),
        'soe_id': request.args.get('soe_id', ''),
        'bill_type_id': request.args.get('bill_type_id', ''),
        'party_cat_id': request.args.get('party_cat_id', ''),
        'party_id': request.args.get('party_id', ''),
        'auditor_type': request.args.get('auditor_type', ''),
        'sent_to_acct': request.args.get('sent_to_acct', 'All'),
        'desig_id': request.args.get('desig_id', ''),
        'from_date': request.args.get('from_date', fy.get('from_dmy', '01/04/2026')),
        'to_date': request.args.get('to_date', fy.get('to_dmy', '31/03/2027')),
        'bill_no': request.args.get('bill_no', ''),
        'manual_bill_no': request.args.get('manual_bill_no', ''),
        'scroll_no': request.args.get('scroll_no', ''),
        'gross_amt': request.args.get('gross_amt', ''),
        'net_amt': request.args.get('net_amt', ''),
        'emp_code': request.args.get('emp_code', ''),
        'emp_name': request.args.get('emp_name', ''),
        'is_paycell': request.args.get('is_paycell', ''),
        'report_type': request.args.get('report_type', 'PDF'),
    }
    exp = (request.args.get('export') or '').lower()
    if slug == 'bill_receipt_register' and fetched and not exp:
        exp = 'pdf'
    if slug == 'bill_approval_report' and exp == 'auto':
        exp = 'excel' if filters['report_type'].lower() == 'excel' else 'pdf'

    rows, budget_sanction = [], 0.0
    headers, data = [], []
    if fetched or exp:
        if slug == 'budget_register':
            reg = BillTrackingModel.get_budget_register(filters)
            budget_sanction = reg['sanction']
            rows = reg['rows']
            headers = ['S.No.', 'Bill Date/Transfer Date', 'Bill No.', 'Remarks', 'Gross Amount', 'Net Amount', 'Total Expenditure', 'Balance', 'Narration', 'Bill Transfer Info', 'Bill Submitted']
            data = [[i + 1, r['bill_date'], r['bill_no'], r['remarks'], f"{float(r['gross_amt'] or 0):.2f}", f"{float(r['net_amt'] or 0):.2f}", f"{float(r['total_exp'] or 0):.2f}", f"{float(r['balance'] or 0):.2f}", r['narration'], r['transfer_info'], r['is_submitted']] for i, r in enumerate(rows)]
        elif slug == 'bill_approval_report':
            rows = BillTrackingModel.get_bill_approval_report(filters)
            headers = ['S.No.', 'Budget Department', 'Bill Date', 'Bill No.', 'Bill Type', 'Party Name', 'Bill Department', 'DDO', 'RAO', 'Auditor', 'PayCell', 'VoucherMarking', 'ChequeMarking', 'BillPosting']
            data = [[i + 1, r['budget_dept'], r['bill_date'], r['bill_no'], r['bill_type'], r['party_name'], r['bill_dept'], r['ddo_st'], r['rao_st'], r['auditor_st'], r['paycell_st'], r['voucher_marking'], r['cheque_marking'], r['bill_posting']] for i, r in enumerate(rows)]
        elif slug == 'medical_register':
            rows = BillTrackingModel.get_medical_register(filters)
            headers = ['S.No.', 'Employee Code', 'Employee Name', 'Designation', 'Total Amount']
            data = [[i + 1, r['empcode'], r['empname'], r['designation'], f"{float(r['total_amount'] or 0):.2f}"] for i, r in enumerate(rows)]
        else:
            rows, _ = BillTrackingModel.get_bills(filters, page=1, per_page=300)
            headers = ['S.No.', 'Bill Date', 'Bill No.', 'Manual Bill No', 'Bill Type', 'DDO/Department', 'Gross Amount', 'Net Amount']
            data = [[i + 1, r['bill_date'], r['bill_no'], r['manual_bill_no'], r['bill_type'], r['ddo_name'], f"{float(r['gross_amt'] or 0):.2f}", f"{float(r['net_amt'] or 0):.2f}"] for i, r in enumerate(rows)]

    if exp == 'excel':
        return _export_excel(f'bill_tracking_{slug}.xlsx', headers, data)
    if exp == 'pdf':
        fname = 'ExportedReport.pdf' if slug == 'bill_receipt_register' else f'bill_tracking_{slug}.pdf'
        buf = generate_crystal_pdf(
            title=heading.upper(),
            subtitle=f"Period: {filters['from_date']} to {filters['to_date']} | F.Y.: {fy['name']} | Records: {len(data)}",
            filters_meta={'Report': heading, 'Period': f"{filters['from_date']} - {filters['to_date']}", 'Count': len(data)},
            headers=headers, rows=data, landscape_mode=True,
            signature_labels=['Bill Clerk', 'Accounts Officer / Auditor', 'Comptroller'],
        )
        resp = make_response(buf.getvalue())
        resp.headers['Content-Type'] = 'application/pdf'
        resp.headers['Content-Disposition'] = f'inline; filename="{fname}"'
        return resp

    return render_template(
        'bill_tracking/report.html',
        slug=slug, heading=heading, fy=fy, filters=filters, fetched=fetched,
        rows=rows, budget_sanction=budget_sanction,
        fin_years=BillTrackingModel.get_fin_years(),
        ddos=BillTrackingModel.get_ddos(), sectors=BillTrackingModel.get_sectors(),
        fund_types=BillTrackingModel.get_fund_types(), schemes=BillTrackingModel.get_schemes(filters['fund_id'] or None),
        soes=BillTrackingModel.get_soes(), bill_types=BillTrackingModel.get_bill_types(False),
        party_cats=BillTrackingModel.get_party_categories(),
        parties=BillTrackingModel.get_parties(filters['party_cat_id'] or None, limit=400),
        designations=BillTrackingModel.get_designations() if slug == 'medical_register' else [],
    )


# ------------------------------------------------------------------
# TTP / RTP TOUR DIARY (ALL 9 LIVE PAGES)
# ------------------------------------------------------------------
@bill_tracking_bp.route('/tour/<slug>', methods=['GET', 'POST'])
def tour_page(slug):
    uid = session.get('user_id')
    fy = BillTrackingModel.get_active_fin_year(uid)
    titles = {
        'rtp': 'Employee Tour Details',
        'ttp': 'Tentative Tour Programme (TTP)',
        'level_master': 'Assistants Approval Level Master',
        'user_map': 'Assistant Approval Level & Assistant Mapping',
        'adfas_map': 'AD(FAS) Mapping With Subject',
        'approve_assistant': 'Assistant Bills Approval',
        'approve_hod': 'HOD Approval Bills',
        'approve_controlling': 'Controlling Officer Approval Bills',
        'approve_vc': 'VC Approval Bills',
    }
    heading = titles.get(slug, 'TTP/RTP Program')

    if request.method == 'POST':
        act = (request.form.get('action') or 'SAVE').strip().upper()
        ok, cat, msg = False, 'danger', 'Unsupported action.'
        try:
            if slug in ('rtp', 'ttp'):
                ok, msg = BillTrackingModel.save_tour_program(request.form, session.get('emp_id'), uid, fy['id'])
                cat = 'success' if ok else 'danger'
            elif slug == 'level_master':
                if act == 'DELETE':
                    BillTrackingModel.delete_td_level(request.form.get('id'))
                    ok, cat, msg = True, 'success', 'Approval Level deleted.'
                else:
                    ok, msg = BillTrackingModel.save_td_level(request.form, uid)
                    cat = 'success' if ok else 'danger'
            elif slug == 'user_map':
                if act == 'DELETE':
                    BillTrackingModel.delete_td_user_map(request.form.get('id'))
                    ok, cat, msg = True, 'success', 'User mapping deleted.'
                else:
                    ok, msg = BillTrackingModel.save_td_user_map(request.form)
                    cat = 'success' if ok else 'danger'
            elif slug == 'adfas_map':
                if act == 'DELETE':
                    BillTrackingModel.delete_adfas_mapping(request.form.get('id'))
                    ok, cat, msg = True, 'success', 'AD(FAS) mapping deleted.'
                else:
                    ok, msg = BillTrackingModel.save_adfas_mapping(request.form)
                    cat = 'success' if ok else 'danger'
            elif slug.startswith('approve_'):
                tid = request.form.get('tour_id')
                st = request.form.get('action_status') or 'A'
                rem = request.form.get('remarks') or ''
                ok, cat, msg = BillTrackingModel.approve_tour_program(tid, heading, st, rem, uid)
        except Exception as ex:
            msg = f'Error: {ex}'
        flash(msg, cat)
        return redirect(url_for('bill_tracking.tour_page', slug=slug, **request.args.to_dict()))

    page = max(1, safe_int(request.args.get('page'), 1))
    searched = request.args.get('searched') == '1'
    now = datetime.now()
    m_start = f"01/{now.month:02d}/{now.year}"
    import calendar
    last_day = calendar.monthrange(now.year, now.month)[1]
    m_end = f"{last_day:02d}/{now.month:02d}/{now.year}"
    filters = {
        'from_date': request.args.get('from_date', m_start),
        'to_date': request.args.get('to_date', m_end),
        'dept_id': request.args.get('dept_id', ''),
        'level_id': request.args.get('level_id', ''),
        'emp_id': request.args.get('emp_id', ''),
        'status': request.args.get('status', 'P'),
    }
    rows, total = [], 0
    extra = {}
    if slug == 'level_master':
        rows, total = BillTrackingModel.get_td_levels(page, 10)
    elif slug == 'user_map':
        rows = BillTrackingModel.get_td_user_maps(); total = len(rows)
        all_lvls, _ = BillTrackingModel.get_td_levels(1, 200)
        extra.update(td_levels=all_lvls, users=BillTrackingModel.search_users('', 150),
                     employees=BillTrackingModel.search_employees(limit=150))
    elif slug == 'adfas_map':
        rows = BillTrackingModel.get_adfas_mappings(); total = len(rows)
        extra.update(specializations=BillTrackingModel.get_specializations(),
                     employees=BillTrackingModel.search_employees(limit=200))
    elif slug.startswith('approve_'):
        all_lvls, _ = BillTrackingModel.get_td_levels(1, 200)
        extra.update(td_levels=all_lvls, employees=BillTrackingModel.search_employees(limit=150))
        if searched:
            rows, total = BillTrackingModel.get_tour_programs(filters, page, 10)
    else:
        rows, total = BillTrackingModel.get_tour_programs(request.args.to_dict(), page, 10)
        extra.update(fund_types=BillTrackingModel.get_fund_types())

    pagination, page_range = _paginate(page, 10, total)
    depts = DB.fetch_all("SELECT pk_deptid AS id, description AS name FROM Department_Mst ORDER BY description")
    return render_template(
        'bill_tracking/tour.html',
        slug=slug, heading=heading, fy=fy, rows=rows, searched=searched,
        pagination=pagination, page_range=page_range, depts=depts,
        stations=BillTrackingModel.get_stations(),
        today_dmy=now.strftime('%d/%m/%Y'), cur_year=now.year, filters=filters, **extra,
    )
