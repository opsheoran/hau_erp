import io
import math
import os
from datetime import datetime
from flask import Blueprint, g, render_template, request, session, redirect, url_for, flash, jsonify, make_response, send_file
from openpyxl import Workbook
from app.db import DB
from app.models import NavModel
from app.models.payroll import PayrollModel
from app.models.hrms_payroll import HrmsPayrollModel, safe_date_iso
from app.report_engine import generate_crystal_pdf, generate_salary_slips_batch_pdf
from app.payroll_live_reports import (
    build_monthly_status_pdf,
    build_post_details_pdf,
    build_gross_classwise_excel,
    build_bank_scroll_pdf,
    build_bank_file_excel,
    build_arrear_consolidated_pdf,
    build_arrear_it_pdf,
    build_arrear_due_drawn_pdf,
    build_gpf_voucher_pdf,
    build_nps_voucher_pdf,
    build_it_deduction_bill_pdf,
    build_lic_voucher_pdf,
    build_five_col_deduction_pdf,
    build_yearly_salary_statement_pdf,
    build_yearly_status_ltc_pdf,
    build_challan_report_excel,
    build_pay_sheet_live_pdf,
    build_quarterly_it_statement_pdf,
    build_ltc_bank_scroll_pdf,
    build_ltc_bill_form_pdf,
    build_official_establishment_bill_pdf,
)
from app.security import is_portal_admin, safe_excel_cell, safe_filename, safe_float, safe_int, safe_str
from app.utils import get_pagination_range

payroll_bp = Blueprint('payroll', __name__, template_folder='../../templates/payroll')

# Exact 83 live pages captured from https://hauiums.in/UMM/Admin_Home.aspx?MID=MTM= (Module 13 — HRMS)
HRMS_MENU_CONFIG = {
    'Payroll Masters': {
        'Payroll Masters': {
            'Core Payroll Masters': [
                'Create Financial Year',
                'Change Financial Year',
                'Year Master',
                'LTC Block Year Master',
                'Association Master',
                'Nature Master',
                'Formula Master',
                'Loan Nature Master',
                'DA Rate Master',
                'Bank Master',
            ],
            'Pay Structure & Quarters': [
                'Salary Head Master',
                'Head Slab Master',
                'Grade Master',
                'PayMatrix Master',
                'DDO Department Mapping',
                'Designation Fund Type Mapping',
                'Quarter Category Master',
                'Quarter Master',
            ],
            'Employee Payroll Config': [
                'Employee Master',
                'Employee Master Scheme Wise',
                'Retired Employee Details',
                'Employee Head Assign',
                'GPF Optional Share',
                'FMA Approval Master',
            ],
        }
    },
    'Payroll Details': {
        'Payroll Details': {
            'Attendance & Transactions': [
                'Employee Attendance',
                'Attendance Adjustment',
                'Electricity Unit Details',
                'Loan/Advance Transaction',
                'Loan/Advance Recovery',
                'Insurance Transaction',
                'Quarter Transaction',
                'Salary Nominee Details',
                'Income Tax Process',
                'Manual/Adjustment Income Tax',
            ],
            'Salary & Increment Process': [
                'Auto Salary Process',
                'Auto Salary Process SchemeWise',
                'Pay Stopped Salary',
                'Salary Bill Creation',
                'Salary Recovery Remarks',
                'Salary Increment Date Wise',
                'Employee Promotion/Transfer Details',
                'Employee Promotion/Transfer Details Scheme Wise',
                'Arrear Type Master',
            ],
            'Arrear Processing & Bills': [
                'Arrear Process',
                'Arrear Adjustment',
                'Arrear Bill Creation',
                'Old Arrear Process',
                'Old Arrear Adjustment',
            ],
            'Allowances, LTC & Special Bills': [
                'LTC process',
                'LTC Bill Creation',
                'Leave Encashment',
                'Leave Encashment Bill Creation',
                'Leave Encashment Arrear',
                'Leave Encashment Arrear Bill Creation',
                'Gratuity Bill',
                'Gratuity Arrear Bill',
                'Loan/Advance Bill Creation',
                'Marriage Loan Bill Creation',
                'Fixed Medical Allowance (FMA) Bill Step1',
                'Fixed Medical Allowance (FMA) Bill Step2',
                'Fixed Medical Allowance (FMA) Bill Arrear',
                'Employee Remuneration Bill',
                'Education Allowance Bill',
            ],
        }
    },
    'Payroll Reports': {
        'Payroll Reports': {
            'Salary & Bank Reports': [
                'Salary Slip / Register Reports',
                'Deductions Details',
                'Bank Statement',
                'Month/Year Wise Register',
                'Monthly Salary Status Report',
                'Gross Salary Class Wise Report',
                'Arrear Report',
                'Arrear Bank Statement',
            ],
            'Status & Employee Reports': [
                'Monthly Arrear Status Report',
                'Yearly Status Report',
                'Post Details',
                'List of Employee',
                'Retired Employee Report',
                'Suspended/Stop Salary Employee Details',
                'Employee Master Records In Excel',
            ],
            'Masters, Quarters & Challan': [
                'List of Masters',
                'Quarter List',
                'Marriage Loan Interest Rpt',
                'Challan Master',
                'Challan Master Report',
            ],
        }
    },
}


def _has_payroll_access():
    uid = session.get('user_id')
    if not uid:
        return False
    if is_portal_admin(uid):
        return True
    loc_id = session.get('selected_loc') or ''
    try:
        rights = NavModel.get_user_page_rights(uid, loc_id)
        for r in rights:
            if str(r.get('fk_moduleId')) == '13' and r.get('AllowView'):
                return True
    except Exception:
        pass
    return False


_PAYROLL_EP_CAPTIONS_CACHE = None

_PAYROLL_EXTRA_EP_CAPTIONS = {
    'payroll.delete_association': ['Association Master'],
    'payroll.delete_nature': ['Nature Master'],
    'payroll.bank_master': ['Bank Master'],
    'payroll.grade_master': ['Grade Master'],
    'payroll.grade_master_print': ['Grade Master'],
    'payroll.employee_master': ['Employee Master'],
    'payroll.employee_master_schemewise': ['Employee Master Scheme Wise'],
    'payroll.financial_year_master': ['Create Financial Year', 'Change Financial Year'],
    'payroll.salary_slip': ['Pay/Leave Salary Slip Report', 'Salary Slip / Register Reports'],
    'payroll.salary_bill_print': ['Salary Bill Creation', 'Salary Slip / Register Reports'],
    'payroll.ltc_print': ['LTC Bill Creation', 'LTC process'],
    'payroll.pl_bill_print': ['Leave Encashment Bill Creation', 'Leave Encashment Arrear Bill Creation', 'Leave Encashment'],
    'payroll.gratuity_print': ['Gratuity Bill', 'Gratuity Arrear Bill'],
    'payroll.fma_bill_print': ['Fixed Medical Allowance (FMA) Bill Step2', 'Fixed Medical Allowance (FMA) Bill Step1', 'Fixed Medical Allowance (FMA) Bill Arrear'],
    'payroll.loan_bill_print': ['Loan/Advance Bill Creation', 'Marriage Loan Bill Creation'],
    'payroll.edu_bill_print': ['Education Allowance Bill'],
    'payroll.special_bill_file': ['LTC Bill Creation', 'Leave Encashment Bill Creation', 'Gratuity Bill', 'Loan/Advance Bill Creation', 'Fixed Medical Allowance (FMA) Bill Step2', 'Education Allowance Bill', 'Employee Remuneration Bill'],
}

_PAYROLL_DELETE_EPS = {'payroll.delete_association', 'payroll.delete_nature'}
_PAYROLL_WRITE_ACTIONS = {
    'SAVE', 'SUBMIT', 'ADD', 'CREATE', 'INSERT', 'UPDATE', 'EDIT',
    'PROCESS', 'UNPROCESS', 'LOCK', 'UNLOCK', 'GENERATE', 'APPROVE',
    'TRANSFER', 'APPLY', 'ADJUST', 'RECOVER', 'POST', 'CALCULATE_SAVE',
    'STOP', 'START', 'HOLD', 'RELEASE', 'REVISE', 'UPLOAD', 'IMPORT',
}
_PAYROLL_DELETE_ACTIONS = {'DELETE', 'REMOVE', 'CANCEL', 'UNPROCESS_DELETE'}


def _get_payroll_ep_captions():
    global _PAYROLL_EP_CAPTIONS_CACHE
    if _PAYROLL_EP_CAPTIONS_CACHE is not None:
        return _PAYROLL_EP_CAPTIONS_CACHE
    from app.utils import PAGE_URL_MAPPING
    rev = {}
    for cap, ep in PAGE_URL_MAPPING.items():
        if isinstance(ep, str) and ep.startswith('payroll.'):
            rev.setdefault(ep, []).append(cap)
    for ep, caps in _PAYROLL_EXTRA_EP_CAPTIONS.items():
        bucket = rev.setdefault(ep, [])
        for c in caps:
            if c not in bucket:
                bucket.append(c)
    _PAYROLL_EP_CAPTIONS_CACHE = rev
    return rev


def _get_payroll_page_perm(uid, loc_id, captions):
    """Aggregate Module 13 UM_UserPageRights across candidate captions for a payroll route."""
    if is_portal_admin(uid) or NavModel._is_super_admin(uid):
        return {'AllowView': 1, 'AllowAdd': 1, 'AllowUpdate': 1, 'AllowDelete': 1}
    rights = NavModel.get_user_page_rights(uid, loc_id) or []
    wanted = {" ".join(str(c or '').strip().split()).lower() for c in captions if c}
    agg = {'AllowView': 0, 'AllowAdd': 0, 'AllowUpdate': 0, 'AllowDelete': 0}
    for r in rights:
        if str(r.get('fk_moduleId')) != '13':
            continue
        rn = " ".join(str(r.get('PageName') or '').strip().split()).lower()
        if rn in wanted:
            agg['AllowView'] = max(agg['AllowView'], int(r.get('AllowView') or 0))
            agg['AllowAdd'] = max(agg['AllowAdd'], int(r.get('AllowAdd') or 0))
            agg['AllowUpdate'] = max(agg['AllowUpdate'], int(r.get('AllowUpdate') or 0))
            agg['AllowDelete'] = max(agg['AllowDelete'], int(r.get('AllowDelete') or 0))
    return agg


@payroll_bp.before_request
def ensure_auth():
    is_api = request.path.startswith('/payroll/api/') or request.is_json
    if 'user_id' not in session:
        if is_api:
            return jsonify({'error': 'Unauthorized'}), 401
        return redirect(url_for('auth.login'))
    if not _has_payroll_access():
        if is_api:
            return jsonify({'error': 'Forbidden: HRMS Payroll access required'}), 403
        flash('Access Denied: You do not have HRMS Payroll module rights at this location.', 'perm_denied')
        return redirect(url_for('main.index'))
    if not is_api:
        session['current_module_id'] = 13
        session['ui_mode'] = 'standard'

    # OWASP A01: Strict per-page Module 13 UM_UserPageRights enforcement matching live HRMS
    uid = session.get('user_id')
    loc_id = session.get('selected_loc') or ''
    ep = request.endpoint or ''
    if is_portal_admin(uid) or NavModel._is_super_admin(uid):
        g.payroll_page_right = {'AllowView': 1, 'AllowAdd': 1, 'AllowUpdate': 1, 'AllowDelete': 1}
        return None
    if is_api or ep in ('', 'payroll.dashboard'):
        g.payroll_page_right = {'AllowView': 1, 'AllowAdd': 0, 'AllowUpdate': 0, 'AllowDelete': 0}
        return None

    captions = _get_payroll_ep_captions().get(ep)
    if captions:
        perm = _get_payroll_page_perm(uid, loc_id, captions)
        g.payroll_page_right = perm
        cap_name = captions[0]
        if not perm.get('AllowView'):
            flash(f'Access Denied: You do not have View right for "{cap_name}" (HRMS Payroll) at this location.', 'perm_denied')
            return redirect(url_for('payroll.dashboard'))
        if request.method == 'POST':
            act = (request.form.get('action') or request.form.get('btnAction') or request.form.get('submit_action') or '').strip().upper()
            if ep in _PAYROLL_DELETE_EPS or act in _PAYROLL_DELETE_ACTIONS:
                if not perm.get('AllowDelete'):
                    flash(f'Access Denied: You do not have Delete right for "{cap_name}".', 'perm_denied')
                    return redirect(url_for('payroll.dashboard'))
            elif act in _PAYROLL_WRITE_ACTIONS:
                if not (perm.get('AllowAdd') or perm.get('AllowUpdate')):
                    flash(f'Access Denied: You do not have Add/Update right for "{cap_name}".', 'perm_denied')
                    return redirect(url_for('payroll.dashboard'))
    else:
        g.payroll_page_right = {'AllowView': 1, 'AllowAdd': 0, 'AllowUpdate': 0, 'AllowDelete': 0}
    return None


@payroll_bp.context_processor
def inject_payroll_page_right():
    return {
        'payroll_page_right': getattr(g, 'payroll_page_right', {'AllowView': 1, 'AllowAdd': 1, 'AllowUpdate': 1, 'AllowDelete': 1}),
    }


def _session_loc_defaults():
    """Return (controlling_id, ddo_id) derived from the user's employee record or active session location."""
    emp_id = safe_str(session.get('emp_id'), 25)
    if emp_id:
        erow = DB.fetch_one(
            "SELECT ISNULL(fk_controllingid, '') AS fk_Controllid, ISNULL(fk_ddoid, '') AS fk_ddoid FROM SAL_Employee_Mst WHERE pk_empid = ?",
            [emp_id],
        )
        if erow and (erow.get('fk_Controllid') or erow.get('fk_ddoid')):
            return safe_str(erow.get('fk_Controllid'), 25), safe_str(erow.get('fk_ddoid'), 25)
    sel_loc = safe_str(session.get('selected_loc'), 25)
    if not sel_loc:
        return '', ''
    row = DB.fetch_one("""
        SELECT TOP 1 M.fk_ddoid, ISNULL(D.fk_Controllid, '') AS fk_Controllid
        FROM DDO_Loc_Mapping M
        LEFT JOIN DDO_Mst D ON M.fk_ddoid = D.pk_ddoid
        WHERE M.fk_locid = ?
        ORDER BY M.pk_mapid
    """, [sel_loc])
    if not row:
        return '', ''
    return safe_str(row.get('fk_Controllid'), 25), safe_str(row.get('fk_ddoid'), 25)


def _hrms_tabs(active_caption):
    tabs = []
    bc = []
    from app.utils import get_page_url
    uid = session.get('user_id')
    loc_id = session.get('selected_loc') or ''
    is_sup = bool(uid and NavModel._is_super_admin(uid))
    allowed_norm = set()
    if uid and not is_sup:
        rights = NavModel.get_user_page_rights(uid, loc_id) or []
        allowed_norm = {
            " ".join(str(r.get('PageName') or '').strip().split()).lower()
            for r in rights
            if r.get('AllowView') and str(r.get('fk_moduleId')) == '13'
        }
    for main_cat, subs in HRMS_MENU_CONFIG.items():
        for _, folders in subs.items():
            for folder_name, pages in folders.items():
                if active_caption in pages:
                    bc = [main_cat, folder_name, active_caption]
                    for p in pages:
                        p_norm = " ".join(str(p or '').strip().split()).lower()
                        if is_sup or p == active_caption or p_norm in allowed_norm:
                            tabs.append({'name': p, 'url': get_page_url(p), 'active': (p == active_caption)})
                    return tabs, bc
    return tabs, bc


def _export_excel(filename, headers, rows, title=None, subtitle=''):
    from app.blueprints.budget_reports_pdf import build_styled_excel_bytes
    from app.security import safe_filename
    base_title = title or os.path.splitext(os.path.basename(str(filename or 'Payroll_Report')))[0].replace('_', ' ').upper()
    raw_bytes = build_styled_excel_bytes(
        headers=[safe_excel_cell(h) for h in headers],
        rows=[[v if isinstance(v, (int, float)) else safe_excel_cell(v) for v in r] for r in rows],
        title=base_title,
        subtitle=subtitle or 'HRMS / Payroll Module',
        sheet_name=base_title[:31] or 'Report',
    )
    fname = safe_filename(filename, default='payroll_report.xlsx', ext='.xlsx')
    resp = make_response(raw_bytes)
    resp.headers['Content-Type'] = 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet'
    resp.headers['Content-Disposition'] = f'attachment; filename="{fname}"'
    return resp


def _export_pdf(filename, title, subtitle, filters_meta, headers, rows, totals_row=None, landscape_mode=True, amount_in_words_value=None, signature_labels=None):
    buf = generate_crystal_pdf(
        title=title,
        subtitle=subtitle,
        filters_meta=filters_meta,
        headers=headers,
        rows=rows,
        totals_row=totals_row,
        landscape_mode=landscape_mode,
        amount_in_words_value=amount_in_words_value,
        signature_labels=signature_labels,
    )
    resp = make_response(buf.getvalue())
    resp.headers['Content-Type'] = 'application/pdf'
    resp.headers['Content-Disposition'] = f'inline; filename="{filename}"'
    return resp


def _paginate_meta(page, per_page, total):
    total_pages = max(1, math.ceil(total / per_page))
    return (
        {'page': page, 'per_page': per_page, 'total': total, 'total_pages': total_pages, 'has_prev': page > 1, 'has_next': page < total_pages},
        get_pagination_range(page, total_pages)
    )


# ==============================================================================
# API ENDPOINTS
# ==============================================================================
@payroll_bp.route('/api/employees')
def api_employees():
    return jsonify(HrmsPayrollModel.search_employees_mini(request.args.get('q', '')))


@payroll_bp.route('/api/employee_heads/<emp_id>')
def api_employee_heads(emp_id):
    return jsonify(HrmsPayrollModel.get_employee_heads(emp_id))


@payroll_bp.route('/api/ddos')
def api_ddos():
    return jsonify(HrmsPayrollModel.get_ddos_by_controlling(request.args.get('controlling_id', '')))


@payroll_bp.route('/api/locations')
def api_locations():
    return jsonify(HrmsPayrollModel.get_locations_by_office(
        request.args.get('controlling_id', ''), request.args.get('ddo_id', '')
    ))


@payroll_bp.route('/api/departments')
def api_departments():
    return jsonify(HrmsPayrollModel.get_depts_by_ddo(request.args.get('ddo_id', '')))


@payroll_bp.route('/api/scheme_groups')
def api_scheme_groups():
    return jsonify(HrmsPayrollModel.get_scheme_groups_by_fund(request.args.get('fund_id', '')))


@payroll_bp.route('/api/scheme_codes')
def api_scheme_codes():
    return jsonify(HrmsPayrollModel.get_scheme_codes(
        request.args.get('fund_id', ''), request.args.get('group_id', '')
    ))


@payroll_bp.route('/api/employee_autofill')
def api_employee_autofill():
    data = HrmsPayrollModel.get_employee_auto_fill(
        code=request.args.get('code', ''), emp_id=request.args.get('emp_id', '')
    )
    if not data:
        return jsonify({'found': False, 'error': 'Employee not found.'}), 404
    return jsonify({'found': True, **data})


@payroll_bp.route('/api/budget_sub_departments')
def api_budget_sub_departments():
    return jsonify(HrmsPayrollModel.get_budget_sub_departments(request.args.get('budget_ddo_id', '')))


@payroll_bp.route('/api/budget_schemes')
def api_budget_schemes():
    return jsonify(HrmsPayrollModel.get_budget_schemes(
        request.args.get('budget_ddo_id', ''),
        request.args.get('sub_dept_id', ''),
        request.args.get('budget_fund_id', ''),
    ))


@payroll_bp.route('/api/auditors')
def api_auditors():
    return jsonify(HrmsPayrollModel.get_auditors(request.args.get('auditor_type', 'I')))


@payroll_bp.route('/api/salary_bill_budget_autofill')
def api_salary_bill_budget_autofill():
    return jsonify(HrmsPayrollModel.get_salary_bill_budget_autofill(
        request.args.get('controlling_id', ''),
        request.args.get('ddo_id', ''),
        request.args.get('fund_id', ''),
        request.args.get('scheme_code_id', ''),
    ))


@payroll_bp.route('/api/dept_scheme_autofill')
def api_dept_scheme_autofill():
    return jsonify(HrmsPayrollModel.get_dept_scheme_autofill(
        request.args.get('controlling_id', ''),
        request.args.get('ddo_id', ''),
        request.args.get('dept_id', ''),
        request.args.get('desig_id', ''),
    ))


@payroll_bp.route('/api/ddo_mapped_depts')
def api_ddo_mapped_depts():
    return jsonify({'dept_ids': HrmsPayrollModel.get_mapped_dept_ids_for_ddo(request.args.get('ddo_id', ''))})


@payroll_bp.route('/api/sections')
def api_sections():
    return jsonify(HrmsPayrollModel.get_sections_by_dept(request.args.get('dept_id', '')))


@payroll_bp.route('/api/desig_fund_detail/<pk_id>')
def api_desig_fund_detail(pk_id):
    d = HrmsPayrollModel.get_desig_fund_mapping_detail(pk_id)
    if not d:
        return jsonify({'found': False}), 404
    return jsonify({'found': True, **d})


@payroll_bp.route('/api/desig_fund_grid')
def api_desig_fund_grid():
    page = max(1, safe_int(request.args.get('page'), 1))
    controlling_id = safe_str(request.args.get('controlling_id'), 25)
    if not request.args and not controlling_id:
        def_ctrl, _ = _session_loc_defaults()
        if def_ctrl:
            controlling_id = def_ctrl
    ddo_id = safe_str(request.args.get('ddo_id'), 25)
    dept_id = safe_str(request.args.get('dept_id'), 25)
    section_id = safe_str(request.args.get('section_id'), 25)
    items, total = HrmsPayrollModel.get_desig_fund_mappings_paginated(
        page=page, per_page=10, controlling_id=controlling_id, ddo_id=ddo_id,
        dept_id=dept_id, section_id=section_id
    )
    pagination, page_range = _paginate_meta(page, 10, total)
    return jsonify({'items': items, 'pagination': pagination, 'page_range': list(page_range)})


@payroll_bp.route('/api/paymatrix_cells')
def api_paymatrix_cells():
    level_type = safe_str(request.args.get('level_type'), 20)
    grade_id = safe_str(request.args.get('grade_id'), 25)
    hl = safe_str(request.args.get('hl'), 10)
    return jsonify({'rows': HrmsPayrollModel.get_paymatrix_cells(level_type, grade_id, hl)})


@payroll_bp.route('/api/paymatrix_view')
def api_paymatrix_view():
    level_type = safe_str(request.args.get('level_type'), 20)
    grade_id = safe_str(request.args.get('grade_id'), 25)
    hl = safe_str(request.args.get('hl'), 10)
    return jsonify(HrmsPayrollModel.get_paymatrix_pivot(level_type, grade_id, hl))


@payroll_bp.route('/api/bank_detail/<pk_id>')
def api_bank_detail(pk_id):
    rec = HrmsPayrollModel.get_bank_detail(pk_id)
    if not rec:
        return jsonify({'found': False}), 404
    return jsonify({'found': True, 'record': rec})


@payroll_bp.route('/api/fma_employees')
def api_fma_employees():
    filters = {
        'emp_code': safe_str(request.args.get('emp_code'), 25),
        'manual_emp_code': safe_str(request.args.get('manual_emp_code'), 25),
        'emp_name': safe_str(request.args.get('emp_name'), 50),
        'pf_no': safe_str(request.args.get('pf_no'), 50),
    }
    rows = HrmsPayrollModel.search_fma_employees(filters)
    return jsonify({'rows': rows, 'count': len(rows)})


@payroll_bp.route('/api/salary_head_detail/<int:pk_id>')
def api_salary_head_detail(pk_id):
    rec = HrmsPayrollModel.get_salary_head_detail(pk_id)
    if not rec:
        return jsonify({'found': False}), 404
    return jsonify({'found': True, 'record': rec})


@payroll_bp.route('/api/cities_by_category')
def api_cities_by_category():
    return jsonify(HrmsPayrollModel.get_cities_by_category(request.args.get('cc_id', '')))


@payroll_bp.route('/api/head_slabs')
def api_head_slabs():
    head_id = safe_int(request.args.get('head_id'), 0)
    rows = HrmsPayrollModel.get_head_slabs(head_id) if head_id else []
    default_basedon = str(rows[0]['basedon']) if rows else ''
    return jsonify({'rows': rows, 'default_basedon': default_basedon})


@payroll_bp.route('/api/head_slab_detail/<pk_id>')
def api_head_slab_detail(pk_id):
    d = HrmsPayrollModel.get_head_slab_detail(pk_id)
    if not d:
        return jsonify({'found': False}), 404
    return jsonify({'found': True, **d})


@payroll_bp.route('/api/grade_detail/<pk_id>')
def api_grade_detail(pk_id):
    d = HrmsPayrollModel.get_grade_detail(pk_id)
    if not d:
        return jsonify({'found': False}), 404
    return jsonify({'found': True, **d})


@payroll_bp.route('/api/quarters_grid')
def api_quarters_grid():
    city_id = safe_str(request.args.get('city_id'), 25)
    qcat_id = safe_str(request.args.get('qcat_id'), 25)
    page = max(1, safe_int(request.args.get('page'), 1))
    if not city_id:
        return jsonify({
            'rows': [],
            'pagination': {'page': 1, 'per_page': 10, 'total': 0, 'total_pages': 1, 'has_prev': False, 'has_next': False},
            'page_range': [1],
        })
    items, total = HrmsPayrollModel.get_quarters_paginated(page=page, per_page=10, city_id=city_id, qcat_id=qcat_id)
    pagination, page_range = _paginate_meta(page, 10, total)
    return jsonify({'rows': items, 'pagination': pagination, 'page_range': list(page_range)})


@payroll_bp.route('/api/quarter_detail/<pk_id>')
def api_quarter_detail(pk_id):
    d = HrmsPayrollModel.get_quarter_detail(pk_id)
    if not d:
        return jsonify({'found': False}), 404
    return jsonify({'found': True, **d})


@payroll_bp.route('/api/quarter_category_detail/<pk_id>')
def api_quarter_category_detail(pk_id):
    d = HrmsPayrollModel.get_quarter_category_detail(pk_id)
    if not d:
        return jsonify({'found': False}), 404
    return jsonify({'found': True, **d})


# ==============================================================================
# PART 1: ALL 24 PAYROLL MASTERS
# ==============================================================================
@payroll_bp.route('/create_financial_year', methods=['GET', 'POST'])
def create_financial_year():
    if request.method == 'POST':
        action = (request.form.get('action') or 'SAVE').upper()
        if action == 'DELETE':
            ok, msg = HrmsPayrollModel.delete_financial_year(request.form.get('id'))
            flash(msg, 'success' if ok else 'danger')
        elif action == 'CHANGE':
            ok, msg = HrmsPayrollModel.set_active_financial_year(
                request.form.get('fin_id'), request.form.get('leave_year'), session.get('user_id')
            )
            flash(msg, 'success' if ok else 'danger')
        else:
            ok, msg = HrmsPayrollModel.save_financial_year(request.form, session.get('user_id'))
            flash(msg, 'success' if ok else 'danger')
        return redirect(url_for('payroll.create_financial_year', page=request.args.get('page', 1)))
    all_fy = HrmsPayrollModel.get_financial_years()
    page = max(1, safe_int(request.args.get('page'), 1))
    per_page = 10
    total = len(all_fy)
    page_items = all_fy[(page - 1) * per_page: page * per_page]
    pagination, page_range = _paginate_meta(page, per_page, total)
    active_fy = next((y for y in all_fy if (y.get('active') or '').upper() == 'Y'), all_fy[0] if all_fy else None)
    year_opts = HrmsPayrollModel.get_year_masters()
    tabs, bc = _hrms_tabs('Create Financial Year')
    return render_template(
        'payroll/master_crud.html',
        mode='fin_year',
        heading='Financial Year Master',
        items=page_items,
        all_fy=all_fy,
        active_fy=active_fy,
        lookups={'years': year_opts},
        pagination=pagination,
        page_range=page_range,
        hrms_tabs=tabs,
        hrms_breadcrumb=bc,
    )


@payroll_bp.route('/financial_year_master', methods=['GET', 'POST'])
def financial_year_master():
    return create_financial_year()


@payroll_bp.route('/change_financial_year', methods=['GET', 'POST'])
def change_financial_year():
    if request.method == 'POST':
        ok, msg = HrmsPayrollModel.set_active_financial_year(
            request.form.get('fin_id'), request.form.get('leave_year'), session.get('user_id')
        )
        flash(msg, 'success' if ok else 'danger')
        return redirect(url_for('payroll.change_financial_year'))
    years = HrmsPayrollModel.get_financial_years()
    active_fy = next((y for y in years if (y.get('active') or '').upper() == 'Y'), years[0] if years else None)
    tabs, bc = _hrms_tabs('Change Financial Year')
    return render_template('payroll/master_crud.html', mode='change_fy', heading='Change Financial Year',
                           items=years, active_fy=active_fy, lookups={'years': HrmsPayrollModel.get_year_masters()},
                           hrms_tabs=tabs, hrms_breadcrumb=bc)


@payroll_bp.route('/year_master', methods=['GET', 'POST'])
def year_master():
    if request.method == 'POST':
        action = (request.form.get('action') or 'SAVE').upper()
        page_arg = max(1, safe_int(request.form.get('page') or request.args.get('page'), 1))
        if action == 'DELETE':
            ok, msg = HrmsPayrollModel.delete_year_master(request.form.get('id'))
            flash(msg, 'success' if ok else 'danger')
        else:
            ok, msg = HrmsPayrollModel.save_year_master(request.form)
            flash(msg, 'success' if ok else 'danger')
        return redirect(url_for('payroll.year_master', page=page_arg))
    page = max(1, safe_int(request.args.get('page'), 1))
    items, total = HrmsPayrollModel.get_year_masters_paginated(page=page, per_page=10)
    pagination, page_range = _paginate_meta(page, 10, total)
    tabs, bc = _hrms_tabs('Year Master')
    return render_template('payroll/master_crud.html', mode='year', heading='Year Master',
                           items=items, lookups={},
                           pagination=pagination, page_range=page_range,
                           hrms_tabs=tabs, hrms_breadcrumb=bc)


@payroll_bp.route('/ltc_block_year_master', methods=['GET', 'POST'])
def ltc_block_year_master():
    if request.method == 'POST':
        action = (request.form.get('action') or 'SAVE').upper()
        if action == 'DELETE':
            HrmsPayrollModel.delete_ltc_block(request.form.get('id'))
            flash('LTC Block Year deleted.', 'success')
        elif action == 'CHANGE':
            ok, msg = HrmsPayrollModel.activate_ltc_block(request.form.get('block_id'))
            flash(msg, 'success' if ok else 'danger')
        else:
            ok, msg = HrmsPayrollModel.save_ltc_block(request.form)
            flash(msg, 'success' if ok else 'danger')
        return redirect(url_for('payroll.ltc_block_year_master', page=request.args.get('page', 1)))
    all_blocks = HrmsPayrollModel.get_ltc_blocks()
    page = max(1, safe_int(request.args.get('page'), 1))
    per_page = 10
    page_items = all_blocks[(page - 1) * per_page: page * per_page]
    pagination, page_range = _paginate_meta(page, per_page, len(all_blocks))
    tabs, bc = _hrms_tabs('LTC Block Year Master')
    return render_template(
        'payroll/master_crud.html',
        mode='ltc_block',
        heading='LTC Block Year Master',
        items=page_items,
        all_blocks=all_blocks,
        lookups={'ltc_years': list(range(1988, 2025, 4))},
        pagination=pagination,
        page_range=page_range,
        hrms_tabs=tabs,
        hrms_breadcrumb=bc,
    )


@payroll_bp.route('/association_master', methods=['GET', 'POST'])
def association_master():
    if request.method == 'POST':
        action = (request.form.get('action') or 'SAVE').upper()
        if action == 'DELETE':
            HrmsPayrollModel.delete_association(request.form.get('id'))
            flash('Association deleted.', 'success')
        else:
            ok, msg = HrmsPayrollModel.save_association(request.form)
            flash(msg, 'success' if ok else 'danger')
        return redirect(url_for('payroll.association_master'))
    tabs, bc = _hrms_tabs('Association Master')
    return render_template('payroll/master_crud.html', mode='association', heading='Association Master',
                           items=HrmsPayrollModel.get_associations(), lookups={},
                           hrms_tabs=tabs, hrms_breadcrumb=bc)


@payroll_bp.route('/association_master/delete/<int:asso_id>', methods=['POST'])
def delete_association(asso_id):
    HrmsPayrollModel.delete_association(asso_id)
    flash('Association removed successfully.', 'success')
    return redirect(url_for('payroll.association_master'))


@payroll_bp.route('/nature_master', methods=['GET', 'POST'])
def nature_master():
    if request.method == 'POST':
        action = (request.form.get('action') or 'SAVE').upper()
        if action == 'DELETE':
            ok, msg = HrmsPayrollModel.delete_nature(request.form.get('id'))
            flash(msg, 'success' if ok else 'danger')
        else:
            ok, msg = HrmsPayrollModel.save_nature(request.form, session.get('user_id'))
            flash(msg, 'success' if ok else 'danger')
        return redirect(url_for('payroll.nature_master', page=request.args.get('page', 1)))
    all_items = HrmsPayrollModel.get_natures()
    page = max(1, safe_int(request.args.get('page'), 1))
    per_page = 10
    page_items = all_items[(page - 1) * per_page: page * per_page]
    pagination, page_range = _paginate_meta(page, per_page, len(all_items))
    tabs, bc = _hrms_tabs('Nature Master')
    return render_template('payroll/master_crud.html', mode='nature', heading='Nature Master',
                           items=page_items, lookups={},
                           pagination=pagination, page_range=page_range,
                           hrms_tabs=tabs, hrms_breadcrumb=bc)


@payroll_bp.route('/nature_master/delete/<nature_id>', methods=['POST'])
def delete_nature(nature_id):
    HrmsPayrollModel.delete_nature(nature_id)
    flash('Nature removed successfully.', 'success')
    return redirect(url_for('payroll.nature_master'))


@payroll_bp.route('/formula_master', methods=['GET', 'POST'])
def formula_master():
    if request.method == 'POST':
        action = (request.form.get('action') or 'SAVE').upper()
        if action == 'DELETE':
            HrmsPayrollModel.delete_formula(request.form.get('id'))
            flash('Formula deleted.', 'success')
        else:
            ok, msg = HrmsPayrollModel.save_formula(request.form, session.get('user_id'))
            flash(msg, 'success' if ok else 'danger')
        return redirect(url_for('payroll.formula_master', page=request.args.get('page', 1)))
    all_items = HrmsPayrollModel.get_formulas()
    page = max(1, safe_int(request.args.get('page'), 1))
    per_page = 10
    page_items = all_items[(page - 1) * per_page: page * per_page]
    pagination, page_range = _paginate_meta(page, per_page, len(all_items))
    all_heads = DB.fetch_all("""
        SELECT pk_headid AS id,
               ISNULL(NULLIF(LTRIM(RTRIM(shortdesc)), ''), LTRIM(RTRIM(description))) AS name,
               headtype
        FROM SAL_Head_Mst
        ORDER BY CASE WHEN headtype = 'E' THEN 0 ELSE 1 END, ISNULL(displayorder, 999), pk_headid
    """)
    tabs, bc = _hrms_tabs('Formula Master')
    return render_template('payroll/master_crud.html', mode='formula', heading='Formula Master',
                           items=page_items, lookups={'heads': all_heads},
                           pagination=pagination, page_range=page_range,
                           hrms_tabs=tabs, hrms_breadcrumb=bc)


@payroll_bp.route('/loan_nature_master', methods=['GET', 'POST'])
def loan_nature_master():
    if request.method == 'POST':
        action = (request.form.get('action') or 'SAVE').upper()
        if action == 'DELETE':
            ok, msg = HrmsPayrollModel.delete_loan_nature(request.form.get('id'))
            flash(msg, 'success' if ok else 'danger')
        else:
            ok, msg = HrmsPayrollModel.save_loan_nature(request.form, session.get('user_id'))
            flash(msg, 'success' if ok else 'danger')
        return redirect(url_for('payroll.loan_nature_master', page=request.args.get('page', 1)))
    all_items = HrmsPayrollModel.get_loan_natures()
    page = max(1, safe_int(request.args.get('page'), 1))
    per_page = 10
    page_items = all_items[(page - 1) * per_page: page * per_page]
    pagination, page_range = _paginate_meta(page, per_page, len(all_items))
    tabs, bc = _hrms_tabs('Loan Nature Master')
    return render_template('payroll/master_crud.html', mode='loan_nature', heading='Loan Nature Master',
                           items=page_items, lookups={},
                           pagination=pagination, page_range=page_range,
                           hrms_tabs=tabs, hrms_breadcrumb=bc)


@payroll_bp.route('/da_rate_master', methods=['GET', 'POST'])
def da_rate_master():
    if request.method == 'POST':
        action = (request.form.get('action') or 'SAVE').upper()
        if action == 'DELETE':
            ok, msg = HrmsPayrollModel.delete_da_rate(request.form.get('id'))
            flash(msg, 'success' if ok else 'danger')
        else:
            ok, msg = HrmsPayrollModel.save_da_rate(request.form)
            flash(msg, 'success' if ok else 'danger')
        return redirect(url_for('payroll.da_rate_master', page=request.args.get('page', 1)))
    all_items = HrmsPayrollModel.get_da_rates()
    page = max(1, safe_int(request.args.get('page'), 1))
    per_page = 5
    page_items = all_items[(page - 1) * per_page: page * per_page]
    pagination, page_range = _paginate_meta(page, per_page, len(all_items))
    tabs, bc = _hrms_tabs('DA Rate Master')
    return render_template('payroll/master_crud.html', mode='da_rate', heading='DA/MA Rate Master',
                           items=page_items, lookups={'formulas': HrmsPayrollModel.get_da_formulas()},
                           pagination=pagination, page_range=page_range,
                           hrms_tabs=tabs, hrms_breadcrumb=bc)


@payroll_bp.route('/bank_master', methods=['GET', 'POST'])
def bank_master():
    if request.method == 'POST':
        action = (request.form.get('action') or 'SAVE').upper()
        if action == 'DELETE':
            ok, msg = HrmsPayrollModel.delete_bank(request.form.get('id'))
            flash(msg, 'success' if ok else 'danger')
        else:
            ok, msg = HrmsPayrollModel.save_bank(request.form, session.get('user_id'))
            flash(msg, 'success' if ok else 'danger')
        return redirect(url_for('payroll.bank_master', page=request.args.get('page', 1)))
    page = max(1, safe_int(request.args.get('page'), 1))
    search = safe_str(request.args.get('search'), 80)
    items, total = HrmsPayrollModel.get_banks_paginated(page=page, per_page=10, search=search)
    pagination, page_range = _paginate_meta(page, 10, total)
    tabs, bc = _hrms_tabs('Bank Master')
    return render_template('payroll/master_crud.html', mode='bank', heading='Bank Master',
                           items=items, search=search, lookups={},
                           pagination=pagination, page_range=page_range,
                           hrms_tabs=tabs, hrms_breadcrumb=bc)


@payroll_bp.route('/salary_head_master', methods=['GET', 'POST'])
def salary_head_master():
    if request.method == 'POST':
        action = (request.form.get('action') or 'SAVE').upper()
        if action == 'DELETE':
            ok, msg = HrmsPayrollModel.delete_salary_head(request.form.get('id'))
            flash(msg, 'success' if ok else 'danger')
        else:
            ok, msg = HrmsPayrollModel.save_salary_head(request.form, session.get('user_id'))
            flash(msg, 'success' if ok else 'danger')
        return redirect(url_for('payroll.salary_head_master', page=request.args.get('page', 1)))
    all_items = HrmsPayrollModel.get_salary_heads_all()
    page = max(1, safe_int(request.args.get('page'), 1))
    per_page = 50
    page_items = all_items[(page - 1) * per_page: page * per_page]
    pagination, page_range = _paginate_meta(page, per_page, len(all_items))
    tabs, bc = _hrms_tabs('Salary Head Master')
    return render_template(
        'payroll/salary_head_master.html',
        heading='Salary Head Master',
        items=page_items,
        lookups={
            'formulas': HrmsPayrollModel.get_formulas(),
            'parent_heads': HrmsPayrollModel.get_parent_heads(),
            'fixed_heads': HrmsPayrollModel.get_fixed_heads(),
        },
        pagination=pagination,
        page_range=page_range,
        hrms_tabs=tabs,
        hrms_breadcrumb=bc,
    )


@payroll_bp.route('/head_slab_master', methods=['GET', 'POST'])
def head_slab_master():
    if request.method == 'POST':
        action = (request.form.get('action') or 'SAVE').upper()
        hid = safe_str(request.form.get('head_id') or request.args.get('head_id'), 10)
        if action == 'DELETE':
            ok, msg = HrmsPayrollModel.delete_head_slab(request.form.get('id'))
            flash(msg, 'success' if ok else 'danger')
        else:
            ok, msg = HrmsPayrollModel.save_head_slab(request.form, session.get('user_id'))
            flash(msg, 'success' if ok else 'danger')
        return redirect(url_for('payroll.head_slab_master', head_id=hid))
    head_id = safe_int(request.args.get('head_id'), 0)
    items = HrmsPayrollModel.get_head_slabs(head_id) if head_id else []
    default_basedon = str(items[0]['basedon']) if items else ''
    lk = {
        'mapped_heads': HrmsPayrollModel.get_mapped_slab_heads(),
        'ddos': HrmsPayrollModel.get_ddos_by_controlling(''),
        'salary_types': HrmsPayrollModel.get_salary_types(),
        'city_cats': HrmsPayrollModel.get_city_categories(),
        'cities': [],
        'classes': HrmsPayrollModel.get_classes(),
        'natures': HrmsPayrollModel.get_natures(),
        'formulas': HrmsPayrollModel.get_formulas(),
    }
    tabs, bc = _hrms_tabs('Head Slab Master')
    return render_template(
        'payroll/head_slab_master.html',
        heading='Head Slab Master',
        items=items,
        filters={'head_id': str(head_id) if head_id else '', 'basedon': default_basedon},
        lookups=lk,
        hrms_tabs=tabs,
        hrms_breadcrumb=bc,
    )


@payroll_bp.route('/grade_master', methods=['GET', 'POST'])
def grade_master():
    if request.method == 'POST':
        action = (request.form.get('action') or 'SAVE').upper()
        if action == 'DELETE':
            ok, msg = HrmsPayrollModel.delete_grade(request.form.get('id'))
            flash(msg, 'success' if ok else 'danger')
        else:
            ok, msg = HrmsPayrollModel.save_grade(request.form, session.get('user_id'))
            flash(msg, 'success' if ok else 'danger')
        return redirect(url_for('payroll.grade_master', page=request.args.get('page', 1)))
    page = max(1, safe_int(request.args.get('page'), 1))
    items, total = HrmsPayrollModel.get_grades_paginated(page=page, per_page=10)
    pagination, page_range = _paginate_meta(page, 10, total)
    tabs, bc = _hrms_tabs('Grade Master')
    return render_template(
        'payroll/grade_master.html',
        heading='Grade Master',
        items=items,
        pagination=pagination,
        page_range=page_range,
        hrms_tabs=tabs,
        hrms_breadcrumb=bc,
    )


@payroll_bp.route('/grade_master_print')
def grade_master_print():
    rows = HrmsPayrollModel.get_grades_all()
    headers = ['S. No.', 'Grade Details', 'Grade Pay', 'Increment Type', 'Grade Code/Level', 'Remarks']
    grid_rows = [
        [i + 1, r['gradedetails'], r['gradepay'], r['inctype_label'], r['gradecode'], r['remarks']]
        for i, r in enumerate(rows)
    ]
    return _export_pdf(
        'grade_master.pdf',
        'GRADE MASTER',
        f'CCS HAU HRMS - Total Grades: {len(rows)}',
        {'Total Records': len(rows)},
        headers,
        grid_rows,
        landscape_mode=False,
    )


@payroll_bp.route('/paymatrix_master', methods=['GET', 'POST'])
def paymatrix_master():
    if request.method == 'POST':
        ok, msg = HrmsPayrollModel.save_paymatrix_bulk(request.form, session.get('user_id'))
        flash(msg, 'success' if ok else 'danger')
        return redirect(url_for(
            'payroll.paymatrix_master',
            level_type=safe_str(request.form.get('level_type'), 20),
            grade_id=safe_str(request.form.get('grade_id'), 25),
            hl=safe_str(request.form.get('hl'), 10),
            view='1' if ok else safe_str(request.form.get('view'), 2),
        ))
    level_type = safe_str(request.args.get('level_type'), 20)
    if level_type == '0':
        level_type = ''
    grade_id = safe_str(request.args.get('grade_id'), 25)
    hl = safe_str(request.args.get('hl'), 10)
    show_view = request.args.get('view') == '1'
    entry_rows = HrmsPayrollModel.get_paymatrix_cells(level_type, grade_id, hl) if hl != '' else []
    matrix_view = HrmsPayrollModel.get_paymatrix_pivot(level_type, grade_id, hl) if (show_view and level_type) else {'columns': [], 'rows': [], 'total_cells': 0}
    tabs, bc = _hrms_tabs('PayMatrix Master')
    return render_template(
        'payroll/master_crud.html',
        mode='paymatrix',
        heading='Pay Matrix Master',
        items=entry_rows,
        matrix_view=matrix_view,
        filters={'level_type': level_type, 'grade_id': grade_id, 'hl': hl, 'view': '1' if show_view else ''},
        lookups={'grades_fmt': HrmsPayrollModel.get_grades_formatted()},
        hrms_tabs=tabs,
        hrms_breadcrumb=bc,
    )


@payroll_bp.route('/ddo_dept_mapping', methods=['GET', 'POST'])
def ddo_dept_mapping():
    if request.method == 'POST':
        action = (request.form.get('action') or 'SAVE').upper()
        if action == 'DELETE':
            HrmsPayrollModel.delete_ddo_dept_mapping(request.form.get('id'))
            flash('DDO Department Mapping deleted.', 'success')
        else:
            ok, msg = HrmsPayrollModel.save_ddo_dept_mapping(request.form.get('ddo_id'), request.form.getlist('dept_ids'))
            flash(msg, 'success' if ok else 'danger')
        return redirect(url_for('payroll.ddo_dept_mapping', page=request.args.get('page', 1)))
    all_items = HrmsPayrollModel.get_ddo_dept_mappings()
    page = max(1, safe_int(request.args.get('page'), 1))
    per_page = 10
    page_items = all_items[(page - 1) * per_page: page * per_page]
    pagination, page_range = _paginate_meta(page, per_page, len(all_items))
    lk = HrmsPayrollModel.get_lookups()
    tabs, bc = _hrms_tabs('DDO Department Mapping')
    return render_template(
        'payroll/master_crud.html',
        mode='ddo_dept',
        heading='DDO Department Mapping',
        items=page_items,
        lookups={'ddos': HrmsPayrollModel.get_ddos_by_controlling(''), 'departments': lk['departments']},
        pagination=pagination,
        page_range=page_range,
        hrms_tabs=tabs,
        hrms_breadcrumb=bc,
    )


@payroll_bp.route('/designation_fund_mapping', methods=['GET', 'POST'])
def designation_fund_mapping():
    if request.method == 'POST':
        action = (request.form.get('action') or 'SAVE').upper()
        if action == 'DELETE':
            HrmsPayrollModel.delete_desig_fund_mapping(request.form.get('id'))
            flash('Mapping deleted.', 'success')
        else:
            ok, msg = HrmsPayrollModel.save_desig_fund_mapping(request.form, session.get('user_id'))
            flash(msg, 'success' if ok else 'danger')
        rargs = {'page': request.args.get('page', 1)}
        for _fk in ('controlling_id', 'ddo_id', 'dept_id', 'section_id'):
            _fv = safe_str(request.args.get(_fk), 25)
            if _fv:
                rargs[_fk] = _fv
        return redirect(url_for('payroll.designation_fund_mapping', **rargs))
    page = max(1, safe_int(request.args.get('page'), 1))
    controlling_id = safe_str(request.args.get('controlling_id'), 25)
    if not request.args and not controlling_id:
        def_ctrl, _ = _session_loc_defaults()
        if def_ctrl:
            controlling_id = def_ctrl
    ddo_id = safe_str(request.args.get('ddo_id'), 25)
    dept_id = safe_str(request.args.get('dept_id'), 25)
    section_id = safe_str(request.args.get('section_id'), 25)
    items, total = HrmsPayrollModel.get_desig_fund_mappings_paginated(
        page=page, per_page=10, controlling_id=controlling_id, ddo_id=ddo_id,
        dept_id=dept_id, section_id=section_id
    )
    pagination, page_range = _paginate_meta(page, 10, total)
    lk = HrmsPayrollModel.get_lookups()
    lk['ddos'] = HrmsPayrollModel.get_ddos_by_controlling(controlling_id) if controlling_id else []
    lk['departments'] = HrmsPayrollModel.get_depts_by_ddo(ddo_id) if ddo_id else lk['departments']
    lk['specializations'] = HrmsPayrollModel.get_specializations()
    lk['sections'] = HrmsPayrollModel.get_sections_by_dept(dept_id) if dept_id else []
    lk['scheme_codes'] = HrmsPayrollModel.get_scheme_codes('', '')
    lk['grades_fmt'] = [
        {'id': g['id'], 'name': f"{g['name']}({g['gradepay'] or 0})"}
        for g in lk['grades']
    ]
    tabs, bc = _hrms_tabs('Designation Fund Type Mapping')
    return render_template('payroll/master_crud.html', mode='desig_fund', heading='Designation Fund Type Mapping',
                           items=items,
                           filters={'controlling_id': controlling_id, 'ddo_id': ddo_id, 'dept_id': dept_id, 'section_id': section_id},
                           lookups=lk,
                           pagination=pagination, page_range=page_range,
                           hrms_tabs=tabs, hrms_breadcrumb=bc)


@payroll_bp.route('/quarter_category_master', methods=['GET', 'POST'])
def quarter_category_master():
    if request.method == 'POST':
        action = (request.form.get('action') or 'SAVE').upper()
        if action == 'DELETE':
            ok, msg = HrmsPayrollModel.delete_quarter_category(request.form.get('id'))
            flash(msg, 'success' if ok else 'danger')
        else:
            ok, msg = HrmsPayrollModel.save_quarter_category(request.form, session.get('user_id'))
            flash(msg, 'success' if ok else 'danger')
        return redirect(url_for('payroll.quarter_category_master'))
    page = max(1, safe_int(request.args.get('page'), 1))
    items, total = HrmsPayrollModel.get_quarter_categories_paginated(page=page, per_page=10)
    pagination, page_range = _paginate_meta(page, 10, total)
    tabs, bc = _hrms_tabs('Quarter Category Master')
    return render_template('payroll/master_crud.html', mode='qcat', heading='Quarter Category Master',
                           items=items, lookups={}, pagination=pagination, page_range=page_range,
                           hrms_tabs=tabs, hrms_breadcrumb=bc)


@payroll_bp.route('/quarter_master', methods=['GET', 'POST'])
def quarter_master():
    if request.method == 'POST':
        action = (request.form.get('action') or 'SAVE').upper()
        redir_city = safe_str(request.args.get('city_id') or request.form.get('filter_city_id') or request.form.get('city_id'), 25)
        redir_qcat = safe_str(request.args.get('qcat_id') or request.form.get('filter_qcat_id'), 25)
        if action == 'DELETE':
            ok, msg = HrmsPayrollModel.delete_quarter(request.form.get('id'))
            flash(msg, 'success' if ok else 'danger')
        else:
            ok, msg = HrmsPayrollModel.save_quarter(request.form, session.get('user_id'))
            flash(msg, 'success' if ok else 'danger')
        rargs = {'page': request.args.get('page', 1)}
        if redir_city:
            rargs['city_id'] = redir_city
        if redir_qcat:
            rargs['qcat_id'] = redir_qcat
        return redirect(url_for('payroll.quarter_master', **rargs))
    page = max(1, safe_int(request.args.get('page'), 1))
    city_id = safe_str(request.args.get('city_id'), 25)
    qcat_id = safe_str(request.args.get('qcat_id'), 25)
    if city_id:
        items, total = HrmsPayrollModel.get_quarters_paginated(page=page, per_page=10, city_id=city_id, qcat_id=qcat_id)
    else:
        items, total = [], 0
    pagination, page_range = _paginate_meta(page, 10, total)
    lk = HrmsPayrollModel.get_lookups()
    tabs, bc = _hrms_tabs('Quarter Master')
    return render_template('payroll/master_crud.html', mode='quarter', heading='Quarter Master',
                           items=items, filters={'city_id': city_id, 'qcat_id': qcat_id},
                           lookups={'cities': lk['cities'], 'quarter_cats': lk['quarter_cats']},
                           pagination=pagination, page_range=page_range,
                           hrms_tabs=tabs, hrms_breadcrumb=bc)


def _render_emp_payroll(caption, mode, retired_only=False):
    filters = {k: request.values.get(k, '') for k in ('emp_code', 'emp_name', 'controlling_id', 'loc_id', 'ddo_id', 'desig_id', 'dept_id', 'nature_id', 'fund_id', 'fetch')}
    if request.method == 'POST':
        action = (request.form.get('action') or '').upper()
        if action == 'SAVE_HEAD':
            ok, msg = HrmsPayrollModel.save_employee_head(
                request.form.get('emp_id'), request.form.get('head_id'),
                request.form.get('amount'), session.get('user_id'), request.form.get('remarks', '')
            )
            flash(msg, 'success' if ok else 'danger')
        elif action == 'SAVE_GPF_OPT':
            ok, msg = HrmsPayrollModel.save_employee_head(
                request.form.get('emp_id'), 10, request.form.get('amount'), session.get('user_id'), 'GPF Optional Share'
            )
            flash(msg, 'success' if ok else 'danger')
        elif action == 'SAVE_FMA':
            _ok, _cat, _msg = HrmsPayrollModel.update_fma_approval(request.form.get('emp_id'), request.form.get('approved') == '1', session.get('user_id'))
            flash(_msg, _cat)
        filters['fetch'] = '1'
    rows = HrmsPayrollModel.search_employees_payroll(filters, retired_only=retired_only) if (filters['fetch'] == '1' or any(filters[k] for k in ('emp_code', 'emp_name', 'ddo_id', 'dept_id'))) else []
    tabs, bc = _hrms_tabs(caption)
    return render_template('payroll/employee_payroll_search.html', mode=mode, heading=caption,
                           filters=filters, rows=rows, lookups=HrmsPayrollModel.get_lookups(),
                           hrms_tabs=tabs, hrms_breadcrumb=bc)


@payroll_bp.route('/employee_master', methods=['GET', 'POST'])
def employee_master():
    from app.blueprints.establishment import _handle_employee_master
    user_id = session.get('user_id')
    loc_id = session.get('selected_loc')
    if is_portal_admin(user_id):
        perm = {'AllowView': 1, 'AllowAdd': 1, 'AllowUpdate': 1, 'AllowDelete': 1}
    else:
        perm = NavModel.check_permission(user_id, loc_id, 'Employee Master') or {
            'AllowView': 1, 'AllowAdd': 0, 'AllowUpdate': 0, 'AllowDelete': 0
        }
    tabs, bc = _hrms_tabs('Employee Master')
    return _handle_employee_master(
        endpoint_name='payroll.employee_master',
        extra_ctx={'hrms_tabs': tabs, 'hrms_breadcrumb': bc},
        perm_override=perm,
    )


@payroll_bp.route('/employee_master_schemewise', methods=['GET', 'POST'])
def employee_master_schemewise():
    from app.blueprints.establishment import _handle_employee_master_scheme_wise
    user_id = session.get('user_id')
    loc_id = session.get('selected_loc')
    if is_portal_admin(user_id):
        perm = {'AllowView': 1, 'AllowAdd': 1, 'AllowUpdate': 1, 'AllowDelete': 1}
    else:
        perm = NavModel.check_permission(user_id, loc_id, 'Employee Master Scheme Wise') or {
            'AllowView': 1, 'AllowAdd': 0, 'AllowUpdate': 0, 'AllowDelete': 0
        }
    tabs, bc = _hrms_tabs('Employee Master Scheme Wise')
    return _handle_employee_master_scheme_wise(
        endpoint_name='payroll.employee_master_schemewise',
        extra_ctx={'hrms_tabs': tabs, 'hrms_breadcrumb': bc},
        perm_override=perm,
    )


@payroll_bp.route('/retired_employee_details', methods=['GET', 'POST'])
def retired_employee_details():
    from app.blueprints.establishment import _handle_employee_master
    user_id = session.get('user_id')
    loc_id = session.get('selected_loc')
    if is_portal_admin(user_id):
        perm = {'AllowView': 1, 'AllowAdd': 1, 'AllowUpdate': 1, 'AllowDelete': 1}
    else:
        perm = NavModel.check_permission(user_id, loc_id, 'Retired Employee Details') or {
            'AllowView': 1, 'AllowAdd': 0, 'AllowUpdate': 0, 'AllowDelete': 0
        }
    tabs, bc = _hrms_tabs('Retired Employee Details')
    return _handle_employee_master(
        endpoint_name='payroll.retired_employee_details',
        extra_ctx={'hrms_tabs': tabs, 'hrms_breadcrumb': bc},
        perm_override=perm,
        retired_only=True,
    )


@payroll_bp.route('/employee_head_assign', methods=['GET', 'POST'])
def employee_head_assign():
    filter_keys = (
        'emp_code', 'manual_emp_code', 'emp_name', 'controlling_id', 'loc_id',
        'ddo_id', 'desig_id', 'dept_id', 'nature_id', 'pf_type', 'sort_by',
        'fund_id', 'head_id', 'sal_type_id', 'update_type', 'budget_head_id', 'emp_type',
    )

    if request.method == 'POST':
        action = (request.form.get('action') or '').strip().upper()
        if action == 'RESET':
            return redirect(url_for('payroll.employee_head_assign'))
        if action == 'RETURN':
            args = {k: safe_str(request.form.get(k), 60) for k in filter_keys if safe_str(request.form.get(k), 60)}
            return redirect(url_for('payroll.employee_head_assign', **args))
        if action == 'ASSIGN':
            head_id = safe_str(request.form.get('head_id'), 20)
            update_type = safe_str(request.form.get('update_type') or 'Overwrite', 20)
            emp_ids = request.form.getlist('emp_ids')
            ok, msg, _ = HrmsPayrollModel.bulk_assign_head(head_id, emp_ids, update_type, session.get('user_id'))
            flash(msg, 'success' if ok else 'danger')
            args = {k: safe_str(request.form.get(k), 60) for k in filter_keys if safe_str(request.form.get(k), 60)}
            args['fetch'] = '1'
            return redirect(url_for('payroll.employee_head_assign', **args))
        # VIEW
        ctrl_id = safe_str(request.form.get('controlling_id'), 25)
        head_id = safe_str(request.form.get('head_id'), 20)
        args = {k: safe_str(request.form.get(k), 60) for k in filter_keys if safe_str(request.form.get(k), 60)}
        if not ctrl_id or not head_id:
            flash('Please select Controlling Office and Head.', 'danger')
            return redirect(url_for('payroll.employee_head_assign', **args))
        args['fetch'] = '1'
        return redirect(url_for('payroll.employee_head_assign', **args))

    default_ctrl_id = ''
    if not request.args:
        sel_loc = safe_str(session.get('selected_loc'), 25)
        if sel_loc:
            ctrl_row = DB.fetch_one("""
                SELECT TOP 1 D.fk_Controllid
                FROM DDO_Loc_Mapping M
                JOIN DDO_Mst D ON M.fk_ddoid = D.pk_ddoid
                WHERE M.fk_locid = ? AND ISNULL(D.fk_Controllid, '') <> ''
                ORDER BY M.pk_mapid
            """, [sel_loc])
            if ctrl_row and ctrl_row.get('fk_Controllid'):
                default_ctrl_id = safe_str(ctrl_row['fk_Controllid'], 25)

    filters = {
        'emp_code': safe_str(request.args.get('emp_code'), 25),
        'manual_emp_code': safe_str(request.args.get('manual_emp_code'), 50),
        'emp_name': safe_str(request.args.get('emp_name'), 100),
        'controlling_id': safe_str(request.args.get('controlling_id'), 25) or default_ctrl_id,
        'loc_id': safe_str(request.args.get('loc_id'), 25),
        'ddo_id': safe_str(request.args.get('ddo_id'), 25),
        'desig_id': safe_str(request.args.get('desig_id'), 25),
        'dept_id': safe_str(request.args.get('dept_id'), 25),
        'nature_id': safe_str(request.args.get('nature_id'), 25),
        'pf_type': safe_str(request.args.get('pf_type'), 5),
        'sort_by': safe_str(request.args.get('sort_by') or 'manualempcode', 30) or 'manualempcode',
        'fund_id': safe_str(request.args.get('fund_id'), 25),
        'head_id': safe_str(request.args.get('head_id'), 20),
        'sal_type_id': safe_str(request.args.get('sal_type_id') or '0', 10) or '0',
        'update_type': safe_str(request.args.get('update_type') or 'Overwrite', 20) or 'Overwrite',
        'budget_head_id': safe_str(request.args.get('budget_head_id'), 20),
        'emp_type': safe_str(request.args.get('emp_type') or 'A', 5) or 'A',
        'fetch': safe_str(request.args.get('fetch'), 2),
    }

    show_grid = filters['fetch'] == '1' and bool(filters['controlling_id']) and bool(filters['head_id'])
    rows = HrmsPayrollModel.search_head_assign_employees(filters) if show_grid else []

    lk = HrmsPayrollModel.get_lookups()
    assign_heads = HrmsPayrollModel.get_assignable_heads()
    selected_head_desc = ''
    for h in assign_heads:
        if str(h['id']) == str(filters['head_id']):
            selected_head_desc = h['description'] or ''
            break

    ddos = HrmsPayrollModel.get_ddos_by_controlling(filters['controlling_id']) if filters['controlling_id'] else []
    locs = HrmsPayrollModel.get_locations_by_office(filters['controlling_id'], filters['ddo_id']) if (filters['controlling_id'] or filters['ddo_id']) else []
    depts = HrmsPayrollModel.get_depts_by_ddo(filters['ddo_id']) if filters['ddo_id'] else []
    budget_heads = HrmsPayrollModel.get_scheme_codes(filters['fund_id'], '')
    sal_types = HrmsPayrollModel.get_salary_types()

    tabs, bc = _hrms_tabs('Employee Head Assign')
    return render_template(
        'payroll/employee_head_assign.html',
        heading='Employee Head Assign',
        filters=filters,
        rows=rows,
        show_grid=show_grid,
        selected_head_desc=selected_head_desc,
        lookups={
            'controlling_offices': lk['controlling_offices'],
            'ddos': ddos,
            'locations': locs,
            'designations': lk['designations'],
            'departments': depts,
            'natures': lk['natures'],
            'fund_types': lk['fund_types'],
            'heads': assign_heads,
            'sal_types': sal_types,
            'budget_heads': budget_heads,
        },
        hrms_tabs=tabs,
        hrms_breadcrumb=bc,
    )


@payroll_bp.route('/gpf_optional_share', methods=['GET', 'POST'])
def gpf_optional_share():
    filter_keys = (
        'emp_code', 'manual_emp_code', 'emp_name', 'controlling_id',
        'loc_id', 'ddo_id', 'desig_id', 'dept_id', 'section_id',
    )
    active_fin_id = HrmsPayrollModel.get_active_fin_id()

    if request.method == 'POST':
        action = (request.form.get('action') or '').strip().upper()
        if action == 'RESET':
            return redirect(url_for('payroll.gpf_optional_share'))
        args = {k: safe_str(request.form.get(k), 60) for k in filter_keys if safe_str(request.form.get(k), 60)}
        if action == 'SAVE':
            fin_id = safe_str(request.form.get('fin_id'), 15) or active_fin_id
            ok, msg = HrmsPayrollModel.save_gpf_optional_shares_bulk(request.form, fin_id, session.get('user_id'))
            flash(msg, 'success' if ok else 'danger')
            args['fetch'] = '1'
            return redirect(url_for('payroll.gpf_optional_share', **args))
        # VIEW
        args['fetch'] = '1'
        return redirect(url_for('payroll.gpf_optional_share', **args))

    filters = {
        'emp_code': safe_str(request.args.get('emp_code'), 25),
        'manual_emp_code': safe_str(request.args.get('manual_emp_code'), 25),
        'emp_name': safe_str(request.args.get('emp_name'), 50),
        'controlling_id': safe_str(request.args.get('controlling_id'), 25),
        'loc_id': safe_str(request.args.get('loc_id'), 25),
        'ddo_id': safe_str(request.args.get('ddo_id'), 25),
        'desig_id': safe_str(request.args.get('desig_id'), 25),
        'dept_id': safe_str(request.args.get('dept_id'), 25),
        'section_id': safe_str(request.args.get('section_id'), 25),
        'fetch': safe_str(request.args.get('fetch'), 2),
    }
    if not request.args and not filters['controlling_id']:
        def_ctrl, _ = _session_loc_defaults()
        if def_ctrl:
            filters['controlling_id'] = def_ctrl

    show_grid = filters['fetch'] == '1'
    rows = HrmsPayrollModel.search_gpf_optional_share_employees(filters, active_fin_id) if show_grid else []

    lk = HrmsPayrollModel.get_lookups()
    fin_years = HrmsPayrollModel.get_fin_years_formatted()
    ddos = HrmsPayrollModel.get_ddos_by_controlling(filters['controlling_id']) if filters['controlling_id'] else lk['ddos']
    locs = HrmsPayrollModel.get_locations_by_office(filters['controlling_id'], filters['ddo_id']) if (filters['controlling_id'] or filters['ddo_id']) else []
    depts = HrmsPayrollModel.get_depts_by_ddo(filters['ddo_id']) if filters['ddo_id'] else []
    secs = HrmsPayrollModel.get_sections_by_dept(filters['dept_id']) if filters['dept_id'] else HrmsPayrollModel.get_sections_by_dept('')

    tabs, bc = _hrms_tabs('GPF Optional Share')
    return render_template(
        'payroll/gpf_optional_share.html',
        heading='Employee GPF - Optional Share',
        filters=filters,
        rows=rows,
        show_grid=show_grid,
        active_fin_id=active_fin_id,
        lookups={
            'controlling_offices': lk['controlling_offices'],
            'ddos': ddos,
            'locations': locs,
            'designations': lk['designations'],
            'departments': depts,
            'sections': secs,
            'fin_years': fin_years,
        },
        hrms_tabs=tabs,
        hrms_breadcrumb=bc,
    )


@payroll_bp.route('/fma_approval_master', methods=['GET', 'POST'])
def fma_approval_master():
    if request.method == 'POST':
        emp_id = safe_str(request.form.get('emp_id'), 25)
        approved = str(request.form.get('fma_approved', '0')).strip() == '1'
        _ok, _cat, _msg = HrmsPayrollModel.update_fma_approval(emp_id, approved, session.get('user_id'))
        flash(_msg, _cat)
        return redirect(url_for(
            'payroll.fma_approval_master',
            emp_code=safe_str(request.form.get('emp_code'), 25),
            manual_emp_code=safe_str(request.form.get('manual_emp_code'), 25),
            emp_name=safe_str(request.form.get('emp_name'), 50),
            pf_no=safe_str(request.form.get('pf_no'), 50),
            fetch='1',
        ))
    filters = {
        'emp_code': safe_str(request.args.get('emp_code'), 25),
        'manual_emp_code': safe_str(request.args.get('manual_emp_code'), 25),
        'emp_name': safe_str(request.args.get('emp_name'), 50),
        'pf_no': safe_str(request.args.get('pf_no'), 50),
        'fetch': safe_str(request.args.get('fetch'), 2),
    }
    rows = HrmsPayrollModel.search_fma_employees(filters) if (
        filters['fetch'] == '1' or any(filters[k] for k in ('emp_code', 'manual_emp_code', 'emp_name', 'pf_no'))
    ) else []
    tabs, bc = _hrms_tabs('FMA Approval Master')
    return render_template(
        'payroll/fma_approval_master.html',
        heading='Employee FMA Approval',
        filters=filters,
        rows=rows,
        hrms_tabs=tabs,
        hrms_breadcrumb=bc,
    )


# ==============================================================================
# PART 2: ALL 39 PAYROLL DETAILS
# ==============================================================================
def _render_attendance_page(caption, is_adjust=False):
    now = datetime.now()
    filters = {
        'month': request.values.get('month', str(now.month)),
        'year': request.values.get('year', str(now.year)),
        'ddo_id': request.values.get('ddo_id', ''),
        'dept_id': request.values.get('dept_id', ''),
        'emp_code': request.values.get('emp_code', ''),
        'fetch': request.values.get('fetch', ''),
    }
    if request.method == 'POST' and (request.form.get('action') or '').upper() == 'UPDATE_ATT':
        HrmsPayrollModel.update_emp_attendance(
            request.form.get('id'), request.form.get('present'), request.form.get('lwp'),
            request.form.get('paiddays'), session.get('user_id')
        )
        flash('Employee attendance updated.', 'success')
        filters['fetch'] = '1'
    rows = HrmsPayrollModel.get_emp_attendance(filters) if (filters['fetch'] == '1' or request.method == 'POST') else []
    tabs, bc = _hrms_tabs(caption)
    return render_template('payroll/attendance_process.html', heading=caption, is_adjust=is_adjust,
                           filters=filters, rows=rows, lookups=HrmsPayrollModel.get_lookups(),
                           hrms_tabs=tabs, hrms_breadcrumb=bc)


@payroll_bp.route('/employee_attendance', methods=['GET', 'POST'])
def employee_attendance():
    now = datetime.now()
    filter_keys = (
        'emp_code', 'manual_emp_code', 'emp_name', 'controlling_id', 'loc_id', 'ddo_id',
        'desig_id', 'dept_id', 'nature_id', 'fund_id', 'month', 'scheme_group_id',
        'year', 'scheme_code_id', 'salary_type', 'fund_id2', 'salary_no',
        'scheme_group_id2', 'scheme_code_id2', 'fetch',
    )
    if request.method == 'POST':
        action = (request.form.get('action') or 'VIEW').strip().upper()
        if action == 'RESET':
            return redirect(url_for('payroll.employee_attendance'))
        args = {k: safe_str(request.form.get(k), 100) for k in filter_keys if k != 'fetch' and safe_str(request.form.get(k), 100)}
        if action == 'RETURN':
            return redirect(url_for('payroll.employee_attendance', **args))
        if action == 'PROCESS':
            cnt, skipped, msg = HrmsPayrollModel.process_emp_attendance(
                request.form.getlist('emp_ids'),
                request.form.get('month'), request.form.get('year'),
                request.form.get('salary_no'), request.form.get('salary_type'),
                session.get('user_id'),
            )
            flash(msg, 'success' if cnt > 0 else 'danger')
        elif action == 'UNPROCESS':
            cnt, locked_cnt, msg = HrmsPayrollModel.unprocess_emp_attendance(
                request.form.getlist('atten_ids')
            )
            flash(msg, 'success' if cnt > 0 else 'danger')
        args['fetch'] = '1'
        return redirect(url_for('payroll.employee_attendance', **args))

    filters = {k: safe_str(request.args.get(k, ''), 100) for k in filter_keys}
    if not request.args:
        sel_loc = safe_str(session.get('selected_loc'), 25)
        if sel_loc:
            ctrl_row = DB.fetch_one("""
                SELECT TOP 1 D.fk_Controllid
                FROM DDO_Loc_Mapping M
                JOIN DDO_Mst D ON M.fk_ddoid = D.pk_ddoid
                WHERE M.fk_locid = ? AND ISNULL(D.fk_Controllid, '') <> ''
                ORDER BY M.pk_mapid
            """, [sel_loc])
            if ctrl_row and ctrl_row.get('fk_Controllid'):
                filters['controlling_id'] = safe_str(ctrl_row['fk_Controllid'], 25)
    if not filters['month']:
        filters['month'] = str(now.month)
    if not filters['year']:
        filters['year'] = str(now.year)
    if not filters['salary_no']:
        filters['salary_no'] = '1'
    if filters['salary_type'] not in ('R', 'S'):
        filters['salary_type'] = 'R'

    fetched = (filters['fetch'] == '1')
    not_marked, marked, locked = [], [], []
    if fetched:
        not_marked, marked, locked, eff_m, eff_y = HrmsPayrollModel.get_attendance_buckets(filters)
        filters['month'] = str(eff_m)
        filters['year'] = str(eff_y)

    base_lk = HrmsPayrollModel.get_lookups()
    lookups = {
        'months': base_lk['months'],
        'years': base_lk['years'],
        'controlling_offices': base_lk['controlling_offices'],
        'designations': base_lk['designations'],
        'natures': base_lk['natures'],
        'fund_types': base_lk['fund_types'],
        'ddos': HrmsPayrollModel.get_ddos_by_controlling(filters['controlling_id']) if filters['controlling_id'] else [],
        'locations': HrmsPayrollModel.get_locations_by_office(filters['controlling_id'], filters['ddo_id']) if (filters['controlling_id'] or filters['ddo_id']) else [],
        'departments': HrmsPayrollModel.get_depts_by_ddo(filters['ddo_id']) if filters['ddo_id'] else [],
        'scheme_groups': HrmsPayrollModel.get_scheme_groups_by_fund(filters['fund_id']) if filters['fund_id'] else [],
        'scheme_codes': HrmsPayrollModel.get_scheme_codes(filters['fund_id'], filters['scheme_group_id']) if filters['scheme_group_id'] else [],
        'scheme_groups2': HrmsPayrollModel.get_scheme_groups_by_fund(filters['fund_id2']) if filters['fund_id2'] else [],
        'scheme_codes2': HrmsPayrollModel.get_scheme_codes(filters['fund_id2'], filters['scheme_group_id2']) if filters['scheme_group_id2'] else [],
    }
    tabs, bc = _hrms_tabs('Employee Attendance')
    return render_template(
        'payroll/employee_attendance_live.html',
        heading='Employee Attendance',
        filters=filters,
        fetched=fetched,
        not_marked=not_marked,
        marked=marked,
        locked=locked,
        lookups=lookups,
        hrms_tabs=tabs,
        hrms_breadcrumb=bc,
    )


@payroll_bp.route('/attendance_adjustment', methods=['GET', 'POST'])
def attendance_adjustment():
    now = datetime.now()
    filter_keys = (
        'emp_code', 'manual_emp_code', 'emp_name', 'controlling_id', 'loc_id', 'ddo_id',
        'desig_id', 'dept_id', 'nature_id', 'fund_id', 'month', 'scheme_group_id',
        'year', 'scheme_code_id', 'salary_no', 'salary_type', 'fetch',
    )
    if request.method == 'POST':
        action = (request.form.get('action') or 'VIEW').strip().upper()
        if action == 'RESET':
            return redirect(url_for('payroll.attendance_adjustment'))
        args = {k: safe_str(request.form.get(k), 100) for k in filter_keys if k != 'fetch' and safe_str(request.form.get(k), 100)}
        if action == 'RETURN':
            return redirect(url_for('payroll.attendance_adjustment', **args))
        if action == 'SAVE':
            ok, msg = HrmsPayrollModel.save_attendance_adjustments_bulk(request.form, session.get('user_id'))
            flash(msg, 'success' if ok else 'danger')
        args['fetch'] = '1'
        return redirect(url_for('payroll.attendance_adjustment', **args))

    filters = {k: safe_str(request.args.get(k, ''), 100) for k in filter_keys}
    if not request.args:
        sel_loc = safe_str(session.get('selected_loc'), 25)
        if sel_loc:
            ctrl_row = DB.fetch_one("""
                SELECT TOP 1 D.fk_Controllid
                FROM DDO_Loc_Mapping M
                JOIN DDO_Mst D ON M.fk_ddoid = D.pk_ddoid
                WHERE M.fk_locid = ? AND ISNULL(D.fk_Controllid, '') <> ''
                ORDER BY M.pk_mapid
            """, [sel_loc])
            if ctrl_row and ctrl_row.get('fk_Controllid'):
                filters['controlling_id'] = safe_str(ctrl_row['fk_Controllid'], 25)
    if not filters['month']:
        filters['month'] = str(now.month)
    if not filters['year']:
        filters['year'] = str(now.year)
    if not filters['salary_no']:
        filters['salary_no'] = '1'
    if filters['salary_type'] not in ('R', 'S'):
        filters['salary_type'] = 'R'

    fetched = (filters['fetch'] == '1')
    rows = []
    status_msg = ''
    if fetched:
        rows, eff_m, eff_y = HrmsPayrollModel.get_attendance_adjustment_rows(filters)
        filters['month'] = str(eff_m)
        filters['year'] = str(eff_y)
        if not rows:
            status_msg = 'Record Not Found!'
            fetched = False

    base_lk = HrmsPayrollModel.get_lookups()
    lookups = {
        'months': base_lk['months'],
        'years': base_lk['years'],
        'controlling_offices': base_lk['controlling_offices'],
        'designations': base_lk['designations'],
        'natures': base_lk['natures'],
        'fund_types': base_lk['fund_types'],
        'ddos': HrmsPayrollModel.get_ddos_by_controlling(filters['controlling_id']) if filters['controlling_id'] else [],
        'locations': HrmsPayrollModel.get_locations_by_office(filters['controlling_id'], filters['ddo_id']) if (filters['controlling_id'] or filters['ddo_id']) else [],
        'departments': HrmsPayrollModel.get_depts_by_ddo(filters['ddo_id']) if filters['ddo_id'] else [],
        'scheme_groups': HrmsPayrollModel.get_scheme_groups_by_fund(filters['fund_id']) if filters['fund_id'] else [],
        'scheme_codes': HrmsPayrollModel.get_scheme_codes(filters['fund_id'], filters['scheme_group_id']) if filters['scheme_group_id'] else [],
    }
    tabs, bc = _hrms_tabs('Attendance Adjustment')
    return render_template(
        'payroll/attendance_adjustment_live.html',
        heading='Attendance Adjustment',
        filters=filters,
        fetched=fetched,
        status_msg=status_msg,
        rows=rows,
        lookups=lookups,
        hrms_tabs=tabs,
        hrms_breadcrumb=bc,
    )


@payroll_bp.route('/electricity_unit_details', methods=['GET', 'POST'])
def electricity_unit_details():
    now = datetime.now()
    filter_keys = (
        'emp_code', 'manual_emp_code', 'emp_name', 'controlling_id', 'loc_id', 'ddo_id',
        'desig_id', 'dept_id', 'nature_id', 'fund_id', 'month', 'scheme_group_id',
        'year', 'scheme_code_id', 'fetch',
    )
    if request.method == 'POST':
        action = (request.form.get('action') or 'VIEW').strip().upper()
        if action == 'RESET':
            return redirect(url_for('payroll.electricity_unit_details'))
        args = {k: safe_str(request.form.get(k), 100) for k in filter_keys if k != 'fetch' and safe_str(request.form.get(k), 100)}
        if action == 'RETURN':
            return redirect(url_for('payroll.electricity_unit_details', **args))
        if action == 'SAVE':
            ok, msg = HrmsPayrollModel.save_electricity_units_bulk(
                request.form, request.form.get('month'), request.form.get('year')
            )
            flash(msg, 'success' if ok else 'danger')
            args['fetch'] = '1'
            return redirect(url_for('payroll.electricity_unit_details', **args))
        # VIEW — enforce 5 required live filters (Month, Year, Fund Type, Scheme Group, Scheme)
        if not (args.get('month') and args.get('year') and args.get('fund_id') and args.get('scheme_group_id') and args.get('scheme_code_id')):
            flash('Please select required fields: Month, Year, Fund Type, Scheme Group, and Scheme.', 'danger')
            return redirect(url_for('payroll.electricity_unit_details', **args))
        args['fetch'] = '1'
        return redirect(url_for('payroll.electricity_unit_details', **args))

    filters = {k: safe_str(request.args.get(k, ''), 100) for k in filter_keys}
    if not request.args:
        sel_loc = safe_str(session.get('selected_loc'), 25)
        if sel_loc:
            ctrl_row = DB.fetch_one("""
                SELECT TOP 1 D.fk_Controllid
                FROM DDO_Loc_Mapping M
                JOIN DDO_Mst D ON M.fk_ddoid = D.pk_ddoid
                WHERE M.fk_locid = ? AND ISNULL(D.fk_Controllid, '') <> ''
                ORDER BY M.pk_mapid
            """, [sel_loc])
            if ctrl_row and ctrl_row.get('fk_Controllid'):
                filters['controlling_id'] = safe_str(ctrl_row['fk_Controllid'], 25)
    if not filters['month']:
        filters['month'] = str(now.month)
    if not filters['year']:
        filters['year'] = str(now.year)

    fetched = (
        filters['fetch'] == '1'
        and bool(filters['fund_id']) and bool(filters['scheme_group_id']) and bool(filters['scheme_code_id'])
    )
    rows = []
    if fetched:
        rows, eff_m, eff_y = HrmsPayrollModel.get_electricity_unit_rows(filters)
        filters['month'] = str(eff_m)
        filters['year'] = str(eff_y)

    base_lk = HrmsPayrollModel.get_lookups()
    lookups = {
        'months': base_lk['months'],
        'years': base_lk['years'],
        'controlling_offices': base_lk['controlling_offices'],
        'designations': base_lk['designations'],
        'natures': base_lk['natures'],
        'fund_types': base_lk['fund_types'],
        'ddos': HrmsPayrollModel.get_ddos_by_controlling(filters['controlling_id']) if filters['controlling_id'] else [],
        'locations': HrmsPayrollModel.get_locations_by_office(filters['controlling_id'], filters['ddo_id']) if (filters['controlling_id'] or filters['ddo_id']) else [],
        'departments': HrmsPayrollModel.get_depts_by_ddo(filters['ddo_id']) if filters['ddo_id'] else [],
        'scheme_groups': HrmsPayrollModel.get_scheme_groups_by_fund(filters['fund_id']) if filters['fund_id'] else [],
        'scheme_codes': HrmsPayrollModel.get_scheme_codes(filters['fund_id'], filters['scheme_group_id']) if filters['scheme_group_id'] else [],
    }
    tabs, bc = _hrms_tabs('Electricity Unit Details')
    return render_template(
        'payroll/electricity_unit_details.html',
        heading='Electricity Unit Details',
        filters=filters,
        fetched=fetched,
        rows=rows,
        lookups=lookups,
        hrms_tabs=tabs,
        hrms_breadcrumb=bc,
    )


@payroll_bp.route('/api/loan_employees')
def api_loan_employees():
    q = safe_str(request.args.get('q'), 60)
    rows = HrmsPayrollModel.get_all_employees_for_loan(q=q, limit=500 if q else 6000)
    return jsonify(rows)


@payroll_bp.route('/api/loan_emp_context')
def api_loan_emp_context():
    emp_id = safe_str(request.args.get('emp_id'), 25)
    page = max(1, safe_int(request.args.get('page'), 1))
    emp = HrmsPayrollModel.get_loan_employee_context(emp_id)
    if not emp:
        return jsonify({'error': 'Employee not found'}), 404
    items, total = HrmsPayrollModel.get_employee_loans_paginated(emp_id, page=page, per_page=10)
    pagination, page_range = _paginate_meta(page, 10, total)
    return jsonify({
        'employee': emp,
        'items': items,
        'pagination': pagination,
        'page_range': list(page_range),
        'today_dmy': datetime.now().strftime('%d/%m/%Y'),
    })


@payroll_bp.route('/api/loan_detail/<pk_lid>')
def api_loan_detail(pk_lid):
    detail = HrmsPayrollModel.get_loan_detail(pk_lid)
    if not detail:
        return jsonify({'error': 'Loan not found'}), 404
    return jsonify(detail)


@payroll_bp.route('/loan_advance_transaction', methods=['GET', 'POST'])
def loan_advance_transaction():
    if request.method == 'POST':
        action = (request.form.get('action') or 'SAVE').strip().upper()
        if action == 'RESET':
            return redirect(url_for('payroll.loan_advance_transaction'))
        redir_emp = safe_str(request.form.get('emp_id') or request.form.get('filter_emp_id'), 25)
        redir_page = max(1, safe_int(request.form.get('page') or request.args.get('page'), 1))
        if action == 'DELETE':
            ok, msg = HrmsPayrollModel.delete_loan_transaction(request.form.get('id'))
            flash(msg, 'success' if ok else 'danger')
        else:
            ok, msg = HrmsPayrollModel.save_loan_transaction(request.form, session.get('user_id'))
            flash(msg, 'success' if ok else 'danger')
        rargs = {}
        if redir_emp:
            rargs['emp_id'] = redir_emp
            rargs['page'] = redir_page
        return redirect(url_for('payroll.loan_advance_transaction', **rargs))

    emp_id = safe_str(request.args.get('emp_id'), 25)
    emp_search = safe_str(request.args.get('q'), 60)
    page = max(1, safe_int(request.args.get('page'), 1))
    emp_ctx = HrmsPayrollModel.get_loan_employee_context(emp_id) if emp_id else None
    items, total = HrmsPayrollModel.get_employee_loans_paginated(emp_id, page=page, per_page=10) if emp_ctx else ([], 0)
    pagination, page_range = _paginate_meta(page, 10, total)

    lk = HrmsPayrollModel.get_lookups()
    loan_heads = HrmsPayrollModel.get_loan_heads_primary()
    employees = HrmsPayrollModel.get_all_employees_for_loan(q=emp_search)
    tabs, bc = _hrms_tabs('Loan/Advance Transaction')
    return render_template(
        'payroll/loan_advance_transaction.html',
        heading='Employee Loan/Advance Transaction',
        emp_id=emp_id,
        emp_search=emp_search,
        emp_ctx=emp_ctx,
        items=items,
        pagination=pagination,
        page_range=page_range,
        today_dmy=datetime.now().strftime('%d/%m/%Y'),
        lookups={
            'loan_heads': loan_heads,
            'loan_natures': lk['loan_natures'],
            'cities': lk['cities'],
            'banks': lk['banks'],
        },
        employees=employees,
        hrms_tabs=tabs,
        hrms_breadcrumb=bc,
    )


@payroll_bp.route('/api/recovery_emp_search')
def api_recovery_emp_search():
    filters = {k: safe_str(request.args.get(k), 50) for k in (
        'emp_code', 'manual_emp_code', 'emp_name', 'ddo_id', 'loc_id',
        'dept_id', 'desig_id', 'nature_id', 'city_id', 'status',
    )}
    page = max(1, safe_int(request.args.get('page'), 1))
    rows, total = HrmsPayrollModel.search_recovery_employees(filters, page=page, per_page=5)
    pagination, page_range = _paginate_meta(page, 5, total)
    return jsonify({
        'rows': rows,
        'total': total,
        'pagination': pagination,
        'page_range': list(page_range),
    })


@payroll_bp.route('/api/recovery_emp_context')
def api_recovery_emp_context():
    emp_id = safe_str(request.args.get('emp_id'), 25)
    page = max(1, safe_int(request.args.get('page'), 1))
    emp = HrmsPayrollModel.get_recovery_emp_context(emp_id)
    if not emp:
        return jsonify({'error': 'Employee not found'}), 404
    items, total = HrmsPayrollModel.get_emp_recoveries_paginated(emp_id, page=page, per_page=10)
    pagination, page_range = _paginate_meta(page, 10, total)
    return jsonify({
        'employee': emp,
        'items': items,
        'pagination': pagination,
        'page_range': list(page_range),
    })


@payroll_bp.route('/api/recovery_loan_heads')
def api_recovery_loan_heads():
    lid = safe_str(request.args.get('loan_id'), 25)
    info = HrmsPayrollModel.get_recovery_loan_heads(lid)
    if not info:
        return jsonify({'error': 'Loan not found'}), 404
    return jsonify(info)


@payroll_bp.route('/api/recovery_head_summary')
def api_recovery_head_summary():
    lid = safe_str(request.args.get('loan_id'), 25)
    hid = safe_int(request.args.get('head_id'), 0)
    summ = HrmsPayrollModel.get_recovery_head_summary(lid, hid)
    if not summ:
        return jsonify({'error': 'Loan head detail not found'}), 404
    return jsonify(summ)


@payroll_bp.route('/api/recovery_detail/<int:rec_id>')
def api_recovery_detail(rec_id):
    det = HrmsPayrollModel.get_recovery_detail(rec_id)
    if not det:
        return jsonify({'error': 'Recovery not found'}), 404
    return jsonify(det)


@payroll_bp.route('/loan_advance_recovery', methods=['GET', 'POST'])
def loan_advance_recovery():
    if request.method == 'POST':
        action = (request.form.get('action') or 'SAVE').strip().upper()
        if action == 'RESET':
            return redirect(url_for('payroll.loan_advance_recovery'))
        redir_emp = safe_str(request.form.get('emp_id') or request.form.get('filter_emp_id'), 25)
        redir_ddo = safe_str(request.form.get('ddo_id') or request.form.get('filter_ddo_id'), 25)
        redir_page = max(1, safe_int(request.form.get('page') or request.args.get('page'), 1))
        if action == 'DELETE':
            ok, msg = HrmsPayrollModel.delete_loan_recovery(request.form.get('id'), session.get('user_id'))
            flash(msg, 'success' if ok else 'danger')
        else:
            ok, msg = HrmsPayrollModel.save_loan_recovery(request.form, session.get('user_id'))
            flash(msg, 'success' if ok else 'danger')
        rargs = {}
        if redir_emp:
            rargs['emp_id'] = redir_emp
            rargs['page'] = redir_page
        if redir_ddo:
            rargs['ddo_id'] = redir_ddo
        return redirect(url_for('payroll.loan_advance_recovery', **rargs))

    emp_id = safe_str(request.args.get('emp_id'), 25)
    ddo_id = safe_str(request.args.get('ddo_id'), 25)
    sel_loc = safe_str(session.get('selected_loc'), 25)
    default_loc_ddo = ''
    if sel_loc:
        default_loc_ddo = safe_str(
            DB.fetch_scalar("SELECT TOP 1 fk_ddoid FROM DDO_Loc_Mapping WHERE fk_locid = ? ORDER BY pk_mapid", [sel_loc]) or '',
            25,
        )
    if not ddo_id and default_loc_ddo:
        ddo_id = default_loc_ddo
    page = max(1, safe_int(request.args.get('page'), 1))
    emp_ctx = HrmsPayrollModel.get_recovery_emp_context(emp_id) if emp_id else None
    if emp_ctx and not ddo_id:
        ddo_id = emp_ctx.get('ddo_id') or ''
    locked_ddo = bool(default_loc_ddo and not is_portal_admin(session.get('user_id')))
    items, total = HrmsPayrollModel.get_emp_recoveries_paginated(emp_id, page=page, per_page=10) if emp_ctx else ([], 0)
    pagination, page_range = _paginate_meta(page, 10, total)

    lk = HrmsPayrollModel.get_lookups()
    ddo_list = [
        {
            'id': d['id'],
            'name': f"[ {d['Code']} ] {d['name']}" if d.get('Code') else d['name'],
        }
        for d in lk['ddos']
    ]
    depts_for_ddo = HrmsPayrollModel.get_depts_by_ddo(ddo_id) if ddo_id else []
    locs_for_ddo = HrmsPayrollModel.get_locations_by_office('', ddo_id) if ddo_id else lk['locations']

    tabs, bc = _hrms_tabs('Loan/Advance Recovery')
    return render_template(
        'payroll/loan_advance_recovery.html',
        heading='Employee Loan/Advance Recovery',
        emp_id=emp_id,
        ddo_id=ddo_id,
        locked_ddo=locked_ddo,
        emp_ctx=emp_ctx,
        items=items,
        pagination=pagination,
        page_range=page_range,
        lookups={
            'ddos': ddo_list,
            'months': lk['months'],
            'years': lk['years'],
            'locations': locs_for_ddo,
            'departments': depts_for_ddo,
            'designations': lk['designations'],
            'natures': lk['natures'],
            'cities': lk['cities'],
        },
        hrms_tabs=tabs,
        hrms_breadcrumb=bc,
    )


@payroll_bp.route('/api/ins_emp_context')
def api_ins_emp_context():
    emp_id = safe_str(request.args.get('emp_id'), 25)
    page = max(1, safe_int(request.args.get('page'), 1))
    emp = HrmsPayrollModel.get_insurance_emp_context(emp_id)
    if not emp:
        return jsonify({'error': 'Employee not found'}), 404
    items, total = HrmsPayrollModel.get_employee_insurances_paginated(emp_id, page=page, per_page=10)
    pagination, page_range = _paginate_meta(page, 10, total)
    return jsonify({
        'employee': emp,
        'items': items,
        'pagination': pagination,
        'page_range': list(page_range),
    })


@payroll_bp.route('/api/ins_detail/<pk_insid>')
def api_ins_detail(pk_insid):
    det = HrmsPayrollModel.get_insurance_detail(pk_insid)
    if not det:
        return jsonify({'error': 'Insurance record not found'}), 404
    return jsonify(det)


@payroll_bp.route('/insurance_transaction', methods=['GET', 'POST'])
def insurance_transaction():
    if request.method == 'POST':
        action = (request.form.get('action') or 'SAVE').strip().upper()
        if action == 'RESET':
            return redirect(url_for('payroll.insurance_transaction'))
        redir_emp = safe_str(request.form.get('emp_id') or request.form.get('filter_emp_id'), 25)
        redir_page = max(1, safe_int(request.form.get('page') or request.args.get('page'), 1))
        if action == 'DELETE':
            ok, msg = HrmsPayrollModel.delete_insurance(request.form.get('id'))
            flash(msg, 'success' if ok else 'danger')
        else:
            ok, msg = HrmsPayrollModel.save_insurance(request.form, session.get('user_id'))
            flash(msg, 'success' if ok else 'danger')
        rargs = {}
        if redir_emp:
            rargs['emp_id'] = redir_emp
            rargs['page'] = redir_page
        return redirect(url_for('payroll.insurance_transaction', **rargs))

    emp_id = safe_str(request.args.get('emp_id'), 25)
    emp_search = safe_str(request.args.get('q'), 60)
    page = max(1, safe_int(request.args.get('page'), 1))
    emp_ctx = HrmsPayrollModel.get_insurance_emp_context(emp_id) if emp_id else None
    items, total = HrmsPayrollModel.get_employee_insurances_paginated(emp_id, page=page, per_page=10) if emp_ctx else ([], 0)
    pagination, page_range = _paginate_meta(page, 10, total)

    employees = HrmsPayrollModel.get_all_employees_for_loan(q=emp_search)
    ins_heads = HrmsPayrollModel.get_insurance_heads()
    today_dmy = datetime.now().strftime('%d/%m/%Y')
    tabs, bc = _hrms_tabs('Insurance Transaction')
    return render_template(
        'payroll/insurance_transaction.html',
        heading='Insurance Transaction',
        emp_id=emp_id,
        emp_search=emp_search,
        emp_ctx=emp_ctx,
        items=items,
        pagination=pagination,
        page_range=page_range,
        today_dmy=today_dmy,
        ins_heads=ins_heads,
        employees=employees,
        hrms_tabs=tabs,
        hrms_breadcrumb=bc,
    )


@payroll_bp.route('/api/quarter_trn_quarters')
def api_quarter_trn_quarters():
    rows = HrmsPayrollModel.get_vacant_quarters_by_city_cat(
        request.args.get('city_id', ''),
        request.args.get('cat_id', ''),
        include_qid=request.args.get('include_qid', ''),
    )
    return jsonify(rows)


@payroll_bp.route('/api/quarter_trn_emp_context')
def api_quarter_trn_emp_context():
    emp_id = safe_str(request.args.get('emp_id'), 25)
    page = max(1, safe_int(request.args.get('page'), 1))
    emp = HrmsPayrollModel.get_quarter_trn_emp_context(emp_id)
    if not emp:
        return jsonify({'error': 'Employee not found'}), 404
    items, total = HrmsPayrollModel.get_emp_quarter_trns_paginated(emp_id, page=page, per_page=10)
    pagination, page_range = _paginate_meta(page, 10, total)
    return jsonify({
        'employee': emp,
        'items': items,
        'pagination': pagination,
        'page_range': list(page_range),
    })


@payroll_bp.route('/api/quarter_trn_detail/<pk_trnid>')
def api_quarter_trn_detail(pk_trnid):
    det = HrmsPayrollModel.get_quarter_trn_detail(pk_trnid)
    if not det:
        return jsonify({'error': 'Quarter transaction not found'}), 404
    return jsonify(det)


@payroll_bp.route('/quarter_transaction', methods=['GET', 'POST'])
def quarter_transaction():
    if request.method == 'POST':
        action = (request.form.get('action') or 'SAVE').strip().upper()
        if action == 'RESET':
            return redirect(url_for('payroll.quarter_transaction'))
        redir_emp = safe_str(request.form.get('emp_id') or request.form.get('filter_emp_id'), 25)
        redir_ddo = safe_str(request.form.get('ddo_id') or request.form.get('filter_ddo_id'), 25)
        redir_page = max(1, safe_int(request.form.get('page') or request.args.get('page'), 1))
        if action == 'DELETE':
            ok, msg = HrmsPayrollModel.delete_quarter_transaction(request.form.get('id'))
            flash(msg, 'success' if ok else 'danger')
        else:
            ok, msg = HrmsPayrollModel.save_quarter_transaction(request.form, session.get('user_id'))
            flash(msg, 'success' if ok else 'danger')
        rargs = {}
        if redir_emp:
            rargs['emp_id'] = redir_emp
            rargs['page'] = redir_page
        if redir_ddo:
            rargs['ddo_id'] = redir_ddo
        return redirect(url_for('payroll.quarter_transaction', **rargs))

    emp_id = safe_str(request.args.get('emp_id'), 25)
    ddo_id = safe_str(request.args.get('ddo_id'), 25)
    page = max(1, safe_int(request.args.get('page'), 1))
    emp_ctx = HrmsPayrollModel.get_quarter_trn_emp_context(emp_id) if emp_id else None
    if emp_ctx and not ddo_id:
        ddo_id = emp_ctx.get('ddo_id') or ''
    if not ddo_id:
        sel_loc = safe_str(session.get('selected_loc'), 25)
        if sel_loc:
            ddo_id = safe_str(
                DB.fetch_scalar("SELECT TOP 1 fk_ddoid FROM DDO_Loc_Mapping WHERE fk_locid = ? ORDER BY pk_mapid", [sel_loc]) or '',
                25,
            )
    ddo_locked = bool(ddo_id) and not is_portal_admin()
    items, total = HrmsPayrollModel.get_emp_quarter_trns_paginated(emp_id, page=page, per_page=10) if emp_ctx else ([], 0)
    pagination, page_range = _paginate_meta(page, 10, total)

    lk = HrmsPayrollModel.get_lookups()
    ddo_list = [
        {'id': d['id'], 'name': f"[ {d['Code']} ] {d['name']}" if d.get('Code') else d['name']}
        for d in lk['ddos']
    ]
    tabs, bc = _hrms_tabs('Quarter Transaction')
    return render_template(
        'payroll/quarter_transaction_live.html',
        heading='Quarter Transaction',
        emp_id=emp_id,
        ddo_id=ddo_id,
        ddo_locked=ddo_locked,
        emp_ctx=emp_ctx,
        items=items,
        pagination=pagination,
        page_range=page_range,
        lookups={
            'ddos': ddo_list,
            'cities': lk['cities'],
            'quarter_cats': lk['quarter_cats'],
            'designations': lk['designations'],
        },
        hrms_tabs=tabs,
        hrms_breadcrumb=bc,
    )


@payroll_bp.route('/api/nominee_emp_context')
def api_nominee_emp_context():
    emp, nominees = HrmsPayrollModel.get_salary_nominee_emp_context(
        emp_id=request.args.get('emp_id', ''), code=request.args.get('code', '')
    )
    if not emp:
        return jsonify({'found': False, 'error': 'Employee not found'}), 404
    return jsonify({'found': True, 'employee': emp, 'nominees': nominees})


@payroll_bp.route('/salary_nominee_details', methods=['GET', 'POST'])
def salary_nominee_details():
    if request.method == 'POST':
        action = safe_str(request.form.get('action', 'SAVE'), 20).upper()
        emp_id = safe_str(request.form.get('emp_id', ''), 25)
        if action == 'RESET':
            return redirect(url_for('payroll.salary_nominee_details'))
        if action == 'DELETE':
            ok, msg = HrmsPayrollModel.delete_salary_nominee(request.form.get('id'))
            flash(msg, 'success' if ok else 'danger')
        else:
            ok, msg = HrmsPayrollModel.save_salary_nominee(request.form)
            flash(msg, 'success' if ok else 'danger')
        return redirect(url_for('payroll.salary_nominee_details', emp_id=emp_id) if emp_id else url_for('payroll.salary_nominee_details'))

    emp_id = safe_str(request.args.get('emp_id', ''), 25)
    edit_id = safe_int(request.args.get('edit_id'), 0)
    edit_row = HrmsPayrollModel.get_salary_nominee_by_id(edit_id) if edit_id else None
    if edit_row and not emp_id:
        emp_id = edit_row['fk_empid']
    emp_ctx, nominees = HrmsPayrollModel.get_salary_nominee_emp_context(emp_id=emp_id) if emp_id else (None, [])

    tabs, bc = _hrms_tabs('Salary Nominee Details')
    return render_template(
        'payroll/salary_nominee_details_live.html',
        heading='Employee Salary Nominee Details',
        emp_id=emp_id,
        emp_ctx=emp_ctx,
        edit_row=edit_row,
        nominees=nominees,
        lookups=HrmsPayrollModel.get_salary_nominee_lookups(),
        hrms_tabs=tabs,
        hrms_breadcrumb=bc,
    )


def _render_it_page(caption, is_manual=False):
    now = datetime.now()
    filters = {'month': request.values.get('month', str(now.month)), 'year': request.values.get('year', str(now.year)), 'emp_code': request.values.get('emp_code', '')}
    if request.method == 'POST':
        ok, msg = HrmsPayrollModel.save_it_detail(request.form)
        flash(msg, 'success' if ok else 'danger')
        return redirect(request.path + f"?month={filters['month']}&year={filters['year']}")
    tabs, bc = _hrms_tabs(caption)
    return render_template('payroll/transactions_crud.html', mode='income_tax', heading=caption,
                           filters=filters, items=HrmsPayrollModel.get_it_details(filters),
                           lookups=HrmsPayrollModel.get_lookups(), employees=HrmsPayrollModel.search_employees_mini(),
                           hrms_tabs=tabs, hrms_breadcrumb=bc)


@payroll_bp.route('/income_tax_process', methods=['GET', 'POST'])
def income_tax_process():
    now = datetime.now()
    filter_keys = (
        'emp_code', 'manual_emp_code', 'emp_name', 'ddo_id', 'loc_id', 'dept_id',
        'desig_id', 'nature_id', 'city_id', 'primary_sort', 'secondary_sort',
        'month', 'year', 'fetch',
    )
    if request.method == 'POST':
        action = (request.form.get('action') or 'VIEW').strip().upper()
        if action == 'RESET':
            return redirect(url_for('payroll.income_tax_process'))
        args = {k: safe_str(request.form.get(k), 100) for k in filter_keys if k != 'fetch' and safe_str(request.form.get(k), 100)}
        if action == 'PROCESS':
            cnt, msg = HrmsPayrollModel.process_income_tax(
                request.form.getlist('sal_ids'), request.form.get('month'), request.form.get('year')
            )
            flash(msg, 'success' if cnt > 0 else 'danger')
            args['fetch'] = '1'
            return redirect(url_for('payroll.income_tax_process', **args))
        if action == 'UNPROCESS':
            cnt, msg = HrmsPayrollModel.unprocess_income_tax(
                request.form.getlist('sal_ids'), request.form.get('month'), request.form.get('year')
            )
            flash(msg, 'success' if cnt > 0 else 'danger')
            args['fetch'] = '1'
            return redirect(url_for('payroll.income_tax_process', **args))
        if not (args.get('ddo_id') and args.get('month') and args.get('year')):
            flash('Please select DDO, Month, and Year.', 'danger')
            return redirect(url_for('payroll.income_tax_process', **args))
        args['fetch'] = '1'
        return redirect(url_for('payroll.income_tax_process', **args))

    filters = {k: safe_str(request.args.get(k, ''), 100) for k in filter_keys}
    if not request.args:
        sel_loc = safe_str(session.get('selected_loc'), 25)
        if sel_loc:
            loc_ddo = safe_str(
                DB.fetch_scalar("SELECT TOP 1 fk_ddoid FROM DDO_Loc_Mapping WHERE fk_locid = ? ORDER BY pk_mapid", [sel_loc]) or '',
                25,
            )
            if loc_ddo:
                filters['ddo_id'] = loc_ddo
    if not filters['month']:
        filters['month'] = str(now.month)
    if not filters['year']:
        filters['year'] = str(now.year)
    if not filters['primary_sort']:
        filters['primary_sort'] = 'fk_locid'
    if not filters['secondary_sort']:
        filters['secondary_sort'] = 'empcode'

    fetched = (filters['fetch'] == '1' and bool(filters['ddo_id']))
    processed, challan_sub = [], []
    if fetched:
        processed, challan_sub, eff_m, eff_y = HrmsPayrollModel.get_it_process_buckets(filters)
        filters['month'] = str(eff_m)
        filters['year'] = str(eff_y)

    lk = HrmsPayrollModel.get_lookups()
    ddo_list = [
        {'id': d['id'], 'name': f"[ {d['Code']} ] {d['name']}" if d.get('Code') else d['name']}
        for d in lk['ddos']
    ]
    lookups = {
        'ddos': ddo_list,
        'locations': HrmsPayrollModel.get_locations_by_office('', filters['ddo_id']) if filters['ddo_id'] else [],
        'departments': HrmsPayrollModel.get_depts_by_ddo(filters['ddo_id']) if filters['ddo_id'] else [],
        'designations': lk['designations'],
        'natures': lk['natures'],
        'cities': lk['cities'],
        'months': lk['months'],
        'years': lk['years'],
    }
    tabs, bc = _hrms_tabs('Income Tax Process')
    return render_template(
        'payroll/income_tax_process_live.html',
        heading='Income Tax Process',
        filters=filters,
        fetched=fetched,
        processed=processed,
        challan_sub=challan_sub,
        lookups=lookups,
        hrms_tabs=tabs,
        hrms_breadcrumb=bc,
    )


@payroll_bp.route('/manual_income_tax', methods=['GET', 'POST'])
def manual_income_tax():
    now = datetime.now()
    filter_keys = (
        'emp_code', 'manual_emp_code', 'emp_name', 'controlling_id', 'loc_id', 'ddo_id',
        'desig_id', 'dept_id', 'nature_id', 'fund_id', 'month', 'scheme_group_id',
        'year', 'scheme_code_id', 'fetch',
    )
    if request.method == 'POST':
        action = (request.form.get('action') or 'VIEW').strip().upper()
        if action == 'RESET':
            return redirect(url_for('payroll.manual_income_tax'))
        args = {k: safe_str(request.form.get(k), 100) for k in filter_keys if k != 'fetch' and safe_str(request.form.get(k), 100)}
        if action == 'RETURN':
            return redirect(url_for('payroll.manual_income_tax', **args))
        if action == 'SAVE':
            ok, msg = HrmsPayrollModel.save_manual_it_bulk(
                request.form, request.form.get('month'), request.form.get('year')
            )
            flash(msg, 'success' if ok else 'danger')
            args['fetch'] = '1'
            return redirect(url_for('payroll.manual_income_tax', **args))
        if not (args.get('month') and args.get('year') and args.get('fund_id') and args.get('scheme_group_id') and args.get('scheme_code_id')):
            flash('Please select required fields: Month, Year, Fund Type, Scheme Group, and Scheme.', 'danger')
            return redirect(url_for('payroll.manual_income_tax', **args))
        args['fetch'] = '1'
        return redirect(url_for('payroll.manual_income_tax', **args))

    filters = {k: safe_str(request.args.get(k, ''), 100) for k in filter_keys}
    if not request.args:
        sel_loc = safe_str(session.get('selected_loc'), 25)
        if sel_loc:
            ctrl_row = DB.fetch_one("""
                SELECT TOP 1 D.fk_Controllid
                FROM DDO_Loc_Mapping M
                JOIN DDO_Mst D ON M.fk_ddoid = D.pk_ddoid
                WHERE M.fk_locid = ? AND ISNULL(D.fk_Controllid, '') <> ''
                ORDER BY M.pk_mapid
            """, [sel_loc])
            if ctrl_row and ctrl_row.get('fk_Controllid'):
                filters['controlling_id'] = safe_str(ctrl_row['fk_Controllid'], 25)
    if not filters['month']:
        filters['month'] = str(now.month)
    if not filters['year']:
        filters['year'] = str(now.year)

    fetched = (
        filters['fetch'] == '1'
        and bool(filters['fund_id']) and bool(filters['scheme_group_id']) and bool(filters['scheme_code_id'])
    )
    rows = []
    if fetched:
        rows, eff_m, eff_y = HrmsPayrollModel.get_manual_it_rows(filters)
        filters['month'] = str(eff_m)
        filters['year'] = str(eff_y)

    base_lk = HrmsPayrollModel.get_lookups()
    lookups = {
        'months': base_lk['months'],
        'years': base_lk['years'],
        'controlling_offices': base_lk['controlling_offices'],
        'designations': base_lk['designations'],
        'natures': base_lk['natures'],
        'fund_types': base_lk['fund_types'],
        'ddos': HrmsPayrollModel.get_ddos_by_controlling(filters['controlling_id']) if filters['controlling_id'] else [],
        'locations': HrmsPayrollModel.get_locations_by_office(filters['controlling_id'], filters['ddo_id']) if (filters['controlling_id'] or filters['ddo_id']) else [],
        'departments': HrmsPayrollModel.get_depts_by_ddo(filters['ddo_id']) if filters['ddo_id'] else [],
        'scheme_groups': HrmsPayrollModel.get_scheme_groups_by_fund(filters['fund_id']) if filters['fund_id'] else [],
        'scheme_codes': HrmsPayrollModel.get_scheme_codes(filters['fund_id'], filters['scheme_group_id']) if filters['scheme_group_id'] else [],
    }
    tabs, bc = _hrms_tabs('Manual/Adjustment Income Tax')
    return render_template(
        'payroll/manual_income_tax_live.html',
        heading='Manual/Adjustment Income Tax',
        filters=filters,
        fetched=fetched,
        rows=rows,
        lookups=lookups,
        hrms_tabs=tabs,
        hrms_breadcrumb=bc,
    )


def _render_salary_process(caption, mode, stopped_only=False):
    filters = {k: request.values.get(k, '') for k in ('month', 'year', 'ddo_id', 'dept_id', 'fund_id', 'emp_code', 'fetch')}
    if request.method == 'POST':
        flash(f'{caption} action recorded for Month {filters.get("month") or "Latest"}/{filters.get("year") or "Latest"}.', 'success')
        filters['fetch'] = '1'
    rows, eff_m, eff_y = HrmsPayrollModel.get_salary_process_rows(filters, stopped_only=stopped_only)
    filters['month'] = str(eff_m or '')
    filters['year'] = str(eff_y or '')
    tabs, bc = _hrms_tabs(caption)
    return render_template('payroll/salary_process.html', mode=mode, heading=caption,
                           filters=filters, rows=rows, lookups=HrmsPayrollModel.get_lookups(),
                           hrms_tabs=tabs, hrms_breadcrumb=bc)


def _render_auto_salary_live(caption, schemewise=False):
    now = datetime.now()
    filter_keys = (
        'emp_code', 'manual_emp_code', 'emp_name', 'controlling_id', 'loc_id', 'ddo_id',
        'desig_id', 'dept_id', 'nature_id', 'fund_id', 'month', 'scheme_group_id',
        'year', 'scheme_code_id', 'salary_no', 'salary_type', 'fetch'
    )
    filters = {k: safe_str(request.values.get(k, ''), 100) for k in filter_keys}
    if not filters['month']:
        filters['month'] = str(now.month)
    if not filters['year']:
        filters['year'] = str(now.year)
    if not filters['salary_no']:
        filters['salary_no'] = '1'
    if filters['salary_type'] not in ('R', 'S'):
        filters['salary_type'] = 'R'

    if request.method == 'POST':
        action = (request.form.get('action') or 'VIEW').upper()
        if action == 'PROCESS':
            cnt, skipped, msg = HrmsPayrollModel.process_auto_salary(
                request.form.getlist('emp_ids'),
                filters['month'], filters['year'],
                1 if schemewise else filters['salary_no'],
                filters['salary_type'],
                session.get('user_id'),
                schemewise=schemewise,
            )
            flash(msg, 'success' if cnt > 0 else 'danger')
        elif action == 'UNPROCESS':
            cnt, locked_cnt, msg = HrmsPayrollModel.unprocess_auto_salary(
                request.form.getlist('sal_ids')
            )
            flash(msg, 'success' if cnt > 0 else 'danger')
        filters['fetch'] = '1'

    should_fetch = (filters['fetch'] == '1')
    not_processed, processed, locked = [], [], []
    status_msg = ''
    if should_fetch:
        not_processed, processed, locked, eff_m, eff_y = HrmsPayrollModel.get_auto_salary_buckets(
            filters, schemewise=schemewise
        )
        filters['month'] = str(eff_m)
        filters['year'] = str(eff_y)
        if not not_processed and not processed and not locked:
            status_msg = 'Record Not Found!'
            should_fetch = False

    base_lk = HrmsPayrollModel.get_lookups()
    lookups = {
        'months': base_lk['months'],
        'years': base_lk['years'],
        'controlling_offices': base_lk['controlling_offices'],
        'designations': base_lk['designations'],
        'natures': base_lk['natures'],
        'fund_types': base_lk['fund_types'],
        'ddos': HrmsPayrollModel.get_ddos_by_controlling(filters['controlling_id']) if filters['controlling_id'] else [],
        'locations': HrmsPayrollModel.get_locations_by_office(filters['controlling_id'], filters['ddo_id']) if (filters['controlling_id'] or filters['ddo_id']) else [],
        'departments': HrmsPayrollModel.get_depts_by_ddo(filters['ddo_id']) if filters['ddo_id'] else [],
        'scheme_groups': HrmsPayrollModel.get_scheme_groups_by_fund(filters['fund_id']) if filters['fund_id'] else [],
        'scheme_codes': HrmsPayrollModel.get_scheme_codes(filters['fund_id'], filters['scheme_group_id']) if (filters['fund_id'] or filters['scheme_group_id']) else [],
    }
    tabs, bc = _hrms_tabs(caption)
    return render_template(
        'payroll/auto_salary_process_live.html',
        heading='Auto Salary Process Schemewise' if schemewise else 'Auto Salary Process',
        schemewise=schemewise,
        filters=filters,
        fetched=should_fetch,
        status_msg=status_msg,
        not_processed=not_processed,
        processed=processed,
        locked=locked,
        lookups=lookups,
        hrms_tabs=tabs,
        hrms_breadcrumb=bc,
    )


@payroll_bp.route('/auto_salary_process', methods=['GET', 'POST'])
def auto_salary_process():
    return _render_auto_salary_live('Auto Salary Process', schemewise=False)


@payroll_bp.route('/auto_salary_process_schemewise', methods=['GET', 'POST'])
def auto_salary_process_schemewise():
    return _render_auto_salary_live('Auto Salary Process SchemeWise', schemewise=True)


@payroll_bp.route('/pay_stopped_salary', methods=['GET', 'POST'])
def pay_stopped_salary():
    now = datetime.now()
    filter_keys = (
        'emp_code', 'manual_emp_code', 'emp_name', 'ddo_id', 'loc_id', 'dept_id',
        'desig_id', 'nature_id', 'city_id', 'fund_id', 'scheme_id',
        'sal_month', 'sal_year', 'pay_month', 'pay_year', 'sort_by',
    )
    action = safe_str(request.form.get('action', ''), 20).upper() if request.method == 'POST' else ''

    if action == 'RESET':
        return redirect(url_for('payroll.pay_stopped_salary'))

    filters = {k: safe_str(request.values.get(k, ''), 120) for k in filter_keys}
    if request.method == 'GET' and not any(request.args.values()):
        filters['pay_month'] = str(now.month)
        filters['pay_year'] = str(now.year)
        filters['sort_by'] = 'manualempcode'
        sel_loc = safe_str(session.get('selected_loc'), 25)
        if sel_loc:
            loc_ddo = safe_str(
                DB.fetch_scalar("SELECT TOP 1 fk_ddoid FROM DDO_Loc_Mapping WHERE fk_locid = ? ORDER BY pk_mapid", [sel_loc]) or '',
                25,
            )
            if loc_ddo:
                filters['ddo_id'] = loc_ddo
    else:
        if not filters['pay_month']:
            filters['pay_month'] = str(now.month)
        if not filters['pay_year']:
            filters['pay_year'] = str(now.year)
        if not filters['sort_by']:
            filters['sort_by'] = 'manualempcode'

    fetched = False
    not_paid = []
    paid = []
    msg = ''

    if request.method == 'POST':
        if action == 'PROCESS':
            sal_ids = request.form.getlist('not_paid_ids')
            ok, res_msg = HrmsPayrollModel.process_pay_stopped_salary(
                sal_ids, filters['pay_month'], filters['pay_year'], session.get('user_id')
            )
            flash(res_msg, 'success' if ok else 'danger')
            fetched = True
        elif action == 'UNPROCESS':
            sal_ids = request.form.getlist('paid_ids')
            ok, res_msg = HrmsPayrollModel.unprocess_pay_stopped_salary(sal_ids, session.get('user_id'))
            flash(res_msg, 'success' if ok else 'danger')
            fetched = True
        elif action == 'VIEW':
            if not filters['ddo_id']:
                flash('Please select DDO!', 'danger')
            elif not filters['sal_month']:
                flash('Please select Salary Month!', 'danger')
            elif not filters['sal_year']:
                flash('Please select Salary Year!', 'danger')
            elif not filters['pay_month']:
                flash('Please select Pay Month!', 'danger')
            elif not filters['pay_year']:
                flash('Please select Pay Year!', 'danger')
            else:
                fetched = True

        if fetched:
            not_paid, paid = HrmsPayrollModel.get_pay_stopped_salary_buckets(filters)
            if action == 'VIEW' and not not_paid and not paid:
                msg = 'Record Not Found!'
                fetched = False

    lookups = HrmsPayrollModel.get_pay_stopped_salary_lookups(
        ddo_id=filters['ddo_id'], fund_id=filters['fund_id']
    )
    scheme_desc = ''
    if filters['scheme_id']:
        for sc in lookups['schemes']:
            if str(sc['id']) == str(filters['scheme_id']):
                scheme_desc = sc.get('description') or ''
                break

    tabs, bc = _hrms_tabs('Pay Stopped Salary')
    return render_template(
        'payroll/pay_stopped_salary_live.html',
        heading='Pay Stopped Salary',
        filters=filters,
        lookups=lookups,
        scheme_desc=scheme_desc,
        fetched=fetched,
        not_paid=not_paid,
        paid=paid,
        status_msg=msg,
        hrms_tabs=tabs,
        hrms_breadcrumb=bc,
    )


@payroll_bp.route('/salary_bill_creation', methods=['GET', 'POST'])
def salary_bill_creation():
    now = datetime.now()
    filter_keys = (
        'controlling_id', 'fund_id', 'ddo_id', 'scheme_group_id', 'month', 'scheme_code_id',
        'year', 'bill_type', 'budget_ddo_id', 'budget_fund_id', 'sub_dept_id', 'budget_anc_id',
        'sort_by', 'auditor_type', 'auditor_id', 'fetch'
    )
    filters = {k: safe_str(request.values.get(k, ''), 100) for k in filter_keys}
    if request.method == 'GET' and not request.args:
        sel_loc = safe_str(session.get('selected_loc'), 25)
        if sel_loc:
            ctrl_row = DB.fetch_one("""
                SELECT TOP 1 D.fk_Controllid
                FROM DDO_Loc_Mapping M
                JOIN DDO_Mst D ON M.fk_ddoid = D.pk_ddoid
                WHERE M.fk_locid = ? AND ISNULL(D.fk_Controllid, '') <> ''
                ORDER BY M.pk_mapid
            """, [sel_loc])
            if ctrl_row and ctrl_row.get('fk_Controllid'):
                filters['controlling_id'] = safe_str(ctrl_row['fk_Controllid'], 25)
    if not filters['month']:
        filters['month'] = str(now.month)
    if not filters['year']:
        filters['year'] = str(now.year)
    if filters['bill_type'] not in ('R', 'S'):
        filters['bill_type'] = 'R'
    if not filters['sort_by']:
        filters['sort_by'] = 'manualempcode'
    if filters['auditor_type'] not in ('I', 'E'):
        filters['auditor_type'] = 'I'

    if request.method == 'POST':
        action = (request.form.get('action') or 'VIEW').upper()
        if action == 'CREATE_BILL':
            ok, new_bid, msg = HrmsPayrollModel.create_salary_bill(
                request.form.getlist('sal_ids'), filters, session.get('user_id')
            )
            flash(msg, 'success' if ok else 'danger')
        elif action == 'DELETE_BILL':
            ok, msg = HrmsPayrollModel.delete_salary_bill(request.form.get('delete_bill_id'))
            flash(msg, 'success' if ok else 'danger')
        elif action == 'SEND_PRE_AUDIT':
            cnt, skipped, msg = HrmsPayrollModel.send_salary_bills_to_pre_audit(
                request.form.getlist('bill_ids'),
                filters['auditor_type'],
                filters['auditor_id'],
                session.get('user_id'),
            )
            flash(msg, 'success' if cnt > 0 else 'danger')
        filters['fetch'] = '1'

    should_fetch = (filters['fetch'] == '1')
    processed_emps, bills_not_sent, bills_sent = [], [], []
    if should_fetch:
        processed_emps, bills_not_sent, bills_sent, eff_m, eff_y = HrmsPayrollModel.get_salary_bill_creation_data(filters)
        filters['month'] = str(eff_m)
        filters['year'] = str(eff_y)

    base_lk = HrmsPayrollModel.get_lookups()
    all_ddos_fmt = HrmsPayrollModel.get_ddos_by_controlling('')
    lookups = {
        'months': base_lk['months'],
        'years': base_lk['years'],
        'controlling_offices': base_lk['controlling_offices'],
        'fund_types': base_lk['fund_types'],
        'ddos': HrmsPayrollModel.get_ddos_by_controlling(filters['controlling_id']) if filters['controlling_id'] else [],
        'budget_ddos': all_ddos_fmt,
        'scheme_groups': HrmsPayrollModel.get_scheme_groups_by_fund(filters['fund_id']) if filters['fund_id'] else [],
        'scheme_codes': HrmsPayrollModel.get_scheme_codes(filters['fund_id'], filters['scheme_group_id']) if (filters['fund_id'] or filters['scheme_group_id']) else [],
        'sub_departments': HrmsPayrollModel.get_budget_sub_departments(filters['budget_ddo_id']) if filters['budget_ddo_id'] else [],
        'budget_schemes': HrmsPayrollModel.get_budget_schemes(
            filters['budget_ddo_id'], filters['sub_dept_id'], filters['budget_fund_id']
        ) if (filters['budget_ddo_id'] and filters['budget_fund_id']) else [],
        'auditors': HrmsPayrollModel.get_auditors(filters['auditor_type']),
    }
    tabs, bc = _hrms_tabs('Salary Bill Creation')
    return render_template(
        'payroll/salary_bill_creation_live.html',
        heading='Salary Bill Creation',
        filters=filters,
        fetched=should_fetch,
        processed_emps=processed_emps,
        bills_not_sent=bills_not_sent,
        bills_sent=bills_sent,
        lookups=lookups,
        hrms_tabs=tabs,
        hrms_breadcrumb=bc,
    )


@payroll_bp.route('/salary_bill_print')
def salary_bill_print():
    bill_ids = request.args.getlist('bill_ids')
    single = safe_str(request.args.get('bill_id'), 30)
    if single and single not in bill_ids:
        bill_ids.append(single)
    official_bills = HrmsPayrollModel.get_salary_bill_official_data(bill_ids)
    if not official_bills:
        flash('Please select at least one Salary Bill to print.', 'danger')
        return redirect(url_for('payroll.salary_bill_creation'))

    pdf_buf = build_official_establishment_bill_pdf(official_bills)
    resp = make_response(pdf_buf.getvalue())
    resp.headers['Content-Type'] = 'application/pdf'
    fname = safe_filename(f"Pay_Bill_{official_bills[0]['billno']}.pdf", default='Pay_Bill.pdf', ext='.pdf')
    resp.headers['Content-Disposition'] = f'inline; filename="{fname}"'
    return resp


@payroll_bp.route('/api/recovery_remarks_schemes')
def api_recovery_remarks_schemes():
    return jsonify(HrmsPayrollModel.get_recovery_remarks_schemes(
        request.args.get('ddo_id', ''), request.args.get('fund_id', '')
    ))


@payroll_bp.route('/api/recovery_remarks_emp_heads')
def api_recovery_remarks_emp_heads():
    rows = HrmsPayrollModel.get_recovery_remarks_emp_heads(
        request.args.get('emp_id', ''),
        request.args.get('month', 0),
        request.args.get('year', 0),
        request.args.get('fund_id', ''),
        request.args.get('scheme_id', 0),
        request.args.get('ddo_id', ''),
    )
    return jsonify(rows)


@payroll_bp.route('/salary_recovery_remarks', methods=['GET', 'POST'])
def salary_recovery_remarks():
    now = datetime.now()
    filter_keys = ('emp_code', 'manual_emp_code', 'emp_name', 'ddo_id', 'month', 'fund_id', 'year', 'scheme_id', 'emp_id')
    action = safe_str(request.form.get('action', ''), 20).upper() if request.method == 'POST' else ''
    if action == 'RESET':
        return redirect(url_for('payroll.salary_recovery_remarks'))

    filters = {k: safe_str(request.values.get(k, ''), 120) for k in filter_keys}
    if request.method == 'GET' and not any(request.args.values()):
        sel_loc = safe_str(session.get('selected_loc'), 25)
        if sel_loc:
            loc_ddo = safe_str(
                DB.fetch_scalar("SELECT TOP 1 fk_ddoid FROM DDO_Loc_Mapping WHERE fk_locid = ? ORDER BY pk_mapid", [sel_loc]) or '',
                25,
            )
            if loc_ddo:
                filters['ddo_id'] = loc_ddo
    if not filters['month']:
        filters['month'] = str(now.month)
    if not filters['year']:
        filters['year'] = str(now.year)

    employees = []
    head_rows = []
    show_emp_panel = False
    status_msg = ''

    if request.method == 'POST':
        if action == 'UPDATE':
            sal_ids = request.form.getlist('row_sal_id')
            head_ids = request.form.getlist('row_head_id')
            remarks_list = request.form.getlist('row_remarks')
            items = [
                {'sal_id': s, 'head_id': h, 'remarks': rem}
                for s, h, rem in zip(sal_ids, head_ids, remarks_list)
            ]
            ok, msg = HrmsPayrollModel.update_salary_recovery_remarks(
                filters['emp_id'], filters['month'], filters['year'], items
            )
            flash(msg, 'success' if ok else 'danger')
            employees = HrmsPayrollModel.get_recovery_remarks_employees(filters)
            show_emp_panel = bool(employees)
            if filters['emp_id']:
                head_rows = HrmsPayrollModel.get_recovery_remarks_emp_heads(
                    filters['emp_id'], filters['month'], filters['year'],
                    filters['fund_id'], filters['scheme_id'], filters['ddo_id']
                )
        elif action in ('VIEW', 'SELECT_EMP'):
            if not filters['month']:
                flash('Please select Month!', 'danger')
            elif not filters['year']:
                flash('Please select Year!', 'danger')
            elif not filters['fund_id']:
                flash('Please select Fund Type!', 'danger')
            elif not filters['scheme_id']:
                flash('Please select Scheme!', 'danger')
            else:
                employees = HrmsPayrollModel.get_recovery_remarks_employees(filters)
                if not employees:
                    status_msg = 'No Record Found'
                else:
                    show_emp_panel = True
                    if action == 'VIEW':
                        filters['emp_id'] = ''
                    elif filters['emp_id']:
                        head_rows = HrmsPayrollModel.get_recovery_remarks_emp_heads(
                            filters['emp_id'], filters['month'], filters['year'],
                            filters['fund_id'], filters['scheme_id'], filters['ddo_id']
                        )

    lookups = HrmsPayrollModel.get_recovery_remarks_lookups(
        ddo_id=filters['ddo_id'], fund_id=filters['fund_id']
    )
    tabs, bc = _hrms_tabs('Salary Recovery Remarks')
    return render_template(
        'payroll/salary_recovery_remarks_live.html',
        heading='Salary Recovery Remarks Process',
        filters=filters,
        lookups=lookups,
        employees=employees,
        head_rows=head_rows,
        show_emp_panel=show_emp_panel,
        status_msg=status_msg,
        hrms_tabs=tabs,
        hrms_breadcrumb=bc,
    )


@payroll_bp.route('/salary_increment_datewise', methods=['GET', 'POST'])
def salary_increment_datewise():
    filter_keys = (
        'emp_code', 'manual_emp_code', 'emp_name', 'controlling_id', 'loc_id', 'ddo_id',
        'desig_id', 'dept_id', 'city_id', 'nature_id', 'trn_date', 'from_date', 'to_date',
        'primary_sort', 'secondary_sort', 'fund_id', 'pf_type', 'scheme_code_id',
        'class_id', 'emp_type', 'fetch',
    )
    if request.method == 'POST':
        action = (request.form.get('action') or 'VIEW').strip().upper()
        if action == 'RESET':
            return redirect(url_for('payroll.salary_increment_datewise'))
        args = {k: safe_str(request.form.get(k), 100) for k in filter_keys if k != 'fetch' and safe_str(request.form.get(k), 100)}
        if action == 'PROCESS':
            cnt, msg = HrmsPayrollModel.process_increments_datewise(
                request.form.getlist('emp_ids'),
                args.get('trn_date'), args.get('from_date'), args.get('to_date'),
                session.get('user_id'),
            )
            flash(msg, 'success' if cnt > 0 else 'danger')
            args['fetch'] = '1'
            return redirect(url_for('payroll.salary_increment_datewise', **args))
        if action in ('UN-PROCESS', 'UNPROCESS'):
            cnt, msg = HrmsPayrollModel.unprocess_increments_datewise(
                request.form.getlist('inc_ids'), session.get('user_id'),
            )
            flash(msg, 'success' if cnt > 0 else 'danger')
            args['fetch'] = '1'
            return redirect(url_for('payroll.salary_increment_datewise', **args))
        if action == 'PREVIEW':
            not_proc, proc = HrmsPayrollModel.get_increment_datewise_buckets(args)
            headers = ['S.No.', 'Emp Code', 'Employee Name || Designation', 'Status', 'Old Basic', 'New Basic', 'Inc. Date']
            grid_rows = []
            idx = 1
            for r in not_proc:
                grid_rows.append([idx, r['empcode'], r['emp_display'], 'Not Processed', f"{r['cur_basic']:.2f}", f"{r['new_basic']:.2f}", r['incdate_dmy']])
                idx += 1
            for r in proc:
                grid_rows.append([idx, r['empcode'], r['emp_display'], 'Processed', f"{float(r['old_basic']):.2f}", f"{float(r['new_basic']):.2f}", r['duedate_dmy']])
                idx += 1
            return _export_pdf(
                'salary_increment_preview.pdf',
                'SALARY INCREMENT DATE WISE PREVIEW',
                f"Period: {args.get('from_date', '')} to {args.get('to_date', '')}",
                {'Transaction Date': args.get('trn_date', ''), 'From Date': args.get('from_date', ''), 'To Date': args.get('to_date', '')},
                headers, grid_rows, landscape_mode=True,
            )
        # VIEW — enforce 3 required dates + live current financial year check on From Date
        f_iso = safe_date_iso(args.get('from_date'))
        t_iso = safe_date_iso(args.get('to_date'))
        tr_iso = safe_date_iso(args.get('trn_date'))
        if not (tr_iso and f_iso and t_iso):
            flash('Please enter valid Transaction Date, From Date, and To Date (DD/MM/YYYY).', 'danger')
            return redirect(url_for('payroll.salary_increment_datewise', **args))
        now_dt = datetime.now()
        fy_start_yr = now_dt.year if now_dt.month >= 4 else now_dt.year - 1
        fy_start_iso = f"{fy_start_yr}-04-01"
        fy_end_iso = f"{fy_start_yr + 1}-03-31"
        if not (fy_start_iso <= f_iso <= fy_end_iso):
            flash('From date should be between current financial year!', 'danger')
            return redirect(url_for('payroll.salary_increment_datewise', **args))
        args['fetch'] = '1'
        return redirect(url_for('payroll.salary_increment_datewise', **args))

    filters = {k: safe_str(request.args.get(k, ''), 100) for k in filter_keys}
    if not filters['primary_sort']:
        filters['primary_sort'] = 'fk_locid'
    if not filters['secondary_sort']:
        filters['secondary_sort'] = 'empcode'
    if not filters['emp_type']:
        filters['emp_type'] = 'A'

    fetched = (
        filters['fetch'] == '1'
        and bool(safe_date_iso(filters['from_date']))
        and bool(safe_date_iso(filters['to_date']))
    )
    not_processed, processed = ([], [])
    if fetched:
        not_processed, processed = HrmsPayrollModel.get_increment_datewise_buckets(filters)

    lk = HrmsPayrollModel.get_lookups()
    lookups = {
        'controlling_offices': lk['controlling_offices'],
        'ddos': HrmsPayrollModel.get_ddos_by_controlling(filters['controlling_id']) if filters['controlling_id'] else [],
        'locations': HrmsPayrollModel.get_locations_by_office(filters['controlling_id'], filters['ddo_id']) if (filters['controlling_id'] or filters['ddo_id']) else [],
        'departments': HrmsPayrollModel.get_depts_by_ddo(filters['ddo_id']) if filters['ddo_id'] else [],
        'designations': lk['designations'],
        'cities': lk['cities'],
        'natures': lk['natures'],
        'fund_types': lk['fund_types'],
        'classes': lk['classes'],
        'scheme_codes': HrmsPayrollModel.get_scheme_codes(filters['fund_id'], ''),
    }
    tabs, bc = _hrms_tabs('Salary Increment Date Wise')
    return render_template(
        'payroll/salary_increment_datewise.html',
        heading='Salary Increment',
        filters=filters,
        fetched=fetched,
        not_processed=not_processed,
        processed=processed,
        lookups=lookups,
        hrms_tabs=tabs,
        hrms_breadcrumb=bc,
    )


@payroll_bp.route('/api/promo_emp_context')
def api_promo_emp_context():
    emp_id = safe_str(request.args.get('emp_id'), 25)
    schemewise = request.args.get('schemewise') == '1'
    page = max(1, safe_int(request.args.get('page'), 1))
    emp = HrmsPayrollModel.get_promotion_emp_context(emp_id, schemewise=schemewise)
    if not emp:
        return jsonify({'error': 'Employee not found'}), 404
    items, total = HrmsPayrollModel.get_emp_promotions_paginated(emp_id, page=page, per_page=10)
    pagination, page_range = _paginate_meta(page, 10, total)
    return jsonify({
        'employee': emp,
        'items': items,
        'pagination': pagination,
        'page_range': list(page_range),
    })


@payroll_bp.route('/api/promo_detail/<pk_pid>')
def api_promo_detail(pk_pid):
    det = HrmsPayrollModel.get_promotion_detail(pk_pid)
    if not det:
        return jsonify({'error': 'Promotion record not found'}), 404
    return jsonify(det)


@payroll_bp.route('/api/promo_paymatrix_basic')
def api_promo_paymatrix_basic():
    amt = HrmsPayrollModel.get_paymatrix_basic(
        request.args.get('level_type', ''),
        request.args.get('level_name', ''),
        request.args.get('cell_no', ''),
    )
    return jsonify({'found': amt is not None, 'amount': f"{amt:.2f}" if amt is not None else ''})


@payroll_bp.route('/api/promo_heads')
def api_promo_heads():
    emp_id = safe_str(request.args.get('emp_id'), 25)
    new_basic = safe_float(request.args.get('new_basic'), 0.0, 0.0, 99999999.0)
    anc_id = safe_int(request.args.get('anc_id'), 0)
    return jsonify(HrmsPayrollModel.get_promotion_heads(emp_id, new_basic=new_basic or None, anc_id=anc_id or None))


def _render_promotion_transfer(caption, endpoint, schemewise=False):
    if request.method == 'POST':
        action = (request.form.get('action') or 'SAVE').strip().upper()
        if action == 'RESET':
            return redirect(url_for(endpoint))
        redir_emp = safe_str(request.form.get('emp_id') or request.form.get('filter_emp_id'), 25)
        redir_page = max(1, safe_int(request.form.get('page') or request.args.get('page'), 1))
        if action == 'DELETE':
            ok, msg = HrmsPayrollModel.delete_promotion_transfer(request.form.get('id'))
            flash(msg, 'success' if ok else 'danger')
        else:
            ok, msg = HrmsPayrollModel.save_promotion_transfer(request.form, session.get('user_id'), schemewise=schemewise)
            flash(msg, 'success' if ok else 'danger')
        rargs = {}
        if redir_emp:
            rargs['emp_id'] = redir_emp
            rargs['page'] = redir_page
        return redirect(url_for(endpoint, **rargs))

    emp_id = safe_str(request.args.get('emp_id'), 25)
    page = max(1, safe_int(request.args.get('page'), 1))
    emp_ctx = HrmsPayrollModel.get_promotion_emp_context(emp_id, schemewise=schemewise) if emp_id else None
    items, total = HrmsPayrollModel.get_emp_promotions_paginated(emp_id, page=page, per_page=10) if emp_ctx else ([], 0)
    pagination, page_range = _paginate_meta(page, 10, total)

    lk = HrmsPayrollModel.get_lookups()
    extra = HrmsPayrollModel.get_promotion_extra_lookups()
    ddo_list = [
        {'id': d['id'], 'name': f"[ {d['Code']} ] {d['name']}" if d.get('Code') else d['name']}
        for d in lk['ddos']
    ]
    grades_fmt = [{'id': g['id'], 'name': f"{g['name']}({g['gradepay'] or 0})"} for g in lk['grades']]

    statuses = [
        ('P', 'Promotion / Higher Grade'), ('A', 'ACP'), ('I', 'Increment'),
        ('D', 'PHD Increment'), ('N', 'New Career Advancement Scheme'),
        ('O', 'Old Career Advancement Scheme'), ('R', 'Termination'),
        ('S', 'Suspended'), ('T', 'Transfer'), ('U', 'Deputation'),
        ('V', 'Revision'), ('W', 'Suspension revoked'),
        ('X', 'Subsistence allowance during suspension'),
        ('Y', 'Subsistence allowance revision during suspension'),
    ]
    if schemewise:
        statuses.append(('L', 'Lean'))
    else:
        statuses.extend([('E', 'Reversion'), ('RJ', 'Re-Joining')])

    tabs, bc = _hrms_tabs(caption)
    return render_template(
        'payroll/employee_promotion_transfer.html',
        heading='Employee Promotion Scheme Wise' if schemewise else 'Employee Promotion',
        endpoint=endpoint,
        schemewise=schemewise,
        emp_id=emp_id,
        emp_ctx=emp_ctx,
        items=items,
        pagination=pagination,
        page_range=page_range,
        statuses=statuses,
        lookups={
            'controlling_offices': lk['controlling_offices'],
            'ddos': ddo_list,
            'locations': lk['locations'],
            'departments': lk['departments'],
            'designations': lk['designations'],
            'grades': grades_fmt,
            'natures': lk['natures'],
            'cities': lk['cities'],
            'fund_types': lk['fund_types'],
            'disciplines': extra['disciplines'],
            'associations': extra['associations'],
            'banks': lk['banks'],
            'months': lk['months'],
            'years': lk['years'],
        },
        hrms_tabs=tabs,
        hrms_breadcrumb=bc,
    )


@payroll_bp.route('/employee_promotion_transfer', methods=['GET', 'POST'])
def employee_promotion_transfer():
    return _render_promotion_transfer(
        'Employee Promotion/Transfer Details', 'payroll.employee_promotion_transfer', schemewise=False
    )


@payroll_bp.route('/employee_promotion_transfer_schemewise', methods=['GET', 'POST'])
def employee_promotion_transfer_schemewise():
    return _render_promotion_transfer(
        'Employee Promotion/Transfer Details Scheme Wise', 'payroll.employee_promotion_transfer_schemewise', schemewise=True
    )


@payroll_bp.route('/arrear_type_master', methods=['GET', 'POST'])
def arrear_type_master():
    page = max(1, safe_int(request.values.get('page'), 1))
    if request.method == 'POST':
        action = safe_str(request.form.get('action', 'SAVE'), 20).upper()
        if action == 'RESET':
            return redirect(url_for('payroll.arrear_type_master'))
        if action == 'DELETE':
            ok, msg = HrmsPayrollModel.delete_arrear_remark(request.form.get('id'))
            flash(msg, 'success' if ok else 'danger')
        else:
            ok, msg = HrmsPayrollModel.save_arrear_remark(request.form)
            flash(msg, 'success' if ok else 'danger')
        return redirect(url_for('payroll.arrear_type_master', page=page))

    edit_id = safe_int(request.args.get('edit_id'), 0)
    edit_row = HrmsPayrollModel.get_arrear_remark_by_id(edit_id) if edit_id else None
    items, total = HrmsPayrollModel.get_arrear_remarks_paginated(page=page, per_page=10)
    pagination, page_range = _paginate_meta(page, 10, total)
    tabs, bc = _hrms_tabs('Arrear Type Master')
    return render_template(
        'payroll/arrear_type_master_live.html',
        heading='Arrear Remarks Master',
        edit_row=edit_row,
        items=items,
        pagination=pagination,
        page_range=page_range,
        hrms_tabs=tabs,
        hrms_breadcrumb=bc,
    )


def _render_arrear_page(caption, mode):
    filters = {k: request.values.get(k, '') for k in ('month', 'year', 'emp_code', 'arrear_type')}
    if request.method == 'POST':
        flash(f'{caption} saved successfully.', 'success')
    rows = HrmsPayrollModel.get_arrear_bills(filters) if mode == 'arrear_bill' else HrmsPayrollModel.get_arrears(filters)
    tabs, bc = _hrms_tabs(caption)
    return render_template('payroll/salary_process.html', mode=mode, heading=caption,
                           filters=filters, rows=rows, lookups=HrmsPayrollModel.get_lookups(),
                           hrms_tabs=tabs, hrms_breadcrumb=bc)


def _render_arrear_process_live(caption, endpoint, is_old=False):
    filter_keys = (
        'emp_code', 'controlling_id', 'emp_name', 'ddo_id', 'nature_id', 'dept_id',
        'fund_id', 'desig_id', 'scheme_group_id', 'arrear_type', 'scheme_code_id',
        'from_date', 'pay_month', 'to_date', 'pay_year', 'salary_type',
        'emp_type', 'tds_pct', 'remarks', 'arrear_reason',
    )
    action = safe_str(request.form.get('action', ''), 20).upper() if request.method == 'POST' else ''
    if action == 'RESET':
        return redirect(url_for(endpoint))

    filters = {k: safe_str(request.values.get(k, ''), 255) for k in filter_keys}
    if request.method == 'GET' and not filters['ddo_id']:
        sel_loc = safe_str(session.get('selected_loc'), 25)
        if sel_loc:
            loc_ddo = safe_str(
                DB.fetch_scalar("SELECT TOP 1 fk_ddoid FROM DDO_Loc_Mapping WHERE fk_locid = ? ORDER BY pk_mapid", [sel_loc]) or '',
                25,
            )
            if loc_ddo:
                filters['ddo_id'] = loc_ddo
    if not filters['arrear_type']:
        filters['arrear_type'] = 'D'
    if not filters['emp_type']:
        filters['emp_type'] = 'N'
    if not filters['tds_pct']:
        filters['tds_pct'] = '10'

    fetched = False
    not_processed, processed, locked = [], [], []
    status_msg = ''

    if request.method == 'POST':
        if action == 'PROCESS':
            emp_ids = request.form.getlist('not_processed_ids')
            ok, msg = HrmsPayrollModel.process_arrear_employees(
                emp_ids, filters, session.get('user_id'), is_old=is_old
            )
            flash(msg, 'success' if ok else 'danger')
            fetched = True
        elif action in ('UN-PROCESS', 'UNPROCESS'):
            arr_ids = request.form.getlist('processed_ids')
            ok, msg = HrmsPayrollModel.unprocess_arrear_employees(arr_ids)
            flash(msg, 'success' if ok else 'danger')
            fetched = True
        elif action == 'VIEW':
            if not filters['controlling_id']:
                flash('Controlling Office is required!', 'danger')
            elif not filters['fund_id']:
                flash('Fund Type is required!', 'danger')
            elif not filters['scheme_group_id']:
                flash('Scheme Group is required!', 'danger')
            elif not filters['scheme_code_id']:
                flash('Scheme Code is required!', 'danger')
            elif not filters['pay_month']:
                flash('Pay Month is required!', 'danger')
            elif not filters['pay_year']:
                flash('Pay Year is required!', 'danger')
            elif not filters['from_date'] or not safe_date_iso(filters['from_date']):
                flash('Valid From Date is required!', 'danger')
            elif not filters['to_date'] or not safe_date_iso(filters['to_date']):
                flash('Valid To Date is required!', 'danger')
            elif not filters['arrear_reason']:
                flash('Arrear Reason is required!', 'danger')
            else:
                fetched = True

        if fetched:
            not_processed, processed, locked = HrmsPayrollModel.get_arrear_process_buckets(filters, is_old=is_old)
            if filters.pop('_auto_switched_left', ''):
                flash("Note: Searched employee is marked as Left/Retired — Employee Type was automatically switched to 'left'.", 'info')

    lookups = HrmsPayrollModel.get_arrear_process_lookups(
        controlling_id=filters['controlling_id'],
        ddo_id=filters['ddo_id'],
        fund_id=filters['fund_id'],
        scheme_group_id=filters['scheme_group_id'],
    )
    tabs, bc = _hrms_tabs(caption)
    return render_template(
        'payroll/arrear_process_live.html',
        heading=caption,
        endpoint=endpoint,
        is_old=is_old,
        filters=filters,
        lookups=lookups,
        fetched=fetched,
        not_processed=not_processed,
        processed=processed,
        locked=locked,
        status_msg=status_msg,
        hrms_tabs=tabs,
        hrms_breadcrumb=bc,
    )


@payroll_bp.route('/arrear_process', methods=['GET', 'POST'])
def arrear_process():
    return _render_arrear_process_live('Arrear Process', 'payroll.arrear_process', is_old=False)


@payroll_bp.route('/api/arrear_adj_months')
def api_arrear_adj_months():
    return jsonify(HrmsPayrollModel.get_arrear_adjustment_months(request.args.get('arrear_id', '')))


@payroll_bp.route('/api/arrear_adj_heads')
def api_arrear_adj_heads():
    data = HrmsPayrollModel.get_arrear_adjustment_detail_heads(
        request.args.get('arrear_id', ''), request.args.get('detail_id', '')
    )
    if not data:
        return jsonify({'error': 'Detail record not found or locked.'}), 404
    return jsonify(data)


@payroll_bp.route('/api/arrear_adj_grid')
def api_arrear_adj_grid():
    recalc = (request.args.get('recalc', '') == '1')
    data = HrmsPayrollModel.get_old_arrear_spreadsheet(
        request.args.get('arrear_id', ''), allow_regular=True, recalc_from_salary=recalc
    )
    if not data:
        return jsonify({'error': 'Arrear record not found or locked.'}), 404
    return jsonify(data)


def _render_arrear_adjustment_live(caption, endpoint, is_old=False):
    filter_keys = (
        'emp_code', 'controlling_id', 'emp_name', 'ddo_id', 'fund_id', 'dept_id',
        'scheme_group_id', 'desig_id', 'scheme_code_id', 'pay_month', 'arrear_type',
        'pay_year', 'arrear_reason', 'selected_arrear_id',
    )
    action = safe_str(request.form.get('action', ''), 20).upper() if request.method == 'POST' else ''
    if action == 'RESET':
        return redirect(url_for(endpoint))

    filters = {k: safe_str(request.values.get(k, ''), 120) for k in filter_keys}
    if request.method == 'GET' and not filters['controlling_id']:
        sel_loc = safe_str(session.get('selected_loc'), 25)
        if sel_loc:
            ctrl_row = DB.fetch_one("""
                SELECT TOP 1 D.fk_Controllid
                FROM DDO_Loc_Mapping M
                JOIN DDO_Mst D ON M.fk_ddoid = D.pk_ddoid
                WHERE M.fk_locid = ? AND ISNULL(D.fk_Controllid, '') <> ''
                ORDER BY M.pk_mapid
            """, [sel_loc])
            if ctrl_row and ctrl_row.get('fk_Controllid'):
                filters['controlling_id'] = safe_str(ctrl_row['fk_Controllid'], 25)
    if not filters['arrear_type']:
        filters['arrear_type'] = 'D'

    fetched = False
    employees = []
    sheet = None
    status_msg = ''

    if request.method == 'POST':
        if action == 'UPDATE':
            ok, msg = HrmsPayrollModel.save_old_arrear_spreadsheet(
                filters['selected_arrear_id'], request.form, session.get('user_id'),
                allow_regular=not is_old,
            )
            flash(msg, 'success' if ok else 'danger')
            fetched = True
        elif action in ('VIEW', 'SELECT_ARREAR'):
            if not filters['controlling_id']:
                flash('Controlling Office is Required!!', 'danger')
            elif not filters['pay_month']:
                flash('Month is Required!!', 'danger')
            elif not filters['pay_year']:
                flash('Year is Required!!', 'danger')
            elif not filters['arrear_reason']:
                flash('Arrear Reason is Required', 'danger')
            else:
                fetched = True
                if action == 'VIEW':
                    filters['selected_arrear_id'] = ''

        if fetched:
            employees = HrmsPayrollModel.get_arrear_adjustment_employees(filters, is_old=is_old)
            if not employees and action == 'VIEW':
                status_msg = 'Record Not Found!'
            if not filters['selected_arrear_id'] and len(employees) == 1:
                filters['selected_arrear_id'] = employees[0]['pk_arrearid']
            if filters['selected_arrear_id']:
                sheet = HrmsPayrollModel.get_old_arrear_spreadsheet(
                    filters['selected_arrear_id'], allow_regular=not is_old
                )

    lookups = HrmsPayrollModel.get_arrear_process_lookups(
        controlling_id=filters['controlling_id'],
        ddo_id=filters['ddo_id'],
        fund_id=filters['fund_id'],
        scheme_group_id=filters['scheme_group_id'],
    )
    tabs, bc = _hrms_tabs(caption)
    return render_template(
        'payroll/arrear_adjustment_live.html',
        heading=caption,
        endpoint=endpoint,
        is_old=is_old,
        filters=filters,
        lookups=lookups,
        fetched=fetched,
        employees=employees,
        sheet=sheet,
        status_msg=status_msg,
        hrms_tabs=tabs,
        hrms_breadcrumb=bc,
    )


@payroll_bp.route('/arrear_adjustment', methods=['GET', 'POST'])
def arrear_adjustment():
    return _render_arrear_adjustment_live('Arrear Adjustment', 'payroll.arrear_adjustment', is_old=False)


@payroll_bp.route('/arrear_bill_creation', methods=['GET', 'POST'])
def arrear_bill_creation():
    now = datetime.now()
    filter_keys = (
        'controlling_id', 'fund_id', 'ddo_id', 'scheme_group_id', 'month', 'scheme_id',
        'year', 'budget_ddo_id', 'arrear_type', 'sub_dept_id', 'arrear_reason',
        'budget_fund_id', 'budget_anc_id',
    )
    action = safe_str(request.form.get('action', ''), 30).upper() if request.method == 'POST' else ''
    if action in ('RESET ALL', 'RESET'):
        return redirect(url_for('payroll.arrear_bill_creation'))

    filters = {k: safe_str(request.values.get(k, ''), 120) for k in filter_keys}
    if request.method == 'GET' and not filters['controlling_id']:
        sel_loc = safe_str(session.get('selected_loc'), 25)
        if sel_loc:
            ctrl_row = DB.fetch_one("""
                SELECT TOP 1 D.fk_Controllid
                FROM DDO_Loc_Mapping M
                JOIN DDO_Mst D ON M.fk_ddoid = D.pk_ddoid
                WHERE M.fk_locid = ? AND ISNULL(D.fk_Controllid, '') <> ''
                ORDER BY M.pk_mapid
            """, [sel_loc])
            if ctrl_row and ctrl_row.get('fk_Controllid'):
                filters['controlling_id'] = safe_str(ctrl_row['fk_Controllid'], 25)
    if not filters['month']:
        filters['month'] = str(now.month)
    if not filters['year']:
        filters['year'] = str(now.year)
    if not filters['arrear_type']:
        filters['arrear_type'] = 'D'

    fetched = False
    emp_rows = []
    bill_rows = []
    status_msg = ''

    if request.method == 'POST':
        if action == 'CREATE ARREAR BILLS':
            arr_ids = request.form.getlist('arrear_ids')
            try:
                ok, _, msg = HrmsPayrollModel.create_arrear_bill(arr_ids, filters, session.get('user_id'))
            except Exception as ex:
                ok, msg = False, f'Unable to create Arrear Bill: {ex}'
            flash(msg, 'success' if ok else 'danger')
            fetched = True
        elif action == 'DELETE_BILL':
            bid = safe_str(request.form.get('delete_bill_id', ''), 25)
            ok, msg = HrmsPayrollModel.delete_arrear_bill(bid, session.get('user_id'))
            flash(msg, 'success' if ok else 'danger')
            fetched = True
        elif action == 'VIEW':
            if not filters['controlling_id']:
                flash('Controlling Office is required!', 'danger')
            elif not filters['fund_id']:
                flash('Fund Type is required!', 'danger')
            elif not filters['month']:
                flash('Month is required!', 'danger')
            elif not filters['year']:
                flash('Year is required!', 'danger')
            elif not filters['arrear_reason']:
                flash('Arrear Reason is required!', 'danger')
            elif not filters['budget_ddo_id']:
                flash('Budget Department is required!', 'danger')
            elif not filters['sub_dept_id']:
                flash('Sub-Department is required!', 'danger')
            elif not filters['budget_fund_id']:
                flash('Budget Fund Type is required!', 'danger')
            elif not filters['budget_anc_id']:
                flash('Budget Scheme is required!', 'danger')
            else:
                fetched = True

        if fetched:
            emp_rows, bill_rows = HrmsPayrollModel.get_arrear_bill_creation_data(filters)

    lookups = HrmsPayrollModel.get_arrear_bill_creation_lookups(filters)
    tabs, bc = _hrms_tabs('Arrear Bill Creation')
    return render_template(
        'payroll/arrear_bill_creation_live.html',
        heading='Arrear Bill Creation',
        filters=filters,
        lookups=lookups,
        fetched=fetched,
        emp_rows=emp_rows,
        bill_rows=bill_rows,
        status_msg=status_msg,
        hrms_tabs=tabs,
        hrms_breadcrumb=bc,
    )


@payroll_bp.route('/arrear_bill_print/<bill_id>/<kind>')
def arrear_bill_print(bill_id, kind):
    ab = HrmsPayrollModel.get_arrear_bill_official_data(bill_id)
    if not ab:
        flash('Arrear bill not found.', 'danger')
        return redirect(url_for('payroll.arrear_bill_creation'))
    ku = safe_str(kind, 20).upper()
    if ku == 'BANK':
        m_label = str(ab.get('month_name') or '').upper()
        pdf_buf = build_bank_scroll_pdf(ab['bank_rows'], m_label, ab['year'], is_arrear=True)
        fname = safe_filename(f"Arrear_BankScroll_{ab['billno']}.pdf", default='Arrear_BankScroll.pdf', ext='.pdf')
    else:
        pdf_buf = build_official_establishment_bill_pdf([ab])
        fname = safe_filename(f"Arrear_Bill_{ab['billno']}.pdf", default='Arrear_Bill.pdf', ext='.pdf')
    resp = make_response(pdf_buf.getvalue())
    resp.headers['Content-Type'] = 'application/pdf'
    resp.headers['Content-Disposition'] = f'inline; filename="{fname}"'
    return resp


@payroll_bp.route('/old_arrear_process', methods=['GET', 'POST'])
def old_arrear_process():
    filter_keys = (
        'emp_code', 'controlling_id', 'emp_name', 'ddo_id', 'nature_id', 'dept_id',
        'fund_id', 'desig_id', 'scheme_group_id', 'arrear_type', 'scheme_code_id',
        'from_date', 'pay_month', 'to_date', 'pay_year', 'remarks',
        'emp_type', 'arrear_reason', 'selected_arrear_id',
    )
    action = safe_str(request.form.get('action', ''), 20).upper() if request.method == 'POST' else ''
    if action == 'RESET':
        return redirect(url_for('payroll.old_arrear_process'))

    filters = {k: safe_str(request.values.get(k, ''), 255) for k in filter_keys}
    if request.method == 'GET' and not filters['ddo_id']:
        sel_loc = safe_str(session.get('selected_loc'), 25)
        if sel_loc:
            loc_ddo = safe_str(
                DB.fetch_scalar("SELECT TOP 1 fk_ddoid FROM DDO_Loc_Mapping WHERE fk_locid = ? ORDER BY pk_mapid", [sel_loc]) or '',
                25,
            )
            if loc_ddo:
                filters['ddo_id'] = loc_ddo
    if not filters['arrear_type']:
        filters['arrear_type'] = 'D'
    if not filters['emp_type']:
        filters['emp_type'] = 'N'

    fetched = False
    not_processed, processed, locked = [], [], []
    sheet = None
    newly_processed_emp_ids = []

    if request.method == 'POST':
        if action == 'PROCESS':
            emp_ids = request.form.getlist('not_processed_ids')
            newly_processed_emp_ids = [safe_str(x, 25) for x in emp_ids if safe_str(x, 25)]
            ok, msg = HrmsPayrollModel.process_arrear_employees(
                emp_ids, filters, session.get('user_id'), is_old=True
            )
            flash(msg, 'success' if ok else 'danger')
            fetched = True
        elif action == 'UPDATE':
            ok, msg = HrmsPayrollModel.save_old_arrear_spreadsheet(
                filters['selected_arrear_id'], request.form, session.get('user_id')
            )
            flash(msg, 'success' if ok else 'danger')
            fetched = True
        elif action in ('UN-PROCESS', 'UNPROCESS'):
            arr_ids = request.form.getlist('processed_ids')
            if not arr_ids and filters.get('selected_arrear_id'):
                arr_ids = [filters['selected_arrear_id']]
            ok, msg = HrmsPayrollModel.unprocess_arrear_employees(arr_ids)
            flash(msg, 'success' if ok else 'danger')
            if filters['selected_arrear_id'] in arr_ids:
                filters['selected_arrear_id'] = ''
            fetched = True
        elif action == 'VIEW':
            if not filters['controlling_id']:
                flash('Controlling Office is required!', 'danger')
            elif not filters['ddo_id']:
                flash('DDO is required!', 'danger')
            elif not filters['fund_id']:
                flash('Fund Type is required!', 'danger')
            elif not filters['scheme_group_id']:
                flash('Scheme Group is required!', 'danger')
            elif not filters['scheme_code_id']:
                flash('Scheme Code is required!', 'danger')
            elif not filters['pay_month']:
                flash('Pay Month is required!', 'danger')
            elif not filters['pay_year']:
                flash('Pay Year is required!', 'danger')
            elif not filters['from_date'] or not safe_date_iso(filters['from_date']):
                flash('Valid From Date is required!', 'danger')
            elif not filters['to_date'] or not safe_date_iso(filters['to_date']):
                flash('Valid To Date is required!', 'danger')
            else:
                fetched = True
                filters['selected_arrear_id'] = ''

        if fetched:
            not_processed, processed, locked = HrmsPayrollModel.get_arrear_process_buckets(filters, is_old=True)
            if filters.pop('_auto_switched_left', ''):
                flash("Note: Searched employee is marked as Left/Retired — Employee Type was automatically switched to 'left'.", 'info')

            # Auto-open month-wise pay-head spreadsheet immediately after PROCESS, or when a single processed row is viewed, or after UPDATE
            sel_aid = filters.get('selected_arrear_id', '')
            if action == 'PROCESS' and processed:
                matched = next((p for p in processed if p.get('pk_empid') in newly_processed_emp_ids), None) or processed[0]
                sel_aid = matched.get('pk_arrearid', '')
                filters['selected_arrear_id'] = sel_aid
            elif not sel_aid and len(processed) == 1:
                sel_aid = processed[0].get('pk_arrearid', '')
                filters['selected_arrear_id'] = sel_aid
            if sel_aid:
                sheet = HrmsPayrollModel.get_old_arrear_spreadsheet(sel_aid)

    lookups = HrmsPayrollModel.get_arrear_process_lookups(
        controlling_id=filters['controlling_id'],
        ddo_id=filters['ddo_id'],
        fund_id=filters['fund_id'],
        scheme_group_id=filters['scheme_group_id'],
    )
    if not lookups['scheme_codes']:
        lookups['scheme_codes'] = HrmsPayrollModel.get_scheme_codes('', '')
    tabs, bc = _hrms_tabs('Old Arrear Process')
    return render_template(
        'payroll/old_arrear_process_live.html',
        heading='Old Arrear Process',
        filters=filters,
        lookups=lookups,
        fetched=fetched,
        not_processed=not_processed,
        processed=processed,
        locked=locked,
        sheet=sheet,
        hrms_tabs=tabs,
        hrms_breadcrumb=bc,
    )


@payroll_bp.route('/api/old_arrear_adj_grid')
def api_old_arrear_adj_grid():
    recalc = (request.args.get('recalc', '') == '1')
    data = HrmsPayrollModel.get_old_arrear_spreadsheet(
        request.args.get('arrear_id', ''), recalc_from_salary=recalc
    )
    if not data:
        return jsonify({'error': 'Old arrear record not found or locked.'}), 404
    return jsonify(data)


@payroll_bp.route('/old_arrear_adjustment', methods=['GET', 'POST'])
def old_arrear_adjustment():
    filter_keys = (
        'emp_code', 'controlling_id', 'emp_name', 'ddo_id', 'fund_id', 'dept_id',
        'scheme_group_id', 'desig_id', 'scheme_code_id', 'pay_month', 'arrear_type',
        'pay_year', 'arrear_reason', 'selected_arrear_id',
    )
    action = safe_str(request.form.get('action', ''), 20).upper() if request.method == 'POST' else ''
    if action == 'RESET':
        return redirect(url_for('payroll.old_arrear_adjustment'))

    filters = {k: safe_str(request.values.get(k, ''), 120) for k in filter_keys}
    if request.method == 'GET' and not filters['controlling_id']:
        sel_loc = safe_str(session.get('selected_loc'), 25)
        if sel_loc:
            ctrl_row = DB.fetch_one("""
                SELECT TOP 1 D.fk_Controllid
                FROM DDO_Loc_Mapping M
                JOIN DDO_Mst D ON M.fk_ddoid = D.pk_ddoid
                WHERE M.fk_locid = ? AND ISNULL(D.fk_Controllid, '') <> ''
                ORDER BY M.pk_mapid
            """, [sel_loc])
            if ctrl_row and ctrl_row.get('fk_Controllid'):
                filters['controlling_id'] = safe_str(ctrl_row['fk_Controllid'], 25)
    if not filters['arrear_type']:
        filters['arrear_type'] = 'D'

    fetched = False
    employees = []
    sheet = None
    status_msg = ''

    if request.method == 'POST':
        if action == 'UPDATE':
            ok, msg = HrmsPayrollModel.save_old_arrear_spreadsheet(
                filters['selected_arrear_id'], request.form, session.get('user_id')
            )
            flash(msg, 'success' if ok else 'danger')
            fetched = True
        elif action == 'VIEW':
            if not filters['controlling_id']:
                flash('Controlling Office is Required!!', 'danger')
            elif not filters['pay_month']:
                flash('Month is Required!!', 'danger')
            elif not filters['pay_year']:
                flash('Year is Required!!', 'danger')
            else:
                fetched = True
                filters['selected_arrear_id'] = ''

        if fetched:
            employees = HrmsPayrollModel.get_old_arrear_adjustment_employees(filters)
            if not employees and action == 'VIEW':
                status_msg = 'Record Not Found!'
            if not filters['selected_arrear_id'] and len(employees) == 1:
                filters['selected_arrear_id'] = employees[0]['pk_arrearid']
            if filters['selected_arrear_id']:
                sheet = HrmsPayrollModel.get_old_arrear_spreadsheet(filters['selected_arrear_id'])

    lookups = HrmsPayrollModel.get_arrear_process_lookups(
        controlling_id=filters['controlling_id'],
        ddo_id=filters['ddo_id'],
        fund_id=filters['fund_id'],
        scheme_group_id=filters['scheme_group_id'],
    )
    if not lookups['scheme_codes']:
        lookups['scheme_codes'] = HrmsPayrollModel.get_scheme_codes('', '')
    tabs, bc = _hrms_tabs('Old Arrear Adjustment')
    return render_template(
        'payroll/old_arrear_adjustment_live.html',
        heading='Arrear Adjustment',
        filters=filters,
        lookups=lookups,
        fetched=fetched,
        employees=employees,
        sheet=sheet,
        status_msg=status_msg,
        hrms_tabs=tabs,
        hrms_breadcrumb=bc,
    )


def _render_special_bill(caption, mode, rows):
    tabs, bc = _hrms_tabs(caption)
    return render_template('payroll/special_bills.html', mode=mode, heading=caption,
                           rows=rows, lookups=HrmsPayrollModel.get_lookups(),
                           hrms_tabs=tabs, hrms_breadcrumb=bc)


@payroll_bp.route('/ltc_process', methods=['GET', 'POST'])
def ltc_process():
    now = datetime.now()
    filter_keys = (
        'emp_code', 'controlling_id', 'emp_name', 'ddo_id', 'block_id', 'dept_id',
        'month', 'section_id', 'year', 'desig_id', 'da_rate', 'salary_type', 'old_ltc',
    )
    action = safe_str(request.form.get('action', ''), 20).upper() if request.method == 'POST' else ''
    filters = {k: safe_str(request.values.get(k, ''), 120) for k in filter_keys}

    lookups = HrmsPayrollModel.get_ltc_process_lookups(
        controlling_id=filters['controlling_id'], ddo_id=filters['ddo_id'], dept_id=filters['dept_id']
    )
    if not filters['block_id'] and lookups['blocks']:
        active_b = next((b for b in lookups['blocks'] if b.get('active')), lookups['blocks'][0])
        filters['block_id'] = str(active_b['id'])
    if not filters['month']:
        filters['month'] = str(now.month)
    if not filters['year']:
        filters['year'] = str(now.year)

    fetched = False
    not_proc, proc, locked = [], [], []
    if request.method == 'POST':
        if action == 'PROCESS':
            ok, msg = HrmsPayrollModel.process_ltc_employees(
                request.form.getlist('not_proc_ids'), request.form, filters, session.get('user_id')
            )
            flash(msg, 'success' if ok else 'danger')
            fetched = True
        elif action == 'UNPROCESS':
            ok, msg = HrmsPayrollModel.unprocess_ltc_employees(request.form.getlist('proc_ids'))
            flash(msg, 'success' if ok else 'danger')
            fetched = True
        elif action == 'VIEW':
            if not filters['month']:
                flash('Month is required!', 'danger')
            elif not filters['year']:
                flash('Year is required!', 'danger')
            elif not filters['da_rate']:
                flash('DA Rate is required!', 'danger')
            elif not filters['salary_type']:
                flash('Salary Type is required!', 'danger')
            else:
                fetched = True
        if fetched:
            not_proc, proc, locked = HrmsPayrollModel.get_ltc_process_buckets(filters)

    tabs, bc = _hrms_tabs('LTC process')
    return render_template(
        'payroll/ltc_process_live.html',
        heading='Employee LTC Process',
        filters=filters,
        lookups=lookups,
        fetched=fetched,
        not_proc=not_proc,
        proc=proc,
        locked=locked,
        hrms_tabs=tabs,
        hrms_breadcrumb=bc,
    )


@payroll_bp.route('/ltc_bill_creation', methods=['GET', 'POST'])
def ltc_bill_creation():
    now = datetime.now()
    filter_keys = (
        'controlling_id', 'bill_ddo_id', 'budget_ddo_id', 'sub_dept_id', 'fund_id',
        'scheme_id', 'soe_id', 'bill_date', 'month', 'year',
        'in_favour_bank', 'in_favour_it', 'sub_voucher_no', 'remarks',
        's_from_date', 's_to_date', 's_ddo_id', 's_sub_dept_id', 's_fund_id',
        's_scheme_id', 's_soe_id', 's_manual_bill', 's_bill_no', 's_bill_amt',
    )
    action = safe_str(request.form.get('action', ''), 30).upper() if request.method == 'POST' else ''
    if action in ('RESET ALL', 'RESET'):
        return redirect(url_for('payroll.ltc_bill_creation'))

    filters = {k: safe_str(request.values.get(k, ''), 200) for k in filter_keys}
    sel_loc = safe_str(session.get('selected_loc'), 25)
    loc_ddo = safe_str(
        DB.fetch_scalar("SELECT TOP 1 fk_ddoid FROM DDO_Loc_Mapping WHERE fk_locid = ? ORDER BY pk_mapid", [sel_loc]) or '',
        25,
    ) if sel_loc else ''
    if request.method == 'GET' and not request.args.get('edit_id'):
        if not filters['budget_ddo_id']:
            filters['budget_ddo_id'] = 'VC-37'
        if not filters['s_ddo_id']:
            filters['s_ddo_id'] = 'VC-37'
        if loc_ddo and not filters['bill_ddo_id']:
            filters['bill_ddo_id'] = loc_ddo
    if not filters['bill_date']:
        filters['bill_date'] = now.strftime('%d/%m/%Y')
    if not filters['month']:
        filters['month'] = str(now.month)
    if not filters['year']:
        filters['year'] = str(now.year)
    if not filters['s_from_date']:
        fy_start = now.year if now.month >= 4 else now.year - 1
        filters['s_from_date'] = f"01/04/{fy_start}"
        filters['s_to_date'] = f"31/03/{fy_start + 1}"

    fetched = False
    emp_rows, bill_rows = [], []
    search_bills = []
    searched_bills = False
    show_search_panel = False
    s_page = max(1, safe_int(request.values.get('s_page'), 1))
    s_pagination, s_page_range = None, []
    budget_summary = {'alloted': 0.0, 'expense': 0.0, 'advance': 0.0, 'provision': 0.0, 'balance': 0.0}

    edit_id = safe_str(request.args.get('edit_id', ''), 25)
    if edit_id and request.method == 'GET':
        det = HrmsPayrollModel.get_ltc_bill_detail(edit_id)
        if det:
            filters.update({
                'controlling_id': det['controlling_id'],
                'bill_ddo_id': det['bill_ddo_id'] or loc_ddo,
                'budget_ddo_id': det['budget_ddo_id'],
                'sub_dept_id': det['sub_dept_id'],
                'fund_id': det['fund_id'],
                'scheme_id': det['scheme_id'],
                'soe_id': det['soe_id'],
                'bill_date': det['bill_date'],
                'month': str(det['month'] or filters['month']),
                'year': str(det['year'] or filters['year']),
                'in_favour_bank': det['in_favour_bank'],
                'sub_voucher_no': det['sub_voucher_no'],
                'remarks': det['remarks'],
            })
            bill_rows = [det]
            budget_summary = HrmsPayrollModel.get_acct_bill_budget_summary(
                det['budget_ddo_id'], det['sub_dept_id'], det['fund_id'], det['scheme_id'], det['soe_id']
            )

    if request.method == 'POST':
        if action == 'CREATE LTC BILLS':
            ok, _, msg = HrmsPayrollModel.create_ltc_bill(
                request.form.getlist('ltc_ids'), filters, request.form, session.get('user_id')
            )
            flash(msg, 'success' if ok else 'danger')
            fetched = True
        elif action == 'VIEW':
            if not filters['controlling_id']:
                flash('Controlling Office is required!', 'danger')
            elif not filters['soe_id']:
                flash('SOE is Required...!!!', 'danger')
            else:
                fetched = True
        elif action == 'SEARCH_BILLS':
            show_search_panel = True
            searched_bills = True
            all_sb = HrmsPayrollModel.search_ltc_bills_live(filters)
            s_pagination, s_page_range = _paginate_meta(s_page, 10, len(all_sb))
            search_bills = all_sb[(s_page - 1) * 10: s_page * 10]
        elif action == 'UNDO_SUBMIT':
            show_search_panel = True
            searched_bills = True
            ok, msg = HrmsPayrollModel.undo_submit_ltc_bill(request.form.get('target_bill_id'), session.get('user_id'))
            flash(msg, 'success' if ok else 'danger')
            all_sb = HrmsPayrollModel.search_ltc_bills_live(filters)
            s_pagination, s_page_range = _paginate_meta(s_page, 10, len(all_sb))
            search_bills = all_sb[(s_page - 1) * 10: s_page * 10]
        elif action == 'DELETE_BILL':
            show_search_panel = True
            searched_bills = True
            ok, msg = HrmsPayrollModel.delete_ltc_bill(request.form.get('target_bill_id'), session.get('user_id'))
            flash(msg, 'success' if ok else 'danger')
            all_sb = HrmsPayrollModel.search_ltc_bills_live(filters)
            s_pagination, s_page_range = _paginate_meta(s_page, 10, len(all_sb))
            search_bills = all_sb[(s_page - 1) * 10: s_page * 10]

        if fetched:
            emp_rows, bill_rows = HrmsPayrollModel.get_ltc_bill_view_data(filters)
            if filters['budget_ddo_id'] and filters['fund_id'] and filters['scheme_id']:
                budget_summary = HrmsPayrollModel.get_acct_bill_budget_summary(
                    filters['budget_ddo_id'], filters['sub_dept_id'], filters['fund_id'], filters['scheme_id'], filters['soe_id']
                )

    lookups = HrmsPayrollModel.get_ltc_bill_lookups(filters)
    lookups['s_sub_departments'] = HrmsPayrollModel.get_budget_sub_departments(filters['s_ddo_id']) if filters['s_ddo_id'] else []
    lookups['s_schemes'] = HrmsPayrollModel.get_budget_schemes(filters['s_ddo_id'], filters['s_sub_dept_id'], filters['s_fund_id']) if (filters['s_ddo_id'] and filters['s_fund_id']) else []
    tabs, bc = _hrms_tabs('LTC Bill Creation')
    return render_template(
        'payroll/ltc_bill_creation_live.html',
        heading='LTC Bill Creation',
        filters=filters,
        lookups=lookups,
        budget_summary=budget_summary,
        fetched=fetched,
        emp_rows=emp_rows,
        bill_rows=bill_rows,
        search_bills=search_bills,
        searched_bills=searched_bills,
        show_search_panel=show_search_panel,
        s_pagination=s_pagination,
        s_page_range=s_page_range,
        hrms_tabs=tabs,
        hrms_breadcrumb=bc,
    )


@payroll_bp.route('/ltc_print/<ltc_bill_id>/<kind>')
def ltc_print(ltc_bill_id, kind):
    det = HrmsPayrollModel.get_ltc_bill_print_data(ltc_bill_id)
    if not det:
        flash('LTC bill not found.', 'danger')
        return redirect(url_for('payroll.ltc_bill_creation'))
    m = det['master']
    ku = safe_str(kind, 20).upper()
    if ku == 'BANK':
        pdf_buf = build_ltc_bank_scroll_pdf(det)
        fname = safe_filename(f"LTC_BankReport_{ltc_bill_id}.pdf", default='LTC_BankReport.pdf', ext='.pdf')
    elif ku == 'BILL':
        pdf_buf = build_ltc_bill_form_pdf(det)
        fname = safe_filename(f"LTC_BillReport_{ltc_bill_id}.pdf", default='LTC_BillReport.pdf', ext='.pdf')
    elif ku == 'IT':
        it_rows = [
            {
                'empcode': e['empcode'], 'empname': e['empname'],
                'pf_no': '', 'amount': e['it_amt'], 'ref_no': e.get('panno', ''),
            }
            for e in det['employees'] if float(e.get('it_amt') or 0) > 0
        ] or [
            {
                'empcode': e['empcode'], 'empname': e['empname'],
                'pf_no': '', 'amount': e['it_amt'], 'ref_no': e.get('panno', ''),
            }
            for e in det['employees']
        ]
        meta = {
            'month_label': str(m.get('month_name') or '').upper(),
            'year': str(m.get('fk_yearId') or ''),
            'controlling_office': m.get('controlling_office') or '',
            'scheme_label': m.get('scheme_full') or '',
            'tan_no': m.get('tan_no') or '',
            'account_bill_id': f"{m.get('billno') or ''}-IT",
        }
        pdf_buf = build_it_deduction_bill_pdf(it_rows, meta)
        fname = safe_filename(f"LTC_IT_{ltc_bill_id}.pdf", default='LTC_IT.pdf', ext='.pdf')
    else:
        # 'BUDGET' / 'COVER' / Official 2-Page LTC Bills Report (Page 1 Portrait + Page 2 Landscape)
        sum_gross = sum(float(e.get('basic') or 0) + float(e.get('gp') or 0) + float(e.get('ada') or 0) for e in det['employees']) or float(m.get('gross_amt') or 0)
        sum_it = sum(float(e.get('it_amt') or 0) for e in det['employees']) or float(m.get('tax_amt') or 0)
        sum_net = sum(float(e.get('net_pay') or 0) for e in det['employees']) or float(m.get('net_amt') or 0)
        bill_obj = {
            'billno': m.get('billno') or '',
            'bill_date': m.get('bill_date') or '',
            'controlling_office': m.get('controlling_office') or '',
            'ddo_name': m.get('ddo_name') or '',
            'tan_no': m.get('tan_no') or '',
            'scheme_full': m.get('scheme_full') or '',
            'in_fav_bank': m.get('in_fav_bank') or '',
            'earn_heads': [('Leave Travel Concession (LTC)', sum_gross)],
            'ded_heads': [('Income Tax', sum_it)],
            'total_earn': sum_gross,
            'total_ded': sum_it,
            'net_pay': sum_net,
        }
        pdf_buf = build_official_establishment_bill_pdf([bill_obj])
        fname = safe_filename(f"LTC_Bills_Report_{ltc_bill_id}.pdf", default='LTC_Bills_Report.pdf', ext='.pdf')

    resp = make_response(pdf_buf.getvalue())
    resp.headers['Content-Type'] = 'application/pdf'
    resp.headers['Content-Disposition'] = f'inline; filename="{fname}"'
    return resp


@payroll_bp.route('/api/leave_encash_emp_info')
def api_leave_encash_emp_info():
    info = HrmsPayrollModel.get_leave_encashment_emp_info(request.args.get('emp_id', ''))
    if not info:
        return jsonify({'found': False}), 404
    return jsonify({'found': True, **info})


def _render_leave_encashment_live(caption, endpoint, is_arrear=False):
    page = max(1, safe_int(request.values.get('page'), 1))
    emp_id = safe_str(request.values.get('emp_id', ''), 25)
    if request.method == 'POST':
        action = safe_str(request.form.get('action', 'SAVE'), 20).upper()
        if action == 'RESET':
            return redirect(url_for(endpoint))
        if action == 'DELETE':
            ok, msg = HrmsPayrollModel.delete_leave_encashment(request.form.get('id'))
            flash(msg, 'success' if ok else 'danger')
        else:
            ok, msg = HrmsPayrollModel.save_leave_encashment(request.form, session.get('user_id'), is_arrear=is_arrear)
            flash(msg, 'success' if ok else 'danger')
        return redirect(url_for(endpoint, emp_id=emp_id, page=page) if emp_id else url_for(endpoint, page=page))

    edit_id = safe_int(request.args.get('edit_id'), 0)
    edit_row = HrmsPayrollModel.get_leave_encashment_by_id(edit_id) if edit_id else None
    if edit_row and not emp_id:
        emp_id = edit_row['fk_empid']
    emp_info = HrmsPayrollModel.get_leave_encashment_emp_info(emp_id) if emp_id else None
    items, total = HrmsPayrollModel.get_leave_encashment_list(emp_id=emp_id, is_arrear=is_arrear, page=page, per_page=10) if emp_id else ([], 0)
    pagination, page_range = _paginate_meta(page, 10, total)
    tabs, bc = _hrms_tabs(caption)
    return render_template(
        'payroll/leave_encashment_live.html',
        heading=caption,
        endpoint=endpoint,
        is_arrear=is_arrear,
        emp_id=emp_id,
        emp_info=emp_info,
        edit_row=edit_row,
        items=items,
        pagination=pagination,
        page_range=page_range,
        lookups=HrmsPayrollModel.get_leave_encashment_lookups(),
        hrms_tabs=tabs,
        hrms_breadcrumb=bc,
    )


def _render_leave_encashment_bill_live(caption, endpoint, is_arrear=False):
    now = datetime.now()
    filter_keys = (
        'bill_ddo_id', 'budget_ddo_id', 'bill_date', 'sub_dept_id', 'soe_id', 'fund_id',
        'year', 'scheme_id', 'month', 'in_favour_of', 'sub_voucher_no', 'remarks',
        's_from_date', 's_to_date', 's_ddo_id', 's_sub_dept_id', 's_fund_id',
        's_scheme_id', 's_soe_id', 's_manual_bill', 's_bill_no', 's_bill_amt',
    )
    action = safe_str(request.form.get('action', ''), 30).upper() if request.method == 'POST' else ''
    if action in ('RESET ALL', 'RESET'):
        return redirect(url_for(endpoint))

    filters = {k: safe_str(request.values.get(k, ''), 200) for k in filter_keys}
    sel_loc = safe_str(session.get('selected_loc'), 25)
    loc_ddo = safe_str(
        DB.fetch_scalar("SELECT TOP 1 fk_ddoid FROM DDO_Loc_Mapping WHERE fk_locid = ? ORDER BY pk_mapid", [sel_loc]) or '',
        25,
    ) if sel_loc else ''
    if request.method == 'GET' and not request.args.get('edit_id'):
        if loc_ddo and not filters['bill_ddo_id']:
            filters['bill_ddo_id'] = loc_ddo
    if not filters['s_from_date']:
        fy_start = now.year if now.month >= 4 else now.year - 1
        filters['s_from_date'] = f"01/04/{fy_start}"
        filters['s_to_date'] = f"31/03/{fy_start + 1}"

    fetched = False
    emp_rows, bill_rows = [], []
    search_bills = []
    searched_bills = False
    show_search_panel = False
    s_page = max(1, safe_int(request.values.get('s_page'), 1))
    s_pagination, s_page_range = None, []
    budget_summary = {'alloted': 0.0, 'expense': 0.0, 'advance': 0.0, 'provision': 0.0, 'balance': 0.0}

    edit_id = safe_str(request.args.get('edit_id', ''), 25)
    if edit_id and request.method == 'GET':
        det = HrmsPayrollModel.get_pl_bill_detail(edit_id)
        if det:
            filters.update({
                'bill_ddo_id': det['bill_ddo_id'] or loc_ddo,
                'budget_ddo_id': det['budget_ddo_id'],
                'bill_date': det['bill_date'],
                'sub_dept_id': det['sub_dept_id'],
                'soe_id': det['soe_id'],
                'fund_id': det['fund_id'],
                'year': str(det['year'] or ''),
                'scheme_id': det['scheme_id'],
                'month': str(det['month'] or ''),
                'in_favour_of': det['in_favour_of'],
                'sub_voucher_no': det['sub_voucher_no'],
                'remarks': det['remarks'],
            })
            bill_rows = [det]
            budget_summary = HrmsPayrollModel.get_acct_bill_budget_summary(
                det['budget_ddo_id'], det['sub_dept_id'], det['fund_id'], det['scheme_id'], det['soe_id']
            )

    if request.method == 'POST':
        if action == 'CREATE BILLS':
            ok, _, msg = HrmsPayrollModel.create_pl_encashment_bill(
                request.form.getlist('encash_ids'), filters, request.form, session.get('user_id'), is_arrear=is_arrear
            )
            flash(msg, 'success' if ok else 'danger')
            fetched = True
        elif action == 'DELETE_BILL':
            ok, msg = HrmsPayrollModel.delete_pl_bill(request.form.get('target_bill_id'), session.get('user_id'))
            flash(msg, 'success' if ok else 'danger')
            fetched = True
        elif action == 'VIEW':
            if not filters['month'] or not filters['year']:
                flash('Month and Year are required!', 'danger')
            else:
                fetched = True
        elif action == 'SEARCH_BILLS':
            show_search_panel = True
            searched_bills = True
            all_sb = HrmsPayrollModel.search_pl_bills_live(filters, is_arrear=is_arrear)
            s_pagination, s_page_range = _paginate_meta(s_page, 10, len(all_sb))
            search_bills = all_sb[(s_page - 1) * 10: s_page * 10]

        if fetched:
            emp_rows, bill_rows = HrmsPayrollModel.get_pl_bill_view_data(filters, is_arrear=is_arrear)
            if filters['budget_ddo_id'] and filters['fund_id'] and filters['scheme_id']:
                budget_summary = HrmsPayrollModel.get_acct_bill_budget_summary(
                    filters['budget_ddo_id'], filters['sub_dept_id'], filters['fund_id'], filters['scheme_id'], filters['soe_id']
                )

    lookups = HrmsPayrollModel.get_ltc_bill_lookups(filters)
    lookups['departments'] = HrmsPayrollModel.get_leave_encashment_lookups().get('departments', [])
    lookups['s_sub_departments'] = HrmsPayrollModel.get_budget_sub_departments(filters['s_ddo_id']) if filters['s_ddo_id'] else []
    lookups['s_schemes'] = HrmsPayrollModel.get_budget_schemes(filters['s_ddo_id'], filters['s_sub_dept_id'], filters['s_fund_id']) if (filters['s_ddo_id'] and filters['s_fund_id']) else []
    tabs, bc = _hrms_tabs(caption)
    return render_template(
        'payroll/leave_encashment_bill_live.html',
        heading=caption,
        endpoint=endpoint,
        is_arrear=is_arrear,
        filters=filters,
        lookups=lookups,
        budget_summary=budget_summary,
        fetched=fetched,
        emp_rows=emp_rows,
        bill_rows=bill_rows,
        search_bills=search_bills,
        searched_bills=searched_bills,
        show_search_panel=show_search_panel,
        s_pagination=s_pagination,
        s_page_range=s_page_range,
        hrms_tabs=tabs,
        hrms_breadcrumb=bc,
    )


@payroll_bp.route('/leave_encashment', methods=['GET', 'POST'])
def leave_encashment():
    return _render_leave_encashment_live('Leave Encashment', 'payroll.leave_encashment', is_arrear=False)


@payroll_bp.route('/leave_encashment_bill', methods=['GET', 'POST'])
def leave_encashment_bill():
    return _render_leave_encashment_bill_live('Leave Encashment Bill Creation', 'payroll.leave_encashment_bill', is_arrear=False)


@payroll_bp.route('/leave_encashment_arrear', methods=['GET', 'POST'])
def leave_encashment_arrear():
    return _render_leave_encashment_live('Leave Encashment Arrear', 'payroll.leave_encashment_arrear', is_arrear=True)


@payroll_bp.route('/leave_encashment_arrear_bill', methods=['GET', 'POST'])
def leave_encashment_arrear_bill():
    return _render_leave_encashment_bill_live('Leave Encashment Arrear Bill Creation', 'payroll.leave_encashment_arrear_bill', is_arrear=True)


@payroll_bp.route('/pl_bill_print/<pl_bill_id>/<kind>')
def pl_bill_print(pl_bill_id, kind):
    det = HrmsPayrollModel.get_pl_bill_print_data(pl_bill_id)
    if not det:
        flash('Leave Encashment bill not found.', 'danger')
        return redirect(url_for('payroll.leave_encashment_bill'))
    m = det['master']
    ku = safe_str(kind, 20).upper()
    if ku == 'BANK':
        headers = ['S.No.', 'Emp Code', 'Employee Name', 'Bank Name', 'Account No.', 'Net Payable']
        rows = [[i + 1, e['empcode'], e['empname'], e['bank_name'], e['account_no'], f"{e['net_amt']:.2f}"] for i, e in enumerate(det['employees'])]
        title = f"LEAVE ENCASHMENT BANK SHEET - {m['billno']}"
    else:
        headers = ['S.No.', 'Emp Code', 'Employee Name', 'Leaves', 'Pay Amt', 'DA Amt', 'Gross', 'IT', 'Net Payable']
        rows = [[i + 1, e['empcode'], e['empname'], f"{e['leaves']:.0f}", f"{e['pay_amt']:.2f}", f"{e['da_amt']:.2f}", f"{e['total_amt']:.2f}", f"{e['it_amt']:.2f}", f"{e['net_amt']:.2f}"] for i, e in enumerate(det['employees'])]
        title = f"LEAVE ENCASHMENT {'ARREAR ' if m['is_arrear'] else ''}{ku} - {m['billno']}"
    return _export_pdf(
        f"pl_{ku.lower()}_{pl_bill_id}.pdf", title,
        f"Bill Date: {m['bill_date']} | Remarks: {m['remarks']}",
        {'Bill No.': m['billno']}, headers, rows,
    )


@payroll_bp.route('/api/gratuity_emp_search')
def api_gratuity_emp_search():
    is_arrear = request.args.get('is_arrear') == '1'
    rows = HrmsPayrollModel.search_gratuity_employees(request.args, is_arrear=is_arrear)
    return jsonify(rows)


def _render_gratuity_bill_live(caption, endpoint, is_arrear=False):
    now = datetime.now()
    filter_keys = (
        'reissue_bill_id', 'budget_ddo_id', 'sub_dept_id', 'fund_id', 'scheme_id', 'soe_id',
        'bill_date', 'manual_bill_no', 'sanction_by', 'vide_date', 'vide_no', 'sub_voucher_no',
        'in_favour_of', 'bill_ddo_id', 'remarks', 'controlling_id', 'emp_ddo_id', 'dept_id',
        'desig_id', 'emp_code', 'emp_name', 'edit_bill_id',
        's_from_date', 's_to_date', 's_ddo_id', 's_sub_dept_id', 's_fund_id', 's_scheme_id',
        's_soe_id', 's_manual_bill', 's_bill_no', 's_bill_amt',
    )
    action = safe_str(request.form.get('action', ''), 30).upper() if request.method == 'POST' else ''
    if action == 'RESET':
        return redirect(url_for(endpoint))

    filters = {k: safe_str(request.values.get(k, ''), 250) for k in filter_keys}
    sel_loc = safe_str(session.get('selected_loc'), 25)
    loc_ddo = safe_str(
        DB.fetch_scalar("SELECT TOP 1 fk_ddoid FROM DDO_Loc_Mapping WHERE fk_locid = ? ORDER BY pk_mapid", [sel_loc]) or '',
        25,
    ) if sel_loc else ''
    if request.method == 'GET' and not request.args.get('edit_id'):
        if not filters['budget_ddo_id']:
            filters['budget_ddo_id'] = 'VC-37'
        if loc_ddo:
            if not filters['sanction_by']:
                filters['sanction_by'] = loc_ddo
            if not filters['bill_ddo_id']:
                filters['bill_ddo_id'] = loc_ddo
            if not filters['s_ddo_id']:
                filters['s_ddo_id'] = loc_ddo
    if not filters['bill_date']:
        filters['bill_date'] = now.strftime('%d/%m/%Y')
    if not filters['s_from_date']:
        fy_start = now.year if now.month >= 4 else now.year - 1
        filters['s_from_date'] = f"01/04/{fy_start}"
        filters['s_to_date'] = f"31/03/{fy_start + 1}"

    emp_results = []
    searched_emps = False
    selected_emps = []
    recoveries = []
    bill_results = []
    searched_bills = False
    show_search_panel = False
    bill_no_display = ''
    is_submitted_edit = False
    budget_summary = {'alloted': 0.0, 'expense': 0.0, 'advance': 0.0, 'provision': 0.0, 'balance': 0.0}

    edit_id = safe_str(request.args.get('edit_id', ''), 25)
    if edit_id and request.method == 'GET':
        det = HrmsPayrollModel.get_gratuity_bill_detail(edit_id)
        if det:
            m = det['master']
            filters.update({
                'edit_bill_id': m['id'], 'budget_ddo_id': m['budget_ddo_id'], 'sub_dept_id': m['sub_dept_id'],
                'fund_id': m['fund_id'], 'scheme_id': m['scheme_id'], 'soe_id': m['soe_id'],
                'bill_date': m['bill_date'], 'manual_bill_no': m['manual_bill_no'], 'sanction_by': m['sanction_by'],
                'vide_date': m['vide_date'], 'vide_no': m['vide_no'], 'sub_voucher_no': m['sub_voucher_no'],
                'in_favour_of': m['in_favour_of'], 'bill_ddo_id': m['bill_ddo_id'], 'remarks': m['remarks'],
            })
            bill_no_display = m['bill_no']
            is_submitted_edit = bool(m.get('is_submit'))
            selected_emps = det['employees']
            recoveries = det['recoveries']
            budget_summary = HrmsPayrollModel.get_acct_bill_budget_summary(
                m.get('budget_ddo_id'), m.get('sub_dept_id'), m.get('fund_id'), m.get('scheme_id'), m.get('soe_id')
            )

    if request.method == 'POST':
        if action == 'SEARCH_EMP':
            emp_results = HrmsPayrollModel.search_gratuity_employees(filters, is_arrear=is_arrear)
            searched_emps = True
        elif action == 'SAVE':
            ok, bid, msg = HrmsPayrollModel.save_gratuity_bill(request.form, session.get('user_id'), is_arrear=is_arrear)
            flash(msg, 'success' if ok else 'danger')
            if ok and bid:
                return redirect(url_for(endpoint, edit_id=bid))
        elif action == 'SEARCH_BILLS':
            show_search_panel = True
            searched_bills = True
            bill_results = HrmsPayrollModel.search_gratuity_bills_live(filters, is_arrear=is_arrear)
        elif action == 'UNDO_SUBMIT':
            show_search_panel = True
            searched_bills = True
            ok, msg = HrmsPayrollModel.undo_submit_gratuity_bill(request.form.get('target_bill_id'), session.get('user_id'))
            flash(msg, 'success' if ok else 'danger')
            bill_results = HrmsPayrollModel.search_gratuity_bills_live(filters, is_arrear=is_arrear)
        elif action == 'DELETE_BILL':
            show_search_panel = True
            searched_bills = True
            ok, msg = HrmsPayrollModel.delete_gratuity_bill(request.form.get('target_bill_id'))
            flash(msg, 'success' if ok else 'danger')
            bill_results = HrmsPayrollModel.search_gratuity_bills_live(filters, is_arrear=is_arrear)

    lookups = HrmsPayrollModel.get_gratuity_lookups(filters, is_arrear=is_arrear)
    lookups['s_sub_departments'] = HrmsPayrollModel.get_budget_sub_departments(filters['s_ddo_id']) if filters['s_ddo_id'] else []
    lookups['s_schemes'] = HrmsPayrollModel.get_budget_schemes(filters['s_ddo_id'], filters['s_sub_dept_id'], filters['s_fund_id']) if (filters['s_ddo_id'] and filters['s_fund_id']) else []
    tabs, bc = _hrms_tabs(caption)
    return render_template(
        'payroll/gratuity_bill_live.html',
        heading='Gratuity Arrear' if is_arrear else 'Gratuity Bill',
        caption=caption,
        endpoint=endpoint,
        is_arrear=is_arrear,
        filters=filters,
        lookups=lookups,
        budget_summary=budget_summary,
        bill_no_display=bill_no_display,
        is_submitted_edit=is_submitted_edit,
        emp_results=emp_results,
        searched_emps=searched_emps,
        selected_emps=selected_emps,
        recoveries=recoveries,
        bill_results=bill_results,
        searched_bills=searched_bills,
        show_search_panel=show_search_panel,
        hrms_tabs=tabs,
        hrms_breadcrumb=bc,
    )


@payroll_bp.route('/gratuity_bill', methods=['GET', 'POST'])
def gratuity_bill():
    return _render_gratuity_bill_live('Gratuity Bill', 'payroll.gratuity_bill', is_arrear=False)


@payroll_bp.route('/gratuity_arrear_bill', methods=['GET', 'POST'])
def gratuity_arrear_bill():
    return _render_gratuity_bill_live('Gratuity Arrear Bill', 'payroll.gratuity_arrear_bill', is_arrear=True)


@payroll_bp.route('/gratuity_print/<bill_id>/<kind>')
def gratuity_print(bill_id, kind):
    det = HrmsPayrollModel.get_gratuity_bill_detail(bill_id)
    if not det:
        flash('Bill not found.', 'danger')
        return redirect(url_for('payroll.gratuity_bill'))
    m = det['master']
    kind_u = safe_str(kind, 20).upper()
    if kind_u == 'BANK':
        headers = ['S.No.', 'Emp Code', 'Employee Name', 'Bank Name', 'Account No.', 'Net Amount']
        rows = [[i + 1, e['manualempcode'], e['empname'], e['bank_name'], e['account_no'], f"{e['amount']:.2f}"] for i, e in enumerate(det['employees'])]
        title = f"GRATUITY BANK SHEET - {m['bill_no']}"
    elif kind_u == 'RECOVERY':
        headers = ['S.No.', 'Employee Name', 'Department', 'Recovery Amount', 'Remarks']
        rows = [[i + 1, r['empname'], r['dept_name'], f"{r['amount']:.2f}", r['remarks']] for i, r in enumerate(det['recoveries'])]
        title = f"GRATUITY RECOVERY BILL - {m['bill_no']}"
    else:
        headers = ['S.No.', 'Emp Code', 'Employee Name', 'Designation', 'Amount']
        rows = [[i + 1, e['manualempcode'], e['empname'], e['designation'], f"{e['amount']:.2f}"] for i, e in enumerate(det['employees'])]
        title = f"GRATUITY {'ARREAR ' if m['Fk_BillTypeId'] == 32 else ''}BILL - {m['bill_no']}"
    return _export_pdf(
        f"gratuity_{kind_u.lower()}_{bill_id}.pdf", title,
        f"Bill Date: {m['bill_date']} | In Favour Of: {m['in_favour_of']}",
        {'Bill No.': m['bill_no'], 'Gross Amount': f"{m['gross_amt']:.2f}", 'Net Amount': f"{m['net_amt']:.2f}"},
        headers, rows,
    )


@payroll_bp.route('/api/special_bill_autono')
def api_special_bill_autono():
    bddo = request.args.get('budget_ddo_id', '')
    sub_dept = request.args.get('sub_dept_id', '')
    bt = request.args.get('bill_type_id', '')
    bdate = safe_date_iso(request.args.get('bill_date', ''))
    bill_no = HrmsPayrollModel.generate_special_acct_bill_no(bddo, sub_dept, bt, bdate)
    return jsonify({'bill_no': bill_no})


@payroll_bp.route('/api/special_bill_budget')
def api_special_bill_budget():
    summary = HrmsPayrollModel.get_acct_bill_budget_summary(
        request.args.get('budget_ddo_id', ''),
        request.args.get('sub_dept_id', ''),
        request.args.get('fund_id', ''),
        request.args.get('scheme_id', ''),
        request.args.get('soe_id', ''),
    )
    return jsonify(summary)


@payroll_bp.route('/api/fma_emp_search')
def api_fma_emp_search():
    is_arrear = request.args.get('is_arrear') == '1'
    rows = HrmsPayrollModel.search_fma_employees_live(request.args, is_arrear=is_arrear)
    return jsonify(rows)


@payroll_bp.route('/api/loan_bill_emp_search')
def api_loan_bill_emp_search():
    is_marriage = request.args.get('is_marriage') == '1'
    rows = HrmsPayrollModel.search_loan_bill_employees(request.args, is_marriage=is_marriage)
    return jsonify(rows)


@payroll_bp.route('/api/edu_emp_search')
def api_edu_emp_search():
    rows = HrmsPayrollModel.search_edu_employees(request.args)
    return jsonify(rows)


@payroll_bp.route('/special_bill_file/<int:file_id>')
def special_bill_file(file_id):
    row = HrmsPayrollModel.get_bill_uploaded_file_by_id(file_id)
    if not row or not row.get('File_Path'):
        flash('Uploaded file not found.', 'danger')
        return redirect(request.referrer or url_for('payroll.fma_bill_step2'))
    base_dir = os.path.realpath(os.path.abspath(os.path.join(os.path.dirname(__file__), '..', '..')))
    fpath = os.path.realpath(os.path.abspath(str(row['File_Path'])))
    if not (fpath == base_dir or fpath.startswith(base_dir + os.sep)) or not os.path.isfile(fpath):
        flash('Uploaded file is not available on this server.', 'warning')
        return redirect(request.referrer or url_for('payroll.fma_bill_step2'))
    return send_file(fpath, as_attachment=True, download_name=safe_filename(row.get('Files_Name') or 'attachment', default='attachment'))


def _default_fy_dates(now):
    fy_start = now.year if now.month >= 4 else now.year - 1
    return f"01/04/{fy_start}", f"31/03/{fy_start + 1}"


def _render_fma_bill_live(caption, endpoint, is_arrear=False):
    now = datetime.now()
    filter_keys = (
        'reissue_bill_id', 'budget_ddo_id', 'sub_dept_id', 'fund_id', 'scheme_id', 'soe_id',
        'bill_date', 'manual_bill_no', 'provision_id', 'sanction_by', 'vide_date', 'vide_no',
        'auditor_type', 'auditor_id', 'sub_voucher_no', 'in_favour_of', 'bill_ddo_id',
        'month', 'year', 'remarks', 'edit_bill_id',
        'emp_code', 'emp_name', 'bill_amount', 'pf_no', 'search_month', 'search_year',
        'controlling_id', 'emp_ddo_id', 'dept_id', 'emp_status', 'pf_type',
        's_from_date', 's_to_date', 's_ddo_id', 's_sub_dept_id', 's_fund_id', 's_scheme_id',
        's_soe_id', 's_manual_bill', 's_bill_no', 's_bill_amt',
    )
    action = safe_str(request.form.get('action', ''), 30).upper() if request.method == 'POST' else ''
    if action == 'RESET':
        return redirect(url_for(endpoint))

    filters = {k: safe_str(request.values.get(k, ''), 250) for k in filter_keys}
    sel_loc = safe_str(session.get('selected_loc'), 25)
    loc_ddo = safe_str(
        DB.fetch_scalar("SELECT TOP 1 fk_ddoid FROM DDO_Loc_Mapping WHERE fk_locid = ? ORDER BY pk_mapid", [sel_loc]) or '',
        25,
    ) if sel_loc else ''
    if not filters['budget_ddo_id']:
        filters['budget_ddo_id'] = 'VC-37'
    if not filters['sanction_by']:
        filters['sanction_by'] = loc_ddo or 'VC-37'
    if request.method == 'GET' and not request.args.get('edit_id') and loc_ddo and not filters['s_ddo_id']:
        filters['s_ddo_id'] = loc_ddo
    if not filters['auditor_type']:
        filters['auditor_type'] = 'I'
    if not filters['bill_date']:
        filters['bill_date'] = now.strftime('%d/%m/%Y')
    if not filters['month']:
        filters['month'] = str(now.month)
    if not filters['year']:
        filters['year'] = str(now.year)
    if not filters['search_month']:
        filters['search_month'] = str(now.month)
    if not filters['search_year']:
        filters['search_year'] = str(now.year)
    if not filters['emp_status']:
        filters['emp_status'] = 'Y' if is_arrear else 'N'
    if not filters['s_from_date']:
        filters['s_from_date'], filters['s_to_date'] = _default_fy_dates(now)
    if is_arrear and not filters['s_ddo_id']:
        filters['s_ddo_id'] = 'VC-37'

    bill_type_id = 38 if is_arrear else 18
    detail_tbl = 'Acct_FixedMedical_Allowance_Arrear' if is_arrear else 'Acct_Medical_Bill'
    emp_results = []
    searched_emps = False
    processed_emps = []
    bill_results = []
    searched_bills = False
    show_search_panel = False
    bill_no_display = ''
    is_submitted_edit = False

    edit_id = safe_str(request.args.get('edit_id', ''), 25)
    if edit_id and request.method == 'GET':
        det = HrmsPayrollModel.get_fma_bill_detail(edit_id, is_arrear=is_arrear)
        if det:
            m = det['master']
            filters.update({
                'edit_bill_id': m['id'], 'budget_ddo_id': m['budget_ddo_id'], 'sub_dept_id': m['sub_dept_id'],
                'fund_id': m['fund_id'], 'scheme_id': m['scheme_id'], 'soe_id': m['soe_id'],
                'bill_date': m['bill_date'], 'manual_bill_no': m['manual_bill_no'], 'provision_id': m['provision_id'],
                'sanction_by': m['sanction_by'], 'vide_date': m['vide_date'], 'vide_no': m['vide_no'],
                'auditor_type': m['auditor_type'], 'auditor_id': m['auditor_id'],
                'sub_voucher_no': m['sub_voucher_no'], 'in_favour_of': m['in_favour_of'],
                'bill_ddo_id': m['bill_ddo_id'], 'month': m['month'], 'year': m['year'], 'remarks': m['remarks'],
            })
            bill_no_display = m['bill_no']
            is_submitted_edit = bool(m.get('is_submit'))
            processed_emps = det['employees']

    if request.method == 'POST':
        if action == 'SAVE':
            ok, bid, msg = HrmsPayrollModel.save_fma_bill(request.form, session.get('user_id'), is_arrear=is_arrear)
            flash(msg, 'success' if ok else 'danger')
            if ok and bid:
                return redirect(url_for(endpoint, edit_id=bid))
        elif action == 'SEARCH_BILLS':
            show_search_panel = True
            searched_bills = True
            bill_results = HrmsPayrollModel.search_special_acct_bills(filters, [bill_type_id], order_desc=True)
        elif action == 'UNDO_SUBMIT':
            show_search_panel = True
            searched_bills = True
            ok, msg = HrmsPayrollModel.undo_submit_acct_bill(request.form.get('target_bill_id'), session.get('user_id'))
            flash(msg, 'success' if ok else 'danger')
            bill_results = HrmsPayrollModel.search_special_acct_bills(filters, [bill_type_id], order_desc=True)
        elif action == 'DELETE_BILL':
            show_search_panel = True
            searched_bills = True
            ok, msg = HrmsPayrollModel.delete_acct_bill_generic(request.form.get('target_bill_id'), [detail_tbl])
            flash(msg, 'success' if ok else 'danger')
            bill_results = HrmsPayrollModel.search_special_acct_bills(filters, [bill_type_id], order_desc=True)

    lookups = HrmsPayrollModel.get_special_acct_bill_lookups(filters, [bill_type_id], include_auditors=True)
    tabs, bc = _hrms_tabs(caption)
    return render_template(
        'payroll/fma_bill_live.html',
        heading='Fixed Medical Allowance (FMA) Arrear Bill' if is_arrear else 'Fixed Medical Allowance (FMA) Bill',
        caption=caption,
        endpoint=endpoint,
        is_arrear=is_arrear,
        bill_type_id=bill_type_id,
        filters=filters,
        lookups=lookups,
        bill_no_display=bill_no_display,
        is_submitted_edit=is_submitted_edit,
        emp_results=emp_results,
        searched_emps=searched_emps,
        processed_emps=processed_emps,
        bill_results=bill_results,
        searched_bills=searched_bills,
        show_search_panel=show_search_panel,
        hrms_tabs=tabs,
        hrms_breadcrumb=bc,
    )


@payroll_bp.route('/fma_bill_step1', methods=['GET', 'POST'])
def fma_bill_step1():
    return _render_fma_bill_live('Fixed Medical Allowance (FMA) Bill Step1', 'payroll.fma_bill_step1', is_arrear=False)


@payroll_bp.route('/fma_bill_step2', methods=['GET', 'POST'])
def fma_bill_step2():
    now = datetime.now()
    filter_keys = (
        's_from_date', 's_to_date', 's_ddo_id', 's_sub_dept_id', 's_fund_id',
        's_scheme_id', 's_soe_id', 's_manual_bill', 's_bill_no', 's_bill_amt',
    )
    action = safe_str(request.form.get('action', ''), 30).upper() if request.method == 'POST' else ''
    if action == 'RESET':
        return redirect(url_for('payroll.fma_bill_step2'))

    filters = {k: safe_str(request.values.get(k, ''), 150) for k in filter_keys}
    fy_from_dmy, fy_to_dmy = _default_fy_dates(now)
    if not filters['s_from_date']:
        filters['s_from_date'], filters['s_to_date'] = fy_from_dmy, fy_to_dmy
    if request.method == 'GET' and not filters['s_ddo_id']:
        sel_loc = safe_str(session.get('selected_loc'), 25)
        loc_ddo = safe_str(
            DB.fetch_scalar("SELECT TOP 1 fk_ddoid FROM DDO_Loc_Mapping WHERE fk_locid = ? ORDER BY pk_mapid", [sel_loc]) or '',
            25,
        ) if sel_loc else ''
        filters['s_ddo_id'] = loc_ddo or 'VC-37'

    edit_id = safe_str(request.values.get('edit_id', ''), 25)
    bill_results = []
    searched_bills = False

    if request.method == 'POST':
        if action == 'SEARCH_BILLS':
            f_iso = safe_date_iso(filters['s_from_date'])
            fy_s_iso = safe_date_iso(fy_from_dmy)
            fy_e_iso = safe_date_iso(fy_to_dmy)
            if f_iso and fy_s_iso and fy_e_iso and not (fy_s_iso <= f_iso <= fy_e_iso):
                flash(f"Current Financial Year is {fy_from_dmy} - {fy_to_dmy} (For More information Contact to Administrator)", 'danger')
            else:
                searched_bills = True
                bill_results = HrmsPayrollModel.search_special_acct_bills(filters, [18], order_desc=True)
        elif action == 'UNDO_SUBMIT':
            searched_bills = True
            ok, msg = HrmsPayrollModel.undo_submit_acct_bill(request.form.get('target_bill_id'), session.get('user_id'))
            flash(msg, 'success' if ok else 'danger')
            bill_results = HrmsPayrollModel.search_special_acct_bills(filters, [18], order_desc=True)
        elif action == 'DELETE_BILL':
            searched_bills = True
            ok, msg = HrmsPayrollModel.delete_acct_bill_generic(request.form.get('target_bill_id'), ['Acct_Medical_Bill'])
            flash(msg, 'success' if ok else 'danger')
            if ok and edit_id == request.form.get('target_bill_id'):
                edit_id = ''
            bill_results = HrmsPayrollModel.search_special_acct_bills(filters, [18], order_desc=True)
        elif action == 'UPDATE_ROW':
            ok, msg = HrmsPayrollModel.update_fma_step2_row(
                request.form.get('edit_id'), request.form.get('row_id'),
                request.form.get('row_amount'), request.form.get('row_remarks'),
                session.get('user_id'),
            )
            flash(msg, 'success' if ok else 'danger')
            return redirect(url_for('payroll.fma_bill_step2', edit_id=edit_id))
        elif action == 'UPLOAD_DOC':
            fobj = request.files.get('doc_file')
            ok, msg = HrmsPayrollModel.save_bill_uploaded_file(
                request.form.get('edit_id'), fobj, 'FMA_Bill', emp_id=request.form.get('row_emp_id')
            )
            flash(msg, 'success' if ok else 'danger')
            return redirect(url_for('payroll.fma_bill_step2', edit_id=edit_id, show_files='1'))
        elif action == 'DELETE_FILE':
            ok, msg = HrmsPayrollModel.delete_bill_uploaded_file(request.form.get('file_id'))
            flash(msg, 'success' if ok else 'danger')
            return redirect(url_for('payroll.fma_bill_step2', edit_id=edit_id, show_files='1'))

    edit_detail = HrmsPayrollModel.get_fma_bill_detail(edit_id, is_arrear=False) if edit_id else None
    lookups = HrmsPayrollModel.get_special_acct_bill_lookups(
        {'budget_ddo_id': filters['s_ddo_id'], 'sub_dept_id': filters['s_sub_dept_id'], 'fund_id': filters['s_fund_id']},
        [18],
    )
    tabs, bc = _hrms_tabs('Fixed Medical Allowance (FMA) Bill Step2')
    return render_template(
        'payroll/fma_bill_step2_live.html',
        heading='Fixed Medical Allowance (FMA) Bill Step2',
        filters=filters,
        lookups=lookups,
        bill_results=bill_results,
        searched_bills=searched_bills,
        edit_id=edit_id,
        edit_detail=edit_detail,
        show_files=request.args.get('show_files') == '1',
        hrms_tabs=tabs,
        hrms_breadcrumb=bc,
    )


@payroll_bp.route('/fma_bill_arrear', methods=['GET', 'POST'])
def fma_bill_arrear():
    return _render_fma_bill_live('Fixed Medical Allowance (FMA) Bill Arrear', 'payroll.fma_bill_arrear', is_arrear=True)


@payroll_bp.route('/fma_bill_print/<bill_id>/<kind>')
def fma_bill_print(bill_id, kind):
    det = HrmsPayrollModel.get_fma_bill_detail(bill_id)
    if not det:
        flash('FMA Bill not found.', 'danger')
        return redirect(url_for('payroll.fma_bill_step1'))
    m = det['master']
    is_arr = int(m.get('Fk_BillTypeId') or 0) == 38
    ku = safe_str(kind, 30).upper()
    if ku == 'BANK_SHEET_EXCEL':
        headers = ['S.No.', 'Emp Code', 'Employee Name', 'Bank Name', 'Account No.', 'Net Amount']
        rows = [[i + 1, e['empcode'], e['empname'], e['bank_name'], e['account_no'], f"{e['due_amt']:.2f}"] for i, e in enumerate(det['employees'])]
        return _export_excel(f"fma_bank_sheet_{bill_id}.xlsx", headers, rows)
    if ku == 'BANK_SHEET':
        headers = ['S.No.', 'Emp Code', 'Employee Name', 'Bank Name', 'Account No.', 'Net Amount']
        rows = [[i + 1, e['empcode'], e['empname'], e['bank_name'], e['account_no'], f"{e['due_amt']:.2f}"] for i, e in enumerate(det['employees'])]
        title = f"FMA {'ARREAR ' if is_arr else ''}BANK SHEET - {m['bill_no']}"
    else:
        if is_arr:
            headers = ['S.No.', 'Emp Code', 'PF No.', 'Employee Name', 'Account No.', 'Total Amt', 'Drawn Amt', 'Due Amt', 'Remarks']
            rows = [[i + 1, e['empcode'], e['pf_no'], e['empname'], e['account_no'], f"{e['total_amt']:.2f}", f"{e['drawn_amt']:.2f}", f"{e['due_amt']:.2f}", e['remarks']] for i, e in enumerate(det['employees'])]
        else:
            headers = ['S.No.', 'Emp Code', 'PF No.', 'Employee Name', 'Account No.', 'Amount', 'Remarks']
            rows = [[i + 1, e['empcode'], e['pf_no'], e['empname'], e['account_no'], f"{e['total_amt']:.2f}", e['remarks']] for i, e in enumerate(det['employees'])]
        title = f"FIXED MEDICAL ALLOWANCE {'ARREAR ' if is_arr else ''}BILL - {m['bill_no']}"
    return _export_pdf(
        f"fma_{ku.lower()}_{bill_id}.pdf", title,
        f"Bill Date: {m['bill_date']} | In Favour Of: {m['in_favour_of']}",
        {'Bill No.': m['bill_no'], 'Gross Amount': f"{m['gross_amt']:.2f}", 'Net Amount': f"{m['net_amt']:.2f}"},
        headers, rows, amount_in_words_value=m['net_amt'],
    )


def _render_loan_bill_live(caption, endpoint, is_marriage=False):
    now = datetime.now()
    filter_keys = (
        'loan_type_id', 'reissue_bill_id', 'budget_ddo_id', 'sub_dept_id', 'fund_id', 'scheme_id', 'soe_id',
        'bill_date', 'manual_bill_no', 'provision_id', 'sanction_by', 'vide_date', 'vide_no',
        'sub_voucher_no', 'in_favour_of', 'bill_ddo_id', 'remarks', 'edit_bill_id',
        'emp_code', 'emp_name', 'controlling_id', 'emp_ddo_id', 'dept_id', 'desig_id',
        's_from_date', 's_to_date', 's_ddo_id', 's_sub_dept_id', 's_fund_id', 's_scheme_id',
        's_soe_id', 's_manual_bill', 's_bill_no', 's_bill_amt', 's_loan_type_id',
    )
    action = safe_str(request.form.get('action', ''), 30).upper() if request.method == 'POST' else ''
    if action == 'RESET':
        return redirect(url_for(endpoint))

    filters = {k: safe_str(request.values.get(k, ''), 250) for k in filter_keys}
    sel_loc = safe_str(session.get('selected_loc'), 25)
    loc_ddo = safe_str(
        DB.fetch_scalar("SELECT TOP 1 fk_ddoid FROM DDO_Loc_Mapping WHERE fk_locid = ? ORDER BY pk_mapid", [sel_loc]) or '',
        25,
    ) if sel_loc else ''
    if is_marriage:
        filters['loan_type_id'] = '24'
        if not filters['bill_ddo_id']:
            filters['bill_ddo_id'] = loc_ddo or 'VC-37'
        if not filters['budget_ddo_id']:
            filters['budget_ddo_id'] = loc_ddo or 'VC-37'
    elif not filters['loan_type_id']:
        filters['loan_type_id'] = '16'
    if not filters['budget_ddo_id']:
        filters['budget_ddo_id'] = 'VC-37'
    if not filters['sanction_by']:
        filters['sanction_by'] = loc_ddo or 'VC-37'
    if request.method == 'GET' and not request.args.get('edit_id') and loc_ddo and not filters['s_ddo_id']:
        filters['s_ddo_id'] = loc_ddo
    if not filters['bill_date']:
        filters['bill_date'] = now.strftime('%d/%m/%Y')
    if not filters['s_from_date']:
        filters['s_from_date'], filters['s_to_date'] = _default_fy_dates(now)

    allowed_btypes = [24] if is_marriage else [16, 20]
    selected_emps = []
    uploaded_files = []
    bill_results = []
    searched_bills = False
    show_search_panel = False
    bill_no_display = ''
    is_submitted_edit = False

    edit_id = safe_str(request.args.get('edit_id', ''), 25)
    if edit_id and request.method == 'GET':
        det = HrmsPayrollModel.get_loan_bill_detail(edit_id)
        if det:
            m = det['master']
            filters.update({
                'edit_bill_id': m['id'], 'loan_type_id': str(m['loan_type_id']),
                'budget_ddo_id': m['budget_ddo_id'], 'sub_dept_id': m['sub_dept_id'],
                'fund_id': m['fund_id'], 'scheme_id': m['scheme_id'], 'soe_id': m['soe_id'],
                'bill_date': m['bill_date'], 'manual_bill_no': m['manual_bill_no'], 'provision_id': m['provision_id'],
                'sanction_by': m['sanction_by'], 'vide_date': m['vide_date'], 'vide_no': m['vide_no'],
                'sub_voucher_no': m['sub_voucher_no'], 'in_favour_of': m['in_favour_of'],
                'bill_ddo_id': m['bill_ddo_id'], 'remarks': m['remarks'],
            })
            bill_no_display = m['bill_no']
            is_submitted_edit = bool(m.get('is_submit'))
            selected_emps = det['employees']
            uploaded_files = det['files']

    if request.method == 'POST':
        if action == 'SAVE':
            ok, bid, msg = HrmsPayrollModel.save_loan_bill(request.form, request.files, session.get('user_id'), is_marriage=is_marriage)
            flash(msg, 'success' if ok else 'danger')
            if ok and bid:
                return redirect(url_for(endpoint, edit_id=bid))
        elif action == 'SEARCH_BILLS':
            show_search_panel = True
            searched_bills = True
            sbt = safe_int(filters.get('s_loan_type_id'), 0)
            btypes = [sbt] if (not is_marriage and sbt in (16, 20)) else allowed_btypes
            bill_results = HrmsPayrollModel.search_special_acct_bills(filters, btypes)
        elif action == 'UNDO_SUBMIT':
            show_search_panel = True
            searched_bills = True
            ok, msg = HrmsPayrollModel.undo_submit_acct_bill(request.form.get('target_bill_id'), session.get('user_id'))
            flash(msg, 'success' if ok else 'danger')
            bill_results = HrmsPayrollModel.search_special_acct_bills(filters, allowed_btypes)
        elif action == 'DELETE_BILL':
            show_search_panel = True
            searched_bills = True
            ok, msg = HrmsPayrollModel.delete_acct_bill_generic(request.form.get('target_bill_id'), ['Acct_Salloan_Gratuity_Bill'])
            flash(msg, 'success' if ok else 'danger')
            bill_results = HrmsPayrollModel.search_special_acct_bills(filters, allowed_btypes)
        elif action == 'DELETE_FILE':
            ok, msg = HrmsPayrollModel.delete_bill_uploaded_file(request.form.get('file_id'))
            flash(msg, 'success' if ok else 'danger')
            if filters.get('edit_bill_id'):
                return redirect(url_for(endpoint, edit_id=filters['edit_bill_id']))

    lookups = HrmsPayrollModel.get_special_acct_bill_lookups(filters, allowed_btypes)
    tabs, bc = _hrms_tabs(caption)
    return render_template(
        'payroll/loan_bill_live.html',
        heading='Marriage Loan Bill' if is_marriage else 'Loan/Advance Bill',
        caption=caption,
        endpoint=endpoint,
        is_marriage=is_marriage,
        filters=filters,
        lookups=lookups,
        bill_no_display=bill_no_display,
        is_submitted_edit=is_submitted_edit,
        selected_emps=selected_emps,
        uploaded_files=uploaded_files,
        bill_results=bill_results,
        searched_bills=searched_bills,
        show_search_panel=show_search_panel,
        hrms_tabs=tabs,
        hrms_breadcrumb=bc,
    )


@payroll_bp.route('/loan_advance_bill', methods=['GET', 'POST'])
def loan_advance_bill():
    return _render_loan_bill_live('Loan/Advance Bill Creation', 'payroll.loan_advance_bill', is_marriage=False)


@payroll_bp.route('/marriage_loan_bill', methods=['GET', 'POST'])
def marriage_loan_bill():
    return _render_loan_bill_live('Marriage Loan Bill Creation', 'payroll.marriage_loan_bill', is_marriage=True)


@payroll_bp.route('/loan_bill_print/<bill_id>/<kind>')
def loan_bill_print(bill_id, kind):
    det = HrmsPayrollModel.get_loan_bill_detail(bill_id)
    if not det:
        flash('Loan Bill not found.', 'danger')
        return redirect(url_for('payroll.loan_advance_bill'))
    m = det['master']
    ku = safe_str(kind, 20).upper()
    if ku == 'SCROLL':
        headers = ['S.No.', 'Emp Code', 'Employee Name', 'Bank Name', 'Account No.', 'Net Amount']
        rows = [[i + 1, e['empcode'], e['empname'], e['bank_name'], e['account_no'], f"{e['amount']:.2f}"] for i, e in enumerate(det['employees'])]
        title = f"{m['loan_type_name'].upper()} BANK SCROLL - {m['bill_no']}"
    else:
        headers = ['S.No.', 'Emp Code', 'Employee Name', 'Account No.', 'Total Amt', 'Inst. Amt', 'Installments', 'Int. Rate (%)']
        rows = [[i + 1, e['empcode'], e['empname'], e['account_no'], f"{e['amount']:.2f}", f"{e['installment_amt']:.2f}", e['installment'], f"{e['interest_rate']:.2f}"] for i, e in enumerate(det['employees'])]
        title = f"{m['loan_type_name'].upper()} BILL - {m['bill_no']}"
    return _export_pdf(
        f"loan_{ku.lower()}_{bill_id}.pdf", title,
        f"Bill Date: {m['bill_date']} | In Favour Of: {m['in_favour_of']}",
        {'Bill No.': m['bill_no'], 'Loan Type': m['loan_type_name'], 'Net Amount': f"{m['net_amt']:.2f}"},
        headers, rows, amount_in_words_value=m['net_amt'],
    )


@payroll_bp.route('/remuneration_bill', methods=['GET', 'POST'])
def remuneration_bill():
    now = datetime.now()
    filter_keys = (
        'budget_ddo_id', 'sub_dept_id', 'fund_id', 'scheme_id', 'emp_code', 'controlling_id',
        'emp_name', 'bill_ddo_id', 'bill_type_id', 'emp_dept_id', 'month', 'section_id',
        'year', 'bill_date', 'paid_month', 'paid_year',
        's_from_date', 's_to_date', 's_bill_type_id', 's_fin_id',
    )
    action = safe_str(request.form.get('action', ''), 30).upper() if request.method == 'POST' else ''
    if action in ('RESET', 'RESET_MAIN'):
        return redirect(url_for('payroll.remuneration_bill'))

    filters = {k: safe_str(request.values.get(k, ''), 120) for k in filter_keys}
    if not filters['bill_date']:
        filters['bill_date'] = now.strftime('%d/%m/%Y')
    if not filters['s_from_date']:
        filters['s_from_date'], filters['s_to_date'] = _default_fy_dates(now)
    if not filters['s_fin_id']:
        filters['s_fin_id'] = HrmsPayrollModel.get_active_fin_id()

    emp_rows = []
    searched_emps = False
    bill_rows = []
    searched_bills = False
    show_search_panel = False

    if request.method == 'POST':
        if action == 'SEARCH_EMP':
            emp_rows = HrmsPayrollModel.search_remuneration_employees(filters)
            searched_emps = True
        elif action == 'SAVE':
            checked_ids = set(request.form.getlist('emp_ids'))
            entries = []
            for eid in checked_ids:
                amt = request.form.get(f'amt_{eid}', '0')
                entries.append({'emp_id': eid, 'amount': amt})
            ok, _, msg = HrmsPayrollModel.save_remuneration_bill(filters, entries, session.get('user_id'))
            flash(msg, 'success' if ok else 'danger')
            emp_rows = HrmsPayrollModel.search_remuneration_employees(filters)
            searched_emps = True
        elif action == 'SEARCH_BILLS':
            show_search_panel = True
            searched_bills = True
            bill_rows = HrmsPayrollModel.search_remuneration_bills(filters)
        elif action == 'DELETE_BILL':
            show_search_panel = True
            searched_bills = True
            ok, msg = HrmsPayrollModel.delete_remuneration_bill(request.form.get('delete_bill_id'))
            flash(msg, 'success' if ok else 'danger')
            bill_rows = HrmsPayrollModel.search_remuneration_bills(filters)

    lookups = HrmsPayrollModel.get_remuneration_lookups(filters)
    tabs, bc = _hrms_tabs('Employee Remuneration Bill')
    return render_template(
        'payroll/remuneration_bill_live.html',
        heading='Employee Remuneration Bill',
        filters=filters,
        lookups=lookups,
        emp_rows=emp_rows,
        searched_emps=searched_emps,
        bill_rows=bill_rows,
        searched_bills=searched_bills,
        show_search_panel=show_search_panel,
        hrms_tabs=tabs,
        hrms_breadcrumb=bc,
    )


@payroll_bp.route('/education_allowance_bill', methods=['GET', 'POST'])
def education_allowance_bill():
    now = datetime.now()
    filter_keys = (
        'reissue_bill_id', 'budget_ddo_id', 'sub_dept_id', 'fund_id', 'scheme_id', 'soe_id',
        'bill_date', 'manual_bill_no', 'provision_id', 'sanction_by', 'vide_date', 'vide_no',
        'sub_voucher_no', 'in_favour_of', 'in_favour_of_it', 'bill_ddo_id', 'remarks', 'edit_bill_id',
        'emp_code', 'emp_name', 'emp_remarks', 'controlling_id', 'emp_ddo_id', 'dept_id',
        's_from_date', 's_to_date', 's_ddo_id', 's_sub_dept_id', 's_fund_id', 's_scheme_id',
        's_soe_id', 's_manual_bill', 's_bill_no', 's_bill_amt',
    )
    action = safe_str(request.form.get('action', ''), 30).upper() if request.method == 'POST' else ''
    if action == 'RESET':
        return redirect(url_for('payroll.education_allowance_bill'))

    filters = {k: safe_str(request.values.get(k, ''), 250) for k in filter_keys}
    sel_loc = safe_str(session.get('selected_loc'), 25)
    loc_ddo = safe_str(
        DB.fetch_scalar("SELECT TOP 1 fk_ddoid FROM DDO_Loc_Mapping WHERE fk_locid = ? ORDER BY pk_mapid", [sel_loc]) or '',
        25,
    ) if sel_loc else ''
    if not filters['budget_ddo_id']:
        filters['budget_ddo_id'] = 'VC-37'
    if not filters['sanction_by']:
        filters['sanction_by'] = loc_ddo or 'VC-37'
    if not filters['bill_ddo_id']:
        filters['bill_ddo_id'] = loc_ddo or 'VC-37'
    if request.method == 'GET' and not request.args.get('edit_id') and loc_ddo and not filters['s_ddo_id']:
        filters['s_ddo_id'] = loc_ddo
    if not filters['bill_date']:
        filters['bill_date'] = now.strftime('%d/%m/%Y')
    if not filters['s_from_date']:
        filters['s_from_date'], filters['s_to_date'] = _default_fy_dates(now)

    selected_emps = []
    child_rows = []
    uploaded_files = []
    bill_results = []
    searched_bills = False
    show_search_panel = False
    bill_no_display = ''
    is_submitted_edit = False

    edit_id = safe_str(request.args.get('edit_id', ''), 25)
    if edit_id and request.method == 'GET':
        det = HrmsPayrollModel.get_edu_bill_detail(edit_id)
        if det:
            m = det['master']
            filters.update({
                'edit_bill_id': m['id'], 'budget_ddo_id': m['budget_ddo_id'], 'sub_dept_id': m['sub_dept_id'],
                'fund_id': m['fund_id'], 'scheme_id': m['scheme_id'], 'soe_id': m['soe_id'],
                'bill_date': m['bill_date'], 'manual_bill_no': m['manual_bill_no'], 'provision_id': m['provision_id'],
                'sanction_by': m['sanction_by'], 'vide_date': m['vide_date'], 'vide_no': m['vide_no'],
                'sub_voucher_no': m['sub_voucher_no'], 'in_favour_of': m['in_favour_of'],
                'in_favour_of_it': m['in_favour_of_it'], 'bill_ddo_id': m['bill_ddo_id'], 'remarks': m['remarks'],
            })
            bill_no_display = m['bill_no']
            is_submitted_edit = bool(m.get('is_submit'))
            selected_emps = det['employees']
            child_rows = det['children']
            uploaded_files = det['files']

    if request.method == 'POST':
        if action == 'SAVE':
            ok, bid, msg = HrmsPayrollModel.save_edu_bill(request.form, session.get('user_id'))
            flash(msg, 'success' if ok else 'danger')
            if ok and bid:
                return redirect(url_for('payroll.education_allowance_bill', edit_id=bid))
        elif action == 'SEARCH_BILLS':
            show_search_panel = True
            searched_bills = True
            bill_results = HrmsPayrollModel.search_special_acct_bills(filters, [26])
        elif action == 'UNDO_SUBMIT':
            show_search_panel = True
            searched_bills = True
            ok, msg = HrmsPayrollModel.undo_submit_acct_bill(request.form.get('target_bill_id'), session.get('user_id'))
            flash(msg, 'success' if ok else 'danger')
            bill_results = HrmsPayrollModel.search_special_acct_bills(filters, [26])
        elif action == 'DELETE_BILL':
            show_search_panel = True
            searched_bills = True
            ok, msg = HrmsPayrollModel.delete_acct_bill_generic(
                request.form.get('target_bill_id'),
                ['sal_education_allowance_details', 'SAL_education_allowance_chiled_detail', 'ACCT_EDAIT_BillDetails'],
            )
            flash(msg, 'success' if ok else 'danger')
            bill_results = HrmsPayrollModel.search_special_acct_bills(filters, [26])

    lookups = HrmsPayrollModel.get_special_acct_bill_lookups(filters, [26])
    tabs, bc = _hrms_tabs('Education Allowance Bill')
    return render_template(
        'payroll/education_allowance_bill_live.html',
        heading='Education Allowance Bill',
        filters=filters,
        lookups=lookups,
        bill_no_display=bill_no_display,
        is_submitted_edit=is_submitted_edit,
        selected_emps=selected_emps,
        child_rows=child_rows,
        uploaded_files=uploaded_files,
        bill_results=bill_results,
        searched_bills=searched_bills,
        show_search_panel=show_search_panel,
        hrms_tabs=tabs,
        hrms_breadcrumb=bc,
    )


@payroll_bp.route('/edu_bill_print/<bill_id>/<kind>')
def edu_bill_print(bill_id, kind):
    det = HrmsPayrollModel.get_edu_bill_detail(bill_id)
    if not det:
        flash('Education Allowance Bill not found.', 'danger')
        return redirect(url_for('payroll.education_allowance_bill'))
    m = det['master']
    ku = safe_str(kind, 20).upper()
    if ku == 'IT':
        headers = ['S.No.', 'Emp Code', 'Parent Name', 'Child Name', 'Gross Amt', 'Income Tax']
        rows = [[i + 1, c['empcode'], c['parent_name'], c['child_name'], f"{c['total_amt']:.2f}", f"{c['income_tax']:.2f}"] for i, c in enumerate(det['children']) if c['income_tax'] > 0]
        if not rows:
            rows = [[1, '-', 'No Income Tax Deducted', '-', '0.00', '0.00']]
        title = f"EDUCATION ALLOWANCE INCOME TAX SCHEDULE - {m['bill_no']}"
    elif ku == 'BUDGET':
        headers = ['Bill No.', 'Bill Date', 'Gross Amount', 'Income Tax', 'Net Payable', 'In Favour Of']
        rows = [[m['bill_no'], m['bill_date'], f"{m['gross_amt']:.2f}", f"{m['tax_total']:.2f}", f"{m['net_amt']:.2f}", m['in_favour_of']]]
        title = f"EDUCATION ALLOWANCE BUDGET SUMMARY - {m['bill_no']}"
    else:
        headers = ['S.No.', 'Emp Code', 'Parent Name', 'Child Name', 'DOB', 'Class', 'School', 'Total', 'IT', 'Net']
        rows = [[i + 1, c['empcode'], c['parent_name'], c['child_name'], c['dob_child'], c['child_class'], c['school_name'], f"{c['total_amt']:.2f}", f"{c['income_tax']:.2f}", f"{c['net_amt']:.2f}"] for i, c in enumerate(det['children'])]
        title = f"EDUCATION ALLOWANCE BILL - {m['bill_no']}"
    return _export_pdf(
        f"edu_{ku.lower()}_{bill_id}.pdf", title,
        f"Bill Date: {m['bill_date']} | In Favour Of: {m['in_favour_of']}",
        {'Bill No.': m['bill_no'], 'Gross': f"{m['gross_amt']:.2f}", 'IT': f"{m['tax_total']:.2f}", 'Net': f"{m['net_amt']:.2f}"},
        headers, rows, landscape_mode=(ku not in ('IT', 'BUDGET')), amount_in_words_value=m['net_amt'],
    )


# ==============================================================================
# PART 3: ALL 20 PAYROLL REPORTS (WITH ALL LIVE REPORT TYPES + CRYSTAL PDF & EXCEL)
# ==============================================================================
@payroll_bp.route('/api/salary_report_bills')
def api_salary_report_bills():
    rows = HrmsPayrollModel.get_salary_report_bills(
        request.args.get('month', ''),
        request.args.get('year', ''),
        request.args.get('controlling_id', ''),
        request.args.get('ddo_id', ''),
        request.args.get('fund_id', ''),
        request.args.get('scheme_id', ''),
        request.args.get('salary_type', 'R'),
    )
    return jsonify(rows)


@payroll_bp.route('/salary_register')
@payroll_bp.route('/report_salary_slip_register')
def salary_register():
    filters = {k: safe_str(request.args.get(k, ''), 120) for k in (
        'emp_code', 'emp_name', 'controlling_id', 'ddo_id', 'nature_id', 'dept_id',
        'month', 'desig_id', 'year', 'fund_id', 'bill_id', 'scheme_id',
        'report_type', 'rows_per_page', 'salary_type', 'salary_no',
    )}
    filters['report_type'] = filters['report_type'] or 'Monthly Salary Slip'
    filters['salary_type'] = filters['salary_type'] or 'Regular Salary'
    filters['salary_no'] = filters['salary_no'] or '1'
    filters['rows_per_page'] = str(max(5, min(100, safe_int(filters['rows_per_page'], 30))))

    ran = request.args.get('run') == '1' or request.args.get('preview') == '1' or bool(request.args.get('export'))
    rows, eff_m, eff_y = ([], filters['month'], filters['year'])
    if ran:
        rows, eff_m, eff_y = HrmsPayrollModel.get_salary_slip_register_rows(filters)
        filters['month'], filters['year'] = str(eff_m or ''), str(eff_y or '')
    else:
        if not filters['controlling_id']:
            loc_ctrl, _ = _session_loc_defaults()
            if loc_ctrl:
                filters['controlling_id'] = loc_ctrl
        if not (filters['month'] and filters['year']):
            now_dt = datetime.now()
            filters['month'] = filters['month'] or str(now_dt.month)
            filters['year'] = filters['year'] or str(now_dt.year)

    month_names = {1: 'JANUARY', 2: 'FEBRUARY', 3: 'MARCH', 4: 'APRIL', 5: 'MAY', 6: 'JUNE',
                   7: 'JULY', 8: 'AUGUST', 9: 'SEPTEMBER', 10: 'OCTOBER', 11: 'NOVEMBER', 12: 'DECEMBER'}
    m_label = month_names.get(safe_int(filters['month'], 0), filters['month'])
    rt = filters['report_type']
    exp = (request.args.get('export') or '').lower()
    is_preview = request.args.get('preview') == '1'

    if is_preview or exp:
        # 1. Monthly Salary Slip / Monthly Salary Slip SchemeWise -> Exact Live SAL_SalarySlip_New.rpt PDF
        if rt in ('Monthly Salary Slip', 'Monthly Salary Slip SchemeWise') and exp != 'excel':
            slips = []
            for r in rows[:60]:
                mst, earns, deds = PayrollModel.get_employee_salary_slip(r['id'])
                if mst:
                    slips.append({'mst': mst, 'earnings': earns, 'deductions': deds, 'loans': mst.get('loans', [])})
            buf = generate_salary_slips_batch_pdf(slips, title=rt.upper())
            resp = make_response(buf.getvalue())
            resp.headers['Content-Type'] = 'application/pdf'
            resp.headers['Content-Disposition'] = 'inline; filename="SAL_SalarySlip_New.pdf"'
            return resp

        # 2. Pay Sheet Excel -> Multi-head Excel export matching live Monthly Salary Register heads
        if rt == 'Pay Sheet Excel' or exp == 'excel':
            e_cols, d_cols, hmap = HrmsPayrollModel.get_pay_sheet_detailed_matrix(rows)
            headers = ['S.No.', 'ECR / Page No.', 'Emp. No.', 'Emp. Name', 'Designation', 'Scheme']
            headers += [n for _, n in e_cols] + ['TOTAL EARNING']
            headers += [n for _, n in d_cols] + ['TOTAL DEDUCT', 'NETPAY', 'Bank A/C']
            xrows = []
            for i, r in enumerate(rows):
                hm = hmap.get(r['id'], {})
                ecr_disp = f"{r.get('ecrno', '')}/{r.get('ecrpageno', '')}".strip()
                if ecr_disp == '/':
                    ecr_disp = ''
                xr = [i + 1, ecr_disp, r['empcode'], r['empname'], r['designation'], r['scheme_label']]
                xr += [int(round(hm.get(hid, 0.0))) if hm.get(hid, 0.0) else '' for hid, _ in e_cols] + [int(round(r['gross']))]
                xr += [int(round(hm.get(hid, 0.0))) if hm.get(hid, 0.0) else '' for hid, _ in d_cols]
                xr += [int(round(r['deductions'])), int(round(r['net_pay'])), r['bankacno']]
                xrows.append(xr)
            return _export_excel(f"MonthlySalaryBillExport_{m_label}_{filters['year']}.xlsx", headers, xrows)

        # 3. Pay Bill (Live HTML Monthly Salary Register: SAL_SalaryRegister_View.aspx)
        if rt == 'Pay Bill' and exp != 'pdf':
            e_cols, d_cols, hmap = HrmsPayrollModel.get_pay_sheet_detailed_matrix(rows)
            scheme_map = {}
            for r in rows:
                scheme_map.setdefault(r.get('scheme_label') or 'Unmapped Scheme', []).append(r)
            scheme_groups = list(scheme_map.items()) or [('', [])]
            return render_template(
                'payroll/salary_register_paybill_live.html',
                month_label=m_label,
                month_title=m_label.title(),
                year=filters['year'],
                today_str=datetime.now().strftime('%d/%m/%Y'),
                salary_type=filters['salary_type'],
                rows=rows,
                scheme_groups=scheme_groups,
                e_cols=e_cols,
                d_cols=d_cols,
                hmap=hmap,
                rows_per_page=safe_int(filters['rows_per_page'], 30),
                filters=filters,
            )

        # 4. Pay Sheet / Pay Sheet SchemeWise / Pay Bill PDF -> Exact Live Dynamic-Head A3 Landscape PDF
        e_cols, d_cols, hmap = HrmsPayrollModel.get_pay_sheet_detailed_matrix(rows)
        ps_meta = {
            'month_label': m_label,
            'year': filters['year'],
            'bill_no': rows[0].get('bill_no', '0') if rows else '0',
        }
        pdf_buf = build_pay_sheet_live_pdf(rows, e_cols, d_cols, hmap, ps_meta)
        resp = make_response(pdf_buf.getvalue())
        resp.headers['Content-Type'] = 'application/pdf'
        resp.headers['Content-Disposition'] = f'inline; filename="Monthly_Salary_Register_{m_label}_{filters["year"]}.pdf"'
        return resp

    lookups = HrmsPayrollModel.get_lookups()
    lookups['ddos_filtered'] = HrmsPayrollModel.get_ddos_by_controlling(filters['controlling_id']) if filters['controlling_id'] else lookups['ddos']
    lookups['depts_filtered'] = HrmsPayrollModel.get_ddo_mapped_departments(filters['ddo_id']) if filters['ddo_id'] else lookups['departments']
    lookups['schemes_filtered'] = HrmsPayrollModel.get_scheme_codes(filters['fund_id']) if filters['fund_id'] else []
    lookups['bills_filtered'] = HrmsPayrollModel.get_salary_report_bills(
        filters['month'], filters['year'], filters['controlling_id'], filters['ddo_id'], filters['fund_id'], filters['scheme_id']
    )
    tabs, bc = _hrms_tabs('Salary Slip / Register Reports')
    return render_template(
        'payroll/salary_slip_register_live.html',
        heading='Salary Reports (Salary Slip/Register)',
        filters=filters,
        rows=rows,
        ran=ran,
        lookups=lookups,
        hrms_tabs=tabs,
        hrms_breadcrumb=bc,
    )


@payroll_bp.route('/salary_slip')
def salary_slip():
    sal_id = safe_str(request.args.get('sal_id'), 30)
    if not sal_id:
        rec = PayrollModel.get_salary_records(emp_id=session.get('emp_id'), limit=1)
        sal_id = rec[0]['id'] if rec else ''
    mst, earnings, deductions = PayrollModel.get_employee_salary_slip(sal_id) if sal_id else (None, [], [])
    if (request.args.get('export') or '').lower() == 'pdf' and mst:
        buf = generate_salary_slips_batch_pdf([{'mst': mst, 'earnings': earnings, 'deductions': deductions}])
        resp = make_response(buf.getvalue())
        resp.headers['Content-Type'] = 'application/pdf'
        resp.headers['Content-Disposition'] = f'inline; filename="salary_slip_{sal_id}.pdf"'
        return resp
    tabs, bc = _hrms_tabs('Salary Slip / Register Reports')
    return render_template('payroll/salary_slip.html', mst=mst, earnings=earnings, deductions=deductions,
                           page_title='Employee Monthly Salary Slip', hrms_tabs=tabs, hrms_breadcrumb=bc)


@payroll_bp.route('/api/deduction_heads_by_type')
def api_deduction_heads_by_type():
    return jsonify(HrmsPayrollModel.get_deduction_heads_by_type(request.args.get('deduction_type', '')))


@payroll_bp.route('/deductions_pay_sheet')
@payroll_bp.route('/report_deductions')
def deductions_pay_sheet():
    filters = {k: safe_str(request.args.get(k, ''), 120) for k in (
        'emp_code', 'emp_name', 'controlling_id', 'ddo_id', 'bank_id', 'dept_id',
        'month', 'year', 'fund_id', 'scheme_id', 'deduction_type', 'class_id',
        'head_id', 'bill_id', 'bill_type', 'suppress_zero',
    )}
    filters['bill_type'] = 'S' if filters['bill_type'].upper() in ('S', 'STOP SALARY BILL') else 'R'
    ded_types = [
        ('L', 'LOAN'), ('A', 'ADVANCE'), ('I', 'INSURANCE'), ('O', 'Other Deduction'),
        ('T', 'Income Tax'), ('G', 'GPF'), ('C', 'CPF'), ('P', 'NPS'),
    ]
    label_map = dict(ded_types)
    ran = request.args.get('run') == '1' or bool(request.args.get('export'))
    if ran:
        filters['suppress_zero'] = '1' if ('1' in request.args.getlist('suppress_zero')) else '0'
    else:
        filters['suppress_zero'] = '1'
    rows, eff_m, eff_y, dt_code = ([], filters['month'], filters['year'], filters['deduction_type'] or '')
    if ran:
        rows, eff_m, eff_y, dt_code = HrmsPayrollModel.get_deduction_report_live(filters)
        filters['month'], filters['year'], filters['deduction_type'] = str(eff_m or ''), str(eff_y or ''), dt_code

    month_names = {1: 'JANUARY', 2: 'FEBRUARY', 3: 'MARCH', 4: 'APRIL', 5: 'MAY', 6: 'JUNE',
                   7: 'JULY', 8: 'AUGUST', 9: 'SEPTEMBER', 10: 'OCTOBER', 11: 'NOVEMBER', 12: 'DECEMBER'}
    m_label = month_names.get(safe_int(filters['month'], 0), filters['month'])
    ded_label = label_map.get(dt_code, dt_code)
    ref_col = 'PAN No.' if dt_code == 'T' else ('Loan ID' if dt_code in ('L', 'A') else ('Policy No.' if dt_code == 'I' else 'PF / GPF No.'))
    tot_amt = sum(float(r['amount'] or 0) for r in rows)

    exp = (request.args.get('export') or '').lower()
    if exp == 'excel':
        if dt_code in ('L', 'A'):
            headers = ['S.No.', 'Emp Code', 'Employee Name', 'Designation', 'Department', 'DDO', 'Loan ID', 'Loan Head', 'Loan Amt', 'Inst. Amt', 'Balance']
            xrows = [[i + 1, r['empcode'], r['empname'], r['designation'], r['department'], r['ddo'], r['ref_no'], r['head_name'], f"{r['extra_amt']:.2f}", f"{r['amount']:.2f}", f"{r['balance_amt']:.2f}"] for i, r in enumerate(rows)]
        else:
            headers = ['S.No.', 'Emp Code', 'Employee Name', 'Designation', 'Department', 'DDO', ref_col, 'Deduction Head', 'Amount (Rs.)']
            xrows = [[i + 1, r['empcode'], r['empname'], r['designation'], r['department'], r['ddo'], r['ref_no'], r['head_name'], f"{r['amount']:.2f}"] for i, r in enumerate(rows)]
        return _export_excel(f"deductions_{ded_label.lower().replace(' ', '_')}_{m_label}_{filters['year']}.xlsx", headers, xrows)

    if exp == 'pdf':
        vmode, vrows, vmeta = HrmsPayrollModel.get_deduction_voucher_data(filters)
        if vmode == 'G':
            pdf_buf = build_gpf_voucher_pdf(vrows, vmeta, pf_label='GPF')
        elif vmode == 'C':
            pdf_buf = build_gpf_voucher_pdf(vrows, vmeta, pf_label='CPF')
        elif vmode == 'P':
            pdf_buf = build_nps_voucher_pdf(vrows, vmeta)
        elif vmode == 'T':
            pdf_buf = build_it_deduction_bill_pdf(vrows, vmeta)
        elif vmode == 'LIC':
            pdf_buf = build_lic_voucher_pdf(vrows, vmeta)
        elif vmode in ('GSLIS', 'LICENCE', 'LOAN', 'OTHER'):
            pdf_buf = build_five_col_deduction_pdf(vrows, vmeta, mode=vmode)
        else:
            pdf_buf = build_five_col_deduction_pdf(vrows, vmeta, mode='OTHER')
        resp = make_response(pdf_buf.getvalue())
        resp.headers['Content-Type'] = 'application/pdf'
        resp.headers['Content-Disposition'] = f'inline; filename="deductions_{ded_label.lower().replace(" ", "_")}_{m_label}_{filters["year"]}.pdf"'
        return resp

    lookups = HrmsPayrollModel.get_lookups()
    lookups['ddos_filtered'] = HrmsPayrollModel.get_ddos_by_controlling(filters['controlling_id']) if filters['controlling_id'] else lookups['ddos']
    lookups['depts_filtered'] = HrmsPayrollModel.get_ddo_mapped_departments(filters['ddo_id']) if filters['ddo_id'] else lookups['departments']
    lookups['schemes_filtered'] = HrmsPayrollModel.get_scheme_codes(filters['fund_id']) if filters['fund_id'] else []
    lookups['ded_heads_filtered'] = HrmsPayrollModel.get_deduction_heads_by_type(filters['deduction_type'])
    lookups['bills_filtered'] = HrmsPayrollModel.get_salary_report_bills(
        filters['month'], filters['year'], filters['controlling_id'], filters['ddo_id'], filters['fund_id'], filters['scheme_id'], filters['bill_type']
    )
    tabs, bc = _hrms_tabs('Deductions Details')
    return render_template(
        'payroll/deductions_report_live.html',
        heading='Deductions Details',
        filters=filters,
        ded_types=ded_types,
        ded_type_label=ded_label,
        month_label=m_label,
        ref_col_label=ref_col,
        rows=rows,
        tot_amt=tot_amt,
        ran=ran,
        lookups=lookups,
        hrms_tabs=tabs,
        hrms_breadcrumb=bc,
    )


@payroll_bp.route('/report_bank_statement')
def report_bank_statement():
    filters = {k: safe_str(request.args.get(k, ''), 120) for k in (
        'emp_code', 'manual_emp_code', 'emp_name', 'controlling_id', 'loc_id',
        'ddo_id', 'desig_id', 'dept_id', 'nature_id', 'bank_id',
        'month', 'year', 'fund_id', 'scheme_id', 'report_type',
        'suppress_zero', 'bill_type', 'bill_id',
    )}
    filters['report_type'] = filters['report_type'] or '1'
    filters['bill_type'] = 'S' if filters['bill_type'].upper() in ('S', 'STOP SALARY BILL') else 'R'
    ran = request.args.get('run') == '1' or bool(request.args.get('export'))
    rows, eff_m, eff_y = ([], filters['month'], filters['year'])
    if ran:
        rows, eff_m, eff_y = HrmsPayrollModel.get_bank_statement_live(filters)
        filters['month'], filters['year'] = str(eff_m or ''), str(eff_y or '')

    month_names = {1: 'JANUARY', 2: 'FEBRUARY', 3: 'MARCH', 4: 'APRIL', 5: 'MAY', 6: 'JUNE',
                   7: 'JULY', 8: 'AUGUST', 9: 'SEPTEMBER', 10: 'OCTOBER', 11: 'NOVEMBER', 12: 'DECEMBER'}
    m_label = month_names.get(safe_int(filters['month'], 0), filters['month'])
    tot_net = sum(float(r['net_pay'] or 0) for r in rows)

    exp = (request.args.get('export') or '').lower()
    if exp == 'excel':
        xbuf = build_bank_file_excel(rows, m_label, filters['year'])
        return send_file(
            xbuf,
            as_attachment=True,
            download_name=f"BankFile_{m_label}_{filters['year']}.xlsx",
            mimetype='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',
        )

    if exp == 'pdf':
        pdf_buf = build_bank_scroll_pdf(rows, m_label, filters['year'], is_arrear=False)
        resp = make_response(pdf_buf.getvalue())
        resp.headers['Content-Type'] = 'application/pdf'
        resp.headers['Content-Disposition'] = f'inline; filename="Bank_Scroll_{m_label}_{filters["year"]}.pdf"'
        return resp

    lookups = HrmsPayrollModel.get_lookups()
    lookups['ddos_filtered'] = HrmsPayrollModel.get_ddos_by_controlling(filters['controlling_id']) if filters['controlling_id'] else []
    lookups['depts_filtered'] = HrmsPayrollModel.get_ddo_mapped_departments(filters['ddo_id']) if filters['ddo_id'] else []
    lookups['schemes_filtered'] = HrmsPayrollModel.get_scheme_codes(filters['fund_id']) if filters['fund_id'] else HrmsPayrollModel.get_scheme_codes('')
    lookups['bills_filtered'] = HrmsPayrollModel.get_salary_report_bills(
        filters['month'], filters['year'], filters['controlling_id'], filters['ddo_id'], filters['fund_id'], filters['scheme_id'], filters['bill_type']
    )
    tabs, bc = _hrms_tabs('Bank Statement')
    return render_template(
        'payroll/bank_statement_live.html',
        heading='Bank Statement',
        filters=filters,
        month_label=m_label,
        rows=rows,
        tot_net=tot_net,
        ran=ran,
        lookups=lookups,
        hrms_tabs=tabs,
        hrms_breadcrumb=bc,
    )


@payroll_bp.route('/report_month_year_register')
def report_month_year_register():
    filters = {k: safe_str(request.args.get(k, ''), 120) for k in (
        'emp_code', 'manual_emp_code', 'emp_name', 'controlling_id', 'loc_id',
        'ddo_id', 'desig_id', 'dept_id', 'nature_id', 'city_id', 'class_id',
        'fund_id', 'scheme_id', 'pf_type', 'from_month', 'to_month',
        'from_year', 'to_year', 'report_type', 'rows_per_page',
    )}
    rt_map = {'0': 'Salary Register', '1': 'IT Register', '2': 'Salary Statement',
              'Salary Register': '0', 'IT Register': '1', 'Salary Statement': '2'}
    if filters['report_type'] in ('Salary Register', 'IT Register', 'Salary Statement'):
        filters['report_type'] = rt_map[filters['report_type']]
    filters['report_type'] = filters['report_type'] if filters['report_type'] in ('0', '1', '2') else '0'
    per_page = max(5, min(200, safe_int(filters['rows_per_page'], 20)))
    filters['rows_per_page'] = str(per_page)
    rt_label = rt_map[filters['report_type']]

    ran = request.args.get('run') == '1' or bool(request.args.get('export'))
    rows = []
    if ran:
        rows, fm, tm, fyr, tyr = HrmsPayrollModel.get_month_year_register_live(filters)
        filters['from_month'], filters['to_month'], filters['from_year'], filters['to_year'] = str(fm), str(tm), str(fyr), str(tyr)
    else:
        _, fm, tm, fyr, tyr = HrmsPayrollModel.get_month_year_register_live({'emp_code': '__NONE__'})
        filters['from_month'] = filters['from_month'] or str(fm)
        filters['to_month'] = filters['to_month'] or str(tm)
        filters['from_year'] = filters['from_year'] or str(fyr)
        filters['to_year'] = filters['to_year'] or str(tyr)

    if filters['report_type'] == '1':
        headers = ['S.No.', 'Emp Code', 'Employee Name', 'PAN No', 'Month/Year', 'Gross', 'Income Tax', 'Prof. Tax']
        grid_rows = [[i + 1, r['empcode'], r['empname'], r['panno'], f"{r['fk_monthId']}/{r['fk_yearId']}", f"{r['gross']:.2f}", f"{r['it_amt']:.2f}", f"{r['pt_amt']:.2f}"] for i, r in enumerate(rows)]
        tot_it = sum(r['it_amt'] for r in rows)
        totals = ['', '', 'GRAND TOTAL', '', f'{len(rows)} Rows', f"{sum(r['gross'] for r in rows):.2f}", f'{tot_it:.2f}', f"{sum(r['pt_amt'] for r in rows):.2f}"]
        words_val = tot_it
    else:
        headers = ['S.No.', 'Emp Code', 'Employee Name', 'Department', 'Month/Year', 'Basic', 'Gross', 'IT', 'Deductions', 'Net Pay']
        grid_rows = [[i + 1, r['empcode'], r['empname'], r['department'], f"{r['fk_monthId']}/{r['fk_yearId']}", f"{r['basic']:.2f}", f"{r['gross']:.2f}", f"{r['it_amt']:.2f}", f"{r['deductions']:.2f}", f"{r['net_pay']:.2f}"] for i, r in enumerate(rows)]
        tot_net = sum(r['net_pay'] for r in rows)
        totals = ['', '', 'GRAND TOTAL', '', f'{len(rows)} Rows', f"{sum(r['basic'] for r in rows):.2f}", f"{sum(r['gross'] for r in rows):.2f}", f"{sum(r['it_amt'] for r in rows):.2f}", f"{sum(r['deductions'] for r in rows):.2f}", f'{tot_net:.2f}']
        words_val = tot_net

    exp = (request.args.get('export') or '').lower()
    if exp == 'html':
        if filters['report_type'] == '1':
            it_data = HrmsPayrollModel.get_quarterly_it_statement_data(filters)
            return render_template(
                'payroll/quarterly_it_statement_live.html',
                it_data=it_data,
                pdf_url=url_for('payroll.report_month_year_register', run=1, export='pdf', **filters),
                back_url=url_for('payroll.report_month_year_register', **filters),
            )
        ydata = HrmsPayrollModel.get_yearly_salary_register_html_data(filters)
        return render_template(
            'payroll/yearly_salary_register_live.html',
            back_url=url_for('payroll.report_month_year_register'),
            **ydata,
        )
    if exp == 'excel':
        return _export_excel(f"month_year_{rt_label.lower().replace(' ', '_')}.xlsx", headers, grid_rows)
    if exp == 'pdf':
        if filters['report_type'] == '2':
            stmt_data = HrmsPayrollModel.get_yearly_salary_statement_data(filters)
            pdf_buf = build_yearly_salary_statement_pdf(stmt_data)
            resp = make_response(pdf_buf.getvalue())
            resp.headers['Content-Type'] = 'application/pdf'
            resp.headers['Content-Disposition'] = f'inline; filename="Salary_Register_Arrear_Wise_{stmt_data["year_label"]}.pdf"'
            return resp
        if filters['report_type'] == '1':
            it_data = HrmsPayrollModel.get_quarterly_it_statement_data(filters)
            pdf_buf = build_quarterly_it_statement_pdf(it_data)
            resp = make_response(pdf_buf.getvalue())
            resp.headers['Content-Type'] = 'application/pdf'
            resp.headers['Content-Disposition'] = 'inline; filename="Quarterly_IT_Statement.pdf"'
            return resp
        return _export_pdf(
            f"month_year_{rt_label.lower().replace(' ', '_')}.pdf",
            f"MONTH / YEAR WISE — {rt_label.upper()}",
            f"Period: {filters['from_month']}/{filters['from_year']} to {filters['to_month']}/{filters['to_year']}",
            {'Report Type': rt_label, 'Period': f"{filters['from_month']}/{filters['from_year']} - {filters['to_month']}/{filters['to_year']}", 'PF Type': filters['pf_type'] or 'All'},
            headers, grid_rows, totals_row=totals, landscape_mode=True, amount_in_words_value=words_val,
        )

    page = max(1, safe_int(request.args.get('page'), 1))
    pagination, page_range = _paginate_meta(page, per_page, len(grid_rows))
    start = (page - 1) * per_page
    page_rows = grid_rows[start:start + per_page]

    lookups = HrmsPayrollModel.get_lookups()
    lookups['ddos_filtered'] = HrmsPayrollModel.get_ddos_by_controlling(filters['controlling_id']) if filters['controlling_id'] else []
    lookups['depts_filtered'] = HrmsPayrollModel.get_ddo_mapped_departments(filters['ddo_id']) if filters['ddo_id'] else lookups['departments']
    lookups['schemes_filtered'] = HrmsPayrollModel.get_scheme_codes(filters['fund_id']) if filters['fund_id'] else HrmsPayrollModel.get_scheme_codes('')
    tabs, bc = _hrms_tabs('Month/Year Wise Register')
    return render_template(
        'payroll/month_year_register_live.html',
        heading='Month/Year Wise Register',
        filters=filters,
        report_type_label=rt_label,
        cols=headers,
        page_rows=page_rows,
        rows=rows,
        total_count=len(grid_rows),
        pagination=pagination,
        page_range=page_range,
        ran=ran,
        lookups=lookups,
        hrms_tabs=tabs,
        hrms_breadcrumb=bc,
    )


@payroll_bp.route('/monthly_salary_status')
@payroll_bp.route('/report_monthly_salary_status')
def monthly_salary_status():
    m = safe_int(request.args.get('month'), 0)
    y = safe_int(request.args.get('year'), 0)
    view_mode = safe_str(request.args.get('view_mode'), 20).lower() or ('graph' if request.args.get('graph') else 'report')
    ran = request.args.get('run') == '1' or bool(request.args.get('export')) or bool(request.args.get('graph'))
    rows, eff_m, eff_y = HrmsPayrollModel.get_monthly_status_report(m, y, is_arrear=False)
    month_names = {1: 'JANUARY', 2: 'FEBRUARY', 3: 'MARCH', 4: 'APRIL', 5: 'MAY', 6: 'JUNE',
                   7: 'JULY', 8: 'AUGUST', 9: 'SEPTEMBER', 10: 'OCTOBER', 11: 'NOVEMBER', 12: 'DECEMBER'}
    m_label = month_names.get(safe_int(eff_m, 0), str(eff_m or ''))
    tot_emp = sum(int(r.get('total_emp') or 0) for r in rows)
    tot_proc = sum(int(r.get('processed') or 0) for r in rows)
    tot_amt = sum(float(r.get('amount_paid') or 0) for r in rows)
    tot_pend = sum(int(r.get('pending') or 0) for r in rows)
    tot_gross = sum(float(r.get('gross_total') or 0) for r in rows)
    tot_ded = sum(float(r.get('ded_total') or 0) for r in rows)
    tot_net = tot_amt
    tot_locked = sum(int(r.get('locked_count') or 0) for r in rows)
    headers = ['S.No.', 'Code', 'DDO', 'Total Employee', 'Salary Processed', 'Amount Paid', 'Pending']
    grid_rows = [[i + 1, r.get('code', ''), r['ddo'], int(r.get('total_emp') or 0), int(r.get('processed') or 0), f"{float(r.get('amount_paid') or 0):.2f}", int(r.get('pending') or 0)] for i, r in enumerate(rows)]
    totals = ['', '', 'Grand Total:', tot_emp, tot_proc, f'{tot_amt:.2f}', tot_pend]

    exp = (request.args.get('export') or '').lower()
    if exp == 'excel':
        return _export_excel(f'monthly_salary_status_{m_label}_{eff_y}.xlsx', headers, grid_rows + [totals])
    if exp == 'pdf':
        pdf_buf = build_monthly_status_pdf(rows, m_label, eff_y, is_arrear=False)
        resp = make_response(pdf_buf.getvalue())
        resp.headers['Content-Type'] = 'application/pdf'
        resp.headers['Content-Disposition'] = f'inline; filename="Monthly_Salary_Status_Report_{m_label}_{eff_y}.pdf"'
        return resp
    tabs, bc = _hrms_tabs('Monthly Salary Status Report')
    return render_template(
        'payroll/monthly_salary_status_live.html',
        heading='Monthly Salary Status Report',
        filters={'month': str(eff_m or ''), 'year': str(eff_y or ''), 'view_mode': view_mode},
        month_label=m_label,
        rows=rows if ran else [],
        tot_emp=tot_emp, tot_proc=tot_proc, tot_amt=tot_amt, tot_pend=tot_pend,
        tot_gross=tot_gross, tot_ded=tot_ded, tot_net=tot_net, tot_locked=tot_locked,
        ran=ran,
        lookups=HrmsPayrollModel.get_lookups(),
        hrms_tabs=tabs,
        hrms_breadcrumb=bc,
    )


@payroll_bp.route('/report_gross_classwise')
def report_gross_classwise():
    filters = {k: safe_str(request.args.get(k, ''), 120) for k in (
        'class_id', 'controlling_id', 'ddo_id', 'desig_id', 'dept_id',
        'from_month', 'to_month', 'from_year', 'to_year', 'report_type',
    )}
    filters['report_type'] = filters['report_type'] if filters['report_type'] in ('Excel', 'PDF') else 'Excel'
    ran = request.args.get('run') == '1' or bool(request.args.get('export'))
    rows, fm, tm, fyr, tyr = HrmsPayrollModel.get_gross_classwise_live(filters)
    filters['from_month'] = filters['from_month'] or str(fm)
    filters['to_month'] = filters['to_month'] or str(tm)
    filters['from_year'] = filters['from_year'] or str(fyr)
    filters['to_year'] = filters['to_year'] or str(tyr)

    tot_emp = sum(int(r['emp_count'] or 0) for r in rows)
    tot_rows = sum(int(r['salary_rows'] or 0) for r in rows)
    tot_basic = sum(float(r['total_basic'] or 0) for r in rows)
    tot_da = sum(float(r.get('total_da') or 0) for r in rows)
    tot_gross = sum(float(r['total_gross'] or 0) for r in rows)
    tot_ded = sum(float(r['total_ded'] or 0) for r in rows)
    tot_net = sum(float(r['total_net'] or 0) for r in rows)
    headers = ['Class Name', 'No. Of Employees', 'Month', 'Year', 'Basic', 'DA', 'Gross Total']
    grid_rows = [[r['class_name'], r['emp_count'], r.get('fk_monthId', fm), r.get('fk_yearId', fyr), f"{r['total_basic']:.2f}", f"{float(r.get('total_da') or 0):.2f}", f"{r['total_gross']:.2f}"] for r in rows]
    totals = ['GRAND TOTAL', tot_emp, '', '', f'{tot_basic:.2f}', f'{tot_da:.2f}', f'{tot_gross:.2f}']

    exp = (request.args.get('export') or '').lower()
    if exp == 'excel':
        xbuf = build_gross_classwise_excel(rows, filters['from_month'], filters['from_year'], filters['to_month'], filters['to_year'])
        return send_file(
            xbuf,
            as_attachment=True,
            download_name='ClassWiseSalary.xlsx',
            mimetype='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',
        )
    if exp == 'pdf':
        return _export_pdf(
            'gross_salary_classwise.pdf', 'GROSS SALARY CLASS WISE REPORT',
            f"Class Wise Gross Salary From {filters['from_month']} - {filters['from_year']} To {filters['to_month']} - {filters['to_year']}",
            {'Period': f"{filters['from_month']}/{filters['from_year']} - {filters['to_month']}/{filters['to_year']}"},
            headers, grid_rows, totals_row=totals, landscape_mode=False, amount_in_words_value=tot_gross,
        )
    lookups = HrmsPayrollModel.get_lookups()
    lookups['ddos_filtered'] = HrmsPayrollModel.get_ddos_by_controlling(filters['controlling_id']) if filters['controlling_id'] else []
    lookups['depts_filtered'] = HrmsPayrollModel.get_ddo_mapped_departments(filters['ddo_id']) if filters['ddo_id'] else []
    tabs, bc = _hrms_tabs('Gross Salary Class Wise Report')
    return render_template(
        'payroll/gross_salary_classwise_live.html',
        heading='Gross Salary Class Wise Report',
        filters=filters,
        rows=rows if ran else [],
        tot_emp=tot_emp, tot_rows=tot_rows, tot_basic=tot_basic, tot_da=tot_da, tot_gross=tot_gross, tot_ded=tot_ded, tot_net=tot_net,
        ran=ran,
        lookups=lookups,
        hrms_tabs=tabs,
        hrms_breadcrumb=bc,
    )


@payroll_bp.route('/api/arrear_report_bills')
def api_arrear_report_bills():
    rows = HrmsPayrollModel.get_arrear_report_bills(
        request.args.get('month', ''),
        request.args.get('year', ''),
        request.args.get('controlling_id', ''),
        request.args.get('fund_id', ''),
        request.args.get('arrear_type', ''),
    )
    return jsonify(rows)


@payroll_bp.route('/report_arrear')
def report_arrear():
    filters = {k: safe_str(request.args.get(k, ''), 120) for k in (
        'emp_code', 'emp_name', 'controlling_id', 'fund_id',
        'arrear_type', 'month', 'report_type', 'year', 'bill_id', 'suppress',
    )}
    report_types = [
        ('6', 'Due Drawn Report'), ('10', 'Consolidated Report'),
        ('12', 'GPF Deduction'), ('13', 'CPF Deduction'),
        ('14', 'NPS Deduction'), ('15', 'IT Statement'), ('17', 'Recovery'),
    ]
    rt_label_map = dict(report_types)
    lbl_to_code = {v: k for k, v in report_types}
    if filters['report_type'] in lbl_to_code:
        filters['report_type'] = lbl_to_code[filters['report_type']]
    filters['report_type'] = filters['report_type'] if filters['report_type'] in rt_label_map else '6'
    filters['arrear_type'] = 'I' if filters['arrear_type'].upper() in ('I', 'OTHER ARREAR') else 'D'
    at_label = 'Other Arrear' if filters['arrear_type'] == 'I' else 'DA Arrear'
    rt_label = rt_label_map[filters['report_type']]

    ran = request.args.get('run') == '1' or bool(request.args.get('export'))
    rows, eff_m, eff_y = ([], filters['month'], filters['year'])
    if ran:
        rows, eff_m, eff_y = HrmsPayrollModel.get_arrear_report_live(filters)
        filters['month'], filters['year'] = str(eff_m or ''), str(eff_y or '')
    else:
        if not filters['controlling_id']:
            loc_ctrl, _ = _session_loc_defaults()
            if loc_ctrl:
                filters['controlling_id'] = loc_ctrl

    month_names = {1: 'JANUARY', 2: 'FEBRUARY', 3: 'MARCH', 4: 'APRIL', 5: 'MAY', 6: 'JUNE',
                   7: 'JULY', 8: 'AUGUST', 9: 'SEPTEMBER', 10: 'OCTOBER', 11: 'NOVEMBER', 12: 'DECEMBER'}
    m_label = month_names.get(safe_int(filters['month'], 0), filters['month'])

    if filters['report_type'] == '15':
        headers = ['S.No.', 'Emp Code', 'Employee Name', 'PAN No.', 'Department', 'Period', 'Gross Arrear', 'Income Tax (TDS)', 'Net Pay']
        grid_rows = [[i+1, r['empcode'], r['empname'], r['panno'], r['department'], f"{r['fromdate']} - {r['todate']}", f"{r['gross']:.2f}", f"{r['it_amt']:.2f}", f"{r['net_pay']:.2f}"] for i, r in enumerate(rows)]
        tot_it = sum(r['it_amt'] for r in rows)
        totals = ['', '', 'GRAND TOTAL', '', f'{len(rows)} Emp.', '', f"{sum(r['gross'] for r in rows):.2f}", f"{tot_it:.2f}", f"{sum(r['net_pay'] for r in rows):.2f}"]
        words_val = tot_it
    elif filters['report_type'] in ('12', '13', '14'):
        headers = ['S.No.', 'Emp Code', 'Employee Name', 'PF / GPF No.', 'Department', 'Period', 'Gross Arrear', 'PF / NPS Ded.', 'Net Pay']
        grid_rows = [[i+1, r['empcode'], r['empname'], r['pf_no'], r['department'], f"{r['fromdate']} - {r['todate']}", f"{r['gross']:.2f}", f"{r['tot_nps']:.2f}", f"{r['net_pay']:.2f}"] for i, r in enumerate(rows)]
        tot_pf = sum(r['tot_nps'] for r in rows)
        totals = ['', '', 'GRAND TOTAL', '', f'{len(rows)} Emp.', '', f"{sum(r['gross'] for r in rows):.2f}", f"{tot_pf:.2f}", f"{sum(r['net_pay'] for r in rows):.2f}"]
        words_val = tot_pf
    else:
        headers = ['S.No.', 'Emp Code', 'Employee Name', 'Department', 'From - To', 'Gross', 'NPS/PF', 'IT', 'Deductions', 'Net Pay']
        grid_rows = [[i+1, r['empcode'], r['empname'], r['department'], f"{r['fromdate']} - {r['todate']}", f"{r['gross']:.2f}", f"{r['tot_nps']:.2f}", f"{r['it_amt']:.2f}", f"{r['deductions']:.2f}", f"{r['net_pay']:.2f}"] for i, r in enumerate(rows)]
        tot_net = sum(r['net_pay'] for r in rows)
        totals = ['', '', 'GRAND TOTAL', f'{len(rows)} Records', '', f"{sum(r['gross'] for r in rows):.2f}", f"{sum(r['tot_nps'] for r in rows):.2f}", f"{sum(r['it_amt'] for r in rows):.2f}", f"{sum(r['deductions'] for r in rows):.2f}", f"{tot_net:.2f}"]
        words_val = tot_net

    exp = (request.args.get('export') or '').lower()
    if exp == 'html':
        dd_data = HrmsPayrollModel.get_arrear_due_drawn_monthwise_data(filters)
        return render_template(
            'payroll/arrear_due_drawn_live.html',
            data=dd_data,
            pdf_url=url_for('payroll.report_arrear', run=1, export='pdf', **filters),
            back_url=url_for('payroll.report_arrear', **filters),
        )
    if exp == 'excel':
        return _export_excel(f"arrear_{rt_label.lower().replace(' ', '_')}_{m_label}_{filters['year']}.xlsx", headers, grid_rows + [totals])
    if exp == 'pdf':
        if filters['report_type'] == '6':
            dd_data = HrmsPayrollModel.get_arrear_due_drawn_monthwise_data(filters)
            pdf_buf = build_arrear_due_drawn_pdf(dd_data)
            resp = make_response(pdf_buf.getvalue())
            resp.headers['Content-Type'] = 'application/pdf'
            resp.headers['Content-Disposition'] = f'inline; filename="Difference_Statement_Arrear_{m_label}_{filters["year"]}.pdf"'
            return resp
        drows, ameta, _, _ = HrmsPayrollModel.get_arrear_detailed_report_data(filters)
        if filters['report_type'] == '10':
            pdf_buf = build_arrear_consolidated_pdf(drows, ameta)
            fname = f"Consolidated_Arrear_Report_{m_label}_{filters['year']}.pdf"
        elif filters['report_type'] == '12':
            ameta['account_bill_id'] = f"{ameta['billno']}-GPF" if ameta.get('billno') else ''
            pdf_buf = build_gpf_voucher_pdf([r for r in drows if (r['pf_sub'] + r['pf_opt'] + r['pf_adv'] + r['pf_contrib']) > 0], ameta, pf_label='GPF')
            fname = f"GPF_Arrear_Report_{m_label}_{filters['year']}.pdf"
        elif filters['report_type'] == '13':
            ameta['account_bill_id'] = f"{ameta['billno']}-CPF" if ameta.get('billno') else ''
            pdf_buf = build_gpf_voucher_pdf(drows, ameta, pf_label='CPF')
            fname = f"CPF_Arrear_Report_{m_label}_{filters['year']}.pdf"
        elif filters['report_type'] == '14':
            ameta['account_bill_id'] = f"{ameta['billno']}-NPS" if ameta.get('billno') else ''
            pdf_buf = build_nps_voucher_pdf(drows, ameta)
            fname = f"NPS_Arrear_Report_{m_label}_{filters['year']}.pdf"
        elif filters['report_type'] == '15':
            ameta['account_bill_id'] = f"{ameta['billno']}-IT" if ameta.get('billno') else ''
            pdf_buf = build_arrear_it_pdf([r for r in drows if float(r.get('it_amt') or 0) > 0], ameta)
            fname = f"IT_Arrear_Report_{m_label}_{filters['year']}.pdf"
        else:
            return _export_pdf(
                f"arrear_{rt_label.lower().replace(' ', '_')}.pdf",
                f"EMPLOYEE ARREAR — {rt_label.upper()} ({m_label} - {filters['year']})",
                f"Arrear Type: {at_label}",
                {'Arrear Type': at_label, 'Report Type': rt_label, 'Month/Year': f"{m_label} {filters['year']}"},
                headers, grid_rows, totals_row=totals, landscape_mode=True, amount_in_words_value=words_val,
            )
        resp = make_response(pdf_buf.getvalue())
        resp.headers['Content-Type'] = 'application/pdf'
        resp.headers['Content-Disposition'] = f'inline; filename="{fname}"'
        return resp

    lookups = HrmsPayrollModel.get_lookups()
    lookups['arrear_bills_filtered'] = HrmsPayrollModel.get_arrear_report_bills(
        filters['month'], filters['year'], filters['controlling_id'], filters['fund_id'], filters['arrear_type']
    )
    tabs, bc = _hrms_tabs('Arrear Report')
    return render_template(
        'payroll/arrear_report_live.html',
        heading='Employee Arrear Details',
        filters=filters,
        report_types=report_types,
        report_type_label=rt_label,
        arrear_type_label=at_label,
        month_label=m_label,
        headers=headers,
        grid_rows=grid_rows,
        totals=totals,
        rows=rows,
        ran=ran,
        lookups=lookups,
        hrms_tabs=tabs,
        hrms_breadcrumb=bc,
    )


@payroll_bp.route('/report_arrear_bank_statement')
def report_arrear_bank_statement():
    filters = {k: safe_str(request.args.get(k, ''), 120) for k in (
        'emp_code', 'emp_name', 'controlling_id', 'fund_id',
        'arrear_type', 'month', 'report_type', 'year', 'bill_id', 'bank_id',
    )}
    filters['arrear_type'] = 'I' if filters['arrear_type'].upper() in ('I', 'OTHER ARREAR') else 'D'
    filters['report_type'] = '2' if filters['report_type'] in ('2', 'PF Bank Statement') else '1'
    at_label = 'Other Arrear' if filters['arrear_type'] == 'I' else 'DA Arrear'
    rt_label = 'PF Bank Statement' if filters['report_type'] == '2' else 'Bank Statement'

    ran = request.args.get('run') == '1' or bool(request.args.get('export'))
    rows, eff_m, eff_y = ([], filters['month'], filters['year'])
    if ran:
        rows, eff_m, eff_y = HrmsPayrollModel.get_arrear_report_live(filters)
        filters['month'], filters['year'] = str(eff_m or ''), str(eff_y or '')

    month_names = {1: 'JANUARY', 2: 'FEBRUARY', 3: 'MARCH', 4: 'APRIL', 5: 'MAY', 6: 'JUNE',
                   7: 'JULY', 8: 'AUGUST', 9: 'SEPTEMBER', 10: 'OCTOBER', 11: 'NOVEMBER', 12: 'DECEMBER'}
    m_label = month_names.get(safe_int(filters['month'], 0), filters['month'])
    tot_net = sum(float(r['net_pay'] or 0) for r in rows)

    exp = (request.args.get('export') or '').lower()
    if exp == 'excel':
        headers = ['S.No.', 'Emp Code', 'Employee Name', 'Bank Name', 'IFSC Code', 'Account No.', 'Net Pay (Rs.)']
        xrows = [[i+1, r['empcode'], r['empname'], r['bankname'], r['ifsc_code'], r['bankacno'], f"{r['net_pay']:.2f}"] for i, r in enumerate(rows)]
        return _export_excel(f"arrear_bank_{m_label}_{filters['year']}.xlsx", headers, xrows)
    if exp == 'pdf':
        drows, _, _, _ = HrmsPayrollModel.get_arrear_detailed_report_data(filters)
        pdf_buf = build_bank_scroll_pdf(drows, m_label, filters['year'], is_arrear=True)
        resp = make_response(pdf_buf.getvalue())
        resp.headers['Content-Type'] = 'application/pdf'
        resp.headers['Content-Disposition'] = f'inline; filename="Arrear_BankStatement_{m_label}_{filters["year"]}.pdf"'
        return resp

    lookups = HrmsPayrollModel.get_lookups()
    lookups['arrear_bills_filtered'] = HrmsPayrollModel.get_arrear_report_bills(
        filters['month'], filters['year'], filters['controlling_id'], filters['fund_id'], filters['arrear_type']
    )
    tabs, bc = _hrms_tabs('Arrear Bank Statement')
    return render_template(
        'payroll/arrear_bank_statement_live.html',
        heading='Bank Statement',
        filters=filters,
        report_type_label=rt_label,
        month_label=m_label,
        rows=rows,
        tot_net=tot_net,
        ran=ran,
        lookups=lookups,
        hrms_tabs=tabs,
        hrms_breadcrumb=bc,
    )


@payroll_bp.route('/report_monthly_arrear_status')
def report_monthly_arrear_status():
    m = safe_int(request.args.get('month'), 0)
    y = safe_int(request.args.get('year'), 0)
    ran = request.args.get('run') == '1' or bool(request.args.get('export'))
    rows, eff_m, eff_y = HrmsPayrollModel.get_monthly_status_report(m, y, is_arrear=True)
    month_names = {1: 'JANUARY', 2: 'FEBRUARY', 3: 'MARCH', 4: 'APRIL', 5: 'MAY', 6: 'JUNE',
                   7: 'JULY', 8: 'AUGUST', 9: 'SEPTEMBER', 10: 'OCTOBER', 11: 'NOVEMBER', 12: 'DECEMBER'}
    m_label = month_names.get(safe_int(eff_m, 0), str(eff_m or ''))
    tot_emp = sum(int(r.get('total_emp') or 0) for r in rows)
    tot_proc = sum(int(r.get('processed') or 0) for r in rows)
    tot_amt = sum(float(r.get('amount_paid') or 0) for r in rows)
    tot_pend = sum(int(r.get('pending') or 0) for r in rows)
    tot_gross = sum(float(r.get('gross_total') or 0) for r in rows)
    tot_ded = sum(float(r.get('ded_total') or 0) for r in rows)
    tot_net = tot_amt
    tot_locked = sum(int(r.get('locked_count') or 0) for r in rows)
    headers = ['S.No.', 'Code', 'DDO', 'Total Employee', 'Arrear Processed', 'Amount Paid', 'Pending']
    grid_rows = [[i + 1, r.get('code', ''), r['ddo'], int(r.get('total_emp') or 0), int(r.get('processed') or 0), f"{float(r.get('amount_paid') or 0):.2f}", int(r.get('pending') or 0)] for i, r in enumerate(rows)]
    totals = ['', '', 'Grand Total:', tot_emp, tot_proc, f'{tot_amt:.2f}', tot_pend]

    exp = (request.args.get('export') or '').lower()
    if exp == 'excel':
        return _export_excel(f'monthly_arrear_status_{m_label}_{eff_y}.xlsx', headers, grid_rows + [totals])
    if exp == 'pdf':
        pdf_buf = build_monthly_status_pdf(rows, m_label, eff_y, is_arrear=True)
        resp = make_response(pdf_buf.getvalue())
        resp.headers['Content-Type'] = 'application/pdf'
        resp.headers['Content-Disposition'] = f'inline; filename="Monthly_Arrear_Status_Report_{m_label}_{eff_y}.pdf"'
        return resp
    tabs, bc = _hrms_tabs('Monthly Arrear Status Report')
    return render_template(
        'payroll/monthly_arrear_status_live.html',
        heading='Monthly Arrear Status Report',
        filters={'month': str(eff_m or ''), 'year': str(eff_y or '')},
        month_label=m_label,
        rows=rows if ran else [],
        tot_emp=tot_emp, tot_proc=tot_proc, tot_amt=tot_amt, tot_pend=tot_pend,
        tot_gross=tot_gross, tot_ded=tot_ded, tot_net=tot_net, tot_locked=tot_locked,
        ran=ran,
        lookups=HrmsPayrollModel.get_lookups(),
        hrms_tabs=tabs,
        hrms_breadcrumb=bc,
    )


@payroll_bp.route('/report_yearly_status')
def report_yearly_status():
    filters = {k: safe_str(request.args.get(k, ''), 120) for k in (
        'emp_code', 'emp_name', 'controlling_id', 'ddo_id', 'desig_id', 'dept_id',
        'fund_id', 'scheme_id', 'from_month', 'to_month', 'from_year', 'to_year', 'report_type',
    )}
    report_types = [
        ('0', 'LTC'), ('1', 'Gratuity'), ('2', 'Gratuity Arrear'),
        ('3', 'Leave Encashment'), ('4', 'Leave Encashment Arrear'),
        ('5', 'Education Allowance'), ('6', 'Arrear'), ('7', 'Pay Stopped Salary'),
    ]
    rt_map = dict(report_types)
    lbl_to_code = {v: k for k, v in report_types}
    if filters['report_type'] in lbl_to_code:
        filters['report_type'] = lbl_to_code[filters['report_type']]
    filters['report_type'] = filters['report_type'] if filters['report_type'] in rt_map else '0'
    rt_label = rt_map[filters['report_type']]

    ran = request.args.get('run') == '1' or bool(request.args.get('export'))
    cols, grid_rows, totals_row, tot_val, fm, tm, fyr, tyr = HrmsPayrollModel.get_yearly_status_live(filters)
    filters['from_month'] = filters['from_month'] or str(fm)
    filters['to_month'] = filters['to_month'] or str(tm)
    filters['from_year'] = filters['from_year'] or str(fyr)
    filters['to_year'] = filters['to_year'] or str(tyr)

    exp = (request.args.get('export') or '').lower()
    if exp == 'excel':
        return _export_excel(f"yearly_status_{rt_label.lower().replace(' ', '_')}.xlsx", cols, grid_rows + [totals_row])
    if exp == 'pdf':
        if filters['report_type'] == '0':
            pdf_buf = build_yearly_status_ltc_pdf(grid_rows, filters['from_month'], filters['from_year'], filters['to_month'], filters['to_year'])
            resp = make_response(pdf_buf.getvalue())
            resp.headers['Content-Type'] = 'application/pdf'
            resp.headers['Content-Disposition'] = f'inline; filename="LTC_Report_{filters["from_year"]}_{filters["to_year"]}.pdf"'
            return resp
        return _export_pdf(
            f"yearly_status_{rt_label.lower().replace(' ', '_')}.pdf",
            f"YEARLY STATUS REPORT — {rt_label.upper()}",
            f"Period: {filters['from_month']}/{filters['from_year']} to {filters['to_month']}/{filters['to_year']}",
            {'Report Type': rt_label, 'Period': f"{filters['from_month']}/{filters['from_year']} - {filters['to_month']}/{filters['to_year']}"},
            cols, grid_rows, totals_row=totals_row, landscape_mode=True, amount_in_words_value=tot_val,
        )

    lookups = HrmsPayrollModel.get_lookups()
    lookups['ddos_filtered'] = HrmsPayrollModel.get_ddos_by_controlling(filters['controlling_id']) if filters['controlling_id'] else []
    lookups['depts_filtered'] = HrmsPayrollModel.get_ddo_mapped_departments(filters['ddo_id']) if filters['ddo_id'] else []
    lookups['schemes_filtered'] = HrmsPayrollModel.get_scheme_codes(filters['fund_id']) if filters['fund_id'] else HrmsPayrollModel.get_scheme_codes('')
    tabs, bc = _hrms_tabs('Yearly Status Report')
    return render_template(
        'payroll/yearly_status_report_live.html',
        heading='Yearly Status Report',
        filters=filters,
        report_types=report_types,
        report_type_label=rt_label,
        cols=cols,
        grid_rows=grid_rows if ran else [],
        totals_row=totals_row if ran else [],
        ran=ran,
        lookups=lookups,
        hrms_tabs=tabs,
        hrms_breadcrumb=bc,
    )


@payroll_bp.route('/report_post_details')
def report_post_details():
    filters = {k: safe_str(request.args.get(k, ''), 120) for k in (
        'controlling_id', 'ddo_id', 'dept_id', 'section_id', 'desig_id',
        'grade_id', 'fund_id', 'scheme_id', 'emp_type', 'view_mode',
    )}
    filters['emp_type'] = filters['emp_type'] if filters['emp_type'] in ('A', 'U', 'N', 'Teaching', 'Non Teaching') else 'A'
    vm = safe_str(filters['view_mode'], 30).upper() or 'PREVIEW'
    cols, grid_rows, totals_row = HrmsPayrollModel.get_post_details_live(filters, view_mode=vm)

    exp = (request.args.get('export') or '').lower()
    if exp == 'excel':
        return _export_excel('post_details.xlsx', cols, grid_rows + [totals_row])
    if exp == 'pdf':
        if vm == 'PREVIEW':
            prows = HrmsPayrollModel.get_post_details_pdf_rows(filters)
            pdf_buf = build_post_details_pdf(prows)
            resp = make_response(pdf_buf.getvalue())
            resp.headers['Content-Type'] = 'application/pdf'
            resp.headers['Content-Disposition'] = 'inline; filename="Post_Detail.pdf"'
            return resp
        et_lbl = {'A': 'All Employees', 'U': 'Teaching', 'N': 'Non Teaching'}.get(filters['emp_type'], filters['emp_type'])
        return _export_pdf(
            f"post_details_{vm.lower().replace(' ', '_')}.pdf",
            f"POST DETAIL REPORT — {vm}",
            f"Employee Type: {et_lbl}",
            {'View Mode': vm, 'Employee Type': et_lbl, 'Total Rows': len(grid_rows)},
            cols, grid_rows, totals_row=totals_row, landscape_mode=True,
        )

    page = max(1, safe_int(request.args.get('page'), 1))
    per_page = 20
    pagination, page_range = _paginate_meta(page, per_page, len(grid_rows))
    start = (page - 1) * per_page
    page_rows = grid_rows[start:start + per_page]

    lookups = HrmsPayrollModel.get_lookups()
    lookups['ddos_filtered'] = HrmsPayrollModel.get_ddos_by_controlling(filters['controlling_id']) if filters['controlling_id'] else lookups['ddos']
    lookups['depts_filtered'] = HrmsPayrollModel.get_ddo_mapped_departments(filters['ddo_id']) if filters['ddo_id'] else lookups['departments']
    lookups['schemes_filtered'] = HrmsPayrollModel.get_scheme_codes(filters['fund_id']) if filters['fund_id'] else []
    tabs, bc = _hrms_tabs('Post Details')
    return render_template(
        'payroll/post_details_report_live.html',
        heading='Post Detail',
        filters=filters,
        cols=cols,
        page_rows=page_rows,
        totals_row=totals_row,
        total_count=len(grid_rows),
        pagination=pagination,
        page_range=page_range,
        lookups=lookups,
        hrms_tabs=tabs,
        hrms_breadcrumb=bc,
    )


@payroll_bp.route('/report_list_of_employee')
def report_list_of_employee():
    filters = {k: safe_str(request.args.get(k, ''), 120) for k in (
        'emp_code', 'manual_emp_code', 'emp_name', 'ddo_id', 'loc_id', 'dept_id',
        'desig_id', 'grade_id', 'city_id', 'nature_id', 'fund_id', 'scheme_id',
        'sort_by', 'pf_type', 'from_dob', 'to_dob', 'from_doj', 'to_doj', 'from_dor', 'to_dor',
    )}
    filters['sort_by'] = filters['sort_by'] or 'empname'
    ran = request.args.get('run') == '1' or bool(request.args.get('export'))
    rows = HrmsPayrollModel.get_employee_list_live(filters, retired_only=False) if ran else []
    headers = ['S.No.', 'Emp Code', 'Manual Code', 'Employee Name', 'Designation', 'Department', 'DDO', 'Nature', 'DOB', 'DOJ', 'DOR', 'Basic']
    grid_rows = [[i+1, r['empcode'], r['manualempcode'], r['empname'], r['designation'], r['department'], r['ddo'], r['nature'], r['dob'], r['doj'], r['dor'], f"{r['basic']:.2f}"] for i, r in enumerate(rows)]

    exp = (request.args.get('export') or '').lower()
    if exp == 'excel':
        return _export_excel('list_of_employees.xlsx', headers, grid_rows)
    if exp == 'pdf':
        return _export_pdf(
            'list_of_employees.pdf', 'LIST OF EMPLOYEES',
            f"Sorted By: {filters['sort_by']} | PF Type: {filters['pf_type'] or 'All'}",
            {'Total Employees': len(rows), 'Sort By': filters['sort_by']},
            headers, grid_rows, landscape_mode=True,
        )

    page = max(1, safe_int(request.args.get('page'), 1))
    per_page = 25
    pagination, page_range = _paginate_meta(page, per_page, len(rows))
    start = (page - 1) * per_page
    page_rows = rows[start:start + per_page]

    lookups = HrmsPayrollModel.get_lookups()
    lookups['depts_filtered'] = HrmsPayrollModel.get_ddo_mapped_departments(filters['ddo_id']) if filters['ddo_id'] else lookups['departments']
    lookups['schemes_filtered'] = HrmsPayrollModel.get_scheme_codes(filters['fund_id']) if filters['fund_id'] else []
    tabs, bc = _hrms_tabs('List of Employee')
    return render_template(
        'payroll/employee_list_report_live.html',
        heading='List of Employee',
        filters=filters,
        rows=rows,
        page_rows=page_rows,
        start_idx=start,
        total_count=len(rows),
        pagination=pagination,
        page_range=page_range,
        ran=ran,
        lookups=lookups,
        hrms_tabs=tabs,
        hrms_breadcrumb=bc,
    )


@payroll_bp.route('/report_retired_employees')
def report_retired_employees():
    filters = {k: safe_str(request.args.get(k, ''), 40) for k in ('from_date', 'to_date')}
    ran = request.args.get('run') == '1' or bool(request.args.get('export'))
    rows = HrmsPayrollModel.get_employee_list_live(filters, retired_only=True) if ran else []
    headers = ['S.No.', 'Emp Code', 'Employee Name', 'Designation', 'Department', 'DDO', 'Retirement Date', 'Last Basic']
    grid_rows = [[i+1, r['manualempcode'] or r['empcode'], r['empname'], r['designation'], r['department'], r['ddo'], r['dor'] or '-', f"{r['basic']:.2f}"] for i, r in enumerate(rows)]

    exp = (request.args.get('export') or '').lower()
    if exp == 'excel':
        return _export_excel('retired_employees.xlsx', headers, grid_rows)
    if exp == 'pdf':
        return _export_pdf(
            'retired_employees.pdf', 'RETIRED EMPLOYEE LIST',
            f"Period: {filters['from_date'] or 'All'} to {filters['to_date'] or 'All'}",
            {'From Date': filters['from_date'] or 'All', 'To Date': filters['to_date'] or 'All', 'Total': len(rows)},
            headers, grid_rows, landscape_mode=True,
        )
    tabs, bc = _hrms_tabs('Retired Employee Report')
    return render_template(
        'payroll/retired_employees_report_live.html',
        heading='Retired Employee List',
        filters=filters,
        rows=rows,
        ran=ran,
        hrms_tabs=tabs,
        hrms_breadcrumb=bc,
    )


@payroll_bp.route('/report_suspended_stopped')
def report_suspended_stopped():
    filters = {k: safe_str(request.args.get(k, ''), 120) for k in (
        'emp_code', 'emp_name', 'controlling_id', 'ddo_id', 'desig_id', 'dept_id', 'report_type',
    )}
    if filters['report_type'] == 'Suspended':
        filters['report_type'] = 'S'
    elif filters['report_type'] == 'Stop Salary':
        filters['report_type'] = 'SS'
    type_label = {'S': 'Suspended', 'SS': 'Stop Salary'}.get(filters['report_type'], 'Suspended / Stop Salary')

    ran = request.args.get('run') == '1' or bool(request.args.get('export'))
    rows = HrmsPayrollModel.get_suspended_stopped_live(filters) if ran else []
    headers = ['S.No.', 'Emp Code', 'Employee Name', 'Designation', 'Department', 'DDO', 'Suspended', 'Stop Salary', 'Effective Date']
    grid_rows = [[i+1, r['empcode'], r['empname'], r['designation'], r['department'], r['ddo'], 'Yes' if r['suspended'] else 'No', 'Yes' if r['stopsalary'] else 'No', r['eff_date'] or '-'] for i, r in enumerate(rows)]

    exp = (request.args.get('export') or '').lower()
    if exp == 'excel':
        return _export_excel('suspended_stopped_employees.xlsx', headers, grid_rows)
    if exp == 'pdf':
        return _export_pdf(
            'suspended_stopped_employees.pdf', f'{type_label.upper()} EMPLOYEE DETAILS',
            f"Type: {type_label}",
            {'Type': type_label, 'Total': len(rows)},
            headers, grid_rows, landscape_mode=True,
        )
    lookups = HrmsPayrollModel.get_lookups()
    lookups['ddos_filtered'] = HrmsPayrollModel.get_ddos_by_controlling(filters['controlling_id']) if filters['controlling_id'] else []
    lookups['depts_filtered'] = HrmsPayrollModel.get_ddo_mapped_departments(filters['ddo_id']) if filters['ddo_id'] else []
    tabs, bc = _hrms_tabs('Suspended/Stop Salary Employee Details')
    return render_template(
        'payroll/suspended_stopped_report_live.html',
        heading='Suspended Employee Details',
        filters=filters,
        type_label=type_label,
        rows=rows,
        ran=ran,
        lookups=lookups,
        hrms_tabs=tabs,
        hrms_breadcrumb=bc,
    )


@payroll_bp.route('/report_employee_excel')
def report_employee_excel():
    col_defs = HrmsPayrollModel.EMP_EXCEL_43_FIELDS
    valid_keys = {k for k, _ in col_defs}
    raw_sel = [k for k in request.args.getlist('cols') if k in valid_keys]
    selected_cols = raw_sel or ['empcode', 'manualempcode', 'empname', 'actual_desig', 'actual_dept', 'actual_ddo', 'basic', 'bank_name', 'bank_ac_no']
    active_defs = [c for c in col_defs if c[0] in selected_cols]

    filters = {k: safe_str(request.args.get(k, ''), 120) for k in (
        'emp_code', 'manual_emp_code', 'emp_name', 'controlling_id', 'nature_id', 'ddo_id',
        'desig_id', 'dept_id', 'fund_id', 'section_id', 'scheme_group_id', 'left_status', 'scheme_id',
    )}
    if not filters['left_status']:
        filters['left_status'] = 'N'

    ran = request.args.get('run') == '1' or bool(request.args.get('export'))
    exp = (request.args.get('export') or '').lower()
    rows = HrmsPayrollModel.get_employee_excel_43_rows(filters, limit=2500 if exp == 'excel' else 150) if ran else []
    headers = ['S.No.'] + [lbl for _, lbl in active_defs]
    grid_rows = []
    for i, r in enumerate(rows):
        row_vals = [i + 1]
        for k, _ in active_defs:
            v = r.get(k, '')
            if k in ('basic', 'da_amt'):
                v = f"{float(v or 0):.2f}"
            row_vals.append(v)
        grid_rows.append(row_vals)

    if exp == 'excel':
        return _export_excel('employee_master_records.xlsx', headers, grid_rows)
    if exp == 'pdf':
        return _export_pdf(
            'employee_master_records.pdf', 'EMPLOYEE MASTER RECORDS',
            f"Left Status: {filters['left_status']} | Selected Fields: {len(active_defs)}",
            {'Left Status': filters['left_status'], 'Total Records': len(grid_rows)},
            headers[:14], [gr[:14] for gr in grid_rows], landscape_mode=True,
        )

    lookups = HrmsPayrollModel.get_lookups()
    lookups['ddos_filtered'] = HrmsPayrollModel.get_ddos_by_controlling(filters['controlling_id']) if filters['controlling_id'] else []
    lookups['depts_filtered'] = HrmsPayrollModel.get_ddo_mapped_departments(filters['ddo_id']) if filters['ddo_id'] else []
    lookups['schemes_filtered'] = HrmsPayrollModel.get_scheme_codes(filters['fund_id']) if filters['fund_id'] else []
    tabs, bc = _hrms_tabs('Employee Master Records In Excel')
    return render_template(
        'payroll/employee_excel_report_live.html',
        heading='Employee Master Records In Excel',
        filters=filters,
        col_defs=col_defs,
        selected_cols=selected_cols,
        headers=headers,
        grid_rows=grid_rows,
        ran=ran,
        lookups=lookups,
        hrms_tabs=tabs,
        hrms_breadcrumb=bc,
    )


@payroll_bp.route('/report_list_of_masters')
def report_list_of_masters():
    master_types = HrmsPayrollModel.LIVE_MASTER_TYPES
    mtype = safe_str(request.args.get('report_type') or request.args.get('master_type') or '9', 50)
    ran = request.args.get('run') == '1' or bool(request.args.get('export'))
    code, name, cols, grid_rows = HrmsPayrollModel.get_master_report_live(mtype)
    exp = (request.args.get('export') or '').lower()
    if exp == 'excel':
        return _export_excel(f"{name.lower().replace(' ', '_')}.xlsx", cols, grid_rows)
    if exp == 'pdf':
        return _export_pdf(
            f"{name.lower().replace(' ', '_')}.pdf", name.upper(),
            'CCS HAU HRMS Master Directory', {'Report Type': name, 'Total Records': len(grid_rows)},
            cols, grid_rows, landscape_mode=True, signature_labels=['Prepared By', 'Verified By'],
        )
    page = max(1, safe_int(request.args.get('page'), 1))
    per_page = 25
    pagination, page_range = _paginate_meta(page, per_page, len(grid_rows))
    start = (page - 1) * per_page
    page_rows = grid_rows[start:start + per_page] if ran else []
    tabs, bc = _hrms_tabs('List of Masters')
    return render_template(
        'payroll/list_of_masters_live.html',
        heading='List of Masters',
        filters={'report_type': code},
        master_types=master_types,
        master_name=name,
        cols=cols,
        page_rows=page_rows,
        total_count=len(grid_rows),
        pagination=pagination,
        page_range=page_range,
        ran=ran,
        hrms_tabs=tabs,
        hrms_breadcrumb=bc,
    )


@payroll_bp.route('/report_quarter_list')
def report_quarter_list():
    filters = {k: safe_str(request.args.get(k, ''), 40) for k in ('city_id', 'qcat_id', 'condition', 'report_type')}
    cond_norm = {'Good': 'G', 'Satisfactory': 'S', 'Bad': 'B', 'All': 'A'}.get(filters['condition'], filters['condition'] or 'A')
    rt_norm = {'Vacant Quarter List': 'V', 'Alloted Quarter List': 'L', 'All': 'A'}.get(filters['report_type'], filters['report_type'] or 'A')
    filters['condition'], filters['report_type'] = cond_norm, rt_norm
    rt_label = {'A': 'All Quarters List', 'V': 'Vacant Quarter List', 'L': 'Alloted Quarter List'}.get(rt_norm, 'Quarter List')
    cond_label = {'A': 'All', 'G': 'Good', 'S': 'Satisfactory', 'B': 'Bad'}.get(cond_norm, 'All')

    ran = request.args.get('run') == '1' or bool(request.args.get('export'))
    rows = HrmsPayrollModel.get_quarter_list_live(filters) if ran else []
    headers = ['S.No.', 'City', 'Category', 'Quarter No', 'Area', 'Condition', 'Allotted', 'Allottee', 'Rent (Rs.)']
    grid_rows = [[i + 1, r['city_name'], r['cat_name'], r['quarterno'], r['carpetarea'], r['cond_label'], 'Yes' if r['isallotted'] else 'No', f"{r['allottee_code']} {r['allottee_name']}".strip() or '-', f"{r['rent']:.2f}"] for i, r in enumerate(rows)]
    exp = (request.args.get('export') or '').lower()
    if exp == 'excel':
        return _export_excel('quarter_list.xlsx', headers, grid_rows)
    if exp == 'pdf':
        return _export_pdf(
            'quarter_list.pdf', rt_label.upper(),
            f"Condition: {cond_label}",
            {'Report Type': rt_label, 'Condition': cond_label, 'Total Quarters': len(rows)},
            headers, grid_rows, landscape_mode=True,
        )
    page = max(1, safe_int(request.args.get('page'), 1))
    per_page = 25
    pagination, page_range = _paginate_meta(page, per_page, len(rows))
    start = (page - 1) * per_page
    page_rows = rows[start:start + per_page]
    tabs, bc = _hrms_tabs('Quarter List')
    return render_template(
        'payroll/quarter_list_report_live.html',
        heading='Quarter List',
        filters=filters,
        report_type_label=rt_label,
        page_rows=page_rows,
        start_idx=start,
        total_count=len(rows),
        pagination=pagination,
        page_range=page_range,
        ran=ran,
        lookups=HrmsPayrollModel.get_lookups(),
        hrms_tabs=tabs,
        hrms_breadcrumb=bc,
    )


@payroll_bp.route('/report_marriage_loan_interest')
def report_marriage_loan_interest():
    filters = {k: safe_str(request.args.get(k, ''), 120) for k in (
        'emp_code', 'manual_emp_code', 'emp_name', 'ddo_id', 'loc_id', 'dept_id', 'desig_id', 'report_type',
    )}
    if filters['report_type'] == 'Consolidated Loan Interest Transaction Details':
        filters['report_type'] = '2'
    elif filters['report_type'] != '2':
        filters['report_type'] = '1'
    if not filters['ddo_id'] and not request.args.get('run') and not request.args.get('export'):
        _, loc_ddo = _session_loc_defaults()
        filters['ddo_id'] = loc_ddo or 'VC-37'
    rt_label = 'Consolidated Loan Interest Transaction Details' if filters['report_type'] == '2' else 'Loan Interest Details'

    ran = request.args.get('run') == '1' or bool(request.args.get('export'))
    rows = HrmsPayrollModel.get_marriage_loan_interest_live(filters) if ran else []
    tot_open = sum(r['opningbal'] for r in rows)
    tot_close = sum(r['closingbal'] for r in rows)
    tot_int = sum(r['loaninterest'] for r in rows)
    headers = ['S.No.', 'Emp Code', 'Employee Name', 'Designation', 'Department', 'Fin Year', 'Opening Bal', 'Closing Bal', 'Interest']
    grid_rows = [[i+1, r['empcode'], r['empname'], r['designation'], r['department'], r['fin_year'], f"{r['opningbal']:.2f}", f"{r['closingbal']:.2f}", f"{r['loaninterest']:.2f}"] for i, r in enumerate(rows)]
    totals = ['', '', 'GRAND TOTAL', '', f'{len(rows)} Records', '', f'{tot_open:.2f}', f'{tot_close:.2f}', f'{tot_int:.2f}']

    exp = (request.args.get('export') or '').lower()
    if exp == 'excel':
        return _export_excel('marriage_loan_interest.xlsx', headers, grid_rows + [totals])
    if exp == 'pdf':
        return _export_pdf(
            'marriage_loan_interest.pdf', f"MARRIAGE LOAN — {rt_label.upper()}",
            'Annual Marriage Loan Interest Statement', {'Report Type': rt_label},
            headers, grid_rows, totals_row=totals, landscape_mode=True, amount_in_words_value=tot_int,
        )
    lookups = HrmsPayrollModel.get_lookups()
    lookups['depts_filtered'] = HrmsPayrollModel.get_ddo_mapped_departments(filters['ddo_id']) if filters['ddo_id'] else lookups['departments']
    tabs, bc = _hrms_tabs('Marriage Loan Interest Rpt')
    return render_template(
        'payroll/marriage_loan_interest_live.html',
        heading='Leave Transaction Reports',
        filters=filters,
        report_type_label=rt_label,
        rows=rows,
        tot_open=tot_open, tot_close=tot_close, tot_int=tot_int,
        ran=ran,
        lookups=lookups,
        hrms_tabs=tabs,
        hrms_breadcrumb=bc,
    )


@payroll_bp.route('/challan_master', methods=['GET', 'POST'])
def challan_master():
    if request.method == 'POST':
        action = (request.form.get('action') or 'SAVE').upper()
        if action == 'DELETE':
            HrmsPayrollModel.delete_challan(request.form.get('id'))
            flash('Challan deleted successfully.', 'success')
        else:
            ok, msg = HrmsPayrollModel.save_challan_batch_live(request.form)
            flash(msg, 'success' if ok else 'danger')
        return redirect(url_for('payroll.challan_master'))

    filters = {k: safe_str(request.args.get(k, ''), 120) for k in (
        'from_date', 'to_date', 'controlling_id', 'sub_dept_id',
        'bill_ddo_id', 'bill_amount', 'bill_no', 'bill_type',
    )}
    if not filters['from_date'] and not filters['to_date']:
        filters['from_date'], filters['to_date'] = _default_fy_dates(datetime.now())
    filters['bill_type'] = filters['bill_type'] if filters['bill_type'] in ('7', '8', '17', '26') else '7'

    ran = request.args.get('run') == '1'
    bills = HrmsPayrollModel.search_challan_bills_live(filters) if ran else []
    recent_challans = HrmsPayrollModel.get_challans({})[:25]

    lookups = HrmsPayrollModel.get_lookups()
    lookups['ddos_filtered'] = HrmsPayrollModel.get_ddos_by_controlling(filters['controlling_id']) if filters['controlling_id'] else []
    lookups['sub_departments'] = HrmsPayrollModel.get_budget_sub_departments(filters['bill_ddo_id']) if filters['bill_ddo_id'] else DB.fetch_all("SELECT Pk_SectorId AS id, Description AS name FROM BMS_Sector_Mst ORDER BY Description")
    tabs, bc = _hrms_tabs('Challan Master')
    return render_template(
        'payroll/challan_master_live.html',
        heading='Challan Master',
        filters=filters,
        bills=bills,
        recent_challans=recent_challans,
        ran=ran,
        lookups=lookups,
        hrms_tabs=tabs,
        hrms_breadcrumb=bc,
    )


@payroll_bp.route('/report_challan_master')
def report_challan_master():
    filters = {k: safe_str(request.args.get(k, ''), 120) for k in (
        'from_date', 'to_date', 'controlling_id', 'bill_ddo_id', 'report_type', 'quarter',
    )}
    if not filters['from_date'] and not filters['to_date'] and not request.args.get('run') and not request.args.get('export'):
        filters['from_date'], filters['to_date'] = _default_fy_dates(datetime.now())
    rt_map = {'1': 'Challan', '3': 'Challan Consolidate', '2': 'Challan Adjustment',
              'Challan': '1', 'Challan Consolidate': '3', 'Challan Adjustment': '2'}
    if filters['report_type'] in ('Challan', 'Challan Consolidate', 'Challan Adjustment'):
        filters['report_type'] = rt_map[filters['report_type']]
    filters['report_type'] = filters['report_type'] if filters['report_type'] in ('1', '2', '3') else '1'
    rt_label = rt_map[filters['report_type']]
    if not filters['quarter']:
        filters['quarter'] = 'ALL'

    ran = request.args.get('run') == '1' or bool(request.args.get('export'))
    q_filters = dict(filters)
    if q_filters['quarter'] == 'ALL':
        q_filters['quarter'] = ''
    cols, grid_rows, totals_row, tot_tax = HrmsPayrollModel.get_challan_report_live(q_filters) if ran else ([], [], [], 0.0)

    exp = (request.args.get('export') or '').lower()
    if exp == 'excel':
        if filters['report_type'] == '1':
            crows = HrmsPayrollModel.get_challan_excel_rows(q_filters)
            xbuf = build_challan_report_excel(crows)
            return send_file(
                xbuf,
                as_attachment=True,
                download_name='ChallanReport.xlsx',
                mimetype='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',
            )
        return _export_excel(f"challan_report_{rt_label.lower().replace(' ', '_')}.xlsx", cols, grid_rows + [totals_row])
    if exp == 'pdf':
        return _export_pdf(
            f"challan_report_{rt_label.lower().replace(' ', '_')}.pdf",
            f"CHALLAN MASTER REPORT — {rt_label.upper()}",
            f"Period: {filters['from_date'] or 'All'} to {filters['to_date'] or 'All'} | Quarter: {filters['quarter']}",
            {'Report Type': rt_label, 'Fiscal Quarter': filters['quarter']},
            cols, grid_rows, totals_row=totals_row, landscape_mode=True, amount_in_words_value=tot_tax,
        )
    lookups = HrmsPayrollModel.get_lookups()
    lookups['ddos_filtered'] = HrmsPayrollModel.get_ddos_by_controlling(filters['controlling_id']) if filters['controlling_id'] else lookups['ddos']
    tabs, bc = _hrms_tabs('Challan Master Report')
    return render_template(
        'payroll/challan_master_report_live.html',
        heading='Challan Master Report',
        filters=filters,
        report_type_label=rt_label,
        cols=cols,
        grid_rows=grid_rows,
        totals_row=totals_row,
        ran=ran,
        lookups=lookups,
        hrms_tabs=tabs,
        hrms_breadcrumb=bc,
    )


@payroll_bp.route('/')
@payroll_bp.route('/dashboard')
def dashboard():
    if 'user_id' not in session:
        return redirect(url_for('auth.login'))
    session['current_module_id'] = '13'
    session['ui_mode'] = 'standard'

    from app.cache import data_cache, cached_call
    def _load_payroll_dash_meta():
        lat = DB.fetch_one("""
            SELECT TOP 1 fk_yearId AS yr, fk_monthId AS mo
            FROM SAL_Salary_Master
            GROUP BY fk_yearId, fk_monthId
            HAVING COUNT(*) >= 50
            ORDER BY fk_yearId DESC, fk_monthId DESC
        """) or DB.fetch_one("""
            SELECT TOP 1 fk_yearId AS yr, fk_monthId AS mo
            FROM SAL_Salary_Master
            ORDER BY fk_yearId DESC, fk_monthId DESC
        """) or {'yr': 2026, 'mo': 1}
        yrs = [int(r['yr']) for r in (DB.fetch_all(
            "SELECT DISTINCT fk_yearId AS yr FROM SAL_Salary_Master WHERE fk_yearId IS NOT NULL ORDER BY fk_yearId DESC"
        ) or [])]
        return (lat, yrs)

    latest, years = cached_call(data_cache, ('payroll_dash_meta_v1',), 180.0, _load_payroll_dash_meta)
    months = [
        {'id': i, 'name': n}
        for i, n in enumerate([
            '', 'JANUARY', 'FEBRUARY', 'MARCH', 'APRIL', 'MAY', 'JUNE',
            'JULY', 'AUGUST', 'SEPTEMBER', 'OCTOBER', 'NOVEMBER', 'DECEMBER'
        ]) if i > 0
    ]
    from app.models.dashboard_scope import DashboardScopeModel
    scope = DashboardScopeModel.resolve(session.get('user_id'), session.get('emp_id'), session.get('selected_loc'))
    role = scope['role']

    if role == 'university':
        controlling_offices = DB.fetch_all("""
            SELECT pk_Controllid AS id, LTRIM(RTRIM(description)) AS name
            FROM SAL_ControllingOffice_Mst
            ORDER BY LTRIM(RTRIM(description))
        """) or []
    else:
        c_ids = scope.get('controlling_ids') or []
        controlling_offices = DB.fetch_all(
            f"SELECT pk_Controllid AS id, LTRIM(RTRIM(description)) AS name FROM SAL_ControllingOffice_Mst WHERE pk_Controllid IN ({','.join(['?'] * len(c_ids))}) ORDER BY LTRIM(RTRIM(description))",
            c_ids,
        ) if c_ids and role not in ('hod', 'teacher') else []
    fund_types = DB.fetch_all("""
        SELECT pk_fundid AS id, LTRIM(RTRIM(fundtype)) AS name
        FROM fundtype_master
        ORDER BY LTRIM(RTRIM(fundtype))
    """) or []

    return render_template(
        'payroll/dashboard.html',
        years=years,
        months=months,
        default_year=int(latest['yr']),
        default_month=int(latest['mo']),
        controlling_offices=controlling_offices,
        fund_types=fund_types,
        dash_scope=scope,
    )


@payroll_bp.route('/api/dashboard_stats')
def dashboard_stats_api():
    if 'user_id' not in session:
        return jsonify({'error': 'Unauthorized'}), 401

    from app.models.dashboard_scope import DashboardScopeModel
    scope = DashboardScopeModel.resolve(session.get('user_id'), session.get('emp_id'), session.get('selected_loc'))
    role = scope['role']

    raw_yr = (request.args.get('year') or '').strip()
    raw_mo = (request.args.get('month') or '').strip()
    year = safe_int(raw_yr, 0, 1990, 2100) if raw_yr else 0
    month = safe_int(raw_mo, 0, 1, 12) if raw_mo else 0
    ctrl_id = (request.args.get('ctrl_id') or '').strip()
    fund_id = (request.args.get('fund_id') or '').strip()

    if role != 'university' and ctrl_id and ctrl_id not in (scope.get('controlling_ids') or []):
        ctrl_id = ''

    if not year or not month:
        latest = DB.fetch_one("""
            SELECT TOP 1 fk_yearId AS yr, fk_monthId AS mo
            FROM SAL_Salary_Master
            GROUP BY fk_yearId, fk_monthId
            HAVING COUNT(*) >= 50
            ORDER BY fk_yearId DESC, fk_monthId DESC
        """) or {'yr': 2026, 'mo': 1}
        year = year or int(latest['yr'])
        month = month or int(latest['mo'])

    from app.cache import data_cache
    cache_key = ('hrms_dash_stats_v2', scope['cache_tag'], year, month, ctrl_id, fund_id)
    cached_payload, hit = data_cache.get(cache_key)
    if hit:
        return jsonify(cached_payload)

    role_where = []
    role_params = []
    if role == 'teacher':
        if scope.get('emp_id'):
            role_where.append("S.fk_empid = ?")
            role_params.append(scope['emp_id'])
        else:
            role_where.append("1=0")
    elif role == 'hod':
        d_ids = scope.get('hr_dept_ids') or []
        if d_ids:
            role_where.append(f"EXISTS (SELECT 1 FROM SAL_Employee_Mst E_P WHERE E_P.pk_empid = S.fk_empid AND E_P.fk_deptid IN ({','.join(['?'] * len(d_ids))}))")
            role_params.extend(d_ids)
        else:
            role_where.append("1=0")
    elif role in ('dean', 'dean_pgs', 'office_loc'):
        p_conds = []
        if scope.get('controlling_ids'):
            p_conds.append(f"DDO.fk_Controllid IN ({','.join(['?'] * len(scope['controlling_ids']))})")
            role_params.extend(scope['controlling_ids'])
        if scope.get('ddo_ids'):
            p_conds.append(f"S.fk_ddoid IN ({','.join(['?'] * len(scope['ddo_ids']))})")
            role_params.extend(scope['ddo_ids'])
        role_where.append(f"({' OR '.join(p_conds)})" if p_conds else "1=0")

    where = ["S.fk_yearId = ?", "S.fk_monthId = ?"] + list(role_where)
    params = [year, month] + list(role_params)
    if ctrl_id:
        where.append("DDO.fk_Controllid = ?")
        params.append(ctrl_id)
    if fund_id:
        where.append("S.fk_fundid = ?")
        params.append(fund_id)
    w_sql = " AND ".join(where)

    # Compute exact 12-month lower bound so SQL Server never scans 15+ years of historical salary rows
    min_yr = year - 1 if month < 12 else year
    min_mo = (month % 12) + 1
    trend_min_ym = min_yr * 100 + min_mo
    trend_max_ym = year * 100 + month
    trend_where = ["(S.fk_yearId * 100 + S.fk_monthId) BETWEEN ? AND ?"] + list(role_where)
    trend_params = [trend_min_ym, trend_max_ym] + list(role_params)
    if ctrl_id:
        trend_where.append("DDO.fk_Controllid = ?")
        trend_params.append(ctrl_id)
    if fund_id:
        trend_where.append("S.fk_fundid = ?")
        trend_params.append(fund_id)
    trend_where_sql = " AND ".join(trend_where)

    # Execute independent dashboard aggregations concurrently across pooled SQL connections
    from concurrent.futures import ThreadPoolExecutor

    def _q_kpi():
        return DB.fetch_one(f"""
            SELECT
                COUNT(*) AS emp_cnt,
                SUM(CAST(ISNULL(S.EarnGross, 0) AS FLOAT)) AS gross,
                SUM(CAST(ISNULL(S.TotalDeductions, 0) AS FLOAT)) AS ded,
                SUM(CAST(ISNULL(S.NetPay, 0) AS FLOAT)) AS net,
                SUM(CAST(ISNULL(S.IT, 0) AS FLOAT)) AS it_amt,
                SUM(CAST(ISNULL(S.LoanDedAmt, 0) AS FLOAT)) AS loan_amt,
                SUM(CAST(ISNULL(S.InsDedAmt, 0) AS FLOAT)) AS ins_amt,
                AVG(CAST(ISNULL(S.NetPay, 0) AS FLOAT)) AS avg_net
            FROM SAL_Salary_Master S
            LEFT JOIN DDO_Mst DDO ON S.fk_ddoid = DDO.pk_ddoid
            WHERE {w_sql}
        """, params) or {}

    def _q_trend():
        return DB.fetch_all(f"""
            SELECT TOP 12
                S.fk_yearId AS yr, S.fk_monthId AS mo,
                COUNT(*) AS emp_cnt,
                SUM(CAST(ISNULL(S.EarnGross, 0) AS FLOAT)) AS gross,
                SUM(CAST(ISNULL(S.TotalDeductions, 0) AS FLOAT)) AS ded,
                SUM(CAST(ISNULL(S.NetPay, 0) AS FLOAT)) AS net
            FROM SAL_Salary_Master S
            LEFT JOIN DDO_Mst DDO ON S.fk_ddoid = DDO.pk_ddoid
            WHERE {trend_where_sql}
            GROUP BY S.fk_yearId, S.fk_monthId
            ORDER BY S.fk_yearId DESC, S.fk_monthId DESC
        """, trend_params) or []

    def _q_office():
        return DB.fetch_all(f"""
            SELECT TOP 12
                ISNULL(NULLIF(LTRIM(RTRIM(CO.description)), ''), 'Unspecified') AS office,
                COUNT(*) AS emp_cnt,
                SUM(CAST(ISNULL(S.EarnGross, 0) AS FLOAT)) AS gross,
                SUM(CAST(ISNULL(S.TotalDeductions, 0) AS FLOAT)) AS ded,
                SUM(CAST(ISNULL(S.IT, 0) AS FLOAT)) AS it_amt,
                SUM(CAST(ISNULL(S.NetPay, 0) AS FLOAT)) AS net
            FROM SAL_Salary_Master S
            LEFT JOIN DDO_Mst DDO ON S.fk_ddoid = DDO.pk_ddoid
            LEFT JOIN SAL_ControllingOffice_Mst CO ON DDO.fk_Controllid = CO.pk_Controllid
            WHERE {w_sql}
            GROUP BY ISNULL(NULLIF(LTRIM(RTRIM(CO.description)), ''), 'Unspecified')
            ORDER BY gross DESC
        """, params) or []

    def _q_heads():
        # Single scan of SAL_SalaryHead_Details for BOTH Earnings ('E') and Deductions ('D')
        return DB.fetch_all(f"""
            SELECT
                H.headtype,
                ISNULL(NULLIF(LTRIM(RTRIM(H.shortdesc)), ''), H.description) AS head,
                SUM(CAST(ISNULL(D.paid_amount, 0) AS FLOAT)) AS amt
            FROM SAL_SalaryHead_Details D
            INNER JOIN SAL_Salary_Master S ON D.fk_salid = S.pk_salid
            LEFT JOIN DDO_Mst DDO ON S.fk_ddoid = DDO.pk_ddoid
            INNER JOIN SAL_Head_Mst H ON D.fk_headid = H.pk_headid
            WHERE {w_sql} AND H.headtype IN ('E', 'D') AND ISNULL(D.paid_amount, 0) > 0
              AND ISNULL(H.SalSlipShow_Flag, 'Y') = 'Y'
            GROUP BY H.headtype, ISNULL(NULLIF(LTRIM(RTRIM(H.shortdesc)), ''), H.description)
            ORDER BY amt DESC
        """, params) or []

    def _q_fund():
        return DB.fetch_all(f"""
            SELECT
                ISNULL(NULLIF(LTRIM(RTRIM(F.fundtype)), ''), 'Unspecified') AS fund,
                COUNT(*) AS emp_cnt,
                SUM(CAST(ISNULL(S.EarnGross, 0) AS FLOAT)) AS gross,
                SUM(CAST(ISNULL(S.NetPay, 0) AS FLOAT)) AS net
            FROM SAL_Salary_Master S
            LEFT JOIN DDO_Mst DDO ON S.fk_ddoid = DDO.pk_ddoid
            LEFT JOIN fundtype_master F ON S.fk_fundid = F.pk_fundid
            WHERE {w_sql}
            GROUP BY ISNULL(NULLIF(LTRIM(RTRIM(F.fundtype)), ''), 'Unspecified')
            ORDER BY gross DESC
        """, params) or []

    def _q_cadre():
        return DB.fetch_all(f"""
            SELECT
                CASE WHEN ISNULL(DG.isteaching, 0) = 1 THEN 'Teaching' ELSE 'Non-Teaching' END AS grp,
                COUNT(*) AS emp_cnt,
                SUM(CAST(ISNULL(S.EarnGross, 0) AS FLOAT)) AS gross,
                SUM(CAST(ISNULL(S.TotalDeductions, 0) AS FLOAT)) AS ded,
                SUM(CAST(ISNULL(S.NetPay, 0) AS FLOAT)) AS net
            FROM SAL_Salary_Master S
            LEFT JOIN DDO_Mst DDO ON S.fk_ddoid = DDO.pk_ddoid
            LEFT JOIN SAL_Designation_Mst DG ON S.fk_desgid = DG.pk_desgid
            WHERE {w_sql}
            GROUP BY CASE WHEN ISNULL(DG.isteaching, 0) = 1 THEN 'Teaching' ELSE 'Non-Teaching' END
            ORDER BY gross DESC
        """, params) or []

    with ThreadPoolExecutor(max_workers=6) as pool:
        f_kpi = pool.submit(_q_kpi)
        f_trend = pool.submit(_q_trend)
        f_office = pool.submit(_q_office)
        f_heads = pool.submit(_q_heads)
        f_fund = pool.submit(_q_fund)
        f_cadre = pool.submit(_q_cadre)
        kpi_row = f_kpi.result()
        trend_rows = f_trend.result()
        office_rows = f_office.result()
        head_rows = f_heads.result()
        fund_rows = f_fund.result()
        cadre_rows = f_cadre.result()

    kpi = {
        'year': year,
        'month': month,
        'emp_cnt': int(kpi_row.get('emp_cnt') or 0),
        'gross': round(float(kpi_row.get('gross') or 0), 2),
        'ded': round(float(kpi_row.get('ded') or 0), 2),
        'net': round(float(kpi_row.get('net') or 0), 2),
        'it_amt': round(float(kpi_row.get('it_amt') or 0), 2),
        'loan_amt': round(float(kpi_row.get('loan_amt') or 0), 2),
        'ins_amt': round(float(kpi_row.get('ins_amt') or 0), 2),
        'avg_net': round(float(kpi_row.get('avg_net') or 0), 2),
    }

    trend_rows.reverse()
    m_abbr = {1:'Jan',2:'Feb',3:'Mar',4:'Apr',5:'May',6:'Jun',7:'Jul',8:'Aug',9:'Sep',10:'Oct',11:'Nov',12:'Dec'}

    earn_rows = [r for r in head_rows if (r.get('headtype') or '').upper() == 'E'][:8]
    ded_rows = [r for r in head_rows if (r.get('headtype') or '').upper() == 'D'][:8]
    ded_list = [{'head': r['head'], 'amt': round(float(r['amt'] or 0), 2)} for r in ded_rows]
    if kpi['it_amt'] > 0:
        ded_list.append({'head': 'Income Tax (TDS)', 'amt': kpi['it_amt']})
    if kpi['loan_amt'] > 0:
        ded_list.append({'head': 'Loan Recoveries', 'amt': kpi['loan_amt']})
    ded_list.sort(key=lambda x: -x['amt'])
    ded_list = ded_list[:8]

    payload = {
        'kpi': kpi,
        'trend': [
            {
                'label': f"{m_abbr.get(int(r['mo']), r['mo'])} {r['yr']}",
                'emp_cnt': int(r['emp_cnt'] or 0),
                'gross_lakh': round(float(r['gross'] or 0) / 100000.0, 2),
                'ded_lakh': round(float(r['ded'] or 0) / 100000.0, 2),
                'net_lakh': round(float(r['net'] or 0) / 100000.0, 2),
            } for r in trend_rows
        ],
        'office_wise': [
            {
                'office': r['office'],
                'emp_cnt': int(r['emp_cnt'] or 0),
                'gross': round(float(r['gross'] or 0), 2),
                'ded': round(float(r['ded'] or 0), 2),
                'it_amt': round(float(r['it_amt'] or 0), 2),
                'net': round(float(r['net'] or 0), 2),
                'net_lakh': round(float(r['net'] or 0) / 100000.0, 2),
                'ded_lakh': round(float(r['ded'] or 0) / 100000.0, 2),
            } for r in office_rows
        ],
        'earnings': [{'head': r['head'], 'amt_lakh': round(float(r['amt'] or 0) / 100000.0, 2)} for r in earn_rows],
        'deductions': [{'head': d['head'], 'amt_lakh': round(float(d['amt'] or 0) / 100000.0, 2)} for d in ded_list],
        'fund_wise': [
            {
                'fund': r['fund'],
                'emp_cnt': int(r['emp_cnt'] or 0),
                'gross_lakh': round(float(r['gross'] or 0) / 100000.0, 2),
                'net_lakh': round(float(r['net'] or 0) / 100000.0, 2),
            } for r in fund_rows
        ],
        'cadre_split': [
            {
                'grp': r['grp'],
                'emp_cnt': int(r['emp_cnt'] or 0),
                'gross_lakh': round(float(r['gross'] or 0) / 100000.0, 2),
                'ded_lakh': round(float(r['ded'] or 0) / 100000.0, 2),
                'net_lakh': round(float(r['net'] or 0) / 100000.0, 2),
            } for r in cadre_rows
        ],
    }
    data_cache.set(cache_key, payload, ttl=60.0)
    return jsonify(payload)
