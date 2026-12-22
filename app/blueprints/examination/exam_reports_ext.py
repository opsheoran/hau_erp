"""
Extended Examination & Results (Module 56) Blueprints:
Implements all 19 Post-Examination & Results/Grade Report live pages with exact
live controls, real SQL Server tables, and Crystal Reports PDF / Excel outputs:
  Post-Exam Others:
    1. Grace Marks (/examination/grace_marks)
    2. Grace Marks(Supplementary/Summer) (/examination/grace_marks_supply_summer)
    3. Print Result Report (/examination/print_result_report)
    4. Encrypted Roll Number Report (/examination/encrypted_rollno_report)
    5. Rechecking Status (/examination/rechecking_status)
  Marks Entry Status:
    6. Marks Entry Status for UG and MBA (/examination/marks_entry_status_ug)
    7. Marks Entry Status For PG/PHD (/examination/marks_entry_status_pg)
    8. Marks Entry Status for Supplementary/Summer (/examination/marks_entry_status_supply)
  Student Results:
    9. Student Result for UG (/examination/student_result_ug)
   10. Student Result for Supplementary (/examination/student_result_supply)
   11. Student Result for PG and MBA (/examination/student_result_pg)
   12. Student Result for Summer (/examination/student_result_summer)
  Results & Grade Reports — Others:
   13. Consolidate Results (/examination/consolidate_results)
   14. DMC & Notification Report (/examination/dmc_notification_report)
   15. Print Degree Certificates for UG (/examination/degree_certificates_ug)
   16. Print Degree Certificates for PG (/examination/degree_certificates_pg)
   17. Weightage Consolidate Report (/examination/weightage_consolidate_report)
   18. College/Subject Wise Topper List (/examination/topper_list)
   19. Student Certificate Report (/examination/student_certificate_report)
   20. Revised & ReChecking Old_New Marks Report (/examination/revised_rechecking_report)
   21. UMC Report (/examination/umc_report)
"""
import io
from datetime import datetime
from flask import render_template, request, session, redirect, url_for, flash, jsonify, send_file
from openpyxl import Workbook
from openpyxl.styles import Alignment, Font, PatternFill

from app.blueprints.examination import examination_bp, permission_required
from app.db import DB
from app.models.academics import InfrastructureModel
from app.models.examination import ExaminationModel
from app.report_engine import generate_crystal_pdf
from app.certificate_pdf_engine import (
    generate_provisional_degree_cert_pdf,
    generate_character_cert_pdf,
    generate_migration_cert_pdf,
    generate_transcript_pdf,
)
from app.security import safe_date_iso, safe_excel_cell, safe_filename, safe_int, safe_str


# ---------------------------------------------------------------------------
# SHARED LOOKUP & CASCADE HELPERS (100% Parameterized SQL)
# ---------------------------------------------------------------------------
def _get_colleges():
    return DB.fetch_all("""
        SELECT pk_collegeid AS id,
               collegename + CASE WHEN ISNULL(collegecode, '') <> '' THEN ' ( ' + collegecode + ' )' ELSE '' END AS name
        FROM SMS_College_Mst
        ORDER BY collegename
    """)


def _get_degrees_for_college(college_id=None, degree_type=None):
    where = ["D.degreename NOT LIKE '%---%'"]
    params = []
    if college_id and str(college_id).isdigit():
        where.append("M.fk_collegeid = ?")
        params.append(int(college_id))
        from_sql = """
            FROM SMS_CollegeDegreeBranchMap_Mst M
            INNER JOIN SMS_Degree_Mst D ON M.fk_degreeid = D.pk_degreeid
        """
    else:
        from_sql = "FROM SMS_Degree_Mst D"
    if degree_type == 'UG':
        where.append("ISNULL(D.fk_degreetypeid, 3) IN (1, 3)")
    elif degree_type == 'PG':
        where.append("(ISNULL(D.fk_degreetypeid, 2) IN (2, 4) OR D.degreename LIKE '%PG%Diploma%' OR D.degreename LIKE '%Post-Graduate%Diploma%')")
    rows = DB.fetch_all(
        f"SELECT DISTINCT D.pk_degreeid AS id, D.degreename AS name {from_sql} WHERE {' AND '.join(where)} ORDER BY D.degreename",
        params,
    )
    if not rows and college_id:
        rows = DB.fetch_all(
            "SELECT DISTINCT pk_degreeid AS id, degreename AS name FROM SMS_Degree_Mst WHERE degreename NOT LIKE '%---%' ORDER BY degreename"
        )
    return rows


def _get_semesters():
    return DB.fetch_all("SELECT pk_semesterid AS id, semester_roman AS name, semesterorder FROM SMS_Semester_Mst ORDER BY semesterorder")


def _get_years():
    return DB.fetch_all("SELECT pk_degreeyearid AS id, degreeyear_char AS name FROM SMS_DegreeYear_Mst ORDER BY dgyearorder")


def _get_branches(degree_id=None):
    if degree_id and str(degree_id).isdigit():
        rows = DB.fetch_all("""
            SELECT DISTINCT B.Pk_BranchId AS id, B.Branchname AS name
            FROM SMS_CollegeDegreeBranchMap_Mst M
            INNER JOIN SMS_CollegeDegreeBranchMap_dtl D ON D.fk_Coldgbrmapid = M.PK_Coldgbrid
            INNER JOIN SMS_BranchMst B ON D.fk_branchid = B.Pk_BranchId
            WHERE M.fk_Degreeid = ?
            ORDER BY B.Branchname
        """, [int(degree_id)])
        if rows:
            return rows
    return DB.fetch_all("SELECT Pk_BranchId AS id, Branchname AS name FROM SMS_BranchMst ORDER BY Branchname")


def _get_courses(degree_id=None, session_id=None, semester_id=None):
    where = ["1=1"]
    params = []
    if degree_id and str(degree_id).isdigit():
        where.append("DC.fk_degreeid = ?")
        params.append(int(degree_id))
    if session_id and str(session_id).isdigit():
        where.append("A.fk_dgacasessionid = ?")
        params.append(int(session_id))
    if semester_id and str(semester_id).isdigit():
        where.append("DC.fk_semesterid = ?")
        params.append(int(semester_id))
    return DB.fetch_all(f"""
        SELECT DISTINCT TOP 300 C.pk_courseid AS id,
               ISNULL(C.coursecode, '') + ' - ' + ISNULL(C.coursename, '') AS name
        FROM SMS_StuCourseAllocation A
        INNER JOIN SMS_DegreeCycle_Mst DC ON A.fk_degreecycleid = DC.pk_degreecycleid
        INNER JOIN SMS_Course_Mst C ON A.fk_courseid = C.pk_courseid
        WHERE {' AND '.join(where)}
        ORDER BY name
    """, params)


def _sem_parity_clause(sem_type, col='DC.fk_semesterid'):
    if str(sem_type) == '1':
        return f"({col} % 2 = 1)"
    if str(sem_type) == '2':
        return f"({col} % 2 = 0)"
    return "1=1"


def _export_excel(title, subtitle, headers, rows, filename_prefix):
    wb = Workbook()
    ws = wb.active
    ws.title = "Report"
    hdr_fill = PatternFill(start_color="2D5A27", end_color="2D5A27", fill_type="solid")
    hdr_font = Font(bold=True, color="FFFFFF", name="Verdana", size=10)
    title_font = Font(bold=True, name="Verdana", size=12)

    ncols = max(1, len(headers))
    ws.merge_cells(start_row=1, start_column=1, end_row=1, end_column=ncols)
    ws.cell(row=1, column=1, value=safe_excel_cell(f"CCS HAU HISAR - {title}")).font = title_font
    ws.cell(row=1, column=1).alignment = Alignment(horizontal='center')

    ws.merge_cells(start_row=2, start_column=1, end_row=2, end_column=ncols)
    ws.cell(row=2, column=1, value=safe_excel_cell(subtitle)).alignment = Alignment(horizontal='center')

    for cidx, h in enumerate(headers, 1):
        c = ws.cell(row=4, column=cidx, value=safe_excel_cell(h))
        c.fill = hdr_fill
        c.font = hdr_font
        c.alignment = Alignment(horizontal='center')

    for ridx, r in enumerate(rows, 5):
        for cidx, val in enumerate(r, 1):
            ws.cell(row=ridx, column=cidx, value=safe_excel_cell(val))

    from openpyxl.utils import get_column_letter
    for col_idx in range(1, ncols + 1):
        col_letter = get_column_letter(col_idx)
        max_len = max((len(str(ws.cell(row=r_i, column=col_idx).value or '')) for r_i in range(4, len(rows) + 5)), default=10)
        ws.column_dimensions[col_letter].width = min(max(max_len + 3, 10), 42)

    out = io.BytesIO()
    wb.save(out)
    out.seek(0)
    fname = safe_filename(f"{filename_prefix}_{datetime.now().strftime('%Y%m%d')}", ext='.xlsx')
    return send_file(
        out,
        as_attachment=True,
        download_name=fname,
        mimetype='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',
    )


def _export_report(fmt, title, subtitle, headers, rows, filename_prefix, landscape_mode=True, col_ratios=None):
    fmt_clean = (fmt or 'PDF').strip().upper()
    if fmt_clean == 'EXCEL':
        return _export_excel(title, subtitle, headers, rows, filename_prefix)
    pdf_buf = generate_crystal_pdf(
        title=title,
        subtitle=subtitle,
        headers=headers,
        rows=rows,
        landscape_mode=landscape_mode,
        show_logo=True,
        col_width_ratios=col_ratios,
    )
    fname = safe_filename(f"{filename_prefix}_{datetime.now().strftime('%Y%m%d')}", ext='.pdf')
    return send_file(pdf_buf, mimetype='application/pdf', as_attachment=False, download_name=fname)


# ---------------------------------------------------------------------------
# CASCADE APIs FOR EXTENDED EXAM REPORTS
# ---------------------------------------------------------------------------
@examination_bp.route('/api/ext/degrees')
def api_ext_degrees():
    cid = safe_str(request.args.get('college_id'), 15)
    dtype = safe_str(request.args.get('degree_type'), 10)
    return jsonify(_get_degrees_for_college(cid, dtype))


@examination_bp.route('/api/ext/branches')
def api_ext_branches():
    did = safe_str(request.args.get('degree_id'), 15)
    return jsonify(_get_branches(did))


@examination_bp.route('/api/ext/exam_configs')
def api_ext_exam_configs():
    did = safe_str(request.args.get('degree_id'), 15)
    sid = safe_str(request.args.get('session_id'), 15)
    if not did or not sid:
        return jsonify([])
    return jsonify(ExaminationModel.get_formatted_exam_configs(did, sid))


@examination_bp.route('/api/ext/courses')
def api_ext_courses():
    did = safe_str(request.args.get('degree_id'), 15)
    sid = safe_str(request.args.get('session_id'), 15)
    sem = safe_str(request.args.get('semester_id'), 15)
    return jsonify(_get_courses(did, sid, sem))


# ---------------------------------------------------------------------------
# 1 & 2. GRACE MARKS & GRACE MARKS (SUPPLEMENTARY/SUMMER)
# ---------------------------------------------------------------------------
def _grace_marks_handler(is_supply=False):
    heading = "Grace By COE For Supplementary/Summer" if is_supply else "Grace Marks"
    route_ep = 'examination.grace_marks_supply_summer' if is_supply else 'examination.grace_marks'
    filters = {
        'college_id': safe_str(request.values.get('college_id'), 15),
        'session_id': safe_str(request.values.get('session_id'), 15),
        'degree_id': safe_str(request.values.get('degree_id'), 15),
        'semester_id': safe_str(request.values.get('semester_id'), 15),
        'exam_mode': safe_str(request.values.get('exam_mode'), 20) or 'REGULAR',
    }
    action = (request.values.get('action') or '').strip().upper()
    fail_all, fail_upto3 = [], []

    if request.method == 'POST' and action == 'UPDATE_GRACE':
        ids = request.form.getlist('grace_alloc_id[]')
        updated = 0
        for aid in ids:
            aid_i = safe_int(aid, 0, 1)
            if not aid_i:
                continue
            g_th = safe_int(request.form.get(f'grace_th_{aid_i}'), 0, 0, 20)
            g_pr = safe_int(request.form.get(f'grace_pr_{aid_i}'), 0, 0, 20)
            if g_th > 0 or g_pr > 0:
                DB.execute(
                    "UPDATE SMS_StuExamMarks_Cld SET grace_marks_th = ?, grace_marks_pr = ?, isgrace = 1 WHERE fk_stucourseallocid = ?",
                    [g_th, g_pr, aid_i],
                )
                updated += 1
        flash(f"Grace marks updated for {updated} course record(s).", "success" if updated else "warning")
        action = 'GET'

    if action in ('GET', 'PRINT') and all([filters['college_id'], filters['session_id'], filters['degree_id'], filters['semester_id']]):
        supply_cond = "AND ISNULL(C.IsSupplySummerMarksProcess, 0) = 1" if is_supply else ""
        rows = DB.fetch_all(f"""
            SELECT TOP 500
                   S.pk_sid, S.enrollmentno, S.fullname,
                   CM.coursecode, CM.coursename,
                   C.fk_stucourseallocid AS alloc_id,
                   ISNULL(C.ith, 0) AS ith, ISNULL(C.eth, 0) AS eth,
                   ISNULL(C.ipr, 0) AS ipr, ISNULL(C.epr, 0) AS epr,
                   ISNULL(C.totthpr, 0) AS total_marks,
                   ISNULL(C.grace_marks_th, 0) AS grace_th,
                   ISNULL(C.grace_marks_pr, 0) AS grace_pr,
                   ISNULL(C.isgrace, 0) AS isgrace,
                   ISNULL(C.overallResultStatus, '') AS status
            FROM SMS_StuExamMarks_Cld C
            INNER JOIN SMS_StuCourseAllocation A ON C.fk_stucourseallocid = A.Pk_stucourseallocid
            INNER JOIN SMS_Student_Mst S ON A.fk_sturegid = S.pk_sid
            INNER JOIN SMS_DegreeCycle_Mst DC ON A.fk_degreecycleid = DC.pk_degreecycleid
            INNER JOIN SMS_Course_Mst CM ON A.fk_courseid = CM.pk_courseid
            WHERE S.fk_collegeid = ? AND A.fk_dgacasessionid = ?
              AND DC.fk_degreeid = ? AND DC.fk_semesterid = ?
              AND ISNULL(C.ispassed, 0) = 0
              {supply_cond}
            ORDER BY S.enrollmentno, CM.coursecode
        """, [filters['college_id'], filters['session_id'], filters['degree_id'], filters['semester_id']])

        fail_counts = {}
        for r in rows:
            fail_counts[r['pk_sid']] = fail_counts.get(r['pk_sid'], 0) + 1
        for r in rows:
            r['fail_count'] = fail_counts.get(r['pk_sid'], 0)
            fail_all.append(r)
            if r['fail_count'] <= 3:
                fail_upto3.append(r)

        if action == 'PRINT':
            pdf_rows = [
                [str(i), r['enrollmentno'] or '', r['fullname'] or '', r['coursecode'] or '',
                 str(r['total_marks']), str(r['grace_th']), str(r['grace_pr']), str(r['fail_count'])]
                for i, r in enumerate(fail_upto3 or fail_all, 1)
            ]
            return _export_report(
                'PDF',
                heading.upper(),
                f"Total Fail Course Records: {len(pdf_rows)}",
                ["S.No.", "Enrollment No.", "Student Name", "Course", "Total", "Grace Th", "Grace Pr", "Fail Courses"],
                pdf_rows,
                "Grace_Marks",
            )

    return render_template(
        'examination/grace_marks.html',
        heading=heading,
        route_ep=route_ep,
        is_supply=is_supply,
        filters=filters,
        colleges=_get_colleges(),
        sessions=InfrastructureModel.get_sessions(),
        degrees=_get_degrees_for_college(filters['college_id']),
        semesters=_get_semesters(),
        fail_all=fail_all,
        fail_upto3=fail_upto3,
    )


@examination_bp.route('/grace_marks', methods=['GET', 'POST'])
@permission_required('Grace Marks')
def grace_marks():
    return _grace_marks_handler(is_supply=False)


@examination_bp.route('/grace_marks_supply_summer', methods=['GET', 'POST'])
@permission_required('Grace Marks(Supplementary/Summer)')
def grace_marks_supply_summer():
    return _grace_marks_handler(is_supply=True)


# ---------------------------------------------------------------------------
# 6, 7, 8. MARKS ENTRY STATUS (UG/MBA, PG/PHD, SUPPLEMENTARY/SUMMER)
# ---------------------------------------------------------------------------
def _marks_entry_status_handler(mode):
    cfg = {
        'UG': ('Marks Entry Status For UG and MBA', 'examination.marks_entry_status_ug', True, 'Academic Session'),
        'PG': ('Marks Entry Status For PG/PHD', 'examination.marks_entry_status_pg', False, 'Academic Session'),
        'SUPPLY': ('Marks Entry Status For Supplementary/Summer', 'examination.marks_entry_status_supply', True, 'Current Session'),
    }[mode]
    heading, route_ep, show_grace, session_label = cfg

    filters = {
        'college_id': safe_str(request.values.get('college_id'), 15),
        'session_id': safe_str(request.values.get('session_id'), 15),
        'sem_type': safe_str(request.values.get('sem_type'), 5),
        'is_grace': '1' if request.values.get('is_grace') else '',
    }
    action = (request.values.get('action') or '').strip().upper()
    rows = []

    if action in ('VIEW', 'PDF', 'EXCEL') and filters['college_id'] and filters['session_id']:
        sem_sql = _sem_parity_clause(filters['sem_type'])
        extra_sql = ""
        if mode == 'UG':
            extra_sql = "AND ISNULL(DG.fk_degreetypeid, 1) IN (1, 4)"
        elif mode == 'PG':
            extra_sql = "AND ISNULL(DG.fk_degreetypeid, 1) IN (2, 3, 5)"
        elif mode == 'SUPPLY':
            extra_sql = "AND (ISNULL(A.IsSupplementary, 0) = 1 OR ISNULL(A.IsSummer, 0) = 1 OR ISNULL(MD.IsSupplySummerMarksFeed, 0) = 1)"

        rows = DB.fetch_all(f"""
            SELECT TOP 500
                   DG.degreename, SEM.semester_roman, CM.coursecode, CM.coursename,
                   COUNT(DISTINCT A.fk_sturegid) AS total_students,
                   COUNT(DISTINCT CASE WHEN MD.Pk_Stumarksdtlid IS NOT NULL THEN A.fk_sturegid END) AS marks_entered,
                   SUM(CASE WHEN ISNULL(MD.islocked, 0) = 1 THEN 1 ELSE 0 END) AS teacher_locked,
                   SUM(CASE WHEN ISNULL(MD.IsApprovedByHOD, 0) = 1 THEN 1 ELSE 0 END) AS hod_approved,
                   SUM(CASE WHEN ISNULL(MD.IsApprovedByDeanPGS, 0) = 1 THEN 1 ELSE 0 END) AS deanpgs_approved,
                   SUM(CASE WHEN ISNULL(MD.IsApprovedByCOE, 0) = 1 THEN 1 ELSE 0 END) AS coe_approved,
                   SUM(CASE WHEN ISNULL(MD.IsApprovedByRegistrar, 0) = 1 THEN 1 ELSE 0 END) AS reg_approved
            FROM SMS_StuCourseAllocation A
            INNER JOIN SMS_Student_Mst S ON A.fk_sturegid = S.pk_sid
            INNER JOIN SMS_DegreeCycle_Mst DC ON A.fk_degreecycleid = DC.pk_degreecycleid
            INNER JOIN SMS_Degree_Mst DG ON DC.fk_degreeid = DG.pk_degreeid
            INNER JOIN SMS_Semester_Mst SEM ON DC.fk_semesterid = SEM.pk_semesterid
            INNER JOIN SMS_Course_Mst CM ON A.fk_courseid = CM.pk_courseid
            LEFT JOIN SMS_StuExamMarks_Dtl MD ON MD.fk_stucourseallocid = A.Pk_stucourseallocid
            WHERE S.fk_collegeid = ? AND A.fk_dgacasessionid = ? AND {sem_sql} {extra_sql}
            GROUP BY DG.degreename, SEM.semester_roman, SEM.semesterorder, CM.coursecode, CM.coursename
            ORDER BY DG.degreename, SEM.semesterorder, CM.coursecode
        """, [filters['college_id'], filters['session_id']])

        for r in rows:
            if r['reg_approved'] and r['reg_approved'] > 0:
                r['status_color'] = '#d4edda'
                r['status_text'] = 'All Approval Complete'
            elif r['teacher_locked'] and r['teacher_locked'] > 0 and not r['hod_approved']:
                r['status_color'] = '#fff3cd'
                r['status_text'] = 'Pending HOD Approval'
            elif r['hod_approved'] and not r['reg_approved']:
                r['status_color'] = '#e8f4fd'
                r['status_text'] = 'Pending COE/Registrar Approval'
            else:
                r['status_color'] = '#cfe2ff'
                r['status_text'] = 'Pending Internal Submit'

        if action in ('PDF', 'EXCEL'):
            exp_rows = [
                [str(i), r['degreename'] or '', r['semester_roman'] or '', r['coursecode'] or '',
                 r['coursename'] or '', str(r['total_students']), str(r['marks_entered']),
                 'Yes' if r['hod_approved'] else 'No', 'Yes' if r['coe_approved'] else 'No',
                 'Yes' if r['reg_approved'] else 'No', r['status_text']]
                for i, r in enumerate(rows, 1)
            ]
            return _export_report(
                action,
                heading.upper(),
                f"Total Courses: {len(exp_rows)}",
                ["S.No.", "Degree", "Sem", "Course Code", "Course Name", "Students", "Entered", "HOD", "COE", "Reg.", "Status"],
                exp_rows,
                f"Marks_Entry_Status_{mode}",
            )

    return render_template(
        'examination/marks_entry_status.html',
        heading=heading,
        route_ep=route_ep,
        show_grace=show_grace,
        session_label=session_label,
        mode=mode,
        filters=filters,
        colleges=_get_colleges(),
        sessions=InfrastructureModel.get_sessions(),
        rows=rows,
    )


@examination_bp.route('/marks_entry_status_ug', methods=['GET', 'POST'])
@permission_required('Marks Entry Status for UG and MBA')
def marks_entry_status_ug():
    return _marks_entry_status_handler('UG')


@examination_bp.route('/marks_entry_status_pg', methods=['GET', 'POST'])
@permission_required('Marks Entry Status For PG/PHD')
def marks_entry_status_pg():
    return _marks_entry_status_handler('PG')


@examination_bp.route('/marks_entry_status_supply', methods=['GET', 'POST'])
@permission_required('Marks Entry Status for Supplementary/Summer')
def marks_entry_status_supply():
    return _marks_entry_status_handler('SUPPLY')


# ---------------------------------------------------------------------------
# 9-12. STUDENT RESULTS (UG, SUPPLEMENTARY, PG/MBA, SUMMER)
# ---------------------------------------------------------------------------
def _student_result_handler(mode):
    cfg = {
        'UG': ('Student Result for UG', 'examination.student_result_ug',
               ['DMC', 'RESULT NOTIFICATION', 'REVISED RESULT NOTIFICATION', 'NOTIFY STUDENTS'], True),
        'SUPPLY': ('Student Result For Supplementary', 'examination.student_result_supply',
                   ['DMC', 'RESULT NOTIFICATION', 'NOTIFY STUDENTS'], False),
        'PG': ('Student Result for PG', 'examination.student_result_pg',
               ['DMC', 'RESULT NOTIFICATION', 'NOTIFY STUDENTS'], True),
        'SUMMER': ('Student Result for Summer', 'examination.student_result_summer',
                   ['DMC SUMMER', 'RESULT NOTIFICATION', 'NOTIFY STUDENTS'], True),
    }[mode]
    heading, route_ep, report_types, show_get_btn = cfg

    filters = {
        'college_id': safe_str(request.values.get('college_id'), 15),
        'session_id': safe_str(request.values.get('session_id'), 15),
        'degree_id': safe_str(request.values.get('degree_id'), 15),
        'semester_id': safe_str(request.values.get('semester_id'), 15),
        'branch_id': safe_str(request.values.get('branch_id'), 15),
        'year_id': safe_str(request.values.get('year_id'), 15),
        'config_id': safe_str(request.values.get('config_id'), 15),
        'report_type': safe_str(request.values.get('report_type'), 40) or report_types[0],
        'report_format': safe_str(request.values.get('report_format'), 15) or 'PDF',
        'result_date': safe_str(request.values.get('result_date'), 15) or datetime.now().strftime('%d/%m/%Y'),
        'serial_no': safe_str(request.values.get('serial_no'), 30),
        'enrollment_no': safe_str(request.values.get('enrollment_no'), 30),
    }
    action = (request.values.get('action') or '').strip().upper()
    students = []

    if action in ('GET_STUDENTS', 'VIEW'):
        where = ["1=1"]
        params = []
        if filters['college_id']:
            where.append("S.fk_collegeid = ?"); params.append(filters['college_id'])
        if filters['session_id']:
            where.append("A.fk_dgacasessionid = ?"); params.append(filters['session_id'])
        if filters['degree_id']:
            where.append("DC.fk_degreeid = ?"); params.append(filters['degree_id'])
        if filters['semester_id']:
            where.append("DC.fk_semesterid = ?"); params.append(filters['semester_id'])
        if filters['enrollment_no']:
            where.append("S.enrollmentno LIKE ?"); params.append(f"%{filters['enrollment_no']}%")
        if mode in ('SUPPLY', 'SUMMER'):
            where.append("ISNULL(C.IsSupplySummerMarksProcess, 0) = 1")

        if params:
            students = DB.fetch_all(f"""
                SELECT TOP 400
                       S.pk_sid, S.enrollmentno, S.fullname, S.fname,
                       COUNT(DISTINCT A.fk_courseid) AS course_count,
                       SUM(ISNULL(C.crhrth, 0) + ISNULL(C.crhrpr, 0)) AS total_crhr,
                       MAX(C.gpa) AS sgpa,
                       MAX(C.OGPA) AS ogpa,
                       MAX(ISNULL(C.overallResultStatus, '')) AS result_status,
                       SUM(CASE WHEN ISNULL(C.ispassed, 0) = 1 THEN 1 ELSE 0 END) AS passed_cnt
                FROM SMS_StuExamMarks_Cld C
                INNER JOIN SMS_StuCourseAllocation A ON C.fk_stucourseallocid = A.Pk_stucourseallocid
                INNER JOIN SMS_Student_Mst S ON A.fk_sturegid = S.pk_sid
                INNER JOIN SMS_DegreeCycle_Mst DC ON A.fk_degreecycleid = DC.pk_degreecycleid
                WHERE {' AND '.join(where)}
                GROUP BY S.pk_sid, S.enrollmentno, S.fullname, S.fname
                ORDER BY S.enrollmentno
            """, params)

        if action == 'VIEW':
            exp_rows = [
                [str(i), s['enrollmentno'] or '', s['fullname'] or '', s['fname'] or '',
                 str(s['course_count']), f"{float(s['sgpa'] or 0):.3f}", f"{float(s['ogpa'] or 0):.3f}",
                 s['result_status'] or ('PASS' if s['passed_cnt'] == s['course_count'] else 'RE-APPEAR')]
                for i, s in enumerate(students, 1)
            ]
            return _export_report(
                filters['report_format'],
                f"{heading.upper()} — {filters['report_type']}",
                f"Date: {filters['result_date']} | Serial No: {filters['serial_no'] or '-'} | Students: {len(exp_rows)}",
                ["S.No.", "Enrollment No.", "Student Name", "Father's Name", "Courses", "GPA", "OGPA", "Result"],
                exp_rows,
                f"Student_Result_{mode}",
            )

    exam_configs = (
        ExaminationModel.get_formatted_exam_configs(filters['degree_id'], filters['session_id'])
        if filters['degree_id'] and filters['session_id']
        else []
    )
    return render_template(
        'examination/student_result_report.html',
        heading=heading,
        route_ep=route_ep,
        mode=mode,
        report_types=report_types,
        show_get_btn=show_get_btn,
        filters=filters,
        colleges=_get_colleges(),
        sessions=InfrastructureModel.get_sessions(),
        degrees=_get_degrees_for_college(filters['college_id']),
        semesters=_get_semesters(),
        branches=_get_branches(filters['degree_id']),
        years=_get_years(),
        exam_configs=exam_configs,
        students=students,
    )


@examination_bp.route('/student_result_ug', methods=['GET', 'POST'])
@permission_required('Student Result for UG')
def student_result_ug():
    return _student_result_handler('UG')


@examination_bp.route('/student_result_supply', methods=['GET', 'POST'])
@permission_required('Student Result for Supplementary')
def student_result_supply():
    return _student_result_handler('SUPPLY')


@examination_bp.route('/student_result_pg', methods=['GET', 'POST'])
@permission_required('Student Result for PG and MBA')
def student_result_pg():
    return _student_result_handler('PG')


@examination_bp.route('/student_result_summer', methods=['GET', 'POST'])
@permission_required('Student Result for Summer')
def student_result_summer():
    return _student_result_handler('SUMMER')


# ---------------------------------------------------------------------------
# 3-5 & 13-21. REMAINING 11 POST-EXAM & RESULTS REPORT PAGES
# ---------------------------------------------------------------------------
@examination_bp.route('/print_result_report', methods=['GET', 'POST'])
@permission_required('Print Result Report')
def print_result_report():
    filters = {
        'college_id': safe_str(request.values.get('college_id'), 15),
        'session_id': safe_str(request.values.get('session_id'), 15),
        'degree_id': safe_str(request.values.get('degree_id'), 15),
        'semester_id': safe_str(request.values.get('semester_id'), 15),
        'branch_id': safe_str(request.values.get('branch_id'), 15),
        'year_id': safe_str(request.values.get('year_id'), 15),
        'config_id': safe_str(request.values.get('config_id'), 15),
        'exam_type': safe_str(request.values.get('exam_type'), 25) or 'REGULAR',
        'report_format': safe_str(request.values.get('report_format'), 15) or 'PDF',
    }
    action = (request.values.get('action') or '').strip().upper()
    rows = []
    if action and filters['college_id'] and filters['session_id'] and filters['degree_id']:
        where = ["S.fk_collegeid = ?", "A.fk_dgacasessionid = ?", "DC.fk_degreeid = ?"]
        params = [filters['college_id'], filters['session_id'], filters['degree_id']]
        if filters['semester_id']:
            where.append("DC.fk_semesterid = ?"); params.append(filters['semester_id'])
        if filters['exam_type'] == 'SUPPLY':
            where.append("ISNULL(C.IsSupplySummerMarksProcess, 0) = 1")
        if action == 'GRACE_AWARDED':
            where.append("ISNULL(C.isgrace, 0) = 1")
        rows = DB.fetch_all(f"""
            SELECT TOP 500
                   S.enrollmentno, S.fullname, CM.coursecode, CM.coursename,
                   ISNULL(C.ith, 0) AS ith, ISNULL(C.eth, 0) AS eth,
                   ISNULL(C.ipr, 0) AS ipr, ISNULL(C.epr, 0) AS epr,
                   ISNULL(C.grace_marks_th, 0) + ISNULL(C.grace_marks_pr, 0) AS grace,
                   ISNULL(C.totthpr, 0) AS total, ISNULL(C.gp, 0) AS gp,
                   ISNULL(C.overallResultStatus, '') AS status
            FROM SMS_StuExamMarks_Cld C
            INNER JOIN SMS_StuCourseAllocation A ON C.fk_stucourseallocid = A.Pk_stucourseallocid
            INNER JOIN SMS_Student_Mst S ON A.fk_sturegid = S.pk_sid
            INNER JOIN SMS_DegreeCycle_Mst DC ON A.fk_degreecycleid = DC.pk_degreecycleid
            INNER JOIN SMS_Course_Mst CM ON A.fk_courseid = CM.pk_courseid
            WHERE {' AND '.join(where)}
            ORDER BY S.enrollmentno, CM.coursecode
        """, params)

        if action in ('WITHOUT_GRACE', 'AFTER_GRACE', 'GRACE_AWARDED', 'MARKS_DETAIL'):
            exp_rows = [
                [str(i), r['enrollmentno'] or '', r['fullname'] or '', r['coursecode'] or '',
                 str(r['ith']), str(r['eth']), str(r['ipr']), str(r['epr']),
                 str(r['grace']), str(r['total']), str(r['gp']), r['status'] or '']
                for i, r in enumerate(rows, 1)
            ]
            return _export_report(
                filters['report_format'],
                f"PRINT MARKS REPORT ({action.replace('_', ' ')})",
                f"Total Records: {len(exp_rows)}",
                ["S.No.", "Enrollment", "Student", "Course", "ITh", "ETh", "IPr", "EPr", "Grace", "Total", "GP", "Status"],
                exp_rows,
                f"Print_Marks_{action}",
            )

    return render_template(
        'examination/exam_post_reports.html',
        report_mode='print_result_report',
        heading='Print Marks Report',
        filters=filters,
        colleges=_get_colleges(),
        sessions=InfrastructureModel.get_sessions(),
        degrees=_get_degrees_for_college(filters['college_id']),
        semesters=_get_semesters(),
        branches=_get_branches(filters['degree_id']),
        years=_get_years(),
        exam_configs=ExaminationModel.get_formatted_exam_configs(filters['degree_id'], filters['session_id']) if filters['degree_id'] and filters['session_id'] else [],
        rows=rows,
    )


@examination_bp.route('/encrypted_rollno_report', methods=['GET', 'POST'])
@permission_required('Encrypted Roll Number Report')
def encrypted_rollno_report():
    filters = {
        'college_id': safe_str(request.values.get('college_id'), 15),
        'session_id': safe_str(request.values.get('session_id'), 15),
        'degree_id': safe_str(request.values.get('degree_id'), 15),
        'semester_id': safe_str(request.values.get('semester_id'), 15),
        'branch_id': safe_str(request.values.get('branch_id'), 15),
        'year_id': safe_str(request.values.get('year_id'), 15),
        'report_format': safe_str(request.values.get('report_format'), 15) or 'PDF',
    }
    action = (request.values.get('action') or '').strip().upper()
    rows = []
    if action in ('VIEW', 'PDF', 'EXCEL') and filters['session_id']:
        where = ["M.fk_sessionid = ?"]
        params = [filters['session_id']]
        if filters['college_id']:
            where.append("M.fk_collegeid = ?"); params.append(filters['college_id'])
        if filters['semester_id']:
            where.append("M.pk_semesterid = ?"); params.append(filters['semester_id'])
        if filters['year_id']:
            where.append("M.fk_degreeyearid = ?"); params.append(filters['year_id'])
        rows = DB.fetch_all(f"""
            SELECT TOP 500
                   S.enrollmentno, S.fullname, D.originalRollNo, D.RollNumber,
                   D.EncryptRoll, D.encryptuniv, M.prefix, M.ENCRYPTPREFIX
            FROM SMS_RollNumber_Dtl D
            INNER JOIN SMS_RollNumber_Mst M ON D.fk_RollNoid = M.Pk_rollnoid
            INNER JOIN SMS_Student_Mst S ON D.fk_sturegid = S.pk_sid
            WHERE {' AND '.join(where)}
            ORDER BY S.enrollmentno
        """, params)
        if action in ('PDF', 'EXCEL') or (action == 'VIEW' and filters['report_format'] != 'HTML'):
            if action != 'VIEW':
                exp_rows = [
                    [str(i), r['enrollmentno'] or '', r['fullname'] or '', r['originalRollNo'] or '',
                     str(r['RollNumber'] or ''), r['EncryptRoll'] or '', r['encryptuniv'] or '']
                    for i, r in enumerate(rows, 1)
                ]
                return _export_report(
                    action,
                    "ENCRYPTED ROLL NUMBER REPORT",
                    f"Total Students: {len(exp_rows)}",
                    ["S.No.", "Enrollment No.", "Student Name", "Original Roll No.", "Roll No.", "Encrypted Roll", "Encrypt Univ"],
                    exp_rows,
                    "Encrypted_RollNo",
                )

    return render_template(
        'examination/exam_post_reports.html',
        report_mode='encrypted_rollno_report',
        heading='Encrypted Roll Number Report',
        filters=filters,
        colleges=_get_colleges(),
        sessions=InfrastructureModel.get_sessions(),
        degrees=_get_degrees_for_college(filters['college_id']),
        semesters=_get_semesters(),
        branches=_get_branches(filters['degree_id']),
        years=_get_years(),
        rows=rows,
    )


@examination_bp.route('/rechecking_status', methods=['GET', 'POST'])
@permission_required('Rechecking Status')
def rechecking_status():
    filters = {
        'session_id': safe_str(request.values.get('session_id'), 15),
        'degree_id': safe_str(request.values.get('degree_id'), 15),
        'sem_type': safe_str(request.values.get('sem_type'), 5),
    }
    action = (request.values.get('action') or '').strip().upper()
    rows = []
    if action in ('GET_STATUS', 'APPROVAL_STATUS', 'VIEW_REPORT') and filters['session_id']:
        where = ["A.fk_dgacasessionid = ?", _sem_parity_clause(filters['sem_type'])]
        params = [filters['session_id']]
        if filters['degree_id']:
            where.append("DC.fk_degreeid = ?"); params.append(filters['degree_id'])
        rows = DB.fetch_all(f"""
            SELECT TOP 500
                   S.enrollmentno, S.fullname, DG.degreename, SEM.semester_roman,
                   CM.coursecode, CM.coursename,
                   R.marks_obt AS new_marks, R.maxmarks,
                   ISNULL(R.IsApprovedByHOD, 0) AS hod_ok,
                   ISNULL(R.IsApprovedByCOE, 0) AS coe_ok,
                   ISNULL(R.IsApprovedByRegistrar, 0) AS reg_ok
            FROM sms_stuexammarks_dtl_reval R
            INNER JOIN SMS_StuCourseAllocation A ON R.fk_stucourseallocid = A.Pk_stucourseallocid
            INNER JOIN SMS_Student_Mst S ON A.fk_sturegid = S.pk_sid
            INNER JOIN SMS_DegreeCycle_Mst DC ON A.fk_degreecycleid = DC.pk_degreecycleid
            INNER JOIN SMS_Degree_Mst DG ON DC.fk_degreeid = DG.pk_degreeid
            INNER JOIN SMS_Semester_Mst SEM ON DC.fk_semesterid = SEM.pk_semesterid
            INNER JOIN SMS_Course_Mst CM ON A.fk_courseid = CM.pk_courseid
            WHERE {' AND '.join(where)}
            ORDER BY S.enrollmentno, CM.coursecode
        """, params)
        if action == 'VIEW_REPORT':
            exp_rows = [
                [str(i), r['enrollmentno'] or '', r['fullname'] or '', r['degreename'] or '',
                 r['coursecode'] or '', str(r['new_marks'] or ''), str(r['maxmarks'] or ''),
                 'Yes' if r['hod_ok'] else 'Pending', 'Yes' if r['coe_ok'] else 'Pending',
                 'Yes' if r['reg_ok'] else 'Pending']
                for i, r in enumerate(rows, 1)
            ]
            return _export_report(
                'PDF',
                "RECHECKING / RE-EVALUATION STATUS REPORT",
                f"Total Records: {len(exp_rows)}",
                ["S.No.", "Enrollment", "Student", "Degree", "Course", "New Marks", "Max", "HOD", "COE", "Registrar"],
                exp_rows,
                "Rechecking_Status",
            )

    return render_template(
        'examination/exam_post_reports.html',
        report_mode='rechecking_status',
        heading='Rechecking Status',
        filters=filters,
        sessions=InfrastructureModel.get_sessions(),
        degrees=_get_degrees_for_college(),
        rows=rows,
    )


def _fmt_clean_num(val, decimals=2, empty_if_zero=False):
    if val is None:
        return ''
    try:
        f = float(val)
    except Exception:
        return str(val).strip()
    if empty_if_zero and abs(f) < 1e-9:
        return ''
    if abs(f - round(f)) < 1e-9:
        return str(int(round(f)))
    s = f'{f:.{decimals}f}'.rstrip('0').rstrip('.')
    return s or '0'


def _fmt_fixed1(val):
    if val is None:
        return ''
    try:
        return f'{float(val):.1f}'
    except Exception:
        return str(val).strip()


def _fetch_transcript_courses(pk_sid):
    """Fetch chronologically ordered course rows for official Transcript of Academic Records."""
    raw = DB.fetch_all("""
        SELECT CA.Pk_stucourseallocid,
               ISNULL(SES.sessionorder, 0) AS sessionorder,
               LTRIM(RTRIM(ISNULL(SES.sessionname, ''))) AS sessionname,
               ISNULL(SM.semesterorder, 0) AS semesterorder,
               LTRIM(RTRIM(ISNULL(SM.semester_roman, ''))) AS semester_roman,
               LTRIM(RTRIM(ISNULL(CR.coursecode, ''))) AS coursecode,
               LTRIM(RTRIM(ISNULL(CR.coursename, ''))) AS coursename,
               ISNULL(MC.crhrth, 0) AS crhrth,
               ISNULL(MC.crhrpr, 0) AS crhrpr,
               MC.gp, MC.CP, MC.ispassed,
               MC.ithgradeid, MC.ethgradeid,
               LTRIM(RTRIM(ISNULL(MG.marksgrade, ''))) AS marksgrade,
               MC.ID
        FROM SMS_StuCourseAllocation CA
        INNER JOIN SMS_StuExamMarks_Cld MC ON MC.fk_stucourseallocid = CA.Pk_stucourseallocid
        LEFT JOIN SMS_DegreeCycle_Mst DC ON CA.fk_degreecycleid = DC.pk_degreecycleid
        LEFT JOIN SMS_Semester_Mst SM ON DC.fk_semesterid = SM.pk_semesterid
        LEFT JOIN SMS_AcademicSession_Mst SES ON CA.fk_dgacasessionid = SES.pk_sessionid
        LEFT JOIN SMS_Course_Mst CR ON CA.fk_courseid = CR.pk_courseid
        LEFT JOIN SMS_MarksGrade_Mst MG ON MG.pk_marksgradeid = COALESCE(NULLIF(MC.ithgradeid, 0), NULLIF(MC.ethgradeid, 0))
        WHERE CA.fk_sturegid = ?
        ORDER BY ISNULL(SES.sessionorder, 0), ISNULL(SM.semesterorder, 0), CA.Pk_stucourseallocid, MC.ID DESC
    """, [pk_sid])
    # Deduplicate by Pk_stucourseallocid keeping latest MC.ID
    dedup, seen = [], set()
    for r in raw:
        aid = r['Pk_stucourseallocid']
        if aid in seen:
            continue
        seen.add(aid)
        dedup.append(r)
    return dedup


@examination_bp.route('/consolidate_results', methods=['GET', 'POST'])
@permission_required('Consolidate Results')
def consolidate_results():
    enr = safe_str(request.values.get('enrollment_no'), 30)
    action = (request.values.get('action') or '').strip().upper()
    student, rows = None, []
    if enr:
        student = DB.fetch_one("""
            SELECT TOP 1 S.pk_sid, S.enrollmentno, S.fullname, S.fname,
                   C.collegename, D.degreename
            FROM SMS_Student_Mst S
            LEFT JOIN SMS_College_Mst C ON S.fk_collegeid = C.pk_collegeid
            LEFT JOIN SMS_Degree_Mst D ON S.fk_degreeid = D.pk_degreeid
            WHERE S.enrollmentno = ? OR S.AdmissionNo = ?
        """, [enr, enr])
        if student:
            raw_rows = DB.fetch_all("""
                SELECT A.Pk_stucourseallocid,
                       LTRIM(RTRIM(ISNULL(SEM.semester_roman, ''))) AS semester_roman,
                       LTRIM(RTRIM(ISNULL(CM.coursecode, ''))) AS coursecode,
                       LTRIM(RTRIM(ISNULL(CM.coursename, ''))) AS coursename,
                       LTRIM(RTRIM(ISNULL(SES.sessionname, ''))) AS sessionname,
                       ISNULL(C.crhrth, 0) AS cr_th,
                       ISNULL(C.crhrpr, 0) AS cr_pr,
                       C.eth, C.epr, C.ethepr, C.eth_max, C.epr_max,
                       C.ith, C.ipr, C.ithipr,
                       C.gp, C.CP AS cp, C.gpa, C.OGPA AS ogpa,
                       ISNULL(C.grace_marks_ith, 0) + ISNULL(C.grace_marks_ipr, 0) AS int_grace,
                       ISNULL(C.grace_marks_eth, 0) + ISNULL(C.grace_marks_epr, 0) AS ext_grace,
                       LTRIM(RTRIM(ISNULL(MG.marksgrade, ''))) AS nc_remarks,
                       C.ID
                FROM SMS_StuExamMarks_Cld C
                INNER JOIN SMS_StuCourseAllocation A ON C.fk_stucourseallocid = A.Pk_stucourseallocid
                INNER JOIN SMS_DegreeCycle_Mst DC ON A.fk_degreecycleid = DC.pk_degreecycleid
                INNER JOIN SMS_Semester_Mst SEM ON DC.fk_semesterid = SEM.pk_semesterid
                INNER JOIN SMS_Course_Mst CM ON A.fk_courseid = CM.pk_courseid
                LEFT JOIN SMS_AcademicSession_Mst SES ON A.fk_dgacasessionid = SES.pk_sessionid
                LEFT JOIN SMS_MarksGrade_Mst MG ON MG.pk_marksgradeid = COALESCE(NULLIF(C.ithgradeid, 0), NULLIF(C.ethgradeid, 0))
                WHERE A.fk_sturegid = ?
                ORDER BY ISNULL(SES.sessionorder, 0), ISNULL(SEM.semesterorder, 0), A.Pk_stucourseallocid, C.ID DESC
            """, [student['pk_sid']])

            seen_alloc = set()
            for r in raw_rows:
                aid = r['Pk_stucourseallocid']
                if aid in seen_alloc:
                    continue
                seen_alloc.add(aid)

                # External marks: live shows '-' for practical-only (cr_th == 0 and no ext marks)
                has_ext = (r['cr_th'] > 0) or (r['eth'] is not None) or (r['epr'] is not None) or (r['eth_max'] or 0) > 0
                if not has_ext and (r['ethepr'] is None or float(r['ethepr'] or 0) == 0):
                    ext_disp = '-'
                else:
                    ext_disp = _fmt_clean_num(r['ethepr'] if r['ethepr'] is not None else 0, decimals=1)

                int_disp = '-' if (r['ithipr'] is None and r['nc_remarks']) else _fmt_clean_num(r['ithipr'] if r['ithipr'] is not None else 0, decimals=1)
                gp_disp = '' if r['nc_remarks'] else _fmt_fixed1(r['gp'])
                cp_disp = '' if (r['nc_remarks'] or r['cp'] is None) else _fmt_fixed1(r['cp'])
                gpa_disp = '0' if (r['gpa'] is None or float(r['gpa'] or 0) == 0) else _fmt_clean_num(r['gpa'], decimals=2)
                ogpa_disp = _fmt_clean_num(r['ogpa'], decimals=2) if r['ogpa'] is not None else '0'

                rows.append({
                    'Semester': r['semester_roman'],
                    'Course Code': r['coursecode'],
                    'Course Name': r['coursename'],
                    'Session': r['sessionname'],
                    'Credit Hours': f"{r['cr_th']}+{r['cr_pr']}",
                    'Ext Marks': ext_disp,
                    'Int Marks': int_disp,
                    'GP': gp_disp,
                    'CP': cp_disp,
                    'GPA': gpa_disp,
                    'OGPA': ogpa_disp,
                    'Int Grace': _fmt_clean_num(r['int_grace'], decimals=1, empty_if_zero=True),
                    'Ext Grace': _fmt_clean_num(r['ext_grace'], decimals=1, empty_if_zero=True),
                    'Non_Credit Remarks': r['nc_remarks'],
                })

            if action == 'PDF':
                exp_rows = [
                    [r['Semester'], r['Course Code'], r['Course Name'], r['Session'],
                     r['Credit Hours'], r['Ext Marks'], r['Int Marks'], r['GP'], r['CP'],
                     r['GPA'], r['OGPA'], r['Int Grace'], r['Ext Grace'], r['Non_Credit Remarks']]
                    for r in rows
                ]
                return _export_report(
                    'PDF',
                    "CONSOLIDATED RESULT STATEMENT",
                    f"{student['enrollmentno']} — {student['fullname']} | {student['degreename'] or ''}",
                    ["Semester", "Course Code", "Course Name", "Session", "Credit Hours",
                     "Ext Marks", "Int Marks", "GP", "CP", "GPA", "OGPA",
                     "Int Grace", "Ext Grace", "Non_Credit Remarks"],
                    exp_rows,
                    f"Consolidate_Result_{student['enrollmentno']}",
                    landscape_mode=True,
                )
        else:
            flash(f'No student found with Enrollment No. "{enr}".', 'warning')
    return render_template(
        'examination/exam_post_reports.html',
        report_mode='consolidate_results',
        heading='View Record — Consolidate Results',
        filters={'enrollment_no': enr},
        student=student,
        rows=rows,
    )


@examination_bp.route('/dmc_notification_report', methods=['GET', 'POST'])
@permission_required('DMC & Notification Report')
def dmc_notification_report():
    filters = {
        'college_id': safe_str(request.values.get('college_id'), 15),
        'session_id': safe_str(request.values.get('session_id'), 15),
        'degree_id': safe_str(request.values.get('degree_id'), 15),
        'semester_id': safe_str(request.values.get('semester_id'), 15),
        'report_type': safe_str(request.values.get('report_type'), 30) or 'DMC',
    }
    action = (request.values.get('action') or '').strip().upper()
    rows = []
    if action in ('VIEW', 'PRINT'):
        if not filters['college_id'] or not filters['session_id'] or not filters['degree_id']:
            flash('Please select College, Academic Session, and Degree.', 'warning')
        else:
            rt = filters['report_type']
            where = ["M.fk_collegeid = ?", "M.fk_sessionid = ?", "M.fk_degreeid = ?"]
            params = [filters['college_id'], filters['session_id'], filters['degree_id']]
            if filters['semester_id']:
                where.append("M.fk_semesterid = ?")
                params.append(filters['semester_id'])

            if rt in ('DMC', 'DMC Supplementary'):
                where.append("M.Result_Type = '1'")
                if rt == 'DMC Supplementary':
                    where.append("ISNULL(M.IsSupplySummer, 0) = 1")
                else:
                    where.append("ISNULL(M.IsSupplySummer, 0) = 0")

                raw = DB.fetch_all(f"""
                    SELECT S.enrollmentno, S.fullname,
                           LTRIM(RTRIM(ISNULL(SEM.semester_roman, ''))) AS semester_roman,
                           LTRIM(RTRIM(ISNULL(D.DMC_SrNo, ''))) AS dmc_srno,
                           M.Result_date
                    FROM SMS_ResultDMCNotification_Mst M
                    INNER JOIN SMS_ResultDMCNotification_Dtl D ON M.Pk_ResultID = D.fk_ResultID
                    INNER JOIN SMS_Student_Mst S ON D.fk_sid = S.pk_sid
                    LEFT JOIN SMS_Semester_Mst SEM ON M.fk_semesterid = SEM.pk_semesterid
                    WHERE {' AND '.join(where)}
                    ORDER BY ISNULL(SEM.semesterorder, 0), M.Result_date, S.enrollmentno, D.DMC_SrNo
                """, params)

                for r in raw:
                    dt_s = r['Result_date'].strftime('%d/%m/%Y') if hasattr(r['Result_date'], 'strftime') else str(r['Result_date'] or '')
                    rows.append({
                        'Enrollment No.': r['enrollmentno'] or '',
                        'Student Name': r['fullname'] or '',
                        'Semester': r['semester_roman'],
                        'Report Type': 'DMC',
                        'Sno. of DMC': r['dmc_srno'],
                        'Report Generation Date': dt_s,
                    })

                if not rows:
                    flash(f'No {rt} records found for the selected criteria.', 'warning')
                elif action == 'PRINT':
                    col_nm = DB.fetch_scalar("SELECT collegename FROM SMS_College_Mst WHERE pk_collegeid = ?", [filters['college_id']]) or ''
                    ses_nm = DB.fetch_scalar("SELECT LTRIM(RTRIM(sessionname)) FROM SMS_AcademicSession_Mst WHERE pk_sessionid = ?", [filters['session_id']]) or ''
                    deg_nm = DB.fetch_scalar("SELECT degreename FROM SMS_Degree_Mst WHERE pk_degreeid = ?", [filters['degree_id']]) or ''
                    exp_rows = [
                        [str(i), r['Enrollment No.'], r['Student Name'], r['Semester'],
                         r['Report Type'], r['Sno. of DMC'], r['Report Generation Date']]
                        for i, r in enumerate(rows, 1)
                    ]
                    return _export_report(
                        'PDF',
                        f"DMC & NOTIFICATION REPORT — {rt.upper()}",
                        f"{col_nm} | Session: {ses_nm} | Degree: {deg_nm} | Total Records: {len(exp_rows)}",
                        ["S.No.", "Enrollment No.", "Student Name", "Semester", "Report Type", "Sno. of DMC", "Report Generation Date"],
                        exp_rows,
                        f"DMC_Report_{rt.replace(' ', '_')}",
                    )
            else:
                if rt == 'Notify Students':
                    where.append("M.Result_Type = '5'")
                    lbl_type = 'NOTIFY STUDENT'
                else:
                    where.append("M.Result_Type = '4'")
                    lbl_type = 'RESULT NOTIFICATION'

                raw = DB.fetch_all(f"""
                    SELECT LTRIM(RTRIM(ISNULL(SEM.semester_roman, ''))) AS semester_roman,
                           M.Result_date
                    FROM SMS_ResultDMCNotification_Mst M
                    LEFT JOIN SMS_Semester_Mst SEM ON M.fk_semesterid = SEM.pk_semesterid
                    WHERE {' AND '.join(where)}
                    ORDER BY ISNULL(SEM.semesterorder, 0), M.Result_date, M.Pk_ResultID
                """, params)

                for r in raw:
                    dt_s = r['Result_date'].strftime('%d/%m/%Y') if hasattr(r['Result_date'], 'strftime') else str(r['Result_date'] or '')
                    rows.append({
                        'Semester': r['semester_roman'],
                        'Report Type': lbl_type,
                        'Report Generation Date': dt_s,
                    })

                if not rows:
                    flash(f'No {rt} records found for the selected criteria.', 'warning')
                elif action == 'PRINT':
                    col_nm = DB.fetch_scalar("SELECT collegename FROM SMS_College_Mst WHERE pk_collegeid = ?", [filters['college_id']]) or ''
                    ses_nm = DB.fetch_scalar("SELECT LTRIM(RTRIM(sessionname)) FROM SMS_AcademicSession_Mst WHERE pk_sessionid = ?", [filters['session_id']]) or ''
                    deg_nm = DB.fetch_scalar("SELECT degreename FROM SMS_Degree_Mst WHERE pk_degreeid = ?", [filters['degree_id']]) or ''
                    exp_rows = [
                        [str(i), r['Semester'], r['Report Type'], r['Report Generation Date']]
                        for i, r in enumerate(rows, 1)
                    ]
                    return _export_report(
                        'PDF',
                        f"DMC & NOTIFICATION REPORT — {lbl_type}",
                        f"{col_nm} | Session: {ses_nm} | Degree: {deg_nm} | Total Records: {len(exp_rows)}",
                        ["S.No.", "Semester", "Report Type", "Report Generation Date"],
                        exp_rows,
                        f"Notification_Report_{rt.replace(' ', '_')}",
                    )

    return render_template(
        'examination/exam_post_reports.html',
        report_mode='dmc_notification_report',
        heading='DMC & Notification Report',
        filters=filters,
        colleges=_get_colleges(),
        sessions=InfrastructureModel.get_sessions(),
        degrees=_get_degrees_for_college(filters['college_id']),
        semesters=_get_semesters(),
        rows=rows,
    )


def _degree_certificate_handler(level):
    is_pg = (level == 'PG')
    heading = 'Print Degree Certificates For PG' if is_pg else 'Print Degree Certificates For UG'
    cert_types = [
        'PROVISIONAL DEGREE CERTIFICATE', 'DEGREE CERTIFICATE',
        'MIGRATION CERTIFICATE', 'CHARACTER CERTIFICATE',
    ]
    if is_pg:
        cert_types.append('TRANSCRIPT CERTIFICATE')

    filters = {
        'college_id': safe_str(request.values.get('college_id'), 15),
        'session_id': safe_str(request.values.get('session_id'), 15),
        'degree_id': safe_str(request.values.get('degree_id'), 15),
        'semester_id': safe_str(request.values.get('semester_id'), 15),
        'year_id': safe_str(request.values.get('year_id'), 15),
        'month_year': safe_str(request.values.get('month_year'), 40),
        'month_year_h': safe_str(request.values.get('month_year_h'), 40),
        'report_type': safe_str(request.values.get('report_type'), 40) or cert_types[0],
        'enrollment_no': safe_str(request.values.get('enrollment_no'), 30),
        'serial_no': safe_str(request.values.get('serial_no'), 30),
        'report_format': safe_str(request.values.get('report_format'), 15) or 'PDF',
        'preprinted': safe_str(request.values.get('preprinted'), 5),
    }
    action = (request.values.get('action') or '').strip().upper()
    rows = []
    if action == 'PRINT':
        cert_code_map = {
            'PROVISIONAL DEGREE CERTIFICATE': 'PDC',
            'CHARACTER CERTIFICATE': 'CC',
            'MIGRATION CERTIFICATE': 'MC',
            'DEGREE CERTIFICATE': 'DC',
            'TRANSCRIPT CERTIFICATE': 'TC',
        }
        dc_pdc_code = cert_code_map.get(filters['report_type'], 'PDC')
        log_mst = 'PGDegreePrintLog_MST' if is_pg else 'DegreePrintLog_MST'
        log_dtl = 'PGDegreePrintLog_DTL' if is_pg else 'DegreePrintLog_DTL'
        is_transcript = (filters['report_type'] == 'TRANSCRIPT CERTIFICATE')
        include_header = (filters['preprinted'] != '1')

        where, params = ["1=1"], []
        if filters['enrollment_no']:
            enr_val = filters['enrollment_no'].strip()
            exact_cnt = DB.fetch_scalar(
                "SELECT COUNT(*) FROM SMS_Student_Mst WHERE enrollmentno = ? OR AdmissionNo = ?",
                [enr_val, enr_val],
            )
            if exact_cnt:
                where.append("(S.enrollmentno = ? OR S.AdmissionNo = ?)")
                params.extend([enr_val, enr_val])
            else:
                where.append("(S.enrollmentno LIKE ? OR S.AdmissionNo LIKE ?)")
                params.extend([f"%{enr_val}%", f"%{enr_val}%"])
        else:
            if not filters['college_id'] and not filters['degree_id']:
                flash('Please select at least a College / Degree or enter an Enrollment No.', 'warning')
                return render_template(
                    'examination/exam_post_reports.html',
                    report_mode=f'degree_certificates_{level.lower()}',
                    heading=heading,
                    cert_types=cert_types,
                    filters=filters,
                    colleges=_get_colleges(),
                    sessions=InfrastructureModel.get_sessions(),
                    degrees=_get_degrees_for_college(filters['college_id'], level),
                    semesters=_get_semesters(),
                    years=_get_years(),
                    rows=[],
                )
            # Batch printing: exclude cancelled/dummy students and require processed results
            where.append("ISNULL(S.IsRegCancel, 0) = 0")
            where.append("LTRIM(RTRIM(ISNULL(S.enrollmentno, ''))) <> ''")
            where.append("(ISNULL(LM.OGPA, 0) > 0 OR ISNULL(LM.overallObtainedMarks, 0) > 0)")
            if is_pg:
                where.append("D.fk_degreetypeid IN (1, 2, 4)")
            else:
                where.append("D.fk_degreetypeid = 3")
        if filters['college_id']:
            where.append("S.fk_collegeid = ?")
            params.append(filters['college_id'])
        if filters['degree_id']:
            where.append("S.fk_degreeid = ?")
            params.append(filters['degree_id'])
        if filters['session_id'] and not filters['enrollment_no']:
            where.append("""
                (EXISTS (
                    SELECT 1 FROM SMS_StuCourseAllocation CA_S
                    INNER JOIN SMS_StuExamMarks_Cld MC_S ON MC_S.fk_stucourseallocid = CA_S.Pk_stucourseallocid
                    WHERE CA_S.fk_sturegid = S.pk_sid AND CA_S.fk_dgacasessionid = ?
                ) OR EXISTS (
                    SELECT 1 FROM SMS_StudentDegreeComplete_Dtl DCD
                    INNER JOIN SMS_StudentDegreeComplete_Mst DCM ON DCD.FK_SDCId = DCM.PK_SDCId
                    WHERE DCD.Fk_Sid = S.pk_sid AND DCM.fk_SessionId = ?
                ))
            """)
            params.extend([filters['session_id'], filters['session_id']])
        if (filters['semester_id'] or filters['year_id']) and not filters['enrollment_no']:
            sub_w, sub_p = ["CA_F.fk_sturegid = S.pk_sid"], []
            if filters['semester_id']:
                sub_w.append("DC_F.fk_semesterid = ?")
                sub_p.append(filters['semester_id'])
            if filters['year_id']:
                sub_w.append("DC_F.fk_degreeyearid = ?")
                sub_p.append(filters['year_id'])
            if filters['session_id']:
                sub_w.append("CA_F.fk_dgacasessionid = ?")
                sub_p.append(filters['session_id'])
            where.append(f"""
                EXISTS (
                    SELECT 1 FROM SMS_StuCourseAllocation CA_F
                    INNER JOIN SMS_StuExamMarks_Cld MC_F ON MC_F.fk_stucourseallocid = CA_F.Pk_stucourseallocid
                    INNER JOIN SMS_DegreeCycle_Mst DC_F ON CA_F.fk_degreecycleid = DC_F.pk_degreecycleid
                    WHERE {' AND '.join(sub_w)}
                )
            """)
            params.extend(sub_p)

        photo_col = ", S.photoimage" if is_transcript else ""
        rows = DB.fetch_all(f"""
            SELECT TOP 200
                   S.pk_sid, S.enrollmentno, S.AdmissionNo, S.fullname, S.fname, S.mname, S.gender,
                   S.dgcompleteddate{photo_col},
                   C.collegename, C.collegecode,
                   D.degreename,
                   ISNULL(NULLIF(LTRIM(RTRIM(D.degree_desc)), ''), D.degreename) AS degree_desc,
                   LTRIM(RTRIM(ISNULL(B.Branchname, ''))) AS Branchname,
                   LTRIM(RTRIM(ISNULL(B.Branchname, ''))) AS department_name,
                   LTRIM(RTRIM(ISNULL(BMJ.Branchname, ISNULL(B.Branchname, '')))) AS major_field,
                   LTRIM(RTRIM(ISNULL(BMN.Branchname, ''))) AS minor_field,
                   TH.thesis_title,
                   LM.OGPA AS ogpa,
                   LM.Overall_CreditPoint AS overall_cp,
                   LM.Overall_CrHr AS overall_crhr,
                   LM.Overall_CrHr_Research AS overall_research_crhr,
                   LM.overallObtainedMarks AS overall_obt_marks,
                   LM.overallMaximumMarks AS overall_max_marks,
                   LG.MonthYear AS log_month_year,
                   LG.SerialNo AS log_serial_no,
                   LG.inserteddate AS log_inserted_date
            FROM SMS_Student_Mst S
            LEFT JOIN SMS_College_Mst C ON S.fk_collegeid = C.pk_collegeid
            LEFT JOIN SMS_Degree_Mst D ON S.fk_degreeid = D.pk_degreeid
            LEFT JOIN SMS_BranchMst B ON S.fk_branchid = B.Pk_BranchId
            OUTER APPLY (
                SELECT TOP 1 fk_desciplineidMajor, fk_desciplineidMinor
                FROM SMS_stuDiscipline_dtl
                WHERE fk_sturegid = S.pk_sid
                ORDER BY pk_stuDesciplineDtlID DESC
            ) DISC
            LEFT JOIN SMS_BranchMst BMJ ON DISC.fk_desciplineidMajor = BMJ.Pk_BranchId
            LEFT JOIN SMS_BranchMst BMN ON DISC.fk_desciplineidMinor = BMN.Pk_BranchId
            OUTER APPLY (
                SELECT TOP 1 LTRIM(RTRIM(Remarks)) AS thesis_title
                FROM SMS_ResearchPaperSub_dtl
                WHERE fk_sid = S.pk_sid
                  AND ISNULL(issubmitted, 0) = 1
                  AND Remarks IS NOT NULL
                  AND LTRIM(RTRIM(Remarks)) <> ''
                ORDER BY CASE WHEN fk_Coursetypeid = 1 THEN 1 WHEN fk_Coursetypeid = 2 THEN 2 ELSE 3 END,
                         pk_Resdtl_id DESC
            ) TH
            OUTER APPLY (
                SELECT TOP 1
                       MC.OGPA, MC.Overall_CreditPoint, MC.Overall_CrHr, MC.Overall_CrHr_Research,
                       MC.overallObtainedMarks, MC.overallMaximumMarks
                FROM SMS_StuExamMarks_Cld MC
                INNER JOIN SMS_StuCourseAllocation CA ON MC.fk_stucourseallocid = CA.Pk_stucourseallocid
                INNER JOIN SMS_DegreeCycle_Mst DC ON CA.fk_degreecycleid = DC.pk_degreecycleid
                LEFT JOIN SMS_Semester_Mst SM ON DC.fk_semesterid = SM.pk_semesterid
                LEFT JOIN SMS_AcademicSession_Mst SES ON CA.fk_dgacasessionid = SES.pk_sessionid
                WHERE CA.fk_sturegid = S.pk_sid
                  AND (ISNULL(MC.OGPA, 0) > 0 OR ISNULL(MC.overallObtainedMarks, 0) > 0)
                ORDER BY ISNULL(SES.sessionorder, 0) DESC, ISNULL(SM.semesterorder, 0) DESC, MC.ID DESC
            ) LM
            OUTER APPLY (
                SELECT TOP 1 M.MonthYear, LD.SerialNo, M.inserteddate
                FROM {log_dtl} LD
                INNER JOIN {log_mst} M ON LD.fk_degreeprintid = M.pk_id
                WHERE LD.fk_sturegid = S.pk_sid AND M.DC_PDC = ?
                ORDER BY M.inserteddate DESC, LD.pk_did DESC
            ) LG
            WHERE {' AND '.join(where)}
            ORDER BY S.enrollmentno
        """, [dc_pdc_code] + params)

        if not rows:
            flash('No student records with processed exam results found for the selected criteria.', 'warning')
        elif filters['report_type'] == 'PROVISIONAL DEGREE CERTIFICATE':
            buf = generate_provisional_degree_cert_pdf(
                rows,
                level=level,
                month_year=filters['month_year'],
                start_serial=filters['serial_no'],
                include_header=include_header,
            )
            return send_file(
                buf,
                mimetype='application/pdf',
                as_attachment=False,
                download_name=safe_filename(f'Provisional_Degree_Certificate_{level}.pdf'),
            )
        elif filters['report_type'] == 'CHARACTER CERTIFICATE':
            buf = generate_character_cert_pdf(rows, level=level, include_header=include_header)
            return send_file(
                buf,
                mimetype='application/pdf',
                as_attachment=False,
                download_name=safe_filename(f'Character_Certificate_{level}.pdf'),
            )
        elif filters['report_type'] == 'MIGRATION CERTIFICATE':
            buf = generate_migration_cert_pdf(
                rows,
                level=level,
                month_year=filters['month_year'],
                start_serial=filters['serial_no'],
                include_header=include_header,
            )
            return send_file(
                buf,
                mimetype='application/pdf',
                as_attachment=False,
                download_name=safe_filename(f'Migration_Certificate_{level}.pdf'),
            )
        elif filters['report_type'] == 'TRANSCRIPT CERTIFICATE':
            for stu in rows:
                stu['courses'] = _fetch_transcript_courses(stu['pk_sid'])
            buf = generate_transcript_pdf(
                rows,
                level=level,
                start_serial=filters['serial_no'],
            )
            return send_file(
                buf,
                mimetype='application/pdf',
                as_attachment=False,
                download_name=safe_filename(f'Transcript_Certificate_{level}.pdf'),
            )
        else:
            exp_rows = [
                [str(i), filters['serial_no'] or r.get('log_serial_no') or str(i), r['enrollmentno'] or '', r['fullname'] or '',
                 r['fname'] or '', r['degree_desc'] or r['degreename'] or '', r['collegename'] or '',
                 f"{float(r['ogpa'] or 0):.2f}", filters['month_year'] or r.get('log_month_year') or '']
                for i, r in enumerate(rows, 1)
            ]
            return _export_report(
                'PDF',
                f"{filters['report_type']} ({level})",
                f"Month & Year: {filters['month_year'] or '-'} | Serial No.: {filters['serial_no'] or '-'}",
                ["S.No.", "Sr.No.", "Enrollment No.", "Student Name", "Father's Name", "Degree", "College", "OGPA", "Month/Year"],
                exp_rows,
                f"Degree_Certificate_{level}",
            )

    return render_template(
        'examination/exam_post_reports.html',
        report_mode=f'degree_certificates_{level.lower()}',
        heading=heading,
        cert_types=cert_types,
        filters=filters,
        colleges=_get_colleges(),
        sessions=InfrastructureModel.get_sessions(),
        degrees=_get_degrees_for_college(filters['college_id'], level),
        semesters=_get_semesters(),
        years=_get_years(),
        rows=rows,
    )


@examination_bp.route('/degree_certificates_ug', methods=['GET', 'POST'])
@permission_required('Print Degree Certificates for UG')
def degree_certificates_ug():
    return _degree_certificate_handler('UG')


@examination_bp.route('/degree_certificates_pg', methods=['GET', 'POST'])
@permission_required('Print Degree Certificates for PG')
def degree_certificates_pg():
    return _degree_certificate_handler('PG')


@examination_bp.route('/weightage_consolidate_report', methods=['GET', 'POST'])
@permission_required('Weightage Consolidate Report')
def weightage_consolidate_report():
    filters = {
        'session_id': safe_str(request.values.get('session_id'), 15),
        'degree_id': safe_str(request.values.get('degree_id'), 15),
        'sem_type': safe_str(request.values.get('sem_type'), 5),
        'report_format': safe_str(request.values.get('report_format'), 15) or 'PDF',
    }
    action = (request.values.get('action') or '').strip().upper()
    rows = []
    if action in ('VIEW', 'PDF', 'EXCEL') and filters['session_id'] and filters['degree_id']:
        sem_sql = _sem_parity_clause(filters['sem_type'], col='WC.fk_semesterid')
        rows = DB.fetch_all(f"""
            SELECT TOP 500
                   EM.exam, CM.coursecode, CM.coursename, SEM.semester_roman,
                   ISNULL(WC.maxmarks_th, 0) AS max_th, ISNULL(WC.minmarks_th, 0) AS min_th,
                   ISNULL(WC.maxmarks_pr, 0) AS max_pr, ISNULL(WC.minmarks_pr, 0) AS min_pr
            FROM SMS_DgExamWei_WithCourse WC
            INNER JOIN SMS_DgExamWeightage W ON WC.fk_dgexamweid = W.pk_dgexamweid
            INNER JOIN SMS_DgExam_Mst DM ON WC.fk_dgexammapid = DM.pk_dgexammapid
            INNER JOIN SMS_Exam_Mst EM ON DM.fk_examid = EM.pk_examid
            INNER JOIN SMS_Course_Mst CM ON WC.fk_courseid = CM.pk_courseid
            LEFT JOIN SMS_Semester_Mst SEM ON WC.fk_semesterid = SEM.pk_semesterid
            WHERE DM.fk_degreeid = ? AND W.fk_sessionid_from = ? AND {sem_sql}
            ORDER BY SEM.semesterorder, CM.coursecode, EM.examorder
        """, [filters['degree_id'], filters['session_id']])
        if action in ('PDF', 'EXCEL'):
            exp_rows = [
                [str(i), r['semester_roman'] or '', r['coursecode'] or '', r['coursename'] or '',
                 r['exam'] or '', str(r['max_th']), str(r['min_th']), str(r['max_pr']), str(r['min_pr'])]
                for i, r in enumerate(rows, 1)
            ]
            return _export_report(
                action,
                "WEIGHTAGE CONSOLIDATE REPORT",
                f"Total Course Weightage Entries: {len(exp_rows)}",
                ["S.No.", "Sem", "Course Code", "Course Name", "Exam", "Max Th", "Min Th", "Max Pr", "Min Pr"],
                exp_rows,
                "Weightage_Consolidate",
            )

    return render_template(
        'examination/exam_post_reports.html',
        report_mode='weightage_consolidate_report',
        heading='Weightage Consolidate Report',
        filters=filters,
        sessions=InfrastructureModel.get_sessions(),
        degrees=_get_degrees_for_college(),
        rows=rows,
    )


@examination_bp.route('/topper_list', methods=['GET', 'POST'])
@permission_required('College/Subject Wise Topper List')
def topper_list():
    filters = {
        'college_id': safe_str(request.values.get('college_id'), 15),
        'session_id': safe_str(request.values.get('session_id'), 15),
        'degree_id': safe_str(request.values.get('degree_id'), 15),
        'semester_id': safe_str(request.values.get('semester_id'), 15),
        'course_id': safe_str(request.values.get('course_id'), 15),
    }
    action = (request.values.get('action') or '').strip().upper()
    rows = []
    if action in ('GET_STUDENTS', 'PDF', 'EXCEL') and filters['college_id'] and filters['session_id'] and filters['degree_id']:
        where = ["S.fk_collegeid = ?", "A.fk_dgacasessionid = ?", "DC.fk_degreeid = ?"]
        params = [filters['college_id'], filters['session_id'], filters['degree_id']]
        if filters['semester_id']:
            where.append("DC.fk_semesterid = ?"); params.append(filters['semester_id'])
        if filters['course_id']:
            where.append("A.fk_courseid = ?"); params.append(filters['course_id'])
        rows = DB.fetch_all(f"""
            SELECT TOP 100
                   S.enrollmentno, S.fullname, S.fname,
                   MAX(C.OGPA) AS ogpa, MAX(C.gpa) AS sgpa,
                   SUM(ISNULL(C.totthpr, 0)) AS total_marks
            FROM SMS_StuExamMarks_Cld C
            INNER JOIN SMS_StuCourseAllocation A ON C.fk_stucourseallocid = A.Pk_stucourseallocid
            INNER JOIN SMS_Student_Mst S ON A.fk_sturegid = S.pk_sid
            INNER JOIN SMS_DegreeCycle_Mst DC ON A.fk_degreecycleid = DC.pk_degreecycleid
            WHERE {' AND '.join(where)} AND ISNULL(C.ispassed, 0) = 1
            GROUP BY S.pk_sid, S.enrollmentno, S.fullname, S.fname
            ORDER BY MAX(C.OGPA) DESC, SUM(ISNULL(C.totthpr, 0)) DESC
        """, params)
        if action in ('PDF', 'EXCEL'):
            exp_rows = [
                [str(i), r['enrollmentno'] or '', r['fullname'] or '', r['fname'] or '',
                 f"{float(r['sgpa'] or 0):.3f}", f"{float(r['ogpa'] or 0):.3f}", str(r['total_marks'])]
                for i, r in enumerate(rows, 1)
            ]
            return _export_report(
                action,
                "COLLEGE / SUBJECT WISE TOPPER LIST",
                f"Top {len(exp_rows)} Students by OGPA",
                ["Rank", "Enrollment No.", "Student Name", "Father's Name", "SGPA", "OGPA", "Total Marks"],
                exp_rows,
                "Topper_List",
            )

    return render_template(
        'examination/exam_post_reports.html',
        report_mode='topper_list',
        heading='College/Subject Wise Topper List',
        filters=filters,
        colleges=_get_colleges(),
        sessions=InfrastructureModel.get_sessions(),
        degrees=_get_degrees_for_college(filters['college_id']),
        semesters=_get_semesters(),
        courses=_get_courses(filters['degree_id'], filters['session_id'], filters['semester_id']),
        rows=rows,
    )


@examination_bp.route('/student_certificate_report', methods=['GET', 'POST'])
@permission_required('Student Certificate Report')
def student_certificate_report():
    filters = {
        'enrollment_no': safe_str(request.values.get('enrollment_no'), 30),
        'serial_no': safe_str(request.values.get('serial_no'), 30),
        'report_type': safe_str(request.values.get('report_type'), 30) or 'Transcript',
        'report_format': safe_str(request.values.get('report_format'), 15) or 'PDF',
    }
    action = (request.values.get('action') or '').strip().upper()
    student, rows = None, []
    if filters['enrollment_no']:
        student = DB.fetch_one("""
            SELECT TOP 1 S.pk_sid, S.enrollmentno, S.fullname, S.fname, S.mname, S.gender,
                   S.dgcompleteddate, S.photoimage,
                   C.collegename, D.degreename, D.fk_degreetypeid,
                   ISNULL(NULLIF(LTRIM(RTRIM(D.degree_desc)), ''), D.degreename) AS degree_desc,
                   LTRIM(RTRIM(ISNULL(B.Branchname, ''))) AS Branchname,
                   LTRIM(RTRIM(ISNULL(B.Branchname, ''))) AS department_name,
                   LTRIM(RTRIM(ISNULL(BMJ.Branchname, ISNULL(B.Branchname, '')))) AS major_field,
                   LTRIM(RTRIM(ISNULL(BMN.Branchname, ''))) AS minor_field,
                   TH.thesis_title,
                   LM.OGPA AS ogpa,
                   LM.Overall_CreditPoint AS overall_cp,
                   LM.Overall_CrHr AS overall_crhr,
                   LM.Overall_CrHr_Research AS overall_research_crhr,
                   LG.SerialNo AS log_serial_no
            FROM SMS_Student_Mst S
            LEFT JOIN SMS_College_Mst C ON S.fk_collegeid = C.pk_collegeid
            LEFT JOIN SMS_Degree_Mst D ON S.fk_degreeid = D.pk_degreeid
            LEFT JOIN SMS_BranchMst B ON S.fk_branchid = B.Pk_BranchId
            OUTER APPLY (
                SELECT TOP 1 fk_desciplineidMajor, fk_desciplineidMinor
                FROM SMS_stuDiscipline_dtl
                WHERE fk_sturegid = S.pk_sid
                ORDER BY pk_stuDesciplineDtlID DESC
            ) DISC
            LEFT JOIN SMS_BranchMst BMJ ON DISC.fk_desciplineidMajor = BMJ.Pk_BranchId
            LEFT JOIN SMS_BranchMst BMN ON DISC.fk_desciplineidMinor = BMN.Pk_BranchId
            OUTER APPLY (
                SELECT TOP 1 LTRIM(RTRIM(Remarks)) AS thesis_title
                FROM SMS_ResearchPaperSub_dtl
                WHERE fk_sid = S.pk_sid
                  AND ISNULL(issubmitted, 0) = 1
                  AND Remarks IS NOT NULL
                  AND LTRIM(RTRIM(Remarks)) <> ''
                ORDER BY CASE WHEN fk_Coursetypeid = 1 THEN 1 WHEN fk_Coursetypeid = 2 THEN 2 ELSE 3 END,
                         pk_Resdtl_id DESC
            ) TH
            OUTER APPLY (
                SELECT TOP 1 MC.OGPA, MC.Overall_CreditPoint, MC.Overall_CrHr, MC.Overall_CrHr_Research
                FROM SMS_StuExamMarks_Cld MC
                INNER JOIN SMS_StuCourseAllocation CA ON MC.fk_stucourseallocid = CA.Pk_stucourseallocid
                INNER JOIN SMS_DegreeCycle_Mst DC ON CA.fk_degreecycleid = DC.pk_degreecycleid
                LEFT JOIN SMS_Semester_Mst SM ON DC.fk_semesterid = SM.pk_semesterid
                LEFT JOIN SMS_AcademicSession_Mst SES ON CA.fk_dgacasessionid = SES.pk_sessionid
                WHERE CA.fk_sturegid = S.pk_sid AND ISNULL(MC.OGPA, 0) > 0
                ORDER BY ISNULL(SES.sessionorder, 0) DESC, ISNULL(SM.semesterorder, 0) DESC, MC.ID DESC
            ) LM
            OUTER APPLY (
                SELECT TOP 1 LD.SerialNo
                FROM PGDegreePrintLog_DTL LD
                INNER JOIN PGDegreePrintLog_MST M ON LD.fk_degreeprintid = M.pk_id
                WHERE LD.fk_sturegid = S.pk_sid AND M.DC_PDC = 'TC'
                ORDER BY M.inserteddate DESC, LD.pk_did DESC
            ) LG
            WHERE S.enrollmentno = ? OR S.AdmissionNo = ?
        """, [filters['enrollment_no'], filters['enrollment_no']])
        if student:
            courses = _fetch_transcript_courses(student['pk_sid'])
            if action == 'PDF' and filters['report_type'] == 'Transcript' and filters['report_format'] == 'PDF':
                stu_payload = dict(student)
                stu_payload['courses'] = courses
                lvl = 'PG' if student.get('fk_degreetypeid') in (1, 2, 4) else 'UG'
                buf = generate_transcript_pdf(
                    [stu_payload],
                    level=lvl,
                    start_serial=filters['serial_no'],
                )
                return send_file(
                    buf,
                    mimetype='application/pdf',
                    as_attachment=False,
                    download_name=safe_filename(f"Transcript_{student['enrollmentno']}.pdf"),
                )
            rows = [
                {
                    'Session': c['sessionname'],
                    'Semester': c['semester_roman'],
                    'Course Code': c['coursecode'],
                    'Course Name': c['coursename'],
                    'Credit Hours': f"{c['crhrth']}+{c['crhrpr']}",
                    'Grade': c['marksgrade'] or (_fmt_fixed1(c['gp']) if c['CP'] is not None else 'S'),
                    'Credit Points': '-' if (c['marksgrade'] or c['CP'] is None) else _fmt_fixed1(c['CP']),
                }
                for c in courses
            ]
            if action == 'PDF' or (action == 'VIEW' and filters['report_format'] == 'EXCEL'):
                exp_rows = [
                    [str(i), r['Session'], r['Semester'], r['Course Code'], r['Course Name'],
                     r['Credit Hours'], r['Grade'], r['Credit Points']]
                    for i, r in enumerate(rows, 1)
                ]
                return _export_report(
                    'EXCEL' if filters['report_format'] == 'EXCEL' else 'PDF',
                    f"STUDENT CERTIFICATE — {filters['report_type'].upper()}",
                    f"Sr.No: {filters['serial_no'] or '-'} | {student['enrollmentno']} — {student['fullname']} | {student['degreename'] or ''}",
                    ["S.No.", "Session", "Sem", "Course Code", "Course Title", "Cr.Hr.", "Grade", "Credit Points"],
                    exp_rows,
                    f"Student_Cert_{student['enrollmentno']}",
                )
        else:
            flash(f'No student found with Enrollment No. "{filters["enrollment_no"]}".', 'warning')

    return render_template(
        'examination/exam_post_reports.html',
        report_mode='student_certificate_report',
        heading='Student Certificate Report',
        filters=filters,
        student=student,
        rows=rows,
    )


@examination_bp.route('/revised_rechecking_report', methods=['GET', 'POST'])
@permission_required('Revised & ReChecking Old_New Marks Report')
def revised_rechecking_report():
    filters = {
        'college_id': safe_str(request.values.get('college_id'), 15),
        'session_id': safe_str(request.values.get('session_id'), 15),
        'degree_id': safe_str(request.values.get('degree_id'), 15),
        'sem_type': safe_str(request.values.get('sem_type'), 5),
        'mode_type': safe_str(request.values.get('mode_type'), 20) or 'Revised',
    }
    action = (request.values.get('action') or '').strip().upper()
    rows = []
    if action in ('VIEW', 'PDF', 'EXCEL') and filters['session_id']:
        src_tbl = 'sms_stuexammarks_dtl_reval' if filters['mode_type'] == 'ReChecking' else 'sms_stuexammarks_dtl_revised'
        where = ["A.fk_dgacasessionid = ?", _sem_parity_clause(filters['sem_type'])]
        params = [filters['session_id']]
        if filters['college_id']:
            where.append("S.fk_collegeid = ?"); params.append(filters['college_id'])
        if filters['degree_id']:
            where.append("DC.fk_degreeid = ?"); params.append(filters['degree_id'])
        rows = DB.fetch_all(f"""
            SELECT TOP 500
                   S.enrollmentno, S.fullname, DG.degreename, SEM.semester_roman,
                   CM.coursecode, EM.exam,
                   OLD.marks_obt AS old_marks, NEWM.marks_obt AS new_marks, NEWM.maxmarks
            FROM {src_tbl} NEWM
            INNER JOIN SMS_StuCourseAllocation A ON NEWM.fk_stucourseallocid = A.Pk_stucourseallocid
            INNER JOIN SMS_Student_Mst S ON A.fk_sturegid = S.pk_sid
            INNER JOIN SMS_DegreeCycle_Mst DC ON A.fk_degreecycleid = DC.pk_degreecycleid
            INNER JOIN SMS_Degree_Mst DG ON DC.fk_degreeid = DG.pk_degreeid
            INNER JOIN SMS_Semester_Mst SEM ON DC.fk_semesterid = SEM.pk_semesterid
            INNER JOIN SMS_Course_Mst CM ON A.fk_courseid = CM.pk_courseid
            LEFT JOIN SMS_DgExam_Mst DM ON NEWM.fk_dgexammapid = DM.pk_dgexammapid
            LEFT JOIN SMS_Exam_Mst EM ON DM.fk_examid = EM.pk_examid
            LEFT JOIN SMS_StuExamMarks_Dtl OLD
                   ON OLD.fk_stucourseallocid = NEWM.fk_stucourseallocid
                  AND OLD.fk_dgexammapid = NEWM.fk_dgexammapid
            WHERE {' AND '.join(where)}
            ORDER BY S.enrollmentno, CM.coursecode
        """, params)
        if action in ('PDF', 'EXCEL'):
            exp_rows = [
                [str(i), r['enrollmentno'] or '', r['fullname'] or '', r['degreename'] or '',
                 r['semester_roman'] or '', r['coursecode'] or '', r['exam'] or '',
                 str(r['old_marks'] if r['old_marks'] is not None else '-'),
                 str(r['new_marks'] if r['new_marks'] is not None else '-'), str(r['maxmarks'] or '')]
                for i, r in enumerate(rows, 1)
            ]
            return _export_report(
                action,
                f"{filters['mode_type'].upper()} OLD & NEW MARKS REPORT",
                f"Total Records: {len(exp_rows)}",
                ["S.No.", "Enrollment", "Student", "Degree", "Sem", "Course", "Exam", "Old Marks", "New Marks", "Max"],
                exp_rows,
                f"Old_New_Marks_{filters['mode_type']}",
            )

    return render_template(
        'examination/exam_post_reports.html',
        report_mode='revised_rechecking_report',
        heading='Revised & ReChecking old and New Marks',
        filters=filters,
        colleges=_get_colleges(),
        sessions=InfrastructureModel.get_sessions(),
        degrees=_get_degrees_for_college(filters['college_id']),
        rows=rows,
    )


@examination_bp.route('/umc_report', methods=['GET', 'POST'])
@permission_required('UMC Report')
def umc_report():
    filters = {
        'college_id': safe_str(request.values.get('college_id'), 15),
        'session_id': safe_str(request.values.get('session_id'), 15),
        'degree_id': safe_str(request.values.get('degree_id'), 15),
        'sem_type': safe_str(request.values.get('sem_type'), 5),
    }
    action = (request.values.get('action') or '').strip().upper()
    rows = []
    if action in ('VIEW', 'PDF', 'EXCEL') and filters['session_id']:
        where = [
            "A.fk_dgacasessionid = ?",
            _sem_parity_clause(filters['sem_type']),
            "(UPPER(ISNULL(MD.absentt, '')) LIKE '%UMC%' OR UPPER(ISNULL(MD.Remarks, '')) LIKE '%UMC%' OR UPPER(ISNULL(A.ExaminationRemarks, '')) LIKE '%UMC%')",
        ]
        params = [filters['session_id']]
        if filters['college_id']:
            where.append("S.fk_collegeid = ?"); params.append(filters['college_id'])
        if filters['degree_id']:
            where.append("DC.fk_degreeid = ?"); params.append(filters['degree_id'])
        rows = DB.fetch_all(f"""
            SELECT TOP 500
                   S.enrollmentno, S.fullname, DG.degreename, SEM.semester_roman,
                   CM.coursecode, CM.coursename,
                   ISNULL(MD.absentt, '') AS status_code,
                   ISNULL(MD.Remarks, ISNULL(A.ExaminationRemarks, '')) AS remarks
            FROM SMS_StuCourseAllocation A
            INNER JOIN SMS_Student_Mst S ON A.fk_sturegid = S.pk_sid
            INNER JOIN SMS_DegreeCycle_Mst DC ON A.fk_degreecycleid = DC.pk_degreecycleid
            INNER JOIN SMS_Degree_Mst DG ON DC.fk_degreeid = DG.pk_degreeid
            INNER JOIN SMS_Semester_Mst SEM ON DC.fk_semesterid = SEM.pk_semesterid
            INNER JOIN SMS_Course_Mst CM ON A.fk_courseid = CM.pk_courseid
            LEFT JOIN SMS_StuExamMarks_Dtl MD ON MD.fk_stucourseallocid = A.Pk_stucourseallocid
            WHERE {' AND '.join(where)}
            ORDER BY S.enrollmentno, CM.coursecode
        """, params)
        if action in ('PDF', 'EXCEL'):
            exp_rows = [
                [str(i), r['enrollmentno'] or '', r['fullname'] or '', r['degreename'] or '',
                 r['semester_roman'] or '', r['coursecode'] or '', r['status_code'] or 'UMC', r['remarks'] or '']
                for i, r in enumerate(rows, 1)
            ]
            return _export_report(
                action,
                "UNFAIR MEANS CASE (UMC) REPORT",
                f"Total UMC Cases: {len(exp_rows)}",
                ["S.No.", "Enrollment No.", "Student Name", "Degree", "Sem", "Course", "Code", "Remarks"],
                exp_rows,
                "UMC_Report",
            )

    return render_template(
        'examination/exam_post_reports.html',
        report_mode='umc_report',
        heading='UMC Report',
        filters=filters,
        colleges=_get_colleges(),
        sessions=InfrastructureModel.get_sessions(),
        degrees=_get_degrees_for_college(filters['college_id']),
        rows=rows,
    )
