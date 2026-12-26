import io
import math
from datetime import datetime
from flask import Blueprint, current_app, g, render_template, request, jsonify, session, redirect, url_for, flash, make_response
from openpyxl import Workbook
from app.db import DB
from app.models import NavModel
from app.models.bill_tracking import BillTrackingModel
from app.blueprints.budget_reports_pdf import build_styled_excel_bytes
from app.bill_tracking_reports import (
    build_temporary_advance_bill_pdf,
    build_imprest_bill_pdf,
    build_contingent_bill_pdf,
    build_medical_bill_pdf,
    build_ta_bill_pdf,
    build_salary_deduction_bill_pdf,
    build_gst_deduction_bill_pdf,
    build_other_deduction_bill_pdf,
    build_stipend_bill_pdf,
    build_hrms_bill_pdf,
    build_bill_cycle_report_pdf,
    build_bill_receipt_register_pdf,
    build_medical_emp_register_pdf,
    build_bill_approval_report_pdf,
)
from app.report_engine import generate_crystal_pdf
from app.security import is_portal_admin, safe_excel_cell, safe_filename, safe_float, safe_int, safe_str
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


# Exact UM_WebPage_Mst caption mapping for OWASP A01 per-page RBAC enforcement (Module 82)
BT_PAGE_CAPTION_MAP = {
    ('master', 'approval_level'): 'Approval Level Master',
    ('master', 'approval_emp_map'): 'Approval Level & Employee Mapping',
    ('master', 'party_category'): 'Party Category Master',
    ('master', 'party_master'): 'Party Master',
    ('master', 'party_ledger_map'): 'Party Ledger Mapping',
    ('master', 'auditor_master'): 'Auditor Master',
    ('master', 'party_search'): 'Party Search',
    ('master', 'station_master'): 'Station Master',
    ('master', 'change_fin_year'): 'Change Financial Year',
    ('master', 'tax_master'): 'Tax/Other Deduction Master',
    ('master', 'approval_hierarchy'): 'Approval Level Hierarchy',
    ('master', 'metacon_hierarchy'): 'METACON Approval Hierarchy',
    ('master', 'da_rate'): 'DA Rate Master',
    ('master', 'stipend_marking'): 'Student Stipend Marking',
    ('master', 'bill_config'): 'Bill Configuration',
    ('bill', 'temporary_advance'): 'Temporary Advance Bill',
    ('bill', 'imprest_advance'): 'Imprest Advance Bill',
    ('bill', 'imprest_bill'): 'Imprest Bill',
    ('bill', 'contingent_bill'): 'Contingent Bill',
    ('bill', 'refund_security'): 'Refund Security Bill',
    ('bill', 'medical_bill'): 'Medical Bill',
    ('bill', 'travelling_allowance'): 'Travelling Allowance',
    ('bill', 'salary_deduction_tax'): 'Salary Deduction/Tax Bill',
    ('bill', 'hrms_bill'): 'HRMS Bill',
    ('bill', 'transfer_bill'): 'Transfer Bill',
    ('bill', 'income_transfer'): 'Income Transfer Bill',
    ('bill', 'expenditure_provision'): 'Expenditure Provision',
    ('bill', 'expenditure_transfer'): 'Budget Expenditure Transfer',
    ('bill', 'gst_deduction'): 'GST Deduction Bill',
    ('bill', 'tds_deduction'): 'TDS/TCS Deduction Bill',
    ('bill', 'water_deduction'): 'Water Deduction Bill',
    ('bill', 'electricity_deduction'): 'Electricity Deduction Bill',
    ('bill', 'security_deduction'): 'Security Deduction Bill',
    ('bill', 'labour_cess_deduction'): 'Labour Cess Deduction Bill',
    ('bill', 'student_stipend'): 'Student Stipend/Scholorship Bill',
    ('bill', 'recovery_deduction'): 'Recovery Deduction Bill',
    ('approval', 'bills'): 'Approval Bills',
    ('approval', 'internal'): 'Approve Internal Auditor',
    ('approval', 'rsa'): 'Approve RSA/JD Auditor',
    ('approval', 'external'): 'Approve External Auditor',
    ('approval', 'paycell'): 'Pay Cell Approval',
    ('report', 'budget_register'): 'Budget Register',
    ('report', 'salary_slip'): 'Salary Slip / Pay Sheet',
    ('report', 'bill_cycle'): 'Bill Cycle Report',
    ('report', 'deductions_pay_sheet'): 'Deductions Pay Sheet',
    ('report', 'bill_receipt_register'): 'Bill Receipt Register',
    ('report', 'medical_register'): 'Medical Bill Register (Employee Wise)',
    ('report', 'bill_approval_report'): 'Bill Approval Report',
    ('tour', 'rtp'): 'RTP',
    ('tour', 'ttp'): 'TTP',
    ('tour', 'level_master'): 'TTP/RTP Approval Level Master',
    ('tour', 'user_map'): 'TTP/RTP Approval Level User Mapping',
    ('tour', 'adfas_map'): 'AD(FAS) Mapping With Subject',
    ('tour', 'approve_assistant'): 'TTP/RTP Assistant Approval',
    ('tour', 'approve_hod'): 'TTP/RTP HOD Approval',
    ('tour', 'approve_controlling'): 'TTP/RTP Controlling Officer Approval',
    ('tour', 'approve_vc'): 'TTP/RTP VC Approval',
}

_BT_ALL_TRUE = {'view': True, 'add': True, 'update': True, 'delete': True}
_BT_ALL_FALSE = {'view': False, 'add': False, 'update': False, 'delete': False}


def _bt_norm(txt):
    return " ".join(str(txt or '').strip().split()).lower()


def _get_bt_page_right(caption):
    uid = session.get('user_id')
    if not uid:
        return dict(_BT_ALL_FALSE)
    if is_portal_admin(uid):
        return dict(_BT_ALL_TRUE)
    loc = session.get('selected_loc') or ''
    rows = NavModel.get_user_page_rights(uid, loc) or []
    target = _bt_norm(caption)
    out = dict(_BT_ALL_FALSE)
    for r in rows:
        if str(r.get('fk_moduleId')) != '82':
            continue
        if _bt_norm(r.get('PageName') or r.get('menucaption')) == target:
            out['view'] = bool(out['view'] or r.get('AllowView'))
            out['add'] = bool(out['add'] or r.get('AllowAdd'))
            out['update'] = bool(out['update'] or r.get('AllowUpdate'))
            out['delete'] = bool(out['delete'] or r.get('AllowDelete'))
    return out


def _deny_bt(is_api=False, msg='You do not have permission to access this Bill Tracking page.'):
    if is_api:
        return jsonify({'error': 'Forbidden'}), 403
    flash(msg, 'danger')
    return redirect(url_for('bill_tracking.dashboard'))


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
    g.bt_page_right = dict(_BT_ALL_TRUE)

    # OWASP A01: Strict per-page UM_UserPageRights enforcement (Module 82)
    uid = session.get('user_id')
    if is_portal_admin(uid):
        return None
    ep = request.endpoint or ''
    va = request.view_args or {}
    req_caption = None
    if ep == 'bill_tracking.master_page':
        req_caption = BT_PAGE_CAPTION_MAP.get(('master', va.get('slug', '')))
        if not req_caption:
            return _deny_bt(is_api)
    elif ep == 'bill_tracking.bill_entry':
        req_caption = BT_PAGE_CAPTION_MAP.get(('bill', va.get('slug', '')))
        if not req_caption:
            return _deny_bt(is_api)
    elif ep == 'bill_tracking.approval_page':
        req_caption = BT_PAGE_CAPTION_MAP.get(('approval', va.get('stage', '')))
        if not req_caption:
            return _deny_bt(is_api)
    elif ep == 'bill_tracking.report_page':
        req_caption = BT_PAGE_CAPTION_MAP.get(('report', va.get('slug', '')))
        if not req_caption:
            return _deny_bt(is_api)
    elif ep == 'bill_tracking.tour_page':
        req_caption = BT_PAGE_CAPTION_MAP.get(('tour', va.get('slug', '')))
        if not req_caption:
            return _deny_bt(is_api)
    elif ep == 'bill_tracking.medical_emp_pdf':
        req_caption = 'Medical Bill Register (Employee Wise)'

    if req_caption:
        pr = _get_bt_page_right(req_caption)
        g.bt_page_right = pr
        if not pr['view']:
            return _deny_bt(is_api)
    return None


@bill_tracking_bp.context_processor
def inject_bt_page_right():
    return {
        'page_right': getattr(g, 'bt_page_right', dict(_BT_ALL_TRUE)),
        'is_admin': is_portal_admin(session.get('user_id')),
    }


def _paginate(page, per_page, total):
    tp = max(1, math.ceil(total / per_page))
    cur = min(max(1, page), tp)
    return (
        {'page': cur, 'per_page': per_page, 'total': total, 'total_pages': tp, 'has_prev': cur > 1, 'has_next': cur < tp},
        get_pagination_range(cur, tp),
    )


def _export_excel(filename, headers, rows, title='BILL TRACKING REPORT', subtitle=''):
    xls_bytes = build_styled_excel_bytes(
        headers, rows, title=title, subtitle=subtitle, sheet_name='Bill Tracking', freeze_col=2
    )
    resp = make_response(xls_bytes)
    resp.headers['Content-Type'] = 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet'
    safe_fn = safe_filename(filename, default='Bill_Tracking_Report', ext='.xlsx')
    resp.headers['Content-Disposition'] = f'attachment; filename="{safe_fn}"'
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
        sectors=BillTrackingModel.get_sectors_by_ddo(default_ddo_id, selected_fin_id),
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
    uid = session.get('user_id')
    return jsonify(BillTrackingModel.get_approval_levels_filtered(
        request.args.get('ddo_id', ''), request.args.get('sector_id', ''), request.args.get('bill_type_id', ''),
        with_order=(request.args.get('with_order') == '1'),
        user_id=uid, is_admin=is_portal_admin(uid),
    ))


@bill_tracking_bp.route('/api/approval_bill_types')
def api_approval_bill_types():
    uid = session.get('user_id')
    return jsonify(BillTrackingModel.get_approval_bill_types(
        request.args.get('ddo_id', ''), request.args.get('sector_id', ''),
        user_id=uid, is_admin=is_portal_admin(uid),
    ))


@bill_tracking_bp.route('/api/bill_approval_detail/<bill_id>')
def api_bill_approval_detail(bill_id):
    uid = session.get('user_id')
    is_adm = is_portal_admin(uid)
    def_ddo = BillTrackingModel.get_user_default_ddo(uid)
    if not BillTrackingModel.can_user_access_bill(bill_id, uid, default_ddo_id=def_ddo, is_admin=is_adm):
        return jsonify({'error': 'Forbidden'}), 403
    stage = (request.args.get('stage') or 'bills').strip().lower()
    summary = BillTrackingModel.get_bill_approval_summary(bill_id, stage=stage, user_id=uid, is_admin=is_adm)
    if not summary:
        return jsonify({'error': 'Not found'}), 404
    return jsonify(summary)


@bill_tracking_bp.route('/api/sectors')
def api_sectors():
    fy = BillTrackingModel.get_active_fin_year(session.get('user_id'))
    return jsonify(BillTrackingModel.get_sectors_by_ddo(request.args.get('ddo_id', ''), request.args.get('fin_id') or fy['id']))


@bill_tracking_bp.route('/api/sections')
def api_sections():
    return jsonify(BillTrackingModel.get_sections_by_dept(request.args.get('dept_id', '')))


@bill_tracking_bp.route('/api/users')
def api_users():
    return jsonify(BillTrackingModel.search_users(request.args.get('q', ''), limit=100))


@bill_tracking_bp.route('/api/schemes')
def api_schemes():
    fy = BillTrackingModel.get_active_fin_year(session.get('user_id'))
    fid = request.args.get('fin_id') or BillTrackingModel.get_fin_id_for_date(request.args.get('from_date'), fy['id'])
    return jsonify(BillTrackingModel.get_schemes_filtered(
        ddo_id=request.args.get('ddo_id', ''),
        sector_id=request.args.get('sector_id', ''),
        fund_id=request.args.get('fund_id', ''),
        fin_id=fid,
    ))


@bill_tracking_bp.route('/api/soes')
def api_soes():
    fy = BillTrackingModel.get_active_fin_year(session.get('user_id'))
    fid = request.args.get('fin_id') or BillTrackingModel.get_fin_id_for_date(request.args.get('from_date'), fy['id'])
    return jsonify(BillTrackingModel.get_soes_filtered(
        ddo_id=request.args.get('ddo_id', ''),
        sector_id=request.args.get('sector_id', ''),
        fund_id=request.args.get('fund_id', ''),
        anc_id=request.args.get('anc_id', ''),
        fin_id=fid,
    ))


@bill_tracking_bp.route('/api/auditors')
def api_auditors():
    return jsonify(BillTrackingModel.get_bill_auditors(request.args.get('auditor_type', 'I')))


@bill_tracking_bp.route('/api/parties')
def api_parties():
    unmapped = request.args.get('unmapped') == '1'
    inc_id = safe_int(request.args.get('include_id'), 0) or None
    cat_id = request.args.get('cat_id') or None
    # Load all parties for selected category (live FIRM category has ~6,400 rows)
    return jsonify(BillTrackingModel.get_parties(
        cat_id=cat_id,
        limit=0 if (unmapped or cat_id) else 500,
        unmapped_only=unmapped and bool(cat_id),
        include_party_id=inc_id,
        order_by_pk=unmapped,
    ))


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


@bill_tracking_bp.route('/api/pending_ta_requests')
def api_pending_ta_requests():
    page = max(1, safe_int(request.args.get('page'), 1))
    rows, total = BillTrackingModel.get_pending_ta_requests(page, 10)
    total_pages = max(1, (total + 9) // 10)
    return jsonify({'rows': rows, 'page': page, 'total': total, 'total_pages': total_pages})


@bill_tracking_bp.route('/api/hrms_salary_bills')
def api_hrms_salary_bills():
    ddo_id = request.args.get('ddo_id') or BillTrackingModel.get_user_default_ddo(session.get('user_id'))
    return jsonify(BillTrackingModel.get_pending_salary_bills(ddo_id, request.args.get('bill_type_id', 0)))


@bill_tracking_bp.route('/api/sal_deduction_bills')
def api_sal_deduction_bills():
    ddo_id = request.args.get('ddo_id') or BillTrackingModel.get_user_default_ddo(session.get('user_id'))
    return jsonify(BillTrackingModel.get_pending_sal_deduction_bills(
        ddo_id, request.args.get('party_id', 0), request.args.get('month_id', 0),
        request.args.get('year_id', 0), request.args.get('hrms_bt_id', 0),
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
        pr = getattr(g, 'bt_page_right', _BT_ALL_TRUE)
        if act == 'DELETE' and not pr.get('delete'):
            flash('You do not have delete permission on this page.', 'danger')
            return redirect(url_for('bill_tracking.master_page', slug=slug, **request.args.to_dict()))
        if act != 'DELETE' and not (pr.get('add') or pr.get('update')):
            flash('You do not have permission to save or modify records on this page.', 'danger')
            return redirect(url_for('bill_tracking.master_page', slug=slug, **request.args.to_dict()))
        ok, msg = False, 'Unsupported action.'
        try:
            if slug == 'approval_level':
                if act == 'DELETE':
                    ok, msg = BillTrackingModel.delete_approval_level(request.form.get('id'))
                else:
                    form_data = request.form.to_dict()
                    form_data['ddo_id'] = default_ddo_id
                    ok, msg = BillTrackingModel.save_approval_level(form_data, uid)
            elif slug == 'approval_emp_map':
                if act == 'DELETE':
                    ok, msg = BillTrackingModel.delete_approval_emp_mapping(request.form.get('id'))
                else:
                    ok, msg = BillTrackingModel.save_approval_emp_mapping(request.form)
            elif slug == 'party_category':
                if act == 'DELETE':
                    ok, msg = BillTrackingModel.delete_party_category(request.form.get('id'))
                else:
                    ok, msg = BillTrackingModel.save_party_category(request.form)
            elif slug == 'party_master':
                if act == 'DELETE':
                    ok, msg = BillTrackingModel.delete_party(request.form.get('id'))
                else:
                    ok, msg = BillTrackingModel.save_party(request.form, loc_id)
            elif slug == 'party_ledger_map':
                if act == 'DELETE':
                    ok, msg = BillTrackingModel.delete_party_ledger_map(request.form.get('id'))
                else:
                    ok, msg = BillTrackingModel.save_party_ledger_map(request.form.get('party_id'), request.form.get('ledger_id'))
            elif slug == 'auditor_master':
                if act == 'DELETE':
                    ok, msg = BillTrackingModel.delete_auditor(request.form.get('id'))
                else:
                    ok, msg = BillTrackingModel.save_auditor(request.form, loc_id)
            elif slug == 'station_master':
                if act == 'DELETE':
                    ok, msg = BillTrackingModel.delete_station(request.form.get('id'))
                else:
                    ok, msg = BillTrackingModel.save_station(request.form)
            elif slug == 'change_fin_year':
                ok, msg = BillTrackingModel.change_user_fin_year(uid, request.form.get('fin_id'))
            elif slug == 'tax_master':
                if act == 'DELETE':
                    ok, msg = BillTrackingModel.delete_tax(request.form.get('id'))
                else:
                    ok, msg = BillTrackingModel.save_tax(request.form)
            elif slug in ('approval_hierarchy', 'metacon_hierarchy'):
                is_m = (slug == 'metacon_hierarchy')
                if act == 'DELETE':
                    ok, msg = BillTrackingModel.delete_hierarchy(request.form.get('id'), is_m)
                else:
                    form_data = request.form.to_dict()
                    form_data['ddo_id'] = default_ddo_id
                    ok, msg = BillTrackingModel.save_hierarchy(form_data, uid, is_m)
            elif slug == 'da_rate':
                if act == 'DELETE':
                    ok, msg = BillTrackingModel.delete_da_rate(request.form.get('id'))
                else:
                    ok, msg = BillTrackingModel.save_da_rate(request.form)
            elif slug == 'stipend_marking':
                if act == 'DELETE':
                    BillTrackingModel.delete_stipend_student(request.form.get('id'))
                    ok, msg = True, 'Student removed from stipend marking.'
                else:
                    ok, msg = BillTrackingModel.save_stipend_markings(request.form.getlist('student_ids'), uid)
            elif slug == 'bill_config':
                ok, msg = (True, 'Configuration deleted.') if act == 'DELETE' and BillTrackingModel.delete_bill_config(request.form.get('id')) else BillTrackingModel.save_bill_config(request.form, fy['id'])
        except Exception:
            current_app.logger.exception('Bill Tracking master_page error slug=%s act=%s', slug, act)
            ok, msg = False, 'Unable to complete the operation. Please verify your input or contact the administrator.'
        flash(msg, 'success' if ok else 'danger')
        redir_args = request.args.to_dict()
        redir_args.pop('edit_id', None)
        if slug in ('approval_level', 'approval_emp_map', 'approval_hierarchy', 'metacon_hierarchy'):
            for _k in ('sector_id', 'bill_type_id', 'bill_dept_id', 'app_id'):
                redir_args.pop(_k, None)
        return redirect(url_for('bill_tracking.master_page', slug=slug, **redir_args))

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
        edit_id = safe_int(request.args.get('edit_id'), 0)
        edit_row = BillTrackingModel.get_approval_level_by_id(edit_id) if edit_id else None
        if edit_row and edit_row.get('Fk_ddoId') != default_ddo_id:
            edit_row = None
        grid_sector_id = (request.args.get('sector_id') or '').strip()
        grid_bt_id = (request.args.get('bill_type_id') or '').strip()
        sel_sector_id = str(edit_row['Fk_sectorId']) if edit_row and edit_row.get('Fk_sectorId') else grid_sector_id
        sel_bt_id = str(edit_row['Fk_billTypeId']) if edit_row and edit_row.get('Fk_billTypeId') else grid_bt_id
        rows, total = BillTrackingModel.get_approval_levels(page, per_page, default_ddo_id, grid_sector_id, grid_bt_id)
        sectors_list = BillTrackingModel.get_sectors_by_ddo(default_ddo_id, fy['id'])
        if edit_row and edit_row.get('Fk_sectorId') and not any(str(s['id']) == str(edit_row['Fk_sectorId']) for s in sectors_list):
            sectors_list = list(sectors_list) + [{'id': edit_row['Fk_sectorId'], 'name': edit_row['sector_name']}]
        ctx.update(
            ddos=BillTrackingModel.get_ddos(),
            sectors=sectors_list,
            bill_types=BillTrackingModel.get_bill_types(True),
            edit_row=edit_row,
            sel_sector_id=sel_sector_id,
            sel_bt_id=sel_bt_id,
        )
    elif slug == 'approval_emp_map':
        edit_id = safe_int(request.args.get('edit_id'), 0)
        edit_row = BillTrackingModel.get_approval_emp_mapping_by_id(edit_id) if edit_id else None
        if edit_row and edit_row.get('ddo_id') != default_ddo_id:
            edit_row = None
        grid_sector_id = (request.args.get('sector_id') or '').strip()
        grid_bt_id = (request.args.get('bill_type_id') or '').strip()
        grid_app_id = (request.args.get('app_id') or '').strip()
        sel_sector_id = str(edit_row['sector_id']) if edit_row and edit_row.get('sector_id') else grid_sector_id
        sel_bt_id = str(edit_row['bill_type_id']) if edit_row and edit_row.get('bill_type_id') else grid_bt_id
        sel_app_id = str(edit_row['Fk_appId']) if edit_row and edit_row.get('Fk_appId') else grid_app_id
        rows, total = BillTrackingModel.get_approval_emp_mappings(
            page, per_page, default_ddo_id, grid_sector_id, grid_bt_id,
            '' if edit_row else grid_app_id
        )
        sectors_list = BillTrackingModel.get_sectors_by_ddo(default_ddo_id, fy['id'])
        if edit_row and edit_row.get('sector_id') and not any(str(s['id']) == str(edit_row['sector_id']) for s in sectors_list):
            sectors_list = list(sectors_list) + [{'id': edit_row['sector_id'], 'name': edit_row['sector_name']}]
        lvls = BillTrackingModel.get_approval_levels_filtered(default_ddo_id, sel_sector_id, sel_bt_id) if (sel_sector_id and sel_bt_id) else []
        ctx.update(
            ddos=BillTrackingModel.get_ddos(),
            sectors=sectors_list,
            bill_types=BillTrackingModel.get_bill_types(True),
            levels=lvls,
            users=BillTrackingModel.get_all_active_users(),
            employees=BillTrackingModel.get_all_employees_dropdown(),
            edit_row=edit_row,
            sel_sector_id=sel_sector_id,
            sel_bt_id=sel_bt_id,
            sel_app_id=sel_app_id,
        )
    elif slug == 'party_category':
        edit_id = safe_int(request.args.get('edit_id'), 0)
        edit_row = BillTrackingModel.get_party_category_by_id(edit_id) if edit_id else None
        all_rows = BillTrackingModel.get_party_categories()
        total = len(all_rows)
        tp = max(1, math.ceil(total / per_page))
        page = min(page, tp)
        rows = all_rows[(page - 1) * per_page : page * per_page]
        ctx.update(edit_row=edit_row)
    elif slug in ('party_master', 'party_search'):
        edit_id = safe_int(request.args.get('edit_id'), 0) if slug == 'party_master' else 0
        edit_row = BillTrackingModel.get_party_by_id(edit_id) if edit_id else None
        searched = any((request.args.get(k) or '').strip() for k in ('party_name', 'cat_id', 'pan', 'tin')) or (request.args.get('searched') == '1') or bool(edit_row)
        if searched:
            rows, total = BillTrackingModel.get_parties_paginated(
                page, per_page, request.args.get('party_name', '').strip(), request.args.get('cat_id', '').strip(),
                request.args.get('pan', '').strip(), request.args.get('tin', '').strip()
            )
        ctx.update(
            searched=searched,
            party_cats=BillTrackingModel.get_party_categories(),
            edit_row=edit_row,
            locations=BillTrackingModel.get_locations() if slug == 'party_master' else [],
            departments=BillTrackingModel.get_departments() if slug == 'party_master' else [],
            designations=BillTrackingModel.get_designations() if slug == 'party_master' else [],
        )
    elif slug == 'party_ledger_map':
        edit_id = safe_int(request.args.get('edit_id'), 0)
        edit_row = BillTrackingModel.get_party_ledger_map_by_id(edit_id) if edit_id else None
        rows, total = BillTrackingModel.get_party_ledger_mappings_paginated(
            page, per_page,
            request.args.get('group_q', '').strip(), request.args.get('ledger_q', '').strip(),
            request.args.get('cat_q', '').strip(), request.args.get('party_q', '').strip(),
        )
        ledgers_list = BillTrackingModel.get_ledgers(edit_row['group_id']) if (edit_row and edit_row.get('group_id')) else []
        if edit_row:
            parties_list = BillTrackingModel.get_parties(
                cat_id=edit_row.get('cat_id'), limit=0, unmapped_only=True,
                include_party_id=edit_row.get('id'), order_by_pk=True
            )
        else:
            parties_list = BillTrackingModel.get_parties(limit=0, unmapped_only=False, order_by_pk=True)
        ctx.update(
            edit_row=edit_row,
            party_cats=BillTrackingModel.get_party_categories(),
            groups=BillTrackingModel.get_groups(),
            ledgers=ledgers_list,
            parties=parties_list,
        )
    elif slug == 'auditor_master':
        edit_id = safe_int(request.args.get('edit_id'), 0)
        edit_row = BillTrackingModel.get_auditor_by_id(edit_id) if edit_id else None
        sel_atype = (edit_row['auditor_code'] if edit_row else (request.args.get('auditor_type') or 'I').strip().upper())
        if sel_atype not in ('I', 'E', 'O'):
            sel_atype = 'I'
        all_aud = BillTrackingModel.get_auditors_master(sel_atype)
        total = len(all_aud)
        rows = all_aud[(page - 1) * per_page : page * per_page]
        ctx.update(
            edit_row=edit_row,
            sel_atype=sel_atype,
            users=BillTrackingModel.get_all_active_users(),
            employees=BillTrackingModel.get_all_employees_dropdown(),
        )
    elif slug == 'station_master':
        edit_id = (request.args.get('edit_id') or '').strip()
        edit_row = BillTrackingModel.get_station_by_id(edit_id) if edit_id else None
        all_rows = BillTrackingModel.get_stations()
        total = len(all_rows)
        tp = max(1, math.ceil(total / per_page))
        page = min(page, tp)
        rows = all_rows[(page - 1) * per_page : page * per_page]
        ctx.update(edit_row=edit_row)
    elif slug == 'change_fin_year':
        loc_name = DB.fetch_scalar("SELECT locname FROM Location_Mst WHERE pk_locid = ?", [loc_id]) or 'Comptroller, Hisar'
        ddo_name = DB.fetch_scalar("SELECT Description FROM DDO_Mst WHERE pk_ddoid = ?", [default_ddo_id]) or 'Comptroller'
        is_custom_fy = bool(DB.fetch_scalar("SELECT TOP 1 1 FROM Acct_User_Configuration WHERE userid = ?", [safe_str(uid, 30)]))
        all_fys = list(reversed(BillTrackingModel.get_fin_years()))
        target_fys = [f for f in all_fys if f['id'] != fy['id']]
        ctx.update(fin_years=target_fys, loc_name=loc_name, ddo_name=ddo_name, fy_mode_label='Customized' if is_custom_fy else 'Default')
    elif slug == 'tax_master':
        edit_id = safe_int(request.args.get('edit_id'), 0)
        edit_row = BillTrackingModel.get_tax_by_id(edit_id) if edit_id else None
        all_rows = BillTrackingModel.get_taxes()
        total = len(all_rows)
        tp = max(1, math.ceil(total / per_page))
        page = min(page, tp)
        rows = all_rows[(page - 1) * per_page : page * per_page]
        ledgers_list = BillTrackingModel.get_ledgers(edit_row['group_id']) if (edit_row and edit_row.get('group_id')) else []
        ctx.update(
            edit_row=edit_row,
            groups=BillTrackingModel.get_groups(),
            ledgers=ledgers_list,
            parties=BillTrackingModel.get_deduction_parties(),
        )
    elif slug == 'approval_hierarchy':
        edit_id = safe_int(request.args.get('edit_id'), 0)
        edit_row = BillTrackingModel.get_hierarchy_by_id(edit_id, False) if edit_id else None
        if edit_row and edit_row.get('ddo_id') != default_ddo_id:
            edit_row = None
        grid_sector_id = (request.args.get('sector_id') or '').strip()
        grid_bt_id = (request.args.get('bill_type_id') or '').strip()
        sel_sector_id = str(edit_row['sector_id']) if edit_row and edit_row.get('sector_id') else grid_sector_id
        sel_bt_id = str(edit_row['bill_type_id']) if edit_row and edit_row.get('bill_type_id') else grid_bt_id
        rows, total = BillTrackingModel.get_hierarchies(page, per_page, False, default_ddo_id, grid_sector_id, grid_bt_id)
        sectors_list = BillTrackingModel.get_sectors_by_ddo(default_ddo_id, fy['id'])
        if edit_row and edit_row.get('sector_id') and not any(str(s['id']) == str(edit_row['sector_id']) for s in sectors_list):
            sectors_list = list(sectors_list) + [{'id': edit_row['sector_id'], 'name': edit_row['sector_name']}]
        lvls = BillTrackingModel.get_approval_levels_filtered(default_ddo_id, sel_sector_id, sel_bt_id) if (sel_sector_id and sel_bt_id) else []
        ctx.update(
            edit_row=edit_row,
            sel_sector_id=sel_sector_id,
            sel_bt_id=sel_bt_id,
            ddos=BillTrackingModel.get_ddos(),
            sectors=sectors_list,
            bill_types=BillTrackingModel.get_bill_types(True),
            levels=lvls,
            auditors=BillTrackingModel.get_auditors_hierarchy_dropdown(),
            paycells=BillTrackingModel.get_paycells(),
        )
    elif slug == 'metacon_hierarchy':
        edit_id = safe_int(request.args.get('edit_id'), 0)
        edit_row = BillTrackingModel.get_hierarchy_by_id(edit_id, True) if edit_id else None
        if edit_row and edit_row.get('ddo_id') != default_ddo_id:
            edit_row = None
        grid_sector_id = (request.args.get('sector_id') or '').strip()
        grid_bt_id = (request.args.get('bill_type_id') or '').strip()
        grid_bdept_id = (request.args.get('bill_dept_id') or '').strip()
        sel_sector_id = str(edit_row['sector_id']) if edit_row and edit_row.get('sector_id') else grid_sector_id
        sel_bt_id = str(edit_row['bill_type_id']) if edit_row and edit_row.get('bill_type_id') else grid_bt_id
        sel_bdept_id = str(edit_row['bill_ddo_id']) if edit_row and edit_row.get('bill_ddo_id') else grid_bdept_id
        rows, total = BillTrackingModel.get_hierarchies(page, per_page, True, default_ddo_id, grid_sector_id, grid_bt_id, grid_bdept_id)
        sectors_list = BillTrackingModel.get_sectors_by_ddo(default_ddo_id, fy['id'])
        if edit_row and edit_row.get('sector_id') and not any(str(s['id']) == str(edit_row['sector_id']) for s in sectors_list):
            sectors_list = list(sectors_list) + [{'id': edit_row['sector_id'], 'name': edit_row['sector_name']}]
        lvls = BillTrackingModel.get_approval_levels_filtered(default_ddo_id, sel_sector_id, sel_bt_id) if (sel_sector_id and sel_bt_id) else []
        bill_sections = BillTrackingModel.get_sections_by_dept(sel_bdept_id) if sel_bdept_id else []
        ctx.update(
            edit_row=edit_row,
            sel_sector_id=sel_sector_id,
            sel_bt_id=sel_bt_id,
            sel_bdept_id=sel_bdept_id,
            ddos=BillTrackingModel.get_ddos(),
            sectors=sectors_list,
            bill_depts=BillTrackingModel.get_metacon_bill_departments(default_ddo_id),
            bill_sections=bill_sections,
            bill_types=BillTrackingModel.get_bill_types(True),
            levels=lvls,
            auditors=BillTrackingModel.get_auditors_hierarchy_dropdown(),
            paycells=BillTrackingModel.get_paycells(),
        )
    elif slug == 'da_rate':
        edit_id = safe_int(request.args.get('edit_id'), 0)
        edit_row = BillTrackingModel.get_da_rate_by_id(edit_id) if edit_id else None
        all_rows = BillTrackingModel.get_da_rates()
        total = len(all_rows)
        tp = max(1, math.ceil(total / per_page))
        page = min(page, tp)
        rows = all_rows[(page - 1) * per_page : page * per_page]
        ctx.update(edit_row=edit_row)
    elif slug == 'stipend_marking':
        deg_id = safe_int(request.args.get('degree_id'), 0)
        rows, total = BillTrackingModel.get_stipend_marked_students(0, page, per_page)
        search_students = BillTrackingModel.get_students_for_stipend_marking(deg_id) if deg_id else []
        ctx.update(
            degrees=DB.fetch_all("SELECT pk_degreeid AS id, degreename AS name FROM SMS_Degree_Mst ORDER BY degreename ASC"),
            search_students=search_students,
            selected_degree_id=deg_id,
        )
    elif slug == 'bill_config':
        rows = []
        total = 0
        ctx.update(
            ddos=BillTrackingModel.get_ddos(),
            sectors=BillTrackingModel.get_sectors_by_ddo(default_ddo_id, fy['id']),
            bill_types=BillTrackingModel.get_bill_types(True),
            users=BillTrackingModel.get_all_active_users(),
        )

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
        is_adm = is_portal_admin(uid)
        enf_ddo = None if is_adm else (default_ddo_id or None)
        pr = getattr(g, 'bt_page_right', _BT_ALL_TRUE)
        if act == 'DELETE' and not pr.get('delete'):
            flash('You do not have delete permission on this page.', 'danger')
            return redirect(url_for('bill_tracking.bill_entry', slug=slug, **request.args.to_dict()))
        if act != 'DELETE' and not (pr.get('add') or pr.get('update')):
            flash('You do not have permission to save or modify bills on this page.', 'danger')
            return redirect(url_for('bill_tracking.bill_entry', slug=slug, **request.args.to_dict()))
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
                ok, msg = BillTrackingModel.delete_bill(request.form.get('id'), user_id=uid, default_ddo_id=default_ddo_id, is_admin=is_adm)
            elif act == 'UNDO_SUBMIT':
                ok, msg = BillTrackingModel.undo_submit_bill(request.form.get('id'), user_id=uid, default_ddo_id=default_ddo_id, is_admin=is_adm)
            else:
                bt_id = safe_int(request.form.get('bill_type_id'), default_bt_id) or default_bt_id
                ok, msg, _ = BillTrackingModel.save_bill(
                    request.form, bt_id, uid, loc_id,
                    enforce_ddo_id=enf_ddo,
                    lock_budget_ddo=(mode in ('imprest', 'security', 'income_transfer')),
                )
        except Exception:
            current_app.logger.exception('Bill Tracking bill_entry error slug=%s act=%s', slug, act)
            ok, msg = False, 'Unable to save bill. Please check your input or contact the administrator.'
        flash(msg, 'success' if ok else 'danger')
        redir_args = request.args.to_dict()
        redir_args.pop('edit_id', None)
        return redirect(url_for('bill_tracking.bill_entry', slug=slug, **redir_args))

    page = max(1, safe_int(request.args.get('page'), 1))
    searched = request.args.get('searched') == '1'
    edit_id = (request.args.get('edit_id') or '').strip()
    filters = {
        'fin_id': request.args.get('fin_id', ''),
        'ddo_id': default_ddo_id if mode in ('imprest', 'security', 'income_transfer') else (request.args.get('ddo_id', default_ddo_id if mode not in ('provision', 'sal_ded') else '') if not searched else request.args.get('ddo_id', '')),
        'sector_id': request.args.get('sector_id', '1' if (mode == 'sal_ded' and not searched) else ''),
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
    edit_ia = None
    edit_bill = None
    if mode == 'imprest_adv':
        rows, total, auto_no_label = BillTrackingModel.get_imprest_advances_paginated(fy['id'], page, 10, loc_id=loc_id)
        if edit_id:
            edit_ia = BillTrackingModel.get_imprest_advance_by_id(edit_id)
    elif mode in ('transfer', 'exp_transfer'):
        rows, total = BillTrackingModel.get_bill_transfers(fy['id'], mode == 'exp_transfer', page, 10, ddo_id=default_ddo_id)
    elif mode == 'provision':
        prov_rows, prov_total, auto_no_label = BillTrackingModel.get_expenditure_provisions(filters, page, 10, loc_id=loc_id, fin_id=fy['id'])
        if searched:
            rows, total = prov_rows, prov_total
    else:
        if edit_id:
            if BillTrackingModel.can_user_access_bill(edit_id, uid, default_ddo_id=default_ddo_id, is_admin=is_portal_admin(uid)):
                edit_bill = BillTrackingModel.get_bill_full_detail(edit_id)
                if edit_bill:
                    searched = True
            else:
                flash('You do not have permission to edit that bill.', 'danger')
        if searched:
            if mode in ('contingent', 'gst', 'deduction', 'imprest', 'security', 'stipend'):
                sm = 'bill_no_asc'
            elif mode in ('sal_ded', 'hrms'):
                sm = 'pk_asc'
            else:
                sm = 'date_desc'
            rows, total = BillTrackingModel.get_bills(
                filters, bill_type_ids=filter_bt_ids, page=page, per_page=10,
                sort_asc=(sm != 'date_desc'), sort_mode=sm,
            )

    pagination, page_range = _paginate(page, 10, total)
    extra_ctx = {}
    if mode == 'provision':
        extra_ctx['all_sectors'] = BillTrackingModel.get_sectors()
    if mode == 'security':
        extra_ctx['security_refunds'] = BillTrackingModel.get_pending_security_refunds(default_ddo_id)
        extra_ctx['security_soes'] = BillTrackingModel.get_soes()
    if mode in ('medical', 'ta'):
        extra_ctx.update(
            locations=BillTrackingModel.get_locations(),
            departments=BillTrackingModel.get_departments(),
            designations=BillTrackingModel.get_designations(),
        )
        if mode == 'ta':
            extra_ctx['journey_modes'] = BillTrackingModel.get_journey_modes()
    elif mode == 'sal_ded':
        extra_ctx.update(
            deduction_heads=BillTrackingModel.get_deduction_heads(),
            in_favour_list=BillTrackingModel.get_in_favour_of_list(),
        )
    elif mode == 'hrms':
        sal_bills = BillTrackingModel.get_pending_salary_bills(default_ddo_id, edit_bill['mst']['Fk_BillTypeId']) if (edit_bill and edit_bill.get('mst')) else []
        if edit_bill and edit_bill.get('sal_map') and edit_bill['sal_map'].get('fk_SalBillId'):
            sm = edit_bill['sal_map']
            if not any(str(x['id']) == str(sm['fk_SalBillId']) for x in sal_bills):
                sal_bills = [{'id': sm['fk_SalBillId'], 'name': sm['sal_billno'] or sm['fk_SalBillId']}] + list(sal_bills)
        extra_ctx.update(salary_bills=sal_bills)
    elif mode == 'stipend':
        extra_ctx.update(
            degrees=DB.fetch_all("SELECT pk_degreeid AS id, degreename AS name FROM SMS_Degree_Mst ORDER BY degreename ASC"),
            acad_sessions=BillTrackingModel.get_academic_sessions(),
        )

    em = edit_bill['mst'] if edit_bill else None
    e_ddo = em['Fk_ddoId'] if em else (filters['ddo_id'] or default_ddo_id)
    e_sec = em['Fk_SectorId'] if em else filters['sector_id']
    e_fund = em['Fk_FundId'] if em else filters['fund_id']
    e_anc = em['Fk_Anc'] if em else filters['anc_id']
    e_aud_type = 'E' if (em and em.get('IsExternalAuditor')) else 'I'
    form_schemes = BillTrackingModel.get_schemes_filtered(e_ddo, e_sec, e_fund, fy['id']) if e_fund else []
    form_soes = BillTrackingModel.get_soes_filtered(e_ddo, e_sec, e_fund, e_anc, fy['id']) if e_anc else []
    if mode == 'imprest_adv':
        pcats = [c for c in BillTrackingModel.get_party_categories() if c['id'] == 16 or 'HOD & DDO' in (c['name'] or '').upper()]
    elif mode == 'advance':
        pcats = BillTrackingModel.get_bill_party_categories()
    else:
        pcats = BillTrackingModel.get_party_categories()

    return render_template(
        'bill_tracking/bill_entry.html',
        slug=slug, heading=heading, mode=mode, default_bt_id=default_bt_id,
        fy=fy, default_ddo_id=default_ddo_id, auto_no_label=auto_no_label,
        today_dmy=datetime.now().strftime('%d/%m/%Y'),
        filters=filters, searched=searched, rows=rows, pagination=pagination, page_range=page_range,
        edit_ia=edit_ia, edit_bill=edit_bill,
        ddos=BillTrackingModel.get_ddos(),
        sectors=BillTrackingModel.get_sectors_by_ddo(e_ddo, fy['id']),
        bill_depts=BillTrackingModel.get_metacon_bill_departments(default_ddo_id),
        bill_sections=BillTrackingModel.get_sections_by_dept(em['fk_BillBepartment_Id'] if (em and em.get('fk_BillBepartment_Id')) else ''),
        fund_types=BillTrackingModel.get_fund_types(),
        schemes=form_schemes,
        soes=extra_ctx.get('security_soes') if mode == 'security' else form_soes,
        bill_types=BillTrackingModel.get_bill_types(True),
        party_cats=pcats,
        parties=[],
        auditors=BillTrackingModel.get_bill_auditors(e_aud_type),
        taxes=BillTrackingModel.get_taxes(),
        objection_bills=BillTrackingModel.get_objection_bills(default_ddo_id, filter_bt_ids),
        provision_files=BillTrackingModel.get_provision_files(default_ddo_id, fy['id']),
        **extra_ctx,
    )


@bill_tracking_bp.route('/bill_print/<bill_id>')
def bill_print_pdf(bill_id):
    uid = session.get('user_id')
    def_ddo = BillTrackingModel.get_user_default_ddo(uid)
    if not BillTrackingModel.can_user_access_bill(bill_id, uid, default_ddo_id=def_ddo, is_admin=is_portal_admin(uid)):
        flash('You do not have permission to view or print this bill.', 'danger')
        return redirect(url_for('bill_tracking.dashboard'))
    detail = BillTrackingModel.get_bill_full_detail(bill_id)
    if not detail:
        flash('Bill record not found.', 'warning')
        return redirect(url_for('bill_tracking.report_page', slug='bill_cycle'))
    m = detail['mst']
    pmode = (request.args.get('mode') or '').strip().lower()
    bt_id = m.get('Fk_BillTypeId')
    if pmode in ('', 'no_budget'):
        inc_b = (pmode != 'no_budget')
        buf = None
        fname = f"Bill_{bill_id}.pdf"
        if bt_id in (2, 5, 6):
            bs = BillTrackingModel.get_bill_print_balance_summary(bill_id) if inc_b else None
            buf = build_temporary_advance_bill_pdf(detail, bal_summary=bs, include_budget=inc_b)
            fname = f"AdvanceBill_{bill_id}.pdf"
        elif bt_id in (13, 14):
            bs = BillTrackingModel.get_bill_print_balance_summary(bill_id) if inc_b else None
            buf = build_imprest_bill_pdf(detail, bal_summary=bs, include_budget=inc_b)
            fname = f"ImprestBill_{bill_id}.pdf"
        elif bt_id == 1:
            bs = BillTrackingModel.get_bill_print_balance_summary(bill_id) if inc_b else None
            buf = build_contingent_bill_pdf(detail, bal_summary=bs, include_budget=inc_b)
            fname = f"ContingentBill_{bill_id}.pdf"
        elif bt_id == 3:
            bs = BillTrackingModel.get_bill_print_balance_summary(bill_id) if inc_b else None
            buf = build_medical_bill_pdf(detail, bal_summary=bs, include_budget=inc_b)
            fname = f"MedicalBill_{bill_id}.pdf"
        elif bt_id == 4:
            bs = BillTrackingModel.get_bill_print_balance_summary(bill_id) if inc_b else None
            buf = build_ta_bill_pdf(detail, bal_summary=bs, include_budget=inc_b)
            fname = f"TABill_{bill_id}.pdf"
        elif bt_id == 15:
            buf = build_salary_deduction_bill_pdf(detail)
            fname = f"DeductionBill_{bill_id}.pdf"
        elif bt_id == 42:
            bs = BillTrackingModel.get_bill_print_balance_summary(bill_id) if inc_b else None
            buf = build_gst_deduction_bill_pdf(detail, bal_summary=bs, include_budget=inc_b)
            fname = f"GSTBill_{bill_id}.pdf"
        elif bt_id in (46, 47, 48, 49, 50, 52):
            bs = BillTrackingModel.get_bill_print_balance_summary(bill_id) if inc_b else None
            buf = build_other_deduction_bill_pdf(detail, bal_summary=bs, include_budget=inc_b)
            fname = f"DeductionBill_{bill_id}.pdf"
        elif bt_id == 51:
            bs = BillTrackingModel.get_bill_print_balance_summary(bill_id) if inc_b else None
            buf = build_stipend_bill_pdf(detail, bal_summary=bs, include_budget=inc_b)
            fname = f"StipendBill_{bill_id}.pdf"
        elif bt_id in (7, 8, 34, 39, 41):
            hp = BillTrackingModel.get_hrms_bill_print_payload(bill_id)
            if hp:
                buf = build_hrms_bill_pdf(detail, hp, include_budget=inc_b)
                fname = f"HRMSBill_{bill_id}.pdf"
        if buf is not None:
            resp = make_response(buf.getvalue())
            resp.headers['Content-Type'] = 'application/pdf'
            safe_fn = safe_filename(fname, default='Bill', ext='.pdf')
            resp.headers['Content-Disposition'] = f'inline; filename="{safe_fn}"'
            return resp
    if pmode == 'details' and detail.get('ta_details'):
        headers = ['S.No.', 'Departure (From / Date)', 'Arrival (To / Date)', 'Mode / KM', 'Fare', 'Mileage', 'DA', 'Total (Rs.)']
        rows = []
        for i, td in enumerate(detail['ta_details'], 1):
            dep = f"{td['from_station']} ({td['from_date']} {td['from_hour']}:{td['from_min']} {td['from_ampm']})"
            arr = f"{td['to_station']} ({td['to_date']} {td['to_hour']}:{td['to_min']} {td['to_ampm']})"
            rows.append([i, dep, arr, f"{td['mode_name']} {td['journey_km']}".strip(), f"{float(td['journey_amt'] or 0):,.2f}", f"{float(td['mileage_amt'] or 0):,.2f}", f"{float(td['allowance_amt'] or 0):,.2f}", f"{float(td['total_amt'] or 0):,.2f}"])
    else:
        headers = ['S.No.', 'Particulars / Party', 'Firm Bill No.', 'Date', 'Amount (Rs.)']
        rows = []
        for i, f in enumerate(detail['fvc'], 1):
            rows.append([i, f"{f['party_name'] or ''} - {f['Description'] or ''}".strip(' -'), f['FarmBillNo'] or '-', f['firm_date'] or '-', f"{float(f['amount'] or 0):,.2f}"])
        if not rows and detail.get('med_relations'):
            for i, mr in enumerate(detail['med_relations'], 1):
                rows.append([i, f"{mr['patient_name']} ({mr['relation']}, Age {mr['age']}) - {mr['remarks']}".strip(' -'), '-', f"{mr['from_date']} to {mr['to_date']}", f"{float(mr['amount'] or 0):,.2f}"])
        if not rows:
            rows.append([1, f"{m.get('in_favour_of') or m.get('InFavourOf') or m.get('ddo_name') or ''} — {m.get('Remarks') or m.get('bill_type')}", m.get('ManualBillNo') or '-', m.get('bill_date_fmt') or '-', f"{float(m.get('GrossBillAmount') or m.get('BillAmount') or 0):,.2f}"])
        for t in detail['taxes']:
            rows.append(['', f"Deduction: {t['tax_name']} ({t['pct']}%)", '-', '-', f"-{float(t['amount'] or 0):,.2f}"])
    net = float(m.get('BillAmount') or 0)
    title_prefix = 'TA BILL DETAILS — ' if pmode == 'details' else ('BANK SCROLL — ' if pmode == 'bank_scroll' else ('BILL VOUCHER (WITHOUT BUDGET) — ' if pmode == 'no_budget' else 'BILL VOUCHER — '))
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
    safe_fn = safe_filename(f"Bill_{bill_id}", default='Bill', ext='.pdf')
    resp.headers['Content-Disposition'] = f'inline; filename="{safe_fn}"'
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
    is_adm = is_portal_admin(uid)
    fy = BillTrackingModel.get_active_fin_year(uid)
    default_ddo_id = BillTrackingModel.get_user_default_ddo(uid)

    if request.method == 'POST':
        pr = getattr(g, 'bt_page_right', _BT_ALL_TRUE)
        if not (pr.get('add') or pr.get('update')):
            flash('You do not have permission to approve or update bills on this page.', 'danger')
            return redirect(url_for('bill_tracking.approval_page', stage=stage, **request.args.to_dict()))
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
            rej_rsns = request.form.getlist('reject_reasons')
            ext_aud = (request.form.get('ext_auditor_id') or '').strip()
            trf_rem = (request.form.get('transfer_remarks') or '').strip()
            if st == 'T':
                if ext_aud:
                    rej_rsns = [ext_aud]
                if trf_rem and not rem:
                    rem = trf_rem
            scroll_no = (request.form.get('bill_receipt_no') or '').strip()
            send_acct_dt = (request.form.get('send_to_acct_date') or '').strip()
            ok_cnt, msgs = 0, []
            for bid in bill_ids:
                ok, cat, msg = BillTrackingModel.approve_bill(
                    bid, stage, st, rem, uid, send_to_acct=sent,
                    default_ddo_id=default_ddo_id, is_admin=is_adm, reject_reasons=rej_rsns,
                    scroll_no=scroll_no, send_acct_date=send_acct_dt,
                )
                if ok:
                    ok_cnt += 1
                else:
                    msgs.append(msg)
            if ok_cnt:
                flash(f"Processed {ok_cnt} bill(s) successfully.", 'success')
            elif msgs:
                flash(msgs[0], 'warning')
        return redirect(url_for('bill_tracking.approval_page', stage=stage, **request.args.to_dict()))

    searched = (request.args.get('searched') == '1') or (stage in ('paycell', 'external') and not request.args)
    is_central = is_adm or BillTrackingModel.is_central_bill_officer(uid)
    default_ddo_val = (default_ddo_id if stage in ('bills', 'paycell') else '')
    pc_ids = BillTrackingModel.get_user_paycell_ids(uid) if stage == 'paycell' else []
    default_pc_val = '' if stage == 'paycell' else (str(pc_ids[0]) if pc_ids else '')
    filters = {
        'fin_id': request.args.get('fin_id', ''),
        'ddo_id': request.args.get('ddo_id', default_ddo_val) if request.args else default_ddo_val,
        'sector_id': request.args.get('sector_id', ''),
        'fund_id': request.args.get('fund_id', ''),
        'anc_id': request.args.get('anc_id', ''),
        'soe_id': request.args.get('soe_id', ''),
        'bill_type_id': request.args.get('bill_type_id', ''),
        'approval_level_id': request.args.get('approval_level_id', ''),
        'pay_cell_id': request.args.get('pay_cell_id', default_pc_val) if request.args else default_pc_val,
        'status': request.args.get('status', 'P'),
        'from_date': request.args.get('from_date', fy.get('from_dmy', '01/04/2026')),
        'to_date': request.args.get('to_date', fy.get('to_dmy', '31/03/2027')),
        'bill_no': request.args.get('bill_no', ''),
        'manual_bill_no': request.args.get('manual_bill_no', ''),
        'scroll_no': request.args.get('scroll_no', ''),
        'gross_amt': request.args.get('gross_amt', ''),
        'net_amt': request.args.get('net_amt', ''),
    }
    page = max(1, safe_int(request.args.get('page'), 1))
    per_page = 60 if stage == 'paycell' else 10
    rows, total = ([], 0)
    if searched:
        rows, total = BillTrackingModel.get_approval_bills_paginated(
            filters, stage=stage, page=page, per_page=per_page, user_id=uid, is_admin=is_adm,
        )
    pagination, page_range = _paginate(page, per_page, total)
    levels = BillTrackingModel.get_approval_levels_filtered(
        filters['ddo_id'], filters['sector_id'], filters['bill_type_id'],
        with_order=True, user_id=uid, is_admin=is_adm,
    ) if stage in ('bills', 'rsa') else []
    bt_list = (
        BillTrackingModel.get_approval_bill_types(filters['ddo_id'], filters['sector_id'], user_id=uid, is_admin=is_adm)
        if stage == 'bills' else BillTrackingModel.get_bill_types(True)
    )
    sectors_list = BillTrackingModel.get_sectors_by_ddo(filters['ddo_id'], fy['id']) if filters['ddo_id'] else []
    schemes_list = BillTrackingModel.get_schemes_filtered(filters['ddo_id'], filters['sector_id'], filters['fund_id'], fy['id']) if filters['fund_id'] else []
    soes_list = BillTrackingModel.get_soes_filtered(filters['ddo_id'], filters['sector_id'], filters['fund_id'], filters['anc_id'], fy['id']) if filters['anc_id'] else []
    ddo_list = BillTrackingModel.get_approval_ddos(uid, is_adm) if stage == 'bills' else BillTrackingModel.get_ddos()
    return render_template(
        'bill_tracking/approval.html',
        stage=stage, heading=heading, fy=fy, filters=filters, searched=searched,
        ddo_locked=(stage == 'bills' and not is_central),
        today_dmy=datetime.now().strftime('%d/%m/%Y'),
        rows=rows, pagination=pagination, page_range=page_range,
        ddos=ddo_list, sectors=sectors_list,
        fund_types=BillTrackingModel.get_fund_types(), schemes=schemes_list,
        soes=soes_list, bill_types=bt_list,
        levels=levels, paycells=BillTrackingModel.get_paycells(),
        ext_auditors=(BillTrackingModel.get_bill_auditors('I') + BillTrackingModel.get_bill_auditors('E')) if stage in ('internal', 'external', 'rsa') else [],
        reject_reasons=BillTrackingModel.get_reject_reasons() if stage in ('paycell', 'internal', 'external', 'rsa') else [],
    )


# ------------------------------------------------------------------
# REPORTS (ALL 7 LIVE PAGES)
# ------------------------------------------------------------------
@bill_tracking_bp.route('/report/medical_emp_pdf/<emp_id>')
def medical_emp_pdf(emp_id):
    from_date = request.args.get('from_date', '')
    to_date = request.args.get('to_date', '')
    rows = BillTrackingModel.get_medical_employee_bills(emp_id, from_date, to_date)
    if rows:
        empname = rows[0].get('empname') or ''
        designation = rows[0].get('designation') or ''
        disp_from = rows[0].get('from_date') or from_date
        disp_to = rows[0].get('to_date') or to_date
    else:
        erow = DB.fetch_one("""
            SELECT ISNULL(E.empname, '') AS empname, ISNULL(DS.designation, '') AS designation
            FROM SAL_Employee_Mst E
            LEFT JOIN SAL_Designation_Mst DS ON E.fk_desgid = DS.pk_desgid
            WHERE E.pk_empid = ?
        """, [safe_str(emp_id, 30)]) or {}
        empname = erow.get('empname', '')
        designation = erow.get('designation', '')
        disp_from, disp_to = from_date, to_date
    meta = {
        'empname': empname,
        'designation': designation,
        'pay_scale': '0.00',
        'from_date': disp_from,
        'to_date': disp_to,
    }
    buf = build_medical_emp_register_pdf(rows, meta)
    resp = make_response(buf.getvalue())
    resp.headers['Content-Type'] = 'application/pdf'
    safe_fn = safe_filename(f"Medical_Register_{emp_id}", default='Medical_Register', ext='.pdf')
    resp.headers['Content-Disposition'] = f'inline; filename="{safe_fn}"'
    return resp


@bill_tracking_bp.route('/bill_cycle_pdf/<bill_id>')
def bill_cycle_pdf(bill_id):
    uid = session.get('user_id')
    def_ddo = BillTrackingModel.get_user_default_ddo(uid)
    if not BillTrackingModel.can_user_access_bill(bill_id, uid, default_ddo_id=def_ddo, is_admin=is_portal_admin(uid)):
        flash('You do not have permission to view this bill cycle report.', 'danger')
        return redirect(url_for('bill_tracking.dashboard'))
    cycle_data = BillTrackingModel.get_bill_cycle_report_data(bill_id)
    if not cycle_data:
        flash('Bill not found.', 'warning')
        return redirect(url_for('bill_tracking.report_page', slug='bill_cycle'))
    buf = build_bill_cycle_report_pdf(cycle_data)
    resp = make_response(buf.getvalue())
    resp.headers['Content-Type'] = 'application/pdf'
    safe_fn = safe_filename(f"Bill_Cycle_Report_{bill_id}", default='Bill_Cycle_Report', ext='.pdf')
    resp.headers['Content-Disposition'] = f'inline; filename="{safe_fn}"'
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
    page = max(1, safe_int(request.args.get('page'), 1))
    is_central = is_portal_admin(uid) or BillTrackingModel.is_central_bill_officer(uid)
    ddo_locked = (slug in ('budget_register', 'bill_cycle', 'medical_register', 'bill_approval_report')) and not is_central
    default_rpt_ddo = '' if (is_central and slug in ('medical_register', 'bill_approval_report')) else default_ddo_id
    filters = {
        'fin_id': request.args.get('fin_id', fy['id'] if slug == 'budget_register' else ''),
        'ddo_id': default_ddo_id if ddo_locked else (request.args.get('ddo_id', default_rpt_ddo) if not fetched else request.args.get('ddo_id', '')),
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

    rows, total, budget_sanction = [], 0, 0.0
    headers, data = [], []
    if fetched or exp:
        if slug == 'budget_register':
            reg = BillTrackingModel.get_budget_register(filters)
            budget_sanction = reg['sanction']
            rows = reg['rows']
            total = len(rows)
            headers = ['S.No.', 'Bill Date/Trnasfer Date', 'Bill No.', 'Remarks', 'Gross Amount', 'Net Amount', 'Total Expenditure', 'Balance', 'Narration', 'Bill Transfer Info', 'Bill Submitted']
            data = [[i + 1, r['bill_date'], r['bill_no'], r['remarks'], f"{float(r['gross_amt'] or 0):.2f}", f"{float(r['net_amt'] or 0):.2f}", f"{float(r['total_exp'] or 0):.2f}", f"{float(r['balance'] or 0):.2f}", r['narration'], r['transfer_info'], r['is_submitted']] for i, r in enumerate(rows)]
        elif slug == 'bill_approval_report':
            rows, total = BillTrackingModel.get_bill_approval_report(filters, page=page, per_page=0 if exp else 10)
            if exp == 'pdf':
                buf = build_bill_approval_report_pdf(rows)
                resp = make_response(buf.getvalue())
                resp.headers['Content-Type'] = 'application/pdf'
                resp.headers['Content-Disposition'] = 'inline; filename="Bill_Report.pdf"'
                return resp

            def _st_dt(st, dt):
                st = str(st or 'P').strip()
                if st not in ('P', 'N/A', '') and dt:
                    return f"{st} ({' '.join(str(dt).split())})"
                return st

            headers = ['S.No.', 'Department', 'Bill Date', 'Bill No', 'BillType', 'Party Name', 'Approval Department', 'Bill Amount', 'Gross Bill', 'DDO', 'Auditor', 'RAO', 'PayCell', 'Voucher Marking', 'Cheque Marking', 'Bill Posting']
            data = [[
                i + 1, r['budget_dept'], r['bill_date'], r['bill_no'], r['bill_type'], r['party_name'], r['bill_dept'],
                int(round(float(r.get('net_amt') or 0))), int(round(float(r.get('gross_amt') or 0))),
                _st_dt(r['ddo_st'], r.get('ddo_dt')), _st_dt(r['auditor_st'], r.get('auditor_dt')),
                _st_dt(r['rao_st'], r.get('rao_dt')), _st_dt(r['paycell_st'], r.get('paycell_dt')),
                _st_dt(r['voucher_marking'], r.get('voucher_dt')), _st_dt(r['cheque_marking'], r.get('cheque_dt')),
                _st_dt(r['bill_posting'], r.get('posting_dt')),
            ] for i, r in enumerate(rows)]
        elif slug == 'medical_register':
            rows = BillTrackingModel.get_medical_register(filters)
            total = len(rows)
            headers = ['S.No.', 'Employee Code', 'Employee Name', 'Designation', 'Total Amount']
            data = [[i + 1, r['empcode'], r['empname'], r['designation'], f"{float(r['total_amount'] or 0):.2f}"] for i, r in enumerate(rows)]
        elif slug == 'bill_receipt_register':
            br_rows, br_meta = BillTrackingModel.get_bill_receipt_register(filters)
            buf = build_bill_receipt_register_pdf(br_rows, br_meta)
            resp = make_response(buf.getvalue())
            resp.headers['Content-Type'] = 'application/pdf'
            resp.headers['Content-Disposition'] = 'inline; filename="Bill_Receipt_Report.pdf"'
            return resp
        else:
            rows, total = BillTrackingModel.get_bills(
                filters, page=1 if exp else page, per_page=300 if exp else 10, sort_asc=True, sort_mode='pk_asc',
            )
            headers = ['S.No.', 'Bill Date', 'Bill No.', 'Manual Bill No', 'Bill Type', 'DDO/Department', 'Gross Amount', 'Net Amount']
            data = [[i + 1, r['bill_date'], r['bill_no'], r['manual_bill_no'], r['bill_type'], r['ddo_name'], f"{float(r['gross_amt'] or 0):.2f}", f"{float(r['net_amt'] or 0):.2f}"] for i, r in enumerate(rows)]

    if exp == 'excel':
        return _export_excel(f'bill_tracking_{slug}.xlsx', headers, data, title=heading.upper(), subtitle=f"Period: {filters['from_date']} to {filters['to_date']} | F.Y.: {fy['name']}")
    if exp == 'pdf':
        fname = safe_filename('ExportedReport.pdf' if slug == 'bill_receipt_register' else f'bill_tracking_{slug}.pdf', default='Bill_Report', ext='.pdf')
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

    pagination, page_range = _paginate(page, 10, total)
    eff_fin_id = BillTrackingModel.get_fin_id_for_date(filters.get('from_date'), fy['id']) if slug == 'budget_register' else fy['id']
    sectors_list = BillTrackingModel.get_sectors_by_ddo(filters['ddo_id'] or default_ddo_id, eff_fin_id)
    if slug in ('bill_receipt_register', 'medical_register'):
        schemes_list = BillTrackingModel.get_schemes(filters['fund_id'] or None)
    else:
        schemes_list = BillTrackingModel.get_schemes_filtered(filters['ddo_id'], filters['sector_id'], filters['fund_id'], eff_fin_id) if filters['fund_id'] else []
    soes_list = BillTrackingModel.get_soes_filtered(filters['ddo_id'], filters['sector_id'], filters['fund_id'], filters['anc_id'], eff_fin_id) if filters['anc_id'] else []
    return render_template(
        'bill_tracking/report.html',
        slug=slug, heading=heading, fy=fy, filters=filters, fetched=fetched, ddo_locked=ddo_locked,
        rows=rows, budget_sanction=budget_sanction, pagination=pagination, page_range=page_range,
        fin_years=BillTrackingModel.get_fin_years(),
        ddos=BillTrackingModel.get_ddos(), sectors=sectors_list,
        fund_types=BillTrackingModel.get_fund_types(), schemes=schemes_list,
        soes=soes_list, bill_types=BillTrackingModel.get_bill_types(True),
        party_cats=BillTrackingModel.get_party_categories(),
        parties=BillTrackingModel.get_parties(filters['party_cat_id'] or None, limit=400) if slug == 'bill_cycle' else [],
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
        pr = getattr(g, 'bt_page_right', _BT_ALL_TRUE)
        if act == 'DELETE' and not pr.get('delete'):
            flash('You do not have delete permission on this page.', 'danger')
            return redirect(url_for('bill_tracking.tour_page', slug=slug, **request.args.to_dict()))
        if act != 'DELETE' and not (pr.get('add') or pr.get('update')):
            flash('You do not have permission to save or update on this page.', 'danger')
            return redirect(url_for('bill_tracking.tour_page', slug=slug, **request.args.to_dict()))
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
        except Exception:
            current_app.logger.exception('Bill Tracking tour_page error slug=%s act=%s', slug, act)
            msg = 'Unable to complete the operation. Please check your input or contact the administrator.'
        flash(msg, cat)
        redir_args = request.args.to_dict()
        redir_args.pop('edit_id', None)
        return redirect(url_for('bill_tracking.tour_page', slug=slug, **redir_args))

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
        all_rows = BillTrackingModel.get_td_user_maps()
        total = len(all_rows)
        tp = max(1, math.ceil(total / 10))
        page = min(page, tp)
        rows = all_rows[(page - 1) * 10 : page * 10]
        all_lvls, _ = BillTrackingModel.get_td_levels(1, 200)
        extra.update(td_levels=all_lvls, users=BillTrackingModel.get_all_active_users(),
                     employees=BillTrackingModel.get_all_employees_dropdown())
    elif slug == 'adfas_map':
        all_rows = BillTrackingModel.get_adfas_mappings()
        total = len(all_rows)
        tp = max(1, math.ceil(total / 10))
        page = min(page, tp)
        rows = all_rows[(page - 1) * 10 : page * 10]
        extra.update(specializations=BillTrackingModel.get_specializations(),
                     employees=BillTrackingModel.get_all_employees_dropdown())
    elif slug.startswith('approve_'):
        all_lvls, _ = BillTrackingModel.get_td_levels(1, 200)
        extra.update(td_levels=all_lvls, employees=BillTrackingModel.get_all_employees_dropdown())
        if searched:
            rows, total = BillTrackingModel.get_tour_approval_rows(filters, stage=slug, page=page, per_page=10)
    else:
        rows, total = BillTrackingModel.get_tour_programs(request.args.to_dict(), page, 10)
        extra.update(fund_types=BillTrackingModel.get_fund_types())

    pagination, page_range = _paginate(page, 10, total)
    if slug.startswith('approve_'):
        depts = BillTrackingModel.get_td_configured_depts()
    else:
        depts = DB.fetch_all("SELECT pk_deptid AS id, description AS name FROM Department_Mst ORDER BY description")
    return render_template(
        'bill_tracking/tour.html',
        slug=slug, heading=heading, fy=fy, rows=rows, searched=searched,
        pagination=pagination, page_range=page_range, depts=depts,
        stations=BillTrackingModel.get_stations(),
        today_dmy=now.strftime('%d/%m/%Y'), cur_year=now.year, filters=filters, **extra,
    )


@bill_tracking_bp.route('/tour_print/<int:tour_id>')
def tour_print_pdf(tour_id):
    mst = DB.fetch_one("""
        SELECT M.*, ISNULL(E.empcode, '') AS empcode, ISNULL(E.empname, '') AS empname,
               ISNULL(D.description, '') AS dept_name, ISNULL(DS.designation, '') AS designation
        FROM Acct_Tour_Progrm_Mst M
        LEFT JOIN SAL_Employee_Mst E ON M.Fk_EmpId = E.pk_empid
        LEFT JOIN Department_Mst D ON E.fk_deptid = D.pk_deptid
        LEFT JOIN SAL_Designation_Mst DS ON E.fk_desgid = DS.pk_desgid
        WHERE M.Pk_Id = ?
    """, [tour_id])
    dtls = DB.fetch_all("""
        SELECT CONVERT(VARCHAR(10), FromDate, 103) AS fdt, CONVERT(VARCHAR(10), ToDate, 103) AS tdt,
               ISNULL(From_Station, '') AS fst, ISNULL(To_Station, '') AS tst,
               ISNULL(Distance, '') AS dist, ISNULL(Purpose, '') AS purp, ISNULL(Work_Done, '') AS wdone
        FROM Acct_Tour_Progrm_Details WHERE Fk_Tour_PrgmId = ? ORDER BY PkID ASC
    """, [tour_id])
    headers = ['S.No.', 'From Date', 'From Station', 'To Date', 'To Station', 'Distance', 'Purpose / Work Done']
    rows = [[i + 1, d['fdt'] or '-', d['fst'], d['tdt'] or '-', d['tst'], str(d['dist'] or ''), f"{d['purp']} / {d['wdone']}".strip(' /')] for i, d in enumerate(dtls)]
    emp_lbl = f"{mst['empname']} ({mst['empcode']}) — {mst['dept_name']}" if mst else f"Tour #{tour_id}"
    buf = generate_crystal_pdf(
        title='TOUR PROGRAMME (TTP / RTP)',
        subtitle=f"Employee: {emp_lbl} | Month/Year: {(mst or {}).get('Month')}/{(mst or {}).get('Year')}",
        filters_meta={'Employee': emp_lbl, 'Tour ID': tour_id},
        headers=headers, rows=rows, landscape_mode=True,
        signature_labels=['Employee', 'HOD / Controlling Officer', 'Vice Chancellor'],
    )
    resp = make_response(buf.getvalue())
    resp.headers['Content-Type'] = 'application/pdf'
    safe_fn = safe_filename(f"Tour_{tour_id}", default='Tour', ext='.pdf')
    resp.headers['Content-Disposition'] = f'inline; filename="{safe_fn}"'
    return resp
