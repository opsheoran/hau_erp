from datetime import datetime
from app.db import DB
from app.security import safe_date_iso, safe_float, safe_int, safe_str


class PensionModel:
    """SQL Server data access layer for Pension Management (Module 76 — 32 live pages)."""

    @staticmethod
    def _audit_ids(user_id):
        uid = safe_str(user_id, 15) or 'ES-2162'
        did = DB.fetch_scalar("SELECT TOP 1 fk_insDateID FROM PEN_Bank_Mst WHERE ISNULL(fk_insDateID,'') <> ''") or datetime.now().strftime('%Y%m%d')
        return uid, str(did)[:15]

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
                   CAST(YEAR(date1) AS VARCHAR(4)) + '-' + CAST(YEAR(date2) AS VARCHAR(4)) AS name
            FROM SAL_Financial_Year ORDER BY date1 DESC
        """)

    @staticmethod
    def get_departments():
        return DB.fetch_all("SELECT pk_deptid AS id, description AS name FROM Department_Mst WHERE ISNULL(description,'')<>'' ORDER BY description")

    @staticmethod
    def get_designations():
        return DB.fetch_all("SELECT pk_desgid AS id, designation AS name FROM SAL_Designation_Mst WHERE ISNULL(designation,'')<>'' ORDER BY designation")

    @staticmethod
    def get_ddos():
        return DB.fetch_all("SELECT pk_ddoid AS id, Description AS name FROM DDO_Mst WHERE ISNULL(Description,'')<>'' ORDER BY Description")

    @staticmethod
    def get_grades():
        return DB.fetch_all("SELECT pk_gradeid AS id, gradedetails AS name FROM SAL_Grade_Mst WHERE ISNULL(gradedetails,'')<>'' ORDER BY gradedetails")

    @staticmethod
    def get_controlling_offices():
        return DB.fetch_all("SELECT pk_Controllid AS id, description AS name FROM SAL_ControllingOffice_Mst WHERE ISNULL(description,'')<>'' ORDER BY description")

    @staticmethod
    def get_fund_types():
        return DB.fetch_all("SELECT pk_fundid AS id, fundtype AS name FROM fundtype_master ORDER BY fundtype")

    @staticmethod
    def get_banks():
        return DB.fetch_all("""
            SELECT pk_bankid AS id, bankname AS bank_name, ISNULL(BranchName, '') AS branch_name,
                   ISNULL(City, '') AS city, ISNULL(State, '') AS state, ISNULL(IFSCCode, '') AS ifsc,
                   ISNULL(MICRnumber, '') AS micr, ISNULL(accountNo, '') AS account_no,
                   ISNULL(address, '') AS address, ISNULL(contactperson1, '') AS contact_person1,
                   ISNULL(contactno1, '') AS contact_no1, ISNULL(contactperson2, '') AS contact_person2,
                   ISNULL(contactno2, '') AS contact_no2, ISNULL(remarks, '') AS remarks
            FROM PEN_Bank_Mst ORDER BY bankname
        """)

    @staticmethod
    def get_pension_heads():
        return DB.fetch_all("""
            SELECT H.pk_headid AS id, H.description AS name, H.shortdesc AS short_name,
                   ISNULL(H.code, '') AS code, ISNULL(H.headtype, 'E') AS head_type,
                   ISNULL(H.fixcode, 'O') AS fix_code,
                   CASE H.fixcode WHEN 'O' THEN 'Original Pension' WHEN 'M' THEN 'Monthly Pension'
                        WHEN 'F' THEN 'Family Pension' WHEN 'A' THEN 'Association' ELSE 'Other Pension Head' END AS fix_label,
                   ISNULL(H.amount, 0) AS amount, ISNULL(H.fk_formulaid, '') AS formula_id,
                   ISNULL(F.formula_desc, '') AS formula_name,
                   ISNULL(H.displayorder, 1) AS display_order, ISNULL(H.orderlevel, 1) AS order_level,
                   ISNULL(H.partofgross, 0) AS part_of_gross, ISNULL(H.remarks, '') AS remarks
            FROM PEN_Head_Mst H
            LEFT JOIN PEN_Formula_Mst F ON H.fk_formulaid = F.pk_formulaid
            ORDER BY H.displayorder, H.pk_headid
        """)

    @staticmethod
    def get_formulas():
        return DB.fetch_all("""
            SELECT pk_formulaid AS id, formula_desc AS name, formula, orderlevel AS order_level
            FROM PEN_Formula_Mst ORDER BY orderlevel, pk_formulaid
        """)

    @staticmethod
    def get_pension_employees_list(limit=400):
        return DB.fetch_all(f"""
            SELECT TOP {int(limit)} pk_penempid AS id,
                   ISNULL(manualempcode, pk_penempid) + ' | ' + ISNULL(empname, '') AS label,
                   ISNULL(manualempcode, '') AS emp_code, empname AS emp_name
            FROM PEN_Employee_Mst ORDER BY empname
        """)

    # ------------------------------------------------------------------
    # DASHBOARD SUMMARY (Month & Year Filter)
    # ------------------------------------------------------------------
    @staticmethod
    def get_dashboard_summary(month=None, year=None):
        m = safe_int(month, 0)
        y = safe_int(year, 0)
        if not (m and y):
            latest = DB.fetch_one("SELECT TOP 1 fk_monthId AS m, fk_yearId AS y FROM PEN_Pension_Mst ORDER BY fk_yearId DESC, fk_monthId DESC")
            if latest:
                m, y = int(latest['m'] or 4), int(latest['y'] or 2026)
            else:
                m, y = datetime.now().month, datetime.now().year
        stats = DB.fetch_one("""
            SELECT COUNT(*) AS processed_cnt,
                   ISNULL(SUM(Gross), 0) AS total_gross,
                   ISNULL(SUM(TotalDeductions), 0) AS total_ded,
                   ISNULL(SUM(NetPay), 0) AS total_net
            FROM PEN_Pension_Mst WHERE fk_monthId = ? AND fk_yearId = ?
        """, [m, y]) or {}
        tot_pen = DB.fetch_scalar("SELECT COUNT(*) FROM PEN_Employee_Mst") or 0
        pend_req = DB.fetch_scalar("SELECT COUNT(*) FROM Pen_Pension_Request_Mst WHERE ISNULL(Status,'') NOT IN ('Approved','A')") or 0
        fam_cnt = DB.fetch_scalar("SELECT COUNT(*) FROM PEN_FamilyPensioner_Details") or 0
        return {
            'month': m, 'year': y,
            'total_pensioners': int(tot_pen),
            'processed_cnt': int(stats.get('processed_cnt') or 0),
            'total_gross': float(stats.get('total_gross') or 0),
            'total_ded': float(stats.get('total_ded') or 0),
            'total_net': float(stats.get('total_net') or 0),
            'pending_requests': int(pend_req),
            'family_pensioners': int(fam_cnt),
        }

    # ------------------------------------------------------------------
    # MASTERS CRUD (ALL 13 LIVE PAGES)
    # ------------------------------------------------------------------
    @staticmethod
    def save_bank(data, user_id):
        pk = safe_str(data.get('pk_id'), 15)
        bn = safe_str(data.get('bank_name'), 255)
        if not bn:
            return False, 'Bank Name is required.'
        uid, did = PensionModel._audit_ids(user_id)
        acno = safe_str(data.get('account_no'), 50)
        if not acno:
            acno = None
        if not pk:
            if DB.fetch_scalar("SELECT COUNT(*) FROM PEN_Bank_Mst WHERE bankname = ?", [bn]):
                return False, f"Bank '{bn}' already exists."
            if acno and DB.fetch_scalar("SELECT COUNT(*) FROM PEN_Bank_Mst WHERE accountNo = ?", [acno]):
                return False, f"Account No. '{acno}' already exists."
        vals = [
            bn, safe_str(data.get('branch_name'), 255), safe_str(data.get('city'), 100),
            safe_str(data.get('state'), 100), safe_str(data.get('ifsc'), 50), safe_str(data.get('micr'), 50),
            acno, safe_str(data.get('address'), 255),
            safe_str(data.get('contact_person1'), 255), safe_str(data.get('contact_no1'), 15),
            safe_str(data.get('contact_person2'), 255), safe_str(data.get('contact_no2'), 15),
            safe_str(data.get('remarks'), 255),
        ]
        if pk:
            DB.execute("""
                UPDATE PEN_Bank_Mst SET bankname=?, BranchName=?, City=?, State=?, IFSCCode=?, MICRnumber=?,
                       accountNo=?, address=?, contactperson1=?, contactno1=?, contactperson2=?, contactno2=?,
                       remarks=?, fk_updUserID=?, fk_updDateID=? WHERE pk_bankid=?
            """, vals + [uid, did, pk])
            return True, 'Pension Bank updated successfully.'
        new_id = f"PB-{datetime.now().strftime('%m%d%H%M%S')}"[:15]
        DB.execute("""
            INSERT INTO PEN_Bank_Mst
                (pk_bankid, bankname, BranchName, City, State, IFSCCode, MICRnumber, accountNo, address,
                 contactperson1, contactno1, contactperson2, contactno2, remarks,
                 fk_insUserID, fk_updUserID, fk_insDateID, fk_updDateID)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """, [new_id] + vals + [uid, uid, did, did])
        return True, 'Pension Bank saved successfully.'

    @staticmethod
    def delete_bank(pk_id):
        return DB.execute("DELETE FROM PEN_Bank_Mst WHERE pk_bankid = ?", [safe_str(pk_id, 15)])

    @staticmethod
    def get_config():
        return DB.fetch_one("SELECT TOP 1 * FROM PEN_Config") or {}

    @staticmethod
    def save_config(data, user_id):
        uid, did = PensionModel._audit_ids(user_id)
        cols = [
            'maxpurchasedyears', 'maxgratuity', 'maxcommtedamt', 'durationofcommutation',
            'commutedpersentage', 'commufactorforothers', 'minpension', 'retgradtuitydivby',
            'deathgratutiydivby', 'familypensionupto', 'familypensionuptoperiod',
            'familypensionafterperiod', 'familypensionuptodeathinjob', 'QSforminimumdcrg',
            'QSforfullpension', 'QSforminimumpension', 'QSforminimumpensionhandicapped',
            'minimumfamilypension', 'maxfamilypension', 'maxPensionAmt', 'maxnormfamilypension',
        ]
        vals = [safe_float(data.get(c), 0.0, 0.0) for c in cols]
        if DB.fetch_scalar("SELECT COUNT(*) FROM PEN_Config"):
            set_clause = ', '.join(f"{c}=?" for c in cols)
            DB.execute(f"UPDATE PEN_Config SET {set_clause}, fk_updUserID=?, fk_updDateID=?", vals + [uid, did])
        else:
            col_list = ', '.join(cols) + ', fk_insUserID, fk_updUserID, fk_insDateID, fk_updDateID'
            ph = ', '.join(['?'] * (len(cols) + 4))
            DB.execute(f"INSERT INTO PEN_Config ({col_list}) VALUES ({ph})", vals + [uid, uid, did, did])
        return True, 'Pension Configuration updated successfully.'

    @staticmethod
    def get_pen_emp_details_paginated(page=1, per_page=10, q='', dept_id='', desg_id=''):
        offset = max(0, (page - 1) * per_page)
        where, p = "WHERE 1=1", []
        if q:
            where += " AND (E.manualempcode LIKE ? OR E.empname LIKE ? OR E.pk_penemployeeid LIKE ?)"
            p.extend([f"%{q}%", f"%{q}%", f"%{q}%"])
        if dept_id: where += " AND E.fk_deptid = ?"; p.append(dept_id)
        if desg_id: where += " AND E.fk_desgid = ?"; p.append(desg_id)
        total = DB.fetch_scalar(f"SELECT COUNT(*) FROM Pen_Emp_Details E {where}", p) or 0
        rows = DB.fetch_all(f"""
            SELECT E.pk_penemployeeid AS id, ISNULL(E.manualempcode, E.pk_penemployeeid) AS emp_code,
                   ISNULL(E.empname, '') AS emp_name, ISNULL(E.fathername, '') AS father_name,
                   ISNULL(E.panno, '') AS panno, ISNULL(E.email, '') AS email,
                   ISNULL(E.gender, 'M') AS gender, ISNULL(E.fk_ddoid, '') AS ddo_id,
                   ISNULL(E.fk_deptid, '') AS dept_id, ISNULL(E.fk_desgid, '') AS desg_id,
                   ISNULL(DP.description, '-') AS dept_name, ISNULL(DS.designation, '-') AS desg_name,
                   CONVERT(VARCHAR(10), E.dateofbirth, 103) AS dob,
                   CONVERT(VARCHAR(10), E.dateofappointment, 103) AS doa,
                   CONVERT(VARCHAR(10), E.dateofretirement, 103) AS dor,
                   ISNULL(E.remarks, '') AS remarks
            FROM Pen_Emp_Details E
            LEFT JOIN Department_Mst DP ON E.fk_deptid = DP.pk_deptid
            LEFT JOIN SAL_Designation_Mst DS ON E.fk_desgid = DS.pk_desgid
            {where} ORDER BY E.pk_penemployeeid DESC
            OFFSET {offset} ROWS FETCH NEXT {per_page} ROWS ONLY
        """, p)
        return rows, int(total)

    @staticmethod
    def save_pen_emp_detail(data, user_id):
        pk = safe_str(data.get('pk_id'), 15)
        name = safe_str(data.get('emp_name'), 255)
        if not name:
            return False, 'Employee Name is required.'
        uid, did = PensionModel._audit_ids(user_id)
        code = safe_str(data.get('emp_code'), 50)
        fname = safe_str(data.get('father_name'), 255)
        ddo = safe_str(data.get('ddo_id'), 15) or None
        dept = safe_str(data.get('dept_id'), 15) or None
        desg = safe_str(data.get('desg_id'), 15) or None
        dob = safe_date_iso(data.get('dob'))
        doa = safe_date_iso(data.get('doa'))
        dor = safe_date_iso(data.get('dor'))
        gender = (safe_str(data.get('gender'), 1) or 'M').upper()
        panno = safe_str(data.get('panno'), 25)
        email = safe_str(data.get('email'), 100)
        rem = safe_str(data.get('remarks'), 255)
        if pk:
            DB.execute("""
                UPDATE Pen_Emp_Details SET manualempcode=?, empname=?, fathername=?, fk_ddoid=?, fk_deptid=?,
                       fk_desgid=?, dateofbirth=?, dateofappointment=?, dateofretirement=?, gender=?,
                       panno=?, email=?, remarks=?, fk_updUserID=?, fk_updDateID=?
                WHERE pk_penemployeeid=?
            """, [code, name, fname, ddo, dept, desg, dob, doa, dor, gender, panno, email, rem, uid, did, pk])
            return True, 'Pension Master record updated successfully.'
        new_id = f"PE-{datetime.now().strftime('%m%d%H%M%S')}"[:15]
        DB.execute("""
            INSERT INTO Pen_Emp_Details
                (pk_penemployeeid, manualempcode, empname, fathername, fk_ddoid, fk_deptid, fk_desgid,
                 employeeleftstatus, leftreason, transferstatus, dateofbirth, dateofappointment, dateofretirement,
                 gender, panno, email, remarks, fk_insUserID, fk_updUserID, fk_insDateID, fk_updDateID)
            VALUES (?, ?, ?, ?, ?, ?, ?, 'R', 'R', 0, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """, [new_id, code or new_id, name, fname, ddo, dept, desg, dob, doa, dor, gender, panno, email, rem, uid, uid, did, did])
        return True, f'Pension Master record saved ({new_id}).'

    @staticmethod
    def delete_pen_emp_detail(pk_id):
        return DB.execute("DELETE FROM Pen_Emp_Details WHERE pk_penemployeeid = ?", [safe_str(pk_id, 15)])

    @staticmethod
    def get_pension_employees_paginated(page=1, per_page=10, q='', dept_id='', desg_id=''):
        offset = max(0, (page - 1) * per_page)
        where, p = "WHERE 1=1", []
        if q:
            where += " AND (E.manualempcode LIKE ? OR E.empname LIKE ? OR E.pk_penempid LIKE ? OR E.pension_order_no LIKE ?)"
            p.extend([f"%{q}%", f"%{q}%", f"%{q}%", f"%{q}%"])
        if dept_id: where += " AND E.fk_deptid = ?"; p.append(dept_id)
        if desg_id: where += " AND E.fk_desgid = ?"; p.append(desg_id)
        total = DB.fetch_scalar(f"SELECT COUNT(*) FROM PEN_Employee_Mst E {where}", p) or 0
        rows = DB.fetch_all(f"""
            SELECT E.pk_penempid AS id, ISNULL(E.manualempcode, E.pk_penempid) AS emp_code,
                   ISNULL(E.empname, '') AS emp_name, ISNULL(E.fathername, '') AS father_name,
                   ISNULL(E.pension_order_no, '') AS ppo_no,
                   ISNULL(DS.designation, '-') AS desg_name, ISNULL(DP.description, '-') AS dept_name,
                   E.fk_ddoid AS ddo_id, E.fk_deptid AS dept_id, E.fk_desgid AS desg_id,
                   E.fk_gradeid AS grade_id, E.fk_bankid AS bank_id, ISNULL(E.bankacno, '') AS bank_acno,
                   ISNULL(E.pensiontype, 'M') AS pen_type,
                   CASE E.pensiontype WHEN 'F' THEN 'Family Pension' WHEN 'S' THEN 'Superannuation' ELSE 'Monthly Pension' END AS pen_type_lbl,
                   CONVERT(VARCHAR(10), E.dateofbirth, 103) AS dob,
                   CONVERT(VARCHAR(10), E.dateofjoining, 103) AS doj,
                   CONVERT(VARCHAR(10), E.dateofretirement, 103) AS dor,
                   ISNULL(E.Qualifyingserviceyy, 0) AS qs_yy, ISNULL(E.Qualifyingservicemm, 0) AS qs_mm,
                   ISNULL(E.paylastdraw, 0) AS pay_last, ISNULL(E.avgemoluments, 0) AS avg_emol,
                   ISNULL(E.pension, 0) AS basic_pension, ISNULL(E.commutedamt, 0) AS commuted_amt,
                   ISNULL(E.monthlycommutedamt, 0) AS mon_commuted, ISNULL(E.residualpension, 0) AS residual_pen,
                   ISNULL(E.familypension, 0) AS family_pen, ISNULL(E.gratuity, 0) AS gratuity,
                   ISNULL(E.stoppension, 0) AS stop_pension, ISNULL(E.remarks, '') AS remarks
            FROM PEN_Employee_Mst E
            LEFT JOIN Department_Mst DP ON E.fk_deptid = DP.pk_deptid
            LEFT JOIN SAL_Designation_Mst DS ON E.fk_desgid = DS.pk_desgid
            {where} ORDER BY E.pk_penempid DESC
            OFFSET {offset} ROWS FETCH NEXT {per_page} ROWS ONLY
        """, p)
        return rows, int(total)

    @staticmethod
    def save_pension_employee(data, user_id):
        pk = safe_str(data.get('pk_id'), 15)
        name = safe_str(data.get('emp_name'), 255)
        if not name:
            return False, 'Employee Name is required.'
        uid, did = PensionModel._audit_ids(user_id)
        code = safe_str(data.get('emp_code'), 50)
        fname = safe_str(data.get('father_name'), 255)
        ppo = safe_str(data.get('ppo_no'), 50)
        ddo = safe_str(data.get('ddo_id'), 15) or 'VC-37'
        dept = safe_str(data.get('dept_id'), 15) or None
        desg = safe_str(data.get('desg_id'), 15) or None
        grade = safe_str(data.get('grade_id'), 15) or (DB.fetch_scalar("SELECT TOP 1 pk_gradeid FROM SAL_Grade_Mst") or '1')
        bank = safe_str(data.get('bank_id'), 15) or None
        acno = safe_str(data.get('bank_acno'), 50)
        ptype = (safe_str(data.get('pen_type'), 1) or 'M').upper()
        pay_last = safe_float(data.get('pay_last'), 0.0, 0.0)
        avg_emol = safe_float(data.get('avg_emol'), pay_last, 0.0)
        basic_pen = safe_float(data.get('basic_pension'), round(pay_last * 0.5, 2), 0.0)
        comm_amt = safe_float(data.get('commuted_amt'), 0.0, 0.0)
        mon_comm = safe_float(data.get('mon_commuted'), 0.0, 0.0)
        res_pen = safe_float(data.get('residual_pen'), max(0.0, basic_pen - mon_comm), 0.0)
        fam_pen = safe_float(data.get('family_pen'), round(pay_last * 0.3, 2), 0.0)
        grat = safe_float(data.get('gratuity'), 0.0, 0.0)
        stop_p = 1 if data.get('stop_pension') else 0
        rem = safe_str(data.get('remarks'), 255)
        dob, doj, dor = safe_date_iso(data.get('dob')), safe_date_iso(data.get('doj')), safe_date_iso(data.get('dor'))
        qs_yy, qs_mm = safe_int(data.get('qs_yy'), 0), safe_int(data.get('qs_mm'), 0)
        if pk:
            DB.execute("""
                UPDATE PEN_Employee_Mst SET manualempcode=?, empname=?, fathername=?, pension_order_no=?,
                       fk_ddoid=?, fk_deptid=?, fk_desgid=?, fk_gradeid=?, fk_bankid=?, bankacno=?,
                       pensiontype=?, dateofbirth=?, dateofjoining=?, dateofretirement=?,
                       Qualifyingserviceyy=?, Qualifyingservicemm=?, paylastdraw=?, avgemoluments=?,
                       pension=?, commutedamt=?, monthlycommutedamt=?, residualpension=?, familypension=?,
                       gratuity=?, stoppension=?, remarks=?, fk_updUserID=?, fk_updDateID=?
                WHERE pk_penempid=?
            """, [code, name, fname, ppo, ddo, dept, desg, grade, bank, acno, ptype, dob, doj, dor,
                  qs_yy, qs_mm, pay_last, avg_emol, basic_pen, comm_amt, mon_comm, res_pen, fam_pen,
                  grat, stop_p, rem, uid, did, pk])
            return True, 'Pension Employee updated successfully.'
        new_id = f"PN-{datetime.now().strftime('%m%d%H%M%S')}"[:15]
        DB.execute("""
            INSERT INTO PEN_Employee_Mst
                (pk_penempid, manualempcode, empname, fathername, dated, pension_order_no, leftstatus,
                 fk_ddoid, fk_locid, fk_deptid, fk_desgid, fk_gradeid, gender, pensiontype, paymode,
                 fk_bankid, bankacno, dateofbirth, dateofjoining, dateofretirement,
                 Qualifyingserviceyy, Qualifyingservicemm, Qualifyingservicedays,
                 NonQualifyingserviceyy, NonQualifyingservicemm, NonQualifyingservicedays,
                 paylastdraw, commutedpersentage, avgemoluments, pension, commutedamt, monthlycommutedamt,
                 residualpension, familypension, gratuity, DthGratuty, lessAmtfromGratuity,
                 stoppension, empstatus, IT, CsurCharge, OtherSCharge, ECessCharge, OtherDeduction,
                 remarks, fk_insUserID, fk_updUserID, fk_insDateID, fk_updDateID)
            VALUES (?, ?, ?, ?, GETDATE(), ?, 'R', ?, 'CO-1', ?, ?, ?, 'M', ?, 'B', ?, ?, ?, ?, ?,
                    ?, ?, 0, 0, 0, 0, ?, 40, ?, ?, ?, ?, ?, ?, ?, 0, 0, ?, 'A', 0, 0, 0, 0, 0, ?, ?, ?, ?, ?)
        """, [new_id, code or new_id, name, fname, ppo, ddo, dept, desg, grade, ptype, bank, acno,
              dob, doj, dor, qs_yy, qs_mm, pay_last, avg_emol, basic_pen, comm_amt, mon_comm, res_pen,
              fam_pen, grat, stop_p, rem, uid, uid, did, did])
        return True, f'Pension Employee created ({new_id}).'

    @staticmethod
    def delete_pension_employee(pk_id):
        pid = safe_str(pk_id, 15)
        DB.execute("DELETE FROM PEN_EmployeeHead_Details WHERE fk_penempid = ?", [pid])
        return DB.execute("DELETE FROM PEN_Employee_Mst WHERE pk_penempid = ?", [pid])

    @staticmethod
    def save_formula(data, user_id):
        pk = safe_str(data.get('pk_id'), 15)
        desc = safe_str(data.get('name'), 100)
        form = safe_str(data.get('formula'), 255)
        ord_v = safe_int(data.get('order_level'), 1)
        if not (desc and form):
            return False, 'Description and Formula are required.'
        uid, did = PensionModel._audit_ids(user_id)
        if pk:
            DB.execute("UPDATE PEN_Formula_Mst SET formula_desc=?, formula=?, orderlevel=?, fk_updUserID=?, fk_updDateID=? WHERE pk_formulaid=?",
                       [desc, form, ord_v, uid, did, pk])
            return True, 'Pension Formula updated successfully.'
        new_id = f"PF-{datetime.now().strftime('%m%d%H%M%S')}"[:15]
        DB.execute("INSERT INTO PEN_Formula_Mst (pk_formulaid, formula_desc, formula, orderlevel, fk_insUserID, fk_updUserID, fk_insDateID, fk_updDateID) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                   [new_id, desc, form, ord_v, uid, uid, did, did])
        return True, 'Pension Formula saved successfully.'

    @staticmethod
    def delete_formula(pk_id):
        return DB.execute("DELETE FROM PEN_Formula_Mst WHERE pk_formulaid = ?", [safe_str(pk_id, 15)])

    @staticmethod
    def save_head(data, user_id):
        pk = safe_int(data.get('pk_id'), 0)
        desc = safe_str(data.get('name'), 100)
        short = safe_str(data.get('short_name'), 25) or desc[:25]
        code = safe_str(data.get('code'), 25)
        ht = (safe_str(data.get('head_type'), 1) or 'E').upper()
        fc = (safe_str(data.get('fix_code'), 1) or 'O').upper()
        amt = safe_float(data.get('amount'), 0.0, 0.0)
        fid = safe_str(data.get('formula_id'), 15) or None
        dord = safe_int(data.get('display_order'), 1)
        olvl = safe_int(data.get('order_level'), 1)
        pog = 1 if data.get('part_of_gross') else 0
        rem = safe_str(data.get('remarks'), 255)
        if not desc:
            return False, 'Head Name is required.'
        uid, did = PensionModel._audit_ids(user_id)
        if pk:
            DB.execute("""
                UPDATE PEN_Head_Mst SET description=?, shortdesc=?, code=?, headtype=?, fixcode=?, amount=?,
                       fk_formulaid=?, displayorder=?, orderlevel=?, partofgross=?, remarks=?, fk_updUserID=?, fk_updDateID=?
                WHERE pk_headid=?
            """, [desc, short, code, ht, fc, amt, fid, dord, olvl, pog, rem, uid, did, pk])
            return True, 'Pension Head updated successfully.'
        DB.execute("""
            INSERT INTO PEN_Head_Mst
                (description, shortdesc, code, headtype, fixcode, amount, fk_formulaid, displayorder,
                 partofgross, orderlevel, remarks, fk_insUserID, fk_updUserID, fk_insDateID, fk_updDateID)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """, [desc, short, code, ht, fc, amt, fid, dord, pog, olvl, rem, uid, uid, did, did])
        return True, 'Pension Head saved successfully.'

    @staticmethod
    def delete_head(pk_id):
        return DB.execute("DELETE FROM PEN_Head_Mst WHERE pk_headid = ?", [safe_int(pk_id, 0)])

    @staticmethod
    def get_da_rates():
        return DB.fetch_all("""
            SELECT Pk_darate AS id, LTRIM(RTRIM(ISNULL(PayCondition, ''))) AS pay_cond,
                   CASE LTRIM(RTRIM(ISNULL(PayCondition, '')))
                        WHEN '1' THEN 'Sixth Pay Scale'
                        WHEN '6' THEN 'Seventh Pay Scale'
                        WHEN '7' THEN 'Seventh Pay Scale'
                        ELSE ISNULL(PayCondition, '')
                   END AS pay_label,
                   ISNULL(Darate, 0) AS da_rate
            FROM PEN_DA_Rate ORDER BY Pk_darate ASC
        """)

    @staticmethod
    def save_da_rate(data):
        pk = safe_int(data.get('pk_id'), 0)
        pc = safe_str(data.get('pay_cond'), 2)
        rate = safe_float(data.get('da_rate'), -1.0)
        if not pc or rate < 0:
            return False, 'Pay Scale and valid DA Rate are required.'
        if pk:
            DB.execute("UPDATE PEN_DA_Rate SET PayCondition=?, Darate=? WHERE Pk_darate=?", [pc, rate, pk])
            return True, 'Gratuity DA Rate updated successfully.'
        DB.execute("INSERT INTO PEN_DA_Rate (PayCondition, Darate) VALUES (?, ?)", [pc, rate])
        return True, 'Gratuity DA Rate saved successfully.'

    @staticmethod
    def delete_da_rate(pk_id):
        return DB.execute("DELETE FROM PEN_DA_Rate WHERE Pk_darate = ?", [safe_int(pk_id, 0)])

    @staticmethod
    def get_prev_qual_service():
        return DB.fetch_all("""
            SELECT P.pk_qualdetailid AS id, P.fk_penemployeeid AS emp_id,
                   COALESCE(
                       NULLIF(LTRIM(RTRIM(ISNULL(E.empname, ''))), ''),
                       NULLIF(LTRIM(RTRIM(ISNULL(PE.empname, ''))), ''),
                       NULLIF(LTRIM(RTRIM(ISNULL(SE.empname, ''))), ''),
                       NULLIF(LTRIM(RTRIM(ISNULL(PR.empname, ''))), ''),
                       P.fk_penemployeeid
                   ) AS emp_name,
                   ISNULL(P.universityname, '') AS univ_name,
                   CONVERT(VARCHAR(10), P.fromdate, 103) AS from_dt,
                   CONVERT(VARCHAR(10), P.todate, 103) AS to_dt,
                   ISNULL(P.qualserviceyears, 0) AS yy, ISNULL(P.qualservicemonths, 0) AS mm,
                   ISNULL(P.qualservicedays, 0) AS dd
            FROM Pen_PrevQualServ_Dtl P
            LEFT JOIN PEN_Employee_Mst E ON P.fk_penemployeeid = E.pk_penempid
            LEFT JOIN Pen_Emp_Details PE ON P.fk_penemployeeid = PE.pk_penemployeeid
            LEFT JOIN SAL_Employee_Mst SE ON P.fk_penemployeeid = SE.pk_empid
            LEFT JOIN PEN_PRANForm_Mst PR ON P.fk_penemployeeid = PR.fk_empid
            ORDER BY P.pk_qualdetailid DESC
        """)

    @staticmethod
    def save_prev_qual_service(data):
        pk = safe_int(data.get('pk_id'), 0)
        eid = safe_str(data.get('emp_id'), 15)
        univ = safe_str(data.get('univ_name'), 225)
        fdt, tdt = safe_date_iso(data.get('from_dt')), safe_date_iso(data.get('to_dt'))
        yy, mm, dd = safe_int(data.get('yy'), 0), safe_int(data.get('mm'), 0), safe_int(data.get('dd'), 0)
        if not (eid and univ):
            return False, 'Employee and University Name are required.'
        if pk:
            DB.execute("UPDATE Pen_PrevQualServ_Dtl SET fk_penemployeeid=?, universityname=?, fromdate=?, todate=?, qualserviceyears=?, qualservicemonths=?, qualservicedays=? WHERE pk_qualdetailid=?",
                       [eid, univ, fdt, tdt, yy, mm, dd, pk])
            return True, 'Previous Qualifying Service updated.'
        DB.execute("INSERT INTO Pen_PrevQualServ_Dtl (fk_penemployeeid, universityname, fromdate, todate, qualserviceyears, qualservicemonths, qualservicedays, roundserviceyears, roundservicemonths, rounddays) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                   [eid, univ, fdt, tdt, yy, mm, dd, yy, mm, dd])
        return True, 'Previous Qualifying Service saved.'

    @staticmethod
    def delete_prev_qual_service(pk_id):
        return DB.execute("DELETE FROM Pen_PrevQualServ_Dtl WHERE pk_qualdetailid = ?", [safe_int(pk_id, 0)])

    @staticmethod
    def get_family_pensioners():
        return DB.fetch_all("""
            SELECT F.pk_familyappid AS id, F.fk_empid AS emp_id,
                   COALESCE(
                       NULLIF(LTRIM(RTRIM(ISNULL(E.manualempcode, ''))), ''),
                       NULLIF(LTRIM(RTRIM(ISNULL(PE.manualempcode, ''))), ''),
                       NULLIF(LTRIM(RTRIM(ISNULL(SE.empcode, ''))), ''),
                       NULLIF(LTRIM(RTRIM(ISNULL(PR.manualcode, ''))), ''),
                       F.fk_empid
                   ) AS emp_code,
                   COALESCE(
                       NULLIF(LTRIM(RTRIM(ISNULL(E.empname, ''))), ''),
                       NULLIF(LTRIM(RTRIM(ISNULL(PE.empname, ''))), ''),
                       NULLIF(LTRIM(RTRIM(ISNULL(SE.empname, ''))), ''),
                       NULLIF(LTRIM(RTRIM(ISNULL(PR.empname, ''))), ''),
                       F.fk_empid
                   ) AS emp_name,
                   ISNULL(F.applicantName, '') AS applicant_name,
                   ISNULL(F.applicantAddress, '') AS address,
                   ISNULL(F.pension_amt, 0) AS pension_amt,
                   CONVERT(VARCHAR(10), F.deathDate, 103) AS death_dt,
                   COALESCE(DP.description, DP2.description, '-') AS dept_name,
                   COALESCE(DS.designation, DS2.designation, DS3.designation, '-') AS desg_name
            FROM PEN_FamilyPensioner_Details F
            LEFT JOIN PEN_Employee_Mst E ON F.fk_empid = E.pk_penempid
            LEFT JOIN Pen_Emp_Details PE ON F.fk_empid = PE.pk_penemployeeid
            LEFT JOIN SAL_Employee_Mst SE ON F.fk_empid = SE.pk_empid
            LEFT JOIN PEN_PRANForm_Mst PR ON F.fk_empid = PR.fk_empid
            LEFT JOIN Department_Mst DP ON F.fk_deptid = DP.pk_deptid
            LEFT JOIN Department_Mst DP2 ON COALESCE(E.fk_deptid, PE.fk_deptid, SE.fk_deptid) = DP2.pk_deptid
            LEFT JOIN SAL_Designation_Mst DS ON E.fk_desgid = DS.pk_desgid
            LEFT JOIN SAL_Designation_Mst DS2 ON PE.fk_desgid = DS2.pk_desgid
            LEFT JOIN SAL_Designation_Mst DS3 ON SE.fk_desgid = DS3.pk_desgid
            ORDER BY F.pk_familyappid DESC
        """)

    @staticmethod
    def get_doc_categories():
        return DB.fetch_all("""
            SELECT pk_doccatid AS id, LTRIM(RTRIM(ISNULL(description, ''))) AS name
            FROM SAL_EmployeeDocumentCategory_Mst
            WHERE ISNULL(isactive, 1) = 1
            ORDER BY pk_doccatid ASC
        """)

    @staticmethod
    def get_emp_documents(emp_id=''):
        where, p = "WHERE 1=1", []
        if emp_id:
            where += " AND D.fk_penempid = ?"
            p.append(emp_id)
        return DB.fetch_all(f"""
            SELECT D.pk_pendocid AS id, D.fk_penempid AS emp_id,
                   COALESCE(
                       NULLIF(LTRIM(RTRIM(ISNULL(E.empname, ''))), ''),
                       NULLIF(LTRIM(RTRIM(ISNULL(PE.empname, ''))), ''),
                       NULLIF(LTRIM(RTRIM(ISNULL(SE.empname, ''))), ''),
                       NULLIF(LTRIM(RTRIM(ISNULL(PR.empname, ''))), ''),
                       D.fk_penempid
                   ) AS emp_name,
                   COALESCE(
                       NULLIF(LTRIM(RTRIM(ISNULL(DC.description, ''))), ''),
                       CAST(D.fk_doccatid AS VARCHAR(20))
                   ) AS doc_cat,
                   ISNULL(D.filename, '') AS filename,
                   CONVERT(VARCHAR(10), D.dated, 103) AS dt, ISNULL(D.isactive, 1) AS active
            FROM PEN_EmployeeDocument_Details D
            LEFT JOIN PEN_Employee_Mst E ON D.fk_penempid = E.pk_penempid
            LEFT JOIN Pen_Emp_Details PE ON D.fk_penempid = PE.pk_penemployeeid
            LEFT JOIN SAL_Employee_Mst SE ON D.fk_penempid = SE.pk_empid
            LEFT JOIN PEN_PRANForm_Mst PR ON D.fk_penempid = PR.fk_empid
            LEFT JOIN SAL_EmployeeDocumentCategory_Mst DC ON D.fk_doccatid = DC.pk_doccatid
            {where} ORDER BY D.pk_pendocid DESC
        """, p)

    # ------------------------------------------------------------------
    # TRANSACTIONS & REPORTS QUERIES (ALL 11 TXNS + 8 REPORTS)
    # ------------------------------------------------------------------
    @staticmethod
    def get_processed_pensions(filters, page=1, per_page=15):
        offset = max(0, (page - 1) * per_page)
        where, p = "WHERE 1=1", []
        if safe_int(filters.get('month'), 0): where += " AND P.fk_monthId = ?"; p.append(safe_int(filters['month']))
        if safe_int(filters.get('year'), 0): where += " AND P.fk_yearId = ?"; p.append(safe_int(filters['year']))
        if filters.get('dept_id'): where += " AND E.fk_deptid = ?"; p.append(filters['dept_id'])
        if filters.get('desg_id'): where += " AND E.fk_desgid = ?"; p.append(filters['desg_id'])
        if filters.get('ddo_id'): where += " AND E.fk_ddoid = ?"; p.append(filters['ddo_id'])
        if filters.get('bank_id'): where += " AND P.fk_bankid = ?"; p.append(filters['bank_id'])
        if filters.get('pay_mode') and filters['pay_mode'] != 'All':
            pm = filters['pay_mode'][0].upper()
            where += " AND UPPER(ISNULL(P.paymode,'')) = ?"; p.append(pm)
        if filters.get('q'):
            where += " AND (E.empname LIKE ? OR E.manualempcode LIKE ?)"
            p.extend([f"%{filters['q']}%", f"%{filters['q']}%"])

        total = DB.fetch_scalar(f"SELECT COUNT(*) FROM PEN_Pension_Mst P LEFT JOIN PEN_Employee_Mst E ON P.fk_penempid = E.pk_penempid {where}", p) or 0
        rows = DB.fetch_all(f"""
            SELECT P.pk_penid AS id, P.fk_penempid AS emp_id,
                   ISNULL(E.manualempcode, P.fk_penempid) AS emp_code,
                   ISNULL(E.empname, '-') AS emp_name,
                   ISNULL(DS.designation, '-') AS desg_name,
                   ISNULL(DP.description, '-') AS dept_name,
                   P.fk_monthId AS mn, P.fk_yearId AS yr,
                   ISNULL(B.bankname, '-') AS bank_name, ISNULL(P.bankacno, '') AS bank_acno,
                   ISNULL(P.Gross, 0) AS gross, ISNULL(P.IT, 0) AS it_amt,
                   ISNULL(P.OtherDeduction, 0) AS other_ded,
                   ISNULL(P.TotalDeductions, 0) AS tot_ded,
                   ISNULL(P.NetPay, 0) AS net_pay,
                   ISNULL(P.billno, '') AS bill_no, ISNULL(P.locked, 0) AS locked
            FROM PEN_Pension_Mst P
            LEFT JOIN PEN_Employee_Mst E ON P.fk_penempid = E.pk_penempid
            LEFT JOIN Department_Mst DP ON E.fk_deptid = DP.pk_deptid
            LEFT JOIN SAL_Designation_Mst DS ON E.fk_desgid = DS.pk_desgid
            LEFT JOIN PEN_Bank_Mst B ON P.fk_bankid = B.pk_bankid
            {where} ORDER BY P.fk_yearId DESC, P.fk_monthId DESC, E.empname ASC
            OFFSET {offset} ROWS FETCH NEXT {per_page} ROWS ONLY
        """, p)
        return rows, int(total)

    @staticmethod
    def get_pension_revisions(page=1, per_page=15):
        offset = max(0, (page - 1) * per_page)
        total = DB.fetch_scalar("SELECT COUNT(*) FROM Pen_EmpPromotion_detail") or 0
        rows = DB.fetch_all(f"""
            SELECT pk_penpromid AS id, ISNULL(promotioncode, '') AS code, fk_penempid AS emp_id,
                   ISNULL(empname, '') AS emp_name, CONVERT(VARCHAR(10), dated, 103) AS dt,
                   fk_monthId AS mn, fk_yearId AS yr,
                   ISNULL(pension, 0) AS old_pen, ISNULL(newpension, 0) AS new_pen,
                   ISNULL(gratuity, 0) AS old_grat, ISNULL(newgratuity, 0) AS new_grat,
                   ISNULL(remarks, '') AS remarks
            FROM Pen_EmpPromotion_detail ORDER BY dated DESC, pk_penpromid DESC
            OFFSET {offset} ROWS FETCH NEXT {per_page} ROWS ONLY
        """)
        return rows, int(total)

    @staticmethod
    def get_pension_requests(approved=False, approver_uid=None, limit=50):
        status_code = 'A' if approved else 'P'
        where = [
            "NULLIF(LTRIM(RTRIM(ISNULL(P.Fk_ReqPenId, ''))), '') IS NOT NULL",
            "UPPER(LTRIM(RTRIM(ISNULL(P.Reqstatus, 'P')))) = ?",
        ]
        params = [status_code]
        if approver_uid:
            where.append("P.fk_approverid = ?")
            params.append(str(approver_uid))
        w_sql = " AND ".join(where)
        return DB.fetch_all(f"""
            SELECT TOP {int(limit)}
                   P.Pk_PenSetid AS id,
                   COALESCE(
                       NULLIF(LTRIM(RTRIM(ISNULL(R.Emp_Code, ''))), ''),
                       NULLIF(LTRIM(RTRIM(ISNULL(D.EmployeeCode, ''))), ''),
                       R.fk_empid,
                       P.Fk_id
                   ) AS emp_code,
                   COALESCE(
                       NULLIF(LTRIM(RTRIM(ISNULL(R.Name, ''))), ''),
                       NULLIF(LTRIM(RTRIM(ISNULL(D.EmployeeName, ''))), ''),
                       '-'
                   ) AS emp_name,
                   COALESCE(
                       NULLIF(LTRIM(RTRIM(ISNULL(DS.designation, ''))), ''),
                       NULLIF(LTRIM(RTRIM(ISNULL(R.Designation, ''))), ''),
                       '-'
                   ) AS desg_name,
                   ISNULL(DP.description, '-') AS dept_name,
                   CONVERT(VARCHAR(10), D.dateofbirth, 103) AS dob,
                   CONVERT(VARCHAR(10), D.dateofjoining, 103) AS doj,
                   CONVERT(VARCHAR(10), D.dateofretirement, 103) AS dor,
                   CASE
                       WHEN NULLIF(LTRIM(RTRIM(ISNULL(SE.empname, ''))), '') IS NOT NULL
                            THEN LTRIM(RTRIM(SE.empname)) + CASE WHEN NULLIF(LTRIM(RTRIM(ISNULL(SU.loginname, ''))), '') IS NOT NULL THEN ', ' + LTRIM(RTRIM(SU.loginname)) ELSE '' END
                       ELSE COALESCE(NULLIF(LTRIM(RTRIM(ISNULL(SU.loginname, ''))), ''), NULLIF(LTRIM(RTRIM(ISNULL(P.SendBy_empid, ''))), ''), '-')
                   END AS send_by,
                   UPPER(LTRIM(RTRIM(ISNULL(D.billtype, 'P')))) AS bill_type,
                   ISNULL(P.Reqstatus, 'P') AS status_txt
            FROM Pen_Pension_Response_Dtls P
            LEFT JOIN Pen_Pension_Request_Dtls D ON P.Fk_ReqPenId = D.Pk_ReqPenId
            LEFT JOIN Pen_Pension_Request_Mst R ON COALESCE(NULLIF(LTRIM(RTRIM(ISNULL(D.Fk_Id, ''))), ''), P.Fk_id) = R.Pk_id
            LEFT JOIN Department_Mst DP ON D.fk_deptId = DP.pk_deptid
            LEFT JOIN SAL_Designation_Mst DS ON D.fk_desgId = DS.pk_desgid
            LEFT JOIN UM_Users_Mst SU ON P.SendBy_empid = SU.pk_userId
            LEFT JOIN SAL_Employee_Mst SE ON SU.fk_empId = SE.pk_empid
            WHERE {w_sql}
            ORDER BY P.ReqDate DESC, P.Pk_PenSetid DESC
        """, params)

    @staticmethod
    def get_gratuity_approval_cycle(emp_code='', bill_type=''):
        where, p = "WHERE 1=1", []
        if emp_code:
            where += " AND (R.Emp_Code = ? OR R.fk_empid = ?)"
            p.extend([emp_code, emp_code])
        if bill_type:
            where += " AND UPPER(ISNULL(D.billtype,'')) = ?"
            p.append('G' if 'GRAT' in bill_type.upper() else 'P')
        return DB.fetch_all(f"""
            SELECT TOP 100 P.Pk_PenSetid AS id, ISNULL(R.Emp_Code, P.Fk_id) AS emp_code,
                   ISNULL(R.Name, '') AS emp_name, ISNULL(P.SendBy_empid, '') AS send_by,
                   ISNULL(P.fk_approverid, '') AS approver_id, ISNULL(P.approvelevel, 0) AS lvl,
                   ISNULL(P.Reqstatus, 'P') AS status_txt, ISNULL(P.appcomments, '') AS comments,
                   CONVERT(VARCHAR(10), P.ReqDate, 103) AS req_dt,
                   CONVERT(VARCHAR(10), P.RespDate, 103) AS resp_dt,
                   ISNULL(P.FinalApprove, 0) AS final_app
            FROM Pen_Pension_Response_Dtls P
            LEFT JOIN Pen_Pension_Request_Mst R ON P.Fk_id = R.Pk_id
            LEFT JOIN Pen_Pension_Request_Dtls D ON D.Fk_Id = R.Pk_id
            {where} ORDER BY P.Pk_PenSetid DESC
        """, p)

    @staticmethod
    def get_report_data(slug, filters):
        rows, _ = PensionModel.get_processed_pensions(filters, page=1, per_page=300)
        if slug == 'pension_bank_list':
            headers = ['S.No.', 'Emp Code', 'Pensioner Name', 'Designation', 'Bank Name', 'Account No.', 'Net Payable (Rs.)']
            data = [[i+1, r['emp_code'], r['emp_name'], r['desg_name'], r['bank_name'], r['bank_acno'], f"{float(r['net_pay'] or 0):,.2f}"] for i, r in enumerate(rows)]
            return headers, data
        if slug == 'pension_summary':
            headers = ['S.No.', 'Emp Code', 'Pensioner Name', 'Department', 'Month/Year', 'Gross (Rs.)', 'Deductions (Rs.)', 'Net Pay (Rs.)']
            data = [[i+1, r['emp_code'], r['emp_name'], r['dept_name'], f"{r['mn']}/{r['yr']}", f"{float(r['gross'] or 0):,.2f}", f"{float(r['tot_ded'] or 0):,.2f}", f"{float(r['net_pay'] or 0):,.2f}"] for i, r in enumerate(rows)]
            return headers, data
        if slug == 'gratuity_approval_cycle':
            cy = PensionModel.get_gratuity_approval_cycle(filters.get('emp_code', ''), filters.get('bill_type', ''))
            headers = ['S.No.', 'Emp Code', 'Employee Name', 'Level', 'Sent By', 'Approver', 'Req Date', 'Resp Date', 'Status', 'Remarks']
            data = [[i+1, r['emp_code'], r['emp_name'], r['lvl'], r['send_by'], r['approver_id'], r['req_dt'] or '-', r['resp_dt'] or '-', r['status_txt'], r['comments']] for i, r in enumerate(cy)]
            return headers, data
        headers = ['S.No.', 'Emp Code', 'Pensioner Name', 'Designation', 'Department', 'Month/Year', 'Gross (Rs.)', 'IT (Rs.)', 'Deductions (Rs.)', 'Net Pay (Rs.)']
        data = [[i+1, r['emp_code'], r['emp_name'], r['desg_name'], r['dept_name'], f"{r['mn']}/{r['yr']}", f"{float(r['gross'] or 0):,.2f}", f"{float(r['it_amt'] or 0):,.2f}", f"{float(r['tot_ded'] or 0):,.2f}", f"{float(r['net_pay'] or 0):,.2f}"] for i, r in enumerate(rows)]
        return headers, data
