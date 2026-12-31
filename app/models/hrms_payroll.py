import calendar
import math
import os
import uuid
from datetime import date, datetime
from app.db import DB
from app.security import date_id_15, next_prefixed_id, safe_date_iso, safe_float, safe_int, safe_str


class HrmsPayrollModel:
    """Comprehensive live-DB model for HRMS / Payroll (Module 13 — all 83 live pages)."""

    # ==========================================================================
    # SHARED LOOKUPS
    # ==========================================================================
    @staticmethod
    def get_lookups():
        from app.cache import data_cache, cached_call
        return cached_call(data_cache, ('hrms_payroll_lookups',), 300.0, HrmsPayrollModel._load_lookups)

    @staticmethod
    def _load_lookups():
        return {
            'months': DB.fetch_all("SELECT pk_MonthId AS id, descriptiion AS name FROM Month_Mst ORDER BY pk_MonthId"),
            'years': DB.fetch_all("SELECT pk_yearID AS id, description AS name FROM Year_Mst ORDER BY pk_yearID DESC"),
            'fin_years': DB.fetch_all("SELECT pk_finid AS id, CONVERT(VARCHAR(4), YEAR(date1)) + '-' + CONVERT(VARCHAR(4), YEAR(date2)) AS name, active FROM SAL_Financial_Year ORDER BY date1 DESC"),
            'controlling_offices': DB.fetch_all("SELECT pk_Controllid AS id, description AS name FROM Sal_ControllingOffice_Mst ORDER BY description"),
            'ddos': DB.fetch_all("SELECT pk_ddoid AS id, Description AS name, Code FROM DDO_Mst ORDER BY Description"),
            'locations': DB.fetch_all("SELECT pk_locid AS id, locname AS name FROM Location_Mst ORDER BY locname"),
            'departments': DB.fetch_all("SELECT pk_deptid AS id, description AS name FROM Department_Mst ORDER BY description"),
            'sections': DB.fetch_all("SELECT pk_sectionid AS id, description AS name FROM SAL_Section_Mst ORDER BY description"),
            'designations': DB.fetch_all("SELECT pk_desgid AS id, designation AS name FROM SAL_Designation_Mst ORDER BY designation"),
            'grades': DB.fetch_all("SELECT pk_gradeid AS id, ISNULL(NULLIF(gradename,''), gradedetails) AS name, gradepay FROM SAL_Grade_Mst ORDER BY gradepay DESC, gradename"),
            'fund_types': DB.fetch_all("SELECT pk_fundid AS id, fundtype AS name FROM fundtype_master ORDER BY OrderNo, fundtype"),
            'scheme_groups': DB.fetch_all("SELECT Pk_SchemeGroupId AS id, SchemeGroupName AS name FROM BMS_SchemeGroup_Mst ORDER BY SchemeGroupName"),
            'natures': DB.fetch_all("SELECT pk_natureid AS id, nature AS name FROM SAL_Nature_Mst ORDER BY nature"),
            'classes': DB.fetch_all("SELECT pk_classid AS id, classname AS name FROM SAL_Class_Mst ORDER BY orderlevel, classname"),
            'cities': DB.fetch_all("SELECT pk_cityid AS id, cityname AS name FROM SAL_City_Mst ORDER BY cityname"),
            'city_categories': DB.fetch_all("SELECT pk_ccid AS id, citycategory AS name FROM SAL_CityCategory_Mst ORDER BY citycategory"),
            'banks': DB.fetch_all("SELECT pk_bankid AS id, bankname AS name FROM SAL_Bank_Mst ORDER BY bankname"),
            'quarter_cats': DB.fetch_all("SELECT pk_qcatid AS id, category AS name FROM SAL_QuarterCategory_Mst ORDER BY category"),
            'formulas': DB.fetch_all("SELECT pk_formulaid AS id, formula_desc AS name, formula FROM SAL_Formula_Mst ORDER BY orderlevel, formula_desc"),
            'loan_natures': DB.fetch_all("SELECT pk_lnatureid AS id, loanNature AS name, refundable FROM SAL_LoanNature_Mst ORDER BY loanNature"),
            'arrear_types': DB.fetch_all("SELECT pk_arreartypeid AS id, arrearbilltype AS name FROM SAL_Arreartype_Mst ORDER BY orderby, pk_arreartypeid"),
            'arrear_remarks': DB.fetch_all("SELECT Pk_Rid AS id, Remarks AS name, Description FROM Sal_Arrear_Remarks_Mst ORDER BY Pk_Rid DESC"),
            'ltc_blocks': DB.fetch_all("SELECT Pk_blockid AS id, description AS name, FromYear, ToYear, active FROM SAL_LTCBlock_Mst ORDER BY FromYear DESC"),
            'heads': DB.fetch_all("SELECT pk_headid AS id, description AS name, shortdesc, headtype FROM SAL_Head_Mst WHERE active='Y' ORDER BY headtype DESC, displayorder, description"),
            'loan_heads': DB.fetch_all("SELECT pk_headid AS id, description AS name FROM SAL_Head_Mst WHERE active='Y' AND headtype='D' ORDER BY description"),
        }

    @staticmethod
    def get_active_fin_id():
        fid = DB.fetch_scalar("SELECT TOP 1 pk_finid FROM SAL_Financial_Year WHERE active = 'Y' ORDER BY date1 DESC")
        return fid or DB.fetch_scalar("SELECT TOP 1 pk_finid FROM SAL_Financial_Year ORDER BY date1 DESC") or 'CO-20'

    @staticmethod
    def search_employees_mini(q='', limit=30):
        q = safe_str(q, 80)
        if not q:
            return DB.fetch_all(f"""
                SELECT TOP {limit} E.pk_empid AS id, E.empcode, E.empname,
                       ISNULL(D.designation, '') AS designation, ISNULL(DP.description, '') AS department,
                       E.fk_ddoid, ISNULL(E.curbasic, 0) AS basic
                FROM SAL_Employee_Mst E
                LEFT JOIN SAL_Designation_Mst D ON E.fk_desgid = D.pk_desgid
                LEFT JOIN Department_Mst DP ON E.fk_deptid = DP.pk_deptid
                WHERE ISNULL(E.employeeleftstatus, 'N') = 'N'
                ORDER BY E.empname
            """)
        like = f'%{q}%'
        return DB.fetch_all(f"""
            SELECT TOP {limit} E.pk_empid AS id, E.empcode, E.empname,
                   ISNULL(D.designation, '') AS designation, ISNULL(DP.description, '') AS department,
                   E.fk_ddoid, ISNULL(E.curbasic, 0) AS basic
            FROM SAL_Employee_Mst E
            LEFT JOIN SAL_Designation_Mst D ON E.fk_desgid = D.pk_desgid
            LEFT JOIN Department_Mst DP ON E.fk_deptid = DP.pk_deptid
            WHERE E.empcode LIKE ? OR E.empname LIKE ? OR ISNULL(E.manualempcode,'') LIKE ?
            ORDER BY E.empname
        """, [like, like, like])

    # ==========================================================================
    # CASCADING LOOKUPS FOR AUTO SALARY PROCESS & PAYROLL FILTERS
    # ==========================================================================
    @staticmethod
    def get_ddos_by_controlling(controlling_id=''):
        cid = safe_str(controlling_id, 25)
        if cid:
            return DB.fetch_all("""
                SELECT pk_ddoid AS id,
                       CASE WHEN ISNULL(Code, '') <> '' THEN '[ ' + RTRIM(Code) + ' ] ' + Description ELSE Description END AS name,
                       ISNULL(Code, '') AS code, Description AS description
                FROM DDO_Mst
                WHERE fk_Controllid = ?
                ORDER BY Description
            """, [cid])
        return DB.fetch_all("""
            SELECT pk_ddoid AS id,
                   CASE WHEN ISNULL(Code, '') <> '' THEN '[ ' + RTRIM(Code) + ' ] ' + Description ELSE Description END AS name,
                   ISNULL(Code, '') AS code, Description AS description
            FROM DDO_Mst
            ORDER BY Description
        """)

    @staticmethod
    def get_locations_by_office(controlling_id='', ddo_id=''):
        cid = safe_str(controlling_id, 25)
        did = safe_str(ddo_id, 25)
        rows = []
        if did:
            rows = DB.fetch_all("""
                SELECT DISTINCT L.pk_locid AS id, L.locname AS name
                FROM DDO_Loc_Mapping M
                INNER JOIN Location_Mst L ON M.fk_locid = L.pk_locid
                WHERE M.fk_ddoid = ?
                ORDER BY L.locname
            """, [did])
        elif cid:
            rows = DB.fetch_all("""
                SELECT DISTINCT L.pk_locid AS id, L.locname AS name
                FROM DDO_Mst D
                INNER JOIN DDO_Loc_Mapping M ON D.pk_ddoid = M.fk_ddoid
                INNER JOIN Location_Mst L ON M.fk_locid = L.pk_locid
                WHERE D.fk_Controllid = ?
                ORDER BY L.locname
            """, [cid])
        if not rows:
            rows = DB.fetch_all("SELECT pk_locid AS id, locname AS name FROM Location_Mst ORDER BY locname")
        return rows

    @staticmethod
    def get_depts_by_ddo(ddo_id=''):
        did = safe_str(ddo_id, 25)
        if did:
            return DB.fetch_all("""
                SELECT DISTINCT DP.pk_deptid AS id, DP.description AS name
                FROM Sal_DDO_Dept_Map_Mst M
                INNER JOIN Sal_DDO_Dept_Map_Dtl DT ON M.pk_ddmid = DT.fk_ddmid
                INNER JOIN Department_Mst DP ON DT.fk_deptid = DP.pk_deptid
                WHERE M.fk_ddoid = ?
                ORDER BY DP.description
            """, [did])
        return DB.fetch_all("SELECT pk_deptid AS id, description AS name FROM Department_Mst ORDER BY description")

    @staticmethod
    def get_ddo_mapped_departments(ddo_id=''):
        return HrmsPayrollModel.get_depts_by_ddo(ddo_id)

    @staticmethod
    def get_scheme_groups_by_fund(fund_id=''):
        fid = safe_str(fund_id, 25)
        if fid:
            return DB.fetch_all("""
                SELECT Pk_SchemeGroupId AS id, SchemeGroupName AS name, fk_fundid
                FROM BMS_SchemeGroup_Mst
                WHERE fk_fundid = ?
                ORDER BY SchemeGroupName
            """, [fid])
        return DB.fetch_all("""
            SELECT Pk_SchemeGroupId AS id, SchemeGroupName AS name, fk_fundid
            FROM BMS_SchemeGroup_Mst
            ORDER BY SchemeGroupName
        """)

    @staticmethod
    def get_scheme_codes(fund_id='', group_id=''):
        fid = safe_str(fund_id, 25)
        gid = safe_int(group_id, 0)
        sql = """
            SELECT pk_anc AS id,
                   RTRIM(ISNULL(Headcode, '')) + ' | ' + ISNULL(HeadDescription, '') AS name,
                   ISNULL(Headcode, '') AS code, ISNULL(HeadDescription, '') AS description,
                   fk_fundid, fk_SchemeGroupId
            FROM Acct_HeadCode
            WHERE ISNULL(Active, 1) = 1
        """
        params = []
        if fid:
            sql += " AND fk_fundid = ?"
            params.append(fid)
        if gid:
            sql += " AND fk_SchemeGroupId = ?"
            params.append(gid)
        sql += " ORDER BY Headcode, HeadDescription"
        return DB.fetch_all(sql, params)

    @staticmethod
    def get_budget_sub_departments(budget_ddo_id=''):
        did = safe_str(budget_ddo_id, 25)
        rows = []
        if did and did != '0':
            rows = DB.fetch_all("""
                SELECT DISTINCT S.Pk_SectorId AS id, S.Description AS name
                FROM BMS_DDOBudgetHeadMapp_Mst M
                INNER JOIN BMS_Sector_Mst S ON M.fk_sectorid = S.Pk_SectorId
                WHERE M.fk_ddoid = ?
                ORDER BY S.Description
            """, [did])
        if not rows:
            rows = DB.fetch_all("SELECT Pk_SectorId AS id, Description AS name FROM BMS_Sector_Mst ORDER BY Sorder, Description")
        return rows

    @staticmethod
    def get_budget_schemes(budget_ddo_id='', sub_dept_id='', budget_fund_id=''):
        did = safe_str(budget_ddo_id, 25)
        sid = safe_int(sub_dept_id, 0)
        fid = safe_str(budget_fund_id, 25)
        rows = []
        if did and did != '0':
            sql = """
                SELECT DISTINCT AH.pk_anc AS id,
                       RTRIM(ISNULL(AH.Headcode, '')) + ' | ' + ISNULL(AH.HeadDescription, '') AS name
                FROM BMS_DDOBudgetHeadMapp_Mst M
                INNER JOIN Acct_HeadCode AH ON M.fk_anc = AH.pk_anc
                WHERE M.fk_ddoid = ? AND ISNULL(AH.Active, 1) = 1
            """
            params = [did]
            if sid:
                sql += " AND M.fk_sectorid = ?"
                params.append(sid)
            if fid:
                sql += " AND AH.fk_fundid = ?"
                params.append(fid)
            sql += " ORDER BY name"
            rows = DB.fetch_all(sql, params)
        if not rows:
            rows = HrmsPayrollModel.get_scheme_codes(fund_id=fid)
        return rows

    @staticmethod
    def get_auditors(auditor_type='I'):
        atype = 'E' if (auditor_type or 'I').upper() == 'E' else 'I'
        return DB.fetch_all("""
            SELECT A.Pk_auditorId AS id,
                   ISNULL(U.loginname, CAST(A.Pk_auditorId AS VARCHAR(20))) + ' - ' + ISNULL(A.LevelName, '') AS name,
                   A.AuditorType AS auditor_type,
                   A.Fk_userId AS user_id
            FROM Acct_Auditor_Mst A
            LEFT JOIN UM_Users_Mst U ON A.Fk_userId = U.pk_userId
            WHERE ISNULL(A.IsActive, 1) = 1 AND A.AuditorType = ?
            ORDER BY U.loginname, A.LevelName
        """, [atype])

    @staticmethod
    def get_salary_bill_budget_autofill(controlling_id='', ddo_id='', fund_id='', scheme_code_id=''):
        """
        Auto-fill Budget Department, Sub-Department, Budget Fund Type, and Budget Scheme
        from live mapping tables:
        1) BMS_Budget_DDO_Controlling_Mapping (for ICAR / Other Agency / Centrally Sponsored schemes)
        2) SAL_Salary_Bill_Mst live mapping history (Plan -> Comptroller VC-37 / Sector 1 / 1005; Non-Plan -> VC-37 / 1 / 382)
        3) BMS_DDOBudgetHeadMapp_Mst fallback
        """
        cid = safe_str(controlling_id, 25)
        did = safe_str(ddo_id, 25)
        fid = safe_str(fund_id, 25)
        sc = safe_int(scheme_code_id, 0)
        eff_ddo = HrmsPayrollModel._resolve_effective_bill_ddo(cid, did)
        if not eff_ddo and cid:
            eff_ddo = safe_str(DB.fetch_scalar(
                "SELECT TOP 1 pk_ddoid FROM DDO_Mst WHERE fk_Controllid = ? AND ISNULL(isparent, 0) = 1", [cid]
            ), 25)

        b_ddo, b_sub, b_fund, b_anc = '', '', fid, ''

        # 1. For ICAR / Other Agency / Centrally Sponsored with a scheme code, check BMS_Budget_DDO_Controlling_Mapping
        if fid not in ('VC-3', 'VC-1') and (eff_ddo or sc):
            sql = "SELECT TOP 1 fk_ddoid, fk_sectorid, fk_fundtype, fk_anc FROM BMS_Budget_DDO_Controlling_Mapping WHERE 1=1"
            params = []
            if eff_ddo:
                sql += " AND fk_ddoid = ?"
                params.append(eff_ddo)
            if fid:
                sql += " AND fk_fundtype = ?"
                params.append(fid)
            if sc:
                sql += " AND fk_anc = ?"
                params.append(sc)
            sql += " ORDER BY pkid DESC"
            m = DB.fetch_one(sql, params)
            if m:
                b_ddo = safe_str(m.get('fk_ddoid'), 25)
                b_sub = str(m.get('fk_sectorid') or '1')
                b_fund = safe_str(m.get('fk_fundtype') or fid, 25)
                b_anc = str(m.get('fk_anc') or '')

        # 2. Check most frequent / recent SAL_Salary_Bill_Mst budget mapping for (Controlling Office, Fund Type[, Scheme])
        if not (b_ddo and b_anc) and (cid or fid):
            sql = """
                SELECT TOP 1 fk_budget_deptId, fk_sub_deptId, fk_fundid_budget, fk_anc_budgent, COUNT(*) AS cnt
                FROM SAL_Salary_Bill_Mst
                WHERE fk_budget_deptId IS NOT NULL AND LTRIM(RTRIM(fk_budget_deptId)) <> ''
                  AND fk_anc_budgent IS NOT NULL
            """
            params = []
            if cid:
                sql += " AND fk_controllingid = ?"
                params.append(cid)
            if fid:
                sql += " AND fk_fundid = ?"
                params.append(fid)
            if sc and fid not in ('VC-3', 'VC-1'):
                sql += " AND (fk_anc = ? OR fk_anc_budgent = ?)"
                params.extend([sc, sc])
            sql += " GROUP BY fk_budget_deptId, fk_sub_deptId, fk_fundid_budget, fk_anc_budgent ORDER BY cnt DESC"
            m = DB.fetch_one(sql, params)
            if not m and fid:
                # Fallback by Fund Type globally (e.g. Plan -> Comptroller VC-37 / Sector 1 / 1005)
                m = DB.fetch_one("""
                    SELECT TOP 1 fk_budget_deptId, fk_sub_deptId, fk_fundid_budget, fk_anc_budgent, COUNT(*) AS cnt
                    FROM SAL_Salary_Bill_Mst
                    WHERE fk_fundid = ? AND fk_budget_deptId IS NOT NULL AND fk_anc_budgent IS NOT NULL
                    GROUP BY fk_budget_deptId, fk_sub_deptId, fk_fundid_budget, fk_anc_budgent
                    ORDER BY cnt DESC
                """, [fid])
            if m:
                b_ddo = safe_str(m.get('fk_budget_deptId'), 25)
                b_sub = safe_str(m.get('fk_sub_deptId') or '1', 20)
                b_fund = safe_str(m.get('fk_fundid_budget') or fid, 25)
                b_anc = str(m.get('fk_anc_budgent') or '')

        # 3. Fallback directly to BMS_DDOBudgetHeadMapp_Mst
        if not (b_ddo and b_anc):
            cand_ddo = eff_ddo or 'VC-37'
            sql = """
                SELECT TOP 1 M.fk_ddoid, M.fk_sectorid, AH.fk_fundid, M.fk_anc
                FROM BMS_DDOBudgetHeadMapp_Mst M
                INNER JOIN Acct_HeadCode AH ON M.fk_anc = AH.pk_anc
                WHERE M.fk_ddoid = ?
            """
            params = [cand_ddo]
            if fid:
                sql += " AND AH.fk_fundid = ?"
                params.append(fid)
            sql += " ORDER BY M.Pk_MappId DESC"
            m = DB.fetch_one(sql, params)
            if m:
                b_ddo = safe_str(m.get('fk_ddoid'), 25)
                b_sub = str(m.get('fk_sectorid') or '1')
                b_fund = safe_str(m.get('fk_fundid') or fid, 25)
                b_anc = str(m.get('fk_anc') or '')

        return {
            'found': bool(b_ddo),
            'budget_ddo_id': b_ddo,
            'sub_dept_id': b_sub or '1',
            'budget_fund_id': b_fund or fid,
            'budget_anc_id': b_anc,
            'sub_departments': HrmsPayrollModel.get_budget_sub_departments(b_ddo),
            'budget_schemes': HrmsPayrollModel.get_budget_schemes(b_ddo, b_sub, b_fund or fid),
        }

    @staticmethod
    def get_dept_scheme_autofill(controlling_id='', ddo_id='', dept_id='', desig_id=''):
        """
        Auto-fill Fund Type, Scheme Group, and Scheme Code from SAL_DesignationFundType_Map
        when DDO and Department (and optionally Designation) are selected.
        """
        cid = safe_str(controlling_id, 25)
        did = safe_str(ddo_id, 25)
        dpid = safe_str(dept_id, 25)
        dgid = safe_str(desig_id, 25)
        if not (did or dpid):
            return {'found': False}
        eff_ddo = HrmsPayrollModel._resolve_effective_bill_ddo(cid, did) or did
        sql = """
            SELECT TOP 1 fk_fundtypeid, fk_SchemeGroupId, fk_anc, COUNT(*) AS cnt
            FROM SAL_DesignationFundType_Map
            WHERE fk_fundtypeid IS NOT NULL AND fk_anc IS NOT NULL
        """
        params = []
        if cid:
            sql += " AND fk_ControllId = ?"
            params.append(cid)
        if eff_ddo:
            sql += " AND fk_ddoid = ?"
            params.append(eff_ddo)
        if dpid:
            sql += " AND fk_deptid = ?"
            params.append(dpid)
        if dgid:
            sql += " AND fk_desigid = ?"
            params.append(dgid)
        sql += " GROUP BY fk_fundtypeid, fk_SchemeGroupId, fk_anc ORDER BY cnt DESC"
        row = DB.fetch_one(sql, params)
        if not row and dgid:
            # Retry without designation
            return HrmsPayrollModel.get_dept_scheme_autofill(cid, did, dpid, '')
        if not row:
            return {'found': False}
        fid = safe_str(row.get('fk_fundtypeid'), 25)
        sgid = str(row.get('fk_SchemeGroupId') or '')
        anc = str(row.get('fk_anc') or '')
        return {
            'found': True,
            'fund_id': fid,
            'scheme_group_id': sgid,
            'scheme_code_id': anc,
            'scheme_groups': HrmsPayrollModel.get_scheme_groups_by_fund(fid),
            'scheme_codes': HrmsPayrollModel.get_scheme_codes(fid, sgid),
        }

    @staticmethod
    def get_employee_auto_fill(code='', emp_id=''):
        eid = safe_str(emp_id, 25)
        c = safe_str(code, 50)
        if not (eid or c):
            return None
        if eid:
            emp = DB.fetch_one("""
                SELECT TOP 1 pk_empid, ISNULL(empcode, '') AS empcode, ISNULL(manualempcode, '') AS manualempcode,
                       ISNULL(empname, '') AS empname, ISNULL(fk_controllingid, '') AS fk_controllingid,
                       ISNULL(fk_locid, '') AS fk_locid, ISNULL(fk_ddoid, '') AS fk_ddoid,
                       ISNULL(fk_desgid, '') AS fk_desgid, ISNULL(fk_deptid, '') AS fk_deptid,
                       ISNULL(fk_sectionid, '') AS fk_sectionid,
                       ISNULL(fk_natureid, '') AS fk_natureid, ISNULL(fk_cityid, '') AS fk_cityid, ISNULL(fk_fundid, '') AS fk_fundid,
                       ISNULL(CAST(fk_SubGroupId AS VARCHAR(20)), '') AS fk_SubGroupId,
                       ISNULL(CAST(fk_anc AS VARCHAR(20)), '') AS fk_anc,
                       ISNULL(fk_cfundid, '') AS fk_cfundid,
                       ISNULL(CAST(fk_cSubGroupId AS VARCHAR(20)), '') AS fk_cSubGroupId,
                       ISNULL(CAST(fk_anc_child AS VARCHAR(20)), '') AS fk_canc,
                       ISNULL(CAST(fk_saltypeid AS VARCHAR(20)), '') AS fk_saltypeid,
                       ISNULL(typeofallowance, '') AS typeofallowance,
                       UPPER(LTRIM(RTRIM(ISNULL(employeeleftstatus, 'N')))) AS employeeleftstatus,
                       ISNULL(stopsalary, 0) AS stopsalary
                FROM SAL_Employee_Mst WHERE pk_empid = ?
            """, [eid])
        else:
            emp = DB.fetch_one("""
                SELECT TOP 1 pk_empid, ISNULL(empcode, '') AS empcode, ISNULL(manualempcode, '') AS manualempcode,
                       ISNULL(empname, '') AS empname, ISNULL(fk_controllingid, '') AS fk_controllingid,
                       ISNULL(fk_locid, '') AS fk_locid, ISNULL(fk_ddoid, '') AS fk_ddoid,
                       ISNULL(fk_desgid, '') AS fk_desgid, ISNULL(fk_deptid, '') AS fk_deptid,
                       ISNULL(fk_sectionid, '') AS fk_sectionid,
                       ISNULL(fk_natureid, '') AS fk_natureid, ISNULL(fk_cityid, '') AS fk_cityid, ISNULL(fk_fundid, '') AS fk_fundid,
                       ISNULL(CAST(fk_SubGroupId AS VARCHAR(20)), '') AS fk_SubGroupId,
                       ISNULL(CAST(fk_anc AS VARCHAR(20)), '') AS fk_anc,
                       ISNULL(fk_cfundid, '') AS fk_cfundid,
                       ISNULL(CAST(fk_cSubGroupId AS VARCHAR(20)), '') AS fk_cSubGroupId,
                       ISNULL(CAST(fk_anc_child AS VARCHAR(20)), '') AS fk_canc,
                       ISNULL(CAST(fk_saltypeid AS VARCHAR(20)), '') AS fk_saltypeid,
                       ISNULL(typeofallowance, '') AS typeofallowance,
                       UPPER(LTRIM(RTRIM(ISNULL(employeeleftstatus, 'N')))) AS employeeleftstatus,
                       ISNULL(stopsalary, 0) AS stopsalary
                FROM SAL_Employee_Mst
                WHERE empcode = ? OR manualempcode = ?
            """, [c, c])
        if not emp:
            return None
        # Resolve primary & child scheme group from Acct_HeadCode if missing or legacy non-numeric
        pg_id = emp.get('fk_SubGroupId') or ''
        if (not pg_id or not pg_id.isdigit()) and emp.get('fk_anc') and str(emp['fk_anc']).isdigit():
            pg_row = DB.fetch_one("SELECT fk_SchemeGroupId FROM Acct_HeadCode WHERE Pk_ANC = ?", [int(emp['fk_anc'])])
            if pg_row and pg_row.get('fk_SchemeGroupId'):
                pg_id = str(pg_row['fk_SchemeGroupId'])
                emp['fk_SubGroupId'] = pg_id
        cg_id = emp.get('fk_cSubGroupId') or ''
        if (not cg_id or not cg_id.isdigit()) and emp.get('fk_canc') and str(emp['fk_canc']).isdigit():
            cg_row = DB.fetch_one("SELECT fk_SchemeGroupId FROM Acct_HeadCode WHERE Pk_ANC = ?", [int(emp['fk_canc'])])
            if cg_row and cg_row.get('fk_SchemeGroupId'):
                cg_id = str(cg_row['fk_SchemeGroupId'])
                emp['fk_cSubGroupId'] = cg_id
        return {
            'employee': emp,
            'ddos': HrmsPayrollModel.get_ddos_by_controlling(emp['fk_controllingid']),
            'locations': HrmsPayrollModel.get_locations_by_office(emp['fk_controllingid'], emp['fk_ddoid']),
            'departments': HrmsPayrollModel.get_depts_by_ddo(emp['fk_ddoid']),
            'sections': HrmsPayrollModel.get_sections_by_dept(emp['fk_deptid']),
            'scheme_groups': HrmsPayrollModel.get_scheme_groups_by_fund(emp['fk_fundid']),
            'scheme_codes': HrmsPayrollModel.get_scheme_codes(emp['fk_fundid'], emp['fk_SubGroupId']),
            'scheme_groups2': HrmsPayrollModel.get_scheme_groups_by_fund(emp['fk_cfundid']),
            'scheme_codes2': HrmsPayrollModel.get_scheme_codes(emp['fk_cfundid'], cg_id),
        }

    # ==========================================================================
    # PART 1: PAYROLL MASTERS (ALL 24 LIVE PAGES)
    # ==========================================================================
    @staticmethod
    def get_financial_years():
        return DB.fetch_all("""
            SELECT pk_finid AS id,
                   CONVERT(VARCHAR(10), date1, 120) AS date1,
                   CONVERT(VARCHAR(10), date2, 120) AS date2,
                   CONVERT(VARCHAR(11), date1, 106) AS date1_disp,
                   CONVERT(VARCHAR(11), date2, 106) AS date2_disp,
                   CONVERT(VARCHAR(10), date1, 103) AS date1_dmy,
                   CONVERT(VARCHAR(10), date2, 103) AS date2_dmy,
                   YEAR(date1) AS start_year,
                   Lyear, active, orderno
            FROM SAL_Financial_Year ORDER BY date1 DESC
        """)

    @staticmethod
    def save_financial_year(data, user_id):
        yr = safe_int(data.get('year'), 0, 1950, 2100)
        if yr:
            d1 = f"{yr:04d}-04-01"
            d2 = f"{yr + 1:04d}-03-31"
        else:
            d1 = safe_date_iso(data.get('from_date'))
            d2 = safe_date_iso(data.get('to_date'))
            yr = int(d1[:4]) if d1 else 0
        if not d1 or not d2:
            return False, 'Please select Year to generate From Date and To Date.'

        edit_id = safe_str(data.get('pk_id'), 25)
        dup = DB.fetch_scalar(
            "SELECT COUNT(*) FROM SAL_Financial_Year WHERE YEAR(date1) = ? AND pk_finid <> ?",
            [yr, edit_id]
        ) or 0
        if dup:
            return False, f'Financial Year {yr}-{yr + 1} already exists.'

        lyear = safe_int(data.get('lyear'), yr, 1950, 2100)
        uid = safe_str(user_id or 'admin', 15)
        dt_id = date_id_15()
        if edit_id:
            DB.execute("""
                UPDATE SAL_Financial_Year SET date1=?, date2=?, fk_updUserID=?, fk_updDateID=?
                WHERE pk_finid=?
            """, [d1, d2, uid, dt_id, edit_id])
            return True, f'Financial Year {yr}-{yr + 1} updated successfully.'
        new_id = next_prefixed_id('SAL_Financial_Year', 'pk_finid', 'CO-')
        next_ord = int(DB.fetch_scalar("SELECT ISNULL(MAX(orderno), 0) FROM SAL_Financial_Year") or 0) + 1
        DB.execute("""
            INSERT INTO SAL_Financial_Year
                (pk_finid, date1, date2, Lyear, active, orderno, fk_insUserID, fk_updUserID, fk_insDateID, fk_updDateID)
            VALUES (?, ?, ?, ?, 'N', ?, ?, ?, ?, ?)
        """, [new_id, d1, d2, lyear, next_ord, uid, uid, dt_id, dt_id])
        return True, f'Financial Year 01 Apr {yr} - 31 Mar {yr + 1} saved successfully.'

    @staticmethod
    def delete_financial_year(pk_id):
        fid = safe_str(pk_id, 25)
        row = DB.fetch_one("SELECT pk_finid, active FROM SAL_Financial_Year WHERE pk_finid = ?", [fid])
        if not row:
            return False, 'Financial Year not found.'
        if (row.get('active') or '').upper() == 'Y':
            return False, 'Cannot delete the currently active Financial Year.'
        DB.execute("DELETE FROM SAL_Financial_Year WHERE pk_finid = ?", [fid])
        return True, 'Financial Year deleted successfully.'

    @staticmethod
    def set_active_financial_year(fin_id, leave_year=None, user_id=''):
        fid = safe_str(fin_id, 25)
        if not fid:
            return False, 'Please select a Financial Year.'
        exists = DB.fetch_scalar("SELECT COUNT(*) FROM SAL_Financial_Year WHERE pk_finid = ?", [fid])
        if not exists:
            return False, 'Selected Financial Year not found.'
        uid = safe_str(user_id or 'admin', 15)
        dt_id = date_id_15()
        DB.execute("UPDATE SAL_Financial_Year SET active = 'N'")
        ly = safe_int(leave_year, 0, 1950, 2100)
        if ly:
            DB.execute(
                "UPDATE SAL_Financial_Year SET active = 'Y', Lyear = ?, fk_updUserID = ?, fk_updDateID = ? WHERE pk_finid = ?",
                [ly, uid, dt_id, fid]
            )
            return True, f'Active Financial Year and Leave Year ({ly}) updated successfully.'
        DB.execute(
            "UPDATE SAL_Financial_Year SET active = 'Y', fk_updUserID = ?, fk_updDateID = ? WHERE pk_finid = ?",
            [uid, dt_id, fid]
        )
        return True, 'Active Financial Year updated successfully.'

    # Year Master (Year_Mst — SAL_Year_Master.aspx)
    @staticmethod
    def get_year_masters():
        return DB.fetch_all("SELECT pk_yearID AS id, description AS year_name FROM Year_Mst ORDER BY pk_yearID DESC")

    @staticmethod
    def get_year_masters_paginated(page=1, per_page=10):
        page = max(1, safe_int(page, 1))
        per_page = max(1, min(100, safe_int(per_page, 10)))
        total = DB.fetch_scalar("SELECT COUNT(*) FROM Year_Mst") or 0
        offset = (page - 1) * per_page
        items = DB.fetch_all(
            "SELECT pk_yearID AS id, ISNULL(description, CAST(pk_yearID AS VARCHAR(10))) AS year_name "
            "FROM Year_Mst ORDER BY pk_yearID DESC OFFSET ? ROWS FETCH NEXT ? ROWS ONLY",
            [offset, per_page],
        )
        return items, int(total)

    @staticmethod
    def _year_is_referenced(yr_id):
        checks = (
            ("SAL_Salary_Master", "fk_yearId = ? OR fk_pyearId = ?", [yr_id, yr_id]),
            ("SAL_Salary_Bill_Mst", "fk_yearId = ?", [yr_id]),
            ("SAL_Attendance_Details", "fk_yearId = ?", [yr_id]),
            ("SAL_Financial_Year", "Lyear = ?", [yr_id]),
            ("SAL_LTCBlock_Mst", "FromYear = ? OR ToYear = ?", [yr_id, yr_id]),
        )
        for tbl, cond, params in checks:
            cnt = DB.fetch_scalar(f"SELECT COUNT(*) FROM [{tbl}] WHERE {cond}", params) or 0
            if cnt > 0:
                return True
        return False

    @staticmethod
    def save_year_master(data):
        raw_yr = safe_str(data.get('year'), 10)
        if not raw_yr or not raw_yr.isdigit() or len(raw_yr) != 4:
            return False, 'Valid 4-digit Year (1900-2100) is required.'
        yr = int(raw_yr)
        if yr < 1900 or yr > 2100:
            return False, 'Valid 4-digit Year (1900-2100) is required.'

        orig_raw = safe_str(data.get('orig_id'), 10)
        if orig_raw and orig_raw.isdigit():
            orig_yr = int(orig_raw)
            orig_exists = DB.fetch_scalar("SELECT COUNT(*) FROM Year_Mst WHERE pk_yearID = ?", [orig_yr]) or 0
            if not orig_exists:
                return False, f'Original Year {orig_yr} not found.'
            if yr == orig_yr:
                DB.execute("UPDATE Year_Mst SET description = ? WHERE pk_yearID = ?", [str(yr), orig_yr])
                return True, 'Record Updated Successfully !'
            dup = DB.fetch_scalar("SELECT COUNT(*) FROM Year_Mst WHERE pk_yearID = ?", [yr]) or 0
            if dup:
                return False, f'Year {yr} already exists.'
            if HrmsPayrollModel._year_is_referenced(orig_yr):
                return False, f'Cannot modify Year {orig_yr} because it is referenced in payroll/financial records.'
            DB.execute("UPDATE Year_Mst SET pk_yearID = ?, description = ? WHERE pk_yearID = ?", [yr, str(yr), orig_yr])
            return True, 'Record Updated Successfully !'

        exists = DB.fetch_scalar("SELECT COUNT(*) FROM Year_Mst WHERE pk_yearID = ?", [yr]) or 0
        if exists:
            return False, f'Year {yr} already exists.'
        DB.execute("INSERT INTO Year_Mst (pk_yearID, description) VALUES (?, ?)", [yr, str(yr)])
        return True, 'Record Saved Successfully !'

    @staticmethod
    def delete_year_master(yr_id):
        yr = safe_int(yr_id, 0)
        if not yr:
            return False, 'Invalid Year ID.'
        exists = DB.fetch_scalar("SELECT COUNT(*) FROM Year_Mst WHERE pk_yearID = ?", [yr]) or 0
        if not exists:
            return False, f'Year {yr} not found.'
        if HrmsPayrollModel._year_is_referenced(yr):
            return False, f'Cannot delete Year {yr} because it is referenced in payroll/financial/attendance records.'
        DB.execute("DELETE FROM Year_Mst WHERE pk_yearID = ?", [yr])
        return True, 'Record Deleted Successfully !'

    # LTC Block Year Master (SAL_LTCBlock_Mst)
    @staticmethod
    def get_ltc_blocks():
        return DB.fetch_all("""
            SELECT Pk_blockid AS id, FromYear, ToYear, ISNULL(description, '') AS description,
                   CAST(ISNULL(active, 0) AS INT) AS active
            FROM SAL_LTCBlock_Mst
            ORDER BY FromYear ASC, Pk_blockid ASC
        """)

    @staticmethod
    def save_ltc_block(data):
        pk_id = safe_int(data.get('pk_id'), 0)
        yr_raw = safe_str(data.get('year_start') or data.get('from_year'), 10)
        if not yr_raw.isdigit():
            return False, 'Please select a Year.'
        fy = int(yr_raw)
        if fy < 1980 or fy > 2100:
            return False, 'Invalid Year.'
        ty_raw = safe_str(data.get('to_year'), 10)
        ty = int(ty_raw) if (ty_raw.isdigit() and 1980 <= int(ty_raw) <= 2100) else (fy + 3)
        desc = f'01 Jan {fy} - 31 Dec {ty}'[:25]
        dup = DB.fetch_one(
            "SELECT Pk_blockid FROM SAL_LTCBlock_Mst WHERE FromYear = ? AND ToYear = ? AND Pk_blockid <> ?",
            [fy, ty, pk_id or 0]
        )
        if dup:
            return False, f'LTC Block Year {fy} - {ty} already exists.'
        if pk_id:
            DB.execute("UPDATE SAL_LTCBlock_Mst SET FromYear=?, ToYear=?, description=? WHERE Pk_blockid=?", [fy, ty, desc, pk_id])
            return True, 'LTC Block Year updated successfully.'
        DB.execute("INSERT INTO SAL_LTCBlock_Mst (FromYear, ToYear, description, active) VALUES (?, ?, ?, 0)", [fy, ty, desc])
        return True, 'LTC Block Year saved successfully.'

    @staticmethod
    def activate_ltc_block(pk_id):
        bid = safe_int(pk_id, 0)
        if not bid:
            return False, 'Please select an LTC Block Year.'
        exists = DB.fetch_one("SELECT Pk_blockid, description FROM SAL_LTCBlock_Mst WHERE Pk_blockid = ?", [bid])
        if not exists:
            return False, 'Selected LTC Block Year not found.'
        DB.execute("UPDATE SAL_LTCBlock_Mst SET active = 0")
        DB.execute("UPDATE SAL_LTCBlock_Mst SET active = 1 WHERE Pk_blockid = ?", [bid])
        return True, f"Active LTC Block Year changed to {exists.get('description') or bid}."

    @staticmethod
    def delete_ltc_block(pk_id):
        return DB.execute("DELETE FROM SAL_LTCBlock_Mst WHERE Pk_blockid = ?", [safe_int(pk_id, 0)])

    # Association Master (SAL_Association_Mst)
    @staticmethod
    def get_associations():
        return DB.fetch_all("SELECT PK_Asso_ID AS id, Association_Name AS name, Fees, ISNULL(Remarks,'') AS Remarks, ISNULL(Pension,0) AS Pension FROM SAL_Association_Mst ORDER BY PK_Asso_ID")

    @staticmethod
    def save_association(data):
        pk_id = safe_int(data.get('pk_id'), 0)
        name = safe_str(data.get('name'), 100)
        fees = safe_int(data.get('fees'), 0, 0, 1000000)
        remarks = safe_str(data.get('remarks'), 250)
        pension = 1 if data.get('pension') else 0
        if not name:
            return False, 'Association Name is required.'
        if pk_id:
            DB.execute("UPDATE SAL_Association_Mst SET Association_Name=?, Fees=?, Remarks=?, Pension=? WHERE PK_Asso_ID=?", [name, fees, remarks, pension, pk_id])
            return True, 'Association updated successfully.'
        DB.execute("INSERT INTO SAL_Association_Mst (Association_Name, Fees, Remarks, Pension) VALUES (?, ?, ?, ?)", [name, fees, remarks, pension])
        return True, 'Association saved successfully.'

    @staticmethod
    def delete_association(pk_id):
        return DB.execute("DELETE FROM SAL_Association_Mst WHERE PK_Asso_ID = ?", [safe_int(pk_id, 0)])

    # Nature Master (SAL_Nature_Mst)
    @staticmethod
    def get_natures():
        return DB.fetch_all("SELECT pk_natureid AS id, nature AS name, ISNULL(naturecode,'') AS code FROM SAL_Nature_Mst ORDER BY nature")

    @staticmethod
    def save_nature(data, user_id):
        pk_id = safe_str(data.get('pk_id'), 25)
        name = safe_str(data.get('nature_name'), 50)
        if not name:
            return False, 'Nature Name is required.'
        dup = DB.fetch_one(
            "SELECT pk_natureid FROM SAL_Nature_Mst WHERE LOWER(LTRIM(RTRIM(nature))) = LOWER(?) AND pk_natureid <> ?",
            [name, pk_id or '']
        )
        if dup:
            return False, f"Nature '{name}' already exists."
        uid = safe_str(user_id or 'admin', 15)
        dt_id = date_id_15()
        if pk_id:
            DB.execute("UPDATE SAL_Nature_Mst SET nature=?, fk_updUserID=?, fk_updDateID=? WHERE pk_natureid=?", [name, uid, dt_id, pk_id])
            return True, 'Nature updated successfully.'
        new_id = next_prefixed_id('SAL_Nature_Mst', 'pk_natureid', 'NT-')
        DB.execute("""
            INSERT INTO SAL_Nature_Mst (pk_natureid, nature, fk_insUserID, fk_updUserID, fk_insDateID, fk_updDateID)
            VALUES (?, ?, ?, ?, ?, ?)
        """, [new_id, name, uid, uid, dt_id, dt_id])
        return True, 'Nature saved successfully.'

    @staticmethod
    def delete_nature(pk_id):
        pid = safe_str(pk_id, 25)
        if not pid:
            return False, 'Invalid nature ID.'
        try:
            DB.execute("DELETE FROM SAL_Nature_Mst WHERE pk_natureid = ?", [pid])
            return True, 'Nature deleted successfully.'
        except Exception:
            return False, 'Cannot delete nature because it is referenced by existing records.'

    # Formula Master (SAL_Formula_Mst)
    @staticmethod
    def get_formulas():
        return DB.fetch_all("SELECT pk_formulaid AS id, formula_desc, formula, orderlevel FROM SAL_Formula_Mst ORDER BY orderlevel, formula_desc")

    @staticmethod
    def save_formula(data, user_id):
        pk_id = safe_str(data.get('pk_id'), 25)
        desc = safe_str(data.get('formula_desc'), 150)
        formula = safe_str(data.get('formula'), 300)
        order = safe_int(data.get('orderlevel'), 1, 0, 999)
        if not (desc and formula):
            return False, 'Description and Formula are required.'
        uid = safe_str(user_id, 15)
        dt_id = date_id_15()
        if pk_id:
            DB.execute("UPDATE SAL_Formula_Mst SET formula_desc=?, formula=?, orderlevel=?, fk_updUserID=?, fk_updDateID=? WHERE pk_formulaid=?",
                       [desc, formula, order, uid, dt_id, pk_id])
            return True, 'Formula updated successfully.'
        new_id = next_prefixed_id('SAL_Formula_Mst', 'pk_formulaid', 'FM-')
        DB.execute("""
            INSERT INTO SAL_Formula_Mst (pk_formulaid, formula_desc, formula, orderlevel, fk_insUserID, fk_updUserID, fk_insDateID, fk_updDateID)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?)
        """, [new_id, desc, formula, order, uid, uid, dt_id, dt_id])
        return True, 'Formula saved successfully.'

    @staticmethod
    def delete_formula(pk_id):
        return DB.execute("DELETE FROM SAL_Formula_Mst WHERE pk_formulaid = ?", [safe_str(pk_id, 25)])

    # Loan Nature Master (SAL_LoanNature_Mst)
    @staticmethod
    def get_loan_natures():
        return DB.fetch_all("SELECT pk_lnatureid AS id, loanNature AS name, refundable, fixedorder FROM SAL_LoanNature_Mst ORDER BY loanNature")

    @staticmethod
    def save_loan_nature(data, user_id):
        pk_id = safe_str(data.get('pk_id'), 25)
        name = safe_str(data.get('loan_nature'), 50)
        ref = 'Y' if data.get('refundable') in ('Y', '1', 'on', True) else 'N'
        if not name:
            return False, 'Loan Nature Name is required.'
        dup = DB.fetch_one(
            "SELECT pk_lnatureid FROM SAL_LoanNature_Mst WHERE LOWER(LTRIM(RTRIM(loanNature))) = LOWER(?) AND pk_lnatureid <> ?",
            [name, pk_id or '']
        )
        if dup:
            return False, f"Loan Nature '{name}' already exists."
        uid = safe_str(user_id or 'admin', 15)
        dt_id = date_id_15()
        if pk_id:
            DB.execute("UPDATE SAL_LoanNature_Mst SET loanNature=?, refundable=?, fk_updUserID=?, fk_updDateID=? WHERE pk_lnatureid=?",
                       [name, ref, uid, dt_id, pk_id])
            return True, 'Loan Nature updated successfully.'
        new_id = next_prefixed_id('SAL_LoanNature_Mst', 'pk_lnatureid', 'LN-')
        DB.execute("""
            INSERT INTO SAL_LoanNature_Mst (pk_lnatureid, loanNature, refundable, fk_insUserID, fk_updUserID, fk_insDateID, fk_updDateID)
            VALUES (?, ?, ?, ?, ?, ?, ?)
        """, [new_id, name, ref, uid, uid, dt_id, dt_id])
        return True, 'Loan Nature saved successfully.'

    @staticmethod
    def delete_loan_nature(pk_id):
        pid = safe_str(pk_id, 25)
        if not pid:
            return False, 'Invalid loan nature ID.'
        try:
            DB.execute("DELETE FROM SAL_LoanNature_Mst WHERE pk_lnatureid = ?", [pid])
            return True, 'Loan Nature deleted successfully.'
        except Exception:
            return False, 'Cannot delete loan nature because it is referenced by existing records.'

    # DA Rate Master (SAL_DARate_Mst)
    @staticmethod
    def get_da_formulas():
        return DB.fetch_all("""
            SELECT pk_formulaid AS id, formula_desc
            FROM SAL_Formula_Mst
            WHERE LOWER(ISNULL(formula_desc, '')) LIKE '%da%'
            ORDER BY formula_desc
        """)

    @staticmethod
    def get_da_rates():
        rows = DB.fetch_all("""
            SELECT R.pk_rateid AS id, R.ratedefinedfor, R.paidrate, R.actualrate,
                   CONVERT(VARCHAR(10), R.fromdate, 120) AS fromdate,
                   CONVERT(VARCHAR(10), R.fromdate, 103) AS fromdate_disp,
                   CONVERT(VARCHAR(10), R.todate, 120) AS todate,
                   CONVERT(VARCHAR(10), R.todate, 103) AS todate_disp,
                   CAST(ISNULL(R.isPension, 0) AS INT) AS is_pension,
                   ISNULL(R.fk_formulaid_NonTeaching, '') AS f_nt,
                   ISNULL(R.fk_formulaid_Teaching, '') AS f_t,
                   ISNULL(F1.formula_desc, '') AS formula_nt_name,
                   ISNULL(F2.formula_desc, '') AS formula_t_name
            FROM SAL_DARate_Mst R
            LEFT JOIN SAL_Formula_Mst F1 ON R.fk_formulaid_NonTeaching = F1.pk_formulaid
            LEFT JOIN SAL_Formula_Mst F2 ON R.fk_formulaid_Teaching = F2.pk_formulaid
            ORDER BY R.pk_rateid ASC
        """)
        for r in rows:
            r['rate_label'] = 'DA' if safe_int(r.get('ratedefinedfor'), 1) == 1 else 'MA'
            r['paidrate_disp'] = HrmsPayrollModel._format_pm_amount(r.get('paidrate'))
            r['actualrate_disp'] = HrmsPayrollModel._format_pm_amount(r.get('actualrate'))
        return rows

    @staticmethod
    def _parse_any_date(val):
        s = safe_str(val, 20)
        if not s:
            return None
        iso = safe_date_iso(s)
        if iso:
            return iso
        for fmt in ('%d/%m/%Y', '%d-%m-%Y'):
            try:
                return datetime.strptime(s, fmt).strftime('%Y-%m-%d')
            except ValueError:
                pass
        return None

    @staticmethod
    def save_da_rate(data):
        pk_id = safe_int(data.get('pk_id'), 0)
        rfor = safe_int(data.get('ratedefinedfor'), 1)
        paid_s = safe_str(data.get('paidrate'), 10)
        actual_s = safe_str(data.get('actualrate'), 10)
        if not paid_s or not actual_s:
            return False, 'Paid Rate and Actual Rate are required.'
        try:
            paid = round(float(paid_s), 2)
            actual = round(float(actual_s), 2)
        except ValueError:
            return False, 'Paid Rate and Actual Rate must be valid numbers.'
        if paid < 0 or paid > 500 or actual < 0 or actual > 500:
            return False, 'Paid Rate and Actual Rate must be between 0 and 500.'
        fdate = HrmsPayrollModel._parse_any_date(data.get('fromdate'))
        tdate = HrmsPayrollModel._parse_any_date(data.get('todate'))
        if not fdate:
            return False, 'Effective From Date is required.'
        if not tdate:
            return False, 'Effective To Date is required.'
        if tdate < fdate:
            return False, 'Effective To Date cannot be earlier than Effective From Date.'
        is_pen = 1 if data.get('is_pension') in ('1', 'Y', 'on', True) else 0
        f_nt = safe_str(data.get('formula_nt'), 25)
        f_nt = None if (not f_nt or f_nt == '0') else f_nt
        f_t = safe_str(data.get('formula_t'), 25)
        f_t = None if (not f_t or f_t == '0') else f_t
        if pk_id:
            DB.execute("""
                UPDATE SAL_DARate_Mst SET ratedefinedfor=?, paidrate=?, actualrate=?, fromdate=?, todate=?,
                       isPension=?, fk_formulaid_NonTeaching=?, fk_formulaid_Teaching=?
                WHERE pk_rateid=?
            """, [rfor, paid, actual, fdate, tdate, is_pen, f_nt, f_t, pk_id])
            return True, 'DA/MA Rate updated successfully.'
        DB.execute("""
            INSERT INTO SAL_DARate_Mst (ratedefinedfor, paidrate, actualrate, fromdate, todate, isPension, fk_formulaid_NonTeaching, fk_formulaid_Teaching)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?)
        """, [rfor, paid, actual, fdate, tdate, is_pen, f_nt, f_t])
        return True, 'DA/MA Rate saved successfully.'

    @staticmethod
    def delete_da_rate(pk_id):
        pid = safe_int(pk_id, 0)
        if not pid:
            return False, 'Invalid DA rate ID.'
        try:
            DB.execute("DELETE FROM SAL_DARate_Mst WHERE pk_rateid = ?", [pid])
            return True, 'DA/MA Rate deleted successfully.'
        except Exception:
            return False, 'Cannot delete DA/MA Rate because it is referenced by existing records.'

    # Bank Master (SAL_Bank_Mst)
    @staticmethod
    def get_banks_paginated(page=1, per_page=10, search=''):
        offset = max(0, (page - 1) * per_page)
        where, params = "WHERE 1=1", []
        if search:
            where += " AND (bankname LIKE ? OR ISNULL(BranchName,'') LIKE ? OR ISNULL(CityName,'') LIKE ? OR ISNULL(IFSCCode,'') LIKE ?)"
            like = f'%{safe_str(search, 80)}%'
            params.extend([like, like, like, like])
        total = DB.fetch_scalar(f"SELECT COUNT(*) FROM SAL_Bank_Mst {where}", params) or 0
        rows = DB.fetch_all(f"""
            SELECT pk_bankid AS id, bankname, ISNULL(BranchName,'') AS branch_name,
                   ISNULL(CityName,'') AS city_name, ISNULL(StateName,'') AS state_name,
                   ISNULL(IFSCCode,'') AS ifsc_code, ISNULL(MICRno,'') AS micr_no,
                   ISNULL(address,'') AS address,
                   ISNULL(contactperson1,'') AS cp1, ISNULL(contactno1,'') AS cn1,
                   ISNULL(contactperson2,'') AS cp2, ISNULL(contactno2,'') AS cn2,
                   ISNULL(remarks,'') AS remarks
            FROM SAL_Bank_Mst {where}
            ORDER BY bankname, pk_bankid
            OFFSET {offset} ROWS FETCH NEXT {per_page} ROWS ONLY
        """, params)
        return rows, int(total)

    @staticmethod
    def get_bank_detail(pk_id):
        pid = safe_str(pk_id, 25)
        if not pid:
            return None
        return DB.fetch_one("""
            SELECT pk_bankid AS id, ISNULL(bankname,'') AS bankname, ISNULL(BranchName,'') AS branch_name,
                   ISNULL(CityName,'') AS city_name, ISNULL(StateName,'') AS state_name,
                   ISNULL(IFSCCode,'') AS ifsc_code, ISNULL(MICRno,'') AS micr_no,
                   ISNULL(address,'') AS address,
                   ISNULL(contactperson1,'') AS cp1, ISNULL(contactno1,'') AS cn1,
                   ISNULL(contactperson2,'') AS cp2, ISNULL(contactno2,'') AS cn2,
                   ISNULL(remarks,'') AS remarks
            FROM SAL_Bank_Mst WHERE pk_bankid = ?
        """, [pid])

    @staticmethod
    def save_bank(data, user_id):
        pk_id = safe_str(data.get('pk_id'), 15)
        name = safe_str(data.get('bankname'), 255)
        branch = safe_str(data.get('branch_name'), 255)
        city = safe_str(data.get('city_name'), 100)
        state = safe_str(data.get('state_name'), 100)
        ifsc = safe_str(data.get('ifsc_code'), 50)
        micr = safe_str(data.get('micr_no'), 50)
        cp1 = safe_str(data.get('cp1'), 255)
        cn1 = safe_str(data.get('cn1'), 50)
        cp2 = safe_str(data.get('cp2'), 255)
        cn2 = safe_str(data.get('cn2'), 50)
        addr = safe_str(data.get('address'), 255)
        remarks = safe_str(data.get('remarks'), 255)
        if not name:
            return False, 'Bank Name is required.'
        if not branch:
            return False, 'Branch Name is required.'
        if not city:
            return False, 'City is required.'
        if not state:
            return False, 'State is required.'
        uid = safe_str(user_id or 'admin', 15)
        dt_id = date_id_15()
        if pk_id:
            DB.execute("""
                UPDATE SAL_Bank_Mst
                SET bankname=?, BranchName=?, CityName=?, StateName=?, IFSCCode=?, MICRno=?,
                    address=?, contactperson1=?, contactno1=?, contactperson2=?, contactno2=?,
                    remarks=?, fk_updUserID=?, fk_updDateID=?
                WHERE pk_bankid=?
            """, [name, branch, city, state, ifsc, micr, addr, cp1, cn1, cp2, cn2, remarks, uid, dt_id, pk_id])
            return True, 'Bank updated successfully.'
        new_id = next_prefixed_id('SAL_Bank_Mst', 'pk_bankid', 'BK-')
        DB.execute("""
            INSERT INTO SAL_Bank_Mst
                (pk_bankid, bankname, BranchName, CityName, StateName, IFSCCode, MICRno, address,
                 contactperson1, contactno1, contactperson2, contactno2, remarks,
                 fk_insUserID, fk_updUserID, fk_insDateID, fk_updDateID)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """, [new_id, name, branch, city, state, ifsc, micr, addr, cp1, cn1, cp2, cn2, remarks, uid, uid, dt_id, dt_id])
        return True, 'Bank saved successfully.'

    @staticmethod
    def delete_bank(pk_id):
        pid = safe_str(pk_id, 15)
        if not pid:
            return False, 'Invalid bank ID.'
        try:
            DB.execute("DELETE FROM SAL_Bank_Mst WHERE pk_bankid = ?", [pid])
            return True, 'Bank deleted successfully.'
        except Exception:
            return False, 'Cannot delete bank because it is referenced by existing records.'

    # Salary Head Master (SAL_Head_Mst)
    @staticmethod
    def get_fixed_heads():
        return DB.fetch_all("""
            SELECT pk_headfixedid AS id, ISNULL(shortdesc, description) AS name
            FROM SAL_HeadFixed_Mst
            ORDER BY ISNULL(shortdesc, description)
        """)

    @staticmethod
    def get_parent_heads():
        return DB.fetch_all("""
            SELECT pk_headid AS id, ISNULL(shortdesc, description) AS name
            FROM SAL_Head_Mst
            ORDER BY ISNULL(shortdesc, description)
        """)

    @staticmethod
    def get_salary_heads_all():
        return DB.fetch_all("""
            SELECT H.pk_headid AS id, H.description, H.shortdesc, H.headtype,
                   LTRIM(RTRIM(ISNULL(H.deductiontype, ''))) AS deductiontype,
                   H.isbasic, H.mapping,
                   ISNULL(H.amount, 0) AS amount, H.fk_formulaid, ISNULL(F.formula_desc, '') AS formula_name,
                   H.displayorder, H.orderlevel, H.taxable, H.rounding, H.effecttype, H.active,
                   ISNULL(H.calcinterest, 'N') AS calcinterest, ISNULL(H.interestper, 0) AS interestper
            FROM SAL_Head_Mst H
            LEFT JOIN SAL_Formula_Mst F ON H.fk_formulaid = F.pk_formulaid
            ORDER BY H.headtype DESC, H.orderlevel, H.displayorder, H.description
        """)

    @staticmethod
    def get_salary_head_detail(pk_id):
        pid = safe_int(pk_id, 0)
        if not pid:
            return None
        row = DB.fetch_one("""
            SELECT pk_headid AS id, ISNULL(description,'') AS description, ISNULL(shortdesc,'') AS shortdesc,
                   ISNULL(importdesc,'') AS importdesc, LTRIM(RTRIM(ISNULL(headtype,''))) AS headtype,
                   LTRIM(RTRIM(ISNULL(deductiontype,''))) AS deductiontype,
                   ISNULL(CAST(fk_headfixedid AS VARCHAR(20)), '') AS fk_headfixedid,
                   LTRIM(RTRIM(ISNULL(isbasic,'N'))) AS isbasic,
                   LTRIM(RTRIM(ISNULL(mapping,'N'))) AS mapping,
                   amount, ISNULL(fk_formulaid,'') AS fk_formulaid,
                   ISNULL(displayorder, 0) AS displayorder, ISNULL(orderlevel, 0) AS orderlevel,
                   LTRIM(RTRIM(ISNULL(taxable,''))) AS taxable, non_taxable_limit,
                   LTRIM(RTRIM(ISNULL(chapVItype,''))) AS chapVItype,
                   LTRIM(RTRIM(ISNULL(undersection,''))) AS undersection,
                   LTRIM(RTRIM(ISNULL(calcinterest,'N'))) AS calcinterest, interestper,
                   ISNULL(CAST(fk_headid AS VARCHAR(20)), '') AS parent_head_id,
                   LTRIM(RTRIM(ISNULL(rounding,'0'))) AS rounding,
                   LTRIM(RTRIM(ISNULL(effecttype,'M'))) AS effecttype,
                   CAST(ISNULL(gross_Part, 0) AS INT) AS gross_Part,
                   CAST(ISNULL(prsence_dep, 0) AS INT) AS prsence_dep,
                   CAST(ISNULL(halfonsuspended, 0) AS INT) AS halfonsuspended,
                   CAST(ISNULL(calculateOnInc, 0) AS INT) AS calculateOnInc,
                   LTRIM(RTRIM(ISNULL(SalRegShow_Flag,'Y'))) AS SalRegShow_Flag,
                   LTRIM(RTRIM(ISNULL(SalSlipShow_Flag,'Y'))) AS SalSlipShow_Flag,
                   LTRIM(RTRIM(ISNULL(ArrearShow_Flag,'N'))) AS ArrearShow_Flag,
                   CAST(ISNULL(useinpensiongratuitycalc, 0) AS INT) AS useinpensiongratuitycalc,
                   CAST(ISNULL(blocksummation, 0) AS INT) AS blocksummation,
                   LTRIM(RTRIM(ISNULL(category,''))) AS category,
                   LTRIM(RTRIM(ISNULL(active,'Y'))) AS active,
                   ISNULL(remraks,'') AS remarks,
                   CAST(ISNULL(isnominee, 0) AS INT) AS isnominee,
                   LTRIM(RTRIM(ISNULL(recoverytype,''))) AS recoverytype,
                   CAST(ISNULL(isshowearning, 0) AS INT) AS isshowearning
            FROM SAL_Head_Mst WHERE pk_headid = ?
        """, [pid])
        if not row:
            return None
        row['amount'] = HrmsPayrollModel._format_pm_amount(row.get('amount'))
        row['non_taxable_limit'] = HrmsPayrollModel._format_pm_amount(row.get('non_taxable_limit'))
        row['interestper'] = HrmsPayrollModel._format_pm_amount(row.get('interestper'))
        return row

    @staticmethod
    def save_salary_head(data, user_id):
        pk_id = safe_int(data.get('pk_id'), 0)
        desc = safe_str(data.get('description'), 100)
        short = safe_str(data.get('shortdesc'), 25)
        imp_desc = safe_str(data.get('importdesc'), 25)
        htype = safe_str(data.get('headtype'), 1).upper()
        dedtype = safe_str(data.get('deductiontype'), 1).upper() if htype == 'D' else ''
        fixed_id = safe_int(data.get('fk_headfixedid'), 0) or None
        parent_id = safe_int(data.get('parent_head_id'), 0) or None
        isbasic = 'Y' if data.get('isbasic') in ('Y', '1', 'on', True) else 'N'
        mapping = 'Y' if data.get('mapping') in ('Y', '1', 'on', True) else 'N'
        fid = safe_str(data.get('fk_formulaid'), 15) or None
        amt = 0.0 if fid else safe_float(data.get('amount'), 0.0, 0.0)
        dord_s = safe_str(data.get('displayorder'), 4)
        oord_s = safe_str(data.get('orderlevel'), 4)
        taxable = safe_str(data.get('taxable'), 1).upper()
        non_tax_lim = safe_float(data.get('non_taxable_limit'), 0.0, 0.0) if taxable == 'P' else 0.0
        chap6 = safe_str(data.get('chapVItype'), 5) or ''
        undersec = safe_str(data.get('undersection'), 1) or ''
        calcint = 'Y' if data.get('calcinterest') in ('Y', '1', 'on', True) else 'N'
        intper = safe_float(data.get('interestper'), 0.0, 0.0, 100.0) if calcint == 'Y' else 0.0
        rounding = safe_str(data.get('rounding'), 1)
        eff = 'O' if safe_str(data.get('effecttype'), 1).upper() == 'O' else 'M'
        gross_part = 1 if data.get('gross_Part') in ('1', 'Y', 'on', True) else 0
        prsence_dep = 1 if data.get('prsence_dep') in ('1', 'Y', 'on', True) else 0
        half_susp = 1 if data.get('halfonsuspended') in ('1', 'Y', 'on', True) else 0
        calc_inc = 1 if data.get('calculateOnInc') in ('1', 'Y', 'on', True) else 0
        reg_show = 'Y' if data.get('SalRegShow_Flag') in ('Y', '1', 'on', True) else 'N'
        slip_show = 'Y' if data.get('SalSlipShow_Flag') in ('Y', '1', 'on', True) else 'N'
        arr_show = 'Y' if data.get('ArrearShow_Flag') in ('Y', '1', 'on', True) else 'N'
        pen_use = 1 if data.get('useinpensiongratuitycalc') in ('1', 'Y', 'on', True) else 0
        blk_sum = 1 if data.get('blocksummation') in ('1', 'Y', 'on', True) else 0
        cat = safe_str(data.get('category'), 1).upper() or ''
        active = 'Y' if data.get('active') in ('Y', '1', 'on', True) else 'N'
        remarks = safe_str(data.get('remarks'), 255)
        isnominee = 1 if data.get('isnominee') in ('1', 'Y', 'on', True) else 0
        rectype = safe_str(data.get('recoverytype'), 1).upper() if htype == 'D' else ''
        isshowearn = 1 if data.get('isshowearning') in ('1', 'Y', 'on', True) else 0

        if not desc:
            return False, 'Description is required.'
        if not short:
            return False, 'Short Description is required.'
        if htype not in ('E', 'D'):
            return False, 'Head Type is required.'
        if not dord_s.isdigit():
            return False, 'Display Level is required and must be numeric.'
        if not oord_s.isdigit():
            return False, 'Order Level is required and must be numeric.'
        if taxable not in ('T', 'P', 'N'):
            return False, 'Taxable is required.'
        if rounding not in ('0', '1', '2', '3'):
            return False, 'Rounding is required.'
        if not imp_desc:
            return False, 'Import Desc. is required.'
        dord = int(dord_s)
        oord = int(oord_s)

        dup = DB.fetch_one(
            "SELECT pk_headid FROM SAL_Head_Mst WHERE LOWER(LTRIM(RTRIM(description))) = LOWER(?) AND pk_headid <> ?",
            [desc, pk_id or 0]
        )
        if dup:
            return False, f"Salary Head '{desc}' already exists."

        uid = safe_str(user_id or 'admin', 15)
        dt_id = date_id_15()
        if pk_id:
            DB.execute("""
                UPDATE SAL_Head_Mst
                SET description=?, shortdesc=?, importdesc=?, headtype=?, deductiontype=?, fk_headfixedid=?,
                    isbasic=?, mapping=?, amount=?, fk_formulaid=?, displayorder=?, orderlevel=?,
                    taxable=?, non_taxable_limit=?, chapVItype=?, undersection=?, calcinterest=?, interestper=?,
                    fk_headid=?, rounding=?, effecttype=?, gross_Part=?, prsence_dep=?, halfonsuspended=?,
                    calculateOnInc=?, SalRegShow_Flag=?, SalSlipShow_Flag=?, ArrearShow_Flag=?,
                    useinpensiongratuitycalc=?, blocksummation=?, category=?, active=?, remraks=?,
                    isnominee=?, recoverytype=?, isshowearning=?, description_report=?,
                    fk_updUserID=?, fk_updDateID=?
                WHERE pk_headid=?
            """, [
                desc, short, imp_desc, htype, dedtype or ' ', fixed_id,
                isbasic, mapping, amt, fid, dord, oord,
                taxable, non_tax_lim, chap6 or ' ', undersec or ' ', calcint, intper,
                parent_id, rounding, eff, gross_part, prsence_dep, half_susp,
                calc_inc, reg_show, slip_show, arr_show,
                pen_use, blk_sum, cat or ' ', active, remarks,
                isnominee, rectype or ' ', isshowearn, desc,
                uid, dt_id, pk_id
            ])
            return True, 'Salary Head updated successfully.'
        DB.execute("""
            INSERT INTO SAL_Head_Mst
                (description, shortdesc, importdesc, headtype, deductiontype, fk_headfixedid,
                 isbasic, mapping, amount, fk_formulaid, displayorder, orderlevel,
                 taxable, non_taxable_limit, chapVItype, undersection, calcinterest, interestper,
                 fk_headid, rounding, effecttype, gross_Part, prsence_dep, halfonsuspended,
                 calculateOnInc, SalRegShow_Flag, SalSlipShow_Flag, ArrearShow_Flag,
                 useinpensiongratuitycalc, blocksummation, category, active, remraks,
                 isnominee, recoverytype, isshowearning, description_report,
                 fk_insUserID, fk_updUserID, fk_insDateID, fk_updDateID)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """, [
            desc, short, imp_desc, htype, dedtype or ' ', fixed_id,
            isbasic, mapping, amt, fid, dord, oord,
            taxable, non_tax_lim, chap6 or ' ', undersec or ' ', calcint, intper,
            parent_id, rounding, eff, gross_part, prsence_dep, half_susp,
            calc_inc, reg_show, slip_show, arr_show,
            pen_use, blk_sum, cat or ' ', active, remarks,
            isnominee, rectype or ' ', isshowearn, desc,
            uid, uid, dt_id, dt_id
        ])
        return True, 'Salary Head saved successfully.'

    @staticmethod
    def delete_salary_head(pk_id):
        pid = safe_int(pk_id, 0)
        if not pid:
            return False, 'Invalid salary head ID.'
        try:
            DB.execute("DELETE FROM SAL_Head_Mst WHERE pk_headid = ?", [pid])
            return True, 'Salary Head deleted successfully.'
        except Exception:
            return False, 'Cannot delete salary head because it is referenced by existing records.'

    # Head Slab Master (SAL_HeadSlab_Mst + SAL_HeadSlab_Details)
    @staticmethod
    def get_mapped_slab_heads():
        return DB.fetch_all("""
            SELECT pk_headid AS id, ISNULL(shortdesc, description) AS name
            FROM SAL_Head_Mst
            WHERE mapping = 'Y' AND ISNULL(active, 'Y') = 'Y'
            ORDER BY ISNULL(shortdesc, description)
        """)

    @staticmethod
    def get_salary_types():
        return DB.fetch_all("""
            SELECT pk_saltypeid AS id, saltype AS name
            FROM SAL_SalaryType_Mst
            WHERE ISNULL(active, 1) = 1
            ORDER BY ISNULL(orderby, pk_saltypeid)
        """)

    @staticmethod
    def get_city_categories():
        return DB.fetch_all("SELECT pk_ccid AS id, citycategory AS name FROM SAL_CityCategory_Mst ORDER BY citycategory")

    @staticmethod
    def get_cities_by_category(cc_id=''):
        cid = safe_str(cc_id, 25)
        if cid:
            return DB.fetch_all(
                "SELECT pk_cityid AS id, cityname AS name FROM SAL_City_Mst WHERE fk_ccid = ? ORDER BY cityname",
                [cid]
            )
        return DB.fetch_all("SELECT pk_cityid AS id, cityname AS name FROM SAL_City_Mst ORDER BY cityname")

    @staticmethod
    def get_classes():
        return DB.fetch_all("SELECT pk_classid AS id, classname AS name FROM SAL_Class_Mst ORDER BY classname")

    @staticmethod
    def get_head_slabs(head_id=0):
        hid = safe_int(head_id, 0)
        if not hid:
            return []
        rows = DB.fetch_all("""
            SELECT D.pk_trnid AS id, D.fk_slabid AS head_id, ISNULL(H.shortdesc, H.description) AS head_name,
                   D.basedon,
                   ISNULL(DDO.Description, '') AS ddo_name,
                   ISNULL(ST.saltype, '') AS sal_type,
                   ISNULL(CC.citycategory, '') AS city_cat,
                   ISNULL(C.cityname, '') AS city_name,
                   ISNULL(CL.classname, '') AS class_name,
                   ISNULL(N.nature, '') AS nature_name,
                   D.type, D.type1,
                   D.fromBasicGP, D.toBasicGP, D.fromamt, D.toamt, D.fromamt1, D.toamt1,
                   D.amount, D.minAmt, D.maxAmt,
                   ISNULL(F.formula_desc, '') AS formula_name,
                   ISNULL(F1.formula_desc, '') AS formula1_name
            FROM SAL_HeadSlab_Details D
            LEFT JOIN SAL_Head_Mst H ON D.fk_slabid = H.pk_headid
            LEFT JOIN DDO_Mst DDO ON D.fk_ddoid = DDO.pk_ddoid
            LEFT JOIN SAL_SalaryType_Mst ST ON D.fk_saltypeid = ST.pk_saltypeid
            LEFT JOIN SAL_CityCategory_Mst CC ON D.fk_ccid = CC.pk_ccid
            LEFT JOIN SAL_City_Mst C ON D.fk_cityid = C.pk_cityid
            LEFT JOIN SAL_Class_Mst CL ON D.fk_classid = CL.pk_classid
            LEFT JOIN SAL_Nature_Mst N ON D.fk_natureid = N.pk_natureid
            LEFT JOIN SAL_Formula_Mst F ON D.fk_formulaid = F.pk_formulaid
            LEFT JOIN SAL_Formula_Mst F1 ON D.fk_formulaid1 = F1.pk_formulaid
            WHERE D.fk_slabid = ?
            ORDER BY D.pk_trnid
        """, [hid])
        for r in rows:
            t = safe_int(r.get('type'), 0)
            r['type_label'] = 'Formula' if t == 1 else 'Amount'
            r['from_gp'] = f"{float(r.get('fromamt') or 0):.2f}"
            r['to_gp'] = f"{float(r.get('toamt') or 0):.2f}"
            r['amount_disp'] = f"{float(r.get('amount') or 0):.2f}"
            r['formula_disp'] = r['formula_name'] if t == 1 else (r['formula1_name'] if safe_int(r.get('type1'), 0) == 1 else '')
        return rows

    @staticmethod
    def get_head_slab_detail(pk_id):
        pid = safe_str(pk_id, 25)
        if not pid:
            return None
        row = DB.fetch_one("""
            SELECT pk_trnid AS id, fk_slabid AS head_id, basedon,
                   ISNULL(CAST(fk_saltypeid AS VARCHAR(10)), '0') AS saltype_id,
                   ISNULL(fk_ccid, '') AS cc_id,
                   ISNULL(fk_cityid, '') AS city_id,
                   ISNULL(fk_classid, '') AS class_id,
                   ISNULL(fk_ddoid, '') AS ddo_id,
                   ISNULL(fk_natureid, '') AS nature_id,
                   ISNULL(type, 0) AS type,
                   ISNULL(fk_formulaid, '') AS formula_id,
                   fromBasicGP, toBasicGP, fromamt, toamt, fromamt1, toamt1,
                   ISNULL(type1, 0) AS type1,
                   amount, ISNULL(fk_formulaid1, '') AS formula_id1,
                   minAmt, maxAmt
            FROM SAL_HeadSlab_Details
            WHERE pk_trnid = ?
        """, [pid])
        if not row:
            return None
        for col in ('fromBasicGP', 'toBasicGP', 'fromamt', 'toamt', 'fromamt1', 'toamt1', 'amount', 'minAmt', 'maxAmt'):
            row[col] = HrmsPayrollModel._format_pm_amount(row.get(col))
        return {
            'record': row,
            'cities': HrmsPayrollModel.get_cities_by_category(row['cc_id']) if row['cc_id'] else HrmsPayrollModel.get_cities_by_category(''),
        }

    @staticmethod
    def save_head_slab(data, user_id):
        pk_id = safe_str(data.get('pk_id'), 15)
        head_id = safe_int(data.get('head_id'), 0)
        basedon_s = safe_str(data.get('basedon'), 5)
        if not head_id:
            return False, 'Head Name is required.'
        if basedon_s == '' or not basedon_s.isdigit():
            return False, 'Based On is required.'
        basedon = int(basedon_s)

        ddo_id = safe_str(data.get('ddo_id'), 15) or None
        saltype_id = safe_int(data.get('saltype_id'), 0) or None
        cc_id = safe_str(data.get('cc_id'), 15) or None
        city_id = safe_str(data.get('city_id'), 15) or None
        class_id = safe_str(data.get('class_id'), 15) or None
        nature_id = safe_str(data.get('nature_id'), 15) or None

        typ = 1 if str(data.get('slab_type', '0')).strip() == '1' else 0
        formula_id = safe_str(data.get('formula_id'), 15) or None if typ == 1 else None
        if typ == 1 and not formula_id:
            return False, 'Formula is required when Type is Formula.'

        from_bg = safe_float(data.get('from_basic_gp'), 0.0, 0.0) if typ == 0 else 0.0
        to_bg = safe_float(data.get('to_basic_gp'), 0.0, 0.0) if typ == 0 else 0.0
        from_gp = safe_float(data.get('fromamt'), 0.0, 0.0) if typ == 0 else 0.0
        to_gp = safe_float(data.get('toamt'), 0.0, 0.0) if typ == 0 else 0.0
        from_basic = safe_float(data.get('fromamt1'), 0.0, 0.0) if typ == 0 else 0.0
        to_basic = safe_float(data.get('toamt1'), 0.0, 0.0) if typ == 0 else 0.0

        typ1 = (1 if str(data.get('slab_type1', '0')).strip() == '1' else 0) if typ == 0 else 0
        formula_id1 = safe_str(data.get('formula_id1'), 15) or None if (typ == 0 and typ1 == 1) else None
        if typ == 0 and typ1 == 1 and not formula_id1:
            return False, 'Formula is required when secondary Type is Formula.'
        amt = safe_float(data.get('amount'), 0.0, 0.0) if (typ == 0 and typ1 == 0) else 0.0
        min_amt = safe_float(data.get('min_amt'), 0.0, 0.0)
        max_amt = safe_float(data.get('max_amt'), 0.0, 0.0)

        uid = safe_str(user_id or 'admin', 15)
        dt_id = date_id_15()
        if not DB.fetch_scalar("SELECT COUNT(*) FROM SAL_HeadSlab_Mst WHERE pk_slabid = ?", [head_id]):
            DB.execute("""
                INSERT INTO SAL_HeadSlab_Mst (pk_slabid, fk_insUserID, fk_updUserID, fk_insDateID, fk_updDateID)
                VALUES (?, ?, ?, ?, ?)
            """, [head_id, uid, uid, dt_id, dt_id])

        if pk_id:
            DB.execute("""
                UPDATE SAL_HeadSlab_Details
                SET fk_slabid=?, basedon=?, fk_saltypeid=?, fk_ccid=?, fk_cityid=?, fk_classid=?,
                    fk_natureid=?, fk_ddoid=?, type=?, fk_formulaid=?, fromBasicGP=?, toBasicGP=?,
                    fromamt=?, toamt=?, fromamt1=?, toamt1=?, type1=?, amount=?, fk_formulaid1=?,
                    minAmt=?, maxAmt=?, fk_updUserID=?, fk_updDateID=?
                WHERE pk_trnid=?
            """, [
                head_id, basedon, saltype_id, cc_id, city_id, class_id,
                nature_id, ddo_id, typ, formula_id, from_bg, to_bg,
                from_gp, to_gp, from_basic, to_basic, typ1, amt, formula_id1,
                min_amt, max_amt, uid, dt_id, pk_id
            ])
            return True, 'Head Slab updated successfully.'

        new_id = next_prefixed_id('SAL_HeadSlab_Details', 'pk_trnid', 'HS-')
        DB.execute("""
            INSERT INTO SAL_HeadSlab_Details
                (pk_trnid, fk_slabid, basedon, fk_saltypeid, fk_ccid, fk_cityid, fk_classid, fk_natureid, fk_ddoid,
                 type, fk_formulaid, fromBasicGP, toBasicGP, fromamt, toamt, fromamt1, toamt1,
                 type1, amount, fk_formulaid1, minAmt, maxAmt, fk_updUserID, fk_updDateID)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """, [
            new_id, head_id, basedon, saltype_id, cc_id, city_id, class_id, nature_id, ddo_id,
            typ, formula_id, from_bg, to_bg, from_gp, to_gp, from_basic, to_basic,
            typ1, amt, formula_id1, min_amt, max_amt, uid, dt_id
        ])
        return True, 'Head Slab saved successfully.'

    @staticmethod
    def delete_head_slab(pk_id):
        pid = safe_str(pk_id, 15)
        if not pid:
            return False, 'Invalid head slab ID.'
        try:
            DB.execute("DELETE FROM SAL_HeadSlab_Details WHERE pk_trnid = ?", [pid])
            return True, 'Head Slab deleted successfully.'
        except Exception:
            return False, 'Cannot delete head slab because it is referenced by existing records.'

    # Grade Master (SAL_Grade_Mst + Sal_Grade_Dtl)
    @staticmethod
    def get_grades_paginated(page=1, per_page=10):
        offset = max(0, (page - 1) * per_page)
        total = DB.fetch_scalar("SELECT COUNT(*) FROM SAL_Grade_Mst") or 0
        rows = DB.fetch_all(f"""
            SELECT pk_gradeid AS id, ISNULL(gradename,'') AS gradename, ISNULL(gradedetails,'') AS gradedetails,
                   ISNULL(gradepay, 0) AS gradepay, LTRIM(RTRIM(ISNULL(inctype, 'P'))) AS inctype,
                   ISNULL(gradecode,'') AS gradecode, ISNULL(remarks,'') AS remarks
            FROM SAL_Grade_Mst
            ORDER BY gradedetails, gradepay, pk_gradeid
            OFFSET {offset} ROWS FETCH NEXT {per_page} ROWS ONLY
        """)
        for r in rows:
            r['inctype_label'] = 'Percent' if r['inctype'].upper() == 'P' else 'Fix Amount'
        return rows, int(total)

    @staticmethod
    def get_grades_all():
        rows = DB.fetch_all("""
            SELECT pk_gradeid AS id, ISNULL(gradename,'') AS gradename, ISNULL(gradedetails,'') AS gradedetails,
                   ISNULL(gradepay, 0) AS gradepay, LTRIM(RTRIM(ISNULL(inctype, 'P'))) AS inctype,
                   ISNULL(gradecode,'') AS gradecode, ISNULL(remarks,'') AS remarks
            FROM SAL_Grade_Mst
            ORDER BY gradedetails, gradepay, pk_gradeid
        """)
        for r in rows:
            r['inctype_label'] = 'Percent' if r['inctype'].upper() == 'P' else 'Fix Amount'
        return rows

    @staticmethod
    def get_grade_detail(pk_id):
        pid = safe_str(pk_id, 15)
        if not pid:
            return None
        rec = DB.fetch_one("""
            SELECT pk_gradeid AS id, ISNULL(gradename,'') AS gradename, ISNULL(gradedetails,'') AS gradedetails,
                   ISNULL(gradepay, 0) AS gradepay, LTRIM(RTRIM(ISNULL(inctype, 'P'))) AS inctype,
                   ISNULL(gradecode,'') AS gradecode, ISNULL(remarks,'') AS remarks
            FROM SAL_Grade_Mst WHERE pk_gradeid = ?
        """, [pid])
        if not rec:
            return None
        dtls = DB.fetch_all("""
            SELECT pk_gdtlid AS id, ISNULL(G1amount, 0) AS g1, ISNULL(G2amount, 0) AS g2,
                   ISNULL(G3amount, '') AS g3, ISNULL(G4amount, '') AS g4,
                   ISNULL(G5amount, '') AS g5, ISNULL(G6amount, '') AS g6,
                   ISNULL(Gorder, 1) AS gorder
            FROM Sal_Grade_Dtl
            WHERE fk_gradeid = ?
            ORDER BY Gorder, pk_gdtlid
        """, [pid])
        return {'record': rec, 'details': dtls}

    @staticmethod
    def _build_grade_details_str(dtl_rows):
        parts = []
        for r in sorted(dtl_rows, key=lambda x: safe_int(x.get('gorder'), 1)):
            g1 = safe_int(r.get('g1'), 0, 0)
            g2 = safe_int(r.get('g2'), 0, 0)
            g3 = safe_str(r.get('g3'), 20)
            g4 = safe_str(r.get('g4'), 20)
            g5 = safe_str(r.get('g5'), 20)
            g6 = safe_str(r.get('g6'), 20)
            parts.append(f"{g1}-{g2}-{g3}SP-{g4}NPA-{g5}CA-{g6}SA")
        return ' / '.join(parts)[:150]

    @staticmethod
    def save_grade(data, user_id):
        import json
        pk_id = safe_str(data.get('pk_id'), 15)
        gname = safe_str(data.get('gradename'), 50)
        gpay_s = safe_str(data.get('gradepay'), 10)
        itype = 'A' if safe_str(data.get('inctype'), 1).upper() == 'A' else 'P'
        gcode = safe_str(data.get('gradecode'), 15)
        remarks = safe_str(data.get('remarks'), 255)
        if not gname:
            return False, 'Grade Name is required.'
        if not gpay_s.isdigit():
            return False, 'Grade Pay is required and must be numeric.'
        gpay = int(gpay_s)

        dtl_rows = []
        raw_json = (data.get('grade_details_json') or '').strip()
        if raw_json:
            try:
                parsed = json.loads(raw_json)
                if isinstance(parsed, list):
                    for item in parsed:
                        if isinstance(item, dict):
                            dtl_rows.append({
                                'g1': safe_int(item.get('g1'), 0, 0),
                                'g2': safe_int(item.get('g2'), 0, 0),
                                'g3': safe_str(item.get('g3'), 20) or '0',
                                'g4': safe_str(item.get('g4'), 20),
                                'g5': safe_str(item.get('g5'), 20),
                                'g6': safe_str(item.get('g6'), 20),
                                'gorder': safe_int(item.get('gorder'), 1, 1, 999),
                            })
            except Exception:
                return False, 'Invalid Grade Amount Detail rows.'
        if not dtl_rows and safe_str(data.get('g1'), 10) != '' and safe_str(data.get('g2'), 10) != '':
            dtl_rows.append({
                'g1': safe_int(data.get('g1'), 0, 0),
                'g2': safe_int(data.get('g2'), 0, 0),
                'g3': safe_str(data.get('g3'), 20) or '0',
                'g4': safe_str(data.get('g4'), 20),
                'g5': safe_str(data.get('g5'), 20),
                'g6': safe_str(data.get('g6'), 20),
                'gorder': safe_int(data.get('gorder'), 1, 1, 999),
            })

        if not dtl_rows:
            return False, 'Please add at least one Grade Amount Detail row (click ADD).'

        gdetails = HrmsPayrollModel._build_grade_details_str(dtl_rows)
        uid = safe_str(user_id or 'admin', 15)
        dt_id = date_id_15()
        if pk_id:
            DB.execute("""
                UPDATE SAL_Grade_Mst
                SET gradename=?, gradedetails=?, gradepay=?, inctype=?, gradecode=?, remarks=?,
                    fk_updUserID=?, fk_updDateID=?
                WHERE pk_gradeid=?
            """, [gname, gdetails, gpay, itype, gcode, remarks, uid, dt_id, pk_id])
            DB.execute("DELETE FROM Sal_Grade_Dtl WHERE fk_gradeid = ?", [pk_id])
            target_id = pk_id
            msg = 'Grade updated successfully.'
        else:
            target_id = next_prefixed_id('SAL_Grade_Mst', 'pk_gradeid', 'GR-')
            DB.execute("""
                INSERT INTO SAL_Grade_Mst
                    (pk_gradeid, gradename, gradedetails, gradepay, inctype, gradecode, remarks, fullDA,
                     fk_insUserID, fk_updUserID, fk_insDateID, fk_updDateID)
                VALUES (?, ?, ?, ?, ?, ?, ?, 0, ?, ?, ?, ?)
            """, [target_id, gname, gdetails, gpay, itype, gcode, remarks, uid, uid, dt_id, dt_id])
            msg = 'Grade saved successfully.'

        for r in dtl_rows:
            DB.execute("""
                INSERT INTO Sal_Grade_Dtl (fk_gradeid, G1amount, G2amount, G3amount, G4amount, G5amount, G6amount, Gorder)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            """, [target_id, r['g1'], r['g2'], r['g3'], r['g4'], r['g5'], r['g6'], r['gorder']])
        return True, msg

    @staticmethod
    def delete_grade(pk_id):
        pid = safe_str(pk_id, 15)
        if not pid:
            return False, 'Invalid grade ID.'
        try:
            DB.execute("DELETE FROM Sal_Grade_Dtl WHERE fk_gradeid = ?", [pid])
            DB.execute("DELETE FROM SAL_Grade_Mst WHERE pk_gradeid = ?", [pid])
            return True, 'Grade deleted successfully.'
        except Exception:
            return False, 'Cannot delete grade because it is referenced by existing records.'

    # PayMatrix Master (SAL_PayMatrix_mst)
    @staticmethod
    def get_grades_formatted():
        return DB.fetch_all("""
            SELECT pk_gradeid AS id,
                   CASE WHEN ISNULL(gradedetails,'') <> ''
                        THEN gradedetails + '(' + CAST(ISNULL(gradepay, 0) AS VARCHAR(20)) + ')'
                        ELSE ISNULL(gradename,'') + '(' + CAST(ISNULL(gradepay, 0) AS VARCHAR(20)) + ')'
                   END AS name
            FROM SAL_Grade_Mst
            ORDER BY CASE WHEN ISNULL(gradedetails,'') <> ''
                          THEN gradedetails + '(' + CAST(ISNULL(gradepay, 0) AS VARCHAR(20)) + ')'
                          ELSE ISNULL(gradename,'') + '(' + CAST(ISNULL(gradepay, 0) AS VARCHAR(20)) + ')'
                     END
        """)

    @staticmethod
    def _format_pm_amount(val):
        if val is None or val == '':
            return ''
        try:
            f = float(val)
            if f == int(f):
                return str(int(f))
            return f"{f:.2f}"
        except (TypeError, ValueError):
            return ''

    @staticmethod
    def _hl_label(hl_int):
        return 'DL' if int(hl_int) == 0 else f'L{int(hl_int)}'

    @staticmethod
    def get_paymatrix(level_type='', grade_id='', hl=''):
        sql = """
            SELECT TOP 200 P.pk_id, P.LevelType, P.HL, P.VL, P.Amount,
                   ISNULL(G.gradename, '') AS gradename, P.fk_gradeid
            FROM SAL_PayMatrix_mst P
            LEFT JOIN SAL_Grade_Mst G ON P.fk_gradeid = G.pk_gradeid
            WHERE 1=1
        """
        params = []
        if level_type and level_type != '0':
            sql += " AND P.LevelType = ?"
            params.append(safe_str(level_type, 30))
        if grade_id:
            sql += " AND P.fk_gradeid = ?"
            params.append(safe_str(grade_id, 25))
        if str(hl).strip() != '':
            sql += " AND P.HL = ?"
            params.append(safe_int(hl, 0, 0, 50))
        sql += " ORDER BY P.LevelType, P.HL, P.VL"
        return DB.fetch_all(sql, params)

    @staticmethod
    def get_paymatrix_cells(level_type='', grade_id='', hl=''):
        """Return 40 vertical-level entry rows (VL 1..40) for the selected Horizontal Level,
        pre-filled with saved amounts when (LevelType, Grade, HL) match existing DB rows."""
        hl_s = str(hl).strip()
        if hl_s == '':
            return []
        try:
            hl_int = int(hl_s)
        except ValueError:
            return []
        if hl_int < 0 or hl_int > 24:
            return []
        ltype = safe_str(level_type, 20)
        gid = safe_str(grade_id, 25)
        existing = {}
        if ltype and ltype != '0' and gid:
            rows = DB.fetch_all("""
                SELECT pk_id, VL, Amount
                FROM SAL_PayMatrix_mst
                WHERE LevelType = ? AND fk_gradeid = ? AND HL = ?
                ORDER BY VL
            """, [ltype, gid, hl_int])
            for r in rows:
                vl = safe_int(r.get('VL'), 0)
                if 1 <= vl <= 40:
                    existing[vl] = {
                        'pk_id': r.get('pk_id'),
                        'amount': HrmsPayrollModel._format_pm_amount(r.get('Amount')),
                    }
        hl_lbl = HrmsPayrollModel._hl_label(hl_int)
        out = []
        for vl in range(1, 41):
            ex = existing.get(vl, {})
            out.append({
                'sno': vl,
                'hl': hl_int,
                'hl_label': hl_lbl,
                'vl': vl,
                'pk_id': ex.get('pk_id') or '',
                'amount': ex.get('amount') or '',
            })
        return out

    @staticmethod
    def get_paymatrix_pivot(level_type='', grade_id='', hl=''):
        """Return pivoted 7th CPC Pay Matrix (VL rows x (HL, Grade) columns) for the View grid."""
        ltype = safe_str(level_type, 20)
        gid = safe_str(grade_id, 25)
        hl_s = str(hl).strip()
        if not ltype or ltype == '0':
            return {'columns': [], 'rows': [], 'total_cells': 0}
        sql = """
            SELECT P.pk_id, P.LevelType, P.HL, P.VL, P.Amount, P.fk_gradeid,
                   CASE WHEN ISNULL(G.gradedetails,'') <> ''
                        THEN G.gradedetails + '(' + CAST(ISNULL(G.gradepay, 0) AS VARCHAR(20)) + ')'
                        ELSE ISNULL(G.gradename,'') + '(' + CAST(ISNULL(G.gradepay, 0) AS VARCHAR(20)) + ')'
                   END AS grade_name
            FROM SAL_PayMatrix_mst P
            LEFT JOIN SAL_Grade_Mst G ON P.fk_gradeid = G.pk_gradeid
            WHERE P.LevelType = ?
        """
        params = [ltype]
        if gid:
            sql += " AND P.fk_gradeid = ?"
            params.append(gid)
        if hl_s != '':
            try:
                hl_int = int(hl_s)
                if 0 <= hl_int <= 24:
                    sql += " AND P.HL = ?"
                    params.append(hl_int)
            except ValueError:
                pass
        sql += " ORDER BY P.HL, grade_name, P.VL"
        raw = DB.fetch_all(sql, params)
        if not raw:
            return {'columns': [], 'rows': [], 'total_cells': 0}

        col_keys = []
        col_meta = {}
        cell_map = {}
        max_vl = 0
        for r in raw:
            h = safe_int(r.get('HL'), 0)
            g = safe_str(r.get('fk_gradeid'), 25)
            v = safe_int(r.get('VL'), 0)
            key = (h, g)
            if key not in col_meta:
                col_keys.append(key)
                col_meta[key] = {
                    'hl': h,
                    'hl_label': HrmsPayrollModel._hl_label(h),
                    'grade_id': g,
                    'grade_name': safe_str(r.get('grade_name'), 120),
                }
            if v > max_vl:
                max_vl = v
            cell_map[(v, key)] = HrmsPayrollModel._format_pm_amount(r.get('Amount'))

        columns = [col_meta[k] for k in col_keys]
        pivot_rows = []
        for v in range(1, max_vl + 1):
            vals = [cell_map.get((v, k), '') for k in col_keys]
            if any(vals):
                pivot_rows.append({'vl': v, 'cells': vals})
        return {'columns': columns, 'rows': pivot_rows, 'total_cells': len(raw)}

    @staticmethod
    def save_paymatrix_bulk(data, user_id):
        """Save all 40 vertical-level Amount inputs for (LevelType, Existing Pay Band(Grade), Horizontal Level)."""
        ltype = safe_str(data.get('level_type'), 20).upper()
        gid = safe_str(data.get('grade_id'), 25)
        hl_s = str(data.get('hl', '')).strip()
        if ltype not in ('ACP', 'FCP', 'ACADEMIC'):
            return False, 'Please select Level Type.'
        if not gid:
            return False, 'Please select Existing Pay Band(Grade).'
        if hl_s == '':
            return False, 'Please select Horizontal Level.'
        try:
            hl_int = int(hl_s)
        except ValueError:
            return False, 'Invalid Horizontal Level.'
        if hl_int < 0 or hl_int > 24:
            return False, 'Invalid Horizontal Level.'

        entries = {}
        for vl in range(1, 41):
            raw_v = str(data.get(f'amount_{vl}', '')).strip()
            if raw_v == '':
                continue
            try:
                amt = float(raw_v)
            except ValueError:
                return False, f'Invalid Amount at Vertical Level {vl}.'
            if amt < 0 or amt > 99999999:
                return False, f'Amount out of range at Vertical Level {vl}.'
            entries[vl] = round(amt, 2)

        if not entries:
            return False, 'Please enter at least one Amount in the Pay Matrix grid.'

        uid = safe_str(user_id or 'admin', 15)
        dt_id = date_id_15()
        existing_rows = DB.fetch_all("""
            SELECT pk_id, VL FROM SAL_PayMatrix_mst
            WHERE LevelType = ? AND fk_gradeid = ? AND HL = ?
        """, [ltype, gid, hl_int])
        existing_by_vl = {safe_int(r['VL'], 0): r['pk_id'] for r in existing_rows}

        updated_cnt = 0
        inserted_cnt = 0
        deleted_cnt = 0
        for vl in range(1, 41):
            if vl in entries:
                if vl in existing_by_vl:
                    DB.execute("""
                        UPDATE SAL_PayMatrix_mst
                        SET Amount = ?, fk_updUserID = ?, fk_updDateID = ?
                        WHERE pk_id = ?
                    """, [entries[vl], uid, dt_id, existing_by_vl[vl]])
                    updated_cnt += 1
                else:
                    DB.execute("""
                        INSERT INTO SAL_PayMatrix_mst
                            (HL, VL, Amount, fk_gradeid, LevelType, fk_insUserID, fk_updUserID, fk_insDateID, fk_updDateID)
                        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """, [hl_int, vl, entries[vl], gid, ltype, uid, uid, dt_id, dt_id])
                    inserted_cnt += 1
            elif vl in existing_by_vl:
                DB.execute("DELETE FROM SAL_PayMatrix_mst WHERE pk_id = ?", [existing_by_vl[vl]])
                deleted_cnt += 1

        hl_lbl = HrmsPayrollModel._hl_label(hl_int)
        return True, f'Pay Matrix saved for {ltype} / {hl_lbl} ({inserted_cnt} added, {updated_cnt} updated, {deleted_cnt} cleared).'

    @staticmethod
    def save_paymatrix_cell(data, user_id):
        pk_id = safe_int(data.get('pk_id'), 0)
        ltype = safe_str(data.get('level_type') or 'FCP', 20)
        hl = safe_int(data.get('hl'), 0, 0, 50)
        vl = safe_int(data.get('vl'), 1, 1, 50)
        amt = safe_float(data.get('amount'), 0.0, 0.0)
        gid = safe_str(data.get('grade_id'), 25) or None
        uid = safe_str(user_id or 'admin', 15)
        dt_id = date_id_15()
        if pk_id:
            DB.execute("UPDATE SAL_PayMatrix_mst SET Amount=?, fk_updUserID=?, fk_updDateID=? WHERE pk_id=?", [amt, uid, dt_id, pk_id])
            return True, 'Pay Matrix cell updated.'
        DB.execute("""
            INSERT INTO SAL_PayMatrix_mst (HL, VL, Amount, fk_gradeid, LevelType, fk_insUserID, fk_updUserID, fk_insDateID, fk_updDateID)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
        """, [hl, vl, amt, gid, ltype, uid, uid, dt_id, dt_id])
        return True, 'Pay Matrix cell added.'

    # DDO Department Mapping (Sal_DDO_Dept_Map_Mst / Dtl)
    @staticmethod
    def get_ddo_dept_mappings():
        return DB.fetch_all("""
            SELECT M.pk_ddmid AS id, M.fk_ddoid, ISNULL(D.Description, M.fk_ddoid) AS ddo_name,
                   (SELECT COUNT(*) FROM Sal_DDO_Dept_Map_Dtl DT WHERE DT.fk_ddmid = M.pk_ddmid) AS dept_count,
                   ISNULL(STUFF((
                       SELECT ', ' + DP.description
                       FROM Sal_DDO_Dept_Map_Dtl DT
                       INNER JOIN Department_Mst DP ON DT.fk_deptid = DP.pk_deptid
                       WHERE DT.fk_ddmid = M.pk_ddmid
                       FOR XML PATH(''), TYPE).value('.', 'NVARCHAR(MAX)'), 1, 2, ''), '') AS dept_names,
                   ISNULL(STUFF((
                       SELECT ',' + DT.fk_deptid
                       FROM Sal_DDO_Dept_Map_Dtl DT
                       WHERE DT.fk_ddmid = M.pk_ddmid
                       FOR XML PATH(''), TYPE).value('.', 'NVARCHAR(MAX)'), 1, 1, ''), '') AS dept_ids_csv
            FROM Sal_DDO_Dept_Map_Mst M
            LEFT JOIN DDO_Mst D ON M.fk_ddoid = D.pk_ddoid
            ORDER BY M.pk_ddmid ASC
        """)

    @staticmethod
    def get_mapped_dept_ids_for_ddo(ddo_id):
        did = safe_str(ddo_id, 25)
        if not did:
            return []
        rows = DB.fetch_all("""
            SELECT DT.fk_deptid
            FROM Sal_DDO_Dept_Map_Mst M
            INNER JOIN Sal_DDO_Dept_Map_Dtl DT ON M.pk_ddmid = DT.fk_ddmid
            WHERE M.fk_ddoid = ?
        """, [did])
        return [r['fk_deptid'] for r in rows]

    @staticmethod
    def save_ddo_dept_mapping(ddo_id, dept_ids):
        did = safe_str(ddo_id, 25)
        if not did or not dept_ids:
            return False, 'Select DDO and at least one Department.'
        existing = DB.fetch_one("SELECT pk_ddmid FROM Sal_DDO_Dept_Map_Mst WHERE fk_ddoid = ?", [did])
        if existing:
            mid = existing['pk_ddmid']
            DB.execute("DELETE FROM Sal_DDO_Dept_Map_Dtl WHERE fk_ddmid = ?", [mid])
        else:
            DB.execute("INSERT INTO Sal_DDO_Dept_Map_Mst (fk_ddoid) VALUES (?)", [did])
            mid = DB.fetch_scalar("SELECT MAX(pk_ddmid) FROM Sal_DDO_Dept_Map_Mst WHERE fk_ddoid = ?", [did])
        for dp in dept_ids:
            dp_s = safe_str(dp, 25)
            if dp_s:
                DB.execute("INSERT INTO Sal_DDO_Dept_Map_Dtl (fk_ddmid, fk_deptid) VALUES (?, ?)", [mid, dp_s])
        return True, 'DDO Department Mapping saved successfully.'

    @staticmethod
    def delete_ddo_dept_mapping(mid):
        m = safe_int(mid, 0)
        DB.execute("DELETE FROM Sal_DDO_Dept_Map_Dtl WHERE fk_ddmid = ?", [m])
        DB.execute("DELETE FROM Sal_DDO_Dept_Map_Mst WHERE pk_ddmid = ?", [m])
        return True

    # Designation Fund Type Mapping (SAL_DesignationFundType_Map)
    @staticmethod
    def get_sections_by_dept(dept_id=''):
        dpid = safe_str(dept_id, 25)
        if dpid:
            return DB.fetch_all(
                "SELECT pk_sectionid AS id, description AS name FROM SAL_Section_Mst WHERE fk_deptid = ? ORDER BY description",
                [dpid]
            )
        return DB.fetch_all("SELECT pk_sectionid AS id, description AS name FROM SAL_Section_Mst ORDER BY description")

    @staticmethod
    def get_specializations():
        return DB.fetch_all("SELECT Pk_BranchId AS id, Branchname AS name FROM SMS_BranchMst WHERE ISNULL(Branchname,'') <> '' ORDER BY Branchname")

    @staticmethod
    def get_desig_fund_mappings_paginated(page=1, per_page=10, controlling_id='', ddo_id='', dept_id='', section_id=''):
        offset = max(0, (page - 1) * per_page)
        where, params = "WHERE 1=1", []
        if controlling_id:
            where += " AND M.fk_ControllId = ?"
            params.append(safe_str(controlling_id, 25))
        if ddo_id:
            where += " AND M.fk_ddoid = ?"
            params.append(safe_str(ddo_id, 25))
        if dept_id:
            where += " AND M.fk_deptid = ?"
            params.append(safe_str(dept_id, 25))
        if section_id:
            where += " AND M.fk_sectionid = ?"
            params.append(safe_str(section_id, 25))
        total = DB.fetch_scalar(f"SELECT COUNT(*) FROM SAL_DesignationFundType_Map M {where}", params) or 0
        rows = DB.fetch_all(f"""
            SELECT M.pk_mapid AS id, ISNULL(CO.description,'') AS controlling, ISNULL(DDO.Description,'') AS ddo,
                   ISNULL(DP.description,'') AS dept, ISNULL(SC.description,'') AS section_name,
                   ISNULL(DS.designation,'') AS designation, ISNULL(BR.Branchname,'') AS specialization,
                   CASE WHEN ISNULL(G.gradedetails,'') <> ''
                        THEN G.gradedetails + '(' + CAST(ISNULL(G.gradepay, 0) AS VARCHAR(20)) + ')'
                        ELSE ISNULL(G.gradename,'') END AS grade,
                   ISNULL(F.fundtype,'') AS fund_type,
                   ISNULL(SG.SchemeGroupName,'') AS scheme_group,
                   ISNULL(AH.Headcode,'') AS sub_scheme,
                   ISNULL(N.nature,'') AS nature,
                   M.posts, ISNULL(M.Remarks,'') AS remarks
            FROM SAL_DesignationFundType_Map M
            LEFT JOIN Sal_ControllingOffice_Mst CO ON M.fk_ControllId = CO.pk_Controllid
            LEFT JOIN DDO_Mst DDO ON M.fk_ddoid = DDO.pk_ddoid
            LEFT JOIN Department_Mst DP ON M.fk_deptid = DP.pk_deptid
            LEFT JOIN SAL_Section_Mst SC ON M.fk_sectionid = SC.pk_sectionid
            LEFT JOIN SAL_Designation_Mst DS ON M.fk_desigid = DS.pk_desgid
            LEFT JOIN SMS_BranchMst BR ON M.fk_BranchId = BR.Pk_BranchId
            LEFT JOIN SAL_Grade_Mst G ON M.fk_gradeid = G.pk_gradeid
            LEFT JOIN fundtype_master F ON M.fk_fundtypeid = F.pk_fundid
            LEFT JOIN BMS_SchemeGroup_Mst SG ON M.fk_SchemeGroupId = SG.Pk_SchemeGroupId
            LEFT JOIN Acct_HeadCode AH ON M.fk_anc = AH.pk_anc
            LEFT JOIN SAL_Nature_Mst N ON M.fk_natureid = N.pk_natureid
            {where}
            ORDER BY DDO.Description, DP.description, DS.designation
            OFFSET {offset} ROWS FETCH NEXT {per_page} ROWS ONLY
        """, params)
        return rows, int(total)

    @staticmethod
    def get_desig_fund_mapping_detail(pk_id):
        pid = safe_str(pk_id, 25)
        row = DB.fetch_one("""
            SELECT pk_mapid AS id, ISNULL(fk_ControllId,'') AS controlling_id, ISNULL(fk_ddoid,'') AS ddo_id,
                   ISNULL(fk_deptid,'') AS dept_id, ISNULL(fk_sectionid,'') AS section_id,
                   ISNULL(fk_desigid,'') AS desig_id, ISNULL(CAST(fk_BranchId AS VARCHAR(20)),'') AS branch_id,
                   ISNULL(fk_gradeid,'') AS grade_id, ISNULL(LType,'0') AS level_type, ISNULL(LName,'') AS level_name,
                   ISNULL(fk_fundtypeid,'') AS fund_id, ISNULL(CAST(fk_SchemeGroupId AS VARCHAR(20)),'') AS scheme_group_id,
                   ISNULL(CAST(fk_anc AS VARCHAR(20)),'') AS scheme_code_id,
                   ISNULL(fk_natureid,'') AS nature_id, ISNULL(fk_cityid,'') AS city_id,
                   ISNULL(posts, 0) AS posts, ISNULL(Remarks,'') AS remarks
            FROM SAL_DesignationFundType_Map WHERE pk_mapid = ?
        """, [pid])
        if not row:
            return None
        return {
            'record': row,
            'ddos': HrmsPayrollModel.get_ddos_by_controlling(row['controlling_id']),
            'departments': HrmsPayrollModel.get_depts_by_ddo(row['ddo_id']),
            'sections': HrmsPayrollModel.get_sections_by_dept(row['dept_id']),
            'scheme_groups': HrmsPayrollModel.get_scheme_groups_by_fund(row['fund_id']),
            'scheme_codes': HrmsPayrollModel.get_scheme_codes(row['fund_id'], row['scheme_group_id']),
        }

    @staticmethod
    def save_desig_fund_mapping(data, user_id):
        pk_id = safe_str(data.get('pk_id'), 25)
        ctrl = safe_str(data.get('controlling_id'), 25) or None
        ddo = safe_str(data.get('ddo_id'), 25)
        dept = safe_str(data.get('dept_id'), 25) or None
        sec = safe_str(data.get('section_id'), 25) or ''
        desig = safe_str(data.get('desig_id'), 25)
        branch = safe_int(data.get('branch_id'), 0) or None
        grade = safe_str(data.get('grade_id'), 25)
        ltype = safe_str(data.get('level_type'), 20) or None
        if ltype == '0':
            ltype = None
        lname = safe_str(data.get('level_name'), 20) or None
        fund = safe_str(data.get('fund_id'), 25)
        sgroup = safe_int(data.get('scheme_group_id'), 0) or None
        anc = safe_int(data.get('scheme_code_id'), 0)
        nature = safe_str(data.get('nature_id'), 25)
        city = safe_str(data.get('city_id'), 25) or None
        posts = safe_int(data.get('posts'), 1, 0, 9999)
        remarks = safe_str(data.get('remarks'), 250)
        if not (ddo and desig and grade and fund and nature):
            return False, 'DDO, Designation, Grade, Fund Type and Nature Type are required.'
        uid = safe_str(user_id or 'admin', 15)
        dt_id = date_id_15()
        if pk_id:
            DB.execute("""
                UPDATE SAL_DesignationFundType_Map
                SET fk_ControllId=?, fk_ddoid=?, fk_deptid=?, fk_sectionid=?, fk_desigid=?, fk_BranchId=?,
                    fk_gradeid=?, LType=?, LName=?, fk_fundtypeid=?, fk_SchemeGroupId=?, fk_anc=?,
                    fk_natureid=?, fk_cityid=?, posts=?, Remarks=?, fk_updUserID=?, fk_updDateID=?
                WHERE pk_mapid=?
            """, [ctrl, ddo, dept, sec, desig, branch, grade, ltype, lname, fund, sgroup, anc,
                  nature, city, posts, remarks, uid, dt_id, pk_id])
            return True, 'Designation Fund Type Mapping updated successfully.'
        new_id = next_prefixed_id('SAL_DesignationFundType_Map', 'pk_mapid', 'DF-')
        DB.execute("""
            INSERT INTO SAL_DesignationFundType_Map
                (pk_mapid, fk_ControllId, fk_ddoid, fk_deptid, fk_sectionid, fk_desigid, fk_BranchId,
                 fk_gradeid, LType, LName, fk_fundtypeid, fk_SchemeGroupId, fk_anc, fk_natureid,
                 fk_cityid, posts, Remarks, fk_insUserID, fk_updUserID, fk_insDateID, fk_updDateID)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """, [
            new_id, ctrl, ddo, dept, sec, desig, branch,
            grade, ltype, lname, fund, sgroup, anc, nature,
            city, posts, remarks, uid, uid, dt_id, dt_id
        ])
        return True, 'Designation Fund Type Mapping saved successfully.'

    @staticmethod
    def delete_desig_fund_mapping(pk_id):
        pid = safe_str(pk_id, 25)
        DB.execute("DELETE FROM SAL_DesignationCategory_Mapping WHERE fk_mapid = ?", [pid])
        return DB.execute("DELETE FROM SAL_DesignationFundType_Map WHERE pk_mapid = ?", [pid])

    # Quarter Category Master (SAL_QuarterCategory_Mst)
    @staticmethod
    def get_quarter_categories():
        return DB.fetch_all("""
            SELECT pk_qcatid AS id, category, ISNULL(TotQuarter, 0) AS TotQuarter,
                   ISNULL(CARangeFrom, '') AS CARangeFrom, ISNULL(CARangeTo, '') AS CARangeTo,
                   CONVERT(varchar, CAST(ISNULL(PayRangeFrom, 0) AS decimal(18,2))) AS PayRangeFrom,
                   CONVERT(varchar, CAST(ISNULL(PayRangeTo, 0) AS decimal(18,2))) AS PayRangeTo,
                   CONVERT(varchar, CAST(ISNULL(Rent, 0) AS decimal(18,2))) AS Rent,
                   CONVERT(varchar, CAST(ISNULL(waterrent, 0) AS decimal(18,2))) AS waterrent,
                   CONVERT(varchar, CAST(ISNULL(ElectricityCharges, 0) AS decimal(18,2))) AS ElectricityCharges,
                   ISNULL(remarks, '') AS remarks
            FROM SAL_QuarterCategory_Mst
            ORDER BY category
        """)

    @staticmethod
    def get_quarter_categories_paginated(page=1, per_page=10):
        offset = max(0, (page - 1) * per_page)
        total = DB.fetch_scalar("SELECT COUNT(*) FROM SAL_QuarterCategory_Mst") or 0
        rows = DB.fetch_all(f"""
            SELECT pk_qcatid AS id, category, ISNULL(TotQuarter, 0) AS TotQuarter,
                   ISNULL(CARangeFrom, '') AS CARangeFrom, ISNULL(CARangeTo, '') AS CARangeTo,
                   CONVERT(varchar, CAST(ISNULL(PayRangeFrom, 0) AS decimal(18,2))) AS PayRangeFrom,
                   CONVERT(varchar, CAST(ISNULL(PayRangeTo, 0) AS decimal(18,2))) AS PayRangeTo,
                   CONVERT(varchar, CAST(ISNULL(Rent, 0) AS decimal(18,2))) AS Rent,
                   CONVERT(varchar, CAST(ISNULL(waterrent, 0) AS decimal(18,2))) AS waterrent,
                   CONVERT(varchar, CAST(ISNULL(ElectricityCharges, 0) AS decimal(18,2))) AS ElectricityCharges,
                   ISNULL(remarks, '') AS remarks
            FROM SAL_QuarterCategory_Mst
            ORDER BY category
            OFFSET {offset} ROWS FETCH NEXT {per_page} ROWS ONLY
        """)
        return rows, int(total)

    @staticmethod
    def get_quarter_category_detail(pk_id):
        pid = safe_str(pk_id, 25)
        if not pid:
            return None
        return DB.fetch_one("""
            SELECT pk_qcatid AS id, category, ISNULL(TotQuarter, 0) AS TotQuarter,
                   ISNULL(CARangeFrom, '') AS CARangeFrom, ISNULL(CARangeTo, '') AS CARangeTo,
                   CONVERT(varchar, CAST(ISNULL(PayRangeFrom, 0) AS decimal(18,2))) AS PayRangeFrom,
                   CONVERT(varchar, CAST(ISNULL(PayRangeTo, 0) AS decimal(18,2))) AS PayRangeTo,
                   CONVERT(varchar, CAST(ISNULL(Rent, 0) AS decimal(18,2))) AS Rent,
                   CONVERT(varchar, CAST(ISNULL(waterrent, 0) AS decimal(18,2))) AS waterrent,
                   CONVERT(varchar, CAST(ISNULL(ElectricityCharges, 0) AS decimal(18,2))) AS ElectricityCharges,
                   ISNULL(remarks, '') AS remarks
            FROM SAL_QuarterCategory_Mst
            WHERE pk_qcatid = ?
        """, [pid])

    @staticmethod
    def save_quarter_category(data, user_id):
        pk_id = safe_str(data.get('pk_id'), 25)
        cat = safe_str(data.get('category'), 50)
        tot_raw = safe_str(data.get('tot_quarter'), 10)
        if not cat:
            return False, 'Category Name is required.'
        if not tot_raw or not tot_raw.isdigit():
            return False, 'Total Quarters must be a valid non-negative integer.'
        tot = safe_int(tot_raw, 0, 0, 999999)
        ca_f = safe_str(data.get('ca_from'), 100)
        ca_t = safe_str(data.get('ca_to'), 100)
        pay_f = safe_float(data.get('pay_from'), 0.0, 0.0)
        pay_t = safe_float(data.get('pay_to'), 0.0, 0.0)
        rent = safe_float(data.get('rent'), 0.0, 0.0)
        water = safe_float(data.get('waterrent'), 0.0, 0.0)
        elec = safe_float(data.get('elec_charges'), 0.0, 0.0)
        rem = safe_str(data.get('remarks'), 255)
        dup = DB.fetch_scalar("""
            SELECT COUNT(*) FROM SAL_QuarterCategory_Mst
            WHERE LOWER(LTRIM(RTRIM(category))) = LOWER(?)
              AND (? = '' OR pk_qcatid <> ?)
        """, [cat, pk_id, pk_id]) or 0
        if dup > 0:
            return False, f'Quarter Category "{cat}" already exists.'
        uid = safe_str(user_id, 15)
        dt_id = date_id_15()
        if pk_id:
            DB.execute("""
                UPDATE SAL_QuarterCategory_Mst
                SET category=?, TotQuarter=?, CARangeFrom=?, CARangeTo=?, PayRangeFrom=?, PayRangeTo=?,
                    Rent=?, waterrent=?, ElectricityCharges=?, remarks=?, fk_updUserID=?, fk_updDateID=?
                WHERE pk_qcatid=?
            """, [cat, tot, ca_f, ca_t, pay_f, pay_t, rent, water, elec, rem, uid, dt_id, pk_id])
            return True, 'Record Updated Successfully !'
        new_id = next_prefixed_id('SAL_QuarterCategory_Mst', 'pk_qcatid', 'QC-')
        DB.execute("""
            INSERT INTO SAL_QuarterCategory_Mst
                (pk_qcatid, category, CARangeFrom, CARangeTo, PayRangeFrom, PayRangeTo, Rent, waterrent,
                 ElectricityCharges, TotQuarter, remarks, fk_insUserID, fk_updUserID, fk_insDateID, fk_updDateID)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """, [new_id, cat, ca_f, ca_t, pay_f, pay_t, rent, water, elec, tot, rem, uid, uid, dt_id, dt_id])
        return True, 'Record Saved Successfully !'

    @staticmethod
    def delete_quarter_category(pk_id):
        pid = safe_str(pk_id, 25)
        if not pid:
            return False, 'Invalid Quarter Category ID.'
        exists = DB.fetch_scalar("SELECT COUNT(*) FROM SAL_QuarterCategory_Mst WHERE pk_qcatid = ?", [pid]) or 0
        if not exists:
            return False, 'Quarter Category not found.'
        ref_cnt = DB.fetch_scalar("SELECT COUNT(*) FROM SAL_Quarter_Mst WHERE fk_qcatid = ?", [pid]) or 0
        if ref_cnt > 0:
            return False, f'Cannot delete category: {ref_cnt} quarter(s) are linked to this category.'
        try:
            DB.execute("DELETE FROM SAL_QuarterCategory_Mst WHERE pk_qcatid = ?", [pid])
            return True, 'Record Deleted Successfully !'
        except Exception as e:
            return False, f'Cannot delete category: dependent records exist ({e}).'

    # Quarter Master (SAL_Quarter_Mst)
    @staticmethod
    def get_quarters_paginated(page=1, per_page=10, city_id='', qcat_id=''):
        offset = max(0, (page - 1) * per_page)
        where, params = "WHERE 1=1", []
        cid = safe_str(city_id, 25)
        qid = safe_str(qcat_id, 25)
        if cid:
            where += " AND Q.fk_cityid = ?"
            params.append(cid)
        if qid:
            where += " AND Q.fk_qcatid = ?"
            params.append(qid)
        total = DB.fetch_scalar(f"SELECT COUNT(*) FROM SAL_Quarter_Mst Q {where}", params) or 0
        rows = DB.fetch_all(f"""
            ;WITH ActiveOcc AS (
                SELECT fk_quarterid, fk_empid,
                       ROW_NUMBER() OVER (PARTITION BY fk_quarterid ORDER BY is_retired, src_prio, sort_dt DESC) AS rn
                FROM (
                    SELECT O.fk_quarterid, O.fk_empid,
                           CASE WHEN ISNULL(E.employeeleftstatus, 'N') = 'N' THEN 0 ELSE 1 END AS is_retired,
                           1 AS src_prio,
                           ISNULL(O.QuarterEffecDate, '1900-01-01') AS sort_dt
                    FROM SAL_EmployeeOther_Details O
                    INNER JOIN SAL_Employee_Mst E ON E.pk_empid = O.fk_empid
                    WHERE O.fk_quarterid IS NOT NULL AND LTRIM(RTRIM(O.fk_quarterid)) <> ''
                    UNION ALL
                    SELECT EQ.fk_quarterid, EQ.fk_empid,
                           CASE WHEN ISNULL(E.employeeleftstatus, 'N') = 'N' THEN 0 ELSE 1 END AS is_retired,
                           2 AS src_prio,
                           ISNULL(EQ.allotdate, '1900-01-01') AS sort_dt
                    FROM SAL_EmployeeQuarter_Details EQ
                    INNER JOIN SAL_Employee_Mst E ON E.pk_empid = EQ.fk_empid
                    WHERE EQ.isallotted = 1 AND EQ.leavedate IS NULL
                ) X
            )
            SELECT Q.pk_quarterid AS id, Q.fk_cityid, Q.fk_qcatid, Q.quarterno,
                   ISNULL(E.empcode, '') AS emp_code,
                   ISNULL(E.empname, '') AS emp_name,
                   ISNULL(C.cityname, '') AS city_name,
                   ISNULL(QC.category, '') AS cat_name,
                   ISNULL(Q.carpetarea, '') AS carpetarea,
                   ISNULL(Q.qcondition, 'G') AS qcondition,
                   CASE Q.qcondition
                        WHEN 'G' THEN 'Good'
                        WHEN 'S' THEN 'Satisfactory'
                        WHEN 'B' THEN 'Bad'
                        ELSE ISNULL(Q.qcondition, 'Good')
                   END AS qcondition_text,
                   CASE WHEN Q.isallotted = 1 OR E.empcode IS NOT NULL THEN 1 ELSE 0 END AS isallotted,
                   CASE WHEN Q.isallotted = 1 OR E.empcode IS NOT NULL THEN 'Yes' ELSE 'No' END AS isallotted_text,
                   CONVERT(varchar, CAST(ISNULL(Q.rent, 0) AS decimal(18,2))) AS rent,
                   CONVERT(varchar, CAST(ISNULL(Q.fanCharge, 0) AS decimal(18,2))) AS fan_charge,
                   ISNULL(Q.remarks, '') AS remarks
            FROM SAL_Quarter_Mst Q
            LEFT JOIN SAL_City_Mst C ON Q.fk_cityid = C.pk_cityid
            LEFT JOIN SAL_QuarterCategory_Mst QC ON Q.fk_qcatid = QC.pk_qcatid
            LEFT JOIN ActiveOcc AO ON AO.fk_quarterid = Q.pk_quarterid AND AO.rn = 1
            LEFT JOIN SAL_Employee_Mst E ON E.pk_empid = AO.fk_empid
            {where}
            ORDER BY CASE WHEN Q.isallotted = 1 OR E.empcode IS NOT NULL THEN 0 ELSE 1 END,
                     ISNULL(QC.category, ''), Q.quarterno, Q.pk_quarterid
            OFFSET {offset} ROWS FETCH NEXT {per_page} ROWS ONLY
        """, params)
        return rows, int(total)

    @staticmethod
    def get_quarter_detail(pk_id):
        pid = safe_str(pk_id, 25)
        if not pid:
            return None
        return DB.fetch_one("""
            SELECT pk_quarterid AS id, fk_cityid, fk_qcatid, quarterno,
                   ISNULL(carpetarea, '') AS carpetarea,
                   ISNULL(qcondition, 'G') AS qcondition,
                   ISNULL(isallotted, 0) AS isallotted,
                   CONVERT(varchar, CAST(ISNULL(fanCharge, 0) AS decimal(18,2))) AS fan_charge,
                   ISNULL(remarks, '') AS remarks
            FROM SAL_Quarter_Mst
            WHERE pk_quarterid = ?
        """, [pid])

    @staticmethod
    def save_quarter(data, user_id):
        pk_id = safe_str(data.get('pk_id'), 25)
        city = safe_str(data.get('city_id'), 25)
        qcat = safe_str(data.get('qcat_id'), 25)
        qno = safe_str(data.get('quarterno'), 100)
        area = safe_str(data.get('carpetarea'), 100)
        cond = safe_str(data.get('qcondition') or 'G', 2).upper()
        if cond not in ('G', 'S', 'B'):
            cond = 'G'
        fan = safe_float(data.get('fan_charge'), 0.0, 0.0)
        rem = safe_str(data.get('remarks'), 255)
        if not (city and qcat and qno):
            return False, 'City, Quarter Category and Quarter Number are required.'
        dup = DB.fetch_scalar("""
            SELECT COUNT(*) FROM SAL_Quarter_Mst
            WHERE fk_cityid = ? AND fk_qcatid = ?
              AND LOWER(LTRIM(RTRIM(quarterno))) = LOWER(?)
              AND (? = '' OR pk_quarterid <> ?)
        """, [city, qcat, qno, pk_id, pk_id]) or 0
        if dup > 0:
            return False, f'Quarter Number "{qno}" already exists for the selected City and Category.'
        uid = safe_str(user_id, 15)
        dt_id = date_id_15()
        if pk_id:
            DB.execute("""
                UPDATE SAL_Quarter_Mst
                SET fk_cityid=?, fk_qcatid=?, quarterno=?, carpetarea=?,
                    qcondition=?, fanCharge=?, remarks=?, fk_updUserID=?, fk_updDateID=?
                WHERE pk_quarterid=?
            """, [city, qcat, qno, area, cond, fan, rem, uid, dt_id, pk_id])
            return True, 'Record Updated Successfully !'
        new_id = next_prefixed_id('SAL_Quarter_Mst', 'pk_quarterid', 'QR-')
        DB.execute("""
            INSERT INTO SAL_Quarter_Mst
                (pk_quarterid, fk_cityid, fk_qcatid, quarterno, carpetarea, qcondition, isallotted,
                 rent, fanCharge, remarks, fk_insUserID, fk_updUserID, fk_insDateID, fk_updDateID)
            VALUES (?, ?, ?, ?, ?, ?, 0, 0, ?, ?, ?, ?, ?, ?)
        """, [new_id, city, qcat, qno, area, cond, fan, rem, uid, uid, dt_id, dt_id])
        return True, 'Record Saved Successfully !'

    @staticmethod
    def delete_quarter(pk_id):
        pid = safe_str(pk_id, 25)
        if not pid:
            return False, 'Invalid Quarter ID.'
        row = DB.fetch_one("SELECT pk_quarterid, isallotted FROM SAL_Quarter_Mst WHERE pk_quarterid = ?", [pid])
        if not row:
            return False, 'Quarter not found.'
        if row.get('isallotted'):
            return False, 'Cannot delete quarter: it is currently allotted.'
        for tbl, col, label in (
            ('SAL_EmployeeOther_Details', 'fk_quarterid', 'employee profile'),
            ('SAL_EmployeeQuarter_Details', 'fk_quarterid', 'quarter allotment transaction'),
            ('RSM_Research_Cost_dtl', 'fk_quarterid', 'research cost'),
        ):
            try:
                cnt = DB.fetch_scalar(f"SELECT COUNT(*) FROM {tbl} WHERE {col} = ?", [pid]) or 0
                if cnt > 0:
                    return False, f'Cannot delete quarter: referenced by {cnt} {label} record(s).'
            except Exception:
                continue
        try:
            DB.execute("DELETE FROM SAL_Quarter_Mst WHERE pk_quarterid = ?", [pid])
            return True, 'Record Deleted Successfully !'
        except Exception as e:
            return False, f'Cannot delete quarter: dependent records exist ({e}).'

    # Employee Master / Scheme Wise / Retired / Head Assign / GPF Optional / FMA Approval
    @staticmethod
    def search_employees_payroll(filters, retired_only=False):
        sql = """
            SELECT TOP 200 E.pk_empid AS id, E.empcode, ISNULL(E.manualempcode,'') AS manualempcode,
                   E.empname, ISNULL(E.fathername,'') AS fathername, ISNULL(E.panno,'') AS panno,
                   ISNULL(E.AadhaarNo,'') AS aadhaar_no, ISNULL(E.email,'') AS email,
                   ISNULL(E.martialstatus,'') AS marital_status,
                   ISNULL(D.designation,'') AS designation, ISNULL(DP.description,'') AS department,
                   ISNULL(DDO.Description,'') AS ddo, ISNULL(L.locname,'') AS location,
                   ISNULL(N.nature,'') AS nature, ISNULL(F.fundtype,'') AS fund_type,
                   ISNULL(C.cityname,'') AS city_name,
                   ISNULL(E.curbasic,0) AS basic, ISNULL(E.gradepay,0) AS gradepay,
                   ISNULL(E.bankaccountno,'') AS bankaccountno, ISNULL(B.bankname,'') AS bankname,
                   ISNULL(E.stopsalary,0) AS stopsalary, ISNULL(E.suspended,0) AS suspended,
                   ISNULL(E.FMAapproval,0) AS fma_approval, E.employeeleftstatus,
                   CONVERT(VARCHAR(10), E.leftdate, 120) AS leftdate,
                   ISNULL((SELECT TOP 1 amount FROM SAL_EmployeeHead_Details WHERE fk_empid=E.pk_empid AND fk_headid=10), 0) AS gpf_opt_amt
            FROM SAL_Employee_Mst E
            LEFT JOIN SAL_Designation_Mst D ON E.fk_desgid = D.pk_desgid
            LEFT JOIN Department_Mst DP ON E.fk_deptid = DP.pk_deptid
            LEFT JOIN DDO_Mst DDO ON E.fk_ddoid = DDO.pk_ddoid
            LEFT JOIN Location_Mst L ON E.fk_locid = L.pk_locid
            LEFT JOIN SAL_Nature_Mst N ON E.fk_natureid = N.pk_natureid
            LEFT JOIN fundtype_master F ON E.fk_fundid = F.pk_fundid
            LEFT JOIN SAL_Bank_Mst B ON E.fk_bankid = B.pk_bankid
            LEFT JOIN SAL_City_Mst C ON E.fk_cityid = C.pk_cityid
            WHERE 1=1
        """
        params = []
        if retired_only or filters.get('left_status') == 'Yes':
            sql += " AND ISNULL(E.employeeleftstatus, 'N') = 'Y'"
        elif filters.get('left_status') == 'No':
            sql += " AND ISNULL(E.employeeleftstatus, 'N') = 'N'"
        if filters.get('from_date'):
            fd = safe_date_iso(filters['from_date'])
            if fd:
                sql += " AND E.leftdate >= ?"
                params.append(fd)
        if filters.get('to_date'):
            td = safe_date_iso(filters['to_date'])
            if td:
                sql += " AND E.leftdate <= ?"
                params.append(td)
        if filters.get('emp_code'):
            sql += " AND (E.empcode LIKE ? OR E.empname LIKE ?)"
            like = f"%{safe_str(filters['emp_code'], 60)}%"
            params.extend([like, like])
        if filters.get('emp_name'):
            sql += " AND E.empname LIKE ?"
            params.append(f"%{safe_str(filters['emp_name'], 80)}%")
        if filters.get('ddo_id'):
            sql += " AND E.fk_ddoid = ?"
            params.append(safe_str(filters['ddo_id'], 25))
        if filters.get('dept_id'):
            sql += " AND E.fk_deptid = ?"
            params.append(safe_str(filters['dept_id'], 25))
        if filters.get('desig_id'):
            sql += " AND E.fk_desgid = ?"
            params.append(safe_str(filters['desig_id'], 25))
        if filters.get('loc_id'):
            sql += " AND E.fk_locid = ?"
            params.append(safe_str(filters['loc_id'], 25))
        if filters.get('nature_id'):
            sql += " AND E.fk_natureid = ?"
            params.append(safe_str(filters['nature_id'], 25))
        if filters.get('fund_id'):
            sql += " AND E.fk_fundid = ?"
            params.append(safe_str(filters['fund_id'], 25))
        if filters.get('controlling_id'):
            sql += " AND E.fk_controllingid = ?"
            params.append(safe_str(filters['controlling_id'], 25))
        sort_map = {
            'Employee Name': 'E.empname',
            'Employee Code': 'E.empcode',
            'Location': 'L.locname, E.empname',
            'Department': 'DP.description, E.empname',
            'Designation': 'D.designation, E.empname',
            'Nature Type': 'N.nature, E.empname',
            'City': 'C.cityname, E.empname',
        }
        order_col = sort_map.get(filters.get('sort_by') or '', 'E.empname')
        sql += f" ORDER BY {order_col}"
        return DB.fetch_all(sql, params)

    @staticmethod
    def get_employee_heads(emp_id):
        return DB.fetch_all("""
            SELECT EH.Pk_EmpHeadId AS id, EH.fk_headid, H.description, H.headtype,
                   EH.amount, CONVERT(VARCHAR(10), EH.effectdate, 120) AS effectdate,
                   ISNULL(EH.ismanual, 0) AS ismanual, ISNULL(EH.remarks, '') AS remarks
            FROM SAL_EmployeeHead_Details EH
            INNER JOIN SAL_Head_Mst H ON EH.fk_headid = H.pk_headid
            WHERE EH.fk_empid = ?
            ORDER BY H.headtype DESC, H.displayorder, H.description
        """, [safe_str(emp_id, 25)])

    @staticmethod
    def save_employee_head(emp_id, head_id, amount, user_id, remarks=''):
        eid = safe_str(emp_id, 25)
        hid = safe_int(head_id, 0)
        amt = safe_float(amount, 0.0, 0.0)
        if not (eid and hid):
            return False, 'Employee and Salary Head are required.'
        uid = safe_str(user_id, 15)
        dt_id = date_id_15()
        existing = DB.fetch_one("SELECT TOP 1 Pk_EmpHeadId FROM SAL_EmployeeHead_Details WHERE fk_empid=? AND fk_headid=?", [eid, hid])
        if existing:
            DB.execute("""
                UPDATE SAL_EmployeeHead_Details SET amount=?, effectdate=GETDATE(), ismanual=1,
                       fk_updUserID=?, fk_updDateID=?, remarks=?
                WHERE Pk_EmpHeadId=?
            """, [amt, uid, dt_id, safe_str(remarks, 200), existing['Pk_EmpHeadId']])
        else:
            DB.execute("""
                INSERT INTO SAL_EmployeeHead_Details (fk_empid, fk_headid, amount, effectdate, ismanual, fk_updUserID, fk_updDateID, remarks)
                VALUES (?, ?, ?, GETDATE(), 1, ?, ?, ?)
            """, [eid, hid, amt, uid, dt_id, safe_str(remarks, 200)])
        return True, 'Employee Head amount saved.'

    # Employee Head Assign (SAL_Head_Assign.aspx)
    @staticmethod
    def get_assignable_heads():
        return DB.fetch_all("""
            SELECT pk_headid AS id,
                   COALESCE(NULLIF(LTRIM(RTRIM(shortdesc)), ''), description) AS short_name,
                   ISNULL(description, '') AS description,
                   headtype,
                   ISNULL(mapping, 'N') AS mapping,
                   ISNULL(amount, 0) AS amount,
                   ISNULL(isbasic, 0) AS isbasic
            FROM SAL_Head_Mst
            WHERE ISNULL(deductiontype, '') NOT IN ('L', 'A', 'I')
            ORDER BY COALESCE(NULLIF(LTRIM(RTRIM(shortdesc)), ''), description), pk_headid
        """)

    @staticmethod
    def search_head_assign_employees(filters):
        where = " WHERE ISNULL(E.employeeleftstatus, 'N') = 'N' "
        params = []

        emp_code = safe_str(filters.get('emp_code'), 25)
        manual_code = safe_str(filters.get('manual_emp_code'), 50)
        emp_name = safe_str(filters.get('emp_name'), 100)
        ctrl_id = safe_str(filters.get('controlling_id'), 25)
        loc_id = safe_str(filters.get('loc_id'), 25)
        ddo_id = safe_str(filters.get('ddo_id'), 25)
        desig_id = safe_str(filters.get('desig_id'), 25)
        dept_id = safe_str(filters.get('dept_id'), 25)
        nature_id = safe_str(filters.get('nature_id'), 25)
        pf_type = safe_str(filters.get('pf_type'), 5)
        fund_id = safe_str(filters.get('fund_id'), 25)
        sal_type = safe_str(filters.get('sal_type_id'), 10)
        bud_head = safe_str(filters.get('budget_head_id'), 20)
        emp_type = safe_str(filters.get('emp_type') or 'A', 5).upper()

        if emp_code:
            where += " AND E.empcode LIKE ? "
            params.append(f"%{emp_code}%")
        if manual_code:
            where += " AND E.manualempcode LIKE ? "
            params.append(f"%{manual_code}%")
        if emp_name:
            where += " AND E.empname LIKE ? "
            params.append(f"%{emp_name}%")
        if ctrl_id:
            where += " AND E.fk_controllingid = ? "
            params.append(ctrl_id)
        if loc_id:
            where += " AND E.fk_locid = ? "
            params.append(loc_id)
        if ddo_id:
            where += " AND E.fk_ddoid = ? "
            params.append(ddo_id)
        if desig_id:
            where += " AND E.fk_desgid = ? "
            params.append(desig_id)
        if dept_id:
            where += " AND E.fk_deptid = ? "
            params.append(dept_id)
        if nature_id:
            where += " AND E.fk_natureid = ? "
            params.append(nature_id)
        if pf_type:
            where += " AND EXISTS (SELECT 1 FROM gpf_employee_details G WHERE G.fk_empid = E.pk_empid AND G.PFType = ?) "
            params.append(pf_type)
        if fund_id:
            where += " AND (E.fk_fundid = ? OR E.fk_cfundid = ?) "
            params.extend([fund_id, fund_id])
        if sal_type and sal_type != '0' and sal_type.isdigit():
            where += " AND E.fk_saltypeid = ? "
            params.append(int(sal_type))
        if bud_head and bud_head.isdigit():
            where += " AND (E.fk_anc = ? OR E.fk_anc_child = ?) "
            params.extend([int(bud_head), int(bud_head)])
        if emp_type == 'U':
            where += " AND ISNULL(D.isteaching, 0) = 1 "
        elif emp_type == 'N':
            where += " AND ISNULL(D.isteaching, 0) = 0 "

        sort_map = {
            'manualempcode': 'E.manualempcode, E.empcode',
            'empname': 'E.empname, E.empcode',
            'fk_locid': 'L.locname, E.empname',
            'fk_deptid': 'DP.description, E.empname',
            'fk_desgid': 'D.designation, E.empname',
            'fk_natureid': 'N.nature, E.empname',
            'fk_cityid': 'C.cityname, E.empname',
        }
        order_by = sort_map.get(safe_str(filters.get('sort_by'), 30), 'E.manualempcode, E.empcode')

        sql = f"""
            SELECT E.pk_empid AS id,
                   ISNULL(E.empcode, '') AS empcode,
                   ISNULL(E.empname, '') AS empname,
                   ISNULL(DDO.Description, '') AS ddo,
                   ISNULL(L.locname, '') AS location,
                   ISNULL(D.designation, '') AS designation,
                   ISNULL(F.fundtype, '') AS fund_type,
                   ISNULL(A.Headcode, '') AS budget_head
            FROM SAL_Employee_Mst E
            LEFT JOIN DDO_Mst DDO ON E.fk_ddoid = DDO.pk_ddoid
            LEFT JOIN Location_Mst L ON E.fk_locid = L.pk_locid
            LEFT JOIN Department_Mst DP ON E.fk_deptid = DP.pk_deptid
            LEFT JOIN SAL_Designation_Mst D ON E.fk_desgid = D.pk_desgid
            LEFT JOIN SAL_Nature_Mst N ON E.fk_natureid = N.pk_natureid
            LEFT JOIN SAL_City_Mst C ON E.fk_cityid = C.pk_cityid
            LEFT JOIN fundtype_master F ON E.fk_fundid = F.pk_fundid
            LEFT JOIN Acct_HeadCode A ON E.fk_anc = A.pk_anc
            {where}
            ORDER BY {order_by}
        """
        return DB.fetch_all(sql, params)

    @staticmethod
    def bulk_assign_head(head_id, emp_ids, update_type, user_id):
        hid = safe_int(head_id, 0)
        if not hid:
            return False, 'Please select a Head to assign.', {'inserted': 0, 'updated': 0, 'skipped': 0}
        head_row = DB.fetch_one(
            "SELECT pk_headid, description, ISNULL(amount, 0) AS amount, ISNULL(isbasic, 0) AS isbasic, ISNULL(mapping, 'N') AS mapping FROM SAL_Head_Mst WHERE pk_headid = ?",
            [hid],
        )
        if not head_row:
            return False, 'Selected Salary Head does not exist.', {'inserted': 0, 'updated': 0, 'skipped': 0}

        clean_ids = []
        seen = set()
        for raw_id in (emp_ids or []):
            eid = safe_str(raw_id, 25)
            if eid and eid not in seen:
                seen.add(eid)
                clean_ids.append(eid)
        if not clean_ids:
            return False, 'Please select at least one employee from the list.', {'inserted': 0, 'updated': 0, 'skipped': 0}

        mode = 'SKIP' if str(update_type or '').strip().upper() == 'SKIP' else 'OVERWRITE'
        uid = safe_str(user_id, 15)
        dt_id = date_id_15()
        base_head_amt = float(head_row.get('amount') or 0.0)
        is_basic = bool(head_row.get('isbasic'))

        # Preload slabs for this head (if any) using actual SAL_HeadSlab_Details columns
        slabs = DB.fetch_all("""
            SELECT fk_saltypeid, fk_cityid, ISNULL(type, 0) AS calc_type,
                   ISNULL(fromBasicGP, 0) AS from_b, ISNULL(toBasicGP, 0) AS to_b,
                   ISNULL(fromamt, 0) AS from_a, ISNULL(toamt, 0) AS to_a,
                   ISNULL(amount, 0) AS slab_amt, ISNULL(minAmt, 0) AS min_a, ISNULL(maxAmt, 0) AS max_a
            FROM SAL_HeadSlab_Details
            WHERE fk_slabid = ?
            ORDER BY pk_trnid
        """, [hid])

        inserted = 0
        updated = 0
        skipped = 0

        for eid in clean_ids:
            emp = DB.fetch_one(
                "SELECT pk_empid, ISNULL(curbasic, 0) AS curbasic, fk_saltypeid, fk_cityid FROM SAL_Employee_Mst WHERE pk_empid = ?",
                [eid],
            )
            if not emp:
                continue

            curbasic = float(emp.get('curbasic') or 0.0)
            calc_amt = curbasic if is_basic else base_head_amt
            if not is_basic and slabs:
                st_id = emp.get('fk_saltypeid')
                city_id = emp.get('fk_cityid')
                matched = None
                for sl in slabs:
                    if sl.get('fk_saltypeid') and st_id and int(sl['fk_saltypeid']) != int(st_id):
                        continue
                    if sl.get('fk_cityid') and city_id and str(sl['fk_cityid']) != str(city_id):
                        continue
                    fb = float(sl.get('from_b') or sl.get('from_a') or 0)
                    tb = float(sl.get('to_b') or sl.get('to_a') or 0)
                    if (fb == 0 and tb == 0) or (fb <= curbasic <= (tb if tb > 0 else 999999999)):
                        matched = sl
                        break
                if matched and int(matched.get('calc_type') or 0) != 1:
                    amt_s = float(matched.get('slab_amt') or 0)
                    if amt_s > 0:
                        calc_amt = amt_s
                        minv = float(matched.get('min_a') or 0)
                        maxv = float(matched.get('max_a') or 0)
                        if minv > 0 and calc_amt < minv:
                            calc_amt = minv
                        if maxv > 0 and calc_amt > maxv:
                            calc_amt = maxv

            existing = DB.fetch_one(
                "SELECT TOP 1 Pk_EmpHeadId FROM SAL_EmployeeHead_Details WHERE fk_empid = ? AND fk_headid = ? ORDER BY Pk_EmpHeadId DESC",
                [eid, hid],
            )
            if existing:
                if mode == 'SKIP':
                    skipped += 1
                    continue
                DB.execute("""
                    UPDATE SAL_EmployeeHead_Details
                    SET amount = ?, effectdate = GETDATE(), fk_updUserID = ?, fk_updDateID = ?
                    WHERE Pk_EmpHeadId = ?
                """, [calc_amt, uid, dt_id, existing['Pk_EmpHeadId']])
                updated += 1
            else:
                DB.execute("""
                    INSERT INTO SAL_EmployeeHead_Details
                        (fk_empid, fk_headid, amount, effectdate, ismanual, fk_updUserID, fk_updDateID)
                    VALUES (?, ?, ?, GETDATE(), 0, ?, ?)
                """, [eid, hid, calc_amt, uid, dt_id])
                inserted += 1

        msg = f"Head '{head_row['description']}' assigned successfully! (Assigned: {inserted}, Updated: {updated}, Skipped: {skipped})"
        return True, msg, {'inserted': inserted, 'updated': updated, 'skipped': skipped}

    # GPF Optional Share (GPF_OptionalSharing_Mst.aspx)
    @staticmethod
    def get_fin_years_formatted():
        return DB.fetch_all("""
            SELECT pk_finid AS id,
                   CONVERT(VARCHAR(11), date1, 106) + ' -- ' + CONVERT(VARCHAR(11), date2, 106) AS name,
                   ISNULL(active, 'N') AS active
            FROM SAL_Financial_Year
            ORDER BY date1 ASC
        """)

    @staticmethod
    def search_gpf_optional_share_employees(filters, fin_id=''):
        fid = safe_str(fin_id, 15) or HrmsPayrollModel.get_active_fin_id()
        where = " WHERE ISNULL(E.employeeleftstatus, 'N') = 'N' "
        params = [fid]

        emp_code = safe_str(filters.get('emp_code'), 25)
        manual_code = safe_str(filters.get('manual_emp_code'), 25)
        emp_name = safe_str(filters.get('emp_name'), 50)
        ctrl_id = safe_str(filters.get('controlling_id'), 25)
        loc_id = safe_str(filters.get('loc_id'), 25)
        ddo_id = safe_str(filters.get('ddo_id'), 25)
        desig_id = safe_str(filters.get('desig_id'), 25)
        dept_id = safe_str(filters.get('dept_id'), 25)
        sec_id = safe_str(filters.get('section_id'), 25)

        if emp_code:
            where += " AND E.empcode LIKE ? "
            params.append(f"%{emp_code}%")
        if manual_code:
            where += " AND E.manualempcode LIKE ? "
            params.append(f"%{manual_code}%")
        if emp_name:
            where += " AND E.empname LIKE ? "
            params.append(f"%{emp_name}%")
        if ctrl_id:
            where += " AND E.fk_controllingid = ? "
            params.append(ctrl_id)
        if loc_id:
            where += " AND E.fk_locid = ? "
            params.append(loc_id)
        if ddo_id:
            where += " AND E.fk_ddoid = ? "
            params.append(ddo_id)
        if desig_id:
            where += " AND E.fk_desgid = ? "
            params.append(desig_id)
        if dept_id:
            where += " AND E.fk_deptid = ? "
            params.append(dept_id)
        if sec_id:
            where += " AND E.fk_sectionid = ? "
            params.append(sec_id)

        sql = f"""
            ;WITH CurShare AS (
                SELECT fk_empid, SharePerc,
                       ROW_NUMBER() OVER (PARTITION BY fk_empid ORDER BY Status DESC, pk_Id DESC) AS rn
                FROM Employee_GPF_Optional_Share
                WHERE fk_finid = ? AND Status = 1
            )
            SELECT E.pk_empid AS id,
                   ISNULL(E.empcode, '') AS empcode,
                   ISNULL(E.empname, '') AS empname,
                   ISNULL(DP.description, '') AS department,
                   ISNULL(D.designation, '') AS designation,
                   CASE WHEN CS.SharePerc IS NOT NULL
                        THEN CAST(CAST(CS.SharePerc AS INT) AS VARCHAR(10))
                        ELSE ''
                   END AS share_perc
            FROM SAL_Employee_Mst E
            LEFT JOIN Department_Mst DP ON E.fk_deptid = DP.pk_deptid
            LEFT JOIN SAL_Designation_Mst D ON E.fk_desgid = D.pk_desgid
            LEFT JOIN CurShare CS ON CS.fk_empid = E.pk_empid AND CS.rn = 1
            {where}
            ORDER BY E.empcode ASC
        """
        return DB.fetch_all(sql, params)

    @staticmethod
    def save_gpf_optional_shares_bulk(form_data, fin_id, user_id):
        fid = safe_str(fin_id, 15) or HrmsPayrollModel.get_active_fin_id()
        uid = safe_str(user_id, 15)
        dt_id = date_id_15()
        emp_ids = form_data.getlist('emp_row_id') if hasattr(form_data, 'getlist') else []
        if not emp_ids:
            return False, 'No employee rows submitted to save.'

        saved_cnt = 0
        for raw_eid in emp_ids:
            eid = safe_str(raw_eid, 25)
            if not eid:
                continue
            raw_share = safe_str(form_data.get(f'share_{eid}'), 5)
            if raw_share == '':
                continue
            if not raw_share.isdigit():
                return False, f'Invalid share percentage "{raw_share}" — digits only (0-99).'
            pct = int(raw_share)
            if pct < 0 or pct > 99:
                return False, f'Share percentage must be between 0 and 99 (got {pct}).'

            existing = DB.fetch_one(
                "SELECT TOP 1 pk_Id, SharePerc FROM Employee_GPF_Optional_Share WHERE fk_empid = ? AND fk_finid = ? AND Status = 1 ORDER BY pk_Id DESC",
                [eid, fid],
            )
            if existing:
                if float(existing.get('SharePerc') or 0) == float(pct):
                    continue
                # Mark previous active entry inactive and insert new active history row (matches live Status=0/1 pattern)
                DB.execute(
                    "UPDATE Employee_GPF_Optional_Share SET Status = 0, ChangeDate = GETDATE(), fk_updUserID = ?, fk_updDateID = ? WHERE pk_Id = ?",
                    [uid, dt_id, existing['pk_Id']],
                )
            DB.execute("""
                INSERT INTO Employee_GPF_Optional_Share
                    (fk_empid, fk_finid, SharePerc, Status, ChangeDate, InsDate, fk_insUserID, fk_updUserID, fk_insDateID, fk_updDateID)
                VALUES (?, ?, ?, 1, GETDATE(), GETDATE(), ?, ?, ?, ?)
            """, [eid, fid, float(pct), uid, uid, dt_id, dt_id])

            # Sync GPF(Opt) salary head (pk_headid = 10) = ROUND(curbasic * pct / 100, 0) for active employees
            emp = DB.fetch_one("SELECT ISNULL(curbasic, 0) AS curbasic FROM SAL_Employee_Mst WHERE pk_empid = ?", [eid])
            if emp is not None:
                opt_amt = round(float(emp['curbasic'] or 0) * pct / 100.0, 0)
                h10 = DB.fetch_one(
                    "SELECT TOP 1 Pk_EmpHeadId FROM SAL_EmployeeHead_Details WHERE fk_empid = ? AND fk_headid = 10 ORDER BY Pk_EmpHeadId DESC",
                    [eid],
                )
                if h10:
                    DB.execute(
                        "UPDATE SAL_EmployeeHead_Details SET amount = ?, effectdate = GETDATE(), fk_updUserID = ?, fk_updDateID = ? WHERE Pk_EmpHeadId = ?",
                        [opt_amt, uid, dt_id, h10['Pk_EmpHeadId']],
                    )
                elif opt_amt > 0:
                    DB.execute("""
                        INSERT INTO SAL_EmployeeHead_Details
                            (fk_empid, fk_headid, amount, effectdate, ismanual, fk_updUserID, fk_updDateID)
                        VALUES (?, 10, ?, GETDATE(), 0, ?, ?)
                    """, [eid, opt_amt, uid, dt_id])
            saved_cnt += 1

        if saved_cnt == 0:
            return True, 'No changes detected to save.'
        return True, f'Record Saved Successfully ! ({saved_cnt} employee(s) updated)'

    @staticmethod
    def search_fma_employees(filters):
        emp_code = safe_str(filters.get('emp_code'), 25)
        manual_code = safe_str(filters.get('manual_emp_code'), 25)
        emp_name = safe_str(filters.get('emp_name'), 50)
        pf_no = safe_str(filters.get('pf_no'), 50)
        sql = """
            SELECT E.pk_empid AS id,
                   ISNULL(E.empcode, '') AS empcode,
                   ISNULL(E.manualempcode, '') AS manualempcode,
                   ISNULL(E.empname, '') AS empname,
                   ISNULL((SELECT TOP 1 G.gpfno FROM gpf_employee_details G
                           WHERE G.fk_empid = E.pk_empid AND ISNULL(G.gpfno, '') <> ''
                           ORDER BY G.PK_Id DESC), '') AS pfno,
                   ISNULL(D.designation, '') AS designation,
                   ISNULL(DP.description, '') AS department,
                   ISNULL(DDO.Description, '') AS ddo,
                   CAST(ISNULL(E.FMAapproval, 0) AS INT) AS fma_approval
            FROM SAL_Employee_Mst E
            LEFT JOIN SAL_Designation_Mst D ON E.fk_desgid = D.pk_desgid
            LEFT JOIN Department_Mst DP ON E.fk_deptid = DP.pk_deptid
            LEFT JOIN DDO_Mst DDO ON E.fk_ddoid = DDO.pk_ddoid
            WHERE ISNULL(E.employeeleftstatus, 'N') = 'Y'
              AND ISNULL(E.FMAapproval, 0) = 0
        """
        params = []
        if emp_code:
            sql += " AND E.empcode LIKE ?"
            params.append(f"%{emp_code}%")
        if manual_code:
            sql += " AND ISNULL(E.manualempcode, '') LIKE ?"
            params.append(f"%{manual_code}%")
        if emp_name:
            sql += " AND E.empname LIKE ?"
            params.append(f"%{emp_name}%")
        if pf_no:
            sql += """ AND EXISTS (
                SELECT 1 FROM gpf_employee_details G2
                WHERE G2.fk_empid = E.pk_empid AND G2.gpfno LIKE ?
            )"""
            params.append(f"%{pf_no}%")
        sql += " ORDER BY E.empcode ASC"
        return DB.fetch_all(sql, params)

    @staticmethod
    def update_fma_approval(emp_id, approved, user_id):
        eid = safe_str(emp_id, 25)
        if not eid:
            return False, 'warning', 'Please select an employee from the list first.'
        exists = DB.fetch_one("SELECT pk_empid, empname, ISNULL(FMAapproval, 0) AS cur_fma FROM SAL_Employee_Mst WHERE pk_empid = ?", [eid])
        if not exists:
            return False, 'warning', 'Employee not found.'
        val = 1 if approved else 0
        cur_val = 1 if int(exists.get('cur_fma') or 0) else 0
        if cur_val == val:
            state_txt = 'Approved' if val else 'Not Approved'
            return False, 'warning', f"FMA is already {state_txt} for {exists.get('empname') or eid} — no changes made."
        DB.execute("UPDATE SAL_Employee_Mst SET FMAapproval = ? WHERE pk_empid = ?", [val, eid])
        if val:
            uid = safe_str(user_id or 'admin', 15)
            dt_id = date_id_15()
            DB.execute("""
                INSERT INTO SAL_FMAeffective_Trn (fk_empid, EffectiveDate, fk_InsUserId, fk_UpdUserId, fk_InsDateId, fk_UpdDateId)
                VALUES (?, GETDATE(), ?, ?, ?, ?)
            """, [eid, uid, uid, dt_id, dt_id])
        label = 'Approved' if val else 'Rejected'
        return True, 'success', f"FMA Approval updated to {label} for {exists.get('empname') or eid}."

    # ==========================================================================
    # PART 2: PAYROLL DETAILS (ALL 39 LIVE PAGES)
    # ==========================================================================
    # Loan/Advance Transaction (SAL_LoanTransaction_Details.aspx)
    @staticmethod
    def get_loan_heads_primary():
        rows = DB.fetch_all("""
            SELECT H.pk_headid AS id,
                   ISNULL(NULLIF(LTRIM(RTRIM(H.shortdesc)), ''), H.description) AS name,
                   ISNULL(H.description, '') AS description,
                   IH.pk_headid AS int_head_id,
                   ISNULL(NULLIF(LTRIM(RTRIM(IH.shortdesc)), ''), IH.description) AS int_head_name
            FROM SAL_Head_Mst H
            LEFT JOIN SAL_Head_Mst IH ON IH.fk_headid = H.pk_headid
            WHERE H.deductiontype IN ('L', 'A') AND H.fk_headid IS NULL
            ORDER BY ISNULL(NULLIF(LTRIM(RTRIM(H.shortdesc)), ''), H.description)
        """)
        return rows

    @staticmethod
    def get_all_employees_for_loan(q='', limit=6000):
        q = safe_str(q, 60)
        lim = max(1, min(6000, safe_int(limit, 6000)))
        if q:
            like = f"%{q}%"
            return DB.fetch_all(f"""
                SELECT TOP {lim} pk_empid AS id,
                       ISNULL(empcode, '') AS empcode,
                       ISNULL(empname, '') AS empname,
                       LTRIM(RTRIM(ISNULL(empname, ''))) + ' | ' + LTRIM(RTRIM(ISNULL(empcode, ''))) AS label
                FROM SAL_Employee_Mst
                WHERE empcode LIKE ? OR empname LIKE ? OR manualempcode LIKE ?
                ORDER BY empname, empcode
            """, [like, like, like])
        return DB.fetch_all(f"""
            SELECT TOP {lim} pk_empid AS id,
                   ISNULL(empcode, '') AS empcode,
                   ISNULL(empname, '') AS empname,
                   LTRIM(RTRIM(ISNULL(empname, ''))) + ' | ' + LTRIM(RTRIM(ISNULL(empcode, ''))) AS label
            FROM SAL_Employee_Mst
            ORDER BY empname, empcode
        """)

    @staticmethod
    def get_loan_employee_context(emp_id):
        eid = safe_str(emp_id, 25)
        if not eid:
            return None
        emp = DB.fetch_one("""
            SELECT E.pk_empid AS id,
                   ISNULL(E.empcode, '') AS empcode,
                   ISNULL(E.empname, '') AS empname,
                   ISNULL(D.designation, '') AS designation,
                   ISNULL(DP.description, '') AS department,
                   ISNULL(E.bankaccountno, '') AS accountno,
                   ISNULL(E.fk_cityid, '') AS city_id,
                   ISNULL(E.fk_bankid, '') AS bank_id,
                   ISNULL(E.fk_ddoid, '') AS ddo_id
            FROM SAL_Employee_Mst E
            LEFT JOIN SAL_Designation_Mst D ON E.fk_desgid = D.pk_desgid
            LEFT JOIN Department_Mst DP ON E.fk_deptid = DP.pk_deptid
            WHERE E.pk_empid = ?
        """, [eid])
        if not emp:
            return None
        orders = DB.fetch_all("""
            SELECT A.pk_allotid AS id,
                   ISNULL(O.orderno, A.pk_allotid) AS name
            FROM SAL_LoanAllotment_Mst A
            LEFT JOIN SAL_LoanOrder_Mst O ON A.fk_loanorderid = O.pk_loanorderid
            WHERE A.fk_empid = ?
            ORDER BY A.dated DESC
        """, [eid])
        emp['allotment_orders'] = orders
        return emp

    @staticmethod
    def get_employee_loans_paginated(emp_id, page=1, per_page=10):
        eid = safe_str(emp_id, 25)
        if not eid:
            return [], 0
        page = max(1, safe_int(page, 1))
        per_page = max(1, min(100, safe_int(per_page, 10)))
        total = DB.fetch_scalar("SELECT COUNT(*) FROM SAL_LoanTransaction_Mst WHERE fk_empid = ?", [eid]) or 0
        offset = (page - 1) * per_page
        items = DB.fetch_all("""
            SELECT M.pk_lid AS id,
                   M.fk_headid AS head_id,
                   ISNULL(NULLIF(LTRIM(RTRIM(H.shortdesc)), ''), ISNULL(H.description, '')) AS loan_type,
                   M.fk_lnatureid AS loan_nature_id,
                   ISNULL(LN.loanNature, '') AS loan_nature,
                   M.fk_cityid AS city_id,
                   ISNULL(C.cityname, '') AS city_name,
                   CONVERT(VARCHAR(10), M.ldated, 103) AS ldated_dmy,
                   ISNULL(NULLIF(LTRIM(RTRIM(O.orderno)), ''), '--') AS order_no
            FROM SAL_LoanTransaction_Mst M
            LEFT JOIN SAL_Head_Mst H ON M.fk_headid = H.pk_headid
            LEFT JOIN SAL_LoanNature_Mst LN ON M.fk_lnatureid = LN.pk_lnatureid
            LEFT JOIN SAL_City_Mst C ON M.fk_cityid = C.pk_cityid
            LEFT JOIN SAL_LoanOrder_Mst O ON M.fk_loanorderid = O.pk_loanorderid
            WHERE M.fk_empid = ?
            ORDER BY M.ldated ASC, M.pk_lid ASC
            OFFSET ? ROWS FETCH NEXT ? ROWS ONLY
        """, [eid, offset, per_page])
        return items, int(total)

    @staticmethod
    def get_loan_detail(pk_lid):
        lid = safe_str(pk_lid, 25)
        if not lid:
            return None
        mst = DB.fetch_one("""
            SELECT M.pk_lid AS id,
                   M.fk_empid AS emp_id,
                   M.fk_headid AS head_id,
                   ISNULL(NULLIF(LTRIM(RTRIM(H.shortdesc)), ''), ISNULL(H.description, '')) AS head_short,
                   M.fk_lnatureid AS loan_nature_id,
                   ISNULL(M.fk_cityid, '') AS city_id,
                   ISNULL(M.fk_bankid, '') AS bank_id,
                   ISNULL(M.fk_allotid, '') AS allot_id,
                   ISNULL(M.accountno, '') AS accountno,
                   CONVERT(VARCHAR(10), M.ldated, 103) AS ldated_dmy,
                   ISNULL(M.remarks, '') AS remarks,
                   ISNULL(E.empname, '') AS empname,
                   ISNULL(E.empcode, '') AS empcode,
                   ISNULL(D.designation, '') AS designation,
                   ISNULL(DP.description, '') AS department
            FROM SAL_LoanTransaction_Mst M
            INNER JOIN SAL_Employee_Mst E ON M.fk_empid = E.pk_empid
            LEFT JOIN SAL_Head_Mst H ON M.fk_headid = H.pk_headid
            LEFT JOIN SAL_Designation_Mst D ON E.fk_desgid = D.pk_desgid
            LEFT JOIN Department_Mst DP ON E.fk_deptid = DP.pk_deptid
            WHERE M.pk_lid = ?
        """, [lid])
        if not mst:
            return None
        dtls = DB.fetch_all("""
            SELECT D.fk_headid AS head_id,
                   ISNULL(NULLIF(LTRIM(RTRIM(H.shortdesc)), ''), ISNULL(H.description, '')) AS head_short,
                   ISNULL(D.lamount, 0) AS lamount,
                   ISNULL(D.cashRecovery, 0) AS cashRecovery,
                   ISNULL(D.InstalmentAmount, 0) AS InstalmentAmount,
                   ISNULL(D.noOfInstalments, 0) AS noOfInstalments,
                   ISNULL(D.leftInstalments, 0) AS leftInstalments,
                   ISNULL(D.balAmount, 0) AS balAmount,
                   D.interest,
                   CAST(ISNULL(D.suppress, 0) AS INT) AS suppress
            FROM SAL_LoanTransaction_Details D
            LEFT JOIN SAL_Head_Mst H ON D.fk_headid = H.pk_headid
            WHERE D.fk_lid = ?
        """, [lid])
        principal = None
        interest_dtl = None
        for d in dtls:
            row = {
                'head_id': int(d['head_id']),
                'head_short': d['head_short'],
                'lamount': f"{float(d['lamount'] or 0):.2f}",
                'cashRecovery': f"{float(d['cashRecovery'] or 0):.2f}",
                'InstalmentAmount': f"{float(d['InstalmentAmount'] or 0):.2f}",
                'noOfInstalments': int(d['noOfInstalments'] or 0),
                'leftInstalments': int(d['leftInstalments'] or 0),
                'balAmount': f"{float(d['balAmount'] or 0):.2f}",
                'interest': '' if (d['interest'] is None or float(d['interest']) == 0.0) else f"{float(d['interest']):.2f}",
                'suppress': bool(d['suppress']),
            }
            if int(d['head_id']) == int(mst['head_id']):
                principal = row
            else:
                interest_dtl = row
        if principal is None:
            principal = {
                'head_id': int(mst['head_id']),
                'head_short': mst['head_short'],
                'lamount': '0.00', 'cashRecovery': '0.00', 'InstalmentAmount': '0.00',
                'noOfInstalments': 0, 'leftInstalments': 0, 'balAmount': '0.00',
                'interest': '', 'suppress': False,
            }
        mst['principal'] = principal
        mst['interest_dtl'] = interest_dtl
        return mst

    @staticmethod
    def save_loan_transaction(data, user_id):
        pk_id = safe_str(data.get('pk_id'), 25)
        eid = safe_str(data.get('emp_id'), 25)
        hid = safe_int(data.get('head_id') or data.get('head_id_hidden'), 0)
        lnid = safe_str(data.get('loan_nature_id') or data.get('loan_nature_id_hidden'), 25)
        city_id = safe_str(data.get('city_id'), 25)
        bank_id = safe_str(data.get('bank_id'), 25) or None
        allot_id = safe_str(data.get('allot_id'), 25)
        if allot_id in ('', '0'):
            allot_id = None
        acc_no = safe_str(data.get('accountno'), 50)
        remarks = safe_str(data.get('remarks'), 255)
        ldated = safe_date_iso(data.get('ldated'))

        if not eid:
            return False, 'Employee is required.'
        if not hid:
            return False, 'Loan/Adv. Type is required.'
        if not lnid:
            return False, 'Loan/Adv. Nature is required.'
        if not ldated:
            return False, 'Valid Dated (DD/MM/YYYY) is required.'
        if not city_id or city_id == '0':
            return False, 'Loan From City is required.'

        p_tot = safe_float(data.get('p_tot_amt'), -1.0, 0.0, 99999999.0)
        if p_tot <= 0:
            return False, 'Total Amount must be greater than 0.'
        p_inst_amt = safe_float(data.get('p_inst_amt'), 0.0, 0.0, 99999999.0)
        p_tot_ins = safe_int(data.get('p_tot_ins'), 0, 0, 999)
        p_left_ins = safe_int(data.get('p_left_ins'), p_tot_ins, 0, 999)
        raw_bal = safe_str(data.get('p_bal_amt'), 20)
        p_bal = safe_float(raw_bal, p_tot, 0.0, 99999999.0) if raw_bal != '' else p_tot
        raw_int = safe_str(data.get('p_interest'), 20)
        p_interest = safe_float(raw_int, 0.0, 0.0, 99999999.0) if raw_int != '' else None
        p_suppress = 1 if str(data.get('p_suppress', '')).lower() in ('1', 'on', 'true', 'yes') else 0

        emp = DB.fetch_one("SELECT fk_ddoid, fk_cityid FROM SAL_Employee_Mst WHERE pk_empid = ?", [eid])
        if not emp:
            return False, 'Invalid Employee selected.'
        head_row = DB.fetch_one("SELECT pk_headid FROM SAL_Head_Mst WHERE pk_headid = ? AND deductiontype IN ('L','A') AND fk_headid IS NULL", [hid])
        if not head_row:
            return False, 'Invalid Loan/Adv. Type selected.'
        int_head = DB.fetch_one("SELECT pk_headid FROM SAL_Head_Mst WHERE fk_headid = ?", [hid])

        uid = safe_str(user_id, 15)
        dt_id = date_id_15()

        if pk_id:
            existing = DB.fetch_one("SELECT pk_lid, fk_headid, fk_lnatureid FROM SAL_LoanTransaction_Mst WHERE pk_lid = ?", [pk_id])
            if not existing:
                return False, 'Loan transaction not found.'
            # Preserve existing loan nature (disabled in live Edit mode)
            keep_lnid = existing['fk_lnatureid'] or lnid
            DB.execute("""
                UPDATE SAL_LoanTransaction_Mst
                SET fk_headid = ?, fk_allotid = ?, fk_empid = ?, fk_lnatureid = ?, fk_ddoid = ?,
                    fk_cityid = ?, accountno = ?, ldated = ?, remarks = ?, fk_bankid = ?,
                    fk_updUserID = ?, fk_updDateID = ?
                WHERE pk_lid = ?
            """, [hid, allot_id, eid, keep_lnid, emp['fk_ddoid'], city_id, acc_no, ldated,
                  remarks, bank_id, uid, dt_id, pk_id])

            existing_p = DB.fetch_one(
                "SELECT fk_headid, ISNULL(cashRecovery, 0) AS cashRecovery FROM SAL_LoanTransaction_Details WHERE fk_lid = ? AND fk_headid = ?",
                [pk_id, existing['fk_headid']],
            )
            if existing_p:
                DB.execute("""
                    UPDATE SAL_LoanTransaction_Details
                    SET fk_headid = ?, lamount = ?, balAmount = ?, noOfInstalments = ?,
                        InstalmentAmount = ?, leftInstalments = ?, interest = ?, suppress = ?,
                        fk_updUserID = ?, fk_updDateID = ?
                    WHERE fk_lid = ? AND fk_headid = ?
                """, [hid, p_tot, p_bal, p_tot_ins, p_inst_amt, p_left_ins, p_interest, p_suppress,
                      uid, dt_id, pk_id, existing['fk_headid']])
            else:
                DB.execute("""
                    INSERT INTO SAL_LoanTransaction_Details
                        (fk_lid, fk_headid, lamount, balAmount, noOfInstalments, InstalmentAmount,
                         leftInstalments, interest, cashRecovery, suppress, fk_updUserID, fk_updDateID)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, 0, ?, ?, ?)
                """, [pk_id, hid, p_tot, p_bal, p_tot_ins, p_inst_amt, p_left_ins, p_interest, p_suppress, uid, dt_id])

            if int_head:
                ihid = int(int_head['pk_headid'])
                i_tot = safe_float(data.get('i_tot_amt'), 0.0, 0.0, 99999999.0)
                i_inst_amt = safe_float(data.get('i_inst_amt'), 0.0, 0.0, 99999999.0)
                i_tot_ins = safe_int(data.get('i_tot_ins'), 0, 0, 999)
                i_left_ins = safe_int(data.get('i_left_ins'), i_tot_ins, 0, 999)
                i_bal = safe_float(data.get('i_bal_amt'), i_tot, 0.0, 99999999.0)
                i_suppress = 1 if str(data.get('i_suppress', '')).lower() in ('1', 'on', 'true', 'yes') else 0
                ex_i = DB.fetch_scalar("SELECT COUNT(*) FROM SAL_LoanTransaction_Details WHERE fk_lid = ? AND fk_headid = ?", [pk_id, ihid]) or 0
                if ex_i:
                    DB.execute("""
                        UPDATE SAL_LoanTransaction_Details
                        SET lamount = ?, balAmount = ?, noOfInstalments = ?, InstalmentAmount = ?,
                            leftInstalments = ?, suppress = ?, fk_updUserID = ?, fk_updDateID = ?
                        WHERE fk_lid = ? AND fk_headid = ?
                    """, [i_tot, i_bal, i_tot_ins, i_inst_amt, i_left_ins, i_suppress, uid, dt_id, pk_id, ihid])
                else:
                    DB.execute("""
                        INSERT INTO SAL_LoanTransaction_Details
                            (fk_lid, fk_headid, lamount, balAmount, noOfInstalments, InstalmentAmount,
                             leftInstalments, interest, cashRecovery, suppress, fk_updUserID, fk_updDateID)
                        VALUES (?, ?, ?, ?, ?, ?, ?, NULL, 0, ?, ?, ?)
                    """, [pk_id, ihid, i_tot, i_bal, i_tot_ins, i_inst_amt, i_left_ins, i_suppress, uid, dt_id])
            return True, 'Record Updated Successfully !'

        new_id = next_prefixed_id('SAL_LoanTransaction_Mst', 'pk_lid', 'LN-')
        DB.execute("""
            INSERT INTO SAL_LoanTransaction_Mst
                (pk_lid, fk_headid, fk_allotid, fk_empid, fk_lnatureid, fk_ddoid, fk_cityid,
                 loancode, accountno, ldated, remarks, fk_bankid,
                 fk_insUserID, fk_updUserID, fk_insDateID, fk_updDateID)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """, [new_id, hid, allot_id, eid, lnid, emp['fk_ddoid'], city_id,
              new_id, acc_no, ldated, remarks, bank_id, uid, uid, dt_id, dt_id])
        DB.execute("""
            INSERT INTO SAL_LoanTransaction_Details
                (fk_lid, fk_headid, lamount, balAmount, noOfInstalments, InstalmentAmount,
                 leftInstalments, interest, cashRecovery, suppress, fk_updUserID, fk_updDateID)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, 0, ?, ?, ?)
        """, [new_id, hid, p_tot, p_bal, p_tot_ins, p_inst_amt, p_left_ins, p_interest, p_suppress, uid, dt_id])

        if int_head:
            ihid = int(int_head['pk_headid'])
            i_tot = safe_float(data.get('i_tot_amt'), 0.0, 0.0, 99999999.0)
            i_inst_amt = safe_float(data.get('i_inst_amt'), 0.0, 0.0, 99999999.0)
            i_tot_ins = safe_int(data.get('i_tot_ins'), 0, 0, 999)
            i_left_ins = safe_int(data.get('i_left_ins'), i_tot_ins, 0, 999)
            i_bal = safe_float(data.get('i_bal_amt'), i_tot, 0.0, 99999999.0)
            i_suppress = 1 if str(data.get('i_suppress', '')).lower() in ('1', 'on', 'true', 'yes') else 0
            DB.execute("""
                INSERT INTO SAL_LoanTransaction_Details
                    (fk_lid, fk_headid, lamount, balAmount, noOfInstalments, InstalmentAmount,
                     leftInstalments, interest, cashRecovery, suppress, fk_updUserID, fk_updDateID)
                VALUES (?, ?, ?, ?, ?, ?, ?, NULL, 0, ?, ?, ?)
            """, [new_id, ihid, i_tot, i_bal, i_tot_ins, i_inst_amt, i_left_ins, i_suppress, uid, dt_id])

        return True, f'Record Saved Successfully ! ({new_id})'

    @staticmethod
    def delete_loan_transaction(pk_id):
        lid = safe_str(pk_id, 25)
        if not lid:
            return False, 'Invalid Loan ID.'
        exists = DB.fetch_scalar("SELECT COUNT(*) FROM SAL_LoanTransaction_Mst WHERE pk_lid = ?", [lid]) or 0
        if not exists:
            return False, 'Loan transaction not found.'
        rec_cnt = DB.fetch_scalar("SELECT COUNT(*) FROM SAL_Loan_Recovery_Details WHERE fk_lid = ?", [lid]) or 0
        sal_cnt = DB.fetch_scalar("SELECT COUNT(*) FROM SAL_SalaryLoan_Details WHERE fk_lid = ?", [lid]) or 0
        if rec_cnt > 0 or sal_cnt > 0:
            return False, 'Cannot delete this loan because recovery or salary deduction records already exist.'
        DB.execute("DELETE FROM SAL_LoanTransaction_Details WHERE fk_lid = ?", [lid])
        DB.execute("DELETE FROM SAL_LoanTransaction_Mst WHERE pk_lid = ?", [lid])
        return True, 'Record Deleted Successfully !'

    @staticmethod
    def get_loans(filters):
        sql = """
            SELECT TOP 100 M.pk_lid AS id, M.loancode, M.accountno, CONVERT(VARCHAR(10), M.ldated, 120) AS ldated,
                   E.empcode, E.empname, ISNULL(H.description,'') AS loan_head, ISNULL(LN.loanNature,'') AS loan_nature,
                   ISNULL(D.lamount,0) AS lamount, ISNULL(D.balAmount,0) AS balAmount,
                   ISNULL(D.noOfInstalments,0) AS noOfInstalments, ISNULL(D.InstalmentAmount,0) AS InstalmentAmount,
                   ISNULL(D.leftInstalments,0) AS leftInstalments, ISNULL(M.remarks,'') AS remarks
            FROM SAL_LoanTransaction_Mst M
            INNER JOIN SAL_Employee_Mst E ON M.fk_empid = E.pk_empid
            LEFT JOIN SAL_LoanTransaction_Details D ON M.pk_lid = D.fk_lid
            LEFT JOIN SAL_Head_Mst H ON M.fk_headid = H.pk_headid
            LEFT JOIN SAL_LoanNature_Mst LN ON M.fk_lnatureid = LN.pk_lnatureid
            WHERE 1=1
        """
        params = []
        if filters.get('emp_code'):
            sql += " AND (E.empcode LIKE ? OR E.empname LIKE ?)"
            like = f"%{safe_str(filters['emp_code'], 60)}%"
            params.extend([like, like])
        if filters.get('ddo_id'):
            sql += " AND M.fk_ddoid = ?"
            params.append(safe_str(filters['ddo_id'], 25))
        sql += " ORDER BY M.ldated DESC, M.pk_lid DESC"
        return DB.fetch_all(sql, params)

    @staticmethod
    def save_loan(data, user_id):
        return HrmsPayrollModel.save_loan_transaction(data, user_id)

    @staticmethod
    def delete_loan(pk_id):
        ok, _ = HrmsPayrollModel.delete_loan_transaction(pk_id)
        return ok

    # Loan/Advance Recovery (SAL_LoanRecovery_Details.aspx)
    @staticmethod
    def search_recovery_employees(filters, page=1, per_page=5):
        page = max(1, safe_int(page, 1))
        per_page = max(1, min(50, safe_int(per_page, 5)))
        where = " WHERE 1=1 "
        params = []
        emp_code = safe_str(filters.get('emp_code'), 25)
        manual_code = safe_str(filters.get('manual_emp_code'), 25)
        emp_name = safe_str(filters.get('emp_name'), 50)
        ddo_id = safe_str(filters.get('ddo_id'), 25)
        loc_id = safe_str(filters.get('loc_id'), 25)
        dept_id = safe_str(filters.get('dept_id'), 25)
        desig_id = safe_str(filters.get('desig_id'), 25)
        nature_id = safe_str(filters.get('nature_id'), 25)
        city_id = safe_str(filters.get('city_id'), 25)
        status = safe_str(filters.get('status'), 20).upper()

        if emp_code:
            where += " AND E.empcode LIKE ? "
            params.append(f"%{emp_code}%")
        if manual_code:
            where += " AND E.manualempcode LIKE ? "
            params.append(f"%{manual_code}%")
        if emp_name:
            where += " AND E.empname LIKE ? "
            params.append(f"%{emp_name}%")
        if ddo_id:
            where += " AND E.fk_ddoid = ? "
            params.append(ddo_id)
        if loc_id:
            where += " AND E.fk_locid = ? "
            params.append(loc_id)
        if dept_id:
            where += " AND E.fk_deptid = ? "
            params.append(dept_id)
        if desig_id:
            where += " AND E.fk_desgid = ? "
            params.append(desig_id)
        if nature_id:
            where += " AND E.fk_natureid = ? "
            params.append(nature_id)
        if city_id:
            where += " AND E.fk_cityid = ? "
            params.append(city_id)
        if status == 'TRANSFERD':
            where += " AND ISNULL(E.employeeleftstatus, 'N') = 'T' "
        elif status == 'SUSPENDED':
            where += " AND ISNULL(E.stopsalary, 'N') = 'Y' "

        total = DB.fetch_scalar(f"SELECT COUNT(*) FROM SAL_Employee_Mst E {where}", params) or 0
        offset = (page - 1) * per_page
        rows = DB.fetch_all(f"""
            SELECT E.pk_empid AS id,
                   ISNULL(E.empcode, '') AS empcode,
                   ISNULL(E.manualempcode, '') AS manualempcode,
                   ISNULL(E.empname, '') AS empname,
                   ISNULL(E.fk_ddoid, '') AS ddo_id,
                   ISNULL(DDO.Description, '') AS ddo_name,
                   ISNULL(D.designation, '') AS designation,
                   ISNULL(N.nature, '') AS nature_type,
                   CASE WHEN EO.dateofbirth IS NOT NULL THEN CONVERT(VARCHAR(10), EO.dateofbirth, 103) ELSE '' END AS dob_dmy
            FROM SAL_Employee_Mst E
            LEFT JOIN SAL_EmployeeOther_Details EO ON E.pk_empid = EO.fk_empid
            LEFT JOIN DDO_Mst DDO ON E.fk_ddoid = DDO.pk_ddoid
            LEFT JOIN SAL_Designation_Mst D ON E.fk_desgid = D.pk_desgid
            LEFT JOIN SAL_Nature_Mst N ON E.fk_natureid = N.pk_natureid
            {where}
            ORDER BY E.empname, E.empcode
            OFFSET ? ROWS FETCH NEXT ? ROWS ONLY
        """, params + [offset, per_page])
        return rows, int(total)

    @staticmethod
    def get_recovery_emp_context(emp_id):
        eid = safe_str(emp_id, 25)
        if not eid:
            return None
        emp = DB.fetch_one("""
            SELECT E.pk_empid AS id,
                   ISNULL(E.empcode, '') AS empcode,
                   ISNULL(E.empname, '') AS empname,
                   ISNULL(E.fk_ddoid, '') AS ddo_id,
                   ISNULL(D.designation, '') AS designation
            FROM SAL_Employee_Mst E
            LEFT JOIN SAL_Designation_Mst D ON E.fk_desgid = D.pk_desgid
            WHERE E.pk_empid = ?
        """, [eid])
        if not emp:
            return None
        loans = DB.fetch_all("""
            SELECT M.pk_lid AS id,
                   ISNULL(NULLIF(LTRIM(RTRIM(H.shortdesc)), ''), ISNULL(H.description, ''))
                     + ' | ' + CONVERT(VARCHAR(10), M.ldated, 103) AS label,
                   CONVERT(VARCHAR(10), M.ldated, 103) AS ldated_dmy,
                   ISNULL(M.accountno, '') AS accountno,
                   ISNULL(NULLIF(LTRIM(RTRIM(O.orderno)), ''), '') AS order_no
            FROM SAL_LoanTransaction_Mst M
            LEFT JOIN SAL_Head_Mst H ON M.fk_headid = H.pk_headid
            LEFT JOIN SAL_LoanOrder_Mst O ON M.fk_loanorderid = O.pk_loanorderid
            WHERE M.fk_empid = ?
            ORDER BY H.shortdesc, M.ldated DESC, M.pk_lid DESC
        """, [eid])
        emp['loans'] = loans
        return emp

    @staticmethod
    def get_recovery_loan_heads(pk_lid):
        lid = safe_str(pk_lid, 25)
        if not lid:
            return None
        mst = DB.fetch_one("""
            SELECT M.pk_lid AS id,
                   CONVERT(VARCHAR(10), M.ldated, 103) AS ldated_dmy,
                   ISNULL(M.accountno, '') AS accountno,
                   ISNULL(NULLIF(LTRIM(RTRIM(O.orderno)), ''), '') AS order_no
            FROM SAL_LoanTransaction_Mst M
            LEFT JOIN SAL_LoanOrder_Mst O ON M.fk_loanorderid = O.pk_loanorderid
            WHERE M.pk_lid = ?
        """, [lid])
        if not mst:
            return None
        heads = DB.fetch_all("""
            SELECT D.fk_headid AS id,
                   ISNULL(NULLIF(LTRIM(RTRIM(H.shortdesc)), ''), ISNULL(H.description, '')) AS name
            FROM SAL_LoanTransaction_Details D
            LEFT JOIN SAL_Head_Mst H ON D.fk_headid = H.pk_headid
            WHERE D.fk_lid = ?
            ORDER BY ISNULL(NULLIF(LTRIM(RTRIM(H.shortdesc)), ''), ISNULL(H.description, ''))
        """, [lid])
        mst['heads'] = heads
        return mst

    @staticmethod
    def get_recovery_head_summary(pk_lid, head_id):
        lid = safe_str(pk_lid, 25)
        hid = safe_int(head_id, 0)
        if not (lid and hid):
            return None
        dtl = DB.fetch_one("""
            SELECT ISNULL(lamount, 0) AS lamount,
                   ISNULL(balAmount, 0) AS balAmount,
                   ISNULL(InstalmentAmount, 0) AS InstalmentAmount,
                   ISNULL(cashRecovery, 0) AS cashRecovery
            FROM SAL_LoanTransaction_Details
            WHERE fk_lid = ? AND fk_headid = ?
        """, [lid, hid])
        if not dtl:
            return None
        prev_rec = DB.fetch_scalar(
            "SELECT ISNULL(SUM(amount), 0) FROM SAL_Loan_Recovery_Details WHERE fk_lid = ? AND fk_headid = ?",
            [lid, hid],
        ) or 0
        pre_val = max(float(prev_rec), float(dtl['cashRecovery'] or 0))
        return {
            'loan_amount': f"{float(dtl['lamount'] or 0):.2f}",
            'bal_amount': f"{float(dtl['balAmount'] or 0):.2f}",
            'ins_amount': f"{float(dtl['InstalmentAmount'] or 0):.2f}",
            'pre_recovery': f"{pre_val:.2f}",
        }

    @staticmethod
    def get_emp_recoveries_paginated(emp_id, page=1, per_page=10):
        eid = safe_str(emp_id, 25)
        if not eid:
            return [], 0
        page = max(1, safe_int(page, 1))
        per_page = max(1, min(100, safe_int(per_page, 10)))
        total = DB.fetch_scalar("SELECT COUNT(*) FROM SAL_Loan_Recovery_Details WHERE fk_empid = ?", [eid]) or 0
        offset = (page - 1) * per_page
        items = DB.fetch_all("""
            SELECT R.pk_recoveryid AS id,
                   R.fk_lid AS loan_id,
                   R.fk_headid AS head_id,
                   ISNULL(NULLIF(LTRIM(RTRIM(H.shortdesc)), ''), ISNULL(H.description, '')) AS loan_type,
                   R.fk_monthId AS month_id,
                   ISNULL(MO.descriptiion, CAST(R.fk_monthId AS VARCHAR(10))) AS month_name,
                   R.fk_yearId AS year_id,
                   CONVERT(VARCHAR(10), R.dated, 103) AS dated_dmy,
                   ISNULL(R.lamount, 0) AS lamount,
                   ISNULL(R.amount, 0) AS paid_amount,
                   ISNULL(R.balAmount, 0) AS balAmount,
                   ISNULL(R.InstalmentAmount, 0) AS InstalmentAmount,
                   ISNULL(R.remarks, '') AS remarks
            FROM SAL_Loan_Recovery_Details R
            LEFT JOIN SAL_Head_Mst H ON R.fk_headid = H.pk_headid
            LEFT JOIN Month_Mst MO ON R.fk_monthId = MO.pk_MonthId
            WHERE R.fk_empid = ?
            ORDER BY R.dated DESC, R.pk_recoveryid DESC
            OFFSET ? ROWS FETCH NEXT ? ROWS ONLY
        """, [eid, offset, per_page])
        return items, int(total)

    @staticmethod
    def get_recovery_detail(rec_id):
        rid = safe_int(rec_id, 0)
        if not rid:
            return None
        row = DB.fetch_one("""
            SELECT R.pk_recoveryid AS id,
                   R.fk_empid AS emp_id,
                   R.fk_monthId AS month_id,
                   R.fk_yearId AS year_id,
                   R.fk_lid AS loan_id,
                   R.fk_headid AS head_id,
                   CONVERT(VARCHAR(10), R.dated, 103) AS dated_dmy,
                   ISNULL(R.amount, 0) AS paid_amount,
                   ISNULL(R.lamount, 0) AS lamount,
                   ISNULL(R.balAmount, 0) AS balAmount,
                   ISNULL(R.InstalmentAmount, 0) AS InstalmentAmount,
                   ISNULL(R.remarks, '') AS remarks,
                   ISNULL(E.empcode, '') AS empcode,
                   ISNULL(E.empname, '') AS empname,
                   ISNULL(E.fk_ddoid, '') AS ddo_id,
                   ISNULL(D.designation, '') AS designation,
                   CONVERT(VARCHAR(10), M.ldated, 103) AS loan_date_dmy,
                   ISNULL(M.accountno, '') AS accountno,
                   ISNULL(NULLIF(LTRIM(RTRIM(O.orderno)), ''), '') AS order_no
            FROM SAL_Loan_Recovery_Details R
            INNER JOIN SAL_Employee_Mst E ON R.fk_empid = E.pk_empid
            LEFT JOIN SAL_Designation_Mst D ON E.fk_desgid = D.pk_desgid
            LEFT JOIN SAL_LoanTransaction_Mst M ON R.fk_lid = M.pk_lid
            LEFT JOIN SAL_LoanOrder_Mst O ON M.fk_loanorderid = O.pk_loanorderid
            WHERE R.pk_recoveryid = ?
        """, [rid])
        if not row:
            return None
        prev_other = DB.fetch_scalar(
            "SELECT ISNULL(SUM(amount), 0) FROM SAL_Loan_Recovery_Details WHERE fk_lid = ? AND fk_headid = ? AND pk_recoveryid <> ?",
            [row['loan_id'], row['head_id'], rid],
        ) or 0
        row['loan_amount_fmt'] = f"{float(row['lamount'] or 0):.2f}"
        row['bal_amount_fmt'] = f"{float(row['balAmount'] or 0):.2f}"
        row['ins_amount_fmt'] = f"{float(row['InstalmentAmount'] or 0):.2f}"
        row['paid_amount_fmt'] = f"{float(row['paid_amount'] or 0):.2f}"
        row['pre_recovery_fmt'] = f"{float(prev_other):.2f}"
        return row

    @staticmethod
    def save_loan_recovery(data, user_id):
        pk_id = safe_int(data.get('pk_id'), 0)
        eid = safe_str(data.get('emp_id'), 25)
        lid = safe_str(data.get('loan_id'), 25)
        hid = safe_int(data.get('head_id') or data.get('head_id_hidden'), 0)
        month_id = safe_int(data.get('month_id'), 0, 1, 12)
        year_id = safe_int(data.get('year_id'), 0, 1900, 2100)
        dated = safe_date_iso(data.get('dated'))
        paid = safe_float(data.get('paid_amount'), -1.0, 0.0, 99999999.0)
        remarks = safe_str(data.get('remarks'), 255)

        if not eid:
            return False, 'Employee is required.'
        if not lid:
            return False, 'Loan/Adv. Type is required.'
        if not month_id:
            return False, 'Month is required.'
        if not year_id:
            return False, 'Year is required.'
        if not dated:
            return False, 'Valid recovery Dated (DD/MM/YYYY) is required.'
        if not hid:
            return False, 'Loan/Adv. head is required.'
        if paid <= 0:
            return False, 'Paid Amount must be greater than 0.'

        dtl = DB.fetch_one("""
            SELECT ISNULL(lamount, 0) AS lamount,
                   ISNULL(balAmount, 0) AS balAmount,
                   ISNULL(InstalmentAmount, 0) AS InstalmentAmount,
                   ISNULL(cashRecovery, 0) AS cashRecovery,
                   ISNULL(leftInstalments, 0) AS leftInstalments
            FROM SAL_LoanTransaction_Details
            WHERE fk_lid = ? AND fk_headid = ?
        """, [lid, hid])
        if not dtl:
            return False, 'Selected Loan/Adv. detail record not found.'

        cur_bal = float(dtl['balAmount'] or 0)
        cur_cash = float(dtl['cashRecovery'] or 0)
        lamt = float(dtl['lamount'] or 0)
        inst_amt = float(dtl['InstalmentAmount'] or 0)
        uid = safe_str(user_id, 15)
        dt_id = date_id_15()

        if pk_id:
            existing = DB.fetch_one(
                "SELECT pk_recoveryid, fk_lid, fk_headid, ISNULL(amount, 0) AS amount FROM SAL_Loan_Recovery_Details WHERE pk_recoveryid = ?",
                [pk_id],
            )
            if not existing:
                return False, 'Recovery record not found.'
            old_amt = float(existing['amount'] or 0)
            delta = paid - old_amt
            if delta > cur_bal + 0.005:
                return False, f'Paid Amount exceeds remaining balance ({cur_bal + old_amt:.2f}).'
            new_bal = max(0.0, round(cur_bal - delta, 2))
            new_cash = max(0.0, round(cur_cash + delta, 2))
            DB.execute("""
                UPDATE SAL_Loan_Recovery_Details
                SET fk_monthId = ?, fk_yearId = ?, dated = ?, amount = ?, remarks = ?
                WHERE pk_recoveryid = ?
            """, [month_id, year_id, dated, paid, remarks, pk_id])
            DB.execute("""
                UPDATE SAL_LoanTransaction_Details
                SET balAmount = ?, cashRecovery = ?,
                    leftInstalments = CASE WHEN ? <= 0 THEN 0 ELSE leftInstalments END,
                    fk_updUserID = ?, fk_updDateID = ?
                WHERE fk_lid = ? AND fk_headid = ?
            """, [new_bal, new_cash, new_bal, uid, dt_id, existing['fk_lid'], existing['fk_headid']])
            return True, 'Record Updated Successfully !'

        if paid > cur_bal + 0.005:
            return False, f'Paid Amount ({paid:.2f}) cannot exceed Balance Amount ({cur_bal:.2f}).'

        fin_id = HrmsPayrollModel.get_active_fin_id()
        new_bal = max(0.0, round(cur_bal - paid, 2))
        new_cash = round(cur_cash + paid, 2)
        DB.execute("""
            INSERT INTO SAL_Loan_Recovery_Details
                (fk_empid, fk_monthId, fk_yearId, fk_finid, fk_lid, fk_headid,
                 dated, amount, lamount, balAmount, InstalmentAmount, remarks)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """, [eid, month_id, year_id, fin_id, lid, hid, dated, paid, lamt, cur_bal, inst_amt, remarks])
        DB.execute("""
            UPDATE SAL_LoanTransaction_Details
            SET balAmount = ?, cashRecovery = ?,
                leftInstalments = CASE WHEN ? <= 0 THEN 0 ELSE leftInstalments END,
                fk_updUserID = ?, fk_updDateID = ?
            WHERE fk_lid = ? AND fk_headid = ?
        """, [new_bal, new_cash, new_bal, uid, dt_id, lid, hid])
        return True, 'Record Saved Successfully !'

    @staticmethod
    def delete_loan_recovery(rec_id, user_id):
        rid = safe_int(rec_id, 0)
        if not rid:
            return False, 'Invalid Recovery ID.'
        existing = DB.fetch_one(
            "SELECT pk_recoveryid, fk_lid, fk_headid, ISNULL(amount, 0) AS amount FROM SAL_Loan_Recovery_Details WHERE pk_recoveryid = ?",
            [rid],
        )
        if not existing:
            return False, 'Recovery record not found.'
        old_amt = float(existing['amount'] or 0)
        dtl = DB.fetch_one(
            "SELECT ISNULL(lamount, 0) AS lamount, ISNULL(balAmount, 0) AS balAmount, ISNULL(cashRecovery, 0) AS cashRecovery "
            "FROM SAL_LoanTransaction_Details WHERE fk_lid = ? AND fk_headid = ?",
            [existing['fk_lid'], existing['fk_headid']],
        )
        DB.execute("DELETE FROM SAL_Loan_Recovery_Details WHERE pk_recoveryid = ?", [rid])
        if dtl:
            restored_bal = min(float(dtl['lamount'] or 0), round(float(dtl['balAmount'] or 0) + old_amt, 2))
            restored_cash = max(0.0, round(float(dtl['cashRecovery'] or 0) - old_amt, 2))
            DB.execute("""
                UPDATE SAL_LoanTransaction_Details
                SET balAmount = ?, cashRecovery = ?, fk_updUserID = ?, fk_updDateID = ?
                WHERE fk_lid = ? AND fk_headid = ?
            """, [restored_bal, restored_cash, safe_str(user_id, 15), date_id_15(), existing['fk_lid'], existing['fk_headid']])
        return True, 'Record Deleted Successfully !'

    @staticmethod
    def get_loan_recoveries(filters):
        sql = """
            SELECT TOP 100 R.pk_recoveryid AS id, E.empcode, E.empname, ISNULL(H.description,'') AS loan_head,
                   R.fk_monthId, R.fk_yearId, CONVERT(VARCHAR(10), R.dated, 120) AS dated,
                   R.amount, R.lamount, R.balAmount, ISNULL(R.remarks,'') AS remarks
            FROM SAL_Loan_Recovery_Details R
            INNER JOIN SAL_Employee_Mst E ON R.fk_empid = E.pk_empid
            LEFT JOIN SAL_Head_Mst H ON R.fk_headid = H.pk_headid
            WHERE 1=1
        """
        params = []
        if filters.get('emp_code'):
            sql += " AND (E.empcode LIKE ? OR E.empname LIKE ?)"
            like = f"%{safe_str(filters['emp_code'], 60)}%"
            params.extend([like, like])
        sql += " ORDER BY R.dated DESC, R.pk_recoveryid DESC"
        return DB.fetch_all(sql, params)

    # Insurance Transaction (SAL_InsuranceTransaction_Details.aspx)
    @staticmethod
    def get_insurance_heads():
        return DB.fetch_all("""
            SELECT pk_headid AS id,
                   ISNULL(NULLIF(LTRIM(RTRIM(shortdesc)), ''), description) AS name,
                   ISNULL(description, '') AS description
            FROM SAL_Head_Mst
            WHERE deductiontype = 'I'
            ORDER BY pk_headid
        """)

    @staticmethod
    def get_insurance_emp_context(emp_id):
        eid = safe_str(emp_id, 25)
        if not eid:
            return None
        emp = DB.fetch_one("""
            SELECT E.pk_empid AS id,
                   ISNULL(E.empcode, '') AS empcode,
                   ISNULL(E.empname, '') AS empname,
                   ISNULL(D.designation, '') AS designation,
                   ISNULL(DP.description, '') AS department,
                   ISNULL(E.fk_ddoid, '') AS ddo_id,
                   CASE WHEN EO.dateofretirement IS NOT NULL THEN CONVERT(VARCHAR(10), EO.dateofretirement, 103) ELSE '' END AS dor_dmy
            FROM SAL_Employee_Mst E
            LEFT JOIN SAL_EmployeeOther_Details EO ON E.pk_empid = EO.fk_empid
            LEFT JOIN SAL_Designation_Mst D ON E.fk_desgid = D.pk_desgid
            LEFT JOIN Department_Mst DP ON E.fk_deptid = DP.pk_deptid
            WHERE E.pk_empid = ?
        """, [eid])
        if not emp:
            return None
        now = datetime.now()
        try:
            plus30 = now.replace(year=now.year + 30).strftime('%d/%m/%Y')
        except ValueError:
            plus30 = now.replace(year=now.year + 30, day=28).strftime('%d/%m/%Y')
        emp['today_dmy'] = now.strftime('%d/%m/%Y')
        emp['default_last_date_dmy'] = emp['dor_dmy'] or plus30
        return emp

    @staticmethod
    def get_employee_insurances_paginated(emp_id, page=1, per_page=10):
        eid = safe_str(emp_id, 25)
        if not eid:
            return [], 0
        page = max(1, safe_int(page, 1))
        per_page = max(1, min(100, safe_int(per_page, 10)))
        total = DB.fetch_scalar("SELECT COUNT(*) FROM SAL_InsuranceTransaction_Details WHERE fk_empid = ?", [eid]) or 0
        offset = (page - 1) * per_page
        items = DB.fetch_all("""
            SELECT I.pk_insid AS id,
                   I.fk_headid AS head_id,
                   ISNULL(NULLIF(LTRIM(RTRIM(H.shortdesc)), ''), ISNULL(H.description, '')) AS ins_name,
                   ISNULL(I.manualInscode, I.inscode) AS policy_no,
                   ISNULL(I.monthlyInstalment, 0) AS monthly_inst,
                   CONVERT(VARCHAR(10), I.dated, 103) AS dated_dmy,
                   CAST(ISNULL(I.suppress, 0) AS INT) AS suppress
            FROM SAL_InsuranceTransaction_Details I
            LEFT JOIN SAL_Head_Mst H ON I.fk_headid = H.pk_headid
            WHERE I.fk_empid = ?
            ORDER BY I.dated ASC, I.pk_insid ASC
            OFFSET ? ROWS FETCH NEXT ? ROWS ONLY
        """, [eid, offset, per_page])
        return items, int(total)

    @staticmethod
    def get_insurance_detail(pk_insid):
        iid = safe_str(pk_insid, 25)
        if not iid:
            return None
        row = DB.fetch_one("""
            SELECT I.pk_insid AS id,
                   I.fk_empid AS emp_id,
                   I.fk_headid AS head_id,
                   ISNULL(I.manualInscode, I.inscode) AS policy_no,
                   CONVERT(VARCHAR(10), I.dated, 103) AS dated_dmy,
                   CONVERT(VARCHAR(10), I.LastInsDate, 103) AS last_date_dmy,
                   ISNULL(I.InsuranceDetails, '') AS details,
                   ISNULL(I.monthlyInstalment, 0) AS monthly_inst,
                   ISNULL(I.totalcontribution, 0) AS total_contrib,
                   ISNULL(I.TotInstalment, 0) AS tot_inst,
                   CAST(ISNULL(I.suppress, 0) AS INT) AS suppress,
                   ISNULL(NULLIF(LTRIM(RTRIM(I.effecttype)), ''), 'M') AS effect_type,
                   ISNULL(I.remarks, '') AS remarks,
                   ISNULL(E.empname, '') AS empname,
                   ISNULL(E.empcode, '') AS empcode,
                   ISNULL(D.designation, '') AS designation,
                   ISNULL(DP.description, '') AS department
            FROM SAL_InsuranceTransaction_Details I
            INNER JOIN SAL_Employee_Mst E ON I.fk_empid = E.pk_empid
            LEFT JOIN SAL_Designation_Mst D ON E.fk_desgid = D.pk_desgid
            LEFT JOIN Department_Mst DP ON E.fk_deptid = DP.pk_deptid
            WHERE I.pk_insid = ?
        """, [iid])
        if not row:
            return None
        mi = float(row['monthly_inst'] or 0)
        tc = float(row['total_contrib'] or 0)
        row['monthly_inst_fmt'] = str(int(mi)) if mi.is_integer() else f"{mi:.2f}"
        row['total_contrib_fmt'] = str(int(tc)) if tc.is_integer() else f"{tc:.2f}"
        row['suppress'] = bool(row['suppress'])
        return row

    @staticmethod
    def get_insurances(filters):
        sql = """
            SELECT TOP 100 I.pk_insid AS id, E.empcode, E.empname, ISNULL(H.description,'') AS ins_name,
                   I.inscode, I.manualInscode, CONVERT(VARCHAR(10), I.dated, 120) AS dated,
                   CONVERT(VARCHAR(10), I.LastInsDate, 120) AS last_date,
                   I.monthlyInstalment, I.totalcontribution, ISNULL(I.suppress,0) AS suppress, ISNULL(I.remarks,'') AS remarks
            FROM SAL_InsuranceTransaction_Details I
            INNER JOIN SAL_Employee_Mst E ON I.fk_empid = E.pk_empid
            LEFT JOIN SAL_Head_Mst H ON I.fk_headid = H.pk_headid
            WHERE 1=1
        """
        params = []
        if filters.get('emp_code'):
            sql += " AND (E.empcode LIKE ? OR E.empname LIKE ?)"
            like = f"%{safe_str(filters['emp_code'], 60)}%"
            params.extend([like, like])
        sql += " ORDER BY I.dated DESC, I.pk_insid DESC"
        return DB.fetch_all(sql, params)

    @staticmethod
    def save_insurance(data, user_id):
        pk_id = safe_str(data.get('pk_id'), 25)
        eid = safe_str(data.get('emp_id'), 25)
        hid = safe_int(data.get('head_id') or data.get('head_id_hidden'), 0)
        policy = safe_str(data.get('policy_no'), 15)
        inst = safe_float(data.get('monthly_inst'), -1.0, 0.0, 999999.0)
        tot = safe_float(data.get('total_contrib'), 0.0, 0.0, 99999999.0)
        dt = safe_date_iso(data.get('dated'))
        ldt = safe_date_iso(data.get('last_date'))
        details = safe_str(data.get('details'), 255)
        remarks = safe_str(data.get('remarks'), 255)
        suppress = 1 if str(data.get('suppress', '')).lower() in ('1', 'on', 'true', 'yes') else 0
        eff = safe_str(data.get('effect_type'), 1).upper()
        if eff not in ('M', 'Q', 'H', 'Y'):
            eff = 'M'

        if not eid:
            return False, 'Employee is required.'
        if not dt:
            return False, 'Valid Dated (DD/MM/YYYY) is required.'
        if not hid:
            return False, 'Insurance Name is required.'
        if not policy:
            return False, 'Policy Number is required.'
        if inst <= 0:
            return False, 'Monthly Installment must be greater than 0.'
        if not ldt:
            return False, 'Valid Last Insurance Date (DD/MM/YYYY) is required.'

        head_ok = DB.fetch_scalar("SELECT COUNT(*) FROM SAL_Head_Mst WHERE pk_headid = ? AND deductiontype = 'I'", [hid]) or 0
        if not head_ok:
            return False, 'Invalid Insurance Name selected.'
        emp = DB.fetch_one("SELECT fk_ddoid FROM SAL_Employee_Mst WHERE pk_empid = ?", [eid])
        if not emp:
            return False, 'Invalid Employee selected.'

        uid = safe_str(user_id, 15)
        dt_id = date_id_15()

        if pk_id:
            ex = DB.fetch_one("SELECT pk_insid FROM SAL_InsuranceTransaction_Details WHERE pk_insid = ?", [pk_id])
            if not ex:
                return False, 'Insurance record not found.'
            DB.execute("""
                UPDATE SAL_InsuranceTransaction_Details
                SET fk_headid = ?, fk_empid = ?, fk_ddoid = ?, manualInscode = ?, dated = ?,
                    LastInsDate = ?, InsuranceDetails = ?, monthlyInstalment = ?, totalcontribution = ?,
                    suppress = ?, effecttype = ?, remarks = ?, fk_updUserID = ?, fk_updDateID = ?
                WHERE pk_insid = ?
            """, [hid, eid, emp['fk_ddoid'], policy, dt, ldt, details, inst, tot,
                  suppress, eff, remarks, uid, dt_id, pk_id])
            return True, 'Record Updated Successfully !'

        new_id = next_prefixed_id('SAL_InsuranceTransaction_Details', 'pk_insid', 'IN-')
        DB.execute("""
            INSERT INTO SAL_InsuranceTransaction_Details
                (pk_insid, fk_headid, fk_empid, fk_ddoid, inscode, manualInscode, dated, LastInsDate,
                 InsuranceDetails, monthlyInstalment, totalcontribution, TotInstalment, suppress, effecttype, remarks,
                 fk_insUserID, fk_updUserID, fk_insDateID, fk_updDateID)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 0, ?, ?, ?, ?, ?, ?, ?)
        """, [new_id, hid, eid, emp['fk_ddoid'], new_id, policy, dt, ldt,
              details, inst, tot, suppress, eff, remarks, uid, uid, dt_id, dt_id])
        return True, f'Record Saved Successfully ! ({new_id})'

    @staticmethod
    def delete_insurance(pk_id):
        iid = safe_str(pk_id, 25)
        if not iid:
            return False, 'Invalid Insurance ID.'
        exists = DB.fetch_scalar("SELECT COUNT(*) FROM SAL_InsuranceTransaction_Details WHERE pk_insid = ?", [iid]) or 0
        if not exists:
            return False, 'Insurance record not found.'
        sal_cnt = DB.fetch_scalar("SELECT COUNT(*) FROM SAL_SalaryInsurance_Details WHERE fk_insid = ?", [iid]) or 0
        if sal_cnt > 0:
            return False, 'Cannot delete this insurance policy because salary deduction records already exist.'
        DB.execute("DELETE FROM SAL_InsuranceTransaction_Details WHERE pk_insid = ?", [iid])
        return True, 'Record Deleted Successfully !'

    # Employee Attendance (SAL_Employee_Attendance.aspx) & Adjustment (SAL_Attendance_Details)
    @staticmethod
    def get_attendance_buckets(filters):
        now = datetime.now()
        month = safe_int(filters.get('month'), now.month, 1, 12)
        year = safe_int(filters.get('year'), now.year, 1985, 2100)
        sal_no = safe_int(filters.get('salary_no'), 1, 1, 5)
        sal_type = safe_str(filters.get('salary_type'), 2).upper()
        if sal_type not in ('R', 'S'):
            sal_type = 'R'

        emp_where = ["ISNULL(E.employeeleftstatus, 'N') = 'N'"]
        emp_params = []
        if sal_type == 'S':
            emp_where.append("ISNULL(E.stopsalary, 0) = 1")
        else:
            emp_where.append("ISNULL(E.stopsalary, 0) = 0")

        if filters.get('emp_code'):
            emp_where.append("E.empcode LIKE ?")
            emp_params.append(f"%{safe_str(filters['emp_code'], 25)}%")
        if filters.get('manual_emp_code'):
            emp_where.append("E.manualempcode LIKE ?")
            emp_params.append(f"%{safe_str(filters['manual_emp_code'], 50)}%")
        if filters.get('emp_name'):
            emp_where.append("E.empname LIKE ?")
            emp_params.append(f"%{safe_str(filters['emp_name'], 100)}%")
        if filters.get('controlling_id'):
            emp_where.append("E.fk_controllingid = ?")
            emp_params.append(safe_str(filters['controlling_id'], 25))
        if filters.get('loc_id'):
            emp_where.append("E.fk_locid = ?")
            emp_params.append(safe_str(filters['loc_id'], 25))
        if filters.get('ddo_id'):
            emp_where.append("E.fk_ddoid = ?")
            emp_params.append(safe_str(filters['ddo_id'], 25))
        if filters.get('desig_id'):
            emp_where.append("E.fk_desgid = ?")
            emp_params.append(safe_str(filters['desig_id'], 25))
        if filters.get('dept_id'):
            emp_where.append("E.fk_deptid = ?")
            emp_params.append(safe_str(filters['dept_id'], 25))
        if filters.get('nature_id'):
            emp_where.append("E.fk_natureid = ?")
            emp_params.append(safe_str(filters['nature_id'], 25))
        if filters.get('fund_id'):
            emp_where.append("E.fk_fundid = ?")
            emp_params.append(safe_str(filters['fund_id'], 25))
        if filters.get('scheme_group_id'):
            sg = safe_int(filters['scheme_group_id'], 0)
            if sg:
                emp_where.append("(TRY_CAST(E.fk_SubGroupId AS INT) = ? OR EXISTS (SELECT 1 FROM Acct_HeadCode AH WHERE AH.Pk_ANC = E.fk_anc AND AH.fk_SchemeGroupId = ?))")
                emp_params.extend([sg, sg])
        if filters.get('scheme_code_id'):
            sc = safe_int(filters['scheme_code_id'], 0)
            if sc:
                emp_where.append("E.fk_anc = ?")
                emp_params.append(sc)
        if filters.get('fund_id2'):
            emp_where.append("E.fk_cfundid = ?")
            emp_params.append(safe_str(filters['fund_id2'], 25))
        if filters.get('scheme_group_id2'):
            sg2 = safe_int(filters['scheme_group_id2'], 0)
            if sg2:
                emp_where.append("(TRY_CAST(E.fk_cSubGroupId AS INT) = ? OR EXISTS (SELECT 1 FROM Acct_HeadCode AH2 WHERE AH2.Pk_ANC = E.fk_anc_child AND AH2.fk_SchemeGroupId = ?))")
                emp_params.extend([sg2, sg2])
        if filters.get('scheme_code_id2'):
            sc2 = safe_int(filters['scheme_code_id2'], 0)
            if sc2:
                emp_where.append("E.fk_anc_child = ?")
                emp_params.append(sc2)

        w_sql = " AND ".join(emp_where)

        not_marked = DB.fetch_all(f"""
            SELECT TOP 500 E.pk_empid AS id,
                   E.pk_empid AS emp_id,
                   ISNULL(E.empcode, '') AS empcode,
                   ISNULL(E.empname, '') AS empname,
                   ISNULL(L.locname, '') AS location,
                   ISNULL(DP.description, '') AS department,
                   ISNULL(D.designation, '') AS designation,
                   ISNULL(ST.saltype, 'Seventh Pay Scale') AS salary_type
            FROM SAL_Employee_Mst E
            LEFT JOIN Location_Mst L ON E.fk_locid = L.pk_locid
            LEFT JOIN Department_Mst DP ON E.fk_deptid = DP.pk_deptid
            LEFT JOIN SAL_Designation_Mst D ON E.fk_desgid = D.pk_desgid
            LEFT JOIN SAL_SalaryType_Mst ST ON E.fk_saltypeid = ST.pk_saltypeid
            WHERE {w_sql}
              AND NOT EXISTS (
                  SELECT 1 FROM SAL_Attendance_Details A
                  WHERE A.fk_empid = E.pk_empid
                    AND A.fk_monthId = ?
                    AND A.fk_yearId = ?
                    AND ISNULL(A.salaryno, 1) = ?
              )
            ORDER BY E.empcode, E.empname
        """, emp_params + [month, year, sal_no])

        marked = DB.fetch_all(f"""
            SELECT TOP 500 A.pk_attenid AS id,
                   E.pk_empid AS emp_id,
                   ISNULL(E.empcode, '') AS empcode,
                   ISNULL(E.empname, '') AS empname,
                   ISNULL(L.locname, '') AS location,
                   ISNULL(DP.description, '') AS department,
                   ISNULL(D.designation, '') AS designation,
                   ISNULL(ST.saltype, 'Seventh Pay Scale') AS salary_type
            FROM SAL_Attendance_Details A
            INNER JOIN SAL_Employee_Mst E ON A.fk_empid = E.pk_empid
            LEFT JOIN Location_Mst L ON COALESCE(A.fk_locid, E.fk_locid) = L.pk_locid
            LEFT JOIN Department_Mst DP ON COALESCE(A.fk_deptid, E.fk_deptid) = DP.pk_deptid
            LEFT JOIN SAL_Designation_Mst D ON COALESCE(A.fk_desgid, E.fk_desgid) = D.pk_desgid
            LEFT JOIN SAL_SalaryType_Mst ST ON COALESCE(A.fk_saltypeid, E.fk_saltypeid) = ST.pk_saltypeid
            WHERE {w_sql}
              AND A.fk_monthId = ?
              AND A.fk_yearId = ?
              AND ISNULL(A.salaryno, 1) = ?
              AND ISNULL(A.processed, 0) = 0
            ORDER BY E.empcode, E.empname
        """, emp_params + [month, year, sal_no])

        locked = DB.fetch_all(f"""
            SELECT TOP 500 A.pk_attenid AS id,
                   E.pk_empid AS emp_id,
                   ISNULL(E.empcode, '') AS empcode,
                   ISNULL(E.empname, '') AS empname,
                   ISNULL(L.locname, '') AS location,
                   ISNULL(DP.description, '') AS department,
                   ISNULL(D.designation, '') AS designation,
                   ISNULL(ST.saltype, 'Seventh Pay Scale') AS salary_type
            FROM SAL_Attendance_Details A
            INNER JOIN SAL_Employee_Mst E ON A.fk_empid = E.pk_empid
            LEFT JOIN Location_Mst L ON COALESCE(A.fk_locid, E.fk_locid) = L.pk_locid
            LEFT JOIN Department_Mst DP ON COALESCE(A.fk_deptid, E.fk_deptid) = DP.pk_deptid
            LEFT JOIN SAL_Designation_Mst D ON COALESCE(A.fk_desgid, E.fk_desgid) = D.pk_desgid
            LEFT JOIN SAL_SalaryType_Mst ST ON COALESCE(A.fk_saltypeid, E.fk_saltypeid) = ST.pk_saltypeid
            WHERE {w_sql}
              AND A.fk_monthId = ?
              AND A.fk_yearId = ?
              AND ISNULL(A.salaryno, 1) = ?
              AND ISNULL(A.processed, 0) = 1
            ORDER BY E.empcode, E.empname
        """, emp_params + [month, year, sal_no])

        return not_marked, marked, locked, month, year

    @staticmethod
    def process_emp_attendance(emp_ids, month, year, salary_no, salary_type, user_id):
        import calendar
        clean_ids = [safe_str(x, 25) for x in (emp_ids or []) if safe_str(x, 25)]
        if not clean_ids:
            return 0, 0, 'Please select at least one employee from Attendance Not Marked list.'
        m = safe_int(month, datetime.now().month, 1, 12)
        y = safe_int(year, datetime.now().year, 1985, 2100)
        sno = safe_int(salary_no, 1, 1, 5)
        stype = 'S' if safe_str(salary_type, 2).upper() == 'S' else 'R'
        tot_days = float(calendar.monthrange(y, m)[1])
        fin_id = HrmsPayrollModel.get_active_fin_id()
        uid = safe_str(user_id, 15)
        dt_id = date_id_15()

        inserted = 0
        skipped = 0
        for eid in clean_ids:
            exists = DB.fetch_scalar(
                "SELECT COUNT(*) FROM SAL_Attendance_Details WHERE fk_empid = ? AND fk_monthId = ? AND fk_yearId = ? AND ISNULL(salaryno, 1) = ?",
                [eid, m, y, sno],
            ) or 0
            if exists:
                skipped += 1
                continue
            emp = DB.fetch_one("""
                SELECT pk_empid, fk_ddoid, fk_locid, fk_cityid, fk_deptid, fk_desgid, fk_pdesgid,
                       fk_natureid, fk_gradeid, fk_fundid, fk_anc, fk_saltypeid, fk_bankid,
                       ISNULL(curbasic, 0) AS curbasic, fk_controllingid
                FROM SAL_Employee_Mst WHERE pk_empid = ?
            """, [eid])
            if not emp:
                skipped += 1
                continue
            DB.execute("""
                INSERT INTO SAL_Attendance_Details
                    (fk_ddoid, fk_empid, fk_monthId, fk_yearId, fk_finid, fk_locid, fk_cityid,
                     fk_deptid, fk_desgid, fk_pdesgid, fk_natureid, fk_gradeid, fk_fundid, fk_anc,
                     fk_saltypeid, fk_bankid, basic, totdays, present, sl, lwp, nh, woff,
                     OTHrs, LateHrs, PresentBeforeIncrement, PresentAfterIncrement,
                     PresentBeforeSuspend, PresentAfterSuspend, paiddays, processed,
                     suspended, promotion, fullptded, stopdamt, stopsalary,
                     IT, CsurCharge, ECessCharge, hpl, salaryno, fk_controllingid,
                     fk_insUserID, fk_updUserID, fk_insDateID, fk_updDateID)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 0, 0, 0, 0,
                        0, 0, 0, 0, 0, 0, ?, 0, 0, 0, 0, 0, ?, 0, 0, 0, 0, ?, ?, ?, ?, ?, ?)
            """, [
                emp['fk_ddoid'] or 'VC-37', eid, m, y, fin_id, emp['fk_locid'], emp['fk_cityid'],
                emp['fk_deptid'], emp['fk_desgid'], emp['fk_pdesgid'] or emp['fk_desgid'],
                emp['fk_natureid'], emp['fk_gradeid'], emp['fk_fundid'], emp['fk_anc'],
                emp['fk_saltypeid'], emp['fk_bankid'], float(emp['curbasic'] or 0),
                tot_days, tot_days, tot_days, stype, sno, emp['fk_controllingid'],
                uid, uid, dt_id, dt_id,
            ])
            inserted += 1

        if inserted == 0:
            return 0, skipped, f'No new attendance marked (Skipped: {skipped}).'
        return inserted, skipped, f'Attendance processed successfully for {inserted} employee(s)!'

    @staticmethod
    def unprocess_emp_attendance(atten_ids):
        clean_ids = [safe_int(x, 0) for x in (atten_ids or []) if safe_int(x, 0) > 0]
        if not clean_ids:
            return 0, 0, 'Please select at least one employee from Attendance Marked list.'
        deleted = 0
        locked_cnt = 0
        for aid in clean_ids:
            row = DB.fetch_one("SELECT pk_attenid, ISNULL(processed, 0) AS processed FROM SAL_Attendance_Details WHERE pk_attenid = ?", [aid])
            if not row:
                continue
            if int(row['processed'] or 0) == 1:
                locked_cnt += 1
                continue
            DB.execute("DELETE FROM SAL_Attendance_Details WHERE pk_attenid = ? AND ISNULL(processed, 0) = 0", [aid])
            deleted += 1
        if deleted == 0 and locked_cnt > 0:
            return 0, locked_cnt, f'Cannot unprocess: {locked_cnt} selected record(s) are already locked.'
        msg = f'Attendance unprocessed for {deleted} employee(s)!'
        if locked_cnt:
            msg += f' ({locked_cnt} locked skipped)'
        return deleted, locked_cnt, msg

    # Attendance Adjustment (SAL_Employee_Attendance_Adjustment.aspx)
    @staticmethod
    def get_attendance_adjustment_rows(filters):
        now = datetime.now()
        month = safe_int(filters.get('month'), now.month, 1, 12)
        year = safe_int(filters.get('year'), now.year, 1985, 2100)
        sal_no = safe_int(filters.get('salary_no'), 1, 1, 5)
        sal_type = safe_str(filters.get('salary_type'), 2).upper()
        if sal_type not in ('R', 'S'):
            sal_type = 'R'

        where = [
            "A.fk_monthId = ?",
            "A.fk_yearId = ?",
            "ISNULL(A.salaryno, 1) = ?",
            "ISNULL(A.processed, 0) = 0",
        ]
        params = [month, year, sal_no]
        if sal_type == 'S':
            where.append("ISNULL(E.stopsalary, 0) = 1")
        else:
            where.append("ISNULL(E.stopsalary, 0) = 0")

        if filters.get('emp_code'):
            where.append("E.empcode LIKE ?")
            params.append(f"%{safe_str(filters['emp_code'], 25)}%")
        if filters.get('manual_emp_code'):
            where.append("E.manualempcode LIKE ?")
            params.append(f"%{safe_str(filters['manual_emp_code'], 50)}%")
        if filters.get('emp_name'):
            where.append("E.empname LIKE ?")
            params.append(f"%{safe_str(filters['emp_name'], 100)}%")
        if filters.get('controlling_id'):
            where.append("COALESCE(A.fk_controllingid, E.fk_controllingid) = ?")
            params.append(safe_str(filters['controlling_id'], 25))
        if filters.get('loc_id'):
            where.append("COALESCE(A.fk_locid, E.fk_locid) = ?")
            params.append(safe_str(filters['loc_id'], 25))
        if filters.get('ddo_id'):
            where.append("A.fk_ddoid = ?")
            params.append(safe_str(filters['ddo_id'], 25))
        if filters.get('desig_id'):
            where.append("COALESCE(A.fk_desgid, E.fk_desgid) = ?")
            params.append(safe_str(filters['desig_id'], 25))
        if filters.get('dept_id'):
            where.append("COALESCE(A.fk_deptid, E.fk_deptid) = ?")
            params.append(safe_str(filters['dept_id'], 25))
        if filters.get('nature_id'):
            where.append("COALESCE(A.fk_natureid, E.fk_natureid) = ?")
            params.append(safe_str(filters['nature_id'], 25))
        if filters.get('fund_id'):
            where.append("COALESCE(A.fk_fundid, E.fk_fundid) = ?")
            params.append(safe_str(filters['fund_id'], 25))
        if filters.get('scheme_group_id'):
            sg = safe_int(filters['scheme_group_id'], 0)
            if sg:
                where.append("(TRY_CAST(E.fk_SubGroupId AS INT) = ? OR EXISTS (SELECT 1 FROM Acct_HeadCode AH WHERE AH.Pk_ANC = COALESCE(A.fk_anc, E.fk_anc) AND AH.fk_SchemeGroupId = ?))")
                params.extend([sg, sg])
        if filters.get('scheme_code_id'):
            sc = safe_int(filters['scheme_code_id'], 0)
            if sc:
                where.append("COALESCE(A.fk_anc, E.fk_anc) = ?")
                params.append(sc)

        rows = DB.fetch_all(f"""
            SELECT TOP 500 A.pk_attenid AS id,
                   ISNULL(E.empcode, '') AS empcode,
                   ISNULL(E.empname, '') AS empname,
                   ISNULL(L.locname, '') AS location,
                   ISNULL(D.designation, '') AS designation,
                   ISNULL(A.totdays, 0) AS totdays,
                   ISNULL(A.present, 0) AS present,
                   ISNULL(A.sl, 0) AS sl,
                   ISNULL(A.lwp, 0) AS lwp,
                   ISNULL(A.hpl, 0) AS hpl,
                   ISNULL(A.paiddays, 0) AS paiddays,
                   ISNULL(A.PresentBeforeSuspend, 0) AS pbs,
                   ISNULL(A.PresentAfterSuspend, 0) AS pas,
                   CAST(ISNULL(A.stopdamt, 0) AS INT) AS stopdamt,
                   ISNULL(A.remarks, '') AS remarks
            FROM SAL_Attendance_Details A
            INNER JOIN SAL_Employee_Mst E ON A.fk_empid = E.pk_empid
            LEFT JOIN Location_Mst L ON COALESCE(A.fk_locid, E.fk_locid) = L.pk_locid
            LEFT JOIN SAL_Designation_Mst D ON COALESCE(A.fk_desgid, E.fk_desgid) = D.pk_desgid
            WHERE {" AND ".join(where)}
            ORDER BY E.empcode, E.empname
        """, params)
        return rows, month, year

    @staticmethod
    def save_attendance_adjustments_bulk(form_data, user_id):
        row_ids = form_data.getlist('atten_row_id') if hasattr(form_data, 'getlist') else []
        clean_ids = [safe_int(x, 0) for x in row_ids if safe_int(x, 0) > 0]
        if not clean_ids:
            return False, 'No attendance rows submitted to save.'

        uid = safe_str(user_id, 15)
        dt_id = date_id_15()
        updated = 0
        for aid in clean_ids:
            rec = DB.fetch_one(
                "SELECT pk_attenid, ISNULL(totdays, 30) AS totdays, ISNULL(sl, 0) AS sl, ISNULL(processed, 0) AS processed "
                "FROM SAL_Attendance_Details WHERE pk_attenid = ?",
                [aid],
            )
            if not rec or int(rec['processed'] or 0) == 1:
                continue
            tot = float(rec['totdays'] or 0)
            sl = float(rec['sl'] or 0)
            eol = safe_float(form_data.get(f'eol_{aid}'), 0.0, 0.0, tot)
            hpl = safe_float(form_data.get(f'hpl_{aid}'), 0.0, 0.0, tot)
            if eol + hpl > tot + 0.001:
                return False, f'EOL ({eol}) + HPL ({hpl}) cannot exceed Total Days ({tot:.2f}).'
            pbs = safe_float(form_data.get(f'pbs_{aid}'), 0.0, 0.0, tot)
            pas = safe_float(form_data.get(f'pas_{aid}'), 0.0, 0.0, tot)
            sd = 1 if str(form_data.get(f'sd_{aid}', '')).lower() in ('1', 'on', 'true', 'yes') else 0
            rem = safe_str(form_data.get(f'rem_{aid}'), 255)

            # Live ERP formula: EOL deducts 1.0 day, HPL deducts 0.5 day; SL already accounted in present
            paiddays = max(0.0, round(tot - eol - (hpl / 2.0), 2))
            present = max(0.0, round(tot - eol - (hpl / 2.0) - sl, 2))

            DB.execute("""
                UPDATE SAL_Attendance_Details
                SET lwp = ?, hpl = ?, present = ?, paiddays = ?,
                    PresentBeforeSuspend = ?, PresentAfterSuspend = ?,
                    stopdamt = ?, remarks = ?, fk_updUserID = ?, fk_updDateID = ?
                WHERE pk_attenid = ? AND ISNULL(processed, 0) = 0
            """, [eol, hpl, present, paiddays, pbs, pas, sd, rem, uid, dt_id, aid])
            updated += 1

        if updated == 0:
            return False, 'No unlocked attendance records updated.'
        return True, f'Record Saved Successfully ! ({updated} employee(s) updated)'

    @staticmethod
    def get_emp_attendance(filters):
        month = safe_int(filters.get('month'), datetime.now().month, 1, 12)
        year = safe_int(filters.get('year'), datetime.now().year, 2000, 2100)
        sql = """
            SELECT TOP 150 A.pk_attenid AS id, E.empcode, E.empname, ISNULL(D.designation,'') AS designation,
                   ISNULL(DP.description,'') AS department, A.totdays, A.present, A.lwp, A.paiddays,
                   ISNULL(A.processed,0) AS processed, ISNULL(A.remarks,'') AS remarks
            FROM SAL_Attendance_Details A
            INNER JOIN SAL_Employee_Mst E ON A.fk_empid = E.pk_empid
            LEFT JOIN SAL_Designation_Mst D ON A.fk_desgid = D.pk_desgid
            LEFT JOIN Department_Mst DP ON A.fk_deptid = DP.pk_deptid
            WHERE A.fk_monthId = ? AND A.fk_yearId = ?
        """
        params = [month, year]
        if filters.get('ddo_id'):
            sql += " AND A.fk_ddoid = ?"
            params.append(safe_str(filters['ddo_id'], 25))
        if filters.get('dept_id'):
            sql += " AND A.fk_deptid = ?"
            params.append(safe_str(filters['dept_id'], 25))
        if filters.get('emp_code'):
            sql += " AND (E.empcode LIKE ? OR E.empname LIKE ?)"
            like = f"%{safe_str(filters['emp_code'], 60)}%"
            params.extend([like, like])
        sql += " ORDER BY E.empname"
        return DB.fetch_all(sql, params)


    @staticmethod
    def update_emp_attendance(atten_id, present, lwp, paiddays, user_id):
        DB.execute("""
            UPDATE SAL_Attendance_Details
            SET present=?, lwp=?, paiddays=?, fk_updUserID=?, fk_updDateID=?
            WHERE pk_attenid=?
        """, [safe_float(present, 30, 0, 31), safe_float(lwp, 0, 0, 31), safe_float(paiddays, 30, 0, 31),
              safe_str(user_id, 15), date_id_15(), safe_int(atten_id, 0)])
        return True

    # Electricity Unit Details (SAL_ElectricityUnit_Details — SAL_ElectricityUnit_Details.aspx)
    @staticmethod
    def get_electricity_unit_rows(filters):
        now = datetime.now()
        month = safe_int(filters.get('month'), now.month, 1, 12)
        year = safe_int(filters.get('year'), now.year, 1985, 2100)
        where = [
            "ISNULL(E.employeeleftstatus, 'N') = 'N'",
            "NOT EXISTS (SELECT 1 FROM SAL_Salary_Master S WHERE S.fk_empid = E.pk_empid AND S.fk_monthId = ? AND S.fk_yearId = ?)",
        ]
        params = [month, year, month, year]

        if filters.get('emp_code'):
            where.append("E.empcode LIKE ?")
            params.append(f"%{safe_str(filters['emp_code'], 25)}%")
        if filters.get('manual_emp_code'):
            where.append("E.manualempcode LIKE ?")
            params.append(f"%{safe_str(filters['manual_emp_code'], 50)}%")
        if filters.get('emp_name'):
            where.append("E.empname LIKE ?")
            params.append(f"%{safe_str(filters['emp_name'], 100)}%")
        if filters.get('controlling_id'):
            where.append("E.fk_controllingid = ?")
            params.append(safe_str(filters['controlling_id'], 25))
        if filters.get('loc_id'):
            where.append("E.fk_locid = ?")
            params.append(safe_str(filters['loc_id'], 25))
        if filters.get('ddo_id'):
            where.append("E.fk_ddoid = ?")
            params.append(safe_str(filters['ddo_id'], 25))
        if filters.get('desig_id'):
            where.append("E.fk_desgid = ?")
            params.append(safe_str(filters['desig_id'], 25))
        if filters.get('dept_id'):
            where.append("E.fk_deptid = ?")
            params.append(safe_str(filters['dept_id'], 25))
        if filters.get('nature_id'):
            where.append("E.fk_natureid = ?")
            params.append(safe_str(filters['nature_id'], 25))
        if filters.get('fund_id'):
            where.append("E.fk_fundid = ?")
            params.append(safe_str(filters['fund_id'], 25))
        if filters.get('scheme_group_id'):
            sg = safe_int(filters['scheme_group_id'], 0)
            if sg:
                where.append("(TRY_CAST(E.fk_SubGroupId AS INT) = ? OR EXISTS (SELECT 1 FROM Acct_HeadCode AH WHERE AH.Pk_ANC = E.fk_anc AND AH.fk_SchemeGroupId = ?))")
                params.extend([sg, sg])
        if filters.get('scheme_code_id'):
            sc = safe_int(filters['scheme_code_id'], 0)
            if sc:
                where.append("E.fk_anc = ?")
                params.append(sc)

        rows = DB.fetch_all(f"""
            ;WITH CurUnit AS (
                SELECT fk_empid, pk_unitid, Watercharge, Sewercharge, Fancharge, amount,
                       ROW_NUMBER() OVER (PARTITION BY fk_empid ORDER BY pk_unitid DESC) AS rn
                FROM SAL_ElectricityUnit_Details
                WHERE fk_monthid = ? AND fk_yearid = ?
            )
            SELECT TOP 500 E.pk_empid AS id,
                   ISNULL(E.empcode, '') AS empcode,
                   ISNULL(E.empname, '') AS empname,
                   ISNULL(DP.description, '') AS department,
                   ISNULL(D.designation, '') AS designation,
                   ISNULL(U.Watercharge, 0) AS water,
                   ISNULL(U.Sewercharge, 0) AS sewer,
                   ISNULL(U.Fancharge, 0) AS fan,
                   U.amount AS elec_amt
            FROM SAL_Employee_Mst E
            LEFT JOIN Department_Mst DP ON E.fk_deptid = DP.pk_deptid
            LEFT JOIN SAL_Designation_Mst D ON E.fk_desgid = D.pk_desgid
            LEFT JOIN CurUnit U ON U.fk_empid = E.pk_empid AND U.rn = 1
            WHERE {" AND ".join(where)}
            ORDER BY E.empcode, E.empname
        """, params)
        return rows, month, year

    @staticmethod
    def save_electricity_units_bulk(form_data, month, year):
        m = safe_int(month, 0, 1, 12)
        y = safe_int(year, 0, 1985, 2100)
        if not (m and y):
            return False, 'Valid Month and Year are required.'
        emp_ids = form_data.getlist('emp_row_id') if hasattr(form_data, 'getlist') else []
        clean_ids = [safe_str(x, 25) for x in emp_ids if safe_str(x, 25)]
        if not clean_ids:
            return False, 'No employee rows submitted to save.'

        saved = 0
        for eid in clean_ids:
            # Skip if salary already processed for this month/year
            sal_done = DB.fetch_scalar(
                "SELECT COUNT(*) FROM SAL_Salary_Master WHERE fk_empid = ? AND fk_monthId = ? AND fk_yearId = ?",
                [eid, m, y],
            ) or 0
            if sal_done:
                continue
            water = safe_float(form_data.get(f'water_{eid}'), 0.0, 0.0, 99999999.0)
            sewer = safe_float(form_data.get(f'sewer_{eid}'), 0.0, 0.0, 99999999.0)
            fan = safe_float(form_data.get(f'fan_{eid}'), 0.0, 0.0, 99999999.0)
            raw_elec = safe_str(form_data.get(f'elec_{eid}'), 15)
            elec = safe_float(raw_elec, 0.0, 0.0, 99999999.0) if raw_elec != '' else 0.0

            existing = DB.fetch_one(
                "SELECT TOP 1 pk_unitid FROM SAL_ElectricityUnit_Details WHERE fk_empid = ? AND fk_monthid = ? AND fk_yearid = ? ORDER BY pk_unitid DESC",
                [eid, m, y],
            )
            if existing:
                DB.execute("""
                    UPDATE SAL_ElectricityUnit_Details
                    SET Watercharge = ?, Sewercharge = ?, Fancharge = ?, amount = ?
                    WHERE pk_unitid = ?
                """, [water, sewer, fan, elec, existing['pk_unitid']])
                saved += 1
            elif any(v > 0 for v in (water, sewer, fan, elec)) or raw_elec != '':
                DB.execute("""
                    INSERT INTO SAL_ElectricityUnit_Details
                        (fk_empid, fk_monthid, fk_yearid, Watercharge, Sewercharge, Fancharge, rate, unit, amount)
                    VALUES (?, ?, ?, ?, ?, ?, NULL, NULL, ?)
                """, [eid, m, y, water, sewer, fan, elec])
                saved += 1

        if saved == 0:
            return True, 'No changes detected to save.'
        return True, f'Record Saved Successfully ! ({saved} employee(s) updated)'

    @staticmethod
    def get_electricity_units(filters):
        month = safe_int(filters.get('month'), datetime.now().month, 1, 12)
        year = safe_int(filters.get('year'), datetime.now().year, 2000, 2100)
        sql = """
            SELECT TOP 150 U.pk_unitid AS id, E.empcode, E.empname, ISNULL(DP.description,'') AS department,
                   U.fk_monthid, U.fk_yearid, ISNULL(U.unit,0) AS unit, ISNULL(U.rate,0) AS rate,
                   ISNULL(U.Watercharge,0) AS water, ISNULL(U.Sewercharge,0) AS sewer,
                   ISNULL(U.Fancharge,0) AS fan, ISNULL(U.amount,0) AS amount
            FROM SAL_ElectricityUnit_Details U
            INNER JOIN SAL_Employee_Mst E ON U.fk_empid = E.pk_empid
            LEFT JOIN Department_Mst DP ON E.fk_deptid = DP.pk_deptid
            WHERE U.fk_monthid = ? AND U.fk_yearid = ?
        """
        params = [month, year]
        if filters.get('emp_code'):
            sql += " AND (E.empcode LIKE ? OR E.empname LIKE ?)"
            like = f"%{safe_str(filters['emp_code'], 60)}%"
            params.extend([like, like])
        sql += " ORDER BY E.empname"
        return DB.fetch_all(sql, params)


    @staticmethod
    def save_electricity_unit(data):
        eid = safe_str(data.get('emp_id'), 25)
        m = safe_int(data.get('month'), datetime.now().month, 1, 12)
        y = safe_int(data.get('year'), datetime.now().year, 2000, 2100)
        unit = safe_float(data.get('unit'), 0.0, 0.0)
        rate = safe_float(data.get('rate'), 0.0, 0.0)
        water = safe_float(data.get('water'), 0.0, 0.0)
        sewer = safe_float(data.get('sewer'), 0.0, 0.0)
        fan = safe_float(data.get('fan'), 0.0, 0.0)
        amt = safe_float(data.get('amount'), round(unit * rate + water + sewer + fan, 2), 0.0)
        if not eid:
            return False, 'Employee is required.'
        DB.execute("""
            INSERT INTO SAL_ElectricityUnit_Details (fk_empid, fk_monthid, fk_yearid, Watercharge, Sewercharge, Fancharge, rate, unit, amount)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
        """, [eid, m, y, water, sewer, fan, rate, unit, amt])
        return True, 'Electricity unit details saved.'

    # Income Tax Process (SAL_IT_Process.aspx)
    @staticmethod
    def get_it_process_buckets(filters):
        now = datetime.now()
        month = safe_int(filters.get('month'), now.month, 1, 12)
        year = safe_int(filters.get('year'), now.year, 1985, 2100)
        ddo_id = safe_str(filters.get('ddo_id'), 25)
        if not ddo_id:
            return [], [], month, year

        where = ["S.fk_ddoid = ?", "S.fk_monthId = ?", "S.fk_yearId = ?"]
        params = [ddo_id, month, year]

        if filters.get('emp_code'):
            where.append("E.empcode LIKE ?")
            params.append(f"%{safe_str(filters['emp_code'], 25)}%")
        if filters.get('manual_emp_code'):
            where.append("E.manualempcode LIKE ?")
            params.append(f"%{safe_str(filters['manual_emp_code'], 50)}%")
        if filters.get('emp_name'):
            where.append("E.empname LIKE ?")
            params.append(f"%{safe_str(filters['emp_name'], 100)}%")
        if filters.get('loc_id'):
            where.append("COALESCE(S.fk_locid, E.fk_locid) = ?")
            params.append(safe_str(filters['loc_id'], 25))
        if filters.get('dept_id'):
            where.append("COALESCE(S.fk_deptid, E.fk_deptid) = ?")
            params.append(safe_str(filters['dept_id'], 25))
        if filters.get('desig_id'):
            where.append("COALESCE(S.fk_desgid, E.fk_desgid) = ?")
            params.append(safe_str(filters['desig_id'], 25))
        if filters.get('nature_id'):
            where.append("COALESCE(S.fk_natureid, E.fk_natureid) = ?")
            params.append(safe_str(filters['nature_id'], 25))
        if filters.get('city_id'):
            where.append("COALESCE(S.fk_cityid, E.fk_cityid) = ?")
            params.append(safe_str(filters['city_id'], 25))

        primary_map = {
            'fk_locid': "ISNULL(L.locname, '')",
            'fk_deptid': "ISNULL(DP.description, '')",
            'fk_desgid': "ISNULL(D.designation, '')",
        }
        secondary_map = {
            'empcode': "ISNULL(E.empcode, '')",
            'manualempcode': "ISNULL(E.manualempcode, '')",
            'empname': "ISNULL(E.empname, '')",
            'fk_natureid': "ISNULL(E.fk_natureid, '')",
            'fk_cityid': "ISNULL(E.fk_cityid, '')",
        }
        p_col = primary_map.get(safe_str(filters.get('primary_sort'), 20), primary_map['fk_locid'])
        s_col = secondary_map.get(safe_str(filters.get('secondary_sort'), 20), secondary_map['empcode'])
        w_sql = " AND ".join(where)

        base_select = f"""
            SELECT TOP 500 S.pk_salid AS id,
                   S.fk_empid AS emp_id,
                   ISNULL(E.empcode, '') AS empcode,
                   ISNULL(E.empname, '') AS empname,
                   ISNULL(L.locname, '') AS location,
                   ISNULL(DP.description, '') AS department,
                   ISNULL(COALESCE(I.IT, S.IT), 0) AS it_amt,
                   ISNULL(COALESCE(I.EdSurcharge, S.ECessCharge), 0) AS cess_amt
            FROM SAL_Salary_Master S
            INNER JOIN SAL_Employee_Mst E ON S.fk_empid = E.pk_empid
            LEFT JOIN Location_Mst L ON COALESCE(S.fk_locid, E.fk_locid) = L.pk_locid
            LEFT JOIN Department_Mst DP ON COALESCE(S.fk_deptid, E.fk_deptid) = DP.pk_deptid
            LEFT JOIN SAL_Designation_Mst D ON COALESCE(S.fk_desgid, E.fk_desgid) = D.pk_desgid
            OUTER APPLY (
                SELECT TOP 1 IT, EdSurcharge
                FROM SAL_IT_Details ITD
                WHERE ITD.fk_empid = S.fk_empid AND ITD.fk_monthid = S.fk_monthId AND ITD.fk_yearid = S.fk_yearId
                ORDER BY ITD.pk_itid DESC
            ) I
            WHERE {w_sql}
        """

        challan_exists = """
            (
                EXISTS (
                    SELECT 1 FROM SAL_BillChallan_Mst BCM
                    WHERE S.fk_billid IS NOT NULL AND BCM.Fk_BillId = S.fk_billid
                )
                OR EXISTS (
                    SELECT 1 FROM SAL_TaxChallan_Trn CT
                    INNER JOIN SAL_TaxChallan_Mst CM ON CT.fk_challanid = CM.pk_challanid
                    WHERE CT.fk_empid = S.fk_empid AND CM.fk_monthId = S.fk_monthId AND CM.fk_yearId = S.fk_yearId
                )
            )
        """

        processed = DB.fetch_all(
            f"{base_select} AND NOT {challan_exists} ORDER BY {p_col}, {s_col}, S.pk_salid",
            params,
        )
        challan_sub = DB.fetch_all(
            f"{base_select} AND {challan_exists} ORDER BY {p_col}, {s_col}, S.pk_salid",
            params,
        )
        return processed, challan_sub, month, year

    @staticmethod
    def process_income_tax(sal_ids, month, year):
        clean_ids = [safe_str(x, 25) for x in (sal_ids or []) if safe_str(x, 25)]
        if not clean_ids:
            return 0, 'Please select at least one employee to process Income Tax.'
        m = safe_int(month, datetime.now().month, 1, 12)
        y = safe_int(year, datetime.now().year, 1985, 2100)
        cfg = DB.fetch_one("SELECT TOP 1 ISNULL(CessChargePer, 0) AS cess_per FROM SAL_Tax_Config") or {}
        cess_per = float(cfg.get('cess_per') or 0)

        done = 0
        for sid in clean_ids:
            sal = DB.fetch_one(
                "SELECT pk_salid, fk_empid, fk_anc, ISNULL(IT, 0) AS IT, ISNULL(ECessCharge, 0) AS ECessCharge "
                "FROM SAL_Salary_Master WHERE pk_salid = ? AND fk_monthId = ? AND fk_yearId = ?",
                [sid, m, y],
            )
            if not sal:
                continue
            eid = sal['fk_empid']
            has_ch = DB.fetch_scalar(
                "SELECT COUNT(*) FROM SAL_TaxChallan_Trn CT INNER JOIN SAL_TaxChallan_Mst CM ON CT.fk_challanid = CM.pk_challanid "
                "WHERE CT.fk_empid = ? AND CM.fk_monthId = ? AND CM.fk_yearId = ?",
                [eid, m, y],
            ) or 0
            if has_ch:
                continue

            head_it = DB.fetch_scalar(
                "SELECT TOP 1 ISNULL(amount, 0) FROM SAL_EmployeeHead_Details WHERE fk_empid = ? AND fk_headid = 130 ORDER BY Pk_EmpHeadId DESC",
                [eid],
            )
            existing_it = DB.fetch_one(
                "SELECT TOP 1 pk_itid, ISNULL(IT, 0) AS IT, ISNULL(Surcharge, 0) AS Surcharge, ISNULL(EdSurcharge, 0) AS EdSurcharge "
                "FROM SAL_IT_Details WHERE fk_empid = ? AND fk_monthid = ? AND fk_yearid = ? ORDER BY pk_itid DESC",
                [eid, m, y],
            )
            it_val = float(head_it) if (head_it is not None and float(head_it) > 0) else (
                float(existing_it['IT']) if existing_it else float(sal['IT'] or 0)
            )
            cess_val = float(existing_it['EdSurcharge']) if existing_it else float(sal['ECessCharge'] or 0)
            if it_val > 0 and cess_val == 0 and cess_per > 0:
                cess_val = round(it_val * cess_per / 100.0, 2)

            if existing_it:
                DB.execute(
                    "UPDATE SAL_IT_Details SET IT = ?, EdSurcharge = ?, fk_anc = COALESCE(?, fk_anc) WHERE pk_itid = ?",
                    [it_val, cess_val, sal['fk_anc'], existing_it['pk_itid']],
                )
            else:
                DB.execute(
                    "INSERT INTO SAL_IT_Details (fk_empid, fk_monthid, fk_yearid, IT, Surcharge, EdSurcharge, fk_anc) VALUES (?, ?, ?, ?, 0, ?, ?)",
                    [eid, m, y, it_val, cess_val, sal['fk_anc']],
                )
            DB.execute(
                "UPDATE SAL_Salary_Master SET IT = ?, ECessCharge = ? WHERE pk_salid = ?",
                [it_val, cess_val, sid],
            )
            done += 1

        if done == 0:
            return 0, 'No eligible employee records processed.'
        return done, f'Income Tax processed successfully for {done} employee(s)!'

    @staticmethod
    def unprocess_income_tax(sal_ids, month, year):
        clean_ids = [safe_str(x, 25) for x in (sal_ids or []) if safe_str(x, 25)]
        if not clean_ids:
            return 0, 'Please select at least one employee to unprocess Income Tax.'
        m = safe_int(month, datetime.now().month, 1, 12)
        y = safe_int(year, datetime.now().year, 1985, 2100)
        done = 0
        for sid in clean_ids:
            sal = DB.fetch_one(
                "SELECT pk_salid, fk_empid FROM SAL_Salary_Master WHERE pk_salid = ? AND fk_monthId = ? AND fk_yearId = ?",
                [sid, m, y],
            )
            if not sal:
                continue
            eid = sal['fk_empid']
            has_ch = DB.fetch_scalar(
                "SELECT COUNT(*) FROM SAL_TaxChallan_Trn CT INNER JOIN SAL_TaxChallan_Mst CM ON CT.fk_challanid = CM.pk_challanid "
                "WHERE CT.fk_empid = ? AND CM.fk_monthId = ? AND CM.fk_yearId = ?",
                [eid, m, y],
            ) or 0
            if has_ch:
                continue
            DB.execute(
                "DELETE FROM SAL_IT_Details WHERE fk_empid = ? AND fk_monthid = ? AND fk_yearid = ?",
                [eid, m, y],
            )
            DB.execute(
                "UPDATE SAL_Salary_Master SET IT = 0, ECessCharge = 0 WHERE pk_salid = ?",
                [sid],
            )
            done += 1
        if done == 0:
            return 0, 'No eligible employee records unprocessed.'
        return done, f'Income Tax unprocessed successfully for {done} employee(s)!'

    # Manual/Adjustment Income Tax (SAL_IT_Transaction.aspx)
    @staticmethod
    def get_manual_it_rows(filters):
        now = datetime.now()
        month = safe_int(filters.get('month'), now.month, 1, 12)
        year = safe_int(filters.get('year'), now.year, 1985, 2100)
        where = ["ISNULL(E.employeeleftstatus, 'N') = 'N'"]
        params = [month, year]

        if filters.get('emp_code'):
            where.append("E.empcode LIKE ?")
            params.append(f"%{safe_str(filters['emp_code'], 25)}%")
        if filters.get('manual_emp_code'):
            where.append("E.manualempcode LIKE ?")
            params.append(f"%{safe_str(filters['manual_emp_code'], 50)}%")
        if filters.get('emp_name'):
            where.append("E.empname LIKE ?")
            params.append(f"%{safe_str(filters['emp_name'], 100)}%")
        if filters.get('controlling_id'):
            where.append("E.fk_controllingid = ?")
            params.append(safe_str(filters['controlling_id'], 25))
        if filters.get('loc_id'):
            where.append("E.fk_locid = ?")
            params.append(safe_str(filters['loc_id'], 25))
        if filters.get('ddo_id'):
            where.append("E.fk_ddoid = ?")
            params.append(safe_str(filters['ddo_id'], 25))
        if filters.get('desig_id'):
            where.append("E.fk_desgid = ?")
            params.append(safe_str(filters['desig_id'], 25))
        if filters.get('dept_id'):
            where.append("E.fk_deptid = ?")
            params.append(safe_str(filters['dept_id'], 25))
        if filters.get('nature_id'):
            where.append("E.fk_natureid = ?")
            params.append(safe_str(filters['nature_id'], 25))
        if filters.get('fund_id'):
            where.append("E.fk_fundid = ?")
            params.append(safe_str(filters['fund_id'], 25))
        if filters.get('scheme_group_id'):
            sg = safe_int(filters['scheme_group_id'], 0)
            if sg:
                where.append("(TRY_CAST(E.fk_SubGroupId AS INT) = ? OR EXISTS (SELECT 1 FROM Acct_HeadCode AH WHERE AH.Pk_ANC = E.fk_anc AND AH.fk_SchemeGroupId = ?))")
                params.extend([sg, sg])
        if filters.get('scheme_code_id'):
            sc = safe_int(filters['scheme_code_id'], 0)
            if sc:
                where.append("E.fk_anc = ?")
                params.append(sc)

        rows = DB.fetch_all(f"""
            SELECT TOP 500 E.pk_empid AS id,
                   ISNULL(E.empcode, '') AS empcode,
                   ISNULL(E.empname, '') AS empname,
                   ISNULL(L.locname, '') AS location,
                   ISNULL(D.designation, '') AS designation,
                   ISNULL(COALESCE(CurIT.IT, PrevIT.IT), 0) AS it_amt
            FROM SAL_Employee_Mst E
            LEFT JOIN Location_Mst L ON E.fk_locid = L.pk_locid
            LEFT JOIN SAL_Designation_Mst D ON E.fk_desgid = D.pk_desgid
            OUTER APPLY (
                SELECT TOP 1 IT
                FROM SAL_IT_Details IT1
                WHERE IT1.fk_empid = E.pk_empid AND IT1.fk_monthid = ? AND IT1.fk_yearid = ?
                ORDER BY IT1.pk_itid DESC
            ) CurIT
            OUTER APPLY (
                SELECT TOP 1 IT
                FROM SAL_IT_Details IT2
                WHERE IT2.fk_empid = E.pk_empid
                ORDER BY IT2.fk_yearid DESC, IT2.fk_monthid DESC, IT2.pk_itid DESC
            ) PrevIT
            WHERE {" AND ".join(where)}
            ORDER BY E.empcode, E.empname
        """, params)
        return rows, month, year

    @staticmethod
    def save_manual_it_bulk(form_data, month, year):
        m = safe_int(month, 0, 1, 12)
        y = safe_int(year, 0, 1985, 2100)
        if not (m and y):
            return False, 'Valid Month and Year are required.'
        emp_ids = form_data.getlist('emp_row_id') if hasattr(form_data, 'getlist') else []
        clean_ids = [safe_str(x, 25) for x in emp_ids if safe_str(x, 25)]
        if not clean_ids:
            return False, 'No employee rows submitted to save.'

        saved = 0
        for eid in clean_ids:
            raw_it = safe_str(form_data.get(f'it_{eid}'), 15)
            it_val = safe_float(raw_it, -1.0, 0.0, 99999999.0)
            if it_val < 0:
                return False, f'Invalid Income Tax amount "{raw_it}".'
            emp = DB.fetch_one("SELECT fk_anc FROM SAL_Employee_Mst WHERE pk_empid = ?", [eid])
            if not emp:
                continue
            existing = DB.fetch_one(
                "SELECT TOP 1 pk_itid FROM SAL_IT_Details WHERE fk_empid = ? AND fk_monthid = ? AND fk_yearid = ? ORDER BY pk_itid DESC",
                [eid, m, y],
            )
            if existing:
                DB.execute(
                    "UPDATE SAL_IT_Details SET IT = ?, fk_anc = COALESCE(?, fk_anc) WHERE pk_itid = ?",
                    [it_val, emp['fk_anc'], existing['pk_itid']],
                )
            else:
                DB.execute(
                    "INSERT INTO SAL_IT_Details (fk_empid, fk_monthid, fk_yearid, IT, Surcharge, EdSurcharge, fk_anc) VALUES (?, ?, ?, ?, 0, 0, ?)",
                    [eid, m, y, it_val, emp['fk_anc']],
                )
            # Keep unlocked salary row in sync if present
            DB.execute(
                "UPDATE SAL_Salary_Master SET IT = ? WHERE fk_empid = ? AND fk_monthId = ? AND fk_yearId = ? AND fk_billid IS NULL",
                [it_val, eid, m, y],
            )
            saved += 1

        if saved == 0:
            return False, 'No employee IT records updated.'
        return True, f'Record Saved Successfully ! ({saved} employee(s) updated)'

    # Income Tax Process / Manual Adjustment (SAL_IT_Details)
    @staticmethod
    def get_it_details(filters):
        month = safe_int(filters.get('month'), datetime.now().month, 1, 12)
        year = safe_int(filters.get('year'), datetime.now().year, 2000, 2100)
        sql = """
            SELECT TOP 150 I.pk_itid AS id, E.pk_empid, E.empcode, E.empname, ISNULL(DP.description,'') AS department,
                   I.fk_monthid, I.fk_yearid, ISNULL(I.IT,0) AS it_amt,
                   ISNULL(I.Surcharge,0) AS surcharge, ISNULL(I.EdSurcharge,0) AS ed_cess
            FROM SAL_IT_Details I
            INNER JOIN SAL_Employee_Mst E ON I.fk_empid = E.pk_empid
            LEFT JOIN Department_Mst DP ON E.fk_deptid = DP.pk_deptid
            WHERE I.fk_monthid = ? AND I.fk_yearid = ?
        """
        params = [month, year]
        if filters.get('emp_code'):
            sql += " AND (E.empcode LIKE ? OR E.empname LIKE ?)"
            like = f"%{safe_str(filters['emp_code'], 60)}%"
            params.extend([like, like])
        sql += " ORDER BY E.empname"
        return DB.fetch_all(sql, params)


    @staticmethod
    def save_it_detail(data):
        eid = safe_str(data.get('emp_id'), 25)
        m = safe_int(data.get('month'), datetime.now().month, 1, 12)
        y = safe_int(data.get('year'), datetime.now().year, 2000, 2100)
        it = safe_float(data.get('it_amt'), 0.0, 0.0)
        sc = safe_float(data.get('surcharge'), 0.0, 0.0)
        ec = safe_float(data.get('ed_cess'), 0.0, 0.0)
        if not eid:
            return False, 'Employee is required.'
        existing = DB.fetch_one("SELECT TOP 1 pk_itid FROM SAL_IT_Details WHERE fk_empid=? AND fk_monthid=? AND fk_yearid=?", [eid, m, y])
        if existing:
            DB.execute("UPDATE SAL_IT_Details SET IT=?, Surcharge=?, EdSurcharge=? WHERE pk_itid=?", [it, sc, ec, existing['pk_itid']])
        else:
            DB.execute("INSERT INTO SAL_IT_Details (fk_empid, fk_monthid, fk_yearid, IT, Surcharge, EdSurcharge) VALUES (?, ?, ?, ?, ?, ?)", [eid, m, y, it, sc, ec])
        return True, 'Income Tax amount saved.'

    # Quarter Transaction (SAL_QuarterTransaction_Details.aspx — SAL_EmployeeQuarter_Details)
    @staticmethod
    def get_vacant_quarters_by_city_cat(city_id, cat_id, include_qid=''):
        cid = safe_str(city_id, 25)
        cat = safe_str(cat_id, 25)
        inc = safe_str(include_qid, 25)
        if not (cid and cat):
            return []
        if inc:
            return DB.fetch_all("""
                SELECT pk_quarterid AS id, quarterno AS name
                FROM SAL_Quarter_Mst
                WHERE fk_cityid = ? AND fk_qcatid = ?
                  AND (ISNULL(isallotted, 0) = 0 OR pk_quarterid = ?)
                ORDER BY quarterno
            """, [cid, cat, inc])
        return DB.fetch_all("""
            SELECT pk_quarterid AS id, quarterno AS name
            FROM SAL_Quarter_Mst
            WHERE fk_cityid = ? AND fk_qcatid = ? AND ISNULL(isallotted, 0) = 0
            ORDER BY quarterno
        """, [cid, cat])

    @staticmethod
    def get_quarter_trn_emp_context(emp_id):
        eid = safe_str(emp_id, 25)
        if not eid:
            return None
        emp = DB.fetch_one("""
            SELECT E.pk_empid AS id,
                   ISNULL(E.empcode, '') AS empcode,
                   ISNULL(E.empname, '') AS empname,
                   ISNULL(E.fk_ddoid, '') AS ddo_id,
                   ISNULL(DP.description, '') AS department,
                   ISNULL(D.designation, '') AS designation
            FROM SAL_Employee_Mst E
            LEFT JOIN Department_Mst DP ON E.fk_deptid = DP.pk_deptid
            LEFT JOIN SAL_Designation_Mst D ON E.fk_desgid = D.pk_desgid
            WHERE E.pk_empid = ?
        """, [eid])
        if emp:
            emp['today_dmy'] = datetime.now().strftime('%d/%m/%Y')
        return emp

    @staticmethod
    def get_emp_quarter_trns_paginated(emp_id, page=1, per_page=10):
        eid = safe_str(emp_id, 25)
        if not eid:
            return [], 0
        page = max(1, safe_int(page, 1))
        per_page = max(1, min(100, safe_int(per_page, 10)))
        total = DB.fetch_scalar("SELECT COUNT(*) FROM SAL_EmployeeQuarter_Details WHERE fk_empid = ?", [eid]) or 0
        offset = (page - 1) * per_page
        items = DB.fetch_all("""
            SELECT Q.pk_trnid AS id,
                   Q.fk_quarterid AS quarter_id,
                   ISNULL(QC.category, '') AS category,
                   ISNULL(QM.quarterno, '') AS quarterno,
                   CONVERT(VARCHAR(10), Q.allotdate, 103) AS allot_dmy,
                   CASE WHEN Q.leavedate IS NOT NULL THEN CONVERT(VARCHAR(10), Q.leavedate, 103) ELSE '' END AS leave_dmy,
                   CAST(ISNULL(Q.isallotted, 0) AS INT) AS isallotted
            FROM SAL_EmployeeQuarter_Details Q
            LEFT JOIN SAL_Quarter_Mst QM ON Q.fk_quarterid = QM.pk_quarterid
            LEFT JOIN SAL_QuarterCategory_Mst QC ON QM.fk_qcatid = QC.pk_qcatid
            WHERE Q.fk_empid = ?
            ORDER BY Q.allotdate DESC, Q.pk_trnid DESC
            OFFSET ? ROWS FETCH NEXT ? ROWS ONLY
        """, [eid, offset, per_page])
        return items, int(total)

    @staticmethod
    def get_quarter_trn_detail(pk_trnid):
        tid = safe_str(pk_trnid, 25)
        if not tid:
            return None
        row = DB.fetch_one("""
            SELECT Q.pk_trnid AS id,
                   Q.fk_empid AS emp_id,
                   Q.fk_quarterid AS quarter_id,
                   ISNULL(QM.fk_cityid, '') AS city_id,
                   ISNULL(QM.fk_qcatid, '') AS cat_id,
                   ISNULL(QM.quarterno, '') AS quarterno,
                   CONVERT(VARCHAR(10), Q.allotdate, 103) AS allot_dmy,
                   CASE WHEN Q.leavedate IS NOT NULL THEN CONVERT(VARCHAR(10), Q.leavedate, 103) ELSE '' END AS leave_dmy,
                   ISNULL(E.empcode, '') AS empcode,
                   ISNULL(E.empname, '') AS empname,
                   ISNULL(E.fk_ddoid, '') AS ddo_id,
                   ISNULL(DP.description, '') AS department,
                   ISNULL(D.designation, '') AS designation
            FROM SAL_EmployeeQuarter_Details Q
            INNER JOIN SAL_Employee_Mst E ON Q.fk_empid = E.pk_empid
            LEFT JOIN SAL_Quarter_Mst QM ON Q.fk_quarterid = QM.pk_quarterid
            LEFT JOIN Department_Mst DP ON E.fk_deptid = DP.pk_deptid
            LEFT JOIN SAL_Designation_Mst D ON E.fk_desgid = D.pk_desgid
            WHERE Q.pk_trnid = ?
        """, [tid])
        if not row:
            return None
        row['quarters'] = HrmsPayrollModel.get_vacant_quarters_by_city_cat(
            row['city_id'], row['cat_id'], include_qid=row['quarter_id']
        )
        return row

    @staticmethod
    def save_quarter_transaction(data, user_id):
        pk_id = safe_str(data.get('pk_id'), 25)
        eid = safe_str(data.get('emp_id'), 25)
        qid = safe_str(data.get('quarter_id'), 25)
        allot_iso = safe_date_iso(data.get('allot_date'))
        leave_iso = safe_date_iso(data.get('leave_date')) or None

        if not eid:
            return False, 'Employee is required.'
        if not qid or qid == '0':
            return False, 'Quarter Number is required.'
        if not allot_iso:
            return False, 'Valid Allocation Date (DD/MM/YYYY) is required.'
        if leave_iso and leave_iso < allot_iso:
            return False, 'Left Date cannot be earlier than Allocation Date.'

        is_allotted = 0 if leave_iso else 1
        uid = safe_str(user_id, 15)
        dt_id = date_id_15()

        if pk_id:
            existing = DB.fetch_one(
                "SELECT pk_trnid, fk_quarterid FROM SAL_EmployeeQuarter_Details WHERE pk_trnid = ?",
                [pk_id],
            )
            if not existing:
                return False, 'Quarter transaction record not found.'
            old_qid = existing['fk_quarterid']
            if qid != old_qid and is_allotted == 1:
                occ = DB.fetch_scalar("SELECT ISNULL(isallotted, 0) FROM SAL_Quarter_Mst WHERE pk_quarterid = ?", [qid])
                if occ:
                    return False, 'Selected Quarter is already allotted.'
            DB.execute("""
                UPDATE SAL_EmployeeQuarter_Details
                SET fk_quarterid = ?, allotdate = ?, isallotted = ?, leavedate = ?,
                    fk_updUserID = ?, fk_updDateID = ?
                WHERE pk_trnid = ?
            """, [qid, allot_iso, is_allotted, leave_iso, uid, dt_id, pk_id])
            if old_qid and old_qid != qid:
                still_occ = DB.fetch_scalar(
                    "SELECT COUNT(*) FROM SAL_EmployeeQuarter_Details WHERE fk_quarterid = ? AND isallotted = 1",
                    [old_qid],
                ) or 0
                if not still_occ:
                    DB.execute("UPDATE SAL_Quarter_Mst SET isallotted = 0 WHERE pk_quarterid = ?", [old_qid])
            DB.execute("UPDATE SAL_Quarter_Mst SET isallotted = ? WHERE pk_quarterid = ?", [is_allotted, qid])
            DB.execute(
                "UPDATE SAL_EmployeeOther_Details SET fk_quarterid = ? WHERE fk_empid = ?",
                [qid if is_allotted else None, eid],
            )
            return True, 'Record Updated Successfully !'

        # CREATE
        occ = DB.fetch_scalar("SELECT ISNULL(isallotted, 0) FROM SAL_Quarter_Mst WHERE pk_quarterid = ?", [qid])
        if occ and is_allotted == 1:
            return False, 'Selected Quarter is already allotted.'
        new_id = next_prefixed_id('SAL_EmployeeQuarter_Details', 'pk_trnid', 'QT-')
        DB.execute("""
            INSERT INTO SAL_EmployeeQuarter_Details
                (pk_trnid, fk_empid, fk_quarterid, allotdate, isallotted, leavedate, fk_updUserID, fk_updDateID)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?)
        """, [new_id, eid, qid, allot_iso, is_allotted, leave_iso, uid, dt_id])
        DB.execute("UPDATE SAL_Quarter_Mst SET isallotted = ? WHERE pk_quarterid = ?", [is_allotted, qid])
        if is_allotted:
            DB.execute("UPDATE SAL_EmployeeOther_Details SET fk_quarterid = ? WHERE fk_empid = ?", [qid, eid])
        return True, f'Record Saved Successfully ! ({new_id})'

    @staticmethod
    def delete_quarter_transaction(pk_trnid):
        tid = safe_str(pk_trnid, 25)
        if not tid:
            return False, 'Invalid Quarter Transaction ID.'
        ex = DB.fetch_one(
            "SELECT pk_trnid, fk_empid, fk_quarterid FROM SAL_EmployeeQuarter_Details WHERE pk_trnid = ?",
            [tid],
        )
        if not ex:
            return False, 'Quarter transaction record not found.'
        DB.execute("DELETE FROM SAL_EmployeeQuarter_Details WHERE pk_trnid = ?", [tid])
        still_occ = DB.fetch_scalar(
            "SELECT COUNT(*) FROM SAL_EmployeeQuarter_Details WHERE fk_quarterid = ? AND isallotted = 1",
            [ex['fk_quarterid']],
        ) or 0
        if not still_occ:
            DB.execute("UPDATE SAL_Quarter_Mst SET isallotted = 0 WHERE pk_quarterid = ?", [ex['fk_quarterid']])
        DB.execute(
            "UPDATE SAL_EmployeeOther_Details SET fk_quarterid = NULL WHERE fk_empid = ? AND fk_quarterid = ?",
            [ex['fk_empid'], ex['fk_quarterid']],
        )
        return True, 'Record Deleted Successfully !'

    # Quarter Transaction (SAL_EmployeeQuarter_Details)
    @staticmethod
    def get_quarter_transactions(filters):
        sql = """
            SELECT TOP 150 T.pk_trnid AS id, E.empcode, E.empname, ISNULL(DP.description,'') AS department,
                   ISNULL(C.cityname,'') AS city, ISNULL(QC.category,'') AS category,
                   ISNULL(Q.quarterno,'') AS quarterno, CONVERT(VARCHAR(10), T.allotdate, 120) AS allotdate,
                   CONVERT(VARCHAR(10), T.leavedate, 120) AS leavedate, ISNULL(T.isallotted, 0) AS isallotted
            FROM SAL_EmployeeQuarter_Details T
            INNER JOIN SAL_Employee_Mst E ON T.fk_empid = E.pk_empid
            LEFT JOIN Department_Mst DP ON E.fk_deptid = DP.pk_deptid
            LEFT JOIN SAL_Quarter_Mst Q ON T.fk_quarterid = Q.pk_quarterid
            LEFT JOIN SAL_City_Mst C ON Q.fk_cityid = C.pk_cityid
            LEFT JOIN SAL_QuarterCategory_Mst QC ON Q.fk_qcatid = QC.pk_qcatid
            WHERE 1=1
        """
        params = []
        if filters.get('emp_code'):
            sql += " AND (E.empcode LIKE ? OR E.empname LIKE ?)"
            like = f"%{safe_str(filters['emp_code'], 60)}%"
            params.extend([like, like])
        sql += " ORDER BY T.allotdate DESC"
        return DB.fetch_all(sql, params)

    # Salary Nominee Details (SAL_Salary_Nominee — live: SAL_Salary_Nominee_Details.aspx?Mwpid=5129)
    @staticmethod
    def get_salary_nominee_lookups():
        return {
            'employees': DB.fetch_all("""
                SELECT E.pk_empid AS id,
                       ISNULL(E.empname, '') + ' | ' + ISNULL(NULLIF(LTRIM(RTRIM(E.manualempcode)), ''), ISNULL(E.empcode, '')) AS name,
                       ISNULL(E.empcode, '') AS empcode, ISNULL(E.manualempcode, '') AS manualempcode
                FROM SAL_Employee_Mst E
                ORDER BY E.empname, E.manualempcode
            """),
            'relations': DB.fetch_all("SELECT Pk_Relid AS id, LTRIM(RTRIM(Relation_name)) AS name FROM Relation_MST ORDER BY Relation_name"),
            'banks': DB.fetch_all("SELECT pk_bankid AS id, bankname AS name FROM SAL_Bank_Mst ORDER BY bankname"),
        }

    @staticmethod
    def get_salary_nominee_emp_context(emp_id='', code=''):
        eid = safe_str(emp_id, 25)
        c = safe_str(code, 50)
        if eid:
            emp = DB.fetch_one("""
                SELECT E.pk_empid, ISNULL(E.empcode, '') AS empcode, ISNULL(E.manualempcode, '') AS manualempcode,
                       ISNULL(E.empname, '') AS empname,
                       ISNULL(DP.description, '') AS department,
                       ISNULL(DS.designation, '') AS designation
                FROM SAL_Employee_Mst E
                LEFT JOIN Department_Mst DP ON E.fk_deptid = DP.pk_deptid
                LEFT JOIN SAL_Designation_Mst DS ON E.fk_desgid = DS.pk_desgid
                WHERE E.pk_empid = ?
            """, [eid])
        elif c:
            emp = DB.fetch_one("""
                SELECT TOP 1 E.pk_empid, ISNULL(E.empcode, '') AS empcode, ISNULL(E.manualempcode, '') AS manualempcode,
                       ISNULL(E.empname, '') AS empname,
                       ISNULL(DP.description, '') AS department,
                       ISNULL(DS.designation, '') AS designation
                FROM SAL_Employee_Mst E
                LEFT JOIN Department_Mst DP ON E.fk_deptid = DP.pk_deptid
                LEFT JOIN SAL_Designation_Mst DS ON E.fk_desgid = DS.pk_desgid
                WHERE E.empcode = ? OR E.manualempcode = ? OR E.empname LIKE ?
                ORDER BY E.empname
            """, [c, c, f"%{c}%"])
        else:
            emp = None
        if not emp:
            return None, []
        nominees = DB.fetch_all("""
            SELECT N.pk_SALNomId AS id, N.fk_empid, ISNULL(N.NomineeName, '') AS nominee_name,
                   LTRIM(RTRIM(ISNULL(N.Ralation, ''))) AS relation_id,
                   ISNULL(R.Relation_name, ISNULL(N.Ralation, '')) AS relation_name,
                   ISNULL(N.MobileNumber, '') AS mobile, ISNULL(N.Age, '') AS age,
                   ISNULL(N.AdhaarNo, '') AS adhaar, ISNULL(N.PanNo, '') AS pan,
                   ISNULL(N.fk_bankid, '') AS bank_id, ISNULL(B.bankname, '') AS bank_name,
                   ISNULL(N.AccountNo, '') AS account_no,
                   ISNULL(N.SharingPart, '') AS sharing_part,
                   CAST(ISNULL(N.NomineefixAmt, 0) AS FLOAT) AS fix_amt
            FROM SAL_Salary_Nominee N
            LEFT JOIN SAL_Bank_Mst B ON N.fk_bankid = B.pk_bankid
            LEFT JOIN Relation_MST R ON CAST(R.Pk_Relid AS VARCHAR(20)) = LTRIM(RTRIM(ISNULL(N.Ralation, '')))
            WHERE N.fk_empid = ?
            ORDER BY N.pk_SALNomId ASC
        """, [emp['pk_empid']])
        return emp, nominees

    @staticmethod
    def get_salary_nominee_by_id(pk_id):
        pid = safe_int(pk_id, 0)
        if not pid:
            return None
        return DB.fetch_one("""
            SELECT pk_SALNomId AS id, fk_empid, ISNULL(NomineeName, '') AS nominee_name,
                   LTRIM(RTRIM(ISNULL(Ralation, ''))) AS relation_id,
                   ISNULL(MobileNumber, '') AS mobile, ISNULL(Age, '') AS age,
                   ISNULL(AdhaarNo, '') AS adhaar, ISNULL(PanNo, '') AS pan,
                   ISNULL(fk_bankid, '') AS bank_id, ISNULL(AccountNo, '') AS account_no,
                   ISNULL(SharingPart, '') AS sharing_part,
                   CAST(ISNULL(NomineefixAmt, 0) AS FLOAT) AS fix_amt
            FROM SAL_Salary_Nominee WHERE pk_SALNomId = ?
        """, [pid])

    @staticmethod
    def get_salary_nominees(emp_code=''):
        sql = """
            SELECT TOP 100 N.pk_SALNomId AS id, E.empcode, E.empname, N.NomineeName, N.Ralation AS relation,
                   N.MobileNumber, N.Age, N.AdhaarNo, N.PanNo, ISNULL(B.bankname,'') AS bankname,
                   N.AccountNo, N.SharingPart, ISNULL(N.NomineefixAmt,0) AS fix_amt
            FROM SAL_Salary_Nominee N
            INNER JOIN SAL_Employee_Mst E ON N.fk_empid = E.pk_empid
            LEFT JOIN SAL_Bank_Mst B ON N.fk_bankid = B.pk_bankid
            WHERE 1=1
        """
        params = []
        if emp_code:
            sql += " AND (E.empcode LIKE ? OR E.empname LIKE ? OR E.manualempcode LIKE ?)"
            like = f"%{safe_str(emp_code, 60)}%"
            params.extend([like, like, like])
        sql += " ORDER BY N.pk_SALNomId DESC"
        return DB.fetch_all(sql, params)

    @staticmethod
    def save_salary_nominee(data):
        pk_id = safe_int(data.get('pk_id'), 0)
        eid = safe_str(data.get('emp_id'), 25)
        nname = safe_str(data.get('nominee_name'), 50)
        rel = safe_str(data.get('relation'), 20)
        mobile = safe_str(data.get('mobile'), 10)
        age = safe_str(data.get('age'), 2)
        adhaar = safe_str(data.get('adhaar') or data.get('aadhaar'), 12)
        pan = safe_str(data.get('pan'), 10).upper()
        bank_id = safe_str(data.get('bank_id'), 15)
        acc_no = safe_str(data.get('account_no'), 18)
        share_raw = safe_str(data.get('sharing_part'), 3)
        fix_raw = safe_str(data.get('fix_amt'), 18)

        if not eid:
            return False, 'Employee is required.'
        if not nname:
            return False, 'Nominee Name is required.'
        if not rel:
            return False, 'Relation is required.'
        if not bank_id:
            return False, 'Bank Name is required.'
        if not acc_no:
            return False, 'Account No is required.'

        share_val = safe_int(share_raw, 0) if share_raw else 0
        fix_val = round(safe_float(fix_raw, 0.0), 2) if fix_raw else 0.0
        if share_val <= 0 and fix_val <= 0:
            return False, 'Either Sharing Part (%) or Nominee Fix Amount is required.'
        if share_val > 0:
            if share_val > 100:
                return False, 'Sharing Part cannot exceed 100%.'
            other_share = DB.fetch_scalar(
                """
                SELECT ISNULL(SUM(TRY_CAST(SharingPart AS INT)), 0)
                FROM SAL_Salary_Nominee
                WHERE fk_empid = ? AND pk_SALNomId <> ?
                """,
                [eid, pk_id],
            ) or 0
            if int(other_share) + share_val > 100:
                return False, f'Total Sharing Part for this employee cannot exceed 100% (currently {other_share}%).'
            fix_val = 0.0
            share_str = str(share_val)
        else:
            share_str = ''

        if pk_id:
            DB.execute("""
                UPDATE SAL_Salary_Nominee
                SET NomineeName=?, Ralation=?, MobileNumber=?, Age=?, AdhaarNo=?, PanNo=?,
                    fk_bankid=?, AccountNo=?, SharingPart=?, NomineefixAmt=?
                WHERE pk_SALNomId=? AND fk_empid=?
            """, [nname, rel, mobile, age, adhaar, pan, bank_id, acc_no, share_str, fix_val, pk_id, eid])
            return True, 'Salary Nominee updated successfully.'

        DB.execute("""
            INSERT INTO SAL_Salary_Nominee
                (fk_empid, NomineeName, Ralation, MobileNumber, Age, AdhaarNo, PanNo, fk_bankid, AccountNo, SharingPart, NomineefixAmt)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """, [eid, nname, rel, mobile, age, adhaar, pan, bank_id, acc_no, share_str, fix_val])
        return True, 'Salary Nominee saved successfully.'

    @staticmethod
    def delete_salary_nominee(pk_id):
        pid = safe_int(pk_id, 0)
        if not pid:
            return False, 'Invalid nominee ID.'
        used = int(DB.fetch_scalar("SELECT COUNT(*) FROM SAL_salary_Nominee_Trn WHERE fk_SALNomId = ?", [pid]) or 0)
        if used > 0:
            return False, f'Cannot delete: this nominee is referenced by {used} salary transaction(s).'
        DB.execute("DELETE FROM SAL_Salary_Nominee WHERE pk_SALNomId = ?", [pid])
        return True, 'Salary Nominee deleted successfully.'

    # Arrear Type / Remarks Master (Sal_Arrear_Remarks_Mst — live: Arrear_Remarks.aspx?Mwpid=5231)
    @staticmethod
    def get_arrear_remarks():
        return DB.fetch_all("""
            SELECT Pk_Rid AS id, ISNULL(Remarks, '') AS Remarks, ISNULL(Description, '') AS Description,
                   CONVERT(VARCHAR(10), InsDate, 120) AS ins_date
            FROM Sal_Arrear_Remarks_Mst
            ORDER BY Remarks ASC, Pk_Rid ASC
        """)

    @staticmethod
    def get_arrear_remarks_paginated(page=1, per_page=10):
        page = max(1, safe_int(page, 1))
        per_page = max(1, min(100, safe_int(per_page, 10)))
        total = int(DB.fetch_scalar("SELECT COUNT(*) FROM Sal_Arrear_Remarks_Mst") or 0)
        offset = (page - 1) * per_page
        items = DB.fetch_all("""
            SELECT Pk_Rid AS id, ISNULL(Remarks, '') AS Remarks, ISNULL(Description, '') AS Description,
                   CONVERT(VARCHAR(10), InsDate, 120) AS ins_date
            FROM Sal_Arrear_Remarks_Mst
            ORDER BY Remarks ASC, Pk_Rid ASC
            OFFSET ? ROWS FETCH NEXT ? ROWS ONLY
        """, [offset, per_page])
        return items, total

    @staticmethod
    def get_arrear_remark_by_id(pk_id):
        pid = safe_int(pk_id, 0)
        if not pid:
            return None
        return DB.fetch_one(
            "SELECT Pk_Rid AS id, ISNULL(Remarks, '') AS Remarks, ISNULL(Description, '') AS Description "
            "FROM Sal_Arrear_Remarks_Mst WHERE Pk_Rid = ?",
            [pid],
        )

    @staticmethod
    def save_arrear_remark(data):
        pk_id = safe_int(data.get('pk_id'), 0)
        rem = safe_str(data.get('remarks'), 255)
        desc = safe_str(data.get('description'), 255)
        if not rem:
            return False, 'Remarks is required.'
        dup = int(DB.fetch_scalar(
            "SELECT COUNT(*) FROM Sal_Arrear_Remarks_Mst WHERE LOWER(LTRIM(RTRIM(Remarks))) = LOWER(?) AND Pk_Rid <> ?",
            [rem, pk_id],
        ) or 0)
        if dup > 0:
            return False, 'Duplicate Remarks already exists.'
        if pk_id:
            DB.execute(
                "UPDATE Sal_Arrear_Remarks_Mst SET Remarks=?, Description=?, Upddate=CAST(GETDATE() AS DATE) WHERE Pk_Rid=?",
                [rem, desc, pk_id],
            )
            return True, 'Arrear Remark updated successfully.'
        DB.execute(
            "INSERT INTO Sal_Arrear_Remarks_Mst (Remarks, Description, InsDate, Upddate) "
            "VALUES (?, ?, CAST(GETDATE() AS DATE), NULL)",
            [rem, desc],
        )
        return True, 'Arrear Remark saved successfully.'

    @staticmethod
    def delete_arrear_remark(pk_id):
        pid = safe_int(pk_id, 0)
        if not pid:
            return False, 'Invalid record ID.'
        used = int(DB.fetch_scalar(
            "SELECT COUNT(*) FROM SAL_Employee_Arrear_Mst WHERE arreareason = ?",
            [pid],
        ) or 0)
        if used > 0:
            return False, f'Cannot delete: this Arrear Remark is referenced by {used} arrear record(s).'
        DB.execute("DELETE FROM Sal_Arrear_Remarks_Mst WHERE Pk_Rid = ?", [pid])
        return True, 'Arrear Remark deleted successfully.'

    # Salary Process / Stopped Salary / Bills / Increments / Promotions / Arrears / LTC / Encashment / Gratuity / FMA / Education Bills
    @staticmethod
    def get_salary_process_rows(filters, stopped_only=False):
        month = safe_int(filters.get('month'), 0)
        year = safe_int(filters.get('year'), 0)
        if not (month and year):
            latest = DB.fetch_one("SELECT TOP 1 fk_monthId, fk_yearId FROM SAL_Salary_Master ORDER BY fk_yearId DESC, fk_monthId DESC")
            if latest:
                month = month or latest['fk_monthId']
                year = year or latest['fk_yearId']
        sql = """
            SELECT TOP 150 S.pk_salid AS id, S.salcode, S.fk_monthId, S.fk_yearId,
                   E.empcode, E.empname, ISNULL(D.designation,'') AS designation,
                   ISNULL(DP.description,'') AS department, ISNULL(DDO.Description,'') AS ddo,
                   ISNULL(F.fundtype,'') AS fund_type,
                   ISNULL(B.bankname,'') AS bankname, ISNULL(B.IFSCCode,'') AS ifsc_code, ISNULL(S.bankacno,'') AS bankacno,
                   ISNULL(S.basic,0) AS basic, ISNULL(S.gradepay,0) AS gradepay,
                   ISNULL(S.EarnGross,0) AS gross, ISNULL(S.LoanDedAmt,0) AS loan_ded,
                   ISNULL(S.InsDedAmt,0) AS ins_ded,
                   ISNULL(S.TotalDeductions,0) AS deductions, ISNULL(S.NetPay,0) AS net_pay,
                   ISNULL(S.IT,0) AS it_amt, ISNULL(S.ProfTax,0) AS pt_amt,
                   ISNULL(S.TotalNPS,0) AS total_nps,
                   ISNULL(S.stopsalary,'N') AS stopsalary, ISNULL(S.locked,0) AS locked,
                   ISNULL(S.billno,'') AS billno
            FROM SAL_Salary_Master S
            INNER JOIN SAL_Employee_Mst E ON S.fk_empid = E.pk_empid
            LEFT JOIN SAL_Designation_Mst D ON S.fk_desgid = D.pk_desgid
            LEFT JOIN Department_Mst DP ON S.fk_deptid = DP.pk_deptid
            LEFT JOIN DDO_Mst DDO ON S.fk_ddoid = DDO.pk_ddoid
            LEFT JOIN fundtype_master F ON S.fk_fundid = F.pk_fundid
            LEFT JOIN SAL_Bank_Mst B ON S.fk_bankid = B.pk_bankid
            WHERE 1=1
        """
        params = []
        if month:
            sql += " AND S.fk_monthId = ?"
            params.append(month)
        if year:
            sql += " AND S.fk_yearId = ?"
            params.append(year)
        if stopped_only or filters.get('salary_type') == 'Stop Salary' or filters.get('bill_type') == 'Stop Salary Bill':
            sql += " AND (S.stopsalary = 'Y' OR ISNULL(E.stopsalary, 0) = 1)"
        if filters.get('salary_no') and str(filters.get('salary_no')).isdigit():
            sql += " AND ISNULL(S.salaryno, 1) = ?"
            params.append(safe_int(filters['salary_no'], 1))
        if filters.get('controlling_id'):
            sql += " AND S.fk_controllingid = ?"
            params.append(safe_str(filters['controlling_id'], 25))
        eff_ddo = HrmsPayrollModel._resolve_effective_bill_ddo(filters.get('controlling_id'), filters.get('ddo_id'))
        if eff_ddo:
            sql += " AND S.fk_ddoid = ?"
            params.append(eff_ddo)
        if filters.get('dept_id'):
            sql += " AND S.fk_deptid = ?"
            params.append(safe_str(filters['dept_id'], 25))
        if filters.get('desig_id'):
            sql += " AND S.fk_desgid = ?"
            params.append(safe_str(filters['desig_id'], 25))
        if filters.get('nature_id'):
            sql += " AND S.fk_natureid = ?"
            params.append(safe_str(filters['nature_id'], 25))
        if filters.get('fund_id'):
            sql += " AND S.fk_fundid = ?"
            params.append(safe_str(filters['fund_id'], 25))
        if filters.get('bank_id'):
            sql += " AND S.fk_bankid = ?"
            params.append(safe_str(filters['bank_id'], 25))
        if filters.get('emp_code'):
            sql += " AND (E.empcode LIKE ? OR E.empname LIKE ?)"
            like = f"%{safe_str(filters['emp_code'], 60)}%"
            params.extend([like, like])
        sql += " ORDER BY F.fundtype, E.empname" if 'SchemeWise' in (filters.get('report_type') or '') else " ORDER BY E.empname"
        return DB.fetch_all(sql, params), month, year

    @staticmethod
    def get_auto_salary_buckets(filters, schemewise=False):
        """
        Exact live SAL_SalaryProcess_Auto.aspx & SAL_SalaryProcess_Auto_SchemeWise.aspx 3-bucket query:
        Returns (not_processed, processed, locked, month, year).
        When schemewise=True, expands every active two-scheme employee into BOTH scheme slots
        (Slot 1 = E.fk_anc / E.fk_fundid, Slot 2 = E.fk_anc_child / E.fk_cfundid) and matches
        SAL_Salary_Master per (fk_empid, month, year, salaryno, fk_anc) so both schemes can be
        viewed, filtered, processed, and unprocessed independently.
        """
        now = datetime.now()
        month = safe_int(filters.get('month'), now.month, 1, 12)
        year = safe_int(filters.get('year'), now.year, 1989, 2100)
        salary_no = 1 if schemewise else safe_int(filters.get('salary_no'), 1, 1, 5)
        salary_type = 'S' if (filters.get('salary_type') or 'R').upper() == 'S' else 'R'

        if schemewise:
            sql = """
                SELECT * FROM (
                    -- Slot 1: Primary Scheme (E.fk_anc)
                    SELECT E.pk_empid, E.empcode, ISNULL(E.manualempcode, '') AS manualempcode, E.empname,
                           ISNULL(L.locname, '') AS location_name,
                           ISNULL(DP.description, '') AS department,
                           ISNULL(D.designation, '') AS designation,
                           ISNULL(ST.saltype, 'Seventh Pay Scale') AS salary_scale_type,
                           ISNULL(E.stopsalary, 0) AS emp_stopsalary,
                           ISNULL(E.employeeleftstatus, 'N') AS left_status,
                           E.fk_anc AS scheme_anc,
                           ISNULL(AH.Headcode, '') AS scheme_code,
                           ISNULL(AH.HeadDescription, '') AS scheme_name,
                           ISNULL(F.fundtype, '') AS fund_name,
                           1 AS scheme_slot,
                           ISNULL(S.fk_controllingid, E.fk_controllingid) AS eff_ctrl_id,
                           ISNULL(S.fk_locid, E.fk_locid) AS eff_loc_id,
                           ISNULL(S.fk_ddoid, E.fk_ddoid) AS eff_ddo_id,
                           ISNULL(S.fk_desgid, E.fk_desgid) AS eff_desig_id,
                           ISNULL(S.fk_deptid, E.fk_deptid) AS eff_dept_id,
                           ISNULL(S.fk_natureid, E.fk_natureid) AS eff_nature_id,
                           ISNULL(S.fk_fundid, E.fk_fundid) AS eff_fund_id,
                           E.fk_SubGroupId AS eff_group_id,
                           AH.fk_SchemeGroupId AS acct_group_id,
                           S.pk_salid, S.salcode,
                           ISNULL(S.basic, ISNULL(E.curbasic, 0)) AS basic,
                           ISNULL(S.EarnGross, 0) AS gross,
                           ISNULL(S.TotalDeductions, 0) AS deductions,
                           ISNULL(S.NetPay, 0) AS net_pay,
                           ISNULL(S.locked, 0) AS locked,
                           ISNULL(S.stopsalary, 'N') AS sal_stopsalary,
                           ISNULL(S.salaryno, 1) AS salaryno,
                           ISNULL(S.billno, '') AS billno,
                           ISNULL(S.fk_billid, '') AS fk_billid
                    FROM SAL_Employee_Mst E
                    LEFT JOIN SAL_Salary_Master S
                           ON S.fk_empid = E.pk_empid
                          AND S.fk_monthId = ?
                          AND S.fk_yearId = ?
                          AND ISNULL(S.salaryno, 1) = ?
                          AND S.fk_anc = E.fk_anc
                    LEFT JOIN Acct_HeadCode AH ON AH.pk_anc = E.fk_anc
                    LEFT JOIN fundtype_master F ON F.pk_fundid = ISNULL(S.fk_fundid, E.fk_fundid)
                    LEFT JOIN Location_Mst L ON ISNULL(S.fk_locid, E.fk_locid) = L.pk_locid
                    LEFT JOIN Department_Mst DP ON ISNULL(S.fk_deptid, E.fk_deptid) = DP.pk_deptid
                    LEFT JOIN SAL_Designation_Mst D ON ISNULL(S.fk_desgid, E.fk_desgid) = D.pk_desgid
                    LEFT JOIN SAL_SalaryType_Mst ST ON ISNULL(S.fk_saltypeid, E.fk_saltypeid) = ST.pk_saltypeid
                    WHERE (ISNULL(E.employeeleftstatus, 'N') = 'N' OR S.pk_salid IS NOT NULL)
                      AND ISNULL(E.fk_anc, 0) > 0
                      AND ISNULL(E.fk_anc_child, 0) > 0
                      AND (
                          S.pk_salid IS NOT NULL
                          OR EXISTS (SELECT 1 FROM SAL_EmployeeHead_Details SH WHERE SH.fk_empid = E.pk_empid AND SH.fk_anc = E.fk_anc)
                      )

                    UNION ALL

                    -- Slot 2: Secondary / Child Scheme (E.fk_anc_child)
                    SELECT E.pk_empid, E.empcode, ISNULL(E.manualempcode, '') AS manualempcode, E.empname,
                           ISNULL(L.locname, '') AS location_name,
                           ISNULL(DP.description, '') AS department,
                           ISNULL(D.designation, '') AS designation,
                           ISNULL(ST.saltype, 'Seventh Pay Scale') AS salary_scale_type,
                           ISNULL(E.stopsalary, 0) AS emp_stopsalary,
                           ISNULL(E.employeeleftstatus, 'N') AS left_status,
                           E.fk_anc_child AS scheme_anc,
                           ISNULL(AH2.Headcode, '') AS scheme_code,
                           ISNULL(AH2.HeadDescription, '') AS scheme_name,
                           ISNULL(F2.fundtype, '') AS fund_name,
                           2 AS scheme_slot,
                           ISNULL(S.fk_controllingid, E.fk_controllingid) AS eff_ctrl_id,
                           ISNULL(S.fk_locid, E.fk_locid) AS eff_loc_id,
                           ISNULL(S.fk_ddoid, E.fk_ddoid) AS eff_ddo_id,
                           ISNULL(S.fk_desgid, E.fk_desgid) AS eff_desig_id,
                           ISNULL(S.fk_deptid, E.fk_deptid) AS eff_dept_id,
                           ISNULL(S.fk_natureid, E.fk_natureid) AS eff_nature_id,
                           COALESCE(S.fk_fundid, E.fk_cfundid, AH2.fk_fundid) AS eff_fund_id,
                           E.fk_cSubGroupId AS eff_group_id,
                           AH2.fk_SchemeGroupId AS acct_group_id,
                           S.pk_salid, S.salcode,
                           ISNULL(S.basic, ISNULL(E.curbasic, 0)) AS basic,
                           ISNULL(S.EarnGross, 0) AS gross,
                           ISNULL(S.TotalDeductions, 0) AS deductions,
                           ISNULL(S.NetPay, 0) AS net_pay,
                           ISNULL(S.locked, 0) AS locked,
                           ISNULL(S.stopsalary, 'N') AS sal_stopsalary,
                           ISNULL(S.salaryno, 1) AS salaryno,
                           ISNULL(S.billno, '') AS billno,
                           ISNULL(S.fk_billid, '') AS fk_billid
                    FROM SAL_Employee_Mst E
                    LEFT JOIN SAL_Salary_Master S
                           ON S.fk_empid = E.pk_empid
                          AND S.fk_monthId = ?
                          AND S.fk_yearId = ?
                          AND ISNULL(S.salaryno, 1) = ?
                          AND S.fk_anc = E.fk_anc_child
                    LEFT JOIN Acct_HeadCode AH2 ON AH2.pk_anc = E.fk_anc_child
                    LEFT JOIN fundtype_master F2 ON F2.pk_fundid = COALESCE(S.fk_fundid, E.fk_cfundid, AH2.fk_fundid)
                    LEFT JOIN Location_Mst L ON ISNULL(S.fk_locid, E.fk_locid) = L.pk_locid
                    LEFT JOIN Department_Mst DP ON ISNULL(S.fk_deptid, E.fk_deptid) = DP.pk_deptid
                    LEFT JOIN SAL_Designation_Mst D ON ISNULL(S.fk_desgid, E.fk_desgid) = D.pk_desgid
                    LEFT JOIN SAL_SalaryType_Mst ST ON ISNULL(S.fk_saltypeid, E.fk_saltypeid) = ST.pk_saltypeid
                    WHERE (ISNULL(E.employeeleftstatus, 'N') = 'N' OR S.pk_salid IS NOT NULL)
                      AND ISNULL(E.fk_anc_child, 0) > 0
                      AND E.fk_anc_child <> ISNULL(E.fk_anc, 0)
                      AND (
                          S.pk_salid IS NOT NULL
                          OR EXISTS (SELECT 1 FROM SAL_EmployeeHead_Details SH WHERE SH.fk_empid = E.pk_empid AND SH.fk_anc = E.fk_anc_child)
                      )
                ) T
                WHERE 1=1
            """
            params = [month, year, salary_no, month, year, salary_no]

            if salary_type == 'S':
                sql += " AND (T.emp_stopsalary = 1 OR T.sal_stopsalary = 'Y')"
            else:
                sql += " AND (T.emp_stopsalary = 0 OR (T.pk_salid IS NOT NULL AND T.sal_stopsalary <> 'Y'))"

            if filters.get('emp_code'):
                sql += " AND T.empcode LIKE ?"
                params.append(f"%{safe_str(filters['emp_code'], 50)}%")
            if filters.get('manual_emp_code'):
                sql += " AND T.manualempcode LIKE ?"
                params.append(f"%{safe_str(filters['manual_emp_code'], 50)}%")
            if filters.get('emp_name'):
                sql += " AND T.empname LIKE ?"
                params.append(f"%{safe_str(filters['emp_name'], 100)}%")
            if filters.get('controlling_id'):
                sql += " AND T.eff_ctrl_id = ?"
                params.append(safe_str(filters['controlling_id'], 25))
            if filters.get('loc_id'):
                sql += " AND T.eff_loc_id = ?"
                params.append(safe_str(filters['loc_id'], 25))
            eff_ddo = HrmsPayrollModel._resolve_effective_bill_ddo(filters.get('controlling_id'), filters.get('ddo_id'))
            if eff_ddo:
                sql += " AND T.eff_ddo_id = ?"
                params.append(eff_ddo)
            if filters.get('desig_id'):
                sql += " AND T.eff_desig_id = ?"
                params.append(safe_str(filters['desig_id'], 25))
            if filters.get('dept_id'):
                sql += " AND T.eff_dept_id = ?"
                params.append(safe_str(filters['dept_id'], 25))
            if filters.get('nature_id'):
                sql += " AND T.eff_nature_id = ?"
                params.append(safe_str(filters['nature_id'], 25))
            if filters.get('fund_id'):
                sql += " AND T.eff_fund_id = ?"
                params.append(safe_str(filters['fund_id'], 25))
            if filters.get('scheme_group_id'):
                sg = safe_int(filters['scheme_group_id'], 0)
                if sg:
                    sql += " AND (TRY_CAST(T.eff_group_id AS INT) = ? OR T.acct_group_id = ?)"
                    params.extend([sg, sg])
            if filters.get('scheme_code_id'):
                sc = safe_int(filters['scheme_code_id'], 0)
                if sc:
                    sql += " AND T.scheme_anc = ?"
                    params.append(sc)

            sql += " ORDER BY T.empcode ASC, T.scheme_slot ASC"
        else:
            sql = """
                SELECT E.pk_empid, E.empcode, ISNULL(E.manualempcode, '') AS manualempcode, E.empname,
                       ISNULL(L.locname, '') AS location_name,
                       ISNULL(DP.description, '') AS department,
                       ISNULL(D.designation, '') AS designation,
                       ISNULL(ST.saltype, 'Seventh Pay Scale') AS salary_scale_type,
                       ISNULL(E.stopsalary, 0) AS emp_stopsalary,
                       ISNULL(E.employeeleftstatus, 'N') AS left_status,
                       ISNULL(S.fk_anc, E.fk_anc) AS scheme_anc,
                       ISNULL(AH.Headcode, '') AS scheme_code,
                       ISNULL(AH.HeadDescription, '') AS scheme_name,
                       ISNULL(F.fundtype, '') AS fund_name,
                       1 AS scheme_slot,
                       S.pk_salid, S.salcode,
                       ISNULL(S.basic, ISNULL(E.curbasic, 0)) AS basic,
                       ISNULL(S.EarnGross, 0) AS gross,
                       ISNULL(S.TotalDeductions, 0) AS deductions,
                       ISNULL(S.NetPay, 0) AS net_pay,
                       ISNULL(S.locked, 0) AS locked,
                       ISNULL(S.stopsalary, 'N') AS sal_stopsalary,
                       ISNULL(S.salaryno, 1) AS salaryno,
                       ISNULL(S.billno, '') AS billno,
                       ISNULL(S.fk_billid, '') AS fk_billid
                FROM SAL_Employee_Mst E
                LEFT JOIN SAL_Salary_Master S
                       ON S.fk_empid = E.pk_empid
                      AND S.fk_monthId = ?
                      AND S.fk_yearId = ?
                      AND ISNULL(S.salaryno, 1) = ?
                LEFT JOIN Acct_HeadCode AH ON AH.pk_anc = ISNULL(S.fk_anc, E.fk_anc)
                LEFT JOIN fundtype_master F ON F.pk_fundid = ISNULL(S.fk_fundid, E.fk_fundid)
                LEFT JOIN Location_Mst L ON ISNULL(S.fk_locid, E.fk_locid) = L.pk_locid
                LEFT JOIN Department_Mst DP ON ISNULL(S.fk_deptid, E.fk_deptid) = DP.pk_deptid
                LEFT JOIN SAL_Designation_Mst D ON ISNULL(S.fk_desgid, E.fk_desgid) = D.pk_desgid
                LEFT JOIN SAL_SalaryType_Mst ST ON ISNULL(S.fk_saltypeid, E.fk_saltypeid) = ST.pk_saltypeid
                WHERE (ISNULL(E.employeeleftstatus, 'N') = 'N' OR S.pk_salid IS NOT NULL)
            """
            params = [month, year, salary_no]

            if salary_type == 'S':
                sql += " AND (ISNULL(E.stopsalary, 0) = 1 OR S.stopsalary = 'Y')"
            else:
                sql += " AND (ISNULL(E.stopsalary, 0) = 0 OR (S.pk_salid IS NOT NULL AND ISNULL(S.stopsalary, 'N') <> 'Y'))"

            if filters.get('emp_code'):
                sql += " AND E.empcode LIKE ?"
                params.append(f"%{safe_str(filters['emp_code'], 50)}%")
            if filters.get('manual_emp_code'):
                sql += " AND ISNULL(E.manualempcode, '') LIKE ?"
                params.append(f"%{safe_str(filters['manual_emp_code'], 50)}%")
            if filters.get('emp_name'):
                sql += " AND E.empname LIKE ?"
                params.append(f"%{safe_str(filters['emp_name'], 100)}%")
            if filters.get('controlling_id'):
                sql += " AND ISNULL(S.fk_controllingid, E.fk_controllingid) = ?"
                params.append(safe_str(filters['controlling_id'], 25))
            if filters.get('loc_id'):
                sql += " AND ISNULL(S.fk_locid, E.fk_locid) = ?"
                params.append(safe_str(filters['loc_id'], 25))
            eff_ddo = HrmsPayrollModel._resolve_effective_bill_ddo(filters.get('controlling_id'), filters.get('ddo_id'))
            if eff_ddo:
                sql += " AND ISNULL(S.fk_ddoid, E.fk_ddoid) = ?"
                params.append(eff_ddo)
            if filters.get('desig_id'):
                sql += " AND ISNULL(S.fk_desgid, E.fk_desgid) = ?"
                params.append(safe_str(filters['desig_id'], 25))
            if filters.get('dept_id'):
                sql += " AND ISNULL(S.fk_deptid, E.fk_deptid) = ?"
                params.append(safe_str(filters['dept_id'], 25))
            if filters.get('nature_id'):
                sql += " AND ISNULL(S.fk_natureid, E.fk_natureid) = ?"
                params.append(safe_str(filters['nature_id'], 25))
            if filters.get('fund_id'):
                sql += " AND ISNULL(S.fk_fundid, E.fk_fundid) = ?"
                params.append(safe_str(filters['fund_id'], 25))
            if filters.get('scheme_group_id'):
                sg = safe_int(filters['scheme_group_id'], 0)
                if sg:
                    sql += " AND (TRY_CAST(E.fk_SubGroupId AS INT) = ? OR AH.fk_SchemeGroupId = ?)"
                    params.extend([sg, sg])
            if filters.get('scheme_code_id'):
                sc = safe_int(filters['scheme_code_id'], 0)
                if sc:
                    sql += " AND ISNULL(S.fk_anc, E.fk_anc) = ?"
                    params.append(sc)

            sql += " ORDER BY E.empcode ASC"

        rows = DB.fetch_all(sql, params)

        not_processed, processed, locked = [], [], []
        for r in rows:
            if not r.get('pk_salid'):
                if (r.get('left_status') or 'N').upper() == 'N':
                    not_processed.append(r)
            elif r.get('locked'):
                locked.append(r)
            else:
                processed.append(r)
        return not_processed, processed, locked, month, year

    @staticmethod
    def _resolve_fin_id_for_date(month, year):
        sal_date = f"{int(year):04d}-{int(month):02d}-01"
        fid = DB.fetch_scalar(
            "SELECT TOP 1 pk_finid FROM SAL_Financial_Year WHERE ? BETWEEN date1 AND date2 ORDER BY date1 DESC",
            [sal_date]
        )
        return fid or HrmsPayrollModel.get_active_fin_id()

    @staticmethod
    def process_auto_salary(emp_ids, month, year, salary_no=1, salary_type='R', user_id='', schemewise=False):
        """
        Process salary for selected employees into SAL_Salary_Master, SAL_SalaryHead_Details,
        SAL_SalaryLoan_Details, and SAL_SalaryInsurance_Details — matching live HAU ERP math.
        Supports both regular emp_id tokens ('ES-2028') and scheme-wise tokens ('ES-2028|360').
        """
        m = safe_int(month, 0, 1, 12)
        y = safe_int(year, 0, 1989, 2100)
        sno = safe_int(salary_no, 1, 1, 5)
        stype = 'Y' if (salary_type or 'R').upper() == 'S' else 'N'
        if not (m and y):
            return 0, 0, 'Valid Month and Year are required.'

        # Parse (emp_id, optional_target_anc) pairs
        targets = []
        for raw in (emp_ids or []):
            s = safe_str(raw, 50)
            if not s:
                continue
            if '|' in s:
                ep, ap = s.split('|', 1)
                ep = safe_str(ep, 25)
                ap_int = safe_int(ap, 0)
                if ep:
                    targets.append((ep, ap_int or None))
            else:
                targets.append((safe_str(s, 25), None))

        if not targets:
            return 0, 0, 'Please select at least one employee from Salary Not Processed list.'

        fin_id = HrmsPayrollModel._resolve_fin_id_for_date(m, y)
        sal_date = f"{y:04d}-{m:02d}-01"
        uid = safe_str(user_id or 'admin', 15)
        dt_id = date_id_15()
        processed_cnt = 0
        skipped_cnt = 0

        for eid, req_anc in targets:
            emp = DB.fetch_one("""
                SELECT pk_empid, empcode, empname, fk_ddoid, fk_locid, fk_cityid, fk_deptid, fk_disid,
                       fk_desgid, fk_pdesgid, fk_natureid, fk_gradeid, fk_fundid, fk_anc,
                       fk_cfundid, fk_anc_child, fk_saltypeid,
                       fk_bankid, bankaccountno, paymode, curbasic, gradepay, stopsalary,
                       employeeleftstatus, level_type, level_name, cell_number, fk_controllingid
                FROM SAL_Employee_Mst WHERE pk_empid = ?
            """, [eid])
            if not emp or (emp.get('employeeleftstatus') or 'N').upper() == 'Y':
                skipped_cnt += 1
                continue

            primary_anc = safe_int(emp.get('fk_anc'), 0)
            child_anc = safe_int(emp.get('fk_anc_child'), 0)
            target_anc = req_anc if req_anc else primary_anc
            is_secondary = bool(child_anc and target_anc and target_anc == child_anc and target_anc != primary_anc)

            # Determine scheme fund_id
            if is_secondary:
                target_fund = safe_str(emp.get('fk_cfundid'), 25)
                if not target_fund and target_anc:
                    target_fund = safe_str(
                        DB.fetch_scalar("SELECT fk_fundid FROM Acct_HeadCode WHERE pk_anc = ?", [target_anc]) or '', 25
                    )
                if not target_fund:
                    target_fund = safe_str(emp.get('fk_fundid'), 25)
            else:
                target_fund = safe_str(emp.get('fk_fundid'), 25)

            # Duplicate check scoped by fk_anc when scheme-aware or two-scheme employee
            if schemewise or req_anc or (child_anc and child_anc != primary_anc):
                exists = DB.fetch_scalar("""
                    SELECT TOP 1 pk_salid FROM SAL_Salary_Master
                    WHERE fk_empid = ? AND fk_monthId = ? AND fk_yearId = ?
                      AND ISNULL(salaryno, 1) = ? AND fk_anc = ?
                """, [eid, m, y, sno, int(target_anc or 0)])
            else:
                exists = DB.fetch_scalar("""
                    SELECT TOP 1 pk_salid FROM SAL_Salary_Master
                    WHERE fk_empid = ? AND fk_monthId = ? AND fk_yearId = ? AND ISNULL(salaryno, 1) = ?
                """, [eid, m, y, sno])
            if exists:
                skipped_cnt += 1
                continue

            # Attendance proration ratio if recorded
            att = DB.fetch_one("""
                SELECT TOP 1 totdays, paiddays FROM SAL_Attendance_Details
                WHERE fk_empid = ? AND fk_monthId = ? AND fk_yearId = ?
            """, [eid, m, y])
            ratio = 1.0
            if att and float(att.get('totdays') or 0) > 0:
                td = float(att['totdays'])
                pd = float(att.get('paiddays') if att.get('paiddays') is not None else td)
                if 0.0 <= pd < td:
                    ratio = pd / td

            # Monthly electricity deduction override (Head 33) — apply ONLY on primary scheme to avoid double-deduction
            elec_amt = 0.0
            if not is_secondary:
                elec_amt = float(DB.fetch_scalar("""
                    SELECT ISNULL(SUM(amount), 0) FROM SAL_ElectricityUnit_Details
                    WHERE fk_empid = ? AND fk_monthid = ? AND fk_yearid = ?
                """, [eid, m, y]) or 0)

            # Employee assigned salary heads strictly scoped to target_anc (deduped by latest Pk_EmpHeadId per head)
            if target_anc and (schemewise or req_anc or (child_anc and child_anc != primary_anc)):
                emp_heads = DB.fetch_all("""
                    SELECT EH.fk_headid, ISNULL(EH.amount, 0) AS amount,
                           H.headtype, ISNULL(H.blocksummation, 0) AS blocksummation,
                           ISNULL(H.prsence_dep, 0) AS prsence_dep
                    FROM (
                        SELECT fk_headid, amount,
                               ROW_NUMBER() OVER (PARTITION BY fk_headid ORDER BY Pk_EmpHeadId DESC) AS rn
                        FROM SAL_EmployeeHead_Details
                        WHERE fk_empid = ? AND fk_anc = ?
                    ) EH
                    INNER JOIN SAL_Head_Mst H ON EH.fk_headid = H.pk_headid
                    WHERE EH.rn = 1 AND ISNULL(H.active, 'Y') = 'Y'
                """, [eid, int(target_anc)])
            else:
                emp_heads = DB.fetch_all("""
                    SELECT EH.fk_headid, ISNULL(EH.amount, 0) AS amount,
                           H.headtype, ISNULL(H.blocksummation, 0) AS blocksummation,
                           ISNULL(H.prsence_dep, 0) AS prsence_dep
                    FROM (
                        SELECT fk_headid, amount,
                               ROW_NUMBER() OVER (PARTITION BY fk_headid ORDER BY Pk_EmpHeadId DESC) AS rn
                        FROM SAL_EmployeeHead_Details
                        WHERE fk_empid = ? AND (? = 0 OR fk_anc = ? OR fk_anc IS NULL OR fk_anc = 0)
                    ) EH
                    INNER JOIN SAL_Head_Mst H ON EH.fk_headid = H.pk_headid
                    WHERE EH.rn = 1 AND ISNULL(H.active, 'Y') = 'Y'
                """, [eid, int(target_anc or 0), int(target_anc or 0)])

            rate_gross = 0.0
            earn_gross = 0.0
            head_ded = 0.0
            head_rows = []
            seen_heads = set()
            scheme_basic_val = None

            for h in emp_heads:
                hid = int(h['fk_headid'])
                seen_heads.add(hid)
                actual_amt = float(h['amount'] or 0)
                if hid == 1:
                    scheme_basic_val = actual_amt
                if hid == 33 and elec_amt > 0:
                    actual_amt = elec_amt
                paid_amt = round(actual_amt * ratio, 0) if (h['headtype'] == 'E' and h['prsence_dep'] and ratio < 1.0) else round(actual_amt, 2)
                head_rows.append((hid, round(actual_amt, 2), paid_amt))
                if not h['blocksummation']:
                    if h['headtype'] == 'E':
                        rate_gross += actual_amt
                        earn_gross += paid_amt
                    elif h['headtype'] == 'D':
                        head_ded += paid_amt

            # Fallback if employee has no SAL_EmployeeHead_Details assigned yet
            if not emp_heads:
                basic_v = float(emp.get('curbasic') or 0)
                gp_v = float(emp.get('gradepay') or 0)
                paid_b = round(basic_v * ratio, 0) if ratio < 1.0 else round(basic_v, 2)
                head_rows.append((1, round(basic_v, 2), paid_b))
                scheme_basic_val = basic_v
                rate_gross += basic_v
                earn_gross += paid_b
                if gp_v > 0:
                    paid_gp = round(gp_v * ratio, 0) if ratio < 1.0 else round(gp_v, 2)
                    head_rows.append((2, round(gp_v, 2), paid_gp))
                    rate_gross += gp_v
                    earn_gross += paid_gp

            if elec_amt > 0 and 33 not in seen_heads:
                head_rows.append((33, round(elec_amt, 2), round(elec_amt, 2)))
                head_ded += round(elec_amt, 2)

            # Income Tax for (emp, month, year, fk_anc) — matches live SAL_IT_Details.fk_anc per scheme
            if target_anc and (schemewise or req_anc or (child_anc and child_anc != primary_anc)):
                it_row = DB.fetch_one("""
                    SELECT TOP 1 ISNULL(IT, 0) AS it_amt, ISNULL(Surcharge, 0) AS sc, ISNULL(EdSurcharge, 0) AS ec
                    FROM SAL_IT_Details
                    WHERE fk_empid = ? AND fk_monthid = ? AND fk_yearid = ? AND fk_anc = ?
                    ORDER BY pk_itid DESC
                """, [eid, m, y, int(target_anc)])
                if not it_row and not is_secondary:
                    it_row = DB.fetch_one("""
                        SELECT TOP 1 ISNULL(IT, 0) AS it_amt, ISNULL(Surcharge, 0) AS sc, ISNULL(EdSurcharge, 0) AS ec
                        FROM SAL_IT_Details
                        WHERE fk_empid = ? AND fk_monthid = ? AND fk_yearid = ? AND (fk_anc IS NULL OR fk_anc = 0)
                        ORDER BY pk_itid DESC
                    """, [eid, m, y])
            else:
                it_row = DB.fetch_one("""
                    SELECT TOP 1 ISNULL(IT, 0) AS it_amt, ISNULL(Surcharge, 0) AS sc, ISNULL(EdSurcharge, 0) AS ec
                    FROM SAL_IT_Details
                    WHERE fk_empid = ? AND fk_monthid = ? AND fk_yearid = ?
                    ORDER BY pk_itid DESC
                """, [eid, m, y])
            it_amt = float(it_row['it_amt']) if it_row else 0.0
            csur = float(it_row['sc']) if it_row else 0.0
            ecess = float(it_row['ec']) if it_row else 0.0

            # Active non-suppressed loans & insurances — ONLY deduct on Primary Scheme (live parity: never double-deducted on child scheme)
            loan_ded = 0.0
            loan_rows = []
            ins_ded = 0.0
            ins_rows = []
            if not is_secondary:
                loans = DB.fetch_all("""
                    SELECT M.pk_lid, M.fk_headid, ISNULL(D.lamount, 0) AS lamount, ISNULL(D.balAmount, 0) AS balAmount,
                           ISNULL(D.noOfInstalments, 0) AS noOfInstalments, ISNULL(D.InstalmentAmount, 0) AS InstalmentAmount,
                           ISNULL(D.leftInstalments, 0) AS leftInstalments
                    FROM SAL_LoanTransaction_Mst M
                    INNER JOIN SAL_LoanTransaction_Details D ON M.pk_lid = D.fk_lid
                    WHERE M.fk_empid = ? AND ISNULL(D.balAmount, 0) > 0 AND ISNULL(D.suppress, 0) = 0
                """, [eid])
                for ln in loans:
                    inst = min(float(ln['InstalmentAmount'] or 0), float(ln['balAmount'] or 0))
                    if inst > 0:
                        loan_ded += inst
                        loan_rows.append((ln['pk_lid'], ln['fk_headid'], round(inst, 2), ln['lamount'], ln['balAmount'], ln['noOfInstalments'], ln['InstalmentAmount'], ln['leftInstalments']))

                insurances = DB.fetch_all("""
                    SELECT pk_insid, fk_headid, ISNULL(monthlyInstalment, 0) AS amt, ISNULL(TotInstalment, 0) AS tot_inst
                    FROM SAL_InsuranceTransaction_Details
                    WHERE fk_empid = ? AND ISNULL(suppress, 0) = 0
                      AND (LastInsDate IS NULL OR LastInsDate >= ?)
                """, [eid, sal_date])
                for ins in insurances:
                    amt = float(ins['amt'] or 0)
                    if amt > 0:
                        ins_ded += amt
                        ins_rows.append((ins['pk_insid'], ins['fk_headid'], round(amt, 2), ins['tot_inst']))

            total_ded = round(head_ded + it_amt + csur + ecess + loan_ded + ins_ded, 2)
            gross_total = round(earn_gross, 2)
            net_pay = round(gross_total - total_ded, 2)
            final_basic = float(scheme_basic_val) if scheme_basic_val is not None else float(emp.get('curbasic') or 0)

            new_sal_id = next_prefixed_id('SAL_Salary_Master', 'pk_salid', 'VC-')
            num_part = new_sal_id.split('-', 1)[1] if '-' in new_sal_id else new_sal_id
            salcode = f"VCSAL-{num_part}"

            DB.execute("""
                INSERT INTO SAL_Salary_Master
                    (pk_salid, salcode, dated, fk_monthId, fk_yearId, fk_pmonthId, fk_pyearId, fk_finid,
                     fk_empid, fk_ddoid, fk_locid, fk_cityid, fk_deptid, fk_disid, fk_desgid, fk_pdesgid,
                     fk_natureid, fk_gradeid, fk_fundid, fk_anc, fk_saltypeid, fk_bankid, bankacno, paymode,
                     basic, gradepay, billno, IT, CsurCharge, OtherSCharge, ECessCharge, ProfTax,
                     RateGross, EarnGross, LoanDedAmt, InsDedAmt, TotalDeductions,
                     ArrearGross, ArrearTotDed, NetArrear, GrossTotal, NetPay,
                     stopsalary, suspended, promotion, ondeputation, SalTran, AuditTran, BudTran, locked,
                     remarks, ELDays, ElAmount, fk_insUserID, fk_updUserID, fk_insDateID, fk_updDateID,
                     isProcess, level_type, level_name, cell_number, fk_controllingid, salaryno)
                VALUES
                    (?, ?, ?, ?, ?, ?, ?, ?,
                     ?, ?, ?, ?, ?, ?, ?, ?,
                     ?, ?, ?, ?, ?, ?, ?, ?,
                     ?, ?, '0', ?, ?, 0, ?, 0,
                     ?, ?, ?, ?, ?,
                     0, 0, 0, ?, ?,
                     ?, 0, 0, 0, 'P', 'P', 'P', 0,
                     '', 0, 0, ?, ?, ?, ?,
                     1, ?, ?, ?, ?, ?)
            """, [
                new_sal_id, salcode, sal_date, m, y, m, y, fin_id,
                eid, emp.get('fk_ddoid') or '', emp.get('fk_locid') or '', emp.get('fk_cityid') or 'VC-1',
                emp.get('fk_deptid') or '', emp.get('fk_disid'), emp.get('fk_desgid') or '', emp.get('fk_pdesgid') or emp.get('fk_desgid') or '',
                emp.get('fk_natureid') or '', emp.get('fk_gradeid') or '', target_fund,
                int(target_anc or 0), int(emp.get('fk_saltypeid') or 6),
                emp.get('fk_bankid'), emp.get('bankaccountno') or '', (emp.get('paymode') or 'B')[:1],
                final_basic, float(emp.get('gradepay') or 0),
                round(it_amt, 2), round(csur, 2), round(ecess, 2),
                round(rate_gross, 2), round(earn_gross, 2), round(loan_ded, 2), round(ins_ded, 2), total_ded,
                gross_total, net_pay,
                stype, uid, uid, dt_id, dt_id,
                emp.get('level_type'), emp.get('level_name'), emp.get('cell_number'),
                emp.get('fk_controllingid'), sno
            ])

            for hid, act_a, paid_a in head_rows:
                DB.execute("""
                    INSERT INTO SAL_SalaryHead_Details (fk_salid, fk_headid, actual_amount, paid_amount, fk_updDateID, remarks)
                    VALUES (?, ?, ?, ?, ?, '')
                """, [new_sal_id, hid, act_a, paid_a, dt_id])

            for lid, lhid, amt, lamt, bal, ninst, iamt, linst in loan_rows:
                DB.execute("""
                    INSERT INTO SAL_SalaryLoan_Details
                        (fk_salid, fk_lid, fk_headid, amount, lamount, balAmount, noOfInstalments, InstalmentAmount, leftInstalments, fk_updDateID)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """, [new_sal_id, lid, lhid, amt, lamt, bal, ninst, iamt, linst, dt_id])

            for ins_id, ihid, amt, tinst in ins_rows:
                DB.execute("""
                    INSERT INTO SAL_SalaryInsurance_Details
                        (fk_salid, fk_insid, amount, TotInstalment, fk_headid, fk_updDateID)
                    VALUES (?, ?, ?, ?, ?, ?)
                """, [new_sal_id, ins_id, amt, tinst, ihid, dt_id])

            processed_cnt += 1

        msg = f'Salary processed successfully for {processed_cnt} employee(s).'
        if skipped_cnt:
            msg += f' ({skipped_cnt} already processed or ineligible skipped.)'
        return processed_cnt, skipped_cnt, msg

    @staticmethod
    def unprocess_auto_salary(sal_ids):
        """
        Unprocess unlocked (locked = 0) salary records cleanly. Locked records are strictly protected.
        """
        clean_ids = [safe_str(s, 30) for s in (sal_ids or []) if safe_str(s, 30)]
        if not clean_ids:
            return 0, 0, 'Please select at least one employee from Salary Processed list.'

        unprocessed_cnt = 0
        locked_cnt = 0
        for sid in clean_ids:
            row = DB.fetch_one("SELECT pk_salid, ISNULL(locked, 0) AS locked FROM SAL_Salary_Master WHERE pk_salid = ?", [sid])
            if not row:
                continue
            if row['locked']:
                locked_cnt += 1
                continue
            DB.execute("DELETE FROM SAL_SalaryHead_Details WHERE fk_salid = ?", [sid])
            DB.execute("DELETE FROM SAL_SalaryLoan_Details WHERE fk_salid = ?", [sid])
            DB.execute("DELETE FROM SAL_SalaryInsurance_Details WHERE fk_salid = ?", [sid])
            DB.execute("DELETE FROM SAL_SalaryLeaveBalance_Details WHERE fk_salid = ?", [sid])
            DB.execute("DELETE FROM SAL_salary_Nominee_Trn WHERE fk_salid = ?", [sid])
            DB.execute("DELETE FROM SAL_Salary_Master WHERE pk_salid = ? AND ISNULL(locked, 0) = 0", [sid])
            unprocessed_cnt += 1

        if unprocessed_cnt and not locked_cnt:
            return unprocessed_cnt, 0, f'Salary unprocessed successfully for {unprocessed_cnt} employee(s).'
        if locked_cnt and not unprocessed_cnt:
            return 0, locked_cnt, f'Cannot unprocess {locked_cnt} locked salary record(s).'
        return unprocessed_cnt, locked_cnt, f'Unprocessed {unprocessed_cnt} employee(s); {locked_cnt} locked record(s) skipped.'

    @staticmethod
    def get_salary_bills(filters):
        sql = """
            SELECT TOP 100 B.pk_billid AS id, B.billno, ISNULL(B.manualbillno,'') AS manualbillno,
                   CONVERT(VARCHAR(10), B.dated, 120) AS dated, B.fk_monthId, B.fk_yearId,
                   ISNULL(DDO.Description,'') AS ddo, ISNULL(F.fundtype,'') AS fund_type,
                   ISNULL(B.billamount,0) AS billamount, ISNULL(B.passed,0) AS passed, ISNULL(B.lock,0) AS locked,
                   ISNULL(B.remarks,'') AS remarks
            FROM SAL_Salary_Bill_Mst B
            LEFT JOIN DDO_Mst DDO ON B.fk_ddoid = DDO.pk_ddoid
            LEFT JOIN fundtype_master F ON B.fk_fundid = F.pk_fundid
            WHERE 1=1
        """
        params = []
        if filters.get('month'):
            sql += " AND B.fk_monthId = ?"
            params.append(safe_int(filters['month'], 0))
        if filters.get('year'):
            sql += " AND B.fk_yearId = ?"
            params.append(safe_int(filters['year'], 0))
        if filters.get('ddo_id'):
            sql += " AND B.fk_ddoid = ?"
            params.append(safe_str(filters['ddo_id'], 25))
        sql += " ORDER BY B.dated DESC, B.pk_billid DESC"
        return DB.fetch_all(sql, params)

    # ==========================================================================
    # SALARY BILL CREATION (EXACT LIVE SAL_Salary_Bill_Creation.aspx WORKFLOW)
    # ==========================================================================
    @staticmethod
    def _resolve_effective_bill_ddo(controlling_id, ddo_id):
        """
        Matches live SAL_Salary_Bill_Creation.aspx: HOD sub-DDOs (e.g. [175] HOD, Math & Stats)
        have isparent=0 and 0 direct payroll rows; salaries/bills belong to the Controlling Office's
        parent drawing DDO (e.g. [185] A&AO, COBS&H).
        """
        did = safe_str(ddo_id, 25)
        cid = safe_str(controlling_id, 25)
        if not did:
            return ''
        is_payroll_ddo = DB.fetch_scalar("""
            SELECT CASE WHEN EXISTS (SELECT 1 FROM DDO_Mst WHERE pk_ddoid = ? AND ISNULL(isparent, 0) = 1)
                          OR EXISTS (SELECT 1 FROM SAL_Salary_Master WHERE fk_ddoid = ?)
                        THEN 1 ELSE 0 END
        """, [did, did])
        if is_payroll_ddo:
            return did
        if cid:
            parent_ddo = DB.fetch_scalar(
                "SELECT TOP 1 pk_ddoid FROM DDO_Mst WHERE fk_Controllid = ? AND ISNULL(isparent, 0) = 1",
                [cid]
            )
            return safe_str(parent_ddo, 25) if parent_ddo else ''
        return ''

    @staticmethod
    def get_salary_bill_creation_data(filters):
        now = datetime.now()
        month = safe_int(filters.get('month'), now.month, 1, 12)
        year = safe_int(filters.get('year'), now.year, 1989, 2100)
        bill_type = 'S' if (filters.get('bill_type') or 'R').upper() == 'S' else 'R'
        eff_ddo_id = HrmsPayrollModel._resolve_effective_bill_ddo(filters.get('controlling_id'), filters.get('ddo_id'))

        sort_map = {
            'manualempcode': 'E.manualempcode, E.empcode',
            'empname': 'E.empname, E.empcode',
            'fk_locid': 'S.fk_locid, E.empname',
            'fk_deptid': 'S.fk_deptid, E.empname',
            'fk_desgid': 'S.fk_desgid, E.empname',
            'fk_natureid': 'S.fk_natureid, E.empname',
            'fk_cityid': 'S.fk_cityid, E.empname',
        }
        order_by = sort_map.get(filters.get('sort_by') or 'manualempcode', 'E.manualempcode, E.empcode')

        # 1. Grid 1: List of Employee (Salary Processed — unlocked & not yet attached to any bill)
        emp_sql = """
            SELECT TOP 1000
                   S.pk_salid, S.fk_empid, E.empcode, ISNULL(E.manualempcode, '') AS manualempcode,
                   E.empname, ISNULL(D.designation, '') AS designation,
                   ISNULL(F.fundtype, '') AS fund_type,
                   ISNULL(AH.Headcode, '') AS scheme_code,
                   CASE UPPER(LTRIM(RTRIM(ISNULL(GPF.PFType, ''))))
                        WHEN 'G' THEN 'GPF'
                        WHEN 'P' THEN 'NPS'
                        WHEN 'C' THEN 'CPF'
                        ELSE ''
                   END AS pf_type,
                   ISNULL(S.EarnGross, 0) AS earn_gross,
                   ISNULL(S.TotalDeductions, 0) AS total_deductions,
                   ISNULL(S.NetPay, 0) AS net_pay
            FROM SAL_Salary_Master S
            INNER JOIN SAL_Employee_Mst E ON S.fk_empid = E.pk_empid
            LEFT JOIN fundtype_master F ON S.fk_fundid = F.pk_fundid
            LEFT JOIN Acct_HeadCode AH ON S.fk_anc = AH.pk_anc
            LEFT JOIN SAL_Designation_Mst D ON S.fk_desgid = D.pk_desgid
            OUTER APPLY (
                SELECT TOP 1 G.PFType
                FROM gpf_employee_details G
                WHERE G.fk_empid = E.pk_empid
                ORDER BY G.PK_Id DESC
            ) GPF
            WHERE S.fk_monthId = ? AND S.fk_yearId = ?
              AND ISNULL(S.locked, 0) = 0
              AND (S.fk_billid IS NULL OR LTRIM(RTRIM(S.fk_billid)) = '')
        """
        emp_params = [month, year]
        if bill_type == 'S':
            emp_sql += " AND S.stopsalary = 'Y'"
        else:
            emp_sql += " AND ISNULL(S.stopsalary, 'N') <> 'Y'"
        if filters.get('controlling_id'):
            emp_sql += " AND S.fk_controllingid = ?"
            emp_params.append(safe_str(filters['controlling_id'], 25))
        if eff_ddo_id:
            emp_sql += " AND S.fk_ddoid = ?"
            emp_params.append(eff_ddo_id)
        if filters.get('fund_id'):
            emp_sql += " AND S.fk_fundid = ?"
            emp_params.append(safe_str(filters['fund_id'], 25))
        if filters.get('scheme_group_id'):
            sg = safe_int(filters['scheme_group_id'], 0)
            if sg:
                emp_sql += " AND (AH.fk_SchemeGroupId = ? OR (S.fk_anc = E.fk_anc AND TRY_CAST(E.fk_SubGroupId AS INT) = ?) OR (S.fk_anc = E.fk_anc_child AND TRY_CAST(E.fk_cSubGroupId AS INT) = ?))"
                emp_params.extend([sg, sg, sg])
        if filters.get('scheme_code_id'):
            sc = safe_int(filters['scheme_code_id'], 0)
            if sc:
                emp_sql += " AND S.fk_anc = ?"
                emp_params.append(sc)
        emp_sql += f" ORDER BY {order_by}"
        processed_emps = DB.fetch_all(emp_sql, emp_params)

        # Helper to fetch Grid 2 (lock=0) and Grid 3 (lock=1)
        def _fetch_bills(is_locked):
            bsql = """
                SELECT TOP 200
                       B.pk_billid, B.billno, ISNULL(B.manualbillno, '') AS manualbillno,
                       CONVERT(VARCHAR(10), B.dated, 103) AS bill_date,
                       B.fk_monthId, B.fk_yearId,
                       ISNULL(DDO.Description, B.fk_ddoid) AS ddo_name,
                       ISNULL(F.fundtype, '') AS fund_type,
                       ISNULL(AH.Headcode, '') AS scheme_code,
                       ISNULL(AH.HeadDescription, '') AS scheme_desc,
                       CASE UPPER(LTRIM(RTRIM(ISNULL(B.pftype, ''))))
                            WHEN 'G' THEN 'GPF'
                            WHEN 'P' THEN 'NPS'
                            WHEN 'C' THEN 'CPF'
                            ELSE 'ALL'
                       END AS pf_type,
                       ISNULL(B.billtype, 'R') AS billtype,
                       ISNULL(B.lock, 0) AS locked,
                       ISNULL(B.passed, 0) AS passed,
                       ISNULL(B.IsReject, 0) AS is_reject,
                       ISNULL(AB.AuditorStatus, '') AS auditor_status,
                       ISNULL(AB.IsReject, 0) AS acct_reject,
                       ISNULL(AB.AuditorRemarks, '') AS auditor_remarks,
                       ISNULL(AB.scroll_no, '') AS scroll_no,
                       ISNULL(AGG.emp_count, 0) AS emp_count,
                       ISNULL(AGG.total_gross, 0) AS total_gross,
                       ISNULL(AGG.total_ded, 0) AS total_ded,
                       ISNULL(AGG.total_net, ISNULL(B.billamount, 0)) AS total_net
                FROM SAL_Salary_Bill_Mst B
                LEFT JOIN DDO_Mst DDO ON B.fk_ddoid = DDO.pk_ddoid
                LEFT JOIN fundtype_master F ON B.fk_fundid = F.pk_fundid
                LEFT JOIN Acct_HeadCode AH ON ISNULL(B.fk_anc_budgent, B.fk_anc) = AH.pk_anc
                LEFT JOIN Acct_Bill_Master AB ON B.manualbillno = AB.Pk_BillId
                OUTER APPLY (
                    SELECT COUNT(*) AS emp_count,
                           SUM(ISNULL(S.EarnGross, 0)) AS total_gross,
                           SUM(ISNULL(S.TotalDeductions, 0)) AS total_ded,
                           SUM(ISNULL(S.NetPay, 0)) AS total_net
                    FROM SAL_Salary_Master S
                    WHERE S.fk_billid = B.pk_billid
                ) AGG
                WHERE B.fk_monthId = ? AND B.fk_yearId = ? AND ISNULL(B.lock, 0) = ?
            """
            bparams = [month, year, 1 if is_locked else 0]
            if filters.get('bill_type'):
                bsql += " AND ISNULL(B.billtype, 'R') = ?"
                bparams.append(bill_type)
            if filters.get('controlling_id'):
                bsql += " AND B.fk_controllingid = ?"
                bparams.append(safe_str(filters['controlling_id'], 25))
            if eff_ddo_id:
                bsql += " AND B.fk_ddoid = ?"
                bparams.append(eff_ddo_id)
            if filters.get('fund_id'):
                bsql += " AND B.fk_fundid = ?"
                bparams.append(safe_str(filters['fund_id'], 25))
            bsql += " ORDER BY B.dated DESC, B.pk_billid DESC"
            return DB.fetch_all(bsql, bparams)

        return processed_emps, _fetch_bills(False), _fetch_bills(True), month, year

    @staticmethod
    def _next_bill_seq_no(table_name, col_name, prefix):
        """Safely compute next sequential bill number for prefixes containing T-SQL bracket chars like [Plan]."""
        rows = DB.fetch_all(
            f"SELECT {col_name} AS bno FROM {table_name} WHERE LEFT({col_name}, LEN(?)) = ?",
            [prefix, prefix],
        ) or []
        max_seq = 0
        existing = set()
        plen = len(prefix)
        for r in rows:
            bno = str(r.get('bno') or '').strip()
            existing.add(bno)
            tail = bno[plen:]
            if tail.isdigit():
                val = int(tail)
                if val > max_seq:
                    max_seq = val
        seq = max_seq + 1
        while f"{prefix}{seq}" in existing:
            seq += 1
        return f"{prefix}{seq}"

    @staticmethod
    def create_salary_bill(sal_ids, filters, user_id):
        clean_ids = [safe_str(s, 30) for s in (sal_ids or []) if safe_str(s, 30)]
        if not clean_ids:
            return False, None, 'Please select at least one employee from List of Employee (Salary Processed).'

        month = safe_int(filters.get('month'), 0, 1, 12)
        year = safe_int(filters.get('year'), 0, 1989, 2100)
        ctrl_id = safe_str(filters.get('controlling_id'), 25)
        fund_id = safe_str(filters.get('fund_id'), 25)
        budget_ddo = safe_str(filters.get('budget_ddo_id'), 25)
        sub_dept = safe_str(filters.get('sub_dept_id'), 25)
        budget_fund = safe_str(filters.get('budget_fund_id'), 25) or fund_id
        budget_anc = safe_int(filters.get('budget_anc_id'), 0)
        bill_type = 'S' if (filters.get('bill_type') or 'R').upper() == 'S' else 'R'

        if not (month and year and ctrl_id and fund_id):
            return False, None, 'Controlling Office, Fund Type, Month and Year are required.'
        if not (budget_ddo and budget_ddo != '0' and sub_dept and sub_dept != '0' and budget_fund and budget_anc):
            return False, None, 'Budget Department, Sub-Department, Budget Fund Type and Budget Scheme are required.'

        # Fetch eligible unbilled unlocked salary rows
        eligible = []
        for sid in clean_ids:
            row = DB.fetch_one("""
                SELECT S.pk_salid, S.fk_empid, S.fk_ddoid, S.fk_locid, S.fk_fundid, S.fk_anc,
                       S.fk_controllingid, ISNULL(S.EarnGross, 0) AS gross, ISNULL(S.NetPay, 0) AS net_pay,
                       (SELECT TOP 1 G.PFType FROM gpf_employee_details G WHERE G.fk_empid = S.fk_empid ORDER BY G.PK_Id DESC) AS pftype
                FROM SAL_Salary_Master S
                WHERE S.pk_salid = ? AND ISNULL(S.locked, 0) = 0
                  AND (S.fk_billid IS NULL OR LTRIM(RTRIM(S.fk_billid)) = '')
            """, [sid])
            if row:
                eligible.append(row)

        if not eligible:
            return False, None, 'No eligible unbilled processed salary records were found in selection.'

        first = eligible[0]
        eff_ddo = HrmsPayrollModel._resolve_effective_bill_ddo(ctrl_id, filters.get('ddo_id'))
        ddo_id = eff_ddo or first.get('fk_ddoid') or budget_ddo
        loc_id = first.get('fk_locid') or 'VC-3'
        anc_id = budget_anc or int(first.get('fk_anc') or 0)

        # Build live billno format: M-YYYY-[Fund4]-{Headcode}-{Alias}-Seq
        fund_name = DB.fetch_scalar("SELECT fundtype FROM fundtype_master WHERE pk_fundid = ?", [fund_id]) or 'Plan'
        fund_short = safe_str(fund_name, 4)
        headcode = safe_str(DB.fetch_scalar("SELECT Headcode FROM Acct_HeadCode WHERE pk_anc = ?", [anc_id]) or anc_id, 15)
        ctrl_row = DB.fetch_one("SELECT description, Alias FROM Sal_ControllingOffice_Mst WHERE pk_Controllid = ?", [ctrl_id]) or {}
        alias = safe_str(ctrl_row.get('Alias'), 10)
        if not alias:
            words = [w[0].upper() for w in (ctrl_row.get('description') or 'HAU').split() if w and w[0].isalnum()]
            alias = ''.join(words)[:4] or 'HAU'

        seq_prefix = f"{month}-{year}-[{fund_short}]-{{{headcode}}}-{{{alias}}}-"
        billno = HrmsPayrollModel._next_bill_seq_no('SAL_Salary_Bill_Mst', 'billno', seq_prefix)

        pf_set = {safe_str(r.get('pftype'), 1).upper() for r in eligible if safe_str(r.get('pftype'), 1)}
        bill_pftype = next(iter(pf_set)) if len(pf_set) == 1 else ' '
        total_net = round(sum(float(r['net_pay'] or 0) for r in eligible), 2)

        new_bill_id = next_prefixed_id('SAL_Salary_Bill_Mst', 'pk_billid', 'CB-')
        fin_id = HrmsPayrollModel._resolve_fin_id_for_date(month, year)
        uid = safe_str(user_id or 'admin', 15)
        dt_id = date_id_15()

        DB.execute("""
            INSERT INTO SAL_Salary_Bill_Mst
                (pk_billid, billno, manualbillno, dated, fk_monthId, fk_yearId, fk_finid,
                 fk_ddoid, fk_fundid, fk_anc, fk_locid, remarks,
                 passed, acctran, lock, sallock, epflock,
                 fk_insUserID, fk_updUserID, fk_insDateID, fk_updDateID,
                 pftype, billamount, billtype,
                 fk_controllingid, fk_sub_deptId, fk_budget_deptId, IsReject,
                 fk_fundid_budget, fk_anc_budgent)
            VALUES
                (?, ?, NULL, GETDATE(), ?, ?, ?,
                 ?, ?, ?, ?, '',
                 0, 0, 0, 0, 0,
                 ?, ?, ?, ?,
                 ?, ?, ?,
                 ?, ?, ?, 0,
                 ?, ?)
        """, [
            new_bill_id, billno, month, year, fin_id,
            ddo_id, fund_id, anc_id, loc_id,
            uid, uid, dt_id, dt_id,
            bill_pftype, total_net, bill_type,
            ctrl_id, sub_dept, budget_ddo,
            budget_fund, budget_anc
        ])

        for r in eligible:
            DB.execute("""
                UPDATE SAL_Salary_Master
                SET fk_billid = ?, billno = ?, fk_updUserID = ?, fk_updDateID = ?
                WHERE pk_salid = ? AND ISNULL(locked, 0) = 0
            """, [new_bill_id, billno, uid, dt_id, r['pk_salid']])

        return True, new_bill_id, f'Salary Bill {billno} created for {len(eligible)} employee(s) (Net Rs. {total_net:,.2f}).'

    @staticmethod
    def delete_salary_bill(bill_id):
        bid = safe_str(bill_id, 30)
        if not bid:
            return False, 'Invalid Bill ID.'
        row = DB.fetch_one("SELECT pk_billid, billno, ISNULL(lock, 0) AS locked FROM SAL_Salary_Bill_Mst WHERE pk_billid = ?", [bid])
        if not row:
            return False, 'Salary Bill not found.'
        if row['locked']:
            return False, f"Cannot delete Salary Bill {row['billno']} — already sent for Pre Audit."
        DB.execute("UPDATE SAL_Salary_Master SET fk_billid = NULL, billno = '0' WHERE fk_billid = ? AND ISNULL(locked, 0) = 0", [bid])
        DB.execute("DELETE FROM SAL_Salary_Bill_Mst WHERE pk_billid = ? AND ISNULL(lock, 0) = 0", [bid])
        return True, f"Salary Bill {row['billno']} deleted and employees returned to Salary Processed list."

    @staticmethod
    def send_salary_bills_to_pre_audit(bill_ids, auditor_type, auditor_id, user_id):
        clean_ids = [safe_str(b, 30) for b in (bill_ids or []) if safe_str(b, 30)]
        aid = safe_int(auditor_id, 0)
        if not clean_ids:
            return 0, 0, 'Please select at least one Salary Bill from Not Sent for Pre Audit list.'
        if not aid:
            return 0, 0, 'Please select an Auditor before sending to Pre Audit.'

        aud = DB.fetch_one("SELECT Pk_auditorId, AuditorType, Fk_userId FROM Acct_Auditor_Mst WHERE Pk_auditorId = ?", [aid])
        if not aud:
            return 0, 0, 'Selected Auditor was not found.'

        is_ext = 1 if (auditor_type or aud.get('AuditorType') or 'I').upper() == 'E' else 0
        aud_uid = safe_str(aud.get('Fk_userId'), 25)
        uid = safe_str(user_id or 'admin', 15)
        dt_id = date_id_15()
        sent_cnt = 0
        skipped_cnt = 0

        for bid in clean_ids:
            b = DB.fetch_one("SELECT * FROM SAL_Salary_Bill_Mst WHERE pk_billid = ?", [bid])
            if not b or b.get('lock'):
                skipped_cnt += 1
                continue

            agg = DB.fetch_one("""
                SELECT COUNT(*) AS cnt,
                       ISNULL(SUM(EarnGross), 0) AS gross,
                       ISNULL(SUM(NetPay), 0) AS net_pay
                FROM SAL_Salary_Master WHERE fk_billid = ?
            """, [bid]) or {'cnt': 0, 'gross': 0, 'net_pay': 0}

            acct_bill_id = next_prefixed_id('Acct_Bill_Master', 'Pk_BillId', 'CB-')
            m_name = DB.fetch_scalar("SELECT descriptiion FROM Month_Mst WHERE pk_MonthId = ?", [b['fk_monthId']]) or str(b['fk_monthId'])
            remarks = f"Pay for the month of {m_name} {b['fk_yearId']}"
            sector_id = safe_int(b.get('fk_sub_deptId'), 1) or 1
            budget_ddo = safe_str(b.get('fk_budget_deptId') or b.get('fk_ddoid'), 25)
            fund_b = safe_str(b.get('fk_fundid_budget') or b.get('fk_fundid'), 25)
            anc_b = int(b.get('fk_anc_budgent') or b.get('fk_anc') or 0)

            DB.execute("""
                INSERT INTO Acct_Bill_Master
                    (Pk_BillId, Fk_BillTypeId, Fk_FundId, Fk_Anc, fk_locid, Fk_FinId, Fk_SectorId, Fk_ddoId,
                     Remarks, ManualVoucherNo, ManualBillNo, BillDate, CreateBillDate, BillAmount, TaxTotal,
                     Fk_InsUserId, Fk_UpdUserId, CreatedTime, AutogenerateBillNo,
                     IsSenttoAcc, GrossBillAmount, IsBillSubmit, IsFinalApproved, IsReject,
                     AuditorStatus, IsExternalAuditor, AuditorId, AuditorRemarks,
                     Fk_MonthId, Fk_YearId, Sal_BillType, Is_ExGratia, fk_APPDDOID)
                VALUES
                    (?, 7, ?, ?, ?, ?, ?, ?,
                     ?, '', ?, GETDATE(), GETDATE(), ?, 0,
                     ?, ?, GETDATE(), ?,
                     0, ?, 1, 0, 0,
                     'P', ?, ?, '',
                     ?, ?, ?, 0, ?)
            """, [
                acct_bill_id, fund_b, anc_b, b.get('fk_locid') or 'VC-3', b['fk_finid'], sector_id, budget_ddo,
                remarks, b['billno'], float(agg['net_pay'] or b.get('billamount') or 0),
                uid, uid, b['billno'],
                float(agg['gross'] or 0),
                is_ext, aud_uid,
                b['fk_monthId'], b['fk_yearId'], b.get('billtype') or 'R', b.get('fk_ddoid')
            ])

            DB.execute("""
                INSERT INTO Acct_AuditorApproval_Details (Fk_BillId, BillStatus, Auditor_Remarks, Status_Date, Fk_AuditorId)
                VALUES (?, 'P', '', GETDATE(), ?)
            """, [acct_bill_id, aid])

            DB.execute("""
                UPDATE SAL_Salary_Bill_Mst
                SET lock = 1, manualbillno = ?, IsReject = 0, fk_updUserID = ?, fk_updDateID = ?
                WHERE pk_billid = ?
            """, [acct_bill_id, uid, dt_id, bid])

            DB.execute("""
                UPDATE SAL_Salary_Master
                SET locked = 1, fk_updUserID = ?, fk_updDateID = ?
                WHERE fk_billid = ?
            """, [uid, dt_id, bid])

            sent_cnt += 1

        msg = f'{sent_cnt} Salary Bill(s) sent to Pre Audit and locked successfully.'
        if skipped_cnt:
            msg += f' ({skipped_cnt} already locked skipped.)'
        return sent_cnt, skipped_cnt, msg

    @staticmethod
    def get_salary_bill_print_data(bill_ids):
        clean_ids = [safe_str(b, 30) for b in (bill_ids or []) if safe_str(b, 30)]
        if not clean_ids:
            return [], []
        placeholders = ','.join(['?'] * len(clean_ids))
        bills = DB.fetch_all(f"""
            SELECT B.pk_billid, B.billno, ISNULL(B.manualbillno, '') AS manualbillno,
                   CONVERT(VARCHAR(10), B.dated, 103) AS bill_date,
                   B.fk_monthId, B.fk_yearId,
                   ISNULL(M.descriptiion, CAST(B.fk_monthId AS VARCHAR(10))) AS month_name,
                   ISNULL(C.description, '') AS controlling_office,
                   ISNULL(DDO.Description, B.fk_ddoid) AS ddo_name,
                   ISNULL(F.fundtype, '') AS fund_type,
                   ISNULL(AH.Headcode, '') + ' | ' + ISNULL(AH.HeadDescription, '') AS scheme_name
            FROM SAL_Salary_Bill_Mst B
            LEFT JOIN Month_Mst M ON B.fk_monthId = M.pk_MonthId
            LEFT JOIN Sal_ControllingOffice_Mst C ON B.fk_controllingid = C.pk_Controllid
            LEFT JOIN DDO_Mst DDO ON B.fk_ddoid = DDO.pk_ddoid
            LEFT JOIN fundtype_master F ON B.fk_fundid = F.pk_fundid
            LEFT JOIN Acct_HeadCode AH ON ISNULL(B.fk_anc_budgent, B.fk_anc) = AH.pk_anc
            WHERE B.pk_billid IN ({placeholders})
            ORDER BY B.billno
        """, clean_ids)
        rows = DB.fetch_all(f"""
            SELECT S.fk_billid, B.billno, E.empcode, E.empname, ISNULL(D.designation, '') AS designation,
                   ISNULL(DP.description, '') AS department,
                   CASE UPPER(LTRIM(RTRIM(ISNULL(GPF.PFType, ''))))
                        WHEN 'G' THEN 'GPF' WHEN 'P' THEN 'NPS' WHEN 'C' THEN 'CPF' ELSE ''
                   END AS pf_type,
                   ISNULL(S.basic, 0) AS basic, ISNULL(S.EarnGross, 0) AS gross,
                   ISNULL(S.IT, 0) AS it_amt, ISNULL(S.TotalDeductions, 0) AS deductions,
                   ISNULL(S.NetPay, 0) AS net_pay, ISNULL(S.bankacno, '') AS bankacno
            FROM SAL_Salary_Master S
            INNER JOIN SAL_Salary_Bill_Mst B ON S.fk_billid = B.pk_billid
            INNER JOIN SAL_Employee_Mst E ON S.fk_empid = E.pk_empid
            LEFT JOIN SAL_Designation_Mst D ON S.fk_desgid = D.pk_desgid
            LEFT JOIN Department_Mst DP ON S.fk_deptid = DP.pk_deptid
            OUTER APPLY (
                SELECT TOP 1 G.PFType FROM gpf_employee_details G WHERE G.fk_empid = E.pk_empid ORDER BY G.PK_Id DESC
            ) GPF
            WHERE S.fk_billid IN ({placeholders})
            ORDER BY B.billno, E.empname
        """, clean_ids)
        return bills, rows

    @staticmethod
    def get_salary_recovery_remarks(filters):
        return DB.fetch_all("""
            SELECT TOP 100 R.pk_id AS id, E.empcode, E.empname, R.fk_monthid, R.fk_yearid, R.Remarks
            FROM SAL_Remarks_Details R
            LEFT JOIN SAL_Employee_Mst E ON R.fk_empid = E.pk_empid
            ORDER BY R.pk_id DESC
        """)

    @staticmethod
    def get_recovery_remarks_lookups(ddo_id='', fund_id=''):
        return {
            'ddos': HrmsPayrollModel.get_ddos_by_controlling(''),
            'fund_types': DB.fetch_all("SELECT pk_fundid AS id, fundtype AS name FROM fundtype_master ORDER BY OrderNo, fundtype"),
            'schemes': HrmsPayrollModel.get_recovery_remarks_schemes(ddo_id, fund_id) if fund_id else [],
            'months': DB.fetch_all("SELECT pk_MonthId AS id, UPPER(descriptiion) AS name FROM Month_Mst ORDER BY pk_MonthId"),
            'years': DB.fetch_all("SELECT pk_yearID AS id, description AS name FROM Year_Mst ORDER BY pk_yearID DESC"),
        }

    @staticmethod
    def get_recovery_remarks_schemes(ddo_id='', fund_id=''):
        did = safe_str(ddo_id, 25)
        fid = safe_str(fund_id, 25)
        if not fid:
            return []
        if did:
            rows = DB.fetch_all("""
                SELECT DISTINCT H.pk_anc AS id,
                       RTRIM(ISNULL(H.Headcode, '')) + ' | ' + ISNULL(H.HeadDescription, '') AS name
                FROM Acct_HeadCode H
                WHERE H.fk_fundid = ? AND ISNULL(H.Active, 1) = 1
                  AND (
                      H.pk_anc IN (SELECT fk_anc FROM BMS_DDOBudgetHeadMapp_Mst WHERE fk_ddoid = ? AND fk_anc IS NOT NULL)
                      OR H.pk_anc IN (
                          SELECT T.fk_anc FROM BMS_DDOBudgetHeadMapp_Trn T
                          INNER JOIN BMS_DDOBudgetHeadMapp_Mst M ON M.Pk_MappId = T.fk_mapid
                          WHERE M.fk_ddoid = ? AND T.fk_anc IS NOT NULL
                      )
                      OR H.pk_anc IN (SELECT fk_anc FROM SAL_Employee_Mst WHERE fk_ddoid = ? AND fk_anc IS NOT NULL)
                      OR H.pk_anc IN (SELECT fk_anc FROM SAL_Salary_Master WHERE fk_ddoid = ? AND fk_fundid = ? AND fk_anc IS NOT NULL)
                  )
                ORDER BY name
            """, [fid, did, did, did, did, fid])
            if rows:
                return rows
        return DB.fetch_all("""
            SELECT pk_anc AS id,
                   RTRIM(ISNULL(Headcode, '')) + ' | ' + ISNULL(HeadDescription, '') AS name
            FROM Acct_HeadCode
            WHERE fk_fundid = ? AND ISNULL(Active, 1) = 1
            ORDER BY Headcode, HeadDescription
        """, [fid])

    @staticmethod
    def get_recovery_remarks_employees(filters):
        month = safe_int(filters.get('month'), 0)
        year = safe_int(filters.get('year'), 0)
        fund_id = safe_str(filters.get('fund_id'), 25)
        scheme_id = safe_int(filters.get('scheme_id'), 0)
        if not (1 <= month <= 12 and year > 0 and fund_id and scheme_id > 0):
            return []
        sql = """
            SELECT DISTINCT E.pk_empid AS id,
                   ISNULL(E.empname, '') + '/' + ISNULL(NULLIF(LTRIM(RTRIM(E.manualempcode)), ''), ISNULL(E.empcode, '')) AS name,
                   E.empname
            FROM SAL_Salary_Master M
            INNER JOIN SAL_SalaryHead_Details D ON D.fk_salid = M.pk_salid
            INNER JOIN SAL_Head_Mst H ON H.pk_headid = D.fk_headid
            INNER JOIN SAL_Employee_Mst E ON E.pk_empid = M.fk_empid
            WHERE H.fk_headfixedid = 42
              AND ISNULL(D.paid_amount, 0) <> 0
              AND M.fk_monthId = ?
              AND M.fk_yearId = ?
              AND M.fk_fundid = ?
              AND M.fk_anc = ?
        """
        params = [month, year, fund_id, scheme_id]
        ddo_id = safe_str(filters.get('ddo_id'), 25)
        if ddo_id:
            sql += " AND M.fk_ddoid = ?"
            params.append(ddo_id)
        emp_code = safe_str(filters.get('emp_code'), 25)
        if emp_code:
            sql += " AND E.empcode LIKE ?"
            params.append(f"%{emp_code}%")
        manual_code = safe_str(filters.get('manual_emp_code'), 50)
        if manual_code:
            sql += " AND E.manualempcode LIKE ?"
            params.append(f"%{manual_code}%")
        emp_name = safe_str(filters.get('emp_name'), 120)
        if emp_name:
            sql += " AND E.empname LIKE ?"
            params.append(f"%{emp_name}%")
        sql += " ORDER BY E.empname"
        return DB.fetch_all(sql, params)


    @staticmethod
    def get_recovery_remarks_emp_heads(emp_id, month, year, fund_id='', scheme_id=0, ddo_id=''):
        eid = safe_str(emp_id, 25)
        m = safe_int(month, 0)
        y = safe_int(year, 0)
        if not (eid and 1 <= m <= 12 and y > 0):
            return []
        sql = """
            SELECT D.fk_salid, D.fk_headid, H.description AS head_name,
                   CAST(ISNULL(D.paid_amount, 0) AS FLOAT) AS amount,
                   ISNULL(D.remarks, '') AS remarks
            FROM SAL_Salary_Master M
            INNER JOIN SAL_SalaryHead_Details D ON D.fk_salid = M.pk_salid
            INNER JOIN SAL_Head_Mst H ON H.pk_headid = D.fk_headid
            WHERE M.fk_empid = ?
              AND M.fk_monthId = ?
              AND M.fk_yearId = ?
              AND H.fk_headfixedid = 42
              AND ISNULL(D.paid_amount, 0) <> 0
        """
        params = [eid, m, y]
        fid = safe_str(fund_id, 25)
        if fid:
            sql += " AND M.fk_fundid = ?"
            params.append(fid)
        sid = safe_int(scheme_id, 0)
        if sid > 0:
            sql += " AND M.fk_anc = ?"
            params.append(sid)
        did = safe_str(ddo_id, 25)
        if did:
            sql += " AND M.fk_ddoid = ?"
            params.append(did)
        sql += " ORDER BY H.displayorder, H.description, D.fk_salid"
        return DB.fetch_all(sql, params)

    @staticmethod
    def update_salary_recovery_remarks(emp_id, month, year, row_items):
        eid = safe_str(emp_id, 25)
        m = safe_int(month, 0)
        y = safe_int(year, 0)
        if not (eid and 1 <= m <= 12 and y > 0):
            return False, 'Please select valid Employee, Month, and Year.'
        if not row_items:
            return False, 'No recovery head rows to update.'
        did = date_id_15()
        updated = 0
        for item in row_items:
            sal_id = safe_str(item.get('sal_id'), 25)
            head_id = safe_int(item.get('head_id'), 0)
            remarks = safe_str(item.get('remarks'), 100)
            if not (sal_id and head_id > 0):
                continue
            # Verify ownership (sal_id belongs to emp_id + month + year and head is a Recoveryhead fk_headfixedid=42)
            valid = DB.fetch_scalar(
                """
                SELECT COUNT(*)
                FROM SAL_SalaryHead_Details D
                INNER JOIN SAL_Salary_Master M ON M.pk_salid = D.fk_salid
                INNER JOIN SAL_Head_Mst H ON H.pk_headid = D.fk_headid
                WHERE D.fk_salid = ? AND D.fk_headid = ?
                  AND M.fk_empid = ? AND M.fk_monthId = ? AND M.fk_yearId = ?
                  AND H.fk_headfixedid = 42
                """,
                [sal_id, head_id, eid, m, y],
            )
            if not valid:
                continue
            DB.execute(
                """
                UPDATE SAL_SalaryHead_Details
                SET remarks = ?, fk_updDateID = ?
                WHERE fk_salid = ? AND fk_headid = ?
                """,
                [remarks, did, sal_id, head_id],
            )
            updated += 1
        if updated == 0:
            return False, 'No matching recovery head records were updated.'
        return True, f'Recovery remarks updated successfully for {updated} head(s).'

    @staticmethod
    def save_salary_recovery_remark(data):
        eid = safe_str(data.get('emp_id'), 25)
        rem = safe_str(data.get('remarks'), 250)
        if not (eid and rem):
            return False, 'Employee and Remarks are required.'
        DB.execute("""
            INSERT INTO SAL_Remarks_Details (fk_empid, fk_monthid, fk_yearid, Remarks, forarrear)
            VALUES (?, ?, ?, ?, 0)
        """, [eid, safe_int(data.get('month'), datetime.now().month), safe_int(data.get('year'), datetime.now().year), rem])
        return True, 'Recovery remark saved.'

    # Salary Increment Date Wise (SAL_Increment_Datewise.aspx)
    @staticmethod
    def _calc_next_increment(emp):
        import math
        cur_basic = float(emp.get('curbasic') or 0)
        gp = float(emp.get('gradepay') or 0)
        old_cell = safe_str(emp.get('cell_number'), 15)
        level_type = safe_str(emp.get('level_type'), 25)
        level_name = safe_str(emp.get('level_name'), 25)
        inc_val = float(emp.get('nextincamount') or 0)
        inc_type = safe_str(emp.get('inctype'), 2).upper() or 'P'

        # 1. Explicit nextincamount (% ceil-to-10 or fixed amount) takes priority when configured (matches live HAU00083)
        if inc_val > 0 and cur_basic > 0:
            if inc_type == 'A':
                new_b = round(cur_basic + inc_val, 2)
            else:
                raw_new = cur_basic + ((cur_basic + gp) * inc_val / 100.0)
                new_b = float(math.ceil(raw_new / 10.0) * 10)
            return new_b, old_cell, inc_val

        # 2. 7th Pay Matrix next vertical cell when level_type + level_name + numeric cell_number present (matches live HAU02942)
        if level_type and level_name and old_cell.isdigit():
            nxt_vl = int(old_cell) + 1
            pm = DB.fetch_one("""
                SELECT TOP 1 Amount, VL
                FROM SAL_PayMatrix_mst
                WHERE UPPER(LTRIM(RTRIM(ISNULL(LevelType, '')))) = UPPER(?)
                  AND LTRIM(RTRIM(CAST(HL AS VARCHAR(20)))) = ?
                  AND TRY_CAST(VL AS INT) = ?
                ORDER BY pk_id ASC
            """, [level_type, level_name, nxt_vl])
            if pm and float(pm.get('Amount') or 0) > cur_basic:
                return float(pm['Amount']), str(nxt_vl), inc_val

        return cur_basic, old_cell, inc_val

    @staticmethod
    def get_increment_datewise_buckets(filters):
        from_iso = safe_date_iso(filters.get('from_date'))
        to_iso = safe_date_iso(filters.get('to_date'))
        if not (from_iso and to_iso):
            return [], []

        where = ["ISNULL(E.employeeleftstatus, 'N') = 'N'"]
        params = []

        if filters.get('emp_code'):
            where.append("E.empcode LIKE ?")
            params.append(f"%{safe_str(filters['emp_code'], 25)}%")
        if filters.get('manual_emp_code'):
            where.append("E.manualempcode LIKE ?")
            params.append(f"%{safe_str(filters['manual_emp_code'], 50)}%")
        if filters.get('emp_name'):
            where.append("E.empname LIKE ?")
            params.append(f"%{safe_str(filters['emp_name'], 100)}%")
        if filters.get('controlling_id'):
            where.append("E.fk_controllingid = ?")
            params.append(safe_str(filters['controlling_id'], 25))
        if filters.get('loc_id'):
            where.append("E.fk_locid = ?")
            params.append(safe_str(filters['loc_id'], 25))
        if filters.get('ddo_id'):
            where.append("E.fk_ddoid = ?")
            params.append(safe_str(filters['ddo_id'], 25))
        if filters.get('desig_id'):
            where.append("E.fk_desgid = ?")
            params.append(safe_str(filters['desig_id'], 25))
        if filters.get('dept_id'):
            where.append("E.fk_deptid = ?")
            params.append(safe_str(filters['dept_id'], 25))
        if filters.get('city_id'):
            where.append("E.fk_cityid = ?")
            params.append(safe_str(filters['city_id'], 25))
        if filters.get('nature_id'):
            where.append("E.fk_natureid = ?")
            params.append(safe_str(filters['nature_id'], 25))
        if filters.get('fund_id'):
            where.append("E.fk_fundid = ?")
            params.append(safe_str(filters['fund_id'], 25))
        if filters.get('pf_type'):
            where.append("E.pftype = ?")
            params.append(safe_str(filters['pf_type'], 5))
        if filters.get('scheme_code_id'):
            sc = safe_int(filters['scheme_code_id'], 0)
            if sc:
                where.append("E.fk_anc = ?")
                params.append(sc)
        if filters.get('class_id'):
            where.append("D.fk_classId = ?")
            params.append(safe_str(filters['class_id'], 25))
        emp_type = safe_str(filters.get('emp_type'), 2).upper()
        if emp_type == 'U':
            where.append("ISNULL(D.isteaching, 0) = 1")
        elif emp_type == 'N':
            where.append("ISNULL(D.isteaching, 0) = 0")

        primary_map = {
            'fk_locid': "ISNULL(L.locname, '')",
            'fk_deptid': "ISNULL(DP.description, '')",
            'fk_desgid': "ISNULL(D.designation, '')",
        }
        secondary_map = {
            'empcode': "ISNULL(E.empcode, '')",
            'manualempcode': "ISNULL(E.manualempcode, '')",
            'empname': "ISNULL(E.empname, '')",
            'fk_natureid': "ISNULL(E.fk_natureid, '')",
            'fk_cityid': "ISNULL(E.fk_cityid, '')",
        }
        p_col = primary_map.get(safe_str(filters.get('primary_sort'), 20), primary_map['fk_locid'])
        s_col = secondary_map.get(safe_str(filters.get('secondary_sort'), 20), secondary_map['empcode'])
        w_sql = " AND ".join(where)

        raw_np = DB.fetch_all(f"""
            SELECT TOP 500 E.pk_empid AS id,
                   ISNULL(E.empcode, '') AS empcode,
                   ISNULL(E.manualempcode, E.empcode) AS manual_code,
                   ISNULL(E.empname, '') AS empname,
                   ISNULL(D.designation, '') AS designation,
                   ISNULL(E.curbasic, 0) AS curbasic,
                   ISNULL(E.gradepay, 0) AS gradepay,
                   ISNULL(E.nextincamount, 0) AS nextincamount,
                   ISNULL(G.inctype, 'P') AS inctype,
                   ISNULL(E.level_type, '') AS level_type,
                   ISNULL(E.level_name, '') AS level_name,
                   ISNULL(E.cell_number, '') AS cell_number,
                   CONVERT(VARCHAR(10), E.incdate, 103) AS incdate_dmy
            FROM SAL_Employee_Mst E
            LEFT JOIN Location_Mst L ON E.fk_locid = L.pk_locid
            LEFT JOIN Department_Mst DP ON E.fk_deptid = DP.pk_deptid
            LEFT JOIN SAL_Designation_Mst D ON E.fk_desgid = D.pk_desgid
            LEFT JOIN SAL_Grade_Mst G ON E.fk_gradeid = G.pk_gradeid
            WHERE {w_sql}
              AND E.incdate >= ? AND E.incdate <= ?
              AND NOT EXISTS (
                  SELECT 1 FROM SAL_Employee_Increment I
                  WHERE I.fk_empid = E.pk_empid AND I.duedate >= ? AND I.duedate <= ?
              )
            ORDER BY {p_col}, {s_col}, E.pk_empid
        """, params + [from_iso, to_iso, from_iso, to_iso])

        not_processed = []
        for r in raw_np:
            new_b, new_cell, inc_v = HrmsPayrollModel._calc_next_increment(r)
            cb = float(r['curbasic'] or 0)
            gp = float(r['gradepay'] or 0)
            not_processed.append({
                'id': r['id'],
                'empcode': r['empcode'],
                'emp_display': f"{r['empname']}||{r['designation']}",
                'cur_basic': cb,
                'cur_pay_gp': cb + gp,
                'inc_per_amt': inc_v,
                'incdate_dmy': r['incdate_dmy'] or '',
                'new_basic': new_b,
                'new_pay_gp': new_b + gp,
                'new_cell': new_cell,
            })

        processed = DB.fetch_all(f"""
            SELECT TOP 500 I.pk_iid AS id,
                   I.fk_empid AS emp_id,
                   ISNULL(E.empcode, '') AS empcode,
                   ISNULL(E.empname, '') + '||' + ISNULL(D.designation, '') AS emp_display,
                   ISNULL(I.PBasic, 0) AS old_basic,
                   ISNULL(I.PBasic, 0) + ISNULL(I.oldgradepay, 0) AS old_pay_gp,
                   ISNULL(I.NBasic, 0) AS new_basic,
                   ISNULL(I.NBasic, 0) + ISNULL(I.newgradepay, 0) AS new_pay_gp,
                   CONVERT(VARCHAR(10), I.duedate, 103) AS duedate_dmy
            FROM SAL_Employee_Increment I
            INNER JOIN SAL_Employee_Mst E ON I.fk_empid = E.pk_empid
            LEFT JOIN Location_Mst L ON E.fk_locid = L.pk_locid
            LEFT JOIN Department_Mst DP ON E.fk_deptid = DP.pk_deptid
            LEFT JOIN SAL_Designation_Mst D ON E.fk_desgid = D.pk_desgid
            WHERE {w_sql}
              AND I.duedate >= ? AND I.duedate <= ?
            ORDER BY {p_col}, {s_col}, I.pk_iid
        """, params + [from_iso, to_iso])

        return not_processed, processed

    @staticmethod
    def process_increments_datewise(emp_ids, trn_date, from_date, to_date, user_id):
        clean_ids = [safe_str(x, 25) for x in (emp_ids or []) if safe_str(x, 25)]
        if not clean_ids:
            return 0, 'Please select at least one employee from Increment Not Processed list.'
        trn_iso = safe_date_iso(trn_date) or datetime.now().strftime('%Y-%m-%d')
        from_iso = safe_date_iso(from_date)
        to_iso = safe_date_iso(to_date)
        uid = safe_str(user_id, 15)
        dt_id = date_id_15()
        basic_hid = DB.fetch_scalar("SELECT TOP 1 pk_headid FROM SAL_Head_Mst WHERE isbasic = 'Y'") or 1

        done = 0
        for eid in clean_ids:
            emp = DB.fetch_one("""
                SELECT E.pk_empid, ISNULL(E.curbasic, 0) AS curbasic, ISNULL(E.gradepay, 0) AS gradepay,
                       ISNULL(E.nextincamount, 0) AS nextincamount, ISNULL(G.inctype, 'P') AS inctype,
                       ISNULL(E.level_type, '') AS level_type, ISNULL(E.level_name, '') AS level_name,
                       ISNULL(E.cell_number, '') AS cell_number, E.fk_saltypeid, E.incdate
                FROM SAL_Employee_Mst E
                LEFT JOIN SAL_Grade_Mst G ON E.fk_gradeid = G.pk_gradeid
                WHERE E.pk_empid = ?
            """, [eid])
            if not emp or not emp.get('incdate'):
                continue
            due_iso = emp['incdate'].strftime('%Y-%m-%d') if hasattr(emp['incdate'], 'strftime') else str(emp['incdate'])[:10]
            if from_iso and to_iso:
                dup = DB.fetch_scalar(
                    "SELECT COUNT(*) FROM SAL_Employee_Increment WHERE fk_empid = ? AND duedate >= ? AND duedate <= ?",
                    [eid, from_iso, to_iso],
                ) or 0
                if dup:
                    continue
            new_b, new_cell, _ = HrmsPayrollModel._calc_next_increment(emp)
            old_b = float(emp['curbasic'] or 0)
            gp = float(emp['gradepay'] or 0)
            old_cell = safe_str(emp.get('cell_number'), 15)
            new_iid = next_prefixed_id('SAL_Employee_Increment', 'pk_iid', 'IN-')

            DB.execute("""
                INSERT INTO SAL_Employee_Increment
                    (pk_iid, dated, duedate, trndate, fk_empid, PBasic, NBasic,
                     fk_insUserID, fk_updUserID, fk_insDateID, fk_updDateID,
                     fk_saltypeid, oldcell_number, newcell_number, oldgradepay, newgradepay)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """, [new_iid, trn_iso, due_iso, trn_iso, eid, old_b, new_b,
                  uid, uid, dt_id, dt_id, emp['fk_saltypeid'], old_cell, new_cell, gp, gp])

            DB.execute("""
                UPDATE SAL_Employee_Mst
                SET curbasic = ?, cell_number = ?, incdate = DATEADD(YEAR, 1, incdate),
                    fk_updUserID = ?, fk_updDateID = ?
                WHERE pk_empid = ?
            """, [new_b, new_cell, uid, dt_id, eid])

            DB.execute("""
                UPDATE SAL_EmployeeHead_Details
                SET amount = ?, effectdate = ?, fk_updUserID = ?, fk_updDateID = ?
                WHERE fk_empid = ? AND fk_headid = ?
            """, [new_b, due_iso, uid, dt_id, eid, basic_hid])
            done += 1

        if done == 0:
            return 0, 'No eligible employees processed for increment.'
        return done, f'Salary Increment processed successfully for {done} employee(s)!'

    @staticmethod
    def unprocess_increments_datewise(inc_ids, user_id):
        clean_ids = [safe_str(x, 25) for x in (inc_ids or []) if safe_str(x, 25)]
        if not clean_ids:
            return 0, 'Please select at least one employee from Increment Processed list.'
        uid = safe_str(user_id, 15)
        dt_id = date_id_15()
        basic_hid = DB.fetch_scalar("SELECT TOP 1 pk_headid FROM SAL_Head_Mst WHERE isbasic = 'Y'") or 1

        done = 0
        for iid in clean_ids:
            rec = DB.fetch_one(
                "SELECT pk_iid, fk_empid, PBasic, oldcell_number, duedate FROM SAL_Employee_Increment WHERE pk_iid = ?",
                [iid],
            )
            if not rec:
                continue
            eid = rec['fk_empid']
            old_b = float(rec['PBasic'] or 0)
            DB.execute("""
                UPDATE SAL_Employee_Mst
                SET curbasic = ?, cell_number = COALESCE(NULLIF(?, ''), cell_number), incdate = ?,
                    fk_updUserID = ?, fk_updDateID = ?
                WHERE pk_empid = ?
            """, [old_b, rec['oldcell_number'] or '', rec['duedate'], uid, dt_id, eid])
            DB.execute("""
                UPDATE SAL_EmployeeHead_Details
                SET amount = ?, fk_updUserID = ?, fk_updDateID = ?
                WHERE fk_empid = ? AND fk_headid = ?
            """, [old_b, uid, dt_id, eid, basic_hid])
            DB.execute("DELETE FROM SAL_Employee_Increment WHERE pk_iid = ?", [iid])
            done += 1

        if done == 0:
            return 0, 'No processed increments found to un-process.'
        return done, f'Salary Increment un-processed successfully for {done} employee(s)!'

    @staticmethod
    def get_increments(filters):
        sql = """
            SELECT TOP 150 I.pk_iid AS id, E.empcode, E.empname, ISNULL(DP.description,'') AS department,
                   CONVERT(VARCHAR(10), I.dated, 120) AS dated, CONVERT(VARCHAR(10), I.duedate, 120) AS duedate,
                   I.PBasic, I.NBasic, ISNULL(I.oldcell_number,'') AS old_cell, ISNULL(I.newcell_number,'') AS new_cell
            FROM SAL_Employee_Increment I
            INNER JOIN SAL_Employee_Mst E ON I.fk_empid = E.pk_empid
            LEFT JOIN Department_Mst DP ON E.fk_deptid = DP.pk_deptid
            WHERE 1=1
        """
        params = []
        if filters.get('emp_code'):
            sql += " AND (E.empcode LIKE ? OR E.empname LIKE ?)"
            like = f"%{safe_str(filters['emp_code'], 60)}%"
            params.extend([like, like])
        sql += " ORDER BY I.dated DESC"
        return DB.fetch_all(sql, params)

    # Employee Promotion/Transfer Details (SAL_EmpPromotion_Details.aspx & SchemeWise)
    @staticmethod
    def get_promotion_extra_lookups():
        return {
            'disciplines': DB.fetch_all("SELECT pk_disid AS id, discipline AS name FROM SAL_Discipline_Mst ORDER BY discipline"),
            'associations': DB.fetch_all("SELECT PK_Asso_ID AS id, Association_Name AS name FROM SAL_Association_Mst ORDER BY Association_Name"),
        }

    @staticmethod
    def get_paymatrix_basic(level_type, level_name, cell_no):
        lt = safe_str(level_type, 25)
        ln = safe_str(level_name, 25)
        cn = safe_int(cell_no, 0, 1, 50)
        if not (lt and ln and cn):
            return None
        row = DB.fetch_one("""
            SELECT TOP 1 Amount
            FROM SAL_PayMatrix_mst
            WHERE UPPER(LTRIM(RTRIM(ISNULL(LevelType, '')))) = UPPER(?)
              AND LTRIM(RTRIM(CAST(HL AS VARCHAR(20)))) = ?
              AND TRY_CAST(VL AS INT) = ?
            ORDER BY pk_id ASC
        """, [lt, ln, cn])
        return float(row['Amount']) if row and row.get('Amount') is not None else None

    @staticmethod
    def get_promotion_heads(emp_id, new_basic=None, anc_id=None):
        eid = safe_str(emp_id, 25)
        anc = safe_int(anc_id, 0)
        emp = DB.fetch_one("SELECT ISNULL(curbasic, 0) AS curbasic, fk_anc FROM SAL_Employee_Mst WHERE pk_empid = ?", [eid]) if eid else None
        eff_basic = float(new_basic) if (new_basic is not None and float(new_basic) > 0) else (float(emp['curbasic'] or 0) if emp else 0.0)
        eff_anc = anc or (int(emp['fk_anc']) if (emp and emp.get('fk_anc')) else 0)

        heads = DB.fetch_all("""
            SELECT H.pk_headid AS id,
                   ISNULL(H.description, H.shortdesc) AS name,
                   ISNULL(H.headtype, 'E') AS headtype,
                   ISNULL(H.mapping, 'N') AS mapping,
                   ISNULL(H.isbasic, 'N') AS isbasic
            FROM SAL_Head_Mst H
            WHERE ISNULL(H.active, 'Y') = 'Y' AND ISNULL(H.deductiontype, '') NOT IN ('L', 'A', 'I')
            ORDER BY H.headtype DESC, ISNULL(H.displayorder, 999), H.description
        """)

        emp_map = {}
        if eid:
            # Prefer scheme-specific heads when eff_anc provided, falling back to latest head row
            eh_rows = DB.fetch_all("""
                SELECT fk_headid, ISNULL(amount, 0) AS amount,
                       CASE WHEN effectdate IS NOT NULL THEN CONVERT(VARCHAR(10), effectdate, 103) ELSE '' END AS eff_dmy,
                       ISNULL(fk_anc, 0) AS fk_anc, Pk_EmpHeadId
                FROM SAL_EmployeeHead_Details
                WHERE fk_empid = ?
                ORDER BY CASE WHEN ISNULL(fk_anc, 0) = ? THEN 0 ELSE 1 END, Pk_EmpHeadId DESC
            """, [eid, eff_anc])
            for er in eh_rows:
                hid = int(er['fk_headid'])
                if hid not in emp_map:
                    emp_map[hid] = er

        today_dmy = datetime.now().strftime('%d/%m/%Y')
        earnings, deductions = [], []
        tot_e, tot_d = 0.0, 0.0
        for h in heads:
            hid = int(h['id'])
            er = emp_map.get(hid)
            amt = float(er['amount']) if er else 0.0
            if h['isbasic'] == 'Y' and eff_basic > 0:
                amt = eff_basic
            item = {
                'id': hid,
                'name': h['name'],
                'mapping': 'YES' if str(h['mapping']).upper() == 'Y' else 'NO',
                'amount': f"{amt:.2f}" if amt else '0.00',
                'eff_dmy': (er['eff_dmy'] if (er and er.get('eff_dmy')) else today_dmy),
            }
            if str(h['headtype']).upper() == 'E':
                earnings.append(item)
                tot_e += amt
            else:
                deductions.append(item)
                tot_d += amt
        return {
            'earnings': earnings,
            'deductions': deductions,
            'total_earnings': f"{tot_e:.2f}",
            'total_deductions': f"{tot_d:.2f}",
        }

    @staticmethod
    def get_promotion_emp_context(emp_id, schemewise=False):
        eid = safe_str(emp_id, 25)
        if not eid:
            return None
        emp = DB.fetch_one("""
            SELECT E.pk_empid AS id,
                   ISNULL(E.empcode, '') AS empcode,
                   ISNULL(E.empname, '') AS empname,
                   ISNULL(E.fk_controllingid, '') AS ctrl_id,
                   ISNULL(E.fk_ddoid, '') AS ddo_id,
                   ISNULL(E.fk_locid, '') AS loc_id,
                   ISNULL(E.fk_deptid, '') AS dept_id,
                   ISNULL(DP.description, '') AS dept_name,
                   ISNULL(E.fk_postedcontrollingid, E.fk_controllingid) AS pctrl_id,
                   ISNULL(E.postingddo, E.fk_ddoid) AS pddo_id,
                   ISNULL(E.postinglocation, E.fk_locid) AS ploc_id,
                   ISNULL(E.fk_pdeptid, E.fk_deptid) AS pdept_id,
                   ISNULL(PDP.description, ISNULL(DP.description, '')) AS pdept_name,
                   ISNULL(E.fk_desgid, '') AS desig_id,
                   ISNULL(D.designation, '') AS desig_name,
                   ISNULL(E.fk_pdesgid, E.fk_desgid) AS pdesig_id,
                   ISNULL(PD.designation, ISNULL(D.designation, '')) AS pdesig_name,
                   ISNULL(E.fk_gradeid, '') AS grade_id,
                   ISNULL(NULLIF(G.gradedetails, ''), ISNULL(G.gradename, '')) AS grade_name,
                   ISNULL(E.fk_cgradeid, E.fk_gradeid) AS cgrade_id,
                   ISNULL(NULLIF(CG.gradedetails, ''), ISNULL(CG.gradename, '')) AS cgrade_name,
                   ISNULL(E.fk_natureid, '') AS nature_id,
                   ISNULL(N.nature, '') AS nature_name,
                   ISNULL(E.fk_cityid, '') AS city_id,
                   ISNULL(C.cityname, '') AS city_name,
                   ISNULL(E.fk_fundid, '') AS fund_id,
                   ISNULL(F.fundtype, '') AS fund_name,
                   ISNULL(CAST(E.fk_SubGroupId AS VARCHAR(20)), '') AS sg_id,
                   ISNULL(SG.SchemeGroupName, '') AS sg_name,
                   ISNULL(CAST(E.fk_anc AS VARCHAR(20)), '') AS anc_id,
                   ISNULL(AH.Headcode + ' | ' + AH.HeadDescription, '') AS anc_name,
                   ISNULL(E.fk_cfundid, '') AS cfund_id,
                   ISNULL(CF.fundtype, '') AS cfund_name,
                   ISNULL(CAST(E.fk_cSubGroupId AS VARCHAR(20)), '') AS csg_id,
                   ISNULL(CAST(E.fk_anc_child AS VARCHAR(20)), '') AS canc_id,
                   ISNULL(CAH.Headcode + ' | ' + CAH.HeadDescription, '') AS canc_name,
                   ISNULL(CAH.fk_SchemeGroupId, 0) AS canc_sg_id,
                   ISNULL(CSG.SchemeGroupName, '') AS csg_name,
                   ISNULL(E.fk_disid, '') AS dis_id,
                   ISNULL(DI.discipline, '') AS dis_name,
                   ISNULL(CAST(E.FK_Asso_ID AS VARCHAR(20)), '') AS asso_id,
                   ISNULL(E.workdetails, '') AS workdetails,
                   ISNULL(E.fk_bankid, '') AS bank_id,
                   ISNULL(B.bankname, '') AS bank_name,
                   ISNULL(E.bankaccountno, '') AS accountno,
                   ISNULL(E.level_type, '') AS level_type,
                   ISNULL(E.level_name, '') AS level_name,
                   ISNULL(E.cell_number, '') AS cell_number,
                   ISNULL(E.curbasic, 0) AS curbasic,
                   ISNULL(E.gradepay, 0) AS gradepay,
                   ISNULL(E.specialpay, 0) AS specialpay,
                   ISNULL(E.nextincamount, 0) AS nextincamount,
                   CAST(ISNULL(E.ishandicap, 0) AS INT) AS handicap
            FROM SAL_Employee_Mst E
            LEFT JOIN Department_Mst DP ON E.fk_deptid = DP.pk_deptid
            LEFT JOIN Department_Mst PDP ON COALESCE(E.fk_pdeptid, E.fk_deptid) = PDP.pk_deptid
            LEFT JOIN SAL_Designation_Mst D ON E.fk_desgid = D.pk_desgid
            LEFT JOIN SAL_Designation_Mst PD ON COALESCE(E.fk_pdesgid, E.fk_desgid) = PD.pk_desgid
            LEFT JOIN SAL_Grade_Mst G ON E.fk_gradeid = G.pk_gradeid
            LEFT JOIN SAL_Grade_Mst CG ON COALESCE(E.fk_cgradeid, E.fk_gradeid) = CG.pk_gradeid
            LEFT JOIN SAL_Nature_Mst N ON E.fk_natureid = N.pk_natureid
            LEFT JOIN SAL_City_Mst C ON E.fk_cityid = C.pk_cityid
            LEFT JOIN fundtype_master F ON E.fk_fundid = F.pk_fundid
            LEFT JOIN BMS_SchemeGroup_Mst SG ON TRY_CAST(E.fk_SubGroupId AS INT) = SG.Pk_SchemeGroupId
            LEFT JOIN Acct_HeadCode AH ON E.fk_anc = AH.Pk_ANC
            LEFT JOIN fundtype_master CF ON E.fk_cfundid = CF.pk_fundid
            LEFT JOIN Acct_HeadCode CAH ON E.fk_anc_child = CAH.Pk_ANC
            LEFT JOIN BMS_SchemeGroup_Mst CSG ON CAH.fk_SchemeGroupId = CSG.Pk_SchemeGroupId
            LEFT JOIN SAL_Discipline_Mst DI ON E.fk_disid = DI.pk_disid
            LEFT JOIN SAL_Bank_Mst B ON E.fk_bankid = B.pk_bankid
            WHERE E.pk_empid = ?
        """, [eid])
        if not emp:
            return None
        # Resolve child scheme group cleanly
        if emp.get('canc_sg_id'):
            emp['csg_id'] = str(emp['canc_sg_id'])
        elif not str(emp.get('csg_id') or '').isdigit():
            emp['csg_id'] = ''
        emp['curbasic_fmt'] = f"{float(emp['curbasic'] or 0):.2f}"
        emp['gradepay_fmt'] = f"{float(emp['gradepay'] or 0):.2f}"
        emp['specialpay_fmt'] = f"{float(emp['specialpay'] or 0):.2f}"
        emp['nextinc_fmt'] = f"{float(emp['nextincamount'] or 0):.2f}"
        emp['actual_ddos'] = HrmsPayrollModel.get_ddos_by_controlling(emp['ctrl_id'])
        emp['actual_depts'] = HrmsPayrollModel.get_depts_by_ddo(emp['ddo_id'])
        emp['posted_ddos'] = HrmsPayrollModel.get_ddos_by_controlling(emp['pctrl_id'])
        emp['posted_depts'] = HrmsPayrollModel.get_depts_by_ddo(emp['pddo_id'])
        emp['scheme_groups'] = HrmsPayrollModel.get_scheme_groups_by_fund(emp['fund_id'])
        emp['scheme_codes'] = HrmsPayrollModel.get_scheme_codes(emp['fund_id'], emp['sg_id'])
        if schemewise:
            emp['scheme_groups2'] = HrmsPayrollModel.get_scheme_groups_by_fund(emp['cfund_id'])
            emp['scheme_codes2'] = HrmsPayrollModel.get_scheme_codes(emp['cfund_id'], emp['csg_id'])
        emp['heads'] = HrmsPayrollModel.get_promotion_heads(eid, emp['curbasic'], emp['anc_id'])
        return emp

    @staticmethod
    def get_emp_promotions_paginated(emp_id, page=1, per_page=10):
        eid = safe_str(emp_id, 25)
        if not eid:
            return [], 0
        page = max(1, safe_int(page, 1))
        per_page = max(1, min(100, safe_int(per_page, 10)))
        total = DB.fetch_scalar("SELECT COUNT(*) FROM SAL_EmpPromotion_Details WHERE fk_empid = ?", [eid]) or 0
        offset = (page - 1) * per_page
        items = DB.fetch_all("""
            SELECT P.pk_pid AS id,
                   ISNULL(P.promotioncode, '') AS promotioncode,
                   ISNULL(E.empcode, '') AS empcode,
                   ISNULL(E.empname, '') AS empname,
                   CONVERT(VARCHAR(11), P.dated, 106) AS dated_disp
            FROM SAL_EmpPromotion_Details P
            INNER JOIN SAL_Employee_Mst E ON P.fk_empid = E.pk_empid
            WHERE P.fk_empid = ?
            ORDER BY P.dated DESC, P.pk_pid DESC
            OFFSET ? ROWS FETCH NEXT ? ROWS ONLY
        """, [eid, offset, per_page])
        return items, int(total)

    @staticmethod
    def get_promotion_detail(pk_pid):
        pid = safe_str(pk_pid, 25)
        if not pid:
            return None
        row = DB.fetch_one("""
            SELECT P.pk_pid AS id, P.promotioncode, LTRIM(RTRIM(ISNULL(P.ptstatus, 'P'))) AS ptstatus,
                   P.fk_empid AS emp_id,
                   ISNULL(P.fk_ActualcontrolId, '') AS old_ctrl_id, ISNULL(P.fk_NewActualcontrolId, '') AS new_ctrl_id,
                   ISNULL(P.fk_ddoid, '') AS old_ddo_id, ISNULL(P.fk_newddoid, '') AS new_ddo_id,
                   ISNULL(P.fk_deptid, '') AS old_dept_id, ISNULL(P.fk_newdeptid, '') AS new_dept_id,
                   ISNULL(P.fk_PostedcontrolId, '') AS old_pctrl_id, ISNULL(P.fk_NewPostedcontrolId, '') AS new_pctrl_id,
                   ISNULL(P.postingddo, '') AS old_pddo_id, ISNULL(P.Newpostingddo, '') AS new_pddo_id,
                   ISNULL(P.fk_Pdeptid, '') AS old_pdept_id, ISNULL(P.fk_PNewdeptid, '') AS new_pdept_id,
                   ISNULL(P.fk_desgid, '') AS old_desig_id, ISNULL(P.fk_newdesgid, '') AS new_desig_id,
                   ISNULL(P.fk_pdesgid, '') AS old_pdesig_id, ISNULL(P.fk_newpdesgid, '') AS new_pdesig_id,
                   ISNULL(P.fk_gradeid, '') AS old_grade_id, ISNULL(P.fk_newgradeid, '') AS new_grade_id,
                   ISNULL(P.fk_cgradeid, '') AS old_cgrade_id, ISNULL(P.fk_cNewgradeid, '') AS new_cgrade_id,
                   ISNULL(P.fk_natureid, '') AS old_nature_id, ISNULL(P.fk_newnatureid, '') AS new_nature_id,
                   ISNULL(P.fk_cityid, '') AS old_city_id, ISNULL(P.fk_newcityid, '') AS new_city_id,
                   ISNULL(P.fk_fundid, '') AS old_fund_id, ISNULL(P.fk_newfundid, '') AS new_fund_id,
                   ISNULL(P.fk_SubGroupId, '') AS old_sg_id, ISNULL(P.fk_NewSubGroupId, '') AS new_sg_id,
                   ISNULL(CAST(P.fk_anc AS VARCHAR(20)), '') AS old_anc_id, ISNULL(CAST(P.fk_newanc AS VARCHAR(20)), '') AS new_anc_id,
                   ISNULL(P.fk_cfundid, '') AS old_cfund_id, ISNULL(P.fk_cnewfundid, '') AS new_cfund_id,
                   ISNULL(P.fk_csubgrpid, '') AS old_csg_id, ISNULL(P.fk_newcsubgrpid, '') AS new_csg_id,
                   ISNULL(CAST(P.fk_anc_child AS VARCHAR(20)), '') AS old_canc_id, ISNULL(CAST(P.fk_newanc_child AS VARCHAR(20)), '') AS new_canc_id,
                   ISNULL(P.fk_disid, '') AS old_dis_id, ISNULL(P.fk_newdisid, '') AS new_dis_id,
                   ISNULL(CAST(P.new_FK_Asso_ID AS VARCHAR(20)), '') AS new_asso_id,
                   ISNULL(P.workdetails, '') AS old_work, ISNULL(P.newworkdetails, '') AS new_work,
                   ISNULL(P.fk_bankid, '') AS old_bank_id, ISNULL(P.fk_newbankid, '') AS new_bank_id,
                   ISNULL(P.bankaccountno, '') AS old_accno, ISNULL(P.newbankaccountno, '') AS new_accno,
                   ISNULL(P.leveltype_old, '') AS old_ltype, ISNULL(P.leveltype, '') AS new_ltype,
                   ISNULL(P.levelname_old, '') AS old_lname, ISNULL(P.levelname, '') AS new_lname,
                   ISNULL(P.cellnumber_old, '') AS old_cell, ISNULL(P.cellnumber, '') AS new_cell,
                   ISNULL(P.earlierbasic, 0) AS old_basic, ISNULL(P.newbasic, 0) AS new_basic,
                   ISNULL(P.earliergradepay, 0) AS old_gp, ISNULL(P.newgradepay, 0) AS new_gp,
                   ISNULL(P.earlierspecialpay, 0) AS old_sp, ISNULL(P.newspecialpay, 0) AS new_sp,
                   ISNULL(P.earlierincamt, 0) AS old_inc, ISNULL(P.newincamt, 0) AS new_inc,
                   ISNULL(P.fk_monthId, 0) AS due_month, ISNULL(P.fk_yearId, 0) AS due_year,
                   CONVERT(VARCHAR(10), P.dated, 103) AS dated_dmy,
                   CASE WHEN P.fromdate IS NOT NULL THEN CONVERT(VARCHAR(10), P.fromdate, 103) ELSE '' END AS from_dmy,
                   CASE WHEN P.todate IS NOT NULL THEN CONVERT(VARCHAR(10), P.todate, 103) ELSE '' END AS to_dmy,
                   CASE WHEN P.Prob_CompDate IS NOT NULL THEN CONVERT(VARCHAR(10), P.Prob_CompDate, 103) ELSE '' END AS prob_dmy,
                   ISNULL(P.LPCType, '') AS lpc_type,
                   CASE WHEN P.LPCDate IS NOT NULL THEN CONVERT(VARCHAR(10), P.LPCDate, 103) ELSE '' END AS lpc_dmy,
                   ISNULL(P.title, '') AS title,
                   ISNULL(P.description1, '') AS desc1, ISNULL(P.description2, '') AS desc2,
                   ISNULL(P.description3, '') AS desc3, ISNULL(P.description4, '') AS desc4,
                   ISNULL(P.description5, '') AS desc5,
                   CASE WHEN P.DueDatePP IS NOT NULL THEN CONVERT(VARCHAR(10), P.DueDatePP, 103) ELSE '' END AS due_pp_dmy,
                   ISNULL(P.SrNo, '') AS sr_no,
                   ISNULL(P.remarks, '') AS remarks,
                   ISNULL(DP.description, '') AS old_dept_name,
                   ISNULL(PDP.description, '') AS old_pdept_name,
                   ISNULL(D.designation, '') AS old_desig_name,
                   ISNULL(PD.designation, '') AS old_pdesig_name,
                   ISNULL(NULLIF(G.gradedetails, ''), ISNULL(G.gradename, '')) AS old_grade_name,
                   ISNULL(N.nature, '') AS old_nature_name,
                   ISNULL(C.cityname, '') AS old_city_name,
                   ISNULL(F.fundtype, '') AS old_fund_name,
                   ISNULL(SG.SchemeGroupName, '') AS old_sg_name,
                   ISNULL(AH.Headcode + ' | ' + AH.HeadDescription, '') AS old_anc_name,
                   ISNULL(B.bankname, '') AS old_bank_name
            FROM SAL_EmpPromotion_Details P
            LEFT JOIN Department_Mst DP ON P.fk_deptid = DP.pk_deptid
            LEFT JOIN Department_Mst PDP ON P.fk_Pdeptid = PDP.pk_deptid
            LEFT JOIN SAL_Designation_Mst D ON P.fk_desgid = D.pk_desgid
            LEFT JOIN SAL_Designation_Mst PD ON P.fk_pdesgid = PD.pk_desgid
            LEFT JOIN SAL_Grade_Mst G ON P.fk_gradeid = G.pk_gradeid
            LEFT JOIN SAL_Nature_Mst N ON P.fk_natureid = N.pk_natureid
            LEFT JOIN SAL_City_Mst C ON P.fk_cityid = C.pk_cityid
            LEFT JOIN fundtype_master F ON P.fk_fundid = F.pk_fundid
            LEFT JOIN BMS_SchemeGroup_Mst SG ON TRY_CAST(P.fk_SubGroupId AS INT) = SG.Pk_SchemeGroupId
            LEFT JOIN Acct_HeadCode AH ON P.fk_anc = AH.Pk_ANC
            LEFT JOIN SAL_Bank_Mst B ON P.fk_bankid = B.pk_bankid
            WHERE P.pk_pid = ?
        """, [pid])
        if not row:
            return None
        row['old_basic_fmt'] = f"{float(row['old_basic'] or 0):.2f}"
        row['new_basic_fmt'] = f"{float(row['new_basic'] or 0):.2f}"
        row['old_gp_fmt'] = f"{float(row['old_gp'] or 0):.2f}"
        row['new_gp_fmt'] = f"{float(row['new_gp'] or 0):.2f}"
        row['old_sp_fmt'] = f"{float(row['old_sp'] or 0):.2f}"
        row['new_sp_fmt'] = f"{float(row['new_sp'] or 0):.2f}"
        row['old_inc_fmt'] = f"{float(row['old_inc'] or 0):.2f}"
        row['new_inc_fmt'] = f"{float(row['new_inc'] or 0):.2f}"
        row['new_actual_ddos'] = HrmsPayrollModel.get_ddos_by_controlling(row['new_ctrl_id'])
        row['new_actual_depts'] = HrmsPayrollModel.get_depts_by_ddo(row['new_ddo_id'])
        row['new_posted_ddos'] = HrmsPayrollModel.get_ddos_by_controlling(row['new_pctrl_id'])
        row['new_posted_depts'] = HrmsPayrollModel.get_depts_by_ddo(row['new_pddo_id'])
        row['new_scheme_groups'] = HrmsPayrollModel.get_scheme_groups_by_fund(row['new_fund_id'])
        row['new_scheme_codes'] = HrmsPayrollModel.get_scheme_codes(row['new_fund_id'], row['new_sg_id'])
        row['new_scheme_groups2'] = HrmsPayrollModel.get_scheme_groups_by_fund(row['new_cfund_id'])
        row['new_scheme_codes2'] = HrmsPayrollModel.get_scheme_codes(row['new_cfund_id'], row['new_csg_id'])
        row['heads'] = HrmsPayrollModel.get_promotion_heads(row['emp_id'], row['new_basic'], row['new_anc_id'])
        return row

    @staticmethod
    def save_promotion_transfer(data, user_id, schemewise=False):
        pk_id = safe_str(data.get('pk_id'), 25)
        eid = safe_str(data.get('emp_id'), 25)
        pcode = safe_str(data.get('promotioncode'), 50)
        status = safe_str(data.get('ptstatus'), 5) or 'P'
        new_ctrl = safe_str(data.get('new_ctrl_id'), 25)
        new_ddo = safe_str(data.get('new_ddo_id'), 25)
        new_dept = safe_str(data.get('new_dept_id'), 25)
        new_pctrl = safe_str(data.get('new_pctrl_id'), 25) or new_ctrl
        new_pddo = safe_str(data.get('new_pddo_id'), 25) or new_ddo
        new_pdept = safe_str(data.get('new_pdept_id'), 25) or new_dept
        new_desig = safe_str(data.get('new_desig_id'), 25)
        new_pdesig = safe_str(data.get('new_pdesig_id'), 25) or new_desig
        new_grade = safe_str(data.get('new_grade_id'), 25)
        new_cgrade = safe_str(data.get('new_cgrade_id'), 25) or new_grade
        new_nature = safe_str(data.get('new_nature_id'), 25)
        new_city = safe_str(data.get('new_city_id'), 25)
        new_fund = safe_str(data.get('new_fund_id'), 25)
        new_sg = safe_str(data.get('new_sg_id'), 20)
        new_anc = safe_int(data.get('new_anc_id'), 0) or None
        new_cfund = safe_str(data.get('new_cfund_id'), 25) or None
        new_csg = safe_str(data.get('new_csg_id'), 20) or None
        new_canc = safe_int(data.get('new_canc_id'), 0) or None
        new_dis = safe_str(data.get('new_dis_id'), 25)
        if new_dis in ('', '0'):
            new_dis = None
        new_asso = safe_int(data.get('new_asso_id'), 0) or None
        new_work = safe_str(data.get('new_work'), 250)
        new_bank = safe_str(data.get('new_bank_id'), 25) or None
        new_accno = safe_str(data.get('new_accountno'), 50)
        new_ltype = safe_str(data.get('new_level_type'), 25)
        new_lname = safe_str(data.get('new_level_name'), 25)
        new_cell = safe_str(data.get('new_cell_number'), 15)
        new_basic = safe_float(data.get('new_basic'), -1.0, 0.0, 99999999.0)
        new_gp = safe_float(data.get('new_gradepay'), 0.0, 0.0, 99999999.0)
        new_sp = safe_float(data.get('new_specialpay'), 0.0, 0.0, 99999999.0)
        new_inc = safe_float(data.get('new_incamt'), 0.0, 0.0, 99999999.0)
        due_month = safe_int(data.get('due_month'), 0, 0, 12)
        due_year = safe_int(data.get('due_year'), 0, 0, 2100)
        handicap = 1 if str(data.get('handicap', '')).lower() in ('1', 'on', 'true', 'yes') else 0
        dated = safe_date_iso(data.get('dated'))
        from_dt = safe_date_iso(data.get('from_date'))
        to_dt = safe_date_iso(data.get('to_date'))
        prob_dt = safe_date_iso(data.get('prob_date'))
        lpc_type = safe_str(data.get('lpc_type'), 10)
        lpc_dt = safe_date_iso(data.get('lpc_date'))
        title = safe_str(data.get('title'), 300)
        desc1 = safe_str(data.get('desc1'), 300)
        desc2 = safe_str(data.get('desc2'), 300)
        desc3 = safe_str(data.get('desc3'), 300)
        desc4 = safe_str(data.get('desc4'), 300)
        desc5 = safe_str(data.get('desc5'), 300)
        due_pp = safe_date_iso(data.get('due_date_pp'))
        sr_no = safe_str(data.get('sr_no'), 50)
        remarks = safe_str(data.get('remarks'), 255)
        is_parent_scheme = (not schemewise) or (str(data.get('is_parent_scheme', '')).lower() in ('1', 'on', 'true', 'yes'))

        if not eid:
            return False, 'Employee is required.'
        if not pcode:
            return False, 'Prom./Trans. Code is required.'
        if not dated:
            return False, 'Valid Dated (DD/MM/YYYY) is required.'
        if not (new_ddo and new_dept and new_desig and new_grade and new_nature and new_city):
            return False, 'New DDO, Department, Designation, Grade, Nature, and Posting City are required.'
        if new_basic <= 0:
            return False, 'New Basic [Pay Band] must be greater than 0.'

        emp = DB.fetch_one("""
            SELECT pk_empid, fk_controllingid, fk_ddoid, fk_locid, fk_deptid, fk_disid, fk_desgid,
                   fk_pdesgid, fk_natureid, fk_gradeid, fk_cgradeid, fk_cityid, fk_fundid, fk_SubGroupId,
                   fk_anc, fk_cfundid, fk_cSubGroupId, fk_anc_child, fk_bankid, bankaccountno,
                   ISNULL(curbasic, 0) AS curbasic, ISNULL(gradepay, 0) AS gradepay,
                   ISNULL(specialpay, 0) AS specialpay, ISNULL(nextincamount, 0) AS nextincamount,
                   workdetails, fk_postedcontrollingid, postingddo, postinglocation, fk_Pdeptid,
                   fk_saltypeid, level_type, level_name, cell_number
            FROM SAL_Employee_Mst WHERE pk_empid = ?
        """, [eid])
        if not emp:
            return False, 'Invalid Employee selected.'

        # Derive new location from DDO mapping if available
        new_loc_row = DB.fetch_one("SELECT TOP 1 fk_locid FROM DDO_Loc_Mapping WHERE fk_ddoid = ?", [new_ddo])
        new_loc = (new_loc_row['fk_locid'] if new_loc_row else emp['fk_locid']) or 'VC-52'
        new_ploc_row = DB.fetch_one("SELECT TOP 1 fk_locid FROM DDO_Loc_Mapping WHERE fk_ddoid = ?", [new_pddo])
        new_ploc = (new_ploc_row['fk_locid'] if new_ploc_row else new_loc) or new_loc

        uid = safe_str(user_id, 15)
        dt_id = date_id_15()

        if pk_id:
            ex = DB.fetch_one("SELECT pk_pid FROM SAL_EmpPromotion_Details WHERE pk_pid = ?", [pk_id])
            if not ex:
                return False, 'Promotion/Transfer record not found.'
            DB.execute("""
                UPDATE SAL_EmpPromotion_Details
                SET promotioncode=?, dated=?, ptstatus=?,
                    fk_NewActualcontrolId=?, fk_newddoid=?, fk_newlocid=?, fk_newdeptid=?,
                    fk_NewPostedcontrolId=?, Newpostingddo=?, Newpostinglocation=?, fk_PNewdeptid=?,
                    fk_newdesgid=?, fk_newpdesgid=?, fk_newgradeid=?, fk_cNewgradeid=?,
                    fk_newnatureid=?, fk_newcityid=?, fk_newfundid=?, fk_NewSubGroupId=?, fk_newanc=?,
                    fk_cnewfundid=?, fk_newcsubgrpid=?, fk_newanc_child=?,
                    fk_newdisid=?, new_FK_Asso_ID=?, newworkdetails=?, fk_newbankid=?, newbankaccountno=?,
                    leveltype=?, levelname=?, cellnumber=?,
                    newbasic=?, newgradepay=?, newspecialpay=?, newincamt=?,
                    fk_monthId=?, fk_yearId=?, fromdate=?, todate=?, Prob_CompDate=?,
                    LPCType=?, LPCDate=?, title=?, description1=?, description2=?, description3=?,
                    description4=?, description5=?, DueDatePP=?, SrNo=?, remarks=?,
                    fk_updUserID=?, fk_updDateID=?
                WHERE pk_pid=?
            """, [
                pcode, dated, status,
                new_ctrl, new_ddo, new_loc, new_dept,
                new_pctrl, new_pddo, new_ploc, new_pdept,
                new_desig, new_pdesig, new_grade, new_cgrade,
                new_nature, new_city, new_fund, new_sg, new_anc,
                new_cfund, new_csg, new_canc,
                new_dis, new_asso, new_work, new_bank, new_accno,
                new_ltype, new_lname, new_cell,
                new_basic, new_gp, new_sp, new_inc,
                due_month, due_year, from_dt, to_dt, prob_dt,
                lpc_type, lpc_dt, title, desc1, desc2, desc3,
                desc4, desc5, due_pp, sr_no, remarks,
                uid, dt_id, pk_id,
            ])
            pid = pk_id
            msg = 'Record Updated Successfully !'
        else:
            pid = next_prefixed_id('SAL_EmpPromotion_Details', 'pk_pid', 'PR-')
            DB.execute("""
                INSERT INTO SAL_EmpPromotion_Details
                    (pk_pid, promotioncode, dated, fk_empid,
                     fk_ddoid, fk_locid, fk_cityid, fk_deptid, fk_disid, fk_desgid, fk_natureid, fk_gradeid,
                     fk_anc, fk_fundid, fk_bankid, bankaccountno,
                     earlierbasic, earliergradepay, earlierincamt, earlierspecialpay,
                     fk_newddoid, fk_newlocid, fk_newcityid, fk_newdeptid, fk_newdisid, fk_newdesgid,
                     fk_newnatureid, fk_newgradeid, fk_newanc, fk_newfundid, fk_newbankid, newbankaccountno,
                     newbasic, newgradepay, newincamt, newspecialpay, new_FK_Asso_ID,
                     fk_monthId, fk_yearId, ptstatus, applyonsalary, remarks,
                     fk_insUserID, fk_updUserID, fk_insDateID, fk_updDateID,
                     workdetails, newworkdetails, title, description1, description2, description3, description4, description5,
                     postinglocation, postingddo, Newpostingddo, Newpostinglocation,
                     fromdate, todate, fk_pdesgid, fk_newpdesgid, fk_saltypeid,
                     leveltype_old, levelname_old, cellnumber_old, leveltype, levelname, cellnumber,
                     LPCType, LPCDate, fk_SubGroupId, fk_NewSubGroupId,
                     fk_cfundid, fk_anc_child, fk_csubgrpid, fk_cnewfundid, fk_newanc_child, fk_newcsubgrpid,
                     fk_ActualcontrolId, fk_NewActualcontrolId, fk_PostedcontrolId, fk_NewPostedcontrolId,
                     fk_Pdeptid, fk_PNewdeptid, fk_cgradeid, fk_cNewgradeid, Prob_CompDate, DueDatePP, SrNo)
                VALUES (?, ?, ?, ?,
                        ?, ?, ?, ?, ?, ?, ?, ?,
                        ?, ?, ?, ?,
                        ?, ?, ?, ?,
                        ?, ?, ?, ?, ?, ?,
                        ?, ?, ?, ?, ?, ?,
                        ?, ?, ?, ?, ?,
                        ?, ?, ?, 1, ?,
                        ?, ?, ?, ?,
                        ?, ?, ?, ?, ?, ?, ?, ?,
                        ?, ?, ?, ?,
                        ?, ?, ?, ?, ?,
                        ?, ?, ?, ?, ?, ?,
                        ?, ?, ?, ?,
                        ?, ?, ?, ?, ?, ?,
                        ?, ?, ?, ?,
                        ?, ?, ?, ?, ?, ?, ?)
            """, [
                pid, pcode, dated, eid,
                emp['fk_ddoid'] or new_ddo, emp['fk_locid'] or new_loc, emp['fk_cityid'] or new_city,
                emp['fk_deptid'] or new_dept, emp['fk_disid'], emp['fk_desgid'] or new_desig,
                emp['fk_natureid'] or new_nature, emp['fk_gradeid'] or new_grade,
                emp['fk_anc'], emp['fk_fundid'], emp['fk_bankid'], emp['bankaccountno'] or '',
                float(emp['curbasic'] or 0), float(emp['gradepay'] or 0),
                float(emp['nextincamount'] or 0), float(emp['specialpay'] or 0),
                new_ddo, new_loc, new_city, new_dept, new_dis, new_desig,
                new_nature, new_grade, new_anc, new_fund, new_bank, new_accno,
                new_basic, new_gp, new_inc, new_sp, new_asso,
                due_month, due_year, status, remarks,
                uid, uid, dt_id, dt_id,
                emp['workdetails'] or '', new_work, title, desc1, desc2, desc3, desc4, desc5,
                emp['postinglocation'] or emp['fk_locid'] or new_loc,
                emp['postingddo'] or emp['fk_ddoid'] or new_ddo, new_pddo, new_ploc,
                from_dt, to_dt, emp['fk_pdesgid'] or emp['fk_desgid'] or new_desig, new_pdesig,
                str(emp['fk_saltypeid'] or '6'),
                emp['level_type'] or '', emp['level_name'] or '', emp['cell_number'] or '',
                new_ltype, new_lname, new_cell,
                lpc_type, lpc_dt, str(emp['fk_SubGroupId'] or ''), new_sg,
                emp['fk_cfundid'], emp['fk_anc_child'], str(emp['fk_cSubGroupId'] or '') or None,
                new_cfund, new_canc, new_csg,
                emp['fk_controllingid'] or '', new_ctrl,
                emp['fk_postedcontrollingid'] or emp['fk_controllingid'] or '', new_pctrl,
                emp['fk_Pdeptid'] or emp['fk_deptid'] or '', new_pdept,
                emp['fk_cgradeid'] or emp['fk_gradeid'] or '', new_cgrade,
                prob_dt, due_pp, sr_no,
            ])
            msg = f'Record Saved Successfully ! ({pid})'

        # Sync employee master (protect curbasic when editing 2nd/child scheme in schemewise mode)
        if is_parent_scheme:
            DB.execute("""
                UPDATE SAL_Employee_Mst
                SET fk_controllingid=?, fk_ddoid=?, fk_locid=?, fk_deptid=?,
                    fk_postedcontrollingid=?, postingddo=?, postinglocation=?, fk_Pdeptid=?,
                    fk_desgid=?, fk_pdesgid=?, fk_gradeid=?, fk_cgradeid=?,
                    fk_natureid=?, fk_cityid=?, fk_fundid=?, fk_SubGroupId=?, fk_anc=?,
                    fk_disid=?, fK_Asso_ID=COALESCE(?, fK_Asso_ID), workdetails=?,
                    fk_bankid=COALESCE(?, fk_bankid), bankaccountno=COALESCE(NULLIF(?, ''), bankaccountno),
                    level_type=?, level_name=?, cell_number=?,
                    curbasic=?, gradepay=?, specialpay=?, nextincamount=?, ishandicap=?,
                    fk_cfundid=COALESCE(?, fk_cfundid), fk_cSubGroupId=COALESCE(?, fk_cSubGroupId),
                    fk_anc_child=COALESCE(?, fk_anc_child),
                    fk_updUserID=?, fk_updDateID=?
                WHERE pk_empid=?
            """, [
                new_ctrl, new_ddo, new_loc, new_dept,
                new_pctrl, new_pddo, new_ploc, new_pdept,
                new_desig, new_pdesig, new_grade, new_cgrade,
                new_nature, new_city, new_fund, new_sg, new_anc,
                new_dis, new_asso, new_work,
                new_bank, new_accno,
                new_ltype, new_lname, new_cell,
                new_basic, new_gp, new_sp, new_inc, handicap,
                new_cfund, new_csg, new_canc,
                uid, dt_id, eid,
            ])
        else:
            DB.execute("""
                UPDATE SAL_Employee_Mst
                SET fk_cfundid=?, fk_cSubGroupId=?, fk_anc_child=?, fk_updUserID=?, fk_updDateID=?
                WHERE pk_empid=?
            """, [new_cfund, new_csg, new_canc, uid, dt_id, eid])

        # Save submitted earnings heads into SAL_EmployeeHead_Details (isolated by target fk_anc)
        target_anc = new_anc if is_parent_scheme else new_canc
        for key in data.keys():
            if key.startswith('ehead_amt_'):
                hid = safe_int(key.replace('ehead_amt_', ''), 0)
                if not hid:
                    continue
                amt = safe_float(data.get(key), 0.0, 0.0, 99999999.0)
                eff_iso = safe_date_iso(data.get(f'ehead_dt_{hid}')) or dated
                ex_h = DB.fetch_one(
                    "SELECT TOP 1 Pk_EmpHeadId FROM SAL_EmployeeHead_Details WHERE fk_empid = ? AND fk_headid = ? AND ISNULL(fk_anc, 0) = ? ORDER BY Pk_EmpHeadId DESC",
                    [eid, hid, target_anc or 0],
                )
                if ex_h:
                    DB.execute(
                        "UPDATE SAL_EmployeeHead_Details SET amount = ?, effectdate = ?, fk_updUserID = ?, fk_updDateID = ? WHERE Pk_EmpHeadId = ?",
                        [amt, eff_iso, uid, dt_id, ex_h['Pk_EmpHeadId']],
                    )
                elif amt > 0:
                    DB.execute("""
                        INSERT INTO SAL_EmployeeHead_Details
                            (fk_empid, fk_headid, amount, effectdate, ismanual, fk_anc, fk_updUserID, fk_updDateID)
                        VALUES (?, ?, ?, ?, 0, ?, ?, ?)
                    """, [eid, hid, amt, eff_iso, target_anc, uid, dt_id])

        return True, msg

    @staticmethod
    def delete_promotion_transfer(pk_pid):
        pid = safe_str(pk_pid, 25)
        if not pid:
            return False, 'Invalid Promotion/Transfer ID.'
        exists = DB.fetch_scalar("SELECT COUNT(*) FROM SAL_EmpPromotion_Details WHERE pk_pid = ?", [pid]) or 0
        if not exists:
            return False, 'Promotion/Transfer record not found.'
        DB.execute("DELETE FROM SAL_EmpIncrement_Head WHERE fk_pid = ?", [pid])
        DB.execute("DELETE FROM SAL_EmpPromotion_Details WHERE pk_pid = ?", [pid])
        return True, 'Record Deleted Successfully !'

    @staticmethod
    def get_promotions(filters):
        sql = """
            SELECT TOP 150 P.pk_pid AS id, P.promotioncode, CONVERT(VARCHAR(10), P.dated, 120) AS dated,
                   E.empcode, E.empname, P.ptstatus,
                   ISNULL(D1.designation,'') AS old_desig, ISNULL(D2.designation,'') AS new_desig,
                   P.earlierbasic, P.newbasic, ISNULL(P.remarks,'') AS remarks
            FROM SAL_EmpPromotion_Details P
            INNER JOIN SAL_Employee_Mst E ON P.fk_empid = E.pk_empid
            LEFT JOIN SAL_Designation_Mst D1 ON P.fk_desgid = D1.pk_desgid
            LEFT JOIN SAL_Designation_Mst D2 ON P.fk_newdesgid = D2.pk_desgid
            WHERE 1=1
        """
        params = []
        if filters.get('emp_code'):
            sql += " AND (E.empcode LIKE ? OR E.empname LIKE ?)"
            like = f"%{safe_str(filters['emp_code'], 60)}%"
            params.extend([like, like])
        sql += " ORDER BY P.dated DESC"
        return DB.fetch_all(sql, params)

    @staticmethod
    def get_arrears(filters):
        sql = """
            SELECT TOP 150 A.pk_arrearid AS id, E.empcode, E.empname, ISNULL(DP.description,'') AS department,
                   ISNULL(B.bankname,'') AS bankname, ISNULL(B.IFSCCode,'') AS ifsc_code, ISNULL(A.bankacno,'') AS bankacno,
                   A.fk_monthId, A.fk_yearId, A.arreartype,
                   CONVERT(VARCHAR(10), A.fromdate, 120) AS fromdate, CONVERT(VARCHAR(10), A.todate, 120) AS todate,
                   ISNULL(A.RateGross,0) AS rate_gross, ISNULL(A.GrossTotal,0) AS gross,
                   ISNULL(A.TotNPS,0) AS tot_nps, ISNULL(A.TotalDeductions,0) AS deductions,
                   ISNULL(A.IT,0) AS it_amt, ISNULL(A.NetPay,0) AS net_pay,
                   ISNULL(A.transfertopf,0) AS transfertopf, ISNULL(A.locked,0) AS locked
            FROM SAL_Employee_Arrear_Mst A
            INNER JOIN SAL_Employee_Mst E ON A.fk_empid = E.pk_empid
            LEFT JOIN Department_Mst DP ON A.fk_deptid = DP.pk_deptid
            LEFT JOIN SAL_Bank_Mst B ON A.fk_bankid = B.pk_bankid
            WHERE 1=1
        """
        params = []
        if filters.get('month'):
            sql += " AND A.fk_monthId = ?"
            params.append(safe_int(filters['month'], 0))
        if filters.get('year'):
            sql += " AND A.fk_yearId = ?"
            params.append(safe_int(filters['year'], 0))
        if filters.get('controlling_id'):
            sql += " AND A.fk_Controllid = ?"
            params.append(safe_str(filters['controlling_id'], 25))
        if filters.get('fund_id'):
            sql += " AND A.fk_fundid = ?"
            params.append(safe_str(filters['fund_id'], 25))
        if filters.get('bank_id'):
            sql += " AND A.fk_bankid = ?"
            params.append(safe_str(filters['bank_id'], 25))
        atype = filters.get('arrear_type') or ''
        if atype == 'DA Arrear':
            sql += " AND A.arreartype IN ('D', 'DA')"
        elif atype == 'Other Arrear':
            sql += " AND A.arreartype NOT IN ('D', 'DA')"
        rtype = filters.get('report_type') or ''
        if rtype == 'IT Statement':
            sql += " AND ISNULL(A.IT, 0) > 0"
        elif rtype in ('NPS Deduction', 'GPF Deduction', 'CPF Deduction', 'PF Bank Statement'):
            sql += " AND (ISNULL(A.TotNPS, 0) > 0 OR ISNULL(A.transfertopf, 0) = 1)"
        elif rtype == 'Recovery':
            sql += " AND ISNULL(A.TotalDeductions, 0) > 0"
        if filters.get('emp_code'):
            sql += " AND (E.empcode LIKE ? OR E.empname LIKE ?)"
            like = f"%{safe_str(filters['emp_code'], 60)}%"
            params.extend([like, like])
        sql += " ORDER BY A.dated DESC, A.pk_arrearid DESC"
        return DB.fetch_all(sql, params)

    @staticmethod
    def get_arrear_bills(filters):
        sql = """
            SELECT TOP 100 B.pk_billid AS id, B.billno, ISNULL(B.manualbillno,'') AS manualbillno,
                   CONVERT(VARCHAR(10), B.dated, 120) AS dated, B.fk_monthId, B.fk_yearId,
                   ISNULL(DDO.Description,'') AS ddo, ISNULL(B.arreartype,'') AS arreartype,
                   ISNULL(B.passed,0) AS passed, ISNULL(B.lock,0) AS locked
            FROM SAL_Arrear_Bill_Mst B
            LEFT JOIN DDO_Mst DDO ON B.fk_ddoid = DDO.pk_ddoid
            WHERE 1=1
        """
        params = []
        if filters.get('month'):
            sql += " AND B.fk_monthId = ?"
            params.append(safe_int(filters['month'], 0))
        if filters.get('year'):
            sql += " AND B.fk_yearId = ?"
            params.append(safe_int(filters['year'], 0))
        sql += " ORDER BY B.dated DESC"
        return DB.fetch_all(sql, params)

    @staticmethod
    def get_ltc_records(is_bill=False):
        if is_bill:
            return DB.fetch_all("""
                SELECT TOP 100 B.pk_billid AS id, B.billno, CONVERT(VARCHAR(10), B.dated, 120) AS dated,
                       B.fk_monthId, B.fk_yearId, ISNULL(E.empcode,'') AS empcode, ISNULL(E.empname,'') AS empname,
                       ISNULL(B.Basic,0) AS basic, ISNULL(B.DA,0) AS da, ISNULL(B.IT,0) AS it_amt, ISNULL(B.passed,0) AS passed
                FROM SAL_LTC_Bill_Mst B
                LEFT JOIN SAL_Employee_Mst E ON B.fk_empid = E.pk_empid
                ORDER BY B.dated DESC
            """)
        return DB.fetch_all("""
            SELECT TOP 100 L.pk_ltcid AS id, E.empcode, E.empname, ISNULL(DP.description,'') AS department,
                   L.fromdate, L.todate, L.PaidAmount, ISNULL(L.remarks,'') AS remarks
            FROM SAL_LTC_Detail L
            INNER JOIN SAL_Employee_Mst E ON L.fk_empid = E.pk_empid
            LEFT JOIN Department_Mst DP ON E.fk_deptid = DP.pk_deptid
            ORDER BY L.pk_ltcid DESC
        """)

    @staticmethod
    def get_leave_encashments(is_arrear=False, is_bill=False):
        if is_bill:
            return DB.fetch_all("""
                SELECT TOP 100 B.pk_billid AS id, B.billno, CONVERT(VARCHAR(10), B.dated, 120) AS dated,
                       B.fk_monthId, B.fk_yearId, ISNULL(DDO.Description,'') AS ddo,
                       ISNULL(E.empcode,'') AS empcode, ISNULL(E.empname,'') AS empname,
                       ISNULL(B.passed,0) AS passed, ISNULL(B.remarks,'') AS remarks
                FROM SAL_PLEncashment_Bill_Mst B
                LEFT JOIN DDO_Mst DDO ON B.fk_ddoid = DDO.pk_ddoid
                LEFT JOIN SAL_Employee_Mst E ON B.fk_empid = E.pk_empid
                WHERE ISNULL(B.isArrear, 0) = ?
                ORDER BY B.dated DESC
            """, [1 if is_arrear else 0])
        return DB.fetch_all("""
            SELECT TOP 100 T.pk_encashmentid AS id, E.empcode, E.empname,
                   CONVERT(VARCHAR(10), T.encashdate, 120) AS encashdate,
                   T.encashedleaves, ISNULL(T.BasicPay,0) AS basic, ISNULL(T.DearnesAllowance,0) AS da,
                   T.totalamount, ISNULL(T.IncomeTax,0) AS it_amt, ISNULL(T.NetPayment,0) AS net_pay
            FROM SAL_Leave_Encashment_Trn T
            INNER JOIN SAL_Employee_Mst E ON T.fk_empid = E.pk_empid
            WHERE ISNULL(T.isArrear, 0) = ?
            ORDER BY T.encashdate DESC
        """, [1 if is_arrear else 0])

    @staticmethod
    def get_gratuity_bills(is_arrear=False):
        return DB.fetch_all("""
            SELECT TOP 100 G.pk_grtId AS id, G.fk_BillId, E.empcode, E.empname, ISNULL(DP.description,'') AS department,
                   ISNULL(G.amount,0) AS amount, ISNULL(G.Already_PaidGratuity,0) AS paid, ISNULL(G.Tobe_PaidGratuity,0) AS to_pay
            FROM SAL_Gratuity_bill_dtl G
            LEFT JOIN SAL_Employee_Mst E ON G.fk_empid = E.pk_empid
            LEFT JOIN Department_Mst DP ON E.fk_deptid = DP.pk_deptid
            WHERE ISNULL(G.IsArrear, 0) = ?
            ORDER BY G.pk_grtId DESC
        """, [1 if is_arrear else 0])

    @staticmethod
    def get_education_bills():
        return DB.fetch_all("""
            SELECT TOP 100 ED.PK_eduid AS id, ED.fk_billId, E.empcode, E.empname, ISNULL(DDO.Description,'') AS ddo,
                   CONVERT(VARCHAR(10), ED.fromdate, 120) AS fromdate, CONVERT(VARCHAR(10), ED.todate, 120) AS todate,
                   ISNULL(ED.amount,0) AS amount, ISNULL(ED.IT,0) AS it_amt, ISNULL(ED.remarks,'') AS remarks
            FROM sal_education_allowance_details ED
            LEFT JOIN SAL_Employee_Mst E ON ED.fk_empid = E.pk_empid
            LEFT JOIN DDO_Mst DDO ON ED.fk_ddoid = DDO.pk_ddoid
            ORDER BY ED.PK_eduid DESC
        """)

    @staticmethod
    def get_fma_bills():
        return DB.fetch_all("""
            SELECT TOP 100 F.pk_FMAID AS id, E.empcode, E.empname, ISNULL(DP.description,'') AS department,
                   ISNULL(DDO.Description,'') AS ddo, CONVERT(VARCHAR(10), F.EffectiveDate, 120) AS effective_date
            FROM SAL_FMAeffective_Trn F
            INNER JOIN SAL_Employee_Mst E ON F.fk_empid = E.pk_empid
            LEFT JOIN Department_Mst DP ON E.fk_deptid = DP.pk_deptid
            LEFT JOIN DDO_Mst DDO ON E.fk_ddoid = DDO.pk_ddoid
            ORDER BY F.pk_FMAID DESC
        """)

    # ==========================================================================
    # PART 3: PAYROLL REPORTS (ALL 20 LIVE PAGES)
    # ==========================================================================
    @staticmethod
    def get_deduction_report(filters):
        month = safe_int(filters.get('month'), 0)
        year = safe_int(filters.get('year'), 0)
        if not (month and year):
            latest = DB.fetch_one("SELECT TOP 1 fk_monthId, fk_yearId FROM SAL_Salary_Master ORDER BY fk_yearId DESC, fk_monthId DESC")
            if latest:
                month, year = latest['fk_monthId'], latest['fk_yearId']
        ded_type = safe_str(filters.get('deduction_type'), 40)
        if ded_type == 'Income Tax':
            sql = """
                SELECT TOP 200 E.empcode, E.empname, ISNULL(DP.description,'') AS department,
                       ISNULL(DDO.Description,'') AS ddo, 'Income Tax (TDS)' AS head_name,
                       SUM(ISNULL(S.IT, 0) + ISNULL(S.CsurCharge, 0) + ISNULL(S.ECessCharge, 0)) AS amount
                FROM SAL_Salary_Master S
                INNER JOIN SAL_Employee_Mst E ON S.fk_empid = E.pk_empid
                LEFT JOIN Department_Mst DP ON S.fk_deptid = DP.pk_deptid
                LEFT JOIN DDO_Mst DDO ON S.fk_ddoid = DDO.pk_ddoid
                WHERE S.fk_monthId = ? AND S.fk_yearId = ? AND (ISNULL(S.IT, 0) > 0)
            """
            params = [month, year]
            if filters.get('ddo_id'):
                sql += " AND S.fk_ddoid = ?"
                params.append(safe_str(filters['ddo_id'], 25))
            if filters.get('bill_type') == 'Stop Salary Bill':
                sql += " AND S.stopsalary = 'Y'"
            if filters.get('emp_code'):
                sql += " AND (E.empcode LIKE ? OR E.empname LIKE ?)"
                like = f"%{safe_str(filters['emp_code'], 60)}%"
                params.extend([like, like])
            sql += " GROUP BY E.empcode, E.empname, DP.description, DDO.Description ORDER BY E.empname"
            return DB.fetch_all(sql, params), month, year

        sql = """
            SELECT TOP 200 E.empcode, E.empname, ISNULL(DP.description,'') AS department,
                   ISNULL(DDO.Description,'') AS ddo, H.description AS head_name,
                   SUM(ISNULL(SD.paid_amount, 0)) AS amount
            FROM SAL_Salary_Master S
            INNER JOIN SAL_SalaryHead_Details SD ON S.pk_salid = SD.fk_salid
            INNER JOIN SAL_Head_Mst H ON SD.fk_headid = H.pk_headid AND H.headtype = 'D'
            INNER JOIN SAL_Employee_Mst E ON S.fk_empid = E.pk_empid
            LEFT JOIN Department_Mst DP ON S.fk_deptid = DP.pk_deptid
            LEFT JOIN DDO_Mst DDO ON S.fk_ddoid = DDO.pk_ddoid
            LEFT JOIN SAL_Designation_Mst DS ON S.fk_desgid = DS.pk_desgid
            WHERE S.fk_monthId = ? AND S.fk_yearId = ? AND ISNULL(SD.paid_amount, 0) > 0
        """
        params = [month, year]
        if ded_type == 'GPF':
            sql += " AND SD.fk_headid IN (89, 10, 27, 149)"
        elif ded_type == 'CPF':
            sql += " AND SD.fk_headid IN (93, 125, 91, 114)"
        elif ded_type == 'NPS':
            sql += " AND SD.fk_headid IN (107, 106, 121)"
        elif ded_type == 'INSURANCE':
            sql += " AND SD.fk_headid IN (14, 15, 122)"
        elif ded_type == 'LOAN':
            sql += " AND (H.description LIKE '%Loan%' OR H.description LIKE '%HBL%')"
        elif ded_type == 'ADVANCE':
            sql += " AND (H.description LIKE '%Adv%' OR H.description LIKE '%Ad.%')"
        elif ded_type == 'Other Deduction':
            sql += " AND SD.fk_headid NOT IN (89, 10, 27, 149, 93, 125, 91, 114, 107, 106, 121, 14, 15, 122, 130)"
        if filters.get('head_id'):
            sql += " AND SD.fk_headid = ?"
            params.append(safe_int(filters['head_id'], 0))
        if filters.get('ddo_id'):
            sql += " AND S.fk_ddoid = ?"
            params.append(safe_str(filters['ddo_id'], 25))
        if filters.get('class_id'):
            sql += " AND DS.fk_classid = ?"
            params.append(safe_str(filters['class_id'], 25))
        if filters.get('bank_id'):
            sql += " AND S.fk_bankid = ?"
            params.append(safe_str(filters['bank_id'], 25))
        if filters.get('bill_type') == 'Stop Salary Bill':
            sql += " AND S.stopsalary = 'Y'"
        if filters.get('emp_code'):
            sql += " AND (E.empcode LIKE ? OR E.empname LIKE ?)"
            like = f"%{safe_str(filters['emp_code'], 60)}%"
            params.extend([like, like])
        sql += " GROUP BY E.empcode, E.empname, DP.description, DDO.Description, H.description ORDER BY H.description, E.empname"
        return DB.fetch_all(sql, params), month, year

    @staticmethod
    def get_salary_range_register(filters):
        fyr = safe_int(filters.get('from_year'), 0)
        tyr = safe_int(filters.get('to_year'), 0)
        fm = safe_int(filters.get('from_month'), 1, 1, 12)
        tm = safe_int(filters.get('to_month'), 12, 1, 12)
        if not fyr:
            latest = DB.fetch_one("SELECT TOP 1 fk_monthId, fk_yearId FROM SAL_Salary_Master ORDER BY fk_yearId DESC, fk_monthId DESC")
            fyr = latest['fk_yearId'] if latest else datetime.now().year
            tyr = tyr or fyr
            fm = latest['fk_monthId'] if latest else 1
            tm = fm
        tyr = tyr or fyr
        sql = """
            SELECT TOP 200 S.pk_salid AS id, S.fk_monthId, S.fk_yearId, E.empcode, E.empname,
                   ISNULL(E.panno,'') AS panno, ISNULL(D.designation,'') AS designation,
                   ISNULL(DP.description,'') AS department, ISNULL(DDO.Description,'') AS ddo,
                   ISNULL(F.fundtype,'') AS fund_type,
                   ISNULL(S.basic,0) AS basic, ISNULL(S.EarnGross,0) AS gross,
                   ISNULL(S.IT,0) AS it_amt, ISNULL(S.ProfTax,0) AS pt_amt,
                   ISNULL(S.TotalDeductions,0) AS deductions, ISNULL(S.NetPay,0) AS net_pay
            FROM SAL_Salary_Master S
            INNER JOIN SAL_Employee_Mst E ON S.fk_empid = E.pk_empid
            LEFT JOIN SAL_Designation_Mst D ON S.fk_desgid = D.pk_desgid
            LEFT JOIN Department_Mst DP ON S.fk_deptid = DP.pk_deptid
            LEFT JOIN DDO_Mst DDO ON S.fk_ddoid = DDO.pk_ddoid
            LEFT JOIN fundtype_master F ON S.fk_fundid = F.pk_fundid
            WHERE (S.fk_yearId * 100 + S.fk_monthId) BETWEEN ? AND ?
        """
        params = [fyr * 100 + fm, tyr * 100 + tm]
        if filters.get('ddo_id'):
            sql += " AND S.fk_ddoid = ?"
            params.append(safe_str(filters['ddo_id'], 25))
        if filters.get('dept_id'):
            sql += " AND S.fk_deptid = ?"
            params.append(safe_str(filters['dept_id'], 25))
        if filters.get('fund_id'):
            sql += " AND S.fk_fundid = ?"
            params.append(safe_str(filters['fund_id'], 25))
        if filters.get('report_type') == 'IT Register':
            sql += " AND ISNULL(S.IT, 0) > 0"
        if filters.get('emp_code'):
            sql += " AND (E.empcode LIKE ? OR E.empname LIKE ?)"
            like = f"%{safe_str(filters['emp_code'], 60)}%"
            params.extend([like, like])
        sql += " ORDER BY S.fk_yearId DESC, S.fk_monthId DESC, E.empname"
        return DB.fetch_all(sql, params), fm, tm, fyr, tyr

    @staticmethod
    def get_quarter_report(filters):
        sql = """
            SELECT TOP 250 ISNULL(C.cityname,'') AS city_name, ISNULL(QC.category,'') AS cat_name,
                   Q.quarterno, ISNULL(Q.carpetarea,'') AS carpetarea,
                   CASE Q.qcondition WHEN 'G' THEN 'Good' WHEN 'S' THEN 'Satisfactory' WHEN 'B' THEN 'Bad' ELSE ISNULL(Q.qcondition,'') END AS cond_label,
                   ISNULL(Q.isallotted,0) AS isallotted, ISNULL(Q.rent,0) AS rent,
                   ISNULL(E.empcode,'') AS allottee_code, ISNULL(E.empname,'') AS allottee_name,
                   CONVERT(VARCHAR(10), T.allotdate, 120) AS allot_date
            FROM SAL_Quarter_Mst Q
            LEFT JOIN SAL_City_Mst C ON Q.fk_cityid = C.pk_cityid
            LEFT JOIN SAL_QuarterCategory_Mst QC ON Q.fk_qcatid = QC.pk_qcatid
            OUTER APPLY (
                SELECT TOP 1 fk_empid, allotdate FROM SAL_EmployeeQuarter_Details EQ
                WHERE EQ.fk_quarterid = Q.pk_quarterid AND ISNULL(EQ.isallotted, 0) = 1
                ORDER BY EQ.allotdate DESC
            ) T
            LEFT JOIN SAL_Employee_Mst E ON T.fk_empid = E.pk_empid
            WHERE 1=1
        """
        params = []
        if filters.get('city_id'):
            sql += " AND Q.fk_cityid = ?"
            params.append(safe_str(filters['city_id'], 25))
        if filters.get('qcat_id'):
            sql += " AND Q.fk_qcatid = ?"
            params.append(safe_str(filters['qcat_id'], 25))
        cond = filters.get('condition') or ''
        if cond == 'Good':
            sql += " AND Q.qcondition = 'G'"
        elif cond == 'Satisfactory':
            sql += " AND Q.qcondition = 'S'"
        elif cond == 'Bad':
            sql += " AND Q.qcondition IN ('B', 'D')"
        rtype = filters.get('report_type') or ''
        if rtype == 'Vacant Quarter List':
            sql += " AND ISNULL(Q.isallotted, 0) = 0"
        elif rtype == 'Alloted Quarter List':
            sql += " AND ISNULL(Q.isallotted, 0) = 1"
        sql += " ORDER BY C.cityname, QC.category, Q.quarterno"
        return DB.fetch_all(sql, params)

    @staticmethod
    def get_master_report_data(report_type):
        mapping = {
            'List of Formula': (
                ['S.No.', 'Formula ID', 'Description', 'Formula', 'Order'],
                "SELECT pk_formulaid, formula_desc, formula, orderlevel FROM SAL_Formula_Mst ORDER BY orderlevel, formula_desc"
            ),
            'List of Bank': (
                ['S.No.', 'Bank ID', 'Bank Name', 'Branch', 'IFSC Code', 'City'],
                "SELECT pk_bankid, bankname, ISNULL(BranchName,''), ISNULL(IFSCCode,''), ISNULL(CityName,'') FROM SAL_Bank_Mst ORDER BY bankname"
            ),
            'List of Category': (
                ['S.No.', 'Category ID', 'Category Name'],
                "SELECT pk_catid, category FROM SAL_Category_Mst ORDER BY category"
            ),
            'List of City': (
                ['S.No.', 'City ID', 'City Name', 'Metro'],
                "SELECT pk_cityid, cityname, metro FROM SAL_City_Mst ORDER BY cityname"
            ),
            'List of City Category': (
                ['S.No.', 'ID', 'City Category'],
                "SELECT pk_ccid, citycategory FROM SAL_CityCategory_Mst ORDER BY citycategory"
            ),
            'List of Grade': (
                ['S.No.', 'Grade ID', 'Grade Name', 'Grade Details', 'Grade Pay', 'Level'],
                "SELECT pk_gradeid, ISNULL(gradename,''), gradedetails, gradepay, ISNULL(gradecode,'') FROM SAL_Grade_Mst ORDER BY gradepay DESC"
            ),
            'List of Department': (
                ['S.No.', 'Dept ID', 'Department Name'],
                "SELECT pk_deptid, description FROM Department_Mst ORDER BY description"
            ),
            'List of Designation': (
                ['S.No.', 'Desig ID', 'Designation'],
                "SELECT TOP 300 pk_desgid, designation FROM SAL_Designation_Mst ORDER BY designation"
            ),
            'List of Head': (
                ['S.No.', 'Head ID', 'Description', 'Short Desc', 'Type', 'Order', 'Active'],
                "SELECT pk_headid, description, shortdesc, CASE headtype WHEN 'E' THEN 'Earning' ELSE 'Deduction' END, displayorder, active FROM SAL_Head_Mst ORDER BY headtype DESC, displayorder"
            ),
            'List of DDO': (
                ['S.No.', 'DDO ID', 'Code', 'DDO Description', 'TAN No'],
                "SELECT pk_ddoid, Code, Description, ISNULL(TANNo,'') FROM DDO_Mst ORDER BY Description"
            ),
            'List of Location': (
                ['S.No.', 'Location ID', 'Location Name'],
                "SELECT pk_locid, locname FROM Location_Mst ORDER BY locname"
            ),
            'List of Fund Type': (
                ['S.No.', 'Fund ID', 'Fund Type'],
                "SELECT pk_fundid, fundtype FROM fundtype_master ORDER BY OrderNo, fundtype"
            ),
            'List of Nature': (
                ['S.No.', 'Nature ID', 'Nature Name', 'Code'],
                "SELECT pk_natureid, nature, ISNULL(naturecode,'') FROM SAL_Nature_Mst ORDER BY nature"
            ),
            'List of Religion': (
                ['S.No.', 'Religion ID', 'Religion'],
                "SELECT pk_religionid, religiontype FROM Religion_Mst ORDER BY religiontype"
            ),
        }
        key = report_type if report_type in mapping else 'List of Head'
        headers, sql = mapping[key]
        raw = DB.fetch_all(sql)
        rows = [[i + 1] + list(r.values()) for i, r in enumerate(raw)]
        return key, headers, rows

    @staticmethod
    def get_yearly_status_by_type(report_type, filters):
        rt = report_type or 'LTC'
        if rt == 'LTC':
            raw = HrmsPayrollModel.get_ltc_records(is_bill=True)
            return ['S.No.', 'Bill No', 'Date', 'Emp Code', 'Employee Name', 'Basic', 'DA', 'IT'], [[i+1, r['billno'], r['dated'], r['empcode'], r['empname'], f"{float(r['basic'] or 0):.2f}", f"{float(r['da'] or 0):.2f}", f"{float(r['it_amt'] or 0):.2f}"] for i, r in enumerate(raw)]
        elif rt in ('Gratuity', 'Gratuity Arrear'):
            raw = HrmsPayrollModel.get_gratuity_bills(is_arrear=(rt == 'Gratuity Arrear'))
            return ['S.No.', 'Bill ID', 'Emp Code', 'Employee Name', 'Department', 'Total Amt', 'Already Paid', 'To Be Paid'], [[i+1, r['fk_BillId'], r['empcode'], r['empname'], r['department'], f"{float(r['amount'] or 0):.2f}", f"{float(r['paid'] or 0):.2f}", f"{float(r['to_pay'] or 0):.2f}"] for i, r in enumerate(raw)]
        elif rt in ('Leave Encashment', 'Leave Encashment Arrear'):
            raw = HrmsPayrollModel.get_leave_encashments(is_arrear=(rt == 'Leave Encashment Arrear'), is_bill=False)
            return ['S.No.', 'Emp Code', 'Employee Name', 'Date', 'Days', 'Basic', 'DA', 'Total', 'IT', 'Net Pay'], [[i+1, r['empcode'], r['empname'], r['encashdate'], r['encashedleaves'], f"{float(r['basic'] or 0):.2f}", f"{float(r['da'] or 0):.2f}", f"{float(r['totalamount'] or 0):.2f}", f"{float(r['it_amt'] or 0):.2f}", f"{float(r['net_pay'] or 0):.2f}"] for i, r in enumerate(raw)]
        elif rt == 'Education Allowance':
            raw = HrmsPayrollModel.get_education_bills()
            return ['S.No.', 'Bill ID', 'Emp Code', 'Employee Name', 'DDO', 'From Date', 'To Date', 'Amount', 'IT'], [[i+1, r['fk_billId'], r['empcode'], r['empname'], r['ddo'], r['fromdate'], r['todate'], f"{float(r['amount'] or 0):.2f}", f"{float(r['it_amt'] or 0):.2f}"] for i, r in enumerate(raw)]
        elif rt == 'Arrear':
            raw = HrmsPayrollModel.get_arrears(filters)
            return ['S.No.', 'Emp Code', 'Employee Name', 'Department', 'Month/Year', 'From', 'To', 'Gross', 'IT', 'Net Pay'], [[i+1, r['empcode'], r['empname'], r['department'], f"{r['fk_monthId']}/{r['fk_yearId']}", r['fromdate'], r['todate'], f"{float(r['gross'] or 0):.2f}", f"{float(r['it_amt'] or 0):.2f}", f"{float(r['net_pay'] or 0):.2f}"] for i, r in enumerate(raw)]
        else:  # Pay Stopped Salary
            raw, _, _ = HrmsPayrollModel.get_salary_process_rows(filters, stopped_only=True)
            return ['S.No.', 'Emp Code', 'Employee Name', 'Designation', 'Department', 'Month/Year', 'Gross', 'Net Pay'], [[i+1, r['empcode'], r['empname'], r['designation'], r['department'], f"{r['fk_monthId']}/{r['fk_yearId']}", f"{float(r['gross'] or 0):.2f}", f"{float(r['net_pay'] or 0):.2f}"] for i, r in enumerate(raw)]

    @staticmethod
    def get_post_details_by_mode(filters, view_mode='PREVIEW'):
        where, params = "WHERE 1=1", []
        if filters.get('ddo_id'):
            where += " AND M.fk_ddoid = ?"
            params.append(safe_str(filters['ddo_id'], 25))
        if filters.get('dept_id'):
            where += " AND M.fk_deptid = ?"
            params.append(safe_str(filters['dept_id'], 25))
        if filters.get('desig_id'):
            where += " AND M.fk_desigid = ?"
            params.append(safe_str(filters['desig_id'], 25))
        if filters.get('fund_id'):
            where += " AND M.fk_fundtypeid = ?"
            params.append(safe_str(filters['fund_id'], 25))
        emp_type = filters.get('emp_type') or ''
        if emp_type == 'Teaching':
            where += " AND CL.isTeaching = 1"
        elif emp_type == 'Non Teaching':
            where += " AND ISNULL(CL.isTeaching, 0) = 0"

        if view_mode == 'SCHEME WISE':
            rows = DB.fetch_all(f"""
                SELECT TOP 200 ISNULL(F.fundtype,'Unassigned') AS fund_type,
                       ISNULL(SG.SchemeGroupName,'General') AS scheme_group,
                       ISNULL(DS.designation,'') AS designation,
                       SUM(ISNULL(M.posts,0)) AS sanctioned_posts
                FROM SAL_DesignationFundType_Map M
                LEFT JOIN fundtype_master F ON M.fk_fundtypeid = F.pk_fundid
                LEFT JOIN BMS_SchemeGroup_Mst SG ON M.fk_SchemeGroupId = SG.Pk_SchemeGroupId
                LEFT JOIN SAL_Designation_Mst DS ON M.fk_desigid = DS.pk_desgid
                LEFT JOIN SAL_Class_Mst CL ON DS.fk_classid = CL.pk_classid
                {where}
                GROUP BY F.fundtype, SG.SchemeGroupName, DS.designation
                ORDER BY F.fundtype, SG.SchemeGroupName, DS.designation
            """, params)
            return ['S.No.', 'Fund Type', 'Scheme Group', 'Designation', 'Sanctioned Posts'], [[i+1, r['fund_type'], r['scheme_group'], r['designation'], r['sanctioned_posts']] for i, r in enumerate(rows)]
        elif view_mode == 'CONSOLIDATE WISE':
            rows = DB.fetch_all(f"""
                SELECT TOP 200 ISNULL(DS.designation,'') AS designation,
                       SUM(ISNULL(M.posts,0)) AS sanctioned_posts,
                       (SELECT COUNT(*) FROM SAL_Employee_Mst E WHERE E.fk_desgid = M.fk_desigid AND ISNULL(E.employeeleftstatus,'N')='N') AS filled_posts
                FROM SAL_DesignationFundType_Map M
                LEFT JOIN SAL_Designation_Mst DS ON M.fk_desigid = DS.pk_desgid
                LEFT JOIN SAL_Class_Mst CL ON DS.fk_classid = CL.pk_classid
                {where}
                GROUP BY DS.designation, M.fk_desigid
                ORDER BY DS.designation
            """, params)
            return ['S.No.', 'Designation', 'Total Sanctioned', 'Total Filled', 'Total Vacant'], [[i+1, r['designation'], r['sanctioned_posts'], r['filled_posts'], (r['sanctioned_posts'] or 0) - (r['filled_posts'] or 0)] for i, r in enumerate(rows)]
        else:
            raw = HrmsPayrollModel.get_post_details(filters)
            return ['S.No.', 'DDO', 'Department', 'Designation', 'Fund Type', 'Sanctioned', 'Filled', 'Vacant'], [[i+1, r['ddo'], r['department'], r['designation'], r['fund_type'], r['sanctioned_posts'], r['filled_posts'], (r['sanctioned_posts'] or 0) - (r['filled_posts'] or 0)] for i, r in enumerate(raw)]

    @staticmethod
    def get_monthly_status_report(month, year, is_arrear=False):
        if not (month and year):
            tbl = 'SAL_Employee_Arrear_Mst' if is_arrear else 'SAL_Salary_Master'
            latest = DB.fetch_one(f"SELECT TOP 1 fk_monthId, fk_yearId FROM {tbl} ORDER BY fk_yearId DESC, fk_monthId DESC")
            if latest:
                month, year = latest['fk_monthId'], latest['fk_yearId']
        if is_arrear:
            rows = DB.fetch_all("""
                SELECT ISNULL(DDO.Code, '') AS code,
                       ISNULL(DDO.Description, '') AS ddo,
                       ISNULL(E_AGG.total_emp, 0) AS total_emp,
                       ISNULL(A_AGG.processed, 0) AS processed,
                       CAST(ISNULL(A_AGG.amount_paid, 0) AS FLOAT) AS amount_paid,
                       CASE WHEN ISNULL(E_AGG.total_emp, 0) > ISNULL(A_AGG.processed, 0)
                            THEN ISNULL(E_AGG.total_emp, 0) - ISNULL(A_AGG.processed, 0) ELSE 0 END AS pending,
                       ISNULL(A_AGG.processed, 0) AS emp_count,
                       CAST(ISNULL(A_AGG.gross_total, 0) AS FLOAT) AS gross_total,
                       CAST(ISNULL(A_AGG.ded_total, 0) AS FLOAT) AS ded_total,
                       CAST(ISNULL(A_AGG.amount_paid, 0) AS FLOAT) AS net_total,
                       ISNULL(A_AGG.locked_count, 0) AS locked_count
                FROM DDO_Mst DDO
                LEFT JOIN (
                    SELECT fk_ddoid, COUNT(*) AS total_emp
                    FROM SAL_Employee_Mst
                    WHERE ISNULL(employeeleftstatus, 'N') = 'N'
                    GROUP BY fk_ddoid
                ) E_AGG ON E_AGG.fk_ddoid = DDO.pk_ddoid
                LEFT JOIN (
                    SELECT fk_ddoid, COUNT(*) AS processed,
                           SUM(ISNULL(GrossTotal, 0)) AS gross_total,
                           SUM(ISNULL(TotalDeductions, 0)) AS ded_total,
                           SUM(ISNULL(NetPay, 0)) AS amount_paid,
                           SUM(CASE WHEN ISNULL(locked, 0) = 1 THEN 1 ELSE 0 END) AS locked_count
                    FROM SAL_Employee_Arrear_Mst
                    WHERE fk_monthId = ? AND fk_yearId = ?
                    GROUP BY fk_ddoid
                ) A_AGG ON A_AGG.fk_ddoid = DDO.pk_ddoid
                WHERE ISNULL(E_AGG.total_emp, 0) > 0 OR ISNULL(A_AGG.processed, 0) > 0
                ORDER BY CASE WHEN TRY_CAST(DDO.Code AS INT) IS NULL THEN 1 ELSE 0 END,
                         TRY_CAST(DDO.Code AS INT), DDO.Code, DDO.Description
            """, [month, year])
        else:
            rows = DB.fetch_all("""
                SELECT ISNULL(DDO.Code, '') AS code,
                       ISNULL(DDO.Description, '') AS ddo,
                       ISNULL(E_AGG.total_emp, 0) AS total_emp,
                       ISNULL(S_AGG.processed, 0) AS processed,
                       CAST(ISNULL(S_AGG.amount_paid, 0) AS FLOAT) AS amount_paid,
                       CASE WHEN ISNULL(E_AGG.total_emp, 0) > ISNULL(S_AGG.processed, 0)
                            THEN ISNULL(E_AGG.total_emp, 0) - ISNULL(S_AGG.processed, 0) ELSE 0 END AS pending,
                       ISNULL(S_AGG.processed, 0) AS emp_count,
                       CAST(ISNULL(S_AGG.gross_total, 0) AS FLOAT) AS gross_total,
                       CAST(ISNULL(S_AGG.ded_total, 0) AS FLOAT) AS ded_total,
                       CAST(ISNULL(S_AGG.amount_paid, 0) AS FLOAT) AS net_total,
                       ISNULL(S_AGG.locked_count, 0) AS locked_count
                FROM DDO_Mst DDO
                LEFT JOIN (
                    SELECT fk_ddoid, COUNT(*) AS total_emp
                    FROM SAL_Employee_Mst
                    WHERE ISNULL(employeeleftstatus, 'N') = 'N'
                    GROUP BY fk_ddoid
                ) E_AGG ON E_AGG.fk_ddoid = DDO.pk_ddoid
                LEFT JOIN (
                    SELECT fk_ddoid, COUNT(*) AS processed,
                           SUM(ISNULL(EarnGross, 0)) AS gross_total,
                           SUM(ISNULL(TotalDeductions, 0)) AS ded_total,
                           SUM(ISNULL(NetPay, 0)) AS amount_paid,
                           SUM(CASE WHEN ISNULL(locked, 0) = 1 THEN 1 ELSE 0 END) AS locked_count
                    FROM SAL_Salary_Master
                    WHERE fk_monthId = ? AND fk_yearId = ?
                    GROUP BY fk_ddoid
                ) S_AGG ON S_AGG.fk_ddoid = DDO.pk_ddoid
                WHERE ISNULL(E_AGG.total_emp, 0) > 0 OR ISNULL(S_AGG.processed, 0) > 0
                ORDER BY CASE WHEN TRY_CAST(DDO.Code AS INT) IS NULL THEN 1 ELSE 0 END,
                         TRY_CAST(DDO.Code AS INT), DDO.Code, DDO.Description
            """, [month, year])
        return rows, month, year

    @staticmethod
    def get_gross_classwise_report(filters):
        fyr = safe_int(filters.get('from_year'), 2025, 2000, 2100)
        tyr = safe_int(filters.get('to_year'), fyr, 2000, 2100)
        fm = safe_int(filters.get('from_month'), 1, 1, 12)
        tm = safe_int(filters.get('to_month'), 12, 1, 12)
        sql = """
            SELECT ISNULL(CL.classname, 'Unassigned') AS class_name,
                   COUNT(DISTINCT S.fk_empid) AS emp_count,
                   COUNT(*) AS salary_rows,
                   SUM(ISNULL(S.basic,0)) AS total_basic,
                   SUM(ISNULL(S.EarnGross,0)) AS total_gross,
                   SUM(ISNULL(S.TotalDeductions,0)) AS total_ded,
                   SUM(ISNULL(S.NetPay,0)) AS total_net
            FROM SAL_Salary_Master S
            LEFT JOIN SAL_Designation_Mst D ON S.fk_desgid = D.pk_desgid
            LEFT JOIN SAL_Class_Mst CL ON D.fk_classid = CL.pk_classid
            WHERE (S.fk_yearId * 100 + S.fk_monthId) BETWEEN ? AND ?
        """
        params = [fyr * 100 + fm, tyr * 100 + tm]
        if filters.get('class_id'):
            sql += " AND D.fk_classid = ?"
            params.append(safe_str(filters['class_id'], 25))
        if filters.get('controlling_id'):
            sql += " AND S.fk_controllingid = ?"
            params.append(safe_str(filters['controlling_id'], 25))
        eff_ddo = HrmsPayrollModel._resolve_effective_bill_ddo(filters.get('controlling_id'), filters.get('ddo_id'))
        if eff_ddo:
            sql += " AND S.fk_ddoid = ?"
            params.append(eff_ddo)
        if filters.get('desig_id'):
            sql += " AND S.fk_desgid = ?"
            params.append(safe_str(filters['desig_id'], 25))
        if filters.get('dept_id'):
            sql += " AND S.fk_deptid = ?"
            params.append(safe_str(filters['dept_id'], 25))
        sql += " GROUP BY ISNULL(CL.classname, 'Unassigned') ORDER BY class_name"
        return DB.fetch_all(sql, params)

    @staticmethod
    def get_post_details(filters):
        sql = """
            SELECT TOP 150 ISNULL(DDO.Description,'') AS ddo, ISNULL(DP.description,'') AS department,
                   ISNULL(DS.designation,'') AS designation, ISNULL(F.fundtype,'') AS fund_type,
                   SUM(ISNULL(M.posts,0)) AS sanctioned_posts,
                   (SELECT COUNT(*) FROM SAL_Employee_Mst E
                    WHERE E.fk_desgid = M.fk_desigid AND E.fk_ddoid = M.fk_ddoid AND ISNULL(E.employeeleftstatus,'N')='N') AS filled_posts
            FROM SAL_DesignationFundType_Map M
            LEFT JOIN DDO_Mst DDO ON M.fk_ddoid = DDO.pk_ddoid
            LEFT JOIN Department_Mst DP ON M.fk_deptid = DP.pk_deptid
            LEFT JOIN SAL_Designation_Mst DS ON M.fk_desigid = DS.pk_desgid
            LEFT JOIN fundtype_master F ON M.fk_fundtypeid = F.pk_fundid
            WHERE 1=1
        """
        params = []
        if filters.get('ddo_id'):
            sql += " AND M.fk_ddoid = ?"
            params.append(safe_str(filters['ddo_id'], 25))
        if filters.get('dept_id'):
            sql += " AND M.fk_deptid = ?"
            params.append(safe_str(filters['dept_id'], 25))
        if filters.get('desig_id'):
            sql += " AND M.fk_desigid = ?"
            params.append(safe_str(filters['desig_id'], 25))
        sql += " GROUP BY DDO.Description, DP.description, DS.designation, F.fundtype, M.fk_desigid, M.fk_ddoid ORDER BY DDO.Description, DS.designation"
        return DB.fetch_all(sql, params)

    @staticmethod
    def get_suspended_stopped_employees(filters):
        sql = """
            SELECT TOP 150 E.empcode, E.empname, ISNULL(D.designation,'') AS designation,
                   ISNULL(DP.description,'') AS department, ISNULL(DDO.Description,'') AS ddo,
                   ISNULL(E.suspended,0) AS suspended, ISNULL(E.stopsalary,0) AS stopsalary,
                   CONVERT(VARCHAR(10), E.StopSalEffecDate, 120) AS eff_date, ISNULL(E.remarks,'') AS remarks
            FROM SAL_Employee_Mst E
            LEFT JOIN SAL_Designation_Mst D ON E.fk_desgid = D.pk_desgid
            LEFT JOIN Department_Mst DP ON E.fk_deptid = DP.pk_deptid
            LEFT JOIN DDO_Mst DDO ON E.fk_ddoid = DDO.pk_ddoid
            WHERE (ISNULL(E.suspended,0) = 1 OR ISNULL(E.stopsalary,0) = 1)
        """
        params = []
        rtype = filters.get('report_type') or ''
        if rtype == 'Suspended':
            sql += " AND ISNULL(E.suspended, 0) = 1"
        elif rtype == 'Stop Salary':
            sql += " AND ISNULL(E.stopsalary, 0) = 1"
        if filters.get('ddo_id'):
            sql += " AND E.fk_ddoid = ?"
            params.append(safe_str(filters['ddo_id'], 25))
        if filters.get('dept_id'):
            sql += " AND E.fk_deptid = ?"
            params.append(safe_str(filters['dept_id'], 25))
        if filters.get('emp_code'):
            sql += " AND (E.empcode LIKE ? OR E.empname LIKE ?)"
            like = f"%{safe_str(filters['emp_code'], 60)}%"
            params.extend([like, like])
        sql += " ORDER BY E.empname"
        return DB.fetch_all(sql, params)


    @staticmethod
    def get_marriage_loan_interest_report(filters):
        return DB.fetch_all("""
            SELECT TOP 150 M.pk_MLoanid AS id, E.empcode, E.empname, ISNULL(DP.description,'') AS department,
                   ISNULL(D.designation,'') AS designation, M.fk_finid,
                   M.opningbal, ISNULL(M.closingbal,0) AS closingbal, ISNULL(M.loaninterest,0) AS loaninterest
            FROM SAL_MarriageLoan_Opening_bal M
            INNER JOIN SAL_Employee_Mst E ON M.fk_empid = E.pk_empid
            LEFT JOIN Department_Mst DP ON E.fk_deptid = DP.pk_deptid
            LEFT JOIN SAL_Designation_Mst D ON E.fk_desgid = D.pk_desgid
            ORDER BY M.pk_MLoanid DESC
        """)

    @staticmethod
    def get_challans(filters):
        sql = """
            SELECT TOP 150 C.Pk_Id AS id, C.Fk_BillId, C.ChallanNo,
                   CONVERT(VARCHAR(10), C.Dated, 120) AS dated, ISNULL(C.BSRCode,'') AS bsr_code,
                   CONVERT(VARCHAR(10), C.ChallanDt, 120) AS challan_dt,
                   ISNULL(C.AcknowledgmentNo,'') AS ack_no, ISNULL(C.FiscalQuarter,'') AS fiscal_quarter
            FROM SAL_BillChallan_Mst C
            WHERE 1=1
        """
        params = []
        if filters.get('bill_id'):
            sql += " AND C.Fk_BillId LIKE ?"
            params.append(f"%{safe_str(filters['bill_id'], 40)}%")
        if filters.get('quarter'):
            sql += " AND C.FiscalQuarter = ?"
            params.append(safe_str(filters['quarter'], 10))
        if filters.get('from_date'):
            fd = safe_date_iso(filters['from_date'])
            if fd:
                sql += " AND C.ChallanDt >= ?"
                params.append(fd)
        if filters.get('to_date'):
            td = safe_date_iso(filters['to_date'])
            if td:
                sql += " AND C.ChallanDt <= ?"
                params.append(td)
        sql += " ORDER BY C.Pk_Id DESC"
        return DB.fetch_all(sql, params)

    @staticmethod
    def save_challan(data):
        pk_id = safe_int(data.get('pk_id'), 0)
        bill_id = safe_str(data.get('bill_id'), 40)
        cno = safe_str(data.get('challan_no'), 40)
        bsr = safe_str(data.get('bsr_code'), 25)
        cdt = safe_date_iso(data.get('challan_dt')) or datetime.now().strftime('%Y-%m-%d')
        ack = safe_str(data.get('ack_no'), 40)
        fq = safe_str(data.get('fiscal_quarter'), 10)
        if not (bill_id and cno):
            return False, 'Bill ID and Challan Number are required.'
        if pk_id:
            DB.execute("""
                UPDATE SAL_BillChallan_Mst SET ChallanNo=?, BSRCode=?, ChallanDt=?, AcknowledgmentNo=?, FiscalQuarter=?
                WHERE Pk_Id=?
            """, [cno, bsr, cdt, ack, fq, pk_id])
            return True, 'Challan updated successfully.'
        DB.execute("""
            INSERT INTO SAL_BillChallan_Mst (Fk_BillId, ChallanNo, Dated, BSRCode, ChallanDt, AcknowledgmentNo, FiscalQuarter)
            VALUES (?, ?, GETDATE(), ?, ?, ?, ?)
        """, [bill_id, cno, bsr, cdt, ack, fq])
        return True, 'Challan saved successfully.'

    @staticmethod
    def delete_challan(pk_id):
        return DB.execute("DELETE FROM SAL_BillChallan_Mst WHERE Pk_Id = ?", [safe_int(pk_id, 0)])

    # ==========================================================================
    # PAY STOPPED SALARY (Live parity: SAL_StoppedSalary_Pay.aspx?Mwpid=1694)
    # ==========================================================================
    _STOPPED_SAL_SORT = {
        'manualempcode': "ISNULL(E.manualempcode, E.empcode), E.empname",
        'empname': "E.empname, ISNULL(E.manualempcode, E.empcode)",
        'fk_locid': "ISNULL(L.locname, ''), E.empname",
        'fk_deptid': "ISNULL(DP.description, ''), E.empname",
        'fk_desgid': "ISNULL(DS.designation, ''), E.empname",
        'fk_natureid': "ISNULL(N.nature, ''), E.empname",
        'fk_cityid': "ISNULL(C.cityname, ''), E.empname",
    }

    @staticmethod
    def get_pay_stopped_salary_lookups(ddo_id='', fund_id=''):
        did = safe_str(ddo_id, 25)
        fid = safe_str(fund_id, 25)
        return {
            'ddos': HrmsPayrollModel.get_ddos_by_controlling(''),
            'locations': HrmsPayrollModel.get_locations_by_office('', did) if did else [],
            'departments': HrmsPayrollModel.get_depts_by_ddo(did) if did else [],
            'designations': DB.fetch_all("SELECT pk_desgid AS id, designation AS name FROM SAL_Designation_Mst ORDER BY designation"),
            'natures': DB.fetch_all("SELECT pk_natureid AS id, nature AS name FROM SAL_Nature_Mst ORDER BY nature"),
            'cities': DB.fetch_all("SELECT pk_cityid AS id, cityname AS name FROM SAL_City_Mst ORDER BY cityname"),
            'fund_types': DB.fetch_all("SELECT pk_fundid AS id, fundtype AS name FROM fundtype_master ORDER BY OrderNo, fundtype"),
            'schemes': HrmsPayrollModel.get_scheme_codes(fid, ''),
            'months': DB.fetch_all("SELECT pk_MonthId AS id, UPPER(descriptiion) AS name FROM Month_Mst ORDER BY pk_MonthId"),
            'years': DB.fetch_all("SELECT pk_yearID AS id, description AS name FROM Year_Mst ORDER BY pk_yearID DESC"),
        }

    @staticmethod
    def _resolve_fin_id_for_month(month, year):
        m = safe_int(month, 0)
        y = safe_int(year, 0)
        if 1 <= m <= 12 and 1980 <= y <= 2100:
            dt = f"{y:04d}-{m:02d}-01"
            fid = DB.fetch_scalar(
                "SELECT TOP 1 pk_finid FROM SAL_Financial_Year WHERE date1 <= ? AND date2 >= ? ORDER BY date1 DESC",
                [dt, dt],
            )
            if fid:
                return fid
        return HrmsPayrollModel.get_active_fin_id()

    @staticmethod
    def get_pay_stopped_salary_buckets(filters):
        ddo_id = safe_str(filters.get('ddo_id'), 25)
        sal_month = safe_int(filters.get('sal_month'), 0)
        sal_year = safe_int(filters.get('sal_year'), 0)
        pay_month = safe_int(filters.get('pay_month'), 0)
        pay_year = safe_int(filters.get('pay_year'), 0)
        if not (ddo_id and 1 <= sal_month <= 12 and sal_year > 0 and 1 <= pay_month <= 12 and pay_year > 0):
            return [], []

        sort_key = safe_str(filters.get('sort_by'), 30)
        order_sql = HrmsPayrollModel._STOPPED_SAL_SORT.get(sort_key, HrmsPayrollModel._STOPPED_SAL_SORT['manualempcode'])

        base_select = """
            SELECT M.pk_salid,
                   ISNULL(NULLIF(LTRIM(RTRIM(E.manualempcode)), ''), E.empcode) AS manualempcode,
                   ISNULL(E.empcode, '') AS empcode,
                   ISNULL(E.empname, '') AS empname,
                   ISNULL(D.Description, '') AS ddo_name,
                   ISNULL(L.locname, '') AS loc_name,
                   ISNULL(DS.designation, '') AS designation,
                   ISNULL(F.fundtype, '') AS fund_type,
                   ISNULL(A.Headcode, '') AS budget_head,
                   ISNULL(M.locked, 0) AS locked,
                   ISNULL(M.fk_billid, '') AS fk_billid
            FROM SAL_Salary_Master M
            INNER JOIN SAL_Employee_Mst E ON M.fk_empid = E.pk_empid
            LEFT JOIN DDO_Mst D ON M.fk_ddoid = D.pk_ddoid
            LEFT JOIN Location_Mst L ON M.fk_locid = L.pk_locid
            LEFT JOIN Department_Mst DP ON M.fk_deptid = DP.pk_deptid
            LEFT JOIN SAL_Designation_Mst DS ON M.fk_desgid = DS.pk_desgid
            LEFT JOIN SAL_Nature_Mst N ON M.fk_natureid = N.pk_natureid
            LEFT JOIN SAL_City_Mst C ON M.fk_cityid = C.pk_cityid
            LEFT JOIN fundtype_master F ON M.fk_fundid = F.pk_fundid
            LEFT JOIN Acct_HeadCode A ON M.fk_anc = A.pk_anc
            WHERE M.stopsalary = 'Y'
              AND M.fk_ddoid = ?
              AND M.fk_monthId = ?
              AND M.fk_yearId = ?
        """
        common_where = ""
        common_params = [ddo_id, sal_month, sal_year]

        emp_code = safe_str(filters.get('emp_code'), 25)
        if emp_code:
            common_where += " AND E.empcode LIKE ?"
            common_params.append(f"%{emp_code}%")
        manual_code = safe_str(filters.get('manual_emp_code'), 50)
        if manual_code:
            common_where += " AND E.manualempcode LIKE ?"
            common_params.append(f"%{manual_code}%")
        emp_name = safe_str(filters.get('emp_name'), 120)
        if emp_name:
            common_where += " AND E.empname LIKE ?"
            common_params.append(f"%{emp_name}%")
        loc_id = safe_str(filters.get('loc_id'), 25)
        if loc_id:
            common_where += " AND M.fk_locid = ?"
            common_params.append(loc_id)
        dept_id = safe_str(filters.get('dept_id'), 25)
        if dept_id:
            common_where += " AND M.fk_deptid = ?"
            common_params.append(dept_id)
        desig_id = safe_str(filters.get('desig_id'), 25)
        if desig_id:
            common_where += " AND M.fk_desgid = ?"
            common_params.append(desig_id)
        nature_id = safe_str(filters.get('nature_id'), 25)
        if nature_id:
            common_where += " AND M.fk_natureid = ?"
            common_params.append(nature_id)
        city_id = safe_str(filters.get('city_id'), 25)
        if city_id:
            common_where += " AND M.fk_cityid = ?"
            common_params.append(city_id)
        fund_id = safe_str(filters.get('fund_id'), 25)
        if fund_id:
            common_where += " AND M.fk_fundid = ?"
            common_params.append(fund_id)
        scheme_id = safe_int(filters.get('scheme_id'), 0)
        if scheme_id > 0:
            common_where += " AND M.fk_anc = ?"
            common_params.append(scheme_id)

        not_paid_sql = (
            base_select + common_where +
            " AND (M.fk_pmonthId IS NULL OR M.fk_pmonthId = 0)"
            " AND (M.fk_pyearId IS NULL OR M.fk_pyearId = 0)"
            " AND ISNULL(M.locked, 0) = 0"
            " AND (M.fk_billid IS NULL OR LTRIM(RTRIM(M.fk_billid)) = '')"
            f" ORDER BY {order_sql}"
        )
        paid_sql = (
            base_select + common_where +
            " AND M.fk_pmonthId = ? AND M.fk_pyearId = ?"
            f" ORDER BY {order_sql}"
        )
        not_paid = DB.fetch_all(not_paid_sql, list(common_params))
        paid = DB.fetch_all(paid_sql, list(common_params) + [pay_month, pay_year])
        for r in paid:
            r['is_locked'] = bool(r.get('locked')) or bool(str(r.get('fk_billid') or '').strip())
        return not_paid, paid

    @staticmethod
    def process_pay_stopped_salary(sal_ids, pay_month, pay_year, user_id):
        pm = safe_int(pay_month, 0)
        py = safe_int(pay_year, 0)
        if not (1 <= pm <= 12 and 1980 <= py <= 2100):
            return False, 'Please select valid Pay Month and Pay Year.'
        clean_ids = [safe_str(x, 25) for x in (sal_ids or []) if safe_str(x, 25)]
        if not clean_ids:
            return False, 'Please select at least one employee from Salary Stopped And Not Paid list to process.'
        fin_id = HrmsPayrollModel._resolve_fin_id_for_month(pm, py)
        uid = safe_str(user_id, 15) or 'CO-1'
        did = date_id_15()
        processed_cnt = 0
        for sid in clean_ids:
            row = DB.fetch_one(
                "SELECT pk_salid, stopsalary, fk_pmonthId, ISNULL(locked,0) AS locked, ISNULL(fk_billid,'') AS fk_billid "
                "FROM SAL_Salary_Master WHERE pk_salid = ?",
                [sid],
            )
            if not row or row.get('stopsalary') != 'Y':
                continue
            if row.get('locked') or str(row.get('fk_billid') or '').strip():
                continue
            if safe_int(row.get('fk_pmonthId'), 0) > 0:
                continue
            DB.execute(
                """
                UPDATE SAL_Salary_Master
                SET fk_pmonthId = ?, fk_pyearId = ?, fk_finid = COALESCE(?, fk_finid),
                    fk_updUserID = ?, fk_updDateID = ?
                WHERE pk_salid = ? AND stopsalary = 'Y'
                  AND ISNULL(locked, 0) = 0
                  AND (fk_billid IS NULL OR LTRIM(RTRIM(fk_billid)) = '')
                """,
                [pm, py, fin_id, uid, did, sid],
            )
            processed_cnt += 1
        if processed_cnt == 0:
            return False, 'No eligible unpaid stopped salary records found to process.'
        return True, f'Stopped salary processed successfully for {processed_cnt} employee(s).'

    @staticmethod
    def unprocess_pay_stopped_salary(sal_ids, user_id):
        clean_ids = [safe_str(x, 25) for x in (sal_ids or []) if safe_str(x, 25)]
        if not clean_ids:
            return False, 'Please select at least one employee from Stopped Salary Paid list to unprocess.'
        uid = safe_str(user_id, 15) or 'CO-1'
        did = date_id_15()
        unprocessed_cnt = 0
        locked_cnt = 0
        for sid in clean_ids:
            row = DB.fetch_one(
                "SELECT pk_salid, stopsalary, fk_pmonthId, ISNULL(locked,0) AS locked, ISNULL(fk_billid,'') AS fk_billid "
                "FROM SAL_Salary_Master WHERE pk_salid = ?",
                [sid],
            )
            if not row or row.get('stopsalary') != 'Y':
                continue
            if row.get('locked') or str(row.get('fk_billid') or '').strip():
                locked_cnt += 1
                continue
            DB.execute(
                """
                UPDATE SAL_Salary_Master
                SET fk_pmonthId = NULL, fk_pyearId = NULL,
                    fk_updUserID = ?, fk_updDateID = ?
                WHERE pk_salid = ? AND stopsalary = 'Y'
                  AND ISNULL(locked, 0) = 0
                  AND (fk_billid IS NULL OR LTRIM(RTRIM(fk_billid)) = '')
                """,
                [uid, did, sid],
            )
            unprocessed_cnt += 1
        if unprocessed_cnt == 0 and locked_cnt > 0:
            return False, f'Cannot unprocess: {locked_cnt} selected record(s) are already locked/billed.'
        if unprocessed_cnt == 0:
            return False, 'No eligible paid stopped salary records found to unprocess.'
        msg = f'Stopped salary unprocessed successfully for {unprocessed_cnt} employee(s).'
        if locked_cnt:
            msg += f' ({locked_cnt} locked/billed record(s) skipped.)'
        return True, msg

    # ==========================================================================
    # ARREAR PROCESS & OLD ARREAR PROCESS (Live: SAL_ArrearProcess.aspx?Mwpid=1372)
    # ==========================================================================
    @staticmethod
    def get_arrear_process_lookups(controlling_id='', ddo_id='', fund_id='', scheme_group_id=''):
        cid = safe_str(controlling_id, 25)
        did = safe_str(ddo_id, 25)
        fid = safe_str(fund_id, 25)
        gid = safe_str(scheme_group_id, 25)
        return {
            'controlling_offices': DB.fetch_all("SELECT pk_Controllid AS id, description AS name FROM Sal_ControllingOffice_Mst ORDER BY description"),
            'ddos': HrmsPayrollModel.get_ddos_by_controlling(cid) if cid else [],
            'departments': HrmsPayrollModel.get_depts_by_ddo(did) if did else [],
            'natures': DB.fetch_all("SELECT pk_natureid AS id, nature AS name FROM SAL_Nature_Mst ORDER BY nature"),
            'designations': DB.fetch_all("SELECT pk_desgid AS id, designation AS name FROM SAL_Designation_Mst ORDER BY designation"),
            'fund_types': DB.fetch_all("SELECT pk_fundid AS id, fundtype AS name FROM fundtype_master ORDER BY OrderNo, fundtype"),
            'scheme_groups': HrmsPayrollModel.get_scheme_groups_by_fund(fid) if fid else [],
            'scheme_codes': HrmsPayrollModel.get_scheme_codes(fid, gid) if (fid and gid) else [],
            'months': DB.fetch_all("SELECT pk_MonthId AS id, UPPER(descriptiion) AS name FROM Month_Mst ORDER BY pk_MonthId"),
            'years': DB.fetch_all("SELECT pk_yearID AS id, description AS name FROM Year_Mst ORDER BY pk_yearID DESC"),
            'salary_types': DB.fetch_all("SELECT pk_saltypeid AS id, saltype AS name FROM SAL_SalaryType_Mst WHERE ISNULL(active, 1) = 1 ORDER BY orderby, pk_saltypeid"),
            'arrear_reasons': DB.fetch_all("SELECT Pk_Rid AS id, Remarks AS name FROM Sal_Arrear_Remarks_Mst ORDER BY Pk_Rid ASC"),
        }

    @staticmethod
    def get_arrear_process_buckets(filters, is_old=False):
        cid = safe_str(filters.get('controlling_id'), 25)
        fid = safe_str(filters.get('fund_id'), 25)
        scheme_id = safe_int(filters.get('scheme_code_id'), 0)
        pay_month = safe_int(filters.get('pay_month'), 0)
        pay_year = safe_int(filters.get('pay_year'), 0)
        sal_type = safe_int(filters.get('salary_type'), 0)
        arrear_type = safe_str(filters.get('arrear_type'), 5) or 'D'
        arrear_reason = safe_int(filters.get('arrear_reason'), 0)
        ddo_id = safe_str(filters.get('ddo_id'), 25)
        if is_old:
            if not (cid and ddo_id and fid and scheme_id > 0 and 1 <= pay_month <= 12 and pay_year > 0):
                return [], [], []
        else:
            if not (cid and fid and scheme_id > 0 and 1 <= pay_month <= 12 and pay_year > 0 and arrear_reason > 0):
                return [], [], []

        def _query_emps(effective_emp_type):
            emp_sql = """
                SELECT E.pk_empid,
                       ISNULL(NULLIF(LTRIM(RTRIM(E.manualempcode)), ''), E.empcode) AS empcode,
                       ISNULL(E.empname, '') AS empname,
                       ISNULL(DDO.Description, '') AS ddo_name,
                       ISNULL(DP.description, '') AS dept_name,
                       ISNULL(DS.designation, '') AS desig_name,
                       ISNULL(F.fundtype, '') AS fund_type,
                       ISNULL(A.Headcode, '') AS scheme_code,
                       ISNULL(ST.saltype, '') AS salary_type,
                       UPPER(LTRIM(RTRIM(ISNULL(E.employeeleftstatus, 'N')))) AS employeeleftstatus
                FROM SAL_Employee_Mst E
                LEFT JOIN DDO_Mst DDO ON E.fk_ddoid = DDO.pk_ddoid
                LEFT JOIN Department_Mst DP ON E.fk_deptid = DP.pk_deptid
                LEFT JOIN SAL_Designation_Mst DS ON E.fk_desgid = DS.pk_desgid
                LEFT JOIN fundtype_master F ON E.fk_fundid = F.pk_fundid
                LEFT JOIN Acct_HeadCode A ON E.fk_anc = A.pk_anc
                LEFT JOIN SAL_SalaryType_Mst ST ON E.fk_saltypeid = ST.pk_saltypeid
                WHERE COALESCE(NULLIF(LTRIM(RTRIM(E.fk_controllingid)), ''), DDO.fk_Controllid) = ?
            """
            params = [cid]
            if scheme_id > 0:
                # Match primary scheme OR secondary two-scheme mapping cleanly
                emp_sql += " AND ((E.fk_fundid = ? AND E.fk_anc = ?) OR (E.fk_cfundid = ? AND E.fk_anc_child = ?))"
                params.extend([fid, scheme_id, fid, scheme_id])
            else:
                emp_sql += " AND (E.fk_fundid = ? OR E.fk_cfundid = ?)"
                params.extend([fid, fid])

            if not is_old and sal_type > 0:
                emp_sql += " AND E.fk_saltypeid = ?"
                params.append(sal_type)

            if ddo_id:
                emp_sql += " AND E.fk_ddoid = ?"
                params.append(ddo_id)
            dept_id = safe_str(filters.get('dept_id'), 25)
            if dept_id:
                emp_sql += " AND E.fk_deptid = ?"
                params.append(dept_id)
            desig_id = safe_str(filters.get('desig_id'), 25)
            if desig_id:
                emp_sql += " AND E.fk_desgid = ?"
                params.append(desig_id)
            nature_id = safe_str(filters.get('nature_id'), 25)
            if nature_id:
                emp_sql += " AND E.fk_natureid = ?"
                params.append(nature_id)
            if effective_emp_type == 'N':
                emp_sql += " AND ISNULL(E.employeeleftstatus, 'N') = 'N'"
            elif effective_emp_type == 'Y':
                emp_sql += " AND ISNULL(E.employeeleftstatus, 'N') = 'Y'"
            emp_code = safe_str(filters.get('emp_code'), 50)
            if emp_code:
                emp_sql += " AND (E.empcode LIKE ? OR E.manualempcode LIKE ?)"
                params.extend([f"%{emp_code}%", f"%{emp_code}%"])
            emp_name = safe_str(filters.get('emp_name'), 120)
            if emp_name:
                emp_sql += " AND E.empname LIKE ?"
                params.append(f"%{emp_name}%")

            emp_sql += " ORDER BY ISNULL(E.manualempcode, E.empcode), E.empname"
            return DB.fetch_all(emp_sql, params)

        emp_type = safe_str(filters.get('emp_type'), 5) or 'N'
        emps = _query_emps(emp_type)
        # Smart fallback: when user searches a specific Employee Code/Name with default 'Not left' ('N')
        # and the employee is actually Left/Retired ('Y'), auto-include them instead of silently showing 0 rows!
        if not emps and emp_type == 'N' and (safe_str(filters.get('emp_code'), 50) or safe_str(filters.get('emp_name'), 120)):
            fallback_emps = _query_emps('Y')
            if fallback_emps:
                emps = fallback_emps
                filters['emp_type'] = 'Y'
                filters['_auto_switched_left'] = '1'
        if not emps:
            return [], [], []

        old_cond = "arrear = 'Old'" if is_old else "(arrear IS NULL OR LTRIM(RTRIM(arrear)) = '')"
        ex_sql = f"""
            SELECT pk_arrearid, fk_empid, ISNULL(locked, 0) AS locked, ISNULL(fk_billid, '') AS fk_billid
            FROM SAL_Employee_Arrear_Mst
            WHERE fk_monthId = ? AND fk_yearId = ? AND arreartype = ?
              AND {old_cond}
        """
        ex_params = [pay_month, pay_year, arrear_type]
        if arrear_reason > 0:
            ex_sql += " AND arreareason = ?"
            ex_params.append(arrear_reason)
        existing = DB.fetch_all(ex_sql, ex_params)
        by_emp = {}
        for ex in existing:
            by_emp[ex['fk_empid']] = ex

        not_processed, processed, locked = [], [], []
        for e in emps:
            rec = by_emp.get(e['pk_empid'])
            if not rec:
                not_processed.append(e)
            else:
                row = dict(e)
                row['pk_arrearid'] = rec['pk_arrearid']
                is_locked = bool(rec.get('locked')) or bool(str(rec.get('fk_billid') or '').strip())
                if is_locked:
                    locked.append(row)
                else:
                    processed.append(row)
        return not_processed, processed, locked

    @staticmethod
    def _iter_month_spans(from_dt, to_dt):
        import calendar
        spans = []
        y, m = from_dt.year, from_dt.month
        while (y, m) <= (to_dt.year, to_dt.month):
            last_day = calendar.monthrange(y, m)[1]
            m_start = datetime(y, m, 1).date()
            m_end = datetime(y, m, last_day).date()
            s = max(from_dt, m_start)
            e = min(to_dt, m_end)
            spans.append((y, m, (e - s).days + 1, last_day))
            if m == 12:
                y += 1
                m = 1
            else:
                m += 1
        return spans

    @staticmethod
    def _get_emp_pf_type(emp_id):
        """Return (pf_type, is_nps) from gpf_employee_details. Live DB uses 'P' for NPS, 'G' for GPF, 'C' for CPF."""
        pf_type = safe_str(
            DB.fetch_scalar(
                """
                SELECT TOP 1 PFType
                FROM gpf_employee_details
                WHERE fk_empid = ?
                ORDER BY CASE WHEN LTRIM(RTRIM(ISNULL(PFType, ''))) <> '' THEN 0 ELSE 1 END, PK_Id DESC
                """,
                [emp_id],
            ) or '',
            5,
        ).upper()
        return pf_type, (pf_type in ('P', 'N'))

    @staticmethod
    def _load_da_rates():
        """Load all DA revision rows from SAL_DARate_Mst (do NOT filter isPension=0 — 2025/2026 salary+pension DA rows have isPension=1)."""
        rows = DB.fetch_all(
            """
            SELECT pk_rateid, fromdate, todate,
                   CAST(ISNULL(paidrate, 0) AS FLOAT) AS paidrate,
                   CAST(ISNULL(actualrate, 0) AS FLOAT) AS actualrate
            FROM SAL_DARate_Mst
            WHERE ISNULL(actualrate, 0) > 0 AND fromdate IS NOT NULL AND todate IS NOT NULL
            ORDER BY fromdate DESC, actualrate DESC, pk_rateid DESC
            """
        )
        out = []
        for r in rows:
            fd = r['fromdate'].date() if hasattr(r['fromdate'], 'date') else r['fromdate']
            td = r['todate'].date() if hasattr(r['todate'], 'date') else r['todate']
            out.append({
                'pk_rateid': r['pk_rateid'],
                'fromdate': fd,
                'todate': td,
                'paidrate': float(r['paidrate'] or 0),
                'actualrate': float(r['actualrate'] or 0),
            })
        return out

    @staticmethod
    def _resolve_da_rate_for_month(da_rates, yy, mm, paid_da_pct=None):
        """Return (actual_rate, paid_rate, rate_id) applicable to (yy, mm) from SAL_DARate_Mst."""
        m_start = date(yy, mm, 1)
        m_end = date(yy, mm, calendar.monthrange(yy, mm)[1])
        overlapping = [r for r in da_rates if r['fromdate'] <= m_end and r['todate'] >= m_start]
        if not overlapping:
            return 0.0, 0.0, None
        if paid_da_pct is not None and paid_da_pct > 0:
            matched_paid = [r for r in overlapping if abs(r['paidrate'] - paid_da_pct) <= 1.5]
            if matched_paid:
                best = max(matched_paid, key=lambda r: (r['actualrate'], r['fromdate'], r['pk_rateid']))
                return best['actualrate'], best['paidrate'], str(best['pk_rateid'])
        best = max(overlapping, key=lambda r: (r['actualrate'], r['fromdate'], r['pk_rateid']))
        return best['actualrate'], best['paidrate'], str(best['pk_rateid'])

    @staticmethod
    def _get_emp_current_hra_fma(emp_id):
        """Return (cur_hra, cur_fma) from SAL_EmployeeHead_Details for heads 4 (HRA) and 77 (FMA)."""
        rows = DB.fetch_all(
            "SELECT fk_headid, CAST(ISNULL(amount, 0) AS FLOAT) AS amt FROM SAL_EmployeeHead_Details WHERE fk_empid = ? AND fk_headid IN (4, 77)",
            [emp_id],
        )
        cur_hra, cur_fma = 0.0, 0.0
        for r in rows:
            hid = int(r['fk_headid'])
            if hid == 4:
                cur_hra = round(float(r['amt'] or 0), 2)
            elif hid == 77:
                cur_fma = round(float(r['amt'] or 0), 2)
        return cur_hra, cur_fma

    @staticmethod
    def _fetch_emp_drawn_salary_map(emp_id, min_ym, max_ym):
        """Return {(year, month): {m_basic, basic, da, hra, fma, gpf, cpf, nps, nps_univ}} from SAL_Salary_Master + SAL_SalaryHead_Details."""
        sal_rows = DB.fetch_all(
            """
            SELECT M.fk_yearId, M.fk_monthId,
                   SUM(CAST(ISNULL(M.basic, 0) AS FLOAT)) AS m_basic,
                   SUM(CAST(ISNULL(H.h1, 0) AS FLOAT)) AS basic_drawn,
                   SUM(CAST(ISNULL(H.h3, 0) AS FLOAT)) AS da_drawn,
                   SUM(CAST(ISNULL(H.h4, 0) AS FLOAT)) AS hra_drawn,
                   SUM(CAST(ISNULL(H.h77, 0) AS FLOAT)) AS fma_drawn,
                   SUM(CAST(ISNULL(H.h89, 0) AS FLOAT)) AS gpf_drawn,
                   SUM(CAST(ISNULL(H.h93, 0) AS FLOAT)) AS cpf_drawn,
                   SUM(CAST(ISNULL(H.h107, 0) AS FLOAT)) AS nps_drawn,
                   SUM(CAST(ISNULL(H.h106, 0) AS FLOAT)) AS nps_univ_drawn
            FROM SAL_Salary_Master M
            OUTER APPLY (
                SELECT
                    SUM(CASE WHEN D.fk_headid = 1 THEN CAST(ISNULL(D.paid_amount, 0) AS FLOAT) ELSE 0 END) AS h1,
                    SUM(CASE WHEN D.fk_headid = 3 THEN CAST(ISNULL(D.paid_amount, 0) AS FLOAT) ELSE 0 END) AS h3,
                    SUM(CASE WHEN D.fk_headid = 4 THEN CAST(ISNULL(D.paid_amount, 0) AS FLOAT) ELSE 0 END) AS h4,
                    SUM(CASE WHEN D.fk_headid = 77 THEN CAST(ISNULL(D.paid_amount, 0) AS FLOAT) ELSE 0 END) AS h77,
                    SUM(CASE WHEN D.fk_headid = 89 THEN CAST(ISNULL(D.paid_amount, 0) AS FLOAT) ELSE 0 END) AS h89,
                    SUM(CASE WHEN D.fk_headid = 93 THEN CAST(ISNULL(D.paid_amount, 0) AS FLOAT) ELSE 0 END) AS h93,
                    SUM(CASE WHEN D.fk_headid = 107 THEN CAST(ISNULL(D.paid_amount, 0) AS FLOAT) ELSE 0 END) AS h107,
                    SUM(CASE WHEN D.fk_headid = 106 THEN CAST(ISNULL(D.paid_amount, 0) AS FLOAT) ELSE 0 END) AS h106
                FROM SAL_SalaryHead_Details D
                WHERE D.fk_salid = M.pk_salid
                  AND D.fk_headid IN (1, 3, 4, 77, 89, 93, 107, 106)
            ) H
            WHERE M.fk_empid = ?
              AND (M.fk_yearId * 100 + M.fk_monthId) BETWEEN ? AND ?
            GROUP BY M.fk_yearId, M.fk_monthId
            """,
            [emp_id, int(min_ym), int(max_ym)],
        )
        sal_map = {}
        for sr in sal_rows:
            m_basic = round(float(sr.get('m_basic') or 0), 2)
            b_drw = float(sr.get('basic_drawn') or 0)
            if b_drw == 0.0:
                b_drw = m_basic
            sal_map[(int(sr['fk_yearId']), int(sr['fk_monthId']))] = {
                'm_basic': m_basic,
                'basic': round(b_drw, 2),
                'da': round(float(sr.get('da_drawn') or 0), 2),
                'hra': round(float(sr.get('hra_drawn') or 0), 2),
                'fma': round(float(sr.get('fma_drawn') or 0), 2),
                'gpf': round(float(sr.get('gpf_drawn') or 0), 2),
                'cpf': round(float(sr.get('cpf_drawn') or 0), 2),
                'nps': round(float(sr.get('nps_drawn') or 0), 2),
                'nps_univ': round(float(sr.get('nps_univ_drawn') or 0), 2),
            }
        return sal_map

    @staticmethod
    def process_arrear_employees(emp_ids, filters, user_id, is_old=False):
        clean_ids = [safe_str(x, 25) for x in (emp_ids or []) if safe_str(x, 25)]
        if not clean_ids:
            return False, 'Please select at least one employee from Arrear Not Processed list to process.'

        pay_month = safe_int(filters.get('pay_month'), 0)
        pay_year = safe_int(filters.get('pay_year'), 0)
        arrear_type = safe_str(filters.get('arrear_type'), 5) or 'D'
        if arrear_type not in ('D', 'I'):
            arrear_type = 'D'
        arrear_reason = safe_int(filters.get('arrear_reason'), 0)
        raw_tds = filters.get('tds_pct')
        tds_pct = 10 if (raw_tds is None or str(raw_tds).strip() == '') else safe_int(raw_tds, 10)
        if tds_pct not in (0, 5, 10, 15, 20, 25):
            tds_pct = 10
        from_iso = safe_date_iso(filters.get('from_date'))
        to_iso = safe_date_iso(filters.get('to_date'))
        if not (1 <= pay_month <= 12 and pay_year > 0 and from_iso and to_iso and (is_old or arrear_reason > 0)):
            return False, 'Pay Month, Pay Year, From Date, To Date' + ('' if is_old else ', and Arrear Reason') + ' are required.'

        from_dt = datetime.strptime(from_iso, '%Y-%m-%d').date()
        to_dt = datetime.strptime(to_iso, '%Y-%m-%d').date()
        if from_dt > to_dt:
            return False, 'From Date cannot be later than To Date.'

        spans = HrmsPayrollModel._iter_month_spans(from_dt, to_dt)
        total_days = 0 if is_old else sum(sp[2] for sp in spans)
        fin_id = HrmsPayrollModel._resolve_fin_id_for_month(pay_month, pay_year)
        uid = safe_str(user_id, 15) or 'CO-1'
        did = date_id_15()
        remarks_txt = safe_str(filters.get('remarks'), 255) or ('' if is_old else str(arrear_reason))

        # Load all DA revision rows from SAL_DARate_Mst so each month gets its exact revised DA rate
        da_rates = HrmsPayrollModel._load_da_rates()
        _, _, rate_id = HrmsPayrollModel._resolve_da_rate_for_month(da_rates, to_dt.year, to_dt.month)

        old_cond = "arrear = 'Old'" if is_old else "(arrear IS NULL OR LTRIM(RTRIM(arrear)) = '')"
        processed_cnt = 0

        for eid in clean_ids:
            dup = DB.fetch_scalar(
                f"""
                SELECT COUNT(*) FROM SAL_Employee_Arrear_Mst
                WHERE fk_empid = ? AND fk_monthId = ? AND fk_yearId = ?
                  AND arreartype = ?
                  AND (arreareason = ? OR (? = 0 AND arreareason IS NULL))
                  AND {old_cond}
                """,
                [eid, pay_month, pay_year, arrear_type, arrear_reason, arrear_reason],
            )
            if dup:
                continue

            emp = DB.fetch_one(
                """
                SELECT pk_empid, fk_controllingid, fk_ddoid, fk_locid, fk_cityid, fk_deptid,
                       fk_sectionid, fk_disid, fk_desgid, fk_pdesgid, fk_natureid, fk_gradeid,
                       fk_fundid, fk_anc, fk_bankid, bankaccountno, paymode,
                       ISNULL(curbasic, 0) AS curbasic, ISNULL(gradepay, 0) AS gradepay
                FROM SAL_Employee_Mst WHERE pk_empid = ?
                """,
                [eid],
            )
            if not emp:
                continue

            pf_type, is_nps = HrmsPayrollModel._get_emp_pf_type(eid)
            cur_hra_full, cur_fma_full = HrmsPayrollModel._get_emp_current_hra_fma(eid)

            arrear_id = next_prefixed_id('SAL_Employee_Arrear_Mst', 'pk_arrearid', 'VC-')

            # Fetch historical drawn salary rows (Basic, DA, HRA, FMA, GPF, CPF, NPS) covering [from_dt, to_dt]
            # for BOTH Regular Arrear and Old Arrear so "Already Paid" is auto-filled (and editable).
            sal_map = HrmsPayrollModel._fetch_emp_drawn_salary_map(
                eid, from_dt.year * 100 + from_dt.month, to_dt.year * 100 + to_dt.month
            )

            tot_gross = 0.0
            tot_nps_gross = 0.0
            tot_ded = 0.0
            tot_it = 0.0
            tot_nps_emp = 0.0
            tot_nps_univ = 0.0
            tot_basic_diff = 0.0
            tot_da_diff = 0.0
            tot_hra_diff = 0.0
            tot_fma_diff = 0.0
            detail_inserts = []
            emp_cur_basic_full = float(emp.get('curbasic') or 0)

            for (yy, mm, span_days, month_days) in spans:
                sr = sal_map.get((yy, mm))
                ratio = float(span_days) / float(month_days) if month_days else 1.0
                if sr:
                    already_prorated = (sr['m_basic'] > 0 and sr['basic'] < sr['m_basic'] - 1.0)
                    scale = ratio if (span_days < month_days and not already_prorated) else 1.0
                    basic_drawn = round(sr['basic'] * scale) if scale < 1.0 else sr['basic']
                    da_drawn = round(sr['da'] * scale) if scale < 1.0 else sr['da']
                    hra_drawn = round(sr['hra'] * scale) if scale < 1.0 else sr['hra']
                    fma_drawn = round(sr['fma'] * scale) if scale < 1.0 else sr['fma']
                    gpf_drawn = round(sr['gpf'] * scale) if scale < 1.0 else sr['gpf']
                    cpf_drawn = round(sr['cpf'] * scale) if scale < 1.0 else sr['cpf']
                    nps_drawn = round(sr['nps'] * scale) if scale < 1.0 else sr['nps']

                    paid_da_pct = (da_drawn * 100.0 / basic_drawn) if basic_drawn > 0 else None
                    m_da_actual, m_da_paid, _ = HrmsPayrollModel._resolve_da_rate_for_month(da_rates, yy, mm, paid_da_pct)

                    if arrear_type == 'I' and not already_prorated and emp_cur_basic_full > 0:
                        emp_basic_scaled = round(emp_cur_basic_full * scale) if scale < 1.0 else round(emp_cur_basic_full, 2)
                        basic_due = emp_basic_scaled if emp_basic_scaled > basic_drawn else basic_drawn
                    else:
                        basic_due = basic_drawn
                    basic_diff = round(basic_due - basic_drawn, 2)

                    if m_da_actual > 0 and basic_due > 0:
                        calc_da_due = round(basic_due * m_da_actual / 100.0)
                        if calc_da_due > da_drawn:
                            da_due = calc_da_due
                            da_diff = round(da_due - da_drawn, 2)
                        else:
                            da_due = da_drawn
                            da_diff = 0.0
                    else:
                        da_due = da_drawn
                        da_diff = 0.0

                    # HRA (Head 4): live CCS HAU fixed rate (8% Z / 16% Y of Basic) — changes only when Basic changes (Diff=0 on DA-only arrear)
                    drawn_hra_pct = round(hra_drawn * 100.0 / basic_drawn, 2) if (hra_drawn > 0 and basic_drawn > 0) else 0.0
                    if basic_diff > 0 and drawn_hra_pct > 0:
                        calc_hra_due = round(basic_due * drawn_hra_pct / 100.0)
                        hra_due = calc_hra_due if calc_hra_due > hra_drawn else hra_drawn
                    else:
                        hra_due = hra_drawn
                    hra_diff = round(hra_due - hra_drawn, 2)

                    # FMA (Head 77): fixed medical allowance
                    if arrear_type == 'I' and not already_prorated and cur_fma_full > 0:
                        emp_fma_scaled = round(cur_fma_full * scale) if scale < 1.0 else round(cur_fma_full, 2)
                        fma_due = emp_fma_scaled if emp_fma_scaled > fma_drawn else fma_drawn
                    else:
                        fma_due = fma_drawn
                    fma_diff = round(fma_due - fma_drawn, 2)

                    gpf_due = gpf_drawn
                    cpf_due = cpf_drawn
                    m_gross = round(basic_diff + da_diff + hra_diff + fma_diff, 2)
                    # NPS 10% (Head 107) and 14% (Head 106) are calculated strictly on Basic Diff + DA Diff (NOT HRA/FMA)
                    m_nps_base = round(basic_diff + da_diff, 2)
                    m_nps_emp = round(m_nps_base * 0.10) if (is_nps and m_nps_base != 0) else 0.0
                    m_nps_univ = round(m_nps_base * 0.14) if (is_nps and m_nps_base != 0) else 0.0
                    nps_due = round(nps_drawn + m_nps_emp, 2)
                    m_it = round(m_gross * tds_pct / 100.0) if (tds_pct > 0 and m_gross > 0) else 0.0
                    m_ded = round(m_nps_emp + m_it, 2)
                    m_net = round(m_gross - m_ded, 2)
                else:
                    # No salary paid yet for this month in SAL_Salary_Master -> keep Already Paid & Due at 0.00 (editable)
                    m_da_actual, m_da_paid, _ = HrmsPayrollModel._resolve_da_rate_for_month(da_rates, yy, mm)
                    basic_drawn = basic_due = basic_diff = 0.0
                    da_drawn = da_due = da_diff = 0.0
                    hra_drawn = hra_due = hra_diff = 0.0
                    fma_drawn = fma_due = fma_diff = 0.0
                    gpf_drawn = gpf_due = 0.0
                    cpf_drawn = cpf_due = 0.0
                    nps_drawn = nps_due = 0.0
                    m_gross = m_nps_base = m_nps_emp = m_nps_univ = m_it = m_ded = m_net = 0.0

                tot_gross += m_gross
                tot_nps_gross += (m_nps_base if is_nps else 0.0)
                tot_ded += m_ded
                tot_it += m_it
                tot_nps_emp += m_nps_emp
                tot_nps_univ += m_nps_univ
                tot_basic_diff += basic_diff
                tot_da_diff += da_diff
                tot_hra_diff += hra_diff
                tot_fma_diff += fma_diff
                detail_inserts.append({
                    'yy': yy, 'mm': mm, 'days': span_days,
                    'da_actual': m_da_actual, 'da_paid': m_da_paid,
                    'basic_drawn': basic_drawn, 'basic_due': basic_due, 'basic_diff': basic_diff,
                    'da_drawn': da_drawn, 'da_due': da_due, 'da_diff': da_diff,
                    'hra_drawn': hra_drawn, 'hra_due': hra_due, 'hra_diff': hra_diff,
                    'fma_drawn': fma_drawn, 'fma_due': fma_due, 'fma_diff': fma_diff,
                    'gpf_drawn': gpf_drawn, 'gpf_due': gpf_due,
                    'cpf_drawn': cpf_drawn, 'cpf_due': cpf_due,
                    'nps_drawn': nps_drawn, 'nps_due': nps_due,
                    'nps_base': m_nps_base, 'nps_emp': m_nps_emp, 'nps_univ': m_nps_univ, 'it': m_it,
                    'gross': m_gross, 'ded': m_ded, 'net': m_net,
                })

            tot_net = tot_gross - tot_ded
            pay_date_iso = f"{pay_year:04d}-{pay_month:02d}-01"

            DB.execute(
                """
                INSERT INTO SAL_Employee_Arrear_Mst (
                    pk_arrearid, dated, fk_billid, fk_monthId, fk_yearId, fk_finid, fk_empid,
                    fk_Controllid, fk_ddoid, fk_locid, fk_cityid, fk_deptid, fk_sectionid, fk_disid,
                    fk_desgid, fk_pdesgid, fk_natureid, fk_gradeid, fk_fundid, fk_anc,
                    fk_bankid, bankacno, paymode, arreartype, fromdate, todate, days,
                    NPSGross, BasicNPS, GPNPS, DANPS, TotNPS,
                    IT, CsurCharge, OtherSCharge, ECessChage, ProfTax,
                    RateGross, GrossTotal, TotalDeductions, NetPay,
                    SalTran, AuditTran, BudTran, locked, remarks, processtype, salryprocesstype,
                    transfertopf, fk_insUserID, fk_updUserID, fk_insDateID, fk_updDateID,
                    PL, PLAmtDiff, NetPayWithPL, fk_rateid, arrear, arreareason
                ) VALUES (
                    ?, ?, NULL, ?, ?, ?, ?,
                    ?, ?, ?, ?, ?, ?, ?,
                    ?, ?, ?, ?, ?, ?,
                    ?, ?, ?, ?, ?, ?, ?,
                    ?, 0, 0, ?, ?,
                    ?, 0, 0, 0, 0,
                    ?, ?, ?, ?,
                    'P', 'P', 'P', 0, ?, '', '',
                    0, ?, ?, ?, ?,
                    0, 0, ?, ?, ?, ?
                )
                """,
                [
                    arrear_id, pay_date_iso, pay_month, pay_year, fin_id, eid,
                    emp.get('fk_controllingid'), emp.get('fk_ddoid'), emp.get('fk_locid'), emp.get('fk_cityid'),
                    emp.get('fk_deptid'), emp.get('fk_sectionid'), emp.get('fk_disid'),
                    emp.get('fk_desgid'), emp.get('fk_pdesgid'), emp.get('fk_natureid'), emp.get('fk_gradeid'),
                    emp.get('fk_fundid'), emp.get('fk_anc'),
                    emp.get('fk_bankid'), emp.get('bankaccountno'), emp.get('paymode') or 'B',
                    arrear_type, from_iso, to_iso, total_days,
                    tot_nps_gross if is_nps else 0, tot_nps_emp, tot_nps_emp,
                    tot_it,
                    tot_gross, tot_gross, tot_ded, tot_net,
                    remarks_txt, uid, uid, did, did,
                    tot_net, rate_id, ('Old' if is_old else None), (arrear_reason if arrear_reason > 0 else None),
                ],
            )

            # Insert monthly SAL_Employee_Arrear_Details & SAL_Employee_ArrearHead_Details
            for drow in detail_inserts:
                det_id = next_prefixed_id('SAL_Employee_Arrear_Details', 'pk_detailid', 'VC-')
                DB.execute(
                    """
                    INSERT INTO SAL_Employee_Arrear_Details (
                        pk_detailid, fk_arrearid, dated, fk_monthId, fk_yearId, fk_pmonthId, fk_pyearId,
                        fk_finid, fk_empid, days, NPSGross, BasicNPS, GPNPS, DANPS,
                        darate, dapaidrate, marate, mapaidrate, TotNPS,
                        IT, CsurCharge, OtherSCharge, ECessChage, ProfTax,
                        RateGross, GrossTotal, TotalDeductions, NetPay,
                        PL, PLAmtAlreadyDrawn, PLAmtTobeDrawn, PLAmtDiff, NetPayWithPL,
                        BasicDrawn, BasicToBeDrawn, DADrawn, DAToBeDrawn
                    ) VALUES (
                        ?, ?, ?, ?, ?, ?, ?,
                        ?, ?, ?, ?, 0, 0, ?,
                        ?, ?, 0, 0, ?,
                        ?, 0, 0, 0, 0,
                        ?, ?, ?, ?,
                        0, 0, 0, 0, ?,
                        ?, ?, ?, ?
                    )
                    """,
                    [
                        det_id, arrear_id, pay_date_iso, drow['mm'], drow['yy'], pay_month, pay_year,
                        fin_id, eid, drow['days'], drow['nps_base'] if is_nps else 0, drow['nps_emp'],
                        drow['da_actual'], drow['da_paid'], drow['nps_emp'],
                        drow['it'],
                        drow['gross'], drow['gross'], drow['ded'], drow['net'],
                        drow['net'],
                        drow['basic_drawn'], drow['basic_due'], drow['da_drawn'], drow['da_due'],
                    ],
                )
                if is_old:
                    head_det_rows = [
                        (1, drow['basic_diff'], drow['basic_diff'], drow['basic_due'], drow['basic_drawn']),
                        (3, drow['da_diff'], drow['da_diff'], drow['da_due'], drow['da_drawn']),
                        (4, drow['hra_diff'], drow['hra_diff'], drow['hra_due'], drow['hra_drawn']),
                        (77, drow['fma_diff'], drow['fma_diff'], drow['fma_due'], drow['fma_drawn']),
                        (117, 0.0, 0.0, 0.0, 0.0),
                        (89, 0.0, 0.0, drow['gpf_due'], drow['gpf_drawn']),
                        (149, 0.0, 0.0, 0.0, 0.0),
                        (93, 0.0, 0.0, drow['cpf_due'], drow['cpf_drawn']),
                        (114, 0.0, 0.0, 0.0, 0.0),
                        (107, drow['nps_emp'], drow['nps_emp'], drow['nps_due'], drow['nps_drawn']),
                        (106, drow['nps_univ'], drow['nps_univ'], 0.0, 0.0),
                        (116, 0.0, 0.0, 0.0, 0.0),
                    ]
                else:
                    head_det_rows = [
                        (1, drow['basic_diff'], drow['basic_diff'], drow['basic_due'], drow['basic_drawn']),
                        (3, drow['da_diff'], drow['da_diff'], drow['da_due'], drow['da_drawn']),
                    ]
                    if drow['hra_drawn'] > 0 or drow['hra_due'] > 0 or drow['hra_diff'] != 0:
                        head_det_rows.append((4, drow['hra_diff'], drow['hra_diff'], drow['hra_due'], drow['hra_drawn']))
                    if drow['fma_drawn'] > 0 or drow['fma_due'] > 0 or drow['fma_diff'] != 0:
                        head_det_rows.append((77, drow['fma_diff'], drow['fma_diff'], drow['fma_due'], drow['fma_drawn']))
                    if drow['gpf_drawn'] > 0 or pf_type == 'G':
                        head_det_rows.append((89, 0.0, 0.0, drow['gpf_due'], drow['gpf_drawn']))
                    if drow['cpf_drawn'] > 0 or pf_type == 'C':
                        head_det_rows.append((93, 0.0, 0.0, drow['cpf_due'], drow['cpf_drawn']))
                    if is_nps:
                        head_det_rows.append((106, drow['nps_univ'], drow['nps_univ'], 0.0, 0.0))
                        head_det_rows.append((107, drow['nps_emp'], drow['nps_emp'], drow['nps_due'], drow['nps_drawn']))
                for (hid, act_a, paid_a, due_a, drw_a) in head_det_rows:
                    DB.execute(
                        """
                        INSERT INTO SAL_Employee_ArrearHead_Details
                            (fk_detailid, fk_arrearid, fk_headid, actual_amount, paid_amount, fk_updDateID, dueamt, drawnamt)
                        VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                        """,
                        [det_id, arrear_id, hid, act_a, paid_a, did, due_a, drw_a],
                    )

            # Insert aggregated SAL_Employee_ArrearHead_Mst rows
            if is_old:
                head_mst_rows = [
                    (1, tot_basic_diff, tot_basic_diff),
                    (3, tot_da_diff, tot_da_diff),
                    (4, tot_hra_diff, tot_hra_diff),
                    (77, tot_fma_diff, tot_fma_diff),
                    (117, 0.0, 0.0),
                    (89, 0.0, 0.0),
                    (149, 0.0, 0.0),
                    (93, 0.0, 0.0),
                    (114, 0.0, 0.0),
                    (107, tot_nps_emp, tot_nps_emp),
                    (106, tot_nps_univ, tot_nps_univ),
                    (116, 0.0, 0.0),
                ]
            else:
                head_mst_rows = [
                    (1, tot_basic_diff, tot_basic_diff),
                    (3, tot_da_diff, tot_da_diff),
                ]
                if tot_hra_diff != 0:
                    head_mst_rows.append((4, tot_hra_diff, tot_hra_diff))
                if tot_fma_diff != 0:
                    head_mst_rows.append((77, tot_fma_diff, tot_fma_diff))
                if is_nps:
                    head_mst_rows.append((106, tot_nps_univ, tot_nps_univ))
                    head_mst_rows.append((107, tot_nps_emp, tot_nps_emp))
            for (hid, act_a, paid_a) in head_mst_rows:
                DB.execute(
                    """
                    INSERT INTO SAL_Employee_ArrearHead_Mst
                        (fk_arrearid, fk_headid, actual_amount, paid_amount, fk_updDateID)
                    VALUES (?, ?, ?, ?, ?)
                    """,
                    [arrear_id, hid, act_a, paid_a, did],
                )

            processed_cnt += 1

        if processed_cnt == 0:
            return False, 'No eligible employees found to process (already processed or invalid selection).'
        return True, f'Arrear processed successfully for {processed_cnt} employee(s).'

    @staticmethod
    def unprocess_arrear_employees(arrear_ids):
        clean_ids = [safe_str(x, 25) for x in (arrear_ids or []) if safe_str(x, 25)]
        if not clean_ids:
            return False, 'Please select at least one employee from Arrear Processed list to un-process.'
        removed = 0
        locked_cnt = 0
        for aid in clean_ids:
            row = DB.fetch_one(
                "SELECT pk_arrearid, ISNULL(locked, 0) AS locked, ISNULL(fk_billid, '') AS fk_billid "
                "FROM SAL_Employee_Arrear_Mst WHERE pk_arrearid = ?",
                [aid],
            )
            if not row:
                continue
            if row.get('locked') or str(row.get('fk_billid') or '').strip():
                locked_cnt += 1
                continue
            DB.execute("DELETE FROM SAL_Employee_ArrearHead_Details WHERE fk_arrearid = ?", [aid])
            DB.execute("DELETE FROM SAL_Employee_ArrearHead_Mst WHERE fk_arrearid = ?", [aid])
            DB.execute("DELETE FROM SAL_Employee_Arrear_Details WHERE fk_arrearid = ?", [aid])
            DB.execute("DELETE FROM SAL_Employee_Arrear_Mst WHERE pk_arrearid = ?", [aid])
            removed += 1
        if removed == 0 and locked_cnt > 0:
            return False, f'Cannot un-process: {locked_cnt} selected arrear record(s) are already locked/billed.'
        if removed == 0:
            return False, 'No eligible processed arrear records found to un-process.'
        msg = f'Arrear un-processed successfully for {removed} employee(s).'
        if locked_cnt:
            msg += f' ({locked_cnt} locked/billed record(s) skipped.)'
        return True, msg

    # ==========================================================================
    # ARREAR ADJUSTMENT & OLD ARREAR ADJUSTMENT (Live: SAL_Arrear_Adjustment.aspx?Mwpid=4046)
    # ==========================================================================
    @staticmethod
    def get_arrear_adjustment_employees(filters, is_old=False):
        cid = safe_str(filters.get('controlling_id'), 25)
        pay_month = safe_int(filters.get('pay_month'), 0)
        pay_year = safe_int(filters.get('pay_year'), 0)
        arrear_type = safe_str(filters.get('arrear_type'), 5) or 'D'
        arrear_reason = safe_int(filters.get('arrear_reason'), 0)
        if not (cid and 1 <= pay_month <= 12 and pay_year > 0 and arrear_reason > 0):
            return []

        old_cond = "M.arrear = 'Old'" if is_old else "(M.arrear IS NULL OR LTRIM(RTRIM(M.arrear)) = '')"
        sql = f"""
            SELECT M.pk_arrearid, M.fk_empid,
                   ISNULL(NULLIF(LTRIM(RTRIM(E.manualempcode)), ''), E.empcode) AS empcode,
                   ISNULL(E.empname, '') AS empname,
                   ISNULL(DP.description, '') AS dept_name,
                   ISNULL(DS.designation, '') AS desig_name,
                   ISNULL(F.fundtype, '') AS fund_type,
                   ISNULL(A.Headcode, '') AS scheme_code,
                   ISNULL(ST.saltype, '') AS salary_type
            FROM SAL_Employee_Arrear_Mst M
            INNER JOIN SAL_Employee_Mst E ON E.pk_empid = M.fk_empid
            LEFT JOIN Department_Mst DP ON M.fk_deptid = DP.pk_deptid
            LEFT JOIN SAL_Designation_Mst DS ON M.fk_desgid = DS.pk_desgid
            LEFT JOIN fundtype_master F ON M.fk_fundid = F.pk_fundid
            LEFT JOIN Acct_HeadCode A ON M.fk_anc = A.pk_anc
            LEFT JOIN SAL_SalaryType_Mst ST ON E.fk_saltypeid = ST.pk_saltypeid
            WHERE ISNULL(M.locked, 0) = 0
              AND (M.fk_billid IS NULL OR LTRIM(RTRIM(M.fk_billid)) = '')
              AND {old_cond}
              AND M.fk_Controllid = ?
              AND M.fk_monthId = ?
              AND M.fk_yearId = ?
              AND M.arreartype = ?
              AND M.arreareason = ?
        """
        params = [cid, pay_month, pay_year, arrear_type, arrear_reason]

        ddo_id = safe_str(filters.get('ddo_id'), 25)
        if ddo_id:
            sql += " AND M.fk_ddoid = ?"
            params.append(ddo_id)
        dept_id = safe_str(filters.get('dept_id'), 25)
        if dept_id:
            sql += " AND M.fk_deptid = ?"
            params.append(dept_id)
        desig_id = safe_str(filters.get('desig_id'), 25)
        if desig_id:
            sql += " AND M.fk_desgid = ?"
            params.append(desig_id)
        fund_id = safe_str(filters.get('fund_id'), 25)
        if fund_id:
            sql += " AND M.fk_fundid = ?"
            params.append(fund_id)
        scheme_id = safe_int(filters.get('scheme_code_id'), 0)
        if scheme_id > 0:
            sql += " AND M.fk_anc = ?"
            params.append(scheme_id)
        emp_code = safe_str(filters.get('emp_code'), 50)
        if emp_code:
            sql += " AND (E.empcode LIKE ? OR E.manualempcode LIKE ?)"
            params.extend([f"%{emp_code}%", f"%{emp_code}%"])
        emp_name = safe_str(filters.get('emp_name'), 120)
        if emp_name:
            sql += " AND E.empname LIKE ?"
            params.append(f"%{emp_name}%")
        sql += " ORDER BY ISNULL(E.manualempcode, E.empcode), E.empname"
        return DB.fetch_all(sql, params)

    @staticmethod
    def get_arrear_adjustment_months(arrear_id):
        aid = safe_str(arrear_id, 25)
        if not aid:
            return []
        return DB.fetch_all("""
            SELECT D.pk_detailid AS id,
                   UPPER(ISNULL(MM.descriptiion, CAST(D.fk_monthId AS VARCHAR(10)))) + ' - ' + CAST(D.fk_yearId AS VARCHAR(10)) AS name,
                   D.fk_monthId, D.fk_yearId
            FROM SAL_Employee_Arrear_Details D
            LEFT JOIN Month_Mst MM ON MM.pk_MonthId = D.fk_monthId
            INNER JOIN SAL_Employee_Arrear_Mst M ON M.pk_arrearid = D.fk_arrearid
            WHERE D.fk_arrearid = ?
              AND ISNULL(M.locked, 0) = 0
              AND (M.fk_billid IS NULL OR LTRIM(RTRIM(M.fk_billid)) = '')
            ORDER BY D.fk_yearId ASC, D.fk_monthId ASC
        """, [aid])

    @staticmethod
    def get_arrear_adjustment_detail_heads(arrear_id, detail_id):
        aid = safe_str(arrear_id, 25)
        did = safe_str(detail_id, 25)
        if not (aid and did):
            return None
        det = DB.fetch_one("""
            SELECT D.pk_detailid, D.fk_arrearid, CAST(ISNULL(D.IT, 0) AS FLOAT) AS it_amt,
                   CAST(ISNULL(D.GrossTotal, 0) AS FLOAT) AS gross_total,
                   CAST(ISNULL(D.TotalDeductions, 0) AS FLOAT) AS total_deductions,
                   CAST(ISNULL(D.NetPay, 0) AS FLOAT) AS net_pay,
                   ISNULL(M.locked, 0) AS locked, ISNULL(M.fk_billid, '') AS fk_billid
            FROM SAL_Employee_Arrear_Details D
            INNER JOIN SAL_Employee_Arrear_Mst M ON M.pk_arrearid = D.fk_arrearid
            WHERE D.fk_arrearid = ? AND D.pk_detailid = ?
        """, [aid, did])
        if not det or det.get('locked') or str(det.get('fk_billid') or '').strip():
            return None

        saved = DB.fetch_all("""
            SELECT fk_headid,
                   CAST(ISNULL(drawnamt, 0) AS FLOAT) AS drawn,
                   CAST(ISNULL(dueamt, 0) AS FLOAT) AS due,
                   CAST(ISNULL(paid_amount, 0) AS FLOAT) AS diff
            FROM SAL_Employee_ArrearHead_Details
            WHERE fk_arrearid = ? AND fk_detailid = ?
        """, [aid, did])
        saved_map = {int(s['fk_headid']): s for s in saved}

        e_defs = DB.fetch_all("""
            SELECT pk_headid, ISNULL(NULLIF(LTRIM(RTRIM(shortdesc)), ''), description) AS label
            FROM SAL_Head_Mst
            WHERE headtype = 'E' AND active = 'Y'
            ORDER BY ISNULL(displayorder, 9999), pk_headid
        """)
        d_defs = DB.fetch_all("""
            SELECT pk_headid, ISNULL(NULLIF(LTRIM(RTRIM(shortdesc)), ''), description) AS label,
                   ISNULL(blocksummation, 0) AS block_sum
            FROM SAL_Head_Mst
            WHERE headtype = 'D' AND deductiontype = 'O' AND active = 'Y'
            ORDER BY ISNULL(displayorder, 9999), pk_headid
        """)

        earnings = []
        tot_earn = 0.0
        for h in e_defs:
            hid = int(h['pk_headid'])
            sv = saved_map.get(hid, {})
            drawn = float(sv.get('drawn', 0.0))
            due = float(sv.get('due', 0.0))
            diff = float(sv.get('diff', 0.0))
            tot_earn += diff
            earnings.append({'head_id': hid, 'label': h['label'], 'drawn': drawn, 'due': due, 'diff': diff})

        deductions = []
        tot_ded = 0.0
        for h in d_defs:
            hid = int(h['pk_headid'])
            sv = saved_map.get(hid, {})
            drawn = float(sv.get('drawn', 0.0))
            due = float(sv.get('due', 0.0))
            diff = float(sv.get('diff', 0.0))
            blk = bool(h.get('block_sum'))
            if not blk:
                tot_ded += diff
            deductions.append({
                'head_id': hid, 'label': h['label'], 'drawn': drawn, 'due': due, 'diff': diff, 'block_sum': blk
            })

        it_amt = float(det.get('it_amt') or 0.0)
        net_pay = round(tot_earn - tot_ded - it_amt, 2)
        return {
            'arrear_id': aid,
            'detail_id': did,
            'earnings': earnings,
            'deductions': deductions,
            'total_earnings': round(tot_earn, 2),
            'total_deductions': round(tot_ded, 2),
            'it_amt': round(it_amt, 2),
            'net_pay': net_pay,
        }

    @staticmethod
    def save_arrear_adjustment_detail(arrear_id, detail_id, form_data, user_id):
        aid = safe_str(arrear_id, 25)
        did = safe_str(detail_id, 25)
        if not (aid and did):
            return False, 'Please select an Employee and Arrear Month/Year before updating.'

        mst = DB.fetch_one(
            "SELECT pk_arrearid, ISNULL(locked, 0) AS locked, ISNULL(fk_billid, '') AS fk_billid "
            "FROM SAL_Employee_Arrear_Mst WHERE pk_arrearid = ?",
            [aid],
        )
        if not mst:
            return False, 'Arrear record not found.'
        if mst.get('locked') or str(mst.get('fk_billid') or '').strip():
            return False, 'Cannot update: arrear record is already locked or billed.'

        det_ok = DB.fetch_scalar(
            "SELECT COUNT(*) FROM SAL_Employee_Arrear_Details WHERE fk_arrearid = ? AND pk_detailid = ?",
            [aid, did],
        )
        if not det_ok:
            return False, 'Selected Arrear Month/Year detail does not belong to this arrear.'

        e_defs = DB.fetch_all("SELECT pk_headid FROM SAL_Head_Mst WHERE headtype = 'E' AND active = 'Y'")
        d_defs = DB.fetch_all("SELECT pk_headid, ISNULL(blocksummation, 0) AS block_sum FROM SAL_Head_Mst WHERE headtype = 'D' AND deductiontype = 'O' AND active = 'Y'")

        upd_date_id = date_id_15()
        uid = safe_str(user_id, 15) or 'CO-1'

        def _upsert_head(hid, drawn, due, diff):
            exists = DB.fetch_scalar(
                "SELECT COUNT(*) FROM SAL_Employee_ArrearHead_Details WHERE fk_detailid = ? AND fk_arrearid = ? AND fk_headid = ?",
                [did, aid, hid],
            )
            if exists:
                DB.execute(
                    """
                    UPDATE SAL_Employee_ArrearHead_Details
                    SET drawnamt = ?, dueamt = ?, actual_amount = ?, paid_amount = ?, fk_updDateID = ?
                    WHERE fk_detailid = ? AND fk_arrearid = ? AND fk_headid = ?
                    """,
                    [drawn, due, diff, diff, upd_date_id, did, aid, hid],
                )
            elif drawn != 0 or due != 0 or diff != 0:
                DB.execute(
                    """
                    INSERT INTO SAL_Employee_ArrearHead_Details
                        (fk_detailid, fk_arrearid, fk_headid, actual_amount, paid_amount, fk_updDateID, dueamt, drawnamt)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    [did, aid, hid, diff, diff, upd_date_id, due, drawn],
                )

        tot_earn = 0.0
        for h in e_defs:
            hid = int(h['pk_headid'])
            drawn = round(safe_float(form_data.get(f'e_drawn_{hid}'), 0.0), 2)
            due = round(safe_float(form_data.get(f'e_due_{hid}'), 0.0), 2)
            diff = round(safe_float(form_data.get(f'e_diff_{hid}'), due - drawn), 2)
            tot_earn += diff
            _upsert_head(hid, drawn, due, diff)

        tot_ded_heads = 0.0
        nps_emp = 0.0
        for h in d_defs:
            hid = int(h['pk_headid'])
            drawn = round(safe_float(form_data.get(f'd_drawn_{hid}'), 0.0), 2)
            due = round(safe_float(form_data.get(f'd_due_{hid}'), 0.0), 2)
            diff = round(safe_float(form_data.get(f'd_diff_{hid}'), due - drawn), 2)
            if not bool(h.get('block_sum')):
                tot_ded_heads += diff
            if hid == 107:
                nps_emp = diff
            _upsert_head(hid, drawn, due, diff)

        it_amt = round(safe_float(form_data.get('it_amt'), 0.0), 2)
        tot_ded_all = round(tot_ded_heads + it_amt, 2)
        net_pay = round(tot_earn - tot_ded_all, 2)

        DB.execute(
            """
            UPDATE SAL_Employee_Arrear_Details
            SET RateGross = ?, GrossTotal = ?, TotalDeductions = ?, IT = ?,
                NetPay = ?, NetPayWithPL = ?, TotNPS = ?
            WHERE pk_detailid = ? AND fk_arrearid = ?
            """,
            [tot_earn, tot_earn, tot_ded_all, it_amt, net_pay, net_pay, nps_emp, did, aid],
        )

        # Re-aggregate SAL_Employee_ArrearHead_Mst from SAL_Employee_ArrearHead_Details
        agg_heads = DB.fetch_all("""
            SELECT fk_headid,
                   SUM(ISNULL(actual_amount, 0)) AS sum_act,
                   SUM(ISNULL(paid_amount, 0)) AS sum_paid
            FROM SAL_Employee_ArrearHead_Details
            WHERE fk_arrearid = ?
            GROUP BY fk_headid
        """, [aid])
        for ah in agg_heads:
            hid = int(ah['fk_headid'])
            ex = DB.fetch_scalar(
                "SELECT COUNT(*) FROM SAL_Employee_ArrearHead_Mst WHERE fk_arrearid = ? AND fk_headid = ?",
                [aid, hid],
            )
            if ex:
                DB.execute(
                    "UPDATE SAL_Employee_ArrearHead_Mst SET actual_amount = ?, paid_amount = ?, fk_updDateID = ? "
                    "WHERE fk_arrearid = ? AND fk_headid = ?",
                    [ah['sum_act'], ah['sum_paid'], upd_date_id, aid, hid],
                )
            else:
                DB.execute(
                    "INSERT INTO SAL_Employee_ArrearHead_Mst (fk_arrearid, fk_headid, actual_amount, paid_amount, fk_updDateID) "
                    "VALUES (?, ?, ?, ?, ?)",
                    [aid, hid, ah['sum_act'], ah['sum_paid'], upd_date_id],
                )

        # Re-aggregate SAL_Employee_Arrear_Mst from SAL_Employee_Arrear_Details
        agg_m = DB.fetch_one("""
            SELECT SUM(ISNULL(GrossTotal, 0)) AS gross,
                   SUM(ISNULL(TotalDeductions, 0)) AS ded,
                   SUM(ISNULL(IT, 0)) AS it_sum,
                   SUM(ISNULL(NetPay, 0)) AS net,
                   SUM(ISNULL(TotNPS, 0)) AS nps_sum
            FROM SAL_Employee_Arrear_Details
            WHERE fk_arrearid = ?
        """, [aid])
        DB.execute(
            """
            UPDATE SAL_Employee_Arrear_Mst
            SET RateGross = ?, GrossTotal = ?, TotalDeductions = ?, IT = ?,
                NetPay = ?, NetPayWithPL = ?, TotNPS = ?,
                fk_updUserID = ?, fk_updDateID = ?
            WHERE pk_arrearid = ?
            """,
            [
                agg_m['gross'] or 0, agg_m['gross'] or 0, agg_m['ded'] or 0, agg_m['it_sum'] or 0,
                agg_m['net'] or 0, agg_m['net'] or 0, agg_m['nps_sum'] or 0,
                uid, upd_date_id, aid,
            ],
        )
        return True, f'Arrear adjustment updated successfully (Net Pay: {net_pay:.2f}).'

    # ==========================================================================
    # ARREAR BILL CREATION (Live: SAL_Salary_Arrear_Bill_Creation.aspx?Mwpid=4068)
    # ==========================================================================
    @staticmethod
    def get_arrear_bill_creation_lookups(filters):
        cid = safe_str(filters.get('controlling_id'), 25)
        fid = safe_str(filters.get('fund_id'), 25)
        gid = safe_str(filters.get('scheme_group_id'), 25)
        bddo = safe_str(filters.get('budget_ddo_id'), 25)
        bfid = safe_str(filters.get('budget_fund_id'), 25)
        sub_dept = safe_str(filters.get('sub_dept_id'), 25)
        return {
            'controlling_offices': DB.fetch_all("SELECT pk_Controllid AS id, description AS name FROM Sal_ControllingOffice_Mst ORDER BY description"),
            'ddos': HrmsPayrollModel.get_ddos_by_controlling(cid) if cid else [],
            'months': DB.fetch_all("SELECT pk_MonthId AS id, UPPER(descriptiion) AS name FROM Month_Mst ORDER BY pk_MonthId"),
            'years': DB.fetch_all("SELECT pk_yearID AS id, description AS name FROM Year_Mst ORDER BY pk_yearID DESC"),
            'arrear_reasons': DB.fetch_all("SELECT Pk_Rid AS id, Remarks AS name FROM Sal_Arrear_Remarks_Mst ORDER BY Pk_Rid ASC"),
            'fund_types': DB.fetch_all("SELECT pk_fundid AS id, fundtype AS name FROM fundtype_master ORDER BY OrderNo, fundtype"),
            'scheme_groups': HrmsPayrollModel.get_scheme_groups_by_fund(fid) if fid else [],
            'schemes': HrmsPayrollModel.get_scheme_codes(fid, gid) if fid else [],
            'budget_ddos': HrmsPayrollModel.get_ddos_by_controlling(''),
            'sub_departments': HrmsPayrollModel.get_budget_sub_departments(bddo) if bddo else [],
            'budget_schemes': HrmsPayrollModel.get_scheme_codes(bfid, '') if bfid else (
                HrmsPayrollModel.get_budget_schemes(bddo, sub_dept, bfid) if bddo else []
            ),
        }

    @staticmethod
    def get_arrear_bill_creation_data(filters):
        cid = safe_str(filters.get('controlling_id'), 25)
        fid = safe_str(filters.get('fund_id'), 25)
        month = safe_int(filters.get('month'), 0)
        year = safe_int(filters.get('year'), 0)
        atype = safe_str(filters.get('arrear_type'), 5) or 'D'
        reason = safe_int(filters.get('arrear_reason'), 0)
        if not (cid and fid and 1 <= month <= 12 and year > 0 and reason > 0):
            return [], []

        emp_sql = """
            SELECT M.pk_arrearid,
                   ISNULL(NULLIF(LTRIM(RTRIM(E.manualempcode)), ''), E.empcode) AS empcode,
                   ISNULL(E.empname, '') AS empname,
                   ISNULL(DS.designation, '') AS designation,
                   ISNULL(F.fundtype, '') AS fund_type,
                   ISNULL(A.Headcode, '') AS scheme_code,
                   CAST(ISNULL(M.GrossTotal, 0) AS FLOAT) AS gross,
                   CAST(ISNULL(M.TotalDeductions, 0) AS FLOAT) AS deductions,
                   CAST(ISNULL(M.NetPay, 0) AS FLOAT) AS net_pay
            FROM SAL_Employee_Arrear_Mst M
            INNER JOIN SAL_Employee_Mst E ON E.pk_empid = M.fk_empid
            LEFT JOIN SAL_Designation_Mst DS ON M.fk_desgid = DS.pk_desgid
            LEFT JOIN fundtype_master F ON M.fk_fundid = F.pk_fundid
            LEFT JOIN Acct_HeadCode A ON M.fk_anc = A.pk_anc
            WHERE ISNULL(M.locked, 0) = 0
              AND (M.fk_billid IS NULL OR LTRIM(RTRIM(M.fk_billid)) = '')
              AND M.fk_Controllid = ?
              AND M.fk_fundid = ?
              AND M.fk_monthId = ?
              AND M.fk_yearId = ?
              AND M.arreartype = ?
              AND M.arreareason = ?
        """
        ep = [cid, fid, month, year, atype, reason]
        ddo_id = safe_str(filters.get('ddo_id'), 25)
        if ddo_id:
            emp_sql += " AND M.fk_ddoid = ?"
            ep.append(ddo_id)
        scheme_id = safe_int(filters.get('scheme_id'), 0)
        if scheme_id > 0:
            emp_sql += " AND M.fk_anc = ?"
            ep.append(scheme_id)
        emp_sql += " ORDER BY ISNULL(E.manualempcode, E.empcode), E.empname"
        emp_rows = DB.fetch_all(emp_sql, ep)

        bill_sql = """
            SELECT B.pk_billid,
                   ISNULL(B.billno, '') AS billno,
                   ISNULL(A.Headcode, '') AS scheme_code,
                   ISNULL(B.manualbillno, '') AS manualbillno,
                   CASE WHEN B.dated IS NOT NULL THEN CONVERT(VARCHAR(10), B.dated, 103) ELSE '' END AS bill_date,
                   ISNULL(B.IsReject, 0) AS is_reject,
                   CAST(ISNULL((SELECT SUM(ISNULL(M.GrossTotal, 0)) FROM SAL_Employee_Arrear_Mst M WHERE M.fk_billid = B.pk_billid), 0) AS FLOAT) AS gross,
                   CAST(ISNULL((SELECT SUM(ISNULL(M.TotalDeductions, 0)) FROM SAL_Employee_Arrear_Mst M WHERE M.fk_billid = B.pk_billid), 0) AS FLOAT) AS deductions,
                   CAST(ISNULL((SELECT SUM(ISNULL(M.NetPay, 0)) FROM SAL_Employee_Arrear_Mst M WHERE M.fk_billid = B.pk_billid), 0) AS FLOAT) AS net_pay
            FROM SAL_Arrear_Bill_Mst B
            LEFT JOIN Acct_HeadCode A ON ISNULL(B.fk_anc_budgent, B.fk_anc) = A.pk_anc
            WHERE ISNULL(B.lock, 0) = 0
              AND ISNULL(B.acctran, 0) = 0
              AND B.fk_Controllid = ?
              AND B.fk_fundid = ?
              AND B.fk_monthId = ?
              AND B.fk_yearId = ?
              AND B.arreartype = ?
              AND CAST(ISNULL(B.arrearreason, '') AS VARCHAR(50)) = ?
        """
        bp = [cid, fid, month, year, atype, str(reason)]
        if ddo_id:
            bill_sql += " AND B.fk_ddoid = ?"
            bp.append(ddo_id)
        if scheme_id > 0:
            bill_sql += " AND B.fk_anc = ?"
            bp.append(scheme_id)
        bill_sql += " ORDER BY B.dated DESC, B.pk_billid DESC"
        bill_rows = DB.fetch_all(bill_sql, bp)
        return emp_rows, bill_rows

    @staticmethod
    def create_arrear_bill(arrear_ids, filters, user_id):
        clean_ids = [safe_str(x, 25) for x in (arrear_ids or []) if safe_str(x, 25)]
        if not clean_ids:
            return False, None, 'Please select at least one employee from List of Employee (Arrear Processed).'

        cid = safe_str(filters.get('controlling_id'), 25)
        fid = safe_str(filters.get('fund_id'), 25)
        month = safe_int(filters.get('month'), 0)
        year = safe_int(filters.get('year'), 0)
        atype = safe_str(filters.get('arrear_type'), 5) or 'D'
        reason = safe_int(filters.get('arrear_reason'), 0)
        b_ddo = safe_str(filters.get('budget_ddo_id'), 25)
        b_sub = safe_str(filters.get('sub_dept_id'), 25)
        b_fund = safe_str(filters.get('budget_fund_id'), 25)
        b_anc = safe_int(filters.get('budget_anc_id'), 0)

        if not (cid and fid and 1 <= month <= 12 and year > 0 and reason > 0 and b_ddo and b_sub and b_fund and b_anc > 0):
            return False, None, 'Controlling Office, Fund Type, Month, Year, Arrear Reason, and all Budget fields are required.'

        placeholders = ','.join(['?'] * len(clean_ids))
        elig = DB.fetch_all(
            f"""
            SELECT pk_arrearid, fk_ddoid, fk_locid, fk_anc
            FROM SAL_Employee_Arrear_Mst
            WHERE pk_arrearid IN ({placeholders})
              AND ISNULL(locked, 0) = 0
              AND (fk_billid IS NULL OR LTRIM(RTRIM(fk_billid)) = '')
            """,
            clean_ids,
        )
        if not elig:
            return False, None, 'No eligible unlocked/unbilled arrear records found.'

        ddo_id = safe_str(filters.get('ddo_id'), 25) or elig[0].get('fk_ddoid') or b_ddo
        loc_id = elig[0].get('fk_locid')
        scheme_anc = safe_int(filters.get('scheme_id'), 0) or safe_int(elig[0].get('fk_anc'), 0) or b_anc

        fund_name = safe_str(DB.fetch_scalar("SELECT fundtype FROM fundtype_master WHERE pk_fundid = ?", [b_fund]) or 'Fund', 40)
        head_code = safe_str(DB.fetch_scalar("SELECT Headcode FROM Acct_HeadCode WHERE pk_anc = ?", [b_anc]) or str(b_anc), 30)
        ctrl_row = DB.fetch_one("SELECT description, Alias FROM Sal_ControllingOffice_Mst WHERE pk_Controllid = ?", [cid]) or {}
        alias = safe_str(ctrl_row.get('Alias'), 15)
        if not alias:
            words = [w[0].upper() for w in (ctrl_row.get('description') or 'HAU').split() if w and w[0].isalnum()]
            alias = ''.join(words)[:6] or 'HAU'

        prefix = f"{month}-{year}-[{fund_name}]-{{{head_code}}}-{{{alias}}}-{{AR}}-"
        bill_no = HrmsPayrollModel._next_bill_seq_no('SAL_Arrear_Bill_Mst', 'billno', prefix)

        bill_id = next_prefixed_id('SAL_Arrear_Bill_Mst', 'pk_billid', 'CO-')
        fin_id = HrmsPayrollModel._resolve_fin_id_for_month(month, year)
        uid = safe_str(user_id, 15) or 'CO-1'
        did = date_id_15()

        DB.execute(
            """
            INSERT INTO SAL_Arrear_Bill_Mst (
                pk_billid, manualbillno, billno, dated, fk_monthId, fk_yearId, fk_finid,
                fk_Controllid, fk_ddoid, fk_locid, fk_budget_deptId, fk_sub_deptId,
                fk_fundid, fk_anc, arreartype, passed, acctran, lock, sallock, epflock,
                fk_insUserID, fk_updUserID, fk_insDateID, fk_updDateID,
                arrearreason, IsReject, fk_fundid_budget, fk_anc_budgent
            ) VALUES (
                ?, NULL, ?, GETDATE(), ?, ?, ?,
                ?, ?, ?, ?, ?,
                ?, ?, ?, 0, 0, 0, 0, 0,
                ?, ?, ?, ?,
                ?, 0, ?, ?
            )
            """,
            [
                bill_id, bill_no, month, year, fin_id,
                cid, ddo_id, loc_id, b_ddo, b_sub,
                fid, scheme_anc, atype,
                uid, uid, did, did,
                str(reason), b_fund, b_anc,
            ],
        )

        elig_ids = [r['pk_arrearid'] for r in elig]
        ph2 = ','.join(['?'] * len(elig_ids))
        DB.execute(
            f"""
            UPDATE SAL_Employee_Arrear_Mst
            SET fk_billid = ?, locked = 1, billdate = GETDATE(), fk_updUserID = ?, fk_updDateID = ?
            WHERE pk_arrearid IN ({ph2})
              AND ISNULL(locked, 0) = 0
              AND (fk_billid IS NULL OR LTRIM(RTRIM(fk_billid)) = '')
            """,
            [bill_id, uid, did] + elig_ids,
        )
        return True, bill_id, f'Arrear Bill {bill_no} created successfully for {len(elig_ids)} employee(s).'

    @staticmethod
    def delete_arrear_bill(bill_id, user_id):
        bid = safe_str(bill_id, 25)
        if not bid:
            return False, 'Invalid Bill ID.'
        row = DB.fetch_one(
            "SELECT pk_billid, billno, ISNULL(lock, 0) AS lock_flag, ISNULL(acctran, 0) AS acctran, ISNULL(passed, 0) AS passed "
            "FROM SAL_Arrear_Bill_Mst WHERE pk_billid = ?",
            [bid],
        )
        if not row:
            return False, 'Arrear bill not found.'
        if row.get('lock_flag') or row.get('acctran') or row.get('passed'):
            return False, f"Cannot delete: Arrear bill {row.get('billno')} is already locked or sent for approval."
        uid = safe_str(user_id, 15) or 'CO-1'
        did = date_id_15()
        DB.execute(
            "UPDATE SAL_Employee_Arrear_Mst SET fk_billid = NULL, locked = 0, billdate = NULL, fk_updUserID = ?, fk_updDateID = ? "
            "WHERE fk_billid = ?",
            [uid, did, bid],
        )
        DB.execute("DELETE FROM SAL_Arrear_Bill_Mst WHERE pk_billid = ?", [bid])
        return True, f"Arrear Bill {row.get('billno')} deleted successfully."

    # ==========================================================================
    # OLD ARREAR ADJUSTMENT (Live: SAL_Arrear_Adjustment_Old.aspx?Mwpid=4925)
    # ==========================================================================
    _OLD_ARREAR_MONTH_SHORT = {
        1: 'JAN', 2: 'FEB', 3: 'MAR', 4: 'APR', 5: 'MAY', 6: 'JUN',
        7: 'JUL', 8: 'AUG', 9: 'SEP', 10: 'OCT', 11: 'NOV', 12: 'DEC',
    }

    @staticmethod
    def get_old_arrear_adjustment_employees(filters):
        cid = safe_str(filters.get('controlling_id'), 25)
        pay_month = safe_int(filters.get('pay_month'), 0)
        pay_year = safe_int(filters.get('pay_year'), 0)
        arrear_type = safe_str(filters.get('arrear_type'), 5) or 'D'
        if not (cid and 1 <= pay_month <= 12 and pay_year > 0):
            return []

        sql = """
            SELECT M.pk_arrearid, M.fk_empid,
                   ISNULL(NULLIF(LTRIM(RTRIM(E.manualempcode)), ''), E.empcode) AS empcode,
                   ISNULL(E.empname, '') AS empname,
                   ISNULL(DS.designation, '') AS desig_name,
                   ISNULL(F.fundtype, '') AS fund_type,
                   ISNULL(A.Headcode, '') AS budget_head,
                   ISNULL(ST.saltype, '') AS salary_type,
                   CASE WHEN M.arreartype = 'I' THEN 'Other Arrear' ELSE 'DA Arrear' END AS arrear_type_label
            FROM SAL_Employee_Arrear_Mst M
            INNER JOIN SAL_Employee_Mst E ON E.pk_empid = M.fk_empid
            LEFT JOIN SAL_Designation_Mst DS ON M.fk_desgid = DS.pk_desgid
            LEFT JOIN fundtype_master F ON M.fk_fundid = F.pk_fundid
            LEFT JOIN Acct_HeadCode A ON M.fk_anc = A.pk_anc
            LEFT JOIN SAL_SalaryType_Mst ST ON E.fk_saltypeid = ST.pk_saltypeid
            WHERE ISNULL(M.locked, 0) = 0
              AND (M.fk_billid IS NULL OR LTRIM(RTRIM(M.fk_billid)) = '')
              AND M.arrear = 'Old'
              AND M.fk_Controllid = ?
              AND M.fk_monthId = ?
              AND M.fk_yearId = ?
              AND M.arreartype = ?
        """
        params = [cid, pay_month, pay_year, arrear_type]

        arrear_reason = safe_int(filters.get('arrear_reason'), 0)
        if arrear_reason > 0:
            sql += " AND M.arreareason = ?"
            params.append(arrear_reason)
        ddo_id = safe_str(filters.get('ddo_id'), 25)
        if ddo_id:
            sql += " AND M.fk_ddoid = ?"
            params.append(ddo_id)
        dept_id = safe_str(filters.get('dept_id'), 25)
        if dept_id:
            sql += " AND M.fk_deptid = ?"
            params.append(dept_id)
        desig_id = safe_str(filters.get('desig_id'), 25)
        if desig_id:
            sql += " AND M.fk_desgid = ?"
            params.append(desig_id)
        fund_id = safe_str(filters.get('fund_id'), 25)
        if fund_id:
            sql += " AND M.fk_fundid = ?"
            params.append(fund_id)
        scheme_id = safe_int(filters.get('scheme_code_id'), 0)
        if scheme_id > 0:
            sql += " AND M.fk_anc = ?"
            params.append(scheme_id)
        emp_code = safe_str(filters.get('emp_code'), 50)
        if emp_code:
            sql += " AND (E.empcode LIKE ? OR E.manualempcode LIKE ?)"
            params.extend([f"%{emp_code}%", f"%{emp_code}%"])
        emp_name = safe_str(filters.get('emp_name'), 120)
        if emp_name:
            sql += " AND E.empname LIKE ?"
            params.append(f"%{emp_name}%")
        sql += " ORDER BY ISNULL(E.manualempcode, E.empcode), E.empname"
        return DB.fetch_all(sql, params)

    @staticmethod
    def get_old_arrear_spreadsheet(arrear_id, allow_regular=False, recalc_from_salary=False):
        aid = safe_str(arrear_id, 25)
        if not aid:
            return None
        old_clause = "" if allow_regular else " AND M.arrear = 'Old'"
        mst = DB.fetch_one(
            f"""
            SELECT M.pk_arrearid, M.fk_empid, M.arreartype, M.fromdate, M.todate,
                   CAST(ISNULL(M.GrossTotal, 0) AS FLOAT) AS mst_gross,
                   CAST(ISNULL(M.TotalDeductions, 0) AS FLOAT) AS mst_ded,
                   CAST(ISNULL(M.NetPay, 0) AS FLOAT) AS mst_net,
                   ISNULL(M.locked, 0) AS locked, ISNULL(M.fk_billid, '') AS fk_billid,
                   ISNULL(NULLIF(LTRIM(RTRIM(E.manualempcode)), ''), E.empcode) AS empcode,
                   ISNULL(E.empname, '') AS empname,
                   CAST(ISNULL(E.curbasic, 0) AS FLOAT) AS emp_curbasic
            FROM SAL_Employee_Arrear_Mst M
            INNER JOIN SAL_Employee_Mst E ON E.pk_empid = M.fk_empid
            WHERE M.pk_arrearid = ?{old_clause}
            """,
            [aid],
        )
        if not mst or mst.get('locked') or str(mst.get('fk_billid') or '').strip():
            return None

        dets = DB.fetch_all("""
            SELECT pk_detailid, fk_monthId, fk_yearId,
                   CAST(ISNULL(days, 0) AS FLOAT) AS d_days,
                   CAST(ISNULL(IT, 0) AS FLOAT) AS it_amt,
                   CAST(ISNULL(GrossTotal, 0) AS FLOAT) AS gross_total,
                   CAST(ISNULL(TotalDeductions, 0) AS FLOAT) AS tot_ded,
                   CAST(ISNULL(NetPay, 0) AS FLOAT) AS net_pay,
                   CAST(BasicDrawn AS FLOAT) AS d_basic_drawn,
                   CAST(BasicToBeDrawn AS FLOAT) AS d_basic_due,
                   CAST(DADrawn AS FLOAT) AS d_da_drawn,
                   CAST(DAToBeDrawn AS FLOAT) AS d_da_due
            FROM SAL_Employee_Arrear_Details
            WHERE fk_arrearid = ?
            ORDER BY fk_yearId ASC, fk_monthId ASC
        """, [aid])
        hds = DB.fetch_all("""
            SELECT fk_detailid, fk_headid,
                   CAST(ISNULL(dueamt, 0) AS FLOAT) AS due,
                   CAST(ISNULL(drawnamt, 0) AS FLOAT) AS drawn,
                   CAST(ISNULL(paid_amount, 0) AS FLOAT) AS diff
            FROM SAL_Employee_ArrearHead_Details
            WHERE fk_arrearid = ?
        """, [aid])
        hd_map = {}
        for h in hds:
            hd_map[(h['fk_detailid'], int(h['fk_headid']))] = h

        pf_type, is_nps = HrmsPayrollModel._get_emp_pf_type(mst['fk_empid'])
        if is_nps:
            pf_tag = ' [NPS: 10% Emp / 14% Univ]'
        elif pf_type == 'G':
            pf_tag = ' [GPF]'
        elif pf_type == 'C':
            pf_tag = ' [CPF]'
        else:
            pf_tag = ''

        drawn_map = {}
        da_rates = HrmsPayrollModel._load_da_rates()
        if dets:
            yms = [int(d['fk_yearId']) * 100 + int(d['fk_monthId']) for d in dets]
            drawn_map = HrmsPayrollModel._fetch_emp_drawn_salary_map(mst['fk_empid'], min(yms), max(yms))

        # Compute exact month span ratios from [fromdate, todate] for partial-month pro-rating
        span_map = {}
        if mst.get('fromdate') and mst.get('todate'):
            fd = mst['fromdate'].date() if hasattr(mst['fromdate'], 'date') else mst['fromdate']
            td = mst['todate'].date() if hasattr(mst['todate'], 'date') else mst['todate']
            if fd <= td:
                for (sy, sm, sdays, mdays) in HrmsPayrollModel._iter_month_spans(fd, td):
                    span_map[(sy, sm)] = (sdays, mdays)

        is_unedited_zero = (
            abs(float(mst.get('mst_gross') or 0)) < 0.005
            and abs(float(mst.get('mst_ded') or 0)) < 0.005
            and abs(float(mst.get('mst_net') or 0)) < 0.005
        )
        auto_compute = bool(recalc_from_salary or is_unedited_zero)
        arrear_type = safe_str(mst.get('arreartype'), 5) or 'D'
        emp_cur_basic_full = float(mst.get('emp_curbasic') or 0)
        cur_hra_full, cur_fma_full = HrmsPayrollModel._get_emp_current_hra_fma(mst['fk_empid'])
        default_hra_rate = round(cur_hra_full * 100.0 / emp_cur_basic_full, 2) if (cur_hra_full > 0 and emp_cur_basic_full > 0) else 0.0

        rows = []
        totals = {
            'basic_due': 0.0, 'basic_drawn': 0.0, 'basic_diff': 0.0,
            'da_due': 0.0, 'da_drawn': 0.0, 'da_diff': 0.0,
            'hra_due': 0.0, 'hra_drawn': 0.0, 'hra_diff': 0.0,
            'fma_due': 0.0, 'fma_drawn': 0.0, 'fma_diff': 0.0,
            'rec_earn': 0.0, 'tot_earn': 0.0,
            'gpf_due': 0.0, 'gpf_drawn': 0.0, 'gpf_diff': 0.0, 'gpf_pen_diff': 0.0,
            'cpf_due': 0.0, 'cpf_drawn': 0.0, 'cpf_diff': 0.0, 'cpf_pen_diff': 0.0,
            'nps_due': 0.0, 'nps_drawn': 0.0, 'nps_diff': 0.0, 'nps_cont_diff': 0.0,
            'it_amt': 0.0, 'rec_ded': 0.0, 'tot_ded': 0.0, 'net_pay': 0.0,
        }
        for d in dets:
            did = d['pk_detailid']
            yy, mm = int(d['fk_yearId']), int(d['fk_monthId'])
            mdays = calendar.monthrange(yy, mm)[1]
            sdays, _ = span_map.get((yy, mm), (int(d['d_days']) if float(d.get('d_days') or 0) > 0 else mdays, mdays))
            ratio = float(sdays) / float(mdays) if mdays else 1.0

            def _h(hid):
                return dict(hd_map.get((did, hid), {'due': 0.0, 'drawn': 0.0, 'diff': 0.0}))

            b, da, hra, fma, re_h = _h(1), _h(3), _h(4), _h(77), _h(117)
            if allow_regular and b['due'] == 0.0 and b['drawn'] == 0.0 and b['diff'] == 0.0 and (d.get('d_basic_due') is not None or d.get('d_basic_drawn') is not None):
                bd = float(d['d_basic_drawn'] or 0.0)
                bu = float(d['d_basic_due']) if d.get('d_basic_due') is not None else bd
                b = {'due': bu, 'drawn': bd, 'diff': round(bu - bd, 2)}
            if allow_regular and da['due'] == 0.0 and da['drawn'] == 0.0 and da['diff'] == 0.0 and (d.get('d_da_due') is not None or d.get('d_da_drawn') is not None):
                dd = float(d['d_da_drawn'] or 0.0)
                du = float(d['d_da_due']) if d.get('d_da_due') is not None else dd
                da = {'due': du, 'drawn': dd, 'diff': round(du - dd, 2)}
            gpf, gpf_c = _h(89), _h(149)
            cpf, cpf_c = _h(93), _h(114)
            nps, nps_c = _h(107), _h(106)
            rd_h = _h(116)
            it_v = round(float(d.get('it_amt') or 0.0), 2)

            sr = drawn_map.get((yy, mm))
            paid_da_pct_hint = None
            if sr and sr['basic'] > 0:
                paid_da_pct_hint = sr['da'] * 100.0 / sr['basic']
            elif b['drawn'] > 0 and da['drawn'] > 0:
                paid_da_pct_hint = da['drawn'] * 100.0 / b['drawn']
            m_da_actual, _, _ = HrmsPayrollModel._resolve_da_rate_for_month(da_rates, yy, mm, paid_da_pct_hint)

            m_hra_rate = 0.0
            if sr and sr['hra'] > 0 and sr['basic'] > 0:
                m_hra_rate = round(sr['hra'] * 100.0 / sr['basic'], 2)
            elif hra['drawn'] > 0 and b['drawn'] > 0:
                m_hra_rate = round(hra['drawn'] * 100.0 / b['drawn'], 2)
            elif sr is None and default_hra_rate > 0:
                m_hra_rate = default_hra_rate

            if auto_compute:
                if sr:
                    already_prorated = (sr['m_basic'] > 0 and sr['basic'] < sr['m_basic'] - 1.0)
                    scale = ratio if (sdays < mdays and not already_prorated) else 1.0
                    b_drw = round(sr['basic'] * scale) if scale < 1.0 else sr['basic']
                    da_drw = round(sr['da'] * scale) if scale < 1.0 else sr['da']
                    hra_drw = round(sr['hra'] * scale) if scale < 1.0 else sr['hra']
                    fma_drw = round(sr['fma'] * scale) if scale < 1.0 else sr['fma']
                    gpf_drw = round(sr['gpf'] * scale) if scale < 1.0 else sr['gpf']
                    cpf_drw = round(sr['cpf'] * scale) if scale < 1.0 else sr['cpf']
                    nps_drw = round(sr['nps'] * scale) if scale < 1.0 else sr['nps']

                    if arrear_type == 'I' and not already_prorated and emp_cur_basic_full > 0:
                        emp_b = round(emp_cur_basic_full * scale) if scale < 1.0 else round(emp_cur_basic_full, 2)
                        b_due = emp_b if emp_b > b_drw else b_drw
                    else:
                        b_due = b_drw
                    b_diff = round(b_due - b_drw, 2)

                    if m_da_actual > 0 and b_due > 0:
                        calc_da = round(b_due * m_da_actual / 100.0)
                        da_due = calc_da if calc_da > da_drw else da_drw
                    else:
                        da_due = da_drw
                    da_diff = round(da_due - da_drw, 2)

                    drawn_hra_pct = round(hra_drw * 100.0 / b_drw, 2) if (hra_drw > 0 and b_drw > 0) else 0.0
                    m_hra_rate = drawn_hra_pct
                    if b_diff > 0 and drawn_hra_pct > 0:
                        calc_hra = round(b_due * drawn_hra_pct / 100.0)
                        hra_due = calc_hra if calc_hra > hra_drw else hra_drw
                    else:
                        hra_due = hra_drw
                    hra_diff = round(hra_due - hra_drw, 2)

                    if arrear_type == 'I' and not already_prorated and cur_fma_full > 0:
                        emp_fma = round(cur_fma_full * scale) if scale < 1.0 else round(cur_fma_full, 2)
                        fma_due = emp_fma if emp_fma > fma_drw else fma_drw
                    else:
                        fma_due = fma_drw
                    fma_diff = round(fma_due - fma_drw, 2)

                    b = {'due': b_due, 'drawn': b_drw, 'diff': b_diff}
                    da = {'due': da_due, 'drawn': da_drw, 'diff': da_diff}
                    hra = {'due': hra_due, 'drawn': hra_drw, 'diff': hra_diff}
                    fma = {'due': fma_due, 'drawn': fma_drw, 'diff': fma_diff}
                    gpf = {'due': gpf_drw, 'drawn': gpf_drw, 'diff': 0.0}
                    cpf = {'due': cpf_drw, 'drawn': cpf_drw, 'diff': 0.0}

                    nps_base = b_diff + da_diff
                    n_emp = round(nps_base * 0.10) if (is_nps and nps_base != 0) else 0.0
                    n_univ = round(nps_base * 0.14) if (is_nps and nps_base != 0) else 0.0
                    nps = {'due': round(nps_drw + n_emp, 2), 'drawn': nps_drw, 'diff': n_emp}
                    nps_c = {'due': 0.0, 'drawn': 0.0, 'diff': n_univ}
                else:
                    # Salary not paid in SAL_Salary_Master for this month -> clear phantom drawn/due to 0.00
                    b = {'due': 0.0, 'drawn': 0.0, 'diff': 0.0}
                    da = {'due': 0.0, 'drawn': 0.0, 'diff': 0.0}
                    hra = {'due': 0.0, 'drawn': 0.0, 'diff': 0.0}
                    fma = {'due': 0.0, 'drawn': 0.0, 'diff': 0.0}
                    gpf = {'due': 0.0, 'drawn': 0.0, 'diff': 0.0}
                    cpf = {'due': 0.0, 'drawn': 0.0, 'diff': 0.0}
                    nps = {'due': 0.0, 'drawn': 0.0, 'diff': 0.0}
                    nps_c = {'due': 0.0, 'drawn': 0.0, 'diff': 0.0}
            elif sr:
                # For already-adjusted non-zero arrears, only backfill completely blank (0/0/0) head rows losslessly
                already_prorated = (sr['m_basic'] > 0 and sr['basic'] < sr['m_basic'] - 1.0)
                scale = ratio if (sdays < mdays and not already_prorated) else 1.0
                def _sc(val):
                    return round(val * scale) if scale < 1.0 else val
                if b['due'] == 0.0 and b['drawn'] == 0.0 and b['diff'] == 0.0 and sr['basic'] > 0:
                    bv = _sc(sr['basic'])
                    b = {'due': bv, 'drawn': bv, 'diff': 0.0}
                if da['due'] == 0.0 and da['drawn'] == 0.0 and da['diff'] == 0.0 and sr['da'] > 0:
                    dv = _sc(sr['da'])
                    da = {'due': dv, 'drawn': dv, 'diff': 0.0}
                if hra['due'] == 0.0 and hra['drawn'] == 0.0 and hra['diff'] == 0.0 and sr['hra'] > 0:
                    hv = _sc(sr['hra'])
                    hra = {'due': hv, 'drawn': hv, 'diff': 0.0}
                if fma['due'] == 0.0 and fma['drawn'] == 0.0 and fma['diff'] == 0.0 and sr['fma'] > 0:
                    fv = _sc(sr['fma'])
                    fma = {'due': fv, 'drawn': fv, 'diff': 0.0}
                if gpf['due'] == 0.0 and gpf['drawn'] == 0.0 and gpf['diff'] == 0.0 and sr['gpf'] > 0:
                    gv = _sc(sr['gpf'])
                    gpf = {'due': gv, 'drawn': gv, 'diff': 0.0}
                if cpf['due'] == 0.0 and cpf['drawn'] == 0.0 and cpf['diff'] == 0.0 and sr['cpf'] > 0:
                    cv = _sc(sr['cpf'])
                    cpf = {'due': cv, 'drawn': cv, 'diff': 0.0}
                if nps['due'] == 0.0 and nps['drawn'] == 0.0 and nps['diff'] == 0.0 and sr['nps'] > 0:
                    nv = _sc(sr['nps'])
                    nps = {'due': nv, 'drawn': nv, 'diff': 0.0}

            tot_earn = round(b['diff'] + da['diff'] + hra['diff'] + fma['diff'] + re_h['diff'], 2)
            if auto_compute:
                it_v = round(tot_earn * 0.10) if tot_earn > 0 else 0.0
            tot_ded = round(gpf['diff'] + cpf['diff'] + nps['diff'] + it_v + rd_h['diff'], 2)
            net_pay = round(tot_earn - tot_ded, 2)
            item = {
                'detail_id': did,
                'month_short': HrmsPayrollModel._OLD_ARREAR_MONTH_SHORT.get(mm, str(mm)),
                'year': yy,
                'da_rate': m_da_actual,
                'hra_rate': m_hra_rate,
                'basic_due': b['due'], 'basic_drawn': b['drawn'], 'basic_diff': b['diff'],
                'da_due': da['due'], 'da_drawn': da['drawn'], 'da_diff': da['diff'],
                'hra_due': hra['due'], 'hra_drawn': hra['drawn'], 'hra_diff': hra['diff'],
                'fma_due': fma['due'], 'fma_drawn': fma['drawn'], 'fma_diff': fma['diff'],
                'rec_earn': re_h['diff'], 'tot_earn': tot_earn,
                'gpf_due': gpf['due'], 'gpf_drawn': gpf['drawn'], 'gpf_diff': gpf['diff'], 'gpf_pen_diff': gpf_c['diff'],
                'cpf_due': cpf['due'], 'cpf_drawn': cpf['drawn'], 'cpf_diff': cpf['diff'], 'cpf_pen_diff': cpf_c['diff'],
                'nps_due': nps['due'], 'nps_drawn': nps['drawn'], 'nps_diff': nps['diff'], 'nps_cont_diff': nps_c['diff'],
                'it_amt': it_v, 'rec_ded': rd_h['diff'], 'tot_ded': tot_ded, 'net_pay': net_pay,
            }
            for k in totals:
                totals[k] = round(totals[k] + float(item[k]), 2)
            rows.append(item)

        return {
            'arrear_id': aid,
            'emp_label': f"{mst['empcode']} - {mst['empname']}{pf_tag}",
            'pf_type': pf_type,
            'is_nps': is_nps,
            'rows': rows,
            'totals': totals,
        }

    @staticmethod
    def save_old_arrear_spreadsheet(arrear_id, form_data, user_id, allow_regular=False):
        aid = safe_str(arrear_id, 25)
        if not aid:
            return False, 'Please select an Employee first.'
        old_clause = "" if allow_regular else " AND arrear = 'Old'"
        mst = DB.fetch_one(
            f"SELECT pk_arrearid, ISNULL(locked, 0) AS locked, ISNULL(fk_billid, '') AS fk_billid "
            f"FROM SAL_Employee_Arrear_Mst WHERE pk_arrearid = ?{old_clause}",
            [aid],
        )
        if not mst:
            return False, 'Arrear record not found.'
        if mst.get('locked') or str(mst.get('fk_billid') or '').strip():
            return False, 'Cannot update: arrear record is already locked or billed.'

        dets = DB.fetch_all(
            "SELECT pk_detailid FROM SAL_Employee_Arrear_Details WHERE fk_arrearid = ? ORDER BY fk_yearId, fk_monthId",
            [aid],
        )
        if not dets:
            return False, 'No month-wise detail rows found for this arrear.'

        uid = safe_str(user_id, 15) or 'CO-1'
        upd_date_id = date_id_15()

        def _upsert(did, hid, drawn, due, diff):
            ex = DB.fetch_scalar(
                "SELECT COUNT(*) FROM SAL_Employee_ArrearHead_Details WHERE fk_detailid = ? AND fk_arrearid = ? AND fk_headid = ?",
                [did, aid, hid],
            )
            if ex:
                DB.execute(
                    "UPDATE SAL_Employee_ArrearHead_Details SET drawnamt=?, dueamt=?, actual_amount=?, paid_amount=?, fk_updDateID=? "
                    "WHERE fk_detailid=? AND fk_arrearid=? AND fk_headid=?",
                    [drawn, due, diff, diff, upd_date_id, did, aid, hid],
                )
            else:
                DB.execute(
                    "INSERT INTO SAL_Employee_ArrearHead_Details (fk_detailid, fk_arrearid, fk_headid, actual_amount, paid_amount, fk_updDateID, dueamt, drawnamt) "
                    "VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                    [did, aid, hid, diff, diff, upd_date_id, due, drawn],
                )

        grand_net = 0.0
        for d in dets:
            did = d['pk_detailid']
            b_due = round(safe_float(form_data.get(f'basic_due_{did}'), 0.0), 2)
            b_drw = round(safe_float(form_data.get(f'basic_drawn_{did}'), 0.0), 2)
            b_dif = round(safe_float(form_data.get(f'basic_diff_{did}'), b_due - b_drw), 2)

            da_due = round(safe_float(form_data.get(f'da_due_{did}'), 0.0), 2)
            da_drw = round(safe_float(form_data.get(f'da_drawn_{did}'), 0.0), 2)
            da_dif = round(safe_float(form_data.get(f'da_diff_{did}'), da_due - da_drw), 2)

            hra_due = round(safe_float(form_data.get(f'hra_due_{did}'), 0.0), 2)
            hra_drw = round(safe_float(form_data.get(f'hra_drawn_{did}'), 0.0), 2)
            hra_dif = round(safe_float(form_data.get(f'hra_diff_{did}'), hra_due - hra_drw), 2)

            fma_due = round(safe_float(form_data.get(f'fma_due_{did}'), 0.0), 2)
            fma_drw = round(safe_float(form_data.get(f'fma_drawn_{did}'), 0.0), 2)
            fma_dif = round(safe_float(form_data.get(f'fma_diff_{did}'), fma_due - fma_drw), 2)

            rec_e = round(safe_float(form_data.get(f'rec_earn_{did}'), 0.0), 2)

            gpf_due = round(safe_float(form_data.get(f'gpf_due_{did}'), 0.0), 2)
            gpf_drw = round(safe_float(form_data.get(f'gpf_drawn_{did}'), 0.0), 2)
            gpf_dif = round(safe_float(form_data.get(f'gpf_diff_{did}'), gpf_due - gpf_drw), 2)
            gpf_pen = round(safe_float(form_data.get(f'gpf_pen_diff_{did}'), 0.0), 2)

            cpf_due = round(safe_float(form_data.get(f'cpf_due_{did}'), 0.0), 2)
            cpf_drw = round(safe_float(form_data.get(f'cpf_drawn_{did}'), 0.0), 2)
            cpf_dif = round(safe_float(form_data.get(f'cpf_diff_{did}'), cpf_due - cpf_drw), 2)
            cpf_pen = round(safe_float(form_data.get(f'cpf_pen_diff_{did}'), 0.0), 2)

            nps_due = round(safe_float(form_data.get(f'nps_due_{did}'), 0.0), 2)
            nps_drw = round(safe_float(form_data.get(f'nps_drawn_{did}'), 0.0), 2)
            nps_dif = round(safe_float(form_data.get(f'nps_diff_{did}'), nps_due - nps_drw), 2)
            nps_cnt = round(safe_float(form_data.get(f'nps_cont_diff_{did}'), 0.0), 2)

            it_v = round(safe_float(form_data.get(f'it_amt_{did}'), 0.0), 2)
            rec_d = round(safe_float(form_data.get(f'rec_ded_{did}'), 0.0), 2)

            calc_earn = round(b_dif + da_dif + hra_dif + fma_dif + rec_e, 2)
            calc_ded = round(gpf_dif + cpf_dif + nps_dif + it_v + rec_d, 2)
            tot_earn = round(safe_float(form_data.get(f'tot_earn_{did}'), calc_earn), 2) if f'tot_earn_{did}' in form_data else calc_earn
            tot_ded = round(safe_float(form_data.get(f'tot_ded_{did}'), calc_ded), 2) if f'tot_ded_{did}' in form_data else calc_ded
            calc_net = round(tot_earn - tot_ded, 2)
            net_pay = round(safe_float(form_data.get(f'net_pay_{did}'), calc_net), 2) if f'net_pay_{did}' in form_data else calc_net
            grand_net = round(grand_net + net_pay, 2)

            _upsert(did, 1, b_drw, b_due, b_dif)
            _upsert(did, 3, da_drw, da_due, da_dif)
            _upsert(did, 4, hra_drw, hra_due, hra_dif)
            _upsert(did, 77, fma_drw, fma_due, fma_dif)
            _upsert(did, 117, 0.0, 0.0, rec_e)
            _upsert(did, 89, gpf_drw, gpf_due, gpf_dif)
            _upsert(did, 149, 0.0, 0.0, gpf_pen)
            _upsert(did, 93, cpf_drw, cpf_due, cpf_dif)
            _upsert(did, 114, 0.0, 0.0, cpf_pen)
            _upsert(did, 107, nps_drw, nps_due, nps_dif)
            _upsert(did, 106, 0.0, 0.0, nps_cnt)
            _upsert(did, 116, 0.0, 0.0, rec_d)

            nps_gross = round(b_dif + da_dif, 2) if (nps_dif != 0.0 or nps_cnt != 0.0) else 0.0
            DB.execute(
                """
                UPDATE SAL_Employee_Arrear_Details
                SET RateGross = ?, GrossTotal = ?, TotalDeductions = ?, IT = ?,
                    NetPay = ?, NetPayWithPL = ?, NPSGross = ?, TotNPS = ?,
                    BasicDrawn = ?, BasicToBeDrawn = ?, DADrawn = ?, DAToBeDrawn = ?
                WHERE pk_detailid = ? AND fk_arrearid = ?
                """,
                [tot_earn, tot_earn, tot_ded, it_v, net_pay, net_pay, nps_gross, nps_dif, b_drw, b_due, da_drw, da_due, did, aid],
            )

        # Re-aggregate SAL_Employee_ArrearHead_Mst
        agg_h = DB.fetch_all(
            "SELECT fk_headid, SUM(ISNULL(actual_amount, 0)) AS sa, SUM(ISNULL(paid_amount, 0)) AS sp "
            "FROM SAL_Employee_ArrearHead_Details WHERE fk_arrearid = ? GROUP BY fk_headid",
            [aid],
        )
        for ah in agg_h:
            hid = int(ah['fk_headid'])
            ex = DB.fetch_scalar("SELECT COUNT(*) FROM SAL_Employee_ArrearHead_Mst WHERE fk_arrearid = ? AND fk_headid = ?", [aid, hid])
            if ex:
                DB.execute(
                    "UPDATE SAL_Employee_ArrearHead_Mst SET actual_amount=?, paid_amount=?, fk_updDateID=? WHERE fk_arrearid=? AND fk_headid=?",
                    [ah['sa'], ah['sp'], upd_date_id, aid, hid],
                )
            else:
                DB.execute(
                    "INSERT INTO SAL_Employee_ArrearHead_Mst (fk_arrearid, fk_headid, actual_amount, paid_amount, fk_updDateID) VALUES (?, ?, ?, ?, ?)",
                    [aid, hid, ah['sa'], ah['sp'], upd_date_id],
                )

        # Re-aggregate SAL_Employee_Arrear_Mst
        agg_m = DB.fetch_one(
            "SELECT SUM(ISNULL(GrossTotal, 0)) AS g, SUM(ISNULL(TotalDeductions, 0)) AS d, "
            "SUM(ISNULL(IT, 0)) AS it, SUM(ISNULL(NetPay, 0)) AS n, "
            "SUM(ISNULL(NPSGross, 0)) AS nps_gross, SUM(ISNULL(TotNPS, 0)) AS nps "
            "FROM SAL_Employee_Arrear_Details WHERE fk_arrearid = ?",
            [aid],
        )
        DB.execute(
            """
            UPDATE SAL_Employee_Arrear_Mst
            SET RateGross=?, GrossTotal=?, TotalDeductions=?, IT=?, NetPay=?, NetPayWithPL=?, NPSGross=?, TotNPS=?,
                fk_updUserID=?, fk_updDateID=?
            WHERE pk_arrearid = ?
            """,
            [
                agg_m['g'] or 0, agg_m['g'] or 0, agg_m['d'] or 0, agg_m['it'] or 0,
                agg_m['n'] or 0, agg_m['n'] or 0, agg_m['nps_gross'] or 0, agg_m['nps'] or 0,
                uid, upd_date_id, aid,
            ],
        )
        label = 'Arrear' if allow_regular else 'Old arrear'
        return True, f'{label} details updated successfully (Total Net Pay: {grand_net:.2f}).'

    # ==========================================================================
    # EMPLOYEE REMUNERATION BILL (Live: SAL_Remuneration_Bill.aspx?Mwpid=5250)
    # ==========================================================================
    _REMUN_BILL_TYPES = [
        {'id': 34, 'name': 'Sewer Allowance', 'alias': 'SEA'},
        {'id': 37, 'name': 'Sewer Allowance Arrear', 'alias': 'SAA'},
        {'id': 39, 'name': 'Remuneration Bill', 'alias': 'REM'},
        {'id': 41, 'name': 'Honorarium Bill', 'alias': 'HON'},
    ]

    @staticmethod
    def get_remuneration_lookups(filters):
        bddo = safe_str(filters.get('budget_ddo_id'), 25)
        sub_dept = safe_str(filters.get('sub_dept_id'), 25)
        fid = safe_str(filters.get('fund_id'), 25)
        cid = safe_str(filters.get('controlling_id'), 25)
        bill_ddo = safe_str(filters.get('bill_ddo_id'), 25)
        emp_dept = safe_str(filters.get('emp_dept_id'), 25)
        return {
            'budget_ddos': HrmsPayrollModel.get_ddos_by_controlling(''),
            'sub_departments': HrmsPayrollModel.get_budget_sub_departments(bddo) if bddo else DB.fetch_all(
                "SELECT Pk_SectorId AS id, Description AS name FROM BMS_Sector_Mst ORDER BY Description"
            ),
            'fund_types': DB.fetch_all("SELECT pk_fundid AS id, fundtype AS name FROM fundtype_master ORDER BY OrderNo, fundtype"),
            'schemes': HrmsPayrollModel.get_budget_schemes(bddo, sub_dept, fid) if (bddo and fid) else (
                HrmsPayrollModel.get_scheme_codes(fid, '') if fid else []
            ),
            'controlling_offices': DB.fetch_all("SELECT pk_Controllid AS id, description AS name FROM Sal_ControllingOffice_Mst ORDER BY description"),
            'bill_ddos': HrmsPayrollModel.get_ddos_by_controlling(cid) if cid else [],
            'bill_types': HrmsPayrollModel._REMUN_BILL_TYPES,
            'emp_departments': HrmsPayrollModel.get_depts_by_ddo(bill_ddo) if bill_ddo else DB.fetch_all(
                "SELECT pk_deptid AS id, description AS name FROM Department_Mst ORDER BY description"
            ),
            'sections': HrmsPayrollModel.get_sections_by_dept(emp_dept) if emp_dept else [],
            'months': DB.fetch_all("SELECT pk_MonthId AS id, UPPER(descriptiion) AS name FROM Month_Mst ORDER BY pk_MonthId"),
            'years': DB.fetch_all("SELECT pk_yearID AS id, description AS name FROM Year_Mst ORDER BY pk_yearID DESC"),
            'fin_years': DB.fetch_all(
                "SELECT pk_finid AS id, CONVERT(VARCHAR(4), YEAR(date1)) + ' -- ' + CONVERT(VARCHAR(4), YEAR(date2)) AS name, active "
                "FROM SAL_Financial_Year ORDER BY date1 ASC"
            ),
        }

    @staticmethod
    def search_remuneration_employees(filters):
        cid = safe_str(filters.get('controlling_id'), 25)
        bill_ddo = safe_str(filters.get('bill_ddo_id'), 25)
        if not (cid or bill_ddo or safe_str(filters.get('emp_code'), 25) or safe_str(filters.get('emp_name'), 100)):
            return []
        sql = """
            SELECT E.pk_empid,
                   ISNULL(NULLIF(LTRIM(RTRIM(E.manualempcode)), ''), E.empcode) AS empcode,
                   ISNULL(E.empname, '') AS empname,
                   ISNULL(DP.description, '') AS department
            FROM SAL_Employee_Mst E
            LEFT JOIN Department_Mst DP ON E.fk_deptid = DP.pk_deptid
            WHERE ISNULL(E.employeeleftstatus, 'N') = 'N'
        """
        params = []
        if cid:
            sql += " AND E.fk_controllingid = ?"
            params.append(cid)
        if bill_ddo:
            sql += " AND E.fk_ddoid = ?"
            params.append(bill_ddo)
        emp_dept = safe_str(filters.get('emp_dept_id'), 25)
        if emp_dept:
            sql += " AND E.fk_deptid = ?"
            params.append(emp_dept)
        sec_id = safe_str(filters.get('section_id'), 25)
        if sec_id:
            sql += " AND E.fk_sectionid = ?"
            params.append(sec_id)
        emp_code = safe_str(filters.get('emp_code'), 50)
        if emp_code:
            sql += " AND (E.empcode LIKE ? OR E.manualempcode LIKE ?)"
            params.extend([f"%{emp_code}%", f"%{emp_code}%"])
        emp_name = safe_str(filters.get('emp_name'), 120)
        if emp_name:
            sql += " AND E.empname LIKE ?"
            params.append(f"%{emp_name}%")
        sql += " ORDER BY ISNULL(E.manualempcode, E.empcode), E.empname"
        return DB.fetch_all(sql, params)

    @staticmethod
    def save_remuneration_bill(filters, emp_rows_input, user_id):
        bddo = safe_str(filters.get('budget_ddo_id'), 25)
        sub_dept = safe_str(filters.get('sub_dept_id'), 25)
        fid = safe_str(filters.get('fund_id'), 25)
        scheme_id = safe_str(filters.get('scheme_id'), 25)
        cid = safe_str(filters.get('controlling_id'), 25)
        bill_ddo = safe_str(filters.get('bill_ddo_id'), 25)
        bill_type = safe_int(filters.get('bill_type_id'), 0)
        month = safe_int(filters.get('month'), 0)
        year = safe_int(filters.get('year'), 0)
        pmonth = safe_int(filters.get('paid_month'), 0) or month
        pyear = safe_int(filters.get('paid_year'), 0) or year
        bill_date_iso = safe_date_iso(filters.get('bill_date'))

        if not (bddo and sub_dept and fid and scheme_id and cid and bill_ddo and bill_type in (34, 37, 39, 41)
                and 1 <= month <= 12 and year > 0 and bill_date_iso):
            return False, None, 'All mandatory (*) fields are required to save a Remuneration Bill.'

        valid_entries = []
        for entry in (emp_rows_input or []):
            eid = safe_str(entry.get('emp_id'), 25)
            amt = round(safe_float(entry.get('amount'), 0.0), 2)
            if eid and amt > 0:
                valid_entries.append((eid, amt))
        if not valid_entries:
            return False, None, 'Please check at least one employee with Amount > 0.'

        bt_map = {b['id']: b['alias'] for b in HrmsPayrollModel._REMUN_BILL_TYPES}
        bt_alias = bt_map.get(bill_type, 'REM')
        fund_name = safe_str(DB.fetch_scalar("SELECT fundtype FROM fundtype_master WHERE pk_fundid = ?", [fid]) or 'Fund', 40)
        fund_tag = fund_name[:4] if len(fund_name) > 4 else fund_name
        head_code = safe_str(DB.fetch_scalar("SELECT Headcode FROM Acct_HeadCode WHERE pk_anc = ?", [safe_int(scheme_id, 0)]) or scheme_id, 30)
        ctrl_row = DB.fetch_one("SELECT description, Alias FROM Sal_ControllingOffice_Mst WHERE pk_Controllid = ?", [cid]) or {}
        ctrl_alias = safe_str(ctrl_row.get('Alias'), 15) or 'HAU'

        prefix = f"{month}-{year}-[{fund_tag}]-{{{head_code}}}-{{{ctrl_alias}}}-{bt_alias}-"
        auto_bill_no = HrmsPayrollModel._next_bill_seq_no('Acct_Remuneration_Bill_Master', 'AutogenerateBillNo', prefix)

        bill_id = next_prefixed_id('Acct_Remuneration_Bill_Master', 'Pk_BillId', 'CO-')
        next_sno = int(DB.fetch_scalar("SELECT ISNULL(MAX(SNo), 0) FROM Acct_Remuneration_Bill_Master") or 0) + 1
        fin_id = HrmsPayrollModel._resolve_fin_id_for_month(pmonth, pyear)
        uid = safe_str(user_id, 15) or 'CO-1'
        loc_id = DB.fetch_scalar("SELECT TOP 1 fk_locid FROM DDO_Loc_Mapping WHERE fk_ddoid = ?", [bill_ddo]) or ''

        gross_total = 0.0
        tax_total = 0.0
        child_rows = []
        for eid, amt in valid_entries:
            emp = DB.fetch_one(
                "SELECT pk_empid, ISNULL(empname, '') AS empname, fk_bankid, bankaccountno FROM SAL_Employee_Mst WHERE pk_empid = ?",
                [eid],
            )
            if not emp:
                continue
            tds = round(amt * 0.10, 2)
            gross_total = round(gross_total + amt, 2)
            tax_total = round(tax_total + tds, 2)
            child_rows.append((emp, amt, tds))

        if not child_rows:
            return False, None, 'No valid employees found for selected rows.'

        net_total = round(gross_total - tax_total, 2)
        DB.execute(
            """
            INSERT INTO Acct_Remuneration_Bill_Master (
                Pk_BillId, Fk_BillTypeId, SNo, fk_bg_dpt_id, fk_sectroid, fk_fundid, fk_anc,
                Fk_ddoId, fk_locid, ManualBillNo, BillDate, CreateBillDate,
                BillAmount, TaxTotal, Fk_InsUserId, Fk_UpdUserId, AutogenerateBillNo,
                GrossBillAmount, fk_monthid, fk_yearid, fk_pmonthid, fk_pyearid,
                lock, fk_Controllid, fk_finid, fk_deptid, fk_sectionid, is_reject
            ) VALUES (
                ?, ?, ?, ?, ?, ?, ?,
                ?, ?, ?, ?, GETDATE(),
                ?, ?, ?, ?, ?,
                ?, ?, ?, ?, ?,
                0, ?, ?, ?, ?, 0
            )
            """,
            [
                bill_id, bill_type, next_sno, bddo, sub_dept, fid, scheme_id,
                bill_ddo, loc_id, auto_bill_no, bill_date_iso,
                net_total, tax_total, uid, uid, auto_bill_no,
                gross_total, month, year, pmonth, pyear,
                cid, fin_id, safe_str(filters.get('emp_dept_id'), 15) or None,
                safe_str(filters.get('section_id'), 15) or None,
            ],
        )
        for emp, amt, tds in child_rows:
            DB.execute(
                """
                INSERT INTO Acct_Bill_FVC_Detail (
                    fk_billid, fk_billtypeid, description, Amount, Tax, fk_empid, partybillno,
                    EmpID, fk_monthid, fk_yearid, fk_bankid, bankaccno
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                [
                    bill_id, bill_type, emp['empname'], amt, tds, emp['pk_empid'], auto_bill_no,
                    emp['pk_empid'], month, year, emp.get('fk_bankid'), emp.get('bankaccountno'),
                ],
            )
        return True, bill_id, f'Remuneration Bill {auto_bill_no} saved successfully (Gross: {gross_total:.2f}, Tax: {tax_total:.2f}, Net: {net_total:.2f}).'

    @staticmethod
    def search_remuneration_bills(sfilters):
        bt = safe_int(sfilters.get('s_bill_type_id'), 0)
        fin = safe_str(sfilters.get('s_fin_id'), 25)
        fdt = safe_date_iso(sfilters.get('s_from_date'))
        tdt = safe_date_iso(sfilters.get('s_to_date'))
        sql = """
            SELECT B.Pk_BillId AS id, ISNULL(B.AutogenerateBillNo, B.ManualBillNo) AS bill_no,
                   ISNULL(BT.Billtype, CAST(B.Fk_BillTypeId AS VARCHAR(20))) AS bill_type,
                   CASE WHEN B.BillDate IS NOT NULL THEN CONVERT(VARCHAR(10), B.BillDate, 103) ELSE '' END AS bill_date,
                   ISNULL(DDO.Description, '') AS ddo_name,
                   CAST(ISNULL(B.GrossBillAmount, 0) AS FLOAT) AS gross_amt,
                   CAST(ISNULL(B.TaxTotal, 0) AS FLOAT) AS tax_amt,
                   CAST(ISNULL(B.BillAmount, 0) AS FLOAT) AS net_amt,
                   ISNULL(B.lock, 0) AS locked,
                   (SELECT COUNT(*) FROM Acct_Bill_FVC_Detail D WHERE D.fk_billid = B.Pk_BillId) AS emp_cnt
            FROM Acct_Remuneration_Bill_Master B
            LEFT JOIN Acct_BillType_Mst BT ON B.Fk_BillTypeId = BT.pk_billTypeId
            LEFT JOIN DDO_Mst DDO ON B.Fk_ddoId = DDO.pk_ddoid
            WHERE 1=1
        """
        params = []
        if bt > 0:
            sql += " AND B.Fk_BillTypeId = ?"
            params.append(bt)
        if fin:
            sql += " AND B.fk_finid = ?"
            params.append(fin)
        if fdt:
            sql += " AND B.BillDate >= ?"
            params.append(fdt)
        if tdt:
            sql += " AND B.BillDate <= ?"
            params.append(tdt)
        sql += " ORDER BY B.CreateBillDate DESC, B.SNo DESC"
        return DB.fetch_all(sql, params)

    @staticmethod
    def delete_remuneration_bill(bill_id):
        bid = safe_str(bill_id, 25)
        if not bid:
            return False, 'Invalid Bill ID.'
        row = DB.fetch_one("SELECT Pk_BillId, AutogenerateBillNo, ISNULL(lock, 0) AS locked FROM Acct_Remuneration_Bill_Master WHERE Pk_BillId = ?", [bid])
        if not row:
            return False, 'Remuneration bill not found.'
        if row.get('locked'):
            return False, f"Cannot delete: Bill {row.get('AutogenerateBillNo')} is locked."
        mapped = int(DB.fetch_scalar("SELECT COUNT(*) FROM Acct_BillSalaryID_Mapping WHERE fk_rembillid = ?", [bid]) or 0)
        if mapped > 0:
            return False, f"Cannot delete: Bill {row.get('AutogenerateBillNo')} is already mapped to accounts."
        DB.execute("DELETE FROM Acct_Bill_FVC_Detail WHERE fk_billid = ?", [bid])
        DB.execute("DELETE FROM Acct_Remuneration_Bill_Master WHERE Pk_BillId = ?", [bid])
        return True, f"Remuneration Bill {row.get('AutogenerateBillNo')} deleted successfully."

    # ==========================================================================
    # GRATUITY BILL & GRATUITY ARREAR BILL (Live: Sal_Graduity_Bill.aspx & Sal_Gratuity_LeaveEncashment_Arrear.aspx)
    # ==========================================================================
    @staticmethod
    def get_gratuity_lookups(filters, is_arrear=False):
        bddo = safe_str(filters.get('budget_ddo_id'), 25)
        sub_dept = safe_str(filters.get('sub_dept_id'), 25)
        fid = safe_str(filters.get('fund_id'), 25)
        cid = safe_str(filters.get('controlling_id'), 25)
        bill_type_id = 32 if is_arrear else 25
        fin_id = HrmsPayrollModel.get_active_fin_id()
        fy_name = DB.fetch_scalar(
            "SELECT CONVERT(VARCHAR(4), YEAR(date1)) + '-' + CONVERT(VARCHAR(4), YEAR(date2)) FROM SAL_Financial_Year WHERE pk_finid = ?",
            [fin_id],
        ) or '2026-2027'
        return {
            'fy_name': fy_name,
            'fin_id': fin_id,
            'rejected_bills': DB.fetch_all(
                "SELECT Pk_BillId AS id, ISNULL(AutogenerateBillNo, ManualBillNo) + ' | ' + ISNULL(ManualBillNo, '') AS name "
                "FROM Acct_Bill_Master WHERE Fk_BillTypeId = ? AND ISNULL(IsReject, 0) = 1 ORDER BY CreateBillDate DESC",
                [bill_type_id],
            ),
            'ddos': HrmsPayrollModel.get_ddos_by_controlling(''),
            'sub_departments': HrmsPayrollModel.get_budget_sub_departments(bddo) if bddo else DB.fetch_all(
                "SELECT Pk_SectorId AS id, Description AS name FROM BMS_Sector_Mst ORDER BY Description"
            ),
            'fund_types': DB.fetch_all("SELECT pk_fundid AS id, fundtype AS name FROM fundtype_master ORDER BY OrderNo, fundtype"),
            'schemes': HrmsPayrollModel.get_budget_schemes(bddo, sub_dept, fid) if (bddo and fid) else (
                HrmsPayrollModel.get_scheme_codes(fid, '') if fid else []
            ),
            'soes': DB.fetch_all("SELECT Pk_BudgetHeadId AS id, LTRIM(RTRIM(Description)) AS name FROM BMS_BudgetHead_Mst WHERE ISNULL(LTRIM(RTRIM(Description)), '') <> '' ORDER BY Description ASC"),
            'controlling_offices': DB.fetch_all("SELECT pk_Controllid AS id, description AS name FROM Sal_ControllingOffice_Mst ORDER BY description"),
            'emp_ddos': HrmsPayrollModel.get_ddos_by_controlling(cid) if cid else [],
            'departments': DB.fetch_all("SELECT pk_deptid AS id, description AS name FROM Department_Mst ORDER BY description"),
            'designations': DB.fetch_all("SELECT pk_desgid AS id, designation AS name FROM SAL_Designation_Mst ORDER BY designation"),
        }

    @staticmethod
    def search_gratuity_employees(filters, is_arrear=False):
        cid = safe_str(filters.get('controlling_id'), 25)
        emp_code = safe_str(filters.get('emp_code'), 50)
        emp_name = safe_str(filters.get('emp_name'), 120)
        ddo_id = safe_str(filters.get('emp_ddo_id'), 25)
        dept_id = safe_str(filters.get('dept_id'), 25)
        desig_id = safe_str(filters.get('desig_id'), 25)
        if not (cid or emp_code or emp_name or ddo_id or dept_id or desig_id):
            return []

        if is_arrear:
            sql = """
                SELECT TOP 80 E.pk_empid,
                       ISNULL(E.empcode, '') AS empcode,
                       ISNULL(NULLIF(LTRIM(RTRIM(E.manualempcode)), ''), E.empcode) AS manualempcode,
                       ISNULL(E.empname, '') AS empname,
                       ISNULL(DS.designation, '') AS designation,
                       ISNULL(DP.description, '') AS department,
                       ISNULL(NULLIF(LTRIM(RTRIM(P.bankacno)), ''), ISNULL(E.bankaccountno, '')) AS account_no,
                       '' AS ifsc,
                       ISNULL(BK.bankname, '') AS branch_name,
                       CAST(ISNULL(PR.newgratuity, ISNULL(P.gratuity, 0)) AS FLOAT) AS tobe_paid,
                       CAST(ISNULL(PR.gratuity, ISNULL(P.Agratuity, 0)) AS FLOAT) AS already_paid,
                       CAST(ISNULL(PR.newgratuity, ISNULL(P.gratuity, 0)) - ISNULL(PR.gratuity, ISNULL(P.Agratuity, 0)) AS FLOAT) AS diff_amt
                FROM SAL_Employee_Mst E
                INNER JOIN PEN_Employee_Mst P ON P.fk_empid = E.pk_empid
                OUTER APPLY (
                    SELECT TOP 1 D.gratuity, D.newgratuity
                    FROM Pen_EmpPromotion_detail D
                    WHERE D.fk_penempid = P.pk_penempid
                    ORDER BY D.pk_penpromid DESC
                ) PR
                LEFT JOIN SAL_Designation_Mst DS ON E.fk_desgid = DS.pk_desgid
                LEFT JOIN Department_Mst DP ON E.fk_deptid = DP.pk_deptid
                LEFT JOIN SAL_Bank_Mst BK ON ISNULL(P.fk_bankid, E.fk_bankid) = BK.pk_bankid
                WHERE 1=1
            """
        else:
            sql = """
                SELECT TOP 80 E.pk_empid,
                       ISNULL(E.empcode, '') AS empcode,
                       ISNULL(NULLIF(LTRIM(RTRIM(E.manualempcode)), ''), E.empcode) AS manualempcode,
                       ISNULL(E.empname, '') AS empname,
                       ISNULL(DS.designation, '') AS designation,
                       ISNULL(DP.description, '') AS department,
                       CAST(ISNULL(NULLIF(P.gratuity, 0), ISNULL(P.DthGratuty, 0)) AS FLOAT) AS gratuity_amt
                FROM SAL_Employee_Mst E
                LEFT JOIN PEN_Employee_Mst P ON P.fk_empid = E.pk_empid
                LEFT JOIN SAL_Designation_Mst DS ON E.fk_desgid = DS.pk_desgid
                LEFT JOIN Department_Mst DP ON E.fk_deptid = DP.pk_deptid
                WHERE (P.pk_penempid IS NOT NULL OR ISNULL(E.employeeleftstatus, 'N') = 'Y')
            """
        params = []
        if cid:
            sql += " AND E.fk_controllingid = ?"
            params.append(cid)
        if ddo_id:
            sql += " AND E.fk_ddoid = ?"
            params.append(ddo_id)
        if dept_id:
            sql += " AND E.fk_deptid = ?"
            params.append(dept_id)
        if desig_id:
            sql += " AND E.fk_desgid = ?"
            params.append(desig_id)
        if emp_code:
            sql += " AND (E.empcode LIKE ? OR E.manualempcode LIKE ?)"
            params.extend([f"%{emp_code}%", f"%{emp_code}%"])
        if emp_name:
            sql += " AND E.empname LIKE ?"
            params.append(f"%{emp_name}%")
        sql += " ORDER BY E.empname"
        return DB.fetch_all(sql, params)


    @staticmethod
    def save_gratuity_bill(form_data, user_id, is_arrear=False):
        pk_bill_id = safe_str(form_data.get('edit_bill_id'), 25)
        bddo = safe_str(form_data.get('budget_ddo_id'), 25)
        sub_dept = safe_int(form_data.get('sub_dept_id'), 0)
        fid = safe_str(form_data.get('fund_id'), 25)
        scheme_id = safe_int(form_data.get('scheme_id'), 0)
        soe_id = safe_int(form_data.get('soe_id'), 0)
        bill_date_iso = safe_date_iso(form_data.get('bill_date'))
        manual_bill_no = safe_str(form_data.get('manual_bill_no'), 150)
        sanction_by = safe_str(form_data.get('sanction_by'), 200)
        vide_date_iso = safe_date_iso(form_data.get('vide_date')) or None
        vide_no = safe_str(form_data.get('vide_no'), 50)
        sub_voucher = safe_str(form_data.get('sub_voucher_no'), 50)
        in_favour = safe_str(form_data.get('in_favour_of'), 250)
        bill_ddo = safe_str(form_data.get('bill_ddo_id'), 25) or bddo
        remarks = safe_str(form_data.get('remarks'), 250)
        is_submit = 1 if form_data.get('is_submit') in ('1', 'on', 'Y', True) else 0
        reissue_id = safe_str(form_data.get('reissue_bill_id'), 25) or None
        ctrl_id = safe_str(form_data.get('controlling_id'), 25)

        if not (bddo and sub_dept > 0 and fid and scheme_id > 0 and soe_id > 0 and bill_date_iso and sanction_by and in_favour):
            return False, None, 'All mandatory (*) fields (Budget Dept, Sub-Dept, Fund Type, Scheme, SOE, Bill Date, Sanction Accorded By, In Favour Of) are required.'

        sel_eids = form_data.getlist('sel_emp_id') if hasattr(form_data, 'getlist') else (form_data.get('sel_emp_id') or [])
        sel_amts = form_data.getlist('sel_emp_amt') if hasattr(form_data, 'getlist') else (form_data.get('sel_emp_amt') or [])
        sel_tobe = form_data.getlist('sel_emp_tobe') if hasattr(form_data, 'getlist') else (form_data.get('sel_emp_tobe') or [])
        sel_alrd = form_data.getlist('sel_emp_already') if hasattr(form_data, 'getlist') else (form_data.get('sel_emp_already') or [])

        emp_items = []
        gross_amt = 0.0
        for idx, eid in enumerate(sel_eids):
            ceid = safe_str(eid, 25)
            if not ceid:
                continue
            amt = round(safe_float(sel_amts[idx] if idx < len(sel_amts) else 0, 0.0), 2)
            tobe = round(safe_float(sel_tobe[idx] if idx < len(sel_tobe) else 0, 0.0), 2) if is_arrear else None
            alrd = round(safe_float(sel_alrd[idx] if idx < len(sel_alrd) else 0, 0.0), 2) if is_arrear else None
            gross_amt = round(gross_amt + amt, 2)
            emp_items.append((ceid, amt, alrd, tobe))

        if not emp_items:
            return False, None, 'Please select at least one employee for the Gratuity Bill.'

        rec_eids = form_data.getlist('rec_emp_id') if hasattr(form_data, 'getlist') else []
        rec_amts = form_data.getlist('rec_amt') if hasattr(form_data, 'getlist') else []
        rec_depts = form_data.getlist('rec_dept_id') if hasattr(form_data, 'getlist') else []
        rec_rems = form_data.getlist('rec_remarks') if hasattr(form_data, 'getlist') else []
        rec_items = []
        rec_total = 0.0
        for idx, reid in enumerate(rec_eids):
            ramt = round(safe_float(rec_amts[idx] if idx < len(rec_amts) else 0, 0.0), 2)
            rdept = safe_str(rec_depts[idx] if idx < len(rec_depts) else '', 15) or None
            rrem = safe_str(rec_rems[idx] if idx < len(rec_rems) else '', 255)
            if ramt > 0:
                rec_total = round(rec_total + ramt, 2)
                rec_items.append((safe_str(reid, 15) or emp_items[0][0], ramt, rdept, rrem))

        net_amt = round(gross_amt - rec_total, 2)
        bill_type_id = 32 if is_arrear else 25
        dt_obj = datetime.strptime(bill_date_iso, '%Y-%m-%d')
        b_month, b_year = dt_obj.month, dt_obj.year
        fin_id = HrmsPayrollModel._resolve_fin_id_for_month(b_month, b_year)
        uid = safe_str(user_id, 15) or 'CO-1'
        did = date_id_15()
        loc_id = DB.fetch_scalar("SELECT TOP 1 fk_locid FROM DDO_Loc_Mapping WHERE fk_ddoid = ?", [bill_ddo]) or ''

        if pk_bill_id:
            existing = DB.fetch_one("SELECT Pk_BillId, ISNULL(IsBillSubmit, 0) AS submitted, AutogenerateBillNo FROM Acct_Bill_Master WHERE Pk_BillId = ?", [pk_bill_id])
            if not existing:
                return False, None, 'Bill not found.'
            if existing.get('submitted'):
                return False, None, 'Cannot modify a submitted bill. Click Undo Submit Bill first.'
            DB.execute(
                """
                UPDATE Acct_Bill_Master
                SET Fk_FundId=?, Fk_Anc=?, Fk_SectorId=?, Fk_ddoId=?, Fk_BudgetHeadId=?,
                    Remarks=?, ManualVoucherNo=?, ManualBillNo=?, BillDate=?,
                    BillAmount=?, GrossBillAmount=?, Fk_UpdUserId=?, ModifiedTime=GETDATE(), fk_updDateID=?,
                    IsBillSubmit=?, AccordedBy=?, VideDate=?, VideNo=?, InFavourOf=?, fk_APPDDOID=?
                WHERE Pk_BillId=?
                """,
                [
                    fid, scheme_id, sub_dept, bddo, soe_id,
                    remarks, sub_voucher, manual_bill_no or existing['AutogenerateBillNo'], bill_date_iso,
                    net_amt, gross_amt, uid, did,
                    is_submit, sanction_by, vide_date_iso, vide_no, in_favour, bill_ddo,
                    pk_bill_id,
                ],
            )
            DB.execute("DELETE FROM SAL_Gratuity_bill_dtl WHERE fk_BillId = ?", [pk_bill_id])
            DB.execute("DELETE FROM SAL_Gratuity_Recovery_dtl WHERE fk_billid = ?", [pk_bill_id])
            bill_id = pk_bill_id
            auto_no = existing['AutogenerateBillNo']
        else:
            fund_name = safe_str(DB.fetch_scalar("SELECT fundtype FROM fundtype_master WHERE pk_fundid = ?", [fid]) or 'Plan', 20).replace(' ', '')
            head_code = safe_str(DB.fetch_scalar("SELECT Headcode FROM Acct_HeadCode WHERE pk_anc = ?", [scheme_id]) or str(scheme_id), 20)
            if not ctrl_id:
                ctrl_id = DB.fetch_scalar("SELECT fk_Controllid FROM DDO_Mst WHERE pk_ddoid = ?", [bill_ddo]) or ''
            alias = safe_str(DB.fetch_scalar("SELECT Alias FROM Sal_ControllingOffice_Mst WHERE pk_Controllid = ?", [ctrl_id]) or 'COMP', 15)
            suffix = 'GRA-AR' if is_arrear else 'GRA'
            prefix = f"{b_month}-{b_year}-{fund_name}{head_code}-{alias}-{suffix}-"
            auto_no = HrmsPayrollModel._next_bill_seq_no('Acct_Bill_Master', 'AutogenerateBillNo', prefix)
            if not manual_bill_no:
                manual_bill_no = auto_no

            bill_id = next_prefixed_id('Acct_Bill_Master', 'Pk_BillId', 'CO-')
            DB.execute(
                """
                INSERT INTO Acct_Bill_Master (
                    Pk_BillId, Fk_BillTypeId, Fk_FundId, Fk_Anc, fk_locid, Fk_FinId,
                    Fk_SectorId, Fk_ddoId, Fk_BudgetHeadId, Remarks, ManualVoucherNo, ManualBillNo,
                    BillDate, CreateBillDate, BillAmount, TaxTotal, Fk_InsUserId, Fk_UpdUserId,
                    CreatedTime, ModifiedTime, AutogenerateBillNo, IsSenttoAcc, fk_insDateID, fk_updDateID,
                    GrossBillAmount, IsBillSubmit, IsFinalApproved, IsReject, PER_Adjustment_Status,
                    Fk_MonthId, Fk_YearId, AccordedBy, VideDate, VideNo, InFavourOf, fk_APPDDOID,
                    fk_rejectBillIRefId
                ) VALUES (
                    ?, ?, ?, ?, ?, ?,
                    ?, ?, ?, ?, ?, ?,
                    ?, GETDATE(), ?, 0, ?, ?,
                    GETDATE(), GETDATE(), ?, 0, ?, ?,
                    ?, ?, 0, 0, 'P',
                    ?, ?, ?, ?, ?, ?, ?,
                    ?
                )
                """,
                [
                    bill_id, bill_type_id, fid, scheme_id, loc_id, fin_id,
                    sub_dept, bddo, soe_id, remarks, sub_voucher, manual_bill_no,
                    bill_date_iso, net_amt, uid, uid,
                    auto_no, did, did,
                    gross_amt, is_submit,
                    b_month, b_year, sanction_by, vide_date_iso, vide_no, in_favour, bill_ddo,
                    reissue_id,
                ],
            )

        for (ceid, amt, alrd, tobe) in emp_items:
            ecid = ctrl_id or DB.fetch_scalar("SELECT fk_controllingid FROM SAL_Employee_Mst WHERE pk_empid = ?", [ceid]) or ''
            DB.execute(
                """
                INSERT INTO SAL_Gratuity_bill_dtl
                    (fk_BillId, fk_empid, amount, Already_PaidGratuity, Tobe_PaidGratuity, fk_Controllid, IsArrear)
                VALUES (?, ?, ?, ?, ?, ?, ?)
                """,
                [bill_id, ceid, amt, alrd, tobe, ecid, 1 if is_arrear else 0],
            )
        for (reid, ramt, rdept, rrem) in rec_items:
            DB.execute(
                """
                INSERT INTO SAL_Gratuity_Recovery_dtl (fk_empid, fk_billid, amount, fk_deptid, fk_headid, Remarks)
                VALUES (?, ?, ?, ?, NULL, ?)
                """,
                [reid, bill_id, ramt, rdept, rrem],
            )
        verb = 'updated' if pk_bill_id else 'saved'
        return True, bill_id, f"Gratuity {'Arrear ' if is_arrear else ''}Bill {auto_no} {verb} successfully (Gross: {gross_amt:.2f}, Net: {net_amt:.2f})."

    @staticmethod
    def search_gratuity_bills_live(sfilters, is_arrear=False):
        bill_type_id = 32 if is_arrear else 25
        sql = """
            SELECT B.Pk_BillId AS id,
                   CASE WHEN B.BillDate IS NOT NULL THEN CONVERT(VARCHAR(10), B.BillDate, 103) ELSE '' END AS bill_date,
                   ISNULL(B.AutogenerateBillNo, B.ManualBillNo) AS bill_no,
                   ISNULL(B.ManualBillNo, '') AS manual_bill_no,
                   CAST(ISNULL(B.GrossBillAmount, ISNULL(B.BillAmount, 0)) AS FLOAT) AS gross_amt,
                   CAST(ISNULL(B.BillAmount, 0) AS FLOAT) AS net_amt,
                   ISNULL(B.IsBillSubmit, 0) AS is_submit,
                   ISNULL(B.IsFinalApproved, 0) AS is_approved,
                   ISNULL(B.IsSenttoAcc, 0) AS is_sent
            FROM Acct_Bill_Master B
            WHERE B.Fk_BillTypeId = ?
        """
        params = [bill_type_id]
        fdt = safe_date_iso(sfilters.get('s_from_date'))
        tdt = safe_date_iso(sfilters.get('s_to_date'))
        if fdt:
            sql += " AND B.BillDate >= ?"
            params.append(fdt)
        if tdt:
            sql += " AND B.BillDate <= ?"
            params.append(tdt)
        if safe_str(sfilters.get('s_ddo_id'), 25):
            sddo = safe_str(sfilters.get('s_ddo_id'), 25)
            sql += " AND (B.fk_APPDDOID = ? OR B.Fk_ddoId = ?)"
            params.extend([sddo, sddo])
        if safe_int(sfilters.get('s_sub_dept_id'), 0) > 0:
            sql += " AND B.Fk_SectorId = ?"
            params.append(safe_int(sfilters.get('s_sub_dept_id'), 0))
        if safe_str(sfilters.get('s_fund_id'), 25):
            sql += " AND B.Fk_FundId = ?"
            params.append(safe_str(sfilters.get('s_fund_id'), 25))
        if safe_int(sfilters.get('s_scheme_id'), 0) > 0:
            sql += " AND B.Fk_Anc = ?"
            params.append(safe_int(sfilters.get('s_scheme_id'), 0))
        if safe_int(sfilters.get('s_soe_id'), 0) > 0:
            ssoe = safe_int(sfilters.get('s_soe_id'), 0)
            sql += " AND (B.Fk_BudgetHeadId = ? OR EXISTS (SELECT 1 FROM Acct_BillBudgetHead_Trn BT WHERE BT.fk_billid = B.Pk_BillId AND BT.fk_budgetheadid = ?))"
            params.extend([ssoe, ssoe])
        if safe_str(sfilters.get('s_manual_bill'), 100):
            sql += " AND B.ManualBillNo LIKE ?"
            params.append(f"%{safe_str(sfilters.get('s_manual_bill'), 100)}%")
        if safe_str(sfilters.get('s_bill_no'), 100):
            sql += " AND B.AutogenerateBillNo LIKE ?"
            params.append(f"%{safe_str(sfilters.get('s_bill_no'), 100)}%")
        if safe_str(sfilters.get('s_bill_amt'), 20):
            sql += " AND B.BillAmount = ?"
            params.append(safe_float(sfilters.get('s_bill_amt'), 0.0))
        sql += " ORDER BY B.BillDate ASC, B.AutogenerateBillNo ASC"
        return DB.fetch_all(sql, params)

    @staticmethod
    def get_gratuity_bill_detail(bill_id):
        bid = safe_str(bill_id, 25)
        if not bid:
            return None
        mst = DB.fetch_one("""
            SELECT Pk_BillId AS id, Fk_BillTypeId, ISNULL(AutogenerateBillNo, '') AS bill_no,
                   ISNULL(ManualBillNo, '') AS manual_bill_no,
                   CASE WHEN BillDate IS NOT NULL THEN CONVERT(VARCHAR(10), BillDate, 103) ELSE '' END AS bill_date,
                   CASE WHEN VideDate IS NOT NULL THEN CONVERT(VARCHAR(10), VideDate, 103) ELSE '' END AS vide_date,
                   ISNULL(Fk_ddoId, '') AS budget_ddo_id, ISNULL(CAST(Fk_SectorId AS VARCHAR(20)), '') AS sub_dept_id,
                   ISNULL(Fk_FundId, '') AS fund_id, ISNULL(CAST(Fk_Anc AS VARCHAR(20)), '') AS scheme_id,
                   COALESCE(
                       CAST(Fk_BudgetHeadId AS VARCHAR(20)),
                       (SELECT TOP 1 CAST(BT.fk_budgetheadid AS VARCHAR(20)) FROM Acct_BillBudgetHead_Trn BT WHERE BT.fk_billid = Acct_Bill_Master.Pk_BillId),
                       ''
                   ) AS soe_id,
                   ISNULL(AccordedBy, '') AS sanction_by, ISNULL(VideNo, '') AS vide_no,
                   ISNULL(ManualVoucherNo, '') AS sub_voucher_no, ISNULL(InFavourOf, '') AS in_favour_of,
                   ISNULL(fk_APPDDOID, ISNULL(Fk_ddoId, '')) AS bill_ddo_id,
                   ISNULL(Remarks, '') AS remarks, ISNULL(IsBillSubmit, 0) AS is_submit,
                   CAST(ISNULL(GrossBillAmount, 0) AS FLOAT) AS gross_amt,
                   CAST(ISNULL(BillAmount, 0) AS FLOAT) AS net_amt
            FROM Acct_Bill_Master WHERE Pk_BillId = ?
        """, [bid])
        if not mst:
            return None
        emps = DB.fetch_all("""
            SELECT G.fk_empid,
                   COALESCE(NULLIF(LTRIM(RTRIM(E.manualempcode)), ''), NULLIF(LTRIM(RTRIM(E.empcode)), ''), NULLIF(LTRIM(RTRIM(P.manualempcode)), ''), G.fk_empid) AS manualempcode,
                   COALESCE(NULLIF(LTRIM(RTRIM(E.empname)), ''), NULLIF(LTRIM(RTRIM(P.empname)), ''), '') AS empname,
                   ISNULL(DS.designation, '') AS designation,
                   ISNULL(BK.bankname, '') AS bank_name,
                   COALESCE(NULLIF(LTRIM(RTRIM(E.bankaccountno)), ''), NULLIF(LTRIM(RTRIM(P.bankacno)), ''), '') AS account_no,
                   CAST(ISNULL(G.amount, 0) AS FLOAT) AS amount,
                   CAST(ISNULL(G.Tobe_PaidGratuity, 0) AS FLOAT) AS tobe_paid,
                   CAST(ISNULL(G.Already_PaidGratuity, 0) AS FLOAT) AS already_paid
            FROM SAL_Gratuity_bill_dtl G
            LEFT JOIN SAL_Employee_Mst E ON E.pk_empid = G.fk_empid
            OUTER APPLY (
                SELECT TOP 1 P1.manualempcode, P1.empname, P1.fk_desgid, P1.fk_bankid, P1.bankacno
                FROM PEN_Employee_Mst P1
                WHERE P1.fk_empid = G.fk_empid OR P1.pk_penempid = G.fk_empid
                ORDER BY CASE WHEN P1.fk_empid = G.fk_empid THEN 0 ELSE 1 END, P1.pk_penempid DESC
            ) P
            LEFT JOIN SAL_Designation_Mst DS ON COALESCE(E.fk_desgid, P.fk_desgid) = DS.pk_desgid
            LEFT JOIN SAL_Bank_Mst BK ON COALESCE(E.fk_bankid, P.fk_bankid) = BK.pk_bankid
            WHERE G.fk_BillId = ?
            ORDER BY G.pk_grtId
        """, [bid])
        recs = DB.fetch_all("""
            SELECT R.pk_recid, R.fk_empid, ISNULL(E.empname, '') AS empname,
                   CAST(ISNULL(R.amount, 0) AS FLOAT) AS amount,
                   ISNULL(R.fk_deptid, '') AS dept_id, ISNULL(DP.description, '') AS dept_name,
                   ISNULL(R.Remarks, '') AS remarks
            FROM SAL_Gratuity_Recovery_dtl R
            LEFT JOIN SAL_Employee_Mst E ON E.pk_empid = R.fk_empid
            LEFT JOIN Department_Mst DP ON DP.pk_deptid = R.fk_deptid
            WHERE R.fk_billid = ?
            ORDER BY R.pk_recid
        """, [bid])
        return {'master': mst, 'employees': emps, 'recoveries': recs}

    @staticmethod
    def undo_submit_gratuity_bill(bill_id, user_id):
        bid = safe_str(bill_id, 25)
        row = DB.fetch_one("SELECT Pk_BillId, AutogenerateBillNo, ISNULL(IsFinalApproved,0) AS app, ISNULL(IsSenttoAcc,0) AS sent FROM Acct_Bill_Master WHERE Pk_BillId = ?", [bid])
        if not row:
            return False, 'Bill not found.'
        if row.get('app') or row.get('sent'):
            return False, f"Cannot undo submit: Bill {row['AutogenerateBillNo']} is already sent to Accounts/Approved."
        DB.execute(
            "UPDATE Acct_Bill_Master SET IsBillSubmit = 0, Fk_UpdUserId = ?, ModifiedTime = GETDATE() WHERE Pk_BillId = ?",
            [safe_str(user_id, 15) or 'CO-1', bid],
        )
        return True, f"Bill {row['AutogenerateBillNo']} un-submitted successfully."

    @staticmethod
    def delete_gratuity_bill(bill_id):
        bid = safe_str(bill_id, 25)
        row = DB.fetch_one("SELECT Pk_BillId, AutogenerateBillNo, ISNULL(IsBillSubmit,0) AS sub, ISNULL(IsFinalApproved,0) AS app, ISNULL(IsSenttoAcc,0) AS sent FROM Acct_Bill_Master WHERE Pk_BillId = ?", [bid])
        if not row:
            return False, 'Bill not found.'
        if row.get('sub') or row.get('app') or row.get('sent'):
            return False, f"Cannot delete: Bill {row['AutogenerateBillNo']} is submitted or approved (Undo Submit first)."
        DB.execute("DELETE FROM SAL_Gratuity_Recovery_dtl WHERE fk_billid = ?", [bid])
        DB.execute("DELETE FROM SAL_Gratuity_bill_dtl WHERE fk_BillId = ?", [bid])
        DB.execute("DELETE FROM Acct_Bill_Master WHERE Pk_BillId = ?", [bid])
        return True, f"Bill {row['AutogenerateBillNo']} deleted successfully."

    # ==========================================================================
    # LTC PROCESS & LTC BILL CREATION (Live: SAL_LTC_Process.aspx & SAL_LTC_Bill_Creation.aspx)
    # ==========================================================================
    @staticmethod
    def get_ltc_process_lookups(controlling_id='', ddo_id='', dept_id=''):
        cid = safe_str(controlling_id, 25)
        did = safe_str(ddo_id, 25)
        dpid = safe_str(dept_id, 25)
        da_rates = DB.fetch_all("""
            SELECT DISTINCT CAST(actualrate AS DECIMAL(6,2)) AS rate
            FROM SAL_DARate_Mst
            WHERE ISNULL(actualrate, 0) > 0
            ORDER BY rate ASC
        """)
        rate_list = [f"{float(r['rate']):.2f}" for r in da_rates]
        for extra in ('58.00', '60.00', '63.00'):
            if extra not in rate_list:
                rate_list.append(extra)
        rate_list.sort(key=lambda x: float(x))
        return {
            'controlling_offices': DB.fetch_all("SELECT pk_Controllid AS id, description AS name FROM Sal_ControllingOffice_Mst ORDER BY description"),
            'ddos': HrmsPayrollModel.get_ddos_by_controlling(cid) if cid else [],
            'blocks': DB.fetch_all("SELECT Pk_blockid AS id, description AS name, active FROM SAL_LTCBlock_Mst ORDER BY FromYear DESC, Pk_blockid DESC"),
            'departments': HrmsPayrollModel.get_depts_by_ddo(did) if did else DB.fetch_all("SELECT pk_deptid AS id, description AS name FROM Department_Mst ORDER BY description"),
            'sections': HrmsPayrollModel.get_sections_by_dept(dpid) if dpid else [],
            'designations': DB.fetch_all("SELECT pk_desgid AS id, designation AS name FROM SAL_Designation_Mst ORDER BY designation"),
            'months': DB.fetch_all("SELECT pk_MonthId AS id, UPPER(descriptiion) AS name FROM Month_Mst ORDER BY pk_MonthId"),
            'years': DB.fetch_all("SELECT pk_yearID AS id, description AS name FROM Year_Mst ORDER BY pk_yearID DESC"),
            'da_rates': rate_list,
            'salary_types': DB.fetch_all("SELECT pk_saltypeid AS id, saltype AS name FROM SAL_SalaryType_Mst WHERE ISNULL(active, 1) = 1 ORDER BY orderby, pk_saltypeid"),
        }

    @staticmethod
    def get_ltc_process_buckets(filters):
        block_id = safe_int(filters.get('block_id'), 0)
        month = safe_int(filters.get('month'), 0)
        year = safe_int(filters.get('year'), 0)
        da_rate = safe_float(filters.get('da_rate'), -1.0)
        sal_type = safe_int(filters.get('salary_type'), 0)
        if not (block_id > 0 and 1 <= month <= 12 and year > 0 and da_rate >= 0 and sal_type > 0):
            return [], [], []

        emp_sql = """
            SELECT E.pk_empid,
                   ISNULL(NULLIF(LTRIM(RTRIM(E.manualempcode)), ''), E.empcode) AS empcode,
                   ISNULL(E.empname, '') AS empname,
                   ISNULL(L.locname, '') AS loc_name,
                   ISNULL(DP.description, '') AS dept_name,
                   ISNULL(DS.designation, '') AS desig_name,
                   ISNULL(ST.saltype, '') AS salary_type,
                   CAST(ISNULL(E.curbasic, 0) AS FLOAT) AS curbasic,
                   CAST(ISNULL(E.gradepay, 0) AS FLOAT) AS gradepay,
                   ISNULL(E.fk_controllingid, '') AS fk_controllingid
            FROM SAL_Employee_Mst E
            LEFT JOIN Location_Mst L ON E.fk_locid = L.pk_locid
            LEFT JOIN Department_Mst DP ON E.fk_deptid = DP.pk_deptid
            LEFT JOIN SAL_Designation_Mst DS ON E.fk_desgid = DS.pk_desgid
            LEFT JOIN SAL_SalaryType_Mst ST ON E.fk_saltypeid = ST.pk_saltypeid
            WHERE ISNULL(E.employeeleftstatus, 'N') = 'N'
              AND E.fk_saltypeid = ?
        """
        params = [sal_type]
        if safe_str(filters.get('controlling_id'), 25):
            emp_sql += " AND E.fk_controllingid = ?"
            params.append(safe_str(filters.get('controlling_id'), 25))
        if safe_str(filters.get('ddo_id'), 25):
            emp_sql += " AND E.fk_ddoid = ?"
            params.append(safe_str(filters.get('ddo_id'), 25))
        if safe_str(filters.get('dept_id'), 25):
            emp_sql += " AND E.fk_deptid = ?"
            params.append(safe_str(filters.get('dept_id'), 25))
        if safe_str(filters.get('section_id'), 25):
            emp_sql += " AND E.fk_sectionid = ?"
            params.append(safe_str(filters.get('section_id'), 25))
        if safe_str(filters.get('desig_id'), 25):
            emp_sql += " AND E.fk_desgid = ?"
            params.append(safe_str(filters.get('desig_id'), 25))
        if safe_str(filters.get('emp_code'), 50):
            c = f"%{safe_str(filters.get('emp_code'), 50)}%"
            emp_sql += " AND (E.empcode LIKE ? OR E.manualempcode LIKE ?)"
            params.extend([c, c])
        if safe_str(filters.get('emp_name'), 120):
            emp_sql += " AND E.empname LIKE ?"
            params.append(f"%{safe_str(filters.get('emp_name'), 120)}%")
        emp_sql += " ORDER BY ISNULL(E.manualempcode, E.empcode), E.empname"
        emps = DB.fetch_all(emp_sql, params)
        if not emps:
            return [], [], []

        existing = DB.fetch_all("""
            SELECT Pk_LTCid, fk_empid, fk_monthid, fk_yearid,
                   CAST(ISNULL(Basic, 0) AS FLOAT) AS basic,
                   CAST(ISNULL(GP, 0) AS FLOAT) AS gp,
                   CAST(ISNULL(DA, 0) AS FLOAT) AS da,
                   CAST(ISNULL(IT, 0) AS FLOAT) AS it_amt,
                   CAST(ISNULL(Total, 0) AS FLOAT) AS total,
                   ISNULL(Locked, 0) AS locked, ISNULL(fk_billid, '') AS fk_billid
            FROM SAL_LTCApply_Trn
            WHERE fk_blockid = ?
        """, [block_id])
        by_emp = {}
        for ex in existing:
            by_emp[ex['fk_empid']] = ex

        not_proc, proc, locked = [], [], []
        for e in emps:
            rec = by_emp.get(e['pk_empid'])
            if not rec:
                b = round(float(e['curbasic'] or 0), 2)
                gp = round(float(e['gradepay'] or 0), 2)
                ada = round((b + gp) * da_rate / 100.0, 2)
                row = dict(e)
                row.update({'basic': b, 'gp': gp, 'ada': ada, 'it_amt': 0.0})
                not_proc.append(row)
            else:
                is_lk = bool(rec.get('locked')) or bool(str(rec.get('fk_billid') or '').strip())
                row = dict(e)
                row.update({
                    'pk_ltcid': rec['Pk_LTCid'],
                    'basic': rec['basic'], 'gp': rec['gp'], 'ada': rec['da'],
                    'it_amt': rec['it_amt'], 'total': rec['total'],
                })
                if is_lk:
                    locked.append(row)
                elif int(rec.get('fk_monthid') or 0) == month and int(rec.get('fk_yearid') or 0) == year:
                    proc.append(row)
                else:
                    locked.append(row)
        return not_proc, proc, locked

    @staticmethod
    def process_ltc_employees(emp_ids, form_data, filters, user_id):
        clean_ids = [safe_str(x, 25) for x in (emp_ids or []) if safe_str(x, 25)]
        if not clean_ids:
            return False, 'Please select at least one employee from LTC Not Processed list to process.'
        block_id = safe_int(filters.get('block_id'), 0)
        month = safe_int(filters.get('month'), 0)
        year = safe_int(filters.get('year'), 0)
        if not (block_id > 0 and 1 <= month <= 12 and year > 0):
            return False, 'Block Year, Month, and Year are required.'
        uid = safe_str(user_id, 15) or 'CO-1'
        cnt = 0
        for eid in clean_ids:
            dup = DB.fetch_scalar(
                "SELECT COUNT(*) FROM SAL_LTCApply_Trn WHERE fk_empid = ? AND fk_blockid = ?",
                [eid, block_id],
            )
            if dup:
                continue
            b = round(safe_float(form_data.get(f'basic_{eid}'), 0.0), 2)
            gp = round(safe_float(form_data.get(f'gp_{eid}'), 0.0), 2)
            ada = round(safe_float(form_data.get(f'ada_{eid}'), 0.0), 2)
            it_v = round(safe_float(form_data.get(f'it_{eid}'), 0.0), 2)
            tot = round(b + gp + ada - it_v, 2)
            ecid = safe_str(filters.get('controlling_id'), 25) or DB.fetch_scalar(
                "SELECT fk_controllingid FROM SAL_Employee_Mst WHERE pk_empid = ?", [eid]
            ) or ''
            DB.execute(
                """
                INSERT INTO SAL_LTCApply_Trn
                    (fk_applyid, fk_empid, dated, fk_monthid, fk_yearid, Basic, GP, DA, IT, Total,
                     Locked, fk_insUserID, fk_updUserID, fk_billid, fk_blockid, fk_controllid)
                VALUES (NULL, ?, GETDATE(), ?, ?, ?, ?, ?, ?, ?, 0, ?, ?, NULL, ?, ?)
                """,
                [eid, month, year, b, gp, ada, it_v, tot, uid, uid, block_id, ecid],
            )
            cnt += 1
        if cnt == 0:
            return False, 'No eligible employees processed (already processed in this block year).'
        return True, f'LTC processed successfully for {cnt} employee(s).'

    @staticmethod
    def unprocess_ltc_employees(ltc_ids):
        clean_ids = [safe_int(x, 0) for x in (ltc_ids or []) if safe_int(x, 0) > 0]
        if not clean_ids:
            return False, 'Please select at least one employee from LTC Processed list to unprocess.'
        removed = 0
        locked_cnt = 0
        for lid in clean_ids:
            row = DB.fetch_one("SELECT Pk_LTCid, ISNULL(Locked, 0) AS lk, ISNULL(fk_billid, '') AS bid FROM SAL_LTCApply_Trn WHERE Pk_LTCid = ?", [lid])
            if not row:
                continue
            if row.get('lk') or str(row.get('bid') or '').strip():
                locked_cnt += 1
                continue
            DB.execute("DELETE FROM SAL_LTCApply_Trn WHERE Pk_LTCid = ? AND ISNULL(Locked, 0) = 0", [lid])
            removed += 1
        if removed == 0 and locked_cnt > 0:
            return False, f'Cannot unprocess: {locked_cnt} selected LTC record(s) are already locked/billed.'
        if removed == 0:
            return False, 'No eligible LTC records found to unprocess.'
        return True, f'LTC unprocessed successfully for {removed} employee(s).'

    @staticmethod
    def get_ltc_bill_lookups(filters):
        bddo = safe_str(filters.get('budget_ddo_id'), 25)
        sub_dept = safe_str(filters.get('sub_dept_id'), 25)
        fid = safe_str(filters.get('fund_id'), 25)
        return {
            'controlling_offices': DB.fetch_all("SELECT pk_Controllid AS id, description AS name FROM Sal_ControllingOffice_Mst ORDER BY description"),
            'ddos': HrmsPayrollModel.get_ddos_by_controlling(''),
            'sub_departments': HrmsPayrollModel.get_budget_sub_departments(bddo) if bddo else DB.fetch_all(
                "SELECT Pk_SectorId AS id, Description AS name FROM BMS_Sector_Mst ORDER BY Description"
            ),
            'fund_types': DB.fetch_all("SELECT pk_fundid AS id, fundtype AS name FROM fundtype_master ORDER BY OrderNo, fundtype"),
            'schemes': HrmsPayrollModel.get_budget_schemes(bddo, sub_dept, fid) if (bddo and fid) else (
                HrmsPayrollModel.get_scheme_codes(fid, '') if fid else []
            ),
            'soes': DB.fetch_all("SELECT Pk_BudgetHeadId AS id, LTRIM(RTRIM(Description)) AS name FROM BMS_BudgetHead_Mst WHERE ISNULL(LTRIM(RTRIM(Description)), '') <> '' ORDER BY Description ASC"),
            'months': DB.fetch_all("SELECT pk_MonthId AS id, UPPER(descriptiion) AS name FROM Month_Mst ORDER BY pk_MonthId"),
            'years': DB.fetch_all("SELECT pk_yearID AS id, description AS name FROM Year_Mst ORDER BY pk_yearID DESC"),
        }

    @staticmethod
    def get_ltc_bill_view_data(filters):
        cid = safe_str(filters.get('controlling_id'), 25)
        month = safe_int(filters.get('month'), 0)
        year = safe_int(filters.get('year'), 0)
        if not (cid and 1 <= month <= 12 and year > 0):
            return [], []

        emps = DB.fetch_all("""
            SELECT T.Pk_LTCid, T.fk_empid,
                   ISNULL(NULLIF(LTRIM(RTRIM(E.manualempcode)), ''), E.empcode) AS empcode,
                   ISNULL(E.empname, '') AS empname,
                   ISNULL(DS.designation, '') AS designation,
                   ISNULL(DP.description, '') AS department,
                   CAST(ISNULL(T.Basic, 0) AS FLOAT) AS basic,
                   CAST(ISNULL(T.GP, 0) AS FLOAT) AS gp,
                   CAST(ISNULL(T.DA, 0) AS FLOAT) AS ada,
                   CAST(ISNULL(T.IT, 0) AS FLOAT) AS it_amt,
                   CAST(ISNULL(T.Total, 0) AS FLOAT) AS net_pay
            FROM SAL_LTCApply_Trn T
            INNER JOIN SAL_Employee_Mst E ON E.pk_empid = T.fk_empid
            LEFT JOIN SAL_Designation_Mst DS ON E.fk_desgid = DS.pk_desgid
            LEFT JOIN Department_Mst DP ON E.fk_deptid = DP.pk_deptid
            WHERE ISNULL(T.Locked, 0) = 0
              AND (T.fk_billid IS NULL OR LTRIM(RTRIM(T.fk_billid)) = '')
              AND T.fk_controllid = ?
              AND T.fk_monthid = ?
              AND T.fk_yearid = ?
            ORDER BY E.empname
        """, [cid, month, year])

        bills = DB.fetch_all("""
            SELECT B.pk_billid, B.fk_accbillid, ISNULL(B.billno, '') AS billno,
                   CASE WHEN B.dated IS NOT NULL THEN CONVERT(VARCHAR(10), B.dated, 103) ELSE '' END AS bill_date,
                   CAST(ISNULL((SELECT SUM(ISNULL(T.Basic, 0)) FROM SAL_LTCApply_Trn T WHERE T.fk_billid = B.pk_billid), ISNULL(B.Basic, 0)) AS FLOAT) AS basic,
                   CAST(ISNULL((SELECT SUM(ISNULL(T.GP, 0)) FROM SAL_LTCApply_Trn T WHERE T.fk_billid = B.pk_billid), ISNULL(B.GP, 0)) AS FLOAT) AS gp,
                   CAST(ISNULL((SELECT SUM(ISNULL(T.DA, 0)) FROM SAL_LTCApply_Trn T WHERE T.fk_billid = B.pk_billid), ISNULL(B.DA, 0)) AS FLOAT) AS ada,
                   CAST(ISNULL((SELECT SUM(ISNULL(T.IT, 0)) FROM SAL_LTCApply_Trn T WHERE T.fk_billid = B.pk_billid), ISNULL(B.IT, 0)) AS FLOAT) AS it_amt,
                   CAST(ISNULL((SELECT SUM(ISNULL(T.Total, 0)) FROM SAL_LTCApply_Trn T WHERE T.fk_billid = B.pk_billid), 0) AS FLOAT) AS net_pay
            FROM SAL_LTC_Bill_Mst B
            WHERE B.fk_monthId = ? AND B.fk_yearId = ?
              AND (B.fk_controllingid = ? OR ? = '')
            ORDER BY B.dated DESC, B.pk_billid DESC
        """, [month, year, cid, cid])
        return emps, bills

    @staticmethod
    def create_ltc_bill(ltc_ids, filters, form_data, user_id):
        clean_ids = [safe_int(x, 0) for x in (ltc_ids or []) if safe_int(x, 0) > 0]
        if not clean_ids:
            return False, None, 'Please select at least one employee from List of Employee (LTC Processed).'
        cid = safe_str(filters.get('controlling_id'), 25)
        bill_ddo = safe_str(filters.get('bill_ddo_id'), 25)
        bddo = safe_str(filters.get('budget_ddo_id'), 25)
        sub_dept = safe_int(filters.get('sub_dept_id'), 0)
        fid = safe_str(filters.get('fund_id'), 25)
        scheme_id = safe_int(filters.get('scheme_id'), 0)
        soe_id = safe_int(filters.get('soe_id'), 0)
        month = safe_int(filters.get('month'), 0)
        year = safe_int(filters.get('year'), 0)
        bill_date_iso = safe_date_iso(filters.get('bill_date'))
        in_fav_bank = safe_str(form_data.get('in_favour_bank'), 200)
        in_fav_it = safe_str(form_data.get('in_favour_it'), 100)
        sub_voucher = safe_str(form_data.get('sub_voucher_no'), 50)
        remarks = safe_str(form_data.get('remarks'), 250)
        is_submit = 1 if form_data.get('is_submit') in ('1', 'on', 'Y', True) else 0

        if not (cid and bill_ddo and bddo and sub_dept > 0 and scheme_id > 0 and soe_id > 0
                and 1 <= month <= 12 and year > 0 and bill_date_iso and in_fav_bank):
            return False, None, 'All mandatory (*) fields including SOE and In Favour Of Bank are required.'

        ph = ','.join(['?'] * len(clean_ids))
        elig = DB.fetch_all(
            f"SELECT Pk_LTCid, fk_empid, ISNULL(Basic,0) AS b, ISNULL(GP,0) AS gp, ISNULL(DA,0) AS da, ISNULL(IT,0) AS it_v, ISNULL(Total,0) AS tot "
            f"FROM SAL_LTCApply_Trn WHERE Pk_LTCid IN ({ph}) AND ISNULL(Locked,0) = 0 AND (fk_billid IS NULL OR LTRIM(RTRIM(fk_billid))='')",
            clean_ids,
        )
        if not elig:
            return False, None, 'No eligible unlocked LTC records found.'

        sum_b = round(sum(float(r['b']) for r in elig), 2)
        sum_gp = round(sum(float(r['gp']) for r in elig), 2)
        sum_da = round(sum(float(r['da']) for r in elig), 2)
        sum_it = round(sum(float(r['it_v']) for r in elig), 2)
        gross = round(sum_b + sum_gp + sum_da, 2)
        net = round(sum(float(r['tot']) for r in elig), 2)

        fund_name = safe_str(DB.fetch_scalar("SELECT fundtype FROM fundtype_master WHERE pk_fundid = ?", [fid]) or 'Plan', 20)
        head_code = safe_str(DB.fetch_scalar("SELECT Headcode FROM Acct_HeadCode WHERE pk_anc = ?", [scheme_id]) or str(scheme_id), 20)
        alias = safe_str(DB.fetch_scalar("SELECT Alias FROM Sal_ControllingOffice_Mst WHERE pk_Controllid = ?", [cid]) or 'COMP', 15)
        prefix = f"LTC - {month}-{year}-[{fund_name}]-{{{head_code}}}-{{{alias}}}-"
        bill_no = HrmsPayrollModel._next_bill_seq_no('SAL_LTC_Bill_Mst', 'billno', prefix)

        ltc_bill_id = next_prefixed_id('SAL_LTC_Bill_Mst', 'pk_billid', 'CO-')
        acc_bill_id = next_prefixed_id('Acct_Bill_Master', 'Pk_BillId', 'CO-')
        fin_id = HrmsPayrollModel._resolve_fin_id_for_month(month, year)
        uid = safe_str(user_id, 15) or 'CO-1'
        did = date_id_15()
        loc_id = DB.fetch_scalar("SELECT TOP 1 fk_locid FROM DDO_Loc_Mapping WHERE fk_ddoid = ?", [bill_ddo]) or ''

        DB.execute(
            """
            INSERT INTO Acct_Bill_Master (
                Pk_BillId, Fk_BillTypeId, Fk_FundId, Fk_Anc, fk_locid, Fk_FinId,
                Fk_SectorId, Fk_ddoId, Fk_BudgetHeadId, Remarks, ManualVoucherNo, ManualBillNo,
                BillDate, CreateBillDate, BillAmount, TaxTotal, Fk_InsUserId, Fk_UpdUserId,
                CreatedTime, ModifiedTime, AutogenerateBillNo, IsSenttoAcc, fk_insDateID, fk_updDateID,
                GrossBillAmount, IsBillSubmit, IsFinalApproved, IsReject, PER_Adjustment_Status,
                Fk_MonthId, Fk_YearId, InFavourOf, InFavourOfIT, fk_APPDDOID
            ) VALUES (
                ?, 17, ?, ?, ?, ?,
                ?, ?, ?, ?, ?, ?,
                ?, GETDATE(), ?, ?, ?, ?,
                GETDATE(), GETDATE(), ?, 0, ?, ?,
                ?, ?, 0, 0, 'P',
                ?, ?, ?, ?, ?
            )
            """,
            [
                acc_bill_id, fid or 'VC-3', scheme_id, loc_id, fin_id,
                sub_dept, bddo, soe_id, remarks, sub_voucher, bill_no,
                bill_date_iso, net, sum_it, uid, uid,
                bill_no, did, did,
                gross, is_submit,
                month, year, in_fav_bank, in_fav_it, bill_ddo,
            ],
        )

        DB.execute(
            """
            INSERT INTO SAL_LTC_Bill_Mst (
                pk_billid, billno, manualbillno, dated, fk_monthId, fk_yearId, fk_finid,
                fk_ddoid, fk_fundid, fk_anc, fk_locid, remarks, passed, acctran, lock,
                Basic, GP, DA, IT, fk_insUserID, fk_updUserID, fk_insDateID, fk_updDateID,
                fk_accbillid, fk_controllingid
            ) VALUES (
                ?, ?, ?, ?, ?, ?, ?,
                ?, ?, ?, ?, ?, 0, 0, 0,
                ?, ?, ?, ?, ?, ?, ?, ?,
                ?, ?
            )
            """,
            [
                ltc_bill_id, bill_no, bill_no, bill_date_iso, month, year, fin_id,
                bill_ddo, fid or 'VC-3', scheme_id, loc_id, remarks,
                sum_b, sum_gp, sum_da, sum_it, uid, uid, did, did,
                acc_bill_id, cid,
            ],
        )

        elig_ids = [r['Pk_LTCid'] for r in elig]
        ph2 = ','.join(['?'] * len(elig_ids))
        DB.execute(
            f"UPDATE SAL_LTCApply_Trn SET fk_billid = ?, Locked = 1, fk_updUserID = ? WHERE Pk_LTCid IN ({ph2})",
            [ltc_bill_id, uid] + elig_ids,
        )
        return True, ltc_bill_id, f"LTC Bill {bill_no} created successfully for {len(elig_ids)} employee(s) (Net: {net:.2f})."

    @staticmethod
    def search_ltc_bills_live(sfilters):
        sql = """
            SELECT L.pk_billid AS id, L.fk_accbillid,
                   CASE WHEN B.BillDate IS NOT NULL THEN CONVERT(VARCHAR(10), B.BillDate, 103) ELSE CONVERT(VARCHAR(10), L.dated, 103) END AS bill_date,
                   ISNULL(B.AutogenerateBillNo, L.billno) AS bill_no,
                   CAST(ISNULL(B.GrossBillAmount, ISNULL(L.Basic,0)+ISNULL(L.GP,0)+ISNULL(L.DA,0)) AS FLOAT) AS gross_amt,
                   CAST(ISNULL(B.BillAmount, ISNULL(L.Basic,0)+ISNULL(L.GP,0)+ISNULL(L.DA,0)-ISNULL(L.IT,0)) AS FLOAT) AS net_amt,
                   ISNULL(B.IsBillSubmit, 0) AS is_submit,
                   ISNULL(B.IsFinalApproved, 0) AS is_approved,
                   ISNULL(B.IsSenttoAcc, 0) AS is_sent
            FROM SAL_LTC_Bill_Mst L
            LEFT JOIN Acct_Bill_Master B ON B.Pk_BillId = L.fk_accbillid
            WHERE 1=1
        """
        params = []
        fdt = safe_date_iso(sfilters.get('s_from_date'))
        tdt = safe_date_iso(sfilters.get('s_to_date'))
        if fdt:
            sql += " AND ISNULL(B.BillDate, L.dated) >= ?"
            params.append(fdt)
        if tdt:
            sql += " AND ISNULL(B.BillDate, L.dated) <= ?"
            params.append(tdt)
        if safe_str(sfilters.get('s_ddo_id'), 25):
            sddo = safe_str(sfilters.get('s_ddo_id'), 25)
            sql += " AND (ISNULL(B.Fk_ddoId, L.fk_ddoid) = ? OR ISNULL(B.fk_APPDDOID, '') = ?)"
            params.extend([sddo, sddo])
        if safe_int(sfilters.get('s_sub_dept_id'), 0) > 0:
            sql += " AND B.Fk_SectorId = ?"
            params.append(safe_int(sfilters.get('s_sub_dept_id'), 0))
        if safe_str(sfilters.get('s_fund_id'), 25):
            sql += " AND ISNULL(B.Fk_FundId, L.fk_fundid) = ?"
            params.append(safe_str(sfilters.get('s_fund_id'), 25))
        if safe_int(sfilters.get('s_scheme_id'), 0) > 0:
            sql += " AND B.Fk_Anc = ?"
            params.append(safe_int(sfilters.get('s_scheme_id'), 0))
        if safe_int(sfilters.get('s_soe_id'), 0) > 0:
            ssoe = safe_int(sfilters.get('s_soe_id'), 0)
            sql += " AND (B.Fk_BudgetHeadId = ? OR EXISTS (SELECT 1 FROM Acct_BillBudgetHead_Trn BT WHERE BT.fk_billid = B.Pk_BillId AND BT.fk_budgetheadid = ?))"
            params.extend([ssoe, ssoe])
        if safe_str(sfilters.get('s_bill_no'), 100):
            sql += " AND ISNULL(B.AutogenerateBillNo, L.billno) LIKE ?"
            params.append(f"%{safe_str(sfilters.get('s_bill_no'), 100)}%")
        if safe_str(sfilters.get('s_manual_bill'), 100):
            sql += " AND ISNULL(B.ManualBillNo, L.manualbillno) LIKE ?"
            params.append(f"%{safe_str(sfilters.get('s_manual_bill'), 100)}%")
        if safe_str(sfilters.get('s_bill_amt'), 20):
            sql += " AND ISNULL(B.BillAmount, 0) = ?"
            params.append(safe_float(sfilters.get('s_bill_amt'), 0.0))
        sql += " ORDER BY ISNULL(B.BillDate, L.dated) DESC, L.pk_billid DESC"
        return DB.fetch_all(sql, params)

    @staticmethod
    def get_ltc_bill_detail(ltc_bill_id):
        lid = safe_str(ltc_bill_id, 25)
        if not lid:
            return None
        row = DB.fetch_one("""
            SELECT L.pk_billid, L.fk_accbillid,
                   ISNULL(B.AutogenerateBillNo, L.billno) AS billno,
                   CASE WHEN B.BillDate IS NOT NULL THEN CONVERT(VARCHAR(10), B.BillDate, 103)
                        WHEN L.dated IS NOT NULL THEN CONVERT(VARCHAR(10), L.dated, 103) ELSE '' END AS bill_date,
                   ISNULL(L.fk_controllingid, '') AS controlling_id,
                   ISNULL(B.fk_APPDDOID, ISNULL(L.fk_ddoid, '')) AS bill_ddo_id,
                   ISNULL(B.Fk_ddoId, ISNULL(L.fk_ddoid, '')) AS budget_ddo_id,
                   ISNULL(CAST(B.Fk_SectorId AS VARCHAR(20)), '') AS sub_dept_id,
                   ISNULL(B.Fk_FundId, ISNULL(L.fk_fundid, '')) AS fund_id,
                   ISNULL(CAST(B.Fk_Anc AS VARCHAR(20)), '') AS scheme_id,
                   COALESCE(
                       CAST(B.Fk_BudgetHeadId AS VARCHAR(20)),
                       (SELECT TOP 1 CAST(BT.fk_budgetheadid AS VARCHAR(20)) FROM Acct_BillBudgetHead_Trn BT WHERE BT.fk_billid = B.Pk_BillId),
                       ''
                   ) AS soe_id,
                   ISNULL(L.fk_monthId, B.Fk_MonthId) AS month,
                   ISNULL(L.fk_yearId, B.Fk_YearId) AS year,
                   ISNULL(B.InFavourOf, '') AS in_favour_bank,
                   ISNULL(B.ManualVoucherNo, '') AS sub_voucher_no,
                   ISNULL(B.Remarks, '') AS remarks,
                   CAST(ISNULL((SELECT SUM(ISNULL(T.Basic, 0)) FROM SAL_LTCApply_Trn T WHERE T.fk_billid = L.pk_billid), ISNULL(L.Basic, 0)) AS FLOAT) AS basic,
                   CAST(ISNULL((SELECT SUM(ISNULL(T.GP, 0)) FROM SAL_LTCApply_Trn T WHERE T.fk_billid = L.pk_billid), ISNULL(L.GP, 0)) AS FLOAT) AS gp,
                   CAST(ISNULL((SELECT SUM(ISNULL(T.DA, 0)) FROM SAL_LTCApply_Trn T WHERE T.fk_billid = L.pk_billid), ISNULL(L.DA, 0)) AS FLOAT) AS ada,
                   CAST(ISNULL((SELECT SUM(ISNULL(T.IT, 0)) FROM SAL_LTCApply_Trn T WHERE T.fk_billid = L.pk_billid), ISNULL(L.IT, 0)) AS FLOAT) AS it_amt,
                   CAST(ISNULL((SELECT SUM(ISNULL(T.Total, 0)) FROM SAL_LTCApply_Trn T WHERE T.fk_billid = L.pk_billid), ISNULL(B.BillAmount, 0)) AS FLOAT) AS net_pay
            FROM SAL_LTC_Bill_Mst L
            LEFT JOIN Acct_Bill_Master B ON B.Pk_BillId = L.fk_accbillid
            WHERE L.pk_billid = ?
        """, [lid])
        return row

    @staticmethod
    def undo_submit_ltc_bill(ltc_bill_id, user_id):
        lid = safe_str(ltc_bill_id, 25)
        row = DB.fetch_one(
            "SELECT L.pk_billid, L.billno, L.fk_accbillid, ISNULL(B.IsFinalApproved,0) AS app, ISNULL(B.IsSenttoAcc,0) AS sent "
            "FROM SAL_LTC_Bill_Mst L LEFT JOIN Acct_Bill_Master B ON B.Pk_BillId = L.fk_accbillid WHERE L.pk_billid = ?",
            [lid],
        )
        if not row:
            return False, 'LTC bill not found.'
        if row.get('app') or row.get('sent'):
            return False, f"Cannot undo submit: LTC Bill {row['billno']} is already approved/sent to accounts."
        if row.get('fk_accbillid'):
            DB.execute("UPDATE Acct_Bill_Master SET IsBillSubmit = 0, Fk_UpdUserId = ?, ModifiedTime = GETDATE() WHERE Pk_BillId = ?",
                       [safe_str(user_id, 15) or 'CO-1', row['fk_accbillid']])
        return True, f"LTC Bill {row['billno']} un-submitted successfully."

    @staticmethod
    def delete_ltc_bill(ltc_bill_id, user_id):
        lid = safe_str(ltc_bill_id, 25)
        row = DB.fetch_one(
            "SELECT L.pk_billid, L.billno, L.fk_accbillid, ISNULL(B.IsBillSubmit,0) AS sub, ISNULL(B.IsFinalApproved,0) AS app, ISNULL(B.IsSenttoAcc,0) AS sent "
            "FROM SAL_LTC_Bill_Mst L LEFT JOIN Acct_Bill_Master B ON B.Pk_BillId = L.fk_accbillid WHERE L.pk_billid = ?",
            [lid],
        )
        if not row:
            return False, 'LTC bill not found.'
        if row.get('sub') or row.get('app') or row.get('sent'):
            return False, f"Cannot delete: LTC Bill {row['billno']} is submitted or approved (Undo Submit first)."
        DB.execute("UPDATE SAL_LTCApply_Trn SET fk_billid = NULL, Locked = 0, fk_updUserID = ? WHERE fk_billid = ?",
                   [safe_str(user_id, 15) or 'CO-1', lid])
        DB.execute("DELETE FROM SAL_LTC_Bill_Mst WHERE pk_billid = ?", [lid])
        if row.get('fk_accbillid'):
            DB.execute("DELETE FROM Acct_Bill_Master WHERE Pk_BillId = ?", [row['fk_accbillid']])
        return True, f"LTC Bill {row['billno']} deleted successfully."

    @staticmethod
    def get_ltc_bill_print_data(ltc_bill_id):
        lid = safe_str(ltc_bill_id, 25)
        mst = DB.fetch_one("""
            SELECT L.pk_billid, L.billno, L.fk_monthId, L.fk_yearId,
                   CASE WHEN B.BillDate IS NOT NULL THEN CONVERT(VARCHAR(10), B.BillDate, 103) ELSE CONVERT(VARCHAR(10), L.dated, 103) END AS bill_date,
                   ISNULL(M.descriptiion, CAST(L.fk_monthId AS VARCHAR(10))) AS month_name,
                   CASE WHEN FY.date1 IS NOT NULL AND FY.date2 IS NOT NULL
                        THEN CAST(YEAR(FY.date1) AS VARCHAR(4)) + '-' + CAST(YEAR(FY.date2) AS VARCHAR(4))
                        ELSE CAST(L.fk_yearId AS VARCHAR(4)) + '-' + CAST(L.fk_yearId + 1 AS VARCHAR(4)) END AS fin_year,
                   ISNULL(CO.description, '') AS controlling_office,
                   ISNULL(DDO.Description, '') AS ddo_name,
                   ISNULL(DDO.TANNo, '') AS tan_no,
                   ISNULL(AH.Headcode, '') AS scheme_code,
                   ISNULL(AH.HeadDescription, '') AS scheme_desc,
                   ISNULL(BH.ShortDesc, ISNULL(BH.Description, 'LTC')) AS soe_name,
                   ISNULL(B.InFavourOf, '') AS in_fav_bank,
                   ISNULL(B.InFavourOfIT, '') AS in_fav_it,
                   ISNULL(B.ManualVoucherNo, '') AS sub_voucher_no,
                   CAST(ISNULL(B.GrossBillAmount, 0) AS FLOAT) AS gross_amt,
                   CAST(ISNULL(B.TaxTotal, 0) AS FLOAT) AS tax_amt,
                   CAST(ISNULL(B.BillAmount, 0) AS FLOAT) AS net_amt
            FROM SAL_LTC_Bill_Mst L
            LEFT JOIN Acct_Bill_Master B ON B.Pk_BillId = L.fk_accbillid
            LEFT JOIN Month_Mst M ON M.pk_MonthId = L.fk_monthId
            LEFT JOIN SAL_Financial_Year FY ON FY.pk_finid = COALESCE(L.fk_finid, B.Fk_FinId)
            LEFT JOIN Sal_ControllingOffice_Mst CO ON CO.pk_Controllid = L.fk_controllingid
            LEFT JOIN DDO_Mst DDO ON DDO.pk_ddoid = COALESCE(B.fk_APPDDOID, L.fk_ddoid)
            LEFT JOIN Acct_HeadCode AH ON AH.pk_anc = COALESCE(B.Fk_Anc, L.fk_anc)
            LEFT JOIN BMS_BudgetHead_Mst BH ON BH.Pk_BudgetHeadId = B.Fk_BudgetHeadId
            WHERE L.pk_billid = ?
        """, [lid])
        if not mst:
            return None
        emps = DB.fetch_all("""
            SELECT ISNULL(NULLIF(LTRIM(RTRIM(E.manualempcode)), ''), E.empcode) AS empcode,
                   ISNULL(E.empname, '') AS empname,
                   ISNULL(DS.designation, '') AS designation,
                   ISNULL(DP.description, '') AS dept_name,
                   ISNULL(E.panno, '') AS panno,
                   ISNULL(BK.bankname, 'State Bank Of India') AS bank_name,
                   ISNULL(BK.IFSCCode, '') AS ifsc_code,
                   ISNULL(E.bankaccountno, '') AS account_no,
                   CASE WHEN LB.FromYear IS NOT NULL AND LB.ToYear IS NOT NULL
                        THEN CAST(LB.FromYear AS VARCHAR(4)) + ' - ' + CAST(LB.ToYear AS VARCHAR(4))
                        ELSE '' END AS block_label,
                   CAST(ISNULL(T.Basic, 0) AS FLOAT) AS basic,
                   CAST(ISNULL(T.GP, 0) AS FLOAT) AS gp,
                   CAST(ISNULL(T.DA, 0) AS FLOAT) AS ada,
                   CAST(ISNULL(T.IT, 0) AS FLOAT) AS it_amt,
                   CAST(ISNULL(T.Total, 0) AS FLOAT) AS net_pay
            FROM SAL_LTCApply_Trn T
            INNER JOIN SAL_Employee_Mst E ON E.pk_empid = T.fk_empid
            LEFT JOIN SAL_Designation_Mst DS ON E.fk_desgid = DS.pk_desgid
            LEFT JOIN Department_Mst DP ON E.fk_deptid = DP.pk_deptid
            LEFT JOIN SAL_Bank_Mst BK ON E.fk_bankid = BK.pk_bankid
            LEFT JOIN SAL_LTCBlock_Mst LB ON LB.Pk_blockid = T.fk_blockid
            WHERE T.fk_billid = ?
            ORDER BY T.Pk_LTCid ASC
        """, [lid])
        block_lbl = next((e['block_label'] for e in emps if e.get('block_label')), '')
        if not block_lbl:
            ab = DB.fetch_one("SELECT TOP 1 FromYear, ToYear FROM SAL_LTCBlock_Mst ORDER BY active DESC, Pk_blockid DESC")
            if ab:
                block_lbl = f"{ab['FromYear']} - {ab['ToYear']}"
        mst['block_label'] = block_lbl
        mst['scheme_full'] = f"{mst['scheme_desc']} - {mst['scheme_code']}".strip(' -')
        if emps:
            sum_gross = sum(e['basic'] + e['gp'] + e['ada'] for e in emps)
            sum_it = sum(e['it_amt'] for e in emps)
            sum_net = sum(e['net_pay'] for e in emps)
            if not mst['gross_amt']:
                mst['gross_amt'] = sum_gross
            if not mst['tax_amt']:
                mst['tax_amt'] = sum_it
            if not mst['net_amt']:
                mst['net_amt'] = sum_net
        return {'master': mst, 'employees': emps}

    @staticmethod
    def get_salary_bill_official_data(bill_ids):
        """Official 2-page Establishment/Pay Bill cover sheet data (like LTC Bills Report.pdf) per Salary Bill."""
        clean_ids = [safe_str(b, 30) for b in (bill_ids or []) if safe_str(b, 30)]
        if not clean_ids:
            return []
        out = []
        excl_contrib = {149, 114, 106}
        for bid in clean_ids:
            b = DB.fetch_one("""
                SELECT B.pk_billid, B.billno, ISNULL(B.manualbillno, '') AS manualbillno,
                       CONVERT(VARCHAR(10), B.dated, 103) AS bill_date,
                       B.fk_monthId, B.fk_yearId,
                       ISNULL(M.descriptiion, CAST(B.fk_monthId AS VARCHAR(10))) AS month_name,
                       CASE WHEN FY.date1 IS NOT NULL AND FY.date2 IS NOT NULL
                            THEN CAST(YEAR(FY.date1) AS VARCHAR(4)) + '-' + CAST(YEAR(FY.date2) AS VARCHAR(4))
                            ELSE CAST(B.fk_yearId AS VARCHAR(4)) + '-' + CAST(B.fk_yearId + 1 AS VARCHAR(4)) END AS fin_year,
                       ISNULL(CO.description, '') AS controlling_office,
                       ISNULL(DDO.Description, B.fk_ddoid) AS ddo_name,
                       ISNULL(DDO.TANNo, '') AS tan_no,
                       ISNULL(AH.Headcode, '') AS scheme_code,
                       ISNULL(AH.HeadDescription, '') AS scheme_desc
                FROM SAL_Salary_Bill_Mst B
                LEFT JOIN Month_Mst M ON M.pk_MonthId = B.fk_monthId
                LEFT JOIN SAL_Financial_Year FY ON FY.pk_finid = B.fk_finid
                LEFT JOIN Sal_ControllingOffice_Mst CO ON CO.pk_Controllid = B.fk_controllingid
                LEFT JOIN DDO_Mst DDO ON DDO.pk_ddoid = B.fk_ddoid
                LEFT JOIN Acct_HeadCode AH ON AH.pk_anc = COALESCE(B.fk_anc_budgent, B.fk_anc)
                WHERE B.pk_billid = ?
            """, [bid])
            if not b:
                continue
            sals = DB.fetch_all("""
                SELECT S.pk_salid,
                       CAST(ISNULL(S.EarnGross, 0) AS FLOAT) AS gross,
                       CAST(ISNULL(S.IT, 0) + ISNULL(S.CsurCharge, 0) + ISNULL(S.ECessCharge, 0) AS FLOAT) AS it_amt,
                       CAST(ISNULL(S.TotalDeductions, 0) AS FLOAT) AS total_ded,
                       CAST(ISNULL(S.NetPay, 0) AS FLOAT) AS net_pay,
                       ISNULL(BK.bankname, '') AS bank_name
                FROM SAL_Salary_Master S
                LEFT JOIN SAL_Bank_Mst BK ON BK.pk_bankid = S.fk_bankid
                WHERE S.fk_billid = ?
            """, [bid])
            sids = [r['pk_salid'] for r in sals]
            earn_agg = {}
            ded_agg = {}
            for i in range(0, len(sids), 250):
                ch = sids[i:i + 250]
                ph = ','.join(['?'] * len(ch))
                for hr in DB.fetch_all(f"""
                    SELECT H.pk_headid, ISNULL(NULLIF(LTRIM(RTRIM(H.description)), ''), H.shortdesc) AS hname,
                           H.headtype, ISNULL(H.displayorder, 999) AS ord,
                           CAST(SUM(ISNULL(SD.paid_amount, 0)) AS FLOAT) AS amt
                    FROM SAL_SalaryHead_Details SD
                    INNER JOIN SAL_Head_Mst H ON H.pk_headid = SD.fk_headid
                    WHERE SD.fk_salid IN ({ph}) AND ISNULL(SD.paid_amount, 0) <> 0
                      AND ISNULL(H.blocksummation, 0) = 0 AND ISNULL(H.SalRegShow_Flag, 'Y') = 'Y'
                    GROUP BY H.pk_headid, H.description, H.shortdesc, H.headtype, H.displayorder
                """, ch):
                    hid = int(hr['pk_headid'])
                    if hid in excl_contrib:
                        continue
                    bucket = earn_agg if hr['headtype'] == 'E' else ded_agg
                    prev = bucket.get(hid)
                    bucket[hid] = (int(hr['ord']), hr['hname'], (prev[2] if prev else 0.0) + float(hr['amt']))
                for lr in DB.fetch_all(f"""
                    SELECT H.pk_headid, ISNULL(NULLIF(LTRIM(RTRIM(H.description)), ''), H.shortdesc) AS hname,
                           ISNULL(H.displayorder, 999) AS ord,
                           CAST(SUM(ISNULL(SL.amount, 0)) AS FLOAT) AS amt
                    FROM SAL_SalaryLoan_Details SL
                    INNER JOIN SAL_Head_Mst H ON H.pk_headid = SL.fk_headid
                    WHERE SL.fk_salid IN ({ph}) AND ISNULL(SL.amount, 0) <> 0
                    GROUP BY H.pk_headid, H.description, H.shortdesc, H.displayorder
                """, ch):
                    hid = int(lr['pk_headid'])
                    prev = ded_agg.get(hid)
                    ded_agg[hid] = (int(lr['ord']), lr['hname'], (prev[2] if prev else 0.0) + float(lr['amt']))
                for ir in DB.fetch_all(f"""
                    SELECT H.pk_headid, ISNULL(NULLIF(LTRIM(RTRIM(H.description)), ''), H.shortdesc) AS hname,
                           ISNULL(H.displayorder, 999) AS ord,
                           CAST(SUM(ISNULL(SI.amount, 0)) AS FLOAT) AS amt
                    FROM SAL_SalaryInsurance_Details SI
                    INNER JOIN SAL_Head_Mst H ON H.pk_headid = SI.fk_headid
                    WHERE SI.fk_salid IN ({ph}) AND ISNULL(SI.amount, 0) <> 0
                    GROUP BY H.pk_headid, H.description, H.shortdesc, H.displayorder
                """, ch):
                    hid = int(ir['pk_headid'])
                    prev = ded_agg.get(hid)
                    ded_agg[hid] = (int(ir['ord']), ir['hname'], (prev[2] if prev else 0.0) + float(ir['amt']))

            tot_it = sum(r['it_amt'] for r in sals)
            earn_list = [(n, amt) for _, (_, n, amt) in sorted(earn_agg.items(), key=lambda x: (x[1][0], x[0]))]
            ded_list = [(n, amt) for _, (_, n, amt) in sorted(ded_agg.items(), key=lambda x: (x[1][0], x[0]))]
            if tot_it > 0 or not ded_list:
                ded_list.append(('Income Tax', tot_it))

            tot_earn = sum(r['gross'] for r in sals) or sum(a for _, a in earn_list)
            tot_ded = sum(r['total_ded'] for r in sals) or sum(a for _, a in ded_list)
            net_pay = sum(r['net_pay'] for r in sals) or (tot_earn - tot_ded)
            in_fav = next((r['bank_name'] for r in sals if r.get('bank_name')), 'Bank Scroll')
            out.append({
                'billno': b['billno'],
                'bill_date': b['bill_date'],
                'month_name': b['month_name'],
                'year': b['fk_yearId'],
                'fin_year': b['fin_year'],
                'controlling_office': b['controlling_office'],
                'ddo_name': b['ddo_name'],
                'tan_no': b['tan_no'],
                'scheme_code': b['scheme_code'],
                'scheme_desc': b['scheme_desc'],
                'scheme_full': f"{b['scheme_desc']} - {b['scheme_code']}".strip(' -'),
                'in_fav_bank': in_fav,
                'earn_heads': earn_list or [('Salary', tot_earn)],
                'ded_heads': ded_list,
                'total_earn': tot_earn,
                'total_ded': tot_ded,
                'net_pay': net_pay,
            })
        return out

    @staticmethod
    def get_arrear_bill_official_data(bill_id):
        """Official 2-page Establishment Bill cover sheet data for an Arrear Bill (like LTC Bills Report.pdf)."""
        bid = safe_str(bill_id, 30)
        b = DB.fetch_one("""
            SELECT B.pk_billid, B.billno,
                   CONVERT(VARCHAR(10), B.dated, 103) AS bill_date,
                   B.fk_monthId, B.fk_yearId, B.arreartype,
                   ISNULL(M.descriptiion, CAST(B.fk_monthId AS VARCHAR(10))) AS month_name,
                   ISNULL(CO.description, '') AS controlling_office,
                   ISNULL(DDO.Description, B.fk_ddoid) AS ddo_name,
                   ISNULL(DDO.TANNo, '') AS tan_no,
                   ISNULL(AH.Headcode, '') AS scheme_code,
                   ISNULL(AH.HeadDescription, '') AS scheme_desc,
                   ISNULL(AR.Remarks, ISNULL(AR.Description, 'Arrear')) AS arrear_reason
            FROM SAL_Arrear_Bill_Mst B
            LEFT JOIN Month_Mst M ON M.pk_MonthId = B.fk_monthId
            LEFT JOIN Sal_ControllingOffice_Mst CO ON CO.pk_Controllid = B.fk_Controllid
            LEFT JOIN DDO_Mst DDO ON DDO.pk_ddoid = B.fk_ddoid
            LEFT JOIN Acct_HeadCode AH ON AH.pk_anc = COALESCE(B.fk_anc_budgent, B.fk_anc)
            LEFT JOIN Sal_Arrear_Remarks_Mst AR ON CAST(B.arrearreason AS VARCHAR(50)) = CAST(AR.Pk_Rid AS VARCHAR(50))
            WHERE B.pk_billid = ?
        """, [bid])
        if not b:
            return None
        arrs = DB.fetch_all("""
            SELECT A.pk_arrearid,
                   ISNULL(NULLIF(LTRIM(RTRIM(E.manualempcode)), ''), E.empcode) AS empcode,
                   ISNULL(E.empname, '') AS empname,
                   ISNULL(BK.bankname, 'State Bank Of India') AS bankname,
                   ISNULL(BK.IFSCCode, '') AS ifsc_code,
                   ISNULL(NULLIF(LTRIM(RTRIM(A.bankacno)), ''), ISNULL(E.bankaccountno, '')) AS bankacno,
                   CAST(ISNULL(A.GrossTotal, 0) AS FLOAT) AS gross,
                   CAST(ISNULL(A.IT, 0) + ISNULL(A.CsurCharge, 0) + ISNULL(A.ECessChage, 0) AS FLOAT) AS it_amt,
                   CAST(ISNULL(A.TotalDeductions, 0) AS FLOAT) AS total_ded,
                   CAST(ISNULL(A.NetPay, 0) AS FLOAT) AS net_pay
            FROM SAL_Employee_Arrear_Mst A
            INNER JOIN SAL_Employee_Mst E ON A.fk_empid = E.pk_empid
            LEFT JOIN SAL_Bank_Mst BK ON COALESCE(A.fk_bankid, E.fk_bankid) = BK.pk_bankid
            WHERE A.fk_billid = ?
            ORDER BY BK.bankname, E.empname
        """, [bid])
        aids = [r['pk_arrearid'] for r in arrs]
        earn_list, ded_list = [], []
        if aids:
            ph = ','.join(['?'] * len(aids))
            hrows = DB.fetch_all(f"""
                SELECT H.pk_headid, ISNULL(NULLIF(LTRIM(RTRIM(H.description)), ''), H.shortdesc) AS hname,
                       H.headtype, ISNULL(H.displayorder, 999) AS ord,
                       CAST(SUM(ISNULL(AH.paid_amount, 0)) AS FLOAT) AS amt
                FROM SAL_Employee_ArrearHead_Details AH
                INNER JOIN SAL_Head_Mst H ON H.pk_headid = AH.fk_headid
                WHERE AH.fk_arrearid IN ({ph}) AND ISNULL(AH.paid_amount, 0) <> 0
                  AND H.pk_headid NOT IN (149, 114, 106)
                GROUP BY H.pk_headid, H.description, H.shortdesc, H.headtype, H.displayorder
                ORDER BY H.displayorder, H.pk_headid
            """, aids)
            for hr in hrows:
                if hr['headtype'] == 'E':
                    earn_list.append((hr['hname'], float(hr['amt'])))
                else:
                    ded_list.append((hr['hname'], float(hr['amt'])))
        tot_it = sum(r['it_amt'] for r in arrs)
        if tot_it > 0 or not ded_list:
            ded_list.append(('Income Tax', tot_it))
        tot_earn = sum(r['gross'] for r in arrs)
        tot_ded = sum(r['total_ded'] for r in arrs)
        net_pay = sum(r['net_pay'] for r in arrs)
        in_fav = next((r['bankname'] for r in arrs if r.get('bankname')), 'Bank Scroll')
        return {
            'billno': b['billno'],
            'bill_date': b['bill_date'],
            'month_name': b['month_name'],
            'year': b['fk_yearId'],
            'controlling_office': b['controlling_office'],
            'ddo_name': b['ddo_name'],
            'tan_no': b['tan_no'],
            'scheme_code': b['scheme_code'],
            'scheme_desc': b['scheme_desc'],
            'scheme_full': f"{b['scheme_desc']} - {b['scheme_code']}".strip(' -'),
            'in_fav_bank': in_fav,
            'earn_heads': earn_list or [(f"Arrear ({b['arrear_reason']})", tot_earn)],
            'ded_heads': ded_list,
            'total_earn': tot_earn,
            'total_ded': tot_ded,
            'net_pay': net_pay,
            'bank_rows': [
                {
                    **r,
                    'controlling_office': b['controlling_office'],
                    'scheme_label': f"{b['scheme_desc']} -- {b['scheme_code']}".strip(' -'),
                }
                for r in arrs
            ],
        }

    # ==========================================================================
    # LEAVE ENCASHMENT & ARREAR + BILL CREATION (4 Live Pages)
    # ==========================================================================
    @staticmethod
    def get_leave_encashment_lookups():
        return {
            'leave_types': DB.fetch_all("""
                SELECT pk_leaveid AS id, leavetype AS name
                FROM SAL_LeaveType_Mst
                WHERE fk_leavefixedid IN (2, 3) OR leavetype LIKE '%Earned%' OR leavetype LIKE '%Privilege%'
                ORDER BY leavetype
            """) or DB.fetch_all("SELECT pk_leaveid AS id, leavetype AS name FROM SAL_LeaveType_Mst ORDER BY leavetype"),
            'controlling_offices': DB.fetch_all("SELECT pk_Controllid AS id, description AS name FROM Sal_ControllingOffice_Mst ORDER BY description"),
            'locations': DB.fetch_all("SELECT pk_locid AS id, locname AS name FROM Location_Mst ORDER BY locname"),
            'departments': DB.fetch_all("SELECT pk_deptid AS id, description AS name FROM Department_Mst ORDER BY description"),
            'designations': DB.fetch_all("SELECT pk_desgid AS id, designation AS name FROM SAL_Designation_Mst ORDER BY designation"),
            'natures': DB.fetch_all("SELECT pk_natureid AS id, nature AS name FROM SAL_Nature_Mst ORDER BY nature"),
            'cities': DB.fetch_all("SELECT pk_cityid AS id, cityname AS name FROM SAL_City_Mst ORDER BY cityname"),
        }

    @staticmethod
    def get_leave_encashment_emp_info(emp_id):
        eid = safe_str(emp_id, 25)
        if not eid:
            return None
        emp = DB.fetch_one("""
            SELECT E.pk_empid, ISNULL(NULLIF(LTRIM(RTRIM(E.manualempcode)), ''), E.empcode) AS manualempcode,
                   ISNULL(E.empname, '') AS empname,
                   CASE WHEN ISNULL(DDO.Code,'') <> '' THEN '[ ' + RTRIM(DDO.Code) + ' ] ' + DDO.Description ELSE ISNULL(DDO.Description,'') END AS ddo_name,
                   ISNULL(CO.description, '') AS controlling_name,
                   ISNULL(DP.description, '') AS dept_name,
                   ISNULL(DS.designation, '') AS desig_name,
                   ISNULL(NT.nature, 'NON-TEACHING') AS emp_category,
                   CAST(ISNULL(E.curbasic, 0) AS FLOAT) AS basic_pay,
                   CAST(ISNULL(E.gradepay, 0) AS FLOAT) AS grade_pay,
                   ISNULL(E.employeeleftstatus, 'N') AS left_status,
                   ISNULL(E.fk_controllingid, '') AS fk_controllingid
            FROM SAL_Employee_Mst E
            LEFT JOIN DDO_Mst DDO ON E.fk_ddoid = DDO.pk_ddoid
            LEFT JOIN Sal_ControllingOffice_Mst CO ON E.fk_controllingid = CO.pk_Controllid
            LEFT JOIN Department_Mst DP ON E.fk_deptid = DP.pk_deptid
            LEFT JOIN SAL_Designation_Mst DS ON E.fk_desgid = DS.pk_desgid
            LEFT JOIN SAL_Nature_Mst NT ON E.fk_natureid = NT.pk_natureid
            WHERE E.pk_empid = ?
        """, [eid])
        if not emp:
            return None
        da_rate = float(DB.fetch_scalar(
            "SELECT TOP 1 ISNULL(actualrate, 58) FROM SAL_DARate_Mst WHERE ISNULL(isPension, 0) = 0 ORDER BY pk_rateid DESC"
        ) or 58.0)
        emp['da_rate'] = da_rate
        emp['monthly_da'] = round((emp['basic_pay'] + emp['grade_pay']) * da_rate / 100.0, 2)
        emp['leave_balance'] = 300.0
        emp['cashable_leaves'] = 300.0
        return emp

    @staticmethod
    def get_leave_encashment_list(emp_id='', is_arrear=False, page=1, per_page=10):
        page = max(1, safe_int(page, 1))
        per_page = max(1, min(100, safe_int(per_page, 10)))
        arr_val = 1 if is_arrear else 0
        where = "WHERE ISNULL(T.isArrear, 0) = ?"
        params = [arr_val]
        eid = safe_str(emp_id, 25)
        if eid:
            where += " AND T.fk_empid = ?"
            params.append(eid)
        total = int(DB.fetch_scalar(f"SELECT COUNT(*) FROM SAL_Leave_Encashment_Trn T {where}", params) or 0)
        offset = (page - 1) * per_page
        items = DB.fetch_all(f"""
            SELECT T.pk_encashmentid AS id, T.fk_empid,
                   ISNULL(E.empname, '') + ' [' + ISNULL(NULLIF(LTRIM(RTRIM(E.manualempcode)), ''), E.empcode) + ']' AS emp_name,
                   ISNULL(L.leavetype, 'Earned Leave') AS leave_type,
                   CASE WHEN T.encashdate IS NOT NULL THEN CONVERT(VARCHAR(10), T.encashdate, 103) ELSE '' END AS encash_date,
                   CAST(ISNULL(T.encashedleaves, 0) AS FLOAT) AS encashed_leaves,
                   CAST(ISNULL(T.totalamount, 0) AS FLOAT) AS encash_amt,
                   CAST(ISNULL(T.IncomeTax, 0) AS FLOAT) AS income_tax,
                   CAST(ISNULL(T.NetPayment, 0) AS FLOAT) AS net_amount,
                   ISNULL(T.fk_billid, '') AS fk_billid
            FROM SAL_Leave_Encashment_Trn T
            INNER JOIN SAL_Employee_Mst E ON E.pk_empid = T.fk_empid
            LEFT JOIN SAL_LeaveType_Mst L ON L.pk_leaveid = T.fk_leaveid
            {where}
            ORDER BY T.pk_encashmentid DESC
            OFFSET ? ROWS FETCH NEXT ? ROWS ONLY
        """, params + [offset, per_page])
        return items, total

    @staticmethod
    def get_leave_encashment_by_id(pk_id):
        pid = safe_int(pk_id, 0)
        if not pid:
            return None
        return DB.fetch_one("""
            SELECT pk_encashmentid AS id, fk_empid, fk_leaveid, ISNULL(fk_billid, '') AS fk_billid,
                   CASE WHEN encashdate IS NOT NULL THEN CONVERT(VARCHAR(10), encashdate, 103) ELSE '' END AS encash_date,
                   CAST(ISNULL(encashedleaves, 0) AS FLOAT) AS encashed_leaves,
                   CAST(ISNULL(BasicPay, 0) AS FLOAT) AS basic_pay,
                   CAST(ISNULL(GradePay, 0) AS FLOAT) AS grade_pay,
                   CAST(ISNULL(DearnesAllowance, 0) AS FLOAT) AS da_val,
                   CAST(ISNULL(SpecialPay, 0) AS FLOAT) AS special_pay,
                   CAST(ISNULL(PersonalPay, 0) AS FLOAT) AS personal_pay,
                   CAST(ISNULL(DrawnPayamount, 0) AS FLOAT) AS drawn_pay,
                   CAST(ISNULL(DrawnDAamount, 0) AS FLOAT) AS drawn_da,
                   CAST(ISNULL(payamount, 0) AS FLOAT) AS pay_amt,
                   CAST(ISNULL(daamount, 0) AS FLOAT) AS da_amt,
                   CAST(ISNULL(totalamount, 0) AS FLOAT) AS total_amt,
                   ISNULL(IncomTaxPercent, 0) AS it_pct,
                   CAST(ISNULL(IncomeTax, 0) AS FLOAT) AS it_amt,
                   CAST(ISNULL(NetPayment, 0) AS FLOAT) AS net_amt,
                   ISNULL(remarks, '') AS remarks
            FROM SAL_Leave_Encashment_Trn WHERE pk_encashmentid = ?
        """, [pid])

    @staticmethod
    def save_leave_encashment(form_data, user_id, is_arrear=False):
        pk_id = safe_int(form_data.get('pk_id'), 0)
        eid = safe_str(form_data.get('emp_id'), 25)
        leave_id = safe_int(form_data.get('leave_id'), 2) or 2
        enc_dt_iso = safe_date_iso(form_data.get('encash_date'))
        leaves = round(safe_float(form_data.get('encashed_leaves'), 0.0), 2)
        it_pct = safe_int(form_data.get('it_pct'), 0)
        remarks = safe_str(form_data.get('remarks'), 200)

        if not eid:
            return False, 'Employee is required.'
        if not enc_dt_iso:
            return False, 'Valid Encashment Date is required.'
        if leaves <= 0 or leaves > 300:
            return False, 'Leaves to be Encashed must be between 1 and 300.'

        emp_info = HrmsPayrollModel.get_leave_encashment_emp_info(eid)
        if not emp_info:
            return False, 'Employee not found.'

        if is_arrear:
            bp = round(safe_float(form_data.get('basic_pay'), emp_info['basic_pay']), 2)
            gp = round(safe_float(form_data.get('grade_pay'), emp_info['grade_pay']), 2)
            da_in = round(safe_float(form_data.get('da_val'), emp_info['monthly_da']), 2)
            sp = round(safe_float(form_data.get('special_pay'), 0.0), 2)
            pp = round(safe_float(form_data.get('personal_pay'), 0.0), 2)
            drw_pay = round(safe_float(form_data.get('drawn_pay'), 0.0), 2)
            drw_da = round(safe_float(form_data.get('drawn_da'), 0.0), 2)
            due_pay = round((bp + gp + sp + pp) * leaves / 30.0)
            due_da = round(da_in * leaves / 30.0)
            pay_amt = round(due_pay - drw_pay, 2)
            da_amt = round(due_da - drw_da, 2)
        else:
            bp = emp_info['basic_pay']
            gp = emp_info['grade_pay']
            da_in = None
            sp = 0.0
            pp = 0.0
            drw_pay = None
            drw_da = None
            pay_amt = round((bp + gp) * leaves / 30.0)
            da_amt = round(pay_amt * emp_info['da_rate'] / 100.0)

        # Allow explicit form-calculated values if present & positive, else use computed
        tot_amt = round(pay_amt + da_amt, 2)
        it_amt = round(tot_amt * it_pct / 100.0) if it_pct > 0 else round(safe_float(form_data.get('it_amt'), 0.0), 2)
        net_amt = round(tot_amt - it_amt, 2)

        dt_obj = datetime.strptime(enc_dt_iso, '%Y-%m-%d')
        fin_id = HrmsPayrollModel._resolve_fin_id_for_month(dt_obj.month, dt_obj.year)
        uid = safe_str(user_id, 15) or 'CO-1'
        did = date_id_15()

        if pk_id:
            existing = DB.fetch_one("SELECT fk_billid FROM SAL_Leave_Encashment_Trn WHERE pk_encashmentid = ?", [pk_id])
            if existing and str(existing.get('fk_billid') or '').strip():
                return False, 'Cannot edit: Leave Encashment bill has already been created.'
            DB.execute(
                """
                UPDATE SAL_Leave_Encashment_Trn
                SET fk_leaveid=?, fk_monthid=?, fk_yearid=?, fk_finid=?, encashdate=?, encashedleaves=?,
                    BasicPay=?, GradePay=?, DearnesAllowance=?, SpecialPay=?, PersonalPay=?,
                    DrawnPayamount=?, DrawnDAamount=?, payamount=?, daamount=?, totalamount=?,
                    IncomTaxPercent=?, IncomeTax=?, NetPayment=?, remarks=?, fk_updUserID=?, fk_updDateID=?
                WHERE pk_encashmentid=?
                """,
                [
                    leave_id, dt_obj.month, dt_obj.year, fin_id, enc_dt_iso, leaves,
                    bp if is_arrear else None, gp if is_arrear else None, da_in,
                    sp if is_arrear else None, pp if is_arrear else None,
                    drw_pay, drw_da, pay_amt, da_amt, tot_amt,
                    it_pct, it_amt, net_amt, remarks, uid, did, pk_id,
                ],
            )
            return True, f"Leave Encashment {'Arrear ' if is_arrear else ''}updated successfully (Net: {net_amt:.2f})."

        DB.execute(
            """
            INSERT INTO SAL_Leave_Encashment_Trn (
                fk_billid, fk_leaveid, fk_Controllid, fk_empid, fk_finid, fk_monthid, fk_yearid,
                encashdate, LeftStatus, isArrear, encashedleaves,
                BasicPay, GradePay, DearnesAllowance, SpecialPay, PersonalPay, NonPracticeAllowance,
                DrawnPayamount, DrawnDAamount, payamount, daamount, totalamount,
                IncomTaxPercent, IncomeTax, ECessCharge, NetPayment, remarks,
                fk_insUserID, fk_updUserID, fk_insDateID, fk_updDateID
            ) VALUES (
                NULL, ?, ?, ?, ?, ?, ?,
                ?, ?, ?, ?,
                ?, ?, ?, ?, ?, NULL,
                ?, ?, ?, ?, ?,
                ?, ?, 0, ?, ?,
                ?, ?, ?, ?
            )
            """,
            [
                leave_id, emp_info.get('fk_controllingid'), eid, fin_id, dt_obj.month, dt_obj.year,
                enc_dt_iso, emp_info.get('left_status') or 'N', 1 if is_arrear else 0, leaves,
                bp if is_arrear else None, gp if is_arrear else None, da_in,
                sp if is_arrear else None, pp if is_arrear else None,
                drw_pay, drw_da, pay_amt, da_amt, tot_amt,
                it_pct, it_amt, net_amt, remarks,
                uid, uid, did, did,
            ],
        )
        return True, f"Leave Encashment {'Arrear ' if is_arrear else ''}saved successfully (Net: {net_amt:.2f})."

    @staticmethod
    def delete_leave_encashment(pk_id):
        pid = safe_int(pk_id, 0)
        if not pid:
            return False, 'Invalid record ID.'
        row = DB.fetch_one("SELECT pk_encashmentid, ISNULL(fk_billid, '') AS bid FROM SAL_Leave_Encashment_Trn WHERE pk_encashmentid = ?", [pid])
        if not row:
            return False, 'Record not found.'
        if str(row.get('bid') or '').strip():
            return False, 'Cannot delete: Leave Encashment bill has already been created.'
        DB.execute("DELETE FROM SAL_Leave_Encashment_Trn WHERE pk_encashmentid = ?", [pid])
        return True, 'Leave Encashment record deleted successfully.'

    @staticmethod
    def get_pl_bill_view_data(filters, is_arrear=False):
        month = safe_int(filters.get('month'), 0)
        year = safe_int(filters.get('year'), 0)
        if not (1 <= month <= 12 and year > 0):
            return [], []
        arr_val = 1 if is_arrear else 0
        emp_sql = """
            SELECT T.pk_encashmentid, T.fk_empid,
                   ISNULL(NULLIF(LTRIM(RTRIM(E.manualempcode)), ''), E.empcode) AS empcode,
                   ISNULL(E.empname, '') AS empname,
                   ISNULL(DS.designation, '') AS designation,
                   ISNULL(F.fundtype, '') AS fund_type,
                   ISNULL(A.Headcode, '') AS bud_head,
                   CAST(ISNULL(T.totalamount, 0) AS FLOAT) AS encash_amt,
                   CAST(ISNULL(T.IncomeTax, 0) AS FLOAT) AS income_tax,
                   CAST(ISNULL(T.NetPayment, 0) AS FLOAT) AS net_amt
            FROM SAL_Leave_Encashment_Trn T
            INNER JOIN SAL_Employee_Mst E ON E.pk_empid = T.fk_empid
            LEFT JOIN SAL_Designation_Mst DS ON E.fk_desgid = DS.pk_desgid
            LEFT JOIN fundtype_master F ON E.fk_fundid = F.pk_fundid
            LEFT JOIN Acct_HeadCode A ON E.fk_anc = A.pk_anc
            WHERE (T.fk_billid IS NULL OR LTRIM(RTRIM(T.fk_billid)) = '')
              AND ISNULL(T.isArrear, 0) = ?
              AND T.fk_monthid = ?
              AND T.fk_yearid = ?
        """
        ep = [arr_val, month, year]
        if safe_str(filters.get('fund_id'), 25):
            emp_sql += " AND E.fk_fundid = ?"
            ep.append(safe_str(filters.get('fund_id'), 25))
        emp_sql += " ORDER BY E.empname"
        emps = DB.fetch_all(emp_sql, ep)

        bills = DB.fetch_all("""
            SELECT B.pk_billid, ISNULL(B.billno, '') AS billno,
                   ISNULL(A.Headcode, '') AS bud_head,
                   ISNULL(B.manualbillno, '') AS manualbillno,
                   CASE WHEN B.dated IS NOT NULL THEN CONVERT(VARCHAR(10), B.dated, 103) ELSE '' END AS bill_date,
                   ISNULL(B.lock, 0) AS locked,
                   CAST(ISNULL((SELECT SUM(ISNULL(T.totalamount, 0)) FROM SAL_Leave_Encashment_Trn T WHERE T.fk_billid = B.pk_billid), 0) AS FLOAT) AS encash_amt,
                   CAST(ISNULL((SELECT SUM(ISNULL(T.IncomeTax, 0)) FROM SAL_Leave_Encashment_Trn T WHERE T.fk_billid = B.pk_billid), 0) AS FLOAT) AS income_tax,
                   CAST(ISNULL((SELECT SUM(ISNULL(R.amount, 0)) FROM SAL_Gratuity_Recovery_dtl R WHERE R.fk_billid = B.pk_billid), 0) AS FLOAT) AS recovery_amt,
                   CAST(ISNULL((SELECT SUM(ISNULL(T.NetPayment, 0)) FROM SAL_Leave_Encashment_Trn T WHERE T.fk_billid = B.pk_billid), 0)
                        - ISNULL((SELECT SUM(ISNULL(R.amount, 0)) FROM SAL_Gratuity_Recovery_dtl R WHERE R.fk_billid = B.pk_billid), 0) AS FLOAT) AS net_amt
            FROM SAL_PLEncashment_Bill_Mst B
            LEFT JOIN Acct_HeadCode A ON ISNULL(B.fk_anc_bill, B.fk_anc) = A.pk_anc
            WHERE ISNULL(B.isArrear, 0) = ?
              AND B.fk_monthId = ?
              AND B.fk_yearId = ?
            ORDER BY B.dated DESC, B.pk_billid DESC
        """, [arr_val, month, year])
        return emps, bills

    @staticmethod
    def create_pl_encashment_bill(encash_ids, filters, form_data, user_id, is_arrear=False):
        clean_ids = [safe_int(x, 0) for x in (encash_ids or []) if safe_int(x, 0) > 0]
        if not clean_ids:
            return False, None, 'Please select at least one employee from List of Employee (Leave Encashment Process).'
        bill_ddo = safe_str(filters.get('bill_ddo_id'), 25)
        bddo = safe_str(filters.get('budget_ddo_id'), 25)
        sub_dept = safe_int(filters.get('sub_dept_id'), 0)
        fid = safe_str(filters.get('fund_id'), 25) or 'VC-3'
        scheme_id = safe_int(filters.get('scheme_id'), 0)
        soe_id = safe_int(filters.get('soe_id'), 0)
        month = safe_int(filters.get('month'), 0)
        year = safe_int(filters.get('year'), 0)
        bill_date_iso = safe_date_iso(filters.get('bill_date'))
        in_fav = safe_str(form_data.get('in_favour_of'), 200)
        sub_voucher = safe_str(form_data.get('sub_voucher_no'), 50)
        remarks = safe_str(form_data.get('remarks'), 250)

        if not (bill_ddo and bddo and sub_dept > 0 and scheme_id > 0 and soe_id > 0
                and 1 <= month <= 12 and year > 0 and bill_date_iso and in_fav):
            return False, None, 'All mandatory (*) fields (Bill Dept, Budget Dept, Sub-Dept, Scheme, SOE, Month, Year, Bill Date, In Favour Of) are required.'

        ph = ','.join(['?'] * len(clean_ids))
        elig = DB.fetch_all(
            f"SELECT pk_encashmentid, fk_empid, ISNULL(totalamount,0) AS tot, ISNULL(IncomeTax,0) AS it_v, ISNULL(NetPayment,0) AS net "
            f"FROM SAL_Leave_Encashment_Trn WHERE pk_encashmentid IN ({ph}) AND (fk_billid IS NULL OR LTRIM(RTRIM(fk_billid))='')",
            clean_ids,
        )
        if not elig:
            return False, None, 'No eligible unbilled Leave Encashment records found.'

        gross = round(sum(float(r['tot']) for r in elig), 2)
        tax = round(sum(float(r['it_v']) for r in elig), 2)

        rec_amts = form_data.getlist('rec_amt') if hasattr(form_data, 'getlist') else []
        rec_depts = form_data.getlist('rec_dept_id') if hasattr(form_data, 'getlist') else []
        rec_rems = form_data.getlist('rec_remarks') if hasattr(form_data, 'getlist') else []
        rec_items = []
        rec_total = 0.0
        for idx, ra in enumerate(rec_amts):
            v = round(safe_float(ra, 0.0), 2)
            if v > 0:
                rec_total = round(rec_total + v, 2)
                rec_items.append((elig[0]['fk_empid'], v, safe_str(rec_depts[idx] if idx < len(rec_depts) else '', 15) or None,
                                  safe_str(rec_rems[idx] if idx < len(rec_rems) else '', 255)))
        net = round(gross - tax - rec_total, 2)

        fund_name = safe_str(DB.fetch_scalar("SELECT fundtype FROM fundtype_master WHERE pk_fundid = ?", [fid]) or 'Plan', 20).replace(' ', '')
        head_code = safe_str(DB.fetch_scalar("SELECT Headcode FROM Acct_HeadCode WHERE pk_anc = ?", [scheme_id]) or str(scheme_id), 20)
        ctrl_id = DB.fetch_scalar("SELECT fk_Controllid FROM DDO_Mst WHERE pk_ddoid = ?", [bill_ddo]) or ''
        alias = safe_str(DB.fetch_scalar("SELECT Alias FROM Sal_ControllingOffice_Mst WHERE pk_Controllid = ?", [ctrl_id]) or 'COMP', 15)
        tag = 'PL_ARR' if is_arrear else 'PL'
        prefix = f"{month}-{year}-{fund_name}-{head_code}-{alias}-{tag}-"
        bill_no = HrmsPayrollModel._next_bill_seq_no('SAL_PLEncashment_Bill_Mst', 'billno', prefix)

        pl_bill_id = next_prefixed_id('SAL_PLEncashment_Bill_Mst', 'pk_billid', 'CO-')
        acc_bill_id = next_prefixed_id('Acct_Bill_Master', 'Pk_BillId', 'CO-')
        fin_id = HrmsPayrollModel._resolve_fin_id_for_month(month, year)
        uid = safe_str(user_id, 15) or 'CO-1'
        did = date_id_15()
        loc_id = DB.fetch_scalar("SELECT TOP 1 fk_locid FROM DDO_Loc_Mapping WHERE fk_ddoid = ?", [bill_ddo]) or ''

        DB.execute(
            """
            INSERT INTO Acct_Bill_Master (
                Pk_BillId, Fk_BillTypeId, Fk_FundId, Fk_Anc, fk_locid, Fk_FinId,
                Fk_SectorId, Fk_ddoId, Fk_BudgetHeadId, Remarks, ManualVoucherNo, ManualBillNo,
                BillDate, CreateBillDate, BillAmount, TaxTotal, Fk_InsUserId, Fk_UpdUserId,
                CreatedTime, ModifiedTime, AutogenerateBillNo, IsSenttoAcc, fk_insDateID, fk_updDateID,
                GrossBillAmount, IsBillSubmit, IsFinalApproved, IsReject, PER_Adjustment_Status,
                Fk_MonthId, Fk_YearId, InFavourOf, fk_APPDDOID
            ) VALUES (
                ?, 9, ?, ?, ?, ?,
                ?, ?, ?, ?, ?, ?,
                ?, GETDATE(), ?, ?, ?, ?,
                GETDATE(), GETDATE(), ?, 0, ?, ?,
                ?, 0, 0, 0, 'P',
                ?, ?, ?, ?
            )
            """,
            [
                acc_bill_id, fid, scheme_id, loc_id, fin_id,
                sub_dept, bddo, soe_id, remarks, sub_voucher, bill_no,
                bill_date_iso, net, tax, uid, uid,
                bill_no, did, did,
                gross, month, year, in_fav, bill_ddo,
            ],
        )

        DB.execute(
            """
            INSERT INTO SAL_PLEncashment_Bill_Mst (
                pk_billid, billno, manualbillno, dated, fk_monthId, fk_yearId, fk_finid,
                fk_Controllid, fk_ddoid, fk_locid, fk_fundid, fk_anc, fk_fundid_bill, fk_anc_bill,
                passed, acctran, lock, sallock, epflock, remarks,
                fk_insUserID, fk_updUserID, fk_insDateID, fk_updDateID, isArrear
            ) VALUES (
                ?, ?, ?, ?, ?, ?, ?,
                ?, ?, ?, ?, ?, ?, ?,
                0, 0, 0, 0, 0, ?,
                ?, ?, ?, ?, ?
            )
            """,
            [
                pl_bill_id, bill_no, acc_bill_id, bill_date_iso, month, year, fin_id,
                ctrl_id, bill_ddo, loc_id, fid, scheme_id, fid, scheme_id,
                remarks, uid, uid, did, did, 1 if is_arrear else 0,
            ],
        )

        elig_ids = [r['pk_encashmentid'] for r in elig]
        ph2 = ','.join(['?'] * len(elig_ids))
        DB.execute(
            f"UPDATE SAL_Leave_Encashment_Trn SET fk_billid = ?, fk_updUserID = ?, fk_updDateID = ? WHERE pk_encashmentid IN ({ph2})",
            [pl_bill_id, uid, did] + elig_ids,
        )
        for (reid, ramt, rdept, rrem) in rec_items:
            DB.execute(
                "INSERT INTO SAL_Gratuity_Recovery_dtl (fk_empid, fk_billid, amount, fk_deptid, fk_headid, Remarks) VALUES (?, ?, ?, ?, NULL, ?)",
                [reid, pl_bill_id, ramt, rdept, rrem],
            )
        return True, pl_bill_id, f"Leave Encashment {'Arrear ' if is_arrear else ''}Bill {bill_no} created successfully (Net: {net:.2f})."

    @staticmethod
    def search_pl_bills_live(sfilters, is_arrear=False):
        sql = """
            SELECT B.pk_billid AS id,
                   CASE WHEN A.BillDate IS NOT NULL THEN CONVERT(VARCHAR(10), A.BillDate, 103)
                        WHEN B.dated IS NOT NULL THEN CONVERT(VARCHAR(10), B.dated, 103) ELSE '' END AS bill_date,
                   ISNULL(B.billno, '') AS bill_no,
                   ISNULL(B.lock, 0) AS locked,
                   CAST(ISNULL((SELECT SUM(ISNULL(T.totalamount, 0)) FROM SAL_Leave_Encashment_Trn T WHERE T.fk_billid = B.pk_billid), ISNULL(A.GrossBillAmount, 0)) AS FLOAT) AS gross_amt,
                   CAST(ISNULL((SELECT SUM(ISNULL(T.IncomeTax, 0)) FROM SAL_Leave_Encashment_Trn T WHERE T.fk_billid = B.pk_billid), 0) AS FLOAT) AS income_tax,
                   CAST(ISNULL((SELECT SUM(ISNULL(R.amount, 0)) FROM SAL_Gratuity_Recovery_dtl R WHERE R.fk_billid = B.pk_billid), 0) AS FLOAT) AS recovery_amt,
                   CAST(ISNULL((SELECT SUM(ISNULL(T.NetPayment, 0)) FROM SAL_Leave_Encashment_Trn T WHERE T.fk_billid = B.pk_billid), ISNULL(A.BillAmount, 0))
                        - ISNULL((SELECT SUM(ISNULL(R.amount, 0)) FROM SAL_Gratuity_Recovery_dtl R WHERE R.fk_billid = B.pk_billid), 0) AS FLOAT) AS net_amt
            FROM SAL_PLEncashment_Bill_Mst B
            LEFT JOIN Acct_Bill_Master A ON A.Pk_BillId = B.manualbillno
            WHERE 1=1
        """
        params = []
        fdt = safe_date_iso(sfilters.get('s_from_date'))
        tdt = safe_date_iso(sfilters.get('s_to_date'))
        if fdt:
            sql += " AND ISNULL(A.BillDate, B.dated) >= ?"
            params.append(fdt)
        if tdt:
            sql += " AND ISNULL(A.BillDate, B.dated) <= ?"
            params.append(tdt)
        if safe_str(sfilters.get('s_ddo_id'), 25):
            sddo = safe_str(sfilters.get('s_ddo_id'), 25)
            sql += " AND (B.fk_ddoid = ? OR ISNULL(A.Fk_ddoId, '') = ? OR ISNULL(A.fk_APPDDOID, '') = ?)"
            params.extend([sddo, sddo, sddo])
        if safe_int(sfilters.get('s_sub_dept_id'), 0) > 0:
            sql += " AND A.Fk_SectorId = ?"
            params.append(safe_int(sfilters.get('s_sub_dept_id'), 0))
        if safe_str(sfilters.get('s_fund_id'), 25):
            sql += " AND ISNULL(A.Fk_FundId, B.fk_fundid) = ?"
            params.append(safe_str(sfilters.get('s_fund_id'), 25))
        if safe_int(sfilters.get('s_scheme_id'), 0) > 0:
            sql += " AND ISNULL(A.Fk_Anc, B.fk_anc_bill) = ?"
            params.append(safe_int(sfilters.get('s_scheme_id'), 0))
        if safe_int(sfilters.get('s_soe_id'), 0) > 0:
            ssoe = safe_int(sfilters.get('s_soe_id'), 0)
            sql += " AND (A.Fk_BudgetHeadId = ? OR EXISTS (SELECT 1 FROM Acct_BillBudgetHead_Trn BT WHERE BT.fk_billid = A.Pk_BillId AND BT.fk_budgetheadid = ?))"
            params.extend([ssoe, ssoe])
        if safe_str(sfilters.get('s_bill_no'), 100):
            sql += " AND B.billno LIKE ?"
            params.append(f"%{safe_str(sfilters.get('s_bill_no'), 100)}%")
        if safe_str(sfilters.get('s_manual_bill'), 100):
            sql += " AND ISNULL(A.ManualBillNo, B.manualbillno) LIKE ?"
            params.append(f"%{safe_str(sfilters.get('s_manual_bill'), 100)}%")
        if safe_str(sfilters.get('s_bill_amt'), 20):
            sql += " AND ISNULL(A.BillAmount, 0) = ?"
            params.append(safe_float(sfilters.get('s_bill_amt'), 0.0))
        sql += " ORDER BY CONVERT(VARCHAR(10), ISNULL(A.BillDate, B.dated), 103) ASC, B.billno ASC"
        return DB.fetch_all(sql, params)

    @staticmethod
    def get_pl_bill_detail(pl_bill_id):
        pid = safe_str(pl_bill_id, 25)
        if not pid:
            return None
        return DB.fetch_one("""
            SELECT B.pk_billid, ISNULL(B.billno, '') AS billno,
                   ISNULL(AH.Headcode, '') AS bud_head,
                   ISNULL(A.ManualBillNo, '') AS manualbillno,
                   CASE WHEN A.BillDate IS NOT NULL THEN CONVERT(VARCHAR(10), A.BillDate, 103)
                        WHEN B.dated IS NOT NULL THEN CONVERT(VARCHAR(10), B.dated, 103) ELSE '' END AS bill_date,
                   ISNULL(A.fk_APPDDOID, ISNULL(B.fk_ddoid, '')) AS bill_ddo_id,
                   ISNULL(A.Fk_ddoId, '') AS budget_ddo_id,
                   ISNULL(CAST(A.Fk_SectorId AS VARCHAR(20)), '') AS sub_dept_id,
                   ISNULL(A.Fk_FundId, ISNULL(B.fk_fundid_bill, ISNULL(B.fk_fundid, ''))) AS fund_id,
                   ISNULL(CAST(ISNULL(A.Fk_Anc, B.fk_anc_bill) AS VARCHAR(20)), '') AS scheme_id,
                   COALESCE(
                       CAST(A.Fk_BudgetHeadId AS VARCHAR(20)),
                       (SELECT TOP 1 CAST(BT.fk_budgetheadid AS VARCHAR(20)) FROM Acct_BillBudgetHead_Trn BT WHERE BT.fk_billid = A.Pk_BillId),
                       ''
                   ) AS soe_id,
                   ISNULL(B.fk_monthId, A.Fk_MonthId) AS month,
                   ISNULL(B.fk_yearId, A.Fk_YearId) AS year,
                   ISNULL(A.InFavourOf, '') AS in_favour_of,
                   ISNULL(A.ManualVoucherNo, '') AS sub_voucher_no,
                   ISNULL(A.Remarks, ISNULL(B.remarks, '')) AS remarks,
                   ISNULL(B.lock, 0) AS locked,
                   CAST(ISNULL((SELECT SUM(ISNULL(T.totalamount, 0)) FROM SAL_Leave_Encashment_Trn T WHERE T.fk_billid = B.pk_billid), ISNULL(A.GrossBillAmount, 0)) AS FLOAT) AS encash_amt,
                   CAST(ISNULL((SELECT SUM(ISNULL(T.IncomeTax, 0)) FROM SAL_Leave_Encashment_Trn T WHERE T.fk_billid = B.pk_billid), 0) AS FLOAT) AS income_tax,
                   CAST(ISNULL((SELECT SUM(ISNULL(R.amount, 0)) FROM SAL_Gratuity_Recovery_dtl R WHERE R.fk_billid = B.pk_billid), 0) AS FLOAT) AS recovery_amt,
                   CAST(ISNULL((SELECT SUM(ISNULL(T.NetPayment, 0)) FROM SAL_Leave_Encashment_Trn T WHERE T.fk_billid = B.pk_billid), ISNULL(A.BillAmount, 0))
                        - ISNULL((SELECT SUM(ISNULL(R.amount, 0)) FROM SAL_Gratuity_Recovery_dtl R WHERE R.fk_billid = B.pk_billid), 0) AS FLOAT) AS net_amt
            FROM SAL_PLEncashment_Bill_Mst B
            LEFT JOIN Acct_Bill_Master A ON A.Pk_BillId = B.manualbillno
            LEFT JOIN Acct_HeadCode AH ON AH.pk_anc = B.fk_anc
            WHERE B.pk_billid = ?
        """, [pid])

    @staticmethod
    def delete_pl_bill(pl_bill_id, user_id):
        pid = safe_str(pl_bill_id, 25)
        row = DB.fetch_one("SELECT pk_billid, billno, manualbillno, ISNULL(lock,0) AS lk, ISNULL(acctran,0) AS ac FROM SAL_PLEncashment_Bill_Mst WHERE pk_billid = ?", [pid])
        if not row:
            return False, 'Leave Encashment bill not found.'
        if row.get('lk') or row.get('ac'):
            return False, f"Cannot delete: Bill {row['billno']} is already locked or sent to accounts."
        DB.execute("UPDATE SAL_Leave_Encashment_Trn SET fk_billid = NULL, fk_updUserID = ? WHERE fk_billid = ?", [safe_str(user_id, 15) or 'CO-1', pid])
        DB.execute("DELETE FROM SAL_Gratuity_Recovery_dtl WHERE fk_billid = ?", [pid])
        DB.execute("DELETE FROM SAL_PLEncashment_Bill_Mst WHERE pk_billid = ?", [pid])
        if row.get('manualbillno'):
            DB.execute("DELETE FROM Acct_Bill_Master WHERE Pk_BillId = ? AND ISNULL(IsBillSubmit, 0) = 0", [row['manualbillno']])
        return True, f"Leave Encashment Bill {row['billno']} deleted successfully."

    @staticmethod
    def get_pl_bill_print_data(pl_bill_id):
        pid = safe_str(pl_bill_id, 25)
        mst = DB.fetch_one("""
            SELECT pk_billid, billno, manualbillno,
                   CASE WHEN dated IS NOT NULL THEN CONVERT(VARCHAR(10), dated, 103) ELSE '' END AS bill_date,
                   ISNULL(remarks, '') AS remarks, ISNULL(isArrear, 0) AS is_arrear
            FROM SAL_PLEncashment_Bill_Mst WHERE pk_billid = ?
        """, [pid])
        if not mst:
            return None
        emps = DB.fetch_all("""
            SELECT ISNULL(NULLIF(LTRIM(RTRIM(E.manualempcode)), ''), E.empcode) AS empcode,
                   ISNULL(E.empname, '') AS empname, ISNULL(DS.designation, '') AS designation,
                   ISNULL(BK.bankname, '') AS bank_name, ISNULL(E.bankaccountno, '') AS account_no,
                   CAST(ISNULL(T.encashedleaves,0) AS FLOAT) AS leaves,
                   CAST(ISNULL(T.payamount,0) AS FLOAT) AS pay_amt,
                   CAST(ISNULL(T.daamount,0) AS FLOAT) AS da_amt,
                   CAST(ISNULL(T.totalamount,0) AS FLOAT) AS total_amt,
                   CAST(ISNULL(T.IncomeTax,0) AS FLOAT) AS it_amt,
                   CAST(ISNULL(T.NetPayment,0) AS FLOAT) AS net_amt
            FROM SAL_Leave_Encashment_Trn T
            INNER JOIN SAL_Employee_Mst E ON E.pk_empid = T.fk_empid
            LEFT JOIN SAL_Designation_Mst DS ON E.fk_desgid = DS.pk_desgid
            LEFT JOIN SAL_Bank_Mst BK ON E.fk_bankid = BK.pk_bankid
            WHERE T.fk_billid = ?
            ORDER BY E.empname
        """, [pid])
        return {'master': mst, 'employees': emps}

    # ==========================================================================
    # SHARED ACCOUNTING BILL HELPERS (FMA Step1/Step2/Arrear, Loan/Advance, Marriage, Education)
    # ==========================================================================
    _SPECIAL_BILL_TAGS = {
        16: 'FES',
        18: 'FMA',
        20: 'WHL',
        24: 'MRG',
        26: 'EDA',
        38: 'FMA/AR',
    }
    _SPECIAL_BILL_NAMES = {
        16: 'Festival Advance',
        18: 'Fixed Medical Allowance',
        20: 'Wheat Loan Advance',
        24: 'Marriage Loan',
        26: 'Education Allowance',
        38: 'Fixed Medical Allowance Arrear',
    }
    _ALLOWED_UPLOAD_EXTS = {'.pdf', '.jpg', '.jpeg', '.png', '.doc', '.docx', '.xls', '.xlsx'}
    _BILL_UPLOAD_DIR = os.path.join('D:\\hau_erp', 'app', 'static', 'uploads', 'bills')
    _WHITELIST_DETAIL_TABLES = {
        'Acct_Medical_Bill': 'fk_billId',
        'Acct_FixedMedical_Allowance_Arrear': 'fk_billId',
        'Acct_Salloan_Gratuity_Bill': 'fk_BillId',
        'sal_education_allowance_details': 'fk_billId',
        'SAL_education_allowance_chiled_detail': 'fk_billId',
        'ACCT_EDAIT_BillDetails': 'fk_billid',
    }

    @staticmethod
    def generate_special_acct_bill_no(budget_ddo_id, sub_dept_id, bill_type_id, bill_date_iso=None):
        bddo = safe_str(budget_ddo_id, 25)
        sid = safe_int(sub_dept_id, 0)
        bt = safe_int(bill_type_id, 0)
        tag = HrmsPayrollModel._SPECIAL_BILL_TAGS.get(bt, 'BIL')
        ddo_alias = safe_str(DB.fetch_scalar("SELECT ISNULL(NULLIF(LTRIM(RTRIM(ddoAlias)),''), 'CU') FROM DDO_Mst WHERE pk_ddoid = ?", [bddo]) or 'CU', 12)
        sec_alias = safe_str(DB.fetch_scalar("SELECT ISNULL(NULLIF(LTRIM(RTRIM(SectorAlias)),''), '-') FROM BMS_Sector_Mst WHERE Pk_SectorId = ?", [sid]) or '-', 15) if sid else '-'

        dt = None
        if bill_date_iso:
            try:
                dt = datetime.strptime(bill_date_iso, '%Y-%m-%d')
            except Exception:
                dt = None
        if not dt:
            dt = datetime.now()
        fy_start = dt.year if dt.month >= 4 else dt.year - 1
        fy_short = f"{str(fy_start)[-2:]}{str(fy_start + 1)[-2:]}"
        prefix = f"{ddo_alias}/{sec_alias}/{tag}/{fy_short}-"
        cnt = int(DB.fetch_scalar(
            "SELECT COUNT(*) FROM Acct_Bill_Master WHERE Fk_BillTypeId = ? AND (AutogenerateBillNo LIKE ? OR ManualBillNo LIKE ?)",
            [bt, prefix + '%', prefix + '%'],
        ) or 0)
        return f"{prefix}{cnt + 1}"

    @staticmethod
    def get_acct_bill_budget_summary(bddo='', sub_dept_id='', fund_id='', scheme_id='', soe_id='', fin_id=''):
        fid_fin = safe_str(fin_id, 15) or HrmsPayrollModel.get_active_fin_id()
        ddo = safe_str(bddo, 25)
        sid = safe_int(sub_dept_id, 0)
        fund = safe_str(fund_id, 25)
        anc = safe_int(scheme_id, 0)
        soe = safe_int(soe_id, 0)
        if not (ddo and fund and anc):
            return {'alloted': 0.0, 'expense': 0.0, 'advance': 0.0, 'provision': 0.0, 'balance': 0.0}

        exp_where = ["M.Fk_ddoId = ?", "M.Fk_FundId = ?", "M.Fk_Anc = ?", "M.Fk_FinId = ?", "ISNULL(M.IsReject, 0) = 0"]
        exp_params = [ddo, fund, anc, fid_fin]
        if sid:
            exp_where.append("M.Fk_SectorId = ?")
            exp_params.append(sid)
        if soe:
            exp_where.append("(M.Fk_BudgetHeadId = ? OR EXISTS (SELECT 1 FROM Acct_BillBudgetHead_Trn BT WHERE BT.fk_billid = M.Pk_BillId AND BT.fk_budgetheadid = ?))")
            exp_params.extend([soe, soe])

        exp_row = DB.fetch_one(f"""
            SELECT CAST(ISNULL(SUM(CASE WHEN ISNULL(T.IsAdvance, 0) = 0 THEN ISNULL(M.BillAmount, 0) ELSE 0 END), 0) AS FLOAT) AS expense,
                   CAST(ISNULL(SUM(CASE WHEN ISNULL(T.IsAdvance, 0) = 1 THEN ISNULL(M.BillAmount, 0) ELSE 0 END), 0) AS FLOAT) AS advance
            FROM Acct_Bill_Master M
            LEFT JOIN Acct_BillType_Mst T ON M.Fk_BillTypeId = T.pk_billTypeId
            WHERE {' AND '.join(exp_where)}
        """, exp_params) or {'expense': 0.0, 'advance': 0.0}

        prov_where = ["fk_ddoId = ?", "fk_fundTypeId = ?", "fk_anc = ?", "fk_finId = ?"]
        prov_params = [ddo, fund, anc, fid_fin]
        if sid:
            prov_where.append("fk_sectorId = ?")
            prov_params.append(sid)
        if soe:
            prov_where.append("Fk_BudgetHeadId = ?")
            prov_params.append(soe)
        provision = float(DB.fetch_scalar(
            f"SELECT ISNULL(SUM(Amount), 0) FROM Acct_Expenditure_Provision WHERE {' AND '.join(prov_where)}",
            prov_params,
        ) or 0.0)

        allot_where = ["M.fk_ddoID = ?", "M.fk_fundType = ?", "M.Ukey = ?", "M.fk_finid = ?", "ISNULL(M.IsSanction, 0) = 1"]
        allot_params = [ddo, fund, anc, fid_fin]
        if sid:
            allot_where.append("M.fk_SectorID = ?")
            allot_params.append(sid)
        if soe:
            allot_where.append("D.fk_budgetheadid = ?")
            allot_params.append(soe)
        alloted = round(float(DB.fetch_scalar(
            f"""
            SELECT ISNULL(SUM(ISNULL(D.SanctionAmount, 0) + ISNULL(D.ReAppropriateAmount, 0)), 0)
            FROM BMS_Budget_Mst M
            INNER JOIN BMS_Budget_Dtl D ON D.fk_budgetID = M.pk_budgetID
            WHERE {' AND '.join(allot_where)}
            """,
            allot_params,
        ) or 0.0), 2)

        expense = round(float(exp_row.get('expense') or 0.0), 2)
        advance = round(float(exp_row.get('advance') or 0.0), 2)
        balance = round(alloted - expense - advance - provision, 2)
        return {'alloted': alloted, 'expense': expense, 'advance': advance, 'provision': round(provision, 2), 'balance': balance}

    @staticmethod
    def get_special_acct_bill_lookups(filters, bill_type_ids, include_auditors=False):
        bddo = safe_str(filters.get('budget_ddo_id'), 25) or 'VC-37'
        sub_dept = safe_str(filters.get('sub_dept_id'), 25)
        fid = safe_str(filters.get('fund_id'), 25)
        cid = safe_str(filters.get('controlling_id'), 25)
        atype = 'E' if safe_str(filters.get('auditor_type'), 2).upper() == 'E' else 'I'
        fin_id = HrmsPayrollModel.get_active_fin_id()
        fy_name = DB.fetch_scalar(
            "SELECT CONVERT(VARCHAR(4), YEAR(date1)) + '-' + CONVERT(VARCHAR(4), YEAR(date2)) FROM SAL_Financial_Year WHERE pk_finid = ?",
            [fin_id],
        ) or '2026-2027'
        btypes = [safe_int(x, 0) for x in (bill_type_ids or []) if safe_int(x, 0) > 0]
        ph = ','.join(['?'] * len(btypes)) if btypes else '0'
        rej = DB.fetch_all(
            f"SELECT TOP 50 Pk_BillId AS id, ISNULL(AutogenerateBillNo, ManualBillNo) + ' | ' + ISNULL(ManualBillNo, '') AS name "
            f"FROM Acct_Bill_Master WHERE Fk_BillTypeId IN ({ph}) AND ISNULL(IsReject, 0) = 1 ORDER BY CreateBillDate DESC",
            btypes,
        ) if btypes else []
        provs = DB.fetch_all(
            "SELECT TOP 100 pkid AS id, FileNo + ' (' + CAST(Amount AS VARCHAR(20)) + ')' AS name "
            "FROM Acct_Expenditure_Provision WHERE fk_ddoId = ? ORDER BY pkid DESC",
            [bddo],
        )
        return {
            'fy_name': fy_name,
            'fin_id': fin_id,
            'rejected_bills': rej,
            'ddos': HrmsPayrollModel.get_ddos_by_controlling(''),
            'sub_departments': HrmsPayrollModel.get_budget_sub_departments(bddo),
            'fund_types': DB.fetch_all("SELECT pk_fundid AS id, fundtype AS name FROM fundtype_master ORDER BY OrderNo, fundtype"),
            'schemes': HrmsPayrollModel.get_budget_schemes(bddo, sub_dept, fid) if fid else [],
            'soes': DB.fetch_all("SELECT Pk_BudgetHeadId AS id, LTRIM(RTRIM(Description)) AS name FROM BMS_BudgetHead_Mst WHERE ISNULL(LTRIM(RTRIM(Description)), '') <> '' ORDER BY Description ASC"),
            'provisions': provs,
            'auditors': HrmsPayrollModel.get_auditors(atype) if include_auditors else [],
            'controlling_offices': DB.fetch_all("SELECT pk_Controllid AS id, description AS name FROM Sal_ControllingOffice_Mst ORDER BY description"),
            'emp_ddos': HrmsPayrollModel.get_ddos_by_controlling(cid) if cid else [],
            'departments': DB.fetch_all("SELECT pk_deptid AS id, description AS name FROM Department_Mst ORDER BY description"),
            'designations': DB.fetch_all("SELECT pk_desgid AS id, designation AS name FROM SAL_Designation_Mst ORDER BY designation"),
            'months': DB.fetch_all("SELECT pk_MonthId AS id, descriptiion AS name FROM Month_Mst ORDER BY pk_MonthId"),
            'years': DB.fetch_all("SELECT pk_yearID AS id, description AS name FROM Year_Mst ORDER BY pk_yearID DESC"),
            'budget_summary': HrmsPayrollModel.get_acct_bill_budget_summary(
                bddo, sub_dept, fid, filters.get('scheme_id', ''), filters.get('soe_id', ''), fin_id
            ),
        }

    @staticmethod
    def get_bill_uploaded_files(bill_id):
        bid = safe_str(bill_id, 25)
        if not bid:
            return []
        return DB.fetch_all("""
            SELECT F.Pk_FileId AS id, F.Fk_BillId, ISNULL(F.File_Of, '') AS file_of,
                   ISNULL(F.Files_Name, '') AS file_name,
                   ISNULL(F.Files_Unique_Name, '') AS unique_name,
                   ISNULL(F.FileExtension, '') AS ext,
                   ISNULL(F.Fk_EmpId, '') AS fk_empid,
                   ISNULL(E.empname, '') AS emp_name
            FROM Acct_Bill_FileUpload_Dtls F
            LEFT JOIN SAL_Employee_Mst E ON E.pk_empid = F.Fk_EmpId
            WHERE F.Fk_BillId = ?
            ORDER BY F.Pk_FileId DESC
        """, [bid])

    @staticmethod
    def save_bill_uploaded_file(bill_id, file_storage, file_of='FMA_Bill', emp_id=None):
        bid = safe_str(bill_id, 25)
        if not bid or not file_storage or not getattr(file_storage, 'filename', ''):
            return False, 'Please choose a file to upload.'
        orig = os.path.basename(str(file_storage.filename)).strip()
        ext = os.path.splitext(orig)[1].lower()
        if ext not in HrmsPayrollModel._ALLOWED_UPLOAD_EXTS:
            return False, f"Invalid file type '{ext}'. Allowed: PDF, JPG, PNG, DOC, XLS."
        file_storage.stream.seek(0, os.SEEK_END)
        size = file_storage.stream.tell()
        file_storage.stream.seek(0)
        if size <= 0 or size > 10 * 1024 * 1024:
            return False, 'File must be between 1 byte and 10 MB.'
        os.makedirs(HrmsPayrollModel._BILL_UPLOAD_DIR, exist_ok=True)
        unique_name = f"{safe_str(file_of, 20)}_{datetime.now().strftime('%d_%m_%Y_%H%M%S')}_{uuid.uuid4().hex[:8]}{ext}"
        full_path = os.path.join(HrmsPayrollModel._BILL_UPLOAD_DIR, unique_name)
        file_storage.save(full_path)
        DB.execute(
            """
            INSERT INTO Acct_Bill_FileUpload_Dtls
                (Fk_BillId, File_Of, Files_Name, Files_Unique_Name, FileExtension, File_Path, Fk_EmpId)
            VALUES (?, ?, ?, ?, ?, ?, ?)
            """,
            [bid, safe_str(file_of, 50), safe_str(orig, 190), unique_name, ext, full_path, safe_str(emp_id, 15) or None],
        )
        return True, f"File '{orig}' uploaded successfully."

    @staticmethod
    def get_bill_uploaded_file_by_id(file_id):
        fid = safe_int(file_id, 0)
        if not fid:
            return None
        row = DB.fetch_one(
            "SELECT Pk_FileId, Files_Name, Files_Unique_Name, File_Path FROM Acct_Bill_FileUpload_Dtls WHERE Pk_FileId = ?",
            [fid],
        )
        if not row:
            return None
        fpath = row.get('File_Path') or ''
        base_dir = os.path.abspath(HrmsPayrollModel._BILL_UPLOAD_DIR)
        if not fpath or not os.path.abspath(fpath).startswith(base_dir) or not os.path.isfile(fpath):
            return None
        return row

    @staticmethod
    def delete_bill_uploaded_file(file_id):
        fid = safe_int(file_id, 0)
        if not fid:
            return False, 'Invalid file ID.'
        row = DB.fetch_one("SELECT Pk_FileId, Files_Unique_Name, File_Path FROM Acct_Bill_FileUpload_Dtls WHERE Pk_FileId = ?", [fid])
        if not row:
            return False, 'File record not found.'
        DB.execute("DELETE FROM Acct_Bill_FileUpload_Dtls WHERE Pk_FileId = ?", [fid])
        fpath = row.get('File_Path') or ''
        if fpath and os.path.abspath(fpath).startswith(os.path.abspath(HrmsPayrollModel._BILL_UPLOAD_DIR)) and os.path.isfile(fpath):
            try:
                os.remove(fpath)
            except OSError:
                pass
        return True, 'Uploaded file removed.'

    @staticmethod
    def undo_submit_acct_bill(bill_id, user_id):
        bid = safe_str(bill_id, 25)
        row = DB.fetch_one("SELECT Pk_BillId, AutogenerateBillNo, ISNULL(IsBillSubmit,0) AS sub, ISNULL(IsSenttoAcc,0) AS sent, ISNULL(IsFinalApproved,0) AS app FROM Acct_Bill_Master WHERE Pk_BillId = ?", [bid])
        if not row:
            return False, 'Bill not found.'
        if row.get('sent') or row.get('app'):
            return False, f"Cannot undo submit: Bill {row['AutogenerateBillNo']} is already sent to accounts or approved."
        if not row.get('sub'):
            return False, f"Bill {row['AutogenerateBillNo']} is not submitted."
        DB.execute("UPDATE Acct_Bill_Master SET IsBillSubmit = 0, Fk_UpdUserId = ?, ModifiedTime = GETDATE() WHERE Pk_BillId = ?", [safe_str(user_id, 15) or 'CO-1', bid])
        return True, f"Bill {row['AutogenerateBillNo']} un-submitted successfully. You can now edit or delete it."

    @staticmethod
    def delete_acct_bill_generic(bill_id, detail_tables):
        bid = safe_str(bill_id, 25)
        row = DB.fetch_one("SELECT Pk_BillId, AutogenerateBillNo, ISNULL(IsBillSubmit,0) AS sub, ISNULL(IsSenttoAcc,0) AS sent, ISNULL(IsFinalApproved,0) AS app FROM Acct_Bill_Master WHERE Pk_BillId = ?", [bid])
        if not row:
            return False, 'Bill not found.'
        if row.get('sub') or row.get('sent') or row.get('app'):
            return False, f"Cannot delete: Bill {row['AutogenerateBillNo']} is submitted/locked. Click Undo Submit Bill first."
        for tbl in (detail_tables or []):
            col = HrmsPayrollModel._WHITELIST_DETAIL_TABLES.get(tbl)
            if col:
                DB.execute(f"DELETE FROM [{tbl}] WHERE [{col}] = ?", [bid])
        DB.execute("DELETE FROM Acct_BillBudgetHead_Trn WHERE fk_billid = ?", [bid])
        DB.execute("DELETE FROM Acct_Bill_FileUpload_Dtls WHERE Fk_BillId = ?", [bid])
        DB.execute("DELETE FROM Acct_Bill_Master WHERE Pk_BillId = ?", [bid])
        return True, f"Bill {row['AutogenerateBillNo']} deleted successfully."

    # ==========================================================================
    # FIXED MEDICAL ALLOWANCE (FMA) BILL STEP 1, STEP 2 & ARREAR (Fk_BillTypeId 18 / 38)
    # ==========================================================================
    @staticmethod
    def search_fma_employees_live(filters, is_arrear=False):
        emp_code = safe_str(filters.get('emp_code'), 25)
        emp_name = safe_str(filters.get('emp_name'), 120)
        cid = safe_str(filters.get('controlling_id'), 25)
        ddo_id = safe_str(filters.get('emp_ddo_id'), 25)
        dept_id = safe_str(filters.get('dept_id'), 25)
        pf_no = safe_str(filters.get('pf_no'), 60)
        emp_status = safe_str(filters.get('emp_status'), 2).upper() or ('Y' if is_arrear else 'N')
        pf_type = safe_str(filters.get('pf_type'), 2).upper()
        s_month = safe_int(filters.get('search_month'), 0)
        s_year = safe_int(filters.get('search_year'), 0)

        sql = """
            SELECT TOP 150 E.pk_empid,
                   ISNULL(NULLIF(LTRIM(RTRIM(E.manualempcode)), ''), E.empcode) AS empcode,
                   ISNULL(PF.gpfno, ISNULL(E.pfileno, '')) AS pf_no,
                   ISNULL(E.empname, '') AS empname,
                   CASE WHEN E.leftdate IS NOT NULL THEN CONVERT(VARCHAR(10), E.leftdate, 103) ELSE '' END AS retire_date,
                   ISNULL(E.bankaccountno, '') AS account_no,
                   ISNULL(DS.designation, '') AS designation,
                   ISNULL(DP.description, '') AS department,
                   CASE WHEN ISNULL(E.employeeleftstatus, 'N') = 'Y' THEN ISNULL(NULLIF(E.leftreason, ''), 'Retirement') ELSE 'Regular' END AS emp_status_label,
                   CAST(ISNULL(DRW.drawn_amt, 0) AS FLOAT) AS drawn_amt
            FROM SAL_Employee_Mst E
            LEFT JOIN SAL_Designation_Mst DS ON E.fk_desgid = DS.pk_desgid
            LEFT JOIN Department_Mst DP ON E.fk_deptid = DP.pk_deptid
            OUTER APPLY (
                SELECT TOP 1 G.gpfno, G.PFType
                FROM gpf_employee_details G
                WHERE G.fk_empid = E.pk_empid
                ORDER BY G.PK_Id DESC
            ) PF
            OUTER APPLY (
                SELECT ISNULL(SUM(M.Amount), 0) AS drawn_amt
                FROM Acct_Medical_Bill M
                INNER JOIN Acct_Bill_Master BM ON BM.Pk_BillId = M.fk_billId AND BM.Fk_BillTypeId = 18
                WHERE M.fk_empId = E.pk_empid
                  AND (? = 0 OR TRY_CAST(M.FK_MonthId AS INT) = ?)
                  AND (? = 0 OR TRY_CAST(M.FK_YearId AS INT) = ?)
            ) DRW
            WHERE 1=1
        """
        params = [s_month, s_month, s_year, s_year]
        if emp_status in ('N', 'Y'):
            sql += " AND ISNULL(E.employeeleftstatus, 'N') = ?"
            params.append(emp_status)
        if emp_code:
            sql += " AND (E.empcode LIKE ? OR E.manualempcode LIKE ?)"
            params.extend([f"%{emp_code}%", f"%{emp_code}%"])
        if emp_name:
            sql += " AND E.empname LIKE ?"
            params.append(f"%{emp_name}%")
        if cid:
            sql += " AND E.fk_controllingid = ?"
            params.append(cid)
        if ddo_id:
            sql += " AND E.fk_ddoid = ?"
            params.append(ddo_id)
        if dept_id:
            sql += " AND E.fk_deptid = ?"
            params.append(dept_id)
        if pf_no:
            sql += " AND (PF.gpfno LIKE ? OR E.pfileno LIKE ?)"
            params.extend([f"%{pf_no}%", f"%{pf_no}%"])
        if pf_type in ('C', 'G', 'P'):
            sql += " AND UPPER(ISNULL(PF.PFType, '')) = ?"
            params.append(pf_type)
        sql += " ORDER BY E.empname"
        return DB.fetch_all(sql, params)


    @staticmethod
    def get_fma_bill_detail(bill_id, is_arrear=False):
        bid = safe_str(bill_id, 25)
        if not bid:
            return None
        mst = DB.fetch_one("""
            SELECT B.Pk_BillId AS id, B.Fk_BillTypeId,
                   ISNULL(B.AutogenerateBillNo, '') AS bill_no,
                   ISNULL(B.ManualBillNo, '') AS manual_bill_no,
                   CASE WHEN B.BillDate IS NOT NULL THEN CONVERT(VARCHAR(10), B.BillDate, 103) ELSE '' END AS bill_date,
                   ISNULL(B.Fk_ddoId, '') AS budget_ddo_id,
                   ISNULL(CAST(B.Fk_SectorId AS VARCHAR(20)), '') AS sub_dept_id,
                   ISNULL(B.Fk_FundId, '') AS fund_id,
                   ISNULL(CAST(B.Fk_Anc AS VARCHAR(20)), '') AS scheme_id,
                   ISNULL(CAST(COALESCE(B.Fk_BudgetHeadId, BT.fk_budgetheadid) AS VARCHAR(20)), '') AS soe_id,
                   ISNULL(CAST(B.fk_provisionId AS VARCHAR(20)), '') AS provision_id,
                   ISNULL(B.AccordedBy, '') AS sanction_by,
                   CASE WHEN B.VideDate IS NOT NULL THEN CONVERT(VARCHAR(10), B.VideDate, 103) ELSE '' END AS vide_date,
                   ISNULL(B.VideNo, '') AS vide_no,
                   CASE WHEN ISNULL(B.IsExternalAuditor, 0) = 1 THEN 'E' ELSE 'I' END AS auditor_type,
                   ISNULL(B.AuditorId, '') AS auditor_id,
                   ISNULL(B.ManualVoucherNo, '') AS sub_voucher_no,
                   ISNULL(B.InFavourOf, '') AS in_favour_of,
                   ISNULL(B.fk_APPDDOID, B.Fk_ddoId) AS bill_ddo_id,
                   ISNULL(CAST(B.Fk_MonthId AS VARCHAR(10)), '') AS month,
                   ISNULL(CAST(B.Fk_YearId AS VARCHAR(10)), '') AS year,
                   ISNULL(B.Remarks, '') AS remarks,
                   CAST(ISNULL(B.GrossBillAmount, ISNULL(B.BillAmount, 0)) AS FLOAT) AS gross_amt,
                   CAST(ISNULL(B.BillAmount, 0) AS FLOAT) AS net_amt,
                   ISNULL(B.IsBillSubmit, 0) AS is_submit,
                   ISNULL(B.IsSenttoAcc, 0) AS is_sent
            FROM Acct_Bill_Master B
            OUTER APPLY (
                SELECT TOP 1 fk_budgetheadid FROM Acct_BillBudgetHead_Trn WHERE fk_billid = B.Pk_BillId ORDER BY Pk_BillTrnID DESC
            ) BT
            WHERE B.Pk_BillId = ?
        """, [bid])
        if not mst:
            return None

        arr_mode = is_arrear or (int(mst.get('Fk_BillTypeId') or 0) == 38)
        if arr_mode:
            emps = DB.fetch_all("""
                SELECT D.pkId AS row_id, D.fk_empId AS pk_empid,
                       ISNULL(NULLIF(LTRIM(RTRIM(E.manualempcode)), ''), E.empcode) AS empcode,
                       ISNULL(PF.gpfno, ISNULL(E.pfileno, '')) AS pf_no,
                       CASE WHEN E.leftdate IS NOT NULL THEN CONVERT(VARCHAR(10), E.leftdate, 103) ELSE '' END AS retire_date,
                       ISNULL(E.empname, '') AS empname,
                       ISNULL(E.bankaccountno, '') AS account_no,
                       ISNULL(BK.bankname, '') AS bank_name,
                       CAST(ISNULL(D.TotalAmount, 0) AS FLOAT) AS total_amt,
                       CAST(ISNULL(D.DrawnAmount, 0) AS FLOAT) AS drawn_amt,
                       CAST(ISNULL(D.DueAmount, 0) AS FLOAT) AS due_amt,
                       ISNULL(D.remarks, '') AS remarks,
                       CASE WHEN EXISTS (SELECT 1 FROM Acct_Bill_FileUpload_Dtls F WHERE F.Fk_BillId = D.fk_billId AND F.Fk_EmpId = D.fk_empId) THEN 1 ELSE 0 END AS is_uploaded
                FROM Acct_FixedMedical_Allowance_Arrear D
                INNER JOIN SAL_Employee_Mst E ON E.pk_empid = D.fk_empId
                LEFT JOIN SAL_Bank_Mst BK ON E.fk_bankid = BK.pk_bankid
                OUTER APPLY (SELECT TOP 1 gpfno FROM gpf_employee_details G WHERE G.fk_empid = E.pk_empid ORDER BY G.PK_Id DESC) PF
                WHERE D.fk_billId = ?
                ORDER BY D.pkId
            """, [bid])
        else:
            emps = DB.fetch_all("""
                SELECT D.pkId AS row_id, D.fk_empId AS pk_empid,
                       ISNULL(NULLIF(LTRIM(RTRIM(E.manualempcode)), ''), E.empcode) AS empcode,
                       ISNULL(PF.gpfno, ISNULL(E.pfileno, '')) AS pf_no,
                       CASE WHEN E.leftdate IS NOT NULL THEN CONVERT(VARCHAR(10), E.leftdate, 103) ELSE '' END AS retire_date,
                       ISNULL(E.empname, '') AS empname,
                       ISNULL(E.bankaccountno, '') AS account_no,
                       ISNULL(BK.bankname, '') AS bank_name,
                       CAST(ISNULL(D.Amount, 0) AS FLOAT) AS total_amt,
                       0.0 AS drawn_amt,
                       CAST(ISNULL(D.Amount, 0) AS FLOAT) AS due_amt,
                       ISNULL(D.remarks, '') AS remarks,
                       CASE WHEN EXISTS (SELECT 1 FROM Acct_Bill_FileUpload_Dtls F WHERE F.Fk_BillId = D.fk_billId AND F.Fk_EmpId = D.fk_empId) THEN 1 ELSE 0 END AS is_uploaded
                FROM Acct_Medical_Bill D
                INNER JOIN SAL_Employee_Mst E ON E.pk_empid = D.fk_empId
                LEFT JOIN SAL_Bank_Mst BK ON E.fk_bankid = BK.pk_bankid
                OUTER APPLY (SELECT TOP 1 gpfno FROM gpf_employee_details G WHERE G.fk_empid = E.pk_empid ORDER BY G.PK_Id DESC) PF
                WHERE D.fk_billId = ?
                ORDER BY D.pkId
            """, [bid])
        files = HrmsPayrollModel.get_bill_uploaded_files(bid)
        return {'master': mst, 'employees': emps, 'files': files}

    @staticmethod
    def save_fma_bill(form_data, user_id, is_arrear=False):
        pk_bill_id = safe_str(form_data.get('edit_bill_id'), 25)
        bddo = safe_str(form_data.get('budget_ddo_id'), 25)
        sub_dept = safe_int(form_data.get('sub_dept_id'), 0)
        fid = safe_str(form_data.get('fund_id'), 25)
        scheme_id = safe_int(form_data.get('scheme_id'), 0)
        soe_id = safe_int(form_data.get('soe_id'), 0)
        bill_date_iso = safe_date_iso(form_data.get('bill_date'))
        manual_bill_no = safe_str(form_data.get('manual_bill_no'), 120)
        prov_id = safe_int(form_data.get('provision_id'), 0) or None
        sanction_by = safe_str(form_data.get('sanction_by'), 100)
        vide_date_iso = safe_date_iso(form_data.get('vide_date')) or None
        vide_no = safe_str(form_data.get('vide_no'), 50)
        is_ext_aud = 1 if safe_str(form_data.get('auditor_type'), 2).upper() == 'E' else 0
        auditor_id = safe_str(form_data.get('auditor_id'), 25)
        sub_voucher = safe_str(form_data.get('sub_voucher_no'), 50)
        in_favour = safe_str(form_data.get('in_favour_of'), 250)
        bill_ddo = safe_str(form_data.get('bill_ddo_id'), 25) or bddo
        month = safe_int(form_data.get('month'), 0)
        year = safe_int(form_data.get('year'), 0)
        remarks = safe_str(form_data.get('remarks'), 250)
        reissue_id = safe_str(form_data.get('reissue_bill_id'), 15) or None
        is_submit = 1 if (is_arrear and form_data.get('is_submit')) else 0

        if not (bddo and sub_dept > 0 and fid and scheme_id > 0 and soe_id > 0 and bill_date_iso
                and sanction_by and in_favour and bill_ddo and 1 <= month <= 12 and year > 0):
            return False, None, 'All mandatory (*) fields are required to save FMA Bill.'

        emp_ids = form_data.getlist('proc_emp_id') if hasattr(form_data, 'getlist') else []
        tots = form_data.getlist('proc_total_amt') if hasattr(form_data, 'getlist') else []
        drws = form_data.getlist('proc_drawn_amt') if hasattr(form_data, 'getlist') else []
        rems = form_data.getlist('proc_remarks') if hasattr(form_data, 'getlist') else []

        items = []
        grand_total = 0.0
        for idx, eid in enumerate(emp_ids):
            ceid = safe_str(eid, 15)
            if not ceid:
                continue
            tot = round(safe_float(tots[idx] if idx < len(tots) else 0, 0.0), 2)
            drw = round(safe_float(drws[idx] if idx < len(drws) else 0, 0.0), 2) if is_arrear else 0.0
            due = round(tot - drw, 2) if is_arrear else tot
            if due <= 0:
                continue
            rem = safe_str(rems[idx] if idx < len(rems) else '', 200)
            items.append((ceid, tot, drw, due, rem))
            grand_total = round(grand_total + due, 2)
        if not items:
            return False, None, 'Please process at least one employee with Amount > 0.'

        bill_type_id = 38 if is_arrear else 18
        fin_id = HrmsPayrollModel._resolve_fin_id_for_month(month, year)
        uid = safe_str(user_id, 15) or 'CO-1'
        did = date_id_15()
        loc_id = DB.fetch_scalar("SELECT TOP 1 fk_locid FROM DDO_Loc_Mapping WHERE fk_ddoid = ?", [bill_ddo]) or ''
        aud_uid = None
        if auditor_id:
            aud_uid = DB.fetch_scalar("SELECT Fk_userId FROM Acct_Auditor_Mst WHERE CAST(Pk_auditorId AS VARCHAR(25)) = ? OR Fk_userId = ?", [auditor_id, auditor_id]) or auditor_id

        if pk_bill_id:
            existing = DB.fetch_one("SELECT Pk_BillId, ISNULL(IsBillSubmit,0) AS sub, AutogenerateBillNo FROM Acct_Bill_Master WHERE Pk_BillId = ?", [pk_bill_id])
            if not existing:
                return False, None, 'FMA Bill not found.'
            if existing.get('sub'):
                return False, None, 'Cannot update a submitted bill. Click Undo Submit Bill first.'
            auto_no = existing['AutogenerateBillNo']
            DB.execute(
                """
                UPDATE Acct_Bill_Master
                SET Fk_FundId=?, Fk_Anc=?, Fk_SectorId=?, Fk_ddoId=?, Fk_BudgetHeadId=?,
                    Remarks=?, ManualVoucherNo=?, ManualBillNo=?, BillDate=?,
                    BillAmount=?, GrossBillAmount=?, Fk_UpdUserId=?, ModifiedTime=GETDATE(), fk_updDateID=?,
                    IsBillSubmit=?, IsExternalAuditor=?, AuditorId=?, fk_provisionId=?,
                    Fk_MonthId=?, Fk_YearId=?, AccordedBy=?, VideDate=?, VideNo=?, InFavourOf=?, fk_APPDDOID=?
                WHERE Pk_BillId=?
                """,
                [
                    fid, scheme_id, sub_dept, bddo, soe_id,
                    remarks, sub_voucher, manual_bill_no or auto_no, bill_date_iso,
                    grand_total, grand_total, uid, did,
                    is_submit, is_ext_aud, aud_uid, prov_id,
                    month, year, sanction_by, vide_date_iso, vide_no, in_favour, bill_ddo,
                    pk_bill_id,
                ],
            )
            DB.execute("DELETE FROM Acct_BillBudgetHead_Trn WHERE fk_billid = ?", [pk_bill_id])
            if is_arrear:
                DB.execute("DELETE FROM Acct_FixedMedical_Allowance_Arrear WHERE fk_billId = ?", [pk_bill_id])
            else:
                DB.execute("DELETE FROM Acct_Medical_Bill WHERE fk_billId = ?", [pk_bill_id])
            bill_id = pk_bill_id
        else:
            auto_no = HrmsPayrollModel.generate_special_acct_bill_no(bddo, sub_dept, bill_type_id, bill_date_iso)
            if not manual_bill_no:
                manual_bill_no = auto_no
            bill_id = next_prefixed_id('Acct_Bill_Master', 'Pk_BillId', 'CO-')
            DB.execute(
                """
                INSERT INTO Acct_Bill_Master (
                    Pk_BillId, Fk_BillTypeId, Fk_FundId, Fk_Anc, fk_locid, Fk_FinId,
                    Fk_SectorId, Fk_ddoId, Fk_BudgetHeadId, Remarks, ManualVoucherNo, ManualBillNo,
                    BillDate, CreateBillDate, BillAmount, TaxTotal, Fk_InsUserId, Fk_UpdUserId,
                    CreatedTime, ModifiedTime, AutogenerateBillNo, IsSenttoAcc, fk_insDateID, fk_updDateID,
                    GrossBillAmount, IsBillSubmit, IsFinalApproved, IsReject, IsExternalAuditor, AuditorId,
                    fk_rejectBillIRefId, PER_Adjustment_Status, fk_provisionId,
                    Fk_MonthId, Fk_YearId, AccordedBy, VideDate, VideNo, InFavourOf, fk_APPDDOID
                ) VALUES (
                    ?, ?, ?, ?, ?, ?,
                    ?, ?, ?, ?, ?, ?,
                    ?, GETDATE(), ?, 0, ?, ?,
                    GETDATE(), GETDATE(), ?, 0, ?, ?,
                    ?, ?, 0, 0, ?, ?,
                    ?, 'P', ?,
                    ?, ?, ?, ?, ?, ?, ?
                )
                """,
                [
                    bill_id, bill_type_id, fid, scheme_id, loc_id, fin_id,
                    sub_dept, bddo, soe_id, remarks, sub_voucher, manual_bill_no,
                    bill_date_iso, grand_total, uid, uid,
                    auto_no, did, did,
                    grand_total, is_submit, is_ext_aud, aud_uid,
                    reissue_id, prov_id,
                    month, year, sanction_by, vide_date_iso, vide_no, in_favour, bill_ddo,
                ],
            )

        DB.execute(
            "INSERT INTO Acct_BillBudgetHead_Trn (fk_billid, fk_budgetheadid, Amount) VALUES (?, ?, ?)",
            [bill_id, soe_id, grand_total],
        )
        for (ceid, tot, drw, due, rem) in items:
            ecid = DB.fetch_scalar("SELECT fk_controllingid FROM SAL_Employee_Mst WHERE pk_empid = ?", [ceid]) or ''
            if is_arrear:
                DB.execute(
                    """
                    INSERT INTO Acct_FixedMedical_Allowance_Arrear
                        (fk_billId, fk_empId, TotalAmount, DrawnAmount, DueAmount, remarks, fk_controllid, FK_MonthId, FK_YearId, IsAdjustment)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, 0)
                    """,
                    [bill_id, ceid, tot, drw, due, rem, ecid, str(month), str(year)],
                )
            else:
                DB.execute(
                    """
                    INSERT INTO Acct_Medical_Bill
                        (fk_billId, fk_empId, Amount, remarks, fk_controllid, FK_MonthId, FK_YearId, IsArrear)
                    VALUES (?, ?, ?, ?, ?, ?, ?, 0)
                    """,
                    [bill_id, ceid, tot, rem, ecid, str(month), str(year)],
                )
        verb = 'updated' if pk_bill_id else 'saved'
        return True, bill_id, f"FMA {'Arrear ' if is_arrear else ''}Bill {auto_no} {verb} successfully (Total: {grand_total:.2f})."

    @staticmethod
    def update_fma_step2_row(bill_id, row_id, amount, remarks, user_id):
        bid = safe_str(bill_id, 25)
        rid = safe_int(row_id, 0)
        amt = round(safe_float(amount, 0.0), 2)
        rem = safe_str(remarks, 200)
        if not (bid and rid and amt > 0):
            return False, 'Valid Bill, Row ID and Amount (> 0) are required.'
        mst = DB.fetch_one("SELECT Pk_BillId, ISNULL(IsBillSubmit,0) AS sub FROM Acct_Bill_Master WHERE Pk_BillId = ?", [bid])
        if not mst:
            return False, 'FMA bill not found.'
        if mst.get('sub'):
            return False, 'Cannot edit row: Bill is submitted. Click Undo Submit Bill first.'
        DB.execute("UPDATE Acct_Medical_Bill SET Amount = ?, remarks = ? WHERE pkId = ? AND fk_billId = ?", [amt, rem, rid, bid])
        new_tot = round(float(DB.fetch_scalar("SELECT ISNULL(SUM(Amount), 0) FROM Acct_Medical_Bill WHERE fk_billId = ?", [bid]) or 0.0), 2)
        DB.execute(
            "UPDATE Acct_Bill_Master SET BillAmount = ?, GrossBillAmount = ?, Fk_UpdUserId = ?, ModifiedTime = GETDATE() WHERE Pk_BillId = ?",
            [new_tot, new_tot, safe_str(user_id, 15) or 'CO-1', bid],
        )
        DB.execute("UPDATE Acct_BillBudgetHead_Trn SET Amount = ? WHERE fk_billid = ?", [new_tot, bid])
        return True, f"Employee FMA row updated (Bill Total: {new_tot:.2f})."

    @staticmethod
    def search_special_acct_bills(sfilters, bill_type_ids, order_desc=False):
        btypes = [safe_int(x, 0) for x in (bill_type_ids or []) if safe_int(x, 0) > 0]
        if not btypes:
            return []
        ph = ','.join(['?'] * len(btypes))
        sql = f"""
            SELECT B.Pk_BillId AS id, B.Fk_BillTypeId AS bill_type_id,
                   ISNULL(T.Billtype, '') AS loan_type_name,
                   CASE WHEN B.BillDate IS NOT NULL THEN CONVERT(VARCHAR(10), B.BillDate, 103) ELSE '' END AS bill_date,
                   ISNULL(B.AutogenerateBillNo, B.ManualBillNo) AS bill_no,
                   ISNULL(B.ManualBillNo, '') AS manual_bill_no,
                   CAST(ISNULL(B.GrossBillAmount, ISNULL(B.BillAmount, 0)) AS FLOAT) AS gross_amt,
                   CAST(ISNULL(B.BillAmount, 0) AS FLOAT) AS net_amt,
                   ISNULL(B.IsBillSubmit, 0) AS is_submit,
                   ISNULL(B.IsSenttoAcc, 0) AS is_sent
            FROM Acct_Bill_Master B
            LEFT JOIN Acct_BillType_Mst T ON T.pk_billTypeId = B.Fk_BillTypeId
            WHERE B.Fk_BillTypeId IN ({ph})
        """
        params = list(btypes)
        fdt = safe_date_iso(sfilters.get('s_from_date'))
        tdt = safe_date_iso(sfilters.get('s_to_date'))
        if fdt:
            sql += " AND B.BillDate >= ?"
            params.append(fdt)
        if tdt:
            sql += " AND B.BillDate <= ?"
            params.append(tdt)
        if safe_str(sfilters.get('s_ddo_id'), 25):
            sql += " AND (B.Fk_ddoId = ? OR B.fk_APPDDOID = ?)"
            d = safe_str(sfilters.get('s_ddo_id'), 25)
            params.extend([d, d])
        if safe_int(sfilters.get('s_sub_dept_id'), 0) > 0:
            sql += " AND B.Fk_SectorId = ?"
            params.append(safe_int(sfilters.get('s_sub_dept_id'), 0))
        if safe_str(sfilters.get('s_fund_id'), 25):
            sql += " AND B.Fk_FundId = ?"
            params.append(safe_str(sfilters.get('s_fund_id'), 25))
        if safe_int(sfilters.get('s_scheme_id'), 0) > 0:
            sql += " AND B.Fk_Anc = ?"
            params.append(safe_int(sfilters.get('s_scheme_id'), 0))
        if safe_int(sfilters.get('s_soe_id'), 0) > 0:
            soe = safe_int(sfilters.get('s_soe_id'), 0)
            sql += " AND (B.Fk_BudgetHeadId = ? OR EXISTS (SELECT 1 FROM Acct_BillBudgetHead_Trn BT WHERE BT.fk_billid = B.Pk_BillId AND BT.fk_budgetheadid = ?))"
            params.extend([soe, soe])
        if safe_str(sfilters.get('s_manual_bill'), 100):
            sql += " AND B.ManualBillNo LIKE ?"
            params.append(f"%{safe_str(sfilters.get('s_manual_bill'), 100)}%")
        if safe_str(sfilters.get('s_bill_no'), 100):
            sql += " AND (B.AutogenerateBillNo LIKE ? OR B.ManualBillNo LIKE ?)"
            like = f"%{safe_str(sfilters.get('s_bill_no'), 100)}%"
            params.extend([like, like])
        s_amt = safe_float(sfilters.get('s_bill_amt'), -1.0)
        if s_amt > 0:
            sql += " AND B.BillAmount = ?"
            params.append(s_amt)
        sql += " ORDER BY B.BillDate DESC, B.AutogenerateBillNo DESC" if order_desc else " ORDER BY B.BillDate ASC, B.AutogenerateBillNo ASC"
        return DB.fetch_all(sql, params)

    # ==========================================================================
    # LOAN/ADVANCE BILL (16/20) & MARRIAGE LOAN BILL (24) — Acct_Salloan_Gratuity_Bill
    # ==========================================================================
    @staticmethod
    def search_loan_bill_employees(filters, is_marriage=False):
        emp_code = safe_str(filters.get('emp_code'), 25)
        emp_name = safe_str(filters.get('emp_name'), 120)
        cid = safe_str(filters.get('controlling_id'), 25)
        ddo_id = safe_str(filters.get('emp_ddo_id'), 25)
        dept_id = safe_str(filters.get('dept_id'), 25)
        desig_id = safe_str(filters.get('desig_id'), 25) if is_marriage else ''
        if not (emp_code or emp_name or cid or ddo_id or dept_id or desig_id):
            return []
        sql = """
            SELECT TOP 150 E.pk_empid,
                   ISNULL(NULLIF(LTRIM(RTRIM(E.manualempcode)), ''), E.empcode) AS empcode,
                   ISNULL(E.empname, '') AS empname,
                   ISNULL(DS.designation, '') AS designation,
                   ISNULL(DP.description, '') AS department,
                   ISNULL(E.bankaccountno, '') AS account_no,
                   ISNULL(BK.bankname, '') AS bank_name
            FROM SAL_Employee_Mst E
            LEFT JOIN SAL_Designation_Mst DS ON E.fk_desgid = DS.pk_desgid
            LEFT JOIN Department_Mst DP ON E.fk_deptid = DP.pk_deptid
            LEFT JOIN SAL_Bank_Mst BK ON E.fk_bankid = BK.pk_bankid
            WHERE ISNULL(E.employeeleftstatus, 'N') = 'N'
        """
        params = []
        if emp_code:
            sql += " AND (E.empcode LIKE ? OR E.manualempcode LIKE ?)"
            params.extend([f"%{emp_code}%", f"%{emp_code}%"])
        if emp_name:
            sql += " AND E.empname LIKE ?"
            params.append(f"%{emp_name}%")
        if cid:
            sql += " AND E.fk_controllingid = ?"
            params.append(cid)
        if ddo_id:
            sql += " AND E.fk_ddoid = ?"
            params.append(ddo_id)
        if dept_id:
            sql += " AND E.fk_deptid = ?"
            params.append(dept_id)
        if desig_id:
            sql += " AND E.fk_desgid = ?"
            params.append(desig_id)
        sql += " ORDER BY E.empname"
        return DB.fetch_all(sql, params)


    @staticmethod
    def get_loan_bill_detail(bill_id):
        bid = safe_str(bill_id, 25)
        if not bid:
            return None
        mst = DB.fetch_one("""
            SELECT B.Pk_BillId AS id, B.Fk_BillTypeId AS loan_type_id,
                   ISNULL(T.Billtype, '') AS loan_type_name,
                   ISNULL(B.AutogenerateBillNo, '') AS bill_no,
                   ISNULL(B.ManualBillNo, '') AS manual_bill_no,
                   CASE WHEN B.BillDate IS NOT NULL THEN CONVERT(VARCHAR(10), B.BillDate, 103) ELSE '' END AS bill_date,
                   ISNULL(B.Fk_ddoId, '') AS budget_ddo_id,
                   ISNULL(CAST(B.Fk_SectorId AS VARCHAR(20)), '') AS sub_dept_id,
                   ISNULL(B.Fk_FundId, '') AS fund_id,
                   ISNULL(CAST(B.Fk_Anc AS VARCHAR(20)), '') AS scheme_id,
                   ISNULL(CAST(COALESCE(B.Fk_BudgetHeadId, BT.fk_budgetheadid) AS VARCHAR(20)), '') AS soe_id,
                   ISNULL(CAST(B.fk_provisionId AS VARCHAR(20)), '') AS provision_id,
                   ISNULL(B.AccordedBy, '') AS sanction_by,
                   CASE WHEN B.VideDate IS NOT NULL THEN CONVERT(VARCHAR(10), B.VideDate, 103) ELSE '' END AS vide_date,
                   ISNULL(B.VideNo, '') AS vide_no,
                   ISNULL(B.ManualVoucherNo, '') AS sub_voucher_no,
                   ISNULL(B.InFavourOf, '') AS in_favour_of,
                   ISNULL(B.fk_APPDDOID, B.Fk_ddoId) AS bill_ddo_id,
                   ISNULL(B.Remarks, '') AS remarks,
                   CAST(ISNULL(B.GrossBillAmount, ISNULL(B.BillAmount, 0)) AS FLOAT) AS gross_amt,
                   CAST(ISNULL(B.BillAmount, 0) AS FLOAT) AS net_amt,
                   ISNULL(B.IsBillSubmit, 0) AS is_submit
            FROM Acct_Bill_Master B
            LEFT JOIN Acct_BillType_Mst T ON T.pk_billTypeId = B.Fk_BillTypeId
            OUTER APPLY (SELECT TOP 1 fk_budgetheadid FROM Acct_BillBudgetHead_Trn WHERE fk_billid = B.Pk_BillId ORDER BY Pk_BillTrnID DESC) BT
            WHERE B.Pk_BillId = ?
        """, [bid])
        if not mst:
            return None
        emps = DB.fetch_all("""
            SELECT D.pk_FAId AS row_id, D.fk_empid AS pk_empid,
                   ISNULL(NULLIF(LTRIM(RTRIM(E.manualempcode)), ''), E.empcode) AS empcode,
                   ISNULL(E.empname, '') AS empname,
                   ISNULL(E.bankaccountno, '') AS account_no,
                   ISNULL(BK.bankname, '') AS bank_name,
                   CAST(ISNULL(D.amount, 0) AS FLOAT) AS amount,
                   CAST(ISNULL(D.installmentamt, 0) AS FLOAT) AS installment_amt,
                   ISNULL(D.installment, 0) AS installment,
                   CAST(ISNULL(D.interestrate, 0) AS FLOAT) AS interest_rate
            FROM Acct_Salloan_Gratuity_Bill D
            INNER JOIN SAL_Employee_Mst E ON E.pk_empid = D.fk_empid
            LEFT JOIN SAL_Bank_Mst BK ON E.fk_bankid = BK.pk_bankid
            WHERE D.fk_BillId = ?
            ORDER BY D.pk_FAId
        """, [bid])
        files = HrmsPayrollModel.get_bill_uploaded_files(bid)
        return {'master': mst, 'employees': emps, 'files': files}

    @staticmethod
    def save_loan_bill(form_data, files_dict, user_id, is_marriage=False):
        pk_bill_id = safe_str(form_data.get('edit_bill_id'), 25)
        loan_type_id = 24 if is_marriage else safe_int(form_data.get('loan_type_id'), 16)
        if not is_marriage and loan_type_id not in (16, 20):
            return False, None, 'Valid Loan Type (Festival Advance or Wheat Loan Advance) is required.'
        bddo = safe_str(form_data.get('budget_ddo_id'), 25)
        sub_dept = safe_int(form_data.get('sub_dept_id'), 0)
        fid = safe_str(form_data.get('fund_id'), 25)
        scheme_id = safe_int(form_data.get('scheme_id'), 0)
        soe_id = safe_int(form_data.get('soe_id'), 0)
        bill_date_iso = safe_date_iso(form_data.get('bill_date'))
        manual_bill_no = safe_str(form_data.get('manual_bill_no'), 120)
        prov_id = safe_int(form_data.get('provision_id'), 0) or None
        sanction_by = safe_str(form_data.get('sanction_by'), 100)
        vide_date_iso = safe_date_iso(form_data.get('vide_date')) or None
        vide_no = safe_str(form_data.get('vide_no'), 50)
        sub_voucher = safe_str(form_data.get('sub_voucher_no'), 50)
        in_favour = safe_str(form_data.get('in_favour_of'), 250)
        bill_ddo = safe_str(form_data.get('bill_ddo_id'), 25) or bddo
        remarks = safe_str(form_data.get('remarks'), 250)
        reissue_id = safe_str(form_data.get('reissue_bill_id'), 15) or None
        is_submit = 1 if form_data.get('is_submit') else 0

        if not (bddo and sub_dept > 0 and fid and scheme_id > 0 and soe_id > 0 and bill_date_iso
                and sanction_by and in_favour and bill_ddo):
            return False, None, 'All mandatory (*) fields are required to save the Loan Bill.'

        emp_ids = form_data.getlist('sel_emp_id') if hasattr(form_data, 'getlist') else []
        amts = form_data.getlist('sel_total_amt') if hasattr(form_data, 'getlist') else []
        iamts = form_data.getlist('sel_inst_amt') if hasattr(form_data, 'getlist') else []
        icnts = form_data.getlist('sel_installment') if hasattr(form_data, 'getlist') else []
        irates = form_data.getlist('sel_interest_rate') if hasattr(form_data, 'getlist') else []

        items = []
        grand_total = 0.0
        for idx, eid in enumerate(emp_ids):
            ceid = safe_str(eid, 15)
            amt = round(safe_float(amts[idx] if idx < len(amts) else 0, 0.0), 2)
            if not ceid or amt <= 0:
                continue
            iamt = round(safe_float(iamts[idx] if idx < len(iamts) else 0, 0.0), 2)
            icnt = safe_int(icnts[idx] if idx < len(icnts) else 0, 0)
            if iamt > 0 and icnt <= 0:
                icnt = int(math.ceil(amt / iamt))
            irate = round(safe_float(irates[idx] if idx < len(irates) else 0, 0.0), 2) if is_marriage else 0.0
            items.append((ceid, amt, iamt, icnt, irate))
            grand_total = round(grand_total + amt, 2)
        if not items:
            return False, None, 'Please select at least one employee with Total Amount > 0.'

        dt_obj = datetime.strptime(bill_date_iso, '%Y-%m-%d')
        b_month, b_year = dt_obj.month, dt_obj.year
        fin_id = HrmsPayrollModel._resolve_fin_id_for_month(b_month, b_year)
        uid = safe_str(user_id, 15) or 'CO-1'
        did = date_id_15()
        loc_id = DB.fetch_scalar("SELECT TOP 1 fk_locid FROM DDO_Loc_Mapping WHERE fk_ddoid = ?", [bill_ddo]) or ''

        if pk_bill_id:
            existing = DB.fetch_one("SELECT Pk_BillId, ISNULL(IsBillSubmit,0) AS sub, AutogenerateBillNo FROM Acct_Bill_Master WHERE Pk_BillId = ?", [pk_bill_id])
            if not existing:
                return False, None, 'Loan bill not found.'
            if existing.get('sub'):
                return False, None, 'Cannot update a submitted bill. Click Undo Submit Bill first.'
            auto_no = existing['AutogenerateBillNo']
            DB.execute(
                """
                UPDATE Acct_Bill_Master
                SET Fk_BillTypeId=?, Fk_FundId=?, Fk_Anc=?, Fk_SectorId=?, Fk_ddoId=?, Fk_BudgetHeadId=?,
                    Remarks=?, ManualVoucherNo=?, ManualBillNo=?, BillDate=?,
                    BillAmount=?, GrossBillAmount=?, Fk_UpdUserId=?, ModifiedTime=GETDATE(), fk_updDateID=?,
                    IsBillSubmit=?, fk_provisionId=?, Fk_MonthId=?, Fk_YearId=?,
                    AccordedBy=?, VideDate=?, VideNo=?, InFavourOf=?, fk_APPDDOID=?
                WHERE Pk_BillId=?
                """,
                [
                    loan_type_id, fid, scheme_id, sub_dept, bddo, soe_id,
                    remarks, sub_voucher, manual_bill_no or auto_no, bill_date_iso,
                    grand_total, grand_total, uid, did,
                    is_submit, prov_id, b_month, b_year,
                    sanction_by, vide_date_iso, vide_no, in_favour, bill_ddo,
                    pk_bill_id,
                ],
            )
            DB.execute("DELETE FROM Acct_BillBudgetHead_Trn WHERE fk_billid = ?", [pk_bill_id])
            DB.execute("DELETE FROM Acct_Salloan_Gratuity_Bill WHERE fk_BillId = ?", [pk_bill_id])
            bill_id = pk_bill_id
        else:
            auto_no = HrmsPayrollModel.generate_special_acct_bill_no(bddo, sub_dept, loan_type_id, bill_date_iso)
            if not manual_bill_no:
                manual_bill_no = auto_no
            bill_id = next_prefixed_id('Acct_Bill_Master', 'Pk_BillId', 'CO-')
            DB.execute(
                """
                INSERT INTO Acct_Bill_Master (
                    Pk_BillId, Fk_BillTypeId, Fk_FundId, Fk_Anc, fk_locid, Fk_FinId,
                    Fk_SectorId, Fk_ddoId, Fk_BudgetHeadId, Remarks, ManualVoucherNo, ManualBillNo,
                    BillDate, CreateBillDate, BillAmount, TaxTotal, Fk_InsUserId, Fk_UpdUserId,
                    CreatedTime, ModifiedTime, AutogenerateBillNo, IsSenttoAcc, fk_insDateID, fk_updDateID,
                    GrossBillAmount, IsBillSubmit, IsFinalApproved, IsReject,
                    fk_rejectBillIRefId, PER_Adjustment_Status, fk_provisionId,
                    Fk_MonthId, Fk_YearId, AccordedBy, VideDate, VideNo, InFavourOf, fk_APPDDOID
                ) VALUES (
                    ?, ?, ?, ?, ?, ?,
                    ?, ?, ?, ?, ?, ?,
                    ?, GETDATE(), ?, 0, ?, ?,
                    GETDATE(), GETDATE(), ?, 0, ?, ?,
                    ?, ?, 0, 0,
                    ?, 'P', ?,
                    ?, ?, ?, ?, ?, ?, ?
                )
                """,
                [
                    bill_id, loan_type_id, fid, scheme_id, loc_id, fin_id,
                    sub_dept, bddo, soe_id, remarks, sub_voucher, manual_bill_no,
                    bill_date_iso, grand_total, uid, uid,
                    auto_no, did, did,
                    grand_total, is_submit,
                    reissue_id, prov_id,
                    b_month, b_year, sanction_by, vide_date_iso, vide_no, in_favour, bill_ddo,
                ],
            )

        DB.execute(
            "INSERT INTO Acct_BillBudgetHead_Trn (fk_billid, fk_budgetheadid, Amount) VALUES (?, ?, ?)",
            [bill_id, soe_id, grand_total],
        )
        for (ceid, amt, iamt, icnt, irate) in items:
            ecid = DB.fetch_scalar("SELECT fk_controllingid FROM SAL_Employee_Mst WHERE pk_empid = ?", [ceid]) or ''
            DB.execute(
                """
                INSERT INTO Acct_Salloan_Gratuity_Bill
                    (fk_BillId, fk_empid, amount, installmentamt, installment, interestrate, lock, fk_controllid)
                VALUES (?, ?, ?, ?, ?, ?, 0, ?)
                """,
                [bill_id, ceid, amt, iamt, icnt, irate, ecid],
            )
            if files_dict:
                fobj = files_dict.get(f"emp_file_{ceid}")
                if fobj and getattr(fobj, 'filename', ''):
                    HrmsPayrollModel.save_bill_uploaded_file(
                        bill_id, fobj, 'Marriage_Loan' if is_marriage else 'Loan_Bill', emp_id=ceid
                    )
        lbl = HrmsPayrollModel._SPECIAL_BILL_NAMES.get(loan_type_id, 'Loan')
        verb = 'updated' if pk_bill_id else 'saved'
        return True, bill_id, f"{lbl} Bill {auto_no} {verb} successfully (Total: {grand_total:.2f})."

    # ==========================================================================
    # EDUCATION ALLOWANCE BILL (Fk_BillTypeId = 26)
    # ==========================================================================
    @staticmethod
    def search_edu_employees(filters):
        emp_code = safe_str(filters.get('emp_code'), 25)
        emp_name = safe_str(filters.get('emp_name'), 120)
        cid = safe_str(filters.get('controlling_id'), 25)
        ddo_id = safe_str(filters.get('emp_ddo_id'), 25)
        dept_id = safe_str(filters.get('dept_id'), 25)
        if not (emp_code or emp_name or cid or ddo_id or dept_id):
            return []
        sql = """
            SELECT TOP 150 E.pk_empid,
                   ISNULL(NULLIF(LTRIM(RTRIM(E.manualempcode)), ''), E.empcode) AS empcode,
                   ISNULL(E.empname, '') AS empname,
                   ISNULL(DS.designation, '') AS designation,
                   ISNULL(DP.description, '') AS department,
                   CASE WHEN ISNULL(E.employeeleftstatus, 'N') = 'Y' THEN 'Left' ELSE 'Regular' END AS emp_status,
                   ISNULL(E.fk_bankid, '') AS bank_id,
                   ISNULL(BK.bankname, '') AS bank_name,
                   ISNULL(E.bankaccountno, '') AS account_no
            FROM SAL_Employee_Mst E
            LEFT JOIN SAL_Designation_Mst DS ON E.fk_desgid = DS.pk_desgid
            LEFT JOIN Department_Mst DP ON E.fk_deptid = DP.pk_deptid
            LEFT JOIN SAL_Bank_Mst BK ON E.fk_bankid = BK.pk_bankid
            WHERE 1=1
        """
        params = []
        if emp_code:
            sql += " AND (E.empcode LIKE ? OR E.manualempcode LIKE ?)"
            params.extend([f"%{emp_code}%", f"%{emp_code}%"])
        if emp_name:
            sql += " AND E.empname LIKE ?"
            params.append(f"%{emp_name}%")
        if cid:
            sql += " AND E.fk_controllingid = ?"
            params.append(cid)
        if ddo_id:
            sql += " AND E.fk_ddoid = ?"
            params.append(ddo_id)
        if dept_id:
            sql += " AND E.fk_deptid = ?"
            params.append(dept_id)
        sql += " ORDER BY E.empname"
        return DB.fetch_all(sql, params)


    @staticmethod
    def get_edu_bill_detail(bill_id):
        bid = safe_str(bill_id, 25)
        if not bid:
            return None
        mst = DB.fetch_one("""
            SELECT B.Pk_BillId AS id,
                   ISNULL(B.AutogenerateBillNo, '') AS bill_no,
                   ISNULL(B.ManualBillNo, '') AS manual_bill_no,
                   CASE WHEN B.BillDate IS NOT NULL THEN CONVERT(VARCHAR(10), B.BillDate, 103) ELSE '' END AS bill_date,
                   ISNULL(B.Fk_ddoId, '') AS budget_ddo_id,
                   ISNULL(CAST(B.Fk_SectorId AS VARCHAR(20)), '') AS sub_dept_id,
                   ISNULL(B.Fk_FundId, '') AS fund_id,
                   ISNULL(CAST(B.Fk_Anc AS VARCHAR(20)), '') AS scheme_id,
                   ISNULL(CAST(COALESCE(B.Fk_BudgetHeadId, BT.fk_budgetheadid) AS VARCHAR(20)), '') AS soe_id,
                   ISNULL(CAST(B.fk_provisionId AS VARCHAR(20)), '') AS provision_id,
                   ISNULL(B.AccordedBy, '') AS sanction_by,
                   CASE WHEN B.VideDate IS NOT NULL THEN CONVERT(VARCHAR(10), B.VideDate, 103) ELSE '' END AS vide_date,
                   ISNULL(B.VideNo, '') AS vide_no,
                   ISNULL(B.ManualVoucherNo, '') AS sub_voucher_no,
                   ISNULL(B.InFavourOf, '') AS in_favour_of,
                   ISNULL(B.InFavourOfIT, '') AS in_favour_of_it,
                   ISNULL(B.fk_APPDDOID, B.Fk_ddoId) AS bill_ddo_id,
                   ISNULL(B.Remarks, '') AS remarks,
                   CAST(ISNULL(B.GrossBillAmount, ISNULL(B.BillAmount, 0)) AS FLOAT) AS gross_amt,
                   CAST(ISNULL(B.TaxTotal, 0) AS FLOAT) AS tax_total,
                   CAST(ISNULL(B.BillAmount, 0) AS FLOAT) AS net_amt,
                   ISNULL(B.IsBillSubmit, 0) AS is_submit
            FROM Acct_Bill_Master B
            OUTER APPLY (SELECT TOP 1 fk_budgetheadid FROM Acct_BillBudgetHead_Trn WHERE fk_billid = B.Pk_BillId ORDER BY Pk_BillTrnID DESC) BT
            WHERE B.Pk_BillId = ?
        """, [bid])
        if not mst:
            return None
        emps = DB.fetch_all("""
            SELECT D.PK_eduid AS row_id, D.fk_empid AS pk_empid,
                   ISNULL(NULLIF(LTRIM(RTRIM(E.manualempcode)), ''), E.empcode) AS empcode,
                   ISNULL(E.empname, '') AS empname,
                   ISNULL(E.fk_bankid, '') AS bank_id,
                   ISNULL(BK.bankname, '') AS bank_name,
                   ISNULL(E.bankaccountno, '') AS account_no,
                   CASE WHEN D.fromdate IS NOT NULL THEN CONVERT(VARCHAR(10), D.fromdate, 103) ELSE '' END AS from_date,
                   CASE WHEN D.todate IS NOT NULL THEN CONVERT(VARCHAR(10), D.todate, 103) ELSE '' END AS to_date,
                   ISNULL(D.remarks, '') AS remarks
            FROM sal_education_allowance_details D
            INNER JOIN SAL_Employee_Mst E ON E.pk_empid = D.fk_empid
            LEFT JOIN SAL_Bank_Mst BK ON E.fk_bankid = BK.pk_bankid
            WHERE D.fk_billId = ?
            ORDER BY D.PK_eduid
        """, [bid])
        children = DB.fetch_all("""
            SELECT C.pk_chid AS row_id, C.fk_empid AS pk_empid,
                   ISNULL(NULLIF(LTRIM(RTRIM(E.manualempcode)), ''), E.empcode) AS empcode,
                   ISNULL(C.pname, ISNULL(E.empname, '')) AS parent_name,
                   ISNULL(C.name, '') AS child_name,
                   CASE WHEN C.dob_Child IS NOT NULL THEN CONVERT(VARCHAR(10), C.dob_Child, 103) ELSE '' END AS dob_child,
                   ISNULL(C.class, '') AS child_class,
                   ISNULL(C.schoolname, '') AS school_name,
                   CAST(ISNULL(C.TotAmount, ISNULL(C.amount, 0)) AS FLOAT) AS total_amt,
                   CAST(ISNULL(C.IT, 0) AS FLOAT) AS income_tax,
                   CAST(ISNULL(C.amount, 0) AS FLOAT) AS net_amt
            FROM SAL_education_allowance_chiled_detail C
            LEFT JOIN SAL_Employee_Mst E ON E.pk_empid = C.fk_empid
            WHERE C.fk_billId = ?
            ORDER BY C.pk_chid
        """, [bid])
        files = HrmsPayrollModel.get_bill_uploaded_files(bid)
        return {'master': mst, 'employees': emps, 'children': children, 'files': files}

    @staticmethod
    def save_edu_bill(form_data, user_id):
        pk_bill_id = safe_str(form_data.get('edit_bill_id'), 25)
        bddo = safe_str(form_data.get('budget_ddo_id'), 25)
        sub_dept = safe_int(form_data.get('sub_dept_id'), 0)
        fid = safe_str(form_data.get('fund_id'), 25)
        scheme_id = safe_int(form_data.get('scheme_id'), 0)
        soe_id = safe_int(form_data.get('soe_id'), 0)
        bill_date_iso = safe_date_iso(form_data.get('bill_date'))
        manual_bill_no = safe_str(form_data.get('manual_bill_no'), 120)
        prov_id = safe_int(form_data.get('provision_id'), 0) or None
        sanction_by = safe_str(form_data.get('sanction_by'), 100)
        vide_date_iso = safe_date_iso(form_data.get('vide_date')) or None
        vide_no = safe_str(form_data.get('vide_no'), 50)
        sub_voucher = safe_str(form_data.get('sub_voucher_no'), 50)
        in_favour = safe_str(form_data.get('in_favour_of'), 250)
        in_favour_it = safe_str(form_data.get('in_favour_of_it'), 100)
        bill_ddo = safe_str(form_data.get('bill_ddo_id'), 25) or bddo
        remarks = safe_str(form_data.get('remarks'), 250)
        reissue_id = safe_str(form_data.get('reissue_bill_id'), 15) or None
        is_submit = 1 if form_data.get('is_submit') else 0

        if not (bddo and sub_dept > 0 and fid and scheme_id > 0 and soe_id > 0 and bill_date_iso
                and sanction_by and in_favour and bill_ddo):
            return False, None, 'All mandatory (*) fields are required to save Education Allowance Bill.'

        e_ids = form_data.getlist('edu_emp_id') if hasattr(form_data, 'getlist') else []
        e_froms = form_data.getlist('edu_from_date') if hasattr(form_data, 'getlist') else []
        e_tos = form_data.getlist('edu_to_date') if hasattr(form_data, 'getlist') else []
        e_rems = form_data.getlist('edu_emp_remarks') if hasattr(form_data, 'getlist') else []

        emp_rows = []
        seen_e = set()
        for idx, eid in enumerate(e_ids):
            ceid = safe_str(eid, 15)
            if not ceid or ceid in seen_e:
                continue
            seen_e.add(ceid)
            fiso = safe_date_iso(e_froms[idx] if idx < len(e_froms) else '') or bill_date_iso
            tiso = safe_date_iso(e_tos[idx] if idx < len(e_tos) else '') or bill_date_iso
            erem = safe_str(e_rems[idx] if idx < len(e_rems) else '', 200)
            emp_rows.append((ceid, fiso, tiso, erem))

        c_eids = form_data.getlist('child_emp_id') if hasattr(form_data, 'getlist') else []
        c_pnames = form_data.getlist('child_parent_name') if hasattr(form_data, 'getlist') else []
        c_names = form_data.getlist('child_name') if hasattr(form_data, 'getlist') else []
        c_dobs = form_data.getlist('child_dob') if hasattr(form_data, 'getlist') else []
        c_classes = form_data.getlist('child_class') if hasattr(form_data, 'getlist') else []
        c_schools = form_data.getlist('child_school') if hasattr(form_data, 'getlist') else []
        c_tots = form_data.getlist('child_total_amt') if hasattr(form_data, 'getlist') else []
        c_its = form_data.getlist('child_it_amt') if hasattr(form_data, 'getlist') else []

        child_rows = []
        gross_tot = 0.0
        it_tot = 0.0
        net_tot = 0.0
        emp_it_map = {}
        for idx, ceid_raw in enumerate(c_eids):
            ceid = safe_str(ceid_raw, 15)
            cname = safe_str(c_names[idx] if idx < len(c_names) else '', 100)
            tot = round(safe_float(c_tots[idx] if idx < len(c_tots) else 0, 0.0), 2)
            if not ceid or not cname or tot <= 0:
                continue
            it_v = round(safe_float(c_its[idx] if idx < len(c_its) else 0, 0.0), 2)
            net_v = round(max(0.0, tot - it_v), 2)
            pname = safe_str(c_pnames[idx] if idx < len(c_pnames) else '', 100)
            dob_iso = safe_date_iso(c_dobs[idx] if idx < len(c_dobs) else '') or None
            cls = safe_str(c_classes[idx] if idx < len(c_classes) else '', 100)
            sch = safe_str(c_schools[idx] if idx < len(c_schools) else '', 200)
            child_rows.append((ceid, pname, cname, dob_iso, cls, sch, tot, it_v, net_v))
            gross_tot = round(gross_tot + tot, 2)
            it_tot = round(it_tot + it_v, 2)
            net_tot = round(net_tot + net_v, 2)
            emp_it_map[ceid] = round(emp_it_map.get(ceid, 0.0) + it_v, 2)
            if ceid not in seen_e:
                seen_e.add(ceid)
                emp_rows.append((ceid, bill_date_iso, bill_date_iso, ''))

        if not child_rows:
            return False, None, 'Please add at least one Child Detail row with Child Name and Total Amount > 0.'

        dt_obj = datetime.strptime(bill_date_iso, '%Y-%m-%d')
        b_month, b_year = dt_obj.month, dt_obj.year
        fin_id = HrmsPayrollModel._resolve_fin_id_for_month(b_month, b_year)
        uid = safe_str(user_id, 15) or 'CO-1'
        did = date_id_15()
        loc_id = DB.fetch_scalar("SELECT TOP 1 fk_locid FROM DDO_Loc_Mapping WHERE fk_ddoid = ?", [bill_ddo]) or ''

        if pk_bill_id:
            existing = DB.fetch_one("SELECT Pk_BillId, ISNULL(IsBillSubmit,0) AS sub, ISNULL(IsSenttoAcc,0) AS sent, AutogenerateBillNo FROM Acct_Bill_Master WHERE Pk_BillId = ?", [pk_bill_id])
            if not existing:
                return False, None, 'Education Allowance bill not found.'
            if existing.get('sent'):
                return False, None, 'Cannot update a bill already sent to accounts.'
            auto_no = existing['AutogenerateBillNo']
            DB.execute(
                """
                UPDATE Acct_Bill_Master
                SET Fk_FundId=?, Fk_Anc=?, Fk_SectorId=?, Fk_ddoId=?, Fk_BudgetHeadId=?,
                    Remarks=?, ManualVoucherNo=?, ManualBillNo=?, BillDate=?,
                    BillAmount=?, GrossBillAmount=?, TaxTotal=?, Fk_UpdUserId=?, ModifiedTime=GETDATE(), fk_updDateID=?,
                    IsBillSubmit=?, fk_provisionId=?, Fk_MonthId=?, Fk_YearId=?,
                    AccordedBy=?, VideDate=?, VideNo=?, InFavourOf=?, InFavourOfIT=?, fk_APPDDOID=?
                WHERE Pk_BillId=?
                """,
                [
                    fid, scheme_id, sub_dept, bddo, soe_id,
                    remarks, sub_voucher, manual_bill_no or auto_no, bill_date_iso,
                    net_tot, gross_tot, it_tot, uid, did,
                    is_submit, prov_id, b_month, b_year,
                    sanction_by, vide_date_iso, vide_no, in_favour, in_favour_it, bill_ddo,
                    pk_bill_id,
                ],
            )
            DB.execute("DELETE FROM Acct_BillBudgetHead_Trn WHERE fk_billid = ?", [pk_bill_id])
            DB.execute("DELETE FROM sal_education_allowance_details WHERE fk_billId = ?", [pk_bill_id])
            DB.execute("DELETE FROM SAL_education_allowance_chiled_detail WHERE fk_billId = ?", [pk_bill_id])
            DB.execute("DELETE FROM ACCT_EDAIT_BillDetails WHERE fk_billid = ?", [pk_bill_id])
            bill_id = pk_bill_id
        else:
            auto_no = HrmsPayrollModel.generate_special_acct_bill_no(bddo, sub_dept, 26, bill_date_iso)
            if not manual_bill_no:
                manual_bill_no = auto_no
            bill_id = next_prefixed_id('Acct_Bill_Master', 'Pk_BillId', 'CO-')
            DB.execute(
                """
                INSERT INTO Acct_Bill_Master (
                    Pk_BillId, Fk_BillTypeId, Fk_FundId, Fk_Anc, fk_locid, Fk_FinId,
                    Fk_SectorId, Fk_ddoId, Fk_BudgetHeadId, Remarks, ManualVoucherNo, ManualBillNo,
                    BillDate, CreateBillDate, BillAmount, TaxTotal, Fk_InsUserId, Fk_UpdUserId,
                    CreatedTime, ModifiedTime, AutogenerateBillNo, IsSenttoAcc, fk_insDateID, fk_updDateID,
                    GrossBillAmount, IsBillSubmit, IsFinalApproved, IsReject,
                    fk_rejectBillIRefId, PER_Adjustment_Status, fk_provisionId,
                    Fk_MonthId, Fk_YearId, AccordedBy, VideDate, VideNo, InFavourOf, InFavourOfIT, fk_APPDDOID
                ) VALUES (
                    ?, 26, ?, ?, ?, ?,
                    ?, ?, ?, ?, ?, ?,
                    ?, GETDATE(), ?, ?, ?, ?,
                    GETDATE(), GETDATE(), ?, 0, ?, ?,
                    ?, ?, 0, 0,
                    ?, 'P', ?,
                    ?, ?, ?, ?, ?, ?, ?, ?
                )
                """,
                [
                    bill_id, fid, scheme_id, loc_id, fin_id,
                    sub_dept, bddo, soe_id, remarks, sub_voucher, manual_bill_no,
                    bill_date_iso, net_tot, it_tot, uid, uid,
                    auto_no, did, did,
                    gross_tot, is_submit,
                    reissue_id, prov_id,
                    b_month, b_year, sanction_by, vide_date_iso, vide_no, in_favour, in_favour_it, bill_ddo,
                ],
            )

        DB.execute(
            "INSERT INTO Acct_BillBudgetHead_Trn (fk_billid, fk_budgetheadid, Amount) VALUES (?, ?, ?)",
            [bill_id, soe_id, gross_tot],
        )
        for (ceid, fiso, tiso, erem) in emp_rows:
            ecid = DB.fetch_scalar("SELECT fk_controllingid FROM SAL_Employee_Mst WHERE pk_empid = ?", [ceid]) or ''
            DB.execute(
                """
                INSERT INTO sal_education_allowance_details
                    (fk_billId, fk_empid, fk_ddoid, fk_fundid, fk_anc, fromdate, todate, remarks, fk_controllid)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                [bill_id, ceid, bill_ddo, fid, scheme_id, fiso, tiso, erem, ecid],
            )
        for (ceid, pname, cname, dob_iso, cls, sch, tot, it_v, net_v) in child_rows:
            DB.execute(
                """
                INSERT INTO SAL_education_allowance_chiled_detail
                    (fk_billId, fk_empid, pname, name, class, schoolname, amount, dob_Child, TotAmount, IT)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                [bill_id, ceid, pname, cname, cls, sch, net_v, dob_iso, tot, it_v],
            )
        if it_tot > 0:
            for ceid, eit in emp_it_map.items():
                if eit > 0:
                    DB.execute(
                        "INSERT INTO ACCT_EDAIT_BillDetails (fk_billid, fk_accbillid_IT, fk_empid, Amount) VALUES (?, NULL, ?, ?)",
                        [bill_id, ceid, eit],
                    )
        verb = 'updated' if pk_bill_id else 'saved'
        return True, bill_id, f"Education Allowance Bill {auto_no} {verb} successfully (Gross: {gross_tot:.2f}, IT: {it_tot:.2f}, Net: {net_tot:.2f})."

    # ==========================================================================
    # PAYROLL REPORT #1: SALARY SLIP / REGISTER REPORTS (SAL_SalarySlip_Register_SelCriteria.aspx)
    # ==========================================================================
    @staticmethod
    def get_salary_report_bills(month='', year='', controlling_id='', ddo_id='', fund_id='', scheme_id='', salary_type='R'):
        m = safe_int(month, 0, 0, 12)
        y = safe_int(year, 0, 0, 2100)
        if not (m and y):
            return []
        sql = """
            SELECT B.pk_billid AS id, ISNULL(B.billno, B.pk_billid) AS name
            FROM SAL_Salary_Bill_Mst B
            WHERE B.fk_monthId = ? AND B.fk_yearId = ?
        """
        params = [m, y]
        cid = safe_str(controlling_id, 25)
        if cid:
            sql += " AND B.fk_controllingid = ?"
            params.append(cid)
        ddo = safe_str(ddo_id, 25)
        if ddo:
            sql += " AND B.fk_ddoid = ?"
            params.append(ddo)
        fid = safe_str(fund_id, 25)
        if fid:
            sql += " AND (B.fk_fundid = ? OR B.fk_fundid_budget = ?)"
            params.extend([fid, fid])
        anc = safe_int(scheme_id, 0)
        if anc > 0:
            sql += " AND (B.fk_anc = ? OR B.fk_anc_budgent = ?)"
            params.extend([anc, anc])
        sql += " ORDER BY B.billno"
        return DB.fetch_all(sql, params)

    @staticmethod
    def get_salary_slip_register_rows(filters):
        month = safe_int(filters.get('month'), 0, 0, 12)
        year = safe_int(filters.get('year'), 0, 0, 2100)
        if not (month and year):
            latest = DB.fetch_one("SELECT TOP 1 fk_monthId, fk_yearId FROM SAL_Salary_Master ORDER BY fk_yearId DESC, fk_monthId DESC")
            if latest:
                month = month or int(latest['fk_monthId'])
                year = year or int(latest['fk_yearId'])
            else:
                now = datetime.now()
                month, year = month or now.month, year or now.year

        sal_type = safe_str(filters.get('salary_type'), 20)
        is_stop = sal_type.upper() in ('S', 'STOP SALARY')

        sql = """
            SELECT TOP 500
                   S.pk_salid AS id, S.fk_empid,
                   ISNULL(NULLIF(LTRIM(RTRIM(E.manualempcode)), ''), E.empcode) AS empcode,
                   ISNULL(E.empname, '') AS empname,
                   ISNULL(CAST(E.ecrno AS VARCHAR(30)), '') AS ecrno,
                   ISNULL(CAST(E.ecrpageno AS VARCHAR(30)), '') AS ecrpageno,
                   ISNULL(DDO.Description, '') AS ddo_name,
                   ISNULL(DP.description, '') AS department,
                   ISNULL(DS.designation, '') AS designation,
                   ISNULL(ST.saltype, 'Seventh Pay Scale') AS salary_type_name,
                   ISNULL(F.fundtype, '') AS fund_type,
                   CASE WHEN AH.Headcode IS NOT NULL THEN RTRIM(AH.Headcode) + ' | ' + ISNULL(AH.HeadDescription, '') ELSE 'Unmapped Scheme' END AS scheme_label,
                   ISNULL(B.billno, ISNULL(S.billno, '0')) AS bill_no,
                   ISNULL(S.bankacno, ISNULL(E.bankaccountno, '')) AS bankacno,
                   ISNULL(BK.bankname, '') AS bankname,
                   CAST(ISNULL(S.basic, 0) AS FLOAT) AS basic,
                   CAST(ISNULL(S.gradepay, 0) AS FLOAT) AS gradepay,
                   CAST(ISNULL(S.EarnGross, 0) AS FLOAT) AS gross,
                   CAST(ISNULL(S.IT, 0) + ISNULL(S.CsurCharge, 0) + ISNULL(S.ECessCharge, 0) AS FLOAT) AS it_amt,
                   CAST(ISNULL(S.LoanDedAmt, 0) AS FLOAT) AS loan_ded,
                   CAST(ISNULL(S.InsDedAmt, 0) AS FLOAT) AS ins_ded,
                   CAST(ISNULL(S.TotalDeductions, 0) AS FLOAT) AS deductions,
                   CAST(ISNULL(S.NetPay, 0) AS FLOAT) AS net_pay,
                   S.fk_monthId, S.fk_yearId, S.fk_billid, S.salaryno
            FROM SAL_Salary_Master S
            INNER JOIN SAL_Employee_Mst E ON S.fk_empid = E.pk_empid
            LEFT JOIN DDO_Mst DDO ON S.fk_ddoid = DDO.pk_ddoid
            LEFT JOIN Department_Mst DP ON S.fk_deptid = DP.pk_deptid
            LEFT JOIN SAL_Designation_Mst DS ON S.fk_desgid = DS.pk_desgid
            LEFT JOIN SAL_SalaryType_Mst ST ON S.fk_saltypeid = ST.pk_saltypeid
            LEFT JOIN fundtype_master F ON S.fk_fundid = F.pk_fundid
            LEFT JOIN SAL_Salary_Bill_Mst B ON S.fk_billid = B.pk_billid
            LEFT JOIN Acct_HeadCode AH ON COALESCE(B.fk_anc_budgent, S.fk_anc) = AH.pk_anc
            LEFT JOIN SAL_Bank_Mst BK ON S.fk_bankid = BK.pk_bankid
            WHERE S.fk_monthId = ? AND S.fk_yearId = ?
              AND ISNULL(S.stopsalary, 'N') = ?
        """
        params = [month, year, 'Y' if is_stop else 'N']
        if safe_str(filters.get('emp_code'), 25):
            ec = f"%{safe_str(filters['emp_code'], 25)}%"
            sql += " AND (E.empcode LIKE ? OR E.manualempcode LIKE ?)"
            params.extend([ec, ec])
        if safe_str(filters.get('emp_name'), 120):
            sql += " AND E.empname LIKE ?"
            params.append(f"%{safe_str(filters['emp_name'], 120)}%")
        if safe_str(filters.get('controlling_id'), 25):
            sql += " AND S.fk_controllingid = ?"
            params.append(safe_str(filters['controlling_id'], 25))
        if safe_str(filters.get('ddo_id'), 25):
            sql += " AND S.fk_ddoid = ?"
            params.append(safe_str(filters['ddo_id'], 25))
        if safe_str(filters.get('dept_id'), 25):
            sql += " AND S.fk_deptid = ?"
            params.append(safe_str(filters['dept_id'], 25))
        if safe_str(filters.get('desig_id'), 25):
            sql += " AND S.fk_desgid = ?"
            params.append(safe_str(filters['desig_id'], 25))
        if safe_str(filters.get('nature_id'), 25):
            sql += " AND S.fk_natureid = ?"
            params.append(safe_str(filters['nature_id'], 25))
        if safe_str(filters.get('fund_id'), 25):
            sql += " AND S.fk_fundid = ?"
            params.append(safe_str(filters['fund_id'], 25))
        if safe_int(filters.get('scheme_id'), 0) > 0:
            sql += " AND S.fk_anc = ?"
            params.append(safe_int(filters['scheme_id'], 0))
        if safe_str(filters.get('bill_id'), 25):
            sql += " AND S.fk_billid = ?"
            params.append(safe_str(filters['bill_id'], 25))
        if safe_int(filters.get('salary_no'), 0) > 0:
            sql += " AND ISNULL(S.salaryno, 1) = ?"
            params.append(safe_int(filters['salary_no'], 0))

        rt = safe_str(filters.get('report_type'), 40)
        if 'SchemeWise' in rt or rt == 'Pay Bill':
            sql += " ORDER BY scheme_label, CASE WHEN TRY_CAST(E.ecrpageno AS FLOAT) IS NULL THEN 1 ELSE 0 END, TRY_CAST(E.ecrpageno AS FLOAT), E.empname"
        else:
            sql += " ORDER BY CASE WHEN TRY_CAST(E.ecrpageno AS FLOAT) IS NULL THEN 1 ELSE 0 END, TRY_CAST(E.ecrpageno AS FLOAT), E.empname"
        return DB.fetch_all(sql, params), month, year

    @staticmethod
    def get_pay_sheet_detailed_matrix(rows):
        """Fetch dynamic head-wise Earnings & Deductions matrix matching live SAL_SalaryRegister_View.aspx."""
        if not rows:
            return [], [], {}
        sal_ids = [r['id'] for r in rows]
        head_map = {}
        earn_heads = {}
        ded_heads = {}
        # Employer-only contribution heads excluded from Monthly Pay Bill deduction columns
        excl_contrib_ids = {149, 114, 106}
        for i in range(0, len(sal_ids), 200):
            chunk = sal_ids[i:i + 200]
            ph = ','.join(['?'] * len(chunk))
            hrows = DB.fetch_all(f"""
                SELECT SD.fk_salid, H.pk_headid,
                       ISNULL(NULLIF(LTRIM(RTRIM(H.shortdesc)), ''), H.description) AS hname,
                       H.headtype, ISNULL(H.displayorder, 999) AS ord,
                       CAST(ISNULL(SD.paid_amount, 0) AS FLOAT) AS amt
                FROM SAL_SalaryHead_Details SD
                INNER JOIN SAL_Head_Mst H ON H.pk_headid = SD.fk_headid
                WHERE SD.fk_salid IN ({ph}) AND ISNULL(SD.paid_amount, 0) <> 0
                  AND ISNULL(H.blocksummation, 0) = 0
                  AND ISNULL(H.SalRegShow_Flag, 'Y') = 'Y'
            """, chunk)
            for hr in hrows:
                sid = hr['fk_salid']
                hid = int(hr['pk_headid'])
                if hid in excl_contrib_ids:
                    continue
                head_map.setdefault(sid, {})[hid] = head_map.get(sid, {}).get(hid, 0.0) + float(hr['amt'])
                if hr['headtype'] == 'E':
                    earn_heads[hid] = (int(hr['ord']), hr['hname'])
                elif hr['headtype'] == 'D':
                    ded_heads[hid] = (int(hr['ord']), hr['hname'])
            # Include Loan & Advance deductions (GPF Adv, Mari Loan, HBL, etc.) directly inside Deduction Part
            lrows = DB.fetch_all(f"""
                SELECT SL.fk_salid, H.pk_headid,
                       ISNULL(NULLIF(LTRIM(RTRIM(H.shortdesc)), ''), H.description) AS hname,
                       ISNULL(H.displayorder, 999) AS ord,
                       CAST(SUM(ISNULL(SL.amount, 0)) AS FLOAT) AS amt
                FROM SAL_SalaryLoan_Details SL
                INNER JOIN SAL_Head_Mst H ON H.pk_headid = SL.fk_headid
                WHERE SL.fk_salid IN ({ph}) AND ISNULL(SL.amount, 0) <> 0
                GROUP BY SL.fk_salid, H.pk_headid, H.shortdesc, H.description, H.displayorder
            """, chunk)
            for lr in lrows:
                sid = lr['fk_salid']
                hid = int(lr['pk_headid'])
                head_map.setdefault(sid, {})[hid] = head_map.get(sid, {}).get(hid, 0.0) + float(lr['amt'])
                ded_heads[hid] = (int(lr['ord']), lr['hname'])
            # Include Insurance deductions (GS LIS, LIC, GIS) directly inside Deduction Part
            irows = DB.fetch_all(f"""
                SELECT SI.fk_salid, H.pk_headid,
                       ISNULL(NULLIF(LTRIM(RTRIM(H.shortdesc)), ''), H.description) AS hname,
                       ISNULL(H.displayorder, 999) AS ord,
                       CAST(SUM(ISNULL(SI.amount, 0)) AS FLOAT) AS amt
                FROM SAL_SalaryInsurance_Details SI
                INNER JOIN SAL_Head_Mst H ON H.pk_headid = SI.fk_headid
                WHERE SI.fk_salid IN ({ph}) AND ISNULL(SI.amount, 0) <> 0
                GROUP BY SI.fk_salid, H.pk_headid, H.shortdesc, H.description, H.displayorder
            """, chunk)
            for ir in irows:
                sid = ir['fk_salid']
                hid = int(ir['pk_headid'])
                head_map.setdefault(sid, {})[hid] = head_map.get(sid, {}).get(hid, 0.0) + float(ir['amt'])
                ded_heads[hid] = (int(ir['ord']), ir['hname'])

        # Include ITAX as the last Deduction Part column when any employee has IT > 0
        if any(abs(float(r.get('it_amt') or 0)) > 0 for r in rows):
            ded_heads['__IT__'] = (99999, 'ITAX')
            for r in rows:
                it_v = float(r.get('it_amt') or 0)
                if it_v != 0:
                    head_map.setdefault(r['id'], {})['__IT__'] = it_v

        e_cols = [(hid, name) for hid, (_, name) in sorted(earn_heads.items(), key=lambda x: (x[1][0], str(x[0])))]
        d_cols = [(hid, name) for hid, (_, name) in sorted(ded_heads.items(), key=lambda x: (x[1][0], str(x[0])))]
        return e_cols, d_cols, head_map

    # ==========================================================================
    # PAYROLL REPORT #2: DEDUCTIONS DETAILS (SAL_Deduction_Rpt.aspx?Mwpid=878)
    # ==========================================================================
    _DED_TYPE_LABELS = {
        'L': 'LOAN',
        'A': 'ADVANCE',
        'I': 'INSURANCE',
        'O': 'Other Deduction',
        'T': 'Income Tax',
        'G': 'GPF',
        'C': 'CPF',
        'P': 'NPS',
    }
    _DED_HEAD_MAP = {
        'L': [97, 99, 100, 145, 127, 134, 60],
        'A': [91, 27],
        'I': [122, 15, 14],
        'O': [21, 33, 92, 94, 95, 96, 98, 102, 116, 150],
        'G': [89, 10, 149],
        'C': [93, 125, 114],
        'P': [107, 106, 121],
    }

    @staticmethod
    def get_deduction_heads_by_type(ded_type=''):
        dt = safe_str(ded_type, 20).upper()
        # Accept either single-char live code or full label
        label_to_code = {v.upper(): k for k, v in HrmsPayrollModel._DED_TYPE_LABELS.items()}
        dt = label_to_code.get(dt, dt)
        if dt == 'T':
            return [{'id': '1', 'name': 'Income Tax (TDS)'}]
        if dt == 'G':
            return [
                {'id': 'GPF_ALL', 'name': 'General Provident Fund (All)'},
                {'id': '89', 'name': 'GPF(SUB)'},
                {'id': '10', 'name': 'GPF(Opt)'},
                {'id': '149', 'name': 'GPF Contribution'},
            ]
        if dt == 'C':
            return [
                {'id': 'CPF_ALL', 'name': 'CPF (Sub + Opt + Contribution)'},
                {'id': '93', 'name': 'CPF(Sub)'},
                {'id': '125', 'name': 'CPF(Opt)'},
                {'id': '114', 'name': 'CPF Contribution'},
            ]
        if dt == 'P':
            return [
                {'id': 'NPS_ALL', 'name': 'NPS (Annex III / IV / Part I & II)'},
                {'id': '107', 'name': 'New Pension Scheme (NPS)'},
                {'id': '106', 'name': 'NPS Contribution'},
                {'id': '121', 'name': 'EPF(NPS)'},
            ]
        ids = HrmsPayrollModel._DED_HEAD_MAP.get(dt)
        if not ids:
            return []
        ph = ','.join(['?'] * len(ids))
        return DB.fetch_all(
            f"SELECT CAST(pk_headid AS VARCHAR(20)) AS id, description AS name FROM SAL_Head_Mst WHERE pk_headid IN ({ph}) ORDER BY description",
            ids,
        )

    @staticmethod
    def get_deduction_report_live(filters):
        month = safe_int(filters.get('month'), 0, 0, 12)
        year = safe_int(filters.get('year'), 0, 0, 2100)
        if not (month and year):
            latest = DB.fetch_one("SELECT TOP 1 fk_monthId, fk_yearId FROM SAL_Salary_Master ORDER BY fk_yearId DESC, fk_monthId DESC")
            if latest:
                month = month or int(latest['fk_monthId'])
                year = year or int(latest['fk_yearId'])
            else:
                now = datetime.now()
                month, year = month or now.month, year or now.year

        dt_raw = safe_str(filters.get('deduction_type'), 30).upper()
        label_to_code = {v.upper(): k for k, v in HrmsPayrollModel._DED_TYPE_LABELS.items()}
        dt = label_to_code.get(dt_raw, dt_raw) or 'G'
        head_id = safe_str(filters.get('head_id'), 25)
        bill_type = safe_str(filters.get('bill_type'), 20).upper()
        suppress_zero = str(filters.get('suppress_zero', '1')) not in ('0', 'false', 'False', '')

        common_where = ["S.fk_monthId = ?", "S.fk_yearId = ?"]
        params = [month, year]
        if bill_type in ('S', 'STOP SALARY BILL'):
            common_where.append("S.stopsalary = 'Y'")
        elif bill_type in ('R', 'REGULAR BILL'):
            common_where.append("ISNULL(S.stopsalary, 'N') <> 'Y'")

        if safe_str(filters.get('emp_code'), 30):
            ec = f"%{safe_str(filters['emp_code'], 30)}%"
            common_where.append("(E.empcode LIKE ? OR ISNULL(E.manualempcode,'') LIKE ?)")
            params.extend([ec, ec])
        if safe_str(filters.get('emp_name'), 120):
            common_where.append("E.empname LIKE ?")
            params.append(f"%{safe_str(filters['emp_name'], 120)}%")
        if safe_str(filters.get('controlling_id'), 25):
            common_where.append("S.fk_controllingid = ?")
            params.append(safe_str(filters['controlling_id'], 25))
        if safe_str(filters.get('ddo_id'), 25):
            common_where.append("S.fk_ddoid = ?")
            params.append(safe_str(filters['ddo_id'], 25))
        if safe_str(filters.get('dept_id'), 25):
            common_where.append("S.fk_deptid = ?")
            params.append(safe_str(filters['dept_id'], 25))
        if safe_str(filters.get('bank_id'), 25):
            common_where.append("S.fk_bankid = ?")
            params.append(safe_str(filters['bank_id'], 25))
        if safe_str(filters.get('fund_id'), 25):
            common_where.append("S.fk_fundid = ?")
            params.append(safe_str(filters['fund_id'], 25))
        if safe_int(filters.get('scheme_id'), 0) > 0:
            common_where.append("S.fk_anc = ?")
            params.append(safe_int(filters['scheme_id'], 0))
        if safe_str(filters.get('class_id'), 25):
            common_where.append("DS.fk_classId = ?")
            params.append(safe_str(filters['class_id'], 25))
        if safe_str(filters.get('bill_id'), 25):
            common_where.append("S.fk_billid = ?")
            params.append(safe_str(filters['bill_id'], 25))

        w_sql = ' AND '.join(common_where)

        if dt == 'T':
            amt_cond = " AND (ISNULL(S.IT, 0) + ISNULL(S.CsurCharge, 0) + ISNULL(S.ECessCharge, 0)) > 0" if suppress_zero else ""
            rows = DB.fetch_all(f"""
                SELECT TOP 500
                       ISNULL(NULLIF(LTRIM(RTRIM(E.manualempcode)), ''), E.empcode) AS empcode,
                       ISNULL(E.empname, '') AS empname,
                       ISNULL(DS.designation, '') AS designation,
                       ISNULL(DP.description, '') AS department,
                       ISNULL(DDO.Description, '') AS ddo,
                       ISNULL(E.panno, '') AS ref_no,
                       'Income Tax (TDS)' AS head_name,
                       CAST(ISNULL(S.EarnGross, 0) AS FLOAT) AS extra_amt,
                       CAST(ISNULL(S.IT, 0) + ISNULL(S.CsurCharge, 0) + ISNULL(S.ECessCharge, 0) AS FLOAT) AS amount,
                       0.0 AS balance_amt
                FROM SAL_Salary_Master S
                INNER JOIN SAL_Employee_Mst E ON S.fk_empid = E.pk_empid
                LEFT JOIN SAL_Designation_Mst DS ON S.fk_desgid = DS.pk_desgid
                LEFT JOIN Department_Mst DP ON S.fk_deptid = DP.pk_deptid
                LEFT JOIN DDO_Mst DDO ON S.fk_ddoid = DDO.pk_ddoid
                WHERE {w_sql}{amt_cond}
                ORDER BY DDO.Description, E.empname
            """, params)
            return rows, month, year, dt

        if dt in ('L', 'A'):
            allowed = HrmsPayrollModel._DED_HEAD_MAP[dt]
            sel_hid = safe_int(head_id, 0)
            target_ids = [sel_hid] if sel_hid in allowed else allowed
            ph = ','.join(['?'] * len(target_ids))
            amt_cond = " AND ISNULL(SL.amount, 0) > 0" if suppress_zero else ""
            rows = DB.fetch_all(f"""
                SELECT TOP 500
                       ISNULL(NULLIF(LTRIM(RTRIM(E.manualempcode)), ''), E.empcode) AS empcode,
                       ISNULL(E.empname, '') AS empname,
                       ISNULL(DS.designation, '') AS designation,
                       ISNULL(DP.description, '') AS department,
                       ISNULL(DDO.Description, '') AS ddo,
                       ISNULL(SL.fk_lid, '') AS ref_no,
                       ISNULL(H.description, '') AS head_name,
                       CAST(ISNULL(SL.lamount, 0) AS FLOAT) AS extra_amt,
                       CAST(ISNULL(SL.amount, 0) AS FLOAT) AS amount,
                       CAST(ISNULL(SL.balAmount, 0) AS FLOAT) AS balance_amt
                FROM SAL_Salary_Master S
                INNER JOIN SAL_SalaryLoan_Details SL ON S.pk_salid = SL.fk_salid
                INNER JOIN SAL_Head_Mst H ON SL.fk_headid = H.pk_headid
                INNER JOIN SAL_Employee_Mst E ON S.fk_empid = E.pk_empid
                LEFT JOIN SAL_Designation_Mst DS ON S.fk_desgid = DS.pk_desgid
                LEFT JOIN Department_Mst DP ON S.fk_deptid = DP.pk_deptid
                LEFT JOIN DDO_Mst DDO ON S.fk_ddoid = DDO.pk_ddoid
                WHERE {w_sql} AND SL.fk_headid IN ({ph}){amt_cond}
                ORDER BY H.description, E.empname
            """, params + target_ids)
            return rows, month, year, dt

        if dt == 'I':
            allowed = HrmsPayrollModel._DED_HEAD_MAP['I']
            sel_hid = safe_int(head_id, 0)
            target_ids = [sel_hid] if sel_hid in allowed else allowed
            ph = ','.join(['?'] * len(target_ids))
            amt_cond = " AND ISNULL(SI.amount, 0) > 0" if suppress_zero else ""
            rows = DB.fetch_all(f"""
                SELECT TOP 500
                       ISNULL(NULLIF(LTRIM(RTRIM(E.manualempcode)), ''), E.empcode) AS empcode,
                       ISNULL(E.empname, '') AS empname,
                       ISNULL(DS.designation, '') AS designation,
                       ISNULL(DP.description, '') AS department,
                       ISNULL(DDO.Description, '') AS ddo,
                       ISNULL(ITR.manualInscode, ISNULL(SI.fk_insid, '')) AS ref_no,
                       ISNULL(H.description, '') AS head_name,
                       0.0 AS extra_amt,
                       CAST(ISNULL(SI.amount, 0) AS FLOAT) AS amount,
                       0.0 AS balance_amt
                FROM SAL_Salary_Master S
                INNER JOIN SAL_SalaryInsurance_Details SI ON S.pk_salid = SI.fk_salid
                INNER JOIN SAL_Head_Mst H ON SI.fk_headid = H.pk_headid
                LEFT JOIN SAL_InsuranceTransaction_Details ITR ON ITR.pk_insid = SI.fk_insid
                INNER JOIN SAL_Employee_Mst E ON S.fk_empid = E.pk_empid
                LEFT JOIN SAL_Designation_Mst DS ON S.fk_desgid = DS.pk_desgid
                LEFT JOIN Department_Mst DP ON S.fk_deptid = DP.pk_deptid
                LEFT JOIN DDO_Mst DDO ON S.fk_ddoid = DDO.pk_ddoid
                WHERE {w_sql} AND SI.fk_headid IN ({ph}){amt_cond}
                ORDER BY H.description, E.empname
            """, params + target_ids)
            return rows, month, year, dt

        # G / C / P / O -> SAL_SalaryHead_Details
        allowed = HrmsPayrollModel._DED_HEAD_MAP.get(dt, HrmsPayrollModel._DED_HEAD_MAP['O'])
        sel_hid = safe_int(head_id, 0)
        target_ids = [sel_hid] if sel_hid in allowed else allowed
        ph = ','.join(['?'] * len(target_ids))
        amt_cond = " AND ISNULL(SD.paid_amount, 0) > 0" if suppress_zero else ""
        rows = DB.fetch_all(f"""
            SELECT TOP 500
                   ISNULL(NULLIF(LTRIM(RTRIM(E.manualempcode)), ''), E.empcode) AS empcode,
                   ISNULL(E.empname, '') AS empname,
                   ISNULL(DS.designation, '') AS designation,
                   ISNULL(DP.description, '') AS department,
                   ISNULL(DDO.Description, '') AS ddo,
                   ISNULL(PF.gpfno, ISNULL(E.pfileno, '')) AS ref_no,
                   ISNULL(H.description, '') AS head_name,
                   CAST(ISNULL(S.basic, 0) AS FLOAT) AS extra_amt,
                   CAST(ISNULL(SD.paid_amount, 0) AS FLOAT) AS amount,
                   0.0 AS balance_amt
            FROM SAL_Salary_Master S
            INNER JOIN SAL_SalaryHead_Details SD ON S.pk_salid = SD.fk_salid
            INNER JOIN SAL_Head_Mst H ON SD.fk_headid = H.pk_headid
            INNER JOIN SAL_Employee_Mst E ON S.fk_empid = E.pk_empid
            LEFT JOIN SAL_Designation_Mst DS ON S.fk_desgid = DS.pk_desgid
            LEFT JOIN Department_Mst DP ON S.fk_deptid = DP.pk_deptid
            LEFT JOIN DDO_Mst DDO ON S.fk_ddoid = DDO.pk_ddoid
            OUTER APPLY (SELECT TOP 1 gpfno FROM gpf_employee_details G WHERE G.fk_empid = E.pk_empid ORDER BY G.PK_Id DESC) PF
            WHERE {w_sql} AND SD.fk_headid IN ({ph}){amt_cond}
            ORDER BY H.description, E.empname
        """, params + target_ids)
        return rows, month, year, dt

    # ==========================================================================
    # PAYROLL REPORT #3: BANK STATEMENT (SAL_SalaryTransferToBank_SelCriteria.aspx)
    # ==========================================================================
    @staticmethod
    def get_bank_statement_live(filters):
        month = safe_int(filters.get('month'), 0, 0, 12)
        year = safe_int(filters.get('year'), 0, 0, 2100)
        if not (month and year):
            latest = DB.fetch_one("SELECT TOP 1 fk_monthId, fk_yearId FROM SAL_Salary_Master ORDER BY fk_yearId DESC, fk_monthId DESC")
            if latest:
                month = month or int(latest['fk_monthId'])
                year = year or int(latest['fk_yearId'])
            else:
                now = datetime.now()
                month, year = month or now.month, year or now.year

        sql = """
            SELECT S.pk_salid AS id,
                   ISNULL(NULLIF(LTRIM(RTRIM(E.manualempcode)), ''), E.empcode) AS empcode,
                   ISNULL(E.empname, '') AS empname,
                   ISNULL(DS.designation, '') AS designation,
                   ISNULL(DP.description, '') AS department,
                   ISNULL(DDO.Description, '') AS ddo,
                   ISNULL(CO.description, '') AS controlling_office,
                   CASE WHEN ISNULL(AH.HeadDescription, '') <> '' AND ISNULL(AH.Headcode, '') <> ''
                        THEN AH.HeadDescription + ' - ' + AH.Headcode
                        ELSE ISNULL(AH.Headcode, '') END AS scheme_label,
                   ISNULL(PF.gpfno, ISNULL(E.pfileno, '')) AS pf_no,
                   ISNULL(BK.bankname, 'Cash / Cheque') AS bankname,
                   ISNULL(BK.IFSCCode, '') AS ifsc_code,
                   ISNULL(NULLIF(LTRIM(RTRIM(S.bankacno)), ''), ISNULL(E.bankaccountno, '')) AS bankacno,
                   CAST(ISNULL(S.EarnGross, 0) AS FLOAT) AS gross,
                   CAST(ISNULL(S.TotalDeductions, 0) AS FLOAT) AS deductions,
                   CAST(ISNULL(S.NetPay, 0) AS FLOAT) AS net_pay
            FROM SAL_Salary_Master S
            INNER JOIN SAL_Employee_Mst E ON S.fk_empid = E.pk_empid
            LEFT JOIN SAL_Designation_Mst DS ON S.fk_desgid = DS.pk_desgid
            LEFT JOIN Department_Mst DP ON S.fk_deptid = DP.pk_deptid
            LEFT JOIN DDO_Mst DDO ON S.fk_ddoid = DDO.pk_ddoid
            LEFT JOIN Sal_ControllingOffice_Mst CO ON S.fk_controllingid = CO.pk_Controllid
            LEFT JOIN SAL_Salary_Bill_Mst SB ON S.fk_billid = SB.pk_billid
            LEFT JOIN Acct_HeadCode AH ON COALESCE(SB.fk_anc_budgent, S.fk_anc) = AH.pk_anc
            LEFT JOIN SAL_Bank_Mst BK ON COALESCE(S.fk_bankid, E.fk_bankid) = BK.pk_bankid
            OUTER APPLY (SELECT TOP 1 gpfno FROM gpf_employee_details G WHERE G.fk_empid = E.pk_empid ORDER BY G.PK_Id DESC) PF
            WHERE S.fk_monthId = ? AND S.fk_yearId = ?
        """
        params = [month, year]
        bill_type = safe_str(filters.get('bill_type'), 20).upper()
        if bill_type in ('S', 'STOP SALARY BILL'):
            sql += " AND S.stopsalary = 'Y'"
        elif bill_type in ('R', 'REGULAR BILL'):
            sql += " AND ISNULL(S.stopsalary, 'N') <> 'Y'"

        if safe_str(filters.get('emp_code'), 30):
            sql += " AND E.empcode LIKE ?"
            params.append(f"%{safe_str(filters['emp_code'], 30)}%")
        if safe_str(filters.get('manual_emp_code'), 40):
            sql += " AND ISNULL(E.manualempcode, '') LIKE ?"
            params.append(f"%{safe_str(filters['manual_emp_code'], 40)}%")
        if safe_str(filters.get('emp_name'), 120):
            sql += " AND E.empname LIKE ?"
            params.append(f"%{safe_str(filters['emp_name'], 120)}%")
        if safe_str(filters.get('controlling_id'), 25):
            sql += " AND S.fk_controllingid = ?"
            params.append(safe_str(filters['controlling_id'], 25))
        if safe_str(filters.get('loc_id'), 25):
            sql += " AND S.fk_locid = ?"
            params.append(safe_str(filters['loc_id'], 25))
        if safe_str(filters.get('ddo_id'), 25):
            sql += " AND S.fk_ddoid = ?"
            params.append(safe_str(filters['ddo_id'], 25))
        if safe_str(filters.get('desig_id'), 25):
            sql += " AND S.fk_desgid = ?"
            params.append(safe_str(filters['desig_id'], 25))
        if safe_str(filters.get('dept_id'), 25):
            sql += " AND S.fk_deptid = ?"
            params.append(safe_str(filters['dept_id'], 25))
        if safe_str(filters.get('nature_id'), 25):
            sql += " AND S.fk_natureid = ?"
            params.append(safe_str(filters['nature_id'], 25))
        if safe_str(filters.get('bank_id'), 25):
            sql += " AND COALESCE(S.fk_bankid, E.fk_bankid) = ?"
            params.append(safe_str(filters['bank_id'], 25))
        if safe_str(filters.get('fund_id'), 25):
            sql += " AND S.fk_fundid = ?"
            params.append(safe_str(filters['fund_id'], 25))
        if safe_int(filters.get('scheme_id'), 0) > 0:
            sc_i = safe_int(filters['scheme_id'], 0)
            sql += " AND (S.fk_anc = ? OR ISNULL(SB.fk_anc_budgent, 0) = ?)"
            params.extend([sc_i, sc_i])
        if safe_str(filters.get('bill_id'), 25):
            sql += " AND S.fk_billid = ?"
            params.append(safe_str(filters['bill_id'], 25))
        if str(filters.get('suppress_zero', '')) in ('1', 'on', 'true', 'True'):
            sql += " AND ISNULL(S.NetPay, 0) > 0"

        sql += " ORDER BY ISNULL(BK.bankname, 'ZZZ'), E.empname"
        return DB.fetch_all(sql, params), month, year

    # ==========================================================================
    # PAYROLL REPORT #4: MONTH/YEAR WISE REGISTER (SAL_SalaryRegister_Yearly_SelCriteria.aspx)
    # ==========================================================================
    @staticmethod
    def get_month_year_register_live(filters):
        fyr = safe_int(filters.get('from_year'), 0)
        tyr = safe_int(filters.get('to_year'), 0)
        fm = safe_int(filters.get('from_month'), 0, 0, 12)
        tm = safe_int(filters.get('to_month'), 0, 0, 12)
        if not (fyr and tyr and fm and tm):
            latest = DB.fetch_one("SELECT TOP 1 fk_monthId, fk_yearId FROM SAL_Salary_Master ORDER BY fk_yearId DESC, fk_monthId DESC")
            if latest:
                lm, ly = int(latest['fk_monthId']), int(latest['fk_yearId'])
            else:
                now = datetime.now()
                lm, ly = now.month, now.year
            fyr = fyr or ly
            tyr = tyr or ly
            fm = fm or max(1, lm - 2)
            tm = tm or lm

        sql = """
            SELECT TOP 800
                   S.pk_salid AS id, S.fk_monthId, S.fk_yearId,
                   ISNULL(NULLIF(LTRIM(RTRIM(E.manualempcode)), ''), E.empcode) AS empcode,
                   ISNULL(E.empname, '') AS empname,
                   ISNULL(E.panno, '') AS panno,
                   ISNULL(DS.designation, '') AS designation,
                   ISNULL(DP.description, '') AS department,
                   ISNULL(DDO.Description, '') AS ddo,
                   ISNULL(F.fundtype, '') AS fund_type,
                   ISNULL(PF.PFType, '') AS pf_type,
                   CAST(ISNULL(S.basic, 0) AS FLOAT) AS basic,
                   CAST(ISNULL(S.EarnGross, 0) AS FLOAT) AS gross,
                   CAST(ISNULL(S.IT, 0) + ISNULL(S.CsurCharge, 0) + ISNULL(S.ECessCharge, 0) AS FLOAT) AS it_amt,
                   CAST(ISNULL(S.ProfTax, 0) AS FLOAT) AS pt_amt,
                   CAST(ISNULL(S.LoanDedAmt, 0) AS FLOAT) AS loan_ded,
                   CAST(ISNULL(S.InsDedAmt, 0) AS FLOAT) AS ins_ded,
                   CAST(ISNULL(S.TotalDeductions, 0) AS FLOAT) AS deductions,
                   CAST(ISNULL(S.NetPay, 0) AS FLOAT) AS net_pay
            FROM SAL_Salary_Master S
            INNER JOIN SAL_Employee_Mst E ON S.fk_empid = E.pk_empid
            LEFT JOIN SAL_Designation_Mst DS ON S.fk_desgid = DS.pk_desgid
            LEFT JOIN Department_Mst DP ON S.fk_deptid = DP.pk_deptid
            LEFT JOIN DDO_Mst DDO ON S.fk_ddoid = DDO.pk_ddoid
            LEFT JOIN fundtype_master F ON S.fk_fundid = F.pk_fundid
            OUTER APPLY (SELECT TOP 1 PFType FROM gpf_employee_details G WHERE G.fk_empid = E.pk_empid ORDER BY G.PK_Id DESC) PF
            WHERE (S.fk_yearId * 100 + S.fk_monthId) BETWEEN ? AND ?
        """
        params = [fyr * 100 + fm, tyr * 100 + tm]
        if safe_str(filters.get('emp_code'), 30):
            sql += " AND E.empcode LIKE ?"
            params.append(f"%{safe_str(filters['emp_code'], 30)}%")
        if safe_str(filters.get('manual_emp_code'), 40):
            sql += " AND ISNULL(E.manualempcode, '') LIKE ?"
            params.append(f"%{safe_str(filters['manual_emp_code'], 40)}%")
        if safe_str(filters.get('emp_name'), 120):
            sql += " AND E.empname LIKE ?"
            params.append(f"%{safe_str(filters['emp_name'], 120)}%")
        if safe_str(filters.get('controlling_id'), 25):
            sql += " AND S.fk_controllingid = ?"
            params.append(safe_str(filters['controlling_id'], 25))
        if safe_str(filters.get('loc_id'), 25):
            sql += " AND S.fk_locid = ?"
            params.append(safe_str(filters['loc_id'], 25))
        if safe_str(filters.get('ddo_id'), 25):
            sql += " AND S.fk_ddoid = ?"
            params.append(safe_str(filters['ddo_id'], 25))
        if safe_str(filters.get('desig_id'), 25):
            sql += " AND S.fk_desgid = ?"
            params.append(safe_str(filters['desig_id'], 25))
        if safe_str(filters.get('dept_id'), 25):
            sql += " AND S.fk_deptid = ?"
            params.append(safe_str(filters['dept_id'], 25))
        if safe_str(filters.get('nature_id'), 25):
            sql += " AND S.fk_natureid = ?"
            params.append(safe_str(filters['nature_id'], 25))
        if safe_str(filters.get('city_id'), 25):
            sql += " AND S.fk_cityid = ?"
            params.append(safe_str(filters['city_id'], 25))
        if safe_str(filters.get('class_id'), 25):
            sql += " AND DS.fk_classId = ?"
            params.append(safe_str(filters['class_id'], 25))
        if safe_str(filters.get('fund_id'), 25):
            sql += " AND S.fk_fundid = ?"
            params.append(safe_str(filters['fund_id'], 25))
        if safe_int(filters.get('scheme_id'), 0) > 0:
            sql += " AND S.fk_anc = ?"
            params.append(safe_int(filters['scheme_id'], 0))
        pft = safe_str(filters.get('pf_type'), 5).upper()
        if pft in ('G', 'P', 'C'):
            sql += " AND UPPER(ISNULL(PF.PFType, '')) = ?"
            params.append(pft)
        rt = safe_str(filters.get('report_type'), 20)
        if rt in ('1', 'IT Register'):
            sql += " AND (ISNULL(S.IT, 0) + ISNULL(S.CsurCharge, 0) + ISNULL(S.ECessCharge, 0)) > 0"
        if rt in ('2', 'Salary Statement'):
            sql += " ORDER BY E.empname, S.fk_yearId ASC, S.fk_monthId ASC"
        else:
            sql += " ORDER BY S.fk_yearId DESC, S.fk_monthId DESC, E.empname"
        return DB.fetch_all(sql, params), fm, tm, fyr, tyr

    # ==========================================================================
    # PAYROLL REPORT #6: GROSS SALARY CLASS WISE (SAL_GrossSalaryClassWise_Rpt.aspx)
    # ==========================================================================
    @staticmethod
    def get_gross_classwise_live(filters):
        fyr = safe_int(filters.get('from_year'), 0)
        tyr = safe_int(filters.get('to_year'), 0)
        fm = safe_int(filters.get('from_month'), 0, 0, 12)
        tm = safe_int(filters.get('to_month'), 0, 0, 12)
        if not (fyr and tyr and fm and tm):
            latest = DB.fetch_one("SELECT TOP 1 fk_monthId, fk_yearId FROM SAL_Salary_Master ORDER BY fk_yearId DESC, fk_monthId DESC")
            ly = int(latest['fk_yearId']) if latest else datetime.now().year
            lm = int(latest['fk_monthId']) if latest else datetime.now().month
            fyr = fyr or ly
            tyr = tyr or ly
            fm = fm or 1
            tm = tm or lm
        sql = """
            SELECT ISNULL(CL.classname, 'Unassigned') AS class_name,
                   S.fk_monthId, S.fk_yearId,
                   COUNT(DISTINCT S.fk_empid) AS emp_count,
                   COUNT(*) AS salary_rows,
                   CAST(SUM(ISNULL(H1.paid_amount, ISNULL(S.basic, 0))) AS FLOAT) AS total_basic,
                   CAST(SUM(ISNULL(DA.paid_amount, 0)) AS FLOAT) AS total_da,
                   CAST(SUM(ISNULL(S.EarnGross, 0)) AS FLOAT) AS total_gross,
                   CAST(SUM(ISNULL(S.IT, 0) + ISNULL(S.CsurCharge, 0) + ISNULL(S.ECessCharge, 0)) AS FLOAT) AS total_it,
                   CAST(SUM(ISNULL(S.TotalDeductions, 0)) AS FLOAT) AS total_ded,
                   CAST(SUM(ISNULL(S.NetPay, 0)) AS FLOAT) AS total_net
            FROM SAL_Salary_Master S
            LEFT JOIN SAL_Designation_Mst D ON S.fk_desgid = D.pk_desgid
            LEFT JOIN SAL_Class_Mst CL ON D.fk_classId = CL.pk_classid
            OUTER APPLY (
                SELECT SUM(ISNULL(SD1.paid_amount, 0)) AS paid_amount
                FROM SAL_SalaryHead_Details SD1
                WHERE SD1.fk_salid = S.pk_salid AND SD1.fk_headid = 1
            ) H1
            OUTER APPLY (
                SELECT SUM(ISNULL(SD2.paid_amount, 0)) AS paid_amount
                FROM SAL_SalaryHead_Details SD2
                WHERE SD2.fk_salid = S.pk_salid AND SD2.fk_headid = 3
            ) DA
            WHERE (S.fk_yearId * 100 + S.fk_monthId) BETWEEN ? AND ?
        """
        params = [fyr * 100 + fm, tyr * 100 + tm]
        if safe_str(filters.get('class_id'), 25):
            sql += " AND D.fk_classId = ?"
            params.append(safe_str(filters['class_id'], 25))
        if safe_str(filters.get('controlling_id'), 25):
            sql += " AND S.fk_controllingid = ?"
            params.append(safe_str(filters['controlling_id'], 25))
        if safe_str(filters.get('ddo_id'), 25):
            sql += " AND S.fk_ddoid = ?"
            params.append(safe_str(filters['ddo_id'], 25))
        if safe_str(filters.get('desig_id'), 25):
            sql += " AND S.fk_desgid = ?"
            params.append(safe_str(filters['desig_id'], 25))
        if safe_str(filters.get('dept_id'), 25):
            sql += " AND S.fk_deptid = ?"
            params.append(safe_str(filters['dept_id'], 25))
        sql += " GROUP BY ISNULL(CL.classname, 'Unassigned'), S.fk_monthId, S.fk_yearId ORDER BY S.fk_yearId DESC, S.fk_monthId DESC, class_name ASC"
        return DB.fetch_all(sql, params), fm, tm, fyr, tyr

    # ==========================================================================
    # PAYROLL REPORTS #7 & #8: ARREAR REPORT & ARREAR BANK STATEMENT
    # ==========================================================================
    @staticmethod
    def get_arrear_report_bills(month='', year='', controlling_id='', fund_id='', arrear_type=''):
        m = safe_int(month, 0, 0, 12)
        y = safe_int(year, 0, 0, 2100)
        if not (m and y):
            return []
        sql = """
            SELECT B.pk_billid AS id, ISNULL(B.billno, B.pk_billid) AS name
            FROM SAL_Arrear_Bill_Mst B
            WHERE B.fk_monthId = ? AND B.fk_yearId = ?
        """
        params = [m, y]
        if safe_str(controlling_id, 25):
            sql += " AND B.fk_Controllid = ?"
            params.append(safe_str(controlling_id, 25))
        if safe_str(fund_id, 25):
            sql += " AND (B.fk_fundid = ? OR B.fk_fundid_budget = ?)"
            fid = safe_str(fund_id, 25)
            params.extend([fid, fid])
        at = safe_str(arrear_type, 5).upper()
        if at in ('D', 'I'):
            sql += " AND B.arreartype = ?"
            params.append(at)
        sql += " ORDER BY B.billno"
        return DB.fetch_all(sql, params)

    @staticmethod
    def get_arrear_report_live(filters):
        month = safe_int(filters.get('month'), 0, 0, 12)
        year = safe_int(filters.get('year'), 0, 0, 2100)
        if not (month and year):
            latest = DB.fetch_one("SELECT TOP 1 fk_monthId, fk_yearId FROM SAL_Employee_Arrear_Mst ORDER BY fk_yearId DESC, fk_monthId DESC")
            if latest:
                month = month or int(latest['fk_monthId'])
                year = year or int(latest['fk_yearId'])
            else:
                now = datetime.now()
                month, year = month or now.month, year or now.year

        sql = """
            SELECT TOP 600
                   A.pk_arrearid AS id,
                   ISNULL(NULLIF(LTRIM(RTRIM(E.manualempcode)), ''), E.empcode) AS empcode,
                   ISNULL(E.empname, '') AS empname,
                   ISNULL(E.panno, '') AS panno,
                   ISNULL(PF.gpfno, ISNULL(E.pfileno, '')) AS pf_no,
                   ISNULL(PF.PFType, '') AS pf_type,
                   ISNULL(DS.designation, '') AS designation,
                   ISNULL(DP.description, '') AS department,
                   ISNULL(DDO.Description, '') AS ddo,
                   ISNULL(BK.bankname, 'Cash / Cheque') AS bankname,
                   ISNULL(BK.IFSCCode, '') AS ifsc_code,
                   ISNULL(NULLIF(LTRIM(RTRIM(A.bankacno)), ''), ISNULL(E.bankaccountno, '')) AS bankacno,
                   A.fk_monthId, A.fk_yearId, ISNULL(A.arreartype, '') AS arreartype,
                   CASE WHEN A.fromdate IS NOT NULL THEN CONVERT(VARCHAR(10), A.fromdate, 103) ELSE '' END AS fromdate,
                   CASE WHEN A.todate IS NOT NULL THEN CONVERT(VARCHAR(10), A.todate, 103) ELSE '' END AS todate,
                   CAST(ISNULL(A.RateGross, 0) AS FLOAT) AS rate_gross,
                   CAST(ISNULL(A.GrossTotal, 0) AS FLOAT) AS gross,
                   CAST(ISNULL(A.TotNPS, 0) AS FLOAT) AS tot_nps,
                   CAST(ISNULL(A.IT, 0) + ISNULL(A.CsurCharge, 0) + ISNULL(A.ECessChage, 0) AS FLOAT) AS it_amt,
                   CAST(ISNULL(A.TotalDeductions, 0) AS FLOAT) AS deductions,
                   CAST(ISNULL(A.NetPay, 0) AS FLOAT) AS net_pay,
                   ISNULL(A.transfertopf, 0) AS transfertopf
            FROM SAL_Employee_Arrear_Mst A
            INNER JOIN SAL_Employee_Mst E ON A.fk_empid = E.pk_empid
            LEFT JOIN SAL_Designation_Mst DS ON A.fk_desgid = DS.pk_desgid
            LEFT JOIN Department_Mst DP ON A.fk_deptid = DP.pk_deptid
            LEFT JOIN DDO_Mst DDO ON A.fk_ddoid = DDO.pk_ddoid
            LEFT JOIN SAL_Bank_Mst BK ON COALESCE(A.fk_bankid, E.fk_bankid) = BK.pk_bankid
            OUTER APPLY (SELECT TOP 1 gpfno, PFType FROM gpf_employee_details G WHERE G.fk_empid = E.pk_empid ORDER BY G.PK_Id DESC) PF
            WHERE A.fk_monthId = ? AND A.fk_yearId = ?
        """
        params = [month, year]
        if safe_str(filters.get('emp_code'), 30):
            ec = f"%{safe_str(filters['emp_code'], 30)}%"
            sql += " AND (E.empcode LIKE ? OR ISNULL(E.manualempcode,'') LIKE ?)"
            params.extend([ec, ec])
        if safe_str(filters.get('emp_name'), 120):
            sql += " AND E.empname LIKE ?"
            params.append(f"%{safe_str(filters['emp_name'], 120)}%")
        if safe_str(filters.get('controlling_id'), 25):
            sql += " AND A.fk_Controllid = ?"
            params.append(safe_str(filters['controlling_id'], 25))
        if safe_str(filters.get('fund_id'), 25):
            sql += " AND A.fk_fundid = ?"
            params.append(safe_str(filters['fund_id'], 25))
        if safe_str(filters.get('bill_id'), 25):
            sql += " AND A.fk_billid = ?"
            params.append(safe_str(filters['bill_id'], 25))
        if safe_str(filters.get('bank_id'), 25):
            sql += " AND COALESCE(A.fk_bankid, E.fk_bankid) = ?"
            params.append(safe_str(filters['bank_id'], 25))
        at = safe_str(filters.get('arrear_type'), 20).upper()
        if at in ('D', 'DA ARREAR'):
            sql += " AND A.arreartype IN ('D', 'DA')"
        elif at in ('I', 'OTHER ARREAR'):
            sql += " AND A.arreartype NOT IN ('D', 'DA')"
        rt = safe_str(filters.get('report_type'), 30)
        if rt in ('15', 'IT Statement'):
            sql += " AND (ISNULL(A.IT, 0) + ISNULL(A.CsurCharge, 0) + ISNULL(A.ECessChage, 0)) > 0"
        elif rt in ('12', 'GPF Deduction'):
            sql += " AND (UPPER(ISNULL(PF.PFType,'')) = 'G' OR ISNULL(A.transfertopf, 0) = 1)"
        elif rt in ('13', 'CPF Deduction'):
            sql += " AND UPPER(ISNULL(PF.PFType,'')) = 'C'"
        elif rt in ('14', 'NPS Deduction'):
            sql += " AND (ISNULL(A.TotNPS, 0) > 0 OR UPPER(ISNULL(PF.PFType,'')) = 'P')"
        elif rt in ('17', 'Recovery'):
            sql += " AND ISNULL(A.TotalDeductions, 0) > 0"
        elif rt in ('2', 'PF Bank Statement'):
            sql += " AND (ISNULL(A.TotNPS, 0) > 0 OR ISNULL(A.transfertopf, 0) = 1)"
        if str(filters.get('suppress', '')) in ('1', 'on', 'true', 'True'):
            sql += " AND ISNULL(A.NetPay, 0) > 0"
        sql += " ORDER BY ISNULL(BK.bankname, 'ZZZ'), E.empname"
        return DB.fetch_all(sql, params), month, year

    # ==========================================================================
    # PAYROLL REPORT #10: YEARLY STATUS REPORT (Sal_LTC_LeaveEnchGratuity_Rpt.aspx)
    # ==========================================================================
    @staticmethod
    def get_yearly_status_live(filters):
        fyr = safe_int(filters.get('from_year'), 0)
        tyr = safe_int(filters.get('to_year'), 0)
        fm = safe_int(filters.get('from_month'), 0, 0, 12)
        tm = safe_int(filters.get('to_month'), 0, 0, 12)
        if not (fyr and tyr and fm and tm):
            now = datetime.now()
            fyr = fyr or (now.year - 1 if now.month < 4 else now.year)
            tyr = tyr or (fyr + 1)
            fm = fm or 4
            tm = tm or 3

        rt = safe_str(filters.get('report_type'), 30) or '0'
        ym_from = fyr * 100 + fm
        ym_to = tyr * 100 + tm

        def _emp_filters(alias_e='E'):
            w, p = [], []
            if safe_str(filters.get('emp_code'), 30):
                ec = f"%{safe_str(filters['emp_code'], 30)}%"
                w.append(f"({alias_e}.empcode LIKE ? OR ISNULL({alias_e}.manualempcode,'') LIKE ?)")
                p.extend([ec, ec])
            if safe_str(filters.get('emp_name'), 120):
                w.append(f"{alias_e}.empname LIKE ?")
                p.append(f"%{safe_str(filters['emp_name'], 120)}%")
            if safe_str(filters.get('controlling_id'), 25):
                w.append(f"{alias_e}.fk_controllingid = ?")
                p.append(safe_str(filters['controlling_id'], 25))
            if safe_str(filters.get('ddo_id'), 25):
                w.append(f"{alias_e}.fk_ddoid = ?")
                p.append(safe_str(filters['ddo_id'], 25))
            if safe_str(filters.get('desig_id'), 25):
                w.append(f"{alias_e}.fk_desgid = ?")
                p.append(safe_str(filters['desig_id'], 25))
            if safe_str(filters.get('dept_id'), 25):
                w.append(f"{alias_e}.fk_deptid = ?")
                p.append(safe_str(filters['dept_id'], 25))
            if safe_str(filters.get('fund_id'), 25):
                w.append(f"{alias_e}.fk_fundid = ?")
                p.append(safe_str(filters['fund_id'], 25))
            if safe_int(filters.get('scheme_id'), 0) > 0:
                w.append(f"{alias_e}.fk_anc = ?")
                p.append(safe_int(filters['scheme_id'], 0))
            return (' AND ' + ' AND '.join(w)) if w else '', p

        ew, ep = _emp_filters('E')

        if rt in ('0', 'LTC'):
            raw = DB.fetch_all(f"""
                SELECT TOP 800
                       ISNULL(NULLIF(LTRIM(RTRIM(E.manualempcode)), ''), E.empcode) AS empcode,
                       ISNULL(B.billno, '') AS billno,
                       ISNULL(E.empname, '') AS empname,
                       ISNULL(DP.description, '') AS department,
                       ISNULL(AH.Headcode, '') AS scheme_code,
                       CAST(ISNULL(T.Basic, 0) AS FLOAT) AS basic,
                       CAST(ISNULL(T.DA, 0) AS FLOAT) AS da,
                       CAST(ISNULL(T.IT, 0) AS FLOAT) AS it_amt,
                       CAST(ISNULL(T.Total, ISNULL(T.Basic, 0) + ISNULL(T.DA, 0)) AS FLOAT) AS net_amt
                FROM SAL_LTCApply_Trn T
                INNER JOIN SAL_Employee_Mst E ON T.fk_empid = E.pk_empid
                LEFT JOIN SAL_LTC_Bill_Mst B ON T.fk_billid = B.pk_billid
                LEFT JOIN Department_Mst DP ON E.fk_deptid = DP.pk_deptid
                LEFT JOIN Acct_HeadCode AH ON COALESCE(E.fk_anc, B.fk_anc) = AH.pk_anc
                WHERE T.fk_billid IS NOT NULL
                  AND (COALESCE(B.fk_yearId, T.fk_yearid) * 100 + COALESCE(B.fk_monthId, T.fk_monthid)) BETWEEN ? AND ? {ew}
                ORDER BY ISNULL(AH.Headcode, ''), T.Pk_LTCid ASC
            """, [ym_from, ym_to] + ep)
            if not raw:
                # Legacy fallback when LTC stored directly on SAL_LTC_Bill_Mst
                raw = DB.fetch_all(f"""
                    SELECT TOP 800
                           ISNULL(NULLIF(LTRIM(RTRIM(E.manualempcode)), ''), E.empcode) AS empcode,
                           ISNULL(B.billno, '') AS billno,
                           ISNULL(E.empname, '') AS empname,
                           ISNULL(DP.description, '') AS department,
                           ISNULL(AH.Headcode, '') AS scheme_code,
                           CAST(ISNULL(B.Basic, 0) AS FLOAT) AS basic,
                           CAST(ISNULL(B.DA, 0) AS FLOAT) AS da,
                           CAST(ISNULL(B.IT, 0) AS FLOAT) AS it_amt,
                           CAST(ISNULL(B.Basic, 0) + ISNULL(B.DA, 0) AS FLOAT) AS net_amt
                    FROM SAL_LTC_Bill_Mst B
                    INNER JOIN SAL_Employee_Mst E ON B.fk_empid = E.pk_empid
                    LEFT JOIN Department_Mst DP ON E.fk_deptid = DP.pk_deptid
                    LEFT JOIN Acct_HeadCode AH ON COALESCE(E.fk_anc, B.fk_anc) = AH.pk_anc
                    WHERE (B.fk_yearId * 100 + B.fk_monthId) BETWEEN ? AND ? {ew}
                    ORDER BY ISNULL(AH.Headcode, ''), B.dated ASC
                """, [ym_from, ym_to] + ep)
            cols = ['SNo.', 'Emp Code', 'Bill No', 'Emp Name', 'Department', 'Scheme', 'Income Tax', 'Net Amount']
            rows = [[
                i + 1, r['empcode'], r['billno'], r['empname'], r['department'],
                r['scheme_code'], f"{int(round(r['it_amt'])):,}", f"{int(round(r['net_amt'])):,}"
            ] for i, r in enumerate(raw)]
            tot_it = sum(r['it_amt'] for r in raw)
            tot = sum(r['net_amt'] for r in raw)
            trow = ['', '', '', '', '', 'Total Amount', f"{int(round(tot_it))}", f"{int(round(tot))}"]
            return cols, rows, trow, tot, fm, tm, fyr, tyr

        if rt in ('1', '2', 'Gratuity', 'Gratuity Arrear'):
            is_arr = 1 if rt in ('2', 'Gratuity Arrear') else 0
            raw = DB.fetch_all(f"""
                SELECT TOP 400 ISNULL(BM.AutogenerateBillNo, ISNULL(G.fk_BillId, '')) AS billno,
                       CASE WHEN BM.BillDate IS NOT NULL THEN CONVERT(VARCHAR(10), BM.BillDate, 103) ELSE '' END AS bdate,
                       ISNULL(NULLIF(LTRIM(RTRIM(E.manualempcode)), ''), E.empcode) AS empcode,
                       ISNULL(E.empname, '') AS empname, ISNULL(DP.description, '') AS department,
                       CAST(ISNULL(G.amount, 0) AS FLOAT) AS amount,
                       CAST(ISNULL(G.Already_PaidGratuity, 0) AS FLOAT) AS paid,
                       CAST(ISNULL(G.Tobe_PaidGratuity, 0) AS FLOAT) AS to_pay
                FROM SAL_Gratuity_bill_dtl G
                INNER JOIN SAL_Employee_Mst E ON G.fk_empid = E.pk_empid
                LEFT JOIN Department_Mst DP ON E.fk_deptid = DP.pk_deptid
                LEFT JOIN Acct_Bill_Master BM ON BM.Pk_BillId = G.fk_BillId
                WHERE ISNULL(G.IsArrear, 0) = ?
                  AND (BM.BillDate IS NULL OR (YEAR(BM.BillDate) * 100 + MONTH(BM.BillDate)) BETWEEN ? AND ?) {ew}
                ORDER BY G.pk_grtId DESC
            """, [is_arr, ym_from, ym_to] + ep)
            cols = ['S.No.', 'Bill No', 'Bill Date', 'Emp Code', 'Employee Name', 'Department', 'Total Amt', 'Already Paid', 'To Be Paid']
            rows = [[i+1, r['billno'], r['bdate'], r['empcode'], r['empname'], r['department'], f"{r['amount']:.2f}", f"{r['paid']:.2f}", f"{r['to_pay']:.2f}"] for i, r in enumerate(raw)]
            tot = sum(r['to_pay'] for r in raw)
            trow = ['', '', 'GRAND TOTAL', '', f'{len(raw)} Records', '', f"{sum(r['amount'] for r in raw):.2f}", f"{sum(r['paid'] for r in raw):.2f}", f"{tot:.2f}"]
            return cols, rows, trow, tot, fm, tm, fyr, tyr

        if rt in ('3', '4', 'Leave Encashment', 'Leave Encashment Arrear'):
            is_arr = 1 if rt in ('4', 'Leave Encashment Arrear') else 0
            raw = DB.fetch_all(f"""
                SELECT TOP 400 ISNULL(NULLIF(LTRIM(RTRIM(E.manualempcode)), ''), E.empcode) AS empcode,
                       ISNULL(E.empname, '') AS empname, ISNULL(DP.description, '') AS department,
                       CASE WHEN T.encashdate IS NOT NULL THEN CONVERT(VARCHAR(10), T.encashdate, 103) ELSE '' END AS encashdate,
                       CAST(ISNULL(T.encashedleaves, 0) AS FLOAT) AS leaves,
                       CAST(ISNULL(T.totalamount, 0) AS FLOAT) AS totalamount,
                       CAST(ISNULL(T.IncomeTax, 0) AS FLOAT) AS it_amt,
                       CAST(ISNULL(T.NetPayment, 0) AS FLOAT) AS net_pay
                FROM SAL_Leave_Encashment_Trn T
                INNER JOIN SAL_Employee_Mst E ON T.fk_empid = E.pk_empid
                LEFT JOIN Department_Mst DP ON E.fk_deptid = DP.pk_deptid
                WHERE ISNULL(T.isArrear, 0) = ?
                  AND (T.fk_yearid * 100 + T.fk_monthid) BETWEEN ? AND ? {ew}
                ORDER BY T.encashdate DESC
            """, [is_arr, ym_from, ym_to] + ep)
            cols = ['S.No.', 'Emp Code', 'Employee Name', 'Department', 'Date', 'Days', 'Total Amt', 'Income Tax', 'Net Pay']
            rows = [[i+1, r['empcode'], r['empname'], r['department'], r['encashdate'], f"{r['leaves']:.0f}", f"{r['totalamount']:.2f}", f"{r['it_amt']:.2f}", f"{r['net_pay']:.2f}"] for i, r in enumerate(raw)]
            tot = sum(r['net_pay'] for r in raw)
            trow = ['', '', 'GRAND TOTAL', f'{len(raw)} Records', '', '', f"{sum(r['totalamount'] for r in raw):.2f}", f"{sum(r['it_amt'] for r in raw):.2f}", f"{tot:.2f}"]
            return cols, rows, trow, tot, fm, tm, fyr, tyr

        if rt in ('5', 'Education Allowance'):
            raw = DB.fetch_all(f"""
                SELECT TOP 400 ISNULL(BM.AutogenerateBillNo, ISNULL(ED.fk_billId, '')) AS billno,
                       ISNULL(NULLIF(LTRIM(RTRIM(E.manualempcode)), ''), E.empcode) AS empcode,
                       ISNULL(E.empname, '') AS empname, ISNULL(DDO.Description, '') AS ddo,
                       CASE WHEN ED.fromdate IS NOT NULL THEN CONVERT(VARCHAR(10), ED.fromdate, 103) ELSE '' END AS fdate,
                       CASE WHEN ED.todate IS NOT NULL THEN CONVERT(VARCHAR(10), ED.todate, 103) ELSE '' END AS tdate,
                       CAST(ISNULL(CH.tot_amt, ISNULL(ED.amount, 0)) AS FLOAT) AS amount,
                       CAST(ISNULL(CH.it_amt, ISNULL(ED.IT, 0)) AS FLOAT) AS it_amt
                FROM sal_education_allowance_details ED
                INNER JOIN SAL_Employee_Mst E ON ED.fk_empid = E.pk_empid
                LEFT JOIN DDO_Mst DDO ON ED.fk_ddoid = DDO.pk_ddoid
                LEFT JOIN Acct_Bill_Master BM ON BM.Pk_BillId = ED.fk_billId
                OUTER APPLY (
                    SELECT SUM(ISNULL(C.TotAmount, C.amount)) AS tot_amt, SUM(ISNULL(C.IT, 0)) AS it_amt
                    FROM SAL_education_allowance_chiled_detail C
                    WHERE C.fk_billId = ED.fk_billId AND C.fk_empid = ED.fk_empid
                ) CH
                WHERE (BM.BillDate IS NULL OR (YEAR(BM.BillDate) * 100 + MONTH(BM.BillDate)) BETWEEN ? AND ?) {ew}
                ORDER BY ED.PK_eduid DESC
            """, [ym_from, ym_to] + ep)
            cols = ['S.No.', 'Bill No', 'Emp Code', 'Employee Name', 'DDO', 'From Date', 'To Date', 'Gross Amt', 'Income Tax']
            rows = [[i+1, r['billno'], r['empcode'], r['empname'], r['ddo'], r['fdate'], r['tdate'], f"{r['amount']:.2f}", f"{r['it_amt']:.2f}"] for i, r in enumerate(raw)]
            tot = sum(r['amount'] for r in raw)
            trow = ['', '', 'GRAND TOTAL', f'{len(raw)} Records', '', '', '', f"{tot:.2f}", f"{sum(r['it_amt'] for r in raw):.2f}"]
            return cols, rows, trow, tot, fm, tm, fyr, tyr

        if rt in ('6', 'Arrear'):
            raw = DB.fetch_all(f"""
                SELECT TOP 400 ISNULL(NULLIF(LTRIM(RTRIM(E.manualempcode)), ''), E.empcode) AS empcode,
                       ISNULL(E.empname, '') AS empname, ISNULL(DP.description, '') AS department,
                       A.fk_monthId, A.fk_yearId,
                       CASE WHEN A.fromdate IS NOT NULL THEN CONVERT(VARCHAR(10), A.fromdate, 103) ELSE '' END AS fdate,
                       CASE WHEN A.todate IS NOT NULL THEN CONVERT(VARCHAR(10), A.todate, 103) ELSE '' END AS tdate,
                       CAST(ISNULL(A.GrossTotal, 0) AS FLOAT) AS gross,
                       CAST(ISNULL(A.IT, 0) AS FLOAT) AS it_amt,
                       CAST(ISNULL(A.NetPay, 0) AS FLOAT) AS net_pay
                FROM SAL_Employee_Arrear_Mst A
                INNER JOIN SAL_Employee_Mst E ON A.fk_empid = E.pk_empid
                LEFT JOIN Department_Mst DP ON A.fk_deptid = DP.pk_deptid
                WHERE (A.fk_yearId * 100 + A.fk_monthId) BETWEEN ? AND ? {ew}
                ORDER BY A.fk_yearId DESC, A.fk_monthId DESC, E.empname
            """, [ym_from, ym_to] + ep)
            cols = ['S.No.', 'Emp Code', 'Employee Name', 'Department', 'Month/Year', 'From', 'To', 'Gross', 'IT', 'Net Pay']
            rows = [[i+1, r['empcode'], r['empname'], r['department'], f"{r['fk_monthId']}/{r['fk_yearId']}", r['fdate'], r['tdate'], f"{r['gross']:.2f}", f"{r['it_amt']:.2f}", f"{r['net_pay']:.2f}"] for i, r in enumerate(raw)]
            tot = sum(r['net_pay'] for r in raw)
            trow = ['', '', 'GRAND TOTAL', f'{len(raw)} Records', '', '', '', f"{sum(r['gross'] for r in raw):.2f}", f"{sum(r['it_amt'] for r in raw):.2f}", f"{tot:.2f}"]
            return cols, rows, trow, tot, fm, tm, fyr, tyr

        # '7' Pay Stopped Salary
        raw = DB.fetch_all(f"""
            SELECT TOP 400 ISNULL(NULLIF(LTRIM(RTRIM(E.manualempcode)), ''), E.empcode) AS empcode,
                   ISNULL(E.empname, '') AS empname, ISNULL(DS.designation, '') AS designation,
                   ISNULL(DP.description, '') AS department, S.fk_monthId, S.fk_yearId,
                   CAST(ISNULL(S.EarnGross, 0) AS FLOAT) AS gross,
                   CAST(ISNULL(S.TotalDeductions, 0) AS FLOAT) AS ded,
                   CAST(ISNULL(S.NetPay, 0) AS FLOAT) AS net_pay
            FROM SAL_Salary_Master S
            INNER JOIN SAL_Employee_Mst E ON S.fk_empid = E.pk_empid
            LEFT JOIN SAL_Designation_Mst DS ON S.fk_desgid = DS.pk_desgid
            LEFT JOIN Department_Mst DP ON S.fk_deptid = DP.pk_deptid
            WHERE S.stopsalary = 'Y' AND (S.fk_yearId * 100 + S.fk_monthId) BETWEEN ? AND ? {ew}
            ORDER BY S.fk_yearId DESC, S.fk_monthId DESC, E.empname
        """, [ym_from, ym_to] + ep)
        cols = ['S.No.', 'Emp Code', 'Employee Name', 'Designation', 'Department', 'Month/Year', 'Gross', 'Deductions', 'Net Pay']
        rows = [[i+1, r['empcode'], r['empname'], r['designation'], r['department'], f"{r['fk_monthId']}/{r['fk_yearId']}", f"{r['gross']:.2f}", f"{r['ded']:.2f}", f"{r['net_pay']:.2f}"] for i, r in enumerate(raw)]
        tot = sum(r['net_pay'] for r in raw)
        trow = ['', '', 'GRAND TOTAL', f'{len(raw)} Records', '', '', f"{sum(r['gross'] for r in raw):.2f}", f"{sum(r['ded'] for r in raw):.2f}", f"{tot:.2f}"]
        return cols, rows, trow, tot, fm, tm, fyr, tyr

    # ==========================================================================
    # PAYROLL REPORT #11: POST DETAILS (SAL_PostDetail_Report.aspx?Mwpid=4883)
    # ==========================================================================
    @staticmethod
    def get_post_details_live(filters, view_mode='PREVIEW'):
        where = ["1=1"]
        params = []
        if safe_str(filters.get('controlling_id'), 25):
            where.append("M.fk_ControllId = ?")
            params.append(safe_str(filters['controlling_id'], 25))
        if safe_str(filters.get('ddo_id'), 25):
            where.append("M.fk_ddoid = ?")
            params.append(safe_str(filters['ddo_id'], 25))
        if safe_str(filters.get('dept_id'), 25):
            where.append("M.fk_deptid = ?")
            params.append(safe_str(filters['dept_id'], 25))
        if safe_str(filters.get('section_id'), 25):
            where.append("M.fk_sectionid = ?")
            params.append(safe_str(filters['section_id'], 25))
        if safe_str(filters.get('desig_id'), 25):
            where.append("M.fk_desigid = ?")
            params.append(safe_str(filters['desig_id'], 25))
        if safe_str(filters.get('grade_id'), 25):
            where.append("M.fk_gradeid = ?")
            params.append(safe_str(filters['grade_id'], 25))
        if safe_str(filters.get('fund_id'), 25):
            where.append("M.fk_fundtypeid = ?")
            params.append(safe_str(filters['fund_id'], 25))
        if safe_int(filters.get('scheme_id'), 0) > 0:
            where.append("M.fk_anc = ?")
            params.append(safe_int(filters['scheme_id'], 0))
        et = safe_str(filters.get('emp_type'), 20).upper()
        if et in ('U', 'TEACHING'):
            where.append("ISNULL(CL.isTeaching, ISNULL(DS.isteaching, 0)) = 1")
        elif et in ('N', 'NON TEACHING'):
            where.append("ISNULL(CL.isTeaching, ISNULL(DS.isteaching, 0)) = 0")
        w_sql = ' AND '.join(where)

        vm = safe_str(view_mode, 30).upper()
        if vm == 'SCHEME WISE':
            rows = DB.fetch_all(f"""
                SELECT TOP 500
                       ISNULL(F.fundtype, 'Unassigned') AS fund_type,
                       ISNULL(AH.Headcode, '') + CASE WHEN ISNULL(AH.HeadDescription,'') <> '' THEN ' - ' + AH.HeadDescription ELSE '' END AS scheme_name,
                       ISNULL(DS.designation, '') AS designation,
                       SUM(ISNULL(M.posts, 0)) AS total_post,
                       ISNULL((SELECT COUNT(*) FROM SAL_Employee_Mst E
                               WHERE E.fk_desgid = M.fk_desigid AND E.fk_fundid = M.fk_fundtypeid
                                 AND ISNULL(E.fk_anc, 0) = ISNULL(M.fk_anc, 0)
                                 AND ISNULL(E.employeeleftstatus, 'N') = 'N'), 0) AS filled_post
                FROM SAL_DesignationFundType_Map M
                LEFT JOIN fundtype_master F ON M.fk_fundtypeid = F.pk_fundid
                LEFT JOIN Acct_HeadCode AH ON M.fk_anc = AH.pk_anc
                LEFT JOIN SAL_Designation_Mst DS ON M.fk_desigid = DS.pk_desgid
                LEFT JOIN SAL_Class_Mst CL ON DS.fk_classId = CL.pk_classid
                WHERE {w_sql}
                GROUP BY F.fundtype, AH.Headcode, AH.HeadDescription, DS.designation, M.fk_desigid, M.fk_fundtypeid, M.fk_anc
                ORDER BY F.fundtype, AH.Headcode, DS.designation
            """, params)
            cols = ['S. No.', 'Fund Type', 'Scheme', 'Designation', 'Total Post', 'Filled', 'Vacant']
            grows = [[i+1, r['fund_type'], r['scheme_name'], r['designation'], int(r['total_post'] or 0), int(r['filled_post'] or 0), max(0, int(r['total_post'] or 0) - int(r['filled_post'] or 0))] for i, r in enumerate(rows)]
            tp = sum(g[4] for g in grows); tf = sum(g[5] for g in grows); tv = sum(g[6] for g in grows)
            return cols, grows, ['', '', 'GRAND TOTAL', f'{len(grows)} Rows', tp, tf, tv]

        if vm == 'CONSOLIDATE WISE':
            rows = DB.fetch_all(f"""
                SELECT TOP 500
                       ISNULL(DS.designation, '') AS designation,
                       ISNULL(CL.classname, '') AS class_name,
                       SUM(ISNULL(M.posts, 0)) AS total_post,
                       ISNULL((SELECT COUNT(*) FROM SAL_Employee_Mst E
                               WHERE E.fk_desgid = M.fk_desigid AND ISNULL(E.employeeleftstatus, 'N') = 'N'), 0) AS filled_post
                FROM SAL_DesignationFundType_Map M
                LEFT JOIN SAL_Designation_Mst DS ON M.fk_desigid = DS.pk_desgid
                LEFT JOIN SAL_Class_Mst CL ON DS.fk_classId = CL.pk_classid
                WHERE {w_sql}
                GROUP BY DS.designation, CL.classname, M.fk_desigid
                ORDER BY DS.designation
            """, params)
            cols = ['S. No.', 'Designation', 'Class', 'Total Post', 'Filled', 'Vacant']
            grows = [[i+1, r['designation'], r['class_name'], int(r['total_post'] or 0), int(r['filled_post'] or 0), max(0, int(r['total_post'] or 0) - int(r['filled_post'] or 0))] for i, r in enumerate(rows)]
            tp = sum(g[3] for g in grows); tf = sum(g[4] for g in grows); tv = sum(g[5] for g in grows)
            return cols, grows, ['', 'GRAND TOTAL', f'{len(grows)} Designations', tp, tf, tv]

        # Default live grid / PREVIEW: 11 exact live columns (ordered by DDO Code, Department, numeric pk_mapid; matched on grade+scheme)
        rows = DB.fetch_all(f"""
            SELECT ISNULL(DDO.Description, '') AS ddo,
                   ISNULL(DP.description, '') AS department,
                   ISNULL(SEC.description, '') AS section,
                   ISNULL(DS.designation, '') AS designation,
                   ISNULL(F.fundtype, '') AS fund_type,
                   ISNULL(AH.Headcode, '') + CASE WHEN ISNULL(AH.HeadDescription, '') <> '' THEN '/' + AH.HeadDescription ELSE '' END AS scheme,
                   ISNULL(DIS.discipline, '') AS discipline,
                   SUM(ISNULL(M.posts, 0)) AS total_post,
                   ISNULL((SELECT COUNT(*) FROM SAL_Employee_Mst E
                           WHERE E.fk_desgid = M.fk_desigid AND E.fk_ddoid = M.fk_ddoid
                             AND ISNULL(E.fk_deptid, '') = ISNULL(M.fk_deptid, '')
                             AND ISNULL(E.fk_gradeid, '') = ISNULL(M.fk_gradeid, '')
                             AND ISNULL(E.fk_anc, 0) = ISNULL(M.fk_anc, 0)
                             AND ISNULL(E.employeeleftstatus, 'N') = 'N'), 0) AS filled_post,
                   ISNULL((SELECT COUNT(*) FROM SAL_Employee_Mst E
                           INNER JOIN SAL_Nature_Mst N ON E.fk_natureid = N.pk_natureid
                           WHERE E.fk_desgid = M.fk_desigid AND E.fk_ddoid = M.fk_ddoid
                             AND ISNULL(E.fk_deptid, '') = ISNULL(M.fk_deptid, '')
                             AND ISNULL(E.fk_anc, 0) = ISNULL(M.fk_anc, 0)
                             AND ISNULL(E.employeeleftstatus, 'N') = 'N'
                             AND (N.nature LIKE '%Temp%' OR N.nature LIKE '%Contract%' OR N.nature LIKE '%Adhoc%')), 0) AS temp_emp
            FROM SAL_DesignationFundType_Map M
            LEFT JOIN Sal_ControllingOffice_Mst CO ON M.fk_ControllId = CO.pk_Controllid
            LEFT JOIN DDO_Mst DDO ON M.fk_ddoid = DDO.pk_ddoid
            LEFT JOIN Department_Mst DP ON M.fk_deptid = DP.pk_deptid
            LEFT JOIN SAL_Section_Mst SEC ON M.fk_sectionid = SEC.pk_sectionid
            LEFT JOIN SAL_Designation_Mst DS ON M.fk_desigid = DS.pk_desgid
            LEFT JOIN SAL_Class_Mst CL ON DS.fk_classId = CL.pk_classid
            LEFT JOIN fundtype_master F ON M.fk_fundtypeid = F.pk_fundid
            LEFT JOIN Acct_HeadCode AH ON M.fk_anc = AH.pk_anc
            LEFT JOIN SAL_Discipline_Mst DIS ON M.fk_disid = DIS.pk_disid
            WHERE {w_sql}
            GROUP BY TRY_CAST(DDO.Code AS INT), DDO.Description, DP.description, SEC.description, DS.designation, F.fundtype, AH.Headcode, AH.HeadDescription, DIS.discipline, M.fk_desigid, M.fk_ddoid, M.fk_deptid, M.fk_gradeid, M.fk_anc
            ORDER BY CASE WHEN TRY_CAST(DDO.Code AS INT) IS NULL THEN 1 ELSE 0 END,
                     TRY_CAST(DDO.Code AS INT) ASC,
                     DDO.Description ASC,
                     DP.description ASC,
                     MIN(TRY_CAST(SUBSTRING(M.pk_mapid, CHARINDEX('-', M.pk_mapid) + 1, 20) AS INT)) ASC
        """, params)
        cols = ['S. No.', 'DDO', 'Department', 'Section', 'Designation', 'Fund Type', 'Scheme', 'Discipline', 'Total Post', 'Vacant', 'Temp Emp']
        grows = []
        for i, r in enumerate(rows):
            tp = int(r['total_post'] or 0)
            fp = int(r['filled_post'] or 0)
            vac = max(0, tp - fp)
            grows.append([i+1, r['ddo'], r['department'], r['section'], r['designation'], r['fund_type'], r['scheme'], r['discipline'], tp, vac, int(r['temp_emp'] or 0)])
        tot_p = sum(g[8] for g in grows); tot_v = sum(g[9] for g in grows); tot_t = sum(g[10] for g in grows)
        return cols, grows, ['', '', 'GRAND TOTAL', '', f'{len(grows)} Rows', '', '', '', tot_p, tot_v, tot_t]

    # ==========================================================================
    # PAYROLL REPORT #12 & #13: LIST OF EMPLOYEE & RETIRED EMPLOYEE REPORT
    # ==========================================================================
    _EMP_LIST_SORT = {
        'empname': 'E.empname, E.empcode',
        'manualempcode': "ISNULL(NULLIF(LTRIM(RTRIM(E.manualempcode)), ''), E.empcode), E.empname",
        'fk_locid': "ISNULL(L.locname, ''), E.empname",
        'fk_deptid': "ISNULL(DP.description, ''), E.empname",
        'fk_desgid': "ISNULL(DS.designation, ''), E.empname",
        'fk_natureid': "ISNULL(N.nature, ''), E.empname",
        'fk_cityid': "ISNULL(CT.cityname, ''), E.empname",
    }

    @staticmethod
    def get_employee_list_live(filters, retired_only=False):
        sql = """
            SELECT TOP 600
                   E.pk_empid AS id,
                   ISNULL(E.empcode, '') AS empcode,
                   ISNULL(E.manualempcode, '') AS manualempcode,
                   ISNULL(E.empname, '') AS empname,
                   ISNULL(E.fathername, '') AS fathername,
                   ISNULL(DS.designation, '') AS designation,
                   ISNULL(DP.description, '') AS department,
                   ISNULL(DDO.Description, '') AS ddo,
                   ISNULL(L.locname, '') AS location,
                   ISNULL(CT.cityname, '') AS city,
                   ISNULL(N.nature, '') AS nature,
                   ISNULL(G.gradename, '') AS grade,
                   ISNULL(F.fundtype, '') AS fund_type,
                   ISNULL(PF.PFType, '') AS pf_type,
                   ISNULL(PF.gpfno, ISNULL(E.pfileno, '')) AS gpf_no,
                   CAST(ISNULL(E.curbasic, 0) AS FLOAT) AS basic,
                   ISNULL(BK.bankname, '') AS bankname,
                   ISNULL(E.bankaccountno, '') AS bankaccountno,
                   CASE WHEN EO.dateofbirth IS NOT NULL THEN CONVERT(VARCHAR(10), EO.dateofbirth, 103) ELSE '' END AS dob,
                   CASE WHEN EO.dateofjoining IS NOT NULL THEN CONVERT(VARCHAR(10), EO.dateofjoining, 103) ELSE '' END AS doj,
                   CASE WHEN COALESCE(E.leftdate, EO.dateofretirement) IS NOT NULL THEN CONVERT(VARCHAR(10), COALESCE(E.leftdate, EO.dateofretirement), 103) ELSE '' END AS dor,
                   ISNULL(E.leftreason, '') AS leftreason
            FROM SAL_Employee_Mst E
            LEFT JOIN SAL_EmployeeOther_Details EO ON E.pk_empid = EO.fk_empid
            LEFT JOIN SAL_Designation_Mst DS ON E.fk_desgid = DS.pk_desgid
            LEFT JOIN Department_Mst DP ON E.fk_deptid = DP.pk_deptid
            LEFT JOIN DDO_Mst DDO ON E.fk_ddoid = DDO.pk_ddoid
            LEFT JOIN Location_Mst L ON E.fk_locid = L.pk_locid
            LEFT JOIN SAL_City_Mst CT ON E.fk_cityid = CT.pk_cityid
            LEFT JOIN SAL_Nature_Mst N ON E.fk_natureid = N.pk_natureid
            LEFT JOIN SAL_Grade_Mst G ON E.fk_gradeid = G.pk_gradeid
            LEFT JOIN fundtype_master F ON E.fk_fundid = F.pk_fundid
            LEFT JOIN SAL_Bank_Mst BK ON E.fk_bankid = BK.pk_bankid
            OUTER APPLY (SELECT TOP 1 gpfno, PFType FROM gpf_employee_details GP WHERE GP.fk_empid = E.pk_empid ORDER BY GP.PK_Id DESC) PF
            WHERE 1=1
        """
        params = []
        if retired_only:
            sql += " AND (ISNULL(E.employeeleftstatus, 'N') = 'Y' OR EO.dateofretirement IS NOT NULL)"
            fd = safe_date_iso(filters.get('from_date'))
            td = safe_date_iso(filters.get('to_date'))
            if fd:
                sql += " AND COALESCE(E.leftdate, EO.dateofretirement) >= ?"
                params.append(fd)
            if td:
                sql += " AND COALESCE(E.leftdate, EO.dateofretirement) <= ?"
                params.append(td)
        else:
            sql += " AND ISNULL(E.employeeleftstatus, 'N') = 'N'"

        if safe_str(filters.get('emp_code'), 30):
            sql += " AND E.empcode LIKE ?"
            params.append(f"%{safe_str(filters['emp_code'], 30)}%")
        if safe_str(filters.get('manual_emp_code'), 40):
            sql += " AND ISNULL(E.manualempcode, '') LIKE ?"
            params.append(f"%{safe_str(filters['manual_emp_code'], 40)}%")
        if safe_str(filters.get('emp_name'), 120):
            sql += " AND E.empname LIKE ?"
            params.append(f"%{safe_str(filters['emp_name'], 120)}%")
        if safe_str(filters.get('ddo_id'), 25):
            sql += " AND E.fk_ddoid = ?"
            params.append(safe_str(filters['ddo_id'], 25))
        if safe_str(filters.get('loc_id'), 25):
            sql += " AND E.fk_locid = ?"
            params.append(safe_str(filters['loc_id'], 25))
        if safe_str(filters.get('dept_id'), 25):
            sql += " AND E.fk_deptid = ?"
            params.append(safe_str(filters['dept_id'], 25))
        if safe_str(filters.get('desig_id'), 25):
            sql += " AND E.fk_desgid = ?"
            params.append(safe_str(filters['desig_id'], 25))
        if safe_str(filters.get('grade_id'), 25):
            sql += " AND E.fk_gradeid = ?"
            params.append(safe_str(filters['grade_id'], 25))
        if safe_str(filters.get('city_id'), 25):
            sql += " AND E.fk_cityid = ?"
            params.append(safe_str(filters['city_id'], 25))
        if safe_str(filters.get('nature_id'), 25):
            sql += " AND E.fk_natureid = ?"
            params.append(safe_str(filters['nature_id'], 25))
        if safe_str(filters.get('fund_id'), 25):
            sql += " AND E.fk_fundid = ?"
            params.append(safe_str(filters['fund_id'], 25))
        if safe_int(filters.get('scheme_id'), 0) > 0:
            sql += " AND E.fk_anc = ?"
            params.append(safe_int(filters['scheme_id'], 0))
        pft = safe_str(filters.get('pf_type'), 5).upper()
        if pft in ('G', 'P', 'C'):
            sql += " AND UPPER(ISNULL(PF.PFType, '')) = ?"
            params.append(pft)

        for key, col_expr in (
            ('from_dob', 'EO.dateofbirth >='), ('to_dob', 'EO.dateofbirth <='),
            ('from_doj', 'EO.dateofjoining >='), ('to_doj', 'EO.dateofjoining <='),
            ('from_dor', 'EO.dateofretirement >='), ('to_dor', 'EO.dateofretirement <='),
        ):
            iso = safe_date_iso(filters.get(key))
            if iso:
                sql += f" AND {col_expr} ?"
                params.append(iso)

        if retired_only:
            sql += " ORDER BY COALESCE(E.leftdate, EO.dateofretirement) DESC, E.empname"
        else:
            sort_expr = HrmsPayrollModel._EMP_LIST_SORT.get(safe_str(filters.get('sort_by'), 30), 'E.empname, E.empcode')
            sql += f" ORDER BY {sort_expr}"
        return DB.fetch_all(sql, params)

    # ==========================================================================
    # PAYROLL REPORT #14: SUSPENDED / STOP SALARY EMPLOYEE DETAILS
    # ==========================================================================
    @staticmethod
    def get_suspended_stopped_live(filters):
        rtype = safe_str(filters.get('report_type'), 20).upper()
        params = []
        if rtype in ('S', 'SUSPENDED'):
            # Exact live source (SAL_SuspendEmpDetails.aspx): SAL_EmpPromotion_Details WHERE ptstatus = 'S' (10 rows, HAU04586 first)
            sql = """
                SELECT TOP 400
                       ISNULL(NULLIF(LTRIM(RTRIM(E.manualempcode)), ''), E.empcode) AS empcode,
                       ISNULL(E.empname, '') AS empname,
                       ISNULL(DS.designation, '') AS designation,
                       ISNULL(DP.description, '') AS department,
                       ISNULL(DDO.Description, '') AS ddo,
                       1 AS suspended,
                       ISNULL(E.stopsalary, 0) AS stopsalary,
                       CASE WHEN P.dated IS NOT NULL THEN CONVERT(VARCHAR(11), P.dated, 106) ELSE '' END AS eff_date,
                       ISNULL(P.title, '') AS remarks
                FROM SAL_EmpPromotion_Details P
                INNER JOIN SAL_Employee_Mst E ON P.fk_empid = E.pk_empid
                LEFT JOIN SAL_Designation_Mst DS ON E.fk_desgid = DS.pk_desgid
                LEFT JOIN Department_Mst DP ON E.fk_deptid = DP.pk_deptid
                LEFT JOIN DDO_Mst DDO ON E.fk_ddoid = DDO.pk_ddoid
                WHERE LTRIM(RTRIM(ISNULL(P.ptstatus, ''))) = 'S'
            """
            if safe_str(filters.get('emp_code'), 30):
                ec = f"%{safe_str(filters['emp_code'], 30)}%"
                sql += " AND (E.empcode LIKE ? OR ISNULL(E.manualempcode,'') LIKE ?)"
                params.extend([ec, ec])
            if safe_str(filters.get('emp_name'), 120):
                sql += " AND E.empname LIKE ?"
                params.append(f"%{safe_str(filters['emp_name'], 120)}%")
            if safe_str(filters.get('controlling_id'), 25):
                sql += " AND E.fk_controllingid = ?"
                params.append(safe_str(filters['controlling_id'], 25))
            if safe_str(filters.get('ddo_id'), 25):
                sql += " AND E.fk_ddoid = ?"
                params.append(safe_str(filters['ddo_id'], 25))
            if safe_str(filters.get('desig_id'), 25):
                sql += " AND E.fk_desgid = ?"
                params.append(safe_str(filters['desig_id'], 25))
            if safe_str(filters.get('dept_id'), 25):
                sql += " AND E.fk_deptid = ?"
                params.append(safe_str(filters['dept_id'], 25))
            sql += " ORDER BY TRY_CAST(SUBSTRING(P.pk_pid, CHARINDEX('-', P.pk_pid) + 1, 20) AS INT) DESC, P.dated DESC"
            return DB.fetch_all(sql, params)

        # Stop Salary (live: SAL_Employee_Mst WHERE stopsalary = 1, ordered by fk_ddoid ASC matching TMP00222, HAU00240, HAU00242...)
        sql = """
            SELECT TOP 400
                   ISNULL(NULLIF(LTRIM(RTRIM(E.manualempcode)), ''), E.empcode) AS empcode,
                   ISNULL(E.empname, '') AS empname,
                   ISNULL(DS.designation, '') AS designation,
                   ISNULL(DP.description, '') AS department,
                   ISNULL(DDO.Description, '') AS ddo,
                   ISNULL(E.suspended, 0) AS suspended,
                   ISNULL(E.stopsalary, 0) AS stopsalary,
                   CASE WHEN E.StopSalEffecDate IS NOT NULL THEN CONVERT(VARCHAR(11), E.StopSalEffecDate, 106) ELSE '' END AS eff_date,
                   ISNULL(E.remarks, '') AS remarks
            FROM SAL_Employee_Mst E
            LEFT JOIN SAL_Designation_Mst DS ON E.fk_desgid = DS.pk_desgid
            LEFT JOIN Department_Mst DP ON E.fk_deptid = DP.pk_deptid
            LEFT JOIN DDO_Mst DDO ON E.fk_ddoid = DDO.pk_ddoid
            WHERE ISNULL(E.stopsalary, 0) = 1
        """
        if safe_str(filters.get('emp_code'), 30):
            ec = f"%{safe_str(filters['emp_code'], 30)}%"
            sql += " AND (E.empcode LIKE ? OR ISNULL(E.manualempcode,'') LIKE ?)"
            params.extend([ec, ec])
        if safe_str(filters.get('emp_name'), 120):
            sql += " AND E.empname LIKE ?"
            params.append(f"%{safe_str(filters['emp_name'], 120)}%")
        if safe_str(filters.get('controlling_id'), 25):
            sql += " AND E.fk_controllingid = ?"
            params.append(safe_str(filters['controlling_id'], 25))
        if safe_str(filters.get('ddo_id'), 25):
            sql += " AND E.fk_ddoid = ?"
            params.append(safe_str(filters['ddo_id'], 25))
        if safe_str(filters.get('desig_id'), 25):
            sql += " AND E.fk_desgid = ?"
            params.append(safe_str(filters['desig_id'], 25))
        if safe_str(filters.get('dept_id'), 25):
            sql += " AND E.fk_deptid = ?"
            params.append(safe_str(filters['dept_id'], 25))
        sql += " ORDER BY ISNULL(E.fk_ddoid, 'ZZZ') ASC, E.pk_empid DESC"
        return DB.fetch_all(sql, params)


    # ==========================================================================
    # PAYROLL REPORT #15: EMPLOYEE MASTER RECORDS IN EXCEL (ALL 43 LIVE FIELDS)
    # ==========================================================================
    EMP_EXCEL_43_FIELDS = [
        ('empcode', 'EmpCode'),
        ('manualempcode', 'Manual EmpCode'),
        ('salutation', 'Salutation'),
        ('empname', 'Employee Name'),
        ('fathername', 'Father Name'),
        ('panno', 'Pan Number'),
        ('aadhaar_no', 'Aadhaar No.'),
        ('email', 'Email Id'),
        ('marital_status', 'Marital Status'),
        ('gender', 'Gender'),
        ('dob', 'Date Of Birth'),
        ('actual_ddo', 'Actual DDO'),
        ('actual_dept', 'Actual Department'),
        ('actual_desig', 'Actual Designation'),
        ('actual_grade', 'Actual Grade'),
        ('actual_location', 'Actual Location'),
        ('bank_ac_no', 'Bank A/C No.'),
        ('bank_name', 'Bank Name'),
        ('basic', 'Basic'),
        ('class_name', 'Class'),
        ('corres_contact', 'Corres ContactNo'),
        ('da_amt', 'DA'),
        ('doa', 'Date Of Appointment'),
        ('doc', 'Date Of Confirmation'),
        ('doj', 'Date of Joining'),
        ('dor', 'Date Of Retirement'),
        ('desig_cat', 'Designation Category'),
        ('first_fund', 'First Fund Type'),
        ('first_scheme', 'First Scheme Code'),
        ('gpf_no', 'GPF No.'),
        ('left_status', 'Left Status'),
        ('nature', 'Nature'),
        ('pay_mode', 'PayMode'),
        ('perm_addr', 'Permanent Address'),
        ('perm_mobile', 'Permanent MobileNo'),
        ('pf_type', 'PFType'),
        ('posted_dept', 'Posted Department'),
        ('posted_desig', 'Posted Designation'),
        ('posted_spec', 'Posted Specialization'),
        ('qtr_eff_from', 'Quarter Effective From'),
        ('qtr_no', 'Quarter No'),
        ('salary_type', 'Salary Type'),
        ('specialization', 'Specialization'),
    ]

    @staticmethod
    def get_employee_excel_43_rows(filters, limit=1500):
        lim = max(1, min(5000, safe_int(limit, 1500)))
        sql = f"""
            SELECT TOP {lim}
                   ISNULL(E.empcode, '') AS empcode,
                   ISNULL(E.manualempcode, '') AS manualempcode,
                   ISNULL(SAL.Salutation_Name, '') AS salutation,
                   ISNULL(E.empname, '') AS empname,
                   ISNULL(E.fathername, '') AS fathername,
                   ISNULL(E.panno, '') AS panno,
                   ISNULL(E.AadhaarNo, '') AS aadhaar_no,
                   ISNULL(E.email, '') AS email,
                   CASE WHEN UPPER(ISNULL(E.martialstatus,'')) IN ('M','65','MARRIED') THEN 'Married'
                        WHEN UPPER(ISNULL(E.martialstatus,'')) IN ('U','S','66','SINGLE','UNMARRIED') THEN 'Unmarried'
                        ELSE ISNULL(E.martialstatus,'') END AS marital_status,
                   CASE WHEN UPPER(ISNULL(EO.gender,'')) = 'M' THEN 'Male'
                        WHEN UPPER(ISNULL(EO.gender,'')) = 'F' THEN 'Female'
                        ELSE ISNULL(EO.gender,'') END AS gender,
                   CASE WHEN EO.dateofbirth IS NOT NULL THEN CONVERT(VARCHAR(10), EO.dateofbirth, 103) ELSE '' END AS dob,
                   ISNULL(DDO.Description, '') AS actual_ddo,
                   ISNULL(DP.description, '') AS actual_dept,
                   ISNULL(DS.designation, '') AS actual_desig,
                   ISNULL(NULLIF(G.gradename,''), ISNULL(G.gradedetails,'')) AS actual_grade,
                   ISNULL(L.locname, '') AS actual_location,
                   ISNULL(E.bankaccountno, '') AS bank_ac_no,
                   ISNULL(BK.bankname, '') AS bank_name,
                   CAST(ISNULL(E.curbasic, 0) AS FLOAT) AS basic,
                   ISNULL(CL.classname, '') AS class_name,
                   ISNULL(EO.corresContactNo, '') AS corres_contact,
                   CAST(ISNULL(DA_H.da_val, 0) AS FLOAT) AS da_amt,
                   CASE WHEN EO.dateofappointment IS NOT NULL THEN CONVERT(VARCHAR(10), EO.dateofappointment, 103) ELSE '' END AS doa,
                   CASE WHEN EO.dateOfConfirmation IS NOT NULL THEN CONVERT(VARCHAR(10), EO.dateOfConfirmation, 103) ELSE '' END AS doc,
                   CASE WHEN EO.dateofjoining IS NOT NULL THEN CONVERT(VARCHAR(10), EO.dateofjoining, 103) ELSE '' END AS doj,
                   CASE WHEN EO.dateofretirement IS NOT NULL THEN CONVERT(VARCHAR(10), EO.dateofretirement, 103) ELSE '' END AS dor,
                   ISNULL(DCAT.description, '') AS desig_cat,
                   ISNULL(F.fundtype, '') AS first_fund,
                   ISNULL(AH.Headcode, '') AS first_scheme,
                   ISNULL(PF.gpfno, ISNULL(E.pfileno, '')) AS gpf_no,
                   CASE WHEN ISNULL(E.employeeleftstatus, 'N') = 'Y' THEN 'Yes' ELSE 'No' END AS left_status,
                   ISNULL(N.nature, '') AS nature,
                   CASE UPPER(ISNULL(E.paymode,'')) WHEN 'B' THEN 'Bank' WHEN 'C' THEN 'Cash' WHEN 'Q' THEN 'Cheque' ELSE ISNULL(E.paymode,'') END AS pay_mode,
                   ISNULL(NULLIF(EO.permanentAddress,''), ISNULL(E.permanentAddress,'')) AS perm_addr,
                   ISNULL(NULLIF(EO.permanentContactNo,''), ISNULL(E.permanentcontactno,'')) AS perm_mobile,
                   ISNULL(PF.PFType, '') AS pf_type,
                   ISNULL(PDP.description, ISNULL(DP.description, '')) AS posted_dept,
                   ISNULL(PDS.designation, ISNULL(DS.designation, '')) AS posted_desig,
                   ISNULL(PSPC.Description, '') AS posted_spec,
                   CASE WHEN EO.QuarterEffecDate IS NOT NULL THEN CONVERT(VARCHAR(10), EO.QuarterEffecDate, 103) ELSE '' END AS qtr_eff_from,
                   ISNULL(Q.quarterno, '') AS qtr_no,
                   ISNULL(ST.saltype, '') AS salary_type,
                   ISNULL(SPC.Description, ISNULL(DIS.discipline, '')) AS specialization
            FROM SAL_Employee_Mst E
            LEFT JOIN SAL_Salutation_Mst SAL ON E.fK_Salutation_ID = SAL.PK_Salutation_ID
            LEFT JOIN SAL_EmployeeOther_Details EO ON E.pk_empid = EO.fk_empid
            LEFT JOIN DDO_Mst DDO ON E.fk_ddoid = DDO.pk_ddoid
            LEFT JOIN Department_Mst DP ON E.fk_deptid = DP.pk_deptid
            LEFT JOIN Department_Mst PDP ON E.fk_Pdeptid = PDP.pk_deptid
            LEFT JOIN SAL_Designation_Mst DS ON E.fk_desgid = DS.pk_desgid
            LEFT JOIN SAL_Designation_Mst PDS ON E.fk_pdesgid = PDS.pk_desgid
            LEFT JOIN SAL_DesignationCat_Mst DCAT ON DS.fk_desgcat = DCAT.pk_desgcat
            LEFT JOIN SAL_Class_Mst CL ON DS.fk_classId = CL.pk_classid
            LEFT JOIN SAL_Grade_Mst G ON E.fk_gradeid = G.pk_gradeid
            LEFT JOIN Location_Mst L ON E.fk_locid = L.pk_locid
            LEFT JOIN SAL_Bank_Mst BK ON E.fk_bankid = BK.pk_bankid
            LEFT JOIN fundtype_master F ON E.fk_fundid = F.pk_fundid
            LEFT JOIN Acct_HeadCode AH ON E.fk_anc = AH.pk_anc
            LEFT JOIN SAL_Nature_Mst N ON E.fk_natureid = N.pk_natureid
            LEFT JOIN SAL_Quarter_Mst Q ON EO.fk_quarterid = Q.pk_quarterid
            LEFT JOIN SAL_SalaryType_Mst ST ON E.fk_saltypeid = ST.pk_saltypeid
            LEFT JOIN PA_Education_Specialization_Mst SPC ON E.fK_DesignspecId = SPC.Pk_ESP_Id
            LEFT JOIN PA_Education_Specialization_Mst PSPC ON E.fK_PDesignspecId = PSPC.Pk_ESP_Id
            LEFT JOIN SAL_Discipline_Mst DIS ON E.fk_disid = DIS.pk_disid
            OUTER APPLY (SELECT TOP 1 gpfno, PFType FROM gpf_employee_details GP WHERE GP.fk_empid = E.pk_empid ORDER BY GP.PK_Id DESC) PF
            OUTER APPLY (
                SELECT TOP 1 SD.paid_amount AS da_val
                FROM SAL_Salary_Master S
                INNER JOIN SAL_SalaryHead_Details SD ON S.pk_salid = SD.fk_salid
                INNER JOIN SAL_Head_Mst H ON SD.fk_headid = H.pk_headid
                WHERE S.fk_empid = E.pk_empid AND (UPPER(ISNULL(H.shortdesc,'')) = 'DA' OR H.description LIKE 'Dearness%')
                ORDER BY S.fk_yearId DESC, S.fk_monthId DESC
            ) DA_H
            WHERE 1=1
        """
        params = []
        ls = safe_str(filters.get('left_status'), 5).upper()
        if ls in ('N', 'Y'):
            sql += " AND ISNULL(E.employeeleftstatus, 'N') = ?"
            params.append(ls)
        if safe_str(filters.get('emp_code'), 30):
            sql += " AND E.empcode LIKE ?"
            params.append(f"%{safe_str(filters['emp_code'], 30)}%")
        if safe_str(filters.get('manual_emp_code'), 40):
            sql += " AND ISNULL(E.manualempcode, '') LIKE ?"
            params.append(f"%{safe_str(filters['manual_emp_code'], 40)}%")
        if safe_str(filters.get('emp_name'), 120):
            sql += " AND E.empname LIKE ?"
            params.append(f"%{safe_str(filters['emp_name'], 120)}%")
        if safe_str(filters.get('controlling_id'), 25):
            sql += " AND E.fk_controllingid = ?"
            params.append(safe_str(filters['controlling_id'], 25))
        if safe_str(filters.get('nature_id'), 25):
            sql += " AND E.fk_natureid = ?"
            params.append(safe_str(filters['nature_id'], 25))
        if safe_str(filters.get('ddo_id'), 25):
            sql += " AND E.fk_ddoid = ?"
            params.append(safe_str(filters['ddo_id'], 25))
        if safe_str(filters.get('desig_id'), 25):
            sql += " AND E.fk_desgid = ?"
            params.append(safe_str(filters['desig_id'], 25))
        if safe_str(filters.get('dept_id'), 25):
            sql += " AND E.fk_deptid = ?"
            params.append(safe_str(filters['dept_id'], 25))
        if safe_str(filters.get('fund_id'), 25):
            sql += " AND E.fk_fundid = ?"
            params.append(safe_str(filters['fund_id'], 25))
        if safe_str(filters.get('section_id'), 25):
            sql += " AND E.fk_sectionid = ?"
            params.append(safe_str(filters['section_id'], 25))
        if safe_int(filters.get('scheme_group_id'), 0) > 0:
            sg = safe_int(filters['scheme_group_id'], 0)
            sql += " AND (TRY_CAST(E.fk_SubGroupId AS INT) = ? OR AH.fk_SchemeGroupId = ?)"
            params.extend([sg, sg])
        if safe_int(filters.get('scheme_id'), 0) > 0:
            sql += " AND E.fk_anc = ?"
            params.append(safe_int(filters['scheme_id'], 0))
        sql += " ORDER BY E.empname"
        return DB.fetch_all(sql, params)

    # ==========================================================================
    # PAYROLL REPORT #16: LIST OF MASTERS (SAL_ListofMaster.aspx?Mwpid=876)
    # ==========================================================================
    LIVE_MASTER_TYPES = [
        ('1', 'List of Formula'),
        ('2', 'List of Bank'),
        ('3', 'List of Category'),
        ('4', 'List of City'),
        ('5', 'List of City Category'),
        ('6', 'List of Grade'),
        ('7', 'List of Department'),
        ('8', 'List of Designation'),
        ('9', 'List of Head'),
        ('10', 'List of DDO'),
        ('11', 'List of Location'),
        ('12', 'List of Fund Type'),
        ('13', 'List of Nature'),
        ('14', 'List of Religion'),
    ]

    @staticmethod
    def get_master_report_live(report_type):
        code_to_name = dict(HrmsPayrollModel.LIVE_MASTER_TYPES)
        name_to_code = {v: k for k, v in HrmsPayrollModel.LIVE_MASTER_TYPES}
        rt = safe_str(report_type, 50)
        code = rt if rt in code_to_name else name_to_code.get(rt, '9')
        name = code_to_name[code]
        queries = {
            '1': (['S.No.', 'Formula ID', 'Description', 'Formula', 'Order'],
                  "SELECT pk_formulaid, ISNULL(formula_desc,''), ISNULL(formula,''), ISNULL(orderlevel,0) FROM SAL_Formula_Mst ORDER BY orderlevel, formula_desc"),
            '2': (['S.No.', 'Bank ID', 'Bank Name', 'Branch', 'IFSC Code', 'City'],
                  "SELECT pk_bankid, ISNULL(bankname,''), ISNULL(BranchName,''), ISNULL(IFSCCode,''), ISNULL(CityName,'') FROM SAL_Bank_Mst ORDER BY bankname"),
            '3': (['S.No.', 'Category ID', 'Category Name'],
                  "SELECT pk_catid, ISNULL(category,'') FROM SAL_Category_Mst ORDER BY category"),
            '4': (['S.No.', 'City ID', 'City Name', 'Metro'],
                  "SELECT pk_cityid, ISNULL(cityname,''), ISNULL(metro,'') FROM SAL_City_Mst ORDER BY cityname"),
            '5': (['S.No.', 'ID', 'City Category'],
                  "SELECT pk_ccid, ISNULL(citycategory,'') FROM SAL_CityCategory_Mst ORDER BY citycategory"),
            '6': (['S.No.', 'Grade ID', 'Grade Name', 'Grade Details', 'Grade Pay', 'Code'],
                  "SELECT pk_gradeid, ISNULL(gradename,''), ISNULL(gradedetails,''), ISNULL(gradepay,0), ISNULL(gradecode,'') FROM SAL_Grade_Mst ORDER BY gradepay DESC, gradename"),
            '7': (['S.No.', 'Dept ID', 'Department Name'],
                  "SELECT pk_deptid, ISNULL(description,'') FROM Department_Mst ORDER BY description"),
            '8': (['S.No.', 'Desig ID', 'Designation', 'Retire Age'],
                  "SELECT pk_desgid, ISNULL(designation,''), ISNULL(retireage, 0) FROM SAL_Designation_Mst ORDER BY designation"),
            '9': (['S.No.', 'Head ID', 'Description', 'Short Desc', 'Type', 'Order', 'Active'],
                  "SELECT pk_headid, ISNULL(description,''), ISNULL(shortdesc,''), CASE headtype WHEN 'E' THEN 'Earning' ELSE 'Deduction' END, ISNULL(displayorder,0), ISNULL(active,'') FROM SAL_Head_Mst ORDER BY headtype DESC, displayorder, description"),
            '10': (['S.No.', 'DDO ID', 'Code', 'DDO Description', 'TAN No'],
                   "SELECT pk_ddoid, ISNULL(Code,''), ISNULL(Description,''), ISNULL(TANNo,'') FROM DDO_Mst ORDER BY Description"),
            '11': (['S.No.', 'Location ID', 'Location Name'],
                   "SELECT pk_locid, ISNULL(locname,'') FROM Location_Mst ORDER BY locname"),
            '12': (['S.No.', 'Fund ID', 'Fund Type'],
                   "SELECT pk_fundid, ISNULL(fundtype,'') FROM fundtype_master ORDER BY OrderNo, fundtype"),
            '13': (['S.No.', 'Nature ID', 'Nature Name', 'Code'],
                   "SELECT pk_natureid, ISNULL(nature,''), ISNULL(naturecode,'') FROM SAL_Nature_Mst ORDER BY nature"),
            '14': (['S.No.', 'Religion ID', 'Religion'],
                   "SELECT pk_religionid, ISNULL(religiontype,'') FROM Religion_Mst ORDER BY religiontype"),
        }
        headers, sql = queries[code]
        raw = DB.fetch_all(sql)
        rows = [[i + 1] + list(r.values()) for i, r in enumerate(raw)]
        return code, name, headers, rows

    # ==========================================================================
    # PAYROLL REPORT #17: QUARTER LIST (SAL_QuarterList_SelCriteria.aspx?Mwpid=1785)
    # ==========================================================================
    @staticmethod
    def get_quarter_list_live(filters):
        sql = """
            SELECT TOP 600
                   ISNULL(C.cityname, '') AS city_name,
                   ISNULL(QC.category, '') AS cat_name,
                   ISNULL(Q.quarterno, '') AS quarterno,
                   ISNULL(Q.carpetarea, '') AS carpetarea,
                   CASE UPPER(ISNULL(Q.qcondition,''))
                        WHEN 'G' THEN 'Good'
                        WHEN 'S' THEN 'Satisfactory'
                        WHEN 'B' THEN 'Bad'
                        WHEN 'D' THEN 'Bad'
                        ELSE ISNULL(Q.qcondition, '') END AS cond_label,
                   ISNULL(Q.isallotted, 0) AS isallotted,
                   CAST(ISNULL(Q.rent, 0) AS FLOAT) AS rent,
                   ISNULL(NULLIF(LTRIM(RTRIM(E.manualempcode)), ''), ISNULL(E.empcode, '')) AS allottee_code,
                   ISNULL(E.empname, '') AS allottee_name,
                   CASE WHEN T.allotdate IS NOT NULL THEN CONVERT(VARCHAR(10), T.allotdate, 103) ELSE '' END AS allot_date
            FROM SAL_Quarter_Mst Q
            LEFT JOIN SAL_City_Mst C ON Q.fk_cityid = C.pk_cityid
            LEFT JOIN SAL_QuarterCategory_Mst QC ON Q.fk_qcatid = QC.pk_qcatid
            OUTER APPLY (
                SELECT TOP 1 fk_empid, allotdate
                FROM SAL_EmployeeQuarter_Details EQ
                WHERE EQ.fk_quarterid = Q.pk_quarterid AND ISNULL(EQ.isallotted, 0) = 1
                ORDER BY EQ.allotdate DESC
            ) T
            LEFT JOIN SAL_Employee_Mst E ON T.fk_empid = E.pk_empid
            WHERE 1=1
        """
        params = []
        if safe_str(filters.get('city_id'), 25):
            sql += " AND Q.fk_cityid = ?"
            params.append(safe_str(filters['city_id'], 25))
        if safe_str(filters.get('qcat_id'), 25):
            sql += " AND Q.fk_qcatid = ?"
            params.append(safe_str(filters['qcat_id'], 25))
        cond = safe_str(filters.get('condition'), 20).upper()
        if cond in ('G', 'GOOD'):
            sql += " AND UPPER(ISNULL(Q.qcondition,'')) = 'G'"
        elif cond in ('S', 'SATISFACTORY'):
            sql += " AND UPPER(ISNULL(Q.qcondition,'')) = 'S'"
        elif cond in ('B', 'BAD'):
            sql += " AND UPPER(ISNULL(Q.qcondition,'')) IN ('B', 'D')"
        rt = safe_str(filters.get('report_type'), 30).upper()
        if rt in ('V', 'VACANT QUARTER LIST'):
            sql += " AND ISNULL(Q.isallotted, 0) = 0"
        elif rt in ('L', 'ALLOTED QUARTER LIST'):
            sql += " AND ISNULL(Q.isallotted, 0) = 1"
        sql += " ORDER BY C.cityname, QC.category, Q.quarterno"
        return DB.fetch_all(sql, params)

    # ==========================================================================
    # PAYROLL REPORT #18: MARRIAGE LOAN INTEREST RPT (SAL_Marriage_Loan_Detail_Report.aspx)
    # ==========================================================================
    @staticmethod
    def get_marriage_loan_interest_live(filters):
        where = ["1=1"]
        params = []
        if safe_str(filters.get('emp_code'), 30):
            where.append("E.empcode LIKE ?")
            params.append(f"%{safe_str(filters['emp_code'], 30)}%")
        if safe_str(filters.get('manual_emp_code'), 40):
            where.append("ISNULL(E.manualempcode, '') LIKE ?")
            params.append(f"%{safe_str(filters['manual_emp_code'], 40)}%")
        if safe_str(filters.get('emp_name'), 120):
            where.append("E.empname LIKE ?")
            params.append(f"%{safe_str(filters['emp_name'], 120)}%")
        if safe_str(filters.get('ddo_id'), 25):
            where.append("E.fk_ddoid = ?")
            params.append(safe_str(filters['ddo_id'], 25))
        if safe_str(filters.get('loc_id'), 25):
            where.append("E.fk_locid = ?")
            params.append(safe_str(filters['loc_id'], 25))
        if safe_str(filters.get('dept_id'), 25):
            where.append("E.fk_deptid = ?")
            params.append(safe_str(filters['dept_id'], 25))
        if safe_str(filters.get('desig_id'), 25):
            where.append("E.fk_desgid = ?")
            params.append(safe_str(filters['desig_id'], 25))
        w_sql = ' AND '.join(where)

        rt = safe_str(filters.get('report_type'), 30)
        if rt in ('2', 'Consolidated Loan Interest Transaction Details'):
            return DB.fetch_all(f"""
                SELECT TOP 400
                       ISNULL(NULLIF(LTRIM(RTRIM(E.manualempcode)), ''), E.empcode) AS empcode,
                       ISNULL(E.empname, '') AS empname,
                       ISNULL(DS.designation, '') AS designation,
                       ISNULL(DP.description, '') AS department,
                       ISNULL(DDO.Description, '') AS ddo,
                       CAST(COUNT(*) AS VARCHAR(10)) + ' FY(s)' AS fin_year,
                       CAST(MAX(ISNULL(M.opningbal, 0)) AS FLOAT) AS opningbal,
                       CAST(MIN(ISNULL(M.closingbal, 0)) AS FLOAT) AS closingbal,
                       CAST(SUM(ISNULL(M.loaninterest, 0)) AS FLOAT) AS loaninterest
                FROM SAL_MarriageLoan_Opening_bal M
                INNER JOIN SAL_Employee_Mst E ON M.fk_empid = E.pk_empid
                LEFT JOIN Department_Mst DP ON E.fk_deptid = DP.pk_deptid
                LEFT JOIN SAL_Designation_Mst DS ON E.fk_desgid = DS.pk_desgid
                LEFT JOIN DDO_Mst DDO ON E.fk_ddoid = DDO.pk_ddoid
                WHERE {w_sql}
                GROUP BY ISNULL(NULLIF(LTRIM(RTRIM(E.manualempcode)), ''), E.empcode), E.empname, DS.designation, DP.description, DDO.Description
                ORDER BY E.empname
            """, params)

        return DB.fetch_all(f"""
            SELECT TOP 400
                   M.pk_MLoanid AS id,
                   ISNULL(NULLIF(LTRIM(RTRIM(E.manualempcode)), ''), E.empcode) AS empcode,
                   ISNULL(E.empname, '') AS empname,
                   ISNULL(DS.designation, '') AS designation,
                   ISNULL(DP.description, '') AS department,
                   ISNULL(DDO.Description, '') AS ddo,
                   ISNULL(CONVERT(VARCHAR(4), YEAR(FY.date1)) + '-' + CONVERT(VARCHAR(4), YEAR(FY.date2)), ISNULL(M.fk_finid, '')) AS fin_year,
                   CAST(ISNULL(M.opningbal, 0) AS FLOAT) AS opningbal,
                   CAST(ISNULL(M.closingbal, 0) AS FLOAT) AS closingbal,
                   CAST(ISNULL(M.loaninterest, 0) AS FLOAT) AS loaninterest
            FROM SAL_MarriageLoan_Opening_bal M
            INNER JOIN SAL_Employee_Mst E ON M.fk_empid = E.pk_empid
            LEFT JOIN Department_Mst DP ON E.fk_deptid = DP.pk_deptid
            LEFT JOIN SAL_Designation_Mst DS ON E.fk_desgid = DS.pk_desgid
            LEFT JOIN DDO_Mst DDO ON E.fk_ddoid = DDO.pk_ddoid
            LEFT JOIN SAL_Financial_Year FY ON M.fk_finid = FY.pk_finid
            WHERE {w_sql}
            ORDER BY E.empname, FY.date1 DESC
        """, params)

    # ==========================================================================
    # PAYROLL REPORTS #19 & #20: CHALLAN MASTER & CHALLAN MASTER REPORT
    # ==========================================================================
    @staticmethod
    def search_challan_bills_live(filters):
        btype = safe_int(filters.get('bill_type'), 7)
        if btype not in (7, 8, 17, 26):
            btype = 7
        sql = """
            SELECT TOP 150
                   B.Pk_BillId AS bill_id,
                   ISNULL(B.AutogenerateBillNo, ISNULL(B.ManualBillNo, B.Pk_BillId)) AS bill_no,
                   CASE WHEN B.BillDate IS NOT NULL THEN CONVERT(VARCHAR(10), B.BillDate, 103) ELSE '' END AS bill_date,
                   ISNULL(T.Billtype, '') AS bill_type_name,
                   ISNULL(DDO.Description, '') AS ddo_name,
                   CAST(ISNULL(B.GrossBillAmount, ISNULL(B.BillAmount, 0)) AS FLOAT) AS gross_amt,
                   CAST(ISNULL(B.BillAmount, 0) AS FLOAT) AS net_amt,
                   CAST(ISNULL(B.TaxTotal, 0) AS FLOAT) AS tax_amt,
                   ISNULL(CH.Pk_Id, 0) AS challan_pk,
                   ISNULL(CH.ChallanNo, '') AS challan_no,
                   ISNULL(CH.BSRCode, '') AS bsr_code,
                   CASE WHEN CH.ChallanDt IS NOT NULL THEN CONVERT(VARCHAR(10), CH.ChallanDt, 103) ELSE '' END AS challan_dt,
                   ISNULL(CH.FiscalQuarter, '') AS fiscal_quarter
            FROM Acct_Bill_Master B
            LEFT JOIN Acct_BillType_Mst T ON T.pk_billTypeId = B.Fk_BillTypeId
            LEFT JOIN DDO_Mst DDO ON DDO.pk_ddoid = B.Fk_ddoId
            OUTER APPLY (
                SELECT TOP 1 Pk_Id, ChallanNo, BSRCode, ChallanDt, FiscalQuarter
                FROM SAL_BillChallan_Mst C WHERE C.Fk_BillId = B.Pk_BillId ORDER BY C.Pk_Id DESC
            ) CH
            WHERE B.Fk_BillTypeId = ? AND ISNULL(B.IsReject, 0) = 0
        """
        params = [btype]
        fd = safe_date_iso(filters.get('from_date'))
        td = safe_date_iso(filters.get('to_date'))
        if fd:
            sql += " AND B.BillDate >= ?"
            params.append(fd)
        if td:
            sql += " AND B.BillDate <= ?"
            params.append(td)
        if safe_str(filters.get('controlling_id'), 25):
            sql += " AND DDO.fk_Controllid = ?"
            params.append(safe_str(filters['controlling_id'], 25))
        if safe_str(filters.get('bill_ddo_id'), 25):
            ddo = safe_str(filters['bill_ddo_id'], 25)
            sql += " AND (B.Fk_ddoId = ? OR B.fk_APPDDOID = ?)"
            params.extend([ddo, ddo])
        if safe_int(filters.get('sub_dept_id'), 0) > 0:
            sql += " AND B.Fk_SectorId = ?"
            params.append(safe_int(filters['sub_dept_id'], 0))
        if safe_str(filters.get('bill_no'), 100):
            like = f"%{safe_str(filters['bill_no'], 100)}%"
            sql += " AND (B.AutogenerateBillNo LIKE ? OR B.ManualBillNo LIKE ? OR B.Pk_BillId LIKE ?)"
            params.extend([like, like, like])
        bamt = safe_float(filters.get('bill_amount'), -1.0)
        if bamt > 0:
            sql += " AND (B.BillAmount = ? OR B.GrossBillAmount = ?)"
            params.extend([bamt, bamt])
        sql += " ORDER BY B.BillDate ASC, B.AutogenerateBillNo ASC"
        return DB.fetch_all(sql, params)

    @staticmethod
    def save_challan_batch_live(form_data):
        bill_ids = form_data.getlist('selected_bill_id') if hasattr(form_data, 'getlist') else []
        clean_bills = [safe_str(b, 15) for b in bill_ids if safe_str(b, 15)]
        single_bill = safe_str(form_data.get('bill_id'), 15)
        if not clean_bills and single_bill:
            clean_bills = [single_bill]
        cno = safe_str(form_data.get('challan_no'), 40)
        bsr = safe_str(form_data.get('bsr_code'), 25)
        cdt = safe_date_iso(form_data.get('challan_dt'))
        ack = safe_str(form_data.get('ack_no'), 40) or None
        fq = safe_str(form_data.get('fiscal_quarter'), 10).upper()
        if fq not in ('Q1', 'Q2', 'Q3', 'Q4'):
            return False, 'Valid Fiscal Quarter (Q1–Q4) is required.'
        if not clean_bills:
            return False, 'Please select at least one Bill for updating Challan No.'
        if not (cno and bsr and cdt):
            return False, 'Challan No., BSR Code, and valid Challan Date (DD/MM/YYYY) are required.'

        saved = 0
        for bid in clean_bills:
            ex = DB.fetch_one("SELECT TOP 1 Pk_Id FROM SAL_BillChallan_Mst WHERE Fk_BillId = ? ORDER BY Pk_Id DESC", [bid])
            if ex:
                DB.execute("""
                    UPDATE SAL_BillChallan_Mst
                    SET ChallanNo = ?, BSRCode = ?, ChallanDt = ?, AcknowledgmentNo = ?, FiscalQuarter = ?, Dated = GETDATE()
                    WHERE Pk_Id = ?
                """, [cno, bsr, cdt, ack, fq, ex['Pk_Id']])
            else:
                DB.execute("""
                    INSERT INTO SAL_BillChallan_Mst (Fk_BillId, ChallanNo, Dated, BSRCode, ChallanDt, AcknowledgmentNo, FiscalQuarter)
                    VALUES (?, ?, GETDATE(), ?, ?, ?, ?)
                """, [bid, cno, bsr, cdt, ack, fq])
            saved += 1
        return True, f"Challan '{cno}' updated successfully for {saved} bill(s)!"

    @staticmethod
    def get_challan_report_live(filters):
        where = ["1=1"]
        params = []
        fd = safe_date_iso(filters.get('from_date'))
        td = safe_date_iso(filters.get('to_date'))
        if fd:
            where.append("COALESCE(C.ChallanDt, B.BillDate, C.Dated) >= ?")
            params.append(fd)
        if td:
            where.append("COALESCE(C.ChallanDt, B.BillDate, C.Dated) <= ?")
            params.append(td)
        if safe_str(filters.get('controlling_id'), 25):
            where.append("DDO.fk_Controllid = ?")
            params.append(safe_str(filters['controlling_id'], 25))
        if safe_str(filters.get('bill_ddo_id'), 25):
            ddo = safe_str(filters['bill_ddo_id'], 25)
            where.append("(B.Fk_ddoId = ? OR B.fk_APPDDOID = ?)")
            params.extend([ddo, ddo])
        fq = safe_str(filters.get('quarter'), 10).upper()
        if fq in ('Q1', 'Q2', 'Q3', 'Q4'):
            where.append("C.FiscalQuarter = ?")
            params.append(fq)
        w_sql = ' AND '.join(where)

        rt = safe_str(filters.get('report_type'), 20)
        if rt in ('3', 'Challan Consolidate'):
            raw = DB.fetch_all(f"""
                SELECT TOP 400
                       ISNULL(C.ChallanNo, '') AS challan_no,
                       ISNULL(C.BSRCode, '') AS bsr_code,
                       CASE WHEN C.ChallanDt IS NOT NULL THEN CONVERT(VARCHAR(10), C.ChallanDt, 103) ELSE '' END AS challan_dt,
                       ISNULL(C.FiscalQuarter, '') AS fiscal_quarter,
                       COUNT(*) AS bill_count,
                       CAST(SUM(ISNULL(B.BillAmount, 0)) AS FLOAT) AS tot_bill_amt,
                       CAST(SUM(ISNULL(B.TaxTotal, 0)) AS FLOAT) AS tot_tax_amt
                FROM SAL_BillChallan_Mst C
                LEFT JOIN Acct_Bill_Master B ON B.Pk_BillId = C.Fk_BillId
                LEFT JOIN DDO_Mst DDO ON DDO.pk_ddoid = B.Fk_ddoId
                WHERE {w_sql}
                GROUP BY C.ChallanNo, C.BSRCode, C.ChallanDt, C.FiscalQuarter
                ORDER BY C.ChallanDt DESC, C.ChallanNo
            """, params)
            cols = ['S.No.', 'Challan No.', 'BSR Code', 'Challan Date', 'Fiscal Quarter', 'Bills Linked', 'Total Bill Amt', 'Total Tax / IT']
            grows = [[i+1, r['challan_no'], r['bsr_code'], r['challan_dt'], r['fiscal_quarter'], int(r['bill_count'] or 0), f"{r['tot_bill_amt']:.2f}", f"{r['tot_tax_amt']:.2f}"] for i, r in enumerate(raw)]
            tb = sum(r['tot_bill_amt'] for r in raw); tt = sum(r['tot_tax_amt'] for r in raw)
            trow = ['', 'GRAND TOTAL', '', '', f'{len(raw)} Challans', sum(int(r['bill_count'] or 0) for r in raw), f'{tb:.2f}', f'{tt:.2f}']
            return cols, grows, trow, tt

        if rt in ('2', 'Challan Adjustment'):
            where_adj = w_sql + " AND ISNULL(B.TaxTotal, 0) > 0"
        else:
            where_adj = w_sql
        raw = DB.fetch_all(f"""
            SELECT TOP 600
                   C.Pk_Id AS id,
                   C.Fk_BillId,
                   ISNULL(B.AutogenerateBillNo, C.Fk_BillId) AS bill_no,
                   ISNULL(T.Billtype, '') AS bill_type,
                   ISNULL(DDO.Description, '') AS ddo_name,
                   ISNULL(C.ChallanNo, '') AS challan_no,
                   ISNULL(C.BSRCode, '') AS bsr_code,
                   CASE WHEN C.ChallanDt IS NOT NULL THEN CONVERT(VARCHAR(10), C.ChallanDt, 103) ELSE '' END AS challan_dt,
                   ISNULL(C.FiscalQuarter, '') AS fiscal_quarter,
                   CAST(ISNULL(B.BillAmount, 0) AS FLOAT) AS bill_amt,
                   CAST(
                       CASE
                           WHEN ISNULL(ITB.BillAmount, 0) > 0 THEN ITB.BillAmount
                           WHEN ISNULL(B.TaxTotal, 0) > 0 THEN B.TaxTotal
                           ELSE 0
                       END AS FLOAT
                   ) AS tax_amt,
                   ISNULL(VP_IT.Instno, ISNULL(VP_MAIN.Instno, '')) AS cheque_no
            FROM SAL_BillChallan_Mst C
            LEFT JOIN Acct_Bill_Master B ON B.Pk_BillId = C.Fk_BillId
            LEFT JOIN Acct_BillType_Mst T ON T.pk_billTypeId = B.Fk_BillTypeId
            LEFT JOIN DDO_Mst DDO ON DDO.pk_ddoid = B.Fk_ddoId
            OUTER APPLY (
                SELECT TOP 1 IB.Pk_BillId, IB.BillAmount
                FROM Acct_Bill_Master IB
                WHERE B.AutogenerateBillNo IS NOT NULL
                  AND (IB.AutogenerateBillNo = B.AutogenerateBillNo + '-INCOME TAX'
                       OR IB.AutogenerateBillNo = B.AutogenerateBillNo + '-IT')
                ORDER BY IB.Pk_BillId DESC
            ) ITB
            OUTER APPLY (
                SELECT TOP 1 VP.Instno
                FROM Acct_Voucher_BillDetail VB
                INNER JOIN Acct_Voucher_PaymentDetail VP ON VP.fk_voucherid = VB.fk_voucherid
                WHERE VB.fk_billid = ITB.Pk_BillId AND ISNULL(LTRIM(RTRIM(VP.Instno)), '') <> ''
                ORDER BY VP.Pk_PDID DESC
            ) VP_IT
            OUTER APPLY (
                SELECT TOP 1 VP.Instno
                FROM Acct_Voucher_BillDetail VB
                INNER JOIN Acct_Voucher_PaymentDetail VP ON VP.fk_voucherid = VB.fk_voucherid
                WHERE VB.fk_billid = B.Pk_BillId AND ISNULL(LTRIM(RTRIM(VP.Instno)), '') <> ''
                ORDER BY VP.Pk_PDID DESC
            ) VP_MAIN
            WHERE {where_adj}
            ORDER BY C.ChallanNo ASC, C.Pk_Id ASC
        """, params)
        cols = ['S.No', 'TDS(Rs.)', 'BSR Code', 'Date on Which Tax Deposited', 'Transfer Voucher/Challan No.', 'Minor Head', 'Cheque No', 'Bill No.', 'Quarter']
        grows = [[
            i + 1, f"{r['tax_amt']:.2f}", r['bsr_code'], r['challan_dt'],
            r['challan_no'], '200', r['cheque_no'], r['bill_no'], r['fiscal_quarter']
        ] for i, r in enumerate(raw)]
        tt = sum(r['tax_amt'] for r in raw)
        trow = ['', f'{tt:.2f}', f'{len(raw)} Challans', '', '', '', '', 'GRAND TOTAL', '']
        return cols, grows, trow, tt

    @staticmethod
    def get_challan_excel_rows(filters):
        """Exact 15-column NSDL/24Q ChallanReport.xls dataset matching live downloads."""
        where = ["1=1"]
        params = []
        fd = safe_date_iso(filters.get('from_date'))
        td = safe_date_iso(filters.get('to_date'))
        if fd:
            where.append("COALESCE(C.ChallanDt, B.BillDate, C.Dated) >= ?")
            params.append(fd)
        if td:
            where.append("COALESCE(C.ChallanDt, B.BillDate, C.Dated) <= ?")
            params.append(td)
        if safe_str(filters.get('controlling_id'), 25):
            where.append("DDO.fk_Controllid = ?")
            params.append(safe_str(filters['controlling_id'], 25))
        if safe_str(filters.get('bill_ddo_id'), 25):
            ddo = safe_str(filters['bill_ddo_id'], 25)
            where.append("(B.Fk_ddoId = ? OR B.fk_APPDDOID = ?)")
            params.extend([ddo, ddo])
        fq = safe_str(filters.get('quarter'), 10).upper()
        if fq in ('Q1', 'Q2', 'Q3', 'Q4'):
            where.append("C.FiscalQuarter = ?")
            params.append(fq)
        w_sql = ' AND '.join(where)
        return DB.fetch_all(f"""
            SELECT C.Pk_Id,
                   CAST(
                       CASE
                           WHEN ISNULL(ITB.BillAmount, 0) > 0 THEN ITB.BillAmount
                           WHEN ISNULL(B.TaxTotal, 0) > 0 THEN B.TaxTotal
                           ELSE 0
                       END AS FLOAT
                   ) AS tds_amt,
                   ISNULL(LTRIM(RTRIM(C.BSRCode)), '') AS bsr_code,
                   CASE WHEN C.ChallanDt IS NOT NULL THEN CONVERT(VARCHAR(10), C.ChallanDt, 103) ELSE '' END AS deposit_date,
                   ISNULL(LTRIM(RTRIM(C.ChallanNo)), '') AS challan_no,
                   ISNULL(VP_IT.Instno, ISNULL(VP_MAIN.Instno, '')) AS cheque_no
            FROM SAL_BillChallan_Mst C
            LEFT JOIN Acct_Bill_Master B ON B.Pk_BillId = C.Fk_BillId
            LEFT JOIN DDO_Mst DDO ON DDO.pk_ddoid = B.Fk_ddoId
            OUTER APPLY (
                SELECT TOP 1 IB.Pk_BillId, IB.BillAmount
                FROM Acct_Bill_Master IB
                WHERE B.AutogenerateBillNo IS NOT NULL
                  AND (IB.AutogenerateBillNo = B.AutogenerateBillNo + '-INCOME TAX'
                       OR IB.AutogenerateBillNo = B.AutogenerateBillNo + '-IT')
                ORDER BY IB.Pk_BillId DESC
            ) ITB
            OUTER APPLY (
                SELECT TOP 1 VP.Instno
                FROM Acct_Voucher_BillDetail VB
                INNER JOIN Acct_Voucher_PaymentDetail VP ON VP.fk_voucherid = VB.fk_voucherid
                WHERE VB.fk_billid = ITB.Pk_BillId AND ISNULL(LTRIM(RTRIM(VP.Instno)), '') <> ''
                ORDER BY VP.Pk_PDID DESC
            ) VP_IT
            OUTER APPLY (
                SELECT TOP 1 VP.Instno
                FROM Acct_Voucher_BillDetail VB
                INNER JOIN Acct_Voucher_PaymentDetail VP ON VP.fk_voucherid = VB.fk_voucherid
                WHERE VB.fk_billid = B.Pk_BillId AND ISNULL(LTRIM(RTRIM(VP.Instno)), '') <> ''
                ORDER BY VP.Pk_PDID DESC
            ) VP_MAIN
            WHERE {w_sql}
            ORDER BY C.ChallanNo ASC, C.Pk_Id ASC
        """, params)

    # ==========================================================================
    # LIVE DOWNLOADED REPORT DATA FETCHERS (POST DETAILS, VOUCHERS, ARREAR, YEARLY HTML)
    # ==========================================================================
    @staticmethod
    def get_post_details_pdf_rows(filters):
        where = ["1=1"]
        params = []
        if safe_str(filters.get('controlling_id'), 25):
            where.append("M.fk_ControllId = ?")
            params.append(safe_str(filters['controlling_id'], 25))
        if safe_str(filters.get('ddo_id'), 25):
            where.append("M.fk_ddoid = ?")
            params.append(safe_str(filters['ddo_id'], 25))
        if safe_str(filters.get('dept_id'), 25):
            where.append("M.fk_deptid = ?")
            params.append(safe_str(filters['dept_id'], 25))
        if safe_str(filters.get('section_id'), 25):
            where.append("M.fk_sectionid = ?")
            params.append(safe_str(filters['section_id'], 25))
        if safe_str(filters.get('desig_id'), 25):
            where.append("M.fk_desigid = ?")
            params.append(safe_str(filters['desig_id'], 25))
        if safe_str(filters.get('grade_id'), 25):
            where.append("M.fk_gradeid = ?")
            params.append(safe_str(filters['grade_id'], 25))
        if safe_str(filters.get('fund_id'), 25):
            where.append("M.fk_fundtypeid = ?")
            params.append(safe_str(filters['fund_id'], 25))
        if safe_int(filters.get('scheme_id'), 0) > 0:
            where.append("M.fk_anc = ?")
            params.append(safe_int(filters['scheme_id'], 0))
        et = safe_str(filters.get('emp_type'), 20).upper()
        if et in ('U', 'TEACHING'):
            where.append("ISNULL(CL.isTeaching, ISNULL(DS.isteaching, 0)) = 1")
        elif et in ('N', 'NON TEACHING'):
            where.append("ISNULL(CL.isTeaching, ISNULL(DS.isteaching, 0)) = 0")
        w_sql = ' AND '.join(where)

        raw = DB.fetch_all(f"""
            SELECT ISNULL(DDO.Description, '') AS controlling_officer,
                   ISNULL(DP.description, '') AS department,
                   ISNULL(DS.designation, '') AS designation,
                   ISNULL(SEC.description, '') AS section,
                   ISNULL(DIS.discipline, '') AS specialization,
                   ISNULL(M.Remarks, '') AS remarks,
                   ISNULL(M.posts, 0) AS total_post,
                   ISNULL((SELECT COUNT(*) FROM SAL_Employee_Mst E
                           WHERE E.fk_desgid = M.fk_desigid AND E.fk_ddoid = M.fk_ddoid
                             AND ISNULL(E.fk_deptid, '') = ISNULL(M.fk_deptid, '')
                             AND ISNULL(E.fk_anc, 0) = ISNULL(M.fk_anc, 0)
                             AND ISNULL(E.fk_fundid, '') = ISNULL(M.fk_fundtypeid, '')
                             AND ISNULL(E.fk_gradeid, '') = ISNULL(M.fk_gradeid, '')
                             AND ISNULL(E.employeeleftstatus, 'N') = 'N'), 0) AS filled_post,
                   ISNULL((SELECT COUNT(*) FROM SAL_Employee_Mst E
                           INNER JOIN SAL_Nature_Mst N ON E.fk_natureid = N.pk_natureid
                           WHERE E.fk_desgid = M.fk_desigid AND E.fk_ddoid = M.fk_ddoid
                             AND ISNULL(E.fk_deptid, '') = ISNULL(M.fk_deptid, '')
                             AND ISNULL(E.fk_anc, 0) = ISNULL(M.fk_anc, 0)
                             AND ISNULL(E.employeeleftstatus, 'N') = 'N'
                             AND (N.nature LIKE '%Temp%' OR N.nature LIKE '%Contract%' OR N.nature LIKE '%Adhoc%')), 0) AS temp_emp
            FROM SAL_DesignationFundType_Map M
            LEFT JOIN DDO_Mst DDO ON M.fk_ddoid = DDO.pk_ddoid
            LEFT JOIN Department_Mst DP ON M.fk_deptid = DP.pk_deptid
            LEFT JOIN SAL_Designation_Mst DS ON M.fk_desigid = DS.pk_desgid
            LEFT JOIN SAL_Class_Mst CL ON DS.fk_classId = CL.pk_classid
            LEFT JOIN SAL_Section_Mst SEC ON M.fk_sectionid = SEC.pk_sectionid
            LEFT JOIN SAL_Discipline_Mst DIS ON M.fk_disid = DIS.pk_disid
            WHERE {w_sql}
            ORDER BY CASE WHEN TRY_CAST(DDO.Code AS INT) IS NULL THEN 1 ELSE 0 END,
                     TRY_CAST(DDO.Code AS INT), DDO.Description,
                     DP.description,
                     CASE WHEN TRY_CAST(SUBSTRING(M.pk_mapid, CHARINDEX('-', M.pk_mapid) + 1, 20) AS INT) IS NULL THEN 1 ELSE 0 END,
                     TRY_CAST(SUBSTRING(M.pk_mapid, CHARINDEX('-', M.pk_mapid) + 1, 20) AS INT),
                     M.pk_mapid
        """, params)
        out = []
        for r in raw:
            tp = int(r['total_post'] or 0)
            fp = int(r['filled_post'] or 0)
            out.append({
                'controlling_officer': r['controlling_officer'],
                'department': r['department'],
                'designation': r['designation'],
                'section': r['section'],
                'specialization': r['specialization'],
                'remarks': r['remarks'],
                'total_post': tp,
                'vacent': max(0, tp - fp),
                'temp': int(r['temp_emp'] or 0),
            })
        return out

    @staticmethod
    def get_deduction_voucher_data(filters):
        """Exact live voucher query for all 11 Deduction Voucher / Schedule PDF formats."""
        month = safe_int(filters.get('month'), 0, 0, 12)
        year = safe_int(filters.get('year'), 0, 0, 2100)
        if not (month and year):
            latest = DB.fetch_one("SELECT TOP 1 fk_monthId, fk_yearId FROM SAL_Salary_Master ORDER BY fk_yearId DESC, fk_monthId DESC")
            month = month or (int(latest['fk_monthId']) if latest else datetime.now().month)
            year = year or (int(latest['fk_yearId']) if latest else datetime.now().year)

        dt_raw = safe_str(filters.get('deduction_type'), 30).upper()
        label_to_code = {v.upper(): k for k, v in HrmsPayrollModel._DED_TYPE_LABELS.items()}
        dt = label_to_code.get(dt_raw, dt_raw) or 'G'
        head_id = safe_str(filters.get('head_id'), 25)
        bill_type = safe_str(filters.get('bill_type'), 20).upper()
        suppress_zero = str(filters.get('suppress_zero', '1')) not in ('0', 'false', 'False', '')

        where = ["S.fk_monthId = ?", "S.fk_yearId = ?"]
        params = [month, year]
        if bill_type in ('S', 'STOP SALARY BILL'):
            where.append("S.stopsalary = 'Y'")
        elif bill_type in ('R', 'REGULAR BILL'):
            where.append("ISNULL(S.stopsalary, 'N') <> 'Y'")
        if safe_str(filters.get('emp_code'), 30):
            ec = f"%{safe_str(filters['emp_code'], 30)}%"
            where.append("(E.empcode LIKE ? OR ISNULL(E.manualempcode,'') LIKE ?)")
            params.extend([ec, ec])
        if safe_str(filters.get('emp_name'), 120):
            where.append("E.empname LIKE ?")
            params.append(f"%{safe_str(filters['emp_name'], 120)}%")
        if safe_str(filters.get('controlling_id'), 25):
            where.append("S.fk_controllingid = ?")
            params.append(safe_str(filters['controlling_id'], 25))
        if safe_str(filters.get('ddo_id'), 25):
            where.append("S.fk_ddoid = ?")
            params.append(safe_str(filters['ddo_id'], 25))
        if safe_str(filters.get('dept_id'), 25):
            where.append("S.fk_deptid = ?")
            params.append(safe_str(filters['dept_id'], 25))
        if safe_str(filters.get('bank_id'), 25):
            where.append("S.fk_bankid = ?")
            params.append(safe_str(filters['bank_id'], 25))
        if safe_str(filters.get('fund_id'), 25):
            where.append("S.fk_fundid = ?")
            params.append(safe_str(filters['fund_id'], 25))
        if safe_int(filters.get('scheme_id'), 0) > 0:
            where.append("S.fk_anc = ?")
            params.append(safe_int(filters['scheme_id'], 0))
        if safe_str(filters.get('class_id'), 25):
            where.append("DS.fk_classId = ?")
            params.append(safe_str(filters['class_id'], 25))
        if safe_str(filters.get('bill_id'), 25):
            where.append("S.fk_billid = ?")
            params.append(safe_str(filters['bill_id'], 25))
        w_sql = ' AND '.join(where)

        # Resolve header metadata (Controlling Office, Scheme, Bill No, TAN)
        meta_row = DB.fetch_one(f"""
            SELECT TOP 1
                   ISNULL(CO.description, '') AS controlling_office,
                   CASE WHEN ISNULL(AH.HeadDescription, '') <> '' AND ISNULL(AH.Headcode, '') <> ''
                        THEN AH.HeadDescription + ' - ' + AH.Headcode
                        ELSE ISNULL(AH.Headcode, '') END AS scheme_label,
                   ISNULL(B.billno, '') AS billno,
                   ISNULL(DDO.TANNo, '') AS tan_no
            FROM SAL_Salary_Master S
            INNER JOIN SAL_Employee_Mst E ON S.fk_empid = E.pk_empid
            LEFT JOIN SAL_Designation_Mst DS ON S.fk_desgid = DS.pk_desgid
            LEFT JOIN Sal_ControllingOffice_Mst CO ON S.fk_controllingid = CO.pk_Controllid
            LEFT JOIN SAL_Salary_Bill_Mst B ON S.fk_billid = B.pk_billid
            LEFT JOIN Acct_HeadCode AH ON COALESCE(B.fk_anc_budgent, S.fk_anc) = AH.pk_anc
            LEFT JOIN DDO_Mst DDO ON S.fk_ddoid = DDO.pk_ddoid
            WHERE {w_sql}
        """, params) or {}

        base_billno = meta_row.get('billno') or ''
        month_names = {1: 'JANUARY', 2: 'FEBRUARY', 3: 'MARCH', 4: 'APRIL', 5: 'MAY', 6: 'JUNE',
                       7: 'JULY', 8: 'AUGUST', 9: 'SEPTEMBER', 10: 'OCTOBER', 11: 'NOVEMBER', 12: 'DECEMBER'}
        meta = {
            'month_label': month_names.get(month, str(month)),
            'year': str(year),
            'controlling_office': meta_row.get('controlling_office') or '',
            'scheme_label': meta_row.get('scheme_label') or '',
            'tan_no': meta_row.get('tan_no') or '',
            'account_bill_id': base_billno,
            'head_name': '',
            'is_arrear': False,
        }

        if dt in ('G', 'C', 'P'):
            if dt == 'G':
                h_adv, h_sub, h_opt, h_con, suf = 27, 89, 10, 149, 'GPF'
            elif dt == 'C':
                h_adv, h_sub, h_opt, h_con, suf = 91, 93, 125, 114, 'CPF'
            else:
                h_adv, h_sub, h_opt, h_con, suf = -1, 107, -1, 106, 'NPS'
            meta['account_bill_id'] = f"{base_billno}-{suf}" if base_billno else ''
            rows = DB.fetch_all(f"""
                SELECT ISNULL(NULLIF(LTRIM(RTRIM(E.manualempcode)), ''), E.empcode) AS empcode,
                       ISNULL(E.empname, '') AS empname,
                       ISNULL(PF.gpfno, ISNULL(E.pfileno, '')) AS pf_no,
                       CAST(ISNULL((SELECT SUM(ISNULL(SL.amount, 0)) FROM SAL_SalaryLoan_Details SL WHERE SL.fk_salid = S.pk_salid AND SL.fk_headid = {h_adv}), 0) AS FLOAT) AS pf_adv,
                       CAST(ISNULL((SELECT SUM(ISNULL(SD.paid_amount, 0)) FROM SAL_SalaryHead_Details SD WHERE SD.fk_salid = S.pk_salid AND SD.fk_headid = {h_sub}), 0) AS FLOAT) AS pf_sub,
                       CAST(ISNULL((SELECT SUM(ISNULL(SD.paid_amount, 0)) FROM SAL_SalaryHead_Details SD WHERE SD.fk_salid = S.pk_salid AND SD.fk_headid = {h_opt}), 0) AS FLOAT) AS pf_opt,
                       CAST(ISNULL((SELECT SUM(ISNULL(SD.paid_amount, 0)) FROM SAL_SalaryHead_Details SD WHERE SD.fk_salid = S.pk_salid AND SD.fk_headid = {h_con}), 0) AS FLOAT) AS pf_contrib
                FROM SAL_Salary_Master S
                INNER JOIN SAL_Employee_Mst E ON S.fk_empid = E.pk_empid
                LEFT JOIN SAL_Designation_Mst DS ON S.fk_desgid = DS.pk_desgid
                OUTER APPLY (SELECT TOP 1 gpfno, PFType FROM gpf_employee_details G WHERE G.fk_empid = E.pk_empid ORDER BY G.PK_Id DESC) PF
                WHERE {w_sql}
                  AND (
                       EXISTS (SELECT 1 FROM SAL_SalaryHead_Details SD WHERE SD.fk_salid = S.pk_salid AND SD.fk_headid IN ({h_sub}, {h_opt}, {h_con}) AND ISNULL(SD.paid_amount, 0) > 0)
                       OR EXISTS (SELECT 1 FROM SAL_SalaryLoan_Details SL WHERE SL.fk_salid = S.pk_salid AND SL.fk_headid = {h_adv} AND ISNULL(SL.amount, 0) > 0)
                  )
                ORDER BY E.empname
            """, params)
            return dt, rows, meta

        if dt == 'T':
            meta['account_bill_id'] = f"{base_billno}-INCOME TAX" if base_billno else ''
            amt_cond = " AND (ISNULL(S.IT, 0) + ISNULL(S.CsurCharge, 0) + ISNULL(S.ECessCharge, 0)) > 0" if suppress_zero else ""
            rows = DB.fetch_all(f"""
                SELECT ISNULL(NULLIF(LTRIM(RTRIM(E.manualempcode)), ''), E.empcode) AS empcode,
                       ISNULL(E.empname, '') AS empname,
                       ISNULL(PF.gpfno, ISNULL(E.pfileno, '')) AS pf_no,
                       ISNULL(E.panno, '') AS ref_no,
                       CAST(ISNULL(S.IT, 0) + ISNULL(S.CsurCharge, 0) + ISNULL(S.ECessCharge, 0) AS FLOAT) AS amount
                FROM SAL_Salary_Master S
                INNER JOIN SAL_Employee_Mst E ON S.fk_empid = E.pk_empid
                LEFT JOIN SAL_Designation_Mst DS ON S.fk_desgid = DS.pk_desgid
                OUTER APPLY (SELECT TOP 1 gpfno FROM gpf_employee_details G WHERE G.fk_empid = E.pk_empid ORDER BY G.PK_Id DESC) PF
                WHERE {w_sql}{amt_cond}
                ORDER BY E.empname
            """, params)
            return dt, rows, meta

        if dt == 'I':
            allowed = HrmsPayrollModel._DED_HEAD_MAP['I']
            sel_hid = safe_int(head_id, 0)
            target_ids = [sel_hid] if sel_hid in allowed else [14]
            ph = ','.join(['?'] * len(target_ids))
            is_gslis = (15 in target_ids and 14 not in target_ids)
            meta['head_name'] = 'GSLIS' if is_gslis else 'LIC'
            meta['account_bill_id'] = f"{base_billno}-{'GSLIS' if is_gslis else 'LIC'}" if base_billno else ''
            amt_cond = " AND ISNULL(SI.amount, 0) > 0" if suppress_zero else ""
            rows = DB.fetch_all(f"""
                SELECT ISNULL(NULLIF(LTRIM(RTRIM(E.manualempcode)), ''), E.empcode) AS empcode,
                       ISNULL(E.empname, '') AS empname,
                       ISNULL(ITR.manualInscode, ISNULL(SI.fk_insid, '0')) AS ref_no,
                       CAST(ISNULL(SI.amount, 0) AS FLOAT) AS amount
                FROM SAL_Salary_Master S
                INNER JOIN SAL_SalaryInsurance_Details SI ON S.pk_salid = SI.fk_salid
                LEFT JOIN SAL_InsuranceTransaction_Details ITR ON ITR.pk_insid = SI.fk_insid
                INNER JOIN SAL_Employee_Mst E ON S.fk_empid = E.pk_empid
                LEFT JOIN SAL_Designation_Mst DS ON S.fk_desgid = DS.pk_desgid
                WHERE {w_sql} AND SI.fk_headid IN ({ph}){amt_cond}
                ORDER BY E.empname, ITR.manualInscode
            """, params + target_ids)
            return ('GSLIS' if is_gslis else 'LIC'), rows, meta

        if dt in ('L', 'A'):
            allowed = HrmsPayrollModel._DED_HEAD_MAP[dt]
            sel_hid = safe_int(head_id, 0)
            target_ids = [sel_hid] if sel_hid in allowed else allowed
            ph = ','.join(['?'] * len(target_ids))
            hrow = DB.fetch_one("SELECT description, shortdesc FROM SAL_Head_Mst WHERE pk_headid = ?", [target_ids[0]]) if len(target_ids) == 1 else None
            hname = (hrow['description'] if hrow else ('Advance' if dt == 'A' else 'Loan')).strip()
            tag = 'GPF' if target_ids == [27] else hname
            meta['head_name'] = hname
            meta['account_bill_id'] = f"{base_billno}-{tag}" if base_billno else ''
            amt_cond = " AND ISNULL(SL.amount, 0) > 0" if suppress_zero else ""
            rows = DB.fetch_all(f"""
                SELECT ISNULL(NULLIF(LTRIM(RTRIM(E.manualempcode)), ''), E.empcode) AS empcode,
                       ISNULL(E.empname, '') AS empname,
                       ISNULL(DS.designation, '') AS designation,
                       CAST(ISNULL(SL.amount, 0) AS FLOAT) AS amount
                FROM SAL_Salary_Master S
                INNER JOIN SAL_SalaryLoan_Details SL ON S.pk_salid = SL.fk_salid
                INNER JOIN SAL_Employee_Mst E ON S.fk_empid = E.pk_empid
                LEFT JOIN SAL_Designation_Mst DS ON S.fk_desgid = DS.pk_desgid
                WHERE {w_sql} AND SL.fk_headid IN ({ph}){amt_cond}
                ORDER BY E.empname
            """, params + target_ids)
            return 'LOAN', rows, meta

        # Other Deduction (O) — Licence Fee (95) has House No.; Faculty Club (98), Community Centre (96), EWF (94), etc.
        allowed = HrmsPayrollModel._DED_HEAD_MAP['O']
        sel_hid = safe_int(head_id, 0)
        target_ids = [sel_hid] if sel_hid in allowed else allowed
        ph = ','.join(['?'] * len(target_ids))
        hrow = DB.fetch_one("SELECT description, shortdesc FROM SAL_Head_Mst WHERE pk_headid = ?", [target_ids[0]]) if len(target_ids) == 1 else None
        hname = (hrow['description'] if hrow else 'Other Deduction').strip()
        hsuf = {95: 'License Fee', 96: 'ECC', 94: 'EWF', 98: 'Faculty Club'}.get(target_ids[0] if len(target_ids) == 1 else 0, hname)
        meta['head_name'] = hname
        meta['account_bill_id'] = f"{base_billno}-{hsuf}" if base_billno else ''
        amt_cond = " AND ISNULL(SD.paid_amount, 0) > 0" if suppress_zero else ""
        is_lic_fee = (len(target_ids) == 1 and target_ids[0] == 95)
        rows = DB.fetch_all(f"""
            SELECT ISNULL(NULLIF(LTRIM(RTRIM(E.manualempcode)), ''), E.empcode) AS empcode,
                   ISNULL(E.empname, '') AS empname,
                   ISNULL(DS.designation, '') AS designation,
                   ISNULL(QTR.quarterno, '') AS house_no,
                   CAST(ISNULL(SD.paid_amount, 0) AS FLOAT) AS amount
            FROM SAL_Salary_Master S
            INNER JOIN SAL_SalaryHead_Details SD ON S.pk_salid = SD.fk_salid
            INNER JOIN SAL_Employee_Mst E ON S.fk_empid = E.pk_empid
            LEFT JOIN SAL_Designation_Mst DS ON S.fk_desgid = DS.pk_desgid
            OUTER APPLY (
                SELECT TOP 1 Q.quarterno
                FROM SAL_EmployeeQuarter_Details EQ
                LEFT JOIN SAL_Quarter_Mst Q ON EQ.fk_quarterid = Q.pk_quarterid
                WHERE EQ.fk_empid = E.pk_empid AND ISNULL(EQ.isallotted, 0) = 1
                ORDER BY EQ.allotdate DESC, EQ.pk_trnid DESC
            ) QTR
            WHERE {w_sql} AND SD.fk_headid IN ({ph}){amt_cond}
            ORDER BY E.empname
        """, params + target_ids)
        return ('LICENCE' if is_lic_fee else 'OTHER'), rows, meta

    @staticmethod
    def get_arrear_detailed_report_data(filters):
        """Detailed head breakdown for Consolidated Arrear, Arrear GPF/CPF/NPS, IT Arrear, and Arrear Bank Scroll."""
        month = safe_int(filters.get('month'), 0, 0, 12)
        year = safe_int(filters.get('year'), 0, 0, 2100)
        if not (month and year):
            latest = DB.fetch_one("SELECT TOP 1 fk_monthId, fk_yearId FROM SAL_Employee_Arrear_Mst ORDER BY fk_yearId DESC, fk_monthId DESC")
            month = month or (int(latest['fk_monthId']) if latest else datetime.now().month)
            year = year or (int(latest['fk_yearId']) if latest else datetime.now().year)

        where = ["A.fk_monthId = ?", "A.fk_yearId = ?"]
        params = [month, year]
        if safe_str(filters.get('emp_code'), 30):
            ec = f"%{safe_str(filters['emp_code'], 30)}%"
            where.append("(E.empcode LIKE ? OR ISNULL(E.manualempcode,'') LIKE ?)")
            params.extend([ec, ec])
        if safe_str(filters.get('emp_name'), 120):
            where.append("E.empname LIKE ?")
            params.append(f"%{safe_str(filters['emp_name'], 120)}%")
        if safe_str(filters.get('controlling_id'), 25):
            where.append("A.fk_Controllid = ?")
            params.append(safe_str(filters['controlling_id'], 25))
        if safe_str(filters.get('fund_id'), 25):
            where.append("A.fk_fundid = ?")
            params.append(safe_str(filters['fund_id'], 25))
        if safe_str(filters.get('bill_id'), 25):
            where.append("A.fk_billid = ?")
            params.append(safe_str(filters['bill_id'], 25))
        if safe_str(filters.get('bank_id'), 25):
            where.append("COALESCE(A.fk_bankid, E.fk_bankid) = ?")
            params.append(safe_str(filters['bank_id'], 25))
        at = safe_str(filters.get('arrear_type'), 20).upper()
        if at in ('D', 'DA ARREAR'):
            where.append("A.arreartype IN ('D', 'DA')")
        elif at in ('I', 'OTHER ARREAR'):
            where.append("A.arreartype NOT IN ('D', 'DA')")
        w_sql = ' AND '.join(where)

        base = DB.fetch_all(f"""
            SELECT A.pk_arrearid,
                   ISNULL(NULLIF(LTRIM(RTRIM(E.manualempcode)), ''), E.empcode) AS empcode,
                   ISNULL(E.empname, '') AS empname,
                   ISNULL(E.panno, '') AS panno,
                   ISNULL(PF.gpfno, ISNULL(E.pfileno, '')) AS pf_no,
                   ISNULL(DS.designation, '') AS designation,
                   ISNULL(CO.description, '') AS controlling_office,
                   CASE WHEN ISNULL(AH.HeadDescription, '') <> '' AND ISNULL(AH.Headcode, '') <> ''
                        THEN AH.HeadDescription + ' -- ' + AH.Headcode
                        ELSE ISNULL(AH.Headcode, '') END AS scheme_label,
                   ISNULL(B.billno, '') AS billno,
                   ISNULL(AR.Remarks, ISNULL(AR.Description, '')) AS arrear_reason,
                   ISNULL(BK.bankname, 'Cash / Cheque') AS bankname,
                   ISNULL(BK.IFSCCode, '') AS ifsc_code,
                   ISNULL(NULLIF(LTRIM(RTRIM(A.bankacno)), ''), ISNULL(E.bankaccountno, '')) AS bankacno,
                   CASE WHEN A.fromdate IS NOT NULL THEN CONVERT(VARCHAR(11), A.fromdate, 106) ELSE '' END AS fdt_lbl,
                   CASE WHEN A.todate IS NOT NULL THEN CONVERT(VARCHAR(11), A.todate, 106) ELSE '' END AS tdt_lbl,
                   CAST(ISNULL(A.GrossTotal, 0) AS FLOAT) AS gross,
                   CAST(ISNULL(A.IT, 0) + ISNULL(A.CsurCharge, 0) + ISNULL(A.ECessChage, 0) AS FLOAT) AS it_amt,
                   CAST(ISNULL(A.TotalDeductions, 0) AS FLOAT) AS total_ded,
                   CAST(ISNULL(A.NetPay, 0) AS FLOAT) AS net_pay
            FROM SAL_Employee_Arrear_Mst A
            INNER JOIN SAL_Employee_Mst E ON A.fk_empid = E.pk_empid
            LEFT JOIN SAL_Designation_Mst DS ON A.fk_desgid = DS.pk_desgid
            LEFT JOIN Sal_ControllingOffice_Mst CO ON A.fk_Controllid = CO.pk_Controllid
            LEFT JOIN Acct_HeadCode AH ON A.fk_anc = AH.pk_anc
            LEFT JOIN SAL_Arrear_Bill_Mst B ON A.fk_billid = B.pk_billid
            LEFT JOIN Sal_Arrear_Remarks_Mst AR ON A.arreareason = AR.Pk_Rid
            LEFT JOIN SAL_Bank_Mst BK ON COALESCE(A.fk_bankid, E.fk_bankid) = BK.pk_bankid
            OUTER APPLY (SELECT TOP 1 gpfno FROM gpf_employee_details G WHERE G.fk_empid = E.pk_empid ORDER BY G.PK_Id DESC) PF
            WHERE {w_sql}
            ORDER BY ISNULL(BK.bankname, 'ZZZ'), E.empname
        """, params)

        aids = [r['pk_arrearid'] for r in base]
        hd_map = {}
        if aids:
            ph = ','.join(['?'] * len(aids))
            hrows = DB.fetch_all(f"""
                SELECT fk_arrearid, fk_headid,
                       CAST(SUM(ISNULL(dueamt, 0)) AS FLOAT) AS due_s,
                       CAST(SUM(ISNULL(drawnamt, 0)) AS FLOAT) AS drawn_s,
                       CAST(SUM(ISNULL(paid_amount, 0)) AS FLOAT) AS diff_s
                FROM SAL_Employee_ArrearHead_Details
                WHERE fk_arrearid IN ({ph})
                GROUP BY fk_arrearid, fk_headid
            """, aids)
            for hr in hrows:
                hd_map.setdefault(hr['fk_arrearid'], {})[int(hr['fk_headid'])] = hr

        rows = []
        for r in base:
            hm = hd_map.get(r['pk_arrearid'], {})
            def _h(hid, k):
                return float((hm.get(hid) or {}).get(k) or 0)
            due_pay = _h(1, 'due_s') + _h(2, 'due_s')
            due_ada = _h(3, 'due_s')
            drawn_pay = _h(1, 'drawn_s') + _h(2, 'drawn_s')
            drawn_ada = _h(3, 'drawn_s')
            diff_pay = _h(1, 'diff_s') + _h(2, 'diff_s')
            diff_ada = _h(3, 'diff_s')
            diff_rec = _h(19, 'diff_s') + _h(113, 'diff_s') + _h(117, 'diff_s')
            due_tot = due_pay + due_ada
            drawn_tot = drawn_pay + drawn_ada
            diff_tot = float(r['gross'] or (diff_pay + diff_ada + diff_rec))

            due_gpf = _h(89, 'due_s') + _h(10, 'due_s')
            drawn_gpf = _h(89, 'drawn_s') + _h(10, 'drawn_s')
            diff_gpf = _h(89, 'diff_s') + _h(10, 'diff_s')
            due_cpf = _h(93, 'due_s') + _h(125, 'due_s')
            drawn_cpf = _h(93, 'drawn_s') + _h(125, 'drawn_s')
            diff_cpf = _h(93, 'diff_s') + _h(125, 'diff_s')
            due_nps = _h(107, 'due_s')
            drawn_nps = _h(107, 'drawn_s')
            diff_nps = _h(107, 'diff_s')

            pf_sub = _h(89, 'diff_s')
            pf_opt = _h(10, 'diff_s')
            pf_adv = _h(27, 'diff_s')
            pf_con = _h(149, 'diff_s')
            rec_amt = _h(21, 'diff_s') + _h(116, 'diff_s')
            rows.append({
                **r,
                'period_str': f"{r['fdt_lbl']} - {r['tdt_lbl']}".strip(' -'),
                'due_pay': due_pay, 'due_ada': due_ada, 'due_tot': due_tot,
                'drawn_pay': drawn_pay, 'drawn_ada': drawn_ada, 'drawn_tot': drawn_tot,
                'diff_pay': diff_pay, 'diff_ada': diff_ada, 'diff_rec': diff_rec, 'diff_tot': diff_tot,
                'due_gpf': due_gpf, 'due_cpf': due_cpf, 'due_nps': due_nps,
                'drawn_gpf': drawn_gpf, 'drawn_cpf': drawn_cpf, 'drawn_nps': drawn_nps,
                'diff_gpf': diff_gpf, 'diff_cpf': diff_cpf, 'diff_nps': diff_nps,
                'pf_adv': pf_adv, 'pf_sub': pf_sub, 'pf_opt': pf_opt, 'pf_contrib': pf_con,
                'recovery_amt': rec_amt,
            })

        month_names = {1: 'JANUARY', 2: 'FEBRUARY', 3: 'MARCH', 4: 'APRIL', 5: 'MAY', 6: 'JUNE',
                       7: 'JULY', 8: 'AUGUST', 9: 'SEPTEMBER', 10: 'OCTOBER', 11: 'NOVEMBER', 12: 'DECEMBER'}
        first = rows[0] if rows else {}
        meta = {
            'month_label': month_names.get(month, str(month)),
            'year': str(year),
            'controlling_office': first.get('controlling_office', ''),
            'scheme_label': first.get('scheme_label', ''),
            'billno': first.get('billno', ''),
            'arrear_reason': first.get('arrear_reason', ''),
            'arrear_type_label': 'Other Arrear' if at in ('I', 'OTHER ARREAR') else 'DA Arrear',
            'is_arrear': True,
        }
        return rows, meta, month, year

    # Exact 29 Earning + 30 Deduction heads matching live Yearly Salary Register.html (69 cols total)
    _YEARLY_EARN_HEADS = [
        (1, 'Basic Pay'), (2, 'Grade pay'), (3, 'ADA'), (4, 'HRA'), (5, 'Con. Alow'),
        (9, 'SP'), (57, 'Festival Allo'), (60, 'WL Ad.'), (76, 'Cycle-Alow'), (77, 'FMA'),
        (78, 'PP'), (79, 'HC Allo'), (80, 'IRF'), (81, 'GSLIS In.'), (83, 'SA'),
        (85, 'HWA'), (86, 'NPA'), (100, 'Fest Loan'), (110, 'Wel Alw'), (112, 'Veh. Charg.'),
        (113, 'E Rec.'), (117, 'Rec. (Salary)'), (119, 'Livers'), (126, 'VA (E)'), (135, 'RFA'),
        (141, 'Wash Alw'), (144, 'Sump. Alw'), (147, 'ADA ON HCA'), (148, 'SSA'),
    ]
    _YEARLY_DED_HEADS = [
        (89, 'GPF (SUB)'), (10, 'GPF (Opt)'), (27, 'GPF Adv'), (149, 'GPF Contribution'),
        (93, 'CPF (Sub)'), (125, 'CPF (Opt)'), (91, 'CPF Adv'), (114, 'CPF Contribution'),
        (107, 'NPS'), (106, 'NPS Contribution'), (15, 'GS LIS'), (14, 'LIC'), (115, 'SCLUB'),
        (33, 'Elec.'), (99, 'Co-Opt BL'), (98, 'FC'), (96, 'ECC'), (97, 'ASL'),
        (102, 'W.A.'), (121, 'EPF(NPS)'), (122, 'GIS'), (127, 'Mari Loan'), (134, 'M Loan Int'),
        (95, 'L. Fee'), (94, 'EWF'), (92, 'UF'), (145, 'HBL'), (116, 'M. Rec.'),
        (21, 'Rec'), (150, 'Corona Relief Fund'),
    ]

    @staticmethod
    def get_yearly_salary_register_html_data(filters):
        """Exact 69-column Yearly Salary Register HTML payload matching SAL_SalaryRegisterYearly_View.aspx."""
        import calendar
        fyr = safe_int(filters.get('from_year'), 0)
        tyr = safe_int(filters.get('to_year'), 0)
        fm = safe_int(filters.get('from_month'), 0, 0, 12)
        tm = safe_int(filters.get('to_month'), 0, 0, 12)
        if not (fyr and tyr and fm and tm):
            latest = DB.fetch_one("SELECT TOP 1 fk_monthId, fk_yearId FROM SAL_Salary_Master ORDER BY fk_yearId DESC, fk_monthId DESC")
            lm = int(latest['fk_monthId']) if latest else datetime.now().month
            ly = int(latest['fk_yearId']) if latest else datetime.now().year
            fyr = fyr or ly; tyr = tyr or ly; fm = fm or 1; tm = tm or lm

        where = ["(S.fk_yearId * 100 + S.fk_monthId) BETWEEN ? AND ?"]
        params = [fyr * 100 + fm, tyr * 100 + tm]
        if safe_str(filters.get('emp_code'), 30):
            where.append("E.empcode LIKE ?")
            params.append(f"%{safe_str(filters['emp_code'], 30)}%")
        if safe_str(filters.get('manual_emp_code'), 40):
            where.append("ISNULL(E.manualempcode, '') LIKE ?")
            params.append(f"%{safe_str(filters['manual_emp_code'], 40)}%")
        if safe_str(filters.get('emp_name'), 120):
            where.append("E.empname LIKE ?")
            params.append(f"%{safe_str(filters['emp_name'], 120)}%")
        if safe_str(filters.get('controlling_id'), 25):
            where.append("S.fk_controllingid = ?")
            params.append(safe_str(filters['controlling_id'], 25))
        if safe_str(filters.get('loc_id'), 25):
            where.append("S.fk_locid = ?")
            params.append(safe_str(filters['loc_id'], 25))
        if safe_str(filters.get('ddo_id'), 25):
            where.append("S.fk_ddoid = ?")
            params.append(safe_str(filters['ddo_id'], 25))
        if safe_str(filters.get('desig_id'), 25):
            where.append("S.fk_desgid = ?")
            params.append(safe_str(filters['desig_id'], 25))
        if safe_str(filters.get('dept_id'), 25):
            where.append("S.fk_deptid = ?")
            params.append(safe_str(filters['dept_id'], 25))
        if safe_str(filters.get('nature_id'), 25):
            where.append("S.fk_natureid = ?")
            params.append(safe_str(filters['nature_id'], 25))
        if safe_str(filters.get('city_id'), 25):
            where.append("S.fk_cityid = ?")
            params.append(safe_str(filters['city_id'], 25))
        if safe_str(filters.get('class_id'), 25):
            where.append("DS.fk_classId = ?")
            params.append(safe_str(filters['class_id'], 25))
        if safe_str(filters.get('fund_id'), 25):
            where.append("S.fk_fundid = ?")
            params.append(safe_str(filters['fund_id'], 25))
        if safe_int(filters.get('scheme_id'), 0) > 0:
            where.append("S.fk_anc = ?")
            params.append(safe_int(filters['scheme_id'], 0))
        pft = safe_str(filters.get('pf_type'), 5).upper()
        if pft in ('G', 'P', 'C'):
            where.append("UPPER(ISNULL(PF.PFType, '')) = ?")
            params.append(pft)
        w_sql = ' AND '.join(where)

        sal_rows = DB.fetch_all(f"""
            SELECT TOP 2500
                   S.pk_salid, S.fk_empid, S.fk_monthId, S.fk_yearId,
                   ISNULL(NULLIF(LTRIM(RTRIM(E.manualempcode)), ''), E.empcode) AS empcode,
                   ISNULL(E.empname, '') AS empname,
                   ISNULL(DS.designation, '') AS designation,
                   ISNULL(AH.HeadDescription, '') AS scheme_desc,
                   ISNULL(AH.Headcode, '') AS scheme_code,
                   CAST(ISNULL(S.EarnGross, 0) AS FLOAT) AS gross,
                   CAST(ISNULL(S.IT, 0) AS FLOAT) AS it_amt,
                   CAST(ISNULL(S.ECessCharge, 0) + ISNULL(S.CsurCharge, 0) AS FLOAT) AS ecess,
                   CAST(ISNULL(S.NetArrear, 0) AS FLOAT) AS net_arrear,
                   CAST(ISNULL(S.ElAmount, 0) AS FLOAT) AS pl_encash,
                   CAST(ISNULL(S.TotalDeductions, 0) AS FLOAT) AS tot_ded,
                   CAST(ISNULL(S.NetPay, 0) AS FLOAT) AS net_pay
            FROM SAL_Salary_Master S
            INNER JOIN SAL_Employee_Mst E ON S.fk_empid = E.pk_empid
            LEFT JOIN SAL_Designation_Mst DS ON S.fk_desgid = DS.pk_desgid
            LEFT JOIN Acct_HeadCode AH ON S.fk_anc = AH.pk_anc
            OUTER APPLY (SELECT TOP 1 PFType FROM gpf_employee_details G WHERE G.fk_empid = E.pk_empid ORDER BY G.PK_Id DESC) PF
            WHERE {w_sql}
            ORDER BY E.empcode ASC, S.fk_yearId ASC, S.fk_monthId ASC
        """, params)

        sal_ids = [r['pk_salid'] for r in sal_rows]
        hd_map = {}
        # Fetch in safe chunks of 400
        for i in range(0, len(sal_ids), 400):
            chunk = sal_ids[i:i + 400]
            ph = ','.join(['?'] * len(chunk))
            for hr in DB.fetch_all(f"SELECT fk_salid, fk_headid, CAST(SUM(ISNULL(paid_amount, 0)) AS FLOAT) AS amt FROM SAL_SalaryHead_Details WHERE fk_salid IN ({ph}) GROUP BY fk_salid, fk_headid", chunk):
                hd_map.setdefault(hr['fk_salid'], {})[int(hr['fk_headid'])] = float(hr['amt'] or 0)
            for lr in DB.fetch_all(f"SELECT fk_salid, fk_headid, CAST(SUM(ISNULL(amount, 0)) AS FLOAT) AS amt FROM SAL_SalaryLoan_Details WHERE fk_salid IN ({ph}) GROUP BY fk_salid, fk_headid", chunk):
                d = hd_map.setdefault(lr['fk_salid'], {})
                d[int(lr['fk_headid'])] = d.get(int(lr['fk_headid']), 0.0) + float(lr['amt'] or 0)
            for ir in DB.fetch_all(f"SELECT fk_salid, fk_headid, CAST(SUM(ISNULL(amount, 0)) AS FLOAT) AS amt FROM SAL_SalaryInsurance_Details WHERE fk_salid IN ({ph}) GROUP BY fk_salid, fk_headid", chunk):
                d = hd_map.setdefault(ir['fk_salid'], {})
                d[int(ir['fk_headid'])] = d.get(int(ir['fk_headid']), 0.0) + float(ir['amt'] or 0)

        month_names = {1: 'JANUARY', 2: 'FEBRUARY', 3: 'MARCH', 4: 'APRIL', 5: 'MAY', 6: 'JUNE',
                       7: 'JULY', 8: 'AUGUST', 9: 'SEPTEMBER', 10: 'OCTOBER', 11: 'NOVEMBER', 12: 'DECEMBER'}
        short_mon = {1: 'Jan', 2: 'Feb', 3: 'Mar', 4: 'Apr', 5: 'May', 6: 'Jun',
                     7: 'Jul', 8: 'Aug', 9: 'Sep', 10: 'Oct', 11: 'Nov', 12: 'Dec'}

        earn_ids = [h[0] for h in HrmsPayrollModel._YEARLY_EARN_HEADS]
        ded_ids = [h[0] for h in HrmsPayrollModel._YEARLY_DED_HEADS]
        earn_labels = [h[1] for h in HrmsPayrollModel._YEARLY_EARN_HEADS]
        ded_labels = [h[1] for h in HrmsPayrollModel._YEARLY_DED_HEADS]

        # Group rows by employee preserving order
        emp_groups = []
        emp_seen = {}
        for r in sal_rows:
            ek = r['fk_empid']
            if ek not in emp_seen:
                emp_seen[ek] = []
                emp_groups.append(emp_seen[ek])
            emp_seen[ek].append(r)

        flat_rows = []
        gt_earn = [0.0] * len(earn_ids)
        gt_ded = [0.0] * len(ded_ids)
        gt_gross = gt_it = gt_ec = gt_arr = gt_pl = gt_tded = gt_net = 0.0

        for emp_sno, grp in enumerate(emp_groups, 1):
            et_earn = [0.0] * len(earn_ids)
            et_ded = [0.0] * len(ded_ids)
            et_gross = et_it = et_ec = et_arr = et_pl = et_tded = et_net = 0.0
            for idx, r in enumerate(grp):
                hm = hd_map.get(r['pk_salid'], {})
                ev = [hm.get(hid, 0.0) for hid in earn_ids]
                dv = [hm.get(hid, 0.0) for hid in ded_ids]
                m_i = int(r['fk_monthId'] or 1)
                y_i = int(r['fk_yearId'] or fyr)
                days_in_m = float(calendar.monthrange(y_i, m_i)[1])
                gross = float(r['gross'] or 0)
                it_a = float(r['it_amt'] or 0)
                ec_a = float(r['ecess'] or 0)
                na_a = float(r['net_arrear'] or 0)
                pl_a = float(r['pl_encash'] or 0)
                td_a = float(r['tot_ded'] or 0)
                np_a = float(r['net_pay'] or 0)
                for ci, v in enumerate(ev): et_earn[ci] += v; gt_earn[ci] += v
                for ci, v in enumerate(dv): et_ded[ci] += v; gt_ded[ci] += v
                et_gross += gross; gt_gross += gross
                et_it += it_a; gt_it += it_a
                et_ec += ec_a; gt_ec += ec_a
                et_arr += na_a; gt_arr += na_a
                et_pl += pl_a; gt_pl += pl_a
                et_tded += td_a; gt_tded += td_a
                et_net += np_a; gt_net += np_a
                flat_rows.append({
                    'is_emp_total': False,
                    'show_emp': (idx == 0),
                    'emp_sno': emp_sno,
                    'empcode': r['empcode'],
                    'empname': r['empname'],
                    'designation': r['designation'],
                    'atten': days_in_m,
                    'month_name': month_names.get(m_i, str(m_i)),
                    'year': y_i,
                    'earn_vals': ev,
                    'gross': gross,
                    'ded_vals': dv,
                    'it_amt': it_a,
                    'ecess': ec_a,
                    'net_arrear': na_a,
                    'pl_encash': pl_a,
                    'tot_ded': td_a,
                    'net_pay': np_a,
                })
            flat_rows.append({
                'is_emp_total': True,
                'earn_vals': et_earn, 'gross': et_gross,
                'ded_vals': et_ded, 'it_amt': et_it, 'ecess': et_ec,
                'net_arrear': et_arr, 'pl_encash': et_pl, 'tot_ded': et_tded, 'net_pay': et_net,
            })

        rpp = max(4, min(100, safe_int(filters.get('rows_per_page'), 6)))
        pages = [flat_rows[i:i + rpp] for i in range(0, len(flat_rows), rpp)] if flat_rows else []
        last_day = calendar.monthrange(tyr, tm)[1]
        period_label = f"01 {short_mon.get(fm, fm)} {fyr} To {last_day:02d} {short_mon.get(tm, tm)} {tyr}"
        scheme_label = ''
        if safe_int(filters.get('scheme_id'), 0) > 0 and sal_rows:
            s0 = sal_rows[0]
            scheme_label = f"{s0['scheme_desc']} - {s0['scheme_code']}".strip(' -')

        grand_total = {
            'earn_vals': gt_earn, 'gross': gt_gross,
            'ded_vals': gt_ded, 'it_amt': gt_it, 'ecess': gt_ec,
            'net_arrear': gt_arr, 'pl_encash': gt_pl, 'tot_ded': gt_tded, 'net_pay': gt_net,
        } if flat_rows else None

        return {
            'pages': pages,
            'earn_labels': earn_labels,
            'ded_labels': ded_labels,
            'grand_total': grand_total,
            'period_label': period_label,
            'scheme_label': scheme_label,
            'total_rows': len(sal_rows),
            'emp_count': len(emp_groups),
            'rows_per_page': rpp,
        }

    @staticmethod
    def get_arrear_due_drawn_monthwise_data(filters):
        """Exact month-by-month Due-Drawn Difference Statement matching SAL_EmployeeArrear_DueDrawn_HtmlReport.aspx."""
        month = safe_int(filters.get('month'), 0, 0, 12)
        year = safe_int(filters.get('year'), 0, 0, 2100)
        if not (month and year):
            latest = DB.fetch_one("SELECT TOP 1 fk_monthId, fk_yearId FROM SAL_Employee_Arrear_Mst ORDER BY fk_yearId DESC, fk_monthId DESC")
            month = month or (int(latest['fk_monthId']) if latest else datetime.now().month)
            year = year or (int(latest['fk_yearId']) if latest else datetime.now().year)

        where = ["A.fk_monthId = ?", "A.fk_yearId = ?"]
        params = [month, year]
        if safe_str(filters.get('emp_code'), 30):
            ec = f"%{safe_str(filters['emp_code'], 30)}%"
            where.append("(E.empcode LIKE ? OR ISNULL(E.manualempcode,'') LIKE ?)")
            params.extend([ec, ec])
        if safe_str(filters.get('emp_name'), 120):
            where.append("E.empname LIKE ?")
            params.append(f"%{safe_str(filters['emp_name'], 120)}%")
        if safe_str(filters.get('controlling_id'), 25):
            where.append("A.fk_Controllid = ?")
            params.append(safe_str(filters['controlling_id'], 25))
        if safe_str(filters.get('fund_id'), 25):
            where.append("A.fk_fundid = ?")
            params.append(safe_str(filters['fund_id'], 25))
        if safe_str(filters.get('bill_id'), 25):
            where.append("A.fk_billid = ?")
            params.append(safe_str(filters['bill_id'], 25))
        at = safe_str(filters.get('arrear_type'), 20).upper()
        if at in ('D', 'DA ARREAR'):
            where.append("A.arreartype IN ('D', 'DA')")
        elif at in ('I', 'OTHER ARREAR'):
            where.append("A.arreartype NOT IN ('D', 'DA')")
        if str(filters.get('suppress', '')) in ('1', 'on', 'true', 'True'):
            where.append("ISNULL(A.NetPay, 0) > 0")
        w_sql = ' AND '.join(where)

        arrear_rows = DB.fetch_all(f"""
            SELECT A.pk_arrearid, A.fk_empid,
                   ISNULL(NULLIF(LTRIM(RTRIM(E.manualempcode)), ''), E.empcode) AS empcode,
                   ISNULL(E.empname, '') AS empname,
                   ISNULL(DS.designation, '') AS designation,
                   ISNULL(CO.description, '') AS controlling_office,
                   CASE WHEN ISNULL(AH.HeadDescription, '') <> '' AND ISNULL(AH.Headcode, '') <> ''
                        THEN AH.HeadDescription + ' -- ' + AH.Headcode
                        ELSE ISNULL(AH.Headcode, '') END AS scheme_label,
                   ISNULL(AR.Remarks, ISNULL(AR.Description, '')) AS arrear_reason,
                   CAST(ISNULL(A.GrossTotal, 0) AS FLOAT) AS gross,
                   CAST(ISNULL(A.IT, 0) + ISNULL(A.CsurCharge, 0) + ISNULL(A.ECessChage, 0) AS FLOAT) AS it_amt,
                   CAST(ISNULL(A.TotalDeductions, 0) AS FLOAT) AS total_ded,
                   CAST(ISNULL(A.NetPay, 0) AS FLOAT) AS net_pay
            FROM SAL_Employee_Arrear_Mst A
            INNER JOIN SAL_Employee_Mst E ON A.fk_empid = E.pk_empid
            LEFT JOIN SAL_Designation_Mst DS ON A.fk_desgid = DS.pk_desgid
            LEFT JOIN Sal_ControllingOffice_Mst CO ON A.fk_Controllid = CO.pk_Controllid
            LEFT JOIN Acct_HeadCode AH ON A.fk_anc = AH.pk_anc
            LEFT JOIN Sal_Arrear_Remarks_Mst AR ON A.arreareason = AR.Pk_Rid
            WHERE {w_sql}
            ORDER BY E.empname, A.pk_arrearid
        """, params)

        aids = [r['pk_arrearid'] for r in arrear_rows]
        dtl_by_aid = {}
        hd_by_did = {}
        if aids:
            for i in range(0, len(aids), 200):
                chunk = aids[i:i + 200]
                ph = ','.join(['?'] * len(chunk))
                drows = DB.fetch_all(f"""
                    SELECT pk_detailid, fk_arrearid, fk_monthId, fk_yearId,
                           CAST(ISNULL(GrossTotal, 0) AS FLOAT) AS gross,
                           CAST(ISNULL(IT, 0) + ISNULL(CsurCharge, 0) + ISNULL(ECessChage, 0) AS FLOAT) AS it_amt,
                           CAST(ISNULL(TotalDeductions, 0) AS FLOAT) AS total_ded,
                           CAST(ISNULL(NetPay, 0) AS FLOAT) AS net_pay
                    FROM SAL_Employee_Arrear_Details
                    WHERE fk_arrearid IN ({ph})
                    ORDER BY fk_yearId ASC, fk_monthId ASC, pk_detailid ASC
                """, chunk)
                dids = [d['pk_detailid'] for d in drows]
                for d in drows:
                    dtl_by_aid.setdefault(d['fk_arrearid'], []).append(d)
                for j in range(0, len(dids), 300):
                    dch = dids[j:j + 300]
                    dph = ','.join(['?'] * len(dch))
                    for hr in DB.fetch_all(f"""
                        SELECT fk_detailid, fk_headid,
                               CAST(SUM(ISNULL(dueamt, 0)) AS FLOAT) AS due_s,
                               CAST(SUM(ISNULL(drawnamt, 0)) AS FLOAT) AS drawn_s,
                               CAST(SUM(ISNULL(paid_amount, 0)) AS FLOAT) AS diff_s
                        FROM SAL_Employee_ArrearHead_Details
                        WHERE fk_detailid IN ({dph})
                        GROUP BY fk_detailid, fk_headid
                    """, dch):
                        hd_by_did.setdefault(hr['fk_detailid'], {})[int(hr['fk_headid'])] = hr

        mon_abbr = {1: 'JAN', 2: 'FEB', 3: 'MAR', 4: 'APR', 5: 'MAY', 6: 'JUN',
                    7: 'JUL', 8: 'AUG', 9: 'SEP', 10: 'OCT', 11: 'NOV', 12: 'DEC'}

        employees = []
        gt = [0.0] * 23
        for a in arrear_rows:
            dlist = dtl_by_aid.get(a['pk_arrearid'], [])
            m_rows = []
            et = [0.0] * 23
            for d in dlist:
                hm = hd_by_did.get(d['pk_detailid'], {})
                def _v(hid, k):
                    return float((hm.get(hid) or {}).get(k) or 0)
                due_pay = _v(1, 'due_s') + _v(2, 'due_s')
                due_ada = _v(3, 'due_s')
                due_tot = due_pay + due_ada
                dr_pay = _v(1, 'drawn_s') + _v(2, 'drawn_s')
                dr_ada = _v(3, 'drawn_s')
                dr_tot = dr_pay + dr_ada
                df_pay = _v(1, 'diff_s') + _v(2, 'diff_s')
                df_ada = _v(3, 'diff_s')
                df_rec = _v(19, 'diff_s') + _v(113, 'diff_s') + _v(117, 'diff_s')
                df_tot = float(d['gross'] or (df_pay + df_ada + df_rec))

                due_gpf = _v(89, 'due_s') + _v(10, 'due_s')
                due_cpf = _v(93, 'due_s') + _v(125, 'due_s')
                due_nps = _v(107, 'due_s')
                dr_gpf = _v(89, 'drawn_s') + _v(10, 'drawn_s')
                dr_cpf = _v(93, 'drawn_s') + _v(125, 'drawn_s')
                dr_nps = _v(107, 'drawn_s')
                df_gpf = _v(89, 'diff_s') + _v(10, 'diff_s')
                df_cpf = _v(93, 'diff_s') + _v(125, 'diff_s')
                df_nps = _v(107, 'diff_s')
                it_a = float(d['it_amt'] or 0)
                rec_a = _v(21, 'diff_s') + _v(116, 'diff_s')
                tded = float(d['total_ded'] or (df_gpf + df_cpf + df_nps + it_a + rec_a))
                npay = float(d['net_pay'] or (df_tot - tded))

                vals = [
                    due_pay, due_ada, due_tot, dr_pay, dr_ada, dr_tot,
                    df_pay, df_ada, df_rec, df_tot,
                    due_gpf, due_cpf, due_nps, dr_gpf, dr_cpf, dr_nps,
                    df_gpf, df_cpf, df_nps, it_a, rec_a, tded, npay,
                ]
                for idx_v, val in enumerate(vals):
                    et[idx_v] += val
                    gt[idx_v] += val
                mlbl = f"{mon_abbr.get(int(d['fk_monthId'] or 0), d['fk_monthId'])} - {d['fk_yearId']}"
                m_rows.append({'empname': a['empname'], 'month_label': mlbl, 'vals': vals})

            employees.append({
                'empcode': a['empcode'],
                'empname': a['empname'],
                'designation': a['designation'],
                'rows': m_rows,
                'totals': et,
            })

        first = arrear_rows[0] if arrear_rows else {}
        reason = (first.get('arrear_reason') or ('Other Arrear' if at in ('I', 'OTHER ARREAR') else 'DA Arrear')).strip()
        return {
            'controlling_office': first.get('controlling_office', ''),
            'scheme_label': first.get('scheme_label', ''),
            'arrear_reason': reason,
            'employees': employees,
            'grand_totals': gt,
            'month': month,
            'year': year,
        }

    @staticmethod
    def get_yearly_salary_statement_data(filters):
        """Exact data for live 'Salary Register Arrear Wise File.pdf' (one employee per page, US Legal Landscape)."""
        import calendar
        fyr = safe_int(filters.get('from_year'), 0)
        tyr = safe_int(filters.get('to_year'), 0)
        fm = safe_int(filters.get('from_month'), 0, 0, 12)
        tm = safe_int(filters.get('to_month'), 0, 0, 12)
        if not (fyr and tyr and fm and tm):
            latest = DB.fetch_one("SELECT TOP 1 fk_monthId, fk_yearId FROM SAL_Salary_Master ORDER BY fk_yearId DESC, fk_monthId DESC")
            lm = int(latest['fk_monthId']) if latest else datetime.now().month
            ly = int(latest['fk_yearId']) if latest else datetime.now().year
            fyr = fyr or ly; tyr = tyr or ly; fm = fm or 1; tm = tm or lm

        where = ["(S.fk_yearId * 100 + S.fk_monthId) BETWEEN ? AND ?"]
        params = [fyr * 100 + fm, tyr * 100 + tm]
        if safe_str(filters.get('emp_code'), 30):
            where.append("E.empcode LIKE ?")
            params.append(f"%{safe_str(filters['emp_code'], 30)}%")
        if safe_str(filters.get('manual_emp_code'), 40):
            where.append("ISNULL(E.manualempcode, '') LIKE ?")
            params.append(f"%{safe_str(filters['manual_emp_code'], 40)}%")
        if safe_str(filters.get('emp_name'), 120):
            where.append("E.empname LIKE ?")
            params.append(f"%{safe_str(filters['emp_name'], 120)}%")
        if safe_str(filters.get('controlling_id'), 25):
            where.append("S.fk_controllingid = ?")
            params.append(safe_str(filters['controlling_id'], 25))
        if safe_str(filters.get('loc_id'), 25):
            where.append("S.fk_locid = ?")
            params.append(safe_str(filters['loc_id'], 25))
        if safe_str(filters.get('ddo_id'), 25):
            where.append("S.fk_ddoid = ?")
            params.append(safe_str(filters['ddo_id'], 25))
        if safe_str(filters.get('desig_id'), 25):
            where.append("S.fk_desgid = ?")
            params.append(safe_str(filters['desig_id'], 25))
        if safe_str(filters.get('dept_id'), 25):
            where.append("S.fk_deptid = ?")
            params.append(safe_str(filters['dept_id'], 25))
        if safe_str(filters.get('nature_id'), 25):
            where.append("S.fk_natureid = ?")
            params.append(safe_str(filters['nature_id'], 25))
        if safe_str(filters.get('city_id'), 25):
            where.append("S.fk_cityid = ?")
            params.append(safe_str(filters['city_id'], 25))
        if safe_str(filters.get('class_id'), 25):
            where.append("DS.fk_classId = ?")
            params.append(safe_str(filters['class_id'], 25))
        if safe_str(filters.get('fund_id'), 25):
            where.append("S.fk_fundid = ?")
            params.append(safe_str(filters['fund_id'], 25))
        if safe_int(filters.get('scheme_id'), 0) > 0:
            where.append("S.fk_anc = ?")
            params.append(safe_int(filters['scheme_id'], 0))
        pft = safe_str(filters.get('pf_type'), 5).upper()
        if pft in ('G', 'P', 'C'):
            where.append("UPPER(ISNULL(PF.PFType, '')) = ?")
            params.append(pft)
        w_sql = ' AND '.join(where)

        sal_rows = DB.fetch_all(f"""
            SELECT TOP 3000
                   S.pk_salid, S.fk_empid, S.fk_monthId, S.fk_yearId,
                   ISNULL(S.stopsalary, 'N') AS stopsalary,
                   ISNULL(CAST(E.ecrpageno AS VARCHAR(30)), '') AS ecrpageno,
                   ISNULL(NULLIF(LTRIM(RTRIM(E.manualempcode)), ''), E.empcode) AS empcode,
                   ISNULL(E.empname, '') AS empname,
                   ISNULL(DS.designation, '') AS designation,
                   ISNULL(NULLIF(LTRIM(RTRIM(S.bankacno)), ''), ISNULL(E.bankaccountno, '')) AS bankacno,
                   ISNULL(E.panno, '') AS panno,
                   CASE WHEN ISNULL(AH.Headcode, '') <> '' THEN RTRIM(AH.Headcode) + '/' + ISNULL(AH.HeadDescription, '') ELSE '' END AS scheme_str,
                   CAST(ISNULL(S.EarnGross, 0) AS FLOAT) AS gross,
                   CAST(ISNULL(S.IT, 0) + ISNULL(S.CsurCharge, 0) + ISNULL(S.ECessCharge, 0) AS FLOAT) AS it_amt
            FROM SAL_Salary_Master S
            INNER JOIN SAL_Employee_Mst E ON S.fk_empid = E.pk_empid
            LEFT JOIN SAL_Designation_Mst DS ON S.fk_desgid = DS.pk_desgid
            LEFT JOIN Acct_HeadCode AH ON S.fk_anc = AH.pk_anc
            OUTER APPLY (SELECT TOP 1 PFType FROM gpf_employee_details G WHERE G.fk_empid = E.pk_empid ORDER BY G.PK_Id DESC) PF
            WHERE {w_sql}
            ORDER BY CASE WHEN TRY_CAST(E.ecrpageno AS FLOAT) IS NULL THEN 1 ELSE 0 END,
                     TRY_CAST(E.ecrpageno AS FLOAT) ASC, E.empcode ASC,
                     S.fk_yearId ASC, S.fk_monthId ASC
        """, params)

        if not sal_rows:
            return {'year_label': f"{fyr}-{tyr if tyr != fyr else fyr + 1}", 'employees': []}

        # Group salary rows by employee
        emp_order = []
        emp_meta = {}
        emp_sals = {}
        for r in sal_rows:
            eid = r['fk_empid']
            if eid not in emp_meta:
                emp_order.append(eid)
                emp_meta[eid] = r
                emp_sals[eid] = []
            emp_sals[eid].append(r)

        sal_ids = [r['pk_salid'] for r in sal_rows]
        hd_map = {}
        head_info = {}
        # Deduction heads tracked on Salary Statement (PF/NPS/GSLIS — matching live PDF!)
        stmt_ded_ids = {89, 93, 107, 15}
        for i in range(0, len(sal_ids), 300):
            chunk = sal_ids[i:i + 300]
            ph = ','.join(['?'] * len(chunk))
            for hr in DB.fetch_all(f"""
                SELECT SD.fk_salid, H.pk_headid,
                       ISNULL(NULLIF(LTRIM(RTRIM(H.shortdesc)), ''), H.description) AS hname,
                       H.headtype, ISNULL(H.displayorder, 999) AS ord,
                       CAST(SUM(ISNULL(SD.paid_amount, 0)) AS FLOAT) AS amt
                FROM SAL_SalaryHead_Details SD
                INNER JOIN SAL_Head_Mst H ON H.pk_headid = SD.fk_headid
                WHERE SD.fk_salid IN ({ph})
                  AND ISNULL(H.blocksummation, 0) = 0
                  AND ISNULL(H.SalRegShow_Flag, 'Y') = 'Y'
                GROUP BY SD.fk_salid, H.pk_headid, H.shortdesc, H.description, H.headtype, H.displayorder
            """, chunk):
                hid = int(hr['pk_headid'])
                hd_map.setdefault(hr['fk_salid'], {})[hid] = float(hr['amt'] or 0)
                head_info[hid] = (hr['headtype'], int(hr['ord']), hr['hname'])
            for ir in DB.fetch_all(f"""
                SELECT SI.fk_salid, H.pk_headid,
                       ISNULL(NULLIF(LTRIM(RTRIM(H.shortdesc)), ''), H.description) AS hname,
                       ISNULL(H.displayorder, 999) AS ord,
                       CAST(SUM(ISNULL(SI.amount, 0)) AS FLOAT) AS amt
                FROM SAL_SalaryInsurance_Details SI
                INNER JOIN SAL_Head_Mst H ON H.pk_headid = SI.fk_headid
                WHERE SI.fk_salid IN ({ph}) AND SI.fk_headid = 15 AND ISNULL(SI.amount, 0) <> 0
                GROUP BY SI.fk_salid, H.pk_headid, H.shortdesc, H.description, H.displayorder
            """, chunk):
                hid = int(ir['pk_headid'])
                hd_map.setdefault(ir['fk_salid'], {})[hid] = float(ir['amt'] or 0)
                head_info[hid] = ('D', int(ir['ord']), ir['hname'])

        # Fetch Arrears, Leave Encashment, LTC, Education Allowance, Gratuity for these employees in period
        ym_from, ym_to = fyr * 100 + fm, tyr * 100 + tm
        arrear_by_emp = {}
        le_by_emp = {}
        ltc_by_emp = {}
        edu_by_emp = {}
        grat_by_emp = {}

        for i in range(0, len(emp_order), 200):
            ech = emp_order[i:i + 200]
            eph = ','.join(['?'] * len(ech))
            # Arrears
            arows = DB.fetch_all(f"""
                SELECT A.pk_arrearid, A.fk_empid, ISNULL(A.arreartype, 'D') AS atype,
                       CAST(ISNULL(A.GrossTotal, 0) AS FLOAT) AS gross,
                       CAST(ISNULL(A.IT, 0) + ISNULL(A.CsurCharge, 0) + ISNULL(A.ECessChage, 0) AS FLOAT) AS it_amt
                FROM SAL_Employee_Arrear_Mst A
                WHERE A.fk_empid IN ({eph}) AND (A.fk_yearId * 100 + A.fk_monthId) BETWEEN ? AND ?
            """, ech + [ym_from, ym_to])
            aids = [a['pk_arrearid'] for a in arows]
            ah_map = {}
            if aids:
                aph = ','.join(['?'] * len(aids))
                for ah in DB.fetch_all(f"""
                    SELECT fk_arrearid, fk_headid, CAST(SUM(ISNULL(paid_amount, 0)) AS FLOAT) AS amt
                    FROM SAL_Employee_ArrearHead_Details
                    WHERE fk_arrearid IN ({aph})
                    GROUP BY fk_arrearid, fk_headid
                """, aids):
                    ah_map.setdefault(ah['fk_arrearid'], {})[int(ah['fk_headid'])] = float(ah['amt'] or 0)
            for a in arows:
                arrear_by_emp.setdefault(a['fk_empid'], []).append((a, ah_map.get(a['pk_arrearid'], {})))

            # Leave Encashment
            for r in DB.fetch_all(f"""
                SELECT fk_empid, CAST(SUM(ISNULL(totalamount, 0)) AS FLOAT) AS tot,
                       CAST(SUM(ISNULL(IncomeTax, 0)) AS FLOAT) AS it_amt
                FROM SAL_Leave_Encashment_Trn
                WHERE fk_empid IN ({eph}) AND (fk_yearid * 100 + fk_monthid) BETWEEN ? AND ?
                GROUP BY fk_empid
            """, ech + [ym_from, ym_to]):
                le_by_emp[r['fk_empid']] = (float(r['tot'] or 0), float(r['it_amt'] or 0))

            # LTC
            for r in DB.fetch_all(f"""
                SELECT T.fk_empid, CAST(SUM(ISNULL(T.Total, 0)) AS FLOAT) AS tot,
                       CAST(SUM(ISNULL(T.IT, 0)) AS FLOAT) AS it_amt
                FROM SAL_LTCApply_Trn T
                LEFT JOIN SAL_LTC_Bill_Mst B ON T.fk_billid = B.pk_billid
                WHERE T.fk_empid IN ({eph}) AND T.fk_billid IS NOT NULL
                  AND (COALESCE(B.fk_yearId, T.fk_yearid) * 100 + COALESCE(B.fk_monthId, T.fk_monthid)) BETWEEN ? AND ?
                GROUP BY T.fk_empid
            """, ech + [ym_from, ym_to]):
                ltc_by_emp[r['fk_empid']] = (float(r['tot'] or 0), float(r['it_amt'] or 0))

            # Education Allowance
            for r in DB.fetch_all(f"""
                SELECT ED.fk_empid,
                       CAST(SUM(ISNULL(CH.tot_amt, ISNULL(ED.amount, 0))) AS FLOAT) AS tot,
                       CAST(SUM(ISNULL(CH.it_amt, ISNULL(ED.IT, 0))) AS FLOAT) AS it_amt
                FROM sal_education_allowance_details ED
                LEFT JOIN Acct_Bill_Master BM ON BM.Pk_BillId = ED.fk_billId
                OUTER APPLY (
                    SELECT SUM(ISNULL(C.TotAmount, C.amount)) AS tot_amt, SUM(ISNULL(C.IT, 0)) AS it_amt
                    FROM SAL_education_allowance_chiled_detail C
                    WHERE C.fk_billId = ED.fk_billId AND C.fk_empid = ED.fk_empid
                ) CH
                WHERE ED.fk_empid IN ({eph})
                  AND (BM.BillDate IS NOT NULL AND (YEAR(BM.BillDate) * 100 + MONTH(BM.BillDate)) BETWEEN ? AND ?)
                GROUP BY ED.fk_empid
            """, ech + [ym_from, ym_to]):
                edu_by_emp[r['fk_empid']] = (float(r['tot'] or 0), float(r['it_amt'] or 0))

            # Gratuity
            for r in DB.fetch_all(f"""
                SELECT G.fk_empid, CAST(SUM(ISNULL(G.amount, 0)) AS FLOAT) AS tot
                FROM SAL_Gratuity_bill_dtl G
                LEFT JOIN Acct_Bill_Master BM ON BM.Pk_BillId = G.fk_BillId
                WHERE G.fk_empid IN ({eph})
                  AND (BM.BillDate IS NOT NULL AND (YEAR(BM.BillDate) * 100 + MONTH(BM.BillDate)) BETWEEN ? AND ?)
                GROUP BY G.fk_empid
            """, ech + [ym_from, ym_to]):
                grat_by_emp[r['fk_empid']] = float(r['tot'] or 0)

        mon_abbr = {1: 'JAN', 2: 'FEB', 3: 'MAR', 4: 'APR', 5: 'MAY', 6: 'JUN',
                    7: 'JUL', 8: 'AUG', 9: 'SEP', 10: 'OCT', 11: 'NOV', 12: 'DEC'}

        employees = []
        for eid in emp_order:
            meta_r = emp_meta[eid]
            slist = emp_sals[eid]
            # Collect active earning & statement-deduction heads for THIS employee
            e_set = {}
            d_set = {}
            for sr in slist:
                hm = hd_map.get(sr['pk_salid'], {})
                for hid, val in hm.items():
                    if hid not in head_info:
                        continue
                    htype, hord, hname = head_info[hid]
                    if htype == 'E' and (val != 0 or hid in (1, 3, 77)):
                        e_set[hid] = (hord, hname)
                    elif hid in stmt_ded_ids and val != 0:
                        d_set[hid] = (hord, hname)
            # Also ensure heads present in arrears appear
            for a, ahm in arrear_by_emp.get(eid, []):
                for hid, val in ahm.items():
                    if val != 0 and hid in head_info:
                        htype, hord, hname = head_info[hid]
                        if htype == 'E':
                            e_set[hid] = (hord, hname)
                        elif hid in stmt_ded_ids:
                            d_set[hid] = (hord, hname)
            if 1 not in e_set:
                e_set[1] = (1, 'Basic Pay')

            e_cols = [(hid, name) for hid, (_, name) in sorted(e_set.items(), key=lambda x: (x[1][0], x[0]))]
            d_cols = [(hid, name) for hid, (_, name) in sorted(d_set.items(), key=lambda x: (x[1][0], x[0]))]
            e_ids = [c[0] for c in e_cols]
            d_ids = [c[0] for c in d_cols]

            month_rows = []
            gt_e = [0.0] * len(e_ids)
            gt_d = [0.0] * len(d_ids)
            gt_emol_tot = 0.0
            gt_ded_tot = 0.0
            gt_it = 0.0
            nps_sum = 0.0

            for sr in slist:
                hm = hd_map.get(sr['pk_salid'], {})
                mi = int(sr['fk_monthId'] or 1)
                yi = int(sr['fk_yearId'] or fyr)
                next_m = 1 if mi == 12 else mi + 1
                next_y = yi + 1 if mi == 12 else yi
                stop_tag = ' (Stop Salary)' if str(sr['stopsalary']).upper() == 'Y' else ''
                mlbl = f"{mon_abbr[mi]} paid in {mon_abbr[next_m]}{stop_tag}-{next_y}"
                ev = [hm.get(hid, 0.0) for hid in e_ids]
                dv = [hm.get(hid, 0.0) for hid in d_ids]
                etot = sum(ev)
                dtot = sum(dv)
                it_v = float(sr['it_amt'] or 0)
                nps_sum += hm.get(107, 0.0)
                for ci, v in enumerate(ev): gt_e[ci] += v
                for ci, v in enumerate(dv): gt_d[ci] += v
                gt_emol_tot += etot; gt_ded_tot += dtot; gt_it += it_v
                month_rows.append({'label': mlbl, 'ev': ev, 'etot': etot, 'dv': dv, 'dtot': dtot, 'it': it_v})

            # Group arrears by type (DA Arrear vs Other Arrear)
            arr_groups = {}
            for a, ahm in arrear_by_emp.get(eid, []):
                albl = 'Arrear (DA Arrear)' if str(a['atype']).upper() in ('D', 'DA') else 'Arrear (Other Arrear)'
                ag = arr_groups.setdefault(albl, {'ev': [0.0]*len(e_ids), 'dv': [0.0]*len(d_ids), 'it': 0.0})
                for ci, hid in enumerate(e_ids): ag['ev'][ci] += ahm.get(hid, 0.0)
                for ci, hid in enumerate(d_ids): ag['dv'][ci] += ahm.get(hid, 0.0)
                ag['it'] += float(a['it_amt'] or 0)
                nps_sum += ahm.get(107, 0.0)
            arrear_rows = []
            for albl, ag in arr_groups.items():
                etot = sum(ag['ev']); dtot = sum(ag['dv']); it_v = ag['it']
                for ci, v in enumerate(ag['ev']): gt_e[ci] += v
                for ci, v in enumerate(ag['dv']): gt_d[ci] += v
                gt_emol_tot += etot; gt_ded_tot += dtot; gt_it += it_v
                arrear_rows.append({'label': albl, 'ev': ag['ev'], 'etot': etot, 'dv': ag['dv'], 'dtot': dtot, 'it': it_v})

            le_tot, le_it = le_by_emp.get(eid, (0.0, 0.0))
            ltc_tot, ltc_it = ltc_by_emp.get(eid, (0.0, 0.0))
            edu_tot, edu_it = edu_by_emp.get(eid, (0.0, 0.0))
            grat_tot = grat_by_emp.get(eid, 0.0)

            # Live rules observed on pages 1-6:
            # - Leave Encashment adds to Emoluments TOTAL & ITAX
            # - Education Allowance & Gratuity add to Basic Pay (col 0) & Emoluments TOTAL & ITAX
            # - LTC adds to Emoluments TOTAL & ITAX
            # - NPS Contribution row equals sum of NPS (head 107) and adds to Emoluments TOTAL
            if le_tot or le_it:
                gt_emol_tot += le_tot; gt_it += le_it
            if ltc_tot or ltc_it:
                gt_emol_tot += ltc_tot; gt_it += ltc_it
            if edu_tot or edu_it:
                gt_e[0] += edu_tot; gt_emol_tot += edu_tot; gt_it += edu_it
            if grat_tot:
                gt_e[0] += grat_tot; gt_emol_tot += grat_tot
            gt_emol_tot += nps_sum

            ecr_str = str(meta_r['ecrpageno'] or '').strip()
            name_disp = f"{ecr_str},{meta_r['empcode']}/{meta_r['empname']}" if ecr_str else f"{meta_r['empcode']}/{meta_r['empname']}"

            employees.append({
                'name_disp': name_disp,
                'designation': meta_r['designation'],
                'bankacno': meta_r['bankacno'],
                'panno': meta_r['panno'],
                'scheme_str': meta_r['scheme_str'],
                'e_cols': e_cols,
                'd_cols': d_cols,
                'month_rows': month_rows,
                'arrear_rows': arrear_rows,
                'leave_encashment': (le_tot, le_it),
                'ltc': (ltc_tot, ltc_it),
                'edu_allowance': (edu_tot, edu_it),
                'gratuity': grat_tot,
                'nps_contrib': nps_sum,
                'gt_e': gt_e,
                'gt_emol_tot': gt_emol_tot,
                'gt_d': gt_d,
                'gt_ded_tot': gt_ded_tot,
                'gt_it': gt_it,
            })

        year_label = f"{fyr}-{tyr if tyr != fyr else fyr + 1}"
        return {'year_label': year_label, 'employees': employees}

    @staticmethod
    def get_quarterly_it_statement_data(filters):
        """Exact TDS Statement data matching live SAL_IT_Statement_View.aspx (Quarterly IT Statement.html)."""
        import calendar
        fyr = safe_int(filters.get('from_year'), 0)
        tyr = safe_int(filters.get('to_year'), 0)
        fm = safe_int(filters.get('from_month'), 0, 0, 12)
        tm = safe_int(filters.get('to_month'), 0, 0, 12)
        if not (fyr and tyr and fm and tm):
            latest = DB.fetch_one("SELECT TOP 1 fk_monthId, fk_yearId FROM SAL_Salary_Master ORDER BY fk_yearId DESC, fk_monthId DESC")
            lm = int(latest['fk_monthId']) if latest else datetime.now().month
            ly = int(latest['fk_yearId']) if latest else datetime.now().year
            fyr = fyr or ly; tyr = tyr or ly; fm = fm or 1; tm = tm or lm

        where = ["(S.fk_yearId * 100 + S.fk_monthId) BETWEEN ? AND ?"]
        params = [fyr * 100 + fm, tyr * 100 + tm]
        if safe_str(filters.get('emp_code'), 30):
            where.append("E.empcode LIKE ?")
            params.append(f"%{safe_str(filters['emp_code'], 30)}%")
        if safe_str(filters.get('manual_emp_code'), 40):
            where.append("ISNULL(E.manualempcode, '') LIKE ?")
            params.append(f"%{safe_str(filters['manual_emp_code'], 40)}%")
        if safe_str(filters.get('emp_name'), 120):
            where.append("E.empname LIKE ?")
            params.append(f"%{safe_str(filters['emp_name'], 120)}%")
        if safe_str(filters.get('controlling_id'), 25):
            where.append("S.fk_controllingid = ?")
            params.append(safe_str(filters['controlling_id'], 25))
        if safe_str(filters.get('loc_id'), 25):
            where.append("S.fk_locid = ?")
            params.append(safe_str(filters['loc_id'], 25))
        if safe_str(filters.get('ddo_id'), 25):
            where.append("S.fk_ddoid = ?")
            params.append(safe_str(filters['ddo_id'], 25))
        if safe_str(filters.get('desig_id'), 25):
            where.append("S.fk_desgid = ?")
            params.append(safe_str(filters['desig_id'], 25))
        if safe_str(filters.get('dept_id'), 25):
            where.append("S.fk_deptid = ?")
            params.append(safe_str(filters['dept_id'], 25))
        if safe_str(filters.get('fund_id'), 25):
            where.append("S.fk_fundid = ?")
            params.append(safe_str(filters['fund_id'], 25))
        if safe_int(filters.get('scheme_id'), 0) > 0:
            where.append("S.fk_anc = ?")
            params.append(safe_int(filters['scheme_id'], 0))
        w_sql = ' AND '.join(where)

        raw = DB.fetch_all(f"""
            SELECT S.fk_empid, S.fk_monthId, S.fk_yearId,
                   ISNULL(NULLIF(LTRIM(RTRIM(E.manualempcode)), ''), E.empcode) AS empcode,
                   ISNULL(E.empname, '') AS empname,
                   ISNULL(DS.designation, '') AS designation,
                   ISNULL(E.panno, '') AS panno,
                   ISNULL(AH.HeadDescription, '') AS scheme_desc,
                   ISNULL(AH.Headcode, '') AS scheme_code,
                   ISNULL(DDO.Description, '') AS ddo_name,
                   CAST(ISNULL(S.IT, 0) + ISNULL(S.CsurCharge, 0) + ISNULL(S.ECessCharge, 0) AS FLOAT) AS it_amt
            FROM SAL_Salary_Master S
            INNER JOIN SAL_Employee_Mst E ON S.fk_empid = E.pk_empid
            LEFT JOIN SAL_Designation_Mst DS ON S.fk_desgid = DS.pk_desgid
            LEFT JOIN Acct_HeadCode AH ON S.fk_anc = AH.pk_anc
            LEFT JOIN DDO_Mst DDO ON S.fk_ddoid = DDO.pk_ddoid
            WHERE {w_sql}
            ORDER BY CASE WHEN TRY_CAST(E.ecrpageno AS FLOAT) IS NULL THEN 1 ELSE 0 END,
                     TRY_CAST(E.ecrpageno AS FLOAT) DESC, E.empname, S.fk_yearId, S.fk_monthId
        """, params)

        short_mon = {1: 'Jan', 2: 'Feb', 3: 'Mar', 4: 'Apr', 5: 'May', 6: 'Jun',
                     7: 'Jul', 8: 'Aug', 9: 'Sep', 10: 'Oct', 11: 'Nov', 12: 'Dec'}
        ym_cols_set = set()
        emp_map = {}
        emp_order = []
        for r in raw:
            eid = r['fk_empid']
            if eid not in emp_map:
                emp_order.append(eid)
                emp_map[eid] = {
                    'emp_disp': f"{r['empcode']},{r['empname']} ({r['designation']})",
                    'panno': r['panno'],
                    'by_ym': {},
                    'total': 0.0,
                }
            ym = (int(r['fk_yearId'] or 0), int(r['fk_monthId'] or 0))
            it_v = float(r['it_amt'] or 0)
            if it_v > 0:
                ym_cols_set.add(ym)
                emp_map[eid]['by_ym'][ym] = emp_map[eid]['by_ym'].get(ym, 0.0) + it_v
                emp_map[eid]['total'] += it_v

        ym_cols = sorted(ym_cols_set)
        col_labels = [(ym, f"{short_mon.get(ym[1], ym[1])}-{ym[0]}") for ym in ym_cols]
        col_totals = {ym: 0.0 for ym in ym_cols}
        grand_total = 0.0
        rows_out = []
        for eid in emp_order:
            em = emp_map[eid]
            if ym_cols and em['total'] <= 0:
                continue
            for ym in ym_cols:
                col_totals[ym] += em['by_ym'].get(ym, 0.0)
            grand_total += em['total']
            rows_out.append(em)

        last_day = calendar.monthrange(tyr, tm)[1]
        period_str = f"01 {short_mon.get(fm, fm)} {fyr}   To   {last_day:02d} {short_mon.get(tm, tm)} {tyr}"
        scheme_str = ''
        if safe_int(filters.get('scheme_id'), 0) > 0 and raw:
            scheme_str = f"{raw[0]['scheme_code']} - {raw[0]['scheme_desc']}".strip(' -')
        ddo_name = raw[0]['ddo_name'] if raw else ''
        return {
            'period_str': period_str,
            'scheme_str': scheme_str,
            'ddo_name': ddo_name,
            'col_labels': col_labels,
            'rows': rows_out,
            'col_totals': col_totals,
            'grand_total': grand_total,
        }
