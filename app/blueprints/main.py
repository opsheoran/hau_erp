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
    allowed_loc_ids = {str(l['id']) for l in locations}
    if (not selected_loc or (allowed_loc_ids and str(selected_loc) not in allowed_loc_ids and not NavModel._is_super_admin(user_id))) and locations:
        def_loc = str(session.get('default_loc') or '')
        selected_loc = def_loc if (def_loc and def_loc in allowed_loc_ids) else str(locations[0]['id'])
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
    
    # Stage 1: My Modules Selection Grid (with live role-scoped Pending Approvals Center + Optional Smart Desk Shortcut!)
    if not current_mod_id:
        from app.models.approvals import PendingApprovalsModel
        from app.models.smart_desk import SmartDeskModel
        pending_approvals = _prefix_approval_urls(PendingApprovalsModel.get_for_user(
            user_id,
            emp_id=session.get('emp_id'),
            loc_id=selected_loc,
            portal_emp_emulated=bool(session.get('portal_emp_emulated')),
        ))
        try:
            smart_desk_profile = SmartDeskModel.get_user_desk_profile(
                user_id, session.get('emp_id'), selected_loc
            )
        except Exception:
            smart_desk_profile = {'show_shortcut': False}
        online_users_snapshot = None
        try:
            from app.security import is_portal_admin
            if is_portal_admin(user_id):
                from app.models.audit import AuditModel
                online_users_snapshot = AuditModel.get_currently_logged_in(
                    hours=8,
                    include_idle=True,
                    include_students=True,
                    current_track_token=session.get('track_session_id') or '',
                )
        except Exception:
            online_users_snapshot = None
        return render_template('main/modules_grid.html', 
                               locations=locations, 
                               selected_loc=selected_loc,
                               modules=modules,
                               pending_approvals=pending_approvals,
                               smart_desk_profile=smart_desk_profile,
                               online_users_snapshot=online_users_snapshot)
    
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
        return redirect(url_for('examination.dashboard'))
    if str(current_mod_id) == '47':
        return redirect(url_for('budget.dashboard'))
    if str(current_mod_id) == '82':
        return redirect(url_for('bill_tracking.dashboard'))
    if str(current_mod_id) == '14':
        return redirect(url_for('accounts.dashboard'))
    if str(current_mod_id) == '76':
        return redirect(url_for('pension.dashboard'))
    if str(current_mod_id) in ('87', '51'):
        return redirect(url_for('pf.dashboard'))
    if str(current_mod_id) == '86':
        return redirect(url_for('pre_exam.dashboard'))
    if str(current_mod_id) == '72':
        return redirect(url_for('establishment.dashboard'))
    if str(current_mod_id) == '13':
        return redirect(url_for('payroll.dashboard'))
    if str(current_mod_id) == '64':
        return redirect(url_for('fee.dashboard'))
    if str(current_mod_id) == '75':
        return redirect(url_for('leave.module_dashboard'))
    if str(current_mod_id) == '74':
        return redirect(url_for('attendance.dashboard'))
    if str(current_mod_id) == '30':
        return redirect(url_for('umm.dashboard'))
    if str(current_mod_id) == '81':
        return redirect(url_for('sar_admin.dashboard'))
    if str(current_mod_id) in ('84', '57'):
        return redirect(url_for('preadmission.dashboard'))
    if str(current_mod_id) == '73':
        return redirect(url_for('tax.dashboard'))
    if str(current_mod_id) in ('59', '85', '88'):
        return redirect(url_for('main.analytics_module_dashboard', mod_id=int(current_mod_id)))

    # Render dashboard based on mode for other modules
    portal_notices = []
    portal_exam_duties = []
    portal_exam_duty_total = 0
    portal_exam_duty_unack = 0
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
        try:
            from app.blueprints.hrms_exam_duty import get_portal_exam_duty_summary
            portal_exam_duty_total, portal_exam_duty_unack, portal_exam_duties = get_portal_exam_duty_summary(
                session.get('emp_id'), session.get('emp_code') or session.get('login_name')
            )
        except Exception:
            portal_exam_duty_total, portal_exam_duty_unack, portal_exam_duties = 0, 0, []
    else:
        template = 'main/module_dashboard.html'
    
    return render_template(template, 
                           locations=locations, 
                           selected_loc=selected_loc,
                           current_mod=current_mod,
                           all_rights=all_rights,
                           pending_leaves=pending_leaves,
                           portal_notices=portal_notices,
                           portal_exam_duties=portal_exam_duties,
                           portal_exam_duty_total=portal_exam_duty_total,
                           portal_exam_duty_unack=portal_exam_duty_unack)

@main_bp.route('/reset_module')
def reset_module():
    session.pop('current_module_id', None)
    session.pop('ui_mode', None)
    return redirect(url_for('main.index'))

@main_bp.route('/api/pending_leaves_count')
def pending_leaves_count():
    if 'user_id' not in session:
        return jsonify({'error': 'Unauthorized'}), 401
    emp_id = session.get('emp_id')
    if not emp_id:
        return jsonify({'count': 0})
    
    count = DB.fetch_scalar("""
        SELECT COUNT(*) FROM SAL_Leave_Request_Mst 
        WHERE fk_reportingto = ? AND leavestatus = 'S'
        AND ISNULL(iscancelled, 'N') = 'N'
    """, [emp_id])
    return jsonify({'count': count or 0})

@main_bp.route('/poll')
def poll_handler():
    if 'user_id' not in session:
        return redirect(url_for('auth.login'))
    page_name = request.args.get('page', 'Active Poll')
    return render_template('main/poll.html', page_title=page_name)

@main_bp.route('/notice')
def notice_handler():
    if 'user_id' not in session:
        return redirect(url_for('auth.login'))
    page_name = request.args.get('page', 'Notice & Circular')
    return render_template('main/notice.html', page_title=page_name)


@main_bp.route('/module_analytics/<int:mod_id>')
def analytics_module_dashboard(mod_id):
    if 'user_id' not in session:
        return redirect(url_for('auth.login'))
    from app.cache import data_cache
    session['current_module_id'] = str(mod_id)
    session['ui_mode'] = 'standard'

    cache_key = ('mod_analytics_v1', mod_id)
    ctx, hit = data_cache.get(cache_key)
    if hit:
        return render_template('main/analytics_dashboard.html', **ctx)

    if mod_id == 59:
        # Research Management Dashboard (RSM_*)
        tot_proj = DB.fetch_scalar("SELECT COUNT(*) FROM RSM_ResearchSubmission_Dtl") or 0
        tot_mem = DB.fetch_scalar("SELECT COUNT(*) FROM RSM_Research_Members_dtl") or 0
        tot_sch = DB.fetch_scalar("SELECT COUNT(*) FROM RSM_ResearchScheme_Dtl") or 0
        tot_obj = DB.fetch_scalar("SELECT COUNT(*) FROM RSM_Research_Objectives") or 0
        tot_dist = DB.fetch_scalar("SELECT COUNT(*) FROM RSM_ResearchDistrict_Dtl") or 0
        tot_cost = DB.fetch_scalar("SELECT ISNULL(SUM(Amount), 0) FROM RSM_Research_Cost_dtl") or 0
        cats = DB.fetch_all("""
            SELECT TOP 10 LTRIM(RTRIM(ISNULL(c.RCname, 'Other'))) AS name, COUNT(r.pk_research_ID) AS cnt
            FROM RSM_ResearchSubmission_Dtl r
            LEFT JOIN RSM_ResearchCategory_Mst c ON r.Research_fk_rcid = c.pk_rcid
            GROUP BY c.RCname ORDER BY cnt DESC
        """)
        secs = DB.fetch_all("""
            SELECT TOP 10 LTRIM(RTRIM(ISNULL(s.RSname, 'Other'))) AS name, COUNT(r.pk_research_ID) AS cnt
            FROM RSM_ResearchSubmission_Dtl r
            LEFT JOIN RSM_ResearchSector_Mst s ON r.Research_fk_rsid = s.pk_rsid
            GROUP BY s.RSname ORDER BY cnt DESC
        """)
        depts = DB.fetch_all("""
            SELECT TOP 10 LTRIM(RTRIM(ISNULL(NULLIF(Implementation_Dept, ''), 'Not Specified'))) AS name, COUNT(*) AS cnt
            FROM RSM_ResearchSubmission_Dtl
            GROUP BY Implementation_Dept ORDER BY cnt DESC
        """)
        cost_types = DB.fetch_all("""
            SELECT TOP 8 LTRIM(RTRIM(ISNULL(NULLIF(Costtype, ''), 'General'))) AS name,
                   ROUND(ISNULL(SUM(Amount), 0) / 100000.0, 2) AS amt_l
            FROM RSM_Research_Cost_dtl
            GROUP BY Costtype ORDER BY amt_l DESC
        """)
        ctx = {
            'title': 'Research Management Dashboard — Projects, Schemes & Cost Analytics',
            'kpis': [
                {'label': 'Research Projects', 'value': f"{int(tot_proj):,}", 'sub': 'Submitted proposals', 'color': ''},
                {'label': 'Research Members', 'value': f"{int(tot_mem):,}", 'sub': 'Principal & Co-PIs', 'color': 'teal'},
                {'label': 'Scheme Mappings', 'value': f"{int(tot_sch):,}", 'sub': 'Linked funding schemes', 'color': 'indigo'},
                {'label': 'Objectives Tracked', 'value': f"{int(tot_obj):,}", 'sub': 'Project milestones', 'color': 'green'},
                {'label': 'District Trials', 'value': f"{int(tot_dist):,}", 'sub': 'District allocations', 'color': 'amber'},
                {'label': 'Recorded Cost', 'value': f"\u20B9{float(tot_cost)/100000.0:,.2f} L", 'sub': 'RSM cost ledger', 'color': 'rose'},
            ],
            'charts': [
                {
                    'title': 'Research Projects by Category (Top 10)', 'type': 'bar', 'y_title': 'Projects',
                    'categories': [r['name'] for r in cats],
                    'series': [{'name': 'Projects', 'data': [int(r['cnt']) for r in cats], 'color': '#2563eb'}],
                },
                {
                    'title': 'Research Projects by Sector (Top 10)', 'type': 'bar', 'y_title': 'Projects',
                    'categories': [r['name'] for r in secs],
                    'series': [{'name': 'Projects', 'data': [int(r['cnt']) for r in secs], 'color': '#0d9488'}],
                },
                {
                    'title': 'Top Implementing Departments', 'type': 'column', 'y_title': 'Projects',
                    'categories': [r['name'] for r in depts[:8]],
                    'series': [{'name': 'Projects', 'data': [int(r['cnt']) for r in depts[:8]], 'color': '#4f46e5'}],
                },
                {
                    'title': 'Research Cost Breakdown (\u20B9 Lakhs)', 'type': 'pie',
                    'series': [{'name': 'Cost (\u20B9 L)', 'data': [{'name': r['name'], 'y': float(r['amt_l'] or 0)} for r in cost_types]}],
                },
            ],
            'table_title': 'Category-wise Research Project Summary',
            'table_headers': [{'label': 'Research Category', 'align': 'left'}, {'label': 'Projects Count', 'align': 'right'}],
            'table_rows': [[r['name'], f"{int(r['cnt']):,}"] for r in cats],
        }
    elif mod_id == 85:
        # RTI Management Dashboard (RTI_*)
        tot_rti = DB.fetch_scalar("SELECT COUNT(*) FROM RTI_ApplicationInfo_Mst") or 0
        resp_rti = DB.fetch_scalar("SELECT COUNT(*) FROM RTI_ApplicationInfo_Mst WHERE ResponseDate IS NOT NULL") or 0
        pend_rti = max(0, int(tot_rti) - int(resp_rti))
        bpl_rti = DB.fetch_scalar("SELECT COUNT(*) FROM RTI_ApplicationInfo_Mst WHERE ISNULL(isBPL, 0) = 1") or 0
        appeals = DB.fetch_scalar("SELECT COUNT(*) FROM RTI_Appeal_Mst WHERE ISNULL(isDeleted, 0) = 0") or 0
        spios = DB.fetch_scalar("SELECT COUNT(*) FROM RTI_SPIO_Master") or 0
        tot_fee = DB.fetch_scalar("SELECT ISNULL(SUM(FeeTotalAmount), 0) FROM RTI_ApplicationFee_Dtl") or 0
        yr_rows = DB.fetch_all("""
            SELECT TOP 10 YEAR(ReceivedDate) AS yr, COUNT(*) AS tot,
                   SUM(CASE WHEN ResponseDate IS NOT NULL THEN 1 ELSE 0 END) AS disp
            FROM RTI_ApplicationInfo_Mst
            WHERE ReceivedDate IS NOT NULL
            GROUP BY YEAR(ReceivedDate) ORDER BY yr DESC
        """)
        yr_rows = list(reversed(yr_rows))
        gender_rows = DB.fetch_all("""
            SELECT CASE UPPER(LTRIM(RTRIM(ISNULL(Gender,''))))
                WHEN 'M' THEN 'Male' WHEN 'F' THEN 'Female' ELSE 'Other / Unspecified' END AS g,
                COUNT(*) AS cnt
            FROM RTI_ApplicationInfo_Mst GROUP BY CASE UPPER(LTRIM(RTRIM(ISNULL(Gender,''))))
                WHEN 'M' THEN 'Male' WHEN 'F' THEN 'Female' ELSE 'Other / Unspecified' END
        """)
        place_rows = DB.fetch_all("""
            SELECT TOP 10 LTRIM(RTRIM(ISNULL(NULLIF(Place,''), 'Not Specified'))) AS place_name, COUNT(*) AS cnt
            FROM RTI_ApplicationInfo_Mst GROUP BY Place ORDER BY cnt DESC
        """)
        disp_pct = round((int(resp_rti) / int(tot_rti)) * 100, 1) if tot_rti else 0.0
        ctx = {
            'title': 'RTI Management Dashboard — Applications, Disposal & Fee Analytics',
            'kpis': [
                {'label': 'Total RTI Applications', 'value': f"{int(tot_rti):,}", 'sub': 'All recorded requests', 'color': ''},
                {'label': 'Disposed / Replied', 'value': f"{int(resp_rti):,}", 'sub': f"{disp_pct}% disposal rate", 'color': 'green'},
                {'label': 'Pending Applications', 'value': f"{int(pend_rti):,}", 'sub': 'Awaiting response', 'color': 'amber'},
                {'label': 'First / Second Appeals', 'value': f"{int(appeals):,}", 'sub': 'Active appeals', 'color': 'rose'},
                {'label': 'Designated SPIOs', 'value': f"{int(spios):,}", 'sub': 'Registered officers', 'color': 'teal'},
                {'label': 'RTI Fee Collected', 'value': f"\u20B9{float(tot_fee):,.0f}", 'sub': f"{int(bpl_rti)} BPL exemptions", 'color': 'indigo'},
            ],
            'charts': [
                {
                    'title': 'Year-wise RTI Applications Received vs Disposed', 'type': 'column', 'y_title': 'Applications', 'show_legend': True,
                    'categories': [str(r['yr']) for r in yr_rows],
                    'series': [
                        {'name': 'Received', 'data': [int(r['tot']) for r in yr_rows], 'color': '#2563eb'},
                        {'name': 'Disposed', 'data': [int(r['disp']) for r in yr_rows], 'color': '#16a34a'},
                    ],
                },
                {
                    'title': 'RTI Disposal Status Share', 'type': 'pie',
                    'series': [{'name': 'Applications', 'data': [
                        {'name': 'Disposed', 'y': int(resp_rti), 'color': '#16a34a'},
                        {'name': 'Pending', 'y': int(pend_rti), 'color': '#d97706'},
                    ]}],
                },
                {
                    'title': 'Top Applicant Cities / Places', 'type': 'bar', 'y_title': 'Applications',
                    'categories': [r['place_name'] for r in place_rows],
                    'series': [{'name': 'Applications', 'data': [int(r['cnt']) for r in place_rows], 'color': '#0d9488'}],
                },
                {
                    'title': 'Applicant Gender Distribution', 'type': 'pie',
                    'series': [{'name': 'Applicants', 'data': [{'name': r['g'], 'y': int(r['cnt'])} for r in gender_rows]}],
                },
            ],
            'table_title': 'Year-wise RTI Disposal Summary',
            'table_headers': [
                {'label': 'Year', 'align': 'center'},
                {'label': 'Received', 'align': 'right'},
                {'label': 'Disposed', 'align': 'right'},
                {'label': 'Disposal %', 'align': 'right'},
            ],
            'table_rows': [
                [str(r['yr']), f"{int(r['tot']):,}", f"{int(r['disp']):,}", f"{round((int(r['disp'])/max(1,int(r['tot'])))*100, 1)}%"]
                for r in reversed(yr_rows)
            ],
        }
    else:
        # Agriculture Farm Management Dashboard (88 - AFM_*)
        seed_cnt = DB.fetch_scalar("SELECT COUNT(*) FROM AFM_Seed_Master WHERE ISNULL(isDeleted, 0) = 0") or 0
        seed_bal = DB.fetch_scalar("SELECT ISNULL(SUM(ClosingBal), 0) FROM AFM_Seed_Master WHERE ISNULL(isDeleted, 0) = 0") or 0
        seed_txns = DB.fetch_scalar("SELECT COUNT(*) FROM AFM_SeedRunningStock WHERE ISNULL(IsDeleted, 0) = 0") or 0
        fuel_cnt = DB.fetch_scalar("SELECT COUNT(*) FROM AFM_FuelMaster") or 0
        fuel_txns = DB.fetch_scalar("SELECT COUNT(*) FROM AFM_FuelRunningStock WHERE ISNULL(IsDeleted, 0) = 0") or 0
        cat_cnt = DB.fetch_scalar("SELECT COUNT(*) FROM AFM_SeedCatagory_Master") or 0

        seed_rows = DB.fetch_all("""
            SELECT LTRIM(RTRIM(SeedName)) AS name, ISNULL(OpeningBal, 0) AS op, ISNULL(ClosingBal, 0) AS cl, ISNULL(SeedUnit, '') AS unit
            FROM AFM_Seed_Master WHERE ISNULL(isDeleted, 0) = 0 ORDER BY ClosingBal DESC
        """)
        fuel_rows = DB.fetch_all("""
            SELECT LTRIM(RTRIM(ISNULL(tran_type, 'Txn'))) AS tt,
                   COUNT(*) AS cnt, ISNULL(SUM(InItem), 0) AS qty_in, ISNULL(SUM(OutIem), 0) AS qty_out
            FROM AFM_FuelRunningStock WHERE ISNULL(IsDeleted, 0) = 0
            GROUP BY tran_type
        """)
        ctx = {
            'title': 'Agriculture Farm Management Dashboard — Seed & Fuel Stock Analytics',
            'kpis': [
                {'label': 'Seed Varieties', 'value': f"{int(seed_cnt):,}", 'sub': f"{int(cat_cnt)} categories", 'color': 'green'},
                {'label': 'Seed Closing Stock', 'value': f"{float(seed_bal):,.2f}", 'sub': 'Total stock units', 'color': ''},
                {'label': 'Seed Transactions', 'value': f"{int(seed_txns):,}", 'sub': 'Stock ledger entries', 'color': 'teal'},
                {'label': 'Fuel Items', 'value': f"{int(fuel_cnt):,}", 'sub': 'Configured fuel types', 'color': 'amber'},
                {'label': 'Fuel Transactions', 'value': f"{int(fuel_txns):,}", 'sub': 'Inward / outward entries', 'color': 'indigo'},
            ],
            'charts': [
                {
                    'title': 'Seed Variety Opening vs Closing Balance', 'type': 'column', 'y_title': 'Quantity', 'show_legend': True,
                    'categories': [r['name'] for r in seed_rows],
                    'series': [
                        {'name': 'Opening Bal', 'data': [float(r['op'] or 0) for r in seed_rows], 'color': '#2563eb'},
                        {'name': 'Closing Bal', 'data': [float(r['cl'] or 0) for r in seed_rows], 'color': '#16a34a'},
                    ],
                },
                {
                    'title': 'Fuel Stock Transactions (Inward vs Outward)', 'type': 'column', 'y_title': 'Volume', 'show_legend': True,
                    'categories': [r['tt'] for r in fuel_rows],
                    'series': [
                        {'name': 'Inward', 'data': [float(r['qty_in'] or 0) for r in fuel_rows], 'color': '#0d9488'},
                        {'name': 'Outward', 'data': [float(r['qty_out'] or 0) for r in fuel_rows], 'color': '#d97706'},
                    ],
                },
            ],
            'table_title': 'Seed Master Inventory Summary',
            'table_headers': [
                {'label': 'Seed Name', 'align': 'left'},
                {'label': 'Unit', 'align': 'center'},
                {'label': 'Opening Balance', 'align': 'right'},
                {'label': 'Closing Balance', 'align': 'right'},
            ],
            'table_rows': [
                [r['name'], r['unit'] or '-', f"{float(r['op'] or 0):,.2f}", f"{float(r['cl'] or 0):,.2f}"]
                for r in seed_rows
            ],
        }

    data_cache.set(cache_key, ctx, ttl=120)
    return render_template('main/analytics_dashboard.html', **ctx)


def _prefix_approval_urls(payload):
    """Ensure go_url / url / blank_go_url respect IIS sub-path mount (e.g. /hauerp) without mutating cached dicts."""
    sr = (request.script_root or '').rstrip('/')
    if not sr or not isinstance(payload, dict):
        return payload

    def _p(u):
        if not isinstance(u, str) or not u.startswith('/') or u.startswith('//'):
            return u
        low, slow = u.lower(), sr.lower()
        if low == slow or low.startswith(slow + '/') or low.startswith(slow + '?'):
            return u
        return sr + u

    out = dict(payload)
    if 'blank_go_url' in out:
        out['blank_go_url'] = _p(out['blank_go_url'])
    if isinstance(out.get('items'), list):
        out['items'] = [
            {**it, 'url': _p(it.get('url')), 'go_url': _p(it.get('go_url'))}
            for it in out['items']
        ]
    if isinstance(out.get('rows'), list):
        out['rows'] = [
            {**r, 'go_url': _p(r.get('go_url'))}
            for r in out['rows']
        ]
    return out


@main_bp.route('/api/pending_approvals')
def api_pending_approvals():
    if 'user_id' not in session:
        return jsonify({'error': 'Authentication required'}), 401
    from app.models.approvals import PendingApprovalsModel
    force = (request.args.get('refresh') == '1')
    data = PendingApprovalsModel.get_for_user(
        session['user_id'],
        emp_id=session.get('emp_id'),
        loc_id=session.get('selected_loc'),
        portal_emp_emulated=bool(session.get('portal_emp_emulated')),
        force_refresh=force,
    )
    return jsonify(_prefix_approval_urls(data))


@main_bp.route('/api/pending_approvals/details/<queue_key>')
def api_pending_approvals_details(queue_key):
    if 'user_id' not in session:
        return jsonify({'error': 'Authentication required'}), 401
    from app.models.approvals import PendingApprovalsModel
    data = PendingApprovalsModel.get_queue_details(
        queue_key,
        session['user_id'],
        emp_id=session.get('emp_id'),
        loc_id=session.get('selected_loc'),
        portal_emp_emulated=bool(session.get('portal_emp_emulated')),
    )
    if data.get('error'):
        return jsonify(data), 403
    return jsonify(_prefix_approval_urls(data))


@main_bp.route('/go_approval')
def go_approval():
    """One-click safe jump from Pending Approvals Popup directly into the exact module & pre-filled approval page."""
    if 'user_id' not in session:
        return redirect(url_for('auth.login'))
    mod_id = request.args.get('mod', '').strip()
    nxt = (request.args.get('next') or '/').strip()
    # Strict OWASP open-redirect protection: only allow single-leading-slash relative app paths
    if not nxt.startswith('/') or nxt.startswith('//') or '\\' in nxt or '://' in nxt:
        nxt = url_for('main.index')
    # Preserve the user's currently selected Location (session['selected_loc']) unchanged.
    if mod_id.isdigit():
        session['current_module_id'] = mod_id
        session['ui_mode'] = 'portal' if mod_id == '63' else 'standard'
    return redirect(nxt)


@main_bp.route('/api/admin/online_users')
def api_admin_online_users():
    """Super Admin (hauadmin) real-time endpoint listing all currently logged-in ERP & Student users."""
    if 'user_id' not in session:
        return jsonify({'error': 'Authentication required'}), 401
    from app.security import is_portal_admin, safe_int, safe_str
    if not is_portal_admin(session['user_id']):
        return jsonify({'error': 'Forbidden: Super Admin access required.'}), 403
    from app.models.audit import AuditModel
    hours = safe_int(request.args.get('hours'), 8, 1, 720)
    search = safe_str(request.args.get('q'), 80)
    include_idle = (request.args.get('include_idle', '1') != '0')
    data = AuditModel.get_currently_logged_in(
        hours=hours,
        search=search,
        include_idle=include_idle,
        include_students=True,
        current_track_token=session.get('track_session_id') or '',
    )
    return jsonify(data)


@main_bp.route('/api/admin/force_logout', methods=['POST'])
def api_admin_force_logout():
    """Super Admin (hauadmin) 1-click force-logout of an active ERP or Student session."""
    if 'user_id' not in session:
        return jsonify({'error': 'Authentication required'}), 401
    from app.security import is_portal_admin, safe_int, safe_str
    if not is_portal_admin(session['user_id']):
        return jsonify({'error': 'Forbidden: Super Admin access required.'}), 403
    from app.models.audit import AuditModel, get_client_ip

    payload = request.get_json(silent=True) if request.is_json else request.form
    kind = safe_str((payload or {}).get('kind'), 20).lower() or 'staff'

    if kind == 'student':
        student_id = safe_str((payload or {}).get('student_id'), 25)
        ok = AuditModel.force_logout_student(
            student_id,
            actor_user_id=session['user_id'],
            ip_addr=get_client_ip(request),
            user_agent=request.headers.get('User-Agent', ''),
            loc_id=session.get('selected_loc') or '',
        )
        return jsonify({'ok': bool(ok), 'message': 'Student session terminated.' if ok else 'Student session not found.'})

    session_pk = safe_int((payload or {}).get('session_pk'), 0, 0)
    target_uid = safe_str((payload or {}).get('user_id'), 25)
    # Prevent admin from accidentally terminating their own active session
    cur_tok = (session.get('track_session_id') or '').strip()
    if session_pk and cur_tok:
        own = DB.fetch_one("SELECT usersession FROM Common_UserLoginTrack WHERE pk_sessionid = ?", [session_pk])
        if own and (own.get('usersession') or '').strip() == cur_tok:
            return jsonify({'ok': False, 'message': 'Cannot force-logout your own active session. Use Logout instead.'}), 400
    if not session_pk and target_uid and target_uid == str(session['user_id']):
        return jsonify({'ok': False, 'message': 'Cannot force-logout your own active session. Use Logout instead.'}), 400

    ok = AuditModel.force_logout_session(
        session_pk,
        actor_user_id=session['user_id'],
        ip_addr=get_client_ip(request),
        user_agent=request.headers.get('User-Agent', ''),
        loc_id=session.get('selected_loc') or '',
        target_user_id=target_uid,
    )
    return jsonify({'ok': bool(ok), 'message': 'User session terminated successfully.' if ok else 'Session not found or already inactive.'})


@main_bp.route('/api/admin/clear_stale_sessions', methods=['POST'])
def api_admin_clear_stale_sessions():
    """Super Admin (hauadmin) cleanup of stale/abandoned active=1 flags in Common_UserLoginTrack."""
    if 'user_id' not in session:
        return jsonify({'error': 'Authentication required'}), 401
    from app.security import is_portal_admin, safe_int
    if not is_portal_admin(session['user_id']):
        return jsonify({'error': 'Forbidden: Super Admin access required.'}), 403
    from app.models.audit import AuditModel, get_client_ip
    payload = request.get_json(silent=True) if request.is_json else request.form
    hours = safe_int((payload or {}).get('hours'), 8, 1, 720)
    cleared = AuditModel.clear_stale_sessions(
        hours=hours,
        actor_user_id=session['user_id'],
        ip_addr=get_client_ip(request),
        user_agent=request.headers.get('User-Agent', ''),
        loc_id=session.get('selected_loc') or '',
    )
    return jsonify({'ok': True, 'cleared': int(cleared), 'message': f'Cleared {int(cleared):,} stale/abandoned session record(s).'})


