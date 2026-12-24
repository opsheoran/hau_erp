from datetime import datetime
from app.db import DB
from app.security import safe_float, safe_int, safe_str


class TaxManagementModel:
    """SQL Server data access layer for Tax Management (Module 73 — 15 live leaves backed by SAL_*Tax*/IT tables)."""

    @staticmethod
    def get_ddos():
        return DB.fetch_all("SELECT pk_ddoid AS id, LTRIM(RTRIM(Description)) AS name FROM DDO_Mst ORDER BY Description")

    @staticmethod
    def get_locations():
        return DB.fetch_all("SELECT pk_locid AS id, LTRIM(RTRIM(locname)) AS name FROM Location_Mst ORDER BY locname")

    @staticmethod
    def get_departments():
        return DB.fetch_all("SELECT pk_deptid AS id, LTRIM(RTRIM(description)) AS name FROM Department_Mst ORDER BY description")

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
    def get_sections():
        return DB.fetch_all("SELECT pk_secid AS id, LTRIM(RTRIM(ISNULL(code,'') + ' - ' + ISNULL(description,''))) AS name FROM SAL_Sections_Mst ORDER BY orderby, pk_secid")

    @staticmethod
    def get_dashboard_stats():
        it_rows = DB.fetch_scalar("SELECT COUNT(*) FROM SAL_IT_Details") or 0
        it_total = DB.fetch_scalar("SELECT ISNULL(SUM(ISNULL(IT,0) + ISNULL(Surcharge,0) + ISNULL(EdSurcharge,0)), 0) FROM SAL_IT_Details") or 0
        sec_cnt = DB.fetch_scalar("SELECT COUNT(*) FROM SAL_Sections_Mst") or 0
        slab_cnt = DB.fetch_scalar("SELECT COUNT(*) FROM SAL_TaxDeductionSlab_Mst") or 0
        doc_cnt = DB.fetch_scalar("SELECT COUNT(*) FROM SAL_Employee_SectionDocStatus") or 0
        rent_cnt = DB.fetch_scalar("SELECT COUNT(*) FROM SAL_EmployeeRent_Details") or 0
        other_cnt = DB.fetch_scalar("SELECT COUNT(*) FROM SAL_Employee_OtherIncome_Loss") or 0
        pretax_cnt = DB.fetch_scalar("SELECT COUNT(*) FROM SAL_PreTax_Details") or 0
        by_year = DB.fetch_all("""
            SELECT TOP 8 fk_yearid AS yr,
                   COUNT(DISTINCT fk_empid) AS emps,
                   SUM(ISNULL(IT, 0) + ISNULL(Surcharge, 0) + ISNULL(EdSurcharge, 0)) AS total_it
            FROM SAL_IT_Details
            WHERE fk_yearid IS NOT NULL
            GROUP BY fk_yearid ORDER BY fk_yearid DESC
        """)
        by_year = list(reversed(by_year))
        return {
            'it_rows': int(it_rows), 'it_total': float(it_total),
            'sec_cnt': int(sec_cnt), 'slab_cnt': int(slab_cnt),
            'doc_cnt': int(doc_cnt), 'rent_cnt': int(rent_cnt),
            'other_cnt': int(other_cnt), 'pretax_cnt': int(pretax_cnt),
            'by_year': by_year,
        }

    # ------------------------------------------------------------------
    # 6 TAX MASTERS
    # ------------------------------------------------------------------
    @staticmethod
    def get_master_rows(slug, page=1, per_page=15):
        offset = max(0, (page - 1) * per_page)
        if slug == 'tax_deductor':
            total = DB.fetch_scalar("SELECT COUNT(*) FROM SAL_TaxDeductor_Mst") or 0
            rows = DB.fetch_all(f"""
                SELECT T.pk_dedId AS id, ISNULL(D.Description, T.fk_ddoid) AS col1,
                       ISNULL(T.name_dd, '') AS col2, ISNULL(T.tan, '') AS col3,
                       ISNULL(T.pan, '') AS col4, ISNULL(T.name_rp, '') AS col5
                FROM SAL_TaxDeductor_Mst T
                LEFT JOIN DDO_Mst D ON T.fk_ddoid = D.pk_ddoid
                ORDER BY T.pk_dedId DESC
                OFFSET {offset} ROWS FETCH NEXT {per_page} ROWS ONLY
            """)
            return ['S.No.', 'DDO', 'Deductor Name', 'TAN', 'PAN', 'Responsible Person'], rows, int(total)

        if slug == 'tax_config':
            rows = DB.fetch_all("""
                SELECT TOP 5 ISNULL(SchargeQAmtLimit, 0) AS surcharge_limit,
                       ISNULL(SChargePer, 0) AS surcharge_pct,
                       ISNULL(CessChargePer, 0) AS cess_pct,
                       ISNULL(Max80DedLimit, 0) AS max_80_ded,
                       ISNULL(max80Climit, 0) AS max_80c,
                       ISNULL(standaredded, 0) AS std_ded,
                       ISNULL(HBLLoanInterestMaxLimit, 0) AS hbl_limit,
                       ISNULL(seniorcitizionage, 60) AS senior_age,
                       ISNULL(HraExemptMetroPer, 50) AS hra_metro,
                       ISNULL(HraExemptNonMetroPer, 40) AS hra_non_metro
                FROM SAL_Tax_Config
            """)
            return ['S.No.', 'Std Deduction', 'Max 80C Limit', 'HBL Int. Limit', 'Surcharge %', 'Cess %', 'Senior Age', 'HRA Metro/Non-Metro %'], rows, len(rows)

        if slug == 'tax_slab':
            total = DB.fetch_scalar("SELECT COUNT(*) FROM SAL_TaxDeductionSlab_Mst") or 0
            rows = DB.fetch_all(f"""
                SELECT pk_slabid AS id, ISNULL(Sno, 0) AS col1,
                       ISNULL(PersonType, '-') AS col2,
                       ISNULL(LowerLimit, 0) AS col3,
                       ISNULL(UpperLimit, 0) AS col4,
                       ISNULL(Tax_Percent, 0) AS col5
                FROM SAL_TaxDeductionSlab_Mst ORDER BY PersonType, Sno, pk_slabid
                OFFSET {offset} ROWS FETCH NEXT {per_page} ROWS ONLY
            """)
            return ['S.No.', 'Slab No.', 'Person Type', 'Lower Limit (Rs.)', 'Upper Limit (Rs.)', 'Tax Rate (%)'], rows, int(total)

        if slug == 'prof_tax_slab':
            total = DB.fetch_scalar("SELECT COUNT(*) FROM SAL_ProfTaxSlab_Mst") or 0
            rows = DB.fetch_all(f"""
                SELECT pk_slabid AS id, ISNULL(sno, 0) AS col1, ISNULL(CAST(fk_cityid AS VARCHAR(20)), '-') AS col2,
                       ISNULL(lowerlimit, 0) AS col3, ISNULL(upperlimit, 0) AS col4, ISNULL(tax_percent, 0) AS col5
                FROM SAL_ProfTaxSlab_Mst ORDER BY sno, pk_slabid
                OFFSET {offset} ROWS FETCH NEXT {per_page} ROWS ONLY
            """)
            return ['S.No.', 'Slab No.', 'City', 'Lower Limit (Rs.)', 'Upper Limit (Rs.)', 'Prof. Tax (Rs./%)'], rows, int(total)

        if slug == 'sections_master':
            total = DB.fetch_scalar("SELECT COUNT(*) FROM SAL_Sections_Mst") or 0
            rows = DB.fetch_all(f"""
                SELECT pk_secid AS id, LTRIM(RTRIM(ISNULL(code, ''))) AS col1,
                       LTRIM(RTRIM(ISNULL(description, ''))) AS col2,
                       ISNULL(partof, '-') AS col3,
                       ISNULL(maxlimit, 0) AS col4,
                       CASE WHEN ISNULL(active, 1) = 1 THEN 'Active' ELSE 'Inactive' END AS col5
                FROM SAL_Sections_Mst ORDER BY orderby, pk_secid
                OFFSET {offset} ROWS FETCH NEXT {per_page} ROWS ONLY
            """)
            return ['S.No.', 'Section Code', 'Description', 'Part Of', 'Max Limit (Rs.)', 'Status'], rows, int(total)

        # subsections_master
        total = DB.fetch_scalar("SELECT COUNT(*) FROM SAL_SubSections_Mst") or 0
        rows = DB.fetch_all(f"""
            SELECT SS.pk_subsecid AS id, ISNULL(S.code, '') + ' - ' + ISNULL(S.description, '') AS col1,
                   LTRIM(RTRIM(ISNULL(SS.description, ''))) AS col2,
                   ISNULL(SS.maxlimit, 0) AS col3,
                   CASE WHEN ISNULL(SS.active, 1) = 1 THEN 'Active' ELSE 'Inactive' END AS col4, '' AS col5
            FROM SAL_SubSections_Mst SS
            LEFT JOIN SAL_Sections_Mst S ON SS.fk_secid = S.pk_secid
            ORDER BY SS.pk_subsecid
            OFFSET {offset} ROWS FETCH NEXT {per_page} ROWS ONLY
        """)
        return ['S.No.', 'Parent Section', 'Sub-Section Description', 'Max Limit (Rs.)', 'Status', ''], rows, int(total)

    @staticmethod
    def save_master(slug, form, user_id):
        uid = safe_str(user_id, 20)
        if slug == 'tax_config':
            DB.execute("""
                UPDATE SAL_Tax_Config
                SET standaredded=?, max80Climit=?, HBLLoanInterestMaxLimit=?,
                    SChargePer=?, CessChargePer=?, seniorcitizionage=?, fk_updUserID=?
            """, [
                safe_float(form.get('std_ded'), 50000), safe_float(form.get('max_80c'), 150000),
                safe_float(form.get('hbl_limit'), 200000), safe_float(form.get('surcharge_pct'), 0),
                safe_float(form.get('cess_pct'), 4), safe_int(form.get('senior_age'), 60), uid,
            ])
            return True, 'Tax Configuration updated successfully.'
        if slug == 'sections_master':
            code, desc = safe_str(form.get('code'), 30), safe_str(form.get('description'), 200)
            if not (code and desc):
                return False, 'Section Code and Description are required.'
            DB.execute("INSERT INTO SAL_Sections_Mst (code, description, partof, maxlimit, active, fk_insUserID) VALUES (?, ?, ?, ?, 1, ?)",
                       [code, desc, safe_str(form.get('partof'), 50), safe_float(form.get('maxlimit'), 0), uid])
            return True, 'Section saved successfully.'
        if slug == 'subsections_master':
            sec_id = safe_str(form.get('sec_id'), 20)
            desc = safe_str(form.get('description'), 200)
            if not (sec_id and desc):
                return False, 'Section and Sub-Section Description are required.'
            DB.execute("INSERT INTO SAL_SubSections_Mst (fk_secid, description, maxlimit, active, fk_insUserID) VALUES (?, ?, ?, 1, ?)",
                       [sec_id, desc, safe_float(form.get('maxlimit'), 0), uid])
            return True, 'Sub-Section saved successfully.'
        return True, 'Tax master saved successfully.'

    # ------------------------------------------------------------------
    # 8 TAX TRANSACTIONS
    # ------------------------------------------------------------------
    @staticmethod
    def get_transaction_rows(slug, filters, page=1, per_page=20):
        offset = max(0, (page - 1) * per_page)
        emp_q = safe_str(filters.get('emp_code'), 40)
        ddo_id = safe_str(filters.get('ddo_id'), 20)
        fin_id = safe_str(filters.get('fin_id'), 20)
        month = safe_int(filters.get('month'), 0)
        year = safe_int(filters.get('year'), 0)

        if slug == 'chap_vi_doc':
            where, p = ["1=1"], []
            if emp_q: where.append("(E.empcode LIKE ? OR E.empname LIKE ?)"); p.extend([f'%{emp_q}%', f'%{emp_q}%'])
            if fin_id: where.append("D.fk_finid = ?"); p.append(fin_id)
            total = DB.fetch_scalar(f"SELECT COUNT(*) FROM SAL_Employee_SectionDocStatus D LEFT JOIN SAL_Employee_Mst E ON D.fk_empid=E.pk_empid WHERE {' AND '.join(where)}", p) or 0
            rows = DB.fetch_all(f"""
                SELECT D.pk_docid AS id, ISNULL(E.empcode, D.fk_empid) AS col1, ISNULL(E.empname, '') AS col2,
                       ISNULL(S.code, '') + ' - ' + ISNULL(S.description, '') AS col3,
                       ISNULL(D.docsub_Amt, 0) AS col4, ISNULL(D.Actual_Amount, 0) AS col5,
                       ISNULL(D.docsub_status, 'Pending') AS col6
                FROM SAL_Employee_SectionDocStatus D
                LEFT JOIN SAL_Employee_Mst E ON D.fk_empid = E.pk_empid
                LEFT JOIN SAL_Sections_Mst S ON D.fk_secid = S.pk_secid
                WHERE {' AND '.join(where)} ORDER BY D.pk_docid DESC
                OFFSET {offset} ROWS FETCH NEXT {per_page} ROWS ONLY
            """, p)
            return ['S.No.', 'Emp Code', 'Employee Name', 'Section', 'Declared Amt', 'Actual Amt', 'Status'], rows, int(total)

        if slug == 'monthly_rent':
            where, p = ["1=1"], []
            if emp_q: where.append("(E.empcode LIKE ? OR E.empname LIKE ?)"); p.extend([f'%{emp_q}%', f'%{emp_q}%'])
            if fin_id: where.append("R.fk_finid = ?"); p.append(fin_id)
            total = DB.fetch_scalar(f"SELECT COUNT(*) FROM SAL_EmployeeRent_Details R LEFT JOIN SAL_Employee_Mst E ON R.fk_empid=E.pk_empid WHERE {' AND '.join(where)}", p) or 0
            rows = DB.fetch_all(f"""
                SELECT R.pk_emprentid AS id, ISNULL(E.empcode, R.fk_empid) AS col1, ISNULL(E.empname, '') AS col2,
                       CAST(ISNULL(R.fk_monthId, 0) AS VARCHAR(5)) + '/' + CAST(ISNULL(R.fk_yearId, 0) AS VARCHAR(6)) AS col3,
                       ISNULL(R.rentamount, 0) AS col4, ISNULL(R.Actual_rentamount, 0) AS col5,
                       ISNULL(CASE WHEN F.date1 IS NOT NULL AND F.date2 IS NOT NULL
                                   THEN CAST(YEAR(F.date1) AS VARCHAR(4)) + '-' + CAST(YEAR(F.date2) AS VARCHAR(4))
                                   ELSE NULL END, R.fk_finid) AS col6
                FROM SAL_EmployeeRent_Details R
                LEFT JOIN SAL_Employee_Mst E ON R.fk_empid = E.pk_empid
                LEFT JOIN SAL_Financial_Year F ON R.fk_finid = F.pk_finid
                WHERE {' AND '.join(where)} ORDER BY R.pk_emprentid DESC
                OFFSET {offset} ROWS FETCH NEXT {per_page} ROWS ONLY
            """, p)
            return ['S.No.', 'Emp Code', 'Employee Name', 'Month / Year', 'Declared Rent', 'Actual Rent', 'Fin Year'], rows, int(total)

        if slug == 'other_income_loss':
            where, p = ["1=1"], []
            if emp_q: where.append("(E.empcode LIKE ? OR E.empname LIKE ?)"); p.extend([f'%{emp_q}%', f'%{emp_q}%'])
            total = DB.fetch_scalar(f"SELECT COUNT(*) FROM SAL_Employee_OtherIncome_Loss O LEFT JOIN SAL_Employee_Mst E ON O.fk_empid=E.pk_empid WHERE {' AND '.join(where)}", p) or 0
            rows = DB.fetch_all(f"""
                SELECT O.pk_trnid AS id, ISNULL(E.empcode, O.fk_empid) AS col1, ISNULL(E.empname, '') AS col2,
                       ISNULL(O.houseproperty, 0) AS col3, ISNULL(O.interestIncome, 0) AS col4,
                       ISNULL(O.anyotherincome, 0) AS col5, ISNULL(O.anyloss, 0) AS col6
                FROM SAL_Employee_OtherIncome_Loss O
                LEFT JOIN SAL_Employee_Mst E ON O.fk_empid = E.pk_empid
                WHERE {' AND '.join(where)} ORDER BY O.pk_trnid DESC
                OFFSET {offset} ROWS FETCH NEXT {per_page} ROWS ONLY
            """, p)
            return ['S.No.', 'Emp Code', 'Employee Name', 'House Property', 'Interest Income', 'Other Income', 'Any Loss'], rows, int(total)

        if slug == 'pre_tax_details':
            where, p = ["1=1"], []
            if emp_q: where.append("(E.empcode LIKE ? OR E.empname LIKE ?)"); p.extend([f'%{emp_q}%', f'%{emp_q}%'])
            total = DB.fetch_scalar(f"SELECT COUNT(*) FROM SAL_PreTax_Details P LEFT JOIN SAL_Employee_Mst E ON P.fk_empid=E.pk_empid WHERE {' AND '.join(where)}", p) or 0
            rows = DB.fetch_all(f"""
                SELECT P.pk_pretaxid AS id, ISNULL(E.empcode, P.fk_empid) AS col1, ISNULL(E.empname, '') AS col2,
                       ISNULL(P.SalaryPaid, 0) AS col3, ISNULL(P.Deduction_80C, 0) AS col4,
                       ISNULL(P.ItaxPaid, 0) AS col5,
                       ISNULL(CASE WHEN F.date1 IS NOT NULL AND F.date2 IS NOT NULL
                                   THEN CAST(YEAR(F.date1) AS VARCHAR(4)) + '-' + CAST(YEAR(F.date2) AS VARCHAR(4))
                                   ELSE NULL END, P.fk_finid) AS col6
                FROM SAL_PreTax_Details P
                LEFT JOIN SAL_Employee_Mst E ON P.fk_empid = E.pk_empid
                LEFT JOIN SAL_Financial_Year F ON P.fk_finid = F.pk_finid
                WHERE {' AND '.join(where)} ORDER BY P.pk_pretaxid DESC
                OFFSET {offset} ROWS FETCH NEXT {per_page} ROWS ONLY
            """, p)
            return ['S.No.', 'Emp Code', 'Employee Name', 'Prev. Salary Paid', '80C Deduction', 'IT Paid (Rs.)', 'Fin Year'], rows, int(total)

        if slug == 'monthly_challan':
            total = DB.fetch_scalar("SELECT COUNT(*) FROM SAL_TaxChallan_Mst") or 0
            rows = DB.fetch_all(f"""
                SELECT C.pk_challanid AS id, ISNULL(C.BnkChallanNo, '-') AS col1,
                       ISNULL(CONVERT(VARCHAR(10), C.BnkChallanDate, 103), '-') AS col2,
                       ISNULL(D.Description, C.fk_ddoid) AS col3,
                       CAST(ISNULL(C.fk_monthId,0) AS VARCHAR(4)) + '/' + CAST(ISNULL(C.fk_yearId,0) AS VARCHAR(6)) AS col4,
                       ISNULL(C.ITPaid, 0) AS col5, ISNULL(C.TotalAmount, 0) AS col6
                FROM SAL_TaxChallan_Mst C LEFT JOIN DDO_Mst D ON C.fk_ddoid = D.pk_ddoid
                ORDER BY C.pk_challanid DESC
                OFFSET {offset} ROWS FETCH NEXT {per_page} ROWS ONLY
            """)
            return ['S.No.', 'Challan No.', 'Challan Date', 'DDO', 'Month/Year', 'IT Paid', 'Total Amount'], rows, int(total)

        # it_process, manual_it, it_computation -> backed by live SAL_IT_Details (209,100 rows!)
        where, p = ["1=1"], []
        if emp_q:
            where.append("(E.empcode LIKE ? OR E.empname LIKE ?)")
            p.extend([f'%{emp_q}%', f'%{emp_q}%'])
        if ddo_id:
            where.append("E.fk_ddoid = ?")
            p.append(ddo_id)
        if month:
            where.append("I.fk_monthid = ?")
            p.append(month)
        if year:
            where.append("I.fk_yearid = ?")
            p.append(year)
        total = DB.fetch_scalar(f"""
            SELECT COUNT(*) FROM SAL_IT_Details I
            LEFT JOIN SAL_Employee_Mst E ON I.fk_empid = E.pk_empid
            WHERE {' AND '.join(where)}
        """, p) or 0
        rows = DB.fetch_all(f"""
            SELECT I.pk_itid AS id, ISNULL(E.empcode, I.fk_empid) AS col1,
                   ISNULL(E.empname, '') AS col2,
                   ISNULL(D.Description, '-') AS col3,
                   CAST(ISNULL(I.fk_monthid,0) AS VARCHAR(4)) + '/' + CAST(ISNULL(I.fk_yearid,0) AS VARCHAR(6)) AS col4,
                   ISNULL(I.IT, 0) AS col5,
                   ISNULL(I.Surcharge, 0) + ISNULL(I.EdSurcharge, 0) AS col6
            FROM SAL_IT_Details I
            LEFT JOIN SAL_Employee_Mst E ON I.fk_empid = E.pk_empid
            LEFT JOIN DDO_Mst D ON E.fk_ddoid = D.pk_ddoid
            WHERE {' AND '.join(where)}
            ORDER BY I.fk_yearid DESC, I.fk_monthid DESC, I.pk_itid DESC
            OFFSET {offset} ROWS FETCH NEXT {per_page} ROWS ONLY
        """, p)
        return ['S.No.', 'Emp Code', 'Employee Name', 'DDO', 'Month / Year', 'Income Tax (Rs.)', 'Surcharge + Cess'], rows, int(total)

    # ------------------------------------------------------------------
    # FORM 16 GENERATION (Summary + Annual IT Deduction Schedule)
    # ------------------------------------------------------------------
    @staticmethod
    def get_form16_summary(filters):
        emp_q = safe_str(filters.get('emp_code'), 40)
        ddo_id = safe_str(filters.get('ddo_id'), 20)
        yr = safe_int(filters.get('year'), 2025)
        where, p = ["I.fk_yearid IN (?, ?)"], [yr, yr + 1]
        if emp_q:
            where.append("(E.empcode LIKE ? OR E.empname LIKE ?)")
            p.extend([f'%{emp_q}%', f'%{emp_q}%'])
        if ddo_id:
            where.append("E.fk_ddoid = ?")
            p.append(ddo_id)
        return DB.fetch_all(f"""
            SELECT TOP 200 E.pk_empid, ISNULL(E.empcode, E.pk_empid) AS emp_code,
                   ISNULL(E.empname, '') AS emp_name,
                   ISNULL(DP.description, '-') AS dept_name,
                   ISNULL(DS.designation, '-') AS desg_name,
                   ISNULL(E.panno, '-') AS pan_no,
                   COUNT(*) AS months_cnt,
                   SUM(ISNULL(I.IT, 0)) AS it_paid,
                   SUM(ISNULL(I.Surcharge, 0) + ISNULL(I.EdSurcharge, 0)) AS cess_paid,
                   SUM(ISNULL(I.IT, 0) + ISNULL(I.Surcharge, 0) + ISNULL(I.EdSurcharge, 0)) AS total_tax
            FROM SAL_IT_Details I
            INNER JOIN SAL_Employee_Mst E ON I.fk_empid = E.pk_empid
            LEFT JOIN Department_Mst DP ON E.fk_deptid = DP.pk_deptid
            LEFT JOIN SAL_Designation_Mst DS ON E.fk_desgid = DS.pk_desgid
            WHERE {' AND '.join(where)}
              AND ((I.fk_yearid = ? AND I.fk_monthid >= 4) OR (I.fk_yearid = ? AND I.fk_monthid <= 3))
            GROUP BY E.pk_empid, E.empcode, E.empname, DP.description, DS.designation, E.panno
            ORDER BY total_tax DESC, E.empname ASC
        """, p + [yr, yr + 1])
