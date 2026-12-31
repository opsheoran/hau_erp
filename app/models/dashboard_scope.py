"""
Unified Role-Based Dashboard Scope Engine (Zero-DDL, Live-Rights Driven).

Resolves every logged-in user's authoritative data-visibility scope at their currently
selected location (`loc_id`) using live HAU ERP database tables ONLY:
  - university : Super Admin / VC / Registrar / COE -> Whole University (all colleges & streams)
  - dean_pgs   : Dean PGS / Staff Dean PGS          -> All PG & Ph.D. students (Whole University)
  - dean       : College Dean / Dean Office / Prin. -> Whole College (own college + permitted sister campuses)
  - hod        : Head of Department                 -> Own Department ONLY (dept courses, branches, faculty)
  - teacher    : Faculty / Guide                    -> Own Assigned Courses & Students ONLY (599/699 advisee-scoped)
  - office_loc : Non-academic / Location Officer    -> Own Location / College / Controlling Office / Dept ONLY

Every dashboard (Admission & Academics, Examination & Results, Student Attendance, Fee Management,
Establishment, Payroll) enforces these bounds SERVER-SIDE (OWASP A01) and keys caches by `scope['cache_tag']`.
"""
from app.cache import data_cache, cached_call
from app.db import DB
from app.models.academics import AcademicsModel
from app.models.nav import NavModel
from app.security import is_portal_admin


PG_DEGREE_SQL_TMPL = (
    "((ISNULL({a}.fk_degreetypeid, 0) IN (2, 4) AND ISNULL({a}.degreename, '') NOT LIKE '%MBA%') "
    "OR ISNULL({a}.degreename, '') LIKE '%PG%Diploma%' "
    "OR ISNULL({a}.degreename, '') LIKE '%Post-Graduate%Diploma%')"
)

# Exact live UM_WebPage_Mst page captions (lowercased) that identify authority tiers
_UNIVERSITY_EXEC_PAGES = {
    'coe marks approval',
    'marks approval by coe',
    'registrar marks approval',
    'marks approval by registrar',
    'course allocation approval for ug/pg[by registrar]',
    'student marks entry(coe)',
}

_DEAN_PGS_PAGES = {
    'deanpgs marks approval',
    'dean pgs marks approval',
    'deanpgs approval',
    'marks approval by dean pgs',
    'advisory committee approval by deanpgs',
    'advisory committee approval by dean pgs',
    'advisory approval by deanpgs',
    'course plan approval by deanpgs',
    'course plan approval by dean pgs',
    'course allocation approval for ug/pg[by deanpgs]',
    'course allocation approval for ug/pg[by dean pgs]',
    'igrade approval by deanpgs',
    'i-grade approval by deanpgs',
    'i-grade approval by dean pgs',
}

_COLLEGE_DEAN_PAGES = {
    'college dean approval',
    'advisory committee approval by college dean',
    'course allocation approval for ug/pg[by college dean]',
    'course allocation approval for ug/pg[by dean]',
    'i-grade approval by college dean',
    'igrade approval by college dean',
    'addition/withdrawal approval by college dean',
    'supplementary approval by college dean',
    'rechecking approval by dean[ug]',
}

_HOD_PAGES = {
    'hod marks approval',
    'marks approval by hod',
    'hod approval',
    'advisory committee approval by hod',
    'course offer (by hod)',
    'teacher course assignment',
    'teacher course allocation(on hod login)',
}

_TEACHER_PAGES = {
    'student marks entry(ug and mba)',
    'student marks entry(pg/phd) by teacher',
    'teacher assigned courses for student marks entry(pg/phd)',
    'student marks entry(igrade)',
    'student marks entry(supplementary)',
    'student marks entry(re-evaluation)',
    'student marks entry(revised)',
    'student marks entry(revised pg/phd)',
    'student marks entry(pg/phd summer)',
    'student grading(ncc/nss)',
    'course allocation approval for ug/pg[by teacher]',
    'addition/withdrawal approval by teacher',
    'i-grade approval by teacher',
    'student attendance entry(ug/mba)',
    'student attendance entry(pg)',
    'student attendance entry',
}


def _norm(s):
    return " ".join(str(s or "").strip().split()).lower()


class DashboardScopeModel:
    @staticmethod
    def pg_degree_sql(alias='D'):
        return PG_DEGREE_SQL_TMPL.format(a=alias)

    @staticmethod
    def resolve(user_id, emp_id='', loc_id='', view_as=''):
        """
        Resolve authoritative role scope for (user_id, emp_id, loc_id).
        Optional `view_as='teacher'` lets a teaching HOD/Dean/Dean PGS switch DOWNWARD
        to inspect their personal teaching view (never upward!).
        """
        uid = str(user_id or '').strip()
        eid = str(emp_id or '').strip()
        loc = str(loc_id or '').strip()
        vas = (view_as or '').strip().lower()

        if not uid:
            return DashboardScopeModel._empty_scope()

        base = cached_call(
            data_cache,
            ('dash_scope_v1', uid, eid, loc),
            180.0,
            lambda: DashboardScopeModel._resolve_uncached(uid, eid, loc),
        )
        # Allow downward switch ONLY to personal 'teacher' view if user actually teaches courses
        if vas == 'teacher' and base.get('has_teaching_load') and base.get('role') != 'teacher':
            t_scope = dict(base)
            t_scope['role'] = 'teacher'
            t_scope['role_label'] = 'My Teaching View'
            t_scope['scope_subtitle'] = f"{base.get('emp_name') or 'Faculty'} — My Courses & Students Only"
            t_scope['badge_color'] = '#2563eb'
            t_scope['can_choose_college'] = False
            t_scope['can_choose_dept'] = False
            t_scope['can_choose_stream'] = False
            t_scope['can_view_nirf'] = False
            t_scope['is_downward_view'] = True
            t_scope['primary_role'] = base.get('role')
            t_scope['primary_role_label'] = base.get('role_label')
            t_scope['cache_tag'] = ('teacher', eid, loc)
            return t_scope
        return base

    @staticmethod
    def _empty_scope():
        return {
            'role': 'office_loc',
            'primary_role': 'office_loc',
            'role_label': 'Restricted View',
            'primary_role_label': 'Restricted View',
            'scope_subtitle': 'No active user session',
            'badge_color': '#475569',
            'is_admin': False,
            'is_downward_view': False,
            'has_teaching_load': False,
            'user_id': '',
            'emp_id': '',
            'emp_name': '',
            'loc_id': '',
            'loc_name': '',
            'college_ids': [],
            'college_names': [],
            'hr_dept_ids': [],
            'hr_dept_names': [],
            'branch_ids': [],
            'sms_dept_ids': [],
            'stream_lock': '',
            'controlling_ids': [],
            'ddo_ids': [],
            'can_choose_college': False,
            'can_choose_dept': False,
            'can_choose_stream': False,
            'can_view_nirf': False,
            'cache_tag': ('empty',),
        }

    @staticmethod
    def _resolve_uncached(uid, eid, loc):
        from flask import has_request_context
        is_admin = bool((has_request_context() and is_portal_admin(uid)) or NavModel._is_super_admin(uid))

        # Resolve emp_id from UM_Users_Mst if not in session
        if not eid:
            u_row = DB.fetch_one(
                "SELECT TOP 1 fk_empId, LTRIM(RTRIM(ISNULL(name, ''))) AS uname FROM UM_Users_Mst WHERE pk_userId = ?",
                [uid],
            )
            if u_row and u_row.get('fk_empId'):
                eid = str(u_row['fk_empId']).strip()
            emp_name = (u_row.get('uname') or '') if u_row else ''
        else:
            emp_name = ''

        emp_row = None
        if eid:
            emp_row = DB.fetch_one("""
                SELECT TOP 1 LTRIM(RTRIM(ISNULL(E.empname, ''))) AS empname,
                       LTRIM(RTRIM(ISNULL(E.empcode, ''))) AS empcode,
                       E.fk_deptid, E.fk_locid, E.fk_ddoid, E.fk_controllingid
                FROM SAL_Employee_Mst E
                WHERE E.pk_empid = ?
            """, [eid])
            if emp_row and emp_row.get('empname'):
                emp_name = emp_row['empname']

        loc_name = ''
        if loc:
            lr = DB.fetch_one("SELECT LTRIM(RTRIM(ISNULL(locname, ''))) AS n FROM Location_Mst WHERE pk_locid = ?", [loc])
            loc_name = lr['n'] if lr else loc

        # Gather all granted View pages at this location (or all locations if loc omitted)
        page_set = set()
        try:
            if loc:
                pr = DB.fetch_all("""
                    SELECT DISTINCT LTRIM(RTRIM(WP.menucaption)) AS cap
                    FROM UM_UserPageRights UPR
                    INNER JOIN UM_UserModuleDetails UMD ON UMD.pk_usermoddetailId = UPR.fk_usermoddetailId
                    INNER JOIN UM_WebPage_Mst WP ON WP.pk_webpageId = UPR.fk_webpageId
                    WHERE UMD.fk_userId = ? AND UMD.fk_locid = ? AND ISNULL(UPR.AllowView, 0) = 1
                """, [uid, loc])
            else:
                pr = DB.fetch_all("""
                    SELECT DISTINCT LTRIM(RTRIM(WP.menucaption)) AS cap
                    FROM UM_UserPageRights UPR
                    INNER JOIN UM_UserModuleDetails UMD ON UMD.pk_usermoddetailId = UPR.fk_usermoddetailId
                    INNER JOIN UM_WebPage_Mst WP ON WP.pk_webpageId = UPR.fk_webpageId
                    WHERE UMD.fk_userId = ? AND ISNULL(UPR.AllowView, 0) = 1
                """, [uid])
            page_set = {_norm(r['cap']) for r in pr if r.get('cap')}
        except Exception:
            page_set = set()

        # Check HOD / Department context
        dept_ctx = AcademicsModel.get_hod_department_context(eid) if eid else {
            'hr_departments': [], 'sms_dept_ids': [], 'branch_ids': [], 'branches': [], 'code_prefixes': []
        }
        hr_depts = dept_ctx.get('hr_departments') or []
        hr_dept_ids = [str(d['id']).strip() for d in hr_depts if d.get('id')]
        hr_dept_names = [str(d['name']).strip() for d in hr_depts if d.get('name')]
        hr_names_l = [n.lower() for n in hr_dept_names]
        branch_ids = [int(b) for b in (dept_ctx.get('branch_ids') or []) if str(b).isdigit()]
        sms_dept_ids = [int(x) for x in (dept_ctx.get('sms_dept_ids') or []) if str(x).isdigit()]

        # Explicit HOD rows where Department_Mst.Hod_Id = eid
        direct_hod_rows = DB.fetch_all(
            "SELECT pk_deptid, LTRIM(RTRIM(ISNULL(description, ''))) AS name FROM Department_Mst WHERE Hod_Id = ?",
            [eid],
        ) if eid else []
        direct_hod_ids = {str(r['pk_deptid']).strip() for r in direct_hod_rows if r.get('pk_deptid')}
        direct_hod_names_l = [(r.get('name') or '').lower() for r in direct_hod_rows]

        # Check whether this user teaches any courses or advises any research students (for downward switch & teacher role)
        has_teaching_load = False
        if eid:
            t_cnt = DB.fetch_scalar("""
                SELECT TOP 1 1 FROM SMS_TCourseAlloc_Mst tm
                INNER JOIN SMS_TCourseAlloc_Dtl td ON td.fk_tcourseallocid = tm.pk_tcourseallocid
                WHERE tm.fk_employeeid = ? AND ISNULL(td.Isactive, 1) = 1
            """, [eid])
            if t_cnt:
                has_teaching_load = True
            else:
                a_cnt = DB.fetch_scalar("""
                    SELECT TOP 1 1 FROM SMS_Advisory_Committee_Dtl WHERE fk_empid = ? AND fk_statusid = 1
                """, [eid])
                has_teaching_load = bool(a_cnt)

        # Resolve College(s) mapped to current location + sister campuses for Dean Office
        loc_col_row = DB.fetch_one(
            "SELECT TOP 1 pk_collegeid AS id, LTRIM(RTRIM(collegename)) AS name FROM SMS_College_Mst WHERE fk_locid = ?",
            [loc],
        ) if loc else None
        loc_col_id = int(loc_col_row['id']) if loc_col_row else 0
        loc_col_name = loc_col_row['name'] if loc_col_row else ''

        # Resolve Controlling Office / DDO IDs for HR / Payroll / Establishment dashboards
        controlling_ids = []
        ddo_ids = []
        if emp_row:
            if emp_row.get('fk_controllingid'):
                controlling_ids.append(str(emp_row['fk_controllingid']).strip())
            if emp_row.get('fk_ddoid'):
                ddo_ids.append(str(emp_row['fk_ddoid']).strip())
        if loc:
            try:
                loc_ddos = DB.fetch_all("""
                    SELECT DISTINCT E.fk_ddoid, DDO.fk_Controllid
                    FROM SAL_Employee_Mst E
                    LEFT JOIN DDO_Mst DDO ON E.fk_ddoid = DDO.pk_ddoid
                    WHERE E.fk_locid = ? AND ISNULL(E.employeeleftstatus, 'N') = 'N'
                """, [loc])
                for ld in loc_ddos:
                    if ld.get('fk_ddoid') and str(ld['fk_ddoid']).strip() not in ddo_ids:
                        ddo_ids.append(str(ld['fk_ddoid']).strip())
                    if ld.get('fk_Controllid') and str(ld['fk_Controllid']).strip() not in controlling_ids:
                        controlling_ids.append(str(ld['fk_Controllid']).strip())
            except Exception:
                pass

        # ---- DETERMINE AUTHORITATIVE ROLE TIER ----
        is_vc_reg_loc = loc in ('VC-7', 'VC-61')  # VC Office / Registrar Hisar HQ
        has_univ_exec_pages = bool(page_set & _UNIVERSITY_EXEC_PAGES)
        has_dean_pgs_pages = bool(page_set & _DEAN_PGS_PAGES)
        is_dean_pgs_dept = any(
            ('post graduate' in nm or 'dean pgs' in nm or 'staff dean pgs' in nm)
            for nm in (hr_names_l + direct_hod_names_l)
        ) or ('VC-29' in direct_hod_ids) or ('CO-145' in direct_hod_ids) or (
            emp_row and str(emp_row.get('fk_deptid') or '').strip() in ('VC-29', 'CO-145')
        )

        from app.models.smart_desk import SmartDeskModel
        is_ug_dean_dept, _extra_d, dean_ug_cols = SmartDeskModel._resolve_dean_ug_scope(
            eid, dept_ctx, loc_id=loc, user_id=uid,
        )
        has_col_dean_pages = bool(page_set & _COLLEGE_DEAN_PAGES)

        # Subject HOD check (excluding pure Dean Office / Dean PGS departments)
        subject_hod_depts = [
            d for d in direct_hod_rows
            if not any(kw in (d.get('name') or '').lower() for kw in ('dean office', 'dean, post graduate', 'staff dean pgs', 'coa bawal', 'college of agriculture, bawal', 'associate dean'))
        ]
        has_hod_pages = bool(page_set & _HOD_PAGES)
        has_teacher_pages = bool(page_set & _TEACHER_PAGES)

        # Priority 1: University Executive (Admin / Registrar / COE / VC HQ)
        if is_admin or has_univ_exec_pages or (is_vc_reg_loc and not eid):
            role = 'university'
            role_label = 'University Executive View' if not is_admin else 'University Admin View'
            scope_subtitle = 'Whole University — All Colleges, Departments & Programs'
            badge_color = '#1e3a8a'
            college_ids, college_names = [], []
            stream_lock = ''
            can_choose_college, can_choose_dept, can_choose_stream, can_view_nirf = True, True, True, True

        # Priority 2: Dean PGS -> Whole University PG & Ph.D. Students ONLY
        elif has_dean_pgs_pages or is_dean_pgs_dept:
            role = 'dean_pgs'
            role_label = 'Dean PGS View'
            scope_subtitle = 'Whole University — All PG & Ph.D. Students & Courses Only'
            badge_color = '#6d28d9'
            college_ids, college_names = [], []
            stream_lock = 'PG'
            can_choose_college, can_choose_dept, can_choose_stream, can_view_nirf = True, True, False, True

        # Priority 3: College Dean / Dean Office / College Principal -> Whole College
        elif has_col_dean_pages or is_ug_dean_dept:
            role = 'dean'
            role_label = 'College Dean View'
            # Resolve allowed colleges cleanly
            cids = list(dean_ug_cols) if dean_ug_cols else ([loc_col_id] if loc_col_id else [])
            if not cids and loc_col_id:
                cids = [loc_col_id]
            college_ids = sorted(set(int(c) for c in cids if int(c) > 0))
            if college_ids:
                ph = ','.join(['?'] * len(college_ids))
                c_rows = DB.fetch_all(
                    f"SELECT pk_collegeid, LTRIM(RTRIM(collegename)) AS n FROM SMS_College_Mst WHERE pk_collegeid IN ({ph}) ORDER BY collegename",
                    college_ids,
                )
                college_names = [r['n'] for r in c_rows]
            else:
                college_names = [loc_col_name] if loc_col_name else []
            if len(college_names) == 1:
                scope_subtitle = f"{college_names[0]} — Whole College Statistics"
            elif college_names:
                scope_subtitle = f"{', '.join(college_names[:2])}" + (f" (+{len(college_names)-2} campuses)" if len(college_names) > 2 else "") + " — College Statistics"
            else:
                scope_subtitle = f"{loc_name or 'Assigned College'} — Whole College Statistics"
            badge_color = '#0f766e'
            stream_lock = ''
            can_choose_college = len(college_ids) > 1
            can_choose_dept, can_choose_stream, can_view_nirf = True, True, True

        # Priority 4: Head of Department (HOD) -> Own Department ONLY
        elif subject_hod_depts or (has_hod_pages and hr_dept_ids and not is_ug_dean_dept):
            role = 'hod'
            role_label = 'HOD Department View'
            # Keep only the HOD's department(s)
            if subject_hod_depts:
                hr_dept_ids = [str(d['pk_deptid']).strip() for d in subject_hod_depts]
                hr_dept_names = [str(d['name']).strip() for d in subject_hod_depts]
                # Refresh branch_ids strictly for these subject departments
                ph_d = ','.join(['?'] * len(hr_dept_ids))
                b_rows = DB.fetch_all(
                    f"SELECT Pk_BranchId FROM SMS_BranchMst WHERE fk_deptidDdo IN ({ph_d}) AND ISNULL(Isactive, 1) = 1",
                    hr_dept_ids,
                )
                branch_ids = [int(r['Pk_BranchId']) for r in b_rows if r.get('Pk_BranchId')]
            dept_lbl = ', '.join(hr_dept_names[:2]) + (f' (+{len(hr_dept_names)-2})' if len(hr_dept_names) > 2 else '')
            scope_subtitle = f"Department of {dept_lbl} — Department Statistics Only" if dept_lbl else 'Department Statistics Only'
            badge_color = '#15803d'
            college_ids = [loc_col_id] if loc_col_id else []
            college_names = [loc_col_name] if loc_col_name else []
            stream_lock = ''
            can_choose_college, can_choose_dept, can_choose_stream, can_view_nirf = False, False, True, False

        # Priority 5: Teacher / Faculty / Guide -> Own Assigned Courses & Students ONLY
        elif eid and (has_teaching_load or has_teacher_pages):
            role = 'teacher'
            role_label = 'Teacher View'
            dept_part = f" ({hr_dept_names[0]})" if hr_dept_names else ''
            scope_subtitle = f"{emp_name or 'Faculty'}{dept_part} — My Assigned Courses & Students Only"
            badge_color = '#2563eb'
            college_ids = [loc_col_id] if loc_col_id else []
            college_names = [loc_col_name] if loc_col_name else []
            stream_lock = ''
            can_choose_college, can_choose_dept, can_choose_stream, can_view_nirf = False, False, False, False

        # Priority 6: Office / Location Staff (Fee, Payroll, Establishment, DSW, Library, KVK, etc.)
        else:
            role = 'office_loc'
            role_label = 'Office / Location View'
            college_ids = [loc_col_id] if loc_col_id else []
            college_names = [loc_col_name] if loc_col_name else []
            lbl_parts = [p for p in (loc_col_name or loc_name, hr_dept_names[0] if hr_dept_names else '') if p]
            scope_subtitle = f"{' · '.join(lbl_parts)} — Scoped to Your Location & Role" if lbl_parts else 'Scoped to Your Assigned Office'
            badge_color = '#475569'
            stream_lock = ''
            can_choose_college, can_choose_dept, can_choose_stream, can_view_nirf = False, False, True, False

        cache_tag = (
            role,
            eid if role in ('teacher', 'hod') else '',
            tuple(college_ids),
            tuple(hr_dept_ids) if role in ('hod', 'office_loc') else (),
            tuple(branch_ids) if role == 'hod' else (),
            stream_lock,
            loc if role == 'office_loc' else '',
        )

        return {
            'role': role,
            'primary_role': role,
            'role_label': role_label,
            'primary_role_label': role_label,
            'scope_subtitle': scope_subtitle,
            'badge_color': badge_color,
            'is_admin': is_admin,
            'is_downward_view': False,
            'has_teaching_load': has_teaching_load,
            'user_id': uid,
            'emp_id': eid,
            'emp_name': emp_name,
            'loc_id': loc,
            'loc_name': loc_name,
            'college_ids': college_ids,
            'college_names': college_names,
            'hr_dept_ids': hr_dept_ids,
            'hr_dept_names': hr_dept_names,
            'branch_ids': branch_ids,
            'sms_dept_ids': sms_dept_ids,
            'stream_lock': stream_lock,
            'controlling_ids': controlling_ids,
            'ddo_ids': ddo_ids,
            'can_choose_college': can_choose_college,
            'can_choose_dept': can_choose_dept,
            'can_choose_stream': can_choose_stream,
            'can_view_nirf': can_view_nirf,
            'cache_tag': cache_tag,
        }

    @staticmethod
    def teacher_alloc_sql(emp_id, ca_alias='ca', st_alias='st', c_alias='c', dc_alias='dc'):
        """
        SQL WHERE clause + params matching ONLY rows belonging to `emp_id`'s assigned courses,
        with 599/699/IsResearch courses strictly restricted to `emp_id`'s Major Advisees!
        """
        sql = f"""(
            EXISTS (
                SELECT 1 FROM SMS_TCourseAlloc_Mst tm
                INNER JOIN SMS_TCourseAlloc_Dtl td ON td.fk_tcourseallocid = tm.pk_tcourseallocid
                WHERE tm.fk_employeeid = ?
                  AND tm.fk_sessionid = {ca_alias}.fk_dgacasessionid
                  AND tm.fk_collegeid = {st_alias}.fk_collegeid
                  AND tm.fk_degreeid = {dc_alias}.fk_degreeid
                  AND td.fk_courseid = {ca_alias}.fk_courseid
                  AND ISNULL(td.Isactive, 1) = 1
            )
            AND (
                NOT (ISNULL({c_alias}.IsResearch, 0) = 1 OR {c_alias}.coursecode LIKE '%599%' OR {c_alias}.coursecode LIKE '%699%')
                OR EXISTS (
                    SELECT 1 FROM SMS_Advisory_Committee_Mst AM
                    INNER JOIN SMS_Advisory_Committee_Dtl AD ON AM.pk_adcid = AD.fk_adcid
                    WHERE AM.fk_stid = {st_alias}.pk_sid AND AD.fk_empid = ? AND AD.fk_statusid = 1
                )
                OR EXISTS (
                    SELECT 1 FROM sms_AdvisoryStudentApproval ASA
                    WHERE ASA.fk_sturegid = {st_alias}.pk_sid AND ASA.fk_empid = ? AND ASA.fk_stid = 1
                )
            )
        )"""
        return sql, [emp_id, emp_id, emp_id]

    @staticmethod
    def hod_course_or_branch_sql(scope, c_alias='c', st_alias='st'):
        """
        SQL WHERE clause + params matching ONLY rows belonging to THIS HOD's department
        (either course owned by HOD's HR/SMS department OR student belongs to HOD's branch).
        """
        conds = []
        params = []
        hr_ids = scope.get('hr_dept_ids') or []
        sms_ids = scope.get('sms_dept_ids') or []
        br_ids = scope.get('branch_ids') or []
        if hr_ids:
            conds.append(f"{c_alias}.fk_DeptEmpid IN ({','.join(['?'] * len(hr_ids))})")
            params.extend(hr_ids)
        if sms_ids:
            conds.append(f"{c_alias}.fk_Deptid IN ({','.join(['?'] * len(sms_ids))})")
            params.extend(sms_ids)
        if br_ids and st_alias:
            conds.append(f"{st_alias}.fk_branchid IN ({','.join(['?'] * len(br_ids))})")
            params.extend(br_ids)
        if not conds:
            return "1=0", []
        return f"({' OR '.join(conds)})", params
