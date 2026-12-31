from datetime import datetime
from app.db import DB
from app.security import safe_int, safe_float, safe_str, safe_date_iso


class StudentAttendanceModel:
    """Data access layer for Student Attendance (Module 74) backed by live HAU FMS_* tables."""

    # ------------------------------------------------------------------
    # LOOKUPS & CASCADING DROPDOWNS
    # ------------------------------------------------------------------
    @staticmethod
    def get_colleges(loc_id=None):
        if loc_id:
            rows = DB.fetch_all("""
                SELECT pk_collegeid AS id,
                       collegename + CASE WHEN ISNULL(collegecode, '') <> '' THEN ' ( ' + collegecode + ' )' ELSE '' END AS name
                FROM SMS_College_Mst
                WHERE fk_locid = ?
                ORDER BY collegename
            """, [loc_id])
            if rows:
                return rows
        return DB.fetch_all("""
            SELECT pk_collegeid AS id,
                   collegename + CASE WHEN ISNULL(collegecode, '') <> '' THEN ' ( ' + collegecode + ' )' ELSE '' END AS name
            FROM SMS_College_Mst
            ORDER BY collegename
        """)

    @staticmethod
    def get_sessions():
        return DB.fetch_all("""
            SELECT pk_sessionid AS id, sessionname AS name, ISNULL(isadmissionopen, 0) AS is_open
            FROM SMS_AcademicSession_Mst
            ORDER BY sessionorder DESC, pk_sessionid DESC
        """)

    @staticmethod
    def get_degrees(college_id=None):
        if college_id:
            rows = DB.fetch_all("""
                SELECT DISTINCT D.pk_degreeid AS id,
                       D.degreename + CASE WHEN ISNULL(D.DegreeCode, '') <> '' THEN '  [' + D.DegreeCode + ']' ELSE '' END AS name,
                       D.degreename
                FROM SMS_CollegeDegreeBranchMap_Mst M
                INNER JOIN SMS_Degree_Mst D ON M.fk_degreeid = D.pk_degreeid
                WHERE M.fk_collegeid = ? AND D.degreename NOT LIKE '%---%'
                ORDER BY D.degreename
            """, [college_id])
            if rows:
                return rows
        return DB.fetch_all("""
            SELECT pk_degreeid AS id,
                   degreename + CASE WHEN ISNULL(DegreeCode, '') <> '' THEN '  [' + DegreeCode + ']' ELSE '' END AS name,
                   degreename
            FROM SMS_Degree_Mst
            WHERE degreename NOT LIKE '%---%'
            ORDER BY degreename
        """)

    @staticmethod
    def get_semesters(degree_id=None):
        if degree_id:
            rows = DB.fetch_all("""
                SELECT DISTINCT SM.pk_semesterid AS id,
                       LTRIM(RTRIM(SM.semester_roman)) AS name,
                       LTRIM(RTRIM(ISNULL(SM.semester_char, SM.semester_roman))) AS char_name,
                       SM.semesterorder,
                       SM.fk_degreeyearid AS year_id
                FROM SMS_DegreeCycle_Mst DC
                INNER JOIN SMS_Semester_Mst SM ON DC.fk_semesterid = SM.pk_semesterid
                WHERE DC.fk_degreeid = ?
                ORDER BY SM.semesterorder
            """, [degree_id])
            if rows:
                return rows
        return DB.fetch_all("""
            SELECT pk_semesterid AS id,
                   LTRIM(RTRIM(semester_roman)) AS name,
                   LTRIM(RTRIM(ISNULL(semester_char, semester_roman))) AS char_name,
                   semesterorder,
                   fk_degreeyearid AS year_id
            FROM SMS_Semester_Mst
            ORDER BY semesterorder
        """)

    @staticmethod
    def get_departments(degree_id=None):
        if degree_id:
            rows = DB.fetch_all("""
                SELECT DISTINCT B.Pk_BranchId AS id, B.Branchname AS name
                FROM SMS_CollegeDegreeBranchMap_Mst M
                INNER JOIN SMS_CollegeDegreeBranchMap_dtl D ON M.PK_Coldgbrid = D.fk_Coldgbrmapid
                INNER JOIN SMS_BranchMst B ON D.fk_branchid = B.Pk_BranchId
                WHERE M.fk_degreeid = ?
                ORDER BY B.Branchname
            """, [degree_id])
            if rows:
                return rows
        return DB.fetch_all("SELECT Pk_BranchId AS id, Branchname AS name FROM SMS_BranchMst ORDER BY Branchname")

    @staticmethod
    def get_courses(college_id=None, session_id=None, degree_id=None, semester_id=None):
        where = ["ISNULL(C.isobsolete, 0) = 0"]
        params = []
        if degree_id or session_id or semester_id:
            sql = """
                SELECT DISTINCT TOP 300 C.pk_courseid AS id,
                       C.coursecode + ' || ' + C.coursename AS name,
                       C.coursecode, C.coursename
                FROM SMS_StuCourseAllocation A
                INNER JOIN SMS_Course_Mst C ON A.fk_courseid = C.pk_courseid
                INNER JOIN SMS_DegreeCycle_Mst DC ON A.fk_degreecycleid = DC.pk_degreecycleid
                INNER JOIN SMS_Student_Mst S ON A.fk_sturegid = S.pk_sid
                WHERE 1=1
            """
            if college_id:
                sql += " AND S.fk_collegeid = ?"
                params.append(college_id)
            if session_id:
                sql += " AND A.fk_dgacasessionid = ?"
                params.append(session_id)
            if degree_id:
                sql += " AND DC.fk_degreeid = ?"
                params.append(degree_id)
            if semester_id:
                sql += " AND DC.fk_semesterid = ?"
                params.append(semester_id)
            sql += " ORDER BY C.coursecode"
            rows = DB.fetch_all(sql, params)
            if rows:
                return rows
        return DB.fetch_all("""
            SELECT TOP 200 pk_courseid AS id, coursecode + ' || ' + coursename AS name, coursecode, coursename
            FROM SMS_Course_Mst
            WHERE ISNULL(isobsolete, 0) = 0
            ORDER BY coursecode
        """)

    @staticmethod
    def get_batches(college_id=None, degree_id=None, semester_id=None, session_id=None, tp=None):
        """Batches from SMS_Batch_Mst (college/degree/session/semester/T-P) -> SMS_Batch_Dtl.pk_batchdtl (exact live parity)."""
        if not (college_id and degree_id and semester_id):
            return []
        tp_c = (safe_str(tp, 2) or '').upper()[:1]
        tp_sql = " AND LTRIM(RTRIM(B.theory_Practical)) = ?" if tp_c in ('T', 'P') else ""
        tp_params = [tp_c] if tp_c in ('T', 'P') else []
        try:
            rows = []
            if session_id and str(session_id).isdigit() and int(session_id) > 0:
                rows = DB.fetch_all(f"""
                    SELECT D.pk_batchdtl AS id,
                           LTRIM(RTRIM(D.name_of_batch)) AS name,
                           LTRIM(RTRIM(ISNULL(B.theory_Practical, ''))) AS tp
                    FROM SMS_Batch_Mst B
                    INNER JOIN SMS_Batch_Dtl D ON D.fk_batchid = B.pk_batchid
                    WHERE B.fk_collegeid = ? AND B.fk_sessionid = ? AND B.fk_degreeid = ?
                      AND B.fk_semesterid = ?{tp_sql}
                    ORDER BY D.pk_batchdtl ASC
                """, [college_id, int(session_id), degree_id, semester_id] + tp_params)
            if not rows:
                latest_bid = DB.fetch_scalar(f"""
                    SELECT TOP 1 B.pk_batchid
                    FROM SMS_Batch_Mst B
                    WHERE B.fk_collegeid = ? AND B.fk_degreeid = ?
                      AND B.fk_semesterid = ?{tp_sql}
                    ORDER BY B.fk_sessionid DESC, B.pk_batchid DESC
                """, [college_id, degree_id, semester_id] + tp_params)
                if latest_bid:
                    rows = DB.fetch_all("""
                        SELECT D.pk_batchdtl AS id,
                               LTRIM(RTRIM(D.name_of_batch)) AS name,
                               LTRIM(RTRIM(ISNULL(B.theory_Practical, ''))) AS tp
                        FROM SMS_Batch_Mst B
                        INNER JOIN SMS_Batch_Dtl D ON D.fk_batchid = B.pk_batchid
                        WHERE B.pk_batchid = ?
                        ORDER BY D.pk_batchdtl ASC
                    """, [latest_bid])
            return rows
        except Exception:
            return []

    @staticmethod
    def get_years():
        return DB.fetch_all("SELECT pk_degreeyearid AS id, degreeyear_char AS name FROM SMS_DegreeYear_Mst ORDER BY dgyearorder")

    @staticmethod
    def get_activities():
        return DB.fetch_all("SELECT PK_Actid AS id, Activity_name AS name FROM SMS_Activity_Mst ORDER BY Activity_name")

    # ------------------------------------------------------------------
    # 1. ATTENDANCE CONFIGURATION (FMS_Attendance_config)
    # ------------------------------------------------------------------
    @staticmethod
    def get_configs_paginated(page=1, per_page=10):
        offset = max(0, (page - 1) * per_page)
        total = DB.fetch_scalar("SELECT COUNT(*) FROM FMS_Attendance_config") or 0
        rows = DB.fetch_all(f"""
            SELECT C.Pk_conid AS id, C.Fk_Degreeid AS degree_id,
                   ISNULL(D.degreename, '') AS degreename,
                   LTRIM(RTRIM(ISNULL(C.TheoryPractical, ''))) AS tp_code,
                   CASE LTRIM(RTRIM(ISNULL(C.TheoryPractical, '')))
                        WHEN 'T' THEN 'Theory'
                        WHEN 'P' THEN 'Practical'
                        ELSE LTRIM(RTRIM(ISNULL(C.TheoryPractical, '')))
                   END AS tp_label,
                   ISNULL(C.Reqpercentage, 0) AS req_pct,
                   ISNULL(C.ODpercentage, 0) AS od_pct,
                   ISNULL(C.privilege, 0) AS privilege,
                   ISNULL(C.Backdate, 0) AS backdate
            FROM FMS_Attendance_config C
            LEFT JOIN SMS_Degree_Mst D ON C.Fk_Degreeid = D.pk_degreeid
            ORDER BY D.degreename, C.Pk_conid
            OFFSET {offset} ROWS FETCH NEXT {per_page} ROWS ONLY
        """)
        return rows, int(total)

    @staticmethod
    def save_config(data, user_id):
        pk_id = safe_int(data.get('pk_id'), 0)
        deg_id = safe_int(data.get('degree_id'), 0)
        tp = safe_str(data.get('theory_practical'), 2).upper()
        if tp in ('THEORY', 'T'):
            tp = 'T'
        elif tp in ('PRACTICAL', 'P'):
            tp = 'P'
        req_pct = safe_float(data.get('req_percentage'), 75.0, 0.0, 100.0)
        od_pct = safe_float(data.get('od_percentage'), 10.0, 0.0, 100.0)
        priv = safe_float(data.get('privilege'), 10.0, 0.0, 100.0)
        backdate = safe_int(data.get('backdate'), 7, 0, 3650)
        if not deg_id or tp not in ('T', 'P'):
            return False, 'Degree Name and Theory/Practical are required.'
        uid = safe_str(user_id, 15)
        if pk_id:
            DB.execute("""
                UPDATE FMS_Attendance_config
                SET Fk_Degreeid=?, TheoryPractical=?, Reqpercentage=?, ODpercentage=?,
                    privilege=?, Backdate=?, Lastupdated=GETDATE(), Lastupdatedby=?
                WHERE Pk_conid=?
            """, [deg_id, tp, req_pct, od_pct, priv, backdate, uid, pk_id])
            return True, 'Attendance configuration updated successfully.'
        dup = DB.fetch_scalar(
            "SELECT COUNT(*) FROM FMS_Attendance_config WHERE Fk_Degreeid=? AND LTRIM(RTRIM(TheoryPractical))=?",
            [deg_id, tp]
        )
        if dup:
            return False, 'Configuration already exists for this Degree and Theory/Practical.'
        DB.execute("""
            INSERT INTO FMS_Attendance_config
                (Fk_Degreeid, TheoryPractical, Reqpercentage, ODpercentage, privilege, Backdate, Lastupdated, Lastupdatedby)
            VALUES (?, ?, ?, ?, ?, ?, GETDATE(), ?)
        """, [deg_id, tp, req_pct, od_pct, priv, backdate, uid])
        return True, 'Attendance configuration saved successfully.'

    @staticmethod
    def delete_config(pk_id):
        return DB.execute("DELETE FROM FMS_Attendance_config WHERE Pk_conid = ?", [safe_int(pk_id, 0)])

    # ------------------------------------------------------------------
    # 2-4. MARK STUDENT ATTENDANCE (UG/MBA, PG, BACK)
    # ------------------------------------------------------------------
    @staticmethod
    def get_students_for_marking(filters, is_back=False, is_pg=False, teacher_emp_id=''):
        college_id = safe_int(filters.get('college_id'), 0)
        session_id = safe_int(filters.get('session_id'), 0)
        degree_id = safe_int(filters.get('degree_id'), 0)
        semester_id = safe_int(filters.get('semester_id'), 0)
        course_id = safe_int(filters.get('course_id'), 0)
        branch_id = safe_int(filters.get('branch_id'), 0)
        att_date = safe_date_iso(filters.get('att_date')) or datetime.now().strftime('%Y-%m-%d')
        tp = (safe_str(filters.get('theory_practical'), 5) or 'T')[:1].upper()
        lecture_no = safe_int(filters.get('lecture_no'), 1, 1, 10)
        batch_id = safe_int(filters.get('batch_id'), 0)

        if not (college_id and session_id and course_id):
            return [], None

        mst_tbl = 'FMS_StudentAttendanceBack_Mst' if is_back else 'FMS_StudentAttendance_Mst'
        dtl_tbl = 'FMS_StudentAttendanceBack_Dtls' if is_back else 'FMS_StudentAttendance_Dtls'

        sql = """
            SELECT DISTINCT S.pk_sid, S.fullname,
                   COALESCE(NULLIF(LTRIM(RTRIM(S.enrollmentno)), ''), NULLIF(LTRIM(RTRIM(S.AdmissionNo)), '')) AS admission_no,
                   DC.fk_degreeid, DC.fk_semesterid
            FROM SMS_StuCourseAllocation A
            INNER JOIN SMS_Student_Mst S ON A.fk_sturegid = S.pk_sid
            INNER JOIN SMS_DegreeCycle_Mst DC ON A.fk_degreecycleid = DC.pk_degreecycleid
            WHERE S.fk_collegeid = ? AND A.fk_dgacasessionid = ? AND A.fk_courseid = ?
              AND ISNULL(S.IsRegCancel, 0) = 0
        """
        params = [college_id, session_id, course_id]
        if degree_id:
            sql += " AND DC.fk_degreeid = ?"
            params.append(degree_id)
        if semester_id:
            sql += " AND DC.fk_semesterid = ?"
            params.append(semester_id)
        if branch_id:
            sql += " AND S.fk_branchid = ?"
            params.append(branch_id)
        if batch_id:
            sql += " AND S.fk_batchid_Pr = ?" if tp == 'P' else " AND S.fk_batchid_Th = ?"
            params.append(batch_id)
        if is_back:
            sql += " AND ISNULL(A.isbacklog, 0) = 1"
        elif is_pg:
            sql += " AND DC.fk_degreeid IN (SELECT pk_degreeid FROM SMS_Degree_Mst WHERE fk_degreetypeid IN (2, 4))"
        sql += " ORDER BY admission_no, S.fullname"
        students = DB.fetch_all(sql, params)

        # For 599 (M.Sc. Research) & 699 (Ph.D. Research), strictly filter to this guide's Major Advisees
        if teacher_emp_id:
            from app.models.smart_desk import SmartDeskModel
            c_meta = DB.fetch_one(
                "SELECT LTRIM(RTRIM(ISNULL(coursecode, ''))) AS coursecode, ISNULL(IsResearch, 0) AS is_research FROM SMS_Course_Mst WHERE pk_courseid = ?",
                [course_id],
            )
            if c_meta and SmartDeskModel.is_research_guide_course(c_meta['coursecode'], c_meta['is_research']):
                adv_sids = SmartDeskModel.get_advisor_student_ids(teacher_emp_id)
                students = [s for s in students if int(s['pk_sid']) in adv_sids]

        # Check existing master entry for this exact slot
        mst_sql = f"""
            SELECT TOP 1 Pk_AttId, IsLock, remark
            FROM {mst_tbl}
            WHERE Fk_CollegeId=? AND Fk_SessionId=? AND Fk_courseid=?
              AND AttDate=? AND LTRIM(RTRIM(theorypractical))=? AND Lectureno=?
        """
        mst_params = [college_id, session_id, course_id, att_date, tp, lecture_no]
        if degree_id:
            mst_sql += " AND Fk_DegreeId=?"
            mst_params.append(degree_id)
        if semester_id:
            mst_sql += " AND Fk_SemesterId=?"
            mst_params.append(semester_id)
        mst = DB.fetch_one(mst_sql, mst_params)
        existing_map = {}
        if mst:
            for d in DB.fetch_all(f"SELECT Fk_Stuid, LTRIM(RTRIM(Attandance)) AS st FROM {dtl_tbl} WHERE Fk_Attid = ?", [mst['Pk_AttId']]):
                existing_map[d['Fk_Stuid']] = d['st']

        for s in students:
            s['status'] = existing_map.get(s['pk_sid'], 'P')
        return students, mst

    @staticmethod
    def save_marked_attendance(filters, student_statuses, user_id, emp_id=None, is_back=False):
        college_id = safe_int(filters.get('college_id'), 0)
        session_id = safe_int(filters.get('session_id'), 0)
        degree_id = safe_int(filters.get('degree_id'), 0)
        semester_id = safe_int(filters.get('semester_id'), 0)
        course_id = safe_int(filters.get('course_id'), 0)
        branch_id = safe_int(filters.get('branch_id'), 0) or None
        att_date = safe_date_iso(filters.get('att_date')) or datetime.now().strftime('%Y-%m-%d')
        tp = (safe_str(filters.get('theory_practical'), 5) or 'T')[:1].upper()
        lecture_no = safe_int(filters.get('lecture_no'), 1, 1, 10)
        batch_id = safe_int(filters.get('batch_id'), 0)
        remark = safe_str(filters.get('remark'), 500)

        if not (college_id and session_id and course_id and student_statuses):
            return False, 'Required fields or student list missing.'

        # Derive degree/semester from first student if omitted (e.g. PG screen)
        if not degree_id or not semester_id:
            first_sid = next(iter(student_statuses.keys()))
            sinfo = DB.fetch_one("""
                SELECT TOP 1 DC.fk_degreeid, DC.fk_semesterid
                FROM SMS_Student_Mst S
                INNER JOIN SMS_DegreeCycle_Mst DC ON S.fk_degreecycleidcurrent = DC.pk_degreecycleid
                WHERE S.pk_sid = ?
            """, [first_sid])
            if sinfo:
                degree_id = degree_id or sinfo['fk_degreeid']
                semester_id = semester_id or sinfo['fk_semesterid']

        mst_tbl = 'FMS_StudentAttendanceBack_Mst' if is_back else 'FMS_StudentAttendance_Mst'
        dtl_tbl = 'FMS_StudentAttendanceBack_Dtls' if is_back else 'FMS_StudentAttendance_Dtls'

        existing = DB.fetch_one(f"""
            SELECT TOP 1 Pk_AttId FROM {mst_tbl}
            WHERE Fk_CollegeId=? AND Fk_DegreeId=? AND Fk_SemesterId=? AND Fk_courseid=?
              AND Fk_SessionId=? AND AttDate=? AND LTRIM(RTRIM(theorypractical))=? AND Lectureno=?
        """, [college_id, degree_id, semester_id, course_id, session_id, att_date, tp, lecture_no])

        uid = safe_str(user_id, 15)
        eid = safe_str(emp_id or user_id, 15)
        if existing:
            att_id = existing['Pk_AttId']
            DB.execute(f"""
                UPDATE {mst_tbl}
                SET LastUpdatedby=?, LastUpdaeddate=GETDATE(), remark=?
                WHERE Pk_AttId=?
            """, [uid, remark, att_id])
            DB.execute(f"DELETE FROM {dtl_tbl} WHERE Fk_Attid = ?", [att_id])
        else:
            if is_back:
                DB.execute("""
                    INSERT INTO FMS_StudentAttendanceBack_Mst
                        (Fk_CollegeId, Fk_DegreeId, Fk_SemesterId, Fk_Branchk, Fk_courseid, Fk_SessionId,
                         AttDate, IsLock, LastUpdatedby, LastUpdaeddate, theorypractical, Lectureno, Fk_batch, remark)
                    VALUES (?, ?, ?, ?, ?, ?, ?, 0, ?, GETDATE(), ?, ?, ?, ?)
                """, [college_id, degree_id, semester_id, branch_id, course_id, session_id,
                      att_date, uid, tp, lecture_no, batch_id, remark])
            else:
                DB.execute("""
                    INSERT INTO FMS_StudentAttendance_Mst
                        (Fk_CollegeId, Fk_DegreeId, Fk_SemesterId, Fk_Branchk, Fk_courseid, Fk_SessionId,
                         AttDate, IsLock, LastUpdatedby, LastUpdaeddate, theorypractical, Lectureno, Fk_batch, remark, MarkedBy, MarkedOn)
                    VALUES (?, ?, ?, ?, ?, ?, ?, 0, ?, GETDATE(), ?, ?, ?, ?, ?, GETDATE())
                """, [college_id, degree_id, semester_id, branch_id, course_id, session_id,
                      att_date, uid, tp, lecture_no, batch_id, remark, eid])
            att_id = DB.fetch_scalar(f"SELECT MAX(Pk_AttId) FROM {mst_tbl} WHERE Fk_CollegeId=? AND Fk_courseid=? AND AttDate=?", [college_id, course_id, att_date])

        valid_codes = {'P', 'A', 'OD', 'B', 'S', 'H', 'W'}
        for sid, st in student_statuses.items():
            code = (st or 'P').strip().upper()
            if code not in valid_codes:
                code = 'P'
            DB.execute(f"""
                INSERT INTO {dtl_tbl} (Fk_Attid, Fk_Stuid, Attandance, empid)
                VALUES (?, ?, ?, ?)
            """, [att_id, safe_int(sid, 0), code, eid])
        return True, f'Attendance saved for {len(student_statuses)} student(s) (ID #{att_id}).'

    # ------------------------------------------------------------------
    # 5. COLLEGE WISE SUSPEND CLASSES (sms_AttendanceSuspend)
    # ------------------------------------------------------------------
    @staticmethod
    def get_suspended_classes(page=1, per_page=15):
        offset = max(0, (page - 1) * per_page)
        total = DB.fetch_scalar("SELECT COUNT(*) FROM sms_AttendanceSuspend") or 0
        rows = DB.fetch_all(f"""
            SELECT A.pk_AttendanceSuspend AS id, A.fk_sid,
                   COALESCE(NULLIF(LTRIM(RTRIM(S.enrollmentno)), ''), S.AdmissionNo, CAST(A.fk_sid AS VARCHAR(20))) AS admission_no,
                   ISNULL(S.fullname, '') AS student_name,
                   CONVERT(VARCHAR(10), A.Date, 103) AS suspend_date,
                   LTRIM(RTRIM(ISNULL(A.Suspend, 'S'))) AS suspend_flag,
                   ISNULL(A.Remark, '') AS remark
            FROM sms_AttendanceSuspend A
            LEFT JOIN SMS_Student_Mst S ON A.fk_sid = S.pk_sid
            ORDER BY A.pk_AttendanceSuspend DESC
            OFFSET {offset} ROWS FETCH NEXT {per_page} ROWS ONLY
        """)
        return rows, int(total)

    @staticmethod
    def suspend_classes(data):
        college_id = safe_int(data.get('college_id'), 0)
        session_id = safe_int(data.get('session_id'), 0)
        degree_id = safe_int(data.get('degree_id'), 0)
        semester_id = safe_int(data.get('semester_id'), 0)
        from_dt = safe_date_iso(data.get('from_date'))
        to_dt = safe_date_iso(data.get('to_date')) or from_dt
        remark = safe_str(data.get('remark') or ('In Lieu Of' if data.get('in_lieu_of') else 'Full Day Suspended'), 100)
        if not (college_id and session_id and degree_id and semester_id and from_dt):
            return False, 'College, Session, Degree, Class, and From Date are required.'

        students = DB.fetch_all("""
            SELECT DISTINCT S.pk_sid
            FROM SMS_StuCourseAllocation A
            INNER JOIN SMS_Student_Mst S ON A.fk_sturegid = S.pk_sid
            INNER JOIN SMS_DegreeCycle_Mst DC ON A.fk_degreecycleid = DC.pk_degreecycleid
            WHERE S.fk_collegeid = ? AND A.fk_dgacasessionid = ? AND DC.fk_degreeid = ? AND DC.fk_semesterid = ?
              AND ISNULL(S.IsRegCancel, 0) = 0
        """, [college_id, session_id, degree_id, semester_id])
        if not students:
            return False, 'No active students found for the selected College/Session/Degree/Class.'
        cnt = 0
        for s in students[:500]:
            DB.execute("""
                INSERT INTO sms_AttendanceSuspend (fk_sid, Date, Suspend, Remark)
                VALUES (?, ?, 'S', ?)
            """, [s['pk_sid'], from_dt, remark])
            cnt += 1
        return True, f'Classes suspended for {cnt} student(s) on {from_dt}.'

    @staticmethod
    def delete_suspension(pk_id):
        return DB.execute("DELETE FROM sms_AttendanceSuspend WHERE pk_AttendanceSuspend = ?", [safe_int(pk_id, 0)])

    # ------------------------------------------------------------------
    # 6-7. ATTENDANCE LIST (HOD / ALL)
    # ------------------------------------------------------------------
    @staticmethod
    def get_attendance_list(filters):
        college_id = safe_int(filters.get('college_id'), 0)
        session_id = safe_int(filters.get('session_id'), 0)
        degree_id = safe_int(filters.get('degree_id'), 0)
        semester_id = safe_int(filters.get('semester_id'), 0)
        branch_id = safe_int(filters.get('branch_id'), 0)
        course_id = safe_int(filters.get('course_id'), 0)
        batch_id = safe_int(filters.get('batch_id'), 0)
        tp = safe_str(filters.get('theory_practical'), 5).upper()
        from_dt = safe_date_iso(filters.get('from_date'))
        to_dt = safe_date_iso(filters.get('to_date'))
        is_suspended = bool(filters.get('is_suspended'))

        if not (college_id and session_id):
            return []

        sql = """
            SELECT TOP 200 M.Pk_AttId AS id,
                   CONVERT(VARCHAR(10), M.AttDate, 103) AS att_date,
                   C.coursecode, C.coursename,
                   LTRIM(RTRIM(ISNULL(M.theorypractical, ''))) AS tp,
                   M.Lectureno AS lecture_no,
                   ISNULL(M.IsLock, 0) AS is_lock,
                   ISNULL(M.Halfday_Suspends, '') AS suspended_flag,
                   ISNULL(M.remark, '') AS remark,
                   COUNT(D.Pk_Attdtlid) AS total_students,
                   SUM(CASE WHEN LTRIM(RTRIM(D.Attandance)) IN ('P', 'OD', 'B') THEN 1 ELSE 0 END) AS present_cnt,
                   SUM(CASE WHEN LTRIM(RTRIM(D.Attandance)) = 'A' THEN 1 ELSE 0 END) AS absent_cnt,
                   SUM(CASE WHEN LTRIM(RTRIM(D.Attandance)) = 'H' THEN 1 ELSE 0 END) AS holiday_cnt,
                   SUM(CASE WHEN LTRIM(RTRIM(D.Attandance)) = 'W' THEN 1 ELSE 0 END) AS weekoff_cnt,
                   SUM(CASE WHEN LTRIM(RTRIM(D.Attandance)) = 'S' THEN 1 ELSE 0 END) AS suspend_cnt,
                   ISNULL(M.MarkedBy, M.LastUpdatedby) AS marked_by
            FROM FMS_StudentAttendance_Mst M
            INNER JOIN SMS_Course_Mst C ON M.Fk_courseid = C.pk_courseid
            LEFT JOIN FMS_StudentAttendance_Dtls D ON M.Pk_AttId = D.Fk_Attid
            WHERE M.Fk_CollegeId = ? AND M.Fk_SessionId = ?
        """
        params = [college_id, session_id]
        if degree_id:
            sql += " AND M.Fk_DegreeId = ?"
            params.append(degree_id)
        if semester_id:
            sql += " AND M.Fk_SemesterId = ?"
            params.append(semester_id)
        if branch_id:
            sql += " AND M.Fk_Branchk = ?"
            params.append(branch_id)
        if course_id:
            sql += " AND M.Fk_courseid = ?"
            params.append(course_id)
        if batch_id:
            sql += " AND M.Fk_batch = ?"
            params.append(batch_id)
        if tp in ('T', 'P'):
            sql += " AND LTRIM(RTRIM(M.theorypractical)) = ?"
            params.append(tp)
        if from_dt:
            sql += " AND M.AttDate >= ?"
            params.append(from_dt)
        if to_dt:
            sql += " AND M.AttDate <= ?"
            params.append(to_dt)
        if is_suspended:
            sql += " AND ISNULL(M.Halfday_Suspends, '') <> ''"
        sql += """
            GROUP BY M.Pk_AttId, M.AttDate, C.coursecode, C.coursename, M.theorypractical,
                     M.Lectureno, M.IsLock, M.Halfday_Suspends, M.remark, M.MarkedBy, M.LastUpdatedby
            ORDER BY M.AttDate DESC, M.Pk_AttId DESC
        """
        rows = DB.fetch_all(sql, params)
        for r in rows:
            tot = r['total_students'] or 0
            if tot and (r['holiday_cnt'] or 0) == tot:
                r['day_status'] = 'Holiday'
            elif tot and (r['weekoff_cnt'] or 0) == tot:
                r['day_status'] = 'Weekly Off'
            elif tot and (r['suspend_cnt'] or 0) == tot:
                r['day_status'] = 'Suspended'
            else:
                r['day_status'] = 'Working'
        return rows

    @staticmethod
    def toggle_lock(att_id, lock_val):
        return DB.execute("UPDATE FMS_StudentAttendance_Mst SET IsLock = ? WHERE Pk_AttId = ?", [1 if lock_val else 0, safe_int(att_id, 0)])

    # ------------------------------------------------------------------
    # 8. STUDENT APPROVAL & CONSOLIDATED PERCENTAGES
    # ------------------------------------------------------------------
    @staticmethod
    def get_consolidated_students(filters, min_pct_threshold=None):
        college_id = safe_int(filters.get('college_id'), 0)
        session_id = safe_int(filters.get('session_id'), 0)
        degree_id = safe_int(filters.get('degree_id'), 0)
        semester_id = safe_int(filters.get('semester_id'), 0)
        branch_id = safe_int(filters.get('branch_id'), 0)
        course_id = safe_int(filters.get('course_id'), 0)
        batch_id = safe_int(filters.get('batch_id'), 0)
        tp = (safe_str(filters.get('theory_practical'), 5) or '').upper()[:1]
        from_dt = safe_date_iso(filters.get('from_date'))
        to_dt = safe_date_iso(filters.get('to_date'))
        is_back = bool(filters.get('is_back'))

        if not (college_id and session_id and degree_id and semester_id):
            return []

        mst_tbl = 'FMS_StudentAttendanceBack_Mst' if is_back else 'FMS_StudentAttendance_Mst'
        dtl_tbl = 'FMS_StudentAttendanceBack_Dtls' if is_back else 'FMS_StudentAttendance_Dtls'

        sql = f"""
            SELECT TOP 300 S.pk_sid, S.fullname,
                   COALESCE(NULLIF(LTRIM(RTRIM(S.enrollmentno)), ''), S.AdmissionNo) AS admission_no,
                   ISNULL(S.phoneno, '') AS mobile,
                   COUNT(CASE WHEN LTRIM(RTRIM(D.Attandance)) IN ('P','A','OD','B') THEN 1 END) AS total_classes,
                   SUM(CASE WHEN LTRIM(RTRIM(D.Attandance)) = 'P' THEN 1 ELSE 0 END) AS present_cnt,
                   SUM(CASE WHEN LTRIM(RTRIM(D.Attandance)) = 'OD' THEN 1 ELSE 0 END) AS od_cnt,
                   SUM(CASE WHEN LTRIM(RTRIM(D.Attandance)) = 'B' THEN 1 ELSE 0 END) AS benefit_cnt,
                   SUM(CASE WHEN LTRIM(RTRIM(D.Attandance)) = 'A' THEN 1 ELSE 0 END) AS absent_cnt
            FROM {mst_tbl} M
            INNER JOIN {dtl_tbl} D ON M.Pk_AttId = D.Fk_Attid
            INNER JOIN SMS_Student_Mst S ON D.Fk_Stuid = S.pk_sid
            WHERE M.Fk_CollegeId = ? AND M.Fk_SessionId = ? AND M.Fk_DegreeId = ? AND M.Fk_SemesterId = ?
        """
        params = [college_id, session_id, degree_id, semester_id]
        if branch_id:
            sql += " AND S.fk_branchid = ?"
            params.append(branch_id)
        if course_id:
            sql += " AND M.Fk_courseid = ?"
            params.append(course_id)
        if batch_id:
            sql += " AND M.Fk_batch = ?"
            params.append(batch_id)
        if tp in ('T', 'P'):
            sql += " AND LTRIM(RTRIM(M.theorypractical)) = ?"
            params.append(tp)
        if from_dt:
            sql += " AND M.AttDate >= ?"
            params.append(from_dt)
        if to_dt:
            sql += " AND M.AttDate <= ?"
            params.append(to_dt)
        sql += " GROUP BY S.pk_sid, S.fullname, S.enrollmentno, S.AdmissionNo, S.phoneno ORDER BY admission_no, S.fullname"
        rows = DB.fetch_all(sql, params)
        req_cfg = DB.fetch_scalar(
            "SELECT TOP 1 Reqpercentage FROM FMS_Attendance_config WHERE Fk_Degreeid = ?", [degree_id]
        ) or 75.0

        out = []
        for r in rows:
            tot = r['total_classes'] or 0
            eff = (r['present_cnt'] or 0) + (r['od_cnt'] or 0) + (r['benefit_cnt'] or 0)
            pct = round((eff * 100.0 / tot), 2) if tot > 0 else 0.0
            r['effective_present'] = eff
            r['percentage'] = pct
            r['required_pct'] = float(req_cfg)
            r['eligible'] = pct >= float(req_cfg)
            if min_pct_threshold is not None and pct >= float(min_pct_threshold):
                continue
            out.append(r)
        return out

    # ------------------------------------------------------------------
    # 9. ATTENDANCE BENEFITS (FMS_StuAttendanceBenefits)
    # ------------------------------------------------------------------
    @staticmethod
    def search_student_for_benefit(admission_no):
        key = safe_str(admission_no, 50)
        if not key:
            return None, []
        stu = DB.fetch_one("""
            SELECT TOP 1 S.pk_sid, S.fullname,
                   COALESCE(NULLIF(LTRIM(RTRIM(S.enrollmentno)), ''), S.AdmissionNo) AS admission_no,
                   S.fk_degreeid, D.degreename, S.fk_curr_session, SES.sessionname,
                   DC.fk_semesterid, SM.semester_roman, C.collegename
            FROM SMS_Student_Mst S
            LEFT JOIN SMS_Degree_Mst D ON S.fk_degreeid = D.pk_degreeid
            LEFT JOIN SMS_College_Mst C ON S.fk_collegeid = C.pk_collegeid
            LEFT JOIN SMS_AcademicSession_Mst SES ON S.fk_curr_session = SES.pk_sessionid
            LEFT JOIN SMS_DegreeCycle_Mst DC ON S.fk_degreecycleidcurrent = DC.pk_degreecycleid
            LEFT JOIN SMS_Semester_Mst SM ON DC.fk_semesterid = SM.pk_semesterid
            WHERE LTRIM(RTRIM(S.enrollmentno)) = ? OR LTRIM(RTRIM(S.AdmissionNo)) = ?
        """, [key, key])
        if not stu:
            return None, []
        benefits = DB.fetch_all("""
            SELECT B.PK_ABID AS id, CONVERT(VARCHAR(10), B.AttDate, 103) AS att_date,
                   ISNULL(B.att_flag, 'B') AS att_flag,
                   ISNULL(B.IsMedicalBenefit, 0) AS is_medical,
                   ISNULL(B.Remarks, '') AS remarks,
                   ISNULL(SES.sessionname, '') AS sessionname,
                   ISNULL(SM.semester_roman, '') AS semester_roman
            FROM FMS_StuAttendanceBenefits B
            LEFT JOIN SMS_AcademicSession_Mst SES ON B.Fk_SessionId = SES.pk_sessionid
            LEFT JOIN SMS_Semester_Mst SM ON B.FK_semesterID = SM.pk_semesterid
            WHERE B.FK_SID = ?
            ORDER BY B.AttDate DESC, B.PK_ABID DESC
        """, [stu['pk_sid']])
        return stu, benefits

    @staticmethod
    def save_benefit(data, user_id):
        sid = safe_int(data.get('sid'), 0)
        deg_id = safe_int(data.get('degree_id'), 0)
        sem_id = safe_int(data.get('semester_id'), 0)
        ses_id = safe_int(data.get('session_id'), 0)
        att_dt = safe_date_iso(data.get('att_date'))
        flag = safe_str(data.get('att_flag') or 'B', 5).upper()
        is_med = 1 if data.get('is_medical') else 0
        remarks = safe_str(data.get('remarks'), 500)
        if not (sid and att_dt):
            return False, 'Student and Attendance Date are required.'
        DB.execute("""
            INSERT INTO FMS_StuAttendanceBenefits
                (FK_SID, Fk_DegreeId, FK_semesterID, Fk_SessionId, AttDate, Remarks, LastUpdatedby, LastUpdaeddate, att_flag, IsMedicalBenefit)
            VALUES (?, ?, ?, ?, ?, ?, ?, GETDATE(), ?, ?)
        """, [sid, deg_id or None, sem_id or None, ses_id or None, att_dt, remarks, safe_str(user_id, 50), flag, is_med])
        return True, 'Attendance benefit saved successfully.'

    @staticmethod
    def delete_benefit(pk_id):
        return DB.execute("DELETE FROM FMS_StuAttendanceBenefits WHERE PK_ABID = ?", [safe_int(pk_id, 0)])

    @staticmethod
    def get_benefit_report(filters):
        college_id = safe_int(filters.get('college_id'), 0)
        session_id = safe_int(filters.get('session_id'), 0)
        degree_id = safe_int(filters.get('degree_id'), 0)
        semester_id = safe_int(filters.get('semester_id'), 0)
        branch_id = safe_int(filters.get('branch_id'), 0)
        if not (college_id and session_id):
            return []
        sql = """
            SELECT TOP 300 B.PK_ABID AS id,
                   COALESCE(NULLIF(LTRIM(RTRIM(S.enrollmentno)), ''), S.AdmissionNo) AS admission_no,
                   S.fullname, CONVERT(VARCHAR(10), B.AttDate, 103) AS att_date,
                   ISNULL(B.att_flag, 'B') AS att_flag,
                   CASE WHEN ISNULL(B.IsMedicalBenefit, 0) = 1 THEN 'Yes' ELSE 'No' END AS is_medical,
                   ISNULL(B.Remarks, '') AS remarks
            FROM FMS_StuAttendanceBenefits B
            INNER JOIN SMS_Student_Mst S ON B.FK_SID = S.pk_sid
            WHERE S.fk_collegeid = ? AND B.Fk_SessionId = ?
        """
        params = [college_id, session_id]
        if degree_id:
            sql += " AND B.Fk_DegreeId = ?"
            params.append(degree_id)
        if semester_id:
            sql += " AND B.FK_semesterID = ?"
            params.append(semester_id)
        if branch_id:
            sql += " AND S.fk_branchid = ?"
            params.append(branch_id)
        sql += " ORDER BY B.AttDate DESC, S.fullname"
        return DB.fetch_all(sql, params)

    # ------------------------------------------------------------------
    # 12-15. MONTHLY & COURSE-WISE REPORTS
    # ------------------------------------------------------------------
    @staticmethod
    def get_monthly_report(filters, is_back=False):
        college_id = safe_int(filters.get('college_id'), 0)
        session_id = safe_int(filters.get('session_id'), 0)
        course_id = safe_int(filters.get('course_id'), 0)
        month = safe_int(filters.get('month'), 0)
        year = safe_int(filters.get('year'), 0)
        enroll = safe_str(filters.get('admission_no'), 50)
        if not (college_id and session_id and course_id):
            return []
        mst_tbl = 'FMS_StudentAttendanceBack_Mst' if is_back else 'FMS_StudentAttendance_Mst'
        dtl_tbl = 'FMS_StudentAttendanceBack_Dtls' if is_back else 'FMS_StudentAttendance_Dtls'
        sql = f"""
            SELECT TOP 300 S.pk_sid, S.fullname,
                   COALESCE(NULLIF(LTRIM(RTRIM(S.enrollmentno)), ''), S.AdmissionNo) AS admission_no,
                   COUNT(CASE WHEN LTRIM(RTRIM(D.Attandance)) IN ('P','A','OD','B') THEN 1 END) AS total_classes,
                   SUM(CASE WHEN LTRIM(RTRIM(D.Attandance)) IN ('P','OD','B') THEN 1 ELSE 0 END) AS present_cnt,
                   SUM(CASE WHEN LTRIM(RTRIM(D.Attandance)) = 'A' THEN 1 ELSE 0 END) AS absent_cnt
            FROM {mst_tbl} M
            INNER JOIN {dtl_tbl} D ON M.Pk_AttId = D.Fk_Attid
            INNER JOIN SMS_Student_Mst S ON D.Fk_Stuid = S.pk_sid
            WHERE M.Fk_CollegeId = ? AND M.Fk_SessionId = ? AND M.Fk_courseid = ?
        """
        params = [college_id, session_id, course_id]
        if month:
            sql += " AND MONTH(M.AttDate) = ?"
            params.append(month)
        if year:
            sql += " AND YEAR(M.AttDate) = ?"
            params.append(year)
        if enroll:
            sql += " AND (S.enrollmentno LIKE ? OR S.AdmissionNo LIKE ?)"
            params.extend([f'%{enroll}%', f'%{enroll}%'])
        sql += " GROUP BY S.pk_sid, S.fullname, S.enrollmentno, S.AdmissionNo ORDER BY admission_no"
        rows = DB.fetch_all(sql, params)
        for r in rows:
            tot = r['total_classes'] or 0
            r['percentage'] = round((r['present_cnt'] or 0) * 100.0 / tot, 2) if tot else 0.0
        return rows

    @staticmethod
    def get_monthly_daywise_matrix(filters, is_back=False):
        """Monthly Attendance Report: student x date matrix of P/A/OD/B/H/W/S codes for one course."""
        import calendar
        college_id = safe_int(filters.get('college_id'), 0)
        session_id = safe_int(filters.get('session_id'), 0)
        course_id = safe_int(filters.get('course_id'), 0)
        month = safe_int(filters.get('month'), 0)
        year = safe_int(filters.get('year'), 0)
        tp = (safe_str(filters.get('theory_practical'), 5) or '').upper()[:1]
        enroll = safe_str(filters.get('admission_no'), 50)
        if not (college_id and session_id and course_id and month and year):
            return [], []
        mst_tbl = 'FMS_StudentAttendanceBack_Mst' if is_back else 'FMS_StudentAttendance_Mst'
        dtl_tbl = 'FMS_StudentAttendanceBack_Dtls' if is_back else 'FMS_StudentAttendance_Dtls'
        sql = f"""
            SELECT S.pk_sid, S.fullname,
                   COALESCE(NULLIF(LTRIM(RTRIM(S.enrollmentno)), ''), S.AdmissionNo) AS admission_no,
                   DAY(M.AttDate) AS dd, M.Lectureno, LTRIM(RTRIM(D.Attandance)) AS code
            FROM {mst_tbl} M
            INNER JOIN {dtl_tbl} D ON M.Pk_AttId = D.Fk_Attid
            INNER JOIN SMS_Student_Mst S ON D.Fk_Stuid = S.pk_sid
            WHERE M.Fk_CollegeId = ? AND M.Fk_SessionId = ? AND M.Fk_courseid = ?
              AND MONTH(M.AttDate) = ? AND YEAR(M.AttDate) = ?
        """
        params = [college_id, session_id, course_id, month, year]
        if tp in ('T', 'P'):
            sql += " AND LTRIM(RTRIM(M.theorypractical)) = ?"
            params.append(tp)
        if enroll:
            sql += " AND (S.enrollmentno LIKE ? OR S.AdmissionNo LIKE ?)"
            params.extend([f'%{enroll}%', f'%{enroll}%'])
        sql += " ORDER BY admission_no, M.AttDate, M.Lectureno"
        data = DB.fetch_all(sql, params)
        days = list(range(1, calendar.monthrange(year, month)[1] + 1))
        students = {}
        for d in data:
            s = students.setdefault(d['pk_sid'], {
                'pk_sid': d['pk_sid'], 'fullname': d['fullname'], 'admission_no': d['admission_no'],
                'days': {}, 'total_classes': 0, 'present_cnt': 0, 'absent_cnt': 0,
            })
            code = d['code'] or ''
            prev = s['days'].get(d['dd'])
            if not prev:
                s['days'][d['dd']] = code
            elif code not in prev.split('/'):
                s['days'][d['dd']] = f"{prev}/{code}"
            if code in ('P', 'OD', 'B'):
                s['present_cnt'] += 1
                s['total_classes'] += 1
            elif code == 'A':
                s['absent_cnt'] += 1
                s['total_classes'] += 1
        rows = list(students.values())
        for r in rows:
            tot = r['total_classes']
            r['percentage'] = round(r['present_cnt'] * 100.0 / tot, 2) if tot else 0.0
        return rows, days

    @staticmethod
    def get_monthly_consolidated_matrix(filters, is_back=False):
        """Monthly Consolidated Attendance Report: student x course matrix (attended/held).
        Matches live Att_MonthlyConsolidatedRpt.aspx (optional Course, Month/Year, Department, Batch, T/P)."""
        college_id = safe_int(filters.get('college_id'), 0)
        session_id = safe_int(filters.get('session_id'), 0)
        degree_id = safe_int(filters.get('degree_id'), 0)
        semester_id = safe_int(filters.get('semester_id'), 0)
        branch_id = safe_int(filters.get('branch_id'), 0)
        course_id = safe_int(filters.get('course_id'), 0)
        batch_id = safe_int(filters.get('batch_id'), 0)
        month = safe_int(filters.get('month'), 0)
        year = safe_int(filters.get('year'), 0)
        tp = (safe_str(filters.get('theory_practical'), 5) or '').upper()[:1]
        if not (college_id and session_id):
            return [], []
        if not (degree_id or course_id):
            return [], []
        mst_tbl = 'FMS_StudentAttendanceBack_Mst' if is_back else 'FMS_StudentAttendance_Mst'
        dtl_tbl = 'FMS_StudentAttendanceBack_Dtls' if is_back else 'FMS_StudentAttendance_Dtls'
        sql = f"""
            SELECT S.pk_sid, S.fullname,
                   COALESCE(NULLIF(LTRIM(RTRIM(S.enrollmentno)), ''), S.AdmissionNo) AS admission_no,
                   C.pk_courseid, C.coursecode,
                   SUM(CASE WHEN LTRIM(RTRIM(D.Attandance)) IN ('P','OD','B') THEN 1 ELSE 0 END) AS attended,
                   SUM(CASE WHEN LTRIM(RTRIM(D.Attandance)) IN ('P','OD','B','A') THEN 1 ELSE 0 END) AS held
            FROM {mst_tbl} M
            INNER JOIN {dtl_tbl} D ON M.Pk_AttId = D.Fk_Attid
            INNER JOIN SMS_Student_Mst S ON D.Fk_Stuid = S.pk_sid
            INNER JOIN SMS_Course_Mst C ON M.Fk_courseid = C.pk_courseid
            WHERE M.Fk_CollegeId = ? AND M.Fk_SessionId = ?
        """
        params = [college_id, session_id]
        if degree_id:
            sql += " AND M.Fk_DegreeId = ?"
            params.append(degree_id)
        if semester_id:
            sql += " AND M.Fk_SemesterId = ?"
            params.append(semester_id)
        if branch_id:
            sql += " AND S.fk_branchid = ?"
            params.append(branch_id)
        if course_id:
            sql += " AND M.Fk_courseid = ?"
            params.append(course_id)
        if batch_id:
            sql += " AND M.Fk_batch = ?"
            params.append(batch_id)
        if month:
            sql += " AND MONTH(M.AttDate) = ?"
            params.append(month)
        if year:
            sql += " AND YEAR(M.AttDate) = ?"
            params.append(year)
        if tp in ('T', 'P'):
            sql += " AND LTRIM(RTRIM(M.theorypractical)) = ?"
            params.append(tp)
        sql += """ GROUP BY S.pk_sid, S.fullname, S.enrollmentno, S.AdmissionNo, C.pk_courseid, C.coursecode
                   ORDER BY admission_no, C.coursecode"""
        data = DB.fetch_all(sql, params)
        courses, seen, students = [], set(), {}
        for d in data:
            if d['pk_courseid'] not in seen:
                seen.add(d['pk_courseid'])
                courses.append({'id': d['pk_courseid'], 'code': d['coursecode']})
            s = students.setdefault(d['pk_sid'], {
                'pk_sid': d['pk_sid'], 'fullname': d['fullname'], 'admission_no': d['admission_no'],
                'courses': {}, 'total_classes': 0, 'present_cnt': 0,
            })
            s['courses'][d['pk_courseid']] = f"{d['attended'] or 0}/{d['held'] or 0}"
            s['present_cnt'] += d['attended'] or 0
            s['total_classes'] += d['held'] or 0
        courses.sort(key=lambda c: c['code'] or '')
        rows = list(students.values())
        for r in rows:
            tot = r['total_classes']
            r['absent_cnt'] = tot - r['present_cnt']
            r['percentage'] = round(r['present_cnt'] * 100.0 / tot, 2) if tot else 0.0
        return rows, courses

    @staticmethod
    def get_coursewise_aggregate(filters):
        college_id = safe_int(filters.get('college_id'), 0)
        session_id = safe_int(filters.get('session_id'), 0)
        degree_id = safe_int(filters.get('degree_id'), 0)
        semester_id = safe_int(filters.get('semester_id'), 0)
        branch_id = safe_int(filters.get('branch_id'), 0)
        batch_id = safe_int(filters.get('batch_id'), 0)
        from_dt = safe_date_iso(filters.get('from_date'))
        to_dt = safe_date_iso(filters.get('to_date'))
        if not (college_id and session_id and degree_id and semester_id):
            return []
        sql = """
            SELECT C.coursecode, C.coursename,
                   COUNT(DISTINCT M.Pk_AttId) AS lectures_held,
                   COUNT(DISTINCT D.Fk_Stuid) AS students_count,
                   SUM(CASE WHEN LTRIM(RTRIM(D.Attandance)) IN ('P','OD','B') THEN 1 ELSE 0 END) AS total_present,
                   COUNT(CASE WHEN LTRIM(RTRIM(D.Attandance)) IN ('P','A','OD','B') THEN 1 END) AS total_marked
            FROM FMS_StudentAttendance_Mst M
            INNER JOIN SMS_Course_Mst C ON M.Fk_courseid = C.pk_courseid
            LEFT JOIN FMS_StudentAttendance_Dtls D ON M.Pk_AttId = D.Fk_Attid
            WHERE M.Fk_CollegeId = ? AND M.Fk_SessionId = ? AND M.Fk_DegreeId = ? AND M.Fk_SemesterId = ?
        """
        params = [college_id, session_id, degree_id, semester_id]
        if branch_id:
            sql += " AND M.Fk_Branchk = ?"
            params.append(branch_id)
        if batch_id:
            sql += " AND M.Fk_batch = ?"
            params.append(batch_id)
        if from_dt:
            sql += " AND M.AttDate >= ?"
            params.append(from_dt)
        if to_dt:
            sql += " AND M.AttDate <= ?"
            params.append(to_dt)
        sql += " GROUP BY C.coursecode, C.coursename ORDER BY C.coursecode"
        rows = DB.fetch_all(sql, params)
        for r in rows:
            tm = r['total_marked'] or 0
            r['avg_pct'] = round((r['total_present'] or 0) * 100.0 / tm, 2) if tm else 0.0
        return rows

    # ------------------------------------------------------------------
    # 20-21. TIME TABLE (Fms_Roster_mst + FMS_RosterDay_dtl)
    # ------------------------------------------------------------------
    DAYS_MAP = {1: 'Monday', 2: 'Tuesday', 3: 'Wednesday', 4: 'Thursday', 5: 'Friday', 6: 'Saturday'}
    _MON_SHORT = {1: 'Jan', 2: 'Feb', 3: 'Mar', 4: 'Apr', 5: 'May', 6: 'Jun',
                  7: 'Jul', 8: 'Aug', 9: 'Sep', 10: 'Oct', 11: 'Nov', 12: 'Dec'}

    @staticmethod
    def get_exam_configs(degree_id=None, session_id=None):
        sql = """
            SELECT TOP 100 pk_exconfigid AS id, fk_monthid_from, fk_yearid_From,
                   fk_monthid_to, fk_yearid_To, fk_degreeid, fk_sessionid
            FROM SMS_ExamConfig_Mst
            WHERE ISNULL(isactive, 1) = 1
        """
        params = []
        if degree_id:
            sql += " AND fk_degreeid = ?"
            params.append(degree_id)
        if session_id:
            sql += " AND fk_sessionid = ?"
            params.append(session_id)
        sql += " ORDER BY pk_exconfigid DESC"
        rows = DB.fetch_all(sql, params)
        out = []
        for r in rows:
            mf = StudentAttendanceModel._MON_SHORT.get(safe_int(r.get('fk_monthid_from'), 0), str(r.get('fk_monthid_from') or ''))
            mt = StudentAttendanceModel._MON_SHORT.get(safe_int(r.get('fk_monthid_to'), 0), str(r.get('fk_monthid_to') or ''))
            yf = r.get('fk_yearid_From') or ''
            yt = r.get('fk_yearid_To') or ''
            out.append({'id': r['id'], 'name': f"{mf} {yf} - {mt} {yt}".strip()})
        return out

    @staticmethod
    def get_roster_list_paginated(loc_id=None, page=1, per_page=10):
        offset = max(0, (page - 1) * per_page)
        where = "1=1"
        params = []
        if loc_id:
            cnt_loc = DB.fetch_scalar("""
                SELECT COUNT(*)
                FROM Fms_Roster_mst M
                INNER JOIN SMS_College_Mst C ON M.fk_collegeid = C.pk_collegeid
                WHERE C.fk_locid = ?
            """, [loc_id]) or 0
            if cnt_loc > 0:
                where = "C.fk_locid = ?"
                params = [loc_id]
        total = DB.fetch_scalar(f"""
            SELECT COUNT(*)
            FROM Fms_Roster_mst M
            LEFT JOIN SMS_College_Mst C ON M.fk_collegeid = C.pk_collegeid
            WHERE {where}
        """, params) or 0
        rows = DB.fetch_all(f"""
            SELECT M.Pk_RosterId AS id,
                   M.fk_collegeid AS college_id,
                   M.fk_sessionid AS session_id,
                   M.fk_degreeid AS degree_id,
                   M.fk_semesterid AS semester_id,
                   M.fk_branchid AS branch_id,
                   M.fk_exconfigid AS exconfig_id,
                   SM.fk_degreeyearid AS year_id,
                   LTRIM(RTRIM(ISNULL(S.sessionname, ''))) AS session_name,
                   LTRIM(RTRIM(ISNULL(C.collegename, ''))) AS college_name,
                   LTRIM(RTRIM(ISNULL(D.degreename, ''))) AS degree_name,
                   LTRIM(RTRIM(ISNULL(SM.semester_char, SM.semester_roman))) AS class_name,
                   ISNULL((SELECT TOP 1 CONVERT(VARCHAR(10), R.AppliedFrom, 103)
                           FROM FMS_RosterDay_dtl R
                           WHERE R.fk_RosterId = M.Pk_RosterId AND R.AppliedFrom IS NOT NULL), '') AS applied_from,
                   (SELECT COUNT(*) FROM FMS_RosterDay_dtl R WHERE R.fk_RosterId = M.Pk_RosterId) AS slot_count
            FROM Fms_Roster_mst M
            LEFT JOIN SMS_AcademicSession_Mst S ON M.fk_sessionid = S.pk_sessionid
            LEFT JOIN SMS_College_Mst C ON M.fk_collegeid = C.pk_collegeid
            LEFT JOIN SMS_Degree_Mst D ON M.fk_degreeid = D.pk_degreeid
            LEFT JOIN SMS_Semester_Mst SM ON M.fk_semesterid = SM.pk_semesterid
            WHERE {where}
            ORDER BY S.sessionorder DESC, C.collegename, D.degreename, SM.semesterorder
            OFFSET {offset} ROWS FETCH NEXT {per_page} ROWS ONLY
        """, params)
        return rows, int(total)

    @staticmethod
    def get_roster_by_id(roster_id):
        return DB.fetch_one("""
            SELECT M.Pk_RosterId AS id,
                   M.fk_collegeid AS college_id,
                   M.fk_sessionid AS session_id,
                   M.fk_degreeid AS degree_id,
                   M.fk_semesterid AS semester_id,
                   M.fk_branchid AS branch_id,
                   M.fk_exconfigid AS exconfig_id,
                   SM.fk_degreeyearid AS year_id,
                   LTRIM(RTRIM(ISNULL(S.sessionname, ''))) AS session_name,
                   LTRIM(RTRIM(ISNULL(C.collegename, ''))) AS college_name,
                   LTRIM(RTRIM(ISNULL(D.degreename, ''))) AS degree_name,
                   LTRIM(RTRIM(ISNULL(SM.semester_char, SM.semester_roman))) AS class_name,
                   ISNULL((SELECT TOP 1 CONVERT(VARCHAR(10), R.AppliedFrom, 103)
                           FROM FMS_RosterDay_dtl R
                           WHERE R.fk_RosterId = M.Pk_RosterId AND R.AppliedFrom IS NOT NULL), '') AS applied_from
            FROM Fms_Roster_mst M
            LEFT JOIN SMS_AcademicSession_Mst S ON M.fk_sessionid = S.pk_sessionid
            LEFT JOIN SMS_College_Mst C ON M.fk_collegeid = C.pk_collegeid
            LEFT JOIN SMS_Degree_Mst D ON M.fk_degreeid = D.pk_degreeid
            LEFT JOIN SMS_Semester_Mst SM ON M.fk_semesterid = SM.pk_semesterid
            WHERE M.Pk_RosterId = ?
        """, [safe_int(roster_id, 0)])

    @staticmethod
    def delete_roster(roster_id):
        rid = safe_int(roster_id, 0)
        if not rid:
            return False
        DB.execute("DELETE FROM FMS_RosterDay_dtl WHERE fk_RosterId = ?", [rid])
        return DB.execute("DELETE FROM Fms_Roster_mst WHERE Pk_RosterId = ?", [rid])

    @staticmethod
    def get_timetable_rows(filters):
        roster_id = safe_int(filters.get('roster_id'), 0)
        session_id = safe_int(filters.get('session_id'), 0)
        college_id = safe_int(filters.get('college_id'), 0)
        degree_id = safe_int(filters.get('degree_id'), 0)
        semester_id = safe_int(filters.get('semester_id'), 0)
        branch_id = safe_int(filters.get('branch_id'), 0)
        exconfig_id = safe_int(filters.get('exconfig_id'), 0)
        day_id = safe_int(filters.get('day_id'), 0)
        sem_type = safe_str(filters.get('sem_type'), 10).lower()
        teacher = safe_str(filters.get('teacher'), 80)

        sql = """
            SELECT TOP 200 D.Pk_Rosterdtl_id AS id,
                   D.fk_dayid,
                   CONVERT(VARCHAR(5), D.StartTime, 108) AS start_time,
                   CONVERT(VARCHAR(5), D.EndTime, 108) AS end_time,
                   C.coursecode, C.coursename,
                   ISNULL(E.empname, D.fk_empid) AS teacher_name,
                   LTRIM(RTRIM(ISNULL(D.Lecture, ''))) AS lecture_type,
                   ISNULL(D.roomno, '') AS room_no,
                   ISNULL(D.Lecture_No, 1) AS lecture_no,
                   CONVERT(VARCHAR(10), D.AppliedFrom, 103) AS applied_from,
                   COL.collegename, DG.degreename, LTRIM(RTRIM(SM.semester_roman)) AS semester_roman
            FROM FMS_RosterDay_dtl D
            INNER JOIN Fms_Roster_mst M ON D.fk_RosterId = M.Pk_RosterId
            INNER JOIN SMS_Course_Mst C ON D.fk_courseid = C.pk_courseid
            LEFT JOIN SAL_Employee_Mst E ON D.fk_empid = E.pk_empid
            LEFT JOIN SMS_College_Mst COL ON M.fk_collegeid = COL.pk_collegeid
            LEFT JOIN SMS_Degree_Mst DG ON M.fk_degreeid = DG.pk_degreeid
            LEFT JOIN SMS_Semester_Mst SM ON M.fk_semesterid = SM.pk_semesterid
            WHERE 1=1
        """
        params = []
        if roster_id:
            sql += " AND M.Pk_RosterId = ?"
            params.append(roster_id)
        if session_id:
            sql += " AND M.fk_sessionid = ?"
            params.append(session_id)
        if college_id:
            sql += " AND M.fk_collegeid = ?"
            params.append(college_id)
        if degree_id:
            sql += " AND M.fk_degreeid = ?"
            params.append(degree_id)
        if semester_id:
            sql += " AND M.fk_semesterid = ?"
            params.append(semester_id)
        if branch_id:
            sql += " AND M.fk_branchid = ?"
            params.append(branch_id)
        if exconfig_id:
            sql += " AND M.fk_exconfigid = ?"
            params.append(exconfig_id)
        if day_id:
            sql += " AND D.fk_dayid = ?"
            params.append(day_id)
        if sem_type == 'odd':
            sql += " AND SM.semesterorder % 2 = 1"
        elif sem_type == 'even':
            sql += " AND SM.semesterorder % 2 = 0"
        if teacher:
            sql += " AND (E.empname LIKE ? OR D.fk_empid LIKE ?)"
            params.extend([f'%{teacher}%', f'%{teacher}%'])
        sql += " ORDER BY D.fk_dayid, D.StartTime, C.coursecode"
        rows = DB.fetch_all(sql, params)
        for r in rows:
            r['day_name'] = StudentAttendanceModel.DAYS_MAP.get(r['fk_dayid'], f"Day {r['fk_dayid']}")
        return rows
