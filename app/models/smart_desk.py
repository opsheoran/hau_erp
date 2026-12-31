"""
Smart Academic Desk Model (100% Additive Quick Shortcut Layer for HAU ERP).

Reads & writes the EXACT existing HAU ERP tables with zero schema changes and zero
modification to classic screens:
  - Course Offer        -> SMS_CourseAllocationSemesterwiseByHOD & _Dtl
  - Teacher Assignment  -> SMS_TCourseAlloc_Mst & _Dtl (location + degree + T/P + batch/group aware)
  - Attendance          -> FMS_StudentAttendance_Mst & _Dtls
  - Marks Entry         -> SMS_StuExamMarks_Dtl (strict lock/approval guards & degree-specific fk_dgexammapid)
"""
from collections import OrderedDict
from datetime import datetime
from app.db import DB
from app.models.academics import AcademicsModel, CourseAllocationModel
from app.models.student_attendance import StudentAttendanceModel
from app.models.nav import NavModel
from app.security import is_portal_admin, safe_int, safe_str, safe_date_iso


class SmartDeskModel:
    # ------------------------------------------------------------------
    # ROLE & CONTEXT DETECTION
    # ------------------------------------------------------------------
    @staticmethod
    def get_current_session():
        row = DB.fetch_one("""
            SELECT TOP 1 pk_sessionid AS id, LTRIM(RTRIM(sessionname)) AS name
            FROM SMS_AcademicSession_Mst
            ORDER BY sessionorder DESC, pk_sessionid DESC
        """)
        return row or {'id': 77, 'name': ''}

    @staticmethod
    def get_recent_sessions(limit=8):
        return DB.fetch_all(f"""
            SELECT TOP {int(limit)} pk_sessionid AS id, LTRIM(RTRIM(sessionname)) AS name
            FROM SMS_AcademicSession_Mst
            ORDER BY sessionorder DESC, pk_sessionid DESC
        """)

    @staticmethod
    def get_user_desk_profile(user_id, emp_id, loc_id=''):
        """
        Determines which Smart Desk (Quick Mode) tabs & actions are allowed for the logged-in user
        at `loc_id` STRICTLY based on `UM_UserPageRights` (`AllowView = 1`) for that location.
        Super Admins receive full access; regular users ONLY see Quick tabs whose underlying classic
        ERP pages they are explicitly granted in `UM_UserPageRights` (100% live rights parity).
        """
        is_admin = bool(user_id and (is_portal_admin(user_id) or NavModel._is_super_admin(user_id)))
        emp_id = (emp_id or '').strip()
        loc = str(loc_id or '').strip()

        def _norm(s):
            return " ".join(str(s or "").strip().split()).lower()

        profile = {
            'is_admin': is_admin,
            'is_teacher': False,
            'is_hod': False,
            'is_dean': False,
            'is_dean_pgs': False,
            'is_advisor': False,
            'is_coe': False,
            'is_registrar': False,
            # Granular per-page-right VIEW capabilities (strictly from UM_UserPageRights)
            'can_my_courses': False,
            'can_marks_regular': False,
            'can_attendance': False,
            'can_special_igrade': False,
            'can_special_supp': False,
            'can_special_reval': False,
            'can_special_revised': False,
            'can_special_ncc': False,
            'can_special_marks': False,
            'can_teacher_approvals': False,
            'can_teacher_appr_reg': False,
            'can_teacher_appr_addwith': False,
            'can_teacher_appr_igrade': False,
            'can_quick_offer': False,
            'can_multi_assign': False,
            'can_batch_split': False,
            'can_hod_cockpit': False,
            'can_hod_clone': False,
            'can_marks_hod': False,
            'can_marks_dean_pgs': False,
            'can_marks_coe': False,
            'can_marks_registrar': False,
            'can_marks_approve': False,
            # Exact PG Advisory / Course Plan / Reg Clearance sub-tab view flags (Mod 55)
            'can_adv_hod': False,
            'can_adv_dean': False,
            'can_adv_pgs': False,
            'can_ppw_pgs': False,
            'can_aw_advisor': False,
            'can_ig_pgs': False,
            'can_reg_advisor': False,
            'can_reg_dean': False,
            'can_reg_pgs': False,
            'can_pg_advisory': False,
            # Exact PG Course Allotment live page rights (Mod 55)
            'can_pg_course_alloc': False,
            'can_hod_req_course_alloc': False,
            # Grade Submission Last Date Config rights (Event 67 PG by Dean PGS, Event 66 UG/MBA by COE/Registrar)
            'can_set_pg_deadline': False,
            'can_set_ug_deadline': False,
            'can_manage_deadlines': False,
            'can_approvals_hub': False,
            # Granular WRITE (AllowAdd/AllowUpdate) & DELETE (AllowDelete) flags
            'can_write_marks_regular': False,
            'can_write_attendance': False,
            'can_write_special_igrade': False,
            'can_write_special_supp': False,
            'can_write_special_reval': False,
            'can_write_special_revised': False,
            'can_write_special_ncc': False,
            'can_write_teacher_appr_reg': False,
            'can_write_teacher_appr_addwith': False,
            'can_write_teacher_appr_igrade': False,
            'can_write_quick_offer': False,
            'can_write_multi_assign': False,
            'can_delete_multi_assign': False,
            'can_write_hod_clone': False,
            'can_write_marks_hod': False,
            'can_write_marks_dean_pgs': False,
            'can_write_marks_coe': False,
            'can_write_marks_registrar': False,
            'can_write_adv_hod': False,
            'can_write_adv_dean': False,
            'can_write_adv_pgs': False,
            'can_write_ppw_pgs': False,
            'can_write_aw_advisor': False,
            'can_write_ig_pgs': False,
            'can_write_reg_advisor': False,
            'can_write_reg_dean': False,
            'can_write_reg_pgs': False,
            'emp_id': emp_id,
            'emp_name': '',
            'emp_code': '',
            'dept_names': [],
            'assigned_course_count': 0,
            'current_session': SmartDeskModel.get_current_session(),
            'show_shortcut': False,
        }
        cur_sid = profile['current_session']['id']

        if emp_id:
            emp = DB.fetch_one("""
                SELECT TOP 1 LTRIM(RTRIM(ISNULL(E.empname, ''))) AS empname,
                       LTRIM(RTRIM(ISNULL(E.empcode, ''))) AS empcode,
                       E.fk_deptid, E.fk_locid
                FROM SAL_Employee_Mst E
                WHERE E.pk_empid = ?
            """, [emp_id])
            if emp:
                profile['emp_name'] = emp['empname']
                profile['emp_code'] = emp['empcode']

            dept_ctx = AcademicsModel.get_hod_department_context(emp_id)
            if dept_ctx and dept_ctx.get('hr_departments'):
                profile['dept_names'] = [d.get('name', '').strip() for d in dept_ctx['hr_departments'] if d.get('name')]

            # Count distinct courses assigned to this teacher (purely informational KPI badge)
            c_cnt = DB.fetch_scalar("""
                SELECT COUNT(DISTINCT td.fk_courseid)
                FROM SMS_TCourseAlloc_Mst tm
                INNER JOIN SMS_TCourseAlloc_Dtl td ON td.fk_tcourseallocid = tm.pk_tcourseallocid
                WHERE tm.fk_employeeid = ? AND tm.fk_sessionid = ? AND ISNULL(td.Isactive, 1) = 1
            """, [emp_id, cur_sid]) or 0
            if not c_cnt:
                latest_tc_sid = DB.fetch_scalar("""
                    SELECT TOP 1 tm.fk_sessionid
                    FROM SMS_TCourseAlloc_Mst tm
                    INNER JOIN SMS_TCourseAlloc_Dtl td ON td.fk_tcourseallocid = tm.pk_tcourseallocid
                    INNER JOIN SMS_AcademicSession_Mst s ON s.pk_sessionid = tm.fk_sessionid
                    WHERE tm.fk_employeeid = ? AND ISNULL(td.Isactive, 1) = 1
                    ORDER BY s.sessionorder DESC, tm.fk_sessionid DESC
                """, [emp_id])
                if latest_tc_sid:
                    c_cnt = DB.fetch_scalar("""
                        SELECT COUNT(DISTINCT td.fk_courseid)
                        FROM SMS_TCourseAlloc_Mst tm
                        INNER JOIN SMS_TCourseAlloc_Dtl td ON td.fk_tcourseallocid = tm.pk_tcourseallocid
                        WHERE tm.fk_employeeid = ? AND tm.fk_sessionid = ? AND ISNULL(td.Isactive, 1) = 1
                    """, [emp_id, latest_tc_sid]) or 0
            profile['assigned_course_count'] = int(c_cnt)

        if is_admin:
            for k, v in list(profile.items()):
                if isinstance(v, bool):
                    profile[k] = True
            return profile

        if not user_id:
            return profile

        # Fetch all granted UM_UserPageRights for (user_id, selected_loc) in one cached call
        all_rights = NavModel.get_user_page_rights(user_id, loc) or []
        view_any, write_any, del_any = set(), set(), set()
        view_by_mod, write_by_mod, del_by_mod = {}, {}, {}
        for r in all_rights:
            if not r.get('AllowView'):
                continue
            np = _norm(r.get('PageName'))
            mid = str(r.get('fk_moduleId') or '')
            view_any.add(np)
            view_by_mod.setdefault(mid, set()).add(np)
            if r.get('AllowAdd') or r.get('AllowUpdate'):
                write_any.add(np)
                write_by_mod.setdefault(mid, set()).add(np)
            if r.get('AllowDelete'):
                del_any.add(np)
                del_by_mod.setdefault(mid, set()).add(np)

        def _has(captions, mod_id=None, kind='view'):
            if kind == 'write':
                pool = write_by_mod.get(str(mod_id), set()) if mod_id is not None else write_any
            elif kind == 'delete':
                pool = del_by_mod.get(str(mod_id), set()) if mod_id is not None else del_any
            else:
                pool = view_by_mod.get(str(mod_id), set()) if mod_id is not None else view_any
            return any(_norm(c) in pool for c in captions)

        # 1. Teacher Marks / Attendance / Special Marks (View + Write)
        _marks_reg_caps = (
            'Student Marks Entry(PG/PHD) By Teacher',
            'Student Marks Entry(UG and MBA)',
            'Student Marks Entry(COE)',
            'Student Marks Entry(@COE)',
            'Teacher Assigned Courses for Student Marks Entry(PG/PHD)',
        )
        profile['can_marks_regular'] = _has(_marks_reg_caps, mod_id='56', kind='view')
        profile['can_write_marks_regular'] = _has(_marks_reg_caps, mod_id='56', kind='write')

        _att_caps = ('Student Attendance PG', 'Student Attendance UG and MBA', 'Student Attendance')
        profile['can_attendance'] = _has(_att_caps, mod_id='74', kind='view') or _has(('Student Attendance PG', 'Student Attendance UG and MBA'), kind='view')
        profile['can_write_attendance'] = _has(_att_caps, mod_id='74', kind='write') or _has(('Student Attendance PG', 'Student Attendance UG and MBA'), kind='write')

        _sp_ig = ('Student Marks Entry(Igrade)',)
        _sp_sup = ('Student Marks Entry(Supplementary)', 'Student Marks Entry (Supplementary)')
        _sp_rev = ('Student Marks Entry(Re-Evaluation)',)
        _sp_rvs = (
            'Student Marks Entry(Revised)',
            'Student Marks Entry(Revised PG/PHD)',
            'Student Marks Entry(PG/PhD Summer)',
            'Student Marks Entry PG/PhD Summer',
        )
        _sp_ncc = ('Student Grading (NCC/NSS)', 'Student Grading')

        profile['can_special_igrade'] = _has(_sp_ig, mod_id='56', kind='view')
        profile['can_write_special_igrade'] = _has(_sp_ig, mod_id='56', kind='write')
        profile['can_special_supp'] = _has(_sp_sup, mod_id='56', kind='view')
        profile['can_write_special_supp'] = _has(_sp_sup, mod_id='56', kind='write')
        profile['can_special_reval'] = _has(_sp_rev, mod_id='56', kind='view')
        profile['can_write_special_reval'] = _has(_sp_rev, mod_id='56', kind='write')
        profile['can_special_revised'] = _has(_sp_rvs, mod_id='56', kind='view')
        profile['can_write_special_revised'] = _has(_sp_rvs, mod_id='56', kind='write')
        profile['can_special_ncc'] = _has(_sp_ncc, mod_id='56', kind='view')
        profile['can_write_special_ncc'] = _has(_sp_ncc, mod_id='56', kind='write')

        profile['can_special_marks'] = any((
            profile['can_special_igrade'], profile['can_special_supp'],
            profile['can_special_reval'], profile['can_special_revised'], profile['can_special_ncc'],
        ))
        profile['can_my_courses'] = bool(
            profile['can_marks_regular'] or profile['can_attendance'] or profile['can_special_marks']
        )

        # 2. Inline Teacher Approvals (View + Write per exact sub-tab)
        _ta_reg = ('Course Allocation Approval For UG/PG[By Teacher]',)
        _ta_aw = ('Addition/withdrawal Approval by Teacher',)
        _ta_ig = ('I-Grade Approval by Teacher',)
        profile['can_teacher_appr_reg'] = _has(_ta_reg, mod_id='55', kind='view')
        profile['can_write_teacher_appr_reg'] = _has(_ta_reg, mod_id='55', kind='write')
        profile['can_teacher_appr_addwith'] = _has(_ta_aw, mod_id='55', kind='view')
        profile['can_write_teacher_appr_addwith'] = _has(_ta_aw, mod_id='55', kind='write')
        profile['can_teacher_appr_igrade'] = _has(_ta_ig, mod_id='55', kind='view')
        profile['can_write_teacher_appr_igrade'] = _has(_ta_ig, mod_id='55', kind='write')
        profile['can_teacher_approvals'] = bool(
            profile['can_teacher_appr_reg'] or profile['can_teacher_appr_addwith'] or profile['can_teacher_appr_igrade']
        )
        profile['is_teacher'] = bool(profile['can_my_courses'] or profile['can_teacher_approvals'])

        # 3. HOD / Dean Course Offer, Teacher Assignment & Batch Split (strict live policy)
        _offer_caps = ('Course Offer (By HOD)',)
        _assign_caps = ('Teacher Course Assignment', 'Teacher Course Allocation(on Hod login)')
        profile['can_quick_offer'] = _has(_offer_caps, mod_id='55', kind='view')
        profile['can_write_quick_offer'] = _has(_offer_caps, mod_id='55', kind='write')
        profile['can_multi_assign'] = _has(_assign_caps, mod_id='55', kind='view')
        profile['can_write_multi_assign'] = _has(_assign_caps, mod_id='55', kind='write')
        profile['can_delete_multi_assign'] = _has(_assign_caps, mod_id='55', kind='delete')
        # Strict live ERP: Batch creation/split ONLY if user has Class - Batch Master write rights (Mod 55)
        profile['can_batch_split'] = _has(('Class - Batch Master',), mod_id='55', kind='write')
        profile['can_hod_clone'] = bool(profile['can_quick_offer'] or profile['can_multi_assign'])
        profile['can_write_hod_clone'] = bool(profile['can_write_quick_offer'] or profile['can_write_multi_assign'])
        profile['can_hod_cockpit'] = bool(
            profile['can_quick_offer']
            or _has(('Marks Entry Status', 'Marks Entry Status For PG/PHD', 'Marks Entry Status for UG and MBA', 'HOD Marks Approval'), mod_id='56', kind='view')
        )

        # Exact live PG/PhD Course Allotment rights (Mod 55)
        profile['can_pg_course_alloc'] = _has(('Course Allocation(For PG)',), mod_id='55', kind='view')
        profile['can_hod_req_course_alloc'] = _has(('Course Allocation(HOD on Request)',), mod_id='55', kind='view')

        # 4. Marks Approval Stages (strictly per granted approval page in Mod 56: View + Write)
        profile['can_marks_hod'] = _has(('HOD Marks Approval',), mod_id='56', kind='view')
        profile['can_write_marks_hod'] = _has(('HOD Marks Approval',), mod_id='56', kind='write')
        profile['can_marks_dean_pgs'] = _has(('DeanPGS Marks Approval',), mod_id='56', kind='view')
        profile['can_write_marks_dean_pgs'] = _has(('DeanPGS Marks Approval',), mod_id='56', kind='write')
        profile['can_marks_coe'] = _has(('COE Marks Approval',), mod_id='56', kind='view')
        profile['can_write_marks_coe'] = _has(('COE Marks Approval',), mod_id='56', kind='write')
        profile['can_marks_registrar'] = _has(('Registrar Approval',), mod_id='56', kind='view')
        profile['can_write_marks_registrar'] = _has(('Registrar Approval',), mod_id='56', kind='write')
        profile['can_marks_approve'] = bool(
            profile['can_marks_hod'] or profile['can_marks_dean_pgs']
            or profile['can_marks_coe'] or profile['can_marks_registrar']
        )

        # Grade Submission Last Date Configuration Rights (writes to existing Event Assignment tables:
        # Event 67 'Exam Marks Feeding For PG' by Dean PGS; Event 66 'Exam Marks Feeding For UG' by COE/Registrar)
        _has_event_assign_write = _has(('Event Assignment',), mod_id='55', kind='write')
        profile['can_set_pg_deadline'] = bool(_has_event_assign_write or profile['can_write_marks_dean_pgs'])
        profile['can_set_ug_deadline'] = bool(_has_event_assign_write or profile['can_write_marks_coe'] or profile['can_write_marks_registrar'])
        profile['can_manage_deadlines'] = bool(profile['can_set_pg_deadline'] or profile['can_set_ug_deadline'])

        # 5. PG Advisory / PPW / Add-Withdrawal / I-Grade / Reg Clearance (exact Mod 55 pages: View + Write)
        _adv_hod_caps = ('HOD Approval',)
        _adv_dean_caps = ('College Dean Approval',)
        _adv_pgs_caps = ('Dean PGS Approval', 'Dean PGS approval (advisory committee)')
        _ppw_pgs_caps = ('Dean PGS Approval', 'Dean PGS approval (Course plan)')
        _aw_adv_caps = ('Addition/withdrawal Approval by Major Advisor',)
        _ig_pgs_caps = ('I-Grade Approval By Dean Pgs', 'I-Grade Approval by Dean PGS', 'Igrade Approval by Dean PGS')
        _reg_adv_caps = ('Course Allocation Approval For UG/PG[By Advisor]',)
        _reg_dean_caps = ('Course Allocation Approval For UG/PG [By Dean]', 'Course Allocation Approval For UG/PG  [By Dean]')
        _reg_pgs_caps = ('Course Allocation Approval For PG [By DeanPGS]',)

        profile['can_adv_hod'] = _has(_adv_hod_caps, mod_id='55', kind='view')
        profile['can_write_adv_hod'] = _has(_adv_hod_caps, mod_id='55', kind='write')
        profile['can_adv_dean'] = _has(_adv_dean_caps, mod_id='55', kind='view')
        profile['can_write_adv_dean'] = _has(_adv_dean_caps, mod_id='55', kind='write')
        profile['can_adv_pgs'] = _has(_adv_pgs_caps, mod_id='55', kind='view')
        profile['can_write_adv_pgs'] = _has(_adv_pgs_caps, mod_id='55', kind='write')
        profile['can_ppw_pgs'] = _has(_ppw_pgs_caps, mod_id='55', kind='view')
        profile['can_write_ppw_pgs'] = _has(_ppw_pgs_caps, mod_id='55', kind='write')
        profile['can_aw_advisor'] = _has(_aw_adv_caps, mod_id='55', kind='view')
        profile['can_write_aw_advisor'] = _has(_aw_adv_caps, mod_id='55', kind='write')
        profile['can_ig_pgs'] = _has(_ig_pgs_caps, mod_id='55', kind='view')
        profile['can_write_ig_pgs'] = _has(_ig_pgs_caps, mod_id='55', kind='write')
        profile['can_reg_advisor'] = _has(_reg_adv_caps, mod_id='55', kind='view')
        profile['can_write_reg_advisor'] = _has(_reg_adv_caps, mod_id='55', kind='write')
        profile['can_reg_dean'] = _has(_reg_dean_caps, mod_id='55', kind='view')
        profile['can_write_reg_dean'] = _has(_reg_dean_caps, mod_id='55', kind='write')
        profile['can_reg_pgs'] = _has(_reg_pgs_caps, mod_id='55', kind='view')
        profile['can_write_reg_pgs'] = _has(_reg_pgs_caps, mod_id='55', kind='write')

        profile['can_pg_advisory'] = any((
            profile['can_adv_hod'], profile['can_adv_dean'], profile['can_adv_pgs'],
            profile['can_ppw_pgs'], profile['can_aw_advisor'], profile['can_ig_pgs'],
            profile['can_reg_advisor'], profile['can_reg_dean'], profile['can_reg_pgs'],
        ))

        # 6. Role flags derived strictly from UM_UserPageRights (never bypassing page rights)
        profile['is_hod'] = bool(
            profile['can_quick_offer'] or profile['can_multi_assign']
            or profile['can_marks_hod'] or profile['can_adv_hod']
        )
        profile['is_dean'] = bool(
            profile['can_adv_dean'] or profile['can_reg_dean']
            or _has(('I-Grade Approval By Dean', 'Addition/withdrawal Approval by Dean'), mod_id='55', kind='view')
        )
        profile['is_dean_pgs'] = bool(
            profile['can_marks_dean_pgs'] or profile['can_adv_pgs']
            or profile['can_ppw_pgs'] or profile['can_reg_pgs'] or profile['can_ig_pgs']
        )
        profile['is_coe'] = profile['can_marks_coe']
        profile['is_registrar'] = bool(
            profile['can_marks_registrar']
            or _has(('Course Allocation Approval For UG/PG [By Registrar]', 'Course Allocation Approval  For UG/PG [By Registrar]'), mod_id='55', kind='view')
        )
        profile['is_advisor'] = bool(profile['can_aw_advisor'] or profile['can_reg_advisor'])

        # 7. All Approvals Hub (strictly if user has at least one approval page granted)
        profile['can_approvals_hub'] = bool(
            profile['can_teacher_approvals']
            or profile['can_marks_approve']
            or profile['can_pg_advisory']
            or profile['is_dean']
            or profile['is_dean_pgs']
            or profile['is_registrar']
            or _has(('Course Allocation Approval For UG/PG[By DSW]', 'Course Allocation Approval For UG/PG[By Library]', 'Course Allocation Fee Approval For UG/PG'), mod_id='55', kind='view')
        )

        profile['show_shortcut'] = any((
            profile['can_my_courses'],
            profile['can_teacher_approvals'],
            profile['can_quick_offer'],
            profile['can_multi_assign'],
            profile['can_hod_cockpit'],
            profile['can_hod_clone'],
            profile['can_marks_approve'],
            profile['can_pg_advisory'],
            profile['can_approvals_hub'],
            profile['can_pg_course_alloc'],
            profile['can_hod_req_course_alloc'],
            profile['can_manage_deadlines'],
        ))
        return profile

    # ------------------------------------------------------------------
    # PART 1: TEACHER SINGLE-WINDOW "MY COURSES" DESK (GROUP- & LOCATION-SCOPED)
    # ------------------------------------------------------------------
    @staticmethod
    def is_research_guide_course(coursecode, is_research=False):
        """
        True for 599 (M.Sc. Research/Thesis) and 699 (Ph.D. Research/Thesis) / IsResearch courses
        where a guide/teacher must see ONLY their own Major Advisees (not all department students).
        """
        if is_research:
            return True
        code = (coursecode or '').upper()
        return ('599' in code) or ('699' in code)

    @staticmethod
    def get_advisor_student_ids(emp_id):
        """Returns set of pk_sid where emp_id is Major Advisor (fk_statusid=1 / fk_stid=1)."""
        eid = (emp_id or '').strip()
        if not eid:
            return set()
        from app.cache import data_cache, cached_call

        def _load():
            rows = DB.fetch_all("""
                SELECT DISTINCT AM.fk_stid AS sid
                FROM SMS_Advisory_Committee_Mst AM
                INNER JOIN SMS_Advisory_Committee_Dtl AD ON AM.pk_adcid = AD.fk_adcid
                WHERE AD.fk_empid = ? AND AD.fk_statusid = 1
                UNION
                SELECT DISTINCT ASA.fk_sturegid AS sid
                FROM sms_AdvisoryStudentApproval ASA
                WHERE ASA.fk_empid = ? AND ASA.fk_stid = 1
            """, [eid, eid])
            return {int(r['sid']) for r in rows if r.get('sid') is not None}

        return cached_call(data_cache, ('advisor_student_ids_v1', eid), 120.0, _load)

    @staticmethod
    def get_teacher_default_session(emp_id):
        """Return latest session where this teacher actually has courses (else current session)."""
        if emp_id:
            row = DB.fetch_one("""
                SELECT TOP 1 s.pk_sessionid AS id, LTRIM(RTRIM(s.sessionname)) AS name
                FROM SMS_TCourseAlloc_Mst tm
                INNER JOIN SMS_TCourseAlloc_Dtl td ON td.fk_tcourseallocid = tm.pk_tcourseallocid
                INNER JOIN SMS_AcademicSession_Mst s ON s.pk_sessionid = tm.fk_sessionid
                WHERE tm.fk_employeeid = ? AND ISNULL(td.Isactive, 1) = 1
                ORDER BY s.sessionorder DESC, s.pk_sessionid DESC
            """, [emp_id])
            if row:
                return row
        return SmartDeskModel.get_current_session()

    @staticmethod
    def get_teacher_courses_summary(emp_id, session_id):
        """
        Returns all courses assigned to emp_id in session_id, grouped cleanly by pk_courseid.
        Strictly scoped to ONLY this teacher's assigned (College, Degree, Semester, T/P, Batch/Group) slices.
        """
        if not emp_id or not session_id:
            return []

        raw_allocs = DB.fetch_all("""
            SELECT DISTINCT
                tm.fk_collegeid,
                LTRIM(RTRIM(ISNULL(col.collegename, ''))) AS collegename,
                LTRIM(RTRIM(ISNULL(col.collegecode, ''))) AS collegecode,
                tm.fk_degreeid,
                LTRIM(RTRIM(ISNULL(deg.degreename, ''))) AS degreename,
                ISNULL(deg.fk_degreetypeid, 0) AS degreetype_id,
                tm.fk_semesterid,
                LTRIM(RTRIM(ISNULL(sem.semester_roman, ''))) AS semester_roman,
                ISNULL(sem.semesterorder, 99) AS semesterorder,
                ISNULL(sem.fk_degreeyearid, 1) AS year_id,
                ISNULL(tm.fk_exconfigid, 0) AS exconfig_id,
                ISNULL(tm.fk_branchid, 0) AS branch_id,
                RTRIM(ISNULL(tm.coursetype, '')) AS coursetype,
                ISNULL(tm.fk_batchdtlid, 0) AS batch_id,
                LTRIM(RTRIM(ISNULL(bd.name_of_batch, 'ALL'))) AS batch_name,
                c.pk_courseid,
                LTRIM(RTRIM(ISNULL(c.coursecode, ''))) AS coursecode,
                LTRIM(RTRIM(ISNULL(c.coursename, ''))) AS coursename,
                ISNULL(c.crhr_theory, 0) AS crhr_theory,
                ISNULL(c.crhr_practical, 0) AS crhr_practical,
                ISNULL(c.IsResearch, 0) AS is_research,
                ISNULL(c.isNC, 0) AS is_nc,
                CAST(ISNULL(td.IsMainTeacher, 0) AS INT) AS is_main
            FROM SMS_TCourseAlloc_Mst tm
            INNER JOIN SMS_TCourseAlloc_Dtl td ON td.fk_tcourseallocid = tm.pk_tcourseallocid
            INNER JOIN SMS_Course_Mst c ON c.pk_courseid = td.fk_courseid
            LEFT JOIN SMS_College_Mst col ON col.pk_collegeid = tm.fk_collegeid
            LEFT JOIN SMS_Degree_Mst deg ON deg.pk_degreeid = tm.fk_degreeid
            LEFT JOIN SMS_Semester_Mst sem ON sem.pk_semesterid = tm.fk_semesterid
            LEFT JOIN SMS_Batch_Dtl bd ON bd.pk_batchdtl = tm.fk_batchdtlid
            WHERE tm.fk_employeeid = ? AND tm.fk_sessionid = ? AND ISNULL(td.Isactive, 1) = 1
            ORDER BY coursecode, collegename, degreename, semesterorder
        """, [emp_id, session_id])

        if not raw_allocs:
            return []

        course_ids = list(dict.fromkeys(r['pk_courseid'] for r in raw_allocs))
        ph = ','.join(['?'] * len(course_ids))

        # Fetch all students & mark lock status for these courses in one single fast query
        stu_rows = DB.fetch_all(f"""
            SELECT
                A.Pk_stucourseallocid,
                A.fk_courseid,
                S.pk_sid,
                S.fk_collegeid,
                DC.fk_degreeid,
                DC.fk_semesterid,
                ISNULL(SEM.semesterorder, 99) AS semesterorder,
                ISNULL(S.fk_batchid_Th, 0) AS batch_th,
                ISNULL(S.fk_batchid_Pr, 0) AS batch_pr,
                (SELECT COUNT(*) FROM SMS_StuExamMarks_Dtl MD WHERE MD.fk_stucourseallocid = A.Pk_stucourseallocid) AS mark_rows,
                (SELECT COUNT(*) FROM SMS_StuExamMarks_Dtl MD WHERE MD.fk_stucourseallocid = A.Pk_stucourseallocid
                    AND (ISNULL(MD.isStudentMarksLocked,0)=1 OR ISNULL(MD.islocked,0)=1)) AS locked_rows,
                (SELECT COUNT(*) FROM SMS_StuExamMarks_Dtl MD WHERE MD.fk_stucourseallocid = A.Pk_stucourseallocid
                    AND ISNULL(MD.IsApprovedByHOD,0)=1) AS hod_app_rows
            FROM SMS_StuCourseAllocation A
            INNER JOIN SMS_Student_Mst S ON A.fk_sturegid = S.pk_sid
            INNER JOIN SMS_DegreeCycle_Mst DC ON A.fk_degreecycleid = DC.pk_degreecycleid
            LEFT JOIN SMS_Semester_Mst SEM ON DC.fk_semesterid = SEM.pk_semesterid
            WHERE A.fk_dgacasessionid = ? AND A.fk_courseid IN ({ph})
              AND ISNULL(S.IsRegCancel, 0) = 0
        """, [session_id] + course_ids)

        # Count attendance sessions marked for these courses by this teacher (or in their assigned colleges)
        att_rows = DB.fetch_all(f"""
            SELECT Fk_courseid, Fk_CollegeId, COUNT(*) AS cls_cnt
            FROM FMS_StudentAttendance_Mst
            WHERE Fk_SessionId = ? AND Fk_courseid IN ({ph})
            GROUP BY Fk_courseid, Fk_CollegeId
        """, [session_id] + course_ids)
        att_map = {(r['Fk_courseid'], r['Fk_CollegeId']): int(r['cls_cnt'] or 0) for r in att_rows}

        # Group allocations by course_id
        grouped = OrderedDict()
        for r in raw_allocs:
            cid = r['pk_courseid']
            if cid not in grouped:
                grouped[cid] = {
                    'course_id': cid,
                    'coursecode': r['coursecode'],
                    'coursename': r['coursename'],
                    'crhr_theory': int(r['crhr_theory'] or 0),
                    'crhr_practical': int(r['crhr_practical'] or 0),
                    'is_research': bool(r['is_research']),
                    'is_nc': bool(r['is_nc']),
                    'is_main_teacher': False,
                    'is_pg': False,
                    'is_ug': False,
                    'slices': [],
                    'colleges': OrderedDict(),
                    'degrees': OrderedDict(),
                    'batches': OrderedDict(),
                    'types': set(),
                    'semesters': OrderedDict(),
                    'student_ids': set(),
                    'marked_allocs': set(),
                    'locked_allocs': set(),
                    'hod_approved_allocs': set(),
                    'total_allocs': set(),
                    'classes_taken': 0,
                }
            g = grouped[cid]
            if r['is_main']:
                g['is_main_teacher'] = True
            if int(r['degreetype_id'] or 0) == 3:
                g['is_ug'] = True
            else:
                g['is_pg'] = True
            if r['coursetype']:
                g['types'].add(r['coursetype'].upper())
            g['slices'].append(r)
            col_short = r['collegecode'] or r['collegename']
            g['colleges'][r['fk_collegeid']] = {'id': r['fk_collegeid'], 'name': r['collegename'], 'code': col_short, 'count': 0}
            g['degrees'][r['fk_degreeid']] = {'id': r['fk_degreeid'], 'name': r['degreename'], 'count': 0}
            if r['batch_id'] and r['batch_name'].upper() != 'ALL':
                g['batches'][r['batch_id']] = f"{r['batch_name']} ({r['coursetype'] or 'All'})"
            if r['semester_roman']:
                g['semesters'][r['fk_semesterid']] = r['semester_roman']

        # Preload Major Advisor advisee IDs if teacher has any 599 / 699 / IsResearch course
        has_any_research = any(
            SmartDeskModel.is_research_guide_course(g['coursecode'], g['is_research'])
            for g in grouped.values()
        )
        advisor_sids = SmartDeskModel.get_advisor_student_ids(emp_id) if has_any_research else None

        # Match students strictly against THIS teacher's assigned slices (College + Degree + Batch/Group + Advisor for 599/699!)
        for s in stu_rows:
            cid = s['fk_courseid']
            g = grouped.get(cid)
            if not g:
                continue
            if SmartDeskModel.is_research_guide_course(g['coursecode'], g['is_research']):
                if int(s['pk_sid']) not in (advisor_sids or set()):
                    continue
            matched = False
            for sl in g['slices']:
                if sl['fk_collegeid'] != s['fk_collegeid'] or sl['fk_degreeid'] != s['fk_degreeid']:
                    continue
                # For UG, match exact semester; for PG/PhD, match same semester parity (Odd/Even) as live PG marks
                if int(sl['degreetype_id'] or 0) == 3:
                    if sl['fk_semesterid'] and s['fk_semesterid'] != sl['fk_semesterid']:
                        continue
                else:
                    if sl['semesterorder'] and s['semesterorder'] and (int(sl['semesterorder']) % 2) != (int(s['semesterorder']) % 2):
                        continue
                # Respect Batch/Group scoping if teacher is assigned to a specific numbered batch (not 'ALL')
                if sl['batch_id'] and sl['batch_name'].upper() != 'ALL':
                    tp = (sl['coursetype'] or '').upper()
                    if tp == 'P':
                        if s['batch_pr'] and s['batch_pr'] != sl['batch_id']:
                            continue
                    elif tp == 'T':
                        if s['batch_th'] and s['batch_th'] != sl['batch_id']:
                            continue
                    else:
                        if s['batch_th'] and s['batch_pr'] and sl['batch_id'] not in (s['batch_th'], s['batch_pr']):
                            continue
                matched = True
                break

            if matched:
                aid = s['Pk_stucourseallocid']
                if aid not in g['total_allocs']:
                    g['total_allocs'].add(aid)
                    g['student_ids'].add(s['pk_sid'])
                    if s['fk_collegeid'] in g['colleges']:
                        g['colleges'][s['fk_collegeid']]['count'] += 1
                    if s['fk_degreeid'] in g['degrees']:
                        g['degrees'][s['fk_degreeid']]['count'] += 1
                    if (s['mark_rows'] or 0) > 0:
                        g['marked_allocs'].add(aid)
                    if (s['locked_rows'] or 0) > 0:
                        g['locked_allocs'].add(aid)
                    if (s['hod_app_rows'] or 0) > 0:
                        g['hod_approved_allocs'].add(aid)

        result = []
        for g in grouped.values():
            tot = len(g['total_allocs'])
            mrk = len(g['marked_allocs'])
            lck = len(g['locked_allocs'])
            hod_a = len(g['hod_approved_allocs'])
            cls_cnt = sum(att_map.get((g['course_id'], col_id), 0) for col_id in g['colleges'])

            if tot == 0:
                status_label, status_color = 'No Students', '#64748b'
            elif hod_a >= tot:
                status_label, status_color = 'HOD Approved', '#15803d'
            elif lck >= tot:
                status_label, status_color = 'Submitted & Locked', '#1d4ed8'
            elif lck > 0 or mrk > 0:
                status_label, status_color = f'In Progress ({mrk}/{tot})', '#d97706'
            else:
                status_label, status_color = 'Marks Pending', '#dc2626'

            result.append({
                'course_id': g['course_id'],
                'coursecode': g['coursecode'],
                'coursename': g['coursename'],
                'crhr_label': f"{g['crhr_theory']}+{g['crhr_practical']}",
                'crhr_theory': g['crhr_theory'],
                'crhr_practical': g['crhr_practical'],
                'is_main_teacher': g['is_main_teacher'],
                'is_guide_scoped': SmartDeskModel.is_research_guide_course(g['coursecode'], g['is_research']),
                'level_badge': 'UG & PG' if (g['is_ug'] and g['is_pg']) else ('UG' if g['is_ug'] else 'PG / Ph.D.'),
                'types_label': ' / '.join(sorted(g['types'])) if g['types'] else 'T+P',
                'semesters_label': ', '.join(g['semesters'].values()),
                'colleges': list(g['colleges'].values()),
                'degrees': list(g['degrees'].values()),
                'batches': list(g['batches'].values()),
                'college_count': len(g['colleges']),
                'degree_count': len(g['degrees']),
                'student_count': tot,
                'marked_count': mrk,
                'locked_count': lck,
                'hod_approved_count': hod_a,
                'classes_taken': cls_cnt,
                'status_label': status_label,
                'status_color': status_color,
            })
        return result

    # ------------------------------------------------------------------
    # PART 2: SINGLE-WINDOW CROSS-LOCATION MARKS ENTRY & REPORT DATA
    # ------------------------------------------------------------------
    @staticmethod
    def get_unified_course_marks_data(emp_id, session_id, course_id, is_admin=False):
        """
        Loads ALL students taking `course_id` in `session_id` across ALL colleges, degrees (M.Sc., Ph.D., UG),
        and batches/groups assigned to `emp_id` into ONE unified single-window dataset.

        Crucially:
        - Logical columns are unified by `E.pk_examid` (e.g. Midterm Theory, Practical, Final Theory).
        - Each individual student row retains its OWN exact `(alloc_id, college_id, degree_id, semester_id)`
          and per-column exact degree-specific `fk_dgexammapid` & `max_val` so saves write 100% natively!
        """
        course_row = DB.fetch_one("""
            SELECT pk_courseid, LTRIM(RTRIM(coursecode)) AS coursecode,
                   LTRIM(RTRIM(coursename)) AS coursename,
                   ISNULL(crhr_theory, 0) AS crhr_theory, ISNULL(crhr_practical, 0) AS crhr_practical,
                   ISNULL(isNC, 0) AS is_nc, ISNULL(IsResearch, 0) AS is_research,
                   ISNULL(Isdeficiency, 0) AS is_deficiency
            FROM SMS_Course_Mst
            WHERE pk_courseid = ?
        """, [course_id])
        if not course_row:
            return None

        # Fetch teacher's assigned slices for this course
        if emp_id and not is_admin:
            slices = DB.fetch_all("""
                SELECT DISTINCT
                    tm.fk_collegeid, tm.fk_degreeid, tm.fk_semesterid,
                    ISNULL(sem.semesterorder, 99) AS semesterorder,
                    ISNULL(deg.fk_degreetypeid, 0) AS degreetype_id,
                    RTRIM(ISNULL(tm.coursetype, '')) AS coursetype,
                    ISNULL(tm.fk_batchdtlid, 0) AS batch_id,
                    LTRIM(RTRIM(ISNULL(bd.name_of_batch, 'ALL'))) AS batch_name,
                    CAST(ISNULL(td.IsMainTeacher, 0) AS INT) AS is_main
                FROM SMS_TCourseAlloc_Mst tm
                INNER JOIN SMS_TCourseAlloc_Dtl td ON td.fk_tcourseallocid = tm.pk_tcourseallocid
                LEFT JOIN SMS_Degree_Mst deg ON deg.pk_degreeid = tm.fk_degreeid
                LEFT JOIN SMS_Semester_Mst sem ON sem.pk_semesterid = tm.fk_semesterid
                LEFT JOIN SMS_Batch_Dtl bd ON bd.pk_batchdtl = tm.fk_batchdtlid
                WHERE tm.fk_employeeid = ? AND tm.fk_sessionid = ? AND td.fk_courseid = ?
                  AND ISNULL(td.Isactive, 1) = 1
            """, [emp_id, session_id, course_id])
            if not slices:
                return {'error': 'You are not assigned to this course in the selected session.'}
        else:
            slices = []

        # Fetch all enrolled students for this course & session
        raw_students = DB.fetch_all("""
            SELECT
                A.Pk_stucourseallocid AS alloc_id,
                S.pk_sid,
                COALESCE(NULLIF(LTRIM(RTRIM(S.enrollmentno)), ''), NULLIF(LTRIM(RTRIM(S.AdmissionNo)), '')) AS enrollmentno,
                LTRIM(RTRIM(ISNULL(S.AdmissionNo, ''))) AS admission_no,
                LTRIM(RTRIM(ISNULL(S.fullname, ''))) AS fullname,
                S.fk_collegeid AS college_id,
                LTRIM(RTRIM(ISNULL(COL.collegename, ''))) AS collegename,
                LTRIM(RTRIM(ISNULL(COL.collegecode, ''))) AS collegecode,
                DC.fk_degreeid AS degree_id,
                LTRIM(RTRIM(ISNULL(DEG.degreename, ''))) AS degreename,
                ISNULL(DEG.fk_degreetypeid, 0) AS degreetype_id,
                DC.fk_semesterid AS semester_id,
                LTRIM(RTRIM(ISNULL(SEM.semester_roman, ''))) AS semester_roman,
                ISNULL(SEM.semesterorder, 99) AS semesterorder,
                ISNULL(S.fk_batchid_Th, 0) AS batch_th,
                ISNULL(S.fk_batchid_Pr, 0) AS batch_pr,
                LTRIM(RTRIM(ISNULL(BTH.name_of_batch, ''))) AS batch_th_name,
                LTRIM(RTRIM(ISNULL(BPR.name_of_batch, ''))) AS batch_pr_name,
                A.crhrth1, A.crhrpr1,
                RND.originalRollNo
            FROM SMS_StuCourseAllocation A
            INNER JOIN SMS_Student_Mst S ON A.fk_sturegid = S.pk_sid
            INNER JOIN SMS_DegreeCycle_Mst DC ON A.fk_degreecycleid = DC.pk_degreecycleid
            INNER JOIN SMS_College_Mst COL ON COL.pk_collegeid = S.fk_collegeid
            INNER JOIN SMS_Degree_Mst DEG ON DEG.pk_degreeid = DC.fk_degreeid
            LEFT JOIN SMS_Semester_Mst SEM ON SEM.pk_semesterid = DC.fk_semesterid
            LEFT JOIN SMS_Batch_Dtl BTH ON BTH.pk_batchdtl = S.fk_batchid_Th
            LEFT JOIN SMS_Batch_Dtl BPR ON BPR.pk_batchdtl = S.fk_batchid_Pr
            OUTER APPLY (
                SELECT TOP 1 D.originalRollNo
                FROM SMS_RollNumber_Dtl D
                INNER JOIN SMS_RollNumber_Mst M ON D.fk_RollNoid = M.Pk_rollnoid
                WHERE D.fk_sturegid = S.pk_sid AND M.fk_sessionid = A.fk_dgacasessionid
                ORDER BY D.pk_rollnodtlid DESC
            ) RND
            WHERE A.fk_courseid = ? AND A.fk_dgacasessionid = ?
              AND ISNULL(S.IsRegCancel, 0) = 0
            ORDER BY COL.collegename, DEG.degreename, SEM.semesterorder, S.fullname, S.enrollmentno
        """, [course_id, session_id])

        # Filter strictly to teacher's assigned slices (when non-admin)
        # For 599 (M.Sc. Research) & 699 (Ph.D. Research), strictly show ONLY this guide's Major Advisees!
        guide_scoped = bool(
            emp_id and not is_admin
            and SmartDeskModel.is_research_guide_course(course_row.get('coursecode'), course_row.get('is_research'))
        )
        advisor_sids = SmartDeskModel.get_advisor_student_ids(emp_id) if guide_scoped else None

        students = []
        for s in raw_students:
            if guide_scoped and int(s['pk_sid']) not in advisor_sids:
                continue
            if slices:
                matched_batch = None
                matched = False
                for sl in slices:
                    if sl['fk_collegeid'] != s['college_id'] or sl['fk_degreeid'] != s['degree_id']:
                        continue
                    if int(sl['degreetype_id'] or 0) == 3:
                        if sl['fk_semesterid'] and s['semester_id'] != sl['fk_semesterid']:
                            continue
                    else:
                        if sl['semesterorder'] and s['semesterorder'] and (int(sl['semesterorder']) % 2) != (int(s['semesterorder']) % 2):
                            continue
                    if sl['batch_id'] and sl['batch_name'].upper() != 'ALL':
                        tp = (sl['coursetype'] or '').upper()
                        if tp == 'P' and s['batch_pr'] and s['batch_pr'] != sl['batch_id']:
                            continue
                        if tp == 'T' and s['batch_th'] and s['batch_th'] != sl['batch_id']:
                            continue
                        if tp not in ('T', 'P') and s['batch_th'] and s['batch_pr'] and sl['batch_id'] not in (s['batch_th'], s['batch_pr']):
                            continue
                        matched_batch = sl['batch_name']
                    matched = True
                    break
                if not matched:
                    continue
                s['group_label'] = matched_batch or s['batch_th_name'] or s['batch_pr_name'] or 'ALL'
            else:
                s['group_label'] = s['batch_th_name'] or s['batch_pr_name'] or 'ALL'
            students.append(s)

        degree_ids = list(dict.fromkeys(s['degree_id'] for s in students))
        if not degree_ids:
            return {
                'course': course_row,
                'logical_columns': [],
                'students': [],
                'groups_summary': [],
                'colleges': [],
                'degrees': [],
                'grades': [],
                'all_locked': False,
                'any_unlocked': False,
            }

        # Fetch deduplicated exam weightages across ALL degrees represented in this teacher's student list
        d_ph = ','.join(['?'] * len(degree_ids))
        wei_rows = DB.fetch_all(f"""
            SELECT M.fk_degreeid AS degree_id,
                   M.pk_dgexammapid AS emap_id,
                   E.pk_examid AS exam_id,
                   LTRIM(RTRIM(E.exam)) AS exam_name,
                   CAST(ISNULL(E.istheory, 0) AS INT) AS istheory,
                   CAST(ISNULL(E.ispractical, 0) AS INT) AS ispractical,
                   ISNULL(E.examorder, 99) AS examorder,
                   MAX(ISNULL(W.maxmarks_th, 0)) AS max_th,
                   MAX(ISNULL(W.maxmarks_pr, 0)) AS max_pr
            FROM SMS_DgExamWei_WithCourse W
            INNER JOIN SMS_DgExam_Mst M ON W.fk_dgexammapid = M.pk_dgexammapid
            INNER JOIN SMS_Exam_Mst E ON M.fk_examid = E.pk_examid
            WHERE W.fk_courseid = ? AND M.fk_acasessionid_from = ?
              AND M.fk_degreeid IN ({d_ph}) AND ISNULL(E.isinternal, 0) = 1
            GROUP BY M.fk_degreeid, M.pk_dgexammapid, E.pk_examid, E.exam, E.istheory, E.ispractical, E.examorder
            ORDER BY E.examorder, E.pk_examid, M.pk_dgexammapid
        """, [course_id, session_id] + degree_ids)

        is_research = bool(course_row.get('is_research'))
        # Map: degree_id -> { exam_id -> {emap_id, exam_name, max_val, is_grade_only} }
        deg_exam_map = {}
        logical_cols_dict = OrderedDict()

        for w in wei_rows:
            mv_raw = w['max_th'] if w['istheory'] else w['max_pr']
            mv_f = float(mv_raw or 0)
            if mv_f <= 0 and not is_research:
                continue
            mv = int(mv_f) if mv_f.is_integer() else mv_f
            did = w['degree_id']
            exid = w['exam_id']
            clean_lbl = w['exam_name'].replace(' PG', '').replace(' UG', '').strip()
            deg_exam_map.setdefault(did, {})[exid] = {
                'emap_id': w['emap_id'],
                'exam_name': w['exam_name'],
                'max_val': mv,
                'is_grade_only': (mv_f <= 0 and is_research),
            }
            if exid not in logical_cols_dict:
                logical_cols_dict[exid] = {
                    'exam_id': exid,
                    'name': clean_lbl,
                    'full_name': w['exam_name'],
                    'max_val': mv,
                    'examorder': w['examorder'],
                    'is_grade_only': (mv_f <= 0 and is_research),
                }

        # Fallback for Research / Grade-only courses with zero numeric weightage
        if not logical_cols_dict and wei_rows:
            for w in wei_rows:
                did = w['degree_id']
                exid = w['exam_id']
                if w['exam_id'] == 15 or 'final' in (w['exam_name'] or '').lower() or did not in deg_exam_map:
                    deg_exam_map.setdefault(did, {})[exid] = {
                        'emap_id': w['emap_id'],
                        'exam_name': w['exam_name'],
                        'max_val': 0,
                        'is_grade_only': True,
                    }
                    if exid not in logical_cols_dict:
                        logical_cols_dict[exid] = {
                            'exam_id': exid,
                            'name': w['exam_name'],
                            'full_name': w['exam_name'],
                            'max_val': 0,
                            'examorder': w['examorder'],
                            'is_grade_only': True,
                        }

        logical_columns = sorted(logical_cols_dict.values(), key=lambda x: (x['examorder'], x['exam_id']))
        grades = DB.fetch_all("SELECT pk_marksgradeid AS id, LTRIM(RTRIM(marksgrade)) AS name FROM SMS_MarksGrade_Mst ORDER BY gradeorder")

        # Load all existing marks rows in one query
        alloc_ids = [s['alloc_id'] for s in students]
        marks_by_alloc = {}
        if alloc_ids:
            a_ph = ','.join(['?'] * len(alloc_ids))
            m_rows = DB.fetch_all(f"""
                SELECT fk_stucourseallocid, fk_dgexammapid, marks_obt, maxmarks,
                       fk_gradeid, ResearchGradePoints,
                       isabsentt, LTRIM(RTRIM(ISNULL(absentt, ''))) AS absentt,
                       isStudentMarksLocked, islocked, islockedbyHOD,
                       IsApprovedByHOD, IsApprovedByDeanPGS, IsApprovedByCOE, IsApprovedByRegistrar
                FROM SMS_StuExamMarks_Dtl
                WHERE fk_stucourseallocid IN ({a_ph})
            """, alloc_ids)
            for m in m_rows:
                marks_by_alloc.setdefault(m['fk_stucourseallocid'], {})[m['fk_dgexammapid']] = m

        # Assemble student rows + Location × Degree summary buckets
        formatted_students = []
        groups_summary = OrderedDict()
        colleges_map = OrderedDict()
        degrees_map = OrderedDict()
        def_th = int(course_row['crhr_theory'] or 0)
        any_unlocked = False
        has_any_mark = False

        for s in students:
            did = s['degree_id']
            cid_col = s['college_id']
            d_exams = deg_exam_map.get(did, {})
            alloc_m = marks_by_alloc.get(s['alloc_id'], {})
            cr_th = int(s['crhrth1']) if s.get('crhrth1') is not None else def_th

            cells = {}
            stu_locked = False
            stu_has_marks = False
            row_total = 0.0

            for lcol in logical_columns:
                exid = lcol['exam_id']
                spec = d_exams.get(exid)
                if not spec:
                    cells[str(exid)] = {'applicable': False}
                    continue

                emap_id = spec['emap_id']
                m = alloc_m.get(emap_id)
                if m:
                    has_any_mark = True
                    stu_has_marks = True
                    abs_char = (m.get('absentt') or '').strip().upper()
                    is_abs_bit = bool(m.get('isabsentt'))
                    absent_code = 'N' if abs_char == 'N' else ('A' if (abs_char == 'A' or is_abs_bit) else '0')
                    col_locked = bool(
                        m.get('isStudentMarksLocked') or m.get('islocked') or m.get('islockedbyHOD') or
                        m.get('IsApprovedByHOD') or m.get('IsApprovedByDeanPGS') or
                        m.get('IsApprovedByCOE') or m.get('IsApprovedByRegistrar')
                    )
                    if col_locked:
                        stu_locked = True
                    else:
                        any_unlocked = True

                    if spec['is_grade_only']:
                        rgp = m.get('ResearchGradePoints')
                        val_str = str(int(rgp)) if rgp is not None else str(cr_th)
                    else:
                        raw_v = m.get('marks_obt')
                        if raw_v is not None and absent_code == '0':
                            fv = float(raw_v)
                            row_total += fv
                            val_str = str(int(fv)) if fv.is_integer() else f"{fv:.2f}".rstrip('0').rstrip('.')
                        else:
                            val_str = ''

                    cells[str(exid)] = {
                        'applicable': True,
                        'emap_id': emap_id,
                        'max_val': spec['max_val'],
                        'is_grade_only': spec['is_grade_only'],
                        'val': val_str,
                        'absent': absent_code != '0',
                        'absent_code': absent_code,
                        'grade_id': str(m['fk_gradeid']) if m.get('fk_gradeid') else '1',
                        'locked': col_locked,
                    }
                else:
                    any_unlocked = True
                    cells[str(exid)] = {
                        'applicable': True,
                        'emap_id': emap_id,
                        'max_val': spec['max_val'],
                        'is_grade_only': spec['is_grade_only'],
                        'val': str(cr_th) if spec['is_grade_only'] else '',
                        'absent': False,
                        'absent_code': '0',
                        'grade_id': '1',
                        'locked': False,
                    }

            is_pg_stu = (int(s['degreetype_id'] or 0) != 3)
            deg_lower = (s['degreename'] or '').lower()
            if 'ph.d' in deg_lower or 'phd' in deg_lower:
                stream_tag = 'Ph.D.'
            elif 'm.sc' in deg_lower or 'm.tech' in deg_lower or 'm.f.sc' in deg_lower or 'mba' in deg_lower:
                stream_tag = 'M.Sc. / PG'
            else:
                stream_tag = 'UG'

            formatted_students.append({
                'alloc_id': s['alloc_id'],
                'pk_sid': s['pk_sid'],
                'enrollmentno': s['enrollmentno'] or '',
                'admission_no': s['admission_no'] or '',
                'roll_no': (s.get('originalRollNo') or '').strip(),
                'fullname': s['fullname'] or '',
                'college_id': cid_col,
                'collegename': s['collegename'],
                'collegecode': s['collegecode'] or s['collegename'],
                'degree_id': did,
                'degreename': s['degreename'],
                'is_pg': is_pg_stu,
                'stream_tag': stream_tag,
                'semester_id': s['semester_id'],
                'semester_roman': s['semester_roman'],
                'group_label': s['group_label'],
                'cells': cells,
                'row_total': int(row_total) if row_total.is_integer() else round(row_total, 2),
                'is_locked': stu_locked,
                'has_marks': stu_has_marks,
            })

            colleges_map[cid_col] = {'id': cid_col, 'name': s['collegename'], 'code': s['collegecode'] or s['collegename']}
            degrees_map[did] = {'id': did, 'name': s['degreename'], 'stream_tag': stream_tag}

            gkey = (cid_col, did)
            if gkey not in groups_summary:
                groups_summary[gkey] = {
                    'college_id': cid_col,
                    'collegename': s['collegename'],
                    'collegecode': s['collegecode'] or s['collegename'],
                    'degree_id': did,
                    'degreename': s['degreename'],
                    'is_pg': is_pg_stu,
                    'stream_tag': stream_tag,
                    'total': 0,
                    'marked': 0,
                    'locked': 0,
                    'semesters': set(),
                }
            gs = groups_summary[gkey]
            gs['total'] += 1
            if stu_has_marks:
                gs['marked'] += 1
            if stu_locked:
                gs['locked'] += 1
            if s['semester_roman']:
                gs['semesters'].add(s['semester_roman'])

        summary_list = []
        for gs in groups_summary.values():
            gs['semesters_label'] = ', '.join(sorted(gs['semesters']))
            del gs['semesters']
            summary_list.append(gs)

        return {
            'course': course_row,
            'logical_columns': logical_columns,
            'students': formatted_students,
            'groups_summary': summary_list,
            'colleges': list(colleges_map.values()),
            'degrees': list(degrees_map.values()),
            'grades': grades,
            'all_locked': bool(has_any_mark and not any_unlocked and len(formatted_students) > 0),
            'any_unlocked': any_unlocked,
        }

    @staticmethod
    def save_unified_course_marks(emp_id, user_id, session_id, course_id, entries, submit_lock=False, is_admin=False):
        """
        Saves/locks marks across multiple locations & degrees in one transaction.
        Enforces strict teacher ownership & skips any locked/approved rows.
        entries: list of dicts {alloc_id, emap_id, val, absent_code, max_val, is_grade_only, grade_id, is_pg}
        """
        if not entries:
            return 0, ['No mark entries submitted.']

        # Security check: verify every alloc_id belongs to this teacher's authorized unified dataset
        dataset = SmartDeskModel.get_unified_course_marks_data(emp_id, session_id, course_id, is_admin=is_admin)
        if not dataset or dataset.get('error'):
            return 0, [dataset.get('error', 'Unauthorized access to this course.') if dataset else 'Course not found.']

        allowed_cells = {}
        for stu in dataset['students']:
            aid = int(stu['alloc_id'])
            for cell in stu['cells'].values():
                if cell.get('applicable'):
                    allowed_cells[(aid, int(cell['emap_id']))] = {
                        'max_val': float(cell['max_val'] or 0),
                        'is_grade_only': bool(cell['is_grade_only']),
                        'is_pg': bool(stu['is_pg']),
                        'fullname': stu['fullname'],
                    }

        saved_cnt = 0
        errors = []
        conn = DB.get_connection()
        cursor = conn.cursor()
        try:
            for item in entries:
                aid = safe_int(item.get('alloc_id'), 0)
                emap_id = safe_int(item.get('emap_id'), 0)
                meta = allowed_cells.get((aid, emap_id))
                if not meta:
                    continue

                cursor.execute("""
                    SELECT Pk_Stumarksdtlid, islocked, isStudentMarksLocked,
                           islockedbyHOD, IsApprovedByHOD, IsApprovedByDeanPGS,
                           IsApprovedByCOE, IsApprovedByRegistrar
                    FROM SMS_StuExamMarks_Dtl
                    WHERE fk_stucourseallocid = ? AND fk_dgexammapid = ?
                """, [aid, emap_id])
                row = cursor.fetchone()
                if row and any(bool(row[idx]) for idx in range(1, 8)):
                    continue

                absent_code = (str(item.get('absent_code') or '0')).strip().upper()
                is_absent = absent_code in ('A', 'N', '1')
                absent_str = 'N' if absent_code == 'N' else ('A' if is_absent else None)
                mark_val = (str(item.get('val') or '')).strip()
                is_pg_flag = 1 if meta['is_pg'] else 0
                is_ug_flag = 0 if meta['is_pg'] else 1
                lock_bit = 1 if submit_lock else 0

                if meta['is_grade_only']:
                    rgp = int(float(mark_val)) if (mark_val and not is_absent) else 0
                    gid = safe_int(item.get('grade_id'), 1)
                    if row:
                        cursor.execute("""
                            UPDATE SMS_StuExamMarks_Dtl
                            SET marks_obt = 0, maxmarks = 0, fk_gradeid = ?, ResearchGradePoints = ?,
                                isabsentt = ?, absentt = ?, isStudentMarksLocked = ?, islocked = ?,
                                lock_date = CASE WHEN ? = 1 THEN GETDATE() ELSE lock_date END,
                                IsmarksfeedforPG_PHD = ?, Ismarksfeed = ?, fk_userid = ?, feeddate = GETDATE()
                            WHERE Pk_Stumarksdtlid = ?
                        """, [gid, rgp, 1 if is_absent else 0, absent_str, lock_bit, lock_bit, lock_bit, is_pg_flag, is_ug_flag, user_id, row[0]])
                    else:
                        cursor.execute("""
                            INSERT INTO SMS_StuExamMarks_Dtl
                            (fk_stucourseallocid, fk_dgexammapid, marks_obt, maxmarks,
                             fk_gradeid, ResearchGradePoints, isabsentt, absentt,
                             isStudentMarksLocked, islocked, lock_date,
                             IsApprovedByHOD, IsApprovedByDeanPGS, IsApprovedByCOE, IsApprovedByRegistrar, islockedbyHOD,
                             IsmarksfeedforPG_PHD, Ismarksfeed, fk_userid, feeddate)
                            VALUES (?, ?, 0, 0, ?, ?, ?, ?, ?, ?, CASE WHEN ? = 1 THEN GETDATE() ELSE NULL END,
                                    0, 0, 0, 0, 0, ?, ?, ?, GETDATE())
                        """, [aid, emap_id, gid, rgp, 1 if is_absent else 0, absent_str, lock_bit, lock_bit, lock_bit, is_pg_flag, is_ug_flag, user_id])
                    saved_cnt += 1
                    continue

                if is_absent:
                    mark_val = '0'

                if mark_val == '':
                    continue

                try:
                    f_mark = float(mark_val)
                    f_max = meta['max_val']
                    if f_mark < 0 or f_mark > f_max:
                        errors.append(f"{meta['fullname']}: marks {mark_val} out of range (0–{f_max:g}).")
                        continue
                except ValueError:
                    errors.append(f"{meta['fullname']}: invalid mark '{mark_val}'.")
                    continue

                if row:
                    cursor.execute("""
                        UPDATE SMS_StuExamMarks_Dtl
                        SET marks_obt = ?, maxmarks = ?, isabsentt = ?, absentt = ?,
                            isStudentMarksLocked = ?, islocked = ?,
                            lock_date = CASE WHEN ? = 1 THEN GETDATE() ELSE lock_date END,
                            IsmarksfeedforPG_PHD = ?, Ismarksfeed = ?, fk_userid = ?, feeddate = GETDATE()
                        WHERE Pk_Stumarksdtlid = ?
                    """, [f_mark, int(round(f_max)), 1 if is_absent else 0, absent_str, lock_bit, lock_bit, lock_bit, is_pg_flag, is_ug_flag, user_id, row[0]])
                else:
                    cursor.execute("""
                        INSERT INTO SMS_StuExamMarks_Dtl
                        (fk_stucourseallocid, fk_dgexammapid, marks_obt, maxmarks,
                         isabsentt, absentt, isStudentMarksLocked, islocked, lock_date,
                         IsApprovedByHOD, IsApprovedByDeanPGS, IsApprovedByCOE, IsApprovedByRegistrar, islockedbyHOD,
                         IsmarksfeedforPG_PHD, Ismarksfeed, fk_userid, feeddate)
                        VALUES (?, ?, ?, ?, ?, ?, ?, ?, CASE WHEN ? = 1 THEN GETDATE() ELSE NULL END,
                                0, 0, 0, 0, 0, ?, ?, ?, GETDATE())
                    """, [aid, emap_id, f_mark, int(round(f_max)), 1 if is_absent else 0, absent_str, lock_bit, lock_bit, lock_bit, is_pg_flag, is_ug_flag, user_id])
                saved_cnt += 1

            conn.commit()
            return saved_cnt, errors
        except Exception as ex:
            conn.rollback()
            raise ex
        finally:
            conn.close()

    # ------------------------------------------------------------------
    # PART 3: SINGLE-WINDOW CROSS-LOCATION ATTENDANCE (GROUP-AWARE)
    # ------------------------------------------------------------------
    @staticmethod
    def get_unified_attendance_data(emp_id, session_id, course_id, att_date, theory_practical='T', lecture_no=1, is_admin=False):
        dataset = SmartDeskModel.get_unified_course_marks_data(emp_id, session_id, course_id, is_admin=is_admin)
        if not dataset or dataset.get('error'):
            return dataset

        iso_date = safe_date_iso(att_date) or datetime.now().strftime('%Y-%m-%d')
        tp = (theory_practical or 'T')[:1].upper()
        lec = safe_int(lecture_no, 1, 1, 10)

        students = dataset['students']
        sids = [s['pk_sid'] for s in students]

        # Existing attendance for this exact date + T/P + lecture_no across all colleges
        existing_today = {}
        pct_map = {}
        if sids:
            ph = ','.join(['?'] * len(sids))
            today_rows = DB.fetch_all(f"""
                SELECT D.Fk_Stuid, LTRIM(RTRIM(D.Attandance)) AS st
                FROM FMS_StudentAttendance_Dtls D
                INNER JOIN FMS_StudentAttendance_Mst M ON D.Fk_Attid = M.Pk_AttId
                WHERE M.Fk_SessionId = ? AND M.Fk_courseid = ?
                  AND M.AttDate = ? AND LTRIM(RTRIM(M.theorypractical)) = ?
                  AND M.Lectureno = ? AND D.Fk_Stuid IN ({ph})
            """, [session_id, course_id, iso_date, tp, lec] + sids)
            for r in today_rows:
                existing_today[r['Fk_Stuid']] = r['st']

            # Cumulative attendance % per student for this course & session
            cum_rows = DB.fetch_all(f"""
                SELECT D.Fk_Stuid,
                       COUNT(*) AS total_cls,
                       SUM(CASE WHEN LTRIM(RTRIM(D.Attandance)) IN ('P', 'OD', 'B') THEN 1 ELSE 0 END) AS present_cls
                FROM FMS_StudentAttendance_Dtls D
                INNER JOIN FMS_StudentAttendance_Mst M ON D.Fk_Attid = M.Pk_AttId
                WHERE M.Fk_SessionId = ? AND M.Fk_courseid = ? AND D.Fk_Stuid IN ({ph})
                GROUP BY D.Fk_Stuid
            """, [session_id, course_id] + sids)
            for r in cum_rows:
                t_c = int(r['total_cls'] or 0)
                p_c = int(r['present_cls'] or 0)
                pct_map[r['Fk_Stuid']] = {'total': t_c, 'present': p_c, 'pct': round((p_c * 100.0 / t_c), 1) if t_c else 100.0}

        att_students = []
        for s in students:
            stat = pct_map.get(s['pk_sid'], {'total': 0, 'present': 0, 'pct': 100.0})
            att_students.append({
                'pk_sid': s['pk_sid'],
                'enrollmentno': s['enrollmentno'],
                'fullname': s['fullname'],
                'college_id': s['college_id'],
                'collegename': s['collegename'],
                'collegecode': s['collegecode'],
                'degree_id': s['degree_id'],
                'degreename': s['degreename'],
                'semester_id': s['semester_id'],
                'semester_roman': s['semester_roman'],
                'group_label': s['group_label'],
                'status': existing_today.get(s['pk_sid'], 'P'),  # All Present by default!
                'already_marked': s['pk_sid'] in existing_today,
                'total_cls': stat['total'],
                'present_cls': stat['present'],
                'pct': stat['pct'],
            })

        return {
            'course': dataset['course'],
            'att_date': iso_date,
            'theory_practical': tp,
            'lecture_no': lec,
            'students': att_students,
            'colleges': dataset['colleges'],
            'degrees': dataset['degrees'],
            'already_marked_count': len(existing_today),
        }

    @staticmethod
    def save_unified_attendance(emp_id, user_id, session_id, course_id, att_date, theory_practical, lecture_no, remark, statuses_by_sid, is_admin=False):
        """
        Saves attendance in one click across ALL colleges/degrees represented in statuses_by_sid
        by cleanly delegating each (college_id, degree_id, semester_id) slice to StudentAttendanceModel.save_marked_attendance().
        """
        dataset = SmartDeskModel.get_unified_course_marks_data(emp_id, session_id, course_id, is_admin=is_admin)
        if not dataset or dataset.get('error'):
            return False, (dataset.get('error') if dataset else 'Course not found.')

        # Partition submitted student statuses by (college_id, degree_id, semester_id)
        buckets = OrderedDict()
        for s in dataset['students']:
            sid = int(s['pk_sid'])
            if sid not in statuses_by_sid:
                continue
            bkey = (s['college_id'], s['degree_id'], s['semester_id'])
            buckets.setdefault(bkey, {})[sid] = statuses_by_sid[sid]

        if not buckets:
            return False, 'No authorized students selected for attendance.'

        saved_students = 0
        saved_buckets = 0
        tp_c = (theory_practical or 'T')[:1].upper()
        for (col_id, deg_id, sem_id), stu_map in buckets.items():
            # Resolve exact Fk_batch (SMS_Batch_Dtl.pk_batchdtl) so FMS_StudentAttendance_Mst FK matches classic ERP!
            resolved_batch_id = 0
            if emp_id:
                t_b = DB.fetch_one("""
                    SELECT TOP 1 tm.fk_batchdtlid
                    FROM SMS_TCourseAlloc_Mst tm
                    INNER JOIN SMS_TCourseAlloc_Dtl td ON td.fk_tcourseallocid = tm.pk_tcourseallocid
                    WHERE tm.fk_employeeid = ? AND tm.fk_sessionid = ? AND tm.fk_collegeid = ?
                      AND tm.fk_degreeid = ? AND td.fk_courseid = ? AND ISNULL(td.Isactive, 1) = 1
                      AND ISNULL(tm.fk_batchdtlid, 0) > 0
                    ORDER BY CASE WHEN UPPER(LTRIM(RTRIM(ISNULL(tm.coursetype, '')))) = ? THEN 0 ELSE 1 END,
                             CASE WHEN tm.fk_semesterid = ? THEN 0 ELSE 1 END,
                             tm.pk_tcourseallocid DESC
                """, [emp_id, session_id, col_id, deg_id, course_id, tp_c, sem_id])
                if t_b and t_b.get('fk_batchdtlid'):
                    resolved_batch_id = int(t_b['fk_batchdtlid'])
            if not resolved_batch_id:
                b_row = DB.fetch_one("""
                    SELECT TOP 1 BD.pk_batchdtl
                    FROM SMS_Batch_Mst BM
                    INNER JOIN SMS_Batch_Dtl BD ON BD.fk_batchid = BM.pk_batchid
                    WHERE BM.fk_sessionid = ? AND BM.fk_collegeid = ? AND BM.fk_degreeid = ?
                      AND BM.fk_semesterid = ? AND UPPER(LTRIM(RTRIM(ISNULL(BM.theory_Practical, 'T')))) = ?
                    ORDER BY CASE WHEN UPPER(LTRIM(RTRIM(BD.name_of_batch))) LIKE 'ALL%' THEN 0 ELSE 1 END, BD.pk_batchdtl ASC
                """, [session_id, col_id, deg_id, sem_id, tp_c])
                if b_row and b_row.get('pk_batchdtl'):
                    resolved_batch_id = int(b_row['pk_batchdtl'])

            f = {
                'college_id': col_id,
                'session_id': session_id,
                'degree_id': deg_id,
                'semester_id': sem_id,
                'course_id': course_id,
                'att_date': att_date,
                'theory_practical': theory_practical,
                'lecture_no': lecture_no,
                'batch_id': resolved_batch_id,
                'remark': remark or '',
            }
            ok, _msg = StudentAttendanceModel.save_marked_attendance(f, stu_map, user_id, emp_id=emp_id, is_back=False)
            if ok:
                saved_buckets += 1
                saved_students += len(stu_map)

        return True, f"Attendance saved for {saved_students} student(s) across {saved_buckets} college/degree group(s)!"

    # ------------------------------------------------------------------
    # PART 4: HOD ONE-CLICK MULTI-LOCATION COURSE OFFER
    # ------------------------------------------------------------------
    @staticmethod
    def _resolve_dean_ug_scope(emp_id, dept_ctx, loc_id='', user_id=''):
        """
        Data-driven UG College Dean / Dean Office / Principal scope resolver:
          - Detects UG College Dean Office / Principal accounts (e.g. Dean_Office HA-131,
            COA Bawal KZ-121/BW-138, Dean office COA VC-46, Dean office COBS&H VC-31, etc.),
            explicitly excluding Dean PGS (who is PG/Ph.D., not a UG college dean).
          - Resolves the current login location's college PLUS any sister campuses in the SAME
            UG college family (sharing an active UG degree with active students, e.g. the 4
            College of Agriculture campuses: Hisar, Bawal, Kaul, Kishanpura) where this user
            holds Course Offer / Teacher Assignment rights.
          - Expands UG course-owner HR dept IDs cleanly so:
              * College Dean / Principal accounts see HA-131 ('Dean Office') UG courses for their college(s)
              * Any scope containing College of Agriculture (Bawal) also includes KZ-121
                ('College of Agriculture, Bawal'), which owns Sem I-IV foundation courses of
                B.Sc.(Hons) Agriculture 2+4 Year (6-Year UG programme)!
        Returns: (is_ug_dean: bool, extra_hr_depts: list[str], allowed_ug_colleges: list[int])
        """
        hr_depts = dept_ctx.get('hr_departments', []) if dept_ctx else []
        hr_ids = {str(d.get('id') or '').strip() for d in hr_depts if d.get('id')}
        hr_names_l = [(d.get('name') or '').strip().lower() for d in hr_depts]

        is_pgs_dean = any(('post graduate' in nm or 'dean pgs' in nm or 'pgs' in nm) for nm in hr_names_l)
        is_ug_dean = (not is_pgs_dean) and (
            ('HA-131' in hr_ids)
            or ('KZ-121' in hr_ids)
            or ('BW-138' in hr_ids)
            or any(
                ('dean office' in nm) or ('associate dean' in nm) or ('coa bawal' in nm)
                or ('college of agriculture, bawal' in nm)
                for nm in hr_names_l
            )
        )
        if not is_ug_dean:
            return False, [], []

        loc_col_id = None
        if loc_id:
            loc_col_id = DB.fetch_scalar(
                "SELECT TOP 1 pk_collegeid FROM SMS_College_Mst WHERE fk_locid = ?",
                [str(loc_id).strip()],
            )
        # Fallback for Principal COA Bawal (KZ-121 / BW-138) if logged in from RRS Bawal / non-college loc
        if not loc_col_id and (('KZ-121' in hr_ids) or ('BW-138' in hr_ids) or any('bawal' in nm for nm in hr_names_l)):
            loc_col_id = DB.fetch_scalar(
                "SELECT TOP 1 pk_collegeid FROM SMS_College_Mst WHERE collegename LIKE '%Bawal%'"
            )

        allowed_cols = []
        if loc_col_id:
            loc_col_id = int(loc_col_id)
            allowed_cols = [loc_col_id]
            # Find sister campuses sharing an ACTIVE UG degree (active students in BOTH colleges)
            # e.g. COA Hisar <-> COA Bawal <-> COA Kaul <-> COA Kishanpura (via B.Sc. Agri 4-Year),
            # while COBS&H, Home Science, COAE&T, COFS, COB remain strictly isolated to their own campus!
            sister_rows = DB.fetch_all("""
                SELECT DISTINCT M2.fk_CollegeId AS col_id, LTRIM(RTRIM(ISNULL(COL2.fk_locid, ''))) AS loc_id
                FROM SMS_CollegeDegreeBranchMap_Mst M1
                INNER JOIN SMS_Degree_Mst D ON D.pk_degreeid = M1.fk_Degreeid AND ISNULL(D.fk_degreetypeid, 0) = 3
                INNER JOIN SMS_CollegeDegreeBranchMap_Mst M2 ON M2.fk_Degreeid = M1.fk_Degreeid
                INNER JOIN SMS_College_Mst COL2 ON COL2.pk_collegeid = M2.fk_CollegeId
                WHERE M1.fk_CollegeId = ?
                  AND EXISTS (
                      SELECT 1 FROM SMS_Student_Mst S1
                      WHERE S1.fk_collegeid = M1.fk_CollegeId AND S1.fk_degreeid = D.pk_degreeid
                        AND ISNULL(S1.IsRegCancel, 0) = 0 AND ISNULL(S1.isdgcompleted, 0) = 0
                  )
                  AND EXISTS (
                      SELECT 1 FROM SMS_Student_Mst S2
                      WHERE S2.fk_collegeid = M2.fk_CollegeId AND S2.fk_degreeid = D.pk_degreeid
                        AND ISNULL(S2.IsRegCancel, 0) = 0 AND ISNULL(S2.isdgcompleted, 0) = 0
                  )
            """, [loc_col_id])

            permitted_locs = None
            if user_id:
                prows = DB.fetch_all("""
                    SELECT DISTINCT LTRIM(RTRIM(ISNULL(UMD.fk_locid, ''))) AS loc_id
                    FROM UM_UserPageRights UPR
                    INNER JOIN UM_UserModuleDetails UMD ON UMD.pk_usermoddetailId = UPR.fk_usermoddetailId
                    INNER JOIN UM_WebPage_Mst WP ON WP.pk_webpageId = UPR.fk_webpageId
                    WHERE UMD.fk_userId = ? AND ISNULL(UPR.AllowView, 0) = 1
                      AND LTRIM(RTRIM(WP.menucaption)) IN (
                          'Course Offer (By HOD)', 'Teacher Course Assignment', 'Teacher Course Allocation(on Hod login)'
                      )
                """, [str(user_id).strip()])
                permitted_locs = {r['loc_id'] for r in prows if r.get('loc_id')}

            for sr in sister_rows:
                cid_s = int(sr['col_id'])
                sloc = (sr.get('loc_id') or '').strip()
                if cid_s in allowed_cols:
                    continue
                if permitted_locs is None or (sloc and sloc in permitted_locs):
                    allowed_cols.append(cid_s)

        extra_depts = ['HA-131']
        # Include KZ-121 ('College of Agriculture, Bawal' — Sem I-IV of B.Sc.(Hons) Agriculture 2+4 Year)
        # whenever COA Bawal is in the user's UG college scope (or user belongs to Bawal)
        if allowed_cols:
            ph_c = ','.join(['?'] * len(allowed_cols))
            has_bawal = DB.fetch_scalar(
                f"SELECT TOP 1 1 FROM SMS_College_Mst WHERE pk_collegeid IN ({ph_c}) AND collegename LIKE '%Bawal%'",
                allowed_cols,
            )
            if has_bawal:
                extra_depts.append('KZ-121')
        elif ('KZ-121' in hr_ids) or ('BW-138' in hr_ids):
            extra_depts.append('KZ-121')

        return True, extra_depts, sorted(set(allowed_cols))

    @staticmethod
    def get_hod_department_courses_with_targets(emp_id, session_id, semester_parity='ODD', is_admin=False,
                                                dept_id_filter='', loc_id='', user_id='', degree_id_filter=0):
        """
        Lists department courses along with ALL strictly eligible (College, Degree, Semester, ExamConfig)
        locations where each course can be offered — plus which ones are already offered!
          - Department HODs strictly own courses where C.fk_DeptEmpid IN (hod_hr_dept_ids) (matches classic ERP,
            preventing Dean Office UG courses HA-131 / KZ-121 from leaking into Department HOD screens).
          - UG College Dean / Dean Office / Principal offerings (D.fk_degreetypeid = 3) are scoped cleanly
            to their college & sister campuses (e.g. COA Hisar/Bawal/Kaul/Kishanpura together, including ALL
            Sem I-XII courses of B.Sc.(Hons) Agriculture 2+4 Year [HA-131 + KZ-121], while keeping COBS&H,
            Home Science, COAE&T, COFS, COB strictly isolated to their own campus).
          - PG/PhD course offerings normalize to canonical Odd (Sem I) / Even (Sem II) matching SMS_CourseAllocationSemesterwiseByHOD!
        """
        dept_ctx = AcademicsModel.get_hod_department_context(emp_id) if emp_id else {'hr_departments': [], 'sms_dept_ids': [], 'code_prefixes': []}
        hr_dept_ids = [d['id'] for d in dept_ctx.get('hr_departments', [])]
        sms_dept_ids = dept_ctx.get('sms_dept_ids', [])

        is_ug_dean = False
        allowed_ug_colleges = []
        if is_admin:
            if dept_id_filter:
                hr_dept_ids = [dept_id_filter]
                # Selecting 'Dean Office' (HA-131) as Admin also includes KZ-121 (Bawal 6-Year Sem I-IV)
                if str(dept_id_filter).strip() == 'HA-131':
                    hr_dept_ids.append('KZ-121')
            else:
                hr_dept_ids = []
                sms_dept_ids = []
        else:
            is_ug_dean, extra_dean_depts, allowed_ug_colleges = SmartDeskModel._resolve_dean_ug_scope(
                emp_id, dept_ctx, loc_id=loc_id, user_id=user_id,
            )
            if is_ug_dean:
                for ed in extra_dean_depts:
                    if ed not in hr_dept_ids:
                        hr_dept_ids.append(ed)

        # Build strict department ownership filter matching live AcademicsModel.get_courses_for_degree_semester
        where_parts = ["ISNULL(C.isobsolete, 0) = 0", "C.coursecode NOT LIKE '%deleted%'"]
        params = []
        if hr_dept_ids:
            ph = ','.join(['?'] * len(hr_dept_ids))
            where_parts.append(f"C.fk_DeptEmpid IN ({ph})")
            params.extend(hr_dept_ids)
        elif sms_dept_ids:
            ph = ','.join(['?'] * len(sms_dept_ids))
            where_parts.append(f"C.fk_Deptid IN ({ph})")
            params.extend(sms_dept_ids)
        elif not is_admin:
            return [], dept_ctx

        # Scope UG targets for non-admin Dean / Dean Office / Principal to their college / sister-campus family
        if not is_admin and is_ug_dean and allowed_ug_colleges:
            ph_c = ','.join(['?'] * len(allowed_ug_colleges))
            where_parts.append(f"(ISNULL(D.fk_degreetypeid, 0) <> 3 OR COL.pk_collegeid IN ({ph_c}))")
            params.extend(allowed_ug_colleges)

        if degree_id_filter:
            where_parts.append("D.pk_degreeid = ?")
            params.append(int(degree_id_filter))

        parity_mod = 1 if (semester_parity or 'ODD').upper() == 'ODD' else 0
        cur_ord_row = DB.fetch_one(
            "SELECT sessionorder FROM SMS_AcademicSession_Mst WHERE pk_sessionid = ?",
            [session_id],
        )
        cur_ord = int(cur_ord_row['sessionorder']) if cur_ord_row and cur_ord_row.get('sessionorder') is not None else 999

        # Discover ONLY strictly eligible (Course -> College -> Degree -> Semester) combinations:
        #   1. Course & syllabus detail are active in this academic session (respects session_from / session_upto)
        #   2. Degree has an active Exam Config in this session
        #   3. If syllabus specifies a Branch/Specialization (or PG/PhD course has explicit branch rows for that degree),
        #      the College MUST actually offer that branch in SMS_CollegeDegreeBranchMap_dtl / dtlnew
        #   4. Eliminate ghost/discontinued College x Degree rows (e.g. COBS&H mapped to B.Sc. Agri with 0 students):
        #      require active/recent students in that College x Degree (and Branch if specified), OR an existing offer in this session.
        raw_targets = DB.fetch_all(f"""
            SELECT DISTINCT
                C.pk_courseid,
                LTRIM(RTRIM(C.coursecode)) AS coursecode,
                LTRIM(RTRIM(C.coursename)) AS coursename,
                ISNULL(C.crhr_theory, 0) AS crhr_theory,
                ISNULL(C.crhr_practical, 0) AS crhr_practical,
                COL.pk_collegeid AS college_id,
                LTRIM(RTRIM(COL.collegename)) AS collegename,
                LTRIM(RTRIM(ISNULL(COL.collegecode, ''))) AS collegecode,
                D.pk_degreeid AS degree_id,
                LTRIM(RTRIM(D.degreename)) AS degreename,
                ISNULL(D.fk_degreetypeid, 0) AS degreetype_id,
                CD.fk_semesterid AS semester_id,
                LTRIM(RTRIM(ISNULL(SEM.semester_roman, ''))) AS semester_roman,
                ISNULL(SEM.semesterorder, 1) AS semesterorder,
                ISNULL(SEM.fk_degreeyearid, 1) AS year_id
            FROM SMS_Course_Mst C
            INNER JOIN SMS_Course_Mst_Dtl CD ON CD.fk_courseid = C.pk_courseid AND ISNULL(CD.isactive, 1) = 1
            INNER JOIN SMS_Degree_Mst D ON D.pk_degreeid = CD.fk_degreeid AND D.degreename NOT LIKE '%---%'
            INNER JOIN SMS_CollegeDegreeBranchMap_Mst MAP ON MAP.fk_Degreeid = D.pk_degreeid
            INNER JOIN SMS_College_Mst COL ON COL.pk_collegeid = MAP.fk_CollegeId
            INNER JOIN SMS_Semester_Mst SEM ON SEM.pk_semesterid = CD.fk_semesterid
            LEFT JOIN SMS_AcademicSession_Mst SF ON SF.pk_sessionid = CD.fk_sessionid_from
            LEFT JOIN SMS_AcademicSession_Mst ST ON ST.pk_sessionid = CD.fk_sessionid_upto
            LEFT JOIN SMS_AcademicSession_Mst CAF ON CAF.pk_sessionid = C.appfrom_sessionid
            LEFT JOIN SMS_AcademicSession_Mst CAT ON CAT.pk_sessionid = C.appupto_sessionid
            WHERE {' AND '.join(where_parts)}
              AND (SEM.semesterorder % 2) = ?
              AND (SF.pk_sessionid IS NULL OR SF.sessionorder <= ?)
              AND (ST.pk_sessionid IS NULL OR ST.sessionorder >= ?)
              AND (CAF.pk_sessionid IS NULL OR CAF.sessionorder <= ?)
              AND (CAT.pk_sessionid IS NULL OR CAT.sessionorder >= ?)
              AND EXISTS (
                  SELECT 1 FROM SMS_ExamConfig_Mst EC
                  WHERE EC.fk_sessionid = ? AND EC.fk_degreeid = D.pk_degreeid
              )
              AND (
                  (
                      ISNULL(CD.fk_branchid, 0) > 0
                      AND (
                          EXISTS (
                              SELECT 1 FROM SMS_CollegeDegreeBranchMap_dtl DT
                              WHERE DT.fk_Coldgbrmapid = MAP.PK_Coldgbrid AND DT.fk_branchid = CD.fk_branchid
                          )
                          OR EXISTS (
                              SELECT 1 FROM SMS_CollegeDegreeBranchMap_dtlnew DTN
                              WHERE DTN.fk_Coldgbrmapnewid = MAP.PK_Coldgbrid AND DTN.branchid = CD.fk_branchid
                          )
                      )
                  )
                  OR (
                      ISNULL(CD.fk_branchid, 0) = 0
                      AND (
                          ISNULL(D.fk_degreetypeid, 0) = 3
                          OR NOT EXISTS (
                              SELECT 1 FROM SMS_Course_Mst_Dtl CD2
                              WHERE CD2.fk_courseid = C.pk_courseid
                                AND CD2.fk_degreeid = D.pk_degreeid
                                AND ISNULL(CD2.isactive, 1) = 1
                                AND ISNULL(CD2.fk_branchid, 0) > 0
                          )
                          OR EXISTS (
                              SELECT 1 FROM SMS_Course_Mst_Dtl CD2
                              WHERE CD2.fk_courseid = C.pk_courseid
                                AND CD2.fk_degreeid = D.pk_degreeid
                                AND ISNULL(CD2.isactive, 1) = 1
                                AND ISNULL(CD2.fk_branchid, 0) > 0
                                AND (
                                    EXISTS (
                                        SELECT 1 FROM SMS_CollegeDegreeBranchMap_dtl DT2
                                        WHERE DT2.fk_Coldgbrmapid = MAP.PK_Coldgbrid AND DT2.fk_branchid = CD2.fk_branchid
                                    )
                                    OR EXISTS (
                                        SELECT 1 FROM SMS_CollegeDegreeBranchMap_dtlnew DTN2
                                        WHERE DTN2.fk_Coldgbrmapnewid = MAP.PK_Coldgbrid AND DTN2.branchid = CD2.fk_branchid
                                    )
                                )
                          )
                      )
                  )
              )
              AND (
                  EXISTS (
                      SELECT 1 FROM SMS_StuCourseAllocation A
                      INNER JOIN SMS_Student_Mst S ON A.fk_sturegid = S.pk_sid
                      INNER JOIN SMS_DegreeCycle_Mst DC ON A.fk_degreecycleid = DC.pk_degreecycleid
                      INNER JOIN SMS_AcademicSession_Mst SM ON SM.pk_sessionid = A.fk_dgacasessionid
                      WHERE S.fk_collegeid = COL.pk_collegeid
                        AND DC.fk_degreeid = D.pk_degreeid
                        AND SM.sessionorder >= ? - 2
                        AND ISNULL(S.IsRegCancel, 0) = 0
                        AND (ISNULL(CD.fk_branchid, 0) = 0 OR S.fk_branchid = CD.fk_branchid)
                  )
                  OR EXISTS (
                      SELECT 1 FROM SMS_Student_Mst S
                      WHERE S.fk_collegeid = COL.pk_collegeid
                        AND S.fk_degreeid = D.pk_degreeid
                        AND ISNULL(S.IsRegCancel, 0) = 0
                        AND ISNULL(S.isdgcompleted, 0) = 0
                        AND (S.fk_curr_session = ? OR S.fk_adm_session = ?)
                        AND (ISNULL(CD.fk_branchid, 0) = 0 OR S.fk_branchid = CD.fk_branchid)
                  )
                  OR EXISTS (
                      SELECT 1 FROM SMS_CourseAllocationSemesterwiseByHOD MST
                      INNER JOIN SMS_CourseAllocationSemesterwiseByHOD_Dtl DTL ON DTL.fk_courseallocid = MST.Pk_courseallocid
                      WHERE MST.fk_dgacasessionid = ?
                        AND MST.fk_collegeid = COL.pk_collegeid
                        AND MST.degreeid = D.pk_degreeid
                        AND DTL.fk_courseid = C.pk_courseid
                        AND ISNULL(DTL.courseActive, 0) = 1
                  )
              )
            ORDER BY coursecode, collegename, degreename, semesterorder
        """, params + [parity_mod, cur_ord, cur_ord, cur_ord, cur_ord, session_id, cur_ord, session_id, session_id, session_id])

        if not raw_targets:
            return [], dept_ctx

        # Fetch Exam Configs for this session (degree_id -> latest matching exconfig_id for parity)
        excfg_rows = DB.fetch_all("""
            SELECT M.pk_exconfigid, M.fk_degreeid, DTL.fk_semesterid
            FROM SMS_ExamConfig_Mst M
            LEFT JOIN SMS_ExamConfig_Dtl DTL ON DTL.fk_exconfigid = M.pk_exconfigid
                AND LTRIM(RTRIM(ISNULL(DTL.ExamType, 'R'))) = 'R'
            WHERE M.fk_sessionid = ?
            ORDER BY M.pk_exconfigid DESC
        """, [session_id])
        excfg_by_deg_sem = {}
        excfg_by_deg = {}
        for ec in excfg_rows:
            if ec['fk_degreeid'] and ec['fk_semesterid']:
                excfg_by_deg_sem.setdefault((ec['fk_degreeid'], ec['fk_semesterid']), ec['pk_exconfigid'])
            if ec['fk_degreeid']:
                excfg_by_deg.setdefault(ec['fk_degreeid'], ec['pk_exconfigid'])

        # Check already-offered (course_id, college_id, degree_id, semester_id) in this session
        course_ids = list(dict.fromkeys(r['pk_courseid'] for r in raw_targets))
        c_ph = ','.join(['?'] * len(course_ids))
        offered_rows = DB.fetch_all(f"""
            SELECT DISTINCT DTL.fk_courseid, MST.fk_collegeid, MST.degreeid,
                   COALESCE(MST.fk_semesterid, MST.semesterid, DTL.semesterid) AS fk_semesterid
            FROM SMS_CourseAllocationSemesterwiseByHOD MST
            INNER JOIN SMS_CourseAllocationSemesterwiseByHOD_Dtl DTL ON DTL.fk_courseallocid = MST.Pk_courseallocid
            WHERE MST.fk_dgacasessionid = ? AND DTL.fk_courseid IN ({c_ph}) AND ISNULL(DTL.courseActive, 0) = 1
        """, [session_id] + course_ids)
        offered_set = {(r['fk_courseid'], r['fk_collegeid'], r['degreeid'], r['fk_semesterid']) for r in offered_rows}

        # Group by course_id (normalize PG/PhD targets to canonical Sem I for Odd / Sem II for Even matching live DB!)
        canon_pg_sem_id = 1 if parity_mod == 1 else 2
        canon_pg_sem_roman = 'I' if parity_mod == 1 else 'II'
        courses = OrderedDict()
        seen_targets = set()
        for r in raw_targets:
            cid = r['pk_courseid']
            is_ug_deg = (int(r.get('degreetype_id') or 0) == 3)
            eff_sem_id = r['semester_id'] if is_ug_deg else canon_pg_sem_id
            eff_sem_roman = r['semester_roman'] if is_ug_deg else canon_pg_sem_roman
            eff_year_id = r['year_id'] if is_ug_deg else 1
            t_dedup = (cid, r['college_id'], r['degree_id'], eff_sem_id)
            if t_dedup in seen_targets:
                continue
            seen_targets.add(t_dedup)

            if cid not in courses:
                courses[cid] = {
                    'course_id': cid,
                    'coursecode': r['coursecode'],
                    'coursename': r['coursename'],
                    'crhr_label': f"{int(r['crhr_theory'] or 0)}+{int(r['crhr_practical'] or 0)}",
                    'targets': [],
                    'offered_count': 0,
                    'college_names': OrderedDict(),
                    'degree_names': OrderedDict(),
                }
            excfg_id = excfg_by_deg_sem.get((r['degree_id'], eff_sem_id)) or SmartDeskModel._resolve_regular_exconfig_id(session_id, r['degree_id'], eff_sem_id)
            is_off = (cid, r['college_id'], r['degree_id'], eff_sem_id) in offered_set
            target_key = f"{cid}|{r['college_id']}|{r['degree_id']}|{eff_sem_id}|{eff_year_id}|{excfg_id}"
            courses[cid]['targets'].append({
                'target_key': target_key,
                'college_id': r['college_id'],
                'collegename': r['collegename'],
                'collegecode': r['collegecode'] or r['collegename'],
                'degree_id': r['degree_id'],
                'degreename': r['degreename'],
                'semester_id': eff_sem_id,
                'semester_roman': eff_sem_roman,
                'year_id': eff_year_id,
                'exconfig_id': excfg_id,
                'is_offered': is_off,
            })
            if is_off:
                courses[cid]['offered_count'] += 1
            courses[cid]['college_names'][r['college_id']] = r['collegecode'] or r['collegename']
            courses[cid]['degree_names'][r['degree_id']] = r['degreename']

        out = []
        for c in courses.values():
            c['total_targets'] = len(c['targets'])
            c['location_count'] = len(c['college_names'])
            c['locations_preview'] = list(c['college_names'].values())
            c['degrees_preview'] = list(c['degree_names'].values())
            c['degree_ids'] = list(c['degree_names'].keys())
            out.append(c)
        return out, dept_ctx

    @staticmethod
    def save_hod_multi_location_offer(session_id, selected_target_keys, user_id, emp_id):
        """
        Offers selected courses across ALL selected (College, Degree, Semester, ExamConfig) locations in ONE click!
        Preserves any other department's courses already offered on the same master row (merges cleanly!).
        """
        if not selected_target_keys:
            return 0, 0

        # Group course_ids by (college_id, degree_id, semester_id, year_id, exconfig_id)
        by_slot = OrderedDict()
        for tk in selected_target_keys:
            parts = str(tk).split('|')
            if len(parts) != 6:
                continue
            cid, col_id, deg_id, sem_id, yr_id, excfg_id = [safe_int(x, 0) for x in parts]
            if not (cid and col_id and deg_id and sem_id):
                continue
            skey = (col_id, deg_id, sem_id, yr_id or 1, excfg_id)
            by_slot.setdefault(skey, set()).add(cid)

        dept_ctx = AcademicsModel.get_hod_department_context(emp_id) if emp_id else {'hr_departments': []}
        hod_hr_dept_ids = [d['id'] for d in dept_ctx.get('hr_departments', [])]

        slots_saved = 0
        total_offers = 0
        for (col_id, deg_id, sem_id, yr_id, excfg_id), new_cids in by_slot.items():
            # Resolve exact Regular ('R') exconfig_id if missing
            if not excfg_id:
                excfg_id = SmartDeskModel._resolve_regular_exconfig_id(session_id, deg_id, sem_id) or None

            filters = {
                'college_id': col_id,
                'session_id': session_id,
                'degree_id': deg_id,
                'semester_id': sem_id,
                'year_id': yr_id,
                'exconfig_id': excfg_id,
                'branch_id': 0,
            }
            # Merge with any previously offered courses on this HOD's master record so nothing gets overwritten!
            master = AcademicsModel.get_course_offer_master(filters, emp_id=emp_id, hod_hr_dept_ids=hod_hr_dept_ids)
            existing_ids = set(AcademicsModel.get_course_offer_selected_course_ids(master['Pk_courseallocid'])) if master else set()
            merged_ids = sorted(existing_ids | new_cids)
            AcademicsModel.save_course_offer_by_hod(
                filters,
                [str(x) for x in merged_ids],
                user_id,
                emp_id,
                hod_hr_dept_ids=hod_hr_dept_ids,
                all_course_ids=[str(x) for x in merged_ids],
            )
            slots_saved += 1
            total_offers += len(new_cids)

        return total_offers, slots_saved

    # ------------------------------------------------------------------
    # PART 5: HOD MULTI-LOCATION & MULTI-GROUP TEACHER ASSIGNMENT
    # ------------------------------------------------------------------
    @staticmethod
    def get_hod_offered_courses_list(emp_id, session_id, is_admin=False, loc_id='', user_id='', degree_id_filter=0):
        """
        Lists distinct courses offered in session_id for this HOD's department / Dean's college scope
        (for Teacher Assignment picker), including B.Sc.(Hons) Agriculture 2+4 Year (6-Year) courses
        across both HA-131 (Sem V-XII) and KZ-121 (Sem I-IV).
        """
        dept_ctx = AcademicsModel.get_hod_department_context(emp_id) if emp_id else {'hr_departments': [], 'sms_dept_ids': []}
        hr_dept_ids = [d['id'] for d in dept_ctx.get('hr_departments', [])]
        sms_dept_ids = dept_ctx.get('sms_dept_ids', [])

        is_ug_dean = False
        allowed_ug_colleges = []
        if not is_admin:
            is_ug_dean, extra_dean_depts, allowed_ug_colleges = SmartDeskModel._resolve_dean_ug_scope(
                emp_id, dept_ctx, loc_id=loc_id, user_id=user_id,
            )
            if is_ug_dean:
                for ed in extra_dean_depts:
                    if ed not in hr_dept_ids:
                        hr_dept_ids.append(ed)

        where = ["MST.fk_dgacasessionid = ?", "ISNULL(DTL.courseActive, 0) = 1"]
        params = [session_id]
        if not is_admin:
            dept_or = []
            if hr_dept_ids:
                ph = ','.join(['?'] * len(hr_dept_ids))
                dept_or.append(f"C.fk_DeptEmpid IN ({ph})")
                params.extend(hr_dept_ids)
            if sms_dept_ids:
                ph = ','.join(['?'] * len(sms_dept_ids))
                dept_or.append(f"C.fk_Deptid IN ({ph})")
                params.extend(sms_dept_ids)
            if emp_id:
                dept_or.append("MST.fk_Empid = ?")
                params.append(emp_id)
            if dept_or:
                where.append('(' + ' OR '.join(dept_or) + ')')
            if is_ug_dean and allowed_ug_colleges:
                ph_c = ','.join(['?'] * len(allowed_ug_colleges))
                where.append(f"(ISNULL(DG.fk_degreetypeid, 0) <> 3 OR MST.fk_collegeid IN ({ph_c}))")
                params.extend(allowed_ug_colleges)

        if degree_id_filter:
            where.append("MST.degreeid = ?")
            params.append(int(degree_id_filter))

        rows = DB.fetch_all(f"""
            SELECT C.pk_courseid AS course_id,
                   LTRIM(RTRIM(C.coursecode)) AS coursecode,
                   LTRIM(RTRIM(C.coursename)) AS coursename,
                   ISNULL(C.crhr_theory, 0) AS crhr_theory,
                   ISNULL(C.crhr_practical, 0) AS crhr_practical,
                   COUNT(DISTINCT MST.fk_collegeid) AS col_cnt,
                   COUNT(DISTINCT MST.degreeid) AS deg_cnt,
                   STUFF((
                       SELECT DISTINCT ', ' + LTRIM(RTRIM(D2.degreename))
                       FROM SMS_CourseAllocationSemesterwiseByHOD M2
                       INNER JOIN SMS_CourseAllocationSemesterwiseByHOD_Dtl DT2 ON DT2.fk_courseallocid = M2.Pk_courseallocid
                       INNER JOIN SMS_Degree_Mst D2 ON D2.pk_degreeid = M2.degreeid
                       WHERE M2.fk_dgacasessionid = ? AND DT2.fk_courseid = C.pk_courseid AND ISNULL(DT2.courseActive, 0) = 1
                       FOR XML PATH(''), TYPE
                   ).value('.', 'NVARCHAR(MAX)'), 1, 2, '') AS degrees_label
            FROM SMS_CourseAllocationSemesterwiseByHOD MST
            INNER JOIN SMS_CourseAllocationSemesterwiseByHOD_Dtl DTL ON DTL.fk_courseallocid = MST.Pk_courseallocid
            INNER JOIN SMS_Course_Mst C ON C.pk_courseid = DTL.fk_courseid
            LEFT JOIN SMS_Degree_Mst DG ON DG.pk_degreeid = MST.degreeid
            WHERE {' AND '.join(where)}
            GROUP BY C.pk_courseid, C.coursecode, C.coursename, C.crhr_theory, C.crhr_practical
            ORDER BY C.coursecode
        """, [session_id] + params)
        return rows

    @staticmethod
    def get_course_location_group_slots(session_id, course_id, allowed_college_ids=None, degree_id_filter=0):
        """
        Returns every offered (College, Degree, Semester, T/P, Batch/Group) slot for `course_id` in `session_id`,
        including student count & currently assigned teachers — supporting multi-group/multi-teacher courses!
        """
        course = DB.fetch_one("""
            SELECT pk_courseid, LTRIM(RTRIM(coursecode)) AS coursecode,
                   LTRIM(RTRIM(coursename)) AS coursename,
                   ISNULL(crhr_theory, 0) AS crhr_theory, ISNULL(crhr_practical, 0) AS crhr_practical
            FROM SMS_Course_Mst WHERE pk_courseid = ?
        """, [course_id])
        if not course:
            return None, []

        # Offered College x Degree x Semester slots (with degreetype_id so PG/PhD parity rollup matches classic ERP!)
        offered = DB.fetch_all("""
            SELECT DISTINCT
                MST.fk_collegeid AS college_id,
                LTRIM(RTRIM(COL.collegename)) AS collegename,
                LTRIM(RTRIM(ISNULL(COL.collegecode, ''))) AS collegecode,
                MST.degreeid AS degree_id,
                LTRIM(RTRIM(D.degreename)) AS degreename,
                ISNULL(D.fk_degreetypeid, 0) AS degreetype_id,
                MST.fk_semesterid AS semester_id,
                LTRIM(RTRIM(ISNULL(SEM.semester_roman, ''))) AS semester_roman,
                ISNULL(SEM.semesterorder, 99) AS semesterorder,
                ISNULL(MST.fk_exconfigid, 0) AS exconfig_id
            FROM SMS_CourseAllocationSemesterwiseByHOD MST
            INNER JOIN SMS_CourseAllocationSemesterwiseByHOD_Dtl DTL ON DTL.fk_courseallocid = MST.Pk_courseallocid
            INNER JOIN SMS_College_Mst COL ON COL.pk_collegeid = MST.fk_collegeid
            INNER JOIN SMS_Degree_Mst D ON D.pk_degreeid = MST.degreeid
            LEFT JOIN SMS_Semester_Mst SEM ON SEM.pk_semesterid = MST.fk_semesterid
            WHERE MST.fk_dgacasessionid = ? AND DTL.fk_courseid = ? AND ISNULL(DTL.courseActive, 0) = 1
            ORDER BY collegename, degreename, semesterorder
        """, [session_id, course_id])

        # Also include any College x Degree x Semester where students already enrolled
        enrolled_slots = DB.fetch_all("""
            SELECT S.fk_collegeid AS college_id,
                   LTRIM(RTRIM(COL.collegename)) AS collegename,
                   LTRIM(RTRIM(ISNULL(COL.collegecode, ''))) AS collegecode,
                   DC.fk_degreeid AS degree_id,
                   LTRIM(RTRIM(D.degreename)) AS degreename,
                   ISNULL(D.fk_degreetypeid, 0) AS degreetype_id,
                   DC.fk_semesterid AS semester_id,
                   LTRIM(RTRIM(ISNULL(SEM.semester_roman, ''))) AS semester_roman,
                   ISNULL(SEM.semesterorder, 99) AS semesterorder,
                   COUNT(DISTINCT A.fk_sturegid) AS stu_cnt
            FROM SMS_StuCourseAllocation A
            INNER JOIN SMS_Student_Mst S ON A.fk_sturegid = S.pk_sid
            INNER JOIN SMS_DegreeCycle_Mst DC ON A.fk_degreecycleid = DC.pk_degreecycleid
            INNER JOIN SMS_College_Mst COL ON COL.pk_collegeid = S.fk_collegeid
            INNER JOIN SMS_Degree_Mst D ON D.pk_degreeid = DC.fk_degreeid
            LEFT JOIN SMS_Semester_Mst SEM ON SEM.pk_semesterid = DC.fk_semesterid
            WHERE A.fk_dgacasessionid = ? AND A.fk_courseid = ? AND ISNULL(S.IsRegCancel, 0) = 0
            GROUP BY S.fk_collegeid, COL.collegename, COL.collegecode, DC.fk_degreeid, D.degreename,
                     D.fk_degreetypeid, DC.fk_semesterid, SEM.semester_roman, SEM.semesterorder
        """, [session_id, course_id])

        # Merge offered + enrolled slots:
        # For PG/PhD (degreetype_id <> 3), classic HOD Course Offer & Teacher Assignment use Sem I (Odd) / Sem II (Even)
        # as the canonical semester slot, so roll same-parity enrolled student counts (e.g. Sem III) into the offered slot
        # rather than creating a phantom duplicate Sem III row with a mismatched ExamConfig!
        slot_map = OrderedDict()
        pg_offered_by_parity = {}
        for r in offered:
            k = (r['college_id'], r['degree_id'], r['semester_id'])
            d = dict(r)
            if not d.get('exconfig_id'):
                d['exconfig_id'] = SmartDeskModel._resolve_regular_exconfig_id(session_id, r['degree_id'], r['semester_id'])
            d['stu_cnt'] = 0
            slot_map[k] = d
            if int(r.get('degreetype_id') or 0) != 3:
                parity = int(r.get('semesterorder') or 1) % 2
                pg_offered_by_parity.setdefault((r['college_id'], r['degree_id'], parity), k)

        for r in enrolled_slots:
            k = (r['college_id'], r['degree_id'], r['semester_id'])
            sc = int(r['stu_cnt'] or 0)
            if k in slot_map:
                slot_map[k]['stu_cnt'] += sc
                continue
            if int(r.get('degreetype_id') or 0) != 3:
                parity = int(r.get('semesterorder') or 1) % 2
                canon_k = pg_offered_by_parity.get((r['college_id'], r['degree_id'], parity))
                if canon_k and canon_k in slot_map:
                    slot_map[canon_k]['stu_cnt'] += sc
                    continue
            d = dict(r)
            d['exconfig_id'] = SmartDeskModel._resolve_regular_exconfig_id(session_id, r['degree_id'], r['semester_id'])
            d['stu_cnt'] = sc
            slot_map[k] = d

        # Load configured batches/groups (SMS_Batch_Mst + SMS_Batch_Dtl) for this session
        batch_rows = DB.fetch_all("""
            SELECT BM.fk_collegeid, BM.fk_degreeid, BM.fk_semesterid,
                   RTRIM(ISNULL(BM.theory_Practical, 'T')) AS tp,
                   BD.pk_batchdtl AS batch_id, LTRIM(RTRIM(BD.name_of_batch)) AS batch_name
            FROM SMS_Batch_Mst BM
            INNER JOIN SMS_Batch_Dtl BD ON BD.fk_batchid = BM.pk_batchid
            WHERE BM.fk_sessionid = ?
            ORDER BY BD.name_of_batch
        """, [session_id])
        batches_by_slot = {}
        for br in batch_rows:
            bk = (br['fk_collegeid'], br['fk_degreeid'], br['fk_semesterid'], br['tp'].upper())
            batches_by_slot.setdefault(bk, []).append({'id': br['batch_id'], 'name': br['batch_name']})

        # Load currently assigned teachers for this course & session
        assigned_rows = DB.fetch_all("""
            SELECT tm.pk_tcourseallocid, tm.fk_collegeid, tm.fk_degreeid, tm.fk_semesterid,
                   RTRIM(ISNULL(tm.coursetype, '')) AS tp,
                   ISNULL(tm.fk_batchdtlid, 0) AS batch_id,
                   LTRIM(RTRIM(ISNULL(bd.name_of_batch, 'ALL'))) AS batch_name,
                   tm.fk_employeeid AS emp_id,
                   LTRIM(RTRIM(ISNULL(e.empcode, ''))) AS empcode,
                   LTRIM(RTRIM(ISNULL(e.empname, ''))) AS empname,
                   CAST(ISNULL(td.IsMainTeacher, 0) AS INT) AS is_main
            FROM SMS_TCourseAlloc_Mst tm
            INNER JOIN SMS_TCourseAlloc_Dtl td ON td.fk_tcourseallocid = tm.pk_tcourseallocid
            LEFT JOIN SAL_Employee_Mst e ON e.pk_empid = tm.fk_employeeid
            LEFT JOIN SMS_Batch_Dtl bd ON bd.pk_batchdtl = tm.fk_batchdtlid
            WHERE tm.fk_sessionid = ? AND td.fk_courseid = ? AND ISNULL(td.Isactive, 1) = 1
            ORDER BY td.IsMainTeacher DESC, e.empname
        """, [session_id, course_id])

        assigned_by_slot = {}
        for ar in assigned_rows:
            ak = (ar['fk_collegeid'], ar['fk_degreeid'], ar['fk_semesterid'], ar['tp'].upper() or 'T', ar['batch_id'])
            assigned_by_slot.setdefault(ak, []).append(ar)

        # Expand each (College, Degree, Semester) into T/P x Batch/Group rows so multi-group courses are crystal clear!
        tp_modes = []
        if int(course['crhr_theory'] or 0) > 0:
            tp_modes.append('T')
        if int(course['crhr_practical'] or 0) > 0:
            tp_modes.append('P')
        if not tp_modes:
            tp_modes = ['T']

        rows_out = []
        allowed_col_set = {int(c) for c in allowed_college_ids} if allowed_college_ids else None
        for (col_id, deg_id, sem_id), sinfo in slot_map.items():
            if allowed_col_set is not None and int(sinfo.get('degreetype_id') or 0) == 3 and int(col_id) not in allowed_col_set:
                continue
            if degree_id_filter and int(deg_id) != int(degree_id_filter):
                continue
            for tp in tp_modes:
                blist = batches_by_slot.get((col_id, deg_id, sem_id, tp)) or [{'id': 0, 'name': 'ALL'}]
                for b in blist:
                    teachers = assigned_by_slot.get((col_id, deg_id, sem_id, tp, b['id']), [])
                    # Also include teachers assigned with batch_id=0 if b['id']!=0 and no batch-specific teacher yet
                    if not teachers and b['id'] == 0:
                        teachers = [ar for ar in assigned_rows if ar['fk_collegeid'] == col_id and ar['fk_degreeid'] == deg_id and ar['fk_semesterid'] == sem_id and (ar['tp'].upper() or 'T') == tp]
                    slot_key = f"{col_id}|{deg_id}|{sem_id}|{sinfo.get('exconfig_id', 0)}|{tp}|{b['id']}"
                    rows_out.append({
                        'slot_key': slot_key,
                        'college_id': col_id,
                        'collegename': sinfo['collegename'],
                        'collegecode': sinfo['collegecode'] or sinfo['collegename'],
                        'degree_id': deg_id,
                        'degreename': sinfo['degreename'],
                        'semester_id': sem_id,
                        'semester_roman': sinfo['semester_roman'],
                        'tp': tp,
                        'tp_label': 'Theory' if tp == 'T' else 'Practical',
                        'batch_id': b['id'],
                        'batch_name': b['name'],
                        'stu_cnt': sinfo['stu_cnt'],
                        'teachers': teachers,
                    })

        return course, rows_out

    @staticmethod
    def _resolve_regular_exconfig_id(session_id, degree_id, semester_id):
        """
        Resolves the exact Regular ('R') Exam Config ID for (session_id, degree_id, semester_id)
        so Odd semesters (I, III, V, VII) get the Aug-Jan config (e.g. 893) and Even semesters
        (II, IV, VI, VIII) get the Feb-Jul config (e.g. 894) — matching classic ERP 100%!
        """
        if not (session_id and degree_id):
            return 0
        if semester_id:
            ec = DB.fetch_one("""
                SELECT TOP 1 M.pk_exconfigid
                FROM SMS_ExamConfig_Mst M
                INNER JOIN SMS_ExamConfig_Dtl D ON D.fk_exconfigid = M.pk_exconfigid
                WHERE M.fk_sessionid = ? AND M.fk_degreeid = ?
                  AND D.fk_semesterid = ?
                  AND LTRIM(RTRIM(ISNULL(D.ExamType, 'R'))) = 'R'
                ORDER BY M.isactive DESC, M.pk_exconfigid DESC
            """, [session_id, degree_id, semester_id])
            if ec and ec.get('pk_exconfigid'):
                return int(ec['pk_exconfigid'])
            # Fallback by same semester parity
            sem_row = DB.fetch_one("SELECT semesterorder FROM SMS_Semester_Mst WHERE pk_semesterid = ?", [semester_id])
            if sem_row and sem_row.get('semesterorder') is not None:
                par = int(sem_row['semesterorder']) % 2
                ec2 = DB.fetch_one("""
                    SELECT TOP 1 M.pk_exconfigid
                    FROM SMS_ExamConfig_Mst M
                    INNER JOIN SMS_ExamConfig_Dtl D ON D.fk_exconfigid = M.pk_exconfigid
                    INNER JOIN SMS_Semester_Mst S ON S.pk_semesterid = D.fk_semesterid
                    WHERE M.fk_sessionid = ? AND M.fk_degreeid = ?
                      AND (S.semesterorder % 2) = ?
                      AND LTRIM(RTRIM(ISNULL(D.ExamType, 'R'))) = 'R'
                    ORDER BY M.isactive DESC, M.pk_exconfigid DESC
                """, [session_id, degree_id, par])
                if ec2 and ec2.get('pk_exconfigid'):
                    return int(ec2['pk_exconfigid'])
        ec3 = DB.fetch_one("""
            SELECT TOP 1 pk_exconfigid FROM SMS_ExamConfig_Mst
            WHERE fk_sessionid = ? AND fk_degreeid = ?
            ORDER BY isactive DESC, pk_exconfigid ASC
        """, [session_id, degree_id])
        return int(ec3['pk_exconfigid']) if ec3 and ec3.get('pk_exconfigid') else 0

    @staticmethod
    def assign_teacher_to_slots(session_id, course_id, employee_id, slot_keys, is_main_teacher=True, user_id=''):
        """
        Assigns `employee_id` to any selected subset of `(College, Degree, Semester, ExamConfig, T/P, Batch/Group)`
        slots in ONE click — supporting both 1-teacher-all-locations AND multi-teacher/multi-group splits!
        Never wipes other courses assigned to this teacher on the same master row.
        """
        if not (session_id and course_id and employee_id and slot_keys):
            return 0

        assigned_slots = 0
        for sk in slot_keys:
            parts = str(sk).split('|')
            if len(parts) != 6:
                continue
            col_id = safe_int(parts[0], 0)
            deg_id = safe_int(parts[1], 0)
            sem_id = safe_int(parts[2], 0)
            excfg_id = safe_int(parts[3], 0)
            tp = (parts[4] or 'T').strip().upper()[:1]
            batch_id = safe_int(parts[5], 0)
            if not (col_id and deg_id and sem_id):
                continue

            if not excfg_id:
                excfg_id = SmartDeskModel._resolve_regular_exconfig_id(session_id, deg_id, sem_id)

            # Ensure batch_id points to this session's actual ALL batch if slot had batch_id=0
            if not batch_id:
                b_row = DB.fetch_one("""
                    SELECT TOP 1 BD.pk_batchdtl
                    FROM SMS_Batch_Mst BM
                    INNER JOIN SMS_Batch_Dtl BD ON BD.fk_batchid = BM.pk_batchid
                    WHERE BM.fk_sessionid = ? AND BM.fk_collegeid = ? AND BM.fk_degreeid = ?
                      AND BM.fk_semesterid = ? AND UPPER(LTRIM(RTRIM(ISNULL(BM.theory_Practical, 'T')))) = ?
                    ORDER BY CASE WHEN UPPER(LTRIM(RTRIM(BD.name_of_batch))) LIKE 'ALL%' THEN 0 ELSE 1 END, BD.pk_batchdtl ASC
                """, [session_id, col_id, deg_id, sem_id, tp])
                if b_row and b_row.get('pk_batchdtl'):
                    batch_id = int(b_row['pk_batchdtl'])

            filters = {
                'session_id': session_id,
                'college_id': col_id,
                'degree_id': deg_id,
                'semester_id': sem_id,
                'exconfig_id': excfg_id,
                'employee_id': employee_id,
                'branch_id': 0,
                'coursetype': tp,
                'batch_id': batch_id,
            }
            master = AcademicsModel.get_teacher_course_assignment_master(filters)
            existing_cids, existing_main = (
                AcademicsModel.get_teacher_course_assignment_details(master['pk_tcourseallocid'])
                if master else (set(), set())
            )
            existing_cids.add(int(course_id))
            if is_main_teacher:
                existing_main.add(int(course_id))
            else:
                existing_main.discard(int(course_id))

            AcademicsModel.save_teacher_course_assignment(
                filters,
                sorted(existing_cids),
                sorted(existing_main),
                user_id,
            )
            assigned_slots += 1

        return assigned_slots

    @staticmethod
    def remove_teacher_from_slot(tcoursealloc_id, course_id):
        """Removes a single teacher assignment for a specific course from a slot."""
        if not (tcoursealloc_id and course_id):
            return False
        DB.execute(
            "DELETE FROM SMS_TCourseAlloc_Dtl WHERE fk_tcourseallocid = ? AND fk_courseid = ?",
            [tcoursealloc_id, course_id]
        )
        rem = DB.fetch_scalar("SELECT COUNT(*) FROM SMS_TCourseAlloc_Dtl WHERE fk_tcourseallocid = ?", [tcoursealloc_id]) or 0
        if rem == 0:
            DB.execute("DELETE FROM SMS_TCourseAlloc_Mst WHERE pk_tcourseallocid = ?", [tcoursealloc_id])
        return True

    @staticmethod
    def create_groups_for_slot(session_id, college_id, degree_id, semester_id, tp, num_groups):
        """
        Lets an HOD quickly split a large college/degree/semester class into N numbered groups (1..N)
        in SMS_Batch_Mst & SMS_Batch_Dtl when a single teacher cannot teach all students together.
        """
        num_groups = max(1, min(12, safe_int(num_groups, 2)))
        tp = (tp or 'T')[:1].upper()
        conn = DB.get_connection()
        cursor = conn.cursor()
        try:
            cursor.execute("""
                SELECT TOP 1 pk_batchid FROM SMS_Batch_Mst
                WHERE fk_sessionid = ? AND fk_collegeid = ? AND fk_degreeid = ?
                  AND fk_semesterid = ? AND RTRIM(ISNULL(theory_Practical, '')) = ?
            """, [session_id, college_id, degree_id, semester_id, tp])
            row = cursor.fetchone()
            if row:
                batch_mst_id = row[0]
                cursor.execute("UPDATE SMS_Batch_Mst SET no_of_batch = ? WHERE pk_batchid = ?", [num_groups, batch_mst_id])
            else:
                cursor.execute("""
                    INSERT INTO SMS_Batch_Mst (fk_collegeid, fk_degreeid, fk_branchid, fk_sessionid, theory_Practical, no_of_batch, fk_semesterid)
                    OUTPUT INSERTED.pk_batchid
                    VALUES (?, ?, NULL, ?, ?, ?, ?)
                """, [college_id, degree_id, session_id, tp, num_groups, semester_id])
                batch_mst_id = cursor.fetchone()[0]

            cursor.execute("SELECT LTRIM(RTRIM(name_of_batch)) FROM SMS_Batch_Dtl WHERE fk_batchid = ?", [batch_mst_id])
            existing_names = {r[0] for r in cursor.fetchall()}
            created = 0
            for idx in range(1, num_groups + 1):
                gname = str(idx)
                if gname not in existing_names:
                    cursor.execute("INSERT INTO SMS_Batch_Dtl (fk_batchid, name_of_batch) VALUES (?, ?)", [batch_mst_id, gname])
                    created += 1
            # Keep SMS_Batch_Mst.no_of_batch strictly equal to actual SMS_Batch_Dtl row count
            total_batches = len(existing_names) + created
            cursor.execute("UPDATE SMS_Batch_Mst SET no_of_batch = ? WHERE pk_batchid = ?", [total_batches, batch_mst_id])
            conn.commit()
            return True, f"Configured {num_groups} group(s) ({created} new, total {total_batches} batch option(s)) for {'Theory' if tp == 'T' else 'Practical'}."
        except Exception as ex:
            conn.rollback()
            return False, str(ex)
        finally:
            conn.close()

    @staticmethod
    def get_department_teachers(emp_id, is_admin=False):
        """Returns active teachers (prioritizing HOD's department first, then all university teachers)."""
        dept_ctx = AcademicsModel.get_hod_department_context(emp_id) if emp_id else {'hr_departments': []}
        hr_dept_ids = [d['id'] for d in dept_ctx.get('hr_departments', [])]

        if hr_dept_ids:
            ph = ','.join(['?'] * len(hr_dept_ids))
            order_expr = f"CASE WHEN E.fk_deptid IN ({ph}) THEN 0 ELSE 1 END"
            params = list(hr_dept_ids)
        else:
            order_expr = "0"
            params = []

        return DB.fetch_all(f"""
            SELECT
                E.pk_empid AS id,
                LTRIM(RTRIM(ISNULL(E.empcode, ''))) AS empcode,
                LTRIM(RTRIM(ISNULL(E.empname, ''))) AS empname,
                LTRIM(RTRIM(ISNULL(D.description, ''))) AS dept_name,
                {order_expr} AS is_other_dept
            FROM SAL_Employee_Mst E
            LEFT JOIN Department_Mst D ON D.pk_deptid = E.fk_deptid
            WHERE ISNULL(E.employeeleftstatus, 'N') <> 'Y'
              AND NULLIF(LTRIM(RTRIM(ISNULL(E.empname, ''))), '') IS NOT NULL
            ORDER BY is_other_dept, E.empname
        """, params)

    # ------------------------------------------------------------------
    # GRADE SUBMISSION LAST DATE NOTIFICATIONS (LIVE EVENT ASSIGNMENT TABLES)
    # Event 67 = Exam Marks Feeding For PG (Dean PGS)
    # Event 66 = Exam Marks Feeding For UG (Controller of Examinations / Registrar)
    # Zero DB schema changes — reads/writes SMS_DegreeWiseCalenderEvent & _trn directly!
    # ------------------------------------------------------------------
    @staticmethod
    def _to_date_only(val):
        if not val:
            return None
        if hasattr(val, 'date'):
            try:
                return val.date()
            except Exception:
                return val
        s = str(val).strip()[:10]
        for fmt in ('%Y-%m-%d', '%d/%m/%Y', '%d-%m-%Y'):
            try:
                return datetime.strptime(s, fmt).date()
            except Exception:
                pass
        return None

    @staticmethod
    def get_teacher_grade_submission_deadlines(emp_id, session_id=None, user_id=None, loc_id='', window_days=7):
        """
        Returns STRICTLY PENDING grade/marks submission & approval deadline notifications
        starting ONLY within `window_days` (default 7 days = 1 week) before the Last Date
        (including today & overdue if still pending):
          1. Own Teaching Courses (Teacher / HOD / Dean PGS / COE / Registrar):
             - ONLY courses with enrolled students (`total_stu > 0`)
             - EXCLUDES all courses already submitted & locked by teacher (`locked_stu >= total_stu`)
             - Split by PG/Ph.D. (Event 67 — Dean PGS) and UG/MBA (Event 66 — COE/Registrar)
          2. Approver Pending Courses (HOD / Dean PGS / COE / Registrar):
             - ONLY courses NOT yet approved at THIS officer's stage (strictly per live UM_UserPageRights)
             - EXCLUDES all courses already approved at that stage
             - ONLY courses with enrolled students (`total_stu > 0`) and deadline within 7 days (or overdue)
        """
        emp_id = (emp_id or '').strip()
        uid = (str(user_id or '')).strip()
        lid = (str(loc_id or '')).strip()
        if not emp_id and not uid:
            return {
                'has_deadlines': False, 'pg_items': [], 'ug_items': [], 'approval_items': [],
                'all_items': [], 'pending_count': 0, 'approval_pending_count': 0,
                'urgent_count': 0, 'overdue_count': 0, 'version_sig': '',
            }

        from app.cache import data_cache, cached_call
        sid_key = int(session_id) if session_id else 0
        win = int(window_days)

        # Resolve user's exact marks approval rights at (uid, lid) without leaking across locations
        can_hod = can_dpgs = can_coe = can_reg = False
        if uid:
            try:
                is_sup = NavModel._is_super_admin(uid)
                if not is_sup:
                    rights = NavModel.get_user_page_rights(uid, lid) or []
                    m56_view = {
                        " ".join(str(r.get('PageName') or '').strip().split()).lower()
                        for r in rights
                        if r.get('AllowView') and str(r.get('fk_moduleId')) == '56'
                    }
                    can_hod = 'hod marks approval' in m56_view
                    can_dpgs = 'deanpgs marks approval' in m56_view
                    can_coe = 'coe marks approval' in m56_view
                    can_reg = 'registrar approval' in m56_view
            except Exception:
                pass
        role_key = f"{int(can_hod)}{int(can_dpgs)}{int(can_coe)}{int(can_reg)}"

        def _load():
            if sid_key:
                sess_row = DB.fetch_one("SELECT pk_sessionid AS id, LTRIM(RTRIM(sessionname)) AS name FROM SMS_AcademicSession_Mst WHERE pk_sessionid = ?", [sid_key])
                sid = sid_key
                sname = sess_row['name'] if sess_row else ''
            else:
                cs = SmartDeskModel.get_current_session()
                sid = int(cs['id'])
                sname = (cs.get('name') or '').strip()

            # Load all Event 66 & 67 rows for this session in ONE fast query
            ev_rows = DB.fetch_all("""
                SELECT
                    DW.fk_collegeid, DW.fk_degreeid, DW.fk_degreeyearid,
                    T.fk_eventid, T.odd_fromDate, T.odd_toDate, T.even_fromDate, T.even_toDate,
                    LTRIM(RTRIM(ISNULL(T.remarks, ''))) AS remarks,
                    T.pk_dwcetrn_id,
                    LTRIM(RTRIM(ISNULL(U.name, ISNULL(U.loginname, '')))) AS set_by_name
                FROM SMS_DegreeWiseCalenderEvent DW
                INNER JOIN SMS_DegreeWiseCalenderEvent_trn T ON T.fk_dwceid = DW.pk_dwceid
                LEFT JOIN UM_Users_Mst U ON U.pk_userId = DW.fk_userId
                WHERE DW.fk_sessionid = ? AND T.fk_eventid IN (66, 67)
                  AND (T.odd_toDate IS NOT NULL OR T.even_toDate IS NOT NULL)
                ORDER BY T.pk_dwcetrn_id DESC
            """, [sid])

            if not ev_rows:
                return {
                    'has_deadlines': False, 'session_id': sid, 'session_name': sname,
                    'window_days': win, 'pg_items': [], 'ug_items': [], 'approval_items': [],
                    'all_items': [], 'pending_count': 0, 'approval_pending_count': 0,
                    'urgent_count': 0, 'overdue_count': 0,
                    'pg_summary': None, 'ug_summary': None, 'approval_summary': None, 'version_sig': '',
                }

            ev_exact = {}
            ev_by_deg = {}
            ev_by_type = {}
            for er in ev_rows:
                eid = int(er['fk_eventid'] or 0)
                k3 = (int(er['fk_collegeid'] or 0), int(er['fk_degreeid'] or 0), eid)
                k2 = (int(er['fk_degreeid'] or 0), eid)
                if k3 not in ev_exact:
                    ev_exact[k3] = er
                if k2 not in ev_by_deg:
                    ev_by_deg[k2] = er
                if eid not in ev_by_type:
                    ev_by_type[eid] = er

            today = datetime.now().date()

            def _resolve_deadline(col_id, deg_id, deg_name, degtype, is_odd):
                is_ug_mba = (int(degtype or 0) == 3) or ('MBA' in (deg_name or '').upper())
                pref_ev = 66 if is_ug_mba else 67
                ev = ev_exact.get((col_id, deg_id, pref_ev)) or ev_by_deg.get((deg_id, pref_ev))
                if not ev and 'MBA' in (deg_name or '').upper():
                    ev = ev_exact.get((col_id, deg_id, 67)) or ev_by_deg.get((deg_id, 67))
                if not ev:
                    return None
                if is_odd:
                    f_dt = SmartDeskModel._to_date_only(ev.get('odd_fromDate')) or SmartDeskModel._to_date_only(ev.get('even_fromDate'))
                    t_dt = SmartDeskModel._to_date_only(ev.get('odd_toDate')) or SmartDeskModel._to_date_only(ev.get('even_toDate'))
                else:
                    f_dt = SmartDeskModel._to_date_only(ev.get('even_fromDate')) or SmartDeskModel._to_date_only(ev.get('odd_fromDate'))
                    t_dt = SmartDeskModel._to_date_only(ev.get('even_toDate')) or SmartDeskModel._to_date_only(ev.get('odd_toDate'))
                if not t_dt:
                    return None
                days_left = (t_dt - today).days
                # STRICT RULE: Notification starts ONLY 1 week (window_days=7) before Last Date!
                if days_left > win:
                    return None
                if days_left < 0:
                    st_code, st_txt = 'overdue', f'Overdue by {abs(days_left)} day(s)'
                elif days_left == 0:
                    st_code, st_txt = 'urgent', 'LAST DATE TODAY!'
                elif days_left <= 3:
                    st_code, st_txt = 'urgent', f'{days_left} day(s) left'
                else:
                    st_code, st_txt = 'upcoming', f'{days_left} days left'
                return {
                    'is_ug_mba': is_ug_mba,
                    'stream': 'UG/MBA' if is_ug_mba else 'PG/Ph.D.',
                    'authority': 'Controller of Examinations / Registrar' if is_ug_mba else 'Dean PGS',
                    'event_id': int(ev['fk_eventid']),
                    'from_date': f_dt.strftime('%d/%m/%Y') if f_dt else '',
                    'to_date': t_dt.strftime('%d/%m/%Y'),
                    'to_date_iso': t_dt.strftime('%Y-%m-%d'),
                    'days_left': days_left,
                    'status_code': st_code,
                    'status_text': st_txt,
                    'remarks': (ev.get('remarks') or '').strip(),
                    'set_by': (ev.get('set_by_name') or '').strip(),
                }

            pg_items = []
            ug_items = []
            approval_items = []
            sig_parts = [str(sid)]

            # --------------------------------------------------------------
            # PART A: OWN TEACHING COURSES — GRADES NOT YET SUBMITTED/LOCKED
            # (Applies to Teachers, HODs, Dean PGS, COE, Registrar for courses they teach!)
            # --------------------------------------------------------------
            if emp_id:
                allocs = DB.fetch_all("""
                    SELECT DISTINCT
                        TM.fk_collegeid AS college_id,
                        LTRIM(RTRIM(ISNULL(COL.collegename, ''))) AS collegename,
                        TM.fk_degreeid AS degree_id,
                        LTRIM(RTRIM(ISNULL(DG.degreename, ''))) AS degreename,
                        ISNULL(DG.fk_degreetypeid, 0) AS degtype,
                        TM.fk_semesterid AS semester_id,
                        ISNULL(SM.semesterorder, 1) AS semesterorder,
                        LTRIM(RTRIM(ISNULL(SM.semester_roman, ''))) AS sem_roman,
                        C.pk_courseid AS course_id,
                        LTRIM(RTRIM(ISNULL(C.coursecode, ''))) AS coursecode,
                        LTRIM(RTRIM(ISNULL(C.coursename, ''))) AS coursename,
                        ISNULL(C.IsResearch, 0) AS is_research
                    FROM SMS_TCourseAlloc_Mst TM
                    INNER JOIN SMS_TCourseAlloc_Dtl TD ON TD.fk_tcourseallocid = TM.pk_tcourseallocid
                    INNER JOIN SMS_Course_Mst C ON C.pk_courseid = TD.fk_courseid
                    INNER JOIN SMS_College_Mst COL ON COL.pk_collegeid = TM.fk_collegeid
                    INNER JOIN SMS_Degree_Mst DG ON DG.pk_degreeid = TM.fk_degreeid
                    LEFT JOIN SMS_Semester_Mst SM ON SM.pk_semesterid = TM.fk_semesterid
                    WHERE TM.fk_employeeid = ? AND TM.fk_sessionid = ? AND ISNULL(TD.Isactive, 1) = 1
                    ORDER BY coursecode, collegename, degreename
                """, [emp_id, sid])

                if allocs:
                    cids = sorted({int(a['course_id']) for a in allocs})
                    cid_ph = ','.join(['?'] * len(cids))
                    has_res_alloc = any(SmartDeskModel.is_research_guide_course(a['coursecode'], a['is_research']) for a in allocs)
                    adv_sids_dl = SmartDeskModel.get_advisor_student_ids(emp_id) if has_res_alloc else set()

                    stu_dl_rows = DB.fetch_all(f"""
                        SELECT
                            SCA.fk_courseid, S.fk_collegeid, DC.fk_degreeid,
                            (ISNULL(SM.semesterorder, 1) % 2) AS sem_parity,
                            S.pk_sid, SCA.Pk_stucourseallocid AS alloc_id,
                            MAX(CASE WHEN M.Pk_Stumarksdtlid IS NOT NULL THEN 1 ELSE 0 END) AS is_lck
                        FROM SMS_StuCourseAllocation SCA
                        INNER JOIN SMS_Student_Mst S ON S.pk_sid = SCA.fk_sturegid
                        INNER JOIN SMS_DegreeCycle_Mst DC ON DC.pk_degreecycleid = SCA.fk_degreecycleid
                        LEFT JOIN SMS_Semester_Mst SM ON SM.pk_semesterid = DC.fk_semesterid
                        LEFT JOIN SMS_StuExamMarks_Dtl M
                          ON M.fk_stucourseallocid = SCA.Pk_stucourseallocid AND ISNULL(M.islocked, 0) = 1
                        WHERE SCA.fk_dgacasessionid = ? AND SCA.fk_courseid IN ({cid_ph})
                          AND ISNULL(S.IsRegCancel, 0) = 0
                        GROUP BY SCA.fk_courseid, S.fk_collegeid, DC.fk_degreeid, (ISNULL(SM.semesterorder, 1) % 2), S.pk_sid, SCA.Pk_stucourseallocid
                    """, [sid] + cids)

                    res_cids = {int(a['course_id']) for a in allocs if SmartDeskModel.is_research_guide_course(a['coursecode'], a['is_research'])}
                    lock_map = {}
                    for r in stu_dl_rows:
                        rcid = int(r['fk_courseid'])
                        if rcid in res_cids and int(r['pk_sid']) not in adv_sids_dl:
                            continue
                        k = (rcid, int(r['fk_collegeid']), int(r['fk_degreeid']), int(r['sem_parity'] or 0))
                        tot_c, lck_c = lock_map.get(k, (0, 0))
                        lock_map[k] = (tot_c + 1, lck_c + int(r['is_lck'] or 0))

                    seen_slices = set()
                    for a in allocs:
                        col_id = int(a['college_id'])
                        deg_id = int(a['degree_id'])
                        cid = int(a['course_id'])
                        deg_name = a['degreename']
                        is_odd = (int(a['semesterorder'] or 1) % 2 == 1)
                        sem_parity = 1 if is_odd else 0

                        slice_key = (cid, col_id, deg_id, sem_parity)
                        if slice_key in seen_slices:
                            continue
                        seen_slices.add(slice_key)

                        total_stu, locked_stu = lock_map.get(slice_key, (0, 0))
                        # STRICT RULES:
                        # 1. Exclude 0-student courses
                        # 2. Exclude courses whose grades are ALREADY submitted & locked by teacher!
                        if total_stu <= 0 or locked_stu >= total_stu:
                            continue

                        dl = _resolve_deadline(col_id, deg_id, deg_name, a['degtype'], is_odd)
                        if not dl:
                            continue

                        item = {
                            'kind': 'teaching',
                            'stage_label': 'Grade Submission Pending (Teacher)',
                            'stream': dl['stream'],
                            'authority': dl['authority'],
                            'event_id': dl['event_id'],
                            'course_id': cid,
                            'coursecode': a['coursecode'],
                            'coursename': a['coursename'],
                            'college_id': col_id,
                            'collegename': a['collegename'],
                            'degree_id': deg_id,
                            'degreename': deg_name,
                            'sem_roman': a['sem_roman'] or '',
                            'from_date': dl['from_date'],
                            'to_date': dl['to_date'],
                            'to_date_iso': dl['to_date_iso'],
                            'days_left': dl['days_left'],
                            'total_stu': total_stu,
                            'locked_stu': locked_stu,
                            'is_submitted': False,
                            'is_pending': True,
                            'status_code': dl['status_code'],
                            'status_text': dl['status_text'],
                            'remarks': dl['remarks'],
                            'set_by': dl['set_by'],
                            'workspace_url': f'/smart_desk/teacher/course/{cid}?session_id={sid}&mode=marks',
                            'action_label': 'Enter Marks',
                        }
                        sig_parts.append(f"T:{cid}:{deg_id}:{dl['to_date_iso']}:{locked_stu}/{total_stu}:{dl['remarks'][:25]}")
                        if dl['is_ug_mba']:
                            ug_items.append(item)
                        else:
                            pg_items.append(item)

            # --------------------------------------------------------------
            # PART B: APPROVER PENDING COURSES (HOD / DEAN PGS / COE / REGISTRAR)
            # Shows ONLY courses submitted & locked by teacher/prior stage and
            # NOT YET APPROVED by THIS officer, with students > 0 & days_left <= 7!
            # --------------------------------------------------------------
            stage_specs = []
            if can_hod and emp_id:
                dept_ctx = AcademicsModel.get_hod_department_context(emp_id) or {}
                sms_d = [int(x) for x in (dept_ctx.get('sms_dept_ids') or []) if str(x).isdigit()]
                hr_d = [str(d['id']).strip() for d in (dept_ctx.get('hr_departments') or []) if d.get('id')]
                d_conds, d_params = [], []
                if sms_d:
                    d_conds.append(f"C.fk_Deptid IN ({','.join(['?'] * len(sms_d))})")
                    d_params.extend(sms_d)
                if hr_d:
                    d_conds.append(f"C.fk_DeptEmpid IN ({','.join(['?'] * len(hr_d))})")
                    d_params.extend(hr_d)
                if d_conds:
                    stage_specs.append((
                        'hod', 'HOD Approval Pending',
                        f"ISNULL(D.islocked, 0) = 1 AND ISNULL(E.isinternal, 0) = 1 AND (ISNULL(D.IsApprovedByHOD, 0) = 0 OR ISNULL(D.islockedbyHOD, 0) = 0) AND ({' OR '.join(d_conds)})",
                        d_params,
                    ))
            if can_dpgs:
                stage_specs.append((
                    'dean_pgs', 'Dean PGS Approval Pending',
                    "ISNULL(D.islocked, 0) = 1 AND ISNULL(E.isinternal, 0) = 1 AND (ISNULL(D.islockedbyHOD, 0) = 1 OR ISNULL(D.IsApprovedByHOD, 0) = 1) AND ISNULL(D.IsApprovedByDeanPGS, 0) = 0 AND ISNULL(DG.fk_degreetypeid, 0) <> 3 AND ISNULL(A.IsSummer, 0) = 0 AND ISNULL(A.IsSupplementary, 0) = 0",
                    [],
                ))
            if can_coe:
                stage_specs.append((
                    'coe', 'COE Approval Pending',
                    "ISNULL(C.isNC, 0) = 0 AND ISNULL(D.islocked, 0) = 1 AND ISNULL(D.IsApprovedByCOE, 0) = 0 AND ISNULL(D.IsApprovedByRegistrar, 0) = 0 AND (DG.fk_degreetypeid = 3 OR DG.degreename LIKE '%MBA%') AND (ISNULL(E.isinternal, 0) = 0 OR ISNULL(D.islockedbyHOD, 0) = 1 OR ISNULL(D.IsApprovedByHOD, 0) = 1)",
                    [],
                ))
            if can_reg:
                stage_specs.append((
                    'registrar', 'Registrar Approval Pending',
                    "ISNULL(DG.fk_degreetypeid, 0) = 3 AND ISNULL(D.IsApprovedByCOE, 0) = 1 AND ISNULL(D.IsApprovedByRegistrar, 0) = 0 AND ISNULL(E.isinternal, 0) = 1",
                    [],
                ))

            for stg_key, stg_label, stg_where, stg_params in stage_specs:
                ap_rows = DB.fetch_all(f"""
                    SELECT
                        S.fk_collegeid AS college_id,
                        LTRIM(RTRIM(ISNULL(COL.collegename, ''))) AS collegename,
                        DC.fk_degreeid AS degree_id,
                        LTRIM(RTRIM(ISNULL(DG.degreename, ''))) AS degreename,
                        ISNULL(DG.fk_degreetypeid, 0) AS degtype,
                        ISNULL(MAX(SM.semesterorder), 1) AS semesterorder,
                        MAX(LTRIM(RTRIM(ISNULL(SM.semester_roman, '')))) AS sem_roman,
                        C.pk_courseid AS course_id,
                        LTRIM(RTRIM(ISNULL(C.coursecode, ''))) AS coursecode,
                        LTRIM(RTRIM(ISNULL(C.coursename, ''))) AS coursename,
                        COUNT(DISTINCT A.fk_sturegid) AS pending_stu
                    FROM SMS_StuCourseAllocation A
                    INNER JOIN SMS_Course_Mst C ON A.fk_courseid = C.pk_courseid
                    INNER JOIN SMS_DegreeCycle_Mst DC ON A.fk_degreecycleid = DC.pk_degreecycleid
                    INNER JOIN SMS_Degree_Mst DG ON DC.fk_degreeid = DG.pk_degreeid
                    INNER JOIN SMS_Student_Mst S ON A.fk_sturegid = S.pk_sid
                    INNER JOIN SMS_College_Mst COL ON S.fk_collegeid = COL.pk_collegeid
                    LEFT JOIN SMS_Semester_Mst SM ON DC.fk_semesterid = SM.pk_semesterid
                    INNER JOIN SMS_StuExamMarks_Dtl D ON A.Pk_stucourseallocid = D.fk_stucourseallocid
                    INNER JOIN SMS_DgExam_Mst M ON D.fk_dgexammapid = M.pk_dgexammapid
                    INNER JOIN SMS_Exam_Mst E ON M.fk_examid = E.pk_examid
                    WHERE A.fk_dgacasessionid = ?
                      AND ISNULL(S.IsRegCancel, 0) = 0
                      AND {stg_where}
                    GROUP BY S.fk_collegeid, COL.collegename, DC.fk_degreeid, DG.degreename,
                             DG.fk_degreetypeid, C.pk_courseid, C.coursecode, C.coursename
                    ORDER BY C.coursecode, COL.collegename, DG.degreename
                """, [sid] + stg_params)

                for r in ap_rows:
                    p_stu = int(r['pending_stu'] or 0)
                    if p_stu <= 0:
                        continue
                    col_id = int(r['college_id'])
                    deg_id = int(r['degree_id'])
                    cid = int(r['course_id'])
                    is_odd = (int(r['semesterorder'] or 1) % 2 == 1)
                    dl = _resolve_deadline(col_id, deg_id, r['degreename'], r['degtype'], is_odd)
                    if not dl:
                        continue
                    approval_items.append({
                        'kind': 'approval',
                        'stage_key': stg_key,
                        'stage_label': stg_label,
                        'stream': dl['stream'],
                        'authority': dl['authority'],
                        'event_id': dl['event_id'],
                        'course_id': cid,
                        'coursecode': r['coursecode'],
                        'coursename': r['coursename'],
                        'college_id': col_id,
                        'collegename': r['collegename'],
                        'degree_id': deg_id,
                        'degreename': r['degreename'],
                        'sem_roman': r['sem_roman'] or '',
                        'from_date': dl['from_date'],
                        'to_date': dl['to_date'],
                        'to_date_iso': dl['to_date_iso'],
                        'days_left': dl['days_left'],
                        'total_stu': p_stu,
                        'locked_stu': p_stu,
                        'is_submitted': False,
                        'is_pending': True,
                        'status_code': dl['status_code'],
                        'status_text': dl['status_text'],
                        'remarks': dl['remarks'],
                        'set_by': dl['set_by'],
                        'workspace_url': f'/smart_desk/marks_approval?stage={stg_key}&session_id={sid}&status=pending',
                        'action_label': 'Approve Now',
                    })
                    sig_parts.append(f"A:{stg_key}:{cid}:{deg_id}:{dl['to_date_iso']}:{p_stu}")

            sort_key = lambda x: (x['days_left'], x['coursecode'], x['collegename'])
            pg_items.sort(key=sort_key)
            ug_items.sort(key=sort_key)
            approval_items.sort(key=sort_key)
            all_items = pg_items + ug_items + approval_items

            def _summarize(lst, authority_lbl):
                if not lst:
                    return None
                nearest = min(lst, key=lambda x: x['days_left'])
                remarks_list = sorted({x['remarks'] for x in lst if x['remarks']})
                return {
                    'authority': authority_lbl,
                    'total_slices': len(lst),
                    'pending_slices': len(lst),
                    'submitted_slices': 0,
                    'nearest_last_date': nearest['to_date'],
                    'nearest_days_left': nearest['days_left'],
                    'nearest_status_code': nearest['status_code'],
                    'nearest_status_text': nearest['status_text'],
                    'remarks': ' | '.join(remarks_list[:2]),
                }

            import hashlib
            ver_sig = hashlib.md5('|'.join(sorted(set(sig_parts))).encode('utf-8')).hexdigest()[:12] if all_items else ''

            appr_stages_lbl = ' / '.join(sorted({x['stage_label'] for x in approval_items})) if approval_items else ''

            return {
                'has_deadlines': bool(all_items),
                'session_id': sid,
                'session_name': sname,
                'window_days': win,
                'pg_items': pg_items,
                'ug_items': ug_items,
                'approval_items': approval_items,
                'all_items': all_items,
                'pending_count': len(all_items),
                'teaching_pending_count': len(pg_items) + len(ug_items),
                'approval_pending_count': len(approval_items),
                'urgent_count': sum(1 for x in all_items if x['days_left'] <= 3),
                'overdue_count': sum(1 for x in all_items if x['days_left'] < 0),
                'pg_summary': _summarize(pg_items, 'Dean PGS'),
                'ug_summary': _summarize(ug_items, 'Controller of Examinations / Registrar'),
                'approval_summary': _summarize(approval_items, appr_stages_lbl or 'Approver Queue'),
                'version_sig': ver_sig,
            }

        return cached_call(data_cache, ('teacher_grade_deadlines_v4', uid, emp_id, lid, sid_key, win, role_key), 120.0, _load)

    @staticmethod
    def get_grade_deadline_overview(session_id, stream='ALL'):
        """
        Returns current configured Grade Submission Last Dates from SMS_DegreeWiseCalenderEvent_trn
        for Dean PGS (Event 67: PG/Ph.D.) and COE/Registrar (Event 66: UG/MBA).
        """
        ev_filter = "(67)" if stream == 'PG' else ("(66)" if stream == 'UG' else "(66, 67)")
        rows = DB.fetch_all(f"""
            SELECT
                DW.pk_dwceid, DW.fk_collegeid, LTRIM(RTRIM(COL.collegename)) AS collegename,
                DW.fk_degreeid, LTRIM(RTRIM(DG.degreename)) AS degreename, ISNULL(DG.fk_degreetypeid, 0) AS degtype,
                DW.fk_degreeyearid, ISNULL(YR.degreeyear_char, CAST(DW.fk_degreeyearid AS varchar)) AS year_name,
                T.pk_dwcetrn_id, T.fk_eventid, LTRIM(RTRIM(EV.Event_name)) AS event_name,
                T.odd_fromDate, T.odd_toDate, T.even_fromDate, T.even_toDate,
                LTRIM(RTRIM(ISNULL(T.remarks, ''))) AS remarks,
                LTRIM(RTRIM(ISNULL(U.name, ISNULL(U.loginname, '')))) AS updated_by,
                T.CreatedOn
            FROM SMS_DegreeWiseCalenderEvent DW
            INNER JOIN SMS_DegreeWiseCalenderEvent_trn T ON T.fk_dwceid = DW.pk_dwceid
            INNER JOIN SMS_EventCalender_Mst EV ON EV.pk_eventid = T.fk_eventid
            LEFT JOIN SMS_College_Mst COL ON COL.pk_collegeid = DW.fk_collegeid
            LEFT JOIN SMS_Degree_Mst DG ON DG.pk_degreeid = DW.fk_degreeid
            LEFT JOIN SMS_DegreeYear_Mst YR ON YR.pk_degreeyearid = DW.fk_degreeyearid
            LEFT JOIN UM_Users_Mst U ON U.pk_userId = DW.fk_userId
            WHERE DW.fk_sessionid = ? AND T.fk_eventid IN {ev_filter}
            ORDER BY T.fk_eventid DESC, COL.collegename, DG.degreename, DW.fk_degreeyearid
        """, [int(session_id)])
        for r in rows:
            for k in ('odd_fromDate', 'odd_toDate', 'even_fromDate', 'even_toDate'):
                d = SmartDeskModel._to_date_only(r.get(k))
                r[k + '_fmt'] = d.strftime('%d/%m/%Y') if d else '-'
        return rows

    @staticmethod
    def bulk_set_grade_submission_deadline(session_id, stream, term_parity, from_date_str, to_date_str, remarks, user_id, college_ids=None, degree_ids=None):
        """
        Bulk sets Grade Submission Start & Last Date across all matching active (College x Degree x Year)
        calendar records in existing SMS_DegreeWiseCalenderEvent & SMS_DegreeWiseCalenderEvent_trn tables
        (Zero DB schema changes — 100% synced with classic Event Assignment).
          - stream == 'PG' -> fk_eventid = 67 ('Exam Marks Feeding For PG', Dean PGS)
          - stream == 'UG' -> fk_eventid = 66 ('Exam Marks Feeding For UG', COE / Registrar)
        """
        session_id = int(session_id)
        is_pg = (str(stream).upper() == 'PG')
        event_id = 67 if is_pg else 66
        f_dt = SmartDeskModel._to_date_only(from_date_str)
        t_dt = SmartDeskModel._to_date_only(to_date_str)
        if not t_dt:
            return 0, 'Please enter a valid Grade Submission Last Date.'
        if not f_dt:
            f_dt = datetime.now().date()
        if f_dt > t_dt:
            return 0, 'Start Date cannot be after the Last Date.'

        f_sql = f_dt.strftime('%Y-%m-%d')
        t_sql = t_dt.strftime('%Y-%m-%d')
        parity = (term_parity or 'ODD').strip().upper()
        rem = safe_str(remarks, 250)

        # Resolve target (college_id, degree_id, year_id) combinations active in this session
        # (from existing SMS_DegreeWiseCalenderEvent + SMS_TCourseAlloc_Mst + SMS_CollegeDegreeBranchMap_Mst)
        where_deg = "ISNULL(DG.fk_degreetypeid, 0) <> 3 AND UPPER(ISNULL(DG.degreename, '')) NOT LIKE '%MBA%'" if is_pg else "(ISNULL(DG.fk_degreetypeid, 0) = 3 OR UPPER(ISNULL(DG.degreename, '')) LIKE '%MBA%')"
        extra_w = []
        params = [session_id, session_id]
        if college_ids:
            cids = [int(x) for x in college_ids if str(x).isdigit()]
            if cids:
                extra_w.append(f"X.college_id IN ({','.join(['?'] * len(cids))})")
                params.extend(cids)
        if degree_ids:
            dids = [int(x) for x in degree_ids if str(x).isdigit()]
            if dids:
                extra_w.append(f"X.degree_id IN ({','.join(['?'] * len(dids))})")
                params.extend(dids)
        extra_sql = (" AND " + " AND ".join(extra_w)) if extra_w else ""

        targets = DB.fetch_all(f"""
            SELECT DISTINCT X.college_id, X.degree_id, X.year_id
            FROM (
                SELECT fk_collegeid AS college_id, fk_degreeid AS degree_id, ISNULL(fk_degreeyearid, 1) AS year_id
                FROM SMS_DegreeWiseCalenderEvent WHERE fk_sessionid = ?
                UNION
                SELECT DISTINCT TM.fk_collegeid AS college_id, TM.fk_degreeid AS degree_id, 1 AS year_id
                FROM SMS_TCourseAlloc_Mst TM
                INNER JOIN SMS_TCourseAlloc_Dtl TD ON TD.fk_tcourseallocid = TM.pk_tcourseallocid
                WHERE TM.fk_sessionid = ? AND ISNULL(TD.Isactive, 1) = 1
            ) X
            INNER JOIN SMS_Degree_Mst DG ON DG.pk_degreeid = X.degree_id
            WHERE {where_deg} {extra_sql}
        """, params)

        if not targets:
            return 0, 'No active College × Degree records matched your filter for this session.'

        updated_cnt = 0
        for tg in targets:
            col_id, deg_id, yr_id = int(tg['college_id']), int(tg['degree_id']), int(tg['year_id'] or 1)
            mst = DB.fetch_one("""
                SELECT TOP 1 pk_dwceid FROM SMS_DegreeWiseCalenderEvent
                WHERE fk_collegeid = ? AND fk_sessionid = ? AND fk_degreeid = ? AND fk_degreeyearid = ?
                ORDER BY pk_dwceid DESC
            """, [col_id, session_id, deg_id, yr_id])
            if mst:
                dwce_id = int(mst['pk_dwceid'])
                DB.execute("UPDATE SMS_DegreeWiseCalenderEvent SET fk_userId = ? WHERE pk_dwceid = ?", [str(user_id), dwce_id])
            else:
                DB.execute("""
                    INSERT INTO SMS_DegreeWiseCalenderEvent (fk_collegeid, fk_sessionid, fk_degreeid, fk_degreeyearid, CreatedOn, fk_userId)
                    VALUES (?, ?, ?, ?, GETDATE(), ?)
                """, [col_id, session_id, deg_id, yr_id, str(user_id)])
                mst = DB.fetch_one("""
                    SELECT TOP 1 pk_dwceid FROM SMS_DegreeWiseCalenderEvent
                    WHERE fk_collegeid = ? AND fk_sessionid = ? AND fk_degreeid = ? AND fk_degreeyearid = ?
                    ORDER BY pk_dwceid DESC
                """, [col_id, session_id, deg_id, yr_id])
                if not mst:
                    continue
                dwce_id = int(mst['pk_dwceid'])

            ex_trn = DB.fetch_one("""
                SELECT TOP 1 pk_dwcetrn_id FROM SMS_DegreeWiseCalenderEvent_trn
                WHERE fk_dwceid = ? AND fk_eventid = ?
                ORDER BY pk_dwcetrn_id DESC
            """, [dwce_id, event_id])

            if ex_trn:
                if parity == 'EVEN':
                    DB.execute("""
                        UPDATE SMS_DegreeWiseCalenderEvent_trn
                        SET even_fromDate = ?, even_toDate = ?, remarks = ?, CreatedOn = GETDATE()
                        WHERE pk_dwcetrn_id = ?
                    """, [f_sql, t_sql, rem, ex_trn['pk_dwcetrn_id']])
                else:
                    DB.execute("""
                        UPDATE SMS_DegreeWiseCalenderEvent_trn
                        SET odd_fromDate = ?, odd_toDate = ?, remarks = ?, CreatedOn = GETDATE()
                        WHERE pk_dwcetrn_id = ?
                    """, [f_sql, t_sql, rem, ex_trn['pk_dwcetrn_id']])
            else:
                if parity == 'EVEN':
                    DB.execute("""
                        INSERT INTO SMS_DegreeWiseCalenderEvent_trn
                            (fk_dwceid, fk_eventid, odd_fromDate, odd_toDate, even_fromDate, even_toDate, remarks, events_for, CreatedOn)
                        VALUES (?, ?, NULL, NULL, ?, ?, ?, 'A', GETDATE())
                    """, [dwce_id, event_id, f_sql, t_sql, rem])
                else:
                    DB.execute("""
                        INSERT INTO SMS_DegreeWiseCalenderEvent_trn
                            (fk_dwceid, fk_eventid, odd_fromDate, odd_toDate, even_fromDate, even_toDate, remarks, events_for, CreatedOn)
                        VALUES (?, ?, ?, ?, NULL, NULL, ?, 'A', GETDATE())
                    """, [dwce_id, event_id, f_sql, t_sql, rem])
            updated_cnt += 1

        lbl = 'PG / Ph.D. (Dean PGS — Event 67)' if is_pg else 'UG / MBA (COE / Registrar — Event 66)'
        return updated_cnt, f'Updated Grade Submission Last Date ({f_dt.strftime("%d/%m/%Y")} to {t_dt.strftime("%d/%m/%Y")}) for {updated_cnt} {lbl} degree calendar slot(s). All assigned teachers will see the updated notification pop-up immediately!'
