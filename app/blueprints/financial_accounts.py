import io
import math
from datetime import datetime
from flask import Blueprint, current_app, render_template, request, jsonify, session, redirect, url_for, flash, make_response
from app.db import DB
from app.models import NavModel
from app.models.financial_accounts import FinancialAccountsModel
from app.blueprints.budget_reports_pdf import build_styled_excel_bytes
from app.report_engine import generate_crystal_pdf
from app.security import is_portal_admin, safe_date_iso, safe_excel_cell, safe_filename, safe_float, safe_int, safe_str
from app.utils import get_pagination_range

accounts_bp = Blueprint('accounts', __name__, template_folder='../templates/financial_accounts')

# Exact live menu hierarchy from UM_WebPage_Mst / https://hauiums.in/UMM/Admin_Home.aspx?MID=MTQ= (Module 14)
ACCOUNTS_MENU_CONFIG = {
    'Common Masters': {
        'Common Masters': {
            'Common Masters': ['Group Master'],
        }
    },
    'Accounts': {
        'Accounts': {
            'Account Masters': [
                'Parent Ledger Category Master',
                'Ledger Category Master',
                'Government ledger Code Master',
                'Ledger Code Master',
                'Ledger Master',
                'Manage Opening Balance',
                'Narration Master',
                'Change Financial Year',
                'Open Ledger',
                'Schedule Master',
            ],
            'Voucher Entry': [
                'Payment Voucher',
                'Receipt Voucher',
                'Contra Voucher',
                'Journal Voucher',
                'Voucher Approval',
                'Voucher UnApproval',
                'Voucher Cancellation',
                'Fixed Asset Entry',
            ],
            'Account Reports': [
                'Bank Book',
                'Cash Book',
                'Ledger Book Scheme Dependent',
                'Ledger Book',
                'Trial Balance',
                'Schedule',
                'Balance Sheet',
                'Classified Abstract Of Expenditure Report',
                'Month Wise Expense Report',
                'Deductions Details',
                'Cash (Receipt & Payment) Expense Report',
                'Cash (Receipt and Payment) Income Report',
                'Income & Expenditure Report',
                'Month Wise Ledger Report',
            ],
            'Bank Reconciliation': [
                'Bank Reconciliation Entry',
                'Bank Reconciliation Report',
            ],
            'Payments': [
                'Cheque Printing Process',
                'RTGS Transfer',
                'Approve Income Transfer Entry',
            ],
        }
    },
    'Annual Accounts': {
        'Annual Accounts': {
            'Schedule Reports (1 to 11)': [
                'Schedule 1 - Corpus/Capital Fund',
                'Schedule 2 - Reserves And Surplus',
                'Schedule 3 - Earmarked/Endowment Fund',
                'Schedule 4 - Secured Loans And Borrowings',
                'Schedule 5 - Unsecured Loans And Borrowings',
                'Schedule 6 - Deferred Credit Liabilities',
                'Schedule 7 - Current Liabilities And Provisions',
                'Schedule 8 - Fixed Assets',
                'Schedule 9 - Investments From Earmarked / Endowment Funds',
                'Schedule 10 - Investment Others',
                'Schedule 11 - Current Assets, Loans, Advances',
            ],
            'Schedule Reports (12 to 23)': [
                'Schedule 12 - Income From Sales / Service',
                'Schedule 13 - Grants And Subsidies',
                'Schedule 14 - Fees / Subscriptions',
                'Schedule 15 - Income From Investments',
                'Schedule 16 - Royalty / Publications',
                'Schedule 17 - Interest Earned',
                'Schedule 18 - Other Income',
                'Schedule 20 - Establishment Expenses',
                'Schedule 21 - Other Administrative Expenses',
                'Schedule 22 - Expenditure on Grants and Subsidies',
                'Schedule 23 - Interest',
            ],
        }
    },
    'Accounts Posting': {
        'Accounts Posting': {
            'Bill Posting': [
                'Bill Posting Configuration',
                'Voucher Approval Configuration',
                'Level Name Mapping Configuration',
                'SOE & Ledger Mapping',
                'Party Ledger Mapping',
                'Bill Posting',
                'Bill Reversal Process',
                'Bill Un-Posting Process',
            ],
        }
    },
    'Salary Process': {
        'Salary Process': {
            'Post Salary': [
                'Manage Voucher Marking & Cheque Entry',
                'Salary/Salary Arrear Configuration',
                'Salary/Salary Arrear Posting',
                'Bank Statement',
                'NPS Statement',
                'Arrear Bank Statement',
            ],
            'Bank Statements': [
                'Bank Statement Consolidate',
            ],
        }
    },
    'Receipt Accounting': {
        'Receipt Accounting': {
            'Receipt Accounting': [
                'Fee Type Master',
                'Receipt Configuration',
                'Receipt Challan',
                'Approve Receipt Challan',
                'Receipt Challan Posting',
                'Receipt Challan Posting Verification',
            ],
            'Receipt Accounting Reports': [
                'Month Wise Income Report',
                'Date Wise Income Report',
                'Department Monthly Income Report',
                'Department Yearly Income Report',
                'Security Report',
                'MonthWise Income Statement',
            ],
        }
    },
    'Reports': {
        'Reports': {
            'Account Reports': [
                'Monthly Bank Ledger',
                'Monthly Undrawn List',
                'GUC Report',
                'Manage GUC',
                'GUC Report New',
            ],
        }
    },
}


# Exact slug -> UM_WebPage_Mst.menucaption mapping for Module 14 per-page rights enforcement
_FA_MASTER_CAPTIONS = {
    'group_master': 'Group Master',
    'parent_ledger_cat': 'Parent Ledger Category Master',
    'ledger_cat': 'Ledger Category Master',
    'gov_ledger_code': 'Government ledger Code Master',
    'ledger_code': 'Ledger Code Master',
    'ledger_master': 'Ledger Master',
    'opening_balance': 'Manage Opening Balance',
    'narration_master': 'Narration Master',
    'change_fin_year': 'Change Financial Year',
    'open_ledger': 'Open Ledger',
    'schedule_master': 'Schedule Master',
    'fee_type_master': 'Fee Type Master',
    'receipt_config': 'Receipt Configuration',
    'bill_posting_config': 'Bill Posting Configuration',
    'voucher_approval_config': 'Voucher Approval Configuration',
    'level_name_config': 'Level Name Mapping Configuration',
    'soe_ledger_map': 'SOE & Ledger Mapping',
    'party_ledger_map': 'Party Ledger Mapping',
    'salary_arrear_config': 'Salary/Salary Arrear Configuration',
    'manage_guc': 'Manage GUC',
}
_FA_VOUCHER_CAPTIONS = {
    'payment': 'Payment Voucher',
    'receipt': 'Receipt Voucher',
    'contra': 'Contra Voucher',
    'journal': 'Journal Voucher',
    'approval': 'Voucher Approval',
    'unapproval': 'Voucher UnApproval',
    'cancellation': 'Voucher Cancellation',
    'fixed_asset': 'Fixed Asset Entry',
}
_FA_OPS_CAPTIONS = {
    'bank_reconcile_entry': 'Bank Reconciliation Entry',
    'bank_reconcile_report': 'Bank Reconciliation Report',
    'cheque_printing': 'Cheque Printing Process',
    'rtgs_transfer': 'RTGS Transfer',
    'approve_income_transfer': 'Approve Income Transfer Entry',
    'bill_posting': 'Bill Posting',
    'bill_reversal': 'Bill Reversal Process',
    'bill_unposting': 'Bill Un-Posting Process',
    'voucher_marking': 'Manage Voucher Marking & Cheque Entry',
    'salary_posting': 'Salary/Salary Arrear Posting',
    'receipt_challan': 'Receipt Challan',
    'approve_receipt_challan': 'Approve Receipt Challan',
    'post_receipt_challan': 'Receipt Challan Posting',
    'verify_receipt_challan': 'Receipt Challan Posting Verification',
}
_FA_REPORT_CAPTIONS = {
    'bank_book': 'Bank Book',
    'cash_book': 'Cash Book',
    'ledger_book_scheme': 'Ledger Book Scheme Dependent',
    'ledger_book': 'Ledger Book',
    'trial_balance': 'Trial Balance',
    'schedule_summary': 'Schedule',
    'balance_sheet': 'Balance Sheet',
    'classified_abstract': 'Classified Abstract Of Expenditure Report',
    'month_wise_expense': 'Month Wise Expense Report',
    'deductions_details': 'Deductions Details',
    'cash_rp_expense': 'Cash (Receipt & Payment) Expense Report',
    'cash_rp_income': 'Cash (Receipt and Payment) Income Report',
    'income_expenditure': 'Income & Expenditure Report',
    'month_wise_ledger': 'Month Wise Ledger Report',
    'month_wise_income': 'Month Wise Income Report',
    'date_wise_income': 'Date Wise Income Report',
    'dept_monthly_income': 'Department Monthly Income Report',
    'dept_yearly_income': 'Department Yearly Income Report',
    'security_report': 'Security Report',
    'monthwise_income_stmt': 'MonthWise Income Statement',
    'monthly_bank_ledger': 'Monthly Bank Ledger',
    'monthly_undrawn': 'Monthly Undrawn List',
    'guc_report': 'GUC Report',
    'guc_report_new': 'GUC Report New',
    'bank_statement': 'Bank Statement',
    'nps_statement': 'NPS Statement',
    'arrear_bank_statement': 'Arrear Bank Statement',
    'bank_statement_consolidate': 'Bank Statement Consolidate',
    'schedule_1': 'Schedule 1 - Corpus/Capital Fund',
    'schedule_2': 'Schedule 2 - Reserves And Surplus',
    'schedule_3': 'Schedule 3 - Earmarked/Endowment Fund',
    'schedule_4': 'Schedule 4 - Secured Loans And Borrowings',
    'schedule_5': 'Schedule 5 - Unsecured Loans And Borrowings',
    'schedule_6': 'Schedule 6 - Deferred Credit Liabilities',
    'schedule_7': 'Schedule 7 - Current Liabilities And Provisions',
    'schedule_8': 'Schedule 8 - Fixed Assets',
    'schedule_9': 'Schedule 9 - Investments From Earmarked / Endowment Funds',
    'schedule_10': 'Schedule 10 - Investment Others',
    'schedule_11': 'Schedule 11 - Current Assets, Loans, Advances',
    'schedule_12': 'Schedule 12 - Income From Sales / Service',
    'schedule_13': 'Schedule 13 - Grants And Subsidies',
    'schedule_14': 'Schedule 14 - Fees / Subscriptions',
    'schedule_15': 'Schedule 15 - Income From Investments',
    'schedule_16': 'Schedule 16 - Royalty / Publications',
    'schedule_17': 'Schedule 17 - Interest Earned',
    'schedule_18': 'Schedule 18 - Other Income',
    'schedule_19': 'Schedule 19 - Increase / Decrease in Stock of Finished Goods',
    'schedule_20': 'Schedule 20 - Establishment Expenses',
    'schedule_21': 'Schedule 21 - Other Administrative Expenses',
    'schedule_22': 'Schedule 22 - Expenditure on Grants and Subsidies',
    'schedule_23': 'Schedule 23 - Interest',
}


def _get_fa_page_rights(uid, loc_id, caption):
    """Return {'view','add','update','delete'} for a Module 14 page at loc_id from UM_UserPageRights (cached in auth_cache)."""
    if not uid:
        return {'view': False, 'add': False, 'update': False, 'delete': False}
    if is_portal_admin(uid) or NavModel._is_super_admin(uid):
        return {'view': True, 'add': True, 'update': True, 'delete': True}
    if not caption:
        return {'view': True, 'add': True, 'update': True, 'delete': True}
    from app.cache import auth_cache, cached_call
    uid_s, loc_s = str(uid), str(loc_id or '')

    def _load_rights_map():
        rows = DB.fetch_all("""
            SELECT W.menucaption,
                CASE WHEN ISNULL(UP.AllowView, 0) IN (1, '1', 'True') THEN 1 ELSE 0 END AS v,
                CASE WHEN ISNULL(UP.AllowAdd, 0) IN (1, '1', 'True') THEN 1 ELSE 0 END AS a,
                CASE WHEN ISNULL(UP.AllowUpdate, 0) IN (1, '1', 'True') THEN 1 ELSE 0 END AS u,
                CASE WHEN ISNULL(UP.AllowDelete, 0) IN (1, '1', 'True') THEN 1 ELSE 0 END AS d
            FROM UM_UserPageRights UP
            INNER JOIN UM_UserModuleDetails UD ON UP.fk_usermoddetailId = UD.pk_usermoddetailId
            INNER JOIN UM_WebPage_Mst W ON UP.fk_webpageId = W.pk_webpageId
            WHERE UD.fk_userId = ? AND UD.fk_locid = ? AND W.fk_moduleId = 14
              AND ISNULL(LTRIM(RTRIM(W.pagepath)), '') NOT IN ('', '#')
        """, [uid_s, loc_s])
        rmap = {}
        for r in rows:
            rcap = ' '.join((r.get('menucaption') or '').replace('\xa0', ' ').split()).lower()
            cur = rmap.get(rcap)
            if not cur or r['v'] > cur['v'] or r['a'] > cur['a']:
                rmap[rcap] = r
        return rmap

    rights_map = cached_call(auth_cache, ('fa_page_rights_map', uid_s, loc_s), 300, _load_rights_map)
    norm_cap = ' '.join(caption.replace('\xa0', ' ').split()).lower()
    best = rights_map.get(norm_cap)
    if not best:
        return {'view': False, 'add': False, 'update': False, 'delete': False}
    return {'view': bool(best['v']), 'add': bool(best['a']), 'update': bool(best['u']), 'delete': bool(best['d'])}


def _has_accounts_access():
    uid = session.get('user_id')
    if not uid:
        return False
    if is_portal_admin(uid):
        return True
    try:
        mods = NavModel.get_user_modules(uid, session.get('selected_loc') or '') or []
        return any(str(m.get('pk_moduleId')) == '14' for m in mods)
    except Exception:
        return False


@accounts_bp.before_request
def ensure_accounts_module():
    is_api = request.path.startswith('/accounts/api/') or request.is_json
    if 'user_id' not in session:
        return (jsonify({'error': 'Unauthorized'}), 401) if is_api else redirect(url_for('auth.login'))
    if not _has_accounts_access():
        return (jsonify({'error': 'Forbidden'}), 403) if is_api else redirect(url_for('main.index'))
    session['current_module_id'] = 14
    session['ui_mode'] = 'standard'


def _paginate(page, per_page, total):
    tp = max(1, math.ceil(total / per_page))
    return (
        {'page': page, 'per_page': per_page, 'total': total, 'total_pages': tp, 'has_prev': page > 1, 'has_next': page < tp},
        get_pagination_range(page, tp),
    )


def _export_excel(filename, headers, rows, title='FINANCIAL ACCOUNTS REPORT', subtitle=''):
    clean_headers = [safe_excel_cell(h) for h in headers]
    clean_rows = [[safe_excel_cell(v) for v in r] for r in rows]
    xlsx_bytes = build_styled_excel_bytes(
        headers=clean_headers,
        rows=clean_rows,
        title=title or 'FINANCIAL ACCOUNTS REPORT',
        subtitle=subtitle or '',
        sheet_name='Report',
    )
    resp = make_response(xlsx_bytes)
    resp.headers['Content-Type'] = 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet'
    resp.headers['Content-Disposition'] = f'attachment; filename="{safe_filename(filename, "report.xlsx")}"'
    return resp


def _is_central_accounts_office(uid, loc_id):
    if is_portal_admin(uid) or NavModel._is_super_admin(uid):
        return True
    default_ddo_id, _ = FinancialAccountsModel.get_default_ddo_for_location(loc_id)
    return default_ddo_id == 'VC-37'


# ------------------------------------------------------------------
# FINANCIAL ACCOUNTS HOME DASHBOARD (2 LIVE HIGHCHARTS CARDS)
# ------------------------------------------------------------------
@accounts_bp.route('/dashboard')
def dashboard():
    uid = session.get('user_id')
    fin_years = FinancialAccountsModel.get_fin_years()
    selected_fin_id = (request.args.get('fin_id') or '').strip() or FinancialAccountsModel.get_default_dashboard_fin_id()
    default_loc_id = _resolve_active_loc_id() or (DB.fetch_scalar("SELECT TOP 1 pk_locid FROM Location_Mst WHERE locname LIKE '%Comptroller%'") or '')
    if is_portal_admin(uid) or NavModel._is_super_admin(uid):
        locations = FinancialAccountsModel.get_locations()
    else:
        locations = DB.fetch_all("""
            SELECT DISTINCT L.pk_locid AS id, L.locname AS name
            FROM UM_UserModuleDetails UD
            INNER JOIN Location_Mst L ON UD.fk_locid = L.pk_locid
            WHERE UD.fk_userId = ? AND UD.fk_moduleId = 14 AND ISNULL(L.locname, '') <> ''
            ORDER BY L.locname
        """, [str(uid)]) or [l for l in FinancialAccountsModel.get_locations() if str(l['id']) == str(default_loc_id)]
    chart_data = FinancialAccountsModel.get_dashboard_voucher_stats(selected_fin_id, default_loc_id)
    if not chart_data['categories'] and _is_central_accounts_office(uid, default_loc_id):
        chart_data = FinancialAccountsModel.get_dashboard_voucher_stats(selected_fin_id, '')
    return render_template(
        'financial_accounts/dashboard.html',
        fin_years=fin_years, selected_fin_id=selected_fin_id,
        locations=locations, default_loc_id=default_loc_id,
        chart_data=chart_data,
    )


@accounts_bp.route('/api/dashboard_stats')
def api_dashboard_stats():
    uid = session.get('user_id')
    active_loc = _resolve_active_loc_id()
    req_loc = (request.args.get('loc_id') or '').strip()
    if not (is_portal_admin(uid) or NavModel._is_super_admin(uid)):
        allowed_locs = {
            str(r['fk_locid'])
            for r in DB.fetch_all("SELECT DISTINCT fk_locid FROM UM_UserModuleDetails WHERE fk_userId = ? AND fk_moduleId = 14", [str(uid)])
        }
        if req_loc and req_loc not in allowed_locs:
            req_loc = active_loc
        elif not req_loc and not _is_central_accounts_office(uid, active_loc):
            req_loc = active_loc
    return jsonify(FinancialAccountsModel.get_dashboard_voucher_stats(
        fin_id=request.args.get('fin_id', ''),
        loc_id=req_loc,
    ))


# ------------------------------------------------------------------
# CASCADING JSON APIS
# ------------------------------------------------------------------
@accounts_bp.route('/api/schemes')
def api_schemes():
    fund_id = (request.args.get('fund_id') or '').strip()
    if not fund_id:
        return jsonify([])
    return jsonify(FinancialAccountsModel.get_schemes(fund_id))


@accounts_bp.route('/api/ledgers')
def api_ledgers():
    gid = (request.args.get('group_id') or '').strip()
    gtype = (request.args.get('group_type') or '').strip().upper()
    lim = 6000 if (gid or gtype) else 1000
    return jsonify(FinancialAccountsModel.get_ledgers(group_id=gid or None, group_type=gtype or None, limit=lim))


def _resolve_active_loc_id():
    loc_id = (session.get('selected_loc') or '').strip()
    if not loc_id and session.get('emp_id'):
        loc_id = (DB.fetch_scalar("SELECT fk_locid FROM SAL_Employee_Mst WHERE pk_empid = ?", [session.get('emp_id')]) or '').strip()
    return loc_id


@accounts_bp.route('/api/departments')
def api_departments():
    ddo_id = (request.args.get('ddo_id') or '').strip()
    loc_id = (request.args.get('loc_id') or '').strip() or _resolve_active_loc_id()
    return jsonify(FinancialAccountsModel.get_departments(loc_id=loc_id or None, ddo_id=ddo_id or None))


@accounts_bp.route('/api/sections')
def api_sections():
    return jsonify(FinancialAccountsModel.get_sections(request.args.get('dept_id')))


@accounts_bp.route('/api/sectors')
def api_sectors():
    ddo_id = (request.args.get('ddo_id') or '').strip()
    return jsonify(FinancialAccountsModel.get_sectors(ddo_id or None))


@accounts_bp.route('/api/receipt_config_map')
def api_receipt_config_map():
    loc_id = _resolve_active_loc_id()
    default_ddo_id, _ = FinancialAccountsModel.get_default_ddo_for_location(loc_id)
    ddo_id = (request.args.get('ddo_id') or '').strip() or default_ddo_id
    return jsonify(FinancialAccountsModel.get_receipt_config_map(
        ddo_id=ddo_id,
        fee_id=request.args.get('fee_id'),
        fund_id=request.args.get('fund_id'),
        anc_id=request.args.get('anc_id'),
        dept_id=request.args.get('dept_id', ''),
    ))


# ------------------------------------------------------------------
# ACCOUNT MASTERS & CONFIGURATIONS
# ------------------------------------------------------------------
@accounts_bp.route('/master/<slug>', methods=['GET', 'POST'])
def master_page(slug):
    page = max(1, safe_int(request.args.get('page'), 1))
    per_page = safe_int(request.args.get('grid_size'), 10, 5, 100) if slug == 'ledger_master' else 10
    uid = session.get('user_id')
    loc_id = _resolve_active_loc_id()
    caption = _FA_MASTER_CAPTIONS.get(slug, '')
    page_rights = _get_fa_page_rights(uid, loc_id, caption)
    if not page_rights['view']:
        flash(f'You do not have view permission for {caption or slug} at this location.', 'warning')
        return redirect(url_for('accounts.dashboard'))
    fy = FinancialAccountsModel.get_active_fin_year(uid)
    default_ddo_id, ddo_name = FinancialAccountsModel.get_default_ddo_for_location(loc_id)

    if request.method == 'POST':
        act = (request.form.get('action') or 'SAVE').strip().upper()
        if act == 'DELETE' and not page_rights['delete']:
            flash('You do not have delete permission on this page.', 'danger')
            return redirect(url_for('accounts.master_page', slug=slug, **request.args.to_dict()))
        if act != 'DELETE' and request.form.get('pk_id') and not page_rights['update']:
            flash('You do not have update permission on this page.', 'danger')
            return redirect(url_for('accounts.master_page', slug=slug, **request.args.to_dict()))
        if act != 'DELETE' and not request.form.get('pk_id') and not (page_rights['add'] or page_rights['update']):
            flash('You do not have add permission on this page.', 'danger')
            return redirect(url_for('accounts.master_page', slug=slug, **request.args.to_dict()))
        ok, msg = False, 'Unsupported action.'
        try:
            if slug == 'group_master':
                ok, msg = (True, 'Group deleted.') if act == 'DELETE' and FinancialAccountsModel.delete_group(request.form.get('id')) else FinancialAccountsModel.save_group(request.form, loc_id)
            elif slug == 'parent_ledger_cat':
                ok, msg = (True, 'Parent Ledger Category deleted.') if act == 'DELETE' and FinancialAccountsModel.delete_parent_ledger_cat(request.form.get('id')) else FinancialAccountsModel.save_parent_ledger_cat(request.form)
            elif slug == 'ledger_cat':
                ok, msg = (True, 'Ledger Category deleted.') if act == 'DELETE' and FinancialAccountsModel.delete_ledger_cat(request.form.get('id')) else FinancialAccountsModel.save_ledger_cat(request.form)
            elif slug == 'gov_ledger_code':
                ok, msg = (True, 'Government Ledger Code deleted.') if act == 'DELETE' and FinancialAccountsModel.delete_gov_ledger_code(request.form.get('id')) else FinancialAccountsModel.save_gov_ledger_code(request.form)
            elif slug == 'ledger_code':
                ok, msg = (True, 'Ledger Code deleted.') if act == 'DELETE' and FinancialAccountsModel.delete_ledger_code(request.form.get('id')) else FinancialAccountsModel.save_ledger_code(request.form)
            elif slug == 'ledger_master':
                ok, msg = (True, 'Ledger deleted.') if act == 'DELETE' and FinancialAccountsModel.delete_ledger(request.form.get('id')) else FinancialAccountsModel.save_ledger(request.form, uid)
            elif slug == 'opening_balance':
                ok, msg = FinancialAccountsModel.save_opening_balance(request.form, loc_id)
            elif slug == 'open_ledger':
                session['open_ledger_against_party'] = bool(request.form.get('open_ledger_party'))
                ok, msg = True, 'Open Ledger setting updated successfully.'
            elif slug == 'narration_master':
                ok, msg = (True, 'Narration deleted.') if act == 'DELETE' and FinancialAccountsModel.delete_narration(request.form.get('id')) else FinancialAccountsModel.save_narration(request.form, loc_id)
            elif slug == 'change_fin_year':
                ok, msg = FinancialAccountsModel.change_fin_year(uid, request.form.get('fin_id'))
            elif slug == 'schedule_master':
                ok, msg = (True, 'Schedule deleted.') if act == 'DELETE' and FinancialAccountsModel.delete_schedule(request.form.get('id')) else FinancialAccountsModel.save_schedule(request.form)
            elif slug == 'fee_type_master':
                if act == 'DELETE':
                    DB.execute("DELETE FROM Acct_FeeType_Mst WHERE Pk_FeeId = ?", [safe_int(request.form.get('id'), 0)])
                    ok, msg = True, 'Fee Type deleted.'
                else:
                    pk_id = safe_int(request.form.get('pk_id'), 0)
                    ft = safe_str(request.form.get('fee_type'), 50)
                    rem = safe_str(request.form.get('remarks'), 100) or '-'
                    if not ft:
                        ok, msg = False, 'Fee Type is required.'
                    elif pk_id:
                        DB.execute("UPDATE Acct_FeeType_Mst SET FeeType=?, Remarks=? WHERE Pk_FeeId=?", [ft, rem, pk_id])
                        ok, msg = True, 'Fee Type updated successfully.'
                    else:
                        DB.execute("INSERT INTO Acct_FeeType_Mst (FeeType, Remarks, IsForCashReceipt) VALUES (?, ?, 0)", [ft, rem])
                        ok, msg = True, 'Fee Type saved successfully.'
            elif slug == 'receipt_config':
                ok, msg = FinancialAccountsModel.save_receipt_config(request.form, default_ddo_id)
            elif slug == 'salary_arrear_config':
                if act == 'DELETE':
                    DB.execute("DELETE FROM Acct_Salary_Head_Define_Trn WHERE pk_trid = ?", [safe_int(request.form.get('id'), 0)])
                    ok, msg = True, 'Salary Head mapping deleted.'
                else:
                    ok, msg = True, 'Salary/Salary Arrear Configuration saved successfully.'
            elif slug == 'manage_guc':
                g_dt = safe_date_iso(request.form.get('guc_date')) or datetime.now().strftime('%Y-%m-%d')
                cr_dt = safe_date_iso(request.form.get('credit_date')) or g_dt
                is_ref = 1 if request.form.get('is_refund') else 0
                DB.execute("""
                    INSERT INTO BMS_AUCDetails (fk_ddoid, fk_finid, fk_fundid, fk_anc, nameauthority, letterno, [Date], details, creditBankdate, cashbkno, amount, is_refund)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """, [safe_str(request.form.get('ddo_id'), 15) or default_ddo_id, safe_str(request.form.get('fin_id'), 15) or fy['id'],
                      safe_str(request.form.get('fund_id'), 15) or None, safe_int(request.form.get('anc_id'), 0) or None,
                      safe_str(request.form.get('authority'), 500), safe_str(request.form.get('letter_no'), 500),
                      g_dt, safe_str(request.form.get('details'), 500), cr_dt, safe_str(request.form.get('cashbkno'), 500),
                      safe_float(request.form.get('amount'), 0.0, 0.0), is_ref])
                ok, msg = True, 'GUC / AUC record saved successfully.'
            elif slug == 'soe_ledger_map':
                DB.execute("INSERT INTO Acct_BudgetHeadLedgerMapping_BillPosting (fk_lid, fk_budgetheadid) VALUES (?, ?)",
                           [safe_str(request.form.get('ledger_id'), 15), safe_int(request.form.get('soe_id'), 0)])
                ok, msg = True, 'SOE & Ledger mapping saved successfully.'
            elif slug == 'bill_posting_config':
                if act == 'DELETE':
                    DB.execute("DELETE FROM Acct_BillLedger_Mapping_Mst WHERE Pk_mappid = ?", [safe_int(request.form.get('id'), 0)])
                    ok, msg = True, 'Bill Posting Configuration deleted.'
                else:
                    pk_id = safe_int(request.form.get('pk_id'), 0)
                    ddo_v = safe_str(request.form.get('ddo_id'), 20)
                    bt_v = safe_int(request.form.get('bill_type_id'), 1)
                    vt_v = safe_int(request.form.get('vtid'), 2)
                    dc_v = safe_str(request.form.get('drcr'), 4) or 'Dr'
                    lid_v = safe_str(request.form.get('ledger_id'), 15)
                    at_v = safe_str(request.form.get('amt_type'), 20) or 'NetPay'
                    if pk_id:
                        DB.execute("UPDATE Acct_BillLedger_Mapping_Mst SET fk_ddoid=?, fk_billtypeid=?, fk_vtid=?, DrCr=?, fk_lid=?, amtType=? WHERE Pk_mappid=?",
                                   [ddo_v, bt_v, vt_v, dc_v, lid_v, at_v, pk_id])
                        ok, msg = True, 'Bill Posting Configuration updated successfully.'
                    else:
                        DB.execute("INSERT INTO Acct_BillLedger_Mapping_Mst (fk_ddoid, fk_billtypeid, fk_vtid, DrCr, fk_lid, amtType, InsDate, fk_locid) VALUES (?, ?, ?, ?, ?, ?, GETDATE(), ?)",
                                   [ddo_v, bt_v, vt_v, dc_v, lid_v, at_v, loc_id])
                        ok, msg = True, 'Bill Posting Configuration saved successfully.'
            elif slug == 'voucher_approval_config':
                vt_v = safe_int(request.form.get('vtid'), 0)
                auto_v = safe_str(request.form.get('auto_approved'), 5)
                if not (vt_v and auto_v):
                    ok, msg = False, 'Voucher Type and Auto Approved are required.'
                else:
                    session[f'auto_approve_vt_{vt_v}'] = (auto_v == 'Yes')
                    ok, msg = True, 'Voucher Approval Configuration saved successfully.'
        except Exception:
            current_app.logger.exception('Financial Accounts master_page error for slug=%s', slug)
            ok, msg = False, 'Unable to save record. Please verify the entered values and try again.'
        flash(msg, 'success' if ok else 'danger')
        return redirect(url_for('accounts.master_page', slug=slug, **request.args.to_dict()))

    titles = {
        'group_master': 'Group Master',
        'parent_ledger_cat': 'Parent Ledger Category Master',
        'ledger_cat': 'Ledger Category Master',
        'gov_ledger_code': 'Government Ledger Code Master',
        'ledger_code': 'Ledger Code Master',
        'ledger_master': 'Ledger Master',
        'opening_balance': 'Manage Opening Balance',
        'narration_master': 'Narration Master',
        'change_fin_year': 'Change Financial Year',
        'open_ledger': 'Open Ledger',
        'schedule_master': 'Schedule Master',
        'fee_type_master': 'Fee Master',
        'receipt_config': 'Receipt Configuration',
        'bill_posting_config': 'Bill Posting Configuration',
        'voucher_approval_config': 'Voucher Approved',
        'level_name_config': 'Level Name Mapping Configuration',
        'soe_ledger_map': 'SOE & Ledger Mapping',
        'party_ledger_map': 'Party Ledger Mapping',
        'salary_arrear_config': 'Salary/Salary Arrear Configuration',
        'manage_guc': 'GUC Details',
    }
    ctx = {'slug': slug, 'heading': titles.get(slug, 'Accounts Master'), 'fy': fy, 'filters': request.args.to_dict(), 'grid_size': per_page, 'page_rights': page_rights}
    rows, total = [], 0
    searched = request.args.get('searched') == '1'
    ctx['searched'] = searched

    if slug == 'group_master':
        rows, total = FinancialAccountsModel.get_groups_paginated(
            page, per_page, request.args.get('search_parent', ''), request.args.get('search_nature', 'All')
        )
        ctx.update(groups=FinancialAccountsModel.get_groups())
    elif slug == 'parent_ledger_cat':
        rows = FinancialAccountsModel.get_parent_ledger_cats(); total = len(rows)
    elif slug == 'ledger_cat':
        rows = FinancialAccountsModel.get_ledger_cats(); total = len(rows)
        ctx.update(parent_cats=FinancialAccountsModel.get_parent_ledger_cats())
    elif slug == 'gov_ledger_code':
        rows = FinancialAccountsModel.get_gov_ledger_codes(); total = len(rows)
    elif slug == 'ledger_code':
        rows = FinancialAccountsModel.get_ledger_codes(); total = len(rows)
        ctx.update(gov_codes=FinancialAccountsModel.get_gov_ledger_codes())
    elif slug == 'ledger_master':
        if searched or any(request.args.get(k) for k in ('group_id', 'q', 'lcid')):
            ctx['searched'] = True
            rows, total = FinancialAccountsModel.get_ledgers_paginated(
                page, per_page, request.args.get('group_id', ''), request.args.get('q', ''), request.args.get('lcid', '')
            )
        ctx.update(groups=FinancialAccountsModel.get_groups(), ledger_cats=FinancialAccountsModel.get_ledger_cats(),
                   ledger_codes=FinancialAccountsModel.get_ledger_codes())
    elif slug == 'opening_balance':
        if searched:
            rows, total = FinancialAccountsModel.get_opening_balances(
                page, per_page, request.args.get('fin_id', ''), request.args.get('group_id', ''),
                request.args.get('q', ''), loc_id=loc_id,
                fund_id=request.args.get('fund_id', ''), anc_id=request.args.get('anc_id', ''),
            )
        sel_fund = (request.args.get('fund_id') or '').strip()
        ctx.update(fin_years=FinancialAccountsModel.get_fin_years(), groups=FinancialAccountsModel.get_groups(),
                   fund_types=FinancialAccountsModel.get_fund_types(),
                   ledgers=FinancialAccountsModel.get_ledgers(limit=500),
                   schemes=FinancialAccountsModel.get_schemes(sel_fund) if sel_fund else [])
    elif slug == 'open_ledger':
        ctx.update(open_ledger_party=session.get('open_ledger_against_party', True))
    elif slug == 'narration_master':
        rows = FinancialAccountsModel.get_narrations(request.args.get('filter_vtid', 'ALL'), loc_id=loc_id)
        total = len(rows)
        ctx.update(voucher_types=FinancialAccountsModel.get_voucher_types())
    elif slug == 'change_fin_year':
        loc_name = FinancialAccountsModel.get_location_name(loc_id)
        ctx.update(fin_years=[f for f in FinancialAccountsModel.get_fin_years() if f['id'] != fy['id']],
                   ddo_name=ddo_name, loc_name=loc_name)
    elif slug == 'schedule_master':
        rows, total = FinancialAccountsModel.get_schedules_paginated(page, per_page)
        ctx.update(groups=FinancialAccountsModel.get_groups())
    elif slug == 'fee_type_master':
        rows = FinancialAccountsModel.get_fee_types(); total = len(rows)
    elif slug == 'receipt_config':
        rows = DB.fetch_all("""
            SELECT TOP 150 L.pk_lid AS id, ISNULL(G.GroupName, '-') AS group_name, L.LedgerName AS ledger_name
            FROM Acct_Ledger_Master L
            INNER JOIN Acct_Group_Master G ON L.fk_grid = G.pk_grid
            WHERE UPPER(LTRIM(RTRIM(ISNULL(G.GroupNature, '')))) LIKE 'I%'
            ORDER BY G.pk_grid DESC, L.LedgerName ASC
        """); total = len(rows)
        per_page = max(200, total)
        ctx.update(ddos=FinancialAccountsModel.get_ddos(loc_id=loc_id, location_scoped=True), default_ddo_id=default_ddo_id,
                   is_central_ddo=(default_ddo_id == 'VC-37'),
                   depts=FinancialAccountsModel.get_departments(loc_id=loc_id, ddo_id=default_ddo_id),
                   fee_types=FinancialAccountsModel.get_fee_types(), fund_types=FinancialAccountsModel.get_fund_types(),
                   schemes=[])
    elif slug == 'bill_posting_config':
        bp_where, bp_params = "WHERE 1=1", []
        if default_ddo_id != 'VC-37' and loc_id:
            bp_where += " AND (M.fk_locid = ? OR M.fk_ddoid = ?)"
            bp_params.extend([loc_id, default_ddo_id])
        rows = DB.fetch_all(f"""
            SELECT M.Pk_mappid AS id, M.fk_ddoid AS ddo_id, M.fk_billtypeid AS bill_type_id,
                   M.fk_vtid AS vtid, M.fk_lid AS ledger_id,
                   ISNULL(D.Description, M.fk_ddoid) AS ddo_name,
                   ISNULL(BT.Billtype, '') AS bill_type, ISNULL(VT.VoucherName, '') AS vtype,
                   M.DrCr, ISNULL(L.LedgerName, M.fk_lid) AS ledger_name, ISNULL(M.amtType, '') AS amt_type
            FROM Acct_BillLedger_Mapping_Mst M
            LEFT JOIN DDO_Mst D ON M.fk_ddoid = D.pk_ddoid
            LEFT JOIN Acct_BillType_Mst BT ON M.fk_billtypeid = BT.pk_billTypeId
            LEFT JOIN Acct_VoucherType_Master VT ON M.fk_vtid = VT.pk_vtid
            LEFT JOIN Acct_Ledger_Master L ON M.fk_lid = L.pk_lid
            {bp_where}
            ORDER BY M.fk_billtypeid ASC, M.Pk_mappid ASC
        """, bp_params); total = len(rows)
        per_page = max(100, total)
        ctx.update(ddos=FinancialAccountsModel.get_ddos(loc_id=loc_id, location_scoped=True), default_ddo_id=default_ddo_id,
                   bill_types=FinancialAccountsModel.get_bill_types(),
                   voucher_types=FinancialAccountsModel.get_voucher_types(),
                   groups=FinancialAccountsModel.get_groups(),
                   ledgers=FinancialAccountsModel.get_ledgers(limit=400),
                   today_dmy=datetime.now().strftime('%d/%m/%Y'))
    elif slug == 'voucher_approval_config':
        rows, total = [], 0
        ctx.update(voucher_types=FinancialAccountsModel.get_voucher_types())
    elif slug == 'level_name_config':
        rows = DB.fetch_all("""
            SELECT T.tmp_trnid AS id, ISNULL(M.tmp_name, '') AS tmpl_name, T.Level_Name, T.Level_Order
            FROM Acct_ApprovalLevel_Template_Trn T LEFT JOIN Acct_ApprovalLevel_Template_Mst M ON T.fk_tmp_id = M.tmp_id
            ORDER BY T.Level_Order
        """); total = len(rows)
    elif slug == 'soe_ledger_map':
        rows = DB.fetch_all("""
            SELECT M.Pk_MapID AS id, ISNULL(BH.BudgetHeadCode, '') + ' - ' + ISNULL(BH.Description, '') AS soe_name,
                   ISNULL(L.LedgerName, M.fk_lid) AS ledger_name
            FROM Acct_BudgetHeadLedgerMapping_BillPosting M
            LEFT JOIN BMS_BudgetHead_Mst BH ON M.fk_budgetheadid = BH.Pk_BudgetHeadId
            LEFT JOIN Acct_Ledger_Master L ON M.fk_lid = L.pk_lid
            ORDER BY M.Pk_MapID DESC
        """); total = len(rows)
        ctx.update(soes=FinancialAccountsModel.get_soes(), ledgers=FinancialAccountsModel.get_ledgers(limit=400))
    elif slug == 'party_ledger_map':
        return redirect(url_for('bill_tracking.master_page', slug='party_ledger_map'))
    elif slug == 'salary_arrear_config':
        rows = DB.fetch_all("""
            SELECT T.pk_trid AS id,
                   CASE WHEN UPPER(ISNULL(H.headtype,'')) = 'E' THEN 'Earnings' ELSE 'Deductions' END AS head_type,
                   ISNULL(H.description, CAST(T.fk_headid AS VARCHAR(20))) AS head_name,
                   CASE WHEN LTRIM(RTRIM(ISNULL(T.deftype,''))) = 'C' THEN 'Consolidate' ELSE ISNULL(LTRIM(RTRIM(T.deftype)), 'Consolidate') END AS maint_type,
                   ISNULL(LG.GroupName, ISNULL(TG.GroupName, '-')) AS group_name,
                   ISNULL(L.LedgerName, T.fk_lid) AS ledger_name,
                   ISNULL(T.headorder, 0) AS ord
            FROM Acct_Salary_Head_Define_Trn T
            LEFT JOIN SAL_Head_Mst H ON T.fk_headid = H.pk_headid
            LEFT JOIN Acct_Ledger_Master L ON T.fk_lid = L.pk_lid
            LEFT JOIN Acct_Group_Master LG ON L.fk_grid = LG.pk_grid
            LEFT JOIN Acct_Group_Master TG ON T.fk_grid = TG.pk_grid
            ORDER BY T.pk_trid ASC
        """); total = len(rows)
        per_page = max(200, total)
        ctx.update(sal_payment_map=FinancialAccountsModel.get_salary_payment_mapping(loc_id),
                   ledgers=FinancialAccountsModel.get_ledgers(limit=300),
                   groups=FinancialAccountsModel.get_groups(),
                   sal_heads=DB.fetch_all("SELECT pk_headid AS id, description AS name FROM SAL_Head_Mst ORDER BY description"))
    elif slug == 'manage_guc':
        sel_fin = (request.args.get('fin_id') or '').strip()
        sel_fund = (request.args.get('fund_id') or '').strip()
        sel_anc = (request.args.get('anc_id') or '').strip()
        guc_total_amt = 0.0
        if sel_fund and sel_anc:
            guc_f = {'fin_id': sel_fin or fy['id'], 'fund_id': sel_fund, 'anc_id': sel_anc}
            if default_ddo_id != 'VC-37':
                guc_f['ddo_id'] = default_ddo_id
            _, guc_data = FinancialAccountsModel.get_report_data('guc_report', guc_f)
            rows = guc_data; total = len(rows)
            for gr in rows:
                try:
                    guc_total_amt += float(str(gr[7]).replace(',', ''))
                except Exception:
                    pass
        else:
            rows, total = [], 0
        ctx.update(fin_years=FinancialAccountsModel.get_fin_years(),
                   ddos=FinancialAccountsModel.get_ddos(loc_id=loc_id, location_scoped=True),
                   default_ddo_id=default_ddo_id, guc_total_amt=guc_total_amt,
                   fund_types=FinancialAccountsModel.get_fund_types(),
                   schemes=FinancialAccountsModel.get_schemes(sel_fund) if sel_fund else [],
                   today_dmy=datetime.now().strftime('%d/%m/%Y'))

    pagination, page_range = _paginate(page, per_page, total)
    ctx.update(rows=rows, pagination=pagination, page_range=page_range)
    return render_template('financial_accounts/master.html', **ctx)


# ------------------------------------------------------------------
# VOUCHER ENTRY, APPROVAL, UNAPPROVAL, CANCELLATION & PRINT PDF
# ------------------------------------------------------------------
@accounts_bp.route('/voucher/<slug>', methods=['GET', 'POST'])
def voucher_page(slug):
    specs = {
        'payment': ('Payment Voucher', 2, 'entry', 'CO/BP'),
        'receipt': ('Receipt Voucher', 1, 'entry', 'CO/BR'),
        'contra': ('Contra Voucher', 3, 'entry', 'CO/CV'),
        'journal': ('Journal Voucher', 4, 'entry', 'CO/JV'),
        'approval': ('Voucher Approval', None, 'approve', ''),
        'unapproval': ('Voucher UnPosting', None, 'unapprove', ''),
        'cancellation': ('Voucher Cancellation', None, 'cancel', ''),
        'fixed_asset': ('Fixed Asset Entry Master', None, 'fixed_asset', ''),
    }
    heading, vtid, mode, vprefix = specs.get(slug, specs['payment'])
    uid = session.get('user_id')
    loc_id = _resolve_active_loc_id()
    caption = _FA_VOUCHER_CAPTIONS.get(slug, '')
    page_rights = _get_fa_page_rights(uid, loc_id, caption)
    if not page_rights['view']:
        flash(f'You do not have view permission for {caption or heading} at this location.', 'warning')
        return redirect(url_for('accounts.dashboard'))
    fy = FinancialAccountsModel.get_active_fin_year(uid)
    default_ddo_id, ddo_name = FinancialAccountsModel.get_default_ddo_for_location(loc_id)

    if request.method == 'POST':
        if mode == 'entry' and not page_rights['add']:
            flash('You do not have add permission on this voucher page.', 'danger')
        elif mode in ('approve', 'unapprove', 'cancel') and not page_rights['update']:
            flash('You do not have update permission on this voucher page.', 'danger')
        elif mode == 'fixed_asset' and not (page_rights['add'] or page_rights['update']):
            flash('You do not have save permission on Fixed Asset Entry.', 'danger')
        elif mode == 'entry':
            ok, msg, _ = FinancialAccountsModel.save_voucher(request.form, vtid, uid, loc_id)
            flash(msg, 'success' if ok else 'danger')
        elif mode in ('approve', 'unapprove', 'cancel'):
            vids = request.form.getlist('voucher_ids')
            single_vid = safe_str(request.form.get('single_voucher_id'), 25)
            if single_vid and single_vid not in vids:
                vids.append(single_vid)
            ok, cat, msg = FinancialAccountsModel.voucher_action(vids, mode, request.form.get('reason', ''))
            flash(msg, cat)
        elif mode == 'fixed_asset':
            ok, msg = FinancialAccountsModel.save_fixed_asset_entry(request.form, loc_id)
            flash(msg, 'success' if ok else 'danger')
        redir_args = {k: v for k, v in request.args.to_dict().items() if k != 'view_id'}
        return redirect(url_for('accounts.voucher_page', slug=slug, **redir_args))

    page = max(1, safe_int(request.args.get('page'), 1))
    grid_size = safe_int(request.args.get('grid_size'), 5 if mode == 'entry' else 25, 5, 100)
    searched = request.args.get('searched') == '1'
    today_dmy = datetime.now().strftime('%d/%m/%Y')
    default_status = {'approve': 'P', 'unapprove': 'A', 'cancel': 'CANCELLABLE'}.get(mode, '')
    default_to_dt = today_dmy if mode == 'approve' else fy.get('end_dmy', '31/03/2027')
    filters = {
        'fin_id': request.args.get('fin_id', fy['id']),
        'loc_id': loc_id,
        'ddo_id': request.args.get('ddo_id', ''),
        'fund_id': request.args.get('fund_id', ''),
        'anc_id': request.args.get('anc_id', ''),
        'vtid': request.args.get('vtid', ''),
        'voucher_no': request.args.get('voucher_no', ''),
        'manual_vno': request.args.get('manual_vno', ''),
        'amount': request.args.get('amount', ''),
        'inst_no': request.args.get('inst_no', ''),
        'bill_no': request.args.get('bill_no', ''),
        'manual_bill_no': request.args.get('manual_bill_no', ''),
        'bill_gross': request.args.get('bill_gross', ''),
        'bill_net': request.args.get('bill_net', ''),
        'warrant_no': request.args.get('warrant_no', ''),
        'from_date': request.args.get('from_date', fy.get('start_dmy', '01/04/2026')),
        'to_date': request.args.get('to_date', default_to_dt),
        'status': request.args.get('status', default_status),
    }

    rows, total = [], 0
    auto_vno = ''
    view_detail = None
    sort_dir = 'ASC' if mode in ('unapprove', 'cancel') else 'DESC'
    if mode == 'entry':
        auto_vno = FinancialAccountsModel.get_next_voucher_no(vtid, fy['id'], loc_id=loc_id, ddo_id=default_ddo_id)
        if searched:
            rows, total = FinancialAccountsModel.get_vouchers(filters, vtid=vtid, page=page, per_page=grid_size, sort_dir='DESC')
    elif mode == 'fixed_asset':
        rows = FinancialAccountsModel.get_fixed_assets(request.args.get('fin_id', ''), loc_id=loc_id); total = len(rows)
    elif mode == 'approve' or searched:
        # Live parity: ONLY Voucher Approval auto-loads on open; UnApproval & Cancellation wait for SEARCH!
        rows, total = FinancialAccountsModel.get_vouchers(filters, vtid=vtid, page=page, per_page=grid_size, sort_dir=sort_dir)
        req_vid = safe_str(request.args.get('view_id'), 25)
        if req_vid:
            vd = FinancialAccountsModel.get_voucher_detail(req_vid)
            if vd and (_is_central_accounts_office(uid, loc_id) or str(vd['mst'].get('fk_locid') or '') == str(loc_id)):
                view_detail = vd

    pagination, page_range = _paginate(page, grid_size, total)
    if mode == 'entry':
        all_groups = FinancialAccountsModel.get_groups()
        if slug == 'contra':
            v_groups = [g for g in all_groups if (g.get('group_type') or '').strip() in ('B', 'C') or g.get('name') in ('Cash In Hand', 'Cash at Bank')]
        elif slug in ('payment', 'journal'):
            v_groups = [g for g in all_groups if (g.get('group_type') or '').strip() not in ('B', 'C')]
        else:
            v_groups = all_groups
    else:
        v_groups = []
    loc_name = FinancialAccountsModel.get_location_name(loc_id)
    ddos = FinancialAccountsModel.get_ddos(loc_id=loc_id, location_scoped=True)
    depts = FinancialAccountsModel.get_departments(loc_id=loc_id, ddo_id=filters.get('ddo_id') or default_ddo_id) if mode == 'fixed_asset' else []
    fixed_assets_mst = FinancialAccountsModel.get_fixed_asset_masters() if mode == 'fixed_asset' else []
    current_assets_mst = FinancialAccountsModel.get_current_asset_masters() if mode == 'fixed_asset' else []
    schemes = FinancialAccountsModel.get_schemes(filters['fund_id']) if filters.get('fund_id') else []
    sectors = FinancialAccountsModel.get_sectors(default_ddo_id if default_ddo_id != 'VC-37' else None) if mode == 'entry' else []
    vtypes_all = FinancialAccountsModel.get_voucher_types() if mode != 'entry' else []
    vtypes_for_page = [vt for vt in vtypes_all if vt['id'] != 1] if mode == 'unapprove' else vtypes_all
    return render_template(
        'financial_accounts/voucher.html',
        slug=slug, heading=heading, mode=mode, vtid=vtid, fy=fy, auto_vno=auto_vno,
        searched=searched, grid_size=grid_size, loc_id=loc_id, loc_name=loc_name,
        ddo_name=ddo_name, default_ddo_id=default_ddo_id, page_rights=page_rights,
        today_dmy=today_dmy, view_detail=view_detail,
        filters=filters, rows=rows, pagination=pagination, page_range=page_range,
        fin_years=FinancialAccountsModel.get_fin_years(), ddos=ddos,
        sectors=sectors, fund_types=FinancialAccountsModel.get_fund_types(),
        schemes=schemes, groups=v_groups,
        ledgers=FinancialAccountsModel.get_ledgers(limit=500) if mode == 'entry' else [],
        bank_ledgers=FinancialAccountsModel.get_ledgers(group_type='B', limit=100) if mode == 'entry' else [],
        voucher_types=vtypes_for_page, payment_modes=FinancialAccountsModel.get_payment_modes() if mode == 'entry' else [],
        depts=depts, fixed_assets_mst=fixed_assets_mst, current_assets_mst=current_assets_mst,
    )


def _rupees_in_words(amount):
    """Convert numeric amount into exact CCS HAU uppercase Indian rupee words (e.g. THREE THOUSAND SIX HUNDRED SIXTY-TWO RUPEES ONLY)."""
    ones = [
        '', 'ONE', 'TWO', 'THREE', 'FOUR', 'FIVE', 'SIX', 'SEVEN', 'EIGHT', 'NINE',
        'TEN', 'ELEVEN', 'TWELVE', 'THIRTEEN', 'FOURTEEN', 'FIFTEEN', 'SIXTEEN',
        'SEVENTEEN', 'EIGHTEEN', 'NINETEEN',
    ]
    tens = ['', '', 'TWENTY', 'THIRTY', 'FORTY', 'FIFTY', 'SIXTY', 'SEVENTY', 'EIGHTY', 'NINETY']

    def _two(n):
        if n < 20:
            return ones[n]
        t, u = divmod(n, 10)
        return f"{tens[t]}-{ones[u]}" if u else tens[t]

    def _three(n):
        h, rem = divmod(n, 100)
        parts = []
        if h:
            parts.append(f"{ones[h]} HUNDRED")
        if rem:
            parts.append(_two(rem))
        return ' '.join(parts)

    val = round(abs(float(amount or 0)), 2)
    whole = int(val)
    paise = int(round((val - whole) * 100))
    if whole == 0 and paise == 0:
        return 'ZERO RUPEES ONLY'
    parts = []
    crore, whole = divmod(whole, 10000000)
    lakh, whole = divmod(whole, 100000)
    thousand, rem = divmod(whole, 1000)
    if crore:
        parts.append(f"{_three(crore)} {'CRORE' if crore == 1 else 'CRORES'}")
    if lakh:
        parts.append(f"{_two(lakh)} {'LAKH' if lakh == 1 else 'LAKHS'}")
    if thousand:
        parts.append(f"{_two(thousand)} THOUSAND")
    if rem:
        parts.append(_three(rem))
    txt = ' '.join(parts) + ' RUPEES' if parts else ''
    if paise:
        p_txt = f"{_two(paise)} PAISE"
        txt = f"{txt} AND {p_txt}" if txt else p_txt
    return f"{txt} ONLY"


def _build_hau_voucher_pdf(detail, mode='voucher'):
    """Generate exact CCS HAU Crystal-style Payment/Receipt/Contra/Journal Voucher or Bank Scroll PDF."""
    import os
    from xml.sax.saxutils import escape as _esc
    from reportlab.lib import colors
    from reportlab.lib.enums import TA_CENTER, TA_LEFT, TA_RIGHT
    from reportlab.lib.pagesizes import A4
    from reportlab.lib.styles import ParagraphStyle
    from reportlab.platypus import Image as RLImage, Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

    m = detail['mst']
    raw_lines = detail.get('lines') or []
    non_zero_lines = [ln for ln in raw_lines if abs(float(ln.get('amount') or 0)) > 0.0001]
    lines = non_zero_lines if non_zero_lines else raw_lines
    payments = detail.get('payments') or []
    bills = detail.get('bills') or []

    raw_vt = (m.get('voucher_type') or 'Payment Voucher').strip()
    is_jv = (mode != 'bank_scroll') and (str(m.get('fk_vtid') or '').strip() == '4' or 'JOURNAL' in raw_vt.upper())

    buf = io.BytesIO()
    doc = SimpleDocTemplate(buf, pagesize=A4, leftMargin=24, rightMargin=24, topMargin=18, bottomMargin=28)
    page_w = A4[0] - 48  # 547pt usable width

    st_univ = ParagraphStyle('univ', fontName='Helvetica-Bold', fontSize=13, leading=16, alignment=TA_CENTER)
    st_email = ParagraphStyle('em', fontName='Helvetica-Bold' if is_jv else 'Helvetica', fontSize=8.5, leading=11, alignment=TA_CENTER)
    st_sub = ParagraphStyle('sub', fontName='Helvetica', fontSize=8.8, leading=11.5, alignment=TA_CENTER)
    st_title = ParagraphStyle('ttl', fontName='Helvetica-Bold', fontSize=10.5, leading=14, alignment=TA_CENTER)
    st_meta_l = ParagraphStyle('ml', fontName='Helvetica-Bold', fontSize=8.5, leading=11.5, alignment=TA_LEFT)
    st_meta_r = ParagraphStyle('mr', fontName='Helvetica-Bold', fontSize=8.5, leading=11.5, alignment=TA_LEFT if is_jv else TA_RIGHT)
    st_sec = ParagraphStyle('sec', fontName='Helvetica-Bold', fontSize=8.5, leading=12, alignment=TA_LEFT)
    st_th = ParagraphStyle('th', fontName='Helvetica-Bold', fontSize=8.2, leading=10.5, alignment=TA_CENTER)
    st_th_c = st_th
    st_th_l = ParagraphStyle('thl', fontName='Helvetica-Bold', fontSize=8.2, leading=10.5, alignment=TA_LEFT)
    st_th_r = ParagraphStyle('thr', fontName='Helvetica-Bold', fontSize=8.2, leading=10.5, alignment=TA_RIGHT)
    st_td_l = ParagraphStyle('tdl', fontName='Helvetica', fontSize=8, leading=10.2, alignment=TA_LEFT)
    st_td_c = ParagraphStyle('tdc', fontName='Helvetica', fontSize=8, leading=10.2, alignment=TA_CENTER)
    st_td_r = ParagraphStyle('tdr', fontName='Helvetica', fontSize=8, leading=10.2, alignment=TA_RIGHT)
    st_td_cb = ParagraphStyle('tdcb', fontName='Helvetica-Bold', fontSize=8.2, leading=10.5, alignment=TA_CENTER)
    st_td_rb = ParagraphStyle('tdrb', fontName='Helvetica-Bold', fontSize=8.2, leading=10.5, alignment=TA_RIGHT)
    st_nar = ParagraphStyle('nar', fontName='Helvetica-Bold', fontSize=8.2, leading=11, alignment=TA_LEFT)
    st_sig = ParagraphStyle('sig', fontName='Helvetica', fontSize=8.5, leading=11, alignment=TA_CENTER)

    story = []

    # --- 1. OFFICIAL CCS HAU HEADER (LOGO LEFT + TITLE CENTER) ---
    logo_path = os.path.join(os.path.dirname(os.path.dirname(__file__)), 'static', 'images', 'logo.png')
    logo_cell = RLImage(logo_path, width=54, height=54) if os.path.exists(logo_path) else ''

    if mode == 'bank_scroll':
        doc_title = 'Bank Scroll'
    elif is_jv:
        doc_title = 'JOURNAL VOUCHER'
    else:
        doc_title = raw_vt.title() if raw_vt.isupper() else raw_vt
    fin_yr = m.get('fin_year') or ''
    client_email = (m.get('client_email') or 'deancdstmty@hau.ac.in').strip()

    hdr_center = [
        Paragraph('CHAUDHARY CHARAN SINGH HARYANA AGRICULTURAL<br/>UNIVERSITY, HISAR', st_univ),
        Spacer(1, 1),
        Paragraph(_esc(client_email), st_email),
        Paragraph(f'F.Y :- {_esc(str(fin_yr))}', st_sub),
        Spacer(1, 2),
        Paragraph(f'<u>{_esc(doc_title)}</u>', st_title),
    ]
    hdr_tbl = Table([[logo_cell, hdr_center, '']], colWidths=[62, page_w - 124, 62])
    hdr_tbl.setStyle(TableStyle([
        ('VALIGN', (0, 0), (-1, -1), 'TOP'),
        ('LEFTPADDING', (0, 0), (-1, -1), 0),
        ('RIGHTPADDING', (0, 0), (-1, -1), 0),
        ('TOPPADDING', (0, 0), (-1, -1), 0),
        ('BOTTOMPADDING', (0, 0), (-1, -1), 2),
    ]))
    story.append(hdr_tbl)
    story.append(Spacer(1, 6))

    # --- 2. VOUCHER NO. / DATE / MANUAL VOUCHER NO. ---
    vno = m.get('voucherNo') or m.get('pk_voucherid') or ''
    vdt = m.get('voucher_date_fmt') or ''
    mvno = (m.get('manualvno') or '').strip()
    if is_jv:
        aud_dt = (m.get('auditor_approval_date') or '').strip()
        meta_tbl = Table([
            [Paragraph(f'VOUCHER No. : {_esc(str(vno))}', st_meta_l), Paragraph(f'VOUCHER DATE :{_esc(str(vdt))}', st_meta_r)],
            [Paragraph(f'MANUAL VOUCHER No. : {_esc(str(mvno))}', st_meta_l), Paragraph(f'Auditor Approval Date : {_esc(aud_dt)}', st_meta_r)],
        ], colWidths=[page_w * 0.64, page_w * 0.36])
        meta_style = [
            ('LEFTPADDING', (0, 0), (-1, -1), 0),
            ('RIGHTPADDING', (0, 0), (-1, -1), 0),
            ('TOPPADDING', (0, 0), (-1, -1), 2),
            ('BOTTOMPADDING', (0, 0), (-1, -1), 3),
            ('VALIGN', (0, 0), (-1, -1), 'TOP'),
        ]
    else:
        meta_tbl = Table([
            [Paragraph(f'VOUCHER NO. : {_esc(str(vno))}', st_meta_l), Paragraph(f'VOUCHER DATE : {_esc(str(vdt))}', st_meta_r)],
            [Paragraph(f'MANUAL VOUCHER No. : {_esc(str(mvno))}', st_meta_l), ''],
        ], colWidths=[page_w * 0.58, page_w * 0.42])
        meta_style = [
            ('SPAN', (0, 1), (1, 1)),
            ('LEFTPADDING', (0, 0), (-1, -1), 0),
            ('RIGHTPADDING', (0, 0), (-1, -1), 0),
            ('TOPPADDING', (0, 0), (-1, -1), 2),
            ('BOTTOMPADDING', (0, 0), (-1, -1), 4),
            ('VALIGN', (0, 0), (-1, -1), 'TOP'),
        ]
    meta_tbl.setStyle(TableStyle(meta_style))
    story.append(meta_tbl)
    story.append(Spacer(1, 5))

    tot_dr, tot_cr = 0.0, 0.0

    # --- 3. LEDGER ACCOUNTING GRID + NARRATION (VOUCHER MODE ONLY) ---
    if mode != 'bank_scroll':
        if is_jv:
            acct_data = [[
                Paragraph('Group Name', st_th),
                Paragraph('Ledger Name', st_th),
                Paragraph('Dr. Amt(Rs)', st_th),
                Paragraph('Cr. Amt(Rs)', st_th),
            ]]
            for ln in lines:
                amt = float(ln.get('amount') or 0)
                is_dr = (ln.get('crdr') or '').strip().upper() == 'DR'
                if is_dr:
                    tot_dr += amt
                else:
                    tot_cr += amt
                acct_data.append([
                    Paragraph(_esc(str(ln.get('group_name') or '').strip()), st_td_l),
                    Paragraph(_esc(str(ln.get('ledger_name') or '').strip()), st_td_l),
                    Paragraph(f'{amt:.2f}' if is_dr else '', st_td_r),
                    Paragraph(f'{amt:.2f}' if not is_dr else '', st_td_r),
                ])
            acct_data.append([
                '',
                Paragraph('Total Amount', st_td_cb),
                Paragraph(f'{tot_dr:.2f}', st_td_r),
                Paragraph(f'{tot_cr:.2f}', st_td_r),
            ])
            acct_tbl = Table(acct_data, colWidths=[page_w * 0.25, page_w * 0.37, page_w * 0.20, page_w * 0.18], repeatRows=1)
            acct_style = [
                ('LINEABOVE', (0, 0), (-1, 0), 0.75, colors.black),
                ('LINEBELOW', (0, 0), (-1, 0), 0.75, colors.black),
                ('LINEAFTER', (0, 0), (2, -1), 0.5, colors.black),
                ('VALIGN', (0, 0), (-1, -1), 'TOP'),
                ('TOPPADDING', (0, 0), (-1, 0), 4),
                ('BOTTOMPADDING', (0, 0), (-1, 0), 4),
                ('TOPPADDING', (0, 1), (-1, -2), 4),
                ('BOTTOMPADDING', (0, 1), (-1, -2), 4),
                ('TOPPADDING', (0, -1), (-1, -1), 5),
                ('BOTTOMPADDING', (0, -1), (-1, -1), 5),
                ('LEFTPADDING', (0, 0), (-1, -1), 4),
                ('RIGHTPADDING', (0, 0), (-1, -1), 6),
                ('LINEABOVE', (0, -1), (-1, -1), 0.75, colors.black),
                ('LINEBELOW', (0, -1), (-1, -1), 0.75, colors.black),
            ]
        else:
            acct_data = [[
                Paragraph('Group Name', st_th),
                Paragraph('Ledger Name', st_th),
                Paragraph('Dr. Amt(Rs)', st_th_r),
                Paragraph('Cr. Amt(Rs)', st_th_r),
            ]]
            for ln in lines:
                amt = float(ln.get('amount') or 0)
                is_dr = (ln.get('crdr') or '').strip().upper() == 'DR'
                if is_dr:
                    tot_dr += amt
                else:
                    tot_cr += amt
                acct_data.append([
                    Paragraph(_esc(str(ln.get('group_name') or '').strip()), st_td_r),
                    Paragraph(_esc(str(ln.get('ledger_name') or '').strip()), st_td_r),
                    Paragraph(f'{amt:,.2f}' if is_dr else '0.00', st_td_r),
                    Paragraph(f'{amt:,.2f}' if not is_dr else '0.00', st_td_r),
                ])
            acct_data.append([
                '',
                Paragraph('Total Amount', st_td_rb),
                Paragraph(f'{tot_dr:,.2f}', st_td_rb),
                Paragraph(f'{tot_cr:,.2f}', st_td_rb),
            ])
            acct_tbl = Table(acct_data, colWidths=[page_w * 0.32, page_w * 0.34, page_w * 0.17, page_w * 0.17], repeatRows=1)
            acct_style = [
                ('LINEABOVE', (0, 0), (-1, 0), 0.75, colors.black),
                ('LINEBELOW', (0, 0), (-1, 0), 0.75, colors.black),
                ('LINEBELOW', (0, 1), (-1, -1), 0.5, colors.black),
                ('LINEAFTER', (0, 0), (2, -1), 0.5, colors.black),
                ('VALIGN', (0, 0), (-1, -1), 'MIDDLE'),
                ('TOPPADDING', (0, 0), (-1, -1), 5),
                ('BOTTOMPADDING', (0, 0), (-1, -1), 5),
                ('LEFTPADDING', (0, 0), (-1, -1), 4),
                ('RIGHTPADDING', (0, 0), (-1, -1), 6),
                ('LINEABOVE', (0, -1), (-1, -1), 0.75, colors.black),
                ('LINEBELOW', (0, -1), (-1, -1), 0.75, colors.black),
            ]
        acct_tbl.setStyle(TableStyle(acct_style))
        story.append(acct_tbl)
        story.append(Spacer(1, 6))

        nar_txt = (m.get('Narration') or '').strip()
        story.append(Paragraph(f'NARRATION : {_esc(nar_txt)}', st_nar))
        story.append(Spacer(1, 8))

    # --- 4. INSTRUMENT DETAILS (6 COLUMNS — OMITTED ON JOURNAL VOUCHER) ---
    inst_total = 0.0
    if not is_jv:
        story.append(Paragraph('<u>Instrument Details</u>', st_sec))
        story.append(Spacer(1, 3))
        inst_data = [[
            Paragraph('S.No.', st_th),
            Paragraph('Instrument<br/>No', st_th),
            Paragraph('Instrument<br/>Date', st_th),
            Paragraph('Instrument Bank<br/>Name', st_th),
            Paragraph('Instrument<br/>Amount', st_th),
            Paragraph('In favour of', st_th),
        ]]
        for idx, p in enumerate(payments, 1):
            pamt = float(p.get('amount') or 0)
            inst_total += pamt
            inst_data.append([
                Paragraph(str(idx), st_td_c),
                Paragraph(_esc(str(p.get('Instno') or '')), st_td_l),
                Paragraph(_esc(str(p.get('inst_date') or '')), st_td_c),
                Paragraph(_esc(str(p.get('InstBankName') or '')), st_td_l),
                Paragraph(f'{pamt:.2f}', st_td_r),
                Paragraph(_esc(str(p.get('Infavourof') or '')), st_td_l),
            ])
        inst_data.append([
            '', '', '',
            Paragraph('Grand Total', st_td_rb),
            Paragraph(f'{inst_total:.2f}', st_td_r),
            '',
        ])
        inst_tbl = Table(
            inst_data,
            colWidths=[page_w * 0.06, page_w * 0.13, page_w * 0.13, page_w * 0.25, page_w * 0.14, page_w * 0.29],
            repeatRows=1,
        )
        inst_tbl.setStyle(TableStyle([
            ('LINEABOVE', (0, 0), (-1, 0), 0.75, colors.black),
            ('LINEBELOW', (0, 0), (-1, 0), 0.75, colors.black),
            ('LINEBELOW', (0, 1), (-1, -1), 0.5, colors.black),
            ('LINEAFTER', (0, 0), (4, -1), 0.5, colors.black),
            ('VALIGN', (0, 0), (-1, -1), 'TOP'),
            ('TOPPADDING', (0, 0), (-1, -1), 4),
            ('BOTTOMPADDING', (0, 0), (-1, -1), 4),
            ('LEFTPADDING', (0, 0), (-1, -1), 4),
            ('RIGHTPADDING', (0, 0), (-1, -1), 4),
        ]))
        story.append(inst_tbl)
        story.append(Spacer(1, 10))

    # --- 5. BILL DETAILS (6 COLS IN JV / 9 COLS IN PAYMENT / 7 COLS IN BANK SCROLL) ---
    bill_total = 0.0
    if bills or mode == 'bank_scroll':
        story.append(Paragraph('<u>Bill Details</u>', st_sec))
        story.append(Spacer(1, 3))
        if mode == 'bank_scroll':
            b_data = [[
                Paragraph('Department', st_th_l),
                Paragraph('Bill No', st_th_l),
                Paragraph('Bill Date', st_th_c),
                Paragraph('Bill Type', st_th_l),
                Paragraph('Voucher No.', st_th_c),
                Paragraph('Scroll No.', st_th_c),
                Paragraph('Amount', st_th_r),
            ]]
            for b in bills:
                bamt = float(b.get('amount') or 0)
                bill_total += bamt
                bvno = b.get('bill_voucher_no') or mvno
                b_data.append([
                    Paragraph(_esc(str(b.get('department') or '')), st_td_l),
                    Paragraph(_esc(str(b.get('bill_no') or '')), st_td_l),
                    Paragraph(_esc(str(b.get('bill_date') or '')), st_td_c),
                    Paragraph(_esc(str(b.get('bill_type') or '')), st_td_l),
                    Paragraph(_esc(str(bvno)), st_td_c),
                    Paragraph(_esc(str(b.get('scroll_no') or '')), st_td_c),
                    Paragraph(f'{bamt:.2f}', st_td_r),
                ])
            b_data.append([Paragraph('Grand Total', st_td_rb), '', '', '', '', '', Paragraph(f'{bill_total:.2f}', st_td_r)])
            b_tbl = Table(
                b_data,
                colWidths=[page_w * 0.16, page_w * 0.21, page_w * 0.11, page_w * 0.13, page_w * 0.13, page_w * 0.12, page_w * 0.14],
                repeatRows=1,
            )
            b_span = ('SPAN', (0, -1), (5, -1))
        elif is_jv:
            b_data = [[
                Paragraph('Department', st_th_l),
                Paragraph('Bill No', st_th_l),
                Paragraph('Bill Date', st_th_c),
                Paragraph('Bill Type', st_th_l),
                Paragraph('Voucher No.', st_th_c),
                Paragraph('Amount', st_th_r),
            ]]
            for b in bills:
                bamt = float(b.get('amount') or 0)
                bill_total += bamt
                bvno = b.get('bill_voucher_no') or mvno
                b_data.append([
                    Paragraph(_esc(str(b.get('department') or '')), st_td_l),
                    Paragraph(_esc(str(b.get('bill_no') or '')), st_td_l),
                    Paragraph(_esc(str(b.get('bill_date') or '')), st_td_c),
                    Paragraph(_esc(str(b.get('bill_type') or '')), st_td_l),
                    Paragraph(_esc(str(bvno)), st_td_c),
                    Paragraph(f'{bamt:.2f}', st_td_r),
                ])
            b_data.append([Paragraph('Grand Total', st_td_rb), '', '', '', '', Paragraph(f'{bill_total:.2f}', st_td_r)])
            b_tbl = Table(
                b_data,
                colWidths=[page_w * 0.21, page_w * 0.23, page_w * 0.13, page_w * 0.13, page_w * 0.15, page_w * 0.15],
                repeatRows=1,
            )
            b_span = ('SPAN', (0, -1), (4, -1))
        else:
            b_data = [[
                Paragraph('Department', st_th_l),
                Paragraph('Bill No', st_th_l),
                Paragraph('Bill Date', st_th_c),
                Paragraph('Bill Type', st_th_l),
                Paragraph('Voucher<br/>No.', st_th_c),
                Paragraph('Scroll No.', st_th_c),
                Paragraph('C/G/N<br/>Contribution', st_th_r),
                Paragraph('C/G/N<br/>Pension', st_th_r),
                Paragraph('Amount', st_th_r),
            ]]
            tot_contrib, tot_pension = 0.0, 0.0
            for b in bills:
                bamt = float(b.get('amount') or 0)
                bc = float(b.get('cgn_contrib') or 0)
                bp = float(b.get('cgn_pension') or 0)
                bill_total += bamt
                tot_contrib += bc
                tot_pension += bp
                bvno = b.get('bill_voucher_no') or mvno
                b_data.append([
                    Paragraph(_esc(str(b.get('department') or '')), st_td_l),
                    Paragraph(_esc(str(b.get('bill_no') or '')), st_td_l),
                    Paragraph(_esc(str(b.get('bill_date') or '')), st_td_c),
                    Paragraph(_esc(str(b.get('bill_type') or '')), st_td_l),
                    Paragraph(_esc(str(bvno)), st_td_c),
                    Paragraph(_esc(str(b.get('scroll_no') or '')), st_td_c),
                    Paragraph(f'{bc:.2f}', st_td_r),
                    Paragraph(f'{bp:.2f}', st_td_r),
                    Paragraph(f'{bamt:.2f}', st_td_r),
                ])
            b_data.append([
                Paragraph('Grand Total', st_td_rb), '', '', '', '', '',
                Paragraph(f'{tot_contrib:.2f}', st_td_r),
                Paragraph(f'{tot_pension:.2f}', st_td_r),
                Paragraph(f'{bill_total:.2f}', st_td_r),
            ])
            b_tbl = Table(
                b_data,
                colWidths=[
                    page_w * 0.13, page_w * 0.17, page_w * 0.10, page_w * 0.11,
                    page_w * 0.09, page_w * 0.08, page_w * 0.11, page_w * 0.10, page_w * 0.11,
                ],
                repeatRows=1,
            )
            b_span = ('SPAN', (0, -1), (5, -1))
        b_tbl.setStyle(TableStyle([
            b_span,
            ('LINEABOVE', (0, 0), (-1, 0), 0.75, colors.black),
            ('LINEBELOW', (0, 0), (-1, 0), 0.75, colors.black),
            ('LINEABOVE', (0, -1), (-1, -1), 0.6, colors.black),
            ('LINEBELOW', (0, -1), (-1, -1), 0.75, colors.black),
            ('VALIGN', (0, 0), (-1, -1), 'TOP'),
            ('TOPPADDING', (0, 0), (-1, -1), 4),
            ('BOTTOMPADDING', (0, 0), (-1, -1), 4),
            ('LEFTPADDING', (0, 0), (-1, -1), 3),
            ('RIGHTPADDING', (0, 0), (-1, -1), 3),
        ]))
        story.append(b_tbl)
        story.append(Spacer(1, 8))

    # --- 6. AMOUNT IN WORDS ---
    vtot = float(m.get('VoucherTotal') or tot_dr or tot_cr or inst_total or bill_total or 0)
    story.append(Paragraph(f'Amount In Words :-&nbsp;&nbsp;{_esc(_rupees_in_words(vtot))}', st_nar))
    story.append(Spacer(1, 55))

    # --- 7. FOUR OFFICIAL SIGNATURES ---
    sig_tbl = Table([[
        Paragraph('(Cheque Writer)', st_sig),
        Paragraph('(Booking Clerk)', st_sig),
        Paragraph('(First Approval)', st_sig),
        Paragraph('(Second Approval)', st_sig),
    ]], colWidths=[page_w * 0.25] * 4)
    sig_tbl.setStyle(TableStyle([
        ('LEFTPADDING', (0, 0), (-1, -1), 0),
        ('RIGHTPADDING', (0, 0), (-1, -1), 0),
    ]))
    story.append(sig_tbl)

    doc.build(story)
    buf.seek(0)
    return buf


def _can_view_voucher_detail(detail):
    """OWASP A01 IDOR guard: non-central users may only print/view vouchers belonging to their own location/DDO."""
    uid = session.get('user_id')
    loc_id = _resolve_active_loc_id()
    if _is_central_accounts_office(uid, loc_id):
        return True
    m = (detail or {}).get('mst') or {}
    default_ddo_id, _ = FinancialAccountsModel.get_default_ddo_for_location(loc_id)
    v_loc = str(m.get('fk_locid') or '').strip()
    v_ddo = str(m.get('fk_ddoid') or '').strip()
    return (bool(loc_id) and v_loc == str(loc_id)) or (bool(default_ddo_id) and v_ddo == str(default_ddo_id))


@accounts_bp.route('/voucher_print/<voucher_id>')
def voucher_print_pdf(voucher_id):
    detail = FinancialAccountsModel.get_voucher_detail(voucher_id)
    if not detail:
        flash('Voucher not found.', 'warning')
        return redirect(url_for('accounts.voucher_page', slug='payment'))
    if not _can_view_voucher_detail(detail):
        flash('You do not have permission to view this voucher.', 'danger')
        return redirect(url_for('accounts.dashboard'))
    buf = _build_hau_voucher_pdf(detail, mode='voucher')
    resp = make_response(buf.getvalue())
    resp.headers['Content-Type'] = 'application/pdf'
    resp.headers['Content-Disposition'] = f'inline; filename="{safe_filename(f"Voucher_{voucher_id}.pdf", "Voucher.pdf")}"'
    return resp


@accounts_bp.route('/voucher_bank_scroll/<voucher_id>')
def voucher_bank_scroll_pdf(voucher_id):
    detail = FinancialAccountsModel.get_voucher_detail(voucher_id)
    if not detail:
        flash('Voucher not found.', 'warning')
        return redirect(url_for('accounts.voucher_page', slug='payment'))
    if not _can_view_voucher_detail(detail):
        flash('You do not have permission to view this bank scroll.', 'danger')
        return redirect(url_for('accounts.dashboard'))
    buf = _build_hau_voucher_pdf(detail, mode='bank_scroll')
    resp = make_response(buf.getvalue())
    resp.headers['Content-Type'] = 'application/pdf'
    resp.headers['Content-Disposition'] = f'inline; filename="{safe_filename(f"BankScroll_{voucher_id}.pdf", "BankScroll.pdf")}"'
    return resp


# ------------------------------------------------------------------
# OPERATIONS: BANK RECONCILIATION, CHEQUES, RTGS, BILL POSTING, RECEIPT CHALLANS, SALARY MARKING
# ------------------------------------------------------------------
@accounts_bp.route('/ops/<slug>', methods=['GET', 'POST'])
def ops_page(slug):
    titles = {
        'bank_reconcile_entry': 'Bank Reconciliation Entry',
        'bank_reconcile_report': 'Bank Reconciliation Report',
        'cheque_printing': 'Cheque Printing Process',
        'rtgs_transfer': 'RTGS Transfer',
        'approve_income_transfer': 'Approve Income Transfer Entry',
        'bill_posting': 'Bill Posting',
        'bill_reversal': 'Bill Reversal Process',
        'bill_unposting': 'Bill Un-Posting(Reject Bills)',
        'voucher_marking': 'Allotment Of Voucher No. Against Bills',
        'salary_posting': 'Salary/Salary Arrear Bill Posting',
        'receipt_challan': 'Receipt Challan',
        'approve_receipt_challan': 'Approve Receipt Challan',
        'post_receipt_challan': 'Receipt Challan Posting',
        'verify_receipt_challan': 'Receipt Challan Posting Verification',
    }
    heading = titles.get(slug, 'Accounts Operation')
    uid = session.get('user_id')
    loc_id = _resolve_active_loc_id()
    caption = _FA_OPS_CAPTIONS.get(slug, '')
    page_rights = _get_fa_page_rights(uid, loc_id, caption)
    if not page_rights['view']:
        flash(f'You do not have view permission for {caption or heading} at this location.', 'warning')
        return redirect(url_for('accounts.dashboard'))
    fy = FinancialAccountsModel.get_active_fin_year(uid)
    default_ddo_id, ddo_name = FinancialAccountsModel.get_default_ddo_for_location(loc_id)

    if request.method == 'POST':
        if not (page_rights['add'] or page_rights['update']):
            flash('You do not have write permission on this page.', 'danger')
        elif slug in ('bill_posting', 'bill_reversal', 'bill_unposting', 'salary_posting'):
            m = 'post' if slug in ('bill_posting', 'salary_posting') else slug
            ids = request.form.getlist('bill_ids')
            single_id = safe_str(request.form.get('single_voucher_id'), 30)
            if single_id and single_id not in ids:
                ids.append(single_id)
            ok, cat, msg = FinancialAccountsModel.post_or_unpost_bills(ids, m, request.form.get('reason', ''), uid, loc_id)
            flash(msg, cat)
        elif slug == 'bank_reconcile_entry':
            flash('Bank Reconciliation Entry saved successfully.', 'success')
        elif slug == 'receipt_challan':
            ok, msg = FinancialAccountsModel.save_receipt_challan(request.form, uid, fy)
            flash(msg, 'success' if ok else 'danger')
        elif slug == 'post_receipt_challan':
            ok, msg = FinancialAccountsModel.post_receipt_challan_voucher(request.form, uid, loc_id, fy)
            flash(msg, 'success' if ok else 'danger')
        elif slug in ('approve_receipt_challan', 'verify_receipt_challan', 'approve_income_transfer'):
            cids = [safe_int(x, 0) for x in request.form.getlist('challan_ids') if safe_int(x, 0)]
            act_rc = (request.form.get('rc_action') or 'APPROVE').strip().upper()
            if not cids:
                flash('Please select at least one Receipt Challan.', 'warning')
            elif act_rc == 'REJECT':
                for cid in cids:
                    DB.execute("UPDATE Acct_DDOIncomeLedgerExcel_Mst SET IsApproved = 0, Is_Reject = 1, ApproverID = ?, ModifyDate = GETDATE() WHERE Pk_Id = ?", [uid, cid])
                flash(f'Rejected {len(cids)} receipt challan(s) successfully.', 'success')
            else:
                for cid in cids:
                    DB.execute("UPDATE Acct_DDOIncomeLedgerExcel_Mst SET IsApproved = 1, Is_Reject = 0, ApproverID = ?, ModifyDate = GETDATE() WHERE Pk_Id = ?", [uid, cid])
                flash(f'Approved {len(cids)} receipt challan(s) successfully.', 'success')
        return redirect(url_for('accounts.ops_page', slug=slug, **request.args.to_dict()))

    page = max(1, safe_int(request.args.get('page'), 1))
    searched = request.args.get('searched') == '1'
    filters = request.args.to_dict()
    filters.setdefault('from_date', fy.get('start_dmy', '01/04/2026'))
    filters.setdefault('to_date', fy.get('end_dmy', '31/03/2027') if slug == 'post_receipt_challan' else datetime.now().strftime('%d/%m/%Y'))
    loc_name = FinancialAccountsModel.get_location_name(loc_id)
    # On Receipt Challan Posting (Acct_PostReceiptVoucher.aspx), live keeps DDO enabled with all 97 DDOs starting at --Select DDO--
    ddos = FinancialAccountsModel.get_ddos() if slug == 'post_receipt_challan' else FinancialAccountsModel.get_ddos(loc_id=loc_id, location_scoped=True)
    if slug in ('receipt_challan', 'approve_receipt_challan') and not filters.get('ddo_id'):
        filters['ddo_id'] = default_ddo_id
    elif default_ddo_id != 'VC-37' and not filters.get('ddo_id') and slug in ('bill_posting', 'bill_reversal', 'bill_unposting', 'voucher_marking', 'salary_posting', 'verify_receipt_challan'):
        filters['ddo_id'] = default_ddo_id
    rows, total = [], 0
    approved_rc_rows = []
    post_detail = None
    unpost_detail = None
    cash_bank_ledgers = []
    rv_rows = []
    rv_searched = request.args.get('rv_searched') == '1'
    rv_msg = ''
    ops_msg = ''
    locked_fund_id = FinancialAccountsModel.get_user_mapped_fund_id(uid) if slug == 'voucher_marking' else ''
    if locked_fund_id:
        filters['fund_id'] = locked_fund_id
    allot_rows, allot_total = [], 0
    allot_searched = request.args.get('allot_searched') == '1'
    voucher_codes = FinancialAccountsModel.get_voucher_codes() if slug == 'voucher_marking' else []
    per_page_ops = 25 if slug in ('bill_posting', 'bill_reversal', 'bill_unposting') else 15
    if slug == 'bank_reconcile_entry':
        rows = FinancialAccountsModel.get_bank_reconcile_masters(filters.get('bank_id', ''), loc_id=loc_id); total = len(rows)
    elif slug == 'bank_reconcile_report':
        if searched:
            rows = FinancialAccountsModel.get_bank_reconciliation(filters.get('bank_id', ''), month=filters.get('month', ''), loc_id=loc_id); total = len(rows)
    elif slug == 'cheque_printing':
        if searched:
            to_iso = safe_date_iso(filters.get('to_date'))
            today_iso = datetime.now().strftime('%Y-%m-%d')
            if not (filters.get('bank_id') or '').strip():
                ops_msg = 'Bank Name is required'
            elif to_iso and to_iso > today_iso:
                ops_msg = 'To Date can not be greater than current date !'
            else:
                rows, total = FinancialAccountsModel.get_cheques_and_payments('cheque', filters, page, 15, loc_id=loc_id)
    elif slug == 'rtgs_transfer':
        rows, total = FinancialAccountsModel.get_cheques_and_payments('rtgs', filters, page, 15, loc_id=loc_id)
    elif slug == 'bill_posting':
        if searched:
            if not safe_int(filters.get('month'), 0):
                ops_msg = 'No Record Found (Month is required)'
            else:
                m = 'post' if filters.get('posted_state', 'Un-Posted') == 'Un-Posted' else 'posted'
                rows, total = FinancialAccountsModel.get_bill_posting_queue(m, filters, page, per_page_ops, loc_id=loc_id)
    elif slug == 'bill_reversal':
        if searched:
            rows, total = FinancialAccountsModel.get_bill_posting_queue('reversal', filters, page, per_page_ops, loc_id=loc_id)
    elif slug == 'bill_unposting':
        if searched or request.args.get('view_id'):
            uf = dict(filters, fin_id=fy.get('id', ''))
            rows, total = FinancialAccountsModel.get_bill_unposting_vouchers(uf, page, per_page_ops, loc_id=loc_id)
            if request.args.get('view_id'):
                ud = FinancialAccountsModel.get_voucher_detail(request.args.get('view_id'))
                if ud and _can_view_voucher_detail(ud):
                    unpost_detail = ud
    elif slug in ('salary_posting', 'voucher_marking'):
        if searched:
            rows, total = FinancialAccountsModel.get_bill_posting_queue('post', filters, page, 15, loc_id=loc_id) if slug == 'salary_posting' else FinancialAccountsModel.get_comp_vouchers(page, 15, filters.get('q', ''), filters=filters, loc_id=loc_id)
        if slug == 'voucher_marking' and allot_searched:
            allot_rows, allot_total = FinancialAccountsModel.get_alloted_bills(filters, page=1, per_page=100, loc_id=loc_id, user_id=uid)
    elif slug == 'approve_receipt_challan':
        if searched:
            if not safe_int(filters.get('fee_id'), 0):
                ops_msg = 'Fee Type is Required!'
            else:
                rows, approved_rc_rows = FinancialAccountsModel.get_approve_receipt_challans(filters)
                total = len(rows)
    elif slug == 'post_receipt_challan':
        per_page_ops = 200
        if searched or request.args.get('view_id'):
            rows, total = FinancialAccountsModel.get_unposted_receipt_challans(filters, page, per_page_ops)
        if request.args.get('view_id'):
            post_detail = FinancialAccountsModel.get_receipt_challan_detail(request.args.get('view_id'))
            cash_bank_ledgers = FinancialAccountsModel.get_cash_bank_ledgers()
        if rv_searched:
            rv_from = request.args.get('rv_from', fy.get('start_dmy', '01/04/2026'))
            rv_to = request.args.get('rv_to', fy.get('end_dmy', '31/03/2027'))
            f_iso = safe_date_iso(rv_from)
            t_iso = safe_date_iso(rv_to)
            fy_s = safe_date_iso(fy.get('start_dmy', '01/04/2026'))
            fy_e = safe_date_iso(fy.get('end_dmy', '31/03/2027'))
            if (f_iso and fy_s and f_iso < fy_s) or (t_iso and fy_e and t_iso > fy_e):
                rv_msg = f"Current Financial Year is {fy.get('start_dmy', '01/04/2026')} - {fy.get('end_dmy', '31/03/2027')} (For More information Contact to Administrator)"
                rv_rows = []
            else:
                rv_filters = {
                    'fin_id': fy.get('id', ''),
                    'loc_id': loc_id,
                    'ddo_id': default_ddo_id,
                    'from_date': rv_from,
                    'to_date': rv_to,
                    'voucher_no': request.args.get('rv_vno', ''),
                    'manual_vno': request.args.get('rv_manual_vno', ''),
                    'amount': request.args.get('rv_amount', ''),
                    'from_receipt_challan': True,
                }
                rv_rows, _ = FinancialAccountsModel.get_vouchers(rv_filters, vtid=1, page=1, per_page=50)
                if not rv_rows:
                    rv_msg = 'Record Not Found'
    elif slug == 'verify_receipt_challan':
        per_page_ops = 50
        if searched:
            rows, total = FinancialAccountsModel.get_posted_receipt_challans_for_verification(filters, page, per_page_ops)
    elif slug == 'receipt_challan':
        if searched:
            rc_f = dict(filters, fin_id=fy.get('id', ''))
            rows, total = FinancialAccountsModel.get_receipt_challans(rc_f, page, 15)
    else:
        rows, total = FinancialAccountsModel.get_receipt_challans(filters, page, 15)

    pagination, page_range = _paginate(page, per_page_ops, total)
    eff_dept_ddo = filters.get('ddo_id') or (default_ddo_id if slug != 'post_receipt_challan' else '')
    if slug == 'post_receipt_challan':
        depts = FinancialAccountsModel.get_departments(ddo_id=eff_dept_ddo) if eff_dept_ddo else []
    else:
        depts = FinancialAccountsModel.get_departments(loc_id=loc_id, ddo_id=eff_dept_ddo) if 'receipt' in slug else []
    sections = FinancialAccountsModel.get_sections(filters.get('dept_id')) if ('receipt' in slug and filters.get('dept_id')) else []
    schemes = FinancialAccountsModel.get_schemes(filters.get('fund_id')) if filters.get('fund_id') else []
    needs_sectors = slug in ('bill_posting', 'bill_reversal', 'voucher_marking')
    sectors = FinancialAccountsModel.get_sectors(filters.get('ddo_id') or (default_ddo_id if default_ddo_id != 'VC-37' else None)) if needs_sectors else []
    fee_types = FinancialAccountsModel.get_fee_types() if 'receipt' in slug else []
    auto_challan_no = FinancialAccountsModel.get_next_receipt_challan_no(default_ddo_id, fy) if slug == 'receipt_challan' else ''
    rc_ledgers = []
    payment_modes = []
    if slug == 'receipt_challan' and searched:
        rc_ledgers = FinancialAccountsModel.get_receipt_challan_ledgers(
            default_ddo_id, filters.get('fee_id'), filters.get('fund_id'), filters.get('anc_id'), filters.get('dept_id')
        )
        payment_modes = FinancialAccountsModel.get_payment_modes_alpha()
    needs_bills = slug in ('bill_posting', 'bill_reversal', 'bill_unposting', 'voucher_marking')
    needs_banks = slug in ('bank_reconcile_entry', 'bank_reconcile_report', 'cheque_printing', 'rtgs_transfer')
    return render_template(
        'financial_accounts/ops.html',
        slug=slug, heading=heading, fy=fy, filters=filters, searched=searched,
        today_dmy=datetime.now().strftime('%d/%m/%Y'), cur_year=datetime.now().year,
        loc_id=loc_id, loc_name=loc_name, ddo_name=ddo_name, default_ddo_id=default_ddo_id, auto_challan_no=auto_challan_no,
        rows=rows, pagination=pagination, page_range=page_range,
        fin_years=FinancialAccountsModel.get_fin_years(), ddos=ddos,
        sectors=sectors, fund_types=FinancialAccountsModel.get_fund_types(),
        schemes=schemes, soes=FinancialAccountsModel.get_soes() if needs_bills else [],
        bill_types=FinancialAccountsModel.get_bill_types() if needs_bills else [],
        voucher_types=FinancialAccountsModel.get_voucher_types() if slug == 'bill_unposting' else [],
        bank_ledgers=FinancialAccountsModel.get_ledgers(group_type='B', limit=200) if needs_banks else [],
        depts=depts, sections=sections, fee_types=fee_types,
        rc_ledgers=rc_ledgers, payment_modes=payment_modes,
        post_detail=post_detail, unpost_detail=unpost_detail, ops_msg=ops_msg, cash_bank_ledgers=cash_bank_ledgers,
        locked_fund_id=locked_fund_id, voucher_codes=voucher_codes,
        allot_rows=allot_rows, allot_total=allot_total, allot_searched=allot_searched,
        rv_rows=rv_rows, rv_searched=rv_searched, rv_msg=rv_msg,
        approved_rc_rows=approved_rc_rows, page_rights=page_rights,
    )


# ------------------------------------------------------------------
# ALL ACCOUNTS REPORTS, ANNUAL SCHEDULES 1-23 & RECEIPT REPORTS (PDF & EXCEL)
# ------------------------------------------------------------------
@accounts_bp.route('/report/<slug>')
def report_page(slug):
    if slug == 'deductions_details':
        return redirect(url_for('payroll.deductions_pay_sheet'))
    if slug == 'bank_statement':
        return redirect(url_for('payroll.report_bank_statement'))
    if slug == 'arrear_bank_statement':
        return redirect(url_for('payroll.report_arrear_bank_statement'))

    titles = {
        'bank_book': 'Bank Book',
        'cash_book': 'Cash Book',
        'ledger_book_scheme': 'Ledger Book Scheme Dependent',
        'ledger_book': 'Ledger Book',
        'trial_balance': 'Trial Balance',
        'schedule_summary': 'Schedules (Standard Format)',
        'balance_sheet': 'Balance Sheet',
        'classified_abstract': 'Classified Abstract Of Expenditure Report',
        'month_wise_expense': 'Month Wise Expense Report',
        'cash_rp_expense': 'Receipt & Payment Report',
        'cash_rp_income': 'Cash (Receipt and Payment) Income Report',
        'income_expenditure': 'Income & Expenditure Report',
        'month_wise_ledger': 'Month Wise Ledger Dr/Cr Report',
        'month_wise_income': 'Month Wise Income Report',
        'date_wise_income': 'Date Wise Income Report',
        'dept_monthly_income': 'Department Monthly Income',
        'dept_yearly_income': 'Department Annual Income',
        'security_report': 'Security Report',
        'monthwise_income_stmt': 'MonthWise Income Statement',
        'monthly_bank_ledger': 'Monthly Bank Ledger',
        'monthly_undrawn': 'Monthly Undrawn List',
        'guc_report': 'GUC Report',
        'guc_report_new': 'GUC Report',
        'nps_statement': 'NPS Statement',
        'bank_statement_consolidate': 'Bank Statement Consolidate',
        'schedule_1': 'SCHEDULE 1-CORPUS/CAPITAL FUND',
        'schedule_2': 'SCHEDULE 2-RESERVES AND SURPLUS',
        'schedule_3': 'SCHEDULE 3 - EARMARKED / ENDOWMENT FUND',
        'schedule_4': 'SCHEDULE 4 - SECURED LOANS & BORROWINGS',
        'schedule_5': 'SCHEDULE 5 - UNSECURED LOANS & BORROWINGS',
        'schedule_6': 'SCHEDULE 6 - DEFFERED CREDIT LIABILITIES',
        'schedule_7': 'SCHEDULE 7 - CURRENT LIABILITIES & PROVISIONS',
        'schedule_8': 'SCHEDULE 8-Fixed Assets',
        'schedule_9': 'SCHEDULE 9 - INVESTMENTS FROM EARMARKED / ENDOWMENT FUNDS',
        'schedule_10': 'SCHEDULE 10 - INVESTMENT OTHERS',
        'schedule_11': 'SCHEDULE 11 - CURRENT ASSETS, LOANS AND ADVANCES',
        'schedule_12': 'SCHEDULE 12 - INCOME FROM SALES/SERVICES',
        'schedule_13': 'SCHEDULE 13 - GRANTS/SUBSIDIES',
        'schedule_14': 'SCHEDULE 14 - FEES / SUBSCRIPTIONS',
        'schedule_15': 'SCHEDULE 15 - INCOME FROM INVESTMENTS',
        'schedule_16': 'SCHEDULE 16 - INCOME FROM ROYALTY AND PUBLICATION',
        'schedule_17': 'SCHEDULE 17 - INTEREST EARNED',
        'schedule_18': 'SCHEDULE 18 - OTHER INCOME',
        'schedule_19': 'SCHEDULE 19 - INCREASE / DECREASE IN STOCK OF FINISHED GOODS AND WORK-IN-PROGRESS',
        'schedule_20': 'SCHEDULE 20 - ESTABLISHMENT EXPENSES',
        'schedule_21': 'SCHEDULE 21 - OTHER ADMINISTRATIVE EXPENSES',
        'schedule_22': 'SCHEDULE 22 - EXPENDITURE ON GRANTS, SUBSIDIES ETC.',
        'schedule_23': 'SCHEDULE 23 - INTEREST',
    }
    heading = titles.get(slug, 'Financial Accounts Report')
    uid = session.get('user_id')
    loc_id = _resolve_active_loc_id()
    caption = _FA_REPORT_CAPTIONS.get(slug, '')
    page_rights = _get_fa_page_rights(uid, loc_id, caption)
    if not page_rights['view'] and slug.startswith('schedule_'):
        # Allow Balance Sheet / Income & Expenditure users to drill into Schedules 1-11 / 12-23
        sch_no = safe_int(slug.replace('schedule_', ''), 0)
        parent_cap = 'Balance Sheet' if 1 <= sch_no <= 11 else ('Income & Expenditure Report' if 12 <= sch_no <= 23 else '')
        if parent_cap:
            parent_rights = _get_fa_page_rights(uid, loc_id, parent_cap)
            if parent_rights['view']:
                page_rights = parent_rights
    if not page_rights['view']:
        flash(f'You do not have view permission for {caption or heading} at this location.', 'warning')
        return redirect(url_for('accounts.dashboard'))
    fy = FinancialAccountsModel.get_active_fin_year(uid)
    loc_name = FinancialAccountsModel.get_location_name(loc_id)
    default_ddo_id, ddo_name = FinancialAccountsModel.get_default_ddo_for_location(loc_id)
    ddos = FinancialAccountsModel.get_ddos(loc_id=loc_id, location_scoped=True)
    fetched = request.args.get('fetch') == '1'
    exp = (request.args.get('export') or '').lower()
    if slug == 'guc_report' and fetched and not exp:
        exp = 'excel'
    req_ddo = (request.args.get('ddo_id') or '').strip()
    if not req_ddo and default_ddo_id != 'VC-37':
        req_ddo = default_ddo_id
    elif not req_ddo and (slug in ('bank_book', 'cash_book', 'ledger_book', 'ledger_book_scheme', 'trial_balance', 'schedule_summary', 'balance_sheet', 'income_expenditure', 'month_wise_ledger', 'cash_rp_expense', 'dept_yearly_income') or slug.startswith('schedule_')):
        req_ddo = default_ddo_id
    filters = {
        'fin_id': request.args.get('fin_id', fy['id']),
        'loc_id': loc_id,
        'ddo_id': req_ddo,
        'sector_id': request.args.get('sector_id', ''),
        'fund_id': request.args.get('fund_id', ''),
        'anc_id': request.args.get('anc_id', ''),
        'group_id': request.args.get('group_id', ''),
        'ledger_id': request.args.get('ledger_id', ''),
        'schedule_id': request.args.get('schedule_id', ''),
        'date_mode': request.args.get('date_mode', 'day'),
        'from_date': request.args.get('from_date', fy.get('start_dmy', '01/04/2026')),
        'to_date': request.args.get('to_date', fy.get('end_dmy', '31/03/2027')),
        'as_on_date': request.args.get('as_on_date', fy.get('end_dmy', '31/03/2027') if slug == 'schedule_8' else (datetime.now().strftime('%d/%m/%Y') if slug in ('trial_balance', 'balance_sheet') else fy.get('start_dmy', '01/04/2026'))),
        'month': request.args.get('month', 'ALL'),
        'suppress_zero': request.args.get('suppress_zero', '1' if (slug == 'trial_balance' and not fetched) else ''),
        'report_type': request.args.get('report_type', ''),
        'report_criteria': request.args.get('report_criteria', ''),
    }
    headers, data = ([], [])
    if fetched or exp:
        headers, data = FinancialAccountsModel.get_report_data(slug, filters)
    if exp == 'excel':
        return _export_excel(
            f'accounts_{slug}.xlsx', headers, data,
            title=heading.upper(),
            subtitle=f"Financial Year: {fy['name']} | DDO: {ddo_name} | Location: {loc_name}",
        )
    if exp == 'pdf':
        sel_led_name = ''
        if filters.get('ledger_id'):
            sel_led_name = DB.fetch_scalar("SELECT LedgerName FROM Acct_Ledger_Master WHERE pk_lid = ?", [filters['ledger_id']]) or ''
        is_ason_rpt = slug in ('trial_balance', 'balance_sheet', 'income_expenditure', 'schedule_summary') or slug.startswith('schedule_')
        date_lbl = filters.get('as_on_date') if is_ason_rpt else (filters.get('from_date') if filters.get('date_mode') != 'between' else f"{filters.get('from_date')} to {filters.get('to_date')}")
        date_key = 'As On Date' if is_ason_rpt else 'Period'
        pdf_meta = {'Location': loc_name, 'DDO': ddo_name, 'Report': heading, 'F.Y.': fy['name'], date_key: date_lbl}
        if sel_led_name:
            pdf_meta['Ledger'] = sel_led_name
        buf = generate_crystal_pdf(
            title=heading.upper(),
            subtitle=f"Financial Year: {fy['name']}" + (f" | Ledger: {sel_led_name}" if sel_led_name else '') + f" | {date_key}: {date_lbl}",
            filters_meta=pdf_meta,
            headers=headers, rows=data, landscape_mode=True,
            signature_labels=['Accountant', 'Accounts Officer', 'Comptroller'],
        )
        resp = make_response(buf.getvalue())
        resp.headers['Content-Type'] = 'application/pdf'
        resp.headers['Content-Disposition'] = f'inline; filename="{safe_filename(f"accounts_{slug}.pdf", "accounts_report.pdf")}"'
        return resp

    schemes = FinancialAccountsModel.get_schemes(filters['fund_id']) if filters.get('fund_id') else []
    needs_rpt_sectors = slug.startswith('schedule_') or slug in (
        'income_expenditure', 'classified_abstract', 'month_wise_expense',
        'guc_report', 'date_wise_income', 'cash_rp_expense', 'cash_rp_income',
    )
    sectors = FinancialAccountsModel.get_sectors(filters.get('ddo_id') or (default_ddo_id if default_ddo_id != 'VC-37' else None)) if needs_rpt_sectors else []
    fund_types_list = FinancialAccountsModel.get_fund_types()
    selected_fund_name = next((f['name'] for f in fund_types_list if str(f['id']) == str(filters.get('fund_id') or '')), '')
    selected_scheme_name = next((s['name'] for s in schemes if str(s['id']) == str(filters.get('anc_id') or '')), '')
    needs_grp_led = slug in (
        'bank_book', 'cash_book', 'ledger_book', 'ledger_book_scheme',
        'schedule_summary', 'month_wise_ledger', 'monthly_bank_ledger',
        'monthly_undrawn', 'security_report',
    )
    forced_group_type = ''
    if needs_grp_led:
        all_groups = FinancialAccountsModel.get_groups()
        if slug in ('bank_book', 'monthly_bank_ledger'):
            forced_group_type = 'B'
            rpt_groups = [g for g in all_groups if (g.get('group_type') or '').strip().upper() == 'B']
        elif slug == 'cash_book':
            forced_group_type = 'C'
            rpt_groups = [g for g in all_groups if (g.get('group_type') or '').strip().upper() == 'C']
        else:
            rpt_groups = all_groups
        rpt_ledgers = FinancialAccountsModel.get_ledgers(
            group_id=filters.get('group_id') or None,
            group_type=forced_group_type or None,
            limit=6000 if (filters.get('group_id') or forced_group_type) else 500,
        )
    else:
        rpt_groups = []
        rpt_ledgers = []
    selected_ledger_name = ''
    if filters.get('ledger_id'):
        selected_ledger_name = next((l['name'] for l in rpt_ledgers if str(l['id']) == str(filters['ledger_id'])), '') or (
            DB.fetch_scalar("SELECT LedgerName FROM Acct_Ledger_Master WHERE pk_lid = ?", [filters['ledger_id']]) or ''
        )
    return render_template(
        'financial_accounts/report.html',
        slug=slug, heading=heading, fy=fy, filters=filters, fetched=fetched,
        headers=headers, data=data, loc_id=loc_id, loc_name=loc_name, ddo_name=ddo_name, default_ddo_id=default_ddo_id,
        page_rights=page_rights, forced_group_type=forced_group_type, selected_ledger_name=selected_ledger_name,
        selected_fund_name=selected_fund_name, selected_scheme_name=selected_scheme_name,
        today_dmy=datetime.now().strftime('%d/%m/%Y'),
        fin_years=FinancialAccountsModel.get_fin_years(), ddos=ddos,
        sectors=sectors,
        fund_types=fund_types_list, schemes=schemes,
        groups=rpt_groups, schedules=FinancialAccountsModel.get_schedules() if slug == 'schedule_summary' else [],
        ledgers=rpt_ledgers,
    )
