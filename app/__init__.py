from flask import Flask, session, request, abort, get_flashed_messages
from werkzeug.middleware.proxy_fix import ProxyFix
from urllib.parse import urlsplit, urlunsplit, parse_qsl, urlencode
from datetime import timedelta
import os
import re
import secrets
import hmac
from dotenv import load_dotenv

load_dotenv()

app = Flask(__name__)
secret_key = os.getenv('SECRET_KEY')
if not secret_key:
    raise RuntimeError('SECRET_KEY is required')
app.secret_key = secret_key

# --- HIGH-SCALE STATELESS SIGNED COOKIE SESSIONS (Zero disk I/O, supports 10,000+ concurrent users) ---
app.config['PERMANENT_SESSION_LIFETIME'] = timedelta(hours=8)
app.config['SESSION_COOKIE_NAME'] = os.getenv('SESSION_COOKIE_NAME', 'hau_erp_session')
app.config['SESSION_COOKIE_PATH'] = '/'
app.config['SESSION_COOKIE_HTTPONLY'] = True
app.config['SESSION_COOKIE_SAMESITE'] = 'Lax'
app.config['SESSION_COOKIE_SECURE'] = os.getenv('SESSION_COOKIE_SECURE', 'false').lower() == 'true'
_auto_reload = os.getenv('HAUERP_AUTO_RELOAD', 'true').lower() != 'false'
app.config['TEMPLATES_AUTO_RELOAD'] = _auto_reload
app.jinja_env.auto_reload = _auto_reload
app.config['SEND_FILE_MAX_AGE_DEFAULT'] = 0 if _auto_reload else (86400 * 7)


class SubPathMiddleware:
    """
    Allows CCS HAU ERP to run seamlessly behind IIS ARR at /hauerp (with /hau_erp
    automatically redirecting to /hauerp) while still working at root / on :5012.
    """
    def __init__(self, wsgi_app, prefix='/hauerp', aliases=('/hau_erp',)):
        self.wsgi_app = wsgi_app
        self.prefix = '/' + prefix.strip('/')
        self.prefix_lower = self.prefix.lower()
        self.aliases = tuple('/' + a.strip('/').lower() for a in aliases if a)

    def __call__(self, environ, start_response):
        path = environ.get('PATH_INFO', '') or ''
        path_lower = path.lower()
        qs = environ.get('QUERY_STRING', '')

        # Sanitize malformed/negative pagination query params globally so SQL OFFSET never crashes on edge inputs
        if qs and ('page' in qs.lower()):
            _PAGE_KEYS = {'page', 'page_p', 'page_h', 'page_u', 'per_page'}
            pairs = parse_qsl(qs, keep_blank_values=True)
            changed = False
            cleaned = []
            for k, v in pairs:
                if k in _PAGE_KEYS and v != '':
                    try:
                        iv = int(v)
                        hi = 500 if k == 'per_page' else 100000
                        clamped = max(1, min(iv, hi))
                        if str(clamped) != v:
                            v = str(clamped)
                            changed = True
                    except (TypeError, ValueError):
                        v = '10' if k == 'per_page' else '1'
                        changed = True
                cleaned.append((k, v))
            if changed:
                qs = urlencode(cleaned, doseq=True)
                environ['QUERY_STRING'] = qs

        # Redirect alternate prefix aliases (e.g. /hau_erp -> /hauerp/)
        for alias in self.aliases:
            if path_lower == alias or path_lower.startswith(alias + '/'):
                rest = path[len(alias):]
                target = self.prefix + (rest if rest.startswith('/') else '/' + rest)
                if qs:
                    target = f"{target}?{qs}"
                start_response('302 Found', [('Location', target), ('Content-Length', '0')])
                return [b'']

        # Normalize /hauerp -> /hauerp/
        if path_lower == self.prefix_lower:
            target = self.prefix + '/'
            if qs:
                target = f"{target}?{qs}"
            start_response('301 Moved Permanently', [('Location', target), ('Content-Length', '0')])
            return [b'']

        # Mount at /hauerp/... by setting SCRIPT_NAME and stripping prefix from PATH_INFO
        if path_lower.startswith(self.prefix_lower + '/'):
            environ['SCRIPT_NAME'] = self.prefix
            environ['PATH_INFO'] = path[len(self.prefix):] or '/'
            return self.wsgi_app(environ, start_response)

        # Optional explicit proxy header support (X-Script-Name)
        hdr_prefix = (environ.get('HTTP_X_SCRIPT_NAME') or '').strip().rstrip('/')
        if hdr_prefix and hdr_prefix.startswith('/'):
            environ['SCRIPT_NAME'] = hdr_prefix

        return self.wsgi_app(environ, start_response)


# Trust 1 reverse proxy hop (IIS ARR) for real client IP/scheme/host, wrapped by /hauerp sub-path mounter
app.wsgi_app = SubPathMiddleware(
    ProxyFix(app.wsgi_app, x_for=1, x_proto=1, x_host=1, x_prefix=0),
    prefix=os.getenv('APP_PREFIX', '/hauerp'),
    aliases=('/hau_erp',),
)

# Import and Register Blueprints
from app.blueprints.auth import auth_bp
from app.blueprints.main import main_bp
from app.blueprints.hrms import hrms_bp
from app.blueprints.leave import leave_bp
from app.blueprints.establishment import establishment_bp
from app.blueprints.payroll import payroll_bp
from app.blueprints.umm import umm_bp
from app.blueprints.academics import academics_bp
from app.blueprints.academics_mgmt import academics_mgmt_bp
from app.blueprints.course_allocation import course_allocation_bp
from app.blueprints.academics_reports import academics_reports_bp
from app.blueprints.examination import examination_bp
from app.blueprints.student_portal import student_portal_bp
from app.blueprints.student_attendance import attendance_bp
from app.blueprints.fee_management import fee_bp
from app.blueprints.preadmission import preadmission_bp
from app.blueprints.sar_admin import sar_admin_bp
from app.blueprints.bill_tracking import bill_tracking_bp
from app.blueprints.budget_management import budget_bp
from app.blueprints.financial_accounts import accounts_bp
from app.blueprints.pension import pension_bp
from app.blueprints.pf import pf_bp
from app.blueprints.pre_examination import pre_exam_bp
from app.blueprints.research import research_bp
from app.blueprints.tax_management import tax_bp
from app.blueprints.rti import rti_bp
from app.blueprints.farm_management import farm_bp
from app.blueprints.smart_desk import smart_desk_bp

app.register_blueprint(auth_bp, url_prefix='/auth')
app.register_blueprint(main_bp) # Main remains at root
app.register_blueprint(hrms_bp, url_prefix='/hrms')
app.register_blueprint(leave_bp, url_prefix='/leave')
app.register_blueprint(establishment_bp, url_prefix='/establishment')
app.register_blueprint(payroll_bp, url_prefix='/payroll')
app.register_blueprint(umm_bp, url_prefix='/umm')
app.register_blueprint(academics_bp, url_prefix='/academics')
app.register_blueprint(academics_mgmt_bp, url_prefix='/academics')
app.register_blueprint(course_allocation_bp, url_prefix='/academics')
app.register_blueprint(academics_reports_bp, url_prefix='/academics')
app.register_blueprint(examination_bp, url_prefix='/examination')
app.register_blueprint(student_portal_bp, url_prefix='/student')
app.register_blueprint(attendance_bp, url_prefix='/attendance')
app.register_blueprint(fee_bp, url_prefix='/fee')
app.register_blueprint(preadmission_bp, url_prefix='/preadmission')
app.register_blueprint(sar_admin_bp, url_prefix='/sar_admin')
app.register_blueprint(bill_tracking_bp, url_prefix='/bill_tracking')
app.register_blueprint(budget_bp, url_prefix='/budget')
app.register_blueprint(accounts_bp, url_prefix='/accounts')
app.register_blueprint(pension_bp, url_prefix='/pension')
app.register_blueprint(pf_bp, url_prefix='/pf')
app.register_blueprint(pre_exam_bp, url_prefix='/pre_exam')
app.register_blueprint(research_bp, url_prefix='/research')
app.register_blueprint(tax_bp, url_prefix='/tax')
app.register_blueprint(rti_bp, url_prefix='/rti')
app.register_blueprint(farm_bp, url_prefix='/farm')
app.register_blueprint(smart_desk_bp)


# Global context processor for persistent navigation
from app.db import DB, teardown_db
from app.models import NavModel
from app.utils import get_page_url
from flask import url_for

app.teardown_appcontext(teardown_db)

@app.before_request
def csrf_init():
    if (request.path or '').startswith('/static/'):
        return None
    if '_csrf_token' not in session:
        session['_csrf_token'] = secrets.token_urlsafe(32)
        session.modified = True

@app.before_request
def normalize_double_prefixed_paths():
    # Backward-compat for mistakenly generated URLs like /umm/umm/...
    # Normalize to /umm/... so users don't see blank pages or template errors.
    p = request.path or ''
    if p.startswith('/static/'):
        return None
    from flask import redirect
    for seg in ('umm', 'establishment', 'hrms', 'leave', 'payroll', 'academics', 'examination', 'attendance', 'fee', 'preadmission', 'sar_admin', 'bill_tracking', 'budget', 'accounts', 'pension', 'pf', 'pre_exam', 'research', 'tax', 'rti', 'farm', 'auth'):
        double = f"/{seg}/{seg}/"
        if p.startswith(double):
            return redirect(p.replace(double, f"/{seg}/", 1), code=302)
    return None

@app.before_request
def enforce_revoked_session():
    p = request.path or ''
    if p.startswith('/static/'):
        return None
    uid = session.get('user_id')
    tok = session.get('track_session_id')
    if uid:
        from app.models.audit import AuditModel, get_client_ip
        if AuditModel.is_session_revoked(tok, user_id=uid):
            from flask import flash, redirect, url_for
            session.clear()
            flash('Your session was ended by an administrator. Please log in again.', 'warning')
            return redirect(url_for('auth.login'))
        # Lightweight O(1) in-memory heartbeat (zero DB writes, zero schema changes)
        is_bg_poll = (
            request.headers.get('X-Silent-Poll') == '1'
            or request.headers.get('X-Silent-Fetch') == '1'
            or p in ('/api/pending_approvals', '/api/admin/online_users', '/api/pending_leaves_count')
        )
        AuditModel.touch_activity(
            user_id=uid,
            track_session_id=tok or '',
            loginname=session.get('login_name') or '',
            full_name=session.get('user_name') or '',
            role=session.get('role') or '',
            loc_id=session.get('selected_loc') or '',
            ip_addr=get_client_ip(request),
            user_agent=request.headers.get('User-Agent', ''),
            path=p,
            is_poll=is_bg_poll,
        )
    sid = session.get('student_id')
    if sid and p.startswith('/student'):
        from app.models.audit import AuditModel, get_client_ip
        if AuditModel.is_student_revoked(sid, session.get('student_login_nonce')):
            from flask import flash, redirect, url_for
            for k in ('student_id', 'student_name', 'student_enrollment', 'student_photo', 'student_has_photo', 'student_login_nonce', 'student_ulogid', 'last_login', 'current_login'):
                session.pop(k, None)
            flash('Your student portal session was ended by an administrator. Please log in again.', 'warning')
            return redirect(url_for('student_portal.login'))
        AuditModel.touch_student_activity(
            student_id=sid,
            enrollment=session.get('student_enrollment') or '',
            full_name=session.get('student_name') or '',
            ip_addr=get_client_ip(request),
            user_agent=request.headers.get('User-Agent', ''),
            path=p,
            ulog_id=session.get('student_ulogid'),
        )
    return None

@app.before_request
def csrf_protect():

    if request.method in ('POST', 'PUT', 'PATCH', 'DELETE'):
        # Skip only if explicitly exempted.
        if getattr(request.endpoint and app.view_functions.get(request.endpoint), '_csrf_exempt', False):
            return None
        
        token = session.get('_csrf_token')
        submitted = request.form.get('_csrf_token') or request.headers.get('X-CSRF-Token') or request.headers.get('X-CSRFToken')
        
        if not token or not submitted or not hmac.compare_digest(str(token), str(submitted)):
            # On login pages (e.g. stale restored browser tab, Back button, or logout in another tab),
            # strictly reject the unverified POST but recover gracefully by refreshing the login form
            # instead of stranding the user on a raw 400 Bad Request page.
            if request.endpoint in ('auth.login', 'student_portal.login'):
                from flask import flash, redirect, url_for
                session['_csrf_token'] = secrets.token_urlsafe(32)
                session['splash_shown'] = True
                session.modified = True
                flash('Your login page session refreshed (stale tab or expired session). Please enter your credentials and try again.', 'warning')
                return redirect(url_for(request.endpoint))
            if app.debug:
                abort(400, description=f"CSRF Error: Session Token {'Missing' if not token else 'Present'}, Submitted Token {'Missing' if not submitted else 'Present'}. Please refresh the page.")
            abort(400, description="Invalid or missing CSRF token. Please refresh the page and try again.")


@app.errorhandler(403)
def handle_forbidden(err):
    """Display a clean Access Denied pop-up instead of a bare 403 page across all ERP modules."""
    from flask import flash, jsonify, redirect, url_for
    desc = getattr(err, 'description', None)
    if not desc or str(desc).startswith('You don\'t have the permission'):
        msg = 'Access Denied: You do not have permission to perform this activity at this location.'
    else:
        msg = str(desc)
    is_api = (
        '/api/' in (request.path or '')
        or request.is_json
        or request.headers.get('X-Requested-With') == 'XMLHttpRequest'
        or request.accept_mimetypes.best == 'application/json'
    )
    if is_api:
        return jsonify({'error': msg, 'perm_denied': True}), 403
    if 'user_id' not in session:
        return redirect(url_for('auth.login'))
    flash(msg, 'perm_denied')
    return redirect(url_for('main.index'))

import gzip

_COMPRESSIBLE_MIMES = (
    'text/html', 'text/css', 'text/plain', 'text/javascript',
    'application/javascript', 'application/json', 'image/svg+xml',
)

_SUBPATH_REGEX_CACHE = {}


def _get_subpath_patterns(script_root):
    sr = script_root.rstrip('/')
    cached = _SUBPATH_REGEX_CACHE.get(sr)
    if cached is not None:
        return cached
    esc = re.escape(sr.lstrip('/'))
    # Guard (evaluated right AFTER the leading "/"): skip "//..." and already-prefixed "<prefix>" boundary
    guard = rf'(?!/)(?!{esc}(?:[/?#"\'\)\s`]|$))'
    attr_re = re.compile(
        rf'''(\b(?:href|src|action|formaction|data-url|data-href)\s*=\s*)(["'])(/{guard})''',
        re.IGNORECASE,
    )
    css_url_re = re.compile(
        rf'''(url\(\s*)(["']?)(/{guard})''',
        re.IGNORECASE,
    )
    js_nav_re = re.compile(
        rf'''(\b(?:(?:window\.)?location(?:\.href)?\s*=\s*|(?:window\.)?location\.(?:assign|replace)\(\s*|window\.open\(\s*|this\.src\s*=\s*))(["'`])(/{guard})''',
        re.IGNORECASE,
    )
    patterns = (attr_re, css_url_re, js_nav_re)
    _SUBPATH_REGEX_CACHE[sr] = patterns
    return patterns


def _rewrite_response_for_subpath(response):
    """When mounted under a sub-path (e.g. /hauerp via IIS), ensure redirects and root-relative HTML links stay prefixed."""
    sr = (request.script_root or '').rstrip('/')
    if not sr:
        return response

    sr_low = sr.lower()

    # 1. Rewrite 3xx Location headers (both relative /... and localhost/same-host absolute URLs)
    if 300 <= response.status_code < 400:
        loc = response.headers.get('Location')
        if loc:
            loc_low = loc.lower()
            if loc.startswith('/') and not loc.startswith('//'):
                if not (loc_low == sr_low or loc_low.startswith(sr_low + '/') or loc_low.startswith(sr_low + '?')):
                    response.headers['Location'] = sr + loc
            elif loc_low.startswith(('http://', 'https://')):
                sp = urlsplit(loc)
                req_host = (request.host or '').lower()
                if sp.netloc.lower() in (req_host, '127.0.0.1:5012', 'localhost:5012'):
                    p = sp.path or '/'
                    p_low = p.lower()
                    if not (p_low == sr_low or p_low.startswith(sr_low + '/')):
                        p = sr + (p if p.startswith('/') else '/' + p)
                    # Emit clean relative Location so IIS ARR never leaks internal 127.0.0.1:5012 host
                    rel = p + (f'?{sp.query}' if sp.query else '') + (f'#{sp.fragment}' if sp.fragment else '')
                    response.headers['Location'] = rel

    # 2. Rewrite hardcoded root-relative URLs in uncompressed HTML responses
    if (
        response.status_code < 500
        and not response.direct_passthrough
        and 'Content-Encoding' not in response.headers
        and (response.mimetype or '').startswith('text/html')
    ):
        try:
            html = response.get_data(as_text=True)
        except Exception:
            return response
        if html:
            attr_re, css_url_re, js_nav_re = _get_subpath_patterns(sr)
            new_html = attr_re.sub(lambda m: m.group(1) + m.group(2) + sr + m.group(3), html)
            new_html = css_url_re.sub(lambda m: m.group(1) + m.group(2) + sr + m.group(3), new_html)
            new_html = js_nav_re.sub(lambda m: m.group(1) + m.group(2) + sr + m.group(3), new_html)
            if new_html != html:
                response.set_data(new_html)
    return response

@app.after_request
def record_global_audit_trail(response):
    """Automatically log every authenticated state-changing action across all ERP modules to AuditTrial."""
    try:
        if (
            request.method in ('POST', 'PUT', 'PATCH', 'DELETE')
            and session.get('user_id')
            and response.status_code < 500
        ):
            ep = request.endpoint or ''
            if ep not in ('auth.login', 'auth.logout', 'static'):
                from app.models.audit import (
                    AuditModel, get_client_ip, infer_primary_key,
                    parse_browser_version, sanitize_audit_payload,
                )
                act = (request.form.get('action') or '').strip().upper()
                if not act:
                    if 'delete' in (request.path or '').lower() or request.form.get('delete_id'):
                        act = 'DELETE'
                    elif request.form.get('edit_id'):
                        act = 'UPDATE'
                    else:
                        act = 'SAVE'
                if act != 'RESET':
                    AuditModel.log_action(
                        user_id=session.get('user_id'),
                        formname=f"{ep or request.path} ({request.path})"[:150],
                        action=act[:30],
                        ip_addr=get_client_ip(request),
                        browser=parse_browser_version(request.headers.get('User-Agent', '')),
                        primarykey=infer_primary_key(request.form, request.view_args),
                        tablename='',
                        details=sanitize_audit_payload(request.form),
                        loc_id=session.get('selected_loc') or '',
                    )
                    try:
                        from app.models.approvals import PendingApprovalsModel
                        PendingApprovalsModel.invalidate_user_cache(session.get('user_id'))
                    except Exception:
                        pass
    except Exception:
        pass
    return response


@app.after_request
def set_owasp_security_headers(response):
    from app.security import apply_owasp_headers
    path = request.path or ''
    response = _rewrite_response_for_subpath(response)
    response = apply_owasp_headers(response, path)

    # Browser caching for static assets (CSS/JS/SVG/icons) so 10,000+ users don't re-fetch them
    if path.startswith('/static/') and response.status_code == 200:
        response.headers['Cache-Control'] = 'public, max-age=604800'

    # Fast Gzip compression (~80-88% bandwidth reduction on HTML/JSON/CSS/SVG)
    if (
        response.status_code == 200
        and not response.direct_passthrough
        and 'Content-Encoding' not in response.headers
        and 'gzip' in (request.headers.get('Accept-Encoding') or '').lower()
        and any((response.mimetype or '').startswith(m) for m in _COMPRESSIBLE_MIMES)
    ):
        data = response.get_data()
        if len(data) >= 1024:
            gz = gzip.compress(data, compresslevel=5)
            response.set_data(gz)
            response.headers['Content-Encoding'] = 'gzip'
            response.headers['Content-Length'] = str(len(gz))
            vary = response.headers.get('Vary')
            if not vary:
                response.headers['Vary'] = 'Accept-Encoding'
            elif 'accept-encoding' not in vary.lower():
                response.headers['Vary'] = vary + ', Accept-Encoding'
    return response

@app.context_processor
def inject_csrf_token():
    return {'csrf_token': session.get('_csrf_token')}

@app.context_processor
def inject_navigation():
    # Skip for static assets
    if request.path.startswith('/static'):
        return {}
    
    from app.blueprints.academics import ACADEMIC_MENU_CONFIG
    from app.blueprints.umm import UMM_MENU_CONFIG
    from app.utils import get_page_url, PAGE_URL_MAPPING

    NAV_CACHE_VERSION = '2026-12-30-rights-v5'

    # Template context variables
    ctx = {
        'menu': {},
        'current_mod': None,
        'current_mod_icon': None,
        'announcements': [],
        'pending_leaves_count': 0,
        'pending_adj_count': 0,
        'assigned_modules': [],
        'current_mod_id': session.get('current_module_id'),
        'get_page_url': get_page_url,
        'processed_academic_menu': [],
        'processed_umm_menu': [],
        'academic_tabs': [],
        'umm_tabs': [],
        'academic_breadcrumb': [],
        'umm_breadcrumb': [],
        'module_tabs': [],
        'module_breadcrumb': [],
        'module_tab_group': '',
        # Default so templates never crash if a route forgets to pass pagination
        'pagination': {'page': 1, 'per_page': 10, 'total': 0, 'total_pages': 1, 'has_prev': False, 'has_next': False}
    }

    module_icon_map = {
        'Admission & Academics': 'modules/admission_academics.svg',
        'Agriculture Farm Management': 'modules/agriculture_farm_management.svg',
        'Bill Tracking': 'modules/bill_tracking.svg',
        'Budget Management': 'modules/budget_management.svg',
        'Employee Portal': 'modules/employee_portal.svg',
        'Establishment': 'modules/establishment.svg',
        'Examination & Results': 'modules/examination_results.svg',
        'Fee Management': 'modules/fee_management.svg',
        'Financial Accounts': 'modules/financial_accounts.svg',
        'Fodder Research Management': 'modules/fodder_research_management.svg',
        'GPF': 'modules/gpf.svg',
        'HRMS': 'modules/hrms.svg',
        'Leave Management': 'modules/leave_management.svg',
        'Pension Management': 'modules/pension_management.svg',
        'PF': 'modules/pf.svg',
        'Pre-Examination': 'modules/pre_examination.svg',
        'PreAdmission': 'modules/preadmission.svg',
        'Research': 'modules/research.svg',
        'RTI': 'modules/rti.svg',
        'SAR Module': 'modules/sar_module.svg',
        'Student Attendance': 'modules/student_attendance.svg',
        'Tax Management': 'modules/tax_management.svg',
        'User Management': 'modules/user_management.svg'
    }

    def _norm(s):
        # Case-insensitive normalization for caption matching between DB and menu configs.
        txt = " ".join(str(s or "").strip().split()).lower()
        for suf in (' [report]', ' [a]'):
            if txt.endswith(suf):
                txt = txt[:-len(suf)].strip()
        return txt

    if 'user_id' not in session:
        return ctx
    
    user_id = session['user_id']
    emp_id = session.get('emp_id')
    selected_loc = session.get('selected_loc')
    current_mod_id = ctx['current_mod_id']
    
    if not selected_loc:
        return ctx

    from app.cache import auth_cache, data_cache, cached_call

    # Fetch user page rights from fast in-memory auth_cache (avoids 50KB session file I/O per click!)
    all_rights = NavModel.get_user_page_rights(user_id, selected_loc)
    # Clean up legacy oversized session key if present
    if 'current_user_rights' in session:
        session.pop('current_user_rights', None)

    if current_mod_id and str(current_mod_id).isdigit():
        ctx['current_mod'] = cached_call(
            auth_cache,
            ('module_row', str(current_mod_id)),
            300.0,
            lambda: DB.fetch_one("SELECT pk_moduleId, modulename FROM UM_Module_Mst WHERE pk_moduleId = ?", [current_mod_id]),
        )
        if ctx['current_mod']:
            m_name = ctx['current_mod']['modulename'].strip()
            for key, icon in module_icon_map.items():
                if m_name.lower() == key.lower():
                    ctx['current_mod_icon'] = icon
                    break
            if not ctx['current_mod_icon']:
                for key, icon in module_icon_map.items():
                    if key.lower() in m_name.lower() or m_name.lower() in key.lower():
                        ctx['current_mod_icon'] = icon
                        break

    ctx['assigned_modules'] = NavModel.get_user_modules(user_id, selected_loc)
    loc_row = cached_call(
        auth_cache,
        ('loc_name', str(selected_loc)),
        300.0,
        lambda: DB.fetch_one("SELECT locname FROM Location_Mst WHERE pk_locid = ?", [str(selected_loc)]),
    )
    ctx['current_loc_name'] = (loc_row.get('locname') if loc_row else None) or session.get('campus') or 'COBS&H, Hisar'

    # MENU ENGINE (Cached per user + location + module in auth_cache for instant form loading)
    menu = {}
    if current_mod_id:
        def _build_menu_for_mod():
            def build_configured_menu(config, all_rights, mod_id_filter=None):
                is_super = NavModel._is_super_admin(user_id)
                eff_mod_filter = str(mod_id_filter) if mod_id_filter is not None else (str(current_mod_id) if current_mod_id else None)
                if eff_mod_filter:
                    allowed_pages = {
                        r['PageName'] for r in all_rights
                        if r.get('AllowView') and str(r.get('fk_moduleId')) == eff_mod_filter
                    }
                else:
                    allowed_pages = {r['PageName'] for r in all_rights if r.get('AllowView')}
                allowed_pages_norm = {_norm(p) for p in allowed_pages}
                built_menu = {}
                for main_cat, subs in config.items():
                    cat_obj = {'subs': [], 'pages': []}
                    for sub_cat, sub_subs in subs.items():
                        if isinstance(sub_subs, list):
                            visible_pages = []
                            for p in sub_subs:
                                if is_super or _norm(p) in allowed_pages_norm:
                                    visible_pages.append({'name': p, 'url': get_page_url(p)})
                            if visible_pages:
                                if sub_cat == 'Main Menu':
                                    cat_obj['pages'].extend(visible_pages)
                                else:
                                    cat_obj['subs'].append({
                                        'name': sub_cat,
                                        'url': visible_pages[0]['url'],
                                        'pages': visible_pages
                                    })
                        elif isinstance(sub_subs, dict):
                            for folder_name, pages in sub_subs.items():
                                visible_pages = []
                                for p in pages:
                                    if is_super or _norm(p) in allowed_pages_norm:
                                        visible_pages.append({'name': p, 'url': get_page_url(p)})
                                if visible_pages:
                                    if _norm(folder_name) == _norm(main_cat) or _norm(folder_name) == 'main menu':
                                        cat_obj['pages'].extend(visible_pages)
                                    else:
                                        cat_obj['subs'].append({
                                            'name': folder_name,
                                            'url': visible_pages[0]['url'],
                                            'pages': visible_pages
                                        })
                    if cat_obj['subs'] or cat_obj['pages']:
                        built_menu[main_cat] = cat_obj
                return built_menu

            if str(current_mod_id) == '30':
                return {}
            elif str(current_mod_id) == '55':
                from app.blueprints.academics import ACADEMIC_MENU_CONFIG
                return build_configured_menu(ACADEMIC_MENU_CONFIG, all_rights)
            elif str(current_mod_id) == '56':
                from app.blueprints.examination import EXAMINATION_MENU_CONFIG
                return build_configured_menu(EXAMINATION_MENU_CONFIG, all_rights)
            elif str(current_mod_id) == '75':
                from app.blueprints.leave import LEAVE_MENU_CONFIG
                return build_configured_menu(LEAVE_MENU_CONFIG, all_rights)
            elif str(current_mod_id) == '63':
                from app.blueprints.auth import PORTAL_MENU_CONFIG
                return build_configured_menu(PORTAL_MENU_CONFIG, all_rights, mod_id_filter='63')
            elif str(current_mod_id) == '74':
                from app.blueprints.student_attendance import ATTENDANCE_MENU_CONFIG
                return build_configured_menu(ATTENDANCE_MENU_CONFIG, all_rights)
            elif str(current_mod_id) == '64':
                from app.blueprints.fee_management import FEE_MENU_CONFIG
                return build_configured_menu(FEE_MENU_CONFIG, all_rights)
            elif str(current_mod_id) == '13':
                from app.blueprints.payroll import HRMS_MENU_CONFIG
                return build_configured_menu(HRMS_MENU_CONFIG, all_rights)
            elif str(current_mod_id) == '84':
                from app.blueprints.preadmission import PREADMISSION_MENU_CONFIG
                return build_configured_menu(PREADMISSION_MENU_CONFIG, all_rights)
            elif str(current_mod_id) == '81':
                from app.blueprints.sar_admin import SAR_ADMIN_MENU_CONFIG
                return build_configured_menu(SAR_ADMIN_MENU_CONFIG, all_rights)
            elif str(current_mod_id) == '82':
                from app.blueprints.bill_tracking import BILL_TRACKING_MENU_CONFIG
                return build_configured_menu(BILL_TRACKING_MENU_CONFIG, all_rights)
            elif str(current_mod_id) == '47':
                from app.blueprints.budget_management import BUDGET_MENU_CONFIG
                return build_configured_menu(BUDGET_MENU_CONFIG, all_rights)
            elif str(current_mod_id) == '14':
                from app.blueprints.financial_accounts import ACCOUNTS_MENU_CONFIG
                return build_configured_menu(ACCOUNTS_MENU_CONFIG, all_rights)
            elif str(current_mod_id) == '76':
                from app.blueprints.pension import PENSION_MENU_CONFIG
                return build_configured_menu(PENSION_MENU_CONFIG, all_rights)
            elif str(current_mod_id) == '87':
                from app.blueprints.pf import PF_MENU_CONFIG
                return build_configured_menu(PF_MENU_CONFIG, all_rights)
            elif str(current_mod_id) == '86':
                from app.blueprints.pre_examination import PRE_EXAM_MENU_CONFIG
                return build_configured_menu(PRE_EXAM_MENU_CONFIG, all_rights)
            elif str(current_mod_id) == '59':
                from app.blueprints.research import RESEARCH_MENU_CONFIG
                return build_configured_menu(RESEARCH_MENU_CONFIG, all_rights)
            elif str(current_mod_id) == '73':
                from app.blueprints.tax_management import TAX_MENU_CONFIG
                return build_configured_menu(TAX_MENU_CONFIG, all_rights)
            elif str(current_mod_id) == '85':
                from app.blueprints.rti import RTI_MENU_CONFIG
                return build_configured_menu(RTI_MENU_CONFIG, all_rights)
            elif str(current_mod_id) == '88':
                from app.blueprints.farm_management import FARM_MENU_CONFIG
                return build_configured_menu(FARM_MENU_CONFIG, all_rights)
            else:
                all_pages = [dict(r) for r in all_rights if str(r['fk_moduleId']) == str(current_mod_id) and r['AllowView']]
                for p in all_pages:
                    p['pk_webpageId'] = str(p['pk_webpageId'])
                    p['parentId'] = str(p['parentId']) if p['parentId'] is not None and str(p['parentId']) != 'None' else '0'
                pages_by_parent = {}
                for p in all_pages:
                    pages_by_parent.setdefault(p['parentId'], []).append(p)

                def build_recursive(pid):
                    node = {'pages': [], 'subs': []}
                    for p in pages_by_parent.get(pid, []):
                        if p['pk_webpageId'] in pages_by_parent:
                            child_node = build_recursive(p['pk_webpageId'])
                            node['subs'].append({'name': p['PageName'], 'pages': child_node['pages'], 'subs': child_node['subs']})
                        else:
                            page_name = p.get('PageName')
                            node['pages'].append({'name': page_name, 'url': get_page_url(page_name)})
                    return node

                root = build_recursive('0')
                m_out = {}
                for sub in root['subs']:
                    m_out[sub['name']] = {'pages': sub['pages'], 'subs': sub['subs']}
                if root['pages']:
                    m_out['General'] = {'pages': root['pages'], 'subs': []}
                return m_out

        script_root_key = (request.script_root or '').rstrip('/')
        menu = cached_call(
            auth_cache,
            ('built_menu', NAV_CACHE_VERSION, script_root_key, str(user_id), str(selected_loc), str(current_mod_id)),
            180.0,
            _build_menu_for_mod,
        )

    ctx['menu'] = menu

    # Only compute leave notification badges on Employee Portal / Leave module, cached with instant write invalidation
    if emp_id and (session.get('ui_mode') == 'portal' or str(current_mod_id) in ('63', '75')):
        def _load_leave_counts():
            pl = DB.fetch_scalar(
                "SELECT COUNT(*) FROM SAL_Leave_Request_Mst WHERE fk_reportingto = ? AND leavestatus = 'S' AND ISNULL(iscancelled, 'N') = 'N'",
                [emp_id]
            ) or 0
            try:
                pa = DB.fetch_scalar(
                    "SELECT COUNT(*) FROM SAL_LeaveAdjustmentRequest_Mst WHERE fk_reportingto = ? AND leaveadjstatus = 'S' AND ISNULL(iscancelled, 'N') = 'N'",
                    [emp_id]
                ) or 0
            except Exception:
                pa = 0
            return (pl, pa)
        ctx['pending_leaves_count'], ctx['pending_adj_count'] = cached_call(
            data_cache, ('pending_leave_counts', str(emp_id)), 30.0, _load_leave_counts
        )

    # BREADCRUMBS & TABS LOGIC (Calculated on every request)
    ctx['academic_breadcrumb'] = []
    ctx['academic_tabs'] = []
    ctx['processed_academic_menu'] = []
    ctx['umm_tabs'] = []
    ctx['establishment_tabs'] = []
    ctx['processed_establishment_menu'] = []
    ctx['establishment_breadcrumb'] = []
    ctx['leave_tabs'] = []
    ctx['processed_leave_menu'] = []
    ctx['leave_breadcrumb'] = []
    
    allowed_pages = {r['PageName'] for r in all_rights if r['AllowView']}
    allowed_pages_norm = {_norm(p) for p in allowed_pages}
    
    current_page = None
    if request.endpoint:
        # Reverse lookup from PAGE_URL_MAPPING
        for p_name, endpoint in PAGE_URL_MAPPING.items():
            if endpoint == request.endpoint:
                if endpoint == 'academics.generic_page_handler':
                    if request.view_args.get('page_name') == p_name:
                        current_page = p_name
                        break
                else:
                    current_page = p_name
                    break
        
        if not current_page and 'generic_page_handler' in request.endpoint:
            current_page = request.view_args.get('page_name')

        # Disambiguate pages that share the same caption across modules.
        if str(session.get('current_module_id')) == '30':
            umm_ep_map = {
                'umm.department_master': 'Department Master',
                'umm.designation_master': 'Designation Master',
                'umm.class_master': 'Class Master',
                'umm.section_master': 'Section Master',
                'umm.religion_master': 'Religion Master',
                'umm.database_backup': 'Database Backup',
                'umm.password_policies': 'Password Policies',
                'umm.scheme_master': 'Scheme Master',
                'umm.user_location_scheme_map': 'User Location Scheme Map',
                'umm.financial_year_master': 'Financial Year Master',
                'umm.change_financial_year': 'Change Financial Year',
                'umm.user_track': 'User Wise Log',
            }
            if request.endpoint in umm_ep_map:
                current_page = umm_ep_map[request.endpoint]
        elif request.endpoint == 'umm.department_master':
            current_page = 'Department Master'
        
        # Establishment specific disambiguation
        if str(session.get('current_module_id')) == '72':
            mapping = {
                'establishment.category_master': 'Category Master',
                'establishment.religion_master': 'Religion Master',
                'establishment.class_master': 'Class Master',
                'establishment.section_master': 'Section Master',
                'establishment.department_master': 'Department Master',
                'establishment.designation_master': 'Designation Master',
                'establishment.marital_status_master': 'Marital Status Master',
                'establishment.fund_sponsor_master': 'Funds Sponsor Master',
                'establishment.exam_type_master': 'ExamType Master',
                'establishment.designation_category_master': 'Designation Category',
                'establishment.city_category_master': 'City-Category Master'
            }
            if request.endpoint in mapping:
                current_page = mapping[request.endpoint]

    # Provide per-page permission info to templates (for UI control)
    ctx['perm'] = NavModel.check_permission(user_id, selected_loc, current_page) if current_page else None

    # Expose for templates/partials
    ctx['current_page'] = current_page
    ctx['allowed_pages'] = allowed_pages
    ctx['all_rights'] = all_rights

    # Build Top Menu AND Detect Active Tab Group
    if str(current_mod_id) in ['30', '55', '72', '75']:
        is_super = NavModel._is_super_admin(user_id)
        if str(current_mod_id) == '30':
            config = UMM_MENU_CONFIG
            processed_menu_key = 'processed_umm_menu'
            tabs_key = 'umm_tabs'
            breadcrumb_key = 'umm_breadcrumb'
        elif str(current_mod_id) == '55':
            config = ACADEMIC_MENU_CONFIG
            processed_menu_key = 'processed_academic_menu'
            tabs_key = 'academic_tabs'
            breadcrumb_key = 'academic_breadcrumb'
        elif str(current_mod_id) == '75':
            from app.blueprints.leave import LEAVE_MENU_CONFIG
            config = LEAVE_MENU_CONFIG
            processed_menu_key = 'processed_leave_menu'
            tabs_key = 'leave_tabs'
            breadcrumb_key = 'leave_breadcrumb'
        else: # 72
            from app.blueprints.establishment import ESTABLISHMENT_MENU_CONFIG
            config = ESTABLISHMENT_MENU_CONFIG
            processed_menu_key = 'processed_establishment_menu'
            tabs_key = 'establishment_tabs'
            breadcrumb_key = 'establishment_breadcrumb'
        
        ctx[processed_menu_key] = []
        ctx[tabs_key] = []
        ctx[breadcrumb_key] = []

        for cat, subs in config.items():
            cat_item = {'name': cat, 'subs': [], 'pages': []}
            
            if isinstance(subs, list):
                # Flat list of pages directly under Category
                for p in subs:
                    norm_p = _norm(p)
                    if is_super or norm_p in allowed_pages_norm:
                        p_url = get_page_url(p)
                        is_active = (current_page == p)
                        if is_active:
                            ctx[breadcrumb_key] = [cat, p]
                        cat_item['pages'].append({'name': p, 'url': p_url})
            elif isinstance(subs, dict):
                # Standard Nested structure
                for sub_cat, folders in subs.items():
                    sub_item = {'name': sub_cat, 'subs': []}
                    for folder, pages in folders.items():
                        folder_pages = []
                        is_active_folder = False
                        for p in pages:
                            norm_p = _norm(p)
                            if is_super or norm_p in allowed_pages_norm:
                                p_url = get_page_url(p)
                                folder_pages.append({'name': p, 'url': p_url})
                                
                                is_active = (current_page == p)
                                if not is_active and str(current_mod_id) == '30' and p == 'Department Master (UMM)' and current_page == 'Department Master':
                                    is_active = True
                                    
                                if is_active:
                                    is_active_folder = True
                                    ctx[breadcrumb_key] = [cat, sub_cat, folder, p]
                        
                        if folder_pages:
                            # On live Admission & Academics (MID=55), clicking the 3rd-level folder
                            # (e.g. Admission Masters Management) opens its first tab directly and
                            # shows all sibling screens in the top tabbed bar (no 4th-level flyout).
                            sub_item['subs'].append({
                                'name': folder,
                                'url': folder_pages[0]['url'],
                                'pages': [] if str(current_mod_id) == '55' else folder_pages
                            })
                            if is_active_folder:
                                for fp in folder_pages:
                                    is_fp_active = (fp['name'] == current_page)
                                    if not is_fp_active and str(current_mod_id) == '30' and fp['name'] == 'Department Master (UMM)' and current_page == 'Department Master':
                                        is_fp_active = True
                                        
                                    ctx[tabs_key].append({
                                        'name': fp['name'],
                                        'url': fp['url'],
                                        'active': is_fp_active
                                    })
                    if sub_item['subs']:
                        cat_item['subs'].append(sub_item)
            
            if cat_item['subs'] or cat_item['pages']:
                ctx[processed_menu_key].append(cat_item)

    # =========================================================================
    # UNIVERSAL TABBED MENU & BREADCRUMB ENGINE (ALL 21 ERP MODULES!)
    # Gives every module the exact Admission & Academics sibling-tab experience
    # with permission scoping, parameterized URL matching, and auth_cache speed.
    # =========================================================================
    _ALL_MODULE_CONFIG_SPECS = {
        '30': ('app.blueprints.umm', 'UMM_MENU_CONFIG'),
        '55': ('app.blueprints.academics', 'ACADEMIC_MENU_CONFIG'),
        '56': ('app.blueprints.examination', 'EXAMINATION_MENU_CONFIG'),
        '72': ('app.blueprints.establishment', 'ESTABLISHMENT_MENU_CONFIG'),
        '75': ('app.blueprints.leave', 'LEAVE_MENU_CONFIG'),
        '63': ('app.blueprints.auth', 'PORTAL_MENU_CONFIG'),
        '74': ('app.blueprints.student_attendance', 'ATTENDANCE_MENU_CONFIG'),
        '64': ('app.blueprints.fee_management', 'FEE_MENU_CONFIG'),
        '13': ('app.blueprints.payroll', 'HRMS_MENU_CONFIG'),
        '84': ('app.blueprints.preadmission', 'PREADMISSION_MENU_CONFIG'),
        '81': ('app.blueprints.sar_admin', 'SAR_ADMIN_MENU_CONFIG'),
        '82': ('app.blueprints.bill_tracking', 'BILL_TRACKING_MENU_CONFIG'),
        '47': ('app.blueprints.budget_management', 'BUDGET_MENU_CONFIG'),
        '14': ('app.blueprints.financial_accounts', 'ACCOUNTS_MENU_CONFIG'),
        '76': ('app.blueprints.pension', 'PENSION_MENU_CONFIG'),
        '87': ('app.blueprints.pf', 'PF_MENU_CONFIG'),
        '86': ('app.blueprints.pre_examination', 'PRE_EXAM_MENU_CONFIG'),
        '59': ('app.blueprints.research', 'RESEARCH_MENU_CONFIG'),
        '73': ('app.blueprints.tax_management', 'TAX_MENU_CONFIG'),
        '85': ('app.blueprints.rti', 'RTI_MENU_CONFIG'),
        '88': ('app.blueprints.farm_management', 'FARM_MENU_CONFIG'),
    }

    mod_str = str(current_mod_id or '')
    if mod_str in _ALL_MODULE_CONFIG_SPECS:
        import importlib
        from urllib.parse import urlsplit, parse_qsl

        def _build_mod_tab_index():
            mod_path, attr_name = _ALL_MODULE_CONFIG_SPECS[mod_str]
            cfg = getattr(importlib.import_module(mod_path), attr_name, {}) or {}
            is_sup = NavModel._is_super_admin(user_id)
            sr_prefix = (request.script_root or '').rstrip('/')

            def _strip_sr(path_val):
                p0 = (path_val or '')
                if sr_prefix and p0.lower().startswith(sr_prefix.lower() + '/'):
                    p0 = p0[len(sr_prefix):]
                elif sr_prefix and p0.lower() == sr_prefix.lower():
                    p0 = '/'
                return p0.rstrip('/') or '/'

            mod_allowed = {
                _norm(r['PageName']) for r in all_rights
                if r.get('AllowView') and str(r.get('fk_moduleId')) == mod_str
            }
            folders = []
            for cat, subs in cfg.items():
                if isinstance(subs, list):
                    f_pages = []
                    for p in subs:
                        np = _norm(p)
                        if is_sup or np in mod_allowed:
                            u = get_page_url(p)
                            sp = urlsplit(u or '')
                            f_pages.append({
                                'name': p, 'norm': np, 'url': u,
                                'path': _strip_sr(sp.path),
                                'qs': dict(parse_qsl(sp.query)) if sp.query else {},
                            })
                    if f_pages:
                        folders.append({'cat': cat, 'sub': '', 'folder': cat, 'pages': f_pages})
                elif isinstance(subs, dict):
                    for sub_cat, fls in subs.items():
                        if isinstance(fls, list):
                            f_pages = []
                            for p in fls:
                                np = _norm(p)
                                if is_sup or np in mod_allowed:
                                    u = get_page_url(p)
                                    sp = urlsplit(u or '')
                                    f_pages.append({
                                        'name': p, 'norm': np, 'url': u,
                                        'path': _strip_sr(sp.path),
                                        'qs': dict(parse_qsl(sp.query)) if sp.query else {},
                                    })
                            if f_pages:
                                folders.append({'cat': cat, 'sub': sub_cat, 'folder': sub_cat, 'pages': f_pages})
                        elif isinstance(fls, dict):
                            for fname, pages in fls.items():
                                f_pages = []
                                for p in (pages or []):
                                    np = _norm(p)
                                    if is_sup or np in mod_allowed:
                                        u = get_page_url(p)
                                        sp = urlsplit(u or '')
                                        f_pages.append({
                                            'name': p, 'norm': np, 'url': u,
                                            'path': _strip_sr(sp.path),
                                            'qs': dict(parse_qsl(sp.query)) if sp.query else {},
                                        })
                                if f_pages:
                                    folders.append({'cat': cat, 'sub': sub_cat, 'folder': fname, 'pages': f_pages})
            return folders

        sr_tab_key = (request.script_root or '').rstrip('/')
        mod_folders = cached_call(
            auth_cache,
            ('mod_tab_idx_v2', NAV_CACHE_VERSION, sr_tab_key, str(user_id), str(selected_loc), mod_str),
            180.0,
            _build_mod_tab_index,
        )

        req_path = (request.path or '/').rstrip('/') or '/'
        req_args = {k: v for k, v in request.args.items()}
        norm_cur = _norm(current_page) if current_page else ''

        matched_folder = None
        matched_page = None

        # Pass 1: Exact path + query-param match (for URLs distinguished by query args)
        for fld in mod_folders:
            for fp in fld['pages']:
                if fp['qs'] and fp['path'] == req_path:
                    if all(str(req_args.get(k, '')) == str(v) for k, v in fp['qs'].items()):
                        matched_folder, matched_page = fld, fp
                        break
            if matched_page:
                break

        # Pass 2: Exact path match (handles all static AND parameterized /master/<slug> routes!)
        if not matched_page:
            for fld in mod_folders:
                for fp in fld['pages']:
                    if not fp['qs'] and fp['path'] == req_path:
                        matched_folder, matched_page = fld, fp
                        break
                if matched_page:
                    break

        # Pass 3: Fallback path match ignoring query string or caption match
        if not matched_page:
            for fld in mod_folders:
                for fp in fld['pages']:
                    if fp['path'] == req_path or (norm_cur and fp['norm'] == norm_cur):
                        matched_folder, matched_page = fld, fp
                        break
                if matched_page:
                    break

        if matched_folder and matched_page:
            # Build clean deduplicated breadcrumb (dropping 'Main Menu' and adjacent duplicates)
            bc_parts = []
            for part in (matched_folder['cat'], matched_folder['sub'], matched_folder['folder'], matched_page['name']):
                clean_p = str(part or '').strip()
                if not clean_p or clean_p.lower() == 'main menu':
                    continue
                if not bc_parts or bc_parts[-1].lower() != clean_p.lower():
                    bc_parts.append(clean_p)
            ctx['module_breadcrumb'] = bc_parts

            grp_label = matched_folder['folder']
            if not grp_label or grp_label.lower() == 'main menu':
                grp_label = matched_folder['cat']
            ctx['module_tab_group'] = grp_label

            # On Employee Portal (MID=63) sidebar mode, keep the 47-item HRMS root list in the sidebar
            # while showing sleek sibling tabs for SAR, Learning Management & Poll!
            skip_huge_portal_tabs = (mod_str == '63' and session.get('ui_mode') == 'portal' and len(matched_folder['pages']) > 22)
            if not skip_huge_portal_tabs:
                ctx['module_tabs'] = [
                    {
                        'name': fp['name'],
                        'url': fp['url'],
                        'active': (fp is matched_page),
                    }
                    for fp in matched_folder['pages']
                ]

    # Only touch session when values actually change (avoids disk write on every GET!)
    if session.get('cached_mod_id') != current_mod_id:
        session['cached_mod_id'] = current_mod_id
    if session.get('cached_loc') != selected_loc:
        session['cached_loc'] = selected_loc
    
    # Expose cached Online Users count & admin monitor flag for header parity (Common_UserLoginTrack)
    try:
        from app.models.audit import AuditModel
        from app.security import is_portal_admin
        ctx['online_users_count'] = AuditModel.get_online_users_count()
        ctx['is_super_admin_monitor'] = is_portal_admin(user_id)
    except Exception:
        ctx['online_users_count'] = 0
        ctx['is_super_admin_monitor'] = False

    return ctx
