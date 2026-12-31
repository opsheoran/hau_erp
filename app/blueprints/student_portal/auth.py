import datetime
import os
import time
from flask import render_template, request, session, redirect, url_for, flash, Response, send_file, current_app, make_response
from app.blueprints.student_portal import student_portal_bp, student_login_required
from app.models.academics import StudentModel
from app.db import DB


def _fmt_login_dt(dt):
    if not dt:
        return ''
    return dt.strftime('%m/%d/%Y %I:%M:%S %p').lstrip('0').replace('/0', '/').replace(' 0', ' ')


@student_portal_bp.route('/login', methods=['GET', 'POST'])
def login():
    if request.method == 'POST':
        username = (request.form.get('username') or '').strip()
        password = (request.form.get('password') or '').strip()

        if not username or not password:
            flash('Please enter Enrollment No. and Password.', 'danger')
            return redirect(url_for('student_portal.login'))

        plain_pass = StudentModel.get_student_password(username)

        student_data = DB.fetch_one('''
            SELECT pk_sid, fullname, enrollmentno, AdmissionNo,
                   CASE WHEN DATALENGTH(photoimage) > 0 OR DATALENGTH(photobind) > 0 THEN 1 ELSE 0 END AS has_photo,
                   dob
            FROM SMS_Student_Mst
            WHERE LTRIM(RTRIM(enrollmentno)) = ? OR LTRIM(RTRIM(AdmissionNo)) = ?
        ''', [username, username])

        is_authenticated = False
        if plain_pass and plain_pass == password:
            is_authenticated = True
        elif student_data and student_data.get('dob'):
            dob_val = student_data['dob']
            if password in (
                dob_val.strftime('%d/%m/%Y'),
                dob_val.strftime('%d-%m-%Y'),
                dob_val.strftime('%Y-%m-%d'),
            ):
                is_authenticated = True

        if is_authenticated and student_data:
            sid_str = str(student_data['pk_sid'])
            # Fetch real previous login from UM_UserLoginLog (exact live ssp.hauiums.in table)
            prev_row = DB.fetch_one("""
                SELECT TOP 1 logintime FROM UM_UserLoginLog
                WHERE fk_userid = ?
                ORDER BY pk_ulogid DESC
            """, [sid_str])
            prev_login_str = _fmt_login_dt(prev_row['logintime']) if (prev_row and prev_row.get('logintime')) else ''

            # Record current login in UM_UserLoginLog
            now_dt = datetime.datetime.now()
            ulog_id = None
            try:
                client_ip = (request.headers.get('X-Forwarded-For') or request.remote_addr or '127.0.0.1').split(',')[0].strip()[:50]
                DB.execute(
                    "INSERT INTO UM_UserLoginLog (UserIP, fk_userid, logintime) VALUES (?, ?, ?)",
                    [client_ip, sid_str, now_dt],
                )
                ulog_id = DB.fetch_scalar(
                    "SELECT MAX(pk_ulogid) FROM UM_UserLoginLog WHERE fk_userid = ?",
                    [sid_str],
                )
            except Exception:
                pass

            for k in ('student_id', 'student_name', 'student_enrollment', 'student_photo', 'student_has_photo', 'student_login_nonce', 'student_ulogid'):
                session.pop(k, None)
            session['student_id'] = student_data['pk_sid']
            session['student_name'] = (student_data['fullname'] or '').strip()
            session['student_enrollment'] = (student_data['enrollmentno'] or student_data['AdmissionNo'] or '').strip()
            session['student_has_photo'] = bool(student_data.get('has_photo'))
            session['student_login_nonce'] = str(int(time.time()))
            session['student_ulogid'] = ulog_id
            session['last_login'] = prev_login_str
            session['current_login'] = _fmt_login_dt(now_dt)
            try:
                from app.models.audit import AuditModel, get_client_ip
                AuditModel.touch_student_activity(
                    student_id=student_data['pk_sid'],
                    enrollment=session['student_enrollment'],
                    full_name=session['student_name'],
                    ip_addr=get_client_ip(request),
                    user_agent=request.headers.get('User-Agent', ''),
                    path='/student/dashboard',
                    ulog_id=ulog_id,
                    is_login=True,
                )
            except Exception:
                pass
            return redirect(url_for('student_portal.dashboard'))
        else:
            flash('Invalid Enrollment No. or Password.', 'danger')

    return render_template('student_portal/login.html')


@student_portal_bp.route('/photo')
@student_login_required
def student_photo():
    sid = session.get('student_id')
    row = DB.fetch_one("SELECT COALESCE(photoimage, photobind) AS photoimage FROM SMS_Student_Mst WHERE pk_sid = ?", [sid])
    raw = row.get('photoimage') if row else None
    if raw and isinstance(raw, (bytes, bytearray)) and len(raw) > 20:
        b = bytes(raw)
        mime = 'image/png' if b[:4] == b'\x89PNG' else ('image/gif' if b[:3] == b'GIF' else 'image/jpeg')
        return Response(b, mimetype=mime, headers={
            'Cache-Control': 'no-store, no-cache, must-revalidate, private, max-age=0',
            'Pragma': 'no-cache',
            'Expires': '0',
        })
    fallback = os.path.join(current_app.root_path, 'static', 'images', 'inside-pg-logo.png')
    if os.path.exists(fallback):
        resp = make_response(send_file(fallback, max_age=0))
        resp.headers['Cache-Control'] = 'no-store, no-cache, must-revalidate, private, max-age=0'
        resp.headers['Pragma'] = 'no-cache'
        resp.headers['Expires'] = '0'
        return resp
    return Response(b'', status=404)


@student_portal_bp.route('/logout')
def logout():
    ulog_id = session.get('student_ulogid')
    sid = session.get('student_id')
    if ulog_id:
        try:
            DB.execute("UPDATE UM_UserLoginLog SET logouttime = GETDATE() WHERE pk_ulogid = ?", [ulog_id])
        except Exception:
            pass
    if sid:
        try:
            from app.models.audit import AuditModel
            AuditModel.remove_student_activity(sid)
        except Exception:
            pass
    for k in ('student_id', 'student_name', 'student_enrollment', 'student_photo', 'student_has_photo', 'student_login_nonce', 'student_ulogid', 'last_login', 'current_login'):
        session.pop(k, None)
    return redirect(url_for('student_portal.login'))
