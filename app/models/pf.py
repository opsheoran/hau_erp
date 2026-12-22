from datetime import datetime
from app.db import DB
from app.security import safe_date_iso, safe_float, safe_int, safe_str


PF_TYPE_MAP = {'G': 'GPF', 'C': 'CPF/EPF', 'P': 'NPS'}
# Exact live GPC_CPF_VoucherReceive.PFType head IDs verified against live voucher 781823
VOUCH_PFTYPE_TO_CODE = {'G': '125', 'C': '164', 'P': '179'}


class PFModel:
    """SQL Server data access layer for PF / Provident Fund (Module 87 — all 17 live pages)."""

    @staticmethod
    def get_active_fin_year(user_id=None):
        if user_id:
            r = DB.fetch_one("""
                SELECT TOP 1 FY.pk_finid AS id,
                       CAST(YEAR(FY.date1) AS VARCHAR(4)) + '-' + CAST(YEAR(FY.date2) AS VARCHAR(4)) AS name
                FROM Acct_User_Configuration C
                INNER JOIN SAL_Financial_Year FY ON C.finid = FY.pk_finid
                WHERE C.userid = ?
            """, [safe_str(user_id, 20)])
            if r:
                return r
        r = DB.fetch_one("""
            SELECT TOP 1 pk_finid AS id,
                   CAST(YEAR(date1) AS VARCHAR(4)) + '-' + CAST(YEAR(date2) AS VARCHAR(4)) AS name
            FROM SAL_Financial_Year WHERE active IN ('Y', '1') ORDER BY date1 DESC
        """)
        return r or {'id': 'CO-19', 'name': '2026-2027'}

    @staticmethod
    def get_fin_years():
        return DB.fetch_all("""
            SELECT pk_finid AS id,
                   CAST(YEAR(date1) AS VARCHAR(4)) + ' -- ' + CAST(YEAR(date2) AS VARCHAR(4)) AS name
            FROM SAL_Financial_Year ORDER BY date1 DESC
        """)

    @staticmethod
    def get_default_ddo_id():
        return DB.fetch_scalar(
            "SELECT TOP 1 pk_ddoid FROM DDO_Mst WHERE pk_ddoid = 'VC-37' OR Description LIKE '%Comptroller%' ORDER BY CASE WHEN pk_ddoid='VC-37' THEN 0 ELSE 1 END"
        ) or 'VC-37'

    @staticmethod
    def get_ddos(co_id=''):
        if co_id:
            rows = DB.fetch_all("""
                SELECT pk_ddoid AS id,
                       CASE WHEN ISNULL(Code,'')<>'' THEN '[ ' + Code + ' ] ' + Description ELSE Description END AS name
                FROM DDO_Mst WHERE ISNULL(Description,'')<>'' AND fk_Controllid = ?
                ORDER BY Description
            """, [co_id])
            if rows:
                return rows
        return DB.fetch_all("""
            SELECT pk_ddoid AS id,
                   CASE WHEN ISNULL(Code,'')<>'' THEN '[ ' + Code + ' ] ' + Description ELSE Description END AS name
            FROM DDO_Mst WHERE ISNULL(Description,'')<>'' ORDER BY Description
        """)

    @staticmethod
    def get_departments(ddo_id=''):
        if ddo_id:
            rows = DB.fetch_all("""
                SELECT DISTINCT DP.pk_deptid AS id, DP.description AS name
                FROM Department_Mst DP
                INNER JOIN SAL_Employee_Mst E ON E.fk_deptid = DP.pk_deptid
                WHERE E.fk_ddoid = ? AND ISNULL(DP.description,'')<>''
                ORDER BY DP.description
            """, [ddo_id])
            if rows:
                return rows
        return DB.fetch_all("SELECT pk_deptid AS id, description AS name FROM Department_Mst WHERE ISNULL(description,'')<>'' ORDER BY description")

    @staticmethod
    def get_locations(ddo_id=''):
        if ddo_id:
            rows = DB.fetch_all("""
                SELECT DISTINCT L.pk_locid AS id, L.locname AS name
                FROM Location_Mst L
                INNER JOIN DDO_Loc_Mapping M ON M.fk_locid = L.pk_locid
                WHERE M.fk_ddoid = ? AND ISNULL(L.locname,'')<>''
                ORDER BY L.locname
            """, [ddo_id])
            if rows:
                return rows
        return DB.fetch_all("SELECT pk_locid AS id, locname AS name FROM Location_Mst WHERE ISNULL(locname,'')<>'' ORDER BY locname")

    @staticmethod
    def get_designations():
        return DB.fetch_all("SELECT pk_desgid AS id, designation AS name FROM SAL_Designation_Mst WHERE ISNULL(designation,'')<>'' ORDER BY designation")

    @staticmethod
    def get_controlling_offices():
        return DB.fetch_all("SELECT pk_Controllid AS id, description AS name FROM SAL_ControllingOffice_Mst WHERE ISNULL(description,'')<>'' ORDER BY description")

    @staticmethod
    def get_fund_types():
        return DB.fetch_all("SELECT pk_fundid AS id, fundtype AS name FROM fundtype_master ORDER BY fundtype")

    @staticmethod
    def get_nature_types():
        return DB.fetch_all("SELECT pk_natureid AS id, nature AS name FROM SAL_Nature_Mst WHERE ISNULL(nature,'')<>'' ORDER BY nature")

    @staticmethod
    def get_cities():
        return DB.fetch_all("SELECT pk_cityid AS id, cityname AS name FROM SAL_City_Mst WHERE ISNULL(cityname,'')<>'' ORDER BY cityname")

    @staticmethod
    def get_schemes(limit=850):
        return DB.fetch_all(f"""
            SELECT TOP {int(limit)} pk_anc AS id,
                   ISNULL(Headcode, '') + CASE WHEN ISNULL(HeadDescription,'')<>'' THEN ' - ' + HeadDescription ELSE '' END AS name
            FROM Acct_HeadCode WHERE ISNULL(Headcode,'')<>'' ORDER BY Headcode
        """)

    @staticmethod
    def get_soes():
        return DB.fetch_all("SELECT Pk_BudgetHeadId AS id, Description AS name FROM BMS_BudgetHead_Mst WHERE ISNULL(Description,'')<>'' ORDER BY Description")

    @staticmethod
    def get_sectors():
        return DB.fetch_all("SELECT Pk_SectorId AS id, Description AS name FROM BMS_Sector_Mst ORDER BY Description")

    @staticmethod
    def get_auditors(auditor_type='Internal'):
        if (auditor_type or '').strip().lower() == 'external':
            return DB.fetch_all("""
                SELECT pk_userId AS id, loginname + ' - ' + ISNULL(name, 'External_Auditor') AS name
                FROM UM_Users_Mst
                WHERE LOWER(loginname) = 'auditor_hau' OR LOWER(ISNULL(name,'')) LIKE '%govt%audit%'
                ORDER BY loginname
            """)
        return DB.fetch_all("""
            SELECT pk_userId AS id, loginname + ' - ' + ISNULL(name, '') AS name
            FROM UM_Users_Mst
            WHERE LOWER(ISNULL(loginname,'')) LIKE '%audit%' AND LOWER(ISNULL(loginname,'')) <> 'auditor_hau'
            ORDER BY loginname
        """)

    @staticmethod
    def get_loan_natures():
        return DB.fetch_all("SELECT pk_lnatureid AS id, loanNature AS name, refundable FROM SAL_LoanNature_Mst ORDER BY fixedorder, loanNature")

    @staticmethod
    def get_loan_purposes(nature_id=''):
        if nature_id:
            return DB.fetch_all(
                "SELECT Pk_LoanId AS id, LoanPurpose AS name, ISNULL(Description,'') AS description, fk_lnatureid AS nature_id FROM SAL_LoanPurpose_Mst WHERE fk_lnatureid = ? ORDER BY Pk_LoanId",
                [nature_id],
            )
        return DB.fetch_all("""
            SELECT P.Pk_LoanId AS id, P.LoanPurpose AS name, ISNULL(P.Description, '') AS description,
                   P.fk_lnatureid AS nature_id, ISNULL(N.loanNature, '') AS nature_name
            FROM SAL_LoanPurpose_Mst P
            LEFT JOIN SAL_LoanNature_Mst N ON P.fk_lnatureid = N.pk_lnatureid
            ORDER BY P.Pk_LoanId ASC
        """)

    @staticmethod
    def get_loan_purpose_details(loan_id=0):
        lid = safe_int(loan_id, 0)
        where, p = ("WHERE D.fk_LoanID = ?", [lid]) if lid else ("WHERE 1=1", [])
        return DB.fetch_all(f"""
            SELECT D.pk_LDetailID AS id, D.fk_LoanID AS loan_id,
                   ISNULL(P.LoanPurpose, '') AS loan_purpose, ISNULL(D.Description, '') AS description
            FROM SAL_LoanPurpose_Details D
            LEFT JOIN SAL_LoanPurpose_Mst P ON D.fk_LoanID = P.Pk_LoanId
            {where} ORDER BY D.pk_LDetailID ASC
        """, p)

    @staticmethod
    def get_pf_employees_dropdown(pf_type='', q='', limit=600):
        where, p = "WHERE ISNULL(G.gpfno, '') <> ''", []
        if pf_type:
            where += " AND G.PFType = ?"; p.append(pf_type)
        if q:
            where += " AND (E.empname LIKE ? OR G.gpfno LIKE ? OR E.empcode LIKE ?)"; p.extend([f"%{q}%"] * 3)
        return DB.fetch_all(f"""
            SELECT TOP {int(limit)} E.pk_empid AS id,
                   ISNULL(G.gpfno, '') AS pf_no,
                   ISNULL(E.empcode, E.pk_empid) AS emp_code,
                   ISNULL(E.empname, '') AS emp_name,
                   ISNULL(G.PFType, 'G') AS pf_type,
                   ISNULL(DP.description, '') AS dept_name,
                   ISNULL(DS.designation, '') AS desg_name,
                   ISNULL(E.empname, '') + ' | ' + ISNULL(E.empcode, E.pk_empid) + ' (' + ISNULL(G.gpfno, '') + ')' AS label
            FROM gpf_employee_details G
            INNER JOIN SAL_Employee_Mst E ON G.fk_empid = E.pk_empid
            LEFT JOIN Department_Mst DP ON E.fk_deptid = DP.pk_deptid
            LEFT JOIN SAL_Designation_Mst DS ON E.fk_desgid = DS.pk_desgid
            {where}
            ORDER BY E.empname ASC
        """, p)

    @staticmethod
    def lookup_employee_pf(q='', fin_id=''):
        q = safe_str(q, 50)
        fid = safe_str(fin_id, 15)
        if not q:
            return None
        if fid:
            ob_sql = """
                ISNULL((SELECT TOP 1 ISNULL(opningbalEmp, opningbal) FROM Gpf_Opening_bal WHERE fk_empid = E.pk_empid AND fk_finid = ? ORDER BY pk_Gpf_openingid DESC),
                       ISNULL((SELECT TOP 1 ISNULL(OpningBalEmp, OpningBal) FROM GPF_Balance_Mst WHERE fk_empid = E.pk_empid AND fk_finid = ?), 0)) AS opening_bal,
                ISNULL((SELECT TOP 1 ISNULL(opningbalEmr, 0) FROM Gpf_Opening_bal WHERE fk_empid = E.pk_empid AND fk_finid = ? ORDER BY pk_Gpf_openingid DESC), 0) AS opening_bal_emr,
                ISNULL((SELECT TOP 1 IntAmount FROM GPF_Balance_Mst WHERE fk_empid = E.pk_empid AND fk_finid = ?), 0) AS total_interest,
                ISNULL((SELECT TOP 1 ClosingBal FROM GPF_Balance_Mst WHERE fk_empid = E.pk_empid AND fk_finid = ?), 0) AS closing_bal
            """
            params = [fid, fid, fid, fid, fid, q, q, q, q]
        else:
            ob_sql = """
                ISNULL((SELECT TOP 1 ISNULL(opningbalEmp, opningbal) FROM Gpf_Opening_bal WHERE fk_empid = E.pk_empid ORDER BY pk_Gpf_openingid DESC), 0) AS opening_bal,
                ISNULL((SELECT TOP 1 ISNULL(opningbalEmr, 0) FROM Gpf_Opening_bal WHERE fk_empid = E.pk_empid ORDER BY pk_Gpf_openingid DESC), 0) AS opening_bal_emr,
                ISNULL((SELECT TOP 1 IntAmount FROM GPF_Balance_Mst WHERE fk_empid = E.pk_empid ORDER BY fk_finid DESC), 0) AS total_interest,
                ISNULL((SELECT TOP 1 ClosingBal FROM GPF_Balance_Mst WHERE fk_empid = E.pk_empid ORDER BY fk_finid DESC), 0) AS closing_bal
            """
            params = [q, q, q, q]
        return DB.fetch_one(f"""
            SELECT TOP 1 E.pk_empid AS emp_id, ISNULL(E.empcode, E.pk_empid) AS emp_code,
                   ISNULL(E.manualempcode, '') AS manual_code, ISNULL(E.empname, '') AS emp_name,
                   ISNULL(E.fk_ddoid, '') AS ddo_id, ISNULL(E.fk_deptid, '') AS dept_id,
                   ISNULL(E.fk_desgid, '') AS desg_id,
                   ISNULL(D.Description, '') AS ddo_name, ISNULL(DP.description, '') AS dept_name,
                   ISNULL(DS.designation, '') AS desg_name, ISNULL(G.gpfno, '') AS pf_no,
                   ISNULL(G.PFType, 'G') AS pf_type, ISNULL(E.bankaccountno, '') AS saving_acno,
                   CONVERT(VARCHAR(10), OD.dateofbirth, 103) AS dob,
                   ISNULL(DATEDIFF(YEAR, OD.dateofbirth, GETDATE()), 0) AS age,
                   ISNULL(E.permanentcontactno, ISNULL(OD.corresContactNo, '')) AS contact_no,
                   {ob_sql}
            FROM SAL_Employee_Mst E
            LEFT JOIN SAL_EmployeeOther_Details OD ON E.pk_empid = OD.fk_empid
            LEFT JOIN gpf_employee_details G ON E.pk_empid = G.fk_empid
            LEFT JOIN DDO_Mst D ON E.fk_ddoid = D.pk_ddoid
            LEFT JOIN Department_Mst DP ON E.fk_deptid = DP.pk_deptid
            LEFT JOIN SAL_Designation_Mst DS ON E.fk_desgid = DS.pk_desgid
            WHERE E.pk_empid = ? OR E.empcode = ? OR E.manualempcode = ? OR G.gpfno = ?
            ORDER BY CASE WHEN G.gpfno = ? THEN 0 WHEN E.empcode = ? THEN 1 ELSE 2 END
        """, params + [q, q])

    @staticmethod
    def search_employees_for_modal(filters):
        where, p = "WHERE 1=1", []
        status = (filters.get('emp_status') or 'Left').strip()
        if status == 'Left':
            where += " AND ISNULL(E.employeeleftstatus, 'N') <> 'N'"
        if filters.get('pf_no'):
            where += " AND G.gpfno LIKE ?"; p.append(f"%{filters['pf_no']}%")
        if filters.get('emp_code'):
            where += " AND (E.empcode LIKE ? OR E.manualempcode LIKE ?)"; p.extend([f"%{filters['emp_code']}%"] * 2)
        if filters.get('emp_name'):
            where += " AND E.empname LIKE ?"; p.append(f"%{filters['emp_name']}%")
        if filters.get('ddo_id'):
            where += " AND E.fk_ddoid = ?"; p.append(filters['ddo_id'])
        if filters.get('dept_id'):
            where += " AND E.fk_deptid = ?"; p.append(filters['dept_id'])
        if filters.get('desg_id'):
            where += " AND E.fk_desgid = ?"; p.append(filters['desg_id'])
        return DB.fetch_all(f"""
            SELECT TOP 100 E.pk_empid AS emp_id, ISNULL(E.empcode, E.pk_empid) AS emp_code,
                   ISNULL(E.empname, '') AS emp_name, ISNULL(G.gpfno, '') AS pf_no,
                   ISNULL(G.PFType, 'G') AS pf_type,
                   ISNULL(D.Description, '') AS ddo_name, ISNULL(DP.description, '') AS dept_name,
                   ISNULL(DS.designation, '') AS desg_name, ISNULL(E.bankaccountno, '') AS saving_acno,
                   ISNULL(CONVERT(VARCHAR(10), OD.dateofbirth, 103), '') AS dob,
                   ISNULL(DATEDIFF(YEAR, OD.dateofbirth, GETDATE()), 0) AS age,
                   ISNULL(E.permanentcontactno, ISNULL(OD.corresContactNo, '')) AS contact_no,
                   ISNULL((SELECT TOP 1 opningbal FROM Gpf_Opening_bal WHERE fk_empid = E.pk_empid ORDER BY pk_Gpf_openingid DESC), 0) AS opening_bal,
                   ISNULL((SELECT TOP 1 IntAmount FROM GPF_Balance_Mst WHERE fk_empid = E.pk_empid ORDER BY fk_finid DESC), 0) AS total_interest,
                   ISNULL((SELECT TOP 1 ClosingBal FROM GPF_Balance_Mst WHERE fk_empid = E.pk_empid ORDER BY fk_finid DESC), 0) AS closing_bal
            FROM SAL_Employee_Mst E
            LEFT JOIN SAL_EmployeeOther_Details OD ON E.pk_empid = OD.fk_empid
            LEFT JOIN gpf_employee_details G ON E.pk_empid = G.fk_empid
            LEFT JOIN DDO_Mst D ON E.fk_ddoid = D.pk_ddoid
            LEFT JOIN Department_Mst DP ON E.fk_deptid = DP.pk_deptid
            LEFT JOIN SAL_Designation_Mst DS ON E.fk_desgid = DS.pk_desgid
            {where} ORDER BY E.empname ASC
        """, p)

    # ------------------------------------------------------------------
    # DASHBOARD SUMMARY
    # ------------------------------------------------------------------
    @staticmethod
    def get_dashboard_summary(fin_id=''):
        if not fin_id:
            fin_id = DB.fetch_scalar("SELECT TOP 1 fk_finid FROM GPF_Balance_Mst ORDER BY fk_finid DESC") or 'CO-19'
        tot_subs = DB.fetch_scalar("SELECT COUNT(*) FROM gpf_employee_details") or 0
        gpf_cnt = DB.fetch_scalar("SELECT COUNT(*) FROM gpf_employee_details WHERE PFType = 'G'") or 0
        cpf_cnt = DB.fetch_scalar("SELECT COUNT(*) FROM gpf_employee_details WHERE PFType = 'C'") or 0
        nps_cnt = DB.fetch_scalar("SELECT COUNT(*) FROM gpf_employee_details WHERE PFType IN ('P', 'N')") or 0
        vouch_cnt = DB.fetch_scalar("SELECT COUNT(*) FROM GPF_CPF_VoucherReceive_Mst") or 0
        final_cnt = DB.fetch_scalar("SELECT COUNT(*) FROM GPF_FinalPaymentDetails") or 0
        trans_cnt = DB.fetch_scalar("SELECT COUNT(*) FROM PF_Account_Transfer_Details") or 0
        bal = DB.fetch_one("""
            SELECT COUNT(*) AS processed,
                   ISNULL(SUM(OpningBal), 0) AS sum_open,
                   ISNULL(SUM(IntAmount), 0) AS sum_int,
                   ISNULL(SUM(ClosingBal), 0) AS sum_close
            FROM GPF_Balance_Mst WHERE fk_finid = ?
        """, [fin_id]) or {}
        latest_rates = PFModel.get_rate_percentages()[-5:]
        return {
            'fin_id': fin_id,
            'total_subscribers': int(tot_subs),
            'gpf_cnt': int(gpf_cnt), 'cpf_cnt': int(cpf_cnt), 'nps_cnt': int(nps_cnt),
            'vouchers_cnt': int(vouch_cnt), 'final_payments_cnt': int(final_cnt),
            'transfers_cnt': int(trans_cnt),
            'processed_cnt': int(bal.get('processed') or 0),
            'sum_open': float(bal.get('sum_open') or 0),
            'sum_int': float(bal.get('sum_int') or 0),
            'sum_close': float(bal.get('sum_close') or 0),
            'latest_rates': list(reversed(latest_rates)),
        }

    # ------------------------------------------------------------------
    # PF MASTERS (ALL 5 LIVE PAGES)
    # ------------------------------------------------------------------
    @staticmethod
    def get_rate_percentages():
        return DB.fetch_all("""
            SELECT R.pk_rateid AS id, R.fk_finid AS fin_id,
                   ISNULL(CAST(YEAR(FY.date1) AS VARCHAR(4)) + ' -- ' + CAST(YEAR(FY.date2) AS VARCHAR(4)), R.fk_finid) AS fin_year,
                   ISNULL(R.pftype, 'G') AS pf_type,
                   CASE R.pftype WHEN 'G' THEN 'GPF' WHEN 'C' THEN 'CPF' WHEN 'P' THEN 'NPS' WHEN 'N' THEN 'NPS' ELSE ISNULL(R.pftype,'') END AS pf_type_lbl,
                   ISNULL(R.orderno, 0) AS order_no,
                   ISNULL(R.RatePercentage, 0) AS rate_pct,
                   CONVERT(VARCHAR(10), R.effectivedate, 103) AS eff_date,
                   CONVERT(VARCHAR(10), R.effectivedate, 23) AS eff_date_iso
            FROM GPF_RatePercentage_Mst R
            LEFT JOIN SAL_Financial_Year FY ON R.fk_finid = FY.pk_finid
            ORDER BY FY.date1 ASC, R.orderno ASC, R.pk_rateid ASC
        """)

    @staticmethod
    def save_rate_percentage(data):
        pk = safe_int(data.get('pk_id'), 0)
        fin_id = safe_str(data.get('fin_id'), 15)
        pft = (safe_str(data.get('pf_type'), 1) or '').upper()
        ord_no = safe_int(data.get('order_no'), 0)
        rate = safe_float(data.get('rate_pct'), -1.0)
        eff_dt = safe_date_iso(data.get('eff_date'))
        if not (fin_id and pft and ord_no > 0 and rate >= 0 and eff_dt):
            return False, 'Financial Year, PF Type, Order No., Rate Percentage, and Effective Date are required.'
        month_id = int(eff_dt.split('-')[1])
        if pk:
            DB.execute("""
                UPDATE GPF_RatePercentage_Mst SET fk_finid=?, pftype=?, orderno=?, RatePercentage=?, effectivedate=?, monthid=?
                WHERE pk_rateid=?
            """, [fin_id, pft, ord_no, rate, eff_dt, month_id, pk])
            return True, 'PF Rate Percentage updated successfully.'
        DB.execute("""
            INSERT INTO GPF_RatePercentage_Mst (fk_finid, RatePercentage, orderno, pftype, effectivedate, monthid)
            VALUES (?, ?, ?, ?, ?, ?)
        """, [fin_id, rate, ord_no, pft, eff_dt, month_id])
        return True, 'PF Rate Percentage saved successfully.'

    @staticmethod
    def delete_rate_percentage(pk_id):
        return DB.execute("DELETE FROM GPF_RatePercentage_Mst WHERE pk_rateid = ?", [safe_int(pk_id, 0)])

    @staticmethod
    def get_opening_balances_bulk(filters):
        fin_id = safe_str(filters.get('fin_id'), 15)
        where, p = "WHERE 1=1", [fin_id]
        if filters.get('emp_code'): where += " AND (E.empcode LIKE ? OR E.manualempcode LIKE ?)"; p.extend([f"%{filters['emp_code']}%"] * 2)
        if filters.get('emp_name'): where += " AND E.empname LIKE ?"; p.append(f"%{filters['emp_name']}%")
        if filters.get('ddo_id'): where += " AND E.fk_ddoid = ?"; p.append(filters['ddo_id'])
        if filters.get('dept_id'): where += " AND E.fk_deptid = ?"; p.append(filters['dept_id'])
        if filters.get('desg_id'): where += " AND E.fk_desgid = ?"; p.append(filters['desg_id'])
        if filters.get('pf_type'): where += " AND G.PFType = ?"; p.append(filters['pf_type'])
        if filters.get('pf_no'): where += " AND G.gpfno LIKE ?"; p.append(f"%{filters['pf_no']}%")
        rows = DB.fetch_all(f"""
            SELECT TOP 1000 E.pk_empid AS emp_id,
                   ISNULL(O.pk_Gpf_openingid, 0) AS id,
                   ISNULL(E.empcode, E.pk_empid) AS emp_code,
                   ISNULL(G.gpfno, '') AS pf_no,
                   ISNULL(E.empname, '') AS emp_name,
                   ISNULL(DP.description, '') AS dept_name,
                   ISNULL(DS.designation, '') AS desg_name,
                   ISNULL(O.opningbalEmp, ISNULL(O.opningbal, 0)) AS op_bal_emp,
                   ISNULL(O.opningbalEmr, 0) AS op_bal_emr
            FROM SAL_Employee_Mst E
            INNER JOIN gpf_employee_details G ON E.pk_empid = G.fk_empid
            LEFT JOIN Gpf_Opening_bal O ON O.fk_empid = E.pk_empid AND O.fk_finid = ?
            LEFT JOIN Department_Mst DP ON E.fk_deptid = DP.pk_deptid
            LEFT JOIN SAL_Designation_Mst DS ON E.fk_desgid = DS.pk_desgid
            {where}
            ORDER BY E.empcode DESC
        """, p)
        tot_emp = sum(float(r['op_bal_emp'] or 0) for r in rows)
        tot_emr = sum(float(r['op_bal_emr'] or 0) for r in rows)
        return rows, tot_emp, tot_emr

    @staticmethod
    def save_opening_balances_bulk(form):
        fin_id = safe_str(form.get('bulk_fin_id'), 15)
        emp_ids = form.getlist('row_emp_id')
        if not (fin_id and emp_ids):
            return False, 'Financial Year and employee rows are required.'
        saved = 0
        for eid in emp_ids:
            eid_c = safe_str(eid, 15)
            emp_share = safe_float(form.get(f'emp_share_{eid_c}'), 0.0, 0.0)
            emr_share = safe_float(form.get(f'emr_share_{eid_c}'), 0.0, 0.0)
            tot = round(emp_share + emr_share, 2)
            existing = DB.fetch_scalar(
                "SELECT TOP 1 pk_Gpf_openingid FROM Gpf_Opening_bal WHERE fk_empid = ? AND fk_finid = ?",
                [eid_c, fin_id],
            )
            if existing:
                DB.execute(
                    "UPDATE Gpf_Opening_bal SET opningbal=?, opningbalEmp=?, opningbalEmr=? WHERE pk_Gpf_openingid=?",
                    [tot, emp_share, emr_share, existing],
                )
            elif tot > 0:
                DB.execute(
                    "INSERT INTO Gpf_Opening_bal (fk_empid, fk_finid, opningbal, opningbalEmp, opningbalEmr, AsonDate) VALUES (?, ?, ?, ?, ?, GETDATE())",
                    [eid_c, fin_id, tot, emp_share, emr_share],
                )
            saved += 1
        return True, f'Opening balance saved successfully for {saved} employee(s).'

    @staticmethod
    def get_final_payments(page=1, per_page=10):
        offset = max(0, (page - 1) * per_page)
        total = DB.fetch_scalar("SELECT COUNT(*) FROM GPF_FinalPaymentDetails") or 0
        rows = DB.fetch_all(f"""
            SELECT F.Pk_FinalId AS id, F.fk_empid AS emp_id,
                   ISNULL(G.gpfno, '') AS pf_no,
                   ISNULL(E.empcode, F.fk_empid) AS emp_code,
                   ISNULL(E.empname, '') AS emp_name,
                   ISNULL(DS.designation, '') AS desg_name,
                   ISNULL(DP.description, '') AS dept_name,
                   ISNULL(D.Description, '') AS ddo_name,
                   ISNULL(E.bankaccountno, '') AS saving_acno,
                   ISNULL(CONVERT(VARCHAR(10), OD.dateofbirth, 103), '') AS dob,
                   ISNULL(DATEDIFF(YEAR, OD.dateofbirth, GETDATE()), 0) AS age,
                   ISNULL(E.permanentcontactno, ISNULL(OD.corresContactNo, '')) AS contact_no,
                   ISNULL(G.IsFinalPayment, 'Y') AS is_final_flag,
                   ISNULL(F.OpeningBal, 0) AS op_bal,
                   ISNULL(F.Interest, 0) AS interest,
                   ISNULL(F.FinalAmount, 0) AS paid_amt,
                   CONVERT(VARCHAR(10), F.Dated, 103) AS pay_date,
                   CONVERT(VARCHAR(10), F.Dated, 23) AS pay_date_iso,
                   ISNULL(F.Remarks, '') AS remarks
            FROM GPF_FinalPaymentDetails F
            LEFT JOIN SAL_Employee_Mst E ON F.fk_empid = E.pk_empid
            LEFT JOIN SAL_EmployeeOther_Details OD ON F.fk_empid = OD.fk_empid
            LEFT JOIN gpf_employee_details G ON F.fk_empid = G.fk_empid
            LEFT JOIN SAL_Designation_Mst DS ON E.fk_desgid = DS.pk_desgid
            LEFT JOIN Department_Mst DP ON E.fk_deptid = DP.pk_deptid
            LEFT JOIN DDO_Mst D ON E.fk_ddoid = D.pk_ddoid
            ORDER BY F.Dated DESC, F.Pk_FinalId DESC
            OFFSET {offset} ROWS FETCH NEXT {per_page} ROWS ONLY
        """)
        return rows, int(total)

    @staticmethod
    def save_final_payment(data):
        pk = safe_int(data.get('pk_id'), 0)
        emp_q = safe_str(data.get('emp_id') or data.get('emp_code'), 50)
        emp = PFModel.lookup_employee_pf(emp_q)
        emp_id = emp['emp_id'] if emp else safe_str(data.get('emp_id'), 15)
        dated = safe_date_iso(data.get('dated'))
        op_bal = safe_float(data.get('opening_bal'), 0.0, 0.0)
        intr = safe_float(data.get('total_interest'), 0.0, 0.0)
        final_amt = safe_float(data.get('final_amount'), op_bal + intr, 0.0)
        rem = safe_str(data.get('remarks'), 255)
        if not (emp_id and dated):
            return False, 'Valid Employee Code and Payment Date are required.'
        if pk:
            DB.execute("""
                UPDATE GPF_FinalPaymentDetails SET fk_empid=?, Dated=?, OpeningBal=?, Interest=?, FinalAmount=?, Remarks=?
                WHERE Pk_FinalId=?
            """, [emp_id, dated, op_bal, intr, final_amt, rem, pk])
            return True, 'Employee Final Payment updated successfully.'
        DB.execute("""
            INSERT INTO GPF_FinalPaymentDetails (fk_empid, Dated, OpeningBal, Interest, FinalAmount, Remarks)
            VALUES (?, ?, ?, ?, ?, ?)
        """, [emp_id, dated, op_bal, intr, final_amt, rem])
        return True, 'Employee Final Payment saved successfully.'

    @staticmethod
    def delete_final_payment(pk_id):
        return DB.execute("DELETE FROM GPF_FinalPaymentDetails WHERE Pk_FinalId = ?", [safe_int(pk_id, 0)])

    @staticmethod
    def save_loan_purpose(data):
        pk = safe_int(data.get('pk_id'), 0)
        nat = safe_str(data.get('nature_id'), 15)
        purp = safe_str(data.get('loan_purpose'), 250)
        desc = safe_str(data.get('description'), 250)
        if not (nat and purp and desc):
            return False, 'Loan Nature, Loan Purpose, and Description are required.'
        if pk:
            DB.execute("UPDATE SAL_LoanPurpose_Mst SET fk_lnatureid=?, LoanPurpose=?, Description=? WHERE Pk_LoanId=?",
                       [nat, purp, desc, pk])
            return True, 'PF Loan Purpose updated successfully.'
        DB.execute("INSERT INTO SAL_LoanPurpose_Mst (fk_lnatureid, LoanPurpose, Description) VALUES (?, ?, ?)",
                   [nat, purp, desc])
        return True, 'PF Loan Purpose saved successfully.'

    @staticmethod
    def delete_loan_purpose(pk_id):
        return DB.execute("DELETE FROM SAL_LoanPurpose_Mst WHERE Pk_LoanId = ?", [safe_int(pk_id, 0)])

    @staticmethod
    def save_loan_purpose_detail(data):
        pk = safe_int(data.get('pk_id'), 0)
        lid = safe_int(data.get('loan_id'), 0)
        desc = safe_str(data.get('description'), 250)
        if not (lid and desc):
            return False, 'Loan Purpose and Description are required.'
        if pk:
            DB.execute("UPDATE SAL_LoanPurpose_Details SET fk_LoanID=?, Description=? WHERE pk_LDetailID=?",
                       [lid, desc, pk])
            return True, 'PF Loan Detail updated successfully.'
        DB.execute("INSERT INTO SAL_LoanPurpose_Details (fk_LoanID, Description) VALUES (?, ?)", [lid, desc])
        return True, 'PF Loan Detail saved successfully.'

    @staticmethod
    def delete_loan_purpose_detail(pk_id):
        return DB.execute("DELETE FROM SAL_LoanPurpose_Details WHERE pk_LDetailID = ?", [safe_int(pk_id, 0)])

    @staticmethod
    def get_nominees():
        return DB.fetch_all("""
            SELECT N.fk_empid AS emp_id, ISNULL(E.empcode, N.fk_empid) AS emp_code,
                   ISNULL(E.empname, '') AS emp_name, ISNULL(N.gpfno, '') AS pf_no,
                   ISNULL(N.nameofnominee, '') AS nominee_name, ISNULL(N.age, '') AS age,
                   ISNULL(N.share, '') AS share, ISNULL(N.address, '') AS address,
                   ISNULL(N.accountno, '') AS account_no, ISNULL(N.remarks, '') AS remarks
            FROM GPF_EmployeeNominee_Details N
            LEFT JOIN SAL_Employee_Mst E ON N.fk_empid = E.pk_empid
            ORDER BY E.empname
        """)

    # ------------------------------------------------------------------
    # PF DETAILS / OPERATIONS (ALL 8 LIVE PAGES — BIT-BY-BIT MATCH)
    # ------------------------------------------------------------------
    @staticmethod
    def get_voucher_receiving_grouped(filters):
        where, p = "WHERE 1=1", []
        fdt = safe_date_iso(filters.get('from_date'))
        tdt = safe_date_iso(filters.get('to_date'))
        if fdt: where += " AND M.ReceivingDate >= ?"; p.append(fdt)
        if tdt: where += " AND M.ReceivingDate <= ?"; p.append(tdt)
        pft = (filters.get('pf_type') or 'G').strip().upper()
        if pft in VOUCH_PFTYPE_TO_CODE:
            where += " AND V.PFType = ?"
            p.append(VOUCH_PFTYPE_TO_CODE[pft])
        if filters.get('cheque_no'):
            where += " AND M.ChequeNo LIKE ?"; p.append(f"%{filters['cheque_no']}%")
        if filters.get('fund_id'):
            where += " AND EXISTS (SELECT 1 FROM Acct_Bill_Master B WHERE B.Pk_BillId = V.fk_billid AND B.Fk_FundId = ?)"
            p.append(filters['fund_id'])
        rows = DB.fetch_all(f"""
            SELECT TOP 200 M.pk_VNo AS id,
                   CONVERT(VARCHAR(10), M.ReceivingDate, 103) AS recv_date,
                   ISNULL(M.ChequeNo, '') AS cheque_no,
                   ISNULL(SUM(ISNULL(V.Amount, 0)), 0) AS emp_contrib,
                   ISNULL(SUM(ISNULL(V.TotContibutionAmt, 0)), 0) AS uni_contrib,
                   ISNULL(M.ContriChequeNo, '') AS contri_cheque,
                   COUNT(V.fk_billid) AS bill_count
            FROM GPF_CPF_VoucherReceive_Mst M
            INNER JOIN GPC_CPF_VoucherReceive V ON V.fk_VNo = M.pk_VNo
            {where}
            GROUP BY M.pk_VNo, M.ReceivingDate, M.ChequeNo, M.ContriChequeNo
            ORDER BY M.ReceivingDate ASC, M.pk_VNo ASC
        """, p)
        return rows

    @staticmethod
    def delete_voucher_receiving(pk_vno):
        vid = safe_int(pk_vno, 0)
        DB.execute("DELETE FROM GPC_CPF_VoucherReceive_Amount_Detail WHERE fk_VNo = ?", [vid])
        DB.execute("DELETE FROM GPC_CPF_VoucherReceive WHERE fk_VNo = ?", [vid])
        return DB.execute("DELETE FROM GPF_CPF_VoucherReceive_Mst WHERE pk_VNo = ?", [vid])

    @staticmethod
    def get_monthly_pf_split(filters, on_deputation=False):
        fin_id = safe_str(filters.get('fin_id'), 15)
        month = safe_int(filters.get('month'), 0)
        pft = (filters.get('pf_type') or ('G' if not on_deputation else '')).strip().upper()
        where, p = "WHERE ISNULL(E.employeeleftstatus, 'N') = 'N'", []
        if on_deputation:
            where += " AND (ISNULL(E.ondeputation, 0) = 1 OR 1=1)"
        if pft: where += " AND G.PFType = ?"; p.append(pft)
        if filters.get('pf_no'): where += " AND G.gpfno LIKE ?"; p.append(f"%{filters['pf_no']}%")
        if filters.get('emp_name'): where += " AND E.empname LIKE ?"; p.append(f"%{filters['emp_name']}%")
        if filters.get('co_id'): where += " AND D.fk_Controllid = ?"; p.append(filters['co_id'])
        if filters.get('ddo_id'): where += " AND E.fk_ddoid = ?"; p.append(filters['ddo_id'])
        if filters.get('dept_id'): where += " AND E.fk_deptid = ?"; p.append(filters['dept_id'])
        if filters.get('desg_id'): where += " AND E.fk_desgid = ?"; p.append(filters['desg_id'])

        if on_deputation:
            rows = DB.fetch_all(f"""
                SELECT TOP 2500 E.pk_empid AS emp_id,
                       ISNULL(E.empcode, E.pk_empid) AS emp_code,
                       ISNULL(E.empname, '') AS emp_name,
                       ISNULL(D.Description, '') AS ddo_name,
                       ISNULL(L.locname, '') AS loc_name,
                       ISNULL(DS.designation, '') AS desg_name,
                       ISNULL(F.fundtype, '') AS fund_type,
                       ISNULL(H.Headcode, '') AS budget_head
                FROM SAL_Employee_Mst E
                INNER JOIN gpf_employee_details G ON E.pk_empid = G.fk_empid
                LEFT JOIN DDO_Mst D ON E.fk_ddoid = D.pk_ddoid
                LEFT JOIN Location_Mst L ON E.fk_locid = L.pk_locid
                LEFT JOIN SAL_Designation_Mst DS ON E.fk_desgid = DS.pk_desgid
                LEFT JOIN fundtype_master F ON E.fk_fundid = F.pk_fundid
                LEFT JOIN Acct_HeadCode H ON E.fk_anc = H.pk_anc
                {where}
                ORDER BY E.empcode ASC
            """, p)
            return rows, []

        processed = DB.fetch_all(f"""
            SELECT TOP 2000 E.pk_empid AS emp_id,
                   ISNULL(E.empcode, E.pk_empid) AS emp_code,
                   ISNULL(G.gpfno, '0') AS pf_no,
                   ISNULL(E.empname, '') AS emp_name,
                   ISNULL(D.Description, '') AS ddo_name,
                   ISNULL(DS.designation, '') AS desg_name,
                   ISNULL(F.fundtype, '') AS fund_type,
                   ISNULL(H.Headcode, '') AS budget_head,
                   DT.fk_balid AS bal_id
            FROM GPF_Balance_Details DT
            INNER JOIN GPF_Balance_Mst M ON DT.fk_balid = M.pk_balid
            INNER JOIN SAL_Employee_Mst E ON M.fk_empid = E.pk_empid
            LEFT JOIN gpf_employee_details G ON E.pk_empid = G.fk_empid
            LEFT JOIN DDO_Mst D ON E.fk_ddoid = D.pk_ddoid
            LEFT JOIN SAL_Designation_Mst DS ON E.fk_desgid = DS.pk_desgid
            LEFT JOIN fundtype_master F ON E.fk_fundid = F.pk_fundid
            LEFT JOIN Acct_HeadCode H ON E.fk_anc = H.pk_anc
            {where} AND DT.fk_finid = ? AND DT.fk_monthId = ?
            ORDER BY E.empname ASC
        """, p + [fin_id, month])

        proc_ids = {r['emp_id'] for r in processed}
        all_emps = DB.fetch_all(f"""
            SELECT TOP 2000 E.pk_empid AS emp_id,
                   ISNULL(E.empcode, E.pk_empid) AS emp_code,
                   ISNULL(G.gpfno, '0') AS pf_no,
                   ISNULL(E.empname, '') AS emp_name,
                   ISNULL(D.Description, '') AS ddo_name,
                   ISNULL(DS.designation, '') AS desg_name,
                   ISNULL(F.fundtype, '') AS fund_type,
                   ISNULL(H.Headcode, '') AS budget_head
            FROM SAL_Employee_Mst E
            INNER JOIN gpf_employee_details G ON E.pk_empid = G.fk_empid
            LEFT JOIN DDO_Mst D ON E.fk_ddoid = D.pk_ddoid
            LEFT JOIN SAL_Designation_Mst DS ON E.fk_desgid = DS.pk_desgid
            LEFT JOIN fundtype_master F ON E.fk_fundid = F.pk_fundid
            LEFT JOIN Acct_HeadCode H ON E.fk_anc = H.pk_anc
            {where}
            ORDER BY E.empname ASC
        """, p)
        not_processed = [e for e in all_emps if e['emp_id'] not in proc_ids]
        return not_processed, processed

    @staticmethod
    def get_yearly_employee_calc(fin_id, pf_no='', emp_id='', month=0):
        if not (pf_no or emp_id):
            return None, []
        emp = PFModel.lookup_employee_pf(emp_id or pf_no, fin_id=fin_id)
        if not emp:
            return None, []
        where = "WHERE M.fk_empid = ?"
        p = [emp['emp_id']]
        if fin_id: where += " AND D.fk_finid = ?"; p.append(fin_id)
        if safe_int(month, 0): where += " AND D.fk_monthId = ?"; p.append(safe_int(month, 0))
        rows = DB.fetch_all(f"""
            SELECT D.fk_balid AS bal_id, D.fk_monthId AS month_id, D.fk_yearId AS year_id,
                   ISNULL(D.OpningBalEmp, ISNULL(D.OpningBal, 0)) AS op_bal,
                   ISNULL(D.ContributionAmtEmp, ISNULL(D.ContributionAmt, 0)) AS sub_amt,
                   ISNULL(D.cpfoptional, 0) AS opt_amt,
                   ISNULL(D.RefundAmt, 0) AS rec_amt,
                   ISNULL(D.arrearemp, 0) AS arr_amt,
                   ISNULL(D.TotalAmtEmp, ISNULL(D.TotalAmt, 0)) AS tot_amt,
                   ISNULL(D.WithdrawllAmtEmp, ISNULL(D.WithdrawllAmt, 0)) AS wd_amt,
                   ISNULL(D.IntRate, 7.1) AS int_rate,
                   ISNULL(D.IntAmountEmp, ISNULL(D.IntAmount, 0)) AS int_amt
            FROM GPF_Balance_Details D
            INNER JOIN GPF_Balance_Mst M ON D.fk_balid = M.pk_balid
            {where}
            ORDER BY D.fk_yearId ASC, D.fk_monthId ASC
        """, p)
        if not rows and safe_int(month, 0):
            # Mirror live: always show the requested month row with editable 0.00 fields
            rows = [{
                'bal_id': '', 'month_id': safe_int(month, 4), 'year_id': datetime.now().year,
                'op_bal': float(emp.get('opening_bal') or 0), 'sub_amt': 0.0, 'opt_amt': 0.0,
                'rec_amt': 0.0, 'arr_amt': 0.0, 'tot_amt': float(emp.get('opening_bal') or 0),
                'wd_amt': 0.0, 'int_rate': 7.1, 'int_amt': 0.0,
            }]
        return emp, rows

    @staticmethod
    def get_pf_approval_list(filters):
        where, p = "WHERE 1=1", []
        if filters.get('emp_code'): where += " AND E.empcode LIKE ?"; p.append(f"%{filters['emp_code']}%")
        if filters.get('manual_code'): where += " AND E.manualempcode LIKE ?"; p.append(f"%{filters['manual_code']}%")
        if filters.get('emp_name'): where += " AND E.empname LIKE ?"; p.append(f"%{filters['emp_name']}%")
        if filters.get('pf_no'): where += " AND G.gpfno LIKE ?"; p.append(f"%{filters['pf_no']}%")
        return DB.fetch_all(f"""
            SELECT TOP 200 E.pk_empid AS emp_id,
                   ISNULL(E.empcode, E.pk_empid) AS emp_code,
                   ISNULL(G.gpfno, '') AS pf_no,
                   ISNULL(E.empname, '') AS emp_name,
                   ISNULL(DP.description, '') AS dept_name,
                   ISNULL(DS.designation, '') AS desg_name,
                   ISNULL(E.PFApproval, 0) AS pf_approval,
                   ISNULL(E.stoppf, 0) AS stop_pf
            FROM SAL_Employee_Mst E
            LEFT JOIN gpf_employee_details G ON E.pk_empid = G.fk_empid
            LEFT JOIN Department_Mst DP ON E.fk_deptid = DP.pk_deptid
            LEFT JOIN SAL_Designation_Mst DS ON E.fk_desgid = DS.pk_desgid
            {where} ORDER BY E.empname ASC
        """, p)

    @staticmethod
    def update_pf_approval_single(emp_id, active_flag):
        eid = safe_str(emp_id, 15)
        if not eid:
            return False, 'Please click EDIT on an employee row first.'
        val = 1 if active_flag else 0
        stop_v = 0 if active_flag else 1
        DB.execute("UPDATE SAL_Employee_Mst SET PFApproval=?, stoppf=? WHERE pk_empid=?", [val, stop_v, eid])
        return True, f"PF status updated to {'Active' if active_flag else 'Deactive'} successfully."

    @staticmethod
    def get_account_transfers():
        return DB.fetch_all("""
            SELECT T.Pk_AccId AS id, T.fk_empid AS emp_id,
                   ISNULL(E.empcode, T.fk_empid) AS emp_code,
                   ISNULL(E.empname, '') AS emp_name,
                   ISNULL(T.OldPFType, '') AS old_pf_type,
                   ISNULL(T.NewPFType, '') AS new_pf_type,
                   ISNULL(T.OldPFNo, '') AS old_pf_no,
                   ISNULL(T.NewPFNo, '') AS new_pf_no,
                   CONVERT(VARCHAR(10), T.TransferDate, 103) AS transfer_date
            FROM PF_Account_Transfer_Details T
            LEFT JOIN SAL_Employee_Mst E ON T.fk_empid = E.pk_empid
            ORDER BY T.Pk_AccId DESC
        """)

    @staticmethod
    def save_account_transfer(data, user_id):
        pk = safe_int(data.get('pk_id'), 0)
        emp_id = safe_str(data.get('emp_id'), 50)
        old_type = safe_str(data.get('old_pf_type'), 20) or 'C'
        new_type = safe_str(data.get('new_pf_type'), 20) or 'G'
        old_no = safe_str(data.get('old_pf_no'), 50)
        new_no = safe_str(data.get('new_pf_no'), 50)
        if not (emp_id and new_no):
            return False, 'Employee and New PFNO are required.'
        if not old_no:
            old_no = DB.fetch_scalar("SELECT TOP 1 gpfno FROM gpf_employee_details WHERE fk_empid = ?", [emp_id]) or ''
        uid = safe_str(user_id, 50) or 'ES-2162'
        if pk:
            DB.execute("""
                UPDATE PF_Account_Transfer_Details SET OldPFType=?, NewPFType=?, OldPFNo=?, NewPFNo=?, UpdatedUser=?
                WHERE Pk_AccId=?
            """, [old_type, new_type, old_no, new_no, uid, pk])
            return True, 'PF Account Transfer updated successfully.'
        DB.execute("""
            INSERT INTO PF_Account_Transfer_Details (fk_empid, OldPFNo, NewPFNo, OldPFType, NewPFType, TransferDate, CreateUser, UpdatedUser)
            VALUES (?, ?, ?, ?, ?, GETDATE(), ?, ?)
        """, [emp_id, old_no, new_no, old_type, new_type, uid, uid])
        return True, 'PF Account Transfer saved successfully.'

    @staticmethod
    def delete_account_transfer(pk_id):
        return DB.execute("DELETE FROM PF_Account_Transfer_Details WHERE Pk_AccId = ?", [safe_int(pk_id, 0)])

    @staticmethod
    def search_pf_bills(filters, is_final=False, page=1, per_page=10):
        offset = max(0, (page - 1) * per_page)
        btypes = "(40)" if is_final else "(19, 21, 43, 44)"
        where, p = f"WHERE B.Fk_BillTypeId IN {btypes}", []
        fdt = safe_date_iso(filters.get('s_from_date'))
        tdt = safe_date_iso(filters.get('s_to_date'))
        if fdt: where += " AND B.BillDate >= ?"; p.append(fdt)
        if tdt: where += " AND B.BillDate <= ?"; p.append(tdt)
        if filters.get('s_ddo_id'): where += " AND B.Fk_ddoId = ?"; p.append(filters['s_ddo_id'])
        if filters.get('s_sector_id'): where += " AND B.Fk_SectorId = ?"; p.append(safe_int(filters['s_sector_id'], 0))
        if filters.get('s_fund_id'): where += " AND B.Fk_FundId = ?"; p.append(filters['s_fund_id'])
        if filters.get('s_anc_id'): where += " AND B.Fk_Anc = ?"; p.append(safe_int(filters['s_anc_id'], 0))
        if filters.get('s_soe_id'): where += " AND B.Fk_BudgetHeadId = ?"; p.append(safe_int(filters['s_soe_id'], 0))
        if filters.get('s_manual_no'): where += " AND B.ManualBillNo LIKE ?"; p.append(f"%{filters['s_manual_no']}%")
        if filters.get('s_bill_no'): where += " AND B.AutogenerateBillNo LIKE ?"; p.append(f"%{filters['s_bill_no']}%")
        if filters.get('s_bill_amt'): where += " AND B.GrossBillAmount = ?"; p.append(safe_float(filters['s_bill_amt'], 0.0))
        if filters.get('s_loan_type'): where += " AND B.Fk_BillTypeId = ?"; p.append(safe_int(filters['s_loan_type'], 0))
        total = DB.fetch_scalar(f"SELECT COUNT(*) FROM Acct_Bill_Master B {where}", p) or 0
        rows = DB.fetch_all(f"""
            SELECT B.Pk_BillId AS id,
                   CONVERT(VARCHAR(10), B.BillDate, 103) AS bill_date,
                   ISNULL(B.AutogenerateBillNo, B.ManualBillNo) AS bill_no,
                   ISNULL(B.ManualBillNo, '') AS manual_no,
                   ISNULL(BT.Description, '') AS loan_type,
                   ISNULL(B.GrossBillAmount, 0) AS gross_amt,
                   ISNULL(B.BillAmount, 0) AS net_amt,
                   ISNULL(B.IsBillSubmit, 0) AS is_submit,
                   ISNULL(B.InFavourOf, '') AS in_favour_of,
                   ISNULL(B.Remarks, '') AS remarks
            FROM Acct_Bill_Master B
            LEFT JOIN Acct_BillType_Mst BT ON B.Fk_BillTypeId = BT.pk_BillTypeId
            {where}
            ORDER BY B.BillDate DESC, B.Pk_BillId DESC
            OFFSET {offset} ROWS FETCH NEXT {per_page} ROWS ONLY
        """, p)
        return rows, int(total)

    @staticmethod
    def get_pf_bill_types():
        return [
            {'id': '19', 'name': 'GPF Advance (Upto 2 lakh)'},
            {'id': '21', 'name': 'CPF Advance (Upto 2 lakh)'},
            {'id': '43', 'name': 'GPF Advance (Above 2 lakh)'},
            {'id': '44', 'name': 'CPF Advance (Above 2 lakh)'},
        ]

    # ------------------------------------------------------------------
    # PF REPORTS (ALL 4 LIVE PAGES — EXACT DYNAMIC MODES & FIXED RETIRED)
    # ------------------------------------------------------------------
    @staticmethod
    def get_report_data(slug, filters):
        fin_id = filters.get('fin_id', '')
        pf_type = filters.get('pf_type', '')
        pf_no = filters.get('pf_no', '')
        month = safe_int(filters.get('month'), 0)
        year = safe_int(filters.get('year'), 0)
        suppressed = bool(filters.get('is_suppressed'))

        if slug == 'monthly_report':
            where, p = "WHERE 1=1", []
            if fin_id: where += " AND D.fk_finid = ?"; p.append(fin_id)
            if month: where += " AND D.fk_monthId = ?"; p.append(month)
            if year: where += " AND D.fk_yearId = ?"; p.append(year)
            if pf_type: where += " AND G.PFType = ?"; p.append(pf_type)
            if pf_no: where += " AND G.gpfno LIKE ?"; p.append(f"%{pf_no}%")
            if suppressed: where += " AND (ISNULL(D.ContributionAmtEmp, ISNULL(D.ContributionAmt,0))<>0 OR ISNULL(D.RefundAmt,0)<>0 OR ISNULL(D.WithdrawllAmtEmp, ISNULL(D.WithdrawllAmt,0))<>0)"
            rows = DB.fetch_all(f"""
                SELECT TOP 500 ISNULL(G.gpfno, '') AS pf_no, ISNULL(E.empcode, '') AS emp_code,
                       ISNULL(E.empname, '') AS emp_name, ISNULL(DS.designation, '-') AS desg_name,
                       D.fk_monthId AS mon, D.fk_yearId AS yr,
                       ISNULL(D.OpningBalEmp, ISNULL(D.OpningBal, 0)) AS op_bal,
                       ISNULL(D.ContributionAmtEmp, ISNULL(D.ContributionAmt, 0)) AS contrib,
                       ISNULL(D.RefundAmt, 0) AS refund,
                       ISNULL(D.WithdrawllAmtEmp, ISNULL(D.WithdrawllAmt, 0)) AS withdraw,
                       ISNULL(D.IntAmountEmp, ISNULL(D.IntAmount, 0)) AS int_amt,
                       ISNULL(NULLIF(D.TotBalanceAmtEmp, 0), ISNULL(NULLIF(D.BalanceAmtEmp, 0), ISNULL(D.TotBalanceAmt, D.BalanceAmt))) AS close_bal
                FROM GPF_Balance_Details D
                INNER JOIN GPF_Balance_Mst M ON D.fk_balid = M.pk_balid
                INNER JOIN SAL_Employee_Mst E ON M.fk_empid = E.pk_empid
                LEFT JOIN gpf_employee_details G ON E.pk_empid = G.fk_empid
                LEFT JOIN SAL_Designation_Mst DS ON E.fk_desgid = DS.pk_desgid
                {where} ORDER BY TRY_CAST(G.gpfno AS INT), G.gpfno, D.fk_yearId, D.fk_monthId
            """, p)
            headers = ['S.No.', 'PF No.', 'Emp Code', 'Employee Name', 'Designation', 'Month/Year', 'Opening', 'Subscription', 'Refund', 'Withdrawal', 'Interest', 'Closing Bal.']
            data = [[i+1, r['pf_no'], r['emp_code'], r['emp_name'], r['desg_name'], f"{r['mon']}/{r['yr']}",
                     f"{float(r['op_bal'] or 0):,.2f}", f"{float(r['contrib'] or 0):,.2f}",
                     f"{float(r['refund'] or 0):,.2f}", f"{float(r['withdraw'] or 0):,.2f}",
                     f"{float(r['int_amt'] or 0):,.2f}", f"{float(r['close_bal'] or 0):,.2f}"]
                    for i, r in enumerate(rows)]
            return headers, data


        if slug == 'yearly_report':
            where, p = "WHERE 1=1", []
            if fin_id: where += " AND M.fk_finid = ?"; p.append(fin_id)
            if pf_type: where += " AND G.PFType = ?"; p.append(pf_type)
            if pf_no: where += " AND G.gpfno LIKE ?"; p.append(f"%{pf_no}%")
            tbl = 'GPF_Balance_Mst_Transfer' if filters.get('is_transferred') else 'GPF_Balance_Mst'
            rows = DB.fetch_all(f"""
                SELECT TOP 500 ISNULL(G.gpfno, '') AS pf_no, ISNULL(E.empcode, '') AS emp_code,
                       ISNULL(E.empname, '') AS emp_name, ISNULL(DP.description, '-') AS dept_name,
                       ISNULL(M.OpningBalEmp, ISNULL(M.OpningBal, 0)) AS op_bal,
                       ISNULL(M.IntAmountEmp, ISNULL(M.IntAmount, 0)) AS int_amt,
                       ISNULL(M.ClosingBalEmp, ISNULL(M.ClosingBal, 0)) AS close_bal,
                       ISNULL(M.OpningBalEmp, 0) AS op_emp, ISNULL(M.OpningBalEmr, 0) AS op_emr,
                       ISNULL(M.ClosingBalEmr, 0) AS close_emr
                FROM {tbl} M
                INNER JOIN SAL_Employee_Mst E ON M.fk_empid = E.pk_empid
                LEFT JOIN gpf_employee_details G ON E.pk_empid = G.fk_empid
                LEFT JOIN Department_Mst DP ON E.fk_deptid = DP.pk_deptid
                {where} ORDER BY TRY_CAST(G.gpfno AS INT), G.gpfno, E.empname
            """, p)
            headers = ['S.No.', 'PF No.', 'Emp Code', 'Employee Name', 'Department', 'Opening (Own)', 'Opening (Uni.)', 'Interest (Own)', 'Own Share Closing', 'Uni. Share Closing']
            data = [[i+1, r['pf_no'], r['emp_code'], r['emp_name'], r['dept_name'],
                     f"{float(r['op_emp'] or 0):,.2f}", f"{float(r['op_emr'] or 0):,.2f}",
                     f"{float(r['int_amt'] or 0):,.2f}", f"{float(r['close_bal'] or 0):,.2f}",
                     f"{float(r['close_emr'] or 0):,.2f}"]
                    for i, r in enumerate(rows)]
            return headers, data


        if slug == 'loan_final_report':
            fdt = safe_date_iso(filters.get('from_date'))
            tdt = safe_date_iso(filters.get('to_date'))
            lt = (filters.get('loan_type') or '').strip()
            ld = (filters.get('loan_detail') or '').strip()
            if lt == 'Final Payment':
                where, p = "WHERE 1=1", []
                if fdt: where += " AND COALESCE(B.BillDate, F.Dated) >= ?"; p.append(fdt)
                if tdt: where += " AND COALESCE(B.BillDate, F.Dated) <= ?"; p.append(tdt)
                if ld == 'GPF Final Payment': where += " AND G.PFType = 'G'"
                elif ld == 'CPF Final Payment': where += " AND G.PFType = 'C'"
                rows = DB.fetch_all(f"""
                    SELECT ISNULL(E.empcode, F.fk_empid) AS emp_code,
                           ISNULL(E.empname, '') AS emp_name,
                           ISNULL(G.gpfno, '') AS pf_no,
                           ISNULL(DP.description, '') AS dept_name,
                           ISNULL(F.FinalAmount, 0) AS amt
                    FROM GPF_FinalPaymentDetails F
                    LEFT JOIN Acct_Bill_Master B ON F.fk_billid = B.Pk_BillId
                    LEFT JOIN SAL_Employee_Mst E ON F.fk_empid = E.pk_empid
                    LEFT JOIN gpf_employee_details G ON F.fk_empid = G.fk_empid
                    LEFT JOIN Department_Mst DP ON E.fk_deptid = DP.pk_deptid
                    {where}
                    ORDER BY TRY_CAST(G.gpfno AS INT) ASC, G.gpfno ASC
                """, p)
                pf_hdr = 'CPF No' if ld == 'CPF Final Payment' else 'GPF No'
                headers = ['S.No.', 'EmpCode', 'Name', pf_hdr, 'Department', 'Amount']
                data = [[i+1, r['emp_code'], r['emp_name'], r['pf_no'], r['dept_name'], f"{float(r['amt'] or 0):.2f}"]
                        for i, r in enumerate(rows)]
                return headers, data

            where, p = "WHERE 1=1", []
            if fdt: where += " AND B.BillDate >= ?"; p.append(fdt)
            if tdt: where += " AND B.BillDate <= ?"; p.append(tdt)
            if lt == 'GPF Advance':
                where += " AND B.Fk_BillTypeId IN (19, 43)"
            elif lt == 'CPF Advance':
                where += " AND B.Fk_BillTypeId IN (21, 44)"
            else:
                where += " AND B.Fk_BillTypeId IN (19, 21, 43, 44)"
            if ld == 'Non-Refundable':
                where += " AND L.fk_lnatureid = 'LG-2'"
            elif ld == 'Refundable':
                where += " AND L.fk_lnatureid = 'LG-3'"
            rows = DB.fetch_all(f"""
                SELECT ISNULL(E.empcode, L.fk_empid) AS emp_code,
                       ISNULL(E.empname, '') AS emp_name,
                       ISNULL(G.gpfno, '') AS pf_no,
                       ISNULL(DP.description, '') AS dept_name,
                       ISNULL(L.amount, 0) AS amt
                FROM Acct_Salloan_Gratuity_Bill L
                INNER JOIN Acct_Bill_Master B ON L.fk_BillId = B.Pk_BillId
                INNER JOIN SAL_Employee_Mst E ON L.fk_empid = E.pk_empid
                LEFT JOIN gpf_employee_details G ON E.pk_empid = G.fk_empid
                LEFT JOIN Department_Mst DP ON E.fk_deptid = DP.pk_deptid
                {where}
                ORDER BY TRY_CAST(G.gpfno AS INT) ASC, G.gpfno ASC
            """, p)
            pf_hdr = 'CPF No' if lt == 'CPF Advance' else 'GPF No'
            headers = ['S.No.', 'EmpCode', 'Name', pf_hdr, 'Department', 'Amount']
            data = [[i+1, r['emp_code'], r['emp_name'], r['pf_no'], r['dept_name'], f"{float(r['amt'] or 0):.2f}"]
                    for i, r in enumerate(rows)]
            return headers, data


        # yearly_retired (with ALL 15 live filters + Sort By!)
        where, p = "WHERE (ISNULL(M.isretired, 0) = 1 OR ISNULL(E.employeeleftstatus, 'N') <> 'N')", []
        if fin_id: where += " AND M.fk_finid = ?"; p.append(fin_id)
        if pf_type: where += " AND G.PFType = ?"; p.append(pf_type)
        if pf_no: where += " AND G.gpfno LIKE ?"; p.append(f"%{pf_no}%")
        if filters.get('emp_code'): where += " AND E.empcode LIKE ?"; p.append(f"%{filters['emp_code']}%")
        if filters.get('manual_code'): where += " AND E.manualempcode LIKE ?"; p.append(f"%{filters['manual_code']}%")
        if filters.get('emp_name'): where += " AND E.empname LIKE ?"; p.append(f"%{filters['emp_name']}%")
        if filters.get('ddo_id'): where += " AND E.fk_ddoid = ?"; p.append(filters['ddo_id'])
        if filters.get('loc_id'): where += " AND E.fk_locid = ?"; p.append(filters['loc_id'])
        if filters.get('dept_id'): where += " AND E.fk_deptid = ?"; p.append(filters['dept_id'])
        if filters.get('desg_id'): where += " AND E.fk_desgid = ?"; p.append(filters['desg_id'])
        if filters.get('nature_id'): where += " AND E.fk_natureid = ?"; p.append(filters['nature_id'])
        if filters.get('city_id'): where += " AND E.fk_cityid = ?"; p.append(filters['city_id'])
        if filters.get('fund_id'): where += " AND E.fk_fundid = ?"; p.append(filters['fund_id'])
        if filters.get('anc_id'): where += " AND E.fk_anc = ?"; p.append(safe_int(filters['anc_id'], 0))
        sort_map = {
            'Employee Code': 'E.empcode ASC', 'Employee Name': 'E.empname ASC',
            'Location': 'L.locname ASC', 'Department': 'DP.description ASC',
            'Designation': 'DS.designation ASC', 'Nature Type': 'NT.nature ASC', 'City': 'CT.cityname ASC',
        }
        order_sql = sort_map.get(filters.get('sort_by'), 'E.empcode ASC')
        rows = DB.fetch_all(f"""
            SELECT TOP 500 ISNULL(G.gpfno, '') AS pf_no, ISNULL(E.empcode, '') AS emp_code,
                   ISNULL(E.empname, '') AS emp_name, ISNULL(DP.description, '-') AS dept_name,
                   ISNULL(DS.designation, '-') AS desg_name, ISNULL(L.locname, '-') AS loc_name,
                   CONVERT(VARCHAR(10), E.leftdate, 103) AS ret_date,
                   ISNULL(M.OpningBalEmp, ISNULL(M.OpningBal, 0)) AS op_bal,
                   ISNULL(M.IntAmountEmp, ISNULL(M.IntAmount, 0)) AS int_amt,
                   ISNULL(M.ClosingBalEmp, ISNULL(M.ClosingBal, 0)) AS close_bal
            FROM GPF_Balance_Mst M
            INNER JOIN SAL_Employee_Mst E ON M.fk_empid = E.pk_empid
            LEFT JOIN gpf_employee_details G ON E.pk_empid = G.fk_empid
            LEFT JOIN Department_Mst DP ON E.fk_deptid = DP.pk_deptid
            LEFT JOIN SAL_Designation_Mst DS ON E.fk_desgid = DS.pk_desgid
            LEFT JOIN Location_Mst L ON E.fk_locid = L.pk_locid
            LEFT JOIN SAL_Nature_Mst NT ON E.fk_natureid = NT.pk_natureid
            LEFT JOIN SAL_City_Mst CT ON E.fk_cityid = CT.pk_cityid
            {where} ORDER BY {order_sql}
        """, p)
        headers = ['S.No.', 'PF No.', 'Emp Code', 'Employee Name', 'Location', 'Department', 'Designation', 'Retirement Date', 'Opening Bal.', 'Interest', 'Closing Bal.']
        data = [[i+1, r['pf_no'], r['emp_code'], r['emp_name'], r['loc_name'], r['dept_name'], r['desg_name'],
                 r['ret_date'] or '-', f"{float(r['op_bal'] or 0):,.2f}",
                 f"{float(r['int_amt'] or 0):,.2f}", f"{float(r['close_bal'] or 0):,.2f}"]
                for i, r in enumerate(rows)]
        return headers, data

    @staticmethod
    def get_pf_yearly_detail_statements(fin_id='', pf_type='G', pf_no='', is_transferred=False):
        from app.blueprints.pf_reports_pdf import format_pf_month_label
        tbl_m = 'GPF_Balance_Mst_Transfer' if is_transferred else 'GPF_Balance_Mst'
        tbl_d = 'GPF_Balance_Details_Transfer' if is_transferred else 'GPF_Balance_Details'
        where, p = "WHERE 1=1", []
        if fin_id: where += " AND M.fk_finid = ?"; p.append(fin_id)
        if pf_type: where += " AND G.PFType = ?"; p.append(pf_type)
        if pf_no: where += " AND G.gpfno = ?"; p.append(safe_str(pf_no, 50))
        masters = DB.fetch_all(f"""
            SELECT TOP 50 M.pk_balid AS bal_id, M.fk_empid AS emp_id,
                   ISNULL(G.gpfno, '') AS pf_no, ISNULL(E.empname, '') AS emp_name,
                   ISNULL(M.OpningBalEmp, ISNULL(M.OpningBal, 0)) AS ob_subs,
                   ISNULL(M.IntAmountEmp, ISNULL(M.IntAmount, 0)) AS yearly_int,
                   ISNULL(M.ClosingBalEmp, ISNULL(M.ClosingBal, 0)) AS closing_bal,
                   ISNULL(G.IsFinalPayment, 'N') AS is_final_raw
            FROM {tbl_m} M
            INNER JOIN SAL_Employee_Mst E ON M.fk_empid = E.pk_empid
            LEFT JOIN gpf_employee_details G ON M.fk_empid = G.fk_empid
            {where}
            ORDER BY G.gpfno ASC, E.empname ASC
        """, p)
        statements = []
        for mst in masters:
            dtls = DB.fetch_all(f"""
                SELECT D.fk_monthId AS mon, D.fk_yearId AS yr,
                       ISNULL(D.RefundAmt, 0) AS rec_adv,
                       ISNULL(D.ContributionAmtEmp, ISNULL(D.ContributionAmt, 0)) AS comp,
                       ISNULL(D.cpfoptional, 0) AS optnl,
                       ISNULL(D.arrearemp, 0) AS arrears,
                       ISNULL(D.TotalAmtEmp, ISNULL(D.TotalAmt, 0)) AS sub_total,
                       ISNULL(D.BalanceAmtEmp, ISNULL(D.BalanceAmt, 0)) AS tot,
                       ISNULL(D.WithdrawllAmtEmp, ISNULL(D.WithdrawllAmt, 0)) AS refund,
                       ISNULL(D.NRAmt, 0) AS non_refu,
                       ISNULL(D.IntRate, 0) AS int_rate
                FROM {tbl_d} D
                WHERE D.fk_balid = ?
                ORDER BY D.fk_yearId ASC, D.fk_monthId ASC
            """, [mst['bal_id']])
            months_out = []
            rate_val = 0.0
            last_tot = float(mst['ob_subs'] or 0)
            for d in dtls:
                rec = float(d['rec_adv'] or 0)
                comp = float(d['comp'] or 0)
                opt = float(d['optnl'] or 0)
                arr = float(d['arrears'] or 0)
                sub_t = float(d['sub_total'] or (rec + comp + opt + arr))
                ref = float(d['refund'] or 0)
                nr = float(d['non_refu'] or 0)
                tot = float(d['tot'] or (last_tot + sub_t - ref - nr))
                last_tot = tot
                if float(d['int_rate'] or 0) > 0:
                    rate_val = float(d['int_rate'])
                months_out.append({
                    'month_label': format_pf_month_label(d['mon'], d['yr']),
                    'rec_adv': rec, 'comp': comp, 'optnl': opt, 'arrears': arr,
                    'sub_total': sub_t, 'tot': tot, 'refund': ref, 'non_refu': nr,
                })
            y_int = float(mst['yearly_int'] or 0)
            close_b = float(mst['closing_bal'] or (last_tot + y_int))
            fin_raw = str(mst.get('is_final_raw') or '').strip().upper()
            statements.append({
                'pf_no': mst['pf_no'],
                'emp_name': mst['emp_name'],
                'ob_subs': float(mst['ob_subs'] or 0),
                'int_rate': rate_val,
                'yearly_int': y_int,
                'closing_bal': close_b,
                'is_final': 'Yes' if fin_raw in ('Y', 'YES', '1', 'TRUE') else 'No',
                'months': months_out,
            })
        fin_name = DB.fetch_scalar(
            "SELECT CAST(YEAR(date1) AS VARCHAR(4)) + ' - ' + CAST(YEAR(date2) AS VARCHAR(4)) FROM SAL_Financial_Year WHERE pk_finid = ?",
            [fin_id],
        ) or ''
        return fin_name, statements

    @staticmethod
    def get_pf_monthly_ledger_rows(filters):
        fin_id = filters.get('fin_id', '')
        pf_type = filters.get('pf_type', 'G')
        pf_no = safe_str(filters.get('pf_no', ''), 50)
        month = safe_int(filters.get('month'), 0)
        year = safe_int(filters.get('year'), 0)
        suppressed = bool(filters.get('is_suppressed'))

        where, p = "WHERE 1=1", []
        if fin_id: where += " AND D.fk_finid = ?"; p.append(fin_id)
        if month: where += " AND D.fk_monthId = ?"; p.append(month)
        if year: where += " AND D.fk_yearId = ?"; p.append(year)
        if pf_type: where += " AND G.PFType = ?"; p.append(pf_type)
        if pf_no: where += " AND G.gpfno = ?"; p.append(pf_no)
        if suppressed:
            where += " AND (ISNULL(D.ContributionAmtEmp,0)<>0 OR ISNULL(D.RefundAmt,0)<>0 OR ISNULL(D.WithdrawllAmtEmp,0)<>0)"

        raw = DB.fetch_all(f"""
            SELECT TOP 1500 ISNULL(E.empname, '') AS emp_name,
                   ISNULL(G.gpfno, '') AS pf_no,
                   ISNULL(D.OpningBalEmp, ISNULL(D.OpningBal, 0)) AS op_bal,
                   ISNULL(D.RefundAmt, 0) AS rec_adv,
                   ISNULL(D.ContributionAmtEmp, ISNULL(D.ContributionAmt, 0)) AS comp,
                   ISNULL(D.cpfoptional, 0) AS optnl,
                   ISNULL(D.arrearemp, 0) AS arrear,
                   ISNULL(D.TotalAmtEmp, ISNULL(D.TotalAmt, 0)) AS sub_total,
                   ISNULL(D.WithdrawllAmtEmp, ISNULL(D.WithdrawllAmt, 0)) AS refund,
                   ISNULL(D.NRAmt, 0) AS non_refu,
                   ISNULL(NULLIF(D.TotBalanceAmtEmp, 0), ISNULL(NULLIF(D.BalanceAmtEmp, 0), ISNULL(D.BalanceAmt, 0))) AS bal_gpf
            FROM GPF_Balance_Details D
            INNER JOIN GPF_Balance_Mst M ON D.fk_balid = M.pk_balid
            INNER JOIN SAL_Employee_Mst E ON M.fk_empid = E.pk_empid
            LEFT JOIN gpf_employee_details G ON E.pk_empid = G.fk_empid
            {where}
            ORDER BY TRY_CAST(G.gpfno AS INT), G.gpfno, E.empname
        """, p)

        rows = []
        totals = {'op_bal': 0.0, 'rec_adv': 0.0, 'tot_rec': 0.0, 'comp': 0.0, 'optnl': 0.0,
                  'arrear': 0.0, 'sub_total': 0.0, 'refund': 0.0, 'non_refu': 0.0, 'bal_gpf': 0.0}
        for r in raw:
            ob = float(r['op_bal'] or 0)
            rec = float(r['rec_adv'] or 0)
            comp = float(r['comp'] or 0)
            opt = float(r['optnl'] or 0)
            arr = float(r['arrear'] or 0)
            sub = float(r['sub_total'] or (rec + comp + opt + arr))
            ref = float(r['refund'] or 0)
            nr = float(r['non_refu'] or 0)
            bal = float(r['bal_gpf'] or (ob + sub - ref - nr))
            row = {
                'emp_name': r['emp_name'], 'pf_no': r['pf_no'],
                'op_bal': ob, 'rec_adv': rec, 'tot_rec': rec, 'comp': comp,
                'optnl': opt, 'arrear': arr, 'sub_total': sub,
                'refund': ref, 'non_refu': nr, 'bal_gpf': bal,
            }
            rows.append(row)
            for k in totals:
                totals[k] += row[k]
        fin_name = DB.fetch_scalar(
            "SELECT CAST(YEAR(date1) AS VARCHAR(4)) + ' - ' + CAST(YEAR(date2) AS VARCHAR(4)) FROM SAL_Financial_Year WHERE pk_finid = ?",
            [fin_id],
        ) or ''
        return fin_name, rows, totals

    @staticmethod
    def get_pf_loan_refund_rows(filters):
        fdt = safe_date_iso(filters.get('from_date'))
        tdt = safe_date_iso(filters.get('to_date'))
        lt = (filters.get('loan_type') or '').strip()
        ld = (filters.get('loan_detail') or '').strip()
        if lt == 'Final Payment':
            where, p = "WHERE 1=1", []
            if fdt: where += " AND COALESCE(B.BillDate, F.Dated) >= ?"; p.append(fdt)
            if tdt: where += " AND COALESCE(B.BillDate, F.Dated) <= ?"; p.append(tdt)
            if ld == 'GPF Final Payment': where += " AND G.PFType = 'G'"
            elif ld == 'CPF Final Payment': where += " AND G.PFType = 'C'"
            rows = DB.fetch_all(f"""
                SELECT ISNULL(E.empcode, F.fk_empid) AS emp_code,
                       ISNULL(E.empname, '') AS emp_name,
                       ISNULL(G.gpfno, '') AS pf_no,
                       ISNULL(DP.description, '') AS dept_name,
                       ISNULL(F.FinalAmount, 0) AS amt,
                       ISNULL(F.Interest, 0) AS interest,
                       0 AS installment
                FROM GPF_FinalPaymentDetails F
                LEFT JOIN Acct_Bill_Master B ON F.fk_billid = B.Pk_BillId
                LEFT JOIN SAL_Employee_Mst E ON F.fk_empid = E.pk_empid
                LEFT JOIN gpf_employee_details G ON F.fk_empid = G.fk_empid
                LEFT JOIN Department_Mst DP ON E.fk_deptid = DP.pk_deptid
                {where}
                ORDER BY TRY_CAST(G.gpfno AS INT) ASC, G.gpfno ASC
            """, p)
            ttl = 'CPF FINAL PAYMENT REPORT' if ld == 'CPF Final Payment' else 'GPF FINAL PAYMENT REPORT'
            return ttl, rows

        where, p = "WHERE 1=1", []
        if fdt: where += " AND B.BillDate >= ?"; p.append(fdt)
        if tdt: where += " AND B.BillDate <= ?"; p.append(tdt)
        if lt == 'GPF Advance':
            where += " AND B.Fk_BillTypeId IN (19, 43)"
        elif lt == 'CPF Advance':
            where += " AND B.Fk_BillTypeId IN (21, 44)"
        else:
            where += " AND B.Fk_BillTypeId IN (19, 21, 43, 44)"
        if ld == 'Non-Refundable':
            where += " AND L.fk_lnatureid = 'LG-2'"
        elif ld == 'Refundable':
            where += " AND L.fk_lnatureid = 'LG-3'"
        rows = DB.fetch_all(f"""
            SELECT ISNULL(E.empcode, L.fk_empid) AS emp_code,
                   ISNULL(E.empname, '') AS emp_name,
                   ISNULL(G.gpfno, '') AS pf_no,
                   ISNULL(DP.description, '') AS dept_name,
                   ISNULL(L.amount, 0) AS amt,
                   ISNULL(L.interest, 0) AS interest,
                   ISNULL(L.installment, 0) AS installment
            FROM Acct_Salloan_Gratuity_Bill L
            INNER JOIN Acct_Bill_Master B ON L.fk_BillId = B.Pk_BillId
            INNER JOIN SAL_Employee_Mst E ON L.fk_empid = E.pk_empid
            LEFT JOIN gpf_employee_details G ON E.pk_empid = G.fk_empid
            LEFT JOIN Department_Mst DP ON E.fk_deptid = DP.pk_deptid
            {where}
            ORDER BY TRY_CAST(G.gpfno AS INT) ASC, G.gpfno ASC
        """, p)
        ttl = 'CPF REFUND REPORT' if lt == 'CPF Advance' else 'GPF REFUND REPORT'
        return ttl, rows
