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
            ORDER BY displayorder ASC, pk_id ASC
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
    def get_sar_employees(ddo_id=None, fin_id=None, cat_id=None, search=None, page=1, per_page=15):
        where = ["1=1"]
        params = []
        if ddo_id:
            where.append("S.fk_ddoid = ?")
            params.append(ddo_id)
        if fin_id:
            where.append("S.fk_finid = ?")
            params.append(fin_id)
        if cat_id:
            where.append("S.fk_categoryid = ?")
            params.append(safe_int(cat_id))
        if search:
            where.append("(E.empname LIKE ? OR E.empcode LIKE ?)")
            params.extend([f"%{search}%", f"%{search}%"])
        w_sql = " AND ".join(where)
        total = DB.fetch_scalar(f"""
            SELECT COUNT(*)
            FROM SAR_Employee_Mst S
            LEFT JOIN SAL_Employee_Mst E ON S.fk_empid = E.pk_empid
            WHERE {w_sql}
        """, params) or 0
        offset = max(0, (page - 1) * per_page)
        rows = DB.fetch_all(f"""
            SELECT
                S.pk_sarid, S.fk_ddoid, S.fk_finid, S.fk_categoryid, S.fk_empid,
                E.empcode, E.empname,
                DDO.Description as ddo_name,
                CAST(YEAR(F.date1) AS varchar) + '-' + CAST(YEAR(F.date2) AS varchar) as fin_year,
                C.description as category_name,
                E1.empname as reporting_officer,
                E2.empname as review_officer,
                E3.empname as accepting_officer,
                ISNULL(S.IsSubmit, 'N') as is_submit,
                ISNULL(S.FinalApproval, 0) as final_approval
            FROM SAR_Employee_Mst S
            LEFT JOIN SAL_Employee_Mst E ON S.fk_empid = E.pk_empid
            LEFT JOIN DDO_Mst DDO ON S.fk_ddoid = DDO.pk_ddoid
            LEFT JOIN SAL_Financial_Year F ON S.fk_finid = F.pk_finid
            LEFT JOIN SAR_Category_Mst C ON S.fk_categoryid = C.pk_categoryid
            LEFT JOIN SAL_Employee_Mst E1 ON S.fk_empid1 = E1.pk_empid
            LEFT JOIN SAL_Employee_Mst E2 ON S.fk_empid2 = E2.pk_empid
            LEFT JOIN SAL_Employee_Mst E3 ON S.fk_empid3 = E3.pk_empid
            WHERE {w_sql}
            ORDER BY S.pk_sarid DESC
            OFFSET ? ROWS FETCH NEXT ? ROWS ONLY
        """, params + [offset, per_page])
        return rows, int(total)

    @staticmethod
    def get_sar_employee_by_id(sar_id):
        return DB.fetch_one("""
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
        """, [safe_int(sar_id)])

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
        res_id = safe_str(form.get('fk_empid4'), 30) or None
        desg_doa = safe_date_iso(form.get('desgDOA'))
        grade_doa = safe_date_iso(form.get('gradeDOA'))
        remove_file = str(form.get('remove_file') or '0') == '1'
        if not fin_id or not emp_id or not cat_id:
            raise ValueError("DDO, Financial Year, Category, and Employee are required.")
        emp = DB.fetch_one(
            "SELECT fk_ddoid, fk_desgid, fk_natureid, fk_gradeid, curbasic, gradepay FROM SAL_Employee_Mst WHERE pk_empid = ?",
            [emp_id]
        )
        if not emp:
            raise ValueError("Selected employee not found.")
        ddo_final = ddo_id or emp.get('fk_ddoid') or 'CO-1'
        d_id = date_id_15()
        if edit_id:
            if uploaded_filename:
                return DB.execute("""
                    UPDATE SAR_Employee_Mst SET
                        fk_ddoid = ?, fk_categoryid = ?, fk_finid = ?, fk_empid = ?,
                        fk_empid1 = ?, fk_empid2 = ?, fk_empid3 = ?, fk_empid4 = ?,
                        desgDOA = ?, gradeDOA = ?, filename = ?, fk_updUserID = ?, fk_updDateID = ?
                    WHERE pk_sarid = ?
                """, [ddo_final, cat_id, fin_id, emp_id, rep_id, rev_id, acc_id, res_id, desg_doa, grade_doa, uploaded_filename, user_id, d_id, edit_id])
            elif remove_file:
                return DB.execute("""
                    UPDATE SAR_Employee_Mst SET
                        fk_ddoid = ?, fk_categoryid = ?, fk_finid = ?, fk_empid = ?,
                        fk_empid1 = ?, fk_empid2 = ?, fk_empid3 = ?, fk_empid4 = ?,
                        desgDOA = ?, gradeDOA = ?, filename = NULL, fk_updUserID = ?, fk_updDateID = ?
                    WHERE pk_sarid = ?
                """, [ddo_final, cat_id, fin_id, emp_id, rep_id, rev_id, acc_id, res_id, desg_doa, grade_doa, user_id, d_id, edit_id])
            return DB.execute("""
                UPDATE SAR_Employee_Mst SET
                    fk_ddoid = ?, fk_categoryid = ?, fk_finid = ?, fk_empid = ?,
                    fk_empid1 = ?, fk_empid2 = ?, fk_empid3 = ?, fk_empid4 = ?,
                    desgDOA = ?, gradeDOA = ?, fk_updUserID = ?, fk_updDateID = ?
                WHERE pk_sarid = ?
            """, [ddo_final, cat_id, fin_id, emp_id, rep_id, rev_id, acc_id, res_id, desg_doa, grade_doa, user_id, d_id, edit_id])
        return DB.execute("""
            INSERT INTO SAR_Employee_Mst (
                fk_ddoid, fk_categoryid, fk_finid, fk_empid,
                fk_empid1, fk_empid2, fk_empid3, fk_empid4,
                fk_desgid, fk_natureid, fk_gradeid, basicpay, gradepay,
                desgDOA, gradeDOA, filename, dated, IsSubmit,
                fk_insUserID, fk_updUserID, fk_insDateID, fk_updDateID
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, GETDATE(), 'N', ?, ?, ?, ?)
        """, [
            ddo_final, cat_id, fin_id, emp_id,
            rep_id, rev_id, acc_id, res_id,
            emp.get('fk_desgid') or 'CO-1', emp.get('fk_natureid') or 'KG-1', emp.get('fk_gradeid') or 'CO-1',
            emp.get('curbasic') or 0, emp.get('gradepay') or 0,
            desg_doa, grade_doa, uploaded_filename, user_id, user_id, d_id, d_id
        ])

    @staticmethod
    def delete_sar_employee(sar_id):
        return DB.execute("DELETE FROM SAR_Employee_Mst WHERE pk_sarid = ? AND ISNULL(FinalApproval, 0) = 0", [safe_int(sar_id)])

    # ==========================================================================
    # 8. CHECK LIST DETAILS (Sal_Emp_CheckList_Mst + Sal_Emp_CheckList_Dtl)
    # ==========================================================================
    @staticmethod
    def get_employee_checklist(emp_id):
        questions = EstablishmentExtModel.get_checklists()
        mst = DB.fetch_one("SELECT TOP 1 * FROM Sal_Emp_CheckList_Mst WHERE fk_empid = ? ORDER BY pk_ChkMstId DESC", [emp_id])
        ans_map = {}
        if mst:
            dtls = DB.fetch_all("SELECT * FROM Sal_Emp_CheckList_Dtl WHERE fk_ChkMstId = ?", [mst['pk_ChkMstId']])
            ans_map = {int(d['fk_quesId']): d for d in dtls if d.get('fk_quesId') is not None}
        merged = []
        for q in questions:
            d = ans_map.get(int(q['pk_id']), {})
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
    def get_saved_checklists():
        return DB.fetch_all("""
            SELECT TOP 100
                M.pk_ChkMstId, M.fk_empid, E.empcode, E.empname, DS.designation, DP.description as department,
                CONVERT(varchar, M.InsertDate, 103) as ins_date,
                (SELECT COUNT(*) FROM Sal_Emp_CheckList_Dtl D WHERE D.fk_ChkMstId = M.pk_ChkMstId) as item_count
            FROM Sal_Emp_CheckList_Mst M
            LEFT JOIN SAL_Employee_Mst E ON M.fk_empid = E.pk_empid
            LEFT JOIN SAL_Designation_Mst DS ON E.fk_desgid = DS.pk_desgid
            LEFT JOIN Department_Mst DP ON E.fk_deptid = DP.pk_deptid
            ORDER BY M.pk_ChkMstId DESC
        """)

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
            rv = safe_str(rem_vals[i] if i < len(rem_vals) else '', 300)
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
        return {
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
        }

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
    # 10. ESTABLISHMENT OFFICE-WISE REPORT
    # ==========================================================================
    @staticmethod
    def get_office_wise_report(filters):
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
        if filters.get('ddo_id'):
            where.append("E.fk_ddoid = ?")
            params.append(filters['ddo_id'])

        w_sql = " AND ".join(where)
        summary = DB.fetch_all(f"""
            SELECT
                ISNULL(DDO.pk_ddoid, '') as ddo_id,
                ISNULL(DDO.Description, 'Unassigned Office') as ddo_name,
                COUNT(*) as total_emp,
                SUM(CASE WHEN ISNULL(DS.isteaching, 0) = 1 THEN 1 ELSE 0 END) as teaching_cnt,
                SUM(CASE WHEN ISNULL(DS.isteaching, 0) = 0 THEN 1 ELSE 0 END) as nonteaching_cnt
            FROM SAL_Employee_Mst E
            LEFT JOIN DDO_Mst DDO ON E.fk_ddoid = DDO.pk_ddoid
            LEFT JOIN SAL_Designation_Mst DS ON E.fk_desgid = DS.pk_desgid
            WHERE {w_sql}
            GROUP BY DDO.pk_ddoid, DDO.Description
            ORDER BY DDO.Description
        """, params)

        employees = DB.fetch_all(f"""
            SELECT TOP 300
                E.pk_empid, E.empcode, E.manualempcode, E.empname,
                ISNULL(DDO.Description, '-') as ddo_name,
                ISNULL(DP.description, '-') as department,
                ISNULL(DS.designation, '-') as designation,
                ISNULL(L.locname, '-') as location_name,
                CASE WHEN ISNULL(DS.isteaching, 0) = 1 THEN 'Teaching' ELSE 'Non-Teaching' END as cadre,
                CONVERT(varchar, O.dateofjoining, 103) as doj_fmt,
                CONVERT(varchar, O.dateofretirement, 103) as dor_fmt,
                ISNULL(E.curbasic, 0) as curbasic
            FROM SAL_Employee_Mst E
            LEFT JOIN SAL_EmployeeOther_Details O ON E.pk_empid = O.fk_empid
            LEFT JOIN DDO_Mst DDO ON E.fk_ddoid = DDO.pk_ddoid
            LEFT JOIN Department_Mst DP ON E.fk_deptid = DP.pk_deptid
            LEFT JOIN SAL_Designation_Mst DS ON E.fk_desgid = DS.pk_desgid
            LEFT JOIN Location_Mst L ON E.fk_locid = L.pk_locid
            WHERE {w_sql}
            ORDER BY DDO.Description, DP.description, E.empname
        """, params)
        return summary, employees

    # ==========================================================================
    # 11. ORGANISATION DATA (Exact Live CCS HAU Organisational Structure)
    # ==========================================================================
    @staticmethod
    def get_organisation_data(filters=None):
        filters = filters or {}
        where = ["ISNULL(E.employeeleftstatus, 'N') = 'N'"]
        params = []
        if filters.get('ctrl_id'):
            where.append("E.fk_controllingid = ?")
            params.append(filters['ctrl_id'])
        if filters.get('ddo_id'):
            where.append("E.fk_ddoid = ?")
            params.append(filters['ddo_id'])
        if filters.get('dept_id'):
            where.append("E.fk_deptid = ?")
            params.append(filters['dept_id'])
        if filters.get('q'):
            like = f"%{filters['q']}%"
            where.append("(E.empcode LIKE ? OR E.empname LIKE ? OR CTRL.description LIKE ? OR DDO.Description LIKE ? OR DP.description LIKE ? OR DS.designation LIKE ?)")
            params.extend([like] * 6)

        w_sql = " AND ".join(where)
        emp_rows = DB.fetch_all(f"""
            SELECT TOP 1000
                ISNULL(CTRL.description, '') as ctrl_office,
                ISNULL(DDO.Description, '') as ddo_name,
                ISNULL(DP.description, '') as department,
                ISNULL(SEC.description, '') as section_name,
                ISNULL(BR.Branchname, '') as specialization,
                ISNULL(E.empcode, '') as empcode,
                LTRIM(RTRIM(ISNULL(E.empname, ''))) +
                  CASE WHEN NULLIF(LTRIM(RTRIM(ISNULL(DS.designation, ''))), '') IS NOT NULL
                       THEN ' (' + LTRIM(RTRIM(DS.designation)) + ')'
                       ELSE '' END as employee_label,
                ISNULL(DS.isteaching, 0) as isteaching
            FROM SAL_Employee_Mst E
            LEFT JOIN Sal_ControllingOffice_Mst CTRL ON E.fk_controllingid = CTRL.pk_Controllid
            LEFT JOIN DDO_Mst DDO ON E.fk_ddoid = DDO.pk_ddoid
            LEFT JOIN Department_Mst DP ON E.fk_deptid = DP.pk_deptid
            LEFT JOIN SAL_Section_Mst SEC ON E.fk_sectionid = SEC.pk_sectionid
            LEFT JOIN SMS_BranchMst BR ON E.fK_DesignspecId = BR.Pk_BranchId
            LEFT JOIN SAL_Designation_Mst DS ON E.fk_desgid = DS.pk_desgid
            WHERE {w_sql}
            ORDER BY CTRL.description, DDO.Description, DP.description, SEC.description, BR.Branchname, E.empname
        """, params)

        summary_row = DB.fetch_one(f"""
            SELECT
                COUNT(DISTINCT E.fk_controllingid) as offices,
                COUNT(DISTINCT E.fk_ddoid) as ddos,
                COUNT(DISTINCT E.fk_deptid) as depts,
                COUNT(E.pk_empid) as active_emp,
                SUM(CASE WHEN ISNULL(DS.isteaching, 0) = 1 THEN 1 ELSE 0 END) as teaching,
                SUM(CASE WHEN ISNULL(DS.isteaching, 0) = 0 THEN 1 ELSE 0 END) as nonteaching
            FROM SAL_Employee_Mst E
            LEFT JOIN Sal_ControllingOffice_Mst CTRL ON E.fk_controllingid = CTRL.pk_Controllid
            LEFT JOIN DDO_Mst DDO ON E.fk_ddoid = DDO.pk_ddoid
            LEFT JOIN Department_Mst DP ON E.fk_deptid = DP.pk_deptid
            LEFT JOIN SAL_Designation_Mst DS ON E.fk_desgid = DS.pk_desgid
            WHERE {w_sql}
        """, params) or {}

        totals = {
            'offices': int(summary_row.get('offices') or 0),
            'ddos': int(summary_row.get('ddos') or 0),
            'depts': int(summary_row.get('depts') or 0),
            'active_emp': int(summary_row.get('active_emp') or 0),
            'teaching': int(summary_row.get('teaching') or 0),
            'nonteaching': int(summary_row.get('nonteaching') or 0),
        }
        return emp_rows, totals

    # ==========================================================================
    # 12. GENERATE SENIORITY LIST / PROBATION PERIOD / DEPT EXAM
    # ==========================================================================
    @staticmethod
    def get_seniority_list(filters):
        raw_rt = (filters.get('report_type') or 'PP').strip()
        rt_map = {
            'PP': 'Probation Period',
            'Probation Period': 'Probation Period',
            'DE': 'Departmental Exam',
            'Departmental Exam': 'Departmental Exam',
            'SL': 'Seniority List',
            'Seniority List': 'Seniority List',
        }
        report_type = rt_map.get(raw_rt, 'Probation Period')
        where = ["E.employeeleftstatus = 'N'"]
        params = []
        if filters.get('ctrl_id'):
            where.append("E.fk_controllingid = ?")
            params.append(filters['ctrl_id'])
        if filters.get('ddo_id'):
            where.append("E.fk_ddoid = ?")
            params.append(filters['ddo_id'])
        if filters.get('dept_id'):
            where.append("E.fk_deptid = ?")
            params.append(filters['dept_id'])
        if filters.get('desg_id'):
            where.append("E.fk_desgid = ?")
            params.append(filters['desg_id'])

        fdate = safe_date_iso(filters.get('from_date'))
        tdate = safe_date_iso(filters.get('to_date'))

        if report_type == 'Departmental Exam':
            if fdate:
                where.append("O.dateofjoining >= ?")
                params.append(fdate)
            if tdate:
                where.append("O.dateofjoining <= ?")
                params.append(tdate)
            return DB.fetch_all(f"""
                SELECT TOP 300
                    E.pk_empid, E.empcode, E.manualempcode, E.empname,
                    ISNULL(DS.designation, '-') as designation,
                    ISNULL(DP.description, '-') as department,
                    ISNULL(DDO.Description, '-') as ddo_name,
                    CONVERT(varchar, O.dateofjoining, 103) as doj_fmt,
                    CONVERT(varchar, O.dateofbirth, 103) as dob_fmt,
                    EX.examname as extra_col1,
                    ISNULL(EX.passingyear, '-') as extra_col2,
                    ISNULL(EX.OrderNo, '-') as extra_col3
                FROM SAL_EmployeeDepartmentalExam_Details EX
                INNER JOIN SAL_Employee_Mst E ON EX.fk_empid = E.pk_empid
                LEFT JOIN SAL_EmployeeOther_Details O ON E.pk_empid = O.fk_empid
                LEFT JOIN SAL_Designation_Mst DS ON E.fk_desgid = DS.pk_desgid
                LEFT JOIN Department_Mst DP ON E.fk_deptid = DP.pk_deptid
                LEFT JOIN DDO_Mst DDO ON E.fk_ddoid = DDO.pk_ddoid
                WHERE {' AND '.join(where)}
                ORDER BY O.dateofjoining ASC, E.empname ASC
            """, params)

        if report_type == 'Probation Period':
            if fdate:
                where.append("ISNULL(FA.DueDatePP, FA.ProbationDate) >= ?")
                params.append(fdate)
            if tdate:
                where.append("ISNULL(FA.DueDatePP, FA.ProbationDate) <= ?")
                params.append(tdate)
            return DB.fetch_all(f"""
                SELECT TOP 300
                    E.pk_empid, E.empcode, E.manualempcode, E.empname,
                    ISNULL(DS.designation, '-') as designation,
                    ISNULL(DP.description, '-') as department,
                    ISNULL(DDO.Description, '-') as ddo_name,
                    CONVERT(varchar, ISNULL(FA.JoiningDate, O.dateofjoining), 103) as doj_fmt,
                    CONVERT(varchar, O.dateofbirth, 103) as dob_fmt,
                    CONVERT(varchar, FA.ProbationDate, 103) as extra_col1,
                    CONVERT(varchar, FA.DueDatePP, 103) as extra_col2,
                    ISNULL(FA.OrderNo, '-') as extra_col3
                FROM SAL_Employee_Mst E
                INNER JOIN SAL_FirstAppointment_Details FA ON FA.fk_empid = E.pk_empid
                LEFT JOIN SAL_EmployeeOther_Details O ON E.pk_empid = O.fk_empid
                LEFT JOIN SAL_Designation_Mst DS ON E.fk_desgid = DS.pk_desgid
                LEFT JOIN Department_Mst DP ON E.fk_deptid = DP.pk_deptid
                LEFT JOIN DDO_Mst DDO ON E.fk_ddoid = DDO.pk_ddoid
                WHERE {' AND '.join(where)}
                ORDER BY ISNULL(FA.DueDatePP, FA.JoiningDate) ASC, E.empname ASC
            """, params)

        # Default: Seniority List ordered by Designation Seniority + Date of Joining + DOB
        if fdate:
            where.append("O.dateofjoining >= ?")
            params.append(fdate)
        if tdate:
            where.append("O.dateofjoining <= ?")
            params.append(tdate)
        return DB.fetch_all(f"""
            SELECT TOP 300
                E.pk_empid, E.empcode, E.manualempcode, E.empname,
                ISNULL(DS.designation, '-') as designation,
                ISNULL(DP.description, '-') as department,
                ISNULL(DDO.Description, '-') as ddo_name,
                CONVERT(varchar, O.dateofjoining, 103) as doj_fmt,
                CONVERT(varchar, O.dateofbirth, 103) as dob_fmt,
                CONVERT(varchar, O.dateofretirement, 103) as extra_col1,
                CAST(ISNULL(DS.senioritylevel, 0) AS varchar) as extra_col2,
                ISNULL(CAT.category, '-') as extra_col3
            FROM SAL_Employee_Mst E
            LEFT JOIN SAL_EmployeeOther_Details O ON E.pk_empid = O.fk_empid
            LEFT JOIN SAL_Designation_Mst DS ON E.fk_desgid = DS.pk_desgid
            LEFT JOIN Department_Mst DP ON E.fk_deptid = DP.pk_deptid
            LEFT JOIN DDO_Mst DDO ON E.fk_ddoid = DDO.pk_ddoid
            LEFT JOIN SAL_Category_Mst CAT ON O.fk_catid = CAT.pk_catid
            WHERE {' AND '.join(where)}
            ORDER BY O.dateofjoining ASC, O.dateofbirth ASC, E.empname ASC
        """, params)
