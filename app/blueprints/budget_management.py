import io
import math
from flask import Blueprint, render_template, request, jsonify, session, redirect, url_for, flash, make_response
from openpyxl import Workbook
from app.models import NavModel
from app.models.budget_management import BudgetManagementModel
from app.blueprints.budget_reports_pdf import (
    bm10_excel_headers_and_rows,
    build_actual_income_pdf,
    build_auc_docx_bytes,
    build_bm2_report_pdf,
    build_bm3_report_pdf,
    build_consolidated_exp_pdf,
    build_estimated_income_pdf,
    build_exp_allocation_pdf,
    build_sne_report_pdf,
    build_soe_report_pdf,
    fetch_auc_summary,
    fetch_bm2_rows,
    fetch_bm3_blocks,
    fetch_consolidated_exp_rows,
    fetch_sne_data,
    fetch_soe_grouped,
)
from app.report_engine import generate_crystal_pdf
from app.security import is_portal_admin, safe_excel_cell, safe_int
from app.utils import get_pagination_range

budget_bp = Blueprint('budget', __name__, template_folder='../templates/budget_management')

# Exact live menu hierarchy from UM_WebPage_Mst / https://hauiums.in/UMM/Admin_Home.aspx?MID=NDc= (Module 47)
BUDGET_MENU_CONFIG = {
    'Common Masters': {
        'Common Masters': {
            'Common Masters': [
                'Sub-Department Master',
                'Fund Category Master',
                'Fund Type Master',
                'Scheme Group Master',
                'Approval Level Master',
                'Budget Approval Level Employee Mapping',
                'DA Rate Master',
                'Approval Process Mapping',
            ],
            'Head Code': [
                'Major Head',
                'Minor Head',
                'Sub Major Head',
                'Sub Minor Head',
                'Govt. Head Code',
                'Scheme Master',
                'Source Of Income Master',
                'SOE Group Master',
                'SOE Master',
                'Department & Scheme Mapping (Income)',
                'Department & SOE Mapping (Expenditure)',
            ],
        }
    },
    'Budget': {
        'Budget': {
            'Budget Income Allocation': [
                'Create Actual Income Budget Allocation',
                'Create Estimated Income Budget Allocation',
                'Estimated Income Budget Allocation Approval @ Department',
                'Estimated Income Budget Allocation Sanction @Department',
                'Revise Estimated Income Budget Allocation',
                'Revise Income Budget Allocation Approval @Department',
                'Revise Income Budget Allocation Sanction @Department',
            ],
            'Budget Allocation': [
                'Create Actual Budget Allocation',
                'Create Estimated Budget Allocation',
                'Estimated Budget Allocation Approval @Department',
                'Estimated Budget Allocation Approval @Controlling Officer',
                'Estimated Budget Allocation Approval @AAO',
                'Estimated Budget Allocation Approval @ Comptroller Cons.',
                'Estimated Budget Allocation Approval @Consolidated',
                'Estimated Budget Allocation Sanction @Department',
                'Revise Estimated Budget Allocation',
                'Revise Budget Allocation Approval @Department',
                'Revised Budget Allocation Approval @Controlling',
                'Revised Budget Allocation Approval @AAO',
                'Revised Budget Allocation Approval @ Comptroller Cons.',
                'Revised Budget Allocation Approval @Consolidated',
                'Revise Budget Allocation Sanction @Department',
                'Update Budget Sanction Amount',
            ],
            'Budget Reports': [
                'SOE Report',
                'BM2 Report',
                'AUC Report',
                'BM3 Report',
                'DDO Level Report',
                'BM 10 Report',
                'Consolidated Report',
                'DDO Wise SOE Wise Report',
                'Scheme Wise Budget Report',
                'Budget Reappropriation',
                'Budget Sub-Department Allocation',
                'Budget Reallocation',
                'Budget Control Register',
                'SNE Reports',
                'BM10 Consolidated',
                'SNE Report Consolidated',
                'Consolidated_Scheme_AllControllingReport',
            ],
        }
    },
}

# Allocation/Approval/Sanction Specs: slug -> (heading, grid_heading, cat_id, budget_type, mode, has_undo)
BUDGET_TXN_SPECS = {
    'actual_income': ('Create Actual Income Budget Allocation', 'List of Actual Income Budget', 1, 7, 'entry', False),
    'est_income': ('Create Estimated Income Budget Allocation', 'List of Estimated Income Budget', 1, 1, 'entry', False),
    'est_income_app_dept': ('Estimated Income Budget Allocation Approval @ Department', 'List of Approved Estimated Income Budget', 1, 1, 'dept', False),
    'est_income_sanc_dept': ('Estimated Income Budget Allocation Sanction @Department', 'List of Sanctioned Estimated Income Budget', 1, 1, 'sanction', False),
    'rev_income': ('Revise Estimated Income Budget Allocation', 'List of Revised Estimated Income Budget', 1, 3, 'entry', False),
    'rev_income_app_dept': ('Revise Income Budget Allocation Approval @Department', 'List of Approved Revised Income Budget', 1, 3, 'dept', False),
    'rev_income_sanc_dept': ('Revise Income Budget Allocation Sanction @Department', 'List of Sanction Revised Income Budget', 1, 3, 'sanction', False),
    'actual_exp': ('Create Actual Budget Allocation', 'List of Actual Expense Budget', 2, 7, 'entry', False),
    'est_exp': ('Create Estimated Budget Allocation', 'List of Estimated Expense Budget', 2, 1, 'entry', False),
    'est_exp_app_dept': ('Estimated Budget Allocation Approval @Department', 'List of Estimated Expense Budget', 2, 1, 'dept', False),
    'est_exp_app_co': ('Estimated Budget Allocation Approval @Controlling Officer', 'List of Estimated Expense Budget', 2, 1, 'co', False),
    'est_exp_app_aao': ('Estimated Budget Allocation Approval @AAO', 'List of Estimated Expense Budget', 2, 1, 'aao', False),
    'est_exp_app_compt': ('Estimated Budget Allocation Approval @ Comptroller Cons.', 'List of Estimated Expense Budget', 2, 1, 'compt_cons', False),
    'est_exp_app_cons': ('Estimated Budget Allocation Approval @Consolidated', 'List of Consolidated Estimated Expense Budget', 2, 1, 'consolidated', False),
    'est_exp_sanc_dept': ('Estimated Budget Allocation Sanction @Department', 'List of Sanctioned Estimated Expense Budget', 2, 1, 'sanction', False),
    'rev_exp': ('Revise Estimated Budget Allocation', 'List of Revised Estimated Expense Budget', 2, 3, 'entry', True),
    'rev_exp_app_dept': ('Revise Budget Allocation Approval @Department', 'List of Revised Expense Budget', 2, 3, 'dept', False),
    'rev_exp_app_co': ('Revised Budget Allocation Approval @Controlling', 'List of Revised Expense Budget', 2, 3, 'co', False),
    'rev_exp_app_aao': ('Revised Budget Allocation Approval @AAO', 'List of Revised Expense Budget', 2, 3, 'aao', False),
    'rev_exp_app_compt': ('Revised Budget Allocation Approval @ Comptroller Cons.', 'List of Revised Expense Budget', 2, 3, 'compt_cons', False),
    'rev_exp_app_cons': ('Revised Budget Allocation Approval @Consolidated', 'List of Consolidated Revised Expense Budget', 2, 3, 'consolidated', False),
    'rev_exp_sanc_dept': ('Revise Budget Allocation Sanction @Department', 'List of Sanctioned Revised Expense Budget', 2, 3, 'sanction', False),
    'update_sanction': ('Update Budget Sanction Amount (as on 1st April)', 'List of Budget Sanction Records', 2, 1, 'sanction_update', False),
}

# Exact bit-by-bit live UI configuration for all 16 Budget Allocation (Expenditure) pages
EXP_PAGE_CONFIG = {
    'actual_exp': {
        'layout': 'entry', 'form_heading': 'Create Actual Budget Allocation',
        'scheme_label': 'Scheme', 'has_manual_code': True, 'has_undo_btn': False,
        'show_search': False, 'suppress_zero': False,
        'list_heading': 'List of Actual Expense Budget', 'list_cols': 11,
        'hide_empty_list': True,
    },
    'est_exp': {
        'layout': 'entry', 'form_heading': 'Create Estimated Budget Allocation',
        'scheme_label': 'Scheme Name', 'has_manual_code': False, 'has_undo_btn': False,
        'show_search': 'fy_fund', 'suppress_zero': True,
        'list_heading': 'List of Estimated Expense Budget', 'list_cols': 13,
    },
    'est_exp_app_dept': {
        'layout': 'app_dept', 'form_heading': 'Estimated Budget Allocation Approval @Department',
        'unapproved_heading': 'List of Un-Approved Estimated Expense Budget',
        'approved_heading': 'List of Approved Estimated Expense Budget',
        'rejected_heading': 'List of Rejected Estimated Expense Budget',
        'status_label': 'Status', 'status_disabled': False, 'status_only_approve': False,
        'submit_checked': True, 'show_search': False, 'suppress_zero': True,
        'approved_cols': 11, 'cons_panel': None,
    },
    'est_exp_app_co': {
        'layout': 'app_dept', 'form_heading': 'Estimated Budget Allocation Approval @Controlling Officer',
        'unapproved_heading': 'List of Un-Approved Estimated Expense Budget',
        'approved_heading': 'List of Approved Estimated Expense Budget',
        'rejected_heading': 'List of Rejected Estimated Expense Budget',
        'status_label': 'Status', 'status_disabled': False, 'status_only_approve': False,
        'submit_checked': False, 'show_search': False, 'suppress_zero': True,
        'approved_cols': 11,
        'cons_panel': {'fields': 6, 'btype_disabled': False, 'has_undo': True, 'undo_disabled': True, 'draft_reports': True},
    },
    'est_exp_app_aao': {
        'layout': 'app_stream', 'form_heading': 'Estimated Budget Allocation Approval by AAO',
        'unapproved_heading': 'List of Un-Approved Estimated Expense Budget',
        'approved_heading': 'List of Approved Estimated Expense Budget',
        'rejected_heading': '',
        'status_label': 'Status', 'status_disabled': True, 'status_only_approve': False,
        'submit_checked': False, 'show_search': 'fy_fund_co', 'suppress_zero': False,
        'approved_cols': 11, 'cons_panel': None,
    },
    'est_exp_app_compt': {
        'layout': 'app_stream', 'form_heading': 'Estimated Budget Allocation Approval @Comptroller  Consolidated',
        'unapproved_heading': 'List of Un-Approved Estimated Expense Budget',
        'approved_heading': 'List of Approved Estimated Expense Budget',
        'rejected_heading': '',
        'status_label': 'Status', 'status_disabled': True, 'status_only_approve': False,
        'submit_checked': False, 'show_search': 'fy_fund_co', 'suppress_zero': False,
        'approved_cols': 11,
        'cons_panel': {'fields': 6, 'btype_disabled': False, 'has_undo': False, 'draft_reports': False},
    },
    'est_exp_app_cons': {
        'layout': 'app_cons', 'form_heading': 'Estimated Budget Allocation Approval @Consolidated',
        'unapproved_heading': 'List of Un-Approved Estimated Expense Consolidated Budget',
        'approved_heading': 'List of Approved Estimated Expense Consolidated Budget',
        'rejected_heading': '',
        'status_label': 'Status', 'status_disabled': False, 'status_only_approve': True,
        'submit_checked': False, 'show_search': False, 'suppress_zero': False,
        'approved_cols': 11, 'cons_panel': None,
    },
    'est_exp_sanc_dept': {
        'layout': 'app_dept', 'form_heading': 'Estimated Budget Allocation Sanction @Department',
        'unapproved_heading': 'List of Approved Estimated Expense Budget of Departments',
        'approved_heading': 'List of Sanctioned Estimated Expense Budget',
        'rejected_heading': 'List of Rejected Estimated Expense Budget',
        'status_label': 'Status', 'status_disabled': False, 'status_only_approve': False,
        'submit_checked': False, 'show_search': 'fy_fund', 'suppress_zero': True,
        'approved_cols': 12, 'cons_panel': None,
    },
    'rev_exp': {
        'layout': 'entry', 'form_heading': 'Revise Estimated Budget Allocation',
        'scheme_label': 'Scheme', 'has_manual_code': False, 'has_undo_btn': True,
        'show_search': False, 'suppress_zero': True,
        'list_heading': 'List of Revised Estimated Expense Budget', 'list_cols': 11,
    },
    'rev_exp_app_dept': {
        'layout': 'app_dept', 'form_heading': 'Revise Budget Allocation Approval @Department',
        'unapproved_heading': 'List of Un-Approved Revise Expense Budget',
        'approved_heading': 'List of Approved Revised Expense Budget',
        'rejected_heading': 'List of Rejected Revised Expense Budget',
        'status_label': 'STATUS', 'status_disabled': False, 'status_only_approve': False,
        'submit_checked': True, 'show_search': False, 'suppress_zero': True,
        'approved_cols': 11, 'cons_panel': None,
    },
    'rev_exp_app_co': {
        'layout': 'app_dept', 'form_heading': 'Revise Budget Allocation Approval @Department',
        'unapproved_heading': 'List of Un-Approved Revised Expense Budget',
        'approved_heading': 'List of Approved Revised Expense Budget',
        'rejected_heading': 'List of Rejected Revised Expense Budget',
        'status_label': 'STATUS', 'status_disabled': False, 'status_only_approve': False,
        'submit_checked': True, 'show_search': False, 'suppress_zero': True,
        'approved_cols': 11,
        'cons_panel': {'fields': 4, 'btype_disabled': True, 'has_undo': True, 'undo_disabled': False, 'draft_reports': False},
    },
    'rev_exp_app_aao': {
        'layout': 'app_stream', 'form_heading': 'Revised Budget Allocation Approval by AAO',
        'unapproved_heading': 'List of Un-Approved Revised Expense Budget',
        'approved_heading': 'List of Approved Revised Expense Budget',
        'rejected_heading': '',
        'status_label': 'Status', 'status_disabled': True, 'status_only_approve': False,
        'submit_checked': False, 'show_search': False, 'suppress_zero': False,
        'approved_cols': 11, 'cons_panel': None,
    },
    'rev_exp_app_compt': {
        'layout': 'app_stream', 'form_heading': 'Revised Budget Allocation Approval @Comptroller  Consolidated',
        'unapproved_heading': 'List of Un-Approved Revised Expense Budget',
        'approved_heading': 'List of Approved Revised Expense Budget',
        'rejected_heading': '',
        'status_label': 'Status', 'status_disabled': True, 'status_only_approve': False,
        'submit_checked': False, 'show_search': False, 'suppress_zero': False,
        'approved_cols': 11,
        'cons_panel': {'fields': 6, 'btype_disabled': True, 'has_undo': False, 'draft_reports': False},
    },
    'rev_exp_app_cons': {
        'layout': 'app_cons', 'form_heading': 'Revised Budget Allocation Approval @Consolidated',
        'unapproved_heading': 'List of Un-Approved Revised Expense Consolidated Budget',
        'approved_heading': 'List of Approved Revised Expense Consolidated Budget',
        'rejected_heading': '',
        'status_label': 'Status', 'status_disabled': False, 'status_only_approve': True,
        'submit_checked': False, 'show_search': False, 'suppress_zero': False,
        'approved_cols': 11, 'cons_panel': None,
    },
    'rev_exp_sanc_dept': {
        'layout': 'app_dept', 'form_heading': 'Revise Budget Allocation Sanction @Department',
        'unapproved_heading': 'List of Approved Revised Expense Budget of Departments',
        'approved_heading': 'List of Sanction Revised Expense Budget',
        'rejected_heading': 'List of Rejected Revised Expense Budget',
        'status_label': 'Status', 'status_disabled': False, 'status_only_approve': False,
        'submit_checked': True, 'show_search': False, 'suppress_zero': True,
        'approved_cols': 11, 'cons_panel': None,
    },
    'update_sanction': {
        'layout': 'update_sanction', 'form_heading': 'Update Budget Sanction Amount (as on 1st April)',
        'scheme_label': 'Scheme Name', 'show_search': False, 'suppress_zero': False,
    },
}


def _has_budget_access():
    uid = session.get('user_id')
    if not uid:
        return False
    if is_portal_admin(uid):
        return True
    try:
        mods = NavModel.get_user_modules(uid, session.get('selected_loc') or '') or []
        return any(str(m.get('pk_moduleId')) == '47' for m in mods)
    except Exception:
        return False


@budget_bp.before_request
def ensure_budget_module():
    is_api = request.path.startswith('/budget/api/') or request.is_json
    if 'user_id' not in session:
        return (jsonify({'error': 'Unauthorized'}), 401) if is_api else redirect(url_for('auth.login'))
    if not _has_budget_access():
        return (jsonify({'error': 'Forbidden'}), 403) if is_api else redirect(url_for('main.index'))
    session['current_module_id'] = 47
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
# FIRST PAGE / DASHBOARD WITH 4 INTERACTIVE HIGHCHARTS CARDS
# ------------------------------------------------------------------
@budget_bp.route('/')
@budget_bp.route('/dashboard')
def dashboard():
    fin_years = BudgetManagementModel.get_dashboard_fin_years()
    selected_fin_id = (request.args.get('fin_id') or '').strip() or BudgetManagementModel.get_default_dashboard_fin_id()
    stats = BudgetManagementModel.get_dashboard_stats(selected_fin_id)
    return render_template(
        'budget_management/dashboard.html',
        fin_years=fin_years,
        selected_fin_id=selected_fin_id,
        stats=stats,
    )


@budget_bp.route('/api/dashboard_stats')
def api_dashboard_stats():
    fin_id = (request.args.get('fin_id') or '').strip() or BudgetManagementModel.get_default_dashboard_fin_id()
    return jsonify(BudgetManagementModel.get_dashboard_stats(fin_id))


# ------------------------------------------------------------------
# CASCADING JSON APIS
# ------------------------------------------------------------------
@budget_bp.route('/api/schemes')
def api_schemes():
    return jsonify(BudgetManagementModel.get_schemes(request.args.get('fund_id')))


@budget_bp.route('/api/ddo_sectors')
def api_ddo_sectors():
    return jsonify(BudgetManagementModel.get_ddo_sectors(
        request.args.get('ddo_id', ''), request.args.get('fin_id', '')
    ))


@budget_bp.route('/api/ddo_cascaded_schemes')
def api_ddo_cascaded_schemes():
    return jsonify(BudgetManagementModel.get_ddo_cascaded_schemes(
        ddo_id=request.args.get('ddo_id', ''),
        fin_id=request.args.get('fin_id', ''),
        fund_id=request.args.get('fund_id', ''),
        sector_id=request.args.get('sector_id', ''),
    ))


@budget_bp.route('/api/fund_types_by_cat')
def api_fund_types_by_cat():
    return jsonify(BudgetManagementModel.get_fund_types_by_category(request.args.get('fund_cat_id', '')))


@budget_bp.route('/api/ddo_departments')
def api_ddo_departments():
    return jsonify(BudgetManagementModel.get_ddo_departments(request.args.get('ddo_id', '')))


@budget_bp.route('/api/bm10_worksheet')
def api_bm10_worksheet():
    return jsonify(BudgetManagementModel.get_bm10_worksheet(
        fin_id=request.args.get('fin_id', ''),
        ddo_id=request.args.get('ddo_id', ''),
        dept_id=request.args.get('dept_id', ''),
        anc_id=request.args.get('anc_id', 0),
    ))


@budget_bp.route('/api/exp_soe_lines')
def api_exp_soe_lines():
    return jsonify(BudgetManagementModel.get_exp_soe_entry_lines(
        budget_id=request.args.get('budget_id'),
        fin_id=request.args.get('fin_id', ''),
        ddo_id=request.args.get('ddo_id', ''),
        fund_id=request.args.get('fund_id', ''),
        sector_id=request.args.get('sector_id', 1),
        anc_id=request.args.get('anc_id'),
        budget_type_id=safe_int(request.args.get('btype_id'), 1),
    ))


@budget_bp.route('/api/exp_sanction_update_lines')
def api_exp_sanction_update_lines():
    return jsonify(BudgetManagementModel.get_sanction_update_budget(
        fin_id=request.args.get('fin_id', ''),
        ddo_id=request.args.get('ddo_id', ''),
        fund_id=request.args.get('fund_id', ''),
        sector_id=request.args.get('sector_id', 1),
        anc_id=request.args.get('anc_id', 0),
    ))


@budget_bp.route('/api/budget_lines/<int:budget_id>')
def api_budget_lines(budget_id):
    return jsonify(BudgetManagementModel.get_budget_lines(budget_id))


@budget_bp.route('/api/income_budget_lines')
def api_income_budget_lines():
    return jsonify(BudgetManagementModel.get_income_budget_lines(
        budget_id=request.args.get('budget_id'),
        fin_id=request.args.get('fin_id', ''),
        ddo_id=request.args.get('ddo_id', ''),
        sector_id=request.args.get('sector_id', 1),
    ))


@budget_bp.route('/api/income_pending_approvals')
def api_income_pending_approvals():
    return jsonify(BudgetManagementModel.get_income_pending_approvals(
        budget_type_id=safe_int(request.args.get('btype_id'), 1),
        mode=(request.args.get('mode') or 'dept').strip(),
        fin_id=request.args.get('fin_id', ''),
        ddo_id=request.args.get('ddo_id', ''),
        fund_id=request.args.get('fund_id', ''),
        sector_id=request.args.get('sector_id', ''),
        consolidated=(request.args.get('consolidated') == '1'),
    ))


@budget_bp.route('/api/approval_levels')
def api_approval_levels():
    return jsonify(BudgetManagementModel.get_approval_levels_filtered(
        request.args.get('ddo_id', ''), request.args.get('sector_id', '')
    ))


@budget_bp.route('/api/users')
def api_users():
    q = (request.args.get('q') or '').strip()
    return jsonify(BudgetManagementModel.get_users(q=q, limit=100))


@budget_bp.route('/api/scheme_sources/<int:anc_id>')
def api_scheme_sources(anc_id):
    return jsonify(BudgetManagementModel.get_scheme_sources(anc_id))


@budget_bp.route('/api/ddo_mapping_soes/<int:map_id>')
def api_ddo_mapping_soes(map_id):
    cat_id = safe_int(request.args.get('cat_id'), 2)
    return jsonify(BudgetManagementModel.get_mapped_items(map_id, cat_id=cat_id))


# ------------------------------------------------------------------
# MASTERS (ALL 19 LIVE BUDGET MASTERS — FULL CRUD + LIVE ORDER & PAGER)
# ------------------------------------------------------------------
@budget_bp.route('/master/<slug>', methods=['GET', 'POST'])
def master_page(slug):
    page = max(1, safe_int(request.args.get('page'), 1))
    per_page = 10  # Exact live GridView PageSize = 10
    uid = session.get('user_id')
    fy = BudgetManagementModel.get_active_fin_year(uid)

    if request.method == 'POST':
        act = (request.form.get('action') or 'SAVE').strip().upper()
        ok, msg = False, 'Unsupported action.'
        try:
            if slug == 'sub_department':
                ok, msg = (True, 'Sub-Department deleted.') if act == 'DELETE' and BudgetManagementModel.delete_sector(request.form.get('id')) else BudgetManagementModel.save_sector(request.form)
            elif slug == 'fund_category':
                ok, msg = (True, 'Fund Category deleted.') if act == 'DELETE' and BudgetManagementModel.delete_fund_category(request.form.get('id')) else BudgetManagementModel.save_fund_category(request.form)
            elif slug == 'fund_type':
                ok, msg = (True, 'Fund Type deleted.') if act == 'DELETE' and BudgetManagementModel.delete_fund_type(request.form.get('id')) else BudgetManagementModel.save_fund_type(request.form)
            elif slug == 'scheme_group':
                ok, msg = (True, 'Scheme Group deleted.') if act == 'DELETE' and BudgetManagementModel.delete_scheme_group(request.form.get('id')) else BudgetManagementModel.save_scheme_group(request.form)
            elif slug == 'approval_level':
                ok, msg = (True, 'Approval Level deleted.') if act == 'DELETE' and BudgetManagementModel.delete_approval_level(request.form.get('id')) else BudgetManagementModel.save_approval_level(request.form, uid)
            elif slug == 'approval_emp_map':
                ok, msg = (True, 'Mapping deleted.') if act == 'DELETE' and BudgetManagementModel.delete_approval_emp_mapping(request.form.get('id')) else BudgetManagementModel.save_approval_emp_mapping(request.form)
            elif slug == 'da_rate':
                ok, msg = (True, 'DA Rate deleted.') if act == 'DELETE' and BudgetManagementModel.delete_ada_rate(request.form.get('id')) else BudgetManagementModel.save_ada_rate(request.form)
            elif slug == 'approval_process_map':
                ok, msg = (True, 'Mapping deleted.') if act == 'DELETE' and BudgetManagementModel.delete_approval_process_mapping(request.form.get('id')) else BudgetManagementModel.save_approval_process_mapping(request.form)
            elif slug in ('major_head', 'minor_head', 'sub_major_head', 'sub_minor_head', 'govt_head_code'):
                ok, msg = (True, 'Record deleted.') if act == 'DELETE' and BudgetManagementModel.delete_head_code_master(slug, request.form.get('id')) else BudgetManagementModel.save_head_code_master(slug, request.form)
            elif slug == 'scheme_master':
                ok, msg = (True, 'Scheme deleted.') if act == 'DELETE' and BudgetManagementModel.delete_scheme(request.form.get('id')) else BudgetManagementModel.save_scheme(request.form, uid)
            elif slug == 'source_of_income':
                ok, msg = (True, 'Source of Income deleted.') if act == 'DELETE' and BudgetManagementModel.delete_source_of_income(request.form.get('id')) else BudgetManagementModel.save_source_of_income(request.form)
            elif slug == 'soe_group':
                ok, msg = (True, 'SOE Group deleted.') if act == 'DELETE' and BudgetManagementModel.delete_soe_group(request.form.get('id')) else BudgetManagementModel.save_soe_group(request.form, uid, session.get('selected_loc') or '')
            elif slug == 'soe_master':
                ok, msg = (True, 'SOE Master deleted.') if act == 'DELETE' and BudgetManagementModel.delete_soe(request.form.get('id')) else BudgetManagementModel.save_soe(request.form)
            elif slug in ('dept_scheme_map_inc', 'dept_soe_map_exp'):
                ok, msg = (True, 'Mapping deleted.') if act == 'DELETE' and BudgetManagementModel.delete_ddo_soe_mapping(request.form.get('id')) else BudgetManagementModel.save_ddo_soe_mapping(request.form, 1 if slug == 'dept_scheme_map_inc' else 2, uid)
        except Exception as ex:
            ok, msg = False, f'Error: {ex}'
        flash(msg, 'success' if ok else 'danger')
        return redirect(url_for('budget.master_page', slug=slug, **request.args.to_dict()))

    titles = {
        'sub_department': ('Sub-Department Master', 'List of Sub-Department(s)'),
        'fund_category': ('Fund Category Master', 'List of Fund Category(s)'),
        'fund_type': ('Fund Type Master', 'List of Fund Type(s)'),
        'scheme_group': ('Scheme Group Master', 'List of Scheme Group(s)'),
        'approval_level': ('Approval Level Master', 'List of Approval Level(s)'),
        'approval_emp_map': ('Budget Approval Level Employee Mapping', 'List of Mapped Employee(s)'),
        'da_rate': ('DA Rate Master', 'List of DA Rate(s)'),
        'approval_process_map': ('Approval Process Mapping', 'List of Approval Process Mapping Detail'),
        'major_head': ('Major Head', 'List of Major Head(s)'),
        'minor_head': ('Minor Head', 'List of Minor Head(s)'),
        'sub_major_head': ('Sub Major Head', 'List of Sub Major Head(s)'),
        'sub_minor_head': ('Sub Minor Head', 'List of Sub Minor Head(s)'),
        'govt_head_code': ('Govt. Head Code', 'List of Govt. Head Code(s)'),
        'scheme_master': ('Scheme Master', 'List of Scheme Code(s)'),
        'source_of_income': ('Source Of Income Master', 'Source(s) Of Income'),
        'soe_group': ('SOE Group Master', 'List of SOE Group(s)'),
        'soe_master': ('SOE Master', 'List of SOE(s)'),
        'dept_scheme_map_inc': ('Department & Scheme Mapping (Income)', 'List of Department & Scheme Mapping (Income)'),
        'dept_soe_map_exp': ('Department & SOE Mapping (Expenditure)', 'List of Department & SOE Mapping (Expenditure)'),
    }
    heading, grid_heading = titles.get(slug, ('Budget Master', 'List'))
    ctx = {'slug': slug, 'heading': heading, 'grid_heading': grid_heading, 'fy': fy, 'filters': request.args.to_dict()}
    rows, total = [], 0

    if slug == 'sub_department':
        rows, total = BudgetManagementModel.get_sectors_paginated(page, per_page)
    elif slug == 'fund_category':
        rows = BudgetManagementModel.get_fund_categories(); total = len(rows)
    elif slug == 'fund_type':
        rows = BudgetManagementModel.get_fund_types(include_dash=True); total = len(rows)
        ctx.update(fund_cats=BudgetManagementModel.get_fund_categories(), agencies=BudgetManagementModel.get_funding_agencies())
    elif slug == 'scheme_group':
        rows = BudgetManagementModel.get_scheme_groups(); total = len(rows)
        ctx.update(fund_types=BudgetManagementModel.get_fund_types())
    elif slug == 'approval_level':
        rows, total = BudgetManagementModel.get_approval_levels(page, per_page, request.args.get('ddo_id', ''))
        ctx.update(ddos=BudgetManagementModel.get_ddos(), sectors=BudgetManagementModel.get_sectors())
    elif slug == 'approval_emp_map':
        rows, total = BudgetManagementModel.get_approval_emp_mappings(
            page, per_page, request.args.get('ddo_id', ''), request.args.get('user_q', '').strip()
        )
        lvls = BudgetManagementModel.get_approval_levels_filtered()
        ctx.update(ddos=BudgetManagementModel.get_ddos(), sectors=BudgetManagementModel.get_sectors(),
                   levels=lvls, users=BudgetManagementModel.get_users())
    elif slug == 'da_rate':
        rows = BudgetManagementModel.get_ada_rates(); total = len(rows)
        ctx.update(fin_years=BudgetManagementModel.get_fin_years())
    elif slug == 'approval_process_map':
        rows, total = BudgetManagementModel.get_approval_process_mappings(page, per_page, request.args.get('ddo_id', ''), request.args.get('fund_id', ''))
        ctx.update(ddos=BudgetManagementModel.get_ddos(), sectors=BudgetManagementModel.get_sectors(),
                   fund_types=BudgetManagementModel.get_fund_types(), schemes=BudgetManagementModel.get_schemes(),
                   controlling_offices=BudgetManagementModel.get_controlling_offices(),
                   users=BudgetManagementModel.get_users())
    elif slug in ('major_head', 'minor_head', 'sub_major_head', 'sub_minor_head', 'govt_head_code'):
        rows = BudgetManagementModel.get_head_code_master(slug); total = len(rows)
        if slug == 'govt_head_code':
            ctx.update(majors=BudgetManagementModel.get_head_code_master('major_head'),
                       minors=BudgetManagementModel.get_head_code_master('minor_head'),
                       sub_majors=BudgetManagementModel.get_head_code_master('sub_major_head'),
                       sub_minors=BudgetManagementModel.get_head_code_master('sub_minor_head'))
    elif slug == 'scheme_master':
        rows, total = BudgetManagementModel.get_schemes_paginated(
            page, per_page,
            fund_id=request.args.get('fund_id', ''),
            q=request.args.get('q', '').strip(),
            fund_cat_id=request.args.get('fund_cat_id', ''),
            scheme_group_id=request.args.get('scheme_group_id', ''),
            scheme_code=request.args.get('scheme_code', '').strip(),
            is_active=request.args.get('is_active', ''),
        )
        ctx.update(
            govt_heads=BudgetManagementModel.get_head_code_master('govt_head_code'),
            fund_types=BudgetManagementModel.get_fund_types(include_dash=True),
            fund_cats=BudgetManagementModel.get_fund_categories(),
            scheme_groups=BudgetManagementModel.get_scheme_groups(),
            agencies=BudgetManagementModel.get_funding_agencies(),
            start_years=BudgetManagementModel.get_scheme_start_years(),
            sectors=BudgetManagementModel.get_sectors(),
        )
    elif slug == 'source_of_income':
        rows = BudgetManagementModel.get_sources_of_income(); total = len(rows)
    elif slug == 'soe_group':
        all_g = BudgetManagementModel.get_soe_groups()
        total = len(all_g)
        rows = all_g[(page - 1) * per_page : page * per_page]
        ctx.update(cats=BudgetManagementModel.get_budget_categories(), natures=BudgetManagementModel.get_budget_natures(),
                   rev_natures=BudgetManagementModel.get_revenue_natures())
    elif slug == 'soe_master':
        rows, total = BudgetManagementModel.get_soes_paginated(
            page, per_page,
            group_id=request.args.get('group_id', ''),
            cat_id=request.args.get('cat_id', ''),
            soe_code=request.args.get('soe_code', '').strip(),
            q=request.args.get('q', '').strip(),
        )
        ctx.update(
            soe_groups=BudgetManagementModel.get_soe_groups(),
            cats=BudgetManagementModel.get_budget_categories(),
            natures=BudgetManagementModel.get_budget_natures(),
            rev_natures=BudgetManagementModel.get_revenue_natures(),
        )
    elif slug in ('dept_scheme_map_inc', 'dept_soe_map_exp'):
        cat_id = 1 if slug == 'dept_scheme_map_inc' else 2
        rows, total = BudgetManagementModel.get_ddo_soe_mappings(cat_id, page, per_page, request.args.get('fin_id', ''), request.args.get('ddo_id', ''))
        ctx.update(fin_years=BudgetManagementModel.get_fin_years(), ddos=BudgetManagementModel.get_ddos(),
                   sectors=BudgetManagementModel.get_sectors(), fund_types=BudgetManagementModel.get_fund_types(),
                   schemes=BudgetManagementModel.get_schemes(),
                   map_schemes=BudgetManagementModel.get_all_schemes_for_mapping() if cat_id == 1 else [],
                   soes=BudgetManagementModel.get_soes(), natures=BudgetManagementModel.get_budget_natures())

    pagination, page_range = _paginate(page, per_page, total)
    ctx.update(rows=rows, pagination=pagination, page_range=page_range)
    return render_template('budget_management/master.html', **ctx)


# ------------------------------------------------------------------
# BUDGET ALLOCATION, APPROVAL & SANCTION (ALL 23 LIVE PAGES + PRINT PDF)
# ------------------------------------------------------------------
@budget_bp.route('/transaction/<slug>', methods=['GET', 'POST'])
def transaction_page(slug):
    spec = BUDGET_TXN_SPECS.get(slug)
    if not spec:
        return redirect(url_for('budget.transaction_page', slug='est_exp'))
    heading, grid_heading, cat_id, btype_id, mode, has_undo = spec
    uid = session.get('user_id')
    fy = BudgetManagementModel.get_budget_fin_year()
    default_ddo_id = BudgetManagementModel.get_user_default_ddo(uid)

    if request.method == 'POST':
        act = (request.form.get('action') or 'SAVE').strip().upper()
        if act == 'DELETE':
            ok, msg = BudgetManagementModel.delete_budget_proposal(request.form.get('id'))
            flash(msg, 'success' if ok else 'warning')
        elif act == 'UNDO_SUBMIT':
            ok, msg = BudgetManagementModel.undo_submit_budget(request.form.get('id'))
            flash(msg, 'success' if ok else 'warning')
        elif act == 'SANCTION_UPDATE_SOE':
            ok, msg = BudgetManagementModel.save_sanction_amount_update(request.form, uid)
            flash(msg, 'success' if ok else 'danger')
        elif act in ('FINALIZE_CONS', 'UNDO_FINALIZE_CONS'):
            ok, msg = BudgetManagementModel.finalize_consolidated_budget(request.form, btype_id, uid, undo=(act == 'UNDO_FINALIZE_CONS'))
            flash(msg, 'success' if ok else 'warning')
        elif act == 'APPROVE_EXP':
            ok, cat, msg = BudgetManagementModel.process_exp_approval(request.form, mode, uid)
            flash(msg, cat)
        elif act == 'APPROVE_INCOME':
            ids = [safe_int(x, 0) for x in request.form.getlist('budget_ids') if safe_int(x, 0)]
            if not ids:
                flash('Please select at least one Income budget proposal to process.', 'warning')
            else:
                st = request.form.get('action_status') or 'A'
                rem = request.form.get('remarks') or ''
                ok_cnt, msgs = 0, []
                for bid in ids:
                    ok, cat, msg = BudgetManagementModel.process_income_approval(bid, mode, st, rem, uid, request.form)
                    if ok:
                        ok_cnt += 1
                    else:
                        msgs.append(msg)
                if ok_cnt:
                    flash(f'Processed {ok_cnt} Income budget proposal(s) successfully.', 'success')
                elif msgs:
                    flash(msgs[0], 'warning')
        elif mode == 'entry' and act == 'SAVE':
            ok, msg = BudgetManagementModel.save_budget_proposal(request.form, cat_id, btype_id, uid)
            flash(msg, 'success' if ok else 'danger')
        else:
            ids = [safe_int(x, 0) for x in request.form.getlist('budget_ids') if safe_int(x, 0)]
            single = safe_int(request.form.get('budget_id'), 0)
            if single and single not in ids:
                ids.append(single)
            if not ids:
                flash('Please select at least one budget proposal.', 'warning')
            else:
                st = request.form.get('action_status') or 'A'
                rem = request.form.get('remarks') or ''
                new_amt = request.form.get('new_sanction_amount') if mode == 'sanction_update' else None
                letter_no = request.form.get('letter_no') or ''
                ok_cnt, msgs = 0, []
                for bid in ids:
                    ok, cat, msg = BudgetManagementModel.approve_or_sanction_budget(bid, mode, st, rem, uid, new_amt, letter_no)
                    if ok:
                        ok_cnt += 1
                    else:
                        msgs.append(msg)
                if ok_cnt:
                    flash(f'Processed {ok_cnt} budget proposal(s) successfully.', 'success')
                elif msgs:
                    flash(msgs[0], 'warning')
        return redirect(url_for('budget.transaction_page', slug=slug, **request.args.to_dict()))

    page = max(1, safe_int(request.args.get('page'), 1))
    filters = {
        'fin_id': request.args.get('fin_id', ''),
        'ddo_id': request.args.get('ddo_id', ''),
        'sector_id': request.args.get('sector_id', ''),
        'fund_id': request.args.get('fund_id', ''),
        'anc_id': request.args.get('anc_id', ''),
        'co_id': request.args.get('co_id', ''),
        'status': request.args.get('status', ''),
    }

    # Expenditure Budget Allocation (all 16 live pages) -> dedicated bit-by-bit live template
    if cat_id == 2:
        cfg = EXP_PAGE_CONFIG.get(slug, EXP_PAGE_CONFIG['est_exp'])
        fin_years = BudgetManagementModel.get_fin_years()
        ddos = BudgetManagementModel.get_ddos()
        sectors = BudgetManagementModel.get_ddo_sectors(default_ddo_id, fy['id'])
        fund_types = BudgetManagementModel.get_fund_types(include_dash=True)
        controlling_offices = BudgetManagementModel.get_controlling_offices() if cfg.get('show_search') == 'fy_fund_co' else []
        unapproved_rows, rejected_rows, undo_submit_rows = [], [], []
        if cfg['layout'] == 'entry':
            rows, total = BudgetManagementModel.get_budget_proposals(filters, cat_id=2, budget_type_id=btype_id, page=page, per_page=10)
            if cfg.get('has_undo_btn'):
                undo_submit_rows = BudgetManagementModel.get_undo_submit_exp_budgets(btype_id)
        elif cfg['layout'] == 'update_sanction':
            rows, total = [], 0
        else:
            unapproved_rows, rows, total, rejected_rows = BudgetManagementModel.get_exp_approval_queues(
                btype_id, mode, filters, page=page, per_page=10,
                user_id=uid, default_ddo_id=default_ddo_id, active_fin_id=fy['id'],
            )
        pagination, page_range = _paginate(page, 10, total)
        return render_template(
            'budget_management/exp_transaction.html',
            slug=slug, heading=heading, cfg=cfg, cat_id=cat_id, btype_id=btype_id,
            mode=mode, fy=fy, default_ddo_id=default_ddo_id,
            filters=filters, rows=rows, unapproved_rows=unapproved_rows, rejected_rows=rejected_rows,
            undo_submit_rows=undo_submit_rows, pagination=pagination, page_range=page_range,
            fin_years=fin_years, ddos=ddos, sectors=sectors, fund_types=fund_types,
            controlling_offices=controlling_offices,
        )

    list_filter = ''
    if cat_id == 1 and mode == 'dept':
        list_filter = 'approved'
    elif cat_id == 1 and mode == 'sanction':
        list_filter = 'sanctioned'
    rows, total = BudgetManagementModel.get_budget_proposals(filters, cat_id=cat_id, budget_type_id=btype_id, page=page, per_page=10, list_filter=list_filter)
    pagination, page_range = _paginate(page, 10, total)
    return render_template(
        'budget_management/transaction.html',
        slug=slug, heading=heading, grid_heading=grid_heading, cat_id=cat_id, btype_id=btype_id,
        mode=mode, has_undo=has_undo, fy=fy, default_ddo_id=default_ddo_id,
        filters=filters, rows=rows, pagination=pagination, page_range=page_range,
        fin_years=BudgetManagementModel.get_fin_years(), ddos=BudgetManagementModel.get_ddos(),
        sectors=BudgetManagementModel.get_ddo_sectors(default_ddo_id, fy['id']) if cat_id == 1 else BudgetManagementModel.get_sectors(),
        fund_types=BudgetManagementModel.get_fund_types(include_dash=(cat_id == 1)),
        schemes=BudgetManagementModel.get_schemes(filters['fund_id'] or None), soes=BudgetManagementModel.get_soes(),
        sources_of_income=BudgetManagementModel.get_sources_of_income() if cat_id == 1 else [],
        undo_submit_rows=BudgetManagementModel.get_undo_submit_income_budgets(btype_id) if slug == 'est_income' else [],
    )


@budget_bp.route('/print/<int:budget_id>')
def budget_print_pdf(budget_id):
    hdr = BudgetManagementModel.get_budget_header(budget_id)
    if not hdr:
        flash('Budget proposal not found.', 'warning')
        return redirect(url_for('budget.dashboard'))
    suppress_zero = (request.args.get('suppress_zero') == '1')
    is_cons = (request.args.get('consolidated') == '1')
    btype_upper = (hdr.get('budget_type') or '').strip().upper()
    if int(hdr.get('cat_id') or 2) == 1:
        inc_data = BudgetManagementModel.get_income_budget_lines(budget_id=budget_id)
        if 'ACT' in btype_upper:
            buf = build_actual_income_pdf(hdr, inc_data, suppress_zero=suppress_zero)
        else:
            buf = build_estimated_income_pdf(hdr, inc_data, suppress_zero=suppress_zero)
    elif is_cons:
        sc_code = (hdr.get('scheme_name') or '').split('/')[0].strip()
        exp_data = BudgetManagementModel.get_exp_soe_entry_lines(budget_id=budget_id)
        cons_rows = [
            {
                'nature_name': r.get('nature_name') or 'Revenue Expenditure (Recurring)',
                'group_code': r.get('group_code') or '',
                'group_name': r.get('group_name') or '',
                'soe_code': r.get('soe_code') or '',
                'soe_name': r.get('soe_name') or '',
                'act3': 0.0, 'act2': 0.0, 'act1': 0.0,
                'req_amt': float(r.get('app_amt') or r.get('amount') or 0.0),
            }
            for r in exp_data.get('rows', [])
        ]
        buf = build_consolidated_exp_pdf(
            hdr.get('fin_year') or '', hdr.get('fund_type') or '', sc_code, cons_rows,
            report_title=f"Consolidated {hdr.get('budget_type') or 'Estimated'},Approved (Expenditure) {hdr.get('fin_year') or ''}",
            suppress_zero=suppress_zero,
        )
    else:
        exp_data = BudgetManagementModel.get_exp_soe_entry_lines(budget_id=budget_id)
        buf = build_exp_allocation_pdf(hdr, exp_data, suppress_zero=suppress_zero)
    resp = make_response(buf.getvalue())
    resp.headers['Content-Type'] = 'application/pdf'
    resp.headers['Content-Disposition'] = f'inline; filename="Budget_{budget_id}.pdf"'
    return resp


# ------------------------------------------------------------------
# RE-APPROPRIATION, SUB-DEPARTMENT ALLOCATION & REALLOCATION (3 PAGES)
# ------------------------------------------------------------------
@budget_bp.route('/reappropriation/<slug>', methods=['GET', 'POST'])
def reappropriation_page(slug):
    titles = {
        'reappropriation': ('Budget Reappropriation', 'List of Reappropriation', 'Reappropriation', 'reapp'),
        'sub_dept_allocation': ('Budget Sub-Department Allocation', 'List of Allocation', 'Sub-Department Allocation', 'subdept'),
        'reallocation': ('Budget Reallocation', 'List of Reallocation', 'Reallocation', 'realloc'),
    }
    heading, grid_heading, ttype, mode = titles.get(slug, titles['reappropriation'])
    uid = session.get('user_id')
    fy = BudgetManagementModel.get_budget_fin_year()
    default_ddo_id = BudgetManagementModel.get_user_default_ddo(uid)

    if request.method == 'POST':
        ok, msg = BudgetManagementModel.save_reappropriation(request.form, uid, ttype)
        flash(msg, 'success' if ok else 'danger')
        return redirect(url_for('budget.reappropriation_page', slug=slug))

    page = max(1, safe_int(request.args.get('page'), 1))
    filters = {'fin_id': request.args.get('fin_id', ''), 'ddo_id': request.args.get('ddo_id', ''), 'fund_id': request.args.get('fund_id', '')}
    rows, total = BudgetManagementModel.get_reappropriations(filters, transfer_mode=mode, page=page, per_page=10)
    pagination, page_range = _paginate(page, 10, total)
    from datetime import datetime
    return render_template(
        'budget_management/reappropriation.html',
        slug=slug, heading=heading, grid_heading=grid_heading, mode=mode, fy=fy,
        default_ddo_id=default_ddo_id,
        today_dmy=datetime.now().strftime('%d/%m/%Y'),
        filters=filters, rows=rows, pagination=pagination, page_range=page_range,
        fin_years=BudgetManagementModel.get_fin_years(), ddos=BudgetManagementModel.get_ddos(),
        sectors=BudgetManagementModel.get_ddo_sectors(default_ddo_id, fy['id']),
        fund_types=BudgetManagementModel.get_fund_types(include_dash=True),
        schemes=[], soes=BudgetManagementModel.get_soes(),
    )


# ------------------------------------------------------------------
# ALL 14 BUDGET REPORTS + CRYSTAL PDF, WORD (.DOC), EXCEL & INLINE PIVOT
# ------------------------------------------------------------------
@budget_bp.route('/report/<slug>')
def report_page(slug):
    titles = {
        'soe_report': 'SOE Report',
        'bm2_report': 'BM2 Report',
        'auc_report': 'AUC,GUC Report',
        'bm3_report': 'BM3 Report',
        'ddo_level_report': 'DDO Level Report',
        'bm10_report': 'BM10 Report',
        'consolidated_report': 'Consolidated Report',
        'ddo_soe_report': 'DDO Wise SOE Wise Report',
        'scheme_wise_report': 'Scheme Wise Budget Report (Expense)',
        'budget_control_register': 'Budget Control Register',
        'sne_reports': 'SNE Report',
        'bm10_consolidated': 'BM10 Consolidated',
        'sne_consolidated': 'SNE Report Consolidated',
        'consolidated_all_controlling': 'Consolidated_Scheme_AllControllingReport',
    }
    heading = titles.get(slug, 'Budget Report')
    uid = session.get('user_id')
    fy = BudgetManagementModel.get_budget_fin_year()
    default_ddo_id = BudgetManagementModel.get_user_default_ddo(uid)
    viewed = (request.args.get('view') == '1')
    exp = (request.args.get('export') or '').lower()

    default_fin = '' if slug in ('bm10_report', 'sne_reports', 'bm10_consolidated', 'sne_consolidated') else fy['id']
    default_ddo = default_ddo_id if slug in ('bm3_report', 'ddo_level_report', 'budget_control_register') else ''

    filters = {
        'fin_id': request.args.get('fin_id', default_fin),
        'ddo_id': request.args.get('ddo_id', default_ddo),
        'dept_id': request.args.get('dept_id', ''),
        'sector_id': request.args.get('sector_id', ''),
        'fund_id': request.args.get('fund_id', ''),
        'anc_id': request.args.get('anc_id', ''),
        'soe_id': request.args.get('soe_id', ''),
        'budget_type_id': request.args.get('budget_type_id', '3' if slug in ('bm10_report', 'sne_reports', 'bm10_consolidated', 'sne_consolidated') else ''),
        'budget_cat_id': request.args.get('budget_cat_id', '2' if slug == 'soe_report' else ''),
        'based_on': request.args.get('based_on', 'Requested'),
        'report_criteria': request.args.get('report_criteria', ''),
        'as_on_date': request.args.get('as_on_date', ''),
        'report_type': request.args.get('report_type', ''),
        'fund_cat_id': request.args.get('fund_cat_id', ''),
        'suppress_zero': request.args.get('suppress_zero', ''),
    }

    headers, data, pivot, bm10_ws = [], [], None, None
    if viewed or exp:
        if slug == 'ddo_soe_report' and not exp:
            pivot = BudgetManagementModel.get_ddo_soe_pivot(
                fin_id=filters['fin_id'], fund_cat_id=filters['fund_cat_id'],
                btype_id=filters['budget_type_id'], fund_id=filters['fund_id'],
                suppress_zero=bool(filters['suppress_zero']),
            )
        elif slug == 'bm10_report' and not exp:
            bm10_ws = BudgetManagementModel.get_bm10_worksheet(
                fin_id=filters['fin_id'], ddo_id=filters['ddo_id'],
                dept_id=filters['dept_id'], anc_id=filters['anc_id'],
            )
        else:
            headers, data = BudgetManagementModel.get_report_data(slug, filters)

    if exp == 'excel':
        if slug in ('bm10_report', 'bm10_consolidated'):
            is_cons = (slug == 'bm10_consolidated')
            ws_obj = BudgetManagementModel.get_bm10_worksheet(
                fin_id=filters['fin_id'], ddo_id=filters['ddo_id'],
                dept_id=filters['dept_id'], anc_id=filters['anc_id'],
                consolidated=is_cons,
            )
            headers, data = bm10_excel_headers_and_rows(ws_obj, consolidated=is_cons)
        fname = 'BM10Reports.xlsx' if slug in ('bm10_report', 'bm10_consolidated') else f'budget_{slug}.xlsx'
        return _export_excel(fname, headers, data)
    if exp in ('doc', 'docx'):
        fin_nm, ddo_nm, sc_code, sc_desc, auc_info = fetch_auc_summary(
            filters['fin_id'] or fy['id'], filters['ddo_id'], filters['fund_id'], filters['anc_id']
        )
        docx_bytes = build_auc_docx_bytes(
            filters['report_type'] or 'AUC', fin_nm, ddo_nm, sc_code, sc_desc, auc_info
        )
        rt_slug = (filters['report_type'] or 'AUC').replace(' ', '_')
        resp = make_response(docx_bytes)
        resp.headers['Content-Type'] = 'application/vnd.openxmlformats-officedocument.wordprocessingml.document'
        resp.headers['Content-Disposition'] = f'attachment; filename="{rt_slug}_Report.docx"'
        return resp
    if exp == 'pdf':
        from app.db import DB as _DB
        sup_z = bool(filters.get('suppress_zero'))
        fin_id_eff = filters['fin_id'] or fy['id']
        fin_nm = _DB.fetch_scalar("SELECT CAST(YEAR(date1) AS VARCHAR(4)) + '-' + CAST(YEAR(date2) AS VARCHAR(4)) FROM SAL_Financial_Year WHERE pk_finid = ?", [fin_id_eff]) or fy['name']
        fund_nm = _DB.fetch_scalar("SELECT fundtype FROM fundtype_master WHERE pk_fundid = ?", [filters['fund_id']]) if filters['fund_id'] else 'All'
        sc_code = _DB.fetch_scalar("SELECT Headcode FROM Acct_HeadCode WHERE pk_anc = ?", [safe_int(filters['anc_id'], 0)]) if safe_int(filters['anc_id'], 0) else 'ALL'
        pdf_name = {
            'bm3_report': 'BM3 Report.pdf',
            'sne_consolidated': 'VacantPostConsolidated.pdf',
        }.get(slug, 'ExportedReport.pdf')

        if slug == 'soe_report':
            bcat_v = safe_int(filters.get('budget_cat_id'), 2) or 2
            buf = build_soe_report_pdf('Income' if bcat_v == 1 else 'Expenditure', fetch_soe_grouped(bcat_v))
        elif slug == 'bm2_report':
            fy_nm2, bm2_rows = fetch_bm2_rows(fin_id_eff, filters['fund_id'], filters['anc_id'])
            buf = build_bm2_report_pdf(fy_nm2 or fin_nm, fund_nm, sc_code, bm2_rows, suppress_zero=sup_z)
        elif slug == 'bm3_report':
            fy_nm3, blocks = fetch_bm3_blocks(fin_id_eff, filters['ddo_id'], filters['fund_id'], filters['sector_id'], filters['based_on'] or 'Requested')
            buf = build_bm3_report_pdf(fy_nm3 or fin_nm, blocks, suppress_zero=sup_z)
        elif slug == 'consolidated_report':
            bt_id = safe_int(filters.get('budget_type_id'), 1) or 1
            bt_nm = _DB.fetch_scalar("SELECT Description FROM BMS_BudgetType WHERE Pk_BudgetType = ?", [bt_id]) or 'Estimated'
            rt_nm = filters.get('report_type') or 'Approved'
            cons_rows = fetch_consolidated_exp_rows(fin_id_eff, filters['fund_id'], filters['anc_id'], bt_id, rt_nm)
            buf = build_consolidated_exp_pdf(
                fin_nm, fund_nm, sc_code, cons_rows,
                report_title=f"Consolidated {bt_nm},{rt_nm} (Expenditure) {fin_nm}",
                suppress_zero=sup_z,
            )
        elif slug in ('sne_reports', 'sne_consolidated'):
            rt_sne = filters.get('report_type') or 'Vacant Post'
            fy_sne, sne_rows = fetch_sne_data(rt_sne, fin_id_eff, filters['ddo_id'], filters['dept_id'], filters['anc_id'])
            buf = build_sne_report_pdf(rt_sne, fy_sne or fin_nm, sne_rows)
        else:
            buf = generate_crystal_pdf(
                title=f'BUDGET MANAGEMENT — {heading.upper()}',
                subtitle=f"Financial Year: {fin_nm} | Records: {len(data)}",
                filters_meta={'Report': heading, 'Rows': len(data)},
                headers=headers or ['S.No.', 'Details'], rows=data, landscape_mode=True,
                signature_labels=['Budget Assistant', 'AAO / Accounts Officer', 'Comptroller'],
            )
        resp = make_response(buf.getvalue())
        resp.headers['Content-Type'] = 'application/pdf'
        resp.headers['Content-Disposition'] = f'inline; filename="{pdf_name}"'
        return resp

    return render_template(
        'budget_management/report.html',
        slug=slug, heading=heading, fy=fy, default_ddo_id=default_ddo_id,
        filters=filters, viewed=viewed, headers=headers, data=data, pivot=pivot, bm10_ws=bm10_ws,
        fin_years=BudgetManagementModel.get_fin_years(), ddos=BudgetManagementModel.get_ddos(),
        sectors=BudgetManagementModel.get_ddo_sectors(filters['ddo_id'] or default_ddo_id, filters['fin_id'] or fy['id']),
        departments=BudgetManagementModel.get_ddo_departments(filters['ddo_id'] or default_ddo_id),
        fund_types=BudgetManagementModel.get_fund_types_by_category(filters['fund_cat_id']) if slug in ('ddo_soe_report', 'scheme_wise_report') else BudgetManagementModel.get_fund_types(include_dash=True),
        schemes=BudgetManagementModel.get_schemes(filters['fund_id'] or None) if slug in ('bm10_report', 'sne_reports', 'bm10_consolidated', 'sne_consolidated', 'auc_report') else BudgetManagementModel.get_ddo_cascaded_schemes(filters['ddo_id'], filters['fin_id'], filters['fund_id'], filters['sector_id']),
        soes=BudgetManagementModel.get_soes(),
        budget_types=BudgetManagementModel.get_budget_types(),
        fund_cats=BudgetManagementModel.get_fund_categories(),
    )
