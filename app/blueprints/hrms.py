from flask import Blueprint, render_template, request, redirect, url_for, session, flash, make_response, abort, jsonify
from app.db import DB
from app.models import NavModel, EmployeeModel, EmployeePortalModel, LoanModel, PayrollModel, IncomeTaxModel, PropertyReturnModel
from app.models.portal_ext import PortalExtModel
from app.utils import get_pagination, clean_json_data, number_to_words
from app.security import (
    safe_excel_cell,
    safe_float,
    safe_int,
    safe_str,
    safe_date_iso,
    safe_filename,
    resolve_portal_emp_id,
    resolve_scoped_emp_id,
    is_record_owner,
    is_portal_admin,
)
import math
import io
import os
from datetime import datetime
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4, landscape
from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle
from reportlab.lib.enums import TA_CENTER, TA_LEFT, TA_RIGHT
from reportlab.lib.units import inch
from reportlab.platypus import SimpleDocTemplate, Table, TableStyle, Paragraph, Spacer, Image

from app.report_engine import generate_salary_slips_batch_pdf, generate_crystal_pdf

hrms_bp = Blueprint('hrms', __name__)


def _check_portal_permission(page_caption):
    """Verify the logged-in user holds AllowView for this Employee Portal page."""
    uid = session.get('user_id')
    if not uid:
        return False
    if NavModel._is_super_admin(uid):
        return True
    loc_id = session.get('selected_loc') or session.get('default_loc') or ''
    perm = NavModel.check_permission(uid, loc_id, page_caption)
    return bool(perm and perm.get('AllowView'))


def _require_portal_page(page_caption):
    """Combined auth + linked emp_id + role/user page permission guard."""
    if 'user_id' not in session:
        return None, redirect(url_for('auth.login'))
    emp_id = session.get('emp_id')
    if not emp_id:
        flash("Employee record not linked.", "warning")
        return None, redirect(url_for('main.index'))
    if page_caption and not _check_portal_permission(page_caption):
        flash(f"You do not have permission to access {page_caption}.", "danger")
        return None, redirect(url_for('main.index'))
    return emp_id, None


def _active_fin_id():
    fy = DB.fetch_one("SELECT TOP 1 pk_finid FROM SAL_Financial_Year WHERE active = 'Y' ORDER BY date1 DESC")
    if fy and fy.get('pk_finid'):
        return fy['pk_finid']
    latest = DB.fetch_one("SELECT TOP 1 pk_finid FROM SAL_Financial_Year ORDER BY date1 DESC")
    return latest['pk_finid'] if latest else 'CO-18'


@hrms_bp.before_request
def ensure_module():
    if 'user_id' in session:
        session['current_module_id'] = 63  # Employee Portal Module
        session['ui_mode'] = 'portal'
        resolve_portal_emp_id()


# ==============================================================================
# MY PROFILE
# ==============================================================================

@hrms_bp.route('/portal')
def employee_portal():
    if 'user_id' not in session:
        return redirect(url_for('auth.login'))
    emp_id = session.get('emp_id')
    if not emp_id:
        flash("Employee profile is not linked to this account.", "warning")
        return redirect(url_for('main.index'))

    profile = EmployeePortalModel.get_full_profile(emp_id)
    return render_template('hrms/employee_details.html', p=profile)


# ==============================================================================
# PORTAL SALARY SLIP (STAYS IN EMPLOYEE PORTAL SIDEBAR MODE)
# ==============================================================================

@hrms_bp.route('/salary_slip', methods=['GET', 'POST'])
def salary_slip():
    if 'user_id' not in session:
        return redirect(url_for('auth.login'))
    emp_id = resolve_portal_emp_id() or session.get('emp_id')

    if request.method == 'POST':
        month = safe_int(request.form.get('month'), 0, 1, 12)
        year = safe_int(request.form.get('year'), 0, 1985, 2100)
        report_type = (safe_str(request.form.get('report_type'), 2) or 'R').upper()
        if not month or not year:
            flash("Please select a valid Month and Year.", "warning")
            return redirect(url_for('hrms.salary_slip'))
        return redirect(url_for('hrms.download_salary_slip', month=month, year=year, report_type=report_type))

    report_type = (safe_str(request.args.get('report_type'), 2) or 'R').upper()
    months = [
        {'id': i, 'name': n}
        for i, n in enumerate([
            "", "JANUARY", "FEBRUARY", "MARCH", "APRIL", "MAY", "JUNE",
            "JULY", "AUGUST", "SEPTEMBER", "OCTOBER", "NOVEMBER", "DECEMBER"
        ]) if i > 0
    ]
    years = list(range(max(datetime.now().year + 1, 2027), 1984, -1))
    return render_template(
        'hrms/salary_slip.html',
        months=months,
        years=years,
        report_type=report_type,
        has_emp=bool(emp_id),
    )


@hrms_bp.route('/api/salary_slip_check')
def salary_slip_check_api():
    if 'user_id' not in session:
        return jsonify({'found': False, 'message': 'Unauthorized'}), 401
    emp_id = resolve_portal_emp_id() or session.get('emp_id')
    month = safe_int(request.args.get('month'), 0, 1, 12)
    year = safe_int(request.args.get('year'), 0, 1985, 2100)
    report_type = (safe_str(request.args.get('report_type'), 2) or 'R').upper()
    if not emp_id or not month or not year:
        return jsonify({'found': False, 'message': 'No Record Found!'})

    if report_type == 'S':
        sal_row = DB.fetch_one(
            """SELECT TOP 1 pk_salid FROM SAL_Salary_Master
               WHERE fk_empid = ? AND fk_monthId = ? AND fk_yearId = ?
                 AND ISNULL(stopsalary, 'N') = 'Y'
               ORDER BY pk_salid DESC""",
            [emp_id, int(month), int(year)]
        )
    else:
        sal_row = DB.fetch_one(
            """SELECT TOP 1 pk_salid FROM SAL_Salary_Master
               WHERE fk_empid = ? AND fk_monthId = ? AND fk_yearId = ?
               ORDER BY pk_salid DESC""",
            [emp_id, int(month), int(year)]
        )
    if not sal_row:
        return jsonify({'found': False, 'message': 'No Record Found!'})

    return jsonify({
        'found': True,
        'url': url_for('hrms.download_salary_slip', month=month, year=year, report_type=report_type),
    })


@hrms_bp.route('/salary_slip/download')
def download_salary_slip():
    if 'user_id' not in session:
        return redirect(url_for('auth.login'))
    emp_id = resolve_portal_emp_id() or session.get('emp_id')
    month = safe_int(request.args.get('month'), 0, 1, 12)
    year = safe_int(request.args.get('year'), 0, 1985, 2100)
    report_type = (safe_str(request.args.get('report_type'), 2) or 'R').upper()

    if not emp_id or not month or not year:
        flash("No Record Found!", "warning")
        return redirect(url_for('hrms.salary_slip'))

    if report_type == 'S':
        sal_row = DB.fetch_one(
            """SELECT TOP 1 pk_salid FROM SAL_Salary_Master
               WHERE fk_empid = ? AND fk_monthId = ? AND fk_yearId = ?
                 AND (ISNULL(stopsalary, 'N') = 'Y')
               ORDER BY pk_salid DESC""",
            [emp_id, int(month), int(year)]
        )
    else:
        sal_row = DB.fetch_one(
            """SELECT TOP 1 pk_salid FROM SAL_Salary_Master
               WHERE fk_empid = ? AND fk_monthId = ? AND fk_yearId = ?
               ORDER BY pk_salid DESC""",
            [emp_id, int(month), int(year)]
        )

    if not sal_row:
        flash("No Record Found!", "warning")
        return redirect(url_for('hrms.salary_slip'))

    mst, earnings, deductions = PayrollModel.get_employee_salary_slip(sal_row['pk_salid'])
    if not mst:
        flash("No Record Found!", "warning")
        return redirect(url_for('hrms.salary_slip'))

    slip_payload = {
        'mst': mst,
        'earnings': earnings,
        'deductions': deductions,
        'loans': mst.get('loans') or [],
    }

    pdf_buf = generate_salary_slips_batch_pdf([slip_payload], title='MONTHLY SALARY SLIP')
    fname = safe_filename(f"Salary_Slip_{mst.get('empcode')}_{month}_{year}.pdf", default="Salary_Slip.pdf", ext=".pdf")
    response = make_response(pdf_buf.getvalue())
    response.headers['Content-Type'] = 'application/pdf'
    response.headers['Content-Disposition'] = f'inline; filename="{fname}"'
    return response


# ==============================================================================
# GPF / CPF / NPS DETAILS
# ==============================================================================

@hrms_bp.route('/gpf_details')
def gpf_details():
    if 'user_id' not in session:
        return redirect(url_for('auth.login'))
    emp_id = session.get('emp_id')
    if not emp_id:
        flash("Employee record not linked.", "warning")
        return redirect(url_for('main.index'))

    fin_id = safe_str(request.args.get('fin_year'), 20) or None
    gpf_data = EmployeePortalModel.get_gpf_details(emp_id, fin_id)
    fin_years = NavModel.get_all_fin_years()
    eff_fin_id = fin_id or (gpf_data['header'].get('pk_finid') if gpf_data and gpf_data.get('header') else None)
    return render_template('hrms/gpf_details.html', gpf=gpf_data, fin_years=fin_years, selected_fin_id=eff_fin_id)


@hrms_bp.route('/print_gpf_statement')
def print_gpf_statement():
    if 'user_id' not in session:
        return redirect(url_for('auth.login'))
    emp_id = session.get('emp_id')
    if not emp_id:
        return "Employee not found", 404

    fin_id = safe_str(request.args.get('fin_year'), 20) or None
    gpf_data = EmployeePortalModel.get_gpf_details(emp_id, fin_id)
    if not gpf_data:
        return "No GPF records found", 404

    import os
    from flask import current_app
    from xml.sax.saxutils import escape as xml_escape
    from reportlab.lib import colors
    from reportlab.lib.pagesizes import A4, landscape
    from reportlab.lib.styles import ParagraphStyle
    from reportlab.lib.enums import TA_CENTER, TA_LEFT, TA_RIGHT
    from reportlab.platypus import SimpleDocTemplate, Table, TableStyle, Paragraph, Spacer, Image

    h = gpf_data['header']
    if h.get('fy_start_year') and h.get('fy_end_year'):
        year_str = f"{h['fy_start_year']} - {h['fy_end_year']}"
    elif h.get('fy_name') and '-' in str(h['fy_name']):
        p1, p2 = str(h['fy_name']).split('-', 1)
        year_str = f"{p1.strip()} - {p2.strip()}"
    elif h.get('Lyear'):
        year_str = f"{int(h['Lyear']) - 1} - {h['Lyear']}"
    else:
        year_str = ""

    now = datetime.now()
    date_str = now.strftime('%d/%m/%Y')
    time_str = now.strftime('%I:%M:%S%p').lstrip('0')

    buf = io.BytesIO()
    doc = SimpleDocTemplate(
        buf,
        pagesize=landscape(A4),
        leftMargin=18,
        rightMargin=18,
        topMargin=14,
        bottomMargin=16,
        title='STATEMENT OF GPF/CPF',
    )

    s_uni = ParagraphStyle('gpf_uni', fontName='Helvetica-Bold', fontSize=11.5, leading=14, alignment=TA_CENTER, textColor=colors.black)
    s_sub = ParagraphStyle('gpf_sub', fontName='Helvetica-Bold', fontSize=9.5, leading=13, alignment=TA_CENTER, textColor=colors.black)
    s_dt_lbl = ParagraphStyle('gpf_dtl', fontName='Helvetica-Bold', fontSize=7.5, leading=11, alignment=TA_RIGHT, textColor=colors.black)
    s_dt_val = ParagraphStyle('gpf_dtv', fontName='Helvetica-Oblique', fontSize=7.5, leading=11, alignment=TA_LEFT, textColor=colors.black)
    s_meta = ParagraphStyle('gpf_meta', fontName='Helvetica', fontSize=8.5, leading=13, alignment=TA_LEFT, textColor=colors.black)
    s_th = ParagraphStyle('gpf_th', fontName='Helvetica-Bold', fontSize=8.0, leading=10, alignment=TA_CENTER, textColor=colors.black)
    s_th_sm = ParagraphStyle('gpf_th_sm', fontName='Helvetica-Bold', fontSize=7.4, leading=9.5, alignment=TA_CENTER, textColor=colors.black)
    s_th_left = ParagraphStyle('gpf_th_l', fontName='Helvetica-Bold', fontSize=7.8, leading=10, alignment=TA_LEFT, textColor=colors.black)
    s_td_c = ParagraphStyle('gpf_tdc', fontName='Helvetica', fontSize=8.2, leading=10.5, alignment=TA_CENTER, textColor=colors.black)
    s_td_m = ParagraphStyle('gpf_tdm', fontName='Helvetica-Bold', fontSize=7.2, leading=9.2, alignment=TA_CENTER, textColor=colors.black)
    s_td_r = ParagraphStyle('gpf_tdr', fontName='Helvetica', fontSize=8.2, leading=10.5, alignment=TA_RIGHT, textColor=colors.black)
    s_tot_c = ParagraphStyle('gpf_totc', fontName='Helvetica-Bold', fontSize=8.5, leading=11, alignment=TA_CENTER, textColor=colors.black)
    s_tot_r = ParagraphStyle('gpf_totr', fontName='Helvetica-Bold', fontSize=8.2, leading=11, alignment=TA_RIGHT, textColor=colors.black)

    story = []

    # 1. Top University Header (Logo | Title + Subtitle | Date & Time)
    logo_path = os.path.join(current_app.root_path, 'static', 'images', 'logo.png')
    logo_el = Image(logo_path, width=52, height=52) if os.path.exists(logo_path) else Paragraph('', s_meta)

    title_block = Table(
        [
            [Paragraph('CHAUDHARY CHARAN SINGH HARYANA AGRICULTURAL UNIVERSITY, HISAR', s_uni)],
            [Spacer(1, 4)],
            [Paragraph('STATEMENT OF GPF/CPF', s_sub)],
        ],
        colWidths=[578],
    )
    title_block.setStyle(TableStyle([
        ('LEFTPADDING', (0, 0), (-1, -1), 0),
        ('RIGHTPADDING', (0, 0), (-1, -1), 0),
        ('TOPPADDING', (0, 0), (-1, -1), 2),
        ('BOTTOMPADDING', (0, 0), (-1, -1), 0),
    ]))

    dt_table = Table(
        [
            [Paragraph('Date:', s_dt_lbl), Paragraph(xml_escape(date_str), s_dt_val)],
            [Paragraph('Time:', s_dt_lbl), Paragraph(xml_escape(time_str), s_dt_val)],
        ],
        colWidths=[32, 68],
    )
    dt_table.setStyle(TableStyle([
        ('LEFTPADDING', (0, 0), (-1, -1), 2),
        ('RIGHTPADDING', (0, 0), (-1, -1), 2),
        ('TOPPADDING', (0, 0), (-1, -1), 1),
        ('BOTTOMPADDING', (0, 0), (-1, -1), 1),
        ('VALIGN', (0, 0), (-1, -1), 'TOP'),
    ]))

    hdr_tbl = Table([[logo_el, title_block, dt_table]], colWidths=[66, 578, 108])
    hdr_tbl.setStyle(TableStyle([
        ('VALIGN', (0, 0), (-1, -1), 'TOP'),
        ('LEFTPADDING', (0, 0), (-1, -1), 0),
        ('RIGHTPADDING', (0, 0), (-1, -1), 0),
        ('TOPPADDING', (0, 0), (-1, -1), 0),
        ('BOTTOMPADDING', (0, 0), (-1, -1), 0),
    ]))
    story.append(hdr_tbl)
    story.append(Spacer(1, 6))

    # 2. Subscriber Metadata Block
    emp_code = xml_escape(str(h.get('empcode') or '').strip())
    emp_name = xml_escape(str(h.get('empname') or '').strip())
    desg_str = xml_escape(str(h.get('designation') or '').strip())
    dept_str = xml_escape(str(h.get('department') or '').strip())
    pfno_str = xml_escape(str(h.get('gpfno') or '').strip())
    yr_esc = xml_escape(year_str)

    subscriber_disp = f"[ {emp_code} ] {emp_name}" if emp_code else emp_name
    meta_tbl = Table(
        [
            [Paragraph(f"<b>NAME OF THE SUBSCRIBER :</b>&nbsp;&nbsp;{subscriber_disp}", s_meta), ''],
            [Paragraph(f"<b>DESIGNATION :</b>&nbsp;&nbsp;{desg_str}", s_meta), ''],
            [
                Paragraph(f"<b>DEPARTMENT:</b>&nbsp;&nbsp;&nbsp;&nbsp;{dept_str}", s_meta),
                Paragraph(f"<b>YEAR :</b>&nbsp;&nbsp;{yr_esc}", s_meta),
            ],
            [Paragraph(f"<b>PFNO :</b>&nbsp;&nbsp;&nbsp;{pfno_str}", s_meta), ''],
        ],
        colWidths=[290, 462],
    )
    meta_tbl.setStyle(TableStyle([
        ('SPAN', (0, 0), (1, 0)),
        ('SPAN', (0, 1), (1, 1)),
        ('SPAN', (0, 3), (1, 3)),
        ('LEFTPADDING', (0, 0), (-1, -1), 2),
        ('RIGHTPADDING', (0, 0), (-1, -1), 2),
        ('TOPPADDING', (0, 0), (-1, -1), 2),
        ('BOTTOMPADDING', (0, 0), (-1, -1), 2),
        ('VALIGN', (0, 0), (-1, -1), 'MIDDLE'),
    ]))
    story.append(meta_tbl)
    story.append(Spacer(1, 6))

    # 3. Main 11-Column GPF/CPF Statement Table (Exact 3-Row Grouped Header)
    # Total width: 752 pt (clean landscape layout with Subscription(SUB) on a single line)
    col_widths = [34, 66, 76, 82, 54, 60, 56, 70, 100, 74, 80]

    table_data = [
        [
            Paragraph('S. No.', s_th),
            Paragraph('Months', s_th),
            Paragraph('Opening Balance', s_th),
            Paragraph('Contribution', s_th),
            '', '', '', '',
            Paragraph('Refundable / Non<br/>Refundable Employee', s_th_left),
            Paragraph('Interest', s_th),
            Paragraph('Closing Balance', s_th),
        ],
        [
            '', '',
            Paragraph('Employee', s_th),
            Paragraph('Employee', s_th),
            '', '', '', '',
            '',
            Paragraph('Employee', s_th),
            Paragraph('Employee', s_th),
        ],
        [
            '', '', '',
            Paragraph('Subscription(SUB)', s_th_sm),
            Paragraph('Optional', s_th_sm),
            Paragraph('Recovery', s_th_sm),
            Paragraph('Arrear', s_th_sm),
            Paragraph('Total', s_th_sm),
            '', '', '',
        ],
    ]

    totals = {'sub': 0.0, 'opt': 0.0, 'rec': 0.0, 'arr': 0.0, 'tot': 0.0, 'wit': 0.0, 'int': 0.0}
    last_closing = float(h.get('OpeningBalance') or 0)

    for i, r in enumerate(gpf_data['grid'], 1):
        op_bal = float(r.get('op_bal') or 0)
        sub = float(r.get('sub') or 0)
        opt = float(r.get('opt') or 0)
        rec = float(r.get('recovery') or 0)
        arr = float(r.get('arrear') or 0)
        tot = float(r.get('total') or 0)
        wit = float(r.get('withdrawal') or 0)
        int_amt = float(r.get('interest') or 0)
        closing = float(r.get('closing')) if r.get('closing') is not None else (op_bal + tot - wit + int_amt)

        table_data.append([
            Paragraph(str(i), s_td_c),
            Paragraph(xml_escape(str(r.get('month') or '')), s_td_m),
            Paragraph(f"{op_bal:.2f}", s_td_r),
            Paragraph(f"{sub:.2f}", s_td_r),
            Paragraph(f"{opt:.2f}", s_td_r),
            Paragraph(f"{rec:.2f}", s_td_r),
            Paragraph(f"{arr:.2f}", s_td_r),
            Paragraph(f"{tot:.2f}", s_td_r),
            Paragraph(f"{wit:.2f}", s_td_r),
            Paragraph(f"{int_amt:.2f}", s_td_r),
            Paragraph(f"{closing:.2f}", s_td_r),
        ])
        totals['sub'] += sub
        totals['opt'] += opt
        totals['rec'] += rec
        totals['arr'] += arr
        totals['tot'] += tot
        totals['wit'] += wit
        totals['int'] += int_amt
        last_closing = closing

    # Final Total Row
    table_data.append([
        Paragraph('Total', s_tot_c),
        '',
        '',
        Paragraph(f"{totals['sub']:.2f}", s_tot_r),
        Paragraph(f"{totals['opt']:.2f}", s_tot_r),
        Paragraph(f"{totals['rec']:.2f}", s_tot_r),
        Paragraph(f"{totals['arr']:.2f}", s_tot_r),
        Paragraph(f"{totals['tot']:.2f}", s_tot_r),
        Paragraph(f"{totals['wit']:.2f}", s_tot_r),
        Paragraph(f"{totals['int']:.2f}", s_tot_r),
        Paragraph(f"{last_closing:,.2f}", s_tot_r),
    ])

    last_idx = len(table_data) - 1
    grid_tbl = Table(table_data, colWidths=col_widths, repeatRows=3)
    grid_tbl.setStyle(TableStyle([
        # Header spans
        ('SPAN', (0, 0), (0, 2)),
        ('SPAN', (1, 0), (1, 2)),
        ('SPAN', (2, 1), (2, 2)),
        ('SPAN', (3, 0), (7, 0)),
        ('SPAN', (3, 1), (7, 1)),
        ('SPAN', (8, 0), (8, 2)),
        ('SPAN', (9, 1), (9, 2)),
        ('SPAN', (10, 1), (10, 2)),
        # Total row span
        ('SPAN', (0, last_idx), (1, last_idx)),
        # Crisp black borders matching live Crystal Report
        ('GRID', (0, 0), (-1, -1), 0.75, colors.black),
        ('BOX', (0, 0), (-1, -1), 0.9, colors.black),
        # Vertical alignment & padding
        ('VALIGN', (0, 0), (-1, 2), 'MIDDLE'),
        ('VALIGN', (8, 0), (8, 2), 'TOP'),
        ('VALIGN', (0, 3), (-1, -1), 'MIDDLE'),
        ('LEFTPADDING', (0, 0), (-1, -1), 3),
        ('RIGHTPADDING', (0, 0), (-1, -1), 4),
        ('TOPPADDING', (0, 0), (-1, 2), 3),
        ('BOTTOMPADDING', (0, 0), (-1, 2), 3),
        ('TOPPADDING', (0, 3), (-1, -1), 5),
        ('BOTTOMPADDING', (0, 3), (-1, -1), 5),
        # Keep Refundable/Non-Refundable header neat
        ('TOPPADDING', (8, 0), (8, 2), 5),
        ('LEFTPADDING', (8, 0), (8, 2), 4),
    ]))
    story.append(grid_tbl)

    doc.build(story)
    buf.seek(0)

    fname = safe_filename(f"GPF_Statement_{h.get('empcode', 'EMP')}.pdf", default="GPF_Statement.pdf", ext=".pdf")
    response = make_response(buf.getvalue())
    response.headers['Content-Type'] = 'application/pdf'
    response.headers['Content-Disposition'] = f'inline; filename="{fname}"'
    response.headers['Cache-Control'] = 'no-store, no-cache, must-revalidate, private, max-age=0'
    return response


# ==============================================================================
# LOAN APPLY & LOAN APPLICATION PDF
# ==============================================================================

@hrms_bp.route('/loan_apply', methods=['GET', 'POST'])
def loan_apply():
    if 'user_id' not in session:
        return redirect(url_for('auth.login'))
    emp_id = session.get('emp_id')
    user_id = session['user_id']
    if not emp_id:
        flash("Employee record not linked.", "warning")
        return redirect(url_for('main.index'))

    if request.method == 'POST':
        action = request.form.get('action')
        if action == 'DELETE':
            apply_id = safe_str(request.form.get('apply_id'), 40)
            if LoanModel.delete_loan(apply_id, emp_id):
                flash("Loan application deleted.", "success")
            else:
                flash("Failed to delete application.", "danger")
            return redirect(url_for('hrms.loan_apply'))

        try:
            LoanModel.apply_loan(request.form, emp_id, user_id)
            flash("Loan application submitted successfully.", "success")
        except ValueError as ve:
            flash(str(ve), "warning")
        except Exception:
            flash("Unable to submit loan application. Please verify your inputs.", "danger")
        return redirect(url_for('hrms.loan_apply'))

    page = safe_int(request.args.get('page'), 1, 1, 1000)
    pagination, sql_limit = get_pagination('SAL_LoanApply_Mst A', page, order_by="ORDER BY A.dated DESC")
    total_emp_loans = DB.fetch_scalar("SELECT COUNT(*) FROM SAL_LoanApply_Mst WHERE fk_empid = ?", [emp_id]) or 0
    pagination['total'] = total_emp_loans
    pagination['total_pages'] = max(1, math.ceil(total_emp_loans / pagination['per_page']))

    loan_types = LoanModel.get_loan_types()
    natures = LoanModel.get_loan_natures()
    purposes = LoanModel.get_loan_purposes()
    history = LoanModel.get_loan_history(emp_id, sql_limit)
    emp_details = LoanModel.get_employee_loan_details(emp_id)
    from app.models.leave import LeaveModel
    ro = LeaveModel.get_reporting_officer(emp_id)
    edit_id = safe_str(request.args.get('edit_id'), 40)
    edit_loan = None
    if edit_id:
        cand = LoanModel.get_loan_application(edit_id)
        if cand and str(cand.get('fk_empid')) == str(emp_id):
            edit_loan = cand
    today = datetime.now().strftime('%d/%m/%Y')

    return render_template(
        'hrms/loan_apply.html',
        types=loan_types,
        natures=natures,
        purposes=purposes,
        history=history,
        e=emp_details,
        ro=ro,
        edit_loan=edit_loan,
        today=today,
        pagination=pagination,
    )


@hrms_bp.route('/loan_report/<apply_id>')
def download_loan_report(apply_id):
    if 'user_id' not in session:
        return redirect(url_for('auth.login'))

    loan = LoanModel.get_loan_application(safe_str(apply_id, 40))
    if not loan:
        return "Record not found", 404
    if not is_record_owner(loan.get('fk_empid'), allow_admin=True):
        return "Access denied", 403

    target_emp_id = loan['fk_empid']
    emp_details = LoanModel.get_employee_loan_details(target_emp_id) or {}
    dated_str = loan['dated'].strftime('%d/%m/%Y') if hasattr(loan.get('dated'), 'strftime') else str(loan.get('dated') or '-')
    loan_type = DB.fetch_scalar("SELECT description FROM SAL_Head_Mst WHERE pk_headid = ?", [loan.get('fk_headid')]) or '-'
    loan_nature = DB.fetch_scalar("SELECT loanNature FROM SAL_LoanNature_Mst WHERE pk_lnatureid = ?", [loan.get('fk_lnatureid')]) or '-'

    rows = [
        ['1', 'Employee Name', emp_details.get('empname') or '-'],
        ['2', 'Employee Code', emp_details.get('empcode') or '-'],
        ['3', 'Designation', emp_details.get('designation') or '-'],
        ['4', 'Department', emp_details.get('dept_name') or '-'],
        ['5', 'Loan / Advance Type', loan_type],
        ['6', 'Loan / Advance Nature', loan_nature],
        ['7', 'Loan Purpose', str(loan.get('LoanPurpose') or '-')],
        ['8', 'Requested Amount', f"Rs. {float(loan.get('amount') or 0):,.2f}"],
        ['9', 'Application Date', dated_str],
        ['10', 'Remarks', str(loan.get('remarks') or '-')],
    ]
    pdf_buf = generate_crystal_pdf(
        title='LOAN / ADVANCE APPLICATION FORM',
        subtitle=f"APPLICATION REF : {loan.get('applyno') or apply_id}",
        headers=['S.No.', 'Particulars', 'Details'],
        rows=rows,
        landscape_mode=False,
        page_size='A4',
        col_width_ratios=[0.10, 0.35, 0.55],
        signature_labels=[f"Applicant ({emp_details.get('empname') or ''})", 'Head of Department / Controlling Officer', 'Comptroller / Accounts Officer'],
    )
    fname = safe_filename(f"Loan_Application_{apply_id}.pdf", default="Loan_Application.pdf", ext=".pdf")
    response = make_response(pdf_buf.getvalue())
    response.headers['Content-Type'] = 'application/pdf'
    response.headers['Content-Disposition'] = f'inline; filename="{fname}"'
    return response


# ==============================================================================
# INCOME TAX CERTIFICATE & EXCEL EXPORT (OWASP FORMULA-INJECTION SAFE)
# ==============================================================================

@hrms_bp.route('/income_tax_cert', methods=['GET', 'POST'])
def income_tax_cert():
    if 'user_id' not in session:
        return redirect(url_for('auth.login'))
    emp_id = session.get('emp_id')
    if not emp_id:
        flash("Employee record not linked.", "warning")
        return redirect(url_for('main.index'))

    fin_years = NavModel.get_all_fin_years()
    selected_fin_id = safe_str(request.form.get('fin_year') or request.args.get('fin_year'), 20)
    if not selected_fin_id:
        selected_fin_id = _active_fin_id()

    month_names = {
        1: 'January', 2: 'February', 3: 'March', 4: 'April', 5: 'May', 6: 'June',
        7: 'July', 8: 'August', 9: 'September', 10: 'October', 11: 'November', 12: 'December'
    }

    data = None
    old_regime = None
    new_regime = None
    profile = EmployeePortalModel.get_full_profile(emp_id)

    selected_fy_obj = next((f for f in fin_years if str(f['id']) == str(selected_fin_id)), None)
    fy_label = selected_fy_obj['name'] if selected_fy_obj else '2025-2026'
    fy_parts = fy_label.split('-')
    start_yr = fy_parts[0].strip() if len(fy_parts) >= 2 else '2025'
    end_yr = fy_parts[1].strip() if len(fy_parts) >= 2 else '2026'

    if selected_fin_id:
        data = PayrollModel.get_it_certificate_data(emp_id, selected_fin_id)
        if data:
            start_yr = str(data.get('start_year') or start_yr)
            end_yr = str(data.get('end_year') or end_yr)
            fy_label = data.get('fy_name') or fy_label
            for row in data['statement']:
                if not row.get('is_arrear'):
                    m_no = safe_int(row.get('month_no'), 1, 1, 12)
                    row['period'] = f"{month_names.get(m_no, 'Month')}-{row.get('year_no', '')}"
                row['total'] = float(row.get('basic_pay') or 0) + float(row.get('da') or 0) + float(row.get('hra') or 0) + float(row.get('fma') or 0)

            gross_annual = sum(float(s.get('gross_total') or 0) for s in data['statement'])
            total_it_paid = sum(float(s.get('it_paid') or 0) for s in data['statement'])
            total_gpf = sum(float(s.get('gpf_sub') or 0) for s in data['statement'])
            total_gis = sum(float(s.get('gslis') or 0) for s in data['statement'])

            # NEW REGIME (FY 2025-26)
            std_deduction_new = 75000.0
            taxable_new = max(0.0, gross_annual - std_deduction_new)
            new_slabs = [
                {'LowerLimit': 0, 'UpperLimit': 400000, 'Tax_Percent': 0},
                {'LowerLimit': 400000, 'UpperLimit': 800000, 'Tax_Percent': 5},
                {'LowerLimit': 800000, 'UpperLimit': 1200000, 'Tax_Percent': 10},
                {'LowerLimit': 1200000, 'UpperLimit': 1600000, 'Tax_Percent': 15},
                {'LowerLimit': 1600000, 'UpperLimit': 2000000, 'Tax_Percent': 20},
                {'LowerLimit': 2000000, 'UpperLimit': 2400000, 'Tax_Percent': 25},
                {'LowerLimit': 2400000, 'UpperLimit': 99999999, 'Tax_Percent': 30}
            ]
            if taxable_new <= 1200000:
                new_tax = 0.0
            else:
                new_tax, _ = PayrollModel.calculate_tax(taxable_new, new_slabs)

            new_regime = {
                'gross': gross_annual, 'std_deduction': std_deduction_new, 'taxable': taxable_new,
                'it_only': new_tax, 'cess': new_tax * 0.04, 'total_tax': new_tax * 1.04,
                'it_paid': total_it_paid, 'balance': (new_tax * 1.04) - total_it_paid
            }

            # OLD REGIME
            std_deduction_old = 50000.0
            ded_80c = min(150000.0, total_gpf + total_gis)
            taxable_old = max(0.0, gross_annual - std_deduction_old - ded_80c)
            old_slabs = [
                {'LowerLimit': 0, 'UpperLimit': 250000, 'Tax_Percent': 0},
                {'LowerLimit': 250000, 'UpperLimit': 500000, 'Tax_Percent': 5},
                {'LowerLimit': 500000, 'UpperLimit': 1000000, 'Tax_Percent': 20},
                {'LowerLimit': 1000000, 'UpperLimit': 99999999, 'Tax_Percent': 30}
            ]
            if taxable_old <= 500000:
                old_tax = 0.0
            else:
                old_tax, _ = PayrollModel.calculate_tax(taxable_old, old_slabs)

            old_regime = {
                'gross': gross_annual, 'std_deduction': std_deduction_old, 'taxable': taxable_old,
                'it_only': old_tax, 'cess': old_tax * 0.04, 'total_tax': old_tax * 1.04,
                'it_paid': total_it_paid, 'balance': (old_tax * 1.04) - total_it_paid
            }

    now = datetime.now()
    return render_template(
        'hrms/income_tax_cert.html',
        fin_years=fin_years,
        selected_fin_id=selected_fin_id,
        fy_label=fy_label,
        start_year=start_yr,
        end_year=end_yr,
        data=data,
        new_regime=new_regime,
        old_regime=old_regime,
        p=profile,
        today={'day': now.day, 'month': month_names[now.month], 'year': now.year},
    )


@hrms_bp.route('/income_tax_cert/pdf')
def income_tax_cert_pdf():
    if 'user_id' not in session:
        return redirect(url_for('auth.login'))
    emp_id = session.get('emp_id')
    if not emp_id:
        abort(403)
    fin_id = safe_str(request.args.get('fin_year'), 20) or _active_fin_id()
    data = PayrollModel.get_it_certificate_data(emp_id, fin_id)
    profile = EmployeePortalModel.get_full_profile(emp_id) or {'basic': {}}
    bio = profile.get('basic') or {}
    fy_label = (data.get('fy_name') if data else '') or fin_id
    month_names = {
        1: 'January', 2: 'February', 3: 'March', 4: 'April', 5: 'May', 6: 'June',
        7: 'July', 8: 'August', 9: 'September', 10: 'October', 11: 'November', 12: 'December'
    }
    headers = ['S.No.', 'Month / Period', 'Basic Pay', 'DA', 'HRA', 'FMA/Other', 'Gross Pay', 'GPF(SUB)', 'GSLIS', 'PT', 'IT Paid']
    rows = []
    t = [0.0] * 9
    for idx, r in enumerate((data or {}).get('statement') or [], 1):
        period = r.get('period') or f"{month_names.get(safe_int(r.get('month_no'), 1, 1, 12), 'Month')}-{r.get('year_no', '')}"
        vals = [
            float(r.get('basic_pay') or 0), float(r.get('da') or 0), float(r.get('hra') or 0),
            float(r.get('fma') or 0), float(r.get('gross_total') or 0),
            float(r.get('gpf_sub') or 0), float(r.get('gslis') or 0),
            float(r.get('pt') or 0), float(r.get('it_paid') or 0),
        ]
        for k in range(9):
            t[k] += vals[k]
        rows.append([str(idx), period] + [f"{v:,.2f}" for v in vals])
    totals_row = ['', 'TOTAL'] + [f"{v:,.2f}" for v in t]
    pdf_buf = generate_crystal_pdf(
        title='INCOME TAX CERTIFICATE (ANNUAL SALARY STATEMENT)',
        subtitle=f"FINANCIAL YEAR : {fy_label}",
        filters_meta=[
            ('Employee', f"[{bio.get('empcode', '')}] {bio.get('empname', '')}"),
            ('Designation', bio.get('designation') or '-'),
            ('Department', bio.get('department') or '-'),
            ('PAN No.', bio.get('panno') or '-'),
        ],
        headers=headers,
        rows=rows,
        totals_row=totals_row,
        landscape_mode=True,
        right_align_cols={2, 3, 4, 5, 6, 7, 8, 9, 10},
        signature_labels=['Checked By', 'Employee Signature', 'D.D.O / Officer Incharge'],
    )
    fname = safe_filename(f"Income_Tax_Certificate_{bio.get('empcode', 'EMP')}_{fy_label}.pdf", default="Income_Tax_Certificate.pdf", ext=".pdf")
    resp = make_response(pdf_buf.getvalue())
    resp.headers['Content-Type'] = 'application/pdf'
    resp.headers['Content-Disposition'] = f'inline; filename="{fname}"'
    return resp


@hrms_bp.route('/income_tax_cert/export', methods=['POST'])
def export_it_excel():
    if 'user_id' not in session:
        return redirect(url_for('auth.login'))
    emp_id = session.get('emp_id')
    if not emp_id:
        abort(403)

    regime = safe_str(request.form.get('selected_regime'), 10).upper()
    if regime not in ('NEW', 'OLD'):
        regime = 'NEW'

    fin_id = safe_str(request.form.get('fin_year'), 20)
    fy_row = DB.fetch_one("SELECT date1, date2 FROM SAL_Financial_Year WHERE pk_finid = ?", [fin_id]) if fin_id else None
    fy_label = f"{fy_row['date1'].year}-{fy_row['date2'].year}" if fy_row and fy_row.get('date1') and fy_row.get('date2') else "2025-2026"

    periods = request.form.getlist('period[]')[:60]
    basics = request.form.getlist('basic[]')[:60]
    das = request.form.getlist('da[]')[:60]
    hras = request.form.getlist('hra[]')[:60]
    fmas = request.form.getlist('fma[]')[:60]
    gpfs = request.form.getlist('gpf[]')[:60]
    gslis_list = request.form.getlist('gslis[]')[:60]
    pts = request.form.getlist('pt[]')[:60]
    its = request.form.getlist('it[]')[:60]

    ex_hra = safe_float(request.form.get('ex_hra'), 0.0, 0.0)
    ex_cea = safe_float(request.form.get('ex_cea'), 0.0, 0.0)
    ex_conv = safe_float(request.form.get('ex_conv'), 0.0, 0.0)
    inc_house = safe_float(request.form.get('inc_house'), 0.0)
    ex_house_int = safe_float(request.form.get('ex_house_int'), 0.0, 0.0, 200000.0)
    inc_other = safe_float(request.form.get('inc_other'), 0.0, 0.0)
    s_lic = safe_float(request.form.get('s_lic'), 0.0, 0.0)
    s_ulip = safe_float(request.form.get('s_ulip'), 0.0, 0.0)
    s_hloan = safe_float(request.form.get('s_hloan'), 0.0, 0.0)
    s_tuition = safe_float(request.form.get('s_tuition'), 0.0, 0.0)
    s_nsc = safe_float(request.form.get('s_nsc'), 0.0, 0.0)
    s_ppf = safe_float(request.form.get('s_ppf'), 0.0, 0.0)
    s_other_ded = safe_float(request.form.get('s_other_ded'), 0.0, 0.0)

    from openpyxl import Workbook
    from openpyxl.styles import Font, Alignment, Border, Side, PatternFill
    from openpyxl.utils import get_column_letter

    wb = Workbook()
    ws1 = wb.active
    ws1.title = "Salary Statement"

    title_font = Font(size=14, bold=True)
    header_fill = PatternFill(start_color="2d5a27", end_color="2d5a27", fill_type="solid")
    total_fill = PatternFill(start_color="EEEEEE", end_color="EEEEEE", fill_type="solid")
    white_font = Font(color="FFFFFF", bold=True)
    bold_font = Font(bold=True)
    center_align = Alignment(horizontal="center", vertical="center")
    right_align = Alignment(horizontal="right", vertical="center")
    thin_border = Border(left=Side(style='thin'), right=Side(style='thin'), top=Side(style='thin'), bottom=Side(style='thin'))

    ws1.merge_cells('A1:J1')
    ws1['A1'] = "CHAUDHARY CHARAN SINGH HARYANA AGRICULTURAL UNIVERSITY, HISAR"
    ws1['A1'].font = title_font
    ws1['A1'].alignment = center_align

    ws1.merge_cells('A2:J2')
    ws1['A2'] = f"MONTHLY SALARY STATEMENT FOR FINANCIAL YEAR {fy_label}"
    ws1['A2'].font = bold_font
    ws1['A2'].alignment = center_align

    headers = ["Period", "Basic Pay", "DA", "HRA", "FMA / Other", "Gross Pay", "GPF(SUB)", "GSLIS", "PT", "IT"]
    for col, val in enumerate(headers, 1):
        cell = ws1.cell(row=4, column=col)
        cell.value = val
        cell.fill = header_fill
        cell.font = white_font
        cell.alignment = center_align
        cell.border = thin_border
        ws1.column_dimensions[get_column_letter(col)].width = 16 if col == 1 else 13

    def _item(lst, idx):
        return lst[idx] if idx < len(lst) else 0

    row_idx = 5
    for i in range(len(periods)):
        # Neutralize untrusted period strings against Excel formula injection (OWASP A03)
        ws1.cell(row=row_idx, column=1, value=safe_excel_cell(periods[i], 60)).border = thin_border
        ws1.cell(row=row_idx, column=2, value=safe_float(_item(basics, i), 0.0)).border = thin_border
        ws1.cell(row=row_idx, column=3, value=safe_float(_item(das, i), 0.0)).border = thin_border
        ws1.cell(row=row_idx, column=4, value=safe_float(_item(hras, i), 0.0)).border = thin_border
        ws1.cell(row=row_idx, column=5, value=safe_float(_item(fmas, i), 0.0)).border = thin_border
        ws1.cell(row=row_idx, column=6, value=f"=SUM(B{row_idx}:E{row_idx})").border = thin_border
        ws1.cell(row=row_idx, column=7, value=safe_float(_item(gpfs, i), 0.0)).border = thin_border
        ws1.cell(row=row_idx, column=8, value=safe_float(_item(gslis_list, i), 0.0)).border = thin_border
        ws1.cell(row=row_idx, column=9, value=safe_float(_item(pts, i), 0.0)).border = thin_border
        ws1.cell(row=row_idx, column=10, value=safe_float(_item(its, i), 0.0)).border = thin_border
        row_idx += 1

    if row_idx == 5:
        ws1.cell(row=5, column=1, value="No Rows").border = thin_border
        for col in range(2, 11):
            ws1.cell(row=5, column=col, value=0.0).border = thin_border
        row_idx = 6

    total_row = row_idx
    ws1.cell(row=total_row, column=1, value="TOTAL").font = bold_font
    for col in range(2, 11):
        col_let = get_column_letter(col)
        cell = ws1.cell(row=total_row, column=col)
        cell.value = f"=SUM({col_let}5:{col_let}{total_row - 1})"
        cell.font = bold_font
        cell.alignment = right_align
        cell.border = thin_border
        cell.fill = total_fill

    # --- SHEET 2: TAX CALCULATION PERFORMA ---
    ws2 = wb.create_sheet("Tax Calculation Performa")
    ws2.column_dimensions['A'].width = 58
    ws2.column_dimensions['B'].width = 20
    ws2.column_dimensions['C'].width = 16
    ws2.column_dimensions['D'].width = 16

    ws2.merge_cells('A1:D1')
    ws2['A1'] = "CHAUDHARY CHARAN SINGH HARYANA AGRICULTURAL UNIVERSITY, HISAR"
    ws2['A1'].font = bold_font
    ws2['A1'].alignment = center_align

    ws2.merge_cells('A2:D2')
    ws2['A2'] = f"PERFORMA FOR CALCULATION OF INCOME TAX FOR THE YEAR {fy_label} ({regime} REGIME)"
    ws2['A2'].alignment = center_align

    profile = EmployeePortalModel.get_full_profile(emp_id) or {'basic': {}}
    basic_bio = profile.get('basic') or {}
    emp_name_safe = safe_excel_cell(basic_bio.get('empname') or '', 120)
    desig_safe = safe_excel_cell(basic_bio.get('designation') or '', 120)
    acct_safe = safe_excel_cell(basic_bio.get('bankaccountno') or '-', 60)
    pan_safe = safe_excel_cell(basic_bio.get('panno') or '-', 30)

    ws2['A4'] = f"Name: {emp_name_safe}"
    ws2['C4'] = f"Designation: {desig_safe}"
    ws2['A5'] = f"Account No: {acct_safe}"
    ws2['C5'] = f"PAN: {pan_safe}"

    std_ded_val = 75000 if regime == 'NEW' else 50000

    ws2['A8'] = "A. Salary and Other Benefits:"
    ws2['B8'] = "Gross Income"
    ws2['C8'] = f"='Salary Statement'!F{total_row}"
    ws2['A9'] = f"   Standard Deduction ({regime})"
    ws2['B9'] = "Less"
    ws2['C9'] = std_ded_val
    ws2['A10'] = "Balance"
    ws2['D10'] = "=MAX(0,C8-C9)"
    ws2['D10'].font = bold_font

    current_row = 11
    if regime == 'OLD':
        ws2.cell(row=current_row, column=1, value="B. Less: Income exempt u/s 10"); current_row += 1
        r_hra = current_row; ws2.cell(row=current_row, column=1, value="   1. House Rent Allowance"); ws2.cell(row=current_row, column=3, value=ex_hra); current_row += 1
        r_cea = current_row; ws2.cell(row=current_row, column=1, value="   2. Children Education Allowance"); ws2.cell(row=current_row, column=3, value=ex_cea); current_row += 1
        r_conv = current_row; ws2.cell(row=current_row, column=1, value="   3. Fixed / Conveyance Allowance"); ws2.cell(row=current_row, column=3, value=ex_conv); current_row += 1
        inc_sal_row = current_row
        ws2.cell(row=current_row, column=1, value="Income from Salary").font = bold_font
        ws2.cell(row=current_row, column=4, value=f"=MAX(0,D10-SUM(C{r_hra}:C{r_conv}))").font = bold_font
        current_row += 1

        r_hp = current_row; ws2.cell(row=current_row, column=1, value="C. Add : Income from House Property"); ws2.cell(row=current_row, column=3, value=inc_house); current_row += 1
        r_hbi = current_row; ws2.cell(row=current_row, column=1, value="D. Less : Interest Paid for self occupied house"); ws2.cell(row=current_row, column=3, value=ex_house_int); current_row += 1
        r_oth = current_row; ws2.cell(row=current_row, column=1, value="E. Add : Income from other sources"); ws2.cell(row=current_row, column=3, value=inc_other); current_row += 1
        gti_row = current_row
        ws2.cell(row=current_row, column=1, value="F. Gross Total Income").font = bold_font
        ws2.cell(row=current_row, column=4, value=f"=D{inc_sal_row}+C{r_hp}-C{r_hbi}+C{r_oth}").font = bold_font
        current_row += 1

        ws2.cell(row=current_row, column=1, value="G. Less : Deduction u/s 80C to 80CCF"); current_row += 1
        r_80c_start = current_row
        ws2.cell(row=current_row, column=1, value="   i) GPF/PRAN"); ws2.cell(row=current_row, column=3, value=f"='Salary Statement'!G{total_row}"); current_row += 1
        ws2.cell(row=current_row, column=1, value="   ii) GIS"); ws2.cell(row=current_row, column=3, value=f"='Salary Statement'!H{total_row}"); current_row += 1
        ws2.cell(row=current_row, column=1, value="   iii) LIC"); ws2.cell(row=current_row, column=3, value=s_lic); current_row += 1
        ws2.cell(row=current_row, column=1, value="   iv) ULIP"); ws2.cell(row=current_row, column=3, value=s_ulip); current_row += 1
        ws2.cell(row=current_row, column=1, value="   v) House Loan Principal"); ws2.cell(row=current_row, column=3, value=s_hloan); current_row += 1
        ws2.cell(row=current_row, column=1, value="   vi) Tuition Fee"); ws2.cell(row=current_row, column=3, value=s_tuition); current_row += 1
        ws2.cell(row=current_row, column=1, value="   vii) NSC"); ws2.cell(row=current_row, column=3, value=s_nsc); current_row += 1
        r_80c_end = current_row
        ws2.cell(row=current_row, column=1, value="   viii) PPF"); ws2.cell(row=current_row, column=3, value=s_ppf); current_row += 1
        ded80c_row = current_row
        ws2.cell(row=current_row, column=1, value="Total 80C (Limited to 1.5L)").font = bold_font
        ws2.cell(row=current_row, column=4, value=f"=MIN(150000,SUM(C{r_80c_start}:C{r_80c_end}))").font = bold_font
        current_row += 1

        r_80d = current_row
        ws2.cell(row=current_row, column=1, value="H. Less : Deductions u/s 80D to 80U"); ws2.cell(row=current_row, column=3, value=s_other_ded); current_row += 1
        taxable_row = current_row
        ws2.cell(row=current_row, column=1, value="I. Taxable Income (Rounded)").font = bold_font
        ws2.cell(row=current_row, column=4, value=f"=ROUND(MAX(0,D{gti_row}-D{ded80c_row}-C{r_80d}),-1)").font = bold_font
        current_row += 1
    else:
        r_oth = current_row
        ws2.cell(row=current_row, column=1, value="E. Add : Income from other sources"); ws2.cell(row=current_row, column=3, value=inc_other); current_row += 1
        gti_row = current_row
        ws2.cell(row=current_row, column=1, value="F. Gross Total Income").font = bold_font
        ws2.cell(row=current_row, column=4, value=f"=D10+C{r_oth}").font = bold_font
        current_row += 1
        taxable_row = current_row
        ws2.cell(row=current_row, column=1, value="I. Taxable Income (Rounded)").font = bold_font
        ws2.cell(row=current_row, column=4, value=f"=ROUND(MAX(0,D{gti_row}),-1)").font = bold_font
        current_row += 1

    taxable_cell = f"D{taxable_row}"
    it_row = current_row + 1
    ws2.cell(row=it_row, column=1, value="J. Computation of Tax").font = bold_font
    it_row += 1

    if regime == 'NEW':
        slabs = [(0, 400000, 0), (400000, 800000, 5), (800000, 1200000, 10), (1200000, 1600000, 15), (1600000, 2000000, 20), (2000000, 2400000, 25), (2400000, 99999999, 30)]
        rebate_limit = 1200000
    else:
        slabs = [(0, 250000, 0), (250000, 500000, 5), (500000, 1000000, 20), (1000000, 99999999, 30)]
        rebate_limit = 500000

    start_slab = it_row
    for l_lim, u_lim, rate in slabs:
        ws2.cell(row=it_row, column=1, value=f"   {rate}% ({l_lim} - {u_lim})")
        ws2.cell(row=it_row, column=2, value=f"=MAX(0,MIN({taxable_cell},{u_lim})-{l_lim})")
        ws2.cell(row=it_row, column=3, value=f"=B{it_row}*{rate / 100}")
        it_row += 1

    r_tax_sum = it_row
    ws2.cell(row=it_row, column=1, value="Tax on total income"); ws2.cell(row=it_row, column=3, value=f"=SUM(C{start_slab}:C{it_row - 1})"); it_row += 1
    r_rebate = it_row
    ws2.cell(row=it_row, column=1, value="Less Rebate u/s 87A"); ws2.cell(row=it_row, column=3, value=f"=IF({taxable_cell}<={rebate_limit},C{r_tax_sum},0)"); it_row += 1
    pay_row = it_row
    ws2.cell(row=it_row, column=1, value="TAX PAYABLE (J)").font = bold_font
    ws2.cell(row=it_row, column=4, value=f"=MAX(0,C{r_tax_sum}-C{r_rebate})").font = bold_font
    it_row += 1

    r_cess = it_row
    ws2.cell(row=it_row, column=1, value="K. Education Cess @ 4%"); ws2.cell(row=it_row, column=3, value=f"=ROUND(D{pay_row}*0.04,0)"); it_row += 1
    r_tot_tax = it_row
    ws2.cell(row=it_row, column=1, value="L. Total Tax Payable (J+K)").font = bold_font
    ws2.cell(row=it_row, column=4, value=f"=D{pay_row}+C{r_cess}").font = bold_font
    it_row += 1
    r_tds = it_row
    ws2.cell(row=it_row, column=1, value="M. Tax Deducted at Source")
    ws2.cell(row=it_row, column=4, value=f"='Salary Statement'!J{total_row}")
    it_row += 1
    ws2.cell(row=it_row, column=1, value="N. Balance Tax Payable (L-M)").font = bold_font
    ws2.cell(row=it_row, column=4, value=f"=D{r_tot_tax}-D{r_tds}").font = bold_font
    it_row += 1

    v_row = it_row + 1
    ws2.cell(row=v_row, column=1, value="Verification").font = bold_font
    ws2.merge_cells(start_row=v_row + 1, start_column=1, end_row=v_row + 2, end_column=4)
    ws2.cell(row=v_row + 1, column=1, value=f"I, {emp_name_safe}, do hereby declare that what is stated above is true to the best of my knowledge and belief.")

    for r_cells in ws1.iter_rows(min_row=1, max_row=total_row, min_col=1, max_col=10):
        for cell in r_cells:
            cell.border = thin_border
    for r_cells in ws2.iter_rows(min_row=1, max_row=v_row + 3, min_col=1, max_col=4):
        for cell in r_cells:
            cell.border = thin_border

    output = io.BytesIO()
    wb.save(output)
    output.seek(0)
    fname = safe_filename(f"Income_Tax_Performa_{regime}_{fy_label}.xlsx", default="Income_Tax_Performa.xlsx", ext=".xlsx")
    response = make_response(output.getvalue())
    response.headers['Content-Type'] = 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet'
    response.headers['Content-Disposition'] = f'attachment; filename="{fname}"'
    return response


# ==============================================================================
# APPLY FOR LTC
# ==============================================================================

@hrms_bp.route('/ltc_apply', methods=['GET', 'POST'])
def ltc_apply():
    if 'user_id' not in session:
        return redirect(url_for('auth.login'))
    emp_id = session.get('emp_id')
    if not emp_id:
        flash("Employee record not linked.", "warning")
        return redirect(url_for('main.index'))

    if request.method == 'POST':
        try:
            is_update = bool(safe_int(request.form.get('edit_id'), 0, 1, 99999999))
            PortalExtModel.save_ltc_application(request.form, emp_id)
            flash("LTC application updated successfully." if is_update else "LTC application submitted successfully.", "success")
        except ValueError as ve:
            flash(str(ve), "warning")
        except Exception:
            flash("Unable to submit LTC application.", "danger")
        return redirect(url_for('hrms.ltc_apply'))

    emp = PayrollModel.get_employee_rent_header(emp_id)
    profile = EmployeePortalModel.get_full_profile(emp_id)
    blocks = PortalExtModel.get_ltc_blocks()
    applications = PortalExtModel.get_ltc_applications(emp_id)
    edit_id = safe_int(request.args.get('edit_id'), 0, 1, 99999999)
    edit_rec = next((a for a in applications if int(a.get('Pk_applyid') or 0) == edit_id), None) if edit_id else None
    active_block = next((b['id'] for b in blocks if b.get('active')), (blocks[0]['id'] if blocks else None))
    months = [
        {'id': i, 'name': n}
        for i, n in enumerate(["", "January", "February", "March", "April", "May", "June", "July", "August", "September", "October", "November", "December"])
        if i > 0
    ]
    years = list(range(max(datetime.now().year + 1, 2027), 1988, -1))
    return render_template(
        'hrms/ltc_apply.html',
        emp=emp,
        profile=profile,
        blocks=blocks,
        applications=applications,
        edit_rec=edit_rec,
        active_block=active_block,
        months=months,
        years=years,
        current_month=datetime.now().month,
        current_year=datetime.now().year,
    )


@hrms_bp.route('/ltc_print/<int:apply_id>')
def ltc_print(apply_id):
    if 'user_id' not in session:
        return redirect(url_for('auth.login'))
    emp_id = session.get('emp_id')
    rec = DB.fetch_one("""
        SELECT A.*, ISNULL(B.description, CAST(B.FromYear AS varchar) + '-' + CAST(B.ToYear AS varchar)) as block_name,
               CONVERT(varchar, A.dated, 103) as apply_date
        FROM SAL_LTCApply_Mst A
        LEFT JOIN SAL_LTCBlock_Mst B ON A.fk_blockid = B.Pk_blockid
        WHERE A.Pk_applyid = ?
    """, [apply_id])
    if not rec:
        abort(404)
    if not is_record_owner(rec.get('fk_empid'), allow_admin=True):
        abort(403)
    profile = EmployeePortalModel.get_full_profile(rec.get('fk_empid')) or {'basic': {}}
    b = profile.get('basic') or {}
    m_names = {1:'JANUARY',2:'FEBRUARY',3:'MARCH',4:'APRIL',5:'MAY',6:'JUNE',7:'JULY',8:'AUGUST',9:'SEPTEMBER',10:'OCTOBER',11:'NOVEMBER',12:'DECEMBER'}
    rows = [
        ['1', 'Employee Code & Name', f"{b.get('empcode', '')} - {b.get('empname', '')}"],
        ['2', 'Designation & Department', f"{b.get('designation') or '-'} / {b.get('department') or '-'}"],
        ['3', 'Controlling Officer', b.get('ctrl_name') or b.get('actual_ddo_name') or '-'],
        ['4', 'LTC Block Year', rec.get('block_name') or '-'],
        ['5', 'Proposed Month / Year', f"{m_names.get(safe_int(rec.get('fk_monthid'), 0), rec.get('fk_monthid'))} - {rec.get('fk_yearid')}"],
        ['6', 'Whether Spouse Working', 'Yes' if rec.get('isspouse_working') == 'Y' else 'No'],
        ['7', 'Application Date', rec.get('apply_date') or '-'],
    ]
    pdf_buf = generate_crystal_pdf(
        title='APPLICATION FOR LEAVE TRAVEL CONCESSION (LTC)',
        subtitle=f"APPLICATION NO. : {apply_id}",
        headers=['S.No.', 'Particulars', 'Details'],
        rows=rows,
        landscape_mode=False,
        page_size='A4',
        col_width_ratios=[0.10, 0.38, 0.52],
        signature_labels=['Signature of Applicant', 'Recommended By (HOD / Controlling Officer)', 'Sanctioning Authority'],
    )
    fname = safe_filename(f"LTC_Application_{apply_id}.pdf", default="LTC_Application.pdf", ext=".pdf")
    resp = make_response(pdf_buf.getvalue())
    resp.headers['Content-Type'] = 'application/pdf'
    resp.headers['Content-Disposition'] = f'inline; filename="{fname}"'
    return resp


# ==============================================================================
# TA BILL
# ==============================================================================

@hrms_bp.route('/ta_bill', methods=['GET', 'POST'])
def ta_bill_view():
    if 'user_id' not in session:
        return redirect(url_for('auth.login'))
    emp_id = session.get('emp_id')
    if not emp_id:
        flash("Employee record not linked.", "warning")
        return redirect(url_for('main.index'))

    action = safe_str(request.args.get('action'), 20)
    edit_id = safe_int(request.args.get('edit_id'), 0)

    if request.method == 'POST':
        purpose = safe_str(request.form.get('purpose'), 300)
        ta_sec = safe_str(request.form.get('section'), 100)
        meet_dt = safe_date_iso(request.form.get('meeting_date'))
        post_edit_id = safe_int(request.form.get('edit_id'), 0)

        from_list = request.form.getlist('j_from[]')
        fdate_list = request.form.getlist('j_fdate[]')
        ftime_list = request.form.getlist('j_ftime[]')
        to_list = request.form.getlist('j_to[]')
        tdate_list = request.form.getlist('j_tdate[]')
        ttime_list = request.form.getlist('j_ttime[]')
        km_list = request.form.getlist('j_km[]')
        amt_list = request.form.getlist('j_amt[]')
        da_list = request.form.getlist('j_da[]')

        if not purpose:
            flash("Journey Purpose is required.", "warning")
            return redirect(url_for('hrms.ta_bill_view', action='new'))

        try:
            emp = PayrollModel.get_employee_rent_header(emp_id) or {}
            if post_edit_id:
                owned = DB.fetch_one("SELECT PkID FROM Acct_TA_Bill WHERE PkID = ? AND fk_empId = ?", [post_edit_id, emp_id])
                if not owned:
                    abort(403)
                DB.execute(
                    "UPDATE Acct_TA_Bill SET Journey_Purpose = ?, TA_Section = ?, Meeting_Date = ? WHERE PkID = ? AND fk_empId = ?",
                    [purpose, ta_sec, meet_dt, post_edit_id, emp_id]
                )
                DB.execute("DELETE FROM Acct_TA_Emp_Bill_Details WHERE fk_Emp_billId = ?", [post_edit_id])
                ta_id = post_edit_id
            else:
                DB.execute("""
                    INSERT INTO Acct_TA_Bill (
                        fk_empId, EmpName, EmpDesg, EmpDept, Journey_Purpose, TA_Section, Meeting_Date
                    ) VALUES (?, ?, ?, ?, ?, ?, ?)
                """, [emp_id, emp.get('empname'), emp.get('designation'), emp.get('dept_name'), purpose, ta_sec, meet_dt])
                ta_id = DB.fetch_scalar("SELECT MAX(PkID) FROM Acct_TA_Bill WHERE fk_empId = ?", [emp_id])

            for i in range(len(from_list)):
                frm = safe_str(from_list[i], 100)
                to_st = safe_str(to_list[i] if i < len(to_list) else '', 100)
                if not frm or not to_st:
                    continue
                fd = safe_date_iso(fdate_list[i] if i < len(fdate_list) else None) or datetime.now().strftime('%Y-%m-%d')
                td = safe_date_iso(tdate_list[i] if i < len(tdate_list) else None) or fd
                ft = safe_str(ftime_list[i] if i < len(ftime_list) else '09:00', 10)
                tt = safe_str(ttime_list[i] if i < len(ttime_list) else '18:00', 10)
                fh, fm = (ft.split(':') + ['00'])[:2]
                th, tm = (tt.split(':') + ['00'])[:2]
                km = safe_float(km_list[i] if i < len(km_list) else 0, 0.0, 0.0)
                amt = safe_float(amt_list[i] if i < len(amt_list) else 0, 0.0, 0.0)
                da = safe_float(da_list[i] if i < len(da_list) else 0, 0.0, 0.0)
                DB.execute("""
                    INSERT INTO Acct_TA_Emp_Bill_Details (
                        fk_Emp_billId, From_Station, FromDate, FromHour, FromMinute,
                        To_Station, ToDate, ToHour, ToMinute,
                        JourneyKm, JourneyAmount, AllowanceAmount, TotalAmount
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """, [ta_id, frm, fd, fh[:2], fm[:2], to_st, td, th[:2], tm[:2], str(km), amt, da, str(round(amt + da, 2))])

            flash("TA Bill saved successfully.", "success")
        except Exception:
            flash("Unable to save TA Bill. Please check journey entries.", "danger")
        return redirect(url_for('hrms.ta_bill_view'))

    history = DB.fetch_all("""
        SELECT T.PkID, T.AdvanceBillNo, T.Journey_Purpose, T.TA_Section,
               ISNULL(CONVERT(varchar, M.BillDate, 103), CONVERT(varchar, T.Meeting_Date, 103)) as bill_date,
               ISNULL(M.BillAmount, (SELECT ISNULL(SUM(ISNULL(D.JourneyAmount,0) + ISNULL(D.AllowanceAmount,0)), 0) FROM Acct_TA_Emp_Bill_Details D WHERE D.fk_Emp_billId = T.PkID)) as BillAmount,
               CASE WHEN M.IsBillSubmit = 1 THEN 'Submitted' ELSE 'Draft' END as status_desc
        FROM Acct_TA_Bill T
        LEFT JOIN Acct_Bill_Master M ON T.fk_billId = M.Pk_BillId
        WHERE T.fk_empId = ?
        ORDER BY T.PkID DESC
    """, [emp_id])

    bill = None
    segments = []
    if edit_id:
        bill = DB.fetch_one(
            "SELECT *, CONVERT(varchar, Meeting_Date, 23) as meet_iso FROM Acct_TA_Bill WHERE PkID = ? AND fk_empId = ?",
            [edit_id, emp_id]
        )
        if not bill:
            flash("TA Bill record not found or access denied.", "warning")
            return redirect(url_for('hrms.ta_bill_view'))
        segments = DB.fetch_all(
            "SELECT *, CONVERT(varchar, FromDate, 23) as fdate, CONVERT(varchar, ToDate, 23) as tdate FROM Acct_TA_Emp_Bill_Details WHERE fk_Emp_billId = ?",
            [edit_id]
        )

    return render_template(
        'hrms/ta_bill.html',
        history=history,
        action=action,
        editing=bool(bill),
        bill=bill,
        segments=segments,
        today=datetime.now().strftime('%d/%m/%Y'),
    )


# ==============================================================================
# HOUSE RENT SUBMISSION
# ==============================================================================

@hrms_bp.route('/rent_submission', methods=['GET', 'POST'])
def rent_submission():
    if 'user_id' not in session:
        return redirect(url_for('auth.login'))
    emp_id = session.get('emp_id')
    user_id = session['user_id']
    if not emp_id:
        flash("Employee record not linked.", "warning")
        return redirect(url_for('main.index'))

    fin_years = NavModel.get_all_fin_years()
    selected_fin_id = safe_str(request.form.get('fin_year') or request.args.get('fin_year'), 20)
    if not selected_fin_id:
        selected_fin_id = _active_fin_id()

    if request.method == 'POST' and 'save_rent' in request.form:
        month_ids = request.form.getlist('month_id[]')
        amounts = request.form.getlist('amount[]')
        years = request.form.getlist('year[]')
        for m_id, amt, yr in zip(month_ids, amounts, years):
            PayrollModel.save_rent_details(emp_id, selected_fin_id, m_id, yr, amt, user_id)
        flash("House rent details saved successfully.", "success")
        return redirect(url_for('hrms.rent_submission', fin_year=selected_fin_id))

    rent_data = PayrollModel.get_employee_rent_details(emp_id, selected_fin_id) if selected_fin_id else []
    current_fy = next((f for f in fin_years if str(f['id']) == str(selected_fin_id)), None)
    e_header = PayrollModel.get_employee_rent_header(emp_id)

    return render_template(
        'hrms/rent_submission.html',
        fin_years=fin_years,
        selected_fin_id=selected_fin_id,
        current_fy=current_fy,
        rent_data=rent_data,
        e=e_header,
    )


# ==============================================================================
# TAX DECLARATION FORM
# ==============================================================================

@hrms_bp.route('/form16', methods=['GET', 'POST'])
def form16():
    if 'user_id' not in session:
        return redirect(url_for('auth.login'))
    emp_id = session.get('emp_id')
    user_id = session['user_id']
    if not emp_id:
        flash("Employee record not linked.", "warning")
        return redirect(url_for('main.index'))

    fin_years = NavModel.get_all_fin_years()
    selected_fin_id = safe_str(request.form.get('fin_year') or request.args.get('fin_year'), 20)
    if not selected_fin_id:
        selected_fin_id = _active_fin_id()

    if request.method == 'POST' and 'save_decl' in request.form:
        try:
            IncomeTaxModel.save_full_tax_declaration(request.form, emp_id, selected_fin_id, user_id)
            flash("Tax declaration saved successfully.", "success")
        except Exception:
            flash("Failed to save tax declaration.", "danger")
        return redirect(url_for('hrms.form16', fin_year=selected_fin_id))

    full_decl = IncomeTaxModel.get_full_tax_declaration(emp_id, selected_fin_id)
    profile = EmployeePortalModel.get_full_profile(emp_id)
    e_header = PayrollModel.get_employee_rent_header(emp_id)
    gpf_no = DB.fetch_scalar("SELECT TOP 1 gpfno FROM gpf_employee_details WHERE fk_empid = ?", [emp_id])
    selected_fy_obj = next((f for f in fin_years if str(f['id']) == str(selected_fin_id)), None)
    return render_template(
        'hrms/tax_declaration.html',
        fin_years=fin_years,
        selected_fin_id=selected_fin_id,
        selected_fy_name=selected_fy_obj['name'] if selected_fy_obj else '',
        full_decl=full_decl,
        p=profile,
        e=e_header,
        gpf_no=gpf_no,
    )


# ==============================================================================
# FORM 16 GENERATION & PDF DOWNLOAD (IDOR-PROOF)
# ==============================================================================

@hrms_bp.route('/form16_generation', methods=['GET', 'POST'])
def form16_generation():
    if 'user_id' not in session:
        return redirect(url_for('auth.login'))
    user_id = session['user_id']

    # OWASP A01: non-admins are strictly locked to session['emp_id']; admins may pass ?emp_id=
    emp_id = resolve_scoped_emp_id(request.args.get('emp_id'), allow_admin_override=True)
    if not emp_id:
        flash("No employee record linked.", "warning")
        return redirect(url_for('main.index'))

    fin_years = NavModel.get_all_fin_years()
    default_fy = _active_fin_id()
    selected_fin_id = safe_str(request.form.get('fin_year') or request.args.get('fin_year'), 20) or default_fy

    if request.method == 'POST':
        regime = safe_str(request.form.get('Regime'), 10).upper()
        if regime not in ('NEW', 'OLD'):
            regime = 'NEW'
        form_data = {
            'GrossSal': safe_float(request.form.get('GrossSal'), 0.0, 0.0),
            'Perquisites': safe_float(request.form.get('Perquisites'), 0.0, 0.0),
            'Profitlieu': safe_float(request.form.get('Profitlieu'), 0.0, 0.0),
            'GrossPerkLieu': safe_float(request.form.get('GrossPerkLieu'), 0.0, 0.0),
            'HRA': safe_float(request.form.get('HRA'), 0.0, 0.0),
            'Conveyance': safe_float(request.form.get('Conveyance'), 0.0, 0.0),
            'TotHraConvey': safe_float(request.form.get('TotHraConvey'), 0.0, 0.0),
            'Balance': safe_float(request.form.get('Balance'), 0.0, 0.0),
            'StandardDed': safe_float(request.form.get('StandardDed'), 75000.0 if regime == 'NEW' else 50000.0, 0.0),
            'EntAllowance': safe_float(request.form.get('EntAllowance'), 0.0, 0.0),
            'Aggregate': safe_float(request.form.get('Aggregate'), 0.0, 0.0),
            'Incomechargeble': safe_float(request.form.get('Incomechargeble'), 0.0, 0.0),
            'Houseproperty': safe_float(request.form.get('Houseproperty'), 0.0),
            'IntrestHBA': safe_float(request.form.get('IntrestHBA'), 0.0, 0.0),
            'Othersource': safe_float(request.form.get('Othersource'), 0.0, 0.0),
            'AgriIncome': safe_float(request.form.get('AgriIncome'), 0.0, 0.0),
            'Grosstotincome': safe_float(request.form.get('Grosstotincome'), 0.0, 0.0),
            'AggrChapVIDedAmt': safe_float(request.form.get('AggrChapVIDedAmt'), 0.0, 0.0),
            'TotIncomechapVI': safe_float(request.form.get('TotIncomechapVI'), 0.0, 0.0),
            'TotalTaxIncome': safe_float(request.form.get('TotalTaxIncome'), 0.0, 0.0),
            'TaxOnIncome': safe_float(request.form.get('TaxOnIncome'), 0.0, 0.0),
            'TotalTax': safe_float(request.form.get('TotalTax'), 0.0, 0.0),
            'Surcharge': safe_float(request.form.get('Surcharge'), 0.0, 0.0),
            'AddEdu': safe_float(request.form.get('AddEdu'), 0.0, 0.0),
            'TaxIncludindSur': safe_float(request.form.get('TaxIncludindSur'), 0.0, 0.0),
            'Relief89': safe_float(request.form.get('Relief89'), 0.0, 0.0),
            'TaxPayable': safe_float(request.form.get('TaxPayable'), 0.0, 0.0),
            'Taxdeducted': safe_float(request.form.get('Taxdeducted'), 0.0, 0.0),
            'paid': safe_float(request.form.get('paid'), 0.0, 0.0),
            'PayRefund': safe_float(request.form.get('PayRefund'), 0.0),
            'Regime': regime,
        }

        PayrollModel.save_it_computation(form_data, emp_id, selected_fin_id, user_id)

        if request.form.get('btn_preview') == '1':
            return redirect(url_for('hrms.download_form16_pdf', emp_id=emp_id, fin_id=selected_fin_id))

        flash("Form 16 draft saved successfully.", "success")
        return redirect(url_for('hrms.form16_generation', fin_year=selected_fin_id))

    comp_data = PayrollModel.get_it_computation_data(emp_id, selected_fin_id)
    e_header = PayrollModel.get_employee_rent_header(emp_id)
    decls_list = IncomeTaxModel.get_employee_declarations(emp_id, selected_fin_id)
    q_sum_data = PayrollModel.get_form16_quarterly_summary(emp_id, selected_fin_id)
    now_fmt = datetime.now().strftime('%d/%m/%Y')

    return render_template(
        'hrms/form16_generation.html',
        fin_years=fin_years,
        selected_fin_id=selected_fin_id,
        e=e_header,
        comp=comp_data,
        decls=decls_list,
        q_summary=q_sum_data,
        now_fmt=now_fmt,
    )


@hrms_bp.route('/download_form16_pdf/<emp_id>/<fin_id>')
def download_form16_pdf(emp_id, fin_id):
    if 'user_id' not in session:
        return redirect(url_for('auth.login'))

    # OWASP A01: strict IDOR protection
    if not is_record_owner(emp_id, allow_admin=True):
        return "Access denied", 403

    fin_id = safe_str(fin_id, 20)
    profile = EmployeePortalModel.get_full_profile(emp_id)
    if not profile or not profile.get('basic'):
        return "Employee record not found.", 404

    comp = PayrollModel.get_it_computation_data(emp_id, fin_id)
    if not comp:
        return "Calculation not available for this financial year.", 400

    fy = DB.fetch_one("SELECT date1, date2 FROM SAL_Financial_Year WHERE pk_finid = ?", [fin_id])
    if not fy:
        return "Financial Year not found.", 404

    y1, y2 = fy['date1'].year, fy['date2'].year
    assessment_year = f"{y1 + 1}-{y2 + 1}"
    period_str = f"{fy['date1'].strftime('%d %b %Y')} - {fy['date2'].strftime('%d %b %Y')}"

    tds_rows = PayrollModel.get_form16_tds_details(emp_id, fin_id)
    q_sum = PayrollModel.get_form16_quarterly_summary(emp_id, fin_id)
    q_map = {q['quarter']: q['total_tax'] for q in q_sum}

    buffer = io.BytesIO()
    doc = SimpleDocTemplate(buffer, pagesize=A4, rightMargin=20, leftMargin=20, topMargin=20, bottomMargin=20)
    elements = []

    h1 = ParagraphStyle('H1', fontName='Helvetica-Bold', fontSize=11, alignment=TA_CENTER)
    h2 = ParagraphStyle('H2', fontName='Helvetica', fontSize=9, alignment=TA_CENTER)
    body_bold = ParagraphStyle('BodyB', fontName='Helvetica-Bold', fontSize=8)
    body_norm = ParagraphStyle('BodyN', fontName='Helvetica', fontSize=8)

    def fmt(val):
        return f"{float(val or 0):,.2f}"

    elements.append(Paragraph("FORM NO. 16", h1))
    elements.append(Paragraph("[See rule 31(1)(a)]", h2))
    elements.append(Paragraph("Certificate under section 203 of the Income-tax Act, 1961 for tax deducted at source from income chargeable under the head \"Salaries\"", h2))
    elements.append(Spacer(1, 10))

    bio = profile['basic']
    gender_map = {'M': 'MALE', 'F': 'FEMALE', 'O': 'OTHER'}
    raw_g = (bio.get('gender') or 'M').strip().upper()[:1]
    gender_str = gender_map.get(raw_g, 'MALE')

    top_data = [
        [Paragraph("<b>Designation and Address of the Employer :</b>", body_norm), Paragraph("<b>Name and Employee Code :</b>", body_norm)],
        [Paragraph("The Comptroller, CHAUDHARY CHARAN SINGH HARYANA AGRICULTURAL UNIVERSITY, HISAR", body_bold),
         Paragraph(f"{bio.get('empname', '')} - {bio.get('empcode', '')}", body_bold)],
        [Paragraph("TAN No. : RTKD02742F", body_norm), Paragraph(f"PAN: {bio.get('panno') or '-'}   SEX: {gender_str}", body_norm)]
    ]
    t1 = Table(top_data, colWidths=[2.8 * inch, 2.8 * inch])
    t1.setStyle(TableStyle([('GRID', (0, 0), (-1, -1), 0.5, colors.black), ('VALIGN', (0, 0), (-1, -1), 'TOP')]))
    elements.append(t1)

    ass_data = [
        ["TDS Circle where Annual Return is to be filed", "Assessment Year", "Period From"],
        ["Income Tax Ward HISAR", assessment_year, period_str]
    ]
    t2 = Table(ass_data, colWidths=[2.5 * inch, 1.5 * inch, 1.6 * inch])
    t2.setStyle(TableStyle([('GRID', (0, 0), (-1, -1), 0.5, colors.black), ('FONTSIZE', (0, 0), (-1, -1), 8), ('FONTNAME', (0, 0), (-1, 0), 'Helvetica-Bold')]))
    elements.append(t2)
    elements.append(Spacer(1, 10))

    elements.append(Paragraph("<b>Acknowledgement Nos. of quarterly statements of TDS under Sub-Section(3) of section 200</b>", body_norm))
    elements.append(Spacer(1, 5))

    q_sub = ["Quarter", "Acknowledgement No.", "Amount of Tax Deducted", "Amount of Tax Deposited"]
    q_rows = [
        ["Quarter No.1", "-", fmt(q_map.get('Q1', 0)), fmt(q_map.get('Q1', 0))],
        ["Quarter No.2", "-", fmt(q_map.get('Q2', 0)), fmt(q_map.get('Q2', 0))],
        ["Quarter No.3", "-", fmt(q_map.get('Q3', 0)), fmt(q_map.get('Q3', 0))],
        ["Quarter No.4", "-", fmt(q_map.get('Q4', 0)), fmt(q_map.get('Q4', 0))],
    ]
    t3 = Table([q_sub] + q_rows, colWidths=[1.2 * inch, 1.4 * inch, 1.5 * inch, 1.5 * inch])
    t3.setStyle(TableStyle([
        ('GRID', (0, 0), (-1, -1), 0.5, colors.black),
        ('ALIGN', (0, 0), (1, -1), 'CENTER'),
        ('ALIGN', (2, 0), (3, -1), 'RIGHT'),
        ('FONTSIZE', (0, 0), (-1, -1), 7),
        ('FONTNAME', (0, 0), (-1, 0), 'Helvetica-Bold'),
        ('VALIGN', (0, 0), (-1, -1), 'MIDDLE'),
    ]))
    elements.append(t3)
    elements.append(Spacer(1, 12))

    elements.append(Paragraph("<b>Details of Salary Paid & Any Other Income & Tax Deducted</b>", body_norm))
    sal_data = [
        ["1. Gross salary U/s 17(1)", "", "", fmt(comp.get('GrossSal'))],
        ["2. (a) Less Allowances U/s 10 (Education / Conveyance)", "", fmt(comp.get('Conveyance')), ""],
        ["   (b) Less U/s 10(13A) H.R.A", "", fmt(comp.get('HRA')), ""],
        [Paragraph("<b>3. Aggregate of 2(a to b)</b>", body_norm), "", "", fmt(comp.get('TotHraConvey'))],
        [Paragraph("<b>4. Balance (1-3)</b>", body_norm), "", "", fmt(comp.get('Balance'))],
        ["5. Deductions : (a) Standard Deduction", "", fmt(comp.get('StandardDed')), ""],
        ["   (b) Deduction (if any)", "", fmt(comp.get('EntAllowance')), ""],
        [Paragraph("<b>Total (a to b)</b>", body_norm), "", "", fmt(comp.get('Aggregate'))],
        [Paragraph("<b>6. Income chargeable under the \"Head Salary\" (4-5)</b>", body_norm), "", "", fmt(comp.get('Incomechargeble'))],
        ["7. Income reported by the Employee (House Property)", "", fmt(comp.get('Houseproperty')), ""],
        ["   (i) Less Interest on HBA U/s 24", "", fmt(comp.get('IntrestHBA')), ""],
        ["   (b) Income from other sources", "", fmt(comp.get('Othersource')), ""],
        ["   (c) Agriculture Income", "", fmt(comp.get('AgriIncome')), ""],
        [Paragraph("<b>8. Gross total income :</b>", body_norm), "", "", fmt(comp.get('Grosstotincome'))],
        [Paragraph("<b>10. Aggregate of Deductible amount under Chapter VI-A</b>", body_norm), "", "", fmt(comp.get('AggrChapVIDedAmt'))],
        [Paragraph("<b>11. Total Income (8-10)</b>", body_norm), "", "", fmt(comp.get('TotIncomechapVI'))],
        [Paragraph("<b>12. Total Taxable Income U/s 288A</b>", body_norm), "", "", fmt(comp.get('TotalTaxIncome'))],
        [Paragraph("<b>13. Tax on Total Income</b>", body_norm), "", "", fmt(comp.get('TaxOnIncome'))],
        ["15. (a) Tax payable & Surcharge", "", fmt(comp.get('TotalTax')), ""],
        ["    (b) Add 4% Health & Education Cess", "", fmt(comp.get('AddEdu')), ""],
        [Paragraph("<b>Total tax payable including Cess</b>", body_norm), "", "", fmt(comp.get('TaxIncludindSur'))],
        ["16. Relief under section 89", "", "", fmt(comp.get('Relief89'))],
        [Paragraph("<b>18. Less Tax deducted at source U/s 192(1)</b>", body_norm), "", "", fmt(float(comp.get('Taxdeducted') or 0) + float(comp.get('paid') or 0))],
        [Paragraph("<b>19. Tax Payable / Refundable</b>", ParagraphStyle('Red', parent=body_bold, textColor=colors.red)), "", "", fmt(comp.get('PayRefund'))]
    ]
    t4 = Table(sal_data, colWidths=[3.2 * inch, 0.8 * inch, 0.8 * inch, 0.8 * inch])
    t4.setStyle(TableStyle([('GRID', (0, 0), (-1, -1), 0.5, colors.black), ('ALIGN', (2, 0), (3, -1), 'RIGHT'), ('FONTSIZE', (0, 0), (-1, -1), 8)]))
    elements.append(t4)
    elements.append(Spacer(1, 15))

    elements.append(Paragraph("<b>DETAILS OF TAX DEDUCTED AND DEPOSITED INTO CENTRAL GOVERNMENT ACCOUNT</b>", h1))
    elements.append(Spacer(1, 8))

    tds_data = [["S.No", "Tax", "Surcharge", "Edu.Cess 4%", "Total TDS", "Date of Payment", "Bill / Challan", "BSR Code"]]
    total_tds_val = 0.0
    for i, r in enumerate(tds_rows, 1):
        row_tot = float(r.get('tax') or 0) + float(r.get('surcharge') or 0) + float(r.get('cess') or 0)
        total_tds_val += row_tot
        tds_data.append([i, fmt(r.get('tax')), fmt(r.get('surcharge')), fmt(r.get('cess')), fmt(row_tot), r.get('pay_date') or '-', r.get('challan_no') or '-', r.get('bsr_code') or '-'])
    tds_data.append(["", "Total :", "", "", fmt(total_tds_val), "", "", ""])

    t5 = Table(tds_data, colWidths=[0.4 * inch, 0.7 * inch, 0.7 * inch, 0.7 * inch, 0.8 * inch, 0.8 * inch, 0.8 * inch, 0.7 * inch])
    t5.setStyle(TableStyle([
        ('GRID', (0, 0), (-1, -1), 0.5, colors.black),
        ('FONTSIZE', (0, 0), (-1, -1), 7),
        ('ALIGN', (1, 0), (4, -1), 'RIGHT'),
        ('BACKGROUND', (0, 0), (-1, 0), colors.lightgrey),
        ('FONTNAME', (0, 0), (-1, 0), 'Helvetica-Bold')
    ]))
    elements.append(t5)

    elements.append(Spacer(1, 16))
    father_name = bio.get('fathername') or '______________'
    cert_text = (
        f"Certified that a sum of Rs. {total_tds_val:,.2f} "
        f"[Rupees {PayrollModel.amount_to_words(total_tds_val).upper()}] has been deducted at source "
        f"for {bio.get('empname', '')} (S/o / D/o {father_name}, {bio.get('designation') or '-'}) "
        f"and deposited to the credit of the Central Government as per university salary records."
    )
    elements.append(Paragraph(cert_text, ParagraphStyle('Cert', parent=body_norm, alignment=TA_LEFT, leading=12)))
    elements.append(Spacer(1, 14))
    elements.append(Paragraph("Place: HISAR", body_norm))
    elements.append(Paragraph(f"Date: {datetime.now().strftime('%d/%m/%Y')}", body_norm))
    elements.append(Spacer(1, 18))
    elements.append(Paragraph("__________________________________________", ParagraphStyle('sig', alignment=TA_RIGHT)))
    elements.append(Paragraph("Signature of the person responsible for deduction", ParagraphStyle('sig2', alignment=TA_RIGHT, fontSize=8)))

    doc.build(elements)
    pdf_out = buffer.getvalue()
    buffer.close()

    fname = safe_filename(f"Form16_{bio.get('empcode', 'EMP')}_{fin_id}.pdf", default="Form16.pdf", ext=".pdf")
    response = make_response(pdf_out)
    response.headers['Content-Type'] = 'application/pdf'
    response.headers['Content-Disposition'] = f'attachment; filename="{fname}"'
    return response


@hrms_bp.route('/form16_process', methods=['GET', 'POST'])
def form16_process():
    if 'user_id' not in session:
        return redirect(url_for('auth.login'))
    if not is_portal_admin():
        return redirect(url_for('hrms.form16_generation'))

    fin_years = NavModel.get_all_fin_years()
    selected_fin_id = safe_str(request.form.get('fin_year') or request.args.get('fin_year'), 20) or _active_fin_id()

    ddos = DB.fetch_all("SELECT pk_ddoid as id, Description as name FROM DDO_Mst ORDER BY Description")
    locations = DB.fetch_all("SELECT pk_locid as id, locname as name FROM Location_Mst ORDER BY locname")
    departments = DB.fetch_all("SELECT pk_deptid as id, description as name FROM Department_Mst ORDER BY description")

    if request.method == 'POST':
        action = request.form.get('action')
        selected_emp_ids = request.form.getlist('emp_ids[]')
        if action == 'PROCESS' and selected_emp_ids:
            for eid in selected_emp_ids:
                eid_clean = safe_str(eid, 30)
                comp = PayrollModel.get_it_computation_data(eid_clean, selected_fin_id)
                if comp:
                    PayrollModel.save_it_computation(comp, eid_clean, selected_fin_id, session['user_id'])
            flash(f"Processed {len(selected_emp_ids)} employees for Form 16.", "success")
        elif action == 'UNPROCESS' and selected_emp_ids:
            for eid in selected_emp_ids:
                DB.execute("DELETE FROM SAL_ITaxComputation_Mst WHERE fk_empid = ? AND fk_finid = ?", [safe_str(eid, 30), selected_fin_id])
            flash(f"Unprocessed {len(selected_emp_ids)} employees.", "warning")

    f_ddo = safe_str(request.form.get('ddo'), 30)
    f_loc = safe_str(request.form.get('location'), 30)
    f_dept = safe_str(request.form.get('dept'), 30)

    base_query = """
        SELECT TOP 200 E.pk_empid, E.empcode, E.empname, D.designation, DP.description as dept_name,
               L.locname as location, S.description as section,
               CASE WHEN C.pk_compuid IS NOT NULL THEN 1 ELSE 0 END as is_processed
        FROM SAL_Employee_Mst E
        LEFT JOIN SAL_Designation_Mst D ON E.fk_desgid = D.pk_desgid
        LEFT JOIN Department_Mst DP ON E.fk_deptid = DP.pk_deptid
        LEFT JOIN Location_Mst L ON E.fk_locid = L.pk_locid
        LEFT JOIN SAL_Section_Mst S ON E.fk_sectionid = S.pk_sectionid
        LEFT JOIN SAL_ITaxComputation_Mst C ON C.fk_empid = E.pk_empid AND C.fk_finid = ?
        WHERE E.employeeleftstatus = 'N'
    """
    params = [selected_fin_id]
    if f_ddo:
        base_query += " AND E.fk_ddoid = ?"
        params.append(f_ddo)
    if f_loc:
        base_query += " AND E.fk_locid = ?"
        params.append(f_loc)
    if f_dept:
        base_query += " AND E.fk_deptid = ?"
        params.append(f_dept)
    base_query += " ORDER BY E.empname"

    employees = DB.fetch_all(base_query, params)
    processed = [e for e in employees if e.get('is_processed')]
    not_processed = [e for e in employees if not e.get('is_processed')]

    return render_template(
        'hrms/form16_process.html',
        fin_years=fin_years,
        selected_fin_id=selected_fin_id,
        ddos=ddos,
        locations=locations,
        departments=departments,
        not_processed=not_processed,
        processed=processed,
    )


@hrms_bp.route('/download_form16/<emp_id>/<fin_id>')
def download_form16(emp_id, fin_id):
    if 'user_id' not in session:
        return redirect(url_for('auth.login'))
    if not emp_id or emp_id == 'default':
        emp_id = session.get('emp_id')
    if not is_record_owner(emp_id, allow_admin=True):
        return "Access denied", 403
    return download_form16_pdf(emp_id, fin_id)


@hrms_bp.route('/tax_deduction_form')
def tax_deduction_form():
    if 'user_id' not in session:
        return redirect(url_for('auth.login'))
    return render_template('hrms/tax_deduction_form.html')


# ==============================================================================
# ANNUAL PROPERTY RETURN FORM (IDOR-PROOF)
# ==============================================================================

@hrms_bp.route('/property_return', methods=['GET', 'POST'])
def property_return():
    if 'user_id' not in session:
        return redirect(url_for('auth.login'))
    emp_id = session.get('emp_id')
    user_id = session['user_id']
    if not emp_id:
        flash("Employee record not linked.", "warning")
        return redirect(url_for('main.index'))

    edit_data = None
    if request.method == 'POST':
        action = request.form.get('action')
        if action == 'DELETE':
            pro_id = safe_int(request.form.get('pro_id'), 0)
            if pro_id and PropertyReturnModel.delete(pro_id, emp_id=emp_id):
                flash("Property return record deleted.", "success")
            else:
                flash("Failed to delete record or unauthorized.", "danger")
            return redirect(url_for('hrms.property_return'))

        if action == 'FETCH_LATEST':
            edit_data = PropertyReturnModel.get_latest_return(emp_id)
            if not edit_data:
                flash("No previous returns found to fetch from.", "info")
            else:
                flash("Latest return data fetched. Please review and save.", "success")
                if 'main' in edit_data:
                    edit_data['main']['PkAnnualID'] = None

        elif action == 'SUBMIT':
            pro_id = safe_int(request.form.get('pro_id'), 0)
            if not pro_id:
                flash("Please save the return before submitting for approval.", "warning")
            else:
                if PropertyReturnModel.submit_for_approval(pro_id, emp_id):
                    flash("Annual Property Return submitted for approval.", "success")
                else:
                    flash("Failed to submit return.", "danger")
            return redirect(url_for('hrms.property_return'))

        elif action == 'SAVE':
            try:
                PropertyReturnModel.save(request.form, emp_id, user_id)
                flash("Annual Property Return saved successfully.", "success")
            except PermissionError:
                flash("Unauthorized action.", "danger")
            except Exception:
                flash("Unable to save Annual Property Return.", "danger")
            return redirect(url_for('hrms.property_return'))

    if not edit_data:
        edit_id = safe_int(request.args.get('edit_id'), 0)
        if edit_id:
            edit_data = PropertyReturnModel.get_return_by_id(edit_id, emp_id=emp_id)

    returns = PropertyReturnModel.get_property_returns(emp_id)
    fin_years = PropertyReturnModel.get_fin_years()
    emp = PropertyReturnModel.get_employee_details(emp_id)

    return render_template(
        'hrms/property_return.html',
        returns=returns,
        fin_years=fin_years,
        emp=emp,
        edit_data=edit_data,
    )


@hrms_bp.route('/property_return/print/<int:pro_id>')
def print_property_return(pro_id):
    if 'user_id' not in session:
        return redirect(url_for('auth.login'))
    emp_id = session.get('emp_id')
    if not emp_id:
        abort(403)
    rec = PropertyReturnModel.get_return_by_id(pro_id, emp_id=None if is_portal_admin() else emp_id)
    if not rec or not rec.get('main'):
        abort(404)
    owner_emp_id = rec['main'].get('Fk_empid') or emp_id
    if not is_record_owner(owner_emp_id, allow_admin=True):
        abort(403)
    emp = PropertyReturnModel.get_employee_details(owner_emp_id) or {}
    fy_name = DB.fetch_scalar(
        "SELECT CAST(YEAR(date1) AS varchar) + '-' + CAST(YEAR(date2) AS varchar) FROM SAL_Financial_Year WHERE pk_finid = ?",
        [rec['main'].get('Fk_Finid')]
    ) or str(rec['main'].get('Fk_Finid') or '')

    headers = ['Section', 'S.No.', 'Property / Item / Loan Details', 'Location / Loanee', 'Value / Cost / Amount', 'Holder / Benamidar', 'Acquisition / Particulars', 'Remarks / Income']
    rows = []
    for i, m in enumerate(rec.get('movable') or [], 1):
        rows.append(['a) Movable Assets', str(i), m.get('Desc_O_Item') or '-', '-', m.get('Valuesinrs') or '-', m.get('Benamidar_Name') or '-', m.get('DateOfManner') or '-', m.get('Remarks') or '-'])
    for i, ln in enumerate(rec.get('loans') or [], 1):
        rows.append(['b) Loans', str(i), ln.get('LoanInSecure') or '-', ln.get('NameOfloanee') or '-', ln.get('AmountOfLoan') or '-', ln.get('NameAvailedLoan') or '-', ln.get('DateParticularLoan') or '-', ln.get('LoanRemarks') or '-'])
    for i, im in enumerate(rec.get('immovable') or [], 1):
        rows.append(['c) Immovable Property', str(i), im.get('TypeofProperty') or '-', im.get('PropertyLocated') or '-', f"{im.get('Plot_Agri_Land') or ''} / {im.get('BuildingArea') or ''}".strip(' /'), im.get('ownnameemployee') or '-', f"{im.get('ModeAcquisition') or ''} ({im.get('DetailsOfPerson') or ''})".strip(), im.get('AnnualIncome') or '-'])
    if not rows:
        rows.append(['NIL', '-', 'No assets or liabilities declared', '-', '-', '-', '-', '-'])

    pdf_buf = generate_crystal_pdf(
        title='ANNUAL PROPERTY RETURN STATEMENT (RULE 18, CONDUCT RULES 1966)',
        subtitle=f"FINANCIAL YEAR : {fy_name}",
        filters_meta=[
            ('Employee', f"[{emp.get('empcode', '')}] {emp.get('empname', '')}"),
            ('Designation', emp.get('designation') or '-'),
            ('Department', emp.get('dept_name') or '-'),
            ('Status', 'Submitted' if rec['main'].get('IsFinalApp') == 'Y' else 'Draft'),
        ],
        headers=headers,
        rows=rows,
        landscape_mode=True,
        signature_labels=['Signature of Government Employee', 'Head of Department / Controlling Officer', 'Registrar / Approving Authority'],
    )
    fname = safe_filename(f"Annual_Property_Return_{emp.get('empcode', 'EMP')}_{fy_name}.pdf", default="Annual_Property_Return.pdf", ext=".pdf")
    resp = make_response(pdf_buf.getvalue())
    resp.headers['Content-Type'] = 'application/pdf'
    resp.headers['Content-Disposition'] = f'inline; filename="{fname}"'
    return resp


# Register all extended Employee Portal routes (HRMS, Poll, Learning Management, SAR)
from app.blueprints.hrms_portal_ext import register_portal_ext_routes
register_portal_ext_routes(hrms_bp)
