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
import threading
import time
from datetime import datetime

from app.cache import data_cache
from app.db import DB
from app.security import safe_date_iso, safe_int, safe_str


_SENSITIVE_FIELD_RE = re.compile(
    r'(pass|pwd|secret|token|csrf|hash|plain_text|salt|otp|pin|card|cvv|smtp)',
    re.IGNORECASE,
)

# In-memory thread-safe registries (ZERO database schema/table changes!)
_LOCK = threading.Lock()
_REVOKED_SESSIONS = set()     # track_session_id tokens terminated by admin
_REVOKED_USERS = {}           # user_id -> epoch timestamp before which logins are revoked
_REVOKED_STUDENTS = {}        # student_id (str) -> epoch timestamp
_LIVE_SESSIONS = {}           # key (track_session_id or f"uid:{user_id}") -> live activity dict
_LIVE_STUDENTS = {}           # student_id (str) -> live student activity dict

ACTIVE_HEARTBEAT_SECONDS = 30 * 60   # 30 min = actively using app right now
SESSION_WINDOW_HOURS = 8             # matches app.config['PERMANENT_SESSION_LIFETIME'] = 8h
_MAX_LIVE_ENTRIES = 10000


def _fmt_elapsed(seconds):
    sec = max(0, int(seconds or 0))
    if sec < 60:
        return f"{sec}s ago"
    mins = sec // 60
    if mins < 60:
        return f"{mins}m {sec % 60}s ago"
    hrs = mins // 60
    if hrs < 24:
        return f"{hrs}h {mins % 60}m ago"
    days = hrs // 24
    return f"{days}d {hrs % 24}h ago"


def _fmt_duration_short(seconds):
    sec = max(0, int(seconds or 0))
    if sec < 60:
        return f"{sec}s"
    mins = sec // 60
    if mins < 60:
        return f"{mins}m"
    hrs = mins // 60
    return f"{hrs}h {mins % 60}m"


def _prune_live_maps_locked(now_ts):
    cutoff = now_ts - (SESSION_WINDOW_HOURS * 3600)
    stale_s = [k for k, v in _LIVE_SESSIONS.items() if (v.get('last_seen_ts') or 0) < cutoff]
    for k in stale_s:
        _LIVE_SESSIONS.pop(k, None)
    if len(_LIVE_SESSIONS) > _MAX_LIVE_ENTRIES:
        oldest = sorted(_LIVE_SESSIONS.items(), key=lambda kv: kv[1].get('last_seen_ts', 0))
        for k, _ in oldest[:len(_LIVE_SESSIONS) - _MAX_LIVE_ENTRIES]:
            _LIVE_SESSIONS.pop(k, None)

    stale_st = [k for k, v in _LIVE_STUDENTS.items() if (v.get('last_seen_ts') or 0) < cutoff]
    for k in stale_st:
        _LIVE_STUDENTS.pop(k, None)
    if len(_LIVE_STUDENTS) > _MAX_LIVE_ENTRIES:
        oldest = sorted(_LIVE_STUDENTS.items(), key=lambda kv: kv[1].get('last_seen_ts', 0))
        for k, _ in oldest[:len(_LIVE_STUDENTS) - _MAX_LIVE_ENTRIES]:
            _LIVE_STUDENTS.pop(k, None)


def get_client_ip(req):
    if req is None:
        return ''
    xff = (req.headers.get('X-Forwarded-For') or '').strip()
    if xff:
        ip = xff.split(',')[0].strip()
    else:
        xri = (req.headers.get('X-Real-IP') or '').strip()
        ip = xri or (req.remote_addr or '').strip()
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

        # 4. Register immediately in live in-memory session tracker (zero DB schema changes)
        now_ts = time.time()
        with _LOCK:
            _REVOKED_USERS.pop(uid, None)
            if track_token:
                _LIVE_SESSIONS[track_token] = {
                    'user_id': uid,
                    'track_token': track_token,
                    'login_ts': now_ts,
                    'last_seen_ts': now_ts,
                    'ip': ip,
                    'browser': browser,
                    'path': '/auth/login',
                    'loc_id': loc or '',
                }
            _prune_live_maps_locked(now_ts)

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
        tok = safe_str(track_session_id, 50)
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
            if tok:
                DB.execute(
                    "UPDATE Common_UserLoginTrack SET active = 0 WHERE usersession = ?",
                    [tok],
                )
            elif uid:
                DB.execute(
                    "UPDATE Common_UserLoginTrack SET active = 0 WHERE fk_userid = ? AND active = 1",
                    [uid],
                )
        except Exception:
            pass

        with _LOCK:
            if tok:
                _LIVE_SESSIONS.pop(tok, None)
            if uid:
                _LIVE_SESSIONS.pop(f"uid:{uid}", None)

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
    def touch_activity(user_id, track_session_id='', loginname='', full_name='', role='',
                       loc_id='', ip_addr='', user_agent='', path='', is_poll=False):
        """O(1) in-memory heartbeat for every authenticated ERP request (zero DB writes)."""
        uid = safe_str(user_id, 20)
        if not uid:
            return
        tok = safe_str(track_session_id, 50)
        key = tok or f"uid:{uid}"
        now_ts = time.time()
        clean_path = safe_str(path, 160)
        with _LOCK:
            cur = _LIVE_SESSIONS.get(key)
            if cur is None:
                cur = {
                    'user_id': uid,
                    'track_token': tok,
                    'login_ts': now_ts,
                    'last_seen_ts': now_ts,
                    'loginname': safe_str(loginname, 60),
                    'full_name': safe_str(full_name, 120),
                    'role': safe_str(role, 60),
                    'loc_id': safe_str(loc_id, 20),
                    'ip': safe_str(ip_addr, 50),
                    'browser': parse_browser_version(user_agent),
                    'path': clean_path or '/',
                }
                _LIVE_SESSIONS[key] = cur
            else:
                if not is_poll:
                    cur['last_seen_ts'] = now_ts
                    if clean_path:
                        cur['path'] = clean_path
                if loginname:
                    cur['loginname'] = safe_str(loginname, 60)
                if full_name:
                    cur['full_name'] = safe_str(full_name, 120)
                if role:
                    cur['role'] = safe_str(role, 60)
                if loc_id:
                    cur['loc_id'] = safe_str(loc_id, 20)
                if ip_addr:
                    cur['ip'] = safe_str(ip_addr, 50)
                if user_agent:
                    cur['browser'] = parse_browser_version(user_agent)

    @staticmethod
    def touch_student_activity(student_id, enrollment='', full_name='', ip_addr='',
                               user_agent='', path='', ulog_id=None, is_login=False):
        """O(1) in-memory heartbeat for Student Portal sessions (zero DB schema changes)."""
        sid = safe_str(student_id, 25)
        if not sid:
            return
        now_ts = time.time()
        with _LOCK:
            if is_login:
                _REVOKED_STUDENTS.pop(sid, None)
            cur = _LIVE_STUDENTS.get(sid)
            if cur is None or is_login:
                _LIVE_STUDENTS[sid] = {
                    'student_id': sid,
                    'username': safe_str(enrollment, 60) or sid,
                    'full_name': safe_str(full_name, 120),
                    'ip': safe_str(ip_addr, 50),
                    'browser': parse_browser_version(user_agent),
                    'path': safe_str(path, 160) or '/student/dashboard',
                    'login_ts': now_ts,
                    'last_seen_ts': now_ts,
                    'ulog_id': safe_int(ulog_id, 0) or None,
                }
            else:
                cur['last_seen_ts'] = now_ts
                if enrollment:
                    cur['username'] = safe_str(enrollment, 60)
                if full_name:
                    cur['full_name'] = safe_str(full_name, 120)
                if ip_addr:
                    cur['ip'] = safe_str(ip_addr, 50)
                if user_agent:
                    cur['browser'] = parse_browser_version(user_agent)
                if path:
                    cur['path'] = safe_str(path, 160)
                if ulog_id:
                    cur['ulog_id'] = safe_int(ulog_id, 0)

    @staticmethod
    def remove_student_activity(student_id):
        sid = safe_str(student_id, 25)
        if not sid:
            return
        with _LOCK:
            _LIVE_STUDENTS.pop(sid, None)

    @staticmethod
    def is_student_revoked(student_id, login_nonce=None):
        sid = safe_str(student_id, 25)
        if not sid:
            return False
        with _LOCK:
            rev_ts = _REVOKED_STUDENTS.get(sid)
        if not rev_ts:
            return False
        try:
            nonce_ts = float(login_nonce or 0)
        except (TypeError, ValueError):
            nonce_ts = 0.0
        return nonce_ts <= rev_ts

    @staticmethod
    def force_logout_student(student_id, actor_user_id, ip_addr='', user_agent='', loc_id=''):
        sid = safe_str(student_id, 25)
        if not sid:
            return False
        now_ts = time.time()
        with _LOCK:
            _REVOKED_STUDENTS[sid] = now_ts
            _LIVE_STUDENTS.pop(sid, None)
        try:
            DB.execute("""
                UPDATE UM_UserLoginLog SET logouttime = GETDATE()
                WHERE fk_userid = ? AND logouttime IS NULL
            """, [sid])
        except Exception:
            pass
        AuditModel.log_action(
            user_id=actor_user_id,
            formname='Online Users Monitor (/api/admin/force_logout)',
            action='FORCE_LOGOUT',
            ip_addr=safe_str(ip_addr, 50),
            browser=parse_browser_version(user_agent),
            primarykey=sid,
            tablename='UM_UserLoginLog',
            details=json.dumps({'terminated_student_id': sid}),
            loc_id=safe_str(loc_id, 20) or None,
        )
        return True

    @staticmethod
    def is_session_revoked(track_session_id, user_id=None):
        tok = str(track_session_id or '').strip()
        uid = safe_str(user_id, 20)
        with _LOCK:
            if tok and tok in _REVOKED_SESSIONS:
                return True
            if uid and uid in _REVOKED_USERS and not tok:
                return True
        return False

    @staticmethod
    def force_logout_session(session_pk, actor_user_id, ip_addr='', user_agent='', loc_id='', target_user_id=''):
        spk = safe_int(session_pk, 0, 1)
        row = None
        if spk:
            row = DB.fetch_one(
                "SELECT pk_sessionid, fk_userid, usersession FROM Common_UserLoginTrack WHERE pk_sessionid = ?",
                [spk],
            )
        target_uid = (row.get('fk_userid') or '').strip() if row else safe_str(target_user_id, 20)
        tok = (row.get('usersession') or '').strip() if row else ''
        if not row and not target_uid:
            return False

        if spk and row:
            DB.execute("UPDATE Common_UserLoginTrack SET active = 0 WHERE pk_sessionid = ?", [spk])
        elif target_uid:
            DB.execute("UPDATE Common_UserLoginTrack SET active = 0 WHERE fk_userid = ? AND active = 1", [target_uid])

        with _LOCK:
            if tok:
                _REVOKED_SESSIONS.add(tok)
                _LIVE_SESSIONS.pop(tok, None)
            if target_uid:
                _REVOKED_USERS[target_uid] = time.time()
                # Remove any live entries matching this user or session
                for k in list(_LIVE_SESSIONS.keys()):
                    v = _LIVE_SESSIONS.get(k) or {}
                    if (tok and k == tok) or (not spk and v.get('user_id') == target_uid):
                        if v.get('track_token'):
                            _REVOKED_SESSIONS.add(v['track_token'])
                        _LIVE_SESSIONS.pop(k, None)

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
            formname='Online Users Monitor (/umm/user_wise_log)',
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
    def clear_stale_sessions(hours=8, actor_user_id='', ip_addr='', user_agent='', loc_id=''):
        """Mark abandoned Common_UserLoginTrack active=1 rows older than `hours` hours as inactive (no DDL)."""
        hrs = safe_int(hours, SESSION_WINDOW_HOURS, 1, 720)
        stale_cnt = int(DB.fetch_scalar("""
            SELECT COUNT(*) FROM Common_UserLoginTrack
            WHERE active = 1 AND (logintime IS NULL OR logintime < DATEADD(HOUR, -?, GETDATE()))
        """, [hrs]) or 0)
        if stale_cnt > 0:
            DB.execute("""
                UPDATE Common_UserLoginTrack
                SET active = 0
                WHERE active = 1 AND (logintime IS NULL OR logintime < DATEADD(HOUR, -?, GETDATE()))
            """, [hrs])
        # Also mark older orphaned rows superseded by a later explicit logout of the same user
        superseded_cnt = int(DB.fetch_scalar("""
            SELECT COUNT(*) FROM Common_UserLoginTrack T
            WHERE T.active = 1
              AND EXISTS (
                  SELECT 1 FROM UM_UserLoginLog L
                  WHERE L.fk_userid = T.fk_userid
                    AND L.logouttime IS NOT NULL
                    AND L.logouttime > T.logintime
              )
        """) or 0)
        if superseded_cnt > 0:
            DB.execute("""
                UPDATE T
                SET T.active = 0
                FROM Common_UserLoginTrack T
                WHERE T.active = 1
                  AND EXISTS (
                      SELECT 1 FROM UM_UserLoginLog L
                      WHERE L.fk_userid = T.fk_userid
                        AND L.logouttime IS NOT NULL
                        AND L.logouttime > T.logintime
                  )
            """)
        total_cleared = stale_cnt + superseded_cnt
        if actor_user_id and total_cleared > 0:
            AuditModel.log_action(
                user_id=actor_user_id,
                formname='Online Users Monitor',
                action='CLEAR_STALE_SESSIONS',
                ip_addr=safe_str(ip_addr, 50),
                browser=parse_browser_version(user_agent),
                primarykey=str(total_cleared),
                tablename='Common_UserLoginTrack',
                details=json.dumps({'cleared_old': stale_cnt, 'cleared_superseded': superseded_cnt, 'hours': hrs}),
                loc_id=safe_str(loc_id, 20) or None,
            )
        data_cache.invalidate_prefix(('audit_online_cnt',))
        return total_cleared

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
            db_uids = set()
            rows = DB.fetch_all("""
                SELECT DISTINCT T.fk_userid
                FROM Common_UserLoginTrack T
                WHERE T.active = 1
                  AND T.logintime >= DATEADD(HOUR, -?, GETDATE())
                  AND NOT EXISTS (
                      SELECT 1 FROM UM_UserLoginLog L
                      WHERE L.fk_userid = T.fk_userid
                        AND L.logouttime IS NOT NULL
                        AND L.logouttime > T.logintime
                  )
            """, [SESSION_WINDOW_HOURS])
            for r in rows:
                uid = (r.get('fk_userid') or '').strip()
                if uid:
                    db_uids.add(uid)
            now_ts = time.time()
            with _LOCK:
                _prune_live_maps_locked(now_ts)
                for v in _LIVE_SESSIONS.values():
                    if (now_ts - (v.get('last_seen_ts') or 0)) <= (SESSION_WINDOW_HOURS * 3600):
                        if v.get('user_id'):
                            db_uids.add(v['user_id'])
            cnt = len(db_uids)
        except Exception:
            cnt = 0
        data_cache.set(('audit_online_cnt',), cnt, ttl=15)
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
    def get_currently_logged_in(hours=8, search='', include_idle=True, include_students=True, current_track_token=''):
        """
        Accurate real-time snapshot of all currently logged-in ERP users (with Username & Full Name)
        and Student Portal users by merging live in-memory heartbeats with existing
        Common_UserLoginTrack + UM_UserLoginLog tables (ZERO database schema changes).
        """
        hrs = safe_int(hours, SESSION_WINDOW_HOURS, 1, 720)
        q = safe_str(search, 80).lower()
        now_ts = time.time()
        now_dt = datetime.now()

        # Snapshot in-memory live heartbeats cleanly
        with _LOCK:
            _prune_live_maps_locked(now_ts)
            live_by_tok = {k: dict(v) for k, v in _LIVE_SESSIONS.items() if v.get('track_token')}
            live_by_uid = {}
            for v in _LIVE_SESSIONS.values():
                u = v.get('user_id')
                if not u:
                    continue
                prev = live_by_uid.get(u)
                if not prev or (v.get('last_seen_ts', 0) > prev.get('last_seen_ts', 0)):
                    live_by_uid[u] = dict(v)
            live_students = [dict(v) for v in _LIVE_STUDENTS.values()]

        # Location name cache for live selected_loc overrides
        loc_map = {}
        try:
            for lr in DB.fetch_all("SELECT pk_locid, LTRIM(RTRIM(locname)) AS locname FROM Location_Mst"):
                loc_map[str(lr['pk_locid'])] = lr['locname'] or ''
        except Exception:
            pass

        # Pull active sessions from Common_UserLoginTrack within window
        db_rows = DB.fetch_all("""
            SELECT TOP 300
                T.pk_sessionid, T.fk_userid, T.usersession, T.active, T.logintime,
                ISNULL(LTRIM(RTRIM(U.loginname)), T.fk_userid) AS loginname,
                LTRIM(RTRIM(COALESCE(
                    NULLIF(LTRIM(RTRIM(E.empname)), ''),
                    NULLIF(LTRIM(RTRIM(U.name)), ''),
                    U.loginname,
                    T.fk_userid
                ))) AS full_name,
                LTRIM(RTRIM(ISNULL(U.name, ''))) AS account_name,
                LTRIM(RTRIM(ISNULL(E.empcode, ''))) AS empcode,
                LTRIM(RTRIM(ISNULL(DG.designation, ''))) AS designation,
                LTRIM(RTRIM(ISNULL(DP.description, ''))) AS department,
                LTRIM(RTRIM(ISNULL(R.rolename, ''))) AS rolename,
                LTRIM(RTRIM(ISNULL(L.locname, ''))) AS default_loc,
                (SELECT TOP 1 UL.UserIP FROM UM_UserLoginLog UL WHERE UL.fk_userid = T.fk_userid ORDER BY UL.pk_ulogid DESC) AS last_ip,
                (SELECT TOP 1 UL.logouttime FROM UM_UserLoginLog UL
                 WHERE UL.fk_userid = T.fk_userid AND UL.logouttime IS NOT NULL AND UL.logouttime > T.logintime
                 ORDER BY UL.pk_ulogid DESC) AS later_logout,
                (SELECT TOP 1 A.IEversion FROM AuditTrial A WHERE A.fk_userid = T.fk_userid ORDER BY A.pk_auditid DESC) AS last_browser,
                (SELECT TOP 1 A.actiondate FROM AuditTrial A WHERE A.fk_userid = T.fk_userid AND A.actiondate >= T.logintime ORDER BY A.pk_auditid DESC) AS last_audit_dt,
                (SELECT TOP 1 A.formname FROM AuditTrial A WHERE A.fk_userid = T.fk_userid AND A.actiondate >= T.logintime ORDER BY A.pk_auditid DESC) AS last_audit_form
            FROM Common_UserLoginTrack T
            LEFT JOIN UM_Users_Mst U ON T.fk_userid = U.pk_userId
            LEFT JOIN SAL_Employee_Mst E ON U.fk_empId = E.pk_empid
            LEFT JOIN SAL_Designation_Mst DG ON E.fk_desgid = DG.pk_desgid
            LEFT JOIN Department_Mst DP ON E.fk_deptid = DP.pk_deptid
            LEFT JOIN UM_Role_Mst R ON U.fk_roleId = R.pk_roleId
            LEFT JOIN Location_Mst L ON U.fk_defaultlocation = L.pk_locid
            WHERE T.active = 1
              AND T.logintime >= DATEADD(HOUR, -?, GETDATE())
            ORDER BY T.logintime DESC, T.pk_sessionid DESC
        """, [hrs])

        # Merge DB rows + live memory rows; exclude orphaned DB rows already superseded by a later explicit logout
        seen_uids = set()
        seen_tokens = set()
        users_out = []

        for r in db_rows:
            uid = (r.get('fk_userid') or '').strip()
            tok = (r.get('usersession') or '').strip()
            hb = live_by_tok.get(tok) or (live_by_uid.get(uid) if uid not in seen_uids else None)

            # Skip orphaned DB rows where user logged out later AND this token has no live heartbeat
            if r.get('later_logout') and not hb:
                continue
            # Keep at most 1 row per user (the latest/most-active session) unless multiple distinct live tokens exist
            if uid in seen_uids and tok not in live_by_tok:
                continue

            login_dt = r.get('logintime')
            login_sec_ago = max(0, int((now_dt - login_dt).total_seconds())) if login_dt else 0

            # Compute last activity timestamp & status ('active' vs 'idle')
            if hb and hb.get('last_seen_ts'):
                idle_sec = max(0, int(now_ts - hb['last_seen_ts']))
                last_seen_label = 'Just now' if idle_sec < 10 else _fmt_elapsed(idle_sec)
                current_page = hb.get('path') or r.get('last_audit_form') or '/'
                ip_addr = hb.get('ip') or r.get('last_ip') or '-'
                browser = hb.get('browser') or r.get('last_browser') or '-'
                loc_name = loc_map.get(str(hb.get('loc_id') or ''), '') or r.get('default_loc') or '-'
                source = 'live'
            else:
                last_dt = r.get('last_audit_dt') or login_dt
                idle_sec = max(0, int((now_dt - last_dt).total_seconds())) if last_dt else (hrs * 3600)
                last_seen_label = _fmt_elapsed(idle_sec) if last_dt else '-'
                current_page = r.get('last_audit_form') or 'Session open (no recent click)'
                ip_addr = r.get('last_ip') or '-'
                browser = r.get('last_browser') or '-'
                loc_name = r.get('default_loc') or '-'
                source = 'db'

            is_active_now = (idle_sec <= ACTIVE_HEARTBEAT_SECONDS)
            status = 'active' if is_active_now else 'idle'
            if not include_idle and not is_active_now:
                continue

            item = {
                'session_pk': int(r['pk_sessionid']),
                'user_id': uid,
                'loginname': r.get('loginname') or uid,
                'full_name': r.get('full_name') or r.get('loginname') or uid,
                'empcode': r.get('empcode') or '',
                'designation': r.get('designation') or '',
                'department': r.get('department') or '',
                'rolename': r.get('rolename') or '-',
                'location_name': loc_name,
                'ip_address': ip_addr,
                'browser': browser,
                'login_time': login_dt.strftime('%d/%m/%Y %I:%M:%S %p') if login_dt else '-',
                'login_time_short': login_dt.strftime('%d/%m %H:%M') if login_dt else '-',
                'duration_label': _fmt_duration_short(login_sec_ago) if login_dt else '-',
                'last_seen_label': last_seen_label,
                'idle_seconds': idle_sec,
                'current_page': current_page,
                'status': status,
                'source': source,
                'is_current_session': bool(current_track_token and tok and tok == current_track_token),
                'session_token_short': tok[:14],
            }
            seen_uids.add(uid)
            if tok:
                seen_tokens.add(tok)
            users_out.append(item)

        # Also include any live in-memory user not yet in db_rows (e.g. session resumed from cookie before login)
        missing_uids = [u for u, v in live_by_uid.items() if u not in seen_uids and (now_ts - v.get('last_seen_ts', 0)) <= (hrs * 3600)]
        if missing_uids:
            placeholders = ','.join(['?'] * len(missing_uids))
            u_info = {}
            try:
                for ur in DB.fetch_all(f"""
                    SELECT U.pk_userId, LTRIM(RTRIM(U.loginname)) AS loginname,
                           LTRIM(RTRIM(COALESCE(NULLIF(LTRIM(RTRIM(E.empname)), ''), NULLIF(LTRIM(RTRIM(U.name)), ''), U.loginname))) AS full_name,
                           LTRIM(RTRIM(ISNULL(E.empcode, ''))) AS empcode,
                           LTRIM(RTRIM(ISNULL(DG.designation, ''))) AS designation,
                           LTRIM(RTRIM(ISNULL(DP.description, ''))) AS department,
                           LTRIM(RTRIM(ISNULL(R.rolename, ''))) AS rolename,
                           LTRIM(RTRIM(ISNULL(L.locname, ''))) AS default_loc
                    FROM UM_Users_Mst U
                    LEFT JOIN SAL_Employee_Mst E ON U.fk_empId = E.pk_empid
                    LEFT JOIN SAL_Designation_Mst DG ON E.fk_desgid = DG.pk_desgid
                    LEFT JOIN Department_Mst DP ON E.fk_deptid = DP.pk_deptid
                    LEFT JOIN UM_Role_Mst R ON U.fk_roleId = R.pk_roleId
                    LEFT JOIN Location_Mst L ON U.fk_defaultlocation = L.pk_locid
                    WHERE U.pk_userId IN ({placeholders})
                """, missing_uids):
                    u_info[str(ur['pk_userId'])] = ur
            except Exception:
                pass
            for uid in missing_uids:
                v = live_by_uid[uid]
                info = u_info.get(uid) or {}
                idle_sec = max(0, int(now_ts - (v.get('last_seen_ts') or now_ts)))
                is_active_now = (idle_sec <= ACTIVE_HEARTBEAT_SECONDS)
                if not include_idle and not is_active_now:
                    continue
                l_dt = datetime.fromtimestamp(v.get('login_ts') or now_ts)
                users_out.append({
                    'session_pk': 0,
                    'user_id': uid,
                    'loginname': info.get('loginname') or v.get('loginname') or uid,
                    'full_name': info.get('full_name') or v.get('full_name') or v.get('loginname') or uid,
                    'empcode': info.get('empcode') or '',
                    'designation': info.get('designation') or '',
                    'department': info.get('department') or '',
                    'rolename': info.get('rolename') or v.get('role') or '-',
                    'location_name': loc_map.get(str(v.get('loc_id') or ''), '') or info.get('default_loc') or '-',
                    'ip_address': v.get('ip') or '-',
                    'browser': v.get('browser') or '-',
                    'login_time': l_dt.strftime('%d/%m/%Y %I:%M:%S %p'),
                    'login_time_short': l_dt.strftime('%d/%m %H:%M'),
                    'duration_label': _fmt_duration_short(max(0, int(now_ts - (v.get('login_ts') or now_ts)))),
                    'last_seen_label': 'Just now' if idle_sec < 10 else _fmt_elapsed(idle_sec),
                    'idle_seconds': idle_sec,
                    'current_page': v.get('path') or '/',
                    'status': 'active' if is_active_now else 'idle',
                    'source': 'live',
                    'is_current_session': bool(current_track_token and v.get('track_token') == current_track_token),
                    'session_token_short': (v.get('track_token') or '')[:14],
                })

        # Sort: Active Now first (by most recently seen), then Idle (by most recent login)
        users_out.sort(key=lambda x: (0 if x['status'] == 'active' else 1, x['idle_seconds']))

        # Student Portal online sessions (live memory + recent open UM_UserLoginLog matching SMS_Student_Mst)
        students_out = []
        if include_students:
            seen_sids = set()
            for sv in live_students:
                sid = str(sv.get('student_id') or '')
                if not sid:
                    continue
                idle_sec = max(0, int(now_ts - (sv.get('last_seen_ts') or now_ts)))
                l_dt = datetime.fromtimestamp(sv.get('login_ts') or now_ts)
                students_out.append({
                    'student_id': sid,
                    'username': sv.get('username') or sid,
                    'full_name': sv.get('full_name') or sv.get('username') or sid,
                    'ip_address': sv.get('ip') or '-',
                    'browser': sv.get('browser') or '-',
                    'login_time': l_dt.strftime('%d/%m/%Y %I:%M:%S %p'),
                    'last_seen_label': 'Just now' if idle_sec < 10 else _fmt_elapsed(idle_sec),
                    'idle_seconds': idle_sec,
                    'current_page': sv.get('path') or '/student/dashboard',
                    'status': 'active' if idle_sec <= ACTIVE_HEARTBEAT_SECONDS else 'idle',
                })
                seen_sids.add(sid)

            try:
                stu_db = DB.fetch_all("""
                    SELECT TOP 100 L.pk_ulogid, L.fk_userid, L.UserIP, L.logintime,
                           LTRIM(RTRIM(COALESCE(NULLIF(S.enrollmentno, ''), NULLIF(S.AdmissionNo, ''), L.fk_userid))) AS username,
                           LTRIM(RTRIM(ISNULL(S.fullname, ''))) AS full_name
                    FROM UM_UserLoginLog L
                    INNER JOIN SMS_Student_Mst S ON TRY_CAST(L.fk_userid AS INT) = S.pk_sid
                    WHERE L.logouttime IS NULL
                      AND L.logintime >= DATEADD(HOUR, -?, GETDATE())
                      AND NOT EXISTS (
                          SELECT 1 FROM UM_UserLoginLog L2
                          WHERE L2.fk_userid = L.fk_userid AND L2.logouttime IS NOT NULL AND L2.logouttime > L.logintime
                      )
                    ORDER BY L.pk_ulogid DESC
                """, [hrs])
                for sr in stu_db:
                    sid = str(sr.get('fk_userid') or '').strip()
                    if not sid or sid in seen_sids:
                        continue
                    l_dt = sr.get('logintime')
                    idle_sec = max(0, int((now_dt - l_dt).total_seconds())) if l_dt else (hrs * 3600)
                    students_out.append({
                        'student_id': sid,
                        'username': sr.get('username') or sid,
                        'full_name': sr.get('full_name') or sr.get('username') or sid,
                        'ip_address': sr.get('UserIP') or '-',
                        'browser': '-',
                        'login_time': l_dt.strftime('%d/%m/%Y %I:%M:%S %p') if l_dt else '-',
                        'last_seen_label': _fmt_elapsed(idle_sec) if l_dt else '-',
                        'idle_seconds': idle_sec,
                        'current_page': '/student/dashboard',
                        'status': 'active' if idle_sec <= ACTIVE_HEARTBEAT_SECONDS else 'idle',
                    })
                    seen_sids.add(sid)
            except Exception:
                pass
            students_out.sort(key=lambda x: (0 if x['status'] == 'active' else 1, x['idle_seconds']))

        # Apply optional search filter
        if q:
            def _matches(rec):
                hay = ' '.join([
                    str(rec.get('loginname') or rec.get('username') or ''),
                    str(rec.get('full_name') or ''),
                    str(rec.get('empcode') or ''),
                    str(rec.get('rolename') or ''),
                    str(rec.get('department') or ''),
                    str(rec.get('designation') or ''),
                    str(rec.get('location_name') or ''),
                    str(rec.get('ip_address') or ''),
                    str(rec.get('current_page') or ''),
                ]).lower()
                return q in hay
            users_out = [u for u in users_out if _matches(u)]
            students_out = [s for s in students_out if _matches(s)]

        try:
            stale_legacy_count = int(DB.fetch_scalar("""
                SELECT COUNT(*) FROM Common_UserLoginTrack
                WHERE active = 1 AND (logintime IS NULL OR logintime < DATEADD(HOUR, -?, GETDATE()))
            """, [hrs]) or 0)
        except Exception:
            stale_legacy_count = 0

        active_now_cnt = sum(1 for u in users_out if u['status'] == 'active')
        idle_open_cnt = sum(1 for u in users_out if u['status'] != 'active')

        return {
            'summary': {
                'total_online': len(users_out),
                'active_now': active_now_cnt,
                'idle_open': idle_open_cnt,
                'students_online': len(students_out),
                'stale_legacy_count': stale_legacy_count,
                'window_hours': hrs,
                'generated_at': now_dt.strftime('%d/%m/%Y %I:%M:%S %p'),
            },
            'users': users_out,
            'students': students_out,
        }

    @staticmethod
    def get_active_sessions(hours=24, user_filter='', show_all_active=False):
        hrs = safe_int(hours, 24, 1, 720)
        where = ["T.active = 1"]
        params = []
        if not show_all_active:
            where.append("T.logintime >= DATEADD(HOUR, -?, GETDATE())")
            params.append(hrs)
            where.append("""NOT EXISTS (
                SELECT 1 FROM UM_UserLoginLog L2
                WHERE L2.fk_userid = T.fk_userid
                  AND L2.logouttime IS NOT NULL
                  AND L2.logouttime > T.logintime
            )""")
        if user_filter:
            where.append("(U.loginname LIKE ? OR U.name LIKE ? OR E.empname LIKE ? OR E.empcode LIKE ? OR T.fk_userid LIKE ?)")
            like = f"%{safe_str(user_filter, 60)}%"
            params.extend([like, like, like, like, like])
        rows = DB.fetch_all(f"""
            SELECT TOP 200
                T.pk_sessionid, T.fk_userid, T.usersession, T.active, T.logintime,
                ISNULL(LTRIM(RTRIM(U.loginname)), T.fk_userid) as loginname,
                LTRIM(RTRIM(COALESCE(NULLIF(LTRIM(RTRIM(E.empname)), ''), NULLIF(LTRIM(RTRIM(U.name)), ''), U.loginname))) as full_name,
                LTRIM(RTRIM(ISNULL(E.empcode, ''))) as empcode,
                LTRIM(RTRIM(ISNULL(DP.description, ''))) as department,
                LTRIM(RTRIM(ISNULL(DG.designation, ''))) as designation,
                ISNULL(R.rolename, '') as rolename,
                ISNULL(L.locname, '') as default_loc,
                (SELECT TOP 1 UL.UserIP FROM UM_UserLoginLog UL WHERE UL.fk_userid = T.fk_userid ORDER BY UL.pk_ulogid DESC) as last_ip
            FROM Common_UserLoginTrack T
            LEFT JOIN UM_Users_Mst U ON T.fk_userid = U.pk_userId
            LEFT JOIN SAL_Employee_Mst E ON U.fk_empId = E.pk_empid
            LEFT JOIN Department_Mst DP ON E.fk_deptid = DP.pk_deptid
            LEFT JOIN SAL_Designation_Mst DG ON E.fk_desgid = DG.pk_desgid
            LEFT JOIN UM_Role_Mst R ON U.fk_roleId = R.pk_roleId
            LEFT JOIN Location_Mst L ON U.fk_defaultlocation = L.pk_locid
            WHERE {' AND '.join(where)}
            ORDER BY T.logintime DESC, T.pk_sessionid DESC
        """, params)

        now_ts = time.time()
        now_dt = datetime.now()
        with _LOCK:
            live_by_tok = {k: dict(v) for k, v in _LIVE_SESSIONS.items() if v.get('track_token')}
            live_by_uid = {v['user_id']: dict(v) for v in _LIVE_SESSIONS.values() if v.get('user_id')}

        for r in rows:
            tok = (r.get('usersession') or '').strip()
            uid = (r.get('fk_userid') or '').strip()
            hb = live_by_tok.get(tok) or live_by_uid.get(uid)
            if hb and hb.get('last_seen_ts'):
                idle_sec = max(0, int(now_ts - hb['last_seen_ts']))
                r['last_seen_label'] = 'Just now' if idle_sec < 10 else _fmt_elapsed(idle_sec)
                r['current_page'] = hb.get('path') or '/'
                r['browser'] = hb.get('browser') or '-'
                r['status'] = 'active' if idle_sec <= ACTIVE_HEARTBEAT_SECONDS else 'idle'
            else:
                ldt = r.get('logintime')
                idle_sec = max(0, int((now_dt - ldt).total_seconds())) if ldt else 999999
                r['last_seen_label'] = _fmt_elapsed(idle_sec) if ldt else '-'
                r['current_page'] = '-'
                r['browser'] = '-'
                r['status'] = 'active' if idle_sec <= ACTIVE_HEARTBEAT_SECONDS else 'idle'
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
