"""
Enterprise User Tracking & Audit Trail Engine (CCS HAU ERP).
Integrates directly with live SQL Server tables:
  1. UM_UserLoginLog        (Login/Logout session history + IP + duration)
  2. Common_UserLoginTrack  (Real-time active session registry + Force Logout)
  3. AuditTrial             (Full form-level SAVE/UPDATE/DELETE/ADMIN action trail)
"""
import json
import re
import secrets
from datetime import datetime

from app.cache import data_cache
from app.db import DB
from app.security import safe_date_iso, safe_int, safe_str


_SENSITIVE_FIELD_RE = re.compile(
    r'(pass|pwd|secret|token|csrf|hash|plain_text|salt|otp|pin|card|cvv|smtp)',
    re.IGNORECASE,
)

# In-memory set of revoked session tokens for instant O(1) force-logout enforcement
_REVOKED_SESSIONS = set()


def get_client_ip(req):
    if req is None:
        return ''
    xff = (req.headers.get('X-Forwarded-For') or '').strip()
    if xff:
        ip = xff.split(',')[0].strip()
    else:
        ip = (req.remote_addr or '').strip()
    return safe_str(ip, 50)


def parse_browser_version(user_agent):
    ua = str(user_agent or '')
    if not ua:
        return 'Unknown'
    patterns = [
        (r'Edg(?:e|A|iOS)?/(\d+)', 'Edge'),
        (r'OPR/(\d+)', 'Opera'),
        (r'Chrome/(\d+)', 'Chrome'),
        (r'Firefox/(\d+)', 'Firefox'),
        (r'Version/(\d+).*Safari', 'Safari'),
        (r'MSIE\s(\d+)', 'IE'),
        (r'Trident/.*rv:(\d+)', 'IE'),
    ]
    for pat, label in patterns:
        m = re.search(pat, ua, re.IGNORECASE)
        if m:
            return f"{label}-{m.group(1)}"[:50]
    return safe_str(ua, 40)


def sanitize_audit_payload(form_data, max_len=1400):
    """Build compact JSON summary of non-sensitive fields (OWASP A09 safe logging)."""
    if not form_data:
        return ''
    cleaned = {}
    try:
        items = form_data.items() if hasattr(form_data, 'items') else []
        for k, v in items:
            ks = str(k or '').strip()
            if not ks or _SENSITIVE_FIELD_RE.search(ks):
                continue
            vs = str(v or '').strip()
            if not vs:
                continue
            cleaned[ks[:40]] = vs[:140]
            if len(cleaned) >= 18:
                break
    except Exception:
        return ''
    if not cleaned:
        return ''
    try:
        raw = json.dumps(cleaned, ensure_ascii=True, separators=(',', ':'))
        return raw[:max_len]
    except Exception:
        return ''


def infer_primary_key(form_data, view_args=None):
    """Best-effort extraction of target record primary key for AuditTrial.primarykey."""
    candidates = (
        'edit_id', 'delete_id', 'target_user_id', 'user_id', 'sar_id', 'sard_id',
        'emp_id', 'pk_id', 'id', 'bill_id', 'voucher_id', 'leave_id', 'pid',
        'grade_a_id', 'pk_sarid', 'pk_categoryid', 'pk_activityid', 'pk_sgradeid',
        'role_id', 'module_id', 'ddo_id', 'loc_id', 'fin_id',
    )
    if view_args:
        for k, v in view_args.items():
            if v is not None and str(v).strip():
                return safe_str(str(v), 50)
    if form_data:
        for k in candidates:
            val = form_data.get(k)
            if val is not None and str(val).strip():
                return safe_str(str(val), 50)
    return ''


class AuditModel:
    @staticmethod
    def record_login(user_id, ip_addr='', user_agent='', loc_id=''):
        """Log successful login into UM_UserLoginLog, Common_UserLoginTrack, and AuditTrial."""
        uid = safe_str(user_id, 20)
        ip = safe_str(ip_addr, 50)
        browser = parse_browser_version(user_agent)
        loc = safe_str(loc_id, 20) or None

        # Fetch previous login timestamp (LLT) before recording current login
        prev_row = DB.fetch_one(
            "SELECT TOP 1 logintime FROM UM_UserLoginLog WHERE fk_userid = ? ORDER BY pk_ulogid DESC",
            [uid],
        )
        last_login_str = ''
        if prev_row and prev_row.get('logintime') and hasattr(prev_row['logintime'], 'strftime'):
            last_login_str = prev_row['logintime'].strftime('%d/%m/%Y %I:%M:%S %p')

        # 1. UM_UserLoginLog
        login_log_id = None
        try:
            DB.execute(
                "INSERT INTO UM_UserLoginLog (fk_userid, logintime, UserIP) VALUES (?, GETDATE(), ?)",
                [uid, ip],
            )
            login_log_id = DB.fetch_scalar(
                "SELECT MAX(pk_ulogid) FROM UM_UserLoginLog WHERE fk_userid = ? AND logouttime IS NULL",
                [uid],
            )
        except Exception:
            pass

        # 2. Common_UserLoginTrack
        track_token = secrets.token_hex(12)  # 24-char session token matching live length
        try:
            DB.execute(
                "INSERT INTO Common_UserLoginTrack (fk_userid, usersession, active, logintime) VALUES (?, ?, 1, GETDATE())",
                [uid, track_token],
            )
        except Exception:
            track_token = ''

        # 3. AuditTrial
        AuditModel.log_action(
            user_id=uid,
            formname='Login.aspx (/auth/login)',
            action='LOGIN',
            ip_addr=ip,
            browser=browser,
            primarykey=str(login_log_id or ''),
            tablename='UM_UserLoginLog',
            details=f'{{"session":"{track_token[:12]}"}}',
            loc_id=loc,
        )
        data_cache.invalidate_prefix(('audit_online_cnt',))

        return {
            'login_log_id': login_log_id,
            'track_session_id': track_token,
            'last_login_time': last_login_str,
            'current_login_time': datetime.now().strftime('%d/%m/%Y %I:%M:%S %p'),
        }

    @staticmethod
    def record_failed_login(username, ip_addr='', user_agent=''):
        uname = safe_str(username, 50)
        AuditModel.log_action(
            user_id='',
            formname='Login.aspx (/auth/login)',
            action='LOGIN_FAILED',
            ip_addr=safe_str(ip_addr, 50),
            browser=parse_browser_version(user_agent),
            primarykey=uname,
            tablename='UM_Users_Mst',
            details=json.dumps({'attempted_login': uname}, ensure_ascii=True),
        )

    @staticmethod
    def record_logout(log_id, user_id=None, track_session_id=None, ip_addr='', user_agent='', loc_id=''):
        uid = safe_str(user_id, 20)
        try:
            if log_id:
                DB.execute(
                    "UPDATE UM_UserLoginLog SET logouttime = GETDATE() WHERE pk_ulogid = ? AND logouttime IS NULL",
                    [safe_int(log_id, 0)],
                )
            elif uid:
                DB.execute("""
                    UPDATE UM_UserLoginLog SET logouttime = GETDATE()
                    WHERE pk_ulogid = (SELECT MAX(pk_ulogid) FROM UM_UserLoginLog WHERE fk_userid = ? AND logouttime IS NULL)
                """, [uid])
        except Exception:
            pass

        try:
            if track_session_id:
                DB.execute(
                    "UPDATE Common_UserLoginTrack SET active = 0 WHERE usersession = ?",
                    [safe_str(track_session_id, 50)],
                )
            elif uid:
                DB.execute(
                    "UPDATE Common_UserLoginTrack SET active = 0 WHERE fk_userid = ? AND active = 1",
                    [uid],
                )
        except Exception:
            pass

        if uid:
            AuditModel.log_action(
                user_id=uid,
                formname='Logout (/auth/logout)',
                action='LOGOUT',
                ip_addr=safe_str(ip_addr, 50),
                browser=parse_browser_version(user_agent),
                primarykey=str(log_id or ''),
                tablename='UM_UserLoginLog',
                loc_id=safe_str(loc_id, 20) or None,
            )
        data_cache.invalidate_prefix(('audit_online_cnt',))

    @staticmethod
    def is_session_revoked(track_session_id):
        if not track_session_id:
            return False
        tok = str(track_session_id).strip()
        if tok in _REVOKED_SESSIONS:
            return True
        return False

    @staticmethod
    def force_logout_session(session_pk, actor_user_id, ip_addr='', user_agent='', loc_id=''):
        spk = safe_int(session_pk, 0, 1)
        if not spk:
            return False
        row = DB.fetch_one(
            "SELECT pk_sessionid, fk_userid, usersession FROM Common_UserLoginTrack WHERE pk_sessionid = ?",
            [spk],
        )
        if not row:
            return False
        DB.execute("UPDATE Common_UserLoginTrack SET active = 0 WHERE pk_sessionid = ?", [spk])
        tok = (row.get('usersession') or '').strip()
        if tok:
            _REVOKED_SESSIONS.add(tok)
        target_uid = (row.get('fk_userid') or '').strip()
        if target_uid:
            try:
                DB.execute("""
                    UPDATE UM_UserLoginLog SET logouttime = GETDATE()
                    WHERE fk_userid = ? AND logouttime IS NULL
                """, [target_uid])
            except Exception:
                pass
        AuditModel.log_action(
            user_id=actor_user_id,
            formname='User Wise Log (/umm/user_wise_log)',
            action='FORCE_LOGOUT',
            ip_addr=safe_str(ip_addr, 50),
            browser=parse_browser_version(user_agent),
            primarykey=target_uid or str(spk),
            tablename='Common_UserLoginTrack',
            details=json.dumps({'terminated_session_id': spk, 'target_user_id': target_uid}),
            loc_id=safe_str(loc_id, 20) or None,
        )
        data_cache.invalidate_prefix(('audit_online_cnt',))
        return True

    @staticmethod
    def log_action(user_id, formname, action, ip_addr='', browser='', primarykey='', tablename='', details='', loc_id=None):
        """Write one parameterized row into live AuditTrial table (never raises)."""
        try:
            DB.execute("""
                INSERT INTO AuditTrial (
                    fk_userid, formname, action, IPaddress, computername, IEversion,
                    actiondate, primarykey, tablename, tranxml, locid
                ) VALUES (?, ?, ?, ?, '', ?, GETDATE(), ?, ?, ?, ?)
            """, [
                safe_str(user_id, 25),
                safe_str(formname, 150),
                safe_str(action, 30).upper(),
                safe_str(ip_addr, 50),
                safe_str(browser, 50),
                safe_str(primarykey, 50) or None,
                safe_str(tablename, 80) or None,
                safe_str(details, 1500) or None,
                safe_str(loc_id, 20) or None,
            ])
        except Exception:
            pass

    @staticmethod
    def get_online_users_count():
        cached, hit = data_cache.get(('audit_online_cnt',))
        if hit:
            return cached
        try:
            cnt = DB.fetch_scalar("""
                SELECT COUNT(DISTINCT fk_userid)
                FROM Common_UserLoginTrack
                WHERE active = 1 AND logintime >= DATEADD(HOUR, -8, GETDATE())
            """) or 0
            cnt = int(cnt)
        except Exception:
            cnt = 0
        data_cache.set(('audit_online_cnt',), cnt, ttl=20)
        return cnt

    @staticmethod
    def search_login_logs(user_id='', from_date='', to_date='', ip_filter='', page=1, per_page=25):
        page = safe_int(page, 1, 1, 10000)
        per_page = safe_int(per_page, 25, 10, 200)
        today = datetime.now().strftime('%Y-%m-%d')
        fd = safe_date_iso(from_date) or today
        td = safe_date_iso(to_date) or today
        if fd > td:
            fd, td = td, fd

        where = ["L.logintime >= ?", "L.logintime < DATEADD(DAY, 1, CAST(? AS DATE))"]
        params = [fd, td]
        if user_id:
            where.append("L.fk_userid = ?")
            params.append(safe_str(user_id, 25))
        if ip_filter:
            where.append("L.UserIP LIKE ?")
            params.append(f"%{safe_str(ip_filter, 40)}%")
        w_sql = " AND ".join(where)

        total = int(DB.fetch_scalar(f"SELECT COUNT(*) FROM UM_UserLoginLog L WHERE {w_sql}", params) or 0)
        total_pages = max(1, (total + per_page - 1) // per_page)
        page = min(page, total_pages)
        offset = (page - 1) * per_page

        rows = DB.fetch_all(f"""
            SELECT L.pk_ulogid, L.fk_userid,
                   ISNULL(U.loginname, L.fk_userid) as loginname,
                   ISNULL(U.name, '') as full_name,
                   ISNULL(R.rolename, '') as rolename,
                   L.logintime, L.logouttime, L.UserIP,
                   CASE
                       WHEN L.logouttime IS NULL THEN NULL
                       ELSE DATEDIFF(SECOND, L.logintime, L.logouttime)
                   END as duration_sec
            FROM UM_UserLoginLog L
            LEFT JOIN UM_Users_Mst U ON L.fk_userid = U.pk_userId
            LEFT JOIN UM_Role_Mst R ON U.fk_roleId = R.pk_roleId
            WHERE {w_sql}
            ORDER BY L.logintime DESC, L.pk_ulogid DESC
            OFFSET ? ROWS FETCH NEXT ? ROWS ONLY
        """, params + [offset, per_page])
        pagination = {
            'page': page, 'per_page': per_page, 'total': total, 'total_pages': total_pages,
            'has_prev': page > 1, 'has_next': page < total_pages,
        }
        return rows, pagination, fd, td

    @staticmethod
    def search_audit_trail(user_id='', action_filter='', form_filter='', ip_filter='', from_date='', to_date='', page=1, per_page=25):
        page = safe_int(page, 1, 1, 10000)
        per_page = safe_int(per_page, 25, 10, 200)
        fd = safe_date_iso(from_date)
        td = safe_date_iso(to_date)
        where = ["1=1"]
        params = []
        if fd:
            where.append("A.actiondate >= ?")
            params.append(fd)
        if td:
            where.append("A.actiondate < DATEADD(DAY, 1, CAST(? AS DATE))")
            params.append(td)
        if user_id:
            where.append("A.fk_userid = ?")
            params.append(safe_str(user_id, 25))
        if action_filter:
            where.append("UPPER(ISNULL(A.action, '')) = UPPER(?)")
            params.append(safe_str(action_filter, 30))
        if form_filter:
            where.append("(A.formname LIKE ? OR A.tablename LIKE ? OR A.primarykey LIKE ?)")
            like = f"%{safe_str(form_filter, 80)}%"
            params.extend([like, like, like])
        if ip_filter:
            where.append("A.IPaddress LIKE ?")
            params.append(f"%{safe_str(ip_filter, 40)}%")
        w_sql = " AND ".join(where)

        total = int(DB.fetch_scalar(f"SELECT COUNT(*) FROM AuditTrial A WHERE {w_sql}", params) or 0)
        total_pages = max(1, (total + per_page - 1) // per_page)
        page = min(page, total_pages)
        offset = (page - 1) * per_page

        rows = DB.fetch_all(f"""
            SELECT A.pk_auditid, A.fk_userid,
                   ISNULL(U.loginname, CASE WHEN ISNULL(A.fk_userid,'')='' THEN 'Anonymous' ELSE A.fk_userid END) as loginname,
                   ISNULL(U.name, '') as full_name,
                   A.formname, A.action, A.IPaddress, A.IEversion,
                   A.actiondate, A.primarykey, A.tablename,
                   ISNULL(L.locname, ISNULL(A.locid, '')) as loc_name,
                   LEFT(ISNULL(A.tranxml, ''), 300) as details
            FROM AuditTrial A
            LEFT JOIN UM_Users_Mst U ON A.fk_userid = U.pk_userId
            LEFT JOIN Location_Mst L ON A.locid = L.pk_locid
            WHERE {w_sql}
            ORDER BY A.pk_auditid DESC
            OFFSET ? ROWS FETCH NEXT ? ROWS ONLY
        """, params + [offset, per_page])
        pagination = {
            'page': page, 'per_page': per_page, 'total': total, 'total_pages': total_pages,
            'has_prev': page > 1, 'has_next': page < total_pages,
        }
        return rows, pagination

    @staticmethod
    def get_active_sessions(hours=24, user_filter='', show_all_active=False):
        hrs = safe_int(hours, 24, 1, 720)
        where = ["T.active = 1"]
        params = []
        if not show_all_active:
            where.append("T.logintime >= DATEADD(HOUR, -?, GETDATE())")
            params.append(hrs)
        if user_filter:
            where.append("(U.loginname LIKE ? OR U.name LIKE ? OR T.fk_userid LIKE ?)")
            like = f"%{safe_str(user_filter, 60)}%"
            params.extend([like, like, like])
        rows = DB.fetch_all(f"""
            SELECT TOP 200
                T.pk_sessionid, T.fk_userid, T.usersession, T.active, T.logintime,
                ISNULL(U.loginname, T.fk_userid) as loginname,
                ISNULL(U.name, '') as full_name,
                ISNULL(R.rolename, '') as rolename,
                ISNULL(L.locname, '') as default_loc,
                (SELECT TOP 1 UL.UserIP FROM UM_UserLoginLog UL WHERE UL.fk_userid = T.fk_userid ORDER BY UL.pk_ulogid DESC) as last_ip
            FROM Common_UserLoginTrack T
            LEFT JOIN UM_Users_Mst U ON T.fk_userid = U.pk_userId
            LEFT JOIN UM_Role_Mst R ON U.fk_roleId = R.pk_roleId
            LEFT JOIN Location_Mst L ON U.fk_defaultlocation = L.pk_locid
            WHERE {' AND '.join(where)}
            ORDER BY T.logintime DESC, T.pk_sessionid DESC
        """, params)
        return rows

    @staticmethod
    def get_user_full_track(target_user_id):
        """Complete 360-degree user tracking dossier for any user in UM_Users_Mst."""
        uid = safe_str(target_user_id, 25)
        if not uid:
            return None
        user = DB.fetch_one("""
            SELECT U.pk_userId, U.loginname, U.name, U.fathername, U.dept, U.desig,
                   U.email, U.active, U.remarks, U.Isdocstatus, U.fk_empId,
                   E.empcode, E.empname,
                   R.rolename, RL.rolelevelname,
                   L.locname as default_location,
                   U.fk_insUserID, U.fk_updUserID,
                   IU.loginname as created_by_login,
                   UU.loginname as updated_by_login
            FROM UM_Users_Mst U
            LEFT JOIN SAL_Employee_Mst E ON U.fk_empId = E.pk_empid
            LEFT JOIN UM_Role_Mst R ON U.fk_roleId = R.pk_roleId
            LEFT JOIN UM_RoleLevel_Mst RL ON R.fk_rolelevelId = RL.pk_rolelevelId
            LEFT JOIN Location_Mst L ON U.fk_defaultlocation = L.pk_locid
            LEFT JOIN UM_Users_Mst IU ON U.fk_insUserID = IU.pk_userId
            LEFT JOIN UM_Users_Mst UU ON U.fk_updUserID = UU.pk_userId
            WHERE U.pk_userId = ?
        """, [uid])
        if not user:
            return None

        total_logins = int(DB.fetch_scalar("SELECT COUNT(*) FROM UM_UserLoginLog WHERE fk_userid = ?", [uid]) or 0)
        distinct_ips = int(DB.fetch_scalar("SELECT COUNT(DISTINCT UserIP) FROM UM_UserLoginLog WHERE fk_userid = ? AND ISNULL(UserIP,'') <> ''", [uid]) or 0)
        last_login = DB.fetch_one("SELECT TOP 1 logintime, logouttime, UserIP FROM UM_UserLoginLog WHERE fk_userid = ? ORDER BY pk_ulogid DESC", [uid])

        action_counts = DB.fetch_all("""
            SELECT UPPER(ISNULL(action, 'OTHER')) as act, COUNT(*) as cnt
            FROM AuditTrial
            WHERE fk_userid = ?
            GROUP BY UPPER(ISNULL(action, 'OTHER'))
            ORDER BY cnt DESC
        """, [uid])
        total_actions = sum(int(r['cnt'] or 0) for r in action_counts)

        active_sessions = DB.fetch_all("""
            SELECT TOP 15 pk_sessionid, usersession, active, logintime
            FROM Common_UserLoginTrack
            WHERE fk_userid = ? AND active = 1
            ORDER BY logintime DESC
        """, [uid])

        module_rights = DB.fetch_all("""
            SELECT L.locname, M.pk_moduleId, M.modulename,
                   COUNT(DISTINCT CASE WHEN P.AllowView = 1 THEN P.fk_webpageId END) as view_pages,
                   COUNT(DISTINCT CASE WHEN P.AllowAdd = 1 THEN P.fk_webpageId END) as add_pages,
                   COUNT(DISTINCT CASE WHEN P.AllowUpdate = 1 THEN P.fk_webpageId END) as update_pages,
                   COUNT(DISTINCT CASE WHEN P.AllowDelete = 1 THEN P.fk_webpageId END) as delete_pages
            FROM UM_UserModuleDetails UD
            INNER JOIN UM_Module_Mst M ON UD.fk_moduleId = M.pk_moduleId
            LEFT JOIN Location_Mst L ON UD.fk_locid = L.pk_locid
            LEFT JOIN UM_UserPageRights P ON P.fk_usermoddetailId = UD.pk_usermoddetailId
            WHERE UD.fk_userId = ?
            GROUP BY L.locname, M.pk_moduleId, M.modulename
            ORDER BY L.locname, M.modulename
        """, [uid])

        recent_logins = DB.fetch_all("""
            SELECT TOP 50 pk_ulogid, logintime, logouttime, UserIP,
                   CASE WHEN logouttime IS NULL THEN NULL ELSE DATEDIFF(SECOND, logintime, logouttime) END as duration_sec
            FROM UM_UserLoginLog
            WHERE fk_userid = ?
            ORDER BY pk_ulogid DESC
        """, [uid])

        recent_audits = DB.fetch_all("""
            SELECT TOP 100 pk_auditid, actiondate, action, formname, primarykey, tablename,
                   IPaddress, IEversion, locid, LEFT(ISNULL(tranxml, ''), 260) as details
            FROM AuditTrial
            WHERE fk_userid = ?
            ORDER BY pk_auditid DESC
        """, [uid])

        return {
            'user': user,
            'stats': {
                'total_logins': total_logins,
                'distinct_ips': distinct_ips,
                'total_actions': total_actions,
                'active_sessions': len(active_sessions),
                'modules_assigned': len({m['pk_moduleId'] for m in module_rights}),
                'last_login': last_login,
                'action_counts': action_counts,
            },
            'active_sessions': active_sessions,
            'module_rights': module_rights,
            'recent_logins': recent_logins,
            'recent_audits': recent_audits,
        }
