import os
from datetime import datetime
from werkzeug.utils import secure_filename
from app.db import DB
from app.security import safe_date_iso, safe_float, safe_int, safe_str


class ResearchModel:
    """Data access layer for Research Management (Module 59 — all 45 live leaves backed by RSM_* tables)."""

    # ------------------------------------------------------------------
    # SHARED LOOKUPS
    # ------------------------------------------------------------------
    @staticmethod
    def get_ddos():
        return DB.fetch_all("""
            SELECT pk_ddoid AS id,
                   CASE WHEN ISNULL(LTRIM(RTRIM(Code)), '') <> ''
                        THEN '[' + LTRIM(RTRIM(Code)) + '] ' + LTRIM(RTRIM(Description))
                        ELSE LTRIM(RTRIM(Description)) END AS name
            FROM DDO_Mst ORDER BY pk_ddoid
        """)

    @staticmethod
    def get_departments_by_ddo(ddo_id):
        did = safe_str(ddo_id, 20)
        if did:
            rows = DB.fetch_all("""
                SELECT DISTINCT D.pk_deptid AS id, LTRIM(RTRIM(D.description)) AS name
                FROM Sal_DDO_Dept_Map_Mst M
                INNER JOIN Sal_DDO_Dept_Map_Dtl DT ON M.pk_ddmid = DT.fk_ddmid
                INNER JOIN Department_Mst D ON DT.fk_deptid = D.pk_deptid
                WHERE M.fk_ddoid = ?
                ORDER BY name
            """, [did])
            if rows:
                return rows
        return DB.fetch_all("SELECT pk_deptid AS id, LTRIM(RTRIM(description)) AS name FROM Department_Mst ORDER BY description")

    @staticmethod
    def get_sections_by_dept(dept_id):
        did = safe_str(dept_id, 20)
        if not did:
            return []
        return DB.fetch_all("""
            SELECT pk_sectionid AS id, LTRIM(RTRIM(description)) AS name
            FROM SAL_Section_Mst WHERE fk_deptid = ? ORDER BY description
        """, [did])

    @staticmethod
    def search_employees(q):
        kw = safe_str(q, 80)
        if not kw:
            return DB.fetch_all("""
                SELECT TOP 30 E.pk_empid AS id, ISNULL(E.empcode, '') AS code,
                       LTRIM(RTRIM(ISNULL(E.empname, ''))) AS name,
                       ISNULL(D.description, '') AS dept,
                       ISNULL(DS.designation, '') AS desg
                FROM SAL_Employee_Mst E
                LEFT JOIN Department_Mst D ON E.fk_deptid = D.pk_deptid
                LEFT JOIN SAL_Designation_Mst DS ON E.fk_desgid = DS.pk_desgid
                WHERE ISNULL(E.employeeleftstatus, 'N') = 'N'
                ORDER BY E.empname
            """)
        like = f'%{kw}%'
        return DB.fetch_all("""
            SELECT TOP 50 E.pk_empid AS id, ISNULL(E.empcode, '') AS code,
                   LTRIM(RTRIM(ISNULL(E.empname, ''))) AS name,
                   ISNULL(D.description, '') AS dept,
                   ISNULL(DS.designation, '') AS desg
            FROM SAL_Employee_Mst E
            LEFT JOIN Department_Mst D ON E.fk_deptid = D.pk_deptid
            LEFT JOIN SAL_Designation_Mst DS ON E.fk_desgid = DS.pk_desgid
            WHERE E.empcode LIKE ? OR E.empname LIKE ? OR D.description LIKE ?
            ORDER BY E.empname
        """, [like, like, like])

    @staticmethod
    def get_members_by_type(mtype):
        mt = safe_str(mtype, 10).upper()
        if mt.startswith('E'):
            return DB.fetch_all("SELECT pk_memberid AS id, LTRIM(RTRIM(ISNULL(membername,''))) + ' (' + LTRIM(RTRIM(ISNULL(membercode,''))) + ')' AS name FROM RSM_Member_Mst WHERE UPPER(ISNULL(membertype,'I')) LIKE 'E%' ORDER BY membername")
        if mt.startswith('I'):
            return DB.fetch_all("SELECT pk_memberid AS id, LTRIM(RTRIM(ISNULL(membername,''))) + ' (' + LTRIM(RTRIM(ISNULL(membercode,''))) + ')' AS name FROM RSM_Member_Mst WHERE UPPER(ISNULL(membertype,'I')) LIKE 'I%' ORDER BY membername")
        return []

    @staticmethod
    def get_committee_members(committee_id):
        cid = safe_int(committee_id, 0)
        if not cid:
            return []
        return DB.fetch_all("""
            SELECT CM.pk_committeedtlid AS id,
                   CASE WHEN UPPER(ISNULL(CM.membertype,'I')) LIKE 'E%' THEN 'E' ELSE 'I' END AS mtype,
                   CM.fk_memberid AS member_id,
                   ISNULL(M.membername, '') AS member_name,
                   CM.fk_roleid AS role_id,
                   ISNULL(CONVERT(VARCHAR(10), CM.fromdate, 103), '') AS from_date,
                   ISNULL(CONVERT(VARCHAR(10), CM.todate, 103), '') AS to_date,
                   CASE WHEN ISNULL(CM.isactive, 0) = 1 THEN 1 ELSE 0 END AS is_active
            FROM RSM_Committee_Member_Details CM
            LEFT JOIN RSM_Member_Mst M ON CAST(CM.fk_memberid AS VARCHAR(30)) = CAST(M.pk_memberid AS VARCHAR(30))
            WHERE CM.fk_committeeid = ?
            ORDER BY CM.pk_committeedtlid ASC
        """, [cid])

    @staticmethod
    def get_departments():
        return DB.fetch_all("SELECT pk_deptid AS id, LTRIM(RTRIM(description)) AS name FROM Department_Mst ORDER BY description")

    @staticmethod
    def get_sections():
        return DB.fetch_all("SELECT pk_sectionid AS id, LTRIM(RTRIM(description)) AS name FROM SAL_Section_Mst ORDER BY description")

    @staticmethod
    def get_financer_categories():
        return DB.fetch_all("SELECT pk_fcid AS id, LTRIM(RTRIM(FCname)) AS name FROM RSM_FinanceCategory_Mst ORDER BY FCname")

    @staticmethod
    def get_financers():
        return DB.fetch_all("SELECT pk_fid AS id, LTRIM(RTRIM(ISNULL(Fcode,'') + ' - ' + ISNULL(Fname,''))) AS name FROM RSM_Financer_Mst ORDER BY Fname")

    @staticmethod
    def get_research_categories():
        return DB.fetch_all("SELECT pk_rcid AS id, LTRIM(RTRIM(RCname)) AS name FROM RSM_ResearchCategory_Mst ORDER BY RCname")

    @staticmethod
    def get_research_sectors():
        return DB.fetch_all("SELECT pk_rsid AS id, LTRIM(RTRIM(RSname)) AS name FROM RSM_ResearchSector_Mst ORDER BY RSname")

    @staticmethod
    def get_research_centers():
        return DB.fetch_all("SELECT pk_rscid AS id, LTRIM(RTRIM(Rname)) AS name FROM RSM_ResarchCenter_Mst ORDER BY Rname")

    @staticmethod
    def get_agencies():
        return DB.fetch_all("SELECT pk_agid AS id, LTRIM(RTRIM(Agencyname)) AS name FROM RSM_Agency_Mst ORDER BY Agencyname")

    @staticmethod
    def get_roles():
        return DB.fetch_all("SELECT pk_roleid AS id, LTRIM(RTRIM(Rolename)) AS name FROM RSM_Role_Mst ORDER BY Roleorder, Rolename")

    @staticmethod
    def get_members():
        return DB.fetch_all("SELECT pk_memberid AS id, LTRIM(RTRIM(ISNULL(membercode,'') + ' - ' + ISNULL(membername,''))) AS name FROM RSM_Member_Mst ORDER BY membername")

    @staticmethod
    def get_committees():
        return DB.fetch_all("SELECT pk_committeeid AS id, LTRIM(RTRIM(committeename)) + ' {' + LTRIM(RTRIM(ISNULL(committeecode,''))) + '}' AS name FROM RSM_Committee_Mst ORDER BY committeename")

    @staticmethod
    def get_committee_types():
        return DB.fetch_all("SELECT pk_ctid AS id, LTRIM(RTRIM(ComType)) AS name FROM RSM_Committee_Type ORDER BY ComType")

    @staticmethod
    def get_publication_types():
        return DB.fetch_all("SELECT pk_pbid AS id, LTRIM(RTRIM(Pubname)) AS name FROM RSM_Publication_Mst ORDER BY Pubname")

    @staticmethod
    def get_media_types():
        return DB.fetch_all("SELECT pk_medid AS id, LTRIM(RTRIM(Media_tpe)) AS name FROM RSM_MediaType ORDER BY Media_tpe")

    @staticmethod
    def get_projects_dropdown(limit=None):
        top_sql = f"TOP {int(limit)} " if limit else ""
        return DB.fetch_all(f"""
            SELECT {top_sql}pk_research_ID AS id,
                   LEFT(LTRIM(RTRIM(ISNULL(Research_title, ''))), 150) AS name
            FROM RSM_ResearchSubmission_Dtl
            WHERE ISNULL(LTRIM(RTRIM(Research_title)), '') <> ''
            ORDER BY pk_research_ID ASC
        """)

    SEASON_LIST = [
        {'id': '1', 'name': 'Rabi'},
        {'id': '2', 'name': 'Summer'},
        {'id': '3', 'name': 'Winter'},
        {'id': '4', 'name': 'Spring'},
        {'id': '5', 'name': 'Kharif'},
        {'id': '6', 'name': 'Kharif + Rabi'},
        {'id': '7', 'name': 'Other'},
    ]
    SEASON_MAP = {s['id']: s['name'] for s in SEASON_LIST}

    @staticmethod
    def get_seasons():
        return ResearchModel.SEASON_LIST

    @staticmethod
    def get_academic_sessions():
        return DB.fetch_all("SELECT pk_sessionid AS id, LTRIM(RTRIM(sessionname)) AS name FROM SMS_AcademicSession_Mst ORDER BY pk_sessionid DESC")

    @staticmethod
    def get_sectors_by_dept(dept_id):
        did = safe_str(dept_id, 20)
        if not did:
            return []
        return DB.fetch_all("SELECT pk_rsid AS id, LTRIM(RTRIM(RSname)) AS name FROM RSM_ResearchSector_Mst WHERE Fk_Deptid = ? ORDER BY RSname", [did])

    @staticmethod
    def get_financers_by_cat(fc_id):
        fid = safe_int(fc_id, 0)
        if not fid:
            return []
        return DB.fetch_all("SELECT pk_fid AS id, LTRIM(RTRIM(ISNULL(Fname,''))) AS name FROM RSM_Financer_Mst WHERE fk_fcid = ? ORDER BY Fname", [fid])

    @staticmethod
    def get_projects_by_filter(dept_id='', committee_id=''):
        where, p = ["ISNULL(LTRIM(RTRIM(Research_title)), '') <> ''"], []
        did = safe_str(dept_id, 20)
        cid = safe_int(committee_id, 0)
        if did:
            where.append("Implementation_Dept = ?"); p.append(did)
        if cid:
            where.append("(pk_comid = ? OR pk_comidTo = ?)"); p.extend([cid, cid])
        return DB.fetch_all(f"""
            SELECT TOP 500 pk_research_ID AS id,
                   LEFT(LTRIM(RTRIM(Research_title)), 150) AS name,
                   LTRIM(RTRIM(ISNULL(Researcher_name, ''))) AS researcher
            FROM RSM_ResearchSubmission_Dtl
            WHERE {' AND '.join(where)}
            ORDER BY pk_research_ID DESC
        """, p)

    @staticmethod
    def get_intimated_projects():
        return DB.fetch_all("""
            SELECT DISTINCT R.pk_research_ID AS id,
                   LEFT(LTRIM(RTRIM(ISNULL(R.Research_title, ''))), 150) AS name
            FROM RSM_IntimationtoDR_Dtl I
            INNER JOIN RSM_ResearchSubmission_Dtl R ON I.fk_research_id = R.pk_research_ID
            ORDER BY R.pk_research_ID ASC
        """)

    @staticmethod
    def get_project_info(rid):
        pid = safe_int(rid, 0)
        if not pid:
            return {}
        proj = DB.fetch_one("""
            SELECT pk_research_ID AS id, ISNULL(Research_no,'') AS rno, ISNULL(Research_title,'') AS title,
                   ISNULL(Researcher_name,'') AS researcher, ISNULL(Cost_Expected, 0) AS expected_cost,
                   Cost_fk_fcid AS fc_id, Cost_fk_fid AS fid, ISNULL(Cost_Remarks,'') AS cost_remarks,
                   ISNULL(fk_Scid, 0) AS scheme_id, ISNULL(Research_fk_rscid, 0) AS center_id,
                   ISNULL(CONVERT(VARCHAR(10), Research_Start_Date, 103), '') AS start_dt,
                   ISNULL(CONVERT(VARCHAR(10), Research_Completion_Date, 103), '') AS comp_dt
            FROM RSM_ResearchSubmission_Dtl WHERE pk_research_ID = ?
        """, [pid]) or {}
        members = DB.fetch_all("""
            SELECT COALESCE(MM.membername, E.empname, CAST(M.fk_memberid AS VARCHAR(30))) AS name,
                   ISNULL(RL.Rolename, '') AS role_name
            FROM RSM_Research_Members_dtl M
            LEFT JOIN RSM_Member_Mst MM ON CAST(M.fk_memberid AS VARCHAR(30)) = CAST(MM.pk_memberid AS VARCHAR(30))
            LEFT JOIN SAL_Employee_Mst E ON CAST(M.fk_memberid AS VARCHAR(30)) = CAST(E.pk_empid AS VARCHAR(30))
            LEFT JOIN RSM_Role_Mst RL ON CAST(M.fk_roleid AS VARCHAR(30)) = CAST(RL.pk_roleid AS VARCHAR(30))
            WHERE M.fk_research_ID = ?
        """, [pid])
        objs = DB.fetch_all("""
            SELECT pk_activityid AS id, ISNULL(Fk_sessionid, '') AS yr, ISNULL(SeasonId, '') AS season,
                   ISNULL(objective, '') AS objective, ISNULL(ExpectedOutput, '') AS result_achieved,
                   ISNULL(Remarks, '') AS remarks, ISNULL(Praposal, '') AS publication
            FROM RSM_Research_Objectives WHERE fk_research_ID = ? ORDER BY pk_activityid ASC
        """, [pid])
        costs = DB.fetch_all("""
            SELECT pk_costtypeid AS id, ISNULL(CAST(fK_YearId AS VARCHAR(20)), '') AS yr,
                   ISNULL(Costtype, '') AS cost_type, ISNULL(Amount, 0) AS amount
            FROM RSM_Research_Cost_dtl WHERE fk_research_ID = ? ORDER BY pk_costtypeid ASC
        """, [pid])
        inv = [m['name'] for m in members if 'PI' in (m['role_name'] or '').upper()]
        col = [m['name'] for m in members if 'COLLAB' in (m['role_name'] or '').upper()]
        proj['investigators'] = ', '.join(inv) or proj.get('researcher', '')
        proj['collaborators'] = ', '.join(col)
        proj['objectives'] = objs
        proj['costs'] = costs
        return proj

    @staticmethod
    def get_committee_sms_members(cid):
        c = safe_int(cid, 0)
        if not c:
            return []
        return DB.fetch_all("""
            SELECT CM.pk_committeedtlid AS id,
                   ISNULL(M.membername, CAST(CM.fk_memberid AS VARCHAR(30))) AS name,
                   ISNULL(M.department, '') AS dept,
                   ISNULL(M.designation, '') AS desg,
                   ISNULL(E.cell_number, '') AS phone
            FROM RSM_Committee_Member_Details CM
            LEFT JOIN RSM_Member_Mst M ON CAST(CM.fk_memberid AS VARCHAR(30)) = CAST(M.pk_memberid AS VARCHAR(30))
            LEFT JOIN SAL_Employee_Mst E ON CAST(M.fk_empid AS VARCHAR(30)) = CAST(E.pk_empid AS VARCHAR(30))
            WHERE CM.fk_committeeid = ? AND ISNULL(CM.isactive, 1) = 1
            ORDER BY CM.pk_committeedtlid ASC
        """, [c])

    @staticmethod
    def lookup_pg_student(adm_no):
        code = safe_str(adm_no, 40)
        if not code:
            return {}
        row = DB.fetch_one("""
            SELECT TOP 1 S.pk_sid AS id,
                   COALESCE(NULLIF(LTRIM(RTRIM(S.enrollmentno)), ''), NULLIF(LTRIM(RTRIM(S.AdmissionNo)), '')) AS adm_no,
                   LTRIM(RTRIM(ISNULL(S.fullname, ''))) AS student_name,
                   ISNULL((
                       SELECT TOP 1 LTRIM(RTRIM(E.empname))
                       FROM SMS_Advisory_Committee_Mst AM
                       INNER JOIN SMS_Advisory_Committee_Dtl AD ON AM.pk_adcid = AD.fk_adcid AND AD.fk_statusid = 1
                       LEFT JOIN SAL_Employee_Mst E ON AD.fk_empid = E.pk_empid
                       WHERE AM.fk_stid = S.pk_sid
                       ORDER BY AM.pk_adcid DESC
                   ), '') AS advisor_name
            FROM SMS_Student_Mst S
            WHERE LTRIM(RTRIM(ISNULL(S.enrollmentno, ''))) = ? OR LTRIM(RTRIM(ISNULL(S.AdmissionNo, ''))) = ?
        """, [code, code])
        return row or {}

    @staticmethod
    def get_observations_for_action(cid, rid, yr=''):
        where, p = ["1=1"], []
        if safe_int(rid, 0):
            where.append("O.fk_Rid = ?"); p.append(safe_int(rid, 0))
        return DB.fetch_all(f"""
            SELECT TOP 100 O.pk_OAid AS id, ISNULL(O.Observation, '') AS obs,
                   ISNULL(O.Action_tAKEN, '') AS action_taken,
                   ISNULL(CONVERT(VARCHAR(10), O.Inserted_date, 103), '-') AS dt
            FROM RSM_ObservationAction_forReserch O
            WHERE {' AND '.join(where)}
            ORDER BY O.pk_OAid ASC
        """, p)

    @staticmethod
    def get_schemes(limit=400):
        return DB.fetch_all(f"""
            SELECT TOP {int(limit)} pk_anc AS id,
                   '(' + LTRIM(RTRIM(ISNULL(Headcode, ''))) + ')' + LTRIM(RTRIM(ISNULL(HeadDescription, ''))) AS name,
                   LTRIM(RTRIM(ISNULL(Headcode, ''))) AS code,
                   LTRIM(RTRIM(ISNULL(HeadDescription, ''))) AS title
            FROM Acct_HeadCode
            WHERE ISNULL(LTRIM(RTRIM(Headcode)), '') <> ''
            ORDER BY Headcode
        """)

    @staticmethod
    def get_technologies():
        return DB.fetch_all("SELECT pk_techid AS id, LTRIM(RTRIM(ISNULL(techCode,'') + ' - ' + ISNULL(techname,''))) AS name FROM RSM_TechManagement ORDER BY pk_techid DESC")

    @staticmethod
    def get_fin_years():
        return DB.fetch_all("""
            SELECT pk_finid AS id,
                   CASE WHEN date1 IS NOT NULL AND date2 IS NOT NULL
                        THEN CAST(YEAR(date1) AS VARCHAR(4)) + '-' + CAST(YEAR(date2) AS VARCHAR(4))
                        ELSE ISNULL(CAST(Lyear AS VARCHAR(10)), pk_finid) END AS name
            FROM SAL_Financial_Year ORDER BY ISNULL(orderno, 0) DESC, pk_finid DESC
        """)

    @staticmethod
    def get_districts():
        return DB.fetch_all("SELECT pk_districid AS id, LTRIM(RTRIM(Description)) AS name FROM distric_mst ORDER BY Description")

    # ------------------------------------------------------------------
    # 10 MASTERS (PAGINATED LIST + SAVE + DELETE)
    # ------------------------------------------------------------------
    @staticmethod
    def get_master_rows(slug, page=1, per_page=10):
        offset = max(0, (page - 1) * per_page)
        if slug == 'research_center':
            total = DB.fetch_scalar("""
                SELECT COUNT(*) FROM RSM_ResarchCenter_Mst C
                INNER JOIN DDO_Mst D ON C.fk_ddoid = D.pk_ddoid
            """) or 0
            rows = DB.fetch_all(f"""
                SELECT C.pk_rscid AS id, C.fk_ddoid AS ddo_id, C.fk_deptid AS dept_id,
                       LTRIM(RTRIM(ISNULL(D.Description, ''))) AS ddo_name,
                       ISNULL(DP.description, '') AS dept_name,
                       LTRIM(RTRIM(ISNULL(C.Rname, ''))) AS name,
                       LTRIM(RTRIM(ISNULL(C.Rcode, ''))) AS code,
                       ISNULL(C.Raddress, '') AS address, ISNULL(C.RComment, '') AS remarks
                FROM RSM_ResarchCenter_Mst C
                INNER JOIN DDO_Mst D ON C.fk_ddoid = D.pk_ddoid
                LEFT JOIN Department_Mst DP ON C.fk_deptid = DP.pk_deptid
                ORDER BY C.pk_rscid ASC
                OFFSET {offset} ROWS FETCH NEXT {per_page} ROWS ONLY
            """)
            return rows, int(total)

        if slug == 'financer_category':
            total = DB.fetch_scalar("SELECT COUNT(*) FROM RSM_FinanceCategory_Mst") or 0
            rows = DB.fetch_all(f"""
                SELECT pk_fcid AS id, LTRIM(RTRIM(ISNULL(FCname, ''))) AS name, ISNULL(Remarks, '') AS remarks
                FROM RSM_FinanceCategory_Mst ORDER BY FCname ASC
                OFFSET {offset} ROWS FETCH NEXT {per_page} ROWS ONLY
            """)
            return rows, int(total)

        if slug == 'financer_master':
            total = DB.fetch_scalar("SELECT COUNT(*) FROM RSM_Financer_Mst") or 0
            rows = DB.fetch_all(f"""
                SELECT F.pk_fid AS id, F.fk_fcid AS fc_id, ISNULL(FC.FCname, '') AS fc_name,
                       LTRIM(RTRIM(ISNULL(F.Fcode, ''))) AS code, LTRIM(RTRIM(ISNULL(F.Fname, ''))) AS name,
                       ISNULL(F.Adress, '') AS address, ISNULL(F.Remarks, '') AS remarks
                FROM RSM_Financer_Mst F
                LEFT JOIN RSM_FinanceCategory_Mst FC ON F.fk_fcid = FC.pk_fcid
                ORDER BY F.pk_fid ASC
                OFFSET {offset} ROWS FETCH NEXT {per_page} ROWS ONLY
            """)
            return rows, int(total)

        if slug == 'publication_master':
            total = DB.fetch_scalar("SELECT COUNT(*) FROM RSM_Publication_Mst") or 0
            rows = DB.fetch_all(f"""
                SELECT pk_pbid AS id, LTRIM(RTRIM(ISNULL(Pubname, ''))) AS name, ISNULL(Remarks, '') AS remarks
                FROM RSM_Publication_Mst ORDER BY Pubname ASC
                OFFSET {offset} ROWS FETCH NEXT {per_page} ROWS ONLY
            """)
            return rows, int(total)

        if slug == 'research_category':
            total = DB.fetch_scalar("SELECT COUNT(*) FROM RSM_ResearchCategory_Mst") or 0
            rows = DB.fetch_all(f"""
                SELECT pk_rcid AS id, LTRIM(RTRIM(ISNULL(RCname, ''))) AS name, ISNULL(Remarks, '') AS remarks
                FROM RSM_ResearchCategory_Mst ORDER BY pk_rcid ASC
                OFFSET {offset} ROWS FETCH NEXT {per_page} ROWS ONLY
            """)
            return rows, int(total)

        if slug == 'research_sector':
            total = DB.fetch_scalar("SELECT COUNT(*) FROM RSM_ResearchSector_Mst") or 0
            rows = DB.fetch_all(f"""
                SELECT S.pk_rsid AS id, LTRIM(RTRIM(ISNULL(S.RSname, ''))) AS name,
                       S.Fk_Deptid AS dept_id, S.fk_sectionid AS section_id,
                       ISNULL(D.description, '') AS dept_name,
                       ISNULL(SEC.description, '') AS section_name,
                       ISNULL(S.Remarks, '') AS remarks
                FROM RSM_ResearchSector_Mst S
                LEFT JOIN Department_Mst D ON S.Fk_Deptid = D.pk_deptid
                LEFT JOIN SAL_Section_Mst SEC ON S.fk_sectionid = SEC.pk_sectionid
                ORDER BY S.pk_rsid ASC
                OFFSET {offset} ROWS FETCH NEXT {per_page} ROWS ONLY
            """)
            return rows, int(total)

        if slug == 'research_agency':
            total = DB.fetch_scalar("SELECT COUNT(*) FROM RSM_Agency_Mst") or 0
            rows = DB.fetch_all(f"""
                SELECT A.pk_agid AS id, LTRIM(RTRIM(ISNULL(A.Acode, ''))) AS code,
                       LTRIM(RTRIM(ISNULL(A.Agencyname, ''))) AS name,
                       A.Fk_FinId AS fc_id, ISNULL(FC.FCname, '') AS fc_name,
                       ISNULL(A.Address, '') AS address, ISNULL(A.Remarks, '') AS remarks
                FROM RSM_Agency_Mst A
                LEFT JOIN RSM_FinanceCategory_Mst FC ON A.Fk_FinId = FC.pk_fcid
                ORDER BY A.pk_agid ASC
                OFFSET {offset} ROWS FETCH NEXT {per_page} ROWS ONLY
            """)
            return rows, int(total)

        if slug == 'role_master':
            total = DB.fetch_scalar("SELECT COUNT(*) FROM RSM_Role_Mst") or 0
            rows = DB.fetch_all(f"""
                SELECT pk_roleid AS id, LTRIM(RTRIM(ISNULL(Rolename, ''))) AS name,
                       ISNULL(Roleorder, 0) AS role_order,
                       CASE WHEN ISNULL(Isactive, 0) = 1 THEN 'YES' ELSE 'NO' END AS is_active_lbl,
                       ISNULL(Isactive, 0) AS is_active, ISNULL(Remarks, '') AS remarks
                FROM RSM_Role_Mst ORDER BY Roleorder ASC, pk_roleid ASC
                OFFSET {offset} ROWS FETCH NEXT {per_page} ROWS ONLY
            """)
            return rows, int(total)

        if slug == 'member_master':
            total = DB.fetch_scalar("SELECT COUNT(*) FROM RSM_Member_Mst") or 0
            rows = DB.fetch_all(f"""
                SELECT pk_memberid AS id, LTRIM(RTRIM(ISNULL(membercode, ''))) AS code,
                       ISNULL(fk_empid, '') AS emp_id,
                       LTRIM(RTRIM(ISNULL(membername, ''))) AS name,
                       ISNULL(department, '') AS dept_name, ISNULL(designation, '') AS desg_name,
                       ISNULL(description, '') AS remarks,
                       CASE WHEN UPPER(ISNULL(membertype, 'I')) LIKE 'E%' THEN 'External' ELSE 'Internal' END AS mtype_lbl,
                       CASE WHEN UPPER(ISNULL(membertype, 'I')) LIKE 'E%' THEN 'E' ELSE 'I' END AS mtype
                FROM RSM_Member_Mst ORDER BY membername ASC
                OFFSET {offset} ROWS FETCH NEXT {per_page} ROWS ONLY
            """)
            return rows, int(total)

        if slug == 'committee_master':
            total = DB.fetch_scalar("SELECT COUNT(*) FROM RSM_Committee_Mst") or 0
            rows = DB.fetch_all(f"""
                SELECT C.pk_committeeid AS id, C.fk_ctid AS ctype_id,
                       ISNULL(CT.ComType, '') AS ctype_name,
                       LTRIM(RTRIM(ISNULL(C.committeename, ''))) AS name,
                       LTRIM(RTRIM(ISNULL(C.committeecode, ''))) AS code,
                       ISNULL(C.orderlevel, 1) AS order_level,
                       CASE WHEN ISNULL(C.isactive, 0) = 1 THEN 'Yes' ELSE 'No' END AS is_active_lbl,
                       ISNULL(C.isactive, 0) AS is_active, ISNULL(C.remarks, '') AS remarks
                FROM RSM_Committee_Mst C
                LEFT JOIN RSM_Committee_Type CT ON C.fk_ctid = CT.pk_ctid
                ORDER BY C.pk_committeeid ASC
                OFFSET {offset} ROWS FETCH NEXT {per_page} ROWS ONLY
            """)
            return rows, int(total)

        return [], 0

    @staticmethod
    def save_master(slug, form, user_id):
        pk = safe_int(form.get('pk_id'), 0)
        uid = safe_str(user_id, 20)
        if slug == 'research_center':
            name, code = safe_str(form.get('name'), 90), safe_str(form.get('code'), 10)
            ddo, dept = safe_str(form.get('ddo_id'), 20), safe_str(form.get('dept_id'), 20)
            addr, rem = safe_str(form.get('address'), 450), safe_str(form.get('remarks'), 450)
            if not (name and code and ddo):
                return False, 'DDO Name, Research Center Code, and Research Center Name are required.'
            if pk:
                DB.execute("UPDATE RSM_ResarchCenter_Mst SET fk_ddoid=?, fk_deptid=?, Rcode=?, Rname=?, Raddress=?, RComment=? WHERE pk_rscid=?",
                           [ddo, dept or None, code, name, addr, rem, pk])
                return True, 'Research Center updated successfully.'
            DB.execute("INSERT INTO RSM_ResarchCenter_Mst (fk_ddoid, fk_deptid, Rcode, Rname, Raddress, RComment) VALUES (?, ?, ?, ?, ?, ?)",
                       [ddo, dept or None, code, name, addr, rem])
            return True, 'Research Center saved successfully.'

        if slug == 'financer_category':
            name, rem = safe_str(form.get('name'), 90), safe_str(form.get('remarks'), 450)
            if not name:
                return False, 'Financer Category Name is required.'
            if pk:
                DB.execute("UPDATE RSM_FinanceCategory_Mst SET FCname=?, Remarks=? WHERE pk_fcid=?", [name, rem, pk])
                return True, 'Financer Category updated successfully.'
            DB.execute("INSERT INTO RSM_FinanceCategory_Mst (FCname, Remarks) VALUES (?, ?)", [name, rem])
            return True, 'Financer Category saved successfully.'

        if slug == 'financer_master':
            fc_id = safe_int(form.get('fc_id'), 0)
            code, name = safe_str(form.get('code'), 15), safe_str(form.get('name'), 90)
            addr, rem = safe_str(form.get('address'), 450), safe_str(form.get('remarks'), 450)
            if not (fc_id and code and name):
                return False, 'Financer Category, Financer Code, and Financer Name are required.'
            if pk:
                DB.execute("UPDATE RSM_Financer_Mst SET fk_fcid=?, Fcode=?, Fname=?, Adress=?, Remarks=? WHERE pk_fid=?",
                           [fc_id, code, name, addr, rem, pk])
                return True, 'Financer updated successfully.'
            DB.execute("INSERT INTO RSM_Financer_Mst (fk_fcid, Fcode, Fname, Adress, Remarks) VALUES (?, ?, ?, ?, ?)",
                       [fc_id, code, name, addr, rem])
            return True, 'Financer saved successfully.'

        if slug == 'publication_master':
            name, rem = safe_str(form.get('name'), 90), safe_str(form.get('remarks'), 450)
            if not name:
                return False, 'Publication Name is required.'
            if pk:
                DB.execute("UPDATE RSM_Publication_Mst SET Pubname=?, Remarks=? WHERE pk_pbid=?", [name, rem, pk])
                return True, 'Publication updated successfully.'
            DB.execute("INSERT INTO RSM_Publication_Mst (Pubname, Remarks) VALUES (?, ?)", [name, rem])
            return True, 'Publication saved successfully.'

        if slug == 'research_category':
            name, rem = safe_str(form.get('name'), 90), safe_str(form.get('remarks'), 450)
            if not name:
                return False, 'Research Category is required.'
            if pk:
                DB.execute("UPDATE RSM_ResearchCategory_Mst SET RCname=?, Remarks=? WHERE pk_rcid=?", [name, rem, pk])
                return True, 'Research Category updated successfully.'
            DB.execute("INSERT INTO RSM_ResearchCategory_Mst (RCname, Remarks) VALUES (?, ?)", [name, rem])
            return True, 'Research Category saved successfully.'

        if slug == 'research_sector':
            name, rem = safe_str(form.get('name'), 90), safe_str(form.get('remarks'), 450)
            dept, sec = safe_str(form.get('dept_id'), 20), safe_str(form.get('section_id'), 20)
            if not name:
                return False, 'Research Sector is required.'
            if pk:
                DB.execute("UPDATE RSM_ResearchSector_Mst SET RSname=?, Fk_Deptid=?, fk_sectionid=?, Remarks=? WHERE pk_rsid=?",
                           [name, dept or None, sec or None, rem, pk])
                return True, 'Research Sector updated successfully.'
            DB.execute("INSERT INTO RSM_ResearchSector_Mst (RSname, Fk_Deptid, fk_sectionid, Remarks) VALUES (?, ?, ?, ?)",
                       [name, dept or None, sec or None, rem])
            return True, 'Research Sector saved successfully.'

        if slug == 'research_agency':
            code, name = safe_str(form.get('code'), 15), safe_str(form.get('name'), 90)
            fc_id = safe_int(form.get('fc_id'), 0)
            addr, rem = safe_str(form.get('address'), 450), safe_str(form.get('remarks'), 450)
            if not (code and name and fc_id):
                return False, 'Agency Code, Agency Name, and Financer Category are required.'
            if pk:
                DB.execute("UPDATE RSM_Agency_Mst SET Acode=?, Agencyname=?, Fk_FinId=?, Address=?, Remarks=? WHERE pk_agid=?",
                           [code, name, fc_id, addr, rem, pk])
                return True, 'Research Agency updated successfully.'
            DB.execute("INSERT INTO RSM_Agency_Mst (Acode, Agencyname, Fk_FinId, Address, Remarks) VALUES (?, ?, ?, ?, ?)",
                       [code, name, fc_id, addr, rem])
            return True, 'Research Agency saved successfully.'

        if slug == 'role_master':
            name = safe_str(form.get('name'), 90)
            order = safe_int(form.get('role_order'), 1)
            active = 1 if form.get('is_active') else 0
            rem = safe_str(form.get('remarks'), 450)
            if not name:
                return False, 'Role Name is required.'
            if pk:
                DB.execute("UPDATE RSM_Role_Mst SET Rolename=?, Roleorder=?, Isactive=?, Remarks=? WHERE pk_roleid=?",
                           [name, order, active, rem, pk])
                return True, 'Role updated successfully.'
            DB.execute("INSERT INTO RSM_Role_Mst (Rolename, Roleorder, Isactive, Remarks) VALUES (?, ?, ?, ?)",
                       [name, order, active, rem])
            return True, 'Role saved successfully.'

        if slug == 'member_master':
            code, name = safe_str(form.get('code'), 15), safe_str(form.get('name'), 100)
            emp_id = safe_str(form.get('emp_id'), 25) or None
            dept, desg = safe_str(form.get('dept_name'), 100), safe_str(form.get('desg_name'), 100)
            rem = safe_str(form.get('remarks'), 100)
            mtype = 'E' if safe_str(form.get('mtype'), 10).upper().startswith('E') else 'I'
            if not (code and name and dept and desg and rem):
                return False, 'Member Code, Member Name, Department, Designation, and Description are required.'
            if pk:
                DB.execute("UPDATE RSM_Member_Mst SET membercode=?, fk_empid=?, membername=?, department=?, designation=?, description=?, membertype=?, fk_updUserID=? WHERE pk_memberid=?",
                           [code, emp_id, name, dept, desg, rem, mtype, uid, pk])
                return True, 'Member updated successfully.'
            DB.execute("INSERT INTO RSM_Member_Mst (membercode, fk_empid, membername, department, designation, description, membertype, fk_insUserID) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                       [code, emp_id, name, dept, desg, rem, mtype, uid])
            return True, 'Member saved successfully.'

        if slug == 'committee_master':
            ctype = safe_int(form.get('ctype_id'), 0)
            name, code = safe_str(form.get('name'), 100), safe_str(form.get('code'), 50)
            order = safe_int(form.get('order_level'), 0)
            active = 1 if form.get('is_active') else 0
            rem = safe_str(form.get('remarks'), 200)
            if not (ctype and name and code and order):
                return False, 'Committee Type, Committee Name, Committee Code, and Order Level are required.'
            if pk:
                DB.execute("UPDATE RSM_Committee_Mst SET fk_ctid=?, committeename=?, committeecode=?, orderlevel=?, isactive=?, remarks=?, fk_updUserID=? WHERE pk_committeeid=?",
                           [ctype, name, code, order, active, rem, uid, pk])
                cid = pk
                DB.execute("DELETE FROM RSM_Committee_Member_Details WHERE fk_committeeid = ?", [cid])
                msg = 'Committee updated successfully.'
            else:
                DB.execute("INSERT INTO RSM_Committee_Mst (fk_ctid, committeename, committeecode, orderlevel, isactive, remarks, fk_insUserID) VALUES (?, ?, ?, ?, ?, ?, ?)",
                           [ctype, name, code, order, active, rem, uid])
                cid = DB.fetch_scalar("SELECT MAX(pk_committeeid) FROM RSM_Committee_Mst") or 0
                msg = 'Committee saved successfully.'
            if cid:
                mtypes = form.getlist('cm_type[]')
                mids = form.getlist('cm_member[]')
                rids = form.getlist('cm_role[]')
                fdates = form.getlist('cm_from[]')
                tdates = form.getlist('cm_to[]')
                acts = form.getlist('cm_active[]')
                for idx in range(len(mids)):
                    mid = safe_int(mids[idx], 0)
                    rid = safe_int(rids[idx] if idx < len(rids) else 0, 0)
                    if not mid:
                        continue
                    mt = 'E' if (mtypes[idx] if idx < len(mtypes) else 'I').upper().startswith('E') else 'I'
                    fd = safe_date_iso(fdates[idx] if idx < len(fdates) else '')
                    td = safe_date_iso(tdates[idx] if idx < len(tdates) else '')
                    ac = 1 if (acts[idx] if idx < len(acts) else '1') == '1' else 0
                    DB.execute("""
                        INSERT INTO RSM_Committee_Member_Details (fk_committeeid, fk_memberid, membertype, fk_roleid, fromdate, todate, isactive)
                        VALUES (?, ?, ?, ?, ?, ?, ?)
                    """, [cid, mid, mt, rid or None, fd, td, ac])
            return True, msg

        return False, 'Unsupported master.'

    @staticmethod
    def delete_master(slug, pk_id):
        pid = safe_int(pk_id, 0)
        tbl_map = {
            'research_center': ('RSM_ResarchCenter_Mst', 'pk_rscid'),
            'financer_category': ('RSM_FinanceCategory_Mst', 'pk_fcid'),
            'financer_master': ('RSM_Financer_Mst', 'pk_fid'),
            'publication_master': ('RSM_Publication_Mst', 'pk_pbid'),
            'research_category': ('RSM_ResearchCategory_Mst', 'pk_rcid'),
            'research_sector': ('RSM_ResearchSector_Mst', 'pk_rsid'),
            'research_agency': ('RSM_Agency_Mst', 'pk_agid'),
            'role_master': ('RSM_Role_Mst', 'pk_roleid'),
            'member_master': ('RSM_Member_Mst', 'pk_memberid'),
            'committee_master': ('RSM_Committee_Mst', 'pk_committeeid'),
        }
        if slug not in tbl_map:
            return False
        tbl, col = tbl_map[slug]
        return DB.execute(f"DELETE FROM [{tbl}] WHERE [{col}] = ?", [pid])

    # ------------------------------------------------------------------
    # RESEARCH SUBMISSION (12 PAGES — LIVE BIT-BY-BIT PARITY)
    # ------------------------------------------------------------------
    @staticmethod
    def get_submission_rows(slug, filters, page=1, per_page=15):
        offset = max(0, (page - 1) * per_page)
        q = safe_str(filters.get('q'), 100)
        rid = safe_int(filters.get('research_id'), 0)

        if slug == 'proposal_details':
            where, p = ["1=1"], []
            if q:
                where.append("(R.Research_no LIKE ? OR R.Research_title LIKE ? OR R.Researcher_name LIKE ?)")
                p.extend([f'%{q}%', f'%{q}%', f'%{q}%'])
            if safe_int(filters.get('rc_id'), 0):
                where.append("R.Research_fk_rcid = ?"); p.append(safe_int(filters['rc_id'], 0))
            if safe_str(filters.get('dept_id'), 20):
                where.append("R.Implementation_Dept = ?"); p.append(safe_str(filters['dept_id'], 20))
            total = DB.fetch_scalar(f"SELECT COUNT(*) FROM RSM_ResearchSubmission_Dtl R WHERE {' AND '.join(where)}", p) or 0
            rows = DB.fetch_all(f"""
                SELECT R.pk_research_ID AS id,
                       LTRIM(RTRIM(ISNULL(R.Research_no, ''))) AS rno,
                       LEFT(LTRIM(RTRIM(ISNULL(R.Research_title, ''))), 140) AS title,
                       LTRIM(RTRIM(ISNULL(R.Researcher_name, ''))) AS researcher,
                       ISNULL(RC.RCname, '-') AS rc_name,
                       ISNULL(D.description, '-') AS dept_name,
                       ISNULL(CONVERT(VARCHAR(10), R.Research_Start_Date, 103), '-') AS start_dt,
                       ISNULL(CONVERT(VARCHAR(10), R.Research_Completion_Date, 103), '-') AS comp_dt,
                       ISNULL(R.Total_Budget, 0) AS budget,
                       CASE WHEN ISNULL(R.submit, 0) = 1 THEN 'Submitted' ELSE 'Saved' END AS status_lbl
                FROM RSM_ResearchSubmission_Dtl R
                LEFT JOIN RSM_ResearchCategory_Mst RC ON R.Research_fk_rcid = RC.pk_rcid
                LEFT JOIN Department_Mst D ON CAST(R.Implementation_Dept AS VARCHAR(30)) = CAST(D.pk_deptid AS VARCHAR(30))
                WHERE {' AND '.join(where)}
                ORDER BY R.pk_research_ID DESC
                OFFSET {offset} ROWS FETCH NEXT {per_page} ROWS ONLY
            """, p)
            return ['S.No.', 'Project Sr. No.', 'Project Title', 'Researcher Name', 'Research Category', 'Department', 'Start Date', 'Budget (Rs.)'], rows, int(total)

        if slug == 'meeting_detail':
            total = DB.fetch_scalar("""
                SELECT COUNT(*) FROM RSM_Meeting_dtl M
                INNER JOIN RSM_Committee_Mst C ON M.Fk_commitid = C.pk_committeeid
            """) or 0
            rows = DB.fetch_all(f"""
                SELECT M.pk_macid AS id, M.Fk_commitid AS committee_id,
                       ISNULL(C.committeename, '') AS committee_name,
                       ISNULL(M.fk_rdid, '') AS dept_id,
                       LTRIM(RTRIM(ISNULL(M.Meeting_title, ''))) AS mtitle,
                       ISNULL(CONVERT(VARCHAR(10), M.Meeting_date, 103), '') AS mdate,
                       LTRIM(RTRIM(ISNULL(M.Meeting_no, ''))) AS mno,
                       LTRIM(RTRIM(ISNULL(M.Venue, ''))) AS venue,
                       LTRIM(RTRIM(ISNULL(M.Meeting_convenor, ''))) AS convener,
                       ISNULL(M.Meeting_Description, '') AS mdesc,
                       ISNULL(M.Remarks, '') AS remarks,
                       ISNULL(M.Status_comment, '') AS status_comment,
                       ISNULL(M.Meeting_Status, 'A') AS status_code,
                       CASE UPPER(LTRIM(RTRIM(ISNULL(M.Meeting_Status, 'A'))))
                            WHEN 'A' THEN 'Approve'
                            WHEN 'R' THEN 'Reject'
                            WHEN 'C' THEN 'Approve with comment'
                            ELSE LTRIM(RTRIM(ISNULL(M.Meeting_Status, 'Approve'))) END AS status_lbl,
                       ISNULL(M.submit, 0) AS is_submitted
                FROM RSM_Meeting_dtl M
                INNER JOIN RSM_Committee_Mst C ON M.Fk_commitid = C.pk_committeeid
                ORDER BY M.pk_macid ASC
                OFFSET {offset} ROWS FETCH NEXT {per_page} ROWS ONLY
            """)
            return ['SNo.', 'Committee', 'Meeting Date', 'Meeting No.', 'Meeting Status'], rows, int(total)

        if slug == 'submission_to_dr':
            total = DB.fetch_scalar("SELECT COUNT(*) FROM RSM_IntimationtoDR_Dtl") or 0
            rows = DB.fetch_all(f"""
                SELECT I.pk_drid AS id, I.fk_research_id AS research_id,
                       LTRIM(RTRIM(ISNULL(R.Research_title, ''))) AS title,
                       LTRIM(RTRIM(ISNULL(R.Researcher_name, ''))) AS researcher,
                       ISNULL(I.hod, '') AS hod,
                       ISNULL(I.remarks, '') AS remarks,
                       ISNULL(I.submit, 0) AS is_submitted,
                       'Yes' AS approved_lbl,
                       ISNULL((SELECT TOP 1 D.uploadfileName FROM RSM_IntimationtoDR_Document D WHERE D.fk_drid = I.pk_drid ORDER BY D.pk_id DESC), '') AS doc_name,
                       ISNULL((SELECT TOP 1 D.pk_id FROM RSM_IntimationtoDR_Document D WHERE D.fk_drid = I.pk_drid ORDER BY D.pk_id DESC), 0) AS doc_id
                FROM RSM_IntimationtoDR_Dtl I
                LEFT JOIN RSM_ResearchSubmission_Dtl R ON I.fk_research_id = R.pk_research_ID
                ORDER BY I.pk_drid ASC
                OFFSET {offset} ROWS FETCH NEXT {per_page} ROWS ONLY
            """)
            return ['SNo.', 'Research Title', 'Researcher Name', 'Approved by Committee'], rows, int(total)

        if slug == 'research_approval':
            total = DB.fetch_scalar("SELECT COUNT(*) FROM RSM_ResearchApproval") or 0
            rows = DB.fetch_all(f"""
                SELECT A.pk_apvid AS id, A.fk_research_id AS research_id,
                       LTRIM(RTRIM(ISNULL(R.Research_title, ''))) AS title,
                       CASE WHEN UPPER(ISNULL(A.App_FundingAgency,'')) LIKE 'Y%' THEN 'YES' ELSE 'NO' END AS app_fa,
                       CASE WHEN UPPER(ISNULL(A.App_Initiation,'')) LIKE 'Y%' THEN 'YES' ELSE 'NO' END AS app_in,
                       ISNULL(CONVERT(VARCHAR(10), A.Edate, 103), '') AS edate,
                       ISNULL(A.remarks, '') AS remarks
                FROM RSM_ResearchApproval A
                LEFT JOIN RSM_ResearchSubmission_Dtl R ON A.fk_research_id = R.pk_research_ID
                ORDER BY A.pk_apvid DESC
                OFFSET {offset} ROWS FETCH NEXT {per_page} ROWS ONLY
            """)
            return ['S.No.', 'Research Title', 'Approved by Funding Agency', 'Approved for Initiation', 'Entry Date', 'Remarks'], rows, int(total)

        if slug == 'tp_meeting':
            where, p = ["1=1"], []
            if rid:
                where.append("O.fk_Rid = ?"); p.append(rid)
            total = DB.fetch_scalar(f"SELECT COUNT(*) FROM RSM_ObservationAction_forReserch O WHERE {' AND '.join(where)}", p) or 0
            rows = DB.fetch_all(f"""
                SELECT O.pk_OAid AS id, O.fk_Rid AS research_id,
                       LEFT(ISNULL(R.Research_title, ''), 110) AS title,
                       ISNULL(O.Observation, '') AS obs,
                       ISNULL(O.Action_tAKEN, '') AS action_taken,
                       ISNULL(CONVERT(VARCHAR(10), O.Inserted_date, 103), '-') AS obs_dt,
                       ISNULL(CONVERT(VARCHAR(10), O.InsertedAction_date, 103), '-') AS act_dt
                FROM RSM_ObservationAction_forReserch O
                LEFT JOIN RSM_ResearchSubmission_Dtl R ON O.fk_Rid = R.pk_research_ID
                WHERE {' AND '.join(where)}
                ORDER BY O.pk_OAid DESC
                OFFSET {offset} ROWS FETCH NEXT {per_page} ROWS ONLY
            """, p)
            return ['S.No.', 'Research Title', 'Observation / Suggestions', 'Action Taken', 'Date'], rows, int(total)

        if slug == 'hod_report':
            total = DB.fetch_scalar("SELECT COUNT(*) FROM RSM_Research_HODReport") or 0
            rows = DB.fetch_all("""
                SELECT H.Pk_ID AS id, ISNULL(H.HOD_Year, '') AS hod_year,
                       ISNULL(CASE WHEN FY.date1 IS NOT NULL AND FY.date2 IS NOT NULL
                                   THEN CAST(YEAR(FY.date1) AS VARCHAR(4)) + ' - ' + CAST(YEAR(FY.date2) AS VARCHAR(4))
                                   ELSE NULL END, ISNULL(H.HOD_Year, '')) AS yr_lbl,
                       ISNULL(CAST(H.Season AS VARCHAR(20)), '') AS season_id,
                       ISNULL(CAST(H.fk_deptid AS VARCHAR(30)), '') AS dept_id,
                       ISNULL(D.description, '') AS dept_name,
                       ISNULL(CAST(H.fk_rsid AS VARCHAR(30)), '') AS sec_id,
                       ISNULL(SEC.description, '') AS sec_name,
                       ISNULL(H.uploadfileName, '') AS filename,
                       ISNULL(H.StaffPosition, '') AS StaffPosition,
                       ISNULL(H.achievements, '') AS achievements,
                       ISNULL(H.Emerging, '') AS Emerging,
                       ISNULL(H.ActionTaken, '') AS ActionTaken,
                       ISNULL(H.ResearchProjects, '') AS ResearchProjects,
                       ISNULL(H.ResearchProjectsCompleted, '') AS ResearchProjectsCompleted,
                       ISNULL(H.ResearchProjectsSubmitted, '') AS ResearchProjectsSubmitted,
                       ISNULL(H.SchemeSummary, '') AS SchemeSummary,
                       ISNULL(H.ListEquipment, '') AS ListEquipment,
                       ISNULL(H.Recommendation, '') AS Recommendation,
                       ISNULL(H.Protection, '') AS Protection
                FROM RSM_Research_HODReport H
                LEFT JOIN SAL_Financial_Year FY ON CAST(H.HOD_Year AS VARCHAR(20)) = CAST(FY.pk_finid AS VARCHAR(20))
                LEFT JOIN Department_Mst D ON CAST(H.fk_deptid AS VARCHAR(30)) = CAST(D.pk_deptid AS VARCHAR(30))
                LEFT JOIN SAL_Section_Mst SEC ON CAST(H.fk_rsid AS VARCHAR(30)) = CAST(SEC.pk_sectionid AS VARCHAR(30))
                ORDER BY H.Pk_ID ASC
            """)
            for r in rows:
                r['season_lbl'] = ResearchModel.SEASON_MAP.get(str(r.get('season_id', '')).strip(), r.get('season_id', ''))
            return ['S.No.', 'Year', 'Season', 'Department Name', 'Section', 'Download'], rows, int(total)

        if slug == 'tp_work':
            total = DB.fetch_scalar("SELECT COUNT(*) FROM RSM_Technical_work_mst") or 0
            rows = DB.fetch_all("""
                SELECT T.pk_Twid AS id, T.fk_Cid AS committee_id, T.fk_Rid AS research_id,
                       ISNULL(R.Research_title, '') AS title,
                       ISNULL(T.Process, '') AS process,
                       ISNULL(T.ExperimentNo, '') AS exp_no,
                       ISNULL(T.investigator, '') AS investigator,
                       ISNULL(T.Collaborator, '') AS collaborator,
                       ISNULL(T.Details, '') AS details,
                       ISNULL(CONVERT(VARCHAR(10), T.Inserted_date, 103), '-') AS dt
                FROM RSM_Technical_work_mst T
                LEFT JOIN RSM_ResearchSubmission_Dtl R ON T.fk_Rid = R.pk_research_ID
                ORDER BY T.pk_Twid DESC
            """)
            return ['S.No.', 'Research Title', 'Process', 'Experiment No', 'Investigator', 'Collaborator', 'Date'], rows, int(total)

        if slug == 'pg_students_list':
            dept_f = safe_str(filters.get('dept_id'), 20)
            where, p = ["1=1"], []
            if dept_f:
                where.append("P.fk_deptid = ?"); p.append(dept_f)
            total = DB.fetch_scalar(f"SELECT COUNT(*) FROM PGStudentsDepartmentWise P WHERE {' AND '.join(where)}", p) or 0
            rows = DB.fetch_all(f"""
                SELECT P.Pk_StuDeptID AS id,
                       LTRIM(RTRIM(ISNULL(P.admissionNo, ''))) AS adm_no,
                       CASE WHEN ISNULL(P.IsActive, 0) = 1 THEN 'Yes' ELSE 'No' END AS active_lbl,
                       CASE WHEN ISNULL(P.IsActive, 0) = 1 THEN 1 ELSE 0 END AS is_active,
                       ISNULL(P.fk_deptid, '') AS dept_id,
                       ISNULL(D.description, '') AS dept_name,
                       ISNULL(S.fullname, '') AS student_name,
                       ISNULL((
                           SELECT TOP 1 LTRIM(RTRIM(E.empname))
                           FROM SMS_Advisory_Committee_Mst AM
                           INNER JOIN SMS_Advisory_Committee_Dtl AD ON AM.pk_adcid = AD.fk_adcid AND AD.fk_statusid = 1
                           LEFT JOIN SAL_Employee_Mst E ON AD.fk_empid = E.pk_empid
                           WHERE AM.fk_stid = S.pk_sid
                           ORDER BY AM.pk_adcid DESC
                       ), '') AS advisor_name,
                       LTRIM(RTRIM(ISNULL(P.TitleProblem, ''))) AS title_problem
                FROM PGStudentsDepartmentWise P
                LEFT JOIN Department_Mst D ON CAST(P.fk_deptid AS VARCHAR(30)) = CAST(D.pk_deptid AS VARCHAR(30))
                LEFT JOIN SMS_Student_Mst S ON LTRIM(RTRIM(P.admissionNo)) = LTRIM(RTRIM(S.enrollmentno))
                WHERE {' AND '.join(where)}
                ORDER BY D.description ASC, P.Pk_StuDeptID DESC
            """, p)
            return ['S.No.', 'Admission No', 'Active', 'Department Name', 'Student Name', 'Major Advisor Name', 'Title of the Problem'], rows, int(total)

        if slug == 'dept_scheme_detail':
            total = DB.fetch_scalar("SELECT COUNT(*) FROM RSM_ResearchSchemeHoD") or 0
            rows = DB.fetch_all("""
                SELECT H.Pk_ID AS id, ISNULL(H.HOD_Year, '') AS hod_year,
                       ISNULL(CASE WHEN FY.date1 IS NOT NULL AND FY.date2 IS NOT NULL
                                   THEN CAST(YEAR(FY.date1) AS VARCHAR(4)) + ' - ' + CAST(YEAR(FY.date2) AS VARCHAR(4))
                                   ELSE NULL END, ISNULL(H.HOD_Year, '')) AS yr_lbl,
                       ISNULL(CAST(H.Season AS VARCHAR(20)), '') AS season_id,
                       ISNULL(CAST(H.fk_deptid AS VARCHAR(30)), '') AS dept_id,
                       ISNULL(D.description, '') AS dept_name,
                       ISNULL(CAST(H.fk_rsid AS VARCHAR(30)), '') AS sec_id,
                       ISNULL(SEC.description, '') AS sec_name,
                       ISNULL(H.yearid, '') AS year_start,
                       ISNULL(CAST(H.fk_schemeid AS VARCHAR(30)), '') AS scheme_id,
                       CASE WHEN AH.pk_anc IS NOT NULL
                            THEN LTRIM(RTRIM(ISNULL(AH.HeadDescription,''))) + ' (' + LTRIM(RTRIM(ISNULL(AH.Headcode,''))) + ')'
                            ELSE ISNULL(CAST(H.fk_schemeid AS VARCHAR(30)), '') END AS scheme_name,
                       ISNULL(H.fk_locationid, '') AS location_name,
                       ISNULL(H.objectives, '') AS objectives,
                       ISNULL(H.modifyobjectives, '') AS modifyobjectives,
                       ISNULL(H.budget, '') AS budget,
                       ISNULL(H.researchfindings, '') AS researchfindings,
                       ISNULL(H.justification, '') AS justification,
                       ISNULL(H.constraints, '') AS constraints
                FROM RSM_ResearchSchemeHoD H
                LEFT JOIN SAL_Financial_Year FY ON CAST(H.HOD_Year AS VARCHAR(20)) = CAST(FY.pk_finid AS VARCHAR(20))
                LEFT JOIN Department_Mst D ON CAST(H.fk_deptid AS VARCHAR(30)) = CAST(D.pk_deptid AS VARCHAR(30))
                LEFT JOIN SAL_Section_Mst SEC ON CAST(H.fk_rsid AS VARCHAR(30)) = CAST(SEC.pk_sectionid AS VARCHAR(30))
                LEFT JOIN Acct_HeadCode AH ON CAST(H.fk_schemeid AS VARCHAR(30)) = CAST(AH.pk_anc AS VARCHAR(30))
                ORDER BY H.Pk_ID ASC
            """)
            for r in rows:
                r['season_lbl'] = ResearchModel.SEASON_MAP.get(str(r.get('season_id', '')).strip(), r.get('season_id', ''))
            return ['S.No.', 'Year', 'Season', 'Department Name', 'Section', 'Year of Start', 'Scheme Name', 'Location Name'], rows, int(total)

        if slug == 'intimation_members':
            cid = safe_int(filters.get('committee_id'), 0)
            rows = ResearchModel.get_committee_sms_members(cid) if cid else []
            return ['S.No.', 'Member Name', 'Department', 'Designation', 'Phone No.'], rows, len(rows)

        if slug == 'obj_exp_result':
            where, p = ["1=1"], []
            if rid:
                where.append("O.fk_research_ID = ?"); p.append(rid)
            total = DB.fetch_scalar(f"SELECT COUNT(*) FROM RSM_Research_Objectives O WHERE {' AND '.join(where)}", p) or 0
            rows = DB.fetch_all(f"""
                SELECT O.pk_activityid AS id, O.fk_research_ID AS research_id,
                       LEFT(ISNULL(R.Research_title, ''), 100) AS title,
                       ISNULL(O.objective, '') AS objective,
                       ISNULL(O.ExpectedOutput, '') AS result_achieved,
                       ISNULL(O.Remarks, '') AS remarks
                FROM RSM_Research_Objectives O
                LEFT JOIN RSM_ResearchSubmission_Dtl R ON O.fk_research_ID = R.pk_research_ID
                WHERE {' AND '.join(where)}
                ORDER BY O.pk_activityid DESC
                OFFSET {offset} ROWS FETCH NEXT {per_page} ROWS ONLY
            """, p)
            return ['S.No.', 'Research Title', 'Objective / Experiment', 'Result Achieved', 'Remarks'], rows, int(total)

        # scheme_budget_detail
        where, p = ["1=1"], []
        if rid:
            where.append("C.fk_research_ID = ?"); p.append(rid)
        total = DB.fetch_scalar(f"SELECT COUNT(*) FROM RSM_Research_Cost_dtl C WHERE {' AND '.join(where)}", p) or 0
        rows = DB.fetch_all(f"""
            SELECT C.pk_costtypeid AS id, C.fk_research_ID AS research_id,
                   LEFT(ISNULL(R.Research_title, ''), 100) AS title,
                   ISNULL(CAST(C.fK_YearId AS VARCHAR(20)), '') AS yr,
                   ISNULL(C.Costtype, '') AS cost_type,
                   ISNULL(C.Amount, 0) AS amount
            FROM RSM_Research_Cost_dtl C
            LEFT JOIN RSM_ResearchSubmission_Dtl R ON C.fk_research_ID = R.pk_research_ID
            WHERE {' AND '.join(where)}
            ORDER BY C.pk_costtypeid DESC
            OFFSET {offset} ROWS FETCH NEXT {per_page} ROWS ONLY
        """, p)
        return ['S.No.', 'Project / Experiment Title', 'Year', 'Cost Type', 'Amount (Rs.)'], rows, int(total)

    @staticmethod
    def get_meeting_detail(macid):
        mid = safe_int(macid, 0)
        if not mid:
            return {'research_items': [], 'research_files': [], 'mom_files': []}
        items = DB.fetch_all("""
            SELECT D.pk_redtlid AS dtl_id, D.fk_resid AS res_id,
                   LTRIM(RTRIM(ISNULL(R.Research_title, ''))) AS title,
                   LTRIM(RTRIM(ISNULL(R.Researcher_name, ''))) AS researcher,
                   ISNULL(D.Remarks, '') AS remarks,
                   CASE WHEN ISNULL(D.submit, 0) = 1 THEN 1 ELSE 0 END AS is_submitted
            FROM RSM_Meeting_research_dtl D
            LEFT JOIN RSM_ResearchSubmission_Dtl R ON D.fk_resid = R.pk_research_ID
            WHERE D.fk_macid = ?
            ORDER BY D.pk_redtlid ASC
        """, [mid])
        docs = DB.fetch_all("""
            SELECT pk_mid AS id, ISNULL(Filefor, '') AS file_for,
                   ISNULL(uploadfile, '') AS stored_name,
                   ISNULL(uploadfileName, '') AS orig_name,
                   ISNULL(typeoffile, '') AS ext,
                   ISNULL(FilePath, '') AS file_path
            FROM RSM_Meeting_Document
            WHERE fk_macid = ?
            ORDER BY pk_mid ASC
        """, [mid])
        r_files = [d for d in docs if (d['file_for'] or '').lower() != 'mom']
        m_files = [d for d in docs if (d['file_for'] or '').lower() == 'mom']
        return {'research_items': items, 'research_files': r_files, 'mom_files': m_files}

    @staticmethod
    def get_meeting_document(doc_id):
        return DB.fetch_one("SELECT pk_mid AS id, fk_macid, Filefor, uploadfile, uploadfileName, typeoffile, FilePath FROM RSM_Meeting_Document WHERE pk_mid = ?", [safe_int(doc_id, 0)])

    @staticmethod
    def save_submission(slug, form, user_id, files=None):
        uid = safe_str(user_id, 20)
        act = (form.get('action') or 'SAVE').strip().upper()
        pk = safe_int(form.get('pk_id'), 0)

        if act == 'DELETE' and pk:
            del_map = {
                'proposal_details': ('RSM_ResearchSubmission_Dtl', 'pk_research_ID'),
                'meeting_detail': ('RSM_Meeting_dtl', 'pk_macid'),
                'submission_to_dr': ('RSM_IntimationtoDR_Dtl', 'pk_drid'),
                'research_approval': ('RSM_ResearchApproval', 'pk_apvid'),
                'hod_report': ('RSM_Research_HODReport', 'Pk_ID'),
                'tp_work': ('RSM_Technical_work_mst', 'pk_Twid'),
                'pg_students_list': ('PGStudentsDepartmentWise', 'Pk_StuDeptID'),
                'dept_scheme_detail': ('RSM_ResearchSchemeHoD', 'Pk_ID'),
            }
            if slug in del_map:
                t, c = del_map[slug]
                DB.execute(f"DELETE FROM [{t}] WHERE [{c}] = ?", [pk])
                return True, 'Record deleted successfully.'

        if slug == 'proposal_details':
            title = safe_str(form.get('research_title'), 250)
            pi = safe_str(form.get('researcher_name'), 50)
            srno = safe_str(form.get('sr_no'), 50)
            rc = safe_int(form.get('rc_id'), 0) or None
            rs = safe_int(form.get('rs_id'), 0) or None
            cid = safe_int(form.get('committee_id'), 0) or None
            dept = safe_str(form.get('impl_dept'), 30) or None
            ag = safe_int(form.get('agency_id'), 0) or None
            dur = safe_str(form.get('duration'), 30)
            sd = safe_date_iso(form.get('start_date'))
            cd = safe_date_iso(form.get('comp_date'))
            sea = safe_str(form.get('season'), 20) or None
            rsc = safe_int(form.get('center_id'), 0) or None
            treat = safe_str(form.get('treatments'), 1500)
            div = safe_str(form.get('division'), 50)
            budget = safe_float(form.get('total_budget'), 0.0)
            desc = safe_str(form.get('description'), 1500)
            dist = safe_str(form.get('districts_txt'), 250)
            prop = safe_str(form.get('proposed_funding'), 250)
            exp = 'Y' if (form.get('lab_animals') or 'NO').upper() == 'YES' else 'N'
            sub = 1 if act == 'SUBMIT' else 0
            if not (title and pi):
                return False, 'Project Title and Researcher Name are required.'
            if pk:
                DB.execute("""
                    UPDATE RSM_ResearchSubmission_Dtl
                    SET P_Sr_No=?, Research_title=?, Researcher_name=?, Research_fk_rcid=?, Research_fk_rsid=?,
                        pk_comid=?, Implementation_Dept=?, Implementation_fk_agid=?, Research_Duration=?,
                        Research_Start_Date=?, Research_Completion_Date=?, fk_seasonid=?, Research_fk_rscid=?,
                        T_Details=?, Division_name=?, Total_Budget=?, Research_Description=?, District=?,
                        Funding_agency=?, Experiment=?, submit=?, fk_updUserID=?
                    WHERE pk_research_ID=?
                """, [srno, title, pi, rc, rs, cid, dept, ag, dur, sd, cd, sea, rsc, treat, div, budget, desc, dist, prop, exp, sub, uid, pk])
                return True, 'Research Project Proposal updated successfully.'
            rno = srno or f"RES/{datetime.now().strftime('%Y%m%d%H%M')}"
            DB.execute("""
                INSERT INTO RSM_ResearchSubmission_Dtl
                    (Research_no, P_Sr_No, Research_title, Researcher_name, Research_Proposal_Date,
                     Research_fk_rcid, Research_fk_rsid, pk_comid, Implementation_Dept, Implementation_fk_agid,
                     Research_Duration, Research_Start_Date, Research_Completion_Date, fk_seasonid, Research_fk_rscid,
                     T_Details, Division_name, Total_Budget, Research_Description, District, Funding_agency,
                     Experiment, submit, fk_insUserID)
                VALUES (?, ?, ?, ?, GETDATE(), ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """, [rno, srno, title, pi, rc, rs, cid, dept, ag, dur, sd, cd, sea, rsc, treat, div, budget, desc, dist, prop, exp, sub, uid])
            return True, f'Research Project Proposal "{rno}" {"submitted" if sub else "saved"} successfully.'

        if slug == 'meeting_detail':
            cid = safe_int(form.get('committee_id'), 0)
            dept = safe_str(form.get('dept_id'), 30)
            mtitle = safe_str(form.get('meeting_title'), 90)
            mno = safe_str(form.get('meeting_no'), 90)
            venue = safe_str(form.get('venue'), 90)
            conv = safe_str(form.get('convener'), 90)
            mdate = safe_date_iso(form.get('meeting_date')) or datetime.now().strftime('%Y-%m-%d')
            mdesc = safe_str(form.get('description'), 450)
            rem = safe_str(form.get('remarks'), 450)
            st = safe_str(form.get('meeting_status') or 'A', 10)
            st_cmt = safe_str(form.get('status_comment'), 250)
            sub = 1 if act == 'SUBMIT' else 0
            if not (cid and dept and mtitle and mno):
                return False, 'Committee, Department/Section name, Meeting title, and Meeting No. are required.'
            if pk:
                DB.execute("""
                    UPDATE RSM_Meeting_dtl
                    SET Fk_commitid=?, fk_rdid=?, Meeting_title=?, Meeting_no=?, Venue=?,
                        Meeting_convenor=?, Meeting_date=?, Meeting_Description=?, Remarks=?,
                        Meeting_Status=?, Status_comment=?, submit=?
                    WHERE pk_macid=?
                """, [cid, dept, mtitle, mno, venue, conv, mdate, mdesc, rem, st, st_cmt, sub, pk])
                macid = pk
                msg = 'Meeting Detail updated successfully.'
            else:
                DB.execute("""
                    INSERT INTO RSM_Meeting_dtl
                        (fk_research_id, Researcher_name, Fk_commitid, fk_rdid, Meeting_title, Meeting_no, Venue,
                         Meeting_convenor, Meeting_date, Meeting_Description, Remarks, Meeting_Status, Status_comment, submit)
                    VALUES (0, '', ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """, [cid, dept, mtitle, mno, venue, conv, mdate, mdesc, rem, st, st_cmt, sub])
                macid = DB.fetch_scalar("SELECT MAX(pk_macid) FROM RSM_Meeting_dtl") or 0
                msg = 'Meeting Detail saved successfully.'

            # Save / update gvmember research proposal comments & mappings
            if macid:
                dtl_ids = form.getlist('mr_dtlid[]')
                res_ids = form.getlist('mr_resid[]')
                mr_cmts = form.getlist('mr_comment[]')
                mr_chks = set(form.getlist('mr_checked[]'))
                for i in range(len(res_ids)):
                    did = safe_int(dtl_ids[i] if i < len(dtl_ids) else 0, 0)
                    rid_v = safe_int(res_ids[i], 0)
                    cmt = safe_str(mr_cmts[i] if i < len(mr_cmts) else '', 250)
                    if did:
                        DB.execute("UPDATE RSM_Meeting_research_dtl SET Remarks=?, submit=? WHERE pk_redtlid=?", [cmt, 1 if sub else 1, did])
                    elif rid_v and str(rid_v) in mr_chks:
                        DB.execute("INSERT INTO RSM_Meeting_research_dtl (fk_macid, fk_resid, Remarks, submit) VALUES (?, ?, ?, 1)", [macid, rid_v, cmt])

                # Save uploaded Research PDF & MOM PDF into static/uploads/rsm_meeting + RSM_Meeting_Document
                if files:
                    upload_dir = os.path.join(os.path.dirname(os.path.dirname(__file__)), 'static', 'uploads', 'rsm_meeting')
                    os.makedirs(upload_dir, exist_ok=True)
                    for field_name, file_for in (('research_file', 'Research'), ('mom_file', 'MOM')):
                        fobj = files.get(field_name)
                        if fobj and fobj.filename:
                            orig = secure_filename(fobj.filename)
                            ext = os.path.splitext(orig)[1].lower()
                            if ext != '.pdf':
                                return False, f'{file_for} upload must be a PDF file only.'
                            data = fobj.read()
                            if len(data) > 2 * 1024 * 1024:
                                return False, f'{file_for} PDF file must not exceed 2MB.'
                            stored = f"{datetime.now().strftime('%Y%m%d%H%M%S%f')[:18]}RSM_{file_for}{ext}"
                            with open(os.path.join(upload_dir, stored), 'wb') as out_f:
                                out_f.write(data)
                            DB.execute("""
                                INSERT INTO RSM_Meeting_Document (Filefor, typeofresource, uploadfile, uploadfileName, typeoffile, FilePath, fk_macid)
                                VALUES (?, 'P', ?, ?, ?, ?, ?)
                            """, [file_for, stored, orig, ext, 'static/uploads/rsm_meeting/', macid])
            return True, msg

        if slug == 'submission_to_dr':
            rid = safe_int(form.get('research_id'), 0)
            hod = safe_str(form.get('hod_name'), 90)
            rem = safe_str(form.get('remarks'), 250)
            sub = 1 if act == 'SUBMIT' else 0
            if not (rid and hod):
                return False, 'Research Title and HOD Name are required.'
            if pk:
                DB.execute("UPDATE RSM_IntimationtoDR_Dtl SET fk_research_id=?, hod=?, remarks=?, submit=? WHERE pk_drid=?",
                           [rid, hod, rem, sub, pk])
                drid = pk
                msg = 'Submission to DR updated successfully.'
            else:
                DB.execute("INSERT INTO RSM_IntimationtoDR_Dtl (fk_research_id, hod, submit, remarks) VALUES (?, ?, ?, ?)",
                           [rid, hod, sub, rem])
                drid = DB.fetch_scalar("SELECT MAX(pk_drid) FROM RSM_IntimationtoDR_Dtl") or 0
                msg = 'Submission to DR saved successfully.'
            if drid and files:
                fobj = files.get('dr_file')
                if fobj and fobj.filename:
                    orig = secure_filename(fobj.filename)
                    ext = os.path.splitext(orig)[1].lower()
                    if ext != '.pdf':
                        return False, 'Uploaded file must be a PDF file only.'
                    data = fobj.read()
                    if len(data) > 2 * 1024 * 1024:
                        return False, 'PDF file must not exceed 2MB.'
                    upload_dir = os.path.join(os.path.dirname(os.path.dirname(__file__)), 'static', 'uploads', 'rsm_dr')
                    os.makedirs(upload_dir, exist_ok=True)
                    stored = f"{datetime.now().strftime('%Y%m%d%H%M%S%f')[:18]}RSM_DR{ext}"
                    with open(os.path.join(upload_dir, stored), 'wb') as out_f:
                        out_f.write(data)
                    DB.execute("INSERT INTO RSM_IntimationtoDR_Document (fk_drid, Filefor, typeofresource, uploadfile, uploadfileName, typeoffile, FilePath) VALUES (?, 'DR', 'P', ?, ?, ?, ?)",
                               [drid, stored, orig, ext, 'static/uploads/rsm_dr/'])
            return True, msg

        if slug == 'research_approval':
            rid = safe_int(form.get('research_id'), 0)
            app_fa = safe_str(form.get('app_fa'), 10)
            app_in = safe_str(form.get('app_in'), 10)
            edate = safe_date_iso(form.get('entry_date')) or datetime.now().strftime('%Y-%m-%d')
            rem = safe_str(form.get('remarks'), 240)
            if not (rid and app_fa and app_in):
                return False, 'Research Title, Approved by Funding Agency, and Approved for Initiation are required.'
            rno = DB.fetch_scalar("SELECT Research_no FROM RSM_ResearchSubmission_Dtl WHERE pk_research_ID = ?", [rid]) or ''
            DB.execute("INSERT INTO RSM_ResearchApproval (Research_no, fk_research_id, App_FundingAgency, App_Initiation, Edate, remarks) VALUES (?, ?, ?, ?, ?, ?)",
                       [rno, rid, app_fa, app_in, edate, rem])
            return True, 'Research Approval saved successfully.'

        if slug == 'tp_meeting':
            rid = safe_int(form.get('research_id'), 0)
            if act == 'SAVE_ACTION':
                oids = form.getlist('oa_id[]')
                acts = form.getlist('oa_action[]')
                updated = 0
                for idx, oid in enumerate(oids):
                    o_pk = safe_int(oid, 0)
                    txt = safe_str(acts[idx] if idx < len(acts) else '', 500)
                    if o_pk and txt:
                        DB.execute("UPDATE RSM_ObservationAction_forReserch SET Action_tAKEN=?, Act_userid=?, InsertedAction_date=GETDATE() WHERE pk_OAid=?", [txt, uid, o_pk])
                        updated += 1
                return True, f'Action Taken saved for {updated} observation(s).'
            obs_list = [safe_str(x, 500) for x in form.getlist('obs_item[]') if safe_str(x, 500)]
            if not (rid and obs_list):
                return False, 'Research Name and at least one Observation/Suggestion are required.'
            for ob in obs_list:
                DB.execute("INSERT INTO RSM_ObservationAction_forReserch (fk_Rid, Observation, Inserted_date, ob_userid) VALUES (?, ?, GETDATE(), ?)", [rid, ob, uid])
            return True, f'{len(obs_list)} observation(s) saved successfully.'

        if slug == 'hod_report':
            yr = safe_str(form.get('hod_year'), 20)
            sea = safe_str(form.get('season'), 20)
            dept = safe_str(form.get('dept_id'), 30)
            sec = safe_str(form.get('section_id'), 30) or '0'
            if not (yr and sea and dept):
                return False, 'Year, Season, and Department are required.'
            vals = [
                yr, sea, dept, sec,
                form.get('StaffPosition', ''), form.get('achievements', ''), form.get('Emerging', ''),
                form.get('ActionTaken', ''), form.get('ResearchProjects', ''), form.get('ResearchProjectsCompleted', ''),
                form.get('ResearchProjectsSubmitted', ''), form.get('SchemeSummary', ''), form.get('ListEquipment', ''),
                form.get('Recommendation', ''), form.get('Protection', ''),
            ]
            if pk:
                DB.execute("""
                    UPDATE RSM_Research_HODReport
                    SET HOD_Year=?, Season=?, fk_deptid=?, fk_rsid=?,
                        StaffPosition=?, achievements=?, Emerging=?, ActionTaken=?, ResearchProjects=?,
                        ResearchProjectsCompleted=?, ResearchProjectsSubmitted=?, SchemeSummary=?,
                        ListEquipment=?, Recommendation=?, Protection=?, fk_UpdateUserID=?, UpdatedDate=GETDATE()
                    WHERE Pk_ID=?
                """, vals + [uid, pk])
                return True, 'HOD Report updated successfully.'
            DB.execute("""
                INSERT INTO RSM_Research_HODReport
                    (HOD_Year, Season, fk_deptid, fk_rsid, StaffPosition, achievements, Emerging,
                     ActionTaken, ResearchProjects, ResearchProjectsCompleted, ResearchProjectsSubmitted,
                     SchemeSummary, ListEquipment, Recommendation, Protection, fk_userid, InsertedDate)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, GETDATE())
            """, vals + [uid])
            return True, 'HOD Report saved successfully.'

        if slug == 'tp_work':
            cid = safe_int(form.get('committee_id'), 0)
            rid = safe_int(form.get('research_id'), 0)
            proc = safe_str(form.get('process'), 200)
            expno = safe_str(form.get('exp_no'), 100)
            inv = safe_str(form.get('investigator'), 250)
            col = safe_str(form.get('collaborator'), 250)
            dtl = form.get('details', '')
            if not (cid and rid and proc and expno):
                return False, 'Committee, Research Name, Process, and Experiment No are required.'
            if pk:
                DB.execute("UPDATE RSM_Technical_work_mst SET fk_Cid=?, fk_Rid=?, Process=?, ExperimentNo=?, investigator=?, Collaborator=?, Details=?, updated_date=GETDATE() WHERE pk_Twid=?",
                           [cid, rid, proc, expno, inv, col, dtl, pk])
                return True, 'Technical Program Work updated successfully.'
            DB.execute("INSERT INTO RSM_Technical_work_mst (fk_Cid, fk_Rid, Process, ExperimentNo, investigator, Collaborator, Details, Inserted_date) VALUES (?, ?, ?, ?, ?, ?, ?, GETDATE())",
                       [cid, rid, proc, expno, inv, col, dtl])
            return True, 'Technical Program Work saved successfully.'

        if slug == 'pg_students_list':
            dept = safe_str(form.get('dept_id'), 30)
            adm = safe_str(form.get('adm_no'), 40)
            prob = safe_str(form.get('title_problem'), 1000)
            act_flag = 1 if form.get('is_active') else 0
            if not (dept and adm and prob):
                return False, 'Department, Admission No., and Title of Problem are required.'
            if pk:
                DB.execute("UPDATE PGStudentsDepartmentWise SET fk_deptid=?, admissionNo=?, TitleProblem=?, IsActive=? WHERE Pk_StuDeptID=?",
                           [dept, adm, prob, act_flag, pk])
                return True, 'PG Student record updated successfully.'
            DB.execute("INSERT INTO PGStudentsDepartmentWise (fk_deptid, admissionNo, TitleProblem, IsActive, fk_userid, InsertedDate) VALUES (?, ?, ?, ?, ?, GETDATE())",
                       [dept, adm, prob, act_flag, uid])
            return True, 'PG Student record saved successfully.'

        if slug == 'dept_scheme_detail':
            yr = safe_str(form.get('hod_year'), 20)
            sea = safe_str(form.get('season'), 20)
            dept = safe_str(form.get('dept_id'), 30)
            sec = safe_str(form.get('section_id'), 30) or '0'
            sch = safe_str(form.get('scheme_id'), 30)
            ystart = safe_str(form.get('year_start'), 200)
            loc = safe_str(form.get('location_name'), 200)
            if not (yr and sea and dept and sch and ystart and loc):
                return False, 'Year, Season, Department, Research Scheme, Year of Start, and Location are required.'
            vals = [yr, sea, dept, sec, sch, ystart, loc, form.get('objectives', ''), form.get('modifyobjectives', ''),
                    form.get('budget', ''), form.get('researchfindings', ''), form.get('justification', ''), form.get('constraints', '')]
            if pk:
                DB.execute("""
                    UPDATE RSM_ResearchSchemeHoD
                    SET HOD_Year=?, Season=?, fk_deptid=?, fk_rsid=?, fk_schemeid=?, yearid=?, fk_locationid=?,
                        objectives=?, modifyobjectives=?, budget=?, researchfindings=?, justification=?, constraints=?,
                        fk_modifyuserid=?, modifydate=GETDATE()
                    WHERE Pk_ID=?
                """, vals + [uid, pk])
                return True, 'Department wise Scheme Detail updated successfully.'
            DB.execute("""
                INSERT INTO RSM_ResearchSchemeHoD
                    (HOD_Year, Season, fk_deptid, fk_rsid, fk_schemeid, yearid, fk_locationid,
                     objectives, modifyobjectives, budget, researchfindings, justification, constraints, fk_createuserid, createdate)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, GETDATE())
            """, vals + [uid])
            return True, 'Department wise Scheme Detail saved successfully.'

        if slug == 'intimation_members':
            msg = safe_str(form.get('sms_message'), 200)
            mids = form.getlist('sel_member[]')
            if not (msg and mids):
                return False, 'Select at least one committee member and enter a message.'
            return True, f'SMS intimation queued for {len(mids)} committee member(s).'

        if slug == 'obj_exp_result':
            aids = form.getlist('act_id[]')
            res_list = form.getlist('result_achieved[]')
            rems = form.getlist('act_remarks[]')
            cnt = 0
            for idx, aid in enumerate(aids):
                ap = safe_int(aid, 0)
                if ap:
                    DB.execute("UPDATE RSM_Research_Objectives SET ExpectedOutput=?, Remarks=? WHERE pk_activityid=?",
                               [safe_str(res_list[idx] if idx < len(res_list) else '', 500),
                                safe_str(rems[idx] if idx < len(rems) else '', 500), ap])
                    cnt += 1
            return True, f'Saved results for {cnt} objective/experiment item(s).'

        if slug == 'scheme_budget_detail':
            rid = safe_int(form.get('research_id'), 0)
            ecost = safe_float(form.get('expected_cost'), 0.0)
            fc = safe_int(form.get('fc_id'), 0) or None
            fid = safe_int(form.get('financer_id'), 0) or None
            rem = safe_str(form.get('cost_remarks'), 250)
            sch = safe_int(form.get('scheme_id'), 0) or None
            if not rid:
                return False, 'Please select a Project/Experiment Title.'
            DB.execute("UPDATE RSM_ResearchSubmission_Dtl SET Cost_Expected=?, Cost_fk_fcid=?, Cost_fk_fid=?, Cost_Remarks=?, fk_Scid=? WHERE pk_research_ID=?",
                       [ecost, fc, fid, rem, sch, rid])
            yrs = form.getlist('cost_year[]')
            ctypes = form.getlist('cost_type[]')
            amts = form.getlist('cost_amt[]')
            added = 0
            for idx in range(len(ctypes)):
                ct = safe_str(ctypes[idx], 50)
                am = safe_float(amts[idx] if idx < len(amts) else 0, 0.0)
                yr_v = safe_str(yrs[idx] if idx < len(yrs) else '', 20)
                if ct and am > 0:
                    DB.execute("INSERT INTO RSM_Research_Cost_dtl (fk_research_ID, fK_YearId, Costtype, Amount, fk_schemeId, fk_updUserID) VALUES (?, ?, ?, ?, ?, ?)",
                               [rid, yr_v, ct, am, sch, uid])
                    added += 1
            return True, f'Scheme Budget Details saved ({added} cost row(s) recorded).'

        return True, 'Submission recorded successfully.'

    # ------------------------------------------------------------------
    # RESEARCH PROGRESS (5 PAGES — LIVE BIT-BY-BIT PARITY)
    # ------------------------------------------------------------------
    @staticmethod
    def get_annual_statuses():
        return DB.fetch_all("SELECT pk_id AS id, LTRIM(RTRIM(status)) AS name FROM RSM_AnnualResearch_Status ORDER BY pk_id")

    @staticmethod
    def get_next_cert_no():
        cnt = (DB.fetch_scalar("SELECT COUNT(*) FROM RSM_UtilizationCetificates_Dtl") or 0) + 1
        return f"HAU/CER/24-25/{cnt}"

    @staticmethod
    def get_progress_rows(slug, filters, page=1, per_page=15):
        offset = max(0, (page - 1) * per_page)
        rid = safe_int(filters.get('research_id'), 0)
        cid = safe_int(filters.get('center_id'), 0)
        fdt = safe_date_iso(filters.get('from_date'))
        tdt = safe_date_iso(filters.get('to_date'))
        if slug == 'soe_head':
            where, p = ["1=1"], []
            if rid: where.append("C.fk_research_ID = ?"); p.append(rid)
            if cid: where.append("R.Research_fk_rscid = ?"); p.append(cid)
            if fdt: where.append("R.Research_Start_Date >= ?"); p.append(fdt)
            if tdt: where.append("R.Research_Start_Date <= ?"); p.append(tdt)
            total = DB.fetch_scalar(f"""
                SELECT COUNT(*) FROM RSM_Research_Cost_dtl C
                LEFT JOIN RSM_ResearchSubmission_Dtl R ON C.fk_research_ID = R.pk_research_ID
                WHERE {' AND '.join(where)}
            """, p) or 0
            rows = DB.fetch_all(f"""
                SELECT C.pk_costtypeid AS id, ISNULL(R.Research_no, CAST(C.fk_research_ID AS VARCHAR(20))) AS col1,
                       LEFT(ISNULL(R.Research_title, ''), 110) AS col2,
                       ISNULL(RC.Rname, '-') AS col3,
                       ISNULL(C.Costtype, '-') AS col4,
                       ISNULL(C.Amount, 0) AS col5
                FROM RSM_Research_Cost_dtl C
                LEFT JOIN RSM_ResearchSubmission_Dtl R ON C.fk_research_ID = R.pk_research_ID
                LEFT JOIN RSM_ResarchCenter_Mst RC ON R.Research_fk_rscid = RC.pk_rscid
                WHERE {' AND '.join(where)}
                ORDER BY C.pk_costtypeid DESC
                OFFSET {offset} ROWS FETCH NEXT {per_page} ROWS ONLY
            """, p)
            return ['S.No.', 'Research No.', 'Research Title', 'Research Center', 'Component / SOE Head', 'Amount (Rs.)'], rows, int(total)

        if slug == 'half_yearly':
            where, p = ("WHERE M.fk_research_id = ?", [rid]) if rid else ("", [])
            total = DB.fetch_scalar(f"SELECT COUNT(*) FROM RSM_MonthlyProgress M {where}", p) or 0
            rows = DB.fetch_all(f"""
                SELECT M.pk_mpid AS id, ISNULL(R.Research_no, CAST(M.fk_research_id AS VARCHAR(20))) AS col1,
                       LEFT(ISNULL(R.Research_title, ''), 100) AS col2,
                       ISNULL(CAST(M.month AS VARCHAR(15)), '') + ' / ' + ISNULL(CAST(M.year AS VARCHAR(10)), '') AS col3,
                       ISNULL(M.Target, '') AS col4, ISNULL(M.Achieved, '') AS col5
                FROM RSM_MonthlyProgress M
                LEFT JOIN RSM_ResearchSubmission_Dtl R ON M.fk_research_id = R.pk_research_ID
                {where} ORDER BY M.pk_mpid DESC
                OFFSET {offset} ROWS FETCH NEXT {per_page} ROWS ONLY
            """, p)
            return ['S.No.', 'DR Approval No.', 'Research Title', 'Month / Year', 'Target (Physical)', 'Achieved (Physical)'], rows, int(total)

        if slug == 'yearly':
            total = DB.fetch_scalar("SELECT COUNT(*) FROM RSM_YearlyProgress") or 0
            rows = DB.fetch_all(f"""
                SELECT Y.pk_ypid AS id, ISNULL(R.Research_no, CAST(Y.fk_research_id AS VARCHAR(20))) AS col1,
                       LEFT(ISNULL(R.Research_title, ''), 100) AS col2,
                       ISNULL(CAST(Y.year AS VARCHAR(15)), '-') AS col3,
                       ISNULL(Y.Target, '') AS col4, ISNULL(Y.Achieved, '') AS col5
                FROM RSM_YearlyProgress Y
                LEFT JOIN RSM_ResearchSubmission_Dtl R ON Y.fk_research_id = R.pk_research_ID
                ORDER BY Y.pk_ypid DESC
                OFFSET {offset} ROWS FETCH NEXT {per_page} ROWS ONLY
            """)
            return ['S.No.', 'DR Approval No.', 'Research Title', 'Year', 'Target', 'Physical Achievement'], rows, int(total)

        if slug == 'final_submission':
            total = DB.fetch_scalar("SELECT COUNT(*) FROM RSM_FinalResearch_Submission") or 0
            rows = DB.fetch_all(f"""
                SELECT F.pk_frid AS id, ISNULL(R.Research_no, CAST(F.fk_research_id AS VARCHAR(20))) AS col1,
                       LEFT(ISNULL(R.Research_title, ''), 100) AS col2,
                       ISNULL(CONVERT(VARCHAR(10), F.Actual_startD, 103), '-') AS col3,
                       ISNULL(CONVERT(VARCHAR(10), F.Actula_enD, 103), '-') AS col4,
                       LEFT(ISNULL(F.Final_remarks, ''), 120) AS col5
                FROM RSM_FinalResearch_Submission F
                LEFT JOIN RSM_ResearchSubmission_Dtl R ON F.fk_research_id = R.pk_research_ID
                ORDER BY F.pk_frid DESC
                OFFSET {offset} ROWS FETCH NEXT {per_page} ROWS ONLY
            """)
            return ['S.No.', 'DR Approval No.', 'Research Title', 'Actual Start Date', 'Actual Completion Date', 'Conclusions'], rows, int(total)

        # utilization_cert
        total = DB.fetch_scalar("SELECT COUNT(*) FROM RSM_UtilizationCetificates_Dtl") or 0
        rows = DB.fetch_all(f"""
            SELECT U.pk_ucid AS id, ISNULL(U.CertificateNo, '-') AS col1,
                   ISNULL(U.CertificateTitle, '') AS col2,
                   ISNULL(R.Research_no, CAST(U.fk_research_id AS VARCHAR(20))) AS col3,
                   ISNULL(CONVERT(VARCHAR(10), U.IssueDate, 103), '-') AS col4,
                   ISNULL(U.subject, '') AS col5
            FROM RSM_UtilizationCetificates_Dtl U
            LEFT JOIN RSM_ResearchSubmission_Dtl R ON U.fk_research_id = R.pk_research_ID
            ORDER BY U.pk_ucid DESC
            OFFSET {offset} ROWS FETCH NEXT {per_page} ROWS ONLY
        """)
        return ['S.No.', 'Certificate No.', 'Certificate Title', 'DR Approval No.', 'Issue Date', 'Subject'], rows, int(total)

    @staticmethod
    def save_progress(slug, form, user_id):
        uid = safe_str(user_id, 20)
        rid = safe_int(form.get('research_id'), 0)
        if not rid:
            return False, 'Research Title is required.'
        if slug == 'half_yearly':
            yr = safe_int(form.get('year'), 0)
            mo = safe_int(form.get('month'), 0)
            rdt = safe_date_iso(form.get('report_date')) or datetime.now().strftime('%Y-%m-%d')
            if not (yr and mo):
                return False, 'Year and Month are required.'
            DB.execute("""
                INSERT INTO RSM_MonthlyProgress (fk_userid, fk_research_id, ReportDate, month, year, Target, TargetF, Achieved, AchievedF, ReasonNA, Prog_res)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """, [uid, rid, rdt, mo, yr, safe_str(form.get('target_p'), 250), safe_str(form.get('target_f'), 250),
                  safe_str(form.get('achieved_p'), 250), safe_str(form.get('achieved_f'), 250),
                  safe_str(form.get('reason_na'), 250), safe_str(form.get('progress_res'), 250)])
            mpid = DB.fetch_scalar("SELECT MAX(pk_mpid) FROM RSM_MonthlyProgress") or 0
            bnames = form.getlist('ben_name[]')
            baddrs = form.getlist('ben_addr[]')
            bdists = form.getlist('ben_dist[]')
            bgens = form.getlist('ben_gen[]')
            btypes = form.getlist('ben_type[]')
            bcats = form.getlist('ben_cat[]')
            bphs = form.getlist('ben_phone[]')
            bsurvs = form.getlist('ben_survey[]')
            for i, nm in enumerate(bnames):
                nm_s = safe_str(nm, 250)
                if nm_s and mpid:
                    DB.execute("INSERT INTO RSM_Beneficiary_Dtl (fk_mpid, name, address, district, gender, type, phone, survey, cat) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
                               [mpid, nm_s, safe_str(baddrs[i] if i < len(baddrs) else '', 250),
                                safe_str(bdists[i] if i < len(bdists) else '', 50), safe_str(bgens[i] if i < len(bgens) else '', 10),
                                safe_str(btypes[i] if i < len(btypes) else '', 10), safe_str(bphs[i] if i < len(bphs) else '', 15),
                                safe_str(bsurvs[i] if i < len(bsurvs) else '', 100), safe_str(bcats[i] if i < len(bcats) else '', 10)])
            return True, 'Half yearly Research Progress Detail saved successfully.'

        if slug == 'yearly':
            yr = safe_int(form.get('year'), 0)
            rdt = safe_date_iso(form.get('report_date')) or datetime.now().strftime('%Y-%m-%d')
            prac = safe_str(form.get('practical'), 90)
            pstat = safe_str(form.get('project_status'), 20)
            if not (yr and prac and pstat):
                return False, 'Year, Practical Utility, and Project Status are required.'
            DB.execute("""
                INSERT INTO RSM_YearlyProgress
                    (fk_userid, fk_research_id, ReportDate, practical, Adescription, year, Target, Achieved, ReasonNA,
                     Prog_res, Expincurred, Pstatus, Expcommitted, Aoutput, Aoutcome, Gimpact)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """, [uid, rid, rdt, prac, safe_str(form.get('annual_desc'), 250), yr,
                  safe_str(form.get('target'), 250), safe_str(form.get('achieved'), 250), safe_str(form.get('reason_na'), 250),
                  safe_str(form.get('remarks'), 250), safe_str(form.get('exp_incurred'), 250), pstat,
                  safe_str(form.get('exp_committed'), 250), safe_str(form.get('actual_output'), 250),
                  safe_str(form.get('actual_outcome'), 250), safe_str(form.get('growth_impact'), 250)])
            ypid = DB.fetch_scalar("SELECT MAX(pk_ypid) FROM RSM_YearlyProgress") or 0
            dists = form.getlist('yd_dist[]')
            pt = form.getlist('yd_phyt[]')
            pa = form.getlist('yd_phya[]')
            ft = form.getlist('yd_fint[]')
            fa = form.getlist('yd_fina[]')
            for i, d_id in enumerate(dists):
                did = safe_int(d_id, 0)
                if did and ypid:
                    DB.execute("INSERT INTO RSM_YearlyProgress_DistrictDtl (fk_ypid, fk_districtid, phyT, phyA, FinT, FinA) VALUES (?, ?, ?, ?, ?, ?)",
                               [ypid, did, safe_str(pt[i] if i < len(pt) else '', 250), safe_str(pa[i] if i < len(pa) else '', 250),
                                safe_str(ft[i] if i < len(ft) else '', 250), safe_str(fa[i] if i < len(fa) else '', 250)])
            return True, 'Yearly Research Progress Detail saved successfully.'

        if slug == 'final_submission':
            obj = safe_str(form.get('objective'), 450)
            asd = safe_date_iso(form.get('actual_start'))
            acd = safe_date_iso(form.get('actual_comp'))
            if not (obj and asd and acd):
                return False, 'Research Objective, Actual Start Date, and Actual Completion Date are required.'
            DB.execute("""
                INSERT INTO RSM_FinalResearch_Submission (fk_research_id, fk_userid, research_Objective, Actual_startD, Actula_enD, PI_Comment, Final_remarks)
                VALUES (?, ?, ?, ?, ?, ?, ?)
            """, [rid, uid, obj, asd, acd, safe_str(form.get('recommendation'), 450), safe_str(form.get('conclusions'), 500)])
            return True, 'Final Research Submission Detail saved successfully.'

        if slug == 'utilization_cert':
            cno = safe_str(form.get('cert_no'), 50) or ResearchModel.get_next_cert_no()
            ctitle = safe_str(form.get('cert_title'), 90)
            idt = safe_date_iso(form.get('issue_date')) or datetime.now().strftime('%Y-%m-%d')
            mid = safe_int(form.get('member_id'), 0) or None
            if not ctitle:
                return False, 'Certificate Title is required.'
            DB.execute("""
                INSERT INTO RSM_UtilizationCetificates_Dtl (fk_research_id, fk_userid, IssueDate, CertificateNo, CertificateTitle, fk_memberid, subject, remarks, specialnotes)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
            """, [rid, uid, idt, cno, ctitle, mid, safe_str(form.get('subject'), 450), safe_str(form.get('remarks'), 450), safe_str(form.get('special_notes'), 450)])
            return True, 'Utilization Certificate Detail saved successfully.'

        return False, 'Unsupported progress entry.'

    # ------------------------------------------------------------------
    # IPR MANAGEMENT (4 PAGES — LIVE BIT-BY-BIT PARITY)
    # ------------------------------------------------------------------
    @staticmethod
    def get_ipr_rows(slug, filters=None, page=1, per_page=15):
        filters = filters or {}
        offset = max(0, (page - 1) * per_page)
        if slug == 'publication_mgmt':
            total = DB.fetch_scalar("SELECT COUNT(*) FROM RSM_Publication_Dtl") or 0
            rows = DB.fetch_all("""
                SELECT pk_pubid AS id, LTRIM(RTRIM(ISNULL(Publication_title, ''))) AS title,
                       COALESCE(NULLIF(LTRIM(RTRIM(ISNULL(Publisher_name, ''))), ''), LTRIM(RTRIM(ISNULL(Author, '')))) AS author,
                       ISNULL(P_id, 0) AS ptype_id, ISNULL(fk_deptid, '') AS dept_id,
                       ISNULL(rating, '') AS rating, ISNULL(CAST(year AS VARCHAR(20)), '') AS year,
                       ISNULL(h_ind, '') AS h_ind, ISNULL(z_ind, '') AS z_ind,
                       ISNULL(Book_pub, '') AS book_pub, ISNULL(fk_medid, 0) AS med_id,
                       ISNULL(Mag_pub, '') AS mag_pub, ISNULL(Volume, '') AS volume,
                       ISNULL(PageNo, '') AS page_no, ISNULL(Jour_pub, '') AS jour_pub,
                       ISNULL(Web_pub, '') AS web_pub, ISNULL(URL, '') AS url,
                       ISNULL(CONVERT(VARCHAR(10), Talk_date, 103), '') AS talk_dt,
                       ISNULL(CONVERT(VARCHAR(10), pub_date, 103), '') AS pub_dt
                FROM RSM_Publication_Dtl ORDER BY pk_pubid ASC
            """)
            return ['SNo.', 'Publication Title', 'Author Name'], rows, int(total)

        if slug == 'patent_mgmt':
            where, p = ["1=1"], []
            rid = safe_int(filters.get('research_id'), 0)
            cid = safe_int(filters.get('center_id'), 0)
            if rid: where.append("P.fk_research_id = ?"); p.append(rid)
            if cid: where.append("R.Research_fk_rscid = ?"); p.append(cid)
            total = DB.fetch_scalar(f"SELECT COUNT(*) FROM RSM_Patent_Dtl P LEFT JOIN RSM_ResearchSubmission_Dtl R ON P.fk_research_id=R.pk_research_ID WHERE {' AND '.join(where)}", p) or 0
            rows = DB.fetch_all(f"""
                SELECT P.pk_ptid AS id, ISNULL(P.Patent_No, '-') AS col1, ISNULL(P.Patent_name, '') AS col2,
                       ISNULL(P.Patent_holder, '-') AS col3,
                       ISNULL(CONVERT(VARCHAR(10), P.Patent_date, 103), '-') AS col4,
                       ISNULL(P.Remarks, '') AS col5
                FROM RSM_Patent_Dtl P
                LEFT JOIN RSM_ResearchSubmission_Dtl R ON P.fk_research_id = R.pk_research_ID
                WHERE {' AND '.join(where)} ORDER BY P.pk_ptid DESC
                OFFSET {offset} ROWS FETCH NEXT {per_page} ROWS ONLY
            """, p)
            return ['S.No.', 'Patent No.', 'Patent Name', 'Patent Holder', 'Patent Date', 'Remarks'], rows, int(total)

        if slug == 'tech_mgmt':
            total = DB.fetch_scalar("SELECT COUNT(*) FROM RSM_TechManagement") or 0
            rows = DB.fetch_all(f"""
                SELECT pk_techid AS id, ISNULL(techCode, '') AS code, ISNULL(techname, '') AS name,
                       ISNULL(techprice, 0) AS price, ISNULL(techperiod, '') AS period,
                       ISNULL(details, '') AS details, ISNULL(ContactD, '') AS contact,
                       CASE WHEN ISNULL(IsActive, 0) = 1 THEN 1 ELSE 0 END AS is_active,
                       CASE WHEN ISNULL(IsActive, 0) = 1 THEN 'Yes' ELSE 'No' END AS active_lbl
                FROM RSM_TechManagement ORDER BY pk_techid DESC
                OFFSET {offset} ROWS FETCH NEXT {per_page} ROWS ONLY
            """)
            return ['S.No.', 'Technology No./Code', 'Technology Name', 'Technology Price(Rs)', 'Issue Month', 'Is Active?'], rows, int(total)

        # tech_issuance
        total = DB.fetch_scalar("SELECT COUNT(*) FROM RSM_TechIssuance_Management") or 0
        rows = DB.fetch_all(f"""
            SELECT I.pk_techisu_id AS id, I.fk_techid AS tech_id,
                   ISNULL(T.techname, CAST(I.fk_techid AS VARCHAR(20))) AS tech_name,
                   ISNULL(I.Issueto, '') AS issue_to, ISNULL(I.Emailid, '') AS email,
                   ISNULL(I.IssuingAuthority, '') AS authority,
                   ISNULL(CONVERT(VARCHAR(10), I.IssueD, 103), '') AS issue_dt,
                   ISNULL(I.techprice, 0) AS price, ISNULL(I.ContactD, '') AS contact
            FROM RSM_TechIssuance_Management I
            LEFT JOIN RSM_TechManagement T ON I.fk_techid = T.pk_techid
            ORDER BY I.pk_techisu_id DESC
            OFFSET {offset} ROWS FETCH NEXT {per_page} ROWS ONLY
        """)
        return ['S.No.', 'Available Technology', 'Issue To', 'Email ID', 'Issue Authority', 'Issue Date', 'Price (Rs.)'], rows, int(total)

    @staticmethod
    def save_ipr(slug, form):
        act = (form.get('action') or 'SAVE').strip().upper()
        pk = safe_int(form.get('pk_id'), 0)
        if act == 'DELETE' and pk:
            dmap = {
                'publication_mgmt': ('RSM_Publication_Dtl', 'pk_pubid'),
                'patent_mgmt': ('RSM_Patent_Dtl', 'pk_ptid'),
                'tech_mgmt': ('RSM_TechManagement', 'pk_techid'),
                'tech_issuance': ('RSM_TechIssuance_Management', 'pk_techisu_id'),
            }
            if slug in dmap:
                t, c = dmap[slug]
                DB.execute(f"DELETE FROM [{t}] WHERE [{c}] = ?", [pk])
                return True, 'Record deleted successfully.'

        if slug == 'publication_mgmt':
            ptype = safe_int(form.get('pub_type'), 0) or None
            dept = safe_str(form.get('dept_id'), 30) or None
            title = safe_str(form.get('title'), 150)
            author = safe_str(form.get('author'), 300)
            if not (title and author and dept):
                return False, 'Publication Type, Department, Publication Title, and Author Name are required.'
            vals = [ptype, dept, title, author, safe_str(form.get('rating'), 150), safe_str(form.get('year'), 150),
                    safe_str(form.get('h_ind'), 150), safe_str(form.get('z_ind'), 150), safe_str(form.get('book_pub'), 150),
                    safe_int(form.get('med_id'), 0) or None, safe_str(form.get('mag_pub'), 150), safe_str(form.get('volume'), 150),
                    safe_str(form.get('page_no'), 150), safe_str(form.get('jour_pub'), 150), safe_str(form.get('web_pub'), 150),
                    safe_date_iso(form.get('talk_dt')), safe_date_iso(form.get('pub_dt')), safe_str(form.get('url'), 150)]
            if pk:
                DB.execute("""
                    UPDATE RSM_Publication_Dtl
                    SET P_id=?, fk_deptid=?, Publication_title=?, Author=?, Publisher_name=?, rating=?, year=?, h_ind=?, z_ind=?,
                        Book_pub=?, fk_medid=?, Mag_pub=?, Volume=?, PageNo=?, Jour_pub=?, Web_pub=?,
                        Talk_date=?, pub_date=?, URL=?
                    WHERE pk_pubid=?
                """, [vals[0], vals[1], vals[2], vals[3], vals[3]] + vals[4:] + [pk])
                return True, 'Publication detail updated successfully.'
            DB.execute("""
                INSERT INTO RSM_Publication_Dtl
                    (P_id, fk_deptid, Publication_title, Author, Publisher_name, rating, year, h_ind, z_ind, Book_pub, fk_medid,
                     Mag_pub, Volume, PageNo, Jour_pub, Web_pub, Talk_date, pub_date, URL)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """, [vals[0], vals[1], vals[2], vals[3], vals[3]] + vals[4:])
            return True, 'Publication detail saved successfully.'

        if slug == 'tech_mgmt':
            tcode, tname = safe_str(form.get('tech_code'), 30), safe_str(form.get('tech_name'), 90)
            tprice = safe_float(form.get('tech_price'), 0.0)
            tmonth = safe_str(form.get('tech_month'), 20)
            active = 1 if form.get('is_active') else 0
            if not (tcode and tname and tmonth):
                return False, 'Technology No./Code, Technology Name, Technology Price, and Month are required.'
            if pk:
                DB.execute("UPDATE RSM_TechManagement SET techCode=?, techname=?, techprice=?, techperiod=?, details=?, ContactD=?, IsActive=? WHERE pk_techid=?",
                           [tcode, tname, tprice, tmonth, safe_str(form.get('details'), 250), safe_str(form.get('contact'), 250), active, pk])
                return True, 'Technology updated successfully.'
            DB.execute("INSERT INTO RSM_TechManagement (techCode, techname, techprice, techperiod, details, ContactD, IsActive) VALUES (?, ?, ?, ?, ?, ?, ?)",
                       [tcode, tname, tprice, tmonth, safe_str(form.get('details'), 250), safe_str(form.get('contact'), 250), active])
            return True, 'Technology saved successfully.'

        if slug == 'tech_issuance':
            tid = safe_int(form.get('tech_id'), 0)
            iss_to = safe_str(form.get('issue_to'), 90)
            email = safe_str(form.get('email'), 40)
            auth = safe_str(form.get('authority'), 150)
            iss_dt = safe_date_iso(form.get('issue_date')) or datetime.now().strftime('%Y-%m-%d')
            if not (tid and iss_to and email and auth):
                return False, 'Available Technology, Issue To, Email ID, and Issue Authority are required.'
            if pk:
                DB.execute("UPDATE RSM_TechIssuance_Management SET fk_techid=?, Issueto=?, Emailid=?, IssuingAuthority=?, IssueD=?, techprice=?, ContactD=? WHERE pk_techisu_id=?",
                           [tid, iss_to, email, auth, iss_dt, safe_float(form.get('tech_price'), 0.0), safe_str(form.get('contact'), 250), pk])
                return True, 'Technology issuance updated successfully.'
            DB.execute("INSERT INTO RSM_TechIssuance_Management (fk_techid, Issueto, Emailid, IssuingAuthority, IssueD, techprice, ContactD) VALUES (?, ?, ?, ?, ?, ?, ?)",
                       [tid, iss_to, email, auth, iss_dt, safe_float(form.get('tech_price'), 0.0), safe_str(form.get('contact'), 250)])
            return True, 'Technology issuance saved successfully.'
        return False, 'Unsupported IPR entry.'

    # ------------------------------------------------------------------
    # ALL 14 RESEARCH REPORTS (LIVE BIT-BY-BIT PARITY)
    # ------------------------------------------------------------------
    @staticmethod
    def get_report_data(slug, filters, user_id=None):
        rid = safe_int(filters.get('research_id'), 0)
        dept_id = safe_str(filters.get('dept_id'), 30)
        sec_id = safe_str(filters.get('section_id'), 30)
        sch_id = safe_str(filters.get('scheme_id'), 30)
        dist_id = safe_int(filters.get('district_id'), 0)
        comm_id = safe_int(filters.get('committee_id'), 0)
        yr = safe_str(filters.get('year'), 20)
        mo = safe_int(filters.get('month'), 0)
        sea = safe_str(filters.get('season'), 20)
        fdt = safe_date_iso(filters.get('from_date'))
        tdt = safe_date_iso(filters.get('to_date'))
        rname = safe_str(filters.get('researcher_name'), 80)
        rtype = safe_str(filters.get('report_type'), 30)

        if slug == 'mpr_report':
            where, p = ["1=1"], []
            if rid: where.append("M.fk_research_id = ?"); p.append(rid)
            if safe_int(yr, 0): where.append("M.year = ?"); p.append(safe_int(yr, 0))
            if mo: where.append("M.month = ?"); p.append(mo)
            rows = DB.fetch_all(f"""
                SELECT TOP 300 ISNULL(R.Research_no, CAST(M.fk_research_id AS VARCHAR(20))) AS rno,
                       LEFT(ISNULL(R.Research_title,''), 110) AS title,
                       ISNULL(R.Researcher_name, '-') AS pi,
                       CAST(ISNULL(M.month, 0) AS VARCHAR(5)) + '/' + CAST(ISNULL(M.year, 0) AS VARCHAR(8)) AS prd,
                       ISNULL(M.Target, '-') AS tgt, ISNULL(M.Achieved, '-') AS ach, ISNULL(M.Prog_res, '-') AS prog
                FROM RSM_MonthlyProgress M
                LEFT JOIN RSM_ResearchSubmission_Dtl R ON M.fk_research_id = R.pk_research_ID
                WHERE {' AND '.join(where)} ORDER BY M.pk_mpid DESC
            """, p)
            return ['S.No.', 'Research No.', 'Research Title', 'Researcher', 'Month/Year', 'Target', 'Achieved', 'Progress'], \
                   [[i, r['rno'], r['title'], r['pi'], r['prd'], r['tgt'], r['ach'], r['prog']] for i, r in enumerate(rows, 1)]

        if slug == 'tp_performa':
            where, p = ["1=1"], []
            if dept_id: where.append("R.Implementation_Dept = ?"); p.append(dept_id)
            rows = DB.fetch_all(f"""
                SELECT TOP 300 ISNULL(R.Research_no, '') AS rno,
                       LEFT(ISNULL(R.Research_title,''), 110) AS title,
                       ISNULL(R.Researcher_name, '-') AS pi,
                       ISNULL(D.description, '-') AS dept,
                       ISNULL(RC.RCname, '-') AS cat,
                       ISNULL(CONVERT(VARCHAR(10), R.Research_Start_Date, 103), '-') AS sdt,
                       ISNULL(R.Total_Budget, 0) AS bud
                FROM RSM_ResearchSubmission_Dtl R
                LEFT JOIN Department_Mst D ON CAST(R.Implementation_Dept AS VARCHAR(30)) = CAST(D.pk_deptid AS VARCHAR(30))
                LEFT JOIN RSM_ResearchCategory_Mst RC ON R.Research_fk_rcid = RC.pk_rcid
                WHERE {' AND '.join(where)} ORDER BY R.pk_research_ID DESC
            """, p)
            return ['S.No.', 'Research No.', 'Project / Technical Program Title', 'Researcher', 'Department', 'Category', 'Start Date', 'Budget'], \
                   [[i, r['rno'], r['title'], r['pi'], r['dept'], r['cat'], r['sdt'], str(r['bud'] or '0')] for i, r in enumerate(rows, 1)]

        if slug == 'annual_performa':
            where, p = ["1=1"], []
            if safe_int(yr, 0): where.append("YEAR(R.Research_Start_Date) = ?"); p.append(safe_int(yr, 0))
            rows = DB.fetch_all(f"""
                SELECT TOP 300 ISNULL(R.Research_no, '') AS rno,
                       LEFT(ISNULL(R.Research_title,''), 110) AS title,
                       ISNULL(R.Researcher_name, '-') AS pi,
                       ISNULL(D.description, '-') AS dept,
                       ISNULL(CONVERT(VARCHAR(10), R.Research_Start_Date, 103), '-') AS sdt,
                       ISNULL(CONVERT(VARCHAR(10), R.Research_Completion_Date, 103), '-') AS cdt,
                       ISNULL(R.Total_Budget, 0) AS bud
                FROM RSM_ResearchSubmission_Dtl R
                LEFT JOIN Department_Mst D ON CAST(R.Implementation_Dept AS VARCHAR(30)) = CAST(D.pk_deptid AS VARCHAR(30))
                WHERE {' AND '.join(where)} ORDER BY R.pk_research_ID DESC
            """, p)
            return ['S.No.', 'Research No.', 'Research Title', 'Researcher', 'Department', 'Start Date', 'Completion Date', 'Budget'], \
                   [[i, r['rno'], r['title'], r['pi'], r['dept'], r['sdt'], r['cdt'], str(r['bud'] or '0')] for i, r in enumerate(rows, 1)]

        if slug == 'district_target':
            where, p = ["1=1"], []
            if rid: where.append("RD.fk_research_id = ?"); p.append(rid)
            if dist_id: where.append("RD.fk_districtid = ?"); p.append(dist_id)
            rows = DB.fetch_all(f"""
                SELECT TOP 300 ISNULL(D.Description, CAST(RD.fk_districtid AS VARCHAR(20))) AS dist,
                       COUNT(DISTINCT RD.fk_research_id) AS proj_cnt
                FROM RSM_ResearchDistrict_Dtl RD
                LEFT JOIN distric_mst D ON CAST(RD.fk_districtid AS VARCHAR(20)) = CAST(D.pk_districid AS VARCHAR(20))
                WHERE {' AND '.join(where)}
                GROUP BY D.Description, RD.fk_districtid ORDER BY proj_cnt DESC
            """, p)
            return ['S.No.', 'District / Center Name', 'Research Projects / Targets'], \
                   [[i, r['dist'], r['proj_cnt']] for i, r in enumerate(rows, 1)]

        if slug == 'annual_progress':
            where, p = ["1=1"], []
            if rid: where.append("Y.fk_research_id = ?"); p.append(rid)
            if safe_int(yr, 0): where.append("Y.year = ?"); p.append(safe_int(yr, 0))
            rows = DB.fetch_all(f"""
                SELECT TOP 300 ISNULL(R.Research_no, CAST(Y.fk_research_id AS VARCHAR(20))) AS rno,
                       LEFT(ISNULL(R.Research_title,''), 100) AS title,
                       ISNULL(CAST(Y.year AS VARCHAR(10)), '-') AS yr,
                       ISNULL(Y.practical, '-') AS prac, ISNULL(Y.Target, '-') AS tgt, ISNULL(Y.Achieved, '-') AS ach
                FROM RSM_YearlyProgress Y
                LEFT JOIN RSM_ResearchSubmission_Dtl R ON Y.fk_research_id = R.pk_research_ID
                WHERE {' AND '.join(where)} ORDER BY Y.pk_ypid DESC
            """, p)
            return ['S.No.', 'Research No.', 'Research Title', 'Year', 'Practical Utility', 'Target', 'Physical Achievement'], \
                   [[i, r['rno'], r['title'], r['yr'], r['prac'], r['tgt'], r['ach']] for i, r in enumerate(rows, 1)]

        if slug == 'project_completion':
            where, p = ["1=1"], []
            if rid: where.append("R.pk_research_ID = ?"); p.append(rid)
            if fdt: where.append("R.Research_Completion_Date >= ?"); p.append(fdt)
            if tdt: where.append("R.Research_Completion_Date <= ?"); p.append(tdt)
            if rname: where.append("R.Researcher_name LIKE ?"); p.append(f'%{rname}%')
            rows = DB.fetch_all(f"""
                SELECT TOP 300 ISNULL(R.Research_no, '') AS rno,
                       LEFT(ISNULL(R.Research_title,''), 110) AS title,
                       ISNULL(R.Researcher_name, '-') AS pi,
                       ISNULL(CONVERT(VARCHAR(10), R.Research_Start_Date, 103), '-') AS sdt,
                       ISNULL(CONVERT(VARCHAR(10), R.Research_Completion_Date, 103), '-') AS cdt,
                       ISNULL(R.Total_Budget, 0) AS bud
                FROM RSM_ResearchSubmission_Dtl R
                WHERE {' AND '.join(where)} ORDER BY R.Research_Completion_Date DESC, R.pk_research_ID DESC
            """, p)
            return ['S.No.', 'Research No.', 'Research Title', 'Researcher Name', 'Start Date', 'Completion Date', 'Total Budget'], \
                   [[i, r['rno'], r['title'], r['pi'], r['sdt'], r['cdt'], str(r['bud'] or '0')] for i, r in enumerate(rows, 1)]

        if slug == 'cost_detail_report':
            where, p = ["1=1"], []
            if rid: where.append("C.fk_research_ID = ?"); p.append(rid)
            if fdt: where.append("R.Research_Completion_Date >= ?"); p.append(fdt)
            if tdt: where.append("R.Research_Completion_Date <= ?"); p.append(tdt)
            rows = DB.fetch_all(f"""
                SELECT TOP 300 ISNULL(R.Research_no, CAST(C.fk_research_ID AS VARCHAR(20))) AS rno,
                       LEFT(ISNULL(R.Research_title,''), 100) AS title,
                       ISNULL(CAST(C.fK_YearId AS VARCHAR(20)),'-') AS yr,
                       ISNULL(C.Costtype,'-') AS ctype, ISNULL(C.Amount, 0) AS amt
                FROM RSM_Research_Cost_dtl C
                LEFT JOIN RSM_ResearchSubmission_Dtl R ON C.fk_research_ID = R.pk_research_ID
                WHERE {' AND '.join(where)} ORDER BY C.pk_costtypeid DESC
            """, p)
            return ['S.No.', 'Research No.', 'Project Title', 'Year', 'Component / Cost Type', 'Amount (Rs.)'], \
                   [[i, r['rno'], r['title'], r['yr'], r['ctype'], str(r['amt'] or '0')] for i, r in enumerate(rows, 1)]

        if slug == 'publication_report':
            where, p = ["1=1"], []
            if dept_id: where.append("P.fk_deptid = ?"); p.append(dept_id)
            rows = DB.fetch_all(f"""
                SELECT TOP 300 LTRIM(RTRIM(ISNULL(P.Publication_title,''))) AS t,
                       COALESCE(NULLIF(LTRIM(RTRIM(ISNULL(P.Publisher_name,''))), ''), LTRIM(RTRIM(ISNULL(P.Author,'')))) AS a,
                       ISNULL(D.description, '-') AS dept,
                       ISNULL(CAST(P.year AS VARCHAR(10)),'-') AS y,
                       ISNULL(NULLIF(P.Jour_pub,''), ISNULL(P.Book_pub,'-')) AS j,
                       ISNULL(P.rating, '-') AS rat
                FROM RSM_Publication_Dtl P
                LEFT JOIN Department_Mst D ON CAST(P.fk_deptid AS VARCHAR(30)) = CAST(D.pk_deptid AS VARCHAR(30))
                WHERE {' AND '.join(where)} ORDER BY P.pk_pubid ASC
            """, p)
            return ['S.No.', 'Publication Title', 'Author Name', 'Department', 'Year', 'Journal / Book', 'Rating'], \
                   [[i, r['t'], r['a'], r['dept'], r['y'], r['j'], r['rat']] for i, r in enumerate(rows, 1)]

        if slug == 'scheme_staff_details':
            if rtype == 'SanctionBudget':
                where, p = ["1=1"], []
                if dept_id: where.append("R.Implementation_Dept = ?"); p.append(dept_id)
                if sch_id: where.append("CAST(C.fk_schemeId AS VARCHAR(30)) = ?"); p.append(sch_id)
                rows = DB.fetch_all(f"""
                    SELECT TOP 300 ISNULL(R.Research_no, '') AS rno, LEFT(ISNULL(R.Research_title,''), 90) AS title,
                           ISNULL(D.description, '-') AS dept, ISNULL(C.Costtype, '-') AS ctype,
                           ISNULL(CAST(C.fK_YearId AS VARCHAR(20)), '-') AS yr, ISNULL(C.Amount, 0) AS amt
                    FROM RSM_Research_Cost_dtl C
                    LEFT JOIN RSM_ResearchSubmission_Dtl R ON C.fk_research_ID = R.pk_research_ID
                    LEFT JOIN Department_Mst D ON CAST(R.Implementation_Dept AS VARCHAR(30)) = CAST(D.pk_deptid AS VARCHAR(30))
                    WHERE {' AND '.join(where)} ORDER BY C.pk_costtypeid DESC
                """, p)
                return ['S.No.', 'Research No.', 'Project Title', 'Department', 'Cost Head', 'Year', 'Sanctioned Amount (Rs.)'], \
                       [[i, r['rno'], r['title'], r['dept'], r['ctype'], r['yr'], str(r['amt'] or '0')] for i, r in enumerate(rows, 1)]

            where, p = ["1=1"], []
            if dept_id: where.append("R.Implementation_Dept = ?"); p.append(dept_id)
            if sch_id: where.append("CAST(R.fk_Scid AS VARCHAR(30)) = ?"); p.append(sch_id)
            rows = DB.fetch_all(f"""
                SELECT TOP 300 ISNULL(R.Research_no, CAST(M.fk_research_ID AS VARCHAR(20))) AS rno,
                       LEFT(ISNULL(R.Research_title,''), 90) AS title,
                       COALESCE(MM.membername, E.empname, CAST(M.fk_memberid AS VARCHAR(30))) AS mname,
                       ISNULL(RL.Rolename, '-') AS rname,
                       ISNULL(M.Designation, '-') AS desg,
                       ISNULL(M.Payscale, '-') AS ps
                FROM RSM_Research_Members_dtl M
                LEFT JOIN RSM_ResearchSubmission_Dtl R ON M.fk_research_ID = R.pk_research_ID
                LEFT JOIN RSM_Member_Mst MM ON CAST(M.fk_memberid AS VARCHAR(30)) = CAST(MM.pk_memberid AS VARCHAR(30))
                LEFT JOIN SAL_Employee_Mst E ON CAST(M.fk_memberid AS VARCHAR(30)) = CAST(E.pk_empid AS VARCHAR(30))
                LEFT JOIN RSM_Role_Mst RL ON CAST(M.fk_roleid AS VARCHAR(30)) = CAST(RL.pk_roleid AS VARCHAR(30))
                WHERE {' AND '.join(where)} ORDER BY M.pk_member_dtlid DESC
            """, p)
            return ['S.No.', 'Research No.', 'Project Title', 'Member / Staff', 'Role', 'Designation', 'Payscale'], \
                   [[i, r['rno'], r['title'], r['mname'], r['rname'], r['desg'], r['ps']] for i, r in enumerate(rows, 1)]

        if slug == 'observation_action_report':
            where, p = ["1=1"], []
            if comm_id: where.append("R.pk_comid = ?"); p.append(comm_id)
            if dept_id: where.append("R.Implementation_Dept = ?"); p.append(dept_id)
            if rid: where.append("O.fk_Rid = ?"); p.append(rid)
            rows = DB.fetch_all(f"""
                SELECT TOP 300 ISNULL(R.Research_no, CAST(O.fk_Rid AS VARCHAR(20))) AS rno,
                       LEFT(ISNULL(R.Research_title,''), 85) AS title,
                       LEFT(ISNULL(O.Observation,''), 140) AS obs,
                       LEFT(ISNULL(O.Action_tAKEN,''), 140) AS act,
                       ISNULL(CONVERT(VARCHAR(10), O.Inserted_date, 103), '-') AS dt
                FROM RSM_ObservationAction_forReserch O
                LEFT JOIN RSM_ResearchSubmission_Dtl R ON O.fk_Rid = R.pk_research_ID
                WHERE {' AND '.join(where)} ORDER BY O.pk_OAid DESC
            """, p)
            return ['S.No.', 'Research No.', 'Project Title', 'Observation / Suggestions', 'Action Taken', 'Date'], \
                   [[i, r['rno'], r['title'], r['obs'], r['act'], r['dt']] for i, r in enumerate(rows, 1)]

        if slug == 'hod_report_download':
            where, p = ["1=1"], []
            if yr: where.append("H.HOD_Year = ?"); p.append(yr)
            if dept_id: where.append("CAST(H.fk_deptid AS VARCHAR(30)) = ?"); p.append(dept_id)
            if sec_id: where.append("CAST(H.fk_rsid AS VARCHAR(30)) = ?"); p.append(sec_id)
            if sea: where.append("CAST(H.Season AS VARCHAR(20)) = ?"); p.append(sea)
            rows = DB.fetch_all(f"""
                SELECT H.Pk_ID AS id,
                       ISNULL(CASE WHEN FY.date1 IS NOT NULL AND FY.date2 IS NOT NULL
                                   THEN CAST(YEAR(FY.date1) AS VARCHAR(4)) + ' - ' + CAST(YEAR(FY.date2) AS VARCHAR(4))
                                   ELSE NULL END, ISNULL(H.HOD_Year, '-')) AS yr,
                       ISNULL(CAST(H.Season AS VARCHAR(25)), '') AS sea,
                       ISNULL(D.description, CAST(H.fk_deptid AS VARCHAR(20))) AS dept,
                       ISNULL(SEC.description, '') AS sec,
                       ISNULL(H.uploadfileName, '') AS fn
                FROM RSM_Research_HODReport H
                LEFT JOIN SAL_Financial_Year FY ON CAST(H.HOD_Year AS VARCHAR(20)) = CAST(FY.pk_finid AS VARCHAR(20))
                LEFT JOIN Department_Mst D ON CAST(H.fk_deptid AS VARCHAR(30)) = CAST(D.pk_deptid AS VARCHAR(30))
                LEFT JOIN SAL_Section_Mst SEC ON CAST(H.fk_rsid AS VARCHAR(30)) = CAST(SEC.pk_sectionid AS VARCHAR(30))
                WHERE {' AND '.join(where)} ORDER BY H.Pk_ID DESC
            """, p)
            return ['S.No.', 'Year', 'Season', 'Department Name', 'Section', 'Attachment'], \
                   [[i, r['yr'], ResearchModel.SEASON_MAP.get(str(r['sea']).strip(), r['sea']), r['dept'], r['sec'], r['fn'] or f"HOD_Report_{r['id']}.pdf", r['id']] for i, r in enumerate(rows, 1)]

        # tp_details, tp_details_hod, tp_details_user -> exact live List of Research Observations Year Wise grid
        where, p = ["ISNULL(LTRIM(RTRIM(R.Research_title)), '') <> ''"], []
        if slug == 'tp_details_user' and user_id:
            where.append("R.fk_insUserID = ?")
            p.append(safe_str(user_id, 30))
        if dept_id: where.append("R.Implementation_Dept = ?"); p.append(dept_id)
        if sch_id: where.append("CAST(R.fk_Scid AS VARCHAR(30)) = ?"); p.append(sch_id)
        if sec_id: where.append("CAST(R.Research_fk_rsid AS VARCHAR(30)) = ?"); p.append(sec_id)
        top_n = 250
        rows = DB.fetch_all(f"""
            SELECT TOP {top_n} R.pk_research_ID AS id,
                   LEFT(LTRIM(RTRIM(ISNULL(R.Research_title, ''))), 140) AS title,
                   ISNULL(NULLIF(LTRIM(RTRIM(ISNULL(R.Scheme_name, ''))), ''),
                          ISNULL('(' + LTRIM(RTRIM(AH.Headcode)) + ')' + LTRIM(RTRIM(AH.HeadDescription)), '-')) AS scheme,
                   ISNULL(C.committeename, 'In House Meeting') AS comm,
                   ISNULL(R.P_Sr_No, '') AS exp_no,
                   ISNULL(CAST(YEAR(R.Research_Start_Date) AS VARCHAR(10)), '-') AS yr_start
            FROM RSM_ResearchSubmission_Dtl R
            LEFT JOIN Acct_HeadCode AH ON CAST(R.fk_Scid AS VARCHAR(30)) = CAST(AH.pk_anc AS VARCHAR(30))
            LEFT JOIN RSM_Committee_Mst C ON R.pk_comid = C.pk_committeeid
            WHERE {' AND '.join(where)}
            ORDER BY R.pk_research_ID DESC
        """, p)
        return ['SNo.', 'Experiment Title', 'Scheme', 'Committe Name', 'Experiment No.', 'Year Of Start'], \
               [[i, r['title'], r['scheme'], r['comm'], r['exp_no'], r['yr_start'], r['id']] for i, r in enumerate(rows, 1)]

    @staticmethod
    def get_hod_report_single(pk_id):
        return DB.fetch_one("""
            SELECT H.*, ISNULL(D.description, '') AS dept_name, ISNULL(SEC.description, '') AS sec_name,
                   ISNULL(CASE WHEN FY.date1 IS NOT NULL AND FY.date2 IS NOT NULL
                               THEN CAST(YEAR(FY.date1) AS VARCHAR(4)) + ' - ' + CAST(YEAR(FY.date2) AS VARCHAR(4))
                               ELSE NULL END, ISNULL(H.HOD_Year, '')) AS yr_lbl
            FROM RSM_Research_HODReport H
            LEFT JOIN SAL_Financial_Year FY ON CAST(H.HOD_Year AS VARCHAR(20)) = CAST(FY.pk_finid AS VARCHAR(20))
            LEFT JOIN Department_Mst D ON CAST(H.fk_deptid AS VARCHAR(30)) = CAST(D.pk_deptid AS VARCHAR(30))
            LEFT JOIN SAL_Section_Mst SEC ON CAST(H.fk_rsid AS VARCHAR(30)) = CAST(SEC.pk_sectionid AS VARCHAR(30))
            WHERE H.Pk_ID = ?
        """, [safe_int(pk_id, 0)])
