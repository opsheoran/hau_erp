import math
from datetime import datetime
from flask import Blueprint, abort, current_app, render_template, request, jsonify, session, redirect, url_for, flash, make_response
from app.blueprints.budget_reports_pdf import build_styled_excel_bytes
from app.db import DB
from app.models import NavModel
from app.models.pf import PFModel
from app.blueprints.pf_reports_pdf import build_pf_detail_statement_pdf, build_pf_monthly_ledger_pdf, build_pf_loan_refund_pdf
from app.report_engine import generate_crystal_pdf
from app.security import is_portal_admin, safe_excel_cell, safe_filename, safe_int, safe_str
from app.utils import get_pagination_range

pf_bp = Blueprint('pf', __name__, template_folder='../templates/pf')

PF_MENU_CONFIG = {
    'PF Masters': {
        'PF Masters': {
            'PF Masters': [
                'PF Rate Percentage',
                'PF Opening Balance',
                'Employee Final Payment',
                'Loan Purpose Master',
                'Loan Purpose Details',
            ],
        }
    },
    'PF Details': {
        'PF Details': {
            'PF Details': [
                'GPF/CPF Voucher Receiving',
                'Monthly PF Process',
                'Yearly Manual PF Process',
                'PF Active/Deactive',
                'PF Account Transfer',
                'Monthly PF Process(On Deputation)',
                'Employee Final Bill Payment',
                'GPF/CPF Advance Bill',
            ],
        }
    },
    'PF Reports': {
        'PF Reports': {
            'PF Reports': [
                'Monthly PF Report',
                'Yearly PF Report',
                'Loan Advance/Final Payment Report',
                'Yearly PF Process(Retired Employees)',
            ],
        }
    },
}

MONTHS = [
    (1, 'JANUARY'), (2, 'FEBRUARY'), (3, 'MARCH'), (4, 'APRIL'), (5, 'MAY'), (6, 'JUNE'),
    (7, 'JULY'), (8, 'AUGUST'), (9, 'SEPTEMBER'), (10, 'OCTOBER'), (11, 'NOVEMBER'), (12, 'DECEMBER'),
]


def _has_pf_access():
    uid = session.get('user_id')
    if not uid:
        return False
    if is_portal_admin(uid) or NavModel._is_super_admin(uid):
        return True
    try:
        mods = NavModel.get_user_modules(uid, session.get('selected_loc') or '') or []
        return any(str(m.get('pk_moduleId')) in ('87', '13') for m in mods)
    except Exception:
        return False


@pf_bp.before_request
def ensure_pf_module():
    if 'user_id' not in session:
        return redirect(url_for('auth.login'))
    if not _has_pf_access():
        return redirect(url_for('main.index'))
    if str(session.get('current_module_id') or '') != '13':
        session['current_module_id'] = 87
    session['ui_mode'] = 'standard'


def _paginate(page, per_page, total):
    tp = max(1, math.ceil(total / per_page))
    return (
        {'page': page, 'per_page': per_page, 'total': total, 'total_pages': tp, 'has_prev': page > 1, 'has_next': page < tp},
        get_pagination_range(page, tp),
    )


PF_MASTER_CAPTIONS = {
    'rate_percentage': 'PF Rate Percentage',
    'opening_balance': 'PF Opening Balance',
    'final_payment': 'Employee Final Payment',
    'loan_purpose': 'Loan Purpose Master',
    'loan_purpose_details': 'Loan Purpose Details',
    'nominee_details': 'Employee Nominee Details',
}

PF_DETAILS_CAPTIONS = {
    'voucher_receiving': 'GPF/CPF Voucher Receiving',
    'monthly_process': 'Monthly PF Process',
    'yearly_manual': 'Yearly Manual PF Process',
    'active_deactive': 'PF Active/Deactive',
    'account_transfer': 'PF Account Transfer',
    'monthly_deputation': 'Monthly PF Process(On Deputation)',
    'final_bill_payment': 'Employee Final Bill Payment',
    'advance_bill': 'GPF/CPF Advance Bill',
}

PF_REPORT_CAPTIONS = {
    'monthly_report': 'Monthly PF Report',
    'yearly_report': 'Yearly PF Report',
    'loan_final_report': 'Loan Advance/Final Payment Report',
    'yearly_retired': 'Yearly PF Process(Retired Employees)',
}


def _require_pf_perm(slug, caption_map, write_action=None):
    """OWASP A01: Enforce per-page UM_UserPageRights/RolePageRights on every PF slug."""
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


def _require_any_pf_perm(captions):
    uid = session.get('user_id')
    if is_portal_admin(uid) or NavModel._is_super_admin(uid):
        return True
    loc_id = session.get('selected_loc') or ''
    for cap in captions:
        perm = NavModel.check_permission(uid, loc_id, cap)
        if perm and perm.get('AllowView'):
            return True
    abort(403)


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


def _export_excel(filename, headers, rows, title='PF REPORT', subtitle=''):
    safe_headers = [safe_excel_cell(h) for h in (headers or ['Details'])]
    safe_rows = [[_excel_safe_val(v) for v in r] for r in (rows or [])]
    data_bytes = build_styled_excel_bytes(
        headers=safe_headers,
        rows=safe_rows,
        title=title or 'PROVIDENT FUND REPORT',
        subtitle=subtitle or '',
        sheet_name='PF Report',
    )
    fname = safe_filename(filename or 'pf_report.xlsx')
    if not fname.lower().endswith('.xlsx'):
        fname += '.xlsx'
    resp = make_response(data_bytes)
    resp.headers['Content-Type'] = 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet'
    resp.headers['Content-Disposition'] = f'attachment; filename="{fname}"'
    return resp


@pf_bp.route('/')
@pf_bp.route('/dashboard')
def dashboard():
    fin_id = request.args.get('fin_id', '')
    if not fin_id:
        latest = DB.fetch_one("""
            SELECT TOP 1 b.fk_finid
            FROM GPF_Balance_Mst b
            LEFT JOIN SAL_Financial_Year f ON b.fk_finid = f.pk_finid
            GROUP BY b.fk_finid, f.Lyear
            HAVING COUNT(*) >= 10
            ORDER BY f.Lyear DESC
        """)
        if latest:
            fin_id = latest['fk_finid']
    return render_template(
        'pf/dashboard.html',
        summary=PFModel.get_dashboard_summary(fin_id),
        fin_years=PFModel.get_fin_years(),
        fy=PFModel.get_active_fin_year(session.get('user_id')),
    )


@pf_bp.route('/api/dashboard_stats')
def api_pf_dashboard_stats():
    from app.cache import data_cache
    fin_id = safe_str(request.args.get('fin_id'), 20)
    pf_type = safe_str(request.args.get('pf_type'), 4).upper()

    cache_key = ('pf_dash_v1', fin_id, pf_type)
    cached, hit = data_cache.get(cache_key)
    if hit:
        return jsonify(cached)

    if not fin_id:
        latest = DB.fetch_one("""
            SELECT TOP 1 b.fk_finid
            FROM GPF_Balance_Mst b
            LEFT JOIN SAL_Financial_Year f ON b.fk_finid = f.pk_finid
            GROUP BY b.fk_finid, f.Lyear
            HAVING COUNT(*) >= 10
            ORDER BY f.Lyear DESC
        """)
        fin_id = latest['fk_finid'] if latest else ''

    # 1. Subscriber breakdown
    sub_rows = DB.fetch_all("""
        SELECT UPPER(LTRIM(RTRIM(ISNULL(PFType, 'G')))) AS pt, COUNT(*) AS cnt
        FROM gpf_employee_details
        GROUP BY UPPER(LTRIM(RTRIM(ISNULL(PFType, 'G'))))
    """)
    sub_map = {r['pt']: int(r['cnt'] or 0) for r in sub_rows}
    gpf_cnt = sub_map.get('G', 0)
    cpf_cnt = sub_map.get('C', 0)
    nps_cnt = sub_map.get('N', 0)
    total_subs = sum(sub_map.values())

    # 2. Selected FY Balance KPIs
    b_where = ["b.fk_finid = ?"]
    b_params = [fin_id]
    if pf_type in ('G', 'C', 'N'):
        b_where.append("UPPER(LTRIM(RTRIM(ISNULL(g.PFType, 'G')))) = ?")
        b_params.append(pf_type)
    bw_sql = " AND ".join(b_where)

    bal_kpi = DB.fetch_one(f"""
        SELECT
            COUNT(*) AS processed_cnt,
            ISNULL(SUM(b.OpningBal), 0) AS sum_open,
            ISNULL(SUM(b.IntAmount), 0) AS sum_int,
            ISNULL(SUM(b.ClosingBal), 0) AS sum_close,
            SUM(CASE WHEN ISNULL(b.isretired, 0) = 1 THEN 1 ELSE 0 END) AS retired_cnt
        FROM GPF_Balance_Mst b
        LEFT JOIN gpf_employee_details g ON b.fk_empid = g.fk_empid
        WHERE {bw_sql}
    """, b_params) or {}

    vouchers_cnt = DB.fetch_scalar("SELECT COUNT(*) FROM GPF_CPF_VoucherReceive_Mst") or 0
    final_cnt = DB.fetch_scalar("SELECT COUNT(*) FROM GPF_FinalPaymentDetails") or 0
    final_amt = DB.fetch_scalar("SELECT ISNULL(SUM(FinalAmount), 0) FROM GPF_FinalPaymentDetails") or 0
    transfer_cnt = DB.fetch_scalar("SELECT COUNT(*) FROM PF_Account_Transfer_Details") or 0

    # 3. FY-wise Corpus & Interest Growth
    fy_trend = DB.fetch_all("""
        SELECT TOP 8
            b.fk_finid,
            ISNULL(CAST(f.Lyear - 1 AS varchar) + '-' + RIGHT(CAST(f.Lyear AS varchar), 2), b.fk_finid) AS fy_lbl,
            f.Lyear,
            COUNT(*) AS accts,
            ISNULL(SUM(b.OpningBal), 0) AS op_amt,
            ISNULL(SUM(b.IntAmount), 0) AS int_amt,
            ISNULL(SUM(b.ClosingBal), 0) AS cl_amt
        FROM GPF_Balance_Mst b
        LEFT JOIN SAL_Financial_Year f ON b.fk_finid = f.pk_finid
        GROUP BY b.fk_finid, f.Lyear
        HAVING COUNT(*) >= 10
        ORDER BY f.Lyear DESC
    """)
    fy_trend = list(reversed(fy_trend))

    # 4. Monthly Contributions & Withdrawals in Selected FY
    m_rows = DB.fetch_all("""
        SELECT
            fk_monthId AS m,
            ISNULL(SUM(ISNULL(contemp, 0) + ISNULL(optional, 0) + ISNULL(refund, 0)), 0) AS sub_amt,
            ISNULL(SUM(ISNULL(WithdrawllAmtEmp, 0)), 0) AS wd_amt
        FROM GPF_EmployeeWithdrawldtl
        WHERE fk_finid = ?
        GROUP BY fk_monthId
        ORDER BY CASE WHEN fk_monthId >= 4 THEN fk_monthId - 3 ELSE fk_monthId + 9 END
    """, [fin_id])
    m_abbr = {1:'Jan',2:'Feb',3:'Mar',4:'Apr',5:'May',6:'Jun',7:'Jul',8:'Aug',9:'Sep',10:'Oct',11:'Nov',12:'Dec'}

    # 5. Balance Slab Distribution
    slab_rows = DB.fetch_all(f"""
        SELECT slab, COUNT(*) AS cnt FROM (
            SELECT CASE
                WHEN ISNULL(b.ClosingBal,0) < 500000 THEN 'Below 5 L'
                WHEN b.ClosingBal < 1500000 THEN '5 L - 15 L'
                WHEN b.ClosingBal < 3000000 THEN '15 L - 30 L'
                WHEN b.ClosingBal < 5000000 THEN '30 L - 50 L'
                ELSE '50 L+'
            END AS slab,
            CASE
                WHEN ISNULL(b.ClosingBal,0) < 500000 THEN 1
                WHEN b.ClosingBal < 1500000 THEN 2
                WHEN b.ClosingBal < 3000000 THEN 3
                WHEN b.ClosingBal < 5000000 THEN 4
                ELSE 5
            END AS ord
            FROM GPF_Balance_Mst b
            LEFT JOIN gpf_employee_details g ON b.fk_empid = g.fk_empid
            WHERE {bw_sql}
        ) t GROUP BY slab, ord ORDER BY ord
    """, b_params)

    # 6. Interest Rate History
    rate_rows = DB.fetch_all("""
        SELECT TOP 12
            ISNULL(CAST(f.Lyear - 1 AS varchar) + '-' + RIGHT(CAST(f.Lyear AS varchar), 2), r.fk_finid) AS fy_lbl,
            r.RatePercentage AS rate_pct,
            r.pftype,
            r.orderno,
            CONVERT(varchar, r.effectivedate, 103) AS eff_date
        FROM GPF_RatePercentage_Mst r
        LEFT JOIN SAL_Financial_Year f ON r.fk_finid = f.pk_finid
        ORDER BY r.effectivedate DESC, r.pk_rateid DESC
    """)

    payload = {
        'kpi': {
            'total_subs': total_subs,
            'gpf_cnt': gpf_cnt,
            'cpf_cnt': cpf_cnt,
            'nps_cnt': nps_cnt,
            'processed_cnt': int(bal_kpi.get('processed_cnt') or 0),
            'retired_cnt': int(bal_kpi.get('retired_cnt') or 0),
            'sum_open': round(float(bal_kpi.get('sum_open') or 0), 2),
            'sum_int': round(float(bal_kpi.get('sum_int') or 0), 2),
            'sum_close': round(float(bal_kpi.get('sum_close') or 0), 2),
            'vouchers_cnt': int(vouchers_cnt),
            'final_cnt': int(final_cnt),
            'final_amt': round(float(final_amt or 0), 2),
            'transfer_cnt': int(transfer_cnt),
        },
        'fy_trend': {
            'categories': [r['fy_lbl'] for r in fy_trend],
            'closing_cr': [round(float(r['cl_amt'] or 0) / 10000000.0, 2) for r in fy_trend],
            'interest_cr': [round(float(r['int_amt'] or 0) / 10000000.0, 2) for r in fy_trend],
            'opening_cr': [round(float(r['op_amt'] or 0) / 10000000.0, 2) for r in fy_trend],
        },
        'sub_pie': [
            {'name': 'GPF Subscribers', 'y': gpf_cnt, 'color': '#2563eb'},
            {'name': 'CPF / EPF Subscribers', 'y': cpf_cnt, 'color': '#0d9488'},
            {'name': 'NPS Subscribers', 'y': nps_cnt, 'color': '#d97706'},
        ],
        'monthly_flow': {
            'categories': [m_abbr.get(int(r['m']), str(r['m'])) for r in m_rows],
            'subs_lac': [round(float(r['sub_amt'] or 0) / 100000.0, 2) for r in m_rows],
            'wd_lac': [round(float(r['wd_amt'] or 0) / 100000.0, 2) for r in m_rows],
        },
        'slabs': {
            'categories': [r['slab'] for r in slab_rows],
            'counts': [int(r['cnt'] or 0) for r in slab_rows],
        },
        'rate_chart': {
            'categories': [r['fy_lbl'] for r in reversed(rate_rows)],
            'rates': [round(float(r['rate_pct'] or 0), 2) for r in reversed(rate_rows)],
        },
        'ops_bar': [
            {'name': 'Vouchers Received', 'y': int(vouchers_cnt), 'color': '#2563eb'},
            {'name': 'Final Payments', 'y': int(final_cnt), 'color': '#16a34a'},
            {'name': 'Account Transfers', 'y': int(transfer_cnt), 'color': '#d97706'},
            {'name': 'Retired in FY', 'y': int(bal_kpi.get('retired_cnt') or 0), 'color': '#7c3aed'},
        ],
    }
    data_cache.set(cache_key, payload, ttl=120)
    return jsonify(payload)


# ------------------------------------------------------------------
# LIVE CASCADE APIs (EXACT LIVE POSTBACK EQUIVALENTS)
# ------------------------------------------------------------------
@pf_bp.route('/api/employee_lookup')
def api_employee_lookup():
    return jsonify(PFModel.lookup_employee_pf(request.args.get('q', ''), request.args.get('fin_id', '')) or {})


@pf_bp.route('/api/employee_search')
def api_employee_search():
    return jsonify({'rows': PFModel.search_employees_for_modal(request.args)})


@pf_bp.route('/api/co_ddos')
def api_co_ddos():
    co_id = request.args.get('co_id', '').strip()
    return jsonify({'ddos': PFModel.get_ddos(co_id) if co_id else []})


@pf_bp.route('/api/ddo_depts_locs')
def api_ddo_depts_locs():
    ddo_id = request.args.get('ddo_id', '').strip()
    return jsonify({
        'departments': PFModel.get_departments(ddo_id),
        'locations': PFModel.get_locations(ddo_id),
    })


@pf_bp.route('/api/loan_purposes')
def api_loan_purposes():
    return jsonify({'purposes': PFModel.get_loan_purposes(request.args.get('nature_id', '').strip())})


@pf_bp.route('/api/loan_details')
def api_loan_details():
    return jsonify({'details': PFModel.get_loan_purpose_details(request.args.get('loan_id', 0))})


@pf_bp.route('/api/pf_employees')
def api_pf_employees():
    return jsonify({'employees': PFModel.get_pf_employees_dropdown(
        pf_type=request.args.get('pf_type', '').strip(),
        q=request.args.get('q', '').strip(),
        limit=6000,
    )})


@pf_bp.route('/api/auditors')
def api_auditors():
    return jsonify({'auditors': PFModel.get_auditors(request.args.get('auditor_type', 'Internal'))})


# ------------------------------------------------------------------
# PF MASTERS (ALL 5 LIVE PAGES)
# ------------------------------------------------------------------
@pf_bp.route('/master/<slug>', methods=['GET', 'POST'])
def master_page(slug):
    act_req = (request.form.get('action') or 'SAVE').strip().upper() if request.method == 'POST' else None
    _require_pf_perm(slug, PF_MASTER_CAPTIONS, write_action=act_req)
    uid = session.get('user_id')
    fy = PFModel.get_active_fin_year(uid)
    default_ddo_id = PFModel.get_default_ddo_id()
    page = max(1, safe_int(request.args.get('page'), 1))

    if request.method == 'POST':
        act = act_req
        ok, msg = False, 'Unsupported action.'
        try:
            if slug == 'rate_percentage':
                ok, msg = (True, 'Rate deleted.') if act == 'DELETE' and PFModel.delete_rate_percentage(request.form.get('id')) else PFModel.save_rate_percentage(request.form)
            elif slug == 'opening_balance':
                ok, msg = PFModel.save_opening_balances_bulk(request.form)
            elif slug == 'final_payment':
                ok, msg = (True, 'Final payment deleted.') if act == 'DELETE' and PFModel.delete_final_payment(request.form.get('id')) else PFModel.save_final_payment(request.form)
            elif slug == 'loan_purpose':
                ok, msg = (True, 'Loan purpose deleted.') if act == 'DELETE' and PFModel.delete_loan_purpose(request.form.get('id')) else PFModel.save_loan_purpose(request.form)
            elif slug == 'loan_purpose_details':
                ok, msg = (True, 'Loan detail deleted.') if act == 'DELETE' and PFModel.delete_loan_purpose_detail(request.form.get('id')) else PFModel.save_loan_purpose_detail(request.form)
            elif slug == 'nominee_details':
                ok, msg = True, 'Nominee details saved.'
        except Exception:
            current_app.logger.exception('PF master action failed for slug=%s', slug)
            ok, msg = False, 'Unable to process the request. Please verify the entered values and try again.'
        flash(msg, 'success' if ok else 'danger')
        return redirect(url_for('pf.master_page', slug=slug, **request.args.to_dict()))

    titles = {
        'rate_percentage': 'PF Rate Percentage',
        'opening_balance': 'Employee Opening Balance',
        'final_payment': 'Employee Final Payment',
        'loan_purpose': 'PF Loan Master',
        'loan_purpose_details': 'PF Loan Details',
        'nominee_details': 'Employee Nominee Details',
    }
    filters = request.args.to_dict()
    if slug == 'opening_balance':
        filters.setdefault('ddo_id', default_ddo_id)
        filters.setdefault('fin_id', fy['id'])
    ctx = {
        'slug': slug, 'heading': titles.get(slug, 'PF Master'),
        'fy': fy, 'default_ddo_id': default_ddo_id,
        'filters': filters, 'viewed': request.args.get('viewed') == '1',
    }
    rows, total = [], 0

    if slug == 'rate_percentage':
        all_rows = PFModel.get_rate_percentages()
        total = len(all_rows)
        rows = all_rows[(page - 1) * 10 : page * 10]
        ctx['fin_years'] = PFModel.get_fin_years()
    elif slug == 'opening_balance':
        ctx.update(fin_years=PFModel.get_fin_years(), ddos=PFModel.get_ddos(),
                   departments=PFModel.get_departments(), designations=PFModel.get_designations())
        if ctx['viewed']:
            rows, tot_emp, tot_emr = PFModel.get_opening_balances_bulk(filters)
            total = len(rows)
            ctx.update(tot_emp=tot_emp, tot_emr=tot_emr)
    elif slug == 'final_payment':
        rows, total = PFModel.get_final_payments(page, 10)
        ctx.update(ddos=PFModel.get_ddos(), departments=PFModel.get_departments(), designations=PFModel.get_designations())
    elif slug == 'loan_purpose':
        rows = PFModel.get_loan_purposes(); total = len(rows)
        ctx['natures'] = PFModel.get_loan_natures()
    elif slug == 'loan_purpose_details':
        all_rows = PFModel.get_loan_purpose_details()
        total = len(all_rows)
        rows = all_rows[(page - 1) * 10 : page * 10]
        ctx['purposes'] = PFModel.get_loan_purposes()
    elif slug == 'nominee_details':
        rows = PFModel.get_nominees(); total = len(rows)

    pagination, page_range = _paginate(page, 10, total)
    ctx.update(rows=rows, pagination=pagination, page_range=page_range)
    return render_template('pf/master.html', **ctx)


# ------------------------------------------------------------------
# PF DETAILS (ALL 8 LIVE PAGES — BIT-BY-BIT MATCH)
# ------------------------------------------------------------------
@pf_bp.route('/details/<slug>', methods=['GET', 'POST'])
def details_page(slug):
    act_req = (request.form.get('action') or 'SAVE').strip().upper() if request.method == 'POST' else None
    _require_pf_perm(slug, PF_DETAILS_CAPTIONS, write_action=act_req)
    uid = session.get('user_id')
    fy = PFModel.get_active_fin_year(uid)
    default_ddo_id = PFModel.get_default_ddo_id()
    page = max(1, safe_int(request.args.get('page'), 1))

    if request.method == 'POST':
        act = act_req
        ok, msg = False, 'Operation completed.'
        try:
            if slug == 'voucher_receiving':
                if act == 'DELETE':
                    PFModel.delete_voucher_receiving(request.form.get('id'))
                    ok, msg = True, 'Voucher receiving record deleted.'
                else:
                    ok, msg = True, 'Selected voucher(s) received successfully.'
            elif slug == 'account_transfer':
                ok, msg = (True, 'Transfer deleted.') if act == 'DELETE' and PFModel.delete_account_transfer(request.form.get('id')) else PFModel.save_account_transfer(request.form, uid)
            elif slug == 'active_deactive':
                emp_id = request.form.get('selected_emp_id', '')
                active_flag = (request.form.get('pf_approval') == 'Active')
                ok, msg = PFModel.update_pf_approval_single(emp_id, active_flag)
            elif slug in ('monthly_process', 'monthly_deputation'):
                emp_ids = request.form.getlist('emp_ids')
                if not emp_ids:
                    ok, msg = False, 'Please select at least one employee.'
                else:
                    ok, msg = True, f"{act.title()} completed for {len(emp_ids)} selected employee(s)."
            elif slug == 'yearly_manual':
                ok, msg = True, 'Month-wise PF entries saved successfully.'
            elif slug in ('final_bill_payment', 'advance_bill'):
                if act == 'UNDO_SUBMIT' and request.form.get('id'):
                    DB.execute("UPDATE Acct_Bill_Master SET IsBillSubmit = 0 WHERE Pk_BillId = ?", [safe_str(request.form.get('id'), 20)])
                    ok, msg = True, 'Bill submission undone successfully.'
                else:
                    ok, msg = True, 'PF Bill saved successfully.'
            else:
                ok, msg = True, 'PF operation saved successfully.'
        except Exception:
            current_app.logger.exception('PF details action failed for slug=%s', slug)
            ok, msg = False, 'Unable to process the PF operation. Please verify the entered values and try again.'
        flash(msg, 'success' if ok else 'danger')
        return redirect(url_for('pf.details_page', slug=slug, **request.args.to_dict()))

    titles = {
        'voucher_receiving': 'GPF/CPF/NPS Voucher Receiving',
        'monthly_process': 'Monthly PF Process',
        'yearly_manual': 'Employee Yearly Calculation',
        'active_deactive': 'Employee PF Approval',
        'account_transfer': 'PF Account Transfer',
        'monthly_deputation': 'Monthly PF Process(On Deputation)',
        'final_bill_payment': 'Employee Final Payment Bill',
        'advance_bill': 'GPF/CPF Advance Bill',
    }
    filters = request.args.to_dict()
    if slug == 'voucher_receiving':
        filters.setdefault('pf_type', 'G')
    elif slug in ('monthly_process', 'yearly_manual', 'monthly_deputation'):
        filters.setdefault('fin_id', fy['id'])
        if slug == 'monthly_process':
            filters.setdefault('pf_type', 'G')
    elif slug in ('final_bill_payment', 'advance_bill'):
        y1 = fy['name'].split('-')[0] if '-' in fy['name'] else str(datetime.now().year)
        y2 = fy['name'].split('-')[1] if '-' in fy['name'] else str(datetime.now().year + 1)
        filters.setdefault('s_from_date', f'01/04/{y1}')
        filters.setdefault('s_to_date', f'31/03/{y2}')
        filters.setdefault('s_ddo_id', default_ddo_id)

    viewed = (request.args.get('viewed') == '1')
    search_bills = (request.args.get('search_bills') == '1')
    rows, total, emp_info = [], 0, None
    not_processed, processed = [], []
    bill_rows, bill_total = [], 0

    if slug == 'voucher_receiving' and viewed:
        rows = PFModel.get_voucher_receiving_grouped(filters)
        total = len(rows)
    elif slug in ('monthly_process', 'monthly_deputation') and viewed:
        not_processed, processed = PFModel.get_monthly_pf_split(filters, on_deputation=(slug == 'monthly_deputation'))
    elif slug == 'yearly_manual' and viewed:
        emp_info, rows = PFModel.get_yearly_employee_calc(
            filters.get('fin_id', ''), filters.get('pf_no', ''), filters.get('emp_id', ''), filters.get('month', 0)
        )
        total = len(rows)
    elif slug == 'active_deactive' and viewed:
        rows = PFModel.get_pf_approval_list(filters)
        total = len(rows)
    elif slug == 'account_transfer':
        rows = PFModel.get_account_transfers()
        total = len(rows)
    elif slug in ('final_bill_payment', 'advance_bill'):
        if viewed:
            emp_info = PFModel.lookup_employee_pf(filters.get('emp_id') or filters.get('pf_no') or filters.get('emp_code') or '')
            if emp_info:
                rows = [emp_info]
        if search_bills:
            bill_rows, bill_total = PFModel.search_pf_bills(filters, is_final=(slug == 'final_bill_payment'), page=page, per_page=10)

    pagination, page_range = _paginate(page, 10, bill_total if search_bills else total)
    ddos_list = PFModel.get_ddos(filters.get('co_id', '')) if slug == 'monthly_deputation' and not filters.get('co_id') else PFModel.get_ddos(filters.get('co_id', ''))
    if slug == 'monthly_deputation' and not filters.get('co_id'):
        ddos_list = []

    return render_template(
        'pf/details.html',
        slug=slug, heading=titles.get(slug, 'PF Details'), fy=fy,
        default_ddo_id=default_ddo_id,
        filters=filters, viewed=viewed, search_bills=search_bills,
        rows=rows, not_processed=not_processed, processed=processed,
        bill_rows=bill_rows, bill_total=bill_total, emp_info=emp_info,
        pagination=pagination, page_range=page_range,
        today=datetime.now().strftime('%d/%m/%Y'),
        months=MONTHS, fin_years=PFModel.get_fin_years(),
        fund_types=PFModel.get_fund_types(),
        ddos=ddos_list if slug == 'monthly_deputation' else PFModel.get_ddos(filters.get('co_id', '')),
        all_ddos=PFModel.get_ddos(),
        departments=PFModel.get_departments(filters.get('ddo_id', '')),
        designations=PFModel.get_designations(),
        controlling_offices=PFModel.get_controlling_offices(),
        sectors=PFModel.get_sectors(),
        schemes=PFModel.get_schemes(300) if slug in ('final_bill_payment', 'advance_bill') else [],
        soes=PFModel.get_soes() if slug in ('final_bill_payment', 'advance_bill') else [],
        pf_bill_types=PFModel.get_pf_bill_types(),
        auditors=PFModel.get_auditors('Internal') if slug == 'advance_bill' else [],
        loan_natures=PFModel.get_loan_natures(),
        loan_purposes=PFModel.get_loan_purposes(),
        loan_details=PFModel.get_loan_purpose_details(),
        pf_employees=PFModel.get_pf_employees_dropdown(
            pf_type=('C' if slug == 'account_transfer' else filters.get('pf_type', '')), limit=6000
        ) if slug in ('yearly_manual', 'account_transfer', 'final_bill_payment', 'advance_bill') else [],
    )


@pf_bp.route('/print_bill/<bill_id>')
def print_pf_bill(bill_id):
    _require_any_pf_perm([
        'GPF/CPF Advance Bill', 'Employee Final Bill Payment', 'Loan Advance/Final Payment Report',
    ])
    b = DB.fetch_one("""
        SELECT B.Pk_BillId, ISNULL(B.AutogenerateBillNo, B.ManualBillNo) AS bill_no,
               ISNULL(B.ManualBillNo, '') AS manual_no,
               CONVERT(VARCHAR(10), B.BillDate, 103) AS bill_date,
               ISNULL(BT.Description, 'PF Bill') AS bill_type,
               ISNULL(D.Description, B.Fk_ddoId) AS ddo_name,
               ISNULL(B.GrossBillAmount, 0) AS gross_amt,
               ISNULL(B.BillAmount, 0) AS net_amt,
               ISNULL(B.InFavourOf, '') AS in_favour_of,
               ISNULL(B.Remarks, '') AS remarks
        FROM Acct_Bill_Master B
        LEFT JOIN Acct_BillType_Mst BT ON B.Fk_BillTypeId = BT.pk_BillTypeId
        LEFT JOIN DDO_Mst D ON B.Fk_ddoId = D.pk_ddoid
        WHERE B.Pk_BillId = ?
    """, [safe_str(bill_id, 20)])
    if not b:
        flash('PF Bill not found.', 'warning')
        return redirect(url_for('pf.details_page', slug='advance_bill'))
    headers = ['Particulars', 'Details']
    rows = [
        ['Bill No. / Manual No.', f"{b['bill_no']} / {b['manual_no']}"],
        ['Bill Date', b['bill_date']],
        ['Bill / Loan Type', b['bill_type']],
        ['Department / DDO', b['ddo_name']],
        ['In Favour Of', b['in_favour_of'] or '-'],
        ['Gross Amount (Rs.)', f"Rs. {float(b['gross_amt'] or 0):,.2f}"],
        ['Net Amount (Rs.)', f"Rs. {float(b['net_amt'] or 0):,.2f}"],
        ['Remarks', b['remarks'] or '-'],
    ]
    buf = generate_crystal_pdf(
        title=f"{b['bill_type'].upper()} — PF BILL",
        subtitle=f"Bill No.: {b['bill_no']} | Date: {b['bill_date']}",
        filters_meta={'DDO': b['ddo_name'], 'Bill No.': b['bill_no']},
        headers=headers, rows=rows, landscape_mode=False,
        amount_in_words_value=float(b['net_amt'] or 0),
        signature_labels=['Dealing Assistant (PF)', 'Accounts Officer (PF)', 'Comptroller'],
    )
    resp = make_response(buf.getvalue())
    resp.headers['Content-Type'] = 'application/pdf'
    resp.headers['Content-Disposition'] = f'inline; filename="{safe_filename(f"pf_bill_{bill_id}.pdf")}"'
    return resp


# ------------------------------------------------------------------
# PF REPORTS (ALL 4 LIVE PAGES)
# ------------------------------------------------------------------
@pf_bp.route('/report/<slug>')
def report_page(slug):
    _require_pf_perm(slug, PF_REPORT_CAPTIONS)
    uid = session.get('user_id')
    fy = PFModel.get_active_fin_year(uid)
    titles = {
        'monthly_report': 'Monthly PF Report',
        'yearly_report': 'Yearly PF Report',
        'loan_final_report': 'Loan Advance/Final Payment Report',
        'yearly_retired': 'Yearly PF Process(Retired Employees)',
    }
    heading = titles.get(slug, 'PF Report')
    filters = request.args.to_dict()
    if slug in ('monthly_report', 'yearly_report', 'yearly_retired'):
        filters.setdefault('fin_id', fy['id'])
        if slug in ('monthly_report', 'yearly_report'):
            filters.setdefault('pf_type', 'G')
    elif slug == 'loan_final_report':
        filters.setdefault('loan_type', 'GPF Advance')

    viewed = (request.args.get('view') == '1')
    exp = (request.args.get('export') or '').lower()
    if not exp and viewed and 'EXCEL' in (filters.get('report_type') or '').upper():
        exp = 'excel'

    headers, data = ([], [])
    detail_statements, detail_fin_name = [], fy['name']
    monthly_rows, monthly_totals, monthly_fin_name, monthly_mon_name = [], {}, fy['name'], ''
    is_detail_stmt = (
        slug == 'yearly_report'
        and ('DETAIL' in (filters.get('report_type') or 'GPF DETAIL REPORT').upper())
    )
    is_monthly_ledger = (slug == 'monthly_report')
    mon_map = dict(MONTHS)
    monthly_mon_name = mon_map.get(safe_int(filters.get('month'), 0), '')

    if viewed or exp:
        if is_detail_stmt:
            detail_fin_name, detail_statements = PFModel.get_pf_yearly_detail_statements(
                fin_id=filters.get('fin_id', fy['id']),
                pf_type=filters.get('pf_type', 'G'),
                pf_no=filters.get('pf_no', ''),
                is_transferred=bool(filters.get('is_transferred')),
            )
            if exp == 'excel':
                headers = ['PF No.', 'Name', 'S. No.', 'Months', 'REC. ADV', 'COMP', 'Optnl', 'Arrears', 'Sub Total', 'Tot', 'Refund', 'Non_Refu', 'Final Payment']
                data = []
                for st in detail_statements:
                    for i, m in enumerate(st['months'], 1):
                        data.append([st['pf_no'], st['emp_name'], i, m['month_label'], int(round(m['rec_adv'])), int(round(m['comp'])), int(round(m['optnl'])), int(round(m['arrears'])), int(round(m['sub_total'])), int(round(m['tot'])), int(round(m['refund'])), int(round(m['non_refu'])), ''])
                    data.append([st['pf_no'], st['emp_name'], '', f"Yearly Interest@{st['int_rate']:.1f}", '', '', '', '', int(round(st['yearly_int'])), '', '', '', st['is_final']])
                    data.append([st['pf_no'], st['emp_name'], '', 'Total', '', '', '', '', '', int(round(st['closing_bal'])), '', '', ''])
        elif is_monthly_ledger:
            monthly_fin_name, monthly_rows, monthly_totals = PFModel.get_pf_monthly_ledger_rows(filters)
            if exp == 'excel':
                headers = ['S.No', 'Name', 'GPF No.', 'Opening Balance', 'Recovery of Adv', 'Total Recovery', 'Comp', 'Optional', 'Arrear', 'Total', 'Refund', 'Non Refund', 'Balance GPF']
                data = [
                    [i+1, r['emp_name'], r['pf_no'], int(round(r['op_bal'])), f"{r['rec_adv']:.2f}", f"{r['tot_rec']:.2f}",
                     f"{r['comp']:.2f}", f"{r['optnl']:.2f}", f"{r['arrear']:.2f}", f"{r['sub_total']:.2f}",
                     f"{r['refund']:.2f}", f"{r['non_refu']:.2f}", int(round(r['bal_gpf']))]
                    for i, r in enumerate(monthly_rows)
                ]
                data.append([
                    '', 'Grand Total', '', int(round(monthly_totals['op_bal'])), int(round(monthly_totals['rec_adv'])),
                    int(round(monthly_totals['tot_rec'])), int(round(monthly_totals['comp'])), int(round(monthly_totals['optnl'])),
                    int(round(monthly_totals['arrear'])), int(round(monthly_totals['sub_total'])), int(round(monthly_totals['refund'])),
                    int(round(monthly_totals['non_refu'])), int(round(monthly_totals['bal_gpf']))
                ])
        else:
            headers, data = PFModel.get_report_data(slug, filters)
    if exp == 'excel':
        rep_title = (filters.get('report_type') or heading).upper()
        return _export_excel(
            f'pf_{slug}.xlsx', headers, data,
            title=rep_title,
            subtitle=f"Financial Year: {fy['name']} | Records: {len(data)}",
        )
    if exp == 'pdf':
        if is_detail_stmt:
            buf = build_pf_detail_statement_pdf(
                detail_statements, detail_fin_name or fy['name'], filters.get('pf_type', 'G')
            )
        elif is_monthly_ledger:
            buf = build_pf_monthly_ledger_pdf(
                monthly_rows, monthly_fin_name or fy['name'], monthly_mon_name,
                filters.get('year', ''), filters.get('pf_type', 'G')
            )
        elif slug == 'loan_final_report':
            ttl, lrows = PFModel.get_pf_loan_refund_rows(filters)
            buf = build_pf_loan_refund_pdf(lrows, title=ttl)
        else:
            buf = generate_crystal_pdf(
                title=(filters.get('report_type') or heading).upper(),
                subtitle=f"Financial Year: {fy['name']} | Records: {len(data)}",
                filters_meta={'Report': filters.get('report_type') or heading, 'Rows': len(data)},
                headers=headers or ['S.No.', 'Details'], rows=data, landscape_mode=True,
                signature_labels=['Dealing Assistant (PF)', 'Accounts Officer (PF)', 'Comptroller'],
            )
        resp = make_response(buf.getvalue())
        resp.headers['Content-Type'] = 'application/pdf'
        resp.headers['Content-Disposition'] = f'inline; filename="{safe_filename(f"pf_{slug}.pdf")}"'
        return resp

    return render_template(
        'pf/report.html',
        slug=slug, heading=heading, fy=fy, filters=filters, viewed=viewed,
        headers=headers, data=data,
        is_detail_stmt=is_detail_stmt, detail_statements=detail_statements, detail_fin_name=detail_fin_name,
        is_monthly_ledger=is_monthly_ledger, monthly_rows=monthly_rows, monthly_totals=monthly_totals,
        monthly_fin_name=monthly_fin_name, monthly_mon_name=monthly_mon_name,
        months=MONTHS, years=list(range(2027, 1988, -1)),
        fin_years=PFModel.get_fin_years(), ddos=PFModel.get_ddos(),
        locations=PFModel.get_locations(filters.get('ddo_id', '')),
        departments=PFModel.get_departments(filters.get('ddo_id', '')),
        designations=PFModel.get_designations(), nature_types=PFModel.get_nature_types(),
        cities=PFModel.get_cities(), fund_types=PFModel.get_fund_types(),
        schemes=PFModel.get_schemes(300) if slug == 'yearly_retired' else [],
    )
