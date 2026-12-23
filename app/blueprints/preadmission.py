import io
import math
from datetime import datetime
from flask import Blueprint, render_template, request, session, redirect, url_for, make_response
from openpyxl import Workbook
from app.db import DB
from app.models import NavModel
from app.report_engine import generate_crystal_pdf
from app.security import is_portal_admin, safe_excel_cell, safe_int, safe_str
from app.utils import get_pagination_range

preadmission_bp = Blueprint('preadmission', __name__, template_folder='../templates/preadmission')

# Exact live menu hierarchy registered in UM_WebPage_Mst for Module 84 (PreAdmission)
PREADMISSION_MENU_CONFIG = {
    'Masters': {
        'Masters': {
            'Masters': [
                'Dash Board',
            ]
        }
    }
}


def _has_preadmission_access():
    uid = session.get('user_id')
    if not uid:
        return False
    if is_portal_admin(uid):
        return True
    loc_id = session.get('selected_loc') or ''
    try:
        mods = NavModel.get_user_modules(uid, loc_id) or []
        if any(str(m.get('pk_moduleId')) == '84' for m in mods):
            return True
    except Exception:
        pass
    return False


@preadmission_bp.before_request
def ensure_preadmission_module():
    if 'user_id' not in session:
        return redirect(url_for('auth.login'))
    if not _has_preadmission_access():
        return redirect(url_for('main.index'))
    session['current_module_id'] = 84
    session['ui_mode'] = 'standard'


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


@preadmission_bp.route('/dashboard')
def dashboard():
    session_id = safe_int(request.args.get('session_id'), 0)
    college_id = safe_int(request.args.get('college_id'), 0)
    degree_id = safe_int(request.args.get('degree_id'), 0)
    tab = safe_str(request.args.get('tab') or 'summary', 20).lower()
    exp = safe_str(request.args.get('export'), 10).lower()
    page = max(1, safe_int(request.args.get('page'), 1))
    per_page = 15

    sessions = DB.fetch_all("""
        SELECT pk_sessionid AS id, sessionname AS name
        FROM SMS_AcademicSession_Mst
        ORDER BY sessionorder DESC, pk_sessionid DESC
    """)
    if not session_id and sessions:
        session_id = safe_int(sessions[0]['id'], 0)

    colleges = DB.fetch_all("""
        SELECT pk_collegeid AS id,
               collegename + CASE WHEN ISNULL(collegecode, '') <> '' THEN ' ( ' + collegecode + ' )' ELSE '' END AS name
        FROM SMS_College_Mst ORDER BY collegename
    """)
    degrees = DB.fetch_all("""
        SELECT pk_degreeid AS id, degreename AS name
        FROM SMS_Degree_Mst WHERE degreename NOT LIKE '%---%' ORDER BY degreename
    """)

    # Top KPI summary counts
    kpis = {
        'admitted_session': DB.fetch_scalar(
            "SELECT COUNT(*) FROM SMS_Student_Mst WHERE fk_adm_session = ? AND ISNULL(IsRegCancel, 0) = 0",
            [session_id]
        ) or 0,
        'cancelled_session': DB.fetch_scalar(
            "SELECT COUNT(*) FROM SMS_Student_Mst WHERE fk_adm_session = ? AND ISNULL(IsRegCancel, 0) = 1",
            [session_id]
        ) or 0,
        'temp_applicants': DB.fetch_scalar("SELECT COUNT(*) FROM TempPreAdmission") or 0,
        'qual_records': DB.fetch_scalar("SELECT COUNT(*) FROM SMS_StudentPreAdmission_dtl") or 0,
        'bd_mappings': DB.fetch_scalar("SELECT COUNT(*) FROM SMS_preadmission_BD_MST") or 0,
    }

    # Tab 1: Session / College / Degree Admission Summary
    where = ["S.fk_adm_session = ?", "ISNULL(S.IsRegCancel, 0) = 0"]
    params = [session_id]
    if college_id:
        where.append("S.fk_collegeid = ?")
        params.append(college_id)
    if degree_id:
        where.append("S.fk_degreeid = ?")
        params.append(degree_id)
    where_sql = " AND ".join(where)

    summary_rows = DB.fetch_all(f"""
        SELECT ISNULL(C.collegename, 'Unassigned') AS collegename,
               ISNULL(D.degreename, 'Unassigned') AS degreename,
               COUNT(*) AS total_admitted,
               SUM(CASE WHEN UPPER(LTRIM(RTRIM(ISNULL(S.gender, '')))) = 'M' THEN 1 ELSE 0 END) AS male_cnt,
               SUM(CASE WHEN UPPER(LTRIM(RTRIM(ISNULL(S.gender, '')))) = 'F' THEN 1 ELSE 0 END) AS female_cnt
        FROM SMS_Student_Mst S
        LEFT JOIN SMS_College_Mst C ON S.fk_collegeid = C.pk_collegeid
        LEFT JOIN SMS_Degree_Mst D ON S.fk_degreeid = D.pk_degreeid
        WHERE {where_sql}
        GROUP BY C.collegename, D.degreename
        ORDER BY C.collegename, D.degreename
    """, params)

    # Tab 2: PreAdmission Registration Records (TempPreAdmission)
    temp_rows = DB.fetch_all("""
        SELECT TOP 200 CAST(pk_regid AS BIGINT) AS reg_id,
               CAST(regno AS BIGINT) AS reg_no,
               LTRIM(RTRIM(ISNULL(s_name, '') + ' ' + ISNULL(s_surname, ''))) AS applicant_name,
               ISNULL(f_name, '') AS father_name,
               ISNULL(m_name, '') AS mother_name,
               ISNULL(gender, '') AS gender,
               CONVERT(VARCHAR(10), dob, 103) AS dob_fmt,
               CONVERT(VARCHAR(10), dated, 103) AS reg_date
        FROM TempPreAdmission
        ORDER BY pk_regid DESC
    """)

    # Tab 3: Student PreAdmission Qualification Details (SMS_StudentPreAdmission_dtl)
    qual_rows = DB.fetch_all("""
        SELECT TOP 200 P.Pk_PadId AS id,
               COALESCE(NULLIF(LTRIM(RTRIM(S.enrollmentno)), ''), S.AdmissionNo, CAST(P.FK_Sturegid AS VARCHAR(20))) AS admission_no,
               ISNULL(S.fullname, '') AS student_name,
               ISNULL(P.Univ_Board, '') AS board_name,
               ISNULL(P.Year, '') AS pass_year,
               ISNULL(P.RollNo, '') AS roll_no,
               ISNULL(P.MarksObtained, 0) AS marks_obt,
               ISNULL(P.MaxMarks, 0) AS max_marks,
               ISNULL(P.Percentage, 0) AS pct,
               ISNULL(P.SubjectDetails, '') AS subjects
        FROM SMS_StudentPreAdmission_dtl P
        LEFT JOIN SMS_Student_Mst S ON P.FK_Sturegid = S.pk_sid
        ORDER BY P.Pk_PadId DESC
    """)

    if exp in ('pdf', 'excel'):
        ses_name = next((s['name'] for s in sessions if safe_int(s['id'], 0) == session_id), '')
        if tab == 'applicants':
            headers = ['S.No.', 'Reg. ID', 'Registration No.', 'Applicant Name', 'Father Name', 'Gender', 'DOB', 'Reg. Date']
            data = [[i + 1, r['reg_id'], r['reg_no'], r['applicant_name'], r['father_name'], r['gender'], r['dob_fmt'] or '', r['reg_date'] or ''] for i, r in enumerate(temp_rows)]
            title = 'PREADMISSION — REGISTERED APPLICANTS'
        elif tab == 'qualifications':
            headers = ['S.No.', 'Enrollment No.', 'Student Name', 'Board / University', 'Year', 'Roll No.', 'Marks', 'Max', '%']
            data = [[i + 1, r['admission_no'], r['student_name'], r['board_name'], r['pass_year'], r['roll_no'], f"{float(r['marks_obt']):g}", f"{float(r['max_marks']):g}", f"{float(r['pct']):.2f}%"] for i, r in enumerate(qual_rows)]
            title = 'PREADMISSION — PREVIOUS QUALIFICATION DETAILS'
        else:
            headers = ['S.No.', 'College', 'Degree', 'Male', 'Female', 'Total Admitted']
            data = [[i + 1, r['collegename'], r['degreename'], r['male_cnt'], r['female_cnt'], r['total_admitted']] for i, r in enumerate(summary_rows)]
            title = f'PREADMISSION DASHBOARD — ADMISSION SUMMARY ({ses_name})'
        if exp == 'excel':
            return _export_excel(f'preadmission_{tab}.xlsx', headers, data)
        buf = generate_crystal_pdf(
            title=title,
            subtitle=f"Academic Session: {ses_name} | Generated: {datetime.now().strftime('%d/%m/%Y')}",
            filters_meta={'Tab': tab.title(), 'Records': len(data)},
            headers=headers, rows=data, landscape_mode=True,
            signature_labels=['Admission Clerk', 'Assistant Registrar (Acad.)', 'Registrar'],
        )
        resp = make_response(buf.getvalue())
        resp.headers['Content-Type'] = 'application/pdf'
        resp.headers['Content-Disposition'] = f'inline; filename="preadmission_{tab}.pdf"'
        return resp

    total = len(summary_rows)
    total_pages = max(1, math.ceil(total / per_page))
    page = min(page, total_pages)
    paged_summary = summary_rows[(page - 1) * per_page: page * per_page]
    pagination = {
        'page': page, 'per_page': per_page, 'total': total, 'total_pages': total_pages,
        'has_prev': page > 1, 'has_next': page < total_pages,
    }
    return render_template(
        'preadmission/dashboard.html',
        sessions=sessions, colleges=colleges, degrees=degrees,
        filters={'session_id': session_id, 'college_id': college_id, 'degree_id': degree_id, 'tab': tab},
        kpis=kpis, summary_rows=paged_summary, total_summary=total,
        temp_rows=temp_rows, qual_rows=qual_rows,
        pagination=pagination, page_range=get_pagination_range(page, total_pages),
    )


@preadmission_bp.route('/api/dashboard_stats')
def api_preadm_dashboard_stats():
    from flask import jsonify
    from app.cache import data_cache
    session_id = safe_int(request.args.get('session_id'), 0)
    college_id = safe_int(request.args.get('college_id'), 0)
    degree_id = safe_int(request.args.get('degree_id'), 0)

    cache_key = ('preadm_dash_v1', session_id, college_id, degree_id)
    cached, hit = data_cache.get(cache_key)
    if hit:
        return jsonify(cached)

    # 1. Online payment trend by year
    pay_rows = DB.fetch_all("""
        SELECT TOP 8 YEAR(InitiateTime) AS yr,
               COUNT(*) AS total_txns,
               SUM(CASE WHEN ResponseCode = '0' OR LOWER(ISNULL(ResponseMessage,'')) LIKE '%succ%' THEN 1 ELSE 0 END) AS ok_txns,
               ISNULL(SUM(CASE WHEN ResponseCode = '0' OR LOWER(ISNULL(ResponseMessage,'')) LIKE '%succ%' THEN ISNULL(Amount,0) ELSE 0 END), 0) AS ok_amt
        FROM PA_OnlinePayment_Detail
        WHERE InitiateTime IS NOT NULL
        GROUP BY YEAR(InitiateTime)
        ORDER BY yr DESC
    """)
    pay_rows = list(reversed(pay_rows))

    # 2. Payment status split
    pay_tot = DB.fetch_one("""
        SELECT
            SUM(CASE WHEN ResponseCode = '0' OR LOWER(ISNULL(ResponseMessage,'')) LIKE '%succ%' THEN 1 ELSE 0 END) AS ok_cnt,
            SUM(CASE WHEN NOT (ResponseCode = '0' OR LOWER(ISNULL(ResponseMessage,'')) LIKE '%succ%') THEN 1 ELSE 0 END) AS fail_cnt
        FROM PA_OnlinePayment_Detail
    """) or {}

    # 3. College-wise Admissions for selected session
    where = ["ISNULL(s.IsRegCancel, 0) = 0"]
    params = []
    if session_id:
        where.append("s.fk_adm_session = ?")
        params.append(session_id)
    if college_id:
        where.append("s.fk_collegeid = ?")
        params.append(college_id)
    if degree_id:
        where.append("s.fk_degreeid = ?")
        params.append(degree_id)
    w_sql = " AND ".join(where)

    col_rows = DB.fetch_all(f"""
        SELECT TOP 10 LTRIM(RTRIM(c.collegename)) AS name,
               SUM(CASE WHEN UPPER(LTRIM(RTRIM(ISNULL(s.gender,'')))) IN ('M','MALE') THEN 1 ELSE 0 END) AS male_cnt,
               SUM(CASE WHEN UPPER(LTRIM(RTRIM(ISNULL(s.gender,'')))) IN ('F','FEMALE') THEN 1 ELSE 0 END) AS female_cnt,
               COUNT(*) AS total_cnt
        FROM SMS_Student_Mst s
        INNER JOIN SMS_College_Mst c ON s.fk_collegeid = c.pk_collegeid
        WHERE {w_sql}
        GROUP BY c.pk_collegeid, c.collegename
        ORDER BY total_cnt DESC
    """, params)

    deg_rows = DB.fetch_all(f"""
        SELECT TOP 10 LTRIM(RTRIM(d.degreename)) AS name, COUNT(*) AS cnt
        FROM SMS_Student_Mst s
        INNER JOIN SMS_Degree_Mst d ON s.fk_degreeid = d.pk_degreeid
        WHERE {w_sql}
        GROUP BY d.pk_degreeid, d.degreename
        ORDER BY cnt DESC
    """, params)

    payload = {
        'pay_trend': {
            'categories': [str(r['yr']) for r in pay_rows],
            'txns': [int(r['ok_txns'] or 0) for r in pay_rows],
            'amt_lac': [round(float(r['ok_amt'] or 0) / 100000.0, 2) for r in pay_rows],
        },
        'pay_pie': [
            {'name': 'Successful Payments', 'y': int(pay_tot.get('ok_cnt') or 0), 'color': '#16a34a'},
            {'name': 'Pending / Failed', 'y': int(pay_tot.get('fail_cnt') or 0), 'color': '#dc2626'},
        ],
        'colleges': {
            'categories': [r['name'] for r in col_rows],
            'male': [int(r['male_cnt'] or 0) for r in col_rows],
            'female': [int(r['female_cnt'] or 0) for r in col_rows],
        },
        'degrees': {
            'categories': [r['name'] for r in deg_rows],
            'counts': [int(r['cnt'] or 0) for r in deg_rows],
        },
    }
    data_cache.set(cache_key, payload, ttl=120)
    return jsonify(payload)
