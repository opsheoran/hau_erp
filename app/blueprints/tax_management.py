import io
import math
from datetime import datetime
from flask import Blueprint, render_template, request, session, redirect, url_for, flash, make_response
from openpyxl import Workbook
from app.models import NavModel
from app.models.tax_management import TaxManagementModel
from app.report_engine import generate_crystal_pdf
from app.security import is_portal_admin, safe_excel_cell, safe_int
from app.utils import get_pagination_range

tax_bp = Blueprint('tax', __name__, template_folder='../templates/tax_management')

# Exact 3 Top Menus / 15 Leaf Pages captured from Live https://hauiums.in/UMM/Admin_Home.aspx?MID=NzM=
TAX_MENU_CONFIG = {
    'Masters': {
        'Masters': {
            'Masters': [
                'Tax Deductor Master',
                'Tax Configuration',
                'Tax Deduction Slab',
                'Professional Tax Slab',
                'Sections Master',
                'Sub-Sections Master',
            ],
        }
    },
    'Transactions': {
        'Transactions': {
            'Transactions': [
                'Employee ChapVI Doc Status',
                'Employee Monthly Rent Details',
                'Employee Other Income Loss',
                'Employee Pre. Tax Details',
                'Income Tax Process',
                'Manual/Adjustment Income Tax',
                'Income Tax Computation',
                'Monthly Tax Challan',
            ],
        }
    },
    'Reports': {
        'Reports': {
            'Reports': [
                'Form 16 Generation',
            ],
        }
    },
}


def _has_tax_access():
    uid = session.get('user_id')
    if not uid:
        return False
    if is_portal_admin(uid) or NavModel._is_super_admin(uid):
        return True
    try:
        mods = NavModel.get_user_modules(uid, session.get('selected_loc') or '') or []
        return any(str(m.get('pk_moduleId')) == '73' for m in mods)
    except Exception:
        return False


@tax_bp.before_request
def ensure_tax_module():
    if 'user_id' not in session:
        return redirect(url_for('auth.login'))
    if not _has_tax_access():
        return redirect(url_for('main.index'))
    session['current_module_id'] = 73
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


@tax_bp.route('/')
@tax_bp.route('/dashboard')
def dashboard():
    stats = TaxManagementModel.get_dashboard_stats()
    return render_template('tax_management/dashboard.html', stats=stats)


@tax_bp.route('/master/<slug>', methods=['GET', 'POST'])
def master_page(slug):
    if request.method == 'POST':
        ok, msg = TaxManagementModel.save_master(slug, request.form, session.get('user_id'))
        flash(msg, 'success' if ok else 'danger')
        return redirect(url_for('tax.master_page', slug=slug))

    titles = {
        'tax_deductor': 'Tax Deductor Master',
        'tax_config': 'Tax Configuration',
        'tax_slab': 'Tax Deduction Slab',
        'prof_tax_slab': 'Professional Tax Slab',
        'sections_master': 'Sections Master',
        'subsections_master': 'Sub-Sections Master',
    }
    page = max(1, safe_int(request.args.get('page'), 1))
    cols, rows, total = TaxManagementModel.get_master_rows(slug, page, 15)
    pagination, page_range = _paginate(page, 15, total)
    return render_template(
        'tax_management/master.html',
        slug=slug, heading=titles.get(slug, 'Tax Master'),
        cols=cols, rows=rows, pagination=pagination, page_range=page_range,
        sections=TaxManagementModel.get_sections() if slug == 'subsections_master' else [],
        cfg=rows[0] if (slug == 'tax_config' and rows) else {},
    )


@tax_bp.route('/txn/<slug>')
def txn_page(slug):
    titles = {
        'chap_vi_doc': 'Employee ChapVI Doc Status',
        'monthly_rent': 'Employee Monthly Rent Details',
        'other_income_loss': 'Employee Other Income Loss',
        'pre_tax_details': 'Employee Pre. Tax Details',
        'it_process': 'Income Tax Process',
        'manual_it': 'Manual/Adjustment Income Tax',
        'it_computation': 'Income Tax Computation',
        'monthly_challan': 'Monthly Tax Challan',
    }
    page = max(1, safe_int(request.args.get('page'), 1))
    filters = request.args.to_dict()
    cols, rows, total = TaxManagementModel.get_transaction_rows(slug, filters, page, 20)
    pagination, page_range = _paginate(page, 20, total)
    return render_template(
        'tax_management/transaction.html',
        slug=slug, heading=titles.get(slug, 'Tax Transaction'),
        filters=filters, cols=cols, rows=rows, pagination=pagination, page_range=page_range,
        ddos=TaxManagementModel.get_ddos(),
        fin_years=TaxManagementModel.get_fin_years(),
        months=[(i, datetime(2026, i, 1).strftime('%B')) for i in range(1, 13)],
        years=list(range(2026, 2014, -1)),
    )


@tax_bp.route('/report/form16')
def form16_report():
    filters = request.args.to_dict()
    yr = safe_int(filters.get('year'), 2024)
    filters.setdefault('year', str(yr))
    viewed = (request.args.get('view') == '1')
    exp = (request.args.get('export') or '').lower()
    rows = TaxManagementModel.get_form16_summary(filters) if (viewed or exp in ('pdf', 'excel')) else []

    headers = ['S.No.', 'Emp Code', 'Employee Name', 'Department', 'Designation', 'PAN', 'Months', 'Income Tax', 'Surcharge/Cess', 'Total Tax Paid']
    data = [
        [i, r['emp_code'], r['emp_name'], r['dept_name'], r['desg_name'], r['pan_no'],
         r['months_cnt'], f"{float(r['it_paid'] or 0):,.2f}", f"{float(r['cess_paid'] or 0):,.2f}", f"{float(r['total_tax'] or 0):,.2f}"]
        for i, r in enumerate(rows, 1)
    ]
    if exp == 'excel':
        return _export_excel(f'form16_summary_{yr}_{yr+1}.xlsx', headers, data)
    if exp == 'pdf':
        buf = generate_crystal_pdf(
            title=f'FORM 16 — ANNUAL INCOME TAX DEDUCTION STATEMENT (FY {yr}-{yr+1})',
            subtitle='Chaudhary Charan Singh Haryana Agricultural University, Hisar (Comptroller Office)',
            filters_meta={'Financial Year': f'{yr}-{yr+1}', 'Employees': len(data)},
            headers=headers, rows=data, landscape_mode=True,
            signature_labels=['Accountant (Tax Cell)', 'Assistant Accounts Officer', 'Comptroller / DDO'],
        )
        resp = make_response(buf.getvalue())
        resp.headers['Content-Type'] = 'application/pdf'
        resp.headers['Content-Disposition'] = f'inline; filename="Form16_FY_{yr}_{yr+1}.pdf"'
        return resp

    return render_template(
        'tax_management/form16.html',
        heading='Form 16 Generation', filters=filters, viewed=viewed,
        rows=rows, ddos=TaxManagementModel.get_ddos(),
        years=list(range(2026, 2015, -1)),
    )
