from app.db import DB
from datetime import datetime

class PayrollModel:
    @staticmethod
    def get_financial_years():
        return DB.fetch_all("SELECT pk_finid as id, CONVERT(VARCHAR(4), YEAR(date1)) + '-' + CONVERT(VARCHAR(4), YEAR(date2)) as name FROM SAL_Financial_Year ORDER BY date1 DESC")

    @staticmethod
    def get_salary_heads(head_type=None):
        query = "SELECT pk_headid as id, description as name, shortdesc, headtype, isbasic, active FROM SAL_Head_Mst WHERE active = 'Y'"
        params = []
        if head_type:
            query += " AND headtype = ?"
            params.append(head_type)
        query += " ORDER BY displayorder, description"
        return DB.fetch_all(query, params)

    @staticmethod
    def get_departments():
        return DB.fetch_all("SELECT pk_deptid as id, description as name FROM Department_Mst ORDER BY description")

    @staticmethod
    def get_ddos():
        return DB.fetch_all("SELECT pk_Controllid as id, description as name FROM Sal_ControllingOffice_Mst ORDER BY description")

    @staticmethod
    def get_salary_records(month=None, year=None, dept_id=None, emp_id=None, limit=100):
        query = """
            SELECT TOP (?)
                S.pk_salid as id,
                S.salcode as SalCode,
                S.fk_monthId as MonthId,
                S.fk_yearId as YearId,
                E.pk_empid as EmpId,
                E.empname as EmpName,
                E.empcode as EmpCode,
                D.designation as Designation,
                DP.description as Department,
                S.basic as BasicPay,
                S.EarnGross as GrossSalary,
                S.TotalDeductions as TotalDeductions,
                S.NetPay as NetSalary,
                S.bankacno as BankAccount,
                CASE WHEN S.locked = 1 THEN 'Finalized' ELSE 'Draft' END as Status
            FROM SAL_Salary_Master S
            LEFT JOIN SAL_Employee_Mst E ON S.fk_empid = E.pk_empid
            LEFT JOIN SAL_Designation_Mst D ON S.fk_desgid = D.pk_desgid
            LEFT JOIN Department_Mst DP ON S.fk_deptid = DP.pk_deptid
            WHERE 1=1
        """
        params = [limit]
        if month:
            query += " AND S.fk_monthId = ?"
            params.append(month)
        if year:
            query += " AND S.fk_yearId = ?"
            params.append(year)
        if dept_id:
            query += " AND S.fk_deptid = ?"
            params.append(dept_id)
        if emp_id:
            query += " AND S.fk_empid = ?"
            params.append(emp_id)
        query += " ORDER BY S.fk_yearId DESC, S.fk_monthId DESC, E.empname ASC"
        return DB.fetch_all(query, params)

    @staticmethod
    def get_employee_salary_slip(sal_id):
        mst = DB.fetch_one("""
            SELECT
                S.pk_salid, S.salcode, S.fk_monthId, S.fk_yearId,
                E.pk_empid, E.empname, E.empcode,
                ISNULL(NULLIF(LTRIM(RTRIM(E.manualempcode)), ''), E.empcode) AS manualempcode,
                ISNULL(E.panno, '') AS panno,
                ISNULL(D.designation, '') AS designation,
                ISNULL(DP.description, '') AS department,
                ISNULL(S.bankacno, ISNULL(E.bankaccountno, '')) AS bankacno,
                ISNULL(BK.bankname, '') AS bankname,
                S.basic, ISNULL(S.gradepay, ISNULL(E.gradepay, 0)) AS gradepay,
                ISNULL(S.IT, 0) AS IT,
                S.RateGross, S.EarnGross, S.TotalDeductions, S.NetPay,
                ISNULL(NULLIF(LTRIM(RTRIM(S.level_name)), ''), ISNULL(E.level_name, '')) AS level_name,
                ISNULL(S.cell_number, E.cell_number) AS cell_number,
                ISNULL(G.gradename, '') AS gradename,
                CASE WHEN AH.Headcode IS NOT NULL THEN RTRIM(AH.Headcode) + ' | ' + ISNULL(AH.HeadDescription, '') ELSE '' END AS scheme_label,
                CASE WHEN EO.dateofbirth IS NOT NULL THEN CONVERT(VARCHAR(10), EO.dateofbirth, 103) ELSE '' END AS dob,
                ISNULL(PF.gpfno, ISNULL(E.pfileno, '')) AS pf_code
            FROM SAL_Salary_Master S
            LEFT JOIN SAL_Employee_Mst E ON S.fk_empid = E.pk_empid
            LEFT JOIN SAL_Designation_Mst D ON S.fk_desgid = D.pk_desgid
            LEFT JOIN Department_Mst DP ON S.fk_deptid = DP.pk_deptid
            LEFT JOIN SAL_Bank_Mst BK ON S.fk_bankid = BK.pk_bankid
            LEFT JOIN SAL_Grade_Mst G ON S.fk_gradeid = G.pk_gradeid
            LEFT JOIN Acct_HeadCode AH ON S.fk_anc = AH.pk_anc
            LEFT JOIN SAL_EmployeeOther_Details EO ON EO.fk_empid = E.pk_empid
            OUTER APPLY (
                SELECT TOP 1 gpfno FROM gpf_employee_details WHERE fk_empid = E.pk_empid ORDER BY PK_Id DESC
            ) PF
            WHERE S.pk_salid = ?
        """, [sal_id])

        if not mst:
            return None, [], []

        earnings = DB.fetch_all("""
            SELECT ISNULL(NULLIF(LTRIM(RTRIM(H.shortdesc)), ''), H.description) AS HeadName,
                   SD.paid_amount AS Amount
            FROM SAL_SalaryHead_Details SD
            INNER JOIN SAL_Head_Mst H ON SD.fk_headid = H.pk_headid
            WHERE SD.fk_salid = ? AND H.headtype = 'E' AND SD.paid_amount > 0
              AND ISNULL(H.SalSlipShow_Flag, 'Y') = 'Y'
            ORDER BY H.displayorder, H.pk_headid
        """, [sal_id])

        ins_deds = DB.fetch_all("""
            SELECT ISNULL(NULLIF(LTRIM(RTRIM(H.shortdesc)), ''), ISNULL(H.description, 'Insurance')) AS HeadName,
                   SUM(CAST(ISNULL(I.amount, 0) AS FLOAT)) AS Amount
            FROM SAL_SalaryInsurance_Details I
            LEFT JOIN SAL_Head_Mst H ON I.fk_headid = H.pk_headid
            WHERE I.fk_salid = ? AND ISNULL(I.amount, 0) > 0
            GROUP BY H.shortdesc, H.description, H.displayorder, H.pk_headid
            ORDER BY H.displayorder, H.pk_headid
        """, [sal_id])

        deductions = ins_deds + DB.fetch_all("""
            SELECT ISNULL(NULLIF(LTRIM(RTRIM(H.shortdesc)), ''), H.description) AS HeadName,
                   SD.paid_amount AS Amount
            FROM SAL_SalaryHead_Details SD
            INNER JOIN SAL_Head_Mst H ON SD.fk_headid = H.pk_headid
            WHERE SD.fk_salid = ? AND H.headtype = 'D' AND SD.paid_amount > 0
              AND ISNULL(H.blocksummation, 0) = 0
              AND ISNULL(H.SalSlipShow_Flag, 'Y') = 'Y'
            ORDER BY H.displayorder, H.pk_headid
        """, [sal_id])

        loans = DB.fetch_all("""
            SELECT ISNULL(NULLIF(LTRIM(RTRIM(H.shortdesc)), ''), ISNULL(H.description, 'Loan')) AS LoanName,
                   CAST(ISNULL(L.InstalmentAmount, ISNULL(L.amount, 0)) AS FLOAT) AS InsAmt,
                   CAST(ISNULL(L.balAmount, 0) AS FLOAT) AS BalAmt
            FROM SAL_SalaryLoan_Details L
            LEFT JOIN SAL_Head_Mst H ON H.pk_headid = L.fk_headid
            WHERE L.fk_salid = ? AND (ISNULL(L.InstalmentAmount, 0) > 0 OR ISNULL(L.amount, 0) > 0)
            ORDER BY H.displayorder, L.fk_headid
        """, [sal_id])
        mst['loans'] = loans

        return mst, earnings, deductions

    @staticmethod
    def get_pay_matrix():
        return DB.fetch_all("""
            SELECT TOP 100
                P.pk_id, P.LevelType, P.HL as PayLevel, P.VL as PayIndex, P.Amount as BasicAmount,
                G.gradename as GradeName
            FROM SAL_PayMatrix_mst P
            LEFT JOIN SAL_Grade_Mst G ON P.fk_gradeid = G.pk_gradeid
            ORDER BY P.HL, P.VL
        """)

    @staticmethod
    def process_monthly_salary(month, year, user_id):
        # Sample production logic: mark processed or generate records
        return True

    @staticmethod
    def get_all_financial_years():
        return DB.fetch_all("SELECT pk_finid as id, date1, date2, Lyear, active, orderno FROM SAL_Financial_Year ORDER BY date1 DESC")

    @staticmethod
    def save_financial_year(from_date, to_date, lyear, active='N', user_id='ES-2167'):
        # generate new fin id
        max_id = DB.fetch_scalar("SELECT MAX(CAST(SUBSTRING(pk_finid, 4, 10) AS INT)) FROM SAL_Financial_Year WHERE pk_finid LIKE 'CO-%'") or 20
        new_id = f"CO-{max_id + 1}"
        if active == 'Y':
            DB.execute("UPDATE SAL_Financial_Year SET active = 'N'")
        query = """
            INSERT INTO SAL_Financial_Year (pk_finid, date1, date2, Lyear, active, fk_insUserID, fk_updUserID)
            VALUES (?, ?, ?, ?, ?, ?, ?)
        """
        DB.execute(query, [new_id, from_date, to_date, lyear, active, user_id, user_id])
        return new_id

    @staticmethod
    def set_active_financial_year(fin_id):
        DB.execute("UPDATE SAL_Financial_Year SET active = 'N'")
        DB.execute("UPDATE SAL_Financial_Year SET active = 'Y' WHERE pk_finid = ?", [fin_id])

    @staticmethod
    def get_associations():
        return DB.fetch_all("SELECT PK_Asso_ID as id, Association_Name as name, Fees, Remarks, Pension FROM SAL_Association_Mst ORDER BY PK_Asso_ID")

    @staticmethod
    def save_association(name, fees, remarks, pension=False):
        query = """
            INSERT INTO SAL_Association_Mst (Association_Name, Fees, Remarks, Pension)
            VALUES (?, ?, ?, ?)
        """
        DB.execute(query, [name, fees, remarks, 1 if pension else 0])

    @staticmethod
    def delete_association(asso_id):
        DB.execute("DELETE FROM SAL_Association_Mst WHERE PK_Asso_ID = ?", [asso_id])

    @staticmethod
    def get_natures():
        return DB.fetch_all("SELECT pk_natureid as id, nature as name FROM SAL_Nature_Mst ORDER BY nature")

    @staticmethod
    def save_nature(nature_name, user_id='ES-2167'):
        max_id = DB.fetch_scalar("SELECT MAX(CAST(SUBSTRING(pk_natureid, 4, 10) AS INT)) FROM SAL_Nature_Mst WHERE pk_natureid LIKE 'KG-%'") or 15
        new_id = f"KG-{max_id + 1}"
        query = """
            INSERT INTO SAL_Nature_Mst (pk_natureid, nature, fk_insUserID, fk_updUserID)
            VALUES (?, ?, ?, ?)
        """
        DB.execute(query, [new_id, nature_name, user_id, user_id])
        return new_id

    @staticmethod
    def delete_nature(nature_id):
        DB.execute("DELETE FROM SAL_Nature_Mst WHERE pk_natureid = ?", [nature_id])

    # ==========================================================================
    # EMPLOYEE PORTAL PAYROLL, SALARY SLIP, RENT, IT CERTIFICATE & FORM 16
    # ==========================================================================

    @staticmethod
    def get_employee_salary_months(emp_id):
        return DB.fetch_all("""
            SELECT TOP 60
                S.pk_salid, S.fk_monthId as month_id, S.fk_yearId as year_id,
                ISNULL(M.descriptiion, CAST(S.fk_monthId AS varchar)) as month_name,
                ISNULL(S.EarnGross, ISNULL(S.GrossTotal, 0)) as gross_pay,
                ISNULL(S.TotalDeductions, 0) as total_deductions,
                ISNULL(S.NetPay, 0) as net_pay,
                S.fk_finid
            FROM SAL_Salary_Master S
            LEFT JOIN Month_Mst M ON S.fk_monthId = M.pk_MonthId
            WHERE S.fk_empid = ?
            ORDER BY S.fk_yearId DESC, S.fk_monthId DESC
        """, [emp_id])

    @staticmethod
    def get_salary_slip_data(emp_id, month, year):
        query = """
            SELECT TOP 1
                S.*, E.empname, E.empcode, E.panno,
                D.designation, DEP.description as department,
                L.locname as campus, B.bankname,
                ISNULL(NULLIF(S.bankacno, ''), E.bankaccountno) as bankaccountno,
                ISNULL(S.gradepay, ISNULL(E.gradepay, 0)) as gradepay,
                CONVERT(varchar, O.dateofbirth, 103) as dob_fmt,
                F.fundtype as scheme_name,
                G.gpfno as gpf_nps_no,
                M.descriptiion as month_name,
                DDO.Description as ddo_name
            FROM SAL_Salary_Master S
            INNER JOIN SAL_Employee_Mst E ON S.fk_empid = E.pk_empid
            LEFT JOIN SAL_EmployeeOther_Details O ON E.pk_empid = O.fk_empid
            LEFT JOIN fundtype_master F ON S.fk_fundid = F.pk_fundid
            LEFT JOIN gpf_employee_details G ON E.pk_empid = G.fk_empid
            LEFT JOIN Month_Mst M ON S.fk_monthId = M.pk_MonthId
            LEFT JOIN SAL_Designation_Mst D ON ISNULL(S.fk_desgid, E.fk_desgid) = D.pk_desgid
            LEFT JOIN Department_Mst DEP ON ISNULL(S.fk_deptid, E.fk_deptid) = DEP.pk_deptid
            LEFT JOIN Location_Mst L ON ISNULL(S.fk_locid, E.fk_locid) = L.pk_locid
            LEFT JOIN SAL_Bank_Mst B ON ISNULL(S.fk_bankid, E.fk_bankid) = B.pk_bankid
            LEFT JOIN DDO_Mst DDO ON ISNULL(S.fk_ddoid, E.fk_ddoid) = DDO.pk_ddoid
            WHERE S.fk_empid = ? AND S.fk_monthId = ? AND S.fk_yearId = ?
            ORDER BY S.pk_salid DESC
        """
        master = DB.fetch_one(query, [emp_id, int(month), int(year)])
        if not master:
            return None

        sal_id = master['pk_salid']

        earnings = DB.fetch_all("""
            SELECT H.pk_headid, D.paid_amount, H.description as Description
            FROM SAL_SalaryHead_Details D
            INNER JOIN SAL_Head_Mst H ON D.fk_headid = H.pk_headid
            WHERE D.fk_salid = ? AND H.headtype = 'E' AND ISNULL(D.paid_amount, 0) > 0
            ORDER BY H.displayorder, H.pk_headid
        """, [sal_id])

        raw_deds = DB.fetch_all("""
            SELECT H.pk_headid, D.paid_amount, H.description as Description
            FROM SAL_SalaryHead_Details D
            INNER JOIN SAL_Head_Mst H ON D.fk_headid = H.pk_headid
            WHERE D.fk_salid = ? AND H.headtype = 'D' AND ISNULL(D.paid_amount, 0) > 0
            ORDER BY H.displayorder, H.pk_headid
        """, [sal_id])

        # Head 149 (GPF Contribution) mirrors Head 89 (GPF(SUB)) in live DB; avoid double-counting
        has_gpf_sub = any(int(r['pk_headid']) == 89 for r in raw_deds)
        deductions = []
        for r in raw_deds:
            if has_gpf_sub and int(r['pk_headid']) == 149:
                continue
            deductions.append(r)

        # Include Income Tax, Professional Tax & GSLIS/Insurance from SAL_Salary_Master if > 0
        it_amt = float(master.get('IT') or 0)
        pt_amt = float(master.get('ProfTax') or 0)
        ins_amt = float(master.get('InsDedAmt') or 0)
        if it_amt > 0:
            deductions.append({'pk_headid': 0, 'Description': 'Income Tax (TDS)', 'paid_amount': it_amt})
        if pt_amt > 0:
            deductions.append({'pk_headid': 0, 'Description': 'Professional Tax', 'paid_amount': pt_amt})
        if ins_amt > 0 and not any(int(r['pk_headid']) in (15, 122) for r in deductions):
            deductions.append({'pk_headid': 15, 'Description': 'GSLIS / Insurance', 'paid_amount': ins_amt})

        loans = DB.fetch_all("""
            SELECT L.InstalmentAmount, L.balAmount, L.leftInstalments, L.noOfInstalments,
                   H.description as Description
            FROM SAL_SalaryLoan_Details L
            INNER JOIN SAL_Head_Mst H ON L.fk_headid = H.pk_headid
            WHERE L.fk_salid = ? AND (ISNULL(L.InstalmentAmount, 0) > 0 OR ISNULL(L.balAmount, 0) > 0)
            ORDER BY H.description
        """, [sal_id])

        net_val = float(master.get('NetPay') or 0)
        return {
            'master': master,
            'earnings': earnings,
            'deductions': deductions,
            'loans': loans,
            'month_name': master.get('month_name') or str(month),
            'year': int(year),
            'net_words': PayrollModel.amount_to_words(net_val),
        }

    @staticmethod
    def get_it_certificate_data(emp_id, fin_id):
        fy = DB.fetch_one(
            "SELECT pk_finid, date1, date2, Lyear FROM SAL_Financial_Year WHERE pk_finid = ?",
            [fin_id]
        )
        start_yr = fy['date1'].year if fy and fy.get('date1') else 2025
        end_yr = fy['date2'].year if fy and fy.get('date2') else (start_yr + 1)
        fy_name = f"{start_yr}-{end_yr}"

        salaries = DB.fetch_all("""
            SELECT
                S.pk_salid,
                S.fk_monthId as month_no,
                S.fk_yearId as year_no,
                ISNULL(S.EarnGross, ISNULL(S.GrossTotal, 0)) as gross_total,
                ISNULL(S.ProfTax, 0) as pt,
                ISNULL(S.IT, 0) as it_paid,
                ISNULL(S.InsDedAmt, 0) as ins_ded_amt,
                (SELECT ISNULL(SUM(paid_amount), 0) FROM SAL_SalaryHead_Details WHERE fk_salid = S.pk_salid AND fk_headid IN (1, 2)) as basic_pay,
                (SELECT ISNULL(SUM(paid_amount), 0) FROM SAL_SalaryHead_Details WHERE fk_salid = S.pk_salid AND fk_headid = 3) as da,
                (SELECT ISNULL(SUM(paid_amount), 0) FROM SAL_SalaryHead_Details WHERE fk_salid = S.pk_salid AND fk_headid = 4) as hra,
                (SELECT ISNULL(SUM(paid_amount), 0) FROM SAL_SalaryHead_Details D INNER JOIN SAL_Head_Mst H ON D.fk_headid = H.pk_headid WHERE D.fk_salid = S.pk_salid AND H.headtype = 'E' AND D.fk_headid NOT IN (1, 2, 3, 4)) as fma,
                (SELECT ISNULL(SUM(paid_amount), 0) FROM SAL_SalaryHead_Details WHERE fk_salid = S.pk_salid AND fk_headid IN (89, 10, 93, 106, 121)) as gpf_sub_main,
                (SELECT ISNULL(SUM(paid_amount), 0) FROM SAL_SalaryHead_Details WHERE fk_salid = S.pk_salid AND fk_headid = 149) as gpf_sub_alt,
                (SELECT ISNULL(SUM(paid_amount), 0) FROM SAL_SalaryHead_Details WHERE fk_salid = S.pk_salid AND fk_headid IN (15, 122)) as gslis_head
            FROM SAL_Salary_Master S
            WHERE S.fk_empid = ? AND S.fk_finid = ?
            ORDER BY S.fk_yearId, S.fk_monthId
        """, [emp_id, fin_id])

        for row in salaries:
            gpf_main = float(row.get('gpf_sub_main') or 0)
            row['gpf_sub'] = gpf_main if gpf_main > 0 else float(row.get('gpf_sub_alt') or 0)
            gslis_h = float(row.get('gslis_head') or 0)
            row['gslis'] = gslis_h if gslis_h > 0 else float(row.get('ins_ded_amt') or 0)
            row['is_arrear'] = 0

        arrears = DB.fetch_all("""
            SELECT
                'Arrear (' + ISNULL(M.descriptiion, CAST(A.fk_monthId AS varchar)) + '-' + CAST(A.fk_yearId as varchar) + ')' as period,
                CAST(0 AS numeric(18,2)) as basic_pay,
                SUM(ISNULL(A.GrossTotal, 0)) as da,
                CAST(0 AS numeric(18,2)) as hra,
                CAST(0 AS numeric(18,2)) as fma,
                SUM(ISNULL(A.IT, 0)) as it_paid,
                SUM(ISNULL(A.ProfTax, 0)) as pt,
                CAST(0 AS numeric(18,2)) as gpf_sub,
                CAST(0 AS numeric(18,2)) as gslis,
                A.fk_monthId as month_no,
                A.fk_yearId as year_no,
                SUM(ISNULL(A.GrossTotal, 0)) as gross_total,
                1 as is_arrear
            FROM SAL_Employee_Arrear_Mst A
            LEFT JOIN Month_Mst M ON A.fk_monthId = M.pk_MonthId
            WHERE A.fk_empid = ? AND A.fk_finid = ?
            GROUP BY A.fk_monthId, A.fk_yearId, M.descriptiion
        """, [emp_id, fin_id])

        combined = salaries + arrears
        combined.sort(key=lambda x: (int(x.get('year_no') or 0), int(x.get('month_no') or 0), int(x.get('is_arrear') or 0)))

        if not combined:
            return None
        return {
            'statement': combined,
            'fy_name': fy_name,
            'start_year': start_yr,
            'end_year': end_yr,
        }

    @staticmethod
    def calculate_tax(taxable, slabs):
        tax = 0.0
        breakup = []
        taxable = max(0.0, float(taxable or 0))
        for s in slabs:
            lower = float(s['LowerLimit'])
            upper = float(s['UpperLimit'])
            rate = float(s['Tax_Percent'])
            if taxable > lower:
                amt = min(taxable, upper) - lower
                row_tax = amt * (rate / 100.0)
                tax += row_tax
                breakup.append({'slab': f"{int(lower)}-{int(upper)}", 'rate': rate, 'tax': row_tax})
        return tax, breakup

    @staticmethod
    def get_employee_rent_header(emp_id):
        row = DB.fetch_one("""
            SELECT
                E.pk_empid, E.empname, E.empcode, E.panno, E.bankaccountno, E.fk_ddoid,
                D.designation, DP.description as dept_name,
                DDO.Description as ddo_name,
                CTRL.description as controlling_officer,
                O.gender
            FROM SAL_Employee_Mst E
            LEFT JOIN SAL_EmployeeOther_Details O ON E.pk_empid = O.fk_empid
            LEFT JOIN SAL_Designation_Mst D ON E.fk_desgid = D.pk_desgid
            LEFT JOIN Department_Mst DP ON E.fk_deptid = DP.pk_deptid
            LEFT JOIN DDO_Mst DDO ON E.fk_ddoid = DDO.pk_ddoid
            LEFT JOIN Sal_ControllingOffice_Mst CTRL ON E.fk_controllingid = CTRL.pk_Controllid
            WHERE E.pk_empid = ?
        """, [emp_id])
        if row:
            g = (row.get('gender') or '').strip().upper()
            row['gender'] = 'FEMALE' if g.startswith('F') else ('MALE' if g.startswith('M') else (g or 'MALE'))
        return row

    @staticmethod
    def get_employee_rent_details(emp_id, fin_id):
        fy = DB.fetch_one("SELECT date1, date2 FROM SAL_Financial_Year WHERE pk_finid = ?", [fin_id])
        y1 = fy['date1'].year if fy and fy.get('date1') else datetime.now().year
        y2 = fy['date2'].year if fy and fy.get('date2') else (y1 + 1)

        existing = DB.fetch_all("""
            SELECT fk_monthId, fk_yearId, ISNULL(rentamount, 0) as amount, ISNULL(Actual_rentamount, 0) as actual_amount
            FROM SAL_EmployeeRent_Details
            WHERE fk_empid = ? AND fk_finid = ?
        """, [emp_id, fin_id])
        rent_map = {int(r['fk_monthId']): r for r in existing if r.get('fk_monthId')}

        month_order = [
            (4, 'April'), (5, 'May'), (6, 'June'), (7, 'July'),
            (8, 'August'), (9, 'September'), (10, 'October'), (11, 'November'),
            (12, 'December'), (1, 'January'), (2, 'February'), (3, 'March')
        ]
        result = []
        for m_id, m_name in month_order:
            rec = rent_map.get(m_id)
            yr = int(rec['fk_yearId']) if rec and rec.get('fk_yearId') else (y2 if m_id <= 3 else y1)
            amt = float(rec['amount']) if rec else 0.0
            result.append({
                'pk_MonthId': m_id,
                'MonthName': m_name,
                'fk_yearId': yr,
                'amount': amt,
            })
        return result

    @staticmethod
    def save_rent_details(emp_id, fin_id, month_id, year, amount, user_id):
        from app.security import safe_int, safe_float, date_id_15, next_prefixed_id
        m_id = safe_int(month_id, 0, 1, 12)
        yr = safe_int(year, datetime.now().year, 2000, 2100)
        amt = safe_float(amount, 0.0, 0.0, 10000000.0)
        if m_id == 0 or not fin_id:
            return False
        d_id = date_id_15()
        exists = DB.fetch_one(
            "SELECT pk_emprentid FROM SAL_EmployeeRent_Details WHERE fk_empid = ? AND fk_finid = ? AND fk_monthId = ?",
            [emp_id, fin_id, m_id]
        )
        if exists:
            return DB.execute(
                "UPDATE SAL_EmployeeRent_Details SET fk_yearId = ?, rentamount = ?, Actual_rentamount = ?, dated = GETDATE(), fk_updUserID = ?, fk_updDateID = ? WHERE pk_emprentid = ? AND fk_empid = ?",
                [yr, amt, amt, user_id, d_id, exists['pk_emprentid'], emp_id]
            )
        new_pk = next_prefixed_id('SAL_EmployeeRent_Details', 'pk_emprentid', 'RENT-')
        return DB.execute("""
            INSERT INTO SAL_EmployeeRent_Details (
                pk_emprentid, fk_empid, dated, fk_monthId, fk_yearId, fk_finid,
                rentamount, Actual_rentamount, fk_insUserID, fk_updUserID, fk_insDateID, fk_updDateID
            ) VALUES (?, ?, GETDATE(), ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """, [new_pk, emp_id, m_id, yr, fin_id, amt, amt, user_id, user_id, d_id, d_id])

    @staticmethod
    def save_it_computation(data, emp_id, fin_id, user_id):
        from app.security import safe_float, date_id_15, next_prefixed_id
        hdr = PayrollModel.get_employee_rent_header(emp_id) or {}
        ddo_id = hdr.get('fk_ddoid') or 'CO-1'
        d_id = date_id_15()

        gross_sal = safe_float(data.get('GrossSal'), 0.0, 0.0)
        hra = safe_float(data.get('HRA'), 0.0, 0.0)
        conv = safe_float(data.get('Conveyance'), 0.0, 0.0)
        interest_hba = safe_float(data.get('IntrestHBA'), 0.0, 0.0)
        other_inc = safe_float(data.get('Othersource'), 0.0, 0.0) + safe_float(data.get('Houseproperty'), 0.0, 0.0) + safe_float(data.get('AgriIncome'), 0.0, 0.0)
        std_ded = safe_float(data.get('StandardDed'), 75000.0, 0.0)
        emp_tax = safe_float(data.get('EntAllowance'), 0.0, 0.0)
        ded_6a = safe_float(data.get('AggrChapVIDedAmt'), 0.0, 0.0)
        net_gross = safe_float(data.get('TotalTaxIncome'), 0.0, 0.0)
        tax_val = safe_float(data.get('TotalTax'), 0.0, 0.0)
        surcharge = safe_float(data.get('Surcharge'), 0.0, 0.0)
        cess = safe_float(data.get('AddEdu'), 0.0, 0.0)
        total_tax = safe_float(data.get('TaxIncludindSur'), 0.0, 0.0)
        paid_tax = safe_float(data.get('Taxdeducted'), 0.0, 0.0) + safe_float(data.get('paid'), 0.0, 0.0)
        pay_ref = safe_float(data.get('PayRefund'), 0.0)

        existing = DB.fetch_one(
            "SELECT pk_compuid FROM SAL_ITaxComputation_Mst WHERE fk_empid = ? AND fk_finid = ?",
            [emp_id, fin_id]
        )
        if existing:
            return DB.execute("""
                UPDATE SAL_ITaxComputation_Mst SET
                    dated = GETDATE(), fk_ddoid = ?, drawnsalary = ?, arrearsalary = 0, duesalary = 0,
                    hraallownce = ?, conallownce = ?, interest = ?, otherincome = ?,
                    employmenttax = ?, deductionunder6A = ?, deductionunderother = ?,
                    netgrossincome = ?, tax = ?, surchargeamt = ?, cessamt = ?,
                    totaltax = ?, paidtax = ?, totaltaxpayret = ?,
                    fk_updUserID = ?, fk_updDateID = ?
                WHERE pk_compuid = ? AND fk_empid = ?
            """, [
                ddo_id, gross_sal, hra, conv, interest_hba, other_inc,
                emp_tax, ded_6a, std_ded, net_gross, tax_val, surcharge, cess,
                total_tax, paid_tax, pay_ref, user_id, d_id, existing['pk_compuid'], emp_id
            ])

        new_pk = next_prefixed_id('SAL_ITaxComputation_Mst', 'pk_compuid', 'COMP-')
        return DB.execute("""
            INSERT INTO SAL_ITaxComputation_Mst (
                pk_compuid, dated, lastsaldate, fk_empid, fk_ddoid, fk_finid,
                drawnsalary, arrearsalary, duesalary, hraallownce, conallownce,
                interest, otherincome, employmenttax, deductionunder6A, deductionunderother,
                netgrossincome, tax, surchargeamt, cessamt, totaltax, paidtax, totaltaxpayret,
                fk_insUserID, fk_updUserID, fk_insDateID, fk_updDateID
            ) VALUES (
                ?, GETDATE(), GETDATE(), ?, ?, ?,
                ?, 0, 0, ?, ?,
                ?, ?, ?, ?, ?,
                ?, ?, ?, ?, ?, ?, ?,
                ?, ?, ?, ?
            )
        """, [
            new_pk, emp_id, ddo_id, fin_id,
            gross_sal, hra, conv,
            interest_hba, other_inc, emp_tax, ded_6a, std_ded,
            net_gross, tax_val, surcharge, cess, total_tax, paid_tax, pay_ref,
            user_id, user_id, d_id, d_id
        ])

    @staticmethod
    def get_it_computation_data(emp_id, fin_id):
        saved = DB.fetch_one(
            "SELECT * FROM SAL_ITaxComputation_Mst WHERE fk_empid = ? AND fk_finid = ?",
            [emp_id, fin_id]
        )
        it_data = PayrollModel.get_it_certificate_data(emp_id, fin_id)
        auto_gross = sum(float(s.get('gross_total') or 0) for s in it_data['statement']) if it_data else 0.0
        auto_tds = sum(float(s.get('it_paid') or 0) for s in it_data['statement']) if it_data else 0.0

        from app.models.hrms import IncomeTaxModel
        decls = IncomeTaxModel.get_employee_declarations(emp_id, fin_id)
        auto_savings = sum(float(d.get('docsub_Amt') or 0) for d in decls)

        if saved:
            gross = float(saved.get('drawnsalary') or 0) + float(saved.get('arrearsalary') or 0)
            hra = float(saved.get('hraallownce') or 0)
            conv = float(saved.get('conallownce') or 0)
            tot_hc = hra + conv
            bal = max(0.0, gross - tot_hc)
            std_ded = float(saved.get('deductionunderother') or 75000)
            ent = float(saved.get('employmenttax') or 0)
            agg = std_ded + ent
            inc_chg = max(0.0, bal - agg)
            other_inc = float(saved.get('otherincome') or 0)
            hba = float(saved.get('interest') or 0)
            gti = max(0.0, inc_chg + other_inc - hba)
            ded_6a = float(saved.get('deductionunder6A') or 0)
            tot_inc = max(0.0, gti - ded_6a)
            tax_inc = float(saved.get('netgrossincome') or round(tot_inc / 10.0) * 10)
            tax_val = float(saved.get('tax') or 0)
            sur = float(saved.get('surchargeamt') or 0)
            cess = float(saved.get('cessamt') or 0)
            tot_tax = float(saved.get('totaltax') or (tax_val + sur + cess))
            paid = float(saved.get('paidtax') or auto_tds)
            pay_ref = float(saved.get('totaltaxpayret') or (tot_tax - paid))
            regime = 'OLD' if (std_ded <= 50000 and (ded_6a > 0 or hra > 0)) else 'NEW'
            return {
                'dated': saved.get('dated'),
                'GrossSal': gross,
                'Perquisites': 0.0,
                'Profitlieu': 0.0,
                'GrossPerkLieu': gross,
                'HRA': hra,
                'Conveyance': conv,
                'TotHraConvey': tot_hc,
                'Balance': bal,
                'StandardDed': std_ded,
                'EntAllowance': ent,
                'Aggregate': agg,
                'Incomechargeble': inc_chg,
                'Houseproperty': 0.0,
                'IntrestHBA': hba,
                'Othersource': other_inc,
                'AgriIncome': 0.0,
                'Grosstotincome': gti,
                'AggrChapVIDedAmt': ded_6a,
                'TotIncomechapVI': tot_inc,
                'TotalTaxIncome': tax_inc,
                'TaxOnIncome': tax_val,
                'TotalTax': tax_val,
                'Surcharge': sur,
                'AddEdu': cess,
                'TaxIncludindSur': tot_tax,
                'Relief89': 0.0,
                'TaxPayable': tot_tax,
                'Taxdeducted': paid,
                'paid': 0.0,
                'PayRefund': pay_ref,
                'Regime': regime,
            }

        # Auto-compute defaults under New Regime (FY 2025-26)
        std_ded = 75000.0
        inc_chg = max(0.0, auto_gross - std_ded)
        tax_inc = round(inc_chg / 10.0) * 10
        new_slabs = [
            {'LowerLimit': 0, 'UpperLimit': 400000, 'Tax_Percent': 0},
            {'LowerLimit': 400000, 'UpperLimit': 800000, 'Tax_Percent': 5},
            {'LowerLimit': 800000, 'UpperLimit': 1200000, 'Tax_Percent': 10},
            {'LowerLimit': 1200000, 'UpperLimit': 1600000, 'Tax_Percent': 15},
            {'LowerLimit': 1600000, 'UpperLimit': 2000000, 'Tax_Percent': 20},
            {'LowerLimit': 2000000, 'UpperLimit': 2400000, 'Tax_Percent': 25},
            {'LowerLimit': 2400000, 'UpperLimit': 99999999, 'Tax_Percent': 30},
        ]
        if tax_inc <= 1200000:
            tax_val = 0.0
        else:
            tax_val, _ = PayrollModel.calculate_tax(tax_inc, new_slabs)
        tax_val = round(tax_val)
        cess = round(tax_val * 0.04)
        tot_tax = tax_val + cess
        return {
            'dated': None,
            'GrossSal': auto_gross,
            'Perquisites': 0.0,
            'Profitlieu': 0.0,
            'GrossPerkLieu': auto_gross,
            'HRA': 0.0,
            'Conveyance': 0.0,
            'TotHraConvey': 0.0,
            'Balance': auto_gross,
            'StandardDed': std_ded,
            'EntAllowance': 0.0,
            'Aggregate': std_ded,
            'Incomechargeble': inc_chg,
            'Houseproperty': 0.0,
            'IntrestHBA': 0.0,
            'Othersource': 0.0,
            'AgriIncome': 0.0,
            'Grosstotincome': inc_chg,
            'AggrChapVIDedAmt': auto_savings,
            'TotIncomechapVI': inc_chg,
            'TotalTaxIncome': tax_inc,
            'TaxOnIncome': tax_val,
            'TotalTax': tax_val,
            'Surcharge': 0.0,
            'AddEdu': cess,
            'TaxIncludindSur': tot_tax,
            'Relief89': 0.0,
            'TaxPayable': tot_tax,
            'Taxdeducted': auto_tds,
            'paid': 0.0,
            'PayRefund': tot_tax - auto_tds,
            'Regime': 'NEW',
        }

    @staticmethod
    def get_form16_quarterly_summary(emp_id, fin_id):
        return DB.fetch_all("""
            SELECT
                CASE
                    WHEN fk_monthId IN (4,5,6) THEN 'Q1'
                    WHEN fk_monthId IN (7,8,9) THEN 'Q2'
                    WHEN fk_monthId IN (10,11,12) THEN 'Q3'
                    WHEN fk_monthId IN (1,2,3) THEN 'Q4'
                END as quarter,
                SUM(ISNULL(IT, 0)) as total_tax
            FROM SAL_Salary_Master
            WHERE fk_empid = ? AND fk_finid = ?
            GROUP BY
                CASE
                    WHEN fk_monthId IN (4,5,6) THEN 'Q1'
                    WHEN fk_monthId IN (7,8,9) THEN 'Q2'
                    WHEN fk_monthId IN (10,11,12) THEN 'Q3'
                    WHEN fk_monthId IN (1,2,3) THEN 'Q4'
                END
        """, [emp_id, fin_id])

    @staticmethod
    def get_form16_tds_details(emp_id, fin_id):
        return DB.fetch_all("""
            SELECT
                ISNULL(IT, 0) as tax,
                ISNULL(CsurCharge, 0) as surcharge,
                ISNULL(ECessCharge, 0) as cess,
                CASE
                    WHEN dated IS NOT NULL THEN CONVERT(varchar, dated, 103)
                    ELSE RIGHT('0' + CAST(fk_monthId AS varchar), 2) + '/' + CAST(fk_yearId AS varchar)
                END as pay_date,
                ISNULL(NULLIF(billno, ''), 'N/A') as challan_no,
                'N/A' as bsr_code
            FROM SAL_Salary_Master
            WHERE fk_empid = ? AND fk_finid = ? AND ISNULL(IT, 0) > 0
            ORDER BY fk_yearId, fk_monthId
        """, [emp_id, fin_id])

    @staticmethod
    def amount_to_words(amt):
        from app.utils import number_to_words
        return number_to_words(int(round(float(amt or 0))))
