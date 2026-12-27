from datetime import datetime
from app.db import DB
from app.security import safe_date_iso, safe_float, safe_int, safe_str


FIX_CODE_MAP = {
    'O': 'Original Pension Head',
    'M': 'Monthly Pension Head',
    'F': 'Family Pension Head',
    'A': 'Association',
    'D': 'DA / Relief Head',
    'C': 'Commutation Head',
    'X': 'Other Pension Head',
}

SORT_BY_SQL = {
    'emp_code': 'E.manualempcode ASC',
    'Employee Code': 'E.manualempcode ASC',
    'Employee Code(M)': 'E.manualempcode ASC',
    'emp_name': 'E.empname ASC',
    'Employee Name': 'E.empname ASC',
    'dept': 'DP.description ASC, E.empname ASC',
    'Department': 'DP.description ASC, E.empname ASC',
    'desg': 'DS.designation ASC, E.empname ASC',
    'Designation': 'DS.designation ASC, E.empname ASC',
    'ppo_no': 'E.pension_order_no ASC, E.empname ASC',
    'PPO No.': 'E.pension_order_no ASC, E.empname ASC',
    'bank': 'B.bankname ASC, E.empname ASC',
    'Bank': 'B.bankname ASC, E.empname ASC',
    'grade': 'E.fk_gradeid ASC, E.empname ASC',
    'Grade': 'E.fk_gradeid ASC, E.empname ASC',
}


class PensionModel:
    """SQL Server data access layer for Pension Management (Module 76 — all 32 live pages)."""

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
                       CAST(YEAR(FY.date1) AS VARCHAR(4)) + '-' + CAST(YEAR(FY.date2) AS VARCHAR(4)) AS name,
                       CONVERT(VARCHAR(11), FY.date1, 106) + ' - ' + CONVERT(VARCHAR(11), FY.date2, 106) AS full_label
                FROM Acct_User_Configuration C
                INNER JOIN SAL_Financial_Year FY ON C.finid = FY.pk_finid
                WHERE C.userid = ?
            """, [safe_str(user_id, 20)])
            if r:
                return r
        r = DB.fetch_one("""
            SELECT TOP 1 pk_finid AS id,
                   CAST(YEAR(date1) AS VARCHAR(4)) + '-' + CAST(YEAR(date2) AS VARCHAR(4)) AS name,
                   CONVERT(VARCHAR(11), date1, 106) + ' - ' + CONVERT(VARCHAR(11), date2, 106) AS full_label
            FROM SAL_Financial_Year WHERE active IN ('Y', '1') ORDER BY date1 DESC
        """)
        return r or {'id': 'CO-19', 'name': '2026-2027', 'full_label': '01 Apr 2026 - 31 Mar 2027'}

    @staticmethod
    def get_fin_years():
        return DB.fetch_all("""
            SELECT pk_finid AS id,
                   CAST(YEAR(date1) AS VARCHAR(4)) + '-' + CAST(YEAR(date2) AS VARCHAR(4)) AS name,
                   CONVERT(VARCHAR(11), date1, 106) + ' - ' + CONVERT(VARCHAR(11), date2, 106) AS full_label,
                   active
            FROM SAL_Financial_Year ORDER BY date1 DESC
        """)

    # ------------------------------------------------------------------
    # MASTER DROPDOWN LOOKUPS (LIVE BIT-BY-BIT)
    # ------------------------------------------------------------------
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
    def get_salutations():
        return DB.fetch_all("SELECT PK_Salutation_ID AS id, Salutation_Name AS name FROM SAL_Salutation_Mst ORDER BY PK_Salutation_ID")

    @staticmethod
    def get_categories():
        return DB.fetch_all("SELECT pk_catid AS id, category AS name FROM SAL_Category_Mst WHERE ISNULL(category,'')<>'' ORDER BY category")

    @staticmethod
    def get_religions():
        return DB.fetch_all("SELECT pk_religionid AS id, religiontype AS name FROM Religion_Mst WHERE ISNULL(religiontype,'')<>'' ORDER BY religiontype")

    @staticmethod
    def get_marital_statuses():
        return DB.fetch_all("SELECT PK_MS_ID AS id, Marital_Status AS name FROM GIS_Marital_Status_Mst ORDER BY PK_MS_ID")

    @staticmethod
    def get_relations():
        return DB.fetch_all("SELECT Pk_Relid AS id, Relation_name AS name FROM Relation_MST WHERE ISNULL(Relation_name,'')<>'' ORDER BY ISNULL(orderby, 999), Relation_name")

    @staticmethod
    def get_nature_types():
        return DB.fetch_all("SELECT pk_natureid AS id, nature AS name FROM SAL_Nature_Mst WHERE ISNULL(nature,'')<>'' ORDER BY nature")

    @staticmethod
    def get_disciplines():
        return DB.fetch_all("SELECT pk_disid AS id, discipline AS name FROM SAL_Discipline_Mst WHERE ISNULL(discipline,'')<>'' ORDER BY discipline")

    @staticmethod
    def get_schemes(fund_id=''):
        if fund_id:
            return DB.fetch_all("""
                SELECT pk_anc AS id, LTRIM(RTRIM(ISNULL(Headcode,''))) + ' - ' + LTRIM(RTRIM(ISNULL(HeadDescription,''))) AS name,
                       fk_fundid AS fund_id
                FROM Acct_HeadCode WHERE ISNULL(Active, 1) = 1 AND fk_fundid = ? ORDER BY Headcode
            """, [safe_str(fund_id, 15)])
        return DB.fetch_all("""
            SELECT pk_anc AS id, LTRIM(RTRIM(ISNULL(Headcode,''))) + ' - ' + LTRIM(RTRIM(ISNULL(HeadDescription,''))) AS name,
                   fk_fundid AS fund_id
            FROM Acct_HeadCode WHERE ISNULL(Active, 1) = 1 ORDER BY Headcode
        """)

    @staticmethod
    def get_states():
        return DB.fetch_all("SELECT pk_StateID AS id, LTRIM(RTRIM(Description)) AS name FROM Common_State_mst WHERE ISNULL(Description,'')<>'' ORDER BY Description")

    @staticmethod
    def get_send_to_employees():
        return DB.fetch_all("""
            SELECT pk_empid AS id,
                   LTRIM(RTRIM(ISNULL(empcode, pk_empid))) + ' - ' + LTRIM(RTRIM(ISNULL(empname, ''))) AS label,
                   LTRIM(RTRIM(ISNULL(empcode, ''))) AS emp_code, LTRIM(RTRIM(ISNULL(empname, ''))) AS emp_name
            FROM SAL_Employee_Mst
            WHERE ISNULL(empname, '') <> ''
            ORDER BY empname
        """)

    @staticmethod
    def get_approval_cycle_employees():
        return DB.fetch_all("""
            SELECT DISTINCT LTRIM(RTRIM(ISNULL(Emp_Code, fk_empid))) AS emp_code,
                   LTRIM(RTRIM(ISNULL(Emp_Code, fk_empid))) + CASE WHEN ISNULL(Name,'')<>'' THEN ' - ' + LTRIM(RTRIM(Name)) ELSE '' END AS label
            FROM Pen_Pension_Request_Mst
            WHERE ISNULL(Emp_Code, fk_empid) <> ''
            ORDER BY emp_code
        """)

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
                        WHEN 'F' THEN 'Family Pension' WHEN 'A' THEN 'Association'
                        WHEN 'D' THEN 'DA / Relief' WHEN 'C' THEN 'Commutation'
                        ELSE 'Other Pension Head' END AS fix_label,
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
    def get_pension_employees_list(limit=4000):
        return DB.fetch_all(f"""
            SELECT TOP {int(limit)} pk_penempid AS id,
                   LTRIM(RTRIM(ISNULL(empname, ''))) + ' (' + ISNULL(NULLIF(LTRIM(RTRIM(ISNULL(manualempcode,''))),''), pk_penempid) + ')' AS label,
                   ISNULL(manualempcode, pk_penempid) AS emp_code, LTRIM(RTRIM(ISNULL(empname, ''))) AS emp_name
            FROM PEN_Employee_Mst ORDER BY empname, pk_penempid
        """)

    @staticmethod
    def search_employees_for_modal(q='', source='pen_emp'):
        q_clean = safe_str(q, 80)
        like = f"%{q_clean}%"
        if source == 'pen_master':
            where = "WHERE (E.manualempcode LIKE ? OR E.empname LIKE ? OR E.pk_penemployeeid LIKE ?)" if q_clean else ""
            params = [like, like, like] if q_clean else []
            return DB.fetch_all(f"""
                SELECT TOP 50 E.pk_penemployeeid AS id, ISNULL(E.manualempcode, E.pk_penemployeeid) AS emp_code,
                       ISNULL(E.empname, '') AS emp_name, ISNULL(DS.designation, '') AS desg_name,
                       ISNULL(DP.description, '') AS dept_name, ISNULL(E.fk_ddoid, '') AS ddo_id,
                       ISNULL(E.fk_deptid, '') AS dept_id, ISNULL(E.fk_desgid, '') AS desg_id
                FROM Pen_Emp_Details E
                LEFT JOIN Department_Mst DP ON E.fk_deptid = DP.pk_deptid
                LEFT JOIN SAL_Designation_Mst DS ON E.fk_desgid = DS.pk_desgid
                {where} ORDER BY E.manualempcode ASC
            """, params)
        where = "WHERE (E.manualempcode LIKE ? OR E.empname LIKE ? OR E.pk_penempid LIKE ? OR ISNULL(E.pension_order_no,'') LIKE ?)" if q_clean else ""
        params = [like, like, like, like] if q_clean else []
        return DB.fetch_all(f"""
            SELECT TOP 50 E.pk_penempid AS id, ISNULL(E.manualempcode, E.pk_penempid) AS emp_code,
                   ISNULL(E.empname, '') AS emp_name, ISNULL(E.pension_order_no, '') AS ppo_no,
                   ISNULL(DS.designation, '') AS desg_name, ISNULL(DP.description, '') AS dept_name,
                   ISNULL(E.fk_ddoid, '') AS ddo_id, ISNULL(E.fk_deptid, '') AS dept_id,
                   ISNULL(E.fk_desgid, '') AS desg_id,
                   CONVERT(VARCHAR(10), E.dateofretirement, 103) AS dor,
                   CONVERT(VARCHAR(10), E.deathdate, 103) AS death_dt,
                   ISNULL(E.paylastdraw, 0) AS pay_last, ISNULL(E.paylastdrawWithDA, 0) AS pay_last_da
            FROM PEN_Employee_Mst E
            LEFT JOIN Department_Mst DP ON E.fk_deptid = DP.pk_deptid
            LEFT JOIN SAL_Designation_Mst DS ON E.fk_desgid = DS.pk_desgid
            {where} ORDER BY E.pk_penempid ASC
        """, params)

    @staticmethod
    def get_employee_heads(emp_id):
        eid = safe_str(emp_id, 15)
        if not eid:
            return []
        return DB.fetch_all("""
            SELECT H.pk_headid AS head_id, H.description AS head_name,
                   ISNULL(D.amount, 0) AS amount, ISNULL(D.ismanual, 0) AS is_manual
            FROM PEN_Head_Mst H
            LEFT JOIN PEN_EmployeeHead_Details D ON H.pk_headid = D.fk_headid AND D.fk_penempid = ?
            ORDER BY H.displayorder, H.pk_headid
        """, [eid])

    @staticmethod
    def get_pension_employee_full(pk_id):
        pid = safe_str(pk_id, 15)
        r = DB.fetch_one("""
            SELECT E.pk_penempid AS id, ISNULL(E.fk_empid, '') AS fk_empid,
                   ISNULL(E.manualempcode, E.pk_penempid) AS emp_code,
                   ISNULL(E.empname, '') AS emp_name, ISNULL(E.fathername, '') AS father_name,
                   ISNULL(E.mothername, '') AS mother_name, ISNULL(E.gpf_no, '') AS gpf_no,
                   ISNULL(E.pension_order_no, '') AS ppo_no,
                   ISNULL(E.txtPenRegister, '') AS pen_reg_alpha, ISNULL(E.txtPenRegsrno, '') AS pen_reg_srno,
                   ISNULL(E.pensiontype, 'M') AS pen_type, ISNULL(E.classification, 'S') AS classification,
                   ISNULL(E.ProvRemarks, '') AS prov_remarks, ISNULL(E.paymode, 'B') AS pay_mode,
                   ISNULL(E.fk_bankid, '') AS bank_id, ISNULL(E.bankacno, '') AS bank_acno,
                   ISNULL(E.fk_Controllid, '') AS controll_id, ISNULL(E.fk_ddoid, '') AS ddo_id,
                   ISNULL(E.fk_deptid, '') AS dept_id, ISNULL(E.fk_desgid, '') AS desg_id,
                   ISNULL(E.fk_gradeid, '') AS grade_id, ISNULL(E.fk_fundid, '') AS fund_id,
                   ISNULL(CAST(E.fk_anc AS VARCHAR(20)), '') AS scheme_id,
                   ISNULL(E.fk_religionid, '') AS religion_id, ISNULL(E.fk_catid, '') AS cat_id,
                   ISNULL(E.gender, 'M') AS gender, ISNULL(E.empstatus, 'A') AS emp_status,
                   ISNULL(E.leftstatus, 'N') AS left_status, ISNULL(E.stoppension, 0) AS stop_pension,
                   ISNULL(E.isprovisional, 0) AS is_provisional,
                   ISNULL(CAST(E.IsApproval AS VARCHAR(10)), '') AS approval_by,
                   ISNULL(E.medicaltype, '') AS medical_type, ISNULL(E.PayType, '') AS pay_scale,
                   ISNULL(E.DARate, 0) AS da_rate,
                   ISNULL(E.ageonnextbirthday, 0) AS age_next_bday, ISNULL(E.height, '') AS height,
                   ISNULL(E.permanentAddress, '') AS perm_addr, ISNULL(E.corresAddress, '') AS corr_addr,
                   ISNULL(E.permanentContactNo, '') AS perm_contact, ISNULL(E.corresContactNo, '') AS corr_contact,
                   ISNULL(E.identificationmark, '') AS id_mark, ISNULL(E.remarks, '') AS remarks,
                   ISNULL(E.txtRemarksRG, '') AS rg_remarks,
                   CONVERT(VARCHAR(10), E.dated, 103) AS dated,
                   CONVERT(VARCHAR(10), E.dateofbirth, 103) AS dob,
                   CONVERT(VARCHAR(10), E.dateofappointment, 103) AS doa,
                   CONVERT(VARCHAR(10), E.dateofjoining, 103) AS doj,
                   CONVERT(VARCHAR(10), E.dateofretirement, 103) AS dor,
                   CONVERT(VARCHAR(10), E.dateofvretirement, 103) AS dovr,
                   CONVERT(VARCHAR(10), E.pensionstartdate, 103) AS pen_start_dt,
                   CONVERT(VARCHAR(10), E.comMaturedStartDate, 103) AS comm_start_dt,
                   CONVERT(VARCHAR(10), E.comMaturedDate, 103) AS comm_end_dt,
                   CONVERT(VARCHAR(10), E.dateofincrement, 103) AS incr_dt,
                   CONVERT(VARCHAR(10), E.deathdate, 103) AS death_dt,
                   CONVERT(VARCHAR(10), E.leftdate, 103) AS left_dt,
                   ISNULL(E.Qualifyingserviceyy, 0) AS qs_yy, ISNULL(E.Qualifyingservicemm, 0) AS qs_mm,
                   ISNULL(E.Qualifyingservicedays, 0) AS qs_dd, ISNULL(E.QualifyingServiceRound, 0) AS qs_round,
                   ISNULL(E.commutedpersentage, 40) AS comm_pct, ISNULL(E.commufactor, 8.194) AS comm_factor,
                   ISNULL(E.paylastdraw, 0) AS pay_last, ISNULL(E.paylastdrawWithDA, 0) AS pay_last_da,
                   ISNULL(E.avgemoluments, 0) AS avg_emol, ISNULL(E.pension, 0) AS basic_pension,
                   ISNULL(E.commutedamt, 0) AS commuted_amt, ISNULL(E.monthlycommutedamt, 0) AS mon_commuted,
                   ISNULL(E.residualpension, 0) AS residual_pen, ISNULL(E.familypension, 0) AS family_pen,
                   ISNULL(E.familypensionafteryears, 0) AS norm_family_pen, ISNULL(E.familypensionyears, 0) AS fam_pen_yrs,
                   ISNULL(E.gratuity, 0) AS gratuity, ISNULL(E.Agratuity, 0) AS adm_gratuity,
                   ISNULL(E.DthGratuty, 0) AS dth_gratuity, ISNULL(E.lessAmtfromGratuity, 0) AS rec_gratuity,
                   ISNULL(E.OtherDeduction, 0) AS other_ded, ISNULL(E.IT, 0) AS it_amt,
                   ISNULL(DP.description, '-') AS dept_name, ISNULL(DS.designation, '-') AS desg_name
            FROM PEN_Employee_Mst E
            LEFT JOIN Department_Mst DP ON E.fk_deptid = DP.pk_deptid
            LEFT JOIN SAL_Designation_Mst DS ON E.fk_desgid = DS.pk_desgid
            WHERE E.pk_penempid = ?
        """, [pid])
        if r:
            r['heads'] = PensionModel.get_employee_heads(pid)
        return r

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
        br = safe_str(data.get('branch_name'), 255)
        st = safe_str(data.get('state'), 100)
        ct = safe_str(data.get('city'), 100)
        ifsc = safe_str(data.get('ifsc'), 50)
        if not (bn and br and st and ct and ifsc):
            return False, 'Bank Name, Branch Name, State, City, and IFSC Code are required.'
        uid, did = PensionModel._audit_ids(user_id)
        acno = safe_str(data.get('account_no'), 50) or None
        if not pk:
            if DB.fetch_scalar("SELECT COUNT(*) FROM PEN_Bank_Mst WHERE bankname = ?", [bn]):
                return False, f"Bank '{bn}' already exists."
            if acno and DB.fetch_scalar("SELECT COUNT(*) FROM PEN_Bank_Mst WHERE accountNo = ?", [acno]):
                return False, f"Account No. '{acno}' already exists."
        vals = [
            bn, br, ct, st, ifsc, safe_str(data.get('micr'), 50), acno,
            safe_str(data.get('address'), 255),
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
            'QSforfullpension', 'maxgratuity', 'maxcommtedamt', 'commutedpersentage',
            'minpension', 'minimumfamilypension', 'commufactorforothers',
            'retgradtuitydivby', 'deathgratutiydivby', 'familypensionupto',
            'familypensionuptodeathinjob', 'familypensionuptoperiod', 'familypensionafterperiod',
            'durationofcommutation', 'QSforminimumpension', 'QSforminimumpensionhandicapped',
            'QSforminimumdcrg', 'maxpurchasedyears', 'maxfamilypension', 'maxPensionAmt',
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
                   ISNULL(E.fK_Salutation_ID, 0) AS salutation_id,
                   ISNULL(E.empname, '') AS emp_name, ISNULL(E.fathername, '') AS father_name,
                   ISNULL(E.panno, '') AS panno, ISNULL(E.email, '') AS email,
                   ISNULL(E.gender, 'M') AS gender, ISNULL(E.fk_catid, '') AS cat_id,
                   ISNULL(E.fk_religionid, '') AS religion_id, ISNULL(E.martialstatus, '') AS marital_status,
                   ISNULL(E.fk_ddoid, '') AS ddo_id, ISNULL(E.fk_deptid, '') AS dept_id,
                   ISNULL(E.fk_desgid, '') AS desg_id, ISNULL(E.fk_disid, '') AS disc_id,
                   ISNULL(E.fk_fundid, '') AS fund_id, ISNULL(CAST(E.fk_anc AS VARCHAR(20)), '') AS scheme_id,
                   ISNULL(E.fk_natureid, '') AS nature_id,
                   ISNULL(E.employeeleftstatus, 'Y') AS left_status, ISNULL(E.leftreason, 'R') AS left_reason,
                   ISNULL(E.leftremarks, '') AS left_remarks,
                   ISNULL(DP.description, '-') AS dept_name, ISNULL(DS.designation, '-') AS desg_name,
                   CONVERT(VARCHAR(10), E.dateofbirth, 103) AS dob,
                   CONVERT(VARCHAR(10), E.dateofappointment, 103) AS doa,
                   CONVERT(VARCHAR(10), E.dateofjoining, 103) AS doj,
                   CONVERT(VARCHAR(10), E.dateoflastappointment, 103) AS last_doa,
                   CONVERT(VARCHAR(10), E.dateoflastjoining, 103) AS last_doj,
                   CONVERT(VARCHAR(10), E.leftdate, 103) AS left_dt,
                   CONVERT(VARCHAR(10), E.dateofretirement, 103) AS dor,
                   ISNULL(E.remarks, '') AS remarks
            FROM Pen_Emp_Details E
            LEFT JOIN Department_Mst DP ON E.fk_deptid = DP.pk_deptid
            LEFT JOIN SAL_Designation_Mst DS ON E.fk_desgid = DS.pk_desgid
            {where} ORDER BY E.manualempcode ASC, E.pk_penemployeeid ASC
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
        sal = safe_int(data.get('salutation_id'), 0) or None
        fname = safe_str(data.get('father_name'), 255)
        ddo = safe_str(data.get('ddo_id'), 15) or None
        dept = safe_str(data.get('dept_id'), 15) or None
        desg = safe_str(data.get('desg_id'), 15) or None
        disc = safe_str(data.get('disc_id'), 15) or None
        fund = safe_str(data.get('fund_id'), 15) or None
        anc = safe_int(data.get('scheme_id'), 0) or None
        nat = safe_str(data.get('nature_id'), 15) or None
        cat = safe_str(data.get('cat_id'), 15) or None
        rel = safe_str(data.get('religion_id'), 15) or None
        ms = safe_str(data.get('marital_status'), 20) or None
        ls = (safe_str(data.get('left_status'), 1) or 'Y').upper()
        lr = (safe_str(data.get('left_reason'), 1) or 'R').upper()
        lrem = safe_str(data.get('left_remarks'), 255)
        dob = safe_date_iso(data.get('dob'))
        doa = safe_date_iso(data.get('doa'))
        doj = safe_date_iso(data.get('doj'))
        ldoa = safe_date_iso(data.get('last_doa'))
        ldoj = safe_date_iso(data.get('last_doj'))
        ldt = safe_date_iso(data.get('left_dt'))
        dor = safe_date_iso(data.get('dor'))
        gender = (safe_str(data.get('gender'), 1) or 'M').upper()
        panno = safe_str(data.get('panno'), 25)
        email = safe_str(data.get('email'), 100)
        rem = safe_str(data.get('remarks'), 255)
        if pk:
            DB.execute("""
                UPDATE Pen_Emp_Details SET manualempcode=?, fK_Salutation_ID=?, empname=?, fathername=?,
                       fk_ddoid=?, fk_deptid=?, fk_desgid=?, fk_disid=?, fk_fundid=?, fk_anc=?, fk_natureid=?,
                       fk_catid=?, fk_religionid=?, martialstatus=?, employeeleftstatus=?, leftreason=?,
                       leftdate=?, leftremarks=?, dateofbirth=?, dateofappointment=?, dateofjoining=?,
                       dateoflastappointment=?, dateoflastjoining=?, dateofretirement=?, gender=?,
                       panno=?, email=?, remarks=?, fk_updUserID=?, fk_updDateID=?
                WHERE pk_penemployeeid=?
            """, [code, sal, name, fname, ddo, dept, desg, disc, fund, anc, nat, cat, rel, ms, ls, lr,
                  ldt, lrem, dob, doa, doj, ldoa, ldoj, dor, gender, panno, email, rem, uid, did, pk])
            return True, 'Pension Master record updated successfully.'
        new_id = f"PE-{datetime.now().strftime('%m%d%H%M%S')}"[:15]
        DB.execute("""
            INSERT INTO Pen_Emp_Details
                (pk_penemployeeid, manualempcode, fK_Salutation_ID, empname, fathername, fk_ddoid, fk_deptid,
                 fk_desgid, fk_disid, fk_fundid, fk_anc, fk_natureid, fk_catid, fk_religionid, martialstatus,
                 employeeleftstatus, leftreason, leftdate, leftremarks, transferstatus,
                 dateofbirth, dateofappointment, dateofjoining, dateoflastappointment, dateoflastjoining,
                 dateofretirement, gender, panno, email, remarks,
                 fk_insUserID, fk_updUserID, fk_insDateID, fk_updDateID)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 0, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """, [new_id, code or new_id, sal, name, fname, ddo, dept, desg, disc, fund, anc, nat, cat, rel, ms,
              ls, lr, ldt, lrem, dob, doa, doj, ldoa, ldoj, dor, gender, panno, email, rem, uid, uid, did, did])
        return True, f'Pension Master record saved ({new_id}).'

    @staticmethod
    def delete_pen_emp_detail(pk_id):
        return DB.execute("DELETE FROM Pen_Emp_Details WHERE pk_penemployeeid = ?", [safe_str(pk_id, 15)])

    @staticmethod
    def get_pension_employees_paginated(page=1, per_page=10, q='', dept_id='', desg_id=''):
        offset = max(0, (page - 1) * per_page)
        where, p = "WHERE 1=1", []
        if q:
            where += " AND (E.manualempcode LIKE ? OR E.empname LIKE ? OR E.pk_penempid LIKE ? OR ISNULL(E.pension_order_no,'') LIKE ?)"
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
            {where} ORDER BY E.pk_penempid ASC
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
        mname = safe_str(data.get('mother_name'), 255)
        gpf = safe_str(data.get('gpf_no'), 50)
        ppo = safe_str(data.get('ppo_no'), 50)
        preg_a = safe_str(data.get('pen_reg_alpha'), 50)
        preg_s = safe_str(data.get('pen_reg_srno'), 50)
        ptype = (safe_str(data.get('pen_type'), 1) or 'M').upper()
        cls = (safe_str(data.get('classification'), 1) or 'S').upper()
        prov_rem = safe_str(data.get('prov_remarks'), 255)
        pmode = (safe_str(data.get('pay_mode'), 1) or 'B').upper()
        ctrl = safe_str(data.get('controll_id'), 15) or None
        ddo = safe_str(data.get('ddo_id'), 15) or 'VC-37'
        dept = safe_str(data.get('dept_id'), 15) or None
        desg = safe_str(data.get('desg_id'), 15) or None
        grade = safe_str(data.get('grade_id'), 15) or (DB.fetch_scalar("SELECT TOP 1 pk_gradeid FROM SAL_Grade_Mst") or '1')
        fund = safe_str(data.get('fund_id'), 15) or None
        anc = safe_int(data.get('scheme_id'), 0) or None
        rel = safe_str(data.get('religion_id'), 15) or None
        cat = safe_str(data.get('cat_id'), 15) or None
        bank = safe_str(data.get('bank_id'), 15) or None
        acno = safe_str(data.get('bank_acno'), 50)
        gender = (safe_str(data.get('gender'), 1) or 'M').upper()
        estatus = (safe_str(data.get('emp_status'), 1) or 'A').upper()
        lstatus = (safe_str(data.get('left_status'), 1) or 'N').upper()
        stop_p = 1 if data.get('stop_pension') else 0
        is_prov = 1 if data.get('is_provisional') else 0
        app_by = safe_int(data.get('approval_by'), 0) or None
        med_t = safe_str(data.get('medical_type'), 5) or None
        pscale = safe_str(data.get('pay_scale'), 5) or None
        da_rt = safe_float(data.get('da_rate'), 0.0, 0.0)
        age_nb = safe_int(data.get('age_next_bday'), 0) or None
        ht = safe_str(data.get('height'), 30)
        p_addr = safe_str(data.get('perm_addr'), 255)
        c_addr = safe_str(data.get('corr_addr'), 255)
        p_cnt = safe_str(data.get('perm_contact'), 30)
        c_cnt = safe_str(data.get('corr_contact'), 30)
        id_mk = safe_str(data.get('id_mark'), 150)
        rem = safe_str(data.get('remarks'), 255)
        rg_rem = safe_str(data.get('rg_remarks'), 255)
        dated = safe_date_iso(data.get('dated')) or datetime.now().strftime('%Y-%m-%d')
        dob = safe_date_iso(data.get('dob'))
        doa = safe_date_iso(data.get('doa'))
        doj = safe_date_iso(data.get('doj'))
        dor = safe_date_iso(data.get('dor'))
        dovr = safe_date_iso(data.get('dovr'))
        p_sdt = safe_date_iso(data.get('pen_start_dt'))
        cs_dt = safe_date_iso(data.get('comm_start_dt'))
        ce_dt = safe_date_iso(data.get('comm_end_dt'))
        inc_dt = safe_date_iso(data.get('incr_dt'))
        dth_dt = safe_date_iso(data.get('death_dt'))
        lft_dt = safe_date_iso(data.get('left_dt'))
        qs_yy, qs_mm, qs_dd = safe_int(data.get('qs_yy'), 0), safe_int(data.get('qs_mm'), 0), safe_int(data.get('qs_dd'), 0)
        qs_rnd = safe_int(data.get('qs_round'), qs_yy)
        comm_pct = safe_float(data.get('comm_pct'), 40.0, 0.0)
        comm_fac = safe_float(data.get('comm_factor'), 8.194, 0.0)
        pay_last = safe_float(data.get('pay_last'), 0.0, 0.0)
        avg_emol = safe_float(data.get('avg_emol'), pay_last, 0.0)
        basic_pen = safe_float(data.get('basic_pension'), round(pay_last * 0.5, 2), 0.0)
        comm_amt = safe_float(data.get('commuted_amt'), 0.0, 0.0)
        mon_comm = safe_float(data.get('mon_commuted'), 0.0, 0.0)
        res_pen = safe_float(data.get('residual_pen'), max(0.0, basic_pen - mon_comm), 0.0)
        fam_pen = safe_float(data.get('family_pen'), round(pay_last * 0.3, 2), 0.0)
        nfam_pen = safe_float(data.get('norm_family_pen'), fam_pen, 0.0)
        fp_yrs = safe_float(data.get('fam_pen_yrs'), 0.0, 0.0)
        grat = safe_float(data.get('gratuity'), 0.0, 0.0)
        adm_grat = safe_float(data.get('adm_gratuity'), grat, 0.0)
        dth_grat = safe_float(data.get('dth_gratuity'), 0.0, 0.0)
        rec_grat = safe_float(data.get('rec_gratuity'), 0.0, 0.0)
        oth_ded = safe_float(data.get('other_ded'), 0.0, 0.0)
        it_amt = safe_float(data.get('it_amt'), 0.0, 0.0)

        if pk:
            DB.execute("""
                UPDATE PEN_Employee_Mst SET
                    manualempcode=?, empname=?, fathername=?, mothername=?, gpf_no=?, pension_order_no=?,
                    txtPenRegister=?, txtPenRegsrno=?, pensiontype=?, classification=?, ProvRemarks=?, paymode=?,
                    fk_Controllid=?, fk_ddoid=?, fk_deptid=?, fk_desgid=?, fk_gradeid=?, fk_fundid=?, fk_anc=?,
                    fk_religionid=?, fk_catid=?, fk_bankid=?, bankacno=?, gender=?, empstatus=?, leftstatus=?,
                    stoppension=?, isprovisional=?, IsApproval=?, medicaltype=?, PayType=?, DARate=?,
                    ageonnextbirthday=?, height=?, permanentAddress=?, corresAddress=?, permanentContactNo=?,
                    corresContactNo=?, identificationmark=?, dated=?, dateofbirth=?, dateofappointment=?,
                    dateofjoining=?, dateofretirement=?, dateofvretirement=?, pensionstartdate=?,
                    comMaturedStartDate=?, comMaturedDate=?, dateofincrement=?, deathdate=?, leftdate=?,
                    Qualifyingserviceyy=?, Qualifyingservicemm=?, Qualifyingservicedays=?, QualifyingServiceRound=?,
                    commutedpersentage=?, commufactor=?, paylastdraw=?, avgemoluments=?, pension=?,
                    commutedamt=?, monthlycommutedamt=?, residualpension=?, familypension=?,
                    familypensionafteryears=?, familypensionyears=?, gratuity=?, Agratuity=?, DthGratuty=?,
                    lessAmtfromGratuity=?, OtherDeduction=?, IT=?, remarks=?, txtRemarksRG=?,
                    fk_updUserID=?, fk_updDateID=?
                WHERE pk_penempid=?
            """, [code, name, fname, mname, gpf, ppo, preg_a, preg_s, ptype, cls, prov_rem, pmode,
                  ctrl, ddo, dept, desg, grade, fund, anc, rel, cat, bank, acno, gender, estatus, lstatus,
                  stop_p, is_prov, app_by, med_t, pscale, da_rt, age_nb, ht, p_addr, c_addr, p_cnt, c_cnt,
                  id_mk, dated, dob, doa, doj, dor, dovr, p_sdt, cs_dt, ce_dt, inc_dt, dth_dt, lft_dt,
                  qs_yy, qs_mm, qs_dd, qs_rnd, comm_pct, comm_fac, pay_last, avg_emol, basic_pen,
                  comm_amt, mon_comm, res_pen, fam_pen, nfam_pen, fp_yrs, grat, adm_grat, dth_grat,
                  rec_grat, oth_ded, it_amt, rem, rg_rem, uid, did, pk])
            return True, 'Pension Employee updated successfully.'
        new_id = f"PN-{datetime.now().strftime('%m%d%H%M%S')}"[:15]
        DB.execute("""
            INSERT INTO PEN_Employee_Mst
                (pk_penempid, manualempcode, empname, fathername, mothername, gpf_no, dated, pension_order_no,
                 txtPenRegister, txtPenRegsrno, leftstatus, fk_Controllid, fk_ddoid, fk_locid, fk_deptid,
                 fk_desgid, fk_gradeid, fk_fundid, fk_anc, fk_religionid, fk_catid, gender, pensiontype,
                 classification, ProvRemarks, paymode, fk_bankid, bankacno, dateofbirth, ageonnextbirthday,
                 dateofappointment, dateofjoining, dateofretirement, dateofvretirement, pensionstartdate,
                 comMaturedStartDate, comMaturedDate, dateofincrement, deathdate, leftdate,
                 permanentAddress, corresAddress, permanentContactNo, corresContactNo, identificationmark, height,
                 Qualifyingserviceyy, Qualifyingservicemm, Qualifyingservicedays, QualifyingServiceRound,
                 NonQualifyingserviceyy, NonQualifyingservicemm, NonQualifyingservicedays,
                 paylastdraw, commufactor, commutedpersentage, avgemoluments, pension, commutedamt,
                 monthlycommutedamt, residualpension, familypension, familypensionafteryears, familypensionyears,
                 gratuity, Agratuity, DthGratuty, lessAmtfromGratuity, stoppension, isprovisional, IsApproval,
                 medicaltype, PayType, DARate, empstatus, IT, CsurCharge, OtherSCharge, ECessCharge,
                 OtherDeduction, remarks, txtRemarksRG, fk_insUserID, fk_updUserID, fk_insDateID, fk_updDateID)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'CO-1', ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?,
                    ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 0, 0, 0,
                    ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 0, 0, 0, ?, ?, ?, ?, ?, ?, ?)
        """, [new_id, code or new_id, name, fname, mname, gpf, dated, ppo, preg_a, preg_s, lstatus, ctrl, ddo,
              dept, desg, grade, fund, anc, rel, cat, gender, ptype, cls, prov_rem, pmode, bank, acno,
              dob, age_nb, doa, doj, dor, dovr, p_sdt, cs_dt, ce_dt, inc_dt, dth_dt, lft_dt,
              p_addr, c_addr, p_cnt, c_cnt, id_mk, ht, qs_yy, qs_mm, qs_dd, qs_rnd,
              pay_last, comm_fac, comm_pct, avg_emol, basic_pen, comm_amt, mon_comm, res_pen, fam_pen,
              nfam_pen, fp_yrs, grat, adm_grat, dth_grat, rec_grat, stop_p, is_prov, app_by, med_t, pscale,
              da_rt, estatus, it_amt, oth_ded, rem, rg_rem, uid, uid, did, did])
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

    # --- 10. Pension Arrear Configuration (REAL PEN_Head_ForArrear TABLE — 0 rows live) ---
    @staticmethod
    def get_arrear_heads():
        return DB.fetch_all("""
            SELECT A.pk_arrheadid AS id, A.fk_headid AS head_id,
                   ISNULL(H.description, CAST(A.fk_headid AS VARCHAR(20))) AS head_name,
                   CASE ISNULL(H.headtype, 'E') WHEN 'D' THEN 'Deductions' ELSE 'Earnings' END AS head_type,
                   ISNULL(A.orderby, 1) AS order_by
            FROM PEN_Head_ForArrear A
            LEFT JOIN PEN_Head_Mst H ON A.fk_headid = H.pk_headid
            ORDER BY A.orderby ASC, A.pk_arrheadid ASC
        """)

    @staticmethod
    def save_arrear_head(data):
        pk = safe_int(data.get('pk_id'), 0)
        hid = safe_int(data.get('head_id'), 0)
        ord_v = safe_int(data.get('ord'), 1)
        if not hid:
            return False, 'Head is required.'
        if pk:
            DB.execute("UPDATE PEN_Head_ForArrear SET fk_headid=?, orderby=? WHERE pk_arrheadid=?", [hid, ord_v, pk])
            return True, 'Arrear Head Configuration updated.'
        if DB.fetch_scalar("SELECT COUNT(*) FROM PEN_Head_ForArrear WHERE fk_headid = ?", [hid]):
            return False, 'This Pension Head is already configured for Arrear.'
        DB.execute("INSERT INTO PEN_Head_ForArrear (fk_headid, orderby) VALUES (?, ?)", [hid, ord_v])
        return True, 'Arrear Head Configuration saved.'

    @staticmethod
    def delete_arrear_head(pk_id):
        return DB.execute("DELETE FROM PEN_Head_ForArrear WHERE pk_arrheadid = ?", [safe_int(pk_id, 0)])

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
            return False, 'Pay Condition and valid DA Rate are required.'
        if pk:
            DB.execute("UPDATE PEN_DA_Rate SET PayCondition=?, Darate=? WHERE Pk_darate=?", [pc, rate, pk])
            return True, 'Gratuity DA Rate updated successfully.'
        DB.execute("INSERT INTO PEN_DA_Rate (PayCondition, Darate) VALUES (?, ?)", [pc, rate])
        return True, 'Gratuity DA Rate saved successfully.'

    @staticmethod
    def delete_da_rate(pk_id):
        return DB.execute("DELETE FROM PEN_DA_Rate WHERE Pk_darate = ?", [safe_int(pk_id, 0)])

    @staticmethod
    def get_prev_qual_service(emp_id=''):
        where, p = "WHERE 1=1", []
        if emp_id:
            where += " AND P.fk_penemployeeid = ?"
            p.append(safe_str(emp_id, 15))
        return DB.fetch_all(f"""
            SELECT P.pk_qualdetailid AS id, P.fk_penemployeeid AS emp_id,
                   COALESCE(
                       NULLIF(LTRIM(RTRIM(ISNULL(E.manualempcode, ''))), ''),
                       NULLIF(LTRIM(RTRIM(ISNULL(PE.manualempcode, ''))), ''),
                       P.fk_penemployeeid
                   ) AS emp_code,
                   COALESCE(
                       NULLIF(LTRIM(RTRIM(ISNULL(E.empname, ''))), ''),
                       NULLIF(LTRIM(RTRIM(ISNULL(PE.empname, ''))), ''),
                       NULLIF(LTRIM(RTRIM(ISNULL(SE.empname, ''))), ''),
                       NULLIF(LTRIM(RTRIM(ISNULL(PR.empname, ''))), ''),
                       P.fk_penemployeeid
                   ) AS emp_name,
                   COALESCE(DS.designation, DS2.designation, '-') AS desg_name,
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
            LEFT JOIN SAL_Designation_Mst DS ON E.fk_desgid = DS.pk_desgid
            LEFT JOIN SAL_Designation_Mst DS2 ON PE.fk_desgid = DS2.pk_desgid
            {where} ORDER BY P.pk_qualdetailid DESC
        """, p)

    @staticmethod
    def save_prev_qual_service(data):
        pk = safe_int(data.get('pk_id'), 0)
        eid = safe_str(data.get('emp_id'), 15)
        univ = safe_str(data.get('univ_name'), 225)
        fdt, tdt = safe_date_iso(data.get('from_dt')), safe_date_iso(data.get('to_dt'))
        yy, mm, dd = safe_int(data.get('yy'), 0), safe_int(data.get('mm'), 0), safe_int(data.get('dd'), 0)
        if fdt and tdt and not (yy or mm or dd):
            try:
                d1, d2 = datetime.strptime(fdt, '%Y-%m-%d'), datetime.strptime(tdt, '%Y-%m-%d')
                if d2 >= d1:
                    days = (d2 - d1).days + 1
                    yy = days // 365
                    mm = (days % 365) // 30
                    dd = (days % 365) % 30
            except Exception:
                pass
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
    def get_family_pensioners(q=''):
        where, p = "WHERE 1=1", []
        if q:
            where += " AND (F.fk_empid LIKE ? OR F.applicantName LIKE ? OR E.manualempcode LIKE ? OR E.empname LIKE ?)"
            p.extend([f"%{q}%", f"%{q}%", f"%{q}%", f"%{q}%"])
        return DB.fetch_all(f"""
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
                   ISNULL(F.applicantMarital_status, 'Widow') AS category,
                   ISNULL(F.applicantAddress, '') AS address,
                   ISNULL(F.pension_amt, 0) AS pension_amt,
                   ISNULL(F.IsGuardian, 0) AS is_guardian,
                   ISNULL(F.fk_guardian_Relid, 0) AS rel_id,
                   ISNULL(F.fk_deptid, '') AS dept_id,
                   ISNULL(F.fk_bankid, '') AS bank_id,
                   ISNULL(E.fk_ddoid, '') AS ddo_id,
                   ISNULL(F.app_employment_dtl, '') AS emp_dtl,
                   ISNULL(F.fin_cond, '') AS fin_cond,
                   ISNULL(F.property_dtl, '') AS property_dtl,
                   CONVERT(VARCHAR(10), F.deathDate, 103) AS death_dt,
                   CONVERT(VARCHAR(10), F.guardian_dob, 103) AS guardian_dob,
                   CONVERT(VARCHAR(10), F.Admissible_date, 103) AS admissible_dt,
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
            {where} ORDER BY F.pk_familyappid DESC, F.fk_empid DESC
        """, p)

    @staticmethod
    def get_family_members(emp_id=''):
        if emp_id:
            return DB.fetch_all("""
                SELECT M.fk_penempid AS emp_id, ISNULL(M.membername, '') AS member_name,
                       CONVERT(VARCHAR(10), M.dob, 103) AS dob,
                       ISNULL(M.relationwithpensioner, '') AS relation_id,
                       ISNULL(R.Relation_name, ISNULL(M.relationwithpensioner, '')) AS relation_name,
                       ISNULL(M.marital_status, 0) AS marital_status,
                       ISNULL(M.income, 0) AS income, ISNULL(M.settled_city, '') AS settled_city,
                       ISNULL(M.remarks, '') AS remarks, ISNULL(M.F_IsEligible, 0) AS is_eligible
                FROM PEN_FamilyPensioner_Family_Details M
                LEFT JOIN Relation_MST R ON CAST(R.Pk_Relid AS VARCHAR(20)) = M.relationwithpensioner
                WHERE M.fk_penempid = ?
            """, [safe_str(emp_id, 15)])
        return DB.fetch_all("""
            SELECT M.fk_penempid AS emp_id, ISNULL(M.membername, '') AS member_name,
                   CONVERT(VARCHAR(10), M.dob, 103) AS dob,
                   ISNULL(M.relationwithpensioner, '') AS relation_id,
                   ISNULL(R.Relation_name, ISNULL(M.relationwithpensioner, '')) AS relation_name,
                   ISNULL(M.marital_status, 0) AS marital_status,
                   ISNULL(M.income, 0) AS income, ISNULL(M.settled_city, '') AS settled_city,
                   ISNULL(M.remarks, '') AS remarks, ISNULL(M.F_IsEligible, 0) AS is_eligible
            FROM PEN_FamilyPensioner_Family_Details M
            LEFT JOIN Relation_MST R ON CAST(R.Pk_Relid AS VARCHAR(20)) = M.relationwithpensioner
        """)

    @staticmethod
    def save_family_pensioner(data):
        eid = safe_str(data.get('emp_id'), 15)
        app_name = safe_str(data.get('applicant_name'), 150)
        if not (eid and app_name):
            return False, 'Employee Code and Applicant Name are required.'
        cat = safe_str(data.get('category'), 20) or 'Widow'
        addr = safe_str(data.get('address'), 255)
        dept = safe_str(data.get('dept_id'), 15) or None
        bank = safe_str(data.get('bank_id'), 15) or None
        rel = safe_int(data.get('rel_id'), 0) or None
        is_g = 1 if data.get('is_guardian') else 0
        pamt = safe_float(data.get('pension_amt'), 0.0, 0.0)
        ddt = safe_date_iso(data.get('death_dt'))
        gdob = safe_date_iso(data.get('guardian_dob'))
        adt = safe_date_iso(data.get('admissible_dt'))
        edtl = safe_str(data.get('emp_dtl'), 255)
        fcond = safe_str(data.get('fin_cond'), 255)
        prop = safe_str(data.get('property_dtl'), 255)
        if DB.fetch_scalar("SELECT COUNT(*) FROM PEN_FamilyPensioner_Details WHERE fk_empid = ?", [eid]):
            DB.execute("""
                UPDATE PEN_FamilyPensioner_Details SET
                    applicantName=?, applicantMarital_status=?, applicantAddress=?, pension_amt=?,
                    IsGuardian=?, deathDate=?, guardian_dob=?, Admissible_date=?, fk_guardian_Relid=?,
                    fk_deptid=?, fk_bankid=?, app_employment_dtl=?, fin_cond=?, property_dtl=?
                WHERE fk_empid=?
            """, [app_name, cat, addr, pamt, is_g, ddt, gdob, adt, rel, dept, bank, edtl, fcond, prop, eid])
            return True, 'Family Pensioner details updated successfully.'
        new_id = f"FP-{datetime.now().strftime('%m%d%H%M%S')}"[:15]
        DB.execute("""
            INSERT INTO PEN_FamilyPensioner_Details
                (pk_familyappid, fk_empid, applicantName, applicantMarital_status, applicantAddress,
                 pension_amt, IsGuardian, deathDate, guardian_dob, Admissible_date, fk_guardian_Relid,
                 fk_deptid, fk_bankid, app_employment_dtl, fin_cond, property_dtl)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """, [new_id, eid, app_name, cat, addr, pamt, is_g, ddt, gdob, adt, rel, dept, bank, edtl, fcond, prop])
        return True, 'Family Pensioner details saved successfully.'

    @staticmethod
    def save_family_member(data):
        eid = safe_str(data.get('emp_id'), 15)
        mname = safe_str(data.get('member_name'), 100)
        if not (eid and mname):
            return False, 'Employee Code and Member Name are required.'
        dob = safe_date_iso(data.get('member_dob'))
        rel = safe_str(data.get('member_rel'), 20)
        ms = safe_int(data.get('member_marital'), 0) or None
        inc = safe_float(data.get('member_income'), 0.0, 0.0)
        city = safe_str(data.get('member_city'), 100)
        rem = safe_str(data.get('member_remarks'), 255)
        elig = 1 if data.get('member_eligible') else 0
        DB.execute("""
            INSERT INTO PEN_FamilyPensioner_Family_Details
                (fk_penempid, membername, dob, relationwithpensioner, remarks, income, settled_city, marital_status, F_IsEligible)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
        """, [eid, mname, dob, rel, rem, inc, city, ms, elig])
        return True, 'Family Member added successfully.'

    @staticmethod
    def delete_family_pensioner(emp_id):
        eid = safe_str(emp_id, 15)
        DB.execute("DELETE FROM PEN_FamilyPensioner_Family_Details WHERE fk_penempid = ?", [eid])
        return DB.execute("DELETE FROM PEN_FamilyPensioner_Details WHERE fk_empid = ?", [eid])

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
                   ISNULL(D.att_designation, '') AS att_desg,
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

    @staticmethod
    def save_emp_document(data, file_obj=None):
        eid = safe_str(data.get('emp_id'), 15)
        cat = safe_int(data.get('doc_cat'), 0)
        if not (eid and cat):
            return False, 'Employee Name and Document Category are required.'
        att_desg = safe_str(data.get('att_desg'), 100)
        is_act = 1 if data.get('is_active') else 0
        fname = safe_str(getattr(file_obj, 'filename', '') or '', 200)
        ctype = safe_str(getattr(file_obj, 'content_type', '') or '', 80)
        raw = file_obj.read() if (file_obj and fname) else None
        if raw and len(raw) > 5 * 1024 * 1024:
            return False, 'Uploaded document exceeds the 5 MB limit.'
        new_id = f"PD-{datetime.now().strftime('%m%d%H%M%S')}"[:15]
        DB.execute("""
            INSERT INTO PEN_EmployeeDocument_Details
                (pk_pendocid, fk_penempid, fk_doccatid, att_designation, attachment, contenttype, filename, isactive, dated)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, GETDATE())
        """, [new_id, eid, cat, att_desg, raw, ctype, fname, is_act])
        return True, 'Employee Document saved successfully.'

    # ------------------------------------------------------------------
    # TRANSACTIONS & REPORTS QUERIES (ALL 11 TXNS + 8 REPORTS)
    # ------------------------------------------------------------------
    @staticmethod
    def get_salary_details(emp_id='', to_month=0, to_year=0):
        where, p = "WHERE 1=1", []
        if emp_id:
            where += " AND M.fk_empid = ?"; p.append(safe_str(emp_id, 15))
        if safe_int(to_month, 0):
            where += " AND M.fk_monthid = ?"; p.append(safe_int(to_month))
        if safe_int(to_year, 0):
            where += " AND M.fk_yearid = ?"; p.append(safe_int(to_year))
        return DB.fetch_all(f"""
            SELECT D.fk_monthid AS mn, D.fk_yearid AS yr,
                   ISNULL(D.basic, 0) AS basic, ISNULL(D.DA, 0) AS da,
                   ISNULL(D.DP, 0) AS dp, ISNULL(D.GP, 0) AS gp
            FROM PEN_SalaryDtl_Mst M
            INNER JOIN PEN_SalaryDtl_Dtl D ON M.pk_pensaldtlid = D.fk_pensaldtlid
            {where} ORDER BY D.fk_yearid DESC, D.fk_monthid DESC
        """, p)

    @staticmethod
    def get_pension_bills(filters):
        where, p = "WHERE 1=1", []
        if safe_int(filters.get('month'), 0): where += " AND fk_monthId = ?"; p.append(safe_int(filters['month']))
        if safe_int(filters.get('year'), 0): where += " AND fk_yearId = ?"; p.append(safe_int(filters['year']))
        if filters.get('ddo_id'): where += " AND fk_ddoid = ?"; p.append(safe_str(filters['ddo_id'], 15))
        rows = DB.fetch_all(f"""
            SELECT pk_billid AS id, ISNULL(billno, '') AS bill_no, CONVERT(VARCHAR(10), dated, 103) AS dt,
                   fk_monthId AS mn, fk_yearId AS yr, ISNULL(acctran, 0) AS acctran,
                   ISNULL(lock, 0) AS locked, ISNULL(remarks, '') AS remarks
            FROM PEN_Pension_Bill_Mst {where} ORDER BY dated DESC
        """, p)
        not_tr = [r for r in rows if not r['acctran']]
        tr = [r for r in rows if r['acctran']]
        return not_tr, tr

    @staticmethod
    def get_arrear_bills(filters):
        where, p = "WHERE 1=1", []
        if safe_int(filters.get('month'), 0): where += " AND fk_monthId = ?"; p.append(safe_int(filters['month']))
        if safe_int(filters.get('year'), 0): where += " AND fk_yearId = ?"; p.append(safe_int(filters['year']))
        if filters.get('ddo_id'): where += " AND fk_ddoid = ?"; p.append(safe_str(filters['ddo_id'], 15))
        rows = DB.fetch_all(f"""
            SELECT pk_billid AS id, ISNULL(CAST(billno AS VARCHAR(30)), '') AS bill_no,
                   CONVERT(VARCHAR(10), dated, 103) AS dt,
                   fk_monthId AS mn, fk_yearId AS yr, ISNULL(acctran, 0) AS acctran
            FROM PEN_PensionArrear_Bill_Mst {where} ORDER BY dated DESC
        """, p)
        not_tr = [r for r in rows if not r['acctran']]
        tr = [r for r in rows if r['acctran']]
        return not_tr, tr

    @staticmethod
    def get_arrear_records(filters, page=1, per_page=15):
        offset = max(0, (page - 1) * per_page)
        where, p = "WHERE 1=1", []
        if safe_int(filters.get('month'), 0): where += " AND A.fk_monthId = ?"; p.append(safe_int(filters['month']))
        if safe_int(filters.get('year'), 0): where += " AND A.fk_yearId = ?"; p.append(safe_int(filters['year']))
        if filters.get('dept_id'): where += " AND A.fk_deptid = ?"; p.append(filters['dept_id'])
        if filters.get('desg_id'): where += " AND A.fk_desgid = ?"; p.append(filters['desg_id'])
        if filters.get('emp_code'): where += " AND E.manualempcode LIKE ?"; p.append(f"%{filters['emp_code']}%")
        if filters.get('ppo_no'): where += " AND ISNULL(E.pension_order_no,'') LIKE ?"; p.append(f"%{filters['ppo_no']}%")
        if filters.get('emp_name'): where += " AND E.empname LIKE ?"; p.append(f"%{filters['emp_name']}%")
        total = DB.fetch_scalar(f"SELECT COUNT(*) FROM PEN_Employee_Arrear_Mst A LEFT JOIN PEN_Employee_Mst E ON A.fk_empid = E.pk_penempid {where}", p) or 0
        rows = DB.fetch_all(f"""
            SELECT A.pk_arrearid AS id, ISNULL(E.manualempcode, A.fk_empid) AS emp_code,
                   ISNULL(E.empname, '-') AS emp_name, ISNULL(DS.designation, '-') AS desg_name,
                   ISNULL(DP.description, '-') AS dept_name, A.fk_monthId AS mn, A.fk_yearId AS yr,
                   CONVERT(VARCHAR(10), A.fromdate, 103) AS from_dt, CONVERT(VARCHAR(10), A.todate, 103) AS to_dt,
                   ISNULL(A.GrossTotal, 0) AS gross, ISNULL(A.TotalDeductions, 0) AS tot_ded,
                   ISNULL(A.NetPay, 0) AS net_pay, ISNULL(A.remarks, '') AS remarks
            FROM PEN_Employee_Arrear_Mst A
            LEFT JOIN PEN_Employee_Mst E ON A.fk_empid = E.pk_penempid
            LEFT JOIN Department_Mst DP ON A.fk_deptid = DP.pk_deptid
            LEFT JOIN SAL_Designation_Mst DS ON A.fk_desgid = DS.pk_desgid
            {where} ORDER BY A.fk_yearId DESC, A.fk_monthId DESC
            OFFSET {offset} ROWS FETCH NEXT {per_page} ROWS ONLY
        """, p)
        return rows, int(total)

    @staticmethod
    def get_processed_pensions(filters, page=1, per_page=15):
        offset = max(0, (page - 1) * per_page)
        where, p = "WHERE 1=1", []
        fm, tm = safe_int(filters.get('from_month'), 0), safe_int(filters.get('to_month'), 0)
        fy_v, ty_v = safe_int(filters.get('from_year'), 0), safe_int(filters.get('to_year'), 0)
        if fm and fy_v and tm and ty_v:
            where += " AND (P.fk_yearId * 100 + P.fk_monthId) BETWEEN ? AND ?"
            p.extend([fy_v * 100 + fm, ty_v * 100 + tm])
        else:
            if safe_int(filters.get('month'), 0): where += " AND P.fk_monthId = ?"; p.append(safe_int(filters['month']))
            if safe_int(filters.get('year'), 0): where += " AND P.fk_yearId = ?"; p.append(safe_int(filters['year']))
        if filters.get('dept_id'): where += " AND E.fk_deptid = ?"; p.append(filters['dept_id'])
        if filters.get('desg_id'): where += " AND E.fk_desgid = ?"; p.append(filters['desg_id'])
        if filters.get('ddo_id'): where += " AND E.fk_ddoid = ?"; p.append(filters['ddo_id'])
        if filters.get('grade_id'): where += " AND E.fk_gradeid = ?"; p.append(filters['grade_id'])
        if filters.get('bank_id'): where += " AND P.fk_bankid = ?"; p.append(filters['bank_id'])
        if filters.get('emp_code'): where += " AND E.manualempcode LIKE ?"; p.append(f"%{filters['emp_code']}%")
        if filters.get('ppo_no'): where += " AND ISNULL(E.pension_order_no,'') LIKE ?"; p.append(f"%{filters['ppo_no']}%")
        if filters.get('emp_name'): where += " AND E.empname LIKE ?"; p.append(f"%{filters['emp_name']}%")
        if filters.get('is_provisional'): where += " AND ISNULL(P.isprovisional, 0) = 1"
        if filters.get('pay_mode') and filters['pay_mode'] != 'All':
            pm = filters['pay_mode'][0].upper()
            where += " AND UPPER(ISNULL(P.paymode,'')) = ?"; p.append(pm)
        if filters.get('q'):
            where += " AND (E.empname LIKE ? OR E.manualempcode LIKE ?)"
            p.extend([f"%{filters['q']}%", f"%{filters['q']}%"])
        order_sql = SORT_BY_SQL.get(filters.get('sort_by') or '', 'P.fk_yearId DESC, P.fk_monthId DESC, E.empname ASC')

        total = DB.fetch_scalar(f"SELECT COUNT(*) FROM PEN_Pension_Mst P LEFT JOIN PEN_Employee_Mst E ON P.fk_penempid = E.pk_penempid {where}", p) or 0
        rows = DB.fetch_all(f"""
            SELECT P.pk_penid AS id, P.fk_penempid AS emp_id,
                   ISNULL(E.manualempcode, P.fk_penempid) AS emp_code,
                   ISNULL(E.pension_order_no, '') AS ppo_no,
                   ISNULL(E.empname, '-') AS emp_name,
                   ISNULL(DS.designation, '-') AS desg_name,
                   ISNULL(DP.description, '-') AS dept_name,
                   P.fk_monthId AS mn, P.fk_yearId AS yr,
                   ISNULL(B.bankname, '-') AS bank_name, ISNULL(P.bankacno, '') AS bank_acno,
                   ISNULL(P.Gross, 0) AS gross, ISNULL(P.IT, 0) AS it_amt,
                   ISNULL(P.OtherDeduction, 0) AS other_ded,
                   ISNULL(P.TotalDeductions, 0) AS tot_ded,
                   ISNULL(P.NetPay, 0) AS net_pay,
                   ISNULL(P.billno, '') AS bill_no, ISNULL(P.locked, 0) AS locked,
                   ISNULL(P.paymode, 'B') AS pay_mode
            FROM PEN_Pension_Mst P
            LEFT JOIN PEN_Employee_Mst E ON P.fk_penempid = E.pk_penempid
            LEFT JOIN Department_Mst DP ON E.fk_deptid = DP.pk_deptid
            LEFT JOIN SAL_Designation_Mst DS ON E.fk_desgid = DS.pk_desgid
            LEFT JOIN PEN_Bank_Mst B ON P.fk_bankid = B.pk_bankid
            {where} ORDER BY {order_sql}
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
        if slug == 'calculation_stmt':
            where, p = "WHERE 1=1", []
            if filters.get('emp_code'): where += " AND E.manualempcode LIKE ?"; p.append(f"%{filters['emp_code']}%")
            if filters.get('emp_name'): where += " AND E.empname LIKE ?"; p.append(f"%{filters['emp_name']}%")
            if filters.get('dept_id'): where += " AND E.fk_deptid = ?"; p.append(filters['dept_id'])
            if filters.get('desg_id'): where += " AND E.fk_desgid = ?"; p.append(filters['desg_id'])
            if filters.get('grade_id'): where += " AND E.fk_gradeid = ?"; p.append(filters['grade_id'])
            if filters.get('pay_mode') and filters['pay_mode'] != 'All':
                where += " AND UPPER(ISNULL(E.paymode,'')) = ?"; p.append(filters['pay_mode'][0].upper())
            order_sql = SORT_BY_SQL.get(filters.get('sort_by') or '', 'E.pk_penempid ASC')
            emps = DB.fetch_all(f"""
                SELECT TOP 300 ISNULL(E.manualempcode, E.pk_penempid) AS emp_code, ISNULL(E.empname, '') AS emp_name,
                       ISNULL(DS.designation, '-') AS desg_name, ISNULL(DP.description, '-') AS dept_name,
                       ISNULL(E.Qualifyingserviceyy, 0) AS qs_yy, ISNULL(E.paylastdraw, 0) AS pay_last,
                       ISNULL(E.pension, 0) AS basic_pen, ISNULL(E.commutedamt, 0) AS comm_amt,
                       ISNULL(E.residualpension, 0) AS res_pen, ISNULL(E.gratuity, 0) AS gratuity
                FROM PEN_Employee_Mst E
                LEFT JOIN Department_Mst DP ON E.fk_deptid = DP.pk_deptid
                LEFT JOIN SAL_Designation_Mst DS ON E.fk_desgid = DS.pk_desgid
                {where} ORDER BY {order_sql}
            """, p)
            headers = ['S.No.', 'Emp Code', 'Pensioner Name', 'Designation', 'Department', 'Q.S. (Yrs)', 'Last Pay', 'Basic Pension', 'Commuted Amt', 'Residual Pension', 'Gratuity']
            data = [[i+1, r['emp_code'], r['emp_name'], r['desg_name'], r['dept_name'], r['qs_yy'],
                     f"{float(r['pay_last'] or 0):,.2f}", f"{float(r['basic_pen'] or 0):,.2f}",
                     f"{float(r['comm_amt'] or 0):,.2f}", f"{float(r['res_pen'] or 0):,.2f}",
                     f"{float(r['gratuity'] or 0):,.2f}"] for i, r in enumerate(emps)]
            return headers, data

        if slug == 'arrear_report':
            arows, _ = PensionModel.get_arrear_records(filters, page=1, per_page=300)
            headers = ['S.No.', 'Emp Code', 'Pensioner Name', 'Designation', 'Department', 'Month/Year', 'From Date', 'To Date', 'Gross (Rs.)', 'Deductions (Rs.)', 'Net Pay (Rs.)']
            data = [[i+1, r['emp_code'], r['emp_name'], r['desg_name'], r['dept_name'], f"{r['mn']}/{r['yr']}",
                     r['from_dt'] or '-', r['to_dt'] or '-', f"{float(r['gross'] or 0):,.2f}",
                     f"{float(r['tot_ded'] or 0):,.2f}", f"{float(r['net_pay'] or 0):,.2f}"] for i, r in enumerate(arows)]
            return headers, data

        if slug == 'gratuity_approval_cycle':
            cy = PensionModel.get_gratuity_approval_cycle(filters.get('emp_code', ''), filters.get('bill_type', ''))
            headers = ['S.No.', 'Emp Code', 'Employee Name', 'Level', 'Sent By', 'Approver', 'Req Date', 'Resp Date', 'Status', 'Remarks']
            data = [[i+1, r['emp_code'], r['emp_name'], r['lvl'], r['send_by'], r['approver_id'], r['req_dt'] or '-', r['resp_dt'] or '-', r['status_txt'], r['comments']] for i, r in enumerate(cy)]
            return headers, data

        rows, _ = PensionModel.get_processed_pensions(filters, page=1, per_page=300)
        if slug == 'pension_bank_list':
            headers = ['S.No.', 'Emp Code', 'PPO No.', 'Pensioner Name', 'Designation', 'Bank Name', 'Account No.', 'Net Payable (Rs.)']
            data = [[i+1, r['emp_code'], r['ppo_no'] or '-', r['emp_name'], r['desg_name'], r['bank_name'], r['bank_acno'], f"{float(r['net_pay'] or 0):,.2f}"] for i, r in enumerate(rows)]
            return headers, data
        if slug == 'pension_summary':
            headers = ['S.No.', 'Emp Code', 'PPO No.', 'Pensioner Name', 'Department', 'Month/Year', 'Gross (Rs.)', 'Deductions (Rs.)', 'Net Pay (Rs.)']
            data = [[i+1, r['emp_code'], r['ppo_no'] or '-', r['emp_name'], r['dept_name'], f"{r['mn']}/{r['yr']}", f"{float(r['gross'] or 0):,.2f}", f"{float(r['tot_ded'] or 0):,.2f}", f"{float(r['net_pay'] or 0):,.2f}"] for i, r in enumerate(rows)]
            return headers, data
        headers = ['S.No.', 'Emp Code', 'PPO No.', 'Pensioner Name', 'Designation', 'Department', 'Month/Year', 'Gross (Rs.)', 'IT (Rs.)', 'Deductions (Rs.)', 'Net Pay (Rs.)']
        data = [[i+1, r['emp_code'], r['ppo_no'] or '-', r['emp_name'], r['desg_name'], r['dept_name'], f"{r['mn']}/{r['yr']}", f"{float(r['gross'] or 0):,.2f}", f"{float(r['it_amt'] or 0):,.2f}", f"{float(r['tot_ded'] or 0):,.2f}", f"{float(r['net_pay'] or 0):,.2f}"] for i, r in enumerate(rows)]
        return headers, data
