"""
Centralized Role-Scoped Pending Approvals Engine (CCS HAU ERP).

Strict Pending-Only Guarantee:
  - Lists ONLY activities currently awaiting THIS logged-in officer's action.
  - Excludes every item already reviewed / forwarded / approved / rejected by this
    officer (e.g., SAR/ACR rows with Status='Success' or already-graded rows,
    final-approved Advisory Committees, Teacher-rejected I-Grades, unlocked marks,
    and Property Returns not routed to this officer).
  - Provides interactive course/batch drill-down (`get_queue_details`) for all
    course & marks approval queues so clicking a queue opens the exact pending
    courses list, and clicking any course opens the target approval form with all
    dropdowns automatically pre-filled and data auto-loaded.
"""
from datetime import datetime
from urllib.parse import quote, urlencode

from app.cache import data_cache
from app.db import DB
from app.models import NavModel
from app.security import is_portal_admin, safe_int, safe_str

_CACHE_PREFIX = 'pending_approvals_v2'


def _norm_cap(s):
    txt = " ".join(str(s or "").strip().split()).lower()
    for suf in (' [report]', ' [a]'):
        if txt.endswith(suf):
            txt = txt[:-len(suf)].strip()
    return txt


def _go_url(mod_id, target_path, loc_id=None):
    base = f"/go_approval?mod={int(mod_id)}&next={quote(target_path, safe='/')}"
    if loc_id:
        base += f"&loc={quote(str(loc_id).strip(), safe='')}"
    return base


def _url_with_params(path, params):
    clean = {k: str(v) for k, v in (params or {}).items() if v is not None and str(v).strip() != ''}
    if not clean:
        return path
    return f"{path}?{urlencode(clean)}"


class PendingApprovalsModel:
    """Fast, cached, strictly pending-only & role-scoped aggregator with course drill-down."""

    @staticmethod
    def invalidate_user_cache(user_id):
        """Clear cached approval summary for a user (e.g., after taking approval action)."""
        try:
            uid = str(user_id or '')
            for k in list(data_cache._store.keys()):
                if isinstance(k, tuple) and len(k) >= 2 and k[0] == _CACHE_PREFIX and k[1] == uid:
                    data_cache._store.pop(k, None)
        except Exception:
            pass

    @staticmethod
    def invalidate_all_caches():
        """Clear cached approval summaries for all users (e.g., after UMM rights updates)."""
        try:
            for k in list(data_cache._store.keys()):
                if isinstance(k, tuple) and len(k) >= 1 and k[0] == _CACHE_PREFIX:
                    data_cache._store.pop(k, None)
        except Exception:
            pass

    @staticmethod
    def _resolve_context(user_id, emp_id=None, loc_id=None, portal_emp_emulated=False):
        uid = safe_str(user_id, 30)
        real_emp_id = '' if portal_emp_emulated else safe_str(emp_id, 30)
        lid = safe_str(loc_id, 30)

        try:
            is_super = bool(is_portal_admin(uid) or NavModel._is_super_admin(uid))
        except RuntimeError:
            is_super = bool(NavModel._is_super_admin(uid))

        all_rights = NavModel.get_user_page_rights(uid, lid) if lid else []
        allowed_pages = set()
        allowed_pages_by_mod = {}
        allowed_mods = set()
        for r in all_rights:
            if not r.get('AllowView'):
                continue
            np = _norm_cap(r.get('PageName'))
            allowed_pages.add(np)
            mid = r.get('fk_moduleId')
            if mid is not None:
                m_s = str(mid)
                allowed_mods.add(m_s)
                allowed_pages_by_mod.setdefault(m_s, set()).add(np)

        def has_page(*captions, mod_id=None):
            if is_super:
                return True
            pool = allowed_pages_by_mod.get(str(mod_id), set()) if mod_id is not None else allowed_pages
            return any(_norm_cap(c) in pool for c in captions)

        def has_mod(mod_id):
            if is_super:
                return True
            return str(mod_id) in allowed_mods

        hod_hr_depts = []
        sms_dept_ids = []
        hod_branch_ids = []
        dean_college_ids = []
        role_badges = set()

        if real_emp_id:
            emp_row = DB.fetch_one("""
                SELECT E.pk_empid, E.fk_deptid, E.fk_ddoid, E.fk_locid,
                       ISNULL(D.designation, '') AS designation
                FROM SAL_Employee_Mst E
                LEFT JOIN SAL_Designation_Mst D ON E.fk_desgid = D.pk_desgid
                WHERE E.pk_empid = ?
            """, [real_emp_id])
            desg_u = (emp_row.get('designation') or '').upper() if emp_row else ''
            if 'VICE CHANCELLOR' in desg_u or desg_u == 'VC':
                role_badges.add('Vice Chancellor')
            if 'DEAN' in desg_u and 'PGS' in desg_u:
                role_badges.add('Dean PGS')
            elif 'DEAN' in desg_u:
                role_badges.add('College Dean')
            if 'REGISTRAR' in desg_u:
                role_badges.add('Registrar')
            if 'CONTROLLER' in desg_u or 'COE' in desg_u:
                role_badges.add('COE')

            try:
                from app.models.academics import AcademicsModel
                hod_ctx = AcademicsModel.get_hod_department_context(real_emp_id) or {}
                hod_hr_depts = [str(d['id']).strip() for d in (hod_ctx.get('hr_departments') or []) if d.get('id')]
                sms_dept_ids = [int(x) for x in (hod_ctx.get('sms_dept_ids') or []) if str(x).isdigit()]
                hod_branch_ids = [int(b) for b in (hod_ctx.get('branch_ids') or []) if str(b).isdigit()]
                explicit_hod = DB.fetch_scalar("SELECT COUNT(*) FROM Department_Mst WHERE Hod_Id = ?", [real_emp_id]) or 0
                if explicit_hod > 0:
                    role_badges.add('HOD')
            except Exception:
                pass

        if is_super:
            role_badges.add('Super Admin')

        if lid:
            c_rows = DB.fetch_all("SELECT pk_collegeid FROM SMS_College_Mst WHERE fk_locid = ?", [lid])
            dean_college_ids = [int(r['pk_collegeid']) for r in c_rows if r.get('pk_collegeid')]

        recent_ses_rows = DB.fetch_all("""
            SELECT TOP 2 pk_sessionid FROM SMS_AcademicSession_Mst
            ORDER BY sessionorder DESC, pk_sessionid DESC
        """)
        curr_ses = int(recent_ses_rows[0]['pk_sessionid']) if recent_ses_rows else None
        recent_ses_ids = [int(r['pk_sessionid']) for r in recent_ses_rows if r.get('pk_sessionid')]

        return {
            'uid': uid,
            'real_emp_id': real_emp_id,
            'lid': lid,
            'is_super': is_super,
            'has_page': has_page,
            'has_mod': has_mod,
            'hod_hr_depts': hod_hr_depts,
            'sms_dept_ids': sms_dept_ids,
            'hod_branch_ids': hod_branch_ids,
            'dean_college_ids': dean_college_ids,
            'role_badges': role_badges,
            'curr_ses': curr_ses,
            'recent_ses_ids': recent_ses_ids,
        }

    @staticmethod
    def _hod_marks_dept_sql(ctx):
        """Exact HOD department filter matching app/blueprints/examination/hod_marks_approval.py."""
        if ctx['is_super'] or not ctx['real_emp_id']:
            return "", []
        conds = []
        params = []
        if ctx['sms_dept_ids']:
            ph = ",".join(["?"] * len(ctx['sms_dept_ids']))
            conds.append(f"C.fk_Deptid IN ({ph})")
            params.extend(ctx['sms_dept_ids'])
        if ctx['hod_hr_depts']:
            ph = ",".join(["?"] * len(ctx['hod_hr_depts']))
            conds.append(f"C.fk_DeptEmpid IN ({ph})")
            params.extend(ctx['hod_hr_depts'])
        if not conds:
            return None, []
        return f" AND ({' OR '.join(conds)})", params

    @staticmethod
    def get_for_user(user_id, emp_id=None, loc_id=None, portal_emp_emulated=False, force_refresh=False):
        uid = safe_str(user_id, 30)
        if not uid:
            return {'total_pending': 0, 'categories_count': 0, 'role_badges': [], 'items': [], 'generated_at': ''}

        real_emp_id = '' if portal_emp_emulated else safe_str(emp_id, 30)
        lid = safe_str(loc_id, 30)

        cache_key = (_CACHE_PREFIX, uid, real_emp_id, lid)
        if not force_refresh:
            cached, hit = data_cache.get(cache_key)
            if hit:
                return cached

        ctx = PendingApprovalsModel._resolve_context(uid, emp_id, loc_id, portal_emp_emulated)
        is_super = ctx['is_super']
        has_page = ctx['has_page']
        has_mod = ctx['has_mod']
        hod_branch_ids = ctx['hod_branch_ids']
        dean_college_ids = ctx['dean_college_ids']
        role_badges = ctx['role_badges']
        curr_ses = ctx['curr_ses']
        recent_ses_ids = ctx['recent_ses_ids']

        items = []

        def add_item(key, group, mod_id, mod_name, title, subtitle, count, path,
                     icon='fa-tasks', priority='normal', has_drilldown=False, unit_label='pending'):
            cnt = int(count or 0)
            if cnt <= 0:
                return
            items.append({
                'key': key,
                'group': group,
                'module_id': int(mod_id),
                'module_name': mod_name,
                'title': title,
                'subtitle': subtitle,
                'count': cnt,
                'unit_label': unit_label,
                'url': path,
                'go_url': _go_url(mod_id, path),
                'icon': icon,
                'priority': priority,
                'has_drilldown': bool(has_drilldown),
            })

        # ==================================================================
        # GROUP 1: LEAVE & EMPLOYEE PORTAL APPROVALS (Strictly Pending MY Action)
        # ==================================================================
        if real_emp_id:
            try:
                lv_cnt = DB.fetch_scalar("""
                    SELECT COUNT(*) FROM SAL_Leave_Request_Mst
                    WHERE fk_reportingto = ? AND leavestatus = 'S' AND ISNULL(iscancelled, 'N') = 'N'
                """, [real_emp_id]) or 0
                if lv_cnt > 0:
                    role_badges.add('Reporting Officer')
                    add_item(
                        'leave_approval', 'Leave & HR', 75, 'Leave Management',
                        'Leave Requests Pending Approval',
                        'Employee leave applications routed to you for sanction',
                        lv_cnt, '/leave/approvals', icon='fa-calendar-check', priority='high',
                    )
            except Exception:
                pass

            try:
                from app.models.leave import LeaveModel
                can_rows = LeaveModel.get_pending_cancel_approvals(real_emp_id) or []
                if can_rows:
                    role_badges.add('Reporting Officer')
                    add_item(
                        'leave_cancel_approval', 'Leave & HR', 75, 'Leave Management',
                        'Leave Cancellation Requests',
                        'Pending leave cancellation approvals assigned to you',
                        len(can_rows), '/leave/cancel_approvals', icon='fa-calendar-times', priority='high',
                    )
            except Exception:
                pass

            try:
                from app.models.leave import LeaveModel
                adj_rows = LeaveModel.get_pending_adj_approvals(real_emp_id) or []
                if adj_rows:
                    role_badges.add('Reporting Officer')
                    add_item(
                        'leave_adj_approval', 'Leave & HR', 75, 'Leave Management',
                        'Leave Adjustment Requests',
                        'Pending leave adjustment approvals assigned to you',
                        len(adj_rows), '/leave/adj_approvals', icon='fa-calendar-alt', priority='normal',
                    )
            except Exception:
                pass

            # Annual Property Return Approval: ONLY returns explicitly sent to this officer (fk_EmpIDSendTo)
            if has_page('Annual Property Return Approval Form'):
                try:
                    apr_cnt = DB.fetch_scalar("""
                        SELECT COUNT(*) FROM Emp_AnnualProperty_return_Mst R
                        WHERE ISNULL(R.IsFinalApp, 'N') NOT IN ('Y', 'A', 'R')
                          AND R.fk_EmpIDSendTo = ?
                          AND ISNULL(R.Fk_empid, '') <> ?
                    """, [real_emp_id, real_emp_id]) or 0
                    add_item(
                        'apr_approval', 'Leave & HR', 63, 'Employee Portal',
                        'Annual Property Return Approvals',
                        'Submitted property returns specifically sent to you for approval',
                        apr_cnt, '/hrms/property_return_approval', icon='fa-home', priority='normal',
                    )
                except Exception:
                    pass

            # Non-Teaching ACP Pending Approval (exclude already finalized parent Mst)
            try:
                acp_cnt = DB.fetch_scalar("""
                    SELECT COUNT(*) FROM EMP_NonTeachingACPVerify_Approval A
                    INNER JOIN EMP_NonTeachingACPVerify_Mst M ON A.Fk_AcpVerId = M.Pk_AcpVerId
                    WHERE A.SendToEmpId = ?
                      AND UPPER(LTRIM(RTRIM(ISNULL(A.status, 'P')))) IN ('P', 'PENDING', '')
                      AND UPPER(LTRIM(RTRIM(ISNULL(M.status, 'P')))) NOT IN ('A', 'APPROVED', 'R', 'REJECTED')
                      AND ISNULL(M.IsFinalApp, 0) = 0
                """, [real_emp_id]) or 0
                add_item(
                    'acp_approval', 'Leave & HR', 63, 'Employee Portal',
                    'ACP Cases Pending Approval',
                    'Non-teaching ACP verification cases routed to you',
                    acp_cnt, '/hrms/acp_pending_approval', icon='fa-award', priority='normal',
                )
            except Exception:
                pass

            # Teacher Promotion Pending Approval
            try:
                tp_cnt = DB.fetch_scalar("""
                    SELECT COUNT(*) FROM sal_emp_teachersPromotion_Approval A
                    INNER JOIN sal_emp_TeachersPromotion_Details P ON A.fk_TPid = P.pk_TPid
                    WHERE A.fk_apprEmpID = ?
                      AND UPPER(LTRIM(RTRIM(ISNULL(A.status, 'P')))) IN ('P', 'PENDING', '')
                      AND UPPER(LTRIM(RTRIM(ISNULL(P.FinalApproved, 'P')))) NOT IN ('A', 'APPROVED', 'Y', 'R', 'REJECTED')
                """, [real_emp_id]) or 0
                add_item(
                    'teacher_promo_approval', 'Leave & HR', 63, 'Employee Portal',
                    'Teacher Promotion Approvals',
                    'CAS / Teacher promotion applications awaiting your approval',
                    tp_cnt, '/hrms/promotion_approval', icon='fa-level-up-alt', priority='normal',
                )
            except Exception:
                pass

            # Non-Teaching Promotion Approval (Estab Levels 1-7 & VC Levels 8-9)
            try:
                ntp_cnt = DB.fetch_scalar("""
                    SELECT COUNT(*) FROM sal_emp_NonteachersPromotion_Approval
                    WHERE fk_approvedBy = ? AND UPPER(LTRIM(RTRIM(ISNULL(status, 'P')))) IN ('P', 'PENDING', '')
                      AND ISNULL(Approval_Level, 1) <= 7
                """, [real_emp_id]) or 0
                if ntp_cnt > 0 and has_page('Non Teaching Employee Promotion Approval', 'Non Teaching Employee Promotion Verification', mod_id='72'):
                    add_item(
                        'nt_promo_approval', 'Leave & HR', 72, 'Establishment',
                        'Non-Teaching Promotion Approvals',
                        'Non-teaching promotion cases pending at your approval level',
                        ntp_cnt, '/establishment/non_teaching_promotion_approval', icon='fa-user-check', priority='normal',
                    )
                nt_vc_cnt = DB.fetch_scalar("""
                    SELECT COUNT(*) FROM sal_emp_NonteachersPromotion_Approval
                    WHERE fk_approvedBy = ? AND UPPER(LTRIM(RTRIM(ISNULL(status, 'P')))) IN ('P', 'PENDING', '')
                      AND ISNULL(Approval_Level, 0) >= 8
                """, [real_emp_id]) or 0
                if nt_vc_cnt > 0 and has_page('Non Teaching VC Promotion Approval', mod_id='72'):
                    add_item(
                        'nt_vc_promo_approval', 'Leave & HR', 72, 'Establishment',
                        'Non-Teaching VC Promotion Approval',
                        'Non-teaching promotion cases awaiting Vice Chancellor approval',
                        nt_vc_cnt, '/establishment/non_teaching_vc_promotion_approval', icon='fa-stamp', priority='high',
                    )
            except Exception:
                pass

            # Tax Declaration Approval (strictly pending assigned to this approver)
            if has_page('Tax Declaration Approval Form'):
                try:
                    tda_cnt = DB.fetch_scalar("""
                        SELECT COUNT(*) FROM SAL_EmployeeTaxDeclartionApprove
                        WHERE UPPER(LTRIM(RTRIM(ISNULL(status, 'P')))) IN ('P', 'PENDING', '')
                          AND fk_empid = ?
                    """, [real_emp_id]) or 0
                    add_item(
                        'tax_decl_approval', 'Leave & HR', 63, 'Employee Portal',
                        'Tax Declaration Approvals',
                        'Employee income tax declaration requests awaiting your approval',
                        tda_cnt, '/hrms/tax_declaration_approval', icon='fa-file-invoice-dollar', priority='normal',
                    )
                except Exception:
                    pass

        # ==================================================================
        # GROUP 2: SAR / ACR WORKFLOW (STRICTLY Status = 'Pending' ONLY —
        #          NEVER includes already-reviewed / forwarded Status = 'Success'!)
        # ==================================================================
        if real_emp_id:
            _sar_strict_pending = """
                ISNULL(T.fk_approverid, '') = ?
                AND ISNULL(S.FinalApproval, 0) = 0
                AND UPPER(LTRIM(RTRIM(ISNULL(T.Status, '')))) = 'PENDING'
                AND ISNULL(TRY_CONVERT(INT, T.fk_gradeid), 0) = 0
                AND NOT EXISTS (
                    SELECT 1 FROM SAR_Emp_Transaction_Details T2
                    WHERE T2.fk_sarid = T.fk_sarid
                      AND ISNULL(T2.fk_approverid, '') = ISNULL(T.fk_approverid, '')
                      AND UPPER(LTRIM(RTRIM(ISNULL(T2.Status, '')))) = 'SUCCESS'
                )
            """
            try:
                # Pending Teaching SARs strictly awaiting THIS officer's review
                sar_t_row = DB.fetch_one(f"""
                    SELECT COUNT(DISTINCT S.pk_sarid) AS cnt, MAX(S.fk_finid) AS latest_fin
                    FROM SAR_Emp_Transaction_Details T
                    INNER JOIN SAR_Employee_Mst S ON T.fk_sarid = S.pk_sarid
                    WHERE {_sar_strict_pending}
                      AND S.fk_categoryid = 1 AND S.IsSubmit = 'Y'
                """, [real_emp_id]) or {}
                sar_t = int(sar_t_row.get('cnt') or 0)
                if sar_t > 0:
                    role_badges.add('SAR Reviewer')
                    sar_url = '/hrms/sar/reviewed'
                    if sar_t_row.get('latest_fin'):
                        sar_url = _url_with_params(sar_url, {'fin_year': sar_t_row['latest_fin']})
                    add_item(
                        'sar_teaching_review', 'SAR / ACR', 63, 'Employee Portal (SAR)',
                        'SAR Pending Your Review (Teaching)',
                        'Faculty Self-Appraisal Reports currently awaiting your review (excludes already reviewed)',
                        sar_t, sar_url, icon='fa-clipboard-check', priority='high',
                    )

                # Pending Non-Teaching ACRs strictly awaiting THIS officer's review
                acr_nt_row = DB.fetch_one(f"""
                    SELECT COUNT(DISTINCT S.pk_sarid) AS cnt, MAX(S.fk_finid) AS latest_fin
                    FROM SAR_Emp_Transaction_Details T
                    INNER JOIN SAR_Employee_Mst S ON T.fk_sarid = S.pk_sarid
                    WHERE {_sar_strict_pending}
                      AND ISNULL(S.fk_categoryid, 1) <> 1
                      AND UPPER(ISNULL(S.classtype, '')) <> 'D'
                """, [real_emp_id]) or {}
                acr_nt = int(acr_nt_row.get('cnt') or 0)
                if acr_nt > 0:
                    role_badges.add('ACR Reviewer')
                    acr_url = '/hrms/sar/acr_form'
                    if acr_nt_row.get('latest_fin'):
                        acr_url = _url_with_params(acr_url, {'fin_year': acr_nt_row['latest_fin']})
                    add_item(
                        'acr_nonteaching_review', 'SAR / ACR', 63, 'Employee Portal (SAR)',
                        'ACR Pending Your Review (Non-Teaching)',
                        'Non-teaching ACRs currently awaiting your assessment (excludes already reviewed)',
                        acr_nt, acr_url, icon='fa-file-signature', priority='normal',
                    )

                # Pending Class-D ACRs strictly awaiting THIS officer's review
                acr_d_row = DB.fetch_one(f"""
                    SELECT COUNT(DISTINCT S.pk_sarid) AS cnt, MAX(S.fk_finid) AS latest_fin
                    FROM SAR_Emp_Transaction_Details T
                    INNER JOIN SAR_Employee_Mst S ON T.fk_sarid = S.pk_sarid
                    WHERE {_sar_strict_pending}
                      AND ISNULL(S.fk_categoryid, 1) <> 1
                      AND UPPER(ISNULL(S.classtype, '')) = 'D'
                """, [real_emp_id]) or {}
                acr_d = int(acr_d_row.get('cnt') or 0)
                if acr_d > 0:
                    role_badges.add('ACR Reviewer')
                    acrd_url = '/hrms/sar/acr_classd'
                    if acr_d_row.get('latest_fin'):
                        acrd_url = _url_with_params(acrd_url, {'fin_year': acr_d_row['latest_fin']})
                    add_item(
                        'acr_classd_review', 'SAR / ACR', 63, 'Employee Portal (SAR)',
                        'ACR Pending Your Review (Class-D)',
                        'Class-D staff ACRs currently awaiting your review (excludes already reviewed)',
                        acr_d, acrd_url, icon='fa-id-badge', priority='normal',
                    )
            except Exception:
                pass

        # ==================================================================
        # GROUP 3: ADMISSION & ACADEMICS APPROVALS (WITH COURSE DRILL-DOWN)
        # ==================================================================
        if has_mod('55'):
            # 3a. Advisory Committee — HOD Approval (exclude already Dean/PGS approved!)
            if has_page('HOD Approval', 'HOD Approval (Advisory)', mod_id='55'):
                try:
                    if not is_super and hod_branch_ids:
                        ph = ",".join(["?"] * len(hod_branch_ids))
                        adv_hod = DB.fetch_scalar(f"""
                            SELECT COUNT(*) FROM SMS_Advisory_Committee_Mst M
                            INNER JOIN SMS_Student_Mst S ON M.fk_stid = S.pk_sid
                            WHERE ISNULL(M.hod_approval, 'N') IN ('N', 'P', '')
                              AND ISNULL(M.college_deanapproval, 'N') NOT IN ('A', 'R')
                              AND ISNULL(M.approvalstatus, 'N') NOT IN ('A', 'R')
                              AND ISNULL(S.IsRegCancel, 0) = 0 AND ISNULL(S.isdgcompleted, 0) = 0
                              AND S.fk_branchid IN ({ph})
                        """, hod_branch_ids) or 0
                    elif is_super or not real_emp_id:
                        adv_hod = DB.fetch_scalar("""
                            SELECT COUNT(*) FROM SMS_Advisory_Committee_Mst M
                            INNER JOIN SMS_Student_Mst S ON M.fk_stid = S.pk_sid
                            WHERE ISNULL(M.hod_approval, 'N') IN ('N', 'P', '')
                              AND ISNULL(M.college_deanapproval, 'N') NOT IN ('A', 'R')
                              AND ISNULL(M.approvalstatus, 'N') NOT IN ('A', 'R')
                              AND ISNULL(S.IsRegCancel, 0) = 0 AND ISNULL(S.isdgcompleted, 0) = 0
                        """) or 0
                    else:
                        adv_hod = 0
                    if adv_hod > 0:
                        role_badges.add('HOD')
                        add_item(
                            'advisory_hod', 'Academics & Exam', 55, 'Admission & Academics',
                            'Advisory Committee — HOD Approval',
                            'PG/PhD student advisory committees awaiting HOD sanction',
                            adv_hod, '/academics/hod_approval_advisory', icon='fa-users-cog', priority='high',
                        )
                except Exception:
                    pass

            # 3b. Advisory Committee — College Dean Approval (exclude already PGS finalized!)
            if has_page('College Dean Approval', 'College Dean Approval (Advisory)', mod_id='55'):
                try:
                    if not is_super and dean_college_ids:
                        ph = ",".join(["?"] * len(dean_college_ids))
                        adv_dean = DB.fetch_scalar(f"""
                            SELECT COUNT(*) FROM SMS_Advisory_Committee_Mst M
                            INNER JOIN SMS_Student_Mst S ON M.fk_stid = S.pk_sid
                            WHERE M.hod_approval = 'A'
                              AND ISNULL(M.college_deanapproval, 'N') IN ('N', 'P', '')
                              AND ISNULL(M.approvalstatus, 'N') NOT IN ('A', 'R')
                              AND ISNULL(S.IsRegCancel, 0) = 0 AND ISNULL(S.isdgcompleted, 0) = 0
                              AND S.fk_collegeid IN ({ph})
                        """, dean_college_ids) or 0
                    else:
                        adv_dean = DB.fetch_scalar("""
                            SELECT COUNT(*) FROM SMS_Advisory_Committee_Mst M
                            INNER JOIN SMS_Student_Mst S ON M.fk_stid = S.pk_sid
                            WHERE M.hod_approval = 'A'
                              AND ISNULL(M.college_deanapproval, 'N') IN ('N', 'P', '')
                              AND ISNULL(M.approvalstatus, 'N') NOT IN ('A', 'R')
                              AND ISNULL(S.IsRegCancel, 0) = 0 AND ISNULL(S.isdgcompleted, 0) = 0
                        """) or 0
                    if adv_dean > 0:
                        role_badges.add('College Dean')
                        add_item(
                            'advisory_dean', 'Academics & Exam', 55, 'Admission & Academics',
                            'Advisory Committee — College Dean Approval',
                            'HOD-approved advisory committees awaiting College Dean approval',
                            adv_dean, '/academics/college_dean_approval_advisory', icon='fa-university', priority='high',
                        )
                except Exception:
                    pass

            # 3c. Advisory Committee — Dean PGS Approval
            if has_page('Dean PGS approval (advisory committee)', 'Dean PGS Approval', 'Dean PGS Approval (Advisory)', mod_id='55'):
                try:
                    adv_pgs = DB.fetch_scalar("""
                        SELECT COUNT(*) FROM SMS_Advisory_Committee_Mst M
                        INNER JOIN SMS_Student_Mst S ON M.fk_stid = S.pk_sid
                        WHERE M.hod_approval = 'A' AND M.college_deanapproval = 'A'
                          AND ISNULL(M.approvalstatus, 'N') IN ('N', 'P', '')
                          AND ISNULL(S.IsRegCancel, 0) = 0 AND ISNULL(S.isdgcompleted, 0) = 0
                    """) or 0
                    if adv_pgs > 0:
                        role_badges.add('Dean PGS')
                        add_item(
                            'advisory_dean_pgs', 'Academics & Exam', 55, 'Admission & Academics',
                            'Advisory Committee — Dean PGS Approval',
                            'College Dean-approved advisory committees awaiting Dean PGS approval',
                            adv_pgs, '/academics/dean_pgs_approval_advisory', icon='fa-graduation-cap', priority='high',
                        )
                except Exception:
                    pass

            # 3d. Course Addition / Withdrawal Approval (Major Advisor & Teacher — course drill-down)
            if curr_ses and real_emp_id and has_page('Addition/withdrawal Approval by Major Advisor', mod_id='55'):
                try:
                    caw_adv = DB.fetch_scalar("""
                        SELECT COUNT(DISTINCT C.fk_courseid)
                        FROM SMS_CourseAdditionWithdrawal_Mst C
                        WHERE C.fk_sessionid = ?
                          AND C.Teach_approv = 'A'
                          AND ISNULL(C.dean_approv, '') NOT IN ('A', 'R')
                          AND (
                              EXISTS (
                                  SELECT 1 FROM SMS_Advisory_Committee_Mst AM
                                  INNER JOIN SMS_Advisory_Committee_Dtl AD ON AM.pk_adcid = AD.fk_adcid
                                  WHERE AM.fk_stid = C.fk_Stid AND AD.fk_empid = ? AND AD.fk_statusid = 1
                              )
                              OR EXISTS (
                                  SELECT 1 FROM sms_AdvisoryStudentApproval ASA
                                  WHERE ASA.fk_sturegid = C.fk_Stid AND ASA.fk_empid = ? AND ASA.fk_stid = 1
                              )
                          )
                    """, [curr_ses, real_emp_id, real_emp_id]) or 0
                    add_item(
                        'course_add_withdraw_advisor', 'Academics & Exam', 55, 'Admission & Academics',
                        'Course Add/Drop — Major Advisor Approval',
                        'Click to view pending courses & open pre-filled approval form',
                        caw_adv, _url_with_params('/academics/add_with_approval_major_advisor', {'session_id': curr_ses}),
                        icon='fa-exchange-alt', priority='normal', has_drilldown=True, unit_label='course(s)',
                    )
                except Exception:
                    pass

            if curr_ses and real_emp_id and has_page('Addition/withdrawal Approval by Teacher', mod_id='55'):
                try:
                    caw_t = DB.fetch_scalar("""
                        SELECT COUNT(DISTINCT C.fk_courseid)
                        FROM SMS_CourseAdditionWithdrawal_Mst C
                        WHERE C.fk_sessionid = ?
                          AND ISNULL(C.Teach_approv, '') IN ('', 'P', 'N')
                          AND ISNULL(C.dean_approv, '') NOT IN ('A', 'R')
                          AND EXISTS (
                              SELECT 1 FROM SMS_TCourseAlloc_Mst TM
                              INNER JOIN SMS_TCourseAlloc_Dtl TD ON TM.pk_tcourseallocid = TD.fk_tcourseallocid
                              WHERE TM.fk_sessionid = C.fk_sessionid AND TM.fk_employeeid = ? AND TD.fk_courseid = C.fk_courseid
                                AND ISNULL(TD.Isactive, 1) = 1
                          )
                    """, [curr_ses, real_emp_id]) or 0
                    add_item(
                        'course_add_withdraw_teacher', 'Academics & Exam', 55, 'Admission & Academics',
                        'Course Add/Drop — Teacher Approval',
                        'Click to view pending courses & open pre-filled approval form',
                        caw_t, _url_with_params('/academics/add_with_approval_teacher', {'session_id': curr_ses}),
                        icon='fa-exchange-alt', priority='normal', has_drilldown=True, unit_label='course(s)',
                    )
                except Exception:
                    pass

            # 3e. I-Grade Approval (Exact 2 real HAU workflow stages: Teacher -> Dean PGS; strictly app_type = 'I')
            if curr_ses and real_emp_id and has_page('I-Grade Approval by Teacher', mod_id='55'):
                try:
                    ig_t = DB.fetch_scalar("""
                        SELECT COUNT(DISTINCT I.fk_courseid)
                        FROM SMS_Igrade_Mst I
                        WHERE I.fk_sessionid = ?
                          AND LTRIM(RTRIM(ISNULL(I.app_type, 'I'))) = 'I'
                          AND ISNULL(I.Teach_approv, '') IN ('', 'P', 'N')
                          AND ISNULL(I.dean_approv, '') NOT IN ('A', 'R')
                          AND EXISTS (
                              SELECT 1 FROM SMS_TCourseAlloc_Mst TM
                              INNER JOIN SMS_TCourseAlloc_Dtl TD ON TM.pk_tcourseallocid = TD.fk_tcourseallocid
                              WHERE TM.fk_sessionid = I.fk_sessionid AND TM.fk_employeeid = ? AND TD.fk_courseid = I.fk_courseid
                                AND ISNULL(TD.Isactive, 1) = 1
                          )
                    """, [curr_ses, real_emp_id]) or 0
                    add_item(
                        'igrade_teacher', 'Academics & Exam', 55, 'Admission & Academics',
                        'I-Grade Approval — Course Teacher',
                        'Click to view courses with pending I-Grade requests',
                        ig_t, _url_with_params('/academics/igrade_approval_teacher', {'session_id': curr_ses}),
                        icon='fa-exclamation-circle', priority='normal', has_drilldown=True, unit_label='course(s)',
                    )
                except Exception:
                    pass

            if curr_ses and (is_super or has_page('I-Grade Approval By Dean Pgs', 'I-Grade Approval by Dean PGS', 'Igrade Approval by Dean PGS', mod_id='55')):
                try:
                    ig_d = DB.fetch_scalar("""
                        SELECT COUNT(DISTINCT I.fk_courseid)
                        FROM SMS_Igrade_Mst I
                        WHERE I.fk_sessionid = ?
                          AND LTRIM(RTRIM(ISNULL(I.app_type, 'I'))) = 'I'
                          AND I.Teach_approv = 'A'
                          AND ISNULL(I.dean_approv, '') IN ('', 'P', 'N')
                    """, [curr_ses]) or 0
                    if ig_d > 0:
                        role_badges.add('Dean PGS')
                        add_item(
                            'igrade_dean_pgs', 'Academics & Exam', 55, 'Admission & Academics',
                            'I-Grade Approval — Dean PGS',
                            'Teacher-approved I-Grade requests awaiting Dean PGS sanction',
                            ig_d, _url_with_params('/academics/igrade_approval_dean_pgs', {'session_id': curr_ses}),
                            icon='fa-exclamation-circle', priority='normal', has_drilldown=True, unit_label='course(s)',
                        )
                except Exception:
                    pass

            # 3f. Course Allocation Approval — By Teacher (exact courses taught by THIS teacher!)
            if curr_ses and real_emp_id and has_page('Course Allocation Approval For UG/PG[By Teacher]', mod_id='55'):
                try:
                    tca_cnt = DB.fetch_scalar("""
                        SELECT COUNT(*) FROM (
                            SELECT DISTINCT S.fk_collegeid, SCA.fk_dgacasessionid, S.fk_degreeid,
                                            DC.fk_semesterid, SCA.fk_exconfigid, SCA.fk_courseid
                            FROM SMS_StuCourseAllocation SCA
                            INNER JOIN SMS_Student_Mst S ON SCA.fk_sturegid = S.pk_sid
                            INNER JOIN SMS_Course_Mst C ON SCA.fk_courseid = C.pk_courseid
                            LEFT JOIN SMS_DegreeCycle_Mst DC ON SCA.fk_degreecycleid = DC.pk_degreecycleid
                            LEFT JOIN SMS_StuCourseAllocation_Approval_staffwise APP
                              ON SCA.fk_sturegid = APP.fk_sturegid AND SCA.fk_courseid = APP.fk_courseid AND SCA.fk_exconfigid = APP.fk_exconfigid
                            WHERE SCA.fk_dgacasessionid = ?
                              AND ISNULL(S.IsRegCancel, 0) = 0
                              AND ISNULL(APP.Teacher_AprrovalStatus, 0) = 0
                              AND EXISTS (
                                  SELECT 1 FROM SMS_TCourseAlloc_Mst TM
                                  INNER JOIN SMS_TCourseAlloc_Dtl TD ON TM.pk_tcourseallocid = TD.fk_tcourseallocid
                                  WHERE TM.fk_employeeid = ? AND TM.fk_exconfigid = SCA.fk_exconfigid AND TD.fk_courseid = SCA.fk_courseid
                              )
                              AND (
                                  NOT (ISNULL(C.IsResearch, 0) = 1 OR C.coursecode LIKE '%599%' OR C.coursecode LIKE '%699%')
                                  OR EXISTS (
                                      SELECT 1 FROM SMS_Advisory_Committee_Mst AM
                                      INNER JOIN SMS_Advisory_Committee_Dtl AD ON AM.pk_adcid = AD.fk_adcid
                                      WHERE AM.fk_stid = S.pk_sid AND AD.fk_empid = ? AND AD.fk_statusid = 1
                                  )
                                  OR EXISTS (
                                      SELECT 1 FROM sms_AdvisoryStudentApproval ASA
                                      WHERE ASA.fk_sturegid = S.pk_sid AND ASA.fk_empid = ? AND ASA.fk_stid = 1
                                  )
                              )
                        ) X
                    """, [curr_ses, real_emp_id, real_emp_id, real_emp_id]) or 0
                    add_item(
                        'course_alloc_teacher', 'Academics & Exam', 55, 'Admission & Academics',
                        'Course Allocation Approval (By Teacher)',
                        'Click to view pending courses & open pre-filled approval form',
                        tca_cnt, '/academics/course_allocation_approval',
                        icon='fa-book-reader', priority='high', has_drilldown=True, unit_label='course(s)',
                    )
                except Exception:
                    pass

            # 3g. Course Allocation Approval — By Advisor (ONLY students advised by THIS officer!)
            if curr_ses and real_emp_id and has_page('Course Allocation Approval For UG/PG[By Advisor]', mod_id='55'):
                try:
                    adv_c_cnt = DB.fetch_scalar("""
                        SELECT COUNT(*) FROM (
                            SELECT DISTINCT S.fk_collegeid, SCA.fk_dgacasessionid, S.fk_degreeid,
                                            DC.fk_semesterid, SCA.fk_exconfigid
                            FROM SMS_StuCourseAllocation SCA
                            INNER JOIN SMS_Student_Mst S ON SCA.fk_sturegid = S.pk_sid
                            LEFT JOIN SMS_DegreeCycle_Mst DC ON SCA.fk_degreecycleid = DC.pk_degreecycleid
                            LEFT JOIN SMS_StuCourseAllocation_Approval_staffwise APP
                              ON SCA.fk_sturegid = APP.fk_sturegid AND SCA.fk_courseid = APP.fk_courseid AND SCA.fk_exconfigid = APP.fk_exconfigid
                            WHERE SCA.fk_dgacasessionid = ?
                              AND ISNULL(S.IsRegCancel, 0) = 0
                              AND ISNULL(APP.Adv_AprrovalStatus, 0) = 0
                              AND (
                                  EXISTS (SELECT 1 FROM sms_AdvisoryStudentApproval ASA WHERE ASA.fk_sturegid = S.pk_sid AND ASA.fk_empid = ? AND ASA.fk_stid = 1)
                                  OR EXISTS (
                                      SELECT 1 FROM SMS_Advisory_Committee_Dtl ACD
                                      INNER JOIN SMS_Advisory_Committee_Mst ACM ON ACD.fk_adcid = ACM.pk_adcid
                                      WHERE ACM.fk_stid = S.pk_sid AND ACD.fk_empid = ? AND ACD.fk_statusid = 1
                                  )
                              )
                        ) X
                    """, [curr_ses, real_emp_id, real_emp_id]) or 0
                    add_item(
                        'clr_advisor', 'Academics & Exam', 55, 'Admission & Academics',
                        'Course Registration — Advisor Approval',
                        'Click to view pending batches & open pre-filled approval form',
                        adv_c_cnt, '/academics/student_course_approval_advisor',
                        icon='fa-user-tie', priority='high', has_drilldown=True, unit_label='batch(es)',
                    )
                except Exception:
                    pass

            # 3h. Staffwise Semester Course Registration Clearances (exact UM_WebPage_Mst captions + drill-down!)
            clearance_specs = [
                ('clr_library', ('Course Allocation Approval For UG/PG[By Library]',), 'Lib_AprrovalStatus',
                 '/academics/student_course_approval_library', 'Course Clearance — Library Approval', False, False),
                ('clr_dsw', ('Course Allocation Approval For UG/PG[By DSW]',), 'DSW_AprrovalStatus',
                 '/academics/student_course_approval_dsw', 'Course Clearance — DSW Approval', False, False),
                ('clr_fee', ('Course Allocation Fee Approval For UG/PG',), 'fee_AprrovalStatus',
                 '/academics/student_course_approval_fee', 'Course Clearance — Fee / Accounts Approval', False, False),
                ('clr_dean', ('Course Allocation Approval For UG/PG [By Dean]', 'Course Allocation Approval For UG/PG  [By Dean]'), 'Dean_AprrovalStatus',
                 '/academics/student_course_approval_dean', 'Course Registration — College Dean Approval', True, False),
                ('clr_deanpgs', ('Course Allocation Approval For PG [By DeanPGS]',), 'Deanpgs_AprrovalStatus',
                 '/academics/student_course_approval_deanpgs', 'Course Registration — Dean PGS Approval', False, True),
                ('clr_registrar', ('Course Allocation Approval For UG/PG [By Registrar]', 'Course Allocation Approval  For UG/PG [By Registrar]'), 'Registrar_AprrovalStatus',
                 '/academics/student_course_approval_registrar', 'Course Registration — Registrar Approval', False, False),
            ]
            if curr_ses:
                for ck, caps, col, curl, ctitle, scope_college, pg_only in clearance_specs:
                    if has_page(*caps, mod_id='55'):
                        try:
                            extra_sql = ""
                            q_params = [curr_ses]
                            if scope_college and not is_super and dean_college_ids:
                                ph = ",".join(["?"] * len(dean_college_ids))
                                extra_sql += f" AND S.fk_collegeid IN ({ph})"
                                q_params.extend(dean_college_ids)
                            if pg_only:
                                extra_sql += " AND ISNULL(DG.fk_degreetypeid, 0) <> 3"
                            cnt = DB.fetch_scalar(f"""
                                SELECT COUNT(*) FROM (
                                    SELECT DISTINCT S.fk_collegeid, A.fk_dgacasessionid, S.fk_degreeid,
                                                    DC.fk_semesterid, A.fk_exconfigid
                                    FROM SMS_StuCourseAllocation_Approval_staffwise A
                                    INNER JOIN SMS_Student_Mst S ON A.fk_sturegid = S.pk_sid
                                    INNER JOIN SMS_Degree_Mst DG ON S.fk_degreeid = DG.pk_degreeid
                                    LEFT JOIN SMS_DegreeCycle_Mst DC ON A.fk_degreecycleid = DC.pk_degreecycleid
                                    WHERE A.fk_dgacasessionid = ?
                                      AND ISNULL(S.IsRegCancel, 0) = 0
                                      AND ISNULL(A.[{col}], 0) = 0
                                      {extra_sql}
                                ) X
                            """, q_params) or 0
                            add_item(
                                ck, 'Academics & Exam', 55, 'Admission & Academics', ctitle,
                                'Click to view pending degree/semester batches & open pre-filled form',
                                cnt, curl, icon='fa-check-double', priority='normal',
                                has_drilldown=True, unit_label='batch(es)',
                            )
                        except Exception:
                            pass

        # ==================================================================
        # GROUP 4: EXAMINATION & RESULTS MARKS APPROVAL (EXACT ROUTE MATCH + COURSE DRILL-DOWN!)
        # ==================================================================
        if has_mod('56') and recent_ses_ids:
            ses_ph = ",".join(["?"] * len(recent_ses_ids))

            # 4a. HOD Marks Approval (exact match with hod_marks_approval.py!)
            if has_page('HOD Marks Approval', 'Marks Approval By HOD', 'Marks Approval by HOD', mod_id='56'):
                try:
                    dept_sql, dept_params = PendingApprovalsModel._hod_marks_dept_sql(ctx)
                    if dept_sql is not None:
                        hm_cnt = DB.fetch_scalar(f"""
                            SELECT COUNT(*) FROM (
                                SELECT DISTINCT A.fk_dgacasessionid, S.fk_collegeid, DC.fk_degreeid,
                                                DC.fk_semesterid, A.fk_courseid, A.fk_exconfigid
                                FROM SMS_StuCourseAllocation A
                                INNER JOIN SMS_Course_Mst C ON A.fk_courseid = C.pk_courseid
                                INNER JOIN SMS_DegreeCycle_Mst DC ON A.fk_degreecycleid = DC.pk_degreecycleid
                                INNER JOIN SMS_Student_Mst S ON A.fk_sturegid = S.pk_sid
                                INNER JOIN SMS_StuExamMarks_Dtl D ON A.Pk_stucourseallocid = D.fk_stucourseallocid
                                INNER JOIN SMS_DgExam_Mst M ON D.fk_dgexammapid = M.pk_dgexammapid
                                INNER JOIN SMS_Exam_Mst E ON M.fk_examid = E.pk_examid
                                WHERE A.fk_dgacasessionid IN ({ses_ph})
                                  AND ISNULL(S.IsRegCancel, 0) = 0
                                  AND ISNULL(D.islocked, 0) = 1
                                  AND ISNULL(E.isinternal, 0) = 1
                                  AND (ISNULL(D.IsApprovedByHOD, 0) = 0 OR ISNULL(D.islockedbyHOD, 0) = 0)
                                  {dept_sql}
                            ) X
                        """, recent_ses_ids + dept_params) or 0
                        if hm_cnt > 0:
                            role_badges.add('HOD')
                            add_item(
                                'exam_hod_marks', 'Academics & Exam', 56, 'Examination & Results',
                                'HOD Marks Approval (Courses)',
                                'Click to view pending courses & open pre-filled HOD Marks Approval form',
                                hm_cnt, '/examination/hod_marks_approval',
                                icon='fa-marker', priority='high', has_drilldown=True, unit_label='course(s)',
                            )
                except Exception:
                    pass

            # 4b. Dean PGS Marks Approval (exact match with deanpgs_marks_approval.py: non-UG fk_degreetypeid <> 3!)
            if has_page('DeanPGS Marks Approval', 'Dean PGS Marks Approval', 'DeanPGS Approval', 'Marks Approval by Dean PGS', mod_id='56'):
                try:
                    dp_cnt = DB.fetch_scalar(f"""
                        SELECT COUNT(*) FROM (
                            SELECT DISTINCT A.fk_dgacasessionid, S.fk_collegeid, DC.fk_degreeid,
                                            DC.fk_semesterid, A.fk_courseid, A.fk_exconfigid
                            FROM SMS_StuCourseAllocation A
                            INNER JOIN SMS_DegreeCycle_Mst DC ON A.fk_degreecycleid = DC.pk_degreecycleid
                            INNER JOIN SMS_Student_Mst S ON A.fk_sturegid = S.pk_sid
                            INNER JOIN SMS_Degree_Mst DG ON DC.fk_degreeid = DG.pk_degreeid
                            INNER JOIN SMS_StuExamMarks_Dtl D ON A.Pk_stucourseallocid = D.fk_stucourseallocid
                            INNER JOIN SMS_DgExam_Mst M ON D.fk_dgexammapid = M.pk_dgexammapid
                            INNER JOIN SMS_Exam_Mst E ON M.fk_examid = E.pk_examid
                            WHERE A.fk_dgacasessionid IN ({ses_ph})
                              AND ISNULL(S.IsRegCancel, 0) = 0
                              AND ISNULL(D.islocked, 0) = 1
                              AND ISNULL(E.isinternal, 0) = 1
                              AND (ISNULL(D.islockedbyHOD, 0) = 1 OR ISNULL(D.IsApprovedByHOD, 0) = 1)
                              AND ISNULL(D.IsApprovedByDeanPGS, 0) = 0
                              AND ISNULL(DG.fk_degreetypeid, 0) <> 3
                              AND ISNULL(A.IsSummer, 0) = 0 AND ISNULL(A.IsSupplementary, 0) = 0
                        ) X
                    """, recent_ses_ids) or 0
                    if dp_cnt > 0:
                        role_badges.add('Dean PGS')
                        add_item(
                            'exam_deanpgs_marks', 'Academics & Exam', 56, 'Examination & Results',
                            'Dean PGS Marks Approval (PG/PhD Courses)',
                            'Click to view pending PG/PhD courses & open pre-filled approval form',
                            dp_cnt, '/examination/deanpgs_marks_approval',
                            icon='fa-user-graduate', priority='high', has_drilldown=True, unit_label='course(s)',
                        )
                except Exception:
                    pass

            # 4c. COE Marks Approval (exact match with coe_marks_approval.py!)
            if has_page('COE Marks Approval', 'COE Approval', 'Marks Approval by COE', mod_id='56'):
                try:
                    coe_cnt = DB.fetch_scalar(f"""
                        SELECT COUNT(*) FROM (
                            SELECT DISTINCT A.fk_dgacasessionid, S.fk_collegeid, DC.fk_degreeid,
                                            DC.fk_semesterid, A.fk_courseid, ISNULL(E.isinternal, 0) AS is_int
                            FROM SMS_StuCourseAllocation A
                            INNER JOIN SMS_Course_Mst C ON A.fk_courseid = C.pk_courseid
                            INNER JOIN SMS_DegreeCycle_Mst DC ON A.fk_degreecycleid = DC.pk_degreecycleid
                            INNER JOIN SMS_Student_Mst S ON A.fk_sturegid = S.pk_sid
                            INNER JOIN SMS_Degree_Mst DG ON DC.fk_degreeid = DG.pk_degreeid
                            INNER JOIN SMS_StuExamMarks_Dtl D ON A.Pk_stucourseallocid = D.fk_stucourseallocid
                            INNER JOIN SMS_DgExam_Mst M ON D.fk_dgexammapid = M.pk_dgexammapid
                            INNER JOIN SMS_Exam_Mst E ON M.fk_examid = E.pk_examid
                            WHERE A.fk_dgacasessionid IN ({ses_ph})
                              AND ISNULL(S.IsRegCancel, 0) = 0
                              AND ISNULL(C.isNC, 0) = 0
                              AND ISNULL(D.islocked, 0) = 1
                              AND ISNULL(D.IsApprovedByCOE, 0) = 0
                              AND ISNULL(D.IsApprovedByRegistrar, 0) = 0
                              AND (DG.fk_degreetypeid = 3 OR DG.degreename LIKE '%MBA%')
                              AND (ISNULL(E.isinternal, 0) = 0 OR ISNULL(D.islockedbyHOD, 0) = 1 OR ISNULL(D.IsApprovedByHOD, 0) = 1)
                        ) X
                    """, recent_ses_ids) or 0
                    if coe_cnt > 0:
                        role_badges.add('COE')
                        add_item(
                            'exam_coe_marks', 'Academics & Exam', 56, 'Examination & Results',
                            'COE Marks Approval (Courses)',
                            'Click to view pending courses & open pre-filled COE Marks Approval form',
                            coe_cnt, '/examination/coe_marks_approval',
                            icon='fa-stamp', priority='high', has_drilldown=True, unit_label='course(s)',
                        )
                except Exception:
                    pass

            # 4d. Registrar Final Marks Approval (exact match with registrar_marks_approval.py!)
            if has_page('Registrar Approval', 'Marks Approval by Registrar', mod_id='56'):
                try:
                    reg_cnt = DB.fetch_scalar(f"""
                        SELECT COUNT(*) FROM (
                            SELECT DISTINCT A.fk_dgacasessionid, S.fk_collegeid, DC.fk_degreeid,
                                            DC.fk_semesterid, A.fk_courseid, A.fk_exconfigid
                            FROM SMS_StuCourseAllocation A
                            INNER JOIN SMS_DegreeCycle_Mst DC ON A.fk_degreecycleid = DC.pk_degreecycleid
                            INNER JOIN SMS_Degree_Mst DG ON DC.fk_degreeid = DG.pk_degreeid
                            INNER JOIN SMS_Student_Mst S ON A.fk_sturegid = S.pk_sid
                            INNER JOIN SMS_StuExamMarks_Dtl D ON A.Pk_stucourseallocid = D.fk_stucourseallocid
                            INNER JOIN SMS_DgExam_Mst M ON D.fk_dgexammapid = M.pk_dgexammapid
                            INNER JOIN SMS_Exam_Mst E ON M.fk_examid = E.pk_examid
                            WHERE A.fk_dgacasessionid IN ({ses_ph})
                              AND ISNULL(S.IsRegCancel, 0) = 0
                              AND ISNULL(DG.fk_degreetypeid, 0) = 3
                              AND ISNULL(D.IsApprovedByCOE, 0) = 1
                              AND ISNULL(D.IsApprovedByRegistrar, 0) = 0
                              AND ISNULL(E.isinternal, 0) = 1
                        ) X
                    """, recent_ses_ids) or 0
                    if reg_cnt > 0:
                        role_badges.add('Registrar')
                        add_item(
                            'exam_registrar_marks', 'Academics & Exam', 56, 'Examination & Results',
                            'Registrar Final Marks Approval (Courses)',
                            'Click to view pending courses & open pre-filled Registrar Marks Sheet',
                            reg_cnt, '/examination/registrar_approval',
                            icon='fa-certificate', priority='high', has_drilldown=True, unit_label='course(s)',
                        )
                except Exception:
                    pass

        # ==================================================================
        # GROUP 5: FINANCE & BILL TRACKING APPROVALS (Bills / Auditors / PayCell / Tours)
        # ==================================================================
        if has_mod('82'):
            try:
                from app.models.bill_tracking import BillTrackingModel
                fy_bt = BillTrackingModel.get_active_fin_year(uid)
                fin_bt = fy_bt.get('id') if isinstance(fy_bt, dict) else ''
                def_ddo = BillTrackingModel.get_user_default_ddo(uid)

                bt_stages = [
                    ('bills', 'Approval Bills', 'Bill Approval Queue', 'Submitted bills awaiting department / DDO approval', 'fa-file-invoice'),
                    ('internal', 'Approve Internal Auditor', 'Internal Auditor Bill Queue', 'Bills awaiting Internal Audit verification', 'fa-search-dollar'),
                    ('rsa', 'Approve RSA/JD Auditor', 'RSA / JD Auditor Bill Queue', 'Bills awaiting Resident / Joint Director Audit approval', 'fa-balance-scale'),
                    ('external', 'Approve External Auditor', 'External Auditor Bill Queue', 'Bills awaiting External Audit verification', 'fa-user-shield'),
                    ('paycell', 'Pay Cell Approval', 'Pay Cell Final Bill Approval', 'Audited bills awaiting Pay Cell payment approval', 'fa-money-check-alt'),
                ]
                for stg, cap, title, sub, ico in bt_stages:
                    if has_page(cap, mod_id='82'):
                        try:
                            _, b_tot = BillTrackingModel.get_approval_bills_paginated(
                                {'fin_id': fin_bt, 'ddo_id': '' if is_super else def_ddo, 'status': 'P'},
                                stage=stg, page=1, per_page=1, user_id=uid, is_admin=is_super,
                            )
                            if b_tot > 0:
                                if stg != 'bills':
                                    role_badges.add('Auditor / Accounts')
                                add_item(
                                    f'bt_{stg}', 'Finance & Bills', 82, 'Bill Tracking',
                                    title, sub, b_tot, f'/bill_tracking/approval/{stg}', icon=ico, priority='high',
                                )
                        except Exception:
                            pass

                tour_stages = [
                    ('approve_vc', ('Approve Tour Program (VC)', 'VC Tour Approval'), 'Tour Programs — VC Approval'),
                    ('approve_hod', ('Approve Tour Program', 'Approve TTP/RTP'), 'Tour Programs — Officer Approval'),
                ]
                for tstg, tcaps, ttitle in tour_stages:
                    if has_page(*tcaps, mod_id='82'):
                        try:
                            _, t_tot = BillTrackingModel.get_tour_approval_rows({'status': 'P'}, stage=tstg, page=1, per_page=1)
                            add_item(
                                f'bt_tour_{tstg}', 'Finance & Bills', 82, 'Bill Tracking',
                                ttitle, 'Pending tour / travel program requests awaiting sanction',
                                t_tot, f'/bill_tracking/tour/{tstg}', icon='fa-route', priority='normal',
                            )
                        except Exception:
                            pass
            except Exception:
                pass

        # ==================================================================
        # GROUP 6: RTI & FEE MANAGEMENT APPROVALS
        # ==================================================================
        if has_mod('85') and has_page('RTI Application', 'RTI Disposal', 'SPIO Entry', 'RTI Detail Entry', mod_id='85'):
            try:
                rti_cnt = DB.fetch_scalar("""
                    SELECT COUNT(*) FROM RTI_ApplicationInfo_Mst
                    WHERE ResponseDate IS NULL
                """) or 0
                add_item(
                    'rti_pending', 'Governance & Fee', 85, 'RTI',
                    'RTI Applications Pending Disposal',
                    'Active RTI requests awaiting response / disposal',
                    rti_cnt, '/rti/', icon='fa-gavel', priority='normal',
                )
            except Exception:
                pass

        if has_mod('64') and has_page('Cancel/Refund Approval', 'Fee Cancel/Refund Approval', mod_id='64'):
            try:
                fee_ref = DB.fetch_scalar("""
                    SELECT COUNT(*) FROM SMS_Fee_Refund_Mst
                    WHERE UPPER(LTRIM(RTRIM(ISNULL(Status, 'P')))) IN ('P', 'PENDING', '')
                """) or 0
                add_item(
                    'fee_refund', 'Governance & Fee', 64, 'Fee Management',
                    'Fee Cancel / Refund Approvals',
                    'Student fee cancellation / refund requests pending sanction',
                    fee_ref, '/fee/cancel_refund_approval', icon='fa-rupee-sign', priority='normal',
                )
            except Exception:
                pass

        items.sort(key=lambda x: (0 if x['priority'] == 'high' else 1, -x['count'], x['title']))
        total_pending = sum(i['count'] for i in items)
        payload = {
            'total_pending': total_pending,
            'categories_count': len(items),
            'role_badges': sorted(role_badges),
            'items': items,
            'generated_at': datetime.now().strftime('%d/%m/%Y %I:%M %p'),
        }
        data_cache.set(cache_key, payload, ttl=30)
        return payload

    # ======================================================================
    # COURSE / BATCH DRILL-DOWN ENGINE (Returns exact pending courses with
    # pre-filled one-click approval form links!)
    # ======================================================================
    @staticmethod
    def get_queue_details(queue_key, user_id, emp_id=None, loc_id=None, portal_emp_emulated=False):
        qkey = safe_str(queue_key, 60)
        ctx = PendingApprovalsModel._resolve_context(user_id, emp_id, loc_id, portal_emp_emulated)
        is_super = ctx['is_super']
        has_page = ctx['has_page']
        has_mod = ctx['has_mod']
        real_emp_id = ctx['real_emp_id']
        dean_college_ids = ctx['dean_college_ids']
        curr_ses = ctx['curr_ses']
        recent_ses_ids = ctx['recent_ses_ids']

        def _resp(title, subtitle, mod_id, blank_path, rows):
            return {
                'queue_key': qkey,
                'title': title,
                'subtitle': subtitle,
                'module_id': int(mod_id),
                'blank_go_url': _go_url(mod_id, blank_path),
                'total_rows': len(rows),
                'rows': rows,
            }

        # ------------------------------------------------------------------
        # 1. HOD MARKS APPROVAL — PENDING COURSES LIST
        # ------------------------------------------------------------------
        if qkey == 'exam_hod_marks':
            if not (has_mod('56') and has_page('HOD Marks Approval', 'Marks Approval By HOD', 'Marks Approval by HOD', mod_id='56')):
                return {'error': 'Not authorized for HOD Marks Approval.'}
            dept_sql, dept_params = PendingApprovalsModel._hod_marks_dept_sql(ctx)
            if dept_sql is None or not recent_ses_ids:
                return _resp('HOD Marks Approval — Pending Courses', 'Click any course to open pre-filled HOD Marks Approval form', 56, '/examination/hod_marks_approval', [])
            ses_ph = ",".join(["?"] * len(recent_ses_ids))
            raw = DB.fetch_all(f"""
                SELECT TOP 200
                       A.fk_dgacasessionid AS session_id, LTRIM(RTRIM(SES.sessionname)) AS session_name,
                       S.fk_collegeid AS college_id, LTRIM(RTRIM(COL.collegename)) AS college_name,
                       LTRIM(RTRIM(ISNULL(COL.fk_locid, ''))) AS college_loc,
                       DC.fk_degreeid AS degree_id, LTRIM(RTRIM(DG.degreename)) AS degree_name,
                       SM.pk_semesterid AS semester_id, LTRIM(RTRIM(SM.semester_roman)) AS semester_roman,
                       SM.semesterorder, DC.fk_degreeyearid AS year_id, A.fk_exconfigid AS exconfig_id,
                       C.pk_courseid AS course_id, LTRIM(RTRIM(C.coursecode)) AS coursecode,
                       LTRIM(RTRIM(C.coursename)) AS coursename,
                       MAX(CASE WHEN ISNULL(A.IsSupplementary, 0)=1 THEN 2 WHEN ISNULL(A.IsSummer, 0)=1 THEN 3 WHEN ISNULL(A.Is_Igrade, 0)=1 THEN 4 ELSE 1 END) AS exam_category,
                       COUNT(DISTINCT A.fk_sturegid) AS student_count
                FROM SMS_StuCourseAllocation A
                INNER JOIN SMS_Course_Mst C ON A.fk_courseid = C.pk_courseid
                INNER JOIN SMS_DegreeCycle_Mst DC ON A.fk_degreecycleid = DC.pk_degreecycleid
                INNER JOIN SMS_Student_Mst S ON A.fk_sturegid = S.pk_sid
                INNER JOIN SMS_College_Mst COL ON S.fk_collegeid = COL.pk_collegeid
                INNER JOIN SMS_Degree_Mst DG ON DC.fk_degreeid = DG.pk_degreeid
                INNER JOIN SMS_AcademicSession_Mst SES ON A.fk_dgacasessionid = SES.pk_sessionid
                INNER JOIN SMS_Semester_Mst SM ON DC.fk_semesterid = SM.pk_semesterid
                INNER JOIN SMS_StuExamMarks_Dtl D ON A.Pk_stucourseallocid = D.fk_stucourseallocid
                INNER JOIN SMS_DgExam_Mst M ON D.fk_dgexammapid = M.pk_dgexammapid
                INNER JOIN SMS_Exam_Mst E ON M.fk_examid = E.pk_examid
                WHERE A.fk_dgacasessionid IN ({ses_ph})
                  AND ISNULL(S.IsRegCancel, 0) = 0
                  AND ISNULL(D.islocked, 0) = 1
                  AND ISNULL(E.isinternal, 0) = 1
                  AND (ISNULL(D.IsApprovedByHOD, 0) = 0 OR ISNULL(D.islockedbyHOD, 0) = 0)
                  {dept_sql}
                GROUP BY A.fk_dgacasessionid, SES.sessionname, S.fk_collegeid, COL.collegename, COL.fk_locid,
                         DC.fk_degreeid, DG.degreename, SM.pk_semesterid, SM.semester_roman,
                         SM.semesterorder, DC.fk_degreeyearid, A.fk_exconfigid,
                         C.pk_courseid, C.coursecode, C.coursename
                ORDER BY A.fk_dgacasessionid DESC, COL.collegename, C.coursecode
            """, recent_ses_ids + dept_params)
            rows = []
            for r in raw:
                sem_type = '1' if (int(r.get('semesterorder') or 1) % 2 == 1) else '2'
                target = _url_with_params('/examination/hod_marks_approval', {
                    'college_id': r['college_id'],
                    'session_id': r['session_id'],
                    'degree_id': r['degree_id'],
                    'semester_type': sem_type,
                    'exam_type': '1',
                    'exam_category': r.get('exam_category') or '1',
                    'highlight_course': r['course_id'],
                    'auto_view': '1',
                })
                rows.append({
                    'course_code': r['coursecode'],
                    'course_name': r['coursename'],
                    'college_name': r['college_name'],
                    'session_name': r['session_name'],
                    'degree_name': r['degree_name'],
                    'semester_label': f"Sem {r['semester_roman']} ({'Odd' if sem_type == '1' else 'Even'})",
                    'student_count': int(r['student_count'] or 0),
                    'badge': 'Internal',
                    'go_url': _go_url(56, target, r.get('college_loc')),
                })
            return _resp('HOD Marks Approval — Pending Courses', 'Click any course below to open HOD Marks Approval pre-filled & loaded', 56, '/examination/hod_marks_approval', rows)

        # ------------------------------------------------------------------
        # 2. DEAN PGS MARKS APPROVAL — PENDING PG/PhD COURSES LIST
        # ------------------------------------------------------------------
        if qkey == 'exam_deanpgs_marks':
            if not (has_mod('56') and has_page('DeanPGS Marks Approval', 'Dean PGS Marks Approval', 'DeanPGS Approval', 'Marks Approval by Dean PGS', mod_id='56')):
                return {'error': 'Not authorized for Dean PGS Marks Approval.'}
            if not recent_ses_ids:
                return _resp('Dean PGS Marks Approval — Pending Courses', '', 56, '/examination/deanpgs_marks_approval', [])
            ses_ph = ",".join(["?"] * len(recent_ses_ids))
            raw = DB.fetch_all(f"""
                SELECT TOP 200
                       A.fk_dgacasessionid AS session_id, LTRIM(RTRIM(SES.sessionname)) AS session_name,
                       S.fk_collegeid AS college_id, LTRIM(RTRIM(COL.collegename)) AS college_name,
                       LTRIM(RTRIM(ISNULL(COL.fk_locid, ''))) AS college_loc,
                       DC.fk_degreeid AS degree_id, LTRIM(RTRIM(DG.degreename)) AS degree_name,
                       SM.pk_semesterid AS semester_id, LTRIM(RTRIM(SM.semester_roman)) AS semester_roman,
                       SM.semesterorder, DC.fk_degreeyearid AS year_id, A.fk_exconfigid AS exconfig_id,
                       C.pk_courseid AS course_id, LTRIM(RTRIM(C.coursecode)) AS coursecode,
                       LTRIM(RTRIM(C.coursename)) AS coursename,
                       COUNT(DISTINCT A.fk_sturegid) AS student_count
                FROM SMS_StuCourseAllocation A
                INNER JOIN SMS_Course_Mst C ON A.fk_courseid = C.pk_courseid
                INNER JOIN SMS_DegreeCycle_Mst DC ON A.fk_degreecycleid = DC.pk_degreecycleid
                INNER JOIN SMS_Student_Mst S ON A.fk_sturegid = S.pk_sid
                INNER JOIN SMS_College_Mst COL ON S.fk_collegeid = COL.pk_collegeid
                INNER JOIN SMS_Degree_Mst DG ON DC.fk_degreeid = DG.pk_degreeid
                INNER JOIN SMS_AcademicSession_Mst SES ON A.fk_dgacasessionid = SES.pk_sessionid
                INNER JOIN SMS_Semester_Mst SM ON DC.fk_semesterid = SM.pk_semesterid
                INNER JOIN SMS_StuExamMarks_Dtl D ON A.Pk_stucourseallocid = D.fk_stucourseallocid
                INNER JOIN SMS_DgExam_Mst M ON D.fk_dgexammapid = M.pk_dgexammapid
                INNER JOIN SMS_Exam_Mst E ON M.fk_examid = E.pk_examid
                WHERE A.fk_dgacasessionid IN ({ses_ph})
                  AND ISNULL(S.IsRegCancel, 0) = 0
                  AND ISNULL(D.islocked, 0) = 1
                  AND ISNULL(E.isinternal, 0) = 1
                  AND (ISNULL(D.islockedbyHOD, 0) = 1 OR ISNULL(D.IsApprovedByHOD, 0) = 1)
                  AND ISNULL(D.IsApprovedByDeanPGS, 0) = 0
                  AND ISNULL(DG.fk_degreetypeid, 0) <> 3
                  AND ISNULL(A.IsSummer, 0) = 0 AND ISNULL(A.IsSupplementary, 0) = 0
                GROUP BY A.fk_dgacasessionid, SES.sessionname, S.fk_collegeid, COL.collegename, COL.fk_locid,
                         DC.fk_degreeid, DG.degreename, SM.pk_semesterid, SM.semester_roman,
                         SM.semesterorder, DC.fk_degreeyearid, A.fk_exconfigid,
                         C.pk_courseid, C.coursecode, C.coursename
                ORDER BY A.fk_dgacasessionid DESC, COL.collegename, C.coursecode
            """, recent_ses_ids)
            rows = []
            for r in raw:
                sem_type = '1' if (int(r.get('semesterorder') or 1) % 2 == 1) else '2'
                target = _url_with_params('/examination/deanpgs_marks_approval', {
                    'college_id': r['college_id'],
                    'session_id': r['session_id'],
                    'degree_id': r['degree_id'],
                    'semester_type': sem_type,
                    'exam_type': '1',
                    'exam_category': '1',
                    'highlight_course': r['course_id'],
                    'auto_view': '1',
                })
                rows.append({
                    'course_code': r['coursecode'],
                    'course_name': r['coursename'],
                    'college_name': r['college_name'],
                    'session_name': r['session_name'],
                    'degree_name': r['degree_name'],
                    'semester_label': f"Sem {r['semester_roman']} ({'Odd' if sem_type == '1' else 'Even'})",
                    'student_count': int(r['student_count'] or 0),
                    'badge': 'PG / PhD',
                    'go_url': _go_url(56, target, r.get('college_loc')),
                })
            return _resp('Dean PGS Marks Approval — Pending Courses', 'Click any course below to open Dean PGS Marks Approval pre-filled & loaded', 56, '/examination/deanpgs_marks_approval', rows)

        # ------------------------------------------------------------------
        # 3. COE MARKS APPROVAL — PENDING COURSES LIST
        # ------------------------------------------------------------------
        if qkey == 'exam_coe_marks':
            if not (has_mod('56') and has_page('COE Marks Approval', 'COE Approval', 'Marks Approval by COE', mod_id='56')):
                return {'error': 'Not authorized for COE Marks Approval.'}
            if not recent_ses_ids:
                return _resp('COE Marks Approval — Pending Courses', '', 56, '/examination/coe_marks_approval', [])
            ses_ph = ",".join(["?"] * len(recent_ses_ids))
            raw = DB.fetch_all(f"""
                SELECT TOP 200
                       A.fk_dgacasessionid AS session_id, LTRIM(RTRIM(SES.sessionname)) AS session_name,
                       S.fk_collegeid AS college_id, LTRIM(RTRIM(COL.collegename)) AS college_name,
                       LTRIM(RTRIM(ISNULL(COL.fk_locid, ''))) AS college_loc,
                       DC.fk_degreeid AS degree_id, LTRIM(RTRIM(DG.degreename)) AS degree_name,
                       SM.pk_semesterid AS semester_id, LTRIM(RTRIM(SM.semester_roman)) AS semester_roman,
                       SM.semesterorder, ISNULL(E.isinternal, 0) AS is_int,
                       C.pk_courseid AS course_id, LTRIM(RTRIM(C.coursecode)) AS coursecode,
                       LTRIM(RTRIM(C.coursename)) AS coursename,
                       COUNT(DISTINCT A.fk_sturegid) AS student_count
                FROM SMS_StuCourseAllocation A
                INNER JOIN SMS_Course_Mst C ON A.fk_courseid = C.pk_courseid
                INNER JOIN SMS_DegreeCycle_Mst DC ON A.fk_degreecycleid = DC.pk_degreecycleid
                INNER JOIN SMS_Student_Mst S ON A.fk_sturegid = S.pk_sid
                INNER JOIN SMS_College_Mst COL ON S.fk_collegeid = COL.pk_collegeid
                INNER JOIN SMS_Degree_Mst DG ON DC.fk_degreeid = DG.pk_degreeid
                INNER JOIN SMS_AcademicSession_Mst SES ON A.fk_dgacasessionid = SES.pk_sessionid
                INNER JOIN SMS_Semester_Mst SM ON DC.fk_semesterid = SM.pk_semesterid
                INNER JOIN SMS_StuExamMarks_Dtl D ON A.Pk_stucourseallocid = D.fk_stucourseallocid
                INNER JOIN SMS_DgExam_Mst M ON D.fk_dgexammapid = M.pk_dgexammapid
                INNER JOIN SMS_Exam_Mst E ON M.fk_examid = E.pk_examid
                WHERE A.fk_dgacasessionid IN ({ses_ph})
                  AND ISNULL(S.IsRegCancel, 0) = 0
                  AND ISNULL(C.isNC, 0) = 0
                  AND ISNULL(D.islocked, 0) = 1
                  AND ISNULL(D.IsApprovedByCOE, 0) = 0
                  AND ISNULL(D.IsApprovedByRegistrar, 0) = 0
                  AND (DG.fk_degreetypeid = 3 OR DG.degreename LIKE '%MBA%')
                  AND (ISNULL(E.isinternal, 0) = 0 OR ISNULL(D.islockedbyHOD, 0) = 1 OR ISNULL(D.IsApprovedByHOD, 0) = 1)
                GROUP BY A.fk_dgacasessionid, SES.sessionname, S.fk_collegeid, COL.collegename, COL.fk_locid,
                         DC.fk_degreeid, DG.degreename, SM.pk_semesterid, SM.semester_roman,
                         SM.semesterorder, ISNULL(E.isinternal, 0),
                         C.pk_courseid, C.coursecode, C.coursename
                ORDER BY A.fk_dgacasessionid DESC, COL.collegename, C.coursecode
            """, recent_ses_ids)
            rows = []
            for r in raw:
                sem_type = '1' if (int(r.get('semesterorder') or 1) % 2 == 1) else '2'
                etype = '1' if r.get('is_int') else '2'
                target = _url_with_params('/examination/coe_marks_approval', {
                    'college_id': r['college_id'],
                    'session_id': r['session_id'],
                    'degree_id': r['degree_id'],
                    'semester_type': sem_type,
                    'exam_type': etype,
                    'exam_category': '1',
                    'highlight_course': r['course_id'],
                    'auto_view': '1',
                })
                rows.append({
                    'course_code': r['coursecode'],
                    'course_name': r['coursename'],
                    'college_name': r['college_name'],
                    'session_name': r['session_name'],
                    'degree_name': r['degree_name'],
                    'semester_label': f"Sem {r['semester_roman']} ({'Odd' if sem_type == '1' else 'Even'})",
                    'student_count': int(r['student_count'] or 0),
                    'badge': 'Internal' if etype == '1' else 'External',
                    'go_url': _go_url(56, target, r.get('college_loc')),
                })
            return _resp('COE Marks Approval — Pending Courses', 'Click any course below to open COE Marks Approval pre-filled & loaded', 56, '/examination/coe_marks_approval', rows)

        # ------------------------------------------------------------------
        # 4. REGISTRAR FINAL MARKS APPROVAL — PENDING COURSES LIST
        # ------------------------------------------------------------------
        if qkey == 'exam_registrar_marks':
            if not (has_mod('56') and has_page('Registrar Approval', 'Marks Approval by Registrar', mod_id='56')):
                return {'error': 'Not authorized for Registrar Marks Approval.'}
            if not recent_ses_ids:
                return _resp('Registrar Marks Approval — Pending Courses', '', 56, '/examination/registrar_approval', [])
            ses_ph = ",".join(["?"] * len(recent_ses_ids))
            raw = DB.fetch_all(f"""
                SELECT TOP 200
                       A.fk_dgacasessionid AS session_id, LTRIM(RTRIM(SES.sessionname)) AS session_name,
                       S.fk_collegeid AS college_id, LTRIM(RTRIM(COL.collegename)) AS college_name,
                       LTRIM(RTRIM(ISNULL(COL.fk_locid, ''))) AS college_loc,
                       DC.fk_degreeid AS degree_id, LTRIM(RTRIM(DG.degreename)) AS degree_name,
                       SM.pk_semesterid AS semester_id, LTRIM(RTRIM(SM.semester_roman)) AS semester_roman,
                       DC.fk_degreeyearid AS year_id, A.fk_exconfigid AS exconfig_id,
                       C.pk_courseid AS course_id, LTRIM(RTRIM(C.coursecode)) AS coursecode,
                       LTRIM(RTRIM(C.coursename)) AS coursename,
                       COUNT(DISTINCT A.fk_sturegid) AS student_count
                FROM SMS_StuCourseAllocation A
                INNER JOIN SMS_Course_Mst C ON A.fk_courseid = C.pk_courseid
                INNER JOIN SMS_DegreeCycle_Mst DC ON A.fk_degreecycleid = DC.pk_degreecycleid
                INNER JOIN SMS_Degree_Mst DG ON DC.fk_degreeid = DG.pk_degreeid
                INNER JOIN SMS_Student_Mst S ON A.fk_sturegid = S.pk_sid
                INNER JOIN SMS_College_Mst COL ON S.fk_collegeid = COL.pk_collegeid
                INNER JOIN SMS_AcademicSession_Mst SES ON A.fk_dgacasessionid = SES.pk_sessionid
                INNER JOIN SMS_Semester_Mst SM ON DC.fk_semesterid = SM.pk_semesterid
                INNER JOIN SMS_StuExamMarks_Dtl D ON A.Pk_stucourseallocid = D.fk_stucourseallocid
                INNER JOIN SMS_DgExam_Mst M ON D.fk_dgexammapid = M.pk_dgexammapid
                INNER JOIN SMS_Exam_Mst E ON M.fk_examid = E.pk_examid
                WHERE A.fk_dgacasessionid IN ({ses_ph})
                  AND ISNULL(S.IsRegCancel, 0) = 0
                  AND ISNULL(DG.fk_degreetypeid, 0) = 3
                  AND ISNULL(D.IsApprovedByCOE, 0) = 1
                  AND ISNULL(D.IsApprovedByRegistrar, 0) = 0
                  AND ISNULL(E.isinternal, 0) = 1
                GROUP BY A.fk_dgacasessionid, SES.sessionname, S.fk_collegeid, COL.collegename, COL.fk_locid,
                         DC.fk_degreeid, DG.degreename, SM.pk_semesterid, SM.semester_roman,
                         DC.fk_degreeyearid, A.fk_exconfigid, C.pk_courseid, C.coursecode, C.coursename
                ORDER BY A.fk_dgacasessionid DESC, COL.collegename, C.coursecode
            """, recent_ses_ids)
            rows = []
            for r in raw:
                target = _url_with_params('/examination/registrar_approval', {
                    'college_id': r['college_id'],
                    'session_id': r['session_id'],
                    'degree_id': r['degree_id'],
                    'class_id': r['semester_id'],
                    'year_id': r['year_id'],
                    'exam_config_id': r['exconfig_id'],
                    'exam_category': '1',
                    'course_id': r['course_id'],
                })
                rows.append({
                    'course_code': r['coursecode'],
                    'course_name': r['coursename'],
                    'college_name': r['college_name'],
                    'session_name': r['session_name'],
                    'degree_name': r['degree_name'],
                    'semester_label': f"Sem {r['semester_roman']}",
                    'student_count': int(r['student_count'] or 0),
                    'badge': 'COE Approved',
                    'go_url': _go_url(56, target, r.get('college_loc')),
                })
            return _resp('Registrar Final Marks Approval — Pending Courses', 'Click any course below to open Registrar Marks Sheet pre-filled & loaded', 56, '/examination/registrar_approval', rows)

        # ------------------------------------------------------------------
        # 5. COURSE ALLOCATION APPROVAL (BY TEACHER) — PENDING COURSES LIST
        # ------------------------------------------------------------------
        if qkey == 'course_alloc_teacher':
            if not (has_mod('55') and real_emp_id and has_page('Course Allocation Approval For UG/PG[By Teacher]', mod_id='55')):
                return {'error': 'Not authorized for Teacher Course Allocation Approval.'}
            raw = DB.fetch_all("""
                SELECT TOP 200
                       SCA.fk_dgacasessionid AS session_id, LTRIM(RTRIM(SES.sessionname)) AS session_name,
                       S.fk_collegeid AS college_id, LTRIM(RTRIM(COL.collegename)) AS college_name,
                       LTRIM(RTRIM(ISNULL(COL.fk_locid, ''))) AS college_loc,
                       S.fk_degreeid AS degree_id, LTRIM(RTRIM(DG.degreename)) AS degree_name,
                       DC.fk_semesterid AS semester_id, LTRIM(RTRIM(ISNULL(SM.semester_roman, ''))) AS semester_roman,
                       SCA.fk_exconfigid AS exconfig_id,
                       C.pk_courseid AS course_id, LTRIM(RTRIM(C.coursecode)) AS coursecode,
                       LTRIM(RTRIM(C.coursename)) AS coursename,
                       COUNT(DISTINCT SCA.fk_sturegid) AS student_count
                FROM SMS_StuCourseAllocation SCA
                INNER JOIN SMS_Student_Mst S ON SCA.fk_sturegid = S.pk_sid
                INNER JOIN SMS_Course_Mst C ON SCA.fk_courseid = C.pk_courseid
                INNER JOIN SMS_College_Mst COL ON S.fk_collegeid = COL.pk_collegeid
                INNER JOIN SMS_Degree_Mst DG ON S.fk_degreeid = DG.pk_degreeid
                INNER JOIN SMS_AcademicSession_Mst SES ON SCA.fk_dgacasessionid = SES.pk_sessionid
                LEFT JOIN SMS_DegreeCycle_Mst DC ON SCA.fk_degreecycleid = DC.pk_degreecycleid
                LEFT JOIN SMS_Semester_Mst SM ON DC.fk_semesterid = SM.pk_semesterid
                LEFT JOIN SMS_StuCourseAllocation_Approval_staffwise APP
                  ON SCA.fk_sturegid = APP.fk_sturegid AND SCA.fk_courseid = APP.fk_courseid AND SCA.fk_exconfigid = APP.fk_exconfigid
                WHERE SCA.fk_dgacasessionid = ?
                  AND ISNULL(S.IsRegCancel, 0) = 0
                  AND ISNULL(APP.Teacher_AprrovalStatus, 0) = 0
                  AND EXISTS (
                      SELECT 1 FROM SMS_TCourseAlloc_Mst TM
                      INNER JOIN SMS_TCourseAlloc_Dtl TD ON TM.pk_tcourseallocid = TD.fk_tcourseallocid
                      WHERE TM.fk_employeeid = ? AND TM.fk_exconfigid = SCA.fk_exconfigid AND TD.fk_courseid = SCA.fk_courseid
                  )
                  AND (
                      NOT (ISNULL(C.IsResearch, 0) = 1 OR C.coursecode LIKE '%599%' OR C.coursecode LIKE '%699%')
                      OR EXISTS (
                          SELECT 1 FROM SMS_Advisory_Committee_Mst AM
                          INNER JOIN SMS_Advisory_Committee_Dtl AD ON AM.pk_adcid = AD.fk_adcid
                          WHERE AM.fk_stid = S.pk_sid AND AD.fk_empid = ? AND AD.fk_statusid = 1
                      )
                      OR EXISTS (
                          SELECT 1 FROM sms_AdvisoryStudentApproval ASA
                          WHERE ASA.fk_sturegid = S.pk_sid AND ASA.fk_empid = ? AND ASA.fk_stid = 1
                      )
                  )
                GROUP BY SCA.fk_dgacasessionid, SES.sessionname, S.fk_collegeid, COL.collegename, COL.fk_locid,
                         S.fk_degreeid, DG.degreename, DC.fk_semesterid, SM.semester_roman,
                         SCA.fk_exconfigid, C.pk_courseid, C.coursecode, C.coursename
                ORDER BY COL.collegename, C.coursecode
            """, [curr_ses, real_emp_id, real_emp_id, real_emp_id]) if curr_ses else []
            rows = []
            for r in raw:
                target = _url_with_params('/academics/course_allocation_approval', {
                    'college_id': r['college_id'],
                    'session_id': r['session_id'],
                    'degree_id': r['degree_id'],
                    'semester_id': r['semester_id'],
                    'exconfig_id': r['exconfig_id'],
                    'view': '1',
                })
                rows.append({
                    'course_code': r['coursecode'],
                    'course_name': r['coursename'],
                    'college_name': r['college_name'],
                    'session_name': r['session_name'],
                    'degree_name': r['degree_name'],
                    'semester_label': f"Sem {r['semester_roman']}" if r.get('semester_roman') else '-',
                    'student_count': int(r['student_count'] or 0),
                    'badge': 'Course Reg',
                    'go_url': _go_url(55, target, r.get('college_loc')),
                })
            return _resp('Course Allocation Approval (By Teacher) — Pending Courses', 'Click any course below to open Teacher Approval form pre-filled with students', 55, '/academics/course_allocation_approval', rows)

        # ------------------------------------------------------------------
        # 6. COURSE ALLOCATION APPROVAL (BY ADVISOR) — PENDING BATCHES
        # ------------------------------------------------------------------
        if qkey == 'clr_advisor':
            if not (has_mod('55') and real_emp_id and has_page('Course Allocation Approval For UG/PG[By Advisor]', mod_id='55')):
                return {'error': 'Not authorized for Advisor Course Approval.'}
            raw = DB.fetch_all("""
                SELECT TOP 200
                       SCA.fk_dgacasessionid AS session_id, LTRIM(RTRIM(SES.sessionname)) AS session_name,
                       S.fk_collegeid AS college_id, LTRIM(RTRIM(COL.collegename)) AS college_name,
                       LTRIM(RTRIM(ISNULL(COL.fk_locid, ''))) AS college_loc,
                       S.fk_degreeid AS degree_id, LTRIM(RTRIM(DG.degreename)) AS degree_name,
                       DC.fk_semesterid AS semester_id, LTRIM(RTRIM(ISNULL(SM.semester_roman, ''))) AS semester_roman,
                       SCA.fk_exconfigid AS exconfig_id,
                       COUNT(DISTINCT SCA.fk_sturegid) AS student_count,
                       COUNT(DISTINCT SCA.fk_courseid) AS course_count
                FROM SMS_StuCourseAllocation SCA
                INNER JOIN SMS_Student_Mst S ON SCA.fk_sturegid = S.pk_sid
                INNER JOIN SMS_College_Mst COL ON S.fk_collegeid = COL.pk_collegeid
                INNER JOIN SMS_Degree_Mst DG ON S.fk_degreeid = DG.pk_degreeid
                INNER JOIN SMS_AcademicSession_Mst SES ON SCA.fk_dgacasessionid = SES.pk_sessionid
                LEFT JOIN SMS_DegreeCycle_Mst DC ON SCA.fk_degreecycleid = DC.pk_degreecycleid
                LEFT JOIN SMS_Semester_Mst SM ON DC.fk_semesterid = SM.pk_semesterid
                LEFT JOIN SMS_StuCourseAllocation_Approval_staffwise APP
                  ON SCA.fk_sturegid = APP.fk_sturegid AND SCA.fk_courseid = APP.fk_courseid AND SCA.fk_exconfigid = APP.fk_exconfigid
                WHERE SCA.fk_dgacasessionid = ?
                  AND ISNULL(S.IsRegCancel, 0) = 0
                  AND ISNULL(APP.Adv_AprrovalStatus, 0) = 0
                  AND (
                      EXISTS (SELECT 1 FROM sms_AdvisoryStudentApproval ASA WHERE ASA.fk_sturegid = S.pk_sid AND ASA.fk_empid = ? AND ASA.fk_stid = 1)
                      OR EXISTS (
                          SELECT 1 FROM SMS_Advisory_Committee_Dtl ACD
                          INNER JOIN SMS_Advisory_Committee_Mst ACM ON ACD.fk_adcid = ACM.pk_adcid
                          WHERE ACM.fk_stid = S.pk_sid AND ACD.fk_empid = ? AND ACD.fk_statusid = 1
                      )
                  )
                GROUP BY SCA.fk_dgacasessionid, SES.sessionname, S.fk_collegeid, COL.collegename, COL.fk_locid,
                         S.fk_degreeid, DG.degreename, DC.fk_semesterid, SM.semester_roman, SCA.fk_exconfigid
                ORDER BY COL.collegename, DG.degreename
            """, [curr_ses, real_emp_id, real_emp_id]) if curr_ses else []
            rows = []
            for r in raw:
                target = _url_with_params('/academics/student_course_approval_advisor', {
                    'college_id': r['college_id'],
                    'session_id': r['session_id'],
                    'degree_id': r['degree_id'],
                    'semester_id': r['semester_id'],
                    'exconfig_id': r['exconfig_id'],
                    'view': '1',
                })
                rows.append({
                    'course_code': r['degree_name'],
                    'course_name': f"{int(r['course_count'] or 0)} allocated course(s) across pending advisees",
                    'college_name': r['college_name'],
                    'session_name': r['session_name'],
                    'degree_name': r['degree_name'],
                    'semester_label': f"Sem {r['semester_roman']}" if r.get('semester_roman') else '-',
                    'student_count': int(r['student_count'] or 0),
                    'badge': 'Advisor',
                    'go_url': _go_url(55, target, r.get('college_loc')),
                })
            return _resp('Course Registration — Advisor Approval Batches', 'Click any batch below to open Advisor Approval pre-filled & loaded', 55, '/academics/student_course_approval_advisor', rows)

        # ------------------------------------------------------------------
        # 7. STAFFWISE CLEARANCE BATCHES (Library / DSW / Fee / Dean / Dean PGS / Registrar)
        # ------------------------------------------------------------------
        clr_map = {
            'clr_library': (('Course Allocation Approval For UG/PG[By Library]',), 'Lib_AprrovalStatus', '/academics/student_course_approval_library', 'Library Clearance — Pending Batches', False, False),
            'clr_dsw': (('Course Allocation Approval For UG/PG[By DSW]',), 'DSW_AprrovalStatus', '/academics/student_course_approval_dsw', 'DSW Clearance — Pending Batches', False, False),
            'clr_fee': (('Course Allocation Fee Approval For UG/PG',), 'fee_AprrovalStatus', '/academics/student_course_approval_fee', 'Fee / Accounts Clearance — Pending Batches', False, False),
            'clr_dean': (('Course Allocation Approval For UG/PG [By Dean]', 'Course Allocation Approval For UG/PG  [By Dean]'), 'Dean_AprrovalStatus', '/academics/student_course_approval_dean', 'College Dean Course Approval — Pending Batches', True, False),
            'clr_deanpgs': (('Course Allocation Approval For PG [By DeanPGS]',), 'Deanpgs_AprrovalStatus', '/academics/student_course_approval_deanpgs', 'Dean PGS Course Approval — Pending Batches', False, True),
            'clr_registrar': (('Course Allocation Approval For UG/PG [By Registrar]', 'Course Allocation Approval  For UG/PG [By Registrar]'), 'Registrar_AprrovalStatus', '/academics/student_course_approval_registrar', 'Registrar Course Approval — Pending Batches', False, False),
        }
        if qkey in clr_map:
            caps, col, curl, ctitle, scope_college, pg_only = clr_map[qkey]
            if not (has_mod('55') and has_page(*caps, mod_id='55')):
                return {'error': 'Not authorized for this approval queue.'}
            extra_sql = ""
            q_params = [curr_ses]
            if scope_college and not is_super and dean_college_ids:
                ph = ",".join(["?"] * len(dean_college_ids))
                extra_sql += f" AND S.fk_collegeid IN ({ph})"
                q_params.extend(dean_college_ids)
            if pg_only:
                extra_sql += " AND ISNULL(DG.fk_degreetypeid, 0) <> 3"
            raw = DB.fetch_all(f"""
                SELECT TOP 200
                       A.fk_dgacasessionid AS session_id, LTRIM(RTRIM(SES.sessionname)) AS session_name,
                       S.fk_collegeid AS college_id, LTRIM(RTRIM(COL.collegename)) AS college_name,
                       LTRIM(RTRIM(ISNULL(COL.fk_locid, ''))) AS college_loc,
                       S.fk_degreeid AS degree_id, LTRIM(RTRIM(DG.degreename)) AS degree_name,
                       DC.fk_semesterid AS semester_id, LTRIM(RTRIM(ISNULL(SM.semester_roman, ''))) AS semester_roman,
                       A.fk_exconfigid AS exconfig_id,
                       COUNT(DISTINCT A.fk_sturegid) AS student_count,
                       COUNT(DISTINCT A.fk_courseid) AS course_count
                FROM SMS_StuCourseAllocation_Approval_staffwise A
                INNER JOIN SMS_Student_Mst S ON A.fk_sturegid = S.pk_sid
                INNER JOIN SMS_College_Mst COL ON S.fk_collegeid = COL.pk_collegeid
                INNER JOIN SMS_Degree_Mst DG ON S.fk_degreeid = DG.pk_degreeid
                INNER JOIN SMS_AcademicSession_Mst SES ON A.fk_dgacasessionid = SES.pk_sessionid
                LEFT JOIN SMS_DegreeCycle_Mst DC ON A.fk_degreecycleid = DC.pk_degreecycleid
                LEFT JOIN SMS_Semester_Mst SM ON DC.fk_semesterid = SM.pk_semesterid
                WHERE A.fk_dgacasessionid = ?
                  AND ISNULL(S.IsRegCancel, 0) = 0
                  AND ISNULL(A.[{col}], 0) = 0
                  {extra_sql}
                GROUP BY A.fk_dgacasessionid, SES.sessionname, S.fk_collegeid, COL.collegename, COL.fk_locid,
                         S.fk_degreeid, DG.degreename, DC.fk_semesterid, SM.semester_roman, A.fk_exconfigid
                ORDER BY COL.collegename, DG.degreename, SM.semester_roman
            """, q_params) if curr_ses else []
            rows = []
            for r in raw:
                target = _url_with_params(curl, {
                    'college_id': r['college_id'],
                    'session_id': r['session_id'],
                    'degree_id': r['degree_id'],
                    'semester_id': r['semester_id'],
                    'exconfig_id': r['exconfig_id'],
                    'view': '1',
                })
                rows.append({
                    'course_code': r['degree_name'],
                    'course_name': f"{int(r['course_count'] or 0)} course(s) across pending students",
                    'college_name': r['college_name'],
                    'session_name': r['session_name'],
                    'degree_name': r['degree_name'],
                    'semester_label': f"Sem {r['semester_roman']}" if r.get('semester_roman') else '-',
                    'student_count': int(r['student_count'] or 0),
                    'badge': 'Clearance',
                    'go_url': _go_url(55, target, r.get('college_loc')),
                })
            return _resp(ctitle, 'Click any degree/semester row to open the approval form pre-filled & loaded', 55, curl, rows)

        # ------------------------------------------------------------------
        # 8. COURSE ADDITION / WITHDRAWAL (MAJOR ADVISOR & TEACHER)
        # ------------------------------------------------------------------
        if qkey in ('course_add_withdraw_advisor', 'course_add_withdraw_teacher'):
            is_adv = (qkey == 'course_add_withdraw_advisor')
            cap = 'Addition/withdrawal Approval by Major Advisor' if is_adv else 'Addition/withdrawal Approval by Teacher'
            curl = '/academics/add_with_approval_major_advisor' if is_adv else '/academics/add_with_approval_teacher'
            if not (has_mod('55') and real_emp_id and has_page(cap, mod_id='55')):
                return {'error': 'Not authorized for Course Addition/Withdrawal Approval.'}
            if is_adv:
                raw = DB.fetch_all("""
                    SELECT TOP 200
                           C.fk_sessionid AS session_id, LTRIM(RTRIM(SES.sessionname)) AS session_name,
                           S.fk_collegeid AS college_id, LTRIM(RTRIM(COL.collegename)) AS college_name,
                           LTRIM(RTRIM(ISNULL(COL.fk_locid, ''))) AS college_loc,
                           S.fk_degreeid AS degree_id, LTRIM(RTRIM(DG.degreename)) AS degree_name,
                           CM.pk_courseid AS course_id, LTRIM(RTRIM(CM.coursecode)) AS coursecode,
                           LTRIM(RTRIM(CM.coursename)) AS coursename,
                           COUNT(DISTINCT C.fk_Stid) AS student_count
                    FROM SMS_CourseAdditionWithdrawal_Mst C
                    INNER JOIN SMS_Student_Mst S ON C.fk_Stid = S.pk_sid
                    INNER JOIN SMS_Course_Mst CM ON C.fk_courseid = CM.pk_courseid
                    INNER JOIN SMS_College_Mst COL ON S.fk_collegeid = COL.pk_collegeid
                    INNER JOIN SMS_Degree_Mst DG ON S.fk_degreeid = DG.pk_degreeid
                    INNER JOIN SMS_AcademicSession_Mst SES ON C.fk_sessionid = SES.pk_sessionid
                    WHERE C.fk_sessionid = ?
                      AND C.Teach_approv = 'A'
                      AND ISNULL(C.dean_approv, '') NOT IN ('A', 'R')
                      AND (
                          EXISTS (
                              SELECT 1 FROM SMS_Advisory_Committee_Mst AM
                              INNER JOIN SMS_Advisory_Committee_Dtl AD ON AM.pk_adcid = AD.fk_adcid
                              WHERE AM.fk_stid = C.fk_Stid AND AD.fk_empid = ? AND AD.fk_statusid = 1
                          )
                          OR EXISTS (
                              SELECT 1 FROM sms_AdvisoryStudentApproval ASA
                              WHERE ASA.fk_sturegid = C.fk_Stid AND ASA.fk_empid = ? AND ASA.fk_stid = 1
                          )
                      )
                    GROUP BY C.fk_sessionid, SES.sessionname, S.fk_collegeid, COL.collegename, COL.fk_locid,
                             S.fk_degreeid, DG.degreename, CM.pk_courseid, CM.coursecode, CM.coursename
                    ORDER BY CM.coursecode
                """, [curr_ses, real_emp_id, real_emp_id]) if curr_ses else []
            else:
                raw = DB.fetch_all("""
                    SELECT TOP 200
                           C.fk_sessionid AS session_id, LTRIM(RTRIM(SES.sessionname)) AS session_name,
                           S.fk_collegeid AS college_id, LTRIM(RTRIM(COL.collegename)) AS college_name,
                           LTRIM(RTRIM(ISNULL(COL.fk_locid, ''))) AS college_loc,
                           S.fk_degreeid AS degree_id, LTRIM(RTRIM(DG.degreename)) AS degree_name,
                           CM.pk_courseid AS course_id, LTRIM(RTRIM(CM.coursecode)) AS coursecode,
                           LTRIM(RTRIM(CM.coursename)) AS coursename,
                           COUNT(DISTINCT C.fk_Stid) AS student_count
                    FROM SMS_CourseAdditionWithdrawal_Mst C
                    INNER JOIN SMS_Student_Mst S ON C.fk_Stid = S.pk_sid
                    INNER JOIN SMS_Course_Mst CM ON C.fk_courseid = CM.pk_courseid
                    INNER JOIN SMS_College_Mst COL ON S.fk_collegeid = COL.pk_collegeid
                    INNER JOIN SMS_Degree_Mst DG ON S.fk_degreeid = DG.pk_degreeid
                    INNER JOIN SMS_AcademicSession_Mst SES ON C.fk_sessionid = SES.pk_sessionid
                    WHERE C.fk_sessionid = ?
                      AND ISNULL(C.Teach_approv, '') IN ('', 'P', 'N')
                      AND ISNULL(C.dean_approv, '') NOT IN ('A', 'R')
                      AND EXISTS (
                          SELECT 1 FROM SMS_TCourseAlloc_Mst TM
                          INNER JOIN SMS_TCourseAlloc_Dtl TD ON TM.pk_tcourseallocid = TD.fk_tcourseallocid
                          WHERE TM.fk_sessionid = C.fk_sessionid AND TM.fk_employeeid = ? AND TD.fk_courseid = C.fk_courseid
                            AND ISNULL(TD.Isactive, 1) = 1
                      )
                    GROUP BY C.fk_sessionid, SES.sessionname, S.fk_collegeid, COL.collegename, COL.fk_locid,
                             S.fk_degreeid, DG.degreename, CM.pk_courseid, CM.coursecode, CM.coursename
                    ORDER BY CM.coursecode
                """, [curr_ses, real_emp_id]) if curr_ses else []
            rows = [{
                'course_code': r['coursecode'],
                'course_name': r['coursename'],
                'college_name': r['college_name'],
                'session_name': r['session_name'],
                'degree_name': r['degree_name'],
                'semester_label': r['session_name'],
                'student_count': int(r['student_count'] or 0),
                'badge': 'Add/Drop',
                'go_url': _go_url(55, _url_with_params(curl, {'session_id': r['session_id']}), r.get('college_loc')),
            } for r in raw]
            return _resp('Course Add/Drop — Pending Courses', 'Click any course to open the pre-filled approval page', 55, curl, rows)

        # ------------------------------------------------------------------
        # 9. I-GRADE APPROVAL (TEACHER & DEAN PGS) — PENDING COURSES LIST
        # ------------------------------------------------------------------
        if qkey in ('igrade_teacher', 'igrade_dean_pgs'):
            is_t = (qkey == 'igrade_teacher')
            curl = '/academics/igrade_approval_teacher' if is_t else '/academics/igrade_approval_dean_pgs'
            if is_t:
                if not (has_mod('55') and real_emp_id and has_page('I-Grade Approval by Teacher', mod_id='55')):
                    return {'error': 'Not authorized for I-Grade Teacher Approval.'}
                raw = DB.fetch_all("""
                    SELECT TOP 200
                           I.fk_sessionid AS session_id, LTRIM(RTRIM(SES.sessionname)) AS session_name,
                           S.fk_collegeid AS college_id, LTRIM(RTRIM(COL.collegename)) AS college_name,
                           LTRIM(RTRIM(ISNULL(COL.fk_locid, ''))) AS college_loc,
                           S.fk_degreeid AS degree_id, LTRIM(RTRIM(DG.degreename)) AS degree_name,
                           CM.pk_courseid AS course_id, LTRIM(RTRIM(CM.coursecode)) AS coursecode,
                           LTRIM(RTRIM(CM.coursename)) AS coursename,
                           COUNT(DISTINCT I.fk_Stid) AS student_count
                    FROM SMS_Igrade_Mst I
                    INNER JOIN SMS_Student_Mst S ON I.fk_Stid = S.pk_sid
                    INNER JOIN SMS_Course_Mst CM ON I.fk_courseid = CM.pk_courseid
                    INNER JOIN SMS_College_Mst COL ON S.fk_collegeid = COL.pk_collegeid
                    INNER JOIN SMS_Degree_Mst DG ON S.fk_degreeid = DG.pk_degreeid
                    INNER JOIN SMS_AcademicSession_Mst SES ON I.fk_sessionid = SES.pk_sessionid
                    WHERE I.fk_sessionid = ?
                      AND LTRIM(RTRIM(ISNULL(I.app_type, 'I'))) = 'I'
                      AND ISNULL(I.Teach_approv, '') IN ('', 'P', 'N')
                      AND ISNULL(I.dean_approv, '') NOT IN ('A', 'R')
                      AND EXISTS (
                          SELECT 1 FROM SMS_TCourseAlloc_Mst TM
                          INNER JOIN SMS_TCourseAlloc_Dtl TD ON TM.pk_tcourseallocid = TD.fk_tcourseallocid
                          WHERE TM.fk_sessionid = I.fk_sessionid AND TM.fk_employeeid = ? AND TD.fk_courseid = I.fk_courseid
                            AND ISNULL(TD.Isactive, 1) = 1
                      )
                    GROUP BY I.fk_sessionid, SES.sessionname, S.fk_collegeid, COL.collegename, COL.fk_locid,
                             S.fk_degreeid, DG.degreename, CM.pk_courseid, CM.coursecode, CM.coursename
                    ORDER BY CM.coursecode
                """, [curr_ses, real_emp_id]) if curr_ses else []
            else:
                if not (has_mod('55') and (is_super or has_page('I-Grade Approval By Dean Pgs', 'I-Grade Approval by Dean PGS', 'Igrade Approval by Dean PGS', mod_id='55'))):
                    return {'error': 'Not authorized for I-Grade Dean PGS Approval.'}
                raw = DB.fetch_all("""
                    SELECT TOP 200
                           I.fk_sessionid AS session_id, LTRIM(RTRIM(SES.sessionname)) AS session_name,
                           S.fk_collegeid AS college_id, LTRIM(RTRIM(COL.collegename)) AS college_name,
                           LTRIM(RTRIM(ISNULL(COL.fk_locid, ''))) AS college_loc,
                           S.fk_degreeid AS degree_id, LTRIM(RTRIM(DG.degreename)) AS degree_name,
                           CM.pk_courseid AS course_id, LTRIM(RTRIM(CM.coursecode)) AS coursecode,
                           LTRIM(RTRIM(CM.coursename)) AS coursename,
                           COUNT(DISTINCT I.fk_Stid) AS student_count
                    FROM SMS_Igrade_Mst I
                    INNER JOIN SMS_Student_Mst S ON I.fk_Stid = S.pk_sid
                    INNER JOIN SMS_Course_Mst CM ON I.fk_courseid = CM.pk_courseid
                    INNER JOIN SMS_College_Mst COL ON S.fk_collegeid = COL.pk_collegeid
                    INNER JOIN SMS_Degree_Mst DG ON S.fk_degreeid = DG.pk_degreeid
                    INNER JOIN SMS_AcademicSession_Mst SES ON I.fk_sessionid = SES.pk_sessionid
                    WHERE I.fk_sessionid = ?
                      AND LTRIM(RTRIM(ISNULL(I.app_type, 'I'))) = 'I'
                      AND I.Teach_approv = 'A'
                      AND ISNULL(I.dean_approv, '') IN ('', 'P', 'N')
                    GROUP BY I.fk_sessionid, SES.sessionname, S.fk_collegeid, COL.collegename, COL.fk_locid,
                             S.fk_degreeid, DG.degreename, CM.pk_courseid, CM.coursecode, CM.coursename
                    ORDER BY CM.coursecode
                """, [curr_ses]) if curr_ses else []
            rows = [{
                'course_code': r['coursecode'],
                'course_name': r['coursename'],
                'college_name': r['college_name'],
                'session_name': r['session_name'],
                'degree_name': r['degree_name'],
                'semester_label': r['session_name'],
                'student_count': int(r['student_count'] or 0),
                'badge': 'I-Grade',
                'go_url': _go_url(55, _url_with_params(curl, {'session_id': r['session_id']}), r.get('college_loc')),
            } for r in raw]
            return _resp('I-Grade Pending Courses', 'Click any course to open the pre-filled I-Grade Approval page', 55, curl, rows)

        return {'error': 'Drill-down not configured for this queue.'}
