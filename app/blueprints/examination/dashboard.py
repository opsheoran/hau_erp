import io
from datetime import datetime
from flask import render_template, request, jsonify, make_response
from openpyxl import Workbook
from openpyxl.styles import Font, PatternFill, Alignment
from openpyxl.utils import get_column_letter
from app.blueprints.examination import examination_bp
from app.cache import data_cache
from app.db import DB
from app.report_engine import generate_crystal_pdf
from app.security import safe_int, safe_str, safe_excel_cell

# Exact CCS HAU stream classification verified against live SQL Server & approval blueprints:
#   UG/MBA -> Teacher -> HOD -> COE -> Registrar
#   PG/PhD -> Teacher -> HOD -> Dean PGS (Final)
STREAM_CASE_SQL = """
CASE
    WHEN dg.fk_degreetypeid = 3 OR dg.degreename LIKE '%MBA%' THEN 'UG'
    WHEN dg.fk_degreetypeid IN (2, 4)
         OR dg.degreename LIKE '%PG%Diploma%'
         OR dg.degreename LIKE '%Post-Graduate%Diploma%' THEN 'PG'
    ELSE 'UG'
END
"""

# Exact live Department table verified against https://hauiums.in/ ddlBranch:
#   SMS_BranchMst (Pk_BranchId, Branchname) mapped to Colleges & Degrees via
#   SMS_CollegeDegreeBranchMap_Mst -> SMS_CollegeDegreeBranchMap_dtl
DEPT_EXPR_SQL = "COALESCE(NULLIF(LTRIM(RTRIM(b.Branchname)), ''), 'General / No Specialization (UG)')"


def _build_filters(args):
    session_id = safe_int(args.get('session_id'), 0)
    college_id = safe_int(args.get('college_id'), 0)
    degree_id = safe_int(args.get('degree_id'), 0)
    dept_id = safe_int(args.get('dept_id'), 0)
    stream = safe_str(args.get('stream'), 10).upper()
    if stream not in ('UG', 'PG'):
        stream = ''
    course_q = safe_str(args.get('course_q'), 80)
    return {
        'session_id': session_id,
        'college_id': college_id,
        'degree_id': degree_id,
        'dept_id': dept_id,
        'stream': stream,
        'course_q': course_q,
    }


def _where_clauses(f):
    where = ["1=1"]
    params = []
    if f['session_id']:
        where.append("ca.fk_dgacasessionid = ?")
        params.append(f['session_id'])
    if f['college_id']:
        where.append("st.fk_collegeid = ?")
        params.append(f['college_id'])
    if f['degree_id']:
        where.append("st.fk_degreeid = ?")
        params.append(f['degree_id'])
    if f['stream'] == 'UG':
        where.append("(dg.fk_degreetypeid = 3 OR dg.degreename LIKE '%MBA%')")
    elif f['stream'] == 'PG':
        where.append("((dg.fk_degreetypeid IN (2, 4) AND dg.degreename NOT LIKE '%MBA%') OR dg.degreename LIKE '%PG%Diploma%' OR dg.degreename LIKE '%Post-Graduate%Diploma%')")
    if f['dept_id']:
        where.append("st.fk_branchid = ?")
        params.append(f['dept_id'])
    if f['course_q']:
        where.append("(c.coursecode LIKE ? OR c.coursename LIKE ?)")
        like_v = f"%{f['course_q']}%"
        params.extend([like_v, like_v])
    return " AND ".join(where), params


BASE_FROM_SQL = """
FROM SMS_StuExamMarks_Dtl m
INNER JOIN SMS_StuCourseAllocation ca ON m.fk_stucourseallocid = ca.Pk_stucourseallocid
INNER JOIN SMS_Student_Mst st ON ca.fk_sturegid = st.pk_sid
INNER JOIN SMS_Degree_Mst dg ON st.fk_degreeid = dg.pk_degreeid
INNER JOIN SMS_College_Mst col ON st.fk_collegeid = col.pk_collegeid
INNER JOIN SMS_Course_Mst c ON ca.fk_courseid = c.pk_courseid
LEFT JOIN SMS_BranchMst b ON st.fk_branchid = b.Pk_BranchId
"""


def _get_mapped_degrees(college_id=0, stream=''):
    where = ["dg.degreename NOT LIKE '%---%'"]
    params = []
    if college_id:
        from_sql = """
            FROM SMS_CollegeDegreeBranchMap_Mst m
            INNER JOIN SMS_Degree_Mst dg ON m.fk_Degreeid = dg.pk_degreeid
        """
        where.append("m.fk_CollegeId = ?")
        params.append(college_id)
    else:
        from_sql = "FROM SMS_Degree_Mst dg"
    if stream == 'UG':
        where.append("(dg.fk_degreetypeid = 3 OR dg.degreename LIKE '%MBA%')")
    elif stream == 'PG':
        where.append("((dg.fk_degreetypeid IN (2, 4) AND dg.degreename NOT LIKE '%MBA%') OR dg.degreename LIKE '%PG%Diploma%' OR dg.degreename LIKE '%Post-Graduate%Diploma%')")
    return DB.fetch_all(
        f"SELECT DISTINCT dg.pk_degreeid AS id, LTRIM(RTRIM(dg.degreename)) AS name {from_sql} WHERE {' AND '.join(where)} ORDER BY name",
        params,
    )


def _get_mapped_departments(college_id=0, degree_id=0, stream=''):
    """Exact live ddlBranch mapping: SMS_CollegeDegreeBranchMap_Mst -> _dtl -> SMS_BranchMst."""
    where = ["ISNULL(LTRIM(RTRIM(b.Branchname)), '') <> ''"]
    params = []
    from_sql = """
        FROM SMS_CollegeDegreeBranchMap_Mst m
        INNER JOIN SMS_CollegeDegreeBranchMap_dtl d ON m.PK_Coldgbrid = d.fk_Coldgbrmapid
        INNER JOIN SMS_BranchMst b ON d.fk_branchid = b.Pk_BranchId
        INNER JOIN SMS_Degree_Mst dg ON m.fk_Degreeid = dg.pk_degreeid
    """
    if college_id:
        where.append("m.fk_CollegeId = ?")
        params.append(college_id)
    if degree_id:
        where.append("m.fk_Degreeid = ?")
        params.append(degree_id)
    if stream == 'UG':
        where.append("(dg.fk_degreetypeid = 3 OR dg.degreename LIKE '%MBA%')")
    elif stream == 'PG':
        where.append("((dg.fk_degreetypeid IN (2, 4) AND dg.degreename NOT LIKE '%MBA%') OR dg.degreename LIKE '%PG%Diploma%' OR dg.degreename LIKE '%Post-Graduate%Diploma%')")
    return DB.fetch_all(
        f"SELECT DISTINCT b.Pk_BranchId AS id, LTRIM(RTRIM(b.Branchname)) AS name {from_sql} WHERE {' AND '.join(where)} ORDER BY name",
        params,
    )


def _compute_exam_dashboard_data(f):
    cache_key = (
        'exam_dash_v3',
        f['session_id'], f['college_id'], f['degree_id'],
        f['dept_id'], f['stream'], f['course_q'],
    )
    cached, hit = data_cache.get(cache_key)
    if hit:
        return cached

    w_sql, params = _where_clauses(f)

    # 1. Separate UG vs PG/PhD Approval Pipeline Aggregation
    stream_rows = DB.fetch_all(f"""
        SELECT
            {STREAM_CASE_SQL} AS stream,
            COUNT(*) AS total_marks,
            COUNT(DISTINCT ca.fk_sturegid) AS students,
            COUNT(DISTINCT ca.fk_courseid) AS courses,
            SUM(CASE WHEN ISNULL(m.islocked, 0) = 1 THEN 1 ELSE 0 END) AS t_locked,
            SUM(CASE WHEN ISNULL(m.islockedbyHOD, 0) = 1 OR ISNULL(m.IsApprovedByHOD, 0) = 1 THEN 1 ELSE 0 END) AS hod_app,
            SUM(CASE WHEN ISNULL(m.IsApprovedByDeanPGS, 0) = 1 THEN 1 ELSE 0 END) AS deanpgs_app,
            SUM(CASE WHEN ISNULL(m.IsApprovedByCOE, 0) = 1 OR ISNULL(m.islockedbyCOE, 0) = 1 THEN 1 ELSE 0 END) AS coe_app,
            SUM(CASE WHEN ISNULL(m.IsApprovedByRegistrar, 0) = 1 OR ISNULL(m.islockedbyRegistrar, 0) = 1 THEN 1 ELSE 0 END) AS reg_app,
            SUM(CASE WHEN ISNULL(m.isabsentt, 0) = 1 THEN 1 ELSE 0 END) AS absent_cnt
        {BASE_FROM_SQL}
        WHERE {w_sql}
        GROUP BY {STREAM_CASE_SQL}
    """, params)

    def _empty_stream():
        return {
            'total_marks': 0, 'students': 0, 'courses': 0,
            't_locked': 0, 'hod_app': 0, 'deanpgs_app': 0,
            'coe_app': 0, 'reg_app': 0, 'absent_cnt': 0,
        }

    ug = _empty_stream()
    pg = _empty_stream()
    for r in stream_rows:
        tgt = ug if r['stream'] == 'UG' else pg
        for k in tgt:
            tgt[k] = int(r.get(k) or 0)

    ug['coe_pct'] = round((ug['coe_app'] / ug['total_marks']) * 100, 1) if ug['total_marks'] else 0.0
    ug['reg_pct'] = round((ug['reg_app'] / ug['total_marks']) * 100, 1) if ug['total_marks'] else 0.0
    ug['hod_pct'] = round((ug['hod_app'] / ug['total_marks']) * 100, 1) if ug['total_marks'] else 0.0
    pg['hod_pct'] = round((pg['hod_app'] / pg['total_marks']) * 100, 1) if pg['total_marks'] else 0.0
    pg['deanpgs_pct'] = round((pg['deanpgs_app'] / pg['total_marks']) * 100, 1) if pg['total_marks'] else 0.0

    # 2. Result DMC Notifications
    r_where = ["1=1"]
    r_params = []
    if f['session_id']:
        r_where.append("r.fk_sessionid = ?")
        r_params.append(f['session_id'])
    if f['college_id']:
        r_where.append("r.fk_collegeid = ?")
        r_params.append(f['college_id'])
    if f['degree_id']:
        r_where.append("r.fk_degreeid = ?")
        r_params.append(f['degree_id'])
    if f['dept_id']:
        r_where.append("r.fk_branchid = ?")
        r_params.append(f['dept_id'])
    res_agg = DB.fetch_one(f"""
        SELECT COUNT(DISTINCT r.Pk_ResultID) AS notifications, COUNT(d.Pk_ResultDtlID) AS dmcs
        FROM SMS_ResultDMCNotification_Mst r
        LEFT JOIN SMS_ResultDMCNotification_Dtl d ON r.Pk_ResultID = d.fk_ResultID
        WHERE {' AND '.join(r_where)}
    """, r_params) or {}

    # 3. Degree-wise UG & PG/PhD Breakdown
    degree_rows = DB.fetch_all(f"""
        SELECT
            {STREAM_CASE_SQL} AS stream,
            LTRIM(RTRIM(dg.degreename)) AS degree_name,
            COUNT(DISTINCT ca.fk_sturegid) AS students,
            COUNT(DISTINCT ca.fk_courseid) AS courses,
            COUNT(*) AS marks,
            SUM(CASE WHEN ISNULL(m.islocked, 0) = 1 THEN 1 ELSE 0 END) AS t_locked,
            SUM(CASE WHEN ISNULL(m.islockedbyHOD, 0) = 1 OR ISNULL(m.IsApprovedByHOD, 0) = 1 THEN 1 ELSE 0 END) AS hod_app,
            SUM(CASE WHEN ISNULL(m.IsApprovedByDeanPGS, 0) = 1 THEN 1 ELSE 0 END) AS deanpgs_app,
            SUM(CASE WHEN ISNULL(m.IsApprovedByCOE, 0) = 1 OR ISNULL(m.islockedbyCOE, 0) = 1 THEN 1 ELSE 0 END) AS coe_app,
            SUM(CASE WHEN ISNULL(m.IsApprovedByRegistrar, 0) = 1 OR ISNULL(m.islockedbyRegistrar, 0) = 1 THEN 1 ELSE 0 END) AS reg_app,
            SUM(CASE WHEN ISNULL(m.isabsentt, 0) = 1 THEN 1 ELSE 0 END) AS absent_cnt
        {BASE_FROM_SQL}
        WHERE {w_sql}
        GROUP BY {STREAM_CASE_SQL}, dg.pk_degreeid, dg.degreename
        ORDER BY {STREAM_CASE_SQL}, students DESC, marks DESC
    """, params)

    # 4. College-wise Breakdown (with UG & PG student counts separately)
    college_rows = DB.fetch_all(f"""
        SELECT
            col.pk_collegeid,
            LTRIM(RTRIM(col.collegename)) AS college_name,
            COUNT(DISTINCT ca.fk_sturegid) AS total_students,
            COUNT(DISTINCT CASE WHEN ({STREAM_CASE_SQL}) = 'UG' THEN ca.fk_sturegid END) AS ug_students,
            COUNT(DISTINCT CASE WHEN ({STREAM_CASE_SQL}) = 'PG' THEN ca.fk_sturegid END) AS pg_students,
            COUNT(DISTINCT ca.fk_courseid) AS courses,
            COUNT(*) AS marks,
            SUM(CASE WHEN ISNULL(m.islocked, 0) = 1 THEN 1 ELSE 0 END) AS t_locked,
            SUM(CASE WHEN ISNULL(m.islockedbyHOD, 0) = 1 OR ISNULL(m.IsApprovedByHOD, 0) = 1 THEN 1 ELSE 0 END) AS hod_app,
            SUM(CASE WHEN ISNULL(m.IsApprovedByDeanPGS, 0) = 1 THEN 1 ELSE 0 END) AS deanpgs_app,
            SUM(CASE WHEN ISNULL(m.IsApprovedByCOE, 0) = 1 OR ISNULL(m.islockedbyCOE, 0) = 1 THEN 1 ELSE 0 END) AS coe_app,
            SUM(CASE WHEN ISNULL(m.IsApprovedByRegistrar, 0) = 1 OR ISNULL(m.islockedbyRegistrar, 0) = 1 THEN 1 ELSE 0 END) AS reg_app,
            SUM(CASE WHEN ISNULL(m.isabsentt, 0) = 1 THEN 1 ELSE 0 END) AS absent_cnt
        {BASE_FROM_SQL}
        WHERE {w_sql}
        GROUP BY col.pk_collegeid, col.collegename
        ORDER BY total_students DESC, marks DESC
    """, params)

    # 5. Department-level Breakdown (Exact SMS_BranchMst per College!)
    dept_rows = DB.fetch_all(f"""
        SELECT
            LTRIM(RTRIM(col.collegename)) AS college_name,
            {DEPT_EXPR_SQL} AS dept_name,
            COUNT(DISTINCT ca.fk_sturegid) AS total_students,
            COUNT(DISTINCT CASE WHEN ({STREAM_CASE_SQL}) = 'UG' THEN ca.fk_sturegid END) AS ug_students,
            COUNT(DISTINCT CASE WHEN ({STREAM_CASE_SQL}) = 'PG' THEN ca.fk_sturegid END) AS pg_students,
            COUNT(DISTINCT ca.fk_courseid) AS courses,
            COUNT(*) AS marks,
            SUM(CASE WHEN ISNULL(m.islocked, 0) = 1 THEN 1 ELSE 0 END) AS t_locked,
            SUM(CASE WHEN ISNULL(m.islockedbyHOD, 0) = 1 OR ISNULL(m.IsApprovedByHOD, 0) = 1 THEN 1 ELSE 0 END) AS hod_app,
            SUM(CASE WHEN ISNULL(m.IsApprovedByDeanPGS, 0) = 1 THEN 1 ELSE 0 END) AS deanpgs_app,
            SUM(CASE WHEN ISNULL(m.IsApprovedByCOE, 0) = 1 OR ISNULL(m.islockedbyCOE, 0) = 1 THEN 1 ELSE 0 END) AS coe_app,
            SUM(CASE WHEN ISNULL(m.IsApprovedByRegistrar, 0) = 1 OR ISNULL(m.islockedbyRegistrar, 0) = 1 THEN 1 ELSE 0 END) AS reg_app,
            SUM(CASE WHEN ISNULL(m.isabsentt, 0) = 1 THEN 1 ELSE 0 END) AS absent_cnt
        {BASE_FROM_SQL}
        WHERE {w_sql}
        GROUP BY col.pk_collegeid, col.collegename, {DEPT_EXPR_SQL}
        ORDER BY total_students DESC, marks DESC
    """, params)

    # Chart for Department-wise excludes the generic 'General / No Specialization (UG)' catch-all when named depts exist
    named_depts = [r for r in dept_rows if r['dept_name'] != 'General / No Specialization (UG)']
    dept_chart_src = named_depts[:12] if named_depts else dept_rows[:12]

    # 6. Course-wise Student Counts & Approval Progress
    course_rows = DB.fetch_all(f"""
        SELECT TOP 300
            LTRIM(RTRIM(ISNULL(c.coursecode, ''))) AS course_code,
            LTRIM(RTRIM(ISNULL(c.coursename, ''))) AS course_name,
            {STREAM_CASE_SQL} AS stream,
            LTRIM(RTRIM(col.collegename)) AS college_name,
            {DEPT_EXPR_SQL} AS dept_name,
            LTRIM(RTRIM(dg.degreename)) AS degree_name,
            COUNT(DISTINCT ca.fk_sturegid) AS students,
            COUNT(*) AS marks,
            SUM(CASE WHEN ISNULL(m.islocked, 0) = 1 THEN 1 ELSE 0 END) AS t_locked,
            SUM(CASE WHEN ISNULL(m.islockedbyHOD, 0) = 1 OR ISNULL(m.IsApprovedByHOD, 0) = 1 THEN 1 ELSE 0 END) AS hod_app,
            SUM(CASE WHEN ISNULL(m.IsApprovedByDeanPGS, 0) = 1 THEN 1 ELSE 0 END) AS deanpgs_app,
            SUM(CASE WHEN ISNULL(m.IsApprovedByCOE, 0) = 1 OR ISNULL(m.islockedbyCOE, 0) = 1 THEN 1 ELSE 0 END) AS coe_app,
            SUM(CASE WHEN ISNULL(m.IsApprovedByRegistrar, 0) = 1 OR ISNULL(m.islockedbyRegistrar, 0) = 1 THEN 1 ELSE 0 END) AS reg_app,
            SUM(CASE WHEN ISNULL(m.isabsentt, 0) = 1 THEN 1 ELSE 0 END) AS absent_cnt
        {BASE_FROM_SQL}
        WHERE {w_sql}
        GROUP BY c.pk_courseid, c.coursecode, c.coursename,
                 {STREAM_CASE_SQL}, col.collegename, {DEPT_EXPR_SQL}, dg.degreename
        ORDER BY students DESC, marks DESC
    """, params)

    # 7. Session-wise Result DMCs Trend
    sess_trend = DB.fetch_all("""
        SELECT TOP 8
            LTRIM(RTRIM(s.sessionname)) AS session_name,
            s.sessionorder,
            COUNT(DISTINCT r.Pk_ResultID) AS notifications,
            COUNT(d.Pk_ResultDtlID) AS dmcs
        FROM SMS_ResultDMCNotification_Mst r
        INNER JOIN SMS_AcademicSession_Mst s ON r.fk_sessionid = s.pk_sessionid
        LEFT JOIN SMS_ResultDMCNotification_Dtl d ON r.Pk_ResultID = d.fk_ResultID
        GROUP BY s.pk_sessionid, s.sessionname, s.sessionorder
        ORDER BY s.sessionorder DESC
    """)
    sess_trend = list(reversed(sess_trend))

    def _fmt_degree(r):
        mk = int(r['marks'] or 0)
        is_pg = (r['stream'] == 'PG')
        final_cnt = int(r['deanpgs_app'] or 0) if is_pg else int(r['coe_app'] or 0)
        return {
            'stream': 'PG / PhD' if is_pg else 'UG / MBA',
            'degree_name': r['degree_name'],
            'students': int(r['students'] or 0),
            'courses': int(r['courses'] or 0),
            'marks': mk,
            't_locked': int(r['t_locked'] or 0),
            'hod_app': int(r['hod_app'] or 0),
            'deanpgs_app': int(r['deanpgs_app'] or 0),
            'coe_app': int(r['coe_app'] or 0),
            'reg_app': int(r['reg_app'] or 0),
            'absent_cnt': int(r['absent_cnt'] or 0),
            'stage_pct': round((final_cnt / mk) * 100, 1) if mk else 0.0,
        }

    def _fmt_course(r):
        mk = int(r['marks'] or 0)
        is_pg = (r['stream'] == 'PG')
        t_lock = int(r['t_locked'] or 0)
        hod = int(r['hod_app'] or 0)
        dpgs = int(r['deanpgs_app'] or 0)
        coe = int(r['coe_app'] or 0)
        reg = int(r['reg_app'] or 0)
        if is_pg:
            if dpgs >= mk and mk > 0:
                stage = 'Dean PGS Approved (Final)'
            elif hod >= mk and mk > 0:
                stage = 'Pending Dean PGS'
            elif t_lock >= mk and mk > 0:
                stage = 'Pending HOD'
            else:
                stage = 'Teacher Draft / Partial'
        else:
            if reg >= mk and mk > 0:
                stage = 'Registrar Approved (Final)'
            elif coe >= mk and mk > 0:
                stage = 'COE Approved'
            elif hod >= mk and mk > 0:
                stage = 'Pending COE'
            elif t_lock >= mk and mk > 0:
                stage = 'Pending HOD'
            else:
                stage = 'Teacher Draft / Partial'
        return {
            'course_code': r['course_code'],
            'course_name': r['course_name'],
            'stream': 'PG / PhD' if is_pg else 'UG / MBA',
            'college_name': r['college_name'],
            'dept_name': r['dept_name'],
            'degree_name': r['degree_name'],
            'students': int(r['students'] or 0),
            'marks': mk,
            't_locked': t_lock,
            'hod_app': hod,
            'deanpgs_app': dpgs,
            'coe_app': coe,
            'reg_app': reg,
            'absent_cnt': int(r['absent_cnt'] or 0),
            'stage': stage,
        }

    payload = {
        'kpi': {
            'total_students': ug['students'] + pg['students'],
            'ug_students': ug['students'],
            'pg_students': pg['students'],
            'total_courses': ug['courses'] + pg['courses'],
            'ug_courses': ug['courses'],
            'pg_courses': pg['courses'],
            'total_marks': ug['total_marks'] + pg['total_marks'],
            'ug_marks': ug['total_marks'],
            'pg_marks': pg['total_marks'],
            'ug_coe_pct': ug['coe_pct'],
            'ug_reg_pct': ug['reg_pct'],
            'pg_deanpgs_pct': pg['deanpgs_pct'],
            'notifications': int(res_agg.get('notifications') or 0),
            'dmcs': int(res_agg.get('dmcs') or 0),
            'total_absent': ug['absent_cnt'] + pg['absent_cnt'],
        },
        'ug_summary': ug,
        'pg_summary': pg,
        'ug_pipeline': [
            {'name': '1. Teacher Entered', 'y': ug['total_marks'], 'color': '#2563eb'},
            {'name': '2. Teacher Locked', 'y': ug['t_locked'], 'color': '#0284c7'},
            {'name': '3. HOD Approved', 'y': ug['hod_app'], 'color': '#7c3aed'},
            {'name': '4. COE Approved', 'y': ug['coe_app'], 'color': '#16a34a'},
            {'name': '5. Registrar Approved', 'y': ug['reg_app'], 'color': '#0f766e'},
        ],
        'pg_pipeline': [
            {'name': '1. Teacher Entered', 'y': pg['total_marks'], 'color': '#2563eb'},
            {'name': '2. Teacher Locked', 'y': pg['t_locked'], 'color': '#0284c7'},
            {'name': '3. HOD Approved', 'y': pg['hod_app'], 'color': '#7c3aed'},
            {'name': '4. Dean PGS Approved (Final)', 'y': pg['deanpgs_app'], 'color': '#16a34a'},
        ],
        'college_chart': {
            'categories': [r['college_name'] for r in college_rows[:12]],
            'ug_students': [int(r['ug_students'] or 0) for r in college_rows[:12]],
            'pg_students': [int(r['pg_students'] or 0) for r in college_rows[:12]],
        },
        'dept_chart': {
            'categories': [r['dept_name'] for r in dept_chart_src],
            'ug_students': [int(r['ug_students'] or 0) for r in dept_chart_src],
            'pg_students': [int(r['pg_students'] or 0) for r in dept_chart_src],
        },
        'course_chart': {
            'categories': [f"{r['course_code']} - {(r['course_name'] or '')[:22]}" for r in course_rows[:12]],
            'students': [int(r['students'] or 0) for r in course_rows[:12]],
        },
        'session_trend': {
            'categories': [r['session_name'] for r in sess_trend],
            'dmcs': [int(r['dmcs'] or 0) for r in sess_trend],
            'notifications': [int(r['notifications'] or 0) for r in sess_trend],
        },
        'degree_table': [_fmt_degree(r) for r in degree_rows],
        'college_table': [
            {
                'college_name': r['college_name'],
                'total_students': int(r['total_students'] or 0),
                'ug_students': int(r['ug_students'] or 0),
                'pg_students': int(r['pg_students'] or 0),
                'courses': int(r['courses'] or 0),
                'marks': int(r['marks'] or 0),
                't_locked': int(r['t_locked'] or 0),
                'hod_app': int(r['hod_app'] or 0),
                'deanpgs_app': int(r['deanpgs_app'] or 0),
                'coe_app': int(r['coe_app'] or 0),
                'reg_app': int(r['reg_app'] or 0),
                'absent_cnt': int(r['absent_cnt'] or 0),
            }
            for r in college_rows
        ],
        'dept_table': [
            {
                'college_name': r['college_name'],
                'dept_name': r['dept_name'],
                'total_students': int(r['total_students'] or 0),
                'ug_students': int(r['ug_students'] or 0),
                'pg_students': int(r['pg_students'] or 0),
                'courses': int(r['courses'] or 0),
                'marks': int(r['marks'] or 0),
                't_locked': int(r['t_locked'] or 0),
                'hod_app': int(r['hod_app'] or 0),
                'deanpgs_app': int(r['deanpgs_app'] or 0),
                'coe_app': int(r['coe_app'] or 0),
                'reg_app': int(r['reg_app'] or 0),
                'absent_cnt': int(r['absent_cnt'] or 0),
            }
            for r in dept_rows
        ],
        'course_table': [_fmt_course(r) for r in course_rows],
    }
    data_cache.set(cache_key, payload, ttl=120)
    return payload


@examination_bp.route('/dashboard')
def dashboard():
    sessions = DB.fetch_all("""
        SELECT pk_sessionid AS id, LTRIM(RTRIM(sessionname)) AS name
        FROM SMS_AcademicSession_Mst
        ORDER BY sessionorder DESC, pk_sessionid DESC
    """)
    colleges = DB.fetch_all("""
        SELECT pk_collegeid AS id, LTRIM(RTRIM(collegename)) AS name
        FROM SMS_College_Mst
        ORDER BY collegename
    """)
    degrees = _get_mapped_degrees()
    departments = _get_mapped_departments()

    default_sess_row = DB.fetch_one("""
        SELECT TOP 1 r.fk_sessionid AS sid
        FROM SMS_ResultDMCNotification_Mst r
        JOIN SMS_AcademicSession_Mst s ON r.fk_sessionid = s.pk_sessionid
        GROUP BY r.fk_sessionid, s.sessionorder
        HAVING COUNT(*) >= 100
        ORDER BY s.sessionorder DESC
    """)
    default_session = int(default_sess_row['sid']) if default_sess_row else (int(sessions[0]['id']) if sessions else 0)
    return render_template(
        'examination/dashboard.html',
        sessions=sessions,
        colleges=colleges,
        degrees=degrees,
        departments=departments,
        default_session=default_session,
    )


@examination_bp.route('/api/dashboard_cascade')
def api_dashboard_cascade():
    """Exact live College -> Degree -> Department (SMS_BranchMst) cascade."""
    college_id = safe_int(request.args.get('college_id'), 0)
    degree_id = safe_int(request.args.get('degree_id'), 0)
    stream = safe_str(request.args.get('stream'), 10).upper()
    if stream not in ('UG', 'PG'):
        stream = ''
    return jsonify({
        'degrees': _get_mapped_degrees(college_id=college_id, stream=stream),
        'departments': _get_mapped_departments(college_id=college_id, degree_id=degree_id, stream=stream),
    })


@examination_bp.route('/api/dashboard_stats')
def api_dashboard_stats():
    f = _build_filters(request.args)
    return jsonify(_compute_exam_dashboard_data(f))


@examination_bp.route('/api/dashboard_export')
def api_dashboard_export():
    f = _build_filters(request.args)
    report = safe_str(request.args.get('report') or 'college', 20).lower()
    fmt = safe_str(request.args.get('format') or 'pdf', 10).lower()
    data = _compute_exam_dashboard_data(f)

    sess_lbl = 'All Sessions'
    if f['session_id']:
        srow = DB.fetch_one("SELECT LTRIM(RTRIM(sessionname)) AS n FROM SMS_AcademicSession_Mst WHERE pk_sessionid = ?", [f['session_id']])
        if srow:
            sess_lbl = srow['n']
    col_lbl = 'All Colleges'
    if f['college_id']:
        crow = DB.fetch_one("SELECT LTRIM(RTRIM(collegename)) AS n FROM SMS_College_Mst WHERE pk_collegeid = ?", [f['college_id']])
        if crow:
            col_lbl = crow['n']
    dept_lbl = 'All Departments'
    if f['dept_id']:
        drow = DB.fetch_one("SELECT LTRIM(RTRIM(Branchname)) AS n FROM SMS_BranchMst WHERE Pk_BranchId = ?", [f['dept_id']])
        if drow:
            dept_lbl = drow['n']
    stream_lbl = {'UG': 'UG / MBA (Teacher->HOD->COE->Registrar)', 'PG': 'PG / PhD (Teacher->HOD->Dean PGS)'}.get(f['stream'], 'All Streams (UG & PG/PhD)')
    meta = [
        ('Academic Session', sess_lbl),
        ('Stream', stream_lbl),
        ('College', col_lbl),
        ('Department', dept_lbl),
    ]

    if report == 'ug_pg':
        title = 'EXAMINATION APPROVAL PIPELINE REPORT — UG/MBA vs PG/PhD (DEGREE WISE)'
        headers = ['S.No.', 'Stream', 'Degree', 'Students', 'Courses', 'Marks', 'T.Locked', 'HOD App.', 'Dean PGS (PG)', 'COE (UG)', 'Reg. (UG)', 'Absent', 'Stage %']
        ratios = [0.04, 0.07, 0.23, 0.06, 0.06, 0.07, 0.07, 0.07, 0.08, 0.07, 0.07, 0.05, 0.06]
        rows = [
            [
                i, r['stream'], r['degree_name'], r['students'], r['courses'], r['marks'],
                r['t_locked'], r['hod_app'],
                r['deanpgs_app'] if 'PG' in r['stream'] else '-',
                r['coe_app'] if 'UG' in r['stream'] else '-',
                r['reg_app'] if 'UG' in r['stream'] else '-',
                r['absent_cnt'], f"{r['stage_pct']}%",
            ]
            for i, r in enumerate(data['degree_table'], 1)
        ]
        fname = f"Exam_UG_PG_Pipeline_{sess_lbl.replace(' ', '_')}"
    elif report == 'department':
        title = 'EXAMINATION SUMMARY REPORT — DEPARTMENT WISE STUDENTS & APPROVAL STATUS'
        headers = ['S.No.', 'College', 'Department', 'Total Stu.', 'UG Stu.', 'PG/PhD Stu.', 'Courses', 'Marks', 'HOD App.', 'Dean PGS', 'COE App.', 'Reg. App.', 'Absent']
        ratios = [0.03, 0.17, 0.18, 0.06, 0.05, 0.06, 0.06, 0.07, 0.06, 0.07, 0.06, 0.07, 0.06]
        rows = [
            [
                i, r['college_name'], r['dept_name'], r['total_students'], r['ug_students'], r['pg_students'],
                r['courses'], r['marks'], r['hod_app'], r['deanpgs_app'],
                r['coe_app'], r['reg_app'], r['absent_cnt'],
            ]
            for i, r in enumerate(data['dept_table'], 1)
        ]
        fname = f"Exam_Department_Summary_{sess_lbl.replace(' ', '_')}"
    elif report == 'course':
        title = 'EXAMINATION COURSE-WISE STUDENT COUNTS & APPROVAL PIPELINE REPORT'
        headers = ['S.No.', 'Code', 'Course Name', 'Stream', 'College', 'Department', 'Students', 'Marks', 'HOD', 'Dean PGS', 'COE', 'Reg.', 'Pipeline Status']
        ratios = [0.03, 0.07, 0.17, 0.06, 0.13, 0.12, 0.05, 0.05, 0.05, 0.06, 0.05, 0.05, 0.11]
        rows = [
            [
                i, r['course_code'], r['course_name'], r['stream'], r['college_name'], r['dept_name'],
                r['students'], r['marks'], r['hod_app'],
                r['deanpgs_app'] if 'PG' in r['stream'] else '-',
                r['coe_app'] if 'UG' in r['stream'] else '-',
                r['reg_app'] if 'UG' in r['stream'] else '-',
                r['stage'],
            ]
            for i, r in enumerate(data['course_table'], 1)
        ]
        fname = f"Exam_Course_Wise_Students_{sess_lbl.replace(' ', '_')}"
    else:
        title = 'EXAMINATION SUMMARY REPORT — COLLEGE WISE UG & PG/PhD APPROVAL STATUS'
        headers = ['S.No.', 'College', 'Total Stu.', 'UG Stu.', 'PG/PhD Stu.', 'Courses', 'Marks', 'HOD App.', 'Dean PGS', 'COE App.', 'Reg. App.', 'Absent']
        ratios = [0.04, 0.28, 0.07, 0.06, 0.07, 0.06, 0.07, 0.07, 0.07, 0.07, 0.07, 0.07]
        rows = [
            [
                i, r['college_name'], r['total_students'], r['ug_students'], r['pg_students'],
                r['courses'], r['marks'], r['hod_app'], r['deanpgs_app'],
                r['coe_app'], r['reg_app'], r['absent_cnt'],
            ]
            for i, r in enumerate(data['college_table'], 1)
        ]
        fname = f"Exam_College_Summary_{sess_lbl.replace(' ', '_')}"

    if fmt == 'excel':
        wb = Workbook()
        ws = wb.active
        ws.title = report.upper()[:30]
        ws.append([title])
        ws.merge_cells(start_row=1, start_column=1, end_row=1, end_column=len(headers))
        ws['A1'].font = Font(bold=True, size=12, color='1B3A5C')
        ws['A1'].alignment = Alignment(horizontal='center')
        ws.append([f"{k}: {v}" for k, v in meta] + [f"Generated: {datetime.now().strftime('%d/%m/%Y %H:%M')}"])
        ws.append([])
        ws.append([safe_excel_cell(h) for h in headers])
        hdr_fill = PatternFill(start_color='DCE8F5', end_color='DCE8F5', fill_type='solid')
        hdr_font = Font(bold=True, color='1B3A5C', size=10)
        for col_idx in range(1, len(headers) + 1):
            cell = ws.cell(row=4, column=col_idx)
            cell.fill = hdr_fill
            cell.font = hdr_font
            cell.alignment = Alignment(horizontal='center', vertical='center')
        for r in rows:
            ws.append([safe_excel_cell(v) for v in r])
        for idx, col in enumerate(ws.columns, 1):
            max_len = max((len(str(c.value or '')) for c in col[3:]), default=8)
            ws.column_dimensions[get_column_letter(idx)].width = min(max(max_len + 3, 10), 42)
        buf = io.BytesIO()
        wb.save(buf)
        buf.seek(0)
        resp = make_response(buf.getvalue())
        resp.headers['Content-Type'] = 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet'
        resp.headers['Content-Disposition'] = f'attachment; filename="{fname}.xlsx"'
        return resp

    pdf_buf = generate_crystal_pdf(
        title=title,
        subtitle=f"UG/MBA Flow: Teacher -> HOD -> COE -> Registrar  |  PG/PhD Flow: Teacher -> HOD -> Dean PGS  |  Generated: {datetime.now().strftime('%d/%m/%Y')}",
        filters_meta=meta,
        headers=headers,
        rows=[[str(x) for x in r] for r in rows] or [['-'] + ['No records found.'] + ['-'] * (len(headers) - 2)],
        landscape_mode=True,
        page_size='A4',
        col_width_ratios=ratios,
        signature_labels=['Prepared By', 'Dean PGS / COE', 'Registrar'],
    )
    resp = make_response(pdf_buf.getvalue())
    resp.headers['Content-Type'] = 'application/pdf'
    resp.headers['Content-Disposition'] = f'inline; filename="{fname}.pdf"'
    return resp
