import math
from datetime import datetime
from functools import wraps
from flask import Blueprint, abort, render_template, request, jsonify, session, redirect, url_for, flash, make_response
from app.blueprints.budget_reports_pdf import build_styled_excel_bytes
from app.models import NavModel
from app.models.student_attendance import StudentAttendanceModel
from app.report_engine import generate_crystal_pdf
from app.security import is_portal_admin, safe_excel_cell, safe_filename, safe_float, safe_int, safe_str
from app.utils import get_pagination_range

attendance_bp = Blueprint('attendance', __name__, template_folder='../templates/student_attendance')

# Exact live menu & tab hierarchy captured from https://hauiums.in/UMM/Admin_Home.aspx?MID=NzQ=
ATTENDANCE_MENU_CONFIG = {
    'Manage Attendance': {
        'Manage Attendance': {
            'Attendance Configuration and Management': [
                'Attendance Configuration',
                'Student Attendance UG and MBA',
                'Student Attendance PG',
                'Back Student Attendance',
                'College Wise Suspend Classes',
                'Attendance List (HOD)',
                'Attendance List',
                'Student Approval',
                'Attendance Benefits',
            ]
        }
    },
    'Attendance Reports': {
        'Attendance Reports': {
            'Attendance Miscellaneous Reports': [
                "Student's Attendance",
                'Attendance Status',
                'Monthly Attendance Report',
                'Monthly Attendance Report(Back)',
                'Monthly Consolidated Attendance Report',
                'Monthly Consolidated Attendance Report(Back)',
                'Attendance Benefit Report',
                'Attendance Report',
                'SMS Student Attendance',
                'Course-Wise Aggregate Attendance Report',
            ]
        }
    },
    'Time Table': {
        'Time Table': {
            'Manage Time Table': [
                'Time Table',
                'Time Table Day Wise Report',
            ]
        }
    }
}


def _has_attendance_access():
    uid = session.get('user_id')
    if not uid:
        return False
    if is_portal_admin(uid):
        return True
    loc_id = session.get('selected_loc') or ''
    try:
        if '74' in NavModel.get_assigned_module_ids(uid, loc_id):
            return True
        rights = NavModel.get_user_page_rights(uid, loc_id)
        for r in rights:
            if str(r.get('fk_moduleId')) == '74' and r.get('AllowView'):
                return True
    except Exception:
        pass
    return False


@attendance_bp.before_request
def ensure_attendance_module():
    is_api = request.path.startswith('/attendance/api/') or request.is_json
    if 'user_id' not in session:
        if is_api:
            return jsonify({'error': 'Unauthorized'}), 401
        return redirect(url_for('auth.login'))
    if not _has_attendance_access():
        if is_api:
            return jsonify({'error': 'Forbidden: Student Attendance access required'}), 403
        session.pop('current_module_id', None)
        flash('Access Denied: You do not have Student Attendance module rights at this location.', 'perm_denied')
        return redirect(url_for('main.index'))
    session['current_module_id'] = 74
    session['ui_mode'] = 'standard'


def _is_att_admin():
    uid = session.get('user_id')
    return bool(uid and (is_portal_admin(uid) or NavModel._is_super_admin(uid)))


def _require_att_perm(caption, write_action=None):
    """OWASP A01: Enforce per-page UM_UserPageRights/RolePageRights on every Student Attendance route."""
    if _is_att_admin():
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
        cap_lbl = captions[0] if captions else 'this Attendance page'
        abort(403, description=f'Access Denied: You do not have View right for "{cap_lbl}" at this location.')
    if write_action == 'DELETE' and not perm.get('AllowDelete'):
        cap_lbl = captions[0] if captions else 'this Attendance page'
        abort(403, description=f'Access Denied: You do not have Delete right for "{cap_lbl}".')
    if write_action and write_action != 'DELETE' and not (perm.get('AllowAdd') or perm.get('AllowUpdate')):
        cap_lbl = captions[0] if captions else 'this Attendance page'
        abort(403, description=f'Access Denied: You do not have Add/Update right for "{cap_lbl}".')
    return perm


def _attendance_tabs(active_caption):
    tabs = []
    breadcrumb = []
    is_adm = _is_att_admin()
    uid = session.get('user_id')
    loc_id = session.get('selected_loc') or ''
    for main_cat, subs in ATTENDANCE_MENU_CONFIG.items():
        for _, folders in subs.items():
            for folder_name, pages in folders.items():
                if active_caption in pages:
                    breadcrumb = [main_cat, folder_name, active_caption]
                    from app.utils import get_page_url
                    for p in pages:
                        if not is_adm:
                            pr = NavModel.check_permission(uid, loc_id, p)
                            if not (pr and pr.get('AllowView')):
                                continue
                        tabs.append({'name': p, 'url': get_page_url(p), 'active': (p == active_caption)})
                    return tabs, breadcrumb
    return tabs, breadcrumb


def _base_lookups(filters):
    loc_id = session.get('selected_loc')
    col_id = safe_int(filters.get('college_id'), 0)
    deg_id = safe_int(filters.get('degree_id'), 0)
    ses_id = safe_int(filters.get('session_id'), 0)
    sem_id = safe_int(filters.get('semester_id'), 0)
    return {
        'colleges': StudentAttendanceModel.get_colleges(loc_id),
        'sessions': StudentAttendanceModel.get_sessions(),
        'degrees': StudentAttendanceModel.get_degrees(col_id or None),
        'semesters': StudentAttendanceModel.get_semesters(deg_id or None),
        'departments': StudentAttendanceModel.get_departments(deg_id or None),
        'courses': StudentAttendanceModel.get_courses(col_id or None, ses_id or None, deg_id or None, sem_id or None) if (col_id or deg_id) else [],
        'batches': StudentAttendanceModel.get_batches(col_id or None, deg_id or None, sem_id or None, ses_id or None, filters.get('theory_practical')),
        'activities': StudentAttendanceModel.get_activities(),
        'years': StudentAttendanceModel.get_years(),
        'months': [(i, datetime(2026, i, 1).strftime('%B')) for i in range(1, 13)],
        'cal_years': list(range(2026, 2017, -1)),
    }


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


def _export_excel(filename, headers, rows, title='STUDENT ATTENDANCE REPORT', subtitle=''):
    safe_headers = [safe_excel_cell(h) for h in (headers or ['Details'])]
    safe_rows = [[_excel_safe_val(v) for v in r] for r in (rows or [])]
    data_bytes = build_styled_excel_bytes(
        headers=safe_headers,
        rows=safe_rows,
        title=title or 'STUDENT ATTENDANCE REPORT',
        subtitle=subtitle or '',
        sheet_name='Attendance Report',
    )
    fname = safe_filename(filename or 'attendance_report.xlsx')
    if not fname.lower().endswith('.xlsx'):
        fname += '.xlsx'
    resp = make_response(data_bytes)
    resp.headers['Content-Type'] = 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet'
    resp.headers['Content-Disposition'] = f'attachment; filename="{fname}"'
    return resp


# ------------------------------------------------------------------
# CASCADING JSON APIS (OWASP A01 guarded via before_request)
# ------------------------------------------------------------------
@attendance_bp.route('/api/degrees')
def api_degrees():
    return jsonify(StudentAttendanceModel.get_degrees(safe_int(request.args.get('college_id'), 0) or None))


@attendance_bp.route('/api/semesters')
def api_semesters():
    return jsonify(StudentAttendanceModel.get_semesters(safe_int(request.args.get('degree_id'), 0) or None))


@attendance_bp.route('/api/departments')
def api_departments():
    return jsonify(StudentAttendanceModel.get_departments(safe_int(request.args.get('degree_id'), 0) or None))


@attendance_bp.route('/api/courses')
def api_courses():
    return jsonify(StudentAttendanceModel.get_courses(
        safe_int(request.args.get('college_id'), 0) or None,
        safe_int(request.args.get('session_id'), 0) or None,
        safe_int(request.args.get('degree_id'), 0) or None,
        safe_int(request.args.get('semester_id'), 0) or None,
    ))


@attendance_bp.route('/api/batches')
def api_batches():
    return jsonify(StudentAttendanceModel.get_batches(
        safe_int(request.args.get('college_id'), 0) or None,
        safe_int(request.args.get('degree_id'), 0) or None,
        safe_int(request.args.get('semester_id'), 0) or None,
        safe_int(request.args.get('session_id'), 0) or None,
        request.args.get('tp'),
    ))


@attendance_bp.route('/api/exam_configs')
def api_exam_configs():
    return jsonify(StudentAttendanceModel.get_exam_configs(
        safe_int(request.args.get('degree_id'), 0) or None,
        safe_int(request.args.get('session_id'), 0) or None,
    ))


# ------------------------------------------------------------------
# 1. ATTENDANCE CONFIGURATION
# ------------------------------------------------------------------
@attendance_bp.route('/config', methods=['GET', 'POST'])
def attendance_config():
    act = (request.form.get('action') or 'SAVE').strip().upper() if request.method == 'POST' else None
    _require_att_perm('Attendance Configuration', write_action=act)
    if request.method == 'POST':
        action = (request.form.get('action') or 'SAVE').strip().upper()
        if action == 'DELETE':
            if StudentAttendanceModel.delete_config(request.form.get('id')):
                flash('Attendance configuration deleted successfully.', 'success')
            else:
                flash('Error deleting configuration.', 'danger')
        else:
            ok, msg = StudentAttendanceModel.save_config(request.form, session.get('user_id'))
            flash(msg, 'success' if ok else 'danger')
        return redirect(url_for('attendance.attendance_config'))

    page = max(1, safe_int(request.args.get('page'), 1))
    per_page = 10
    items, total = StudentAttendanceModel.get_configs_paginated(page=page, per_page=per_page)
    total_pages = max(1, math.ceil(total / per_page))
    pagination = {'page': page, 'per_page': per_page, 'total': total, 'total_pages': total_pages, 'has_prev': page > 1, 'has_next': page < total_pages}
    tabs, bc = _attendance_tabs('Attendance Configuration')
    return render_template('student_attendance/config.html',
                           items=items, degrees=StudentAttendanceModel.get_degrees(),
                           pagination=pagination, page_range=get_pagination_range(page, total_pages),
                           attendance_tabs=tabs, attendance_breadcrumb=bc)


# ------------------------------------------------------------------
# 2-4. MARK ATTENDANCE (UG/MBA, PG, BACK)
# ------------------------------------------------------------------
def _render_mark_attendance(page_caption, heading, is_back=False, is_pg=False):
    act = (request.form.get('action') or '').strip().upper() if request.method == 'POST' else None
    _require_att_perm(page_caption, write_action='SAVE' if act == 'SAVE' else None)
    today_dmy = datetime.now().strftime('%d/%m/%Y')
    filters = {
        'college_id': request.values.get('college_id', ''),
        'session_id': request.values.get('session_id', ''),
        'degree_id': request.values.get('degree_id', ''),
        'semester_id': request.values.get('semester_id', ''),
        'branch_id': request.values.get('branch_id', ''),
        'course_id': request.values.get('course_id', ''),
        'activity_id': request.values.get('activity_id', ''),
        'theory_practical': request.values.get('theory_practical', 'T'),
        'att_date': request.values.get('att_date', today_dmy),
        'batch_id': request.values.get('batch_id', ''),
        'lecture_no': request.values.get('lecture_no', '1'),
        'remark': request.values.get('remark', ''),
        'fetch': request.values.get('fetch', ''),
    }
    students, mst = [], None
    if request.method == 'POST':
        action = (request.form.get('action') or '').strip().upper()
        if action == 'SAVE':
            sids = request.form.getlist('student_ids')
            statuses = {int(s): request.form.get(f'status_{s}', 'P') for s in sids if str(s).isdigit()}
            ok, msg = StudentAttendanceModel.save_marked_attendance(
                filters, statuses, session.get('user_id'), session.get('emp_id'), is_back=is_back
            )
            flash(msg, 'success' if ok else 'danger')
            filters['fetch'] = '1'
    if filters['fetch'] == '1' or request.method == 'POST':
        from app.security import is_portal_admin
        t_emp = '' if is_portal_admin(session.get('user_id')) else (session.get('emp_id') or '')
        students, mst = StudentAttendanceModel.get_students_for_marking(filters, is_back=is_back, is_pg=is_pg, teacher_emp_id=t_emp)

    tabs, bc = _attendance_tabs(page_caption)
    return render_template('student_attendance/mark_attendance.html',
                           heading=heading, is_back=is_back, is_pg=is_pg,
                           filters=filters, lookups=_base_lookups(filters),
                           students=students, mst=mst,
                           attendance_tabs=tabs, attendance_breadcrumb=bc)


@attendance_bp.route('/mark_ug', methods=['GET', 'POST'])
def mark_ug():
    return _render_mark_attendance('Student Attendance UG and MBA', 'Student Attendance', is_back=False, is_pg=False)


@attendance_bp.route('/mark_pg', methods=['GET', 'POST'])
def mark_pg():
    return _render_mark_attendance('Student Attendance PG', 'Student Attendance PG', is_back=False, is_pg=True)


@attendance_bp.route('/mark_back', methods=['GET', 'POST'])
def mark_back():
    return _render_mark_attendance('Back Student Attendance', 'Back Student Attendance', is_back=True, is_pg=False)


# ------------------------------------------------------------------
# 5. COLLEGE WISE SUSPEND CLASSES
# ------------------------------------------------------------------
@attendance_bp.route('/suspend_classes', methods=['GET', 'POST'])
def suspend_classes():
    act = (request.form.get('action') or 'SUSPEND').strip().upper() if request.method == 'POST' else None
    _require_att_perm('College Wise Suspend Classes', write_action=act)
    today_dmy = datetime.now().strftime('%d/%m/%Y')
    filters = {
        'college_id': request.values.get('college_id', ''),
        'session_id': request.values.get('session_id', ''),
        'degree_id': request.values.get('degree_id', ''),
        'semester_id': request.values.get('semester_id', ''),
        'from_date': request.values.get('from_date', today_dmy),
        'to_date': request.values.get('to_date', today_dmy),
    }
    if request.method == 'POST':
        action = (request.form.get('action') or 'SUSPEND').strip().upper()
        if action == 'DELETE':
            StudentAttendanceModel.delete_suspension(request.form.get('id'))
            flash('Suspension record removed.', 'success')
        else:
            ok, msg = StudentAttendanceModel.suspend_classes(request.form)
            flash(msg, 'success' if ok else 'danger')
        return redirect(url_for('attendance.suspend_classes'))

    page = max(1, safe_int(request.args.get('page'), 1))
    items, total = StudentAttendanceModel.get_suspended_classes(page=page, per_page=15)
    total_pages = max(1, math.ceil(total / 15))
    pagination = {'page': page, 'per_page': 15, 'total': total, 'total_pages': total_pages, 'has_prev': page > 1, 'has_next': page < total_pages}
    tabs, bc = _attendance_tabs('College Wise Suspend Classes')
    return render_template('student_attendance/suspend_classes.html',
                           filters=filters, lookups=_base_lookups(filters),
                           items=items, pagination=pagination, page_range=get_pagination_range(page, total_pages),
                           attendance_tabs=tabs, attendance_breadcrumb=bc)


# ------------------------------------------------------------------
# 6-7. ATTENDANCE LIST (HOD / ALL)
# ------------------------------------------------------------------
def _render_attendance_list(page_caption):
    act = (request.form.get('action') or '').strip().upper() if request.method == 'POST' else None
    _require_att_perm(page_caption, write_action=act if act in ('LOCK', 'UNLOCK') else None)
    today_dmy = datetime.now().strftime('%d/%m/%Y')
    first_of_month = datetime.now().strftime('01/%m/%Y')
    filters = {
        'college_id': request.values.get('college_id', ''),
        'session_id': request.values.get('session_id', ''),
        'degree_id': request.values.get('degree_id', ''),
        'semester_id': request.values.get('semester_id', ''),
        'branch_id': request.values.get('branch_id', ''),
        'course_id': request.values.get('course_id', ''),
        'theory_practical': request.values.get('theory_practical', ''),
        'from_date': request.values.get('from_date', first_of_month),
        'to_date': request.values.get('to_date', today_dmy),
        'batch_id': request.values.get('batch_id', ''),
        'is_suspended': request.values.get('is_suspended', ''),
        'fetch': request.values.get('fetch', ''),
    }
    if request.method == 'POST' and (request.form.get('action') or '').upper() in ('LOCK', 'UNLOCK'):
        StudentAttendanceModel.toggle_lock(request.form.get('id'), request.form.get('action').upper() == 'LOCK')
        flash('Attendance lock status updated.', 'success')
        filters['fetch'] = '1'
    rows = StudentAttendanceModel.get_attendance_list(filters) if (filters['fetch'] == '1' or request.method == 'POST') else []
    tabs, bc = _attendance_tabs(page_caption)
    return render_template('student_attendance/attendance_list.html',
                           heading=page_caption, filters=filters, lookups=_base_lookups(filters), rows=rows,
                           attendance_tabs=tabs, attendance_breadcrumb=bc)


@attendance_bp.route('/list_hod', methods=['GET', 'POST'])
def list_hod():
    return _render_attendance_list('Attendance List (HOD)')


@attendance_bp.route('/list', methods=['GET', 'POST'])
def list_all():
    return _render_attendance_list('Attendance List')


# ------------------------------------------------------------------
# 8. STUDENT APPROVAL
# ------------------------------------------------------------------
@attendance_bp.route('/student_approval', methods=['GET', 'POST'])
def student_approval():
    act = (request.form.get('action') or '').strip().upper() if request.method == 'POST' else None
    _require_att_perm('Student Approval', write_action=act if act == 'APPROVE' else None)
    filters = {
        'college_id': request.values.get('college_id', ''),
        'session_id': request.values.get('session_id', ''),
        'degree_id': request.values.get('degree_id', ''),
        'semester_id': request.values.get('semester_id', ''),
        'branch_id': request.values.get('branch_id', ''),
        'batch_id': request.values.get('batch_id', ''),
        'fetch': request.values.get('fetch', ''),
    }
    if request.method == 'POST' and (request.form.get('action') or '').upper() == 'APPROVE':
        sids = [s for s in request.form.getlist('student_ids') if str(s).isdigit()]
        if not sids:
            flash('Please select at least one student to approve.', 'warning')
        else:
            from app.db import DB
            remarks = safe_str(request.form.get('remarks') or 'Approved/Condoned in Attendance Approval', 250)
            today_iso = datetime.now().strftime('%Y-%m-%d')
            cnt, already_cnt = 0, 0
            for sid in sids:
                dup = DB.fetch_one("""
                    SELECT TOP 1 PK_ABID FROM FMS_StuAttendanceBenefits
                    WHERE FK_SID = ? AND Fk_SessionId = ? AND FK_semesterID = ? AND ISNULL(att_flag, 'B') = 'B'
                """, [int(sid), safe_int(filters['session_id'], 0), safe_int(filters['semester_id'], 0)])
                if dup:
                    already_cnt += 1
                    continue
                ok, _ = StudentAttendanceModel.save_benefit({
                    'sid': sid, 'degree_id': filters['degree_id'], 'semester_id': filters['semester_id'],
                    'session_id': filters['session_id'], 'att_date': today_iso,
                    'att_flag': 'B', 'remarks': remarks
                }, session.get('user_id'))
                if ok:
                    cnt += 1
            if cnt == 0 and already_cnt > 0:
                flash(f'All {already_cnt} selected student(s) are already approved.', 'warning')
            elif cnt > 0 and already_cnt > 0:
                flash(f'Approved attendance condonation for {cnt} student(s) ({already_cnt} already approved — skipped).', 'success')
            elif cnt > 0:
                flash(f'Approved attendance condonation for {cnt} student(s).', 'success')
            else:
                flash('No records were updated. Please check selected filters.', 'warning')
        redir = {k: v for k, v in filters.items() if v}
        redir['fetch'] = '1'
        return redirect(url_for('attendance.student_approval', **redir))
    rows = StudentAttendanceModel.get_consolidated_students(filters) if (filters['fetch'] == '1' or request.method == 'POST') else []
    tabs, bc = _attendance_tabs('Student Approval')
    return render_template('student_attendance/student_approval.html',
                           filters=filters, lookups=_base_lookups(filters), rows=rows,
                           attendance_tabs=tabs, attendance_breadcrumb=bc)


# ------------------------------------------------------------------
# 9. ATTENDANCE BENEFITS
# ------------------------------------------------------------------
@attendance_bp.route('/benefits', methods=['GET', 'POST'])
def attendance_benefits():
    act = (request.form.get('action') or '').strip().upper() if request.method == 'POST' else None
    _require_att_perm('Attendance Benefits', write_action=act if act in ('SAVE', 'DELETE') else None)
    admission_no = safe_str(request.values.get('admission_no'), 50)
    if request.method == 'POST':
        action = (request.form.get('action') or '').strip().upper()
        if action == 'SAVE':
            ok, msg = StudentAttendanceModel.save_benefit(request.form, session.get('user_id'))
            flash(msg, 'success' if ok else 'danger')
            return redirect(url_for('attendance.attendance_benefits', admission_no=admission_no))
        elif action == 'DELETE':
            StudentAttendanceModel.delete_benefit(request.form.get('id'))
            flash('Attendance benefit deleted.', 'success')
            return redirect(url_for('attendance.attendance_benefits', admission_no=admission_no))
    student, benefits = StudentAttendanceModel.search_student_for_benefit(admission_no) if admission_no else (None, [])
    tabs, bc = _attendance_tabs('Attendance Benefits')
    return render_template('student_attendance/benefits.html',
                           admission_no=admission_no, student=student, benefits=benefits,
                           today_iso=datetime.now().strftime('%d/%m/%Y'),
                           attendance_tabs=tabs, attendance_breadcrumb=bc)


# ------------------------------------------------------------------
# 10-19. ALL 10 ATTENDANCE REPORTS
# ------------------------------------------------------------------
def _render_report(page_caption, mode):
    _require_att_perm(page_caption)
    today_dmy = datetime.now().strftime('%d/%m/%Y')
    filters = {
        'college_id': request.values.get('college_id', ''),
        'session_id': request.values.get('session_id', ''),
        'degree_id': request.values.get('degree_id', ''),
        'semester_id': request.values.get('semester_id', ''),
        'branch_id': request.values.get('branch_id', ''),
        'course_id': request.values.get('course_id', ''),
        'theory_practical': request.values.get('theory_practical', ''),
        'batch_id': request.values.get('batch_id', ''),
        'month': request.values.get('month', str(datetime.now().month) if mode in ('monthly', 'monthly_back') else ''),
        'year': request.values.get('year', str(datetime.now().year) if mode in ('monthly', 'monthly_back') else ''),
        'admission_no': request.values.get('admission_no', ''),
        'percentage': request.values.get('percentage', '75'),
        # Date range only applies where the form exposes From/To Date (SMS / Course-wise);
        # blank = whole academic session (previously defaulted to current month -> empty grids).
        'from_date': request.values.get('from_date', '') if mode in ('sms', 'coursewise') else '',
        'to_date': request.values.get('to_date', '') if mode in ('sms', 'coursewise') else '',
        'is_back': mode in ('monthly_back', 'monthly_cons_back'),
        'fetch': request.values.get('fetch', ''),
    }
    rows = []
    matrix_cols = []
    exp = (request.args.get('export') or '').lower()
    if filters['fetch'] == '1' or exp in ('excel', 'pdf'):
        if mode in ('consolidated', 'status', 'sms'):
            rows = StudentAttendanceModel.get_consolidated_students(filters)
        elif mode == 'min_pct':
            rows = StudentAttendanceModel.get_consolidated_students(filters, min_pct_threshold=safe_float(filters['percentage'], 75.0))
        elif mode in ('monthly', 'monthly_back'):
            rows, matrix_cols = StudentAttendanceModel.get_monthly_daywise_matrix(filters, is_back=filters['is_back'])
        elif mode in ('monthly_cons', 'monthly_cons_back'):
            rows, matrix_cols = StudentAttendanceModel.get_monthly_consolidated_matrix(filters, is_back=filters['is_back'])
        elif mode == 'benefits':
            rows = StudentAttendanceModel.get_benefit_report(filters)
        elif mode == 'coursewise':
            rows = StudentAttendanceModel.get_coursewise_aggregate(filters)

    if mode in ('monthly', 'monthly_back'):
        r_headers = ['S.No.', 'Admission No', 'Student Name'] + [str(d) for d in matrix_cols] + ['Held', 'Attended', '%']
        r_rows = [[i + 1, r['admission_no'], r['fullname']] + [r['days'].get(d, '') for d in matrix_cols]
                  + [r['total_classes'], r['present_cnt'], f"{r['percentage']:.2f}"] for i, r in enumerate(rows)]
    elif mode in ('monthly_cons', 'monthly_cons_back'):
        r_headers = ['S.No.', 'Admission No', 'Student Name'] + [c['code'] for c in matrix_cols] + ['Held', 'Attended', '%']
        r_rows = [[i + 1, r['admission_no'], r['fullname']] + [r['courses'].get(c['id'], '-') for c in matrix_cols]
                  + [r['total_classes'], r['present_cnt'], f"{r['percentage']:.2f}"] for i, r in enumerate(rows)]
    elif mode == 'coursewise':
        r_headers = ['S.No.', 'Course Code', 'Course Name', 'Lectures Held', 'Students', 'Present', 'Total Marked', 'Avg %']
        r_rows = [[i + 1, r['coursecode'], r['coursename'], r['lectures_held'], r['students_count'], r['total_present'], r['total_marked'], f"{r['avg_pct']}%"] for i, r in enumerate(rows)]
    elif mode == 'benefits':
        r_headers = ['S.No.', 'Admission No', 'Student Name', 'Date', 'Flag', 'Medical', 'Remarks']
        r_rows = [[i + 1, r['admission_no'], r['fullname'], r['att_date'], r['att_flag'], r['is_medical'], r['remarks']] for i, r in enumerate(rows)]
    else:
        r_headers = ['S.No.', 'Admission No', 'Student Name', 'Total Classes', 'Present', 'Absent', 'Attendance %']
        r_rows = [[i + 1, r['admission_no'], r['fullname'], r['total_classes'], r.get('effective_present', r.get('present_cnt', 0)), r['absent_cnt'], f"{r['percentage']}%"] for i, r in enumerate(rows)]

    if exp == 'excel':
        return _export_excel(
            f'attendance_{mode}.xlsx', r_headers, r_rows,
            title=f'STUDENT ATTENDANCE — {page_caption.upper()}',
            subtitle=f"Month: {filters['month']} / Year: {filters['year']} | Records: {len(rows)}" if mode.startswith('monthly') else f'CCS HAU Student Attendance Register | Records: {len(rows)}',
        )
    if exp == 'pdf':
        buf = generate_crystal_pdf(
            title=f'STUDENT ATTENDANCE — {page_caption.upper()}',
            subtitle=f"Month: {filters['month']} / Year: {filters['year']}" if mode.startswith('monthly') else 'CCS HAU Student Attendance Register',
            filters_meta={'Report': page_caption, 'Records': len(rows)},
            headers=r_headers,
            rows=r_rows,
            landscape_mode=True,
            col_width_ratios=([2, 5.5, 6.5] + [1.8] * (len(r_headers) - 6) + [2, 3, 2.6]) if mode.startswith('monthly') else None,
            signature_labels=['Course Instructor', 'Head of Department', 'Dean of College'],
        )
        resp = make_response(buf.getvalue())
        resp.headers['Content-Type'] = 'application/pdf'
        resp.headers['Content-Disposition'] = f'inline; filename="{safe_filename(f"attendance_{mode}.pdf")}"'
        return resp

    tabs, bc = _attendance_tabs(page_caption)
    display_heading = 'Attendance Report (Percentage %)' if mode == 'min_pct' else page_caption
    return render_template('student_attendance/report.html',
                           heading=display_heading, mode=mode, filters=filters,
                           lookups=_base_lookups(filters), rows=rows, matrix_cols=matrix_cols,
                           attendance_tabs=tabs, attendance_breadcrumb=bc)


@attendance_bp.route('/report_consolidated')
def report_consolidated():
    return _render_report("Student's Attendance", 'consolidated')


@attendance_bp.route('/report_status')
def report_status():
    return _render_report('Attendance Status', 'status')


@attendance_bp.route('/report_monthly')
def report_monthly():
    return _render_report('Monthly Attendance Report', 'monthly')


@attendance_bp.route('/report_monthly_back')
def report_monthly_back():
    return _render_report('Monthly Attendance Report(Back)', 'monthly_back')


@attendance_bp.route('/report_monthly_consolidated')
def report_monthly_consolidated():
    return _render_report('Monthly Consolidated Attendance Report', 'monthly_cons')


@attendance_bp.route('/report_monthly_consolidated_back')
def report_monthly_consolidated_back():
    return _render_report('Monthly Consolidated Attendance Report(Back)', 'monthly_cons_back')


@attendance_bp.route('/report_benefits')
def report_benefits():
    return _render_report('Attendance Benefit Report', 'benefits')


@attendance_bp.route('/report_min_percentage')
def report_min_percentage():
    return _render_report('Attendance Report', 'min_pct')


@attendance_bp.route('/report_sms')
def report_sms():
    return _render_report('SMS Student Attendance', 'sms')


@attendance_bp.route('/report_coursewise')
def report_coursewise():
    return _render_report('Course-Wise Aggregate Attendance Report', 'coursewise')


# ------------------------------------------------------------------
# 20-21. TIME TABLE & TIME TABLE DAY WISE REPORT
# ------------------------------------------------------------------
@attendance_bp.route('/timetable', methods=['GET', 'POST'])
def timetable():
    act = (request.form.get('action') or '').strip().upper() if request.method == 'POST' else None
    _require_att_perm('Time Table', write_action=act if act == 'DELETE' else None)
    if request.method == 'POST' and act == 'DELETE':
        if StudentAttendanceModel.delete_roster(request.form.get('id')):
            flash('Time Table roster deleted successfully.', 'success')
        else:
            flash('Unable to delete Time Table roster.', 'danger')
        return redirect(url_for('attendance.timetable'))

    edit_id = safe_int(request.args.get('edit_id'), 0)
    edit_roster = StudentAttendanceModel.get_roster_by_id(edit_id) if edit_id else None

    filters = {
        'roster_id': str(edit_id) if edit_id else '',
        'college_id': request.values.get('college_id', str(edit_roster['college_id']) if edit_roster and edit_roster.get('college_id') else ''),
        'session_id': request.values.get('session_id', str(edit_roster['session_id']) if edit_roster and edit_roster.get('session_id') else ''),
        'degree_id': request.values.get('degree_id', str(edit_roster['degree_id']) if edit_roster and edit_roster.get('degree_id') else ''),
        'branch_id': request.values.get('branch_id', str(edit_roster['branch_id']) if edit_roster and edit_roster.get('branch_id') else ''),
        'semester_id': request.values.get('semester_id', str(edit_roster['semester_id']) if edit_roster and edit_roster.get('semester_id') else ''),
        'year_id': request.values.get('year_id', str(edit_roster['year_id']) if edit_roster and edit_roster.get('year_id') else ''),
        'exconfig_id': request.values.get('exconfig_id', str(edit_roster['exconfig_id']) if edit_roster and edit_roster.get('exconfig_id') else ''),
        'applied_from': request.values.get('applied_from', (edit_roster.get('applied_from') or '') if edit_roster else datetime.now().strftime('%d/%m/%Y')),
        'max_lectures': request.values.get('max_lectures', '6'),
        'fetch': '1' if edit_id else request.values.get('fetch', ''),
    }
    rows = StudentAttendanceModel.get_timetable_rows(filters) if (filters['fetch'] == '1' or request.method == 'POST') else []

    page = max(1, safe_int(request.args.get('page'), 1))
    per_page = 10
    rosters, total = StudentAttendanceModel.get_roster_list_paginated(
        loc_id=session.get('selected_loc'), page=page, per_page=per_page
    )
    total_pages = max(1, math.ceil(total / per_page))
    pagination = {
        'page': page, 'per_page': per_page, 'total': total, 'total_pages': total_pages,
        'has_prev': page > 1, 'has_next': page < total_pages,
    }

    lookups = _base_lookups(filters)
    lookups['exam_configs'] = StudentAttendanceModel.get_exam_configs(
        safe_int(filters['degree_id'], 0) or None,
        safe_int(filters['session_id'], 0) or None,
    )
    tabs, bc = _attendance_tabs('Time Table')
    return render_template('student_attendance/timetable.html',
                           filters=filters, lookups=lookups, rows=rows,
                           rosters=rosters, edit_roster=edit_roster,
                           pagination=pagination, page_range=get_pagination_range(page, total_pages),
                           attendance_tabs=tabs, attendance_breadcrumb=bc)


@attendance_bp.route('/timetable/download/<int:roster_id>')
def timetable_download(roster_id):
    _require_att_perm(['Time Table', 'Time Table Day Wise Report'])
    roster = StudentAttendanceModel.get_roster_by_id(roster_id)
    rows = StudentAttendanceModel.get_timetable_rows({'roster_id': roster_id})
    tt_headers = ['S.No.', 'Day', 'Time', 'Course', 'Type', 'Teacher', 'Room', 'Applied From']
    tt_rows = [
        [i + 1, r['day_name'], f"{r['start_time']}-{r['end_time']}", f"{r['coursecode']} - {r['coursename']}",
         r['lecture_type'], r['teacher_name'], r['room_no'], r['applied_from']]
        for i, r in enumerate(rows)
    ]
    subtitle = (
        f"{roster['college_name']} | {roster['degree_name']} ({roster['class_name']}) — {roster['session_name']}"
        if roster else f"Time Table Roster #{roster_id}"
    )
    buf = generate_crystal_pdf(
        title='CLASS TIME TABLE',
        subtitle=subtitle,
        filters_meta={
            'Session': roster['session_name'] if roster else '',
            'Applied From': roster['applied_from'] if roster else '',
            'Slots': len(rows),
        },
        headers=tt_headers, rows=tt_rows, landscape_mode=True,
        signature_labels=['Time Table Incharge', 'Dean of College'],
    )
    resp = make_response(buf.getvalue())
    resp.headers['Content-Type'] = 'application/pdf'
    resp.headers['Content-Disposition'] = f'inline; filename="{safe_filename(f"timetable_roster_{roster_id}.pdf")}"'
    return resp


@attendance_bp.route('/timetable_report')
def timetable_report():
    _require_att_perm('Time Table Day Wise Report')
    filters = {
        'session_id': request.args.get('session_id', ''),
        'college_id': request.args.get('college_id', ''),
        'degree_id': request.args.get('degree_id', ''),
        'day_id': request.args.get('day_id', ''),
        'teacher': request.args.get('teacher', ''),
        'sem_type': request.args.get('sem_type', ''),
        'fetch': request.args.get('fetch', ''),
    }
    exp = (request.args.get('export') or '').lower()
    rows = StudentAttendanceModel.get_timetable_rows(filters) if (filters['fetch'] == '1' or exp in ('excel', 'pdf')) else []
    tt_headers = ['S.No.', 'Day', 'Time', 'Course', 'Type', 'Teacher', 'Room', 'College', 'Degree / Sem']
    tt_rows = [[i + 1, r['day_name'], f"{r['start_time']}-{r['end_time']}", f"{r['coursecode']} - {r['coursename']}", r['lecture_type'], r['teacher_name'], r['room_no'], r['collegename'], f"{r['degreename']} ({r['semester_roman']})"] for i, r in enumerate(rows)]
    if exp == 'excel':
        return _export_excel(
            'timetable_daywise.xlsx', tt_headers, tt_rows,
            title='TIME TABLE DAY WISE REPORT',
            subtitle=f"CCS HAU Class Schedule | Entries: {len(rows)}",
        )
    if exp == 'pdf':
        buf = generate_crystal_pdf(
            title='TIME TABLE DAY WISE REPORT',
            subtitle='CCS HAU Class Schedule',
            filters_meta={'Semester Type': filters['sem_type'] or 'All', 'Entries': len(rows)},
            headers=tt_headers, rows=tt_rows, landscape_mode=True,
            signature_labels=['Time Table Incharge', 'Dean of College'],
        )
        resp = make_response(buf.getvalue())
        resp.headers['Content-Type'] = 'application/pdf'
        resp.headers['Content-Disposition'] = f'inline; filename="{safe_filename("timetable_daywise.pdf")}"'
        return resp
    lookups = _base_lookups(filters)
    if len(lookups.get('colleges') or []) == 1 and not safe_int(filters['college_id'], 0):
        filters['college_id'] = str(lookups['colleges'][0]['id'])
        lookups['degrees'] = StudentAttendanceModel.get_degrees(filters['college_id'])
    elif not safe_int(filters['college_id'], 0):
        lookups['degrees'] = StudentAttendanceModel.get_degrees(None)
    tabs, bc = _attendance_tabs('Time Table Day Wise Report')
    return render_template('student_attendance/timetable_report.html',
                           filters=filters, lookups=lookups,
                           days=StudentAttendanceModel.DAYS_MAP, rows=rows,
                           attendance_tabs=tabs, attendance_breadcrumb=bc)


# ==============================================================================
# STUDENT ATTENDANCE ANALYTICS DASHBOARD (Module 74)
# ==============================================================================

@attendance_bp.route('/')
@attendance_bp.route('/dashboard')
def dashboard():
    from app.db import DB
    from app.cache import data_cache, cached_call
    from app.models.dashboard_scope import DashboardScopeModel

    view_as = (request.args.get('view_as') or '').strip().lower()
    scope = DashboardScopeModel.resolve(
        session.get('user_id'), session.get('emp_id'), session.get('selected_loc'), view_as=view_as
    )
    role = scope['role']
    allowed_cids = scope.get('college_ids') or []

    def _load_att_dash():
        sessions = DB.fetch_all("""
            SELECT pk_sessionid AS id, LTRIM(RTRIM(sessionname)) AS name
            FROM SMS_AcademicSession_Mst
            ORDER BY sessionorder DESC, pk_sessionid DESC
        """)
        colleges = DB.fetch_all("""
            SELECT pk_collegeid AS id, LTRIM(RTRIM(collegename)) AS name
            FROM SMS_College_Mst ORDER BY collegename
        """)
        degrees = DB.fetch_all("""
            SELECT pk_degreeid AS id, LTRIM(RTRIM(degreename)) AS name, ISNULL(fk_degreetypeid, 0) AS fk_degreetypeid
            FROM SMS_Degree_Mst WHERE degreename NOT LIKE '%---%' ORDER BY degreename
        """)
        latest = DB.fetch_one("""
            SELECT TOP 1 a.Fk_SessionId AS sid
            FROM FMS_StudentAttendance_Mst a
            JOIN SMS_AcademicSession_Mst s ON a.Fk_SessionId = s.pk_sessionid
            GROUP BY a.Fk_SessionId, s.sessionorder
            HAVING COUNT(*) >= 100
            ORDER BY s.sessionorder DESC
        """)
        default_session = int(latest['sid']) if latest else (int(sessions[0]['id']) if sessions else 0)
        return (sessions, colleges, degrees, default_session)

    sessions, all_colleges, all_degrees, default_session = cached_call(data_cache, ('att_dash_lookups_v2',), 180.0, _load_att_dash)
    if role in ('dean', 'office_loc') and allowed_cids:
        colleges = [c for c in all_colleges if int(c['id']) in allowed_cids]
    elif role in ('teacher', 'hod'):
        colleges = []
    else:
        colleges = all_colleges

    if role == 'dean_pgs':
        degrees = [d for d in all_degrees if (int(d['fk_degreetypeid']) in (2, 4) and 'mba' not in d['name'].lower()) or 'pg diploma' in d['name'].lower()]
    elif role == 'teacher':
        degrees = []
    else:
        degrees = all_degrees

    init_college = allowed_cids[0] if (role in ('dean', 'office_loc') and len(allowed_cids) == 1) else 0
    return render_template(
        'student_attendance/dashboard.html',
        sessions=sessions,
        colleges=colleges,
        degrees=degrees,
        default_session=default_session,
        dash_scope=scope,
        view_as=view_as,
        init_college=init_college,
    )


@attendance_bp.route('/api/dashboard_stats')
def api_attendance_dashboard_stats():
    from app.db import DB
    from app.cache import data_cache
    from app.models.dashboard_scope import DashboardScopeModel

    view_as = (request.args.get('view_as') or '').strip().lower()
    scope = DashboardScopeModel.resolve(
        session.get('user_id'), session.get('emp_id'), session.get('selected_loc'), view_as=view_as
    )
    role = scope['role']
    allowed_cids = scope.get('college_ids') or []

    session_id = safe_int(request.args.get('session_id'), 0)
    college_id = safe_int(request.args.get('college_id'), 0)
    degree_id = safe_int(request.args.get('degree_id'), 0)

    # OWASP A01: Server-side role clamping
    if role in ('dean', 'office_loc') and allowed_cids:
        if college_id and college_id not in allowed_cids:
            college_id = allowed_cids[0]
        elif len(allowed_cids) == 1:
            college_id = allowed_cids[0]
    elif role in ('teacher', 'hod'):
        college_id = 0

    cache_key = ('att_dash_v2', scope['cache_tag'], session_id, college_id, degree_id)
    cached, hit = data_cache.get(cache_key)
    if hit:
        return jsonify(cached)

    where = ["1=1"]
    params = []
    trend_where = ["1=1"]
    trend_params = []
    if session_id:
        where.append("a.Fk_SessionId = ?")
        params.append(session_id)
    if college_id:
        where.append("a.Fk_CollegeId = ?")
        params.append(college_id)
        trend_where.append("a.Fk_CollegeId = ?")
        trend_params.append(college_id)
    elif role in ('dean', 'office_loc'):
        if allowed_cids:
            ph_c = ','.join(['?'] * len(allowed_cids))
            where.append(f"a.Fk_CollegeId IN ({ph_c})")
            params.extend(allowed_cids)
            trend_where.append(f"a.Fk_CollegeId IN ({ph_c})")
            trend_params.extend(allowed_cids)
        elif role == 'office_loc':
            where.append("1=0")
            trend_where.append("1=0")
    if degree_id:
        where.append("a.Fk_DegreeId = ?")
        params.append(degree_id)
    if role == 'dean_pgs':
        pg_ex = f"EXISTS (SELECT 1 FROM SMS_Degree_Mst dg_a WHERE dg_a.pk_degreeid = a.Fk_DegreeId AND {DashboardScopeModel.pg_degree_sql('dg_a')})"
        where.append(pg_ex)
        trend_where.append(pg_ex)
    elif role == 'teacher':
        eid = scope.get('emp_id') or ''
        uid = scope.get('user_id') or ''
        if eid:
            t_cond = """(
                LTRIM(RTRIM(ISNULL(a.MarkedBy, ''))) IN (?, ?)
                OR EXISTS (
                    SELECT 1 FROM SMS_TCourseAlloc_Mst tm
                    INNER JOIN SMS_TCourseAlloc_Dtl td ON td.fk_tcourseallocid = tm.pk_tcourseallocid
                    WHERE tm.fk_employeeid = ? AND tm.fk_sessionid = a.Fk_SessionId
                      AND tm.fk_collegeid = a.Fk_CollegeId AND td.fk_courseid = a.Fk_courseid
                      AND ISNULL(td.Isactive, 1) = 1
                )
            )"""
            where.append(t_cond)
            params.extend([eid, uid, eid])
            trend_where.append(t_cond)
            trend_params.extend([eid, uid, eid])
        else:
            where.append("1=0")
            trend_where.append("1=0")
    elif role == 'hod':
        h_conds = []
        h_p = []
        if scope.get('hr_dept_ids'):
            ph_h = ','.join(['?'] * len(scope['hr_dept_ids']))
            h_conds.append(f"EXISTS (SELECT 1 FROM SMS_Course_Mst crs_h WHERE crs_h.pk_courseid = a.Fk_courseid AND crs_h.fk_DeptEmpid IN ({ph_h}))")
            h_p.extend(scope['hr_dept_ids'])
        if scope.get('sms_dept_ids'):
            ph_s = ','.join(['?'] * len(scope['sms_dept_ids']))
            h_conds.append(f"EXISTS (SELECT 1 FROM SMS_Course_Mst crs_s WHERE crs_s.pk_courseid = a.Fk_courseid AND crs_s.fk_Deptid IN ({ph_s}))")
            h_p.extend(scope['sms_dept_ids'])
        if scope.get('branch_ids'):
            ph_b = ','.join(['?'] * len(scope['branch_ids']))
            h_conds.append(f"a.Fk_BranchId IN ({ph_b})")
            h_p.extend(scope['branch_ids'])
        hc_sql = f"({' OR '.join(h_conds)})" if h_conds else "1=0"
        where.append(hc_sql)
        params.extend(h_p)
        trend_where.append(hc_sql)
        trend_params.extend(h_p)

    w_sql = " AND ".join(where)
    tw_sql = " AND ".join(trend_where)

    # 1. Master lecture KPIs
    mst_kpi = DB.fetch_one(f"""
        SELECT
            COUNT(*) AS total_lectures,
            COUNT(DISTINCT a.Fk_courseid) AS courses_cnt,
            COUNT(DISTINCT a.MarkedBy) AS teachers_cnt,
            SUM(CASE WHEN ISNULL(a.IsLock, 0) = 1 THEN 1 ELSE 0 END) AS locked_cnt,
            SUM(CASE WHEN UPPER(LTRIM(RTRIM(ISNULL(a.theorypractical,'')))) = 'T' THEN 1 ELSE 0 END) AS theory_cnt,
            SUM(CASE WHEN UPPER(LTRIM(RTRIM(ISNULL(a.theorypractical,'')))) = 'P' THEN 1 ELSE 0 END) AS practical_cnt
        FROM FMS_StudentAttendance_Mst a
        WHERE {w_sql}
    """, params) or {}

    # 2. Detail Present/Absent breakdown
    dtl_rows = DB.fetch_all(f"""
        SELECT UPPER(LTRIM(RTRIM(ISNULL(d.Attandance, '')))) AS code, COUNT(*) AS cnt
        FROM FMS_StudentAttendance_Dtls d
        INNER JOIN FMS_StudentAttendance_Mst a ON d.Fk_Attid = a.Pk_AttId
        WHERE {w_sql}
        GROUP BY UPPER(LTRIM(RTRIM(ISNULL(d.Attandance, ''))))
    """, params)
    p_cnt = sum(int(r['cnt']) for r in dtl_rows if r['code'] in ('P', 'PRESENT'))
    a_cnt = sum(int(r['cnt']) for r in dtl_rows if r['code'] in ('A', 'ABSENT'))
    b_cnt = sum(int(r['cnt']) for r in dtl_rows if r['code'] in ('B', 'L', 'ML', 'OD'))
    other_cnt = sum(int(r['cnt']) for r in dtl_rows if r['code'] not in ('P', 'PRESENT', 'A', 'ABSENT', 'B', 'L', 'ML', 'OD'))
    total_marks = p_cnt + a_cnt + b_cnt + other_cnt
    present_pct = round(((p_cnt + b_cnt) / total_marks) * 100, 1) if total_marks > 0 else 0.0

    ben_cnt = (DB.fetch_scalar("SELECT COUNT(*) FROM FMS_StuAttendanceBenefits") or 0) if role == 'university' else 0
    susp_cnt = (DB.fetch_scalar("SELECT COUNT(*) FROM sms_AttendanceSuspend") or 0) if role == 'university' else 0

    # 3. Session-wise Lecture Trend (scoped to user role!)
    sess_trend = DB.fetch_all(f"""
        SELECT TOP 8
            LTRIM(RTRIM(s.sessionname)) AS session_name,
            s.sessionorder,
            COUNT(*) AS lectures
        FROM FMS_StudentAttendance_Mst a
        INNER JOIN SMS_AcademicSession_Mst s ON a.Fk_SessionId = s.pk_sessionid
        WHERE {tw_sql}
        GROUP BY s.pk_sessionid, s.sessionname, s.sessionorder
        ORDER BY s.sessionorder DESC
    """, trend_params)
    sess_trend = list(reversed(sess_trend))

    # 4. Monthly Lecture Marking Trend
    m_rows = DB.fetch_all(f"""
        SELECT MONTH(a.AttDate) AS m, COUNT(*) AS cnt
        FROM FMS_StudentAttendance_Mst a
        WHERE {w_sql} AND a.AttDate IS NOT NULL
        GROUP BY MONTH(a.AttDate)
        ORDER BY m
    """, params)
    m_map = {int(r['m']): int(r['cnt'] or 0) for r in m_rows}
    m_names = ['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec']

    # 5. Summary Breakdown: Course-wise for Teacher/HOD, College-wise for Dean/Dean PGS/University
    if role in ('teacher', 'hod'):
        col_rows = DB.fetch_all(f"""
            SELECT TOP 15
                LTRIM(RTRIM(ISNULL(crs.coursecode, ''))) + ' - ' + LTRIM(RTRIM(ISNULL(crs.coursename, ''))) AS college_name,
                COUNT(*) AS lectures,
                COUNT(DISTINCT a.Fk_CollegeId) AS courses,
                COUNT(DISTINCT a.MarkedBy) AS teachers,
                SUM(CASE WHEN ISNULL(a.IsLock, 0) = 1 THEN 1 ELSE 0 END) AS locked,
                SUM(CASE WHEN UPPER(LTRIM(RTRIM(ISNULL(a.theorypractical,'')))) = 'T' THEN 1 ELSE 0 END) AS theory,
                SUM(CASE WHEN UPPER(LTRIM(RTRIM(ISNULL(a.theorypractical,'')))) = 'P' THEN 1 ELSE 0 END) AS practical
            FROM FMS_StudentAttendance_Mst a
            INNER JOIN SMS_Course_Mst crs ON a.Fk_courseid = crs.pk_courseid
            WHERE {w_sql}
            GROUP BY crs.pk_courseid, crs.coursecode, crs.coursename
            ORDER BY lectures DESC
        """, params)
    else:
        col_rows = DB.fetch_all(f"""
            SELECT TOP 12
                LTRIM(RTRIM(c.collegename)) AS college_name,
                COUNT(*) AS lectures,
                COUNT(DISTINCT a.Fk_courseid) AS courses,
                COUNT(DISTINCT a.MarkedBy) AS teachers,
                SUM(CASE WHEN ISNULL(a.IsLock, 0) = 1 THEN 1 ELSE 0 END) AS locked,
                SUM(CASE WHEN UPPER(LTRIM(RTRIM(ISNULL(a.theorypractical,'')))) = 'T' THEN 1 ELSE 0 END) AS theory,
                SUM(CASE WHEN UPPER(LTRIM(RTRIM(ISNULL(a.theorypractical,'')))) = 'P' THEN 1 ELSE 0 END) AS practical
            FROM FMS_StudentAttendance_Mst a
            INNER JOIN SMS_College_Mst c ON a.Fk_CollegeId = c.pk_collegeid
            WHERE {w_sql}
            GROUP BY c.pk_collegeid, c.collegename
            ORDER BY lectures DESC
        """, params)

    # 6. Degree-wise Attendance Sessions (Top 10)
    deg_rows = DB.fetch_all(f"""
        SELECT TOP 10
            LTRIM(RTRIM(d.degreename)) AS degree_name,
            COUNT(*) AS lectures
        FROM FMS_StudentAttendance_Mst a
        INNER JOIN SMS_Degree_Mst d ON a.Fk_DegreeId = d.pk_degreeid
        WHERE {w_sql}
        GROUP BY d.pk_degreeid, d.degreename
        ORDER BY lectures DESC
    """, params)

    total_lec = int(mst_kpi.get('total_lectures') or 0)
    locked_cnt = int(mst_kpi.get('locked_cnt') or 0)
    lock_pct = round((locked_cnt / total_lec) * 100, 1) if total_lec > 0 else 0.0

    payload = {
        'role': role,
        'kpi': {
            'total_lectures': total_lec,
            'courses_cnt': int(mst_kpi.get('courses_cnt') or 0),
            'teachers_cnt': int(mst_kpi.get('teachers_cnt') or 0),
            'total_marks': total_marks,
            'present_pct': present_pct,
            'locked_cnt': locked_cnt,
            'lock_pct': lock_pct,
            'theory_cnt': int(mst_kpi.get('theory_cnt') or 0),
            'practical_cnt': int(mst_kpi.get('practical_cnt') or 0),
            'ben_cnt': int(ben_cnt),
            'susp_cnt': int(susp_cnt),
        },
        'session_trend': {
            'categories': [r['session_name'] for r in sess_trend],
            'lectures': [int(r['lectures'] or 0) for r in sess_trend],
        },
        'presence_pie': [
            {'name': 'Present', 'y': p_cnt, 'color': '#16a34a'},
            {'name': 'Absent', 'y': a_cnt, 'color': '#dc2626'},
            {'name': 'Benefit / Leave', 'y': b_cnt, 'color': '#2563eb'},
        ],
        'monthly': {
            'categories': m_names,
            'lectures': [m_map.get(i, 0) for i in range(1, 13)],
        },
        'college_chart': {
            'categories': [r['college_name'][:32] for r in col_rows[:10]],
            'lectures': [int(r['lectures'] or 0) for r in col_rows[:10]],
        },
        'degree_chart': {
            'categories': [r['degree_name'] for r in deg_rows],
            'lectures': [int(r['lectures'] or 0) for r in deg_rows],
        },
        'mode_lock': [
            {'name': 'Theory Lectures', 'y': int(mst_kpi.get('theory_cnt') or 0), 'color': '#2563eb'},
            {'name': 'Practical Sessions', 'y': int(mst_kpi.get('practical_cnt') or 0), 'color': '#0d9488'},
            {'name': 'Locked Sessions', 'y': locked_cnt, 'color': '#16a34a'},
            {'name': 'Unlocked Sessions', 'y': max(0, total_lec - locked_cnt), 'color': '#d97706'},
        ],
        'college_table': [
            {
                'college_name': r['college_name'],
                'lectures': int(r['lectures'] or 0),
                'courses': int(r['courses'] or 0),
                'teachers': int(r['teachers'] or 0),
                'theory': int(r['theory'] or 0),
                'practical': int(r['practical'] or 0),
                'lock_pct': round((int(r['locked'] or 0) / int(r['lectures'] or 1)) * 100, 1),
            }
            for r in col_rows
        ],
    }
    data_cache.set(cache_key, payload, ttl=120)
    return jsonify(payload)
