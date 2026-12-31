import secrets
import string
from datetime import datetime
from flask import render_template, request, redirect, url_for, flash, jsonify, make_response
from app.blueprints.examination import examination_bp, permission_required
from app.models.examination import ExaminationModel
from app.report_engine import generate_crystal_pdf
from app.utils import get_pagination, get_pagination_range
from app.db import DB


def _next_coe_userid():
    row = DB.fetch_one("""
        SELECT TOP 1 UserId FROM SMS_ExtExaminar_Mst
        WHERE UserId LIKE 'COE[0-9]%'
        ORDER BY TRY_CAST(SUBSTRING(UserId, 4, 20) AS INT) DESC, Pk_Exmid DESC
    """)
    nxt = 1
    if row and row.get('UserId'):
        digits = ''.join(ch for ch in str(row['UserId'])[3:] if ch.isdigit())
        if digits:
            nxt = int(digits) + 1
    return f"COE{nxt:04d}"


def _gen_password():
    alphabet = string.ascii_lowercase + string.digits
    return 'hau' + ''.join(secrets.choice(alphabet) for _ in range(5))


@examination_bp.route('/api/search_ext_courses')
def api_search_ext_courses():
    """Exact live CodeSearchA callback: searches courses by code/name and returns 'CourseName-CourseCode'."""
    q = (request.args.get('q') or '').strip()
    if q:
        lk = f"%{q}%"
        rows = DB.fetch_all("""
            SELECT TOP 150 pk_courseid AS id,
                   LTRIM(RTRIM(ISNULL(coursecode, ''))) AS code,
                   LTRIM(RTRIM(ISNULL(coursename, ''))) AS name
            FROM SMS_Course_Mst
            WHERE coursecode LIKE ? OR coursename LIKE ?
            ORDER BY coursecode, coursename
        """, [lk, lk])
    else:
        rows = DB.fetch_all("""
            SELECT TOP 150 pk_courseid AS id,
                   LTRIM(RTRIM(ISNULL(coursecode, ''))) AS code,
                   LTRIM(RTRIM(ISNULL(coursename, ''))) AS name
            FROM SMS_Course_Mst
            ORDER BY coursecode, coursename
        """)
    return jsonify({'courses': [
        {'id': r['id'], 'code': r['code'], 'name': r['name'], 'label': f"{r['name']}-{r['code']}"}
        for r in rows
    ]})


@examination_bp.route('/external_examiner_report')
@permission_required('External Examiner Detail')
def external_examiner_report():
    """Live VIEW REPORT handler for External Examinars Report collapsible panel."""
    rpt_name = (request.args.get('rpt_name') or '').strip()
    rpt_course = (request.args.get('rpt_course') or '').strip()
    rpt_degree = (request.args.get('rpt_degree') or '').strip()

    where = ["1=1"]
    params = []
    if rpt_name:
        where.append("M.ExaminarName LIKE ?")
        params.append(f"%{rpt_name}%")
    if rpt_course:
        where.append("C.coursecode LIKE ?")
        params.append(f"%{rpt_course}%")
    if rpt_degree and rpt_degree.isdigit():
        where.append("EXISTS (SELECT 1 FROM SMS_Course_Mst_Dtl CD WHERE CD.fk_courseid = D.fk_courseid AND CD.fk_degreeid = ?)")
        params.append(int(rpt_degree))

    rows = DB.fetch_all(f"""
        SELECT M.UserId, LTRIM(RTRIM(M.ExaminarName)) AS ExaminarName,
               LTRIM(RTRIM(ISNULL(M.University, ''))) AS University,
               LTRIM(RTRIM(ISNULL(M.ContactNumber, ''))) AS ContactNumber,
               LTRIM(RTRIM(ISNULL(M.Email, ''))) AS Email,
               LTRIM(RTRIM(ISNULL(D.CoursePaperCode, ''))) AS CoursePaperCode,
               LTRIM(RTRIM(ISNULL(C.coursecode, ''))) AS coursecode,
               LTRIM(RTRIM(ISNULL(C.coursename, ''))) AS coursename,
               LTRIM(RTRIM(ISNULL(S.sessionname, ''))) AS sessionname
        FROM SMS_ExtExaminar_Mst M
        LEFT JOIN SMS_ExtExaminar_Dtl D ON M.Pk_Exmid = D.Fk_Exmid
        LEFT JOIN SMS_Course_Mst C ON D.fk_courseid = C.pk_courseid
        LEFT JOIN SMS_AcademicSession_Mst S ON D.fk_Sessionid = S.pk_sessionid
        WHERE {' AND '.join(where)}
        ORDER BY M.Pk_Exmid ASC, D.Pk_ExmDtlid ASC
    """, params)

    deg_lbl = 'All'
    if rpt_degree and rpt_degree.isdigit():
        dr = DB.fetch_one("SELECT LTRIM(RTRIM(degreename)) AS n FROM SMS_Degree_Mst WHERE pk_degreeid = ?", [int(rpt_degree)])
        if dr:
            deg_lbl = dr['n']

    pdf_rows = [
        [str(i), r['UserId'] or '', r['ExaminarName'] or '', r['University'] or '',
         r['ContactNumber'] or '', r['CoursePaperCode'] or '', r['coursecode'] or '',
         r['coursename'] or '', r['sessionname'] or '']
        for i, r in enumerate(rows[:600], 1)
    ]
    buf = generate_crystal_pdf(
        title='EXTERNAL EXAMINER DETAIL REPORT',
        subtitle=f"Degree: {deg_lbl} | Generated: {datetime.now().strftime('%d/%m/%Y')}",
        filters_meta=[('Examiner Name', rpt_name or 'All'), ('Course Code', rpt_course or 'All'), ('Degree', deg_lbl)],
        headers=['S.No.', 'User ID', 'Examiner Name', 'University', 'Contact', 'Paper Code', 'Course Code', 'Course Name', 'Session'],
        rows=pdf_rows or [['-', 'No records found.', '', '', '', '', '', '', '']],
        landscape_mode=True,
        page_size='A4',
        col_width_ratios=[0.04, 0.08, 0.15, 0.13, 0.10, 0.08, 0.10, 0.23, 0.09],
        signature_labels=['Prepared By', 'Controller of Examinations', 'Registrar'],
    )
    resp = make_response(buf.getvalue())
    resp.headers['Content-Type'] = 'application/pdf'
    resp.headers['Content-Disposition'] = 'inline; filename="External_Examiner_Report.pdf"'
    return resp


@examination_bp.route('/external_examiner_detail', methods=['GET', 'POST'])
@permission_required('External Examiner Detail')
def external_examiner_detail():
    if request.method == 'POST':
        action = (request.form.get('action') or '').strip().upper()

        if action == 'DELETE':
            pk_id = request.form.get('id')
            try:
                if ExaminationModel.delete_external_examiner(pk_id):
                    flash('Examiner deleted successfully!', 'success')
                else:
                    flash('Error deleting examiner.', 'danger')
            except Exception:
                flash("Cannot delete examiner because dependent records exist.", 'danger')

        elif action == 'DELETE_COURSE':
            dtl_id = request.form.get('dtl_id')
            try:
                if ExaminationModel.delete_examiner_course(dtl_id):
                    flash('Mapped course deleted successfully!', 'success')
                else:
                    flash('Error deleting mapped course.', 'danger')
            except Exception:
                flash("Cannot delete mapped course because dependent records exist.", 'danger')

        else:
            is_update = bool((request.form.get('pk_id') or '').strip())
            try:
                exm_id = ExaminationModel.save_external_examiner(request.form)
                # Also persist any staged course assignments added via ADD button
                c_ids = request.form.getlist('staged_course_id[]')
                s_ids = request.form.getlist('staged_session_id[]')
                p_codes = request.form.getlist('staged_paper_code[]')
                dtl_ids = request.form.getlist('staged_dtl_id[]')
                for idx in range(len(c_ids)):
                    cid = (c_ids[idx] or '').strip()
                    sid = (s_ids[idx] or '').strip() if idx < len(s_ids) else ''
                    pcode = (p_codes[idx] or '').strip() if idx < len(p_codes) else ''
                    did = (dtl_ids[idx] or '').strip() if idx < len(dtl_ids) else ''
                    if cid and sid and exm_id:
                        ExaminationModel.save_examiner_course({
                            'Pk_ExmDtlid': did or None,
                            'Fk_Exmid': exm_id,
                            'course_id': cid,
                            'session_id': sid,
                            'CoursePaperCode': pcode,
                        })
                flash('Examiner detail updated successfully!' if is_update else 'Examiner detail saved successfully!', 'success')
            except ValueError as ve:
                flash(str(ve), 'danger')
            except Exception:
                flash('Unable to save examiner detail. Please verify your inputs and try again.', 'danger')

        return redirect(url_for('examination.external_examiner_detail'))

    filters = {
        'search_name': (request.args.get('search_name') or '').strip(),
        'search_contact': (request.args.get('search_contact') or '').strip(),
    }

    where_parts = ["1=1"]
    params = []
    if filters['search_name']:
        where_parts.append("ExaminarName LIKE ?")
        params.append(f"%{filters['search_name']}%")
    if filters['search_contact']:
        where_parts.append("ContactNumber LIKE ?")
        params.append(f"%{filters['search_contact']}%")
    where_clause = "WHERE " + " AND ".join(where_parts)

    from app.security import safe_int
    page = safe_int(request.args.get('page'), 1, 1, 100000)
    pagination, sql_limit = get_pagination(
        "SMS_ExtExaminar_Mst",
        page,
        per_page=10,
        where=where_clause,
        params=params,
        order_by="ORDER BY Pk_Exmid ASC",
    )

    examiners = DB.fetch_all(f"SELECT * FROM SMS_ExtExaminar_Mst {where_clause} {sql_limit}", params)
    for ex in examiners:
        ex['courses'] = ExaminationModel.get_examiner_courses(ex['Pk_Exmid'])

    page_range = get_pagination_range(pagination['page'], pagination['total_pages'])

    sessions = DB.fetch_all("""
        SELECT pk_sessionid AS id, LTRIM(RTRIM(sessionname)) AS name
        FROM SMS_AcademicSession_Mst
        ORDER BY sessionorder DESC, pk_sessionid DESC
    """)
    degrees = DB.fetch_all("""
        SELECT pk_degreeid AS id, LTRIM(RTRIM(degreename)) AS name
        FROM SMS_Degree_Mst
        WHERE degreename NOT LIKE '%---%'
        ORDER BY LTRIM(RTRIM(degreename)) ASC
    """)

    return render_template(
        'examination/external_examiner_detail.html',
        examiners=examiners,
        lookups={'degrees': degrees, 'sessions': sessions},
        filters=filters,
        search_open=bool(filters['search_name'] or filters['search_contact']),
        default_userid=_next_coe_userid(),
        default_password=_gen_password(),
        today_dmy=datetime.now().strftime('%d/%m/%Y'),
        pagination=pagination,
        page_range=page_range,
    )
