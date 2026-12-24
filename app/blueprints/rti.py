import io
import math
from datetime import datetime
from flask import Blueprint, render_template, request, session, redirect, url_for, flash, make_response
from openpyxl import Workbook
from app.models import NavModel
from app.models.rti import RTIModel
from app.report_engine import generate_crystal_pdf
from app.security import is_portal_admin, safe_excel_cell, safe_int
from app.utils import get_pagination_range

rti_bp = Blueprint('rti', __name__, template_folder='../templates/rti')

# Exact 3 Top Menus / 22 Leaf Pages captured from Live https://hauiums.in/UMM/Admin_Home.aspx?MID=ODU=
RTI_MENU_CONFIG = {
    'Common Masters': {
        'Common Masters': {
            'Common Masters': [
                'Information Mode',
                'RTI Configuration',
                'Subject Master',
                'Application Type',
                'Applicant Identity',
                'SPIO Master',
                'Self Reply Master',
            ],
        }
    },
    'Transaction': {
        'Transaction': {
            'Transaction': [
                'RTI Application',
                'RTI Appeals',
                'RTI Received for Reply',
                'Legal Cell',
                'RTI Reply Page ASPIO',
                'RTI Self Reply Application',
            ],
        }
    },
    'Reports': {
        'Reports': {
            'Reports': [
                'RTI Applicant Report',
                'RTI Status Report',
                'RTI Application Received',
                'RTI Response',
                'RTI Monitoring Report',
                'RTI Quarterly Report',
                'RTI Annual Report',
                'RTI Detail Report',
                'RTI ASPIO Detail Report',
            ],
        }
    },
}


def _has_rti_access():
    uid = session.get('user_id')
    if not uid:
        return False
    if is_portal_admin(uid) or NavModel._is_super_admin(uid):
        return True
    try:
        mods = NavModel.get_user_modules(uid, session.get('selected_loc') or '') or []
        return any(str(m.get('pk_moduleId')) == '85' for m in mods)
    except Exception:
        return False


@rti_bp.before_request
def ensure_rti_module():
    if 'user_id' not in session:
        return redirect(url_for('auth.login'))
    if not _has_rti_access():
        return redirect(url_for('main.index'))
    session['current_module_id'] = 85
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


@rti_bp.route('/')
@rti_bp.route('/dashboard')
def dashboard():
    return redirect(url_for('main.analytics_module_dashboard', mod_id=85))


@rti_bp.route('/master/<slug>', methods=['GET', 'POST'])
def master_page(slug):
    if request.method == 'POST':
        act = (request.form.get('action') or 'SAVE').strip().upper()
        if act == 'DELETE':
            ok = RTIModel.delete_master(slug, request.form.get('id'))
            flash('Record deleted successfully.' if ok else 'Unable to delete record.', 'success' if ok else 'danger')
        else:
            ok, msg = RTIModel.save_master(slug, request.form, session.get('user_id'), session.get('selected_loc'))
            flash(msg, 'success' if ok else 'danger')
        return redirect(url_for('rti.master_page', slug=slug))

    titles = {
        'info_mode': ('Information Mode Master', 'List of Information Mode(s)'),
        'rti_config': ('RTI Configuration', 'List of Configuration'),
        'subject_master': ('Subject Master', 'List of Subject'),
        'application_type': ('Application Type', 'List of Application'),
        'applicant_identity': ('Applicant Identity Master', 'List of Applicant Identities'),
        'spio_master': ('SPIO Master', 'List of SPIO / ASPIO'),
        'self_reply_master': ('Self Reply Master', 'List of Self Reply Templates'),
    }
    heading, grid_heading = titles.get(slug, ('RTI Master', 'List'))
    page = max(1, safe_int(request.args.get('page'), 1))
    rows, total = RTIModel.get_master_rows(slug, page, 15)
    pagination, page_range = _paginate(page, 15, total)
    return render_template(
        'rti/master.html',
        slug=slug, heading=heading, grid_heading=grid_heading,
        rows=rows, pagination=pagination, page_range=page_range,
        today_dmy=datetime.now().strftime('%d/%m/%Y'),
    )


@rti_bp.route('/txn/<slug>', methods=['GET', 'POST'])
def txn_page(slug):
    if request.method == 'POST' and slug in ('rti_application', 'self_reply_app'):
        ok, msg = RTIModel.save_application(request.form, session.get('user_id'), session.get('selected_loc'))
        flash(msg, 'success' if ok else 'danger')
        return redirect(url_for('rti.txn_page', slug=slug))

    titles = {
        'rti_application': 'RTI Application Form',
        'rti_appeals': 'RTI Appeal Management',
        'received_for_reply': 'RTI Received for Reply',
        'legal_cell': 'Legal Cell',
        'asgio_reply': 'RTI Reply Page ASPIO',
        'self_reply_app': 'RTI Self Reply Application',
    }
    page = max(1, safe_int(request.args.get('page'), 1))
    filters = request.args.to_dict()
    cols, rows, total = RTIModel.get_transaction_rows(slug, filters, page, 15)
    pagination, page_range = _paginate(page, 15, total)
    return render_template(
        'rti/transaction.html',
        slug=slug, heading=titles.get(slug, 'RTI Transaction'),
        filters=filters, cols=cols, rows=rows, pagination=pagination, page_range=page_range,
        today_dmy=datetime.now().strftime('%d/%m/%Y'),
        app_types=RTIModel.get_app_types(),
    )


@rti_bp.route('/report/<slug>')
def report_page(slug):
    titles = {
        'applicant_report': 'RTI Applicant Report',
        'status_report': 'RTI Status Report',
        'app_received': 'RTI Received Report',
        'response_report': 'RTI Response Report',
        'monitoring_report': 'RTI Monitoring Report',
        'quarterly_report': 'RTI Quarterly Report',
        'annual_report': 'RTI Annual Report',
        'detail_report': 'RTI Detail Report',
        'asgio_detail_report': 'RTI ASPIO Detail Report',
    }
    heading = titles.get(slug, 'RTI Report')
    filters = request.args.to_dict()
    viewed = (request.args.get('view') == '1')
    exp = (request.args.get('export') or '').lower()
    headers, data = ([], [])
    if viewed or exp in ('pdf', 'excel'):
        headers, data = RTIModel.get_report_data(slug, filters)
    if exp == 'excel':
        return _export_excel(f'rti_{slug}.xlsx', headers, data)
    if exp == 'pdf':
        buf = generate_crystal_pdf(
            title=heading.upper(),
            subtitle=f'RTI Cell — CCS HAU, Hisar | Records: {len(data)}',
            filters_meta={'Report': heading, 'Records': len(data)},
            headers=headers or ['S.No.', 'Details'], rows=data, landscape_mode=True,
            signature_labels=['ASPIO / RTI Clerk', 'State Public Information Officer (SPIO)', 'First Appellate Authority'],
        )
        resp = make_response(buf.getvalue())
        resp.headers['Content-Type'] = 'application/pdf'
        resp.headers['Content-Disposition'] = f'inline; filename="rti_{slug}.pdf"'
        return resp

    return render_template(
        'rti/report.html',
        slug=slug, heading=heading, filters=filters, viewed=viewed,
        headers=headers, data=data, spios=RTIModel.get_spios(),
    )
