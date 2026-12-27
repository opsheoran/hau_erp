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
    from app.models.academics import AcademicsModel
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
            return AcademicsModel.filter_branches_for_current_user(rows)
    rows = DB.fetch_all("SELECT Pk_BranchId AS id, Branchname AS name FROM SMS_BranchMst ORDER BY Branchname")
    return AcademicsModel.filter_branches_for_current_user(rows)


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
    from app.blueprints.budget_reports_pdf import build_styled_excel_bytes
    raw_bytes = build_styled_excel_bytes(
        headers=[safe_excel_cell(h) for h in headers],
        rows=[[v if isinstance(v, (int, float)) else safe_excel_cell(v) for v in r] for r in rows],
        title=str(title or 'EXAMINATION REPORT').upper(),
        subtitle=subtitle or 'Examination & Results Module',
        sheet_name='Report',
    )
    out = io.BytesIO(raw_bytes)
    out.seek(0)
    fname = safe_filename(f"{filename_prefix}_{datetime.now().strftime('%Y%m%d')}", ext='.xlsx')
    return send_file(
        out,
        as_attachment=True,
        download_name=fname,
        mimetype='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',
    )


def _export_word(title, subtitle, headers, rows, filename_prefix):
    from html import escape
    ths = ''.join(f'<th style="background:#dce8f5;color:#1b3a5c;border:1px solid #888;padding:4px 6px;">{escape(str(h))}</th>' for h in headers)
    trs = []
    for r in rows:
        tds = ''.join(f'<td style="border:1px solid #bbb;padding:3px 6px;">{escape(str(v if v is not None else ""))}</td>' for v in r)
        trs.append(f'<tr>{tds}</tr>')
    html_doc = (
        '<html><head><meta charset="utf-8"><style>'
        'body{font-family:Verdana,Arial,sans-serif;font-size:10pt;}'
        'table{border-collapse:collapse;width:100%;font-size:9pt;}'
        '</style></head><body>'
        f'<h3 style="text-align:center;margin:2px 0;">CHAUDHARY CHARAN SINGH HARYANA AGRICULTURAL UNIVERSITY, HISAR</h3>'
        f'<h4 style="text-align:center;margin:2px 0;">{escape(str(title))}</h4>'
        f'<p style="text-align:center;margin:4px 0 10px 0;font-size:9pt;">{escape(str(subtitle))}</p>'
        f'<table><thead><tr>{ths}</tr></thead><tbody>{"".join(trs)}</tbody></table>'
        '</body></html>'
    )
    out = io.BytesIO(html_doc.encode('utf-8'))
    out.seek(0)
    fname = safe_filename(f"{filename_prefix}_{datetime.now().strftime('%Y%m%d')}", ext='.doc')
    return send_file(out, as_attachment=True, download_name=fname, mimetype='application/msword')


def _export_report(fmt, title, subtitle, headers, rows, filename_prefix, landscape_mode=True, col_ratios=None):
    fmt_clean = (fmt or 'PDF').strip().upper()
    if fmt_clean == 'EXCEL':
        return _export_excel(title, subtitle, headers, rows, filename_prefix)
    if fmt_clean == 'WORD':
        return _export_word(title, subtitle, headers, rows, filename_prefix)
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
    from app.blueprints.examination.student_marks_entry_coe import _get_coe_colleges
    from app.blueprints.examination.student_marks_entry_supplementary import _get_ug_only_degrees
    import math

    loc_id = session.get('selected_loc', '')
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
    fail_students, fail_upto3, grace_preview = [], [], []
    step_level = 0  # 1=Get Student, 2=Refine, 3=Apply Grace

    if request.method == 'POST' and action == 'UPDATE_GRACE':
        ids = request.form.getlist('grace_alloc_id[]')
        updated = 0
        is_reval = (not is_supply) and (filters['exam_mode'] == 'REVAL')
        for aid in ids:
            aid_i = safe_int(aid, 0, 1)
            if not aid_i:
                continue
            g_eth = safe_int(request.form.get(f'grace_eth_{aid_i}'), 0, 0, 5)
            g_ipr = safe_int(request.form.get(f'grace_ipr_{aid_i}'), 0, 0, 5)
            if g_eth > 0 or g_ipr > 0:
                if is_reval:
                    DB.execute("""
                        UPDATE SMS_StuExamMarks_Cld
                        SET grace_marks_eth = ?, grace_marks_ipr = ?,
                            isgrace = 1, IsRe_Eval_Grace = 1,
                            ispassed = 1, ThPassFail = 'P', PrPassFail = 'P'
                        WHERE fk_stucourseallocid = ?
                    """, [g_eth, g_ipr, aid_i])
                else:
                    DB.execute("""
                        UPDATE SMS_StuExamMarks_Cld
                        SET grace_marks_eth = ?, grace_marks_ipr = ?,
                            isgrace = 1,
                            ispassed = 1, ThPassFail = 'P', PrPassFail = 'P'
                        WHERE fk_stucourseallocid = ?
                    """, [g_eth, g_ipr, aid_i])
                updated += 1
        flash(f"Grace marks updated for {updated} course record(s).", "success" if updated else "warning")
        action = 'GET'

    if action in ('GET', 'REFINE', 'APPLY_GRACE', 'PRINT_FAIL', 'PRINT_UPTO3', 'PRINT') and all([
        filters['college_id'], filters['session_id'], filters['degree_id'], filters['semester_id']
    ]):
        supply_cond = "AND ISNULL(C.IsSupplySummerMarksProcess, 0) = 1" if is_supply else "AND ISNULL(C.IsSupplySummerMarksProcess, 0) = 0"
        if not is_supply and filters['exam_mode'] == 'REVAL':
            grace_check_col = "ISNULL(C.IsRe_Eval_Grace, 0) = 1"
        else:
            grace_check_col = "ISNULL(C.isgrace, 0) = 1"

        already_graced = DB.fetch_scalar(f"""
            SELECT COUNT(*)
            FROM SMS_StuExamMarks_Cld C
            INNER JOIN SMS_StuCourseAllocation A ON C.fk_stucourseallocid = A.Pk_stucourseallocid
            INNER JOIN SMS_Student_Mst S ON A.fk_sturegid = S.pk_sid
            INNER JOIN SMS_DegreeCycle_Mst DC ON A.fk_degreecycleid = DC.pk_degreecycleid
            INNER JOIN SMS_Course_Mst CM ON A.fk_courseid = CM.pk_courseid
            WHERE S.fk_collegeid = ? AND A.fk_dgacasessionid = ?
              AND DC.fk_degreeid = ? AND DC.fk_semesterid = ?
              AND ISNULL(CM.isNC, 0) = 0 AND ISNULL(C.eth_max, 0) > 0
              AND {grace_check_col}
              {supply_cond}
        """, [filters['college_id'], filters['session_id'], filters['degree_id'], filters['semester_id']]) or 0

        if already_graced > 0 and action == 'GET':
            flash("Grace Is Already Allocated", "warning")
        else:
            # Fetch all exam-course rows for this cohort to build Courses Registered & Fail Courses
            cohort_rows = DB.fetch_all(f"""
                SELECT S.pk_sid,
                       LTRIM(RTRIM(ISNULL(S.enrollmentno, ''))) AS enrollmentno,
                       LTRIM(RTRIM(ISNULL(S.fullname, ''))) AS fullname,
                       ISNULL(RN.originalRollNo, '') AS roll_no,
                       CM.coursecode, CM.coursename,
                       C.fk_stucourseallocid AS alloc_id,
                       ISNULL(C.crhrth, 0) AS crhrth,
                       ISNULL(C.crhrpr, 0) AS crhrpr,
                       ISNULL(C.ith, 0) AS ith, ISNULL(C.ith_max, 0) AS ith_max,
                       ISNULL(C.eth, 0) AS eth, ISNULL(C.eth_max, 0) AS eth_max, ISNULL(C.eth_min, 0) AS eth_min,
                       ISNULL(C.ipr, 0) AS ipr, ISNULL(C.ipr_max, 0) AS ipr_max, ISNULL(C.ipr_min, 0) AS ipr_min,
                       ISNULL(C.epr, 0) AS epr, ISNULL(C.epr_max, 0) AS epr_max,
                       ISNULL(C.ethabsent, '') AS ethabsent, ISNULL(C.iprabsent, '') AS iprabsent,
                       ISNULL(C.ispassed, 0) AS ispassed,
                       ISNULL(C.grace_marks_eth, 0) AS grace_eth,
                       ISNULL(C.grace_marks_ipr, 0) AS grace_ipr,
                       ISNULL(C.isgrace, 0) AS isgrace
                FROM SMS_StuExamMarks_Cld C
                INNER JOIN SMS_StuCourseAllocation A ON C.fk_stucourseallocid = A.Pk_stucourseallocid
                INNER JOIN SMS_Student_Mst S ON A.fk_sturegid = S.pk_sid
                INNER JOIN SMS_DegreeCycle_Mst DC ON A.fk_degreecycleid = DC.pk_degreecycleid
                INNER JOIN SMS_Course_Mst CM ON A.fk_courseid = CM.pk_courseid
                OUTER APPLY (
                    SELECT TOP 1 D.originalRollNo, D.RollNumber
                    FROM SMS_RollNumber_Dtl D
                    INNER JOIN SMS_RollNumber_Mst M ON D.fk_RollNoid = M.Pk_rollnoid
                    WHERE D.fk_sturegid = S.pk_sid
                      AND M.fk_sessionid = A.fk_dgacasessionid
                      AND M.pk_semesterid = DC.fk_semesterid
                    ORDER BY D.pk_rollnodtlid DESC
                ) RN
                WHERE S.fk_collegeid = ? AND A.fk_dgacasessionid = ?
                  AND DC.fk_degreeid = ? AND DC.fk_semesterid = ?
                  AND ISNULL(S.IsRegCancel, 0) = 0
                  AND ISNULL(CM.isNC, 0) = 0
                  AND ISNULL(C.eth_max, 0) > 0
                  {supply_cond}
                ORDER BY ISNULL(RN.RollNumber, 999999), S.enrollmentno, CM.coursecode
            """, [filters['college_id'], filters['session_id'], filters['degree_id'], filters['semester_id']])

            by_stu = {}
            stu_order = []
            for r in cohort_rows:
                sid = r['pk_sid']
                if sid not in by_stu:
                    by_stu[sid] = {
                        'pk_sid': sid,
                        'enrollmentno': r['enrollmentno'],
                        'fullname': r['fullname'],
                        'roll_no': r['roll_no'],
                        'reg_courses': 0,
                        'reg_cr': 0,
                        'fail_courses': [],
                    }
                    stu_order.append(sid)
                st = by_stu[sid]
                st['reg_courses'] += 1
                st['reg_cr'] += int(r['crhrth'] or 0) + int(r['crhrpr'] or 0)
                if not r['ispassed']:
                    st['fail_courses'].append(r)

            for sid in stu_order:
                st = by_stu[sid]
                if not st['fail_courses']:
                    continue
                st['fail_count'] = len(st['fail_courses'])
                st['courses_registered'] = f"{st['reg_cr']}({st['reg_courses']})"
                st['fail_codes'] = ', '.join(fc['coursecode'] for fc in st['fail_courses'])
                fail_students.append(st)

            if not fail_students:
                flash("No Student found!", "warning")
            else:
                step_level = 1
                if action in ('REFINE', 'APPLY_GRACE', 'PRINT_UPTO3', 'PRINT'):
                    step_level = 2
                    fail_upto3 = [st for st in fail_students if st['fail_count'] <= 3]

                if action in ('APPLY_GRACE', 'PRINT'):
                    step_level = 3
                    for st in fail_upto3:
                        total_needed = 0
                        stu_entries = []
                        eligible = True
                        for fc in st['fail_courses']:
                            if (fc['ethabsent'] or '').strip().upper() == 'A' or (fc['iprabsent'] or '').strip().upper() == 'A':
                                eligible = False
                                break
                            ith = float(fc['ith'] or 0)
                            eth = float(fc['eth'] or 0)
                            ipr = float(fc['ipr'] or 0)
                            epr = float(fc['epr'] or 0)
                            eth_min = float(fc['eth_min'] or 0)
                            ipr_min = float(fc['ipr_min'] or 0)
                            tot_max = float(fc['ith_max'] or 0) + float(fc['eth_max'] or 0) + float(fc['ipr_max'] or 0) + float(fc['epr_max'] or 0)

                            need_eth = max(0, int(math.ceil(eth_min - eth))) if eth_min > 0 else 0
                            need_ipr = max(0, int(math.ceil(ipr_min - ipr))) if ipr_min > 0 else 0
                            # Overall 50% passing check
                            tot_after = ith + eth + need_eth + ipr + need_ipr + epr
                            overall_min = math.ceil(tot_max * 0.50) if tot_max > 0 else 0
                            if overall_min > tot_after:
                                need_eth += int(math.ceil(overall_min - tot_after))

                            total_needed += need_eth + need_ipr
                            stu_entries.append({
                                'alloc_id': fc['alloc_id'],
                                'enrollmentno': st['enrollmentno'],
                                'fullname': st['fullname'],
                                'roll_no': st['roll_no'],
                                'coursecode': fc['coursecode'],
                                'ith': int(ith) if ith == int(ith) else ith,
                                'eth': int(eth) if eth == int(eth) else eth,
                                'ipr': int(ipr) if ipr == int(ipr) else ipr,
                                'tot_obt': int(ith + eth + ipr + epr),
                                'tot_max': int(tot_max),
                                'grace_eth': need_eth,
                                'grace_ipr': need_ipr,
                                'fail_count': st['fail_count'],
                            })
                        if eligible and 0 < total_needed <= 5:
                            grace_preview.extend(stu_entries)

                if action == 'PRINT_FAIL':
                    pdf_rows = [
                        [str(i), s['enrollmentno'], s['fullname'], s['roll_no'], s['courses_registered'], s['fail_codes']]
                        for i, s in enumerate(fail_students, 1)
                    ]
                    return _export_report(
                        'PDF', f"{heading.upper()} - LIST OF FAIL STUDENTS",
                        f"Total Fail Students: {len(pdf_rows)}",
                        ["S.No.", "Admn No.", "Student Name", "Roll No.", "Courses Registered", "Courses"],
                        pdf_rows, "Grace_Fail_Students",
                    )
                elif action == 'PRINT_UPTO3':
                    pdf_rows = [
                        [str(i), s['enrollmentno'], s['fullname'], s['roll_no'], s['courses_registered'], s['fail_codes']]
                        for i, s in enumerate(fail_upto3, 1)
                    ]
                    return _export_report(
                        'PDF', f"{heading.upper()} - LIST OF FAIL STUDENTS UPTO 3",
                        f"Total Students (Upto 3 Fail): {len(pdf_rows)}",
                        ["S.No.", "Admn No.", "Student Name", "Roll No.", "Courses Registered", "Courses"],
                        pdf_rows, "Grace_Fail_Upto3",
                    )
                elif action == 'PRINT':
                    pdf_rows = [
                        [str(i), g['enrollmentno'], g['fullname'], g['roll_no'], g['coursecode'],
                         str(g['ith']), str(g['eth']), str(g['ipr']), str(g['grace_eth']), str(g['grace_ipr'])]
                        for i, g in enumerate(grace_preview, 1)
                    ]
                    return _export_report(
                        'PDF', f"{heading.upper()} - GRACE ALLOCATION LIST",
                        f"Total Eligible Records: {len(pdf_rows)}",
                        ["S.No.", "Admn No.", "Student Name", "Roll No.", "Course", "ITh", "ETh", "IPr", "Grace ETh", "Grace IPr"],
                        pdf_rows, "Grace_Marks_Preview",
                    )

    semesters = []
    if filters['degree_id']:
        semesters = DB.fetch_all("""
            SELECT DISTINCT S.pk_semesterid AS id, S.semester_roman AS name, S.semesterorder
            FROM SMS_DegreeCycle_Mst DC
            INNER JOIN SMS_Semester_Mst S ON DC.fk_semesterid = S.pk_semesterid
            WHERE DC.fk_degreeid = ?
            ORDER BY S.semesterorder
        """, [filters['degree_id']])

    return render_template(
        'examination/grace_marks.html',
        heading=heading,
        route_ep=route_ep,
        is_supply=is_supply,
        filters=filters,
        colleges=_get_coe_colleges(loc_id),
        sessions=InfrastructureModel.get_sessions(),
        degrees=_get_ug_only_degrees(filters['college_id']) if filters['college_id'] else [],
        semesters=semesters,
        fail_students=fail_students,
        fail_upto3=fail_upto3,
        grace_preview=grace_preview,
        step_level=step_level,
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
@examination_bp.route('/api/marks_entry_status_pg_students')
def api_marks_entry_status_pg_students():
    college_id = safe_str(request.args.get('college_id'), 15)
    session_id = safe_str(request.args.get('session_id'), 15)
    degree_id = safe_str(request.args.get('degree_id'), 15)
    semester_id = safe_str(request.args.get('semester_id'), 15)
    course_id = safe_str(request.args.get('course_id'), 15)
    if not all([college_id, session_id, degree_id, semester_id, course_id]):
        return jsonify([])
    rows = DB.fetch_all("""
        SELECT LTRIM(RTRIM(ISNULL(S.enrollmentno, ''))) AS enrollmentno,
               LTRIM(RTRIM(ISNULL(S.fullname, ''))) AS fullname,
               COUNT(MD.Pk_Stumarksdtlid) AS saved_cnt,
               SUM(CASE WHEN ISNULL(MD.islocked, 0) = 1 THEN 1 ELSE 0 END) AS sub_cnt,
               SUM(CASE WHEN ISNULL(MD.IsApprovedByHOD, 0) = 1 THEN 1 ELSE 0 END) AS hod_cnt,
               SUM(CASE WHEN ISNULL(MD.IsApprovedByDeanPGS, 0) = 1 THEN 1 ELSE 0 END) AS dean_cnt
        FROM SMS_StuCourseAllocation A
        INNER JOIN SMS_Student_Mst S ON A.fk_sturegid = S.pk_sid
        INNER JOIN SMS_DegreeCycle_Mst DC ON A.fk_degreecycleid = DC.pk_degreecycleid
        LEFT JOIN SMS_StuExamMarks_Dtl MD ON MD.fk_stucourseallocid = A.Pk_stucourseallocid
        WHERE S.fk_collegeid = ? AND A.fk_dgacasessionid = ?
          AND DC.fk_degreeid = ? AND DC.fk_semesterid = ? AND A.fk_courseid = ?
          AND ISNULL(S.IsRegCancel, 0) = 0 AND ISNULL(A.IsSummer, 0) = 0
        GROUP BY S.enrollmentno, S.fullname
        ORDER BY LEN(LTRIM(RTRIM(ISNULL(S.enrollmentno, '')))), LTRIM(RTRIM(ISNULL(S.enrollmentno, '')))
    """, [college_id, session_id, degree_id, semester_id, course_id])
    return jsonify([
        {
            'enrollmentno': r['enrollmentno'],
            'fullname': r['fullname'],
            'saved': 'Yes' if r['saved_cnt'] else 'No',
            'submitted': 'Yes' if r['sub_cnt'] else 'No',
            'hod': 'Yes' if r['hod_cnt'] else 'Pending',
            'deanpgs': 'Yes' if r['dean_cnt'] else 'Pending',
        }
        for r in rows
    ])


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
        grace_join = ""
        grace_where = ""
        if show_grace and filters['is_grace'] == '1':
            grace_join = "INNER JOIN SMS_StuExamMarks_Cld CLD ON CLD.fk_stucourseallocid = A.Pk_stucourseallocid"
            grace_where = "AND ISNULL(CLD.isgrace, 0) = 1"

        if mode == 'PG':
            raw = DB.fetch_all(f"""
                SELECT DG.pk_degreeid AS degree_id,
                       LTRIM(RTRIM(ISNULL(DG.degreename, ''))) AS degreename,
                       DC.fk_semesterid AS semester_id,
                       LTRIM(RTRIM(ISNULL(SEM.semester_roman, ''))) AS semester_roman,
                       SEM.semesterorder,
                       CM.pk_courseid AS course_id,
                       LTRIM(RTRIM(ISNULL(CM.coursecode, ''))) AS coursecode,
                       ISNULL(CM.crhr_theory, 0) AS cr_th,
                       ISNULL(CM.crhr_practical, 0) AS cr_pr,
                       COUNT(DISTINCT A.fk_sturegid) AS stu_cnt,
                       COUNT(DISTINCT CASE WHEN MD.Pk_Stumarksdtlid IS NOT NULL THEN A.fk_sturegid END) AS marks_save,
                       COUNT(DISTINCT CASE WHEN ISNULL(MD.islocked, 0) = 1 THEN A.fk_sturegid END) AS marks_sub,
                       COUNT(DISTINCT CASE WHEN ISNULL(MD.IsApprovedByHOD, 0) = 1 THEN A.fk_sturegid END) AS hod_app,
                       COUNT(DISTINCT CASE WHEN ISNULL(MD.IsApprovedByDeanPGS, 0) = 1 THEN A.fk_sturegid END) AS deanpgs_app
                FROM SMS_StuCourseAllocation A
                INNER JOIN SMS_Student_Mst S ON A.fk_sturegid = S.pk_sid
                INNER JOIN SMS_DegreeCycle_Mst DC ON A.fk_degreecycleid = DC.pk_degreecycleid
                INNER JOIN SMS_Degree_Mst DG ON DC.fk_degreeid = DG.pk_degreeid
                INNER JOIN SMS_Semester_Mst SEM ON DC.fk_semesterid = SEM.pk_semesterid
                INNER JOIN SMS_Course_Mst CM ON A.fk_courseid = CM.pk_courseid
                INNER JOIN SMS_AcademicSession_Mst CUR ON CUR.pk_sessionid = A.fk_dgacasessionid
                LEFT JOIN SMS_StuExamMarks_Dtl MD ON MD.fk_stucourseallocid = A.Pk_stucourseallocid
                WHERE S.fk_collegeid = ? AND A.fk_dgacasessionid = ?
                  AND {sem_sql}
                  AND ISNULL(S.IsRegCancel, 0) = 0
                  AND ISNULL(A.IsSummer, 0) = 0
                  AND DG.fk_degreetypeid IN (2, 4)
                  AND DG.degreename NOT LIKE '%MBA%'
                  AND EXISTS (
                      SELECT 1 FROM SMS_Course_Mst_Dtl CMD
                      INNER JOIN SMS_AcademicSession_Mst SF ON CMD.fk_sessionid_from = SF.pk_sessionid
                      LEFT JOIN SMS_AcademicSession_Mst ST ON CMD.fk_sessionid_upto = ST.pk_sessionid
                      WHERE CMD.fk_courseid = A.fk_courseid
                        AND CMD.fk_degreeid = DC.fk_degreeid
                        AND ISNULL(CMD.isactive, 1) = 1
                        AND SF.sessionorder <= CUR.sessionorder
                        AND (ST.pk_sessionid IS NULL OR ST.sessionorder >= CUR.sessionorder)
                  )
                GROUP BY DG.pk_degreeid, LTRIM(RTRIM(ISNULL(DG.degreename, ''))),
                         DC.fk_semesterid, LTRIM(RTRIM(ISNULL(SEM.semester_roman, ''))), SEM.semesterorder,
                         CM.pk_courseid, LTRIM(RTRIM(ISNULL(CM.coursecode, ''))),
                         ISNULL(CM.crhr_theory, 0), ISNULL(CM.crhr_practical, 0)
                ORDER BY LTRIM(RTRIM(ISNULL(DG.degreename, ''))), SEM.semesterorder, LTRIM(RTRIM(ISNULL(CM.coursecode, '')))
            """, [filters['college_id'], filters['session_id']])

            for r in raw:
                r['course_disp'] = f"{r['coursecode']}({r['cr_th']} + {r['cr_pr']})"
                if r['stu_cnt'] > 0 and r['deanpgs_app'] >= r['stu_cnt']:
                    r['status_color'] = '#A4F90E'
                elif r['marks_sub'] > r['hod_app']:
                    r['status_color'] = '#FFFF00'
                elif r['marks_sub'] < r['stu_cnt']:
                    r['status_color'] = '#74C5EA'
                else:
                    r['status_color'] = '#ffffff'
                rows.append(r)

            if action in ('PDF', 'EXCEL'):
                exp_rows = [
                    [str(i), r['course_disp'], r['degreename'], r['semester_roman'],
                     str(r['stu_cnt']), str(r['marks_save']), str(r['marks_sub']),
                     str(r['hod_app']), str(r['deanpgs_app'])]
                    for i, r in enumerate(rows, 1)
                ]
                return _export_report(
                    action, heading.upper(), f"Total Courses: {len(exp_rows)}",
                    ["S.No.", "Course Code(Credit Hours)", "Degree", "Semester", "Student Count",
                     "Marks Save", "Marks Submitted", "HOD Approval", "DeanPGS Approval"],
                    exp_rows, f"Marks_Entry_Status_{mode}",
                )

        else:
            ec_join = ""
            ec_where = ""
            having_sql = ""
            if mode == 'UG':
                mode_where = """
                    AND ISNULL(A.IsSupplementary, 0) = 0 AND ISNULL(A.IsSummer, 0) = 0
                    AND (DG.fk_degreetypeid = 3 OR DG.degreename LIKE '%MBA%')
                """
                ec_join = """
                    INNER JOIN SMS_ExamConfig_Mst EC ON A.fk_exconfigid = EC.pk_exconfigid
                    LEFT JOIN SMS_ExamConfig_Dtl ECD ON ECD.fk_exconfigid = EC.pk_exconfigid AND ECD.fk_semesterid = DC.fk_semesterid
                """
                if str(filters['sem_type']) == '1':
                    ec_where = "AND EC.fk_monthid_from >= 7 AND ISNULL(ECD.ExamType, 'R') = 'R'"
                elif str(filters['sem_type']) == '2':
                    ec_where = "AND EC.fk_monthid_from < 7 AND ISNULL(ECD.ExamType, 'R') = 'R'"
                having_sql = "HAVING COUNT(DISTINCT CASE WHEN MD.Pk_Stumarksdtlid IS NOT NULL THEN A.fk_sturegid END) > 0"
            else:
                mode_where = "AND (ISNULL(A.IsSupplementary, 0) = 1 OR ISNULL(A.IsSummer, 0) = 1)"

            raw = DB.fetch_all(f"""
                SELECT LTRIM(RTRIM(ISNULL(DG.degreename, ''))) AS degreename,
                       LTRIM(RTRIM(ISNULL(SEM.semester_roman, ''))) AS semester_roman,
                       SEM.semesterorder,
                       CM.pk_courseid,
                       LTRIM(RTRIM(ISNULL(CM.coursecode, ''))) AS coursecode,
                       ISNULL(CM.crhr_theory, 0) AS cr_th,
                       ISNULL(CM.crhr_practical, 0) AS cr_pr,
                       ISNULL(A.isbacklog, 0) AS is_back,
                       COUNT(DISTINCT A.fk_sturegid) AS stu_cnt,
                       COUNT(DISTINCT CASE WHEN EM.isinternal = 1 AND MD.Pk_Stumarksdtlid IS NOT NULL THEN A.fk_sturegid END) AS int_save,
                       COUNT(DISTINCT CASE WHEN EM.isinternal = 1 AND ISNULL(MD.islocked, 0) = 1 THEN A.fk_sturegid END) AS int_sub,
                       COUNT(DISTINCT CASE WHEN EM.isinternal = 1 AND ISNULL(MD.IsApprovedByHOD, 0) = 1 THEN A.fk_sturegid END) AS hod_app,
                       COUNT(DISTINCT CASE WHEN EM.isinternal = 1 AND ISNULL(MD.IsApprovedByCOE, 0) = 1 THEN A.fk_sturegid END) AS coe_int,
                       COUNT(DISTINCT CASE WHEN ISNULL(EM.isinternal, 0) = 0 AND MD.Pk_Stumarksdtlid IS NOT NULL THEN A.fk_sturegid END) AS ext_save,
                       COUNT(DISTINCT CASE WHEN ISNULL(EM.isinternal, 0) = 0 AND ISNULL(MD.islocked, 0) = 1 THEN A.fk_sturegid END) AS ext_sub,
                       COUNT(DISTINCT CASE WHEN ISNULL(EM.isinternal, 0) = 0 AND ISNULL(MD.IsApprovedByCOE, 0) = 1 THEN A.fk_sturegid END) AS coe_ext,
                       COUNT(DISTINCT CASE WHEN ISNULL(MD.IsApprovedByRegistrar, 0) = 1 THEN A.fk_sturegid END) AS reg_app
                FROM SMS_StuCourseAllocation A
                INNER JOIN SMS_Student_Mst S ON A.fk_sturegid = S.pk_sid
                INNER JOIN SMS_DegreeCycle_Mst DC ON A.fk_degreecycleid = DC.pk_degreecycleid
                INNER JOIN SMS_Degree_Mst DG ON DC.fk_degreeid = DG.pk_degreeid
                INNER JOIN SMS_Semester_Mst SEM ON DC.fk_semesterid = SEM.pk_semesterid
                INNER JOIN SMS_Course_Mst CM ON A.fk_courseid = CM.pk_courseid
                {ec_join}
                {grace_join}
                LEFT JOIN SMS_StuExamMarks_Dtl MD ON MD.fk_stucourseallocid = A.Pk_stucourseallocid
                LEFT JOIN SMS_DgExam_Mst DM ON MD.fk_dgexammapid = DM.pk_dgexammapid
                LEFT JOIN SMS_Exam_Mst EM ON DM.fk_examid = EM.pk_examid
                WHERE S.fk_collegeid = ? AND A.fk_dgacasessionid = ?
                  AND {sem_sql}
                  AND ISNULL(S.IsRegCancel, 0) = 0
                  {mode_where}
                  {ec_where}
                  {grace_where}
                GROUP BY LTRIM(RTRIM(ISNULL(DG.degreename, ''))),
                         LTRIM(RTRIM(ISNULL(SEM.semester_roman, ''))), SEM.semesterorder,
                         CM.pk_courseid, LTRIM(RTRIM(ISNULL(CM.coursecode, ''))),
                         ISNULL(CM.crhr_theory, 0), ISNULL(CM.crhr_practical, 0),
                         ISNULL(A.isbacklog, 0)
                {having_sql}
                ORDER BY LTRIM(RTRIM(ISNULL(DG.degreename, ''))),
                         SEM.semesterorder,
                         CASE WHEN COUNT(DISTINCT CASE WHEN ISNULL(EM.isinternal, 0) = 0 AND MD.Pk_Stumarksdtlid IS NOT NULL THEN A.fk_sturegid END) = 0
                               AND COUNT(DISTINCT CASE WHEN ISNULL(MD.IsApprovedByRegistrar, 0) = 1 THEN A.fk_sturegid END) > 0
                              THEN 0 ELSE 1 END,
                         LTRIM(RTRIM(ISNULL(CM.coursecode, '')))
            """, [filters['college_id'], filters['session_id']])

            for r in raw:
                tag = '[C]' if (mode == 'SUPPLY' or r['is_back']) else '[R]'
                r['course_disp'] = f"{r['coursecode']}({r['cr_th']} + {r['cr_pr']}){tag}"
                # Match live: internal-only / NC courses approved directly to Registrar show 0 under COE Approval Internal
                if mode == 'UG' and r['ext_save'] == 0 and r['reg_app'] > 0:
                    r['coe_int'] = 0
                all_done = (
                    r['stu_cnt'] > 0 and (
                        r['reg_app'] >= r['stu_cnt']
                        or (r['coe_int'] >= r['stu_cnt'] and (r['ext_save'] == 0 or r['coe_ext'] >= r['stu_cnt']))
                    )
                )
                if all_done:
                    r['status_color'] = '#A4F90E'
                elif r['int_sub'] > r['hod_app']:
                    r['status_color'] = '#FFFF00'
                elif r['int_sub'] < r['stu_cnt']:
                    r['status_color'] = '#74C5EA'
                else:
                    r['status_color'] = '#ffffff'
                rows.append(r)

            if action in ('PDF', 'EXCEL'):
                if mode == 'SUPPLY':
                    headers = [
                        "S.No.", "Course Code(Credit Hours)", "Degree", "Semester", "Student Count",
                        "Internal Save", "Internal Submitted", "External Save", "External Submitted",
                        "HOD Approval", "COE Approval Internal", "COE Approval External", "Registrar Approval",
                    ]
                    exp_rows = [
                        [str(i), r['course_disp'], r['degreename'], r['semester_roman'], str(r['stu_cnt']),
                         str(r['int_save']), str(r['int_sub']), str(r['ext_save']), str(r['ext_sub']),
                         str(r['hod_app']), str(r['coe_int']), str(r['coe_ext']), str(r['reg_app'])]
                        for i, r in enumerate(rows, 1)
                    ]
                else:
                    headers = [
                        "S.No.", "Course Code(Credit Hours)", "Degree", "Semester", "Student Count",
                        "Internal Save", "Internal Submitted", "HOD Approval", "COE Approval Internal",
                        "External Save", "External Submitted", "COE Approval External", "Registrar Approval",
                    ]
                    exp_rows = [
                        [str(i), r['course_disp'], r['degreename'], r['semester_roman'], str(r['stu_cnt']),
                         str(r['int_save']), str(r['int_sub']), str(r['hod_app']), str(r['coe_int']),
                         str(r['ext_save']), str(r['ext_sub']), str(r['coe_ext']), str(r['reg_app'])]
                        for i, r in enumerate(rows, 1)
                    ]
                return _export_report(
                    action, heading.upper(), f"Total Courses: {len(exp_rows)}",
                    headers, exp_rows, f"Marks_Entry_Status_{mode}",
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
def _result_type_label(code, mode):
    c = str(code or '').strip()
    if c == '1':
        return 'DMC SUMMER' if mode == 'SUMMER' else 'DMC'
    if c == '4':
        return 'RESULT NOTIFICATION'
    if c == '5':
        return 'NOTIFY STUDENT'
    if c == '6':
        return 'REVISED RESULT NOTIFICATION'
    return c


def _fetch_result_history(college_id, session_id, degree_id, semester_id, config_id, mode, branch_id=''):
    if not all([college_id, session_id, degree_id, semester_id, config_id]):
        return []
    is_ss = 1 if mode in ('SUPPLY', 'SUMMER') else 0
    where = [
        "fk_collegeid = ?",
        "fk_sessionid = ?",
        "fk_degreeid = ?",
        "fk_semesterid = ?",
        "fk_exconfigid = ?",
        "ISNULL(IsSupplySummer, 0) = ?",
    ]
    params = [college_id, session_id, degree_id, semester_id, config_id, is_ss]
    if branch_id and str(branch_id).isdigit() and int(branch_id) > 0:
        where.append("ISNULL(fk_branchid, 0) IN (0, ?)")
        params.append(int(branch_id))
    rows = DB.fetch_all(f"""
        SELECT Pk_ResultID AS id, Result_Type, Result_date, Start_SerialNo
        FROM SMS_ResultDMCNotification_Mst
        WHERE {' AND '.join(where)}
        ORDER BY Pk_ResultID
    """, params)
    out = []
    for r in rows:
        dt = r.get('Result_date')
        out.append({
            'id': r['id'],
            'result_type_code': str(r.get('Result_Type') or '').strip(),
            'result_type': _result_type_label(r.get('Result_Type'), mode),
            'result_date': dt.strftime('%d.%m.%Y') if hasattr(dt, 'strftime') else str(dt or ''),
            'start_serial': str(r.get('Start_SerialNo') or ''),
        })
    return out


@examination_bp.route('/api/get_result_report_history')
def api_get_result_report_history():
    mode = safe_str(request.args.get('mode'), 15).upper() or 'UG'
    data = _fetch_result_history(
        safe_str(request.args.get('college_id'), 15),
        safe_str(request.args.get('session_id'), 15),
        safe_str(request.args.get('degree_id'), 15),
        safe_str(request.args.get('semester_id'), 15),
        safe_str(request.args.get('config_id'), 15),
        mode,
        safe_str(request.args.get('branch_id'), 15),
    )
    return jsonify(data)


def _student_result_handler(mode):
    from app.blueprints.examination.student_marks_entry_coe import _get_coe_colleges, _get_coe_branches
    from app.blueprints.examination.student_marks_entry_supplementary import _get_ug_only_degrees
    from app.blueprints.examination.deanpgs_marks_approval import _get_deanpgs_degrees
    from app.blueprints.examination.rollno_encryption import _get_year_for_semester_id

    cfg = {
        'UG': (
            'Student Result for UG', 'examination.student_result_ug',
            [('1', 'DMC'), ('4', 'RESULT NOTIFICATION'), ('6', 'REVISED RESULT NOTIFICATION'), ('5', 'NOTIFY STUDENTS')],
            True, True, 'UG',
        ),
        'SUPPLY': (
            'Student Result For Supplementary', 'examination.student_result_supply',
            [('1', 'DMC'), ('4', 'RESULT NOTIFICATION'), ('5', 'NOTIFY STUDENTS')],
            False, True, 'UG',
        ),
        'PG': (
            'Student Result for PG', 'examination.student_result_pg',
            [('1', 'DMC'), ('4', 'RESULT NOTIFICATION'), ('5', 'NOTIFY STUDENTS')],
            True, True, 'PG',
        ),
        'SUMMER': (
            'Student Result for Summer', 'examination.student_result_summer',
            [('1', 'DMC SUMMER'), ('4', 'RESULT NOTIFICATION'), ('5', 'NOTIFY STUDENTS')],
            True, False, 'PG',
        ),
    }[mode]
    heading, route_ep, report_types, show_get_btn, show_promo_sections, deg_scope = cfg

    loc_id = session.get('selected_loc', '')
    filters = {
        'college_id': safe_str(request.values.get('college_id'), 15),
        'session_id': safe_str(request.values.get('session_id'), 15),
        'degree_id': safe_str(request.values.get('degree_id'), 15),
        'semester_id': safe_str(request.values.get('semester_id'), 15),
        'branch_id': safe_str(request.values.get('branch_id'), 15),
        'year_id': safe_str(request.values.get('year_id'), 15),
        'config_id': safe_str(request.values.get('config_id'), 15),
        'report_type': safe_str(request.values.get('report_type'), 40),
        'report_format': safe_str(request.values.get('report_format'), 15) or 'PDF',
        'result_date': safe_str(request.values.get('result_date'), 15),
        'serial_no': safe_str(request.values.get('serial_no'), 10),
        'enrollment_no': safe_str(request.values.get('enrollment_no'), 30),
    }
    if filters['semester_id'] and not filters['year_id']:
        yr = _get_year_for_semester_id(filters['semester_id'])
        if yr:
            filters['year_id'] = str(yr['id'])

    action = (request.values.get('action') or '').strip().upper()
    students, passed_students, comp_students, yearback_students = [], [], [], []

    if request.method == 'POST' and action == 'DELETE_HISTORY':
        rid = safe_int(request.form.get('delete_result_id'), 0, 1)
        if rid:
            DB.execute("DELETE FROM SMS_ResultDMCNotification_Dtl WHERE fk_ResultID = ?", [rid])
            DB.execute("DELETE FROM SMS_ResultDMCNotification_Mst WHERE Pk_ResultID = ?", [rid])
            flash("Saved result report entry deleted.", "success")
        action = ''

    if action in ('GET_STUDENTS', 'VIEW', 'VIEW_HISTORY') and all([
        filters['college_id'], filters['session_id'], filters['degree_id'], filters['semester_id']
    ]):
        where = [
            "S.fk_collegeid = ?",
            "A.fk_dgacasessionid = ?",
            "DC.fk_degreeid = ?",
            "DC.fk_semesterid = ?",
            "ISNULL(S.IsRegCancel, 0) = 0",
        ]
        params = [filters['college_id'], filters['session_id'], filters['degree_id'], filters['semester_id']]
        if filters['branch_id']:
            where.append("S.fk_branchid = ?")
            params.append(filters['branch_id'])
        if filters['enrollment_no']:
            where.append("S.enrollmentno LIKE ?")
            params.append(f"%{filters['enrollment_no']}%")
        if mode in ('SUPPLY', 'SUMMER'):
            where.append("ISNULL(C.IsSupplySummerMarksProcess, 0) = 1")
        else:
            where.append("ISNULL(C.IsSupplySummerMarksProcess, 0) = 0")

        hist_id = safe_int(request.values.get('history_result_id'), 0, 1) if action == 'VIEW_HISTORY' else 0
        if hist_id:
            where.append("S.pk_sid IN (SELECT fk_sid FROM SMS_ResultDMCNotification_Dtl WHERE fk_ResultID = ?)")
            params.append(hist_id)

        students = DB.fetch_all(f"""
            SELECT S.pk_sid,
                   ISNULL(RN.RollNumber, 999999) AS sort_rn,
                   ISNULL(RN.originalRollNo, '') AS roll_no,
                   LTRIM(RTRIM(ISNULL(S.enrollmentno, ''))) AS enrollmentno,
                   LTRIM(RTRIM(ISNULL(S.fullname, ''))) AS fullname,
                   LTRIM(RTRIM(ISNULL(S.fname, ''))) AS fname,
                   COUNT(DISTINCT A.fk_courseid) AS course_count,
                   SUM(ISNULL(C.crhrth, 0) + ISNULL(C.crhrpr, 0)) AS total_crhr,
                   MAX(C.gpa) AS sgpa,
                   MAX(C.OGPA) AS ogpa,
                   SUM(CASE WHEN ISNULL(C.ispassed, 0) = 1 THEN 1 ELSE 0 END) AS passed_cnt,
                   SUM(CASE WHEN ISNULL(C.ispassed, 0) = 0 AND ISNULL(CM.isNC, 0) = 0 THEN 1 ELSE 0 END) AS fail_cnt
            FROM SMS_StuExamMarks_Cld C
            INNER JOIN SMS_StuCourseAllocation A ON C.fk_stucourseallocid = A.Pk_stucourseallocid
            INNER JOIN SMS_Student_Mst S ON A.fk_sturegid = S.pk_sid
            INNER JOIN SMS_DegreeCycle_Mst DC ON A.fk_degreecycleid = DC.pk_degreecycleid
            INNER JOIN SMS_Course_Mst CM ON A.fk_courseid = CM.pk_courseid
            OUTER APPLY (
                SELECT TOP 1 D.originalRollNo, D.RollNumber
                FROM SMS_RollNumber_Dtl D
                INNER JOIN SMS_RollNumber_Mst M ON D.fk_RollNoid = M.Pk_rollnoid
                WHERE D.fk_sturegid = S.pk_sid
                  AND M.fk_sessionid = A.fk_dgacasessionid
                  AND M.pk_semesterid = DC.fk_semesterid
                ORDER BY D.pk_rollnodtlid DESC
            ) RN
            WHERE {' AND '.join(where)}
            GROUP BY S.pk_sid, ISNULL(RN.RollNumber, 999999), ISNULL(RN.originalRollNo, ''),
                     LTRIM(RTRIM(ISNULL(S.enrollmentno, ''))),
                     LTRIM(RTRIM(ISNULL(S.fullname, ''))),
                     LTRIM(RTRIM(ISNULL(S.fname, '')))
            ORDER BY sort_rn, enrollmentno
        """, params)

        for s in students:
            if s['fail_cnt'] == 0:
                s['result_status'] = 'PASS'
                passed_students.append(s)
            elif s['fail_cnt'] <= 3:
                s['result_status'] = f"COMPARTMENT ({s['fail_cnt']})"
                comp_students.append(s)
            else:
                s['result_status'] = f"YEAR BACK ({s['fail_cnt']})"
                yearback_students.append(s)

        if action in ('VIEW', 'VIEW_HISTORY'):
            if not students:
                flash("No Student Found!", "warning")
            else:
                rpt_label = _result_type_label(filters['report_type'] or '1', mode)
                if hist_id:
                    hm = DB.fetch_one("SELECT Result_Type, Result_date, Start_SerialNo FROM SMS_ResultDMCNotification_Mst WHERE Pk_ResultID = ?", [hist_id])
                    if hm:
                        rpt_label = _result_type_label(hm['Result_Type'], mode)
                        if hm.get('Result_date'):
                            filters['result_date'] = hm['Result_date'].strftime('%d/%m/%Y')
                        if hm.get('Start_SerialNo'):
                            filters['serial_no'] = str(hm['Start_SerialNo'])
                exp_rows = [
                    [str(i), s['roll_no'], s['enrollmentno'], s['fullname'], s['fname'],
                     str(s['course_count']), str(s['total_crhr']),
                     f"{round(float(s['sgpa'] or 0), 2):.3f}",
                     f"{round(float(s['ogpa'] or 0), 2):.3f}",
                     s['result_status']]
                    for i, s in enumerate(students, 1)
                ]
                return _export_report(
                    filters['report_format'],
                    f"{heading.upper()} - {rpt_label}",
                    f"Date: {filters['result_date'] or '-'} | Serial No: {filters['serial_no'] or '-'} | Students: {len(exp_rows)}",
                    ["S.No.", "Roll No.", "Enrollment No.", "Student Name", "Father's Name", "Courses", "Cr.Hr.", "GPA", "OGPA", "Result"],
                    exp_rows,
                    f"Student_Result_{mode}",
                    landscape_mode=True,
                )
        elif not students:
            flash("No Student Found!", "warning")

    colleges = _get_coe_colleges(loc_id)
    degrees = []
    if filters['college_id']:
        degrees = _get_ug_only_degrees(filters['college_id']) if deg_scope == 'UG' else _get_deanpgs_degrees(filters['college_id'])

    semesters = []
    if filters['degree_id']:
        semesters = DB.fetch_all("""
            SELECT DISTINCT S.pk_semesterid AS id, S.semester_roman AS name, S.semesterorder
            FROM SMS_DegreeCycle_Mst DC
            INNER JOIN SMS_Semester_Mst S ON DC.fk_semesterid = S.pk_semesterid
            WHERE DC.fk_degreeid = ?
            ORDER BY S.semesterorder
        """, [filters['degree_id']])

    branches = _get_coe_branches(filters['college_id'], filters['degree_id']) if (filters['college_id'] and filters['degree_id']) else []
    exam_configs = ExaminationModel.get_formatted_exam_configs(filters['degree_id'], filters['session_id']) if (filters['degree_id'] and filters['session_id']) else []
    report_history = _fetch_result_history(
        filters['college_id'], filters['session_id'], filters['degree_id'],
        filters['semester_id'], filters['config_id'], mode, filters['branch_id']
    )

    return render_template(
        'examination/student_result_report.html',
        heading=heading,
        route_ep=route_ep,
        mode=mode,
        deg_scope=deg_scope,
        report_types=report_types,
        show_get_btn=show_get_btn,
        show_promo_sections=show_promo_sections,
        filters=filters,
        colleges=colleges,
        sessions=InfrastructureModel.get_sessions(),
        degrees=degrees,
        semesters=semesters,
        branches=branches,
        years=_get_years(),
        exam_configs=exam_configs,
        report_history=report_history,
        students=students,
        passed_students=passed_students,
        comp_students=comp_students,
        yearback_students=yearback_students,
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
    from app.blueprints.examination.student_marks_entry_coe import _get_coe_colleges, _get_coe_branches
    from app.blueprints.examination.student_marks_entry_re_evaluation import _get_all_college_degrees
    from app.blueprints.examination.rollno_encryption import _get_year_for_semester_id

    loc_id = session.get('selected_loc', '')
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
    if filters['semester_id'] and not filters['year_id']:
        yr = _get_year_for_semester_id(filters['semester_id'])
        if yr:
            filters['year_id'] = str(yr['id'])

    action = (request.values.get('action') or '').strip().upper()
    selected_courses = [c for c in request.form.getlist('course_id[]') if str(c).isdigit()]
    selected_packages = [p for p in request.form.getlist('package_id[]') if str(p).isdigit()]
    packages, courses = [], []

    # Load GV_Package and GV_Course whenever criteria are supplied
    if action and filters['college_id'] and filters['session_id'] and filters['degree_id'] and filters['semester_id']:
        packages = DB.fetch_all("""
            SELECT P.pk_packageID AS id, LTRIM(RTRIM(P.PackageName)) AS name
            FROM SMS_CoursePackage_MST P
            WHERE P.fk_degreeid = ? AND P.fk_semesterid = ?
              AND ISNULL(P.mstcourseactive, 1) = 1
            ORDER BY P.pk_packageID
        """, [filters['degree_id'], filters['semester_id']])

        # Map each package to its course IDs for client-side package checkbox toggle
        if packages:
            pkg_ids = [p['id'] for p in packages]
            ph = ','.join(['?'] * len(pkg_ids))
            pkg_dtls = DB.fetch_all(f"""
                SELECT fk_packageID, fk_courseid
                FROM SMS_CoursePackage_DTL
                WHERE fk_packageID IN ({ph}) AND ISNULL(activecourse, 1) = 1
            """, pkg_ids)
            by_pkg = {}
            for d in pkg_dtls:
                by_pkg.setdefault(d['fk_packageID'], []).append(int(d['fk_courseid']))
            for p in packages:
                p['course_ids'] = by_pkg.get(p['id'], [])

        c_where = [
            "S.fk_collegeid = ?",
            "A.fk_dgacasessionid = ?",
            "DC.fk_degreeid = ?",
            "DC.fk_semesterid = ?",
            "ISNULL(S.IsRegCancel, 0) = 0",
        ]
        c_params = [filters['college_id'], filters['session_id'], filters['degree_id'], filters['semester_id']]
        if filters['branch_id']:
            c_where.append("DC.fk_branchid = ?")
            c_params.append(filters['branch_id'])
        if filters['exam_type'] == 'SUPPLY':
            c_where.append("(ISNULL(A.IsSupplementary, 0) = 1 OR ISNULL(A.IsSummer, 0) = 1)")

        courses = DB.fetch_all(f"""
            SELECT DISTINCT CM.pk_courseid AS id,
                   LTRIM(RTRIM(ISNULL(CM.coursename, ''))) AS coursename,
                   LTRIM(RTRIM(ISNULL(CM.coursecode, ''))) AS coursecode
            FROM SMS_StuCourseAllocation A
            INNER JOIN SMS_Student_Mst S ON A.fk_sturegid = S.pk_sid
            INNER JOIN SMS_DegreeCycle_Mst DC ON A.fk_degreecycleid = DC.pk_degreecycleid
            INNER JOIN SMS_Course_Mst CM ON A.fk_courseid = CM.pk_courseid
            WHERE {' AND '.join(c_where)}
            ORDER BY CM.pk_courseid
        """, c_params)

        if action in ('WITHOUT_GRACE', 'AFTER_GRACE', 'GRACE_AWARDED', 'MARKS_DETAIL'):
            where = [
                "S.fk_collegeid = ?",
                "A.fk_dgacasessionid = ?",
                "DC.fk_degreeid = ?",
                "DC.fk_semesterid = ?",
                "ISNULL(S.IsRegCancel, 0) = 0",
            ]
            params = [filters['college_id'], filters['session_id'], filters['degree_id'], filters['semester_id']]
            if filters['branch_id']:
                where.append("DC.fk_branchid = ?")
                params.append(filters['branch_id'])
            if filters['exam_type'] == 'SUPPLY':
                where.append("ISNULL(C.IsSupplySummerMarksProcess, 0) = 1")
            else:
                where.append("ISNULL(C.IsSupplySummerMarksProcess, 0) = 0")
            if selected_courses:
                cph = ','.join(['?'] * len(selected_courses))
                where.append(f"A.fk_courseid IN ({cph})")
                params.extend(selected_courses)
            if action == 'GRACE_AWARDED':
                where.append("ISNULL(C.isgrace, 0) = 1 AND (ISNULL(C.grace_marks_eth, 0) > 0 OR ISNULL(C.grace_marks_ipr, 0) > 0 OR ISNULL(C.grace_marks_ith, 0) > 0 OR ISNULL(C.grace_marks_epr, 0) > 0)")

            rows = DB.fetch_all(f"""
                SELECT TOP 2000
                       ISNULL(RN.originalRollNo, '') AS roll_no,
                       LTRIM(RTRIM(ISNULL(S.enrollmentno, ''))) AS enrollmentno,
                       LTRIM(RTRIM(ISNULL(S.fullname, ''))) AS fullname,
                       LTRIM(RTRIM(ISNULL(CM.coursecode, ''))) AS coursecode,
                       ISNULL(C.ith, 0) AS ith, ISNULL(C.ith_max, 0) AS ith_max,
                       ISNULL(C.eth, 0) AS eth, ISNULL(C.eth_max, 0) AS eth_max,
                       ISNULL(C.ipr, 0) AS ipr, ISNULL(C.ipr_max, 0) AS ipr_max,
                       ISNULL(C.epr, 0) AS epr, ISNULL(C.epr_max, 0) AS epr_max,
                       ISNULL(C.grace_marks_eth, 0) AS g_eth,
                       ISNULL(C.grace_marks_ipr, 0) AS g_ipr,
                       ISNULL(C.grace_marks_ith, 0) + ISNULL(C.grace_marks_eth, 0) + ISNULL(C.grace_marks_ipr, 0) + ISNULL(C.grace_marks_epr, 0) AS grace_tot,
                       ISNULL(C.gp, 0) AS gp, ISNULL(C.CP, 0) AS cp,
                       ISNULL(C.gpa, 0) AS gpa, ISNULL(C.OGPA, 0) AS ogpa,
                       ISNULL(C.ispassed, 0) AS ispassed,
                       ISNULL(C.ThPassFail, '') AS th_pf, ISNULL(C.PrPassFail, '') AS pr_pf
                FROM SMS_StuExamMarks_Cld C
                INNER JOIN SMS_StuCourseAllocation A ON C.fk_stucourseallocid = A.Pk_stucourseallocid
                INNER JOIN SMS_Student_Mst S ON A.fk_sturegid = S.pk_sid
                INNER JOIN SMS_DegreeCycle_Mst DC ON A.fk_degreecycleid = DC.pk_degreecycleid
                INNER JOIN SMS_Course_Mst CM ON A.fk_courseid = CM.pk_courseid
                OUTER APPLY (
                    SELECT TOP 1 D.originalRollNo, D.RollNumber
                    FROM SMS_RollNumber_Dtl D
                    INNER JOIN SMS_RollNumber_Mst M ON D.fk_RollNoid = M.Pk_rollnoid
                    WHERE D.fk_sturegid = S.pk_sid
                      AND M.fk_sessionid = A.fk_dgacasessionid
                      AND M.pk_semesterid = DC.fk_semesterid
                    ORDER BY D.pk_rollnodtlid DESC
                ) RN
                WHERE {' AND '.join(where)}
                ORDER BY ISNULL(RN.RollNumber, 999999), S.enrollmentno, CM.pk_courseid
            """, params)

            if not rows:
                flash("No records found for the selected report criteria.", "warning")
            else:
                if action == 'WITHOUT_GRACE':
                    headers = ["S.No.", "Roll No.", "Admn No.", "Student Name", "Course", "ITh", "ETh", "IPr", "Total (Pre-Grace)", "Status"]
                    exp_rows = []
                    for i, r in enumerate(rows, 1):
                        raw_tot = float(r['ith']) + float(r['eth']) + float(r['ipr']) + float(r['epr'])
                        st_lbl = 'F' if (r['grace_tot'] > 0 or not r['ispassed']) else 'P'
                        exp_rows.append([
                            str(i), r['roll_no'], r['enrollmentno'], r['fullname'], r['coursecode'],
                            _fmt_clean_num(r['ith'], 1), _fmt_clean_num(r['eth'], 1), _fmt_clean_num(r['ipr'], 1),
                            _fmt_clean_num(raw_tot, 1), st_lbl,
                        ])
                elif action == 'GRACE_AWARDED':
                    headers = ["S.No.", "Roll No.", "Admn No.", "Student Name", "Course", "ITh", "ETh", "IPr", "Grace ETh", "Grace IPr", "Total After Grace", "Result"]
                    exp_rows = []
                    for i, r in enumerate(rows, 1):
                        tot_after = float(r['ith']) + float(r['eth']) + float(r['ipr']) + float(r['epr']) + float(r['grace_tot'])
                        exp_rows.append([
                            str(i), r['roll_no'], r['enrollmentno'], r['fullname'], r['coursecode'],
                            _fmt_clean_num(r['ith'], 1), _fmt_clean_num(r['eth'], 1), _fmt_clean_num(r['ipr'], 1),
                            str(r['g_eth']), str(r['g_ipr']), _fmt_clean_num(tot_after, 1),
                            'P' if r['ispassed'] else 'F',
                        ])
                elif action == 'AFTER_GRACE':
                    headers = ["S.No.", "Roll No.", "Admn No.", "Student Name", "Course", "ITh", "ETh", "IPr", "Grace", "Total", "GP", "GPA", "OGPA", "Result"]
                    exp_rows = []
                    for i, r in enumerate(rows, 1):
                        tot_after = float(r['ith']) + float(r['eth']) + float(r['ipr']) + float(r['epr']) + float(r['grace_tot'])
                        exp_rows.append([
                            str(i), r['roll_no'], r['enrollmentno'], r['fullname'], r['coursecode'],
                            _fmt_clean_num(r['ith'], 1), _fmt_clean_num(r['eth'], 1), _fmt_clean_num(r['ipr'], 1),
                            str(r['grace_tot']) if r['grace_tot'] else '', _fmt_clean_num(tot_after, 1),
                            f"{float(r['gp'] or 0):.2f}", f"{round(float(r['gpa'] or 0), 2):.3f}",
                            f"{round(float(r['ogpa'] or 0), 2):.3f}", 'P' if r['ispassed'] else 'F',
                        ])
                else:  # MARKS_DETAIL
                    headers = ["S.No.", "Roll No.", "Admn No.", "Student Name", "Course", "ITh/Max", "ETh/Max", "IPr/Max", "Grace", "GP", "CP", "Result"]
                    exp_rows = []
                    for i, r in enumerate(rows, 1):
                        exp_rows.append([
                            str(i), r['roll_no'], r['enrollmentno'], r['fullname'], r['coursecode'],
                            f"{_fmt_clean_num(r['ith'], 1)}/{r['ith_max']}",
                            f"{_fmt_clean_num(r['eth'], 1)}/{r['eth_max']}",
                            f"{_fmt_clean_num(r['ipr'], 1)}/{r['ipr_max']}",
                            str(r['grace_tot']) if r['grace_tot'] else '',
                            f"{float(r['gp'] or 0):.2f}", f"{float(r['cp'] or 0):.2f}",
                            'P' if r['ispassed'] else 'F',
                        ])

                return _export_report(
                    filters['report_format'],
                    f"PRINT MARKS REPORT - {action.replace('_', ' ')}",
                    f"Total Records: {len(exp_rows)}",
                    headers,
                    exp_rows,
                    f"Print_Marks_{action}",
                )

    semesters = []
    if filters['degree_id']:
        semesters = DB.fetch_all("""
            SELECT DISTINCT S.pk_semesterid AS id, S.semester_roman AS name, S.semesterorder
            FROM SMS_DegreeCycle_Mst DC
            INNER JOIN SMS_Semester_Mst S ON DC.fk_semesterid = S.pk_semesterid
            WHERE DC.fk_degreeid = ?
            ORDER BY S.semesterorder
        """, [filters['degree_id']])

    return render_template(
        'examination/print_result_report.html',
        heading='Print Marks Report',
        filters=filters,
        colleges=_get_coe_colleges(loc_id),
        sessions=InfrastructureModel.get_sessions(),
        degrees=_get_all_college_degrees(filters['college_id']) if filters['college_id'] else [],
        semesters=semesters,
        branches=_get_coe_branches(filters['college_id'], filters['degree_id']) if (filters['college_id'] and filters['degree_id']) else [],
        years=_get_years(),
        exam_configs=ExaminationModel.get_formatted_exam_configs(filters['degree_id'], filters['session_id']) if (filters['degree_id'] and filters['session_id']) else [],
        packages=packages,
        courses=courses,
        selected_courses=selected_courses,
        selected_packages=selected_packages,
    )


@examination_bp.route('/encrypted_rollno_report', methods=['GET', 'POST'])
@permission_required('Encrypted Roll Number Report')
def encrypted_rollno_report():
    from app.blueprints.examination.student_marks_entry_coe import _get_coe_colleges, _get_coe_branches
    from app.blueprints.examination.student_marks_entry_re_evaluation import _get_all_college_degrees
    from app.blueprints.examination.rollno_encryption import _get_year_for_semester_id

    loc_id = session.get('selected_loc', '')
    filters = {
        'college_id': safe_str(request.values.get('college_id'), 15),
        'session_id': safe_str(request.values.get('session_id'), 15),
        'degree_id': safe_str(request.values.get('degree_id'), 15),
        'semester_id': safe_str(request.values.get('semester_id'), 15),
        'branch_id': safe_str(request.values.get('branch_id'), 15),
        'year_id': safe_str(request.values.get('year_id'), 15),
        'report_format': safe_str(request.values.get('report_format'), 15) or 'PDF',
    }
    if filters['semester_id'] and not filters['year_id']:
        yr = _get_year_for_semester_id(filters['semester_id'])
        if yr:
            filters['year_id'] = str(yr['id'])

    action = (request.values.get('action') or '').strip().upper()
    rows = []
    if action in ('VIEW', 'PDF', 'EXCEL', 'WORD') and all([
        filters['college_id'], filters['session_id'], filters['degree_id'], filters['semester_id']
    ]):
        where = [
            "M.fk_collegeid = ?",
            "M.fk_sessionid = ?",
            "M.pk_semesterid = ?",
            "(EC.fk_degreeid = ? OR S.fk_degreeid = ?)",
            "ISNULL(S.IsRegCancel, 0) = 0",
        ]
        params = [
            filters['college_id'],
            filters['session_id'],
            filters['semester_id'],
            filters['degree_id'],
            filters['degree_id'],
        ]
        if filters['branch_id']:
            where.append("S.fk_branchid = ?")
            params.append(filters['branch_id'])

        rows = DB.fetch_all(f"""
            SELECT DISTINCT
                   ISNULL(D.RollNumber, 999999) AS sort_rn,
                   D.RollNumber,
                   LTRIM(RTRIM(ISNULL(S.enrollmentno, ''))) AS enrollmentno,
                   LTRIM(RTRIM(ISNULL(S.fullname, ''))) AS fullname,
                   LTRIM(RTRIM(ISNULL(S.fname, ''))) AS fname,
                   LTRIM(RTRIM(ISNULL(D.originalRollNo, ''))) AS originalRollNo,
                   LTRIM(RTRIM(ISNULL(D.EncryptRoll, ''))) AS EncryptRoll,
                   LTRIM(RTRIM(ISNULL(D.encryptuniv, ''))) AS encryptuniv,
                   LTRIM(RTRIM(ISNULL(B.Branchname, ''))) AS branch_name
            FROM SMS_RollNumber_Dtl D
            INNER JOIN SMS_RollNumber_Mst M ON D.fk_RollNoid = M.Pk_rollnoid
            INNER JOIN SMS_Student_Mst S ON D.fk_sturegid = S.pk_sid
            LEFT JOIN SMS_ExamConfig_Mst EC ON M.fk_exconfigid = EC.pk_exconfigid
            LEFT JOIN SMS_BranchMst B ON S.fk_branchid = B.Pk_BranchId
            WHERE {' AND '.join(where)}
            ORDER BY sort_rn, enrollmentno
        """, params)

        if not rows:
            flash("No encrypted roll number records found for the selected criteria.", "warning")
        else:
            col_name = DB.fetch_scalar("SELECT collegename FROM SMS_College_Mst WHERE pk_collegeid = ?", [filters['college_id']]) or ''
            ses_name = DB.fetch_scalar("SELECT sessionname FROM SMS_AcademicSession_Mst WHERE pk_sessionid = ?", [filters['session_id']]) or ''
            deg_name = DB.fetch_scalar("SELECT degreename FROM SMS_Degree_Mst WHERE pk_degreeid = ?", [filters['degree_id']]) or ''
            sem_name = DB.fetch_scalar("SELECT semester_roman FROM SMS_Semester_Mst WHERE pk_semesterid = ?", [filters['semester_id']]) or ''
            fmt = filters['report_format'] if action == 'VIEW' else action
            exp_rows = [
                [str(i), r['enrollmentno'], r['fullname'], r['fname'],
                 r['originalRollNo'], r['encryptuniv'] or r['EncryptRoll'], r['EncryptRoll']]
                for i, r in enumerate(rows, 1)
            ]
            return _export_report(
                fmt,
                "ENCRYPTED ROLL NUMBER REPORT",
                f"{col_name} | {deg_name} | Class {sem_name} | Session {ses_name.strip()} | Total: {len(exp_rows)}",
                ["S.No.", "Admission No.", "Student Name", "Father's Name", "Roll Number", "Encrypt Roll Number", "Internal Code"],
                exp_rows,
                "Encrypted_RollNo",
                landscape_mode=True,
            )

    semesters = []
    if filters['degree_id']:
        semesters = DB.fetch_all("""
            SELECT DISTINCT S.pk_semesterid AS id, S.semester_roman AS name, S.semesterorder
            FROM SMS_DegreeCycle_Mst DC
            INNER JOIN SMS_Semester_Mst S ON DC.fk_semesterid = S.pk_semesterid
            WHERE DC.fk_degreeid = ?
            ORDER BY S.semesterorder
        """, [filters['degree_id']])

    return render_template(
        'examination/encrypted_rollno_report.html',
        heading='Encrypted Roll Number Report',
        filters=filters,
        colleges=_get_coe_colleges(loc_id),
        sessions=InfrastructureModel.get_sessions(),
        degrees=_get_all_college_degrees(filters['college_id']) if filters['college_id'] else [],
        semesters=semesters,
        branches=_get_coe_branches(filters['college_id'], filters['degree_id']) if (filters['college_id'] and filters['degree_id']) else [],
        years=_get_years(),
    )


@examination_bp.route('/rechecking_status', methods=['GET', 'POST'])
@permission_required('Rechecking Status')
def rechecking_status():
    from app.blueprints.examination.student_marks_entry_coe import _get_coe_colleges
    from app.blueprints.examination.student_marks_entry_supplementary import _get_ug_only_degrees

    loc_id = session.get('selected_loc', '')
    filters = {
        'session_id': safe_str(request.values.get('session_id'), 15),
        'degree_id': safe_str(request.values.get('degree_id'), 15),
        'sem_type': safe_str(request.values.get('sem_type'), 5),
    }
    action = (request.values.get('action') or '').strip().upper()

    # Save COE Remarks on a single row if submitted
    if request.method == 'POST' and action == 'SAVE_REMARK':
        pk_ig = safe_int(request.form.get('pk_ig'), 0, 1)
        new_rem = safe_str(request.form.get('remark_text'), 200)
        if pk_ig and new_rem:
            emp_id = session.get('emp_id') or session.get('user_id')
            DB.execute("""
                UPDATE SMS_Igrade_Mst
                SET remarks = ?, Is_submit = 1, Submittedby = ?, Submitted_date = GETDATE()
                WHERE Pk_Ig = ? AND LTRIM(RTRIM(ISNULL(app_type, ''))) = 'RE'
            """, [new_rem, str(emp_id), pk_ig])
            flash("Rechecking remark saved successfully.", "success")
        action = 'GET_STATUS'

    # UG degrees for current location's first college (matches live COA 3 UG degrees)
    loc_colleges = _get_coe_colleges(loc_id)
    first_cid = loc_colleges[0]['id'] if loc_colleges else None
    ug_degrees = _get_ug_only_degrees(first_cid) if first_cid else _get_degrees_for_college(degree_type='UG')

    rows = []
    if action in ('GET_STATUS', 'APPROVAL_STATUS', 'VIEW_REPORT') and filters['session_id']:
        sem_sql = _sem_parity_clause(filters['sem_type'], col='I.fk_semesterid')
        where = [
            "I.fk_sessionid = ?",
            sem_sql,
            "LTRIM(RTRIM(ISNULL(I.app_type, ''))) = 'RE'",
            "ISNULL(S.IsRegCancel, 0) = 0",
        ]
        params = [filters['session_id']]
        if filters['degree_id']:
            where.append("I.fk_degreeid = ?")
            params.append(filters['degree_id'])

        if action == 'APPROVAL_STATUS':
            # Live Excel download: Approval_Status_Check_*.xlsx (all RE applications incl. pending Dean approval)
            all_rows = DB.fetch_all(f"""
                SELECT I.Pk_Ig,
                       LTRIM(RTRIM(ISNULL(S.enrollmentno, ''))) AS enrollmentno,
                       LTRIM(RTRIM(ISNULL(S.fullname, ''))) AS fullname,
                       LTRIM(RTRIM(ISNULL(C.collegename, ''))) AS collegename,
                       LTRIM(RTRIM(ISNULL(DG.degreename, ''))) AS degreename,
                       LTRIM(RTRIM(ISNULL(SEM.semester_roman, ''))) AS semester_roman,
                       LTRIM(RTRIM(ISNULL(CM.coursename, ''))) + '(' + LTRIM(RTRIM(ISNULL(CM.coursecode, ''))) + ')' AS course_disp,
                       I.DateOfApply,
                       LTRIM(RTRIM(ISNULL(I.dean_approv, ''))) AS dean_approv,
                       LTRIM(RTRIM(ISNULL(SAL.Salutation_Name, ''))) + LTRIM(RTRIM(ISNULL(E.empname, ''))) AS dean_name,
                       I.dean_approvdate,
                       F.ReceptNo, F.Paydate, F.HeadPayAmt,
                       LTRIM(RTRIM(ISNULL(I.remarks, ''))) AS submitted_remarks,
                       ISNULL(I.Is_submit, 0) AS is_submit
                FROM SMS_Igrade_Mst I
                INNER JOIN SMS_Student_Mst S ON I.fk_Stid = S.pk_sid
                LEFT JOIN SMS_College_Mst C ON S.fk_collegeid = C.pk_collegeid
                LEFT JOIN SMS_Degree_Mst DG ON I.fk_degreeid = DG.pk_degreeid
                INNER JOIN SMS_Semester_Mst SEM ON I.fk_semesterid = SEM.pk_semesterid
                INNER JOIN SMS_Course_Mst CM ON I.fk_courseid = CM.pk_courseid
                LEFT JOIN SAL_Employee_Mst E ON I.DApprov_By = E.pk_empid
                LEFT JOIN SAL_Salutation_Mst SAL ON E.fK_Salutation_ID = SAL.PK_Salutation_ID
                OUTER APPLY (
                    SELECT TOP 1 M.ReceptNo, M.Paydate, FD.Payamt AS HeadPayAmt
                    FROM FMS_Feecollection_Mst M
                    INNER JOIN FMS_Feecollection_Dtls FD ON M.Pk_colId = FD.Fk_ColId
                    WHERE M.Fk_Sid = I.fk_Stid AND M.CsessionId = I.fk_sessionid AND M.SemesterId = I.fk_semesterid
                      AND ISNULL(M.Iscancel, 0) = 0
                      AND FD.Fk_Headid = 79 AND FD.Payamt > 0
                    ORDER BY M.Paydate DESC, M.Pk_colId DESC
                ) F
                WHERE {' AND '.join(where)}
                ORDER BY S.enrollmentno, CM.coursecode
            """, params)
            exp_rows = []
            for i, r in enumerate(all_rows, 1):
                fee_amt = str(int(round(float(r['HeadPayAmt'])))) if r['HeadPayAmt'] else '0'
                rcpt = (
                    f"{r['ReceptNo']} [{r['Paydate'].strftime('%d/%m/%Y')}] Amt:{fee_amt}"
                    if r['ReceptNo'] and r['Paydate'] else (r['ReceptNo'] or 'Not Paid')
                )
                dean_str = (
                    f"{r['dean_name']} [{r['dean_approvdate'].strftime('%d/%m/%Y')}]"
                    if r['dean_approv'] == 'A' and r['dean_approvdate'] else ('Approved' if r['dean_approv'] == 'A' else 'Pending')
                )
                exp_rows.append([
                    str(i), r['enrollmentno'], r['fullname'], r['collegename'], r['degreename'],
                    r['semester_roman'], r['course_disp'], fee_amt, rcpt, dean_str,
                    r['submitted_remarks'] or ('Submitted' if r['is_submit'] else 'Pending'),
                ])
            return _export_excel(
                "RECHECKING APPROVAL STATUS CHECK",
                f"Total Applications: {len(exp_rows)}",
                ["S.No", "Admission No", "Name", "College", "Degree", "Semester", "CourseName", "Fee Paid", "Fee Receipt No.", "Approved By Dean", "Submitted Remarks"],
                exp_rows,
                "Approval_Status_Check",
            )

        # GET_STATUS / VIEW_REPORT: Dean-approved + Rechecking fee paid (matches live 43/45 rows & exact order!)
        where.append("LTRIM(RTRIM(ISNULL(I.dean_approv, ''))) = 'A'")
        raw_rows = DB.fetch_all(f"""
            SELECT I.Pk_Ig,
                   LTRIM(RTRIM(ISNULL(S.enrollmentno, ''))) AS enrollmentno,
                   LTRIM(RTRIM(ISNULL(S.fullname, ''))) AS fullname,
                   LTRIM(RTRIM(ISNULL(SEM.semester_roman, ''))) AS semester_roman,
                   LTRIM(RTRIM(ISNULL(CM.coursename, ''))) + '(' + LTRIM(RTRIM(ISNULL(CM.coursecode, ''))) + ')' AS course_disp,
                   F.ReceptNo, F.Paydate, F.HeadPayAmt,
                   LTRIM(RTRIM(ISNULL(SAL.Salutation_Name, ''))) + LTRIM(RTRIM(ISNULL(E.empname, ''))) AS dean_name,
                   I.dean_approvdate,
                   LTRIM(RTRIM(ISNULL(I.remarks, ''))) AS submitted_remarks,
                   ISNULL(I.Is_submit, 0) AS is_submit
            FROM SMS_Igrade_Mst I
            INNER JOIN SMS_Student_Mst S ON I.fk_Stid = S.pk_sid
            INNER JOIN SMS_Semester_Mst SEM ON I.fk_semesterid = SEM.pk_semesterid
            INNER JOIN SMS_Course_Mst CM ON I.fk_courseid = CM.pk_courseid
            LEFT JOIN SAL_Employee_Mst E ON I.DApprov_By = E.pk_empid
            LEFT JOIN SAL_Salutation_Mst SAL ON E.fK_Salutation_ID = SAL.PK_Salutation_ID
            CROSS APPLY (
                SELECT TOP 1 M.ReceptNo, M.Paydate, FD.Payamt AS HeadPayAmt
                FROM FMS_Feecollection_Mst M
                INNER JOIN FMS_Feecollection_Dtls FD ON M.Pk_colId = FD.Fk_ColId
                WHERE M.Fk_Sid = I.fk_Stid AND M.CsessionId = I.fk_sessionid AND M.SemesterId = I.fk_semesterid
                  AND ISNULL(M.Iscancel, 0) = 0
                  AND FD.Fk_Headid = 79 AND FD.Payamt > 0
                ORDER BY M.Paydate DESC, M.Pk_colId DESC
            ) F
            WHERE {' AND '.join(where)}
            ORDER BY S.enrollmentno, CM.coursecode
        """, params)

        for r in raw_rows:
            fee_amt = str(int(round(float(r['HeadPayAmt'])))) if r['HeadPayAmt'] else '0'
            pdate = r['Paydate'].strftime('%d/%m/%Y') if r['Paydate'] else ''
            ddate = r['dean_approvdate'].strftime('%d/%m/%Y') if r['dean_approvdate'] else ''
            rows.append({
                'pk_ig': r['Pk_Ig'],
                'enrollmentno': r['enrollmentno'],
                'fullname': r['fullname'],
                'semester_roman': r['semester_roman'],
                'course_disp': r['course_disp'],
                'fee_paid': fee_amt,
                'receipt_disp': f"{r['ReceptNo']} [{pdate}] Amt:{fee_amt}" if r['ReceptNo'] else '',
                'dean_disp': f"{r['dean_name']} [{ddate}]" if r['dean_name'] else ddate,
                'submitted_remarks': r['submitted_remarks'],
                'is_submit': r['is_submit'],
            })

        if action == 'VIEW_REPORT':
            exp_rows = [
                [str(i), r['enrollmentno'], r['fullname'], r['semester_roman'], r['course_disp'],
                 r['fee_paid'], r['receipt_disp'], r['dean_disp'], r['submitted_remarks']]
                for i, r in enumerate(rows, 1)
            ]
            return _export_report(
                'PDF',
                "RECHECKING STATUS DETAILS",
                f"Total Records: {len(exp_rows)}",
                ["S.No", "Admission No", "Name", "Semester", "CourseName", "Fee Paid", "Fee Receipt No.", "Approved By Dean", "Submitted Remarks"],
                exp_rows,
                "Rechecking_Status",
                landscape_mode=True,
            )
        if not rows:
            flash("No rechecking status records found for the selected criteria.", "warning")

    return render_template(
        'examination/rechecking_status.html',
        heading='Rechecking Status',
        filters=filters,
        sessions=InfrastructureModel.get_sessions(),
        degrees=ug_degrees,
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
                   C.collegename, D.degreename,
                   DC_C.fk_semesterid AS curr_semester
            FROM SMS_Student_Mst S
            LEFT JOIN SMS_College_Mst C ON S.fk_collegeid = C.pk_collegeid
            LEFT JOIN SMS_Degree_Mst D ON S.fk_degreeid = D.pk_degreeid
            LEFT JOIN SMS_DegreeCycle_Mst DC_C ON S.fk_degreecycleidcurrent = DC_C.pk_degreecycleid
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

    from app.blueprints.examination.student_marks_entry_coe import _get_coe_colleges
    from app.blueprints.examination.student_marks_entry_re_evaluation import _get_all_college_degrees

    loc_id = session.get('selected_loc', '')
    semesters = []
    if filters['degree_id']:
        semesters = DB.fetch_all("""
            SELECT DISTINCT S.pk_semesterid AS id, S.semester_roman AS name, S.semesterorder
            FROM SMS_DegreeCycle_Mst DC
            INNER JOIN SMS_Semester_Mst S ON DC.fk_semesterid = S.pk_semesterid
            WHERE DC.fk_degreeid = ?
            ORDER BY S.semesterorder
        """, [filters['degree_id']])

    return render_template(
        'examination/dmc_notification_report.html',
        heading='DMC & Notification Report',
        filters=filters,
        colleges=_get_coe_colleges(loc_id),
        sessions=InfrastructureModel.get_sessions(),
        degrees=_get_all_college_degrees(filters['college_id']) if filters['college_id'] else [],
        semesters=semesters,
        rows=rows,
    )


def _cert_title_label(code):
    return {
        'PDC': 'Provisional Degree Certificate',
        'DC': 'Degree Certificate',
        'MC': 'Migration Certificate',
        'CC': 'Character Certificate',
        'TC': 'Transcript Certificate',
    }.get((code or '').strip().upper(), (code or '').strip())


def _fetch_degree_cert_history(level, college_id, session_id):
    if not college_id or not session_id:
        return []
    tbl = 'PGDegreePrintLog_MST' if level == 'PG' else 'DegreePrintLog_MST'
    rows = DB.fetch_all(f"""
        SELECT M.pk_id AS id, M.DC_PDC, M.fk_semesterid AS semester,
               LTRIM(RTRIM(ISNULL(M.MonthYear, ''))) AS month_year,
               LTRIM(RTRIM(ISNULL(D.degreename, ''))) AS degree_name,
               LTRIM(RTRIM(ISNULL(C.collegename, ''))) AS college_name,
               M.inserteddate
        FROM {tbl} M
        LEFT JOIN SMS_Degree_Mst D ON M.fk_degreeid = D.pk_degreeid
        LEFT JOIN SMS_College_Mst C ON M.fk_collegeid = C.pk_collegeid
        WHERE M.fk_collegeid = ? AND M.fk_currentsession = ?
        ORDER BY M.pk_id
    """, [college_id, session_id])
    return [
        {
            'id': r['id'],
            'title': _cert_title_label(r['DC_PDC']),
            'code': (r['DC_PDC'] or '').strip().upper(),
            'degree': r['degree_name'],
            'college': r['college_name'],
            'semester': str(r['semester'] or ''),
            'month_year': r['month_year'],
        }
        for r in rows
    ]


@examination_bp.route('/api/degree_cert_history')
def api_degree_cert_history():
    level = safe_str(request.args.get('level'), 5).upper() or 'UG'
    cid = safe_str(request.args.get('college_id'), 15)
    sid = safe_str(request.args.get('session_id'), 15)
    return jsonify(_fetch_degree_cert_history(level, cid, sid))


@examination_bp.route('/api/get_pg_cert_degrees')
def api_get_pg_cert_degrees():
    """Return 6 PG/MBA degrees for Print Degree Certificates For PG (excludes PG Diploma)."""
    cid = safe_str(request.args.get('college_id'), 15)
    if not cid:
        return jsonify([])
    rows = DB.fetch_all("""
        SELECT DISTINCT D.pk_degreeid AS id, LTRIM(RTRIM(D.degreename)) AS name
        FROM SMS_CollegeDegreeBranchMap_Mst M
        INNER JOIN SMS_Degree_Mst D ON M.fk_degreeid = D.pk_degreeid
        WHERE M.fk_collegeid = ?
          AND D.fk_degreetypeid IN (2, 4)
          AND D.degreename NOT LIKE '%---%'
        ORDER BY name
    """, [cid])
    return jsonify(rows)


def _degree_certificate_handler(level):
    from app.blueprints.examination.student_marks_entry_coe import _get_coe_colleges
    from app.blueprints.examination.student_marks_entry_re_evaluation import _get_all_college_degrees
    from app.blueprints.examination.rollno_encryption import _get_year_for_semester_id

    is_pg = (level == 'PG')
    heading = 'Print Degree Certificates For PG' if is_pg else 'Print Degree Certificates For UG'
    route_ep = 'examination.degree_certificates_pg' if is_pg else 'examination.degree_certificates_ug'
    cert_types = [
        ('PDC', 'PROVISIONAL DEGREE CERTIFICATE'),
        ('DC', 'DEGREE CERTIFICATE'),
        ('MC', 'MIGRATION CERTIFICATE'),
        ('CC', 'CHARACTER CERTIFICATE'),
    ]
    if is_pg:
        cert_types.append(('TC', 'TRANSCRIPT CERTIFICATE'))

    code_to_name = {c: n for c, n in cert_types}
    name_to_code = {n: c for c, n in cert_types}
    loc_id = session.get('selected_loc', '')
    log_mst = 'PGDegreePrintLog_MST' if is_pg else 'DegreePrintLog_MST'
    log_dtl = 'PGDegreePrintLog_DTL' if is_pg else 'DegreePrintLog_DTL'

    filters = {
        'college_id': safe_str(request.values.get('college_id'), 15),
        'session_id': safe_str(request.values.get('session_id'), 15),
        'degree_id': safe_str(request.values.get('degree_id'), 15),
        'semester_id': safe_str(request.values.get('semester_id'), 15),
        'year_id': safe_str(request.values.get('year_id'), 15),
        'month_year': safe_str(request.values.get('month_year'), 40),
        'month_year_h': safe_str(request.values.get('month_year_h'), 40),
        'report_type': safe_str(request.values.get('report_type'), 40),
        'enrollment_no': safe_str(request.values.get('enrollment_no'), 30),
        'serial_no': safe_str(request.values.get('serial_no'), 30),
        'report_format': safe_str(request.values.get('report_format'), 15) or 'PDF',
        'preprinted': safe_str(request.values.get('preprinted'), 5),
    }
    if filters['semester_id'] and not filters['year_id']:
        yr = _get_year_for_semester_id(filters['semester_id'])
        if yr:
            filters['year_id'] = str(yr['id'])

    action = (request.values.get('action') or '').strip().upper()

    if request.method == 'POST' and action == 'DELETE_LOG':
        lid = safe_int(request.form.get('log_id'), 0, 1)
        if lid:
            DB.execute(f"DELETE FROM {log_dtl} WHERE fk_degreeprintid = ?", [lid])
            DB.execute(f"DELETE FROM {log_mst} WHERE pk_id = ?", [lid])
            flash("Saved certificate print log entry deleted.", "success")
        action = ''

    download_log_id = safe_int(request.values.get('log_id'), 0, 1) if action == 'DOWNLOAD_LOG' else 0
    if download_log_id:
        lm = DB.fetch_one(f"SELECT * FROM {log_mst} WHERE pk_id = ?", [download_log_id])
        if lm:
            dc_code = (lm.get('DC_PDC') or 'PDC').strip().upper()
            filters['report_type'] = code_to_name.get(dc_code, 'PROVISIONAL DEGREE CERTIFICATE')
            filters['month_year'] = (lm.get('MonthYear') or '').strip()
            filters['month_year_h'] = (lm.get('MonthYearH') or '').strip()
            filters['college_id'] = str(lm.get('fk_collegeid') or filters['college_id'])
            filters['session_id'] = str(lm.get('fk_currentsession') or filters['session_id'])
            filters['degree_id'] = str(lm.get('fk_degreeid') or filters['degree_id'])
            filters['semester_id'] = str(lm.get('fk_semesterid') or filters['semester_id'])
            action = 'PRINT'

    rows = []
    if action == 'PRINT':
        rt_in = filters['report_type'] or 'PDC'
        if rt_in in code_to_name:
            dc_pdc_code = rt_in
            filters['report_type'] = code_to_name[rt_in]
        else:
            dc_pdc_code = name_to_code.get(rt_in, 'PDC')
        is_transcript = (dc_pdc_code == 'TC')
        include_header = (filters['preprinted'] != '1')

        where, params = ["1=1"], []
        if download_log_id:
            where.append(f"S.pk_sid IN (SELECT fk_sturegid FROM {log_dtl} WHERE fk_degreeprintid = ?)")
            params.append(download_log_id)
        elif filters['enrollment_no']:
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
                action = ''
            else:
                where.append("ISNULL(S.IsRegCancel, 0) = 0")
                where.append("LTRIM(RTRIM(ISNULL(S.enrollmentno, ''))) <> ''")
                where.append("(ISNULL(LM.OGPA, 0) > 0 OR ISNULL(LM.overallObtainedMarks, 0) > 0)")
                if is_pg:
                    where.append("D.fk_degreetypeid IN (1, 2, 4)")
                else:
                    where.append("D.fk_degreetypeid = 3")
        if action == 'PRINT':
            if not download_log_id:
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
            elif filters['report_format'] == 'WORD':
                exp_rows = [
                    [str(i), filters['serial_no'] or r.get('log_serial_no') or str(i), r['enrollmentno'] or '', r['fullname'] or '',
                     r['fname'] or '', r['degree_desc'] or r['degreename'] or '', r['collegename'] or '',
                     f"{float(r['ogpa'] or 0):.2f}", filters['month_year'] or r.get('log_month_year') or '']
                    for i, r in enumerate(rows, 1)
                ]
                return _export_report(
                    'WORD',
                    f"{filters['report_type']} ({level})",
                    f"Month & Year: {filters['month_year'] or '-'} | Serial No.: {filters['serial_no'] or '-'}",
                    ["S.No.", "Sr.No.", "Enrollment No.", "Student Name", "Father's Name", "Degree", "College", "OGPA", "Month/Year"],
                    exp_rows,
                    f"Degree_Certificate_{level}",
                )
            elif dc_pdc_code == 'PDC':
                buf = generate_provisional_degree_cert_pdf(
                    rows,
                    level=level,
                    month_year=filters['month_year'],
                    start_serial=filters['serial_no'],
                    include_header=include_header,
                )
                return send_file(buf, mimetype='application/pdf', as_attachment=False,
                                 download_name=safe_filename(f'Provisional_Degree_Certificate_{level}.pdf'))
            elif dc_pdc_code == 'CC':
                buf = generate_character_cert_pdf(rows, level=level, include_header=include_header)
                return send_file(buf, mimetype='application/pdf', as_attachment=False,
                                 download_name=safe_filename(f'Character_Certificate_{level}.pdf'))
            elif dc_pdc_code == 'MC':
                buf = generate_migration_cert_pdf(
                    rows,
                    level=level,
                    month_year=filters['month_year'],
                    start_serial=filters['serial_no'],
                    include_header=include_header,
                )
                return send_file(buf, mimetype='application/pdf', as_attachment=False,
                                 download_name=safe_filename(f'Migration_Certificate_{level}.pdf'))
            elif dc_pdc_code == 'TC':
                for stu in rows:
                    stu['courses'] = _fetch_transcript_courses(stu['pk_sid'])
                buf = generate_transcript_pdf(rows, level=level, start_serial=filters['serial_no'])
                return send_file(buf, mimetype='application/pdf', as_attachment=False,
                                 download_name=safe_filename(f'Transcript_Certificate_{level}.pdf'))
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

    degrees = []
    if filters['college_id']:
        if is_pg:
            degrees = DB.fetch_all("""
                SELECT DISTINCT D.pk_degreeid AS id, LTRIM(RTRIM(D.degreename)) AS name
                FROM SMS_CollegeDegreeBranchMap_Mst M
                INNER JOIN SMS_Degree_Mst D ON M.fk_degreeid = D.pk_degreeid
                WHERE M.fk_collegeid = ? AND D.fk_degreetypeid IN (2, 4)
                  AND D.degreename NOT LIKE '%---%'
                ORDER BY name
            """, [filters['college_id']])
        else:
            degrees = _get_all_college_degrees(filters['college_id'])

    semesters = []
    if filters['degree_id']:
        semesters = DB.fetch_all("""
            SELECT DISTINCT S.pk_semesterid AS id, S.semester_roman AS name, S.semesterorder
            FROM SMS_DegreeCycle_Mst DC
            INNER JOIN SMS_Semester_Mst S ON DC.fk_semesterid = S.pk_semesterid
            WHERE DC.fk_degreeid = ?
            ORDER BY S.semesterorder
        """, [filters['degree_id']])

    cert_history = _fetch_degree_cert_history(level, filters['college_id'], filters['session_id'])

    return render_template(
        'examination/degree_certificates.html',
        heading=heading,
        route_ep=route_ep,
        level=level,
        is_pg=is_pg,
        cert_types=cert_types,
        filters=filters,
        colleges=_get_coe_colleges(loc_id),
        sessions=InfrastructureModel.get_sessions(),
        degrees=degrees,
        semesters=semesters,
        years=_get_years(),
        cert_history=cert_history,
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
    if action in ('VIEW', 'PDF', 'EXCEL', 'WORD') and filters['session_id'] and filters['degree_id'] and filters['sem_type']:
        sem_sql = _sem_parity_clause(filters['sem_type'], col='WC.fk_semesterid')
        # Match exact session first, or fallback to latest effective weightage session <= selected session
        eff_sess = DB.fetch_scalar("""
            SELECT TOP 1 W.fk_sessionid_from
            FROM SMS_DgExamWeightage W
            INNER JOIN SMS_DgExamWei_WithCourse WC ON WC.fk_dgexamweid = W.pk_dgexamweid
            INNER JOIN SMS_DgExam_Mst DM ON WC.fk_dgexammapid = DM.pk_dgexammapid
            INNER JOIN SMS_AcademicSession_Mst S_W ON W.fk_sessionid_from = S_W.pk_sessionid
            INNER JOIN SMS_AcademicSession_Mst S_SEL ON S_SEL.pk_sessionid = ?
            WHERE DM.fk_degreeid = ? AND S_W.sessionorder <= S_SEL.sessionorder
            ORDER BY S_W.sessionorder DESC
        """, [filters['session_id'], filters['degree_id']]) or filters['session_id']

        rows = DB.fetch_all(f"""
            SELECT TOP 1000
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
        """, [filters['degree_id'], eff_sess])

        if not rows:
            flash("No weightage records found for the selected criteria.", "warning")
        else:
            deg_nm = DB.fetch_scalar("SELECT degreename FROM SMS_Degree_Mst WHERE pk_degreeid = ?", [filters['degree_id']]) or ''
            ses_nm = DB.fetch_scalar("SELECT LTRIM(RTRIM(sessionname)) FROM SMS_AcademicSession_Mst WHERE pk_sessionid = ?", [filters['session_id']]) or ''
            sem_lbl = 'Odd Semester' if filters['sem_type'] == '1' else 'Even Semester'
            fmt = filters['report_format'] if action == 'VIEW' else action
            exp_rows = [
                [str(i), r['semester_roman'] or '', r['coursecode'] or '', r['coursename'] or '',
                 r['exam'] or '', str(r['max_th']), str(r['min_th']), str(r['max_pr']), str(r['min_pr'])]
                for i, r in enumerate(rows, 1)
            ]
            return _export_report(
                fmt,
                "WEIGHTAGE CONSOLIDATE REPORT",
                f"{deg_nm} | {ses_nm} | {sem_lbl} | Entries: {len(exp_rows)}",
                ["S.No.", "Sem", "Course Code", "Course Name", "Exam", "Max Th", "Min Th", "Max Pr", "Min Pr"],
                exp_rows,
                "Weightage_Consolidate",
            )

    return render_template(
        'examination/weightage_consolidate_report.html',
        heading='Weightage Consolidate Report',
        filters=filters,
        sessions=InfrastructureModel.get_sessions(),
        degrees=_get_degrees_for_college(),
    )


@examination_bp.route('/api/topper_courses')
def api_topper_courses():
    cid = safe_str(request.args.get('college_id'), 15)
    sid = safe_str(request.args.get('session_id'), 15)
    did = safe_str(request.args.get('degree_id'), 15)
    sem = safe_str(request.args.get('semester_id'), 15)
    if not all([sid, did, sem]):
        return jsonify([])
    where = ["A.fk_dgacasessionid = ?", "DC.fk_degreeid = ?", "DC.fk_semesterid = ?", "ISNULL(S.IsRegCancel, 0) = 0"]
    params = [sid, did, sem]
    if cid:
        where.append("S.fk_collegeid = ?")
        params.append(cid)
    rows = DB.fetch_all(f"""
        SELECT DISTINCT CM.pk_courseid AS id,
               LTRIM(RTRIM(ISNULL(CM.coursecode, ''))) + ' || ' + LTRIM(RTRIM(ISNULL(CM.coursename, ''))) AS name
        FROM SMS_StuCourseAllocation A
        INNER JOIN SMS_Student_Mst S ON A.fk_sturegid = S.pk_sid
        INNER JOIN SMS_DegreeCycle_Mst DC ON A.fk_degreecycleid = DC.pk_degreecycleid
        INNER JOIN SMS_Course_Mst CM ON A.fk_courseid = CM.pk_courseid
        WHERE {' AND '.join(where)}
        ORDER BY CM.pk_courseid
    """, params)
    return jsonify(rows)


@examination_bp.route('/topper_list', methods=['GET', 'POST'])
@permission_required('College/Subject Wise Topper List')
def topper_list():
    from app.blueprints.examination.student_marks_entry_re_evaluation import _get_all_college_degrees

    filters = {
        'college_id': safe_str(request.values.get('college_id'), 15),
        'session_id': safe_str(request.values.get('session_id'), 15),
        'degree_id': safe_str(request.values.get('degree_id'), 15),
        'semester_id': safe_str(request.values.get('semester_id'), 15),
    }
    selected_courses = [c for c in request.form.getlist('course_id[]') if str(c).isdigit()]
    action = (request.values.get('action') or '').strip().upper()
    rows = []

    avail_courses = []
    if filters['session_id'] and filters['degree_id'] and filters['semester_id']:
        c_where = ["A.fk_dgacasessionid = ?", "DC.fk_degreeid = ?", "DC.fk_semesterid = ?", "ISNULL(S.IsRegCancel, 0) = 0"]
        c_params = [filters['session_id'], filters['degree_id'], filters['semester_id']]
        if filters['college_id']:
            c_where.append("S.fk_collegeid = ?")
            c_params.append(filters['college_id'])
        avail_courses = DB.fetch_all(f"""
            SELECT DISTINCT CM.pk_courseid AS id,
                   LTRIM(RTRIM(ISNULL(CM.coursecode, ''))) + ' || ' + LTRIM(RTRIM(ISNULL(CM.coursename, ''))) AS name
            FROM SMS_StuCourseAllocation A
            INNER JOIN SMS_Student_Mst S ON A.fk_sturegid = S.pk_sid
            INNER JOIN SMS_DegreeCycle_Mst DC ON A.fk_degreecycleid = DC.pk_degreecycleid
            INNER JOIN SMS_Course_Mst CM ON A.fk_courseid = CM.pk_courseid
            WHERE {' AND '.join(c_where)}
            ORDER BY CM.pk_courseid
        """, c_params)

    if action in ('GET_STUDENTS', 'PDF', 'EXCEL') and all([
        filters['college_id'], filters['session_id'], filters['degree_id'], filters['semester_id']
    ]):
        course_filter_sql = ""
        course_params = []
        if selected_courses:
            ph = ','.join(['?'] * len(selected_courses))
            course_filter_sql = f" AND CM.pk_courseid IN ({ph})"
            course_params = list(selected_courses)

        # Part 1: Degree Wise (University-wide topper per course across all colleges)
        deg_rows = DB.fetch_all(f"""
            WITH Ranked AS (
                SELECT CM.pk_courseid,
                       LTRIM(RTRIM(ISNULL(CM.coursecode, ''))) + ' || ' + LTRIM(RTRIM(ISNULL(CM.coursename, ''))) AS course_disp,
                       LTRIM(RTRIM(ISNULL(S.enrollmentno, ''))) AS enrollmentno,
                       UPPER(LTRIM(RTRIM(ISNULL(S.fullname, '')))) AS fullname,
                       LTRIM(RTRIM(ISNULL(D.degreename, ''))) AS degreename,
                       DC.fk_semesterid AS sem_no,
                       C.gp,
                       ROW_NUMBER() OVER (PARTITION BY CM.pk_courseid ORDER BY C.gp DESC, S.pk_sid ASC) AS rn
                FROM SMS_StuExamMarks_Cld C
                INNER JOIN SMS_StuCourseAllocation A ON C.fk_stucourseallocid = A.Pk_stucourseallocid
                INNER JOIN SMS_Student_Mst S ON A.fk_sturegid = S.pk_sid
                INNER JOIN SMS_DegreeCycle_Mst DC ON A.fk_degreecycleid = DC.pk_degreecycleid
                INNER JOIN SMS_Degree_Mst D ON DC.fk_degreeid = D.pk_degreeid
                INNER JOIN SMS_Course_Mst CM ON A.fk_courseid = CM.pk_courseid
                WHERE A.fk_dgacasessionid = ? AND DC.fk_degreeid = ? AND DC.fk_semesterid = ?
                  AND ISNULL(S.IsRegCancel, 0) = 0 AND ISNULL(C.ispassed, 0) = 1 AND ISNULL(C.gp, 0) > 0
                  {course_filter_sql}
            )
            SELECT 'Degree Wise' AS title, course_disp, enrollmentno, fullname, degreename, sem_no, gp
            FROM Ranked WHERE rn = 1 ORDER BY pk_courseid
        """, [filters['session_id'], filters['degree_id'], filters['semester_id']] + course_params)

        # Part 2: Course Wise (Selected College topper per course)
        col_rows = DB.fetch_all(f"""
            WITH Ranked AS (
                SELECT CM.pk_courseid,
                       LTRIM(RTRIM(ISNULL(CM.coursecode, ''))) + ' || ' + LTRIM(RTRIM(ISNULL(CM.coursename, ''))) AS course_disp,
                       LTRIM(RTRIM(ISNULL(S.enrollmentno, ''))) AS enrollmentno,
                       UPPER(LTRIM(RTRIM(ISNULL(S.fullname, '')))) AS fullname,
                       LTRIM(RTRIM(ISNULL(D.degreename, ''))) AS degreename,
                       DC.fk_semesterid AS sem_no,
                       C.gp,
                       ROW_NUMBER() OVER (PARTITION BY CM.pk_courseid ORDER BY C.gp DESC, S.pk_sid ASC) AS rn
                FROM SMS_StuExamMarks_Cld C
                INNER JOIN SMS_StuCourseAllocation A ON C.fk_stucourseallocid = A.Pk_stucourseallocid
                INNER JOIN SMS_Student_Mst S ON A.fk_sturegid = S.pk_sid
                INNER JOIN SMS_DegreeCycle_Mst DC ON A.fk_degreecycleid = DC.pk_degreecycleid
                INNER JOIN SMS_Degree_Mst D ON DC.fk_degreeid = D.pk_degreeid
                INNER JOIN SMS_Course_Mst CM ON A.fk_courseid = CM.pk_courseid
                WHERE S.fk_collegeid = ? AND A.fk_dgacasessionid = ? AND DC.fk_degreeid = ? AND DC.fk_semesterid = ?
                  AND ISNULL(S.IsRegCancel, 0) = 0 AND ISNULL(C.ispassed, 0) = 1 AND ISNULL(C.gp, 0) > 0
                  {course_filter_sql}
            )
            SELECT 'Course Wise' AS title, course_disp, enrollmentno, fullname, degreename, sem_no, gp
            FROM Ranked WHERE rn = 1 ORDER BY pk_courseid
        """, [filters['college_id'], filters['session_id'], filters['degree_id'], filters['semester_id']] + course_params)

        rows = deg_rows + col_rows
        if not rows:
            flash("No topper records found for the selected criteria.", "warning")
        elif action in ('PDF', 'EXCEL'):
            exp_rows = [
                [str(i), r['title'], r['course_disp'], r['enrollmentno'], r['fullname'],
                 r['degreename'], str(r['sem_no']), f"{float(r['gp'] or 0):.2f}"]
                for i, r in enumerate(rows, 1)
            ]
            return _export_report(
                action,
                "COLLEGE / SUBJECT WISE TOPPER LIST",
                f"Total Records: {len(exp_rows)}",
                ["S.No.", "Title", "Course Name", "Admission Number", "Student Name", "Degree", "Semester", "Grade Point"],
                exp_rows,
                "Topper_List",
            )

    semesters = []
    if filters['degree_id']:
        semesters = DB.fetch_all("""
            SELECT DISTINCT S.pk_semesterid AS id, S.semester_roman AS name, S.semesterorder
            FROM SMS_DegreeCycle_Mst DC
            INNER JOIN SMS_Semester_Mst S ON DC.fk_semesterid = S.pk_semesterid
            WHERE DC.fk_degreeid = ?
            ORDER BY S.semesterorder
        """, [filters['degree_id']])

    return render_template(
        'examination/topper_list.html',
        heading='College/Subject Wise Topper List',
        filters=filters,
        colleges=_get_colleges(),
        sessions=InfrastructureModel.get_sessions(),
        degrees=_get_all_college_degrees(filters['college_id']) if filters['college_id'] else [],
        semesters=semesters,
        avail_courses=avail_courses,
        selected_courses=selected_courses,
        rows=rows,
    )


@examination_bp.route('/student_certificate_report', methods=['GET', 'POST'])
@permission_required('Student Certificate Report')
def student_certificate_report():
    filters = {
        'enrollment_no': safe_str(request.values.get('enrollment_no'), 30),
        'serial_no': safe_str(request.values.get('serial_no'), 30),
        'report_type': safe_str(request.values.get('report_type'), 30),
        'report_format': safe_str(request.values.get('report_format'), 15) or 'PDF',
    }
    action = (request.values.get('action') or '').strip().upper()
    student, rows = None, []
    if action == 'VIEW' and filters['enrollment_no']:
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
            if filters['report_type'] in ('Transcript', '') and filters['report_format'] == 'PDF':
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
            exp_rows = [
                [str(i), c['sessionname'], c['semester_roman'], c['coursecode'], c['coursename'],
                 f"{c['crhrth']}+{c['crhrpr']}",
                 c['marksgrade'] or (_fmt_fixed1(c['gp']) if c['CP'] is not None else 'S'),
                 '-' if (c['marksgrade'] or c['CP'] is None) else _fmt_fixed1(c['CP'])]
                for i, c in enumerate(courses, 1)
            ]
            rpt_lbl = '+1 & +2 Certificate' if filters['report_type'] == 'OtherCertificate' else 'Transcript'
            return _export_report(
                filters['report_format'],
                f"STUDENT CERTIFICATE - {rpt_lbl.upper()}",
                f"Sr.No: {filters['serial_no'] or '-'} | {student['enrollmentno']} - {student['fullname']} | {student['degreename'] or ''}",
                ["S.No.", "Session", "Sem", "Course Code", "Course Title", "Cr.Hr.", "Grade", "Credit Points"],
                exp_rows,
                f"Student_Cert_{student['enrollmentno']}",
            )
        else:
            flash(f'No student found with Enrollment No. "{filters["enrollment_no"]}".', 'warning')

    return render_template(
        'examination/student_certificate_report.html',
        heading='Student Certificate Report',
        filters=filters,
        student=student,
        rows=rows,
    )


@examination_bp.route('/revised_rechecking_report', methods=['GET', 'POST'])
@permission_required('Revised & ReChecking Old_New Marks Report')
def revised_rechecking_report():
    from app.blueprints.examination.student_marks_entry_coe import _get_coe_colleges
    from app.blueprints.examination.student_marks_entry_supplementary import _get_ug_only_degrees

    loc_id = session.get('selected_loc', '')
    filters = {
        'college_id': safe_str(request.values.get('college_id'), 15),
        'session_id': safe_str(request.values.get('session_id'), 15),
        'degree_id': safe_str(request.values.get('degree_id'), 15),
        'sem_type': safe_str(request.values.get('sem_type'), 5),
        'mode_type': safe_str(request.values.get('mode_type'), 20) or 'Revised',
    }
    action = (request.values.get('action') or '').strip().upper()
    if action in ('VIEW', 'PDF', 'EXCEL') and filters['college_id'] and filters['session_id']:
        src_tbl = 'sms_stuexammarks_dtl_reval' if filters['mode_type'] == 'ReChecking' else 'sms_stuexammarks_dtl_revised'
        where = ["S.fk_collegeid = ?", "A.fk_dgacasessionid = ?", _sem_parity_clause(filters['sem_type'])]
        params = [filters['college_id'], filters['session_id']]
        if filters['degree_id']:
            where.append("DC.fk_degreeid = ?")
            params.append(filters['degree_id'])
        rows = DB.fetch_all(f"""
            SELECT TOP 1000
                   LTRIM(RTRIM(ISNULL(S.enrollmentno, ''))) AS enrollmentno,
                   LTRIM(RTRIM(ISNULL(S.fullname, ''))) AS fullname,
                   LTRIM(RTRIM(ISNULL(DG.degreename, ''))) AS degreename,
                   LTRIM(RTRIM(ISNULL(SEM.semester_roman, ''))) AS semester_roman,
                   LTRIM(RTRIM(ISNULL(CM.coursecode, ''))) AS coursecode,
                   LTRIM(RTRIM(ISNULL(EM.exam, ''))) AS exam,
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
        if not rows:
            flash("No Record Found!", "warning")
        else:
            exp_rows = [
                [str(i), r['enrollmentno'], r['fullname'], r['degreename'],
                 r['semester_roman'], r['coursecode'], r['exam'],
                 _fmt_clean_num(r['old_marks'], 1) if r['old_marks'] is not None else '-',
                 _fmt_clean_num(r['new_marks'], 1) if r['new_marks'] is not None else '-',
                 _fmt_clean_num(r['maxmarks'], 1)]
                for i, r in enumerate(rows, 1)
            ]
            fname = "ReCheckingOldNewMarks" if filters['mode_type'] == 'ReChecking' else "RevisedOldNewMarks"
            return _export_report(
                'PDF',
                f"{filters['mode_type'].upper()} OLD AND NEW MARKS REPORT",
                f"Total Records: {len(exp_rows)}",
                ["S.No.", "Admission No.", "Student Name", "Degree", "Sem", "Course", "Exam", "Old Marks", "New Marks", "Max"],
                exp_rows,
                fname,
            )

    return render_template(
        'examination/revised_rechecking_report.html',
        heading='Revised & ReChecking old and New Marks',
        filters=filters,
        colleges=_get_coe_colleges(loc_id),
        sessions=InfrastructureModel.get_sessions(),
        degrees=_get_ug_only_degrees(filters['college_id']) if filters['college_id'] else [],
    )


@examination_bp.route('/umc_report', methods=['GET', 'POST'])
@permission_required('UMC Report')
def umc_report():
    from app.blueprints.examination.student_marks_entry_coe import _get_coe_colleges
    from app.blueprints.examination.student_marks_entry_re_evaluation import _get_all_college_degrees

    loc_id = session.get('selected_loc', '')
    filters = {
        'college_id': safe_str(request.values.get('college_id'), 15),
        'session_id': safe_str(request.values.get('session_id'), 15),
        'degree_id': safe_str(request.values.get('degree_id'), 15),
        'sem_type': safe_str(request.values.get('sem_type'), 5),
    }
    action = (request.values.get('action') or '').strip().upper()
    if action in ('VIEW', 'PDF', 'EXCEL') and filters['college_id'] and filters['session_id']:
        where = [
            "S.fk_collegeid = ?",
            "A.fk_dgacasessionid = ?",
            _sem_parity_clause(filters['sem_type']),
            "ISNULL(UMC.IsUnfareMeans, 0) = 1",
        ]
        params = [filters['college_id'], filters['session_id']]
        if filters['degree_id']:
            where.append("DC.fk_degreeid = ?")
            params.append(filters['degree_id'])
        rows = DB.fetch_all(f"""
            SELECT LTRIM(RTRIM(ISNULL(S.enrollmentno, ''))) AS enrollmentno,
                   LTRIM(RTRIM(ISNULL(S.fullname, ''))) AS fullname,
                   LTRIM(RTRIM(ISNULL(S.fname, ''))) AS fname,
                   LTRIM(RTRIM(ISNULL(DG.degreename, ''))) AS degreename,
                   LTRIM(RTRIM(ISNULL(SEM.semester_roman, ''))) AS semester_roman,
                   LTRIM(RTRIM(ISNULL(CM.coursecode, ''))) AS coursecode,
                   LTRIM(RTRIM(ISNULL(CM.coursename, ''))) AS coursename,
                   UMC.LastUpdated
            FROM sms_CourseUnFairMeans_dtl UMC
            INNER JOIN SMS_StuCourseAllocation A ON UMC.fk_stucourseallocid = A.Pk_stucourseallocid
            INNER JOIN SMS_Student_Mst S ON A.fk_sturegid = S.pk_sid
            INNER JOIN SMS_DegreeCycle_Mst DC ON A.fk_degreecycleid = DC.pk_degreecycleid
            INNER JOIN SMS_Degree_Mst DG ON DC.fk_degreeid = DG.pk_degreeid
            INNER JOIN SMS_Semester_Mst SEM ON DC.fk_semesterid = SEM.pk_semesterid
            INNER JOIN SMS_Course_Mst CM ON A.fk_courseid = CM.pk_courseid
            WHERE {' AND '.join(where)}
            ORDER BY S.enrollmentno, CM.coursecode
        """, params)
        if not rows:
            flash("No Record Found!", "warning")
        else:
            exp_rows = [
                [str(i), r['enrollmentno'], r['fullname'], r['fname'], r['degreename'],
                 r['semester_roman'], r['coursecode'], r['coursename'],
                 r['LastUpdated'].strftime('%d/%m/%Y') if hasattr(r['LastUpdated'], 'strftime') else '']
                for i, r in enumerate(rows, 1)
            ]
            return _export_report(
                'PDF',
                "UNFAIR MEANS CASE (UMC) REPORT",
                f"Total UMC Cases: {len(exp_rows)}",
                ["S.No.", "Admission No.", "Student Name", "Father's Name", "Degree", "Sem", "Course Code", "Course Name", "Date"],
                exp_rows,
                "UMC_Report",
            )

    return render_template(
        'examination/umc_report.html',
        heading='UMC Report',
        filters=filters,
        colleges=_get_coe_colleges(loc_id),
        sessions=InfrastructureModel.get_sessions(),
        degrees=_get_all_college_degrees(filters['college_id']) if filters['college_id'] else [],
    )
