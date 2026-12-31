import math
import os
import re
import html as html_lib
from datetime import datetime
from flask import Blueprint, abort, current_app, render_template, request, session, redirect, url_for, flash, make_response, jsonify, send_from_directory
from app.blueprints.budget_reports_pdf import build_styled_excel_bytes
from app.models import NavModel
from app.models.research import ResearchModel
from app.report_engine import generate_crystal_pdf
from app.security import is_portal_admin, safe_excel_cell, safe_filename, safe_int
from app.utils import get_pagination_range

research_bp = Blueprint('research', __name__, template_folder='../templates/research')

# Exact 5 Top Menus / 45 Leaf Pages captured from Live https://hauiums.in/UMM/Admin_Home.aspx?MID=NTk=
RESEARCH_MENU_CONFIG = {
    'Masters': {
        'Masters': {
            'Masters': [
                'Research Center Master',
                'Financer Category Master',
                'Financer Master',
                'Publication Master',
                'Research Category Master',
                'Research Sector Master',
                'Research Agency Master',
                'Role Master',
                'Member Master',
                'Committee Master',
            ],
        }
    },
    'Research Submission': {
        'Research Submission': {
            'Research Submission': [
                'Research Project Proposal Details',
                'Meeting Detail',
                'Submission to DR',
                'Research Approval',
                'Technical Program Meeting',
                'Submission of HOD Report',
                'Technical Program Work',
                'Technical/Research Programme Wise PG Students List',
                'Department wise Scheme Detail',
                'Intimation To Committee Members',
                'Objective Experiment-wise Result Achieved',
                'Research Scheme Budget Detail',
            ],
        }
    },
    'Research Progress': {
        'Research Progress': {
            'Research Progress': [
                'Research component or SOE head',
                'Half yearly Research Progress Detail',
                'Yearly Research Progress Detail',
                'Final Research Submission Detail',
                'Utilization Certificate Detail',
            ],
        }
    },
    'Intellectual Property Rights Management': {
        'Intellectual Property Rights Management': {
            'Intellectual Property Rights Management': [
                'Publication Management',
                'Patent Management',
                'Technology Management',
                'Technology Issuance Management',
            ],
        }
    },
    'Reports': {
        'Reports': {
            'Reports': [
                'Monthly Progress Research Report',
                'TP Performa Report',
                'Annual Performa Report',
                'District wise Target Achievements',
                'Annual Progress Report',
                'Project Completion Report',
                'Cost Detail Report',
                'Publication Report',
                'Scheme-wise Staff Details',
                'Research Observation & Action Report',
                'Technical Program Details',
                'Technical Program Details HOD-wise',
                'Technical Program Details User-wise',
                'HOD Report Download',
            ],
        }
    },
}


def _has_research_access():
    uid = session.get('user_id')
    if not uid:
        return False
    if is_portal_admin(uid) or NavModel._is_super_admin(uid):
        return True
    try:
        mods = NavModel.get_user_modules(uid, session.get('selected_loc') or '') or []
        return any(str(m.get('pk_moduleId')) == '59' for m in mods)
    except Exception:
        return False


@research_bp.before_request
def ensure_research_module():
    is_api = (request.path or '').startswith('/research/api/')
    if 'user_id' not in session:
        if is_api:
            return jsonify({'error': 'Unauthorized'}), 401
        return redirect(url_for('auth.login'))
    if not _has_research_access():
        if is_api:
            return jsonify({'error': 'Forbidden'}), 403
        return redirect(url_for('main.index'))
    session['current_module_id'] = 59
    session['ui_mode'] = 'standard'


RESEARCH_MASTER_CAPTIONS = {
    'research_center': 'Research Center Master',
    'financer_category': 'Financer Category Master',
    'financer_master': 'Financer Master',
    'publication_master': 'Publication Master',
    'research_category': 'Research Category Master',
    'research_sector': 'Research Sector Master',
    'research_agency': 'Research Agency Master',
    'role_master': 'Role Master',
    'member_master': 'Member Master',
    'committee_master': 'Committee Master',
}

RESEARCH_SUBMISSION_CAPTIONS = {
    'proposal_details': 'Research Project Proposal Details',
    'meeting_detail': 'Meeting Detail',
    'submission_to_dr': 'Submission to DR',
    'research_approval': 'Research Approval',
    'tp_meeting': 'Technical Program Meeting',
    'hod_report': 'Submission of HOD Report',
    'tp_work': 'Technical Program Work',
    'pg_students_list': 'Technical/Research Programme Wise PG Students List',
    'dept_scheme_detail': 'Department wise Scheme Detail',
    'intimation_members': 'Intimation To Committee Members',
    'obj_exp_result': 'Objective Experiment-wise Result Achieved',
    'scheme_budget_detail': 'Research Scheme Budget Detail',
}

RESEARCH_PROGRESS_CAPTIONS = {
    'soe_head': 'Research component or SOE head',
    'half_yearly': 'Half yearly Research Progress Detail',
    'yearly': 'Yearly Research Progress Detail',
    'final_submission': 'Final Research Submission Detail',
    'utilization_cert': 'Utilization Certificate Detail',
}

RESEARCH_IPR_CAPTIONS = {
    'publication_mgmt': 'Publication Management',
    'patent_mgmt': 'Patent Management',
    'tech_mgmt': 'Technology Management',
    'tech_issuance': 'Technology Issuance Management',
}

RESEARCH_REPORT_CAPTIONS = {
    'mpr_report': 'Monthly Progress Research Report',
    'tp_performa': 'TP Performa Report',
    'annual_performa': 'Annual Performa Report',
    'district_target': 'District wise Target Achievements',
    'annual_progress': 'Annual Progress Report',
    'project_completion': 'Project Completion Report',
    'cost_detail_report': 'Cost Detail Report',
    'publication_report': 'Publication Report',
    'scheme_staff_details': 'Scheme-wise Staff Details',
    'observation_action_report': 'Research Observation & Action Report',
    'tp_details': 'Technical Program Details',
    'tp_details_hod': 'Technical Program Details HOD-wise',
    'tp_details_user': 'Technical Program Details User-wise',
    'hod_report_download': 'HOD Report Download',
}


def _require_research_perm(slug, caption_map, write_action=None):
    """OWASP A01: Enforce per-page UM_UserPageRights/RolePageRights on every Research slug."""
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


def _require_any_research_perm(captions):
    uid = session.get('user_id')
    if is_portal_admin(uid) or NavModel._is_super_admin(uid):
        return True
    loc_id = session.get('selected_loc') or ''
    for cap in captions:
        perm = NavModel.check_permission(uid, loc_id, cap)
        if perm and perm.get('AllowView'):
            return True
    abort(403)


def _paginate(page, per_page, total):
    tp = max(1, math.ceil(total / per_page))
    return (
        {'page': page, 'per_page': per_page, 'total': total, 'total_pages': tp, 'has_prev': page > 1, 'has_next': page < tp},
        get_pagination_range(page, tp),
    )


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


def _export_excel(filename, headers, rows, title='RESEARCH REPORT', subtitle=''):
    safe_headers = [safe_excel_cell(h) for h in (headers or ['Details'])]
    safe_rows = [[_excel_safe_val(v) for v in r] for r in (rows or [])]
    data_bytes = build_styled_excel_bytes(
        headers=safe_headers,
        rows=safe_rows,
        title=title or 'DIRECTORATE OF RESEARCH REPORT',
        subtitle=subtitle or '',
        sheet_name='Research Report',
    )
    fname = safe_filename(filename or 'research_report.xlsx')
    if not fname.lower().endswith('.xlsx'):
        fname += '.xlsx'
    resp = make_response(data_bytes)
    resp.headers['Content-Type'] = 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet'
    resp.headers['Content-Disposition'] = f'attachment; filename="{fname}"'
    return resp


@research_bp.route('/')
@research_bp.route('/dashboard')
def dashboard():
    return redirect(url_for('main.analytics_module_dashboard', mod_id=59))


@research_bp.route('/api/ddo_departments')
def api_ddo_departments():
    return jsonify(ResearchModel.get_departments_by_ddo(request.args.get('ddo_id')))


@research_bp.route('/api/dept_sections')
def api_dept_sections():
    return jsonify(ResearchModel.get_sections_by_dept(request.args.get('dept_id')))


@research_bp.route('/api/search_employees')
def api_search_employees():
    return jsonify(ResearchModel.search_employees(request.args.get('q', '')))


@research_bp.route('/api/members_by_type')
def api_members_by_type():
    return jsonify(ResearchModel.get_members_by_type(request.args.get('type', '')))


@research_bp.route('/api/committee_members/<int:committee_id>')
def api_committee_members(committee_id):
    return jsonify(ResearchModel.get_committee_members(committee_id))


@research_bp.route('/api/sectors_by_dept')
def api_sectors_by_dept():
    return jsonify(ResearchModel.get_sectors_by_dept(request.args.get('dept_id', '')))


@research_bp.route('/api/financers_by_cat')
def api_financers_by_cat():
    return jsonify(ResearchModel.get_financers_by_cat(request.args.get('fc_id', 0)))


@research_bp.route('/api/projects_by_filter')
def api_projects_by_filter():
    return jsonify(ResearchModel.get_projects_by_filter(
        request.args.get('dept_id', ''), request.args.get('committee_id', '')
    ))


@research_bp.route('/api/project_info/<int:rid>')
def api_project_info(rid):
    return jsonify(ResearchModel.get_project_info(rid))


@research_bp.route('/api/committee_sms_members')
def api_committee_sms_members():
    return jsonify(ResearchModel.get_committee_sms_members(request.args.get('committee_id', 0)))


@research_bp.route('/api/pg_student_lookup')
def api_pg_student_lookup():
    return jsonify(ResearchModel.lookup_pg_student(request.args.get('adm_no', '')))


@research_bp.route('/api/observations')
def api_observations():
    return jsonify(ResearchModel.get_observations_for_action(
        request.args.get('committee_id', 0), request.args.get('research_id', 0), request.args.get('year', '')
    ))


@research_bp.route('/api/meeting_detail/<int:macid>')
def api_meeting_detail(macid):
    return jsonify(ResearchModel.get_meeting_detail(macid))


@research_bp.route('/meeting/file/<int:doc_id>')
def meeting_file_download(doc_id):
    _require_any_research_perm(['Meeting Detail', 'Submission to DR'])
    doc = ResearchModel.get_meeting_document(doc_id)
    if not doc or not doc.get('uploadfile'):
        flash('Uploaded document not found.', 'danger')
        return redirect(url_for('research.submission_page', slug='meeting_detail'))
    upload_dir = os.path.join(os.path.dirname(os.path.dirname(__file__)), 'static', 'uploads', 'rsm_meeting')
    fname = os.path.basename(doc['uploadfile'])
    if not os.path.isfile(os.path.join(upload_dir, fname)):
        flash('Document file is not present on disk.', 'warning')
        return redirect(url_for('research.submission_page', slug='meeting_detail'))
    return send_from_directory(upload_dir, fname, as_attachment=False, download_name=doc.get('uploadfileName') or fname)


@research_bp.route('/master/<slug>', methods=['GET', 'POST'])
def master_page(slug):
    act_req = (request.form.get('action') or 'SAVE').strip().upper() if request.method == 'POST' else None
    _require_research_perm(slug, RESEARCH_MASTER_CAPTIONS, write_action=act_req)
    if request.method == 'POST':
        try:
            if act_req == 'DELETE':
                ok = ResearchModel.delete_master(slug, request.form.get('id'))
                flash('Record deleted successfully.' if ok else 'Unable to delete record.', 'success' if ok else 'danger')
            else:
                ok, msg = ResearchModel.save_master(slug, request.form, session.get('user_id'))
                flash(msg, 'success' if ok else 'danger')
        except Exception:
            current_app.logger.exception('Research master action failed for slug=%s', slug)
            flash('Unable to process the request. Please verify the entered values and try again.', 'danger')
        return redirect(url_for('research.master_page', slug=slug))

    titles = {
        'research_center': ('Research Center Master', 'List of Research Center'),
        'financer_category': ('Financer Category Master', 'List of Financer Category'),
        'financer_master': ('Financer Master', 'List of Financer'),
        'publication_master': ('Publication Master', 'List of Publication Name'),
        'research_category': ('Research Category Master', 'List of Research Category'),
        'research_sector': ('Research Sector Master', 'List of Research Sector'),
        'research_agency': ('Research Agency Master', 'List of Agencies'),
        'role_master': ('Role Master', 'List of Roles'),
        'member_master': ('Member Master', 'List of Members'),
        'committee_master': ('Committee Master', 'List of Committee'),
    }
    heading, grid_heading = titles.get(slug, ('Research Master', 'List'))
    page = max(1, safe_int(request.args.get('page'), 1))
    rows, total = ResearchModel.get_master_rows(slug, page, 10)
    pagination, page_range = _paginate(page, 10, total)
    return render_template(
        'research/master.html',
        slug=slug, heading=heading, grid_heading=grid_heading,
        rows=rows, pagination=pagination, page_range=page_range,
        ddos=ResearchModel.get_ddos() if slug == 'research_center' else [],
        departments=ResearchModel.get_departments() if slug in ('research_center', 'research_sector') else [],
        sections=[] if slug == 'research_sector' else [],
        fin_cats=ResearchModel.get_financer_categories() if slug in ('financer_master', 'research_agency') else [],
        committee_types=ResearchModel.get_committee_types() if slug == 'committee_master' else [],
        roles=ResearchModel.get_roles() if slug == 'committee_master' else [],
    )


@research_bp.route('/api/hod_report/<int:pk_id>')
def api_hod_report_detail(pk_id):
    _require_research_perm('hod_report', RESEARCH_SUBMISSION_CAPTIONS)
    row = ResearchModel.get_hod_report_single(pk_id)
    if not row:
        return jsonify({'error': 'Not found'}), 404
    fields = (
        'StaffPosition', 'achievements', 'Emerging', 'ActionTaken', 'ResearchProjects',
        'ResearchProjectsCompleted', 'ResearchProjectsSubmitted', 'SchemeSummary',
        'ListEquipment', 'Recommendation', 'Protection',
    )
    return jsonify({k: (row.get(k) or '') for k in fields})


@research_bp.route('/submission/<slug>', methods=['GET', 'POST'])
def submission_page(slug):
    act_req = (request.form.get('action') or 'SAVE').strip().upper() if request.method == 'POST' else None
    _require_research_perm(slug, RESEARCH_SUBMISSION_CAPTIONS, write_action=act_req)
    if request.method == 'POST':
        try:
            ok, msg = ResearchModel.save_submission(slug, request.form, session.get('user_id'), files=request.files)
            flash(msg, 'success' if ok else 'danger')
        except Exception:
            current_app.logger.exception('Research submission action failed for slug=%s', slug)
            flash('Unable to process the submission. Please verify the entered values and try again.', 'danger')
        return redirect(url_for('research.submission_page', slug=slug))

    if slug == 'pg_students_list' and request.args.get('print') == '1':
        cols, rows, _ = ResearchModel.get_submission_rows(slug, request.args.to_dict(), 1, 500)
        pdf_rows = [[i, r['adm_no'], r['active_lbl'], r['dept_name'], r['student_name'], r['advisor_name'], r['title_problem']] for i, r in enumerate(rows, 1)]
        pdf_buf = generate_crystal_pdf(
            title='Technical/Research Programme Wise PG Students List',
            headers=cols, rows=pdf_rows,
            subtitle='Chaudhary Charan Singh Haryana Agricultural University, Hisar',
            landscape_mode=True,
        )
        resp = make_response(pdf_buf.getvalue())
        resp.headers['Content-Type'] = 'application/pdf'
        resp.headers['Content-Disposition'] = f'inline; filename="{safe_filename("PG_Students_List.pdf")}"'
        return resp

    titles = {
        'proposal_details': ('Research Project Proposal Details', 'List of Project Proposals'),
        'meeting_detail': ('Meeting Detail', 'List of Meetings'),
        'submission_to_dr': ('Submission to DR', 'List of Intimation'),
        'research_approval': ('Research Approval', 'List of Research Approval'),
        'tp_meeting': ('Technical Programmer Meeting', 'List of Observations / Actions'),
        'hod_report': ('Submission of HOD Report', 'List of Submission of HOD Report'),
        'tp_work': ('Technical Program Work', 'List of Research Observations Year Wise'),
        'pg_students_list': ('Technical/Research Programme Wise PG Students', 'List of Technical/Research Programme Wise PG Students'),
        'dept_scheme_detail': ('Department wise Scheme Detail', 'List of Department wise Scheme Detail'),
        'intimation_members': ('SMS To All Committe Members', 'List of Members'),
        'obj_exp_result': ('Objective Experiment-wise Result Achieved', 'List of Objective Experiment-wise Result Achieved'),
        'scheme_budget_detail': ('Scheme Budget Details', 'Cost Details'),
    }
    heading, grid_heading = titles.get(slug, ('Research Submission', 'List'))
    per_page = 10 if slug in ('submission_to_dr', 'meeting_detail') else (25 if slug in ('hod_report', 'pg_students_list', 'dept_scheme_detail') else 15)
    page = max(1, safe_int(request.args.get('page'), 1))
    filters = request.args.to_dict()
    cols, rows, total = ResearchModel.get_submission_rows(slug, filters, page, per_page)
    pagination, page_range = _paginate(page, per_page, total)
    return render_template(
        'research/submission.html',
        slug=slug, heading=heading, grid_heading=grid_heading,
        filters=filters, cols=cols, rows=rows,
        pagination=pagination, page_range=page_range,
        today_dmy=datetime.now().strftime('%d/%m/%Y'),
        projects=ResearchModel.get_intimated_projects() if slug == 'research_approval' else ResearchModel.get_projects_dropdown(),
        departments=ResearchModel.get_departments(),
        schemes=ResearchModel.get_schemes(350) if slug in ('proposal_details', 'dept_scheme_detail', 'scheme_budget_detail') else [],
        research_cats=ResearchModel.get_research_categories() if slug == 'proposal_details' else [],
        research_sectors=ResearchModel.get_research_sectors() if slug == 'proposal_details' else [],
        research_centers=ResearchModel.get_research_centers() if slug == 'proposal_details' else [],
        agencies=ResearchModel.get_agencies() if slug == 'proposal_details' else [],
        districts=ResearchModel.get_districts() if slug == 'proposal_details' else [],
        roles=ResearchModel.get_roles() if slug == 'proposal_details' else [],
        committees=ResearchModel.get_committees(),
        fin_years=ResearchModel.get_fin_years(),
        acad_sessions=ResearchModel.get_academic_sessions() if slug == 'tp_meeting' else [],
        seasons=ResearchModel.get_seasons(),
        fin_cats=ResearchModel.get_financer_categories() if slug == 'scheme_budget_detail' else [],
    )


@research_bp.route('/progress/<slug>', methods=['GET', 'POST'])
def progress_page(slug):
    act_req = (request.form.get('action') or 'SAVE').strip().upper() if request.method == 'POST' else None
    _require_research_perm(slug, RESEARCH_PROGRESS_CAPTIONS, write_action=act_req)
    if request.method == 'POST':
        try:
            ok, msg = ResearchModel.save_progress(slug, request.form, session.get('user_id'))
            flash(msg, 'success' if ok else 'danger')
        except Exception:
            current_app.logger.exception('Research progress action failed for slug=%s', slug)
            flash('Unable to process progress entry. Please verify the entered values and try again.', 'danger')
        return redirect(url_for('research.progress_page', slug=slug))

    titles = {
        'soe_head': ('Research component or SOE head', 'List of Cost Details'),
        'half_yearly': ('Half yearly Research Progress Detail', 'List of Monthly Progress'),
        'yearly': ('Yearly Research Progress Detail', 'List of Yearly Progress'),
        'final_submission': ('Final Research Submission Detail', 'List of Final Research Submission Detail'),
        'utilization_cert': ('Utilization Certificate Detail', 'List of Utilization Certificate'),
    }
    heading, grid_heading = titles.get(slug, ('Research Progress', 'List'))
    page = max(1, safe_int(request.args.get('page'), 1))
    filters = request.args.to_dict()
    cols, rows, total = ResearchModel.get_progress_rows(slug, filters, page, 15)
    pagination, page_range = _paginate(page, 15, total)
    return render_template(
        'research/progress.html',
        slug=slug, heading=heading, grid_heading=grid_heading,
        filters=filters, cols=cols, rows=rows,
        pagination=pagination, page_range=page_range,
        today_dmy=datetime.now().strftime('%d/%m/%Y'),
        projects=ResearchModel.get_projects_dropdown(),
        centers=ResearchModel.get_research_centers(),
        financers=ResearchModel.get_financers() if slug == 'final_submission' else [],
        members=ResearchModel.get_members() if slug == 'utilization_cert' else [],
        districts=ResearchModel.get_districts() if slug in ('half_yearly', 'yearly') else [],
        statuses=ResearchModel.get_annual_statuses() if slug == 'yearly' else [],
        next_cert_no=ResearchModel.get_next_cert_no() if slug == 'utilization_cert' else '',
        years_list=list(range(1985, 2028)),
        months_list=[(i, datetime(2026, i, 1).strftime('%B').upper()) for i in range(1, 13)],
    )


@research_bp.route('/ipr/<slug>', methods=['GET', 'POST'])
def ipr_page(slug):
    act_req = (request.form.get('action') or 'SAVE').strip().upper() if request.method == 'POST' else None
    _require_research_perm(slug, RESEARCH_IPR_CAPTIONS, write_action=act_req)
    if request.method == 'POST':
        try:
            ok, msg = ResearchModel.save_ipr(slug, request.form)
            flash(msg, 'success' if ok else 'danger')
        except Exception:
            current_app.logger.exception('Research IPR action failed for slug=%s', slug)
            flash('Unable to save IPR entry. Please verify the entered values and try again.', 'danger')
        return redirect(url_for('research.ipr_page', slug=slug))

    titles = {
        'publication_mgmt': ('Publication Management', 'List of Publication Details'),
        'patent_mgmt': ('Patent Management', 'List of Patent Details'),
        'tech_mgmt': ('Technology Management', 'List of Technology Details'),
        'tech_issuance': ('Technology Issuance Management', 'List of Technology Issuance Details'),
    }
    heading, grid_heading = titles.get(slug, ('IPR Management', 'List'))
    page = max(1, safe_int(request.args.get('page'), 1))
    filters = request.args.to_dict()
    cols, rows, total = ResearchModel.get_ipr_rows(slug, filters, page, 15)
    pagination, page_range = _paginate(page, 15, total)
    return render_template(
        'research/ipr.html',
        slug=slug, heading=heading, grid_heading=grid_heading,
        filters=filters, cols=cols, rows=rows,
        pagination=pagination, page_range=page_range,
        today_dmy=datetime.now().strftime('%d/%m/%Y'),
        departments=ResearchModel.get_departments(),
        pub_types=ResearchModel.get_publication_types(),
        media_types=ResearchModel.get_media_types(),
        projects=ResearchModel.get_projects_dropdown(200),
        centers=ResearchModel.get_research_centers(),
        technologies=ResearchModel.get_technologies(),
        months_list=[(i, datetime(2026, i, 1).strftime('%B').upper()) for i in range(1, 13)],
    )


@research_bp.route('/report/hod_pdf/<int:pk_id>')
def hod_report_single_pdf(pk_id):
    _require_any_research_perm(['HOD Report Download', 'Submission of HOD Report'])
    rec = ResearchModel.get_hod_report_single(pk_id)
    if not rec:
        flash('HOD Report record not found.', 'danger')
        return redirect(url_for('research.report_page', slug='hod_report_download'))
    sea = ResearchModel.SEASON_MAP.get(str(rec.get('Season') or '').strip(), str(rec.get('Season') or ''))

    def _clean_html(val):
        txt = html_lib.unescape(re.sub(r'<[^>]+>', ' ', str(val or '')))
        txt = re.sub(r'\s+', ' ', txt).strip()
        return txt or '-'

    sections = [
        ('1', 'Staff Position', rec.get('StaffPosition')),
        ('2', 'Achievements', rec.get('achievements')),
        ('3', 'Emerging / Thrust Areas', rec.get('Emerging')),
        ('4', 'Action Taken Report', rec.get('ActionTaken')),
        ('5', 'Research Projects', rec.get('ResearchProjects')),
        ('6', 'Research Projects Completed', rec.get('ResearchProjectsCompleted')),
        ('7', 'Research Projects Submitted', rec.get('ResearchProjectsSubmitted')),
        ('8', 'Scheme-wise Summary', rec.get('SchemeSummary')),
        ('9', 'List of Equipments', rec.get('ListEquipment')),
        ('10', 'Recommendations', rec.get('Recommendation')),
        ('11', 'Protection of IPR Instruments', rec.get('Protection')),
    ]
    rows = []
    for sno, label, raw in sections:
        clean = _clean_html(raw)
        if len(clean) <= 650:
            rows.append([sno, label, clean])
        else:
            for idx in range(0, min(len(clean), 6500), 650):
                rows.append([sno if idx == 0 else '', label if idx == 0 else '(contd.)', clean[idx:idx + 650]])
    buf = generate_crystal_pdf(
        title='HOD TECHNICAL PROGRAMME REPORT',
        subtitle=f"{rec.get('dept_name', '')} | {rec.get('yr_lbl', '')} ({sea})",
        filters_meta={'Department': rec.get('dept_name', '-'), 'Year': rec.get('yr_lbl', '-'), 'Season': sea, 'Section': rec.get('sec_name') or '-'},
        headers=['S.No.', 'Section', 'Details'], rows=rows, landscape_mode=False,
        signature_labels=['Head of Department', 'Director of Research'],
    )
    resp = make_response(buf.getvalue())
    resp.headers['Content-Type'] = 'application/pdf'
    resp.headers['Content-Disposition'] = f'inline; filename="{safe_filename(f"HOD_Report_{pk_id}.pdf")}"'
    return resp


@research_bp.route('/report/<slug>')
def report_page(slug):
    _require_research_perm(slug, RESEARCH_REPORT_CAPTIONS)
    titles = {
        'mpr_report': 'Monthly Progress Research Report',
        'tp_performa': 'TP Performa Report',
        'annual_performa': 'Annual Performa Report',
        'district_target': 'District wise Target Achievements',
        'annual_progress': 'Annual Progress Report',
        'project_completion': 'Project Completion Report',
        'cost_detail_report': 'Project wise Component Detail',
        'publication_report': 'Publication Report',
        'scheme_staff_details': 'Scheme-wise Staff Details',
        'observation_action_report': 'Technical Programmer Meeting',
        'tp_details': 'Technical Program Work',
        'tp_details_hod': 'Technical Program Work',
        'tp_details_user': 'Technical Program Work',
        'hod_report_download': 'Download HOD Report',
    }
    heading = titles.get(slug, 'Research Report')
    filters = request.args.to_dict()
    is_tp_grid = slug in ('tp_details', 'tp_details_hod', 'tp_details_user')
    viewed = (request.args.get('view') == '1') or is_tp_grid
    exp = (request.args.get('export') or '').lower()
    if exp == 'word':
        exp = 'excel'
    headers, data = ([], [])
    if viewed or exp in ('pdf', 'excel'):
        uid = session.get('user_id')
        scoped_uid = uid if (slug == 'tp_details_user' and not (is_portal_admin(uid) or NavModel._is_super_admin(uid))) else None
        headers, data = ResearchModel.get_report_data(slug, filters, user_id=scoped_uid)
    # Trim trailing hidden PK column before exporting PDF/Excel
    export_rows = [r[:len(headers)] for r in data]
    if exp == 'excel':
        return _export_excel(
            f'research_{slug}.xlsx', headers, export_rows,
            title=heading.upper(),
            subtitle=f'Directorate of Research — CCS HAU, Hisar | Records: {len(export_rows)}',
        )
    if exp == 'pdf':
        buf = generate_crystal_pdf(
            title=heading.upper(),
            subtitle=f'Directorate of Research — CCS HAU, Hisar | Records: {len(export_rows)}',
            filters_meta={'Report': heading, 'Records': len(export_rows)},
            headers=headers or ['S.No.', 'Details'], rows=export_rows, landscape_mode=True,
            signature_labels=['Principal Investigator', 'Head of Department', 'Director of Research'],
        )
        resp = make_response(buf.getvalue())
        resp.headers['Content-Type'] = 'application/pdf'
        resp.headers['Content-Disposition'] = f'inline; filename="{safe_filename(f"research_{slug}.pdf")}"'
        return resp

    now = datetime.now()
    return render_template(
        'research/report.html',
        slug=slug, heading=heading, filters=filters, viewed=viewed,
        headers=headers, data=data, is_tp_grid=is_tp_grid,
        today_dmy=now.strftime('%d/%m/%Y'),
        month_start_dmy=now.strftime('01/%m/%Y'),
        projects=ResearchModel.get_projects_dropdown(),
        departments=ResearchModel.get_departments(),
        schemes=ResearchModel.get_schemes(350) if slug in ('scheme_staff_details', 'tp_details', 'tp_details_hod', 'tp_details_user') else [],
        sectors=ResearchModel.get_research_sectors() if is_tp_grid else [],
        districts=ResearchModel.get_districts() if slug in ('district_target', 'annual_progress') else [],
        committees=ResearchModel.get_committees() if slug == 'observation_action_report' else [],
        fin_years=ResearchModel.get_fin_years(),
        acad_sessions=ResearchModel.get_academic_sessions() if slug == 'observation_action_report' else [],
        seasons=ResearchModel.get_seasons(),
        years=list(range(2027, 1984, -1)),
        months=[(i, datetime(2026, i, 1).strftime('%B').upper()) for i in range(1, 13)],
    )
