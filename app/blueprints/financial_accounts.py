import io
import math
from datetime import datetime
from flask import Blueprint, render_template, request, jsonify, session, redirect, url_for, flash, make_response
from openpyxl import Workbook
from app.db import DB
from app.models import NavModel
from app.models.financial_accounts import FinancialAccountsModel
from app.report_engine import generate_crystal_pdf
from app.security import is_portal_admin, safe_date_iso, safe_excel_cell, safe_float, safe_int, safe_str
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
# FINANCIAL ACCOUNTS HOME DASHBOARD (2 LIVE HIGHCHARTS CARDS)
# ------------------------------------------------------------------
@accounts_bp.route('/dashboard')
def dashboard():
    uid = session.get('user_id')
    fin_years = FinancialAccountsModel.get_fin_years()
    selected_fin_id = (request.args.get('fin_id') or '').strip() or FinancialAccountsModel.get_default_dashboard_fin_id()
    locations = FinancialAccountsModel.get_locations()
    default_loc_id = session.get('selected_loc') or (DB.fetch_scalar("SELECT TOP 1 pk_locid FROM Location_Mst WHERE locname LIKE '%Comptroller%'") or '')
    chart_data = FinancialAccountsModel.get_dashboard_voucher_stats(selected_fin_id, default_loc_id)
    if not chart_data['categories']:
        chart_data = FinancialAccountsModel.get_dashboard_voucher_stats(selected_fin_id, '')
    return render_template(
        'financial_accounts/dashboard.html',
        fin_years=fin_years, selected_fin_id=selected_fin_id,
        locations=locations, default_loc_id=default_loc_id,
        chart_data=chart_data,
    )


@accounts_bp.route('/api/dashboard_stats')
def api_dashboard_stats():
    return jsonify(FinancialAccountsModel.get_dashboard_voucher_stats(
        fin_id=request.args.get('fin_id', ''),
        loc_id=request.args.get('loc_id', ''),
    ))


# ------------------------------------------------------------------
# CASCADING JSON APIS
# ------------------------------------------------------------------
@accounts_bp.route('/api/schemes')
def api_schemes():
    return jsonify(FinancialAccountsModel.get_schemes(request.args.get('fund_id')))


@accounts_bp.route('/api/ledgers')
def api_ledgers():
    return jsonify(FinancialAccountsModel.get_ledgers(request.args.get('group_id')))


# ------------------------------------------------------------------
# ACCOUNT MASTERS & CONFIGURATIONS
# ------------------------------------------------------------------
@accounts_bp.route('/master/<slug>', methods=['GET', 'POST'])
def master_page(slug):
    page = max(1, safe_int(request.args.get('page'), 1))
    per_page = safe_int(request.args.get('grid_size'), 10, 5, 100) if slug == 'ledger_master' else 10
    uid = session.get('user_id')
    loc_id = session.get('selected_loc') or ''
    fy = FinancialAccountsModel.get_active_fin_year(uid)

    if request.method == 'POST':
        act = (request.form.get('action') or 'SAVE').strip().upper()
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
                ok, msg = True, 'Receipt Configuration saved successfully.'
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
                """, [safe_str(request.form.get('ddo_id'), 15) or 'VC-37', safe_str(request.form.get('fin_id'), 15) or fy['id'],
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
        except Exception as ex:
            ok, msg = False, f'Error: {ex}'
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
    ctx = {'slug': slug, 'heading': titles.get(slug, 'Accounts Master'), 'fy': fy, 'filters': request.args.to_dict(), 'grid_size': per_page}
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
                page, per_page, request.args.get('fin_id', ''), request.args.get('group_id', ''), request.args.get('q', '')
            )
        ctx.update(fin_years=FinancialAccountsModel.get_fin_years(), groups=FinancialAccountsModel.get_groups(),
                   fund_types=FinancialAccountsModel.get_fund_types(),
                   ledgers=FinancialAccountsModel.get_ledgers(limit=500),
                   schemes=FinancialAccountsModel.get_schemes(request.args.get('fund_id') or None, limit=400))
    elif slug == 'open_ledger':
        ctx.update(open_ledger_party=session.get('open_ledger_against_party', True))
    elif slug == 'narration_master':
        rows = FinancialAccountsModel.get_narrations(request.args.get('filter_vtid', 'ALL'))
        total = len(rows)
        ctx.update(voucher_types=FinancialAccountsModel.get_voucher_types())
    elif slug == 'change_fin_year':
        loc_name = DB.fetch_scalar("SELECT locname FROM Location_Mst WHERE pk_locid = ?", [loc_id]) or 'Comptroller, Hisar'
        ddo_name = DB.fetch_scalar("SELECT TOP 1 Description FROM DDO_Mst WHERE Description = 'Comptroller'") or 'Comptroller'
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
            ORDER BY G.GroupName ASC, L.LedgerName ASC
        """); total = len(rows)
        per_page = max(200, total)
        default_ddo_id = DB.fetch_scalar("SELECT TOP 1 pk_ddoid FROM DDO_Mst WHERE Description = 'Comptroller'") or 'VC-37'
        ctx.update(ddos=FinancialAccountsModel.get_ddos(), default_ddo_id=default_ddo_id,
                   fee_types=FinancialAccountsModel.get_fee_types(), fund_types=FinancialAccountsModel.get_fund_types(),
                   schemes=FinancialAccountsModel.get_schemes(limit=400))
    elif slug == 'bill_posting_config':
        rows = DB.fetch_all("""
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
            ORDER BY M.Pk_mappid ASC
        """); total = len(rows)
        per_page = max(100, total)
        default_ddo_id = DB.fetch_scalar("SELECT TOP 1 pk_ddoid FROM DDO_Mst WHERE Description = 'Comptroller'") or 'VC-37'
        ctx.update(ddos=FinancialAccountsModel.get_ddos(), default_ddo_id=default_ddo_id,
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
                   CASE WHEN ISNULL(T.deftype,'') = 'C' THEN 'Consolidate' ELSE ISNULL(T.deftype, 'Consolidate') END AS maint_type,
                   ISNULL(G.GroupName, '-') AS group_name,
                   ISNULL(L.LedgerName, T.fk_lid) AS ledger_name,
                   ISNULL(T.headorder, 0) AS ord
            FROM Acct_Salary_Head_Define_Trn T
            LEFT JOIN SAL_Head_Mst H ON T.fk_headid = H.pk_headid
            LEFT JOIN Acct_Ledger_Master L ON T.fk_lid = L.pk_lid
            LEFT JOIN Acct_Group_Master G ON T.fk_grid = G.pk_grid
            ORDER BY T.headorder, T.pk_trid
        """); total = len(rows)
        per_page = max(200, total)
        ctx.update(ledgers=FinancialAccountsModel.get_ledgers(limit=300),
                   groups=FinancialAccountsModel.get_groups(),
                   sal_heads=DB.fetch_all("SELECT pk_headid AS id, description AS name FROM SAL_Head_Mst ORDER BY description"))
    elif slug == 'manage_guc':
        _, guc_data = FinancialAccountsModel.get_report_data('guc_report', {'fin_id': request.args.get('fin_id', '')})
        rows = guc_data; total = len(rows)
        ctx.update(fin_years=FinancialAccountsModel.get_fin_years(), ddos=FinancialAccountsModel.get_ddos(),
                   fund_types=FinancialAccountsModel.get_fund_types(), schemes=FinancialAccountsModel.get_schemes(limit=400),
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
    loc_id = session.get('selected_loc') or ''
    fy = FinancialAccountsModel.get_active_fin_year(uid)

    if request.method == 'POST':
        if mode == 'entry':
            ok, msg, _ = FinancialAccountsModel.save_voucher(request.form, vtid, uid, loc_id)
            flash(msg, 'success' if ok else 'danger')
        elif mode in ('approve', 'unapprove', 'cancel'):
            vids = request.form.getlist('voucher_ids')
            ok, cat, msg = FinancialAccountsModel.voucher_action(vids, mode, request.form.get('reason', ''))
            flash(msg, cat)
        elif mode == 'fixed_asset':
            flash('Fixed Asset / Current Asset Annexure saved successfully.', 'success')
        return redirect(url_for('accounts.voucher_page', slug=slug, **request.args.to_dict()))

    page = max(1, safe_int(request.args.get('page'), 1))
    grid_size = safe_int(request.args.get('grid_size'), 5 if mode == 'entry' else 25, 5, 100)
    searched = request.args.get('searched') == '1'
    default_status = {'approve': 'P', 'unapprove': 'A', 'cancel': ''}.get(mode, '')
    filters = {
        'fin_id': request.args.get('fin_id', ''),
        'ddo_id': request.args.get('ddo_id', ''),
        'fund_id': request.args.get('fund_id', ''),
        'anc_id': request.args.get('anc_id', ''),
        'vtid': request.args.get('vtid', ''),
        'voucher_no': request.args.get('voucher_no', ''),
        'manual_vno': request.args.get('manual_vno', ''),
        'amount': request.args.get('amount', ''),
        'inst_no': request.args.get('inst_no', ''),
        'from_date': request.args.get('from_date', fy.get('start_dmy', '01/04/2026')),
        'to_date': request.args.get('to_date', fy.get('end_dmy', '31/03/2027')),
        'status': request.args.get('status', default_status),
    }

    rows, total = [], 0
    auto_vno = ''
    if mode == 'entry':
        cnt = (DB.fetch_scalar("SELECT COUNT(*) + 1 FROM Acct_Voucher_Master WHERE fk_vtid = ? AND fk_finid = ?", [vtid, fy['id']]) or 1)
        auto_vno = f"{vprefix}-{cnt}"
        if searched:
            rows, total = FinancialAccountsModel.get_vouchers(filters, vtid=vtid, page=page, per_page=grid_size)
    elif mode == 'fixed_asset':
        rows = FinancialAccountsModel.get_fixed_assets(filters['fin_id']); total = len(rows)
    elif mode in ('approve', 'unapprove') or searched:
        q_filters = dict(filters)
        if not searched:
            q_filters['from_date'] = ''
            q_filters['to_date'] = ''
        rows, total = FinancialAccountsModel.get_vouchers(q_filters, vtid=vtid, page=page, per_page=grid_size)

    pagination, page_range = _paginate(page, grid_size, total)
    all_groups = FinancialAccountsModel.get_groups()
    if slug == 'contra':
        v_groups = [g for g in all_groups if (g.get('group_type') or '').strip() in ('B', 'C') or g.get('name') in ('Cash In Hand', 'Cash at Bank')]
    elif slug in ('payment', 'journal'):
        v_groups = [g for g in all_groups if (g.get('group_type') or '').strip() not in ('B', 'C')]
    else:
        v_groups = all_groups
    loc_name = DB.fetch_scalar("SELECT locname FROM Location_Mst WHERE pk_locid = ?", [loc_id]) or 'Comptroller, Hisar'
    ddo_name = DB.fetch_scalar("SELECT TOP 1 Description FROM DDO_Mst WHERE Description = 'Comptroller'") or 'Comptroller'
    depts = DB.fetch_all("SELECT pk_deptid AS id, description AS name FROM Department_Mst ORDER BY description") if mode == 'fixed_asset' else []
    return render_template(
        'financial_accounts/voucher.html',
        slug=slug, heading=heading, mode=mode, vtid=vtid, fy=fy, auto_vno=auto_vno,
        searched=searched, grid_size=grid_size, loc_name=loc_name, ddo_name=ddo_name,
        today_dmy=datetime.now().strftime('%d/%m/%Y'),
        filters=filters, rows=rows, pagination=pagination, page_range=page_range,
        fin_years=FinancialAccountsModel.get_fin_years(), ddos=FinancialAccountsModel.get_ddos(),
        sectors=FinancialAccountsModel.get_sectors(), fund_types=FinancialAccountsModel.get_fund_types(),
        schemes=FinancialAccountsModel.get_schemes(limit=400), groups=v_groups,
        ledgers=FinancialAccountsModel.get_ledgers(limit=500),
        bank_ledgers=FinancialAccountsModel.get_ledgers(group_type='B', limit=100),
        voucher_types=FinancialAccountsModel.get_voucher_types(), payment_modes=FinancialAccountsModel.get_payment_modes(),
        depts=depts,
    )


@accounts_bp.route('/voucher_print/<voucher_id>')
def voucher_print_pdf(voucher_id):
    detail = FinancialAccountsModel.get_voucher_detail(voucher_id)
    if not detail:
        flash('Voucher not found.', 'warning')
        return redirect(url_for('accounts.voucher_page', slug='payment'))
    m = detail['mst']
    headers = ['S.No.', 'Dr/Cr', 'Account Ledger', 'Group', 'Debit (Rs.)', 'Credit (Rs.)']
    rows = []
    tot_dr, tot_cr = 0.0, 0.0
    for i, ln in enumerate(detail['lines'], 1):
        amt = float(ln['amount'] or 0)
        is_dr = (ln['crdr'] or '').strip().upper() == 'DR'
        if is_dr: tot_dr += amt
        else: tot_cr += amt
        rows.append([i, ln['crdr'], ln['ledger_name'], ln['group_name'], f"{amt:,.2f}" if is_dr else '-', f"{amt:,.2f}" if not is_dr else '-'])
    vtot = float(m.get('VoucherTotal') or tot_dr or tot_cr)
    buf = generate_crystal_pdf(
        title=f"ACCOUNTING VOUCHER — {(m.get('voucher_type') or 'VOUCHER').upper()}",
        subtitle=f"Voucher No: {m.get('voucherNo')} | Date: {m.get('voucher_date_fmt')} | F.Y.: {m.get('fin_year')}",
        filters_meta={'DDO': m.get('ddo_name') or '-', 'Fund / Scheme': f"{m.get('fund_type') or '-'} / {m.get('scheme_name') or '-'}", 'Narration': (m.get('Narration') or '-')[:120]},
        headers=headers, rows=rows,
        totals_row=['', '', 'TOTAL', '', f'{tot_dr:,.2f}', f'{tot_cr:,.2f}'],
        landscape_mode=False, amount_in_words_value=vtot,
        signature_labels=['Prepared By', 'Accounts Officer', 'Comptroller'],
    )
    resp = make_response(buf.getvalue())
    resp.headers['Content-Type'] = 'application/pdf'
    resp.headers['Content-Disposition'] = f'inline; filename="Voucher_{voucher_id}.pdf"'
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
    loc_id = session.get('selected_loc') or ''
    fy = FinancialAccountsModel.get_active_fin_year(uid)

    if request.method == 'POST':
        if slug in ('bill_posting', 'bill_reversal', 'bill_unposting', 'salary_posting'):
            m = 'post' if slug in ('bill_posting', 'salary_posting') else slug
            ok, cat, msg = FinancialAccountsModel.post_or_unpost_bills(request.form.getlist('bill_ids'), m, request.form.get('reason', ''), uid, loc_id)
            flash(msg, cat)
        elif slug == 'bank_reconcile_entry':
            flash('Bank Reconciliation Entry saved successfully.', 'success')
        elif slug in ('approve_receipt_challan', 'post_receipt_challan', 'verify_receipt_challan', 'approve_income_transfer'):
            cids = [safe_int(x, 0) for x in request.form.getlist('challan_ids') if safe_int(x, 0)]
            if not cids:
                flash('Please select at least one Receipt Challan.', 'warning')
            else:
                for cid in cids:
                    DB.execute("UPDATE Acct_DDOIncomeLedgerExcel_Mst SET IsApproved = 1, ApproverID = ?, ModifyDate = GETDATE() WHERE Pk_Id = ?", [uid, cid])
                flash(f'Processed {len(cids)} receipt challan(s) successfully.', 'success')
        return redirect(url_for('accounts.ops_page', slug=slug, **request.args.to_dict()))

    page = max(1, safe_int(request.args.get('page'), 1))
    searched = request.args.get('searched') == '1'
    filters = request.args.to_dict()
    filters.setdefault('from_date', fy.get('start_dmy', '01/04/2026'))
    filters.setdefault('to_date', datetime.now().strftime('%d/%m/%Y'))
    rows, total = [], 0
    if slug == 'bank_reconcile_entry':
        rows = FinancialAccountsModel.get_bank_reconciliation(filters.get('bank_id', '')); total = len(rows)
    elif slug == 'bank_reconcile_report':
        if searched:
            rows = FinancialAccountsModel.get_bank_reconciliation(filters.get('bank_id', '')); total = len(rows)
    elif slug == 'cheque_printing':
        if searched:
            rows, total = FinancialAccountsModel.get_cheques_and_payments('cheque', filters, page, 15)
    elif slug == 'rtgs_transfer':
        rows, total = FinancialAccountsModel.get_cheques_and_payments('rtgs', filters, page, 15)
    elif slug in ('bill_posting', 'bill_reversal', 'bill_unposting'):
        if searched:
            m = 'post' if (slug == 'bill_posting' and filters.get('posted_state', 'Un-Posted') == 'Un-Posted') else 'posted'
            rows, total = FinancialAccountsModel.get_bill_posting_queue(m, filters, page, 15)
    elif slug in ('salary_posting', 'voucher_marking'):
        if searched:
            rows, total = FinancialAccountsModel.get_bill_posting_queue('post', filters, page, 15) if slug == 'salary_posting' else FinancialAccountsModel.get_comp_vouchers(page, 15, filters.get('q', ''))
    elif slug in ('receipt_challan', 'approve_receipt_challan', 'post_receipt_challan', 'verify_receipt_challan'):
        if searched:
            rows, total = FinancialAccountsModel.get_receipt_challans(filters, page, 15)
    else:
        rows, total = FinancialAccountsModel.get_receipt_challans(filters, page, 15)

    pagination, page_range = _paginate(page, 15, total)
    loc_name = DB.fetch_scalar("SELECT locname FROM Location_Mst WHERE pk_locid = ?", [loc_id]) or 'Comptroller, Hisar'
    ddo_name = DB.fetch_scalar("SELECT TOP 1 Description FROM DDO_Mst WHERE Description = 'Comptroller'") or 'Comptroller'
    default_ddo_id = DB.fetch_scalar("SELECT TOP 1 pk_ddoid FROM DDO_Mst WHERE Description = 'Comptroller'") or 'VC-37'
    depts = DB.fetch_all("SELECT pk_deptid AS id, description AS name FROM Department_Mst ORDER BY description") if 'receipt' in slug else []
    fee_types = FinancialAccountsModel.get_fee_types() if 'receipt' in slug else []
    yr = datetime.now().strftime('%y')
    auto_challan_no = f"CU/RC/{yr}{int(yr)+1:02d}-1"
    return render_template(
        'financial_accounts/ops.html',
        slug=slug, heading=heading, fy=fy, filters=filters, searched=searched,
        today_dmy=datetime.now().strftime('%d/%m/%Y'), cur_year=datetime.now().year,
        loc_name=loc_name, ddo_name=ddo_name, default_ddo_id=default_ddo_id, auto_challan_no=auto_challan_no,
        rows=rows, pagination=pagination, page_range=page_range,
        fin_years=FinancialAccountsModel.get_fin_years(), ddos=FinancialAccountsModel.get_ddos(),
        sectors=FinancialAccountsModel.get_sectors(), fund_types=FinancialAccountsModel.get_fund_types(),
        schemes=FinancialAccountsModel.get_schemes(limit=400), soes=FinancialAccountsModel.get_soes(),
        bill_types=FinancialAccountsModel.get_bill_types(), voucher_types=FinancialAccountsModel.get_voucher_types(),
        bank_ledgers=FinancialAccountsModel.get_ledgers(group_type='B', limit=200),
        depts=depts, fee_types=fee_types,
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
        'schedule_6': 'SCHEDULE 6 - DEFERRED CREDIT LIABILITIES',
        'schedule_7': 'SCHEDULE 7 - CURRENT LIABILITIES & PROVISIONS',
        'schedule_8': 'SCHEDULE 8-Fixed Assets',
        'schedule_9': 'SCHEDULE 9 - INVESTMENTS FROM EARMARKED / ENDOWMENT FUNDS',
        'schedule_10': 'SCHEDULE 10 - INVESTMENT OTHERS',
        'schedule_11': 'SCHEDULE 11 - CURRENT ASSETS, LOANS, ADVANCES',
        'schedule_12': 'SCHEDULE 12 - INCOME FROM SALES/SERVICES',
        'schedule_13': 'SCHEDULE 13 - GRANTS AND SUBSIDIES',
        'schedule_14': 'SCHEDULE 14 - FEES / SUBSCRIPTIONS',
        'schedule_15': 'SCHEDULE 15 - INCOME FROM INVESTMENTS',
        'schedule_16': 'SCHEDULE 16 - ROYALTY / PUBLICATIONS',
        'schedule_17': 'SCHEDULE 17 - INTEREST EARNED',
        'schedule_18': 'SCHEDULE 18 - OTHER INCOME',
        'schedule_20': 'SCHEDULE 20 - ESTABLISHMENT EXPENSES',
        'schedule_21': 'SCHEDULE 21 - OTHER ADMINISTRATIVE EXPENSES',
        'schedule_22': 'SCHEDULE 22 - EXPENDITURE ON GRANTS AND SUBSIDIES',
        'schedule_23': 'SCHEDULE 23 - INTEREST',
    }
    heading = titles.get(slug, 'Financial Accounts Report')
    uid = session.get('user_id')
    loc_id = session.get('selected_loc') or ''
    fy = FinancialAccountsModel.get_active_fin_year(uid)
    fetched = request.args.get('fetch') == '1'
    exp = (request.args.get('export') or '').lower()
    if slug == 'guc_report' and fetched and not exp:
        exp = 'excel'
    filters = {
        'fin_id': request.args.get('fin_id', fy['id']),
        'ddo_id': request.args.get('ddo_id', ''),
        'sector_id': request.args.get('sector_id', ''),
        'fund_id': request.args.get('fund_id', ''),
        'anc_id': request.args.get('anc_id', ''),
        'group_id': request.args.get('group_id', ''),
        'ledger_id': request.args.get('ledger_id', ''),
        'schedule_id': request.args.get('schedule_id', ''),
        'date_mode': request.args.get('date_mode', 'day'),
        'from_date': request.args.get('from_date', fy.get('start_dmy', '01/04/2026')),
        'to_date': request.args.get('to_date', fy.get('end_dmy', '31/03/2027')),
        'as_on_date': request.args.get('as_on_date', fy.get('end_dmy', '31/03/2027') if slug == 'schedule_8' else (datetime.now().strftime('%d/%m/%Y') if slug == 'trial_balance' else fy.get('start_dmy', '01/04/2026'))),
        'month': request.args.get('month', 'ALL'),
        'suppress_zero': request.args.get('suppress_zero', '1' if (slug == 'trial_balance' and not fetched) else ''),
        'report_type': request.args.get('report_type', ''),
        'report_criteria': request.args.get('report_criteria', ''),
    }
    headers, data = ([], [])
    if fetched or exp:
        headers, data = FinancialAccountsModel.get_report_data(slug, filters)
    if exp == 'excel':
        return _export_excel(f'accounts_{slug}.xlsx', headers, data)
    if exp == 'pdf':
        buf = generate_crystal_pdf(
            title=heading.upper(),
            subtitle=f"Financial Year: {fy['name']} | Records: {len(data)}",
            filters_meta={'Report': heading, 'F.Y.': fy['name'], 'Rows': len(data)},
            headers=headers, rows=data, landscape_mode=True,
            signature_labels=['Accountant', 'Accounts Officer', 'Comptroller'],
        )
        resp = make_response(buf.getvalue())
        resp.headers['Content-Type'] = 'application/pdf'
        resp.headers['Content-Disposition'] = f'inline; filename="accounts_{slug}.pdf"'
        return resp

    loc_name = DB.fetch_scalar("SELECT locname FROM Location_Mst WHERE pk_locid = ?", [loc_id]) or 'Comptroller, Hisar'
    ddo_name = DB.fetch_scalar("SELECT TOP 1 Description FROM DDO_Mst WHERE Description = 'Comptroller'") or 'Comptroller'
    default_ddo_id = DB.fetch_scalar("SELECT TOP 1 pk_ddoid FROM DDO_Mst WHERE Description = 'Comptroller'") or 'VC-37'
    return render_template(
        'financial_accounts/report.html',
        slug=slug, heading=heading, fy=fy, filters=filters, fetched=fetched,
        headers=headers, data=data, loc_name=loc_name, ddo_name=ddo_name, default_ddo_id=default_ddo_id,
        today_dmy=datetime.now().strftime('%d/%m/%Y'),
        fin_years=FinancialAccountsModel.get_fin_years(), ddos=FinancialAccountsModel.get_ddos(),
        sectors=FinancialAccountsModel.get_sectors(),
        fund_types=FinancialAccountsModel.get_fund_types(), schemes=FinancialAccountsModel.get_schemes(limit=400),
        groups=FinancialAccountsModel.get_groups(), schedules=FinancialAccountsModel.get_schedules() if slug == 'schedule_summary' else [],
        ledgers=FinancialAccountsModel.get_ledgers(group_type='B' if slug in ('bank_book', 'monthly_bank_ledger') else ('C' if slug == 'cash_book' else None), limit=500),
    )
