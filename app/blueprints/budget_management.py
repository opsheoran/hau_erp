import io
import math
from flask import Blueprint, current_app, g, render_template, request, jsonify, session, redirect, url_for, flash, make_response
from openpyxl import Workbook
from app.models import NavModel
from app.models.budget_management import BudgetManagementModel
from app.blueprints.budget_reports_pdf import (
    bm10_excel_headers_and_rows,
    build_actual_income_pdf,
    build_auc_docx_bytes,
    build_bm10_excel_bytes,
    build_bm10_report_pdf,
    build_bm2_report_pdf,
    build_bm3_report_pdf,
    build_budget_control_register_pdf,
    build_consolidated_all_controlling_pdf,
    build_consolidated_exp_pdf,
    build_ddo_level_report_pdf,
    build_ddo_soe_pivot_pdf,
    build_dept_soe_draft_pdf,
    build_estimated_income_pdf,
    build_exp_allocation_pdf,
    build_revised_exp_pdf,
    build_scheme_wise_expense_pdf,
    build_sne_report_pdf,
    build_soe_report_pdf,
    build_styled_excel_bytes,
    fetch_auc_summary,
    fetch_bm2_rows,
    fetch_bm3_blocks,
    fetch_budget_control_register,
    fetch_consolidated_exp_rows,
    fetch_ddo_level_report,
    fetch_scheme_wise_expense,
    fetch_sne_data,
    fetch_soe_grouped,
)
from app.report_engine import generate_crystal_pdf
from app.security import is_portal_admin, safe_excel_cell, safe_filename, safe_int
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
                'Budget Tracking Report',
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
        'approved_cols': 10, 'cons_panel': None,
    },
    'est_exp_app_co': {
        'layout': 'app_dept', 'form_heading': 'Estimated Budget Allocation Approval @Controlling Officer',
        'unapproved_heading': 'List of Un-Approved Estimated Expense Budget',
        'approved_heading': 'List of Approved Estimated Expense Budget',
        'rejected_heading': 'List of Rejected Estimated Expense Budget',
        'status_label': 'Status', 'status_disabled': False, 'status_only_approve': False,
        'submit_checked': False, 'show_search': False, 'suppress_zero': True,
        'approved_cols': 10,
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
        'submit_checked': False, 'show_search': 'fy_fund', 'suppress_zero': False,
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
        'approved_cols': 10, 'cons_panel': None,
    },
    'rev_exp_app_co': {
        'layout': 'app_dept', 'form_heading': 'Revise Budget Allocation Approval @Department',
        'unapproved_heading': 'List of Un-Approved Revised Expense Budget',
        'approved_heading': 'List of Approved Revised Expense Budget',
        'rejected_heading': 'List of Rejected Revised Expense Budget',
        'status_label': 'STATUS', 'status_disabled': False, 'status_only_approve': False,
        'submit_checked': True, 'show_search': False, 'suppress_zero': True,
        'approved_cols': 10,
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


# Exact UM_WebPage_Mst caption mapping for OWASP A01 per-page RBAC enforcement
BUDGET_PAGE_CAPTION_MAP = {
    # Masters (19)
    ('master', 'sub_department'): 'Sub-Department Master',
    ('master', 'fund_category'): 'Fund Category Master',
    ('master', 'fund_type'): 'Fund Type Master',
    ('master', 'scheme_group'): 'Scheme Group Master',
    ('master', 'approval_level'): 'Approval Level Master',
    ('master', 'approval_emp_map'): 'Budget Approval Level Employee Mapping',
    ('master', 'da_rate'): 'DA Rate Master',
    ('master', 'approval_process_map'): 'Approval Process Mapping',
    ('master', 'major_head'): 'Major Head',
    ('master', 'minor_head'): 'Minor Head',
    ('master', 'sub_major_head'): 'Sub Major Head',
    ('master', 'sub_minor_head'): 'Sub Minor Head',
    ('master', 'govt_head_code'): 'Govt. Head Code',
    ('master', 'scheme_master'): 'Scheme Master',
    ('master', 'source_of_income'): 'Source Of Income Master',
    ('master', 'soe_group'): 'SOE Group Master',
    ('master', 'soe_master'): 'SOE Master',
    ('master', 'dept_scheme_map_inc'): 'Department & Scheme Mapping (Income)',
    ('master', 'dept_soe_map_exp'): 'Department & SOE Mapping (Expenditure)',
    # Transactions (23)
    ('transaction', 'actual_income'): 'Create Actual Income Budget Allocation',
    ('transaction', 'est_income'): 'Create Estimated Income Budget Allocation',
    ('transaction', 'est_income_app_dept'): 'Estimated Income Budget Allocation Approval @ Department',
    ('transaction', 'est_income_sanc_dept'): 'Estimated Income Budget Allocation Sanction @Department',
    ('transaction', 'rev_income'): 'Revise Estimated Income Budget Allocation',
    ('transaction', 'rev_income_app_dept'): 'Revise Income Budget Allocation Approval @Department',
    ('transaction', 'rev_income_sanc_dept'): 'Revise Income Budget Allocation Sanction @Department',
    ('transaction', 'actual_exp'): 'Create Actual Budget Allocation',
    ('transaction', 'est_exp'): 'Create Estimated Budget Allocation',
    ('transaction', 'est_exp_app_dept'): 'Estimated Budget Allocation Approval @Department',
    ('transaction', 'est_exp_app_co'): 'Estimated Budget Allocation Approval @Controlling Officer',
    ('transaction', 'est_exp_app_aao'): 'Estimated Budget Allocation Approval @AAO',
    ('transaction', 'est_exp_app_compt'): 'Estimated Budget Allocation Approval @ Comptroller Cons.',
    ('transaction', 'est_exp_app_cons'): 'Estimated Budget Allocation Approval @Consolidated',
    ('transaction', 'est_exp_sanc_dept'): 'Estimated Budget Allocation Sanction @Department',
    ('transaction', 'rev_exp'): 'Revise Estimated Budget Allocation',
    ('transaction', 'rev_exp_app_dept'): 'Revise Budget Allocation Approval @Department',
    ('transaction', 'rev_exp_app_co'): 'Revised Budget Allocation Approval @Controlling',
    ('transaction', 'rev_exp_app_aao'): 'Revised Budget Allocation Approval @AAO',
    ('transaction', 'rev_exp_app_compt'): 'Revised Budget Allocation Approval @ Comptroller Cons.',
    ('transaction', 'rev_exp_app_cons'): 'Revised Budget Allocation Approval @Consolidated',
    ('transaction', 'rev_exp_sanc_dept'): 'Revise Budget Allocation Sanction @Department',
    ('transaction', 'update_sanction'): 'Update Budget Sanction Amount',
    # Reappropriation / Sub-Dept / Reallocation (3)
    ('reappropriation', 'reappropriation'): 'Budget Reappropriation',
    ('reappropriation', 'sub_dept_allocation'): 'Budget Sub-Department Allocation',
    ('reappropriation', 'reallocation'): 'Budget Reallocation',
    # Reports (14) + Budget Tracking (1)
    ('report', 'soe_report'): 'SOE Report',
    ('report', 'bm2_report'): 'BM2 Report',
    ('report', 'auc_report'): 'AUC Report',
    ('report', 'bm3_report'): 'BM3 Report',
    ('report', 'ddo_level_report'): 'DDO Level Report',
    ('report', 'bm10_report'): 'BM 10 Report',
    ('report', 'consolidated_report'): 'Consolidated Report',
    ('report', 'ddo_soe_report'): 'DDO Wise SOE Wise Report',
    ('report', 'scheme_wise_report'): 'Scheme Wise Budget Report',
    ('report', 'budget_control_register'): 'Budget Control Register',
    ('report', 'sne_reports'): 'SNE Reports',
    ('report', 'bm10_consolidated'): 'BM10 Consolidated',
    ('report', 'sne_consolidated'): 'SNE Report Consolidated',
    ('report', 'consolidated_all_controlling'): 'Consolidated_Scheme_AllControllingReport',
    ('budget_tracking', ''): 'Budget Tracking Report',
}

_ALL_RIGHTS_TRUE = {'view': True, 'add': True, 'update': True, 'delete': True}
_ALL_RIGHTS_FALSE = {'view': False, 'add': False, 'update': False, 'delete': False}


def _norm_caption(txt):
    return " ".join(str(txt or '').strip().split()).lower()


def _get_budget_rights_map():
    """Return normalized {caption_lower: {view, add, update, delete}} for Module 47."""
    uid = session.get('user_id')
    if not uid:
        return {}
    loc = session.get('selected_loc') or ''
    rows = NavModel.get_user_page_rights(uid, loc) or []
    out = {}
    for r in rows:
        if str(r.get('fk_moduleId')) != '47':
            continue
        k = _norm_caption(r.get('PageName') or r.get('menucaption'))
        if not k:
            continue
        prev = out.get(k, _ALL_RIGHTS_FALSE)
        out[k] = {
            'view': bool(prev['view'] or r.get('AllowView')),
            'add': bool(prev['add'] or r.get('AllowAdd')),
            'update': bool(prev['update'] or r.get('AllowUpdate')),
            'delete': bool(prev['delete'] or r.get('AllowDelete')),
        }
    return out


def _get_page_right(caption):
    uid = session.get('user_id')
    if not uid:
        return dict(_ALL_RIGHTS_FALSE)
    if is_portal_admin(uid):
        return dict(_ALL_RIGHTS_TRUE)
    rmap = _get_budget_rights_map()
    return dict(rmap.get(_norm_caption(caption), _ALL_RIGHTS_FALSE))


def _has_any_page_right(captions):
    uid = session.get('user_id')
    if not uid:
        return False
    if is_portal_admin(uid):
        return True
    rmap = _get_budget_rights_map()
    return any(rmap.get(_norm_caption(c), _ALL_RIGHTS_FALSE)['view'] for c in captions)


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


def _deny_budget_access(is_api=False, msg='You do not have permission to access this Budget page.'):
    if is_api:
        return jsonify({'error': 'Forbidden'}), 403
    flash(msg, 'danger')
    return redirect(url_for('budget.dashboard'))


@budget_bp.before_request
def ensure_budget_module():
    is_api = request.path.startswith('/budget/api/') or request.is_json
    if 'user_id' not in session:
        return (jsonify({'error': 'Unauthorized'}), 401) if is_api else redirect(url_for('auth.login'))
    if not _has_budget_access():
        return (jsonify({'error': 'Forbidden'}), 403) if is_api else redirect(url_for('main.index'))
    session['current_module_id'] = 47
    session['ui_mode'] = 'standard'
    g.budget_page_right = dict(_ALL_RIGHTS_TRUE)

    # OWASP A01: Strict per-page UM_UserPageRights enforcement (matching live ERP)
    uid = session.get('user_id')
    if is_portal_admin(uid):
        return None
    ep = request.endpoint or ''
    va = request.view_args or {}
    req_caption = None
    if ep == 'budget.master_page':
        req_caption = BUDGET_PAGE_CAPTION_MAP.get(('master', va.get('slug', '')))
        if not req_caption:
            return _deny_budget_access(is_api)
    elif ep == 'budget.transaction_page':
        req_caption = BUDGET_PAGE_CAPTION_MAP.get(('transaction', va.get('slug', '')))
        if not req_caption:
            return _deny_budget_access(is_api)
    elif ep == 'budget.reappropriation_page':
        req_caption = BUDGET_PAGE_CAPTION_MAP.get(('reappropriation', va.get('slug', '')))
        if not req_caption:
            return _deny_budget_access(is_api)
    elif ep == 'budget.report_page':
        req_caption = BUDGET_PAGE_CAPTION_MAP.get(('report', va.get('slug', '')))
        if not req_caption:
            return _deny_budget_access(is_api)
    elif ep == 'budget.budget_tracking_report':
        req_caption = BUDGET_PAGE_CAPTION_MAP.get(('budget_tracking', ''))
    elif ep in ('budget.aao_pivot_excel', 'budget.api_aao_pivot_lines'):
        if not _has_any_page_right([
            'Estimated Budget Allocation Approval @AAO',
            'Revised Budget Allocation Approval @AAO',
            'Estimated Budget Allocation Approval @ Comptroller Cons.',
            'Revised Budget Allocation Approval @ Comptroller Cons.',
        ]):
            return _deny_budget_access(is_api)
        return None
    elif ep == 'budget.da_consolidated_excel':
        if not _has_any_page_right([
            'Estimated Budget Allocation Approval @Consolidated',
            'Revised Budget Allocation Approval @Consolidated',
        ]):
            return _deny_budget_access(is_api)
        return None
    elif ep == 'budget.budget_draft_report_pdf':
        if not _has_any_page_right([
            'Estimated Budget Allocation Approval @Controlling Officer',
            'Revised Budget Allocation Approval @Controlling',
            'Estimated Budget Allocation Approval @ Comptroller Cons.',
            'Revised Budget Allocation Approval @ Comptroller Cons.',
            'Estimated Budget Allocation Approval @AAO',
            'Revised Budget Allocation Approval @AAO',
        ]):
            return _deny_budget_access(is_api)
        return None

    if req_caption:
        pr = _get_page_right(req_caption)
        g.budget_page_right = pr
        if not pr['view']:
            return _deny_budget_access(is_api)
    return None


@budget_bp.context_processor
def inject_budget_page_right():
    return {'page_right': getattr(g, 'budget_page_right', dict(_ALL_RIGHTS_TRUE))}


def _paginate(page, per_page, total):
    tp = max(1, math.ceil(total / per_page))
    return (
        {'page': page, 'per_page': per_page, 'total': total, 'total_pages': tp, 'has_prev': page > 1, 'has_next': page < tp},
        get_pagination_range(page, tp),
    )


def _export_excel(filename, headers, rows, title='BUDGET MANAGEMENT REPORT', subtitle='', sheet_name='Report', freeze_col=1):
    xls_bytes = build_styled_excel_bytes(
        headers, rows, title=title, subtitle=subtitle, sheet_name=sheet_name, freeze_col=freeze_col
    )
    resp = make_response(xls_bytes)
    resp.headers['Content-Type'] = 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet'
    safe_fn = safe_filename(filename, default='Budget_Report', ext='.xlsx')
    resp.headers['Content-Disposition'] = f'attachment; filename="{safe_fn}"'
    return resp


# ------------------------------------------------------------------
# FIRST PAGE / DASHBOARD WITH 4 INTERACTIVE HIGHCHARTS CARDS
# ------------------------------------------------------------------
@budget_bp.route('/')
@budget_bp.route('/dashboard')
def dashboard():
    from app.cache import data_cache, cached_call
    fin_years = cached_call(data_cache, ('budget_dash_fy',), 180.0, BudgetManagementModel.get_dashboard_fin_years)
    selected_fin_id = (request.args.get('fin_id') or '').strip() or cached_call(
        data_cache, ('budget_dash_def_fy',), 180.0, BudgetManagementModel.get_default_dashboard_fin_id
    )
    stats = cached_call(
        data_cache, ('budget_dash_stats', str(selected_fin_id)), 120.0,
        lambda: BudgetManagementModel.get_dashboard_stats(selected_fin_id),
    )
    return render_template(
        'budget_management/dashboard.html',
        fin_years=fin_years,
        selected_fin_id=selected_fin_id,
        stats=stats,
    )


@budget_bp.route('/api/dashboard_stats')
def api_dashboard_stats():
    from app.cache import data_cache, cached_call
    fin_id = (request.args.get('fin_id') or '').strip() or cached_call(
        data_cache, ('budget_dash_def_fy',), 180.0, BudgetManagementModel.get_default_dashboard_fin_id
    )
    stats = cached_call(
        data_cache, ('budget_dash_stats', str(fin_id)), 120.0,
        lambda: BudgetManagementModel.get_dashboard_stats(fin_id),
    )
    return jsonify(stats)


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


@budget_bp.route('/api/ddo_cascaded_soes')
def api_ddo_cascaded_soes():
    return jsonify(BudgetManagementModel.get_ddo_cascaded_soes(
        ddo_id=request.args.get('ddo_id', ''),
        fin_id=request.args.get('fin_id', ''),
        fund_id=request.args.get('fund_id', ''),
        sector_id=request.args.get('sector_id', 0),
        anc_id=request.args.get('anc_id', 0),
    ))


@budget_bp.route('/api/fund_types_by_cat')
def api_fund_types_by_cat():
    return jsonify(BudgetManagementModel.get_fund_types_by_category(request.args.get('fund_cat_id', '')))


@budget_bp.route('/api/ddo_departments')
def api_ddo_departments():
    return jsonify(BudgetManagementModel.get_ddo_departments(request.args.get('ddo_id', '')))


@budget_bp.route('/api/soe_budget_balance')
def api_soe_budget_balance():
    return jsonify(BudgetManagementModel.get_soe_budget_balance(
        fin_id=request.args.get('fin_id', ''),
        ddo_id=request.args.get('ddo_id', ''),
        fund_id=request.args.get('fund_id', ''),
        sector_id=request.args.get('sector_id', 0),
        anc_id=request.args.get('anc_id', 0),
        soe_id=request.args.get('soe_id', 0),
    ))


@budget_bp.route('/api/reapp_create_soes')
def api_reapp_create_soes():
    fin_id = request.args.get('fin_id', '')
    from_soes = BudgetManagementModel.get_sanctioned_budget_soes(
        fin_id=fin_id,
        ddo_id=request.args.get('from_ddo_id', ''),
        fund_id=request.args.get('from_fund_id', ''),
        sector_id=request.args.get('from_sector_id', 0),
        anc_id=request.args.get('from_anc_id', 0),
    )
    to_ddo = request.args.get('to_ddo_id', '') or request.args.get('from_ddo_id', '')
    to_fund = request.args.get('to_fund_id', '') or request.args.get('from_fund_id', '')
    to_sec = request.args.get('to_sector_id', 0) or request.args.get('from_sector_id', 0)
    to_anc = request.args.get('to_anc_id', 0) or request.args.get('from_anc_id', 0)
    to_soes = BudgetManagementModel.get_sanctioned_budget_soes(
        fin_id=fin_id, ddo_id=to_ddo, fund_id=to_fund, sector_id=to_sec, anc_id=to_anc,
    )
    return jsonify({'from_soes': from_soes, 'to_soes': to_soes})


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
    uid = session.get('user_id')
    is_adm = is_portal_admin(uid)
    def_ddo = BudgetManagementModel.get_user_default_ddo(uid)
    bid_arg = safe_int(request.args.get('budget_id'), 0)
    is_cons = request.args.get('is_cons')
    if is_cons == '2':
        if bid_arg and not BudgetManagementModel.can_user_access_consolidated(bid_arg, uid, is_da=True, default_ddo_id=def_ddo, is_admin=is_adm):
            return jsonify({'error': 'Forbidden'}), 403
        return jsonify(BudgetManagementModel.get_consolidate_da_soe_lines(bid_arg))
    if is_cons == '1':
        if bid_arg and not BudgetManagementModel.can_user_access_consolidated(bid_arg, uid, is_da=False, default_ddo_id=def_ddo, is_admin=is_adm):
            return jsonify({'error': 'Forbidden'}), 403
        return jsonify(BudgetManagementModel.get_consolidate_soe_lines(bid_arg))
    if bid_arg and not BudgetManagementModel.can_user_access_budget(bid_arg, uid, default_ddo_id=def_ddo, is_admin=is_adm):
        return jsonify({'error': 'Forbidden'}), 403
    req_ddo = request.args.get('ddo_id', '') if is_adm else (def_ddo or request.args.get('ddo_id', ''))
    return jsonify(BudgetManagementModel.get_exp_soe_entry_lines(
        budget_id=bid_arg or None,
        fin_id=request.args.get('fin_id', ''),
        ddo_id=req_ddo,
        fund_id=request.args.get('fund_id', ''),
        sector_id=request.args.get('sector_id', 1),
        anc_id=request.args.get('anc_id'),
        budget_type_id=safe_int(request.args.get('btype_id'), 1),
        sort_mode=(request.args.get('mode') or '').strip(),
    ))


@budget_bp.route('/api/exp_sanction_update_lines')
def api_exp_sanction_update_lines():
    uid = session.get('user_id')
    is_adm = is_portal_admin(uid)
    def_ddo = BudgetManagementModel.get_user_default_ddo(uid)
    req_ddo = request.args.get('ddo_id', '') if is_adm else (def_ddo or request.args.get('ddo_id', ''))
    return jsonify(BudgetManagementModel.get_sanction_update_budget(
        fin_id=request.args.get('fin_id', ''),
        ddo_id=req_ddo,
        fund_id=request.args.get('fund_id', ''),
        sector_id=request.args.get('sector_id', 1),
        anc_id=request.args.get('anc_id', 0),
    ))


@budget_bp.route('/api/budget_lines/<int:budget_id>')
def api_budget_lines(budget_id):
    uid = session.get('user_id')
    def_ddo = BudgetManagementModel.get_user_default_ddo(uid)
    if not BudgetManagementModel.can_user_access_budget(budget_id, uid, default_ddo_id=def_ddo, is_admin=is_portal_admin(uid)):
        return jsonify({'error': 'Forbidden'}), 403
    return jsonify(BudgetManagementModel.get_budget_lines(budget_id))


@budget_bp.route('/api/income_budget_lines')
def api_income_budget_lines():
    uid = session.get('user_id')
    is_adm = is_portal_admin(uid)
    def_ddo = BudgetManagementModel.get_user_default_ddo(uid)
    bid_arg = safe_int(request.args.get('budget_id'), 0)
    if bid_arg and not BudgetManagementModel.can_user_access_budget(bid_arg, uid, default_ddo_id=def_ddo, is_admin=is_adm):
        return jsonify({'error': 'Forbidden'}), 403
    req_ddo = request.args.get('ddo_id', '') if is_adm else (def_ddo or request.args.get('ddo_id', ''))
    return jsonify(BudgetManagementModel.get_income_budget_lines(
        budget_id=bid_arg or None,
        fin_id=request.args.get('fin_id', ''),
        ddo_id=req_ddo,
        fund_id=request.args.get('fund_id', ''),
        sector_id=request.args.get('sector_id', 1),
        budget_type_id=request.args.get('btype_id'),
    ))


@budget_bp.route('/api/income_pending_approvals')
def api_income_pending_approvals():
    uid = session.get('user_id')
    is_adm = is_portal_admin(uid) or BudgetManagementModel._is_central_budget_officer(uid)
    def_ddo = BudgetManagementModel.get_user_default_ddo(uid)
    req_ddo = request.args.get('ddo_id', '') if is_adm else (def_ddo or request.args.get('ddo_id', ''))
    return jsonify(BudgetManagementModel.get_income_pending_approvals(
        budget_type_id=safe_int(request.args.get('btype_id'), 1),
        mode=(request.args.get('mode') or 'dept').strip(),
        fin_id=request.args.get('fin_id', ''),
        ddo_id=req_ddo,
        fund_id=request.args.get('fund_id', ''),
        sector_id=request.args.get('sector_id', ''),
        consolidated=(request.args.get('consolidated') == '1') and is_adm,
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
        pr = getattr(g, 'budget_page_right', _ALL_RIGHTS_TRUE)
        if act == 'DELETE' and not pr.get('delete'):
            flash('You do not have delete permission on this page.', 'danger')
            return redirect(url_for('budget.master_page', slug=slug, **request.args.to_dict()))
        if act != 'DELETE':
            is_upd = bool(safe_int(request.form.get('pk_id'), 0) or (request.form.get('pk_id') or '').strip())
            if (is_upd and not (pr.get('update') or pr.get('add'))) or (not is_upd and not pr.get('add')):
                flash('You do not have permission to save or modify records on this page.', 'danger')
                return redirect(url_for('budget.master_page', slug=slug, **request.args.to_dict()))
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
        except Exception:
            current_app.logger.exception('Budget master_page error for slug=%s action=%s', slug, act)
            ok, msg = False, 'Unable to complete the operation. Please check your input or contact the administrator.'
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
                   soes=(BudgetManagementModel.get_ddo_cascaded_soes(filters['ddo_id'] or default_ddo_id, filters['fin_id'] or fy['id'], filters['fund_id'], filters['sector_id'], filters['anc_id']) if slug == 'budget_control_register' else BudgetManagementModel.get_soes()), natures=BudgetManagementModel.get_budget_natures())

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
        is_adm = is_portal_admin(uid)
        enf_ddo = None if is_adm else (default_ddo_id or None)
        pr = getattr(g, 'budget_page_right', _ALL_RIGHTS_TRUE)
        if act == 'DELETE' and not pr.get('delete'):
            flash('You do not have delete permission on this page.', 'danger')
            return redirect(url_for('budget.transaction_page', slug=slug, **request.args.to_dict()))
        if act != 'DELETE' and not (pr.get('add') or pr.get('update')):
            flash('You do not have permission to perform this action on this page.', 'danger')
            return redirect(url_for('budget.transaction_page', slug=slug, **request.args.to_dict()))
        if act == 'DELETE':
            ok, msg = BudgetManagementModel.delete_budget_proposal(request.form.get('id'), user_id=uid, default_ddo_id=default_ddo_id, is_admin=is_adm)
            flash(msg, 'success' if ok else 'warning')
        elif act == 'UNDO_SUBMIT':
            ok, msg = BudgetManagementModel.undo_submit_budget(request.form.get('id'), user_id=uid, default_ddo_id=default_ddo_id, is_admin=is_adm)
            flash(msg, 'success' if ok else 'warning')
        elif act == 'UNDO_SUBMIT_FILTER':
            ok, msg = BudgetManagementModel.undo_submit_budget_by_filter(
                cat_id, btype_id,
                request.form.get('fin_id') or request.form.get('fin_id_hid') or '',
                request.form.get('ddo_id') or request.form.get('ddo_id_hid') or '',
                request.form.get('fund_id') or request.form.get('fund_id_hid') or '',
                request.form.get('sector_id') or request.form.get('sector_id_hid') or 1,
                request.form.get('anc_id') or request.form.get('anc_id_hid') or 0,
                enforce_ddo_id=enf_ddo,
            )
            flash(msg, 'success' if ok else 'warning')
        elif act == 'SANCTION_UPDATE_SOE':
            ok, msg = BudgetManagementModel.save_sanction_amount_update(request.form, uid, default_ddo_id=default_ddo_id, is_admin=is_adm)
            flash(msg, 'success' if ok else 'danger')
        elif act in ('FINALIZE_CONS', 'UNDO_FINALIZE_CONS'):
            ok, msg = BudgetManagementModel.finalize_consolidated_budget(
                request.form, btype_id, uid, undo=(act == 'UNDO_FINALIZE_CONS'), stage=mode, default_ddo_id=default_ddo_id
            )
            flash(msg, 'success' if ok else 'warning')
        elif act == 'APPROVE_EXP':
            ok, cat, msg = BudgetManagementModel.process_exp_approval(
                request.form, mode, uid, btype_id=btype_id, default_ddo_id=default_ddo_id, is_admin=is_adm
            )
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
                    ok, cat, msg = BudgetManagementModel.process_income_approval(
                        bid, mode, st, rem, uid, request.form, default_ddo_id=default_ddo_id, is_admin=is_adm
                    )
                    if ok:
                        ok_cnt += 1
                    else:
                        msgs.append(msg)
                if ok_cnt:
                    flash(f'Processed {ok_cnt} Income budget proposal(s) successfully.', 'success')
                elif msgs:
                    flash(msgs[0], 'warning')
        elif mode == 'entry' and act == 'SAVE':
            ok, msg = BudgetManagementModel.save_budget_proposal(
                request.form, cat_id, btype_id, uid, enforce_ddo_id=enf_ddo
            )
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
                    if not BudgetManagementModel.can_user_access_budget(bid, uid, default_ddo_id=default_ddo_id, is_admin=is_adm):
                        msgs.append('Unauthorized: You do not have access to this budget proposal.')
                        continue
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
    page_u = max(1, safe_int(request.args.get('page_u'), 1))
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
        fund_types = BudgetManagementModel.get_fund_types(include_dash=True, order_by_id=True)
        controlling_offices = BudgetManagementModel.get_sal_controlling_offices() if cfg.get('show_search') == 'fy_fund_co' else []
        unapproved_rows, unapp_total, rejected_rows, undo_submit_rows = [], 0, [], []
        if cfg['layout'] == 'entry':
            entry_filters = dict(filters)
            if slug != 'rev_exp' and not entry_filters.get('ddo_id') and default_ddo_id:
                entry_filters['ddo_id'] = default_ddo_id
            rows, total = BudgetManagementModel.get_budget_proposals(entry_filters, cat_id=2, budget_type_id=btype_id, page=page, per_page=10)
            if cfg.get('has_undo_btn'):
                undo_submit_rows = BudgetManagementModel.get_undo_submit_exp_budgets(btype_id)
        elif cfg['layout'] == 'update_sanction':
            rows, total = [], 0
        else:
            unapproved_rows, unapp_total, rows, total, rejected_rows = BudgetManagementModel.get_exp_approval_queues(
                btype_id, mode, filters, page=page, per_page=10,
                user_id=uid, default_ddo_id=default_ddo_id, active_fin_id=fy['id'], page_u=page_u,
            )
        pagination, page_range = _paginate(page, 10, total)
        unapp_pagination, unapp_page_range = _paginate(page_u, 10, unapp_total)
        has_pending_cons = BudgetManagementModel.has_pending_co_consolidation(uid, btype_id, default_ddo_id) if mode == 'co' else False
        return render_template(
            'budget_management/exp_transaction.html',
            slug=slug, heading=heading, cfg=cfg, cat_id=cat_id, btype_id=btype_id,
            mode=mode, fy=fy, default_ddo_id=default_ddo_id, is_admin=is_portal_admin(uid),
            has_pending_cons=has_pending_cons,
            filters=filters, rows=rows, unapproved_rows=unapproved_rows, rejected_rows=rejected_rows,
            undo_submit_rows=undo_submit_rows, pagination=pagination, page_range=page_range,
            unapp_pagination=unapp_pagination, unapp_page_range=unapp_page_range,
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
        mode=mode, has_undo=has_undo, fy=fy, default_ddo_id=default_ddo_id, is_admin=is_portal_admin(uid),
        filters=filters, rows=rows, pagination=pagination, page_range=page_range,
        fin_years=BudgetManagementModel.get_fin_years(), ddos=BudgetManagementModel.get_ddos(),
        sectors=BudgetManagementModel.get_ddo_sectors(default_ddo_id, fy['id']) if cat_id == 1 else BudgetManagementModel.get_sectors(),
        fund_types=BudgetManagementModel.get_fund_types(include_dash=(cat_id == 1), order_by_id=(cat_id == 1)),
        schemes=BudgetManagementModel.get_schemes(filters['fund_id'] or None), soes=BudgetManagementModel.get_soes(),
        sources_of_income=BudgetManagementModel.get_sources_of_income() if cat_id == 1 else [],
        undo_submit_rows=BudgetManagementModel.get_undo_submit_income_budgets(btype_id) if slug == 'est_income' else [],
    )


@budget_bp.route('/budget_tracking')
def budget_tracking_report():
    uid = session.get('user_id')
    fy = BudgetManagementModel.get_budget_fin_year()
    fin_id = (request.args.get('fin_id') or fy['id']).strip()
    btype_id = safe_int(request.args.get('btype_id'), 1)
    fund_id = (request.args.get('fund_id') or '').strip()
    co_id = (request.args.get('co_id') or '').strip()
    ddo_id = (request.args.get('ddo_id') or '').strip()
    pending_lvl = (request.args.get('pending_lvl') or '').strip()
    fmt = (request.args.get('fmt') or '').strip().lower()
    page = max(1, safe_int(request.args.get('page'), 1))

    rows, summary = BudgetManagementModel.get_budget_tracking_report(
        fin_id=fin_id, btype_id=btype_id, fund_id=fund_id,
        co_id=co_id, ddo_id=ddo_id, pending_lvl=pending_lvl,
    )
    if fmt == 'excel':
        headers = [
            'S.No.', 'Budget Code', 'Financial Year', 'Controlling Office', 'Department',
            'Fund Type', 'Sub-Department', 'Scheme', 'Proposed Amount (Rs.)',
            'Dept Submit', 'Dept Approve', 'CO Cons.', 'AAO Approve',
            'Comptroller Approve', 'Sanctioned', 'Pending Level',
        ]
        xrows = [
            [
                i, r['budget_code'], r['fin_year'], r['co_name'], r['ddo_name'],
                r['fund_type'], r['sector_name'], r['scheme_name'], round(float(r['req_amt'] or 0), 2),
                'Yes' if r['is_submit'] else 'No',
                'Yes' if r['is_approve'] else 'No',
                'Yes' if r['is_co_cons'] else 'No',
                'Yes' if r['is_aao'] else 'No',
                'Yes' if r['is_compt'] else 'No',
                'Yes' if r['is_sanction'] else 'No',
                r['pending_level'],
            ]
            for i, r in enumerate(rows, 1)
        ]
        return _export_excel(
            'Budget_Tracking_Report.xlsx', headers, xrows,
            title='BUDGET TRACKING LEVEL PENDING REPORT',
            subtitle=f'Financial Year: {fin_id} | Records: {len(rows)}',
            sheet_name='Budget Tracking',
        )

    per_page = 25
    total = len(rows)
    pagination, page_range = _paginate(page, per_page, total)
    page_rows = rows[(page - 1) * per_page : page * per_page]
    return render_template(
        'budget_management/budget_tracking.html',
        fin_years=BudgetManagementModel.get_fin_years(),
        fund_types=BudgetManagementModel.get_fund_types(include_dash=True, order_by_id=True),
        controlling_offices=BudgetManagementModel.get_sal_controlling_offices(),
        ddos=BudgetManagementModel.get_ddos(),
        filters={
            'fin_id': fin_id, 'btype_id': str(btype_id), 'fund_id': fund_id,
            'co_id': co_id, 'ddo_id': ddo_id, 'pending_lvl': pending_lvl,
        },
        rows=page_rows, summary=summary, pagination=pagination, page_range=page_range,
    )


@budget_bp.route('/print/<int:budget_id>')
def budget_print_pdf(budget_id):
    uid = session.get('user_id')
    def_ddo = BudgetManagementModel.get_user_default_ddo(uid)
    if not BudgetManagementModel.can_user_access_budget(budget_id, uid, default_ddo_id=def_ddo, is_admin=is_portal_admin(uid)):
        flash('You do not have permission to view or print this budget proposal.', 'danger')
        return redirect(url_for('budget.dashboard'))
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
    elif 'REV' in btype_upper:
        exp_data = BudgetManagementModel.get_exp_soe_entry_lines(budget_id=budget_id)
        buf = build_revised_exp_pdf(hdr, exp_data, suppress_zero=suppress_zero)
    else:
        exp_data = BudgetManagementModel.get_exp_soe_entry_lines(budget_id=budget_id)
        buf = build_exp_allocation_pdf(hdr, exp_data, suppress_zero=suppress_zero)
    resp = make_response(buf.getvalue())
    resp.headers['Content-Type'] = 'application/pdf'
    if int(hdr.get('cat_id') or 2) == 1 and 'ACT' in btype_upper:
        pdf_name = 'Actual Income Report.pdf'
    elif int(hdr.get('cat_id') or 2) == 1:
        pdf_name = f"{hdr.get('budget_type') or 'Estimated'} Income Report.pdf"
    else:
        pdf_name = f"Budget_{budget_id}.pdf"
    pdf_name = safe_filename(pdf_name, default=f'Budget_{budget_id}', ext='.pdf')
    resp.headers['Content-Disposition'] = f'inline; filename="{pdf_name}"'
    return resp


@budget_bp.route('/draft_report/<kind>')
def budget_draft_report_pdf(kind):
    uid = session.get('user_id')
    default_ddo_id = BudgetManagementModel.get_user_default_ddo(uid)
    fy = BudgetManagementModel.get_budget_fin_year()
    fin_id = (request.args.get('fin_id') or fy['id']).strip()
    fund_id = (request.args.get('fund_id') or '').strip()
    anc_id = safe_int(request.args.get('anc_id'), 0)
    btype_id = safe_int(request.args.get('btype_id'), 1)
    if not fund_id:
        flash('Please select Financial Year and Fund Type under Approve Consolidated Budget to view Draft Report.', 'warning')
        return redirect(request.referrer or url_for('budget.transaction_page', slug='est_exp_app_co'))
    data = BudgetManagementModel.get_draft_report_data(kind, fin_id, fund_id, anc_id, uid, default_ddo_id, btype_id)
    if kind == 'dept_soe':
        buf = build_dept_soe_draft_pdf(data)
        fname = safe_filename(f"Draft_Dept_SOE_{data['fy']}", default='Draft_Dept_SOE', ext='.pdf')
    else:
        buf = build_consolidated_exp_pdf(
            data['fy'], data['fund'], data['scheme'], data['rows'],
            report_title=f"Consolidated Draft SOE Wise Report ({data['ctrl_name'] or 'Controlling Office'}) {data['fy']}",
            suppress_zero=False,
        )
        fname = safe_filename(f"Draft_Consolidated_SOE_{data['fy']}", default='Draft_Consolidated_SOE', ext='.pdf')
    resp = make_response(buf.getvalue())
    resp.headers['Content-Type'] = 'application/pdf'
    resp.headers['Content-Disposition'] = f'inline; filename="{fname}"'
    return resp


@budget_bp.route('/api/aao_pivot_lines')
def api_aao_pivot_lines():
    uid = session.get('user_id')
    mode = (request.args.get('mode') or 'aao').strip()
    if mode not in ('aao', 'compt_cons'):
        mode = 'aao'
    if not BudgetManagementModel.can_user_access_stage(mode, uid, is_admin=is_portal_admin(uid)):
        return jsonify({'error': 'Forbidden'}), 403
    fin_id = (request.args.get('fin_id') or '').strip()
    fund_id = (request.args.get('fund_id') or '').strip()
    co_id = (request.args.get('co_id') or '').strip()
    btype_id = safe_int(request.args.get('btype_id'), 1)
    only_app = (request.args.get('approved') == '1')
    return jsonify(BudgetManagementModel.get_aao_pivot_matrix(fin_id, fund_id, co_id, btype_id=btype_id, mode=mode, only_approved=only_app))


@budget_bp.route('/aao_excel')
def aao_pivot_excel():
    uid = session.get('user_id')
    mode = (request.args.get('mode') or 'aao').strip()
    if mode not in ('aao', 'compt_cons'):
        mode = 'aao'
    if not BudgetManagementModel.can_user_access_stage(mode, uid, is_admin=is_portal_admin(uid)):
        return _deny_budget_access(is_api=False)
    fin_id = (request.args.get('fin_id') or '').strip()
    fund_id = (request.args.get('fund_id') or '').strip()
    co_id = (request.args.get('co_id') or '').strip()
    btype_id = safe_int(request.args.get('btype_id'), 1)
    data = BudgetManagementModel.get_aao_pivot_matrix(fin_id, fund_id, co_id, btype_id=btype_id, mode=mode, only_approved=True)
    soes = data['soes']
    meta = data['meta']
    headers = ['Sr. No.', 'Department', 'Sub-Department', 'Scheme Name'] + [s['name'] for s in soes] + ['Total']
    xrows = []
    soe_sums = [0.0] * len(soes)
    for idx, r in enumerate(data['rows'], 1):
        row_vals = []
        for si, s in enumerate(soes):
            v = float(r['vals'].get(str(s['id']), 0.0))
            soe_sums[si] += v
            row_vals.append(round(v, 2))
        xrows.append([idx, r['ddo_name'], r['sector_name'], r['scheme_name']] + row_vals + [round(float(r['total'] or 0), 2)])
    xrows.append(['', '', '', 'Grand Total'] + [round(v, 2) for v in soe_sums] + [round(float(data['grand_total'] or 0), 2)])
    safe_co = ''.join(ch if ch.isalnum() or ch in ('_', '-') else '_' for ch in (meta.get('co') or co_id))[:30]
    fname = f"Approved_SOE_Matrix_{meta.get('fy', fin_id)}_{safe_co}.xlsx"
    return _export_excel(
        fname, headers, xrows,
        title=f"CONSOLIDATED APPROVED SOE MATRIX ({meta.get('fy', fin_id)})",
        subtitle=f"Controlling Office: {meta.get('co', co_id)} | Fund Type: {meta.get('fund', fund_id)}",
        sheet_name='SOE Matrix', freeze_col=4,
    )


@budget_bp.route('/da_excel/<int:da_id>')
def da_consolidated_excel(da_id):
    uid = session.get('user_id')
    def_ddo = BudgetManagementModel.get_user_default_ddo(uid)
    if not BudgetManagementModel.can_user_access_consolidated(da_id, uid, is_da=True, default_ddo_id=def_ddo, is_admin=is_portal_admin(uid)):
        return _deny_budget_access(is_api=False)
    from app.db import DB
    hdr = DB.fetch_one("""
        SELECT C.pk_budgetIdDA, C.fk_finid, C.fk_fundType,
               ISNULL(CAST(YEAR(FY.date1) AS VARCHAR(4)) + '-' + CAST(YEAR(FY.date2) AS VARCHAR(4)), C.fk_finid) AS fy,
               ISNULL(F.fundtype, '') AS fund_type
        FROM BMS_Budget_Mst_ConsolidateDA C
        LEFT JOIN SAL_Financial_Year FY ON C.fk_finid = FY.pk_finid
        LEFT JOIN fundtype_master F ON C.fk_fundType = F.pk_fundid
        WHERE C.pk_budgetIdDA = ?
    """, [da_id])
    data = BudgetManagementModel.get_consolidate_da_soe_lines(da_id)
    headers = ['S.No.', 'SOE Group Code', 'SOE Group', 'SOE Code', 'SOE', 'Consolidated Amount (Rs.)', 'VC Approved Amount (Rs.)']
    xrows = [
        [i, r['group_code'], r['group_name'], r['soe_code'], r['soe_name'], round(float(r['amount'] or 0), 2), round(float(r['app_amt'] or 0), 2)]
        for i, r in enumerate(data['rows'], 1)
    ]
    xrows.append(['', '', '', '', 'Grand Total', round(sum(float(r['amount'] or 0) for r in data['rows']), 2), round(sum(float(r['app_amt'] or 0) for r in data['rows']), 2)])
    fy_lbl = hdr['fy'] if hdr else str(da_id)
    fund_lbl = hdr['fund_type'] if hdr else ''
    return _export_excel(
        f"University_Consolidated_{fy_lbl}_{fund_lbl}.xlsx".replace(' ', '_'),
        headers, xrows,
        title=f"UNIVERSITY CONSOLIDATED BUDGET ({fy_lbl})",
        subtitle=f"Fund Type: {fund_lbl}",
        sheet_name='Consolidated SOE', freeze_col=2,
    )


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
        pr = getattr(g, 'budget_page_right', _ALL_RIGHTS_TRUE)
        if not (pr.get('add') or pr.get('update')):
            flash('You do not have permission to save transfers on this page.', 'danger')
            return redirect(url_for('budget.reappropriation_page', slug=slug))
        enf_ddo = None if is_portal_admin(uid) else (default_ddo_id or None)
        if mode == 'subdept':
            ok, msg = BudgetManagementModel.save_sub_dept_allocation(
                request.form, uid, loc_id=session.get('selected_loc') or '', enforce_ddo_id=enf_ddo
            )
        else:
            ok, msg = BudgetManagementModel.save_reappropriation(
                request.form, uid, 'A' if mode == 'realloc' else 'R', enforce_ddo_id=enf_ddo
            )
        flash(msg, 'success' if ok else 'danger')
        return redirect(url_for('budget.reappropriation_page', slug=slug))

    page = max(1, safe_int(request.args.get('page'), 1))
    filters = {
        'fin_id': request.args.get('fin_id', fy['id']),
        'ddo_id': request.args.get('ddo_id', ''),
        'fund_id': request.args.get('fund_id', ''),
    }
    if mode == 'realloc':
        filters['from_ddo_id'] = default_ddo_id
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
        schemes=[], soes=BudgetManagementModel.get_expenditure_soes(),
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
        'co_id': request.args.get('co_id', ''),
        'suppress_zero': request.args.get('suppress_zero', ''),
    }

    headers, data, pivot, bm10_ws = [], [], None, None
    _direct_export_slugs = {'soe_report', 'bm2_report', 'bm3_report', 'ddo_level_report', 'bm10_report', 'bm10_consolidated', 'ddo_soe_report', 'scheme_wise_report', 'budget_control_register', 'auc_report', 'consolidated_report', 'sne_reports', 'sne_consolidated'}
    if viewed or exp:
        if exp in ('pdf', 'doc', 'docx', 'html') and slug in _direct_export_slugs:
            pass
        elif slug == 'ddo_soe_report' and not exp:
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

    if exp == 'html' and slug == 'bm10_report':
        ws_obj = BudgetManagementModel.get_bm10_worksheet(
            fin_id=filters['fin_id'], ddo_id=filters['ddo_id'],
            dept_id=filters['dept_id'], anc_id=filters['anc_id'],
        )
        return render_template('budget_management/bm10_html_report.html', bm10_ws=ws_obj, filters=filters)

    if exp == 'excel':
        if slug in ('bm10_report', 'bm10_consolidated'):
            is_cons = (slug == 'bm10_consolidated')
            ws_obj = BudgetManagementModel.get_bm10_worksheet(
                fin_id=filters['fin_id'], ddo_id=filters['ddo_id'],
                dept_id=filters['dept_id'], anc_id=filters['anc_id'],
                consolidated=is_cons,
            )
            xls_bytes = build_bm10_excel_bytes(ws_obj, consolidated=is_cons)
            resp = make_response(xls_bytes)
            resp.headers['Content-Type'] = 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet'
            resp.headers['Content-Disposition'] = 'attachment; filename="BM10Reports.xlsx"'
            return resp
        if slug == 'ddo_soe_report':
            pv = BudgetManagementModel.get_ddo_soe_pivot(
                fin_id=filters['fin_id'] or fy['id'], fund_cat_id=filters['fund_cat_id'],
                btype_id=filters['budget_type_id'], fund_id=filters['fund_id'],
                suppress_zero=bool(filters['suppress_zero']),
            )
            headers = ['Sr. No.', 'Scheme No.', 'Department'] + pv['soe_names'] + ['Total']
            data = [
                [pr['sno'], pr['scheme_no'], pr['ddo_name']] + [round(float(v or 0), 2) for v in pr['vals']] + [round(float(pr['total'] or 0), 2)]
                for pr in pv['rows']
            ]
            data.append(['Total Amount', '', ''] + [round(float(ct or 0), 2) for ct in pv['col_totals']] + [round(float(pv['grand_total'] or 0), 2)])
            sub = f"Fund Type: {pv['fund_name'] or 'All'}  |  Schemes/DDOs: {len(pv['rows'])}  |  Amount In Rs."
            return _export_excel(
                'DDO_Wise_SOE_Wise_Report.xlsx', headers, data,
                title=f"SOE WISE DEMAND OF FUNDS RAISED BY DEPARTMENTS FOR THE YEAR {pv['fy_name']}",
                subtitle=sub, sheet_name='DDO Wise SOE Wise', freeze_col=4,
            )
        if slug == 'scheme_wise_report':
            sw_meta, sw_rows, sw_tot = fetch_scheme_wise_expense(
                filters['fin_id'] or fy['id'],
                fund_cat_id=filters['fund_cat_id'],
                fund_id=filters['fund_id'],
                suppress_zero=bool(filters['suppress_zero']),
            )
            headers = [
                'Sr. No.', 'Scheme',
                f"Actual {sw_meta['prev_fy']}",
                f"Budget Provision {sw_meta['curr_fy']}",
                f"Revised Estimates {sw_meta['curr_fy']}",
                f"Budget Estimates {sw_meta['next_fy']}",
            ]
            data = [
                [
                    r['sno'], r['scheme'],
                    None if r['actual'] is None else float(r['actual']),
                    None if r['bp'] is None else float(r['bp']),
                    None if r['re'] is None else float(r['re']),
                    None if r['be'] is None else float(r['be']),
                ]
                for r in sw_rows
            ]
            data.append([
                '', 'Total',
                round(float(sw_tot['actual']), 2),
                round(float(sw_tot['bp']), 4),
                round(float(sw_tot['re']), 2),
                round(float(sw_tot['be']), 4),
            ])
            return _export_excel(
                'Scheme_Wise_Budget_Report_Expense.xlsx', headers, data,
                title=f"SUMMARY OF BUDGET ALLOCATION FOR {sw_meta['curr_fy']} IN RESPECT OF {sw_meta['fund_name']}",
                subtitle=f"Financial Year: {sw_meta['curr_fy']}  |  Schemes: {len(sw_rows)}  |  Rs. In Lacs",
                sheet_name='Scheme Wise Budget', freeze_col=3,
            )
        if slug == 'budget_control_register':
            bcr_meta, bcr_rows = fetch_budget_control_register(
                filters['fin_id'] or fy['id'], filters['ddo_id'] or default_ddo_id,
                filters['fund_id'], filters['sector_id'], filters['anc_id'], filters['soe_id'],
                criteria=filters['report_criteria'] or 'SU', as_on_date=filters['as_on_date'],
            )
            headers = ['SR. No.', 'BILL No.', 'DATE', 'AMOUNT (Rs.)', 'PROGRESSIVE AMOUNT', 'BALANCE AMOUNT', 'TREASURY No.', 'TREASURY DATE', 'Cheque No.', 'Cheque Date']
            data = [[r['sno'], r['bill_no'], r['bill_date'], r['amount'], r['progressive'], r['balance'], r['treasury_no'], r['treasury_date'], r['cheque_no'], r['cheque_date']] for r in bcr_rows]
            return _export_excel(
                'Budget_Control_Register.xlsx', headers, data,
                title=f"BUDGET CONTROL REGISTER ({bcr_meta['criteria_label'].upper()}) — {bcr_meta['fin_year']}",
                subtitle=f"DDO: {bcr_meta['ddo_name']} | Scheme: {bcr_meta['scheme_name']} | SOE: {bcr_meta['soe_name']} | Original: {bcr_meta['orig_budget']:.2f} | Revised: {bcr_meta['rev_budget']:.2f} | Re-App: {bcr_meta['reapp_budget']:.2f} | As On: {bcr_meta['as_on_date']}",
                sheet_name='Budget Control Register', freeze_col=4,
            )
        fname = f'budget_{slug}.xlsx'
        return _export_excel(fname, headers, data, title=heading.upper(), sheet_name=heading[:31])
    if exp in ('doc', 'docx'):
        fin_nm, ddo_nm, sc_code, sc_desc, auc_info = fetch_auc_summary(
            filters['fin_id'] or fy['id'], filters['ddo_id'], filters['fund_id'], filters['anc_id'], filters['sector_id']
        )
        doc_bytes = build_auc_docx_bytes(
            filters['report_type'] or 'AUC', fin_nm, ddo_nm, sc_code, sc_desc, auc_info
        )
        rt_slug = safe_filename(f"{(filters['report_type'] or 'AUC').replace(' ', '_')}_Report", default='AUC_Report', ext='.doc')
        resp = make_response(doc_bytes)
        resp.headers['Content-Type'] = 'application/msword'
        resp.headers['Content-Disposition'] = f'attachment; filename="{rt_slug}"'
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
            'bm10_report': 'BM10_Report.pdf',
            'ddo_soe_report': 'DDO_Wise_SOE_Wise_Report.pdf',
            'sne_consolidated': 'VacantPostConsolidated.pdf',
        }.get(slug, 'ExportedReport.pdf')

        if slug == 'soe_report':
            bcat_v = safe_int(filters.get('budget_cat_id'), 2) or 2
            buf = build_soe_report_pdf('Income' if bcat_v == 1 else 'Expenditure', fetch_soe_grouped(bcat_v))
        elif slug == 'bm2_report':
            fy_nm2, bm2_rows = fetch_bm2_rows(fin_id_eff, filters['fund_id'], filters['anc_id'])
            buf = build_bm2_report_pdf(fy_nm2 or fin_nm, fund_nm, sc_code, bm2_rows, suppress_zero=sup_z)
        elif slug == 'bm3_report':
            fy_nm3, blocks = fetch_bm3_blocks(
                fin_id_eff, filters['ddo_id'], filters['fund_id'],
                filters['sector_id'], filters['based_on'] or 'Requested',
                filters['dept_id'],
            )
            buf = build_bm3_report_pdf(fy_nm3 or fin_nm, blocks, suppress_zero=sup_z)
        elif slug == 'ddo_level_report':
            bcat_v = safe_int(filters.get('budget_cat_id'), 2) or 2
            btype_v = safe_int(filters.get('budget_type_id'), 1) or 1
            rt_nm = filters.get('report_type') or 'Requested'
            ddo_meta, ddo_rows = fetch_ddo_level_report(
                fin_id_eff, filters['ddo_id'], filters['fund_id'],
                filters['sector_id'], filters['anc_id'],
                report_type=rt_nm, budget_cat_id=bcat_v, budget_type_id=btype_v,
            )
            if not ddo_rows:
                flash('No Data to Print!', 'warning')
                return redirect(url_for('budget.report_page', slug=slug, **{k: v for k, v in filters.items() if v}))
            buf = build_ddo_level_report_pdf(ddo_meta, ddo_rows, suppress_zero=sup_z)
        elif slug in ('bm10_report', 'bm10_consolidated'):
            is_cons_bm10 = (slug == 'bm10_consolidated')
            ws_obj = BudgetManagementModel.get_bm10_worksheet(
                fin_id=fin_id_eff, ddo_id=filters['ddo_id'],
                dept_id=filters['dept_id'], anc_id=filters['anc_id'],
                consolidated=is_cons_bm10,
            )
            buf = build_bm10_report_pdf(ws_obj, consolidated=is_cons_bm10)
            if is_cons_bm10:
                pdf_name = 'BM10_Consolidated_Report.pdf'
        elif slug == 'consolidated_all_controlling':
            co_nm = _DB.fetch_scalar("SELECT Description FROM Sal_ControllingOffice_Mst WHERE pk_Controllid = ?", [filters['co_id']]) if filters.get('co_id') else ''
            buf = build_consolidated_all_controlling_pdf(fin_nm, fund_nm, co_nm, headers or [], data or [])
            pdf_name = 'Consolidated_Scheme_AllControllingReport.pdf'
        elif slug == 'ddo_soe_report':
            pv = BudgetManagementModel.get_ddo_soe_pivot(
                fin_id=fin_id_eff, fund_cat_id=filters['fund_cat_id'],
                btype_id=filters['budget_type_id'], fund_id=filters['fund_id'],
                suppress_zero=sup_z,
            )
            buf = build_ddo_soe_pivot_pdf(pv)
        elif slug == 'scheme_wise_report':
            sw_meta, sw_rows, sw_tot = fetch_scheme_wise_expense(
                fin_id_eff,
                fund_cat_id=filters['fund_cat_id'],
                fund_id=filters['fund_id'],
                suppress_zero=sup_z,
            )
            buf = build_scheme_wise_expense_pdf(sw_meta, sw_rows, sw_tot)
        elif slug == 'budget_control_register':
            bcr_meta, bcr_rows = fetch_budget_control_register(
                fin_id_eff, filters['ddo_id'] or default_ddo_id,
                filters['fund_id'], filters['sector_id'], filters['anc_id'], filters['soe_id'],
                criteria=filters['report_criteria'] or 'SU', as_on_date=filters['as_on_date'],
            )
            if not bcr_rows:
                flash('Record Not Found!', 'warning')
                return redirect(url_for('budget.report_page', slug=slug, **{k: v for k, v in filters.items() if v}))
            buf = build_budget_control_register_pdf(bcr_meta, bcr_rows)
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
            is_cons_sne = (slug == 'sne_consolidated')
            sne_meta, sne_rows = fetch_sne_data(
                rt_sne, fin_id_eff, filters['ddo_id'], filters['dept_id'], filters['anc_id'],
                consolidated=is_cons_sne,
            )
            buf = build_sne_report_pdf(rt_sne, sne_meta, sne_rows)
            sne_fname_map = {
                'Vacant Post': 'VacantPostConsolidated.pdf' if is_cons_sne else 'VacantPost.pdf',
                'Gratuity': 'GratuityReportConsolidated.pdf' if is_cons_sne else 'GratuityReport.pdf',
                'Leave Encashment': 'LeaveEncashment_Report_Consolidated.pdf' if is_cons_sne else 'LeaveEncashment_Report.pdf',
                'Fixed Medical Allowance': 'Fixed_Medical_Allowance_Report_Consolidated.pdf' if is_cons_sne else 'Fixed_Medical_Allowance_Report.pdf',
                'LTC': 'LTC_Report_Consolidated.pdf' if is_cons_sne else 'LTC_Report.pdf',
                'Total Post': 'Total_Post_Consolidated.pdf' if is_cons_sne else 'Total_Post.pdf',
            }
            pdf_name = sne_fname_map.get(rt_sne, pdf_name)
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
        pdf_name = safe_filename(pdf_name, default='ExportedReport', ext='.pdf')
        resp.headers['Content-Disposition'] = f'inline; filename="{pdf_name}"'
        return resp

    return render_template(
        'budget_management/report.html',
        slug=slug, heading=heading, fy=fy, default_ddo_id=default_ddo_id,
        filters=filters, viewed=viewed, headers=headers, data=data, pivot=pivot, bm10_ws=bm10_ws,
        fin_years=BudgetManagementModel.get_fin_years(), ddos=BudgetManagementModel.get_ddos(),
        sectors=BudgetManagementModel.get_ddo_sectors(filters['ddo_id'] or default_ddo_id, filters['fin_id'] or fy['id']),
        departments=([] if (slug in ('bm10_report', 'sne_reports', 'bm10_consolidated') and not filters['ddo_id']) else BudgetManagementModel.get_ddo_departments(filters['ddo_id'] or default_ddo_id)),
        fund_types=([] if (slug == 'scheme_wise_report' and not filters['fund_cat_id']) else (BudgetManagementModel.get_fund_types_by_category(filters['fund_cat_id']) if slug in ('ddo_soe_report', 'scheme_wise_report') else BudgetManagementModel.get_fund_types(include_dash=True))),
        schemes=BudgetManagementModel.get_schemes(filters['fund_id'] or None) if slug in ('bm10_report', 'sne_reports', 'bm10_consolidated', 'sne_consolidated', 'auc_report', 'consolidated_all_controlling') else BudgetManagementModel.get_ddo_cascaded_schemes(filters['ddo_id'], filters['fin_id'], filters['fund_id'], filters['sector_id']),
        soes=(BudgetManagementModel.get_ddo_cascaded_soes(filters['ddo_id'] or default_ddo_id, filters['fin_id'] or fy['id'], filters['fund_id'], filters['sector_id'], filters['anc_id']) if slug == 'budget_control_register' else BudgetManagementModel.get_soes()),
        budget_types=BudgetManagementModel.get_budget_types(),
        fund_cats=BudgetManagementModel.get_fund_categories(),
        controlling_offices=BudgetManagementModel.get_sal_controlling_offices() if slug == 'consolidated_all_controlling' else [],
    )
