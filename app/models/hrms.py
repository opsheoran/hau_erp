from app.db import DB
from datetime import datetime

class LoanModel:
    @staticmethod
    def get_employee_loan_details(emp_id):
        query = """
        SELECT E.empcode, E.empname, D.Description as ddo_name, DP.description as dept_name,
        DS.designation, E.curbasic, E.gradepay, E.pfileno as pf_no,
        CASE WHEN GPF.PFType = 'G' THEN 'GPF' WHEN GPF.PFType = 'C' THEN 'CPF' WHEN GPF.PFType = 'P' THEN 'NPS'
             ELSE ISNULL(NULLIF(GPF.PFType, ''), 'GPF') END as pf_type
        FROM SAL_Employee_Mst E
        LEFT JOIN DDO_Mst D ON E.fk_ddoid = D.pk_ddoid
        LEFT JOIN Department_Mst DP ON E.fk_deptid = DP.pk_deptid
        LEFT JOIN SAL_Designation_Mst DS ON E.fk_desgid = DS.pk_desgid
        LEFT JOIN gpf_employee_details GPF ON E.pk_empid = GPF.fk_empid
        WHERE E.pk_empid = ?
        """
        return DB.fetch_one(query, [emp_id])

    @staticmethod
    def get_loan_types():
        return DB.fetch_all("SELECT pk_headid as id, description as name FROM SAL_Head_Mst WHERE description LIKE '%Loan%' OR description LIKE '%Advance%' ORDER BY description")

    @staticmethod
    def get_loan_natures():
        return DB.fetch_all("SELECT pk_lnatureid as id, loanNature as name FROM SAL_LoanNature_Mst ORDER BY loanNature")

    @staticmethod
    def get_loan_purposes():
        return DB.fetch_all("SELECT Pk_LoanId as id, fk_lnatureid, LoanPurpose as name FROM SAL_LoanPurpose_Mst ORDER BY LoanPurpose")

    @staticmethod
    def get_loan_history(emp_id, sql_limit=""):
        query = f"""
            SELECT A.pk_applyid, H.description as LoanType, N.loanNature, 
            CONVERT(varchar, A.dated, 103) as ApplyDate, A.amount
            FROM SAL_LoanApply_Mst A
            LEFT JOIN SAL_Head_Mst H ON A.fk_headid = H.pk_headid
            LEFT JOIN SAL_LoanNature_Mst N ON A.fk_lnatureid = N.pk_lnatureid
            WHERE A.fk_empid = ?
            {sql_limit}
        """
        # Note: sql_limit contains 'ORDER BY dated DESC OFFSET ...'
        return DB.fetch_all(query, [emp_id])

    @staticmethod
    def apply_loan(form, emp_id, user_id):
        from app.security import safe_float, safe_str, date_id_15, next_prefixed_id
        amount = safe_float(form.get('amount'), 0.0, 0.0, 100000000.0)
        if amount <= 0:
            raise ValueError("Loan amount must be greater than zero.")
        loan_type = safe_str(form.get('loan_type'), 30)
        nature = safe_str(form.get('nature'), 30)
        purpose = safe_str(form.get('purpose'), 20)
        remarks = safe_str(form.get('remarks'), 250)
        edit_id = safe_str(form.get('edit_apply_id'), 40)
        date_id = date_id_15()
        if edit_id:
            sql = """
                UPDATE SAL_LoanApply_Mst
                SET fk_headid = ?, fk_lnatureid = ?, LoanPurpose = ?, amount = ?,
                    remarks = ?, fk_updUserID = ?, fk_updDateID = ?
                WHERE pk_applyid = ? AND fk_empid = ?
            """
            return DB.execute(sql, [loan_type, nature, purpose, amount, remarks, user_id, date_id, edit_id, emp_id])
        new_pk = next_prefixed_id('SAL_LoanApply_Mst', 'pk_applyid', 'LA-')
        now = datetime.now()
        yr_start = now.year if now.month >= 4 else now.year - 1
        yr_prefix = f"LN-{str(yr_start)[-2:]}-{str(yr_start + 1)[-2:]}-"
        cnt_yr = DB.fetch_scalar("SELECT COUNT(*) FROM SAL_LoanApply_Mst WHERE applyno LIKE ?", [yr_prefix + '%']) or 0
        apply_no = f"{yr_prefix}{int(cnt_yr) + 1}"
        sql = """
            INSERT INTO SAL_LoanApply_Mst (
                pk_applyid, fk_empid, fk_headid, fk_lnatureid, applyno, LoanPurpose, amount, 
                remarks, dated, fk_insUserID, fk_insDateID, fk_updUserID, fk_updDateID
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, GETDATE(), ?, ?, ?, ?)
        """
        params = [new_pk, emp_id, loan_type, nature, apply_no, purpose, amount, remarks, user_id, date_id, user_id, date_id]
        return DB.execute(sql, params)

    @staticmethod
    def delete_loan(apply_id, emp_id):
        return DB.execute("DELETE FROM SAL_LoanApply_Mst WHERE pk_applyid = ? AND fk_empid = ?", [apply_id, emp_id])

    @staticmethod
    def get_loan_application(apply_id):
        return DB.fetch_one("SELECT * FROM SAL_LoanApply_Mst WHERE pk_applyid = ?", [apply_id])

    @staticmethod
    def save_loan_application(data, user_id):
        sql = """
        INSERT INTO SAL_LoanApply_Mst (
            fk_empid, fk_loanid, loanamount, applicationdate, remarks, 
            issubmit, fk_insUserID, fk_insDateID, fk_updUserID, fk_updDateID
        ) VALUES (?, ?, ?, GETDATE(), ?, 'Y', ?, GETDATE(), ?, GETDATE())
        """
        return DB.execute(sql, [data['emp_id'], data['loan_id'], data['amount'], data['remarks'], user_id, user_id])

class EmployeeLoanModel:
    @staticmethod
    def get_employee_loans(emp_id):
        return DB.fetch_all("""
            SELECT pk_loanId as id, *,
                   CONVERT(varchar, Date, 103) as date_fmt
            FROM SAL_EmployeeLoan_Details WHERE fk_empid = ?
            ORDER BY Date ASC, pk_loanId ASC
        """, [emp_id])

    @staticmethod
    def get_by_id(loan_id):
        return DB.fetch_one("""
            SELECT pk_loanId as id, *, 
                   CONVERT(varchar, Date, 103) as date_fmt,
                   CONVERT(varchar, Date, 23) as date_iso
            FROM SAL_EmployeeLoan_Details WHERE pk_loanId = ?
        """, [loan_id])

    @staticmethod
    def save(data, user_id):
        from app.security import safe_date_iso, safe_int, safe_str
        loan_id = safe_int(data.get('loan_id'), 0)
        amt = safe_int(data.get('amount'), 0)
        params = [
            data['emp_id'], safe_date_iso(data.get('loan_date')), amt,
            safe_str(data.get('purpose'), 500), safe_str(data.get('type'), 500), safe_str(data.get('status'), 500)
        ]
        if loan_id:
            sql = """
                UPDATE SAL_EmployeeLoan_Details SET
                fk_empid = ?, Date = ?, Amount = ?, Purpose = ?, 
                Type = ?, Status = ?, UpdateDate = GETDATE()
                WHERE pk_loanId = ?
            """
            return DB.execute(sql, params + [loan_id])
        else:
            sql = """
                INSERT INTO SAL_EmployeeLoan_Details (
                    fk_empid, Date, Amount, Purpose, Type, Status, InsertDate
                ) VALUES (?, ?, ?, ?, ?, ?, GETDATE())
            """
            return DB.execute(sql, params)

    @staticmethod
    def delete(loan_id):
        return DB.execute("DELETE FROM SAL_EmployeeLoan_Details WHERE pk_loanId = ?", [loan_id])

class IncomeTaxModel:
    @staticmethod
    def get_sections():
        return DB.fetch_all("SELECT * FROM SAL_Sections_Mst WHERE active = 1 ORDER BY orderby")

    @staticmethod
    def get_subsections(sec_id):
        return DB.fetch_all("SELECT * FROM SAL_SubSections_Mst WHERE fk_secid = ? AND active = 1", [sec_id])

    @staticmethod
    def get_employee_declarations(emp_id, fin_id):
        query = """
            SELECT D.*, S.description as section_name 
            FROM SAL_Employee_SectionDocStatus D 
            INNER JOIN SAL_Sections_Mst S ON D.fk_secid = S.pk_secid 
            WHERE D.fk_empid = ? AND D.fk_finid = ?
        """
        return DB.fetch_all(query, [emp_id, fin_id])

    @staticmethod
    def save_declaration(decl_data, emp_id, fin_id, user_id):
        from app.security import safe_float, safe_str, date_id_15, next_prefixed_id
        if not emp_id or not fin_id:
            return False
        date_id = date_id_15()
        DB.execute("DELETE FROM SAL_Employee_SectionDocStatus WHERE fk_empid = ? AND fk_finid = ?", [emp_id, fin_id])
        for d in decl_data:
            amt = safe_float(d.get('amount'), 0.0, 0.0, 10000000.0)
            if amt <= 0:
                continue
            new_pk = next_prefixed_id('SAL_Employee_SectionDocStatus', 'pk_docid', 'DOC-')
            sec_id = safe_str(d.get('sec_id'), 30)
            sub_id = safe_str(d.get('subsec_id'), 30) or None
            sql = """
                INSERT INTO SAL_Employee_SectionDocStatus (
                    pk_docid, fk_empid, fk_secid, fk_subsecid, docsub_status, docsub_Amt, Actual_Amount,
                    fk_finid, fk_insUserID, fk_insDateID, fk_updUserID, fk_updDateID, submitdate
                ) VALUES (?, ?, ?, ?, 'S', ?, ?, ?, ?, ?, ?, ?, GETDATE())
            """
            DB.execute(sql, [new_pk, emp_id, sec_id, sub_id, amt, amt, fin_id, user_id, date_id, user_id, date_id])
        return True

    @staticmethod
    def get_it_declarations(emp_id, fin_id):
        return IncomeTaxModel.get_employee_declarations(emp_id, fin_id)

    @staticmethod
    def get_full_tax_declaration(emp_id, fin_id):
        """Fetch all 8 parts matching live POR_Employee_TaxDeclarationForm.aspx."""
        sections = IncomeTaxModel.get_sections()
        decls = IncomeTaxModel.get_employee_declarations(emp_id, fin_id) if fin_id else []
        decl_map = {}
        for d in decls:
            sid = str(d.get('fk_secid') or '')
            if sid:
                decl_map[sid] = {
                    'declared': float(d.get('docsub_Amt') or 0),
                    'actual': float(d.get('Actual_Amount') or 0) if d.get('Actual_Amount') is not None else 0.0,
                }

        part3_80c = []
        part4_80ccd = []
        part5_chap6a = []
        for s in sections:
            sid = str(s.get('pk_secid') or '')
            code = (s.get('code') or '').strip().upper()
            vals = decl_map.get(sid, {'declared': 0.0, 'actual': 0.0})
            item = {
                'pk_secid': sid,
                'code': code,
                'description': s.get('description') or '',
                'maxlimit': float(s.get('maxlimit') or 0) if s.get('maxlimit') is not None else None,
                'declared': vals['declared'],
                'actual': vals['actual'],
            }
            if code == 'NPS' or (item['maxlimit'] and abs(item['maxlimit'] - 50000.0) < 1.0):
                part4_80ccd.append(item)
            elif item['maxlimit'] and item['maxlimit'] >= 100000.0:
                part3_80c.append(item)
            else:
                part5_chap6a.append(item)

        self_occ = DB.fetch_one("""
            SELECT TOP 1 *,
                   CONVERT(varchar, SanctionDtLoan, 103) as sanction_dt_fmt,
                   CONVERT(varchar, DatePossession, 103) as possession_dt_fmt
            FROM Self_Occupied_Property
            WHERE fk_empid = ? AND fk_finid = ?
            ORDER BY Pk_ProperyId1 DESC
        """, [emp_id, fin_id]) if fin_id else None

        let_out = DB.fetch_one("""
            SELECT TOP 1 *
            FROM Let_Out_Property
            WHERE fk_empid = ? AND fk_finid = ?
            ORDER BY Pk_ProperyId2 DESC
        """, [emp_id, fin_id]) if fin_id else None

        pre_tax = DB.fetch_one("""
            SELECT TOP 1 *
            FROM SAL_PreTax_Details
            WHERE fk_empid = ? AND fk_finid = ?
            ORDER BY pk_pretaxid DESC
        """, [emp_id, fin_id]) if fin_id else None

        hod_sub = DB.fetch_one("""
            SELECT TOP 1 *
            FROM SAL_EmployeeTaxDeclartionApprove
            WHERE reqempid = ?
            ORDER BY Pk_Appid DESC
        """, [emp_id])

        return {
            'part3_80c': part3_80c,
            'part4_80ccd': part4_80ccd,
            'part5_chap6a': part5_chap6a,
            'self_occ': self_occ or {},
            'let_out': let_out or {},
            'pre_tax': pre_tax or {},
            'hod_sub': hod_sub or {},
        }

    @staticmethod
    def save_full_tax_declaration(form, emp_id, fin_id, user_id):
        """Persist all 8 parts of live POR_Employee_TaxDeclarationForm.aspx safely."""
        from app.security import safe_float, safe_int, safe_str, safe_date_iso, date_id_15, next_prefixed_id
        if not emp_id or not fin_id:
            return False

        # 1. Save Part III / IV / V section declarations
        sec_ids = form.getlist('sec_id[]')
        amounts = form.getlist('amount[]')
        decl_rows = []
        for sec_id, amt in zip(sec_ids, amounts):
            val = safe_float(amt, 0.0, 0.0, 10000000.0)
            if val > 0:
                decl_rows.append({'sec_id': sec_id, 'subsec_id': '', 'amount': val})
        IncomeTaxModel.save_declaration(decl_rows, emp_id, fin_id, user_id)

        # 2. Save Part VI - Property 1: Self-Occupied Property
        addr1 = safe_str(form.get('PropertyAddress1'), 250)
        share1 = safe_str(form.get('ShareInProperty1'), 30)
        sanc_dt = safe_date_iso(form.get('SanctionDtLoan'))
        poss_dt = safe_date_iso(form.get('DatePossession'))
        l3k = safe_float(form.get('LoanAvail3K'), 0.0, 0.0, 10000000.0)
        l2l = safe_float(form.get('LoanAvail2L'), 0.0, 0.0, 10000000.0)
        lrep = safe_float(form.get('LoanAvailRepair'), 0.0, 0.0, 10000000.0)
        lpre = safe_float(form.get('Preconstruction'), 0.0, 0.0, 10000000.0)

        existing_so = DB.fetch_one(
            "SELECT TOP 1 Pk_ProperyId1 FROM Self_Occupied_Property WHERE fk_empid = ? AND fk_finid = ?",
            [emp_id, fin_id]
        )
        if existing_so:
            DB.execute("""
                UPDATE Self_Occupied_Property
                SET PropertyAddress1 = ?, ShareInProperty1 = ?, SanctionDtLoan = ?, DatePossession = ?,
                    LoanAvail3K = ?, LoanAvail2L = ?, LoanAvailRepair = ?, Preconstruction = ?
                WHERE Pk_ProperyId1 = ? AND fk_empid = ?
            """, [addr1, share1, sanc_dt, poss_dt, l3k, l2l, lrep, lpre, existing_so['Pk_ProperyId1'], emp_id])
        elif any([addr1, share1, sanc_dt, poss_dt, l3k, l2l, lrep, lpre]):
            new_so = next_prefixed_id('Self_Occupied_Property', 'Pk_ProperyId1', 'SO-')
            DB.execute("""
                INSERT INTO Self_Occupied_Property (
                    Pk_ProperyId1, fk_empid, fk_finid, PropertyAddress1, ShareInProperty1,
                    SanctionDtLoan, DatePossession, LoanAvail3K, LoanAvail2L, LoanAvailRepair, Preconstruction
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """, [new_so, emp_id, fin_id, addr1, share1, sanc_dt, poss_dt, l3k, l2l, lrep, lpre])

        # 3. Save Part VI - Property 2: Let-Out Property
        addr2 = safe_str(form.get('LetOutPropertyAdd'), 250)
        share2 = safe_str(form.get('LetOutShare'), 30)
        tenant2 = safe_str(form.get('LetOutTenantName'), 100)
        rent_a = safe_float(form.get('RentReceivedA'), 0.0, 0.0, 10000000.0)
        no_m = safe_int(form.get('NoMonth'), 0, 0, 12)
        tot_rent = round(rent_a * no_m, 2)
        m_tax = safe_float(form.get('LessMuncipalTax'), 0.0, 0.0, 10000000.0)
        net_rent = max(0.0, round(tot_rent - m_tax, 2))
        less30 = round(net_rent * 0.30, 2)
        int_paid = safe_float(form.get('LessInterestPaid'), 0.0, 0.0, 10000000.0)
        inc_let = round(net_rent - less30 - int_paid, 2)

        existing_lo = DB.fetch_one(
            "SELECT TOP 1 Pk_ProperyId2 FROM Let_Out_Property WHERE fk_empid = ? AND fk_finid = ?",
            [emp_id, fin_id]
        )
        if existing_lo:
            DB.execute("""
                UPDATE Let_Out_Property
                SET LetOutPropertyAdd = ?, LetOutShare = ?, LetOutTenantName = ?,
                    RentReceivedA = ?, NoMonth = ?, TotalRentReceivedAB = ?, LessMuncipalTax = ?,
                    RentReceivedNet = ?, Less30ofC = ?, LessInterestPaid = ?, IncomefromLetOut = ?
                WHERE Pk_ProperyId2 = ? AND fk_empid = ?
            """, [addr2, share2, tenant2, rent_a, no_m, tot_rent, m_tax, net_rent, less30, int_paid, inc_let, existing_lo['Pk_ProperyId2'], emp_id])
        elif any([addr2, share2, tenant2, rent_a, m_tax, int_paid]):
            new_lo = next_prefixed_id('Let_Out_Property', 'Pk_ProperyId2', 'LO-')
            DB.execute("""
                INSERT INTO Let_Out_Property (
                    Pk_ProperyId2, fk_empid, fk_finid, LetOutPropertyAdd, LetOutShare, LetOutTenantName,
                    RentReceivedA, NoMonth, TotalRentReceivedAB, LessMuncipalTax,
                    RentReceivedNet, Less30ofC, LessInterestPaid, IncomefromLetOut
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """, [new_lo, emp_id, fin_id, addr2, share2, tenant2, rent_a, no_m, tot_rent, m_tax, net_rent, less30, int_paid, inc_let])

        # 4. Save Part VIII: Income From Previous Employer (SAL_PreTax_Details)
        sal_paid = safe_float(form.get('SalaryPaid'), 0.0, 0.0, 100000000.0)
        it_paid = safe_float(form.get('ItaxPaid'), 0.0, 0.0, 100000000.0)
        pt_paid = safe_float(form.get('ProfTaxPaid'), 0.0, 0.0, 10000000.0)
        ded_80c_prev = safe_float(form.get('Deduction_80C'), 0.0, 0.0, 10000000.0)
        other_vi_prev = safe_float(form.get('OtherDedction_ChapterVI'), 0.0, 0.0, 10000000.0)
        d_id = date_id_15()

        existing_pt = DB.fetch_one(
            "SELECT TOP 1 pk_pretaxid FROM SAL_PreTax_Details WHERE fk_empid = ? AND fk_finid = ?",
            [emp_id, fin_id]
        )
        if existing_pt:
            DB.execute("""
                UPDATE SAL_PreTax_Details
                SET SalaryPaid = ?, ItaxPaid = ?, ProfTaxPaid = ?, Deduction_80C = ?, OtherDedction_ChapterVI = ?,
                    fk_updUserID = ?, fk_updDateID = ?
                WHERE pk_pretaxid = ? AND fk_empid = ?
            """, [sal_paid, it_paid, pt_paid, ded_80c_prev, other_vi_prev, user_id, d_id, existing_pt['pk_pretaxid'], emp_id])
        elif any([sal_paid, it_paid, pt_paid, ded_80c_prev, other_vi_prev]):
            new_pt = next_prefixed_id('SAL_PreTax_Details', 'pk_pretaxid', 'PT-')
            DB.execute("""
                INSERT INTO SAL_PreTax_Details (
                    pk_pretaxid, fk_empid, fk_finid, SalaryPaid, ItaxPaid, ProfTaxPaid,
                    Deduction_80C, OtherDedction_ChapterVI, fk_insUserID, fk_updUserID, fk_insDateID, fk_updDateID
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """, [new_pt, emp_id, fin_id, sal_paid, it_paid, pt_paid, ded_80c_prev, other_vi_prev, user_id, user_id, d_id, d_id])

        # 5. Submit to HOD flag (SAL_EmployeeTaxDeclartionApprove)
        if form.get('submit_to_hod') in ('1', 'on', 'Y', 'true'):
            ro_emp = DB.fetch_scalar("SELECT reportingto FROM SAL_Employee_Mst WHERE pk_empid = ?", [emp_id]) or ''
            existing_app = DB.fetch_one(
                "SELECT TOP 1 Pk_Appid FROM SAL_EmployeeTaxDeclartionApprove WHERE reqempid = ? AND status = 'P'",
                [emp_id]
            )
            if not existing_app:
                DB.execute("""
                    INSERT INTO SAL_EmployeeTaxDeclartionApprove (fk_empid, status, remarks, RequestDate, reqempid)
                    VALUES (?, 'P', 'Submitted by employee via portal', GETDATE(), ?)
                """, [ro_emp, emp_id])
        return True

class EmployeePortalModel:
    @staticmethod
    def get_gpf_details(emp_id, fin_id=None):
        # 1. Resolve target financial year: if none specified, prefer employee's latest populated GPF year
        if not fin_id:
            latest_pop = DB.fetch_one("""
                SELECT TOP 1 M.fk_finid
                FROM GPF_Balance_Mst M
                INNER JOIN SAL_Financial_Year F ON M.fk_finid = F.pk_finid
                WHERE M.fk_empid = ?
                  AND EXISTS (SELECT 1 FROM GPF_Balance_Details D WHERE D.fk_balid = M.pk_balid)
                ORDER BY F.date1 DESC, M.pk_balid DESC
            """, [emp_id])
            if latest_pop and latest_pop.get('fk_finid'):
                fin_id = latest_pop['fk_finid']

        fy_where = "FY.active = 'Y'"
        if fin_id:
            fy_where = "FY.pk_finid = ?"
        
        header_sql = f"""
            SELECT E.empname, E.empcode, DS.designation, DP.description as department, 
            ISNULL(G.gpfno, '-') as gpfno, ISNULL(G.PFType, 'GPF') as PFType,
            CASE WHEN FY.date2 IS NOT NULL THEN YEAR(FY.date2) ELSE FY.Lyear END as Lyear,
            CASE WHEN FY.date1 IS NOT NULL AND FY.date2 IS NOT NULL
                 THEN CAST(YEAR(FY.date1) AS varchar) + '-' + CAST(YEAR(FY.date2) AS varchar)
                 ELSE CAST(FY.Lyear - 1 AS varchar) + '-' + CAST(FY.Lyear AS varchar)
            END as fy_name,
            FY.pk_finid, ISNULL(BM.OpningBalEmp, 0) as OpeningBalance,
            ISNULL(BM.ClosingBalEmp, 0) as ClosingBalance,
            YEAR(FY.date1) as fy_start_year, YEAR(FY.date2) as fy_end_year
            FROM SAL_Employee_Mst E
            LEFT JOIN gpf_employee_details G ON E.pk_empid = G.fk_empid
            LEFT JOIN SAL_Designation_Mst DS ON E.fk_desgid = DS.pk_desgid
            LEFT JOIN Department_Mst DP ON E.fk_deptid = DP.pk_deptid
            LEFT JOIN SAL_Financial_Year FY ON {fy_where}
            LEFT JOIN GPF_Balance_Mst BM ON E.pk_empid = BM.fk_empid AND BM.fk_finid = FY.pk_finid
            WHERE E.pk_empid = ?
        """
        header_params = [fin_id, emp_id] if fin_id else [emp_id]
        header = DB.fetch_one(header_sql, header_params)
        
        if not header: return None

        # 2. Fetch Month-wise Details
        month_names = {1: 'JANUARY', 2: 'FEBRUARY', 3: 'MARCH', 4: 'APRIL', 5: 'MAY', 6: 'JUNE', 
                       7: 'JULY', 8: 'AUGUST', 9: 'SEPTEMBER', 10: 'OCTOBER', 11: 'NOVEMBER', 12: 'DECEMBER'}
        
        details_sql = """
            SELECT D.*, F.Lyear
            FROM GPF_Balance_Details D
            INNER JOIN GPF_Balance_Mst M ON D.fk_balid = M.pk_balid
            LEFT JOIN SAL_Financial_Year F ON D.fk_finid = F.pk_finid
            WHERE M.fk_empid = ? AND F.pk_finid = ?
            ORDER BY D.fk_yearId, D.fk_monthId
        """
        details_raw = DB.fetch_all(details_sql, [emp_id, header['pk_finid']])
        
        grid = []
        for row in details_raw:
            m_name = month_names.get(row['fk_monthId'], 'N/A')
            yr_val = row.get('fk_yearId')
            yr_short = str(yr_val)[-2:] if yr_val else ''
            month_label = f"{m_name} {yr_short}".strip()
            op_bal = float(row.get('OpningBalEmp') or 0)
            sub = float(row.get('ContributionAmtEmp') or 0)
            opt = float(row.get('cpfoptional') or 0)
            rec = float(row.get('RefundAmt') or 0)
            arr = float(row.get('arrearemp') or 0)
            tot = float(row.get('TotalAmtEmp') or 0)
            wit = float(row.get('WithdrawllAmtEmp') or 0) + float(row.get('NRAmt') or 0)
            intr = float(row.get('IntAmountEmp') or 0)
            if row.get('TotBalanceAmtEmp') is not None:
                closing = float(row.get('TotBalanceAmtEmp') or 0)
            elif row.get('BalanceAmtEmp') is not None:
                closing = float(row.get('BalanceAmtEmp') or 0) + intr
            else:
                closing = op_bal + tot - wit + intr
            grid.append({
                'month': month_label,
                'month_name': m_name,
                'year': yr_val,
                'op_bal': op_bal,
                'sub': sub,
                'opt': opt,
                'recovery': rec,
                'arrear': arr,
                'total': tot,
                'withdrawal': wit,
                'interest': intr,
                'closing': closing,
            })
            
        return {'header': header, 'grid': grid}

    @staticmethod
    def get_dashboard_counts(emp_id):
        return {
            'pending_leaves': DB.fetch_scalar("SELECT COUNT(*) FROM SAL_Leave_Request_Mst WHERE fk_reqempid = ? AND leavestatus = 'S'", [emp_id]),
            'approved_leaves': DB.fetch_scalar("SELECT COUNT(*) FROM SAL_Leave_Request_Mst WHERE fk_reqempid = ? AND leavestatus = 'A'", [emp_id]),
            'total_loans': DB.fetch_scalar("SELECT COUNT(*) FROM SAL_LoanApply_Mst WHERE fk_empid = ?", [emp_id])
        }
    
    @staticmethod
    def get_full_profile(empid):
        import base64
        basic = DB.fetch_one("""
        SELECT E.*, O.*,
        SALU.Salutation_Name as salutation,
        DS.designation, PDS.designation as posted_designation,
        DP.description as department, N.nature as nature_type,
        B.bankname as bank, CITY.cityname as posting_city,
        LOC.locname as actual_location_name, PLOC.locname as posting_location_name,
        DDO.Description as actual_ddo_name, PDDO.Description as posting_ddo_name,
        REL.religiontype as religion_name, CAT.category as category_name,
        MAR.Marital_Status as marital_status_name,
        GRD.gradedetails as grade_details,
        QTR.quarterno as quarter_no,
        GPF.gpfno,
        CASE WHEN GPF.PFType = 'G' THEN 'GPF' WHEN GPF.PFType = 'C' THEN 'CPF' WHEN GPF.PFType = 'P' THEN 'NPS' ELSE ISNULL(GPF.PFType, '') END as pftype_desc,
        CONVERT(varchar, O.dateofbirth, 103) as dob_fmt,
        CONVERT(varchar, COALESCE(O.dateofappointment, (SELECT TOP 1 FA.DateofAppointment FROM sal_emp_promotion_increment_payrevision_detail FA WHERE FA.fk_empid = E.pk_empid AND LTRIM(RTRIM(FA.Status)) = 'F' ORDER BY FA.DateofJoinning ASC, FA.pk_proincid ASC)), 103) as doa_fmt,
        CONVERT(varchar, COALESCE(O.dateofjoining, (SELECT TOP 1 FA.DateofJoinning FROM sal_emp_promotion_increment_payrevision_detail FA WHERE FA.fk_empid = E.pk_empid AND LTRIM(RTRIM(FA.Status)) = 'F' ORDER BY FA.DateofJoinning ASC, FA.pk_proincid ASC)), 103) as doj_fmt,
        CONVERT(varchar, O.dateOfConfirmation, 103) as doc_fmt,
        CONVERT(varchar, COALESCE(O.dateofretirement, (SELECT TOP 1 BM.Retirement FROM BMS_BM10_Details BM WHERE BM.fk_empid = E.pk_empid ORDER BY BM.pk_GADetail DESC), EOMONTH(DATEADD(year, 60, O.dateofbirth))), 103) as dor_fmt,
        (SELECT TOP 1 filename FROM SAL_EmployeeDocument_Details WHERE fk_empid = E.pk_empid AND fk_doccatid = 1 AND ISNULL(isactive, 1) = 1) as photo,
        COALESCE(
            NULLIF(LTRIM(RTRIM(O.corresContactNo)), ''),
            NULLIF(LTRIM(RTRIM(O.permanentContactNo)), ''),
            NULLIF(LTRIM(RTRIM(E.permanentcontactno)), ''),
            NULLIF(LTRIM(RTRIM(O.econtactnum)), '')
        ) as contact_no,
        CTRL.description as ctrl_name, PCTRL.description as posted_ctrl_name,
        P_DEPT.description as posted_dept_name
        FROM SAL_Employee_Mst E
        LEFT JOIN SAL_EmployeeOther_Details O ON E.pk_empid = O.fk_empid
        LEFT JOIN SAL_Salutation_Mst SALU ON E.fK_Salutation_ID = SALU.PK_Salutation_ID
        LEFT JOIN SAL_Designation_Mst DS ON E.fk_desgid = DS.pk_desgid
        LEFT JOIN SAL_Designation_Mst PDS ON E.fk_pdesgid = PDS.pk_desgid
        LEFT JOIN Department_Mst DP ON E.fk_deptid = DP.pk_deptid
        LEFT JOIN SAL_Nature_Mst N ON E.fk_natureid = N.pk_natureid
        LEFT JOIN SAL_Bank_Mst B ON E.fk_bankid = B.pk_bankid
        LEFT JOIN SAL_City_Mst CITY ON E.fk_cityid = CITY.pk_cityid
        LEFT JOIN Location_Mst LOC ON E.fk_locid = LOC.pk_locid
        LEFT JOIN Location_Mst PLOC ON E.postinglocation = PLOC.pk_locid
        LEFT JOIN DDO_Mst DDO ON E.fk_ddoid = DDO.pk_ddoid
        LEFT JOIN DDO_Mst PDDO ON E.postingddo = PDDO.pk_ddoid
        LEFT JOIN Religion_Mst REL ON O.fk_religionid = REL.pk_religionid
        LEFT JOIN SAL_Category_Mst CAT ON O.fk_catid = CAT.pk_catid
        LEFT JOIN GIS_Marital_Status_Mst MAR ON TRY_CONVERT(int, E.martialstatus) = MAR.PK_MS_ID
        LEFT JOIN SAL_Grade_Mst GRD ON E.fk_gradeid = GRD.pk_gradeid
        LEFT JOIN SAL_Quarter_Mst QTR ON O.fk_quarterid = QTR.pk_quarterid
        LEFT JOIN gpf_employee_details GPF ON E.pk_empid = GPF.fk_empid
        LEFT JOIN Sal_ControllingOffice_Mst CTRL ON E.fk_controllingid = CTRL.pk_Controllid
        LEFT JOIN Sal_ControllingOffice_Mst PCTRL ON E.fk_postedcontrollingid = PCTRL.pk_Controllid
        LEFT JOIN Department_Mst P_DEPT ON E.fk_Pdeptid = P_DEPT.pk_deptid
        WHERE E.pk_empid = ?
        """, [empid])
        if basic:
            for k, v in list(basic.items()):
                if isinstance(v, str) and v.strip().lower() in ('none', 'null', '_'):
                    basic[k] = ''
            photo_row = DB.fetch_one(
                "SELECT TOP 1 attachment, filename FROM SAL_EmployeeDocument_Details WHERE fk_empid = ? AND fk_doccatid = 1 AND ISNULL(isactive, 1) = 1 AND attachment IS NOT NULL",
                [empid],
            )
            if photo_row and photo_row.get('attachment'):
                raw = bytes(photo_row['attachment'])
                fn = (photo_row.get('filename') or '').lower()
                mime = 'image/png' if fn.endswith('.png') else 'image/jpeg'
                basic['photo_bytes'] = raw
                basic['photo_data_uri'] = f"data:{mime};base64,{base64.b64encode(raw).decode('ascii')}"
        family = DB.fetch_all("""
        SELECT F.*, R.Relation_name, CONVERT(varchar, F.dob, 103) as dob_fmt
        FROM SAL_EmployeeFamily_Details F
        LEFT JOIN Relation_MST R ON F.fk_relid = R.Pk_Relid
        WHERE F.fk_empid = ?
        """, [empid])
        quals = DB.fetch_all("SELECT * FROM SAL_EmployeeQualification_Details WHERE fk_empid = ?", [empid])
        loans = DB.fetch_all("""
        SELECT H.description as loan_type,
               ISNULL(LD.lamount, 0) as lamount,
               ISNULL(LD.balAmount, 0) as balAmount,
               ISNULL(LD.noOfInstalments, 0) as noOfInstalments,
               ISNULL(LD.InstalmentAmount, 0) as InstalmentAmount,
               ISNULL(LD.leftInstalments, 0) as leftInstalments
        FROM SAL_LoanTransaction_Mst M
        INNER JOIN SAL_LoanTransaction_Details LD ON M.pk_lid = LD.fk_lid
        INNER JOIN SAL_Head_Mst H ON LD.fk_headid = H.pk_headid
        WHERE M.fk_empid = ?
        ORDER BY M.ldated ASC, M.pk_lid ASC
        """, [empid])
        prev_jobs = DB.fetch_all("SELECT *, CONVERT(varchar, fromdate, 103) as from_fmt, CONVERT(varchar, todate, 103) as to_fmt FROM SAL_EmployeePreviousJob_Details WHERE fk_empid = ?", [empid])
        nominees = DB.fetch_all("SELECT * FROM SAL_Salary_Nominee WHERE fk_empid = ?", [empid])
        if not nominees:
            nominees = DB.fetch_all("""
                SELECT N.nameofnominee as NomineeName, ISNULL(R.Relation_name, '') as Ralation,
                       ISNULL(N.share, 0) as SharingPart, ISNULL(H.description, '') as NomineeType
                FROM GPF_EmployeeNominee_Details N
                LEFT JOIN Relation_MST R ON N.relationship = R.Pk_Relid
                LEFT JOIN SAL_Head_Mst H ON N.fk_headid = H.pk_headid
                WHERE N.fk_empid = ?
            """, [empid])
        return {
            'basic': basic,
            'family': family,
            'qualifications': quals,
            'loans': loans,
            'previous_jobs': prev_jobs,
            'nominees': nominees
        }

class EmployeeModel:
    @staticmethod
    def get_employee_full_details(emp_id):
        query = """
        SELECT E.*, O.*,
               E.remarks as emp_remarks,
               E.postinglocation as posted_loc_id,
               E.fk_SubGroupId as scheme_group_id,
               E.fk_anc as scheme_code_id,
               O.NonHau as emp_type_code,
               D.Description as ddo_name, DP.description as dept_name,
               DS.designation as desg_name, DS.designation as designation,
               CTRL.description as ctrl_name, SEC.description as section_name,
               GRD.gradedetails as grade_details,
               LOC.locname as location_name,
               GPF.gpfno,
               GPF.fk_bankid as pf_bank_id,
               GPF.PFType as pftype_code,
               CASE WHEN GPF.PFType = 'G' THEN 'GPF' WHEN GPF.PFType = 'C' THEN 'CPF' WHEN GPF.PFType = 'P' THEN 'NPS' ELSE GPF.PFType END as pftype_desc,
               COALESCE(BAL.ClosingBal, GPF.gpfbal, 0) as gpf_balance,
               LD.InstalmentAmount as gpf_adv_inst,
               SAL.IT as income_tax,
               COALESCE(SHARE.SharePerc, 0) as gpf_share_pct,
               CONVERT(varchar, O.dateofbirth, 23) as dob_fmt,
               CONVERT(varchar, O.dateofbirth, 103) as dob_dmy,
               CONVERT(varchar, O.dateofappointment, 23) as doa_fmt,
               CONVERT(varchar, O.dateofappointment, 103) as doa_dmy,
               CONVERT(varchar, O.dateofjoining, 23) as doj_fmt,
               CONVERT(varchar, O.dateofjoining, 103) as doj_dmy,
               CONVERT(varchar, O.dateOfConfirmation, 23) as doc_fmt,
               CONVERT(varchar, O.dateOfConfirmation, 103) as doc_dmy,
               COALESCE(CONVERT(varchar, O.dateofretirement, 23), CONVERT(varchar, BM.Retirement, 23), CONVERT(varchar, EOMONTH(DATEADD(year, 60, O.dateofbirth)), 23)) as dor_fmt,
               COALESCE(CONVERT(varchar, O.dateofretirement, 103), CONVERT(varchar, BM.Retirement, 103), CONVERT(varchar, EOMONTH(DATEADD(year, 60, O.dateofbirth)), 103)) as dor_dmy,
               CONVERT(varchar, O.dateoflastappointment, 23) as last_doa_fmt,
               CONVERT(varchar, O.dateoflastappointment, 23) as dola_fmt,
               CONVERT(varchar, O.dateoflastappointment, 103) as dola_dmy,
               CONVERT(varchar, O.dateoflastjoining, 23) as last_doj_fmt,
               CONVERT(varchar, O.dateoflastjoining, 23) as dolj_fmt,
               CONVERT(varchar, O.dateoflastjoining, 103) as dolj_dmy,
               CONVERT(varchar, E.incdate, 23) as inc_date_fmt,
               CONVERT(varchar, E.leftdate, 23) as left_date_fmt,
               CONVERT(varchar, E.StopSalEffecDate, 23) as stop_sal_date_fmt,
               CONVERT(varchar, O.QuarterEffecDate, 23) as qtr_eff_date_fmt,
               CONVERT(varchar, FMA.EffectiveDate, 23) as med_eff_date_fmt
        FROM SAL_Employee_Mst E
        LEFT JOIN SAL_EmployeeOther_Details O ON E.pk_empid = O.fk_empid
        LEFT JOIN DDO_Mst D ON E.fk_ddoid = D.pk_ddoid
        LEFT JOIN Department_Mst DP ON E.fk_deptid = DP.pk_deptid
        LEFT JOIN SAL_Designation_Mst DS ON E.fk_desgid = DS.pk_desgid
        LEFT JOIN Sal_ControllingOffice_Mst CTRL ON E.fk_controllingid = CTRL.pk_Controllid
        LEFT JOIN SAL_Section_Mst SEC ON E.fk_sectionid = SEC.pk_sectionid
        LEFT JOIN SAL_Grade_Mst GRD ON E.fk_gradeid = GRD.pk_gradeid
        LEFT JOIN Location_Mst LOC ON E.fk_locid = LOC.pk_locid
        LEFT JOIN (SELECT fk_empid, EffectiveDate, ROW_NUMBER() OVER(PARTITION BY fk_empid ORDER BY EffectiveDate DESC) as rn FROM SAL_FMAeffective_Trn) FMA ON E.pk_empid = FMA.fk_empid AND FMA.rn = 1
        LEFT JOIN gpf_employee_details GPF ON E.pk_empid = GPF.fk_empid
        LEFT JOIN (SELECT fk_empid, ClosingBal, ROW_NUMBER() OVER(PARTITION BY fk_empid ORDER BY fk_finid DESC) as rn FROM GPF_Balance_Mst) BAL ON E.pk_empid = BAL.fk_empid AND BAL.rn = 1
        LEFT JOIN (SELECT M.fk_empid, D.InstalmentAmount, ROW_NUMBER() OVER(PARTITION BY M.fk_empid ORDER BY M.ldated DESC) as rn 
                   FROM SAL_LoanTransaction_Mst M 
                   JOIN SAL_LoanTransaction_Details D ON M.pk_lid = D.fk_lid 
                   WHERE M.fk_headid = 27 AND D.balAmount > 0) LD ON E.pk_empid = LD.fk_empid AND LD.rn = 1
        LEFT JOIN (SELECT fk_empid, IT, ROW_NUMBER() OVER(PARTITION BY fk_empid ORDER BY fk_yearId DESC, fk_monthId DESC, CASE WHEN ISNULL(IT, 0) > 0 THEN 0 ELSE 1 END, pk_salid DESC) as rn FROM SAL_Salary_Master) SAL ON E.pk_empid = SAL.fk_empid AND SAL.rn = 1
        LEFT JOIN (SELECT fk_empid, Retirement, ROW_NUMBER() OVER(PARTITION BY fk_empid ORDER BY pk_GADetail DESC) as rn FROM BMS_BM10_Details) BM ON E.pk_empid = BM.fk_empid AND BM.rn = 1
        LEFT JOIN (
            SELECT fk_empid, SharePerc,
                   ROW_NUMBER() OVER(PARTITION BY fk_empid ORDER BY pk_Id DESC) as rn
            FROM Employee_GPF_Optional_Share
            WHERE fk_finid = (SELECT TOP 1 pk_finid FROM SAL_Financial_Year WHERE active = 'Y' ORDER BY date1 DESC)
              AND ISNULL(Status, 0) = 1
        ) SHARE ON E.pk_empid = SHARE.fk_empid AND SHARE.rn = 1
        WHERE E.pk_empid = ?
        """
        record = DB.fetch_one(query, [emp_id])
        if not record:
            return None

        def fmt_iso(value):
            if value is None or value == '':
                return None
            try:
                from datetime import datetime, date
                if isinstance(value, (datetime, date)):
                    return value.strftime('%Y-%m-%d')
            except Exception:
                pass

            s = str(value).strip()
            if not s:
                return None
            for fmt in ('%Y-%m-%d', '%Y/%m/%d', '%d/%m/%Y', '%d-%m-%Y'):
                try:
                    from datetime import datetime
                    return datetime.strptime(s[:10], fmt).strftime('%Y-%m-%d')
                except Exception:
                    continue
            return s[:10]

        def pick_col(cols, candidates):
            for c in candidates:
                if c in cols:
                    return c
            return None

        # Prefer latest record from SAL_FirstAppointment_Details if those columns exist in this DB.
        try:
            fa_cols = set(DB.get_table_columns('SAL_FirstAppointment_Details'))
        except Exception:
            fa_cols = set()

        appointment_date_col = pick_col(fa_cols, ['AppointmentDate', 'DateofAppointment', 'dateofappointment'])
        joining_date_col = pick_col(fa_cols, ['JoiningDate', 'DateofJoining', 'DateofJoinning', 'dateofjoining'])
        order_no_col = pick_col(fa_cols, ['OrderNo', 'OrderNO', 'Order_No', 'OrderNumber', 'OrderNo1'])
        has_fk_empid = 'fk_empid' in fa_cols

        if has_fk_empid and (appointment_date_col or joining_date_col or order_no_col):
            select_cols = []
            for c in [appointment_date_col, joining_date_col, order_no_col]:
                if c:
                    safe = c.replace(']', ']]')
                    select_cols.append(f'[{safe}]')
            try:
                fa = DB.fetch_one(
                    f"""
                    SELECT TOP 1 {', '.join(select_cols)}
                    FROM SAL_FirstAppointment_Details
                    WHERE fk_empid = ?
                    ORDER BY pk_appointmentid DESC
                    """,
                    [emp_id],
                )
            except Exception:
                fa = None

            if fa:
                if order_no_col and fa.get(order_no_col) not in (None, ''):
                    record['first_order_no'] = fa.get(order_no_col)
                if appointment_date_col and fa.get(appointment_date_col) not in (None, '') and not record.get('doa_fmt'):
                    iso_v = fmt_iso(fa.get(appointment_date_col))
                    record['doa_fmt'] = iso_v
                    if iso_v and len(iso_v) == 10:
                        record['doa_dmy'] = f"{iso_v[8:10]}/{iso_v[5:7]}/{iso_v[0:4]}"
                if joining_date_col and fa.get(joining_date_col) not in (None, '') and not record.get('doj_fmt'):
                    iso_v = fmt_iso(fa.get(joining_date_col))
                    record['doj_fmt'] = iso_v
                    if iso_v and len(iso_v) == 10:
                        record['doj_dmy'] = f"{iso_v[8:10]}/{iso_v[5:7]}/{iso_v[0:4]}"

        # Ensure _dmy date strings are always synced whenever _fmt exists
        for prefix in ('dob', 'doa', 'doj', 'doc', 'dor', 'dola', 'dolj'):
            fmt_v = record.get(f'{prefix}_fmt')
            if fmt_v and not record.get(f'{prefix}_dmy') and len(str(fmt_v)) >= 10:
                s = str(fmt_v)[:10]
                if s[4] == '-' and s[7] == '-':
                    record[f'{prefix}_dmy'] = f"{s[8:10]}/{s[5:7]}/{s[0:4]}"

        # Clean literal 'None' strings from legacy saves
        for k in ('voteridnumber', 'uidnumber', 'technicalQualifications', 'scholarships',
                  'reference', 'remarks', 'econtactnum', 'PersonalEmail', 'txtHusbWifeName', 'height'):
            if isinstance(record.get(k), str) and record[k].strip().lower() in ('none', 'null'):
                record[k] = ''

        # Fallback for order number if we couldn't find it in SAL_FirstAppointment_Details.
        if record.get('first_order_no') in (None, ''):
            for k in ('OrderNo', 'orderno', 'order_no'):
                if record.get(k) not in (None, ''):
                    record['first_order_no'] = record.get(k)
                    break

        if record.get('emp_remarks') not in (None, ''):
            record['remarks'] = record.get('emp_remarks')

        # Resolve Scheme 1 and Scheme 2 metadata (handles legacy non-numeric fk_cSubGroupId like 'VC-3')
        sch1_meta = EmployeeModel.get_scheme_meta(record.get('fk_anc')) if record.get('fk_anc') else None
        sch2_meta = EmployeeModel.get_scheme_meta(record.get('fk_anc_child')) if record.get('fk_anc_child') else None

        sg1 = str(record.get('fk_SubGroupId') or '').strip()
        if (not sg1 or not sg1.isdigit()) and sch1_meta and sch1_meta.get('fk_SchemeGroupId'):
            sg1 = str(sch1_meta['fk_SchemeGroupId'])
        record['first_scheme_group_id'] = sg1
        record['scheme_group_id'] = sg1
        record['scheme1_name'] = f"{sch1_meta['Headcode']} | {sch1_meta['HeadDescription']}" if sch1_meta else ''
        record['scheme1_desc'] = sch1_meta['HeadDescription'] if sch1_meta else ''

        sg2 = str(record.get('fk_cSubGroupId') or '').strip()
        if (not sg2 or not sg2.isdigit()) and sch2_meta and sch2_meta.get('fk_SchemeGroupId'):
            sg2 = str(sch2_meta['fk_SchemeGroupId'])
        record['second_scheme_group_id'] = sg2
        record['scheme2_name'] = f"{sch2_meta['Headcode']} | {sch2_meta['HeadDescription']}" if sch2_meta else ''
        record['scheme2_desc'] = sch2_meta['HeadDescription'] if sch2_meta else ''

        return record

    @staticmethod
    def get_scheme_meta(anc_id):
        if not anc_id:
            return None
        try:
            aid = int(str(anc_id).strip())
        except (TypeError, ValueError):
            return None
        if aid <= 0:
            return None
        return DB.fetch_one("""
            SELECT pk_anc, Headcode, HeadDescription, fk_fundid, fk_SchemeGroupId
            FROM Acct_HeadCode
            WHERE pk_anc = ?
        """, [aid])

    @staticmethod
    def get_next_empcode():
        row = DB.fetch_one("""
            SELECT TOP 1 empcode
            FROM SAL_Employee_Mst
            WHERE empcode LIKE 'HAU[0-9][0-9][0-9][0-9][0-9]%'
            ORDER BY TRY_CAST(SUBSTRING(empcode, 4, 10) AS INT) DESC
        """)
        if row and row.get('empcode'):
            num_part = ''.join(ch for ch in str(row['empcode'])[3:] if ch.isdigit())
            if num_part.isdigit():
                return f"HAU{int(num_part) + 1:05d}"
        return "HAU05064"

    @staticmethod
    def get_all_ddos():
        return DB.fetch_all("SELECT pk_ddoid as id, Description as name FROM DDO_Mst ORDER BY Description")

    @staticmethod
    def get_all_departments():
        return DB.fetch_all("SELECT pk_deptid as id, description as name FROM Department_Mst ORDER BY description")

    @staticmethod
    def get_all_designations():
        return DB.fetch_all("SELECT pk_desgid as id, designation as name FROM SAL_Designation_Mst ORDER BY designation")

    @staticmethod
    def get_current_month_year():
        from datetime import datetime
        now = datetime.now()
        return now.month, now.year

    @staticmethod
    def get_lookups():
        return {
            'salutations': DB.fetch_all("SELECT PK_Salutation_ID as id, Salutation_Name as name FROM SAL_Salutation_Mst ORDER BY name"),
            'categories': DB.fetch_all("SELECT pk_catid as id, category as name FROM SAL_Category_Mst ORDER BY category"),
            'banks': DB.fetch_all("SELECT pk_bankid as id, bankname as name FROM SAL_Bank_Mst ORDER BY bankname"),
            'cities': DB.fetch_all("SELECT pk_cityid as id, cityname as name FROM SAL_City_Mst ORDER BY cityname"),
            'departments': DB.fetch_all("SELECT pk_deptid as id, description as name FROM Department_Mst ORDER BY description"),
            'designations': DB.fetch_all("SELECT pk_desgid as id, designation as name FROM SAL_Designation_Mst ORDER BY designation"),
            'controlling': DB.fetch_all("SELECT pk_Controllid as id, description as name FROM Sal_ControllingOffice_Mst ORDER BY description"),
            'religions': DB.fetch_all("SELECT pk_religionid as id, religiontype as name FROM Religion_Mst ORDER BY religiontype"),
            'maritals': DB.fetch_all("SELECT PK_MS_ID as id, Marital_Status as name FROM GIS_Marital_Status_Mst ORDER BY Marital_Status"),
            'natures': DB.fetch_all("SELECT pk_natureid as id, nature as name FROM SAL_Nature_Mst ORDER BY nature"),
            'sections': DB.fetch_all("SELECT pk_sectionid as id, description as name FROM SAL_Section_Mst ORDER BY description"),
            'locations': DB.fetch_all("SELECT pk_locid as id, locname as name FROM Location_Mst ORDER BY locname"),
            'ddos': DB.fetch_all("SELECT pk_ddoid as id, Description as name FROM DDO_Mst ORDER BY Description"),
            'employees': DB.fetch_all("""
                SELECT E.pk_empid as id,
                E.empname + ' | ' + E.empcode + ' | ' + ISNULL(D.designation, '') as name
                FROM SAL_Employee_Mst E
                LEFT JOIN SAL_Designation_Mst D ON E.fk_desgid = D.pk_desgid
                WHERE E.employeeleftstatus = 'N'
                ORDER BY E.empname
            """)
        }

    @staticmethod
    def get_full_lookups():
        from app.cache import data_cache, cached_call
        return cached_call(data_cache, ('estt_full_lookups',), 300.0, EmployeeModel._load_full_lookups)

    @staticmethod
    def _load_full_lookups():
        try:
            years = DB.fetch_all("SELECT pk_yearID as id, description as name FROM Year_Mst ORDER BY pk_yearID DESC")
        except Exception:
            years = []
        if not years:
            years = [{'id': y, 'name': str(y)} for y in range(2027, 1987, -1)]
        months = [
            {'id': 1, 'name': 'JANUARY'}, {'id': 2, 'name': 'FEBRUARY'}, {'id': 3, 'name': 'MARCH'},
            {'id': 4, 'name': 'APRIL'}, {'id': 5, 'name': 'MAY'}, {'id': 6, 'name': 'JUNE'},
            {'id': 7, 'name': 'JULY'}, {'id': 8, 'name': 'AUGUST'}, {'id': 9, 'name': 'SEPTEMBER'},
            {'id': 10, 'name': 'OCTOBER'}, {'id': 11, 'name': 'NOVEMBER'}, {'id': 12, 'name': 'DECEMBER'},
        ]
        level_types = [
            {'id': 'ACP', 'name': 'ACP Level'},
            {'id': 'FCP', 'name': 'FPL Level'},
            {'id': 'ACADEMIC', 'name': 'Academic Level'},
        ]
        level_numbers = [{'id': '0', 'name': 'DL'}] + [{'id': str(i), 'name': f'L{i}'} for i in range(1, 25)]
        cell_numbers = [{'id': str(i), 'name': str(i)} for i in range(1, 41)]
        return {
            'salutations': DB.fetch_all("SELECT PK_Salutation_ID as id, Salutation_Name as name FROM SAL_Salutation_Mst ORDER BY Salutation_Name"),
            'categories': DB.fetch_all("SELECT pk_catid as id, category as name FROM SAL_Category_Mst ORDER BY category"),
            'religions': DB.fetch_all("SELECT pk_religionid as id, religiontype as name FROM Religion_Mst ORDER BY religiontype"),
            'banks': DB.fetch_all("SELECT pk_bankid as id, bankname as name FROM SAL_Bank_Mst ORDER BY bankname"),
            'nature_types': DB.fetch_all("SELECT pk_natureid as id, nature as name FROM SAL_Nature_Mst ORDER BY nature"),
            'fund_types': DB.fetch_all("SELECT pk_fundid as id, fundtype as name FROM fundtype_master ORDER BY fundtype"),
            'locations': DB.fetch_all("SELECT pk_locid as id, locname as name FROM Location_Mst ORDER BY locname"),
            'controlling_offices': DB.fetch_all("SELECT pk_Controllid as id, description as name FROM Sal_ControllingOffice_Mst ORDER BY description"),
            'ddos': DB.fetch_all("SELECT pk_ddoid as id, Description as name FROM DDO_Mst ORDER BY Description"),
            'departments': DB.fetch_all("SELECT pk_deptid as id, description as name FROM Department_Mst ORDER BY description"),
            'sections': DB.fetch_all("SELECT pk_sectionid as id, description as name FROM SAL_Section_Mst ORDER BY description"),
            'designations': DB.fetch_all("SELECT pk_desgid as id, designation as name FROM SAL_Designation_Mst ORDER BY designation"),
            'cities': DB.fetch_all("SELECT pk_cityid as id, cityname as name FROM SAL_City_Mst ORDER BY cityname"),
            'schemes': DB.fetch_all("SELECT pk_anc as id, Headcode + ' | ' + HeadDescription as name FROM Acct_HeadCode WHERE Active = 1 ORDER BY Headcode, HeadDescription"),
            'scheme_groups': DB.fetch_all("SELECT Pk_SchemeGroupId as id, SchemeGroupName as name FROM BMS_SchemeGroup_Mst ORDER BY SchemeGroupName"),
            'disciplines': DB.fetch_all("SELECT pk_disid as id, discipline as name FROM SAL_Discipline_Mst ORDER BY discipline"),
            'specializations': DB.fetch_all("SELECT Pk_BranchId as id, Branchname as name FROM SMS_BranchMst ORDER BY Branchname"),
            'grades': DB.fetch_all("SELECT pk_gradeid as id, LTRIM(RTRIM(ISNULL(gradedetails, ''))) + '(' + CAST(CAST(ISNULL(gradepay, 0) AS INT) AS VARCHAR) + ')' as name FROM SAL_Grade_Mst ORDER BY gradedetails"),
            'salary_types': DB.fetch_all("SELECT pk_saltypeid as id, saltype as name FROM SAL_SalaryType_Mst ORDER BY orderby"),
            'associations': DB.fetch_all("SELECT PK_Asso_ID as id, Association_Name as name FROM SAL_Association_Mst ORDER BY Association_Name"),
            'quarters': DB.fetch_all("SELECT Q.pk_quarterid as id, LTRIM(RTRIM(ISNULL(Q.quarterno, ''))) + CASE WHEN C.cityname IS NOT NULL THEN ' || ' + C.cityname ELSE '' END as name FROM SAL_Quarter_Mst Q LEFT JOIN SAL_City_Mst C ON Q.fk_cityid = C.pk_cityid ORDER BY Q.quarterno"),
            'genders': DB.fetch_all("SELECT gender as id, (CASE WHEN gender = 'M' THEN 'Male' WHEN gender = 'F' THEN 'Female' ELSE gender END) as name FROM SMS_gender_mst ORDER BY gender"),
            'marital_statuses': DB.fetch_all("SELECT PK_MS_ID as id, Marital_Status as name FROM GIS_Marital_Status_Mst ORDER BY Marital_Status"),
            'years': years,
            'months': months,
            'level_types': level_types,
            'level_numbers': level_numbers,
            'cell_numbers': cell_numbers,
            'employees': DB.fetch_all("""
                SELECT E.pk_empid as id,
                E.empname + ' | ' + E.empcode + ' | ' + ISNULL(D.designation, '') as name
                FROM SAL_Employee_Mst E
                LEFT JOIN SAL_Designation_Mst D ON E.fk_desgid = D.pk_desgid
                WHERE E.employeeleftstatus = 'N'
                ORDER BY E.empname
            """)
        }

    @staticmethod
    def save_demographic_details(data, user_id):
        from app.security import date_id_15, safe_date_iso
        dt_id = date_id_15()
        # Update SAL_Employee_Mst (official_email and father_name when supplied)
        upd_cols = []
        upd_vals = []
        if data.get('official_email') is not None:
            upd_cols.append("email = ?")
            upd_vals.append((data.get('official_email') or '').strip()[:100] or None)
        if data.get('father_name') is not None:
            upd_cols.append("fathername = ?")
            upd_vals.append((data.get('father_name') or '').strip()[:100] or None)
        if upd_cols:
            upd_cols.extend(["fk_updUserID = ?", "fk_updDateID = ?"])
            upd_vals.extend([user_id, dt_id, data['emp_id']])
            DB.execute(f"UPDATE SAL_Employee_Mst SET {', '.join(upd_cols)} WHERE pk_empid = ?", upd_vals)

        existing = DB.fetch_one("SELECT fk_empid FROM SAL_EmployeeOther_Details WHERE fk_empid = ?", [data['emp_id']])

        def nval(k):
            v = data.get(k)
            if isinstance(v, str):
                s = v.strip()
                return None if (not s or s.lower() in ('none', 'null')) else s
            return v if v not in (None, '') else None

        vals = [
            nval('quarter_id'), nval('joining_location'), nval('joining_desg_id'),
            nval('religion_id') or 'RG-1', nval('gender'), nval('category_id') or 'CA-1',
            nval('mother_name'), safe_date_iso(data.get('doa')), safe_date_iso(data.get('doj')),
            safe_date_iso(data.get('doc')), safe_date_iso(data.get('dor')),
            safe_date_iso(data.get('dola')), safe_date_iso(data.get('dolj')),
            nval('corres_address'), nval('permanent_address'), nval('father_address'),
            nval('contact1'), nval('contact2'), nval('mobile'),
            nval('personal_email'), nval('voter_id'), nval('uid_no'),
            nval('tech_qualification'), nval('height'), nval('scholarship'),
            nval('identification_mark'), nval('remarks'), nval('reference'),
            nval('spouse_name'), user_id, dt_id
        ]

        if existing:
            update_sql = """
                UPDATE SAL_EmployeeOther_Details SET
                fk_quarterid = ?, joininglocation = ?, fk_desgid_j = ?, fk_religionid = ?,
                gender = ?, fk_catid = ?, mothername = ?,
                dateofappointment = COALESCE(?, dateofappointment),
                dateofjoining = COALESCE(?, dateofjoining),
                dateOfConfirmation = COALESCE(?, dateOfConfirmation),
                dateofretirement = COALESCE(?, dateofretirement),
                dateoflastappointment = ?, dateoflastjoining = ?,
                corresAddress = ?, permanentAddress = ?, FatherAddress = ?,
                corresContactNo = ?, permanentContactNo = ?, econtactnum = ?,
                PersonalEmail = ?, voteridnumber = ?, uidnumber = ?,
                technicalQualifications = ?, height = ?, scholarships = ?,
                IdentificationMarks = ?, remarks = ?, reference = ?,
                txtHusbWifeName = ?, fk_updUserID = ?, fk_updDateID = ?
                WHERE fk_empid = ?
            """
            return DB.execute(update_sql, vals + [data['emp_id']])
        else:
            insert_sql = """
                INSERT INTO SAL_EmployeeOther_Details (
                    fk_quarterid, joininglocation, fk_desgid_j, fk_religionid,
                    gender, fk_catid, mothername, dateofappointment,
                    dateofjoining, dateOfConfirmation, dateofretirement,
                    dateoflastappointment, dateoflastjoining,
                    corresAddress, permanentAddress, FatherAddress,
                    corresContactNo, permanentContactNo, econtactnum,
                    PersonalEmail, voteridnumber, uidnumber,
                    technicalQualifications, height, scholarships,
                    IdentificationMarks, remarks, reference,
                    txtHusbWifeName, fk_updUserID, fk_updDateID, fk_empid, dateofbirth
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ISNULL(?, '1980-01-01'))
            """
            return DB.execute(insert_sql, vals + [data['emp_id'], safe_date_iso(data.get('dob'))])

    @staticmethod
    def save_employee(data, user_id):
        emp_id = data.get('edit_id')
        
        # Mapping form fields to DB columns
        mst_fields = {
            'fk_salutation_id': data.get('salutation_id'),
            'empname': data.get('empname'),
            'manualempcode': data.get('manualcode'),
            'fathername': data.get('fathername'),
            'idcard': data.get('idcard'),
            'email': data.get('email'),
            'panno': data.get('panno'),
            'AadhaarNo': data.get('aadhaar'),
            'ecrno': data.get('ecrno'),
            'ecrpageno': data.get('ecrpage'),
            'LibraryCardNo': data.get('library_card'),
            'remarks': data.get('remarks'),
            'bankaccountno': data.get('account_no'),
            'fk_bankid': data.get('bank_id'),
            'paymode': data.get('pay_mode'),
            'fk_controllingid': data.get('ctrl_id'),
            'fk_postedcontrollingid': data.get('posted_ctrl_id'),
            'fk_ddoid': data.get('ddo_id'),
            'postingddo': data.get('posted_ddo_id'),
            'fk_locid': data.get('loc_id'),
            'postinglocation': data.get('posted_loc_id'),
            'fk_deptid': data.get('dept_id'),
            'fk_Pdeptid': data.get('posted_dept_id'),
            'fk_sectionid': data.get('section_id'),
            'fk_postedsectionid': data.get('posted_section_id'),
            'fk_natureid': data.get('nature_id'),
            'fk_fundid': data.get('fund_id'),
            'fk_anc': data.get('scheme_id'),
            'reportingto': data.get('reporting_to'),
            'incdate': data.get('inc_due_date'),
            'mbfno': data.get('welfare_no'),
            'pfileno': data.get('pf_no'),
            'pgteachercode': data.get('pg_teacher_code'),
            'sipremno': data.get('si_prem_no'),
            'fK_Asso_ID': data.get('asso_id'),
            'addcharge': data.get('add_charge'),
            'typeofallowance': data.get('med_type'),
            'fk_saltypeid': data.get('sal_type_id'),
            'fk_desgid': data.get('desg_id'),
            'fk_pdesgid': data.get('posted_desg_id'),
            'fK_DesignspecId': data.get('spec_id'),
            'fK_PDesignspecId': data.get('posted_spec_id'),
            'fk_gradeid': data.get('grade_id'),
            'fk_cgradeid': data.get('curr_grade_id'),
            'level_type': data.get('level_type'),
            'level_name': data.get('level_number'),
            'cell_number': data.get('cell_number'),
            'gradepay': data.get('grade_pay'),
            'cgradepay': data.get('curr_grade_pay'),
            'fk_pid': data.get('pf_type_id'),
            'fk_quarterid': data.get('quarter_id'),
            'curbasic': data.get('basic'),
            'fk_updUserID': user_id,
            'fk_updDateID': 'GETDATE()'
        }

        if emp_id:
            # Update SAL_Employee_Mst
            update_parts = []
            params = []
            for col, val in mst_fields.items():
                if col == 'fk_updDateID':
                    update_parts.append(f"{col} = GETDATE()")
                else:
                    update_parts.append(f"{col} = ?")
                    params.append(val)
            
            sql = f"UPDATE SAL_Employee_Mst SET {', '.join(update_parts)} WHERE pk_empid = ?"
            params.append(emp_id)
            DB.execute(sql, params)
            
            # Update/Insert into SAL_EmployeeOther_Details
            other_fields = {
                'gender': data.get('gender'),
                'fk_catid': data.get('cat_id'),
                'fk_religionid': data.get('rel_id'),
                'martialstatus': data.get('marital_id'),
                'dob': data.get('dob'),
                'dateofappointment': data.get('doa'),
                'dateofjoining': data.get('doj'),
                'fk_disid': data.get('dis_id'),
                'dateofretirement': data.get('dor'),
                'employeeleftstatus': data.get('left_status'),
                'leftreason': data.get('left_reason'),
                'leftdate': data.get('left_date'),
                'leftremarks': data.get('left_remarks'),
                'fk_updUserID': user_id,
                'fk_updDateID': 'GETDATE()'
            }
            
            # Use specific table for other details if applicable, but usually some fields are in Mst and some in Other.
            # In HAU schema, many demographic fields are in Other.
            
        else:
            # Insert logic...
            pass

    @staticmethod
    def _build_employee_detailed_where(filters, retired_only=False):
        left_flag = 'Y' if retired_only else 'N'
        where = " WHERE ISNULL(E.employeeleftstatus, 'N') = ? "
        params = [left_flag]

        if filters.get('empcode'):
            where += " AND E.empcode LIKE ? "
            params.append(f"%{filters['empcode']}%")
        if filters.get('manual_empcode'):
            where += " AND E.manualempcode LIKE ? "
            params.append(f"%{filters['manual_empcode']}%")
        if filters.get('empname'):
            where += " AND E.empname LIKE ? "
            params.append(f"%{filters['empname']}%")
        if filters.get('dept_id'):
            where += " AND E.fk_deptid = ? "
            params.append(filters['dept_id'])
        if filters.get('desg_id'):
            where += " AND E.fk_desgid = ? "
            params.append(filters['desg_id'])
        if filters.get('ctrl_id'):
            where += " AND E.fk_controllingid = ? "
            params.append(filters['ctrl_id'])
        if filters.get('loc_id'):
            where += " AND E.fk_locid = ? "
            params.append(filters['loc_id'])
        if filters.get('ddo_id'):
            where += " AND E.fk_ddoid = ? "
            params.append(filters['ddo_id'])
        if filters.get('nature_id'):
            where += " AND E.fk_natureid = ? "
            params.append(filters['nature_id'])
        if filters.get('section_id'):
            where += " AND E.fk_sectionid = ? "
            params.append(filters['section_id'])
        if filters.get('fund_id'):
            where += " AND E.fk_fundid = ? "
            params.append(filters['fund_id'])
        if filters.get('city_id'):
            where += " AND E.fk_cityid = ? "
            params.append(filters['city_id'])
        if filters.get('scheme_group'):
            where += " AND E.fk_SubGroupId = ? "
            params.append(filters['scheme_group'])
        if filters.get('scheme_id'):
            where += " AND E.fk_anc = ? "
            params.append(filters['scheme_id'])
        if filters.get('med_type'):
            where += " AND E.typeofallowance = ? "
            params.append(filters['med_type'])

        status = (filters.get('status') or 'A').strip()
        if status == 'T':
            where += " AND E.transferstatus = 1 "
        elif status == 'S':
            where += " AND E.suspended = 1 "

        return where, params

    @staticmethod
    def count_employees_detailed(filters, retired_only=False):
        where, params = EmployeeModel._build_employee_detailed_where(filters, retired_only=retired_only)
        return DB.fetch_scalar(f"SELECT COUNT(*) FROM SAL_Employee_Mst E {where}", params) or 0

    @staticmethod
    def search_employees_detailed(filters, sql_limit="", retired_only=False):
        where, params = EmployeeModel._build_employee_detailed_where(filters, retired_only=retired_only)

        sort_col = filters.get('sort_by', 'manualempcode')
        valid_sorts = ['manualempcode', 'empname', 'fk_locid', 'fk_deptid', 'fk_desgid', 'fk_natureid', 'fk_cityid']
        if sort_col not in valid_sorts:
            sort_col = 'manualempcode'

        query = f"""
            SELECT E.pk_empid as id, E.empcode, E.manualempcode,
                   LTRIM(RTRIM(ISNULL(S.Salutation_Name, '') + ' ' + ISNULL(E.empname, ''))) as empname,
                   COALESCE(NULLIF(LTRIM(RTRIM(ISNULL(DDO.Description, ''))), ''), C.description) as ctrl_name,
                   D.description as dept_name,
                   DS.designation,
                   COALESCE(NULLIF(LTRIM(RTRIM(ISNULL(PDDO.Description, ''))), ''), '-') as posted_dept_name
            FROM SAL_Employee_Mst E
            LEFT JOIN SAL_Salutation_Mst S ON E.fK_Salutation_ID = S.PK_Salutation_ID
            LEFT JOIN DDO_Mst DDO ON E.fk_ddoid = DDO.pk_ddoid
            LEFT JOIN DDO_Mst PDDO ON E.postingddo = PDDO.pk_ddoid
            LEFT JOIN Sal_ControllingOffice_Mst C ON E.fk_controllingid = C.pk_Controllid
            LEFT JOIN Department_Mst D ON E.fk_deptid = D.pk_deptid
            LEFT JOIN SAL_Designation_Mst DS ON E.fk_desgid = DS.pk_desgid
            {where}
            ORDER BY E.{sort_col}, E.pk_empid
            {sql_limit}
        """
        return DB.fetch_all(query, params)

    @staticmethod
    def _apply_emp_deduction_overlays_and_totals(emp_id, earning_heads, deduction_heads, edit_data=None, is_primary_scheme=True):
        """
        Overlay active non-suppressed Loan instalments (SAL_LoanTransaction_Mst/Details)
        and Insurance instalments (SAL_InsuranceTransaction_Details) onto deduction_heads,
        filter Loan/Advance/Insurance heads (deductiontype IN ('A', 'L', 'I')) so ONLY
        those active for the employee appear (matching live SAL_Employee_Mst.aspx: 20
        standard heads + active loans/insurances, e.g. 22 rows for HAU00212), and compute
        Total Earnings, Income Tax, Total Deductions, and Net Pay matching live:
          - Heads with SAL_Head_Mst.blocksummation = 1 (GPF/CPF/NPS Contribution) are
            displayed in the grid but EXCLUDED from summation.
          - Income Tax (from SAL_Salary_Master.IT) is INCLUDED in Total Deductions and
            subtracted in Net Pay.
        """
        loan_map = {}
        ins_map = {}
        if emp_id and is_primary_scheme:
            loan_rows = DB.fetch_all('''
                SELECT COALESCE(D.fk_headid, M.fk_headid) AS head_id,
                       M.pk_lid AS ref_id,
                       CASE WHEN D.balAmount < D.InstalmentAmount THEN D.balAmount ELSE D.InstalmentAmount END AS inst_amt,
                       CONVERT(varchar, M.ldated, 23) AS eff_dt
                FROM SAL_LoanTransaction_Mst M
                INNER JOIN SAL_LoanTransaction_Details D ON M.pk_lid = D.fk_lid
                WHERE M.fk_empid = ?
                  AND ISNULL(D.suppress, 0) = 0
                  AND ISNULL(D.balAmount, 0) > 0
                  AND ISNULL(D.InstalmentAmount, 0) > 0
                ORDER BY M.ldated ASC, M.pk_lid ASC
            ''', [emp_id])
            for r in loan_rows:
                if r.get('head_id') is not None:
                    loan_map.setdefault(int(r['head_id']), []).append(r)

            ins_rows = DB.fetch_all('''
                SELECT I.fk_headid AS head_id,
                       I.pk_insid AS ref_id,
                       ISNULL(I.monthlyInstalment, 0) AS inst_amt,
                       CONVERT(varchar, I.LastInsDate, 23) AS eff_dt
                FROM SAL_InsuranceTransaction_Details I
                WHERE I.fk_empid = ?
                  AND ISNULL(I.suppress, 0) = 0
                  AND ISNULL(I.monthlyInstalment, 0) > 0
                  AND (I.LastInsDate IS NULL OR I.LastInsDate >= GETDATE())
                ORDER BY I.dated ASC, I.pk_insid ASC
            ''', [emp_id])
            for r in ins_rows:
                if r.get('head_id') is not None:
                    ins_map.setdefault(int(r['head_id']), []).append(r)

        filtered_deductions = []
        for h in deduction_heads:
            hid = int(h.get('head_id') or 0)
            dtype = (h.get('deductiontype') or '').strip().upper()
            if hid in loan_map:
                for lr in loan_map[hid]:
                    row_h = dict(h)
                    row_h['amount'] = lr['inst_amt']
                    if lr.get('eff_dt'):
                        row_h['effect_date'] = lr['eff_dt']
                    filtered_deductions.append(row_h)
            elif hid in ins_map:
                for ir in ins_map[hid]:
                    row_h = dict(h)
                    row_h['amount'] = ir['inst_amt']
                    if ir.get('eff_dt'):
                        row_h['effect_date'] = ir['eff_dt']
                    filtered_deductions.append(row_h)
            elif dtype in ('A', 'L', 'I'):
                # Only include Advance/Loan/Insurance heads when employee has an active loan/insurance
                # (or an explicit non-zero saved row in SAL_EmployeeHead_Details)
                if h.get('has_emp_row') and float(h.get('amount') or 0) > 0:
                    filtered_deductions.append(h)
            else:
                filtered_deductions.append(h)

        total_earnings = sum(float(h.get('amount') or 0) for h in earning_heads if not h.get('blocksummation'))
        ded_heads_total = sum(float(h.get('amount') or 0) for h in filtered_deductions if not h.get('blocksummation'))
        income_tax = float((edit_data or {}).get('income_tax') or 0.0) if is_primary_scheme else 0.0
        # Include Income Tax in Total Deductions unless head_id 130 is already summed in deduction_heads
        has_active_it_head = any(int(h.get('head_id') or 0) == 130 and not h.get('blocksummation') for h in filtered_deductions)
        total_deductions = ded_heads_total if has_active_it_head else (ded_heads_total + income_tax)
        net_pay = total_earnings - total_deductions
        return filtered_deductions, total_earnings, total_deductions, income_tax, net_pay

    @staticmethod
    def get_employee_salary_heads(emp_id=None, edit_data=None):
        if emp_id:
            all_heads = DB.fetch_all('''
                SELECT H.pk_headid as head_id, H.description, H.headtype, H.mapping,
                       ISNULL(H.deductiontype, '') as deductiontype,
                       ISNULL(H.blocksummation, 0) as blocksummation,
                       CASE WHEN EH.fk_headid IS NOT NULL THEN 1 ELSE 0 END as has_emp_row,
                       EH.amount, CONVERT(varchar, EH.effectdate, 23) as effect_date,
                       EH.ismanual, EH.fk_anc
                FROM SAL_Head_Mst H
                LEFT JOIN SAL_EmployeeHead_Details EH
                  ON EH.fk_headid = H.pk_headid AND EH.fk_empid = ?
                WHERE H.headtype IN ('E', 'D') AND ISNULL(H.active, 'Y') = 'Y'
                ORDER BY H.headtype DESC, H.displayorder, H.description, EH.Pk_EmpHeadId ASC
            ''', [emp_id])
        else:
            all_heads = DB.fetch_all('''
                SELECT H.pk_headid as head_id, H.description, H.headtype, H.mapping,
                       ISNULL(H.deductiontype, '') as deductiontype,
                       ISNULL(H.blocksummation, 0) as blocksummation,
                       0 as has_emp_row,
                       CAST(NULL AS DECIMAL(18,2)) as amount,
                       CAST(NULL AS VARCHAR(20)) as effect_date,
                       CAST(0 AS BIT) as ismanual,
                       CAST(NULL AS INT) as fk_anc
                FROM SAL_Head_Mst H
                WHERE H.headtype IN ('E', 'D') AND ISNULL(H.active, 'Y') = 'Y'
                ORDER BY H.headtype DESC, H.displayorder, H.description
            ''')
        earning_heads = [h for h in all_heads if h.get('headtype') == 'E']
        deduction_heads = [h for h in all_heads if h.get('headtype') == 'D']

        deduction_heads, total_earnings, total_deductions, income_tax, net_pay = (
            EmployeeModel._apply_emp_deduction_overlays_and_totals(
                emp_id, earning_heads, deduction_heads, edit_data=edit_data, is_primary_scheme=True
            )
        )
        return earning_heads, deduction_heads, total_earnings, total_deductions, income_tax, net_pay

    @staticmethod
    def delete_employee(emp_id):
        eid = (emp_id or '').strip()
        if not eid:
            return False, 'Invalid employee ID.'
        exists = DB.fetch_scalar("SELECT COUNT(*) FROM SAL_Employee_Mst WHERE pk_empid = ?", [eid]) or 0
        if not exists:
            return False, 'Employee record not found.'
        for tbl, col, label in (
            ('SAL_Salary_Master', 'fk_empid', 'salary bill'),
            ('SAL_Attendance_Details', 'fk_empid', 'attendance'),
            ('SAL_LoanTransaction_Mst', 'fk_empid', 'loan transaction'),
            ('GPF_Balance_Mst', 'fk_empid', 'GPF balance'),
        ):
            try:
                cnt = DB.fetch_scalar(f"SELECT COUNT(*) FROM {tbl} WHERE {col} = ?", [eid]) or 0
                if cnt > 0:
                    return False, f'Cannot delete employee: linked {label} records exist ({cnt}).'
            except Exception:
                continue
        try:
            DB.execute("DELETE FROM SAL_EmployeeHead_Details WHERE fk_empid = ?", [eid])
            DB.execute("DELETE FROM gpf_employee_details WHERE fk_empid = ?", [eid])
            DB.execute("DELETE FROM SAL_FMAeffective_Trn WHERE fk_empid = ?", [eid])
            DB.execute("DELETE FROM SAL_EmployeeOther_Details WHERE fk_empid = ?", [eid])
            DB.execute("DELETE FROM SAL_Employee_Mst WHERE pk_empid = ?", [eid])
            return True, 'Employee deleted successfully.'
        except Exception as e:
            return False, f'Cannot delete employee because dependent records exist ({e}).'

    @staticmethod
    def _build_scheme_wise_where(filters):
        where = " WHERE ISNULL(E.employeeleftstatus, 'N') = 'N' "
        params = []

        if filters.get('empcode'):
            where += " AND E.empcode LIKE ? "
            params.append(f"%{filters['empcode']}%")
        if filters.get('manual_empcode'):
            where += " AND E.manualempcode LIKE ? "
            params.append(f"%{filters['manual_empcode']}%")
        if filters.get('empname'):
            where += " AND E.empname LIKE ? "
            params.append(f"%{filters['empname']}%")
        if filters.get('dept_id'):
            where += " AND E.fk_deptid = ? "
            params.append(filters['dept_id'])
        if filters.get('desg_id'):
            where += " AND E.fk_desgid = ? "
            params.append(filters['desg_id'])
        if filters.get('ctrl_id'):
            where += " AND E.fk_controllingid = ? "
            params.append(filters['ctrl_id'])
        if filters.get('loc_id'):
            where += " AND E.fk_locid = ? "
            params.append(filters['loc_id'])
        if filters.get('ddo_id'):
            where += " AND E.fk_ddoid = ? "
            params.append(filters['ddo_id'])
        if filters.get('nature_id'):
            where += " AND E.fk_natureid = ? "
            params.append(filters['nature_id'])
        if filters.get('section_id'):
            where += " AND E.fk_sectionid = ? "
            params.append(filters['section_id'])
        if filters.get('city_id'):
            where += " AND E.fk_cityid = ? "
            params.append(filters['city_id'])
        if filters.get('med_type'):
            where += " AND E.typeofallowance = ? "
            params.append(filters['med_type'])

        status = (filters.get('status') or 'A').strip()
        if status == 'T':
            where += " AND E.transferstatus = 1 "
        elif status == 'S':
            where += " AND E.suspended = 1 "

        return where, params

    @staticmethod
    def _scheme_wise_row_filters(filters):
        rwhere = " WHERE 1=1 "
        rparams = []
        if filters.get('fund_id'):
            rwhere += " AND row_fund_id = ? "
            rparams.append(filters['fund_id'])
        if filters.get('scheme_group'):
            rwhere += " AND (CAST(row_group_id AS VARCHAR(20)) = ? OR CAST(acct_group_id AS VARCHAR(20)) = ?) "
            rparams.extend([filters['scheme_group'], filters['scheme_group']])
        if filters.get('scheme_id'):
            rwhere += " AND CAST(scheme_anc AS VARCHAR(20)) = ? "
            rparams.append(filters['scheme_id'])
        return rwhere, rparams

    @staticmethod
    def _build_scheme_wise_source_sql(filters, two_scheme_only=True):
        emp_where, emp_params = EmployeeModel._build_scheme_wise_where(filters)
        row_where, row_params = EmployeeModel._scheme_wise_row_filters(filters)

        if two_scheme_only:
            base_cond = emp_where + " AND E.fk_anc IS NOT NULL AND E.fk_anc <> 0 AND E.fk_anc_child IS NOT NULL AND E.fk_anc_child <> 0 "
            union_sql = f"""
                SELECT E.pk_empid as id, E.empcode, E.manualempcode,
                       LTRIM(RTRIM(ISNULL(S.Salutation_Name, '') + ' ' + ISNULL(E.empname, ''))) as empname,
                       E.fk_locid, E.fk_deptid, E.fk_desgid, E.fk_natureid, E.fk_cityid,
                       COALESCE(NULLIF(LTRIM(RTRIM(ISNULL(DDO.Description, ''))), ''), C.description) as ctrl_name,
                       D.description as dept_name,
                       DS.designation,
                       COALESCE(NULLIF(LTRIM(RTRIM(ISNULL(PDDO.Description, ''))), ''), PC.description, PD.description, '-') as posted_dept_name,
                       E.fk_anc as scheme_anc, A.HeadDescription as scheme_name, A.Headcode as scheme_code,
                       E.fk_fundid as row_fund_id, E.fk_SubGroupId as row_group_id,
                       A.fk_SchemeGroupId as acct_group_id, 1 as scheme_slot
                FROM SAL_Employee_Mst E
                LEFT JOIN SAL_Salutation_Mst S ON E.fK_Salutation_ID = S.PK_Salutation_ID
                LEFT JOIN DDO_Mst DDO ON E.fk_ddoid = DDO.pk_ddoid
                LEFT JOIN DDO_Mst PDDO ON E.postingddo = PDDO.pk_ddoid
                LEFT JOIN Sal_ControllingOffice_Mst C ON E.fk_controllingid = C.pk_Controllid
                LEFT JOIN Sal_ControllingOffice_Mst PC ON E.fk_postedcontrollingid = PC.pk_Controllid
                LEFT JOIN Department_Mst D ON E.fk_deptid = D.pk_deptid
                LEFT JOIN Department_Mst PD ON E.fk_Pdeptid = PD.pk_deptid
                LEFT JOIN SAL_Designation_Mst DS ON E.fk_desgid = DS.pk_desgid
                LEFT JOIN Acct_HeadCode A ON E.fk_anc = A.pk_anc
                {base_cond}
                  AND EXISTS (SELECT 1 FROM SAL_EmployeeHead_Details SH WHERE SH.fk_empid = E.pk_empid AND SH.fk_anc = E.fk_anc)
                UNION ALL
                SELECT E.pk_empid as id, E.empcode, E.manualempcode,
                       LTRIM(RTRIM(ISNULL(S.Salutation_Name, '') + ' ' + ISNULL(E.empname, ''))) as empname,
                       E.fk_locid, E.fk_deptid, E.fk_desgid, E.fk_natureid, E.fk_cityid,
                       COALESCE(NULLIF(LTRIM(RTRIM(ISNULL(DDO.Description, ''))), ''), C.description) as ctrl_name,
                       D.description as dept_name,
                       DS.designation,
                       COALESCE(NULLIF(LTRIM(RTRIM(ISNULL(PDDO.Description, ''))), ''), PC.description, PD.description, '-') as posted_dept_name,
                       E.fk_anc_child as scheme_anc, A2.HeadDescription as scheme_name, A2.Headcode as scheme_code,
                       COALESCE(E.fk_cfundid, A2.fk_fundid) as row_fund_id, E.fk_cSubGroupId as row_group_id,
                       A2.fk_SchemeGroupId as acct_group_id, 2 as scheme_slot
                FROM SAL_Employee_Mst E
                LEFT JOIN SAL_Salutation_Mst S ON E.fK_Salutation_ID = S.PK_Salutation_ID
                LEFT JOIN DDO_Mst DDO ON E.fk_ddoid = DDO.pk_ddoid
                LEFT JOIN DDO_Mst PDDO ON E.postingddo = PDDO.pk_ddoid
                LEFT JOIN Sal_ControllingOffice_Mst C ON E.fk_controllingid = C.pk_Controllid
                LEFT JOIN Sal_ControllingOffice_Mst PC ON E.fk_postedcontrollingid = PC.pk_Controllid
                LEFT JOIN Department_Mst D ON E.fk_deptid = D.pk_deptid
                LEFT JOIN Department_Mst PD ON E.fk_Pdeptid = PD.pk_deptid
                LEFT JOIN SAL_Designation_Mst DS ON E.fk_desgid = DS.pk_desgid
                LEFT JOIN Acct_HeadCode A2 ON E.fk_anc_child = A2.pk_anc
                {base_cond}
                  AND E.fk_anc_child <> E.fk_anc
                  AND EXISTS (SELECT 1 FROM SAL_EmployeeHead_Details SH WHERE SH.fk_empid = E.pk_empid AND SH.fk_anc = E.fk_anc_child)
            """
            params = emp_params + emp_params + row_params
        else:
            union_sql = f"""
                SELECT E.pk_empid as id, E.empcode, E.manualempcode,
                       LTRIM(RTRIM(ISNULL(S.Salutation_Name, '') + ' ' + ISNULL(E.empname, ''))) as empname,
                       E.fk_locid, E.fk_deptid, E.fk_desgid, E.fk_natureid, E.fk_cityid,
                       C.description as ctrl_name, D.description as dept_name,
                       DS.designation, COALESCE(PC.description, PD.description) as posted_dept_name,
                       E.fk_anc as scheme_anc, A.HeadDescription as scheme_name, A.Headcode as scheme_code,
                       E.fk_fundid as row_fund_id, E.fk_SubGroupId as row_group_id,
                       A.fk_SchemeGroupId as acct_group_id, 1 as scheme_slot
                FROM SAL_Employee_Mst E
                LEFT JOIN SAL_Salutation_Mst S ON E.fK_Salutation_ID = S.PK_Salutation_ID
                LEFT JOIN Sal_ControllingOffice_Mst C ON E.fk_controllingid = C.pk_Controllid
                LEFT JOIN Sal_ControllingOffice_Mst PC ON E.fk_postedcontrollingid = PC.pk_Controllid
                LEFT JOIN Department_Mst D ON E.fk_deptid = D.pk_deptid
                LEFT JOIN Department_Mst PD ON E.fk_Pdeptid = PD.pk_deptid
                LEFT JOIN SAL_Designation_Mst DS ON E.fk_desgid = DS.pk_desgid
                LEFT JOIN Acct_HeadCode A ON E.fk_anc = A.pk_anc
                {emp_where}
            """
            params = emp_params + row_params

        return union_sql, row_where, params

    @staticmethod
    def count_employees_scheme_wise(filters):
        union_sql, row_where, params = EmployeeModel._build_scheme_wise_source_sql(filters, two_scheme_only=True)
        return DB.fetch_scalar(f"SELECT COUNT(*) FROM ({union_sql}) T {row_where}", params) or 0

    @staticmethod
    def search_employees_scheme_wise(filters, sql_limit=""):
        sort_col = filters.get('sort_by', 'manualempcode')
        valid_sorts = ['manualempcode', 'empname', 'fk_locid', 'fk_deptid', 'fk_desgid', 'fk_natureid', 'fk_cityid']
        if sort_col not in valid_sorts:
            sort_col = 'manualempcode'

        union_sql, row_where, params = EmployeeModel._build_scheme_wise_source_sql(filters, two_scheme_only=True)
        return DB.fetch_all(
            f"SELECT * FROM ({union_sql}) T {row_where} ORDER BY T.{sort_col}, T.id, T.scheme_slot {sql_limit}",
            params,
        )

    @staticmethod
    def get_employee_scheme_heads(emp_id=None, scheme_anc=None, edit_data=None):
        """
        Fetch Earnings & Deductions heads strictly scoped to one scheme (fk_anc) for two-scheme employees.
        Deduplicates legacy duplicate rows via ROW_NUMBER() and avoids double-applying GPF Advance / IT
        onto the secondary scheme.
        """
        anc_int = None
        if scheme_anc not in (None, ''):
            try:
                anc_int = int(str(scheme_anc).strip())
            except (TypeError, ValueError):
                anc_int = None

        # Determine if editing primary scheme (only apply loan/IT overlays on primary scheme, never double-charge secondary)
        primary_anc = None
        if edit_data and edit_data.get('fk_anc') not in (None, ''):
            try:
                primary_anc = int(str(edit_data['fk_anc']).strip())
            except (TypeError, ValueError):
                primary_anc = None
        is_primary_scheme = (anc_int is None) or (primary_anc is None) or (anc_int == primary_anc)

        if emp_id and anc_int:
            if is_primary_scheme:
                all_heads = DB.fetch_all('''
                    ;WITH ScopedHeads AS (
                        SELECT fk_headid, amount, effectdate, ismanual,
                               ROW_NUMBER() OVER (
                                   PARTITION BY fk_headid
                                   ORDER BY CASE WHEN fk_anc = ? THEN 0 ELSE 1 END, Pk_EmpHeadId DESC
                               ) as rn
                        FROM SAL_EmployeeHead_Details
                        WHERE fk_empid = ? AND (fk_anc = ? OR fk_anc IS NULL)
                    )
                    SELECT H.pk_headid as head_id,
                           COALESCE(NULLIF(LTRIM(RTRIM(H.shortdesc)), ''), H.description) as short_desc,
                           H.description, H.headtype,
                           ISNULL(H.deductiontype, '') as deductiontype,
                           ISNULL(H.blocksummation, 0) as blocksummation,
                           CASE WHEN EH.fk_headid IS NOT NULL THEN 1 ELSE 0 END as has_emp_row,
                           CASE WHEN UPPER(ISNULL(H.mapping, '')) IN ('Y', 'YES', '1', 'TRUE') THEN 'YES' ELSE 'NO' END as mapping,
                           EH.amount, CONVERT(varchar, EH.effectdate, 23) as effect_date,
                           EH.ismanual
                    FROM SAL_Head_Mst H
                    LEFT JOIN ScopedHeads EH
                      ON EH.fk_headid = H.pk_headid AND EH.rn = 1
                    WHERE H.headtype IN ('E', 'D') AND ISNULL(H.active, 'Y') = 'Y'
                    ORDER BY H.headtype DESC, H.displayorder, H.description
                ''', [anc_int, emp_id, anc_int])
            else:
                all_heads = DB.fetch_all('''
                    ;WITH ScopedHeads AS (
                        SELECT fk_headid, amount, effectdate, ismanual,
                               ROW_NUMBER() OVER (PARTITION BY fk_headid ORDER BY Pk_EmpHeadId DESC) as rn
                        FROM SAL_EmployeeHead_Details
                        WHERE fk_empid = ? AND fk_anc = ?
                    )
                    SELECT H.pk_headid as head_id,
                           COALESCE(NULLIF(LTRIM(RTRIM(H.shortdesc)), ''), H.description) as short_desc,
                           H.description, H.headtype,
                           ISNULL(H.deductiontype, '') as deductiontype,
                           ISNULL(H.blocksummation, 0) as blocksummation,
                           CASE WHEN EH.fk_headid IS NOT NULL THEN 1 ELSE 0 END as has_emp_row,
                           CASE WHEN UPPER(ISNULL(H.mapping, '')) IN ('Y', 'YES', '1', 'TRUE') THEN 'YES' ELSE 'NO' END as mapping,
                           EH.amount, CONVERT(varchar, EH.effectdate, 23) as effect_date,
                           EH.ismanual
                    FROM SAL_Head_Mst H
                    LEFT JOIN ScopedHeads EH
                      ON EH.fk_headid = H.pk_headid AND EH.rn = 1
                    WHERE H.headtype IN ('E', 'D') AND ISNULL(H.active, 'Y') = 'Y'
                    ORDER BY H.headtype DESC, H.displayorder, H.description
                ''', [emp_id, anc_int])
        elif emp_id:
            all_heads = DB.fetch_all('''
                ;WITH ScopedHeads AS (
                    SELECT fk_headid, amount, effectdate, ismanual,
                           ROW_NUMBER() OVER (PARTITION BY fk_headid ORDER BY CASE WHEN fk_anc IS NOT NULL THEN 0 ELSE 1 END, Pk_EmpHeadId DESC) as rn
                    FROM SAL_EmployeeHead_Details
                    WHERE fk_empid = ?
                )
                SELECT H.pk_headid as head_id,
                       COALESCE(NULLIF(LTRIM(RTRIM(H.shortdesc)), ''), H.description) as short_desc,
                       H.description, H.headtype,
                       ISNULL(H.deductiontype, '') as deductiontype,
                       ISNULL(H.blocksummation, 0) as blocksummation,
                       CASE WHEN EH.fk_headid IS NOT NULL THEN 1 ELSE 0 END as has_emp_row,
                       CASE WHEN UPPER(ISNULL(H.mapping, '')) IN ('Y', 'YES', '1', 'TRUE') THEN 'YES' ELSE 'NO' END as mapping,
                       EH.amount, CONVERT(varchar, EH.effectdate, 23) as effect_date,
                       EH.ismanual
                FROM SAL_Head_Mst H
                LEFT JOIN ScopedHeads EH
                  ON EH.fk_headid = H.pk_headid AND EH.rn = 1
                WHERE H.headtype IN ('E', 'D') AND ISNULL(H.active, 'Y') = 'Y'
                ORDER BY H.headtype DESC, H.displayorder, H.description
            ''', [emp_id])
        else:
            all_heads = DB.fetch_all('''
                SELECT H.pk_headid as head_id,
                       COALESCE(NULLIF(LTRIM(RTRIM(H.shortdesc)), ''), H.description) as short_desc,
                       H.description, H.headtype,
                       ISNULL(H.deductiontype, '') as deductiontype,
                       ISNULL(H.blocksummation, 0) as blocksummation,
                       0 as has_emp_row,
                       CASE WHEN UPPER(ISNULL(H.mapping, '')) IN ('Y', 'YES', '1', 'TRUE') THEN 'YES' ELSE 'NO' END as mapping,
                       CAST(NULL AS DECIMAL(18,2)) as amount,
                       CAST(NULL AS VARCHAR(20)) as effect_date,
                       CAST(0 AS BIT) as ismanual
                FROM SAL_Head_Mst H
                WHERE H.headtype IN ('E', 'D') AND ISNULL(H.active, 'Y') = 'Y'
                ORDER BY H.headtype DESC, H.displayorder, H.description
            ''')

        earning_heads = [h for h in all_heads if h.get('headtype') == 'E']
        deduction_heads = [h for h in all_heads if h.get('headtype') == 'D']

        scheme_basic = None
        for h in earning_heads:
            if int(h.get('head_id') or 0) == 1 and h.get('amount') is not None:
                scheme_basic = float(h['amount'])
                break

        deduction_heads, total_earnings, total_deductions, income_tax, net_pay = (
            EmployeeModel._apply_emp_deduction_overlays_and_totals(
                emp_id, earning_heads, deduction_heads, edit_data=edit_data, is_primary_scheme=is_primary_scheme
            )
        )
        return earning_heads, deduction_heads, total_earnings, total_deductions, income_tax, net_pay, scheme_basic

    @staticmethod
    def delete_employee_scheme(emp_id, scheme_anc):
        """FK-safe removal of a secondary scheme mapping from a two-scheme employee."""
        eid = (emp_id or '').strip()
        if not eid:
            return False, 'Invalid employee ID.'
        emp = DB.fetch_one("SELECT pk_empid, fk_anc, fk_anc_child FROM SAL_Employee_Mst WHERE pk_empid = ?", [eid])
        if not emp:
            return False, 'Employee record not found.'

        try:
            anc_int = int(str(scheme_anc).strip()) if scheme_anc not in (None, '') else 0
        except (TypeError, ValueError):
            anc_int = 0

        if not anc_int:
            return EmployeeModel.delete_employee(eid)

        sal_cnt = DB.fetch_scalar(
            "SELECT COUNT(*) FROM SAL_Salary_Master WHERE fk_empid = ? AND fk_anc = ?",
            [eid, anc_int],
        ) or 0
        if sal_cnt > 0:
            return False, f'Cannot delete scheme mapping: {sal_cnt} salary bill record(s) exist for this employee and scheme.'

        if emp.get('fk_anc_child') and int(emp['fk_anc_child']) == anc_int:
            DB.execute("DELETE FROM SAL_EmployeeHead_Details WHERE fk_empid = ? AND fk_anc = ?", [eid, anc_int])
            DB.execute(
                "UPDATE SAL_Employee_Mst SET fk_cfundid = NULL, fk_cSubGroupId = NULL, fk_anc_child = NULL WHERE pk_empid = ?",
                [eid],
            )
            return True, 'Secondary scheme mapping and its heads removed successfully.'

        if emp.get('fk_anc') and int(emp['fk_anc']) == anc_int:
            if emp.get('fk_anc_child') and int(emp['fk_anc_child']) != 0:
                return False, 'Cannot remove Primary Scheme while a Second Scheme is still assigned. Remove Second Scheme first.'
            return EmployeeModel.delete_employee(eid)

        DB.execute("DELETE FROM SAL_EmployeeHead_Details WHERE fk_empid = ? AND fk_anc = ?", [eid, anc_int])
        return True, 'Scheme head mapping removed successfully.'
    @staticmethod
    @staticmethod
    def search_employees(term, only_teachers=False):
        query = """
            SELECT E.pk_empid as id, 
                   E.empname + ' | ' + E.empcode + ' | ' + ISNULL(D.designation, '') as name,
                   E.fk_deptid, E.empname, E.empcode
            FROM SAL_Employee_Mst E
            LEFT JOIN SAL_Designation_Mst D ON E.fk_desgid = D.pk_desgid
            WHERE E.employeeleftstatus = 'N' 
            AND (E.empname LIKE ? OR E.empcode LIKE ?)
        """
        params = [f'%{term}%', f'%{term}%']
        
        if only_teachers:
            query += " AND (D.isteaching = 1 OR D.fk_desgcat = 9)"
            
        query += " ORDER BY E.empname"
        return DB.fetch_all(query, params)

class DesignationCategoryModel:
    @staticmethod
    def get_all():
        return DB.fetch_all("""
            SELECT pk_desgcat as id, description as name, description,
                   ISNULL(OrderNo, 0) as order_no,
                   CAST(ISNULL(usingrecruitment, 0) AS INT) as usingrecruitment
            FROM SAL_DesignationCat_Mst
            ORDER BY pk_desgcat ASC
        """)

    @staticmethod
    def get_by_id(pk_id):
        from app.security import safe_int
        return DB.fetch_one("""
            SELECT pk_desgcat as id, description as name, description,
                   ISNULL(OrderNo, 0) as order_no,
                   CAST(ISNULL(usingrecruitment, 0) AS INT) as usingrecruitment
            FROM SAL_DesignationCat_Mst
            WHERE pk_desgcat = ?
        """, [safe_int(pk_id, 0)])

    @staticmethod
    def save(data, user_id, loc_id=None):
        from app.security import safe_str, safe_int, date_id_15
        desc = safe_str(data.get('description'), 50)
        if not desc:
            raise ValueError('Designation Category is required.')
        order_no = safe_int(data.get('order_no'), 0, 0, 99999)
        using_rec = 1 if data.get('using_recruitment') else 0
        uid = safe_str(user_id, 15)
        did = date_id_15()
        lid = safe_str(loc_id, 15) or 'VC-38'
        return DB.execute("""
            INSERT INTO SAL_DesignationCat_Mst
                (description, usingrecruitment, fk_InsDateID, fk_UpdDateID, fk_insUserID, fk_updUserID, fk_LocId, OrderNo)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?)
        """, [desc, using_rec, did, did, uid, uid, lid, order_no])

    @staticmethod
    def update(pk_id, data, user_id):
        from app.security import safe_str, safe_int, date_id_15
        desc = safe_str(data.get('description'), 50)
        if not desc:
            raise ValueError('Designation Category is required.')
        order_no = safe_int(data.get('order_no'), 0, 0, 99999)
        using_rec = 1 if data.get('using_recruitment') else 0
        uid = safe_str(user_id, 15)
        did = date_id_15()
        return DB.execute("""
            UPDATE SAL_DesignationCat_Mst
            SET description = ?, usingrecruitment = ?, OrderNo = ?, fk_updUserID = ?, fk_UpdDateID = ?
            WHERE pk_desgcat = ?
        """, [desc, using_rec, order_no, uid, did, safe_int(pk_id, 0)])

    @staticmethod
    def delete(pk_id):
        from app.security import safe_int
        return DB.execute("DELETE FROM SAL_DesignationCat_Mst WHERE pk_desgcat = ?", [safe_int(pk_id, 0)])

class EmployeeDocumentModel:
    @staticmethod
    def get_employee_documents(emp_id):
        query = """
            SELECT pk_empdocid as id, D.*, C.description as category_name,
                   CASE WHEN D.isactive = 1 THEN 'YES' ELSE 'NO' END as isactive_text
            FROM SAL_EmployeeDocument_Details D
            LEFT JOIN SAL_EmployeeDocumentCategory_Mst C ON D.fk_doccatid = C.pk_doccatid
            WHERE D.fk_empid = ?
        """
        return DB.fetch_all(query, [emp_id])

    @staticmethod
    def get_by_id(doc_id):
        return DB.fetch_one("SELECT pk_empdocid as id, * FROM SAL_EmployeeDocument_Details WHERE pk_empdocid = ?", [doc_id])

    @staticmethod
    def get_categories():
        return DB.fetch_all("SELECT pk_doccatid as id, description as name FROM SAL_EmployeeDocumentCategory_Mst ORDER BY pk_doccatid")

    @staticmethod
    def save(data, user_id):
        from app.security import next_prefixed_id, safe_int
        doc_id = (data.get('doc_id') or '').strip()
        cat_id = safe_int(data.get('cat_id'), 1, 1)
        if doc_id:
            sql = """
                UPDATE SAL_EmployeeDocument_Details 
                SET fk_doccatid = ?, filename = ISNULL(?, filename), att_designation = ?, dated = GETDATE()
                WHERE pk_empdocid = ?
            """
            return DB.execute(sql, [cat_id, data.get('filename'), data.get('att_desig'), doc_id])
        else:
            new_id = next_prefixed_id('SAL_EmployeeDocument_Details', 'pk_empdocid', 'ED-')
            sql = """
                INSERT INTO SAL_EmployeeDocument_Details 
                (pk_empdocid, fk_empid, fk_doccatid, filename, att_designation, isactive, dated)
                VALUES (?, ?, ?, ?, ?, 1, GETDATE())
            """
            return DB.execute(sql, [new_id, data['emp_id'], cat_id, data.get('filename') or '', data.get('att_desig')])

    @staticmethod
    def delete(doc_id):
        return DB.execute("DELETE FROM SAL_EmployeeDocument_Details WHERE pk_empdocid = ?", [doc_id])

class EmployeeQualificationModel:
    @staticmethod
    def get_employee_qualifications(emp_id):
        return DB.fetch_all("""
            SELECT pk_qualiid as id,
                   exampassed as passing_year,
                   examiningbody as exam_passed,
                   subject as university,
                   specilization as institution,
                   division as roll_no,
                   *
            FROM SAL_EmployeeQualification_Details
            WHERE fk_empid = ?
            ORDER BY pk_qualiid ASC
        """, [emp_id])

    @staticmethod
    def get_by_id(quali_id):
        return DB.fetch_one("""
            SELECT pk_qualiid as id,
                   exampassed as passing_year,
                   examiningbody as exam_passed,
                   subject as university,
                   specilization as institution,
                   division as roll_no,
                   *
            FROM SAL_EmployeeQualification_Details
            WHERE pk_qualiid = ?
        """, [quali_id])

    @staticmethod
    def save(data, user_id):
        from app.security import date_id_15, next_prefixed_id, safe_float
        quali_id = (data.get('quali_id') or '').strip()
        dt_id = date_id_15()
        # Exact live SAL_EmployeeQualification_Details.aspx column mapping:
        # exampassed=Year of passing, examiningbody=Examination Passed,
        # subject=University/Board, specilization=School/institution/college,
        # division=Roll No., fk_finid stays NULL.
        base = [
            data['emp_id'], data.get('passing_year') or '', data.get('exam_passed') or '',
            data.get('university') or '', data.get('institution') or '',
            data.get('roll_no') or '', safe_float(data.get('marks_obtained'), 0.0),
            safe_float(data.get('percentage'), 0.0),
            1 if data.get('in_service') else 0,
            1 if data.get('is_technical') else 0,
            data.get('filename')
        ]
        remove_file = str(data.get('remove_file') or '0') == '1'
        if quali_id:
            if remove_file and not data.get('filename'):
                sql = """
                    UPDATE SAL_EmployeeQualification_Details SET
                    fk_empid = ?, exampassed = ?, examiningbody = ?,
                    subject = ?, specilization = ?, division = ?, marksobtained = ?,
                    percentage = ?, inservice = ?, istechnical = ?,
                    filename = NULL, fk_updUserID = ?, fk_updDateID = ?
                    WHERE pk_qualiid = ?
                """
                return DB.execute(sql, base[:-1] + [user_id, dt_id, quali_id])
            sql = """
                UPDATE SAL_EmployeeQualification_Details SET
                fk_empid = ?, exampassed = ?, examiningbody = ?,
                subject = ?, specilization = ?, division = ?, marksobtained = ?,
                percentage = ?, inservice = ?, istechnical = ?,
                filename = ISNULL(?, filename), fk_updUserID = ?, fk_updDateID = ?
                WHERE pk_qualiid = ?
            """
            return DB.execute(sql, base + [user_id, dt_id, quali_id])
        else:
            new_id = next_prefixed_id('SAL_EmployeeQualification_Details', 'pk_qualiid', 'EQ-')
            sql = """
                INSERT INTO SAL_EmployeeQualification_Details (
                    pk_qualiid, fk_empid, exampassed, examiningbody,
                    subject, specilization, division, marksobtained,
                    percentage, inservice, istechnical, filename,
                    fk_insUserID, fk_insDateID, fk_updUserID, fk_updDateID
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """
            return DB.execute(sql, [new_id] + base + [user_id, dt_id, user_id, dt_id])

    @staticmethod
    def delete(quali_id):
        return DB.execute("DELETE FROM SAL_EmployeeQualification_Details WHERE pk_qualiid = ?", [quali_id])

class EmployeePermissionModel:
    @staticmethod
    def get_employee_permissions(emp_id):
        return DB.fetch_all("""
            SELECT pk_Eduid as id, *, CONVERT(varchar, OrderDate, 103) as order_date_fmt 
            FROM SAL_EmployeeEducation_Details WHERE fk_empid = ?
        """, [emp_id])

    @staticmethod
    def get_by_id(edu_id):
        return DB.fetch_one("""
            SELECT pk_Eduid as id, *, CONVERT(varchar, OrderDate, 103) as order_date_fmt,
                   CONVERT(varchar, OrderDate, 23) as order_date_iso
            FROM SAL_EmployeeEducation_Details WHERE pk_Eduid = ?
        """, [edu_id])

    @staticmethod
    def save(data, user_id):
        from app.security import date_id_15, safe_date_iso
        edu_id = (data.get('edu_id') or '').strip()
        dt_id = date_id_15()
        base = [
            data['emp_id'], data.get('admission_year'), data.get('order_no'),
            data.get('school'), safe_date_iso(data.get('order_date')), data.get('exam_name'),
            data.get('filename')
        ]
        if edu_id:
            sql = """
                UPDATE SAL_EmployeeEducation_Details SET
                fk_empid = ?, admissionyear = ?, orderno = ?, School_Institute = ?, 
                OrderDate = ?, Name_Of_Exam = ?, filename = ISNULL(?, filename), 
                fk_updUserID = ?, fk_updDateID = ?
                WHERE pk_Eduid = ?
            """
            return DB.execute(sql, base + [user_id, dt_id, edu_id])
        else:
            sql = """
                INSERT INTO SAL_EmployeeEducation_Details (
                    fk_empid, admissionyear, orderno, School_Institute, 
                    OrderDate, Name_Of_Exam, filename, 
                    fk_insUserID, fk_insDateID, fk_updUserID, fk_updDateID
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """
            return DB.execute(sql, base + [user_id, dt_id, user_id, dt_id])

    @staticmethod
    def delete(edu_id):
        return DB.execute("DELETE FROM SAL_EmployeeEducation_Details WHERE pk_Eduid = ?", [edu_id])

class EmployeeFamilyModel:
    @staticmethod
    def get_employee_family(emp_id):
        return DB.fetch_all("""
            SELECT F.pk_familyid as id, F.*, R.Relation_name as relation_name,
                   CONVERT(varchar, F.dob, 103) as dob_fmt
            FROM SAL_EmployeeFamily_Details F
            LEFT JOIN Relation_MST R ON F.fk_relid = R.Pk_Relid
            WHERE F.fk_empid = ?
        """, [emp_id])

    @staticmethod
    def get_by_id(family_id):
        return DB.fetch_one("""
            SELECT pk_familyid as id, *, CONVERT(varchar, dob, 103) as dob_fmt,
                   CONVERT(varchar, dob, 23) as dob_iso
            FROM SAL_EmployeeFamily_Details WHERE pk_familyid = ?
        """, [family_id])

    @staticmethod
    def save(data, user_id):
        from app.security import date_id_15, next_prefixed_id, safe_date_iso, safe_int
        family_id = (data.get('family_id') or '').strip()
        dt_id = date_id_15()
        base = [
            data['emp_id'], data.get('member_name') or '', safe_int(data.get('rel_id'), 1, 1),
            safe_date_iso(data.get('dob')), data.get('aadhaar'), data.get('remarks'),
            data.get('filename')
        ]
        if family_id:
            sql = """
                UPDATE SAL_EmployeeFamily_Details SET
                fk_empid = ?, membername = ?, fk_relid = ?, dob = ?, 
                AadhaarNo = ?, Remarks = ?, filename = ISNULL(?, filename), 
                fk_updUserID = ?, fk_updDateID = ?
                WHERE pk_familyid = ?
            """
            return DB.execute(sql, base + [user_id, dt_id, family_id])
        else:
            new_id = next_prefixed_id('SAL_EmployeeFamily_Details', 'pk_familyid', 'FM-')
            sql = """
                INSERT INTO SAL_EmployeeFamily_Details (
                    pk_familyid, fk_empid, membername, fk_relid, dob, AadhaarNo, Remarks, filename, 
                    fk_insUserID, fk_insDateID, fk_updUserID, fk_updDateID
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """
            return DB.execute(sql, [new_id] + base + [user_id, dt_id, user_id, dt_id])

    @staticmethod
    def delete(family_id):
        return DB.execute("DELETE FROM SAL_EmployeeFamily_Details WHERE pk_familyid = ?", [family_id])

class EmployeeNomineeModel:
    @staticmethod
    def get_employee_nominees(emp_id):
        query = """
            SELECT N.*, R.Relation_name as relation_name, H.description as nominee_type_name
            FROM GPF_EmployeeNominee_Details N
            LEFT JOIN Relation_MST R ON N.relationship = R.Pk_Relid
            LEFT JOIN SAL_Head_Mst H ON N.fk_headid = H.pk_headid
            WHERE N.fk_empid = ?
        """
        return DB.fetch_all(query, [emp_id])

    @staticmethod
    def get_by_name(emp_id, nominee_name):
        return DB.fetch_one("SELECT * FROM GPF_EmployeeNominee_Details WHERE fk_empid = ? AND nameofnominee = ?", [emp_id, nominee_name])

    @staticmethod
    def save(data, user_id):
        from app.security import date_id_15, safe_str, safe_int
        old_name = (data.get('old_nominee_name') or '').strip()
        dt_id = date_id_15()
        nom_type = safe_int(data.get('nominee_type_id'), 0, 0) or None
        rel_id = safe_int(data.get('rel_id'), 0, 0) or None
        base = [
            data['emp_id'], safe_str(data.get('nominee_name'), 255), rel_id,
            safe_str(data.get('age'), 2), safe_str(data.get('share'), 25),
            1 if data.get('is_minor') else 0,
            safe_str(data.get('other_details'), 255), 1 if data.get('is_primary') else 0,
            nom_type, safe_str(data.get('remarks'), 255), data.get('filename'),
            user_id, dt_id
        ]
        remove_file = str(data.get('remove_file') or '0') == '1'
        if old_name:
            if remove_file and not data.get('filename'):
                sql = """
                    UPDATE GPF_EmployeeNominee_Details SET
                    fk_empid = ?, nameofnominee = ?, relationship = ?, age = ?,
                    share = ?, IsMinor = ?, otherdetails = ?, isprimary = ?,
                    fk_headid = ?, remarks = ?, filename = NULL,
                    fk_updUserID = ?, fk_updDateID = ?
                    WHERE fk_empid = ? AND nameofnominee = ?
                """
                upd_params = base[:10] + base[11:] + [data['emp_id'], old_name]
                return DB.execute(sql, upd_params)
            sql = """
                UPDATE GPF_EmployeeNominee_Details SET
                fk_empid = ?, nameofnominee = ?, relationship = ?, age = ?, 
                share = ?, IsMinor = ?, otherdetails = ?, isprimary = ?, 
                fk_headid = ?, remarks = ?, filename = ISNULL(?, filename), 
                fk_updUserID = ?, fk_updDateID = ?
                WHERE fk_empid = ? AND nameofnominee = ?
            """
            return DB.execute(sql, base + [data['emp_id'], old_name])
        else:
            sql = """
                INSERT INTO GPF_EmployeeNominee_Details (
                    fk_empid, nameofnominee, relationship, age, 
                    share, IsMinor, otherdetails, isprimary, 
                    fk_headid, remarks, filename, 
                    fk_updUserID, fk_updDateID
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """
            return DB.execute(sql, base)

    @staticmethod
    def delete(emp_id, nominee_name):
        return DB.execute("DELETE FROM GPF_EmployeeNominee_Details WHERE fk_empid = ? AND nameofnominee = ?", [emp_id, nominee_name])

class EmployeeBookModel:
    @staticmethod
    def get_employee_books(emp_id):
        return DB.fetch_all("""
            SELECT pk_issueid as id, *, 
                   CONVERT(varchar, issuedate, 103) as issue_date_fmt,
                   CONVERT(varchar, returndate, 103) as return_date_fmt
            FROM SAL_EmployeeMemo_Details WHERE fk_empid = ?
        """, [emp_id])

    @staticmethod
    def get_by_id(issue_id):
        return DB.fetch_one("""
            SELECT pk_issueid as id, *,
                   CONVERT(varchar, issuedate, 103) as issue_date_fmt,
                   CONVERT(varchar, returndate, 103) as return_date_fmt,
                   CONVERT(varchar, issuedate, 23) as issue_date_iso,
                   CONVERT(varchar, returndate, 23) as return_date_iso
            FROM SAL_EmployeeMemo_Details WHERE pk_issueid = ?
        """, [issue_id])

    @staticmethod
    def save(data, user_id):
        from app.security import date_id_15, next_prefixed_id, safe_date_iso
        issue_id = (data.get('issue_id') or '').strip()
        dt_id = date_id_15()
        remove_file = str(data.get('remove_file') or '0') == '1'
        base = [
            data['emp_id'], data.get('memo_no') or '', safe_date_iso(data.get('issue_date')) or '2026-01-01',
            safe_date_iso(data.get('return_date')), data.get('authority'), data.get('subject'),
            data.get('remarks'), data.get('filename')
        ]
        if issue_id:
            if remove_file and not data.get('filename'):
                sql = """
                    UPDATE SAL_EmployeeMemo_Details SET
                    fk_empid = ?, memono = ?, issuedate = ?, returndate = ?,
                    issueauthority = ?, subject = ?, remarks = ?,
                    filename = NULL, fk_updUserID = ?, fk_updDateID = ?
                    WHERE pk_issueid = ?
                """
                return DB.execute(sql, base[:-1] + [user_id, dt_id, issue_id])
            sql = """
                UPDATE SAL_EmployeeMemo_Details SET
                fk_empid = ?, memono = ?, issuedate = ?, returndate = ?, 
                issueauthority = ?, subject = ?, remarks = ?, 
                filename = ISNULL(?, filename), fk_updUserID = ?, fk_updDateID = ?
                WHERE pk_issueid = ?
            """
            return DB.execute(sql, base + [user_id, dt_id, issue_id])
        else:
            new_id = next_prefixed_id('SAL_EmployeeMemo_Details', 'pk_issueid', 'BK-')
            sql = """
                INSERT INTO SAL_EmployeeMemo_Details (
                    pk_issueid, fk_empid, memono, issuedate, returndate, 
                    issueauthority, subject, remarks, filename, 
                    fk_insUserID, fk_insDateID, fk_updUserID, fk_updDateID
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """
            return DB.execute(sql, [new_id] + base + [user_id, dt_id, user_id, dt_id])

    @staticmethod
    def delete(issue_id):
        return DB.execute("DELETE FROM SAL_EmployeeMemo_Details WHERE pk_issueid = ?", [issue_id])

class LTCModel:
    @staticmethod
    def get_employee_ltc(emp_id):
        return DB.fetch_all("""
            SELECT pk_ltcid as id, fromdate as blockyear, todate as ltc_date_fmt,
                   PaidAmount as totalamount, remarks
            FROM SAL_LTC_Detail WHERE fk_empid = ?
            ORDER BY pk_ltcid ASC
        """, [emp_id])

    @staticmethod
    def get_by_id(ltc_id):
        return DB.fetch_one("SELECT pk_ltcid as id, * FROM SAL_LTC_Detail WHERE pk_ltcid = ?", [ltc_id])

    @staticmethod
    def save(data, user_id):
        from app.security import date_id_15, safe_float
        ltc_id = (data.get('ltc_id') or '').strip()
        dt_id = date_id_15()
        base = [
            data['emp_id'], data.get('block_year'), data.get('ltc_date'),
            safe_float(data.get('amount'), 0.0), data.get('remarks')
        ]
        if ltc_id:
            sql = """
                UPDATE SAL_LTC_Detail SET
                fk_empid = ?, fromdate = ?, todate = ?, PaidAmount = ?, 
                remarks = ?, fk_updUserID = ?, fk_updDateID = ?
                WHERE pk_ltcid = ?
            """
            return DB.execute(sql, base + [user_id, dt_id, ltc_id])
        else:
            sql = """
                INSERT INTO SAL_LTC_Detail (
                    fk_empid, fromdate, todate, PaidAmount, remarks, 
                    fk_insUserID, fk_insDateID, fk_updUserID, fk_updDateID
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
            """
            return DB.execute(sql, base + [user_id, dt_id, user_id, dt_id])

    @staticmethod
    def delete(ltc_id):
        return DB.execute("DELETE FROM SAL_LTC_Detail WHERE pk_ltcid = ?", [ltc_id])

class PreviousJobModel:
    @staticmethod
    def get_employee_previous_jobs(emp_id):
        return DB.fetch_all("""
            SELECT pk_pjobid as id, *, 
                   CONVERT(varchar, fromdate, 103) as from_date_fmt,
                   CONVERT(varchar, todate, 103) as to_date_fmt
            FROM SAL_EmployeePreviousJob_Details WHERE fk_empid = ?
        """, [emp_id])

    @staticmethod
    def get_by_id(job_id):
        return DB.fetch_one("""
            SELECT pk_pjobid as id, *, 
                   CONVERT(varchar, fromdate, 103) as from_date_fmt,
                   CONVERT(varchar, todate, 103) as to_date_fmt
            FROM SAL_EmployeePreviousJob_Details WHERE pk_pjobid = ?
        """, [job_id])

    @staticmethod
    def save(data, user_id):
        from app.security import date_id_15, next_prefixed_id, safe_date_iso, safe_float
        job_id = (data.get('job_id') or '').strip()
        dt_id = date_id_15()
        base = [
            data['emp_id'], data.get('station'), data.get('p_desg') or '',
            data.get('p_grade'), safe_date_iso(data.get('from_date')) or '2020-01-01',
            safe_date_iso(data.get('to_date')) or '2020-12-31',
            safe_float(data.get('basic_pay'), 0.0), safe_float(data.get('gp'), 0.0), safe_float(data.get('da'), 0.0),
            data.get('reason'), 1 if data.get('in_service') else 0,
            data.get('p_location'), data.get('p_dept'),
            data.get('carrier'), data.get('ca_pf')
        ]
        if job_id:
            sql = """
                UPDATE SAL_EmployeePreviousJob_Details SET
                fk_empid = ?, location = ?, desg = ?, grade = ?, 
                fromdate = ?, todate = ?, basicpay = ?, dp = ?, 
                da = ?, reasonsforLeavingJob = ?, inservice = ?, 
                plocation = ?, pdepartment = ?, Carrier_Advancement = ?, 
                CA_PF = ?, fk_updUserID = ?, fk_updDateID = ?
                WHERE pk_pjobid = ?
            """
            return DB.execute(sql, base + [user_id, dt_id, job_id])
        else:
            new_id = next_prefixed_id('SAL_EmployeePreviousJob_Details', 'pk_pjobid', 'PJ-')
            sql = """
                INSERT INTO SAL_EmployeePreviousJob_Details (
                    pk_pjobid, fk_empid, location, desg, grade, fromdate, todate, 
                    basicpay, dp, da, reasonsforLeavingJob, inservice, 
                    plocation, pdepartment, Carrier_Advancement, CA_PF, 
                    fk_insUserID, fk_insDateID, fk_updUserID, fk_updDateID
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """
            return DB.execute(sql, [new_id] + base + [user_id, dt_id, user_id, dt_id])

    @staticmethod
    def delete(job_id):
        return DB.execute("DELETE FROM SAL_EmployeePreviousJob_Details WHERE pk_pjobid = ?", [job_id])

class ForeignVisitModel:
    @staticmethod
    def get_employee_foreign_visits(emp_id):
        return DB.fetch_all("""
            SELECT V.pk_visitid as id, V.*, S.FName as sponsor_name,
                   CONVERT(varchar, V.fromdate, 103) as from_date_fmt,
                   CONVERT(varchar, V.todate, 103) as to_date_fmt
            FROM SAL_EmployeeForeignVisit_Details V
            LEFT JOIN SAL_FundSponsor_Mst S ON V.FK_FSponsor_Id = S.PK_FSponsor_Id
            WHERE V.fk_empid = ?
        """, [emp_id])

    @staticmethod
    def get_by_id(visit_id):
        return DB.fetch_one("""
            SELECT pk_visitid as id, *, 
                   CONVERT(varchar, fromdate, 103) as from_date_fmt,
                   CONVERT(varchar, todate, 103) as to_date_fmt
            FROM SAL_EmployeeForeignVisit_Details WHERE pk_visitid = ?
        """, [visit_id])

    @staticmethod
    def save(data, user_id):
        from app.security import date_id_15, next_prefixed_id, safe_date_iso, safe_int
        visit_id = (data.get('visit_id') or '').strip()
        dt_id = date_id_15()
        sponsor_id = safe_int(data.get('sponsor_id'), 0, 0) or None
        base = [
            data['emp_id'], data.get('description') or '', data.get('location') or '',
            safe_date_iso(data.get('from_date')) or '2026-01-01',
            safe_date_iso(data.get('to_date')) or '2026-01-02',
            data.get('remarks'), sponsor_id
        ]
        if visit_id:
            sql = """
                UPDATE SAL_EmployeeForeignVisit_Details SET
                fk_empid = ?, description = ?, location = ?, fromdate = ?, 
                todate = ?, fvisitremarks = ?, FK_FSponsor_Id = ?, 
                fk_updUserID = ?, fk_updDateID = ?
                WHERE pk_visitid = ?
            """
            return DB.execute(sql, base + [user_id, dt_id, visit_id])
        else:
            new_id = next_prefixed_id('SAL_EmployeeForeignVisit_Details', 'pk_visitid', 'FV-')
            sql = """
                INSERT INTO SAL_EmployeeForeignVisit_Details (
                    pk_visitid, fk_empid, description, location, fromdate, todate, 
                    fvisitremarks, FK_FSponsor_Id, 
                    fk_insUserID, fk_insDateID, fk_updUserID, fk_updDateID
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """
            return DB.execute(sql, [new_id] + base + [user_id, dt_id, user_id, dt_id])

    @staticmethod
    def delete(visit_id):
        return DB.execute("DELETE FROM SAL_EmployeeForeignVisit_Details WHERE pk_visitid = ?", [visit_id])

class TrainingModel:
    @staticmethod
    def get_employee_trainings(emp_id):
        return DB.fetch_all("""
            SELECT T.pk_trainingid as id, T.*, S.FName as sponsor_name,
                   CONVERT(varchar, T.fromdate, 103) as from_date_fmt,
                   CONVERT(varchar, T.todate, 103) as to_date_fmt
            FROM SAL_EmployeeTraining_Details T
            LEFT JOIN SAL_FundSponsor_Mst S ON T.FK_FSponsor_Id = S.PK_FSponsor_Id
            WHERE T.fk_empid = ?
        """, [emp_id])

    @staticmethod
    def get_by_id(training_id):
        return DB.fetch_one("""
            SELECT pk_trainingid as id, *, 
                   CONVERT(varchar, fromdate, 103) as from_date_fmt,
                   CONVERT(varchar, todate, 103) as to_date_fmt
            FROM SAL_EmployeeTraining_Details WHERE pk_trainingid = ?
        """, [training_id])

    @staticmethod
    def save(data, user_id):
        from app.security import date_id_15, next_prefixed_id, safe_date_iso, safe_int
        training_id = (data.get('training_id') or '').strip()
        dt_id = date_id_15()
        sponsor_id = safe_int(data.get('sponsor_id'), 0, 0) or None
        base = [
            data['emp_id'], data.get('description') or '', data.get('venue') or '',
            safe_date_iso(data.get('from_date')) or '2026-01-01',
            safe_date_iso(data.get('to_date')) or '2026-01-02',
            data.get('org_details'), data.get('remarks'), sponsor_id,
            data.get('training_type')
        ]
        if training_id:
            sql = """
                UPDATE SAL_EmployeeTraining_Details SET
                fk_empid = ?, description = ?, venue = ?, fromdate = ?, 
                todate = ?, torganizationdtl = ?, remarks = ?, 
                FK_FSponsor_Id = ?, TrainingType = ?, 
                fk_updUserID = ?, fk_updDateID = ?
                WHERE pk_trainingid = ?
            """
            return DB.execute(sql, base + [user_id, dt_id, training_id])
        else:
            new_id = next_prefixed_id('SAL_EmployeeTraining_Details', 'pk_trainingid', 'TR-')
            sql = """
                INSERT INTO SAL_EmployeeTraining_Details (
                    pk_trainingid, fk_empid, description, venue, fromdate, todate, 
                    torganizationdtl, remarks, FK_FSponsor_Id, TrainingType,
                    fk_insUserID, fk_insDateID, fk_updUserID, fk_updDateID
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """
            return DB.execute(sql, [new_id] + base + [user_id, dt_id, user_id, dt_id])

    @staticmethod
    def delete(training_id):
        return DB.execute("DELETE FROM SAL_EmployeeTraining_Details WHERE pk_trainingid = ?", [training_id])

class DeptExamModel:
    @staticmethod
    def get_employee_exams(emp_id):
        return DB.fetch_all("""
            SELECT E.pk_deptexamid as id, E.*, ET.ExamType as type_name
            FROM SAL_EmployeeDepartmentalExam_Details E
            LEFT JOIN SAL_ExamType_Mst ET ON E.FK_EType_Id = ET.Pk_EType_Id
            WHERE E.fk_empid = ?
        """, [emp_id])

    @staticmethod
    def get_by_id(exam_id):
        return DB.fetch_one("SELECT pk_deptexamid as id, * FROM SAL_EmployeeDepartmentalExam_Details WHERE pk_deptexamid = ?", [exam_id])

    @staticmethod
    def save(data, user_id):
        from app.security import date_id_15, next_prefixed_id, safe_int, safe_str
        exam_id = (data.get('exam_id') or '').strip()
        dt_id = date_id_15()
        type_id = safe_int(data.get('type_id'), 0, 0) or None
        base = [
            data['emp_id'], safe_str(data.get('examname'), 100), safe_str(data.get('rollno'), 50),
            safe_str(data.get('subject'), 100), safe_str(data.get('passingyear'), 6),
            safe_str(data.get('remarks'), 200), type_id,
            safe_str(data.get('orderno'), 50), safe_str(data.get('status'), 1) or 'P'
        ]
        if exam_id:
            sql = """
                UPDATE SAL_EmployeeDepartmentalExam_Details SET
                fk_empid = ?, examname = ?, rollno = ?, subject = ?, 
                passingyear = ?, remarks = ?, FK_EType_Id = ?, 
                OrderNo = ?, Status = ?, fk_updUserID = ?, fk_updDateID = ?
                WHERE pk_deptexamid = ?
            """
            return DB.execute(sql, base + [user_id, dt_id, exam_id])
        else:
            new_id = next_prefixed_id('SAL_EmployeeDepartmentalExam_Details', 'pk_deptexamid', 'DE-')
            sql = """
                INSERT INTO SAL_EmployeeDepartmentalExam_Details (
                    pk_deptexamid, fk_empid, examname, rollno, subject, passingyear, 
                    remarks, FK_EType_Id, OrderNo, Status,
                    fk_insUserID, fk_insDateID, fk_updUserID, fk_updDateID
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """
            return DB.execute(sql, [new_id] + base + [user_id, dt_id, user_id, dt_id])

    @staticmethod
    def delete(exam_id):
        return DB.execute("DELETE FROM SAL_EmployeeDepartmentalExam_Details WHERE pk_deptexamid = ?", [exam_id])

class ServiceVerificationModel:
    @staticmethod
    def get_employee_service_verifications(emp_id):
        return DB.fetch_all("""
            SELECT V.pk_verificationid as id, V.*, N.nature as nature_name,
                   CONVERT(varchar, V.datefrom, 103) as from_date_fmt,
                   CONVERT(varchar, V.dateto, 103) as to_date_fmt
            FROM SAL_EmployeeServiceVerification_Details V
            LEFT JOIN SAL_Nature_Mst N ON V.fk_natureid = N.pk_natureid
            WHERE V.fk_empid = ?
        """, [emp_id])

    @staticmethod
    def get_by_id(ver_id):
        return DB.fetch_one("""
            SELECT pk_verificationid as id, *, 
                   CONVERT(varchar, datefrom, 103) as from_date_fmt,
                   CONVERT(varchar, dateto, 103) as to_date_fmt
            FROM SAL_EmployeeServiceVerification_Details WHERE pk_verificationid = ?
        """, [ver_id])

    @staticmethod
    def save(data, user_id):
        from app.security import date_id_15, safe_date_iso
        ver_id = (data.get('ver_id') or '').strip()
        dt_id = date_id_15()
        base = [
            data['emp_id'], safe_date_iso(data.get('from_date')) or '2026-01-01',
            safe_date_iso(data.get('to_date')) or '2026-12-31',
            data.get('payscale'), data.get('nature_id') or None,
            data.get('allowances'), data.get('remarks')
        ]
        if ver_id:
            sql = """
                UPDATE SAL_EmployeeServiceVerification_Details SET
                fk_empid = ?, datefrom = ?, dateto = ?, payscalewithoffice = ?, 
                fk_natureid = ?, allowances = ?, remarks = ?, 
                fk_updUserID = ?, fk_updDateID = ?
                WHERE pk_verificationid = ?
            """
            return DB.execute(sql, base + [user_id, dt_id, ver_id])
        else:
            sql = """
                INSERT INTO SAL_EmployeeServiceVerification_Details (
                    fk_empid, datefrom, dateto, payscalewithoffice, 
                    fk_natureid, allowances, remarks, 
                    fk_insUserID, fk_insDateID, fk_updUserID, fk_updDateID
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """
            return DB.execute(sql, base + [user_id, dt_id, user_id, dt_id])

    @staticmethod
    def delete(ver_id):
        return DB.execute("DELETE FROM SAL_EmployeeServiceVerification_Details WHERE pk_verificationid = ?", [ver_id])

class SARModel:
    @staticmethod
    def get_sar_lists(category='T', fin_id=None, dept_id=None):
        """Match live SAR_Admin_Transaction.aspx?Mwpid=5054 bit-by-bit:
        Queries ALL financial years on SAR_Employee_Mst using the live legacy workflow columns
        (IsSubmit='Y', fk_empid2, dated2, Dated3).
        For Teaching (cat=1): All SAR Forms To Report = 3,570 rows (ordered by empname ASC, pk_sarid ASC),
        and To Forward / To Accept / Submitted = 0 rows (since fk_empid2, dated2, Dated3 are NULL in live DB).
        """
        cat_map = {'T': 1, 'N': 2, 'F': 3}
        cat_id = cat_map.get(category, 1)

        where_parts = ["S.fk_categoryid = ?", "S.IsSubmit = 'Y'"]
        params = [cat_id]

        if fin_id:
            where_parts.append("S.fk_finid = ?")
            params.append(fin_id)
        if dept_id:
            where_parts.append("E.fk_deptid = ?")
            params.append(dept_id)

        where = " WHERE " + " AND ".join(where_parts)

        base_query = '''
            SELECT S.pk_sarid,
                   E.empname + CASE WHEN ISNULL(DS.designation, '') <> '' THEN ' | ' + DS.designation ELSE '' END as empname,
                   E.empcode,
                   D.description as dept_name,
                   CAST(YEAR(F.date1) AS varchar) + '-' + CAST(YEAR(F.date2) AS varchar) as fin_year,
                   CONVERT(varchar, O.dateofjoining, 103) as doj_fmt,
                   CAST(CAST(ISNULL(NULLIF(S.basicpay, 0), ISNULL(E.curbasic, 0)) AS bigint) AS varchar) as basic,
                   CAST(CAST(ISNULL(NULLIF(S.gradepay, 0), ISNULL(E.gradepay, 0)) AS decimal(18, 2)) AS varchar) as gp
            FROM SAR_Employee_Mst S
            INNER JOIN SAL_Employee_Mst E ON S.fk_empid = E.pk_empid
            LEFT JOIN SAL_Designation_Mst DS ON E.fk_desgid = DS.pk_desgid
            LEFT JOIN Department_Mst D ON E.fk_deptid = D.pk_deptid
            LEFT JOIN SAL_EmployeeOther_Details O ON E.pk_empid = O.fk_empid
            LEFT JOIN SAL_Financial_Year F ON S.fk_finid = F.pk_finid
        '''

        to_report = DB.fetch_all(
            base_query + where + " AND S.dated2 IS NULL AND S.Dated3 IS NULL ORDER BY E.empname ASC, S.pk_sarid ASC",
            params,
        )
        to_forward = DB.fetch_all(
            base_query + where + " AND S.fk_empid2 IS NOT NULL AND S.dated2 IS NULL ORDER BY E.empname ASC, S.pk_sarid ASC",
            params,
        )
        to_accept = DB.fetch_all(
            base_query + where + " AND S.dated2 IS NOT NULL AND S.Dated3 IS NULL ORDER BY E.empname ASC, S.pk_sarid ASC",
            params,
        )
        submitted = DB.fetch_all(
            base_query + where + " AND S.Dated3 IS NOT NULL ORDER BY E.empname ASC, S.pk_sarid ASC",
            params,
        )
        return {'to_report': to_report, 'to_forward': to_forward, 'to_accept': to_accept, 'submitted': submitted}
    @staticmethod
    def get_sar_details(sar_id):
        query_main = """
            SELECT S.*, E.empname, DS.designation, D.description as dept_name,
                   CONVERT(varchar, O.dateofjoining, 103) as hau_doj_fmt,
                   CONVERT(varchar, S.JoiningPostDate, 103) as present_doj_fmt
            FROM SAR_Employee_Mst S
            INNER JOIN SAL_Employee_Mst E ON S.fk_empid = E.pk_empid
            INNER JOIN SAL_Designation_Mst DS ON E.fk_desgid = DS.pk_desgid
            LEFT JOIN Department_Mst D ON E.fk_deptid = D.pk_deptid
            LEFT JOIN SAL_EmployeeOther_Details O ON E.pk_empid = O.fk_empid
            WHERE S.pk_sarid = ?
        """
        main = DB.fetch_one(query_main, [sar_id])
        if not main: return None
        publications = DB.fetch_all("SELECT description FROM SAR_Employee_Publication WHERE fk_sarid = ? ORDER BY sno", [sar_id])
        activities = DB.fetch_all("SELECT Activity, description, description1 FROM SAR_Employee_Activity WHERE fk_sarid = ? ORDER BY orderby", [sar_id])
        return {'main': main, 'publications': publications, 'activities': activities}

class FirstAppointmentModel:
    @staticmethod
    def _table_cols():
        try:
            return set(DB.get_table_columns('SAL_FirstAppointment_Details'))
        except Exception:
            return set()

    @staticmethod
    def _pick_col(cols, candidates):
        for c in candidates:
            if c in cols:
                return c
        return None

    @staticmethod
    def _fmt_date(value):
        if value is None or value == '':
            return None
        try:
            from datetime import datetime, date
            if isinstance(value, (datetime, date)):
                return value.strftime('%d/%m/%Y')
        except Exception:
            pass

        s = str(value).strip()
        if not s:
            return None
        for fmt in ('%d/%m/%Y', '%Y-%m-%d', '%Y/%m/%d', '%d-%m-%Y'):
            try:
                from datetime import datetime
                return datetime.strptime(s[:10], fmt).strftime('%d/%m/%Y')
            except Exception:
                continue
        return s

    @staticmethod
    def get_employee_appointments(emp_id):
        cols = FirstAppointmentModel._table_cols()
        join_col = FirstAppointmentModel._pick_col(
            cols,
            ['JoiningDate', 'DateofJoining', 'DateofJoinning', 'dateofjoining'],
        )
        order_col = FirstAppointmentModel._pick_col(
            cols,
            ['OrderNo', 'OrderNO', 'Order_No', 'OrderNumber', 'orderno'],
        )
        select_parts = ["pk_appointmentid as id", "title", "ISNULL(description, '') as description", "ISNULL(remarks, '') as remarks"]
        if order_col:
            safe_col = order_col.replace(']', ']]')
            select_parts.append(f"[{safe_col}] as OrderNo")
        else:
            select_parts.append("NULL as OrderNo")
        if join_col:
            safe_col = join_col.replace(']', ']]')
            select_parts.append(f"[{safe_col}] as _joining_date_raw")
        query = f"""
            SELECT {', '.join(select_parts)}
            FROM SAL_FirstAppointment_Details
            WHERE fk_empid = ?
            ORDER BY pk_appointmentid DESC
        """
        rows = DB.fetch_all(query, [emp_id])
        for r in rows:
            raw = r.pop('_joining_date_raw', None)
            r['joining_date_fmt'] = FirstAppointmentModel._fmt_date(raw)
        return rows

    @staticmethod
    def get_first_appointment_proinc(emp_id):
        if not emp_id:
            return None
        return DB.fetch_one("""
            SELECT TOP 1
                pk_proincid,
                CONVERT(varchar, DateofJoinning, 103) as joining_date_fmt,
                CONVERT(varchar, DateofAppointment, 103) as appointment_date_fmt,
                OrdeNo as OrderNo,
                NewDDO as DDO,
                NewDepartment as Department,
                NewDesignation as Designation,
                NewBasic as BasicPay,
                NewPayScale as PayScale,
                CONVERT(varchar, ProbationCompleted, 103) as probation_date_fmt,
                CONVERT(varchar, DueDatePP, 103) as due_date_pp_fmt,
                SrNo,
                JoiningTime
            FROM sal_emp_promotion_increment_payrevision_detail
            WHERE fk_empid = ? AND LTRIM(RTRIM(Status)) = 'F'
            ORDER BY pk_proincid DESC
        """, [emp_id])

    @staticmethod
    def sync_first_appointment_proinc(data, user_id):
        from app.security import safe_date_iso, safe_str
        emp_id = safe_str(data.get('emp_id'), 20)
        if not emp_id:
            return
        existing = DB.fetch_one(
            "SELECT TOP 1 pk_proincid FROM sal_emp_promotion_increment_payrevision_detail WHERE fk_empid = ? AND LTRIM(RTRIM(Status)) = 'F' ORDER BY pk_proincid DESC",
            [emp_id],
        )
        params = [
            safe_date_iso(data.get('joining_date')),
            safe_date_iso(data.get('appointment_date')),
            safe_str(data.get('order_no'), 100),
            safe_str(data.get('ddo'), 100),
            safe_str(data.get('department'), 100),
            safe_str(data.get('designation'), 100),
            safe_str(data.get('basic'), 50),
            safe_str(data.get('pay_scale'), 100),
            safe_date_iso(data.get('probation_date')),
            safe_date_iso(data.get('due_date_pp')),
            safe_str(data.get('sr_no'), 50),
            safe_str(data.get('joining_time'), 20) or 'Fore Noon',
            safe_str(data.get('remarks'), 255),
            safe_str(user_id, 20),
        ]
        if existing:
            DB.execute("""
                UPDATE sal_emp_promotion_increment_payrevision_detail SET
                    DateofJoinning = ?, DateofAppointment = ?, OrdeNo = ?,
                    NewDDO = ?, NewDepartment = ?, NewDesignation = ?,
                    NewBasic = ?, NewPayScale = ?, ProbationCompleted = ?,
                    DueDatePP = ?, SrNo = ?, JoiningTime = ?, Remarks = ?, fk_insUserID = ?
                WHERE pk_proincid = ?
            """, params + [existing['pk_proincid']])
        else:
            DB.execute("""
                INSERT INTO sal_emp_promotion_increment_payrevision_detail (
                    fk_empid, Status, DateofJoinning, DateofAppointment, OrdeNo,
                    NewDDO, NewDepartment, NewDesignation, NewBasic, NewPayScale,
                    ProbationCompleted, DueDatePP, SrNo, JoiningTime, Remarks, fk_insUserID
                ) VALUES (?, 'F', ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """, [emp_id] + params)

    @staticmethod
    def get_appointment_by_id(app_id):
        record = DB.fetch_one(
            "SELECT * FROM SAL_FirstAppointment_Details WHERE pk_appointmentid = ?",
            [app_id],
        )
        if not record:
            return None

        def first_present(candidates):
            for c in candidates:
                if c in record and record.get(c) not in (None, ''):
                    return record.get(c)
            return None

        record.setdefault(
            'joining_date_fmt',
            FirstAppointmentModel._fmt_date(
                first_present(['JoiningDate', 'DateofJoining', 'DateofJoinning', 'dateofjoining'])
            ),
        )
        record.setdefault(
            'OrderNo',
            first_present(['OrderNo', 'OrderNO', 'Order_No', 'OrderNumber', 'orderno']),
        )
        record.setdefault(
            'appointment_date_fmt',
            FirstAppointmentModel._fmt_date(
                first_present(['AppointmentDate', 'DateofAppointment', 'dateofappointment'])
            ),
        )
        record.setdefault(
            'probation_date_fmt',
            FirstAppointmentModel._fmt_date(
                first_present(['ProbationDate', 'ProbationCompleted', 'Prob_CompDate'])
            ),
        )
        record.setdefault(
            'due_date_pp_fmt',
            FirstAppointmentModel._fmt_date(first_present(['DueDatePP'])),
        )
        return record

    @staticmethod
    def get_probation_terms(app_id):
        return DB.fetch_all("SELECT * FROM SAL_FirstAppointment_Description_Details WHERE fk_appointmentid = ?", [app_id])

    @staticmethod
    def save(data, user_id):
        prefix = 'EST'
        if data.get('emp_id') and '-' in data['emp_id']:
            prefix = data['emp_id'].split('-')[0]
        res = DB.fetch_all("SELECT pk_appointmentid FROM SAL_FirstAppointment_Details WHERE pk_appointmentid LIKE ? + '-%'", [prefix])
        max_num = 0
        for r in res:
            try:
                num = int(r['pk_appointmentid'].split('-')[1])
                if num > max_num: max_num = num
            except: continue
        new_id = f"{prefix}-{max_num + 1}"
        
        from app.security import date_id_15, safe_date_iso
        dt_id = date_id_15()
        table_cols = FirstAppointmentModel._table_cols()

        all_fields = [
            ('pk_appointmentid', new_id),
            ('fk_empid', data['emp_id']),
            ('title', data.get('title')),
            ('description', data.get('description') or data.get('remarks')),
            ('remarks', data.get('remarks')),
            ('JoiningDate', safe_date_iso(data.get('joining_date'))),
            ('OrderNo', data.get('order_no')),
            ('AppointmentDate', safe_date_iso(data.get('appointment_date'))),
            ('DDO', data.get('ddo')),
            ('Designation', data.get('designation')),
            ('Department', data.get('department')),
            ('BasicPay', data.get('basic') or None),
            ('PayScale', data.get('pay_scale')),
            ('ProbationDate', safe_date_iso(data.get('probation_date'))),
            ('DueDatePP', safe_date_iso(data.get('due_date_pp'))),
            ('JoiningTime', data.get('joining_time')),
            ('SrNo', data.get('sr_no')),
            ('fk_insUserID', user_id),
            ('fk_insDateID', dt_id),
            ('fk_updUserID', user_id),
            ('fk_updDateID', dt_id),
        ]
        use_fields = [(col, val) for col, val in all_fields if not table_cols or col in table_cols]
        col_sql = ', '.join(f'[{c}]' for c, _ in use_fields)
        ph_sql = ', '.join('?' for _ in use_fields)
        DB.execute(
            f"INSERT INTO SAL_FirstAppointment_Details ({col_sql}) VALUES ({ph_sql})",
            [v for _, v in use_fields],
        )
        return new_id

    @staticmethod
    def update(app_id, data, user_id):
        from app.security import date_id_15, safe_date_iso
        dt_id = date_id_15()
        table_cols = FirstAppointmentModel._table_cols()

        all_fields = [
            ('title', data.get('title')),
            ('description', data.get('description') or data.get('remarks')),
            ('remarks', data.get('remarks')),
            ('JoiningDate', safe_date_iso(data.get('joining_date'))),
            ('OrderNo', data.get('order_no')),
            ('AppointmentDate', safe_date_iso(data.get('appointment_date'))),
            ('DDO', data.get('ddo')),
            ('Designation', data.get('designation')),
            ('Department', data.get('department')),
            ('BasicPay', data.get('basic') or None),
            ('PayScale', data.get('pay_scale')),
            ('ProbationDate', safe_date_iso(data.get('probation_date'))),
            ('DueDatePP', safe_date_iso(data.get('due_date_pp'))),
            ('JoiningTime', data.get('joining_time')),
            ('SrNo', data.get('sr_no')),
            ('fk_updUserID', user_id),
            ('fk_updDateID', dt_id),
        ]
        use_fields = [(col, val) for col, val in all_fields if not table_cols or col in table_cols]
        set_sql = ', '.join(f'[{c}] = ?' for c, _ in use_fields)
        DB.execute(
            f"UPDATE SAL_FirstAppointment_Details SET {set_sql} WHERE pk_appointmentid = ?",
            [v for _, v in use_fields] + [app_id],
        )
        return app_id

    @staticmethod
    def save_probation_terms(app_id, terms, fulfills):
        DB.execute("DELETE FROM SAL_FirstAppointment_Description_Details WHERE fk_appointmentid = ?", [app_id])
        for term, fulfill in zip(terms, fulfills):
            if term.strip():
                DB.execute("INSERT INTO SAL_FirstAppointment_Description_Details (description, description2, fk_appointmentid) VALUES (?, ?, ?)",
                          [term.strip(), fulfill.strip(), app_id])

    @staticmethod
    def delete(app_id):
        DB.execute("DELETE FROM SAL_FirstAppointment_Description_Details WHERE fk_appointmentid = ?", [app_id])
        return DB.execute("DELETE FROM SAL_FirstAppointment_Details WHERE pk_appointmentid = ?", [app_id])

class IncrementModel:
    """Mapped to live HAU Establishment table `sal_emp_promotion_increment_payrevision_detail`."""

    INC_STATUSES = ('A', 'D', 'I', 'N', 'O', 'R', 'S', 'T', 'U', 'V', 'W', 'X', 'Y', 'SR', 'SA', 'SB', 'PP', 'AI', 'RC', 'RV')
    PROMO_STATUSES = ('P', 'H', 'T', 'S2', 'S3', 'RD', 'CC', 'AD')

    @staticmethod
    def get_latest_career_state(emp_id):
        """Match live sal_emp_increment_payrevision_detailt.aspx and sal_emp_promotion_detail.aspx:
        Pre-fill DDO, Department, Designation, Basic, Pay Scale from the employee's latest row
        in sal_emp_promotion_increment_payrevision_detail (ORDER BY pk_proincid DESC).
        """
        if not emp_id:
            return None
        return DB.fetch_one("""
            SELECT TOP 1
                pk_proincid,
                NULLIF(LTRIM(RTRIM(ISNULL(NewDDO, ''))), '') as ddo_name,
                NULLIF(LTRIM(RTRIM(ISNULL(NewDepartment, ''))), '') as dept_name,
                NULLIF(LTRIM(RTRIM(ISNULL(NewDesignation, ''))), '') as designation,
                NULLIF(LTRIM(RTRIM(ISNULL(NewBasic, ''))), '') as basic,
                NULLIF(LTRIM(RTRIM(ISNULL(NewPayScale, ''))), '') as pay_scale
            FROM sal_emp_promotion_increment_payrevision_detail
            WHERE fk_empid = ?
            ORDER BY pk_proincid DESC
        """, [emp_id])

    @staticmethod
    def get_promotion_terms(proinc_id):
        from app.security import safe_int
        pk = safe_int(proinc_id, 0)
        if not pk:
            return []
        return DB.fetch_all("""
            SELECT pk_pcwdid, TermAndCondition, WhenAndHow
            FROM sal_emp_promotion_condition_when_detail
            WHERE fk_proincid = ?
            ORDER BY pk_pcwdid ASC
        """, [pk])

    @staticmethod
    def save_promotion_terms(proinc_id, emp_id, terms, fulfills):
        from app.security import safe_int, safe_str
        pk = safe_int(proinc_id, 0)
        if not pk:
            return
        DB.execute("DELETE FROM sal_emp_promotion_condition_when_detail WHERE fk_proincid = ?", [pk])
        for t, f in zip(terms or [], fulfills or []):
            ts = safe_str(t, 500)
            fs = safe_str(f, 500)
            if ts or fs:
                DB.execute("""
                    INSERT INTO sal_emp_promotion_condition_when_detail (fk_proincid, fk_empid, TermAndCondition, WhenAndHow)
                    VALUES (?, ?, ?, ?)
                """, [pk, safe_str(emp_id, 20), ts, fs])

    @staticmethod
    def get_employee_increments(emp_id, promo_type='I'):
        if promo_type == 'I':
            codes = ",".join(f"'{c}'" for c in IncrementModel.INC_STATUSES)
            where = f"P.fk_empid = ? AND LTRIM(RTRIM(P.Status)) IN ({codes})"
            params = [emp_id]
        elif promo_type == 'P':
            codes = ",".join(f"'{c}'" for c in IncrementModel.PROMO_STATUSES)
            where = f"P.fk_empid = ? AND LTRIM(RTRIM(P.Status)) IN ({codes})"
            params = [emp_id]
        else:
            where = "P.fk_empid = ? AND LTRIM(RTRIM(P.Status)) = ?"
            params = [emp_id, promo_type]
        return DB.fetch_all(f"""
            SELECT P.pk_proincid as id,
                   P.pk_proincid,
                   P.fk_empid,
                   P.OrdeNo as promotioncode,
                   LTRIM(RTRIM(P.Status)) as ptstatus,
                   P.DateofPromotion as dated_fmt,
                   P.DateofPromotionOther as order_date_fmt,
                   ISNULL(P.OldBasic, '') as earlierbasic,
                   ISNULL(P.NewBasic, '') as newbasic,
                   ISNULL(P.PreviousPayScale, '') as leveltype,
                   ISNULL(P.NewPayScale, '') as levelname,
                   ISNULL(P.OldDDO, '') as ddo_name,
                   ISNULL(P.NewDDO, '') as Newpostingddo,
                   ISNULL(P.OldDepartment, '') as OldDepartment,
                   ISNULL(P.NewDepartment, '') as NewDepartment,
                   ISNULL(P.OldDesignation, '') as OldDesignation,
                   ISNULL(P.NewDesignation, '') as NewDesignation,
                   ISNULL(P.Remarks, '') as remarks,
                   E.empcode, E.empname
            FROM sal_emp_promotion_increment_payrevision_detail P
            LEFT JOIN SAL_Employee_Mst E ON P.fk_empid = E.pk_empid
            WHERE {where}
            ORDER BY LTRIM(RTRIM(P.Status)) ASC, P.pk_proincid ASC
        """, params)

    @staticmethod
    def get_by_id(pid):
        from app.security import safe_int
        pk = safe_int(pid, 0)
        if not pk:
            return None
        return DB.fetch_one("""
            SELECT P.pk_proincid as id,
                   P.pk_proincid,
                   P.fk_empid,
                   P.OrdeNo as promotioncode,
                   LTRIM(RTRIM(P.Status)) as ptstatus,
                   P.DateofPromotion as dated_fmt,
                   P.DateofPromotionOther as order_date_fmt,
                   ISNULL(P.OldBasic, '') as earlierbasic,
                   ISNULL(P.NewBasic, '') as newbasic,
                   ISNULL(P.PreviousPayScale, '') as leveltype,
                   ISNULL(P.NewPayScale, '') as levelname,
                   ISNULL(P.GradePay_GP, '') as earliergradepay,
                   ISNULL(P.NewGradePay_GP, '') as newgradepay,
                   ISNULL(P.AnnualIncrement, '') as annual_inc,
                   ISNULL(P.PayBand, '') as earlierincamt,
                   ISNULL(P.NewPayBand, '') as newincamt,
                   ISNULL(P.SpecialPay, '0') as earlierspecialpay,
                   ISNULL(P.NewSpecialPay, '0') as newspecialpay,
                   ISNULL(P.NPA, '0') as description1,
                   ISNULL(P.NewNPA, '0') as description2,
                   ISNULL(P.CA, '0') as description3,
                   ISNULL(P.NewCA, '0') as description4,
                   ISNULL(P.PP, '0') as earlierpersonalpay,
                   ISNULL(P.NewPP, '0') as newpersonalpay,
                   ISNULL(P.Others, '0') as description5,
                   ISNULL(P.New_others, '0') as newworkdetails,
                   ISNULL(P.OldDDO, '') as ddo_name,
                   ISNULL(P.NewDDO, '') as Newpostingddo,
                   ISNULL(P.OldDepartment, '') as OldDepartment,
                   ISNULL(P.NewDepartment, '') as NewDepartment,
                   ISNULL(P.OldDesignation, '') as OldDesignation,
                   ISNULL(P.NewDesignation, '') as NewDesignation,
                   ISNULL(P.PromotionType, '') as promo_type_sel,
                   ISNULL(P.ModeOfAppointment, '') as title,
                   ISNULL(P.SrNo, '') as SrNo,
                   ISNULL(P.Remarks, '') as remarks,
                   CONVERT(varchar, P.ProbationCompleted, 103) as prob_date_fmt,
                   CONVERT(varchar, P.DueDatePP, 103) as due_date_pp_fmt,
                   CONVERT(varchar, P.DateofJoinning, 103) as doj_fmt
            FROM sal_emp_promotion_increment_payrevision_detail P
            WHERE P.pk_proincid = ?
        """, [pk])

    @staticmethod
    def save(data, user_id):
        from app.security import safe_date_iso, safe_int, safe_str
        from datetime import datetime
        pid = safe_int(data.get('pid'), 0)
        emp_id = safe_str(data.get('emp_id'), 20)
        pt_status = safe_str(data.get('promo_type') or data.get('status') or 'I', 4)

        def to_dmy(raw):
            iso = safe_date_iso(raw)
            if iso and len(iso) == 10:
                return f"{iso[8:10]}/{iso[5:7]}/{iso[0:4]}"
            return safe_str(raw, 20)

        dated_dmy = to_dmy(data.get('dated')) or to_dmy(data.get('order_date')) or datetime.now().strftime('%d/%m/%Y')
        order_date_dmy = to_dmy(data.get('order_date')) or dated_dmy
        emp_info = EmployeeModel.get_employee_full_details(emp_id) or {}

        old_ddo = safe_str(data.get('old_ddo'), 100) or safe_str(emp_info.get('ddo_name'), 100)
        new_ddo = safe_str(data.get('new_ddo'), 100) or old_ddo
        old_dept = safe_str(data.get('old_dept'), 100) or safe_str(emp_info.get('dept_name'), 100)
        new_dept = safe_str(data.get('new_dept'), 100) or old_dept
        old_desg = safe_str(data.get('old_desg'), 100) or safe_str(emp_info.get('designation'), 100)
        new_desg = safe_str(data.get('new_desg'), 100) or old_desg

        params = [
            emp_id,
            safe_date_iso(data.get('doj')),
            dated_dmy,
            order_date_dmy,
            safe_str(data.get('order_no'), 150) or 'Annual Increment',
            old_ddo, new_ddo, old_dept, new_dept, old_desg, new_desg,
            safe_str(data.get('old_basic'), 50), safe_str(data.get('new_basic'), 50),
            safe_str(data.get('old_scale'), 100), safe_str(data.get('new_scale'), 100),
            pt_status,
            safe_str(data.get('remarks'), 255),
            safe_str(data.get('promo_type_sel'), 50),
            safe_str(data.get('old_pb'), 50), safe_str(data.get('new_pb'), 50),
            safe_str(data.get('old_gp'), 50), safe_str(data.get('new_gp'), 50),
            safe_str(data.get('annual_inc'), 50),
            safe_date_iso(data.get('prob_date')),
            safe_str(data.get('old_sp'), 50), safe_str(data.get('new_sp'), 50),
            safe_str(data.get('old_npa'), 50), safe_str(data.get('new_npa'), 50),
            safe_str(data.get('old_ca'), 50), safe_str(data.get('new_ca'), 50),
            safe_str(data.get('old_pp'), 50), safe_str(data.get('new_pp'), 50),
            safe_str(data.get('old_others'), 50), safe_str(data.get('new_others'), 50),
            safe_date_iso(data.get('due_date_pp')),
            safe_str(data.get('sr_no'), 50),
            safe_str(data.get('app_mode'), 50),
            safe_str(emp_info.get('fk_locid') or 'VC-3', 15),
            safe_str(user_id, 20),
        ]

        if pid:
            DB.execute("""
                UPDATE sal_emp_promotion_increment_payrevision_detail SET
                    fk_empid = ?, DateofJoinning = ?, DateofPromotion = ?, DateofPromotionOther = ?,
                    OrdeNo = ?, OldDDO = ?, NewDDO = ?, OldDepartment = ?, NewDepartment = ?,
                    OldDesignation = ?, NewDesignation = ?, OldBasic = ?, NewBasic = ?,
                    PreviousPayScale = ?, NewPayScale = ?, Status = ?, Remarks = ?, PromotionType = ?,
                    PayBand = ?, NewPayBand = ?, GradePay_GP = ?, NewGradePay_GP = ?, AnnualIncrement = ?,
                    ProbationCompleted = ?, SpecialPay = ?, NewSpecialPay = ?, NPA = ?, NewNPA = ?,
                    CA = ?, NewCA = ?, PP = ?, NewPP = ?, Others = ?, New_others = ?,
                    DueDatePP = ?, SrNo = ?, ModeOfAppointment = ?, fk_insLocrID = ?, fk_insUserID = ?
                WHERE pk_proincid = ?
            """, params + [pid])
            return pid
        else:
            DB.execute("""
                INSERT INTO sal_emp_promotion_increment_payrevision_detail (
                    fk_empid, DateofJoinning, DateofPromotion, DateofPromotionOther,
                    OrdeNo, OldDDO, NewDDO, OldDepartment, NewDepartment,
                    OldDesignation, NewDesignation, OldBasic, NewBasic,
                    PreviousPayScale, NewPayScale, Status, Remarks, PromotionType,
                    PayBand, NewPayBand, GradePay_GP, NewGradePay_GP, AnnualIncrement,
                    ProbationCompleted, SpecialPay, NewSpecialPay, NPA, NewNPA,
                    CA, NewCA, PP, NewPP, Others, New_others,
                    DueDatePP, SrNo, ModeOfAppointment, fk_insLocrID, fk_insUserID
                ) VALUES (
                    ?, ?, ?, ?,
                    ?, ?, ?, ?, ?,
                    ?, ?, ?, ?,
                    ?, ?, ?, ?, ?,
                    ?, ?, ?, ?, ?,
                    ?, ?, ?, ?, ?,
                    ?, ?, ?, ?, ?, ?,
                    ?, ?, ?, ?, ?
                )
            """, params)
            return DB.fetch_scalar("SELECT MAX(pk_proincid) FROM sal_emp_promotion_increment_payrevision_detail WHERE fk_empid = ?", [emp_id])

    @staticmethod
    def delete(pid):
        from app.security import safe_int
        pk = safe_int(pid, 0)
        DB.execute("DELETE FROM sal_emp_promotion_condition_when_detail WHERE fk_proincid = ?", [pk])
        return DB.execute("DELETE FROM sal_emp_promotion_increment_payrevision_detail WHERE pk_proincid = ?", [pk])

class NoDuesModel:
    @staticmethod
    def get_employee_dues(emp_id):
        return DB.fetch_all("""
            SELECT N.pk_DueId as id, N.*, D.description as dept_name
            FROM SAL_Employee_NoDues_Detail N
            LEFT JOIN Department_Mst D ON N.fk_deptid = D.pk_deptid
            WHERE N.fk_empid = ?
        """, [emp_id])

    @staticmethod
    def get_by_id(due_id):
        return DB.fetch_one("SELECT pk_DueId as id, * FROM SAL_Employee_NoDues_Detail WHERE pk_DueId = ?", [due_id])

    @staticmethod
    def save(data, user_id):
        from app.security import date_id_15
        due_id = (data.get('due_id') or '').strip()
        dt_id = date_id_15()
        base = [
            data['emp_id'], data.get('dept_id') or '', data.get('due_pending') or 'No',
            data.get('remarks')
        ]
        if due_id:
            sql = """
                UPDATE SAL_Employee_NoDues_Detail SET
                fk_empid = ?, fk_deptid = ?, DuePending = ?, 
                Remarks = ?, fk_updUserID = ?, fk_updDateID = ?
                WHERE pk_DueId = ?
            """
            return DB.execute(sql, base + [user_id, dt_id, due_id])
        else:
            sql = """
                INSERT INTO SAL_Employee_NoDues_Detail (
                    fk_empid, fk_deptid, DuePending, Remarks, 
                    fk_insUserID, fk_insDateID, fk_updUserID, fk_updDateID
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            """
            return DB.execute(sql, base + [user_id, dt_id, user_id, dt_id])

    @staticmethod
    def delete(due_id):
        return DB.execute("DELETE FROM SAL_Employee_NoDues_Detail WHERE pk_DueId = ?", [due_id])

class EarnedLeaveModel:
    @staticmethod
    def search_employees_dropdown(q='', limit=200):
        from app.security import safe_str
        qs = safe_str(q, 80)
        if qs:
            like = f"%{qs}%"
            return DB.fetch_all(f"""
                SELECT TOP {int(limit)} E.pk_empid AS id,
                       LTRIM(RTRIM(ISNULL(E.empname, ''))) + ' | ' + LTRIM(RTRIM(ISNULL(E.empcode, ''))) AS name,
                       E.empcode, E.empname
                FROM SAL_Employee_Mst E
                WHERE ISNULL(E.empcode, '') LIKE ? OR ISNULL(E.empname, '') LIKE ?
                ORDER BY E.empname ASC, E.empcode ASC
            """, [like, like])
        return DB.fetch_all(f"""
            SELECT TOP {int(limit)} E.pk_empid AS id,
                   LTRIM(RTRIM(ISNULL(E.empname, ''))) + ' | ' + LTRIM(RTRIM(ISNULL(E.empcode, ''))) AS name,
                   E.empcode, E.empname
            FROM SAL_Employee_Mst E
            WHERE ISNULL(E.employeeleftstatus, 'N') = 'N'
            ORDER BY E.empname ASC, E.empcode ASC
        """)

    @staticmethod
    def get_employee_el_details(emp_id, page=None, per_page=10):
        base_sql = """
            SELECT EL.pk_elid as id, EL.*, E.empname, E.empcode,
                   ISNULL(EL.dutydays, EL.totaldays) as display_days,
                   CONVERT(varchar, EL.dutyfrom_date, 103) as duty_from_fmt,
                   CONVERT(varchar, EL.dytyto_date, 103) as duty_to_fmt,
                   CONVERT(varchar, EL.leavefrom_date, 103) as leave_from_fmt,
                   CONVERT(varchar, EL.leaveto_date, 103) as leave_to_fmt
            FROM SAL_EarnedLeave_Details_Old EL
            LEFT JOIN SAL_Employee_Mst E ON EL.fk_empid = E.pk_empid
            WHERE EL.fk_empid = ?
            ORDER BY EL.sno_for_emp ASC, EL.pk_elid ASC
        """
        if page is None:
            return DB.fetch_all(base_sql, [emp_id])
        total = DB.fetch_scalar("SELECT COUNT(*) FROM SAL_EarnedLeave_Details_Old WHERE fk_empid = ?", [emp_id]) or 0
        offset = max(0, (int(page) - 1) * int(per_page))
        rows = DB.fetch_all(
            base_sql + f" OFFSET {offset} ROWS FETCH NEXT {int(per_page)} ROWS ONLY",
            [emp_id],
        )
        return rows, int(total)

    @staticmethod
    def get_by_id(el_id):
        return DB.fetch_one("""
            SELECT EL.pk_elid as id, EL.*,
                   CONVERT(varchar, EL.dutyfrom_date, 103) as duty_from_fmt,
                   CONVERT(varchar, EL.dytyto_date, 103) as duty_to_fmt,
                   CONVERT(varchar, EL.leavefrom_date, 103) as leave_from_fmt,
                   CONVERT(varchar, EL.leaveto_date, 103) as leave_to_fmt
            FROM SAL_EarnedLeave_Details_Old EL
            WHERE EL.pk_elid = ?
        """, [el_id])

    @staticmethod
    def save(data, user_id):
        from datetime import datetime, timedelta
        from app.security import safe_date_iso, safe_int
        emp_id = (data.get('emp_id') or '').strip()
        l_from_s = safe_date_iso(data.get('leave_from') or data.get('from_date'))
        l_to_s = safe_date_iso(data.get('leave_to') or data.get('to_date'))
        lt_id = safe_int(data.get('leave_type_id'), 0)
        if not (emp_id and l_from_s and l_to_s and lt_id):
            raise ValueError('Employee, From Date, To Date, and Leave Type are required.')
        l_from = datetime.strptime(l_from_s, '%Y-%m-%d').date()
        l_to = datetime.strptime(l_to_s, '%Y-%m-%d').date()
        if l_to < l_from:
            raise ValueError('To Date cannot be earlier than From Date.')

        # Auto-calculate Duty From / Duty To / Duty Days / Leave Earned / Leave at Credit / Balance (matches live 1/11 rule)
        prev = DB.fetch_one("""
            SELECT TOP 1 sno_for_emp, leaveto_date, el_balance
            FROM SAL_EarnedLeave_Details_Old
            WHERE fk_empid = ?
            ORDER BY sno_for_emp DESC, pk_elid DESC
        """, [emp_id])
        if prev and prev.get('leaveto_date'):
            prev_lt = prev['leaveto_date'].date() if hasattr(prev['leaveto_date'], 'date') else prev['leaveto_date']
            d_from = prev_lt + timedelta(days=1)
            prev_bal = float(prev.get('el_balance') or 0.0)
            next_sno = int(prev.get('sno_for_emp') or 0) + 1
        else:
            doj_row = DB.fetch_one("SELECT COALESCE(dateofjoining, dateofappointment) AS doj FROM SAL_EmployeeOther_Details WHERE fk_empid = ?", [emp_id])
            if doj_row and doj_row.get('doj'):
                d_from = doj_row['doj'].date() if hasattr(doj_row['doj'], 'date') else doj_row['doj']
            else:
                d_from = l_from
            prev_bal = 0.0
            next_sno = 1

        d_to = l_from - timedelta(days=1)
        duty_days = max(0, (d_to - d_from).days + 1) if d_to >= d_from else 0
        el_earned = round(duty_days / 11.0, 2)
        el_total = round(prev_bal + el_earned, 2)

        taken_days = (l_to - l_from).days + 1
        leave_days = float(taken_days) if lt_id == 2 else 0.0
        ml = float(taken_days) if lt_id == 46 else 0.0
        eol = float(taken_days) if lt_id == 17 else 0.0
        hpl = float(taken_days) if lt_id == 12 else 0.0
        mtl = float(taken_days) if lt_id in (14, 15, 43) else 0.0
        ccl = float(taken_days) if lt_id == 8 else 0.0
        sl = float(taken_days) if lt_id == 16 else 0.0
        el_balance = round(el_total - leave_days, 2)

        sql = """
            INSERT INTO SAL_EarnedLeave_Details_Old (
                fk_empid, sno_for_emp, dutyfrom_date, dytyto_date, totaldays, dutydays,
                el_earned, el_total, leavefrom_date, leaveto_date, leave_days, el_balance,
                ML, EOL, HPL, MTL, fk_leaveid, CCL, SL, LeaveTypeNature
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 0)
        """
        return DB.execute(sql, [
            emp_id, next_sno, d_from.strftime('%Y-%m-%d'), d_to.strftime('%Y-%m-%d'),
            float(duty_days), float(duty_days), el_earned, el_total,
            l_from_s, l_to_s, leave_days, el_balance,
            ml, eol, hpl, mtl, lt_id, ccl, sl,
        ])

    @staticmethod
    def delete(el_id):
        return DB.execute("DELETE FROM SAL_EarnedLeave_Details_Old WHERE pk_elid = ?", [el_id])

class DisciplinaryModel:
    @staticmethod
    def get_employee_records(emp_id):
        return DB.fetch_all("""
            SELECT pk_discid as id, *,
                   CONVERT(varchar, dated, 103) as dated_fmt
            FROM EST_Disciplinary_Action_Details
            WHERE fk_empid = ? AND ISNULL(IsDeleted, 0) = 0
            ORDER BY dated DESC, pk_discid DESC
        """, [emp_id])

    @staticmethod
    def get_by_id(disc_id):
        return DB.fetch_one("""
            SELECT pk_discid as id, *, 
                   CONVERT(varchar, dated, 103) as dated_fmt,
                   CONVERT(varchar, dated, 23) as dated_iso
            FROM EST_Disciplinary_Action_Details WHERE pk_discid = ?
        """, [disc_id])

    @staticmethod
    def save(data, user_id):
        from app.security import date_id_15, next_prefixed_id, safe_date_iso, safe_int, safe_str
        disc_id = (data.get('disc_id') or '').strip()
        dt_id = date_id_15()
        order_no = safe_int(data.get('orderno'), 0, 0) or None
        base = [
            data['emp_id'], safe_date_iso(data.get('dated')) or '2026-01-01',
            safe_str(data.get('discaction'), 255), data.get('filename'),
            safe_str(data.get('remarks'), 255), order_no,
            safe_str(data.get('action_type'), 15)
        ]
        remove_file = str(data.get('remove_file') or '0') == '1'
        if disc_id:
            if remove_file and not data.get('filename'):
                sql = """
                    UPDATE EST_Disciplinary_Action_Details SET
                    fk_empid = ?, dated = ?, discaction = ?,
                    filename = NULL, remarks = ?, OrderNo = ?,
                    ActionTypes = ?, fk_updUserID = ?, fk_updDateID = ?
                    WHERE pk_discid = ?
                """
                return DB.execute(sql, [base[0], base[1], base[2], base[4], base[5], base[6], user_id, dt_id, disc_id])
            sql = """
                UPDATE EST_Disciplinary_Action_Details SET
                fk_empid = ?, dated = ?, discaction = ?, 
                filename = ISNULL(?, filename), remarks = ?, OrderNo = ?, 
                ActionTypes = ?, fk_updUserID = ?, fk_updDateID = ?
                WHERE pk_discid = ?
            """
            return DB.execute(sql, base + [user_id, dt_id, disc_id])
        else:
            new_id = next_prefixed_id('EST_Disciplinary_Action_Details', 'pk_discid', 'DA-')
            sql = """
                INSERT INTO EST_Disciplinary_Action_Details (
                    pk_discid, fk_empid, dated, discaction, filename, remarks, 
                    OrderNo, ActionTypes, IsDeleted,
                    fk_insUserID, fk_insDateID, fk_updUserID, fk_updDateID
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, 0, ?, ?, ?, ?)
            """
            return DB.execute(sql, [new_id] + base + [user_id, dt_id, user_id, dt_id])

    @staticmethod
    def delete(disc_id):
        return DB.execute("UPDATE EST_Disciplinary_Action_Details SET IsDeleted = 1 WHERE pk_discid = ?", [disc_id])

class BookGrantModel:
    @staticmethod
    def get_employee_grants(emp_id):
        return DB.fetch_all("""
            SELECT pk_grantId as id, *, 
                   fk_yearId as year_name
            FROM SAL_BookGrantDetails_Details WHERE fk_empid = ?
        """, [emp_id])

    @staticmethod
    def get_by_id(grant_id):
        return DB.fetch_one("SELECT pk_grantId as id, * FROM SAL_BookGrantDetails_Details WHERE pk_grantId = ?", [grant_id])

    @staticmethod
    def save(data, user_id):
        from app.security import safe_int, safe_str
        grant_id = safe_int(data.get('grant_id'), 0)
        year_id = safe_int(data.get('year_id'), 0) or None
        amount = safe_int(data.get('amount'), 0)
        params = [
            data['emp_id'], year_id, safe_str(data.get('child_name'), 500),
            amount, safe_str(data.get('class_name'), 500)
        ]
        if grant_id:
            sql = """
                UPDATE SAL_BookGrantDetails_Details SET
                fk_empid = ?, fk_yearId = ?, ChildrenName = ?, 
                Amount = ?, ClassName = ?, UpdateDate = GETDATE()
                WHERE pk_grantId = ?
            """
            return DB.execute(sql, params + [grant_id])
        else:
            sql = """
                INSERT INTO SAL_BookGrantDetails_Details (
                    fk_empid, fk_yearId, ChildrenName, Amount, ClassName, InsertDate
                ) VALUES (?, ?, ?, ?, ?, GETDATE())
            """
            return DB.execute(sql, params)

    @staticmethod
    def delete(grant_id):
        return DB.execute("DELETE FROM SAL_BookGrantDetails_Details WHERE pk_grantId = ?", [grant_id])

class BonusModel:
    @staticmethod
    def get_employee_bonuses(emp_id):
        return DB.fetch_all("""
            SELECT Pk_BonusId as id, YearId as year_id, BonusAmount as amount
            FROM SAL_EmployeeBonusAmount_dtl WHERE Fk_Empid = ?
            ORDER BY YearId DESC
        """, [emp_id])

    @staticmethod
    def get_by_id(bonus_id):
        return DB.fetch_one("SELECT Pk_BonusId as id, * FROM SAL_EmployeeBonusAmount_dtl WHERE Pk_BonusId = ?", [bonus_id])

    @staticmethod
    def save(data, user_id):
        from app.security import safe_int, safe_float, safe_str
        bonus_id = safe_int(data.get('bonus_id'), 0)
        params = [data['emp_id'], safe_str(data.get('year_id'), 15), safe_float(data.get('amount'), 0.0)]
        if bonus_id:
            sql = """
                UPDATE SAL_EmployeeBonusAmount_dtl SET
                Fk_Empid = ?, YearId = ?, BonusAmount = ?, 
                UpdateUserId = ?, UpdateDate = GETDATE()
                WHERE Pk_BonusId = ?
            """
            return DB.execute(sql, params + [user_id, bonus_id])
        else:
            sql = """
                INSERT INTO SAL_EmployeeBonusAmount_dtl (
                    Fk_Empid, YearId, BonusAmount, InsertUserId, InsertDate
                ) VALUES (?, ?, ?, ?, GETDATE())
            """
            return DB.execute(sql, params + [user_id])

    @staticmethod
    def delete(bonus_id):
        return DB.execute("DELETE FROM SAL_EmployeeBonusAmount_dtl WHERE Pk_BonusId = ?", [bonus_id])

class PropertyReturnModel:
    @staticmethod
    def get_fin_years():
        return DB.fetch_all("""
            SELECT pk_finid as id,
                   CASE WHEN date1 IS NOT NULL AND date2 IS NOT NULL
                        THEN CAST(YEAR(date1) AS varchar) + '-' + CAST(YEAR(date2) AS varchar)
                        ELSE CAST(Lyear AS varchar) END as name
            FROM SAL_Financial_Year
            ORDER BY date1 DESC, Lyear DESC
        """)

    @staticmethod
    def get_employee_details(emp_id):
        return DB.fetch_one("""
            SELECT E.empname, E.empcode, D.Description as ddo_name, DP.description as dept_name,
            DS.designation
            FROM SAL_Employee_Mst E
            LEFT JOIN DDO_Mst D ON E.fk_ddoid = D.pk_ddoid
            LEFT JOIN Department_Mst DP ON E.fk_deptid = DP.pk_deptid
            LEFT JOIN SAL_Designation_Mst DS ON E.fk_desgid = DS.pk_desgid
            WHERE E.pk_empid = ?
        """, [emp_id])

    @staticmethod
    def get_property_returns(emp_id):
        return DB.fetch_all("""
            SELECT r.PkAnnualID as id, E.empcode as emp_id, r.Fk_Finid as fin_id,
            CAST(YEAR(f.date1) AS varchar) + '-' + CAST(YEAR(f.date2) AS varchar) as fin_year, 
            r.Insertdate as return_date, r.IsFinalApp
            FROM Emp_AnnualProperty_return_Mst r
            LEFT JOIN SAL_Financial_Year f ON r.Fk_Finid = f.pk_finid
            LEFT JOIN SAL_Employee_Mst E ON r.Fk_empid = E.pk_empid
            WHERE r.Fk_empid = ?
            ORDER BY f.date1 ASC, r.PkAnnualID ASC
        """, [emp_id])

    @staticmethod
    def get_return_by_id(pro_id, emp_id=None):
        if emp_id:
            main = DB.fetch_one("SELECT * FROM Emp_AnnualProperty_return_Mst WHERE PkAnnualID = ? AND Fk_empid = ?", [pro_id, emp_id])
        else:
            main = DB.fetch_one("SELECT * FROM Emp_AnnualProperty_return_Mst WHERE PkAnnualID = ?", [pro_id])
        if not main:
            return None
        
        # Movable = HomeDtl
        movable = DB.fetch_all("SELECT * FROM Emp_AnnualProperty_return_HomeDtl WHERE FkAnnualID = ?", [pro_id])
        # Loans = LoanDtl
        loans = DB.fetch_all("SELECT * FROM Emp_AnnualProperty_return_LoanDtl WHERE FkAnnualID = ?", [pro_id])
        # Immovable = BenamidarDtl
        immovable = DB.fetch_all("SELECT * FROM Emp_AnnualProperty_return_BenamidarDtl WHERE FkAnnualID = ?", [pro_id])
        
        return {
            'main': main,
            'movable': movable,
            'loans': loans,
            'immovable': immovable
        }

    @staticmethod
    def get_latest_return(emp_id):
        latest = DB.fetch_one("""
            SELECT TOP 1 PkAnnualID 
            FROM Emp_AnnualProperty_return_Mst 
            WHERE Fk_empid = ?
            ORDER BY PkAnnualID DESC
        """, [emp_id])
        if latest:
            return PropertyReturnModel.get_return_by_id(latest['PkAnnualID'], emp_id=emp_id)
        return None

    @staticmethod
    def submit_for_approval(pro_id, emp_id):
        return DB.execute("""
            UPDATE Emp_AnnualProperty_return_Mst 
            SET IsFinalApp = 'Y', fk_EmpIDSendTo = 'DEAN_OFFICE', UpdateDate = GETDATE()
            WHERE PkAnnualID = ? AND Fk_empid = ?
        """, [pro_id, emp_id])

    @staticmethod
    def save(data, emp_id, emp_code):
        pro_id = data.get('pro_id')
        fin_year = data.get('fin_year')
        
        if pro_id:
            # Verify ownership before updating (OWASP A01 IDOR protection)
            owned = DB.fetch_one("SELECT PkAnnualID FROM Emp_AnnualProperty_return_Mst WHERE PkAnnualID = ? AND Fk_empid = ?", [pro_id, emp_id])
            if not owned:
                raise PermissionError("Unauthorized property return update attempt.")
            DB.execute("UPDATE Emp_AnnualProperty_return_Mst SET Fk_Finid = ?, Updateuserid = ?, UpdateDate = GETDATE() WHERE PkAnnualID = ? AND Fk_empid = ?", 
                      [fin_year, emp_code, pro_id, emp_id])
            # Delete old details to re-insert
            DB.execute("DELETE FROM Emp_AnnualProperty_return_HomeDtl WHERE FkAnnualID = ?", [pro_id])
            DB.execute("DELETE FROM Emp_AnnualProperty_return_LoanDtl WHERE FkAnnualID = ?", [pro_id])
            DB.execute("DELETE FROM Emp_AnnualProperty_return_BenamidarDtl WHERE FkAnnualID = ?", [pro_id])
        else:
            # Insert new main record
            DB.execute("""
                INSERT INTO Emp_AnnualProperty_return_Mst (Fk_empid, Fk_Finid, InsertUserId, Insertdate, Updateuserid, UpdateDate, IsFinalApp)
                VALUES (?, ?, ?, GETDATE(), ?, GETDATE(), 'N')
            """, [emp_id, fin_year, emp_code, emp_code])
            
            pro_id = DB.fetch_scalar("SELECT TOP 1 PkAnnualID FROM Emp_AnnualProperty_return_Mst WHERE Fk_empid = ? ORDER BY PkAnnualID DESC", [emp_id])

        # Insert Section A: Movable (HomeDtl)
        item_desc = data.getlist('item_desc[]')
        item_val = data.getlist('item_val[]')
        item_benamidar = data.getlist('item_benamidar[]')
        item_manner = data.getlist('item_manner[]')
        item_remarks = data.getlist('item_remarks[]')
        
        for i in range(len(item_desc)):
            if item_desc[i]:
                DB.execute("""
                    INSERT INTO Emp_AnnualProperty_return_HomeDtl (FkAnnualID, Desc_O_Item, Valuesinrs, Benamidar_Name, DateOfManner, Remarks)
                    VALUES (?, ?, ?, ?, ?, ?)
                """, [pro_id, item_desc[i], item_val[i], item_benamidar[i], item_manner[i], item_remarks[i]])

        # Insert Section B: Loans (LoanDtl)
        loan_amt = data.getlist('loan_amt[]')
        loan_security = data.getlist('loan_security[]')
        loan_member = data.getlist('loan_member[]')
        loan_loanee = data.getlist('loan_loanee[]')
        loan_date = data.getlist('loan_date[]')
        loan_remarks = data.getlist('loan_remarks[]')
        
        for i in range(len(loan_amt)):
            if loan_amt[i]:
                DB.execute("""
                    INSERT INTO Emp_AnnualProperty_return_LoanDtl (FkAnnualID, AmountOfLoan, LoanInSecure, NameAvailedLoan, NameOfloanee, DateParticularLoan, LoanRemarks)
                    VALUES (?, ?, ?, ?, ?, ?, ?)
                """, [pro_id, loan_amt[i], loan_security[i], loan_member[i], loan_loanee[i], loan_date[i], loan_remarks[i]])

        # Insert Section C: Immovable (BenamidarDtl)
        prop_type = data.getlist('prop_type[]')
        prop_loc = data.getlist('prop_loc[]')
        prop_plot = data.getlist('prop_plot[]')
        prop_build = data.getlist('prop_build[]')
        prop_mode = data.getlist('prop_mode[]')
        prop_person = data.getlist('prop_person[]')
        prop_held = data.getlist('prop_held[]')
        prop_income = data.getlist('prop_income[]')
        
        for i in range(len(prop_type)):
            if prop_type[i]:
                DB.execute("""
                    INSERT INTO Emp_AnnualProperty_return_BenamidarDtl (FkAnnualID, TypeofProperty, PropertyLocated, Plot_Agri_Land, BuildingArea, ModeAcquisition, DetailsOfPerson, ownnameemployee, AnnualIncome)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                """, [pro_id, prop_type[i], prop_loc[i], prop_plot[i], prop_build[i], prop_mode[i], prop_person[i], prop_held[i], prop_income[i]])

        return pro_id

    @staticmethod
    def delete(pro_id, emp_id=None):
        if emp_id:
            owned = DB.fetch_one("SELECT PkAnnualID FROM Emp_AnnualProperty_return_Mst WHERE PkAnnualID = ? AND Fk_empid = ?", [pro_id, emp_id])
            if not owned:
                return False
        DB.execute("DELETE FROM Emp_AnnualProperty_return_HomeDtl WHERE FkAnnualID = ?", [pro_id])
        DB.execute("DELETE FROM Emp_AnnualProperty_return_LoanDtl WHERE FkAnnualID = ?", [pro_id])
        DB.execute("DELETE FROM Emp_AnnualProperty_return_BenamidarDtl WHERE FkAnnualID = ?", [pro_id])
        if emp_id:
            return DB.execute("DELETE FROM Emp_AnnualProperty_return_Mst WHERE PkAnnualID = ? AND Fk_empid = ?", [pro_id, emp_id])
        return DB.execute("DELETE FROM Emp_AnnualProperty_return_Mst WHERE PkAnnualID = ?", [pro_id])
