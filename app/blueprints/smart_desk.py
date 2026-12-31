"""
Smart Academic Desk Blueprint (100% Additive Optional Quick Shortcut for Teachers, HODs & Deans).

Zero changes to any existing classic Academics, Attendance, or Examination routes.
Provides:
  - /smart_desk/                                        -> Smart Role Hub (redirects to user's primary desk)
  - /smart_desk/teacher                                 -> My Courses Single-Place Desk (all assigned courses, counts & lock status)
  - /smart_desk/teacher/course/<course_id>              -> Single-Window Course Workspace (Cross-Location Marks + Attendance)
  - /smart_desk/teacher/course/<course_id>/save_marks   -> Save Draft or Submit & Lock across all locations/degrees
  - /smart_desk/teacher/course/<course_id>/save_att     -> Save Attendance across all locations/degrees
  - /smart_desk/teacher/course/<course_id>/marks_template.xlsx -> Download pre-filled Excel marks sheet
  - /smart_desk/teacher/course/<course_id>/marks_upload_xlsx   -> Bulk upload marks from Excel
  - /smart_desk/teacher/course/<course_id>/marks_report.pdf    -> Auto-separated PDF by Location & M.Sc./Ph.D./Degree
  - /smart_desk/hod/course_offer                        -> 1-Click Cross-Location HOD Course Offer
  - /smart_desk/hod/teacher_assign                      -> 1-Click Cross-Location & Multi-Group Teacher Assignment
  - /smart_desk/approvals                               -> Role-Scoped HOD / Dean / Teacher Quick Approvals Hub
"""
import io
import json
import os
from collections import OrderedDict
from datetime import datetime
from xml.sax.saxutils import escape as xml_escape

import openpyxl
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from flask import (
    Blueprint,
    current_app,
    flash,
    jsonify,
    make_response,
    redirect,
    render_template,
    request,
    session,
    url_for,
)
from pypdf import PdfReader, PdfWriter
from reportlab.lib.pagesizes import A4, portrait
from reportlab.pdfgen import canvas as rl_canvas

from app.blueprints.examination.marks_report import build_internal_marks_report_pdf_bytes
from app.db import DB
from app.models.approvals import PendingApprovalsModel
from app.models.smart_desk import SmartDeskModel
from app.security import is_portal_admin, safe_excel_cell, safe_filename, safe_int, safe_str

smart_desk_bp = Blueprint('smart_desk', __name__, url_prefix='/smart_desk')


def _require_login():
    if 'user_id' not in session:
        return redirect(url_for('auth.login'))
    return None


def _get_effective_emp(profile):
    """For regular users, strictly returns their own emp_id. Admins may optionally preview any emp_id."""
    if profile['is_admin']:
        req_emp = safe_str(request.values.get('preview_emp_id'), 30)
        if req_emp:
            return req_emp
    return profile['emp_id']


def _prefix_approval_urls(data):
    prefix = (request.script_root or '').rstrip('/')
    if not prefix or not isinstance(data, dict):
        return data

    def _p(u):
        if isinstance(u, str) and u.startswith('/') and not u.startswith(prefix + '/'):
            return prefix + u
        return u

    out = dict(data)
    if isinstance(out.get('items'), list):
        out['items'] = [{**it, 'go_url': _p(it.get('go_url'))} for it in out['items']]
    if isinstance(out.get('rows'), list):
        out['rows'] = [{**r, 'go_url': _p(r.get('go_url'))} for r in out['rows']]
    return out


def _desk_context(active_tab):
    user_id = session['user_id']
    emp_id = (session.get('emp_id') or '').strip()
    loc_id = str(session.get('selected_loc') or session.get('default_loc') or '')
    profile = SmartDeskModel.get_user_desk_profile(user_id, emp_id, loc_id)
    pending = _prefix_approval_urls(PendingApprovalsModel.get_for_user(
        user_id, emp_id=emp_id, loc_id=loc_id,
        portal_emp_emulated=bool(session.get('portal_emp_emulated')),
    ))
    return {
        'desk_profile': profile,
        'active_tab': active_tab,
        'pending_approvals': pending,
        'sessions': SmartDeskModel.get_recent_sessions(8),
    }


# ----------------------------------------------------------------------
# 1. SMART DESK LANDING / ROUTER
# ----------------------------------------------------------------------
@smart_desk_bp.route('/')
def home():
    redir = _require_login()
    if redir:
        return redir
    ctx = _desk_context('home')
    p = ctx['desk_profile']
    if p.get('can_my_courses') and p.get('assigned_course_count', 0) > 0:
        return redirect(url_for('smart_desk.teacher_courses'))
    if p.get('can_quick_offer'):
        return redirect(url_for('smart_desk.hod_course_offer'))
    if p.get('can_multi_assign'):
        return redirect(url_for('smart_desk.hod_teacher_assign'))
    if p.get('can_my_courses'):
        return redirect(url_for('smart_desk.teacher_courses'))
    if p.get('can_teacher_approvals'):
        return redirect(url_for('smart_desk.teacher_approvals'))
    if p.get('can_marks_approve'):
        return redirect(url_for('smart_desk.batch_marks_approval'))
    if p.get('can_pg_advisory'):
        return redirect(url_for('smart_desk.pg_advisory_queue'))
    if p.get('can_hod_cockpit'):
        return redirect(url_for('smart_desk.hod_cockpit'))
    if p.get('can_approvals_hub'):
        return redirect(url_for('smart_desk.approvals_hub'))
    if p.get('can_pg_course_alloc'):
        return redirect(url_for('academics.course_allocation_pg'))
    if p.get('can_hod_req_course_alloc'):
        return redirect(url_for('course_allocation.course_allocation_hod_request'))
    if p.get('can_manage_deadlines'):
        return redirect(url_for('smart_desk.grade_deadlines_manager'))
    flash('Access Denied: No Smart Desk shortcuts are granted in your page rights for this location.', 'perm_denied')
    return redirect(url_for('main.index'))


# ----------------------------------------------------------------------
# 2. TEACHER: MY COURSES SINGLE-PLACE DESK
# ----------------------------------------------------------------------
@smart_desk_bp.route('/teacher')
def teacher_courses():
    redir = _require_login()
    if redir:
        return redir
    ctx = _desk_context('teacher')
    profile = ctx['desk_profile']
    if not (profile.get('can_my_courses') or profile.get('is_admin')):
        flash('Access Denied: You do not have Marks Entry or Attendance page rights for this location.', 'perm_denied')
        return redirect(url_for('smart_desk.home'))
    eff_emp = _get_effective_emp(profile)

    def_sess = SmartDeskModel.get_teacher_default_session(eff_emp)
    session_id = safe_int(request.args.get('session_id'), def_sess['id'])
    courses = SmartDeskModel.get_teacher_courses_summary(eff_emp, session_id) if eff_emp else []
    from app.models.smart_desk_ext import SmartDeskExtModel
    appr_counts = SmartDeskExtModel.get_teacher_approval_counts_by_course(eff_emp, session_id, user_id=session['user_id']) if eff_emp else {}
    total_teacher_pending = sum(v.get('total', 0) for v in appr_counts.values())

    # Summary KPIs across all assigned courses
    total_courses = len(courses)
    total_students = sum(c['student_count'] for c in courses)
    total_locations = len({col['id'] for c in courses for col in c['colleges']})
    fully_locked = sum(1 for c in courses if c['student_count'] > 0 and c['locked_count'] >= c['student_count'])

    # Admin helper: sample teachers with courses in this session so admin can test/assist
    sample_teachers = []
    if profile['is_admin']:
        sample_teachers = DB.fetch_all("""
            SELECT TOP 60 E.pk_empid AS id, LTRIM(RTRIM(E.empcode)) AS empcode,
                   LTRIM(RTRIM(E.empname)) AS empname, COUNT(DISTINCT TD.fk_courseid) AS crs_cnt
            FROM SMS_TCourseAlloc_Mst TM
            INNER JOIN SMS_TCourseAlloc_Dtl TD ON TD.fk_tcourseallocid = TM.pk_tcourseallocid
            INNER JOIN SAL_Employee_Mst E ON E.pk_empid = TM.fk_employeeid
            WHERE TM.fk_sessionid = ? AND ISNULL(TD.Isactive, 1) = 1
            GROUP BY E.pk_empid, E.empcode, E.empname
            ORDER BY COUNT(DISTINCT TM.fk_collegeid) DESC, E.empname
        """, [session_id])

    return render_template(
        'smart_desk/teacher_courses.html',
        **ctx,
        session_id=session_id,
        eff_emp=eff_emp,
        courses=courses,
        kpis={
            'total_courses': total_courses,
            'total_students': total_students,
            'total_locations': total_locations,
            'fully_locked': fully_locked,
            'pending_approvals': total_teacher_pending,
        },
        appr_counts=appr_counts,
        sample_teachers=sample_teachers,
    )


# ----------------------------------------------------------------------
# 3. TEACHER: SINGLE-WINDOW COURSE WORKSPACE (MARKS + ATTENDANCE)
# ----------------------------------------------------------------------
@smart_desk_bp.route('/teacher/course/<int:course_id>')
def teacher_course_workspace(course_id):
    redir = _require_login()
    if redir:
        return redir
    ctx = _desk_context('teacher')
    profile = ctx['desk_profile']
    if not (profile.get('can_my_courses') or profile.get('is_admin')):
        flash('Access Denied: You do not have Marks Entry or Attendance page rights for this location.', 'perm_denied')
        return redirect(url_for('smart_desk.home'))
    eff_emp = _get_effective_emp(profile)
    def_sess = SmartDeskModel.get_teacher_default_session(eff_emp)
    session_id = safe_int(request.args.get('session_id'), def_sess['id'])
    mode = (request.args.get('mode') or 'marks').strip().lower()
    if mode not in ('marks', 'attendance', 'special'):
        mode = 'marks'
    # Auto-switch mode strictly to an allowed mode based on user's UM_UserPageRights
    if mode == 'marks' and not profile.get('can_marks_regular'):
        mode = 'attendance' if profile.get('can_attendance') else ('special' if profile.get('can_special_marks') else 'marks')
    elif mode == 'attendance' and not profile.get('can_attendance'):
        mode = 'marks' if profile.get('can_marks_regular') else ('special' if profile.get('can_special_marks') else 'attendance')
    elif mode == 'special' and not profile.get('can_special_marks'):
        mode = 'marks' if profile.get('can_marks_regular') else ('attendance' if profile.get('can_attendance') else 'special')
    stype = (request.args.get('stype') or 'igrade').strip().lower()
    allowed_stypes = [
        k for k, flag in (
            ('igrade', 'can_special_igrade'),
            ('supplementary', 'can_special_supp'),
            ('reval', 'can_special_reval'),
            ('revised', 'can_special_revised'),
            ('ncc_nss', 'can_special_ncc'),
        )
        if profile.get(flag) or profile.get('is_admin')
    ]
    if allowed_stypes and stype not in allowed_stypes:
        stype = allowed_stypes[0]
    elif stype not in ('igrade', 'supplementary', 'reval', 'revised', 'ncc_nss'):
        stype = 'igrade'
    show_all_special = (request.args.get('show_all') == '1')

    att_date = request.args.get('att_date') or datetime.now().strftime('%Y-%m-%d')
    tp = (request.args.get('tp') or 'T').strip().upper()[:1]
    lecture_no = safe_int(request.args.get('lecture_no'), 1, 1, 10)

    is_admin_view = profile['is_admin'] and not request.args.get('preview_emp_id')
    marks_data = SmartDeskModel.get_unified_course_marks_data(eff_emp, session_id, course_id, is_admin=is_admin_view)
    if not marks_data:
        flash('Course not found.', 'danger')
        return redirect(url_for('smart_desk.teacher_courses', session_id=session_id))
    if marks_data.get('error'):
        flash(marks_data['error'], 'danger')
        return redirect(url_for('smart_desk.teacher_courses', session_id=session_id))

    att_data = SmartDeskModel.get_unified_attendance_data(
        eff_emp, session_id, course_id, att_date, theory_practical=tp, lecture_no=lecture_no, is_admin=is_admin_view
    )

    from app.models.smart_desk_ext import SmartDeskExtModel
    special_counts = SmartDeskExtModel.get_special_marks_counts(eff_emp, session_id, course_id, is_admin=is_admin_view)
    special_data = (
        SmartDeskExtModel.get_special_marks_data(
            eff_emp, session_id, course_id, stype=stype,
            show_all_for_edit=show_all_special, is_admin=is_admin_view,
        )
        if mode == 'special' else None
    )

    sess_row = DB.fetch_one("SELECT LTRIM(RTRIM(sessionname)) AS name FROM SMS_AcademicSession_Mst WHERE pk_sessionid = ?", [session_id])
    session_name = sess_row['name'] if sess_row else ''

    # Collect unique group/batch labels for filter pills
    group_labels = sorted({s['group_label'] for s in marks_data['students'] if s.get('group_label')})

    can_write_special_cur = bool(profile.get('is_admin') or profile.get({
        'igrade': 'can_write_special_igrade',
        'supplementary': 'can_write_special_supp',
        'reval': 'can_write_special_reval',
        'revised': 'can_write_special_revised',
        'ncc_nss': 'can_write_special_ncc',
    }.get(stype, ''), False))

    return render_template(
        'smart_desk/course_workspace.html',
        **ctx,
        session_id=session_id,
        session_name=session_name,
        eff_emp=eff_emp,
        course_id=course_id,
        mode=mode,
        stype=stype,
        show_all_special=show_all_special,
        special_counts=special_counts,
        special_data=special_data,
        marks_data=marks_data,
        att_data=att_data,
        group_labels=group_labels,
        can_write_special_cur=can_write_special_cur,
    )


@smart_desk_bp.route('/teacher/course/<int:course_id>/save_marks', methods=['POST'])
def save_course_marks(course_id):
    redir = _require_login()
    if redir:
        return redir
    ctx = _desk_context('teacher')
    profile = ctx['desk_profile']
    if not (profile.get('can_write_marks_regular') or profile.get('is_admin')):
        flash('You do not have Add/Update rights for Regular Marks Entry at this location.', 'danger')
        return redirect(url_for('smart_desk.teacher_course_workspace', course_id=course_id, session_id=safe_int(request.form.get('session_id'), 0), mode='marks'))
    eff_emp = _get_effective_emp(profile)
    session_id = safe_int(request.form.get('session_id'), 0)
    action = (request.form.get('action') or 'SAVE').strip().upper()
    is_submit = (action == 'SUBMIT')
    is_admin_view = profile['is_admin'] and not request.form.get('preview_emp_id')

    try:
        entries = json.loads(request.form.get('entries_json') or '[]')
        saved_cnt, errs = SmartDeskModel.save_unified_course_marks(
            eff_emp, session['user_id'], session_id, course_id, entries,
            submit_lock=is_submit, is_admin=is_admin_view,
        )
        if errs:
            flash(f"Validation warnings ({len(errs)}): " + ' | '.join(errs[:4]), 'warning')
        if saved_cnt > 0:
            flash(
                f'Marks {"submitted & locked" if is_submit else "saved as draft"} cleanly ({saved_cnt} cell entries across all assigned locations).',
                'success',
            )
        elif not errs:
            flash('No unlocked mark entries were changed.', 'info')
    except Exception:
        flash('Unable to save marks right now. Please verify all values and retry.', 'danger')

    redir_args = {'course_id': course_id, 'session_id': session_id, 'mode': 'marks'}
    if request.form.get('preview_emp_id'):
        redir_args['preview_emp_id'] = request.form.get('preview_emp_id')
    return redirect(url_for('smart_desk.teacher_course_workspace', **redir_args))


@smart_desk_bp.route('/teacher/course/<int:course_id>/save_attendance', methods=['POST'])
def save_course_attendance(course_id):
    redir = _require_login()
    if redir:
        return redir
    ctx = _desk_context('teacher')
    profile = ctx['desk_profile']
    if not (profile.get('can_write_attendance') or profile.get('is_admin')):
        flash('You do not have Add/Update rights for Student Attendance at this location.', 'danger')
        return redirect(url_for('smart_desk.teacher_course_workspace', course_id=course_id, session_id=safe_int(request.form.get('session_id'), 0), mode='attendance'))
    eff_emp = _get_effective_emp(profile)
    session_id = safe_int(request.form.get('session_id'), 0)
    att_date = request.form.get('att_date') or datetime.now().strftime('%Y-%m-%d')
    tp = (request.form.get('tp') or 'T').strip().upper()[:1]
    lecture_no = safe_int(request.form.get('lecture_no'), 1, 1, 10)
    remark = safe_str(request.form.get('remark'), 400)
    is_admin_view = profile['is_admin'] and not request.form.get('preview_emp_id')

    sids = request.form.getlist('student_ids')
    statuses = {int(s): (request.form.get(f'att_{s}') or 'P').strip().upper() for s in sids if str(s).isdigit()}

    ok, msg = SmartDeskModel.save_unified_attendance(
        eff_emp, session['user_id'], session_id, course_id,
        att_date, tp, lecture_no, remark, statuses, is_admin=is_admin_view,
    )
    flash(msg, 'success' if ok else 'danger')

    redir_args = {
        'course_id': course_id, 'session_id': session_id, 'mode': 'attendance',
        'att_date': att_date, 'tp': tp, 'lecture_no': lecture_no,
    }
    if request.form.get('preview_emp_id'):
        redir_args['preview_emp_id'] = request.form.get('preview_emp_id')
    return redirect(url_for('smart_desk.teacher_course_workspace', **redir_args))


# ----------------------------------------------------------------------
# 4. EXCEL TEMPLATE DOWNLOAD & BULK MARKS UPLOAD
# ----------------------------------------------------------------------
@smart_desk_bp.route('/teacher/course/<int:course_id>/marks_template.xlsx')
def download_marks_excel_template(course_id):
    redir = _require_login()
    if redir:
        return redir
    ctx = _desk_context('teacher')
    profile = ctx['desk_profile']
    if not (profile.get('can_marks_regular') or profile.get('is_admin')):
        return 'Forbidden: Marks Entry page rights required.', 403
    eff_emp = _get_effective_emp(profile)
    session_id = safe_int(request.args.get('session_id'), SmartDeskModel.get_teacher_default_session(eff_emp)['id'])
    is_admin_view = profile['is_admin'] and not request.args.get('preview_emp_id')

    data = SmartDeskModel.get_unified_course_marks_data(eff_emp, session_id, course_id, is_admin=is_admin_view)
    if not data or data.get('error'):
        return (data.get('error') if data else 'Course not found'), 403

    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = 'Marks Entry'

    hdr_fill = PatternFill(start_color='2D5A27', end_color='2D5A27', fill_type='solid')
    hdr_font = Font(bold=True, color='FFFFFF', size=10)
    thin = Side(border_style='thin', color='BFBFBF')
    bdr = Border(left=thin, right=thin, top=thin, bottom=thin)

    course = data['course']
    cols = data['logical_columns']

    headers = ['AllocID', 'S.No.', 'Location / College', 'Degree', 'Sem', 'Group', 'Enrollment No.', 'Student Name']
    for c in cols:
        headers.append(f"{c['name']} [Max:{c['max_val']}] [ExID:{c['exam_id']}]")

    ws.append(headers)
    for col_idx in range(1, len(headers) + 1):
        cell = ws.cell(row=1, column=col_idx)
        cell.fill = hdr_fill
        cell.font = hdr_font
        cell.alignment = Alignment(horizontal='center', vertical='center', wrap_text=True)
        cell.border = bdr
    ws.row_dimensions[1].height = 28

    for idx, stu in enumerate(data['students'], 1):
        row_vals = [
            stu['alloc_id'],
            idx,
            safe_excel_cell(stu['collegename']),
            safe_excel_cell(stu['degreename']),
            safe_excel_cell(stu['semester_roman']),
            safe_excel_cell(stu['group_label']),
            safe_excel_cell(stu['enrollmentno']),
            safe_excel_cell(stu['fullname']),
        ]
        for c in cols:
            cd = stu['cells'].get(str(c['exam_id']), {})
            if not cd.get('applicable'):
                row_vals.append('N/A')
            elif cd.get('absent'):
                row_vals.append(cd.get('absent_code') or 'A')
            else:
                row_vals.append(cd.get('val', ''))
        ws.append(row_vals)
        r_num = idx + 1
        for ci in range(1, len(headers) + 1):
            ws.cell(row=r_num, column=ci).border = bdr

    ws.column_dimensions['A'].width = 12
    ws.column_dimensions['B'].width = 7
    ws.column_dimensions['C'].width = 30
    ws.column_dimensions['D'].width = 22
    ws.column_dimensions['E'].width = 7
    ws.column_dimensions['F'].width = 9
    ws.column_dimensions['G'].width = 16
    ws.column_dimensions['H'].width = 26
    for idx_c in range(len(cols)):
        col_letter = openpyxl.utils.get_column_letter(9 + idx_c)
        ws.column_dimensions[col_letter].width = 20

    # Add concise Instructions sheet
    ws_i = wb.create_sheet('Instructions')
    ws_i.append(['CCS HAU Smart Academic Desk — Bulk Marks Upload Instructions'])
    ws_i['A1'].font = Font(bold=True, size=12, color='2D5A27')
    ws_i.append(['1. Do NOT modify Column A (AllocID) or the header row.'])
    ws_i.append(['2. Enter numeric marks (0 to Max Marks) in each exam column.'])
    ws_i.append(['3. Type "A" for Absent or "N" for Not Appeared.'])
    ws_i.append(['4. Already locked/submitted rows are automatically skipped and protected.'])
    ws_i.append(['5. Save as .xlsx and upload back in Single-Window Marks Entry (saves as Draft so you can review before final Lock).'])
    ws_i.column_dimensions['A'].width = 95

    buf = io.BytesIO()
    wb.save(buf)
    buf.seek(0)
    fname = safe_filename(f"Marks_Template_{course['coursecode']}.xlsx", default="Marks_Template.xlsx", ext=".xlsx")
    resp = make_response(buf.getvalue())
    resp.headers['Content-Type'] = 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet'
    resp.headers['Content-Disposition'] = f'attachment; filename="{fname}"'
    return resp


@smart_desk_bp.route('/teacher/course/<int:course_id>/marks_upload_xlsx', methods=['POST'])
def upload_marks_excel(course_id):
    redir = _require_login()
    if redir:
        return redir
    ctx = _desk_context('teacher')
    profile = ctx['desk_profile']
    if not (profile.get('can_write_marks_regular') or profile.get('is_admin')):
        flash('You do not have Add/Update rights for Marks Entry at this location.', 'danger')
        return redirect(url_for('smart_desk.teacher_course_workspace', course_id=course_id, session_id=safe_int(request.form.get('session_id'), 0), mode='marks'))
    eff_emp = _get_effective_emp(profile)
    session_id = safe_int(request.form.get('session_id'), 0)
    is_admin_view = profile['is_admin'] and not request.form.get('preview_emp_id')

    up_file = request.files.get('excel_file')
    if not up_file or not up_file.filename:
        flash('Please select an .xlsx file to upload.', 'warning')
    elif not up_file.filename.lower().endswith('.xlsx'):
        flash('Only .xlsx Excel workbooks are supported.', 'danger')
    else:
        try:
            data = SmartDeskModel.get_unified_course_marks_data(eff_emp, session_id, course_id, is_admin=is_admin_view)
            if not data or data.get('error'):
                flash(data.get('error', 'Unauthorized') if data else 'Course not found', 'danger')
            else:
                wb = openpyxl.load_workbook(io.BytesIO(up_file.read()), data_only=True)
                ws = wb.active
                headers = [str(ws.cell(row=1, column=c).value or '').strip() for c in range(1, ws.max_column + 1)]

                # Map column index -> exam_id from "[ExID:14]" tag in header
                import re
                col_exam_map = {}
                for c_idx, h_txt in enumerate(headers):
                    m = re.search(r'\[ExID:(\d+)\]', h_txt)
                    if m:
                        col_exam_map[c_idx] = int(m.group(1))

                stu_by_alloc = {int(s['alloc_id']): s for s in data['students']}
                entries = []
                for r_idx in range(2, ws.max_row + 1):
                    aid = safe_int(ws.cell(row=r_idx, column=1).value, 0)
                    stu = stu_by_alloc.get(aid)
                    if not stu:
                        continue
                    for c_idx, ex_id in col_exam_map.items():
                        cell_spec = stu['cells'].get(str(ex_id))
                        if not cell_spec or not cell_spec.get('applicable') or cell_spec.get('locked'):
                            continue
                        raw_val = ws.cell(row=r_idx, column=c_idx + 1).value
                        if raw_val is None or str(raw_val).strip() in ('', 'N/A'):
                            continue
                        sv = str(raw_val).strip().upper()
                        if sv in ('A', 'ABS', 'ABSENT'):
                            entries.append({'alloc_id': aid, 'emap_id': cell_spec['emap_id'], 'val': '0', 'absent_code': 'A'})
                        elif sv in ('N', 'NA', 'NOT APPEARED'):
                            entries.append({'alloc_id': aid, 'emap_id': cell_spec['emap_id'], 'val': '0', 'absent_code': 'N'})
                        else:
                            entries.append({'alloc_id': aid, 'emap_id': cell_spec['emap_id'], 'val': str(raw_val).strip(), 'absent_code': '0'})

                saved_cnt, errs = SmartDeskModel.save_unified_course_marks(
                    eff_emp, session['user_id'], session_id, course_id, entries,
                    submit_lock=False, is_admin=is_admin_view,
                )
                if errs:
                    flash(f'Excel validation issues ({len(errs)}): ' + ' | '.join(errs[:4]), 'warning')
                flash(f'Excel imported as Draft: {saved_cnt} mark entry cell(s) updated. Review and click "Submit & Lock" when ready.', 'success')
        except Exception as ex:
            flash(f'Error reading Excel file: {ex}', 'danger')

    redir_args = {'course_id': course_id, 'session_id': session_id, 'mode': 'marks'}
    if request.form.get('preview_emp_id'):
        redir_args['preview_emp_id'] = request.form.get('preview_emp_id')
    return redirect(url_for('smart_desk.teacher_course_workspace', **redir_args))


# ----------------------------------------------------------------------
# 5. AUTO-SEPARATED LOCATION-WISE & M.Sc./Ph.D. MARKS SUBMITTED REPORT PDF
# ----------------------------------------------------------------------
def _build_separated_marks_report_pdf(course_data, session_name, instructor_name, filter_college_id=0, filter_degree_id=0):
    """
    Generates the EXACT same official CCS HAU Internal Awards PDF used by single-location
    Marks Entry (`marks_report.py -> build_internal_marks_report_pdf_bytes`), automatically
    separated into individual official reports per (College/Location x Degree — e.g. M.Sc.
    separate from Ph.D.) and stitched cleanly into one PDF via pypdf.PdfWriter.
    """
    course = course_data['course']
    logical_cols = course_data['logical_columns']
    students = course_data['students']

    if filter_college_id:
        students = [s for s in students if int(s['college_id']) == int(filter_college_id)]
    if filter_degree_id:
        students = [s for s in students if int(s['degree_id']) == int(filter_degree_id)]

    # Partition strictly by (College/Location, Degree) so EVERY location & M.Sc./Ph.D. is cleanly separated!
    sections = OrderedDict()
    for s in students:
        skey = (s['college_id'], s['degree_id'])
        if skey not in sections:
            sections[skey] = {
                'college_id': s['college_id'],
                'collegename': s['collegename'],
                'degree_id': s['degree_id'],
                'degreename': s['degreename'],
                'is_pg': s['is_pg'],
                'semesters': OrderedDict(),
                'students': [],
            }
        sections[skey]['students'].append(s)
        if s['semester_roman']:
            sections[skey]['semesters'][s['semester_roman']] = True

    if not sections:
        buf = io.BytesIO()
        pw, ph = portrait(A4)
        c = rl_canvas.Canvas(buf, pagesize=(pw, ph))
        c.setFont('Helvetica-Bold', 12)
        c.drawCentredString(pw / 2.0, ph / 2.0, 'No students found for the selected course / filter.')
        c.save()
        buf.seek(0)
        return buf.getvalue()

    # Resolve course's owning department name (matches live Crystal Report "Name of the Deptt.")
    dept_row = DB.fetch_one("""
        SELECT TOP 1 LTRIM(RTRIM(ISNULL(DPT.description, ''))) AS dept_name
        FROM SMS_Course_Mst C
        LEFT JOIN Department_Mst DPT ON DPT.pk_deptid = C.fk_DeptEmpid
        WHERE C.pk_courseid = ?
    """, [course['pk_courseid']])
    course_dept = (dept_row['dept_name'] if dept_row and dept_row.get('dept_name') else '').strip()

    # Track how many distinct colleges share each degree so campus is disambiguated when needed
    deg_college_counts = {}
    for sec in sections.values():
        deg_college_counts.setdefault(sec['degree_id'], set()).add(sec['college_id'])

    writer = PdfWriter()

    for sec in sections.values():
        sec_students = sec['students']
        is_pg = bool(sec['is_pg'])
        sem_label = ', '.join(sec['semesters'].keys()) or ''

        # Pick only exam columns applicable to this section's degree
        exam_cols_for_report = []
        for lcol in logical_cols:
            ex_key = str(lcol['exam_id'])
            for st in sec_students:
                cd = st['cells'].get(ex_key)
                if cd and cd.get('applicable'):
                    exam_cols_for_report.append({
                        'id': ex_key,
                        'name': lcol['name'],
                        'max_val': cd['max_val'],
                    })
                    break

        total_max = sum(float(col['max_val'] or 0) for col in exam_cols_for_report)
        total_max_val = int(total_max) if float(total_max).is_integer() else total_max
        all_sec_locked = all(s['is_locked'] for s in sec_students) if sec_students else False

        report_students = []
        for st in sec_students:
            st_marks = {}
            for col in exam_cols_for_report:
                cd = st['cells'].get(col['id'], {})
                st_marks[col['id']] = {
                    'absent': bool(cd.get('absent')),
                    'val': cd.get('val', ''),
                }
            report_students.append({
                'originalRollNo': st.get('roll_no') or '',
                'enrollmentno': st.get('enrollmentno') or '',
                'fullname': st.get('fullname') or '',
                'marks': st_marks,
            })

        if course_dept:
            if len(deg_college_counts.get(sec['degree_id'], set())) > 1:
                dept_display = f"{course_dept} ({sec['collegename']})"
            else:
                dept_display = course_dept
        else:
            dept_display = sec['collegename']

        course_info = {
            'session_name': session_name,
            'semester_name': sem_label,
            'degree_name': sec['degreename'],
            'dept_name': dept_display,
            'instructor_name': instructor_name,
            'course_code': course['coursecode'],
            'course_name': course['coursename'],
            'crhr_theory': course['crhr_theory'],
            'crhr_practical': course['crhr_practical'],
            'total_max_marks': total_max_val,
        }

        sec_pdf_bytes = build_internal_marks_report_pdf_bytes(
            course_info, report_students, exam_cols_for_report, all_sec_locked, is_pg_phd=is_pg
        )
        reader = PdfReader(io.BytesIO(sec_pdf_bytes))
        for page in reader.pages:
            writer.add_page(page)

    out_buf = io.BytesIO()
    writer.write(out_buf)
    out_buf.seek(0)
    return out_buf.getvalue()


@smart_desk_bp.route('/teacher/course/<int:course_id>/marks_report.pdf')
def download_separated_marks_report(course_id):
    redir = _require_login()
    if redir:
        return redir
    ctx = _desk_context('teacher')
    profile = ctx['desk_profile']
    if not (profile.get('can_marks_regular') or profile.get('is_admin')):
        return 'Forbidden: Marks Entry page rights required.', 403
    eff_emp = _get_effective_emp(profile)
    session_id = safe_int(request.args.get('session_id'), SmartDeskModel.get_teacher_default_session(eff_emp)['id'])
    col_filter = safe_int(request.args.get('college_id'), 0)
    deg_filter = safe_int(request.args.get('degree_id'), 0)
    is_admin_view = profile['is_admin'] and not request.args.get('preview_emp_id')

    data = SmartDeskModel.get_unified_course_marks_data(eff_emp, session_id, course_id, is_admin=is_admin_view)
    if not data or data.get('error'):
        return (data.get('error') if data else 'Course not found'), 403

    sess_row = DB.fetch_one("SELECT LTRIM(RTRIM(sessionname)) AS name FROM SMS_AcademicSession_Mst WHERE pk_sessionid = ?", [session_id])
    sess_name = sess_row['name'] if sess_row else ''

    emp_row = DB.fetch_one("SELECT LTRIM(RTRIM(empname)) AS name FROM SAL_Employee_Mst WHERE pk_empid = ?", [eff_emp]) if eff_emp else None
    instructor_name = (emp_row['name'] if emp_row else '') or session.get('user_name') or ''

    pdf_bytes = _build_separated_marks_report_pdf(
        data, sess_name, instructor_name,
        filter_college_id=col_filter, filter_degree_id=deg_filter,
    )
    code = data['course']['coursecode']
    suffix = f"_Col{col_filter}_Deg{deg_filter}" if (col_filter or deg_filter) else "_All_Locations_Separated"
    fname = safe_filename(f"Marks_Submitted_{code}{suffix}.pdf", default="Marks_Submitted_Report.pdf", ext=".pdf")
    resp = make_response(pdf_bytes)
    resp.headers['Content-Type'] = 'application/pdf'
    resp.headers['Content-Disposition'] = f'attachment; filename="{fname}"'
    return resp


# ----------------------------------------------------------------------
# 6. HOD: ONE-CLICK MULTI-LOCATION COURSE OFFER
# ----------------------------------------------------------------------
@smart_desk_bp.route('/hod/course_offer', methods=['GET', 'POST'])
def hod_course_offer():
    redir = _require_login()
    if redir:
        return redir
    ctx = _desk_context('hod_offer')
    profile = ctx['desk_profile']
    if not (profile.get('can_quick_offer') or profile.get('is_admin')):
        flash('Access Denied: You do not have "Course Offer (By HOD)" page rights for this location.', 'perm_denied')
        return redirect(url_for('smart_desk.home'))

    eff_emp = _get_effective_emp(profile)
    cur_sess = SmartDeskModel.get_current_session()
    session_id = safe_int(request.values.get('session_id'), cur_sess['id'])
    parity = (request.values.get('parity') or 'ODD').strip().upper()
    if parity not in ('ODD', 'EVEN'):
        parity = 'ODD'
    is_admin_view = profile['is_admin'] and not request.values.get('preview_emp_id')
    dept_filter = safe_str(request.values.get('dept_id'), 30) if is_admin_view else ''
    degree_filter = safe_int(request.values.get('degree_id'), 0)

    if request.method == 'POST':
        if not (profile.get('can_write_quick_offer') or profile.get('is_admin')):
            flash('You have View-Only rights for "Course Offer (By HOD)" at this location.', 'danger')
            return redirect(url_for('smart_desk.hod_course_offer', session_id=session_id, parity=parity))
        selected_targets = request.form.getlist('target_keys')
        if not selected_targets:
            flash('Please select at least one course / location to offer.', 'warning')
        else:
            try:
                cnt_offers, cnt_slots = SmartDeskModel.save_hod_multi_location_offer(
                    session_id, selected_targets, session['user_id'], eff_emp or session['user_id'],
                )
                flash(
                    f'Auto-offered cleanly: {cnt_offers} course offering(s) saved across {cnt_slots} College × Degree location slot(s) in 1 click!',
                    'success',
                )
            except Exception as ex:
                flash(f'Error saving multi-location course offer: {ex}', 'danger')
        r_args = {'session_id': session_id, 'parity': parity}
        if dept_filter:
            r_args['dept_id'] = dept_filter
        if degree_filter:
            r_args['degree_id'] = degree_filter
        if request.form.get('preview_emp_id'):
            r_args['preview_emp_id'] = request.form.get('preview_emp_id')
        return redirect(url_for('smart_desk.hod_course_offer', **r_args))

    if is_admin_view and not dept_filter and not degree_filter:
        courses, dept_ctx = [], {'hr_departments': []}
    else:
        courses, dept_ctx = SmartDeskModel.get_hod_department_courses_with_targets(
            eff_emp, session_id, semester_parity=parity,
            is_admin=is_admin_view,
            dept_id_filter=dept_filter,
            loc_id=str(session.get('selected_loc') or ''),
            user_id=str(session.get('user_id') or ''),
            degree_id_filter=degree_filter,
        )

    # Build clean Degree filter list
    if is_admin_view:
        available_degrees = DB.fetch_all("""
            SELECT DISTINCT D.pk_degreeid AS id, LTRIM(RTRIM(D.degreename)) AS name
            FROM SMS_ExamConfig_Mst EC
            INNER JOIN SMS_Degree_Mst D ON D.pk_degreeid = EC.fk_degreeid
            WHERE EC.fk_sessionid = ? AND D.degreename NOT LIKE '%---%'
            ORDER BY name
        """, [session_id])
    else:
        # Derive degrees from this user's unfiltered scope when a degree filter is active
        deg_src = courses
        if degree_filter:
            deg_src, _ = SmartDeskModel.get_hod_department_courses_with_targets(
                eff_emp, session_id, semester_parity=parity,
                is_admin=False, dept_id_filter='',
                loc_id=str(session.get('selected_loc') or ''),
                user_id=str(session.get('user_id') or ''),
                degree_id_filter=0,
            )
        deg_map = {}
        for c in deg_src:
            for t in c['targets']:
                deg_map[int(t['degree_id'])] = t['degreename']
        available_degrees = [{'id': did, 'name': dname} for did, dname in sorted(deg_map.items(), key=lambda x: x[1])]

    all_depts = []
    if profile['is_admin']:
        all_depts = DB.fetch_all("""
            SELECT pk_deptid AS id, LTRIM(RTRIM(description)) AS name
            FROM Department_Mst
            WHERE NULLIF(LTRIM(RTRIM(ISNULL(description, ''))), '') IS NOT NULL
            ORDER BY description
        """)

    return render_template(
        'smart_desk/hod_course_offer.html',
        **ctx,
        session_id=session_id,
        parity=parity,
        dept_filter=dept_filter,
        degree_filter=degree_filter,
        available_degrees=available_degrees,
        eff_emp=eff_emp,
        courses=courses,
        hod_departments=dept_ctx.get('hr_departments', []),
        all_depts=all_depts,
    )


# ----------------------------------------------------------------------
# 7. HOD: ONE-CLICK MULTI-LOCATION & MULTI-GROUP TEACHER ASSIGNMENT
# ----------------------------------------------------------------------
@smart_desk_bp.route('/hod/teacher_assign', methods=['GET', 'POST'])
def hod_teacher_assign():
    redir = _require_login()
    if redir:
        return redir
    ctx = _desk_context('hod_assign')
    profile = ctx['desk_profile']
    if not (profile.get('can_multi_assign') or profile.get('is_admin')):
        flash('Access Denied: You do not have "Teacher Course Assignment" page rights for this location.', 'perm_denied')
        return redirect(url_for('smart_desk.home'))

    eff_emp = _get_effective_emp(profile)
    cur_sess = SmartDeskModel.get_current_session()
    session_id = safe_int(request.values.get('session_id'), cur_sess['id'])
    course_id = safe_int(request.values.get('course_id'), 0)
    degree_filter = safe_int(request.values.get('degree_id'), 0)
    is_admin_view = profile['is_admin'] and not request.values.get('preview_emp_id')
    loc_id_str = str(session.get('selected_loc') or '')
    user_id_str = str(session.get('user_id') or '')

    if request.method == 'POST':
        action = (request.form.get('action') or '').strip().upper()
        if action == 'ASSIGN':
            if not (profile.get('can_write_multi_assign') or profile.get('is_admin')):
                flash('You have View-Only rights for "Teacher Course Assignment" at this location.', 'danger')
            else:
                teacher_id = safe_str(request.form.get('teacher_id'), 30)
                slot_keys = request.form.getlist('slot_keys')
                is_main = (request.form.get('is_main_teacher') == '1')
                if not teacher_id or not slot_keys:
                    flash('Please choose a teacher and select at least one Location / Group slot.', 'warning')
                else:
                    cnt = SmartDeskModel.assign_teacher_to_slots(
                        session_id, course_id, teacher_id, slot_keys,
                        is_main_teacher=is_main, user_id=session['user_id'],
                    )
                    flash(f'Teacher assigned successfully across {cnt} Location / Group slot(s)!', 'success')
        elif action == 'REMOVE':
            if not (profile.get('can_delete_multi_assign') or profile.get('is_admin')):
                flash('You do not have Delete permission for "Teacher Course Assignment" at this location (live ERP policy).', 'danger')
            else:
                tca_id = safe_int(request.form.get('tcoursealloc_id'), 0)
                if tca_id and SmartDeskModel.remove_teacher_from_slot(tca_id, course_id):
                    flash('Teacher removed from that Location / Group slot.', 'info')
        elif action == 'CREATE_GROUPS':
            if not (profile.get('can_batch_split') or profile.get('is_admin')):
                flash('Batch creation requires "Class - Batch Master" page rights (live ERP policy).', 'danger')
            else:
                col_id = safe_int(request.form.get('grp_college_id'), 0)
                deg_id = safe_int(request.form.get('grp_degree_id'), 0)
                sem_id = safe_int(request.form.get('grp_semester_id'), 0)
                tp = (request.form.get('grp_tp') or 'T').strip().upper()[:1]
                num_g = safe_int(request.form.get('num_groups'), 2, 1, 12)
                ok, msg = SmartDeskModel.create_groups_for_slot(session_id, col_id, deg_id, sem_id, tp, num_g)
                flash(msg, 'success' if ok else 'danger')

        r_args = {'session_id': session_id, 'course_id': course_id}
        if degree_filter:
            r_args['degree_id'] = degree_filter
        if request.form.get('preview_emp_id'):
            r_args['preview_emp_id'] = request.form.get('preview_emp_id')
        return redirect(url_for('smart_desk.hod_teacher_assign', **r_args))

    offered_courses = SmartDeskModel.get_hod_offered_courses_list(
        eff_emp, session_id, is_admin=is_admin_view,
        loc_id=loc_id_str, user_id=user_id_str, degree_id_filter=degree_filter,
    )
    if course_id and not any(int(c['course_id']) == course_id for c in offered_courses):
        course_id = 0
    if not course_id and offered_courses:
        course_id = offered_courses[0]['course_id']

    allowed_cols = None
    if not is_admin_view and eff_emp:
        from app.models.academics import AcademicsModel
        d_ctx = AcademicsModel.get_hod_department_context(eff_emp)
        is_ug_d, _extra, ug_cols = SmartDeskModel._resolve_dean_ug_scope(
            eff_emp, d_ctx, loc_id=loc_id_str, user_id=user_id_str,
        )
        if is_ug_d and ug_cols:
            allowed_cols = ug_cols

    selected_course, slots = (
        SmartDeskModel.get_course_location_group_slots(
            session_id, course_id, allowed_college_ids=allowed_cols, degree_id_filter=degree_filter,
        )
        if course_id else (None, [])
    )
    teachers = SmartDeskModel.get_department_teachers(eff_emp, is_admin=is_admin_view)

    # Available degrees among offered courses in this session for quick filtering
    deg_where = ["MST.fk_dgacasessionid = ?", "ISNULL(DTL.courseActive, 0) = 1"]
    deg_params = [session_id]
    if allowed_cols:
        ph_c = ','.join(['?'] * len(allowed_cols))
        deg_where.append(f"(ISNULL(D.fk_degreetypeid, 0) <> 3 OR MST.fk_collegeid IN ({ph_c}))")
        deg_params.extend(allowed_cols)
    available_degrees = DB.fetch_all(f"""
        SELECT DISTINCT D.pk_degreeid AS id, LTRIM(RTRIM(D.degreename)) AS name
        FROM SMS_CourseAllocationSemesterwiseByHOD MST
        INNER JOIN SMS_CourseAllocationSemesterwiseByHOD_Dtl DTL ON DTL.fk_courseallocid = MST.Pk_courseallocid
        INNER JOIN SMS_Degree_Mst D ON D.pk_degreeid = MST.degreeid
        WHERE {' AND '.join(deg_where)} AND D.degreename NOT LIKE '%---%'
        ORDER BY name
    """, deg_params)

    return render_template(
        'smart_desk/hod_teacher_assign.html',
        **ctx,
        session_id=session_id,
        course_id=course_id,
        degree_filter=degree_filter,
        available_degrees=available_degrees,
        eff_emp=eff_emp,
        offered_courses=offered_courses,
        selected_course=selected_course,
        slots=slots,
        teachers=teachers,
    )


# ----------------------------------------------------------------------
# 8. QUICK APPROVALS HUB (HOD / DEAN / TEACHER)
# ----------------------------------------------------------------------
@smart_desk_bp.route('/approvals')
def approvals_hub():
    redir = _require_login()
    if redir:
        return redir
    ctx = _desk_context('approvals')
    profile = ctx['desk_profile']
    if not (profile.get('can_approvals_hub') or profile.get('is_admin')):
        flash('Access Denied: You do not have Approval Hub page rights for this location.', 'perm_denied')
        return redirect(url_for('smart_desk.home'))
    return render_template('smart_desk/approvals_hub.html', **ctx)


# Register extended Smart Academic Desk routes (Inline Approvals, Special Marks, Batch Marks Approval,
# Department Progress Cockpit, PG Advisory/PPW Queue, and Clone Previous Session Offers & Assignments)
from app.blueprints import smart_desk_ext  # noqa: E402, F401
