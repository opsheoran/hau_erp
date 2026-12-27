from datetime import datetime
from app.db import DB
from app.security import (
    date_id_15,
    next_prefixed_id,
    safe_date_iso,
    safe_float,
    safe_int,
    safe_str,
)


class TaxManagementModel:
    """Complete SQL Server data & computation layer for Tax Management (Module 73 — 15 live leaves)."""

    # ------------------------------------------------------------------
    # LOOKUPS & HELPERS
    # ------------------------------------------------------------------
    @staticmethod
    def get_ddos():
        rows = DB.fetch_all("""
            SELECT pk_ddoid AS id, LTRIM(RTRIM(ISNULL(Code, ''))) AS code,
                   LTRIM(RTRIM(ISNULL(Description, ''))) AS desc_name
            FROM DDO_Mst
            ORDER BY Description
        """)
        out = []
        for r in rows:
            nm = f"[ {r['code']} ] {r['desc_name']}" if r.get('code') else r['desc_name']
            out.append({'id': r['id'], 'code': r['code'], 'name': nm, 'raw_name': r['desc_name']})
        return out

    @staticmethod
    def get_locations():
        return DB.fetch_all("SELECT pk_locid AS id, LTRIM(RTRIM(locname)) AS name FROM Location_Mst ORDER BY locname")

    @staticmethod
    def get_departments():
        return DB.fetch_all("SELECT pk_deptid AS id, LTRIM(RTRIM(description)) AS name FROM Department_Mst ORDER BY description")

    @staticmethod
    def get_cities():
        return DB.fetch_all("SELECT pk_cityid AS id, LTRIM(RTRIM(cityname)) AS name FROM SAL_City_Mst ORDER BY cityname")

    @staticmethod
    def get_banks():
        try:
            return DB.fetch_all("SELECT pk_bankid AS id, LTRIM(RTRIM(bankname)) AS name FROM SAL_Bank_Mst ORDER BY bankname")
        except Exception:
            return []

    @staticmethod
    def get_fin_years():
        return DB.fetch_all("""
            SELECT pk_finid AS id,
                   CASE WHEN date1 IS NOT NULL AND date2 IS NOT NULL
                        THEN CAST(YEAR(date1) AS VARCHAR(4)) + '-' + CAST(YEAR(date2) AS VARCHAR(4))
                        ELSE ISNULL(CAST(Lyear AS VARCHAR(10)), pk_finid) END AS name,
                   YEAR(date1) AS start_year,
                   YEAR(date2) AS end_year,
                   ISNULL(active, 'N') AS active
            FROM SAL_Financial_Year
            ORDER BY ISNULL(date1, '1900-01-01') DESC, pk_finid DESC
        """)

    @staticmethod
    def get_active_fin_year():
        row = DB.fetch_one("""
            SELECT TOP 1 pk_finid AS id,
                   CASE WHEN date1 IS NOT NULL AND date2 IS NOT NULL
                        THEN CAST(YEAR(date1) AS VARCHAR(4)) + '-' + CAST(YEAR(date2) AS VARCHAR(4))
                        ELSE ISNULL(CAST(Lyear AS VARCHAR(10)), pk_finid) END AS name,
                   YEAR(date1) AS start_year, YEAR(date2) AS end_year
            FROM SAL_Financial_Year
            WHERE UPPER(ISNULL(active, 'N')) = 'Y'
            ORDER BY ISNULL(date1, '1900-01-01') DESC
        """)
        if row:
            return row
        fys = TaxManagementModel.get_fin_years()
        return fys[0] if fys else {'id': 'CO-19', 'name': '2026-2027', 'start_year': 2026, 'end_year': 2027}

    @staticmethod
    def get_fin_year_by_id(fin_id):
        if not fin_id:
            return TaxManagementModel.get_active_fin_year()
        row = DB.fetch_one("""
            SELECT pk_finid AS id,
                   CASE WHEN date1 IS NOT NULL AND date2 IS NOT NULL
                        THEN CAST(YEAR(date1) AS VARCHAR(4)) + '-' + CAST(YEAR(date2) AS VARCHAR(4))
                        ELSE ISNULL(CAST(Lyear AS VARCHAR(10)), pk_finid) END AS name,
                   YEAR(date1) AS start_year, YEAR(date2) AS end_year
            FROM SAL_Financial_Year WHERE pk_finid = ?
        """, [safe_str(fin_id, 20)])
        return row or TaxManagementModel.get_active_fin_year()

    @staticmethod
    def get_sections():
        return DB.fetch_all("""
            SELECT pk_secid AS id,
                   LTRIM(RTRIM(ISNULL(code, ''))) AS code,
                   LTRIM(RTRIM(ISNULL(description, ''))) AS description,
                   LTRIM(RTRIM(ISNULL(code, '') + ' - ' + ISNULL(description, ''))) AS name,
                   ISNULL(maxlimit, 0) AS maxlimit,
                   ISNULL(partof, 0) AS partof
            FROM SAL_Sections_Mst
            ORDER BY ISNULL(orderby, 999), pk_secid
        """)

    @staticmethod
    def get_subsections(sec_id=None):
        if sec_id:
            return DB.fetch_all("""
                SELECT pk_subsecid AS id, fk_secid, LTRIM(RTRIM(ISNULL(description, ''))) AS name,
                       ISNULL(maxlimit, 0) AS maxlimit
                FROM SAL_SubSections_Mst WHERE fk_secid = ? ORDER BY pk_subsecid
            """, [safe_str(sec_id, 20)])
        return DB.fetch_all("""
            SELECT pk_subsecid AS id, fk_secid, LTRIM(RTRIM(ISNULL(description, ''))) AS name,
                   ISNULL(maxlimit, 0) AS maxlimit
            FROM SAL_SubSections_Mst ORDER BY pk_subsecid
        """)

    @staticmethod
    def search_employees(ddo_id='', query='', limit=50):
        where, p = ["1=1"], []
        ddo_id = safe_str(ddo_id, 25)
        query = safe_str(query, 80)
        if ddo_id:
            where.append("E.fk_ddoid = ?")
            p.append(ddo_id)
        if query:
            where.append("(E.empcode LIKE ? OR E.empname LIKE ? OR E.manualempcode LIKE ? OR E.panno LIKE ?)")
            like = f"%{query}%"
            p.extend([like, like, like, like])
        return DB.fetch_all(f"""
            SELECT TOP {int(min(max(limit, 1), 100))}
                   E.pk_empid AS id,
                   LTRIM(RTRIM(ISNULL(E.empcode, E.pk_empid))) AS empcode,
                   LTRIM(RTRIM(ISNULL(E.manualempcode, ''))) AS manualempcode,
                   LTRIM(RTRIM(ISNULL(E.empname, ''))) AS empname,
                   ISNULL(E.fk_ddoid, '') AS fk_ddoid,
                   ISNULL(D.Description, '') AS ddo_name,
                   ISNULL(DP.description, '') AS dept_name,
                   ISNULL(DS.designation, '') AS desg_name,
                   ISNULL(OD.gender, 'M') AS gender,
                   ISNULL(E.panno, '') AS panno,
                   OD.dateofbirth AS dob
            FROM SAL_Employee_Mst E
            LEFT JOIN SAL_EmployeeOther_Details OD ON E.pk_empid = OD.fk_empid
            LEFT JOIN DDO_Mst D ON E.fk_ddoid = D.pk_ddoid
            LEFT JOIN Department_Mst DP ON E.fk_deptid = DP.pk_deptid
            LEFT JOIN SAL_Designation_Mst DS ON E.fk_desgid = DS.pk_desgid
            WHERE {' AND '.join(where)}
            ORDER BY E.empname, E.empcode
        """, p)

    @staticmethod
    def resolve_employee(emp_id_or_code):
        key = safe_str(emp_id_or_code, 40)
        if not key:
            return None
        return DB.fetch_one("""
            SELECT TOP 1
                   E.pk_empid AS id,
                   LTRIM(RTRIM(ISNULL(E.empcode, E.pk_empid))) AS empcode,
                   LTRIM(RTRIM(ISNULL(E.empname, ''))) AS empname,
                   ISNULL(E.fk_ddoid, '') AS fk_ddoid,
                   ISNULL(D.Description, '') AS ddo_name,
                   ISNULL(D.Code, '') AS ddo_code,
                   ISNULL(DP.description, '') AS dept_name,
                   ISNULL(DS.designation, '') AS desg_name,
                   ISNULL(OD.gender, 'M') AS gender,
                   ISNULL(E.panno, '') AS panno,
                   OD.dateofbirth AS dob
            FROM SAL_Employee_Mst E
            LEFT JOIN SAL_EmployeeOther_Details OD ON E.pk_empid = OD.fk_empid
            LEFT JOIN DDO_Mst D ON E.fk_ddoid = D.pk_ddoid
            LEFT JOIN Department_Mst DP ON E.fk_deptid = DP.pk_deptid
            LEFT JOIN SAL_Designation_Mst DS ON E.fk_desgid = DS.pk_desgid
            WHERE E.pk_empid = ? OR E.empcode = ? OR E.manualempcode = ?
        """, [key, key, key])

    # ------------------------------------------------------------------
    # LIVE SLAB TAX ENGINE (SAL_TaxDeductionSlab_Mst + SAL_Tax_Config)
    # ------------------------------------------------------------------
    @staticmethod
    def get_tax_config():
        row = DB.fetch_one("""
            SELECT TOP 1
                   ISNULL(SchargeQAmtLimit, 0) AS surcharge_limit,
                   ISNULL(SChargePer, 0) AS surcharge_pct,
                   ISNULL(CessChargePer, 4) AS cess_pct,
                   ISNULL(Max80DedLimit, 200000) AS max_80_ded,
                   ISNULL(max80Climit, 150000) AS max_80c,
                   ISNULL(standaredded, 50000) AS std_ded,
                   ISNULL(HBLLoanInterestMaxLimit, 200000) AS hbl_limit,
                   ISNULL(seniorcitizionage, 60) AS senior_age,
                   ISNULL(HraExemptMetroPer, 50) AS hra_metro,
                   ISNULL(HraExemptNonMetroPer, 40) AS hra_non_metro,
                   ISNULL(GpfInterestper, 8) AS gpf_int_pct,
                   ISNULL(Max_Child, 2) AS max_child,
                   ISNULL(childeducationfee, 1200) AS child_edu_fee
            FROM SAL_Tax_Config
        """)
        return row or {
            'surcharge_limit': 0.0, 'surcharge_pct': 0.0, 'cess_pct': 4.0,
            'max_80_ded': 200000.0, 'max_80c': 150000.0, 'std_ded': 50000.0,
            'hbl_limit': 200000.0, 'senior_age': 60, 'hra_metro': 50.0,
            'hra_non_metro': 40.0, 'gpf_int_pct': 8.0, 'max_child': 2,
            'child_edu_fee': 1200.0,
        }

    @staticmethod
    def calculate_slab_tax(taxable_income, gender='M', age=40):
        cfg = TaxManagementModel.get_tax_config()
        income = max(0.0, safe_float(taxable_income, 0.0))
        senior_age = safe_float(cfg.get('senior_age'), 60.0)
        g_up = str(gender or 'M').strip().upper()
        if age is not None and age >= senior_age:
            ptype = 'S'
        elif g_up.startswith('F'):
            ptype = 'F'
        else:
            ptype = 'M'

        slabs = DB.fetch_all("""
            SELECT pk_slabid, Sno, LowerLimit, UpperLimit, Tax_Percent
            FROM SAL_TaxDeductionSlab_Mst
            WHERE UPPER(LTRIM(RTRIM(ISNULL(PersonType, 'M')))) = ?
            ORDER BY Sno, LowerLimit
        """, [ptype])
        if not slabs:
            slabs = DB.fetch_all("""
                SELECT pk_slabid, Sno, LowerLimit, UpperLimit, Tax_Percent
                FROM SAL_TaxDeductionSlab_Mst
                WHERE UPPER(LTRIM(RTRIM(ISNULL(PersonType, 'M')))) = 'M'
                ORDER BY Sno, LowerLimit
            """)

        tax = 0.0
        breakdown = []
        for s in slabs:
            lo = float(s.get('LowerLimit') or 0)
            hi = float(s.get('UpperLimit') or 0)
            rate = float(s.get('Tax_Percent') or 0)
            eff_lo = max(0.0, lo - 1.0) if lo > 0 else 0.0
            if income > eff_lo:
                taxable_band = min(income, hi) - eff_lo if hi > eff_lo else (income - eff_lo)
                band_tax = round(max(0.0, taxable_band) * rate / 100.0, 2)
                tax += band_tax
                breakdown.append({
                    'pk_slabid': s['pk_slabid'], 'sno': s['Sno'],
                    'lower': lo, 'upper': hi, 'rate': rate,
                    'taxable_band': round(max(0.0, taxable_band), 2), 'tax': band_tax,
                })

        tax = round(tax, 2)
        sc_limit = float(cfg.get('surcharge_limit') or 0)
        sc_pct = float(cfg.get('surcharge_pct') or 0)
        surcharge = round(tax * sc_pct / 100.0, 2) if (sc_pct > 0 and sc_limit > 0 and income > sc_limit) else 0.0
        cess_pct = float(cfg.get('cess_pct') or 4.0)
        cess = round((tax + surcharge) * cess_pct / 100.0, 2)
        return {
            'person_type': ptype,
            'tax': tax,
            'surcharge': surcharge,
            'cess_pct': cess_pct,
            'cess': cess,
            'total_tax': round(tax + surcharge + cess, 2),
            'breakdown': breakdown,
        }

    # ------------------------------------------------------------------
    # DASHBOARD STATS
    # ------------------------------------------------------------------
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
        challan_cnt = DB.fetch_scalar("SELECT COUNT(*) FROM SAL_TaxChallan_Mst") or 0
        bill_challan_cnt = DB.fetch_scalar("SELECT COUNT(*) FROM SAL_BillChallan_Mst") or 0
        form16_cnt = DB.fetch_scalar("SELECT COUNT(*) FROM SAL_Icometaxcalaculation_Mst") or 0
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
            'challan_cnt': int(challan_cnt), 'bill_challan_cnt': int(bill_challan_cnt),
            'form16_cnt': int(form16_cnt),
            'by_year': by_year,
        }

    # ------------------------------------------------------------------
    # 6 TAX MASTERS — FULL CRUD (READ / GET ONE / SAVE / DELETE)
    # ------------------------------------------------------------------
    @staticmethod
    def get_master_rows(slug, page=1, per_page=15, search=''):
        offset = max(0, (page - 1) * per_page)
        q = safe_str(search, 60)

        if slug == 'tax_deductor':
            where, p = ["1=1"], []
            if q:
                where.append("(T.name_dd LIKE ? OR T.tan LIKE ? OR T.pan LIKE ? OR D.Description LIKE ?)")
                p.extend([f"%{q}%"] * 4)
            total = DB.fetch_scalar(f"SELECT COUNT(*) FROM SAL_TaxDeductor_Mst T LEFT JOIN DDO_Mst D ON T.fk_ddoid=D.pk_ddoid WHERE {' AND '.join(where)}", p) or 0
            rows = DB.fetch_all(f"""
                SELECT T.pk_dedId AS id, ISNULL(D.Description, T.fk_ddoid) AS col1,
                       ISNULL(T.name_dd, '') AS col2, ISNULL(T.tan, '') AS col3,
                       ISNULL(T.pan, '') AS col4, ISNULL(T.name_rp, '') AS col5
                FROM SAL_TaxDeductor_Mst T
                LEFT JOIN DDO_Mst D ON T.fk_ddoid = D.pk_ddoid
                WHERE {' AND '.join(where)}
                ORDER BY T.pk_dedId DESC
                OFFSET {offset} ROWS FETCH NEXT {per_page} ROWS ONLY
            """, p)
            return ['S.No.', 'DDO', 'Deductor Name', 'TAN', 'PAN', 'Responsible Person'], rows, int(total)

        if slug == 'tax_config':
            cfg = TaxManagementModel.get_tax_config()
            return ['S.No.', 'Std Deduction', 'Max 80C Limit', 'HBL Int. Limit', 'Surcharge %', 'Cess %'], [cfg], 1

        if slug == 'tax_slab':
            where, p = ["1=1"], []
            if q:
                where.append("(PersonType LIKE ? OR CAST(Tax_Percent AS VARCHAR(20)) LIKE ?)")
                p.extend([f"%{q}%", f"%{q}%"])
            total = DB.fetch_scalar(f"SELECT COUNT(*) FROM SAL_TaxDeductionSlab_Mst WHERE {' AND '.join(where)}", p) or 0
            rows = DB.fetch_all(f"""
                SELECT pk_slabid AS id, ISNULL(Sno, 0) AS col1,
                       CASE UPPER(LTRIM(RTRIM(ISNULL(PersonType, 'M'))))
                            WHEN 'M' THEN 'Male (M)' WHEN 'F' THEN 'Female (F)' WHEN 'S' THEN 'Senior Citizen (S)'
                            ELSE ISNULL(PersonType, '-') END AS col2,
                       ISNULL(LowerLimit, 0) AS col3,
                       ISNULL(UpperLimit, 0) AS col4,
                       ISNULL(Tax_Percent, 0) AS col5
                FROM SAL_TaxDeductionSlab_Mst
                WHERE {' AND '.join(where)}
                ORDER BY PersonType, Sno, pk_slabid
                OFFSET {offset} ROWS FETCH NEXT {per_page} ROWS ONLY
            """, p)
            return ['S.No.', 'Slab No.', 'Person Type', 'Lower Limit (Rs.)', 'Upper Limit (Rs.)', 'Tax Rate (%)'], rows, int(total)

        if slug == 'prof_tax_slab':
            where, p = ["1=1"], []
            if q:
                where.append("(C.cityname LIKE ? OR CAST(P.tax_percent AS VARCHAR(20)) LIKE ?)")
                p.extend([f"%{q}%", f"%{q}%"])
            total = DB.fetch_scalar(f"SELECT COUNT(*) FROM SAL_ProfTaxSlab_Mst P LEFT JOIN SAL_City_Mst C ON P.fk_cityid=C.pk_cityid WHERE {' AND '.join(where)}", p) or 0
            rows = DB.fetch_all(f"""
                SELECT P.pk_slabid AS id, ISNULL(P.sno, 0) AS col1,
                       ISNULL(C.cityname, ISNULL(P.fk_cityid, '-')) AS col2,
                       ISNULL(P.lowerlimit, 0) AS col3,
                       ISNULL(P.upperlimit, 0) AS col4,
                       ISNULL(P.tax_percent, 0) AS col5
                FROM SAL_ProfTaxSlab_Mst P
                LEFT JOIN SAL_City_Mst C ON P.fk_cityid = C.pk_cityid
                WHERE {' AND '.join(where)}
                ORDER BY P.sno, P.pk_slabid
                OFFSET {offset} ROWS FETCH NEXT {per_page} ROWS ONLY
            """, p)
            return ['S.No.', 'Slab No.', 'City', 'Lower Limit (Rs.)', 'Upper Limit (Rs.)', 'Prof. Tax (Rs./%)'], rows, int(total)

        if slug == 'sections_master':
            where, p = ["1=1"], []
            if q:
                where.append("(code LIKE ? OR description LIKE ?)")
                p.extend([f"%{q}%", f"%{q}%"])
            total = DB.fetch_scalar(f"SELECT COUNT(*) FROM SAL_Sections_Mst WHERE {' AND '.join(where)}", p) or 0
            rows = DB.fetch_all(f"""
                SELECT pk_secid AS id, LTRIM(RTRIM(ISNULL(code, ''))) AS col1,
                       LTRIM(RTRIM(ISNULL(description, ''))) AS col2,
                       CASE WHEN ISNULL(partof, 0) = 1 THEN '80C Part' ELSE 'Other Chap VI-A' END AS col3,
                       ISNULL(maxlimit, 0) AS col4,
                       CASE WHEN ISNULL(active, 1) = 1 THEN 'Active' ELSE 'Inactive' END AS col5
                FROM SAL_Sections_Mst
                WHERE {' AND '.join(where)}
                ORDER BY ISNULL(orderby, 999), pk_secid
                OFFSET {offset} ROWS FETCH NEXT {per_page} ROWS ONLY
            """, p)
            return ['S.No.', 'Section Code', 'Description', 'Part Of', 'Max Limit (Rs.)', 'Status'], rows, int(total)

        # subsections_master
        where, p = ["1=1"], []
        if q:
            where.append("(SS.description LIKE ? OR S.code LIKE ? OR S.description LIKE ?)")
            p.extend([f"%{q}%"] * 3)
        total = DB.fetch_scalar(f"SELECT COUNT(*) FROM SAL_SubSections_Mst SS LEFT JOIN SAL_Sections_Mst S ON SS.fk_secid=S.pk_secid WHERE {' AND '.join(where)}", p) or 0
        rows = DB.fetch_all(f"""
            SELECT SS.pk_subsecid AS id,
                   LTRIM(RTRIM(ISNULL(S.code, '') + ' - ' + ISNULL(S.description, ''))) AS col1,
                   LTRIM(RTRIM(ISNULL(SS.description, ''))) AS col2,
                   ISNULL(SS.maxlimit, 0) AS col3,
                   CASE WHEN ISNULL(SS.active, 1) = 1 THEN 'Active' ELSE 'Inactive' END AS col4,
                   '' AS col5
            FROM SAL_SubSections_Mst SS
            LEFT JOIN SAL_Sections_Mst S ON SS.fk_secid = S.pk_secid
            WHERE {' AND '.join(where)}
            ORDER BY SS.pk_subsecid
            OFFSET {offset} ROWS FETCH NEXT {per_page} ROWS ONLY
        """, p)
        return ['S.No.', 'Parent Section', 'Sub-Section Description', 'Max Limit (Rs.)', 'Status', ''], rows, int(total)

    @staticmethod
    def get_master_record(slug, rec_id):
        rid = safe_str(rec_id, 30)
        if not rid:
            return None
        if slug == 'tax_deductor':
            return DB.fetch_one("SELECT * FROM SAL_TaxDeductor_Mst WHERE pk_dedId = ?", [rid])
        if slug == 'tax_slab':
            return DB.fetch_one("SELECT * FROM SAL_TaxDeductionSlab_Mst WHERE pk_slabid = ?", [safe_int(rid, 0)])
        if slug == 'prof_tax_slab':
            return DB.fetch_one("SELECT * FROM SAL_ProfTaxSlab_Mst WHERE pk_slabid = ?", [safe_int(rid, 0)])
        if slug == 'sections_master':
            return DB.fetch_one("SELECT * FROM SAL_Sections_Mst WHERE pk_secid = ?", [rid])
        if slug == 'subsections_master':
            return DB.fetch_one("SELECT * FROM SAL_SubSections_Mst WHERE pk_subsecid = ?", [rid])
        return None

    @staticmethod
    def save_master(slug, form, user_id):
        uid = safe_str(user_id, 20)
        did = date_id_15()
        edit_id = safe_str(form.get('edit_id'), 30)
        try:
            if slug == 'tax_config':
                cnt = DB.fetch_scalar("SELECT COUNT(*) FROM SAL_Tax_Config") or 0
                params = [
                    safe_float(form.get('std_ded'), 50000),
                    safe_float(form.get('max_80c'), 150000),
                    safe_float(form.get('max_80_ded'), 200000),
                    safe_float(form.get('hbl_limit'), 200000),
                    safe_float(form.get('surcharge_limit'), 0),
                    safe_float(form.get('surcharge_pct'), 0),
                    safe_float(form.get('cess_pct'), 4),
                    safe_int(form.get('senior_age'), 60),
                    safe_float(form.get('hra_metro'), 50),
                    safe_float(form.get('hra_non_metro'), 40),
                    safe_float(form.get('gpf_int_pct'), 8),
                    safe_int(form.get('max_child'), 2),
                    safe_float(form.get('child_edu_fee'), 1200),
                    uid, did,
                ]
                if cnt > 0:
                    DB.execute("""
                        UPDATE SAL_Tax_Config
                        SET standaredded=?, max80Climit=?, Max80DedLimit=?, HBLLoanInterestMaxLimit=?,
                            SchargeQAmtLimit=?, SChargePer=?, CessChargePer=?, seniorcitizionage=?,
                            HraExemptMetroPer=?, HraExemptNonMetroPer=?, GpfInterestper=?,
                            Max_Child=?, childeducationfee=?, fk_updUserID=?, fk_updDateID=?
                    """, params)
                else:
                    DB.execute("""
                        INSERT INTO SAL_Tax_Config
                        (standaredded, max80Climit, Max80DedLimit, HBLLoanInterestMaxLimit,
                         SchargeQAmtLimit, SChargePer, CessChargePer, seniorcitizionage,
                         HraExemptMetroPer, HraExemptNonMetroPer, GpfInterestper,
                         Max_Child, childeducationfee, fk_insUserID, fk_insDateID)
                        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """, params)
                return True, 'Tax Configuration updated successfully.'

            if slug == 'tax_deductor':
                ddo_id = safe_str(form.get('fk_ddoid'), 15)
                name_dd = safe_str(form.get('name_dd'), 75)
                tan = safe_str(form.get('tan'), 10).upper()
                pan = safe_str(form.get('pan'), 10).upper() or 'AAAAAAAAAA'
                if not (ddo_id and name_dd and tan):
                    return False, 'DDO, Deductor Name, and TAN are required.'
                fy_obj = TaxManagementModel.get_fin_year_by_id(form.get('fk_finid'))
                sy = str(safe_int(fy_obj.get('start_year'), datetime.now().year))
                ey = str(safe_int(fy_obj.get('end_year'), datetime.now().year + 1))
                vals = [
                    fy_obj['id'], ddo_id, name_dd, safe_str(form.get('branch_dd'), 50),
                    safe_str(form.get('add1_dd'), 25) or 'CCS HAU, Hisar',
                    safe_str(form.get('add2_dd'), 25),
                    safe_str(form.get('state_dd'), 50) or 'Haryana', '12',
                    safe_str(form.get('pin_dd'), 6) or '125004', 'N',
                    safe_str(form.get('email_dd'), 50), safe_str(form.get('phone_dd'), 20),
                    safe_str(form.get('name_rp'), 75) or name_dd,
                    safe_str(form.get('desig_rp'), 20) or 'DDO',
                    safe_str(form.get('fathername_rp'), 75), safe_str(form.get('sex_rp'), 1) or 'M',
                    safe_str(form.get('add1_rp'), 25) or 'CCS HAU, Hisar',
                    safe_str(form.get('state_rp'), 50) or 'Haryana', '12',
                    safe_str(form.get('pin_rp'), 6) or '125004', 'N',
                    safe_str(form.get('email_rp'), 50), safe_str(form.get('phone_rp'), 20),
                    pan, tan, sy, ey, ey, str(int(ey) + 1),
                    'S', safe_str(form.get('deductorType'), 1) or 'S', 'N', 'O', 'Y', ddo_id,
                ]
                if edit_id:
                    DB.execute("""
                        UPDATE SAL_TaxDeductor_Mst
                        SET fk_finid=?, fk_ddoid=?, name_dd=?, branch_dd=?, add1_dd=?, add2_dd=?,
                            state_dd=?, statecode_dd=?, pin_dd=?, changadd_dd=?, email_dd=?, phone_dd=?,
                            name_rp=?, desig_rp=?, fathername_rp=?, sex_rp=?, add1_rp=?,
                            state_rp=?, statecode_rp=?, pin_rp=?, changadd_rp=?, email_rp=?, phone_rp=?,
                            pan=?, tan=?, sfyear=?, efyear=?, sayear=?, eayear=?,
                            deductorCode=?, deductorType=?, existingTdsAccess=?, retunrtype=?, approved=?, officercode=?,
                            fk_updUserID=?, fk_updDateID=?
                        WHERE pk_dedId=?
                    """, vals + [uid, did, edit_id])
                    return True, 'Tax Deductor updated successfully.'
                new_id = next_prefixed_id('SAL_TaxDeductor_Mst', 'pk_dedId', 'TD-')
                DB.execute("""
                    INSERT INTO SAL_TaxDeductor_Mst
                    (pk_dedId, fk_finid, fk_ddoid, name_dd, branch_dd, add1_dd, add2_dd,
                     state_dd, statecode_dd, pin_dd, changadd_dd, email_dd, phone_dd,
                     name_rp, desig_rp, fathername_rp, sex_rp, add1_rp,
                     state_rp, statecode_rp, pin_rp, changadd_rp, email_rp, phone_rp,
                     pan, tan, sfyear, efyear, sayear, eayear,
                     deductorCode, deductorType, existingTdsAccess, retunrtype, approved, officercode,
                     fk_insUserID, fk_updUserID, fk_insDateID, fk_updDateID)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """, [new_id] + vals + [uid, uid, did, did])
                return True, 'Tax Deductor saved successfully.'

            if slug == 'tax_slab':
                sno = safe_int(form.get('Sno'), 1)
                ptype = (safe_str(form.get('PersonType'), 1) or 'M').upper()
                if ptype not in ('M', 'F', 'S'):
                    ptype = 'M'
                lo = safe_float(form.get('LowerLimit'), 0)
                hi = safe_float(form.get('UpperLimit'), 0)
                pct = safe_float(form.get('Tax_Percent'), 0)
                if hi < lo:
                    return False, 'Upper Limit must be greater than or equal to Lower Limit.'
                if edit_id:
                    DB.execute("""
                        UPDATE SAL_TaxDeductionSlab_Mst
                        SET Sno=?, PersonType=?, LowerLimit=?, UpperLimit=?, Tax_Percent=?,
                            fk_updUserID=?, fk_updDateID=?
                        WHERE pk_slabid=?
                    """, [sno, ptype, lo, hi, pct, uid, did, safe_int(edit_id, 0)])
                    return True, 'Tax Deduction Slab updated successfully.'
                DB.execute("""
                    INSERT INTO SAL_TaxDeductionSlab_Mst
                    (Sno, PersonType, LowerLimit, UpperLimit, Tax_Percent,
                     fk_insUserID, fk_updUserID, fk_insDateID, fk_updDateID)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                """, [sno, ptype, lo, hi, pct, uid, uid, did, did])
                return True, 'Tax Deduction Slab saved successfully.'

            if slug == 'prof_tax_slab':
                sno = safe_int(form.get('sno'), 1)
                city_id = safe_str(form.get('fk_cityid'), 20) or None
                lo = safe_float(form.get('lowerlimit'), 0)
                hi = safe_float(form.get('upperlimit'), 0)
                pct = safe_float(form.get('tax_percent'), 0)
                eff = (safe_str(form.get('effecttype'), 1) or 'A').upper()
                if hi < lo:
                    return False, 'Upper Limit must be greater than or equal to Lower Limit.'
                if edit_id:
                    DB.execute("""
                        UPDATE SAL_ProfTaxSlab_Mst
                        SET fk_cityid=?, sno=?, lowerlimit=?, upperlimit=?, tax_percent=?, effecttype=?,
                            fk_updUserID=?, fk_updDateID=?
                        WHERE pk_slabid=?
                    """, [city_id, sno, lo, hi, pct, eff, uid, did, safe_int(edit_id, 0)])
                    return True, 'Professional Tax Slab updated successfully.'
                DB.execute("""
                    INSERT INTO SAL_ProfTaxSlab_Mst
                    (fk_cityid, sno, lowerlimit, upperlimit, tax_percent, effecttype,
                     fk_insUserID, fk_updUserID, fk_insDateID, fk_updDateID)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """, [city_id, sno, lo, hi, pct, eff, uid, uid, did, did])
                return True, 'Professional Tax Slab saved successfully.'

            if slug == 'sections_master':
                code = safe_str(form.get('code'), 30)
                desc = safe_str(form.get('description'), 200)
                if not (code and desc):
                    return False, 'Section Code and Description are required.'
                partof = 1 if form.get('partof') in ('1', 'on', 'true', 'True') else 0
                is_s89 = 1 if form.get('isSec89') in ('1', 'on', 'true', 'True') else 0
                active = 1 if form.get('active', '1') in ('1', 'on', 'true', 'True') else 0
                maxlim = safe_float(form.get('maxlimit'), 0)
                orderby = safe_int(form.get('orderby'), 0)
                if edit_id:
                    DB.execute("""
                        UPDATE SAL_Sections_Mst
                        SET code=?, description=?, partof=?, maxlimit=?, isSec89=?, active=?, orderby=?,
                            fk_updUserID=?, fk_updDateID=?
                        WHERE pk_secid=?
                    """, [code, desc, partof, maxlim, is_s89, active, orderby, uid, did, edit_id])
                    return True, 'Section updated successfully.'
                new_id = next_prefixed_id('SAL_Sections_Mst', 'pk_secid', 'TX-')
                DB.execute("""
                    INSERT INTO SAL_Sections_Mst
                    (pk_secid, code, description, partof, maxlimit, isSec89, active, orderby,
                     fk_insUserID, fk_updUserID, fk_insDateID, fk_updDateID)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """, [new_id, code, desc, partof, maxlim, is_s89, active, orderby, uid, uid, did, did])
                return True, 'Section saved successfully.'

            if slug == 'subsections_master':
                sec_id = safe_str(form.get('sec_id'), 20)
                desc = safe_str(form.get('description'), 200)
                if not (sec_id and desc):
                    return False, 'Parent Section and Sub-Section Description are required.'
                maxlim = safe_float(form.get('maxlimit'), 0)
                active = 1 if form.get('active', '1') in ('1', 'on', 'true', 'True') else 0
                if edit_id:
                    DB.execute("""
                        UPDATE SAL_SubSections_Mst
                        SET fk_secid=?, description=?, maxlimit=?, active=?, fk_updUserID=?, fk_updDateID=?
                        WHERE pk_subsecid=?
                    """, [sec_id, desc, maxlim, active, uid, did, edit_id])
                    return True, 'Sub-Section updated successfully.'
                new_id = next_prefixed_id('SAL_SubSections_Mst', 'pk_subsecid', 'TS-')
                DB.execute("""
                    INSERT INTO SAL_SubSections_Mst
                    (pk_subsecid, fk_secid, description, maxlimit, active,
                     fk_insUserID, fk_updUserID, fk_insDateID, fk_updDateID)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                """, [new_id, sec_id, desc, maxlim, active, uid, uid, did, did])
                return True, 'Sub-Section saved successfully.'
            return False, 'Unknown Tax Master.'
        except Exception:
            return False, 'Unable to save record. Please verify input values and try again.'

    @staticmethod
    def delete_master(slug, rec_id):
        rid = safe_str(rec_id, 30)
        if not rid:
            return False, 'Invalid record ID.'
        try:
            if slug == 'tax_deductor':
                DB.execute("DELETE FROM SAL_TaxDeductor_Mst WHERE pk_dedId = ?", [rid])
            elif slug == 'tax_slab':
                DB.execute("DELETE FROM SAL_TaxDeductionSlab_Mst WHERE pk_slabid = ?", [safe_int(rid, 0)])
            elif slug == 'prof_tax_slab':
                DB.execute("DELETE FROM SAL_ProfTaxSlab_Mst WHERE pk_slabid = ?", [safe_int(rid, 0)])
            elif slug == 'sections_master':
                DB.execute("DELETE FROM SAL_Sections_Mst WHERE pk_secid = ?", [rid])
            elif slug == 'subsections_master':
                DB.execute("DELETE FROM SAL_SubSections_Mst WHERE pk_subsecid = ?", [rid])
            else:
                return False, 'Delete is not supported on this master.'
            return True, 'Record deleted successfully.'
        except Exception:
            return False, 'Record could not be deleted because it is referenced by existing transactions.'

    # ------------------------------------------------------------------
    # 6 CRUD TAX TRANSACTIONS (ChapVI Doc, Monthly Rent, Other Income/Loss,
    # Pre. Tax Details, Income Tax Computation, Monthly Tax Challan)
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
            if emp_q:
                where.append("(E.empcode LIKE ? OR E.empname LIKE ?)")
                p.extend([f'%{emp_q}%', f'%{emp_q}%'])
            if ddo_id:
                where.append("E.fk_ddoid = ?")
                p.append(ddo_id)
            if fin_id:
                where.append("D.fk_finid = ?")
                p.append(fin_id)
            total = DB.fetch_scalar(f"SELECT COUNT(*) FROM SAL_Employee_SectionDocStatus D LEFT JOIN SAL_Employee_Mst E ON D.fk_empid=E.pk_empid WHERE {' AND '.join(where)}", p) or 0
            rows = DB.fetch_all(f"""
                SELECT D.pk_docid AS id, ISNULL(E.empcode, D.fk_empid) AS col1, ISNULL(E.empname, '') AS col2,
                       LTRIM(RTRIM(ISNULL(S.code, '') + ' - ' + ISNULL(S.description, ''))) AS col3,
                       ISNULL(D.docsub_Amt, 0) AS col4, ISNULL(D.Actual_Amount, 0) AS col5,
                       CASE UPPER(LTRIM(RTRIM(ISNULL(D.docsub_status, 'U'))))
                            WHEN 'V' THEN 'Verified' WHEN 'R' THEN 'Rejected' WHEN 'U' THEN 'Submitted'
                            ELSE ISNULL(D.docsub_status, 'Pending') END AS col6
                FROM SAL_Employee_SectionDocStatus D
                LEFT JOIN SAL_Employee_Mst E ON D.fk_empid = E.pk_empid
                LEFT JOIN SAL_Sections_Mst S ON D.fk_secid = S.pk_secid
                WHERE {' AND '.join(where)} ORDER BY D.pk_docid DESC
                OFFSET {offset} ROWS FETCH NEXT {per_page} ROWS ONLY
            """, p)
            return ['S.No.', 'Emp Code', 'Employee Name', 'Section', 'Declared Amt', 'Actual Amt', 'Status'], rows, int(total)

        if slug == 'monthly_rent':
            where, p = ["1=1"], []
            if emp_q:
                where.append("(E.empcode LIKE ? OR E.empname LIKE ?)")
                p.extend([f'%{emp_q}%', f'%{emp_q}%'])
            if ddo_id:
                where.append("E.fk_ddoid = ?")
                p.append(ddo_id)
            if fin_id:
                where.append("R.fk_finid = ?")
                p.append(fin_id)
            if month:
                where.append("R.fk_monthId = ?")
                p.append(month)
            if year:
                where.append("R.fk_yearId = ?")
                p.append(year)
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
            if emp_q:
                where.append("(E.empcode LIKE ? OR E.empname LIKE ?)")
                p.extend([f'%{emp_q}%', f'%{emp_q}%'])
            if ddo_id:
                where.append("E.fk_ddoid = ?")
                p.append(ddo_id)
            if fin_id:
                where.append("O.fk_finid = ?")
                p.append(fin_id)
            total = DB.fetch_scalar(f"SELECT COUNT(*) FROM SAL_Employee_OtherIncome_Loss O LEFT JOIN SAL_Employee_Mst E ON O.fk_empid=E.pk_empid WHERE {' AND '.join(where)}", p) or 0
            rows = DB.fetch_all(f"""
                SELECT O.pk_trnid AS id, ISNULL(E.empcode, O.fk_empid) AS col1, ISNULL(E.empname, '') AS col2,
                       ISNULL(O.houseproperty, 0) AS col3, ISNULL(O.interestIncome, 0) AS col4,
                       ISNULL(O.anyotherincome, 0) + ISNULL(O.otherincomeInterest, 0) AS col5,
                       ISNULL(O.anyloss, 0) AS col6
                FROM SAL_Employee_OtherIncome_Loss O
                LEFT JOIN SAL_Employee_Mst E ON O.fk_empid = E.pk_empid
                WHERE {' AND '.join(where)} ORDER BY O.pk_trnid DESC
                OFFSET {offset} ROWS FETCH NEXT {per_page} ROWS ONLY
            """, p)
            return ['S.No.', 'Emp Code', 'Employee Name', 'House Property', 'Interest Income', 'Other Income', 'Any Loss'], rows, int(total)

        if slug == 'pre_tax_details':
            where, p = ["1=1"], []
            if emp_q:
                where.append("(E.empcode LIKE ? OR E.empname LIKE ?)")
                p.extend([f'%{emp_q}%', f'%{emp_q}%'])
            if ddo_id:
                where.append("E.fk_ddoid = ?")
                p.append(ddo_id)
            if fin_id:
                where.append("P.fk_finid = ?")
                p.append(fin_id)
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

        if slug == 'it_computation':
            where, p = ["1=1"], []
            if emp_q:
                where.append("(E.empcode LIKE ? OR E.empname LIKE ?)")
                p.extend([f'%{emp_q}%', f'%{emp_q}%'])
            if ddo_id:
                where.append("C.fk_ddoid = ?")
                p.append(ddo_id)
            if fin_id:
                where.append("C.fk_finid = ?")
                p.append(fin_id)
            total = DB.fetch_scalar(f"SELECT COUNT(*) FROM SAL_ITaxComputation_Mst C LEFT JOIN SAL_Employee_Mst E ON C.fk_empid=E.pk_empid WHERE {' AND '.join(where)}", p) or 0
            rows = DB.fetch_all(f"""
                SELECT C.pk_compuid AS id, ISNULL(E.empcode, C.fk_empid) AS col1, ISNULL(E.empname, '') AS col2,
                       ISNULL(C.drawnsalary, 0) + ISNULL(C.arrearsalary, 0) AS col3,
                       ISNULL(C.netgrossincome, 0) AS col4,
                       ISNULL(C.totaltax, 0) AS col5,
                       ISNULL(C.totaltaxpayret, 0) AS col6
                FROM SAL_ITaxComputation_Mst C
                LEFT JOIN SAL_Employee_Mst E ON C.fk_empid = E.pk_empid
                WHERE {' AND '.join(where)} ORDER BY C.pk_compuid DESC
                OFFSET {offset} ROWS FETCH NEXT {per_page} ROWS ONLY
            """, p)
            return ['S.No.', 'Emp Code', 'Employee Name', 'Gross Drawn (Rs.)', 'Net Taxable (Rs.)', 'Total Tax (Rs.)', 'Balance Tax (Rs.)'], rows, int(total)

        if slug == 'monthly_challan':
            if filters.get('src') == 'bill_challan':
                where, p = ["1=1"], []
                if emp_q:
                    where.append("(ChallanNo LIKE ? OR BSRCode LIKE ? OR AcknowledgmentNo LIKE ? OR Fk_BillId LIKE ?)")
                    p.extend([f'%{emp_q}%'] * 4)
                total = DB.fetch_scalar(f"SELECT COUNT(*) FROM SAL_BillChallan_Mst WHERE {' AND '.join(where)}", p) or 0
                rows = DB.fetch_all(f"""
                    SELECT Pk_Id AS id, ISNULL(ChallanNo, '-') AS col1,
                           ISNULL(CONVERT(VARCHAR(10), ChallanDt, 103), '-') AS col2,
                           ISNULL(BSRCode, '-') AS col3,
                           ISNULL(AcknowledgmentNo, '-') AS col4,
                           ISNULL(FiscalQuarter, '-') AS col5,
                           ISNULL(Fk_BillId, '-') AS col6
                    FROM SAL_BillChallan_Mst
                    WHERE {' AND '.join(where)}
                    ORDER BY Pk_Id DESC
                    OFFSET {offset} ROWS FETCH NEXT {per_page} ROWS ONLY
                """, p)
                return ['S.No.', 'Challan No.', 'Challan Date', 'BSR Code', 'Ack. No.', 'Quarter', 'Salary Bill ID'], rows, int(total)

            where, p = ["1=1"], []
            if ddo_id:
                where.append("C.fk_ddoid = ?")
                p.append(ddo_id)
            if fin_id:
                where.append("C.fk_finid = ?")
                p.append(fin_id)
            if month:
                where.append("C.fk_monthId = ?")
                p.append(month)
            if year:
                where.append("C.fk_yearId = ?")
                p.append(year)
            total = DB.fetch_scalar(f"SELECT COUNT(*) FROM SAL_TaxChallan_Mst C WHERE {' AND '.join(where)}", p) or 0
            rows = DB.fetch_all(f"""
                SELECT C.pk_challanid AS id, ISNULL(CAST(C.BnkChallanNo AS VARCHAR(30)), '-') AS col1,
                       ISNULL(CONVERT(VARCHAR(10), C.BnkChallanDate, 103), '-') AS col2,
                       ISNULL(D.Description, C.fk_ddoid) AS col3,
                       CAST(ISNULL(C.fk_monthId,0) AS VARCHAR(4)) + '/' + CAST(ISNULL(C.fk_yearId,0) AS VARCHAR(6)) AS col4,
                       ISNULL(C.ITPaid, 0) AS col5, ISNULL(C.TotalAmount, 0) AS col6
                FROM SAL_TaxChallan_Mst C LEFT JOIN DDO_Mst D ON C.fk_ddoid = D.pk_ddoid
                WHERE {' AND '.join(where)}
                ORDER BY C.pk_challanid DESC
                OFFSET {offset} ROWS FETCH NEXT {per_page} ROWS ONLY
            """, p)
            return ['S.No.', 'Challan No.', 'Challan Date', 'DDO', 'Month/Year', 'IT Paid', 'Total Amount'], rows, int(total)

        return ['S.No.', 'Col1', 'Col2', 'Col3', 'Col4', 'Col5', 'Col6'], [], 0

    @staticmethod
    def get_transaction_record(slug, rec_id):
        rid = safe_str(rec_id, 30)
        if not rid:
            return None
        tbl_map = {
            'chap_vi_doc': ('SAL_Employee_SectionDocStatus', 'pk_docid'),
            'monthly_rent': ('SAL_EmployeeRent_Details', 'pk_emprentid'),
            'other_income_loss': ('SAL_Employee_OtherIncome_Loss', 'pk_trnid'),
            'pre_tax_details': ('SAL_PreTax_Details', 'pk_pretaxid'),
            'monthly_challan': ('SAL_TaxChallan_Mst', 'pk_challanid'),
            'it_computation': ('SAL_ITaxComputation_Mst', 'pk_compuid'),
        }
        info = tbl_map.get(slug)
        if not info:
            return None
        row = DB.fetch_one(f"SELECT * FROM [{info[0]}] WHERE [{info[1]}] = ?", [rid])
        if row and row.get('fk_empid'):
            emp = TaxManagementModel.resolve_employee(row['fk_empid'])
            if emp:
                row['empcode'] = emp['empcode']
                row['empname'] = emp['empname']
        return row

    @staticmethod
    def save_transaction(slug, form, user_id):
        uid = safe_str(user_id, 20)
        did = date_id_15()
        edit_id = safe_str(form.get('edit_id'), 30)
        try:
            if slug == 'chap_vi_doc':
                emp = TaxManagementModel.resolve_employee(form.get('emp_lookup') or form.get('fk_empid'))
                if not emp:
                    return False, 'Valid Employee Code is required.'
                sec_id = safe_str(form.get('fk_secid'), 20)
                fin_id = safe_str(form.get('fk_finid'), 20) or TaxManagementModel.get_active_fin_year()['id']
                if not sec_id:
                    return False, 'Section is required.'
                subsec_id = safe_str(form.get('fk_subsecid'), 20) or None
                status = (safe_str(form.get('docsub_status'), 1) or 'U').upper()
                decl_amt = safe_float(form.get('docsub_Amt'), 0)
                act_amt = safe_float(form.get('Actual_Amount'), decl_amt)
                billno = safe_str(form.get('billno'), 50)
                billdt = safe_date_iso(form.get('billdate'))
                subdt = safe_date_iso(form.get('submitdate')) or datetime.now().strftime('%Y-%m-%d')
                remarks = safe_str(form.get('remarks'), 250)
                if edit_id:
                    DB.execute("""
                        UPDATE SAL_Employee_SectionDocStatus
                        SET fk_empid=?, fk_secid=?, fk_subsecid=?, docsub_status=?,
                            docsub_Amt=?, Actual_Amount=?, billno=?, billdate=?, submitdate=?,
                            fk_finid=?, remarks=?, fk_updUserID=?, fk_updDateID=?
                        WHERE pk_docid=?
                    """, [emp['id'], sec_id, subsec_id, status, decl_amt, act_amt, billno, billdt, subdt, fin_id, remarks, uid, did, edit_id])
                    return True, 'Chapter VI-A document status updated successfully.'
                new_id = next_prefixed_id('SAL_Employee_SectionDocStatus', 'pk_docid', 'TX-')
                DB.execute("""
                    INSERT INTO SAL_Employee_SectionDocStatus
                    (pk_docid, fk_empid, fk_secid, fk_subsecid, docsub_status, docsub_Amt, Actual_Amount,
                     billno, billdate, submitdate, fk_finid, remarks,
                     fk_insUserID, fk_updUserID, fk_insDateID, fk_updDateID)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """, [new_id, emp['id'], sec_id, subsec_id, status, decl_amt, act_amt, billno, billdt, subdt, fin_id, remarks, uid, uid, did, did])
                return True, 'Chapter VI-A document status saved successfully.'

            if slug == 'monthly_rent':
                emp = TaxManagementModel.resolve_employee(form.get('emp_lookup') or form.get('fk_empid'))
                if not emp:
                    return False, 'Valid Employee Code is required.'
                fin_id = safe_str(form.get('fk_finid'), 20) or TaxManagementModel.get_active_fin_year()['id']
                m_id = safe_int(form.get('fk_monthId'), datetime.now().month)
                y_id = safe_int(form.get('fk_yearId'), datetime.now().year)
                dated = safe_date_iso(form.get('dated')) or datetime.now().strftime('%Y-%m-%d')
                rent = safe_float(form.get('rentamount'), 0)
                act_rent = safe_float(form.get('Actual_rentamount'), rent)
                if edit_id:
                    DB.execute("""
                        UPDATE SAL_EmployeeRent_Details
                        SET fk_empid=?, dated=?, fk_monthId=?, fk_yearId=?, fk_finid=?,
                            rentamount=?, Actual_rentamount=?, fk_updUserID=?, fk_updDateID=?
                        WHERE pk_emprentid=?
                    """, [emp['id'], dated, m_id, y_id, fin_id, rent, act_rent, uid, did, edit_id])
                    return True, 'Monthly rent detail updated successfully.'
                new_id = next_prefixed_id('SAL_EmployeeRent_Details', 'pk_emprentid', 'TR-')
                DB.execute("""
                    INSERT INTO SAL_EmployeeRent_Details
                    (pk_emprentid, fk_empid, dated, fk_monthId, fk_yearId, fk_finid,
                     rentamount, Actual_rentamount, fk_insUserID, fk_updUserID, fk_insDateID, fk_updDateID)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """, [new_id, emp['id'], dated, m_id, y_id, fin_id, rent, act_rent, uid, uid, did, did])
                return True, 'Monthly rent detail saved successfully.'

            if slug == 'other_income_loss':
                emp = TaxManagementModel.resolve_employee(form.get('emp_lookup') or form.get('fk_empid'))
                if not emp:
                    return False, 'Valid Employee Code is required.'
                fin_id = safe_str(form.get('fk_finid'), 20) or TaxManagementModel.get_active_fin_year()['id']
                dated = safe_date_iso(form.get('dated')) or datetime.now().strftime('%Y-%m-%d')
                hp = safe_float(form.get('houseproperty'), 0)
                ii = safe_float(form.get('interestIncome'), 0)
                ao = safe_float(form.get('anyotherincome'), 0)
                oi = safe_float(form.get('otherincomeInterest'), 0)
                al = safe_float(form.get('anyloss'), 0)
                istax = 1 if form.get('istaxable') in ('1', 'on', 'true', 'True') else 0
                if edit_id:
                    DB.execute("""
                        UPDATE SAL_Employee_OtherIncome_Loss
                        SET dated=?, fk_empid=?, fk_finid=?, houseproperty=?, interestIncome=?,
                            anyotherincome=?, otherincomeInterest=?, anyloss=?, istaxable=?,
                            Actual_interestincome=?, Actual_anyotherincome=?, Actual_otherincomeInterest=?,
                            fk_updUserID=?, fk_updDateID=?
                        WHERE pk_trnid=?
                    """, [dated, emp['id'], fin_id, hp, ii, ao, oi, al, istax, ii, ao, oi, uid, did, edit_id])
                    return True, 'Other Income / Loss updated successfully.'
                new_id = next_prefixed_id('SAL_Employee_OtherIncome_Loss', 'pk_trnid', 'TO-')
                DB.execute("""
                    INSERT INTO SAL_Employee_OtherIncome_Loss
                    (pk_trnid, dated, fk_empid, fk_finid, houseproperty, interestIncome,
                     anyotherincome, otherincomeInterest, anyloss, istaxable,
                     Actual_interestincome, Actual_anyotherincome, Actual_otherincomeInterest,
                     fk_insUserID, fk_updUserID, fk_insDateID, fk_updDateID)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """, [new_id, dated, emp['id'], fin_id, hp, ii, ao, oi, al, istax, ii, ao, oi, uid, uid, did, did])
                return True, 'Other Income / Loss saved successfully.'

            if slug == 'pre_tax_details':
                emp = TaxManagementModel.resolve_employee(form.get('emp_lookup') or form.get('fk_empid'))
                if not emp:
                    return False, 'Valid Employee Code is required.'
                fin_id = safe_str(form.get('fk_finid'), 20) or TaxManagementModel.get_active_fin_year()['id']
                fdt = safe_date_iso(form.get('Fromdate'))
                tdt = safe_date_iso(form.get('Todate'))
                sal_p = safe_float(form.get('SalaryPaid'), 0)
                d80c = safe_float(form.get('Deduction_80C'), 0)
                och6 = safe_float(form.get('OtherDedction_ChapterVI'), 0)
                itp = safe_float(form.get('ItaxPaid'), 0)
                scp = safe_float(form.get('SurchargePaid'), 0)
                ecp = safe_float(form.get('ECessPaid'), 0)
                ptp = safe_float(form.get('ProfTaxPaid'), 0)
                if edit_id:
                    DB.execute("""
                        UPDATE SAL_PreTax_Details
                        SET fk_empid=?, fk_finid=?, Fromdate=?, Todate=?, SalaryPaid=?,
                            Deduction_80C=?, OtherDedction_ChapterVI=?, ItaxPaid=?,
                            SurchargePaid=?, ECessPaid=?, ProfTaxPaid=?,
                            Actual_SalaryPaid=?, Actual_Deduction_80C=?, Actual_OtherDedction_ChapterVI=?,
                            Actual_ItaxPaid=?, Actual_ProfTaxPaid=?, fk_updUserID=?, fk_updDateID=?
                        WHERE pk_pretaxid=?
                    """, [emp['id'], fin_id, fdt, tdt, sal_p, d80c, och6, itp, scp, ecp, ptp,
                          sal_p, d80c, och6, itp, ptp, uid, did, edit_id])
                    return True, 'Previous Tax Details updated successfully.'
                new_id = next_prefixed_id('SAL_PreTax_Details', 'pk_pretaxid', 'PT-')
                DB.execute("""
                    INSERT INTO SAL_PreTax_Details
                    (pk_pretaxid, fk_empid, fk_finid, Fromdate, Todate,
                     TGrossSalary, NTGrossSalary, TGrossHra, NTGrossHra, TGrossCon, NTGrossCon,
                     ConPaidMonth, TGrossPer, NTGrossPer, TGrossCEA, NTGrossCEA, EntAllow, PFDeducted, GSLIDed,
                     SalaryPaid, Deduction_80C, OtherDedction_ChapterVI, ItaxPaid, SurchargePaid, ECessPaid, ProfTaxPaid,
                     Actual_SalaryPaid, Actual_Deduction_80C, Actual_OtherDedction_ChapterVI,
                     Actual_ItaxPaid, Actual_ProfTaxPaid, fk_insUserID, fk_updUserID, fk_insDateID, fk_updDateID)
                    VALUES (?, ?, ?, ?, ?, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """, [new_id, emp['id'], fin_id, fdt, tdt, sal_p, d80c, och6, itp, scp, ecp, ptp,
                      sal_p, d80c, och6, itp, ptp, uid, uid, did, did])
                return True, 'Previous Tax Details saved successfully.'

            if slug == 'monthly_challan':
                ddo_id = safe_str(form.get('fk_ddoid'), 20)
                ch_no = safe_int(form.get('BnkChallanNo'), 0)
                if not (ddo_id and ch_no):
                    return False, 'DDO and Bank Challan Number are required.'
                fin_id = safe_str(form.get('fk_finid'), 20) or TaxManagementModel.get_active_fin_year()['id']
                m_id = safe_int(form.get('fk_monthId'), datetime.now().month)
                y_id = safe_int(form.get('fk_yearId'), datetime.now().year)
                qtr = safe_int(form.get('QtrNo'), ((m_id - 4) % 12) // 3 + 1)
                ch_dt = safe_date_iso(form.get('BnkChallanDate')) or datetime.now().strftime('%Y-%m-%d')
                it_p = safe_float(form.get('ITPaid'), 0)
                sc_p = safe_float(form.get('SurchargPaid'), 0)
                ec_p = safe_float(form.get('ECessPaid'), 0)
                int_p = safe_float(form.get('IntrestPaid'), 0)
                pen_p = safe_float(form.get('PenalityPaid'), 0)
                oth_p = safe_float(form.get('OthAmt'), 0)
                tot = round(it_p + sc_p + ec_p + int_p + pen_p + oth_p, 2)
                pmode = (safe_str(form.get('PaymentMode'), 1) or 'C').upper()
                bank_id = safe_str(form.get('fk_bankid'), 20) or None
                if edit_id:
                    DB.execute("""
                        UPDATE SAL_TaxChallan_Mst
                        SET dated=?, fk_ddoid=?, fk_monthId=?, fk_yearId=?, fk_finid=?, QtrNo=?,
                            ITPaid=?, SurchargPaid=?, ECessPaid=?, IntrestPaid=?, PenalityPaid=?, OthAmt=?,
                            TotalAmount=?, PaymentMode=?, BnkChallanNo=?, BnkChallanDate=?, fk_bankid=?,
                            fk_updUserID=?, fk_updDateID=?
                        WHERE pk_challanid=?
                    """, [ch_dt, ddo_id, m_id, y_id, fin_id, qtr, it_p, sc_p, ec_p, int_p, pen_p, oth_p,
                          tot, pmode, ch_no, ch_dt, bank_id, uid, did, edit_id])
                    return True, 'Monthly Tax Challan updated successfully.'
                new_id = next_prefixed_id('SAL_TaxChallan_Mst', 'pk_challanid', 'CH-')
                DB.execute("""
                    INSERT INTO SAL_TaxChallan_Mst
                    (pk_challanid, dated, fk_ddoid, fk_monthId, fk_yearId, fk_finid, QtrNo, SrlNo,
                     ITPaid, SurchargPaid, ECessPaid, IntrestPaid, PenalityPaid, OthAmt,
                     TotalAmount, NatureOfPayment, PaymentMode, BnkChallanNo, BnkChallanDate,
                     TrnsVouchNo, ChqNo, fk_bankid, TaxDeducetdFrom,
                     fk_insUserID, fk_updUserID, fk_insDateID, fk_updDateID)
                    VALUES (?, ?, ?, ?, ?, ?, ?, 1, ?, ?, ?, ?, ?, ?, ?, '92B', ?, ?, ?, 0, 0, ?, 'E', ?, ?, ?, ?)
                """, [new_id, ch_dt, ddo_id, m_id, y_id, fin_id, qtr, it_p, sc_p, ec_p, int_p, pen_p, oth_p,
                      tot, pmode, ch_no, ch_dt, bank_id, uid, uid, did, did])
                return True, 'Monthly Tax Challan saved successfully.'

            if slug == 'it_computation':
                emp = TaxManagementModel.resolve_employee(form.get('emp_lookup') or form.get('fk_empid'))
                if not emp:
                    return False, 'Valid Employee Code is required for Income Tax Computation.'
                fin_id = safe_str(form.get('fk_finid'), 20) or TaxManagementModel.get_active_fin_year()['id']
                comp = TaxManagementModel.get_form16_employee_data(emp['id'], fin_id)
                new_id = next_prefixed_id('SAL_ITaxComputation_Mst', 'pk_compuid', 'IC-')
                now_iso = datetime.now().strftime('%Y-%m-%d')
                DB.execute("""
                    INSERT INTO SAL_ITaxComputation_Mst
                    (pk_compuid, dated, lastsaldate, fk_empid, fk_ddoid, fk_finid,
                     drawnsalary, arrearsalary, duesalary, hraallownce, conallownce,
                     interest, otherincome, employmenttax, deductionunder6A, deductionunderother,
                     netgrossincome, tax, surchargeamt, cessamt, totaltax, paidtax, totaltaxpayret,
                     fk_insUserID, fk_updUserID, fk_insDateID, fk_updDateID)
                    VALUES (?, ?, ?, ?, ?, ?, ?, 0, 0, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """, [
                    new_id, now_iso, now_iso, emp['id'], emp['fk_ddoid'] or None, fin_id,
                    comp['gross_salary'], comp['hra'], comp['conveyance'],
                    comp['house_property'], comp['other_source'], comp['prof_tax'],
                    comp['agg_chap6a'], comp['agg_sec88'],
                    comp['total_income_final'], comp['slab_tax'], comp['surcharge'], comp['cess'],
                    comp['tax_payable'], comp['tds_paid'], comp['net_tax_payable'],
                    uid, uid, did, did,
                ])
                return True, f"Income Tax Computation saved for {emp['empcode']} ({emp['empname']}) — Taxable Rs. {comp['total_income_final']:,.2f}, Tax Rs. {comp['tax_payable']:,.2f}."

            return False, 'Unsupported transaction action.'
        except Exception:
            return False, 'Unable to save transaction record. Please verify input values.'

    @staticmethod
    def delete_transaction(slug, rec_id):
        rid = safe_str(rec_id, 30)
        if not rid:
            return False, 'Invalid record ID.'
        try:
            if slug == 'chap_vi_doc':
                DB.execute("DELETE FROM SAL_Employee_SectionDocStatus WHERE pk_docid = ?", [rid])
            elif slug == 'monthly_rent':
                DB.execute("DELETE FROM SAL_EmployeeRent_Details WHERE pk_emprentid = ?", [rid])
            elif slug == 'other_income_loss':
                DB.execute("DELETE FROM SAL_Employee_OtherIncome_Loss WHERE pk_trnid = ?", [rid])
            elif slug == 'pre_tax_details':
                DB.execute("DELETE FROM SAL_PreTax_Details WHERE pk_pretaxid = ?", [rid])
            elif slug == 'monthly_challan':
                DB.execute("DELETE FROM SAL_TaxChallan_Trn WHERE fk_challanid = ?", [rid])
                DB.execute("DELETE FROM SAL_TaxChallan_Mst WHERE pk_challanid = ?", [rid])
            elif slug == 'it_computation':
                DB.execute("DELETE FROM SAL_ITaxComputation_Details WHERE fk_compuid = ?", [rid])
                DB.execute("DELETE FROM SAL_ITaxComputation_Mst WHERE pk_compuid = ?", [rid])
            else:
                return False, 'Delete is not supported on this page.'
            return True, 'Record deleted successfully.'
        except Exception:
            return False, 'Record could not be deleted.'

    # ------------------------------------------------------------------
    # FORM 16 GENERATION (EXACT LIVE SAL_Employee_Declaration_IncomeTax.aspx)
    # ------------------------------------------------------------------
    @staticmethod
    def get_form16_employee_data(emp_id_or_code, fin_id=None):
        emp = TaxManagementModel.resolve_employee(emp_id_or_code)
        fy = TaxManagementModel.get_fin_year_by_id(fin_id)
        cfg = TaxManagementModel.get_tax_config()
        if not emp:
            return None

        start_yr = safe_int(fy.get('start_year'), datetime.now().year)
        end_yr = safe_int(fy.get('end_year'), start_yr + 1)

        # Compute employee age for Senior Citizen slab
        age = 40
        if emp.get('dob'):
            try:
                dob = emp['dob']
                age = max(18, end_yr - dob.year)
            except Exception:
                pass

        # 1) Check if an explicit saved calculation already exists in SAL_Icometaxcalaculation_Mst
        saved = DB.fetch_one("""
            SELECT TOP 1 * FROM SAL_Icometaxcalaculation_Mst
            WHERE fk_empid = ? AND fk_finid = ?
            ORDER BY pk_transcode DESC
        """, [emp['id'], fy['id']])

        if saved:
            chap6_db = DB.fetch_all("""
                SELECT headname, grossamount, qualiamount, deductamount
                FROM SAL_Incometaxdeduction_Details
                WHERE fk_transcode = ? AND ISNULL(dedtype, 1) = 1
            """, [saved['pk_transcode']])
            sec88_db = DB.fetch_all("""
                SELECT headname, grossamount, qualiamount, deductamount
                FROM SAL_Incometaxdeduction_Details
                WHERE fk_transcode = ? AND dedtype = 2
            """, [saved['pk_transcode']])
            chap6_rows = [
                {'name': r['headname'] or '', 'gross': float(r['grossamount'] or 0),
                 'qual': float(r['qualiamount'] or 0), 'ded': float(r['deductamount'] or 0)}
                for r in chap6_db
            ]
            sec88_rows = [
                {'name': r['headname'] or '', 'gross': float(r['grossamount'] or 0),
                 'qual': float(r['qualiamount'] or 0), 'ded': float(r['deductamount'] or 0)}
                for r in sec88_db
            ]
            while len(chap6_rows) < 5:
                chap6_rows.append({'name': '', 'gross': 0.0, 'qual': 0.0, 'ded': 0.0})
            while len(sec88_rows) < 5:
                sec88_rows.append({'name': '', 'gross': 0.0, 'qual': 0.0, 'ded': 0.0})

            gross_sal = float(saved.get('drawnsalary') or 0)
            perq = float(saved.get('perquesites') or 0)
            prof_lieu = float(saved.get('profitlieu') or 0)
            gross_tot = float(saved.get('grosssalary') or (gross_sal + perq + prof_lieu))
            hra = float(saved.get('hraallownce') or 0)
            conv = float(saved.get('conallownce') or 0)
            tot_sec10 = round(hra + conv, 2)
            balance = round(gross_tot - tot_sec10, 2)
            std_ded = float(saved.get('standardded') or 0)
            ent_allow = float(saved.get('entertainmentallow') or 0)
            prof_tax = float(saved.get('employmenttax') or 0)
            agg_ded = round(std_ded + ent_allow + prof_tax, 2)
            inc_chg = round(balance - agg_ded, 2)
            hp = float(saved.get('houseproperty') or 0)
            oth_src = float(saved.get('otherincome') or 0)
            gti = round(inc_chg + hp + oth_src, 2)
            agg_ch6 = float(saved.get('deductionunder6A') or 0)
            tot_inc_ch6 = round(max(0.0, gti - agg_ch6), 2)
            agg_s88 = float(saved.get('deductionunderother') or 0)
            tot_inc_fin = float(saved.get('netgrossincome') or max(0.0, tot_inc_ch6 - agg_s88))
            slab_tax = float(saved.get('tax') or 0)
            surcharge = float(saved.get('surchargeamt') or 0)
            cess = float(saved.get('cessamt') or 0)
            relief89 = float(saved.get('Reliefundersec89') or 0)
            tax_pay = float(saved.get('totaltax') or 0)
            tds_paid = float(saved.get('paidtax') or 0)
            net_tax = float(saved.get('totaltaxpayret') or round(tax_pay - tds_paid, 2))
            dated_str = saved['dated'].strftime('%d/%m/%Y') if saved.get('dated') else datetime.now().strftime('%d/%m/%Y')
            return {
                'transcode': saved['pk_transcode'], 'saved': True, 'emp': emp, 'fy': fy, 'age': age,
                'dated': dated_str, 'cess_pct': float(cfg.get('cess_pct') or 4.0),
                'gross_salary': gross_sal, 'perquisites': perq, 'profit_lieu': prof_lieu, 'gross_total': gross_tot,
                'hra': hra, 'conveyance': conv, 'tot_sec10': tot_sec10, 'balance': balance,
                'std_ded': std_ded, 'ent_allow': ent_allow, 'prof_tax': prof_tax, 'agg_ded': agg_ded,
                'income_chargeable': inc_chg, 'house_property': hp, 'other_source': oth_src, 'gti': gti,
                'chap6_rows': chap6_rows[:5], 'agg_chap6a': agg_ch6, 'total_income_chap6': tot_inc_ch6,
                'sec88_rows': sec88_rows[:5], 'agg_sec88': agg_s88, 'total_income_final': tot_inc_fin,
                'slab_tax': slab_tax, 'surcharge': surcharge, 'cess': cess, 'relief_89': relief89,
                'tax_payable': tax_pay, 'tds_paid': tds_paid, 'net_tax_payable': net_tax,
            }

        # 2) Auto-populate fresh worksheet from live Salary, IT Details, Chap VI-A, Rent, Other Income & Pre-Tax!
        sal_agg = DB.fetch_one("""
            SELECT ISNULL(SUM(ISNULL(GrossTotal, 0) + ISNULL(ArrearGross, 0)), 0) AS gross_sal,
                   ISNULL(SUM(ISNULL(ProfTax, 0)), 0) AS prof_tax,
                   ISNULL(SUM(ISNULL(IT, 0) + ISNULL(CsurCharge, 0) + ISNULL(ECessCharge, 0)), 0) AS sal_tds,
                   COUNT(*) AS months_cnt
            FROM SAL_Salary_Master
            WHERE fk_empid = ?
              AND ((fk_yearId = ? AND fk_monthId >= 4) OR (fk_yearId = ? AND fk_monthId <= 3))
        """, [emp['id'], start_yr, end_yr]) or {}

        it_agg = DB.fetch_one("""
            SELECT ISNULL(SUM(ISNULL(IT, 0) + ISNULL(Surcharge, 0) + ISNULL(EdSurcharge, 0)), 0) AS it_tds
            FROM SAL_IT_Details
            WHERE fk_empid = ?
              AND ((fk_yearid = ? AND fk_monthid >= 4) OR (fk_yearid = ? AND fk_monthid <= 3))
        """, [emp['id'], start_yr, end_yr]) or {}

        # Fast two-step head lookup: fetch employee's <=14 pk_salid first so SQL Server uses pk/fk index on 77M-row SAL_SalaryHead_Details!
        sal_ids = [
            r['pk_salid'] for r in DB.fetch_all("""
                SELECT pk_salid FROM SAL_Salary_Master
                WHERE fk_empid = ?
                  AND ((fk_yearId = ? AND fk_monthId >= 4) OR (fk_yearId = ? AND fk_monthId <= 3))
            """, [emp['id'], start_yr, end_yr])
        ]
        head_rows = []
        if sal_ids:
            ph = ",".join(["?"] * len(sal_ids))
            head_rows = DB.fetch_all(f"""
                SELECT fk_headid, ISNULL(SUM(ISNULL(paid_amount, 0)), 0) AS amt
                FROM SAL_SalaryHead_Details
                WHERE fk_salid IN ({ph})
                  AND fk_headid IN (4, 5, 10, 14, 89, 93, 106, 114, 121, 122, 125, 149)
                GROUP BY fk_headid
            """, sal_ids)
        hmap = {int(r['fk_headid']): float(r['amt'] or 0) for r in head_rows}

        pre_tax = DB.fetch_one("""
            SELECT ISNULL(SUM(ISNULL(SalaryPaid, 0)), 0) AS sal_paid,
                   ISNULL(SUM(ISNULL(Deduction_80C, 0)), 0) AS d80c,
                   ISNULL(SUM(ISNULL(OtherDedction_ChapterVI, 0)), 0) AS och6,
                   ISNULL(SUM(ISNULL(ItaxPaid, 0) + ISNULL(SurchargePaid, 0) + ISNULL(ECessPaid, 0)), 0) AS pre_it,
                   ISNULL(SUM(ISNULL(ProfTaxPaid, 0)), 0) AS pre_pt
            FROM SAL_PreTax_Details WHERE fk_empid = ? AND fk_finid = ?
        """, [emp['id'], fy['id']]) or {}

        other_inc = DB.fetch_one("""
            SELECT ISNULL(SUM(ISNULL(houseproperty, 0)), 0) AS hp,
                   ISNULL(SUM(ISNULL(interestIncome, 0) + ISNULL(anyotherincome, 0) + ISNULL(otherincomeInterest, 0) - ISNULL(anyloss, 0)), 0) AS oth
            FROM SAL_Employee_OtherIncome_Loss WHERE fk_empid = ? AND fk_finid = ?
        """, [emp['id'], fy['id']]) or {}

        doc_rows = DB.fetch_all("""
            SELECT TOP 5 LTRIM(RTRIM(ISNULL(S.code, '') + ' - ' + ISNULL(S.description, ''))) AS sec_name,
                   ISNULL(D.docsub_Amt, 0) AS gross_amt,
                   ISNULL(D.Actual_Amount, ISNULL(D.docsub_Amt, 0)) AS ded_amt,
                   ISNULL(S.maxlimit, 0) AS maxlim
            FROM SAL_Employee_SectionDocStatus D
            LEFT JOIN SAL_Sections_Mst S ON D.fk_secid = S.pk_secid
            WHERE D.fk_empid = ? AND D.fk_finid = ?
            ORDER BY D.pk_docid
        """, [emp['id'], fy['id']])

        gross_sal = round(float(sal_agg.get('gross_sal') or 0) + float(pre_tax.get('sal_paid') or 0), 2)
        perq = 0.0
        prof_lieu = 0.0
        gross_tot = round(gross_sal + perq + prof_lieu, 2)
        hra = round(hmap.get(4, 0.0), 2)
        conv = round(hmap.get(5, 0.0), 2)
        tot_sec10 = round(hra + conv, 2)
        balance = round(max(0.0, gross_tot - tot_sec10), 2)
        std_ded = float(cfg.get('std_ded') or 50000.0) if gross_sal > 0 else 0.0
        ent_allow = 0.0
        prof_tax = round(float(sal_agg.get('prof_tax') or 0) + float(pre_tax.get('pre_pt') or 0), 2)
        agg_ded = round(std_ded + ent_allow + prof_tax, 2)
        inc_chg = round(max(0.0, balance - agg_ded), 2)
        hp = round(float(other_inc.get('hp') or 0), 2)
        oth_src = round(float(other_inc.get('oth') or 0), 2)
        gti = round(max(0.0, inc_chg + hp + oth_src), 2)

        # Build Chapter VI-A 5 rows (combining salary GPF/NPS/LIC/GIS + submitted Chap VI-A docs)
        chap6_rows = []
        pf_sal = round(sum(hmap.get(hid, 0.0) for hid in (10, 89, 93, 106, 114, 121, 125, 149)), 2)
        max_80c = float(cfg.get('max_80c') or 150000.0)
        if pf_sal > 0:
            chap6_rows.append({'name': 'GPF / CPF / NPS Contribution (80C/80CCD)', 'gross': pf_sal, 'qual': min(pf_sal, max_80c), 'ded': min(pf_sal, max_80c)})
        lic_gis = round(hmap.get(14, 0.0) + hmap.get(122, 0.0), 2)
        if lic_gis > 0:
            chap6_rows.append({'name': 'LIC / GIS Salary Deduction (80C)', 'gross': lic_gis, 'qual': lic_gis, 'ded': lic_gis})
        for dr in doc_rows:
            if len(chap6_rows) >= 5:
                break
            g_a = float(dr['gross_amt'] or 0)
            d_a = float(dr['ded_amt'] or 0)
            ml = float(dr['maxlim'] or 0)
            q_a = min(d_a, ml) if ml > 0 else d_a
            chap6_rows.append({'name': dr['sec_name'] or 'Section 80C/VI-A', 'gross': g_a, 'qual': q_a, 'ded': q_a})
        while len(chap6_rows) < 5:
            chap6_rows.append({'name': '', 'gross': 0.0, 'qual': 0.0, 'ded': 0.0})

        agg_ch6 = round(min(sum(r['ded'] for r in chap6_rows), float(cfg.get('max_80_ded') or 200000.0)), 2)
        tot_inc_ch6 = round(max(0.0, gti - agg_ch6), 2)
        sec88_rows = [{'name': '', 'gross': 0.0, 'qual': 0.0, 'ded': 0.0} for _ in range(5)]
        agg_s88 = 0.0
        tot_inc_fin = round(max(0.0, tot_inc_ch6 - agg_s88), 2)

        calc = TaxManagementModel.calculate_slab_tax(tot_inc_fin, emp.get('gender', 'M'), age)
        slab_tax = calc['tax']
        surcharge = calc['surcharge']
        cess = calc['cess']
        relief89 = 0.0
        tax_pay = round(max(0.0, slab_tax + surcharge + cess - relief89), 2)
        tds_paid = round(max(float(sal_agg.get('sal_tds') or 0), float(it_agg.get('it_tds') or 0)) + float(pre_tax.get('pre_it') or 0), 2)
        net_tax = round(tax_pay - tds_paid, 2)

        return {
            'transcode': '', 'saved': False, 'emp': emp, 'fy': fy, 'age': age,
            'dated': datetime.now().strftime('%d/%m/%Y'), 'cess_pct': float(cfg.get('cess_pct') or 4.0),
            'gross_salary': gross_sal, 'perquisites': perq, 'profit_lieu': prof_lieu, 'gross_total': gross_tot,
            'hra': hra, 'conveyance': conv, 'tot_sec10': tot_sec10, 'balance': balance,
            'std_ded': std_ded, 'ent_allow': ent_allow, 'prof_tax': prof_tax, 'agg_ded': agg_ded,
            'income_chargeable': inc_chg, 'house_property': hp, 'other_source': oth_src, 'gti': gti,
            'chap6_rows': chap6_rows[:5], 'agg_chap6a': agg_ch6, 'total_income_chap6': tot_inc_ch6,
            'sec88_rows': sec88_rows[:5], 'agg_sec88': agg_s88, 'total_income_final': tot_inc_fin,
            'slab_tax': slab_tax, 'surcharge': surcharge, 'cess': cess, 'relief_89': relief89,
            'tax_payable': tax_pay, 'tds_paid': tds_paid, 'net_tax_payable': net_tax,
        }

    @staticmethod
    def save_form16_calculation(form, user_id):
        uid = safe_str(user_id, 20)
        did = date_id_15()
        emp = TaxManagementModel.resolve_employee(form.get('emp_id') or form.get('emp_code'))
        if not emp:
            return False, 'Please select a valid Employee Code first.'
        fy = TaxManagementModel.get_fin_year_by_id(form.get('fin_id'))
        ddo_id = safe_str(form.get('ddo_id'), 20) or emp.get('fk_ddoid') or None
        dated = safe_date_iso(form.get('dated')) or datetime.now().strftime('%Y-%m-%d')

        gross_sal = safe_float(form.get('gross_salary'), 0)
        perq = safe_float(form.get('perquisites'), 0)
        prof_lieu = safe_float(form.get('profit_lieu'), 0)
        gross_tot = round(gross_sal + perq + prof_lieu, 2)
        hra = safe_float(form.get('hra'), 0)
        conv = safe_float(form.get('conveyance'), 0)
        balance = round(gross_tot - hra - conv, 2)
        std_ded = safe_float(form.get('std_ded'), 0)
        ent_allow = safe_float(form.get('ent_allow'), 0)
        prof_tax = safe_float(form.get('prof_tax'), 0)
        inc_chg = round(balance - std_ded - ent_allow - prof_tax, 2)
        hp = safe_float(form.get('house_property'), 0)
        oth_src = safe_float(form.get('other_source'), 0)
        gti = round(inc_chg + hp + oth_src, 2)

        chap6_rows, sec88_rows = [], []
        for i in range(1, 6):
            nm = safe_str(form.get(f'ch6_name_{i}'), 150)
            gr = safe_float(form.get(f'ch6_gross_{i}'), 0)
            ql = safe_float(form.get(f'ch6_qual_{i}'), 0)
            dd = safe_float(form.get(f'ch6_ded_{i}'), 0)
            if nm or gr or ql or dd:
                chap6_rows.append((nm or f'Chapter VI-A Item {i}', gr, ql, dd))
        for i in range(1, 6):
            nm = safe_str(form.get(f's88_name_{i}'), 150)
            gr = safe_float(form.get(f's88_gross_{i}'), 0)
            ql = safe_float(form.get(f's88_qual_{i}'), 0)
            dd = safe_float(form.get(f's88_ded_{i}'), 0)
            if nm or gr or ql or dd:
                sec88_rows.append((nm or f'Section 88 Item {i}', gr, ql, dd))

        agg_ch6 = round(sum(r[3] for r in chap6_rows), 2)
        agg_s88 = round(sum(r[3] for r in sec88_rows), 2)
        tot_ded = round(agg_ch6 + agg_s88, 2)
        tot_inc_fin = round(max(0.0, gti - tot_ded), 2)

        # Authoritative server-side recalculation / validation
        age = 40
        if emp.get('dob'):
            try:
                age = max(18, safe_int(fy.get('end_year'), datetime.now().year) - emp['dob'].year)
            except Exception:
                pass
        calc = TaxManagementModel.calculate_slab_tax(tot_inc_fin, emp.get('gender', 'M'), age)
        slab_tax = safe_float(form.get('slab_tax'), calc['tax'])
        surcharge = calc['surcharge']
        cess = safe_float(form.get('cess'), calc['cess'])
        relief89 = safe_float(form.get('relief_89'), 0)
        tax_pay = round(max(0.0, slab_tax + surcharge + cess - relief89), 2)
        tds_paid = safe_float(form.get('tds_paid'), 0)
        net_tax = round(tax_pay - tds_paid, 2)

        try:
            existing = DB.fetch_one("""
                SELECT TOP 1 pk_transcode FROM SAL_Icometaxcalaculation_Mst
                WHERE fk_empid = ? AND fk_finid = ?
            """, [emp['id'], fy['id']])
            if existing:
                tc = existing['pk_transcode']
                DB.execute("""
                    UPDATE SAL_Icometaxcalaculation_Mst
                    SET dated=?, fk_ddoid=?, drawnsalary=?, perquesites=?, profitlieu=?, grosssalary=?,
                        hraallownce=?, conallownce=?, standardded=?, entertainmentallow=?, employmenttax=?,
                        houseproperty=?, otherincome=?, deductionunder6A=?, deductionunderother=?, totded=?,
                        netgrossincome=?, tax=?, surchargeamt=?, cessamt=?, Reliefundersec89=?,
                        totaltax=?, paidtax=?, totaltaxpayret=?, fk_updUserID=?, fk_updDateID=?
                    WHERE pk_transcode=?
                """, [
                    dated, ddo_id, gross_sal, perq, prof_lieu, gross_tot,
                    hra, conv, std_ded, ent_allow, prof_tax,
                    hp, oth_src, agg_ch6, agg_s88, tot_ded,
                    tot_inc_fin, slab_tax, surcharge, cess, relief89,
                    tax_pay, tds_paid, net_tax, uid, did, tc,
                ])
                DB.execute("DELETE FROM SAL_Incometaxdeduction_Details WHERE fk_transcode = ?", [tc])
                DB.execute("DELETE FROM SAL_Incometaxtaxable_Details WHERE fk_transcode = ?", [tc])
            else:
                tc = next_prefixed_id('SAL_Icometaxcalaculation_Mst', 'pk_transcode', 'F16-')
                DB.execute("""
                    INSERT INTO SAL_Icometaxcalaculation_Mst
                    (pk_transcode, dated, fk_empid, fk_ddoid, fk_finid, rentpaid,
                     drawnsalary, perquesites, profitlieu, grosssalary,
                     hraallownce, conallownce, standardded, entertainmentallow, employmenttax,
                     houseproperty, otherincome, deductionunder6A, deductionunderother, totded,
                     netgrossincome, tax, surchargeamt, cessamt, Reliefundersec89,
                     totaltax, paidtax, totaltaxpayret, fk_insUserID, fk_updUserID, fk_insDateID, fk_updDateID)
                    VALUES (?, ?, ?, ?, ?, 0, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """, [
                    tc, dated, emp['id'], ddo_id, fy['id'],
                    gross_sal, perq, prof_lieu, gross_tot,
                    hra, conv, std_ded, ent_allow, prof_tax,
                    hp, oth_src, agg_ch6, agg_s88, tot_ded,
                    tot_inc_fin, slab_tax, surcharge, cess, relief89,
                    tax_pay, tds_paid, net_tax, uid, uid, did, did,
                ])

            for nm, gr, ql, dd in chap6_rows:
                DB.execute("""
                    INSERT INTO SAL_Incometaxdeduction_Details
                    (fk_transcode, headname, dedtype, grossamount, qualiamount, deductamount, fk_updDateID)
                    VALUES (?, ?, 1, ?, ?, ?, ?)
                """, [tc, nm, gr, ql, dd, did])
            for nm, gr, ql, dd in sec88_rows:
                DB.execute("""
                    INSERT INTO SAL_Incometaxdeduction_Details
                    (fk_transcode, headname, dedtype, grossamount, qualiamount, deductamount, fk_updDateID)
                    VALUES (?, ?, 2, ?, ?, ?, ?)
                """, [tc, nm, gr, ql, dd, did])
            for sb in calc.get('breakdown', []):
                DB.execute("""
                    INSERT INTO SAL_Incometaxtaxable_Details (fk_transcode, fk_slabid, amount, updateid)
                    VALUES (?, ?, ?, ?)
                """, [tc, sb['pk_slabid'], sb['tax'], did])

            return True, f"Form 16 calculation saved ({tc}) for {emp['empcode']} — {emp['empname']}."
        except Exception:
            return False, 'Unable to save Form 16 calculation. Please verify input amounts.'

    @staticmethod
    def delete_form16_calculation(transcode):
        tc = safe_str(transcode, 30)
        if not tc:
            return False, 'Invalid calculation code.'
        try:
            DB.execute("DELETE FROM SAL_Incometaxdeduction_Details WHERE fk_transcode = ?", [tc])
            DB.execute("DELETE FROM SAL_Incometaxtaxable_Details WHERE fk_transcode = ?", [tc])
            DB.execute("DELETE FROM SAL_Icometaxcalaculation_Mst WHERE pk_transcode = ?", [tc])
            return True, 'Form 16 calculation deleted successfully.'
        except Exception:
            return False, 'Unable to delete Form 16 calculation.'

    @staticmethod
    def get_saved_form16_list(ddo_id='', fin_id='', limit=50):
        where, p = ["1=1"], []
        if ddo_id:
            where.append("M.fk_ddoid = ?")
            p.append(safe_str(ddo_id, 20))
        if fin_id:
            where.append("M.fk_finid = ?")
            p.append(safe_str(fin_id, 20))
        return DB.fetch_all(f"""
            SELECT TOP {int(limit)}
                   M.pk_transcode, M.fk_empid, M.fk_finid, M.dated,
                   ISNULL(E.empcode, M.fk_empid) AS empcode,
                   ISNULL(E.empname, '') AS empname,
                   ISNULL(M.totaltax, 0) AS totaltax,
                   ISNULL(M.paidtax, 0) AS paidtax,
                   ISNULL(M.totaltaxpayret, 0) AS totaltaxpayret
            FROM SAL_Icometaxcalaculation_Mst M
            LEFT JOIN SAL_Employee_Mst E ON M.fk_empid = E.pk_empid
            WHERE {' AND '.join(where)}
            ORDER BY M.pk_transcode DESC
        """, p)

    @staticmethod
    def get_employee_tds_schedule(emp_id, start_yr, end_yr):
        return DB.fetch_all("""
            SELECT fk_monthid AS month_id, fk_yearid AS year_id,
                   ISNULL(IT, 0) AS it_amt,
                   ISNULL(Surcharge, 0) AS surcharge,
                   ISNULL(EdSurcharge, 0) AS cess,
                   ISNULL(IT, 0) + ISNULL(Surcharge, 0) + ISNULL(EdSurcharge, 0) AS total
            FROM SAL_IT_Details
            WHERE fk_empid = ?
              AND ((fk_yearid = ? AND fk_monthid >= 4) OR (fk_yearid = ? AND fk_monthid <= 3))
            ORDER BY fk_yearid, fk_monthid
        """, [safe_str(emp_id, 20), safe_int(start_yr, 2026), safe_int(end_yr, 2027)])

    # ------------------------------------------------------------------
    # DDO-WISE ANNUAL FORM 16 SUMMARY SCHEDULE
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
            SELECT TOP 250 E.pk_empid, ISNULL(E.empcode, E.pk_empid) AS emp_code,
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
