import io
import math
import os
from datetime import datetime
from flask import (
    Blueprint,
    flash,
    jsonify,
    make_response,
    redirect,
    render_template,
    request,
    session,
    url_for,
)
from openpyxl import Workbook
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import mm
from reportlab.platypus import Image as RLImage, Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

from app.db import DB
from app.models import NavModel
from app.models.hrms_payroll import HrmsPayrollModel
from app.models.tax_management import TaxManagementModel
from app.report_engine import generate_crystal_pdf
from app.security import is_portal_admin, safe_excel_cell, safe_filename, safe_float, safe_int, safe_str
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

MASTER_TITLES = {
    'tax_deductor': 'Tax Deductor Master',
    'tax_config': 'Tax Configuration',
    'tax_slab': 'Tax Deduction Slab',
    'prof_tax_slab': 'Professional Tax Slab',
    'sections_master': 'Sections Master',
    'subsections_master': 'Sub-Sections Master',
}

TXN_TITLES = {
    'chap_vi_doc': 'Employee ChapVI Doc Status',
    'monthly_rent': 'Employee Monthly Rent Details',
    'other_income_loss': 'Employee Other Income Loss',
    'pre_tax_details': 'Employee Pre. Tax Details',
    'it_process': 'Income Tax Process',
    'manual_it': 'Manual/Adjustment Income Tax',
    'it_computation': 'Income Tax Computation',
    'monthly_challan': 'Monthly Tax Challan',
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


def _has_tax_page_perm(caption):
    uid = session.get('user_id')
    if not uid:
        return False
    if is_portal_admin(uid) or NavModel._is_super_admin(uid):
        return True
    perm = NavModel.check_permission(uid, session.get('selected_loc') or '', caption)
    return bool(perm and perm.get('AllowView'))


@tax_bp.before_request
def ensure_tax_module():
    if 'user_id' not in session:
        if (request.path or '').startswith('/tax/api/'):
            return jsonify({'error': 'Authentication required'}), 401
        return redirect(url_for('auth.login'))
    if not _has_tax_access():
        if (request.path or '').startswith('/tax/api/'):
            return jsonify({'error': 'Forbidden: Tax Management access required'}), 403
        return redirect(url_for('main.index'))
    session['current_module_id'] = 73
    session['ui_mode'] = 'standard'


def _paginate(page, per_page, total):
    tp = max(1, math.ceil(total / per_page))
    return (
        {'page': page, 'per_page': per_page, 'total': total, 'total_pages': tp, 'has_prev': page > 1, 'has_next': page < tp},
        get_pagination_range(page, tp),
    )


def _export_styled_excel(filename, title, headers, rows):
    wb = Workbook()
    ws = wb.active
    ws.title = 'Tax Report'
    ncols = max(1, len(headers))

    # Title banner
    ws.merge_cells(start_row=1, start_column=1, end_row=1, end_column=ncols)
    c_t = ws.cell(row=1, column=1, value='CCS HARYANA AGRICULTURAL UNIVERSITY, HISAR')
    c_t.font = Font(name='Calibri', size=13, bold=True, color='FFFFFF')
    c_t.fill = PatternFill('solid', fgColor='1F4E23')
    c_t.alignment = Alignment(horizontal='center', vertical='center')
    ws.row_dimensions[1].height = 22

    ws.merge_cells(start_row=2, start_column=1, end_row=2, end_column=ncols)
    c_s = ws.cell(row=2, column=1, value=safe_excel_cell(title))
    c_s.font = Font(name='Calibri', size=11, bold=True, color='1F4E23')
    c_s.fill = PatternFill('solid', fgColor='EBF3EB')
    c_s.alignment = Alignment(horizontal='center', vertical='center')
    ws.row_dimensions[2].height = 19

    thin = Side(style='thin', color='CBD5E1')
    border = Border(left=thin, right=thin, top=thin, bottom=thin)
    hdr_fill = PatternFill('solid', fgColor='2D5A27')
    hdr_font = Font(name='Calibri', size=10, bold=True, color='FFFFFF')
    alt_fill = PatternFill('solid', fgColor='F8FAFC')

    for idx, h in enumerate(headers, 1):
        cell = ws.cell(row=4, column=idx, value=safe_excel_cell(h))
        cell.font = hdr_font
        cell.fill = hdr_fill
        cell.alignment = Alignment(horizontal='center', vertical='center', wrap_text=True)
        cell.border = border
    ws.row_dimensions[4].height = 20

    for r_idx, r in enumerate(rows, 5):
        for c_idx, val in enumerate(r, 1):
            cell = ws.cell(row=r_idx, column=c_idx, value=safe_excel_cell(val))
            cell.font = Font(name='Calibri', size=10)
            cell.border = border
            if r_idx % 2 == 0:
                cell.fill = alt_fill

    for c_idx in range(1, ncols + 1):
        col_letter = get_column_letter(c_idx)
        max_len = max(
            [len(str(ws.cell(row=r, column=c_idx).value or '')) for r in range(4, min(ws.max_row + 1, 150))] + [10]
        )
        ws.column_dimensions[col_letter].width = min(max_len + 4, 42)

    buf = io.BytesIO()
    wb.save(buf)
    buf.seek(0)
    resp = make_response(buf.getvalue())
    resp.headers['Content-Type'] = 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet'
    resp.headers['Content-Disposition'] = f'attachment; filename="{safe_filename(filename)}"'
    return resp


def _build_form16_individual_pdf(data):
    """Official Form 16 (Part A & Part B — Computation of Income Tax) PDF with University logo."""
    buf = io.BytesIO()
    doc = SimpleDocTemplate(
        buf, pagesize=A4,
        leftMargin=14 * mm, rightMargin=14 * mm, topMargin=12 * mm, bottomMargin=12 * mm,
    )
    styles = getSampleStyleSheet()
    s_title = ParagraphStyle('f16t', parent=styles['Normal'], fontName='Helvetica-Bold', fontSize=11, alignment=1, leading=14)
    s_sub = ParagraphStyle('f16s', parent=styles['Normal'], fontName='Helvetica-Bold', fontSize=8.5, alignment=1, leading=11, textColor=colors.HexColor('#2d5a27'))
    s_sec = ParagraphStyle('f16h', parent=styles['Normal'], fontName='Helvetica-Bold', fontSize=8.5, leading=11, textColor=colors.white)
    s_lbl = ParagraphStyle('f16l', parent=styles['Normal'], fontName='Helvetica', fontSize=8, leading=10)
    s_bld = ParagraphStyle('f16b', parent=styles['Normal'], fontName='Helvetica-Bold', fontSize=8, leading=10)
    s_num = ParagraphStyle('f16n', parent=styles['Normal'], fontName='Helvetica', fontSize=8, alignment=2, leading=10)
    s_nmb = ParagraphStyle('f16nb', parent=styles['Normal'], fontName='Helvetica-Bold', fontSize=8, alignment=2, leading=10)

    emp = data['emp']
    fy = data['fy']
    start_yr = safe_int(fy.get('start_year'), datetime.now().year)
    end_yr = safe_int(fy.get('end_year'), start_yr + 1)
    ay = f"{end_yr}-{str(end_yr + 1)[-2:]}"

    deductor = DB.fetch_one("SELECT TOP 1 * FROM SAL_TaxDeductor_Mst WHERE fk_ddoid = ? ORDER BY pk_dedId DESC", [emp.get('fk_ddoid') or '']) or {}
    tds_rows = TaxManagementModel.get_employee_tds_schedule(emp['id'], start_yr, end_yr)

    story = []

    # Header with University Logo
    logo_file = os.path.join(os.path.dirname(os.path.dirname(__file__)), 'static', 'images', 'logo.png')
    logo_cell = ''
    if os.path.exists(logo_file):
        try:
            logo_cell = RLImage(logo_file, width=16 * mm, height=16 * mm)
        except Exception:
            logo_cell = ''

    hdr_tbl = Table([[
        logo_cell,
        Paragraph(
            f"<b>FORM NO. 16</b><br/>"
            f"CHAUDHARY CHARAN SINGH HARYANA AGRICULTURAL UNIVERSITY, HISAR<br/>"
            f"<font size='8'>Certificate under Section 203 of the Income-tax Act, 1961 for Tax Deducted at Source on Salary</font>",
            s_title,
        ),
    ]], colWidths=[20 * mm, 162 * mm])
    hdr_tbl.setStyle(TableStyle([
        ('VALIGN', (0, 0), (-1, -1), 'MIDDLE'),
        ('BOX', (0, 0), (-1, -1), 0.7, colors.HexColor('#2d5a27')),
        ('BACKGROUND', (0, 0), (-1, -1), colors.HexColor('#f4f9f4')),
        ('TOPPADDING', (0, 0), (-1, -1), 4),
        ('BOTTOMPADDING', (0, 0), (-1, -1), 4),
    ]))
    story.append(hdr_tbl)
    story.append(Spacer(1, 3 * mm))

    # Part A: Employer & Employee Metadata
    meta_rows = [
        [Paragraph('<b>Name &amp; Address of Employer (Deductor)</b>', s_bld),
         Paragraph('<b>Name &amp; Designation of Employee</b>', s_bld)],
        [Paragraph(f"{deductor.get('name_dd') or 'Comptroller, CCS HAU, Hisar'}<br/>DDO: {emp.get('ddo_name') or '-'}<br/>TAN: <b>{deductor.get('tan') or 'RTKC01234A'}</b> | PAN: {deductor.get('pan') or '-'}", s_lbl),
         Paragraph(f"<b>{emp.get('empname') or '-'}</b> ({emp.get('empcode')})<br/>{emp.get('desg_name') or '-'}, {emp.get('dept_name') or '-'}<br/>PAN: <b>{emp.get('panno') or '-'}</b> | Gender: {emp.get('gender') or 'M'}", s_lbl)],
        [Paragraph(f"<b>Financial Year:</b> {fy.get('name')} &nbsp;|&nbsp; <b>Assessment Year:</b> {ay}", s_lbl),
         Paragraph(f"<b>Certificate Ref:</b> {data.get('transcode') or 'DRAFT'} &nbsp;|&nbsp; <b>Dated:</b> {data.get('dated')}", s_lbl)],
    ]
    meta_tbl = Table(meta_rows, colWidths=[91 * mm, 91 * mm])
    meta_tbl.setStyle(TableStyle([
        ('GRID', (0, 0), (-1, -1), 0.4, colors.HexColor('#888888')),
        ('BACKGROUND', (0, 0), (-1, 0), colors.HexColor('#e8f1e8')),
        ('TOPPADDING', (0, 0), (-1, -1), 3),
        ('BOTTOMPADDING', (0, 0), (-1, -1), 3),
    ]))
    story.append(meta_tbl)
    story.append(Spacer(1, 3 * mm))

    # Part B: 20-Line Income Tax Computation Table (exact live Form 16 structure)
    def fmt(v):
        return f"{float(v or 0):,.2f}"

    comp_rows = [
        [Paragraph('<b>PART B — DETAILS OF SALARY PAID AND ANY OTHER INCOME AND TAX DEDUCTED</b>', s_sec), '', '', ''],
        [Paragraph('<b>Income / Deduction Particulars</b>', s_bld),
         Paragraph('<b>Amount (Rs.)</b>', s_nmb), Paragraph('<b>Amount (Rs.)</b>', s_nmb), Paragraph('<b>Amount (Rs.)</b>', s_nmb)],
        [Paragraph('<b>1. Gross Salary</b>', s_bld), '', '', ''],
        [Paragraph('&nbsp;&nbsp;&nbsp;(a) Total salary as per provisions u/s 17(1)', s_lbl), Paragraph(fmt(data['gross_salary']), s_num), '', ''],
        [Paragraph('&nbsp;&nbsp;&nbsp;(b) Value of perquisites u/s 17(2)', s_lbl), Paragraph(fmt(data['perquisites']), s_num), '', ''],
        [Paragraph('&nbsp;&nbsp;&nbsp;(c) Profits in lieu of salary u/s 17(3) / Gross Total', s_lbl), Paragraph(fmt(data['profit_lieu']), s_num), Paragraph(fmt(data['gross_total']), s_nmb), ''],
        [Paragraph('<b>2. Less: Allowance to the extent exempt u/s 10</b>', s_bld), '', '', ''],
        [Paragraph('&nbsp;&nbsp;&nbsp;(a) House Rent Allowance (HRA)', s_lbl), Paragraph(fmt(data['hra']), s_num), '', ''],
        [Paragraph('&nbsp;&nbsp;&nbsp;(b) Conveyance Allowance', s_lbl), Paragraph(fmt(data['conveyance']), s_num), Paragraph(fmt(data['tot_sec10']), s_num), ''],
        [Paragraph('<b>3. Balance (1 - 2)</b>', s_bld), '', Paragraph(fmt(data['balance']), s_nmb), ''],
        [Paragraph('<b>4. Deductions u/s 16</b>', s_bld), '', '', ''],
        [Paragraph('&nbsp;&nbsp;&nbsp;(a) Standard Deduction u/s 16(ia)', s_lbl), Paragraph(fmt(data['std_ded']), s_num), '', ''],
        [Paragraph('&nbsp;&nbsp;&nbsp;(b) Entertainment Allowance u/s 16(ii)', s_lbl), Paragraph(fmt(data['ent_allow']), s_num), '', ''],
        [Paragraph('&nbsp;&nbsp;&nbsp;(c) Tax on Employment u/s 16(iii)', s_lbl), Paragraph(fmt(data['prof_tax']), s_num), '', ''],
        [Paragraph('<b>5. Aggregate of 4(a) to (c)</b>', s_bld), '', Paragraph(fmt(data['agg_ded']), s_nmb), ''],
        [Paragraph('<b>6. Income Chargeable under the head "Salaries" (3 - 5)</b>', s_bld), '', '', Paragraph(fmt(data['income_chargeable']), s_nmb)],
        [Paragraph('<b>7. Add: Any other income reported by employee</b>', s_bld), '', '', ''],
        [Paragraph('&nbsp;&nbsp;&nbsp;(a) Income / Loss from House Property', s_lbl), Paragraph(fmt(data['house_property']), s_num), '', ''],
        [Paragraph('&nbsp;&nbsp;&nbsp;(b) Income from Other Sources', s_lbl), Paragraph(fmt(data['other_source']), s_num), Paragraph(fmt(data['house_property'] + data['other_source']), s_num), ''],
        [Paragraph('<b>8. Gross Total Income (6 + 7)</b>', s_bld), '', '', Paragraph(fmt(data['gti']), s_nmb)],
        [Paragraph('<b>9. Deductions under Chapter VI-A</b>', s_bld),
         Paragraph('<b>Gross</b>', s_nmb), Paragraph('<b>Qualifying</b>', s_nmb), Paragraph('<b>Deductible</b>', s_nmb)],
    ]
    for r in data.get('chap6_rows', []):
        if r.get('name') or r.get('ded'):
            comp_rows.append([
                Paragraph(f"&nbsp;&nbsp;&nbsp;&bull; {r['name']}", s_lbl),
                Paragraph(fmt(r['gross']), s_num), Paragraph(fmt(r['qual']), s_num), Paragraph(fmt(r['ded']), s_num),
            ])
    comp_rows.extend([
        [Paragraph('<b>10. Aggregate of Deductible Amount under Chapter VI-A</b>', s_bld), '', '', Paragraph(fmt(data['agg_chap6a']), s_nmb)],
        [Paragraph('<b>11. Total Income (8 - 10)</b>', s_bld), '', '', Paragraph(fmt(data['total_income_chap6']), s_nmb)],
        [Paragraph('<b>12. Deductions under Section 88 / Other Rebates</b>', s_bld), '', '', Paragraph(fmt(data['agg_sec88']), s_num)],
        [Paragraph('<b>13. Net Taxable Income (11 - 12)</b>', s_bld), '', '', Paragraph(fmt(data['total_income_final']), s_nmb)],
        [Paragraph('<b>14. Tax on Total Income (as per Slab)</b>', s_bld), '', '', Paragraph(fmt(data['slab_tax']), s_nmb)],
        [Paragraph(f"<b>15. Surcharge + Health &amp; Education Cess ({data.get('cess_pct', 4):.1f}%)</b>", s_bld), '', '', Paragraph(fmt(data['surcharge'] + data['cess']), s_num)],
        [Paragraph('<b>16. Less: Relief under Section 89</b>', s_bld), '', '', Paragraph(fmt(data['relief_89']), s_num)],
        [Paragraph('<b>17. Net Tax Payable (14 + 15 - 16)</b>', s_bld), '', '', Paragraph(fmt(data['tax_payable']), s_nmb)],
        [Paragraph('<b>18. Less: Tax Deducted at Source (TDS Paid)</b>', s_bld), '', '', Paragraph(fmt(data['tds_paid']), s_nmb)],
        [Paragraph('<b>19. Balance Tax Payable / Refundable (17 - 18)</b>', s_bld), '', '', Paragraph(fmt(data['net_tax_payable']), s_nmb)],
    ])

    ctbl = Table(comp_rows, colWidths=[98 * mm, 28 * mm, 28 * mm, 28 * mm])
    ctbl.setStyle(TableStyle([
        ('SPAN', (0, 0), (-1, 0)),
        ('BACKGROUND', (0, 0), (-1, 0), colors.HexColor('#2d5a27')),
        ('BACKGROUND', (0, 1), (-1, 1), colors.HexColor('#e8f1e8')),
        ('GRID', (0, 0), (-1, -1), 0.35, colors.HexColor('#999999')),
        ('TOPPADDING', (0, 0), (-1, -1), 2),
        ('BOTTOMPADDING', (0, 0), (-1, -1), 2),
        ('BACKGROUND', (0, len(comp_rows) - 1), (-1, len(comp_rows) - 1), colors.HexColor('#f4f9f4')),
    ]))
    story.append(ctbl)

    if tds_rows:
        story.append(Spacer(1, 3 * mm))
        m_names = {i: datetime(2026, i, 1).strftime('%b') for i in range(1, 13)}
        t_data = [[
            Paragraph('<b>MONTH-WISE TAX DEDUCTED AT SOURCE (SAL_IT_Details)</b>', s_sec), '', '', '', '', '',
        ], [
            Paragraph('<b>S.No.</b>', s_bld), Paragraph('<b>Month / Year</b>', s_bld),
            Paragraph('<b>Income Tax</b>', s_nmb), Paragraph('<b>Surcharge</b>', s_nmb),
            Paragraph('<b>Ed. Cess</b>', s_nmb), Paragraph('<b>Total TDS</b>', s_nmb),
        ]]
        for idx, tr in enumerate(tds_rows, 1):
            t_data.append([
                Paragraph(str(idx), s_lbl),
                Paragraph(f"{m_names.get(int(tr['month_id']), tr['month_id'])} {tr['year_id']}", s_lbl),
                Paragraph(fmt(tr['it_amt']), s_num), Paragraph(fmt(tr['surcharge']), s_num),
                Paragraph(fmt(tr['cess']), s_num), Paragraph(fmt(tr['total']), s_nmb),
            ])
        ttbl = Table(t_data, colWidths=[14 * mm, 36 * mm, 33 * mm, 33 * mm, 33 * mm, 33 * mm])
        ttbl.setStyle(TableStyle([
            ('SPAN', (0, 0), (-1, 0)),
            ('BACKGROUND', (0, 0), (-1, 0), colors.HexColor('#2d5a27')),
            ('BACKGROUND', (0, 1), (-1, 1), colors.HexColor('#e8f1e8')),
            ('GRID', (0, 0), (-1, -1), 0.35, colors.HexColor('#999999')),
            ('TOPPADDING', (0, 0), (-1, -1), 2),
            ('BOTTOMPADDING', (0, 0), (-1, -1), 2),
        ]))
        story.append(ttbl)

    story.append(Spacer(1, 6 * mm))
    sig_tbl = Table([[
        Paragraph('Prepared By (Tax Cell)', s_sub),
        Paragraph('Verified By (AAO / Accounts)', s_sub),
        Paragraph('Signature of Responsible Person / DDO<br/>CCS HAU, Hisar', s_sub),
    ]], colWidths=[60 * mm, 60 * mm, 62 * mm])
    story.append(sig_tbl)

    doc.build(story)
    buf.seek(0)
    return buf


# ======================================================================
# DASHBOARD
# ======================================================================
@tax_bp.route('/')
@tax_bp.route('/dashboard')
def dashboard():
    from app.cache import data_cache, cached_call
    stats = cached_call(data_cache, ('tax_dash_stats_v1',), 120.0, TaxManagementModel.get_dashboard_stats)
    return render_template('tax_management/dashboard.html', stats=stats)


# ======================================================================
# TAX MODULE CASCADING & COMPUTATION JSON APIs (STAY INSIDE MODULE 73!)
# ======================================================================
@tax_bp.route('/api/ddos')
def api_ddos():
    return jsonify(HrmsPayrollModel.get_ddos_by_controlling(request.args.get('controlling_id', '')))


@tax_bp.route('/api/locations')
def api_locations():
    return jsonify(HrmsPayrollModel.get_locations_by_office(
        request.args.get('controlling_id', ''), request.args.get('ddo_id', '')
    ))


@tax_bp.route('/api/departments')
def api_departments():
    return jsonify(HrmsPayrollModel.get_depts_by_ddo(request.args.get('ddo_id', '')))


@tax_bp.route('/api/scheme_groups')
def api_scheme_groups():
    return jsonify(HrmsPayrollModel.get_scheme_groups_by_fund(request.args.get('fund_id', '')))


@tax_bp.route('/api/scheme_codes')
def api_scheme_codes():
    return jsonify(HrmsPayrollModel.get_scheme_codes(
        request.args.get('fund_id', ''), request.args.get('group_id', '')
    ))


@tax_bp.route('/api/employee_autofill')
def api_employee_autofill():
    data = HrmsPayrollModel.get_employee_auto_fill(request.args.get('code', ''))
    return jsonify(data or {'found': False})


@tax_bp.route('/api/employees')
def api_employees():
    rows = TaxManagementModel.search_employees(
        ddo_id=request.args.get('ddo_id', ''),
        query=request.args.get('q', ''),
        limit=safe_int(request.args.get('limit'), 40),
    )
    out = []
    for r in rows:
        out.append({
            'id': r['id'], 'empcode': r['empcode'], 'empname': r['empname'],
            'fk_ddoid': r['fk_ddoid'], 'ddo_name': r['ddo_name'],
            'dept_name': r['dept_name'], 'desg_name': r['desg_name'],
            'gender': r['gender'], 'panno': r['panno'],
        })
    return jsonify(out)


@tax_bp.route('/api/recalculate_tax')
def api_recalculate_tax():
    taxable = safe_float(request.args.get('taxable_income'), 0.0)
    gender = safe_str(request.args.get('gender'), 10) or 'M'
    age = safe_int(request.args.get('age'), 40)
    return jsonify(TaxManagementModel.calculate_slab_tax(taxable, gender=gender, age=age))


# ======================================================================
# 6 TAX MASTERS (FULL CRUD + SEARCH + PAGINATION + EXCEL/PDF EXPORT)
# ======================================================================
@tax_bp.route('/master/<slug>', methods=['GET', 'POST'])
def master_page(slug):
    if slug not in MASTER_TITLES:
        flash('Invalid Tax Master page.', 'danger')
        return redirect(url_for('tax.dashboard'))
    heading = MASTER_TITLES[slug]
    if not _has_tax_page_perm(heading):
        return redirect(url_for('main.index'))

    if request.method == 'POST':
        action = (request.form.get('action') or 'SAVE').strip().upper()
        if action == 'DELETE':
            ok, msg = TaxManagementModel.delete_master(slug, request.form.get('delete_id'))
        else:
            ok, msg = TaxManagementModel.save_master(slug, request.form, session.get('user_id'))
        flash(msg, 'success' if ok else 'danger')
        return redirect(url_for('tax.master_page', slug=slug))

    search = safe_str(request.args.get('q'), 60)
    exp = (request.args.get('export') or '').lower()
    if exp in ('excel', 'pdf'):
        cols, all_rows, _ = TaxManagementModel.get_master_rows(slug, 1, 2000, search)
        vis_cols = [c for c in cols if c]
        data = []
        for idx, r in enumerate(all_rows, 1):
            row_vals = [idx]
            for ci in range(1, len(vis_cols)):
                row_vals.append(r.get(f'col{ci}', ''))
            data.append(row_vals)
        if exp == 'excel':
            return _export_styled_excel(f'{slug}.xlsx', heading, vis_cols, data)
        buf = generate_crystal_pdf(
            title=heading.upper(),
            subtitle='CCS HAU, Hisar — Tax Management Module',
            filters_meta={'Records': len(data)},
            headers=vis_cols, rows=data, landscape_mode=False,
            signature_labels=['Tax Cell', 'Comptroller / DDO'],
        )
        resp = make_response(buf.getvalue())
        resp.headers['Content-Type'] = 'application/pdf'
        resp.headers['Content-Disposition'] = f'inline; filename="{safe_filename(slug)}.pdf"'
        return resp

    page = max(1, safe_int(request.args.get('page'), 1))
    cols, rows, total = TaxManagementModel.get_master_rows(slug, page, 15, search)
    pagination, page_range = _paginate(page, 15, total)
    edit_rec = TaxManagementModel.get_master_record(slug, request.args.get('edit_id')) if request.args.get('edit_id') else None

    return render_template(
        'tax_management/master.html',
        slug=slug, heading=heading, search=search,
        cols=cols, rows=rows, pagination=pagination, page_range=page_range,
        edit_rec=edit_rec or {},
        sections=TaxManagementModel.get_sections() if slug == 'subsections_master' else [],
        ddos=TaxManagementModel.get_ddos() if slug == 'tax_deductor' else [],
        fin_years=TaxManagementModel.get_fin_years() if slug == 'tax_deductor' else [],
        cities=TaxManagementModel.get_cities() if slug == 'prof_tax_slab' else [],
        cfg=TaxManagementModel.get_tax_config() if slug == 'tax_config' else {},
    )


# ======================================================================
# 8 TAX TRANSACTIONS (LIVE PARITY IT PROCESS & MANUAL IT + 6 CRUD SCREENS)
# ======================================================================
def _handle_it_process_tax():
    now = datetime.now()
    filter_keys = (
        'emp_code', 'manual_emp_code', 'emp_name', 'ddo_id', 'loc_id', 'dept_id',
        'desig_id', 'nature_id', 'city_id', 'primary_sort', 'secondary_sort',
        'month', 'year', 'fetch',
    )
    if request.method == 'POST':
        action = (request.form.get('action') or 'VIEW').strip().upper()
        if action == 'RESET':
            return redirect(url_for('tax.txn_page', slug='it_process'))
        args = {k: safe_str(request.form.get(k), 100) for k in filter_keys if k != 'fetch' and safe_str(request.form.get(k), 100)}
        if action == 'PROCESS':
            cnt, msg = HrmsPayrollModel.process_income_tax(
                request.form.getlist('sal_ids'), request.form.get('month'), request.form.get('year')
            )
            flash(msg, 'success' if cnt > 0 else 'danger')
            args['fetch'] = '1'
            return redirect(url_for('tax.txn_page', slug='it_process', **args))
        if action == 'UNPROCESS':
            cnt, msg = HrmsPayrollModel.unprocess_income_tax(
                request.form.getlist('sal_ids'), request.form.get('month'), request.form.get('year')
            )
            flash(msg, 'success' if cnt > 0 else 'danger')
            args['fetch'] = '1'
            return redirect(url_for('tax.txn_page', slug='it_process', **args))
        if not (args.get('ddo_id') and args.get('month') and args.get('year')):
            flash('Please select DDO, Month, and Year.', 'danger')
            return redirect(url_for('tax.txn_page', slug='it_process', **args))
        args['fetch'] = '1'
        return redirect(url_for('tax.txn_page', slug='it_process', **args))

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
    return render_template(
        'payroll/income_tax_process_live.html',
        heading='Income Tax Process',
        filters=filters,
        fetched=fetched,
        processed=processed,
        challan_sub=challan_sub,
        lookups=lookups,
        form_action=url_for('tax.txn_page', slug='it_process'),
        api_depts=url_for('tax.api_departments'),
        api_locs=url_for('tax.api_locations'),
    )


def _handle_manual_it_tax():
    now = datetime.now()
    filter_keys = (
        'emp_code', 'manual_emp_code', 'emp_name', 'controlling_id', 'loc_id', 'ddo_id',
        'desig_id', 'dept_id', 'nature_id', 'fund_id', 'month', 'scheme_group_id',
        'year', 'scheme_code_id', 'fetch',
    )
    if request.method == 'POST':
        action = (request.form.get('action') or 'VIEW').strip().upper()
        if action == 'RESET':
            return redirect(url_for('tax.txn_page', slug='manual_it'))
        args = {k: safe_str(request.form.get(k), 100) for k in filter_keys if k != 'fetch' and safe_str(request.form.get(k), 100)}
        if action == 'RETURN':
            return redirect(url_for('tax.txn_page', slug='manual_it', **args))
        if action == 'SAVE':
            ok, msg = HrmsPayrollModel.save_manual_it_bulk(
                request.form, request.form.get('month'), request.form.get('year')
            )
            flash(msg, 'success' if ok else 'danger')
            args['fetch'] = '1'
            return redirect(url_for('tax.txn_page', slug='manual_it', **args))
        if not (args.get('month') and args.get('year') and args.get('fund_id') and args.get('scheme_group_id') and args.get('scheme_code_id')):
            flash('Please select required fields: Month, Year, Fund Type, Scheme Group, and Scheme.', 'danger')
            return redirect(url_for('tax.txn_page', slug='manual_it', **args))
        args['fetch'] = '1'
        return redirect(url_for('tax.txn_page', slug='manual_it', **args))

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
    return render_template(
        'payroll/manual_income_tax_live.html',
        heading='Manual/Adjustment Income Tax',
        filters=filters,
        fetched=fetched,
        rows=rows,
        lookups=lookups,
        form_action=url_for('tax.txn_page', slug='manual_it'),
        api_ddos=url_for('tax.api_ddos'),
        api_locs=url_for('tax.api_locations'),
        api_depts=url_for('tax.api_departments'),
        api_sgroups=url_for('tax.api_scheme_groups'),
        api_scodes=url_for('tax.api_scheme_codes'),
        api_autofill=url_for('tax.api_employee_autofill'),
    )


@tax_bp.route('/txn/<slug>', methods=['GET', 'POST'])
def txn_page(slug):
    if slug not in TXN_TITLES:
        flash('Invalid Tax Transaction page.', 'danger')
        return redirect(url_for('tax.dashboard'))
    heading = TXN_TITLES[slug]
    if not _has_tax_page_perm(heading):
        return redirect(url_for('main.index'))

    # Exact live-parity screens for Income Tax Process & Manual/Adjustment Income Tax
    if slug == 'it_process':
        return _handle_it_process_tax()
    if slug == 'manual_it':
        return _handle_manual_it_tax()

    if request.method == 'POST':
        action = (request.form.get('action') or 'SAVE').strip().upper()
        if action == 'DELETE':
            ok, msg = TaxManagementModel.delete_transaction(slug, request.form.get('delete_id'))
        else:
            ok, msg = TaxManagementModel.save_transaction(slug, request.form, session.get('user_id'))
        flash(msg, 'success' if ok else 'danger')
        return redirect(url_for('tax.txn_page', slug=slug))

    filters = request.args.to_dict()
    exp = (request.args.get('export') or '').lower()
    if exp in ('excel', 'pdf'):
        cols, all_rows, _ = TaxManagementModel.get_transaction_rows(slug, filters, 1, 2000)
        data = [[idx, r['col1'], r['col2'], r['col3'], r['col4'], r['col5'], r['col6']] for idx, r in enumerate(all_rows, 1)]
        if exp == 'excel':
            return _export_styled_excel(f'tax_{slug}.xlsx', heading, cols, data)
        buf = generate_crystal_pdf(
            title=heading.upper(),
            subtitle='CCS HAU, Hisar — Tax Management Module',
            filters_meta={'Records': len(data)},
            headers=cols, rows=data, landscape_mode=True,
            signature_labels=['Tax Cell', 'Assistant Accounts Officer', 'Comptroller / DDO'],
        )
        resp = make_response(buf.getvalue())
        resp.headers['Content-Type'] = 'application/pdf'
        resp.headers['Content-Disposition'] = f'inline; filename="tax_{safe_filename(slug)}.pdf"'
        return resp

    page = max(1, safe_int(request.args.get('page'), 1))
    cols, rows, total = TaxManagementModel.get_transaction_rows(slug, filters, page, 20)
    pagination, page_range = _paginate(page, 20, total)
    edit_rec = TaxManagementModel.get_transaction_record(slug, request.args.get('edit_id')) if request.args.get('edit_id') else None

    return render_template(
        'tax_management/transaction.html',
        slug=slug, heading=heading, filters=filters,
        cols=cols, rows=rows, pagination=pagination, page_range=page_range,
        edit_rec=edit_rec or {},
        ddos=TaxManagementModel.get_ddos(),
        fin_years=TaxManagementModel.get_fin_years(),
        active_fy=TaxManagementModel.get_active_fin_year(),
        sections=TaxManagementModel.get_sections() if slug == 'chap_vi_doc' else [],
        subsections=TaxManagementModel.get_subsections() if slug == 'chap_vi_doc' else [],
        banks=TaxManagementModel.get_banks() if slug == 'monthly_challan' else [],
        months=[(i, datetime(2026, i, 1).strftime('%B')) for i in range(1, 13)],
        years=list(range(2026, 2014, -1)),
        today_dmy=datetime.now().strftime('%d/%m/%Y'),
    )


# ======================================================================
# REPORT: FORM 16 GENERATION (EXACT LIVE WORKSHEET + SUMMARY PDF/EXCEL)
# ======================================================================
@tax_bp.route('/report/form16', methods=['GET', 'POST'])
def form16_report():
    if not _has_tax_page_perm('Form 16 Generation'):
        return redirect(url_for('main.index'))

    if request.method == 'POST':
        action = (request.form.get('action') or 'SAVE').strip().upper()
        ddo_id = safe_str(request.form.get('ddo_id'), 20)
        fin_id = safe_str(request.form.get('fin_id'), 20)
        emp_code = safe_str(request.form.get('emp_code'), 30)
        if action == 'DELETE':
            ok, msg = TaxManagementModel.delete_form16_calculation(request.form.get('delete_id'))
            flash(msg, 'success' if ok else 'danger')
            return redirect(url_for('tax.form16_report', tab='worksheet', ddo_id=ddo_id, fin_id=fin_id))
        if action == 'SAVE':
            ok, msg = TaxManagementModel.save_form16_calculation(request.form, session.get('user_id'))
            flash(msg, 'success' if ok else 'danger')
            return redirect(url_for('tax.form16_report', tab='worksheet', ddo_id=ddo_id, fin_id=fin_id, emp_code=emp_code, show='1'))
        return redirect(url_for('tax.form16_report', tab='worksheet'))

    tab = (request.args.get('tab') or 'worksheet').strip().lower()
    if tab not in ('worksheet', 'summary'):
        tab = 'worksheet'

    # Individual Form 16 PDF download (by saved transcode OR by emp_code + fin_id)
    print_tc = safe_str(request.args.get('print_tc'), 30)
    print_emp = safe_str(request.args.get('print_emp'), 30)
    if print_tc or print_emp:
        fin_id = safe_str(request.args.get('fin_id'), 20)
        emp_key = print_emp
        if print_tc:
            row = DB.fetch_one("SELECT fk_empid, fk_finid FROM SAL_Icometaxcalaculation_Mst WHERE pk_transcode = ?", [print_tc])
            if row:
                emp_key = row['fk_empid']
                fin_id = row['fk_finid']
        f16 = TaxManagementModel.get_form16_employee_data(emp_key, fin_id)
        if not f16:
            flash('Employee not found for Form 16 PDF.', 'danger')
            return redirect(url_for('tax.form16_report'))
        buf = _build_form16_individual_pdf(f16)
        fname = safe_filename(f"Form16_{f16['emp']['empcode']}_{f16['fy']['name']}.pdf")
        resp = make_response(buf.getvalue())
        resp.headers['Content-Type'] = 'application/pdf'
        resp.headers['Content-Disposition'] = f'inline; filename="{fname}"'
        return resp

    # Tab 2 exports: DDO-Wise Annual Form 16 Summary PDF / Excel
    filters = request.args.to_dict()
    yr = safe_int(filters.get('year'), 2025)
    filters.setdefault('year', str(yr))
    exp = (request.args.get('export') or '').lower()
    if exp in ('pdf', 'excel'):
        rows = TaxManagementModel.get_form16_summary(filters)
        headers = ['S.No.', 'Emp Code', 'Employee Name', 'Department', 'Designation', 'PAN', 'Months', 'Income Tax', 'Surcharge/Cess', 'Total Tax Paid']
        data = [
            [i, r['emp_code'], r['emp_name'], r['dept_name'], r['desg_name'], r['pan_no'],
             r['months_cnt'], f"{float(r['it_paid'] or 0):,.2f}", f"{float(r['cess_paid'] or 0):,.2f}", f"{float(r['total_tax'] or 0):,.2f}"]
            for i, r in enumerate(rows, 1)
        ]
        if exp == 'excel':
            return _export_styled_excel(
                f'Form16_Summary_FY_{yr}_{yr+1}.xlsx',
                f'FORM 16 — ANNUAL INCOME TAX DEDUCTION STATEMENT (FY {yr}-{yr+1})',
                headers, data,
            )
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

    # Default DDO from user's selected location
    ddo_id = safe_str(request.args.get('ddo_id'), 20)
    if not ddo_id and not request.args.get('view'):
        sel_loc = safe_str(session.get('selected_loc'), 25)
        if sel_loc:
            ddo_id = safe_str(
                DB.fetch_scalar("SELECT TOP 1 fk_ddoid FROM DDO_Loc_Mapping WHERE fk_locid = ? ORDER BY pk_mapid", [sel_loc]) or '',
                20,
            )
    active_fy = TaxManagementModel.get_active_fin_year()
    fin_id = safe_str(request.args.get('fin_id'), 20) or active_fy['id']
    sel_fy = TaxManagementModel.get_fin_year_by_id(fin_id)
    emp_code = safe_str(request.args.get('emp_code'), 30)
    show_ws = (request.args.get('show') == '1' and bool(emp_code))
    ws_data = TaxManagementModel.get_form16_employee_data(emp_code, fin_id) if show_ws else None
    if show_ws and not ws_data:
        flash(f'No employee found matching "{emp_code}".', 'danger')

    saved_list = TaxManagementModel.get_saved_form16_list(ddo_id=ddo_id if tab == 'worksheet' else '', fin_id=fin_id)
    viewed = (tab == 'summary' and request.args.get('view') == '1')
    summary_rows = TaxManagementModel.get_form16_summary(filters) if viewed else []

    return render_template(
        'tax_management/form16.html',
        heading='Form 16 Generation',
        tab=tab,
        ddo_id=ddo_id,
        fin_id=fin_id,
        sel_fy=sel_fy,
        emp_code=emp_code,
        ws=ws_data,
        saved_list=saved_list,
        filters=filters,
        viewed=viewed,
        rows=summary_rows,
        ddos=TaxManagementModel.get_ddos(),
        fin_years=TaxManagementModel.get_fin_years(),
        years=list(range(2026, 2015, -1)),
        today_dmy=datetime.now().strftime('%d/%m/%Y'),
    )
