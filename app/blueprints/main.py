from flask import Blueprint, render_template, request, redirect, url_for, session, jsonify
from app.models import NavModel
from app.db import DB
from app.utils import get_page_url
from app.security import resolve_portal_emp_id

main_bp = Blueprint('main', __name__)

@main_bp.route('/')
def index():
    if 'user_id' not in session:
        return redirect(url_for('auth.login'))
    
    user_id = session['user_id']
    emp_id = resolve_portal_emp_id() if session.get('ui_mode') == 'portal' else session.get('emp_id')
    
    # Handle Location Switching (OWASP A01: verify location is assigned to this user)
    locations = NavModel.get_assigned_locations(user_id)
    loc_id = request.args.get('loc_id')
    if loc_id:
        allowed_loc_ids = {str(l['id']) for l in locations}
        if str(loc_id) in allowed_loc_ids or NavModel._is_super_admin(user_id):
            session['selected_loc'] = str(loc_id)
            session.pop('current_module_id', None)
            session.pop('ui_mode', None)
        return redirect(url_for('main.index'))

    selected_loc = session.get('selected_loc')
    if not selected_loc and locations:
        selected_loc = session.get('default_loc') or locations[0]['id']
        session['selected_loc'] = str(selected_loc)
    
    if selected_loc: selected_loc = str(selected_loc)

    # Handle Module Selection
    mod_id = request.args.get('module_id')
    if mod_id and str(mod_id).isdigit():
        session['current_module_id'] = mod_id
        # Set UI Mode based on module
        mod = DB.fetch_one("SELECT modulename FROM UM_Module_Mst WHERE pk_moduleId = ?", [mod_id])
        if mod and mod['modulename'].strip() in ['Employee Portal']:
            session['ui_mode'] = 'portal'
        else:
            session['ui_mode'] = 'standard'
        return redirect(url_for('main.index'))

    current_mod_id = session.get('current_module_id')
    modules = NavModel.get_user_modules(user_id, selected_loc)
    
    # Stage 1: My Modules Selection Grid
    if not current_mod_id:
        return render_template('main/modules_grid.html', 
                               locations=locations, 
                               selected_loc=selected_loc,
                               modules=modules)
    
    current_mod = next((m for m in modules if str(m['pk_moduleId']) == str(current_mod_id)), None)
    
    # Fetch all rights for the selected module to display in standard dashboard
    all_rights = NavModel.get_user_page_rights(user_id, selected_loc)
    for r in all_rights:
        r['url'] = get_page_url(r['PageName'])

    pending_leaves = 0
    if emp_id:
        fy = NavModel.get_current_fin_year()
        d1, d2 = fy['date1'], fy['date2']
        pending_leaves = DB.fetch_scalar("""
            SELECT COUNT(*) FROM SAL_Leave_Request_Mst 
            WHERE fk_reportingto = ? AND leavestatus = 'S'
            AND ISNULL(iscancelled, 'N') = 'N'
        """, [emp_id]) or 0
    
    # Stage 2: Module Dashboard / Landing Page
    if str(current_mod_id) == '55':
        return redirect(url_for('academics.dashboard'))
    if str(current_mod_id) == '56':
        return render_template('main/dashboard_clean.html', current_mod=current_mod)
    if str(current_mod_id) == '47':
        return redirect(url_for('budget.dashboard'))
    if str(current_mod_id) == '82':
        return redirect(url_for('bill_tracking.dashboard'))
    if str(current_mod_id) == '14':
        return redirect(url_for('accounts.dashboard'))
    if str(current_mod_id) == '76':
        return redirect(url_for('pension.dashboard'))
    if str(current_mod_id) == '87':
        return redirect(url_for('pf.dashboard'))
    if str(current_mod_id) == '86':
        return redirect(url_for('pre_exam.dashboard'))

    # Render dashboard based on mode for other modules
    portal_notices = []
    if session.get('ui_mode') == 'portal':
        template = 'hrms/employee_portal.html'
        try:
            portal_notices = DB.fetch_all("""
                SELECT TOP 10 Pk_Noticid, NoticSubject,
                       CONVERT(varchar, sentdate, 103) as sent_date,
                       Noticefor
                FROM SSSP_Notice_dtls
                WHERE ISNULL(isDactive, 0) = 0
                ORDER BY sentdate DESC, Pk_Noticid DESC
            """)
        except Exception:
            portal_notices = []
    else:
        template = 'main/module_dashboard.html'
    
    return render_template(template, 
                           locations=locations, 
                           selected_loc=selected_loc,
                           current_mod=current_mod,
                           all_rights=all_rights,
                           pending_leaves=pending_leaves,
                           portal_notices=portal_notices)

@main_bp.route('/reset_module')
def reset_module():
    session.pop('current_module_id', None)
    session.pop('ui_mode', None)
    return redirect(url_for('main.index'))

@main_bp.route('/api/pending_leaves_count')
def pending_leaves_count():
    emp_id = session.get('emp_id')
    if not emp_id: return jsonify({'count': 0})
    
    fy = NavModel.get_current_fin_year()
    d1, d2 = fy['date1'], fy['date2']
    
    count = DB.fetch_scalar("""
        SELECT COUNT(*) FROM SAL_Leave_Request_Mst 
        WHERE fk_reportingto = ? AND leavestatus = 'S'
        AND ISNULL(iscancelled, 'N') = 'N'
    """, [emp_id])
    return {'count': count or 0}

@main_bp.route('/poll')
def poll_handler():
    page_name = request.args.get('page', 'Active Poll')
    return render_template('main/poll.html', page_title=page_name)

@main_bp.route('/notice')
def notice_handler():
    page_name = request.args.get('page', 'Notice & Circular')
    return render_template('main/notice.html', page_title=page_name)

