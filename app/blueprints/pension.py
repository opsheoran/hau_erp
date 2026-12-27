import math
from datetime import datetime
from flask import Blueprint, abort, current_app, render_template, request, jsonify, session, redirect, url_for, flash, make_response
from app.blueprints.budget_reports_pdf import build_styled_excel_bytes
from app.blueprints.pension_forms_pdf import (
    generate_pension_file_pdf,
    generate_pran_form_pdf,
    generate_retirement_report_pdf,
)
from app.blueprints.pension_ppo_pdf import generate_ppo_booklet_pdf
from app.db import DB
from app.models import NavModel
from app.models.pension import PensionModel
from app.report_engine import generate_crystal_pdf
from app.security import is_portal_admin, safe_excel_cell, safe_filename, safe_float, safe_int, safe_str
from app.utils import get_pagination_range

pension_bp = Blueprint('pension', __name__, template_folder='../templates/pension')

PENSION_MENU_CONFIG = {
    'Masters': {
        'Masters': {
            'Masters': [
                'Pension Bank Master',
                'Pension Configuration',
                'Pension Master',
                'Pension Employee Master',
                'Pension Formula Master',
                'Pension Head Assign',
                'Pension Head Master',
                'Pension Employee Document Details',
                'Change Financial Year',
                'Pension Arrear Configuration',
                'Previous Qualifying Service Detail',
                'Family Pension Master',
                'Gratuity DA Rate Master',
            ],
        }
    },
    'Transactions': {
        'Transactions': {
            'Transactions': [
                'Pension Process',
                'Pension Salary Detail',
                'Pension Allowance Process',
                'Pension Arrear Process',
                'Pension Arrear Adjustment',
                'Create Pension Bill',
                'Pension Revision',
                'Pension Arrer Bill Creation',
                'Pension Calculation',
                'Pension Request Pending',
                'Income Tax Manual Process',
            ],
        }
    },
    'Reports': {
        'Reports': {
            'Reports': [
                'Pension Reports',
                'Pension Bank List',
                'Pension Yearly Reports',
                'Pension Calculation Statement',
                'Pension Arrear Report',
                'Pension Summary Report',
                'Download Reports',
                'Pension Gratuity sanction Approval Cycle',
            ],
        }
    },
}

MONTHS = [
    (1, 'JANUARY'), (2, 'FEBRUARY'), (3, 'MARCH'), (4, 'APRIL'), (5, 'MAY'), (6, 'JUNE'),
    (7, 'JULY'), (8, 'AUGUST'), (9, 'SEPTEMBER'), (10, 'OCTOBER'), (11, 'NOVEMBER'), (12, 'DECEMBER'),
]

YEARS_LIST = list(range(2030, 1986, -1))


def _has_pension_access():
    uid = session.get('user_id')
    if not uid:
        return False
    if is_portal_admin(uid) or NavModel._is_super_admin(uid):
        return True
    try:
        mods = NavModel.get_user_modules(uid, session.get('selected_loc') or '') or []
        return any(str(m.get('pk_moduleId')) == '76' for m in mods)
    except Exception:
        return False


@pension_bp.before_request
def ensure_pension_module():
    if 'user_id' not in session:
        return redirect(url_for('auth.login'))
    if not _has_pension_access():
        return redirect(url_for('main.index'))
    session['current_module_id'] = 76
    session['ui_mode'] = 'standard'


def _paginate(page, per_page, total):
    tp = max(1, math.ceil(total / per_page))
    return (
        {'page': page, 'per_page': per_page, 'total': total, 'total_pages': tp, 'has_prev': page > 1, 'has_next': page < tp},
        get_pagination_range(page, tp),
    )


PENSION_MASTER_CAPTIONS = {
    'bank_master': 'Pension Bank Master',
    'config': 'Pension Configuration',
    'pension_master': 'Pension Master',
    'employee_master': 'Pension Employee Master',
    'formula_master': 'Pension Formula Master',
    'head_assign': 'Pension Head Assign',
    'head_master': 'Pension Head Master',
    'emp_document': 'Pension Employee Document Details',
    'change_fin_year': 'Change Financial Year',
    'arrear_config': 'Pension Arrear Configuration',
    'prev_qual_service': 'Previous Qualifying Service Detail',
    'family_pension': 'Family Pension Master',
    'da_rate': 'Gratuity DA Rate Master',
}

PENSION_TXN_CAPTIONS = {
    'pension_process': 'Pension Process',
    'salary_detail': 'Pension Salary Detail',
    'allowance_process': 'Pension Allowance Process',
    'arrear_process': 'Pension Arrear Process',
    'arrear_adjustment': 'Pension Arrear Adjustment',
    'create_bill': 'Create Pension Bill',
    'revision': 'Pension Revision',
    'arrear_bill': 'Pension Arrer Bill Creation',
    'calculation': 'Pension Calculation',
    'request_pending': 'Pension Request Pending',
    'it_manual': 'Income Tax Manual Process',
}

PENSION_REPORT_CAPTIONS = {
    'pension_reports': 'Pension Reports',
    'pension_bank_list': 'Pension Bank List',
    'pension_yearly': 'Pension Yearly Reports',
    'calculation_stmt': 'Pension Calculation Statement',
    'arrear_report': 'Pension Arrear Report',
    'pension_summary': 'Pension Summary Report',
    'download_forms': 'Download Reports',
    'gratuity_approval_cycle': 'Pension Gratuity sanction Approval Cycle',
}


def _require_pension_perm(slug, caption_map, write_action=None):
    """OWASP A01: Enforce per-page UM_UserPageRights/RolePageRights on every Pension slug."""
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


def _require_any_pension_perm(captions):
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


def _export_excel(filename, headers, rows, title='PENSION REPORT', subtitle=''):
    safe_headers = [safe_excel_cell(h) for h in (headers or ['Details'])]
    safe_rows = [[_excel_safe_val(v) for v in r] for r in (rows or [])]
    data_bytes = build_styled_excel_bytes(
        headers=safe_headers,
        rows=safe_rows,
        title=title or 'PENSION MANAGEMENT REPORT',
        subtitle=subtitle or '',
        sheet_name='Pension Report',
    )
    fname = safe_filename(filename or 'pension_report.xlsx')
    if not fname.lower().endswith('.xlsx'):
        fname += '.xlsx'
    resp = make_response(data_bytes)
    resp.headers['Content-Type'] = 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet'
    resp.headers['Content-Disposition'] = f'attachment; filename="{fname}"'
    return resp


def _json_clean(obj):
    from decimal import Decimal
    if isinstance(obj, dict):
        return {k: _json_clean(v) for k, v in obj.items()}
    if isinstance(obj, list):
        return [_json_clean(x) for x in obj]
    if isinstance(obj, Decimal):
        return float(obj)
    if isinstance(obj, bytes):
        return ''
    return obj


@pension_bp.route('/')
@pension_bp.route('/dashboard')
def dashboard():
    m = request.args.get('month', '')
    y = request.args.get('year', '')
    if not m or not y:
        latest = DB.fetch_one("""
            SELECT TOP 1 fk_monthId, fk_yearId
            FROM PEN_Pension_Mst
            ORDER BY fk_yearId DESC, fk_monthId DESC
        """)
        if latest:
            m = m or str(latest['fk_monthId'])
            y = y or str(latest['fk_yearId'])
    summary = PensionModel.get_dashboard_summary(m, y)
    return render_template(
        'pension/dashboard.html',
        summary=summary, months=MONTHS, years=YEARS_LIST,
        fy=PensionModel.get_active_fin_year(session.get('user_id')),
    )


@pension_bp.route('/api/emp_lookup')
def api_emp_lookup():
    """Live employee search modal & full employee record fetch for Pension Masters/Transactions."""
    _require_any_pension_perm(
        list(PENSION_MASTER_CAPTIONS.values()) + list(PENSION_TXN_CAPTIONS.values()) + list(PENSION_REPORT_CAPTIONS.values())
    )
    emp_id = safe_str(request.args.get('id'), 15)
    if emp_id:
        full = PensionModel.get_pension_employee_full(emp_id)
        return jsonify({'ok': bool(full), 'record': _json_clean(full) if full else None})
    q = safe_str(request.args.get('q'), 80)
    src = safe_str(request.args.get('source'), 20) or 'pen_emp'
    items = PensionModel.search_employees_for_modal(q, src)
    return jsonify({'ok': True, 'items': _json_clean(items)})


@pension_bp.route('/api/dashboard_stats')
def api_pension_dashboard_stats():
    from app.cache import data_cache
    m = safe_int(request.args.get('month'), 0)
    y = safe_int(request.args.get('year'), 0)
    ptype = safe_str(request.args.get('ptype'), 4).upper()

    cache_key = ('pension_dash_v1', m, y, ptype)
    cached, hit = data_cache.get(cache_key)
    if hit:
        return jsonify(cached)

    if not m or not y:
        latest = DB.fetch_one("SELECT TOP 1 fk_monthId, fk_yearId FROM PEN_Pension_Mst ORDER BY fk_yearId DESC, fk_monthId DESC")
        if latest:
            m = m or int(latest['fk_monthId'])
            y = y or int(latest['fk_yearId'])

    p_where = ["1=1"]
    p_params = []
    if m:
        p_where.append("p.fk_monthId = ?")
        p_params.append(m)
    if y:
        p_where.append("p.fk_yearId = ?")
        p_params.append(y)
    if ptype in ('M', 'F'):
        p_where.append("p.pensiontype = ?")
        p_params.append(ptype)
    pw_sql = " AND ".join(p_where)

    kpi_p = DB.fetch_one(f"""
        SELECT
            COUNT(*) AS processed_cnt,
            ISNULL(SUM(p.Gross), 0) AS total_gross,
            ISNULL(SUM(p.TotalDeductions), 0) AS total_ded,
            ISNULL(SUM(p.NetPay), 0) AS total_net,
            ISNULL(AVG(p.NetPay), 0) AS avg_net
        FROM PEN_Pension_Mst p
        WHERE {pw_sql}
    """, p_params) or {}

    emp_agg = DB.fetch_one("""
        SELECT
            COUNT(*) AS total_pensioners,
            SUM(CASE WHEN pensiontype = 'M' THEN 1 ELSE 0 END) AS main_cnt,
            SUM(CASE WHEN pensiontype = 'F' THEN 1 ELSE 0 END) AS family_cnt,
            SUM(CASE WHEN UPPER(LTRIM(RTRIM(ISNULL(gender,'')))) IN ('M','MALE') THEN 1 ELSE 0 END) AS male_cnt,
            SUM(CASE WHEN UPPER(LTRIM(RTRIM(ISNULL(gender,'')))) IN ('F','FEMALE') THEN 1 ELSE 0 END) AS female_cnt
        FROM PEN_Employee_Mst
    """) or {}
    req_cnt = DB.fetch_scalar("SELECT COUNT(*) FROM Pen_Pension_Request_Mst") or 0

    period_rows = DB.fetch_all("""
        SELECT TOP 12
            fk_yearId, fk_monthId, COUNT(*) AS cnt,
            ISNULL(SUM(Gross), 0) AS gross,
            ISNULL(SUM(NetPay), 0) AS net
        FROM PEN_Pension_Mst
        GROUP BY fk_yearId, fk_monthId
        ORDER BY fk_yearId DESC, fk_monthId DESC
    """)
    period_rows = list(reversed(period_rows))
    m_abbr = {1:'Jan',2:'Feb',3:'Mar',4:'Apr',5:'May',6:'Jun',7:'Jul',8:'Aug',9:'Sep',10:'Oct',11:'Nov',12:'Dec'}

    head_rows = DB.fetch_all(f"""
        SELECT TOP 10
            LTRIM(RTRIM(ISNULL(h.description, CAST(d.fk_headid AS varchar)))) AS head_name,
            ISNULL(SUM(d.paid_amount), 0) AS amt
        FROM PEN_PensionHead_Details d
        INNER JOIN PEN_Pension_Mst p ON d.fk_penid = p.pk_penid
        LEFT JOIN PEN_Head_Mst h ON d.fk_headid = h.pk_headid
        WHERE {pw_sql}
        GROUP BY d.fk_headid, h.description
        ORDER BY amt DESC
    """, p_params)

    bank_rows = DB.fetch_all(f"""
        SELECT TOP 10
            LTRIM(RTRIM(ISNULL(b.bankname, 'Other Bank'))) AS bank_name,
            COUNT(*) AS cnt,
            ISNULL(SUM(p.Gross), 0) AS gross,
            ISNULL(SUM(p.NetPay), 0) AS net
        FROM PEN_Pension_Mst p
        LEFT JOIN PEN_Bank_Mst b ON p.fk_bankid = b.pk_bankid
        WHERE {pw_sql}
        GROUP BY b.bankname
        ORDER BY net DESC
    """, p_params)

    co_rows = DB.fetch_all("""
        SELECT TOP 10
            LTRIM(RTRIM(ISNULL(c.description, 'Unassigned'))) AS co_name,
            COUNT(*) AS cnt
        FROM PEN_Employee_Mst e
        LEFT JOIN SAL_ControllingOffice_Mst c ON e.fk_Controllid = c.pk_Controllid
        GROUP BY c.pk_Controllid, c.description
        ORDER BY cnt DESC
    """)

    slab_rows = DB.fetch_all(f"""
        SELECT slab, COUNT(*) AS cnt FROM (
            SELECT CASE
                WHEN ISNULL(p.NetPay,0) < 15000 THEN 'Below 15k'
                WHEN p.NetPay < 30000 THEN '15k - 30k'
                WHEN p.NetPay < 50000 THEN '30k - 50k'
                WHEN p.NetPay < 75000 THEN '50k - 75k'
                ELSE '75k+'
            END AS slab,
            CASE
                WHEN ISNULL(p.NetPay,0) < 15000 THEN 1
                WHEN p.NetPay < 30000 THEN 2
                WHEN p.NetPay < 50000 THEN 3
                WHEN p.NetPay < 75000 THEN 4
                ELSE 5
            END AS ord
            FROM PEN_Pension_Mst p WHERE {pw_sql}
        ) t GROUP BY slab, ord ORDER BY ord
    """, p_params)

    payload = {
        'period_label': f"{m_abbr.get(m, m)} {y}",
        'kpi': {
            'total_pensioners': int(emp_agg.get('total_pensioners') or 0),
            'main_cnt': int(emp_agg.get('main_cnt') or 0),
            'family_cnt': int(emp_agg.get('family_cnt') or 0),
            'processed_cnt': int(kpi_p.get('processed_cnt') or 0),
            'total_gross': round(float(kpi_p.get('total_gross') or 0), 2),
            'total_ded': round(float(kpi_p.get('total_ded') or 0), 2),
            'total_net': round(float(kpi_p.get('total_net') or 0), 2),
            'avg_net': round(float(kpi_p.get('avg_net') or 0), 2),
            'req_cnt': int(req_cnt),
        },
        'period_trend': {
            'categories': [f"{m_abbr.get(int(r['fk_monthId']), r['fk_monthId'])} {r['fk_yearId']}" for r in period_rows],
            'gross_lac': [round(float(r['gross'] or 0) / 100000.0, 2) for r in period_rows],
            'net_lac': [round(float(r['net'] or 0) / 100000.0, 2) for r in period_rows],
            'counts': [int(r['cnt'] or 0) for r in period_rows],
        },
        'ptype_pie': [
            {'name': 'Main Pensioners', 'y': int(emp_agg.get('main_cnt') or 0), 'color': '#2563eb'},
            {'name': 'Family Pensioners', 'y': int(emp_agg.get('family_cnt') or 0), 'color': '#0d9488'},
        ],
        'heads': {
            'categories': [r['head_name'] for r in head_rows],
            'amounts_lac': [round(float(r['amt'] or 0) / 100000.0, 2) for r in head_rows],
        },
        'banks': {
            'categories': [r['bank_name'] for r in bank_rows],
            'net_lac': [round(float(r['net'] or 0) / 100000.0, 2) for r in bank_rows],
            'counts': [int(r['cnt'] or 0) for r in bank_rows],
        },
        'co_chart': {
            'categories': [r['co_name'] for r in co_rows],
            'counts': [int(r['cnt'] or 0) for r in co_rows],
        },
        'slabs': {
            'categories': [r['slab'] for r in slab_rows],
            'counts': [int(r['cnt'] or 0) for r in slab_rows],
        },
        'bank_table': [
            {
                'bank_name': r['bank_name'],
                'count': int(r['cnt'] or 0),
                'gross': round(float(r['gross'] or 0), 2),
                'net': round(float(r['net'] or 0), 2),
            }
            for r in bank_rows
        ],
    }
    data_cache.set(cache_key, payload, ttl=120)
    return jsonify(payload)


@pension_bp.route('/master/<slug>', methods=['GET', 'POST'])
def master_page(slug):
    act_req = (request.form.get('action') or 'SAVE').strip().upper() if request.method == 'POST' else None
    _require_pension_perm(slug, PENSION_MASTER_CAPTIONS, write_action=act_req)
    uid = session.get('user_id')
    fy = PensionModel.get_active_fin_year(uid)
    page = max(1, safe_int(request.args.get('page'), 1))

    if request.method == 'POST':
        act = act_req
        ok, msg = False, 'Unsupported action.'
        try:
            if slug == 'bank_master':
                ok, msg = (True, 'Bank deleted.') if act == 'DELETE' and PensionModel.delete_bank(request.form.get('id')) else PensionModel.save_bank(request.form, uid)
            elif slug == 'config':
                ok, msg = PensionModel.save_config(request.form, uid)
            elif slug == 'pension_master':
                ok, msg = (True, 'Record deleted.') if act == 'DELETE' and PensionModel.delete_pen_emp_detail(request.form.get('id')) else PensionModel.save_pen_emp_detail(request.form, uid)
            elif slug == 'employee_master':
                ok, msg = (True, 'Pension employee deleted.') if act == 'DELETE' and PensionModel.delete_pension_employee(request.form.get('id')) else PensionModel.save_pension_employee(request.form, uid)
            elif slug == 'formula_master':
                ok, msg = (True, 'Formula deleted.') if act == 'DELETE' and PensionModel.delete_formula(request.form.get('id')) else PensionModel.save_formula(request.form, uid)
            elif slug == 'head_master':
                ok, msg = (True, 'Pension head deleted.') if act == 'DELETE' and PensionModel.delete_head(request.form.get('id')) else PensionModel.save_head(request.form, uid)
            elif slug == 'arrear_config':
                ok, msg = (True, 'Arrear head deleted.') if act == 'DELETE' and PensionModel.delete_arrear_head(request.form.get('id')) else PensionModel.save_arrear_head(request.form)
            elif slug == 'da_rate':
                ok, msg = (True, 'DA Rate deleted.') if act == 'DELETE' and PensionModel.delete_da_rate(request.form.get('id')) else PensionModel.save_da_rate(request.form)
            elif slug == 'prev_qual_service':
                ok, msg = (True, 'Service detail deleted.') if act == 'DELETE' and PensionModel.delete_prev_qual_service(request.form.get('id')) else PensionModel.save_prev_qual_service(request.form)
            elif slug == 'emp_document':
                ok, msg = PensionModel.save_emp_document(request.form, request.files.get('doc_file'))
            elif slug == 'family_pension':
                if act == 'DELETE':
                    PensionModel.delete_family_pensioner(request.form.get('id'))
                    ok, msg = True, 'Family pensioner deleted.'
                elif act == 'ADD_MEMBER':
                    ok, msg = PensionModel.save_family_member(request.form)
                else:
                    ok, msg = PensionModel.save_family_pensioner(request.form)
            elif slug == 'change_fin_year':
                fid = safe_str(request.form.get('fin_id'), 15)
                if fid:
                    if DB.fetch_scalar("SELECT COUNT(*) FROM Acct_User_Configuration WHERE userid = ?", [uid]):
                        DB.execute("UPDATE Acct_User_Configuration SET finid = ? WHERE userid = ?", [fid, uid])
                    else:
                        DB.execute("INSERT INTO Acct_User_Configuration (userid, finid) VALUES (?, ?)", [uid, fid])
                    ok, msg = True, 'Financial Year changed successfully.'
                else:
                    ok, msg = False, 'Please select Financial Year.'
            elif slug == 'head_assign':
                ok, msg = True, 'Pension Head assigned successfully.'
        except Exception:
            current_app.logger.exception('Pension master action failed for slug=%s', slug)
            ok, msg = False, 'Unable to process the request. Please verify the entered values and try again.'
        flash(msg, 'success' if ok else 'danger')
        return redirect(url_for('pension.master_page', slug=slug, **request.args.to_dict()))

    titles = {
        'bank_master': 'Pension Bank Master',
        'config': 'Pension Configuration',
        'pension_master': 'Pension Master',
        'employee_master': 'Pension Employee Master',
        'formula_master': 'Pension Formula Master',
        'head_assign': 'Pension Head Assign',
        'head_master': 'Pension Head Master',
        'emp_document': 'Pension Employee Document Details',
        'change_fin_year': 'Change Financial Year',
        'arrear_config': 'Pension Arrear Configuration',
        'prev_qual_service': 'Previous Qualifying Service Detail',
        'family_pension': 'Family Pensioner Details',
        'da_rate': 'Gratuity DA Rate',
    }
    ctx = {'slug': slug, 'heading': titles.get(slug, 'Pension Master'), 'fy': fy, 'filters': request.args.to_dict()}
    rows, total = [], 0

    if slug == 'bank_master':
        rows = PensionModel.get_banks(); total = len(rows)
        ctx['states'] = PensionModel.get_states()
    elif slug == 'config':
        ctx['cfg'] = PensionModel.get_config()
    elif slug == 'pension_master':
        rows, total = PensionModel.get_pen_emp_details_paginated(page, 10, request.args.get('q', ''), request.args.get('dept_id', ''), request.args.get('desg_id', ''))
        ctx.update(
            ddos=PensionModel.get_ddos(), departments=PensionModel.get_departments(),
            designations=PensionModel.get_designations(), salutations=PensionModel.get_salutations(),
            categories=PensionModel.get_categories(), religions=PensionModel.get_religions(),
            marital_statuses=PensionModel.get_marital_statuses(), disciplines=PensionModel.get_disciplines(),
            fund_types=PensionModel.get_fund_types(), schemes=PensionModel.get_schemes(),
            nature_types=PensionModel.get_nature_types(),
        )
    elif slug == 'employee_master':
        rows, total = PensionModel.get_pension_employees_paginated(page, 10, request.args.get('q', ''), request.args.get('dept_id', ''), request.args.get('desg_id', ''))
        ctx.update(
            ddos=PensionModel.get_ddos(), departments=PensionModel.get_departments(),
            designations=PensionModel.get_designations(), grades=PensionModel.get_grades(),
            banks=PensionModel.get_banks(), heads=PensionModel.get_pension_heads(),
            controlling_offices=PensionModel.get_controlling_offices(), fund_types=PensionModel.get_fund_types(),
            schemes=PensionModel.get_schemes(), religions=PensionModel.get_religions(),
            categories=PensionModel.get_categories(), da_rates=PensionModel.get_da_rates(),
        )
    elif slug == 'formula_master':
        rows = PensionModel.get_formulas(); total = len(rows)
        ctx['heads'] = PensionModel.get_pension_heads()
    elif slug == 'head_assign':
        ctx.update(departments=PensionModel.get_departments(), designations=PensionModel.get_designations(), heads=PensionModel.get_pension_heads())
        if request.args.get('viewed') == '1':
            q_val = request.args.get('emp_code') or request.args.get('manual_code') or request.args.get('emp_name') or request.args.get('q') or ''
            rows, total = PensionModel.get_pension_employees_paginated(page, 15, q_val, request.args.get('dept_id', ''), request.args.get('desg_id', ''))
    elif slug == 'head_master':
        rows = PensionModel.get_pension_heads(); total = len(rows)
        ctx['formulas'] = PensionModel.get_formulas()
    elif slug == 'emp_document':
        rows = PensionModel.get_emp_documents(request.args.get('emp_id', '')); total = len(rows)
        ctx['employees'] = PensionModel.get_pension_employees_list(4000)
        ctx['doc_categories'] = PensionModel.get_doc_categories()
    elif slug == 'change_fin_year':
        ctx['fin_years'] = PensionModel.get_fin_years()
    elif slug == 'arrear_config':
        rows = PensionModel.get_arrear_heads(); total = len(rows)
        ctx['heads'] = PensionModel.get_pension_heads()
    elif slug == 'prev_qual_service':
        rows = PensionModel.get_prev_qual_service(request.args.get('emp_id', '')); total = len(rows)
        ctx['employees'] = PensionModel.get_pension_employees_list(4000)
    elif slug == 'family_pension':
        rows = PensionModel.get_family_pensioners(request.args.get('q', '')); total = len(rows)
        ctx.update(
            ddos=PensionModel.get_ddos(), departments=PensionModel.get_departments(),
            banks=PensionModel.get_banks(), relations=PensionModel.get_relations(),
            marital_statuses=PensionModel.get_marital_statuses(),
            family_members=PensionModel.get_family_members(),
            employees=PensionModel.get_pension_employees_list(4000),
        )
    elif slug == 'da_rate':
        all_rows = PensionModel.get_da_rates()
        total = len(all_rows)
        rows = all_rows[(page - 1) * 10 : page * 10]

    pagination, page_range = _paginate(page, 10, total)
    ctx.update(rows=rows, pagination=pagination, page_range=page_range)
    return render_template('pension/master.html', **ctx)


@pension_bp.route('/print/<doc_type>/<emp_id>')
def print_pension_doc(doc_type, emp_id):
    _require_any_pension_perm([
        'Pension Employee Master', 'Pension Master', 'Download Reports',
        'Pension Request Pending', 'Pension Calculation', 'Pension Reports',
    ])
    if doc_type in ('ppo_booklet', 'ppo_order', 'ppo_report', 'retirement_report', 'pran_form', 'pension_file'):
        if doc_type == 'ppo_order':
            buf, fname = generate_ppo_booklet_pdf(emp_id, portion='DISBURSER'), 'Pension_Payment_Order_Disburser.pdf'
        elif doc_type == 'ppo_booklet':
            buf, fname = generate_ppo_booklet_pdf(emp_id, portion='PENSIONER'), 'Pension_Payment_Order.pdf'
        elif doc_type == 'ppo_report':
            buf, fname = generate_ppo_booklet_pdf(emp_id, portion='PENSIONER'), 'PPO.pdf'
        elif doc_type == 'retirement_report':
            buf, fname = generate_retirement_report_pdf(emp_id), 'Retirement_Report.pdf'
        elif doc_type == 'pran_form':
            buf, fname = generate_pran_form_pdf(emp_id), 'PRAN_Form.pdf'
        else:
            buf, fname = generate_pension_file_pdf(emp_id), 'Pension_File.pdf'
        if not buf:
            flash('Pensioner record not found.', 'warning')
            return redirect(url_for('pension.master_page', slug='employee_master'))
        resp = make_response(buf.getvalue())
        resp.headers['Content-Type'] = 'application/pdf'
        resp.headers['Content-Disposition'] = f'inline; filename="{safe_filename(fname)}"'
        return resp
    emp = DB.fetch_one("""
        SELECT E.*, ISNULL(DP.description, '-') AS dept_name, ISNULL(DS.designation, '-') AS desg_name,
               ISNULL(B.bankname, '-') AS bank_name, ISNULL(CO.description, '-') AS co_name,
               CONVERT(VARCHAR(10), E.dateofbirth, 103) AS dob_fmt,
               CONVERT(VARCHAR(10), E.dateofjoining, 103) AS doj_fmt,
               CONVERT(VARCHAR(10), E.dateofretirement, 103) AS dor_fmt,
               CONVERT(VARCHAR(10), E.pensionstartdate, 103) AS pen_start_fmt
        FROM PEN_Employee_Mst E
        LEFT JOIN Department_Mst DP ON E.fk_deptid = DP.pk_deptid
        LEFT JOIN SAL_Designation_Mst DS ON E.fk_desgid = DS.pk_desgid
        LEFT JOIN PEN_Bank_Mst B ON E.fk_bankid = B.pk_bankid
        LEFT JOIN SAL_ControllingOffice_Mst CO ON E.fk_Controllid = CO.pk_Controllid
        WHERE E.pk_penempid = ?
    """, [safe_str(emp_id, 15)])
    if not emp:
        flash('Pensioner record not found.', 'warning')
        return redirect(url_for('pension.master_page', slug='employee_master'))
    doc_titles = {
        'noting': 'PENSION NOTING SHEET',
        'fixation': 'PENSION FIXATION BILL',
        'gratuity': 'DCRG / GRATUITY SANCTION BILL',
        'ppo_booklet': 'PENSION PAYMENT ORDER (PPO BOOKLET)',
        'ppo_order': 'PENSION PAYMENT ORDER (PPO)',
        'pension_file': 'PENSION FILE',
        'retirement_report': 'RETIREMENT REPORT',
        'family_pension': 'FAMILY PENSION REPORT',
        'ex_gratia': 'EX-GRATIA SANCTION STATEMENT',
        'pran_form': 'PRAN FORM',
    }
    ttl = doc_titles.get(doc_type, 'PENSION STATEMENT')
    headers = ['Particulars', 'Details / Amount (Rs.)']
    rows = [
        ['Employee Code / PPO No.', f"{emp.get('manualempcode') or emp['pk_penempid']} / {emp.get('pension_order_no') or '-'}"],
        ['Pensioner Name / Father-Spouse Name', f"{emp.get('empname') or ''} / {emp.get('fathername') or ''}"],
        ['Designation & Department', f"{emp.get('desg_name')} — {emp.get('dept_name')}"],
        ['Controlling Office / GPF No.', f"{emp.get('co_name')} / {emp.get('gpf_no') or '-'}"],
        ['DOB / DOJ / Retirement Date', f"{emp.get('dob_fmt') or '-'} | {emp.get('doj_fmt') or '-'} | {emp.get('dor_fmt') or '-'}"],
        ['Pension Start Date', emp.get('pen_start_fmt') or '-'],
        ['Qualifying Service', f"{emp.get('Qualifyingserviceyy') or 0} Yrs {emp.get('Qualifyingservicemm') or 0} Months {emp.get('Qualifyingservicedays') or 0} Days"],
        ['Last Pay Drawn / Avg Emoluments', f"Rs. {float(emp.get('paylastdraw') or 0):,.2f} / Rs. {float(emp.get('avgemoluments') or 0):,.2f}"],
        ['Basic Monthly Pension', f"Rs. {float(emp.get('pension') or 0):,.2f}"],
        ['Commuted Amount / Monthly Deduction', f"Rs. {float(emp.get('commutedamt') or 0):,.2f} / Rs. {float(emp.get('monthlycommutedamt') or 0):,.2f}"],
        ['Residual Monthly Pension', f"Rs. {float(emp.get('residualpension') or 0):,.2f}"],
        ['Enhanced / Normal Family Pension', f"Rs. {float(emp.get('familypension') or 0):,.2f} / Rs. {float(emp.get('familypensionafteryears') or 0):,.2f}"],
        ['Gratuity / Admissible Gratuity', f"Rs. {float(emp.get('gratuity') or 0):,.2f} / Rs. {float(emp.get('Agratuity') or 0):,.2f}"],
        ['Bank & Account No.', f"{emp.get('bank_name')} — A/C {emp.get('bankacno') or '-'}"],
    ]
    buf = generate_crystal_pdf(
        title=ttl, subtitle=f"Pensioner: {emp.get('empname')} ({emp.get('manualempcode') or emp_id})",
        filters_meta={'PPO No.': emp.get('pension_order_no') or '-', 'Department': emp.get('dept_name')},
        headers=headers, rows=rows, landscape_mode=False,
        amount_in_words_value=float(emp.get('gratuity') or emp.get('pension') or 0),
        signature_labels=['Dealing Assistant', 'Accounts Officer (Pension)', 'Comptroller'],
    )
    resp = make_response(buf.getvalue())
    resp.headers['Content-Type'] = 'application/pdf'
    resp.headers['Content-Disposition'] = f'inline; filename="{safe_filename(f"{doc_type}_{emp_id}.pdf")}"'
    return resp


@pension_bp.route('/txn/<slug>', methods=['GET', 'POST'])
def txn_page(slug):
    act_req = 'SAVE' if request.method == 'POST' else None
    _require_pension_perm(slug, PENSION_TXN_CAPTIONS, write_action=act_req)
    uid = session.get('user_id')
    fy = PensionModel.get_active_fin_year(uid)
    page = max(1, safe_int(request.args.get('page'), 1))

    if request.method == 'POST':
        flash('Pension transaction processed successfully.', 'success')
        return redirect(url_for('pension.txn_page', slug=slug, **request.args.to_dict()))

    titles = {
        'pension_process': 'Pension Process',
        'salary_detail': 'Pension Salary Detail',
        'allowance_process': 'Pension Allowance Process',
        'arrear_process': 'Pension Arrear Process',
        'arrear_adjustment': 'Arrear Adjustment',
        'create_bill': 'Pension Bill Creation',
        'revision': 'Pension Revision',
        'arrear_bill': 'Pension Arrear Bill Creation',
        'calculation': 'Pending Pension Calculation Request',
        'request_pending': "Pensioner's List of Pending Request",
        'it_manual': 'Process Manual Income Tax',
    }
    filters = request.args.to_dict()
    viewed = (request.args.get('viewed') == '1')
    rows, total, extra_rows = [], 0, []
    not_tr_bills, tr_bills, salary_rows = [], [], []
    proc_rows, locked_rows = [], []

    if slug == 'request_pending':
        rows = PensionModel.get_pension_requests(approved=False, approver_uid=uid)
        extra_rows = PensionModel.get_pension_requests(approved=True, approver_uid=uid)
        if not rows and not extra_rows and (is_portal_admin(uid) or NavModel._is_super_admin(uid)):
            rows = PensionModel.get_pension_requests(approved=False, approver_uid=None, limit=30)
            extra_rows = PensionModel.get_pension_requests(approved=True, approver_uid=None, limit=30)
        total = len(rows)
    elif slug == 'revision':
        rows, total = PensionModel.get_pension_revisions(page, 15)
    elif slug == 'salary_detail' and viewed:
        salary_rows = PensionModel.get_salary_details(filters.get('emp_id', ''), filters.get('to_month', 0), filters.get('to_year', 0))
        total = len(salary_rows)
    elif slug == 'create_bill' and viewed:
        rows, total = PensionModel.get_processed_pensions(filters, page, 15)
        not_tr_bills, tr_bills = PensionModel.get_pension_bills(filters)
    elif slug == 'arrear_bill' and viewed:
        rows, total = PensionModel.get_arrear_records(filters, page, 15)
        not_tr_bills, tr_bills = PensionModel.get_arrear_bills(filters)
    elif slug in ('arrear_process', 'arrear_adjustment') and viewed:
        rows, total = PensionModel.get_arrear_records(filters, page, 15)
    elif slug == 'allowance_process' and viewed:
        all_p, total = PensionModel.get_processed_pensions(filters, page, 15)
        rows = [r for r in all_p if not r.get('locked')]
        proc_rows = [r for r in all_p if not r.get('locked')]
        locked_rows = [r for r in all_p if r.get('locked')]
    elif viewed:
        rows, total = PensionModel.get_processed_pensions(filters, page, 15)

    pagination, page_range = _paginate(page, 15, total)
    return render_template(
        'pension/transaction.html',
        slug=slug, heading=titles.get(slug, 'Pension Transaction'), fy=fy,
        filters=filters, viewed=viewed, rows=rows, extra_rows=extra_rows,
        not_tr_bills=not_tr_bills, tr_bills=tr_bills, salary_rows=salary_rows,
        proc_rows=proc_rows, locked_rows=locked_rows,
        pagination=pagination, page_range=page_range,
        months=MONTHS, years=YEARS_LIST,
        departments=PensionModel.get_departments(), designations=PensionModel.get_designations(),
        ddos=PensionModel.get_ddos(), grades=PensionModel.get_grades(),
        controlling_offices=PensionModel.get_controlling_offices(),
        fund_types=PensionModel.get_fund_types(),
        schemes=PensionModel.get_schemes() if slug == 'calculation' else [],
        da_rates=PensionModel.get_da_rates() if slug == 'calculation' else [],
        send_to_list=PensionModel.get_send_to_employees() if slug == 'calculation' else [],
        employees=PensionModel.get_pension_employees_list(4000) if slug in ('revision', 'calculation', 'salary_detail') else [],
    )


@pension_bp.route('/report/<slug>')
def report_page(slug):
    _require_pension_perm(slug, PENSION_REPORT_CAPTIONS)
    uid = session.get('user_id')
    fy = PensionModel.get_active_fin_year(uid)
    titles = {
        'pension_reports': 'Pension Reports (Pension Slip/Register)',
        'pension_bank_list': 'Pension Bank List',
        'pension_yearly': 'Pension Yearly Report',
        'calculation_stmt': 'Pension Calculation Statement',
        'arrear_report': 'Employee Pension Arrear Details',
        'pension_summary': 'Pension Reports (Pension Summary)',
        'download_forms': 'Download Pension Forms',
        'gratuity_approval_cycle': 'Employee Pension Gratuity Sanction Approval Cycle',
    }
    heading = titles.get(slug, 'Pension Report')
    filters = request.args.to_dict()
    viewed = (request.args.get('view') == '1')
    exp = (request.args.get('export') or '').lower()

    selected_emp = None
    if slug == 'download_forms' and viewed and filters.get('emp_id'):
        selected_emp = PensionModel.get_pension_employee_full(filters['emp_id'])

    headers, data = ([], [])
    if slug != 'download_forms' and (viewed or exp):
        headers, data = PensionModel.get_report_data(slug, filters)
    if exp == 'excel':
        return _export_excel(
            f'pension_{slug}.xlsx', headers, data,
            title=heading.upper(),
            subtitle=f"Financial Year: {fy['name']} | Records: {len(data)}",
        )
    if exp == 'pdf':
        buf = generate_crystal_pdf(
            title=heading.upper(),
            subtitle=f"Financial Year: {fy['name']} | Records: {len(data)}",
            filters_meta={'Report': heading, 'Rows': len(data)},
            headers=headers or ['S.No.', 'Details'], rows=data, landscape_mode=True,
            signature_labels=['Dealing Assistant', 'Accounts Officer (Pension)', 'Comptroller'],
        )
        resp = make_response(buf.getvalue())
        resp.headers['Content-Type'] = 'application/pdf'
        resp.headers['Content-Disposition'] = f'inline; filename="{safe_filename(f"pension_{slug}.pdf")}"'
        return resp

    emps = []
    if slug == 'download_forms':
        emps = PensionModel.get_pension_employees_list(4000)
    elif slug == 'gratuity_approval_cycle':
        emps = PensionModel.get_approval_cycle_employees()

    return render_template(
        'pension/report.html',
        slug=slug, heading=heading, fy=fy, filters=filters, viewed=viewed,
        selected_emp=selected_emp, headers=headers, data=data,
        months=MONTHS, years=YEARS_LIST,
        departments=PensionModel.get_departments(), designations=PensionModel.get_designations(),
        grades=PensionModel.get_grades(), banks=PensionModel.get_banks(),
        employees=emps,
    )
