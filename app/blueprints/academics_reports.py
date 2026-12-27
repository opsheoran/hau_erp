from datetime import datetime
from functools import wraps
from flask import Blueprint, render_template, request, jsonify, session, redirect, url_for, flash
from app.db import DB
from app.models import AcademicsModel, InfrastructureModel, NavModel
from app.utils import clean_json_data
from app.blueprints.academics_report_utils import export_academic_report

academics_reports_bp = Blueprint('academics_reports', __name__)


@academics_reports_bp.before_request
def ensure_module():
    if 'user_id' not in session:
        if request.path.startswith('/academics/api/') or request.is_json:
            return jsonify({'error': 'Unauthorized'}), 401
        return redirect(url_for('auth.login'))
    session['current_module_id'] = 55


def permission_required(page_caption):
    def decorator(f):
        @wraps(f)
        def decorated_function(*args, **kwargs):
            if 'user_id' not in session:
                return redirect(url_for('auth.login'))
            perm = NavModel.check_permission(session['user_id'], session.get('selected_loc'), page_caption)
            if not perm or not perm.get('AllowView'):
                return redirect(url_for('main.index'))
            return f(*args, **kwargs)
        return decorated_function
    return decorator


def _get_colleges():
    loc_id = session.get('selected_loc')
    if loc_id:
        rows = DB.fetch_all(
            "SELECT pk_collegeid as id, collegename + ' (' + ISNULL(collegecode, '') + ')' as name FROM SMS_College_Mst WHERE fk_locid = ? ORDER BY collegename",
            [loc_id],
        )
        if rows:
            return rows
    return DB.fetch_all(
        "SELECT pk_collegeid as id, collegename + ' (' + ISNULL(collegecode, '') + ')' as name FROM SMS_College_Mst ORDER BY collegename"
    )


def _base_lookups(filters):
    cid = filters.get('college_id')
    did = filters.get('degree_id')
    return {
        'colleges': _get_colleges(),
        'sessions': InfrastructureModel.get_sessions(),
        'degrees': AcademicsModel.get_college_all_degrees(cid) if cid else AcademicsModel.get_all_degrees(),
        'semesters': InfrastructureModel.get_all_semesters(),
        'branches': AcademicsModel.get_college_degree_specializations(cid, did) if (cid and did) else [],
        'years': AcademicsModel.get_degree_years(),
    }


def _meta(filters):
    def _one(sql, val):
        if not val:
            return 'All'
        r = DB.fetch_one(sql, [val])
        return (list(r.values())[0] if r else 'All') or 'All'
    return {
        'College': _one("SELECT collegename FROM SMS_College_Mst WHERE pk_collegeid = ?", filters.get('college_id')),
        'Session': _one("SELECT sessionname FROM SMS_AcademicSession_Mst WHERE pk_sessionid = ?", filters.get('session_id')),
        'Degree': _one("SELECT degreename FROM SMS_Degree_Mst WHERE pk_degreeid = ?", filters.get('degree_id')),
        'Semester': _one("SELECT semester_roman FROM SMS_Semester_Mst WHERE pk_semesterid = ?", filters.get('semester_id')),
        'Specialization': _one("SELECT Branchname FROM SMS_BranchMst WHERE Pk_BranchId = ?", filters.get('branch_id')),
    }


def _parse_dmy(val):
    s = (val or '').strip()
    if not s:
        return None
    for fmt in ('%d/%m/%Y', '%Y-%m-%d', '%d-%m-%Y'):
        try:
            return datetime.strptime(s, fmt).strftime('%Y-%m-%d')
        except ValueError:
            continue
    return None


def _reg_type_clause(rpt_type, alias='S'):
    rt = str(rpt_type or '0').strip()
    if rt == '1':
        return f" AND ISNULL({alias}.IsRegCancel, 0) = 1"
    if rt == '2':
        return ""
    return f" AND ISNULL({alias}.IsRegCancel, 0) = 0"


# ---------------------------------------------------------------------------
# Shared Report Lookup APIs
# ---------------------------------------------------------------------------
@academics_reports_bp.route('/api/state/<int:state_id>/districts')
def api_state_districts(state_id):
    rows = DB.fetch_all(
        "SELECT pk_districid as id, Description as name FROM distric_mst WHERE fk_Stateid = ? ORDER BY Description",
        [state_id],
    )
    return jsonify(clean_json_data(rows))


@academics_reports_bp.route('/api/report_courses')
def api_report_courses():
    session_id = request.args.get('session_id', type=int)
    college_id = request.args.get('college_id', type=int)
    degree_id = request.args.get('degree_id', type=int)
    semester_id = request.args.get('semester_id', type=int)
    if session_id or college_id or degree_id or semester_id:
        sql = """
            SELECT DISTINCT TOP 500 C.pk_courseid as id,
                   ISNULL(C.coursecode, '') + ' - ' + ISNULL(C.coursename, '') as name
            FROM SMS_StuCourseAllocation SCA
            INNER JOIN SMS_Student_Mst S ON SCA.fk_sturegid = S.pk_sid
            INNER JOIN SMS_Course_Mst C ON SCA.fk_courseid = C.pk_courseid
            LEFT JOIN SMS_DegreeCycle_Mst DC ON SCA.fk_degreecycleid = DC.pk_degreecycleid
            WHERE 1=1
        """
        params = []
        if session_id:
            sql += " AND SCA.fk_dgacasessionid = ?"
            params.append(session_id)
        if college_id:
            sql += " AND S.fk_collegeid = ?"
            params.append(college_id)
        if degree_id:
            sql += " AND S.fk_degreeid = ?"
            params.append(degree_id)
        if semester_id:
            sql += " AND DC.fk_semesterid = ?"
            params.append(semester_id)
        sql += " ORDER BY name"
        rows = DB.fetch_all(sql, params)
        if rows:
            return jsonify(clean_json_data(rows))
    rows = DB.fetch_all(
        "SELECT pk_courseid as id, ISNULL(coursecode,'') + ' - ' + ISNULL(coursename,'') as name FROM SMS_Course_Mst WHERE ISNULL(isobsolete,0)=0 ORDER BY coursecode"
    )
    return jsonify(clean_json_data(rows))


# ===========================================================================
# BATCH 7 — ADMISSION MISCELLANEOUS REPORTS (Mwpid=4735 — 10 Tabs)
# ===========================================================================

# Tab 1: Registration Number Generation
@academics_reports_bp.route('/report_registration_no_generation', methods=['GET', 'POST'])
@permission_required('Registration Number Generation')
def report_registration_no_generation():
    filters = {
        'college_id': request.values.get('college_id', type=int),
        'session_id': request.values.get('session_id', type=int),
        'degree_id': request.values.get('degree_id', type=int),
        'semester_id': request.values.get('semester_id', type=int),
        'branch_id': request.values.get('branch_id', type=int),
        'year_id': request.values.get('year_id', type=int),
        'rpt_type': request.values.get('rpt_type', '0'),
        'rpt_format': request.values.get('rpt_format', '3'),
    }
    if request.method == 'POST':
        sql = f"""
            SELECT TOP 1500
                COALESCE(NULLIF(LTRIM(RTRIM(S.AdmissionNo)), ''), '-') AS AdmissionNo,
                COALESCE(NULLIF(LTRIM(RTRIM(S.enrollmentno)), ''), '-') AS enrollmentno,
                S.fullname,
                ISNULL(S.fname, '') AS fname,
                ISNULL(S.gender, '') AS gender,
                ISNULL(CAT.category, '') AS category,
                ISNULL(B.Branchname, '-') AS Branchname,
                CASE WHEN ISNULL(S.IsRegCancel, 0) = 1 THEN 'Cancelled' ELSE 'Registered' END AS status_txt
            FROM SMS_Student_Mst S
            LEFT JOIN SMS_DegreeCycle_Mst DC ON S.fk_degreecycleidcurrent = DC.pk_degreecycleid
            LEFT JOIN SMS_BranchMst B ON S.fk_branchid = B.Pk_BranchId
            LEFT JOIN SMS_Category_Mst CAT ON S.fk_catid = CAT.pk_catid
            WHERE 1=1 {_reg_type_clause(filters['rpt_type'], 'S')}
        """
        params = []
        if filters['college_id']:
            sql += " AND S.fk_collegeid = ?"
            params.append(filters['college_id'])
        if filters['session_id']:
            sql += " AND (S.fk_curr_session = ? OR S.fk_adm_session = ?)"
            params.extend([filters['session_id'], filters['session_id']])
        if filters['degree_id']:
            sql += " AND S.fk_degreeid = ?"
            params.append(filters['degree_id'])
        if filters['semester_id']:
            sql += " AND DC.fk_semesterid = ?"
            params.append(filters['semester_id'])
        if filters['branch_id']:
            sql += " AND S.fk_branchid = ?"
            params.append(filters['branch_id'])
        sql += " ORDER BY S.AdmissionNo, S.fullname"
        data = DB.fetch_all(sql, params)
        m = _meta(filters)
        rows = [
            [i, r['AdmissionNo'], r['enrollmentno'], r['fullname'], r['fname'], r['gender'], r['category'], r['Branchname'], r['status_txt']]
            for i, r in enumerate(data, 1)
        ]
        return export_academic_report(
            title='REGISTRATION NO. GENERATION REPORT',
            subtitle=f"College: {m['College']} | Session: {m['Session']} | Degree: {m['Degree']}",
            filters_meta=m,
            headers=['S.No.', 'Admission No.', 'Enrollment No.', 'Student Name', "Father's Name", 'Gender', 'Category', 'Specialization', 'Status'],
            rows=rows,
            rpt_format=filters['rpt_format'],
            filename_base='Registration_No_Generation_Report',
            landscape_mode=True,
            col_width_ratios=[0.05, 0.12, 0.12, 0.19, 0.16, 0.06, 0.09, 0.13, 0.08],
        )
    return render_template('academics/report_registration_no_generation.html', lookups=_base_lookups(filters), filters=filters)


# Tab 2: Registration No. Certificate
@academics_reports_bp.route('/report_registration_no_certificate', methods=['GET', 'POST'])
@permission_required('Registration No. Certificate')
def report_registration_no_certificate():
    filters = {
        'college_id': request.values.get('college_id', type=int),
        'session_id': request.values.get('session_id', type=int),
        'degree_id': request.values.get('degree_id', type=int),
        'branch_id': request.values.get('branch_id', type=int),
        'rpt_sel': request.values.get('rpt_sel', '1'),
        'enrollmentno': (request.values.get('enrollmentno') or '').strip(),
        'rpt_type': request.values.get('rpt_type', '0'),
    }
    if request.method == 'POST':
        sql = f"""
            SELECT TOP 1000
                COALESCE(NULLIF(LTRIM(RTRIM(S.enrollmentno)), ''), NULLIF(LTRIM(RTRIM(S.AdmissionNo)), ''), '-') AS enrollmentno,
                COALESCE(NULLIF(LTRIM(RTRIM(S.AdmissionNo)), ''), '-') AS AdmissionNo,
                S.fullname,
                ISNULL(S.fname, '') AS fname,
                ISNULL(S.mname, '') AS mname,
                CONVERT(VARCHAR(10), S.dob, 103) AS dob,
                CONVERT(VARCHAR(10), S.date_of_adm, 103) AS doa,
                ISNULL(C.collegecode, '') AS collegecode,
                ISNULL(C.collegename, '') AS collegename,
                ISNULL(D.degreename, '') AS degreename,
                ISNULL(B.Branchname, '-') AS Branchname,
                ISNULL(S.phoneno, '') AS phoneno
            FROM SMS_Student_Mst S
            LEFT JOIN SMS_College_Mst C ON S.fk_collegeid = C.pk_collegeid
            LEFT JOIN SMS_Degree_Mst D ON S.fk_degreeid = D.pk_degreeid
            LEFT JOIN SMS_BranchMst B ON S.fk_branchid = B.Pk_BranchId
            WHERE 1=1 {_reg_type_clause(filters['rpt_type'], 'S')}
        """
        params = []
        if filters['college_id']:
            sql += " AND S.fk_collegeid = ?"
            params.append(filters['college_id'])
        if filters['session_id']:
            sql += " AND S.fk_adm_session = ?"
            params.append(filters['session_id'])
        if filters['degree_id']:
            sql += " AND S.fk_degreeid = ?"
            params.append(filters['degree_id'])
        if filters['branch_id']:
            sql += " AND S.fk_branchid = ?"
            params.append(filters['branch_id'])
        if filters['enrollmentno']:
            sql += " AND (S.enrollmentno LIKE ? OR S.AdmissionNo LIKE ?)"
            pat = f"%{filters['enrollmentno']}%"
            params.extend([pat, pat])
        sql += " ORDER BY S.enrollmentno, S.fullname"
        data = DB.fetch_all(sql, params)
        if not data:
            flash('No student records found for the selected filters.', 'warning')
            return redirect(url_for('academics_reports.report_registration_no_certificate'))
        m = _meta(filters)
        is_bio = str(filters['rpt_sel']) == '2'
        if not is_bio:
            from flask import make_response
            from app.certificate_pdf_engine import generate_admission_certificate_pdf
            buf = generate_admission_certificate_pdf(data)
            resp = make_response(buf.getvalue())
            resp.headers['Content-Type'] = 'application/pdf'
            resp.headers['Content-Disposition'] = 'inline; filename="Admission_Certificate.pdf"'
            return resp
        headers = ['S.No.', 'Enrollment No.', 'Student Name', "Father's Name", "Mother's Name", 'DOB', 'Adm Date', 'Specialization', 'Phone']
        rows = [[i, r['enrollmentno'], r['fullname'], r['fname'], r['mname'], r['dob'] or '', r['doa'] or '', r['Branchname'], r['phoneno']] for i, r in enumerate(data, 1)]
        ratios = [0.05, 0.13, 0.17, 0.14, 0.14, 0.09, 0.09, 0.11, 0.08]
        ttl = 'REGISTRATION NO. CERTIFICATE — ADMISSION BIODATA'
        return export_academic_report(
            title=ttl,
            subtitle=f"College: {m['College']} | Admitted Session: {m['Session']} | Degree: {m['Degree']}",
            filters_meta=m,
            headers=headers,
            rows=rows,
            rpt_format='3',
            filename_base='Registration_No_Certificate',
            landscape_mode=True,
            col_width_ratios=ratios,
        )
    return render_template('academics/report_registration_no_certificate.html', lookups=_base_lookups(filters), filters=filters)


# Tab 3: Admission No Certificate (Live Title: ADMISSION NO. NOTIFICATION)
@academics_reports_bp.route('/report_admission_no_certificate', methods=['GET', 'POST'])
@permission_required('Admission No Certificate')
def report_admission_no_certificate():
    filters = {
        'college_id': request.values.get('college_id', type=int),
        'session_id': request.values.get('session_id', type=int),
        'degree_id': request.values.get('degree_id', type=int),
        'branch_id': request.values.get('branch_id', type=int),
        'rpt_type': request.values.get('rpt_type', '0'),
        'rpt_format': request.values.get('rpt_format', '3'),
    }
    if request.method == 'POST':
        sql = f"""
            SELECT TOP 2000
                LTRIM(RTRIM(ISNULL(S.fullname, ''))) AS fullname,
                COALESCE(NULLIF(LTRIM(RTRIM(S.manualRegno)), ''), NULLIF(LTRIM(RTRIM(S.enrollmentno)), ''), '') AS reg_no,
                COALESCE(NULLIF(LTRIM(RTRIM(S.enrollmentno)), ''), NULLIF(LTRIM(RTRIM(S.AdmissionNo)), ''), '') AS adm_no
            FROM SMS_Student_Mst S
            WHERE 1=1 {_reg_type_clause(filters['rpt_type'], 'S')}
        """
        params = []
        if filters['college_id']:
            sql += " AND S.fk_collegeid = ?"
            params.append(filters['college_id'])
        if filters['session_id']:
            sql += " AND S.fk_adm_session = ?"
            params.append(filters['session_id'])
        if filters['degree_id']:
            sql += " AND S.fk_degreeid = ?"
            params.append(filters['degree_id'])
        if filters['branch_id']:
            sql += " AND S.fk_branchid = ?"
            params.append(filters['branch_id'])
        sql += " ORDER BY LEN(COALESCE(NULLIF(LTRIM(RTRIM(S.enrollmentno)), ''), NULLIF(LTRIM(RTRIM(S.AdmissionNo)), ''), '')), COALESCE(NULLIF(LTRIM(RTRIM(S.enrollmentno)), ''), NULLIF(LTRIM(RTRIM(S.AdmissionNo)), ''), ''), S.fullname"
        data = DB.fetch_all(sql, params)
        if not data:
            flash('No Record Found!', 'warning')
            return redirect(url_for('academics_reports.report_admission_no_certificate'))

        fmt = str(filters['rpt_format'] or '3').strip()
        if fmt == '2':
            import io, xlsxwriter
            from flask import send_file
            out = io.BytesIO()
            wb = xlsxwriter.Workbook(out, {'in_memory': True})
            ws = wb.add_worksheet('Admission No Notification')
            bdr = {'border': 1, 'border_color': '#000000'}
            f_u = wb.add_format({'bold': True, 'font_size': 13, 'align': 'center', 'valign': 'vcenter', 'font_name': 'Verdana'})
            f_t = wb.add_format({'bold': True, 'font_size': 10.5, 'align': 'center', 'valign': 'vcenter', 'font_name': 'Verdana'})
            f_h = wb.add_format({'bold': True, 'font_size': 9.5, 'align': 'center', 'valign': 'vcenter', 'font_name': 'Verdana', **bdr})
            f_c = wb.add_format({'font_size': 9.5, 'align': 'center', 'valign': 'vcenter', 'font_name': 'Verdana', **bdr})
            f_l = wb.add_format({'font_size': 9.5, 'align': 'left', 'valign': 'vcenter', 'font_name': 'Verdana', **bdr})
            ws.merge_range(0, 0, 0, 3, 'CHAUDHARY CHARAN SINGH HARYANA AGRICULTURE UNIVERSITY', f_u)
            ws.merge_range(1, 0, 1, 3, 'ADMISSION NO. NOTIFICATION', f_t)
            for ci, h in enumerate(['S.No.', 'Student Name', 'Reg. No.', 'Admission No.']):
                ws.write(3, ci, h, f_h)
            ws.set_row(3, 24)
            ws.set_column(0, 0, 8)
            ws.set_column(1, 1, 34)
            ws.set_column(2, 2, 20)
            ws.set_column(3, 3, 24)
            for idx, r in enumerate(data, 1):
                rr = 3 + idx
                ws.write(rr, 0, idx, f_c)
                ws.write(rr, 1, r['fullname'], f_l)
                ws.write(rr, 2, r['reg_no'], f_c)
                ws.write(rr, 3, r['adm_no'], f_c)
                ws.set_row(rr, 22)
            wb.close()
            out.seek(0)
            return send_file(out, as_attachment=True, download_name='Admission_No_Notification.xlsx',
                             mimetype='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet')

        if fmt == '1':
            from flask import make_response
            from html import escape as html_esc
            trs = ''.join(
                f"<tr><td align='center'>{idx}</td><td>{html_esc(r['fullname'])}</td>"
                f"<td align='center'>{html_esc(r['reg_no'])}</td><td align='center'>{html_esc(r['adm_no'])}</td></tr>"
                for idx, r in enumerate(data, 1)
            )
            doc_html = (
                "<html><head><meta charset='utf-8'><style>"
                "body{font-family:Verdana,Arial,sans-serif;font-size:10pt;color:#000;}"
                "table{width:100%;border-collapse:collapse;margin-top:12px;}"
                "th,td{border:1px solid #000;padding:8px 6px;font-size:9.5pt;}"
                "th{font-weight:bold;text-align:center;background:#fff;}"
                "</style></head><body>"
                "<h3 style='text-align:center;margin:2px 0;'>CHAUDHARY CHARAN SINGH HARYANA<br/>AGRICULTURE UNIVERSITY</h3>"
                "<h4 style='text-align:center;margin:10px 0;'>ADMISSION NO. NOTIFICATION</h4>"
                "<table><thead><tr>"
                "<th width='9%'>S.No.</th><th width='37%'>Student Name</th>"
                "<th width='20%'>Reg. No.</th><th width='34%'>Admission No.</th>"
                f"</tr></thead><tbody>{trs}</tbody></table></body></html>"
            )
            resp = make_response(doc_html.encode('utf-8'))
            resp.headers['Content-Type'] = 'application/msword; charset=utf-8'
            resp.headers['Content-Disposition'] = 'attachment; filename="Admission_No_Notification.doc"'
            return resp

        # PDF Format (Exact Live ADMISSION NO. NOTIFICATION Layout)
        import io, os
        from flask import current_app, make_response
        from xml.sax.saxutils import escape as xml_esc
        from reportlab.lib.pagesizes import A4
        from reportlab.lib import colors
        from reportlab.lib.styles import ParagraphStyle
        from reportlab.lib.enums import TA_CENTER, TA_LEFT
        from reportlab.platypus import SimpleDocTemplate, Table, TableStyle, Paragraph, Spacer, Image as RLImage

        pdf_buf = io.BytesIO()
        doc = SimpleDocTemplate(
            pdf_buf,
            pagesize=A4,
            leftMargin=18,
            rightMargin=18,
            topMargin=18,
            bottomMargin=18,
            title='ADMISSION NO. NOTIFICATION',
        )
        usable_w = A4[0] - 36  # ~559pt

        st_univ = ParagraphStyle('univ', fontName='Helvetica-Bold', fontSize=14, leading=19, alignment=TA_LEFT, textColor=colors.black)
        st_sub = ParagraphStyle('sub', fontName='Helvetica-Bold', fontSize=11, leading=15, alignment=TA_CENTER, textColor=colors.black)
        st_th = ParagraphStyle('th', fontName='Helvetica-Bold', fontSize=10, leading=13, alignment=TA_CENTER, textColor=colors.black)
        st_td_l = ParagraphStyle('tdl', fontName='Helvetica', fontSize=10, leading=13, alignment=TA_LEFT, textColor=colors.black)
        st_td_c = ParagraphStyle('tdc', fontName='Helvetica', fontSize=10, leading=13, alignment=TA_CENTER, textColor=colors.black)

        story = []
        logo_path = os.path.join(current_app.root_path, 'static', 'images', 'logo.png')
        logo_flow = RLImage(logo_path, width=102, height=102) if os.path.exists(logo_path) else Paragraph('', st_univ)

        hdr_right = [
            Spacer(1, 10),
            Paragraph('CHAUDHARY CHARAN SINGH HARYANA<br/>AGRICULTURE UNIVERSITY', st_univ),
            Spacer(1, 22),
            Paragraph('ADMISSION NO. NOTIFICATION', st_sub),
        ]
        hdr_tbl = Table([[logo_flow, hdr_right]], colWidths=[116, usable_w - 116])
        hdr_tbl.setStyle(TableStyle([
            ('VALIGN', (0, 0), (-1, -1), 'TOP'),
            ('LEFTPADDING', (0, 0), (-1, -1), 0),
            ('RIGHTPADDING', (0, 0), (-1, -1), 0),
            ('TOPPADDING', (0, 0), (-1, -1), 0),
            ('BOTTOMPADDING', (0, 0), (-1, -1), 0),
        ]))
        story.append(hdr_tbl)
        story.append(Spacer(1, 14))

        tbl_data = [[
            Paragraph('S.No.', st_th),
            Paragraph('Student Name', st_th),
            Paragraph('Reg. No.', st_th),
            Paragraph('Admission No.', st_th),
        ]]
        for idx, r in enumerate(data, 1):
            tbl_data.append([
                Paragraph(str(idx), st_td_c),
                Paragraph(xml_esc(r['fullname']), st_td_l),
                Paragraph(xml_esc(r['reg_no']), st_td_c),
                Paragraph(xml_esc(r['adm_no']), st_td_c),
            ])

        w_sno = 52
        w_name = 205
        w_reg = 112
        w_adm = usable_w - w_sno - w_name - w_reg  # 190
        grid_tbl = Table(tbl_data, colWidths=[w_sno, w_name, w_reg, w_adm], repeatRows=1)
        grid_tbl.setStyle(TableStyle([
            ('GRID', (0, 0), (-1, -1), 0.7, colors.black),
            ('VALIGN', (0, 0), (-1, 0), 'MIDDLE'),
            ('VALIGN', (0, 1), (-1, -1), 'MIDDLE'),
            ('TOPPADDING', (0, 0), (-1, 0), 7),
            ('BOTTOMPADDING', (0, 0), (-1, 0), 7),
            ('TOPPADDING', (0, 1), (-1, -1), 11),
            ('BOTTOMPADDING', (0, 1), (-1, -1), 11),
            ('LEFTPADDING', (0, 0), (-1, -1), 6),
            ('RIGHTPADDING', (0, 0), (-1, -1), 6),
        ]))
        story.append(grid_tbl)

        doc.build(story)
        pdf_buf.seek(0)
        resp = make_response(pdf_buf.getvalue())
        resp.headers['Content-Type'] = 'application/pdf'
        resp.headers['Content-Disposition'] = 'inline; filename="Admission_No_Notification.pdf"'
        return resp
    return render_template('academics/report_admission_no_certificate.html', lookups=_base_lookups(filters), filters=filters)


# Tab 4: Admission Register
@academics_reports_bp.route('/report_admission_register', methods=['GET', 'POST'])
@permission_required('Admission Register')
def report_admission_register():
    filters = {
        'college_id': request.values.get('college_id', type=int),
        'session_id': request.values.get('session_id', type=int),
        'degree_id': request.values.get('degree_id', type=int),
        'branch_id': request.values.get('branch_id', type=int),
        'report_type': request.values.get('report_type', '1'),
        'rpt_format': request.values.get('rpt_format', '3'),
    }
    if request.method == 'POST':
        phd_clause = " AND ISNULL(D.isphd, 0) = 1" if str(filters['report_type']) == '2' else ""
        sql = f"""
            SELECT TOP 1500
                COALESCE(NULLIF(LTRIM(RTRIM(S.AdmissionNo)), ''), '-') AS AdmissionNo,
                COALESCE(NULLIF(LTRIM(RTRIM(S.enrollmentno)), ''), '-') AS enrollmentno,
                S.fullname,
                ISNULL(S.fname, '') AS fname,
                ISNULL(S.gender, '') AS gender,
                CONVERT(VARCHAR(10), S.dob, 103) AS dob,
                CONVERT(VARCHAR(10), S.date_of_adm, 103) AS doa,
                ISNULL(CAT.category, '') AS category,
                ISNULL(ST.seatype, '') AS seattype,
                ISNULL(B.Branchname, '-') AS Branchname
            FROM SMS_Student_Mst S
            LEFT JOIN SMS_Degree_Mst D ON S.fk_degreeid = D.pk_degreeid
            LEFT JOIN SMS_BranchMst B ON S.fk_branchid = B.Pk_BranchId
            LEFT JOIN SMS_Category_Mst CAT ON S.fk_catid = CAT.pk_catid
            LEFT JOIN SMS_SeatType_Mst ST ON S.fk_seattypeid = ST.pk_seatypeid
            WHERE ISNULL(S.IsRegCancel, 0) = 0 {phd_clause}
        """
        params = []
        if filters['college_id']:
            sql += " AND S.fk_collegeid = ?"
            params.append(filters['college_id'])
        if filters['session_id']:
            sql += " AND S.fk_adm_session = ?"
            params.append(filters['session_id'])
        if filters['degree_id']:
            sql += " AND S.fk_degreeid = ?"
            params.append(filters['degree_id'])
        if filters['branch_id']:
            sql += " AND S.fk_branchid = ?"
            params.append(filters['branch_id'])
        sql += " ORDER BY S.AdmissionNo, S.fullname"
        data = DB.fetch_all(sql, params)
        m = _meta(filters)
        ttl = 'STUDENTS ADMITTED IN PH.D PROGRAMME' if str(filters['report_type']) == '2' else 'ADMISSION REGISTER REPORT'
        rows = [
            [i, r['AdmissionNo'], r['enrollmentno'], r['fullname'], r['fname'], r['gender'], r['dob'] or '', r['doa'] or '', r['category'], r['seattype'], r['Branchname']]
            for i, r in enumerate(data, 1)
        ]
        return export_academic_report(
            title=ttl,
            subtitle=f"College: {m['College']} | Admitted Session: {m['Session']} | Degree: {m['Degree']}",
            filters_meta=m,
            headers=['S.No.', 'Adm No.', 'Enroll No.', 'Student Name', "Father's Name", 'Gen', 'DOB', 'Adm Date', 'Category', 'Seat Type', 'Specialization'],
            rows=rows,
            rpt_format=filters['rpt_format'],
            filename_base='Admission_Register_Report',
            landscape_mode=True,
            col_width_ratios=[0.04, 0.10, 0.10, 0.16, 0.14, 0.04, 0.08, 0.08, 0.08, 0.08, 0.10],
        )
    return render_template('academics/report_admission_register.html', lookups=_base_lookups(filters), filters=filters)


# Tab 5: Registration Cancel [Report]
@academics_reports_bp.route('/report_registration_cancel', methods=['GET', 'POST'])
@permission_required('Registration Cancel')
def report_registration_cancel():
    filters = {
        'college_id': request.values.get('college_id', type=int),
        'session_id': request.values.get('session_id', type=int),
        'degree_id': request.values.get('degree_id', type=int),
        'branch_id': request.values.get('branch_id', type=int),
        'rpt_format': request.values.get('rpt_format', '3'),
    }
    if request.method == 'POST':
        sql = """
            SELECT TOP 1500
                COALESCE(NULLIF(LTRIM(RTRIM(S.AdmissionNo)), ''), NULLIF(LTRIM(RTRIM(S.enrollmentno)), ''), '-') AS AdmissionNo,
                S.fullname,
                ISNULL(S.fname, '') AS fname,
                ISNULL(D.degreename, '') AS degreename,
                ISNULL(B.Branchname, '-') AS Branchname,
                COALESCE(NULLIF(LTRIM(RTRIM(RC.Remarks)), ''), NULLIF(LTRIM(RTRIM(S.Remarks_For_RegCancel)), ''), '-') AS cancel_remarks
            FROM SMS_Student_Mst S
            LEFT JOIN SMS_RegCancel_Detail RC ON S.pk_sid = RC.fk_sturegid
            LEFT JOIN SMS_Degree_Mst D ON S.fk_degreeid = D.pk_degreeid
            LEFT JOIN SMS_BranchMst B ON S.fk_branchid = B.Pk_BranchId
            WHERE (ISNULL(S.IsRegCancel, 0) = 1 OR RC.fk_sturegid IS NOT NULL)
        """
        params = []
        if filters['college_id']:
            sql += " AND S.fk_collegeid = ?"
            params.append(filters['college_id'])
        if filters['session_id']:
            sql += " AND (S.RegCancelSession = ? OR S.fk_curr_session = ? OR S.fk_adm_session = ?)"
            params.extend([filters['session_id'], filters['session_id'], filters['session_id']])
        if filters['degree_id']:
            sql += " AND S.fk_degreeid = ?"
            params.append(filters['degree_id'])
        if filters['branch_id']:
            sql += " AND S.fk_branchid = ?"
            params.append(filters['branch_id'])
        sql += " ORDER BY S.fullname"
        data = DB.fetch_all(sql, params)
        m = _meta(filters)
        rows = [
            [i, r['AdmissionNo'], r['fullname'], r['fname'], r['degreename'], r['Branchname'], r['cancel_remarks']]
            for i, r in enumerate(data, 1)
        ]
        return export_academic_report(
            title='REGISTRATION CANCELLED REPORT',
            subtitle=f"College: {m['College']} | Session: {m['Session']} | Degree: {m['Degree']}",
            filters_meta=m,
            headers=['S.No.', 'Admission No.', 'Student Name', "Father's Name", 'Degree', 'Department', 'Cancellation Remarks'],
            rows=rows,
            rpt_format=filters['rpt_format'],
            filename_base='Registration_Cancelled_Report',
            landscape_mode=True,
            col_width_ratios=[0.06, 0.13, 0.19, 0.16, 0.14, 0.14, 0.18],
        )
    lk = _base_lookups(filters)
    lk['colleges'] = DB.fetch_all(
        "SELECT pk_collegeid as id, collegename + ' (' + ISNULL(collegecode, '') + ')' as name FROM SMS_College_Mst ORDER BY collegename"
    )
    return render_template('academics/report_registration_cancel.html', lookups=lk, filters=filters)


# Tab 6: Student Registration [Report]
@academics_reports_bp.route('/report_student_registration', methods=['GET', 'POST'])
@permission_required('Student Registration')
def report_student_registration():
    filters = {
        'student_name': (request.values.get('student_name') or '').strip(),
        'gender': (request.values.get('gender') or '').strip(),
        'college_id': request.values.get('college_id', type=int),
        'adm_session_id': request.values.get('adm_session_id', type=int),
        'session_id': request.values.get('session_id', type=int),
        'degree_id': request.values.get('degree_id', type=int),
        'semester_id': request.values.get('semester_id', type=int),
        'branch_id': request.values.get('branch_id', type=int),
        'state_id': request.values.get('state_id', type=int),
        'district_id': request.values.get('district_id', type=int),
        'seattype_id': request.values.get('seattype_id', type=int),
        'category_id': request.values.get('category_id', type=int),
        'religion_id': (request.values.get('religion_id') or '').strip(),
        'rpt_type': request.values.get('rpt_type', '0'),
        'rpt_format': request.values.get('rpt_format', '3'),
    }
    if request.method == 'POST':
        sql = f"""
            SELECT TOP 1500
                COALESCE(NULLIF(LTRIM(RTRIM(S.AdmissionNo)), ''), NULLIF(LTRIM(RTRIM(S.enrollmentno)), ''), '-') AS AdmissionNo,
                S.fullname,
                ISNULL(S.fname, '') AS fname,
                ISNULL(S.gender, '') AS gender,
                CONVERT(VARCHAR(10), S.dob, 103) AS dob,
                ISNULL(CAT.category, '') AS category,
                ISNULL(ST.seatype, '') AS seattype,
                ISNULL(CS.Description, '') AS state_name,
                ISNULL(DM.Description, '') AS dist_name,
                ISNULL(S.phoneno, '') AS phoneno
            FROM SMS_Student_Mst S
            LEFT JOIN SMS_DegreeCycle_Mst DC ON S.fk_degreecycleidcurrent = DC.pk_degreecycleid
            LEFT JOIN SMS_Category_Mst CAT ON S.fk_catid = CAT.pk_catid
            LEFT JOIN SMS_SeatType_Mst ST ON S.fk_seattypeid = ST.pk_seatypeid
            LEFT JOIN Common_State_mst CS ON S.fk_stateid = CS.pk_StateID
            LEFT JOIN distric_mst DM ON S.fk_districid = DM.pk_districid
            WHERE 1=1 {_reg_type_clause(filters['rpt_type'], 'S')}
        """
        params = []
        if filters['student_name']:
            sql += " AND S.fullname LIKE ?"
            params.append(f"%{filters['student_name']}%")
        if filters['gender'] in ('M', 'F'):
            sql += " AND UPPER(S.gender) = ?"
            params.append(filters['gender'])
        if filters['college_id']:
            sql += " AND S.fk_collegeid = ?"
            params.append(filters['college_id'])
        if filters['adm_session_id']:
            sql += " AND S.fk_adm_session = ?"
            params.append(filters['adm_session_id'])
        if filters['session_id']:
            sql += " AND S.fk_curr_session = ?"
            params.append(filters['session_id'])
        if filters['degree_id']:
            sql += " AND S.fk_degreeid = ?"
            params.append(filters['degree_id'])
        if filters['semester_id']:
            sql += " AND DC.fk_semesterid = ?"
            params.append(filters['semester_id'])
        if filters['branch_id']:
            sql += " AND S.fk_branchid = ?"
            params.append(filters['branch_id'])
        if filters['state_id']:
            sql += " AND S.fk_stateid = ?"
            params.append(filters['state_id'])
        if filters['district_id']:
            sql += " AND S.fk_districid = ?"
            params.append(filters['district_id'])
        if filters['seattype_id']:
            sql += " AND S.fk_seattypeid = ?"
            params.append(filters['seattype_id'])
        if filters['category_id']:
            sql += " AND S.fk_catid = ?"
            params.append(filters['category_id'])
        if filters['religion_id']:
            sql += " AND S.fk_religionid = ?"
            params.append(filters['religion_id'])
        sql += " ORDER BY S.fullname"
        data = DB.fetch_all(sql, params)
        m = _meta(filters)
        rows = [
            [i, r['AdmissionNo'], r['fullname'], r['fname'], r['gender'], r['dob'] or '', r['category'], r['seattype'], r['state_name'], r['dist_name'], r['phoneno']]
            for i, r in enumerate(data, 1)
        ]
        return export_academic_report(
            title='STUDENTS REGISTRATION DETAIL REPORT',
            subtitle=f"College: {m['College']} | Session: {m['Session']} | Degree: {m['Degree']}",
            filters_meta=m,
            headers=['S.No.', 'Adm/Enroll No.', 'Student Name', "Father's Name", 'Gen', 'DOB', 'Category', 'Seat Type', 'State', 'District', 'Phone'],
            rows=rows,
            rpt_format=filters['rpt_format'],
            filename_base='Students_Registration_Detail_Report',
            landscape_mode=True,
            col_width_ratios=[0.04, 0.11, 0.16, 0.14, 0.04, 0.08, 0.08, 0.08, 0.09, 0.09, 0.09],
        )

    lookups = _base_lookups(filters)
    lookups['states'] = DB.fetch_all("SELECT pk_StateID as id, Description as name FROM Common_State_mst ORDER BY Description")
    lookups['seattypes'] = DB.fetch_all("SELECT pk_seatypeid as id, seatype as name FROM SMS_SeatType_Mst ORDER BY seatype")
    lookups['categories'] = DB.fetch_all("SELECT pk_catid as id, category as name FROM SMS_Category_Mst ORDER BY category")
    lookups['religions'] = DB.fetch_all("SELECT pk_religionid as id, religiontype as name FROM Religion_Mst ORDER BY religiontype")
    return render_template('academics/report_student_registration.html', lookups=lookups, filters=filters)


# Tab 7: Student Enrolled Summary(For Teacher)
@academics_reports_bp.route('/report_student_enrolled_teacher', methods=['GET', 'POST'])
@permission_required('Student Enrolled Summary(For Teacher)')
def report_student_enrolled_teacher():
    filters = {
        'college_id': request.values.get('college_id', type=int),
        'session_id': request.values.get('session_id', type=int),
        'degree_id': request.values.get('degree_id', type=int),
        'semester_id': request.values.get('semester_id', type=int),
        'branch_id': request.values.get('branch_id', type=int),
        'year_id': request.values.get('year_id', type=int),
        'coursetype': (request.values.get('coursetype') or '').strip(),
        'batch_id': request.values.get('batch_id', type=int),
        'course_id': request.values.get('course_id', type=int),
        'rpt_format': request.values.get('rpt_format', '3'),
    }
    if request.method == 'POST':
        sql = """
            SELECT TOP 1500
                COALESCE(NULLIF(LTRIM(RTRIM(S.enrollmentno)), ''), NULLIF(LTRIM(RTRIM(S.AdmissionNo)), ''), '-') AS AdmissionNo,
                S.fullname,
                ISNULL(D.degreename, '') AS degreename,
                ISNULL(SEM.semester_roman, '') AS semester_roman,
                ISNULL(B.Branchname, '-') AS Branchname,
                C.coursecode,
                C.coursename
            FROM SMS_StuCourseAllocation SCA
            INNER JOIN SMS_Student_Mst S ON SCA.fk_sturegid = S.pk_sid
            INNER JOIN SMS_Course_Mst C ON SCA.fk_courseid = C.pk_courseid
            LEFT JOIN SMS_Degree_Mst D ON S.fk_degreeid = D.pk_degreeid
            LEFT JOIN SMS_DegreeCycle_Mst DC ON SCA.fk_degreecycleid = DC.pk_degreecycleid
            LEFT JOIN SMS_Semester_Mst SEM ON DC.fk_semesterid = SEM.pk_semesterid
            LEFT JOIN SMS_BranchMst B ON S.fk_branchid = B.Pk_BranchId
            WHERE 1=1
        """
        params = []
        if filters['college_id']:
            sql += " AND S.fk_collegeid = ?"
            params.append(filters['college_id'])
        if filters['session_id']:
            sql += " AND SCA.fk_dgacasessionid = ?"
            params.append(filters['session_id'])
        if filters['degree_id']:
            sql += " AND S.fk_degreeid = ?"
            params.append(filters['degree_id'])
        if filters['semester_id']:
            sql += " AND DC.fk_semesterid = ?"
            params.append(filters['semester_id'])
        if filters['branch_id']:
            sql += " AND S.fk_branchid = ?"
            params.append(filters['branch_id'])
        if filters['course_id']:
            sql += " AND SCA.fk_courseid = ?"
            params.append(filters['course_id'])
        if filters['batch_id']:
            if filters['coursetype'] == 'P':
                sql += " AND S.fk_batchid_Pr = ?"
            else:
                sql += " AND S.fk_batchid_Th = ?"
            params.append(filters['batch_id'])
        sql += " ORDER BY C.coursecode, S.fullname"
        data = DB.fetch_all(sql, params)
        m = _meta(filters)
        rows = [
            [i, r['AdmissionNo'], r['fullname'], r['degreename'], r['semester_roman'], r['Branchname'], r['coursecode'], r['coursename']]
            for i, r in enumerate(data, 1)
        ]
        return export_academic_report(
            title='STUDENT ENROLLED SUMMARY (FOR TEACHER)',
            subtitle=f"College: {m['College']} | Session: {m['Session']}",
            filters_meta=m,
            headers=['S.No.', 'Adm/Enroll No.', 'Student Name', 'Degree', 'Sem', 'Department', 'Course Code', 'Course Name'],
            rows=rows,
            rpt_format=filters['rpt_format'],
            filename_base='Student_Enrolled_Summary_Teacher',
            landscape_mode=True,
            col_width_ratios=[0.05, 0.13, 0.19, 0.14, 0.06, 0.14, 0.10, 0.19],
        )
    lookups = _base_lookups(filters)
    lookups['courses'] = DB.fetch_all("SELECT pk_courseid as id, ISNULL(coursecode,'') + ' - ' + ISNULL(coursename,'') as name FROM SMS_Course_Mst WHERE ISNULL(isobsolete,0)=0 ORDER BY coursecode")
    return render_template('academics/report_student_enrolled_teacher.html', lookups=lookups, filters=filters)


# Tab 8: Course Assignment Report(Card Entry)
@academics_reports_bp.route('/report_course_assignment_card', methods=['GET', 'POST'])
@permission_required('Course Assignment Report(Card Entry)')
def report_course_assignment_card():
    filters = {
        'college_id': request.values.get('college_id', type=int),
        'session_id': request.values.get('session_id', type=int),
        'degree_id': request.values.get('degree_id', type=int),
        'semester_id': request.values.get('semester_id', type=int),
        'branch_id': request.values.get('branch_id', type=int),
        'year_id': request.values.get('year_id', type=int),
        'course_id': request.values.get('course_id', type=int),
        'rpt_format': request.values.get('rpt_format', '3'),
    }
    if request.method == 'POST':
        sql = """
            SELECT TOP 1500
                COALESCE(NULLIF(LTRIM(RTRIM(S.enrollmentno)), ''), NULLIF(LTRIM(RTRIM(S.AdmissionNo)), ''), '-') AS AdmissionNo,
                S.fullname,
                ISNULL(S.fname, '') AS fname,
                ISNULL(B.Branchname, '-') AS Branchname,
                C.coursecode,
                C.coursename,
                CAST(ISNULL(SCA.crhrth,0) AS VARCHAR) + '+' + CAST(ISNULL(SCA.crhrpr,0) AS VARCHAR) AS credits
            FROM SMS_StuCourseAllocation SCA
            INNER JOIN SMS_Student_Mst S ON SCA.fk_sturegid = S.pk_sid
            INNER JOIN SMS_Course_Mst C ON SCA.fk_courseid = C.pk_courseid
            LEFT JOIN SMS_DegreeCycle_Mst DC ON SCA.fk_degreecycleid = DC.pk_degreecycleid
            LEFT JOIN SMS_BranchMst B ON S.fk_branchid = B.Pk_BranchId
            WHERE 1=1
        """
        params = []
        if filters['college_id']:
            sql += " AND S.fk_collegeid = ?"
            params.append(filters['college_id'])
        if filters['session_id']:
            sql += " AND SCA.fk_dgacasessionid = ?"
            params.append(filters['session_id'])
        if filters['degree_id']:
            sql += " AND S.fk_degreeid = ?"
            params.append(filters['degree_id'])
        if filters['semester_id']:
            sql += " AND DC.fk_semesterid = ?"
            params.append(filters['semester_id'])
        if filters['branch_id']:
            sql += " AND S.fk_branchid = ?"
            params.append(filters['branch_id'])
        if filters['course_id']:
            sql += " AND SCA.fk_courseid = ?"
            params.append(filters['course_id'])
        sql += " ORDER BY S.fullname, C.coursecode"
        data = DB.fetch_all(sql, params)
        m = _meta(filters)
        rows = [
            [i, r['AdmissionNo'], r['fullname'], r['fname'], r['Branchname'], r['coursecode'], r['coursename'], r['credits']]
            for i, r in enumerate(data, 1)
        ]
        return export_academic_report(
            title='COURSE ASSIGNMENT REPORT (CARD ENTRY)',
            subtitle=f"College: {m['College']} | Session: {m['Session']} | Degree: {m['Degree']} | Semester: {m['Semester']}",
            filters_meta=m,
            headers=['S.No.', 'Adm/Enroll No.', 'Student Name', "Father's Name", 'Department', 'Course Code', 'Course Name', 'Cr Hr'],
            rows=rows,
            rpt_format=filters['rpt_format'],
            filename_base='Course_Assignment_Card_Entry_Report',
            landscape_mode=True,
            col_width_ratios=[0.05, 0.13, 0.18, 0.15, 0.13, 0.10, 0.19, 0.07],
        )
    lookups = _base_lookups(filters)
    lookups['courses'] = DB.fetch_all("SELECT pk_courseid as id, ISNULL(coursecode,'') + ' - ' + ISNULL(coursename,'') as name FROM SMS_Course_Mst WHERE ISNULL(isobsolete,0)=0 ORDER BY coursecode")
    return render_template('academics/report_course_assignment_card.html', lookups=lookups, filters=filters)


# Tab 9: Student List CourseWise
@academics_reports_bp.route('/report_student_list_coursewise', methods=['GET', 'POST'])
@permission_required('Student List CourseWise')
def report_student_list_coursewise():
    filters = {
        'session_id': request.values.get('session_id', type=int),
        'course_id': request.values.get('course_id', type=int),
        'rpt_format': request.values.get('rpt_format', '3'),
    }
    if request.method == 'POST':
        sql = """
            SELECT TOP 1500
                COALESCE(NULLIF(LTRIM(RTRIM(S.enrollmentno)), ''), NULLIF(LTRIM(RTRIM(S.AdmissionNo)), ''), '-') AS AdmissionNo,
                S.fullname,
                ISNULL(COL.collegename, '') AS collegename,
                ISNULL(D.degreename, '') AS degreename,
                ISNULL(SEM.semester_roman, '') AS semester_roman,
                ISNULL(B.Branchname, '-') AS Branchname,
                C.coursecode + ' - ' + C.coursename AS course_title
            FROM SMS_StuCourseAllocation SCA
            INNER JOIN SMS_Student_Mst S ON SCA.fk_sturegid = S.pk_sid
            INNER JOIN SMS_Course_Mst C ON SCA.fk_courseid = C.pk_courseid
            LEFT JOIN SMS_College_Mst COL ON S.fk_collegeid = COL.pk_collegeid
            LEFT JOIN SMS_Degree_Mst D ON S.fk_degreeid = D.pk_degreeid
            LEFT JOIN SMS_DegreeCycle_Mst DC ON SCA.fk_degreecycleid = DC.pk_degreecycleid
            LEFT JOIN SMS_Semester_Mst SEM ON DC.fk_semesterid = SEM.pk_semesterid
            LEFT JOIN SMS_BranchMst B ON S.fk_branchid = B.Pk_BranchId
            WHERE 1=1
        """
        params = []
        if filters['session_id']:
            sql += " AND SCA.fk_dgacasessionid = ?"
            params.append(filters['session_id'])
        if filters['course_id']:
            sql += " AND SCA.fk_courseid = ?"
            params.append(filters['course_id'])
        sql += " ORDER BY COL.collegename, S.fullname"
        data = DB.fetch_all(sql, params)
        m = _meta(filters)
        if filters['course_id']:
            cr = DB.fetch_one("SELECT coursecode + ' - ' + coursename AS nm FROM SMS_Course_Mst WHERE pk_courseid = ?", [filters['course_id']])
            m['Course'] = cr['nm'] if cr else 'All'
        rows = [
            [i, r['AdmissionNo'], r['fullname'], r['collegename'], r['degreename'], r['semester_roman'], r['Branchname']]
            for i, r in enumerate(data, 1)
        ]
        return export_academic_report(
            title='STUDENT LIST COURSEWISE REPORT',
            subtitle=f"Session: {m['Session']} | Course: {m.get('Course', 'All')}",
            filters_meta={'Session': m['Session'], 'Course': m.get('Course', 'All')},
            headers=['S.No.', 'Adm/Enroll No.', 'Student Name', 'College', 'Degree', 'Sem', 'Specialization'],
            rows=rows,
            rpt_format=filters['rpt_format'],
            filename_base='Student_List_CourseWise_Report',
            landscape_mode=True,
            col_width_ratios=[0.05, 0.13, 0.20, 0.24, 0.16, 0.06, 0.16],
        )
    lookups = {
        'sessions': InfrastructureModel.get_sessions(),
        'courses': DB.fetch_all("SELECT pk_courseid as id, ISNULL(coursecode,'') + ' - ' + ISNULL(coursename,'') as name FROM SMS_Course_Mst WHERE ISNULL(isobsolete,0)=0 ORDER BY coursecode"),
    }
    return render_template('academics/report_student_list_coursewise.html', lookups=lookups, filters=filters)


# Tab 10: Fee Payment Status Report
@academics_reports_bp.route('/report_fee_payment_status', methods=['GET', 'POST'])
@permission_required('Fee Payment Status Report')
def report_fee_payment_status():
    filters = {
        'college_id': request.values.get('college_id', type=int),
        'session_id': request.values.get('session_id', type=int),
        'degree_id': request.values.get('degree_id', type=int),
        'semester_id': request.values.get('semester_id', type=int),
        'branch_id': request.values.get('branch_id', type=int),
        'from_date': (request.values.get('from_date') or '').strip(),
        'to_date': (request.values.get('to_date') or '').strip(),
        'rpt_format': request.values.get('rpt_format', '3'),
    }
    if request.method == 'POST':
        f_iso = _parse_dmy(filters['from_date'])
        t_iso = _parse_dmy(filters['to_date'])
        sql = """
            SELECT TOP 1500
                COALESCE(NULLIF(LTRIM(RTRIM(S.enrollmentno)), ''), NULLIF(LTRIM(RTRIM(S.AdmissionNo)), ''), '-') AS AdmissionNo,
                S.fullname,
                ISNULL(D.degreename, '') AS degreename,
                ISNULL(SEM.semester_roman, '') AS semester_roman,
                ISNULL(FC.ReceptNo, '-') AS receipt_no,
                CONVERT(VARCHAR(10), FC.Paydate, 103) AS pay_date,
                ISNULL(FC.Dueamt, 0) AS due_amt,
                ISNULL(FC.Payamt, 0) AS paid_amt,
                CASE WHEN FC.Pk_colId IS NOT NULL AND ISNULL(FC.Iscancel, 0) = 0 THEN 'Paid' ELSE 'Pending' END AS fee_status
            FROM SMS_Student_Mst S
            LEFT JOIN FMS_FeeCollection_Mst FC
              ON FC.Fk_Sid = S.pk_sid
             AND ISNULL(FC.Iscancel, 0) = 0
             AND (? IS NULL OR FC.CsessionId = ?)
             AND (? IS NULL OR FC.SemesterId = ?)
            LEFT JOIN SMS_Degree_Mst D ON S.fk_degreeid = D.pk_degreeid
            LEFT JOIN SMS_Semester_Mst SEM ON FC.SemesterId = SEM.pk_semesterid
            WHERE ISNULL(S.IsRegCancel, 0) = 0
        """
        params = [filters['session_id'], filters['session_id'], filters['semester_id'], filters['semester_id']]
        if filters['college_id']:
            sql += " AND S.fk_collegeid = ?"
            params.append(filters['college_id'])
        if filters['session_id']:
            sql += " AND (S.fk_curr_session = ? OR FC.CsessionId = ?)"
            params.extend([filters['session_id'], filters['session_id']])
        if filters['degree_id']:
            sql += " AND S.fk_degreeid = ?"
            params.append(filters['degree_id'])
        if filters['branch_id']:
            sql += " AND S.fk_branchid = ?"
            params.append(filters['branch_id'])
        if f_iso:
            sql += " AND CONVERT(DATE, FC.Paydate) >= ?"
            params.append(f_iso)
        if t_iso:
            sql += " AND CONVERT(DATE, FC.Paydate) <= ?"
            params.append(t_iso)
        sql += " ORDER BY S.fullname, FC.Paydate DESC"
        data = DB.fetch_all(sql, params)
        m = _meta(filters)
        if filters['from_date']:
            m['From Date'] = filters['from_date']
        if filters['to_date']:
            m['To Date'] = filters['to_date']
        tot_due = sum(float(r['due_amt'] or 0) for r in data)
        tot_paid = sum(float(r['paid_amt'] or 0) for r in data)
        rows = [
            [
                i, r['AdmissionNo'], r['fullname'], r['degreename'], r['semester_roman'],
                r['receipt_no'], r['pay_date'] or '-',
                f"{float(r['due_amt'] or 0):,.2f}", f"{float(r['paid_amt'] or 0):,.2f}", r['fee_status'],
            ]
            for i, r in enumerate(data, 1)
        ]
        return export_academic_report(
            title='FEE PAYMENT STATUS REPORT',
            subtitle=f"College: {m['College']} | Session: {m['Session']}",
            filters_meta=m,
            headers=['S.No.', 'Adm/Enroll No.', 'Student Name', 'Degree', 'Sem', 'Receipt No.', 'Pay Date', 'Due Amt', 'Paid Amt', 'Status'],
            rows=rows,
            totals_row=['', '', 'TOTAL', '', '', '', '', f"{tot_due:,.2f}", f"{tot_paid:,.2f}", ''],
            rpt_format=filters['rpt_format'],
            filename_base='Fee_Payment_Status_Report',
            landscape_mode=True,
            right_align_cols={7, 8},
            col_width_ratios=[0.04, 0.11, 0.18, 0.14, 0.05, 0.11, 0.09, 0.10, 0.10, 0.08],
        )
    return render_template('academics/report_fee_payment_status.html', lookups=_base_lookups(filters), filters=filters)


# ===========================================================================
# BATCH 8 — ACADEMIC MISCELLANEOUS REPORTS (Mwpid=4736 — 11 Tabs)
#         + COURSE CONTENT UPLOAD REPORT (Mwpid=8474 — 1 Page)
# ===========================================================================

def _odd_even_clause(sem_parity, sem_alias='SEM'):
    p = str(sem_parity or '').strip()
    if p == '1':
        return f" AND ({sem_alias}.semesterorder % 2) = 1"
    if p == '2':
        return f" AND ({sem_alias}.semesterorder % 2) = 0"
    return ""


# Tab 1: counsellor or Advisory
@academics_reports_bp.route('/report_counsellor_advisory', methods=['GET', 'POST'])
@permission_required('counsellor or Advisory')
def report_counsellor_advisory():
    filters = {
        'college_id': request.values.get('college_id', type=int),
        'session_id': request.values.get('session_id', type=int),
        'degree_id': request.values.get('degree_id', type=int),
        'employee_id': (request.values.get('employee_id') or '').strip(),
        'semester_id': request.values.get('semester_id', type=int),
        'branch_id': request.values.get('branch_id', type=int),
        'rpt_format': request.values.get('rpt_format', '3'),
    }
    if request.method == 'POST':
        sql = """
            SELECT TOP 1500
                COALESCE(NULLIF(LTRIM(RTRIM(S.enrollmentno)), ''), NULLIF(LTRIM(RTRIM(S.AdmissionNo)), ''), '-') AS AdmissionNo,
                S.fullname,
                ISNULL(D.degreename, '') AS degreename,
                ISNULL(B.Branchname, '-') AS Branchname,
                ISNULL(E.empcode, '') AS empcode,
                ISNULL(E.empname, '-') AS advisor_name
            FROM SMS_StuGuideAlloc_Mst M
            INNER JOIN SMS_StuGuideAlloc_Dtl DT ON M.pk_stuguide_alloc = DT.fk_stuguide_alloc
            INNER JOIN SMS_Student_Mst S ON DT.fk_sturegid = S.pk_sid
            LEFT JOIN SAL_Employee_Mst E ON M.fk_empid = E.pk_empid
            LEFT JOIN SMS_Degree_Mst D ON M.fk_degreeid = D.pk_degreeid
            LEFT JOIN SMS_BranchMst B ON M.fk_branchid = B.Pk_BranchId
            WHERE 1=1
        """
        params = []
        if filters['college_id']:
            sql += " AND M.fk_collegeid = ?"
            params.append(filters['college_id'])
        if filters['session_id']:
            sql += " AND M.fk_sessionid = ?"
            params.append(filters['session_id'])
        if filters['degree_id']:
            sql += " AND M.fk_degreeid = ?"
            params.append(filters['degree_id'])
        if filters['semester_id']:
            sql += " AND M.fk_semesterid = ?"
            params.append(filters['semester_id'])
        if filters['branch_id']:
            sql += " AND M.fk_branchid = ?"
            params.append(filters['branch_id'])
        if filters['employee_id']:
            sql += " AND M.fk_empid = ?"
            params.append(filters['employee_id'])
        sql += " ORDER BY E.empname, S.fullname"
        data = DB.fetch_all(sql, params)
        m = _meta(filters)
        rows = [
            [i, r['AdmissionNo'], r['fullname'], r['degreename'], r['Branchname'], f"{r['empcode']} - {r['advisor_name']}".strip(' -')]
            for i, r in enumerate(data, 1)
        ]
        return export_academic_report(
            title='STUDENT COUNSELLOR / ADVISOR ALLOCATION REPORT',
            subtitle=f"College: {m['College']} | Session: {m['Session']} | Degree: {m['Degree']}",
            filters_meta=m,
            headers=['S.No.', 'Adm/Enroll No.', 'Student Name', 'Degree', 'Department', 'Advisor / Counsellor'],
            rows=rows,
            rpt_format=filters['rpt_format'],
            filename_base='Counsellor_Advisory_Allocation_Report',
            landscape_mode=True,
            col_width_ratios=[0.06, 0.14, 0.22, 0.18, 0.18, 0.22],
        )
    lookups = _base_lookups(filters)
    lookups['teachers'] = DB.fetch_all(
        "SELECT TOP 400 pk_empid as id, ISNULL(empcode,'') + ' - ' + ISNULL(empname,'') as name FROM SAL_Employee_Mst ORDER BY empname"
    )
    return render_template('academics/report_counsellor_advisory.html', lookups=lookups, filters=filters)


# Tab 2: Student Count Report
@academics_reports_bp.route('/report_student_count', methods=['GET', 'POST'])
@permission_required('Student Count Report')
def report_student_count():
    filters = {
        'college_id': request.values.get('college_id', type=int),
        'session_id': request.values.get('session_id', type=int),
        'deg_select': (request.values.get('deg_select') or 'ALL').strip().upper(),
        'degree_id': request.values.get('degree_id', type=int),
        'sem_parity': (request.values.get('sem_parity') or '').strip(),
        'is_nc': request.values.get('is_nc') in ('1', 'on', 'true', 'Y'),
        'rpt_format': request.values.get('rpt_format', '3'),
    }
    if request.method == 'POST':
        extra = _odd_even_clause(filters['sem_parity'], 'SEM')
        if filters['deg_select'] == 'UG':
            extra += " AND UPPER(ISNULL(DT.isug, 'U')) = 'U' AND ISNULL(D.isphd, 0) = 0"
        elif filters['deg_select'] == 'PG':
            extra += " AND (UPPER(ISNULL(DT.isug, '')) IN ('M', 'P') OR ISNULL(D.isphd, 0) = 1)"
        if filters['is_nc']:
            extra += " AND ISNULL(C.isNC, 0) = 1"
        sql = f"""
            SELECT
                ISNULL(COL.collegename, '-') AS collegename,
                ISNULL(D.degreename, '-') AS degreename,
                ISNULL(SEM.semester_roman, '-') AS semester_roman,
                COUNT(DISTINCT SCA.fk_sturegid) AS stu_cnt,
                COUNT(DISTINCT SCA.fk_courseid) AS course_cnt
            FROM SMS_StuCourseAllocation SCA
            INNER JOIN SMS_Student_Mst S ON SCA.fk_sturegid = S.pk_sid
            INNER JOIN SMS_Course_Mst C ON SCA.fk_courseid = C.pk_courseid
            LEFT JOIN SMS_College_Mst COL ON S.fk_collegeid = COL.pk_collegeid
            LEFT JOIN SMS_Degree_Mst D ON S.fk_degreeid = D.pk_degreeid
            LEFT JOIN SMS_DegreeType_Mst DT ON D.fk_degreetypeid = DT.pk_degreetypeid
            LEFT JOIN SMS_DegreeCycle_Mst DC ON SCA.fk_degreecycleid = DC.pk_degreecycleid
            LEFT JOIN SMS_Semester_Mst SEM ON DC.fk_semesterid = SEM.pk_semesterid
            WHERE ISNULL(S.IsRegCancel, 0) = 0 {extra}
        """
        params = []
        if filters['college_id']:
            sql += " AND S.fk_collegeid = ?"
            params.append(filters['college_id'])
        if filters['session_id']:
            sql += " AND SCA.fk_dgacasessionid = ?"
            params.append(filters['session_id'])
        if filters['degree_id']:
            sql += " AND S.fk_degreeid = ?"
            params.append(filters['degree_id'])
        sql += " GROUP BY COL.collegename, D.degreename, SEM.semester_roman, SEM.semesterorder ORDER BY COL.collegename, D.degreename, SEM.semesterorder"
        data = DB.fetch_all(sql, params)
        m = _meta(filters)
        m['Degree Group'] = filters['deg_select']
        if filters['sem_parity'] in ('1', '2'):
            m['Semester'] = 'Odd Semester' if filters['sem_parity'] == '1' else 'Even Semester'
        tot_s = sum(int(r['stu_cnt'] or 0) for r in data)
        rows = [
            [i, r['collegename'], r['degreename'], r['semester_roman'], r['course_cnt'], r['stu_cnt']]
            for i, r in enumerate(data, 1)
        ]
        return export_academic_report(
            title='STUDENT COUNT REPORT',
            subtitle=f"Session: {m['Session']} | Group: {filters['deg_select']}" + (" (Non-Credit Courses)" if filters['is_nc'] else ""),
            filters_meta=m,
            headers=['S.No.', 'College', 'Degree', 'Semester', 'Distinct Courses', 'Student Count'],
            rows=rows,
            totals_row=['', '', 'TOTAL', '', '', tot_s],
            rpt_format=filters['rpt_format'],
            filename_base='Student_Count_Report',
            right_align_cols={4, 5},
            col_width_ratios=[0.07, 0.34, 0.27, 0.10, 0.11, 0.11],
        )
    lk = _base_lookups(filters)
    lk['colleges'] = DB.fetch_all("SELECT pk_collegeid as id, collegename + ' (' + ISNULL(collegecode, '') + ')' as name FROM SMS_College_Mst ORDER BY collegename")
    return render_template('academics/report_student_count.html', lookups=lk, filters=filters)


# Tab 3: Game Wise Student List(Regular/Back)
@academics_reports_bp.route('/report_game_wise_students', methods=['GET', 'POST'])
@permission_required('Game Wise Student List(Regular/Back)')
def report_game_wise_students():
    filters = {
        'college_id': request.values.get('college_id', type=int),
        'session_id': request.values.get('session_id', type=int),
        'degree_id': request.values.get('degree_id', type=int),
        'sem_parity': (request.values.get('sem_parity') or '').strip(),
        'activity_code': (request.values.get('activity_code') or '').strip(),
        'course_act_id': request.values.get('course_act_id', type=int),
        'rpt_format': request.values.get('rpt_format', '3'),
    }
    if request.method == 'POST':
        sql = f"""
            SELECT TOP 1500
                COALESCE(NULLIF(LTRIM(RTRIM(S.enrollmentno)), ''), NULLIF(LTRIM(RTRIM(S.AdmissionNo)), ''), '-') AS AdmissionNo,
                S.fullname,
                ISNULL(COL.collegename, '') AS collegename,
                ISNULL(D.degreename, '') AS degreename,
                ISNULL(SEM.semester_roman, '') AS semester_roman,
                ISNULL(CAD.CourseCode, '') AS act_code,
                ISNULL(CAD.CourseName, '') AS act_name
            FROM SMS_StuCourseAcitivity_Alloc ACT
            INNER JOIN SMS_Student_Mst S ON ACT.fk_sid = S.pk_sid
            INNER JOIN SMS_CourseActivity_Dtl CAD ON ACT.fk_CourseActivity_Dtl_ID = CAD.pk_CourseActivity_Dtl_ID
            LEFT JOIN SMS_College_Mst COL ON S.fk_collegeid = COL.pk_collegeid
            LEFT JOIN SMS_Degree_Mst D ON S.fk_degreeid = D.pk_degreeid
            LEFT JOIN SMS_Semester_Mst SEM ON ACT.fk_Semid = SEM.pk_semesterid
            WHERE 1=1 {_odd_even_clause(filters['sem_parity'], 'SEM')}
        """
        params = []
        if filters['college_id']:
            sql += " AND S.fk_collegeid = ?"
            params.append(filters['college_id'])
        if filters['session_id']:
            sql += " AND ACT.fk_sessionid = ?"
            params.append(filters['session_id'])
        if filters['degree_id']:
            sql += " AND S.fk_degreeid = ?"
            params.append(filters['degree_id'])
        if filters['course_act_id']:
            sql += " AND ACT.fk_CourseActivity_Dtl_ID = ?"
            params.append(filters['course_act_id'])
        if filters['activity_code']:
            sql += " AND (CAD.CourseCode LIKE ? OR CAD.CourseName LIKE ?)"
            pat = f"%{filters['activity_code']}%"
            params.extend([pat, pat])
        sql += " ORDER BY CAD.CourseName, S.fullname"
        data = DB.fetch_all(sql, params)
        m = _meta(filters)
        rows = [
            [i, r['AdmissionNo'], r['fullname'], r['collegename'], r['degreename'], r['semester_roman'], r['act_code'], r['act_name']]
            for i, r in enumerate(data, 1)
        ]
        return export_academic_report(
            title='STUDENT LIST GAME WISE REPORT (REGULAR/BACK)',
            subtitle=f"College: {m['College']} | Session: {m['Session']}",
            filters_meta=m,
            headers=['S.No.', 'Adm/Enroll No.', 'Student Name', 'College', 'Degree', 'Sem', 'Activity Code', 'Game / Activity'],
            rows=rows,
            rpt_format=filters['rpt_format'],
            filename_base='Game_Wise_Student_List',
            landscape_mode=True,
            col_width_ratios=[0.05, 0.12, 0.18, 0.20, 0.15, 0.05, 0.10, 0.15],
        )
    lookups = _base_lookups(filters)
    lookups['activities'] = DB.fetch_all(
        "SELECT DISTINCT pk_CourseActivity_Dtl_ID as id, ISNULL(CourseCode,'') + ' - ' + ISNULL(CourseName,'') as name FROM SMS_CourseActivity_Dtl ORDER BY name"
    )
    return render_template('academics/report_game_wise_students.html', lookups=lookups, filters=filters)


# Tab 4: Teacher Course Allocation(on Hod login)
@academics_reports_bp.route('/report_teacher_course_hod', methods=['GET', 'POST'])
@permission_required('Teacher Course Allocation(on Hod login)')
def report_teacher_course_hod():
    filters = {
        'college_id': request.values.get('college_id', type=int),
        'session_id': request.values.get('session_id', type=int),
        'degree_id': request.values.get('degree_id', type=int),
        'sem_parity': (request.values.get('sem_parity') or '').strip(),
        'branch_id': request.values.get('branch_id', type=int),
    }
    if request.method == 'POST':
        sql = f"""
            SELECT TOP 1500
                ISNULL(E.empcode, '') AS empcode,
                ISNULL(E.empname, ISNULL(M.otherteacher, '-')) AS teacher_name,
                ISNULL(D.degreename, '') AS degreename,
                ISNULL(SEM.semester_roman, '') AS semester_roman,
                ISNULL(B.Branchname, '-') AS Branchname,
                C.coursecode,
                C.coursename,
                CASE WHEN M.coursetype = 'P' THEN 'Practical' ELSE 'Theory' END AS ctype,
                CASE WHEN ISNULL(DT.IsMainTeacher, 0) = 1 THEN 'Main' ELSE 'Co-Teacher' END AS role_txt
            FROM SMS_TCourseAlloc_Mst M
            INNER JOIN SMS_TCourseAlloc_Dtl DT ON M.pk_tcourseallocid = DT.fk_tcourseallocid
            INNER JOIN SMS_Course_Mst C ON DT.fk_courseid = C.pk_courseid
            LEFT JOIN SAL_Employee_Mst E ON M.fk_employeeid = E.pk_empid
            LEFT JOIN SMS_Degree_Mst D ON M.fk_degreeid = D.pk_degreeid
            LEFT JOIN SMS_Semester_Mst SEM ON M.fk_semesterid = SEM.pk_semesterid
            LEFT JOIN SMS_BranchMst B ON M.fk_branchid = B.Pk_BranchId
            WHERE ISNULL(DT.Isactive, 1) = 1 {_odd_even_clause(filters['sem_parity'], 'SEM')}
        """
        params = []
        if filters['college_id']:
            sql += " AND M.fk_collegeid = ?"
            params.append(filters['college_id'])
        if filters['session_id']:
            sql += " AND M.fk_sessionid = ?"
            params.append(filters['session_id'])
        if filters['degree_id']:
            sql += " AND M.fk_degreeid = ?"
            params.append(filters['degree_id'])
        if filters['branch_id']:
            sql += " AND M.fk_branchid = ?"
            params.append(filters['branch_id'])
        sql += " ORDER BY E.empname, C.coursecode"
        data = DB.fetch_all(sql, params)
        m = _meta(filters)
        rows = [
            [i, f"{r['empcode']} - {r['teacher_name']}".strip(' -'), r['degreename'], r['semester_roman'], r['Branchname'], r['coursecode'], r['coursename'], r['ctype'], r['role_txt']]
            for i, r in enumerate(data, 1)
        ]
        return export_academic_report(
            title='TEACHER COURSE ALLOCATED SUMMARY (FOR HOD)',
            subtitle=f"College: {m['College']} | Session: {m['Session']}",
            filters_meta=m,
            headers=['S.No.', 'Teacher', 'Degree', 'Sem', 'Department', 'Course Code', 'Course Name', 'Type', 'Role'],
            rows=rows,
            rpt_format='3',
            filename_base='Teacher_Course_Allocated_HOD',
            landscape_mode=True,
            col_width_ratios=[0.04, 0.19, 0.14, 0.05, 0.13, 0.10, 0.21, 0.07, 0.07],
        )
    return render_template('academics/report_teacher_course_hod.html', lookups=_base_lookups(filters), filters=filters)


# Tab 5: Student Count List(CourseCodeWise)
@academics_reports_bp.route('/report_student_count_coursecode', methods=['GET', 'POST'])
@permission_required('Student Count List(CourseCodeWise)')
def report_student_count_coursecode():
    filters = {
        'college_id': request.values.get('college_id', type=int),
        'session_id': request.values.get('session_id', type=int),
        'degree_id': request.values.get('degree_id', type=int),
        'sem_parity': (request.values.get('sem_parity') or '').strip(),
        'course_code': (request.values.get('course_code') or '').strip(),
        'course_id': request.values.get('course_id', type=int),
        'rpt_format': request.values.get('rpt_format', '3'),
    }
    if request.method == 'POST':
        sql = f"""
            SELECT
                C.coursecode,
                C.coursename,
                CAST(ISNULL(C.crhr_theory, 0) AS VARCHAR) + '+' + CAST(ISNULL(C.crhr_practical, 0) AS VARCHAR) AS credits,
                COUNT(DISTINCT SCA.fk_sturegid) AS stu_cnt
            FROM SMS_StuCourseAllocation SCA
            INNER JOIN SMS_Student_Mst S ON SCA.fk_sturegid = S.pk_sid
            INNER JOIN SMS_Course_Mst C ON SCA.fk_courseid = C.pk_courseid
            LEFT JOIN SMS_DegreeCycle_Mst DC ON SCA.fk_degreecycleid = DC.pk_degreecycleid
            LEFT JOIN SMS_Semester_Mst SEM ON DC.fk_semesterid = SEM.pk_semesterid
            WHERE ISNULL(S.IsRegCancel, 0) = 0 {_odd_even_clause(filters['sem_parity'], 'SEM')}
        """
        params = []
        if filters['college_id']:
            sql += " AND S.fk_collegeid = ?"
            params.append(filters['college_id'])
        if filters['session_id']:
            sql += " AND SCA.fk_dgacasessionid = ?"
            params.append(filters['session_id'])
        if filters['degree_id']:
            sql += " AND S.fk_degreeid = ?"
            params.append(filters['degree_id'])
        if filters['course_id']:
            sql += " AND SCA.fk_courseid = ?"
            params.append(filters['course_id'])
        if filters['course_code']:
            sql += " AND (C.coursecode LIKE ? OR C.coursename LIKE ?)"
            pat = f"%{filters['course_code']}%"
            params.extend([pat, pat])
        sql += " GROUP BY C.coursecode, C.coursename, C.crhr_theory, C.crhr_practical ORDER BY C.coursecode"
        data = DB.fetch_all(sql, params)
        m = _meta(filters)
        tot = sum(int(r['stu_cnt'] or 0) for r in data)
        rows = [[i, r['coursecode'], r['coursename'], r['credits'], r['stu_cnt']] for i, r in enumerate(data, 1)]
        return export_academic_report(
            title='STUDENT COUNT LIST (COURSE CODE WISE)',
            subtitle=f"College: {m['College']} | Session: {m['Session']}",
            filters_meta=m,
            headers=['S.No.', 'Course Code', 'Course Name', 'Cr Hr (T+P)', 'Student Count'],
            rows=rows,
            totals_row=['', '', 'TOTAL', '', tot],
            rpt_format=filters['rpt_format'],
            filename_base='Student_Count_CourseCodeWise',
            right_align_cols={4},
            col_width_ratios=[0.08, 0.18, 0.48, 0.13, 0.13],
        )
    lookups = _base_lookups(filters)
    lookups['colleges'] = DB.fetch_all("SELECT pk_collegeid as id, collegename + ' (' + ISNULL(collegecode, '') + ')' as name FROM SMS_College_Mst ORDER BY collegename")
    # Courses load dynamically via /academics/api/report_courses when filters change (matches live — avoids dumping 3,878 rows on page load)
    lookups['courses'] = []
    return render_template('academics/report_student_count_coursecode.html', lookups=lookups, filters=filters)


# Tab 6: Student Registration Card
@academics_reports_bp.route('/report_student_registration_card', methods=['GET', 'POST'])
@permission_required('Student Registration Card')
def report_student_registration_card():
    filters = {
        'college_id': request.values.get('college_id', type=int),
        'session_id': request.values.get('session_id', type=int),
        'degree_id': request.values.get('degree_id', type=int),
        'semester_id': request.values.get('semester_id', type=int),
        'branch_id': request.values.get('branch_id', type=int),
        'rpt_format': request.values.get('rpt_format', '3'),
    }
    if request.method == 'POST':
        sql = """
            SELECT TOP 1500
                COALESCE(NULLIF(LTRIM(RTRIM(S.enrollmentno)), ''), NULLIF(LTRIM(RTRIM(S.AdmissionNo)), ''), '-') AS AdmissionNo,
                S.fullname,
                ISNULL(S.fname, '') AS fname,
                ISNULL(B.Branchname, '-') AS Branchname,
                COUNT(DISTINCT SCA.fk_courseid) AS course_cnt,
                SUM(ISNULL(SCA.crhrth, 0) + ISNULL(SCA.crhrpr, 0)) AS total_crhr
            FROM SMS_StuCourseAllocation SCA
            INNER JOIN SMS_Student_Mst S ON SCA.fk_sturegid = S.pk_sid
            LEFT JOIN SMS_DegreeCycle_Mst DC ON SCA.fk_degreecycleid = DC.pk_degreecycleid
            LEFT JOIN SMS_BranchMst B ON S.fk_branchid = B.Pk_BranchId
            WHERE ISNULL(S.IsRegCancel, 0) = 0
        """
        params = []
        if filters['college_id']:
            sql += " AND S.fk_collegeid = ?"
            params.append(filters['college_id'])
        if filters['session_id']:
            sql += " AND SCA.fk_dgacasessionid = ?"
            params.append(filters['session_id'])
        if filters['degree_id']:
            sql += " AND S.fk_degreeid = ?"
            params.append(filters['degree_id'])
        if filters['semester_id']:
            sql += " AND DC.fk_semesterid = ?"
            params.append(filters['semester_id'])
        if filters['branch_id']:
            sql += " AND S.fk_branchid = ?"
            params.append(filters['branch_id'])
        sql += " GROUP BY S.enrollmentno, S.AdmissionNo, S.fullname, S.fname, B.Branchname ORDER BY S.fullname"
        data = DB.fetch_all(sql, params)
        m = _meta(filters)
        rows = [
            [i, r['AdmissionNo'], r['fullname'], r['fname'], r['Branchname'], r['course_cnt'], r['total_crhr']]
            for i, r in enumerate(data, 1)
        ]
        return export_academic_report(
            title='STUDENT REGISTRATION CARD REPORT',
            subtitle=f"College: {m['College']} | Session: {m['Session']} | Degree: {m['Degree']} | Class: {m['Semester']}",
            filters_meta=m,
            headers=['S.No.', 'Adm/Enroll No.', 'Student Name', "Father's Name", 'Specialization', 'Courses', 'Total Cr Hr'],
            rows=rows,
            rpt_format=filters['rpt_format'],
            filename_base='Student_Registration_Card_Report',
            landscape_mode=True,
            right_align_cols={5, 6},
            col_width_ratios=[0.06, 0.14, 0.23, 0.20, 0.19, 0.09, 0.09],
        )
    return render_template('academics/report_student_registration_card.html', lookups=_base_lookups(filters), filters=filters)


# Tab 7: Back course (Course wise/Student wise)
@academics_reports_bp.route('/report_back_course_wise', methods=['GET', 'POST'])
@permission_required('Back course (Course wise/Student wise)')
def report_back_course_wise():
    filters = {
        'college_id': request.values.get('college_id', type=int),
        'session_id': request.values.get('session_id', type=int),
        'degree_id': request.values.get('degree_id', type=int),
        'sem_parity': (request.values.get('sem_parity') or '').strip(),
        'course_code': (request.values.get('course_code') or '').strip(),
        'course_id': request.values.get('course_id', type=int),
        'enrollmentno': (request.values.get('enrollmentno') or '').strip(),
        'mode': (request.values.get('mode') or 'VIEW').strip().upper(),
        'rpt_format': request.values.get('rpt_format', '3'),
    }
    if request.method == 'POST':
        where = f"""
            WHERE (ISNULL(SCA.isbacklog, 0) = 1 OR ISNULL(SCA.isyearback, 0) = 1
                   OR ISNULL(SCA.IsReExamination, 0) = 1 OR ISNULL(SCA.IsSupplementary, 0) = 1)
              {_odd_even_clause(filters['sem_parity'], 'SEM')}
        """
        params = []
        if filters['college_id']:
            where += " AND S.fk_collegeid = ?"
            params.append(filters['college_id'])
        if filters['session_id']:
            where += " AND SCA.fk_dgacasessionid = ?"
            params.append(filters['session_id'])
        if filters['degree_id']:
            where += " AND S.fk_degreeid = ?"
            params.append(filters['degree_id'])
        if filters['course_id']:
            where += " AND SCA.fk_courseid = ?"
            params.append(filters['course_id'])
        if filters['course_code']:
            where += " AND (C.coursecode LIKE ? OR C.coursename LIKE ?)"
            pat = f"%{filters['course_code']}%"
            params.extend([pat, pat])
        if filters['enrollmentno']:
            where += " AND (S.enrollmentno LIKE ? OR S.AdmissionNo LIKE ?)"
            ep = f"%{filters['enrollmentno']}%"
            params.extend([ep, ep])

        m = _meta(filters)
        if filters['mode'] == 'CONSOLIDATE':
            sql = f"""
                SELECT C.coursecode, C.coursename, COUNT(DISTINCT SCA.fk_sturegid) AS stu_cnt
                FROM SMS_StuCourseAllocation SCA
                INNER JOIN SMS_Student_Mst S ON SCA.fk_sturegid = S.pk_sid
                INNER JOIN SMS_Course_Mst C ON SCA.fk_courseid = C.pk_courseid
                LEFT JOIN SMS_DegreeCycle_Mst DC ON SCA.fk_degreecycleid = DC.pk_degreecycleid
                LEFT JOIN SMS_Semester_Mst SEM ON DC.fk_semesterid = SEM.pk_semesterid
                {where}
                GROUP BY C.coursecode, C.coursename ORDER BY C.coursecode
            """
            data = DB.fetch_all(sql, params)
            tot = sum(int(r['stu_cnt'] or 0) for r in data)
            rows = [[i, r['coursecode'], r['coursename'], r['stu_cnt']] for i, r in enumerate(data, 1)]
            return export_academic_report(
                title='BACK COURSE REPORT (CONSOLIDATED COURSE WISE)',
                subtitle=f"College: {m['College']} | Session: {m['Session']}",
                filters_meta=m,
                headers=['S.No.', 'Course Code', 'Course Name', 'Back Student Count'],
                rows=rows,
                totals_row=['', '', 'TOTAL', tot],
                rpt_format=filters['rpt_format'],
                filename_base='Back_Course_Consolidate_Report',
                right_align_cols={3},
                col_width_ratios=[0.10, 0.22, 0.52, 0.16],
            )
        sql = f"""
            SELECT TOP 1500
                COALESCE(NULLIF(LTRIM(RTRIM(S.enrollmentno)), ''), NULLIF(LTRIM(RTRIM(S.AdmissionNo)), ''), '-') AS AdmissionNo,
                S.fullname,
                ISNULL(D.degreename, '') AS degreename,
                ISNULL(SEM.semester_roman, '') AS semester_roman,
                C.coursecode,
                C.coursename
            FROM SMS_StuCourseAllocation SCA
            INNER JOIN SMS_Student_Mst S ON SCA.fk_sturegid = S.pk_sid
            INNER JOIN SMS_Course_Mst C ON SCA.fk_courseid = C.pk_courseid
            LEFT JOIN SMS_Degree_Mst D ON S.fk_degreeid = D.pk_degreeid
            LEFT JOIN SMS_DegreeCycle_Mst DC ON SCA.fk_degreecycleid = DC.pk_degreecycleid
            LEFT JOIN SMS_Semester_Mst SEM ON DC.fk_semesterid = SEM.pk_semesterid
            {where}
            ORDER BY C.coursecode, S.fullname
        """
        data = DB.fetch_all(sql, params)
        rows = [[i, r['AdmissionNo'], r['fullname'], r['degreename'], r['semester_roman'], r['coursecode'], r['coursename']] for i, r in enumerate(data, 1)]
        return export_academic_report(
            title='BACK COURSE REPORT (COURSE WISE / STUDENT WISE)',
            subtitle=f"College: {m['College']} | Session: {m['Session']}",
            filters_meta=m,
            headers=['S.No.', 'Adm/Enroll No.', 'Student Name', 'Degree', 'Sem', 'Course Code', 'Course Name'],
            rows=rows,
            rpt_format=filters['rpt_format'],
            filename_base='Back_Course_Student_Wise_Report',
            landscape_mode=True,
            col_width_ratios=[0.05, 0.13, 0.20, 0.16, 0.06, 0.12, 0.28],
        )
    lookups = _base_lookups(filters)
    lookups['colleges'] = DB.fetch_all("SELECT pk_collegeid as id, collegename + ' (' + ISNULL(collegecode, '') + ')' as name FROM SMS_College_Mst ORDER BY collegename")
    lookups['courses'] = DB.fetch_all("SELECT pk_courseid as id, ISNULL(coursecode,'') + ' - ' + ISNULL(coursename,'') as name FROM SMS_Course_Mst WHERE ISNULL(isobsolete,0)=0 ORDER BY coursecode")
    return render_template('academics/report_back_course_wise.html', lookups=lookups, filters=filters)


# Tab 8: student Count Categorywise Report
@academics_reports_bp.route('/report_student_count_categorywise', methods=['GET', 'POST'])
@permission_required('student Count Categorywise Report')
def report_student_count_categorywise():
    filters = {
        'session_id': request.values.get('session_id', type=int),
        'adm_session_id': request.values.get('adm_session_id', type=int),
        'cat_type': (request.values.get('cat_type') or '1').strip(),
        'rpt_format': request.values.get('rpt_format', '3'),
    }
    if request.method == 'POST':
        cat_col = 'S.fk_admcatid' if filters['cat_type'] == '0' else 'S.fk_catid'
        sql = f"""
            SELECT
                ISNULL(CAT.category, 'Unspecified') AS category_name,
                SUM(CASE WHEN UPPER(ISNULL(S.gender, '')) = 'M' THEN 1 ELSE 0 END) AS male_cnt,
                SUM(CASE WHEN UPPER(ISNULL(S.gender, '')) = 'F' THEN 1 ELSE 0 END) AS female_cnt,
                COUNT(*) AS total_cnt
            FROM SMS_Student_Mst S
            LEFT JOIN SMS_Category_Mst CAT ON {cat_col} = CAT.pk_catid
            WHERE ISNULL(S.IsRegCancel, 0) = 0
        """
        params = []
        if filters['session_id']:
            sql += " AND S.fk_curr_session = ?"
            params.append(filters['session_id'])
        if filters['adm_session_id']:
            sql += " AND S.fk_adm_session = ?"
            params.append(filters['adm_session_id'])
        sql += " GROUP BY CAT.category ORDER BY CAT.category"
        data = DB.fetch_all(sql, params)
        m = _meta(filters)
        m['Category Type'] = 'Admitted Category' if filters['cat_type'] == '0' else 'Actual Category'
        tm = sum(int(r['male_cnt'] or 0) for r in data)
        tf = sum(int(r['female_cnt'] or 0) for r in data)
        tt = sum(int(r['total_cnt'] or 0) for r in data)
        rows = [[i, r['category_name'], r['male_cnt'], r['female_cnt'], r['total_cnt']] for i, r in enumerate(data, 1)]
        return export_academic_report(
            title='STUDENT COUNT CATEGORY WISE REPORT',
            subtitle=f"Academic Session: {m['Session']} | Category Type: {m['Category Type']}",
            filters_meta={'Session': m['Session'], 'Category Type': m['Category Type']},
            headers=['S.No.', 'Category', 'Male', 'Female', 'Total'],
            rows=rows,
            totals_row=['', 'GRAND TOTAL', tm, tf, tt],
            rpt_format=filters['rpt_format'],
            filename_base='Student_Count_Categorywise_Report',
            right_align_cols={2, 3, 4},
            col_width_ratios=[0.10, 0.45, 0.15, 0.15, 0.15],
        )
    return render_template('academics/report_student_count_categorywise.html', lookups=_base_lookups(filters), filters=filters)


# Tab 9: Student Back Course List
@academics_reports_bp.route('/report_student_back_course_list', methods=['GET', 'POST'])
@permission_required('Student Back Course List')
def report_student_back_course_list():
    filters = {
        'college_id': request.values.get('college_id', type=int),
        'session_id': request.values.get('session_id', type=int),
        'degree_id': request.values.get('degree_id', type=int),
        'sem_parity': (request.values.get('sem_parity') or '').strip(),
        'enrollmentno': (request.values.get('enrollmentno') or '').strip(),
        'rpt_format': request.values.get('rpt_format', '3'),
    }
    if request.method == 'POST':
        sql = f"""
            SELECT TOP 1500
                COALESCE(NULLIF(LTRIM(RTRIM(S.enrollmentno)), ''), NULLIF(LTRIM(RTRIM(S.AdmissionNo)), ''), '-') AS AdmissionNo,
                S.fullname,
                ISNULL(B.Branchname, '-') AS Branchname,
                ISNULL(SEM.semester_roman, '') AS semester_roman,
                C.coursecode,
                C.coursename
            FROM SMS_StuCourseAllocation SCA
            INNER JOIN SMS_Student_Mst S ON SCA.fk_sturegid = S.pk_sid
            INNER JOIN SMS_Course_Mst C ON SCA.fk_courseid = C.pk_courseid
            LEFT JOIN SMS_DegreeCycle_Mst DC ON SCA.fk_degreecycleid = DC.pk_degreecycleid
            LEFT JOIN SMS_Semester_Mst SEM ON DC.fk_semesterid = SEM.pk_semesterid
            LEFT JOIN SMS_BranchMst B ON S.fk_branchid = B.Pk_BranchId
            WHERE (ISNULL(SCA.isbacklog, 0) = 1 OR ISNULL(SCA.isyearback, 0) = 1
                   OR ISNULL(SCA.IsReExamination, 0) = 1 OR ISNULL(SCA.IsSupplementary, 0) = 1)
              {_odd_even_clause(filters['sem_parity'], 'SEM')}
        """
        params = []
        if filters['college_id']:
            sql += " AND S.fk_collegeid = ?"
            params.append(filters['college_id'])
        if filters['session_id']:
            sql += " AND SCA.fk_dgacasessionid = ?"
            params.append(filters['session_id'])
        if filters['degree_id']:
            sql += " AND S.fk_degreeid = ?"
            params.append(filters['degree_id'])
        if filters['enrollmentno']:
            sql += " AND (S.enrollmentno LIKE ? OR S.AdmissionNo LIKE ?)"
            ep = f"%{filters['enrollmentno']}%"
            params.extend([ep, ep])
        sql += " ORDER BY S.fullname, C.coursecode"
        data = DB.fetch_all(sql, params)
        m = _meta(filters)
        rows = [[i, r['AdmissionNo'], r['fullname'], r['Branchname'], r['semester_roman'], r['coursecode'], r['coursename']] for i, r in enumerate(data, 1)]
        return export_academic_report(
            title='BACK COURSE STUDENT LIST REPORT',
            subtitle=f"College: {m['College']} | Session: {m['Session']} | Degree: {m['Degree']}",
            filters_meta=m,
            headers=['S.No.', 'Adm/Enroll No.', 'Student Name', 'Specialization', 'Sem', 'Course Code', 'Course Name'],
            rows=rows,
            rpt_format=filters['rpt_format'],
            filename_base='Student_Back_Course_List',
            landscape_mode=True,
            col_width_ratios=[0.05, 0.13, 0.20, 0.16, 0.06, 0.12, 0.28],
        )
    return render_template('academics/report_student_back_course_list.html', lookups=_base_lookups(filters), filters=filters)


# Tab 10: HOD Department Student List (exact live parity: HR Department + Department Course Checkboxes)
@academics_reports_bp.route('/api/hod_dept_courses')
def api_hod_dept_courses():
    dept_id = (request.args.get('dept_id') or '').strip()
    if not dept_id:
        return jsonify([])
    user_id = session.get('user_id')
    emp_id = (session.get('emp_id') or '').strip()
    from app.security import is_portal_admin
    if emp_id and not is_portal_admin(user_id):
        allowed = [str(d['id']) for d in AcademicsModel.get_hod_department_context(emp_id).get('hr_departments', [])]
        if allowed and dept_id not in allowed:
            return jsonify([]), 403
    rows = DB.fetch_all("""
        SELECT pk_courseid as id,
               LTRIM(RTRIM(ISNULL(coursecode, ''))) + ' || ' + LTRIM(RTRIM(ISNULL(coursename, '')))
                 + ' (' + CAST(ISNULL(crhr_theory, 0) AS VARCHAR) + '+' + CAST(ISNULL(crhr_practical, 0) AS VARCHAR) + ')' as name
        FROM SMS_Course_Mst
        WHERE fk_DeptEmpid = ?
        ORDER BY LTRIM(RTRIM(ISNULL(coursecode, ''))), pk_courseid
    """, [dept_id])
    return jsonify(rows)


@academics_reports_bp.route('/report_hod_dept_student_list', methods=['GET', 'POST'])
@permission_required('HOD Department Student List')
def report_hod_dept_student_list():
    user_id = session.get('user_id')
    emp_id = (session.get('emp_id') or '').strip()
    from app.security import is_portal_admin

    hod_depts = []
    if emp_id and not is_portal_admin(user_id):
        hod_depts = AcademicsModel.get_hod_department_context(emp_id).get('hr_departments', [])

    if hod_depts:
        departments = [{'id': str(d['id']), 'name': (d['name'] or '').strip()} for d in hod_depts]
    else:
        departments = DB.fetch_all("""
            SELECT pk_deptid as id, LTRIM(RTRIM(description)) as name
            FROM Department_Mst
            WHERE pk_deptid IN (SELECT DISTINCT fk_DeptEmpid FROM SMS_Course_Mst WHERE fk_DeptEmpid IS NOT NULL)
            ORDER BY description
        """)

    allowed_dept_ids = {str(d['id']) for d in departments}
    default_dept_id = departments[0]['id'] if len(departments) == 1 else ''
    raw_dept_id = (request.values.get('dept_id') or '').strip()
    if hod_depts and raw_dept_id and raw_dept_id not in allowed_dept_ids:
        if request.method == 'POST':
            from flask import abort
            abort(403)
        selected_dept_id = default_dept_id
    else:
        selected_dept_id = raw_dept_id or default_dept_id

    dept_courses = []
    if selected_dept_id:
        dept_courses = DB.fetch_all("""
            SELECT pk_courseid as id,
                   LTRIM(RTRIM(ISNULL(coursecode, ''))) + ' || ' + LTRIM(RTRIM(ISNULL(coursename, '')))
                     + ' (' + CAST(ISNULL(crhr_theory, 0) AS VARCHAR) + '+' + CAST(ISNULL(crhr_practical, 0) AS VARCHAR) + ')' as name
            FROM SMS_Course_Mst
            WHERE fk_DeptEmpid = ?
            ORDER BY LTRIM(RTRIM(ISNULL(coursecode, ''))), pk_courseid
        """, [selected_dept_id])

    filters = {
        'dept_id': selected_dept_id,
        'all_flag': request.values.get('all_flag') in ('1', 'on', 'true'),
        'course_ids': [int(x) for x in request.form.getlist('course_ids[]') if str(x).isdigit()],
        'rpt_format': request.values.get('rpt_format', '3'),
    }

    if request.method == 'POST':
        dept_name = next((d['name'] for d in departments if str(d['id']) == str(selected_dept_id)), 'All')
        selected_cids = filters['course_ids']
        if not selected_cids and (filters['all_flag'] or selected_dept_id):
            selected_cids = [c['id'] for c in dept_courses]

        if not selected_cids:
            data = []
        else:
            # Restrict to courses belonging to the authorized department
            valid_cid_set = {c['id'] for c in dept_courses} if dept_courses else set(selected_cids)
            safe_cids = [cid for cid in selected_cids if cid in valid_cid_set]
            if not safe_cids:
                data = []
            else:
                ph = ",".join(["?"] * len(safe_cids))
                sql = f"""
                    SELECT TOP 2000
                        COALESCE(NULLIF(LTRIM(RTRIM(S.enrollmentno)), ''), NULLIF(LTRIM(RTRIM(S.AdmissionNo)), ''), '-') AS AdmissionNo,
                        S.fullname,
                        ISNULL(S.fname, '') AS fname,
                        ISNULL(COL.collegename, '') AS collegename,
                        ISNULL(D.degreename, '') AS degreename,
                        ISNULL(B.Branchname, '-') AS Branchname,
                        LTRIM(RTRIM(ISNULL(C.coursecode, ''))) AS coursecode,
                        ISNULL(SES.sessionname, '') AS sessionname
                    FROM SMS_StuCourseAllocation SCA
                    INNER JOIN SMS_Student_Mst S ON SCA.fk_sturegid = S.pk_sid
                    INNER JOIN SMS_Course_Mst C ON SCA.fk_courseid = C.pk_courseid
                    LEFT JOIN SMS_College_Mst COL ON S.fk_collegeid = COL.pk_collegeid
                    LEFT JOIN SMS_Degree_Mst D ON S.fk_degreeid = D.pk_degreeid
                    LEFT JOIN SMS_BranchMst B ON S.fk_branchid = B.Pk_BranchId
                    LEFT JOIN SMS_AcademicSession_Mst SES ON SCA.fk_dgacasessionid = SES.pk_sessionid
                    WHERE ISNULL(S.IsRegCancel, 0) = 0
                      AND SCA.fk_courseid IN ({ph})
                    ORDER BY SES.sessionorder DESC, C.coursecode, S.fullname
                """
                data = DB.fetch_all(sql, safe_cids)

        rows = [
            [i, r['AdmissionNo'], r['fullname'], r['fname'], r['collegename'], r['degreename'], r['Branchname'], r['coursecode'], r['sessionname']]
            for i, r in enumerate(data, 1)
        ]
        return export_academic_report(
            title='HOD DEPARTMENT STUDENT LIST REPORT',
            subtitle=f"Department: {dept_name} | Selected Courses: {len(selected_cids)}",
            filters_meta={'Department': dept_name, 'Courses': str(len(selected_cids))},
            headers=['S.No.', 'Adm/Enroll No.', 'Student Name', "Father's Name", 'College', 'Degree', 'Specialization', 'Course Code', 'Session'],
            rows=rows,
            rpt_format=filters['rpt_format'],
            filename_base='HOD_Department_Student_List',
            landscape_mode=True,
            col_width_ratios=[0.04, 0.11, 0.15, 0.13, 0.16, 0.13, 0.11, 0.10, 0.07],
        )

    lookups = {
        'departments': departments,
        'courses': dept_courses,
    }
    return render_template('academics/report_hod_dept_student_list.html', lookups=lookups, filters=filters)


# Tab 11: Course Master Log Report
@academics_reports_bp.route('/report_course_master_log', methods=['GET', 'POST'])
@permission_required('Course Master Log Report')
def report_course_master_log():
    filters = {
        'user_id': (request.values.get('user_id') or '').strip(),
        'from_date': (request.values.get('from_date') or '').strip(),
        'to_date': (request.values.get('to_date') or '').strip(),
        'search': request.values.get('search', ''),
        'export': request.values.get('export', ''),
    }
    logs = []
    if filters['search'] == '1' or filters['export'] == '1' or request.method == 'POST':
        f_iso = _parse_dmy(filters['from_date'])
        t_iso = _parse_dmy(filters['to_date'])
        sql = """
            SELECT TOP 1000 * FROM (
                SELECT
                    C.InsertedBy AS uid,
                    ISNULL(U1.loginname, ISNULL(C.InsertedBy, '-')) AS username,
                    C.InsertedDate AS log_dt,
                    CONVERT(VARCHAR(10), C.InsertedDate, 103) AS log_date,
                    C.coursecode,
                    'Inserted' AS action_type
                FROM SMS_Course_Mst C
                LEFT JOIN UM_Users_Mst U1 ON C.InsertedBy = U1.pk_userId
                WHERE C.InsertedDate IS NOT NULL
                UNION ALL
                SELECT
                    C.UpdatedBy AS uid,
                    ISNULL(U2.loginname, ISNULL(C.UpdatedBy, '-')) AS username,
                    C.UpdatedDate AS log_dt,
                    CONVERT(VARCHAR(10), C.UpdatedDate, 103) AS log_date,
                    C.coursecode,
                    'Updated' AS action_type
                FROM SMS_Course_Mst C
                LEFT JOIN UM_Users_Mst U2 ON C.UpdatedBy = U2.pk_userId
                WHERE C.UpdatedDate IS NOT NULL
            ) L
            WHERE 1=1
        """
        params = []
        if filters['user_id']:
            sql += " AND L.uid = ?"
            params.append(filters['user_id'])
        if f_iso:
            sql += " AND CONVERT(DATE, L.log_dt) >= ?"
            params.append(f_iso)
        if t_iso:
            sql += " AND CONVERT(DATE, L.log_dt) <= ?"
            params.append(t_iso)
        sql += " ORDER BY L.log_dt DESC, L.coursecode"
        logs = DB.fetch_all(sql, params)
        if filters['export'] == '1':
            rows = [
                [i, r['username'], r['log_date'] or '-', r['coursecode'], r['action_type']]
                for i, r in enumerate(logs, 1)
            ]
            return export_academic_report(
                title='COURSE MASTER LOG REPORT',
                subtitle=f"Date Range: {filters['from_date'] or 'All'} to {filters['to_date'] or 'All'}",
                filters_meta={'From Date': filters['from_date'] or 'All', 'To Date': filters['to_date'] or 'All'},
                headers=['S No.', 'User Name', 'Date', 'Course Code', 'Insert/Update'],
                rows=rows,
                rpt_format='3',
                filename_base='Course_Master_Log_Report',
                landscape_mode=False,
                col_width_ratios=[0.08, 0.28, 0.18, 0.26, 0.20],
            )

    users = DB.fetch_all(
        "SELECT pk_userId as id, '[ User Name -{ ' + ISNULL(loginname, '') + ' } ]' as name FROM UM_Users_Mst ORDER BY loginname"
    )
    return render_template('academics/report_course_master_log.html', users=users, filters=filters, logs=clean_json_data(logs))


# Container 2 (Mwpid=8474): Course content upload report
@academics_reports_bp.route('/report_course_content_upload', methods=['GET', 'POST'])
@permission_required('Course content upload report')
def report_course_content_upload():
    filters = {
        'session_id': request.values.get('session_id', type=int),
        'rpt_format': request.values.get('rpt_format', '2'),
    }
    if request.method == 'POST':
        sql = """
            SELECT TOP 1500
                ISNULL(D.degreename, '-') AS degreename,
                ISNULL(SEM.semester_roman, '-') AS semester_roman,
                ISNULL(C.coursecode, '-') AS coursecode,
                ISNULL(C.coursename, '-') AS coursename,
                ISNULL(WT.contenttype, '-') AS content_type,
                COUNT(WC.pk_WCID) AS upload_cnt
            FROM SMS_WeeklyContent_Dtl WC
            INNER JOIN SMS_CourseWeeklyPlan_Mst CWP ON WC.fk_CWPID = CWP.Pk_CWPid
            INNER JOIN SMS_CoursePlan_Mst CP ON CWP.Fk_CPid = CP.Pk_CPid
            LEFT JOIN SMS_Course_Mst C ON CP.Fk_courseid = C.pk_courseid
            LEFT JOIN SMS_Degree_Mst D ON CP.fk_degreeid = D.pk_degreeid
            LEFT JOIN SMS_Semester_Mst SEM ON CP.Fk_semesterid = SEM.pk_semesterid
            LEFT JOIN SMS_WeeklyContentType_Mst WT ON WC.fk_WCTID = WT.Pk_WCTid
            WHERE ISNULL(WC.IsActive, 1) = 1
        """
        params = []
        if filters['session_id']:
            sql += " AND CP.Fk_sessionid = ?"
            params.append(filters['session_id'])
        sql += " GROUP BY D.degreename, SEM.semester_roman, C.coursecode, C.coursename, WT.contenttype ORDER BY D.degreename, C.coursecode"
        data = DB.fetch_all(sql, params)
        m = _meta(filters)
        tot = sum(int(r['upload_cnt'] or 0) for r in data)
        rows = [
            [i, r['degreename'], r['semester_roman'], r['coursecode'], r['coursename'], r['content_type'], r['upload_cnt']]
            for i, r in enumerate(data, 1)
        ]
        return export_academic_report(
            title='COURSE CONTENT UPLOAD REPORT',
            subtitle=f"Academic Session: {m['Session']}",
            filters_meta={'Academic Session': m['Session']},
            headers=['S.No.', 'Degree', 'Sem', 'Course Code', 'Course Name', 'Content Type', 'Uploads'],
            rows=rows,
            totals_row=['', '', '', '', 'TOTAL', '', tot],
            rpt_format=filters['rpt_format'],
            filename_base='Course_Content_Upload_Report',
            landscape_mode=True,
            right_align_cols={6},
            col_width_ratios=[0.05, 0.18, 0.06, 0.12, 0.34, 0.15, 0.10],
        )
    lookups = {'sessions': InfrastructureModel.get_sessions()}
    return render_template('academics/report_course_content_upload.html', lookups=lookups, filters=filters)

