"""
Extended Establishment Module (Module 72) Models for exact live ERP parity.
Covers all 12 missing live Establishment masters, transactions, and reports:
1. Check List Master (sal_checklist_mst)
2. Create Committee Member (Est_CommitteeType_Mst + Est_CommitteeType_Dtl)
3. Recruitment Employee Import (SAL_Employee_Mst + SAL_FirstAppointment_Details)
4. SAR Category Master (SAR_Category_Mst + SAR_Category_Details)
5. SAR Activity Master (SAR_Activity_Mst)
6. SAR Grade Master (SAR_Grade_Mst)
7. SAR Employee Master (SAR_Employee_Mst)
8. Check List Details (Sal_Emp_CheckList_Mst + Sal_Emp_CheckList_Dtl)
9. Employee Service Book Report (multi-table digitized service book)
10. Establishment OfficeWise Report (DDO/Office employee strength & roster)
11. Organisation Data (Campus -> Controlling Office -> DDO -> Department hierarchy)
12. Generate Seniority List (Probation Period / Departmental Exam / DOJ Seniority)

All SQL queries are 100% parameterized (OWASP A03 Zero Injection).
"""
from datetime import datetime
from app.db import DB
from app.security import safe_str, safe_int, safe_float, safe_date_iso, date_id_15


SAR_ACTIVITY_TYPES = [
    {'id': 1, 'name': 'Plan'},
    {'id': 2, 'name': 'Teaching'},
    {'id': 3, 'name': 'Research'},
    {'id': 4, 'name': 'Extension'},
    {'id': 5, 'name': 'Others'},
]
SAR_ACTIVITY_TYPE_MAP = {t['id']: t['name'] for t in SAR_ACTIVITY_TYPES}


class EstablishmentExtModel:
    # ==========================================================================
    # 1. CHECK LIST MASTER (sal_checklist_mst)
    # ==========================================================================
    @staticmethod
    def get_checklists():
        return DB.fetch_all("""
            SELECT pk_id, question, displayorder,
                   CONVERT(varchar, InsertDate, 103) as ins_date
            FROM sal_checklist_mst
            ORDER BY pk_id ASC
        """)

    @staticmethod
    def get_checklist_by_id(pk_id):
        return DB.fetch_one("SELECT * FROM sal_checklist_mst WHERE pk_id = ?", [safe_int(pk_id)])

    @staticmethod
    def save_checklist(form, user_id):
        question = safe_str(form.get('question'), 500)
        order_no = safe_int(form.get('displayorder'), 1, 0, 9999)
        edit_id = safe_int(form.get('pk_id'), 0)
        if not question:
            raise ValueError("Question is required.")
        if edit_id:
            return DB.execute("""
                UPDATE sal_checklist_mst
                SET question = ?, displayorder = ?, UpdateUserId = ?, UpdateDate = GETDATE()
                WHERE pk_id = ?
            """, [question, order_no, user_id, edit_id])
        return DB.execute("""
            INSERT INTO sal_checklist_mst (question, displayorder, InsertUserId, UpdateUserId, InsertDate, UpdateDate)
            VALUES (?, ?, ?, ?, GETDATE(), GETDATE())
        """, [question, order_no, user_id, user_id])

    @staticmethod
    def delete_checklist(pk_id):
        return DB.execute("DELETE FROM sal_checklist_mst WHERE pk_id = ?", [safe_int(pk_id)])

    # ==========================================================================
    # 2. CREATE COMMITTEE MEMBER (Est_CommitteeType_Mst + Est_CommitteeType_Dtl)
    # ==========================================================================
    @staticmethod
    def get_committees():
        rows = DB.fetch_all("""
            SELECT M.pk_Commid, M.CommitteeType, M.Remarks,
                   CONVERT(varchar, M.InsertDate, 103) as ins_date,
                   (SELECT COUNT(*) FROM Est_CommitteeType_Dtl D WHERE D.fk_Commid = M.pk_Commid) as member_count,
                   (SELECT TOP 1 E.empname FROM Est_CommitteeType_Dtl D
                    INNER JOIN SAL_Employee_Mst E ON D.fk_empid = E.pk_empid
                    WHERE D.fk_Commid = M.pk_Commid AND D.IsChairman = 1) as chairman_name
            FROM Est_CommitteeType_Mst M
            ORDER BY M.CommitteeType
        """)
        return rows

    @staticmethod
    def get_committee_by_id(comm_id):
        cid = safe_int(comm_id)
        mst = DB.fetch_one("SELECT * FROM Est_CommitteeType_Mst WHERE pk_Commid = ?", [cid])
        if not mst:
            return None
        members = DB.fetch_all("""
            SELECT D.pk_CommDtlid, D.fk_empid, D.IsChairman,
                   E.empcode, E.empname, DS.designation, DP.description as department
            FROM Est_CommitteeType_Dtl D
            LEFT JOIN SAL_Employee_Mst E ON D.fk_empid = E.pk_empid
            LEFT JOIN SAL_Designation_Mst DS ON E.fk_desgid = DS.pk_desgid
            LEFT JOIN Department_Mst DP ON E.fk_deptid = DP.pk_deptid
            WHERE D.fk_Commid = ?
            ORDER BY D.IsChairman DESC, E.empname
        """, [cid])
        return {'master': mst, 'members': members}

    @staticmethod
    def save_committee(form, user_id):
        ctype = safe_str(form.get('CommitteeType'), 200)
        remarks = safe_str(form.get('Remarks'), 500)
        edit_id = safe_int(form.get('pk_Commid'), 0)
        member_ids = [safe_str(e, 30) for e in form.getlist('member_emp_id[]') if safe_str(e, 30)]
        chair_flags = form.getlist('member_is_chair[]')
        if not ctype:
            raise ValueError("Committee Type is required.")
        if edit_id:
            DB.execute("""
                UPDATE Est_CommitteeType_Mst
                SET CommitteeType = ?, Remarks = ?, UpdateUserId = ?, UpdateDate = GETDATE()
                WHERE pk_Commid = ?
            """, [ctype, remarks, user_id, edit_id])
            comm_id = edit_id
            DB.execute("DELETE FROM Est_CommitteeType_Dtl WHERE fk_Commid = ?", [comm_id])
        else:
            DB.execute("""
                INSERT INTO Est_CommitteeType_Mst (CommitteeType, Remarks, InsertUserId, UpdateUserId, InsertDate, UpdateDate)
                VALUES (?, ?, ?, ?, GETDATE(), GETDATE())
            """, [ctype, remarks, user_id, user_id])
            comm_id = DB.fetch_scalar("SELECT MAX(pk_Commid) FROM Est_CommitteeType_Mst WHERE CommitteeType = ?", [ctype])

        seen = set()
        for i, eid in enumerate(member_ids):
            if eid in seen:
                continue
            seen.add(eid)
            is_ch = 1 if (i < len(chair_flags) and str(chair_flags[i]) in ('1', 'Y', 'true', 'on')) else 0
            DB.execute(
                "INSERT INTO Est_CommitteeType_Dtl (fk_Commid, fk_empid, IsChairman) VALUES (?, ?, ?)",
                [comm_id, eid, is_ch]
            )
        return comm_id

    @staticmethod
    def delete_committee(comm_id):
        cid = safe_int(comm_id)
        DB.execute("DELETE FROM Est_CommitteeType_Dtl WHERE fk_Commid = ?", [cid])
        return DB.execute("DELETE FROM Est_CommitteeType_Mst WHERE pk_Commid = ?", [cid])

    # ==========================================================================
    # 3. RECRUITMENT EMPLOYEE IMPORT (SAL_Employee_Mst onboarding / import view)
    # ==========================================================================
    @staticmethod
    def get_recent_recruited_employees(ddo_id=None, dept_id=None, desg_id=None, search=None):
        sql = """
            SELECT TOP 150
                E.pk_empid, E.empcode, E.manualempcode, E.empname,
                DS.designation, DP.description as department,
                DDO.Description as ddo_name, L.locname as location_name,
                N.nature as nature_type,
                CONVERT(varchar, O.dateofjoining, 103) as doj_fmt,
                CONVERT(varchar, O.dateofbirth, 103) as dob_fmt,
                E.curbasic
            FROM SAL_Employee_Mst E
            LEFT JOIN SAL_EmployeeOther_Details O ON E.pk_empid = O.fk_empid
            LEFT JOIN SAL_Designation_Mst DS ON E.fk_desgid = DS.pk_desgid
            LEFT JOIN Department_Mst DP ON E.fk_deptid = DP.pk_deptid
            LEFT JOIN DDO_Mst DDO ON E.fk_ddoid = DDO.pk_ddoid
            LEFT JOIN Location_Mst L ON E.fk_locid = L.pk_locid
            LEFT JOIN SAL_Nature_Mst N ON E.fk_natureid = N.pk_natureid
            WHERE E.employeeleftstatus = 'N'
        """
        params = []
        if ddo_id:
            sql += " AND E.fk_ddoid = ?"
            params.append(ddo_id)
        if dept_id:
            sql += " AND E.fk_deptid = ?"
            params.append(dept_id)
        if desg_id:
            sql += " AND E.fk_desgid = ?"
            params.append(desg_id)
        if search:
            sql += " AND (E.empname LIKE ? OR E.empcode LIKE ? OR E.manualempcode LIKE ?)"
            like = f"%{search}%"
            params.extend([like, like, like])
        sql += " ORDER BY E.empid DESC"
        return DB.fetch_all(sql, params)

    # ==========================================================================
    # 4. SAR CATEGORY MASTER (SAR_Category_Mst + SAR_Category_Details)
    # ==========================================================================
    @staticmethod
    def get_sar_categories():
        cats = DB.fetch_all("""
            SELECT C.pk_categoryid, C.description,
                   (SELECT COUNT(*) FROM SAR_Category_Details D WHERE D.fk_categoryid = C.pk_categoryid) as desg_count
            FROM SAR_Category_Mst C
            ORDER BY C.description
        """)
        for c in cats:
            desgs = DB.fetch_all("""
                SELECT D.pk_trnid, D.fk_desgid, DS.designation
                FROM SAR_Category_Details D
                LEFT JOIN SAL_Designation_Mst DS ON D.fk_desgid = DS.pk_desgid
                WHERE D.fk_categoryid = ?
                ORDER BY DS.designation
            """, [c['pk_categoryid']])
            c['designations'] = desgs
        return cats

    @staticmethod
    def get_sar_category_by_id(cat_id):
        cid = safe_int(cat_id)
        mst = DB.fetch_one("SELECT * FROM SAR_Category_Mst WHERE pk_categoryid = ?", [cid])
        if not mst:
            return None
        desgs = DB.fetch_all("""
            SELECT D.pk_trnid, D.fk_desgid, DS.designation
            FROM SAR_Category_Details D
            LEFT JOIN SAL_Designation_Mst DS ON D.fk_desgid = DS.pk_desgid
            WHERE D.fk_categoryid = ?
            ORDER BY DS.designation
        """, [cid])
        return {'master': mst, 'designations': desgs}

    @staticmethod
    def save_sar_category(form):
        desc = safe_str(form.get('description'), 99)
        edit_id = safe_int(form.get('pk_categoryid'), 0)
        desg_ids = [safe_str(d, 30) for d in form.getlist('desg_ids[]') if safe_str(d, 30)]
        if not desc:
            raise ValueError("Category name is required.")
        if edit_id:
            DB.execute("UPDATE SAR_Category_Mst SET description = ? WHERE pk_categoryid = ?", [desc, edit_id])
            cid = edit_id
            DB.execute("DELETE FROM SAR_Category_Details WHERE fk_categoryid = ?", [cid])
        else:
            DB.execute("INSERT INTO SAR_Category_Mst (description) VALUES (?)", [desc])
            cid = DB.fetch_scalar("SELECT MAX(pk_categoryid) FROM SAR_Category_Mst WHERE description = ?", [desc])
        for did in dict.fromkeys(desg_ids):
            DB.execute("INSERT INTO SAR_Category_Details (fk_categoryid, fk_desgid) VALUES (?, ?)", [cid, did])
        return cid

    @staticmethod
    def delete_sar_category(cat_id):
        cid = safe_int(cat_id)
        DB.execute("DELETE FROM SAR_Category_Details WHERE fk_categoryid = ?", [cid])
        return DB.execute("DELETE FROM SAR_Category_Mst WHERE pk_categoryid = ?", [cid])

    # ==========================================================================
    # 5. SAR ACTIVITY MASTER (SAR_Activity_Mst)
    # ==========================================================================
    @staticmethod
    def get_sar_activities():
        rows = DB.fetch_all("""
            SELECT A.pk_activityid, A.fk_categoryid, A.type, A.description, A.orderby,
                   ISNULL(C.description, '-') as category_name
            FROM SAR_Activity_Mst A
            LEFT JOIN SAR_Category_Mst C ON A.fk_categoryid = C.pk_categoryid
            ORDER BY C.description, A.orderby, A.pk_activityid
        """)
        for r in rows:
            r['type_name'] = SAR_ACTIVITY_TYPE_MAP.get(int(r.get('type') or 0), str(r.get('type') or '-'))
        return rows

    @staticmethod
    def get_sar_activity_by_id(act_id):
        return DB.fetch_one("SELECT * FROM SAR_Activity_Mst WHERE pk_activityid = ?", [safe_int(act_id)])

    @staticmethod
    def save_sar_activity(form):
        cat_id = safe_int(form.get('fk_categoryid'), 0)
        act_type = safe_int(form.get('type'), 0, 0, 10)
        desc = safe_str(form.get('description'), 99)
        order_no = safe_int(form.get('orderby'), 1, 0, 9999)
        edit_id = safe_int(form.get('pk_activityid'), 0)
        if not cat_id or not act_type or not desc:
            raise ValueError("Category, Activity Type, and Description are required.")
        if edit_id:
            return DB.execute("""
                UPDATE SAR_Activity_Mst
                SET fk_categoryid = ?, type = ?, description = ?, orderby = ?
                WHERE pk_activityid = ?
            """, [cat_id, act_type, desc, order_no, edit_id])
        return DB.execute("""
            INSERT INTO SAR_Activity_Mst (fk_categoryid, type, description, orderby)
            VALUES (?, ?, ?, ?)
        """, [cat_id, act_type, desc, order_no])

    @staticmethod
    def delete_sar_activity(act_id):
        return DB.execute("DELETE FROM SAR_Activity_Mst WHERE pk_activityid = ?", [safe_int(act_id)])

    # ==========================================================================
    # 6. SAR GRADE MASTER (SAR_Grade_Mst)
    # ==========================================================================
    @staticmethod
    def get_sar_grades():
        return DB.fetch_all("SELECT pk_sgradeid, description FROM SAR_Grade_Mst ORDER BY description")

    @staticmethod
    def get_sar_grade_by_id(gid):
        return DB.fetch_one("SELECT * FROM SAR_Grade_Mst WHERE pk_sgradeid = ?", [safe_int(gid)])

    @staticmethod
    def save_sar_grade(form):
        desc = safe_str(form.get('description'), 24)
        edit_id = safe_int(form.get('pk_sgradeid'), 0)
        if not desc:
            raise ValueError("Grade Description is required.")
        if edit_id:
            return DB.execute("UPDATE SAR_Grade_Mst SET description = ? WHERE pk_sgradeid = ?", [desc, edit_id])
        return DB.execute("INSERT INTO SAR_Grade_Mst (description) VALUES (?)", [desc])

    @staticmethod
    def delete_sar_grade(gid):
        return DB.execute("DELETE FROM SAR_Grade_Mst WHERE pk_sgradeid = ?", [safe_int(gid)])

    # ==========================================================================
    # 7. SAR EMPLOYEE MASTER (SAR_Employee_Mst)
    # ==========================================================================
    @staticmethod
    def get_sar_ddo_employees(ddo_id=None, cat_id=None, include_emp_id=None):
        """Return active employees for the selected DDO + SAR Category (plus edited employee if any)."""
        did = safe_str(ddo_id, 30)
        cid = safe_int(cat_id, 0)
        inc_id = safe_str(include_emp_id, 30)
        if not (did and cid) and not inc_id:
            return []
        rows = []
        if did and cid:
            cat_cond = ""
            if cid == 1:  # Teaching
                cat_cond = " AND ISNULL(DS.isteaching, 0) = 1"
            elif cid == 2:  # Non Teaching
                cat_cond = " AND ISNULL(DS.isteaching, 0) = 0 AND ISNULL(LTRIM(RTRIM(CL.classname)), '') <> 'D'"
            elif cid == 3:  # Fourth Class
                cat_cond = " AND ISNULL(LTRIM(RTRIM(CL.classname)), '') = 'D'"
            rows = DB.fetch_all(f"""
                SELECT E.pk_empid AS id,
                       ISNULL(E.empcode, '') + ' | ' + ISNULL(E.empname, '') AS name,
                       E.empcode, E.empname, ISNULL(DS.designation, '') AS designation
                FROM SAL_Employee_Mst E
                LEFT JOIN SAL_Designation_Mst DS ON E.fk_desgid = DS.pk_desgid
                LEFT JOIN SAL_Class_Mst CL ON DS.fk_classId = CL.pk_classid
                WHERE E.fk_ddoid = ? AND ISNULL(E.employeeleftstatus, 'N') = 'N' {cat_cond}
                ORDER BY E.empcode ASC, E.empname ASC
            """, [did])
            if not rows:
                rows = DB.fetch_all("""
                    SELECT E.pk_empid AS id,
                           ISNULL(E.empcode, '') + ' | ' + ISNULL(E.empname, '') AS name,
                           E.empcode, E.empname, ISNULL(DS.designation, '') AS designation
                    FROM SAL_Employee_Mst E
                    LEFT JOIN SAL_Designation_Mst DS ON E.fk_desgid = DS.pk_desgid
                    WHERE E.fk_ddoid = ? AND ISNULL(E.employeeleftstatus, 'N') = 'N'
                    ORDER BY E.empcode ASC, E.empname ASC
                """, [did])
        if inc_id and not any(str(r['id']) == inc_id for r in rows):
            extra = DB.fetch_one("""
                SELECT E.pk_empid AS id,
                       ISNULL(E.empcode, '') + ' | ' + ISNULL(E.empname, '') AS name,
                       E.empcode, E.empname, ISNULL(DS.designation, '') AS designation
                FROM SAL_Employee_Mst E
                LEFT JOIN SAL_Designation_Mst DS ON E.fk_desgid = DS.pk_desgid
                WHERE E.pk_empid = ?
            """, [inc_id])
            if extra:
                rows.insert(0, extra)
        return rows

    @staticmethod
    def get_all_sar_officers():
        """Return all university employees for Reporting / Review / Accepting Officer dropdowns (matches live)."""
        from app.cache import data_cache, cached_call
        return cached_call(
            data_cache,
            ('estt_all_sar_officers',),
            300.0,
            lambda: DB.fetch_all("""
                SELECT pk_empid AS id,
                       LTRIM(RTRIM(ISNULL(empname, ''))) + ' | ' + LTRIM(RTRIM(ISNULL(empcode, ''))) AS name
                FROM SAL_Employee_Mst
                WHERE ISNULL(LTRIM(RTRIM(empname)), '') <> ''
                ORDER BY empname ASC, empcode ASC
            """),
        )

    @staticmethod
    def get_sar_employees(ddo_id=None, fin_id=None, cat_id=None, search=None, page=1, per_page=10):
        did = safe_str(ddo_id, 30)
        fid = safe_str(fin_id, 20)
        cid = safe_int(cat_id, 0)
        if not (did and fid and cid):
            return [], 0
        where = ["S.fk_ddoid = ?", "S.fk_finid = ?", "S.fk_categoryid = ?"]
        params = [did, fid, cid]
        if search:
            where.append("(E.empname LIKE ? OR E.empcode LIKE ?)")
            params.extend([f"%{search}%", f"%{search}%"])
        w_sql = " AND ".join(where)
        total = DB.fetch_scalar(f"""
            SELECT COUNT(*)
            FROM SAR_Employee_Mst S
            INNER JOIN SAL_Employee_Mst E ON S.fk_empid = E.pk_empid
            WHERE {w_sql}
        """, params) or 0
        offset = max(0, (page - 1) * per_page)
        rows = DB.fetch_all(f"""
            SELECT
                S.pk_sarid, S.fk_ddoid, S.fk_finid, S.fk_categoryid, S.fk_empid,
                E.empcode, E.empname,
                ISNULL(S.IsSubmit, 'N') as is_submit,
                ISNULL(S.FinalApproval, 0) as final_approval
            FROM SAR_Employee_Mst S
            INNER JOIN SAL_Employee_Mst E ON S.fk_empid = E.pk_empid
            WHERE {w_sql}
            ORDER BY E.empcode ASC, S.pk_sarid ASC
            OFFSET ? ROWS FETCH NEXT ? ROWS ONLY
        """, params + [offset, per_page])
        return rows, int(total)

    @staticmethod
    def get_sar_employee_by_id(sar_id):
        sid = safe_int(sar_id)
        rec = DB.fetch_one("""
            SELECT S.*,
                   E.empcode, E.empname, DS.designation, DC.description as desg_category, SEC.description as section_name,
                   CONVERT(varchar, S.desgDOA, 103) as desg_doa_fmt,
                   CONVERT(varchar, S.gradeDOA, 103) as grade_doa_fmt,
                   CONVERT(varchar, S.desgDOA, 23) as desg_doa_iso,
                   CONVERT(varchar, S.gradeDOA, 23) as grade_doa_iso
            FROM SAR_Employee_Mst S
            LEFT JOIN SAL_Employee_Mst E ON S.fk_empid = E.pk_empid
            LEFT JOIN SAL_Designation_Mst DS ON ISNULL(S.fk_desgid, E.fk_desgid) = DS.pk_desgid
            LEFT JOIN SAL_DesignationCat_Mst DC ON DS.fk_desgcat = DC.pk_desgcat
            LEFT JOIN SAL_Section_Mst SEC ON E.fk_sectionid = SEC.pk_sectionid
            WHERE S.pk_sarid = ?
        """, [sid])
        if not rec:
            return None
        # Live stores Reporting / Review / Accepting officers in SAR_Emp_Transaction_Details
        trns = DB.fetch_all("""
            SELECT pk_sardid, fk_approverid, COALESCE(ApprovalLevel, [Level], 0) AS lvl
            FROM SAR_Emp_Transaction_Details
            WHERE fk_sarid = ? AND ISNULL(LTRIM(RTRIM(fk_approverid)), '') <> ''
            ORDER BY COALESCE(ApprovalLevel, [Level], 99) ASC, pk_sardid ASC
        """, [sid])
        if trns:
            # Deduplicate by level keeping the latest approver assigned at each level
            lvl_map = {}
            for t in trns:
                lv = int(t['lvl'] or 0)
                lvl_map[lv] = str(t['fk_approverid']).strip()
            ordered = [lvl_map[k] for k in sorted(lvl_map.keys())]
            if not (rec.get('fk_empid1') or '').strip():
                rec['fk_empid1'] = ordered[0]
            if len(ordered) == 2:
                # 2-level flow (e.g. HOD -> Dean -> VC): Reporting = Level 1, Accepting = Level 2 (Review Officer optional/blank)
                if not (rec.get('fk_empid3') or '').strip():
                    rec['fk_empid3'] = ordered[1]
            elif len(ordered) >= 3:
                # 3+ level flow: Reporting = Level 1, Review = Level 2, Accepting = Last Level
                if not (rec.get('fk_empid2') or '').strip():
                    rec['fk_empid2'] = ordered[1]
                if not (rec.get('fk_empid3') or '').strip():
                    rec['fk_empid3'] = ordered[-1]
        return rec

    @staticmethod
    def save_sar_employee(form, user_id, uploaded_filename=None):
        edit_id = safe_int(form.get('pk_sarid'), 0)
        ddo_id = safe_str(form.get('fk_ddoid'), 30)
        fin_id = safe_str(form.get('fk_finid'), 20)
        cat_id = safe_int(form.get('fk_categoryid'), 0)
        emp_id = safe_str(form.get('fk_empid'), 30)
        rep_id = safe_str(form.get('fk_empid1'), 30) or None
        rev_id = safe_str(form.get('fk_empid2'), 30) or None
        acc_id = safe_str(form.get('fk_empid3'), 30) or None
        desg_doa = safe_date_iso(form.get('desgDOA'))
        grade_doa = safe_date_iso(form.get('gradeDOA'))
        if not (ddo_id and fin_id and cat_id and emp_id and rep_id and acc_id):
            raise ValueError("DDO, Financial Year, Category, Employee Code, Reporting Officer, and Accepting Officer are required.")
        emp = DB.fetch_one(
            "SELECT fk_ddoid, fk_desgid, fk_natureid, fk_gradeid, curbasic, gradepay FROM SAL_Employee_Mst WHERE pk_empid = ?",
            [emp_id]
        )
        if not emp:
            raise ValueError("Selected employee not found.")
        ddo_final = ddo_id or emp.get('fk_ddoid') or 'VC-37'
        d_id = date_id_15()
        if edit_id:
            DB.execute("""
                UPDATE SAR_Employee_Mst SET
                    fk_ddoid = ?, fk_categoryid = ?, fk_finid = ?, fk_empid = ?,
                    fk_empid1 = ?, fk_empid2 = ?, fk_empid3 = ?,
                    desgDOA = ?, gradeDOA = ?, fk_updUserID = ?, fk_updDateID = ?
                WHERE pk_sarid = ?
            """, [ddo_final, cat_id, fin_id, emp_id, rep_id, rev_id, acc_id, desg_doa, grade_doa, user_id, d_id, edit_id])
            sar_id = edit_id
        else:
            dup = DB.fetch_scalar(
                "SELECT COUNT(*) FROM SAR_Employee_Mst WHERE fk_empid = ? AND fk_finid = ? AND fk_categoryid = ?",
                [emp_id, fin_id, cat_id],
            ) or 0
            if dup:
                raise ValueError("SAR Employee mapping already exists for this Employee, Financial Year, and Category.")
            DB.execute("""
                INSERT INTO SAR_Employee_Mst (
                    fk_ddoid, fk_categoryid, fk_finid, fk_empid,
                    fk_empid1, fk_empid2, fk_empid3,
                    fk_desgid, fk_natureid, fk_gradeid, basicpay, gradepay,
                    desgDOA, gradeDOA, dated, IsSubmit,
                    fk_insUserID, fk_updUserID, fk_insDateID, fk_updDateID
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, GETDATE(), 'N', ?, ?, ?, ?)
            """, [
                ddo_final, cat_id, fin_id, emp_id,
                rep_id, rev_id, acc_id,
                emp.get('fk_desgid') or 'CO-1', emp.get('fk_natureid') or 'KG-1', emp.get('fk_gradeid') or 'CO-1',
                emp.get('curbasic') or 0, emp.get('gradepay') or 0,
                desg_doa, grade_doa, user_id, user_id, d_id, d_id
            ])
            sar_id = DB.fetch_scalar(
                "SELECT TOP 1 pk_sarid FROM SAR_Employee_Mst WHERE fk_empid = ? AND fk_finid = ? AND fk_categoryid = ? ORDER BY pk_sarid DESC",
                [emp_id, fin_id, cat_id],
            )
        # Sync Reporting / Review / Accepting officers into SAR_Emp_Transaction_Details
        if sar_id:
            desired_levels = [(1, rep_id)]
            if rev_id:
                desired_levels.append((2, rev_id))
                desired_levels.append((3, acc_id))
            else:
                desired_levels.append((2, acc_id))
            for lvl_num, app_emp_id in desired_levels:
                if not app_emp_id:
                    continue
                existing_trn = DB.fetch_one("""
                    SELECT TOP 1 pk_sardid FROM SAR_Emp_Transaction_Details
                    WHERE fk_sarid = ? AND COALESCE(ApprovalLevel, [Level], 0) = ?
                    ORDER BY pk_sardid DESC
                """, [sar_id, lvl_num])
                if existing_trn:
                    DB.execute(
                        "UPDATE SAR_Emp_Transaction_Details SET fk_approverid = ? WHERE pk_sardid = ?",
                        [app_emp_id, existing_trn['pk_sardid']],
                    )
                else:
                    DB.execute("""
                        INSERT INTO SAR_Emp_Transaction_Details (fk_sarid, fk_empid, fk_approverid, ApprovalLevel, Status)
                        VALUES (?, ?, ?, ?, 'Pending')
                    """, [sar_id, emp_id, app_emp_id, lvl_num])
        return True

    @staticmethod
    def delete_sar_employee(sar_id):
        return DB.execute("DELETE FROM SAR_Employee_Mst WHERE pk_sarid = ? AND ISNULL(FinalApproval, 0) = 0", [safe_int(sar_id)])

    # ==========================================================================
    # 8. CHECK LIST DETAILS (Sal_Emp_CheckList_Mst + Sal_Emp_CheckList_Dtl)
    # ==========================================================================
    @staticmethod
    def get_checklist_lookups():
        from app.cache import data_cache, cached_call
        return cached_call(
            data_cache,
            ('estt_checklist_lookups',),
            300.0,
            lambda: {
                'controlling_offices': DB.fetch_all("SELECT pk_Controllid as id, description as name FROM Sal_ControllingOffice_Mst ORDER BY description"),
                'ddos': DB.fetch_all("SELECT pk_ddoid as id, Description as name FROM DDO_Mst ORDER BY Description"),
                'departments': DB.fetch_all("SELECT pk_deptid as id, description as name FROM Department_Mst ORDER BY description"),
                'designations': DB.fetch_all("SELECT pk_desgid as id, designation as name FROM SAL_Designation_Mst ORDER BY designation"),
                'employees': DB.fetch_all("""
                    SELECT pk_empid as id,
                           LTRIM(RTRIM(ISNULL(empcode, ''))) + ' || ' + LTRIM(RTRIM(ISNULL(empname, ''))) as name
                    FROM SAL_Employee_Mst
                    ORDER BY LTRIM(RTRIM(empname)) ASC, empcode ASC
                """),
            },
        )

    @staticmethod
    def search_checklist_employees(q='', ctrl_id='', ddo_id='', dept_id='', desg_id=''):
        where = ["1=1"]
        params = []
        q_clean = safe_str(q, 250)
        if q_clean:
            like = f"%{q_clean}%"
            where.append("(E.empcode LIKE ? OR E.empname LIKE ? OR (LTRIM(RTRIM(ISNULL(E.empcode,''))) + ' || ' + LTRIM(RTRIM(ISNULL(E.empname,'')))) LIKE ?)")
            params.extend([like, like, like])
        if safe_str(ctrl_id, 30):
            where.append("E.fk_controllingid = ?")
            params.append(safe_str(ctrl_id, 30))
        if safe_str(ddo_id, 30):
            where.append("E.fk_ddoid = ?")
            params.append(safe_str(ddo_id, 30))
        if safe_str(dept_id, 30):
            where.append("E.fk_deptid = ?")
            params.append(safe_str(dept_id, 30))
        if safe_str(desg_id, 30):
            where.append("E.fk_desgid = ?")
            params.append(safe_str(desg_id, 30))
        return DB.fetch_all(f"""
            SELECT E.pk_empid as id,
                   LTRIM(RTRIM(ISNULL(E.empcode, ''))) + ' || ' + LTRIM(RTRIM(ISNULL(E.empname, ''))) as name
            FROM SAL_Employee_Mst E
            WHERE {' AND '.join(where)}
            ORDER BY LTRIM(RTRIM(E.empname)) ASC, E.empcode ASC
        """, params)

    @staticmethod
    def get_checklist_employee_info(emp_id):
        if not emp_id:
            return None
        return DB.fetch_one("""
            SELECT E.pk_empid, E.empcode, E.empname,
                   E.fk_controllingid, E.fk_ddoid, E.fk_deptid, E.fk_desgid,
                   CTRL.description as ctrl_name,
                   DDO.Description as ddo_name,
                   DP.description as dept_name,
                   DS.designation,
                   CONVERT(varchar, O.dateofbirth, 106) as dob_mon,
                   CONVERT(varchar, O.dateofretirement, 106) as dor_mon,
                   CONVERT(varchar, O.dateofbirth, 103) as dob_dmy,
                   CONVERT(varchar, O.dateofretirement, 103) as dor_dmy
            FROM SAL_Employee_Mst E
            LEFT JOIN SAL_EmployeeOther_Details O ON E.pk_empid = O.fk_empid
            LEFT JOIN Sal_ControllingOffice_Mst CTRL ON E.fk_controllingid = CTRL.pk_Controllid
            LEFT JOIN DDO_Mst DDO ON E.fk_ddoid = DDO.pk_ddoid
            LEFT JOIN Department_Mst DP ON E.fk_deptid = DP.pk_deptid
            LEFT JOIN SAL_Designation_Mst DS ON E.fk_desgid = DS.pk_desgid
            WHERE E.pk_empid = ?
        """, [safe_str(emp_id, 30)])

    @staticmethod
    def get_employee_checklist(emp_id):
        # Match live Sal_Employee_CheckList_Detail.aspx gvDtl order: ORDER BY pk_id ASC (2, 6, 7, 8, 9)
        questions = DB.fetch_all("""
            SELECT pk_id, question, displayorder
            FROM sal_checklist_mst
            ORDER BY pk_id ASC
        """)
        mst = DB.fetch_one("SELECT TOP 1 * FROM Sal_Emp_CheckList_Mst WHERE fk_empid = ? ORDER BY pk_ChkMstId DESC", [emp_id])
        ans_map = {}
        if mst:
            dtls = DB.fetch_all("SELECT * FROM Sal_Emp_CheckList_Dtl WHERE fk_ChkMstId = ? ORDER BY pk_chkDtlId ASC", [mst['pk_ChkMstId']])
            ans_map = {int(d['fk_quesId']): d for d in dtls if d.get('fk_quesId') is not None}
        # Support both current pk_id mapping (2, 6, 7, 8, 9) and legacy sequential fk_quesId (1..5)
        has_direct_match = any(int(q['pk_id']) in ans_map for q in questions if int(q['pk_id']) > 5)
        merged = []
        for idx, q in enumerate(questions, 1):
            qid = int(q['pk_id'])
            if has_direct_match:
                d = ans_map.get(qid, {})
            else:
                d = ans_map.get(qid) if qid in ans_map and idx == qid else ans_map.get(idx, ans_map.get(qid, {}))
            merged.append({
                'pk_id': q['pk_id'],
                'question': q['question'],
                'displayorder': q['displayorder'],
                'Yes': d.get('Yes') or '',
                'No': d.get('No') or '',
                'NotApplicable': d.get('NotApplicable') or '',
                'Remarks': d.get('Remarks') or '',
            })
        return mst, merged

    @staticmethod
    def get_saved_checklists(emp_id=None):
        if emp_id:
            return DB.fetch_all("""
                SELECT
                    M.pk_ChkMstId, M.fk_empid, E.empcode, E.empname,
                    DS.designation, DP.description as department,
                    CONVERT(varchar, ISNULL(M.UpdateDate, M.InsertDate), 106) as ins_date,
                    (SELECT COUNT(*) FROM Sal_Emp_CheckList_Dtl D WHERE D.fk_ChkMstId = M.pk_ChkMstId) as item_count
                FROM Sal_Emp_CheckList_Mst M
                LEFT JOIN SAL_Employee_Mst E ON M.fk_empid = E.pk_empid
                LEFT JOIN SAL_Designation_Mst DS ON E.fk_desgid = DS.pk_desgid
                LEFT JOIN Department_Mst DP ON E.fk_deptid = DP.pk_deptid
                WHERE M.fk_empid = ?
                ORDER BY M.pk_ChkMstId DESC
            """, [safe_str(emp_id, 30)])
        return DB.fetch_all("""
            SELECT TOP 100
                M.pk_ChkMstId, M.fk_empid, E.empcode, E.empname, DS.designation, DP.description as department,
                CONVERT(varchar, ISNULL(M.UpdateDate, M.InsertDate), 106) as ins_date,
                (SELECT COUNT(*) FROM Sal_Emp_CheckList_Dtl D WHERE D.fk_ChkMstId = M.pk_ChkMstId) as item_count
            FROM Sal_Emp_CheckList_Mst M
            LEFT JOIN SAL_Employee_Mst E ON M.fk_empid = E.pk_empid
            LEFT JOIN SAL_Designation_Mst DS ON E.fk_desgid = DS.pk_desgid
            LEFT JOIN Department_Mst DP ON E.fk_deptid = DP.pk_deptid
            ORDER BY M.pk_ChkMstId DESC
        """)

    @staticmethod
    def delete_employee_checklist(mst_id):
        mid = safe_int(mst_id)
        if not mid:
            return 0
        DB.execute("DELETE FROM Sal_Emp_CheckList_Dtl WHERE fk_ChkMstId = ?", [mid])
        return DB.execute("DELETE FROM Sal_Emp_CheckList_Mst WHERE pk_ChkMstId = ?", [mid])

    @staticmethod
    def save_employee_checklist(form, user_id):
        emp_id = safe_str(form.get('fk_empid'), 30)
        if not emp_id:
            raise ValueError("Please select an employee first.")
        q_ids = form.getlist('ques_id[]')
        yes_vals = form.getlist('yes_val[]')
        no_vals = form.getlist('no_val[]')
        na_vals = form.getlist('na_val[]')
        rem_vals = form.getlist('rem_val[]')
        if not q_ids:
            raise ValueError("Please click VIEW to load checklist questions before saving.")

        mst = DB.fetch_one("SELECT TOP 1 pk_ChkMstId FROM Sal_Emp_CheckList_Mst WHERE fk_empid = ? ORDER BY pk_ChkMstId DESC", [emp_id])
        if mst:
            mst_id = mst['pk_ChkMstId']
            DB.execute("UPDATE Sal_Emp_CheckList_Mst SET UpdateUSerId = ?, UpdateDate = GETDATE() WHERE pk_ChkMstId = ?", [user_id, mst_id])
            DB.execute("DELETE FROM Sal_Emp_CheckList_Dtl WHERE fk_ChkMstId = ?", [mst_id])
        else:
            DB.execute("""
                INSERT INTO Sal_Emp_CheckList_Mst (fk_empid, InsertUserId, UpdateUSerId, InsertDate, UpdateDate)
                VALUES (?, ?, ?, GETDATE(), GETDATE())
            """, [emp_id, user_id, user_id])
            mst_id = DB.fetch_scalar("SELECT MAX(pk_ChkMstId) FROM Sal_Emp_CheckList_Mst WHERE fk_empid = ?", [emp_id])

        for i, qid in enumerate(q_ids):
            q_int = safe_int(qid)
            if not q_int:
                continue
            yv = safe_str(yes_vals[i] if i < len(yes_vals) else '', 5)
            nv = safe_str(no_vals[i] if i < len(no_vals) else '', 5)
            nav = safe_str(na_vals[i] if i < len(na_vals) else '', 100)
            rv = safe_str(rem_vals[i] if i < len(rem_vals) else '', 500)
            DB.execute("""
                INSERT INTO Sal_Emp_CheckList_Dtl (fk_ChkMstId, fk_quesId, Yes, No, NotApplicable, Remarks)
                VALUES (?, ?, ?, ?, ?, ?)
            """, [mst_id, q_int, yv, nv, nav, rv])
        return mst_id

    # ==========================================================================
    # 9. EMPLOYEE SERVICE BOOK REPORT (Multi-filter & Digitized Service Book)
    # ==========================================================================
    @staticmethod
    def get_report_lookups():
        from app.cache import data_cache, cached_call
        return cached_call(
            data_cache,
            ('estt_report_lookups',),
            300.0,
            lambda: {
                'controlling_offices': DB.fetch_all("SELECT pk_Controllid as id, description as name FROM Sal_ControllingOffice_Mst ORDER BY description"),
                'ddos': DB.fetch_all("""
                    SELECT pk_ddoid as id,
                           CASE WHEN NULLIF(LTRIM(RTRIM(ISNULL(Code, ''))), '') IS NOT NULL
                                THEN '[ ' + LTRIM(RTRIM(Code)) + ' ] ' + Description
                                ELSE Description END as name
                    FROM DDO_Mst
                    ORDER BY CASE WHEN ISNUMERIC(Code) = 1 THEN CAST(Code AS int) ELSE 999999 END, Description
                """),
                'locations': DB.fetch_all("SELECT pk_locid as id, locname as name FROM Location_Mst ORDER BY locname"),
                'departments': DB.fetch_all("SELECT pk_deptid as id, description as name FROM Department_Mst ORDER BY description"),
                'designations': DB.fetch_all("SELECT pk_desgid as id, designation as name FROM SAL_Designation_Mst ORDER BY designation"),
                'natures': DB.fetch_all("SELECT pk_natureid as id, nature as name FROM SAL_Nature_Mst ORDER BY nature"),
                'cities': DB.fetch_all("SELECT pk_cityid as id, cityname as name FROM SAL_City_Mst ORDER BY cityname"),
            },
        )

    @staticmethod
    def search_service_book_employees(filters):
        where = ["E.employeeleftstatus = 'N'"]
        params = []
        if filters.get('emp_code'):
            where.append("E.empcode LIKE ?")
            params.append(f"%{filters['emp_code']}%")
        if filters.get('manual_code'):
            where.append("E.manualempcode LIKE ?")
            params.append(f"%{filters['manual_code']}%")
        if filters.get('emp_name'):
            where.append("E.empname LIKE ?")
            params.append(f"%{filters['emp_name']}%")
        if filters.get('ctrl_id'):
            where.append("E.fk_controllingid = ?")
            params.append(filters['ctrl_id'])
        if filters.get('ddo_id'):
            where.append("E.fk_ddoid = ?")
            params.append(filters['ddo_id'])
        if filters.get('loc_id'):
            where.append("E.fk_locid = ?")
            params.append(filters['loc_id'])
        if filters.get('dept_id'):
            where.append("E.fk_deptid = ?")
            params.append(filters['dept_id'])
        if filters.get('desg_id'):
            where.append("E.fk_desgid = ?")
            params.append(filters['desg_id'])
        if filters.get('nature_id'):
            where.append("E.fk_natureid = ?")
            params.append(filters['nature_id'])
        if filters.get('city_id'):
            where.append("E.fk_cityid = ?")
            params.append(filters['city_id'])

        # Strict ORDER BY allowlist matching live ddlPshortby & ddlSShortby (OWASP A03)
        sort_map = {
            'fk_locid': 'L.locname',
            'fk_deptid': 'DP.description',
            'fk_desgid': 'DS.designation',
            'empcode': 'E.empcode',
            'manualempcode': 'E.manualempcode',
            'empname': 'E.empname',
            'fk_natureid': 'N.nature',
            'fk_cityid': 'C.cityname',
            'name': 'E.empname',
            'code': 'E.empcode',
            'manual': 'E.manualempcode',
            'dept': 'DP.description',
            'desg': 'DS.designation',
            'doj': 'O.dateofjoining',
        }
        s1 = sort_map.get(filters.get('sort1', 'fk_locid'), 'L.locname')
        s2 = sort_map.get(filters.get('sort2', 'empcode'), 'E.empcode')
        order_sql = f"{s1}, {s2}" if s1 != s2 else s1

        return DB.fetch_all(f"""
            SELECT TOP 250
                E.pk_empid, E.empcode, E.manualempcode, E.empname,
                DS.designation, DP.description as department,
                DDO.Description as ddo_name, L.locname as location_name,
                CTRL.description as ctrl_name, N.nature as nature_type,
                C.cityname as posting_city,
                CONVERT(varchar, O.dateofbirth, 103) as dob_fmt,
                CONVERT(varchar, O.dateofjoining, 103) as doj_fmt,
                CONVERT(varchar, O.dateofretirement, 103) as dor_fmt,
                E.curbasic
            FROM SAL_Employee_Mst E
            LEFT JOIN SAL_EmployeeOther_Details O ON E.pk_empid = O.fk_empid
            LEFT JOIN SAL_Designation_Mst DS ON E.fk_desgid = DS.pk_desgid
            LEFT JOIN Department_Mst DP ON E.fk_deptid = DP.pk_deptid
            LEFT JOIN DDO_Mst DDO ON E.fk_ddoid = DDO.pk_ddoid
            LEFT JOIN Location_Mst L ON E.fk_locid = L.pk_locid
            LEFT JOIN Sal_ControllingOffice_Mst CTRL ON E.fk_controllingid = CTRL.pk_Controllid
            LEFT JOIN SAL_Nature_Mst N ON E.fk_natureid = N.pk_natureid
            LEFT JOIN SAL_City_Mst C ON E.fk_cityid = C.pk_cityid
            WHERE {' AND '.join(where)}
            ORDER BY {order_sql}
        """, params)

    # ==========================================================================
    # 10. ESTABLISHMENT OFFICE-WISE REPORT (Exact Live EST_Establishment_OfficeWise_Rpt)
    # ==========================================================================
    @staticmethod
    def get_office_wise_ddos():
        return DB.fetch_all("""
            SELECT pk_ddoid as id,
                   CASE WHEN NULLIF(LTRIM(RTRIM(ISNULL(Code, ''))), '') IS NOT NULL
                        THEN '[ ' + LTRIM(RTRIM(Code)) + ' ] ' + LTRIM(RTRIM(Description))
                        ELSE LTRIM(RTRIM(Description)) END as name,
                   LTRIM(RTRIM(ISNULL(Description, ''))) as description
            FROM DDO_Mst
            ORDER BY CASE WHEN TRY_CAST(LTRIM(RTRIM(Code)) AS INT) IS NULL THEN 1 ELSE 0 END,
                     TRY_CAST(LTRIM(RTRIM(Code)) AS INT),
                     LTRIM(RTRIM(Code)),
                     LTRIM(RTRIM(Description))
        """)

    @staticmethod
    def get_default_ddo_for_location(loc_id):
        if not loc_id:
            return ''
        row = DB.fetch_one(
            "SELECT TOP 1 fk_ddoid FROM DDO_Loc_Mapping WHERE fk_locid = ?",
            [loc_id],
        )
        return (row.get('fk_ddoid') or '').strip() if row else ''

    @staticmethod
    def get_office_wise_report(filters):
        """Exact live Crystal Report query matching submitted Establishment Office-Wise Report PDF:
        INNER JOIN Acct_HeadCode (Head Description & Budget Head), fundtype_master (Type of Scheme),
        SAL_Designation_Mst (Sanction Post), Department_Mst, Location_Mst, SAL_EmployeeOther_Details
        (DOB & DOJ as DD Mon YYYY), SAL_Category_Mst (Category).
        Ordered by Office/DDO, Acct_HeadCode.pk_anc, SAL_Employee_Mst.pk_empid.
        """
        where = ["1 = 1"]
        params = []
        if filters.get('emp_code'):
            where.append("E.empcode LIKE ?")
            params.append(f"%{filters['emp_code']}%")
        if filters.get('manual_code'):
            where.append("E.manualempcode LIKE ?")
            params.append(f"%{filters['manual_code']}%")
        if filters.get('emp_name'):
            where.append("E.empname LIKE ?")
            params.append(f"%{filters['emp_name']}%")
        if filters.get('ddo_id'):
            where.append("E.fk_ddoid = ?")
            params.append(filters['ddo_id'])

        w_sql = " AND ".join(where)
        rows = DB.fetch_all(f"""
            SELECT
                E.pk_empid,
                E.empcode,
                E.manualempcode,
                LTRIM(RTRIM(ISNULL(E.empname, ''))) as empname,
                ISNULL(DDO.pk_ddoid, '') as ddo_id,
                LTRIM(RTRIM(ISNULL(DDO.Description, ''))) as ddo_name,
                AH.pk_anc,
                LTRIM(RTRIM(ISNULL(AH.HeadDescription, ''))) as head_description,
                LTRIM(RTRIM(ISNULL(FT.fundtype, ''))) as scheme_type,
                LTRIM(RTRIM(ISNULL(AH.Headcode, ''))) as budget_head,
                LTRIM(RTRIM(ISNULL(DS.designation, ''))) as designation,
                LTRIM(RTRIM(ISNULL(DP.description, ''))) as department,
                LTRIM(RTRIM(ISNULL(L.locname, ''))) as location_name,
                CASE WHEN O.dateofbirth IS NOT NULL THEN CONVERT(varchar, O.dateofbirth, 106) ELSE '' END as dob_fmt,
                CASE WHEN O.dateofjoining IS NOT NULL THEN CONVERT(varchar, O.dateofjoining, 106) ELSE '' END as doj_fmt,
                LTRIM(RTRIM(ISNULL(C.category, ''))) as category_name
            FROM SAL_Employee_Mst E
            INNER JOIN Acct_HeadCode AH ON E.fk_anc = AH.pk_anc
            LEFT JOIN fundtype_master FT ON COALESCE(AH.fk_fundid, E.fk_fundid) = FT.pk_fundid
            LEFT JOIN DDO_Mst DDO ON E.fk_ddoid = DDO.pk_ddoid
            LEFT JOIN SAL_Designation_Mst DS ON E.fk_desgid = DS.pk_desgid
            LEFT JOIN Department_Mst DP ON E.fk_deptid = DP.pk_deptid
            LEFT JOIN Location_Mst L ON E.fk_locid = L.pk_locid
            LEFT JOIN SAL_EmployeeOther_Details O ON E.pk_empid = O.fk_empid
            LEFT JOIN SAL_Category_Mst C ON O.fk_catid = C.pk_catid
            WHERE {w_sql}
            ORDER BY LTRIM(RTRIM(ISNULL(DDO.Description, ''))), AH.pk_anc ASC, E.pk_empid ASC
        """, params)
        return rows

    # ==========================================================================
    # 11. ORGANISATION DATA (Exact Live OrganisationStruct.aspx — all 5,651 rows)
    # ==========================================================================
    @staticmethod
    def get_organisation_data(filters=None):
        filters = filters or {}
        where = ["1 = 1"]
        params = []
        if filters.get('ctrl_id'):
            where.append("M.pk_Controllid = ?")
            params.append(filters['ctrl_id'])
        if filters.get('ddo_id'):
            where.append("M.pk_ddoid = ?")
            params.append(filters['ddo_id'])
        if filters.get('dept_id'):
            where.append("E.fk_deptid = ?")
            params.append(filters['dept_id'])
        if filters.get('q'):
            like = f"%{filters['q']}%"
            where.append("(E.empcode LIKE ? OR E.empname LIKE ? OR M.ctrl LIKE ? OR M.ddo LIKE ? OR DP.description LIKE ? OR DS.designation LIKE ?)")
            params.extend([like] * 6)

        w_sql = " AND ".join(where)
        from_sql = """
            FROM SAL_Employee_Mst E
            INNER JOIN Department_Mst DP ON E.fk_deptid = DP.pk_deptid
            CROSS APPLY (
                SELECT TOP 1
                    C.pk_Controllid,
                    LTRIM(RTRIM(ISNULL(C.description, ''))) as ctrl,
                    D.pk_ddoid,
                    LTRIM(RTRIM(ISNULL(D.Description, ''))) as ddo
                FROM Sal_DDO_Dept_Map_Dtl DD
                INNER JOIN Sal_DDO_Dept_Map_Mst DM ON DD.fk_ddmid = DM.pk_ddmid
                INNER JOIN DDO_Mst D ON DM.fk_ddoid = D.pk_ddoid
                INNER JOIN Sal_ControllingOffice_Mst C ON D.fk_Controllid = C.pk_Controllid
                WHERE DD.fk_deptid = E.fk_deptid
                ORDER BY C.description ASC, D.Description ASC
            ) M
            LEFT JOIN SAL_Section_Mst SEC ON E.fk_sectionid = SEC.pk_sectionid
            LEFT JOIN SMS_BranchMst BR ON E.fK_DesignspecId = BR.Pk_BranchId
            LEFT JOIN SAL_Designation_Mst DS ON E.fk_desgid = DS.pk_desgid
        """

        emp_rows = DB.fetch_all(f"""
            SELECT
                M.ctrl as ctrl_office,
                M.ddo as ddo_name,
                LTRIM(RTRIM(ISNULL(DP.description, ''))) as department,
                LTRIM(RTRIM(ISNULL(SEC.description, ''))) as section_name,
                LTRIM(RTRIM(ISNULL(BR.Branchname, ''))) as specialization,
                LTRIM(RTRIM(ISNULL(E.empcode, ''))) as empcode,
                LTRIM(RTRIM(ISNULL(E.empname, ''))) +
                  CASE WHEN NULLIF(LTRIM(RTRIM(ISNULL(DS.designation, ''))), '') IS NOT NULL
                       THEN ' (' + LTRIM(RTRIM(DS.designation)) + ')'
                       ELSE '' END as employee_label,
                ISNULL(DS.isteaching, 0) as isteaching
            {from_sql}
            WHERE {w_sql}
            ORDER BY M.ctrl ASC, M.ddo ASC, DP.description ASC,
                     ISNULL(SEC.description, '') ASC, ISNULL(BR.Branchname, '') ASC, E.empname ASC
        """, params)

        summary_row = DB.fetch_one(f"""
            SELECT
                COUNT(DISTINCT M.pk_Controllid) as offices,
                COUNT(DISTINCT M.pk_ddoid) as ddos,
                COUNT(DISTINCT E.fk_deptid) as depts,
                COUNT(E.pk_empid) as total_emp,
                SUM(CASE WHEN ISNULL(DS.isteaching, 0) = 1 THEN 1 ELSE 0 END) as teaching,
                SUM(CASE WHEN ISNULL(DS.isteaching, 0) = 0 THEN 1 ELSE 0 END) as nonteaching
            {from_sql}
            WHERE {w_sql}
        """, params) or {}

        totals = {
            'offices': int(summary_row.get('offices') or 0),
            'ddos': int(summary_row.get('ddos') or 0),
            'depts': int(summary_row.get('depts') or 0),
            'total_emp': int(summary_row.get('total_emp') or 0),
            'active_emp': int(summary_row.get('total_emp') or 0),
            'teaching': int(summary_row.get('teaching') or 0),
            'nonteaching': int(summary_row.get('nonteaching') or 0),
        }
        return emp_rows, totals

    # ==========================================================================
    # 12. GENERATE SENIORITY LIST / PROBATION PERIOD COMPLETE (Exact Live EST_GenerateProbationPeriod_Completed.aspx)
    # ==========================================================================
    @staticmethod
    def get_seniority_ddos_by_ctrl(ctrl_id):
        if not ctrl_id:
            return []
        return DB.fetch_all("""
            SELECT pk_ddoid as id,
                   CASE WHEN NULLIF(LTRIM(RTRIM(ISNULL(Code, ''))), '') IS NOT NULL
                        THEN '[ ' + LTRIM(RTRIM(Code)) + ' ] ' + LTRIM(RTRIM(Description))
                        ELSE LTRIM(RTRIM(Description)) END as name
            FROM DDO_Mst
            WHERE fk_Controllid = ?
            ORDER BY CASE WHEN TRY_CAST(LTRIM(RTRIM(Code)) AS INT) IS NULL THEN 1 ELSE 0 END,
                     TRY_CAST(LTRIM(RTRIM(Code)) AS INT),
                     LTRIM(RTRIM(Code)),
                     LTRIM(RTRIM(Description))
        """, [ctrl_id])

    @staticmethod
    def get_seniority_depts_by_ddo(ddo_id):
        if not ddo_id:
            return []
        return DB.fetch_all("""
            SELECT DISTINCT DP.pk_deptid as id, LTRIM(RTRIM(DP.description)) as name
            FROM Sal_DDO_Dept_Map_Mst DM
            INNER JOIN Sal_DDO_Dept_Map_Dtl DD ON DD.fk_ddmid = DM.pk_ddmid
            INNER JOIN Department_Mst DP ON DP.pk_deptid = DD.fk_deptid
            WHERE DM.fk_ddoid = ?
            ORDER BY LTRIM(RTRIM(DP.description))
        """, [ddo_id])

    @staticmethod
    def get_seniority_list(filters):
        """Exact live EST_GenerateProbationPeriod_Completed.aspx?Mwpid=5332 query (zero TOP cap):
        - Queries `sal_emp_promotion_increment_payrevision_detail` joined to `SAL_Employee_Mst`
        - Returns exact live columns: SrNo (stored seniority/serial), empcode, empname,
          NewDesignation, Department (matched Department_Mst for PP; NewDepartment for DE),
          level_type (ACADEMIC / ACP / FCP), plus ProbationCompleted / DueDatePP for export.
        - Supports Report Type = 'PP' (Probation Period) and 'DE' (Departmental Exam: Clear='C' / Non Clear='NC').
        """
        rt = (filters.get('report_type') or '').strip().upper()
        if rt not in ('PP', 'DE'):
            return []

        where = ["P.ProbationCompleted IS NOT NULL", "P.ProbationCompleted > '1901-01-01'"]
        params = []

        if filters.get('ctrl_id'):
            where.append("E.fk_controllingid = ?")
            params.append(filters['ctrl_id'])
        if filters.get('ddo_id'):
            where.append("E.fk_ddoid = ?")
            params.append(filters['ddo_id'])
        if filters.get('dept_id'):
            dept_row = DB.fetch_one("SELECT LTRIM(RTRIM(description)) as name FROM Department_Mst WHERE pk_deptid = ?", [filters['dept_id']])
            dept_name = (dept_row.get('name') or '') if dept_row else ''
            if dept_name:
                where.append("(LTRIM(RTRIM(ISNULL(P.NewDepartment, ''))) = ? OR E.fk_deptid = ?)")
                params.extend([dept_name, filters['dept_id']])
            else:
                where.append("E.fk_deptid = ?")
                params.append(filters['dept_id'])
        if filters.get('desg_id'):
            desg_row = DB.fetch_one("SELECT LTRIM(RTRIM(designation)) as name FROM SAL_Designation_Mst WHERE pk_desgid = ?", [filters['desg_id']])
            desg_name = (desg_row.get('name') or '') if desg_row else ''
            if desg_name:
                where.append("LTRIM(RTRIM(ISNULL(P.NewDesignation, ''))) = ?")
                params.append(desg_name)
            else:
                where.append("E.fk_desgid = ?")
                params.append(filters['desg_id'])

        fdate = safe_date_iso(filters.get('from_date'))
        tdate = safe_date_iso(filters.get('to_date'))
        if fdate:
            where.append("P.ProbationCompleted >= ?")
            params.append(fdate)
        if tdate:
            where.append("P.ProbationCompleted <= ?")
            params.append(tdate)

        if rt == 'DE':
            dept_exam_type = (filters.get('dept_exam_type') or 'C').strip().upper()
            if dept_exam_type == 'NC':
                where.append("""
                    NOT EXISTS (
                        SELECT 1 FROM SAL_EmployeeDepartmentalExam_Details EX
                        WHERE EX.fk_empid = E.pk_empid AND LTRIM(RTRIM(ISNULL(EX.Status, ''))) = 'P'
                    )
                """)
            else:
                where.append("""
                    EXISTS (
                        SELECT 1 FROM SAL_EmployeeDepartmentalExam_Details EX
                        WHERE EX.fk_empid = E.pk_empid AND LTRIM(RTRIM(ISNULL(EX.Status, ''))) = 'P'
                    )
                """)
            return DB.fetch_all(f"""
                SELECT
                    LTRIM(RTRIM(ISNULL(P.SrNo, ''))) as sr_no,
                    LTRIM(RTRIM(ISNULL(E.empcode, ''))) as empcode,
                    LTRIM(RTRIM(ISNULL(E.empname, ''))) as empname,
                    LTRIM(RTRIM(ISNULL(P.NewDesignation, ''))) as designation,
                    LTRIM(RTRIM(ISNULL(P.NewDepartment, ''))) as department,
                    LTRIM(RTRIM(ISNULL(E.level_type, ''))) as level_type,
                    CONVERT(varchar, P.ProbationCompleted, 103) as prob_date_fmt,
                    CONVERT(varchar, P.DueDatePP, 103) as due_pp_fmt
                FROM sal_emp_promotion_increment_payrevision_detail P
                INNER JOIN SAL_Employee_Mst E ON P.fk_empid = E.pk_empid
                WHERE {' AND '.join(where)}
                ORDER BY LTRIM(RTRIM(ISNULL(P.SrNo, ''))) ASC,
                         P.ProbationCompleted DESC,
                         P.pk_proincid ASC
            """, params)

        # Report Type = 'PP' (Probation Period)
        return DB.fetch_all(f"""
            SELECT
                LTRIM(RTRIM(ISNULL(P.SrNo, ''))) as sr_no,
                LTRIM(RTRIM(ISNULL(E.empcode, ''))) as empcode,
                LTRIM(RTRIM(ISNULL(E.empname, ''))) as empname,
                LTRIM(RTRIM(ISNULL(P.NewDesignation, ''))) as designation,
                LTRIM(RTRIM(ISNULL(DP.description, ''))) as department,
                LTRIM(RTRIM(ISNULL(E.level_type, ''))) as level_type,
                CONVERT(varchar, P.ProbationCompleted, 103) as prob_date_fmt,
                CONVERT(varchar, P.DueDatePP, 103) as due_pp_fmt
            FROM sal_emp_promotion_increment_payrevision_detail P
            INNER JOIN SAL_Employee_Mst E ON P.fk_empid = E.pk_empid
            LEFT JOIN Department_Mst DP ON LTRIM(RTRIM(DP.description)) = LTRIM(RTRIM(ISNULL(P.NewDepartment, '')))
            WHERE {' AND '.join(where)}
            ORDER BY LTRIM(RTRIM(ISNULL(P.SrNo, ''))) ASC,
                     LTRIM(RTRIM(ISNULL(E.level_type, ''))) ASC,
                     P.pk_proincid ASC
        """, params)


class ServiceBookSyncModel:
    """
    One-click Payroll -> Establishment Service Book Sync & Paper Verification Engine.
    Fetches Annual Increments, Pay Revisions, Promotions/Transfers, LTC, Loans/Advances,
    and Payroll-Verified Service Periods for an employee, lets the clerk review/edit
    every field against the physical Paper Service Book (or add missing paper entries),
    and saves directly into the authentic Establishment tables with duplicate protection.
    """

    @staticmethod
    def _norm_num(v):
        try:
            return f"{float(str(v).replace(',', '').strip()):.2f}"
        except Exception:
            return str(v or '').strip()

    @staticmethod
    def fetch_all_for_employee(emp_id):
        from calendar import monthrange
        from app.models.hrms import (
            EmployeeModel, IncrementModel, LTCModel,
            EmployeeLoanModel, ServiceVerificationModel,
        )
        emp = EmployeeModel.get_employee_full_details(emp_id)
        if not emp:
            return None

        natures = DB.fetch_all("SELECT pk_natureid as id, nature as name FROM SAL_Nature_Mst ORDER BY nature")

        # Existing Establishment records
        ex_inc = IncrementModel.get_employee_increments(emp_id, 'I')
        ex_promo = IncrementModel.get_employee_increments(emp_id, 'P')
        ex_ltc = LTCModel.get_employee_ltc(emp_id)
        ex_loans = EmployeeLoanModel.get_employee_loans(emp_id)
        ex_ver = ServiceVerificationModel.get_employee_service_verifications(emp_id)

        # Duplicate-detection lookup sets
        ex_inc_dates = {(r.get('dated_fmt') or '').strip() for r in ex_inc}
        ex_inc_basics = {
            (ServiceBookSyncModel._norm_num(r.get('earlierbasic')), ServiceBookSyncModel._norm_num(r.get('newbasic')))
            for r in ex_inc
        }
        ex_promo_keys = {
            ((r.get('dated_fmt') or '').strip(), (r.get('promotioncode') or '').strip().lower())
            for r in ex_promo
        }
        ex_ltc_blocks = {(r.get('blockyear') or '').strip().lower() for r in ex_ltc}
        ex_loan_keys = {
            ((r.get('date_fmt') or '').strip(), ServiceBookSyncModel._norm_num(r.get('Amount')))
            for r in ex_loans
        }
        ex_ver_keys = {
            ((r.get('from_date_fmt') or '').strip(), (r.get('to_date_fmt') or '').strip())
            for r in ex_ver
        }

        # ------------------------------------------------------------------
        # 1. ANNUAL INCREMENTS & PAY REVISIONS FROM SAL_Salary_Master + SAL_Employee_Increment
        # ------------------------------------------------------------------
        sm_rows = DB.fetch_all("""
            SELECT SM.fk_yearId, SM.fk_monthId,
                   ISNULL(SM.basic, 0) as basic, ISNULL(SM.gradepay, 0) as gradepay,
                   ISNULL(G.gradedetails, '') as pay_scale,
                   ISNULL(DS.designation, '') as desig,
                   ISNULL(DP.description, '') as dept,
                   ISNULL(DDO.Description, '') as ddo_name
            FROM SAL_Salary_Master SM
            LEFT JOIN SAL_Grade_Mst G ON SM.fk_gradeid = G.pk_gradeid
            LEFT JOIN SAL_Designation_Mst DS ON SM.fk_desgid = DS.pk_desgid
            LEFT JOIN Department_Mst DP ON SM.fk_deptid = DP.pk_deptid
            LEFT JOIN DDO_Mst DDO ON SM.fk_ddoid = DDO.pk_ddoid
            WHERE SM.fk_empid = ?
            ORDER BY SM.fk_yearId ASC, SM.fk_monthId ASC
        """, [emp_id])

        emp_inc_tbl = DB.fetch_all("""
            SELECT CONVERT(varchar, duedate, 103) as due_fmt,
                   CONVERT(varchar, dated, 103) as order_fmt,
                   ISNULL(PBasic, 0) as pbasic, ISNULL(NBasic, 0) as nbasic
            FROM SAL_Employee_Increment
            WHERE fk_empid = ?
            ORDER BY duedate ASC
        """, [emp_id])
        inc_tbl_map = {
            (ServiceBookSyncModel._norm_num(r['pbasic']), ServiceBookSyncModel._norm_num(r['nbasic'])): r
            for r in emp_inc_tbl
        }

        inc_candidates = []
        prev_sm = None
        for r in sm_rows:
            cur_b = float(r['basic'] or 0)
            if cur_b <= 0:
                continue
            if prev_sm is not None:
                prev_b = float(prev_sm['basic'] or 0)
                if cur_b != prev_b and prev_b > 0:
                    eff_date = f"01/{int(r['fk_monthId']):02d}/{int(r['fk_yearId'])}"
                    order_date = eff_date
                    pair_key = (f"{prev_b:.2f}", f"{cur_b:.2f}")
                    matched_inc = inc_tbl_map.get(pair_key)
                    if matched_inc:
                        eff_date = matched_inc.get('due_fmt') or eff_date
                        order_date = matched_inc.get('order_fmt') or eff_date

                    pct_jump = ((cur_b - prev_b) / prev_b) * 100.0
                    if pct_jump >= 25.0:
                        st_code = 'V'
                        order_no = 'Pay Revision (7th CPC / Payroll)'
                    else:
                        st_code = 'I'
                        order_no = 'Annual Increment'

                    exists = (eff_date in ex_inc_dates) or (pair_key in ex_inc_basics)
                    inc_candidates.append({
                        'eff_date': eff_date,
                        'order_date': order_date,
                        'order_no': order_no,
                        'status': st_code,
                        'old_scale': prev_sm['pay_scale'] or r['pay_scale'],
                        'new_scale': r['pay_scale'] or prev_sm['pay_scale'],
                        'old_basic': f"{prev_b:.0f}",
                        'new_basic': f"{cur_b:.0f}",
                        'old_gp': f"{float(prev_sm['gradepay'] or 0):.0f}",
                        'new_gp': f"{float(r['gradepay'] or 0):.0f}",
                        'ddo': r['ddo_name'] or emp.get('ddo_name') or '',
                        'dept': r['dept'] or emp.get('dept_name') or '',
                        'desig': r['desig'] or emp.get('designation') or '',
                        'remarks': f"Fetched from Payroll ({int(r['fk_monthId']):02d}/{int(r['fk_yearId'])})",
                        'already_exists': exists,
                    })
            prev_sm = r

        # ------------------------------------------------------------------
        # 2. PROMOTIONS / TRANSFERS FROM SAL_EmpPromotion_Details
        # ------------------------------------------------------------------
        pr_rows = DB.fetch_all("""
            SELECT P.pk_pid, P.promotioncode,
                   CONVERT(varchar, P.dated, 103) as dated_fmt,
                   CONVERT(varchar, ISNULL(P.dateofjoining, P.dated), 103) as doj_fmt,
                   LTRIM(RTRIM(ISNULL(P.ptstatus, 'P'))) as ptstatus,
                   ISNULL(P.title, '') as title,
                   ISNULL(D1.Description, '') as old_ddo, ISNULL(D2.Description, '') as new_ddo,
                   ISNULL(DP1.description, '') as old_dept, ISNULL(DP2.description, '') as new_dept,
                   ISNULL(DS1.designation, '') as old_desig, ISNULL(DS2.designation, '') as new_desig,
                   ISNULL(G1.gradedetails, '') as old_scale, ISNULL(G2.gradedetails, '') as new_scale,
                   ISNULL(P.earlierbasic, 0) as old_basic, ISNULL(P.newbasic, 0) as new_basic,
                   ISNULL(P.remarks, '') as remarks
            FROM SAL_EmpPromotion_Details P
            LEFT JOIN DDO_Mst D1 ON P.fk_ddoid = D1.pk_ddoid
            LEFT JOIN DDO_Mst D2 ON P.fk_newddoid = D2.pk_ddoid
            LEFT JOIN Department_Mst DP1 ON P.fk_deptid = DP1.pk_deptid
            LEFT JOIN Department_Mst DP2 ON P.fk_newdeptid = DP2.pk_deptid
            LEFT JOIN SAL_Designation_Mst DS1 ON P.fk_desgid = DS1.pk_desgid
            LEFT JOIN SAL_Designation_Mst DS2 ON P.fk_newdesgid = DS2.pk_desgid
            LEFT JOIN SAL_Grade_Mst G1 ON P.fk_gradeid = G1.pk_gradeid
            LEFT JOIN SAL_Grade_Mst G2 ON P.fk_newgradeid = G2.pk_gradeid
            WHERE P.fk_empid = ?
            ORDER BY P.dated ASC
        """, [emp_id])

        promo_candidates = []
        valid_promo_st = {'P', 'H', 'T', 'S2', 'S3', 'RD', 'CC', 'AD'}
        for r in pr_rows:
            st = (r['ptstatus'] or '').strip().upper()
            if st not in valid_promo_st:
                # Skip routine 'I' increment rows already covered in Section 1
                continue
            dt = (r['dated_fmt'] or '').strip()
            ord_no = (r['promotioncode'] or '').strip()
            exists = (dt, ord_no.lower()) in ex_promo_keys
            promo_candidates.append({
                'eff_date': dt,
                'order_date': dt,
                'doj': r['doj_fmt'] or dt,
                'order_no': ord_no,
                'status': st,
                'old_ddo': r['old_ddo'] or emp.get('ddo_name') or '',
                'new_ddo': r['new_ddo'] or emp.get('ddo_name') or '',
                'old_dept': r['old_dept'] or emp.get('dept_name') or '',
                'new_dept': r['new_dept'] or emp.get('dept_name') or '',
                'old_desig': r['old_desig'] or emp.get('designation') or '',
                'new_desig': r['new_desig'] or emp.get('designation') or '',
                'old_scale': r['old_scale'],
                'new_scale': r['new_scale'] or r['old_scale'],
                'old_basic': f"{float(r['old_basic'] or 0):.0f}",
                'new_basic': f"{float(r['new_basic'] or 0):.0f}",
                'remarks': r['remarks'] or f"Fetched from Payroll ({r['title'] or st})",
                'already_exists': exists,
            })

        # ------------------------------------------------------------------
        # 3. LTC AVAILED FROM SAL_LTCApply_Trn + SAL_LTCBlock_Mst
        # ------------------------------------------------------------------
        ltc_rows = DB.fetch_all("""
            SELECT L.Pk_LTCid,
                   CONVERT(varchar, L.dated, 103) as ltc_date,
                   ISNULL(CAST(B.FromYear AS varchar) + '-' + CAST(B.ToYear AS varchar), CAST(L.fk_yearid AS varchar)) as block_year,
                   ISNULL(L.Basic, 0) as basic_amt, ISNULL(L.DA, 0) as da_amt,
                   ISNULL(L.IT, 0) as it_amt, ISNULL(L.Total, 0) as net_amt,
                   ISNULL(L.fk_billid, '') as bill_id
            FROM SAL_LTCApply_Trn L
            LEFT JOIN SAL_LTCBlock_Mst B ON L.fk_blockid = B.Pk_blockid
            WHERE L.fk_empid = ?
            ORDER BY L.dated ASC
        """, [emp_id])

        ltc_candidates = []
        for r in ltc_rows:
            blk = (r['block_year'] or '').strip()
            exists = blk.lower() in ex_ltc_blocks
            gross = float(r['basic_amt'] or 0) + float(r['da_amt'] or 0)
            net = float(r['net_amt'] or 0) or gross
            ltc_candidates.append({
                'block_year': blk,
                'ltc_date': r['ltc_date'] or '',
                'amount': f"{net:.2f}",
                'gross_amount': f"{gross:.2f}",
                'remarks': f"Payroll Bill {r['bill_id']} | Basic {float(r['basic_amt'] or 0):.0f} + DA {float(r['da_amt'] or 0):.0f} - IT {float(r['it_amt'] or 0):.0f}",
                'already_exists': exists,
            })

        # ------------------------------------------------------------------
        # 4. LOANS & ADVANCES FROM SAL_LoanTransaction_Mst + SAL_LoanTransaction_Details
        # ------------------------------------------------------------------
        loan_rows = DB.fetch_all("""
            SELECT M.pk_lid,
                   CONVERT(varchar, M.ldated, 103) as loan_date,
                   ISNULL(H.description, 'Loan / Advance') as head_name,
                   ISNULL(D.lamount, 0) as lamount,
                   ISNULL(D.balAmount, 0) as bal_amt,
                   ISNULL(D.noOfInstalments, 0) as inst_cnt,
                   ISNULL(D.InstalmentAmount, 0) as inst_amt
            FROM SAL_LoanTransaction_Mst M
            INNER JOIN SAL_LoanTransaction_Details D ON D.fk_lid = M.pk_lid
            LEFT JOIN SAL_Head_Mst H ON M.fk_headid = H.pk_headid
            WHERE M.fk_empid = ?
            ORDER BY M.ldated ASC
        """, [emp_id])

        loan_candidates = []
        for r in loan_rows:
            dt = (r['loan_date'] or '').strip()
            amt = float(r['lamount'] or 0)
            exists = (dt, f"{amt:.2f}") in ex_loan_keys
            st_lbl = 'Closed' if float(r['bal_amt'] or 0) <= 0 else 'Active'
            loan_candidates.append({
                'loan_date': dt,
                'amount': f"{amt:.0f}",
                'purpose': f"{r['head_name']} (Payroll Ref: {r['pk_lid']}, {int(r['inst_cnt'] or 0)} inst. @ {float(r['inst_amt'] or 0):.0f})",
                'type': r['head_name'],
                'status': st_lbl,
                'already_exists': exists,
            })

        # ------------------------------------------------------------------
        # 5. SERVICE VERIFICATION SPAN FROM SAL_Salary_Master
        # ------------------------------------------------------------------
        ver_candidates = []
        if sm_rows:
            first_r, last_r = sm_rows[0], sm_rows[-1]
            fy, fm = int(first_r['fk_yearId']), int(first_r['fk_monthId'])
            ly, lm = int(last_r['fk_yearId']), int(last_r['fk_monthId'])
            last_day = monthrange(ly, lm)[1]
            from_d = f"01/{fm:02d}/{fy}"
            to_d = f"{last_day:02d}/{lm:02d}/{ly}"
            exists = (from_d, to_d) in ex_ver_keys
            ver_candidates.append({
                'from_date': from_d,
                'to_date': to_d,
                'payscale': f"{last_r['desig'] or emp.get('designation') or ''} | {last_r['pay_scale'] or emp.get('grade_details') or ''} | {last_r['ddo_name'] or emp.get('ddo_name') or ''}",
                'nature_id': emp.get('fk_natureid') or '',
                'allowances': 'DA, HRA, FMA as per university rules',
                'remarks': f"Verified from Payroll ({len(sm_rows)} monthly salary bills: {fm:02d}/{fy} to {lm:02d}/{ly})",
                'already_exists': exists,
            })

        return {
            'emp': emp,
            'natures': natures,
            'inc_candidates': inc_candidates,
            'promo_candidates': promo_candidates,
            'ltc_candidates': ltc_candidates,
            'loan_candidates': loan_candidates,
            'ver_candidates': ver_candidates,
            'existing': {
                'increments': ex_inc,
                'promotions': ex_promo,
                'ltc': ex_ltc,
                'loans': ex_loans,
                'verifications': ex_ver,
            },
        }

    @staticmethod
    def sync_selected(emp_id, form, user_id):
        from app.models.hrms import (
            IncrementModel, LTCModel, EmployeeLoanModel, ServiceVerificationModel,
        )
        counts = {'increments': 0, 'promotions': 0, 'ltc': 0, 'loans': 0, 'verifications': 0}

        # 1. Increments / Pay Revisions (checked rows)
        for idx in form.getlist('inc_sel'):
            eff = (form.get(f'inc_eff_date_{idx}') or '').strip()
            ord_no = (form.get(f'inc_order_no_{idx}') or '').strip()
            new_b = (form.get(f'inc_new_basic_{idx}') or '').strip()
            if not eff and not new_b:
                continue
            IncrementModel.save({
                'emp_id': emp_id,
                'dated': eff,
                'order_date': (form.get(f'inc_order_date_{idx}') or eff).strip(),
                'order_no': ord_no or 'Annual Increment',
                'promo_type': (form.get(f'inc_status_{idx}') or 'I').strip(),
                'old_scale': (form.get(f'inc_old_scale_{idx}') or '').strip(),
                'new_scale': (form.get(f'inc_new_scale_{idx}') or '').strip(),
                'old_basic': (form.get(f'inc_old_basic_{idx}') or '').strip(),
                'new_basic': new_b,
                'old_gp': (form.get(f'inc_old_gp_{idx}') or '0').strip(),
                'new_gp': (form.get(f'inc_new_gp_{idx}') or '0').strip(),
                'old_ddo': (form.get(f'inc_ddo_{idx}') or '').strip(),
                'new_ddo': (form.get(f'inc_ddo_{idx}') or '').strip(),
                'old_dept': (form.get(f'inc_dept_{idx}') or '').strip(),
                'new_dept': (form.get(f'inc_dept_{idx}') or '').strip(),
                'old_desg': (form.get(f'inc_desig_{idx}') or '').strip(),
                'new_desg': (form.get(f'inc_desig_{idx}') or '').strip(),
                'remarks': (form.get(f'inc_remarks_{idx}') or '').strip(),
            }, user_id)
            counts['increments'] += 1

        # 2. Promotions / Transfers (checked rows)
        for idx in form.getlist('promo_sel'):
            eff = (form.get(f'promo_eff_date_{idx}') or '').strip()
            ord_no = (form.get(f'promo_order_no_{idx}') or '').strip()
            if not eff and not ord_no:
                continue
            IncrementModel.save({
                'emp_id': emp_id,
                'dated': eff,
                'order_date': (form.get(f'promo_order_date_{idx}') or eff).strip(),
                'doj': (form.get(f'promo_doj_{idx}') or eff).strip(),
                'order_no': ord_no or 'Promotion/Transfer',
                'promo_type': (form.get(f'promo_status_{idx}') or 'P').strip(),
                'old_ddo': (form.get(f'promo_old_ddo_{idx}') or '').strip(),
                'new_ddo': (form.get(f'promo_new_ddo_{idx}') or '').strip(),
                'old_dept': (form.get(f'promo_old_dept_{idx}') or '').strip(),
                'new_dept': (form.get(f'promo_new_dept_{idx}') or '').strip(),
                'old_desg': (form.get(f'promo_old_desig_{idx}') or '').strip(),
                'new_desg': (form.get(f'promo_new_desig_{idx}') or '').strip(),
                'old_scale': (form.get(f'promo_old_scale_{idx}') or '').strip(),
                'new_scale': (form.get(f'promo_new_scale_{idx}') or '').strip(),
                'old_basic': (form.get(f'promo_old_basic_{idx}') or '').strip(),
                'new_basic': (form.get(f'promo_new_basic_{idx}') or '').strip(),
                'remarks': (form.get(f'promo_remarks_{idx}') or '').strip(),
            }, user_id)
            counts['promotions'] += 1

        # 3. LTC Availed (checked rows)
        for idx in form.getlist('ltc_sel'):
            blk = (form.get(f'ltc_block_{idx}') or '').strip()
            if not blk:
                continue
            LTCModel.save({
                'emp_id': emp_id,
                'block_year': blk,
                'ltc_date': (form.get(f'ltc_date_{idx}') or '').strip(),
                'amount': (form.get(f'ltc_amount_{idx}') or '0').strip(),
                'remarks': (form.get(f'ltc_remarks_{idx}') or '').strip(),
            }, user_id)
            counts['ltc'] += 1

        # 4. Loans & Advances (checked rows)
        for idx in form.getlist('loan_sel'):
            ldt = (form.get(f'loan_date_{idx}') or '').strip()
            lamt = (form.get(f'loan_amount_{idx}') or '').strip()
            if not ldt and not lamt:
                continue
            EmployeeLoanModel.save({
                'emp_id': emp_id,
                'loan_date': ldt,
                'amount': lamt,
                'purpose': (form.get(f'loan_purpose_{idx}') or '').strip(),
                'type': (form.get(f'loan_type_{idx}') or '').strip(),
                'status': (form.get(f'loan_status_{idx}') or 'Active').strip(),
            }, user_id)
            counts['loans'] += 1

        # 5. Service Verification Periods (checked rows)
        for idx in form.getlist('ver_sel'):
            fdt = (form.get(f'ver_from_{idx}') or '').strip()
            tdt = (form.get(f'ver_to_{idx}') or '').strip()
            if not fdt or not tdt:
                continue
            ServiceVerificationModel.save({
                'emp_id': emp_id,
                'from_date': fdt,
                'to_date': tdt,
                'payscale': (form.get(f'ver_payscale_{idx}') or '').strip(),
                'nature_id': (form.get(f'ver_nature_{idx}') or '').strip(),
                'allowances': (form.get(f'ver_allowances_{idx}') or '').strip(),
                'remarks': (form.get(f'ver_remarks_{idx}') or '').strip(),
            }, user_id)
            counts['verifications'] += 1

        return counts

