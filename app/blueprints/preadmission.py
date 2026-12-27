import io
import math
from datetime import datetime
from flask import Blueprint, jsonify, make_response, redirect, render_template, request, session, url_for
from openpyxl import Workbook
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter

from app.cache import data_cache
from app.db import DB
from app.models import NavModel
from app.report_engine import generate_crystal_pdf
from app.security import is_portal_admin, safe_excel_cell, safe_filename, safe_int, safe_str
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
    if is_portal_admin(uid) or NavModel._is_super_admin(uid):
        return True
    loc_id = session.get('selected_loc') or ''
    try:
        mods = NavModel.get_user_modules(uid, loc_id) or []
        if any(str(m.get('pk_moduleId')) in ('84', '57') for m in mods):
            return True
    except Exception:
        pass
    return False


@preadmission_bp.before_request
def ensure_preadmission_module():
    is_api = (request.path or '').startswith('/preadmission/api/')
    if 'user_id' not in session:
        if is_api:
            return jsonify({'error': 'Authentication required'}), 401
        return redirect(url_for('auth.login'))
    if not _has_preadmission_access():
        if is_api:
            return jsonify({'error': 'Forbidden: PreAdmission access required'}), 403
        return redirect(url_for('main.index'))
    session['current_module_id'] = 84
    session['ui_mode'] = 'standard'


def _export_styled_excel(filename, title, headers, rows):
    wb = Workbook()
    ws = wb.active
    ws.title = 'PreAdmission'
    ncols = max(1, len(headers))

    ws.merge_cells(start_row=1, start_column=1, end_row=1, end_column=ncols)
    c1 = ws.cell(row=1, column=1, value='CCS HARYANA AGRICULTURAL UNIVERSITY, HISAR')
    c1.font = Font(name='Calibri', size=13, bold=True, color='FFFFFF')
    c1.fill = PatternFill('solid', fgColor='1F4E23')
    c1.alignment = Alignment(horizontal='center', vertical='center')
    ws.row_dimensions[1].height = 22

    ws.merge_cells(start_row=2, start_column=1, end_row=2, end_column=ncols)
    c2 = ws.cell(row=2, column=1, value=safe_excel_cell(title))
    c2.font = Font(name='Calibri', size=11, bold=True, color='1F4E23')
    c2.fill = PatternFill('solid', fgColor='EBF3EB')
    c2.alignment = Alignment(horizontal='center', vertical='center')
    ws.row_dimensions[2].height = 19

    thin = Side(style='thin', color='CBD5E1')
    border = Border(left=thin, right=thin, top=thin, bottom=thin)
    hdr_fill = PatternFill('solid', fgColor='2D5A27')
    hdr_font = Font(name='Calibri', size=10, bold=True, color='FFFFFF')
    alt_fill = PatternFill('solid', fgColor='F8FAFC')

    for ci, h in enumerate(headers, 1):
        cell = ws.cell(row=4, column=ci, value=safe_excel_cell(h))
        cell.font = hdr_font
        cell.fill = hdr_fill
        cell.alignment = Alignment(horizontal='center', vertical='center', wrap_text=True)
        cell.border = border
    ws.row_dimensions[4].height = 20

    for ri, r in enumerate(rows, 5):
        for ci, v in enumerate(r, 1):
            cell = ws.cell(row=ri, column=ci, value=safe_excel_cell(v))
            cell.font = Font(name='Calibri', size=10)
            cell.border = border
            if ri % 2 == 0:
                cell.fill = alt_fill

    for ci in range(1, ncols + 1):
        col_letter = get_column_letter(ci)
        max_len = max([len(str(ws.cell(row=r, column=ci).value or '')) for r in range(4, min(ws.max_row + 1, 150))] + [10])
        ws.column_dimensions[col_letter].width = min(max_len + 4, 42)

    buf = io.BytesIO()
    wb.save(buf)
    buf.seek(0)
    resp = make_response(buf.getvalue())
    resp.headers['Content-Type'] = 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet'
    resp.headers['Content-Disposition'] = f'attachment; filename="{safe_filename(filename)}"'
    return resp


def _paginate_meta(page, per_page, total):
    total_pages = max(1, math.ceil(total / per_page))
    page = min(max(1, page), total_pages)
    return {
        'page': page, 'per_page': per_page, 'total': int(total), 'total_pages': total_pages,
        'has_prev': page > 1, 'has_next': page < total_pages,
    }, get_pagination_range(page, total_pages)


def _get_global_kpis(session_id):
    cache_key = ('preadm_kpis_v2', session_id)
    cached, hit = data_cache.get(cache_key)
    if hit:
        return cached
    pay_agg = DB.fetch_one("""
        SELECT COUNT(*) AS total_txns,
               SUM(CASE WHEN ResponseCode = '0' OR LOWER(ISNULL(ResponseMessage, '')) LIKE '%succ%' THEN 1 ELSE 0 END) AS ok_txns,
               ISNULL(SUM(CASE WHEN ResponseCode = '0' OR LOWER(ISNULL(ResponseMessage, '')) LIKE '%succ%' THEN ISNULL(Amount, 0) ELSE 0 END), 0) AS ok_amt
        FROM PA_OnlinePayment_Detail
    """) or {}
    kpis = {
        'admitted_session': int(DB.fetch_scalar(
            "SELECT COUNT(*) FROM SMS_Student_Mst WHERE fk_adm_session = ? AND ISNULL(IsRegCancel, 0) = 0",
            [session_id],
        ) or 0),
        'cancelled_session': int(DB.fetch_scalar(
            "SELECT COUNT(*) FROM SMS_Student_Mst WHERE fk_adm_session = ? AND ISNULL(IsRegCancel, 0) = 1",
            [session_id],
        ) or 0),
        'pay_total_txns': int(pay_agg.get('total_txns') or 0),
        'pay_ok_txns': int(pay_agg.get('ok_txns') or 0),
        'pay_ok_amt': float(pay_agg.get('ok_amt') or 0),
        'applicants_total': int((DB.fetch_scalar("SELECT COUNT(*) FROM preAdmissionData") or 0)
                                + (DB.fetch_scalar("SELECT COUNT(*) FROM PreAdmission_Student") or 0)
                                + (DB.fetch_scalar("SELECT COUNT(*) FROM TempPreAdmission") or 0)),
        'qual_records': int((DB.fetch_scalar("SELECT COUNT(*) FROM SMS_StudentPreAdmission_dtl") or 0)
                            + (DB.fetch_scalar("SELECT COUNT(*) FROM SMS_PRE_ADMISSIONEXAM_DTL") or 0)),
        'seat_configs': int(DB.fetch_scalar("SELECT COUNT(*) FROM SMS_Clg_DegreeSeat_dtl") or 0),
    }
    data_cache.set(cache_key, kpis, ttl=90)
    return kpis


@preadmission_bp.route('/')
@preadmission_bp.route('/dashboard')
def dashboard():
    session_id = safe_int(request.args.get('session_id'), 0)
    college_id = safe_int(request.args.get('college_id'), 0)
    degree_id = safe_int(request.args.get('degree_id'), 0)
    tab = safe_str(request.args.get('tab') or 'summary', 20).lower()
    if tab not in ('summary', 'payments', 'applicants', 'qualifications', 'seats'):
        tab = 'summary'
    q = safe_str(request.args.get('q'), 80)
    pay_status = safe_str(request.args.get('pay_status'), 20).lower()
    pay_year = safe_int(request.args.get('pay_year'), 0)
    src = safe_str(request.args.get('src'), 20).lower()
    exp = safe_str(request.args.get('export'), 10).lower()
    page = max(1, safe_int(request.args.get('page'), 1))
    per_page = 20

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
    kpis = _get_global_kpis(session_id)
    ses_name = next((s['name'] for s in sessions if safe_int(s['id'], 0) == session_id), '')

    rows = []
    total = 0
    fetch_limit = 2000 if exp in ('pdf', 'excel') else per_page
    offset = 0 if exp in ('pdf', 'excel') else (page - 1) * per_page

    # ------------------------------------------------------------------
    # TAB 1: COLLEGE / DEGREE ADMISSION SUMMARY (SMS_Student_Mst)
    # ------------------------------------------------------------------
    if tab == 'summary':
        where = ["S.fk_adm_session = ?", "ISNULL(S.IsRegCancel, 0) = 0"]
        params = [session_id]
        if college_id:
            where.append("S.fk_collegeid = ?")
            params.append(college_id)
        if degree_id:
            where.append("S.fk_degreeid = ?")
            params.append(degree_id)
        if q:
            where.append("(C.collegename LIKE ? OR D.degreename LIKE ?)")
            params.extend([f"%{q}%", f"%{q}%"])
        w_sql = " AND ".join(where)
        all_sum = DB.fetch_all(f"""
            SELECT ISNULL(C.collegename, 'Unassigned') AS collegename,
                   ISNULL(D.degreename, 'Unassigned') AS degreename,
                   COUNT(*) AS total_admitted,
                   SUM(CASE WHEN UPPER(LTRIM(RTRIM(ISNULL(S.gender, '')))) IN ('M', 'MALE') THEN 1 ELSE 0 END) AS male_cnt,
                   SUM(CASE WHEN UPPER(LTRIM(RTRIM(ISNULL(S.gender, '')))) IN ('F', 'FEMALE') THEN 1 ELSE 0 END) AS female_cnt
            FROM SMS_Student_Mst S
            LEFT JOIN SMS_College_Mst C ON S.fk_collegeid = C.pk_collegeid
            LEFT JOIN SMS_Degree_Mst D ON S.fk_degreeid = D.pk_degreeid
            WHERE {w_sql}
            GROUP BY C.collegename, D.degreename
            ORDER BY C.collegename, D.degreename
        """, params)
        total = len(all_sum)
        rows = all_sum if exp in ('pdf', 'excel') else all_sum[offset: offset + fetch_limit]
        if exp in ('pdf', 'excel'):
            headers = ['S.No.', 'College', 'Degree', 'Male', 'Female', 'Total Admitted']
            data = [[i, r['collegename'], r['degreename'], r['male_cnt'], r['female_cnt'], r['total_admitted']] for i, r in enumerate(rows, 1)]
            title = f'PREADMISSION — COLLEGE & DEGREE ADMISSION SUMMARY ({ses_name})'

    # ------------------------------------------------------------------
    # TAB 2: ONLINE PAYMENT GATEWAY LEDGER (PA_OnlinePayment_Detail — 145K rows)
    # ------------------------------------------------------------------
    elif tab == 'payments':
        where, params = ["1=1"], []
        if pay_status == 'success':
            where.append("(ResponseCode = '0' OR LOWER(ISNULL(ResponseMessage, '')) LIKE '%succ%')")
        elif pay_status == 'failed':
            where.append("NOT (ResponseCode = '0' OR LOWER(ISNULL(ResponseMessage, '')) LIKE '%succ%')")
        if pay_year:
            where.append("YEAR(InitiateTime) = ?")
            params.append(pay_year)
        if q:
            where.append("(CAST(Fk_regId AS VARCHAR(30)) LIKE ? OR ISNULL(TransactionId,'') LIKE ? OR ISNULL(MerchantRefNo,'') LIKE ? OR ISNULL(PaymentId,'') LIKE ?)")
            params.extend([f"%{q}%"] * 4)
        w_sql = " AND ".join(where)
        total = DB.fetch_scalar(f"SELECT COUNT(*) FROM PA_OnlinePayment_Detail WHERE {w_sql}", params) or 0
        rows = DB.fetch_all(f"""
            SELECT Pk_onlinePaymentId AS id, Fk_regId AS reg_id,
                   ISNULL(MerchantRefNo, '-') AS merchant_ref,
                   ISNULL(TransactionId, '-') AS txn_id,
                   ISNULL(PaymentId, '-') AS payment_id,
                   ISNULL(ProceedAmount, 0) AS proceed_amt,
                   ISNULL(Amount, 0) AS paid_amt,
                   ISNULL(NULLIF(LTRIM(RTRIM(Mode)), ''), ISNULL(PaymentMethod, '-')) AS mode,
                   ISNULL(ResponseCode, '-') AS resp_code,
                   ISNULL(ResponseMessage, '-') AS resp_msg,
                   CONVERT(VARCHAR(19), InitiateTime, 120) AS init_time
            FROM PA_OnlinePayment_Detail
            WHERE {w_sql}
            ORDER BY Pk_onlinePaymentId DESC
            OFFSET {offset} ROWS FETCH NEXT {fetch_limit} ROWS ONLY
        """, params)
        if exp in ('pdf', 'excel'):
            headers = ['S.No.', 'Reg. ID', 'Merchant Ref', 'Transaction ID', 'Proceed Amt', 'Paid Amt', 'Mode', 'Status / Message', 'Initiate Time']
            data = [[i, r['reg_id'], r['merchant_ref'], r['txn_id'], f"{float(r['proceed_amt'] or 0):,.2f}",
                     f"{float(r['paid_amt'] or 0):,.2f}", r['mode'], r['resp_msg'], r['init_time'] or '-'] for i, r in enumerate(rows, 1)]
            title = 'PREADMISSION — ONLINE PAYMENT GATEWAY LEDGER'

    # ------------------------------------------------------------------
    # TAB 3: REGISTERED APPLICANTS (preAdmissionData / PreAdmission_Student / TempPreAdmission)
    # ------------------------------------------------------------------
    elif tab == 'applicants':
        src = src if src in ('portal', 'student', 'temp') else 'portal'
        if src == 'student':
            where, params = ["1=1"], []
            if q:
                where.append("(ISNULL(s_name,'') LIKE ? OR ISNULL(f_name,'') LIKE ? OR CAST(CAST(regno AS BIGINT) AS VARCHAR(30)) LIKE ? OR ISNULL(email,'') LIKE ?)")
                params.extend([f"%{q}%"] * 4)
            w_sql = " AND ".join(where)
            total = DB.fetch_scalar(f"SELECT COUNT(*) FROM PreAdmission_Student WHERE {w_sql}", params) or 0
            rows = DB.fetch_all(f"""
                SELECT CAST(pk_regid AS BIGINT) AS reg_id,
                       CAST(ISNULL(regno, 0) AS BIGINT) AS app_id,
                       LTRIM(RTRIM(ISNULL(s_name, '') + ' ' + ISNULL(s_surname, ''))) AS applicant_name,
                       ISNULL(f_name, '') AS father_name,
                       ISNULL(gender, '-') AS gender,
                       ISNULL(CAST(CAST(rollno AS BIGINT) AS VARCHAR(20)), '-') AS roll_no,
                       ISNULL(CAST(Amount AS VARCHAR(20)), '0') AS fee_paid,
                       ISNULL(Status, '-') AS program_pref,
                       CONVERT(VARCHAR(10), dated, 103) AS reg_date
                FROM PreAdmission_Student
                WHERE {w_sql}
                ORDER BY pk_regid DESC
                OFFSET {offset} ROWS FETCH NEXT {fetch_limit} ROWS ONLY
            """, params)
        elif src == 'temp':
            where, params = ["1=1"], []
            if q:
                where.append("(ISNULL(s_name,'') LIKE ? OR ISNULL(f_name,'') LIKE ? OR CAST(CAST(regno AS BIGINT) AS VARCHAR(30)) LIKE ?)")
                params.extend([f"%{q}%"] * 3)
            w_sql = " AND ".join(where)
            total = DB.fetch_scalar(f"SELECT COUNT(*) FROM TempPreAdmission WHERE {w_sql}", params) or 0
            rows = DB.fetch_all(f"""
                SELECT CAST(pk_regid AS BIGINT) AS reg_id,
                       CAST(ISNULL(regno, 0) AS BIGINT) AS app_id,
                       LTRIM(RTRIM(ISNULL(s_name, '') + ' ' + ISNULL(s_surname, ''))) AS applicant_name,
                       ISNULL(f_name, '') AS father_name,
                       ISNULL(gender, '-') AS gender,
                       '-' AS roll_no,
                       '0' AS fee_paid,
                       CONVERT(VARCHAR(10), dob, 103) AS program_pref,
                       CONVERT(VARCHAR(10), dated, 103) AS reg_date
                FROM TempPreAdmission
                WHERE {w_sql}
                ORDER BY pk_regid DESC
                OFFSET {offset} ROWS FETCH NEXT {fetch_limit} ROWS ONLY
            """, params)
        else:
            where, params = ["1=1"], []
            if q:
                where.append("([Application ID] LIKE ? OR ISNULL(name,'') LIKE ? OR ISNULL(fathers_name,'') LIKE ? OR ISNULL([Form preference name 1],'') LIKE ?)")
                params.extend([f"%{q}%"] * 4)
            w_sql = " AND ".join(where)
            total = DB.fetch_scalar(f"SELECT COUNT(*) FROM preAdmissionData WHERE {w_sql}", params) or 0
            rows = DB.fetch_all(f"""
                SELECT CAST(ISNULL([S#No#], 0) AS BIGINT) AS reg_id,
                       ISNULL([Application ID], '-') AS app_id,
                       ISNULL(name, '-') AS applicant_name,
                       ISNULL(fathers_name, '-') AS father_name,
                       ISNULL(gender, '-') AS gender,
                       ISNULL(CAST(CAST([Roll No] AS BIGINT) AS VARCHAR(20)), '-') AS roll_no,
                       ISNULL(CAST([Amount received] AS VARCHAR(20)), '0') AS fee_paid,
                       ISNULL([Form preference name 1], '-') AS program_pref,
                       CONVERT(VARCHAR(10), [Payment received date], 103) AS reg_date
                FROM preAdmissionData
                WHERE {w_sql}
                ORDER BY [S#No#] DESC
                OFFSET {offset} ROWS FETCH NEXT {fetch_limit} ROWS ONLY
            """, params)
        if exp in ('pdf', 'excel'):
            headers = ['S.No.', 'Application / Reg ID', 'Applicant Name', 'Father Name', 'Gender', 'Roll No.', 'Fee Paid', 'Program / Status', 'Date']
            data = [[i, r['app_id'], r['applicant_name'], r['father_name'], r['gender'], r['roll_no'], r['fee_paid'], r['program_pref'], r['reg_date'] or '-'] for i, r in enumerate(rows, 1)]
            title = f'PREADMISSION — REGISTERED APPLICANTS ({src.upper()})'

    # ------------------------------------------------------------------
    # TAB 4: PRE-ADMISSION QUALIFICATIONS (SMS_PRE_ADMISSIONEXAM_DTL + SMS_StudentPreAdmission_dtl)
    # ------------------------------------------------------------------
    elif tab == 'qualifications':
        src = src if src in ('exam', 'student_dtl') else 'exam'
        if src == 'student_dtl':
            where, params = ["1=1"], []
            if q:
                where.append("(ISNULL(S.fullname,'') LIKE ? OR ISNULL(S.enrollmentno,'') LIKE ? OR ISNULL(P.Univ_Board,'') LIKE ? OR ISNULL(P.RollNo,'') LIKE ?)")
                params.extend([f"%{q}%"] * 4)
            w_sql = " AND ".join(where)
            total = DB.fetch_scalar(f"SELECT COUNT(*) FROM SMS_StudentPreAdmission_dtl P LEFT JOIN SMS_Student_Mst S ON P.FK_Sturegid=S.pk_sid WHERE {w_sql}", params) or 0
            rows = DB.fetch_all(f"""
                SELECT P.Pk_PadId AS id,
                       COALESCE(NULLIF(LTRIM(RTRIM(S.enrollmentno)), ''), S.AdmissionNo, CAST(P.FK_Sturegid AS VARCHAR(20))) AS ref_no,
                       ISNULL(S.fullname, '-') AS student_name,
                       ISNULL(P.Univ_Board, '-') AS board_name,
                       ISNULL(P.Year, '-') AS pass_year,
                       ISNULL(P.RollNo, '-') AS roll_no,
                       ISNULL(P.MarksObtained, 0) AS marks_obt,
                       ISNULL(P.MaxMarks, 0) AS max_marks,
                       ISNULL(P.Percentage, 0) AS pct
                FROM SMS_StudentPreAdmission_dtl P
                LEFT JOIN SMS_Student_Mst S ON P.FK_Sturegid = S.pk_sid
                WHERE {w_sql}
                ORDER BY P.Pk_PadId DESC
                OFFSET {offset} ROWS FETCH NEXT {fetch_limit} ROWS ONLY
            """, params)
        else:
            where, params = ["ISNULL(P.Univ_Board, '') <> ''"], []
            if q:
                where.append("(ISNULL(P.Univ_Board,'') LIKE ? OR ISNULL(P.RollNo,'') LIKE ? OR ISNULL(P.SubjectDetails,'') LIKE ? OR CAST(P.fk_BDid AS VARCHAR(20)) LIKE ?)")
                params.extend([f"%{q}%"] * 4)
            w_sql = " AND ".join(where)
            total = DB.fetch_scalar(f"SELECT COUNT(*) FROM SMS_PRE_ADMISSIONEXAM_DTL P WHERE {w_sql}", params) or 0
            rows = DB.fetch_all(f"""
                SELECT P.Pk_PreAdmQu AS id,
                       CAST(ISNULL(P.fk_BDid, 0) AS VARCHAR(20)) AS ref_no,
                       ISNULL(P.SubjectDetails, '-') AS student_name,
                       ISNULL(P.Univ_Board, '-') AS board_name,
                       ISNULL(P.Year, '-') AS pass_year,
                       ISNULL(P.RollNo, '-') AS roll_no,
                       ISNULL(P.MarksObtained, 0) AS marks_obt,
                       ISNULL(P.MaxMarks, 0) AS max_marks,
                       ISNULL(P.Percentage, 0) AS pct
                FROM SMS_PRE_ADMISSIONEXAM_DTL P
                WHERE {w_sql}
                ORDER BY P.Pk_PreAdmQu DESC
                OFFSET {offset} ROWS FETCH NEXT {fetch_limit} ROWS ONLY
            """, params)
        if exp in ('pdf', 'excel'):
            headers = ['S.No.', 'Ref / Enrollment No.', 'Student / Subjects', 'Board / University', 'Year', 'Roll No.', 'Marks', 'Max', '%']
            data = [[i, r['ref_no'], r['student_name'], r['board_name'], r['pass_year'], r['roll_no'],
                     f"{float(r['marks_obt'] or 0):g}", f"{float(r['max_marks'] or 0):g}", f"{float(r['pct'] or 0):.2f}%"] for i, r in enumerate(rows, 1)]
            title = 'PREADMISSION — QUALIFICATION & ENTRANCE EXAM DETAILS'

    # ------------------------------------------------------------------
    # TAB 5: COLLEGE / DEGREE SEAT INTAKE MATRIX (SMS_Clg_DegreeSeat_dtl — 763 rows)
    # ------------------------------------------------------------------
    else:
        where, params = ["1=1"], []
        if college_id:
            where.append("S.fk_collegeid = ?")
            params.append(college_id)
        if degree_id:
            where.append("S.fk_degreeid = ?")
            params.append(degree_id)
        if q:
            where.append("(C.collegename LIKE ? OR D.degreename LIKE ? OR ISNULL(B.Branchname,'') LIKE ?)")
            params.extend([f"%{q}%"] * 3)
        w_sql = " AND ".join(where)
        total = DB.fetch_scalar(f"""
            SELECT COUNT(*) FROM SMS_Clg_DegreeSeat_dtl S
            LEFT JOIN SMS_College_Mst C ON S.fk_collegeid = C.pk_collegeid
            LEFT JOIN SMS_Degree_Mst D ON S.fk_degreeid = D.pk_degreeid
            LEFT JOIN SMS_BranchMst B ON S.fk_branchid = B.Pk_BranchId
            WHERE {w_sql}
        """, params) or 0
        rows = DB.fetch_all(f"""
            SELECT S.pk_clg_degree_seat_dtl AS id,
                   ISNULL(ASes.sessionname, CAST(S.fk_sessionid AS VARCHAR(15))) AS session_name,
                   ISNULL(C.collegename, '-') AS collegename,
                   ISNULL(D.degreename, '-') AS degreename,
                   ISNULL(B.Branchname, 'General') AS branch_name,
                   ISNULL(S.totseat, 0) AS totseat
            FROM SMS_Clg_DegreeSeat_dtl S
            LEFT JOIN SMS_AcademicSession_Mst ASes ON S.fk_sessionid = ASes.pk_sessionid
            LEFT JOIN SMS_College_Mst C ON S.fk_collegeid = C.pk_collegeid
            LEFT JOIN SMS_Degree_Mst D ON S.fk_degreeid = D.pk_degreeid
            LEFT JOIN SMS_BranchMst B ON S.fk_branchid = B.Pk_BranchId
            WHERE {w_sql}
            ORDER BY S.fk_sessionid DESC, C.collegename, D.degreename
            OFFSET {offset} ROWS FETCH NEXT {fetch_limit} ROWS ONLY
        """, params)
        if exp in ('pdf', 'excel'):
            headers = ['S.No.', 'Academic Session', 'College Name', 'Degree Name', 'Branch / Specialization', 'Total Intake Seats']
            data = [[i, r['session_name'], r['collegename'], r['degreename'], r['branch_name'], r['totseat']] for i, r in enumerate(rows, 1)]
            title = 'PREADMISSION — COLLEGE & DEGREE SEAT INTAKE MATRIX'

    if exp in ('pdf', 'excel'):
        if exp == 'excel':
            return _export_styled_excel(f'preadmission_{tab}.xlsx', title, headers, data)
        buf = generate_crystal_pdf(
            title=title,
            subtitle=f"CCS HAU, Hisar | Academic Session: {ses_name} | Generated: {datetime.now().strftime('%d/%m/%Y')}",
            filters_meta={'Tab': tab.title(), 'Records': len(data)},
            headers=headers, rows=data, landscape_mode=True,
            signature_labels=['Admission Clerk', 'Assistant Registrar (Acad.)', 'Registrar'],
        )
        resp = make_response(buf.getvalue())
        resp.headers['Content-Type'] = 'application/pdf'
        resp.headers['Content-Disposition'] = f'inline; filename="{safe_filename(f"preadmission_{tab}.pdf")}"'
        return resp

    pagination, page_range = _paginate_meta(page, per_page, total)
    pay_years = list(range(2026, 2016, -1))
    return render_template(
        'preadmission/dashboard.html',
        sessions=sessions, colleges=colleges, degrees=degrees, pay_years=pay_years,
        filters={
            'session_id': session_id, 'college_id': college_id, 'degree_id': degree_id,
            'tab': tab, 'q': q, 'pay_status': pay_status, 'pay_year': pay_year, 'src': src,
        },
        kpis=kpis, rows=rows, pagination=pagination, page_range=page_range,
    )


@preadmission_bp.route('/api/dashboard_stats')
def api_preadm_dashboard_stats():
    session_id = safe_int(request.args.get('session_id'), 0)
    college_id = safe_int(request.args.get('college_id'), 0)
    degree_id = safe_int(request.args.get('degree_id'), 0)

    cache_key = ('preadm_dash_v2', session_id, college_id, degree_id)
    cached, hit = data_cache.get(cache_key)
    if hit:
        return jsonify(cached)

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

    pay_tot = DB.fetch_one("""
        SELECT
            SUM(CASE WHEN ResponseCode = '0' OR LOWER(ISNULL(ResponseMessage,'')) LIKE '%succ%' THEN 1 ELSE 0 END) AS ok_cnt,
            SUM(CASE WHEN NOT (ResponseCode = '0' OR LOWER(ISNULL(ResponseMessage,'')) LIKE '%succ%') THEN 1 ELSE 0 END) AS fail_cnt
        FROM PA_OnlinePayment_Detail
    """) or {}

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
