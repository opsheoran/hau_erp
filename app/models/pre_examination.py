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
    def get_colleges(loc_id=None):
        if loc_id:
            rows = DB.fetch_all("""
                SELECT pk_collegeid AS id,
                       LTRIM(RTRIM(collegename)) + CASE WHEN ISNULL(LTRIM(RTRIM(collegecode)), '') <> '' THEN ' ( ' + LTRIM(RTRIM(collegecode)) + ' )' ELSE '' END AS name
                FROM SMS_College_Mst
                WHERE fk_locid = ?
                ORDER BY collegename
            """, [loc_id])
            if rows:
                return rows
        return DB.fetch_all("""
            SELECT pk_collegeid AS id,
                   LTRIM(RTRIM(collegename)) + CASE WHEN ISNULL(LTRIM(RTRIM(collegecode)), '') <> '' THEN ' ( ' + LTRIM(RTRIM(collegecode)) + ' )' ELSE '' END AS name
            FROM SMS_College_Mst
            ORDER BY collegename
        """)

    @staticmethod
    def get_degrees(college_id=0):
        cid = safe_int(college_id, 0)
        if cid:
            rows = DB.fetch_all("""
                SELECT DISTINCT D.pk_degreeid AS id, LTRIM(RTRIM(D.degreename)) AS name,
                       ISNULL(D.fk_degreetypeid, 1) AS deg_type
                FROM SMS_CollegeDegreeBranchMap_Mst M
                INNER JOIN SMS_Degree_Mst D ON M.fk_degreeid = D.pk_degreeid
                WHERE M.fk_collegeid = ? AND D.degreename NOT LIKE '%---%'
                ORDER BY name
            """, [cid])
            if rows:
                return rows
        return DB.fetch_all("""
            SELECT pk_degreeid AS id, LTRIM(RTRIM(degreename)) AS name,
                   ISNULL(fk_degreetypeid, 1) AS deg_type
            FROM SMS_Degree_Mst WHERE degreename NOT LIKE '%---%' ORDER BY name
        """)

    @staticmethod
    def get_semesters(degree_id=0):
        did = safe_int(degree_id, 0)
        if did:
            rows = DB.fetch_all("""
                SELECT DISTINCT SM.pk_semesterid AS id,
                       LTRIM(RTRIM(SM.semester_roman)) AS name,
                       LTRIM(RTRIM(ISNULL(SM.semester_char, SM.semester_roman))) AS char_name,
                       SM.fk_degreeyearid AS year_id,
                       SM.semesterorder
                FROM SMS_DegreeCycle_Mst DC
                INNER JOIN SMS_Semester_Mst SM ON DC.fk_semesterid = SM.pk_semesterid
                WHERE DC.fk_degreeid = ?
                ORDER BY SM.semesterorder, SM.pk_semesterid
            """, [did])
            if rows:
                return rows
        return DB.fetch_all("""
            SELECT pk_semesterid AS id, LTRIM(RTRIM(semester_roman)) AS name,
                   LTRIM(RTRIM(ISNULL(semester_char, semester_roman))) AS char_name,
                   fk_degreeyearid AS year_id, semesterorder
            FROM SMS_Semester_Mst ORDER BY semesterorder, pk_semesterid
        """)

    @staticmethod
    def get_degree_years():
        return DB.fetch_all("SELECT pk_degreeyearid AS id, LTRIM(RTRIM(degreeyear_char)) AS name FROM SMS_DegreeYear_Mst ORDER BY dgyearorder, pk_degreeyearid")

    _MON_SHORT = {
        1: 'JAN', 2: 'FEB', 3: 'MAR', 4: 'APR', 5: 'MAY', 6: 'JUN',
        7: 'JUL', 8: 'AUG', 9: 'SEP', 10: 'OCT', 11: 'NOV', 12: 'DEC',
    }

    @staticmethod
    def get_exam_configs(session_id=0, degree_id=0, sem_id=0):
        sid = safe_int(session_id, 0)
        did = safe_int(degree_id, 0)
        smid = safe_int(sem_id, 0)
        if not (sid or did):
            return []

        def _query(require_regular):
            where, p = ["ISNULL(M.isactive, 1) = 1"], []
            if sid:
                where.append("M.fk_sessionid = ?")
                p.append(sid)
            if did:
                where.append("M.fk_degreeid = ?")
                p.append(did)
            if smid:
                if require_regular:
                    where.append("EXISTS (SELECT 1 FROM SMS_ExamConfig_Dtl D2 WHERE D2.fk_exconfigid = M.pk_exconfigid AND D2.fk_semesterid = ? AND LTRIM(RTRIM(D2.ExamType)) = 'R')")
                else:
                    where.append("EXISTS (SELECT 1 FROM SMS_ExamConfig_Dtl D2 WHERE D2.fk_exconfigid = M.pk_exconfigid AND D2.fk_semesterid = ?)")
                p.append(smid)
            sql = f"""
                SELECT TOP 100 M.pk_exconfigid AS id,
                       M.fk_monthid_from, M.fk_yearid_From,
                       M.fk_monthid_to, M.fk_yearid_To,
                       ISNULL((
                           SELECT STUFF((
                               SELECT ', ' + LTRIM(RTRIM(ISNULL(S.semester_roman, CAST(D.fk_semesterid AS VARCHAR(10)))))
                                      + ' - ' + LTRIM(RTRIM(ISNULL(D.ExamType, '')))
                               FROM SMS_ExamConfig_Dtl D
                               LEFT JOIN SMS_Semester_Mst S ON D.fk_semesterid = S.pk_semesterid
                               WHERE D.fk_exconfigid = M.pk_exconfigid
                               ORDER BY S.semesterorder, D.fk_semesterid
                               FOR XML PATH(''), TYPE
                           ).value('.', 'NVARCHAR(MAX)'), 1, 2, '')
                       ), '') AS sem_config
                FROM SMS_ExamConfig_Mst M
                WHERE {' AND '.join(where)}
                ORDER BY M.pk_exconfigid DESC
            """
            rows = DB.fetch_all(sql, p)
            out = []
            for r in rows:
                mf = PreExamModel._MON_SHORT.get(safe_int(r.get('fk_monthid_from'), 0), str(r.get('fk_monthid_from') or ''))
                mt = PreExamModel._MON_SHORT.get(safe_int(r.get('fk_monthid_to'), 0), str(r.get('fk_monthid_to') or ''))
                yf = r.get('fk_yearid_From') or ''
                yt = r.get('fk_yearid_To') or ''
                sc = r.get('sem_config') or ''
                period = f"{mf} {yf} - {mt} {yt}".strip()
                out.append({'id': r['id'], 'name': f"{period} -->{sc}" if sc else period})
            return out

        res = _query(require_regular=bool(smid))
        if not res and smid:
            res = _query(require_regular=False)
        return res

    @staticmethod
    def get_slots(only_active=False):
        where = "WHERE ISNULL(IsActive, 0) = 1" if only_active else ""
        rows = DB.fetch_all(f"""
            SELECT PK_slotid AS id, LTRIM(RTRIM(ISNULL(SlotName, ''))) AS slot_name,
                   CONVERT(VARCHAR(8), StartTime, 108) AS start_time,
                   CONVERT(VARCHAR(8), EndTime, 108) AS end_time,
                   CASE WHEN ISNULL(IsActive, 0) = 1 THEN 1 ELSE 0 END AS is_active,
                   CASE WHEN ISNULL(IsActive, 0) = 1 THEN 'ACTIVE' ELSE 'NOT ACTIVE' END AS status_lbl
            FROM SMS_timeTableSlot_mst {where}
            ORDER BY PK_slotid ASC
        """)
        def _fmt12(tstr):
            try:
                hh, mm = int(tstr[:2]), int(tstr[3:5])
                ap = 'PM' if hh >= 12 else 'AM'
                h12 = hh % 12 or 12
                return f"{h12}:{mm:02d}{ap}"
            except Exception:
                return tstr
        for r in rows:
            r['display_label'] = f"{r['slot_name']} [{_fmt12(r['start_time'])} - {_fmt12(r['end_time'])}]"
        return rows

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
                   CAST(ISNULL(R.HallNumber, R.pk_room) AS VARCHAR(20)) +
                   CASE WHEN ISNULL(LTRIM(RTRIM(R.Description)),'')<>'' THEN '[' + LTRIM(RTRIM(R.Description)) + ']' ELSE '' END AS label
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
        name = safe_str(data.get('slot_name'), 50)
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
    def get_centers_paginated(page=1, per_page=10):
        offset = max(0, (page - 1) * per_page)
        total = DB.fetch_scalar("SELECT COUNT(*) FROM Sms_ExamCenterMst") or 0
        rows = DB.fetch_all(f"""
            SELECT Pk_ExamCenter AS id, LTRIM(RTRIM(ISNULL(CenterName, ''))) AS center_name,
                   LTRIM(RTRIM(ISNULL(CenterCode, ''))) AS center_code,
                   LTRIM(RTRIM(ISNULL(CenterType, ''))) AS center_type,
                   ISNULL(AccommodationCapacityT, 0) AS cap_t,
                   ISNULL(AccommodationCapacityP, 0) AS cap_p,
                   ISNULL(Address, '') AS address,
                   ISNULL(ContactPrsnDtl, '') AS contact_person
            FROM Sms_ExamCenterMst ORDER BY Pk_ExamCenter ASC
            OFFSET {offset} ROWS FETCH NEXT {per_page} ROWS ONLY
        """)
        return rows, int(total)

    @staticmethod
    def get_prev_session_rooms(center_id, session_id):
        cid = safe_int(center_id, 0)
        sid = safe_int(session_id, 0)
        if not cid:
            return []
        prev_sid = DB.fetch_scalar("""
            SELECT TOP 1 fk_sessionid FROM Sms_ExamCenterRoom_Dtl
            WHERE fk_ExamCenter = ? AND (? = 0 OR fk_sessionid < ?)
            ORDER BY fk_sessionid DESC
        """, [cid, sid, sid])
        if not prev_sid:
            return []
        return PreExamModel.get_rooms(cid, prev_sid)

    @staticmethod
    def save_center(data):
        pk = safe_int(data.get('pk_id'), 0)
        name = safe_str(data.get('center_name'), 40)
        code = safe_str(data.get('center_code'), 5)
        ctype = safe_str(data.get('center_type'), 50)
        cap_t = safe_int(data.get('cap_t'), 0)
        cap_p = safe_int(data.get('cap_p'), 0)
        addr = safe_str(data.get('address'), 200)
        contact = safe_str(data.get('contact_person'), 200)
        ses_id = safe_int(data.get('session_id'), 0)
        if not (name and code and ctype and addr and contact):
            return False, 'Center Name, Center Code, Center Type, Address, and Contact Person Details are required.'
        if pk:
            DB.execute("""
                UPDATE Sms_ExamCenterMst SET CenterName=?, CenterCode=?, CenterType=?,
                       AccommodationCapacityT=?, AccommodationCapacityP=?, Address=?, ContactPrsnDtl=?
                WHERE Pk_ExamCenter=?
            """, [name, code, ctype, cap_t, cap_p, addr, contact, pk])
            cid = pk
            msg = 'Exam Center updated successfully.'
        else:
            DB.execute("""
                INSERT INTO Sms_ExamCenterMst
                    (CenterName, CenterType, CenterCode, AccommodationCapacityT, Address, ContactPrsnDtl, AccommodationCapacityP)
                VALUES (?, ?, ?, ?, ?, ?, ?)
            """, [name, ctype, code, cap_t, addr, contact, cap_p])
            cid = DB.fetch_scalar("SELECT MAX(Pk_ExamCenter) FROM Sms_ExamCenterMst") or 0
            msg = 'Exam Center saved successfully.'

        # Save Room Structure rows for selected Session
        r_ids = data.getlist('room_id[]') if hasattr(data, 'getlist') else []
        halls = data.getlist('hall_no[]') if hasattr(data, 'getlist') else []
        descs = data.getlist('room_desc[]') if hasattr(data, 'getlist') else []
        tps = data.getlist('room_tp[]') if hasattr(data, 'getlist') else []
        rrows = data.getlist('room_rows[]') if hasattr(data, 'getlist') else []
        rcols = data.getlist('room_cols[]') if hasattr(data, 'getlist') else []
        if cid and ses_id and halls:
            for i, hno in enumerate(halls):
                rid = safe_int(r_ids[i] if i < len(r_ids) else 0, 0)
                hn = safe_int(hno, i + 1)
                desc = safe_str(descs[i] if i < len(descs) else '', 40)
                tp = safe_str(tps[i] if i < len(tps) else 'T', 1) or 'T'
                nr = safe_int(rrows[i] if i < len(rrows) else 0, 0)
                nc = safe_int(rcols[i] if i < len(rcols) else 0, 0)
                if rid:
                    DB.execute("UPDATE Sms_ExamCenterRoom_Dtl SET Description=?, [Rows]=?, [Columns]=? WHERE pk_room=?", [desc, nr, nc, rid])
                else:
                    DB.execute("""
                        INSERT INTO Sms_ExamCenterRoom_Dtl (fk_ExamCenter, HallNumber, [Rows], [Columns], TheoryPractical, Description, fk_sessionid)
                        VALUES (?, ?, ?, ?, ?, ?, ?)
                    """, [cid, hn, nr, nc, tp, desc, ses_id])
        return True, msg

    @staticmethod
    def delete_center(pk_id):
        pid = safe_int(pk_id, 0)
        if DB.fetch_scalar("SELECT COUNT(*) FROM Sms_ExamCenterRoom_Dtl WHERE fk_ExamCenter = ?", [pid]):
            return False, 'Cannot delete Exam Center with configured rooms.'
        DB.execute("DELETE FROM Sms_ExamCenterMst WHERE Pk_ExamCenter = ?", [pid])
        return True, 'Exam Center deleted successfully.'

    @staticmethod
    def get_centers_by_session(session_id=0):
        sid = safe_int(session_id, 0)
        if sid:
            rows = DB.fetch_all("""
                SELECT DISTINCT EC.Pk_ExamCenter AS id, LTRIM(RTRIM(ISNULL(EC.CenterName, ''))) AS name,
                       LTRIM(RTRIM(ISNULL(EC.CenterCode, ''))) AS code
                FROM Sms_ExamCenterRoom_Dtl R
                INNER JOIN Sms_ExamCenterMst EC ON R.fk_ExamCenter = EC.Pk_ExamCenter
                WHERE R.fk_sessionid = ?
                ORDER BY EC.Pk_ExamCenter ASC
            """, [sid])
            if rows:
                return rows
        return DB.fetch_all("SELECT Pk_ExamCenter AS id, LTRIM(RTRIM(ISNULL(CenterName,''))) AS name, LTRIM(RTRIM(ISNULL(CenterCode,''))) AS code FROM Sms_ExamCenterMst ORDER BY Pk_ExamCenter ASC")

    @staticmethod
    def get_center_configs(filters, page=1, per_page=10, loc_id=None):
        offset = max(0, (page - 1) * per_page)
        where, p = "WHERE 1=1", []
        if loc_id:
            loc_cols = [r['pk_collegeid'] for r in DB.fetch_all("SELECT pk_collegeid FROM SMS_College_Mst WHERE fk_locid = ?", [loc_id])]
            if loc_cols:
                ph = ','.join('?' * len(loc_cols))
                where += f" AND C.fk_collegeid IN ({ph})"
                p.extend(loc_cols)
        if filters.get('session_id'): where += " AND C.fk_sessionid = ?"; p.append(safe_int(filters['session_id'], 0))
        if filters.get('college_id'): where += " AND C.fk_collegeid = ?"; p.append(safe_int(filters['college_id'], 0))
        if filters.get('degree_id'): where += " AND C.fk_degreeid = ?"; p.append(safe_int(filters['degree_id'], 0))
        if filters.get('center_id'): where += " AND C.fk_ExamCenterId = ?"; p.append(safe_int(filters['center_id'], 0))
        if filters.get('exam_type'): where += " AND C.ExamType = ?"; p.append(filters['exam_type'])
        total = DB.fetch_scalar(f"SELECT COUNT(*) FROM sms_ExamCenterConfig C {where}", p) or 0
        rows = DB.fetch_all(f"""
            SELECT C.Pk_ExamCenterConfig AS id,
                   C.fk_ExamCenterId AS center_id, C.fk_collegeid AS college_id,
                   C.fk_sessionid AS session_id, C.fk_degreeid AS degree_id,
                   C.fk_yearid AS year_id, C.fk_semid AS sem_id,
                   C.fk_exconfigid AS exconfig_id, ISNULL(C.ExamType, 'E') AS exam_type,
                   LTRIM(RTRIM(ISNULL(EC.CenterCode, ISNULL(EC.CenterName, '')))) AS center_code,
                   LTRIM(RTRIM(ISNULL(CL.collegename, ''))) AS college_name,
                   LTRIM(RTRIM(COALESCE(NULLIF(LTRIM(RTRIM(ISNULL(D.DegreeCode,''))), ''), ISNULL(D.degreename, '')))) AS degree_name,
                   LTRIM(RTRIM(ISNULL(S.sessionname, ''))) AS session_name,
                   LTRIM(RTRIM(ISNULL(Y.degreeyear_char, ''))) AS year_name,
                   LTRIM(RTRIM(ISNULL(SM.semester_roman, ''))) AS sem_name,
                   CASE UPPER(ISNULL(C.ExamType, 'E')) WHEN 'I' THEN 'Internal' WHEN 'E' THEN 'External' ELSE ISNULL(C.ExamType,'') END AS exam_type_lbl
            FROM sms_ExamCenterConfig C
            LEFT JOIN Sms_ExamCenterMst EC ON C.fk_ExamCenterId = EC.Pk_ExamCenter
            LEFT JOIN SMS_College_Mst CL ON C.fk_collegeid = CL.pk_collegeid
            LEFT JOIN SMS_AcademicSession_Mst S ON C.fk_sessionid = S.pk_sessionid
            LEFT JOIN SMS_Degree_Mst D ON C.fk_degreeid = D.pk_degreeid
            LEFT JOIN SMS_Semester_Mst SM ON C.fk_semid = SM.pk_semesterid
            LEFT JOIN SMS_DegreeYear_Mst Y ON C.fk_yearid = Y.pk_degreeyearid
            {where} ORDER BY C.Pk_ExamCenterConfig ASC
            OFFSET {offset} ROWS FETCH NEXT {per_page} ROWS ONLY
        """, p)
        return rows, int(total)

    @staticmethod
    def save_center_config(data):
        pk = safe_int(data.get('pk_id'), 0)
        cid = safe_int(data.get('center_id'), 0)
        col = safe_int(data.get('college_id'), 0)
        sess = safe_int(data.get('session_id'), 0)
        deg = safe_int(data.get('degree_id'), 0)
        sem = safe_int(data.get('sem_id'), 0)
        yr = safe_int(data.get('year_id'), 0) or (DB.fetch_scalar("SELECT fk_degreeyearid FROM SMS_Semester_Mst WHERE pk_semesterid = ?", [sem]) if sem else 0)
        excfg = safe_int(data.get('exconfig_id'), 0)
        et = (safe_str(data.get('exam_type'), 1) or 'E').upper()
        if not (cid and col and sess and deg and excfg):
            return False, 'Exam Type, College, Session, Degree, Center, and Exam Configration are required.'
        if pk:
            DB.execute("""
                UPDATE sms_ExamCenterConfig
                SET fk_ExamCenterId=?, fk_collegeid=?, fk_sessionid=?, fk_degreeid=?, fk_yearid=?, fk_semid=?, fk_exconfigid=?, ExamType=?
                WHERE Pk_ExamCenterConfig=?
            """, [cid, col, sess, deg, yr or None, sem or None, excfg, et, pk])
            return True, 'Exam Center Configuration updated successfully.'
        DB.execute("""
            INSERT INTO sms_ExamCenterConfig (fk_ExamCenterId, fk_collegeid, fk_sessionid, fk_degreeid, fk_yearid, fk_semid, fk_exconfigid, ExamType)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?)
        """, [cid, col, sess, deg, yr or None, sem or None, excfg, et])
        return True, 'Exam Center Configuration saved successfully.'

    @staticmethod
    def delete_center_config(pk_id):
        return DB.execute("DELETE FROM sms_ExamCenterConfig WHERE Pk_ExamCenterConfig = ?", [safe_int(pk_id, 0)])

    @staticmethod
    def get_roll_config_meta(college_id, session_id, degree_id, sem_id, exconfig_id):
        col = safe_int(college_id, 0)
        ses = safe_int(session_id, 0)
        deg = safe_int(degree_id, 0)
        sem = safe_int(sem_id, 0)
        excfg = safe_int(exconfig_id, 0)
        yr_id = DB.fetch_scalar("SELECT fk_degreeyearid FROM SMS_Semester_Mst WHERE pk_semesterid = ?", [sem]) if sem else None
        if col and ses and excfg and sem:
            row = DB.fetch_one("""
                SELECT TOP 1 Pk_rollnoid AS id, LTRIM(RTRIM(ISNULL(prefix, ''))) AS prefix,
                       ISNULL(pattern, 0) AS pattern, fk_degreeyearid AS year_id
                FROM SMS_RollNumber_Mst
                WHERE fk_collegeid = ? AND fk_sessionid = ? AND fk_exconfigid = ? AND pk_semesterid = ?
                ORDER BY Pk_rollnoid DESC
            """, [col, ses, excfg, sem])
            if row:
                return {
                    'exists': True,
                    'rollno_id': row['id'],
                    'prefix': row['prefix'],
                    'pattern': int(row['pattern'] or 0),
                    'year_id': row['year_id'] or yr_id or '',
                }
        # Suggest prefix/pattern from existing roll master for same college + degree/semester
        pref, pat = '', 0
        if col and sem:
            prev = DB.fetch_one("""
                SELECT TOP 1 LTRIM(RTRIM(ISNULL(M.prefix, ''))) AS prefix, ISNULL(M.pattern, 0) AS pattern
                FROM SMS_RollNumber_Mst M
                LEFT JOIN SMS_ExamConfig_Mst EC ON M.fk_exconfigid = EC.pk_exconfigid
                WHERE M.fk_collegeid = ? AND (? = 0 OR EC.fk_degreeid = ?) AND M.pk_semesterid = ?
                ORDER BY M.Pk_rollnoid DESC
            """, [col, deg, deg, sem])
            if prev:
                pref = prev['prefix'] or ''
                pat = int(prev['pattern'] or 0)
        return {'exists': False, 'rollno_id': 0, 'prefix': pref, 'pattern': pat, 'year_id': yr_id or ''}

    @staticmethod
    def get_roll_numbers(filters, page=1, per_page=500):
        col = safe_int(filters.get('college_id'), 0)
        ses = safe_int(filters.get('session_id'), 0)
        deg = safe_int(filters.get('degree_id'), 0)
        sem = safe_int(filters.get('sem_id'), 0)
        excfg = safe_int(filters.get('exconfig_id'), 0)
        is_extend = str(filters.get('is_extend') or '') in ('1', 'on', 'true')
        prefix = safe_str(filters.get('prefix'), 20)
        pattern = safe_int(filters.get('pattern'), 0)

        where, p = ["1=1"], []
        if ses: where.append("M.fk_sessionid = ?"); p.append(ses)
        if col: where.append("M.fk_collegeid = ?"); p.append(col)
        if sem: where.append("M.pk_semesterid = ?"); p.append(sem)
        if excfg: where.append("M.fk_exconfigid = ?"); p.append(excfg)
        if filters.get('enrollment_no'):
            where.append("(ST.enrollmentno LIKE ? OR ST.AdmissionNo LIKE ?)")
            p.extend([f"%{filters['enrollment_no']}%", f"%{filters['enrollment_no']}%"])

        rows = DB.fetch_all(f"""
            SELECT D.pk_rollnodtlid AS id, M.Pk_rollnoid AS mst_id, D.fk_sturegid AS stu_id,
                   LTRIM(RTRIM(ISNULL(ST.fullname, ''))) AS student_name,
                   COALESCE(NULLIF(LTRIM(RTRIM(ISNULL(ST.AdmissionNo, ''))), ''), LTRIM(RTRIM(ISNULL(ST.enrollmentno, '')))) AS adm_no,
                   LTRIM(RTRIM(ISNULL(ST.enrollmentno, ''))) AS enrollment_no,
                   ISNULL(D.originalRollNo, CAST(D.RollNumber AS VARCHAR(30))) AS roll_no,
                   ISNULL(D.RollNumber, 0) AS roll_num,
                   ISNULL(D.EncryptRoll, '') AS encrypt_roll,
                   ISNULL(CL.collegename, '') AS college_name,
                   ISNULL(S.sessionname, '') AS session_name,
                   ISNULL(SM.semester_roman, '') AS sem_name,
                   ISNULL(M.prefix, '') AS prefix,
                   'G' AS status
            FROM SMS_RollNumber_Dtl D
            INNER JOIN SMS_RollNumber_Mst M ON D.fk_RollNoid = M.Pk_rollnoid
            LEFT JOIN SMS_Student_Mst ST ON D.fk_sturegid = ST.pk_sid
            LEFT JOIN SMS_College_Mst CL ON M.fk_collegeid = CL.pk_collegeid
            LEFT JOIN SMS_AcademicSession_Mst S ON M.fk_sessionid = S.pk_sessionid
            LEFT JOIN SMS_Semester_Mst SM ON M.pk_semesterid = SM.pk_semesterid
            WHERE {' AND '.join(where)}
            ORDER BY D.pk_rollnodtlid ASC
        """, p)

        # If IsExtned is checked or no generated roll numbers exist yet (and prefix provided), append ungenerated students
        if col and ses and deg and sem and (is_extend or (not rows and prefix)):
            existing_sids = {int(r['stu_id']) for r in rows if r.get('stu_id')}
            max_num = max([int(r.get('roll_num') or 0) for r in rows] + [pattern])
            use_prefix = (rows[0]['prefix'] if rows else prefix) or prefix
            candidates = DB.fetch_all("""
                SELECT DISTINCT ST.pk_sid AS stu_id,
                       LTRIM(RTRIM(ISNULL(ST.fullname, ''))) AS student_name,
                       COALESCE(NULLIF(LTRIM(RTRIM(ISNULL(ST.AdmissionNo, ''))), ''), LTRIM(RTRIM(ISNULL(ST.enrollmentno, '')))) AS adm_no,
                       LTRIM(RTRIM(ISNULL(ST.enrollmentno, ''))) AS enrollment_no
                FROM SMS_StuCourseAllocation SCA
                INNER JOIN SMS_Student_Mst ST ON SCA.fk_sturegid = ST.pk_sid
                INNER JOIN SMS_DegreeCycle_Mst DC ON SCA.fk_degreecycleid = DC.pk_degreecycleid
                WHERE ST.fk_collegeid = ? AND SCA.fk_dgacasessionid = ?
                  AND DC.fk_degreeid = ? AND DC.fk_semesterid = ?
                  AND ISNULL(ST.IsRegCancel, 0) = 0
                ORDER BY adm_no ASC
            """, [col, ses, deg, sem])
            for st in candidates:
                if int(st['stu_id']) in existing_sids:
                    continue
                max_num += 1
                rows.append({
                    'id': 0, 'mst_id': rows[0]['mst_id'] if rows else 0, 'stu_id': st['stu_id'],
                    'student_name': st['student_name'], 'adm_no': st['adm_no'], 'enrollment_no': st['enrollment_no'],
                    'roll_no': f"{use_prefix}-{max_num}" if use_prefix else str(max_num),
                    'roll_num': max_num, 'encrypt_roll': '', 'prefix': use_prefix, 'status': 'N',
                })

        return rows, len(rows)

    @staticmethod
    def save_roll_numbers(form):
        col = safe_int(form.get('college_id'), 0)
        ses = safe_int(form.get('session_id'), 0)
        sem = safe_int(form.get('sem_id'), 0)
        excfg = safe_int(form.get('exconfig_id'), 0)
        yr = safe_int(form.get('year_id'), 0) or (DB.fetch_scalar("SELECT fk_degreeyearid FROM SMS_Semester_Mst WHERE pk_semesterid = ?", [sem]) if sem else 0)
        prefix = safe_str(form.get('prefix'), 20)
        pattern = safe_int(form.get('pattern'), 0)
        sids = form.getlist('stu_id[]')
        rnos = form.getlist('roll_no[]')
        statuses = form.getlist('row_status[]')
        if not (col and ses and sem and excfg):
            return False, 'College, Academic Session, Class, and Exam Config. are required.'
        mst_id = DB.fetch_scalar("""
            SELECT TOP 1 Pk_rollnoid FROM SMS_RollNumber_Mst
            WHERE fk_collegeid=? AND fk_sessionid=? AND fk_exconfigid=? AND pk_semesterid=?
        """, [col, ses, excfg, sem])
        if not mst_id:
            DB.execute("""
                INSERT INTO SMS_RollNumber_Mst (fk_collegeid, fk_exconfigid, fk_degreeyearid, prefix, pk_semesterid, fk_sessionid, pattern)
                VALUES (?, ?, ?, ?, ?, ?, ?)
            """, [col, excfg, yr or None, prefix, sem, ses, pattern])
            mst_id = DB.fetch_scalar("SELECT MAX(Pk_rollnoid) FROM SMS_RollNumber_Mst") or 0
        saved = 0
        for i, sid in enumerate(sids):
            st_id = safe_int(sid, 0)
            st_flag = statuses[i] if i < len(statuses) else 'N'
            rtxt = safe_str(rnos[i] if i < len(rnos) else '', 30)
            if not (st_id and rtxt) or st_flag == 'G':
                continue
            rnum = safe_int(rtxt.split('-')[-1], 0)
            exists = DB.fetch_scalar("SELECT COUNT(*) FROM SMS_RollNumber_Dtl WHERE fk_RollNoid=? AND fk_sturegid=?", [mst_id, st_id])
            if not exists:
                DB.execute("INSERT INTO SMS_RollNumber_Dtl (fk_RollNoid, fk_sturegid, RollNumber, originalRollNo) VALUES (?, ?, ?, ?)",
                           [mst_id, st_id, rnum, rtxt])
                saved += 1
        return True, f'Roll numbers saved successfully ({saved} student(s) generated).'

    @staticmethod
    def delete_roll_numbers(form):
        col = safe_int(form.get('college_id'), 0)
        ses = safe_int(form.get('session_id'), 0)
        sem = safe_int(form.get('sem_id'), 0)
        excfg = safe_int(form.get('exconfig_id'), 0)
        if not (col and ses and sem and excfg):
            return False, 'Select College, Academic Session, Class, and Exam Config. to delete.'
        mst_ids = [r['Pk_rollnoid'] for r in DB.fetch_all("""
            SELECT Pk_rollnoid FROM SMS_RollNumber_Mst
            WHERE fk_collegeid=? AND fk_sessionid=? AND fk_exconfigid=? AND pk_semesterid=?
        """, [col, ses, excfg, sem])]
        if not mst_ids:
            return False, 'No generated roll numbers found to delete.'
        for mid in mst_ids:
            DB.execute("DELETE FROM SMS_RollNumber_Dtl WHERE fk_RollNoid = ?", [mid])
            DB.execute("DELETE FROM SMS_RollNumber_Mst WHERE Pk_rollnoid = ?", [mid])
        return True, 'Generated roll numbers deleted successfully.'

    @staticmethod
    def get_schedule_masters(session_id=0):
        sid = safe_int(session_id, 0)
        if not sid:
            return []
        return DB.fetch_all("""
            SELECT M.pk_examScheduleid AS id, M.fk_sessionid AS session_id,
                   M.fk_degreeid AS degree_id, M.fk_semesterid AS sem_id,
                   ISNULL(M.fk_configid, 0) AS exconfig_id,
                   LTRIM(RTRIM(ISNULL(D.degreename, ''))) AS degree_name,
                   LTRIM(RTRIM(ISNULL(SM.semester_char, ISNULL(SM.semester_roman, '')))) AS class_name,
                   ISNULL(CONVERT(VARCHAR(10), M.fromDate, 103), '') AS from_date,
                   ISNULL(CONVERT(VARCHAR(10), M.todate, 103), '') AS to_date,
                   ISNULL(M.TheoryPractical, 'T') AS tp_code,
                   CASE UPPER(ISNULL(M.TheoryPractical, 'T')) WHEN 'T' THEN 'Theory' WHEN 'P' THEN 'Practical' ELSE ISNULL(M.TheoryPractical,'') END AS tp_lbl,
                   ISNULL(M.ExamType, 'E') AS et_code,
                   CASE UPPER(ISNULL(M.ExamType, 'E')) WHEN 'I' THEN 'Internal' WHEN 'E' THEN 'External' ELSE ISNULL(M.ExamType,'') END AS et_lbl
            FROM SMS_examSchedule_mst M
            LEFT JOIN SMS_Degree_Mst D ON M.fk_degreeid = D.pk_degreeid
            LEFT JOIN SMS_Semester_Mst SM ON M.fk_semesterid = SM.pk_semesterid
            WHERE M.fk_sessionid = ?
            ORDER BY M.pk_examScheduleid ASC
        """, [sid])

    @staticmethod
    def get_schedule_details(sched_id):
        sid = safe_int(sched_id, 0)
        if not sid:
            return []
        return DB.fetch_all("""
            SELECT D.pk_scheduleDtlid AS dtl_id,
                   ISNULL(CONVERT(VARCHAR(10), D.dateOfExam, 103), '') AS exam_date,
                   ISNULL(D.fk_slotid, 0) AS slot_id,
                   ISNULL(SL.SlotName, '') + CASE WHEN SL.StartTime IS NOT NULL THEN ' (' + CONVERT(VARCHAR(5), SL.StartTime, 108) + '-' + CONVERT(VARCHAR(5), SL.EndTime, 108) + ')' ELSE '' END AS slot_name,
                   ISNULL(D.fk_courseid, 0) AS course_id,
                   LTRIM(RTRIM(ISNULL(C.coursecode, ''))) AS course_code,
                   LTRIM(RTRIM(ISNULL(C.coursename, ''))) AS course_name
            FROM SMS_examSchedule_dtl D
            LEFT JOIN SMS_timeTableSlot_mst SL ON D.fk_slotid = SL.PK_slotid
            LEFT JOIN SMS_Course_Mst C ON D.fk_courseid = C.pk_courseid
            WHERE D.fk_examScheduleid = ?
            ORDER BY D.dateOfExam ASC, D.pk_scheduleDtlid ASC
        """, [sid])

    @staticmethod
    def delete_schedule(sched_id):
        sid = safe_int(sched_id, 0)
        if not sid:
            return False, 'Invalid schedule ID.'
        DB.execute("DELETE FROM SMS_examSchedule_dtl WHERE fk_examScheduleid = ?", [sid])
        DB.execute("DELETE FROM SMS_examSchedule_mst WHERE pk_examScheduleid = ?", [sid])
        return True, 'Exam schedule deleted successfully.'

    @staticmethod
    def save_schedule(form):
        sched_id = safe_int(form.get('sched_id'), 0)
        if sched_id:
            dtl_ids = form.getlist('dtl_id[]')
            dates = form.getlist('exam_date[]')
            slots = form.getlist('slot_id[]')
            updated = 0
            for i, did in enumerate(dtl_ids):
                dpk = safe_int(did, 0)
                dt_iso = safe_date_iso(dates[i] if i < len(dates) else '')
                sl = safe_int(slots[i] if i < len(slots) else 0, 0) or None
                if dpk and dt_iso:
                    DB.execute("UPDATE SMS_examSchedule_dtl SET dateOfExam=?, fk_slotid=? WHERE pk_scheduleDtlid=?", [dt_iso, sl, dpk])
                    updated += 1
            return True, f'Exam schedule updated ({updated} course date(s) saved).'
        ses = safe_int(form.get('session_id'), 0)
        deg = safe_int(form.get('degree_id'), 0)
        sem = safe_int(form.get('sem_id'), 0)
        cfg = safe_int(form.get('exconfig_id'), 0)
        tp = safe_str(form.get('tp'), 5)
        et = safe_str(form.get('exam_type'), 5)
        fdt = safe_date_iso(form.get('from_date'))
        tdt = safe_date_iso(form.get('to_date'))
        if not (ses and deg and sem and cfg and tp and et and fdt and tdt):
            return False, 'Academic Session, Degree, Class, Exam Config., Theory/Practical, From Date, To Date, and Exam Type are required.'
        DB.execute("""
            INSERT INTO SMS_examSchedule_mst (fk_sessionid, fk_degreeid, fk_semesterid, fk_configid, fromDate, todate, LastUpdate, TheoryPractical, ExamType)
            VALUES (?, ?, ?, ?, ?, ?, GETDATE(), ?, ?)
        """, [ses, deg, sem, cfg, fdt, tdt, tp, et])
        return True, 'Exam Schedule created successfully.'

    @staticmethod
    def get_exam_schedules(filters, page=1, per_page=15):
        offset = max(0, (page - 1) * per_page)
        where, p = "WHERE 1=1", []
        if filters.get('session_id'): where += " AND M.fk_sessionid = ?"; p.append(safe_int(filters['session_id'], 0))
        if filters.get('degree_id'): where += " AND M.fk_degreeid = ?"; p.append(safe_int(filters['degree_id'], 0))
        if filters.get('sem_id'): where += " AND M.fk_semesterid = ?"; p.append(safe_int(filters['sem_id'], 0))
        sem_t = safe_str(filters.get('sem_type'), 10).lower()
        if sem_t in ('e', 'even'):
            where += " AND SM.semesterorder % 2 = 0"
        elif sem_t in ('o', 'odd'):
            where += " AND SM.semesterorder % 2 = 1"
        if filters.get('tp'): where += " AND M.TheoryPractical = ?"; p.append(filters['tp'])
        if filters.get('exam_type'): where += " AND M.ExamType = ?"; p.append(filters['exam_type'])
        deg_t = safe_str(filters.get('degree_type'), 10).lower()
        if deg_t == 'ug':
            where += " AND ISNULL(DG.fk_degreetypeid, 3) NOT IN (2, 4)"
        elif deg_t == 'pg':
            where += " AND DG.fk_degreetypeid IN (2, 4)"
        total = DB.fetch_scalar(f"""
            SELECT COUNT(*) FROM SMS_examSchedule_dtl D
            INNER JOIN SMS_examSchedule_mst M ON D.fk_examScheduleid = M.pk_examScheduleid
            LEFT JOIN SMS_Degree_Mst DG ON M.fk_degreeid = DG.pk_degreeid
            LEFT JOIN SMS_Semester_Mst SM ON M.fk_semesterid = SM.pk_semesterid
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
            {where} ORDER BY D.dateOfExam ASC, DG.degreename ASC, SM.semesterorder ASC, CR.coursecode ASC
            OFFSET {offset} ROWS FETCH NEXT {per_page} ROWS ONLY
        """, p)
        return rows, int(total)

    @staticmethod
    def get_sitting_plan_config_data(session_id, slot_id, exam_date, center_id, tp=''):
        sid = safe_int(session_id, 0)
        slid = safe_int(slot_id, 0)
        cid = safe_int(center_id, 0)
        dt = safe_str(exam_date, 20)
        tp_v = safe_str(tp, 1).upper()
        if not (sid and slid and dt and cid):
            return {'student_info': [], 'rooms_gap': [], 'allocated_list': []}

        student_info = DB.fetch_all("""
            SELECT ISNULL(C.coursecode, '') AS course_code,
                   ISNULL(C.coursename, '') AS course_name,
                   ISNULL(DG.degreename, '') AS degree_name,
                   ISNULL(SM.semester_roman, '') AS sem_name,
                   COUNT(DISTINCT SD.pk_sittingdtlId) AS alloc_cnt
            FROM SMS_examSchedule_dtl ED
            INNER JOIN SMS_examSchedule_mst EM ON ED.fk_examScheduleid = EM.pk_examScheduleid
            LEFT JOIN SMS_Course_Mst C ON ED.fk_courseid = C.pk_courseid
            LEFT JOIN SMS_Degree_Mst DG ON EM.fk_degreeid = DG.pk_degreeid
            LEFT JOIN SMS_Semester_Mst SM ON EM.fk_semesterid = SM.pk_semesterid
            LEFT JOIN Sms_SittingArrangement_mst SAM
                   ON SAM.fk_sessionid = EM.fk_sessionid AND SAM.fk_slotid = ED.fk_slotid
                  AND CONVERT(VARCHAR(10), SAM.DateofExam, 23) = CONVERT(VARCHAR(10), ED.dateOfExam, 23)
                  AND SAM.fk_ExamCenter = ?
            LEFT JOIN Sms_SittingArrangement_dtl SD
                   ON SD.fk_sittingid = SAM.Pk_sittingid AND SD.fk_courseid = ED.fk_courseid
            WHERE EM.fk_sessionid = ? AND ED.fk_slotid = ?
              AND CONVERT(VARCHAR(10), ED.dateOfExam, 23) = ?
              AND (? = '' OR UPPER(ISNULL(EM.TheoryPractical, 'T')) = ?)
            GROUP BY C.coursecode, C.coursename, DG.degreename, SM.semester_roman
            ORDER BY DG.degreename, C.coursecode
        """, [cid, sid, slid, dt, tp_v, tp_v])

        rooms_gap = DB.fetch_all("""
            SELECT R.pk_room AS room_id, R.HallNumber AS hall_no,
                   ISNULL(R.Description, '') AS description,
                   ISNULL(R.TheoryPractical, 'T') AS tp,
                   ISNULL(R.[Rows], 0) AS num_rows, ISNULL(R.[Columns], 0) AS num_cols,
                   (ISNULL(R.[Rows], 0) * ISNULL(R.[Columns], 0)) AS capacity,
                   ISNULL(SAM.Pk_sittingid, 0) AS sitting_id,
                   ISNULL(SAM.gRow, 0) AS gap_row,
                   ISNULL(SAM.gCol, 0) AS gap_col
            FROM Sms_ExamCenterRoom_Dtl R
            LEFT JOIN Sms_SittingArrangement_mst SAM
                   ON SAM.fk_roomid = R.pk_room AND SAM.fk_ExamCenter = R.fk_ExamCenter
                  AND SAM.fk_sessionid = ? AND SAM.fk_slotid = ?
                  AND CONVERT(VARCHAR(10), SAM.DateofExam, 23) = ?
            WHERE R.fk_ExamCenter = ? AND R.fk_sessionid = ?
              AND (? = '' OR UPPER(ISNULL(R.TheoryPractical, 'T')) = ?)
            ORDER BY R.HallNumber ASC
        """, [sid, slid, dt, cid, sid, tp_v, tp_v])

        allocated_list = DB.fetch_all("""
            SELECT SAM.Pk_sittingid AS id,
                   CONVERT(VARCHAR(10), SAM.DateofExam, 103) AS exam_date,
                   ISNULL(EC.CenterName, '') AS center_name,
                   'Hall-' + CAST(ISNULL(R.HallNumber, SAM.fk_roomid) AS VARCHAR(20))
                     + CASE WHEN ISNULL(R.Description,'')<>'' THEN ' (' + R.Description + ')' ELSE '' END AS hall_name,
                   ISNULL(SL.SlotName, '') AS slot_name,
                   ISNULL(SAM.gRow, 0) AS gap_row, ISNULL(SAM.gCol, 0) AS gap_col,
                   (SELECT COUNT(*) FROM Sms_SittingArrangement_dtl SD WHERE SD.fk_sittingid = SAM.Pk_sittingid) AS alloc_students
            FROM Sms_SittingArrangement_mst SAM
            LEFT JOIN Sms_ExamCenterMst EC ON SAM.fk_ExamCenter = EC.Pk_ExamCenter
            LEFT JOIN Sms_ExamCenterRoom_Dtl R ON SAM.fk_roomid = R.pk_room
            LEFT JOIN SMS_timeTableSlot_mst SL ON SAM.fk_slotid = SL.PK_slotid
            WHERE SAM.fk_sessionid = ? AND SAM.fk_slotid = ?
              AND CONVERT(VARCHAR(10), SAM.DateofExam, 23) = ? AND SAM.fk_ExamCenter = ?
            ORDER BY R.HallNumber ASC
        """, [sid, slid, dt, cid])

        return {'student_info': student_info, 'rooms_gap': rooms_gap, 'allocated_list': allocated_list}

    @staticmethod
    def save_sitting_plan_gaps(form):
        sid = safe_int(form.get('session_id'), 0)
        slid = safe_int(form.get('slot_id'), 0)
        cid = safe_int(form.get('center_id'), 0)
        dt = safe_str(form.get('exam_date'), 20)
        rids = form.getlist('room_id[]')
        grows = form.getlist('gap_row[]')
        gcols = form.getlist('gap_col[]')
        if not (sid and slid and cid and dt):
            return False, 'Session, Slot, Date of Exam, and Exam Center are required.'
        saved = 0
        for i, rid in enumerate(rids):
            rm = safe_int(rid, 0)
            gr = safe_int(grows[i] if i < len(grows) else 0, 0)
            gc = safe_int(gcols[i] if i < len(gcols) else 0, 0)
            if not rm:
                continue
            existing = DB.fetch_scalar("""
                SELECT TOP 1 Pk_sittingid FROM Sms_SittingArrangement_mst
                WHERE fk_ExamCenter=? AND fk_sessionid=? AND CONVERT(VARCHAR(10), DateofExam, 23)=? AND fk_slotid=? AND fk_roomid=?
            """, [cid, sid, dt, slid, rm])
            if existing:
                DB.execute("UPDATE Sms_SittingArrangement_mst SET gRow=?, gCol=? WHERE Pk_sittingid=?", [gr, gc, existing])
            else:
                DB.execute("""
                    INSERT INTO Sms_SittingArrangement_mst (fk_ExamCenter, fk_sessionid, DateofExam, fk_slotid, fk_roomid, gRow, gCol)
                    VALUES (?, ?, ?, ?, ?, ?, ?)
                """, [cid, sid, dt, slid, rm, gr, gc])
            saved += 1
        return True, f'Sitting Plan Gap Configuration saved for {saved} hall(s).'

    @staticmethod
    def get_hall_seat_matrix(session_id, slot_id, exam_date, center_id, room_id, order_mode='N'):
        sid = safe_int(session_id, 0)
        slid = safe_int(slot_id, 0)
        cid = safe_int(center_id, 0)
        rid = safe_int(room_id, 0)
        dt = safe_str(exam_date, 20)
        if not (sid and slid and dt and cid and rid):
            return {'room': None, 'rows_cnt': 0, 'cols_cnt': 0, 'matrix': [], 'seats': []}
        room = DB.fetch_one("""
            SELECT pk_room AS id, HallNumber AS hall_no, ISNULL(Description,'') AS description,
                   ISNULL([Rows], 0) AS num_rows, ISNULL([Columns], 0) AS num_cols
            FROM Sms_ExamCenterRoom_Dtl WHERE pk_room = ?
        """, [rid])
        seats = DB.fetch_all("""
            SELECT D.pk_sittingdtlId AS id, D.tRow AS seat_row, D.tColumn AS seat_col,
                   ISNULL(RN.originalRollNo, CAST(RN.RollNumber AS VARCHAR(30))) AS roll_no,
                   ISNULL(ST.fullname, '') AS student_name,
                   COALESCE(NULLIF(LTRIM(RTRIM(ISNULL(ST.AdmissionNo,''))), ''), ISNULL(ST.enrollmentno,'')) AS adm_no,
                   ISNULL(C.coursecode, '') AS course_code
            FROM Sms_SittingArrangement_dtl D
            INNER JOIN Sms_SittingArrangement_mst M ON D.fk_sittingid = M.Pk_sittingid
            LEFT JOIN SMS_RollNumber_Dtl RN ON D.fk_rollnodtlid = RN.pk_rollnodtlid
            LEFT JOIN SMS_Student_Mst ST ON RN.fk_sturegid = ST.pk_sid
            LEFT JOIN SMS_Course_Mst C ON D.fk_courseid = C.pk_courseid
            WHERE M.fk_sessionid = ? AND M.fk_slotid = ?
              AND CONVERT(VARCHAR(10), M.DateofExam, 23) = ?
              AND M.fk_ExamCenter = ? AND M.fk_roomid = ?
            ORDER BY D.tRow ASC, D.tColumn ASC
        """, [sid, slid, dt, cid, rid])
        max_r = max([int(room['num_rows'] or 0) if room else 0] + [int(s['seat_row'] or 0) for s in seats])
        max_c = max([int(room['num_cols'] or 0) if room else 0] + [int(s['seat_col'] or 0) for s in seats])
        cell_map = {(int(s['seat_row'] or 0), int(s['seat_col'] or 0)): s for s in seats}
        matrix = []
        for r_i in range(1, max_r + 1):
            row_cells = []
            for c_i in range(1, max_c + 1):
                row_cells.append(cell_map.get((r_i, c_i)))
            matrix.append({'row_no': r_i, 'cells': row_cells})
        return {'room': room, 'rows_cnt': max_r, 'cols_cnt': max_c, 'matrix': matrix, 'seats': seats}

    @staticmethod
    def get_sitting_allocations(filters, page=1, per_page=15):
        offset = max(0, (page - 1) * per_page)
        where, p = "WHERE 1=1", []
        if filters.get('session_id'): where += " AND M.fk_sessionid = ?"; p.append(safe_int(filters['session_id'], 0))
        if filters.get('slot_id'): where += " AND M.fk_slotid = ?"; p.append(safe_int(filters['slot_id'], 0))
        if filters.get('center_id'): where += " AND M.fk_ExamCenter = ?"; p.append(safe_int(filters['center_id'], 0))
        if filters.get('room_id'): where += " AND M.fk_roomid = ?"; p.append(safe_int(filters['room_id'], 0))
        if filters.get('exam_date'): where += " AND CONVERT(VARCHAR(10), M.DateofExam, 23) = ?"; p.append(safe_date_iso(filters['exam_date']) or filters['exam_date'])
        total = DB.fetch_scalar(f"""
            SELECT COUNT(*) FROM Sms_SittingArrangement_dtl D
            INNER JOIN Sms_SittingArrangement_mst M ON D.fk_sittingid = M.Pk_sittingid
            {where}
        """, p) or 0
        rows = DB.fetch_all(f"""
            SELECT D.pk_sittingdtlId AS id, M.Pk_sittingid AS sitting_id,
                   CONVERT(VARCHAR(10), M.DateofExam, 103) AS exam_date,
                   ISNULL(EC.CenterName, '') AS center_name,
                   CAST(ISNULL(RM.HallNumber, M.fk_roomid) AS VARCHAR(20)) + CASE WHEN ISNULL(RM.Description,'')<>'' THEN '[' + RM.Description + ']' ELSE '' END AS hall_name,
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
    def get_hall_invigilator_rows(session_id, slot_id, exam_date, center_id):
        sid = safe_int(session_id, 0)
        slid = safe_int(slot_id, 0)
        cid = safe_int(center_id, 0)
        dt = safe_str(exam_date, 20)
        if not (sid and slid and dt and cid):
            return []
        return DB.fetch_all("""
            SELECT SAM.Pk_sittingid AS sitting_id, R.HallNumber AS hall_no,
                   ISNULL(R.Description, '') AS description,
                   (SELECT COUNT(*) FROM Sms_SittingArrangement_dtl SD WHERE SD.fk_sittingid = SAM.Pk_sittingid) AS stu_cnt,
                   ISNULL(IA.Pk_Invigilatorid, 0) AS invig_id,
                   ISNULL(IA.fk_empid, '') AS emp_id,
                   ISNULL(E.empcode, '') AS emp_code,
                   ISNULL(E.empname, '') AS emp_name,
                   ISNULL(DS.designation, '') AS desg_name
            FROM Sms_SittingArrangement_mst SAM
            LEFT JOIN Sms_ExamCenterRoom_Dtl R ON SAM.fk_roomid = R.pk_room
            LEFT JOIN SMS_InvigilatorAlloc_dtl IA ON IA.fk_sittingid = SAM.Pk_sittingid
            LEFT JOIN SAL_Employee_Mst E ON IA.fk_empid = E.pk_empid
            LEFT JOIN SAL_Designation_Mst DS ON E.fk_desgid = DS.pk_desgid
            WHERE SAM.fk_sessionid = ? AND SAM.fk_slotid = ?
              AND CONVERT(VARCHAR(10), SAM.DateofExam, 23) = ? AND SAM.fk_ExamCenter = ?
            ORDER BY R.HallNumber ASC, IA.Pk_Invigilatorid ASC
        """, [sid, slid, dt, cid])

    @staticmethod
    def save_hall_invigilators(form):
        sids = form.getlist('sitting_id[]')
        eids = form.getlist('emp_id[]')
        saved = 0
        for i, sit_id in enumerate(sids):
            st = safe_int(sit_id, 0)
            emp = safe_str(eids[i] if i < len(eids) else '', 30)
            if not (st and emp):
                continue
            existing = DB.fetch_scalar("SELECT TOP 1 Pk_Invigilatorid FROM SMS_InvigilatorAlloc_dtl WHERE fk_sittingid = ?", [st])
            if existing:
                DB.execute("UPDATE SMS_InvigilatorAlloc_dtl SET fk_empid=?, Alloc_date=GETDATE() WHERE Pk_Invigilatorid=?", [emp, existing])
            else:
                DB.execute("INSERT INTO SMS_InvigilatorAlloc_dtl (fk_empid, fk_sittingid, Alloc_date) VALUES (?, ?, GETDATE())", [emp, st])
            saved += 1
        return True, f'Invigilator assignment saved for {saved} hall(s).'

    @staticmethod
    def get_invigilator_allocations(filters, grouped=False, page=1, per_page=15):
        offset = max(0, (page - 1) * per_page)
        where, p = "WHERE 1=1", []
        if filters.get('session_id'): where += " AND M.fk_sessionid = ?"; p.append(safe_int(filters['session_id'], 0))
        if filters.get('slot_id'): where += " AND M.fk_slotid = ?"; p.append(safe_int(filters['slot_id'], 0))
        if filters.get('center_id'): where += " AND M.fk_ExamCenter = ?"; p.append(safe_int(filters['center_id'], 0))
        if filters.get('room_id'): where += " AND M.fk_roomid = ?"; p.append(safe_int(filters['room_id'], 0))
        if filters.get('exam_date'): where += " AND CONVERT(VARCHAR(10), M.DateofExam, 23) = ?"; p.append(safe_date_iso(filters['exam_date']) or filters['exam_date'])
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
                   CAST(ISNULL(RM.HallNumber, M.fk_roomid) AS VARCHAR(20)) + CASE WHEN ISNULL(RM.Description,'')<>'' THEN '[' + RM.Description + ']' ELSE '' END AS hall_name,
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
            if filters.get('exam_date'): where += " AND CONVERT(VARCHAR(10), M.DateofExam, 23) = ?"; p.append(safe_date_iso(filters['exam_date']) or filters['exam_date'])
            rows = DB.fetch_all(f"""
                SELECT TOP 500 CONVERT(VARCHAR(10), M.DateofExam, 103) AS exam_date,
                       ISNULL(EC.CenterName, '') AS center_name,
                       CAST(ISNULL(RM.HallNumber, M.fk_roomid) AS VARCHAR(20)) + CASE WHEN ISNULL(RM.Description,'')<>'' THEN '[' + RM.Description + ']' ELSE '' END AS hall_name,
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
                GROUP BY M.DateofExam, EC.CenterName, RM.HallNumber, RM.Description, M.fk_roomid, SL.SlotName, CR.coursecode
                ORDER BY M.DateofExam ASC, RM.HallNumber ASC, CR.coursecode ASC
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
        if filters.get('exam_date'): where += " AND CONVERT(VARCHAR(10), M.DateofExam, 23) = ?"; p.append(safe_date_iso(filters['exam_date']) or filters['exam_date'])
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
            ORDER BY M.DateofExam ASC, EC.CenterName ASC, CR.coursecode ASC
        """, p)
        headers = ['S.No.', 'Exam Date', 'Exam Center', 'Slot', 'Course Code', 'Course Name', 'Candidates', 'Answer Books (+10%)', 'QP Packets']
        data = []
        for i, r in enumerate(rows, 1):
            cnt = int(r['stu_cnt'] or 0)
            books = cnt + max(2, int(cnt * 0.1))
            pkts = max(1, (cnt + 29) // 30)
            data.append([i, r['exam_date'], r['center_name'], r['slot_name'], r['course_code'], r['course_name'], cnt, books, pkts])
        return headers, data

    # ------------------------------------------------------------------
    # EXACT LIVE ADMIT CARD DATA (for Official Hall Ticket PDF)
    # ------------------------------------------------------------------
    @staticmethod
    def _ordinal(n):
        n = safe_int(n, 0)
        if not n:
            return ''
        if 11 <= (n % 100) <= 13:
            return f"{n}th"
        return f"{n}{ {1:'st', 2:'nd', 3:'rd'}.get(n % 10, 'th') }"

    @staticmethod
    def get_admit_card_cards(filters, limit=150):
        """Fetch full per-student admit card records matching Live SMS_Generate_hallTicket.aspx."""
        where, p = ["1=1"], []
        col_id = safe_int(filters.get('college_id'), 0)
        ses_id = safe_int(filters.get('session_id'), 0)
        deg_id = safe_int(filters.get('degree_id'), 0)
        sem_id = safe_int(filters.get('sem_id'), 0)
        exc_id = safe_int(filters.get('exconfig_id'), 0)
        enroll = safe_str(filters.get('enrollment_no'), 50)

        if ses_id:
            where.append("M.fk_sessionid = ?")
            p.append(ses_id)
        if col_id:
            where.append("M.fk_collegeid = ?")
            p.append(col_id)
        if sem_id:
            where.append("M.pk_semesterid = ?")
            p.append(sem_id)
        if exc_id:
            where.append("M.fk_exconfigid = ?")
            p.append(exc_id)
        if deg_id:
            where.append("ST.fk_degreeid = ?")
            p.append(deg_id)
        if enroll:
            where.append("(LTRIM(RTRIM(ST.enrollmentno)) = ? OR LTRIM(RTRIM(ST.AdmissionNo)) = ?)")
            p.extend([enroll, enroll])

        students = DB.fetch_all(f"""
            SELECT TOP {int(limit)}
                   ST.pk_sid,
                   LTRIM(RTRIM(ISNULL(ST.fullname, ''))) AS fullname,
                   COALESCE(NULLIF(LTRIM(RTRIM(ST.enrollmentno)), ''), NULLIF(LTRIM(RTRIM(ST.AdmissionNo)), '')) AS enrollment_no,
                   ISNULL(LTRIM(RTRIM(D.originalRollNo)), CAST(D.RollNumber AS VARCHAR(30))) AS roll_no,
                   LTRIM(RTRIM(ISNULL(DG.degreename, ''))) AS degree_name,
                   LTRIM(RTRIM(ISNULL(CL.collegename, ''))) AS college_name,
                   LTRIM(RTRIM(ISNULL(S.sessionname, ''))) AS session_name,
                   SM.semesterorder,
                   LTRIM(RTRIM(ISNULL(SM.semester_roman, ''))) AS sem_roman,
                   Y.dgyearorder,
                   LTRIM(RTRIM(ISNULL(B.Branchname, ''))) AS dept_name,
                   COALESCE(ST.photoimage, ST.photobind) AS photoimage,
                   M.fk_collegeid, M.fk_sessionid, M.pk_semesterid, M.fk_exconfigid, ST.fk_degreeid,
                   D.pk_rollnodtlid
            FROM SMS_RollNumber_Dtl D
            INNER JOIN SMS_RollNumber_Mst M ON D.fk_RollNoid = M.Pk_rollnoid
            INNER JOIN SMS_Student_Mst ST ON D.fk_sturegid = ST.pk_sid
            LEFT JOIN SMS_College_Mst CL ON M.fk_collegeid = CL.pk_collegeid
            LEFT JOIN SMS_AcademicSession_Mst S ON M.fk_sessionid = S.pk_sessionid
            LEFT JOIN SMS_Degree_Mst DG ON ST.fk_degreeid = DG.pk_degreeid
            LEFT JOIN SMS_Semester_Mst SM ON M.pk_semesterid = SM.pk_semesterid
            LEFT JOIN SMS_DegreeYear_Mst Y ON ISNULL(M.fk_degreeyearid, SM.fk_degreeyearid) = Y.pk_degreeyearid
            LEFT JOIN SMS_BranchMst B ON ST.fk_branchid = B.Pk_BranchId
            WHERE {' AND '.join(where)}
            ORDER BY D.RollNumber ASC, ST.enrollmentno ASC
        """, p)

        # Cache exam centers per (col, ses, deg, sem, exc)
        center_cache = {}
        cards = []
        for st in students:
            ckey = (st['fk_collegeid'], st['fk_sessionid'], st['fk_degreeid'], st['pk_semesterid'], st['fk_exconfigid'])
            if ckey not in center_cache:
                ec_row = DB.fetch_one("""
                    SELECT TOP 1 LTRIM(RTRIM(EC.CenterName)) AS cname
                    FROM sms_ExamCenterConfig C
                    INNER JOIN Sms_ExamCenterMst EC ON C.fk_ExamCenterId = EC.Pk_ExamCenter
                    WHERE C.fk_collegeid = ? AND C.fk_sessionid = ? AND C.fk_degreeid = ?
                      AND (? = 0 OR C.fk_exconfigid = ?)
                      AND (? = 0 OR C.fk_semid = ?)
                    ORDER BY C.Pk_ExamCenterConfig DESC
                """, [
                    st['fk_collegeid'] or 0, st['fk_sessionid'] or 0, st['fk_degreeid'] or 0,
                    st['fk_exconfigid'] or 0, st['fk_exconfigid'] or 0,
                    st['pk_semesterid'] or 0, st['pk_semesterid'] or 0,
                ])
                if not ec_row:
                    ec_row = DB.fetch_one("""
                        SELECT TOP 1 LTRIM(RTRIM(EC.CenterName)) AS cname
                        FROM Sms_SittingArrangement_dtl SD
                        INNER JOIN Sms_SittingArrangement_mst SM ON SD.fk_sittingid = SM.Pk_sittingid
                        INNER JOIN Sms_ExamCenterMst EC ON SM.fk_ExamCenter = EC.Pk_ExamCenter
                        WHERE SD.fk_rollnodtlid = ?
                    """, [st['pk_rollnodtlid']])
                center_cache[ckey] = ec_row['cname'] if ec_row else (st['college_name'] or '')

            # Exam schedule courses for this student & exam config
            sched_rows = DB.fetch_all("""
                SELECT DISTINCT
                       LTRIM(RTRIM(C.coursecode)) AS course_code,
                       ISNULL(SCA.isbacklog, 0) AS is_back,
                       CONVERT(VARCHAR(8), SD.dateOfExam, 3) AS exam_date_short,
                       SD.dateOfExam,
                       CASE SM.TheoryPractical WHEN 'P' THEN 'Practical' ELSE 'Theory' END AS tp_lbl,
                       LTRIM(RTRIM(ISNULL(SL.SlotName, ''))) AS slot_name,
                       CONVERT(VARCHAR(5), SL.StartTime, 108) AS start_time,
                       CONVERT(VARCHAR(5), SL.EndTime, 108) AS end_time
                FROM SMS_StuCourseAllocation SCA
                INNER JOIN SMS_Course_Mst C ON SCA.fk_courseid = C.pk_courseid
                INNER JOIN SMS_DegreeCycle_Mst DC ON SCA.fk_degreecycleid = DC.pk_degreecycleid
                INNER JOIN SMS_examSchedule_dtl SD ON SD.fk_courseid = SCA.fk_courseid
                INNER JOIN SMS_examSchedule_mst SM ON SD.fk_examScheduleid = SM.pk_examScheduleid
                     AND SM.fk_sessionid = SCA.fk_dgacasessionid
                     AND SM.fk_degreeid = DC.fk_degreeid
                     AND SM.fk_semesterid = DC.fk_semesterid
                     AND (SM.fk_configid IS NULL OR SM.fk_configid = SCA.fk_exconfigid)
                LEFT JOIN SMS_timeTableSlot_mst SL ON SD.fk_slotid = SL.PK_slotid
                WHERE SCA.fk_sturegid = ?
                  AND (? = 0 OR SCA.fk_exconfigid = ?)
                  AND (? = 0 OR SCA.fk_dgacasessionid = ?)
                ORDER BY SD.dateOfExam ASC, start_time ASC, course_code ASC
            """, [
                st['pk_sid'],
                st['fk_exconfigid'] or 0, st['fk_exconfigid'] or 0,
                st['fk_sessionid'] or 0, st['fk_sessionid'] or 0,
            ])

            # Fallback if schedule hasn't been generated yet: list student's allocated courses
            if not sched_rows:
                alloc_rows = DB.fetch_all("""
                    SELECT DISTINCT LTRIM(RTRIM(C.coursecode)) AS course_code,
                           ISNULL(SCA.isbacklog, 0) AS is_back
                    FROM SMS_StuCourseAllocation SCA
                    INNER JOIN SMS_Course_Mst C ON SCA.fk_courseid = C.pk_courseid
                    WHERE SCA.fk_sturegid = ? AND (? = 0 OR SCA.fk_exconfigid = ?)
                    ORDER BY course_code ASC
                """, [st['pk_sid'], st['fk_exconfigid'] or 0, st['fk_exconfigid'] or 0])
                sched_rows = [
                    {
                        'course_code': a['course_code'], 'is_back': a['is_back'],
                        'exam_date_short': '-', 'tp_lbl': 'Theory',
                        'slot_name': '', 'start_time': '', 'end_time': '',
                    }
                    for a in alloc_rows
                ]

            sem_ord = PreExamModel._ordinal(st.get('semesterorder')) or st.get('sem_roman', '')
            yr_ord = PreExamModel._ordinal(st.get('dgyearorder'))
            sem_display = f"{sem_ord} ({yr_ord} Yr)" if yr_ord else sem_ord
            dept_val = (st.get('dept_name') or '').strip()
            if dept_val in ('-', '--', 'None', 'N/A'):
                dept_val = ''

            cards.append({
                'pk_sid': st['pk_sid'],
                'name_display': f"{st['fullname']} {{{st['enrollment_no']}}}" if st['enrollment_no'] else st['fullname'],
                'roll_no': st['roll_no'],
                'degree_name': st['degree_name'],
                'semester_display': sem_display,
                'college_name': st['college_name'],
                'exam_center': center_cache[ckey],
                'department': dept_val,
                'session_name': st['session_name'],
                'photo_bytes': bytes(st['photoimage']) if st.get('photoimage') else None,
                'courses': sched_rows,
            })
        return cards
