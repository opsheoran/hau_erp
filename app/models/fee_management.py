from datetime import datetime
from app.db import DB
from app.security import safe_int, safe_float, safe_str, safe_date_iso


class FeeManagementModel:
    """Data access layer for Fee Management (Module 64) backed by live HAU FMS_* tables."""

    # ------------------------------------------------------------------
    # LOOKUPS
    # ------------------------------------------------------------------
    @staticmethod
    def get_sessions():
        return DB.fetch_all("SELECT pk_sessionid AS id, sessionname AS name FROM SMS_AcademicSession_Mst ORDER BY sessionorder DESC, pk_sessionid DESC")

    @staticmethod
    def get_colleges(loc_id=None):
        if loc_id:
            rows = DB.fetch_all("""
                SELECT pk_collegeid AS id, collegename + CASE WHEN ISNULL(collegecode,'')<>'' THEN ' (' + collegecode + ')' ELSE '' END AS name
                FROM SMS_College_Mst WHERE fk_locid = ? ORDER BY collegename
            """, [loc_id])
            if rows:
                return rows
        return DB.fetch_all("SELECT pk_collegeid AS id, collegename + CASE WHEN ISNULL(collegecode,'')<>'' THEN ' (' + collegecode + ')' ELSE '' END AS name FROM SMS_College_Mst ORDER BY collegename")

    @staticmethod
    def get_degrees():
        return DB.fetch_all("""
            SELECT pk_degreeid AS id,
                   degreename + CASE WHEN ISNULL(DegreeCode,'')<>'' THEN '  [' + DegreeCode + ']' ELSE '' END AS name,
                   degreename, ISNULL(isdepartmentreq, 0) AS is_dept_based
            FROM SMS_Degree_Mst
            WHERE degreename NOT LIKE '%---%'
            ORDER BY degreename
        """)

    @staticmethod
    def get_semesters():
        return DB.fetch_all("SELECT pk_semesterid AS id, semester_roman AS name, semesterorder FROM SMS_Semester_Mst ORDER BY semesterorder")

    @staticmethod
    def get_seat_types():
        return DB.fetch_all("SELECT pk_seatypeid AS id, seatype AS name FROM SMS_SeatType_Mst ORDER BY seatype")

    @staticmethod
    def get_departments():
        return DB.fetch_all("SELECT Pk_BranchId AS id, Branchname AS name FROM SMS_BranchMst ORDER BY Branchname")

    @staticmethod
    def get_categories():
        return DB.fetch_all("SELECT pk_catid AS id, category AS name FROM SMS_Category_Mst ORDER BY category")

    @staticmethod
    def get_fee_types():
        return DB.fetch_all("SELECT Pk_FeeTypeid AS id, FeeType AS name, ISNULL(IsSpecial, 0) AS is_special FROM FMS_FeeType_Mst ORDER BY FeeType")

    @staticmethod
    def get_fee_heads():
        return DB.fetch_all("""
            SELECT H.Pk_headid AS id, H.fk_FeeTypeid AS fee_type_id, H.HeadName AS name,
                   ISNULL(T.FeeType, '') AS fee_type_name,
                   ISNULL(H.ReportOrder, 0) AS report_order,
                   ISNULL(H.isRefundable, 0) AS is_refundable,
                   ISNULL(H.isFineType, 0) AS is_fine,
                   ISNULL(H.IsSpecific, 0) AS is_specific,
                   ISNULL(H.IsSecurityRefundable, 0) AS is_sec_refundable,
                   ISNULL(H.isexamfee, 0) AS is_exam_fee,
                   ISNULL(H.Amount, 0) AS amount
            FROM FMS_FeeHead_Mst H
            LEFT JOIN FMS_FeeType_Mst T ON H.fk_FeeTypeid = T.Pk_FeeTypeid
            ORDER BY H.HeadName
        """)

    @staticmethod
    def get_banks():
        return DB.fetch_all("SELECT Pk_BankId AS id, BankName AS name, ISNULL(BankAddress, '') AS address FROM FMS_Bank_Mst ORDER BY BankName")

    # ------------------------------------------------------------------
    # 1. FEE STRUCTURE CONFIGURATION (SMS_Degree_Mst.isdepartmentreq)
    # ------------------------------------------------------------------
    @staticmethod
    def get_structure_configs_paginated(page=1, per_page=10):
        offset = max(0, (page - 1) * per_page)
        total = DB.fetch_scalar("SELECT COUNT(*) FROM SMS_Degree_Mst WHERE degreename NOT LIKE '%---%'") or 0
        rows = DB.fetch_all(f"""
            SELECT pk_degreeid AS id,
                   degreename + CASE WHEN ISNULL(DegreeCode,'')<>'' THEN '  [' + DegreeCode + ']' ELSE '' END AS name,
                   ISNULL(isdepartmentreq, 0) AS is_dept_based
            FROM SMS_Degree_Mst
            WHERE degreename NOT LIKE '%---%'
            ORDER BY degreename
            OFFSET {offset} ROWS FETCH NEXT {per_page} ROWS ONLY
        """)
        return rows, int(total)

    @staticmethod
    def save_structure_config(degree_id, is_dept_based):
        did = safe_int(degree_id, 0)
        if not did:
            return False, 'Please select a Degree.'
        DB.execute("UPDATE SMS_Degree_Mst SET isdepartmentreq = ? WHERE pk_degreeid = ?", [1 if is_dept_based else 0, did])
        return True, 'Fee structure configuration updated successfully.'

    # ------------------------------------------------------------------
    # 2. FEE TYPE MASTER (FMS_FeeType_Mst)
    # ------------------------------------------------------------------
    @staticmethod
    def save_fee_type(data):
        pk_id = safe_int(data.get('pk_id'), 0)
        name = safe_str(data.get('fee_type'), 100)
        is_special = 1 if data.get('is_special') else 0
        if not name:
            return False, 'Fee Type is required.'
        dup = DB.fetch_scalar(
            "SELECT COUNT(*) FROM FMS_FeeType_Mst WHERE LOWER(LTRIM(RTRIM(FeeType))) = LOWER(?) AND Pk_FeeTypeid <> ?",
            [name, pk_id]
        )
        if dup:
            return False, 'Fee Type already exists.'
        if pk_id:
            DB.execute("UPDATE FMS_FeeType_Mst SET FeeType=?, IsSpecial=? WHERE Pk_FeeTypeid=?", [name, is_special, pk_id])
            return True, 'Fee Type updated successfully.'
        DB.execute("INSERT INTO FMS_FeeType_Mst (FeeType, IsSpecial, fk_collegeid) VALUES (?, ?, '0')", [name, is_special])
        return True, 'Fee Type saved successfully.'

    @staticmethod
    def delete_fee_type(pk_id):
        return DB.execute("DELETE FROM FMS_FeeType_Mst WHERE Pk_FeeTypeid = ?", [safe_int(pk_id, 0)])

    # ------------------------------------------------------------------
    # 3. FEE HEAD MASTER (FMS_FeeHead_Mst)
    # ------------------------------------------------------------------
    @staticmethod
    def get_fee_heads_paginated(page=1, per_page=10):
        offset = max(0, (page - 1) * per_page)
        total = DB.fetch_scalar("SELECT COUNT(*) FROM FMS_FeeHead_Mst") or 0
        rows = DB.fetch_all(f"""
            SELECT H.Pk_headid AS id, H.fk_FeeTypeid AS fee_type_id, H.HeadName AS name,
                   ISNULL(T.FeeType, '') AS fee_type_name,
                   ISNULL(H.ReportOrder, 0) AS report_order,
                   ISNULL(H.isRefundable, 0) AS is_refundable,
                   ISNULL(H.isFineType, 0) AS is_fine,
                   ISNULL(H.IsSpecific, 0) AS is_specific,
                   ISNULL(H.IsSecurityRefundable, 0) AS is_sec_refundable,
                   ISNULL(H.isexamfee, 0) AS is_exam_fee,
                   ISNULL(H.Amount, 0) AS amount
            FROM FMS_FeeHead_Mst H
            LEFT JOIN FMS_FeeType_Mst T ON H.fk_FeeTypeid = T.Pk_FeeTypeid
            ORDER BY H.HeadName
            OFFSET {offset} ROWS FETCH NEXT {per_page} ROWS ONLY
        """)
        return rows, int(total)

    @staticmethod
    def save_fee_head(data):
        pk_id = safe_int(data.get('pk_id'), 0)
        ft_id = safe_int(data.get('fee_type_id'), 0)
        name = safe_str(data.get('head_name'), 500)
        order = safe_int(data.get('report_order'), 1, 1, 999)
        is_ref = 1 if data.get('is_refundable') else 0
        is_fine = 1 if data.get('is_fine') else 0
        is_spec = 1 if data.get('is_specific') else 0
        is_sec = 1 if data.get('is_sec_refundable') else 0
        is_exm = 1 if data.get('is_exam_fee') else 0
        amt = safe_float(data.get('amount'), 0.0, 0.0)
        if not (ft_id and name):
            return False, 'Fee Type and Fee Head Name are required.'
        if pk_id:
            DB.execute("""
                UPDATE FMS_FeeHead_Mst
                SET fk_FeeTypeid=?, HeadName=?, ReportOrder=?, isRefundable=?, isFineType=?,
                    IsSpecific=?, IsSecurityRefundable=?, isexamfee=?, Amount=?
                WHERE Pk_headid=?
            """, [ft_id, name, order, is_ref, is_fine, is_spec, is_sec, is_exm, amt, pk_id])
            return True, 'Fee Head updated successfully.'
        DB.execute("""
            INSERT INTO FMS_FeeHead_Mst
                (fk_FeeTypeid, HeadName, CollectionMode, isRefundable, isFineType, IsSpecific,
                 Amount, ReportOrder, Iscertificate, IsMarried, Additional, IsActive,
                 IsSecurity, IsSecurityRefundable, isexamfee)
            VALUES (?, ?, 1, ?, ?, ?, ?, ?, 0, 0, 0, 1, 0, ?, ?)
        """, [ft_id, name, is_ref, is_fine, is_spec, amt, order, is_sec, is_exm])
        return True, 'Fee Head saved successfully.'

    @staticmethod
    def delete_fee_head(pk_id):
        return DB.execute("DELETE FROM FMS_FeeHead_Mst WHERE Pk_headid = ?", [safe_int(pk_id, 0)])

    # ------------------------------------------------------------------
    # 4. BANK MASTER (FMS_Bank_Mst)
    # ------------------------------------------------------------------
    @staticmethod
    def save_bank(data):
        pk_id = safe_int(data.get('pk_id'), 0)
        name = safe_str(data.get('bank_name'), 100)
        addr = safe_str(data.get('bank_address'), 500)
        if not name:
            return False, 'Bank Name is required.'
        if pk_id:
            DB.execute("UPDATE FMS_Bank_Mst SET BankName=?, BankAddress=? WHERE Pk_BankId=?", [name, addr, pk_id])
            return True, 'Bank updated successfully.'
        DB.execute("INSERT INTO FMS_Bank_Mst (BankName, BankAddress) VALUES (?, ?)", [name, addr])
        return True, 'Bank saved successfully.'

    @staticmethod
    def delete_bank(pk_id):
        return DB.execute("DELETE FROM FMS_Bank_Mst WHERE Pk_BankId = ?", [safe_int(pk_id, 0)])

    # ------------------------------------------------------------------
    # 5. FEE STRUCTURE (FMS_FeeStructure_Mst + FMS_FeeStructure_Dtls)
    # ------------------------------------------------------------------
    @staticmethod
    def get_fee_structures_paginated(page=1, per_page=10, session_id=0, degree_id=0):
        offset = max(0, (page - 1) * per_page)
        where = "WHERE 1=1"
        params = []
        if session_id:
            where += " AND M.SsessionId = ?"
            params.append(session_id)
        if degree_id:
            where += " AND M.DegreeId = ?"
            params.append(degree_id)
        total = DB.fetch_scalar(f"SELECT COUNT(*) FROM FMS_FeeStructure_Mst M {where}", params) or 0
        rows = DB.fetch_all(f"""
            SELECT M.Pk_stid AS id, M.SsessionId AS session_id, M.DegreeId AS degree_id,
                   M.Fk_Seatid AS seat_id, ISNULL(M.Fk_branchid, 0) AS branch_id,
                   ISNULL(M.isYear, 0) AS is_year,
                   ISNULL(SES.sessionname, '') AS sessionname,
                   ISNULL(D.degreename, '') + ' (' + ISNULL(ST.seatype, '') + ')'
                     + CASE WHEN ISNULL(B.Branchname, '') <> '' THEN ' ' + B.Branchname ELSE '' END AS degree_display,
                   (SELECT ISNULL(SUM(Amount), 0) FROM FMS_FeeStructure_Dtls WHERE Fk_stId = M.Pk_stid) AS total_amount
            FROM FMS_FeeStructure_Mst M
            LEFT JOIN SMS_AcademicSession_Mst SES ON M.SsessionId = SES.pk_sessionid
            LEFT JOIN SMS_Degree_Mst D ON M.DegreeId = D.pk_degreeid
            LEFT JOIN SMS_SeatType_Mst ST ON M.Fk_Seatid = ST.pk_seatypeid
            LEFT JOIN SMS_BranchMst B ON M.Fk_branchid = B.Pk_BranchId
            {where}
            ORDER BY M.Pk_stid DESC
            OFFSET {offset} ROWS FETCH NEXT {per_page} ROWS ONLY
        """, params)
        return rows, int(total)

    @staticmethod
    def get_fee_structure_details(st_id):
        return DB.fetch_all("""
            SELECT D.SemestereId AS semester_id, ISNULL(SM.semester_roman, CAST(D.SemestereId AS VARCHAR(10))) AS semester_name,
                   D.Headid AS head_id, ISNULL(H.HeadName, '') AS head_name, D.Amount AS amount
            FROM FMS_FeeStructure_Dtls D
            LEFT JOIN SMS_Semester_Mst SM ON D.SemestereId = SM.pk_semesterid
            LEFT JOIN FMS_FeeHead_Mst H ON D.Headid = H.Pk_headid
            WHERE D.Fk_stId = ? AND D.Amount > 0
            ORDER BY D.SemestereId, H.ReportOrder, H.HeadName
        """, [safe_int(st_id, 0)])

    @staticmethod
    def save_fee_structure(data):
        ses_id = safe_int(data.get('session_id'), 0)
        deg_id = safe_int(data.get('degree_id'), 0)
        seat_id = safe_int(data.get('seat_id'), 0)
        branch_id = safe_int(data.get('branch_id'), 0)
        is_year = 1 if str(data.get('collection_mode')) == '1' else 0
        sem_id = safe_int(data.get('semester_id'), 1, 1, 12)
        if not (ses_id and deg_id and seat_id):
            return False, 'Admitted Session, Degree Name, and Seat Type are required.'

        pk_id = safe_int(data.get('pk_id'), 0)
        if pk_id:
            DB.execute("""
                UPDATE FMS_FeeStructure_Mst
                SET SsessionId=?, DegreeId=?, Fk_Seatid=?, Fk_branchid=?, isYear=?
                WHERE Pk_stid=?
            """, [ses_id, deg_id, seat_id, branch_id, is_year, pk_id])
            st_id = pk_id
            DB.execute("DELETE FROM FMS_FeeStructure_Dtls WHERE Fk_stId=? AND SemestereId=?", [st_id, sem_id])
        else:
            DB.execute("""
                INSERT INTO FMS_FeeStructure_Mst (SsessionId, DegreeId, Fk_Seatid, LastDate, FineAmount, Nodays, Fk_branchid, isYear)
                VALUES (?, ?, ?, GETDATE(), 0, 0, ?, ?)
            """, [ses_id, deg_id, seat_id, branch_id, is_year])
            st_id = DB.fetch_scalar("SELECT MAX(Pk_stid) FROM FMS_FeeStructure_Mst WHERE SsessionId=? AND DegreeId=? AND Fk_Seatid=?", [ses_id, deg_id, seat_id])

        heads = FeeManagementModel.get_fee_heads()
        for h in heads:
            amt = safe_float(data.get(f"head_amt_{h['id']}"), 0.0, 0.0)
            if amt > 0:
                DB.execute("INSERT INTO FMS_FeeStructure_Dtls (Fk_stId, SemestereId, Headid, Amount) VALUES (?, ?, ?, ?)",
                           [st_id, sem_id, h['id'], amt])
        return True, f'Fee structure saved successfully (ID #{st_id}).'

    @staticmethod
    def delete_fee_structure(pk_id):
        sid = safe_int(pk_id, 0)
        DB.execute("DELETE FROM FMS_FeeStructure_Dtls WHERE Fk_stId = ?", [sid])
        return DB.execute("DELETE FROM FMS_FeeStructure_Mst WHERE Pk_stid = ?", [sid])

    # ------------------------------------------------------------------
    # 6. LATE FEE STRUCTURE (FMS_LateFeeStructure_Mst)
    # ------------------------------------------------------------------
    @staticmethod
    def get_late_fees_paginated(page=1, per_page=10):
        offset = max(0, (page - 1) * per_page)
        total = DB.fetch_scalar("SELECT COUNT(*) FROM FMS_LateFeeStructure_Mst") or 0
        rows = DB.fetch_all(f"""
            SELECT L.pk_lfsid AS id, L.fk_sessionid AS session_id, L.fk_degreeid AS degree_id,
                   L.fk_semesterid AS semester_id, ISNULL(L.fk_departmentid, 0) AS dept_id,
                   ISNULL(SES.sessionname, '') AS sessionname,
                   ISNULL(D.degreename, '') AS degreename,
                   ISNULL(SM.semester_roman, CAST(L.fk_semesterid AS VARCHAR(10))) AS semester_name,
                   ISNULL(L.fromdate, '') AS fromdate,
                   ISNULL(L.todate, '') AS todate
            FROM FMS_LateFeeStructure_Mst L
            LEFT JOIN SMS_AcademicSession_Mst SES ON L.fk_sessionid = SES.pk_sessionid
            LEFT JOIN SMS_Degree_Mst D ON L.fk_degreeid = D.pk_degreeid
            LEFT JOIN SMS_Semester_Mst SM ON L.fk_semesterid = SM.pk_semesterid
            ORDER BY L.pk_lfsid DESC
            OFFSET {offset} ROWS FETCH NEXT {per_page} ROWS ONLY
        """)
        return rows, int(total)

    @staticmethod
    def save_late_fee(data, user_id):
        pk_id = safe_int(data.get('pk_id'), 0)
        ses_id = safe_int(data.get('session_id'), 0)
        deg_id = safe_int(data.get('degree_id'), 0)
        sem_id = safe_int(data.get('semester_id'), 0)
        dept_id = safe_int(data.get('department_id'), 0)
        fdate = safe_str(data.get('from_date'), 15)
        tdate = safe_str(data.get('to_date'), 15)
        if not (ses_id and deg_id and sem_id and fdate and tdate):
            return False, 'Session, Degree, Class, Due Date, and Expiry Date are required.'
        now_s = datetime.now().strftime('%d/%b/%Y')
        uid = safe_str(user_id, 20)
        if pk_id:
            DB.execute("""
                UPDATE FMS_LateFeeStructure_Mst
                SET fk_sessionid=?, fk_degreeid=?, fk_semesterid=?, fk_departmentid=?, fromdate=?, todate=?
                WHERE pk_lfsid=?
            """, [ses_id, deg_id, sem_id, dept_id, fdate, tdate, pk_id])
            return True, 'Late Fee Structure updated successfully.'
        DB.execute("""
            INSERT INTO FMS_LateFeeStructure_Mst
                (fk_sessionid, fk_degreeid, fk_semesterid, fk_departmentid, fromdate, todate, createdby, createdon)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?)
        """, [ses_id, deg_id, sem_id, dept_id, fdate, tdate, uid, now_s])
        return True, 'Late Fee Structure saved successfully.'

    # ------------------------------------------------------------------
    # 7. EXAM FEE CONFIGURATION (FMS_ExamFeeConfigNew_MST)
    # ------------------------------------------------------------------
    @staticmethod
    def get_exam_fee_configs_paginated(page=1, per_page=10):
        offset = max(0, (page - 1) * per_page)
        total = DB.fetch_scalar("SELECT COUNT(*) FROM FMS_ExamFeeConfigNew_MST") or 0
        rows = DB.fetch_all(f"""
            SELECT E.Pk_EFID AS id, E.fk_sessionid AS session_id, E.fk_degreeid AS degree_id,
                   E.fk_semesterid AS semester_id, ISNULL(E.fk_departmentid, 0) AS dept_id,
                   ISNULL(SES.sessionname, '') AS sessionname,
                   ISNULL(D.degreename, '') AS degreename,
                   ISNULL(SM.semester_roman, CAST(E.fk_semesterid AS VARCHAR(10))) AS semester_name
            FROM FMS_ExamFeeConfigNew_MST E
            LEFT JOIN SMS_AcademicSession_Mst SES ON E.fk_sessionid = SES.pk_sessionid
            LEFT JOIN SMS_Degree_Mst D ON E.fk_degreeid = D.pk_degreeid
            LEFT JOIN SMS_Semester_Mst SM ON E.fk_semesterid = SM.pk_semesterid
            ORDER BY E.Pk_EFID DESC
            OFFSET {offset} ROWS FETCH NEXT {per_page} ROWS ONLY
        """)
        return rows, int(total)

    @staticmethod
    def save_exam_fee_config(data, user_id):
        pk_id = safe_int(data.get('pk_id'), 0)
        ses_id = safe_int(data.get('session_id'), 0)
        deg_id = safe_int(data.get('degree_id'), 0)
        sem_id = safe_int(data.get('semester_id'), 0)
        dept_id = safe_int(data.get('department_id'), 0)
        if not (ses_id and deg_id and sem_id):
            return False, 'Admitted Session, Degree Name, and Class are required.'
        now_s = datetime.now().strftime('%d/%b/%Y')
        uid = safe_str(user_id, 20)
        if pk_id:
            DB.execute("UPDATE FMS_ExamFeeConfigNew_MST SET fk_sessionid=?, fk_degreeid=?, fk_semesterid=?, fk_departmentid=? WHERE Pk_EFID=?",
                       [ses_id, deg_id, sem_id, dept_id, pk_id])
            return True, 'Exam Fee Configuration updated successfully.'
        DB.execute("""
            INSERT INTO FMS_ExamFeeConfigNew_MST (fk_sessionid, fk_degreeid, fk_semesterid, fk_departmentid, createdby, createdon)
            VALUES (?, ?, ?, ?, ?, ?)
        """, [ses_id, deg_id, sem_id, dept_id, uid, now_s])
        return True, 'Exam Fee Configuration saved successfully.'

    # ------------------------------------------------------------------
    # 8. FEE EXEMPTION DETAILS (FMS_Exemption_Mst + degree/dtls)
    # ------------------------------------------------------------------
    @staticmethod
    def get_exemptions_paginated(page=1, per_page=10):
        offset = max(0, (page - 1) * per_page)
        total = DB.fetch_scalar("SELECT COUNT(*) FROM FMS_Exemption_Mst") or 0
        rows = DB.fetch_all(f"""
            SELECT M.Pk_ExamId AS id, M.Fk_Sessionid AS session_id, M.Fk_CatId AS cat_id,
                   ISNULL(M.Gender, 'M') AS gender, ISNULL(M.Remarks, '') AS remarks,
                   ISNULL(SES.sessionname, '') + ' /' + ISNULL(C.category, '') + '/'
                   + CASE WHEN M.Gender='F' THEN 'Female' ELSE 'Male' END + '/ Degree : '
                   + ISNULL((SELECT STUFF((SELECT ',' + ISNULL(D.DegreeCode, D.degreename)
                                           FROM FMS_Exemption_degree_dtls ED
                                           INNER JOIN SMS_Degree_Mst D ON ED.Fk_degreeid = D.pk_degreeid
                                           WHERE ED.Fk_ExamId = M.Pk_ExamId
                                           FOR XML PATH('')), 1, 1, '')), '') AS details
            FROM FMS_Exemption_Mst M
            LEFT JOIN SMS_AcademicSession_Mst SES ON M.Fk_Sessionid = SES.pk_sessionid
            LEFT JOIN SMS_Category_Mst C ON M.Fk_CatId = C.pk_catid
            ORDER BY M.Pk_ExamId DESC
            OFFSET {offset} ROWS FETCH NEXT {per_page} ROWS ONLY
        """)
        return rows, int(total)

    @staticmethod
    def save_exemption(data, degree_ids):
        ses_id = safe_int(data.get('session_id'), 0)
        cat_id = safe_int(data.get('cat_id'), 0)
        gender = (safe_str(data.get('gender') or 'M', 1)).upper()
        remarks = safe_str(data.get('remarks'), 500)
        if not (ses_id and cat_id):
            return False, 'Admitted Session and Category are required.'
        DB.execute("""
            INSERT INTO FMS_Exemption_Mst (Fk_CatId, Gender, Fk_Sessionid, Remarks, DateCreated, DateUpdated)
            VALUES (?, ?, ?, ?, GETDATE(), GETDATE())
        """, [cat_id, gender, ses_id, remarks])
        ex_id = DB.fetch_scalar("SELECT MAX(Pk_ExamId) FROM FMS_Exemption_Mst WHERE Fk_CatId=? AND Fk_Sessionid=?", [cat_id, ses_id])
        for did in degree_ids:
            if str(did).isdigit():
                DB.execute("INSERT INTO FMS_Exemption_degree_dtls (Fk_ExamId, Fk_degreeid, DateUpdated) VALUES (?, ?, GETDATE())", [ex_id, int(did)])
        for h in FeeManagementModel.get_fee_heads():
            pct = safe_float(data.get(f"ex_pct_{h['id']}"), 0.0, 0.0, 100.0)
            if pct > 0:
                DB.execute("INSERT INTO FMS_Exemption_dtls (Fk_ExamId, FeeHeadId, Amount, DateUpdated) VALUES (?, ?, ?, GETDATE())", [ex_id, h['id'], pct])
        return True, f'Fee Exemption saved successfully (ID #{ex_id}).'

    @staticmethod
    def delete_exemption(pk_id):
        eid = safe_int(pk_id, 0)
        DB.execute("DELETE FROM FMS_Exemption_degree_dtls WHERE Fk_ExamId = ?", [eid])
        DB.execute("DELETE FROM FMS_Exemption_dtls WHERE Fk_ExamId = ?", [eid])
        return DB.execute("DELETE FROM FMS_Exemption_Mst WHERE Pk_ExamId = ?", [eid])

    # ------------------------------------------------------------------
    # 9. STUDENT LIST (FMS_StudentFacility_Dtls)
    # ------------------------------------------------------------------
    @staticmethod
    def get_student_list(filters):
        college_id = safe_int(filters.get('college_id'), 0)
        session_id = safe_int(filters.get('session_id'), 0)
        degree_id = safe_int(filters.get('degree_id'), 0)
        semester_id = safe_int(filters.get('semester_id'), 0)
        name = safe_str(filters.get('student_name'), 100)
        enroll = safe_str(filters.get('admission_no'), 50)
        if not (college_id or session_id or enroll or name):
            return []
        sql = """
            SELECT TOP 200 S.pk_sid, S.fullname,
                   COALESCE(NULLIF(LTRIM(RTRIM(S.enrollmentno)), ''), S.AdmissionNo) AS admission_no,
                   ISNULL(C.collegename, '') AS collegename,
                   ISNULL(D.degreename, '') AS degreename,
                   ISNULL(SM.semester_roman, '') AS semester_roman,
                   ISNULL(ST.seatype, '') AS seattype,
                   (SELECT COUNT(*) FROM FMS_StudentFacility_Dtls F WHERE F.fk_Sid = S.pk_sid) AS facility_count
            FROM SMS_Student_Mst S
            LEFT JOIN SMS_College_Mst C ON S.fk_collegeid = C.pk_collegeid
            LEFT JOIN SMS_Degree_Mst D ON S.fk_degreeid = D.pk_degreeid
            LEFT JOIN SMS_DegreeCycle_Mst DC ON S.fk_degreecycleidcurrent = DC.pk_degreecycleid
            LEFT JOIN SMS_Semester_Mst SM ON DC.fk_semesterid = SM.pk_semesterid
            LEFT JOIN SMS_SeatType_Mst ST ON S.fk_seattypeid = ST.pk_seatypeid
            WHERE ISNULL(S.IsRegCancel, 0) = 0
        """
        params = []
        if college_id:
            sql += " AND S.fk_collegeid = ?"
            params.append(college_id)
        if session_id:
            sql += " AND S.fk_adm_session = ?"
            params.append(session_id)
        if degree_id:
            sql += " AND S.fk_degreeid = ?"
            params.append(degree_id)
        if semester_id:
            sql += " AND DC.fk_semesterid = ?"
            params.append(semester_id)
        if name:
            sql += " AND S.fullname LIKE ?"
            params.append(f'%{name}%')
        if enroll:
            sql += " AND (S.enrollmentno LIKE ? OR S.AdmissionNo LIKE ?)"
            params.extend([f'%{enroll}%', f'%{enroll}%'])
        sql += " ORDER BY admission_no, S.fullname"
        return DB.fetch_all(sql, params)

    # ------------------------------------------------------------------
    # 10-11. FEE COLLECTION & FEE REFUND (FMS_Feecollection_Mst/Dtls)
    # ------------------------------------------------------------------
    @staticmethod
    def lookup_student_for_fee(admission_no):
        key = safe_str(admission_no, 50)
        if not key:
            return None, [], []
        stu = DB.fetch_one("""
            SELECT TOP 1 S.pk_sid, S.fullname,
                   COALESCE(NULLIF(LTRIM(RTRIM(S.enrollmentno)), ''), S.AdmissionNo) AS admission_no,
                   S.fk_collegeid, ISNULL(C.collegename, '') AS collegename,
                   S.fk_degreeid, ISNULL(D.degreename, '') AS degreename,
                   S.fk_adm_session, S.fk_curr_session, ISNULL(SES.sessionname, '') AS sessionname,
                   DC.fk_semesterid, ISNULL(SM.semester_roman, '') AS semester_roman,
                   S.fk_seattypeid, ISNULL(ST.seatype, '') AS seattype, S.fk_branchid
            FROM SMS_Student_Mst S
            LEFT JOIN SMS_College_Mst C ON S.fk_collegeid = C.pk_collegeid
            LEFT JOIN SMS_Degree_Mst D ON S.fk_degreeid = D.pk_degreeid
            LEFT JOIN SMS_AcademicSession_Mst SES ON S.fk_curr_session = SES.pk_sessionid
            LEFT JOIN SMS_DegreeCycle_Mst DC ON S.fk_degreecycleidcurrent = DC.pk_degreecycleid
            LEFT JOIN SMS_Semester_Mst SM ON DC.fk_semesterid = SM.pk_semesterid
            LEFT JOIN SMS_SeatType_Mst ST ON S.fk_seattypeid = ST.pk_seatypeid
            WHERE LTRIM(RTRIM(S.enrollmentno)) = ? OR LTRIM(RTRIM(S.AdmissionNo)) = ?
        """, [key, key])
        if not stu:
            return None, [], []

        # Lookup applicable fee structure heads (Degree + Admission Session + Seat Type [+ Department])
        due_heads = FeeManagementModel._structure_heads(stu, stu['fk_semesterid'] or 1)

        receipts = DB.fetch_all("""
            SELECT TOP 20 Pk_colId AS id, ISNULL(ReceptNo, '') AS receipt_no,
                   ISNULL(CAST(Fk_onlinePaymentId AS VARCHAR(30)), '') AS urn,
                   CONVERT(VARCHAR(10), Paydate, 103) AS pay_date,
                   ISNULL(PayMode, '') AS pay_mode,
                   ISNULL(Dueamt, 0) AS due_amt, ISNULL(Payamt, 0) AS pay_amt,
                   ISNULL(ExempAmt, 0) AS exemp_amt, ISNULL(TotalLateFine, 0) AS late_fine,
                   ISNULL(CollorRefund, 'C') AS coll_or_refund,
                   ISNULL(Iscancel, 0) AS is_cancel,
                   ISNULL(Remark, '') AS remark
            FROM FMS_Feecollection_Mst
            WHERE Fk_Sid = ?
            ORDER BY Pk_colId DESC
        """, [stu['pk_sid']])
        return stu, due_heads, receipts

    @staticmethod
    def _structure_id(stu):
        """Pick FMS_FeeStructure_Mst for Degree + Admission Session + Seat Type (+ Department when set)."""
        row = DB.fetch_one("""
            SELECT TOP 1 Pk_stid FROM FMS_FeeStructure_Mst
            WHERE DegreeId = ? AND SsessionId IN (?, ?)
            ORDER BY CASE WHEN SsessionId = ? THEN 0 ELSE 1 END,
                     CASE WHEN Fk_Seatid = ? THEN 0 WHEN Fk_Seatid IS NULL OR Fk_Seatid = 0 THEN 1 ELSE 2 END,
                     CASE WHEN Fk_branchid = ? THEN 0 WHEN Fk_branchid IS NULL OR Fk_branchid = 0 THEN 1 ELSE 2 END,
                     Pk_stid DESC
        """, [stu.get('fk_degreeid') or 0, stu.get('fk_adm_session') or 0, stu.get('fk_curr_session') or 0,
              stu.get('fk_adm_session') or 0, stu.get('fk_seattypeid') or 0, stu.get('fk_branchid') or 0])
        return row['Pk_stid'] if row else None

    @staticmethod
    def _structure_heads(stu, semester_id):
        """Applicable heads exactly as live FeeCollection.aspx computes the due:
        - Non-specific heads always apply; IsSpecific heads (hostel, cooler, misc...) only when the student opted
          that facility in Student List (FMS_StudentFacility_Dtls.facilitytype = head id) for current session/semester.
        - Category + Gender + Degree exemption (FMS_Exemption_*; Amount = % waiver) of the admission session.
        """
        st_id = FeeManagementModel._structure_id(stu)
        if not st_id:
            return []
        info = DB.fetch_one("SELECT fk_catid, LTRIM(RTRIM(ISNULL(gender, ''))) AS gender FROM SMS_Student_Mst WHERE pk_sid = ?",
                            [stu.get('pk_sid') or 0]) or {}
        ex_id = None
        if info.get('fk_catid'):
            ex = DB.fetch_one("""
                SELECT TOP 1 M.Pk_ExamId FROM FMS_Exemption_Mst M
                INNER JOIN FMS_Exemption_degree_dtls ED ON ED.Fk_ExamId = M.Pk_ExamId
                WHERE M.Fk_CatId = ? AND LTRIM(RTRIM(ISNULL(M.Gender, ''))) = ? AND ED.Fk_degreeid = ?
                  AND M.Fk_Sessionid IN (?, ?)
                ORDER BY CASE WHEN M.Fk_Sessionid = ? THEN 0 ELSE 1 END, M.Pk_ExamId DESC
            """, [info['fk_catid'], info.get('gender') or '', stu.get('fk_degreeid') or 0,
                  stu.get('fk_adm_session') or 0, stu.get('fk_curr_session') or 0, stu.get('fk_adm_session') or 0])
            ex_id = ex['Pk_ExamId'] if ex else None
        rows = DB.fetch_all("""
            SELECT D.Headid AS head_id, ISNULL(H.HeadName, '') AS head_name, D.Amount AS struct_amt,
                   ISNULL(H.isRefundable, 0) AS is_refundable, ISNULL(H.IsSpecific, 0) AS is_specific,
                   ISNULL(EX.Amount, 0) AS exempt_pct,
                   CASE WHEN F.facilitytype IS NULL THEN 0 ELSE 1 END AS opted
            FROM FMS_FeeStructure_Dtls D
            INNER JOIN FMS_FeeHead_Mst H ON D.Headid = H.Pk_headid
            LEFT JOIN FMS_Exemption_dtls EX ON EX.Fk_ExamId = ? AND EX.FeeHeadId = D.Headid
            OUTER APPLY (SELECT TOP 1 facilitytype FROM FMS_StudentFacility_Dtls
                         WHERE fk_Sid = ? AND fk_sessionid = ? AND fk_semesterid = ?
                           AND LTRIM(RTRIM(facilitytype)) = CAST(D.Headid AS VARCHAR(10))) F
            WHERE D.Fk_stId = ? AND D.SemestereId = ? AND D.Amount > 0
            ORDER BY ISNULL(H.ReportOrder, 999), H.HeadName
        """, [ex_id or 0, stu.get('pk_sid') or 0, stu.get('fk_curr_session') or 0, semester_id, st_id, semester_id])
        out = []
        for r in rows:
            if r['is_specific'] and not r['opted']:
                continue
            pct = min(max(float(r['exempt_pct'] or 0), 0.0), 100.0)
            amt = round(float(r['struct_amt'] or 0) * (100.0 - pct) / 100.0, 2)
            if amt <= 0:
                continue
            r['due_amt'] = amt
            out.append(r)
        return out

    @staticmethod
    def get_semester_paid_status(sid, session_id, semester_id):
        """Net amount already deposited (collections - refunds, non-cancelled) for sid/session/semester."""
        rows = DB.fetch_all("""
            SELECT ISNULL(ReceptNo, '') AS receipt_no, ISNULL(Payamt, 0) - ISNULL(TotalLateFine, 0) AS amt, ISNULL(CollorRefund, 'C') AS cr
            FROM FMS_Feecollection_Mst
            WHERE Fk_Sid = ? AND CsessionId = ? AND SemesterId = ? AND ISNULL(Iscancel, 0) = 0
            ORDER BY Pk_colId
        """, [sid, session_id, semester_id])
        paid = sum(float(r['amt']) for r in rows if r['cr'] == 'C')
        refunded = sum(float(r['amt']) for r in rows if r['cr'] == 'R')
        receipts = [r['receipt_no'] for r in rows if r['cr'] == 'C']
        return paid, refunded, receipts

    @staticmethod
    def _session_short(session_id):
        """'2025-2026' -> '25-26' (live receipt prefix)."""
        name = (DB.fetch_scalar("SELECT sessionname FROM SMS_AcademicSession_Mst WHERE pk_sessionid = ?", [session_id]) or '').strip()
        parts = [p.strip() for p in name.split('-') if p.strip()]
        if len(parts) == 2 and all(len(p) >= 2 for p in parts):
            return f"{parts[0][-2:]}-{parts[1][-2:]}"
        return datetime.now().strftime('%y')

    @staticmethod
    def save_fee_transaction(data, user_id, mode='C'):
        """Save a Fee Collection ('C') / Refund ('R') exactly like live FeeCollection.aspx:
        - Receipt No = '<yy-yy session>/<collegeid:05d>/<FMS_FeeRec_Dtl.pk_FeeRID>' (e.g. 25-26/00004/129507)
        - Head-wise rows in FMS_Feecollection_Dtls (amounts taken from Fee Structure, not the browser)
        - Blocks duplicate deposit for the same Session + Semester and refunds above the net deposit.
        """
        sid = safe_int(data.get('sid'), 0)
        pay_mode = safe_str(data.get('pay_mode') or 'C', 2).upper()
        if pay_mode not in ('C', 'D', 'O', 'P', 'B'):
            pay_mode = 'C'
        bank_id = safe_int(data.get('bank_id'), 0) or None
        draft_no = safe_str(data.get('draft_no'), 50)
        remark = safe_str(data.get('remark'), 250)
        late_fine = safe_float(data.get('late_fine'), 0.0, 0.0)
        exemp_amt = safe_float(data.get('exemp_amt'), 0.0, 0.0)
        req_amt = safe_float(data.get('pay_amt'), 0.0, 0.0)
        if not sid:
            return False, 'Please select a valid student.', None

        stu = DB.fetch_one("""
            SELECT S.pk_sid, S.fk_collegeid, S.fk_degreeid, S.fk_adm_session, S.fk_curr_session,
                   S.fk_seattypeid, S.fk_branchid, DC.fk_semesterid
            FROM SMS_Student_Mst S
            LEFT JOIN SMS_DegreeCycle_Mst DC ON S.fk_degreecycleidcurrent = DC.pk_degreecycleid
            WHERE S.pk_sid = ?
        """, [sid])
        if not stu:
            return False, 'Student not found.', None
        col_id = stu['fk_collegeid'] or 0
        deg_id = stu['fk_degreeid'] or 0
        ses_id = stu['fk_curr_session'] or 0
        sem_id = stu['fk_semesterid'] or 1
        if not (col_id and ses_id):
            return False, 'Student College / Current Session is not set. Fee cannot be processed.', None

        heads = FeeManagementModel._structure_heads(stu, sem_id)
        total_due = round(sum(float(h['due_amt'] or 0) for h in heads), 2)
        paid, refunded, prev_receipts = FeeManagementModel.get_semester_paid_status(sid, ses_id, sem_id)
        net_paid = round(paid - refunded, 2)

        if mode == 'C':
            if net_paid > 0 and (not heads or net_paid + exemp_amt >= total_due):
                return False, (f'Fee already deposited for this semester '
                               f'(Receipt No: {", ".join(prev_receipts)}). Duplicate collection is not allowed.'), None
            if not heads:
                return False, 'Fee Structure is not defined for this student (Degree / Session / Seat Type / Semester).', None
            balance = round(total_due - max(net_paid, 0), 2)
            if exemp_amt > balance:
                return False, f'Exemption amount cannot exceed balance due of Rs. {balance:.2f}.', None
            pay_amt = round(balance - exemp_amt + late_fine, 2)
            if pay_amt <= 0:
                return False, 'No amount is payable after exemption.', None
            # distribute: earlier part-payment first, then exemption, remainder is payable (report order)
            prev_left = max(net_paid, 0)
            ex_left = exemp_amt
            lines = []
            for h in heads:
                due = float(h['due_amt'] or 0)
                c_prev = min(due, prev_left)
                prev_left -= c_prev
                c_ex = min(due - c_prev, ex_left)
                ex_left -= c_ex
                lines.append([h['head_id'], due, round(due - c_prev - c_ex, 2), round(c_ex, 2), 0.0])
            if late_fine and lines:
                lines[0][4] = late_fine
                lines[0][2] = round(lines[0][2] + late_fine, 2)
            due_amt = total_due
        else:
            if net_paid <= 0:
                return False, 'No deposited fee found for this semester. Refund is not possible.', None
            refundable = [h for h in heads if h.get('is_refundable')]
            max_refund = round(min(net_paid, sum(float(h['due_amt'] or 0) for h in refundable) or net_paid), 2)
            pay_amt = round(req_amt, 2)
            if pay_amt <= 0:
                return False, 'Please enter a valid refund amount.', None
            if pay_amt > max_refund:
                return False, f'Refund amount cannot exceed refundable deposit of Rs. {max_refund:.2f}.', None
            lines, left = [], pay_amt
            for h in (refundable or heads):
                amt = min(float(h['due_amt'] or 0), left)
                left -= amt
                if amt > 0:
                    lines.append([h['head_id'], float(h['due_amt'] or 0), round(amt, 2), 0.0, 0.0])
            if left > 0.009 and lines:
                lines[-1][2] = round(lines[-1][2] + left, 2)
            due_amt = pay_amt
            late_fine = 0.0
            exemp_amt = 0.0

        prefix = f"{FeeManagementModel._session_short(ses_id)}/{int(col_id):05d}/"
        uid = safe_str(user_id, 15)
        conn = DB.get_connection()
        cur = conn.cursor()
        try:
            cur.execute("INSERT INTO FMS_FeeRec_Dtl (RecNo) VALUES (?); SELECT CAST(SCOPE_IDENTITY() AS BIGINT);", [prefix])
            cur.nextset()
            rec_seq = int(cur.fetchone()[0])
            receipt_no = f"{prefix}{rec_seq}"
            cur.execute("""
                INSERT INTO FMS_Feecollection_Mst
                    (ReceptNo, Fk_Sid, Collegeid, DegreeId, SemesterId, CsessionId, PayMode, Paydate,
                     Fk_Bankid, DraftNo, Dueamt, Payamt, ExempAmt, AdjestAmt, CollectionMode, CollorRefund,
                     Remark, Iscancel, Lastupdateby, Lastupdateddate, TotalLateFine)
                VALUES (?, ?, ?, ?, ?, ?, ?, GETDATE(), ?, ?, ?, ?, ?, 0, 1, ?, ?, 0, ?, GETDATE(), ?);
                SELECT CAST(SCOPE_IDENTITY() AS BIGINT);
            """, [receipt_no, sid, col_id, deg_id or None, sem_id, ses_id, pay_mode,
                  bank_id, draft_no, due_amt, pay_amt, exemp_amt, mode, remark, uid, late_fine])
            cur.nextset()
            col_pk = int(cur.fetchone()[0])
            for hid, due, amt, ex, fine in lines:
                cur.execute("""
                    INSERT INTO FMS_Feecollection_Dtls (Fk_colId, Fk_Headid, Dueamt, Payamt, ExempAmt, AdjestAmt, LateFine)
                    VALUES (?, ?, ?, ?, ?, 0, ?)
                """, [col_pk, hid, due, amt, ex, fine])
            conn.commit()
        except Exception:
            conn.rollback()
            raise
        return True, f"{'Refund' if mode == 'R' else 'Fee Collection'} saved successfully. Receipt No: {receipt_no}", col_pk

    # ------------------------------------------------------------------
    # 12. FEE CANCEL/REFUND APPROVAL (FMS_CancelRefund_Approval)
    # ------------------------------------------------------------------
    @staticmethod
    def get_cancel_refund_requests(filters):
        req_type = safe_str(filters.get('req_type'), 5).upper()
        sql = """
            SELECT TOP 150 A.pk_appid AS id, A.A_ReceptNo AS receipt_ref, A.fk_sid,
                   COALESCE(NULLIF(LTRIM(RTRIM(S.enrollmentno)), ''), S.AdmissionNo) AS admission_no,
                   ISNULL(S.fullname, '') AS student_name,
                   LTRIM(RTRIM(ISNULL(A.Receipt_Type, ''))) AS receipt_type,
                   ISNULL(A.Approval_status, 'P') AS status,
                   ISNULL(A.RequestedAmount, 0) AS requested_amt,
                   CONVERT(VARCHAR(10), A.Requested_on, 103) AS requested_on,
                   ISNULL(A.CancelationRemarks, '') AS remarks
            FROM FMS_CancelRefund_Approval A
            LEFT JOIN SMS_Student_Mst S ON A.fk_sid = S.pk_sid
            WHERE 1=1
        """
        params = []
        if req_type in ('C', 'R'):
            sql += " AND LTRIM(RTRIM(A.Receipt_Type)) = ?"
            params.append(req_type)
        if safe_int(filters.get('college_id'), 0):
            sql += " AND S.fk_collegeid = ?"
            params.append(safe_int(filters.get('college_id'), 0))
        if safe_int(filters.get('degree_id'), 0):
            sql += " AND S.fk_degreeid = ?"
            params.append(safe_int(filters.get('degree_id'), 0))
        sql += " ORDER BY A.pk_appid DESC"
        return DB.fetch_all(sql, params)

    @staticmethod
    def update_cancel_refund_status(app_id, status, user_id):
        aid = safe_int(app_id, 0)
        if not aid:
            return False, 'warning', 'Invalid approval request ID.'
        existing = DB.fetch_one(
            "SELECT pk_appid, ISNULL(Approval_status, 'P') AS st FROM FMS_CancelRefund_Approval WHERE pk_appid = ?",
            [aid],
        )
        if not existing:
            return False, 'warning', 'Cancel/Refund request record not found.'
        curr_st = (existing.get('st') or 'P').strip().upper()
        st = 'A' if status == 'A' else 'R'
        if curr_st == 'A':
            return False, 'warning', 'This request is already approved.'
        if curr_st == 'R':
            return False, 'warning', 'This request is already rejected.'
        DB.execute("""
            UPDATE FMS_CancelRefund_Approval
            SET Approval_status=?, Approved_By=?, Approved_on=GETDATE()
            WHERE pk_appid=?
        """, [st, safe_str(user_id, 50), aid])
        return True, 'success', f"Request {'Approved' if st == 'A' else 'Rejected'} successfully."

    # ------------------------------------------------------------------
    # 13-18. FEE REPORTS & ONLINE TRANSACTIONS
    # ------------------------------------------------------------------
    @staticmethod
    def get_collections_report(filters, headwise=False):
        from_dt = safe_date_iso(filters.get('from_date'))
        to_dt = safe_date_iso(filters.get('to_date'))
        session_id = safe_int(filters.get('session_id'), 0)
        college_id = safe_int(filters.get('college_id'), 0)
        degree_id = safe_int(filters.get('degree_id'), 0)
        department_id = safe_int(filters.get('department_id'), 0)
        semester_id = safe_int(filters.get('semester_id'), 0)
        receipt_for = safe_str(filters.get('receipt_for'), 2).upper()
        receipt_type = safe_str(filters.get('receipt_type'), 2).upper()
        pay_mode = safe_str(filters.get('pay_mode'), 5).upper()
        report_for = safe_str(filters.get('report_for'), 2).upper()
        receipt_no = safe_str(filters.get('receipt_no'), 50)
        stu_name = safe_str(filters.get('student_name'), 100)
        enroll = safe_str(filters.get('admission_no'), 50)

        where = "WHERE 1=1"
        params = []
        if from_dt:
            where += " AND M.Paydate >= ?"
            params.append(from_dt)
        if to_dt:
            where += " AND M.Paydate < DATEADD(day, 1, CAST(? AS DATE))"
            params.append(to_dt)
        if session_id:
            where += " AND M.CsessionId = ?"
            params.append(session_id)
        if college_id:
            where += " AND M.Collegeid = ?"
            params.append(college_id)
        if degree_id:
            where += " AND M.DegreeId = ?"
            params.append(degree_id)
        if department_id:
            where += " AND S.fk_branchid = ?"
            params.append(department_id)
        if semester_id:
            where += " AND M.SemesterId = ?"
            params.append(semester_id)
        if receipt_for in ('C', 'R'):
            where += " AND M.CollorRefund = ?"
            params.append(receipt_for)
        if receipt_type == 'N':
            where += " AND ISNULL(M.Iscancel, 0) = 0"
        elif receipt_type == 'C':
            where += " AND ISNULL(M.Iscancel, 0) = 1"
        if pay_mode:
            where += " AND M.PayMode = ?"
            params.append(pay_mode)
        if receipt_no:
            where += " AND M.ReceptNo LIKE ?"
            params.append(f'%{receipt_no}%')
        if stu_name:
            where += " AND S.fullname LIKE ?"
            params.append(f'%{stu_name}%')
        if enroll:
            where += " AND (S.enrollmentno LIKE ? OR S.AdmissionNo LIKE ?)"
            params.extend([f'%{enroll}%', f'%{enroll}%'])

        if headwise:
            return DB.fetch_all(f"""
                SELECT H.HeadName AS head_name, ISNULL(T.FeeType, '') AS fee_type,
                       COUNT(DISTINCT M.Pk_colId) AS receipt_count,
                       SUM(ISNULL(D.Dueamt, 0)) AS total_due,
                       SUM(ISNULL(D.Payamt, 0)) AS total_paid,
                       SUM(ISNULL(D.ExempAmt, 0)) AS total_exempt,
                       SUM(ISNULL(D.LateFine, 0)) AS total_fine
                FROM FMS_Feecollection_Mst M
                INNER JOIN FMS_Feecollection_Dtls D ON M.Pk_colId = D.Fk_colId
                INNER JOIN FMS_FeeHead_Mst H ON D.Fk_Headid = H.Pk_headid
                LEFT JOIN FMS_FeeType_Mst T ON H.fk_FeeTypeid = T.Pk_FeeTypeid
                LEFT JOIN SMS_Student_Mst S ON M.Fk_Sid = S.pk_sid
                {where}
                GROUP BY H.HeadName, T.FeeType
                HAVING SUM(ISNULL(D.Payamt, 0)) > 0 OR SUM(ISNULL(D.Dueamt, 0)) > 0
                ORDER BY total_paid DESC
            """, params)

        if report_for == 'S':
            return DB.fetch_all(f"""
                SELECT TOP 500 MIN(M.Pk_colId) AS id,
                       CAST(COUNT(*) AS VARCHAR(10)) + ' Receipt(s)' AS receipt_no,
                       CONVERT(VARCHAR(10), MAX(M.Paydate), 103) AS pay_date,
                       COALESCE(NULLIF(LTRIM(RTRIM(S.enrollmentno)), ''), S.AdmissionNo) AS admission_no,
                       ISNULL(S.fullname, '') AS student_name,
                       ISNULL(D.degreename, '') AS degreename,
                       MAX(ISNULL(M.PayMode, '')) AS pay_mode,
                       SUM(ISNULL(M.Dueamt, 0)) AS due_amt,
                       SUM(ISNULL(M.Payamt, 0)) AS pay_amt,
                       SUM(ISNULL(M.ExempAmt, 0)) AS exemp_amt,
                       SUM(ISNULL(M.TotalLateFine, 0)) AS late_fine,
                       MAX(ISNULL(M.CollorRefund, 'C')) AS coll_or_refund,
                       MAX(CAST(ISNULL(M.Iscancel, 0) AS INT)) AS is_cancel
                FROM FMS_Feecollection_Mst M
                LEFT JOIN SMS_Student_Mst S ON M.Fk_Sid = S.pk_sid
                LEFT JOIN SMS_Degree_Mst D ON M.DegreeId = D.pk_degreeid
                {where}
                GROUP BY S.pk_sid, S.enrollmentno, S.AdmissionNo, S.fullname, D.degreename
                ORDER BY admission_no, student_name
            """, params)

        return DB.fetch_all(f"""
            SELECT TOP 300 M.Pk_colId AS id, ISNULL(M.ReceptNo, '') AS receipt_no,
                   CONVERT(VARCHAR(10), M.Paydate, 103) AS pay_date,
                   COALESCE(NULLIF(LTRIM(RTRIM(S.enrollmentno)), ''), S.AdmissionNo) AS admission_no,
                   ISNULL(S.fullname, '') AS student_name,
                   ISNULL(D.degreename, '') AS degreename,
                   ISNULL(M.PayMode, '') AS pay_mode,
                   ISNULL(M.Dueamt, 0) AS due_amt,
                   ISNULL(M.Payamt, 0) AS pay_amt,
                   ISNULL(M.ExempAmt, 0) AS exemp_amt,
                   ISNULL(M.TotalLateFine, 0) AS late_fine,
                   ISNULL(M.CollorRefund, 'C') AS coll_or_refund,
                   ISNULL(M.Iscancel, 0) AS is_cancel
            FROM FMS_Feecollection_Mst M
            LEFT JOIN SMS_Student_Mst S ON M.Fk_Sid = S.pk_sid
            LEFT JOIN SMS_Degree_Mst D ON M.DegreeId = D.pk_degreeid
            {where}
            ORDER BY M.Pk_colId DESC
        """, params)

    @staticmethod
    def get_receipt_full_details(col_id):
        """Fetch complete receipt header + non-zero head breakdown ordered by ReportOrder
        matching live https://hauiums.in/FMS/FORMS/Recept.aspx and FeeCollection_View.aspx."""
        cid = safe_int(col_id, 0)
        if not cid:
            return None
        row = DB.fetch_one("""
            SELECT M.Pk_colId AS id,
                   ISNULL(M.ReceptNo, '') AS receipt_no,
                   M.Paydate,
                   CONVERT(VARCHAR(10), M.Paydate, 103) AS pay_date,
                   COALESCE(NULLIF(LTRIM(RTRIM(S.enrollmentno)), ''), S.AdmissionNo, '') AS enrollment_no,
                   ISNULL(S.fullname, '') AS student_name,
                   ISNULL(C.collegename, '') AS collegename,
                   ISNULL(D.degreename, '') AS degreename,
                   LTRIM(RTRIM(ISNULL(SEM.semester_roman, ''))) AS semester_roman,
                   ISNULL(Y.dgyearorder, 0) AS year_order,
                   ISNULL(Y.degreeyear_char, '') AS year_char,
                   ISNULL(SES.sessionname, '') AS sessionname,
                   LTRIM(RTRIM(ISNULL(M.PayMode, ''))) AS pay_mode,
                   M.Fk_onlinePaymentId AS urn,
                   ISNULL(M.DraftNo, '') AS draft_no,
                   ISNULL(M.Dueamt, 0) AS due_amt,
                   ISNULL(M.Payamt, 0) AS pay_amt,
                   ISNULL(M.ExempAmt, 0) AS exemp_amt,
                   ISNULL(M.TotalLateFine, 0) AS late_fine,
                   ISNULL(M.CollorRefund, 'C') AS coll_or_refund,
                   ISNULL(M.Iscancel, 0) AS is_cancel,
                   ISNULL(M.Remark, '') AS remarks
            FROM FMS_Feecollection_Mst M
            LEFT JOIN SMS_Student_Mst S ON M.Fk_Sid = S.pk_sid
            LEFT JOIN SMS_College_Mst C ON M.Collegeid = C.pk_collegeid
            LEFT JOIN SMS_Degree_Mst D ON M.DegreeId = D.pk_degreeid
            LEFT JOIN SMS_Semester_Mst SEM ON M.SemesterId = SEM.pk_semesterid
            LEFT JOIN SMS_DegreeYear_Mst Y ON SEM.fk_degreeyearid = Y.pk_degreeyearid
            LEFT JOIN SMS_AcademicSession_Mst SES ON M.CsessionId = SES.pk_sessionid
            WHERE M.Pk_colId = ?
        """, [cid])
        if not row:
            return None

        dtls = DB.fetch_all("""
            SELECT H.HeadName AS head_name,
                   ISNULL(D.Dueamt, 0) AS due_amt,
                   ISNULL(D.LateFine, 0) AS late_fine,
                   ISNULL(D.Payamt, 0) AS pay_amt
            FROM FMS_Feecollection_Dtls D
            INNER JOIN FMS_FeeHead_Mst H ON D.Fk_Headid = H.Pk_headid
            WHERE D.Fk_colId = ?
              AND (ISNULL(D.Payamt, 0) <> 0 OR ISNULL(D.LateFine, 0) <> 0 OR ISNULL(D.Dueamt, 0) <> 0)
            ORDER BY ISNULL(H.ReportOrder, 999), H.Pk_headid
        """, [cid])

        def _fmt_n(v):
            f = float(v or 0)
            return str(int(round(f))) if abs(f - round(f)) < 1e-6 else f'{f:.2f}'

        items = []
        tot_due_h = 0.0
        tot_fine_h = 0.0
        for d in dtls:
            amt = float(d.get('pay_amt') or 0)
            due = float(d.get('due_amt') or 0)
            fine = float(d.get('late_fine') or 0)
            if amt == 0 and fine == 0 and due == 0:
                continue
            tot_due_h += due
            tot_fine_h += fine
            items.append({
                'head_name': d.get('head_name') or '',
                'due_amt': due,
                'late_fine': fine,
                'amount': amt,
                'due_fmt': _fmt_n(due),
                'fine_fmt': _fmt_n(fine),
                'amount_fmt': _fmt_n(amt),
            })

        pm = (row.get('pay_mode') or '').upper().strip()
        pm_short = {'C': 'Cash', 'D': 'Draft', 'B': 'Cash + Draft', 'O': 'Online', 'P': 'POS'}.get(pm, pm or 'Cash')
        pm_full = {'C': 'Cash', 'D': 'Draft', 'B': 'Cash + Draft', 'O': 'Online (DEBIT/CREDIT CARD)', 'P': 'POS'}.get(pm, pm or 'Cash')

        yr_ord = int(row.get('year_order') or 0)
        yr_map = {1: 'Ist year', 2: 'IInd year', 3: 'IIIrd year', 4: 'IVth year', 5: 'Vth year', 6: 'VIth year'}
        year_label = yr_map.get(yr_ord, f"{row.get('year_char')} year".strip() if row.get('year_char') else '')

        pdt = row.get('Paydate')
        pay_date_long = pdt.strftime('%d %b %Y') if hasattr(pdt, 'strftime') else (row.get('pay_date') or '')

        from app.fee_receipt_pdf import amount_to_indian_words
        pay_amt = float(row.get('pay_amt') or 0)
        return {
            'id': row['id'],
            'receipt_no': row['receipt_no'],
            'pay_date': row['pay_date'] or '',
            'pay_date_long': pay_date_long,
            'enrollment_no': row['enrollment_no'],
            'student_name': row['student_name'],
            'collegename': row['collegename'],
            'degreename': row['degreename'],
            'semester_roman': row['semester_roman'],
            'year_label': year_label,
            'sessionname': row['sessionname'],
            'pay_mode': pm,
            'pay_mode_label': pm_short,
            'pay_mode_full': pm_full,
            'urn': str(row['urn']) if row.get('urn') else '',
            'draft_no': row['draft_no'],
            'due_amt': float(row.get('due_amt') or 0),
            'pay_amt': pay_amt,
            'exemp_amt': float(row.get('exemp_amt') or 0),
            'late_fine': float(row.get('late_fine') or 0),
            'total_due_heads': tot_due_h,
            'total_fine_heads': tot_fine_h,
            'coll_or_refund': row['coll_or_refund'],
            'is_cancel': bool(row['is_cancel']),
            'remarks': row['remarks'],
            'amount_words': amount_to_indian_words(pay_amt),
            'items': items,
        }

    @staticmethod
    def get_student_dues(filters):
        session_id = safe_int(filters.get('session_id'), 0)
        college_id = safe_int(filters.get('college_id'), 0)
        degree_id = safe_int(filters.get('degree_id'), 0)
        department_id = safe_int(filters.get('department_id'), 0)
        semester_id = safe_int(filters.get('semester_id'), 0)
        enroll = safe_str(filters.get('admission_no'), 50)
        stu_name = safe_str(filters.get('student_name'), 100)
        if not (session_id or college_id or degree_id or department_id or semester_id or enroll or stu_name):
            return []
        sql = """
            SELECT TOP 500 S.pk_sid,
                   COALESCE(NULLIF(LTRIM(RTRIM(S.enrollmentno)), ''), S.AdmissionNo) AS admission_no,
                   S.fullname AS student_name,
                   ISNULL(D.degreename, '') AS degreename,
                   LTRIM(RTRIM(ISNULL(SM.semester_roman, ''))) AS semester_roman,
                   ISNULL(DUE.amt, 0) AS total_due,
                   ISNULL(PD.paid, 0) - ISNULL(PD.refunded, 0) AS total_paid,
                   ISNULL(PD.exempt, 0) AS total_exempt,
                   CASE WHEN ISNULL(DUE.amt, 0) - (ISNULL(PD.paid, 0) - ISNULL(PD.refunded, 0)) - ISNULL(PD.exempt, 0) > 0
                        THEN ISNULL(DUE.amt, 0) - (ISNULL(PD.paid, 0) - ISNULL(PD.refunded, 0)) - ISNULL(PD.exempt, 0)
                        ELSE 0 END AS balance_due
            FROM SMS_Student_Mst S
            LEFT JOIN SMS_Degree_Mst D ON S.fk_degreeid = D.pk_degreeid
            LEFT JOIN SMS_DegreeCycle_Mst DC ON S.fk_degreecycleidcurrent = DC.pk_degreecycleid
            LEFT JOIN SMS_Semester_Mst SM ON DC.fk_semesterid = SM.pk_semesterid
            OUTER APPLY (
                SELECT TOP 1 FS.Pk_stid FROM FMS_FeeStructure_Mst FS
                WHERE FS.DegreeId = S.fk_degreeid AND FS.SsessionId IN (S.fk_adm_session, S.fk_curr_session)
                ORDER BY CASE WHEN FS.SsessionId = S.fk_adm_session THEN 0 ELSE 1 END,
                         CASE WHEN FS.Fk_Seatid = S.fk_seattypeid THEN 0 WHEN ISNULL(FS.Fk_Seatid, 0) = 0 THEN 1 ELSE 2 END,
                         CASE WHEN FS.Fk_branchid = S.fk_branchid THEN 0 WHEN ISNULL(FS.Fk_branchid, 0) = 0 THEN 1 ELSE 2 END,
                         FS.Pk_stid DESC
            ) ST
            OUTER APPLY (
                SELECT TOP 1 EM.Pk_ExamId FROM FMS_Exemption_Mst EM
                INNER JOIN FMS_Exemption_degree_dtls ED ON ED.Fk_ExamId = EM.Pk_ExamId
                WHERE EM.Fk_CatId = S.fk_catid AND LTRIM(RTRIM(ISNULL(EM.Gender, ''))) = LTRIM(RTRIM(ISNULL(S.gender, '')))
                  AND ED.Fk_degreeid = S.fk_degreeid AND EM.Fk_Sessionid IN (S.fk_adm_session, S.fk_curr_session)
                ORDER BY CASE WHEN EM.Fk_Sessionid = S.fk_adm_session THEN 0 ELSE 1 END, EM.Pk_ExamId DESC
            ) EXM
            OUTER APPLY (
                SELECT SUM(FD.Amount * (100.0 - CASE WHEN ISNULL(EX.Amount, 0) > 100 THEN 100 ELSE ISNULL(EX.Amount, 0) END) / 100.0) AS amt
                FROM FMS_FeeStructure_Dtls FD
                INNER JOIN FMS_FeeHead_Mst FH ON FH.Pk_headid = FD.Headid
                LEFT JOIN FMS_Exemption_dtls EX ON EX.Fk_ExamId = EXM.Pk_ExamId AND EX.FeeHeadId = FD.Headid
                WHERE FD.Fk_stId = ST.Pk_stid AND FD.SemestereId = DC.fk_semesterid AND FD.Amount > 0
                  AND (ISNULL(FH.IsSpecific, 0) = 0 OR EXISTS (
                        SELECT 1 FROM FMS_StudentFacility_Dtls SF
                        WHERE SF.fk_Sid = S.pk_sid AND SF.fk_sessionid = S.fk_curr_session AND SF.fk_semesterid = DC.fk_semesterid
                          AND LTRIM(RTRIM(SF.facilitytype)) = CAST(FD.Headid AS VARCHAR(10))))
            ) DUE
            OUTER APPLY (
                SELECT SUM(CASE WHEN M.CollorRefund = 'C' THEN ISNULL(M.Payamt, 0) - ISNULL(M.TotalLateFine, 0) ELSE 0 END) AS paid,
                       SUM(CASE WHEN M.CollorRefund = 'R' THEN ISNULL(M.Payamt, 0) ELSE 0 END) AS refunded,
                       SUM(CASE WHEN M.CollorRefund = 'C' THEN ISNULL(M.ExempAmt, 0) ELSE 0 END) AS exempt
                FROM FMS_Feecollection_Mst M
                WHERE M.Fk_Sid = S.pk_sid AND M.CsessionId = S.fk_curr_session AND M.SemesterId = DC.fk_semesterid
                  AND ISNULL(M.Iscancel, 0) = 0
            ) PD
            WHERE ISNULL(S.IsRegCancel, 0) = 0 AND ISNULL(S.isdgcompleted, 0) = 0
        """
        params = []
        if college_id:
            sql += " AND S.fk_collegeid = ?"
            params.append(college_id)
        if degree_id:
            sql += " AND S.fk_degreeid = ?"
            params.append(degree_id)
        if department_id:
            sql += " AND S.fk_branchid = ?"
            params.append(department_id)
        if semester_id:
            sql += " AND DC.fk_semesterid = ?"
            params.append(semester_id)
        if session_id:
            sql += " AND S.fk_curr_session = ?"
            params.append(session_id)
        if enroll:
            sql += " AND (S.enrollmentno LIKE ? OR S.AdmissionNo LIKE ?)"
            params.extend([f'%{enroll}%', f'%{enroll}%'])
        if stu_name:
            sql += " AND S.fullname LIKE ?"
            params.append(f'%{stu_name}%')
        sql += " ORDER BY balance_due DESC, admission_no"
        return DB.fetch_all(sql, params)

    @staticmethod
    def get_online_transactions(enroll_no):
        key = safe_str(enroll_no, 50)
        if not key:
            return None, []
        stu = DB.fetch_one("""
            SELECT TOP 1 S.pk_sid, S.fullname,
                   COALESCE(NULLIF(LTRIM(RTRIM(S.enrollmentno)), ''), S.AdmissionNo) AS admission_no,
                   ISNULL(D.degreename, '') AS degreename,
                   ISNULL(C.collegename, '') AS collegename
            FROM SMS_Student_Mst S
            LEFT JOIN SMS_Degree_Mst D ON S.fk_degreeid = D.pk_degreeid
            LEFT JOIN SMS_College_Mst C ON S.fk_collegeid = C.pk_collegeid
            WHERE LTRIM(RTRIM(S.enrollmentno)) = ? OR LTRIM(RTRIM(S.AdmissionNo)) = ?
        """, [key, key])
        if not stu:
            return None, []
        txns = DB.fetch_all("""
            SELECT TOP 100 P.Pk_onlinePaymentId AS id,
                   P.Pk_onlinePaymentId AS pay_req_no,
                   ISNULL(P.TransactionId, '') AS txn_id,
                   ISNULL(P.MerchantRefNo, '') AS ref_no,
                   ISNULL(P.Amount, P.ProceedAmount) AS amount,
                   ISNULL(P.Mode, '') AS mode,
                   ISNULL(P.ResponseCode, '') AS resp_code,
                   ISNULL(P.ResponseMessage, '') AS resp_msg,
                   CONVERT(VARCHAR(20), ISNULL(P.InitiateTime, P.DateCreated), 100) AS initiate_time,
                   CONVERT(VARCHAR(20), P.RespondTime, 100) AS respond_time,
                   CONVERT(VARCHAR(19), P.DateCreated, 120) AS created_at,
                   (SELECT TOP 1 M.Pk_colId FROM FMS_Feecollection_Mst M WHERE M.Fk_onlinePaymentId = P.Pk_onlinePaymentId ORDER BY M.Pk_colId DESC) AS receipt_id
            FROM PA_OnlinePayment_Detail P
            WHERE P.Fk_regId = ? OR P.Pk_onlinePaymentId IN (
                SELECT Fk_onlinePaymentId FROM FMS_Feecollection_Mst WHERE Fk_Sid = ? AND Fk_onlinePaymentId IS NOT NULL
            )
            ORDER BY P.Pk_onlinePaymentId DESC
        """, [stu['pk_sid'], stu['pk_sid']])
        return stu, txns
