import io
import math
from flask import Blueprint, render_template, request, session, redirect, url_for, flash, make_response
from openpyxl import Workbook
from app.models import NavModel
from app.models.pre_examination import PreExamModel
from app.report_engine import generate_crystal_pdf
from app.security import is_portal_admin, safe_excel_cell, safe_int
from app.utils import get_pagination_range

pre_exam_bp = Blueprint('pre_exam', __name__, template_folder='../templates/pre_examination')

PRE_EXAM_MENU_CONFIG = {
    'Pre-Examination Activities': {
        'Pre-Examination Activities': {
            'Sitting Plan Management': [
                'Roll Number Generation',
                'Examination Slot Creation',
                'Examination Slot Configuration',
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
    if 'user_id' not in session:
        return redirect(url_for('auth.login'))
    if not _has_pre_exam_access():
        return redirect(url_for('main.index'))
    session['current_module_id'] = 86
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
    page = max(1, safe_int(request.args.get('page'), 1))

    if request.method == 'POST':
        act = (request.form.get('action') or 'SAVE').strip().upper()
        ok, msg = False, 'Operation completed.'
        try:
            if slug == 'slot_creation':
                ok, msg = (True, 'Slot deleted.') if act == 'DELETE' and PreExamModel.delete_slot(request.form.get('id')) else PreExamModel.save_slot(request.form)
            elif slug == 'center_master':
                ok, msg = PreExamModel.delete_center(request.form.get('id')) if act == 'DELETE' else PreExamModel.save_center(request.form)
            elif slug == 'center_config':
                ok, msg = (True, 'Configuration deleted.') if act == 'DELETE' and PreExamModel.delete_center_config(request.form.get('id')) else PreExamModel.save_center_config(request.form)
            else:
                ok, msg = True, 'Pre-Examination action processed successfully.'
        except Exception as exc:
            ok, msg = False, f'Error: {exc}'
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
        rows, total = PreExamModel.get_roll_numbers(filters, page, 15)
    elif slug in ('schedule_creation', 'slot_config') and viewed:
        rows, total = PreExamModel.get_exam_schedules(filters, page, 15)
    elif slug in ('sitting_config', 'sitting_allocation') and viewed:
        rows, total = PreExamModel.get_sitting_allocations(filters, page, 15)
    elif slug == 'assign_invigilator' and viewed:
        rows, total = PreExamModel.get_invigilator_allocations(filters, False, page, 15)
    elif slug == 'invigilator_duties' and viewed:
        rows, total = PreExamModel.get_invigilator_allocations(filters, True, page, 15)

    pagination, page_range = _paginate(page, 15, total)
    return render_template(
        'pre_examination/sitting_plan.html',
        slug=slug, heading=titles.get(slug, 'Pre-Examination'),
        filters=filters, viewed=viewed, rows=rows,
        pagination=pagination, page_range=page_range,
        hours=[f"{h:02d}" for h in range(24)],
        minutes=[f"{m:02d}" for m in range(60)],
        sessions=PreExamModel.get_sessions(), colleges=PreExamModel.get_colleges(),
        degrees=PreExamModel.get_degrees(), semesters=PreExamModel.get_semesters(),
        degree_years=PreExamModel.get_degree_years(),
        exam_configs=PreExamModel.get_exam_configs(filters.get('session_id', 0), filters.get('degree_id', 0)),
        slots=PreExamModel.get_slots(), centers=PreExamModel.get_centers(),
        rooms=PreExamModel.get_rooms(filters.get('center_id', 0), filters.get('session_id', 0)),
        exam_dates=PreExamModel.get_exam_dates(filters.get('session_id', 0), filters.get('slot_id', 0)),
        employees=PreExamModel.get_employees_dropdown(250) if slug == 'assign_invigilator' else [],
    )


@pre_exam_bp.route('/report/<slug>')
def report_page(slug):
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

    headers, data = ([], [])
    if viewed or fmt in ('pdf', 'excel', 'word'):
        headers, data = PreExamModel.get_report_data(slug, filters)

    if request.args.get('export') == 'excel' or (viewed and fmt == 'excel'):
        return _export_excel(f'pre_exam_{slug}.xlsx', headers, data)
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
        resp.headers['Content-Disposition'] = f'inline; filename="pre_exam_{slug}.pdf"'
        return resp

    return render_template(
        'pre_examination/report.html',
        slug=slug, heading=heading, filters=filters, viewed=viewed,
        headers=headers, data=data,
        sessions=PreExamModel.get_sessions(), colleges=PreExamModel.get_colleges(),
        degrees=PreExamModel.get_degrees(), semesters=PreExamModel.get_semesters(),
        degree_years=PreExamModel.get_degree_years(),
        exam_configs=PreExamModel.get_exam_configs(filters.get('session_id', 0), filters.get('degree_id', 0)),
        slots=PreExamModel.get_slots(), centers=PreExamModel.get_centers(),
        rooms=PreExamModel.get_rooms(filters.get('center_id', 0), filters.get('session_id', 0)),
        exam_dates=PreExamModel.get_exam_dates(filters.get('session_id', 0), filters.get('slot_id', 0)),
    )
