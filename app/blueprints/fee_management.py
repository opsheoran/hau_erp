import math
from datetime import datetime
from flask import Blueprint, abort, current_app, render_template, request, jsonify, session, redirect, url_for, flash, make_response
from app.blueprints.budget_reports_pdf import build_styled_excel_bytes
from app.db import DB
from app.models import NavModel
from app.models.fee_management import FeeManagementModel
from app.report_engine import generate_crystal_pdf
from app.security import is_portal_admin, safe_excel_cell, safe_filename, safe_int, safe_str
from app.utils import get_pagination_range

fee_bp = Blueprint('fee', __name__, template_folder='../templates/fee_management')

# Exact live menu & tab hierarchy captured from https://hauiums.in/UMM/Admin_Home.aspx?MID=NjQ=
FEE_MENU_CONFIG = {
    'Masters and Config.': {
        'Masters and Config.': {
            'Master & Configurations': [
                'Fee Structure Configuration',
                'Fee Type Master',
                'Fee Head Master',
                'Bank Master',
                'Fee Structure',
                'Late Fee Structure',
                'Exam Fee Configuration',
                'Fee Exemption Details',
            ]
        }
    },
    'Transaction': {
        'Transaction': {
            'Transactions Management': [
                'Student List',
                'Fee Collection',
                'Fee Refund',
                'Fee Cancel/Refund Approval',
            ]
        }
    },
    'Fee Reports': {
        'Fee Reports': {
            'Miscellaneous Reports': [
                'Fee Structure Report',
                'Fee Collections',
                'Fee Collections Head wise',
                'Fee Receipt',
                'Student Dues',
            ],
            'Online Payment': [
                'Student Online Transactions',
            ]
        }
    }
}


def _has_fee_access():
    uid = session.get('user_id')
    if not uid:
        return False
    if is_portal_admin(uid):
        return True
    loc_id = session.get('selected_loc') or ''
    try:
        rights = NavModel.get_user_page_rights(uid, loc_id)
        for r in rights:
            if str(r.get('fk_moduleId')) == '64' and r.get('AllowView'):
                return True
    except Exception:
        pass
    return False


@fee_bp.before_request
def ensure_fee_module():
    is_api = request.path.startswith('/fee/api/') or request.is_json
    if 'user_id' not in session:
        if is_api:
            return jsonify({'error': 'Unauthorized'}), 401
        return redirect(url_for('auth.login'))
    if not _has_fee_access():
        if is_api:
            return jsonify({'error': 'Forbidden: Fee Management access required'}), 403
        flash('Access Denied: You do not have Fee Management module rights at this location.', 'perm_denied')
        return redirect(url_for('main.index'))
    session['current_module_id'] = 64
    session['ui_mode'] = 'standard'


def _is_fee_admin():
    uid = session.get('user_id')
    return bool(uid and (is_portal_admin(uid) or NavModel._is_super_admin(uid)))


def _require_fee_perm(caption, write_action=None):
    """OWASP A01: Enforce per-page UM_UserPageRights/RolePageRights on every Fee Management route."""
    if _is_fee_admin():
        return {'AllowView': 1, 'AllowAdd': 1, 'AllowUpdate': 1, 'AllowDelete': 1}
    uid = session.get('user_id')
    loc_id = session.get('selected_loc') or ''
    captions = caption if isinstance(caption, (list, tuple)) else [caption]
    perm = None
    for cap in captions:
        p = NavModel.check_permission(uid, loc_id, cap)
        if p and p.get('AllowView'):
            perm = p
            break
    if not perm:
        cap_lbl = captions[0] if captions else 'this Fee Management page'
        abort(403, description=f'Access Denied: You do not have View right for "{cap_lbl}" at this location.')
    if write_action == 'DELETE' and not perm.get('AllowDelete'):
        cap_lbl = captions[0] if captions else 'this Fee Management page'
        abort(403, description=f'Access Denied: You do not have Delete right for "{cap_lbl}".')
    if write_action and write_action != 'DELETE' and not (perm.get('AllowAdd') or perm.get('AllowUpdate')):
        cap_lbl = captions[0] if captions else 'this Fee Management page'
        abort(403, description=f'Access Denied: You do not have Add/Update right for "{cap_lbl}".')
    return perm


def _fee_tabs(active_caption):
    tabs = []
    breadcrumb = []
    from app.utils import get_page_url
    is_adm = _is_fee_admin()
    uid = session.get('user_id')
    loc_id = session.get('selected_loc') or ''
    for main_cat, subs in FEE_MENU_CONFIG.items():
        for _, folders in subs.items():
            for folder_name, pages in folders.items():
                if active_caption in pages:
                    breadcrumb = [main_cat, folder_name, active_caption]
                    if len(pages) > 1:
                        for p in pages:
                            if not is_adm:
                                pr = NavModel.check_permission(uid, loc_id, p)
                                if not (pr and pr.get('AllowView')):
                                    continue
                            tabs.append({'name': p.replace(' (Fee)', ''), 'url': get_page_url(p), 'active': (p == active_caption)})
                    return tabs, breadcrumb
    return tabs, breadcrumb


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


def _export_excel(filename, headers, rows, title='FEE MANAGEMENT REPORT', subtitle=''):
    safe_headers = [safe_excel_cell(h) for h in (headers or ['Details'])]
    safe_rows = [[_excel_safe_val(v) for v in r] for r in (rows or [])]
    data_bytes = build_styled_excel_bytes(
        headers=safe_headers,
        rows=safe_rows,
        title=title or 'FEE MANAGEMENT REPORT',
        subtitle=subtitle or '',
        sheet_name='Fee Report',
    )
    fname = safe_filename(filename or 'fee_report.xlsx')
    if not fname.lower().endswith('.xlsx'):
        fname += '.xlsx'
    resp = make_response(data_bytes)
    resp.headers['Content-Type'] = 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet'
    resp.headers['Content-Disposition'] = f'attachment; filename="{fname}"'
    return resp


def _paginate_meta(page, per_page, total):
    total_pages = max(1, math.ceil(total / per_page))
    return (
        {'page': page, 'per_page': per_page, 'total': total, 'total_pages': total_pages, 'has_prev': page > 1, 'has_next': page < total_pages},
        get_pagination_range(page, total_pages)
    )


# ------------------------------------------------------------------
# API ENDPOINTS
# ------------------------------------------------------------------
@fee_bp.route('/api/structure_details/<int:st_id>')
def api_structure_details(st_id):
    _require_fee_perm(['Fee Structure', 'Fee Structure Report', 'Fee Collection', 'Fee Refund'])
    return jsonify(FeeManagementModel.get_fee_structure_details(st_id))


# ------------------------------------------------------------------
# 1. FEE STRUCTURE CONFIGURATION
# ------------------------------------------------------------------
@fee_bp.route('/structure_config', methods=['GET', 'POST'])
def structure_config():
    _require_fee_perm('Fee Structure Configuration', write_action='SAVE' if request.method == 'POST' else None)
    if request.method == 'POST':
        ok, msg = FeeManagementModel.save_structure_config(request.form.get('degree_id'), request.form.get('is_dept_based'))
        flash(msg, 'success' if ok else 'danger')
        return redirect(url_for('fee.structure_config'))
    page = max(1, safe_int(request.args.get('page'), 1))
    items, total = FeeManagementModel.get_structure_configs_paginated(page=page, per_page=10)
    pagination, page_range = _paginate_meta(page, 10, total)
    tabs, bc = _fee_tabs('Fee Structure Configuration')
    return render_template('fee_management/structure_config.html',
                           items=items, degrees=FeeManagementModel.get_degrees(),
                           pagination=pagination, page_range=page_range,
                           fee_tabs=tabs, fee_breadcrumb=bc)


# ------------------------------------------------------------------
# 2. FEE TYPE MASTER
# ------------------------------------------------------------------
@fee_bp.route('/fee_type_master', methods=['GET', 'POST'])
def fee_type_master():
    act = (request.form.get('action') or 'SAVE').strip().upper() if request.method == 'POST' else None
    _require_fee_perm('Fee Type Master', write_action=act)
    if request.method == 'POST':
        action = (request.form.get('action') or 'SAVE').strip().upper()
        if action == 'DELETE':
            FeeManagementModel.delete_fee_type(request.form.get('id'))
            flash('Fee Type deleted successfully.', 'success')
        else:
            ok, msg = FeeManagementModel.save_fee_type(request.form)
            flash(msg, 'success' if ok else 'danger')
        return redirect(url_for('fee.fee_type_master'))
    tabs, bc = _fee_tabs('Fee Type Master')
    return render_template('fee_management/fee_type_master.html',
                           items=FeeManagementModel.get_fee_types(),
                           fee_tabs=tabs, fee_breadcrumb=bc)


# ------------------------------------------------------------------
# 3. FEE HEAD MASTER
# ------------------------------------------------------------------
@fee_bp.route('/fee_head_master', methods=['GET', 'POST'])
def fee_head_master():
    act = (request.form.get('action') or 'SAVE').strip().upper() if request.method == 'POST' else None
    _require_fee_perm('Fee Head Master', write_action=act)
    if request.method == 'POST':
        action = (request.form.get('action') or 'SAVE').strip().upper()
        if action == 'DELETE':
            FeeManagementModel.delete_fee_head(request.form.get('id'))
            flash('Fee Head deleted successfully.', 'success')
        else:
            ok, msg = FeeManagementModel.save_fee_head(request.form)
            flash(msg, 'success' if ok else 'danger')
        return redirect(url_for('fee.fee_head_master'))
    page = max(1, safe_int(request.args.get('page'), 1))
    items, total = FeeManagementModel.get_fee_heads_paginated(page=page, per_page=10)
    pagination, page_range = _paginate_meta(page, 10, total)
    tabs, bc = _fee_tabs('Fee Head Master')
    return render_template('fee_management/fee_head_master.html',
                           items=items, fee_types=FeeManagementModel.get_fee_types(),
                           pagination=pagination, page_range=page_range,
                           fee_tabs=tabs, fee_breadcrumb=bc)


# ------------------------------------------------------------------
# 4. BANK MASTER
# ------------------------------------------------------------------
@fee_bp.route('/bank_master', methods=['GET', 'POST'])
def bank_master():
    act = (request.form.get('action') or 'SAVE').strip().upper() if request.method == 'POST' else None
    _require_fee_perm('Bank Master', write_action=act)
    if request.method == 'POST':
        action = (request.form.get('action') or 'SAVE').strip().upper()
        if action == 'DELETE':
            FeeManagementModel.delete_bank(request.form.get('id'))
            flash('Bank deleted successfully.', 'success')
        else:
            ok, msg = FeeManagementModel.save_bank(request.form)
            flash(msg, 'success' if ok else 'danger')
        return redirect(url_for('fee.bank_master'))
    tabs, bc = _fee_tabs('Bank Master')
    return render_template('fee_management/bank_master.html',
                           items=FeeManagementModel.get_banks(),
                           fee_tabs=tabs, fee_breadcrumb=bc)


# ------------------------------------------------------------------
# 5. FEE STRUCTURE
# ------------------------------------------------------------------
@fee_bp.route('/fee_structure', methods=['GET', 'POST'])
def fee_structure():
    act = (request.form.get('action') or 'SAVE').strip().upper() if request.method == 'POST' else None
    _require_fee_perm('Fee Structure', write_action=act)
    if request.method == 'POST':
        action = (request.form.get('action') or 'SAVE').strip().upper()
        if action == 'DELETE':
            FeeManagementModel.delete_fee_structure(request.form.get('id'))
            flash('Fee Structure deleted successfully.', 'success')
        else:
            ok, msg = FeeManagementModel.save_fee_structure(request.form)
            flash(msg, 'success' if ok else 'danger')
        return redirect(url_for('fee.fee_structure'))
    page = max(1, safe_int(request.args.get('page'), 1))
    items, total = FeeManagementModel.get_fee_structures_paginated(page=page, per_page=10)
    pagination, page_range = _paginate_meta(page, 10, total)
    tabs, bc = _fee_tabs('Fee Structure')
    return render_template('fee_management/fee_structure.html',
                           items=items,
                           sessions=FeeManagementModel.get_sessions(),
                           degrees=FeeManagementModel.get_degrees(),
                           seat_types=FeeManagementModel.get_seat_types(),
                           departments=FeeManagementModel.get_departments(),
                           semesters=FeeManagementModel.get_semesters(),
                           fee_heads=FeeManagementModel.get_fee_heads(),
                           pagination=pagination, page_range=page_range,
                           fee_tabs=tabs, fee_breadcrumb=bc)


# ------------------------------------------------------------------
# 6. LATE FEE STRUCTURE
# ------------------------------------------------------------------
@fee_bp.route('/late_fee_structure', methods=['GET', 'POST'])
def late_fee_structure():
    _require_fee_perm('Late Fee Structure', write_action='SAVE' if request.method == 'POST' else None)
    if request.method == 'POST':
        ok, msg = FeeManagementModel.save_late_fee(request.form, session.get('user_id'))
        flash(msg, 'success' if ok else 'danger')
        return redirect(url_for('fee.late_fee_structure'))
    page = max(1, safe_int(request.args.get('page'), 1))
    items, total = FeeManagementModel.get_late_fees_paginated(page=page, per_page=10)
    pagination, page_range = _paginate_meta(page, 10, total)
    tabs, bc = _fee_tabs('Late Fee Structure')
    return render_template('fee_management/late_fee_structure.html',
                           items=items, sessions=FeeManagementModel.get_sessions(),
                           degrees=FeeManagementModel.get_degrees(),
                           departments=FeeManagementModel.get_departments(),
                           semesters=FeeManagementModel.get_semesters(),
                           today_s=datetime.now().strftime('%d/%b/%Y'),
                           pagination=pagination, page_range=page_range,
                           fee_tabs=tabs, fee_breadcrumb=bc)


# ------------------------------------------------------------------
# 7. EXAM FEE CONFIGURATION
# ------------------------------------------------------------------
@fee_bp.route('/exam_fee_config', methods=['GET', 'POST'])
def exam_fee_config():
    _require_fee_perm('Exam Fee Configuration', write_action='SAVE' if request.method == 'POST' else None)
    if request.method == 'POST':
        ok, msg = FeeManagementModel.save_exam_fee_config(request.form, session.get('user_id'))
        flash(msg, 'success' if ok else 'danger')
        return redirect(url_for('fee.exam_fee_config'))
    page = max(1, safe_int(request.args.get('page'), 1))
    items, total = FeeManagementModel.get_exam_fee_configs_paginated(page=page, per_page=10)
    pagination, page_range = _paginate_meta(page, 10, total)
    tabs, bc = _fee_tabs('Exam Fee Configuration')
    return render_template('fee_management/exam_fee_config.html',
                           items=items, sessions=FeeManagementModel.get_sessions(),
                           degrees=FeeManagementModel.get_degrees(),
                           departments=FeeManagementModel.get_departments(),
                           semesters=FeeManagementModel.get_semesters(),
                           pagination=pagination, page_range=page_range,
                           fee_tabs=tabs, fee_breadcrumb=bc)


# ------------------------------------------------------------------
# 8. FEE EXEMPTION DETAILS
# ------------------------------------------------------------------
@fee_bp.route('/exemption', methods=['GET', 'POST'])
def exemption():
    act = (request.form.get('action') or 'SAVE').strip().upper() if request.method == 'POST' else None
    _require_fee_perm('Fee Exemption Details', write_action=act)
    if request.method == 'POST':
        action = (request.form.get('action') or 'SAVE').strip().upper()
        if action == 'DELETE':
            FeeManagementModel.delete_exemption(request.form.get('id'))
            flash('Fee Exemption deleted successfully.', 'success')
        else:
            ok, msg = FeeManagementModel.save_exemption(request.form, request.form.getlist('degree_ids'))
            flash(msg, 'success' if ok else 'danger')
        return redirect(url_for('fee.exemption'))
    page = max(1, safe_int(request.args.get('page'), 1))
    items, total = FeeManagementModel.get_exemptions_paginated(page=page, per_page=10)
    pagination, page_range = _paginate_meta(page, 10, total)
    tabs, bc = _fee_tabs('Fee Exemption Details')
    return render_template('fee_management/exemption.html',
                           items=items, sessions=FeeManagementModel.get_sessions(),
                           categories=FeeManagementModel.get_categories(),
                           degrees=FeeManagementModel.get_degrees(),
                           fee_heads=FeeManagementModel.get_fee_heads(),
                           pagination=pagination, page_range=page_range,
                           fee_tabs=tabs, fee_breadcrumb=bc)


# ------------------------------------------------------------------
# 9. STUDENT LIST (FACILITY)
# ------------------------------------------------------------------
@fee_bp.route('/student_list')
def student_list():
    _require_fee_perm('Student List')
    filters = {k: request.args.get(k, '') for k in ('college_id', 'session_id', 'degree_id', 'department_id', 'semester_id', 'student_name', 'admission_no', 'fetch')}
    rows = FeeManagementModel.get_student_list(filters) if filters['fetch'] == '1' else []
    tabs, bc = _fee_tabs('Student List')
    return render_template('fee_management/student_list.html',
                           filters=filters, rows=rows,
                           colleges=FeeManagementModel.get_colleges(session.get('selected_loc')),
                           sessions=FeeManagementModel.get_sessions(),
                           degrees=FeeManagementModel.get_degrees(),
                           departments=FeeManagementModel.get_departments(),
                           semesters=FeeManagementModel.get_semesters(),
                           fee_tabs=tabs, fee_breadcrumb=bc)


# ------------------------------------------------------------------
# 10-11. FEE COLLECTION & FEE REFUND
# ------------------------------------------------------------------
def _render_collection_or_refund(mode):
    caption = 'Fee Collection' if mode == 'C' else 'Fee Refund'
    act = (request.form.get('action') or '').strip().upper() if request.method == 'POST' else None
    _require_fee_perm(caption, write_action='SAVE' if act == 'SAVE' else None)
    admission_no = safe_str(request.values.get('admission_no'), 50)
    if request.method == 'POST' and (request.form.get('action') or '').upper() == 'SAVE':
        ok, msg, _ = FeeManagementModel.save_fee_transaction(request.form, session.get('user_id'), mode=mode)
        flash(msg, 'success' if ok else 'danger')
        return redirect(url_for('fee.fee_collection' if mode == 'C' else 'fee.fee_refund', admission_no=admission_no))
    student, due_heads, receipts = FeeManagementModel.lookup_student_for_fee(admission_no) if admission_no else (None, [], [])
    total_due = sum(float(h['due_amt'] or 0) for h in due_heads)
    paid_info = {'paid': 0.0, 'refunded': 0.0, 'net': 0.0, 'balance': total_due, 'receipts': []}
    if student and student.get('fk_curr_session'):
        p, r, recs = FeeManagementModel.get_semester_paid_status(student['pk_sid'], student['fk_curr_session'], student['fk_semesterid'] or 1)
        net = round(p - r, 2)
        paid_info = {'paid': p, 'refunded': r, 'net': net, 'balance': round(max(total_due - max(net, 0), 0), 2), 'receipts': recs}
    tabs, bc = _fee_tabs(caption)
    return render_template('fee_management/fee_collection.html',
                           mode=mode, heading=caption, admission_no=admission_no,
                           student=student, due_heads=due_heads, total_due=total_due, paid_info=paid_info,
                           receipts=receipts, banks=FeeManagementModel.get_banks(),
                           fee_tabs=tabs, fee_breadcrumb=bc)


@fee_bp.route('/collection', methods=['GET', 'POST'])
def fee_collection():
    return _render_collection_or_refund('C')


@fee_bp.route('/refund', methods=['GET', 'POST'])
def fee_refund():
    return _render_collection_or_refund('R')


# ------------------------------------------------------------------
# 12. FEE CANCEL/REFUND APPROVAL
# ------------------------------------------------------------------
@fee_bp.route('/cancel_refund_approval', methods=['GET', 'POST'])
def cancel_refund_approval():
    act = (request.form.get('action') or '').strip().upper() if request.method == 'POST' else None
    _require_fee_perm('Fee Cancel/Refund Approval', write_action=act if act in ('APPROVE', 'REJECT') else None)
    filters = {k: request.values.get(k, '') for k in ('session_id', 'college_id', 'degree_id', 'department_id', 'semester_id', 'req_type', 'fetch')}
    if request.method == 'POST':
        action = (request.form.get('action') or '').strip().upper()
        if action in ('APPROVE', 'REJECT'):
            st = 'A' if action == 'APPROVE' else 'R'
            app_id = request.form.get('id')
            if not app_id:
                flash('No cancel/refund record selected.', 'warning')
            else:
                _ok, cat, msg = FeeManagementModel.update_cancel_refund_status(app_id, st, session.get('user_id'))
                flash(msg, cat)
            redir = {k: v for k, v in filters.items() if v}
            redir['fetch'] = '1'
            return redirect(url_for('fee.cancel_refund_approval', **redir))
    rows = FeeManagementModel.get_cancel_refund_requests(filters) if filters['fetch'] == '1' else []
    tabs, bc = _fee_tabs('Fee Cancel/Refund Approval')
    return render_template('fee_management/cancel_refund_approval.html',
                           filters=filters, rows=rows,
                           sessions=FeeManagementModel.get_sessions(),
                           colleges=FeeManagementModel.get_colleges(session.get('selected_loc')),
                           degrees=FeeManagementModel.get_degrees(),
                           departments=FeeManagementModel.get_departments(),
                           semesters=FeeManagementModel.get_semesters(),
                           fee_tabs=tabs, fee_breadcrumb=bc)


# ------------------------------------------------------------------
# 13-18. FEE REPORTS & ONLINE TRANSACTIONS
# ------------------------------------------------------------------
@fee_bp.route('/report_structure')
def report_structure():
    _require_fee_perm('Fee Structure Report')
    ses_id = safe_int(request.args.get('session_id'), 0)
    deg_id = safe_int(request.args.get('degree_id'), 0)
    page = max(1, safe_int(request.args.get('page'), 1))
    items, total = FeeManagementModel.get_fee_structures_paginated(page=page, per_page=15, session_id=ses_id, degree_id=deg_id)
    exp = (request.args.get('export') or '').lower()
    f_headers = ['S.No.', 'Admitted Session', 'Degree Name', 'Total Amount (Rs.)']
    f_rows = [[i + 1, r['sessionname'], r['degree_display'], f"{float(r['total_amount'] or 0):.2f}"] for i, r in enumerate(items)]
    if exp == 'excel':
        return _export_excel('fee_structure_report.xlsx', f_headers, f_rows, title='FEE STRUCTURE REPORT', subtitle=f'Total Structures: {total}')
    if exp == 'pdf':
        buf = generate_crystal_pdf(
            title='FEE STRUCTURE REPORT', subtitle='University Approved Semester Fee Structures',
            filters_meta={'Total Structures': total}, headers=f_headers, rows=f_rows, landscape_mode=False,
            signature_labels=['Fee Clerk', 'Accounts Officer', 'Registrar / Dean'],
        )
        resp = make_response(buf.getvalue())
        resp.headers['Content-Type'] = 'application/pdf'
        resp.headers['Content-Disposition'] = 'inline; filename="fee_structure_report.pdf"'
        return resp
    pagination, page_range = _paginate_meta(page, 15, total)
    tabs, bc = _fee_tabs('Fee Structure Report')
    return render_template('fee_management/report_structure.html',
                           items=items, session_id=ses_id, degree_id=deg_id,
                           sessions=FeeManagementModel.get_sessions(), degrees=FeeManagementModel.get_degrees(),
                           pagination=pagination, page_range=page_range,
                           fee_tabs=tabs, fee_breadcrumb=bc)


@fee_bp.route('/report_structure/<int:st_id>/<fmt>')
def report_structure_single(st_id, fmt):
    """Per-row FeeStructure.pdf / Excel export matching live FeeStructurerpt.aspx."""
    _require_fee_perm(['Fee Structure Report', 'Fee Structure'])
    rows = FeeManagementModel.get_fee_structure_details(st_id)
    from app.db import DB
    hdr = DB.fetch_one("""
        SELECT ISNULL(SES.sessionname, '') AS sessionname,
               ISNULL(D.degreename, '') + CASE WHEN ISNULL(ST.seatype, '') <> '' THEN ' (' + ST.seatype + ')' ELSE '' END AS degree_display
        FROM FMS_FeeStructure_Mst M
        LEFT JOIN SMS_AcademicSession_Mst SES ON M.SsessionId = SES.pk_sessionid
        LEFT JOIN SMS_Degree_Mst D ON M.DegreeId = D.pk_degreeid
        LEFT JOIN SMS_SeatType_Mst ST ON M.Fk_Seatid = ST.pk_seatypeid
        WHERE M.Pk_stid = ?
    """, [st_id]) or {'sessionname': '', 'degree_display': f'Structure #{st_id}'}
    headers = ['S.No.', 'Semester', 'Fee Head', 'Amount (Rs.)']
    data = [[i + 1, r['semester_name'], r['head_name'], f"{float(r['amount'] or 0):.2f}"] for i, r in enumerate(rows)]
    tot = sum(float(r['amount'] or 0) for r in rows)
    if fmt.lower() == 'excel':
        return _export_excel(
            f'FeeStructure_{st_id}.xlsx', headers, data + [['', '', 'TOTAL', f'{tot:.2f}']],
            title='FEE STRUCTURE DETAILS',
            subtitle=f"{hdr['degree_display']} — Session: {hdr['sessionname']}",
        )
    buf = generate_crystal_pdf(
        title='FEE STRUCTURE DETAILS',
        subtitle=f"{hdr['degree_display']} — Session: {hdr['sessionname']}",
        filters_meta={'Structure ID': st_id, 'Heads': len(rows)},
        headers=headers, rows=data, totals_row=['', '', 'TOTAL', f'{tot:,.2f}'],
        landscape_mode=False, amount_in_words_value=tot,
        signature_labels=['Fee Clerk', 'Accounts Officer', 'Registrar / Dean'],
    )
    resp = make_response(buf.getvalue())
    resp.headers['Content-Type'] = 'application/pdf'
    resp.headers['Content-Disposition'] = f'inline; filename="{safe_filename(f"FeeStructure_{st_id}.pdf")}"'
    return resp


def _render_collections(caption, headwise=False, is_receipt=False):
    _require_fee_perm(caption)
    today_dmy = datetime.now().strftime('%d/%m/%Y')
    first_dmy = datetime.now().strftime('01/%m/%Y')
    filters = {
        'receipt_for': request.args.get('receipt_for', ''),
        'receipt_type': request.args.get('receipt_type', ''),
        'from_date': request.args.get('from_date', first_dmy if is_receipt else today_dmy),
        'to_date': request.args.get('to_date', today_dmy),
        'session_id': request.args.get('session_id', ''),
        'college_id': request.args.get('college_id', ''),
        'degree_id': request.args.get('degree_id', ''),
        'department_id': request.args.get('department_id', ''),
        'semester_id': request.args.get('semester_id', ''),
        'receipt_no': request.args.get('receipt_no', ''),
        'student_name': request.args.get('student_name', ''),
        'admission_no': request.args.get('admission_no', ''),
        'pay_mode': request.args.get('pay_mode', ''),
        'report_for': request.args.get('report_for', 'R'),
        'fetch': request.args.get('fetch', ''),
    }
    exp = (request.args.get('export') or '').lower()
    rows = FeeManagementModel.get_collections_report(filters, headwise=headwise) if (filters['fetch'] == '1' or exp in ('excel', 'pdf')) else []
    if headwise:
        c_headers = ['S.No.', 'Fee Head', 'Fee Type', 'Receipts', 'Due Amt', 'Paid Amt', 'Exempt Amt', 'Late Fine']
        c_rows = [[i + 1, r['head_name'], r['fee_type'], r['receipt_count'], f"{float(r['total_due'] or 0):.2f}", f"{float(r['total_paid'] or 0):.2f}", f"{float(r['total_exempt'] or 0):.2f}", f"{float(r['total_fine'] or 0):.2f}"] for i, r in enumerate(rows)]
        tot_paid = sum(float(r['total_paid'] or 0) for r in rows)
        tot_row = ['', 'GRAND TOTAL', '', sum(int(r['receipt_count'] or 0) for r in rows), f"{sum(float(r['total_due'] or 0) for r in rows):,.2f}", f'{tot_paid:,.2f}', f"{sum(float(r['total_exempt'] or 0) for r in rows):,.2f}", f"{sum(float(r['total_fine'] or 0) for r in rows):,.2f}"]
    else:
        c_headers = ['S.No.', 'Receipt No', 'Date', 'Admission No', 'Student Name', 'Degree', 'Mode', 'Due', 'Paid', 'Exempt', 'Fine']
        c_rows = [[i + 1, r['receipt_no'], r['pay_date'], r['admission_no'], r['student_name'], r['degreename'], r['pay_mode'], f"{float(r['due_amt'] or 0):.2f}", f"{float(r['pay_amt'] or 0):.2f}", f"{float(r['exemp_amt'] or 0):.2f}", f"{float(r['late_fine'] or 0):.2f}"] for i, r in enumerate(rows)]
        tot_paid = sum(float(r['pay_amt'] or 0) for r in rows)
        tot_row = ['', '', 'GRAND TOTAL', '', f'{len(rows)} Receipts', '', '', f"{sum(float(r['due_amt'] or 0) for r in rows):,.2f}", f'{tot_paid:,.2f}', f"{sum(float(r['exemp_amt'] or 0) for r in rows):,.2f}", f"{sum(float(r['late_fine'] or 0) for r in rows):,.2f}"]
    if exp == 'excel':
        return _export_excel(
            'fee_collections_headwise.xlsx' if headwise else 'fee_collections.xlsx',
            c_headers, c_rows + ([tot_row] if c_rows else []),
            title=f'FEE MANAGEMENT — {caption.upper()}',
            subtitle=f"Period: {filters['from_date']} to {filters['to_date']} | Records: {len(c_rows)}",
        )
    if exp == 'pdf':
        if is_receipt:
            from app.fee_receipt_pdf import generate_fee_receipt_pdf
            receipt_objs = []
            for r in rows[:50]:
                full = FeeManagementModel.get_receipt_full_details(r['id'])
                if full:
                    receipt_objs.append(full)
            if not receipt_objs:
                flash('No fee receipts found for the selected filters.', 'warning')
                return redirect(url_for('fee.report_receipt', **{k: v for k, v in filters.items() if v}))
            buf = generate_fee_receipt_pdf(receipt_objs)
            resp = make_response(buf.getvalue())
            resp.headers['Content-Type'] = 'application/pdf'
            resp.headers['Content-Disposition'] = 'inline; filename="CCS_HAU_Fee_Receipt.pdf"'
            return resp
        rpt_mode_label = 'Student Wise' if filters['report_for'] == 'S' else 'Receipt Wise'
        buf = generate_crystal_pdf(
            title=f'FEE MANAGEMENT — {caption.upper()}',
            subtitle=f"{'Head Wise Summary' if headwise else rpt_mode_label} | Period: {filters['from_date']} to {filters['to_date']}",
            filters_meta={'From': filters['from_date'], 'To': filters['to_date'], 'Mode': filters['pay_mode'] or 'All'},
            headers=c_headers, rows=c_rows, totals_row=tot_row, landscape_mode=True,
            amount_in_words_value=tot_paid, signature_labels=['Cashier / Fee Clerk', 'Accounts Officer', 'Dean / Comptroller'],
        )
        resp = make_response(buf.getvalue())
        resp.headers['Content-Type'] = 'application/pdf'
        resp.headers['Content-Disposition'] = f'inline; filename="fee_{"headwise" if headwise else "collections"}.pdf"'
        return resp
    tabs, bc = _fee_tabs(caption)
    return render_template('fee_management/report_collections.html',
                           heading=caption, headwise=headwise, is_receipt=is_receipt,
                           filters=filters, rows=rows,
                           sessions=FeeManagementModel.get_sessions(),
                           colleges=FeeManagementModel.get_colleges(session.get('selected_loc')),
                           degrees=FeeManagementModel.get_degrees(),
                           departments=FeeManagementModel.get_departments(),
                           semesters=FeeManagementModel.get_semesters(),
                           fee_tabs=tabs, fee_breadcrumb=bc)


@fee_bp.route('/receipt/<int:col_id>/pdf')
def receipt_pdf(col_id):
    """Official CCS HAU Fee Receipt PDF (Original + Duplicate) matching live Recept.aspx."""
    _require_fee_perm(['Fee Receipt', 'Fee Collection', 'Fee Refund', 'Fee Collections'])
    from app.fee_receipt_pdf import generate_fee_receipt_pdf
    rec = FeeManagementModel.get_receipt_full_details(col_id)
    if not rec:
        flash('Fee receipt not found.', 'warning')
        return redirect(url_for('fee.report_receipt'))
    buf = generate_fee_receipt_pdf(rec)
    fname = safe_filename(f"Fee_Receipt_{rec['receipt_no'] or col_id}.pdf", default=f"Fee_Receipt_{col_id}.pdf", ext=".pdf")
    resp = make_response(buf.getvalue())
    resp.headers['Content-Type'] = 'application/pdf'
    resp.headers['Content-Disposition'] = f'inline; filename="{fname}"'
    return resp


@fee_bp.route('/receipt/<int:col_id>/view')
def receipt_view(col_id):
    """Official Fee Collection Details view matching live FeeCollection_View.aspx."""
    _require_fee_perm(['Fee Receipt', 'Fee Collection', 'Fee Refund', 'Fee Collections'])
    rec = FeeManagementModel.get_receipt_full_details(col_id)
    if not rec:
        flash('Fee receipt not found.', 'warning')
        return redirect(url_for('fee.report_receipt'))
    tabs, bc = _fee_tabs('Fee Receipt')
    return render_template('fee_management/fee_receipt_detail.html',
                           receipt=rec, fee_tabs=tabs, fee_breadcrumb=bc)


@fee_bp.route('/report_collections')
def report_collections():
    return _render_collections('Fee Collections', headwise=False)


@fee_bp.route('/report_collections_headwise')
def report_collections_headwise():
    return _render_collections('Fee Collections Head wise', headwise=True)


@fee_bp.route('/report_receipt')
def report_receipt():
    return _render_collections('Fee Receipt', headwise=False, is_receipt=True)


@fee_bp.route('/report_dues')
def report_dues():
    _require_fee_perm('Student Dues')
    filters = {k: request.args.get(k, '') for k in ('session_id', 'college_id', 'degree_id', 'department_id', 'semester_id', 'admission_no', 'student_name', 'only_dues', 'fetch')}
    exp = (request.args.get('export') or '').lower()
    rows = FeeManagementModel.get_student_dues(filters) if (filters['fetch'] == '1' or exp in ('excel', 'pdf')) else []
    if filters['only_dues']:
        rows = [r for r in rows if float(r['balance_due'] or 0) > 0]
    d_headers = ['S.No.', 'Admission No', 'Student Name', 'Degree', 'Class', 'Total Due', 'Total Paid', 'Exempt', 'Balance Due']
    d_rows = [[i + 1, r['admission_no'], r['student_name'], r['degreename'], r['semester_roman'], f"{float(r['total_due'] or 0):.2f}", f"{float(r['total_paid'] or 0):.2f}", f"{float(r['total_exempt'] or 0):.2f}", f"{float(r['balance_due'] or 0):.2f}"] for i, r in enumerate(rows)]
    tot_bal = sum(float(r['balance_due'] or 0) for r in rows)
    tot_row = ['', '', 'GRAND TOTAL', f'{len(rows)} Students', '', f"{sum(float(r['total_due'] or 0) for r in rows):,.2f}", f"{sum(float(r['total_paid'] or 0) for r in rows):,.2f}", f"{sum(float(r['total_exempt'] or 0) for r in rows):,.2f}", f'{tot_bal:,.2f}']
    if exp == 'excel':
        return _export_excel(
            'student_dues.xlsx', d_headers, d_rows + ([tot_row] if d_rows else []),
            title='STUDENT FEE DUES REPORT', subtitle=f'Pending Fee Balance Statement | Students: {len(rows)}',
        )
    if exp == 'pdf':
        buf = generate_crystal_pdf(
            title='STUDENT FEE DUES REPORT', subtitle='Pending Fee Balance Statement',
            filters_meta={'Total Students': len(rows)}, headers=d_headers, rows=d_rows, totals_row=tot_row,
            landscape_mode=True, amount_in_words_value=tot_bal,
            signature_labels=['Fee Clerk', 'Accounts Officer', 'Dean of College'],
        )
        resp = make_response(buf.getvalue())
        resp.headers['Content-Type'] = 'application/pdf'
        resp.headers['Content-Disposition'] = 'inline; filename="student_dues.pdf"'
        return resp
    tabs, bc = _fee_tabs('Student Dues')
    return render_template('fee_management/report_dues.html',
                           filters=filters, rows=rows,
                           sessions=FeeManagementModel.get_sessions(),
                           colleges=FeeManagementModel.get_colleges(session.get('selected_loc')),
                           degrees=FeeManagementModel.get_degrees(),
                           departments=FeeManagementModel.get_departments(),
                           semesters=FeeManagementModel.get_semesters(),
                           fee_tabs=tabs, fee_breadcrumb=bc)


@fee_bp.route('/online_transactions')
def online_transactions():
    _require_fee_perm(['Student Online Transactions', 'Online Payment', 'Online Transaction Details'])
    enroll_no = safe_str(request.args.get('enroll_no'), 50)
    student, txns = FeeManagementModel.get_online_transactions(enroll_no) if enroll_no else (None, [])
    tabs, bc = _fee_tabs('Student Online Transactions')
    return render_template('fee_management/online_transactions.html',
                           enroll_no=enroll_no, student=student, txns=txns,
                           fee_tabs=tabs, fee_breadcrumb=bc)


@fee_bp.route('/')
@fee_bp.route('/dashboard')
def dashboard():
    sessions = DB.fetch_all("""
        SELECT DISTINCT S.pk_sessionid AS id, LTRIM(RTRIM(S.sessionname)) AS name, S.sessionorder
        FROM FMS_Feecollection_Mst M
        INNER JOIN SMS_AcademicSession_Mst S ON M.CsessionId = S.pk_sessionid
        ORDER BY S.sessionorder DESC, S.pk_sessionid DESC
    """) or []
    from app.models.dashboard_scope import DashboardScopeModel
    scope = DashboardScopeModel.resolve(session.get('user_id'), session.get('emp_id'), session.get('selected_loc'))
    role = scope['role']
    allowed_cids = scope.get('college_ids') or []

    default_session = int(sessions[0]['id']) if sessions else 0
    if role in ('dean', 'office_loc') and allowed_cids:
        ph_c = ','.join(['?'] * len(allowed_cids))
        colleges = DB.fetch_all(
            f"SELECT pk_collegeid AS id, LTRIM(RTRIM(collegename)) AS name FROM SMS_College_Mst WHERE pk_collegeid IN ({ph_c}) ORDER BY LTRIM(RTRIM(collegename))",
            allowed_cids,
        ) or []
    elif role in ('hod', 'teacher'):
        colleges = []
    else:
        colleges = DB.fetch_all("""
            SELECT pk_collegeid AS id, LTRIM(RTRIM(collegename)) AS name
            FROM SMS_College_Mst
            ORDER BY LTRIM(RTRIM(collegename))
        """) or []

    if role == 'dean_pgs':
        degrees = DB.fetch_all(f"""
            SELECT pk_degreeid AS id, LTRIM(RTRIM(degreename)) AS name
            FROM SMS_Degree_Mst D
            WHERE {DashboardScopeModel.pg_degree_sql('D')}
            ORDER BY LTRIM(RTRIM(degreename))
        """) or []
    else:
        degrees = DB.fetch_all("""
            SELECT pk_degreeid AS id, LTRIM(RTRIM(degreename)) AS name
            FROM SMS_Degree_Mst
            ORDER BY LTRIM(RTRIM(degreename))
        """) or []
    return render_template(
        'fee_management/dashboard.html',
        sessions=sessions,
        default_session=default_session,
        colleges=colleges,
        degrees=degrees,
        dash_scope=scope,
    )


@fee_bp.route('/api/dashboard_stats')
def dashboard_stats_api():
    from app.models.dashboard_scope import DashboardScopeModel
    scope = DashboardScopeModel.resolve(session.get('user_id'), session.get('emp_id'), session.get('selected_loc'))
    role = scope['role']
    allowed_cids = scope.get('college_ids') or []

    session_id = safe_int(request.args.get('session_id'), 0)
    college_id = safe_int(request.args.get('college_id'), 0)
    degree_id = safe_int(request.args.get('degree_id'), 0)
    pay_mode = (request.args.get('pay_mode') or '').strip().upper()

    if role in ('dean', 'office_loc') and allowed_cids:
        if college_id and college_id not in allowed_cids:
            college_id = allowed_cids[0]
        elif len(allowed_cids) == 1:
            college_id = allowed_cids[0]
    elif role in ('hod', 'teacher'):
        college_id = 0

    if not session_id:
        latest = DB.fetch_one("""
            SELECT TOP 1 S.pk_sessionid AS id
            FROM FMS_Feecollection_Mst M
            INNER JOIN SMS_AcademicSession_Mst S ON M.CsessionId = S.pk_sessionid
            GROUP BY S.pk_sessionid, S.sessionorder
            ORDER BY S.sessionorder DESC, S.pk_sessionid DESC
        """)
        session_id = int(latest['id']) if latest else 0

    from app.cache import data_cache
    cache_key = ('fee_dash_stats_v2', scope['cache_tag'], session_id, college_id, degree_id, pay_mode)
    cached_payload, hit = data_cache.get(cache_key)
    if hit:
        return jsonify(cached_payload)

    where = ["ISNULL(M.Iscancel, 0) = 0"]
    params = []
    role_where = []
    role_params = []
    if role == 'dean_pgs':
        role_where.append(f"EXISTS (SELECT 1 FROM SMS_Degree_Mst DG_F WHERE DG_F.pk_degreeid = M.DegreeId AND {DashboardScopeModel.pg_degree_sql('DG_F')})")
    elif role in ('dean', 'office_loc'):
        if allowed_cids:
            role_where.append(f"M.Collegeid IN ({','.join(['?'] * len(allowed_cids))})")
            role_params.extend(allowed_cids)
        elif role == 'office_loc':
            role_where.append("1=0")
    elif role == 'hod':
        br_ids = scope.get('branch_ids') or []
        if br_ids:
            role_where.append(f"EXISTS (SELECT 1 FROM SMS_Student_Mst SF WHERE SF.pk_sid = M.Fk_Sid AND SF.fk_branchid IN ({','.join(['?'] * len(br_ids))}))")
            role_params.extend(br_ids)
        else:
            role_where.append("1=0")
    elif role == 'teacher':
        eid = scope.get('emp_id') or ''
        if eid:
            role_where.append("""EXISTS (
                SELECT 1 FROM SMS_StuCourseAllocation SCA_F
                INNER JOIN SMS_TCourseAlloc_Mst TM_F ON TM_F.fk_sessionid = SCA_F.fk_dgacasessionid
                INNER JOIN SMS_TCourseAlloc_Dtl TD_F ON TD_F.fk_tcourseallocid = TM_F.pk_tcourseallocid AND TD_F.fk_courseid = SCA_F.fk_courseid
                WHERE SCA_F.fk_sturegid = M.Fk_Sid AND SCA_F.fk_dgacasessionid = M.CsessionId
                  AND TM_F.fk_employeeid = ? AND ISNULL(TD_F.Isactive, 1) = 1
            )""")
            role_params.append(eid)
        else:
            role_where.append("1=0")

    if session_id:
        where.append("M.CsessionId = ?")
        params.append(session_id)
    if college_id:
        where.append("M.Collegeid = ?")
        params.append(college_id)
    if degree_id:
        where.append("M.DegreeId = ?")
        params.append(degree_id)
    if pay_mode == 'O':
        where.append("UPPER(LTRIM(RTRIM(ISNULL(M.PayMode, '')))) = 'O'")
    elif pay_mode == 'OTHER':
        where.append("UPPER(LTRIM(RTRIM(ISNULL(M.PayMode, '')))) <> 'O'")
    where.extend(role_where)
    params.extend(role_params)
    w_sql = " AND ".join(where)

    kpi_row = DB.fetch_one(f"""
        SELECT
            COUNT(*) AS receipts,
            COUNT(DISTINCT M.Fk_Sid) AS students,
            SUM(CAST(ISNULL(M.Dueamt, 0) AS FLOAT)) AS due_amt,
            SUM(CAST(ISNULL(M.Payamt, 0) AS FLOAT)) AS pay_amt,
            SUM(CAST(ISNULL(M.ExempAmt, 0) AS FLOAT)) AS exemp_amt,
            SUM(CAST(ISNULL(M.TotalLateFine, 0) AS FLOAT)) AS fine_amt,
            SUM(CASE WHEN UPPER(LTRIM(RTRIM(ISNULL(M.PayMode, '')))) = 'O' THEN 1 ELSE 0 END) AS online_cnt,
            SUM(CASE WHEN UPPER(LTRIM(RTRIM(ISNULL(M.PayMode, '')))) = 'O' THEN CAST(ISNULL(M.Payamt, 0) AS FLOAT) ELSE 0 END) AS online_amt
        FROM FMS_Feecollection_Mst M
        WHERE {w_sql}
    """, params) or {}

    receipts = int(kpi_row.get('receipts') or 0)
    pay_amt = round(float(kpi_row.get('pay_amt') or 0), 2)
    due_amt = round(float(kpi_row.get('due_amt') or 0), 2)
    kpi = {
        'session_id': session_id,
        'receipts': receipts,
        'students': int(kpi_row.get('students') or 0),
        'due_amt': due_amt,
        'pay_amt': pay_amt,
        'exemp_amt': round(float(kpi_row.get('exemp_amt') or 0), 2),
        'fine_amt': round(float(kpi_row.get('fine_amt') or 0), 2),
        'online_cnt': int(kpi_row.get('online_cnt') or 0),
        'online_amt': round(float(kpi_row.get('online_amt') or 0), 2),
        'avg_receipt': round(pay_amt / receipts, 2) if receipts else 0.0,
        'collection_pct': round((pay_amt * 100.0) / due_amt, 1) if due_amt > 0 else 0.0,
    }

    # Multi-year Session-wise Trend (last 8 sessions respecting college/degree/mode + role scope)
    tr_where = ["ISNULL(M.Iscancel, 0) = 0"] + list(role_where)
    tr_params = list(role_params)
    if college_id:
        tr_where.append("M.Collegeid = ?")
        tr_params.append(college_id)
    if degree_id:
        tr_where.append("M.DegreeId = ?")
        tr_params.append(degree_id)
    if pay_mode == 'O':
        tr_where.append("UPPER(LTRIM(RTRIM(ISNULL(M.PayMode, '')))) = 'O'")
    elif pay_mode == 'OTHER':
        tr_where.append("UPPER(LTRIM(RTRIM(ISNULL(M.PayMode, '')))) <> 'O'")

    sess_rows = DB.fetch_all(f"""
        SELECT TOP 8
            LTRIM(RTRIM(S.sessionname)) AS sess,
            S.sessionorder, S.pk_sessionid,
            COUNT(*) AS receipts,
            COUNT(DISTINCT M.Fk_Sid) AS students,
            SUM(CAST(ISNULL(M.Payamt, 0) AS FLOAT)) AS pay_amt
        FROM FMS_Feecollection_Mst M
        INNER JOIN SMS_AcademicSession_Mst S ON M.CsessionId = S.pk_sessionid
        WHERE {' AND '.join(tr_where)}
        GROUP BY LTRIM(RTRIM(S.sessionname)), S.sessionorder, S.pk_sessionid
        ORDER BY S.sessionorder DESC, S.pk_sessionid DESC
    """, tr_params) or []
    sess_rows.reverse()

    # College-wise Collection (Top 12)
    col_rows = DB.fetch_all(f"""
        SELECT TOP 12
            ISNULL(NULLIF(LTRIM(RTRIM(C.collegename)), ''), 'Unspecified') AS college,
            COUNT(*) AS receipts,
            COUNT(DISTINCT M.Fk_Sid) AS students,
            SUM(CAST(ISNULL(M.Dueamt, 0) AS FLOAT)) AS due_amt,
            SUM(CAST(ISNULL(M.Payamt, 0) AS FLOAT)) AS pay_amt,
            SUM(CAST(ISNULL(M.ExempAmt, 0) AS FLOAT)) AS exemp_amt
        FROM FMS_Feecollection_Mst M
        LEFT JOIN SMS_College_Mst C ON M.Collegeid = C.pk_collegeid
        WHERE {w_sql}
        GROUP BY ISNULL(NULLIF(LTRIM(RTRIM(C.collegename)), ''), 'Unspecified')
        ORDER BY pay_amt DESC
    """, params) or []

    # Degree-wise Collection (Top 10)
    deg_rows = DB.fetch_all(f"""
        SELECT TOP 10
            ISNULL(NULLIF(LTRIM(RTRIM(D.degreename)), ''), 'Unspecified') AS degree,
            COUNT(*) AS receipts,
            SUM(CAST(ISNULL(M.Payamt, 0) AS FLOAT)) AS pay_amt
        FROM FMS_Feecollection_Mst M
        LEFT JOIN SMS_Degree_Mst D ON M.DegreeId = D.pk_degreeid
        WHERE {w_sql}
        GROUP BY ISNULL(NULLIF(LTRIM(RTRIM(D.degreename)), ''), 'Unspecified')
        ORDER BY pay_amt DESC
    """, params) or []

    # Top 8 Fee Heads
    head_rows = DB.fetch_all(f"""
        SELECT TOP 8
            ISNULL(NULLIF(LTRIM(RTRIM(H.HeadName)), ''), 'Other') AS head,
            SUM(CAST(ISNULL(DT.Payamt, 0) AS FLOAT)) AS pay_amt
        FROM FMS_Feecollection_Dtls DT
        INNER JOIN FMS_Feecollection_Mst M ON DT.Fk_colId = M.Pk_colId
        LEFT JOIN FMS_FeeHead_Mst H ON DT.Fk_Headid = H.Pk_headid
        WHERE {w_sql} AND ISNULL(DT.Payamt, 0) > 0
        GROUP BY ISNULL(NULLIF(LTRIM(RTRIM(H.HeadName)), ''), 'Other')
        ORDER BY pay_amt DESC
    """, params) or []

    # Monthly Collection Flow within Selected Session
    month_rows = DB.fetch_all(f"""
        SELECT
            YEAR(M.Paydate) AS yr,
            MONTH(M.Paydate) AS mo,
            COUNT(*) AS receipts,
            SUM(CAST(ISNULL(M.Payamt, 0) AS FLOAT)) AS pay_amt
        FROM FMS_Feecollection_Mst M
        WHERE {w_sql} AND M.Paydate IS NOT NULL
        GROUP BY YEAR(M.Paydate), MONTH(M.Paydate)
        ORDER BY yr, mo
    """, params) or []
    m_abbr = {1:'Jan',2:'Feb',3:'Mar',4:'Apr',5:'May',6:'Jun',7:'Jul',8:'Aug',9:'Sep',10:'Oct',11:'Nov',12:'Dec'}

    # Payment Mode Split
    mode_labels = {'O': 'Online Payment', 'C': 'Cash', 'D': 'Demand Draft', 'Q': 'Cheque', 'B': 'Bank Challan'}
    mode_rows = DB.fetch_all(f"""
        SELECT
            UPPER(LTRIM(RTRIM(ISNULL(M.PayMode, '')))) AS code,
            COUNT(*) AS cnt,
            SUM(CAST(ISNULL(M.Payamt, 0) AS FLOAT)) AS pay_amt
        FROM FMS_Feecollection_Mst M
        WHERE {w_sql}
        GROUP BY UPPER(LTRIM(RTRIM(ISNULL(M.PayMode, ''))))
        ORDER BY pay_amt DESC
    """, params) or []

    payload = {
        'kpi': kpi,
        'session_trend': [
            {
                'sess': r['sess'],
                'receipts': int(r['receipts'] or 0),
                'students': int(r['students'] or 0),
                'pay_lakh': round(float(r['pay_amt'] or 0) / 100000.0, 2),
            } for r in sess_rows
        ],
        'college_wise': [
            {
                'college': r['college'],
                'receipts': int(r['receipts'] or 0),
                'students': int(r['students'] or 0),
                'due_amt': round(float(r['due_amt'] or 0), 2),
                'pay_amt': round(float(r['pay_amt'] or 0), 2),
                'exemp_amt': round(float(r['exemp_amt'] or 0), 2),
                'pay_lakh': round(float(r['pay_amt'] or 0) / 100000.0, 2),
            } for r in col_rows
        ],
        'degree_wise': [
            {
                'degree': r['degree'],
                'receipts': int(r['receipts'] or 0),
                'pay_lakh': round(float(r['pay_amt'] or 0) / 100000.0, 2),
            } for r in deg_rows
        ],
        'head_wise': [
            {
                'head': r['head'],
                'pay_lakh': round(float(r['pay_amt'] or 0) / 100000.0, 2),
            } for r in head_rows
        ],
        'monthly_flow': [
            {
                'label': f"{m_abbr.get(int(r['mo']), r['mo'])} {r['yr']}",
                'receipts': int(r['receipts'] or 0),
                'pay_lakh': round(float(r['pay_amt'] or 0) / 100000.0, 2),
            } for r in month_rows
        ],
        'pay_modes': [
            {
                'mode': mode_labels.get(r['code'], r['code'] or 'Other'),
                'cnt': int(r['cnt'] or 0),
                'pay_lakh': round(float(r['pay_amt'] or 0) / 100000.0, 2),
            } for r in mode_rows
        ],
    }
    data_cache.set(cache_key, payload, ttl=60.0)
    return jsonify(payload)
