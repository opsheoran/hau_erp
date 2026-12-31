"""
Smart Academic Desk Extension Routes (Zero DB Schema Changes, 100% Old-System Parity).

Registers directly onto `smart_desk_bp`:
  - /smart_desk/teacher/approvals                       -> Inline Teacher Approvals (Reg + Add/With + I-Grade)
  - /smart_desk/teacher/course/<id>/save_special_marks  -> Save / Submit / Unlock Special Marks (I-Grade, Supple, Reval, Revised, NCC/NSS)
  - /smart_desk/marks_approval                          -> 1-Click Batch Marks Approval (HOD / Dean PGS / COE / Registrar)
  - /smart_desk/api/marks_preview                       -> JSON Student Marks Preview Sheet for Batch Approval Modal
  - /smart_desk/marks_approval/pdf                      -> Official Crystal-matched Marks PDF for Approval Queue
  - /smart_desk/hod/cockpit                             -> HOD / Dean Department Progress Cockpit
  - /smart_desk/hod/cockpit.xlsx                        -> Excel Export of Department Progress Cockpit
  - /smart_desk/pg_advisory                             -> Major Advisor & PG Advisory / PPW / I-Grade / Reg Smart Queue
  - /smart_desk/hod/clone_session                       -> 1-Click Clone Previous Session Course Offers & Teacher Assignments
"""
import io
import json
from datetime import datetime

import openpyxl
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from flask import (
    flash,
    jsonify,
    make_response,
    redirect,
    render_template,
    request,
    session,
    url_for,
)

from app.blueprints.examination.marks_report import build_internal_marks_report_pdf_bytes
from app.blueprints.smart_desk import (
    _desk_context,
    _get_effective_emp,
    _require_login,
    smart_desk_bp,
)
from app.db import DB
from app.models.academics import AddWithModel, AdvisoryModel, IGradeModel
from app.models.approvals import PendingApprovalsModel
from app.models.smart_desk import SmartDeskModel
from app.models.smart_desk_ext import SmartDeskExtModel
from app.security import safe_excel_cell, safe_filename, safe_int, safe_str


def _invalidate_approvals():
    try:
        PendingApprovalsModel.invalidate_user_cache(session.get('user_id'))
    except Exception:
        pass


# ======================================================================
# 1. INLINE TEACHER APPROVALS (COURSE REG + ADD/WITHDRAWAL + I-GRADE)
# ======================================================================
@smart_desk_bp.route('/teacher/approvals', methods=['GET', 'POST'])
def teacher_approvals():
    redir = _require_login()
    if redir:
        return redir
    ctx = _desk_context('teacher_approvals')
    profile = ctx['desk_profile']
    if not (profile.get('can_teacher_approvals') or profile.get('is_admin')):
        flash('You do not have Teacher Approval page rights for this location.', 'warning')
        return redirect(url_for('smart_desk.home'))

    eff_emp = _get_effective_emp(profile)
    def_sess = SmartDeskModel.get_teacher_default_session(eff_emp)
    session_id = safe_int(request.values.get('session_id'), def_sess['id'])
    course_id = safe_int(request.values.get('course_id'), 0)

    avail_subtabs = []
    if profile.get('is_admin') or profile.get('can_teacher_appr_reg'):
        avail_subtabs.append('reg')
    if profile.get('is_admin') or profile.get('can_teacher_appr_addwith'):
        avail_subtabs.append('addwith')
    if profile.get('is_admin') or profile.get('can_teacher_appr_igrade'):
        avail_subtabs.append('igrade')
    if not avail_subtabs:
        flash('You do not have Teacher Approval page rights for this location.', 'warning')
        return redirect(url_for('smart_desk.home'))

    subtab = (request.values.get('subtab') or avail_subtabs[0]).strip().lower()
    if subtab not in avail_subtabs:
        subtab = avail_subtabs[0]
    status_filter = (request.values.get('status') or 'pending').strip().lower()
    if status_filter not in ('pending', 'approved', 'all'):
        status_filter = 'pending'

    _ta_write_map = {
        'reg': bool(profile.get('is_admin') or profile.get('can_write_teacher_appr_reg')),
        'addwith': bool(profile.get('is_admin') or profile.get('can_write_teacher_appr_addwith')),
        'igrade': bool(profile.get('is_admin') or profile.get('can_write_teacher_appr_igrade')),
    }

    if request.method == 'POST':
        kind = (request.form.get('kind') or subtab).strip().lower()
        action = (request.form.get('action') or 'APPROVE').strip().upper()
        uid = session['user_id']

        if kind not in avail_subtabs or not _ta_write_map.get(kind):
            flash('You do not have Add/Update permission for this Teacher Approval tab at this location.', 'danger')
            return redirect(url_for('smart_desk.teacher_approvals', session_id=session_id, subtab=subtab, status=status_filter))

        if kind == 'reg':
            single_id = request.form.get('single_alloc_id', '').strip()
            alloc_ids = [single_id] if single_id else request.form.getlist('alloc_ids')
            remarks_map = {aid: request.form.get(f'rem_{aid}', '') for aid in alloc_ids}
            approve_flag = (action == 'APPROVE')
            cnt = SmartDeskExtModel.save_teacher_course_reg_approvals(
                alloc_ids, approve_flag, remarks_map, eff_emp, uid, is_admin=profile['is_admin'],
            )
            if cnt > 0:
                _invalidate_approvals()
                flash(
                    f'Course Registration {"approved" if approve_flag else "held/unapproved"} cleanly for {cnt} student-course record(s) (synced to classic system).',
                    'success',
                )
            else:
                flash('Please select at least one student record.', 'warning')

        elif kind == 'addwith':
            single_pk = request.form.get('single_pk', '').strip()
            pk_list = [single_pk] if single_pk else request.form.getlist('pk_ids')
            st = 'A' if action == 'APPROVE' else 'R'
            bulk_rem = safe_str(request.form.get('bulk_remarks'), 200)
            ok_cnt, last_msg, last_cat = 0, 'Please select at least one request.', 'warning'
            for pk in pk_list:
                rem = safe_str(request.form.get(f'rem_{pk}') or bulk_rem, 200)
                ok, cat, msg = AddWithModel.approve_by_teacher(pk, st, rem, uid)
                last_msg, last_cat = msg, cat
                if ok:
                    ok_cnt += 1
            if ok_cnt > 0:
                _invalidate_approvals()
                verb = 'approved' if st == 'A' else 'rejected'
                flash(f'{ok_cnt} Addition/Withdrawal request(s) {verb} cleanly (now routed to Major Advisor & visible in classic screen).', 'success')
            else:
                flash(last_msg, last_cat)

        elif kind == 'igrade':
            single_pk = request.form.get('single_pk', '').strip()
            pk_list = [single_pk] if single_pk else request.form.getlist('pk_ids')
            st = 'A' if action == 'APPROVE' else 'R'
            bulk_rem = safe_str(request.form.get('bulk_remarks'), 200)
            ok_cnt, last_msg, last_cat = 0, 'Please select at least one I-Grade request.', 'warning'
            for pk in pk_list:
                rem = safe_str(request.form.get(f'rem_{pk}') or bulk_rem, 200)
                ok, cat, msg = IGradeModel.approve_by_teacher(pk, st, rem, uid)
                last_msg, last_cat = msg, cat
                if ok:
                    ok_cnt += 1
            if ok_cnt > 0:
                _invalidate_approvals()
                verb = 'approved' if st == 'A' else 'rejected'
                flash(f'{ok_cnt} I-Grade request(s) {verb} cleanly (now routed to Dean PGS & visible in classic screen).', 'success')
            else:
                flash(last_msg, last_cat)

        r_args = {'session_id': session_id, 'subtab': kind, 'status': status_filter}
        if course_id:
            r_args['course_id'] = course_id
        if request.form.get('preview_emp_id'):
            r_args['preview_emp_id'] = request.form.get('preview_emp_id')
        return redirect(url_for('smart_desk.teacher_approvals', **r_args))

    reg_rows = SmartDeskExtModel.get_teacher_course_reg_approvals(
        eff_emp, session_id, course_id=course_id, status_filter=status_filter,
    )
    reg_pending_cnt = len(reg_rows) if status_filter == 'pending' else len(
        SmartDeskExtModel.get_teacher_course_reg_approvals(eff_emp, session_id, course_id=course_id, status_filter='pending')
    )
    aw_ig = SmartDeskExtModel.get_teacher_addwith_and_igrade(
        eff_emp, session_id, user_id=session['user_id'], course_id=course_id,
    )

    # Assigned courses list for course filter dropdown
    my_courses = SmartDeskModel.get_teacher_courses_summary(eff_emp, session_id) if eff_emp else []

    return render_template(
        'smart_desk/teacher_approvals.html',
        **ctx,
        session_id=session_id,
        course_id=course_id,
        eff_emp=eff_emp,
        avail_subtabs=avail_subtabs,
        can_write_subtab=_ta_write_map.get(subtab, False),
        subtab=subtab,
        status_filter=status_filter,
        reg_rows=reg_rows,
        reg_pending_cnt=reg_pending_cnt,
        aw_pending=aw_ig['aw_pending'],
        aw_processed=aw_ig['aw_processed'],
        ig_pending=aw_ig['ig_pending'],
        ig_processed=aw_ig['ig_processed'],
        my_courses=my_courses,
    )


# ======================================================================
# 2. SPECIAL MARKS ENTRY POST HANDLER (I-GRADE, SUPPLE, REVAL, REVISED, NCC/NSS)
# ======================================================================
@smart_desk_bp.route('/teacher/course/<int:course_id>/save_special_marks', methods=['POST'])
def save_special_marks(course_id):
    redir = _require_login()
    if redir:
        return redir
    ctx = _desk_context('teacher')
    profile = ctx['desk_profile']
    eff_emp = _get_effective_emp(profile)
    session_id = safe_int(request.form.get('session_id'), 0)
    stype = (request.form.get('stype') or 'igrade').strip().lower()
    action = (request.form.get('action') or 'SAVE').strip().upper()
    show_all = request.form.get('show_all') == '1'
    is_admin_view = profile['is_admin'] and not request.form.get('preview_emp_id')

    _sp_write_flag = {
        'igrade': 'can_write_special_igrade',
        'supplementary': 'can_write_special_supp',
        'reval': 'can_write_special_reval',
        'revised': 'can_write_special_revised',
        'ncc_nss': 'can_write_special_ncc',
    }.get(stype, '')
    if not (profile.get('is_admin') or (_sp_write_flag and profile.get(_sp_write_flag))):
        flash('You do not have Add/Update page rights for this Special Marks category at this location.', 'danger')
        return redirect(url_for('smart_desk.teacher_course_workspace', course_id=course_id, session_id=session_id, mode='special', stype=stype))

    try:
        if action == 'UNLOCK':
            alloc_ids = json.loads(request.form.get('alloc_ids_json') or '[]')
            cnt, msg = SmartDeskExtModel.unlock_special_marks(
                eff_emp, session['user_id'], session_id, course_id, stype, alloc_ids, is_admin=is_admin_view,
            )
            flash(msg, 'success' if cnt > 0 else 'warning')
        else:
            entries = json.loads(request.form.get('entries_json') or '[]')
            is_submit = (action == 'SUBMIT')
            saved_cnt, errs = SmartDeskExtModel.save_special_marks(
                eff_emp, session['user_id'], session_id, course_id, stype, entries,
                submit_lock=is_submit, is_admin=is_admin_view,
            )
            if errs:
                flash(f"Validation warnings ({len(errs)}): " + ' | '.join(errs[:4]), 'warning')
            if saved_cnt > 0:
                _invalidate_approvals()
                lbl = {'igrade': 'I-Grade', 'supplementary': 'Supplementary', 'reval': 'Re-Evaluation', 'revised': 'Revised', 'ncc_nss': 'NCC/NSS Grading'}.get(stype, stype)
                flash(
                    f'{lbl} {"submitted & locked" if is_submit else "saved as draft"} cleanly ({saved_cnt} record(s)) — visible immediately in classic Examination screens.',
                    'success',
                )
            elif not errs:
                flash('No unlocked records were modified.', 'info')
    except Exception:
        flash('Unable to save special marks right now. Please verify all inputs and try again.', 'danger')

    r_args = {'course_id': course_id, 'session_id': session_id, 'mode': 'special', 'stype': stype}
    if show_all:
        r_args['show_all'] = '1'
    if request.form.get('preview_emp_id'):
        r_args['preview_emp_id'] = request.form.get('preview_emp_id')
    return redirect(url_for('smart_desk.teacher_course_workspace', **r_args))


# ======================================================================
# 3. 1-CLICK BATCH MARKS APPROVAL (HOD / DEAN PGS / COE / REGISTRAR)
# ======================================================================
def _allowed_marks_stages(profile):
    stages = []
    if profile.get('is_admin') or profile.get('can_marks_hod'):
        stages.append(('hod', 'HOD Approval'))
    if profile.get('is_admin') or profile.get('can_marks_dean_pgs'):
        stages.append(('dean_pgs', 'Dean PGS Approval'))
    if profile.get('is_admin') or profile.get('can_marks_coe'):
        stages.append(('coe', 'COE Approval'))
    if profile.get('is_admin') or profile.get('can_marks_registrar'):
        stages.append(('registrar', 'Registrar Approval'))
    return stages


@smart_desk_bp.route('/marks_approval', methods=['GET', 'POST'])
def batch_marks_approval():
    redir = _require_login()
    if redir:
        return redir
    ctx = _desk_context('marks_approval')
    profile = ctx['desk_profile']
    allowed_stages = _allowed_marks_stages(profile)
    if not allowed_stages:
        flash('Batch Marks Approval is available to HOD, Dean PGS, COE, or Registrar.', 'warning')
        return redirect(url_for('smart_desk.home'))

    allowed_keys = [k for k, _ in allowed_stages]
    stage = (request.values.get('stage') or allowed_keys[0]).strip().lower()
    if stage not in allowed_keys:
        stage = allowed_keys[0]

    cur_sess = SmartDeskModel.get_current_session()
    session_id = safe_int(request.values.get('session_id'), cur_sess['id'])
    exam_category = (request.values.get('exam_category') or '1').strip()
    status_filter = (request.values.get('status') or 'pending').strip().lower()
    if status_filter not in ('pending', 'approved', 'all'):
        status_filter = 'pending'
    college_id = safe_int(request.values.get('college_id'), 0)
    eff_emp = _get_effective_emp(profile)
    is_admin_view = profile['is_admin'] and not request.values.get('preview_emp_id')

    can_write_stage = bool(profile.get('is_admin') or profile.get(f'can_write_marks_{stage}', False))

    if request.method == 'POST':
        if not can_write_stage:
            flash('You have View-Only rights for this Marks Approval stage at this location.', 'danger')
            return redirect(url_for('smart_desk.batch_marks_approval', stage=stage, session_id=session_id, exam_category=exam_category, status=status_filter))
        action = (request.form.get('action') or 'APPROVE').strip().upper()
        single_slot = (request.form.get('single_slot') or '').strip()
        slot_keys = [single_slot] if single_slot else request.form.getlist('slot_keys')
        if not slot_keys:
            flash('Please select at least one course to process.', 'warning')
        else:
            cnt, msg = SmartDeskExtModel.batch_approve_or_unlock_marks(
                stage, action, session_id, slot_keys,
                exam_category=exam_category, emp_id=eff_emp,
                user_id=session['user_id'], is_admin=is_admin_view,
            )
            if cnt > 0:
                _invalidate_approvals()
            flash(msg, 'success' if cnt > 0 else 'warning')

        r_args = {
            'stage': stage, 'session_id': session_id, 'exam_category': exam_category,
            'status': status_filter, 'college_id': college_id or '',
        }
        return redirect(url_for('smart_desk.batch_marks_approval', **{k: v for k, v in r_args.items() if v != ''}))

    rows, err = SmartDeskExtModel.get_batch_marks_approval_queue(
        stage, session_id, emp_id=eff_emp, exam_category=exam_category,
        status_filter=status_filter, college_id=college_id, is_admin=is_admin_view,
    )
    if err:
        flash(err, 'warning')

    colleges = DB.fetch_all("SELECT pk_collegeid AS id, LTRIM(RTRIM(collegename)) AS name FROM SMS_College_Mst ORDER BY collegename")
    return render_template(
        'smart_desk/batch_marks_approval.html',
        **ctx,
        allowed_stages=allowed_stages,
        stage=stage,
        can_write_stage=can_write_stage,
        session_id=session_id,
        exam_category=exam_category,
        status_filter=status_filter,
        college_id=college_id,
        colleges=colleges,
        rows=rows,
    )


@smart_desk_bp.route('/api/marks_preview')
def api_marks_preview():
    if 'user_id' not in session:
        return jsonify({'error': 'Unauthorized'}), 401
    ctx = _desk_context('marks_approval')
    profile = ctx['desk_profile']
    if not _allowed_marks_stages(profile):
        return jsonify({'error': 'Forbidden'}), 403
    eff_emp = _get_effective_emp(profile)
    is_admin_view = profile['is_admin'] and not request.args.get('preview_emp_id')

    data = SmartDeskExtModel.get_course_marks_preview_sheet(
        session_id=safe_int(request.args.get('session_id'), 0),
        college_id=safe_int(request.args.get('college_id'), 0),
        degree_id=safe_int(request.args.get('degree_id'), 0),
        semester_id=safe_int(request.args.get('semester_id'), 0),
        year_id=safe_int(request.args.get('year_id'), 0),
        course_id=safe_int(request.args.get('course_id'), 0),
        exam_config_id=safe_str(request.args.get('exam_config_id'), 20),
        exam_category=safe_str(request.args.get('exam_category'), 5) or '1',
        stage=safe_str(request.args.get('stage'), 20) or 'hod',
        emp_id=eff_emp,
        is_admin=is_admin_view,
    )
    return jsonify(data)


@smart_desk_bp.route('/marks_approval/pdf')
def marks_approval_pdf():
    redir = _require_login()
    if redir:
        return redir
    ctx = _desk_context('marks_approval')
    profile = ctx['desk_profile']
    if not (_allowed_marks_stages(profile) or profile['is_dean']):
        return 'Forbidden', 403
    eff_emp = _get_effective_emp(profile)
    is_admin_view = profile['is_admin'] and not request.args.get('preview_emp_id')

    session_id = safe_int(request.args.get('session_id'), 0)
    college_id = safe_int(request.args.get('college_id'), 0)
    degree_id = safe_int(request.args.get('degree_id'), 0)
    semester_id = safe_int(request.args.get('semester_id'), 0)
    year_id = safe_int(request.args.get('year_id'), 0)
    course_id = safe_int(request.args.get('course_id'), 0)
    exam_config_id = safe_str(request.args.get('exam_config_id'), 20)
    stage = safe_str(request.args.get('stage'), 20) or 'hod'
    exam_category = safe_str(request.args.get('exam_category'), 5) or '1'

    sheet = SmartDeskExtModel.get_course_marks_preview_sheet(
        session_id, college_id, degree_id, semester_id, year_id, course_id,
        exam_config_id=exam_config_id, exam_category=exam_category,
        stage=stage, emp_id=eff_emp, is_admin=is_admin_view,
    )
    if sheet.get('error'):
        return sheet['error'], 403

    meta = sheet['meta']
    cols = sheet['columns']
    total_max = sum(float(c['max_val'] or 0) for c in cols)
    total_max_val = int(total_max) if float(total_max).is_integer() else total_max

    t_row = DB.fetch_one("""
        SELECT TOP 1 LTRIM(RTRIM(E.empname)) AS empname
        FROM SMS_TCourseAlloc_Mst TM
        INNER JOIN SMS_TCourseAlloc_Dtl TD ON TD.fk_tcourseallocid = TM.pk_tcourseallocid
        INNER JOIN SAL_Employee_Mst E ON E.pk_empid = TM.fk_employeeid
        WHERE TM.fk_sessionid = ? AND TM.fk_collegeid = ? AND TM.fk_degreeid = ? AND TD.fk_courseid = ?
          AND ISNULL(TD.Isactive, 1) = 1
        ORDER BY ISNULL(TD.IsMainTeacher, 0) DESC
    """, [session_id, college_id, degree_id, course_id])

    rep_students = [
        {
            'originalRollNo': s.get('roll_no') or '',
            'enrollmentno': s.get('enrollmentno') or '',
            'fullname': s.get('fullname') or '',
            'marks': s.get('marks') or {},
        }
        for s in sheet['students']
    ]
    course_info = {
        'session_name': meta.get('sessionname') or '',
        'semester_name': meta.get('semester_roman') or '',
        'degree_name': meta.get('degreename') or '',
        'dept_name': meta.get('dept_name') or meta.get('collegename') or '',
        'instructor_name': (t_row['empname'] if t_row else '') or '',
        'course_code': meta.get('coursecode') or '',
        'course_name': meta.get('coursename') or '',
        'crhr_theory': meta.get('crhr_theory') or 0,
        'crhr_practical': meta.get('crhr_practical') or 0,
        'total_max_marks': total_max_val,
    }
    is_pg = int(meta.get('degreetype_id') or 0) != 3
    pdf_bytes = build_internal_marks_report_pdf_bytes(course_info, rep_students, cols, True, is_pg_phd=is_pg)
    fname = safe_filename(f"Awards_{meta.get('coursecode', 'Course')}.pdf", default="Awards.pdf", ext=".pdf")
    resp = make_response(pdf_bytes)
    resp.headers['Content-Type'] = 'application/pdf'
    resp.headers['Content-Disposition'] = f'inline; filename="{fname}"'
    return resp


# ======================================================================
# 4. HOD / DEAN DEPARTMENT PROGRESS COCKPIT (SR. 7)
# ======================================================================
@smart_desk_bp.route('/hod/cockpit')
def hod_cockpit():
    redir = _require_login()
    if redir:
        return redir
    ctx = _desk_context('hod_cockpit')
    profile = ctx['desk_profile']
    if not (profile.get('can_hod_cockpit') or profile.get('is_admin')):
        flash('You do not have Department Progress Cockpit page rights for this location.', 'warning')
        return redirect(url_for('smart_desk.home'))

    cur_sess = SmartDeskModel.get_current_session()
    session_id = safe_int(request.args.get('session_id'), cur_sess['id'])
    parity = (request.args.get('parity') or 'ALL').strip().upper()
    if parity not in ('ALL', 'ODD', 'EVEN'):
        parity = 'ALL'
    dept_filter = safe_str(request.args.get('dept_id'), 30) if profile['is_admin'] else ''
    college_filter = safe_int(request.args.get('college_id'), 0)
    eff_emp = _get_effective_emp(profile)
    is_admin_view = profile['is_admin'] and not request.args.get('preview_emp_id')

    rows, kpis = SmartDeskExtModel.get_department_progress_cockpit(
        session_id, parity=parity, emp_id=eff_emp,
        loc_id=str(session.get('selected_loc') or ''),
        dept_filter=dept_filter, college_filter=college_filter,
        is_hod=profile['is_hod'], is_dean=profile['is_dean'], is_admin=is_admin_view,
    )

    colleges = DB.fetch_all("SELECT pk_collegeid AS id, LTRIM(RTRIM(collegename)) AS name FROM SMS_College_Mst ORDER BY collegename")
    all_depts = []
    if profile['is_admin']:
        all_depts = DB.fetch_all("SELECT pk_deptid AS id, LTRIM(RTRIM(description)) AS name FROM Department_Mst WHERE NULLIF(LTRIM(RTRIM(ISNULL(description, ''))), '') IS NOT NULL ORDER BY description")

    return render_template(
        'smart_desk/hod_cockpit.html',
        **ctx,
        session_id=session_id,
        parity=parity,
        dept_filter=dept_filter,
        college_filter=college_filter,
        colleges=colleges,
        all_depts=all_depts,
        rows=rows,
        kpis=kpis,
    )


@smart_desk_bp.route('/hod/cockpit.xlsx')
def hod_cockpit_excel():
    redir = _require_login()
    if redir:
        return redir
    ctx = _desk_context('hod_cockpit')
    profile = ctx['desk_profile']
    if not (profile.get('can_hod_cockpit') or profile.get('is_admin')):
        return 'Forbidden', 403

    cur_sess = SmartDeskModel.get_current_session()
    session_id = safe_int(request.args.get('session_id'), cur_sess['id'])
    parity = (request.args.get('parity') or 'ALL').strip().upper()
    dept_filter = safe_str(request.args.get('dept_id'), 30) if profile['is_admin'] else ''
    college_filter = safe_int(request.args.get('college_id'), 0)
    eff_emp = _get_effective_emp(profile)
    is_admin_view = profile['is_admin'] and not request.args.get('preview_emp_id')

    rows, _kpis = SmartDeskExtModel.get_department_progress_cockpit(
        session_id, parity=parity, emp_id=eff_emp,
        loc_id=str(session.get('selected_loc') or ''),
        dept_filter=dept_filter, college_filter=college_filter,
        is_hod=profile['is_hod'], is_dean=profile['is_dean'], is_admin=is_admin_view,
    )

    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = 'Progress Cockpit'
    hdr_fill = PatternFill(start_color='2D5A27', end_color='2D5A27', fill_type='solid')
    hdr_font = Font(bold=True, color='FFFFFF', size=10)
    thin = Side(border_style='thin', color='BFBFBF')
    bdr = Border(left=thin, right=thin, top=thin, bottom=thin)

    headers = [
        'S.No.', 'Course Code', 'Course Name', 'Credits', 'College / Location',
        'Degree', 'Sem', 'Assigned Teacher(s)', 'Students', 'Att. Lectures',
        'Marks Entered', 'Teacher Locked', 'HOD Approved', 'Dean PGS Approved',
        'COE/Reg Approved', 'Overall Stage',
    ]
    ws.append(headers)
    for ci in range(1, len(headers) + 1):
        c = ws.cell(row=1, column=ci)
        c.fill = hdr_fill
        c.font = hdr_font
        c.alignment = Alignment(horizontal='center', vertical='center', wrap_text=True)
        c.border = bdr
    ws.row_dimensions[1].height = 26

    for idx, r in enumerate(rows, 1):
        ws.append([
            idx,
            safe_excel_cell(r['coursecode']),
            safe_excel_cell(r['coursename']),
            f"{r['crhr_theory']}+{r['crhr_practical']}",
            safe_excel_cell(r['collegename']),
            safe_excel_cell(r['degreename']),
            safe_excel_cell(r['semester_roman']),
            safe_excel_cell(r['teachers'] or 'Unassigned'),
            int(r['student_count'] or 0),
            int(r['att_lectures'] or 0),
            int(r['marks_entered'] or 0),
            int(r['marks_locked'] or 0),
            int(r['marks_hod'] or 0),
            int(r['marks_dpgs'] or 0),
            int(r['marks_coe'] or 0),
            safe_excel_cell(r['stage_label']),
        ])
        for ci in range(1, len(headers) + 1):
            ws.cell(row=idx + 1, column=ci).border = bdr

    for col_let, w in zip('ABCDEFGHIJKLMNOP', [6, 14, 30, 8, 28, 20, 7, 26, 9, 12, 13, 13, 12, 15, 14, 22]):
        ws.column_dimensions[col_let].width = w

    buf = io.BytesIO()
    wb.save(buf)
    buf.seek(0)
    fname = safe_filename(f"Department_Progress_Cockpit_S{session_id}.xlsx", default="Progress_Cockpit.xlsx", ext=".xlsx")
    resp = make_response(buf.getvalue())
    resp.headers['Content-Type'] = 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet'
    resp.headers['Content-Disposition'] = f'attachment; filename="{fname}"'
    return resp


# ======================================================================
# 5. MAJOR ADVISOR & PG ADVISORY / PPW / REGISTRATION SMART QUEUE (SR. 8)
# ======================================================================
@smart_desk_bp.route('/pg_advisory', methods=['GET', 'POST'])
def pg_advisory_queue():
    redir = _require_login()
    if redir:
        return redir
    ctx = _desk_context('pg_advisory')
    profile = ctx['desk_profile']
    if not profile.get('can_pg_advisory'):
        flash('PG Advisory & Course Plan Smart Queue is available to Advisors, HODs, College Deans, and Dean PGS.', 'warning')
        return redirect(url_for('smart_desk.home'))

    cur_sess = SmartDeskModel.get_current_session()
    session_id = safe_int(request.values.get('session_id'), cur_sess['id'])
    eff_emp = _get_effective_emp(profile)
    loc_id = str(session.get('selected_loc') or '')
    is_admin_view = profile['is_admin'] and not request.values.get('preview_emp_id')

    # Determine available sub-tabs STRICTLY from exact Mod 55 UM_UserPageRights
    adv_levels = []
    if profile['is_admin'] or profile.get('can_adv_hod'):
        adv_levels.append(('HOD', 'HOD Level'))
    if profile['is_admin'] or profile.get('can_adv_dean'):
        adv_levels.append(('DEAN', 'College Dean Level'))
    if profile['is_admin'] or profile.get('can_adv_pgs'):
        adv_levels.append(('PGS', 'Dean PGS Level'))

    reg_stages = []
    if profile['is_admin'] or profile.get('can_reg_advisor'):
        reg_stages.append(('advisor', 'Major / UG Advisor'))
    if profile['is_admin'] or profile.get('can_reg_dean'):
        reg_stages.append(('dean', 'College Dean'))
    if profile['is_admin'] or profile.get('can_reg_pgs'):
        reg_stages.append(('dean_pgs', 'Dean PGS'))

    avail_tabs = []
    if adv_levels:
        avail_tabs.append(('advisory', 'Advisory Committee'))
    if profile['is_admin'] or profile.get('can_ppw_pgs'):
        avail_tabs.append(('ppw', 'Course Plan (PPW)'))
    if profile['is_admin'] or profile.get('can_aw_advisor'):
        avail_tabs.append(('addwith', 'Add/Withdrawal (Advisor)'))
    if profile['is_admin'] or profile.get('can_ig_pgs'):
        avail_tabs.append(('igrade_pgs', 'I-Grade (Dean PGS)'))
    if reg_stages:
        avail_tabs.append(('reg', 'Course Reg Clearance'))

    if not avail_tabs:
        flash('You do not have PG Advisory, Course Plan, or Registration Clearance page rights at this location.', 'warning')
        return redirect(url_for('smart_desk.home'))

    tab_keys = [k for k, _ in avail_tabs]
    subtab = (request.values.get('subtab') or tab_keys[0]).strip().lower()
    if subtab not in tab_keys:
        subtab = tab_keys[0]

    adv_level_keys = [k for k, _ in adv_levels] or ['HOD']
    adv_level = (request.values.get('adv_level') or adv_level_keys[0]).strip().upper()
    if adv_level not in adv_level_keys:
        adv_level = adv_level_keys[0]

    reg_stage_keys = [k for k, _ in reg_stages] or ['advisor']
    reg_stage = (request.values.get('reg_stage') or reg_stage_keys[0]).strip().lower()
    if reg_stage not in reg_stage_keys:
        reg_stage = reg_stage_keys[0]

    status_filter = (request.values.get('status') or 'pending').strip().lower()
    if status_filter not in ('pending', 'approved'):
        status_filter = 'pending'

    def _can_write_pg(kind_val, adv_lvl=adv_level, r_stg=reg_stage):
        if profile.get('is_admin'):
            return True
        if kind_val == 'advisory':
            return bool(profile.get({'HOD': 'can_write_adv_hod', 'DEAN': 'can_write_adv_dean', 'PGS': 'can_write_adv_pgs'}.get(adv_lvl, ''), False))
        if kind_val == 'ppw':
            return bool(profile.get('can_write_ppw_pgs'))
        if kind_val == 'addwith':
            return bool(profile.get('can_write_aw_advisor'))
        if kind_val == 'igrade_pgs':
            return bool(profile.get('can_write_ig_pgs'))
        if kind_val == 'reg':
            return bool(profile.get({'advisor': 'can_write_reg_advisor', 'dean': 'can_write_reg_dean', 'dean_pgs': 'can_write_reg_pgs'}.get(r_stg, ''), False))
        return False

    can_write_pg_action = _can_write_pg(subtab)

    if request.method == 'POST':
        kind = (request.form.get('kind') or subtab).strip().lower()
        post_adv_lvl = (request.form.get('adv_level') or adv_level).strip().upper()
        post_reg_stg = (request.form.get('reg_stage') or reg_stage).strip().lower()
        if kind not in tab_keys or not _can_write_pg(kind, post_adv_lvl, post_reg_stg):
            flash('You do not have Add/Update permission for this approval queue at this location.', 'danger')
            return redirect(url_for(
                'smart_desk.pg_advisory_queue',
                session_id=session_id, subtab=subtab, adv_level=adv_level,
                reg_stage=reg_stage, status=status_filter,
            ))
        action = (request.form.get('action') or 'APPROVE').strip().upper()
        st = 'A' if action == 'APPROVE' else 'R'
        uid = session['user_id']
        bulk_rem = safe_str(request.form.get('bulk_remarks'), 250)

        if kind == 'advisory':
            lvl = (request.form.get('adv_level') or adv_level).strip().upper()
            single_id = request.form.get('single_id', '').strip()
            ids = [single_id] if single_id else request.form.getlist('item_ids')
            ok_cnt, last_msg, last_cat = 0, 'Please select at least one Advisory Committee.', 'warning'
            for adcid in ids:
                rem = safe_str(request.form.get(f'rem_{adcid}') or bulk_rem, 250)
                ok, cat, msg = AdvisoryModel.approve_advisory(adcid, st, uid, level=lvl, remarks=rem)
                last_msg, last_cat = msg, cat
                if ok:
                    ok_cnt += 1
            if ok_cnt > 0:
                _invalidate_approvals()
                flash(f'{ok_cnt} Advisory Committee record(s) {"approved" if st == "A" else "rejected"} cleanly at {lvl} level (visible in classic screen).', 'success')
            else:
                flash(last_msg, last_cat)

        elif kind == 'ppw':
            single_id = request.form.get('single_id', '').strip()
            ids = [single_id] if single_id else request.form.getlist('item_ids')
            ok_cnt, last_msg, last_cat = 0, 'Please select at least one Course Plan.', 'warning'
            for sid in ids:
                ok, cat, msg = AdvisoryModel.approve_course_plan(sid, st, uid, level='PGS')
                last_msg, last_cat = msg, cat
                if ok:
                    ok_cnt += 1
            if ok_cnt > 0:
                _invalidate_approvals()
                flash(f'{ok_cnt} Student Course Plan(s) {"approved" if st == "A" else "unapproved"} cleanly (Sms_course_Approval updated).', 'success')
            else:
                flash(last_msg, last_cat)

        elif kind == 'addwith':
            single_id = request.form.get('single_id', '').strip()
            ids = [single_id] if single_id else request.form.getlist('item_ids')
            ok_cnt, last_msg, last_cat = 0, 'Please select at least one Addition/Withdrawal request.', 'warning'
            for pk in ids:
                rem = safe_str(request.form.get(f'rem_{pk}') or bulk_rem, 200)
                ok, cat, msg = AddWithModel.approve_by_major_advisor(pk, st, rem, uid)
                last_msg, last_cat = msg, cat
                if ok:
                    ok_cnt += 1
            if ok_cnt > 0:
                _invalidate_approvals()
                flash(f'{ok_cnt} Add/Withdrawal request(s) {"approved & synced to registration" if st == "A" else "rejected"} cleanly.', 'success')
            else:
                flash(last_msg, last_cat)

        elif kind == 'igrade_pgs':
            single_id = request.form.get('single_id', '').strip()
            ids = [single_id] if single_id else request.form.getlist('item_ids')
            ok_cnt, last_msg, last_cat = 0, 'Please select at least one I-Grade request.', 'warning'
            for pk in ids:
                rem = safe_str(request.form.get(f'rem_{pk}') or bulk_rem, 200)
                ok, cat, msg = IGradeModel.approve_by_dean(pk, st, rem, uid)
                last_msg, last_cat = msg, cat
                if ok:
                    ok_cnt += 1
            if ok_cnt > 0:
                _invalidate_approvals()
                flash(f'{ok_cnt} I-Grade request(s) {"sanctioned" if st == "A" else "rejected"} by Dean PGS cleanly.', 'success')
            else:
                flash(last_msg, last_cat)

        elif kind == 'reg':
            rst = (request.form.get('reg_stage') or reg_stage).strip().lower()
            single_id = request.form.get('single_id', '').strip()
            ids = [single_id] if single_id else request.form.getlist('item_ids')
            remarks_map = {sk: safe_str(request.form.get(f'rem_{sk}') or bulk_rem, 300) for sk in ids}
            cnt = SmartDeskExtModel.save_staffwise_reg_clearance(
                rst, ids, approve_flag=(st == 'A'), remarks_map=remarks_map,
                actor_emp_id=eff_emp, user_id=uid,
            )
            if cnt > 0:
                _invalidate_approvals()
                flash(f'{cnt} Student Registration clearance(s) {"approved" if st == "A" else "held"} cleanly ({rst}).', 'success')
            else:
                flash('Please select at least one student.', 'warning')

        return redirect(url_for(
            'smart_desk.pg_advisory_queue',
            session_id=session_id, subtab=kind, adv_level=adv_level,
            reg_stage=reg_stage, status=status_filter,
        ))

    advisory_rows = []
    ppw_rows = []
    addwith_rows = []
    igrade_rows = []
    reg_rows = []

    if subtab == 'advisory':
        advisory_rows = SmartDeskExtModel.get_pg_advisory_committee_queue(
            level=adv_level, session_id=session_id, emp_id=eff_emp,
            loc_id=loc_id, status_filter=status_filter, is_admin=is_admin_view,
        )
    elif subtab == 'ppw':
        ppw_rows = SmartDeskExtModel.get_course_plan_queue(
            session_id=session_id, status_filter=status_filter, loc_id=loc_id, is_admin=is_admin_view,
        )
    elif subtab == 'addwith':
        target_uid = SmartDeskExtModel._resolve_user_id_for_emp(eff_emp, session['user_id'])
        addwith_rows = AddWithModel.get_major_advisor_requests(
            {'session_id': session_id}, target_uid, processed=(status_filter == 'approved'),
        ) if target_uid else []
    elif subtab == 'igrade_pgs':
        igrade_rows = IGradeModel.get_dean_requests(
            {'session_id': session_id}, processed=(status_filter == 'approved'),
        )
    elif subtab == 'reg':
        reg_rows = SmartDeskExtModel.get_staffwise_reg_clearance_queue(
            reg_stage, session_id, emp_id=eff_emp, loc_id=loc_id,
            status_filter=status_filter, is_admin=is_admin_view,
        )

    return render_template(
        'smart_desk/pg_advisory_queue.html',
        **ctx,
        session_id=session_id,
        avail_tabs=avail_tabs,
        subtab=subtab,
        can_write_pg_action=can_write_pg_action,
        adv_levels=adv_levels,
        adv_level=adv_level,
        reg_stages=reg_stages,
        reg_stage=reg_stage,
        status_filter=status_filter,
        advisory_rows=advisory_rows,
        ppw_rows=ppw_rows,
        addwith_rows=addwith_rows,
        igrade_rows=igrade_rows,
        reg_rows=reg_rows,
    )


# ======================================================================
# 6. CLONE PREVIOUS SESSION OFFERS & TEACHER ASSIGNMENTS (SR. 9)
# ======================================================================
@smart_desk_bp.route('/hod/clone_session', methods=['GET', 'POST'])
def hod_clone_session():
    redir = _require_login()
    if redir:
        return redir
    ctx = _desk_context('hod_clone')
    profile = ctx['desk_profile']
    if not (profile.get('can_hod_clone') or profile.get('is_admin')):
        flash('You do not have Course Offer or Teacher Assignment page rights for this location.', 'warning')
        return redirect(url_for('smart_desk.home'))

    sessions_list = ctx['sessions']
    default_target = sessions_list[0]['id'] if sessions_list else SmartDeskModel.get_current_session()['id']
    default_source = sessions_list[1]['id'] if len(sessions_list) > 1 else default_target

    source_session_id = safe_int(request.values.get('source_session_id'), default_source)
    target_session_id = safe_int(request.values.get('target_session_id'), default_target)
    parity = (request.values.get('parity') or 'ODD').strip().upper()
    if parity not in ('ALL', 'ODD', 'EVEN'):
        parity = 'ODD'
    dept_filter = safe_str(request.values.get('dept_id'), 30) if profile['is_admin'] else ''
    college_filter = safe_int(request.values.get('college_id'), 0)
    eff_emp = _get_effective_emp(profile)
    is_admin_view = profile['is_admin'] and not request.values.get('preview_emp_id')

    if request.method == 'POST':
        if not (profile.get('can_write_hod_clone') or profile.get('is_admin')):
            flash('You have View-Only rights for Course Offer / Teacher Assignment at this location.', 'danger')
            return redirect(url_for('smart_desk.hod_clone_session', source_session_id=source_session_id, target_session_id=target_session_id, parity=parity))
        clone_keys = request.form.getlist('clone_keys')
        copy_teachers = (request.form.get('copy_teachers') == '1') and bool(profile.get('can_write_multi_assign') or profile.get('is_admin'))
        if not (profile.get('can_write_quick_offer') or profile.get('is_admin')):
            flash('Cloning Course Offers requires Add/Update rights on "Course Offer (By HOD)".', 'danger')
            return redirect(url_for('smart_desk.hod_clone_session', source_session_id=source_session_id, target_session_id=target_session_id, parity=parity))
        if source_session_id == target_session_id:
            flash('Source Session and Target Session must be different.', 'warning')
        elif not clone_keys:
            flash('Please tick at least one course slot to clone.', 'warning')
        else:
            try:
                offers_cnt, t_cnt, msg = SmartDeskExtModel.execute_clone_session(
                    source_session_id, target_session_id, clone_keys,
                    copy_teachers=copy_teachers, user_id=session['user_id'], emp_id=eff_emp,
                )
                flash(msg, 'success')
            except Exception as ex:
                flash(f'Error cloning session offers: {ex}', 'danger')
        r_args = {
            'source_session_id': source_session_id,
            'target_session_id': target_session_id,
            'parity': parity,
        }
        if dept_filter:
            r_args['dept_id'] = dept_filter
        if college_filter:
            r_args['college_id'] = college_filter
        return redirect(url_for('smart_desk.hod_clone_session', **r_args))

    rows = SmartDeskExtModel.get_clone_preview(
        source_session_id, target_session_id, parity=parity,
        emp_id=eff_emp, loc_id=str(session.get('selected_loc') or ''),
        dept_filter=dept_filter, college_filter=college_filter,
        is_hod=profile['is_hod'], is_dean=profile['is_dean'], is_admin=is_admin_view,
    )

    colleges = DB.fetch_all("SELECT pk_collegeid AS id, LTRIM(RTRIM(collegename)) AS name FROM SMS_College_Mst ORDER BY collegename")
    all_depts = []
    if profile['is_admin']:
        all_depts = DB.fetch_all("SELECT pk_deptid AS id, LTRIM(RTRIM(description)) AS name FROM Department_Mst WHERE NULLIF(LTRIM(RTRIM(ISNULL(description, ''))), '') IS NOT NULL ORDER BY description")

    return render_template(
        'smart_desk/hod_clone_session.html',
        **ctx,
        source_session_id=source_session_id,
        target_session_id=target_session_id,
        parity=parity,
        dept_filter=dept_filter,
        college_filter=college_filter,
        colleges=colleges,
        all_depts=all_depts,
        rows=rows,
    )


# ======================================================================
# 7. GRADE SUBMISSION LAST DATE NOTIFICATION API & DEAN PGS / COE / REGISTRAR MANAGER
# ======================================================================
@smart_desk_bp.route('/api/teacher_grade_deadlines')
def api_teacher_grade_deadlines():
    if 'user_id' not in session:
        return jsonify({'has_deadlines': False}), 401
    uid = session['user_id']
    loc_id = str(session.get('selected_loc') or session.get('default_loc') or '')
    emp_id = (session.get('emp_id') or '').strip()
    if request.args.get('preview_emp_id'):
        from app.security import is_portal_admin
        if is_portal_admin(uid):
            emp_id = safe_str(request.args.get('preview_emp_id'), 30)
    session_id = safe_int(request.args.get('session_id'), 0) or None
    data = SmartDeskModel.get_teacher_grade_submission_deadlines(
        emp_id, session_id=session_id, user_id=uid, loc_id=loc_id, window_days=7,
    )
    return jsonify(data)


@smart_desk_bp.route('/grade_deadlines', methods=['GET', 'POST'])
def grade_deadlines_manager():
    redir = _require_login()
    if redir:
        return redir
    ctx = _desk_context('grade_deadlines')
    profile = ctx['desk_profile']
    if not (profile.get('can_manage_deadlines') or profile.get('is_admin')):
        flash('Access Denied: You do not have permission to configure Grade Submission Last Dates (requires Dean PGS / COE / Registrar / Event Assignment rights).', 'perm_denied')
        return redirect(url_for('smart_desk.home'))

    can_pg = bool(profile.get('is_admin') or profile.get('can_set_pg_deadline'))
    can_ug = bool(profile.get('is_admin') or profile.get('can_set_ug_deadline'))

    cur_sess = SmartDeskModel.get_current_session()
    session_id = safe_int(request.values.get('session_id'), cur_sess['id'])
    stream = (request.values.get('stream') or ('PG' if can_pg else 'UG')).strip().upper()
    if stream == 'PG' and not can_pg:
        stream = 'UG'
    elif stream == 'UG' and not can_ug:
        stream = 'PG'
    elif stream not in ('PG', 'UG'):
        stream = 'PG' if can_pg else 'UG'

    if request.method == 'POST':
        post_stream = (request.form.get('stream') or stream).strip().upper()
        if post_stream == 'PG' and not can_pg:
            flash('Access Denied: Only Dean PGS / Event Assignment authorized users can set PG / Ph.D. Grade Submission Last Dates.', 'perm_denied')
            return redirect(url_for('smart_desk.grade_deadlines_manager', session_id=session_id, stream=stream))
        if post_stream == 'UG' and not can_ug:
            flash('Access Denied: Only Controller of Examinations / Registrar / Event Assignment authorized users can set UG / MBA Grade Submission Last Dates.', 'perm_denied')
            return redirect(url_for('smart_desk.grade_deadlines_manager', session_id=session_id, stream=stream))

        term_parity = (request.form.get('term_parity') or 'ODD').strip().upper()
        from_date = (request.form.get('from_date') or '').strip()
        to_date = (request.form.get('to_date') or '').strip()
        remarks = safe_str(request.form.get('remarks'), 250)
        sel_colleges = request.form.getlist('college_ids')
        sel_degrees = request.form.getlist('degree_ids')

        cnt, msg = SmartDeskModel.bulk_set_grade_submission_deadline(
            session_id, post_stream, term_parity, from_date, to_date, remarks,
            session['user_id'], college_ids=sel_colleges, degree_ids=sel_degrees,
        )
        flash(msg, 'success' if cnt > 0 else 'warning')
        return redirect(url_for('smart_desk.grade_deadlines_manager', session_id=session_id, stream=post_stream))

    view_stream = 'ALL' if (can_pg and can_ug) else ('PG' if can_pg else 'UG')
    rows = SmartDeskModel.get_grade_deadline_overview(session_id, stream=view_stream)
    colleges = DB.fetch_all("SELECT pk_collegeid AS id, LTRIM(RTRIM(collegename)) AS name FROM SMS_College_Mst ORDER BY collegename")
    deg_where = "ISNULL(fk_degreetypeid, 0) <> 3 AND UPPER(ISNULL(degreename, '')) NOT LIKE '%MBA%'" if stream == 'PG' else "(ISNULL(fk_degreetypeid, 0) = 3 OR UPPER(ISNULL(degreename, '')) LIKE '%MBA%')"
    degrees = DB.fetch_all(f"""
        SELECT pk_degreeid AS id, LTRIM(RTRIM(degreename)) AS name
        FROM SMS_Degree_Mst
        WHERE degreename NOT LIKE '%---%' AND {deg_where}
        ORDER BY degreename
    """)
    today_iso = datetime.now().strftime('%Y-%m-%d')

    return render_template(
        'smart_desk/grade_deadlines.html',
        **ctx,
        session_id=session_id,
        stream=stream,
        can_pg=can_pg,
        can_ug=can_ug,
        rows=rows,
        colleges=colleges,
        degrees=degrees,
        today_iso=today_iso,
    )
