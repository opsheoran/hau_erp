from app.db import DB
from app.cache import auth_cache, data_cache, cached_call
from datetime import datetime

_UNSET = object()

class NavModel:
    _support_schema_cache = _UNSET
    _table_cols_cache = {}
    _col_probe_cache = {}

    @staticmethod
    def _truthy_sql(expr):
        # SQL Server-safe truthiness conversion for mixed bit/int/char fields.
        # Treat 1 / Y / YES / TRUE / T as true; everything else false.
        return f"""
            CASE
                WHEN TRY_CONVERT(int, {expr}) = 1 THEN 1
                WHEN UPPER(LTRIM(RTRIM(CAST({expr} AS VARCHAR(10))))) IN ('Y','YES','TRUE','T') THEN 1
                ELSE 0
            END
        """

    @staticmethod
    def _get_table_columns(table_name):
        tkey = str(table_name or '').strip().lower()
        if tkey in NavModel._table_cols_cache:
            return NavModel._table_cols_cache[tkey]
        try:
            rows = DB.fetch_all(
                "SELECT COLUMN_NAME FROM INFORMATION_SCHEMA.COLUMNS WHERE TABLE_NAME = ?",
                [table_name]
            )
            res = {str(r['COLUMN_NAME']) for r in rows}
            NavModel._table_cols_cache[tkey] = res
            return res
        except Exception:
            return set()

    @staticmethod
    def _has_column(table_name, column_name):
        tkey = str(table_name or '').strip().lower()
        ckey = (tkey, str(column_name or '').strip().lower())
        if ckey in NavModel._col_probe_cache:
            return NavModel._col_probe_cache[ckey]
        cols = {c.lower() for c in NavModel._get_table_columns(table_name)}
        if cols:
            ans = ckey[1] in cols
            NavModel._col_probe_cache[ckey] = ans
            return ans
        try:
            DB.fetch_one(f"SELECT TOP 1 [{column_name}] as v FROM {table_name}")
            NavModel._col_probe_cache[ckey] = True
            return True
        except Exception:
            NavModel._col_probe_cache[ckey] = False
            return False

    @staticmethod
    def _support_join_target():
        # Support rights may reference UM_WebPage_Mst.pk_webpageId OR UM_WebPage_Mst.wpid depending on DB.
        if NavModel._has_column('UM_WebPage_Mst', 'wpid'):
            return ['pk_webpageId', 'wpid']
        return ['pk_webpageId']

    @staticmethod
    def _detect_support_team_schema():
        if NavModel._support_schema_cache is not _UNSET:
            return NavModel._support_schema_cache

        cols = {c.lower(): c for c in NavModel._get_table_columns('Support_Team_Page_Rights')}
        if not cols:
            NavModel._support_schema_cache = None
            return None

        def pick(*candidates):
            for cand in candidates:
                if cand.lower() in cols:
                    return cols[cand.lower()]
            return None

        schema = {
            'user_col': pick('fk_userId', 'fk_userid', 'userId', 'userid', 'user_id'),
            'webpage_col': pick('fk_webpageId', 'fk_webpageid', 'fk_pageId', 'fk_pageid', 'webpageId', 'webpageid', 'pageId', 'pageid'),
            'allow_view_col': pick('AllowView', 'allowview', 'Allow_Search', 'AllowSearch', 'allow_search', 'search'),
            'allow_add_col': pick('AllowAdd', 'allowadd'),
            'allow_update_col': pick('AllowUpdate', 'allowupdate'),
            'allow_delete_col': pick('AllowDelete', 'allowdelete'),
        }
        if not schema.get('user_col') or not schema.get('webpage_col'):
            NavModel._support_schema_cache = None
            return None
        NavModel._support_schema_cache = schema
        return schema

    @staticmethod
    def _normalize_caption(caption):
        if caption is None:
            return ''
        # Collapse any whitespace runs to a single space (DB captions sometimes have extra spaces).
        return " ".join(str(caption).strip().split())

    @staticmethod
    def _get_user_role_ids(user_id):
        role_ids = set()
        try:
            r = DB.fetch_one("SELECT fk_roleId FROM UM_Users_Mst WHERE pk_userId = ?", [str(user_id)])
            if r and r.get('fk_roleId') is not None:
                role_ids.add(str(r['fk_roleId']))
        except Exception:
            pass

        try:
            rows = DB.fetch_all("SELECT fk_roleId FROM UM_UsersRole_Dtls WHERE fk_userId = ?", [str(user_id)])
            for row in rows:
                if row.get('fk_roleId') is not None:
                    role_ids.add(str(row['fk_roleId']))
        except Exception:
            # Some DBs may not use UM_UsersRole_Dtls (single-role only).
            pass

        return [rid for rid in role_ids if str(rid).strip()]

    @staticmethod
    def _get_user_login_role(user_id):
        uid = str(user_id)
        def _load():
            try:
                row = DB.fetch_one("""
                    SELECT U.loginname, R.rolename
                    FROM UM_Users_Mst U
                    LEFT JOIN UM_Role_Mst R ON U.fk_roleId = R.pk_roleId
                    WHERE U.pk_userId = ?
                """, [uid])
                return row or {}
            except Exception:
                return {}
        return cached_call(auth_cache, ('user_login_role', uid), 120.0, _load)

    @staticmethod
    def _is_super_admin(user_id):
        info = NavModel._get_user_login_role(user_id)
        login = (info.get('loginname') or '').strip().lower()
        # Strictly only hauadmin and rsingh1 get "Full Rights" regardless of anything else.
        return login in {'hauadmin', 'rsingh1'}

    @staticmethod
    def _is_global_access_user(user_id):
        # Some users (e.g., super admin / software manager) have rights across all colleges in live.
        # We infer this from login/role to avoid depending on location-scoped mappings.
        info = NavModel._get_user_login_role(user_id)
        login = (info.get('loginname') or '').strip().lower()
        role = (info.get('rolename') or '').strip().upper()

        if login in {'hauadmin', 'rsingh1'}:
            return True

        global_role_tokens = [
            'SUPER ADMIN',
            'SOFTWARE MANAGER',
            'MIS ADMIN',
        ]
        if any(tok in role for tok in global_role_tokens):
            return True

        # Support team rights imply cross-college access in many live deployments.
        try:
            schema = NavModel._detect_support_team_schema()
            if schema and schema.get('user_col'):
                c = DB.fetch_scalar(
                    f"SELECT COUNT(*) FROM Support_Team_Page_Rights WHERE [{schema['user_col']}] = ?",
                    [str(user_id)]
                )
            else:
                # Try common variants if schema detection isn't available.
                c = 0
                for col in ('fk_userId', 'fk_userid', 'userId', 'userid', 'user_id'):
                    try:
                        c = DB.fetch_scalar(f"SELECT COUNT(*) FROM Support_Team_Page_Rights WHERE [{col}] = ?", [str(user_id)])
                        break
                    except Exception:
                        continue
            if c and int(c) > 0:
                return True
        except Exception:
            pass

        return False

    @staticmethod
    def _support_team_rights_rows(user_id):
        # Optional table present in some DBs; grants global rights for support users.
        schema = NavModel._detect_support_team_schema()
        if not schema or not schema.get('user_col') or not schema.get('webpage_col'):
            return []

        user_col = schema['user_col']
        webpage_col = schema['webpage_col']
        allow_view_col = schema.get('allow_view_col')
        allow_add_col = schema.get('allow_add_col')
        allow_update_col = schema.get('allow_update_col')
        allow_delete_col = schema.get('allow_delete_col')

        def allow_expr(col):
            if not col:
                # Some deployments store only the page list for support-team members.
                # Treat presence as full rights.
                return "1"
            return NavModel._truthy_sql(f"ST.[{col}]")

        try:
            for join_col in NavModel._support_join_target():
                query = f"""
                    SELECT
                        M.modulename,
                        M.pk_moduleId as fk_moduleId,
                        W.pk_webpageId,
                        REPLACE(LTRIM(RTRIM(W.menucaption)), '  ', ' ') as PageName,
                        W.parentId,
                        ISNULL(MAX({allow_expr(allow_view_col)}), 0) as AllowView,
                        ISNULL(MAX({allow_expr(allow_add_col)}), 0) as AllowAdd,
                        ISNULL(MAX({allow_expr(allow_update_col)}), 0) as AllowUpdate,
                        ISNULL(MAX({allow_expr(allow_delete_col)}), 0) as AllowDelete
                    FROM Support_Team_Page_Rights ST
                    INNER JOIN UM_WebPage_Mst W ON ST.[{webpage_col}] = W.[{join_col}]
                    INNER JOIN UM_Module_Mst M ON W.fk_moduleId = M.pk_moduleId
                    WHERE ST.[{user_col}] = ?
                    GROUP BY M.modulename, M.pk_moduleId, W.pk_webpageId, W.menucaption, W.parentId
                """
                rows = DB.fetch_all(query, [str(user_id)])
                if rows:
                    return rows
            return []
        except Exception:
            return []

    @staticmethod
    def _get_webpages_by_caption(page_caption):
        page_caption = NavModel._normalize_caption(page_caption)
        if not page_caption:
            return []
        try:
            from flask import session
            current_mod_id = session.get('current_module_id')
        except Exception:
            current_mod_id = None
        mod_key = str(current_mod_id) if (current_mod_id and str(current_mod_id).isdigit()) else ''

        def _load():
            sql = """
                SELECT pk_webpageId, fk_moduleId, parentId,
                    REPLACE(REPLACE(REPLACE(REPLACE(LTRIM(RTRIM(menucaption)), CHAR(9), ' '), '  ', ' '), '  ', ' '), '  ', ' ') as PageName
                FROM UM_WebPage_Mst
                WHERE REPLACE(REPLACE(REPLACE(REPLACE(LTRIM(RTRIM(menucaption)), CHAR(9), ' '), '  ', ' '), '  ', ' '), '  ', ' ') = ?
            """
            if mod_key:
                rows = DB.fetch_all(sql + " AND fk_moduleId = ? ORDER BY ISNULL(activestatus, 0) DESC, pk_webpageId DESC", [page_caption, int(mod_key)])
                if rows:
                    return rows
            return DB.fetch_all(sql + " ORDER BY ISNULL(activestatus, 0) DESC, pk_webpageId DESC", [page_caption])

        return cached_call(auth_cache, ('webpages_by_cap', mod_key, page_caption.lower()), 300.0, _load)

    @staticmethod
    def _get_webpage_by_caption(page_caption):
        rows = NavModel._get_webpages_by_caption(page_caption)
        return rows[0] if rows else None

    @staticmethod
    def get_assigned_locations(user_id):
        uid = str(user_id)
        def _load():
            query = """
            SELECT DISTINCT L.pk_locid as id, L.locname as name
            FROM UM_UserModuleDetails UD
            INNER JOIN Location_Mst L ON UD.fk_locid = L.pk_locid
            WHERE UD.fk_userId = ?
            ORDER BY L.locname
            """
            rows = DB.fetch_all(query, [uid])
            if rows and not NavModel._is_global_access_user(uid):
                return rows
            return DB.fetch_all("SELECT pk_locid as id, locname as name FROM Location_Mst ORDER BY locname")
        return cached_call(auth_cache, ('assigned_locs', uid), 120.0, _load)

    @staticmethod
    def get_assigned_module_ids(user_id, loc_id):
        """Return the set of module IDs explicitly assigned to this user at loc_id via UM_UserModuleDetails."""
        loc_id = str(loc_id)
        is_global = NavModel._is_global_access_user(user_id)
        if is_global:
            rows = DB.fetch_all(
                "SELECT DISTINCT fk_moduleId FROM UM_UserModuleDetails WHERE fk_userId = ? AND fk_moduleId IS NOT NULL",
                [str(user_id)]
            )
        else:
            rows = DB.fetch_all(
                "SELECT DISTINCT fk_moduleId FROM UM_UserModuleDetails WHERE fk_userId = ? AND fk_locid = ? AND fk_moduleId IS NOT NULL",
                [str(user_id), loc_id]
            )
        mod_ids = {str(r['fk_moduleId']) for r in rows if r.get('fk_moduleId') is not None}
        # Include any modules granted via Support_Team_Page_Rights if present.
        for r in NavModel._support_team_rights_rows(user_id):
            if r.get('AllowView') and r.get('fk_moduleId') is not None:
                mod_ids.add(str(r['fk_moduleId']))
        return mod_ids

    @staticmethod
    def get_user_modules(user_id, loc_id):
        uid, lid = str(user_id), str(loc_id)
        def _load():
            if NavModel._is_super_admin(uid):
                return DB.fetch_all("""
                    SELECT DISTINCT M.pk_moduleId, M.modulename, M.remarks as moduledescription
                    FROM UM_Module_Mst M
                    INNER JOIN UM_WebPage_Mst W ON W.fk_moduleId = M.pk_moduleId
                    WHERE W.activestatus = 1
                    ORDER BY M.modulename
                """)

            module_ids = sorted(NavModel.get_assigned_module_ids(uid, lid))
            if not module_ids:
                rights = NavModel.get_user_page_rights(uid, lid)
                module_ids = sorted({str(r.get('fk_moduleId')) for r in rights if r.get('AllowView') and r.get('fk_moduleId') is not None})
            if not module_ids:
                return []

            placeholders = ",".join(["?"] * len(module_ids))
            q = f"""
                SELECT pk_moduleId, modulename, remarks as moduledescription
                FROM UM_Module_Mst
                WHERE pk_moduleId IN ({placeholders})
                ORDER BY modulename
            """
            return DB.fetch_all(q, module_ids)
        return cached_call(auth_cache, ('user_modules', uid, lid), 120.0, _load)

    @staticmethod
    def get_all_fin_years():
        """Fetches all financial years formatted as '2025-2026' derived cleanly from date1/date2."""
        return cached_call(data_cache, ('all_fin_years',), 300.0, lambda: DB.fetch_all("""
            SELECT pk_finid as id,
                   CASE WHEN date1 IS NOT NULL AND date2 IS NOT NULL
                        THEN CAST(YEAR(date1) AS varchar) + '-' + CAST(YEAR(date2) AS varchar)
                        ELSE CAST(Lyear - 1 AS varchar) + '-' + CAST(Lyear AS varchar)
                   END as name
            FROM SAL_Financial_Year
            WHERE date1 IS NOT NULL OR Lyear IS NOT NULL
            ORDER BY ISNULL(date1, CAST(CAST(Lyear AS varchar) + '-04-01' AS date)) DESC, orderno DESC
        """))

    @staticmethod
    def get_years():
        """Returns distinct calendar year values for selection."""
        return cached_call(data_cache, ('sal_years',), 300.0, lambda: DB.fetch_all("""
            SELECT DISTINCT
                   CASE WHEN date2 IS NOT NULL THEN YEAR(date2) ELSE Lyear END as id,
                   CAST(CASE WHEN date2 IS NOT NULL THEN YEAR(date2) ELSE Lyear END AS varchar) as name
            FROM SAL_Financial_Year
            WHERE date2 IS NOT NULL OR (Lyear IS NOT NULL AND Lyear >= 1990)
            ORDER BY id DESC
        """))

    @staticmethod
    def get_current_fin_year():
        """Fetches the active financial year details with normalized Lyear from date2."""
        def _load():
            query = "SELECT TOP 1 pk_finid, Lyear, date1, date2 FROM SAL_Financial_Year WHERE active = 'Y' ORDER BY date1 DESC, orderno DESC"
            res = DB.fetch_one(query)
            if not res:
                curr_yr = datetime.now().year
                return {'pk_finid': None, 'Lyear': curr_yr, 'date1': datetime(curr_yr, 4, 1), 'date2': datetime(curr_yr+1, 3, 31)}
            if res.get('date2') is not None and hasattr(res['date2'], 'year'):
                res['Lyear'] = int(res['date2'].year)
            return res
        return cached_call(data_cache, ('curr_fin_year',), 300.0, _load)

    @staticmethod
    def get_user_page_rights(user_id, loc_id):
        uid, lid = str(user_id), str(loc_id)
        return cached_call(auth_cache, ('user_page_rights', uid, lid), 120.0, lambda: NavModel._load_user_page_rights(uid, lid))

    @staticmethod
    def _load_user_page_rights(user_id, loc_id):
        loc_id = str(loc_id)
        is_super = NavModel._is_super_admin(user_id)

        # --- SUPER ADMIN OVERRIDE ---
        if is_super:
            # Grant full rights to ALL active pages for super admins.
            query_all = """
            SELECT 
                M.modulename,
                M.pk_moduleId as fk_moduleId,
                W.pk_webpageId,
                REPLACE(LTRIM(RTRIM(W.menucaption)), '  ', ' ') as PageName,
                W.parentId,
                1 as AllowView,
                1 as AllowAdd,
                1 as AllowUpdate,
                1 as AllowDelete
            FROM UM_WebPage_Mst W
            INNER JOIN UM_Module_Mst M ON W.fk_moduleId = M.pk_moduleId
            WHERE W.activestatus = 1
            """
            rows = DB.fetch_all(query_all)
            for r in rows:
                r['PageName'] = NavModel._normalize_caption(r.get('PageName'))
            return rows

        # --- User-specific rights (strictly location-scoped for non-global users) ---
        # NOTE: Do NOT filter W.activestatus = 1 here! In HAU's UM_WebPage_Mst, tabbed leaf pages
        # (e.g. HOD Approval, Course Offer (By HOD), Student Marks Entry(PG/PHD) By Teacher,
        # Student Attendance PG, etc.) have activestatus = 0 while their parent container has 1.
        is_global = NavModel._is_global_access_user(user_id)
        assigned_mod_ids = NavModel.get_assigned_module_ids(user_id, loc_id)
        query_user = f"""
        SELECT 
        M.modulename,
        M.pk_moduleId as fk_moduleId,
        W.pk_webpageId,
        REPLACE(LTRIM(RTRIM(W.menucaption)), '  ', ' ') as PageName,
        W.parentId,
        ISNULL(MAX({NavModel._truthy_sql('UP.AllowView')}), 0) as AllowView,
        ISNULL(MAX({NavModel._truthy_sql('UP.AllowAdd')}), 0) as AllowAdd,
        ISNULL(MAX({NavModel._truthy_sql('UP.AllowUpdate')}), 0) as AllowUpdate,
        ISNULL(MAX({NavModel._truthy_sql('UP.AllowDelete')}), 0) as AllowDelete
        FROM UM_UserPageRights UP
        INNER JOIN UM_UserModuleDetails UD ON UP.fk_usermoddetailId = UD.pk_usermoddetailId
        INNER JOIN UM_WebPage_Mst W ON UP.fk_webpageId = W.pk_webpageId
        INNER JOIN UM_Module_Mst M ON W.fk_moduleId = M.pk_moduleId
        WHERE UD.fk_userId = ? {'' if is_global else 'AND UD.fk_locid = ?'}
        GROUP BY M.modulename, M.pk_moduleId, W.pk_webpageId, W.menucaption, W.parentId
        """
        user_params = [str(user_id)] + ([] if is_global else [loc_id])
        user_rows = DB.fetch_all(query_user, user_params)

        # If a module IS explicitly assigned to this user at loc_id (UM_UserModuleDetails),
        # but has <= 1 page row attached at loc_id (e.g. HOD has Student Attendance / Exam assigned
        # at home campus VC-3 with 0/container-only rows while their leaf rights live under VC-49),
        # inherit the user's own UM_UserPageRights for that same assigned module across their locations.
        if not is_global and assigned_mod_ids:
            counts_by_mod = {}
            for ur in user_rows:
                if ur.get('AllowView'):
                    mid_s = str(ur.get('fk_moduleId'))
                    counts_by_mod[mid_s] = counts_by_mod.get(mid_s, 0) + 1
            sparse_mods = sorted([m for m in assigned_mod_ids if counts_by_mod.get(m, 0) <= 1])
            if sparse_mods:
                ph_m = ",".join(["?"] * len(sparse_mods))
                fallback_rows = DB.fetch_all(f"""
                    SELECT
                        M.modulename,
                        M.pk_moduleId as fk_moduleId,
                        W.pk_webpageId,
                        REPLACE(LTRIM(RTRIM(W.menucaption)), '  ', ' ') as PageName,
                        W.parentId,
                        ISNULL(MAX({NavModel._truthy_sql('UP.AllowView')}), 0) as AllowView,
                        ISNULL(MAX({NavModel._truthy_sql('UP.AllowAdd')}), 0) as AllowAdd,
                        ISNULL(MAX({NavModel._truthy_sql('UP.AllowUpdate')}), 0) as AllowUpdate,
                        ISNULL(MAX({NavModel._truthy_sql('UP.AllowDelete')}), 0) as AllowDelete
                    FROM UM_UserPageRights UP
                    INNER JOIN UM_UserModuleDetails UD ON UP.fk_usermoddetailId = UD.pk_usermoddetailId
                    INNER JOIN UM_WebPage_Mst W ON UP.fk_webpageId = W.pk_webpageId
                    INNER JOIN UM_Module_Mst M ON W.fk_moduleId = M.pk_moduleId
                    WHERE UD.fk_userId = ? AND W.fk_moduleId IN ({ph_m})
                    GROUP BY M.modulename, M.pk_moduleId, W.pk_webpageId, W.menucaption, W.parentId
                """, [str(user_id)] + sparse_mods)
                user_rows = user_rows + fallback_rows

        # --- Role-specific default rights (strictly scoped to user's assigned modules at loc_id) ---
        role_rows = []
        role_ids = NavModel._get_user_role_ids(user_id)
        if role_ids:
            role_placeholders = ",".join(["?"] * len(role_ids))
            mod_filter_sql = ""
            role_params = list(role_ids)
            if assigned_mod_ids:
                mod_list = sorted(assigned_mod_ids)
                mod_placeholders = ",".join(["?"] * len(mod_list))
                mod_filter_sql = f" AND W.fk_moduleId IN ({mod_placeholders})"
                role_params.extend(mod_list)
            query_role = f"""
                SELECT
                    M.modulename,
                    M.pk_moduleId as fk_moduleId,
                    W.pk_webpageId,
                    REPLACE(LTRIM(RTRIM(W.menucaption)), '  ', ' ') as PageName,
                    W.parentId,
                    ISNULL(MAX({NavModel._truthy_sql('RP.AllowView')}), 0) as AllowView,
                    ISNULL(MAX({NavModel._truthy_sql('RP.AllowAdd')}), 0) as AllowAdd,
                    ISNULL(MAX({NavModel._truthy_sql('RP.AllowUpdate')}), 0) as AllowUpdate,
                    ISNULL(MAX({NavModel._truthy_sql('RP.AllowDelete')}), 0) as AllowDelete
                FROM UM_RolePage_Rights RP
                INNER JOIN UM_RoleModule_Details RMD ON RP.fk_rolemodid = RMD.pk_rolemodid
                INNER JOIN UM_WebPage_Mst W ON RP.fk_webpageId = W.pk_webpageId
                INNER JOIN UM_Module_Mst M ON W.fk_moduleId = M.pk_moduleId
                WHERE RMD.fk_roleId IN ({role_placeholders}){mod_filter_sql}
                  AND W.fk_moduleId <> 30
                GROUP BY M.modulename, M.pk_moduleId, W.pk_webpageId, W.menucaption, W.parentId
            """
            role_rows = DB.fetch_all(query_role, role_params)

        # --- Merge (role rights + user rights) with user taking precedence via MAX semantics ---
        merged = {}
        support_rows = NavModel._support_team_rights_rows(user_id)
        for r in (support_rows + role_rows + user_rows):
            key = (str(r.get('fk_moduleId')), str(r.get('pk_webpageId')))
            if key not in merged:
                merged[key] = r
            else:
                merged[key]['AllowView'] = max(int(merged[key].get('AllowView') or 0), int(r.get('AllowView') or 0))
                merged[key]['AllowAdd'] = max(int(merged[key].get('AllowAdd') or 0), int(r.get('AllowAdd') or 0))
                merged[key]['AllowUpdate'] = max(int(merged[key].get('AllowUpdate') or 0), int(r.get('AllowUpdate') or 0))
                merged[key]['AllowDelete'] = max(int(merged[key].get('AllowDelete') or 0), int(r.get('AllowDelete') or 0))

        # --- TRANSACTION PAGE OVERRIDES (ONLY when user actually has Establishment ID 72 assigned) ---
        if '72' in assigned_mod_ids:
            transaction_pages = [
                'Employee Demographic Details', 'Employee Document Details', 'Education Qualification Details',
                'Employee Permission of Qualification Details', 'Employee Family Details',
                'Employee Nominee Details', 'Employee Books Details', 'LTC Detail', 'Earned Leave Details',
                'Employee Previous Job Details', 'Employee Foreign Visit Details', 'Employee Training Details',
                'Employee Departmental Exam Details', 'Employee Service Verification Details',
                'Disciplinary Action/Reward Details', 'Employee Loan Details', 'Employee Book Grant Amount Details',
                'Employee Bonus Amount Details', 'SAR/ACR Admin Transaction', 'Employee First Appointment Details',
                'Emp Increment Payrevision', 'Employee Promotion/Financial Up-gradation', 'Employee No-Dues Detail',
                'Appointing Authority', 'Controlling DDO Department Reliving', 'Controlling DDO Department Joining',
                'Non Teaching Employee Promotion Verification', 'Non Teaching Employee Promotion Approval',
                'Non Teaching VC Promotion Approval'
            ]
            for p_name in transaction_pages:
                merged[('72', p_name)] = {
                    'modulename': 'Establishment', 'fk_moduleId': 72, 'pk_webpageId': p_name,
                    'PageName': p_name, 'parentId': 0, 'AllowView': 1, 'AllowAdd': 1, 'AllowUpdate': 1, 'AllowDelete': 1
                }

        rows = list(merged.values())
        for r in rows:
            r['PageName'] = NavModel._normalize_caption(r.get('PageName'))
        return rows

    @staticmethod
    def check_permission(user_id, loc_id, page_caption):
        if page_caption in [
            'Marital Status Master', 'Funds Sponsor Master', 'ExamType Master', 
            'Designation Category', 'Employee Master Scheme Wise'
        ]:
            return {'AllowView': 1, 'AllowAdd': 1, 'AllowUpdate': 1, 'AllowDelete': 1}

        if NavModel._is_super_admin(user_id):
            return {'AllowView': 1, 'AllowAdd': 1, 'AllowUpdate': 1, 'AllowDelete': 1}

        try:
            from flask import session
            cur_mod = str(session.get('current_module_id') or '')
        except Exception:
            cur_mod = ''

        ckey = ('check_perm_v1', str(user_id), str(loc_id), cur_mod, NavModel._normalize_caption(page_caption).lower())
        return cached_call(
            auth_cache, ckey, 180.0,
            lambda: NavModel._check_permission_uncached(user_id, loc_id, page_caption),
        )

    @staticmethod
    def _check_permission_uncached(user_id, loc_id, page_caption):
        loc_id = str(loc_id)

        pages = NavModel._get_webpages_by_caption(page_caption)
        if not pages:
            return None
        page = pages[0]
        page_ids = [str(p['pk_webpageId']) for p in pages]
        pid_ph = ",".join(["?"] * len(page_ids))

        # 1) Try user-specific rights for this location (across any duplicate webpage IDs sharing the caption).
        query_user = f"""
            SELECT
                MAX({NavModel._truthy_sql('UP.AllowView')}) as AllowView,
                MAX({NavModel._truthy_sql('UP.AllowAdd')}) as AllowAdd,
                MAX({NavModel._truthy_sql('UP.AllowUpdate')}) as AllowUpdate,
                MAX({NavModel._truthy_sql('UP.AllowDelete')}) as AllowDelete
            FROM UM_UserPageRights UP
            INNER JOIN UM_UserModuleDetails UD ON UP.fk_usermoddetailId = UD.pk_usermoddetailId
            WHERE UD.fk_userId = ? AND UD.fk_locid = ? AND UP.fk_webpageId IN ({pid_ph})
        """
        user_perm = DB.fetch_one(query_user, [str(user_id), loc_id] + page_ids)
        if user_perm and user_perm.get('AllowView') is not None:
            return user_perm

        # 1b) For global-access users OR when the page's module is assigned to this user at loc_id,
        # allow per-user rights for that same module from any assigned location.
        assigned_mod_ids = NavModel.get_assigned_module_ids(user_id, loc_id)
        page_mod_id = str(page.get('fk_moduleId') or '')
        if NavModel._is_global_access_user(user_id) or (page_mod_id and page_mod_id in assigned_mod_ids):
            query_any_loc = f"""
                SELECT
                    MAX({NavModel._truthy_sql('UP.AllowView')}) as AllowView,
                    MAX({NavModel._truthy_sql('UP.AllowAdd')}) as AllowAdd,
                    MAX({NavModel._truthy_sql('UP.AllowUpdate')}) as AllowUpdate,
                    MAX({NavModel._truthy_sql('UP.AllowDelete')}) as AllowDelete
                FROM UM_UserPageRights UP
                INNER JOIN UM_UserModuleDetails UD ON UP.fk_usermoddetailId = UD.pk_usermoddetailId
                WHERE UD.fk_userId = ? AND UP.fk_webpageId IN ({pid_ph})
            """
            any_loc_perm = DB.fetch_one(query_any_loc, [str(user_id)] + page_ids)
            if any_loc_perm and any_loc_perm.get('AllowView') is not None:
                return any_loc_perm

        # 2) Fallback to role-based rights (only if the page's module is assigned to this user at loc_id).
        # Security (OWASP A01): Module 30 (User Management) MUST enforce explicit UM_UserPageRights
        # (never implicitly escalate Module Admins via UM_RolePage_Rights into User Master).
        if assigned_mod_ids and page_mod_id and page_mod_id not in assigned_mod_ids:
            return {'AllowView': 0, 'AllowAdd': 0, 'AllowUpdate': 0, 'AllowDelete': 0}

        role_ids = [] if page_mod_id == '30' else NavModel._get_user_role_ids(user_id)
        if not role_ids:
            # Try support-team table as final fallback.
            try:
                schema = NavModel._detect_support_team_schema()
                if not schema or not schema.get('user_col') or not schema.get('webpage_col'):
                    return {'AllowView': 0, 'AllowAdd': 0, 'AllowUpdate': 0, 'AllowDelete': 0}

                def allow_expr(col):
                    if not col:
                        return "1"
                    return NavModel._truthy_sql(f"ST.[{col}]")

                for join_col in NavModel._support_join_target():
                    q = f"""
                        SELECT
                            MAX({allow_expr(schema.get('allow_view_col'))}) as AllowView,
                            MAX({allow_expr(schema.get('allow_add_col'))}) as AllowAdd,
                            MAX({allow_expr(schema.get('allow_update_col'))}) as AllowUpdate,
                            MAX({allow_expr(schema.get('allow_delete_col'))}) as AllowDelete
                        FROM Support_Team_Page_Rights ST
                        INNER JOIN UM_WebPage_Mst W ON ST.[{schema['webpage_col']}] = W.[{join_col}]
                        WHERE ST.[{schema['user_col']}] = ? AND W.pk_webpageId IN ({pid_ph})
                    """
                    st_perm = DB.fetch_one(q, [str(user_id)] + page_ids)
                    if st_perm and st_perm.get('AllowView') is not None:
                        return st_perm
            except Exception:
                pass
            return {'AllowView': 0, 'AllowAdd': 0, 'AllowUpdate': 0, 'AllowDelete': 0}

        role_placeholders = ",".join(["?"] * len(role_ids))
        params = list(role_ids)

        query_role = f"""
            SELECT
                ISNULL(MAX({NavModel._truthy_sql('RP.AllowView')}), 0) as AllowView,
                ISNULL(MAX({NavModel._truthy_sql('RP.AllowAdd')}), 0) as AllowAdd,
                ISNULL(MAX({NavModel._truthy_sql('RP.AllowUpdate')}), 0) as AllowUpdate,
                ISNULL(MAX({NavModel._truthy_sql('RP.AllowDelete')}), 0) as AllowDelete
            FROM UM_RolePage_Rights RP
            INNER JOIN UM_RoleModule_Details RMD ON RP.fk_rolemodid = RMD.pk_rolemodid
            WHERE RMD.fk_roleId IN ({role_placeholders})
              AND RP.fk_webpageId IN ({pid_ph})
        """
        perm = DB.fetch_one(query_role, params + page_ids)
        if perm:
            return perm

        # Final fallback: support-team table.
        try:
            schema = NavModel._detect_support_team_schema()
            if not schema or not schema.get('user_col') or not schema.get('webpage_col'):
                return {'AllowView': 0, 'AllowAdd': 0, 'AllowUpdate': 0, 'AllowDelete': 0}

            def allow_expr(col):
                if not col:
                    return "1"
                return NavModel._truthy_sql(f"ST.[{col}]")

            for join_col in NavModel._support_join_target():
                q = f"""
                    SELECT
                        MAX({allow_expr(schema.get('allow_view_col'))}) as AllowView,
                        MAX({allow_expr(schema.get('allow_add_col'))}) as AllowAdd,
                        MAX({allow_expr(schema.get('allow_update_col'))}) as AllowUpdate,
                        MAX({allow_expr(schema.get('allow_delete_col'))}) as AllowDelete
                    FROM Support_Team_Page_Rights ST
                    INNER JOIN UM_WebPage_Mst W ON ST.[{schema['webpage_col']}] = W.[{join_col}]
                    WHERE ST.[{schema['user_col']}] = ? AND W.pk_webpageId IN ({pid_ph})
                """
                st_perm = DB.fetch_one(q, [str(user_id)] + page_ids)
                if st_perm and st_perm.get('AllowView') is not None:
                    return st_perm
        except Exception:
            pass

        return {'AllowView': 0, 'AllowAdd': 0, 'AllowUpdate': 0, 'AllowDelete': 0}

    @staticmethod
    def get_natures():
        return cached_call(
            data_cache, ('nav_natures',), 300.0,
            lambda: DB.fetch_all("SELECT pk_natureid as id, nature as name FROM SAL_Nature_Mst ORDER BY nature")
        )
