"""
Smart Academic Desk Extension Model (100% Zero-DDL, Full Old-System Table Parity).

Implements the 5 extended Smart Academic Desk workflows using ONLY existing HAU ERP tables
and writing the EXACT columns, flags, timestamps, and relational updates as the classic screens:
  1. Inline Teacher Approvals:
     - Course Registration Approval     -> SMS_StuCourseAllocation_Approval_staffwise (Teacher_AprrovalStatus)
     - Course Addition / Withdrawal     -> SMS_CourseAdditionWithdrawal_Mst (via classic AddWithModel.approve_by_teacher)
     - I-Grade Approval by Teacher      -> SMS_Igrade_Mst (via classic IGradeModel.approve_by_teacher)
  2. Special Marks Entry & Grading (Single-Window Cross-Location):
     - I-Grade Marks                    -> SMS_StuExamMarks_Dtl (Is_IgradeMarksFeed = 1)
     - Supplementary / Summer Marks     -> SMS_StuExamMarks_Dtl (IsSupplySummerMarksFeed = 1)
     - Re-Evaluation Marks              -> sms_stuexammarks_dtl_reval + SMS_StuExamMarks_Dtl (IsRe_EvalSaved = 1)
     - Revised Marks (UG & PG/PhD)      -> sms_stuexammarks_dtl_revised + SMS_StuExamMarks_Dtl (IsRevisedMarksFeed / IsRevisedMarksFeedPGPHD)
     - NCC / NSS / Activity Grading     -> SMS_ExamGrading (gradeid 1/2/4, IsLocked)
  3. 1-Click Batch Marks Approval (HOD / Dean PGS / COE / Registrar):
     - Reads/Updates SMS_StuExamMarks_Dtl (IsApprovedByHOD/islockedbyHOD, IsApprovedByDeanPGS,
       IsApprovedByCOE/islockedbyCOE, IsApprovedByRegistrar/islockedbyRegistrar) + SMS_ExamGrading
  4. HOD / Dean Department Progress Cockpit:
     - Offered (SMS_CourseAllocationSemesterwiseByHOD/_Dtl) -> Teacher Assigned (SMS_TCourseAlloc_Mst/_Dtl)
       -> Students Enrolled (SMS_StuCourseAllocation) -> Attendance (FMS_StudentAttendance_Mst)
       -> Marks Pipeline (SMS_StuExamMarks_Dtl)
  5. Major Advisor & PG Advisory Committee / Course Plan (PPW) Smart Queue:
     - Advisory Committee (HOD -> College Dean -> Dean PGS) via classic AdvisoryModel.approve_advisory
     - Course Plan / PPW via classic AdvisoryModel.approve_course_plan
     - Add/Withdrawal by Major Advisor via classic AddWithModel.approve_by_major_advisor
     - I-Grade by Dean PGS via classic IGradeModel.approve_by_dean
     - Course Reg Clearance (Advisor / College Dean / Dean PGS) -> SMS_StuCourseAllocation_Approval_staffwise
"""
from collections import OrderedDict
from datetime import datetime

from app.db import DB
from app.models.academics import (
    AcademicsModel,
    AddWithModel,
    AdvisoryModel,
    IGradeModel,
)
from app.models.smart_desk import SmartDeskModel
from app.security import safe_int, safe_str

NCC_NSS_GRADES = [
    {'id': 1, 'name': 'Good'},
    {'id': 2, 'name': 'Very Good'},
    {'id': 4, 'name': 'Excellent'},
]
NCC_GRADE_MAP = {1: 'Good', 2: 'Very Good', 3: 'Satisfactory', 4: 'Excellent'}


class SmartDeskExtModel:
    # ==================================================================
    # 1. INLINE TEACHER APPROVALS (REG + ADD/WITHDRAWAL + I-GRADE)
    # ==================================================================
    @staticmethod
    def _resolve_user_id_for_emp(emp_id, fallback_user_id=''):
        if emp_id:
            u = DB.fetch_scalar(
                "SELECT TOP 1 pk_userId FROM UM_Users_Mst WHERE fk_empId = ? ORDER BY active DESC, pk_userId",
                [emp_id],
            )
            if u:
                return str(u).strip()
        return str(fallback_user_id or '').strip()

    @staticmethod
    def get_teacher_approval_counts_by_course(emp_id, session_id, user_id=''):
        """Return {course_id: {'reg': n, 'addwith': n, 'igrade': n, 'total': n}} for My Courses badges."""
        counts = {}
        if not emp_id or not session_id:
            return counts

        # 1a. Pending Course Registration approvals by Teacher (599/699 scoped to Major Advisor's advisees!)
        try:
            adv_sids_reg = SmartDeskModel.get_advisor_student_ids(emp_id)
            reg_rows = DB.fetch_all("""
                SELECT A.fk_courseid AS cid, A.Pk_stucourseallocid AS alloc_id, S.pk_sid,
                       LTRIM(RTRIM(ISNULL(C.coursecode, ''))) AS coursecode, ISNULL(C.IsResearch, 0) AS is_research
                FROM SMS_StuCourseAllocation A
                INNER JOIN SMS_Student_Mst S ON S.pk_sid = A.fk_sturegid
                INNER JOIN SMS_Course_Mst C ON C.pk_courseid = A.fk_courseid
                LEFT JOIN SMS_StuCourseAllocation_Approval_staffwise APP
                    ON APP.fk_sturegid = A.fk_sturegid
                   AND APP.fk_courseid = A.fk_courseid
                   AND APP.fk_exconfigid = A.fk_exconfigid
                WHERE A.fk_dgacasessionid = ?
                  AND ISNULL(S.IsRegCancel, 0) = 0
                  AND EXISTS (
                      SELECT 1 FROM SMS_TCourseAlloc_Mst TM
                      INNER JOIN SMS_TCourseAlloc_Dtl TD ON TD.fk_tcourseallocid = TM.pk_tcourseallocid
                      WHERE TM.fk_employeeid = ? AND TM.fk_sessionid = A.fk_dgacasessionid
                        AND TD.fk_courseid = A.fk_courseid AND ISNULL(TD.Isactive, 1) = 1
                        AND (TM.fk_collegeid = S.fk_collegeid OR TM.fk_exconfigid = A.fk_exconfigid)
                  )
                  AND ISNULL(TRY_CONVERT(INT, APP.Teacher_AprrovalStatus), 0) = 0
                  AND UPPER(LTRIM(RTRIM(ISNULL(CONVERT(VARCHAR(20), APP.Teacher_AprrovalStatus), '')))) NOT IN ('A', 'Y', 'YES', 'APPROVED')
            """, [session_id, emp_id])
            seen_reg = {}
            for r in reg_rows:
                if SmartDeskModel.is_research_guide_course(r['coursecode'], r['is_research']):
                    if int(r['pk_sid']) not in adv_sids_reg:
                        continue
                cid = int(r['cid'])
                seen_reg.setdefault(cid, set()).add(int(r['alloc_id']))
            for cid, aset in seen_reg.items():
                entry = counts.setdefault(cid, {'reg': 0, 'addwith': 0, 'igrade': 0, 'total': 0})
                entry['reg'] = len(aset)
        except Exception:
            pass

        # 1b. Pending Course Addition / Withdrawal by Teacher
        try:
            aw_rows = DB.fetch_all("""
                SELECT AW.fk_courseid AS cid, AW.fk_Stid AS sid,
                       LTRIM(RTRIM(ISNULL(C.coursecode, ''))) AS coursecode, ISNULL(C.IsResearch, 0) AS is_research
                FROM SMS_CourseAdditionWithdrawal_Mst AW
                INNER JOIN SMS_Student_Mst S ON S.pk_sid = AW.fk_Stid
                INNER JOIN SMS_Course_Mst C ON C.pk_courseid = AW.fk_courseid
                WHERE AW.fk_sessionid = ?
                  AND ISNULL(S.IsRegCancel, 0) = 0
                  AND (AW.Teach_approv IS NULL OR LTRIM(RTRIM(AW.Teach_approv)) = '')
                  AND EXISTS (
                      SELECT 1 FROM SMS_TCourseAlloc_Mst TM
                      INNER JOIN SMS_TCourseAlloc_Dtl TD ON TD.fk_tcourseallocid = TM.pk_tcourseallocid
                      WHERE TM.fk_employeeid = ? AND TM.fk_sessionid = AW.fk_sessionid
                        AND TD.fk_courseid = AW.fk_courseid AND ISNULL(TD.Isactive, 1) = 1
                  )
            """, [session_id, emp_id])
            for r in aw_rows:
                if SmartDeskModel.is_research_guide_course(r['coursecode'], r['is_research']):
                    if int(r['sid']) not in adv_sids_reg:
                        continue
                cid = int(r['cid'])
                entry = counts.setdefault(cid, {'reg': 0, 'addwith': 0, 'igrade': 0, 'total': 0})
                entry['addwith'] += 1
        except Exception:
            pass

        # 1c. Pending I-Grade by Teacher
        try:
            ig_rows = DB.fetch_all("""
                SELECT IG.fk_courseid AS cid, IG.fk_Stid AS sid,
                       LTRIM(RTRIM(ISNULL(C.coursecode, ''))) AS coursecode, ISNULL(C.IsResearch, 0) AS is_research
                FROM SMS_Igrade_Mst IG
                INNER JOIN SMS_Student_Mst S ON S.pk_sid = IG.fk_Stid
                INNER JOIN SMS_Course_Mst C ON C.pk_courseid = IG.fk_courseid
                WHERE IG.fk_sessionid = ?
                  AND LTRIM(RTRIM(ISNULL(IG.app_type, 'I'))) = 'I'
                  AND ISNULL(S.IsRegCancel, 0) = 0
                  AND (IG.Teach_approv IS NULL OR LTRIM(RTRIM(IG.Teach_approv)) = '')
                  AND EXISTS (
                      SELECT 1 FROM SMS_TCourseAlloc_Mst TM
                      INNER JOIN SMS_TCourseAlloc_Dtl TD ON TD.fk_tcourseallocid = TM.pk_tcourseallocid
                      WHERE TM.fk_employeeid = ? AND TM.fk_sessionid = IG.fk_sessionid
                        AND TM.fk_collegeid = S.fk_collegeid AND TM.fk_degreeid = IG.fk_degreeid
                        AND TD.fk_courseid = IG.fk_courseid AND ISNULL(TD.Isactive, 1) = 1
                  )
            """, [session_id, emp_id])
            for r in ig_rows:
                if SmartDeskModel.is_research_guide_course(r['coursecode'], r['is_research']):
                    if int(r['sid']) not in adv_sids_reg:
                        continue
                cid = int(r['cid'])
                entry = counts.setdefault(cid, {'reg': 0, 'addwith': 0, 'igrade': 0, 'total': 0})
                entry['igrade'] += 1
        except Exception:
            pass

        for entry in counts.values():
            entry['total'] = entry['reg'] + entry['addwith'] + entry['igrade']
        return counts

    @staticmethod
    def get_teacher_course_reg_approvals(emp_id, session_id, course_id=0, status_filter='pending'):
        """Fetch student course registrations for courses taught by emp_id across all locations."""
        if not emp_id or not session_id:
            return []
        params = [session_id, emp_id]
        crs_sql = ""
        if course_id:
            crs_sql = " AND A.fk_courseid = ?"
            params.append(int(course_id))

        rows = DB.fetch_all(f"""
            SELECT TOP 500
                A.Pk_stucourseallocid AS alloc_id,
                A.fk_sturegid AS sid,
                A.fk_courseid AS course_id,
                A.fk_exconfigid AS exconfig_id,
                COALESCE(NULLIF(LTRIM(RTRIM(S.enrollmentno)), ''), NULLIF(LTRIM(RTRIM(S.AdmissionNo)), '')) AS enrollmentno,
                LTRIM(RTRIM(ISNULL(S.fullname, ''))) AS fullname,
                LTRIM(RTRIM(ISNULL(COL.collegename, ''))) AS collegename,
                LTRIM(RTRIM(ISNULL(DEG.degreename, ''))) AS degreename,
                LTRIM(RTRIM(ISNULL(SEM.semester_roman, ''))) AS semester_roman,
                LTRIM(RTRIM(ISNULL(C.coursecode, ''))) AS coursecode,
                LTRIM(RTRIM(ISNULL(C.coursename, ''))) AS coursename,
                ISNULL(C.IsResearch, 0) AS is_research,
                ISNULL(A.crhrth1, ISNULL(A.crhrth, ISNULL(C.crhr_theory, 0))) AS crhr_th,
                ISNULL(A.crhrpr1, ISNULL(A.crhrpr, ISNULL(C.crhr_practical, 0))) AS crhr_pr,
                APP.Pk_stucoursealloc_staffid AS staff_pk,
                CASE
                    WHEN ISNULL(TRY_CONVERT(INT, APP.Teacher_AprrovalStatus), 0) > 0
                      OR UPPER(LTRIM(RTRIM(ISNULL(CONVERT(VARCHAR(20), APP.Teacher_AprrovalStatus), '')))) IN ('A', 'Y', 'YES', 'APPROVED')
                    THEN 1 ELSE 0
                END AS is_approved,
                LTRIM(RTRIM(ISNULL(CONVERT(VARCHAR(500), APP.Remarks_by_teach), ''))) AS remarks,
                APP.lastupdated_teacher
            FROM SMS_StuCourseAllocation A
            INNER JOIN SMS_Student_Mst S ON S.pk_sid = A.fk_sturegid
            INNER JOIN SMS_Course_Mst C ON C.pk_courseid = A.fk_courseid
            LEFT JOIN SMS_College_Mst COL ON COL.pk_collegeid = S.fk_collegeid
            LEFT JOIN SMS_DegreeCycle_Mst DC ON DC.pk_degreecycleid = A.fk_degreecycleid
            LEFT JOIN SMS_Degree_Mst DEG ON DEG.pk_degreeid = COALESCE(DC.fk_degreeid, S.fk_degreeid)
            LEFT JOIN SMS_Semester_Mst SEM ON SEM.pk_semesterid = DC.fk_semesterid
            LEFT JOIN SMS_StuCourseAllocation_Approval_staffwise APP
                ON APP.fk_sturegid = A.fk_sturegid
               AND APP.fk_courseid = A.fk_courseid
               AND APP.fk_exconfigid = A.fk_exconfigid
            WHERE A.fk_dgacasessionid = ?
              AND ISNULL(S.IsRegCancel, 0) = 0
              AND EXISTS (
                  SELECT 1 FROM SMS_TCourseAlloc_Mst TM
                  INNER JOIN SMS_TCourseAlloc_Dtl TD ON TD.fk_tcourseallocid = TM.pk_tcourseallocid
                  WHERE TM.fk_employeeid = ? AND TM.fk_sessionid = A.fk_dgacasessionid
                    AND TD.fk_courseid = A.fk_courseid AND ISNULL(TD.Isactive, 1) = 1
                    AND (TM.fk_collegeid = S.fk_collegeid OR TM.fk_exconfigid = A.fk_exconfigid)
              )
              {crs_sql}
            ORDER BY C.coursecode, COL.collegename, S.fullname, S.enrollmentno
        """, params)

        # Filter 599/699/IsResearch rows strictly to this guide's Major Advisees
        if any(SmartDeskModel.is_research_guide_course(r.get('coursecode'), r.get('is_research')) for r in rows):
            adv_sids_r = SmartDeskModel.get_advisor_student_ids(emp_id)
            rows = [
                r for r in rows
                if (not SmartDeskModel.is_research_guide_course(r.get('coursecode'), r.get('is_research')))
                or (int(r['sid']) in adv_sids_r)
            ]

        if status_filter == 'pending':
            return [r for r in rows if not r['is_approved']]
        if status_filter == 'approved':
            return [r for r in rows if r['is_approved']]
        return rows

    @staticmethod
    def save_teacher_course_reg_approvals(alloc_ids, approve_flag, remarks_map, teacher_emp_id, user_id, is_admin=False):
        """
        Writes Teacher_AprrovalStatus / Remarks_by_teach / fk_Teaid / lastupdated_teacher into
        SMS_StuCourseAllocation_Approval_staffwise (100% identical to TeacherApprovalModel.save_approvals).
        """
        clean_ids = [safe_int(x, 0) for x in (alloc_ids or []) if safe_int(x, 0) > 0]
        if not clean_ids:
            return 0

        is_app = 1 if approve_flag else 0
        adv_sids_save = SmartDeskModel.get_advisor_student_ids(teacher_emp_id) if (teacher_emp_id and not is_admin) else None
        updated = 0
        for aid in clean_ids:
            alloc = DB.fetch_one("""
                SELECT A.*, S.fk_collegeid,
                       LTRIM(RTRIM(ISNULL(C.coursecode, ''))) AS coursecode,
                       ISNULL(C.IsResearch, 0) AS is_research
                FROM SMS_StuCourseAllocation A
                INNER JOIN SMS_Student_Mst S ON S.pk_sid = A.fk_sturegid
                INNER JOIN SMS_Course_Mst C ON C.pk_courseid = A.fk_courseid
                WHERE A.Pk_stucourseallocid = ?
            """, [aid])
            if not alloc:
                continue

            # OWASP A01: ensure teacher is actually assigned to this course (and Major Advisor for 599/699) unless admin
            if not is_admin:
                assigned = DB.fetch_scalar("""
                    SELECT TOP 1 1 FROM SMS_TCourseAlloc_Mst TM
                    INNER JOIN SMS_TCourseAlloc_Dtl TD ON TD.fk_tcourseallocid = TM.pk_tcourseallocid
                    WHERE TM.fk_employeeid = ? AND TM.fk_sessionid = ? AND TD.fk_courseid = ?
                      AND ISNULL(TD.Isactive, 1) = 1
                """, [teacher_emp_id, alloc['fk_dgacasessionid'], alloc['fk_courseid']])
                if not assigned:
                    continue
                if SmartDeskModel.is_research_guide_course(alloc['coursecode'], alloc['is_research']):
                    if int(alloc['fk_sturegid']) not in (adv_sids_save or set()):
                        continue

            rem = safe_str((remarks_map or {}).get(str(aid), ''), 300)
            exists = DB.fetch_one("""
                SELECT Pk_stucoursealloc_staffid
                FROM SMS_StuCourseAllocation_Approval_staffwise
                WHERE fk_sturegid = ? AND fk_courseid = ? AND fk_exconfigid = ?
            """, [alloc['fk_sturegid'], alloc['fk_courseid'], alloc['fk_exconfigid']])

            if exists:
                DB.execute("""
                    UPDATE SMS_StuCourseAllocation_Approval_staffwise
                    SET Teacher_AprrovalStatus = ?,
                        Remarks_by_teach = ?,
                        fk_Teaid = ?,
                        Lastupdatedby = ?,
                        lastupdated = GETDATE(),
                        lastupdated_teacher = GETDATE()
                    WHERE Pk_stucoursealloc_staffid = ?
                """, [is_app, rem, teacher_emp_id or user_id, user_id, exists['Pk_stucoursealloc_staffid']])
            else:
                DB.execute("""
                    INSERT INTO SMS_StuCourseAllocation_Approval_staffwise (
                        fk_sturegid, fk_courseid, fk_degreecycleid_alloc, fk_degreecycleid,
                        fk_dgacasessionid_alloc, fk_dgacasessionid, fk_exconfigid,
                        Teacher_AprrovalStatus, Remarks_by_teach, fk_Teaid,
                        Lastupdatedby, lastupdated, lastupdated_teacher, fk_stucourseallocid
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, GETDATE(), GETDATE(), ?)
                """, [
                    alloc['fk_sturegid'], alloc['fk_courseid'],
                    alloc.get('fk_degreecycleid_alloc'), alloc.get('fk_degreecycleid'),
                    alloc.get('fk_dgacasessionid_alloc'), alloc.get('fk_dgacasessionid'),
                    alloc.get('fk_exconfigid'),
                    is_app, rem, teacher_emp_id or user_id, user_id, alloc['Pk_stucourseallocid'],
                ])
            updated += 1
        return updated

    @staticmethod
    def get_teacher_addwith_and_igrade(emp_id, session_id, user_id='', course_id=0):
        """Fetch pending & processed Add/Withdrawal and I-Grade requests via exact classic models."""
        target_uid = SmartDeskExtModel._resolve_user_id_for_emp(emp_id, user_id)
        f = {'session_id': session_id}
        aw_pend = AddWithModel.get_teacher_requests(f, target_uid, processed=False) if target_uid else []
        aw_done = AddWithModel.get_teacher_requests(f, target_uid, processed=True) if target_uid else []
        ig_pend = IGradeModel.get_teacher_requests(f, target_uid, processed=False) if target_uid else []
        ig_done = IGradeModel.get_teacher_requests(f, target_uid, processed=True) if target_uid else []
        if course_id:
            cid = int(course_id)
            aw_pend = [r for r in aw_pend if int(r.get('fk_courseid') or 0) == cid]
            aw_done = [r for r in aw_done if int(r.get('fk_courseid') or 0) == cid]
            ig_pend = [r for r in ig_pend if int(r.get('fk_courseid') or 0) == cid]
            ig_done = [r for r in ig_done if int(r.get('fk_courseid') or 0) == cid]
        return {
            'aw_pending': aw_pend,
            'aw_processed': aw_done[:60],
            'ig_pending': ig_pend,
            'ig_processed': ig_done[:60],
        }

    # ==================================================================
    # 2. SPECIAL MARKS ENTRY (I-GRADE, SUPPLE, REVAL, REVISED, NCC/NSS)
    # ==================================================================
    @staticmethod
    def _teacher_course_scope(emp_id, session_id, course_id, is_admin=False):
        """Return teacher's allowed (college_id, degree_id, semester_id) slice set or None if admin."""
        if is_admin:
            return None
        rows = DB.fetch_all("""
            SELECT DISTINCT tm.fk_collegeid, tm.fk_degreeid, tm.fk_semesterid
            FROM SMS_TCourseAlloc_Mst tm
            INNER JOIN SMS_TCourseAlloc_Dtl td ON td.fk_tcourseallocid = tm.pk_tcourseallocid
            WHERE tm.fk_employeeid = ? AND tm.fk_sessionid = ? AND td.fk_courseid = ?
              AND ISNULL(td.Isactive, 1) = 1
        """, [emp_id, session_id, course_id])
        return {(int(r['fk_collegeid']), int(r['fk_degreeid']), int(r['fk_semesterid'])) for r in rows}

    @staticmethod
    def get_special_marks_counts(emp_id, session_id, course_id, is_admin=False):
        """Fast counts of eligible students across all 5 special marks categories for a course."""
        scope = SmartDeskExtModel._teacher_course_scope(emp_id, session_id, course_id, is_admin=is_admin)
        res = {'igrade': 0, 'supplementary': 0, 'reval': 0, 'revised': 0, 'ncc_nss': 0, 'total': 0}
        if not is_admin and not scope:
            return res

        rows = DB.fetch_all("""
            SELECT A.Pk_stucourseallocid, A.fk_sturegid, S.fk_collegeid, DC.fk_degreeid, DC.fk_semesterid,
                   ISNULL(A.Is_Igrade, 0) AS is_ig_col,
                   ISNULL(A.IsSupplementary, 0) AS is_sup,
                   ISNULL(A.IsSummer, 0) AS is_sum,
                   ISNULL(A.IsRevised, 0) AS is_rev,
                   ISNULL(C.isNC, 0) AS is_nc,
                   UPPER(LTRIM(RTRIM(ISNULL(C.coursecode, '')))) AS ccode,
                   CASE WHEN EXISTS (
                       SELECT 1 FROM SMS_Igrade_Mst IG
                       WHERE IG.fk_Stid = A.fk_sturegid AND IG.fk_courseid = A.fk_courseid
                         AND IG.fk_sessionid = A.fk_dgacasessionid
                         AND LTRIM(RTRIM(ISNULL(IG.app_type, 'I'))) = 'I'
                         AND ISNULL(IG.Is_finalApproved, 0) = 1
                   ) THEN 1 ELSE 0 END AS is_ig_mst,
                   CASE WHEN EXISTS (
                       SELECT 1 FROM sms_stuexammarks_dtl_reval RV WHERE RV.fk_stucourseallocid = A.Pk_stucourseallocid
                   ) OR EXISTS (
                       SELECT 1 FROM SMS_StuExamMarks_Dtl MD WHERE MD.fk_stucourseallocid = A.Pk_stucourseallocid AND ISNULL(MD.IsRe_EvalSaved, 0) = 1
                   ) THEN 1 ELSE 0 END AS has_reval,
                   CASE WHEN EXISTS (
                       SELECT 1 FROM sms_stuexammarks_dtl_revised RV2 WHERE RV2.fk_stucourseallocid = A.Pk_stucourseallocid
                   ) THEN 1 ELSE 0 END AS has_rev_tbl,
                   CASE WHEN EXISTS (
                       SELECT 1 FROM SMS_ExamGrading EG WHERE EG.fk_courseallocationid = A.Pk_stucourseallocid
                   ) THEN 1 ELSE 0 END AS has_grading
            FROM SMS_StuCourseAllocation A
            INNER JOIN SMS_Student_Mst S ON S.pk_sid = A.fk_sturegid
            INNER JOIN SMS_DegreeCycle_Mst DC ON DC.pk_degreecycleid = A.fk_degreecycleid
            INNER JOIN SMS_Course_Mst C ON C.pk_courseid = A.fk_courseid
            WHERE A.fk_courseid = ? AND A.fk_dgacasessionid = ? AND ISNULL(S.IsRegCancel, 0) = 0
        """, [course_id, session_id])

        # For 599/699/IsResearch courses, filter special marks counts strictly to this guide's advisees
        adv_sids_sp = None
        if emp_id and not is_admin:
            c_meta = DB.fetch_one("SELECT LTRIM(RTRIM(ISNULL(coursecode, ''))) AS coursecode, ISNULL(IsResearch, 0) AS is_research FROM SMS_Course_Mst WHERE pk_courseid = ?", [course_id])
            if c_meta and SmartDeskModel.is_research_guide_course(c_meta['coursecode'], c_meta['is_research']):
                adv_sids_sp = SmartDeskModel.get_advisor_student_ids(emp_id)

        for r in rows:
            if adv_sids_sp is not None and int(r.get('fk_sturegid') or r.get('pk_sid') or 0) not in adv_sids_sp:
                continue
            if scope is not None:
                # Match on (college, degree) — PG courses may roll across odd/even semesters
                cd_match = any((c == int(r['fk_collegeid']) and d == int(r['fk_degreeid'])) for (c, d, _s) in scope)
                if not cd_match:
                    continue
            if r['is_ig_col'] or r['is_ig_mst']:
                res['igrade'] += 1
            if r['is_sup'] or r['is_sum']:
                res['supplementary'] += 1
            if r['has_reval']:
                res['reval'] += 1
            if r['is_rev'] or r['has_rev_tbl']:
                res['revised'] += 1
            cc = r['ccode'] or ''
            if r['has_grading'] or r['is_nc'] or 'NCC' in cc or 'NSS' in cc:
                res['ncc_nss'] += 1

        res['total'] = res['igrade'] + res['supplementary'] + res['reval'] + res['revised'] + res['ncc_nss']
        return res

    @staticmethod
    def get_special_marks_data(emp_id, session_id, course_id, stype='igrade', show_all_for_edit=False, is_admin=False):
        """
        Unified Special Marks dataset across all locations for one course:
          stype in ('igrade', 'supplementary', 'reval', 'revised', 'ncc_nss')
        Matches the exact column mappings, lock rules, and tables of the 5 classic modules.
        """
        stype = (stype or 'igrade').strip().lower()
        if stype not in ('igrade', 'supplementary', 'reval', 'revised', 'ncc_nss'):
            stype = 'igrade'

        course = DB.fetch_one("""
            SELECT pk_courseid, LTRIM(RTRIM(coursecode)) AS coursecode,
                   LTRIM(RTRIM(coursename)) AS coursename,
                   ISNULL(crhr_theory, 0) AS crhr_theory, ISNULL(crhr_practical, 0) AS crhr_practical,
                   ISNULL(isNC, 0) AS is_nc, ISNULL(IsResearch, 0) AS is_research
            FROM SMS_Course_Mst WHERE pk_courseid = ?
        """, [course_id])
        if not course:
            return {'error': 'Course not found.'}

        scope = SmartDeskExtModel._teacher_course_scope(emp_id, session_id, course_id, is_admin=is_admin)
        if not is_admin and not scope:
            return {'error': 'You are not assigned to this course for this academic session.'}

        # Filter clause matching the exact classic module for each stype
        extra_where = ""
        if stype == 'igrade':
            extra_where = """ AND (
                ISNULL(A.Is_Igrade, 0) = 1
                OR EXISTS (
                    SELECT 1 FROM SMS_Igrade_Mst IG
                    WHERE IG.fk_Stid = A.fk_sturegid AND IG.fk_courseid = A.fk_courseid
                      AND IG.fk_sessionid = A.fk_dgacasessionid
                      AND LTRIM(RTRIM(ISNULL(IG.app_type, 'I'))) = 'I'
                      AND ISNULL(IG.Is_finalApproved, 0) = 1
                )
            )"""
        elif stype == 'supplementary':
            extra_where = " AND (ISNULL(A.IsSupplementary, 0) = 1 OR ISNULL(A.IsSummer, 0) = 1)"
        elif stype == 'revised' and not show_all_for_edit:
            extra_where = """ AND (
                ISNULL(A.IsRevised, 0) = 1
                OR EXISTS (SELECT 1 FROM sms_stuexammarks_dtl_revised RV WHERE RV.fk_stucourseallocid = A.Pk_stucourseallocid)
            )"""
        elif stype == 'reval' and not show_all_for_edit:
            # Show already re-evaluated students, OR if none yet, show all locked students in the course so teacher can unlock & re-evaluate
            has_any_reval = DB.fetch_scalar("""
                SELECT TOP 1 1
                FROM SMS_StuCourseAllocation A
                WHERE A.fk_courseid = ? AND A.fk_dgacasessionid = ?
                  AND (EXISTS (SELECT 1 FROM sms_stuexammarks_dtl_reval RV WHERE RV.fk_stucourseallocid = A.Pk_stucourseallocid)
                       OR EXISTS (SELECT 1 FROM SMS_StuExamMarks_Dtl D WHERE D.fk_stucourseallocid = A.Pk_stucourseallocid AND ISNULL(D.IsRe_EvalSaved, 0) = 1))
            """, [course_id, session_id])
            if has_any_reval:
                extra_where = """ AND (
                    EXISTS (SELECT 1 FROM sms_stuexammarks_dtl_reval RV WHERE RV.fk_stucourseallocid = A.Pk_stucourseallocid)
                    OR EXISTS (SELECT 1 FROM SMS_StuExamMarks_Dtl D WHERE D.fk_stucourseallocid = A.Pk_stucourseallocid AND ISNULL(D.IsRe_EvalSaved, 0) = 1)
                )"""

        raw_students = DB.fetch_all(f"""
            SELECT A.Pk_stucourseallocid AS alloc_id, S.pk_sid AS student_id,
                   LTRIM(RTRIM(COALESCE(NULLIF(S.enrollmentno, ''), NULLIF(S.AdmissionNo, ''), ''))) AS enrollmentno,
                   UPPER(LTRIM(RTRIM(ISNULL(S.fullname, '')))) AS fullname,
                   S.fk_collegeid AS college_id,
                   LTRIM(RTRIM(ISNULL(COL.collegename, ''))) AS collegename,
                   DC.fk_degreeid AS degree_id,
                   LTRIM(RTRIM(ISNULL(DEG.degreename, ''))) AS degreename,
                   ISNULL(DEG.fk_degreetypeid, 0) AS degreetype_id,
                   DC.fk_semesterid AS semester_id,
                   LTRIM(RTRIM(ISNULL(SEM.semester_roman, ''))) AS semester_roman,
                   A.fk_exconfigid AS exconfig_id,
                   ISNULL(A.crhrth1, ISNULL(A.crhrth, ISNULL(C.crhr_theory, 0))) AS crhr_th,
                   ISNULL(A.crhrpr1, ISNULL(A.crhrpr, ISNULL(C.crhr_practical, 0))) AS crhr_pr
            FROM SMS_StuCourseAllocation A
            INNER JOIN SMS_Student_Mst S ON S.pk_sid = A.fk_sturegid
            INNER JOIN SMS_DegreeCycle_Mst DC ON DC.pk_degreecycleid = A.fk_degreecycleid
            INNER JOIN SMS_Course_Mst C ON C.pk_courseid = A.fk_courseid
            LEFT JOIN SMS_College_Mst COL ON COL.pk_collegeid = S.fk_collegeid
            LEFT JOIN SMS_Degree_Mst DEG ON DEG.pk_degreeid = DC.fk_degreeid
            LEFT JOIN SMS_Semester_Mst SEM ON SEM.pk_semesterid = DC.fk_semesterid
            WHERE A.fk_courseid = ? AND A.fk_dgacasessionid = ?
              AND ISNULL(S.IsRegCancel, 0) = 0
              {extra_where}
            ORDER BY COL.collegename, DEG.degreename, S.fullname, S.enrollmentno
        """, [course_id, session_id])

        if scope is not None:
            raw_students = [
                s for s in raw_students
                if any(c == int(s['college_id']) and d == int(s['degree_id']) for (c, d, _sm) in scope)
            ]

        # For 599 (M.Sc. Research) & 699 (Ph.D. Research), strictly filter to this guide's Major Advisees
        if emp_id and not is_admin and SmartDeskModel.is_research_guide_course(course.get('coursecode'), course.get('is_research')):
            adv_sids_spd = SmartDeskModel.get_advisor_student_ids(emp_id)
            raw_students = [s for s in raw_students if int(s['student_id']) in adv_sids_spd]

        # ---- Special branch: NCC / NSS Grading (SMS_ExamGrading) ----
        if stype == 'ncc_nss':
            deg_ids = sorted({int(s['degree_id']) for s in raw_students})
            deg_emap = {}
            for did in deg_ids:
                ex = DB.fetch_one("""
                    SELECT TOP 1 M.pk_dgexammapid, LTRIM(RTRIM(E.exam)) AS exam
                    FROM SMS_DgExamWei_WithCourse W
                    INNER JOIN SMS_DgExam_Mst M ON W.fk_dgexammapid = M.pk_dgexammapid
                    INNER JOIN SMS_Exam_Mst E ON M.fk_examid = E.pk_examid
                    WHERE W.fk_courseid = ? AND M.fk_acasessionid_from = ? AND M.fk_degreeid = ?
                      AND ISNULL(E.isinternal, 0) = 1
                    ORDER BY E.examorder, M.pk_dgexammapid
                """, [course_id, session_id, did]) or DB.fetch_one("""
                    SELECT TOP 1 M.pk_dgexammapid, LTRIM(RTRIM(E.exam)) AS exam
                    FROM SMS_DgExam_Mst M
                    INNER JOIN SMS_Exam_Mst E ON M.fk_examid = E.pk_examid
                    WHERE M.fk_acasessionid_from = ? AND M.fk_degreeid = ?
                      AND ISNULL(E.isinternal, 0) = 1 AND ISNULL(E.ispractical, 0) = 1
                    ORDER BY E.examorder, M.pk_dgexammapid
                """, [session_id, did])
                if ex:
                    deg_emap[did] = int(ex['pk_dgexammapid'])

            existing_map = {}
            sids = [int(s['student_id']) for s in raw_students]
            if sids:
                ph = ','.join(['?'] * len(sids))
                for g in DB.fetch_all(f"""
                    SELECT PK_GradingID, fk_sturegid, fk_degreeid, semesterid, fk_examconfigid,
                           gradeid, fk_dgexamid, ISNULL(IsLocked, 0) AS IsLocked,
                           ISNULL(IsHODApproval, 0) AS IsHODApproval,
                           ISNULL(IsRegistrarApproval, 0) AS IsRegistrarApproval
                    FROM SMS_ExamGrading
                    WHERE fk_courseid = ? AND fk_sturegid IN ({ph})
                """, [course_id] + sids):
                    key = (int(g['fk_sturegid']), int(g['fk_degreeid']), int(g['semesterid']), int(g['fk_examconfigid'] or 0))
                    existing_map[key] = g

            students_out = []
            any_unlocked = False
            for s in raw_students:
                key = (int(s['student_id']), int(s['degree_id']), int(s['semester_id']), int(s['exconfig_id'] or 0))
                g = existing_map.get(key)
                locked = bool(g and (g['IsLocked'] or g['IsHODApproval'] or g['IsRegistrarApproval']))
                if not locked:
                    any_unlocked = True
                students_out.append({
                    **s,
                    'emap_id': deg_emap.get(int(s['degree_id']), 0),
                    'grade_id': str(g['gradeid']) if (g and g.get('gradeid')) else '1',
                    'grade_name': NCC_GRADE_MAP.get(g['gradeid'], '') if (g and g.get('gradeid')) else '',
                    'saved': bool(g),
                    'is_locked': locked,
                    'hod_approved': bool(g and g['IsHODApproval']),
                    'reg_approved': bool(g and g['IsRegistrarApproval']),
                })
            return {
                'course': course,
                'stype': 'ncc_nss',
                'grades': NCC_NSS_GRADES,
                'students': students_out,
                'logical_columns': [],
                'any_unlocked': any_unlocked,
                'all_locked': bool(students_out and not any_unlocked),
            }

        # ---- Numeric / Research Marks branches (igrade, supplementary, reval, revised) ----
        deg_ids = sorted({int(s['degree_id']) for s in raw_students})
        logical_cols_map = OrderedDict()
        deg_col_specs = {}  # (degree_id, exam_id) -> {emap_id, max_val, is_grade_only}

        for did in deg_ids:
            # For reval/supplementary/revised UG, include internal exams (and external if configured & internal empty)
            ex_rows = DB.fetch_all("""
                SELECT DISTINCT M.pk_dgexammapid, E.pk_examid, LTRIM(RTRIM(E.exam)) AS exam,
                       ISNULL(W.maxmarks_th, 0) AS maxmarks_th, ISNULL(W.maxmarks_pr, 0) AS maxmarks_pr,
                       E.istheory, E.ispractical, E.isinternal, E.examorder
                FROM SMS_DgExamWei_WithCourse W
                INNER JOIN SMS_DgExam_Mst M ON W.fk_dgexammapid = M.pk_dgexammapid
                INNER JOIN SMS_Exam_Mst E ON M.fk_examid = E.pk_examid
                WHERE W.fk_courseid = ? AND M.fk_acasessionid_from = ? AND M.fk_degreeid = ?
                  AND ISNULL(E.isinternal, 0) = 1
                ORDER BY E.examorder, M.pk_dgexammapid
            """, [course_id, session_id, did])

            added_for_deg = False
            for ex in ex_rows:
                mv_raw = ex['maxmarks_th'] if ex['istheory'] else ex['maxmarks_pr']
                if float(mv_raw or 0) > 0:
                    mv = int(mv_raw) if float(mv_raw).is_integer() else float(mv_raw)
                    ex_id = int(ex['pk_examid'])
                    deg_col_specs[(did, ex_id)] = {
                        'emap_id': int(ex['pk_dgexammapid']),
                        'max_val': mv,
                        'is_grade_only': False,
                    }
                    if ex_id not in logical_cols_map:
                        logical_cols_map[ex_id] = {
                            'exam_id': ex_id, 'name': ex['exam'], 'max_val': mv, 'is_grade_only': False,
                        }
                    added_for_deg = True

            if (course.get('is_research') or not added_for_deg) and ex_rows:
                final_ex = next((e for e in ex_rows if e['pk_examid'] == 15 or 'final' in (e['exam'] or '').lower()), ex_rows[-1])
                ex_id = int(final_ex['pk_examid'])
                deg_col_specs[(did, ex_id)] = {
                    'emap_id': int(final_ex['pk_dgexammapid']),
                    'max_val': 0,
                    'is_grade_only': True,
                }
                if ex_id not in logical_cols_map:
                    logical_cols_map[ex_id] = {
                        'exam_id': ex_id, 'name': final_ex['exam'], 'max_val': 0, 'is_grade_only': True,
                    }

        logical_cols = list(logical_cols_map.values())
        grades = DB.fetch_all("SELECT pk_marksgradeid AS id, LTRIM(RTRIM(marksgrade)) AS name FROM SMS_MarksGrade_Mst ORDER BY gradeorder")

        alloc_ids = [int(s['alloc_id']) for s in raw_students]
        marks_by_alloc = {}
        reval_orig_by_alloc = {}
        if alloc_ids:
            ph = ','.join(['?'] * len(alloc_ids))
            for m in DB.fetch_all(f"""
                SELECT fk_stucourseallocid, fk_dgexammapid, marks_obt, maxmarks,
                       fk_gradeid, ResearchGradePoints,
                       isabsentt, LTRIM(RTRIM(ISNULL(absentt, ''))) AS absentt,
                       isStudentMarksLocked, islocked, islockedbyHOD,
                       IsApprovedByHOD, IsApprovedByDeanPGS, IsApprovedByCOE, IsApprovedByRegistrar,
                       ISNULL(Is_IgradeMarksFeed, 0) AS Is_IgradeMarksFeed,
                       ISNULL(IsSupplySummerMarksFeed, 0) AS IsSupplySummerMarksFeed,
                       ISNULL(IsRe_EvalSaved, 0) AS IsRe_EvalSaved,
                       ISNULL(IsRevisedMarksFeed, 0) AS IsRevisedMarksFeed,
                       ISNULL(IsRevisedMarksFeedPGPHD, 0) AS IsRevisedMarksFeedPGPHD
                FROM SMS_StuExamMarks_Dtl
                WHERE fk_stucourseallocid IN ({ph})
            """, alloc_ids):
                marks_by_alloc.setdefault(int(m['fk_stucourseallocid']), {})[int(m['fk_dgexammapid'])] = m

            if stype in ('reval', 'revised'):
                arch_tbl = 'sms_stuexammarks_dtl_reval' if stype == 'reval' else 'sms_stuexammarks_dtl_revised'
                try:
                    for am in DB.fetch_all(f"""
                        SELECT fk_stucourseallocid, fk_dgexammapid, marks_obt
                        FROM {arch_tbl}
                        WHERE fk_stucourseallocid IN ({ph})
                    """, alloc_ids):
                        reval_orig_by_alloc.setdefault(int(am['fk_stucourseallocid']), {})[int(am['fk_dgexammapid'])] = am.get('marks_obt')
                except Exception:
                    pass

        students_out = []
        any_unlocked = False
        any_locked = False
        for s in raw_students:
            aid = int(s['alloc_id'])
            did = int(s['degree_id'])
            alloc_m = marks_by_alloc.get(aid, {})
            cells = {}
            s_locked = False
            has_marks = False
            row_tot = 0.0

            for lcol in logical_cols:
                ex_id = lcol['exam_id']
                spec = deg_col_specs.get((did, ex_id))
                if not spec:
                    cells[str(ex_id)] = {'applicable': False}
                    continue
                emap_id = spec['emap_id']
                m = alloc_m.get(emap_id)
                if m:
                    has_marks = True
                    abs_ch = (m.get('absentt') or '').strip().upper()
                    is_abs = bool(m.get('isabsentt')) or abs_ch in ('A', 'N')
                    abs_code = 'N' if abs_ch == 'N' else ('A' if is_abs else '0')
                    col_locked = bool(
                        m.get('isStudentMarksLocked') or m.get('islocked')
                        or m.get('islockedbyHOD') or m.get('IsApprovedByHOD')
                        or m.get('IsApprovedByDeanPGS') or m.get('IsApprovedByCOE')
                        or m.get('IsApprovedByRegistrar')
                    )
                    if col_locked:
                        s_locked = True
                        any_locked = True
                    else:
                        any_unlocked = True

                    if spec['is_grade_only']:
                        rgp = m.get('ResearchGradePoints')
                        val_str = str(int(rgp)) if rgp is not None else str(int(s.get('crhr_th') or 0))
                    else:
                        vr = m.get('marks_obt')
                        val_str = ''
                        if vr is not None and abs_code == '0':
                            fv = float(vr)
                            row_tot += fv
                            val_str = str(int(fv)) if fv.is_integer() else f"{fv:.2f}".rstrip('0').rstrip('.')
                    cells[str(ex_id)] = {
                        'applicable': True,
                        'emap_id': emap_id,
                        'max_val': spec['max_val'],
                        'is_grade_only': spec['is_grade_only'],
                        'val': val_str,
                        'absent': abs_code != '0',
                        'absent_code': abs_code,
                        'grade_id': str(m['fk_gradeid']) if m.get('fk_gradeid') else '1',
                        'locked': col_locked,
                        'archived_val': reval_orig_by_alloc.get(aid, {}).get(emap_id),
                    }
                else:
                    any_unlocked = True
                    cells[str(ex_id)] = {
                        'applicable': True,
                        'emap_id': emap_id,
                        'max_val': spec['max_val'],
                        'is_grade_only': spec['is_grade_only'],
                        'val': str(int(s.get('crhr_th') or 0)) if spec['is_grade_only'] else '',
                        'absent': False,
                        'absent_code': '0',
                        'grade_id': '1',
                        'locked': False,
                        'archived_val': None,
                    }

            students_out.append({
                **s,
                'is_pg': int(s['degreetype_id'] or 0) != 3,
                'cells': cells,
                'is_locked': s_locked,
                'has_marks': has_marks,
                'row_total': int(row_tot) if float(row_tot).is_integer() else round(row_tot, 2),
            })

        return {
            'course': course,
            'stype': stype,
            'logical_columns': logical_cols,
            'grades': grades,
            'students': students_out,
            'any_unlocked': any_unlocked,
            'any_locked': any_locked,
            'all_locked': bool(students_out and any_locked and not any_unlocked),
        }

    @staticmethod
    def unlock_special_marks(emp_id, user_id, session_id, course_id, stype, alloc_ids, is_admin=False):
        """
        Unlock special marks for re-entry (matching classic I-Grade / Re-Evaluation / Revised unlock logic).
        For Re-Evaluation & Revised, archives original marks into sms_stuexammarks_dtl_reval / _revised first!
        """
        stype = (stype or '').strip().lower()
        if stype not in ('igrade', 'reval', 'revised'):
            return 0, 'Unlock is supported for I-Grade, Re-Evaluation, and Revised marks.'

        scope = SmartDeskExtModel._teacher_course_scope(emp_id, session_id, course_id, is_admin=is_admin)
        if not is_admin and not scope:
            return 0, 'Unauthorized: you are not assigned to this course.'

        clean_aids = [safe_int(x, 0) for x in (alloc_ids or []) if safe_int(x, 0) > 0]
        if not clean_aids:
            return 0, 'No student records selected to unlock.'

        unlocked = 0
        for aid in clean_aids:
            a_row = DB.fetch_one("""
                SELECT A.Pk_stucourseallocid, A.fk_courseid, S.fk_collegeid, DC.fk_degreeid
                FROM SMS_StuCourseAllocation A
                INNER JOIN SMS_Student_Mst S ON S.pk_sid = A.fk_sturegid
                INNER JOIN SMS_DegreeCycle_Mst DC ON DC.pk_degreecycleid = A.fk_degreecycleid
                WHERE A.Pk_stucourseallocid = ? AND A.fk_courseid = ? AND A.fk_dgacasessionid = ?
            """, [aid, course_id, session_id])
            if not a_row:
                continue
            if scope is not None and not any(c == int(a_row['fk_collegeid']) and d == int(a_row['fk_degreeid']) for (c, d, _sm) in scope):
                continue

            existing_rows = DB.fetch_all("""
                SELECT D.Pk_Stumarksdtlid, D.fk_dgexammapid, D.marks_obt, D.maxmarks,
                       D.fk_gradeid, D.isabsentt, D.absentt, D.minmarks
                FROM SMS_StuExamMarks_Dtl D
                INNER JOIN SMS_DgExam_Mst M ON M.pk_dgexammapid = D.fk_dgexammapid
                INNER JOIN SMS_Exam_Mst E ON E.pk_examid = M.fk_examid
                WHERE D.fk_stucourseallocid = ? AND ISNULL(E.isinternal, 0) = 1
            """, [aid])

            for ex in existing_rows:
                if stype in ('reval', 'revised'):
                    arch_tbl = 'sms_stuexammarks_dtl_reval' if stype == 'reval' else 'sms_stuexammarks_dtl_revised'
                    arch_exists = DB.fetch_one(
                        f"SELECT Pk_Stumarksdtlid FROM {arch_tbl} WHERE fk_stucourseallocid = ? AND fk_dgexammapid = ?",
                        [aid, ex['fk_dgexammapid']],
                    )
                    if not arch_exists:
                        DB.execute(f"""
                            INSERT INTO {arch_tbl}
                            (fk_stucourseallocid, fk_dgexammapid, marks_obt, maxmarks, fk_gradeid,
                             isabsentt, absentt, islocked, fk_userid, feeddate, minmarks, Ismarksfeed)
                            VALUES (?, ?, ?, ?, ?, ?, ?, 0, ?, GETDATE(), ?, 1)
                        """, [
                            aid, ex['fk_dgexammapid'], ex['marks_obt'], ex['maxmarks'],
                            ex['fk_gradeid'], ex['isabsentt'], ex['absentt'],
                            user_id, ex['minmarks'],
                        ])
                DB.execute("""
                    UPDATE SMS_StuExamMarks_Dtl
                    SET islocked = 0, isStudentMarksLocked = 0,
                        islockedbyHOD = 0, islockedbyCOE = 0, islockedbyRegistrar = 0,
                        IsApprovedByHOD = 0, IsApprovedByDeanPGS = 0,
                        IsApprovedByCOE = 0, IsApprovedByRegistrar = 0
                    WHERE Pk_Stumarksdtlid = ?
                """, [ex['Pk_Stumarksdtlid']])
                unlocked += 1
        return unlocked, f'Unlocked {unlocked} mark cell(s) cleanly for editing.'

    @staticmethod
    def save_special_marks(emp_id, user_id, session_id, course_id, stype, entries, submit_lock=False, is_admin=False):
        """
        Save/Submit special marks writing the EXACT same tables and feed flags as classic screens:
          - igrade        -> SMS_StuExamMarks_Dtl (Is_IgradeMarksFeed = 1)
          - supplementary -> SMS_StuExamMarks_Dtl (IsSupplySummerMarksFeed = 1)
          - reval         -> sms_stuexammarks_dtl_reval (Ismarksfeed = 1) + SMS_StuExamMarks_Dtl (IsRe_EvalSaved = 1)
          - revised       -> SMS_StuExamMarks_Dtl (IsRevisedMarksFeed = 1 [UG] / IsRevisedMarksFeedPGPHD = 1 [PG/PhD])
          - ncc_nss       -> SMS_ExamGrading (gradeid 1/2/4, IsLocked)
        """
        stype = (stype or 'igrade').strip().lower()
        data = SmartDeskExtModel.get_special_marks_data(
            emp_id, session_id, course_id, stype=stype, show_all_for_edit=True, is_admin=is_admin,
        )
        if data.get('error'):
            return 0, [data['error']]

        saved_cnt = 0
        errors = []
        is_sub = 1 if submit_lock else 0

        # ---- NCC/NSS Grading -> SMS_ExamGrading ----
        if stype == 'ncc_nss':
            stu_by_sid = {int(s['student_id']): s for s in data['students']}
            for ent in (entries or []):
                sid = safe_int(ent.get('student_id'), 0)
                s = stu_by_sid.get(sid)
                if not s or s['is_locked']:
                    continue
                status_v = str(ent.get('status') or '0').strip().upper()
                if status_v in ('A', 'N'):
                    continue
                gid = safe_int(ent.get('grade_id'), 0)
                if gid not in (1, 2, 4):
                    continue
                emap_id = int(s['emap_id'] or 0)
                if not emap_id:
                    continue
                existing = DB.fetch_one("""
                    SELECT PK_GradingID, IsHODApproval, IsRegistrarApproval
                    FROM SMS_ExamGrading
                    WHERE fk_sturegid = ? AND fk_degreeid = ? AND fk_courseid = ?
                      AND semesterid = ? AND fk_examconfigid = ?
                """, [sid, s['degree_id'], course_id, s['semester_id'], s['exconfig_id']])
                if existing:
                    if existing.get('IsHODApproval') or existing.get('IsRegistrarApproval'):
                        continue
                    DB.execute("""
                        UPDATE SMS_ExamGrading
                        SET fk_courseallocationid = ?, gradeid = ?, fk_dgexamid = ?,
                            IsLocked = ?, fk_modifieduserid = ?, modifieddate = GETDATE()
                        WHERE PK_GradingID = ?
                    """, [s['alloc_id'], gid, emap_id, is_sub, user_id, existing['PK_GradingID']])
                else:
                    DB.execute("""
                        INSERT INTO SMS_ExamGrading
                        (fk_sturegid, fk_degreeid, fk_courseid, semesterid, fk_courseallocationid,
                         fk_examconfigid, gradeid, fk_dgexamid, IsLocked, IsHODApproval, IsRegistrarApproval,
                         fk_inserteduserid, inserteddate, fk_modifieduserid, modifieddate)
                        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, 0, 0, ?, GETDATE(), ?, GETDATE())
                    """, [
                        sid, s['degree_id'], course_id, s['semester_id'], s['alloc_id'],
                        s['exconfig_id'], gid, emap_id, is_sub, user_id, user_id,
                    ])
                saved_cnt += 1
            return saved_cnt, errors

        # ---- Numeric / Research Special Marks ----
        stu_by_alloc = {int(s['alloc_id']): s for s in data['students']}
        for ent in (entries or []):
            aid = safe_int(ent.get('alloc_id'), 0)
            emap_id = safe_int(ent.get('emap_id'), 0)
            s = stu_by_alloc.get(aid)
            if not s or not emap_id:
                continue

            # Find authoritative cell spec from server
            spec = None
            for c in s['cells'].values():
                if c.get('applicable') and int(c.get('emap_id') or 0) == emap_id:
                    spec = c
                    break
            if not spec:
                continue

            # Re-check lock on DB unless reval (reval writes unlocked or updates reval)
            existing = DB.fetch_one("""
                SELECT Pk_Stumarksdtlid, islocked, isStudentMarksLocked,
                       islockedbyHOD, IsApprovedByHOD, IsApprovedByDeanPGS,
                       IsApprovedByCOE, IsApprovedByRegistrar
                FROM SMS_StuExamMarks_Dtl
                WHERE fk_stucourseallocid = ? AND fk_dgexammapid = ?
            """, [aid, emap_id])
            if existing and stype != 'reval' and any(bool(existing.get(k)) for k in (
                'islocked', 'isStudentMarksLocked', 'islockedbyHOD',
                'IsApprovedByHOD', 'IsApprovedByDeanPGS', 'IsApprovedByCOE', 'IsApprovedByRegistrar',
            )):
                continue

            abs_code = str(ent.get('absent_code') or '0').strip().upper()
            is_abs = abs_code in ('A', 'N', '1')
            abs_str = 'N' if abs_code == 'N' else ('A' if is_abs else None)
            raw_val = str(ent.get('val') or '').strip()
            grade_val = str(ent.get('grade_id') or '').strip()
            is_grade_only = bool(spec.get('is_grade_only'))
            f_max = float(spec.get('max_val') or 0)

            # Determine exact feed flag column matching the classic module
            if stype == 'igrade':
                feed_col = 'Is_IgradeMarksFeed'
            elif stype == 'supplementary':
                feed_col = 'IsSupplySummerMarksFeed'
            elif stype == 'reval':
                feed_col = 'IsRe_EvalSaved'
            else:
                feed_col = 'IsRevisedMarksFeedPGPHD' if s['is_pg'] else 'IsRevisedMarksFeed'

            if is_grade_only:
                rgp = int(float(raw_val)) if (raw_val and not is_abs) else 0
                gid = int(grade_val) if grade_val.isdigit() else 1
                if existing:
                    DB.execute(f"""
                        UPDATE SMS_StuExamMarks_Dtl
                        SET marks_obt = 0, maxmarks = 0, fk_gradeid = ?, ResearchGradePoints = ?,
                            isabsentt = ?, absentt = ?, isStudentMarksLocked = ?, islocked = ?,
                            lock_date = CASE WHEN ? = 1 THEN GETDATE() ELSE lock_date END,
                            {feed_col} = 1, Ismarksfeed = 1, fk_userid = ?, feeddate = GETDATE()
                        WHERE Pk_Stumarksdtlid = ?
                    """, [gid, rgp, 1 if is_abs else 0, abs_str, is_sub, is_sub, is_sub, user_id, existing['Pk_Stumarksdtlid']])
                else:
                    DB.execute(f"""
                        INSERT INTO SMS_StuExamMarks_Dtl
                        (fk_stucourseallocid, fk_dgexammapid, marks_obt, maxmarks,
                         fk_gradeid, ResearchGradePoints, isabsentt, absentt,
                         isStudentMarksLocked, islocked, lock_date, {feed_col}, Ismarksfeed, fk_userid, feeddate,
                         islockedbyHOD, IsApprovedByHOD, IsApprovedByDeanPGS, IsApprovedByCOE, IsApprovedByRegistrar)
                        VALUES (?, ?, 0, 0, ?, ?, ?, ?, ?, ?, CASE WHEN ? = 1 THEN GETDATE() ELSE NULL END, 1, 1, ?, GETDATE(),
                                0, 0, 0, 0, 0)
                    """, [aid, emap_id, gid, rgp, 1 if is_abs else 0, abs_str, is_sub, is_sub, is_sub, user_id])
                saved_cnt += 1
                continue

            if is_abs:
                raw_val = '0'
            if raw_val == '':
                continue
            try:
                f_mark = float(raw_val)
            except ValueError:
                errors.append(f"{s['enrollmentno']}: invalid marks '{raw_val}'")
                continue
            if f_mark < 0 or (f_max > 0 and f_mark > f_max):
                errors.append(f"{s['enrollmentno']}: marks {raw_val} exceed max {f_max}")
                continue

            # For Re-Evaluation, also save into sms_stuexammarks_dtl_reval (exact parity!)
            if stype == 'reval':
                rev = DB.fetch_one(
                    "SELECT Pk_Stumarksdtlid FROM sms_stuexammarks_dtl_reval WHERE fk_stucourseallocid = ? AND fk_dgexammapid = ?",
                    [aid, emap_id],
                )
                if rev:
                    DB.execute("""
                        UPDATE sms_stuexammarks_dtl_reval
                        SET marks_obt = ?, maxmarks = ?, isabsentt = ?, absentt = ?,
                            isStudentMarksLocked = ?, islocked = ?,
                            lock_date = CASE WHEN ? = 1 THEN GETDATE() ELSE lock_date END,
                            fk_userid = ?, feeddate = GETDATE(), Ismarksfeed = 1
                        WHERE Pk_Stumarksdtlid = ?
                    """, [f_mark, int(round(f_max)), 1 if is_abs else 0, abs_str, is_sub, is_sub, is_sub, user_id, rev['Pk_Stumarksdtlid']])
                else:
                    DB.execute("""
                        INSERT INTO sms_stuexammarks_dtl_reval
                        (fk_stucourseallocid, fk_dgexammapid, marks_obt, maxmarks, isabsentt, absentt,
                         isStudentMarksLocked, islocked, lock_date, fk_userid, feeddate, Ismarksfeed)
                        VALUES (?, ?, ?, ?, ?, ?, ?, ?, CASE WHEN ? = 1 THEN GETDATE() ELSE NULL END, ?, GETDATE(), 1)
                    """, [aid, emap_id, f_mark, int(round(f_max)), 1 if is_abs else 0, abs_str, is_sub, is_sub, is_sub, user_id])

            if existing:
                DB.execute(f"""
                    UPDATE SMS_StuExamMarks_Dtl
                    SET marks_obt = ?, maxmarks = ?, isabsentt = ?, absentt = ?,
                        isStudentMarksLocked = ?, islocked = ?,
                        lock_date = CASE WHEN ? = 1 THEN GETDATE() ELSE lock_date END,
                        {feed_col} = 1, Ismarksfeed = 1, fk_userid = ?, feeddate = GETDATE()
                    WHERE Pk_Stumarksdtlid = ?
                """, [f_mark, int(round(f_max)), 1 if is_abs else 0, abs_str, is_sub, is_sub, is_sub, user_id, existing['Pk_Stumarksdtlid']])
            else:
                DB.execute(f"""
                    INSERT INTO SMS_StuExamMarks_Dtl
                    (fk_stucourseallocid, fk_dgexammapid, marks_obt, maxmarks,
                     isabsentt, absentt, isStudentMarksLocked, islocked, lock_date,
                     {feed_col}, Ismarksfeed, fk_userid, feeddate,
                     islockedbyHOD, IsApprovedByHOD, IsApprovedByDeanPGS, IsApprovedByCOE, IsApprovedByRegistrar)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, CASE WHEN ? = 1 THEN GETDATE() ELSE NULL END, 1, 1, ?, GETDATE(),
                            0, 0, 0, 0, 0)
                """, [aid, emap_id, f_mark, int(round(f_max)), 1 if is_abs else 0, abs_str, is_sub, is_sub, is_sub, user_id])
            saved_cnt += 1

        return saved_cnt, errors

    # ==================================================================
    # 3. 1-CLICK BATCH MARKS APPROVAL (HOD / DEAN PGS / COE / REGISTRAR)
    # ==================================================================
    @staticmethod
    def _hod_dept_sql(emp_id, is_admin=False):
        if is_admin or not emp_id:
            return "", [], None
        dept_ctx = AcademicsModel.get_hod_department_context(emp_id) or {}
        sms_ids = [int(x) for x in (dept_ctx.get('sms_dept_ids') or []) if str(x).isdigit()]
        hr_ids = [str(d['id']).strip() for d in (dept_ctx.get('hr_departments') or []) if d.get('id')]
        if not sms_ids and not hr_ids:
            return "", [], 'No HOD department mapping found for your employee account.'
        conds, params = [], []
        if sms_ids:
            conds.append(f"C.fk_Deptid IN ({','.join(['?'] * len(sms_ids))})")
            params.extend(sms_ids)
        if hr_ids:
            conds.append(f"C.fk_DeptEmpid IN ({','.join(['?'] * len(hr_ids))})")
            params.extend(hr_ids)
        return f" AND ({' OR '.join(conds)})", params, None

    @staticmethod
    def _category_sql(exam_category):
        cat = str(exam_category or '1')
        if cat == '2':
            return " AND (ISNULL(A.IsSupplementary, 0) = 1 OR ISNULL(A.IsSummer, 0) = 1)"
        if cat == '3':
            return " AND (ISNULL(A.Is_Igrade, 0) = 1 OR ISNULL(D.Is_IgradeMarksFeed, 0) = 1)"
        if cat == '4':
            return " AND (ISNULL(A.IsRevised, 0) = 1 OR ISNULL(D.IsRevisedMarksFeed, 0) = 1 OR ISNULL(D.IsRevisedMarksFeedPGPHD, 0) = 1)"
        return " AND ISNULL(A.IsSummer, 0) = 0 AND ISNULL(A.IsSupplementary, 0) = 0"

    @staticmethod
    def get_batch_marks_approval_queue(stage, session_id, emp_id='', exam_category='1',
                                       status_filter='pending', college_id=0, is_admin=False):
        """
        Consolidated course-level Marks Approval queue for HOD, Dean PGS, COE, or Registrar.
        Computes student count, min/max/avg marks, absentees, and teacher name per course slot.
        """
        stage = (stage or 'hod').strip().lower()
        if stage not in ('hod', 'dean_pgs', 'coe', 'registrar'):
            stage = 'hod'

        params = [session_id]
        extra_sql = SmartDeskExtModel._category_sql(exam_category)

        if college_id:
            extra_sql += " AND S.fk_collegeid = ?"
            params.append(int(college_id))

        if stage == 'hod':
            dept_sql, dept_params, dept_err = SmartDeskExtModel._hod_dept_sql(emp_id, is_admin=is_admin)
            if dept_err:
                return [], dept_err
            extra_sql += " AND ISNULL(E.isinternal, 0) = 1" + dept_sql
            params.extend(dept_params)
            appr_expr = "CASE WHEN ISNULL(D.IsApprovedByHOD, 0) = 1 AND ISNULL(D.islockedbyHOD, 0) = 1 THEN 1 ELSE 0 END"
        elif stage == 'dean_pgs':
            # PG / PhD / Non-UG degrees, already HOD approved
            extra_sql += """
                AND ISNULL(E.isinternal, 0) = 1
                AND ISNULL(DEG.fk_degreetypeid, 0) <> 3
                AND (ISNULL(D.islockedbyHOD, 0) = 1 OR ISNULL(D.IsApprovedByHOD, 0) = 1 OR ISNULL(D.IsApprovedByDeanPGS, 0) = 1)
            """
            appr_expr = "ISNULL(D.IsApprovedByDeanPGS, 0)"
        elif stage == 'coe':
            extra_sql += """
                AND ISNULL(C.isNC, 0) = 0
                AND ISNULL(D.IsApprovedByRegistrar, 0) = 0
                AND (ISNULL(E.isinternal, 0) = 0 OR ISNULL(D.islockedbyHOD, 0) = 1 OR ISNULL(D.IsApprovedByHOD, 0) = 1)
            """
            appr_expr = "ISNULL(D.IsApprovedByCOE, 0)"
        else:
            # Registrar: HOD approved internal (and/or COE approved)
            extra_sql += """
                AND (ISNULL(D.islockedbyHOD, 0) = 1 OR ISNULL(D.IsApprovedByHOD, 0) = 1)
            """
            appr_expr = "ISNULL(D.IsApprovedByRegistrar, 0)"

        rows = DB.fetch_all(f"""
            WITH StuTotals AS (
                SELECT
                    S.fk_collegeid AS college_id,
                    DC.fk_degreeid AS degree_id,
                    DC.fk_semesterid AS semester_id,
                    DC.fk_degreeyearid AS year_id,
                    A.fk_courseid AS course_id,
                    A.fk_exconfigid AS exam_config_id,
                    A.Pk_stucourseallocid AS alloc_id,
                    S.pk_sid,
                    SUM(CASE WHEN ISNULL(D.isabsentt, 0) = 0 THEN ISNULL(D.marks_obt, 0) ELSE 0 END) AS stu_total,
                    SUM(ISNULL(D.maxmarks, 0)) AS stu_max,
                    MAX(CAST(ISNULL(D.isabsentt, 0) AS INT)) AS is_abs,
                    MIN(CAST({appr_expr} AS INT)) AS stu_approved,
                    MAX(CAST(ISNULL(D.IsApprovedByDeanPGS, 0) AS INT)) AS dpgs_app,
                    MAX(CAST(ISNULL(D.IsApprovedByCOE, 0) AS INT)) AS coe_app,
                    MAX(CAST(ISNULL(D.IsApprovedByRegistrar, 0) AS INT)) AS reg_app
                FROM SMS_StuCourseAllocation A
                INNER JOIN SMS_Course_Mst C ON C.pk_courseid = A.fk_courseid
                INNER JOIN SMS_Student_Mst S ON S.pk_sid = A.fk_sturegid
                INNER JOIN SMS_DegreeCycle_Mst DC ON DC.pk_degreecycleid = A.fk_degreecycleid
                INNER JOIN SMS_Degree_Mst DEG ON DEG.pk_degreeid = DC.fk_degreeid
                INNER JOIN SMS_StuExamMarks_Dtl D ON D.fk_stucourseallocid = A.Pk_stucourseallocid
                INNER JOIN SMS_DgExam_Mst M ON M.pk_dgexammapid = D.fk_dgexammapid
                INNER JOIN SMS_Exam_Mst E ON E.pk_examid = M.fk_examid
                WHERE A.fk_dgacasessionid = ?
                  AND ISNULL(S.IsRegCancel, 0) = 0
                  AND ISNULL(D.islocked, 0) = 1
                  {extra_sql}
                GROUP BY S.fk_collegeid, DC.fk_degreeid, DC.fk_semesterid, DC.fk_degreeyearid,
                         A.fk_courseid, A.fk_exconfigid, A.Pk_stucourseallocid, S.pk_sid
            )
            SELECT TOP 250
                ST.college_id,
                LTRIM(RTRIM(COL.collegename)) AS collegename,
                ST.degree_id,
                LTRIM(RTRIM(DEG.degreename)) AS degreename,
                ISNULL(DEG.fk_degreetypeid, 0) AS degreetype_id,
                ST.semester_id,
                LTRIM(RTRIM(SEM.semester_roman)) AS semester_roman,
                ST.year_id,
                LTRIM(RTRIM(YR.degreeyear_char)) AS year_name,
                ST.course_id,
                LTRIM(RTRIM(C.coursecode)) AS coursecode,
                LTRIM(RTRIM(C.coursename)) AS coursename,
                ISNULL(C.crhr_theory, 0) AS crhr_theory,
                ISNULL(C.crhr_practical, 0) AS crhr_practical,
                ST.exam_config_id,
                COUNT(DISTINCT ST.pk_sid) AS student_count,
                SUM(ST.is_abs) AS absent_count,
                MIN(CASE WHEN ST.is_abs = 0 THEN ST.stu_total END) AS min_marks,
                MAX(CASE WHEN ST.is_abs = 0 THEN ST.stu_total END) AS max_marks,
                ROUND(AVG(CASE WHEN ST.is_abs = 0 THEN CAST(ST.stu_total AS FLOAT) END), 2) AS avg_marks,
                MAX(ST.stu_max) AS total_max,
                MIN(ST.stu_approved) AS is_approved,
                MAX(ST.dpgs_app) AS has_dpgs_app,
                MAX(ST.coe_app) AS has_coe_app,
                MAX(ST.reg_app) AS has_reg_app,
                (SELECT TOP 1 LTRIM(RTRIM(EMP.empname))
                 FROM SMS_TCourseAlloc_Mst TM
                 INNER JOIN SMS_TCourseAlloc_Dtl TD ON TD.fk_tcourseallocid = TM.pk_tcourseallocid
                 INNER JOIN SAL_Employee_Mst EMP ON EMP.pk_empid = TM.fk_employeeid
                 WHERE TM.fk_sessionid = ? AND TM.fk_collegeid = ST.college_id
                   AND TM.fk_degreeid = ST.degree_id AND TD.fk_courseid = ST.course_id
                   AND ISNULL(TD.Isactive, 1) = 1
                 ORDER BY ISNULL(TD.IsMainTeacher, 0) DESC, TM.pk_tcourseallocid DESC) AS teacher_name
            FROM StuTotals ST
            INNER JOIN SMS_College_Mst COL ON COL.pk_collegeid = ST.college_id
            INNER JOIN SMS_Degree_Mst DEG ON DEG.pk_degreeid = ST.degree_id
            INNER JOIN SMS_Semester_Mst SEM ON SEM.pk_semesterid = ST.semester_id
            INNER JOIN SMS_DegreeYear_Mst YR ON YR.pk_degreeyearid = ST.year_id
            INNER JOIN SMS_Course_Mst C ON C.pk_courseid = ST.course_id
            GROUP BY ST.college_id, COL.collegename, ST.degree_id, DEG.degreename, DEG.fk_degreetypeid,
                     ST.semester_id, SEM.semester_roman, SEM.semesterorder, ST.year_id, YR.degreeyear_char,
                     ST.course_id, C.coursecode, C.coursename, C.crhr_theory, C.crhr_practical, ST.exam_config_id
            ORDER BY MIN(ST.stu_approved) ASC, COL.collegename, DEG.degreename, SEM.semesterorder, C.coursecode
        """, params + [session_id])

        out = []
        for r in rows:
            is_app = int(r['is_approved'] or 0) == 1
            if status_filter == 'pending' and is_app:
                continue
            if status_filter == 'approved' and not is_app:
                continue
            # Format Marks Stats strictly as whole integers (no decimals), e.g. 68 / 76 / 85 out of 100
            for mk in ('min_marks', 'avg_marks', 'max_marks', 'total_max'):
                v = r.get(mk)
                if v is not None:
                    try:
                        r[mk] = int(round(float(v)))
                    except Exception:
                        pass
            r['slot_key'] = f"{r['college_id']}|{r['degree_id']}|{r['semester_id']}|{r['year_id']}|{r['course_id']}|{r['exam_config_id'] or ''}"
            r['is_pg'] = int(r['degreetype_id'] or 0) != 3
            r['can_unlock'] = (
                (stage == 'hod' and not (r['has_dpgs_app'] or r['has_coe_app'] or r['has_reg_app']))
                or (stage == 'dean_pgs' and not r['has_reg_app'])
                or (stage in ('coe', 'registrar'))
            )
            out.append(r)
        return out, None

    @staticmethod
    def get_course_marks_preview_sheet(session_id, college_id, degree_id, semester_id, year_id, course_id,
                                       exam_config_id='', exam_category='1', stage='hod', emp_id='', is_admin=False):
        """Returns complete student-by-student marks table for inline Preview Modal before 1-click approval."""
        cat_sql = SmartDeskExtModel._category_sql(exam_category)
        cfg_sql = " AND A.fk_exconfigid = ?" if exam_config_id else ""
        dept_sql, dept_params = "", []
        if stage == 'hod':
            dept_sql, dept_params, dept_err = SmartDeskExtModel._hod_dept_sql(emp_id, is_admin=is_admin)
            if dept_err:
                return {'error': dept_err}

        meta = DB.fetch_one("""
            SELECT
                (SELECT TOP 1 LTRIM(RTRIM(collegename)) FROM SMS_College_Mst WHERE pk_collegeid = ?) AS collegename,
                (SELECT TOP 1 LTRIM(RTRIM(sessionname)) FROM SMS_AcademicSession_Mst WHERE pk_sessionid = ?) AS sessionname,
                (SELECT TOP 1 LTRIM(RTRIM(degreename)) FROM SMS_Degree_Mst WHERE pk_degreeid = ?) AS degreename,
                (SELECT TOP 1 ISNULL(fk_degreetypeid, 0) FROM SMS_Degree_Mst WHERE pk_degreeid = ?) AS degreetype_id,
                (SELECT TOP 1 LTRIM(RTRIM(semester_roman)) FROM SMS_Semester_Mst WHERE pk_semesterid = ?) AS semester_roman,
                LTRIM(RTRIM(C.coursecode)) AS coursecode,
                LTRIM(RTRIM(C.coursename)) AS coursename,
                ISNULL(C.crhr_theory, 0) AS crhr_theory,
                ISNULL(C.crhr_practical, 0) AS crhr_practical,
                (SELECT TOP 1 LTRIM(RTRIM(DPT.description)) FROM Department_Mst DPT WHERE DPT.pk_deptid = C.fk_DeptEmpid) AS dept_name
            FROM SMS_Course_Mst C WHERE C.pk_courseid = ?
        """, [college_id, session_id, degree_id, degree_id, semester_id, course_id]) or {}

        params = [session_id, degree_id, college_id, semester_id, year_id, course_id]
        if exam_config_id:
            params.append(exam_config_id)
        params.extend(dept_params)

        int_sql = " AND ISNULL(E.isinternal, 0) = 1" if stage in ('hod', 'dean_pgs') else ""
        allocs = DB.fetch_all(f"""
            SELECT DISTINCT A.Pk_stucourseallocid AS alloc_id, S.pk_sid,
                   LTRIM(RTRIM(COALESCE(NULLIF(S.enrollmentno, ''), NULLIF(S.AdmissionNo, ''), ''))) AS enrollmentno,
                   UPPER(LTRIM(RTRIM(ISNULL(S.fullname, '')))) AS fullname,
                   ISNULL(RND.originalRollNo, '') AS roll_no
            FROM SMS_StuCourseAllocation A
            INNER JOIN SMS_Course_Mst C ON C.pk_courseid = A.fk_courseid
            INNER JOIN SMS_Student_Mst S ON S.pk_sid = A.fk_sturegid
            INNER JOIN SMS_DegreeCycle_Mst DC ON DC.pk_degreecycleid = A.fk_degreecycleid
            INNER JOIN SMS_StuExamMarks_Dtl D ON D.fk_stucourseallocid = A.Pk_stucourseallocid
            INNER JOIN SMS_DgExam_Mst M ON M.pk_dgexammapid = D.fk_dgexammapid
            INNER JOIN SMS_Exam_Mst E ON E.pk_examid = M.fk_examid
            OUTER APPLY (
                SELECT TOP 1 RD.originalRollNo
                FROM SMS_RollNumber_Dtl RD
                INNER JOIN SMS_RollNumber_Mst RM ON RM.Pk_rollnoid = RD.fk_RollNoid
                WHERE RD.fk_sturegid = S.pk_sid AND RM.fk_collegeid = S.fk_collegeid
                ORDER BY CASE WHEN RM.fk_sessionid = A.fk_dgacasessionid THEN 0 ELSE 1 END, RD.pk_rollnodtlid DESC
            ) RND
            WHERE A.fk_dgacasessionid = ? AND DC.fk_degreeid = ? AND S.fk_collegeid = ?
              AND DC.fk_semesterid = ? AND DC.fk_degreeyearid = ? AND A.fk_courseid = ?
              AND ISNULL(S.IsRegCancel, 0) = 0 AND ISNULL(D.islocked, 0) = 1
              {int_sql} {cat_sql} {cfg_sql} {dept_sql}
            ORDER BY UPPER(LTRIM(RTRIM(ISNULL(S.fullname, '')))), enrollmentno
        """, params)

        aids = [int(a['alloc_id']) for a in allocs]
        cols_od = OrderedDict()
        marks_map = {}
        if aids:
            ph = ','.join(['?'] * len(aids))
            raw_m = DB.fetch_all(f"""
                SELECT D.fk_stucourseallocid, D.fk_dgexammapid,
                       LTRIM(RTRIM(E.exam)) AS exam_name, E.examorder,
                       D.marks_obt, D.maxmarks, D.isabsentt, LTRIM(RTRIM(ISNULL(D.absentt, ''))) AS absentt,
                       ISNULL(D.IsApprovedByHOD, 0) AS hod_app,
                       ISNULL(D.IsApprovedByDeanPGS, 0) AS dpgs_app,
                       ISNULL(D.IsApprovedByCOE, 0) AS coe_app,
                       ISNULL(D.IsApprovedByRegistrar, 0) AS reg_app
                FROM SMS_StuExamMarks_Dtl D
                INNER JOIN SMS_DgExam_Mst M ON M.pk_dgexammapid = D.fk_dgexammapid
                INNER JOIN SMS_Exam_Mst E ON E.pk_examid = M.fk_examid
                WHERE D.fk_stucourseallocid IN ({ph}) {int_sql}
                ORDER BY E.examorder, D.fk_dgexammapid
            """, aids)
            for rm in raw_m:
                eid = str(rm['fk_dgexammapid'])
                if eid not in cols_od:
                    mv = float(rm['maxmarks'] or 0)
                    cols_od[eid] = {
                        'id': eid,
                        'name': rm['exam_name'],
                        'max_val': int(mv) if mv.is_integer() else mv,
                    }
                marks_map.setdefault(int(rm['fk_stucourseallocid']), {})[eid] = rm

        cols = list(cols_od.values())
        students_out = []
        for a in allocs:
            am = marks_map.get(int(a['alloc_id']), {})
            cells = {}
            tot = 0.0
            any_abs = False
            stages = {'hod': 1, 'dpgs': 1, 'coe': 1, 'reg': 1}
            for c in cols:
                rm = am.get(c['id'])
                if not rm:
                    cells[c['id']] = {'val': '', 'absent': False}
                    continue
                is_abs = bool(rm['isabsentt']) or (rm['absentt'] or '').upper() in ('A', 'N')
                if is_abs:
                    any_abs = True
                    cells[c['id']] = {'val': (rm['absentt'] or 'A').upper(), 'absent': True}
                else:
                    v = float(rm['marks_obt'] or 0)
                    tot += v
                    cells[c['id']] = {'val': str(int(v)) if v.is_integer() else f"{v:.2f}".rstrip('0').rstrip('.'), 'absent': False}
                stages['hod'] = min(stages['hod'], int(rm['hod_app']))
                stages['dpgs'] = min(stages['dpgs'], int(rm['dpgs_app']))
                stages['coe'] = min(stages['coe'], int(rm['coe_app']))
                stages['reg'] = min(stages['reg'], int(rm['reg_app']))
            students_out.append({
                'enrollmentno': a['enrollmentno'],
                'roll_no': a['roll_no'],
                'fullname': a['fullname'],
                'marks': cells,
                'total': 'AB' if (any_abs and tot == 0) else (int(tot) if float(tot).is_integer() else round(tot, 2)),
                'stages': stages,
            })

        return {'meta': meta, 'columns': cols, 'students': students_out}

    @staticmethod
    def batch_approve_or_unlock_marks(stage, action, session_id, slot_keys, exam_category='1',
                                      emp_id='', user_id='', is_admin=False):
        """
        Batch Approve or Return/Unlock selected course slots writing the EXACT classic flags:
          - HOD Approve:       IsApprovedByHOD = 1, islockedbyHOD = 1
          - HOD Unlock:        islocked = 0, isStudentMarksLocked = 0, IsApprovedByHOD = 0, islockedbyHOD = 0
                               (strictly blocked if already approved by DeanPGS/COE/Registrar)
          - Dean PGS Approve:  IsApprovedByDeanPGS = 1, feeddate = GETDATE()
          - Dean PGS Unlock:   IsApprovedByDeanPGS = NULL, IsApprovedByCOE = NULL, islockedbyCOE = NULL,
                               IsApprovedByHOD = NULL, islockedbyHOD = NULL, islocked = NULL, isStudentMarksLocked = NULL
          - COE Approve:       IsApprovedByCOE = 1, islockedbyCOE = 1
          - Registrar Approve: IsApprovedByRegistrar = 1, islockedbyRegistrar = 1, feeddate = GETDATE()
        """
        stage = (stage or 'hod').strip().lower()
        action = (action or 'APPROVE').strip().upper()
        cat_sql = SmartDeskExtModel._category_sql(exam_category)

        dept_sql, dept_params = "", []
        if stage == 'hod':
            dept_sql, dept_params, dept_err = SmartDeskExtModel._hod_dept_sql(emp_id, is_admin=is_admin)
            if dept_err:
                return 0, dept_err

        affected = 0
        for sk in (slot_keys or []):
            parts = str(sk or '').split('|')
            if len(parts) < 5:
                continue
            col_id, deg_id, sem_id, yr_id, crs_id = parts[:5]
            excfg_id = parts[5] if len(parts) >= 6 and parts[5] else ''
            cfg_sql = " AND A.fk_exconfigid = ?" if excfg_id else ""

            base_params = [session_id, deg_id, sem_id, yr_id, crs_id, col_id]
            if excfg_id:
                base_params.append(excfg_id)
            base_params.extend(dept_params)

            if action == 'APPROVE':
                if stage == 'hod':
                    DB.execute(f"""
                        UPDATE D
                        SET D.IsApprovedByHOD = 1, D.islockedbyHOD = 1
                        FROM SMS_StuExamMarks_Dtl D
                        INNER JOIN SMS_StuCourseAllocation A ON D.fk_stucourseallocid = A.Pk_stucourseallocid
                        INNER JOIN SMS_Course_Mst C ON A.fk_courseid = C.pk_courseid
                        INNER JOIN SMS_Student_Mst S ON A.fk_sturegid = S.pk_sid
                        INNER JOIN SMS_DegreeCycle_Mst DC ON A.fk_degreecycleid = DC.pk_degreecycleid
                        INNER JOIN SMS_DgExam_Mst DEM ON D.fk_dgexammapid = DEM.pk_dgexammapid
                        INNER JOIN SMS_Exam_Mst E ON DEM.fk_examid = E.pk_examid
                        WHERE A.fk_dgacasessionid = ? AND DC.fk_degreeid = ? AND DC.fk_semesterid = ?
                          AND DC.fk_degreeyearid = ? AND A.fk_courseid = ? AND S.fk_collegeid = ?
                          AND ISNULL(S.IsRegCancel, 0) = 0
                          AND ISNULL(E.isinternal, 0) = 1
                          AND ISNULL(D.islocked, 0) = 1
                          {cat_sql} {cfg_sql} {dept_sql}
                    """, base_params)
                elif stage == 'dean_pgs':
                    DB.execute(f"""
                        UPDATE D
                        SET D.IsApprovedByDeanPGS = 1, D.feeddate = GETDATE()
                        FROM SMS_StuExamMarks_Dtl D
                        INNER JOIN SMS_StuCourseAllocation A ON D.fk_stucourseallocid = A.Pk_stucourseallocid
                        INNER JOIN SMS_Student_Mst S ON A.fk_sturegid = S.pk_sid
                        INNER JOIN SMS_DegreeCycle_Mst DC ON A.fk_degreecycleid = DC.pk_degreecycleid
                        INNER JOIN SMS_Degree_Mst DEG ON DEG.pk_degreeid = DC.fk_degreeid
                        INNER JOIN SMS_DgExam_Mst DEM ON D.fk_dgexammapid = DEM.pk_dgexammapid
                        INNER JOIN SMS_Exam_Mst E ON DEM.fk_examid = E.pk_examid
                        WHERE A.fk_dgacasessionid = ? AND DC.fk_degreeid = ? AND DC.fk_semesterid = ?
                          AND DC.fk_degreeyearid = ? AND A.fk_courseid = ? AND S.fk_collegeid = ?
                          AND ISNULL(S.IsRegCancel, 0) = 0
                          AND ISNULL(DEG.fk_degreetypeid, 0) <> 3
                          AND ISNULL(E.isinternal, 0) = 1
                          AND ISNULL(D.islocked, 0) = 1
                          AND (ISNULL(D.islockedbyHOD, 0) = 1 OR ISNULL(D.IsApprovedByHOD, 0) = 1)
                          {cat_sql} {cfg_sql}
                    """, base_params)
                elif stage == 'coe':
                    DB.execute(f"""
                        UPDATE D
                        SET D.IsApprovedByCOE = 1, D.islockedbyCOE = 1
                        FROM SMS_StuExamMarks_Dtl D
                        INNER JOIN SMS_StuCourseAllocation A ON D.fk_stucourseallocid = A.Pk_stucourseallocid
                        INNER JOIN SMS_Course_Mst C ON A.fk_courseid = C.pk_courseid
                        INNER JOIN SMS_Student_Mst S ON A.fk_sturegid = S.pk_sid
                        INNER JOIN SMS_DegreeCycle_Mst DC ON A.fk_degreecycleid = DC.pk_degreecycleid
                        INNER JOIN SMS_DgExam_Mst DEM ON D.fk_dgexammapid = DEM.pk_dgexammapid
                        INNER JOIN SMS_Exam_Mst E ON DEM.fk_examid = E.pk_examid
                        WHERE A.fk_dgacasessionid = ? AND DC.fk_degreeid = ? AND DC.fk_semesterid = ?
                          AND DC.fk_degreeyearid = ? AND A.fk_courseid = ? AND S.fk_collegeid = ?
                          AND ISNULL(S.IsRegCancel, 0) = 0 AND ISNULL(C.isNC, 0) = 0
                          AND ISNULL(D.islocked, 0) = 1 AND ISNULL(D.IsApprovedByRegistrar, 0) = 0
                          AND (ISNULL(E.isinternal, 0) = 0 OR ISNULL(D.islockedbyHOD, 0) = 1 OR ISNULL(D.IsApprovedByHOD, 0) = 1)
                          {cat_sql} {cfg_sql}
                    """, base_params)
                elif stage == 'registrar':
                    DB.execute(f"""
                        UPDATE D
                        SET D.IsApprovedByRegistrar = 1, D.islockedbyRegistrar = 1, D.feeddate = GETDATE()
                        FROM SMS_StuExamMarks_Dtl D
                        INNER JOIN SMS_StuCourseAllocation A ON D.fk_stucourseallocid = A.Pk_stucourseallocid
                        INNER JOIN SMS_Student_Mst S ON A.fk_sturegid = S.pk_sid
                        INNER JOIN SMS_DegreeCycle_Mst DC ON A.fk_degreecycleid = DC.pk_degreecycleid
                        WHERE A.fk_dgacasessionid = ? AND DC.fk_degreeid = ? AND DC.fk_semesterid = ?
                          AND DC.fk_degreeyearid = ? AND A.fk_courseid = ? AND S.fk_collegeid = ?
                          AND ISNULL(S.IsRegCancel, 0) = 0
                          AND ISNULL(D.islocked, 0) = 1
                          AND (ISNULL(D.islockedbyHOD, 0) = 1 OR ISNULL(D.IsApprovedByHOD, 0) = 1)
                          {cat_sql} {cfg_sql}
                    """, base_params)
                affected += 1

            elif action == 'UNLOCK':
                if stage == 'hod':
                    DB.execute(f"""
                        UPDATE D
                        SET D.islocked = 0, D.isStudentMarksLocked = 0,
                            D.IsApprovedByHOD = 0, D.islockedbyHOD = 0
                        FROM SMS_StuExamMarks_Dtl D
                        INNER JOIN SMS_StuCourseAllocation A ON D.fk_stucourseallocid = A.Pk_stucourseallocid
                        INNER JOIN SMS_Course_Mst C ON A.fk_courseid = C.pk_courseid
                        INNER JOIN SMS_Student_Mst S ON A.fk_sturegid = S.pk_sid
                        INNER JOIN SMS_DegreeCycle_Mst DC ON A.fk_degreecycleid = DC.pk_degreecycleid
                        INNER JOIN SMS_DgExam_Mst DEM ON D.fk_dgexammapid = DEM.pk_dgexammapid
                        INNER JOIN SMS_Exam_Mst E ON DEM.fk_examid = E.pk_examid
                        WHERE A.fk_dgacasessionid = ? AND DC.fk_degreeid = ? AND DC.fk_semesterid = ?
                          AND DC.fk_degreeyearid = ? AND A.fk_courseid = ? AND S.fk_collegeid = ?
                          AND ISNULL(E.isinternal, 0) = 1
                          AND ISNULL(D.IsApprovedByDeanPGS, 0) = 0
                          AND ISNULL(D.IsApprovedByCOE, 0) = 0
                          AND ISNULL(D.IsApprovedByRegistrar, 0) = 0
                          {cat_sql} {cfg_sql} {dept_sql}
                    """, base_params)
                elif stage == 'dean_pgs':
                    DB.execute(f"""
                        UPDATE D
                        SET D.IsApprovedByDeanPGS = NULL,
                            D.IsApprovedByCOE = NULL, D.islockedbyCOE = NULL,
                            D.IsApprovedByHOD = NULL, D.islockedbyHOD = NULL,
                            D.islocked = NULL, D.isStudentMarksLocked = NULL
                        FROM SMS_StuExamMarks_Dtl D
                        INNER JOIN SMS_StuCourseAllocation A ON D.fk_stucourseallocid = A.Pk_stucourseallocid
                        INNER JOIN SMS_Student_Mst S ON A.fk_sturegid = S.pk_sid
                        INNER JOIN SMS_DegreeCycle_Mst DC ON A.fk_degreecycleid = DC.pk_degreecycleid
                        INNER JOIN SMS_DgExam_Mst DEM ON D.fk_dgexammapid = DEM.pk_dgexammapid
                        INNER JOIN SMS_Exam_Mst E ON DEM.fk_examid = E.pk_examid
                        WHERE A.fk_dgacasessionid = ? AND DC.fk_degreeid = ? AND DC.fk_semesterid = ?
                          AND DC.fk_degreeyearid = ? AND A.fk_courseid = ? AND S.fk_collegeid = ?
                          AND ISNULL(E.isinternal, 0) = 1
                          AND ISNULL(D.IsApprovedByRegistrar, 0) = 0
                          {cat_sql} {cfg_sql}
                    """, base_params)
                elif stage in ('coe', 'registrar'):
                    DB.execute(f"""
                        UPDATE D
                        SET D.IsApprovedByRegistrar = NULL, D.islockedbyRegistrar = NULL,
                            D.IsApprovedByCOE = NULL, D.islockedbyCOE = NULL,
                            D.IsApprovedByDeanPGS = NULL,
                            D.IsApprovedByHOD = NULL, D.islockedbyHOD = NULL,
                            D.islocked = NULL, D.isStudentMarksLocked = NULL
                        FROM SMS_StuExamMarks_Dtl D
                        INNER JOIN SMS_StuCourseAllocation A ON D.fk_stucourseallocid = A.Pk_stucourseallocid
                        INNER JOIN SMS_Student_Mst S ON A.fk_sturegid = S.pk_sid
                        INNER JOIN SMS_DegreeCycle_Mst DC ON A.fk_degreecycleid = DC.pk_degreecycleid
                        WHERE A.fk_dgacasessionid = ? AND DC.fk_degreeid = ? AND DC.fk_semesterid = ?
                          AND DC.fk_degreeyearid = ? AND A.fk_courseid = ? AND S.fk_collegeid = ?
                          {cat_sql} {cfg_sql}
                    """, base_params)
                affected += 1

        verb = 'approved' if action == 'APPROVE' else 'unlocked / returned to Teacher'
        return affected, f"{affected} course(s) {verb} successfully."

    # ==================================================================
    # 4. HOD / DEAN DEPARTMENT PROGRESS COCKPIT
    # ==================================================================
    @staticmethod
    def get_department_progress_cockpit(session_id, parity='ALL', emp_id='', loc_id='',
                                        dept_filter='', college_filter=0, is_hod=False,
                                        is_dean=False, is_admin=False):
        """
        Single-screen live progress matrix:
          Course Offered -> Teacher Assigned -> Enrolled Students -> Attendance Logged
          -> Marks Entered -> Teacher Locked -> HOD Approved -> Dean PGS Approved -> COE/Reg Approved
        """
        params = [session_id]
        where_parts = [
            "H.fk_dgacasessionid = ?",
            "ISNULL(HD.courseActive, 1) = 1",
            "LOWER(LTRIM(RTRIM(ISNULL(C.coursecode, '')))) NOT LIKE 'deleted%'",
        ]

        if parity == 'ODD':
            where_parts.append("SEM.semesterorder % 2 = 1")
        elif parity == 'EVEN':
            where_parts.append("SEM.semesterorder % 2 = 0")

        if college_filter:
            where_parts.append("H.fk_collegeid = ?")
            params.append(int(college_filter))

        if is_admin:
            if dept_filter:
                where_parts.append("C.fk_DeptEmpid = ?")
                params.append(dept_filter)
        elif is_hod and emp_id:
            dept_sql, dept_params, _err = SmartDeskExtModel._hod_dept_sql(emp_id, is_admin=False)
            if dept_sql:
                where_parts.append(dept_sql.replace(" AND ", "", 1))
                params.extend(dept_params)
        elif is_dean and loc_id:
            col_ids = [int(r['pk_collegeid']) for r in DB.fetch_all("SELECT pk_collegeid FROM SMS_College_Mst WHERE fk_locid = ?", [loc_id])]
            if col_ids and not college_filter:
                where_parts.append(f"H.fk_collegeid IN ({','.join(['?'] * len(col_ids))})")
                params.extend(col_ids)

        rows = DB.fetch_all(f"""
            WITH Offered AS (
                SELECT DISTINCT
                    H.fk_collegeid AS college_id,
                    COALESCE(H.degreeid, DC.fk_degreeid) AS degree_id,
                    COALESCE(HD.semesterid, H.fk_semesterid, H.semesterid, DC.fk_semesterid) AS semester_id,
                    HD.fk_courseid AS course_id
                FROM SMS_CourseAllocationSemesterwiseByHOD H
                INNER JOIN SMS_CourseAllocationSemesterwiseByHOD_Dtl HD ON HD.fk_courseallocid = H.Pk_courseallocid
                LEFT JOIN SMS_DegreeCycle_Mst DC ON DC.pk_degreecycleid = H.fk_degreecycleid
                INNER JOIN SMS_Course_Mst C ON C.pk_courseid = HD.fk_courseid
                INNER JOIN SMS_Semester_Mst SEM ON SEM.pk_semesterid = COALESCE(HD.semesterid, H.fk_semesterid, H.semesterid, DC.fk_semesterid)
                WHERE {' AND '.join(where_parts)}
            )
            SELECT TOP 350
                O.college_id,
                LTRIM(RTRIM(COL.collegename)) AS collegename,
                O.degree_id,
                LTRIM(RTRIM(DEG.degreename)) AS degreename,
                ISNULL(DEG.fk_degreetypeid, 0) AS degreetype_id,
                O.semester_id,
                LTRIM(RTRIM(SEM.semester_roman)) AS semester_roman,
                SEM.semesterorder,
                O.course_id,
                LTRIM(RTRIM(C.coursecode)) AS coursecode,
                LTRIM(RTRIM(C.coursename)) AS coursename,
                ISNULL(C.crhr_theory, 0) AS crhr_theory,
                ISNULL(C.crhr_practical, 0) AS crhr_practical,
                LTRIM(RTRIM(ISNULL(DPT.description, ''))) AS dept_name,
                -- Teachers assigned
                (SELECT STUFF((
                    SELECT DISTINCT ', ' + LTRIM(RTRIM(E.empname))
                    FROM SMS_TCourseAlloc_Mst TM
                    INNER JOIN SMS_TCourseAlloc_Dtl TD ON TD.fk_tcourseallocid = TM.pk_tcourseallocid
                    INNER JOIN SAL_Employee_Mst E ON E.pk_empid = TM.fk_employeeid
                    WHERE TM.fk_sessionid = ? AND TM.fk_collegeid = O.college_id
                      AND TM.fk_degreeid = O.degree_id AND TD.fk_courseid = O.course_id
                      AND ISNULL(TD.Isactive, 1) = 1
                    FOR XML PATH(''), TYPE
                ).value('.', 'NVARCHAR(MAX)'), 1, 2, '')) AS teachers,
                -- Enrolled students
                (SELECT COUNT(DISTINCT A.fk_sturegid)
                 FROM SMS_StuCourseAllocation A
                 INNER JOIN SMS_Student_Mst S ON S.pk_sid = A.fk_sturegid
                 INNER JOIN SMS_DegreeCycle_Mst DC2 ON DC2.pk_degreecycleid = A.fk_degreecycleid
                 WHERE A.fk_dgacasessionid = ? AND S.fk_collegeid = O.college_id
                   AND DC2.fk_degreeid = O.degree_id AND A.fk_courseid = O.course_id
                   AND (DC2.fk_semesterid = O.semester_id OR (ISNULL(DEG.fk_degreetypeid, 0) <> 3 AND (SEM.semesterorder % 2) = (SELECT S2.semesterorder % 2 FROM SMS_Semester_Mst S2 WHERE S2.pk_semesterid = DC2.fk_semesterid)))
                   AND ISNULL(S.IsRegCancel, 0) = 0) AS student_count,
                -- Attendance lectures logged
                (SELECT COUNT(*)
                 FROM FMS_StudentAttendance_Mst AM
                 WHERE AM.Fk_SessionId = ? AND AM.Fk_CollegeId = O.college_id
                   AND AM.Fk_DegreeId = O.degree_id AND AM.Fk_courseid = O.course_id) AS att_lectures,
                -- Marks pipeline counts (distinct students at each stage)
                (SELECT COUNT(DISTINCT A.fk_sturegid)
                 FROM SMS_StuCourseAllocation A
                 INNER JOIN SMS_Student_Mst S ON S.pk_sid = A.fk_sturegid
                 INNER JOIN SMS_DegreeCycle_Mst DC2 ON DC2.pk_degreecycleid = A.fk_degreecycleid
                 INNER JOIN SMS_StuExamMarks_Dtl D ON D.fk_stucourseallocid = A.Pk_stucourseallocid
                 WHERE A.fk_dgacasessionid = ? AND S.fk_collegeid = O.college_id
                   AND DC2.fk_degreeid = O.degree_id AND A.fk_courseid = O.course_id
                   AND ISNULL(S.IsRegCancel, 0) = 0) AS marks_entered,
                (SELECT COUNT(DISTINCT A.fk_sturegid)
                 FROM SMS_StuCourseAllocation A
                 INNER JOIN SMS_Student_Mst S ON S.pk_sid = A.fk_sturegid
                 INNER JOIN SMS_DegreeCycle_Mst DC2 ON DC2.pk_degreecycleid = A.fk_degreecycleid
                 INNER JOIN SMS_StuExamMarks_Dtl D ON D.fk_stucourseallocid = A.Pk_stucourseallocid
                 WHERE A.fk_dgacasessionid = ? AND S.fk_collegeid = O.college_id
                   AND DC2.fk_degreeid = O.degree_id AND A.fk_courseid = O.course_id
                   AND ISNULL(S.IsRegCancel, 0) = 0 AND ISNULL(D.islocked, 0) = 1) AS marks_locked,
                (SELECT COUNT(DISTINCT A.fk_sturegid)
                 FROM SMS_StuCourseAllocation A
                 INNER JOIN SMS_Student_Mst S ON S.pk_sid = A.fk_sturegid
                 INNER JOIN SMS_DegreeCycle_Mst DC2 ON DC2.pk_degreecycleid = A.fk_degreecycleid
                 INNER JOIN SMS_StuExamMarks_Dtl D ON D.fk_stucourseallocid = A.Pk_stucourseallocid
                 WHERE A.fk_dgacasessionid = ? AND S.fk_collegeid = O.college_id
                   AND DC2.fk_degreeid = O.degree_id AND A.fk_courseid = O.course_id
                   AND ISNULL(S.IsRegCancel, 0) = 0 AND (ISNULL(D.IsApprovedByHOD, 0) = 1 OR ISNULL(D.islockedbyHOD, 0) = 1)) AS marks_hod,
                (SELECT COUNT(DISTINCT A.fk_sturegid)
                 FROM SMS_StuCourseAllocation A
                 INNER JOIN SMS_Student_Mst S ON S.pk_sid = A.fk_sturegid
                 INNER JOIN SMS_DegreeCycle_Mst DC2 ON DC2.pk_degreecycleid = A.fk_degreecycleid
                 INNER JOIN SMS_StuExamMarks_Dtl D ON D.fk_stucourseallocid = A.Pk_stucourseallocid
                 WHERE A.fk_dgacasessionid = ? AND S.fk_collegeid = O.college_id
                   AND DC2.fk_degreeid = O.degree_id AND A.fk_courseid = O.course_id
                   AND ISNULL(S.IsRegCancel, 0) = 0 AND ISNULL(D.IsApprovedByDeanPGS, 0) = 1) AS marks_dpgs,
                (SELECT COUNT(DISTINCT A.fk_sturegid)
                 FROM SMS_StuCourseAllocation A
                 INNER JOIN SMS_Student_Mst S ON S.pk_sid = A.fk_sturegid
                 INNER JOIN SMS_DegreeCycle_Mst DC2 ON DC2.pk_degreecycleid = A.fk_degreecycleid
                 INNER JOIN SMS_StuExamMarks_Dtl D ON D.fk_stucourseallocid = A.Pk_stucourseallocid
                 WHERE A.fk_dgacasessionid = ? AND S.fk_collegeid = O.college_id
                   AND DC2.fk_degreeid = O.degree_id AND A.fk_courseid = O.course_id
                   AND ISNULL(S.IsRegCancel, 0) = 0 AND (ISNULL(D.IsApprovedByCOE, 0) = 1 OR ISNULL(D.IsApprovedByRegistrar, 0) = 1)) AS marks_coe
            FROM Offered O
            INNER JOIN SMS_College_Mst COL ON COL.pk_collegeid = O.college_id
            INNER JOIN SMS_Degree_Mst DEG ON DEG.pk_degreeid = O.degree_id
            INNER JOIN SMS_Semester_Mst SEM ON SEM.pk_semesterid = O.semester_id
            INNER JOIN SMS_Course_Mst C ON C.pk_courseid = O.course_id
            LEFT JOIN Department_Mst DPT ON DPT.pk_deptid = C.fk_DeptEmpid
            ORDER BY COL.collegename, C.coursecode, DEG.degreename, SEM.semesterorder
        """, params + [session_id] * 8)

        kpis = {
            'total_offered': len(rows),
            'teacher_assigned': 0,
            'missing_teacher': 0,
            'with_students': 0,
            'att_logged': 0,
            'marks_locked': 0,
            'hod_approved': 0,
            'pending_hod': 0,
            'final_approved': 0,
        }
        for r in rows:
            has_t = bool((r.get('teachers') or '').strip())
            stu = int(r.get('student_count') or 0)
            att = int(r.get('att_lectures') or 0)
            ent = int(r.get('marks_entered') or 0)
            lck = int(r.get('marks_locked') or 0)
            hod = int(r.get('marks_hod') or 0)
            dpgs = int(r.get('marks_dpgs') or 0)
            coe = int(r.get('marks_coe') or 0)
            is_pg = int(r.get('degreetype_id') or 0) != 3

            r['has_teacher'] = has_t
            r['is_pg'] = is_pg
            if has_t:
                kpis['teacher_assigned'] += 1
            else:
                kpis['missing_teacher'] += 1
            if stu > 0:
                kpis['with_students'] += 1
            if att > 0:
                kpis['att_logged'] += 1
            if stu > 0 and lck >= stu:
                kpis['marks_locked'] += 1
            if stu > 0 and hod >= stu:
                kpis['hod_approved'] += 1
            elif lck > 0 and hod < lck:
                kpis['pending_hod'] += 1
            if stu > 0 and ((is_pg and dpgs >= stu) or coe >= stu):
                kpis['final_approved'] += 1

            # Determine concise pipeline badge + filter tag
            if not has_t:
                r['stage_tag'] = 'missing_teacher'
                r['stage_label'] = 'No Teacher Assigned'
                r['stage_cls'] = 'sd-pill-red'
            elif stu == 0:
                r['stage_tag'] = 'no_students'
                r['stage_label'] = 'Offered (0 Students)'
                r['stage_cls'] = 'sd-pill-slate'
            elif (is_pg and dpgs >= stu) or coe >= stu:
                r['stage_tag'] = 'fully_approved'
                r['stage_label'] = 'Dean PGS / COE Approved'
                r['stage_cls'] = 'sd-pill-green'
            elif hod >= stu:
                r['stage_tag'] = 'hod_approved'
                r['stage_label'] = 'HOD Approved'
                r['stage_cls'] = 'sd-pill-green'
            elif lck > 0:
                r['stage_tag'] = 'pending_hod'
                r['stage_label'] = 'Pending HOD Approval'
                r['stage_cls'] = 'sd-pill-amber'
            elif ent > 0:
                r['stage_tag'] = 'marks_draft'
                r['stage_label'] = f'Marks Draft ({ent}/{stu})'
                r['stage_cls'] = 'sd-pill-amber'
            else:
                r['stage_tag'] = 'marks_pending'
                r['stage_label'] = 'Marks Not Entered'
                r['stage_cls'] = 'sd-pill-red'

        return rows, kpis

    # ==================================================================
    # 5. MAJOR ADVISOR & PG ADVISORY / PPW / REGISTRATION SMART QUEUE
    # ==================================================================
    @staticmethod
    def get_pg_advisory_committee_queue(level='HOD', session_id=0, emp_id='', loc_id='',
                                        status_filter='pending', is_admin=False):
        """
        Fetch PG/PhD Advisory Committees awaiting HOD -> College Dean -> Dean PGS approval,
        complete with inline committee member list (Major Advisor, Minor, Supporting, Nominee).
        """
        level = (level or 'HOD').strip().upper()
        if level not in ('HOD', 'DEAN', 'PGS'):
            level = 'HOD'

        where = ["T.isug IN ('M', 'P')", "ISNULL(S.IsRegCancel, 0) = 0"]
        params = []
        if session_id:
            where.append("A.fk_sessionid = ?")
            params.append(int(session_id))

        if level == 'HOD':
            if not is_admin and emp_id:
                dept_ctx = AcademicsModel.get_hod_department_context(emp_id) or {}
                hr_ids = [str(d['id']).strip() for d in (dept_ctx.get('hr_departments') or []) if d.get('id')]
                br_ids = [int(b) for b in (dept_ctx.get('branch_ids') or []) if str(b).isdigit()]
                conds = []
                if hr_ids:
                    conds.append(f"BR.fk_deptidDdo IN ({','.join(['?'] * len(hr_ids))})")
                    params.extend(hr_ids)
                if br_ids:
                    conds.append(f"S.fk_branchid IN ({','.join(['?'] * len(br_ids))})")
                    params.extend(br_ids)
                if conds:
                    where.append(f"({' OR '.join(conds)})")
                else:
                    return []
            if status_filter == 'pending':
                where.append("(A.hod_approval IS NULL OR LTRIM(RTRIM(A.hod_approval)) IN ('', 'P'))")
            else:
                where.append("LTRIM(RTRIM(A.hod_approval)) IN ('A', 'R')")
        elif level == 'DEAN':
            if not is_admin and loc_id:
                col_ids = [int(r['pk_collegeid']) for r in DB.fetch_all("SELECT pk_collegeid FROM SMS_College_Mst WHERE fk_locid = ?", [loc_id])]
                if col_ids:
                    where.append(f"A.fk_colgid IN ({','.join(['?'] * len(col_ids))})")
                    params.extend(col_ids)
            where.append("LTRIM(RTRIM(ISNULL(A.hod_approval, ''))) = 'A'")
            if status_filter == 'pending':
                where.append("(A.college_deanapproval IS NULL OR LTRIM(RTRIM(A.college_deanapproval)) IN ('', 'P'))")
            else:
                where.append("LTRIM(RTRIM(A.college_deanapproval)) IN ('A', 'R')")
        else:  # PGS
            where.append("LTRIM(RTRIM(ISNULL(A.college_deanapproval, ''))) = 'A'")
            if status_filter == 'pending':
                where.append("(A.approvalstatus IS NULL OR LTRIM(RTRIM(A.approvalstatus)) IN ('', 'P'))")
            else:
                where.append("LTRIM(RTRIM(A.approvalstatus)) IN ('A', 'R')")

        rows = DB.fetch_all(f"""
            SELECT TOP 200
                A.pk_adcid, A.fk_stid AS sid,
                COALESCE(NULLIF(LTRIM(RTRIM(S.enrollmentno)), ''), NULLIF(LTRIM(RTRIM(S.AdmissionNo)), '')) AS enrollmentno,
                LTRIM(RTRIM(ISNULL(S.fullname, ''))) AS fullname,
                LTRIM(RTRIM(ISNULL(COL.collegename, ''))) AS collegename,
                LTRIM(RTRIM(ISNULL(DEG.degreename, ''))) AS degreename,
                LTRIM(RTRIM(ISNULL(BR.Branchname, ''))) AS branchname,
                LTRIM(RTRIM(ISNULL(SES.sessionname, ''))) AS sessionname,
                LTRIM(RTRIM(ISNULL(A.hod_approval, 'P'))) AS hod_approval,
                LTRIM(RTRIM(ISNULL(A.college_deanapproval, 'P'))) AS college_deanapproval,
                LTRIM(RTRIM(ISNULL(A.approvalstatus, 'P'))) AS approvalstatus,
                LTRIM(RTRIM(ISNULL(A.hod_remarks, ''))) AS hod_remarks,
                LTRIM(RTRIM(ISNULL(A.college_deanremarks, ''))) AS college_deanremarks,
                LTRIM(RTRIM(ISNULL(A.responseremarks, ''))) AS responseremarks
            FROM SMS_Advisory_Committee_Mst A
            INNER JOIN SMS_Student_Mst S ON S.pk_sid = A.fk_stid
            INNER JOIN SMS_Degree_Mst DEG ON DEG.pk_degreeid = S.fk_degreeid
            INNER JOIN SMS_DegreeType_Mst T ON T.pk_degreetypeid = DEG.fk_degreetypeid
            LEFT JOIN SMS_College_Mst COL ON COL.pk_collegeid = COALESCE(A.fk_colgid, S.fk_collegeid)
            LEFT JOIN SMS_BranchMst BR ON BR.Pk_BranchId = COALESCE(A.fk_branchid, S.fk_branchid)
            LEFT JOIN SMS_AcademicSession_Mst SES ON SES.pk_sessionid = A.fk_sessionid
            WHERE {' AND '.join(where)}
            ORDER BY A.pk_adcid DESC
        """, params)

        adcids = [r['pk_adcid'] for r in rows]
        members_map = {}
        if adcids:
            ph = ','.join(['?'] * len(adcids))
            for m in DB.fetch_all(f"""
                SELECT D.fk_adcid,
                       LTRIM(RTRIM(ISNULL(ST.statusname, CASE D.fk_statusid
                           WHEN 1 THEN 'Major Advisor' WHEN 2 THEN 'Member From Major Subject'
                           WHEN 3 THEN 'Member From Minor Subject' WHEN 4 THEN 'Member From Supporting Subject'
                           WHEN 5 THEN 'Dean PGS Nominee' ELSE 'Member' END))) AS role_lbl,
                       LTRIM(RTRIM(ISNULL(E.empname, ''))) AS empname,
                       LTRIM(RTRIM(ISNULL(DPT.description, ''))) AS dept_name,
                       D.fk_statusid
                FROM SMS_Advisory_Committee_Dtl D
                LEFT JOIN SAL_Employee_Mst E ON E.pk_empid = D.fk_empid
                LEFT JOIN Department_Mst DPT ON DPT.pk_deptid = E.fk_deptid
                LEFT JOIN SMS_AdvisoryStatus_Mst ST ON ST.pk_stid = D.fk_statusid
                WHERE D.fk_adcid IN ({ph})
                ORDER BY D.fk_statusid, E.empname
            """, adcids):
                members_map.setdefault(m['fk_adcid'], []).append(m)

        for r in rows:
            r['members'] = members_map.get(r['pk_adcid'], [])
        return rows

    @staticmethod
    def get_course_plan_queue(session_id=0, status_filter='pending', loc_id='', is_admin=False):
        """Fetch PG/PhD Course Plan (PPW) rows from Sms_course_Approval with credit summary & course list."""
        where = ["ISNULL(S.IsRegCancel, 0) = 0", "T.isug IN ('M', 'P')"]
        params = []
        if session_id:
            where.append("(S.fk_adm_session = ? OR S.fk_curr_session = ?)")
            params.extend([int(session_id), int(session_id)])
        if status_filter == 'pending':
            where.append("ISNULL(CP.submitbit, 0) = 0")
        else:
            where.append("ISNULL(CP.submitbit, 0) = 1")

        rows = DB.fetch_all(f"""
            SELECT TOP 150
                S.pk_sid AS sid,
                COALESCE(NULLIF(LTRIM(RTRIM(S.enrollmentno)), ''), NULLIF(LTRIM(RTRIM(S.AdmissionNo)), '')) AS enrollmentno,
                LTRIM(RTRIM(ISNULL(S.fullname, ''))) AS fullname,
                LTRIM(RTRIM(ISNULL(COL.collegename, ''))) AS collegename,
                LTRIM(RTRIM(ISNULL(DEG.degreename, ''))) AS degreename,
                LTRIM(RTRIM(ISNULL(BR.Branchname, ''))) AS branchname,
                COUNT(DISTINCT CP.fk_courseid) AS course_count,
                SUM(ISNULL(CP.crhrth, 0) + ISNULL(CP.crhrpr, 0)) AS total_cr,
                SUM(CASE WHEN CP.courseplan = 'MA' THEN ISNULL(CP.crhrth, 0) + ISNULL(CP.crhrpr, 0) ELSE 0 END) AS major_cr,
                SUM(CASE WHEN CP.courseplan = 'MI' THEN ISNULL(CP.crhrth, 0) + ISNULL(CP.crhrpr, 0) ELSE 0 END) AS minor_cr,
                SUM(CASE WHEN CP.courseplan = 'SU' THEN ISNULL(CP.crhrth, 0) + ISNULL(CP.crhrpr, 0) ELSE 0 END) AS supp_cr,
                MIN(CAST(ISNULL(CP.submitbit, 0) AS INT)) AS is_approved
            FROM Sms_course_Approval CP
            INNER JOIN SMS_Student_Mst S ON S.pk_sid = CP.fk_sturegid
            INNER JOIN SMS_Degree_Mst DEG ON DEG.pk_degreeid = S.fk_degreeid
            INNER JOIN SMS_DegreeType_Mst T ON T.pk_degreetypeid = DEG.fk_degreetypeid
            LEFT JOIN SMS_College_Mst COL ON COL.pk_collegeid = S.fk_collegeid
            LEFT JOIN SMS_BranchMst BR ON BR.Pk_BranchId = S.fk_branchid
            WHERE {' AND '.join(where)}
            GROUP BY S.pk_sid, S.enrollmentno, S.AdmissionNo, S.fullname,
                     COL.collegename, DEG.degreename, BR.Branchname
            ORDER BY S.fullname
        """, params)

        sids = [int(r['sid']) for r in rows]
        courses_map = {}
        if sids:
            ph = ','.join(['?'] * len(sids))
            for c in DB.fetch_all(f"""
                SELECT CP.fk_sturegid AS sid, LTRIM(RTRIM(C.coursecode)) AS coursecode,
                       LTRIM(RTRIM(C.coursename)) AS coursename,
                       ISNULL(CP.crhrth, 0) AS crhrth, ISNULL(CP.crhrpr, 0) AS crhrpr,
                       LTRIM(RTRIM(ISNULL(CP.courseplan, ''))) AS courseplan
                FROM Sms_course_Approval CP
                INNER JOIN SMS_Course_Mst C ON C.pk_courseid = CP.fk_courseid
                WHERE CP.fk_sturegid IN ({ph})
                ORDER BY CP.courseplan, C.coursecode
            """, sids):
                courses_map.setdefault(int(c['sid']), []).append(c)

        for r in rows:
            r['plan_courses'] = courses_map.get(int(r['sid']), [])
        return rows

    @staticmethod
    def get_staffwise_reg_clearance_queue(role_stage, session_id, emp_id='', loc_id='',
                                          status_filter='pending', is_admin=False):
        """
        Consolidated Course Registration clearance queue for:
          - 'advisor'  -> Adv_AprrovalStatus
          - 'dean'     -> Dean_AprrovalStatus (after fee_AprrovalStatus)
          - 'dean_pgs' -> Deanpgs_AprrovalStatus (PG/PhD after Dean_AprrovalStatus)
        """
        role_stage = (role_stage or 'advisor').strip().lower()
        if role_stage == 'dean':
            st_col, rem_col = 'Dean_AprrovalStatus', 'Remarks_by_Dean'
        elif role_stage == 'dean_pgs':
            st_col, rem_col = 'Deanpgs_AprrovalStatus', 'Remarks_by_Deanpgs'
        else:
            role_stage = 'advisor'
            st_col, rem_col = 'Adv_AprrovalStatus', 'Remarks_by_Adv'

        where = ["SCA.fk_dgacasessionid = ?", "ISNULL(S.IsRegCancel, 0) = 0"]
        params = [int(session_id)]

        if role_stage == 'advisor':
            if not is_admin:
                if not emp_id:
                    return []
                where.append("""(
                    EXISTS (SELECT 1 FROM SMS_Advisory_Committee_Mst ACM
                            INNER JOIN SMS_Advisory_Committee_Dtl ACD ON ACD.fk_adcid = ACM.pk_adcid
                            WHERE ACM.fk_stid = S.pk_sid AND ACD.fk_empid = ? AND ACD.fk_statusid = 1)
                    OR EXISTS (SELECT 1 FROM sms_AdvisoryStudentApproval ASA
                               WHERE ASA.fk_sturegid = S.pk_sid AND ASA.fk_empid = ? AND ASA.fk_stid = 1)
                )""")
                params.extend([emp_id, emp_id])
        elif role_stage == 'dean':
            if not is_admin and loc_id:
                col_ids = [int(r['pk_collegeid']) for r in DB.fetch_all("SELECT pk_collegeid FROM SMS_College_Mst WHERE fk_locid = ?", [loc_id])]
                if col_ids:
                    where.append(f"S.fk_collegeid IN ({','.join(['?'] * len(col_ids))})")
                    params.extend(col_ids)
            where.append("""NOT EXISTS (
                SELECT 1 FROM SMS_StuCourseAllocation A2
                LEFT JOIN SMS_StuCourseAllocation_Approval_staffwise APP2
                  ON APP2.fk_sturegid = A2.fk_sturegid AND APP2.fk_courseid = A2.fk_courseid AND APP2.fk_exconfigid = A2.fk_exconfigid
                WHERE A2.fk_sturegid = S.pk_sid AND A2.fk_exconfigid = SCA.fk_exconfigid
                  AND ISNULL(TRY_CONVERT(INT, APP2.fee_AprrovalStatus), 0) = 0
                  AND UPPER(LTRIM(RTRIM(ISNULL(CONVERT(VARCHAR(20), APP2.fee_AprrovalStatus), '')))) NOT IN ('A', 'Y', 'YES', 'APPROVED')
            )""")
        else:  # dean_pgs
            where.append("ISNULL(DEG.fk_degreetypeid, 0) <> 3")
            where.append("""NOT EXISTS (
                SELECT 1 FROM SMS_StuCourseAllocation A2
                LEFT JOIN SMS_StuCourseAllocation_Approval_staffwise APP2
                  ON APP2.fk_sturegid = A2.fk_sturegid AND APP2.fk_courseid = A2.fk_courseid AND APP2.fk_exconfigid = A2.fk_exconfigid
                WHERE A2.fk_sturegid = S.pk_sid AND A2.fk_exconfigid = SCA.fk_exconfigid
                  AND ISNULL(TRY_CONVERT(INT, APP2.Dean_AprrovalStatus), 0) = 0
                  AND UPPER(LTRIM(RTRIM(ISNULL(CONVERT(VARCHAR(20), APP2.Dean_AprrovalStatus), '')))) NOT IN ('A', 'Y', 'YES', 'APPROVED')
            )""")

        approved_expr = f"""(
            ISNULL(TRY_CONVERT(INT, APP.{st_col}), 0) > 0
            OR UPPER(LTRIM(RTRIM(ISNULL(CONVERT(VARCHAR(20), APP.{st_col}), '')))) IN ('A', 'Y', 'YES', 'APPROVED')
        )"""

        rows = DB.fetch_all(f"""
            SELECT TOP 200
                S.pk_sid AS sid,
                SCA.fk_exconfigid AS exconfig_id,
                COALESCE(NULLIF(LTRIM(RTRIM(S.enrollmentno)), ''), NULLIF(LTRIM(RTRIM(S.AdmissionNo)), '')) AS enrollmentno,
                LTRIM(RTRIM(ISNULL(S.fullname, ''))) AS fullname,
                LTRIM(RTRIM(ISNULL(COL.collegename, ''))) AS collegename,
                LTRIM(RTRIM(ISNULL(DEG.degreename, ''))) AS degreename,
                LTRIM(RTRIM(ISNULL(BR.Branchname, ''))) AS branchname,
                COUNT(DISTINCT SCA.fk_courseid) AS course_count,
                CASE
                    WHEN COUNT(APP.fk_courseid) = 0 THEN 0
                    WHEN SUM(CASE WHEN {approved_expr} THEN 0 ELSE 1 END) = 0 THEN 1
                    ELSE 0
                END AS is_approved,
                MAX(LTRIM(RTRIM(ISNULL(CONVERT(VARCHAR(500), APP.{rem_col}), '')))) AS remarks,
                (SELECT STUFF((
                    SELECT ', ' + LTRIM(RTRIM(C2.coursecode)) + ' (' + CAST(ISNULL(A3.crhrth1, ISNULL(A3.crhrth, 0)) AS VARCHAR) + '+' + CAST(ISNULL(A3.crhrpr1, ISNULL(A3.crhrpr, 0)) AS VARCHAR) + ')'
                    FROM SMS_StuCourseAllocation A3
                    INNER JOIN SMS_Course_Mst C2 ON C2.pk_courseid = A3.fk_courseid
                    WHERE A3.fk_sturegid = S.pk_sid AND A3.fk_exconfigid = SCA.fk_exconfigid
                    FOR XML PATH(''), TYPE
                ).value('.', 'NVARCHAR(MAX)'), 1, 2, '')) AS courses_summary
            FROM SMS_Student_Mst S
            INNER JOIN SMS_StuCourseAllocation SCA ON SCA.fk_sturegid = S.pk_sid
            LEFT JOIN SMS_College_Mst COL ON COL.pk_collegeid = S.fk_collegeid
            LEFT JOIN SMS_Degree_Mst DEG ON DEG.pk_degreeid = S.fk_degreeid
            LEFT JOIN SMS_BranchMst BR ON BR.Pk_BranchId = S.fk_branchid
            LEFT JOIN SMS_StuCourseAllocation_Approval_staffwise APP
                ON APP.fk_sturegid = SCA.fk_sturegid
               AND APP.fk_courseid = SCA.fk_courseid
               AND APP.fk_exconfigid = SCA.fk_exconfigid
            WHERE {' AND '.join(where)}
            GROUP BY S.pk_sid, SCA.fk_exconfigid, S.enrollmentno, S.AdmissionNo, S.fullname,
                     COL.collegename, DEG.degreename, BR.Branchname
            ORDER BY S.fullname
        """, params)

        if status_filter == 'pending':
            return [r for r in rows if not r['is_approved']]
        if status_filter == 'approved':
            return [r for r in rows if r['is_approved']]
        return rows

    @staticmethod
    def save_staffwise_reg_clearance(role_stage, student_keys, approve_flag, remarks_map, actor_emp_id, user_id):
        """
        Writes Advisor / College Dean / Dean PGS approval into SMS_StuCourseAllocation_Approval_staffwise
        (and syncs SMS_StuCourseAllocation.IsCollegeApproved for College Dean — 100% old-system parity).
        student_keys: list of "<sid>|<exconfig_id>"
        """
        role_stage = (role_stage or 'advisor').strip().lower()
        cfg = {
            'advisor': ('Adv_AprrovalStatus', 'Remarks_by_Adv', 'fk_Advid', None),
            'dean': ('Dean_AprrovalStatus', 'Remarks_by_Dean', 'fk_Deanid', 'lastupdated_dean'),
            'dean_pgs': ('Deanpgs_AprrovalStatus', 'Remarks_by_Deanpgs', 'fk_Deanpgsid', 'lastupdated_deanpgs'),
        }.get(role_stage)
        if not cfg:
            return 0
        st_col, rem_col, id_col, ts_col = cfg
        is_app = 1 if approve_flag else 0
        actor_val = actor_emp_id or user_id
        updated = 0

        for sk in (student_keys or []):
            parts = str(sk or '').split('|')
            if len(parts) < 2:
                continue
            sid = safe_int(parts[0], 0)
            excfg_id = safe_int(parts[1], 0)
            if not sid or not excfg_id:
                continue
            rem = safe_str((remarks_map or {}).get(sk, ''), 300)

            allocs = DB.fetch_all(
                "SELECT * FROM SMS_StuCourseAllocation WHERE fk_sturegid = ? AND fk_exconfigid = ?",
                [sid, excfg_id],
            )
            for alloc in allocs:
                exists = DB.fetch_one("""
                    SELECT Pk_stucoursealloc_staffid FROM SMS_StuCourseAllocation_Approval_staffwise
                    WHERE fk_sturegid = ? AND fk_courseid = ? AND fk_exconfigid = ?
                """, [sid, alloc['fk_courseid'], excfg_id])
                if exists:
                    ts_set = f", {ts_col} = GETDATE()" if ts_col else ""
                    DB.execute(f"""
                        UPDATE SMS_StuCourseAllocation_Approval_staffwise
                        SET {st_col} = ?, {rem_col} = ?, {id_col} = ?,
                            Lastupdatedby = ?, lastupdated = GETDATE(){ts_set}
                        WHERE Pk_stucoursealloc_staffid = ?
                    """, [is_app, rem, actor_val, user_id, exists['Pk_stucoursealloc_staffid']])
                else:
                    ts_c = f", {ts_col}" if ts_col else ""
                    ts_v = ", GETDATE()" if ts_col else ""
                    DB.execute(f"""
                        INSERT INTO SMS_StuCourseAllocation_Approval_staffwise (
                            fk_sturegid, fk_courseid, fk_degreecycleid_alloc, fk_degreecycleid,
                            fk_dgacasessionid_alloc, fk_dgacasessionid, fk_exconfigid,
                            {st_col}, {rem_col}, {id_col}, Lastupdatedby, lastupdated{ts_c}, fk_stucourseallocid
                        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, GETDATE(){ts_v}, ?)
                    """, [
                        sid, alloc['fk_courseid'], alloc.get('fk_degreecycleid_alloc'), alloc.get('fk_degreecycleid'),
                        alloc.get('fk_dgacasessionid_alloc'), alloc.get('fk_dgacasessionid'), excfg_id,
                        is_app, rem, actor_val, user_id, alloc['Pk_stucourseallocid'],
                    ])

                if role_stage == 'dean':
                    DB.execute("""
                        UPDATE SMS_StuCourseAllocation
                        SET IsCollegeApproved = ?,
                            CollegeApproveDate = CASE WHEN ? = 1 THEN GETDATE() ELSE NULL END,
                            LastUpdated = GETDATE()
                        WHERE Pk_stucourseallocid = ?
                    """, [is_app, is_app, alloc['Pk_stucourseallocid']])
            updated += 1
        return updated

    # ==================================================================
    # 6. CLONE PREVIOUS SESSION COURSE OFFERS & TEACHER ASSIGNMENTS (SR. 9)
    # ==================================================================
    @staticmethod
    def get_clone_preview(source_session_id, target_session_id, parity='ODD',
                          emp_id='', loc_id='', dept_filter='', college_filter=0,
                          is_hod=False, is_dean=False, is_admin=False):
        """
        Preview all Course Offers & Teacher Assignments from `source_session_id` that can be
        1-click cloned into `target_session_id`, showing which ones already exist in target.
        Zero DDL, strictly scoped to HOD dept / Dean college, and writes via classic tables.
        """
        if not source_session_id or not target_session_id:
            return []

        params = [int(source_session_id)]
        where = [
            "H.fk_dgacasessionid = ?",
            "ISNULL(HD.courseActive, 1) = 1",
            "LOWER(LTRIM(RTRIM(ISNULL(C.coursecode, '')))) NOT LIKE 'deleted%'",
        ]
        if parity == 'ODD':
            where.append("SEM.semesterorder % 2 = 1")
        elif parity == 'EVEN':
            where.append("SEM.semesterorder % 2 = 0")
        if college_filter:
            where.append("H.fk_collegeid = ?")
            params.append(int(college_filter))

        if is_admin:
            if dept_filter:
                where.append("C.fk_DeptEmpid = ?")
                params.append(dept_filter)
        elif is_hod and emp_id:
            dept_sql, dept_params, _err = SmartDeskExtModel._hod_dept_sql(emp_id, is_admin=False)
            if dept_sql:
                where.append(dept_sql.replace(" AND ", "", 1))
                params.extend(dept_params)
            else:
                return []
        elif is_dean and loc_id:
            col_ids = [int(r['pk_collegeid']) for r in DB.fetch_all("SELECT pk_collegeid FROM SMS_College_Mst WHERE fk_locid = ?", [loc_id])]
            if col_ids and not college_filter:
                where.append(f"H.fk_collegeid IN ({','.join(['?'] * len(col_ids))})")
                params.extend(col_ids)

        rows = DB.fetch_all(f"""
            SELECT DISTINCT TOP 350
                H.fk_collegeid AS college_id,
                LTRIM(RTRIM(COL.collegename)) AS collegename,
                COALESCE(H.degreeid, DC.fk_degreeid) AS degree_id,
                LTRIM(RTRIM(DEG.degreename)) AS degreename,
                ISNULL(DEG.fk_degreetypeid, 0) AS degreetype_id,
                COALESCE(HD.semesterid, H.fk_semesterid, H.semesterid, DC.fk_semesterid) AS semester_id,
                LTRIM(RTRIM(SEM.semester_roman)) AS semester_roman,
                SEM.semesterorder,
                COALESCE(H.Yearid, DC.fk_degreeyearid, SEM.fk_degreeyearid, 1) AS year_id,
                ISNULL(COALESCE(HD.branchid, H.fk_specializationid, DC.fk_branchid), 0) AS branch_id,
                LTRIM(RTRIM(ISNULL(BR.Branchname, ''))) AS branchname,
                HD.fk_courseid AS course_id,
                LTRIM(RTRIM(C.coursecode)) AS coursecode,
                LTRIM(RTRIM(C.coursename)) AS coursename,
                ISNULL(C.crhr_theory, 0) AS crhr_theory,
                ISNULL(C.crhr_practical, 0) AS crhr_practical,
                CASE WHEN EXISTS (
                    SELECT 1 FROM SMS_CourseAllocationSemesterwiseByHOD H2
                    INNER JOIN SMS_CourseAllocationSemesterwiseByHOD_Dtl HD2 ON HD2.fk_courseallocid = H2.Pk_courseallocid
                    LEFT JOIN SMS_DegreeCycle_Mst DC2 ON DC2.pk_degreecycleid = H2.fk_degreecycleid
                    WHERE H2.fk_dgacasessionid = ?
                      AND H2.fk_collegeid = H.fk_collegeid
                      AND COALESCE(H2.degreeid, DC2.fk_degreeid) = COALESCE(H.degreeid, DC.fk_degreeid)
                      AND COALESCE(HD2.semesterid, H2.fk_semesterid, H2.semesterid, DC2.fk_semesterid) = COALESCE(HD.semesterid, H.fk_semesterid, H.semesterid, DC.fk_semesterid)
                      AND HD2.fk_courseid = HD.fk_courseid
                      AND ISNULL(HD2.courseActive, 1) = 1
                ) THEN 1 ELSE 0 END AS target_offered
            FROM SMS_CourseAllocationSemesterwiseByHOD H
            INNER JOIN SMS_CourseAllocationSemesterwiseByHOD_Dtl HD ON HD.fk_courseallocid = H.Pk_courseallocid
            LEFT JOIN SMS_DegreeCycle_Mst DC ON DC.pk_degreecycleid = H.fk_degreecycleid
            INNER JOIN SMS_College_Mst COL ON COL.pk_collegeid = H.fk_collegeid
            INNER JOIN SMS_Degree_Mst DEG ON DEG.pk_degreeid = COALESCE(H.degreeid, DC.fk_degreeid)
            INNER JOIN SMS_Semester_Mst SEM ON SEM.pk_semesterid = COALESCE(HD.semesterid, H.fk_semesterid, H.semesterid, DC.fk_semesterid)
            INNER JOIN SMS_Course_Mst C ON C.pk_courseid = HD.fk_courseid
            LEFT JOIN SMS_BranchMst BR ON BR.Pk_BranchId = COALESCE(HD.branchid, H.fk_specializationid, DC.fk_branchid)
            WHERE {' AND '.join(where)}
            ORDER BY collegename, coursecode, degreename, semesterorder
        """, [int(target_session_id)] + params)

        # Fetch source & target teacher assignments for these courses in bulk
        src_teachers = {}
        tgt_teachers = {}
        cids = sorted({int(r['course_id']) for r in rows})
        if cids:
            ph = ','.join(['?'] * len(cids))
            for t in DB.fetch_all(f"""
                SELECT DISTINCT TM.fk_collegeid, TM.fk_degreeid, TM.fk_semesterid, TD.fk_courseid,
                       TM.fk_employeeid, LTRIM(RTRIM(ISNULL(E.empname, ''))) AS empname,
                       LTRIM(RTRIM(ISNULL(TM.CourseType, 'T'))) AS ctype,
                       ISNULL(TD.IsMainTeacher, 0) AS is_main
                FROM SMS_TCourseAlloc_Mst TM
                INNER JOIN SMS_TCourseAlloc_Dtl TD ON TD.fk_tcourseallocid = TM.pk_tcourseallocid
                LEFT JOIN SAL_Employee_Mst E ON E.pk_empid = TM.fk_employeeid
                WHERE TM.fk_sessionid = ? AND TD.fk_courseid IN ({ph}) AND ISNULL(TD.Isactive, 1) = 1
            """, [int(source_session_id)] + cids):
                k = (int(t['fk_collegeid']), int(t['fk_degreeid']), int(t['fk_semesterid']), int(t['fk_courseid']))
                src_teachers.setdefault(k, []).append(t)

            for t in DB.fetch_all(f"""
                SELECT DISTINCT TM.fk_collegeid, TM.fk_degreeid, TM.fk_semesterid, TD.fk_courseid,
                       TM.fk_employeeid, LTRIM(RTRIM(ISNULL(E.empname, ''))) AS empname
                FROM SMS_TCourseAlloc_Mst TM
                INNER JOIN SMS_TCourseAlloc_Dtl TD ON TD.fk_tcourseallocid = TM.pk_tcourseallocid
                LEFT JOIN SAL_Employee_Mst E ON E.pk_empid = TM.fk_employeeid
                WHERE TM.fk_sessionid = ? AND TD.fk_courseid IN ({ph}) AND ISNULL(TD.Isactive, 1) = 1
            """, [int(target_session_id)] + cids):
                k = (int(t['fk_collegeid']), int(t['fk_degreeid']), int(t['fk_semesterid']), int(t['fk_courseid']))
                tgt_teachers.setdefault(k, []).append(t)

        # Deduplicate cleanly by (college_id, degree_id, semester_id, branch_id, course_id)
        seen = set()
        out = []
        for r in rows:
            dk = (int(r['college_id']), int(r['degree_id']), int(r['semester_id']), int(r['branch_id']), int(r['course_id']))
            if dk in seen:
                continue
            seen.add(dk)
            tk = (int(r['college_id']), int(r['degree_id']), int(r['semester_id']), int(r['course_id']))
            st_list = src_teachers.get(tk, [])
            tt_list = tgt_teachers.get(tk, [])
            r['source_teachers'] = st_list
            r['target_teachers'] = tt_list
            r['target_has_teacher'] = len(tt_list) > 0
            # Exact format expected by SmartDeskModel.save_hod_multi_location_offer: cid|col|deg|sem|yr|excfg(0)
            r['clone_key'] = f"{r['course_id']}|{r['college_id']}|{r['degree_id']}|{r['semester_id']}|{r['year_id']}|0"
            out.append(r)
        return out

    @staticmethod
    def execute_clone_session(source_session_id, target_session_id, clone_keys,
                              copy_teachers=True, user_id='', emp_id=''):
        """
        Clones selected Course Offers (via SmartDeskModel.save_hod_multi_location_offer) AND
        optionally Teacher Assignments (via SmartDeskModel.assign_teacher_to_slots ->
        AcademicsModel.save_teacher_course_assignment) — 100% identical to classic screens!
        """
        if not clone_keys or int(source_session_id) == int(target_session_id):
            return 0, 0, 'Select at least one course slot and choose distinct Source & Target sessions.'

        # 1. Clone Course Offers via the exact verified SmartDeskModel.save_hod_multi_location_offer()
        offers_saved, slots_saved = SmartDeskModel.save_hod_multi_location_offer(
            int(target_session_id), clone_keys, user_id, emp_id or user_id,
        )

        # 2. Optionally clone Teacher Assignments via SmartDeskModel.assign_teacher_to_slots()
        teachers_cloned = 0
        if copy_teachers:
            done_teacher_keys = set()
            for ck in clone_keys:
                parts = str(ck or '').split('|')
                if len(parts) < 5:
                    continue
                crs_id, col_id, deg_id, sem_id = [safe_int(x, 0) for x in parts[:4]]
                if not (crs_id and col_id and deg_id and sem_id):
                    continue

                src_t = DB.fetch_all("""
                    SELECT DISTINCT TM.fk_employeeid,
                           UPPER(LTRIM(RTRIM(ISNULL(TM.coursetype, 'T')))) AS ctype,
                           ISNULL(TD.IsMainTeacher, 0) AS is_main
                    FROM SMS_TCourseAlloc_Mst TM
                    INNER JOIN SMS_TCourseAlloc_Dtl TD ON TD.fk_tcourseallocid = TM.pk_tcourseallocid
                    WHERE TM.fk_sessionid = ? AND TM.fk_collegeid = ? AND TM.fk_degreeid = ?
                      AND TM.fk_semesterid = ? AND TD.fk_courseid = ? AND ISNULL(TD.Isactive, 1) = 1
                """, [int(source_session_id), col_id, deg_id, sem_id, crs_id])

                for t in src_t:
                    t_emp = (t.get('fk_employeeid') or '').strip()
                    ctype = (t.get('ctype') or 'T').strip()[:1].upper()
                    if ctype not in ('T', 'P'):
                        ctype = 'T'
                    tk = (col_id, deg_id, sem_id, crs_id, t_emp, ctype)
                    if not t_emp or tk in done_teacher_keys:
                        continue
                    done_teacher_keys.add(tk)

                    # Skip if teacher already assigned in target session for this slot
                    already = DB.fetch_scalar("""
                        SELECT TOP 1 1
                        FROM SMS_TCourseAlloc_Mst TM
                        INNER JOIN SMS_TCourseAlloc_Dtl TD ON TD.fk_tcourseallocid = TM.pk_tcourseallocid
                        WHERE TM.fk_sessionid = ? AND TM.fk_collegeid = ? AND TM.fk_degreeid = ?
                          AND TM.fk_semesterid = ? AND TD.fk_courseid = ? AND TM.fk_employeeid = ?
                          AND UPPER(LTRIM(RTRIM(ISNULL(TM.coursetype, 'T')))) = ? AND ISNULL(TD.Isactive, 1) = 1
                    """, [int(target_session_id), col_id, deg_id, sem_id, crs_id, t_emp, ctype])
                    if already:
                        continue

                    slot_key = f"{col_id}|{deg_id}|{sem_id}|0|{ctype}|0"
                    cnt = SmartDeskModel.assign_teacher_to_slots(
                        int(target_session_id), crs_id, t_emp, [slot_key],
                        is_main_teacher=bool(t.get('is_main')), user_id=user_id,
                    )
                    teachers_cloned += int(cnt or 0)

        msg = f"Cloned cleanly: {offers_saved} course offer(s) across {slots_saved} slot(s)"
        if copy_teachers:
            msg += f" + {teachers_cloned} teacher assignment(s)"
        msg += " into target session!"
        return offers_saved, teachers_cloned, msg
