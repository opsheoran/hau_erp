import io
from datetime import datetime
from flask import render_template, request, jsonify, make_response
from openpyxl import Workbook
from openpyxl.styles import Font, PatternFill, Alignment
from openpyxl.utils import get_column_letter
from app.blueprints.examination import examination_bp
from app.blueprints.examination.dashboard import _get_mapped_degrees, _get_mapped_departments
from app.cache import data_cache
from app.db import DB
from app.report_engine import generate_crystal_pdf
from app.security import safe_int, safe_str, safe_excel_cell

# Program level classification directly from SMS_DegreeType_Mst / SMS_Degree_Mst
PROG_LEVEL_SQL = """
CASE
    WHEN dg.fk_degreetypeid = 3 THEN 'UG'
    WHEN dg.fk_degreetypeid = 2 THEN 'PG'
    WHEN dg.fk_degreetypeid = 4 THEN 'Ph.D'
    ELSE 'Diploma/Cert'
END
"""

# Exact NIRF Category bucket classification verified against all SMS_Category_Mst rows
NIRF_CAT_SQL = """
CASE
    WHEN UPPER(ISNULL(cat.category,'')) LIKE '%FOREIGN%' OR ISNULL(cs.fk_CountryID, 1) <> 1 THEN 'Foreign'
    WHEN UPPER(ISNULL(cat.category,'')) LIKE '%SCHEDULED TRIBE%' OR UPPER(LTRIM(RTRIM(ISNULL(cat.category,'')))) = 'ST' THEN 'ST'
    WHEN UPPER(ISNULL(cat.category,'')) LIKE '%SCHEDULED CASTE%' OR UPPER(ISNULL(cat.category,'')) LIKE '%DEPRIVED SC%'
         OR UPPER(ISNULL(cat.category,'')) LIKE 'SC/%' OR UPPER(LTRIM(RTRIM(ISNULL(cat.category,'')))) IN ('SC','SCA') THEN 'SC'
    WHEN UPPER(ISNULL(cat.category,'')) LIKE '%OBC%' OR UPPER(ISNULL(cat.category,'')) LIKE '%BACKWARD%'
         OR UPPER(LTRIM(RTRIM(ISNULL(cat.category,'')))) IN ('BC','BCA','BCB','BCC','BCD','SBC') THEN 'OBC'
    WHEN UPPER(ISNULL(cat.category,'')) LIKE '%EWS%' OR UPPER(ISNULL(cat.category,'')) LIKE '%EBP%'
         OR UPPER(ISNULL(cat.category,'')) LIKE '%WAIVER%' THEN 'EWS'
    ELSE 'General'
END
"""

# Exact NIRF Region Diversity (RD) classification (Haryana pk_StateID = 5; India fk_CountryID = 1)
NIRF_GEO_SQL = """
CASE
    WHEN UPPER(ISNULL(cat.category,'')) LIKE '%FOREIGN%' OR (cs.fk_CountryID IS NOT NULL AND cs.fk_CountryID <> 1) THEN 'Outside Country'
    WHEN st.fk_stateid = 5 OR UPPER(LTRIM(RTRIM(ISNULL(cs.Description,'')))) = 'HARYANA' THEN 'Within State'
    WHEN st.fk_stateid IS NOT NULL THEN 'Outside State'
    ELSE 'Within State'
END
"""

DEPT_NAME_SQL = "COALESCE(NULLIF(LTRIM(RTRIM(b.Branchname)), ''), 'General / No Specialization (UG)')"

PWD_COND_SQL = "(ISNULL(st.isPhysicalHandicapped, 0) = 1 OR UPPER(ISNULL(cat.category,'')) LIKE '%HANDICAPPED%')"


def _parse_nirf_filters(args):
    session_id = safe_int(args.get('session_id'), 0)
    college_id = safe_int(args.get('college_id'), 0)
    degree_id = safe_int(args.get('degree_id'), 0)
    raw_dept = str(args.get('dept_id') or '').strip()
    dept_id = -1 if raw_dept == '-1' else safe_int(raw_dept, 0)
    level = safe_str(args.get('level'), 15)
    if level not in ('UG', 'PG', 'Ph.D', 'Diploma/Cert'):
        level = ''
    gender = safe_str(args.get('gender'), 4).upper()
    if gender not in ('M', 'F'):
        gender = ''
    q = safe_str(args.get('q'), 80)
    return {
        'session_id': session_id,
        'college_id': college_id,
        'degree_id': degree_id,
        'dept_id': dept_id,
        'level': level,
        'gender': gender,
        'q': q,
    }


def _common_student_filters(f, alias='st', dg_alias='dg'):
    where = [f"ISNULL({alias}.IsRegCancel, 0) = 0"]
    params = []
    if f['college_id']:
        where.append(f"{alias}.fk_collegeid = ?")
        params.append(f['college_id'])
    if f['degree_id']:
        where.append(f"{alias}.fk_degreeid = ?")
        params.append(f['degree_id'])
    if f['dept_id'] == -1:
        where.append(f"{alias}.fk_branchid IS NULL")
    elif f['dept_id']:
        where.append(f"{alias}.fk_branchid = ?")
        params.append(f['dept_id'])
    if f['level'] == 'UG':
        where.append(f"{dg_alias}.fk_degreetypeid = 3")
    elif f['level'] == 'PG':
        where.append(f"{dg_alias}.fk_degreetypeid = 2")
    elif f['level'] == 'Ph.D':
        where.append(f"{dg_alias}.fk_degreetypeid = 4")
    elif f['level'] == 'Diploma/Cert':
        where.append(f"ISNULL({dg_alias}.fk_degreetypeid, 0) NOT IN (2, 3, 4)")
    if f['q']:
        where.append(f"({alias}.fullname LIKE ? OR {alias}.AdmissionNo LIKE ? OR {alias}.enrollmentno LIKE ? OR {alias}.fname LIKE ?)")
        lk = f"%{f['q']}%"
        params.extend([lk, lk, lk, lk])
    return where, params


# Official Degree Completed subquery: deduplicates per student using latest official SMS_StudentDegreeComplete_Mst record
# and falls back to SMS_Student_Mst.isdgcompleted = 1 for any historical completed rows.
COMPLETED_CTE = """
WITH CompStudents AS (
    SELECT
        st.pk_sid,
        LTRIM(RTRIM(ISNULL(st.AdmissionNo, ''))) AS admission_no,
        LTRIM(RTRIM(ISNULL(st.enrollmentno, ''))) AS enrollment_no,
        LTRIM(RTRIM(ISNULL(st.fullname, ''))) AS student_name,
        LTRIM(RTRIM(ISNULL(st.fname, ''))) AS father_name,
        UPPER(LTRIM(RTRIM(ISNULL(st.gender, '')))) AS gender,
        st.fk_collegeid,
        st.fk_degreeid,
        st.fk_branchid,
        st.fk_adm_session,
        st.fk_catid,
        st.fk_stateid,
        st.isPhysicalHandicapped,
        COALESCE(sdc.comp_session_id, st.fk_curr_session) AS comp_session_id,
        COALESCE(sdc.comp_date, st.dgcompleteddate) AS comp_date
    FROM SMS_Student_Mst st
    LEFT JOIN (
        SELECT
            d.Fk_Sid,
            MAX(m.fk_SessionId) AS comp_session_id,
            MAX(m.DegreeCompleteDate) AS comp_date
        FROM SMS_StudentDegreeComplete_Dtl d
        INNER JOIN SMS_StudentDegreeComplete_Mst m ON d.FK_SDCId = m.PK_SDCId
        GROUP BY d.Fk_Sid
    ) sdc ON st.pk_sid = sdc.Fk_Sid
    WHERE ISNULL(st.IsRegCancel, 0) = 0
      AND (ISNULL(st.isdgcompleted, 0) = 1 OR sdc.Fk_Sid IS NOT NULL)
)
"""


def _compute_nirf_data(f, include_all_names=False):
    cache_key = (
        'nirf_dash_v2',
        f['session_id'], f['college_id'], f['degree_id'],
        f['dept_id'], f['level'], f.get('gender', ''), f['q'], include_all_names,
    )
    cached, hit = data_cache.get(cache_key)
    if hit:
        return cached

    # Filters on CompStudents (alias st)
    c_where = ["1=1"]
    c_params = []
    if f['session_id']:
        c_where.append("st.comp_session_id = ?")
        c_params.append(f['session_id'])
    if f['college_id']:
        c_where.append("st.fk_collegeid = ?")
        c_params.append(f['college_id'])
    if f['degree_id']:
        c_where.append("st.fk_degreeid = ?")
        c_params.append(f['degree_id'])
    if f['dept_id'] == -1:
        c_where.append("st.fk_branchid IS NULL")
    elif f['dept_id']:
        c_where.append("st.fk_branchid = ?")
        c_params.append(f['dept_id'])
    if f['level'] == 'UG':
        c_where.append("dg.fk_degreetypeid = 3")
    elif f['level'] == 'PG':
        c_where.append("dg.fk_degreetypeid = 2")
    elif f['level'] == 'Ph.D':
        c_where.append("dg.fk_degreetypeid = 4")
    elif f['level'] == 'Diploma/Cert':
        c_where.append("ISNULL(dg.fk_degreetypeid, 0) NOT IN (2, 3, 4)")
    if f.get('gender') in ('M', 'F'):
        c_where.append("st.gender = ?")
        c_params.append(f['gender'])
    if f['q']:
        c_where.append("(st.student_name LIKE ? OR st.admission_no LIKE ? OR st.enrollment_no LIKE ? OR st.father_name LIKE ?)")
        lk = f"%{f['q']}%"
        c_params.extend([lk, lk, lk, lk])
    cw_sql = " AND ".join(c_where)

    COMP_JOINS = """
        INNER JOIN SMS_Degree_Mst dg ON st.fk_degreeid = dg.pk_degreeid
        INNER JOIN SMS_College_Mst col ON st.fk_collegeid = col.pk_collegeid
        LEFT JOIN SMS_BranchMst b ON st.fk_branchid = b.Pk_BranchId
        LEFT JOIN SMS_Category_Mst cat ON st.fk_catid = cat.pk_catid
        LEFT JOIN Common_State_mst cs ON st.fk_stateid = cs.pk_StateID
        LEFT JOIN SMS_AcademicSession_Mst adm_s ON st.fk_adm_session = adm_s.pk_sessionid
        LEFT JOIN SMS_AcademicSession_Mst cmp_s ON st.comp_session_id = cmp_s.pk_sessionid
    """

    # Filters on Active Enrolled Students (non-cancelled, not yet degree-completed)
    a_where, a_params = _common_student_filters(f, 'st', 'dg')
    a_where.append("ISNULL(st.isdgcompleted, 0) = 0")
    aw_sql = " AND ".join(a_where)

    # 1. Completed University-wide Program Level Matrix
    comp_prog_rows = DB.fetch_all(f"""
        {COMPLETED_CTE}
        SELECT
            {PROG_LEVEL_SQL} AS prog_level,
            COUNT(*) AS total,
            SUM(CASE WHEN st.gender = 'M' THEN 1 ELSE 0 END) AS male,
            SUM(CASE WHEN st.gender = 'F' THEN 1 ELSE 0 END) AS female,
            SUM(CASE WHEN ({NIRF_GEO_SQL}) = 'Within State' THEN 1 ELSE 0 END) AS within_state,
            SUM(CASE WHEN ({NIRF_GEO_SQL}) = 'Outside State' THEN 1 ELSE 0 END) AS outside_state,
            SUM(CASE WHEN ({NIRF_GEO_SQL}) = 'Outside Country' THEN 1 ELSE 0 END) AS outside_country,
            SUM(CASE WHEN ({NIRF_CAT_SQL}) = 'SC' THEN 1 ELSE 0 END) AS sc,
            SUM(CASE WHEN ({NIRF_CAT_SQL}) = 'ST' THEN 1 ELSE 0 END) AS st_cnt,
            SUM(CASE WHEN ({NIRF_CAT_SQL}) = 'OBC' THEN 1 ELSE 0 END) AS obc,
            SUM(CASE WHEN ({NIRF_CAT_SQL}) = 'EWS' THEN 1 ELSE 0 END) AS ews,
            SUM(CASE WHEN ({NIRF_CAT_SQL}) = 'Foreign' THEN 1 ELSE 0 END) AS foreign_cnt,
            SUM(CASE WHEN ({NIRF_CAT_SQL}) = 'General' THEN 1 ELSE 0 END) AS general_cnt,
            SUM(CASE WHEN {PWD_COND_SQL} THEN 1 ELSE 0 END) AS pwd
        FROM CompStudents st
        {COMP_JOINS}
        WHERE {cw_sql}
        GROUP BY {PROG_LEVEL_SQL}
    """, c_params)

    # 2. Active Enrolled Students Matrix (NIRF Actual Student Strength)
    act_prog_rows = DB.fetch_all(f"""
        SELECT
            {PROG_LEVEL_SQL} AS prog_level,
            COUNT(*) AS total,
            SUM(CASE WHEN UPPER(LTRIM(RTRIM(ISNULL(st.gender,'')))) = 'M' THEN 1 ELSE 0 END) AS male,
            SUM(CASE WHEN UPPER(LTRIM(RTRIM(ISNULL(st.gender,'')))) = 'F' THEN 1 ELSE 0 END) AS female,
            SUM(CASE WHEN ({NIRF_GEO_SQL}) = 'Within State' THEN 1 ELSE 0 END) AS within_state,
            SUM(CASE WHEN ({NIRF_GEO_SQL}) = 'Outside State' THEN 1 ELSE 0 END) AS outside_state,
            SUM(CASE WHEN ({NIRF_GEO_SQL}) = 'Outside Country' THEN 1 ELSE 0 END) AS outside_country,
            SUM(CASE WHEN ({NIRF_CAT_SQL}) = 'SC' THEN 1 ELSE 0 END) AS sc,
            SUM(CASE WHEN ({NIRF_CAT_SQL}) = 'ST' THEN 1 ELSE 0 END) AS st_cnt,
            SUM(CASE WHEN ({NIRF_CAT_SQL}) = 'OBC' THEN 1 ELSE 0 END) AS obc,
            SUM(CASE WHEN ({NIRF_CAT_SQL}) = 'EWS' THEN 1 ELSE 0 END) AS ews,
            SUM(CASE WHEN ({NIRF_CAT_SQL}) = 'Foreign' THEN 1 ELSE 0 END) AS foreign_cnt,
            SUM(CASE WHEN ({NIRF_CAT_SQL}) = 'General' THEN 1 ELSE 0 END) AS general_cnt,
            SUM(CASE WHEN {PWD_COND_SQL} THEN 1 ELSE 0 END) AS pwd
        FROM SMS_Student_Mst st
        INNER JOIN SMS_Degree_Mst dg ON st.fk_degreeid = dg.pk_degreeid
        LEFT JOIN SMS_Category_Mst cat ON st.fk_catid = cat.pk_catid
        LEFT JOIN Common_State_mst cs ON st.fk_stateid = cs.pk_StateID
        WHERE {aw_sql}
        GROUP BY {PROG_LEVEL_SQL}
    """, a_params)

    # 3. Sanctioned Intake from SMS_Clg_DegreeSeat_dtl (for selected session or latest session with seats)
    seat_sess = f['session_id']
    if not seat_sess:
        sr = DB.fetch_one("""
            SELECT TOP 1 sd.fk_sessionid AS sid
            FROM SMS_Clg_DegreeSeat_dtl sd
            JOIN SMS_AcademicSession_Mst s ON sd.fk_sessionid = s.pk_sessionid
            GROUP BY sd.fk_sessionid, s.sessionorder
            ORDER BY s.sessionorder DESC
        """)
        seat_sess = int(sr['sid']) if sr else 0
    s_where = ["1=1"]
    s_params = []
    if seat_sess:
        s_where.append("sd.fk_sessionid = ?")
        s_params.append(seat_sess)
    if f['college_id']:
        s_where.append("sd.fk_collegeid = ?")
        s_params.append(f['college_id'])
    if f['degree_id']:
        s_where.append("sd.fk_degreeid = ?")
        s_params.append(f['degree_id'])
    if f['dept_id']:
        s_where.append("sd.fk_branchid = ?")
        s_params.append(f['dept_id'])
    seat_rows = DB.fetch_all(f"""
        SELECT {PROG_LEVEL_SQL} AS prog_level, SUM(ISNULL(sd.totseat, 0)) AS intake
        FROM SMS_Clg_DegreeSeat_dtl sd
        INNER JOIN SMS_Degree_Mst dg ON sd.fk_degreeid = dg.pk_degreeid
        WHERE {' AND '.join(s_where)}
        GROUP BY {PROG_LEVEL_SQL}
    """, s_params)
    seat_map = {r['prog_level']: int(r['intake'] or 0) for r in seat_rows}

    # Combine University Program Matrix (UG, PG, Ph.D, Diploma/Cert)
    comp_map = {r['prog_level']: r for r in comp_prog_rows}
    act_map = {r['prog_level']: r for r in act_prog_rows}
    prog_order = ['UG', 'PG', 'Ph.D', 'Diploma/Cert']
    univ_matrix = []
    for pl in prog_order:
        cr = comp_map.get(pl) or {}
        ar = act_map.get(pl) or {}
        intake = seat_map.get(pl, 0)
        if not cr and not ar and not intake:
            continue
        act_tot = int(ar.get('total') or 0)
        comp_tot = int(cr.get('total') or 0)
        univ_matrix.append({
            'prog_level': pl,
            'intake': intake,
            'active_total': act_tot,
            'active_male': int(ar.get('male') or 0),
            'active_female': int(ar.get('female') or 0),
            'active_female_pct': round((int(ar.get('female') or 0) / act_tot) * 100, 1) if act_tot else 0.0,
            'within_state': int(ar.get('within_state') or 0),
            'outside_state': int(ar.get('outside_state') or 0),
            'outside_country': int(ar.get('outside_country') or 0),
            'sc': int(ar.get('sc') or 0),
            'st': int(ar.get('st_cnt') or 0),
            'obc': int(ar.get('obc') or 0),
            'ews': int(ar.get('ews') or 0),
            'pwd': int(ar.get('pwd') or 0),
            'comp_total': comp_tot,
            'comp_male': int(cr.get('male') or 0),
            'comp_female': int(cr.get('female') or 0),
            'comp_female_pct': round((int(cr.get('female') or 0) / comp_tot) * 100, 1) if comp_tot else 0.0,
        })

    # Totals for KPI cards
    tot_comp = sum(int(r.get('total') or 0) for r in comp_prog_rows)
    tot_comp_ug = int((comp_map.get('UG') or {}).get('total') or 0)
    tot_comp_pg = int((comp_map.get('PG') or {}).get('total') or 0)
    tot_comp_phd = int((comp_map.get('Ph.D') or {}).get('total') or 0)
    tot_comp_f = sum(int(r.get('female') or 0) for r in comp_prog_rows)
    tot_comp_m = sum(int(r.get('male') or 0) for r in comp_prog_rows)

    tot_act = sum(int(r.get('total') or 0) for r in act_prog_rows)
    tot_act_f = sum(int(r.get('female') or 0) for r in act_prog_rows)
    tot_act_m = sum(int(r.get('male') or 0) for r in act_prog_rows)
    tot_act_phd = int((act_map.get('Ph.D') or {}).get('total') or 0)
    tot_in_state = sum(int(r.get('within_state') or 0) for r in act_prog_rows)
    tot_out_state = sum(int(r.get('outside_state') or 0) for r in act_prog_rows)
    tot_out_ctry = sum(int(r.get('outside_country') or 0) for r in act_prog_rows)
    tot_sc = sum(int(r.get('sc') or 0) for r in act_prog_rows)
    tot_st = sum(int(r.get('st_cnt') or 0) for r in act_prog_rows)
    tot_obc = sum(int(r.get('obc') or 0) for r in act_prog_rows)
    tot_ews = sum(int(r.get('ews') or 0) for r in act_prog_rows)
    tot_gen = sum(int(r.get('general_cnt') or 0) for r in act_prog_rows)
    tot_for = sum(int(r.get('foreign_cnt') or 0) for r in act_prog_rows)
    tot_pwd = sum(int(r.get('pwd') or 0) for r in act_prog_rows)
    tot_intake = sum(seat_map.values())

    # 4. Session-wise Degree Completed Trend (all sessions — ignores session filter for multi-year NIRF trend)
    t_where = ["1=1"]
    t_params = []
    if f['college_id']:
        t_where.append("st.fk_collegeid = ?")
        t_params.append(f['college_id'])
    if f['degree_id']:
        t_where.append("st.fk_degreeid = ?")
        t_params.append(f['degree_id'])
    if f['dept_id']:
        t_where.append("st.fk_branchid = ?")
        t_params.append(f['dept_id'])
    sess_trend = DB.fetch_all(f"""
        {COMPLETED_CTE}
        SELECT TOP 8
            LTRIM(RTRIM(ISNULL(cmp_s.sessionname, 'Unknown'))) AS sess_name,
            ISNULL(cmp_s.sessionorder, 0) AS ord,
            SUM(CASE WHEN dg.fk_degreetypeid = 3 THEN 1 ELSE 0 END) AS ug,
            SUM(CASE WHEN dg.fk_degreetypeid = 2 THEN 1 ELSE 0 END) AS pg,
            SUM(CASE WHEN dg.fk_degreetypeid = 4 THEN 1 ELSE 0 END) AS phd,
            COUNT(*) AS total
        FROM CompStudents st
        INNER JOIN SMS_Degree_Mst dg ON st.fk_degreeid = dg.pk_degreeid
        LEFT JOIN SMS_AcademicSession_Mst cmp_s ON st.comp_session_id = cmp_s.pk_sessionid
        WHERE {' AND '.join(t_where)} AND cmp_s.sessionname IS NOT NULL
        GROUP BY cmp_s.pk_sessionid, cmp_s.sessionname, cmp_s.sessionorder
        ORDER BY cmp_s.sessionorder DESC
    """, t_params)
    sess_trend = list(reversed(sess_trend))

    # 5. College-wise Degree Completed & NIRF Breakdown
    col_comp = DB.fetch_all(f"""
        {COMPLETED_CTE}
        SELECT
            col.pk_collegeid,
            LTRIM(RTRIM(col.collegename)) AS college_name,
            COUNT(*) AS total_comp,
            SUM(CASE WHEN dg.fk_degreetypeid = 3 THEN 1 ELSE 0 END) AS ug_comp,
            SUM(CASE WHEN dg.fk_degreetypeid = 2 THEN 1 ELSE 0 END) AS pg_comp,
            SUM(CASE WHEN dg.fk_degreetypeid = 4 THEN 1 ELSE 0 END) AS phd_comp,
            SUM(CASE WHEN st.gender = 'M' THEN 1 ELSE 0 END) AS male,
            SUM(CASE WHEN st.gender = 'F' THEN 1 ELSE 0 END) AS female,
            SUM(CASE WHEN ({NIRF_GEO_SQL}) = 'Outside State' THEN 1 ELSE 0 END) AS outside_state,
            SUM(CASE WHEN ({NIRF_GEO_SQL}) = 'Outside Country' THEN 1 ELSE 0 END) AS outside_country,
            SUM(CASE WHEN ({NIRF_CAT_SQL}) IN ('SC','ST') THEN 1 ELSE 0 END) AS sc_st,
            SUM(CASE WHEN ({NIRF_CAT_SQL}) = 'OBC' THEN 1 ELSE 0 END) AS obc,
            SUM(CASE WHEN ({NIRF_CAT_SQL}) = 'EWS' THEN 1 ELSE 0 END) AS ews,
            SUM(CASE WHEN {PWD_COND_SQL} THEN 1 ELSE 0 END) AS pwd
        FROM CompStudents st
        {COMP_JOINS}
        WHERE {cw_sql}
        GROUP BY col.pk_collegeid, col.collegename
        ORDER BY total_comp DESC
    """, c_params)

    col_act_rows = DB.fetch_all(f"""
        SELECT st.fk_collegeid, COUNT(*) AS act_cnt
        FROM SMS_Student_Mst st
        INNER JOIN SMS_Degree_Mst dg ON st.fk_degreeid = dg.pk_degreeid
        WHERE {aw_sql}
        GROUP BY st.fk_collegeid
    """, a_params)
    col_act_map = {int(r['fk_collegeid']): int(r['act_cnt'] or 0) for r in col_act_rows}

    college_table = []
    for r in col_comp:
        tc = int(r['total_comp'] or 0)
        fc = int(r['female'] or 0)
        college_table.append({
            'college_id': int(r['pk_collegeid']),
            'college_name': r['college_name'],
            'total_comp': tc,
            'ug_comp': int(r['ug_comp'] or 0),
            'pg_comp': int(r['pg_comp'] or 0),
            'phd_comp': int(r['phd_comp'] or 0),
            'male': int(r['male'] or 0),
            'female': fc,
            'female_pct': round((fc / tc) * 100, 1) if tc else 0.0,
            'outside_state': int(r['outside_state'] or 0),
            'outside_country': int(r['outside_country'] or 0),
            'sc_st': int(r['sc_st'] or 0),
            'obc': int(r['obc'] or 0),
            'ews': int(r['ews'] or 0),
            'pwd': int(r['pwd'] or 0),
            'active_enrolled': col_act_map.get(int(r['pk_collegeid']), 0),
        })

    # 6. Department-wise Degree Completed & NIRF Breakdown (exact SMS_BranchMst per College)
    dept_comp = DB.fetch_all(f"""
        {COMPLETED_CTE}
        SELECT
            col.pk_collegeid,
            ISNULL(st.fk_branchid, -1) AS dept_id,
            LTRIM(RTRIM(col.collegename)) AS college_name,
            {DEPT_NAME_SQL} AS dept_name,
            COUNT(*) AS total_comp,
            SUM(CASE WHEN dg.fk_degreetypeid = 3 THEN 1 ELSE 0 END) AS ug_comp,
            SUM(CASE WHEN dg.fk_degreetypeid = 2 THEN 1 ELSE 0 END) AS pg_comp,
            SUM(CASE WHEN dg.fk_degreetypeid = 4 THEN 1 ELSE 0 END) AS phd_comp,
            SUM(CASE WHEN st.gender = 'M' THEN 1 ELSE 0 END) AS male,
            SUM(CASE WHEN st.gender = 'F' THEN 1 ELSE 0 END) AS female,
            SUM(CASE WHEN ({NIRF_GEO_SQL}) = 'Outside State' THEN 1 ELSE 0 END) AS outside_state,
            SUM(CASE WHEN ({NIRF_GEO_SQL}) = 'Outside Country' THEN 1 ELSE 0 END) AS outside_country,
            SUM(CASE WHEN ({NIRF_CAT_SQL}) IN ('SC','ST') THEN 1 ELSE 0 END) AS sc_st,
            SUM(CASE WHEN ({NIRF_CAT_SQL}) = 'OBC' THEN 1 ELSE 0 END) AS obc,
            SUM(CASE WHEN ({NIRF_CAT_SQL}) = 'EWS' THEN 1 ELSE 0 END) AS ews
        FROM CompStudents st
        {COMP_JOINS}
        WHERE {cw_sql}
        GROUP BY col.pk_collegeid, col.collegename, ISNULL(st.fk_branchid, -1), {DEPT_NAME_SQL}
        ORDER BY total_comp DESC
    """, c_params)

    dept_table = []
    for r in dept_comp:
        tc = int(r['total_comp'] or 0)
        fc = int(r['female'] or 0)
        dept_table.append({
            'college_id': int(r['pk_collegeid']),
            'dept_id': int(r['dept_id']),
            'college_name': r['college_name'],
            'dept_name': r['dept_name'],
            'total_comp': tc,
            'ug_comp': int(r['ug_comp'] or 0),
            'pg_comp': int(r['pg_comp'] or 0),
            'phd_comp': int(r['phd_comp'] or 0),
            'male': int(r['male'] or 0),
            'female': fc,
            'female_pct': round((fc / tc) * 100, 1) if tc else 0.0,
            'outside_state': int(r['outside_state'] or 0),
            'outside_country': int(r['outside_country'] or 0),
            'sc_st': int(r['sc_st'] or 0),
            'obc': int(r['obc'] or 0),
            'ews': int(r['ews'] or 0),
        })

    # 7. Degree-wise Completed Summary
    deg_comp = DB.fetch_all(f"""
        {COMPLETED_CTE}
        SELECT
            dg.pk_degreeid,
            {PROG_LEVEL_SQL} AS prog_level,
            LTRIM(RTRIM(dg.degreename)) AS degree_name,
            COUNT(*) AS total_comp,
            SUM(CASE WHEN st.gender = 'M' THEN 1 ELSE 0 END) AS male,
            SUM(CASE WHEN st.gender = 'F' THEN 1 ELSE 0 END) AS female,
            SUM(CASE WHEN ({NIRF_GEO_SQL}) = 'Outside State' THEN 1 ELSE 0 END) AS outside_state,
            SUM(CASE WHEN ({NIRF_GEO_SQL}) = 'Outside Country' THEN 1 ELSE 0 END) AS outside_country,
            SUM(CASE WHEN ({NIRF_CAT_SQL}) IN ('SC','ST') THEN 1 ELSE 0 END) AS sc_st,
            SUM(CASE WHEN ({NIRF_CAT_SQL}) = 'OBC' THEN 1 ELSE 0 END) AS obc,
            SUM(CASE WHEN ({NIRF_CAT_SQL}) = 'EWS' THEN 1 ELSE 0 END) AS ews
        FROM CompStudents st
        {COMP_JOINS}
        WHERE {cw_sql}
        GROUP BY {PROG_LEVEL_SQL}, dg.pk_degreeid, dg.degreename
        ORDER BY total_comp DESC
    """, c_params)

    degree_table = [
        {
            'degree_id': int(r['pk_degreeid']),
            'prog_level': r['prog_level'],
            'degree_name': r['degree_name'],
            'total_comp': int(r['total_comp'] or 0),
            'male': int(r['male'] or 0),
            'female': int(r['female'] or 0),
            'female_pct': round((int(r['female'] or 0) / max(1, int(r['total_comp'] or 0))) * 100, 1),
            'outside_state': int(r['outside_state'] or 0),
            'outside_country': int(r['outside_country'] or 0),
            'sc_st': int(r['sc_st'] or 0),
            'obc': int(r['obc'] or 0),
            'ews': int(r['ews'] or 0),
        }
        for r in deg_comp
    ]

    # 8. Degree Completed Students Directory WITH FULL NAMES
    top_clause = "" if include_all_names else "TOP 500"
    stu_rows = DB.fetch_all(f"""
        {COMPLETED_CTE}
        SELECT {top_clause}
            st.admission_no,
            st.enrollment_no,
            st.student_name,
            st.father_name,
            st.gender,
            LTRIM(RTRIM(ISNULL(cat.category, '-'))) AS category,
            LTRIM(RTRIM(ISNULL(cs.Description, '-'))) AS state_name,
            LTRIM(RTRIM(col.collegename)) AS college_name,
            LTRIM(RTRIM(dg.degreename)) AS degree_name,
            {PROG_LEVEL_SQL} AS prog_level,
            {DEPT_NAME_SQL} AS dept_name,
            LTRIM(RTRIM(ISNULL(adm_s.sessionname, '-'))) AS adm_session,
            LTRIM(RTRIM(ISNULL(cmp_s.sessionname, '-'))) AS comp_session,
            CONVERT(varchar, st.comp_date, 103) AS comp_date
        FROM CompStudents st
        {COMP_JOINS}
        WHERE {cw_sql}
        ORDER BY col.collegename, dg.degreename, {DEPT_NAME_SQL}, st.student_name
    """, c_params)

    named_depts = [r for r in dept_table if r['dept_name'] != 'General / No Specialization (UG)']
    dept_chart_src = named_depts[:12] if named_depts else dept_table[:12]

    soc_incl_cnt = tot_sc + tot_st + tot_obc + tot_ews
    payload = {
        'kpi': {
            'total_comp': tot_comp,
            'comp_ug': tot_comp_ug,
            'comp_pg': tot_comp_pg,
            'comp_phd': tot_comp_phd,
            'comp_female': tot_comp_f,
            'comp_male': tot_comp_m,
            'comp_female_pct': round((tot_comp_f / tot_comp) * 100, 1) if tot_comp else 0.0,
            'active_total': tot_act,
            'active_intake': tot_intake,
            'active_female': tot_act_f,
            'active_male': tot_act_m,
            'active_female_pct': round((tot_act_f / tot_act) * 100, 1) if tot_act else 0.0,
            'within_state': tot_in_state,
            'outside_state': tot_out_state,
            'outside_country': tot_out_ctry,
            'outside_pct': round(((tot_out_state + tot_out_ctry) / tot_act) * 100, 1) if tot_act else 0.0,
            'soc_incl_cnt': soc_incl_cnt,
            'soc_incl_pct': round((soc_incl_cnt / tot_act) * 100, 1) if tot_act else 0.0,
            'pwd_cnt': tot_pwd,
            'active_phd': tot_act_phd,
        },
        'sess_trend': {
            'categories': [r['sess_name'] for r in sess_trend],
            'ug': [int(r['ug'] or 0) for r in sess_trend],
            'pg': [int(r['pg'] or 0) for r in sess_trend],
            'phd': [int(r['phd'] or 0) for r in sess_trend],
        },
        'college_chart': {
            'categories': [r['college_name'] for r in college_table[:12]],
            'ug': [r['ug_comp'] for r in college_table[:12]],
            'pg': [r['pg_comp'] for r in college_table[:12]],
            'phd': [r['phd_comp'] for r in college_table[:12]],
        },
        'dept_chart': {
            'categories': [r['dept_name'] for r in dept_chart_src],
            'pg': [r['pg_comp'] for r in dept_chart_src],
            'phd': [r['phd_comp'] for r in dept_chart_src],
        },
        'geo_pie': [
            {'name': 'Within State (Haryana)', 'y': tot_in_state, 'color': '#2563eb'},
            {'name': 'Outside State (Other India)', 'y': tot_out_state, 'color': '#0d9488'},
            {'name': 'Outside Country (Foreign/NRI)', 'y': tot_out_ctry, 'color': '#d97706'},
        ],
        'cat_bar': [
            {'name': 'General / UR', 'y': tot_gen, 'color': '#2563eb'},
            {'name': 'OBC (BC-A/BC-B/OBC)', 'y': tot_obc, 'color': '#0d9488'},
            {'name': 'SC', 'y': tot_sc, 'color': '#7c3aed'},
            {'name': 'EWS / Econ. Backward', 'y': tot_ews, 'color': '#d97706'},
            {'name': 'Foreign / NRI', 'y': tot_for, 'color': '#ec4899'},
            {'name': 'ST', 'y': tot_st, 'color': '#16a34a'},
            {'name': 'PwD (Divyangjan)', 'y': tot_pwd, 'color': '#dc2626'},
        ],
        'intake_vs_grad': {
            'categories': [r['prog_level'] for r in univ_matrix],
            'intake': [r['intake'] for r in univ_matrix],
            'active': [r['active_total'] for r in univ_matrix],
            'completed': [r['comp_total'] for r in univ_matrix],
        },
        'univ_matrix': univ_matrix,
        'college_table': college_table,
        'dept_table': dept_table,
        'degree_table': degree_table,
        'students_list': stu_rows,
        'students_total_count': tot_comp,
    }
    data_cache.set(cache_key, payload, ttl=120)
    return payload


@examination_bp.route('/nirf_dashboard')
def nirf_dashboard():
    # Sessions that have Degree Completion records (plus all sessions)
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
    latest_comp = DB.fetch_one("""
        SELECT TOP 1 m.fk_SessionId AS sid
        FROM SMS_StudentDegreeComplete_Mst m
        INNER JOIN SMS_StudentDegreeComplete_Dtl d ON m.PK_SDCId = d.FK_SDCId
        JOIN SMS_AcademicSession_Mst s ON m.fk_SessionId = s.pk_sessionid
        GROUP BY m.fk_SessionId, s.sessionorder
        HAVING COUNT(*) >= 50
        ORDER BY s.sessionorder DESC
    """)
    default_session = int(latest_comp['sid']) if latest_comp else 0
    return render_template(
        'examination/nirf_dashboard.html',
        sessions=sessions,
        colleges=colleges,
        degrees=degrees,
        departments=departments,
        default_session=default_session,
    )


@examination_bp.route('/api/nirf_stats')
def api_nirf_stats():
    f = _parse_nirf_filters(request.args)
    return jsonify(_compute_nirf_data(f, include_all_names=False))


@examination_bp.route('/api/nirf_students')
def api_nirf_students():
    """Fast drilldown endpoint returning exact list of Degree Completed students for any clicked count."""
    f = _parse_nirf_filters(request.args)
    cache_key = (
        'nirf_stu_drill_v1',
        f['session_id'], f['college_id'], f['degree_id'],
        f['dept_id'], f['level'], f.get('gender', ''), f['q'],
    )
    cached, hit = data_cache.get(cache_key)
    if hit:
        return jsonify(cached)

    c_where = ["1=1"]
    c_params = []
    if f['session_id']:
        c_where.append("st.comp_session_id = ?")
        c_params.append(f['session_id'])
    if f['college_id']:
        c_where.append("st.fk_collegeid = ?")
        c_params.append(f['college_id'])
    if f['degree_id']:
        c_where.append("st.fk_degreeid = ?")
        c_params.append(f['degree_id'])
    if f['dept_id'] == -1:
        c_where.append("st.fk_branchid IS NULL")
    elif f['dept_id']:
        c_where.append("st.fk_branchid = ?")
        c_params.append(f['dept_id'])
    if f['level'] == 'UG':
        c_where.append("dg.fk_degreetypeid = 3")
    elif f['level'] == 'PG':
        c_where.append("dg.fk_degreetypeid = 2")
    elif f['level'] == 'Ph.D':
        c_where.append("dg.fk_degreetypeid = 4")
    elif f['level'] == 'Diploma/Cert':
        c_where.append("ISNULL(dg.fk_degreetypeid, 0) NOT IN (2, 3, 4)")
    if f.get('gender') in ('M', 'F'):
        c_where.append("st.gender = ?")
        c_params.append(f['gender'])
    if f['q']:
        c_where.append("(st.student_name LIKE ? OR st.admission_no LIKE ? OR st.enrollment_no LIKE ? OR st.father_name LIKE ?)")
        lk = f"%{f['q']}%"
        c_params.extend([lk, lk, lk, lk])

    rows = DB.fetch_all(f"""
        {COMPLETED_CTE}
        SELECT
            st.admission_no,
            st.enrollment_no,
            st.student_name,
            st.father_name,
            st.gender,
            LTRIM(RTRIM(ISNULL(cat.category, '-'))) AS category,
            LTRIM(RTRIM(ISNULL(cs.Description, '-'))) AS state_name,
            LTRIM(RTRIM(col.collegename)) AS college_name,
            LTRIM(RTRIM(dg.degreename)) AS degree_name,
            {PROG_LEVEL_SQL} AS prog_level,
            {DEPT_NAME_SQL} AS dept_name,
            LTRIM(RTRIM(ISNULL(adm_s.sessionname, '-'))) AS adm_session,
            LTRIM(RTRIM(ISNULL(cmp_s.sessionname, '-'))) AS comp_session,
            CONVERT(varchar, st.comp_date, 103) AS comp_date
        FROM CompStudents st
        INNER JOIN SMS_Degree_Mst dg ON st.fk_degreeid = dg.pk_degreeid
        INNER JOIN SMS_College_Mst col ON st.fk_collegeid = col.pk_collegeid
        LEFT JOIN SMS_BranchMst b ON st.fk_branchid = b.Pk_BranchId
        LEFT JOIN SMS_Category_Mst cat ON st.fk_catid = cat.pk_catid
        LEFT JOIN Common_State_mst cs ON st.fk_stateid = cs.pk_StateID
        LEFT JOIN SMS_AcademicSession_Mst adm_s ON st.fk_adm_session = adm_s.pk_sessionid
        LEFT JOIN SMS_AcademicSession_Mst cmp_s ON st.comp_session_id = cmp_s.pk_sessionid
        WHERE {' AND '.join(c_where)}
        ORDER BY col.collegename, dg.degreename, {DEPT_NAME_SQL}, st.student_name
    """, c_params)
    res = {'total': len(rows), 'students': rows}
    data_cache.set(cache_key, res, ttl=120)
    return jsonify(res)


@examination_bp.route('/api/nirf_export')
def api_nirf_export():
    f = _parse_nirf_filters(request.args)
    report = safe_str(request.args.get('report') or 'university', 20).lower()
    fmt = safe_str(request.args.get('format') or 'pdf', 10).lower()
    data = _compute_nirf_data(f, include_all_names=(report == 'students'))

    sess_lbl = 'All Sessions (Cumulative)'
    if f['session_id']:
        sr = DB.fetch_one("SELECT LTRIM(RTRIM(sessionname)) AS n FROM SMS_AcademicSession_Mst WHERE pk_sessionid = ?", [f['session_id']])
        if sr:
            sess_lbl = sr['n']
    col_lbl = 'University as a Whole (All Colleges)'
    if f['college_id']:
        cr = DB.fetch_one("SELECT LTRIM(RTRIM(collegename)) AS n FROM SMS_College_Mst WHERE pk_collegeid = ?", [f['college_id']])
        if cr:
            col_lbl = cr['n']
    dept_lbl = 'All Departments'
    if f['dept_id'] == -1:
        dept_lbl = 'General / No Specialization (UG)'
    elif f['dept_id']:
        dr = DB.fetch_one("SELECT LTRIM(RTRIM(Branchname)) AS n FROM SMS_BranchMst WHERE Pk_BranchId = ?", [f['dept_id']])
        if dr:
            dept_lbl = dr['n']

    meta = [
        ('Completion Session', sess_lbl),
        ('Program Level', f['level'] or 'All Programs (UG / PG / Ph.D)'),
        ('College', col_lbl),
        ('Department', dept_lbl),
    ]
    if f.get('gender'):
        meta.append(('Gender', 'Male' if f['gender'] == 'M' else 'Female'))

    if report == 'college':
        title = 'NIRF & DEGREE COMPLETED REPORT — COLLEGE WISE SUMMARY'
        headers = ['S.No.', 'College', 'Completed', 'UG', 'PG', 'Ph.D', 'Male', 'Female', 'Female %', 'Out State', 'Foreign', 'SC/ST', 'OBC', 'EWS', 'Active']
        ratios = [0.03, 0.23, 0.06, 0.05, 0.05, 0.05, 0.05, 0.05, 0.06, 0.06, 0.06, 0.06, 0.06, 0.06, 0.07]
        rows = [
            [
                i, r['college_name'], r['total_comp'], r['ug_comp'], r['pg_comp'], r['phd_comp'],
                r['male'], r['female'], f"{r['female_pct']}%", r['outside_state'], r['outside_country'],
                r['sc_st'], r['obc'], r['ews'], r['active_enrolled'],
            ]
            for i, r in enumerate(data['college_table'], 1)
        ]
        fname = f"NIRF_Degree_Completed_College_{sess_lbl.replace(' ', '_')}"
    elif report == 'department':
        title = 'NIRF & DEGREE COMPLETED REPORT — DEPARTMENT WISE SUMMARY'
        headers = ['S.No.', 'College', 'Department', 'Completed', 'UG', 'PG', 'Ph.D', 'Male', 'Female', 'Female %', 'Out State', 'Foreign', 'SC/ST', 'OBC', 'EWS']
        ratios = [0.03, 0.18, 0.20, 0.06, 0.04, 0.04, 0.05, 0.05, 0.05, 0.06, 0.06, 0.05, 0.05, 0.04, 0.04]
        rows = [
            [
                i, r['college_name'], r['dept_name'], r['total_comp'], r['ug_comp'], r['pg_comp'], r['phd_comp'],
                r['male'], r['female'], f"{r['female_pct']}%", r['outside_state'], r['outside_country'],
                r['sc_st'], r['obc'], r['ews'],
            ]
            for i, r in enumerate(data['dept_table'], 1)
        ]
        fname = f"NIRF_Degree_Completed_Department_{sess_lbl.replace(' ', '_')}"
    elif report == 'degree':
        title = 'NIRF & DEGREE COMPLETED REPORT — DEGREE WISE SUMMARY'
        headers = ['S.No.', 'Level', 'Degree Name', 'Completed', 'Male', 'Female', 'Female %', 'Out State', 'Foreign', 'SC/ST', 'OBC', 'EWS']
        ratios = [0.04, 0.08, 0.28, 0.07, 0.06, 0.06, 0.07, 0.07, 0.07, 0.07, 0.07, 0.06]
        rows = [
            [
                i, r['prog_level'], r['degree_name'], r['total_comp'], r['male'], r['female'],
                f"{r['female_pct']}%", r['outside_state'], r['outside_country'], r['sc_st'], r['obc'], r['ews'],
            ]
            for i, r in enumerate(data['degree_table'], 1)
        ]
        fname = f"NIRF_Degree_Completed_Degree_{sess_lbl.replace(' ', '_')}"
    elif report == 'students':
        title = 'DEGREE COMPLETED STUDENTS DIRECTORY (WITH NAMES & NIRF DEMOGRAPHICS)'
        headers = ['S.No.', 'Adm. No.', 'Enrollment', 'Student Name', 'Father Name', 'Gen', 'Category', 'State', 'College', 'Degree', 'Department', 'Adm. Sess.', 'Comp. Date']
        ratios = [0.03, 0.08, 0.08, 0.13, 0.11, 0.03, 0.08, 0.07, 0.11, 0.09, 0.08, 0.05, 0.06]
        stu_src = data['students_list']
        if fmt == 'pdf':
            stu_src = stu_src[:1200]  # keep PDF snappy; Excel exports 100% of all matching students!
        rows = [
            [
                i, r['admission_no'] or '-', r['enrollment_no'] or '-', r['student_name'], r['father_name'],
                r['gender'] or '-', r['category'], r['state_name'], r['college_name'],
                r['degree_name'], r['dept_name'], r['adm_session'], r['comp_date'] or '-',
            ]
            for i, r in enumerate(stu_src, 1)
        ]
        fname = f"Degree_Completed_Students_List_{sess_lbl.replace(' ', '_')}"
    else:
        title = 'UNIVERSITY NIRF STUDENT STRENGTH, DIVERSITY & GRADUATION SUMMARY'
        headers = ['S.No.', 'Program', 'Intake', 'Active Tot.', 'Act. M', 'Act. F', 'Fem %', 'In-State', 'Out-State', 'Foreign', 'SC', 'ST', 'OBC', 'EWS', 'PwD', 'Graduated']
        ratios = [0.03, 0.09, 0.06, 0.07, 0.06, 0.06, 0.06, 0.07, 0.07, 0.06, 0.06, 0.05, 0.06, 0.06, 0.06, 0.08]
        rows = [
            [
                i, r['prog_level'], r['intake'], r['active_total'], r['active_male'], r['active_female'],
                f"{r['active_female_pct']}%", r['within_state'], r['outside_state'], r['outside_country'],
                r['sc'], r['st'], r['obc'], r['ews'], r['pwd'], r['comp_total'],
            ]
            for i, r in enumerate(data['univ_matrix'], 1)
        ]
        fname = f"University_NIRF_Summary_{sess_lbl.replace(' ', '_')}"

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
        subtitle=f"CCS Haryana Agricultural University — NIRF & Graduation Analytics | Generated: {datetime.now().strftime('%d/%m/%Y')}",
        filters_meta=meta,
        headers=headers,
        rows=[[str(x) for x in r] for r in rows] or [['-'] + ['No records found.'] + ['-'] * (len(headers) - 2)],
        landscape_mode=True,
        page_size='A4',
        col_width_ratios=ratios,
        signature_labels=['Prepared By', 'Nodal Officer (NIRF) / COE', 'Registrar'],
    )
    resp = make_response(pdf_buf.getvalue())
    resp.headers['Content-Type'] = 'application/pdf'
    resp.headers['Content-Disposition'] = f'inline; filename="{fname}.pdf"'
    return resp
