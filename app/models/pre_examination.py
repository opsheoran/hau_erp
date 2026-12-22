from datetime import datetime
from app.db import DB
from app.security import safe_date_iso, safe_int, safe_str


class PreExamModel:
    """SQL Server data access layer for Pre-Examination (Module 86 — all 17 live pages)."""

    @staticmethod
    def get_sessions():
        return DB.fetch_all("""
            SELECT pk_sessionid AS id, sessionname AS name
            FROM SMS_AcademicSession_Mst ORDER BY sessionorder DESC, pk_sessionid DESC
        """)

    @staticmethod
    def get_colleges():
        return DB.fetch_all("SELECT pk_collegeid AS id, collegename AS name FROM SMS_College_Mst ORDER BY collegename")

    @staticmethod
    def get_degrees():
        return DB.fetch_all("SELECT pk_degreeid AS id, degreename AS name FROM SMS_Degree_Mst ORDER BY degreename")

    @staticmethod
    def get_semesters():
        return DB.fetch_all("SELECT pk_semesterid AS id, semester_roman AS name, semester_char AS char_name, fk_degreeyearid AS year_id FROM SMS_Semester_Mst ORDER BY semesterorder, pk_semesterid")

    @staticmethod
    def get_degree_years():
        return DB.fetch_all("SELECT pk_degreeyearid AS id, degreeyear_char AS name FROM SMS_DegreeYear_Mst ORDER BY dgyearorder, pk_degreeyearid")

    @staticmethod
    def get_exam_configs(session_id=0, degree_id=0):
        where, p = "WHERE 1=1", []
        if safe_int(session_id, 0): where += " AND C.fk_sessionid = ?"; p.append(safe_int(session_id, 0))
        if safe_int(degree_id, 0): where += " AND C.fk_degreeid = ?"; p.append(safe_int(degree_id, 0))
        return DB.fetch_all(f"""
            SELECT TOP 200 C.pk_exconfigid AS id,
                   ISNULL(D.degreename, '') + ' [' + ISNULL(S.sessionname, '') + ' | ' +
                   CAST(ISNULL(C.fk_monthid_from,1) AS VARCHAR(2)) + '/' + CAST(ISNULL(C.fk_yearid_From,2024) AS VARCHAR(4)) + ']' AS name
            FROM SMS_ExamConfig_Mst C
            LEFT JOIN SMS_Degree_Mst D ON C.fk_degreeid = D.pk_degreeid
            LEFT JOIN SMS_AcademicSession_Mst S ON C.fk_sessionid = S.pk_sessionid
            {where} ORDER BY C.pk_exconfigid DESC
        """, p)

    @staticmethod
    def get_slots(only_active=False):
        where = "WHERE ISNULL(IsActive, 0) = 1" if only_active else ""
        return DB.fetch_all(f"""
            SELECT PK_slotid AS id, SlotName AS slot_name,
                   CONVERT(VARCHAR(5), StartTime, 108) AS start_time,
                   CONVERT(VARCHAR(5), EndTime, 108) AS end_time,
                   ISNULL(IsActive, 0) AS is_active
            FROM SMS_timeTableSlot_mst {where}
            ORDER BY PK_slotid ASC
        """)

    @staticmethod
    def get_centers():
        return DB.fetch_all("""
            SELECT Pk_ExamCenter AS id, CenterName AS center_name, ISNULL(CenterCode, '') AS center_code,
                   ISNULL(CenterType, '') AS center_type,
                   ISNULL(AccommodationCapacityT, 0) AS cap_t,
                   ISNULL(AccommodationCapacityP, 0) AS cap_p,
                   ISNULL(Address, '') AS address,
                   ISNULL(ContactPrsnDtl, '') AS contact_person,
                   (SELECT COUNT(*) FROM Sms_ExamCenterRoom_Dtl R WHERE R.fk_ExamCenter = Sms_ExamCenterMst.Pk_ExamCenter) AS room_count
            FROM Sms_ExamCenterMst ORDER BY Pk_ExamCenter ASC
        """)

    @staticmethod
    def get_rooms(center_id=0, session_id=0):
        where, p = "WHERE 1=1", []
        if safe_int(center_id, 0): where += " AND R.fk_ExamCenter = ?"; p.append(safe_int(center_id, 0))
        if safe_int(session_id, 0): where += " AND R.fk_sessionid = ?"; p.append(safe_int(session_id, 0))
        return DB.fetch_all(f"""
            SELECT R.pk_room AS id, R.fk_ExamCenter AS center_id,
                   ISNULL(C.CenterName, '') AS center_name,
                   R.HallNumber AS hall_no, R.[Rows] AS num_rows, R.[Columns] AS num_cols,
                   (ISNULL(R.[Rows],0) * ISNULL(R.[Columns],0)) AS capacity,
                   ISNULL(R.TheoryPractical, 'T') AS tp, ISNULL(R.Description, '') AS description,
                   'Hall-' + CAST(ISNULL(R.HallNumber, R.pk_room) AS VARCHAR(20)) +
                   CASE WHEN ISNULL(R.Description,'')<>'' THEN ' (' + R.Description + ')' ELSE '' END AS label
            FROM Sms_ExamCenterRoom_Dtl R
            LEFT JOIN Sms_ExamCenterMst C ON R.fk_ExamCenter = C.Pk_ExamCenter
            {where} ORDER BY C.CenterName, R.HallNumber
        """, p)

    @staticmethod
    def get_exam_dates(session_id=0, slot_id=0):
        where, p = "WHERE 1=1", []
        if safe_int(session_id, 0): where += " AND M.fk_sessionid = ?"; p.append(safe_int(session_id, 0))
        if safe_int(slot_id, 0): where += " AND D.fk_slotid = ?"; p.append(safe_int(slot_id, 0))
        return DB.fetch_all(f"""
            SELECT DISTINCT CONVERT(VARCHAR(10), D.dateOfExam, 23) AS iso_date,
                   CONVERT(VARCHAR(10), D.dateOfExam, 103) AS disp_date
            FROM SMS_examSchedule_dtl D
            INNER JOIN SMS_examSchedule_mst M ON D.fk_examScheduleid = M.pk_examScheduleid
            {where} ORDER BY iso_date DESC
        """, p)

    @staticmethod
    def get_employees_dropdown(limit=300):
        return DB.fetch_all(f"""
            SELECT TOP {int(limit)} pk_empid AS id,
                   ISNULL(empcode, pk_empid) + ' | ' + ISNULL(empname, '') AS label
            FROM SAL_Employee_Mst WHERE ISNULL(employeeleftstatus, 'N') = 'N' ORDER BY empname
        """)

    # ------------------------------------------------------------------
    # DASHBOARD SUMMARY (2 Live Highcharts Charts)
    # ------------------------------------------------------------------
    @staticmethod
    def get_dashboard_summary(session_id=0):
        sid = safe_int(session_id, 0)
        if not sid:
            sid = DB.fetch_scalar("SELECT TOP 1 fk_sessionid FROM SMS_RollNumber_Mst WHERE fk_sessionid IS NOT NULL ORDER BY fk_sessionid DESC") or 0
        roll_cnt = DB.fetch_scalar("""
            SELECT COUNT(*) FROM SMS_RollNumber_Dtl D
            INNER JOIN SMS_RollNumber_Mst M ON D.fk_RollNoid = M.Pk_rollnoid
            WHERE (? = 0 OR M.fk_sessionid = ?)
        """, [sid, sid]) or 0
        seat_cnt = DB.fetch_scalar("""
            SELECT COUNT(*) FROM Sms_SittingArrangement_dtl D
            INNER JOIN Sms_SittingArrangement_mst M ON D.fk_sittingid = M.Pk_sittingid
            WHERE (? = 0 OR M.fk_sessionid = ?)
        """, [sid, sid]) or 0
        sched_cnt = DB.fetch_scalar("""
            SELECT COUNT(*) FROM SMS_examSchedule_dtl D
            INNER JOIN SMS_examSchedule_mst M ON D.fk_examScheduleid = M.pk_examScheduleid
            WHERE (? = 0 OR M.fk_sessionid = ?)
        """, [sid, sid]) or 0
        invig_cnt = DB.fetch_scalar("""
            SELECT COUNT(*) FROM SMS_InvigilatorAlloc_dtl I
            INNER JOIN Sms_SittingArrangement_mst M ON I.fk_sittingid = M.Pk_sittingid
            WHERE (? = 0 OR M.fk_sessionid = ?)
        """, [sid, sid]) or 0
        centers_cnt = DB.fetch_scalar("SELECT COUNT(*) FROM Sms_ExamCenterMst") or 0
        slots_cnt = DB.fetch_scalar("SELECT COUNT(*) FROM SMS_timeTableSlot_mst") or 0

        # Exact live Examination Details & Regular/Backlog stats from SMS_StuCourseAllocation
        reg_back = DB.fetch_one("""
            SELECT SUM(CASE WHEN ISNULL(isbacklog, 0) = 0 THEN 1 ELSE 0 END) AS reg_cnt,
                   SUM(CASE WHEN ISNULL(isbacklog, 0) = 1 THEN 1 ELSE 0 END) AS back_cnt,
                   SUM(CASE WHEN ISNULL(IsAppliedForExamination, 0) = 1 THEN 1 ELSE 0 END) AS applied_cnt,
                   SUM(CASE WHEN ISNULL(IsApprovedForExamination, 0) = 1 THEN 1 ELSE 0 END) AS approved_cnt
            FROM SMS_StuCourseAllocation WHERE (? = 0 OR fk_dgacasessionid = ?)
        """, [sid, sid]) or {}
        reg_cnt = int(reg_back.get('reg_cnt') or roll_cnt or 0)
        back_cnt = int(reg_back.get('back_cnt') or 0)
        applied_cnt = int(reg_back.get('applied_cnt') or roll_cnt or 0)
        approved_cnt = int(reg_back.get('approved_cnt') or roll_cnt or 0)

        return {
            'session_id': sid,
            'roll_cnt': int(roll_cnt),
            'seat_cnt': int(seat_cnt),
            'sched_cnt': int(sched_cnt),
            'invig_cnt': int(invig_cnt),
            'centers_cnt': int(centers_cnt),
            'slots_cnt': int(slots_cnt),
            'applied': applied_cnt,
            'approved': approved_cnt,
            'not_approved': max(0, applied_cnt - approved_cnt),
            'regular_cnt': reg_cnt,
            'backlog_cnt': back_cnt,
        }

    # ------------------------------------------------------------------
    # SITTING PLAN MANAGEMENT CRUD (ALL 9 LIVE PAGES)
    # ------------------------------------------------------------------
    @staticmethod
    def save_slot(data):
        pk = safe_int(data.get('pk_id'), 0)
        name = safe_str(data.get('slot_name'), 20)
        sh, sm = safe_str(data.get('start_hr'), 2), safe_str(data.get('start_min'), 2)
        eh, em = safe_str(data.get('end_hr'), 2), safe_str(data.get('end_min'), 2)
        active = 1 if data.get('is_active') else 0
        if not (name and sh and sm and eh and em):
            return False, 'Slot Name, Start Time, and End Time are required.'
        st = f"{sh.zfill(2)}:{sm.zfill(2)}:00"
        et = f"{eh.zfill(2)}:{em.zfill(2)}:00"
        if pk:
            DB.execute("UPDATE SMS_timeTableSlot_mst SET SlotName=?, StartTime=?, EndTime=?, IsActive=? WHERE PK_slotid=?",
                       [name, st, et, active, pk])
            return True, 'Examination Slot updated successfully.'
        DB.execute("INSERT INTO SMS_timeTableSlot_mst (SlotName, StartTime, EndTime, IsActive) VALUES (?, ?, ?, ?)",
                   [name, st, et, active])
        return True, 'Examination Slot saved successfully.'

    @staticmethod
    def delete_slot(pk_id):
        return DB.execute("DELETE FROM SMS_timeTableSlot_mst WHERE PK_slotid = ?", [safe_int(pk_id, 0)])

    @staticmethod
    def save_center(data):
        pk = safe_int(data.get('pk_id'), 0)
        name = safe_str(data.get('center_name'), 50)
        code = safe_str(data.get('center_code'), 20)
        ctype = safe_str(data.get('center_type'), 50)
        cap_t = safe_int(data.get('cap_t'), 0)
        cap_p = safe_int(data.get('cap_p'), 0)
        addr = safe_str(data.get('address'), 100)
        contact = safe_str(data.get('contact_person'), 200)
        if not (name and code and ctype):
            return False, 'Center Name, Center Code, and Center Type are required.'
        if pk:
            DB.execute("""
                UPDATE Sms_ExamCenterMst SET CenterName=?, CenterCode=?, CenterType=?,
                       AccommodationCapacityT=?, AccommodationCapacityP=?, Address=?, ContactPrsnDtl=?
                WHERE Pk_ExamCenter=?
            """, [name, code, ctype, cap_t, cap_p, addr, contact, pk])
            return True, 'Exam Center updated successfully.'
        DB.execute("""
            INSERT INTO Sms_ExamCenterMst
                (CenterName, CenterType, CenterCode, AccommodationCapacityT, Address, ContactPrsnDtl, AccommodationCapacityP)
            VALUES (?, ?, ?, ?, ?, ?, ?)
        """, [name, ctype, code, cap_t, addr, contact, cap_p])
        return True, 'Exam Center saved successfully.'

    @staticmethod
    def delete_center(pk_id):
        pid = safe_int(pk_id, 0)
        if DB.fetch_scalar("SELECT COUNT(*) FROM Sms_ExamCenterRoom_Dtl WHERE fk_ExamCenter = ?", [pid]):
            return False, 'Cannot delete Exam Center with configured rooms.'
        DB.execute("DELETE FROM Sms_ExamCenterMst WHERE Pk_ExamCenter = ?", [pid])
        return True, 'Exam Center deleted successfully.'

    @staticmethod
    def get_center_configs(filters, page=1, per_page=15):
        offset = max(0, (page - 1) * per_page)
        where, p = "WHERE 1=1", []
        if filters.get('session_id'): where += " AND C.fk_sessionid = ?"; p.append(safe_int(filters['session_id'], 0))
        if filters.get('college_id'): where += " AND C.fk_collegeid = ?"; p.append(safe_int(filters['college_id'], 0))
        if filters.get('degree_id'): where += " AND C.fk_degreeid = ?"; p.append(safe_int(filters['degree_id'], 0))
        if filters.get('center_id'): where += " AND C.fk_ExamCenterId = ?"; p.append(safe_int(filters['center_id'], 0))
        if filters.get('exam_type'): where += " AND C.ExamType = ?"; p.append(filters['exam_type'])
        total = DB.fetch_scalar(f"SELECT COUNT(*) FROM sms_ExamCenterConfig C {where}", p) or 0
        rows = DB.fetch_all(f"""
            SELECT C.Pk_ExamCenterConfig AS id, C.fk_ExamCenterId AS center_id,
                   ISNULL(EC.CenterName, '') + ' (' + ISNULL(EC.CenterCode, '') + ')' AS center_name,
                   ISNULL(CL.collegename, '') AS college_name,
                   ISNULL(S.sessionname, '') AS session_name,
                   ISNULL(D.degreename, '') AS degree_name,
                   ISNULL(SM.semester_roman, '') AS sem_name,
                   ISNULL(Y.degreeyear_char, '') AS year_name,
                   CASE C.ExamType WHEN 'I' THEN 'Internal' WHEN 'E' THEN 'External' ELSE ISNULL(C.ExamType,'') END AS exam_type_lbl
            FROM sms_ExamCenterConfig C
            LEFT JOIN Sms_ExamCenterMst EC ON C.fk_ExamCenterId = EC.Pk_ExamCenter
            LEFT JOIN SMS_College_Mst CL ON C.fk_collegeid = CL.pk_collegeid
            LEFT JOIN SMS_AcademicSession_Mst S ON C.fk_sessionid = S.pk_sessionid
            LEFT JOIN SMS_Degree_Mst D ON C.fk_degreeid = D.pk_degreeid
            LEFT JOIN SMS_Semester_Mst SM ON C.fk_semid = SM.pk_semesterid
            LEFT JOIN SMS_DegreeYear_Mst Y ON C.fk_yearid = Y.pk_degreeyearid
            {where} ORDER BY C.Pk_ExamCenterConfig DESC
            OFFSET {offset} ROWS FETCH NEXT {per_page} ROWS ONLY
        """, p)
        return rows, int(total)

    @staticmethod
    def save_center_config(data):
        cid = safe_int(data.get('center_id'), 0)
        col = safe_int(data.get('college_id'), 0)
        sess = safe_int(data.get('session_id'), 0)
        deg = safe_int(data.get('degree_id'), 0)
        sem = safe_int(data.get('sem_id'), 0)
        yr = safe_int(data.get('year_id'), 0)
        excfg = safe_int(data.get('exconfig_id'), 0)
        et = (safe_str(data.get('exam_type'), 1) or 'E').upper()
        if not (cid and col and sess and deg and excfg):
            return False, 'Exam Type, College, Session, Degree, Center, and Exam Configuration are required.'
        DB.execute("""
            INSERT INTO sms_ExamCenterConfig (fk_ExamCenterId, fk_collegeid, fk_sessionid, fk_degreeid, fk_yearid, fk_semid, fk_exconfigid, ExamType)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?)
        """, [cid, col, sess, deg, yr or None, sem or None, excfg, et])
        return True, 'Exam Center Configuration saved successfully.'

    @staticmethod
    def delete_center_config(pk_id):
        return DB.execute("DELETE FROM sms_ExamCenterConfig WHERE Pk_ExamCenterConfig = ?", [safe_int(pk_id, 0)])

    @staticmethod
    def get_roll_numbers(filters, page=1, per_page=15):
        offset = max(0, (page - 1) * per_page)
        where, p = "WHERE 1=1", []
        if filters.get('session_id'): where += " AND M.fk_sessionid = ?"; p.append(safe_int(filters['session_id'], 0))
        if filters.get('college_id'): where += " AND M.fk_collegeid = ?"; p.append(safe_int(filters['college_id'], 0))
        if filters.get('sem_id'): where += " AND M.pk_semesterid = ?"; p.append(safe_int(filters['sem_id'], 0))
        if filters.get('exconfig_id'): where += " AND M.fk_exconfigid = ?"; p.append(safe_int(filters['exconfig_id'], 0))
        if filters.get('enrollment_no'): where += " AND ST.enrollmentno LIKE ?"; p.append(f"%{filters['enrollment_no']}%")
        total = DB.fetch_scalar(f"""
            SELECT COUNT(*) FROM SMS_RollNumber_Dtl D
            INNER JOIN SMS_RollNumber_Mst M ON D.fk_RollNoid = M.Pk_rollnoid
            LEFT JOIN SMS_Student_Mst ST ON D.fk_sturegid = ST.pk_sid
            {where}
        """, p) or 0
        rows = DB.fetch_all(f"""
            SELECT D.pk_rollnodtlid AS id, ISNULL(ST.enrollmentno, '') AS enrollment_no,
                   ISNULL(ST.AdmissionNo, '') AS adm_no, ISNULL(ST.fullname, '') AS student_name,
                   ISNULL(D.originalRollNo, CAST(D.RollNumber AS VARCHAR(30))) AS roll_no,
                   ISNULL(D.EncryptRoll, '') AS encrypt_roll,
                   ISNULL(CL.collegename, '') AS college_name,
                   ISNULL(S.sessionname, '') AS session_name,
                   ISNULL(SM.semester_roman, '') AS sem_name,
                   ISNULL(M.prefix, '') AS prefix
            FROM SMS_RollNumber_Dtl D
            INNER JOIN SMS_RollNumber_Mst M ON D.fk_RollNoid = M.Pk_rollnoid
            LEFT JOIN SMS_Student_Mst ST ON D.fk_sturegid = ST.pk_sid
            LEFT JOIN SMS_College_Mst CL ON M.fk_collegeid = CL.pk_collegeid
            LEFT JOIN SMS_AcademicSession_Mst S ON M.fk_sessionid = S.pk_sessionid
            LEFT JOIN SMS_Semester_Mst SM ON M.pk_semesterid = SM.pk_semesterid
            {where} ORDER BY D.pk_rollnodtlid DESC
            OFFSET {offset} ROWS FETCH NEXT {per_page} ROWS ONLY
        """, p)
        return rows, int(total)

    @staticmethod
    def get_exam_schedules(filters, page=1, per_page=15):
        offset = max(0, (page - 1) * per_page)
        where, p = "WHERE 1=1", []
        if filters.get('session_id'): where += " AND M.fk_sessionid = ?"; p.append(safe_int(filters['session_id'], 0))
        if filters.get('degree_id'): where += " AND M.fk_degreeid = ?"; p.append(safe_int(filters['degree_id'], 0))
        if filters.get('sem_id'): where += " AND M.fk_semesterid = ?"; p.append(safe_int(filters['sem_id'], 0))
        if filters.get('tp'): where += " AND M.TheoryPractical = ?"; p.append(filters['tp'])
        if filters.get('exam_type'): where += " AND M.ExamType = ?"; p.append(filters['exam_type'])
        total = DB.fetch_scalar(f"""
            SELECT COUNT(*) FROM SMS_examSchedule_dtl D
            INNER JOIN SMS_examSchedule_mst M ON D.fk_examScheduleid = M.pk_examScheduleid
            {where}
        """, p) or 0
        rows = DB.fetch_all(f"""
            SELECT D.pk_scheduleDtlid AS id, CONVERT(VARCHAR(10), D.dateOfExam, 103) AS exam_date,
                   ISNULL(S.sessionname, '') AS session_name, ISNULL(DG.degreename, '') AS degree_name,
                   ISNULL(SM.semester_roman, '') AS sem_name,
                   ISNULL(SL.SlotName, '') + ' (' + ISNULL(CONVERT(VARCHAR(5), SL.StartTime, 108),'') + '-' + ISNULL(CONVERT(VARCHAR(5), SL.EndTime, 108),'') + ')' AS slot_name,
                   ISNULL(CR.coursecode, '') AS course_code, ISNULL(CR.coursename, '') AS course_name,
                   CASE M.TheoryPractical WHEN 'P' THEN 'Practical' ELSE 'Theory' END AS tp_lbl,
                   CASE M.ExamType WHEN 'I' THEN 'Internal' ELSE 'External' END AS et_lbl
            FROM SMS_examSchedule_dtl D
            INNER JOIN SMS_examSchedule_mst M ON D.fk_examScheduleid = M.pk_examScheduleid
            LEFT JOIN SMS_AcademicSession_Mst S ON M.fk_sessionid = S.pk_sessionid
            LEFT JOIN SMS_Degree_Mst DG ON M.fk_degreeid = DG.pk_degreeid
            LEFT JOIN SMS_Semester_Mst SM ON M.fk_semesterid = SM.pk_semesterid
            LEFT JOIN SMS_timeTableSlot_mst SL ON D.fk_slotid = SL.PK_slotid
            LEFT JOIN SMS_Course_Mst CR ON D.fk_courseid = CR.pk_courseid
            {where} ORDER BY D.dateOfExam DESC, D.pk_scheduleDtlid DESC
            OFFSET {offset} ROWS FETCH NEXT {per_page} ROWS ONLY
        """, p)
        return rows, int(total)

    @staticmethod
    def get_sitting_allocations(filters, page=1, per_page=15):
        offset = max(0, (page - 1) * per_page)
        where, p = "WHERE 1=1", []
        if filters.get('session_id'): where += " AND M.fk_sessionid = ?"; p.append(safe_int(filters['session_id'], 0))
        if filters.get('slot_id'): where += " AND M.fk_slotid = ?"; p.append(safe_int(filters['slot_id'], 0))
        if filters.get('center_id'): where += " AND M.fk_ExamCenter = ?"; p.append(safe_int(filters['center_id'], 0))
        if filters.get('room_id'): where += " AND M.fk_roomid = ?"; p.append(safe_int(filters['room_id'], 0))
        if filters.get('exam_date'): where += " AND M.DateofExam = ?"; p.append(safe_date_iso(filters['exam_date']) or filters['exam_date'])
        total = DB.fetch_scalar(f"""
            SELECT COUNT(*) FROM Sms_SittingArrangement_dtl D
            INNER JOIN Sms_SittingArrangement_mst M ON D.fk_sittingid = M.Pk_sittingid
            {where}
        """, p) or 0
        rows = DB.fetch_all(f"""
            SELECT D.pk_sittingdtlId AS id, M.Pk_sittingid AS sitting_id,
                   CONVERT(VARCHAR(10), M.DateofExam, 103) AS exam_date,
                   ISNULL(EC.CenterName, '') AS center_name,
                   'Hall-' + CAST(ISNULL(RM.HallNumber, M.fk_roomid) AS VARCHAR(20)) AS hall_name,
                   ISNULL(SL.SlotName, '') AS slot_name,
                   ISNULL(RN.originalRollNo, CAST(RN.RollNumber AS VARCHAR(30))) AS roll_no,
                   ISNULL(ST.enrollmentno, '') AS enrollment_no,
                   ISNULL(ST.fullname, '') AS student_name,
                   ISNULL(CR.coursecode, '') AS course_code,
                   D.tRow AS seat_row, D.tColumn AS seat_col
            FROM Sms_SittingArrangement_dtl D
            INNER JOIN Sms_SittingArrangement_mst M ON D.fk_sittingid = M.Pk_sittingid
            LEFT JOIN Sms_ExamCenterMst EC ON M.fk_ExamCenter = EC.Pk_ExamCenter
            LEFT JOIN Sms_ExamCenterRoom_Dtl RM ON M.fk_roomid = RM.pk_room
            LEFT JOIN SMS_timeTableSlot_mst SL ON M.fk_slotid = SL.PK_slotid
            LEFT JOIN SMS_RollNumber_Dtl RN ON D.fk_rollnodtlid = RN.pk_rollnodtlid
            LEFT JOIN SMS_Student_Mst ST ON RN.fk_sturegid = ST.pk_sid
            LEFT JOIN SMS_Course_Mst CR ON D.fk_courseid = CR.pk_courseid
            {where} ORDER BY M.DateofExam DESC, RM.HallNumber, D.tRow, D.tColumn
            OFFSET {offset} ROWS FETCH NEXT {per_page} ROWS ONLY
        """, p)
        return rows, int(total)

    @staticmethod
    def get_invigilator_allocations(filters, grouped=False, page=1, per_page=15):
        offset = max(0, (page - 1) * per_page)
        where, p = "WHERE 1=1", []
        if filters.get('session_id'): where += " AND M.fk_sessionid = ?"; p.append(safe_int(filters['session_id'], 0))
        if filters.get('slot_id'): where += " AND M.fk_slotid = ?"; p.append(safe_int(filters['slot_id'], 0))
        if filters.get('center_id'): where += " AND M.fk_ExamCenter = ?"; p.append(safe_int(filters['center_id'], 0))
        if filters.get('exam_date'): where += " AND M.DateofExam = ?"; p.append(safe_date_iso(filters['exam_date']) or filters['exam_date'])
        if grouped:
            rows = DB.fetch_all(f"""
                SELECT I.fk_empid AS emp_id, ISNULL(E.empcode, I.fk_empid) AS emp_code,
                       ISNULL(E.empname, '') AS emp_name, ISNULL(DP.description, '-') AS dept_name,
                       ISNULL(DS.designation, '-') AS desg_name,
                       COUNT(*) AS duties_count,
                       MIN(CONVERT(VARCHAR(10), M.DateofExam, 103)) AS first_duty,
                       MAX(CONVERT(VARCHAR(10), M.DateofExam, 103)) AS last_duty
                FROM SMS_InvigilatorAlloc_dtl I
                INNER JOIN Sms_SittingArrangement_mst M ON I.fk_sittingid = M.Pk_sittingid
                LEFT JOIN SAL_Employee_Mst E ON I.fk_empid = E.pk_empid
                LEFT JOIN Department_Mst DP ON E.fk_deptid = DP.pk_deptid
                LEFT JOIN SAL_Designation_Mst DS ON E.fk_desgid = DS.pk_desgid
                {where}
                GROUP BY I.fk_empid, E.empcode, E.empname, DP.description, DS.designation
                ORDER BY duties_count DESC, E.empname ASC
            """, p)
            return rows, len(rows)
        total = DB.fetch_scalar(f"""
            SELECT COUNT(*) FROM SMS_InvigilatorAlloc_dtl I
            INNER JOIN Sms_SittingArrangement_mst M ON I.fk_sittingid = M.Pk_sittingid
            {where}
        """, p) or 0
        rows = DB.fetch_all(f"""
            SELECT I.Pk_Invigilatorid AS id, I.fk_empid AS emp_id,
                   ISNULL(E.empcode, I.fk_empid) AS emp_code, ISNULL(E.empname, '') AS emp_name,
                   ISNULL(DS.designation, '-') AS desg_name,
                   ISNULL(EC.CenterName, '') AS center_name,
                   'Hall-' + CAST(ISNULL(RM.HallNumber, M.fk_roomid) AS VARCHAR(20)) AS hall_name,
                   ISNULL(SL.SlotName, '') AS slot_name,
                   CONVERT(VARCHAR(10), M.DateofExam, 103) AS exam_date
            FROM SMS_InvigilatorAlloc_dtl I
            INNER JOIN Sms_SittingArrangement_mst M ON I.fk_sittingid = M.Pk_sittingid
            LEFT JOIN SAL_Employee_Mst E ON I.fk_empid = E.pk_empid
            LEFT JOIN SAL_Designation_Mst DS ON E.fk_desgid = DS.pk_desgid
            LEFT JOIN Sms_ExamCenterMst EC ON M.fk_ExamCenter = EC.Pk_ExamCenter
            LEFT JOIN Sms_ExamCenterRoom_Dtl RM ON M.fk_roomid = RM.pk_room
            LEFT JOIN SMS_timeTableSlot_mst SL ON M.fk_slotid = SL.PK_slotid
            {where} ORDER BY M.DateofExam DESC, I.Pk_Invigilatorid DESC
            OFFSET {offset} ROWS FETCH NEXT {per_page} ROWS ONLY
        """, p)
        return rows, int(total)

    # ------------------------------------------------------------------
    # PRE-EXAMINATION REPORTS (ALL 8 LIVE PAGES)
    # ------------------------------------------------------------------
    @staticmethod
    def get_report_data(slug, filters):
        if slug in ('admit_card', 'roll_number_report'):
            rows, _ = PreExamModel.get_roll_numbers(filters, 1, 500)
            headers = ['S.No.', 'Enrollment No.', 'Admission No.', 'Student Name', 'Roll Number', 'College', 'Session', 'Semester']
            data = [[i+1, r['enrollment_no'], r['adm_no'], r['student_name'], r['roll_no'], r['college_name'], r['session_name'], r['sem_name']] for i, r in enumerate(rows)]
            return headers, data

        if slug == 'attendance_sheet':
            rows, _ = PreExamModel.get_sitting_allocations(filters, 1, 500)
            headers = ['S.No.', 'Exam Date', 'Center', 'Hall', 'Slot', 'Roll No.', 'Enrollment No.', 'Student Name', 'Course Code', 'Answer Sheet No.', 'Signature']
            data = [[i+1, r['exam_date'], r['center_name'], r['hall_name'], r['slot_name'], r['roll_no'], r['enrollment_no'], r['student_name'], r['course_code'], '', ''] for i, r in enumerate(rows)]
            return headers, data

        if slug == 'hall_seat_allocation':
            rows, _ = PreExamModel.get_sitting_allocations(filters, 1, 500)
            headers = ['S.No.', 'Exam Date', 'Center', 'Hall', 'Slot', 'Row', 'Col', 'Roll No.', 'Enrollment No.', 'Student Name', 'Course']
            data = [[i+1, r['exam_date'], r['center_name'], r['hall_name'], r['slot_name'], r['seat_row'], r['seat_col'], r['roll_no'], r['enrollment_no'], r['student_name'], r['course_code']] for i, r in enumerate(rows)]
            return headers, data

        if slug == 'center_seat_allocation':
            where, p = "WHERE 1=1", []
            if filters.get('session_id'): where += " AND M.fk_sessionid = ?"; p.append(safe_int(filters['session_id'], 0))
            if filters.get('slot_id'): where += " AND M.fk_slotid = ?"; p.append(safe_int(filters['slot_id'], 0))
            if filters.get('center_id'): where += " AND M.fk_ExamCenter = ?"; p.append(safe_int(filters['center_id'], 0))
            if filters.get('room_id'): where += " AND M.fk_roomid = ?"; p.append(safe_int(filters['room_id'], 0))
            rows = DB.fetch_all(f"""
                SELECT TOP 500 CONVERT(VARCHAR(10), M.DateofExam, 103) AS exam_date,
                       ISNULL(EC.CenterName, '') AS center_name,
                       'Hall-' + CAST(ISNULL(RM.HallNumber, M.fk_roomid) AS VARCHAR(20)) AS hall_name,
                       ISNULL(SL.SlotName, '') AS slot_name,
                       ISNULL(CR.coursecode, '') AS course_code,
                       COUNT(*) AS total_seats,
                       MIN(ISNULL(RN.originalRollNo, CAST(RN.RollNumber AS VARCHAR(30)))) AS from_roll,
                       MAX(ISNULL(RN.originalRollNo, CAST(RN.RollNumber AS VARCHAR(30)))) AS to_roll
                FROM Sms_SittingArrangement_dtl D
                INNER JOIN Sms_SittingArrangement_mst M ON D.fk_sittingid = M.Pk_sittingid
                LEFT JOIN Sms_ExamCenterMst EC ON M.fk_ExamCenter = EC.Pk_ExamCenter
                LEFT JOIN Sms_ExamCenterRoom_Dtl RM ON M.fk_roomid = RM.pk_room
                LEFT JOIN SMS_timeTableSlot_mst SL ON M.fk_slotid = SL.PK_slotid
                LEFT JOIN SMS_Course_Mst CR ON D.fk_courseid = CR.pk_courseid
                LEFT JOIN SMS_RollNumber_Dtl RN ON D.fk_rollnodtlid = RN.pk_rollnodtlid
                {where}
                GROUP BY M.DateofExam, EC.CenterName, RM.HallNumber, M.fk_roomid, SL.SlotName, CR.coursecode
                ORDER BY M.DateofExam DESC, EC.CenterName, hall_name
            """, p)
            headers = ['S.No.', 'Exam Date', 'Exam Center', 'Hall', 'Slot', 'Course Code', 'From Roll No.', 'To Roll No.', 'Total Students']
            data = [[i+1, r['exam_date'], r['center_name'], r['hall_name'], r['slot_name'], r['course_code'], r['from_roll'], r['to_roll'], r['total_seats']] for i, r in enumerate(rows)]
            return headers, data

        if slug == 'exam_schedule_report':
            rows, _ = PreExamModel.get_exam_schedules(filters, 1, 500)
            headers = ['S.No.', 'Exam Date', 'Session', 'Degree', 'Semester', 'Slot', 'Course Code', 'Course Name', 'Mode', 'Exam Type']
            data = [[i+1, r['exam_date'], r['session_name'], r['degree_name'], r['sem_name'], r['slot_name'], r['course_code'], r['course_name'], r['tp_lbl'], r['et_lbl']] for i, r in enumerate(rows)]
            return headers, data

        if slug == 'invigilator_report':
            rows, _ = PreExamModel.get_invigilator_allocations(filters, False, 1, 500)
            headers = ['S.No.', 'Exam Date', 'Exam Center', 'Hall', 'Slot', 'Emp Code', 'Invigilator Name', 'Designation']
            data = [[i+1, r['exam_date'], r['center_name'], r['hall_name'], r['slot_name'], r['emp_code'], r['emp_name'], r['desg_name']] for i, r in enumerate(rows)]
            return headers, data

        # stationary_report
        where, p = "WHERE 1=1", []
        if filters.get('session_id'): where += " AND M.fk_sessionid = ?"; p.append(safe_int(filters['session_id'], 0))
        if filters.get('slot_id'): where += " AND M.fk_slotid = ?"; p.append(safe_int(filters['slot_id'], 0))
        if filters.get('center_id'): where += " AND M.fk_ExamCenter = ?"; p.append(safe_int(filters['center_id'], 0))
        rows = DB.fetch_all(f"""
            SELECT TOP 500 CONVERT(VARCHAR(10), M.DateofExam, 103) AS exam_date,
                   ISNULL(EC.CenterName, '') AS center_name,
                   ISNULL(SL.SlotName, '') AS slot_name,
                   ISNULL(CR.coursecode, '') AS course_code,
                   ISNULL(CR.coursename, '') AS course_name,
                   COUNT(*) AS stu_cnt
            FROM Sms_SittingArrangement_dtl D
            INNER JOIN Sms_SittingArrangement_mst M ON D.fk_sittingid = M.Pk_sittingid
            LEFT JOIN Sms_ExamCenterMst EC ON M.fk_ExamCenter = EC.Pk_ExamCenter
            LEFT JOIN SMS_timeTableSlot_mst SL ON M.fk_slotid = SL.PK_slotid
            LEFT JOIN SMS_Course_Mst CR ON D.fk_courseid = CR.pk_courseid
            {where}
            GROUP BY M.DateofExam, EC.CenterName, SL.SlotName, CR.coursecode, CR.coursename
            ORDER BY M.DateofExam DESC, EC.CenterName, CR.coursecode
        """, p)
        headers = ['S.No.', 'Exam Date', 'Exam Center', 'Slot', 'Course Code', 'Course Name', 'Candidates', 'Answer Books (+10%)', 'QP Packets']
        data = []
        for i, r in enumerate(rows, 1):
            cnt = int(r['stu_cnt'] or 0)
            books = cnt + max(2, int(cnt * 0.1))
            pkts = max(1, (cnt + 29) // 30)
            data.append([i, r['exam_date'], r['center_name'], r['slot_name'], r['course_code'], r['course_name'], cnt, books, pkts])
        return headers, data
