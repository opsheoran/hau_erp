import io
import math
import os
from flask import Blueprint, abort, current_app, render_template, request, jsonify, session, redirect, url_for, flash, make_response
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.enums import TA_CENTER, TA_LEFT, TA_RIGHT
from reportlab.platypus import SimpleDocTemplate, Table, TableStyle, Paragraph, Spacer, Image, PageBreak
from app.blueprints.budget_reports_pdf import build_styled_excel_bytes
from app.models import NavModel
from app.models.pre_examination import PreExamModel
from app.report_engine import generate_crystal_pdf
from app.security import is_portal_admin, safe_excel_cell, safe_filename, safe_int
from app.utils import get_pagination_range

pre_exam_bp = Blueprint('pre_exam', __name__, template_folder='../templates/pre_examination')

PRE_EXAM_MENU_CONFIG = {
    'Pre-Examination Activities': {
        'Pre-Examination Activities': {
            'Sitting Plan Management': [
                'Roll Number Generation',
                'Examination Slot Creation',
                'Examination Schedule Creation',
                'Examination Centre Master',
                'Examination Centre Configuration',
                'Sitting plan Configuration',
                'Sitting Allocation',
                'Assign Invigilator in Hall',
                'Invigilator DutiesCount',
            ],
        }
    },
    'Pre-Examination Reports': {
        'Pre-Examination Reports': {
            'Pre Examination Reports': [
                'Admit Card Generation',
                'Center-Hall- Attendance Sheet',
                'Center - Hall Seat Allocation Report',
                'Exam Schedule Report',
                'Exam Center Invigilator Report',
                'Center Seat Allocation Report',
                'Roll Number Report',
                'Exam Stationary Report',
            ],
        }
    },
}


def _has_pre_exam_access():
    uid = session.get('user_id')
    if not uid:
        return False
    if is_portal_admin(uid) or NavModel._is_super_admin(uid):
        return True
    try:
        mods = NavModel.get_user_modules(uid, session.get('selected_loc') or '') or []
        return any(str(m.get('pk_moduleId')) == '86' for m in mods)
    except Exception:
        return False


@pre_exam_bp.before_request
def ensure_pre_exam_module():
    is_api = (request.path or '').startswith('/pre_exam/api/')
    if 'user_id' not in session:
        if is_api:
            return jsonify({'error': 'Unauthorized'}), 401
        return redirect(url_for('auth.login'))
    if not _has_pre_exam_access():
        if is_api:
            return jsonify({'error': 'Forbidden'}), 403
        return redirect(url_for('main.index'))
    session['current_module_id'] = 86
    session['ui_mode'] = 'standard'


@pre_exam_bp.route('/api/degrees')
def api_degrees():
    return jsonify(PreExamModel.get_degrees(safe_int(request.args.get('college_id'), 0)))


@pre_exam_bp.route('/api/semesters')
def api_semesters():
    return jsonify(PreExamModel.get_semesters(safe_int(request.args.get('degree_id'), 0)))


@pre_exam_bp.route('/api/exam_configs')
def api_exam_configs():
    return jsonify(PreExamModel.get_exam_configs(
        safe_int(request.args.get('session_id'), 0),
        safe_int(request.args.get('degree_id'), 0),
        safe_int(request.args.get('sem_id'), 0),
    ))


@pre_exam_bp.route('/api/rooms')
def api_rooms():
    return jsonify(PreExamModel.get_rooms(
        safe_int(request.args.get('center_id'), 0),
        safe_int(request.args.get('session_id'), 0),
    ))


@pre_exam_bp.route('/api/prev_session_rooms')
def api_prev_session_rooms():
    return jsonify(PreExamModel.get_prev_session_rooms(
        safe_int(request.args.get('center_id'), 0),
        safe_int(request.args.get('session_id'), 0),
    ))


@pre_exam_bp.route('/api/centers_by_session')
def api_centers_by_session():
    return jsonify(PreExamModel.get_centers_by_session(safe_int(request.args.get('session_id'), 0)))


@pre_exam_bp.route('/api/exam_dates')
def api_exam_dates():
    return jsonify(PreExamModel.get_exam_dates(
        safe_int(request.args.get('session_id'), 0),
        safe_int(request.args.get('slot_id'), 0),
    ))


@pre_exam_bp.route('/api/roll_meta')
def api_roll_meta():
    return jsonify(PreExamModel.get_roll_config_meta(
        safe_int(request.args.get('college_id'), 0),
        safe_int(request.args.get('session_id'), 0),
        safe_int(request.args.get('degree_id'), 0),
        safe_int(request.args.get('sem_id'), 0),
        safe_int(request.args.get('exconfig_id'), 0),
    ))


@pre_exam_bp.route('/api/schedules_by_session')
def api_schedules_by_session():
    return jsonify(PreExamModel.get_schedule_masters(safe_int(request.args.get('session_id'), 0)))


@pre_exam_bp.route('/api/schedule_detail/<int:sched_id>')
def api_schedule_detail(sched_id):
    return jsonify(PreExamModel.get_schedule_details(sched_id))


def _paginate(page, per_page, total):
    tp = max(1, math.ceil(total / per_page))
    return (
        {'page': page, 'per_page': per_page, 'total': total, 'total_pages': tp, 'has_prev': page > 1, 'has_next': page < tp},
        get_pagination_range(page, tp),
    )


PRE_EXAM_SITTING_CAPTIONS = {
    'roll_generation': 'Roll Number Generation',
    'slot_creation': 'Examination Slot Creation',
    'slot_config': 'Examination Slot Configuration',
    'schedule_creation': 'Examination Schedule Creation',
    'center_master': 'Examination Centre Master',
    'center_config': 'Examination Centre Configuration',
    'sitting_config': 'Sitting plan Configuration',
    'sitting_allocation': 'Sitting Allocation',
    'assign_invigilator': 'Assign Invigilator in Hall',
    'invigilator_duties': 'Invigilator DutiesCount',
}

PRE_EXAM_REPORT_CAPTIONS = {
    'admit_card': 'Admit Card Generation',
    'attendance_sheet': 'Center-Hall- Attendance Sheet',
    'hall_seat_allocation': 'Center - Hall Seat Allocation Report',
    'exam_schedule_report': 'Exam Schedule Report',
    'invigilator_report': 'Exam Center Invigilator Report',
    'center_seat_allocation': 'Center Seat Allocation Report',
    'roll_number_report': 'Roll Number Report',
    'stationary_report': 'Exam Stationary Report',
}


def _require_pre_exam_perm(slug, caption_map, write_action=None):
    """OWASP A01: Enforce per-page UM_UserPageRights/RolePageRights on every Pre-Exam slug."""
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


def _export_excel(filename, headers, rows, title='PRE-EXAMINATION REPORT', subtitle=''):
    safe_headers = [safe_excel_cell(h) for h in (headers or ['Details'])]
    safe_rows = [[_excel_safe_val(v) for v in r] for r in (rows or [])]
    data_bytes = build_styled_excel_bytes(
        headers=safe_headers,
        rows=safe_rows,
        title=title or 'PRE-EXAMINATION REPORT',
        subtitle=subtitle or '',
        sheet_name='Pre-Exam Report',
    )
    fname = safe_filename(filename or 'pre_exam_report.xlsx')
    if not fname.lower().endswith('.xlsx'):
        fname += '.xlsx'
    resp = make_response(data_bytes)
    resp.headers['Content-Type'] = 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet'
    resp.headers['Content-Disposition'] = f'attachment; filename="{fname}"'
    return resp


@pre_exam_bp.route('/')
@pre_exam_bp.route('/dashboard')
def dashboard():
    sid = request.args.get('session_id', '')
    chart_type = request.args.get('chart_type', 'Column3D')
    summary = PreExamModel.get_dashboard_summary(sid)
    return render_template(
        'pre_examination/dashboard.html',
        summary=summary, chart_type=chart_type,
        sessions=PreExamModel.get_sessions(),
    )


@pre_exam_bp.route('/sitting/<slug>', methods=['GET', 'POST'])
def sitting_page(slug):
    act_req = (request.form.get('action') or 'SAVE').strip().upper() if request.method == 'POST' else None
    _require_pre_exam_perm(slug, PRE_EXAM_SITTING_CAPTIONS, write_action=act_req)
    page = max(1, safe_int(request.args.get('page'), 1))

    if request.method == 'POST':
        act = act_req
        ok, msg = False, 'Operation completed.'
        try:
            if slug == 'roll_generation':
                ok, msg = PreExamModel.delete_roll_numbers(request.form) if act == 'DELETE' else PreExamModel.save_roll_numbers(request.form)
            elif slug == 'schedule_creation':
                ok, msg = PreExamModel.delete_schedule(request.form.get('id')) if act == 'DELETE' else PreExamModel.save_schedule(request.form)
            elif slug == 'slot_creation':
                ok, msg = (True, 'Slot deleted.') if act == 'DELETE' and PreExamModel.delete_slot(request.form.get('id')) else PreExamModel.save_slot(request.form)
            elif slug == 'center_master':
                ok, msg = PreExamModel.delete_center(request.form.get('id')) if act == 'DELETE' else PreExamModel.save_center(request.form)
            elif slug == 'center_config':
                ok, msg = (True, 'Configuration deleted.') if act == 'DELETE' and PreExamModel.delete_center_config(request.form.get('id')) else PreExamModel.save_center_config(request.form)
            elif slug == 'sitting_config':
                ok, msg = PreExamModel.save_sitting_plan_gaps(request.form)
            elif slug == 'assign_invigilator':
                ok, msg = PreExamModel.save_hall_invigilators(request.form)
            else:
                ok, msg = True, 'Pre-Examination action processed successfully.'
        except Exception:
            current_app.logger.exception('Pre-Exam sitting action failed for slug=%s', slug)
            ok, msg = False, 'Unable to process the Pre-Examination request. Please verify the entered values and try again.'
        flash(msg, 'success' if ok else 'danger')
        return redirect(url_for('pre_exam.sitting_page', slug=slug, **request.args.to_dict()))

    titles = {
        'roll_generation': 'Roll Number Generation',
        'slot_creation': 'Slot Master',
        'slot_config': 'Examination Slot Configuration',
        'schedule_creation': 'Exam Schedule Creation',
        'center_master': 'Exam Center Master',
        'center_config': 'Exam Center Configration',
        'sitting_config': 'Sitting Plan Configuration',
        'sitting_allocation': 'Seat Allocation',
        'assign_invigilator': 'Assign Invigilator in Hall',
        'invigilator_duties': 'Invigilator DutiesCount',
    }
    filters = request.args.to_dict()
    viewed = (request.args.get('viewed') == '1')
    rows, total = [], 0

    if slug == 'slot_creation':
        rows = PreExamModel.get_slots(); total = len(rows)
    elif slug == 'center_master':
        rows = PreExamModel.get_centers(); total = len(rows)
    elif slug == 'center_config':
        rows, total = PreExamModel.get_center_configs(filters, page, 15)
    elif slug == 'roll_generation' and viewed:
        rows, total = PreExamModel.get_roll_numbers(filters, page, 500)
    elif slug in ('schedule_creation', 'slot_config') and viewed:
        rows, total = PreExamModel.get_exam_schedules(filters, page, 15)
    elif slug in ('sitting_config', 'sitting_allocation') and viewed:
        rows, total = PreExamModel.get_sitting_allocations(filters, page, 15)
    elif slug == 'assign_invigilator' and viewed:
        rows, total = PreExamModel.get_invigilator_allocations(filters, False, page, 15)
    elif slug == 'invigilator_duties' and viewed:
        rows, total = PreExamModel.get_invigilator_allocations(filters, True, page, 15)

    pagination, page_range = _paginate(page, 15, total)
    col_id = safe_int(filters.get('college_id'), 0)
    deg_id = safe_int(filters.get('degree_id'), 0)
    ses_id = safe_int(filters.get('session_id'), 0)
    sem_id = safe_int(filters.get('sem_id'), 0)
    if slug == 'roll_generation':
        roll_meta = PreExamModel.get_roll_config_meta(col_id, ses_id, deg_id, sem_id, safe_int(filters.get('exconfig_id'), 0))
        return render_template(
            'pre_examination/roll_generation.html',
            slug=slug, heading='Roll Number Generation',
            filters=filters, viewed=viewed, rows=rows, roll_meta=roll_meta,
            sessions=PreExamModel.get_sessions(), colleges=PreExamModel.get_colleges(session.get('selected_loc')),
            degrees=PreExamModel.get_degrees(col_id) if col_id else [],
            semesters=PreExamModel.get_semesters(deg_id) if deg_id else [],
            degree_years=PreExamModel.get_degree_years(),
            exam_configs=PreExamModel.get_exam_configs(ses_id, deg_id, sem_id) if (ses_id and deg_id and sem_id) else [],
        )

    if slug == 'schedule_creation':
        sched_rows = PreExamModel.get_schedule_masters(ses_id) if ses_id else []
        return render_template(
            'pre_examination/schedule_creation.html',
            slug=slug, heading='Exam Schedule Creation',
            filters=filters, sched_rows=sched_rows,
            sessions=PreExamModel.get_sessions(),
            degrees=PreExamModel.get_degrees(0) if ses_id else [],
            semesters=PreExamModel.get_semesters(deg_id) if deg_id else [],
            exam_configs=PreExamModel.get_exam_configs(ses_id, deg_id, sem_id) if (ses_id and deg_id and sem_id) else [],
            slots=PreExamModel.get_slots(only_active=True),
        )

    if slug == 'center_master':
        c_rows, c_total = PreExamModel.get_centers_paginated(page, 10)
        c_pag, c_range = _paginate(page, 10, c_total)
        return render_template(
            'pre_examination/center_master.html',
            slug=slug, heading='Exam Center Master',
            rows=c_rows, pagination=c_pag, page_range=c_range,
            sessions=PreExamModel.get_sessions(),
        )

    if slug == 'center_config':
        cc_rows, cc_total = PreExamModel.get_center_configs(filters, page, 10, loc_id=session.get('selected_loc'))
        cc_pag, cc_range = _paginate(page, 10, cc_total)
        return render_template(
            'pre_examination/center_config.html',
            slug=slug, heading='Exam Center Configration',
            rows=cc_rows, pagination=cc_pag, page_range=cc_range,
            sessions=PreExamModel.get_sessions(),
            colleges=PreExamModel.get_colleges(session.get('selected_loc')),
            degree_years=PreExamModel.get_degree_years(),
        )

    if slug == 'sitting_config':
        slid = safe_int(filters.get('slot_id'), 0)
        cid = safe_int(filters.get('center_id'), 0)
        edate = filters.get('exam_date', '')
        tp = filters.get('tp', '')
        sp_data = PreExamModel.get_sitting_plan_config_data(ses_id, slid, edate, cid, tp) if viewed else {'student_info': [], 'rooms_gap': [], 'allocated_list': []}
        return render_template(
            'pre_examination/sitting_config.html',
            slug=slug, heading='Sitting Plan Configuration',
            filters=filters, viewed=viewed, sp_data=sp_data,
            sessions=PreExamModel.get_sessions(),
            slots=PreExamModel.get_slots(only_active=True),
            exam_dates=PreExamModel.get_exam_dates(ses_id, slid) if (ses_id and slid) else [],
            centers=PreExamModel.get_centers_by_session(ses_id) if ses_id else [],
        )

    if slug == 'sitting_allocation':
        slid = safe_int(filters.get('slot_id'), 0)
        cid = safe_int(filters.get('center_id'), 0)
        rid = safe_int(filters.get('room_id'), 0)
        edate = filters.get('exam_date', '')
        ord_mode = filters.get('order', 'N')
        mat = PreExamModel.get_hall_seat_matrix(ses_id, slid, edate, cid, rid, ord_mode) if viewed else {'room': None, 'rows_cnt': 0, 'cols_cnt': 0, 'matrix': [], 'seats': []}
        if viewed and request.args.get('export') == 'excel':
            headers = ['Row'] + [f'Col {c}' for c in range(1, mat['cols_cnt'] + 1)]
            xl_rows = []
            for mr in mat['matrix']:
                xl_rows.append([f"Row {mr['row_no']}"] + [f"{c['roll_no']} ({c['course_code']})" if c else '' for c in mr['cells']])
            return _export_excel(
                f'seat_allocation_hall_{rid}.xlsx', headers, xl_rows,
                title='HALL SEAT ALLOCATION MATRIX',
                subtitle=f"Exam Date: {edate or '-'} | Rows: {mat['rows_cnt']} x Cols: {mat['cols_cnt']}",
            )
        return render_template(
            'pre_examination/sitting_allocation.html',
            slug=slug, heading='Seat Allocation',
            filters=filters, viewed=viewed, mat=mat,
            sessions=PreExamModel.get_sessions(),
            slots=PreExamModel.get_slots(only_active=True),
            exam_dates=PreExamModel.get_exam_dates(ses_id, slid) if (ses_id and slid) else [],
            centers=PreExamModel.get_centers_by_session(ses_id) if ses_id else [],
            rooms=PreExamModel.get_rooms(cid, ses_id) if (cid and ses_id) else [],
        )

    if slug == 'assign_invigilator':
        slid = safe_int(filters.get('slot_id'), 0)
        cid = safe_int(filters.get('center_id'), 0)
        edate = filters.get('exam_date', '')
        inv_rows = PreExamModel.get_hall_invigilator_rows(ses_id, slid, edate, cid) if viewed else []
        return render_template(
            'pre_examination/assign_invigilator.html',
            slug=slug, heading='Assign Invigilator in Hall',
            filters=filters, viewed=viewed, inv_rows=inv_rows,
            sessions=PreExamModel.get_sessions(),
            slots=PreExamModel.get_slots(only_active=True),
            exam_dates=PreExamModel.get_exam_dates(ses_id, slid) if (ses_id and slid) else [],
            centers=PreExamModel.get_centers_by_session(ses_id) if ses_id else [],
            employees=PreExamModel.get_employees_dropdown(400),
        )

    if slug == 'invigilator_duties':
        edate = filters.get('exam_date', '')
        d_rows, d_total = PreExamModel.get_invigilator_allocations(filters, True, 1, 200) if viewed else ([], 0)
        return render_template(
            'pre_examination/invigilator_duties.html',
            slug=slug, heading='Invigilator DutiesCount',
            filters=filters, viewed=viewed, rows=d_rows,
            sessions=PreExamModel.get_sessions(),
            colleges=PreExamModel.get_colleges(session.get('selected_loc')),
            exam_dates=PreExamModel.get_exam_dates(ses_id, 0) if ses_id else [],
        )

    return render_template(
        'pre_examination/sitting_plan.html',
        slug=slug, heading=titles.get(slug, 'Pre-Examination'),
        filters=filters, viewed=viewed, rows=rows,
        pagination=pagination, page_range=page_range,
        hours=[f"{h:02d}" for h in range(24)],
        minutes=[f"{m:02d}" for m in range(60)],
        sessions=PreExamModel.get_sessions(), colleges=PreExamModel.get_colleges(session.get('selected_loc')),
        degrees=PreExamModel.get_degrees(col_id), semesters=PreExamModel.get_semesters(deg_id),
        degree_years=PreExamModel.get_degree_years(),
        exam_configs=PreExamModel.get_exam_configs(ses_id, deg_id, sem_id),
        slots=PreExamModel.get_slots(only_active=True),
        centers=PreExamModel.get_centers_by_session(ses_id) if ses_id else [],
        rooms=PreExamModel.get_rooms(filters.get('center_id', 0), ses_id) if (filters.get('center_id') and ses_id) else [],
        exam_dates=PreExamModel.get_exam_dates(ses_id, filters.get('slot_id', 0)) if ses_id else [],
        employees=PreExamModel.get_employees_dropdown(250) if slug == 'assign_invigilator' else [],
    )


def _build_admit_card_pdf(cards):
    """Exact bit-for-bit replica of Live CCS HAU Admit Card PDF (Portrait A4, 1 student/page)."""
    buf = io.BytesIO()
    doc = SimpleDocTemplate(
        buf, pagesize=A4,
        leftMargin=36, rightMargin=36, topMargin=20, bottomMargin=26,
        title='Admit Card - CCS HAU, Hisar',
    )
    page_w = A4[0] - 72  # 523.27 pt

    s_univ = ParagraphStyle('Univ', fontName='Helvetica-Bold', fontSize=11.5, leading=14, alignment=TA_CENTER, textColor=colors.black)
    s_title = ParagraphStyle('Title', fontName='Helvetica-Bold', fontSize=11.5, leading=14, alignment=TA_CENTER, textColor=colors.black)
    s_sess = ParagraphStyle('Sess', fontName='Helvetica-Bold', fontSize=9.5, leading=13, alignment=TA_CENTER, textColor=colors.black)
    s_lbl = ParagraphStyle('Lbl', fontName='Helvetica-Bold', fontSize=9.0, leading=12.5, alignment=TA_LEFT, textColor=colors.black)
    s_val = ParagraphStyle('Val', fontName='Helvetica-Bold', fontSize=9.0, leading=12.5, alignment=TA_LEFT, textColor=colors.black)
    s_th = ParagraphStyle('TH', fontName='Times-Bold', fontSize=10.5, leading=13, alignment=TA_CENTER, textColor=colors.black)
    s_td = ParagraphStyle('TD', fontName='Helvetica-Bold', fontSize=9.0, leading=12, alignment=TA_CENTER, textColor=colors.black)
    s_sign = ParagraphStyle('Sign', fontName='Helvetica-Bold', fontSize=9.5, leading=13, alignment=TA_RIGHT, rightIndent=34, textColor=colors.black)
    s_note = ParagraphStyle('Note', fontName='Times-Roman', fontSize=9.0, leading=12.5, alignment=TA_LEFT, leftIndent=12, textColor=colors.black)

    logo_path = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'static', 'images', 'logo.png')
    has_logo = os.path.exists(logo_path)

    story = []
    if not cards:
        story.append(Paragraph('No Admit Card records found for the selected criteria.', s_title))
        doc.build(story)
        buf.seek(0)
        return buf

    for idx, card in enumerate(cards):
        if idx > 0:
            story.append(PageBreak())

        # 1. Header with circular University Logo on left + centered headings
        logo_cell = Image(logo_path, width=66, height=66) if has_logo else ''
        hdr_right = [
            Paragraph('CHAUDHARY CHARAN SINGH HARYANA AGRICULTURAL UNIVERSITY, HISAR', s_univ),
            Spacer(1, 8),
            Paragraph('Admit Card', s_title),
            Spacer(1, 3),
            Paragraph(f"Academic Session:&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;{card['session_name']}", s_sess),
        ]
        hdr_tbl = Table([[logo_cell, hdr_right]], colWidths=[72, page_w - 72])
        hdr_tbl.setStyle(TableStyle([
            ('VALIGN', (0, 0), (-1, -1), 'TOP'),
            ('LEFTPADDING', (0, 0), (-1, -1), 0),
            ('RIGHTPADDING', (0, 0), (-1, -1), 0),
            ('TOPPADDING', (0, 0), (-1, -1), 0),
            ('BOTTOMPADDING', (0, 0), (-1, -1), 0),
        ]))
        story.append(hdr_tbl)
        story.append(Spacer(1, 10))

        # 2. Student Details (Left) + Student Photo Box (Right)
        info_rows = [
            [Paragraph('Name', s_lbl), Paragraph(':', s_lbl), Paragraph(card['name_display'], s_val)],
            [Paragraph('Roll No', s_lbl), Paragraph(':', s_lbl), Paragraph(str(card['roll_no']), s_val)],
            [Paragraph('Degree', s_lbl), Paragraph(':', s_lbl), Paragraph(card['degree_name'], s_val)],
            [Paragraph('Semester', s_lbl), Paragraph(':', s_lbl), Paragraph(card['semester_display'], s_val)],
            [Paragraph('College', s_lbl), Paragraph(':', s_lbl), Paragraph(card['college_name'], s_val)],
            [Paragraph('ExamCenter', s_lbl), Paragraph(':', s_lbl), Paragraph(card['exam_center'], s_val)],
            [Paragraph('Department', s_lbl), Paragraph(':', s_lbl), Paragraph(card['department'], s_val)],
        ]
        info_tbl = Table(info_rows, colWidths=[72, 16, page_w - 72 - 16 - 98])
        info_tbl.setStyle(TableStyle([
            ('VALIGN', (0, 0), (-1, -1), 'TOP'),
            ('LEFTPADDING', (0, 0), (-1, -1), 2),
            ('RIGHTPADDING', (0, 0), (-1, -1), 2),
            ('TOPPADDING', (0, 0), (-1, -1), 2.5),
            ('BOTTOMPADDING', (0, 0), (-1, -1), 2.5),
        ]))

        photo_el = Paragraph('<font size="8" color="#666666">Photo</font>', s_td)
        if card.get('photo_bytes'):
            try:
                p_img = Image(io.BytesIO(card['photo_bytes']), width=74, height=84)
                photo_el = p_img
            except Exception:
                pass
        photo_box = Table([[photo_el]], colWidths=[78], rowHeights=[88])
        photo_box.setStyle(TableStyle([
            ('BOX', (0, 0), (-1, -1), 0.9, colors.HexColor('#3b6db3')),
            ('ALIGN', (0, 0), (-1, -1), 'CENTER'),
            ('VALIGN', (0, 0), (-1, -1), 'MIDDLE'),
            ('LEFTPADDING', (0, 0), (-1, -1), 2),
            ('RIGHTPADDING', (0, 0), (-1, -1), 2),
            ('TOPPADDING', (0, 0), (-1, -1), 2),
            ('BOTTOMPADDING', (0, 0), (-1, -1), 2),
        ]))

        meta_tbl = Table([[info_tbl, photo_box]], colWidths=[page_w - 92, 92])
        meta_tbl.setStyle(TableStyle([
            ('VALIGN', (0, 0), (-1, -1), 'TOP'),
            ('ALIGN', (1, 0), (1, 0), 'RIGHT'),
            ('LEFTPADDING', (0, 0), (-1, -1), 0),
            ('RIGHTPADDING', (0, 0), (-1, -1), 0),
            ('TOPPADDING', (0, 0), (-1, -1), 0),
            ('BOTTOMPADDING', (0, 0), (-1, -1), 0),
        ]))
        story.append(meta_tbl)
        story.append(Spacer(1, 8))

        # 3. Exam Schedule Grid (Exact 6 columns matching Live)
        tbl_data = [[
            Paragraph('S.No.', s_th),
            Paragraph('Course', s_th),
            Paragraph('Date', s_th),
            Paragraph('Theory/<br/>Practical', s_th),
            Paragraph('Time &amp; Slot', s_th),
            Paragraph('Invigilator Sign', s_th),
        ]]
        for c_idx, c in enumerate(card['courses'], 1):
            tag = 'Back' if c.get('is_back') else 'Regular'
            crs_txt = f"{c['course_code']} ({tag})"
            slot_line = c.get('slot_name') or ''
            if c.get('start_time') and c.get('end_time'):
                time_txt = f"{slot_line}<br/>({c['start_time']})To({c['end_time']})" if slot_line else f"({c['start_time']})To({c['end_time']})"
            else:
                time_txt = slot_line or '-'
            tbl_data.append([
                Paragraph(str(c_idx), s_td),
                Paragraph(crs_txt, s_td),
                Paragraph(c.get('exam_date_short') or '-', s_td),
                Paragraph(c.get('tp_lbl') or 'Theory', s_td),
                Paragraph(time_txt, s_td),
                Paragraph('', s_td),
            ])

        if len(tbl_data) == 1:
            tbl_data.append([Paragraph('-', s_td), Paragraph('No scheduled courses found', s_td), Paragraph('-', s_td), Paragraph('-', s_td), Paragraph('-', s_td), Paragraph('', s_td)])

        col_w = [36, 174, 62, 62, 108, page_w - 442]
        sched_tbl = Table(tbl_data, colWidths=col_w, repeatRows=1)
        sched_tbl.setStyle(TableStyle([
            ('GRID', (0, 0), (-1, -1), 0.7, colors.black),
            ('VALIGN', (0, 0), (-1, -1), 'MIDDLE'),
            ('ALIGN', (0, 0), (-1, -1), 'CENTER'),
            ('TOPPADDING', (0, 0), (-1, 0), 6),
            ('BOTTOMPADDING', (0, 0), (-1, 0), 6),
            ('TOPPADDING', (0, 1), (-1, -1), 5),
            ('BOTTOMPADDING', (0, 1), (-1, -1), 5),
            ('LEFTPADDING', (0, 0), (-1, -1), 4),
            ('RIGHTPADDING', (0, 0), (-1, -1), 4),
        ]))
        story.append(sched_tbl)
        story.append(Spacer(1, 32))

        # 4. Dean sign + Note footer
        story.append(Paragraph('Dean sign', s_sign))
        story.append(Spacer(1, 10))
        story.append(Paragraph(
            '<b>Note</b> 1. Candidate must produce this card at each session of the examination without which admission may be disallowed.',
            s_note
        ))
        story.append(Paragraph(
            '&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;2. Any discrepancy noticed in the admit card must be reported immediately.',
            s_note
        ))

    doc.build(story)
    buf.seek(0)
    return buf


@pre_exam_bp.route('/report/<slug>')
def report_page(slug):
    _require_pre_exam_perm(slug, PRE_EXAM_REPORT_CAPTIONS)
    titles = {
        'admit_card': 'Admit Card Generation',
        'attendance_sheet': 'Center Hall Seat Attendance',
        'hall_seat_allocation': 'Center Hall Seat Allocation',
        'exam_schedule_report': 'Degree Wise Exam Schedule Report',
        'invigilator_report': 'Exam Center Invigilator Report',
        'center_seat_allocation': 'Center Seat Allocation',
        'roll_number_report': 'Rollno Generation',
        'stationary_report': 'Exam Center Stationary Report',
    }
    heading = titles.get(slug, 'Pre-Examination Report')
    filters = request.args.to_dict()
    viewed = (request.args.get('view') == '1')
    fmt = (request.args.get('report_format') or request.args.get('export') or '').lower()

    if slug == 'admit_card' and (request.args.get('export') == 'pdf' or (viewed and fmt == 'pdf' and request.args.get('download') == '1')):
        cards = PreExamModel.get_admit_card_cards(filters)
        buf = _build_admit_card_pdf(cards)
        resp = make_response(buf.getvalue())
        resp.headers['Content-Type'] = 'application/pdf'
        enr = filters.get('enrollment_no') or 'batch'
        resp.headers['Content-Disposition'] = f'inline; filename="{safe_filename(f"Admit_Card_{enr}.pdf")}"'
        return resp

    headers, data = ([], [])
    if viewed or fmt in ('pdf', 'excel', 'word'):
        headers, data = PreExamModel.get_report_data(slug, filters)

    if request.args.get('export') == 'excel' or (viewed and fmt == 'excel'):
        return _export_excel(
            f'pre_exam_{slug}.xlsx', headers, data,
            title=heading.upper(),
            subtitle=f'Pre-Examination Report | Records: {len(data)}',
        )
    if request.args.get('export') == 'pdf' or (viewed and fmt == 'pdf' and request.args.get('download') == '1'):
        buf = generate_crystal_pdf(
            title=heading.upper(),
            subtitle=f"Pre-Examination Report | Records: {len(data)}",
            filters_meta={'Report': heading, 'Records': len(data)},
            headers=headers or ['S.No.', 'Details'], rows=data, landscape_mode=True,
            signature_labels=['Centre Superintendent', 'Assistant Registrar (Exam)', 'Controller of Examinations'],
        )
        resp = make_response(buf.getvalue())
        resp.headers['Content-Type'] = 'application/pdf'
        resp.headers['Content-Disposition'] = f'inline; filename="{safe_filename(f"pre_exam_{slug}.pdf")}"'
        return resp

    col_id = safe_int(filters.get('college_id'), 0)
    deg_id = safe_int(filters.get('degree_id'), 0)
    ses_id = safe_int(filters.get('session_id'), 0)
    sem_id = safe_int(filters.get('sem_id'), 0)
    sems = PreExamModel.get_semesters(deg_id) if deg_id else PreExamModel.get_semesters()
    selected_year_id = ''
    if sem_id:
        for sm in sems:
            if sm['id'] == sem_id and sm.get('year_id'):
                selected_year_id = str(sm['year_id'])
                break

    return render_template(
        'pre_examination/report.html',
        slug=slug, heading=heading, filters=filters, viewed=viewed,
        headers=headers, data=data, selected_year_id=selected_year_id,
        sessions=PreExamModel.get_sessions(), colleges=PreExamModel.get_colleges(session.get('selected_loc')),
        degrees=PreExamModel.get_degrees(col_id) if col_id else [],
        semesters=sems if deg_id else [],
        degree_years=PreExamModel.get_degree_years(),
        exam_configs=PreExamModel.get_exam_configs(ses_id, deg_id, sem_id),
        slots=PreExamModel.get_slots(only_active=True),
        centers=PreExamModel.get_centers_by_session(ses_id) if ses_id else [],
        rooms=PreExamModel.get_rooms(filters.get('center_id', 0), ses_id) if (filters.get('center_id') and ses_id) else [],
        exam_dates=PreExamModel.get_exam_dates(ses_id, filters.get('slot_id', 0)) if ses_id else [],
    )
