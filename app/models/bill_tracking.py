from datetime import datetime
from app.db import DB
from app.security import safe_int, safe_float, safe_str, safe_date_iso


class BillTrackingModel:
    """Data access layer for Bill Tracking (Module 82) backed by live HAU Acct_* / BMS_* tables."""

    # ------------------------------------------------------------------
    # DASHBOARD CHARTS (2 LIVE HIGHCHARTS CARDS ON Admin_Home.aspx?MID=ODI=)
    # ------------------------------------------------------------------
    @staticmethod
    def get_default_dashboard_fin_id():
        from app.cache import data_cache, cached_call
        def _load():
            row = DB.fetch_one("""
                SELECT TOP 1 B.Fk_FinId AS id
                FROM Acct_Bill_Master B
                INNER JOIN SAL_Financial_Year FY ON B.Fk_FinId = FY.pk_finid
                ORDER BY FY.date1 DESC
            """)
            if row:
                return row['id']
            return BillTrackingModel.get_active_fin_year()['id']
        return cached_call(data_cache, ('bt_default_fin_id',), 180.0, _load)

    @staticmethod
    def get_user_default_ddo(user_id=None, loc_id=None):
        if loc_id is None:
            try:
                from flask import has_request_context, session as _sess
                if has_request_context():
                    loc_id = _sess.get('selected_loc') or ''
            except Exception:
                loc_id = ''
        if loc_id:
            ddo = DB.fetch_scalar("""
                SELECT TOP 1 fk_ddoid FROM DDO_Loc_Mapping
                WHERE fk_locid = ? AND ISNULL(fk_ddoid, '') <> ''
            """, [safe_str(loc_id, 30)])
            if ddo:
                return ddo
        if user_id:
            ddo = DB.fetch_scalar("""
                SELECT TOP 1 E.fk_ddoid FROM UM_Users_Mst U
                INNER JOIN SAL_Employee_Mst E ON U.fk_empId = E.pk_empid
                WHERE U.pk_userId = ? AND ISNULL(E.fk_ddoid, '') <> ''
            """, [safe_str(user_id, 30)])
            if ddo:
                return ddo
        return DB.fetch_scalar("SELECT TOP 1 pk_ddoid FROM DDO_Mst WHERE Description = 'Comptroller'") or 'VC-37'

    @staticmethod
    def get_dashboard_bill_details(fin_id='', ddo_id='', sector_id='', month=''):
        from app.cache import data_cache, cached_call
        ckey = ('bt_dash_bill_details', str(fin_id), str(ddo_id), str(sector_id), str(month))
        def _load():
            where, params = "WHERE 1=1", []
            if fin_id:
                where += " AND B.Fk_FinId = ?"
                params.append(fin_id)
            if ddo_id:
                where += " AND B.Fk_ddoId = ?"
                params.append(ddo_id)
            if sector_id:
                where += " AND ISNULL(B.Fk_SectorId, 1) = ?"
                params.append(safe_int(sector_id, 1))
            if month:
                where += " AND MONTH(B.BillDate) = ?"
                params.append(safe_int(month, 0))
            rows = DB.fetch_all(f"""
                SELECT ISNULL(BT.Billtype, 'Other') AS bill_type, COUNT(*) AS cnt
                FROM Acct_Bill_Master B
                LEFT JOIN Acct_BillType_Mst BT ON B.Fk_BillTypeId = BT.pk_billTypeId
                {where}
                GROUP BY ISNULL(BT.Billtype, 'Other')
                ORDER BY bill_type ASC
            """, params)
            return {
                'categories': [r['bill_type'] for r in rows],
                'counts': [int(r['cnt'] or 0) for r in rows],
            }
        return cached_call(data_cache, ckey, 90.0, _load)

    @staticmethod
    def get_dashboard_bill_process(fin_id='', ddo_id='', sector_id='', bill_type_id=''):
        from app.cache import data_cache, cached_call
        ckey = ('bt_dash_bill_process', str(fin_id), str(ddo_id), str(sector_id), str(bill_type_id))
        def _load():
            where, params = "WHERE 1=1", []
            if fin_id:
                where += " AND B.Fk_FinId = ?"
                params.append(fin_id)
            if ddo_id:
                where += " AND B.Fk_ddoId = ?"
                params.append(ddo_id)
            if sector_id:
                where += " AND ISNULL(B.Fk_SectorId, 1) = ?"
                params.append(safe_int(sector_id, 1))
            if bill_type_id:
                where += " AND B.Fk_BillTypeId = ?"
                params.append(safe_int(bill_type_id, 0))
            r = DB.fetch_one(f"""
                SELECT
                    SUM(CASE WHEN ISNULL(B.IsBillSubmit, 0) = 1 THEN 1 ELSE 0 END) AS submitted,
                    SUM(CASE WHEN ISNULL(B.IsBillSubmit, 0) = 0 THEN 1 ELSE 0 END) AS pendings,
                    SUM(CASE WHEN ISNULL(B.IsBillSubmit, 0) = 1 AND ISNULL(B.IsReject, 0) = 0 AND ISNULL(B.IsSenttoAcc, 0) = 0 AND IA.fk_billId IS NOT NULL THEN 1 ELSE 0 END) AS internal_aud,
                    SUM(CASE WHEN ISNULL(B.IsBillSubmit, 0) = 1 AND ISNULL(B.IsReject, 0) = 0 AND ISNULL(B.IsSenttoAcc, 0) = 0 AND EA.Fk_BillId IS NOT NULL THEN 1 ELSE 0 END) AS external_aud,
                    SUM(CASE WHEN ISNULL(B.IsReject, 0) = 1 THEN 1 ELSE 0 END) AS rejected,
                    SUM(CASE WHEN ISNULL(B.IsSenttoAcc, 0) = 1 THEN 1 ELSE 0 END) AS sent_to_acct
                FROM Acct_Bill_Master B
                LEFT JOIN (
                    SELECT DISTINCT fk_billId FROM Acct_BillApproval_Detail WHERE ApprovedStatus = 'P'
                ) IA ON IA.fk_billId = B.Pk_BillId
                LEFT JOIN (
                    SELECT DISTINCT Fk_BillId FROM Acct_AuditorApproval_Details WHERE BillStatus = 'P'
                ) EA ON EA.Fk_BillId = B.Pk_BillId
                {where}
            """, params) or {}
            cats = ['Submitted', 'Pendings', 'InternalAuditor', 'ExternalAuditor', 'Rejected', 'SentToAccount']
            vals = [
                int(r.get('submitted') or 0),
                int(r.get('pendings') or 0),
                int(r.get('internal_aud') or 0),
                int(r.get('external_aud') or 0),
                int(r.get('rejected') or 0),
                int(r.get('sent_to_acct') or 0),
            ]
            return {'categories': cats, 'counts': vals}
        return cached_call(data_cache, ckey, 90.0, _load)

    @staticmethod
    def search_users(q='', limit=100):
        q = safe_str(q, 80)
        if q:
            return DB.fetch_all(f"""
                SELECT TOP {int(limit)} U.pk_userId AS id, U.loginname,
                       U.loginname + CASE WHEN ISNULL(U.name, '') <> '' THEN ' - ' + U.name ELSE '' END AS name,
                       ISNULL(U.name, U.loginname) AS emp_name
                FROM UM_Users_Mst U
                WHERE ISNULL(U.active, 1) = 1 AND (U.loginname LIKE ? OR ISNULL(U.name, '') LIKE ?)
                ORDER BY U.loginname
            """, [f'%{q}%', f'%{q}%'])
        return DB.fetch_all(f"""
            SELECT TOP {int(limit)} U.pk_userId AS id, U.loginname,
                   U.loginname + CASE WHEN ISNULL(U.name, '') <> '' THEN ' - ' + U.name ELSE '' END AS name,
                   ISNULL(U.name, U.loginname) AS emp_name
            FROM UM_Users_Mst U WHERE ISNULL(U.active, 1) = 1 ORDER BY U.loginname
        """)

    @staticmethod
    def get_user_approval_level_ids(user_id):
        uid = safe_str(user_id, 25)
        if not uid:
            return []
        return [
            int(r['Fk_appId']) for r in DB.fetch_all("""
                SELECT DISTINCT UM.Fk_appId
                FROM Acct_ApprovalLevel_UserMapping UM
                INNER JOIN Acct_ApprovalLevel_Master AM ON UM.Fk_appId = AM.Pk_Id
                WHERE UM.Fk_UserId = ? AND ISNULL(UM.IsActive, 1) = 1 AND ISNULL(AM.IsActive, 1) = 1
            """, [uid]) if r.get('Fk_appId') is not None
        ]

    @staticmethod
    def get_user_auditor_ids(user_id, auditor_type=None):
        uid = safe_str(user_id, 25)
        if not uid:
            return []
        if auditor_type:
            rows = DB.fetch_all(
                "SELECT Pk_auditorId FROM Acct_Auditor_Mst WHERE Fk_userId = ? AND AuditorType = ? AND ISNULL(IsActive, 1) = 1",
                [uid, safe_str(auditor_type, 2).upper()],
            )
        else:
            rows = DB.fetch_all(
                "SELECT Pk_auditorId FROM Acct_Auditor_Mst WHERE Fk_userId = ? AND ISNULL(IsActive, 1) = 1",
                [uid],
            )
        return [int(r['Pk_auditorId']) for r in rows if r.get('Pk_auditorId') is not None]

    @staticmethod
    def get_user_paycell_ids(user_id):
        uid = safe_str(user_id, 25)
        if not uid:
            return []
        ids = [
            int(r['Pk_PayId']) for r in DB.fetch_all(
                "SELECT Pk_PayId FROM Acct_PayCell_Mst WHERE Fk_userId = ? AND ISNULL(IsActive, 1) = 1", [uid]
            ) if r.get('Pk_PayId') is not None
        ]
        if not ids:
            # Accounts PayCell logins (e.g. acc_paycell) share PayCell ID 1
            login = (DB.fetch_scalar("SELECT LOWER(ISNULL(loginname, '')) FROM UM_Users_Mst WHERE pk_userId = ?", [uid]) or '')
            if 'paycell' in login or 'pay_' in login:
                ids = [
                    int(r['Pk_PayId']) for r in DB.fetch_all(
                        "SELECT Pk_PayId FROM Acct_PayCell_Mst WHERE ISNULL(IsActive, 1) = 1"
                    ) if r.get('Pk_PayId') is not None
                ]
        return ids

    @staticmethod
    def is_central_bill_officer(user_id):
        uid = safe_str(user_id, 25)
        if not uid:
            return False
        if BillTrackingModel.get_user_paycell_ids(uid):
            return True
        if BillTrackingModel.get_user_auditor_ids(uid, 'E'):
            return True
        if DB.fetch_scalar("""
            SELECT TOP 1 1
            FROM Acct_ApprovalLevel_UserMapping UM
            INNER JOIN Acct_ApprovalLevel_Master AM ON UM.Fk_appId = AM.Pk_Id
            WHERE UM.Fk_UserId = ? AND ISNULL(UM.IsActive, 1) = 1
              AND (AM.LevelOrder >= 3 OR UPPER(ISNULL(AM.LevelName, '')) LIKE '%RSA%'
                   OR UPPER(ISNULL(AM.LevelName, '')) LIKE '%JD%'
                   OR UPPER(ISNULL(AM.LevelName, '')) LIKE '%GOV%'
                   OR UPPER(ISNULL(AM.LevelName, '')) LIKE '%HAU%')
        """, [uid]):
            return True
        login = (DB.fetch_scalar("SELECT LOWER(ISNULL(loginname, '')) FROM UM_Users_Mst WHERE pk_userId = ?", [uid]) or '')
        return 'comptroller' in login or login in ('hauadmin', 'admin')

    @staticmethod
    def can_user_access_bill(bill_id, user_id, default_ddo_id='', is_admin=False):
        """OWASP A01 / IDOR Guard: Verify logged-in user belongs to this bill's DDO, Creator, or Approval/Audit/PayCell chain."""
        bid = safe_str(bill_id, 40)
        if not bid:
            return False
        if is_admin:
            return True
        uid = safe_str(user_id, 25)
        if not uid:
            return False
        if BillTrackingModel.is_central_bill_officer(uid):
            return True
        b = DB.fetch_one("SELECT Fk_ddoId, fk_APPDDOID, Fk_InsUserId, AuditorId FROM Acct_Bill_Master WHERE Pk_BillId = ?", [bid])
        if not b:
            return False
        if default_ddo_id and (str(b['Fk_ddoId'] or '') == str(default_ddo_id) or str(b['fk_APPDDOID'] or '') == str(default_ddo_id)):
            return True
        if str(b['Fk_InsUserId'] or '') == uid or str(b['AuditorId'] or '') == uid:
            return True
        if DB.fetch_scalar("SELECT TOP 1 1 FROM Acct_BillApproval_Detail WHERE fk_billId = ? AND fk_userId = ?", [bid, uid]):
            return True
        lvl_ids = BillTrackingModel.get_user_approval_level_ids(uid)
        if lvl_ids:
            ph = ','.join('?' for _ in lvl_ids)
            if DB.fetch_scalar(f"SELECT TOP 1 1 FROM Acct_BillApproval_Detail WHERE fk_billId = ? AND fk_appId IN ({ph})", [bid] + lvl_ids):
                return True
        aud_ids = BillTrackingModel.get_user_auditor_ids(uid)
        if aud_ids:
            ph = ','.join('?' for _ in aud_ids)
            if DB.fetch_scalar(f"SELECT TOP 1 1 FROM Acct_AuditorApproval_Details WHERE Fk_BillId = ? AND Fk_AuditorId IN ({ph})", [bid] + aud_ids):
                return True
        pc_ids = BillTrackingModel.get_user_paycell_ids(uid)
        if pc_ids:
            ph = ','.join('?' for _ in pc_ids)
            if DB.fetch_scalar(f"SELECT TOP 1 1 FROM Acct_PayCellApproval_Details WHERE Fk_BillId = ? AND fk_PayId IN ({ph})", [bid] + pc_ids):
                return True
        return False

    @staticmethod
    def get_approval_levels_filtered(ddo_id='', sector_id='', bill_type_id='', with_order=True, user_id=None, is_admin=True):
        where, params = "WHERE ISNULL(A.IsActive, 1) = 1", []
        if ddo_id:
            where += " AND A.Fk_ddoId = ?"
            params.append(ddo_id)
        if sector_id:
            where += " AND ISNULL(A.Fk_sectorId, 1) = ?"
            params.append(safe_int(sector_id, 1))
        if bill_type_id:
            where += " AND A.Fk_billTypeId = ?"
            params.append(safe_int(bill_type_id, 0))
        if user_id and not is_admin:
            where += " AND EXISTS (SELECT 1 FROM Acct_ApprovalLevel_UserMapping UM WHERE UM.Fk_appId = A.Pk_Id AND UM.Fk_UserId = ? AND ISNULL(UM.IsActive, 1) = 1)"
            params.append(safe_str(user_id, 25))
        return DB.fetch_all(f"""
            SELECT A.Pk_Id AS id,
                   CAST(A.LevelOrder AS VARCHAR(5)) + '-' + ISNULL(A.LevelName, '') AS name,
                   A.Fk_ddoId AS ddo_id, A.Fk_sectorId AS sector_id, A.Fk_billTypeId AS bt_id,
                   A.LevelName, A.LevelOrder
            FROM Acct_ApprovalLevel_Master A
            {where}
            ORDER BY A.LevelOrder ASC, A.Pk_Id ASC
        """, params)

    # ------------------------------------------------------------------
    # LOOKUPS & LIVE BUDGET COUNTERS
    # ------------------------------------------------------------------
    @staticmethod
    def get_fin_years():
        return DB.fetch_all("""
            SELECT pk_finid AS id,
                   CAST(YEAR(date1) AS VARCHAR(4)) + '-' + CAST(YEAR(date2) AS VARCHAR(4)) AS name,
                   CONVERT(VARCHAR(10), date1, 103) AS from_dmy,
                   CONVERT(VARCHAR(10), date2, 103) AS to_dmy,
                   ISNULL(active, 'N') AS active
            FROM SAL_Financial_Year
            ORDER BY date1 DESC
        """)

    @staticmethod
    def get_active_fin_year(user_id=None):
        if user_id:
            u_fin = DB.fetch_one("""
                SELECT TOP 1 F.pk_finid AS id,
                       CAST(YEAR(F.date1) AS VARCHAR(4)) + '-' + CAST(YEAR(F.date2) AS VARCHAR(4)) AS name,
                       CONVERT(VARCHAR(10), F.date1, 103) AS from_dmy,
                       CONVERT(VARCHAR(10), F.date2, 103) AS to_dmy
                FROM Acct_User_Configuration C
                INNER JOIN SAL_Financial_Year F ON C.finid = F.pk_finid
                WHERE C.userid = ?
            """, [safe_str(user_id, 30)])
            if u_fin:
                return u_fin
        row = DB.fetch_one("""
            SELECT TOP 1 pk_finid AS id,
                   CAST(YEAR(date1) AS VARCHAR(4)) + '-' + CAST(YEAR(date2) AS VARCHAR(4)) AS name,
                   CONVERT(VARCHAR(10), date1, 103) AS from_dmy,
                   CONVERT(VARCHAR(10), date2, 103) AS to_dmy
            FROM SAL_Financial_Year
            ORDER BY CASE WHEN ISNULL(active, 'N') = 'Y' THEN 0 ELSE 1 END, date1 DESC
        """)
        return row or {'id': '', 'name': '2025-2026', 'from_dmy': '01/04/2025', 'to_dmy': '31/03/2026'}

    @staticmethod
    def get_ddos():
        return DB.fetch_all("""
            SELECT pk_ddoid AS id,
                   CASE WHEN ISNULL(Code, '') <> '' THEN '[' + LTRIM(RTRIM(Code)) + '] ' + Description ELSE Description END AS name,
                   Description AS short_name
            FROM DDO_Mst ORDER BY Description
        """)

    @staticmethod
    def get_sectors():
        return DB.fetch_all("SELECT Pk_SectorId AS id, Description AS name FROM BMS_Sector_Mst ORDER BY Description")

    @staticmethod
    def get_sectors_by_ddo(ddo_id='', fin_id=''):
        """Exact live DDO-scoped Sub-Department/Sector dropdown via BMS_DDOBudgetHeadMapp_Mst."""
        if ddo_id and fin_id:
            rows = DB.fetch_all("""
                SELECT DISTINCT S.Pk_SectorId AS id, S.Description AS name
                FROM BMS_DDOBudgetHeadMapp_Mst M
                INNER JOIN BMS_Sector_Mst S ON M.fk_sectorid = S.Pk_SectorId
                WHERE M.fk_ddoid = ? AND M.fk_finyearid = ?
                ORDER BY S.Description
            """, [safe_str(ddo_id, 25), safe_str(fin_id, 25)])
            if rows:
                return rows
        if ddo_id:
            rows = DB.fetch_all("""
                SELECT DISTINCT S.Pk_SectorId AS id, S.Description AS name
                FROM BMS_DDOBudgetHeadMapp_Mst M
                INNER JOIN BMS_Sector_Mst S ON M.fk_sectorid = S.Pk_SectorId
                WHERE M.fk_ddoid = ?
                ORDER BY S.Description
            """, [safe_str(ddo_id, 25)])
            if rows:
                return rows
        return BillTrackingModel.get_sectors()

    @staticmethod
    def get_fund_types():
        return DB.fetch_all("SELECT pk_fundid AS id, fundtype AS name FROM fundtype_master ORDER BY fundtype ASC")

    @staticmethod
    def get_schemes_filtered(ddo_id='', sector_id='', fund_id='', fin_id=''):
        if ddo_id and fund_id:
            where = "WHERE M.fk_ddoid = ? AND H.fk_fundid = ? AND ISNULL(H.Active, 1) = 1"
            params = [safe_str(ddo_id, 25), safe_str(fund_id, 25)]
            if sector_id:
                where += " AND M.fk_sectorid = ?"
                params.append(safe_int(sector_id, 0))
            if fin_id:
                where += " AND M.fk_finyearid = ?"
                params.append(safe_str(fin_id, 25))
            rows = DB.fetch_all(f"""
                SELECT DISTINCT H.pk_anc AS id,
                       CASE WHEN ISNULL(H.Headcode, '') <> '' THEN H.Headcode + ' - ' + H.HeadDescription ELSE H.HeadDescription END AS name,
                       H.Headcode
                FROM BMS_DDOBudgetHeadMapp_Mst M
                INNER JOIN Acct_HeadCode H ON M.fk_anc = H.pk_anc
                {where}
                ORDER BY H.Headcode, name
            """, params)
            if rows:
                return rows
        return BillTrackingModel.get_schemes(fund_id or None)

    @staticmethod
    def get_soes_filtered(ddo_id='', sector_id='', fund_id='', anc_id='', fin_id=''):
        if ddo_id and anc_id:
            where = "WHERE M.fk_ddoid = ? AND M.fk_anc = ?"
            params = [safe_str(ddo_id, 25), safe_int(anc_id, 0)]
            if sector_id:
                where += " AND M.fk_sectorid = ?"
                params.append(safe_int(sector_id, 0))
            if fin_id:
                where += " AND M.fk_finyearid = ?"
                params.append(safe_str(fin_id, 25))
            rows = DB.fetch_all(f"""
                SELECT DISTINCT BH.Pk_BudgetHeadId AS id,
                       LTRIM(RTRIM(BH.Description)) AS name
                FROM BMS_DDOBudgetHeadMapp_Mst M
                INNER JOIN BMS_DDOBudgetHeadMapp_Trn T ON M.Pk_MappId = T.fk_mapid
                INNER JOIN BMS_BudgetHead_Mst BH ON T.fk_budgetheadid = BH.Pk_BudgetHeadId
                {where}
                ORDER BY name ASC
            """, params)
            if rows:
                return rows
        return BillTrackingModel.get_soes()

    @staticmethod
    def get_bill_auditors(auditor_type='I'):
        """Exact live Bill Entry Auditor dropdown: loginname - LevelName filtered by AuditorType (I/E)."""
        at_map = {'internal': 'I', 'i': 'I', 'external': 'E', 'e': 'E', 'other': 'O', 'o': 'O'}
        code = at_map.get(safe_str(auditor_type or 'I', 20).lower(), 'I')
        return DB.fetch_all("""
            SELECT A.Pk_auditorId AS id,
                   ISNULL(U.loginname, CAST(A.Fk_userId AS VARCHAR(20))) + ' - ' + ISNULL(A.LevelName, '') AS name
            FROM Acct_Auditor_Mst A
            LEFT JOIN UM_Users_Mst U ON A.Fk_userId = U.pk_userId
            WHERE ISNULL(A.IsActive, 1) = 1 AND UPPER(LTRIM(RTRIM(ISNULL(A.AuditorType, '')))) = ?
            ORDER BY U.loginname ASC, A.LevelName ASC
        """, [code])

    @staticmethod
    def get_bill_party_categories():
        """Exact live Party Category dropdown on Advance/Standard Bills (excludes pure 'DEDUCTION' pk=15)."""
        return DB.fetch_all("""
            SELECT pk_partyCatId AS id, Description AS name
            FROM Acct_Party_Category_Mst
            WHERE UPPER(LTRIM(RTRIM(Description))) <> 'DEDUCTION'
            ORDER BY CASE WHEN LTRIM(RTRIM(ISNULL(Type, ''))) = 'A' THEN 0 ELSE 1 END, pk_partyCatId ASC
        """)

    @staticmethod
    def get_schemes(fund_id=None):
        if fund_id:
            rows = DB.fetch_all("""
                SELECT pk_anc AS id,
                       CASE WHEN ISNULL(Headcode, '') <> '' THEN Headcode + ' - ' + HeadDescription ELSE HeadDescription END AS name
                FROM Acct_HeadCode
                WHERE fk_fundid = ? AND ISNULL(Active, 1) = 1
                ORDER BY Headcode, HeadDescription
            """, [safe_str(fund_id, 20)])
            if rows:
                return rows
        return DB.fetch_all("""
            SELECT TOP 400 pk_anc AS id,
                   CASE WHEN ISNULL(Headcode, '') <> '' THEN Headcode + ' - ' + HeadDescription ELSE HeadDescription END AS name
            FROM Acct_HeadCode
            WHERE ISNULL(Active, 1) = 1
            ORDER BY Headcode, HeadDescription
        """)

    @staticmethod
    def get_soes():
        return DB.fetch_all("""
            SELECT Pk_BudgetHeadId AS id,
                   LTRIM(RTRIM(Description)) AS name
            FROM BMS_BudgetHead_Mst
            WHERE ISNULL(LTRIM(RTRIM(Description)), '') <> ''
            ORDER BY Description ASC
        """)

    @staticmethod
    def get_bill_types(active_only=True):
        where = "WHERE ISNULL(Active, 1) = 1" if active_only else ""
        return DB.fetch_all(f"SELECT pk_billTypeId AS id, Billtype AS name, Description, Alias FROM Acct_BillType_Mst {where} ORDER BY Billtype")

    @staticmethod
    def get_party_categories():
        return DB.fetch_all("""
            SELECT pk_partyCatId AS id,
                   Description AS name,
                   ISNULL(LTRIM(RTRIM(Type)), '') AS type,
                   ISNULL(LTRIM(RTRIM(AdvanceType)), '') AS adv_type,
                   CASE WHEN LTRIM(RTRIM(ISNULL(Type, ''))) = 'A' THEN 'Advance' ELSE '' END AS type_label,
                   CASE
                       WHEN LTRIM(RTRIM(ISNULL(AdvanceType, ''))) = 'E' THEN 'Employee'
                       WHEN LTRIM(RTRIM(ISNULL(AdvanceType, ''))) = 'C' THEN 'College'
                       ELSE ''
                   END AS adv_type_label
            FROM Acct_Party_Category_Mst
            ORDER BY Description ASC
        """)

    @staticmethod
    def get_party_category_by_id(pk_id):
        return DB.fetch_one("""
            SELECT pk_partyCatId AS id,
                   Description AS name,
                   ISNULL(LTRIM(RTRIM(Type)), '') AS type,
                   ISNULL(LTRIM(RTRIM(AdvanceType)), '') AS adv_type
            FROM Acct_Party_Category_Mst
            WHERE pk_partyCatId = ?
        """, [safe_int(pk_id, 0)])

    @staticmethod
    def get_parties(cat_id=None, limit=300, unmapped_only=False, include_party_id=None, order_by_pk=False):
        where = "WHERE 1=1"
        params = []
        if cat_id:
            where += " AND fk_partyCatId = ?"
            params.append(safe_int(cat_id, 0))
        if unmapped_only:
            if include_party_id:
                where += " AND (fk_lid IS NULL OR LTRIM(RTRIM(fk_lid)) = '' OR pk_partyid = ?)"
                params.append(safe_int(include_party_id, 0))
            else:
                where += " AND (fk_lid IS NULL OR LTRIM(RTRIM(fk_lid)) = '')"
        top_clause = f"TOP {int(limit)} " if limit else ""
        order_clause = "ORDER BY pk_partyid ASC" if order_by_pk else "ORDER BY [Party Name] ASC"
        return DB.fetch_all(f"""
            SELECT {top_clause}pk_partyid AS id, [Party Name] AS name, fk_partyCatId AS cat_id,
                   ISNULL([Acc No], '') AS acc_no, ISNULL([Ifsc Code], '') AS ifsc, ISNULL([Bank Name], '') AS bank_name
            FROM Acct_Party_Mst {where} {order_clause}
        """, params)

    @staticmethod
    def get_groups():
        return DB.fetch_all("SELECT pk_grid AS id, GroupName AS name FROM Acct_Group_Master ORDER BY GroupName")

    @staticmethod
    def get_ledgers(group_id=None):
        if group_id:
            return DB.fetch_all("SELECT pk_lid AS id, LedgerName AS name FROM Acct_Ledger_Master WHERE fk_grid = ? ORDER BY LedgerName", [safe_str(group_id, 25)])
        return DB.fetch_all("SELECT TOP 500 pk_lid AS id, LedgerName AS name FROM Acct_Ledger_Master ORDER BY LedgerName")

    @staticmethod
    def get_auditors(auditor_type=None):
        where = "WHERE ISNULL(A.IsActive, 1) = 1"
        params = []
        if auditor_type:
            at_map = {'internal': 'I', 'i': 'I', 'external': 'E', 'e': 'E', 'other': 'O', 'o': 'O'}
            code = at_map.get(safe_str(auditor_type, 20).lower(), safe_str(auditor_type, 20))
            where += " AND UPPER(LTRIM(RTRIM(ISNULL(A.AuditorType, '')))) = UPPER(?)"
            params.append(code)
        return DB.fetch_all(f"""
            SELECT A.Pk_auditorId AS id,
                   ISNULL(A.LevelName, '') + ' (' + ISNULL(U.loginname, CAST(A.Fk_userId AS VARCHAR(20))) + ')' AS name,
                   A.AuditorType, A.LevelName, A.Fk_userId
            FROM Acct_Auditor_Mst A
            LEFT JOIN UM_Users_Mst U ON A.Fk_userId = U.pk_userId
            {where} ORDER BY A.AuditorType, A.LevelName
        """, params)

    @staticmethod
    def get_auditors_master(auditor_type='I'):
        at_map = {'internal': 'I', 'i': 'I', 'external': 'E', 'e': 'E', 'other': 'O', 'o': 'O'}
        code = at_map.get(safe_str(auditor_type or 'I', 20).lower(), 'I')
        return DB.fetch_all("""
            SELECT A.Pk_auditorId AS id,
                   UPPER(LTRIM(RTRIM(ISNULL(A.AuditorType, 'I')))) AS auditor_code,
                   CASE UPPER(LTRIM(RTRIM(ISNULL(A.AuditorType, 'I'))))
                       WHEN 'I' THEN 'Internal'
                       WHEN 'E' THEN 'External'
                       WHEN 'O' THEN 'Other'
                       ELSE ISNULL(A.AuditorType, '')
                   END AS auditor_type_label,
                   ISNULL(A.LevelName, '') AS LevelName,
                   A.Fk_userId,
                   ISNULL(A.IsActive, 1) AS is_active,
                   CASE
                       WHEN ISNULL(LTRIM(RTRIM(E.empcode)), '') <> ''
                       THEN ISNULL(U.loginname, '') + ' - ' + LTRIM(RTRIM(E.empcode))
                       ELSE ISNULL(U.loginname, CAST(A.Fk_userId AS VARCHAR(20)))
                   END AS user_display,
                   ISNULL(U.fk_empId, '') AS fk_empId
            FROM Acct_Auditor_Mst A
            LEFT JOIN UM_Users_Mst U ON A.Fk_userId = U.pk_userId
            LEFT JOIN SAL_Employee_Mst E ON U.fk_empId = E.pk_empid
            WHERE UPPER(LTRIM(RTRIM(ISNULL(A.AuditorType, '')))) = ?
            ORDER BY A.LevelName ASC, A.Pk_auditorId ASC
        """, [code])

    @staticmethod
    def get_auditor_by_id(pk_id):
        return DB.fetch_one("""
            SELECT A.Pk_auditorId AS id,
                   UPPER(LTRIM(RTRIM(ISNULL(A.AuditorType, 'I')))) AS auditor_code,
                   ISNULL(A.LevelName, '') AS LevelName,
                   A.Fk_userId,
                   ISNULL(A.IsActive, 1) AS is_active,
                   ISNULL(U.fk_empId, '') AS fk_empId
            FROM Acct_Auditor_Mst A
            LEFT JOIN UM_Users_Mst U ON A.Fk_userId = U.pk_userId
            WHERE A.Pk_auditorId = ?
        """, [safe_int(pk_id, 0)])

    @staticmethod
    def get_paycells():
        return DB.fetch_all("""
            SELECT P.Pk_PayId AS id, ISNULL(P.LevelName, 'Pay Cell') AS name, P.Fk_userId
            FROM Acct_PayCell_Mst P WHERE ISNULL(P.IsActive, 1) = 1 ORDER BY P.LevelName
        """)

    @staticmethod
    def get_users():
        return DB.fetch_all("""
            SELECT TOP 1000 U.pk_userId AS id,
                   U.loginname + CASE WHEN ISNULL(U.name, '') <> '' THEN ' ~ ' + U.name ELSE '' END AS name,
                   U.loginname, U.name AS full_name
            FROM UM_Users_Mst U WHERE ISNULL(U.active, 1) = 1 ORDER BY U.loginname
        """)

    @staticmethod
    def get_taxes():
        return DB.fetch_all("""
            SELECT T.pk_Id AS id, T.Description AS name,
                   ISNULL(T.Percentage, 0) AS pct,
                   T.Percentage AS pct_raw,
                   ISNULL(T.IsAdd, 0) AS is_add, ISNULL(T.IsDiscount, 0) AS is_disc,
                   ISNULL(NULLIF(LTRIM(RTRIM(T.Calculate_Tax)), ''), 'G') AS calc_code,
                   ISNULL(L.LedgerName, '') AS ledger_name,
                   ISNULL(G.GroupName, '') AS group_name,
                   L.fk_grid AS group_id,
                   T.fk_lid, T.fk_PartyId
            FROM Acct_Tax_Mst T
            LEFT JOIN Acct_Ledger_Master L ON T.fk_lid = L.pk_lid
            LEFT JOIN Acct_Group_Master G ON L.fk_grid = G.pk_grid
            ORDER BY T.pk_Id ASC
        """)

    @staticmethod
    def get_tax_by_id(pk_id):
        return DB.fetch_one("""
            SELECT T.pk_Id AS id, T.Description AS name,
                   T.Percentage AS pct_raw,
                   ISNULL(T.IsAdd, 0) AS is_add, ISNULL(T.IsDiscount, 0) AS is_disc,
                   ISNULL(NULLIF(LTRIM(RTRIM(T.Calculate_Tax)), ''), 'G') AS calc_code,
                   L.fk_grid AS group_id,
                   T.fk_lid, T.fk_PartyId
            FROM Acct_Tax_Mst T
            LEFT JOIN Acct_Ledger_Master L ON T.fk_lid = L.pk_lid
            WHERE T.pk_Id = ?
        """, [safe_int(pk_id, 0)])

    @staticmethod
    def get_deduction_parties():
        return DB.fetch_all("""
            SELECT P.pk_partyid AS id, P.[Party Name] AS name
            FROM Acct_Party_Mst P
            INNER JOIN Acct_Party_Category_Mst C ON P.fk_partyCatId = C.pk_partyCatId
            WHERE LTRIM(RTRIM(ISNULL(C.Type, ''))) = 'D'
            ORDER BY P.[Party Name] ASC
        """)

    @staticmethod
    def get_budget_counters(fin_id, ddo_id, sector_id=None, fund_id=None, anc_id=None, soe_id=None):
        """Live Allotted Budget (BMS_Budget_Dtl), Expenditure & Advance (Acct_BillBudgetHead_Trn), Provision, Balance."""
        if not (fin_id and ddo_id):
            return {'allotted': 0.0, 'expense': 0.0, 'advance': 0.0, 'provision': 0.0, 'balance': 0.0}
        allotted = 0.0
        try:
            b_sql = """
                SELECT ISNULL(SUM(
                    CASE WHEN ISNULL(D.ReAppropriateAmount, 0) > 0 THEN D.ReAppropriateAmount ELSE ISNULL(D.SanctionAmount, 0) END
                ), 0)
                FROM BMS_Budget_Dtl D
                INNER JOIN BMS_Budget_Mst M ON D.fk_budgetID = M.pk_budgetID
                WHERE M.fk_finid = ? AND M.fk_ddoID = ?
            """
            bp = [fin_id, ddo_id]
            if sector_id:
                b_sql += " AND M.fk_SectorID = ?"
                bp.append(safe_int(sector_id, 0))
            if fund_id:
                b_sql += " AND M.fk_fundType = ?"
                bp.append(fund_id)
            if anc_id:
                b_sql += " AND M.Ukey = ?"
                bp.append(safe_int(anc_id, 0))
            if soe_id:
                b_sql += " AND D.fk_budgetheadid = ?"
                bp.append(safe_int(soe_id, 0))
            allotted = float(DB.fetch_scalar(b_sql, bp) or 0)
        except Exception:
            allotted = 0.0

        # Expenditure & Advance via Acct_BillBudgetHead_Trn (primary live SOE expenditure ledger) + fallback Master rows
        base_m = "WHERE M.Fk_FinId = ? AND M.Fk_ddoId = ? AND ISNULL(M.IsReject, 0) = 0"
        mp = [fin_id, ddo_id]
        if sector_id:
            base_m += " AND M.Fk_SectorId = ?"
            mp.append(safe_int(sector_id, 0))
        if fund_id:
            base_m += " AND M.Fk_FundId = ?"
            mp.append(fund_id)
        if anc_id:
            base_m += " AND M.Fk_Anc = ?"
            mp.append(safe_int(anc_id, 0))

        trn_where = base_m
        trn_p = list(mp)
        if soe_id:
            trn_where += " AND T.fk_budgetheadid = ?"
            trn_p.append(safe_int(soe_id, 0))

        exp_trn = float(DB.fetch_scalar(f"""
            SELECT ISNULL(SUM(ISNULL(T.Amount, 0)), 0)
            FROM Acct_BillBudgetHead_Trn T
            INNER JOIN Acct_Bill_Master M ON T.fk_billid = M.Pk_BillId
            {trn_where} AND ISNULL(M.IsTempAdvance, 0) = 0
        """, trn_p) or 0)
        adv_trn = float(DB.fetch_scalar(f"""
            SELECT ISNULL(SUM(ISNULL(T.Amount, 0)), 0)
            FROM Acct_BillBudgetHead_Trn T
            INNER JOIN Acct_Bill_Master M ON T.fk_billid = M.Pk_BillId
            {trn_where} AND ISNULL(M.IsTempAdvance, 0) = 1
        """, trn_p) or 0)

        fb_where = base_m + " AND NOT EXISTS (SELECT 1 FROM Acct_BillBudgetHead_Trn T WHERE T.fk_billid = M.Pk_BillId)"
        fb_p = list(mp)
        if soe_id:
            fb_where += " AND M.Fk_BudgetHeadId = ?"
            fb_p.append(safe_int(soe_id, 0))
        exp_fb = float(DB.fetch_scalar(f"SELECT ISNULL(SUM(ISNULL(M.GrossBillAmount, M.BillAmount)), 0) FROM Acct_Bill_Master M {fb_where} AND ISNULL(M.IsTempAdvance, 0) = 0", fb_p) or 0)
        adv_fb = float(DB.fetch_scalar(f"SELECT ISNULL(SUM(ISNULL(M.GrossBillAmount, M.BillAmount)), 0) FROM Acct_Bill_Master M {fb_where} AND ISNULL(M.IsTempAdvance, 0) = 1", fb_p) or 0)

        expense = exp_trn + exp_fb
        advance = adv_trn + adv_fb

        p_sql = "SELECT ISNULL(SUM(ISNULL(Amount, 0)), 0) FROM Acct_Expenditure_Provision WHERE fk_finId = ? AND fk_ddoId = ?"
        pp = [fin_id, ddo_id]
        if sector_id:
            p_sql += " AND fk_sectorId = ?"
            pp.append(safe_int(sector_id, 0))
        if fund_id:
            p_sql += " AND Fk_FundId = ?"
            pp.append(fund_id)
        if anc_id:
            p_sql += " AND Fk_Anc = ?"
            pp.append(safe_int(anc_id, 0))
        if soe_id:
            p_sql += " AND Fk_BudgetHeadId = ?"
            pp.append(safe_int(soe_id, 0))
        try:
            provision = float(DB.fetch_scalar(p_sql, pp) or 0)
        except Exception:
            provision = 0.0
        balance = round(allotted - expense - advance - provision, 2)
        return {'allotted': round(allotted, 2), 'expense': round(expense, 2), 'advance': round(advance, 2), 'provision': round(provision, 2), 'balance': balance}

    # ------------------------------------------------------------------
    # MASTERS CRUD (14 PAGES + BILL CONFIGURATION)
    # ------------------------------------------------------------------
    @staticmethod
    def get_approval_levels(page=1, per_page=10, ddo_id='', sector_id='', bill_type_id=''):
        offset = max(0, (page - 1) * per_page)
        where = "WHERE ISNULL(A.IsActive, 1) = 1"
        params = []
        if ddo_id:
            where += " AND A.Fk_ddoId = ?"
            params.append(safe_str(ddo_id, 25))
        if sector_id:
            where += " AND A.Fk_sectorId = ?"
            params.append(safe_int(sector_id, 0))
        if bill_type_id:
            where += " AND A.Fk_billTypeId = ?"
            params.append(safe_int(bill_type_id, 0))
        total = DB.fetch_scalar(f"SELECT COUNT(*) FROM Acct_ApprovalLevel_Master A {where}", params) or 0
        rows = DB.fetch_all(f"""
            SELECT A.Pk_Id AS id, A.Fk_ddoId, ISNULL(D.Description, A.Fk_ddoId) AS ddo_name,
                   A.Fk_sectorId, ISNULL(S.Description, '-') AS sector_name,
                   A.Fk_billTypeId, ISNULL(BT.Billtype, '') AS bill_type,
                   A.LevelName, A.LevelOrder, ISNULL(A.IsRAO, 0) AS is_rao,
                   ISNULL(A.IsRSA, 0) AS is_rsa, ISNULL(A.IsJD, 0) AS is_jd
            FROM Acct_ApprovalLevel_Master A
            LEFT JOIN DDO_Mst D ON A.Fk_ddoId = D.pk_ddoid
            LEFT JOIN BMS_Sector_Mst S ON A.Fk_sectorId = S.Pk_SectorId
            LEFT JOIN Acct_BillType_Mst BT ON A.Fk_billTypeId = BT.pk_billTypeId
            {where}
            ORDER BY A.Fk_billTypeId ASC, A.Pk_Id ASC
            OFFSET {offset} ROWS FETCH NEXT {per_page} ROWS ONLY
        """, params)
        return rows, int(total)

    @staticmethod
    def get_approval_level_by_id(pk_id):
        return DB.fetch_one("""
            SELECT A.Pk_Id AS id, A.Fk_ddoId, ISNULL(D.Description, A.Fk_ddoId) AS ddo_name,
                   A.Fk_sectorId, ISNULL(S.Description, '-') AS sector_name,
                   A.Fk_billTypeId, ISNULL(BT.Billtype, '') AS bill_type,
                   A.LevelName, A.LevelOrder, ISNULL(A.IsRAO, 0) AS is_rao,
                   ISNULL(A.IsRSA, 0) AS is_rsa, ISNULL(A.IsJD, 0) AS is_jd
            FROM Acct_ApprovalLevel_Master A
            LEFT JOIN DDO_Mst D ON A.Fk_ddoId = D.pk_ddoid
            LEFT JOIN BMS_Sector_Mst S ON A.Fk_sectorId = S.Pk_SectorId
            LEFT JOIN Acct_BillType_Mst BT ON A.Fk_billTypeId = BT.pk_billTypeId
            WHERE A.Pk_Id = ?
        """, [safe_int(pk_id, 0)])

    @staticmethod
    def save_approval_level(data, user_id):
        pk_id = safe_int(data.get('pk_id'), 0)
        ddo_id = safe_str(data.get('ddo_id'), 20)
        sector_id = safe_int(data.get('sector_id'), 0)
        bt_id = safe_int(data.get('bill_type_id'), 0)
        lvl_name = safe_str(data.get('level_name'), 50)
        lvl_ord = safe_int(data.get('level_order'), 0, 0, 9999)
        ltype = safe_str(data.get('level_type'), 10).upper()
        is_rao = 1 if ltype == 'RAO' else 0
        is_rsa = 1 if ltype == 'RSA' else 0
        is_jd = 1 if ltype == 'JD' else 0
        uid = safe_str(user_id, 20)
        if pk_id:
            if not lvl_name:
                return False, 'Level Name is required.'
            existing = DB.fetch_one("SELECT Fk_ddoId, Fk_sectorId, Fk_billTypeId FROM Acct_ApprovalLevel_Master WHERE Pk_Id = ?", [pk_id])
            if not existing:
                return False, 'Approval level record not found.'
            dup_name = DB.fetch_scalar("""
                SELECT COUNT(*) FROM Acct_ApprovalLevel_Master
                WHERE Fk_ddoId = ? AND ISNULL(Fk_sectorId, 0) = ? AND Fk_billTypeId = ?
                  AND LOWER(LTRIM(RTRIM(LevelName))) = LOWER(?) AND Pk_Id <> ? AND ISNULL(IsActive, 1) = 1
            """, [existing['Fk_ddoId'], existing['Fk_sectorId'] or 0, existing['Fk_billTypeId'], lvl_name, pk_id])
            if dup_name:
                return False, 'This Level Name already exists for the selected Department, Sub-Department, and Bill Type.'
            DB.execute("""
                UPDATE Acct_ApprovalLevel_Master
                SET LevelName=?, IsRAO=?, IsRSA=?, IsJD=?, Fk_updUserId=?, ModifyTime=GETDATE()
                WHERE Pk_Id=?
            """, [lvl_name, is_rao, is_rsa, is_jd, uid, pk_id])
            return True, 'Approval level updated successfully.'
        if not (ddo_id and sector_id and bt_id and lvl_name and lvl_ord > 0):
            return False, 'Department, Sub-Department/Sector, Bill Type, Level Name, and Level Order are required.'
        dup = DB.fetch_scalar("""
            SELECT COUNT(*) FROM Acct_ApprovalLevel_Master
            WHERE Fk_ddoId = ? AND Fk_sectorId = ? AND Fk_billTypeId = ?
              AND (LevelOrder = ? OR LOWER(LTRIM(RTRIM(LevelName))) = LOWER(?))
              AND ISNULL(IsActive, 1) = 1
        """, [ddo_id, sector_id, bt_id, lvl_ord, lvl_name])
        if dup:
            return False, 'An approval level with the same Level Name or Level Order already exists.'
        DB.execute("""
            INSERT INTO Acct_ApprovalLevel_Master
                (Fk_ddoId, Fk_sectorId, Fk_billTypeId, LevelName, LevelOrder, IsActive, IsRAO, IsRSA, IsJD, Fk_insUserId, InsertedTime)
            VALUES (?, ?, ?, ?, ?, 1, ?, ?, ?, ?, GETDATE())
        """, [ddo_id, sector_id, bt_id, lvl_name, lvl_ord, is_rao, is_rsa, is_jd, uid])
        return True, 'Approval level saved successfully.'

    @staticmethod
    def delete_approval_level(pk_id):
        pid = safe_int(pk_id, 0)
        if not pid:
            return False, 'Invalid approval level.'
        in_map = DB.fetch_scalar("SELECT COUNT(*) FROM Acct_ApprovalLevel_UserMapping WHERE Fk_appId = ?", [pid]) or 0
        if in_map:
            return False, 'Cannot delete: this approval level is mapped to employee(s).'
        try:
            DB.execute("DELETE FROM Acct_ApprovalLevel_Master WHERE Pk_Id = ?", [pid])
            return True, 'Approval level deleted successfully.'
        except Exception:
            return False, 'Cannot delete: this approval level is referenced by existing records.'

    @staticmethod
    def get_all_active_users():
        return DB.fetch_all("""
            SELECT U.pk_userId AS id, U.loginname,
                   CASE
                       WHEN ISNULL(LTRIM(RTRIM(E.empcode)), '') <> ''
                       THEN U.loginname + ' - ' + LTRIM(RTRIM(E.empcode))
                       ELSE U.loginname
                   END AS login_with_code,
                   ISNULL(NULLIF(LTRIM(RTRIM(U.name)), ''), U.loginname) AS display_name,
                   ISNULL(U.fk_empId, '') AS fk_empId
            FROM UM_Users_Mst U
            LEFT JOIN SAL_Employee_Mst E ON U.fk_empId = E.pk_empid
            WHERE ISNULL(U.active, 1) = 1 AND ISNULL(LTRIM(RTRIM(U.loginname)), '') <> ''
            ORDER BY U.loginname ASC
        """)

    @staticmethod
    def get_all_employees_dropdown():
        return DB.fetch_all("""
            SELECT pk_empid AS id,
                   LTRIM(RTRIM(ISNULL(empname, ''))) + ' - ' + LTRIM(RTRIM(ISNULL(empcode, ''))) AS name
            FROM SAL_Employee_Mst
            WHERE ISNULL(LTRIM(RTRIM(empname)), '') <> ''
            ORDER BY empname ASC, empcode ASC
        """)

    @staticmethod
    def get_approval_emp_mappings(page=1, per_page=10, ddo_id='', sector_id='', bill_type_id='', app_id=''):
        offset = max(0, (page - 1) * per_page)
        where = "WHERE ISNULL(M.IsActive, 1) = 1 AND ISNULL(A.IsActive, 1) = 1"
        params = []
        if ddo_id:
            where += " AND A.Fk_ddoId = ?"
            params.append(safe_str(ddo_id, 25))
        if sector_id:
            where += " AND A.Fk_sectorId = ?"
            params.append(safe_int(sector_id, 0))
        if bill_type_id:
            where += " AND A.Fk_billTypeId = ?"
            params.append(safe_int(bill_type_id, 0))
        if app_id:
            where += " AND M.Fk_appId = ?"
            params.append(safe_int(app_id, 0))
        total = DB.fetch_scalar(f"""
            SELECT COUNT(*) FROM Acct_ApprovalLevel_UserMapping M
            INNER JOIN Acct_ApprovalLevel_Master A ON M.Fk_appId = A.Pk_Id {where}
        """, params) or 0
        rows = DB.fetch_all(f"""
            SELECT M.Pk_Id AS id, M.Fk_appId, M.Fk_UserId,
                   A.Fk_ddoId AS ddo_id, A.Fk_sectorId AS sector_id, A.Fk_billTypeId AS bill_type_id,
                   ISNULL(D.Description, A.Fk_ddoId) AS ddo_name,
                   ISNULL(S.Description, '-') AS sector_name,
                   ISNULL(BT.Billtype, '') AS bill_type,
                   CAST(A.LevelOrder AS VARCHAR(5)) + '-' + ISNULL(A.LevelName, '') AS level_label,
                   ISNULL(NULLIF(LTRIM(RTRIM(U.name)), ''), ISNULL(U.loginname, CAST(M.Fk_UserId AS VARCHAR(20)))) AS user_name,
                   ISNULL(U.loginname, CAST(M.Fk_UserId AS VARCHAR(20))) AS loginname,
                   ISNULL(U.fk_empId, '') AS fk_empId
            FROM Acct_ApprovalLevel_UserMapping M
            INNER JOIN Acct_ApprovalLevel_Master A ON M.Fk_appId = A.Pk_Id
            LEFT JOIN DDO_Mst D ON A.Fk_ddoId = D.pk_ddoid
            LEFT JOIN BMS_Sector_Mst S ON A.Fk_sectorId = S.Pk_SectorId
            LEFT JOIN Acct_BillType_Mst BT ON A.Fk_billTypeId = BT.pk_billTypeId
            LEFT JOIN UM_Users_Mst U ON M.Fk_UserId = U.pk_userId
            {where}
            ORDER BY BT.Billtype ASC, A.LevelOrder ASC, M.Pk_Id ASC
            OFFSET {offset} ROWS FETCH NEXT {per_page} ROWS ONLY
        """, params)
        return rows, int(total)

    @staticmethod
    def get_approval_emp_mapping_by_id(pk_id):
        return DB.fetch_one("""
            SELECT M.Pk_Id AS id, M.Fk_appId, M.Fk_UserId,
                   A.Fk_ddoId AS ddo_id, A.Fk_sectorId AS sector_id, A.Fk_billTypeId AS bill_type_id,
                   ISNULL(D.Description, A.Fk_ddoId) AS ddo_name,
                   ISNULL(S.Description, '-') AS sector_name,
                   ISNULL(BT.Billtype, '') AS bill_type,
                   CAST(A.LevelOrder AS VARCHAR(5)) + '-' + ISNULL(A.LevelName, '') AS level_label,
                   ISNULL(NULLIF(LTRIM(RTRIM(U.name)), ''), ISNULL(U.loginname, CAST(M.Fk_UserId AS VARCHAR(20)))) AS user_name,
                   ISNULL(U.loginname, CAST(M.Fk_UserId AS VARCHAR(20))) AS loginname,
                   ISNULL(U.fk_empId, '') AS fk_empId
            FROM Acct_ApprovalLevel_UserMapping M
            INNER JOIN Acct_ApprovalLevel_Master A ON M.Fk_appId = A.Pk_Id
            LEFT JOIN DDO_Mst D ON A.Fk_ddoId = D.pk_ddoid
            LEFT JOIN BMS_Sector_Mst S ON A.Fk_sectorId = S.Pk_SectorId
            LEFT JOIN Acct_BillType_Mst BT ON A.Fk_billTypeId = BT.pk_billTypeId
            LEFT JOIN UM_Users_Mst U ON M.Fk_UserId = U.pk_userId
            WHERE M.Pk_Id = ?
        """, [safe_int(pk_id, 0)])

    @staticmethod
    def save_approval_emp_mapping(data):
        pk_id = safe_int(data.get('pk_id'), 0)
        app_id = safe_int(data.get('app_id'), 0)
        uid = safe_str(data.get('map_user_id'), 25)
        if not (app_id and uid):
            return False, 'Approval Level and User Name are required.'
        if pk_id:
            dup = DB.fetch_scalar(
                "SELECT COUNT(*) FROM Acct_ApprovalLevel_UserMapping WHERE Fk_appId=? AND Fk_UserId=? AND Pk_Id <> ? AND ISNULL(IsActive, 1) = 1",
                [app_id, uid, pk_id],
            )
            if dup:
                return False, 'This user is already mapped to the selected approval level.'
            DB.execute("UPDATE Acct_ApprovalLevel_UserMapping SET Fk_appId=?, Fk_UserId=? WHERE Pk_Id=?", [app_id, uid, pk_id])
            return True, 'Approval Level & Employee mapping updated successfully.'
        dup = DB.fetch_scalar(
            "SELECT COUNT(*) FROM Acct_ApprovalLevel_UserMapping WHERE Fk_appId=? AND Fk_UserId=? AND ISNULL(IsActive, 1) = 1",
            [app_id, uid],
        )
        if dup:
            return False, 'This user is already mapped to the selected approval level.'
        DB.execute("INSERT INTO Acct_ApprovalLevel_UserMapping (Fk_appId, Fk_UserId, IsActive) VALUES (?, ?, 1)", [app_id, uid])
        return True, 'Approval Level & Employee mapping saved successfully.'

    @staticmethod
    def delete_approval_emp_mapping(pk_id):
        pid = safe_int(pk_id, 0)
        if not pid:
            return False, 'Invalid mapping record.'
        try:
            DB.execute("DELETE FROM Acct_ApprovalLevel_UserMapping WHERE Pk_Id = ?", [pid])
            return True, 'Approval Level & Employee mapping deleted successfully.'
        except Exception:
            return False, 'Cannot delete: this mapping is referenced by existing records.'

    @staticmethod
    def save_party_category(data):
        pk_id = safe_int(data.get('pk_id'), 0)
        desc = safe_str(data.get('description'), 255)
        raw_adv = safe_str(data.get('is_advance'), 20)
        raw_for = safe_str(data.get('advance_for'), 50)
        type_code = 'A' if raw_adv in ('A', 'Advance') else ''
        adv_code = ''
        if type_code == 'A':
            adv_map = {'E': 'E', 'Employee': 'E', 'C': 'C', 'College': 'C', 'D': 'D', 'Deduction': 'D'}
            adv_code = adv_map.get(raw_for, '')
        if pk_id:
            existing = BillTrackingModel.get_party_category_by_id(pk_id)
            if not existing:
                return False, 'Party Category not found.'
            if existing.get('type') == 'D':
                return False, 'System Deduction category cannot be modified.'
            if not desc:
                return False, 'Party Category Name is required.'
            dup = DB.fetch_scalar(
                "SELECT COUNT(*) FROM Acct_Party_Category_Mst WHERE LOWER(LTRIM(RTRIM(Description))) = LOWER(?) AND pk_partyCatId <> ?",
                [desc, pk_id],
            )
            if dup:
                return False, 'Party Category Name already exists.'
            DB.execute(
                "UPDATE Acct_Party_Category_Mst SET Description=?, Type=?, AdvanceType=? WHERE pk_partyCatId=?",
                [desc, type_code, adv_code, pk_id],
            )
            return True, 'Party Category updated successfully.'
        if not desc:
            return False, 'Party Category Name is required.'
        dup = DB.fetch_scalar(
            "SELECT COUNT(*) FROM Acct_Party_Category_Mst WHERE LOWER(LTRIM(RTRIM(Description))) = LOWER(?)",
            [desc],
        )
        if dup:
            return False, 'Party Category Name already exists.'
        DB.execute(
            "INSERT INTO Acct_Party_Category_Mst (Description, Type, AdvanceType) VALUES (?, ?, ?)",
            [desc, type_code, adv_code],
        )
        return True, 'Party Category saved successfully.'

    @staticmethod
    def delete_party_category(pk_id):
        pid = safe_int(pk_id, 0)
        if not pid:
            return False, 'Invalid Party Category.'
        in_use = DB.fetch_scalar("SELECT COUNT(*) FROM Acct_Party_Mst WHERE fk_partyCatId = ?", [pid]) or 0
        if in_use:
            return False, 'Cannot delete: this Party Category is mapped to existing Party records.'
        try:
            DB.execute("DELETE FROM Acct_Party_Category_Mst WHERE pk_partyCatId = ?", [pid])
            return True, 'Party Category deleted successfully.'
        except Exception:
            return False, 'Cannot delete: this Party Category is referenced by existing records.'

    @staticmethod
    def get_parties_paginated(page=1, per_page=15, search_name='', cat_id='', pan='', tin=''):
        offset = max(0, (page - 1) * per_page)
        where = "WHERE 1=1"
        params = []
        if search_name:
            where += " AND P.[Party Name] LIKE ?"
            params.append(f"%{search_name}%")
        if cat_id:
            where += " AND P.fk_partyCatId = ?"
            params.append(safe_int(cat_id, 0))
        if pan:
            where += " AND P.[Pan No] LIKE ?"
            params.append(f"%{pan}%")
        if tin:
            where += " AND P.TinNo LIKE ?"
            params.append(f"%{tin}%")
        total = DB.fetch_scalar(f"SELECT COUNT(*) FROM Acct_Party_Mst P {where}", params) or 0
        rows = DB.fetch_all(f"""
            SELECT P.pk_partyid AS id, P.fk_partyCatId AS cat_id,
                   ISNULL(C.Description, '') AS cat_name,
                   ISNULL(P.[Party Name], '') AS party_name,
                   ISNULL(P.[Party Address], '') AS address,
                   ISNULL(P.[Contact No], '') AS contact1,
                   ISNULL(P.ContactNo2, '') AS contact2,
                   ISNULL(P.EmailId, '') AS email,
                   ISNULL(P.[Bank Name], '') AS bank_name,
                   ISNULL(P.[Branch Name], '') AS branch_name,
                   ISNULL(P.[Acc No], '') AS acc_no,
                   ISNULL(P.[Ifsc Code], '') AS ifsc,
                   ISNULL(P.[Pan No], '') AS pan,
                   ISNULL(P.TinNo, '') AS tin,
                   ISNULL(P.GST_No, '') AS gst,
                   P.fk_lid AS ledger_id, L.fk_grid AS group_id,
                   ISNULL(L.LedgerName, '') AS ledger_name,
                   ISNULL(G.GroupName, '') AS group_name
            FROM Acct_Party_Mst P
            LEFT JOIN Acct_Party_Category_Mst C ON P.fk_partyCatId = C.pk_partyCatId
            LEFT JOIN Acct_Ledger_Master L ON P.fk_lid = L.pk_lid
            LEFT JOIN Acct_Group_Master G ON L.fk_grid = G.pk_grid
            {where}
            ORDER BY P.[Party Name] ASC, P.pk_partyid ASC
            OFFSET {offset} ROWS FETCH NEXT {per_page} ROWS ONLY
        """, params)
        return rows, int(total)

    @staticmethod
    def get_party_ledger_mappings_paginated(page=1, per_page=10, group_q='', ledger_q='', cat_q='', party_q=''):
        offset = max(0, (page - 1) * per_page)
        where = "WHERE P.fk_lid IS NOT NULL AND LTRIM(RTRIM(P.fk_lid)) <> ''"
        params = []
        if group_q:
            where += " AND ISNULL(G.GroupName, '') LIKE ?"
            params.append(f"%{group_q}%")
        if ledger_q:
            where += " AND ISNULL(L.LedgerName, '') LIKE ?"
            params.append(f"%{ledger_q}%")
        if cat_q:
            where += " AND ISNULL(C.Description, '') LIKE ?"
            params.append(f"%{cat_q}%")
        if party_q:
            where += " AND ISNULL(P.[Party Name], '') LIKE ?"
            params.append(f"%{party_q}%")
        total = DB.fetch_scalar(f"""
            SELECT COUNT(*) FROM Acct_Party_Mst P
            LEFT JOIN Acct_Party_Category_Mst C ON P.fk_partyCatId = C.pk_partyCatId
            LEFT JOIN Acct_Ledger_Master L ON P.fk_lid = L.pk_lid
            LEFT JOIN Acct_Group_Master G ON L.fk_grid = G.pk_grid {where}
        """, params) or 0
        rows = DB.fetch_all(f"""
            SELECT P.pk_partyid AS id, P.fk_partyCatId AS cat_id,
                   ISNULL(C.Description, '') AS cat_name,
                   ISNULL(P.[Party Name], '') AS party_name,
                   P.fk_lid AS ledger_id, L.fk_grid AS group_id,
                   ISNULL(L.LedgerName, '') AS ledger_name,
                   ISNULL(G.GroupName, '') AS group_name
            FROM Acct_Party_Mst P
            LEFT JOIN Acct_Party_Category_Mst C ON P.fk_partyCatId = C.pk_partyCatId
            LEFT JOIN Acct_Ledger_Master L ON P.fk_lid = L.pk_lid
            LEFT JOIN Acct_Group_Master G ON L.fk_grid = G.pk_grid
            {where}
            ORDER BY P.pk_partyid ASC
            OFFSET {offset} ROWS FETCH NEXT {per_page} ROWS ONLY
        """, params)
        return rows, int(total)

    @staticmethod
    def get_party_ledger_map_by_id(party_id):
        return DB.fetch_one("""
            SELECT P.pk_partyid AS id, P.fk_partyCatId AS cat_id,
                   ISNULL(C.Description, '') AS cat_name,
                   ISNULL(P.[Party Name], '') AS party_name,
                   P.fk_lid AS ledger_id, L.fk_grid AS group_id,
                   ISNULL(L.LedgerName, '') AS ledger_name,
                   ISNULL(G.GroupName, '') AS group_name
            FROM Acct_Party_Mst P
            LEFT JOIN Acct_Party_Category_Mst C ON P.fk_partyCatId = C.pk_partyCatId
            LEFT JOIN Acct_Ledger_Master L ON P.fk_lid = L.pk_lid
            LEFT JOIN Acct_Group_Master G ON L.fk_grid = G.pk_grid
            WHERE P.pk_partyid = ?
        """, [safe_int(party_id, 0)])

    @staticmethod
    def delete_party_ledger_map(party_id):
        pid = safe_int(party_id, 0)
        if not pid:
            return False, 'Invalid party record.'
        DB.execute("UPDATE Acct_Party_Mst SET fk_lid = NULL WHERE pk_partyid = ?", [pid])
        return True, 'Party ledger mapping removed successfully.'

    @staticmethod
    def get_party_by_id(pk_id):
        return DB.fetch_one("""
            SELECT P.pk_partyid AS id, P.fk_partyCatId AS cat_id,
                   ISNULL(C.Description, '') AS cat_name,
                   ISNULL(P.[Party Name], '') AS party_name,
                   ISNULL(P.[Party Address], '') AS address,
                   ISNULL(P.[Contact No], '') AS contact1,
                   ISNULL(P.ContactNo2, '') AS contact2,
                   ISNULL(P.EmailId, '') AS email,
                   ISNULL(P.[Bank Name], '') AS bank_name,
                   ISNULL(P.[Branch Name], '') AS branch_name,
                   ISNULL(P.[Acc No], '') AS acc_no,
                   ISNULL(P.[Ifsc Code], '') AS ifsc,
                   ISNULL(P.[Pan No], '') AS pan,
                   ISNULL(P.TinNo, '') AS tin,
                   ISNULL(P.GST_No, '') AS gst
            FROM Acct_Party_Mst P
            LEFT JOIN Acct_Party_Category_Mst C ON P.fk_partyCatId = C.pk_partyCatId
            WHERE P.pk_partyid = ?
        """, [safe_int(pk_id, 0)])

    @staticmethod
    def save_party(data, loc_id=''):
        pk_id = safe_int(data.get('pk_id'), 0)
        cat_id = safe_int(data.get('cat_id'), 0)
        name = safe_str(data.get('party_name'), 200).upper()
        pan = safe_str(data.get('pan'), 10)
        if not (cat_id and name):
            return False, 'Party Category and Party Name are required.'
        if not pan:
            return False, 'PAN Card No. is required.'
        vals = [
            cat_id, name, safe_str(data.get('address'), 500), safe_str(data.get('contact1'), 15),
            safe_str(data.get('contact2'), 15), safe_str(data.get('email'), 50),
            safe_str(data.get('bank_name'), 100), safe_str(data.get('branch_name'), 100),
            safe_str(data.get('acc_no'), 25), safe_str(data.get('ifsc'), 25),
            pan, safe_str(data.get('tin'), 20), safe_str(data.get('gst'), 20),
        ]
        if pk_id:
            DB.execute("""
                UPDATE Acct_Party_Mst
                SET fk_partyCatId=?, [Party Name]=?, [Party Address]=?, [Contact No]=?, ContactNo2=?, EmailId=?,
                    [Bank Name]=?, [Branch Name]=?, [Acc No]=?, [Ifsc Code]=?, [Pan No]=?, TinNo=?, GST_No=?
                WHERE pk_partyid=?
            """, vals + [pk_id])
            return True, 'Party updated successfully.'
        DB.execute("""
            INSERT INTO Acct_Party_Mst
                (fk_partyCatId, [Party Name], [Party Address], [Contact No], ContactNo2, EmailId,
                 [Bank Name], [Branch Name], [Acc No], [Ifsc Code], [Pan No], TinNo, GST_No, fk_locid)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """, vals + [safe_str(loc_id, 20)])
        return True, 'Party saved successfully.'

    @staticmethod
    def delete_party(pk_id):
        pid = safe_int(pk_id, 0)
        if not pid:
            return False, 'Invalid party record.'
        try:
            DB.execute("DELETE FROM Acct_Party_Mst WHERE pk_partyid = ?", [pid])
            return True, 'Party deleted successfully.'
        except Exception:
            return False, 'Cannot delete: this party is referenced in bills or vouchers.'

    @staticmethod
    def save_party_ledger_map(party_id, ledger_id):
        pid = safe_int(party_id, 0)
        lid = safe_str(ledger_id, 25)
        if not (pid and lid):
            return False, 'Party and Ledger are required.'
        DB.execute("UPDATE Acct_Party_Mst SET fk_lid = ? WHERE pk_partyid = ?", [lid, pid])
        return True, 'Party mapped to ledger successfully.'

    @staticmethod
    def save_auditor(data, loc_id=''):
        pk_id = safe_int(data.get('pk_id'), 0)
        at_map = {'internal': 'I', 'i': 'I', 'external': 'E', 'e': 'E', 'other': 'O', 'o': 'O'}
        atype = at_map.get(safe_str(data.get('auditor_type') or 'I', 20).lower(), 'I')
        lvl = safe_str(data.get('level_name'), 100)
        uid = safe_str(data.get('map_user_id'), 25)
        active = 1 if data.get('is_active') else 0
        if not (lvl and uid):
            return False, 'Level Name and User Name are required.'
        if pk_id:
            DB.execute(
                "UPDATE Acct_Auditor_Mst SET AuditorType=?, LevelName=?, Fk_userId=?, IsActive=? WHERE Pk_auditorId=?",
                [atype, lvl, uid, active, pk_id],
            )
            return True, 'Auditor updated successfully.'
        DB.execute(
            "INSERT INTO Acct_Auditor_Mst (AuditorType, LevelName, Fk_userId, IsActive, fk_locid) VALUES (?, ?, ?, ?, ?)",
            [atype, lvl, uid, active, safe_str(loc_id, 20)],
        )
        return True, 'Auditor saved successfully.'

    @staticmethod
    def delete_auditor(pk_id):
        pid = safe_int(pk_id, 0)
        if not pid:
            return False, 'Invalid auditor record.'
        try:
            DB.execute("DELETE FROM Acct_Auditor_Mst WHERE Pk_auditorId = ?", [pid])
            return True, 'Auditor deleted successfully.'
        except Exception:
            return False, 'Cannot delete: this auditor is mapped in approval hierarchy or bills.'

    @staticmethod
    def get_stations():
        return DB.fetch_all("SELECT pk_stid AS id, st_name AS name FROM Station_Master ORDER BY st_name ASC")

    @staticmethod
    def get_station_by_id(pk_id):
        return DB.fetch_one("SELECT pk_stid AS id, st_name AS name FROM Station_Master WHERE pk_stid = ?", [safe_str(pk_id, 250)])

    @staticmethod
    def save_station(data):
        pk_id = safe_str(data.get('pk_id'), 250)
        name = safe_str(data.get('st_name'), 80)
        if not name:
            return False, 'Station Name is required.'
        if pk_id:
            dup = DB.fetch_scalar(
                "SELECT COUNT(*) FROM Station_Master WHERE LOWER(LTRIM(RTRIM(st_name))) = LOWER(?) AND pk_stid <> ?",
                [name, pk_id],
            )
            if dup:
                return False, 'Station Name already exists.'
            DB.execute("UPDATE Station_Master SET st_name = ? WHERE pk_stid = ?", [name, pk_id])
            return True, 'Station updated successfully.'
        dup = DB.fetch_scalar(
            "SELECT COUNT(*) FROM Station_Master WHERE LOWER(LTRIM(RTRIM(st_name))) = LOWER(?)",
            [name],
        )
        if dup:
            return False, 'Station Name already exists.'
        max_num = DB.fetch_scalar("SELECT ISNULL(MAX(TRY_CAST(pk_stid AS INT)), 0) FROM Station_Master") or 0
        new_id = str(int(max_num) + 1)
        DB.execute("INSERT INTO Station_Master (pk_stid, st_name) VALUES (?, ?)", [new_id, name])
        return True, 'Station saved successfully.'

    @staticmethod
    def delete_station(pk_id):
        pid = safe_str(pk_id, 250)
        if not pid:
            return False, 'Invalid station record.'
        try:
            DB.execute("DELETE FROM Station_Master WHERE pk_stid = ?", [pid])
            return True, 'Station deleted successfully.'
        except Exception:
            return False, 'Cannot delete: this station is referenced by existing records.'

    @staticmethod
    def change_user_fin_year(user_id, fin_id):
        uid = safe_str(user_id, 30)
        fid = safe_str(fin_id, 20)
        if not (uid and fid):
            return False, 'Financial Year is required.'
        exists = DB.fetch_scalar("SELECT COUNT(*) FROM Acct_User_Configuration WHERE userid = ?", [uid])
        if exists:
            DB.execute("UPDATE Acct_User_Configuration SET finid = ? WHERE userid = ?", [fid, uid])
        else:
            DB.execute("INSERT INTO Acct_User_Configuration (userid, finid) VALUES (?, ?)", [uid, fid])
        return True, 'Financial Year updated successfully.'

    @staticmethod
    def save_tax(data):
        pk_id = safe_int(data.get('pk_id'), 0)
        desc = safe_str(data.get('description'), 100)
        lid = safe_str(data.get('ledger_id'), 25) or None
        pid = safe_int(data.get('party_id'), 0) or None
        raw_pct = safe_str(data.get('percentage'), 10)
        pct = safe_float(raw_pct, 0.0, 0.0, 100.0) if raw_pct else None
        nat = safe_str(data.get('nature') or 'D', 10).upper()
        is_add = 1 if nat in ('A', 'ADD') else 0
        is_disc = 0
        raw_calc = safe_str(data.get('calculation') or 'G', 20).upper()
        calc = 'R' if raw_calc.startswith('R') else 'G'
        if not (lid and desc):
            return False, 'Group, Ledger, and Description are required.'
        if pk_id:
            DB.execute(
                "UPDATE Acct_Tax_Mst SET Description=?, fk_lid=?, fk_PartyId=?, Percentage=?, IsAdd=?, IsDiscount=?, Calculate_Tax=? WHERE pk_Id=?",
                [desc, lid, pid, pct, is_add, is_disc, calc, pk_id],
            )
            return True, 'Tax/Other Deduction updated successfully.'
        DB.execute(
            "INSERT INTO Acct_Tax_Mst (Description, fk_lid, fk_PartyId, Percentage, IsAdd, IsDiscount, Calculate_Tax) VALUES (?, ?, ?, ?, ?, ?, ?)",
            [desc, lid, pid, pct, is_add, is_disc, calc],
        )
        return True, 'Tax/Other Deduction saved successfully.'

    @staticmethod
    def delete_tax(pk_id):
        pid = safe_int(pk_id, 0)
        if not pid:
            return False, 'Invalid record.'
        try:
            DB.execute("DELETE FROM Acct_Tax_Mst WHERE pk_Id = ?", [pid])
            return True, 'Tax/Other Deduction deleted successfully.'
        except Exception:
            return False, 'Cannot delete: this tax/deduction is referenced in existing bills.'

    @staticmethod
    def get_auditors_hierarchy_dropdown():
        """Exact live Auditor dropdown in Approval Hierarchy: E-External_Auditor, I-Internal Auditor - COBS&H, ... ordered by Pk_auditorId."""
        return DB.fetch_all("""
            SELECT A.Pk_auditorId AS id,
                   UPPER(LTRIM(RTRIM(ISNULL(A.AuditorType, '')))) + '-' + ISNULL(A.LevelName, '') AS name
            FROM Acct_Auditor_Mst A
            WHERE ISNULL(A.IsActive, 1) = 1
            ORDER BY A.Pk_auditorId ASC
        """)

    @staticmethod
    def get_metacon_bill_departments(ddo_id=''):
        """Exact live METACON Bill Department dropdown: Sal_DDO_Dept_Map for active DDO + unmapped departments."""
        if ddo_id:
            rows = DB.fetch_all("""
                SELECT DISTINCT D.pk_deptid AS id, D.description AS name
                FROM Department_Mst D
                LEFT JOIN Sal_DDO_Dept_Map_Dtl DT ON D.pk_deptid = DT.fk_deptid
                LEFT JOIN Sal_DDO_Dept_Map_Mst M ON DT.fk_ddmid = M.pk_ddmid
                WHERE M.fk_ddoid = ? OR DT.fk_deptid IS NULL
                ORDER BY D.description ASC
            """, [safe_str(ddo_id, 25)])
            if rows:
                return rows
        return DB.fetch_all("SELECT pk_deptid AS id, description AS name FROM Department_Mst ORDER BY description ASC")

    @staticmethod
    def get_sections_by_dept(dept_id=''):
        """Exact live Bill Sub-Department/Sector dropdown via SAL_Section_Mst."""
        if dept_id:
            return DB.fetch_all(
                "SELECT pk_sectionid AS id, description AS name FROM SAL_Section_Mst WHERE fk_deptid = ? ORDER BY description ASC",
                [safe_str(dept_id, 25)],
            )
        return DB.fetch_all("SELECT pk_sectionid AS id, description AS name FROM SAL_Section_Mst ORDER BY description ASC")

    @staticmethod
    def get_hierarchies(page=1, per_page=10, is_metacon=False, ddo_id='', sector_id='', bill_type_id='', bill_dept_id=''):
        offset = max(0, (page - 1) * per_page)
        tbl = 'Acct_BillApprovalFor_MTC_Hierarchy' if is_metacon else 'Acct_BillApproval_Hierarchy'
        where = "WHERE 1=1"
        params = []
        if ddo_id:
            where += " AND H.fk_ddoid = ?"
            params.append(safe_str(ddo_id, 25))
        if sector_id:
            where += " AND H.fk_sectorid = ?"
            params.append(safe_int(sector_id, 0))
        if bill_type_id:
            where += " AND H.fk_billtypeid = ?"
            params.append(safe_int(bill_type_id, 0))
        if is_metacon and bill_dept_id:
            where += " AND H.fk_Billddoid = ?"
            params.append(safe_str(bill_dept_id, 25))
        total = DB.fetch_scalar(f"SELECT COUNT(*) FROM {tbl} H {where}", params) or 0
        extra_cols = ", H.fk_Billddoid AS bill_ddo_id, H.fk_BillSectorid AS bill_sector_id, ISNULL(BD.description, '') AS bill_ddo_name, ISNULL(BS.description, '') AS bill_sector_name, ISNULL(H.IsExternal, 0) AS is_external_bit, CASE WHEN ISNULL(H.IsExternal, 0) = 1 THEN 'YES' ELSE 'NO' END AS is_external_txt" if is_metacon else ""
        extra_joins = "LEFT JOIN Department_Mst BD ON H.fk_Billddoid = BD.pk_deptid LEFT JOIN SAL_Section_Mst BS ON BS.pk_sectionid = H.fk_BillSectorid" if is_metacon else ""
        order_clause = "ORDER BY H.LevelOrder ASC, H.fk_sectorid ASC, H.fk_billtypeid ASC, H.pkid ASC" if is_metacon else "ORDER BY H.LevelOrder ASC, H.pkid ASC"
        rows = DB.fetch_all(f"""
            SELECT H.pkid AS id, H.fk_ddoid AS ddo_id, H.fk_sectorid AS sector_id,
                   H.fk_billtypeid AS bill_type_id, H.fk_appid AS app_id,
                   H.fk_auditorid AS auditor_id, H.fk_paycellid AS paycell_id,
                   ISNULL(H.IsSentToAcct, 0) AS is_sent_bit,
                   ISNULL(D.Description, H.fk_ddoid) AS ddo_name,
                   ISNULL(S.Description, '-') AS sector_name,
                   ISNULL(BT.Billtype, '') AS bill_type,
                   H.LevelOrder,
                   ISNULL(AL.LevelName, '') AS approval_level,
                   ISNULL(AU.LevelName, '') AS auditor_name,
                   ISNULL(PC.LevelName, '') AS paycell_name,
                   CASE WHEN ISNULL(H.IsSentToAcct, 0) = 1 THEN 'YES' ELSE 'NO' END AS sent_to_acct
                   {extra_cols}
            FROM {tbl} H
            LEFT JOIN DDO_Mst D ON H.fk_ddoid = D.pk_ddoid
            LEFT JOIN BMS_Sector_Mst S ON H.fk_sectorid = S.Pk_SectorId
            LEFT JOIN Acct_BillType_Mst BT ON H.fk_billtypeid = BT.pk_billTypeId
            LEFT JOIN Acct_ApprovalLevel_Master AL ON H.fk_appid = AL.Pk_Id
            LEFT JOIN Acct_Auditor_Mst AU ON H.fk_auditorid = AU.Pk_auditorId
            LEFT JOIN Acct_PayCell_Mst PC ON H.fk_paycellid = PC.Pk_PayId
            {extra_joins}
            {where}
            {order_clause}
            OFFSET {offset} ROWS FETCH NEXT {per_page} ROWS ONLY
        """, params)
        return rows, int(total)

    @staticmethod
    def get_hierarchy_by_id(pk_id, is_metacon=False):
        tbl = 'Acct_BillApprovalFor_MTC_Hierarchy' if is_metacon else 'Acct_BillApproval_Hierarchy'
        extra_cols = ", H.fk_Billddoid AS bill_ddo_id, H.fk_BillSectorid AS bill_sector_id, ISNULL(H.IsExternal, 0) AS is_external_bit" if is_metacon else ""
        return DB.fetch_one(f"""
            SELECT H.pkid AS id, H.fk_ddoid AS ddo_id, H.fk_sectorid AS sector_id,
                   ISNULL(S.Description, '-') AS sector_name,
                   H.fk_billtypeid AS bill_type_id, H.fk_appid AS app_id,
                   H.fk_auditorid AS auditor_id, H.fk_paycellid AS paycell_id,
                   ISNULL(H.IsSentToAcct, 0) AS is_sent_bit, H.LevelOrder
                   {extra_cols}
            FROM {tbl} H
            LEFT JOIN BMS_Sector_Mst S ON H.fk_sectorid = S.Pk_SectorId
            WHERE H.pkid = ?
        """, [safe_int(pk_id, 0)])

    @staticmethod
    def save_hierarchy(data, user_id, is_metacon=False):
        pk_id = safe_int(data.get('pk_id'), 0)
        ddo_id = safe_str(data.get('ddo_id'), 20)
        sec_id = safe_int(data.get('sector_id'), 0) or None
        bt_id = safe_int(data.get('bill_type_id'), 0)
        lvl_ord = safe_int(data.get('level_order'), 1, 1, 50)
        app_id = safe_int(data.get('app_id'), 0) or None
        aud_id = safe_int(data.get('auditor_id'), 0) or None
        pc_id = safe_int(data.get('paycell_id'), 0) or None
        sent = 1 if data.get('is_sent_to_acct') else 0
        uid = safe_str(user_id, 20)
        if not (ddo_id and bt_id):
            return False, 'Department and Bill Type are required.'
        if is_metacon:
            bddo = safe_str(data.get('bill_ddo_id'), 20) or ddo_id
            bsec = safe_str(data.get('bill_sector_id'), 20) or None
            is_ext = 1 if data.get('is_external') else 0
            if pk_id:
                DB.execute("""
                    UPDATE Acct_BillApprovalFor_MTC_Hierarchy
                    SET fk_ddoid=?, fk_sectorid=?, fk_Billddoid=?, fk_BillSectorid=?, fk_billtypeid=?,
                        LevelOrder=?, fk_appid=?, fk_auditorid=?, fk_paycellid=?, IsSentToAcct=?, IsExternal=?
                    WHERE pkid=?
                """, [ddo_id, sec_id, bddo, bsec, bt_id, lvl_ord, app_id, aud_id, pc_id, sent, is_ext, pk_id])
                return True, 'METACON Approval hierarchy updated successfully.'
            DB.execute("""
                INSERT INTO Acct_BillApprovalFor_MTC_Hierarchy
                    (fk_ddoid, fk_sectorid, fk_Billddoid, fk_BillSectorid, fk_billtypeid, LevelOrder,
                     fk_appid, fk_auditorid, fk_paycellid, IsSentToAcct, IsExternal, InsUserid, InsDate)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, GETDATE())
            """, [ddo_id, sec_id, bddo, bsec, bt_id, lvl_ord, app_id, aud_id, pc_id, sent, is_ext, uid])
        else:
            if pk_id:
                DB.execute("""
                    UPDATE Acct_BillApproval_Hierarchy
                    SET fk_ddoid=?, fk_sectorid=?, fk_billtypeid=?, LevelOrder=?,
                        fk_appid=?, fk_auditorid=?, fk_paycellid=?, IsSentToAcct=?
                    WHERE pkid=?
                """, [ddo_id, sec_id, bt_id, lvl_ord, app_id, aud_id, pc_id, sent, pk_id])
                return True, 'Approval hierarchy updated successfully.'
            DB.execute("""
                INSERT INTO Acct_BillApproval_Hierarchy
                    (fk_ddoid, fk_sectorid, fk_billtypeid, LevelOrder, fk_appid, fk_auditorid, fk_paycellid, IsSentToAcct, InsUserid, InsDate)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, GETDATE())
            """, [ddo_id, sec_id, bt_id, lvl_ord, app_id, aud_id, pc_id, sent, uid])
        return True, 'Approval hierarchy saved successfully.'

    @staticmethod
    def delete_hierarchy(pk_id, is_metacon=False):
        tbl = 'Acct_BillApprovalFor_MTC_Hierarchy' if is_metacon else 'Acct_BillApproval_Hierarchy'
        pid = safe_int(pk_id, 0)
        if not pid:
            return False, 'Invalid hierarchy record.'
        try:
            DB.execute(f"DELETE FROM {tbl} WHERE pkid = ?", [pid])
            return True, 'Approval hierarchy deleted successfully.'
        except Exception:
            return False, 'Cannot delete: this hierarchy row is referenced by existing records.'

    @staticmethod
    def get_da_rates():
        return DB.fetch_all("SELECT Pk_id AS id, GradeType AS grade, In_Haryana AS in_haryana, Outside_Haryana AS out_haryana FROM Acct_DARate_Mst ORDER BY Pk_id ASC")

    @staticmethod
    def get_da_rate_by_id(pk_id):
        return DB.fetch_one("SELECT Pk_id AS id, GradeType AS grade, In_Haryana AS in_haryana, Outside_Haryana AS out_haryana FROM Acct_DARate_Mst WHERE Pk_id = ?", [safe_int(pk_id, 0)])

    @staticmethod
    def save_da_rate(data):
        pk_id = safe_int(data.get('pk_id'), 0)
        grade = safe_str(data.get('grade'), 50)
        in_hr = safe_float(data.get('in_haryana'), 0.0, 0.0)
        out_hr = safe_float(data.get('out_haryana'), 0.0, 0.0)
        if not grade:
            return False, 'Grade is required.'
        if pk_id:
            DB.execute("UPDATE Acct_DARate_Mst SET GradeType=?, In_Haryana=?, Outside_Haryana=? WHERE Pk_id=?", [grade, in_hr, out_hr, pk_id])
            return True, 'DA Rate updated successfully.'
        DB.execute("INSERT INTO Acct_DARate_Mst (GradeType, In_Haryana, Outside_Haryana) VALUES (?, ?, ?)", [grade, in_hr, out_hr])
        return True, 'DA Rate saved successfully.'

    @staticmethod
    def delete_da_rate(pk_id):
        pid = safe_int(pk_id, 0)
        if not pid:
            return False, 'Invalid DA Rate record.'
        try:
            DB.execute("DELETE FROM Acct_DARate_Mst WHERE Pk_id = ?", [pid])
            return True, 'DA Rate deleted successfully.'
        except Exception:
            return False, 'Cannot delete: this DA Rate is referenced by existing records.'

    @staticmethod
    def get_stipend_marked_students(degree_id=0, page=1, per_page=10):
        offset = max(0, (page - 1) * per_page)
        where = "WHERE ISNULL(M.IsActive, 1) = 1"
        params = []
        if degree_id:
            where += " AND S.fk_degreeid = ?"
            params.append(safe_int(degree_id, 0))
        total = DB.fetch_scalar(f"""
            SELECT COUNT(*) FROM ACCT_StudentDetail_Mst M
            INNER JOIN SMS_Student_Mst S ON M.fk_SID = S.pk_sid {where}
        """, params) or 0
        rows = DB.fetch_all(f"""
            SELECT M.Pk_ACsid AS id,
                   COALESCE(NULLIF(LTRIM(RTRIM(S.enrollmentno)), ''), ISNULL(S.AdmissionNo, '')) AS reg_no,
                   ISNULL(S.fullname, M.stu_name) AS student_name,
                   ISNULL(C.collegename, '') AS college_name,
                   ISNULL(DDO.dept_ddo, '') AS dept_name,
                   ISNULL(ST.Description, 'Haryana') AS domicile,
                   ISNULL(D.degreename, '') AS degree_name
            FROM ACCT_StudentDetail_Mst M
            INNER JOIN SMS_Student_Mst S ON M.fk_SID = S.pk_sid
            LEFT JOIN SMS_College_Mst C ON S.fk_collegeid = C.pk_collegeid
            OUTER APPLY (
                SELECT TOP 1 DM.Description AS dept_ddo
                FROM DDO_Loc_Mapping DL
                INNER JOIN DDO_Mst DM ON DL.fk_ddoid = DM.pk_ddoid
                WHERE DL.fk_locid = C.fk_locid
            ) DDO
            LEFT JOIN SMS_Degree_Mst D ON S.fk_degreeid = D.pk_degreeid
            LEFT JOIN Common_State_mst ST ON S.fk_stateid = ST.pk_StateID
            {where}
            ORDER BY M.Pk_ACsid DESC
            OFFSET {offset} ROWS FETCH NEXT {per_page} ROWS ONLY
        """, params)
        return rows, int(total)

    @staticmethod
    def get_students_for_stipend_marking(degree_id):
        did = safe_int(degree_id, 0)
        if not did:
            return []
        return DB.fetch_all("""
            SELECT S.pk_sid AS sid,
                   COALESCE(NULLIF(LTRIM(RTRIM(S.enrollmentno)), ''), ISNULL(S.AdmissionNo, '')) AS reg_no,
                   ISNULL(S.fullname, '') AS student_name,
                   ISNULL(S.fname, '') AS father_name,
                   ISNULL(D.degreename, '') AS degree_name,
                   ISNULL(C.collegename, '') AS college_name
            FROM SMS_Student_Mst S
            LEFT JOIN SMS_Degree_Mst D ON S.fk_degreeid = D.pk_degreeid
            LEFT JOIN SMS_College_Mst C ON S.fk_collegeid = C.pk_collegeid
            WHERE S.fk_degreeid = ?
              AND NOT EXISTS (
                  SELECT 1 FROM ACCT_StudentDetail_Mst M
                  WHERE M.fk_SID = S.pk_sid AND ISNULL(M.IsActive, 1) = 1
              )
            ORDER BY S.pk_sid ASC
        """, [did])

    @staticmethod
    def save_stipend_markings(student_ids, user_id):
        sids = [safe_int(x, 0) for x in student_ids if safe_int(x, 0)]
        if not sids:
            return False, 'Please select at least one student to mark for stipend.'
        added = 0
        for sid in sids:
            ex = DB.fetch_one("SELECT Pk_ACsid FROM ACCT_StudentDetail_Mst WHERE fk_SID = ?", [sid])
            if ex:
                DB.execute("UPDATE ACCT_StudentDetail_Mst SET IsActive = 1 WHERE Pk_ACsid = ?", [ex['Pk_ACsid']])
            else:
                stu = DB.fetch_one("SELECT fullname FROM SMS_Student_Mst WHERE pk_sid = ?", [sid])
                DB.execute("INSERT INTO ACCT_StudentDetail_Mst (fk_SID, stu_name, IsActive) VALUES (?, ?, 1)", [sid, (stu['fullname'] if stu else '')[:100]])
            added += 1
        return True, f'Marked {added} student(s) for stipend successfully.'

    @staticmethod
    def delete_stipend_student(pk_id):
        return DB.execute("UPDATE ACCT_StudentDetail_Mst SET IsActive = 0 WHERE Pk_ACsid = ?", [safe_int(pk_id, 0)])

    @staticmethod
    def get_bill_configs():
        return DB.fetch_all("""
            SELECT R.Pk_Id AS id, ISNULL(D.Description, R.Fk_DdoId) AS ddo_name,
                   ISNULL(S.Description, '-') AS sector_name,
                   ISNULL(BT.Billtype, '') AS bill_type,
                   ISNULL(U.loginname, CAST(R.Fk_UserID AS VARCHAR(20))) AS user_name
            FROM Acct_Bill_RoleConfiguration R
            LEFT JOIN DDO_Mst D ON R.Fk_DdoId = D.pk_ddoid
            LEFT JOIN BMS_Sector_Mst S ON R.Fk_SectorId = S.Pk_SectorId
            LEFT JOIN Acct_BillType_Mst BT ON R.Fk_BillTypeId = BT.pk_billTypeId
            LEFT JOIN UM_Users_Mst U ON R.Fk_UserID = U.pk_userId
            ORDER BY R.Pk_Id DESC
        """)

    @staticmethod
    def save_bill_config(data, fin_id):
        ddo_id = safe_str(data.get('ddo_id'), 20)
        sec_id = safe_int(data.get('sector_id'), 0) or None
        bt_id = safe_int(data.get('bill_type_id'), 0)
        uid = safe_str(data.get('map_user_id'), 25)
        if not (ddo_id and bt_id and uid):
            return False, 'DDO/Department, Bill Type, and User Name are required.'
        DB.execute("""
            INSERT INTO Acct_Bill_RoleConfiguration (Fk_FinId, Fk_BillTypeId, Fk_UserID, Fk_SectorId, Fk_DdoId)
            VALUES (?, ?, ?, ?, ?)
        """, [fin_id, bt_id, uid, sec_id, ddo_id])
        return True, 'Bill Configuration saved successfully.'

    @staticmethod
    def delete_bill_config(pk_id):
        return DB.execute("DELETE FROM Acct_Bill_RoleConfiguration WHERE Pk_Id = ?", [safe_int(pk_id, 0)])

    # ------------------------------------------------------------------
    # BILL TRANSACTIONS (ALL 21 LIVE BILL TYPES)
    # ------------------------------------------------------------------
    @staticmethod
    def get_bills(filters, bill_type_ids=None, page=1, per_page=15, sort_asc=False, sort_mode=None):
        offset = max(0, (page - 1) * per_page)
        where = "WHERE 1=1"
        params = []
        if bill_type_ids:
            placeholders = ','.join(['?'] * len(bill_type_ids))
            where += f" AND M.Fk_BillTypeId IN ({placeholders})"
            params.extend(bill_type_ids)
        if filters.get('fin_id'):
            where += " AND M.Fk_FinId = ?"
            params.append(filters['fin_id'])
        if filters.get('ddo_id'):
            where += " AND ISNULL(NULLIF(LTRIM(RTRIM(M.fk_APPDDOID)), ''), M.Fk_ddoId) = ?"
            params.append(filters['ddo_id'])
        if filters.get('sector_id'):
            where += " AND M.Fk_SectorId = ?"
            params.append(safe_int(filters['sector_id'], 0))
        if filters.get('fund_id'):
            where += " AND M.Fk_FundId = ?"
            params.append(filters['fund_id'])
        if filters.get('anc_id'):
            where += " AND M.Fk_Anc = ?"
            params.append(safe_int(filters['anc_id'], 0))
        if filters.get('soe_id'):
            where += " AND M.Fk_BudgetHeadId = ?"
            params.append(safe_int(filters['soe_id'], 0))
        if filters.get('bill_type_id'):
            where += " AND M.Fk_BillTypeId = ?"
            params.append(safe_int(filters['bill_type_id'], 0))
        if filters.get('from_date'):
            fd = safe_date_iso(filters['from_date'])
            if fd:
                where += " AND M.BillDate >= ?"
                params.append(fd)
        if filters.get('to_date'):
            td = safe_date_iso(filters['to_date'])
            if td:
                where += " AND M.BillDate <= DATEADD(day, 1, CAST(? AS DATE))"
                params.append(td)
        if filters.get('bill_no'):
            where += " AND (M.AutogenerateBillNo LIKE ? OR M.ManualBillNo LIKE ?)"
            params.extend([f"%{filters['bill_no']}%", f"%{filters['bill_no']}%"])
        if filters.get('manual_bill_no'):
            where += " AND M.ManualBillNo LIKE ?"
            params.append(f"%{filters['manual_bill_no']}%")
        if filters.get('scroll_no'):
            where += " AND (M.scroll_no LIKE ? OR M.ManualVoucherNo LIKE ?)"
            params.extend([f"%{filters['scroll_no']}%", f"%{filters['scroll_no']}%"])
        if filters.get('gross_amt'):
            ga = safe_float(filters['gross_amt'], -1.0)
            if ga >= 0:
                where += " AND ROUND(ISNULL(M.GrossBillAmount, M.BillAmount), 2) = ROUND(?, 2)"
                params.append(ga)
        if filters.get('net_amt'):
            na = safe_float(filters['net_amt'], -1.0)
            if na >= 0:
                where += " AND ROUND(ISNULL(M.BillAmount, 0), 2) = ROUND(?, 2)"
                params.append(na)
        if filters.get('party_id'):
            where += " AND EXISTS (SELECT 1 FROM Acct_Fvc_Bill FB WHERE FB.fk_billId = M.Pk_BillId AND FB.fk_partyId = ?)"
            params.append(safe_int(filters['party_id'], 0))
        elif filters.get('party_cat_id'):
            where += " AND EXISTS (SELECT 1 FROM Acct_Fvc_Bill FB INNER JOIN Acct_Party_Mst P ON FB.fk_partyId = P.pk_partyid WHERE FB.fk_billId = M.Pk_BillId AND P.fk_partyCatId = ?)"
            params.append(safe_int(filters['party_cat_id'], 0))
        if filters.get('auditor_type'):
            at = filters['auditor_type'].strip().lower()
            if at == 'external':
                where += " AND ISNULL(M.IsExternalAuditor, 0) = 1"
            elif at == 'internal':
                where += " AND ISNULL(M.IsExternalAuditor, 0) = 0"
        if filters.get('sent_to_acct') == 'Yes':
            where += " AND ISNULL(M.IsSenttoAcc, 0) = 1"
        elif filters.get('sent_to_acct') == 'No':
            where += " AND ISNULL(M.IsSenttoAcc, 0) = 0"
        if filters.get('status') == 'P':
            where += " AND ISNULL(M.IsFinalApproved, 0) = 0 AND ISNULL(M.IsReject, 0) = 0"
        elif filters.get('status') == 'A':
            where += " AND (ISNULL(M.IsFinalApproved, 0) = 1 OR ISNULL(M.isapproved, 0) = 1 OR M.approvedstatus = 'A')"
        elif filters.get('status') == 'R':
            where += " AND ISNULL(M.IsReject, 0) = 1"

        if sort_mode == 'bill_no_asc':
            order_sql = 'M.BillDate ASC, M.AutogenerateBillNo ASC, M.SNo ASC'
        elif sort_mode == 'pk_asc':
            order_sql = 'M.BillDate ASC, M.Pk_BillId ASC'
        elif sort_mode == 'date_desc':
            order_sql = 'M.BillDate DESC, M.SNo DESC, M.Pk_BillId DESC'
        else:
            order_sql = 'M.BillDate ASC, M.SNo ASC, M.Pk_BillId ASC' if sort_asc else 'M.BillDate DESC, M.SNo DESC, M.Pk_BillId DESC'

        total = DB.fetch_scalar(f"SELECT COUNT(*) FROM Acct_Bill_Master M {where}", params) or 0
        rows = DB.fetch_all(f"""
            SELECT M.Pk_BillId AS id,
                   CONVERT(VARCHAR(10), ISNULL(M.CreateBillDate, M.CreatedTime), 103) AS create_date,
                   CONVERT(VARCHAR(10), M.BillDate, 103) AS bill_date,
                   CONVERT(VARCHAR(10), ISNULL(M.AuditorApprovedTime, M.ModifiedTime), 103) AS approved_date,
                   ISNULL(M.AutogenerateBillNo, '') AS bill_no,
                   ISNULL(M.ManualBillNo, '') AS manual_bill_no,
                   ISNULL(M.ManualVoucherNo, '') AS manual_voucher_no,
                   ISNULL((SELECT TOP 1 P.[Party Name] FROM Acct_DeductionBillParty_Mapp DM INNER JOIN Acct_Party_Mst P ON DM.fk_partyid = P.pk_partyid WHERE DM.fk_Billid = M.Pk_BillId), '') AS deduction_head,
                   ISNULL(BT.Billtype, '') AS bill_type,
                   ISNULL(D.Description, M.Fk_ddoId) AS ddo_name,
                   ISNULL(F.fundtype, '') AS fund_type,
                   ISNULL(H.Headcode, '') AS scheme_code,
                   ISNULL(BH.Description, '') AS soe_name,
                   ISNULL(M.GrossBillAmount, M.BillAmount) AS gross_amt,
                   ISNULL(M.BillAmount, 0) AS net_amt,
                   ISNULL(M.TaxTotal, 0) AS tax_amt,
                   ISNULL(M.InFavourOf, '') AS in_favour_of,
                   ISNULL(M.Remarks, '') AS remarks,
                   ISNULL(M.IsBillSubmit, 0) AS is_submit,
                   ISNULL(M.IsFinalApproved, 0) AS is_final,
                   ISNULL(M.IsReject, 0) AS is_reject,
                   ISNULL(M.IsSenttoAcc, 0) AS is_sent_acct,
                   ISNULL(M.AuditorStatus, '') AS auditor_status
            FROM Acct_Bill_Master M
            LEFT JOIN Acct_BillType_Mst BT ON M.Fk_BillTypeId = BT.pk_billTypeId
            LEFT JOIN DDO_Mst D ON M.Fk_ddoId = D.pk_ddoid
            LEFT JOIN fundtype_master F ON M.Fk_FundId = F.pk_fundid
            LEFT JOIN Acct_HeadCode H ON M.Fk_Anc = H.pk_anc
            LEFT JOIN BMS_BudgetHead_Mst BH ON M.Fk_BudgetHeadId = BH.Pk_BudgetHeadId
            {where}
            ORDER BY {order_sql}
            OFFSET {offset} ROWS FETCH NEXT {per_page} ROWS ONLY
        """, params)
        return rows, int(total)

    @staticmethod
    def _resolve_bill_hierarchy_steps(ddo_id, sector_id, bill_type_id, is_external=False, bill_auditor_uid=None, loc_id=''):
        """
        Resolve exact ordered live Bill Tracking approval chain:
        1. Explicit Acct_BillApproval_Hierarchy (Salary, Arrear, Leave Encashment, Gratuity, LTC, Loans, Stipend, etc.)
        2. Standard Acct_ApprovalLevel_Master + Acct_Auditor_Mst (Contingent, GST, TA, Medical, Imprest, etc.):
           L1 (DDO/HOD) -> Internal Auditor -> L2 (RAO) -> [External Auditor -> L3 RSA -> L4 RAO_Govt -> L5 JD] -> Accounts
        """
        sec = safe_int(sector_id, 1) or 1
        bt = safe_int(bill_type_id, 1) or 1

        # Path 1: Explicit Acct_BillApproval_Hierarchy
        h_rows = DB.fetch_all("""
            SELECT LevelOrder, fk_appid, fk_auditorid, fk_paycellid, ISNULL(IsSentToAcct, 0) AS sent
            FROM Acct_BillApproval_Hierarchy
            WHERE fk_ddoid = ? AND ISNULL(fk_sectorid, 1) = ? AND fk_billtypeid = ?
            ORDER BY LevelOrder ASC, pkid ASC
        """, [ddo_id, sec, bt])
        if not h_rows and sec != 1:
            h_rows = DB.fetch_all("""
                SELECT LevelOrder, fk_appid, fk_auditorid, fk_paycellid, ISNULL(IsSentToAcct, 0) AS sent
                FROM Acct_BillApproval_Hierarchy
                WHERE fk_ddoid = ? AND ISNULL(fk_sectorid, 1) = 1 AND fk_billtypeid = ?
                ORDER BY LevelOrder ASC, pkid ASC
            """, [ddo_id, bt])
        if h_rows:
            steps = []
            for r in h_rows:
                if r.get('fk_appid'):
                    steps.append({'kind': 'app', 'ref_id': int(r['fk_appid']), 'is_sent_to_acct': bool(r['sent'])})
                elif r.get('fk_auditorid'):
                    steps.append({'kind': 'aud', 'ref_id': int(r['fk_auditorid']), 'is_sent_to_acct': bool(r['sent'])})
                elif r.get('fk_paycellid'):
                    steps.append({'kind': 'paycell', 'ref_id': int(r['fk_paycellid']), 'is_sent_to_acct': bool(r['sent'])})
            if steps:
                steps[-1]['is_sent_to_acct'] = True
                return steps

        # Path 2: Standard Acct_ApprovalLevel_Master + Internal/External Auditor
        lvls = DB.fetch_all("""
            SELECT A.Pk_Id, A.LevelOrder, A.LevelName
            FROM Acct_ApprovalLevel_Master A
            WHERE ISNULL(A.IsActive, 1) = 1 AND A.Fk_ddoId = ? AND ISNULL(A.Fk_sectorId, 1) = ? AND A.Fk_billTypeId = ?
              AND EXISTS (SELECT 1 FROM Acct_ApprovalLevel_UserMapping UM WHERE UM.Fk_appId = A.Pk_Id AND ISNULL(UM.IsActive, 1) = 1)
            ORDER BY A.LevelOrder ASC, A.Pk_Id ASC
        """, [ddo_id, sec, bt])
        if not lvls and sec != 1:
            lvls = DB.fetch_all("""
                SELECT A.Pk_Id, A.LevelOrder, A.LevelName
                FROM Acct_ApprovalLevel_Master A
                WHERE ISNULL(A.IsActive, 1) = 1 AND A.Fk_ddoId = ? AND ISNULL(A.Fk_sectorId, 1) = 1 AND A.Fk_billTypeId = ?
                  AND EXISTS (SELECT 1 FROM Acct_ApprovalLevel_UserMapping UM WHERE UM.Fk_appId = A.Pk_Id AND ISNULL(UM.IsActive, 1) = 1)
                ORDER BY A.LevelOrder ASC, A.Pk_Id ASC
            """, [ddo_id, bt])

        # Resolve Internal Auditor Pk_auditorId for this bill/location
        int_aud_id = None
        if bill_auditor_uid:
            int_aud_id = DB.fetch_scalar(
                "SELECT TOP 1 Pk_auditorId FROM Acct_Auditor_Mst WHERE Fk_userId = ? AND AuditorType = 'I' AND ISNULL(IsActive, 1) = 1",
                [safe_str(bill_auditor_uid, 25)],
            )
            if not int_aud_id and str(bill_auditor_uid).isdigit():
                int_aud_id = DB.fetch_scalar(
                    "SELECT TOP 1 Pk_auditorId FROM Acct_Auditor_Mst WHERE Pk_auditorId = ? AND AuditorType = 'I' AND ISNULL(IsActive, 1) = 1",
                    [safe_int(bill_auditor_uid, 0)],
                )
        if not int_aud_id and loc_id:
            int_aud_id = DB.fetch_scalar(
                "SELECT TOP 1 Pk_auditorId FROM Acct_Auditor_Mst WHERE fk_locid = ? AND AuditorType = 'I' AND ISNULL(IsActive, 1) = 1",
                [safe_str(loc_id, 25)],
            )
        if not int_aud_id and ddo_id:
            ddo_loc = DB.fetch_scalar("SELECT TOP 1 fk_locid FROM DDO_Loc_Mapping WHERE fk_ddoid = ?", [ddo_id])
            if ddo_loc:
                int_aud_id = DB.fetch_scalar(
                    "SELECT TOP 1 Pk_auditorId FROM Acct_Auditor_Mst WHERE fk_locid = ? AND AuditorType = 'I' AND ISNULL(IsActive, 1) = 1",
                    [ddo_loc],
                )
        ext_aud_id = DB.fetch_scalar("SELECT TOP 1 Pk_auditorId FROM Acct_Auditor_Mst WHERE AuditorType = 'E' AND ISNULL(IsActive, 1) = 1 ORDER BY Pk_auditorId ASC")

        steps = []
        seen_ord = set()
        for lv in lvls:
            ord_no = int(lv['LevelOrder'] or 0)
            if ord_no in seen_ord:
                continue
            seen_ord.add(ord_no)
            if ord_no == 1:
                steps.append({'kind': 'app', 'ref_id': int(lv['Pk_Id']), 'is_sent_to_acct': False})
                if int_aud_id:
                    steps.append({'kind': 'aud', 'ref_id': int(int_aud_id), 'is_sent_to_acct': False})
            elif ord_no == 2:
                steps.append({'kind': 'app', 'ref_id': int(lv['Pk_Id']), 'is_sent_to_acct': not bool(is_external)})
                if is_external and ext_aud_id:
                    steps.append({'kind': 'aud', 'ref_id': int(ext_aud_id), 'is_sent_to_acct': False})
            elif is_external and ord_no >= 3:
                steps.append({'kind': 'app', 'ref_id': int(lv['Pk_Id']), 'is_sent_to_acct': False})
        if steps:
            steps[-1]['is_sent_to_acct'] = True
        return steps

    @staticmethod
    def _seed_bill_step(bill_id, step):
        """Insert a Pending ('P') workflow row into the target approval/auditor/paycell table (idempotent)."""
        if not step:
            return
        kind = step['kind']
        ref_id = int(step['ref_id'])
        if kind == 'app':
            exists = DB.fetch_scalar(
                "SELECT TOP 1 1 FROM Acct_BillApproval_Detail WHERE fk_billId = ? AND fk_appId = ? AND ApprovedStatus = 'P'",
                [bill_id, ref_id],
            )
            if not exists:
                DB.execute(
                    "INSERT INTO Acct_BillApproval_Detail (fk_billId, fk_appId, ApprovedStatus, fk_userId) VALUES (?, ?, 'P', NULL)",
                    [bill_id, ref_id],
                )
        elif kind == 'aud':
            exists = DB.fetch_scalar(
                "SELECT TOP 1 1 FROM Acct_AuditorApproval_Details WHERE Fk_BillId = ? AND Fk_AuditorId = ? AND BillStatus = 'P'",
                [bill_id, ref_id],
            )
            if not exists:
                DB.execute(
                    "INSERT INTO Acct_AuditorApproval_Details (Fk_BillId, BillStatus, Fk_AuditorId) VALUES (?, 'P', ?)",
                    [bill_id, ref_id],
                )
        elif kind == 'paycell':
            exists = DB.fetch_scalar(
                "SELECT TOP 1 1 FROM Acct_PayCellApproval_Details WHERE Fk_BillId = ? AND fk_PayId = ? AND BillStatus = 'P'",
                [bill_id, ref_id],
            )
            if not exists:
                DB.execute(
                    "INSERT INTO Acct_PayCellApproval_Details (Fk_BillId, BillStatus, fk_PayId) VALUES (?, 'P', ?)",
                    [bill_id, ref_id],
                )

    @staticmethod
    def save_bill(data, bill_type_id, user_id, loc_id='', enforce_ddo_id=None, lock_budget_ddo=False):
        import json as _json
        pk_bill_id = safe_str(data.get('pk_bill_id'), 40)
        # Live ERP parity: Bill DDO (fk_APPDDOID) is always locked to user's DDO for non-admins,
        # while Budget Department (Fk_ddoId) remains selectable on cross-DDO forms (e.g. Medical/Contingent)
        # unless lock_budget_ddo=True (Imprest/Security/Income Transfer).
        raw_ddo = safe_str(data.get('ddo_id'), 20)
        if enforce_ddo_id and (lock_budget_ddo or not raw_ddo):
            ddo_id = safe_str(enforce_ddo_id, 20)
        else:
            ddo_id = raw_ddo
        fin_id = safe_str(data.get('fin_id'), 20)
        sector_id = safe_int(data.get('sector_id'), 0) or None
        fund_id = safe_str(data.get('fund_id'), 20) or None
        anc_id = safe_int(data.get('anc_id'), 0) or None
        soe_id = safe_int(data.get('soe_id'), 0) or None
        bill_dt = safe_date_iso(data.get('bill_date')) or datetime.now().strftime('%Y-%m-%d')
        manual_no = safe_str(data.get('manual_bill_no'), 80)

        # Parse multi-line party detail rows & deduction rows if submitted from UI grid
        detail_lines = []
        raw_dtl = data.get('detail_lines_json') or ''
        if raw_dtl:
            try:
                parsed = _json.loads(raw_dtl)
                if isinstance(parsed, list):
                    detail_lines = [x for x in parsed if isinstance(x, dict)]
            except Exception:
                detail_lines = []
        ded_lines = []
        raw_ded = data.get('ded_lines_json') or ''
        if raw_ded:
            try:
                parsed = _json.loads(raw_ded)
                if isinstance(parsed, list):
                    ded_lines = [x for x in parsed if isinstance(x, dict)]
            except Exception:
                ded_lines = []

        gross_amt = safe_float(data.get('gross_amt') or data.get('bill_amount'), 0.0, 0.0, 1e12)
        if detail_lines:
            lines_sum = round(sum(safe_float(x.get('amount'), 0.0, 0.0, 1e12) for x in detail_lines), 2)
            if lines_sum > 0:
                gross_amt = lines_sum
        tax_amt = safe_float(data.get('tax_amt'), 0.0, 0.0, 1e12)
        if ded_lines:
            ded_sum = round(sum(safe_float(x.get('amount'), 0.0, 0.0, 1e12) for x in ded_lines), 2)
            if ded_sum > 0:
                tax_amt = ded_sum
        net_amt = max(0.0, round(gross_amt - tax_amt, 2))
        remarks = safe_str(data.get('remarks'), 500)
        in_favour = safe_str(data.get('in_favour_of'), 200)
        accorded = safe_str(data.get('accorded_by'), 150)
        vide_no = safe_str(data.get('vide_no'), 80)
        vide_dt = safe_date_iso(data.get('vide_date'))
        auditor_raw = safe_str(data.get('auditor_id'), 30) or None
        is_ext = 1 if safe_str(data.get('auditor_type'), 20).lower() == 'external' else 0
        is_submit = 1 if data.get('submit_bill') else 0
        is_bank_scroll = 1 if safe_str(data.get('payment_type'), 20).lower() == 'bank scroll' else 0
        party_id = safe_int(data.get('party_id'), 0) or None
        firm_bill_no = safe_str(data.get('firm_bill_no'), 60)
        firm_bill_dt = safe_date_iso(data.get('firm_bill_date'))
        if not (ddo_id and gross_amt > 0):
            return False, 'Budget Department/DDO and non-zero Bill Amount are required.', None

        bill_ddo_id = safe_str(enforce_ddo_id or data.get('bill_ddo_id') or ddo_id, 20)
        wf_ddo_id = bill_ddo_id or ddo_id
        bill_dept_id = safe_str(data.get('bill_dept_id'), 25) or None
        bill_sec_id = safe_str(data.get('bill_sector_id'), 25) or None
        sub_voucher = safe_str(data.get('sub_voucher_no'), 50)
        prov_id = safe_int(data.get('provision_id'), 0) or None
        place_sup = safe_str(data.get('place_of_supply'), 100)
        page_no = safe_str(data.get('page_no'), 50)
        is_temp_adv = 1 if bill_type_id in (2, 5, 6) else 0
        uid = safe_str(user_id, 20)

        def _persist_children(target_bid):
            if soe_id:
                DB.execute("DELETE FROM Acct_BillBudgetHead_Trn WHERE fk_billid = ?", [target_bid])
                DB.execute("INSERT INTO Acct_BillBudgetHead_Trn (fk_billid, fk_budgetheadid, Amount, Is_CalCulate) VALUES (?, ?, ?, 1)", [target_bid, soe_id, gross_amt])
            if detail_lines:
                DB.execute("DELETE FROM Acct_Fvc_Bill WHERE fk_billId = ?", [target_bid])
                for ln in detail_lines:
                    lp = safe_int(ln.get('party_id'), 0) or party_id
                    if not lp:
                        continue
                    lamt = safe_float(ln.get('amount'), 0.0, 0.0, 1e12)
                    lrem = safe_str(ln.get('remarks'), 300) or remarks or 'Bill Details'
                    lfno = safe_str(ln.get('firm_bill_no'), 60) or firm_bill_no
                    lfdt = safe_date_iso(ln.get('firm_bill_date')) or firm_bill_dt
                    DB.execute("""
                        INSERT INTO Acct_Fvc_Bill (fk_billId, fk_partyId, Description, FarmBillNo, FarmBillDate, Amount, InFavourOf)
                        VALUES (?, ?, ?, ?, ?, ?, ?)
                    """, [target_bid, lp, lrem, lfno, lfdt, lamt, in_favour])
            elif party_id:
                DB.execute("DELETE FROM Acct_Fvc_Bill WHERE fk_billId = ?", [target_bid])
                DB.execute("""
                    INSERT INTO Acct_Fvc_Bill (fk_billId, fk_partyId, Description, FarmBillNo, FarmBillDate, Amount, InFavourOf)
                    VALUES (?, ?, ?, ?, ?, ?, ?)
                """, [target_bid, party_id, remarks or 'Bill Details', firm_bill_no, firm_bill_dt, gross_amt, in_favour])
            if ded_lines:
                DB.execute("DELETE FROM Acct_Bill_Mst_Tax WHERE fk_billId = ?", [target_bid])
                for dl in ded_lines:
                    tid = safe_int(dl.get('tax_id'), 0) or None
                    damt = safe_float(dl.get('amount'), 0.0, 0.0, 1e12)
                    dpct = safe_float(dl.get('pct'), 0.0, 0.0, 100.0)
                    if damt <= 0:
                        continue
                    DB.execute("""
                        INSERT INTO Acct_Bill_Mst_Tax (fk_billId, fk_taxId, amount, Percentage, Party_Amount)
                        VALUES (?, ?, ?, ?, ?)
                    """, [target_bid, tid, damt, dpct, damt])

        if pk_bill_id:
            ex = DB.fetch_one("SELECT Pk_BillId, AutogenerateBillNo, ISNULL(IsBillSubmit, 0) AS sub, ISNULL(IsFinalApproved, 0) AS fin FROM Acct_Bill_Master WHERE Pk_BillId = ?", [pk_bill_id])
            if not ex:
                return False, 'Bill record not found.', None
            if enforce_ddo_id and not BillTrackingModel.can_user_access_bill(pk_bill_id, uid, default_ddo_id=enforce_ddo_id, is_admin=False):
                return False, 'Unauthorized: You cannot modify another department bill.', None
            if ex['sub'] or ex['fin']:
                return False, 'Submitted or approved bills cannot be modified. Undo Submit first.', None
            DB.execute("""
                UPDATE Acct_Bill_Master
                SET Fk_FundId=?, Fk_Anc=?, Fk_FinId=?, Fk_SectorId=?, Fk_ddoId=?, Fk_BudgetHeadId=?,
                    Remarks=?, ManualVoucherNo=?, ManualBillNo=?, BillDate=?, BillAmount=?, GrossBillAmount=?, TaxTotal=?,
                    Fk_UpdUserId=?, ModifiedTime=GETDATE(), IsBillSubmit=?, IsExternalAuditor=?, AuditorId=?,
                    AccordedBy=?, VideDate=?, VideNo=?, InFavourOf=?, IsBankScroll=?,
                    fk_APPDDOID=?, fk_BillBepartment_Id=?, fk_BillSectorid=?, fk_provisionId=?, PlaceOfSupply=?, PageNo=?
                WHERE Pk_BillId = ?
            """, [fund_id, anc_id, fin_id, sector_id, ddo_id, soe_id, remarks, sub_voucher, manual_no or ex['AutogenerateBillNo'],
                  bill_dt, net_amt, gross_amt, tax_amt, uid, is_submit, is_ext, auditor_raw, accorded, vide_dt, vide_no,
                  in_favour, is_bank_scroll, bill_ddo_id, bill_dept_id, bill_sec_id, prov_id, place_sup, page_no, pk_bill_id])
            _persist_children(pk_bill_id)
            if is_submit:
                steps = BillTrackingModel._resolve_bill_hierarchy_steps(wf_ddo_id, sector_id, bill_type_id, bool(is_ext), auditor_raw, loc_id)
                if steps:
                    BillTrackingModel._seed_bill_step(pk_bill_id, steps[0])
            return True, f"Bill {'updated & submitted' if is_submit else 'updated'} successfully. Bill No: {ex['AutogenerateBillNo']}", pk_bill_id

        bt = DB.fetch_one("SELECT Alias FROM Acct_BillType_Mst WHERE pk_billTypeId = ?", [bill_type_id]) or {}
        alias = (bt.get('Alias') or 'BIL').strip()
        seq = (DB.fetch_scalar("SELECT COUNT(*) + 1 FROM Acct_Bill_Master") or 1)
        yr_tag = datetime.now().strftime('%y%m')
        new_bill_id = f"BT-{datetime.now().strftime('%y%m%d%H%M%S')}"
        auto_no = f"{alias}/{yr_tag}/{seq}"
        if not manual_no:
            manual_no = auto_no
        DB.execute("""
            INSERT INTO Acct_Bill_Master
                (Pk_BillId, Fk_BillTypeId, Fk_FundId, Fk_Anc, fk_locid, Fk_FinId, Fk_SectorId, Fk_ddoId, Fk_BudgetHeadId,
                 Remarks, ManualVoucherNo, ManualBillNo, BillDate, CreateBillDate, BillAmount, GrossBillAmount, TaxTotal,
                 Fk_InsUserId, CreatedTime, AutogenerateBillNo, IsBillSubmit, IsTempAdvance, IsExternalAuditor, AuditorId,
                 AccordedBy, VideDate, VideNo, InFavourOf, IsBankScroll, IsFinalApproved, IsReject, IsSenttoAcc,
                 fk_APPDDOID, fk_BillBepartment_Id, fk_BillSectorid, fk_provisionId, PlaceOfSupply, PageNo)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, GETDATE(), ?, ?, ?, ?, GETDATE(), ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 0, 0, 0, ?, ?, ?, ?, ?, ?)
        """, [new_bill_id, bill_type_id, fund_id, anc_id, safe_str(loc_id, 20), fin_id, sector_id, ddo_id, soe_id,
              remarks, sub_voucher, manual_no, bill_dt, net_amt, gross_amt, tax_amt, uid, auto_no, is_submit,
              is_temp_adv, is_ext, auditor_raw, accorded, vide_dt, vide_no, in_favour, is_bank_scroll,
              bill_ddo_id, bill_dept_id, bill_sec_id, prov_id, place_sup, page_no])
        bill_id = new_bill_id
        if bill_id:
            _persist_children(bill_id)
        if bill_id and is_submit:
            steps = BillTrackingModel._resolve_bill_hierarchy_steps(wf_ddo_id, sector_id, bill_type_id, bool(is_ext), auditor_raw, loc_id)
            if steps:
                BillTrackingModel._seed_bill_step(bill_id, steps[0])
        return True, f"Bill {'saved & submitted' if is_submit else 'saved'} successfully. Bill No: {auto_no}", bill_id

    @staticmethod
    def delete_bill(bill_id, user_id=None, default_ddo_id='', is_admin=False):
        bid = safe_str(bill_id, 40)
        if not bid:
            return False, 'Invalid Bill ID.'
        if user_id and not BillTrackingModel.can_user_access_bill(bid, user_id, default_ddo_id=default_ddo_id, is_admin=is_admin):
            return False, 'Unauthorized: You cannot delete another department bill.'
        row = DB.fetch_one("SELECT ISNULL(IsBillSubmit, 0) AS sub, ISNULL(IsFinalApproved, 0) AS fin FROM Acct_Bill_Master WHERE Pk_BillId = ?", [bid])
        if not row:
            return False, 'Bill not found.'
        if row['fin'] or row['sub']:
            return False, 'Cannot delete a submitted or approved bill. Undo Submit first.'
        DB.execute("DELETE FROM Acct_BillApproval_Detail WHERE fk_billId = ?", [bid])
        DB.execute("DELETE FROM Acct_AuditorApproval_Details WHERE Fk_BillId = ?", [bid])
        DB.execute("DELETE FROM Acct_PayCellApproval_Details WHERE Fk_BillId = ?", [bid])
        DB.execute("DELETE FROM Acct_Bill_Mst_Tax WHERE fk_billId = ?", [bid])
        DB.execute("DELETE FROM Acct_Fvc_Bill WHERE fk_billId = ?", [bid])
        DB.execute("DELETE FROM Acct_BillBudgetHead_Trn WHERE fk_billid = ?", [bid])
        DB.execute("DELETE FROM Acct_Bill_Master WHERE Pk_BillId = ?", [bid])
        return True, 'Bill deleted successfully.'

    @staticmethod
    def undo_submit_bill(bill_id, user_id=None, default_ddo_id='', is_admin=False):
        bid = safe_str(bill_id, 40)
        if not bid:
            return False, 'Invalid Bill ID.'
        if user_id and not BillTrackingModel.can_user_access_bill(bid, user_id, default_ddo_id=default_ddo_id, is_admin=is_admin):
            return False, 'Unauthorized: You cannot undo submit on another department bill.'
        row = DB.fetch_one("SELECT ISNULL(IsBillSubmit, 0) AS sub, ISNULL(IsFinalApproved, 0) AS fin, ISNULL(IsSenttoAcc, 0) AS acc FROM Acct_Bill_Master WHERE Pk_BillId = ?", [bid])
        if not row:
            return False, 'Bill not found.'
        if row['fin'] or row['acc']:
            return False, 'Cannot undo submit on an already approved or accounts-posted bill.'
        if not row['sub']:
            return False, 'Bill is not currently submitted.'
        has_acted = (
            DB.fetch_scalar("SELECT TOP 1 1 FROM Acct_BillApproval_Detail WHERE fk_billId = ? AND ApprovedStatus IN ('A', 'R')", [bid])
            or DB.fetch_scalar("SELECT TOP 1 1 FROM Acct_AuditorApproval_Details WHERE Fk_BillId = ? AND BillStatus IN ('A', 'R')", [bid])
            or DB.fetch_scalar("SELECT TOP 1 1 FROM Acct_PayCellApproval_Details WHERE Fk_BillId = ? AND BillStatus IN ('A', 'R')", [bid])
        )
        if has_acted:
            return False, 'Cannot undo submit after an approver or auditor has already acted on this bill.'
        DB.execute("UPDATE Acct_Bill_Master SET IsBillSubmit = 0 WHERE Pk_BillId = ?", [bid])
        DB.execute("DELETE FROM Acct_BillApproval_Detail WHERE fk_billId = ? AND ApprovedStatus = 'P'", [bid])
        DB.execute("DELETE FROM Acct_AuditorApproval_Details WHERE Fk_BillId = ? AND BillStatus = 'P'", [bid])
        DB.execute("DELETE FROM Acct_PayCellApproval_Details WHERE Fk_BillId = ? AND BillStatus = 'P'", [bid])
        return True, 'Bill submission undone successfully.'

    @staticmethod
    def get_objection_bills(ddo_id='', bill_type_ids=None):
        where, params = "WHERE ISNULL(IsReject, 0) = 1", []
        if ddo_id:
            where += " AND Fk_ddoId = ?"
            params.append(ddo_id)
        if bill_type_ids:
            ph = ','.join(['?'] * len(bill_type_ids))
            where += f" AND Fk_BillTypeId IN ({ph})"
            params.extend(bill_type_ids)
        return DB.fetch_all(f"SELECT TOP 100 Pk_BillId AS id, ISNULL(AutogenerateBillNo, ManualBillNo) AS name FROM Acct_Bill_Master {where} ORDER BY BillDate DESC", params)

    @staticmethod
    def get_pending_security_refunds(ddo_id=''):
        if not ddo_id:
            return []
        return DB.fetch_all("""
            SELECT M.Pk_Id AS id, M.ExcelNo AS challan_no,
                   CONVERT(VARCHAR(10), M.ExcelDate, 103) AS challan_date,
                   ISNULL(D.Description, M.fk_ddoId) AS ddo_name,
                   M.fk_voucherid AS voucher_id,
                   ISNULL((
                       SELECT SUM(ISNULL(CD.Amount, 0))
                       FROM Acct_DDOIncomeLedgerExcel_Tran T
                       INNER JOIN Acct_DDOIncomeLedgerExcelChequeDetail_Tran CD ON CD.Fk_DDOIncomeLedgerExcelLedgerId = T.Pk_Id
                       WHERE T.Fk_ExcelId = M.Pk_Id
                   ), 0) AS sec_amount,
                   'Security Refund' AS remarks
            FROM Acct_DDOIncomeLedgerExcel_Mst M
            INNER JOIN Acct_Voucher_Master V ON M.fk_voucherid = V.pk_voucherid
            LEFT JOIN DDO_Mst D ON M.fk_ddoId = D.pk_ddoid
            WHERE M.fk_ddoId = ? AND M.fk_feeId = 8
              AND ISNULL(M.IsApproved, 0) = 1 AND ISNULL(M.Is_Reject, 0) = 0
              AND ISNULL(V.Approved, 0) = 1 AND ISNULL(V.IsCancel, 0) = 0
              AND NOT EXISTS (SELECT 1 FROM Acct_Security_Refund SR WHERE SR.Fk_VoucherId = M.fk_voucherid)
            ORDER BY M.Pk_Id ASC
        """, [safe_str(ddo_id, 25)])

    @staticmethod
    def get_provision_files(ddo_id='', fin_id=''):
        where, params = "WHERE 1=1", []
        if ddo_id:
            where += " AND fk_ddoId = ?"
            params.append(ddo_id)
        if fin_id:
            where += " AND fk_finId = ?"
            params.append(fin_id)
        return DB.fetch_all(f"SELECT TOP 100 pkid AS id, ISNULL(FileNo, '') + CASE WHEN ISNULL(FileName,'')<>'' THEN ' - ' + FileName ELSE '' END AS name FROM Acct_Expenditure_Provision {where} ORDER BY pkid DESC", params)

    @staticmethod
    def get_imprest_advances_paginated(fin_id='', page=1, per_page=10, loc_id=''):
        offset = max(0, (page - 1) * per_page)
        where, params = "WHERE 1=1", []
        if fin_id:
            fin_cnt = DB.fetch_scalar("SELECT COUNT(*) FROM Acct_PermanentAdvance_Mst WHERE Fk_finId = ?", [fin_id]) or 0
            if fin_cnt > 0:
                where += " AND M.Fk_finId = ?"
                params.append(fin_id)
        total = DB.fetch_scalar(f"SELECT COUNT(*) FROM Acct_PermanentAdvance_Mst M {where}", params) or 0
        rows = DB.fetch_all(f"""
            SELECT M.Pk_PerId AS id,
                   CONVERT(VARCHAR(10), M.BillDate, 103) AS bill_date,
                   ISNULL(M.BillNo, '') AS bill_no,
                   ISNULL((SELECT SUM(ISNULL(T.Amount, 0)) FROM Acct_PermanentAdvance_Trn T WHERE T.Fk_perId = M.Pk_PerId), 0) AS net_amt,
                   ISNULL((SELECT TOP 1 T.Fk_partyId FROM Acct_PermanentAdvance_Trn T WHERE T.Fk_perId = M.Pk_PerId), 0) AS party_id,
                   ISNULL((SELECT TOP 1 T.Description FROM Acct_PermanentAdvance_Trn T WHERE T.Fk_perId = M.Pk_PerId), '') AS remarks
            FROM Acct_PermanentAdvance_Mst M
            {where}
            ORDER BY CONVERT(VARCHAR(10), M.BillDate, 103) DESC, M.Pk_PerId DESC
            OFFSET {offset} ROWS FETCH NEXT {per_page} ROWS ONLY
        """, params)
        loc_alias = ''
        if loc_id:
            loc_alias = (DB.fetch_scalar("SELECT ISNULL(locationAlias, '') FROM Location_Mst WHERE pk_locid = ?", [safe_str(loc_id, 25)]) or '').strip()
        prefix = loc_alias or 'CO'
        fy_row = DB.fetch_one("SELECT YEAR(date1) AS y1, YEAR(date2) AS y2 FROM SAL_Financial_Year WHERE pk_finid = ?", [fin_id]) if fin_id else None
        if fy_row and fy_row.get('y1') and fy_row.get('y2'):
            yr_tag = f"{int(fy_row['y1']) % 100:02d}{int(fy_row['y2']) % 100:02d}"
        else:
            yr = datetime.now().strftime('%y')
            yr_tag = f"{yr}{int(yr)+1:02d}"
        like_pat = f"{prefix}/IMPR/{yr_tag}-%"
        existing_nos = DB.fetch_all("SELECT BillNo FROM Acct_PermanentAdvance_Mst WHERE BillNo LIKE ?", [like_pat])
        max_seq = 0
        for e in existing_nos:
            part = (e.get('BillNo') or '').rsplit('-', 1)[-1]
            if part.isdigit():
                max_seq = max(max_seq, int(part))
        next_no = f"{prefix}/IMPR/{yr_tag}-{max_seq + 1}"
        return rows, int(total), next_no

    @staticmethod
    def get_imprest_advance_by_id(pk_id):
        return DB.fetch_one("""
            SELECT M.Pk_PerId AS id,
                   CONVERT(VARCHAR(10), M.BillDate, 103) AS bill_date,
                   ISNULL(M.BillNo, '') AS bill_no,
                   ISNULL((SELECT SUM(ISNULL(T.Amount, 0)) FROM Acct_PermanentAdvance_Trn T WHERE T.Fk_perId = M.Pk_PerId), 0) AS net_amt,
                   ISNULL((SELECT TOP 1 T.Fk_partyId FROM Acct_PermanentAdvance_Trn T WHERE T.Fk_perId = M.Pk_PerId), 0) AS party_id,
                   ISNULL((SELECT TOP 1 T.Description FROM Acct_PermanentAdvance_Trn T WHERE T.Fk_perId = M.Pk_PerId), '') AS remarks
            FROM Acct_PermanentAdvance_Mst M
            WHERE M.Pk_PerId = ?
        """, [safe_str(pk_id, 40)])

    @staticmethod
    def save_imprest_advance(data, user_id, loc_id, fin_id):
        pk_id = safe_str(data.get('pk_id'), 40)
        bill_dt = safe_date_iso(data.get('bill_date')) or datetime.now().strftime('%Y-%m-%d')
        party_id = safe_int(data.get('party_id'), 0)
        amt = safe_float(data.get('gross_amt') or data.get('amount'), 0.0, 0.0)
        remarks = safe_str(data.get('remarks'), 300)
        if amt <= 0:
            return False, 'Amount must be greater than zero.'
        uid = safe_str(user_id, 25)
        if pk_id:
            DB.execute("UPDATE Acct_PermanentAdvance_Mst SET BillDate = ?, Fk_updUserId = ? WHERE Pk_PerId = ?", [bill_dt, uid, pk_id])
            DB.execute("UPDATE Acct_PermanentAdvance_Trn SET Fk_partyId = ?, Description = ?, Amount = ? WHERE Fk_perId = ?", [party_id or None, remarks, amt, pk_id])
            return True, 'Imprest Advance Bill updated successfully.'
        seq = (DB.fetch_scalar("SELECT COUNT(*) + 1 FROM Acct_PermanentAdvance_Mst") or 1)
        yr = datetime.now().strftime('%y')
        bill_no = safe_str(data.get('auto_bill_no'), 40) or f"CO/IMPR/{yr}{int(yr)+1:02d}-{seq}"
        new_id = f"PA-{datetime.now().strftime('%y%m%d%H%M%S')}"
        DB.execute("""
            INSERT INTO Acct_PermanentAdvance_Mst (Pk_PerId, BillNo, BillDate, Fk_locId, Fk_finId, Fk_insUserId)
            VALUES (?, ?, ?, ?, ?, ?)
        """, [new_id, bill_no, bill_dt, safe_str(loc_id, 20), fin_id, uid])
        DB.execute("""
            INSERT INTO Acct_PermanentAdvance_Trn (Fk_perId, Fk_partyId, Description, Amount)
            VALUES (?, ?, ?, ?)
        """, [new_id, party_id or None, remarks, amt])
        return True, f'Imprest Advance Bill saved successfully ({bill_no}).'

    @staticmethod
    def delete_imprest_advance(pk_id):
        pid = safe_str(pk_id, 40)
        if not pid:
            return False, 'Invalid ID.'
        DB.execute("DELETE FROM Acct_PermanentAdvance_Trn WHERE Fk_perId = ?", [pid])
        DB.execute("DELETE FROM Acct_PermanentAdvance_Mst WHERE Pk_PerId = ?", [pid])
        return True, 'Imprest Advance Bill deleted.'

    @staticmethod
    def get_expenditure_provisions(filters, page=1, per_page=10, loc_id='', fin_id=''):
        offset = max(0, (page - 1) * per_page)
        where, params = "WHERE 1=1", []
        if filters.get('ddo_id'):
            where += " AND P.fk_ddoId = ?"
            params.append(filters['ddo_id'])
        if filters.get('sector_id'):
            where += " AND P.fk_sectorId = ?"
            params.append(safe_int(filters['sector_id'], 0))
        if filters.get('fund_id'):
            where += " AND P.fk_fundTypeId = ?"
            params.append(filters['fund_id'])
        if filters.get('anc_id'):
            where += " AND P.fk_anc = ?"
            params.append(safe_int(filters['anc_id'], 0))
        if filters.get('soe_id'):
            where += " AND P.Fk_BudgetHeadId = ?"
            params.append(safe_int(filters['soe_id'], 0))
        if filters.get('file_no'):
            where += " AND P.FileNo LIKE ?"
            params.append(f"%{filters['file_no']}%")
        if filters.get('file_name'):
            where += " AND P.FileName LIKE ?"
            params.append(f"%{filters['file_name']}%")
        if filters.get('from_date'):
            fd = safe_date_iso(filters['from_date'])
            if fd:
                where += " AND P.FileDate >= ?"
                params.append(fd)
        if filters.get('to_date'):
            td = safe_date_iso(filters['to_date'])
            if td:
                where += " AND P.FileDate <= DATEADD(day, 1, CAST(? AS DATE))"
                params.append(td)
        total = DB.fetch_scalar(f"SELECT COUNT(*) FROM Acct_Expenditure_Provision P {where}", params) or 0
        rows = DB.fetch_all(f"""
            SELECT P.pkid AS id, P.FileNo AS file_no, P.FileName AS file_name,
                   CONVERT(VARCHAR(10), P.FileDate, 103) AS file_date,
                   ISNULL(P.Amount, 0) AS amount, ISNULL(P.Remarks, '') AS remarks,
                   ISNULL(D.Description, P.fk_ddoId) AS ddo_name,
                   ISNULL(F.fundtype, '') AS fund_type,
                   ISNULL(H.Headcode, '') AS scheme_code,
                   ISNULL(BH.Description, '') AS soe_name
            FROM Acct_Expenditure_Provision P
            LEFT JOIN DDO_Mst D ON P.fk_ddoId = D.pk_ddoid
            LEFT JOIN fundtype_master F ON P.fk_fundTypeId = F.pk_fundid
            LEFT JOIN Acct_HeadCode H ON P.fk_anc = H.pk_anc
            LEFT JOIN BMS_BudgetHead_Mst BH ON P.Fk_BudgetHeadId = BH.Pk_BudgetHeadId
            {where}
            ORDER BY P.pkid DESC
            OFFSET {offset} ROWS FETCH NEXT {per_page} ROWS ONLY
        """, params)
        loc_alias = ''
        if loc_id:
            loc_alias = (DB.fetch_scalar("SELECT ISNULL(locationAlias, '') FROM Location_Mst WHERE pk_locid = ?", [safe_str(loc_id, 25)]) or '').strip()
        prefix = loc_alias or 'CO'
        fy_row = DB.fetch_one("SELECT YEAR(date1) AS y1, YEAR(date2) AS y2 FROM SAL_Financial_Year WHERE pk_finid = ?", [fin_id]) if fin_id else None
        if fy_row and fy_row.get('y1') and fy_row.get('y2'):
            yr_tag = f"{int(fy_row['y1']) % 100:02d}{int(fy_row['y2']) % 100:02d}"
        else:
            yr = datetime.now().strftime('%y')
            yr_tag = f"{yr}{int(yr)+1:02d}"
        like_pat = f"{prefix}/FN/{yr_tag}-%"
        existing = DB.fetch_all("SELECT FileNo FROM Acct_Expenditure_Provision WHERE FileNo LIKE ?", [like_pat])
        max_seq = 0
        for e in existing:
            part = (e.get('FileNo') or '').rsplit('-', 1)[-1]
            if part.isdigit():
                max_seq = max(max_seq, int(part))
        next_file_no = f"{prefix}/FN/{yr_tag}-{max_seq + 1}"
        return rows, int(total), next_file_no

    @staticmethod
    def save_expenditure_provision(data, user_id, loc_id, fin_id):
        ddo_id = safe_str(data.get('ddo_id'), 20)
        sec_id = safe_int(data.get('sector_id'), 0) or None
        fund_id = safe_str(data.get('fund_id'), 20)
        anc_id = safe_int(data.get('anc_id'), 0) or None
        soe_id = safe_int(data.get('soe_id'), 0) or None
        file_dt = safe_date_iso(data.get('file_date')) or datetime.now().strftime('%Y-%m-%d')
        file_name = safe_str(data.get('file_name'), 150)
        amt = safe_float(data.get('gross_amt') or data.get('amount'), 0.0, 0.0)
        remarks = safe_str(data.get('remarks'), 400)
        if not (ddo_id and file_name and amt > 0):
            return False, 'Department, File Name, and positive Amount are required.'
        seq = (DB.fetch_scalar("SELECT ISNULL(MAX(pkid), 0) + 1 FROM Acct_Expenditure_Provision") or 1)
        yr = datetime.now().strftime('%y')
        file_no = safe_str(data.get('file_no'), 40) or f"CO/FN/{yr}{int(yr)+1:02d}-{seq}"
        uid = safe_str(user_id, 25)
        DB.execute("""
            INSERT INTO Acct_Expenditure_Provision
                (fk_locId, fk_ddoId, fk_sectorId, fk_finId, fk_fundTypeId, fk_anc, Fk_BudgetHeadId,
                 FileNo, FileDate, FileCreatedDate, FileName, Amount, Remarks, fk_insUserId, CreatedTime)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, GETDATE(), ?, ?, ?, ?, GETDATE())
        """, [safe_str(loc_id, 20), ddo_id, sec_id, fin_id, fund_id, anc_id, soe_id, file_no, file_dt, file_name, amt, remarks, uid])
        return True, f'Expenditure Provision saved ({file_no}).'

    @staticmethod
    def get_bill_transfers(fin_id='', is_exp_transfer=False, page=1, per_page=10, ddo_id=''):
        offset = max(0, (page - 1) * per_page)
        tbl = 'Acct_Expenditure_Transfer' if is_exp_transfer else 'Acct_TransferBill_Mst'
        pk_col = 'Pk_Exp_TransferId' if is_exp_transfer else 'Pk_TransferId'
        where, params = "WHERE 1=1", []
        if fin_id:
            where += " AND T.Fk_FromFinId = ?"
            params.append(fin_id)
        if ddo_id:
            where += " AND T.Fk_FromDDOId = ?"
            params.append(safe_str(ddo_id, 25))
        total = DB.fetch_scalar(f"SELECT COUNT(*) FROM {tbl} T {where}", params) or 0
        rows = DB.fetch_all(f"""
            SELECT T.{pk_col} AS id,
                   CAST(YEAR(FY.date1) AS VARCHAR(4)) + '-' + CAST(YEAR(FY.date2) AS VARCHAR(4)) AS fin_year,
                   CONVERT(VARCHAR(10), T.Transfer_Date, 103) AS transfer_date,
                   ISNULL(FF.fundtype, '') AS from_fund,
                   ISNULL(FS.Description, '-') + ' / ' + ISNULL(FD.Description, '') + ' / ' + ISNULL(FH.Headcode, '') AS from_desc,
                   ISNULL(FBH.Description, '') AS from_soe,
                   ISNULL(TF.fundtype, '') AS to_fund,
                   ISNULL(TS.Description, '-') + ' / ' + ISNULL(TD.Description, '') + ' / ' + ISNULL(TH.Headcode, '') AS to_desc,
                   ISNULL(TBH.Description, '') AS to_soe,
                   ISNULL(T.Total_TransferAmt, 0) AS amount,
                   ISNULL(T.Reason, '') AS reason
            FROM {tbl} T
            LEFT JOIN SAL_Financial_Year FY ON T.Fk_FromFinId = FY.pk_finid
            LEFT JOIN fundtype_master FF ON T.Fk_FromFundId = FF.pk_fundid
            LEFT JOIN fundtype_master TF ON T.Fk_ToFundId = TF.pk_fundid
            LEFT JOIN DDO_Mst FD ON T.Fk_FromDDOId = FD.pk_ddoid
            LEFT JOIN DDO_Mst TD ON T.Fk_ToDDOId = TD.pk_ddoid
            LEFT JOIN BMS_Sector_Mst FS ON T.Fk_FromSectorId = FS.Pk_SectorId
            LEFT JOIN BMS_Sector_Mst TS ON T.Fk_ToSectorId = TS.Pk_SectorId
            LEFT JOIN Acct_HeadCode FH ON T.Fk_FromAnc = FH.pk_anc
            LEFT JOIN Acct_HeadCode TH ON T.Fk_ToAnc = TH.pk_anc
            LEFT JOIN BMS_BudgetHead_Mst FBH ON T.Fk_FromSOE = FBH.Pk_BudgetHeadId
            LEFT JOIN BMS_BudgetHead_Mst TBH ON T.Fk_ToSOE = TBH.Pk_BudgetHeadId
            {where}
            ORDER BY T.{pk_col} DESC
            OFFSET {offset} ROWS FETCH NEXT {per_page} ROWS ONLY
        """, params)
        return rows, int(total)

    @staticmethod
    def save_bill_transfer(data, user_id, loc_id, fin_id):
        trf_no = safe_str(data.get('transfer_no'), 60)
        trf_dt = safe_date_iso(data.get('bill_date')) or datetime.now().strftime('%Y-%m-%d')
        from_ddo = safe_str(data.get('from_ddo_id'), 20)
        to_ddo = safe_str(data.get('to_ddo_id'), 20)
        from_fund = safe_str(data.get('from_fund_id'), 20)
        to_fund = safe_str(data.get('to_fund_id'), 20)
        from_sec = safe_int(data.get('from_sector_id'), 1)
        to_sec = safe_int(data.get('to_sector_id'), 1)
        from_anc = safe_int(data.get('from_anc_id'), 0) or None
        to_anc = safe_int(data.get('to_anc_id'), 0) or None
        from_soe = safe_int(data.get('from_soe_id'), 0) or None
        to_soe = safe_int(data.get('to_soe_id'), 0) or None
        amt = safe_float(data.get('gross_amt') or data.get('amount'), 0.0, 0.0)
        reason = safe_str(data.get('remarks'), 400)
        if not (trf_no and from_ddo and to_ddo and amt > 0):
            return False, 'Transfer No., From/To Department, and positive Transfer Amount are required.'
        new_id = f"TR-{datetime.now().strftime('%y%m%d%H%M%S')}"
        uid = safe_str(user_id, 25)
        DB.execute("""
            INSERT INTO Acct_TransferBill_Mst
                (Pk_TransferId, Transfer_No, Fk_LocId, Fk_FromFundId, Fk_FromFinId, Fk_FromSectorId, Fk_FromAnc, Fk_FromDDOId, Fk_FromSOE,
                 Fk_ToFundId, Fk_ToFinId, Fk_ToSectorId, Fk_ToAnc, Fk_ToDDOId, Fk_ToSOE, Reason, Fk_InsUserID, Transfer_Date, Total_TransferAmt, CreateDate)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, GETDATE())
        """, [new_id, trf_no, safe_str(loc_id, 20), from_fund, fin_id, from_sec, from_anc, from_ddo, from_soe,
              to_fund, fin_id, to_sec, to_anc, to_ddo, to_soe, reason, uid, trf_dt, amt])
        return True, f'Transfer saved successfully ({trf_no}).'

    @staticmethod
    def search_employees(code='', name='', loc_id='', dept_id='', desig_id='', limit=50):
        where, params = "WHERE 1=1", []
        if code:
            where += " AND E.empcode LIKE ?"
            params.append(f"%{safe_str(code, 30)}%")
        if name:
            where += " AND E.empname LIKE ?"
            params.append(f"%{safe_str(name, 80)}%")
        if loc_id:
            where += " AND E.fk_locid = ?"
            params.append(safe_str(loc_id, 20))
        if dept_id:
            where += " AND E.fk_deptid = ?"
            params.append(safe_str(dept_id, 20))
        if desig_id:
            where += " AND E.fk_desgid = ?"
            params.append(safe_str(desig_id, 20))
        return DB.fetch_all(f"""
            SELECT TOP {int(limit)} E.pk_empid AS id, ISNULL(E.empcode, '') AS empcode,
                   ISNULL(E.empname, '') AS empname, ISNULL(D.designation, '') AS designation,
                   ISNULL(DP.description, '') AS dept_name, ISNULL(L.locname, '') AS loc_name,
                   ISNULL(E.permanentAddress, '') AS address, ISNULL(E.email, '') AS email,
                   ISNULL(E.bankaccountno, '') AS acc_no, ISNULL(E.panno, '') AS pan
            FROM SAL_Employee_Mst E
            LEFT JOIN SAL_Designation_Mst D ON E.fk_desgid = D.pk_desgid
            LEFT JOIN Department_Mst DP ON E.fk_deptid = DP.pk_deptid
            LEFT JOIN Location_Mst L ON E.fk_locid = L.pk_locid
            {where}
            ORDER BY E.empname ASC
        """, params)

    @staticmethod
    def get_locations():
        return DB.fetch_all("SELECT pk_locid AS id, locname AS name FROM Location_Mst ORDER BY locname")

    @staticmethod
    def get_departments():
        return DB.fetch_all("SELECT pk_deptid AS id, description AS name FROM Department_Mst ORDER BY description")

    @staticmethod
    def get_deduction_heads():
        return DB.fetch_all("""
            SELECT pk_partyid AS id, [Party Name] AS name
            FROM Acct_Party_Mst
            WHERE fk_partyCatId = 15
            ORDER BY [Party Name] ASC
        """)

    @staticmethod
    def get_in_favour_of_list():
        return [
            'Branch Manager, SBI, Mini Secretariat, Hisar',
            'Comptroller, CCS HAU, Hisar',
            'DEO CCS HAU, Hisar',
            'Head Landscaping Unit, CCS HAU, Hisar',
            'ITO Hisar',
            'LIC Of India, Hisar',
            'SBI CCS HAU HISAR',
            'Secretary Employee Community Center CCS HAU Hisar',
            'Secretary Faculty Club CCS HAU, Hisar',
            'The Hisar Adarsh Urban & Rural',
            'XEN (Electrical) CCS HAU, Hisar',
            'The Registrar , GJUST, Hisar',
            'The President, NTEWA, GJUST, Hisar',
            'The Registrar, (EWF, A/c), GJUST, Hisar',
            'The B.M, LIC of India, GIS, Karnal',
            'Branch Manager,Cooprative bank,HAU, Hisar',
            'Hisar Distt. Evergreen Banks Govt. Employ Coop. SE & TC Society Ltd. Hisar',
            'The Hisar Bhartia Daktar & Govt. Emp. Coop. (SE) T/C Society Ltd. Hisar',
            'Comptroller, GBPUAE & T, Pantnagar',
            'Comptroller, LUVAS, Hisar',
            'DDO',
        ]

    @staticmethod
    def get_pending_salary_bills(ddo_id='', bill_type_id=0):
        if not ddo_id or not safe_int(bill_type_id, 0):
            return []
        return DB.fetch_all("""
            SELECT TOP 50 S.pk_billid AS id, S.billno AS name
            FROM SAL_Salary_Bill_Mst S
            WHERE S.fk_ddoid = ? AND ISNULL(S.fk_yearid, 0) >= 2018
              AND NOT EXISTS (SELECT 1 FROM Acct_BillSalaryID_Mapping M WHERE M.fk_SalBillId = S.pk_billid)
            ORDER BY S.fk_yearid DESC, S.fk_monthid DESC, S.pk_billid DESC
        """, [safe_str(ddo_id, 25)])

    @staticmethod
    def get_pending_sal_deduction_bills(ddo_id='', party_id=0, month_id=0, year_id=0, hrms_bt_id=0):
        if not (ddo_id and safe_int(party_id, 0) and safe_int(month_id, 0) and safe_int(year_id, 0)):
            return []
        pname = DB.fetch_scalar("SELECT [Party Name] FROM Acct_Party_Mst WHERE pk_partyid = ?", [safe_int(party_id, 0)]) or ''
        rows = DB.fetch_all("""
            SELECT TOP 50 S.pk_billid AS id, S.billno AS billno
            FROM SAL_Salary_Bill_Mst S
            WHERE S.fk_ddoid = ? AND S.fk_monthid = ? AND S.fk_yearid = ?
              AND NOT EXISTS (SELECT 1 FROM Acct_DeductionBillParty_Mapp DM WHERE DM.fk_Salbillid = S.pk_billid AND DM.fk_partyid = ?)
            ORDER BY S.pk_billid DESC
        """, [safe_str(ddo_id, 25), safe_int(month_id, 0), safe_int(year_id, 0), safe_int(party_id, 0)])
        return [{'id': r['id'], 'name': f"{r['billno']}-{pname}" if pname else r['billno']} for r in rows]

    @staticmethod
    def get_academic_sessions():
        return DB.fetch_all("SELECT pk_sessionid AS id, sessionname AS name FROM SMS_AcademicSession_Mst ORDER BY sessionname DESC")

    @staticmethod
    def get_journey_modes():
        return DB.fetch_all("SELECT pk_jm AS id, name FROM Acct_Bill_Journey_Mst ORDER BY pk_jm ASC")

    @staticmethod
    def get_pending_ta_requests(page=1, per_page=10):
        offset = max(0, (page - 1) * per_page)
        where = "WHERE T.IsSubmit = 1 AND T.IsBill_Received = 0"
        total = DB.fetch_scalar(f"SELECT COUNT(*) FROM Acct_Emp_TA_Mst T INNER JOIN SAL_Employee_Mst E ON T.Fk_EmpId = E.pk_empid {where}") or 0
        rows = DB.fetch_all(f"""
            SELECT T.Pk_Id AS id,
                   ISNULL(E.empcode, '') AS empcode,
                   ISNULL(E.empname, '') AS empname,
                   ISNULL(L.locname, ISNULL(D.description, '')) AS dept_name,
                   CONVERT(VARCHAR(10), T.CreateBillDate, 103) AS bill_date,
                   ISNULL(T.TotalAmt, 0) AS total_amt
            FROM Acct_Emp_TA_Mst T
            INNER JOIN SAL_Employee_Mst E ON T.Fk_EmpId = E.pk_empid
            LEFT JOIN Location_Mst L ON E.fk_locid = L.pk_locid
            LEFT JOIN Department_Mst D ON E.fk_deptid = D.pk_deptid
            {where}
            ORDER BY T.Pk_Id ASC
            OFFSET {offset} ROWS FETCH NEXT {per_page} ROWS ONLY
        """)
        return rows, int(total)

    @staticmethod
    def get_pending_deduction_bills(ddo_id='', tax_keyword='', limit=40):
        where, params = "WHERE ISNULL(M.IsReject, 0) = 0", []
        if ddo_id:
            where += " AND M.Fk_ddoId = ?"
            params.append(ddo_id)
        if tax_keyword:
            where += " AND T.Description LIKE ?"
            params.append(f"%{tax_keyword}%")
        return DB.fetch_all(f"""
            SELECT TOP {int(limit)} M.Pk_BillId AS bill_id,
                   ISNULL(M.AutogenerateBillNo, M.ManualBillNo) AS bill_no,
                   CONVERT(VARCHAR(10), M.BillDate, 103) AS bill_date,
                   ISNULL(T.Description, '') AS tax_name,
                   ISNULL(X.amount, 0) AS amount,
                   ISNULL(P.[Party Name], ISNULL(M.InFavourOf, '')) AS party_name
            FROM Acct_Bill_Mst_Tax X
            INNER JOIN Acct_Bill_Master M ON X.fk_billId = M.Pk_BillId
            LEFT JOIN Acct_Tax_Mst T ON X.fk_taxId = T.pk_Id
            LEFT JOIN Acct_Party_Mst P ON T.fk_PartyId = P.pk_partyid
            {where}
            ORDER BY M.BillDate DESC
        """, params)

    @staticmethod
    def get_bill_full_detail(bill_id):
        bid = safe_str(bill_id, 40)
        if not bid:
            return None
        mst = DB.fetch_one("""
            SELECT M.*, CONVERT(VARCHAR(10), M.BillDate, 103) AS bill_date_fmt,
                   CONVERT(VARCHAR(10), M.VideDate, 103) AS vide_date_fmt,
                   CONVERT(VARCHAR(10), M.SentToAccDate, 103) AS sent_date_fmt,
                   COALESCE(M.Fk_BudgetHeadId, (SELECT TOP 1 T.fk_budgetheadid FROM Acct_BillBudgetHead_Trn T WHERE T.fk_billid = M.Pk_BillId)) AS resolved_soe_id,
                   ISNULL(BT.Billtype, '') AS bill_type,
                   ISNULL(D.Description, M.Fk_ddoId) AS ddo_name,
                   ISNULL(DAPP.Description, ISNULL(D.Description, M.Fk_ddoId)) AS app_ddo_name,
                   COALESCE(NULLIF(LTRIM(RTRIM(DAPP.TANNo)), ''), NULLIF(LTRIM(RTRIM(D.TANNo)), ''), 'RTKD02742F') AS ddo_tan,
                   ISNULL(DA.Description, ISNULL(M.AccordedBy, '')) AS accorded_by_name,
                   ISNULL(S.Description, '-') AS sector_name,
                   ISNULL(BDEP.description, '') AS bill_dept_name,
                   ISNULL(F.fundtype, '') AS fund_type,
                   ISNULL(H.Headcode, '') AS scheme_code,
                   ISNULL(H.HeadDescription, '') AS scheme_desc,
                   ISNULL(H.Headcode, '') + ' ' + ISNULL(H.HeadDescription, '') AS scheme_name,
                   ISNULL(BH.Description, '') AS soe_name,
                   ISNULL(BN.Description, 'Revenue') AS budget_nature,
                   CAST(YEAR(FY.date1) AS VARCHAR(4)) + '-' + CAST(YEAR(FY.date2) AS VARCHAR(4)) AS fin_year,
                   ISNULL(MM.descriptiion, '') AS fk_month_name,
                   COALESCE(NULLIF(LTRIM(RTRIM(M.ClerkName)), ''), NULLIF(LTRIM(RTRIM(IU.name)), ''), ISNULL(IU.loginname, '')) AS clerk_name,
                   COALESCE(
                       (SELECT TOP 1 NULLIF(LTRIM(RTRIM(U2.name)), '')
                        FROM Acct_BillApproval_Detail A2
                        LEFT JOIN UM_Users_Mst U2 ON A2.fk_userId = U2.pk_userId
                        WHERE A2.fk_billId = M.Pk_BillId AND A2.fk_userId IS NOT NULL
                        ORDER BY A2.pkId ASC),
                       NULLIF(LTRIM(RTRIM(EO.empname)), ''),
                       ''
                   ) AS hod_name
            FROM Acct_Bill_Master M
            LEFT JOIN Acct_BillType_Mst BT ON M.Fk_BillTypeId = BT.pk_billTypeId
            LEFT JOIN DDO_Mst D ON M.Fk_ddoId = D.pk_ddoid
            LEFT JOIN DDO_Mst DAPP ON M.fk_APPDDOID = DAPP.pk_ddoid
            LEFT JOIN DDO_Mst DA ON M.AccordedBy = DA.pk_ddoid
            LEFT JOIN SAL_Employee_Mst EO ON D.fk_DDOOfficerID = EO.pk_empid
            LEFT JOIN UM_Users_Mst IU ON M.Fk_InsUserId = IU.pk_userId
            LEFT JOIN BMS_Sector_Mst S ON M.Fk_SectorId = S.Pk_SectorId
            LEFT JOIN Department_Mst BDEP ON M.fk_BillBepartment_Id = BDEP.pk_deptid
            LEFT JOIN fundtype_master F ON M.Fk_FundId = F.pk_fundid
            LEFT JOIN Acct_HeadCode H ON M.Fk_Anc = H.pk_anc
            LEFT JOIN BMS_BudgetHead_Mst BH ON COALESCE(M.Fk_BudgetHeadId, (SELECT TOP 1 T.fk_budgetheadid FROM Acct_BillBudgetHead_Trn T WHERE T.fk_billid = M.Pk_BillId)) = BH.Pk_BudgetHeadId
            LEFT JOIN BMS_BudgetGroup_Mst BG ON BH.Fk_budgetgroupid = BG.Pk_groupid
            LEFT JOIN BMS_BudgetNature_Mst BN ON BG.Fk_BudgetNatureID = BN.Pk_BudgetNatureID
            LEFT JOIN SAL_Financial_Year FY ON M.Fk_FinId = FY.pk_finid
            LEFT JOIN Month_Mst MM ON M.Fk_MonthId = MM.pk_MonthId
            WHERE M.Pk_BillId = ?
        """, [bid])
        if not mst:
            return None
        fvc = DB.fetch_all("""
            SELECT F.pkId, P.fk_partyCatId AS cat_id, ISNULL(C.Description, '') AS cat_name,
                   F.fk_partyId AS party_id, ISNULL(P.[Party Name], F.InFavourOf) AS party_name,
                   ISNULL(F.Description, '') AS Description,
                   ISNULL(F.FarmBillNo, '') AS FarmBillNo, CONVERT(VARCHAR(10), F.FarmBillDate, 103) AS firm_date,
                   ISNULL(F.Amount, 0) AS amount,
                   ISNULL(P.[Pan No], '') AS pan_no, ISNULL(P.GST_No, '') AS gst_no,
                   ISNULL(P.[Contact No], '') AS contact_no,
                   COALESCE(NULLIF(LTRIM(RTRIM(F.AccNo)), ''), ISNULL(P.[Acc No], '')) AS acc_no,
                   COALESCE(NULLIF(LTRIM(RTRIM(F.IFSCCode)), ''), ISNULL(P.[Ifsc Code], '')) AS ifsc_code,
                   COALESCE(NULLIF(LTRIM(RTRIM(F.BankName)), ''), ISNULL(P.[Bank Name], '')) AS bank_name,
                   ISNULL(P.[Branch Name], '') AS branch_name
            FROM Acct_Fvc_Bill F
            LEFT JOIN Acct_Party_Mst P ON F.fk_partyId = P.pk_partyid
            LEFT JOIN Acct_Party_Category_Mst C ON P.fk_partyCatId = C.pk_partyCatId
            WHERE F.fk_billId = ?
            ORDER BY F.pkId ASC
        """, [bid])
        if not fvc:
            bt_id = mst.get('Fk_BillTypeId')
            if bt_id == 42:
                fvc = DB.fetch_all("""
                    SELECT G.pkId, P.fk_partyCatId AS cat_id, ISNULL(C.Description, '') AS cat_name,
                           G.fk_partyId AS party_id, ISNULL(P.[Party Name], '') AS party_name,
                           ISNULL(G.Description, '') AS Description,
                           ISNULL(G.FarmBillNo, '') AS FarmBillNo, CONVERT(VARCHAR(10), G.FarmBillDate, 103) AS firm_date,
                           ISNULL(G.IGST, 0) AS igst, ISNULL(G.SGST, 0) AS sgst, ISNULL(G.CGST, 0) AS cgst,
                           (ISNULL(G.IGST, 0) + ISNULL(G.SGST, 0) + ISNULL(G.CGST, 0)) AS amount,
                           ISNULL(P.GST_No, '') AS gst_no, ISNULL(P.[Pan No], '') AS pan_no,
                           ISNULL((SELECT TOP 1 TX.amount FROM Acct_FVC_GST_BILL FG
                                   INNER JOIN Acct_Bill_Mst_Tax TX ON TX.fk_billId = FG.fk_Fvc_BillId AND TX.fk_taxId = 3
                                   WHERE FG.fk_BillId = G.fk_billId ORDER BY TX.pk_id), 0) AS taxable_amount
                    FROM Acct_GSTPayment_Detail G
                    LEFT JOIN Acct_Party_Mst P ON G.fk_partyId = P.pk_partyid
                    LEFT JOIN Acct_Party_Category_Mst C ON P.fk_partyCatId = C.pk_partyCatId
                    WHERE G.fk_billId = ?
                    ORDER BY G.pkId ASC
                """, [bid])
            elif bt_id in (46, 47, 48, 49, 50, 52):
                ded_tbl_map = {
                    46: 'Acct_TDSPayment_Detail',
                    47: 'Acct_WDBPayment_Detail',
                    48: 'Acct_EDBPayment_Detail',
                    49: 'Acct_SDBPayment_Detail',
                    50: 'Acct_LCDBPayment_Detail',
                    52: 'Acct_RDBPayment_Detail',
                }
                dtbl = ded_tbl_map.get(bt_id)
                if dtbl and DB.fetch_scalar("SELECT OBJECT_ID(?)", [dtbl]):
                    fvc = DB.fetch_all(f"""
                        SELECT D.pkId, P.fk_partyCatId AS cat_id, ISNULL(C.Description, '') AS cat_name,
                               D.fk_partyId AS party_id, ISNULL(P.[Party Name], '') AS party_name,
                               ISNULL(D.Description, '') AS Description,
                               ISNULL(D.FarmBillNo, '') AS FarmBillNo, CONVERT(VARCHAR(10), D.FarmBillDate, 103) AS firm_date,
                               ISNULL(D.Amount, 0) AS amount,
                               ISNULL(P.GST_No, '') AS gst_no, ISNULL(P.[Pan No], '') AS pan_no
                        FROM [{dtbl}] D
                        LEFT JOIN Acct_Party_Mst P ON D.fk_partyId = P.pk_partyid
                        LEFT JOIN Acct_Party_Category_Mst C ON P.fk_partyCatId = C.pk_partyCatId
                        WHERE D.fk_billId = ?
                        ORDER BY D.pkId ASC
                    """, [bid])
        if not fvc:
            fvc = DB.fetch_all("""
                SELECT PB.Pk_id AS pkId, P.fk_partyCatId AS cat_id, ISNULL(C.Description, '') AS cat_name,
                       PB.fk_partyId AS party_id, ISNULL(P.[Party Name], '') AS party_name,
                       ISNULL(PB.Description, '') AS Description,
                       ISNULL(PB.FirmBillNo, '') AS FarmBillNo, CONVERT(VARCHAR(10), PB.FirmBillDate, 103) AS firm_date,
                       ISNULL(PB.Amount, 0) AS amount,
                       ISNULL(P.[Acc No], '') AS acc_no, ISNULL(P.[Ifsc Code], '') AS ifsc_code,
                       ISNULL(P.[Bank Name], '') AS bank_name, ISNULL(P.[Branch Name], '') AS branch_name
                FROM Acct_Permanent_Bill PB
                LEFT JOIN Acct_Party_Mst P ON PB.fk_partyId = P.pk_partyid
                LEFT JOIN Acct_Party_Category_Mst C ON P.fk_partyCatId = C.pk_partyCatId
                WHERE PB.fk_billId = ?
                ORDER BY PB.Pk_id ASC
            """, [bid])
        taxes = DB.fetch_all("""
            SELECT X.fk_taxId, T.Description AS tax_name, ISNULL(X.amount, 0) AS amount, ISNULL(X.Percentage, 0) AS pct,
                   ISNULL(X.Party_Amount, 0) AS party_amount, ISNULL(X.University_Percentage, 0) AS univ_pct,
                   ISNULL(X.University_Amount, 0) AS univ_amount, ISNULL(LTRIM(RTRIM(X.Tax_Type)), '') AS tax_type,
                   ISNULL(X.IGST_Amount, 0) AS igst_amt, ISNULL(X.SGST_Amount, 0) AS sgst_amt, ISNULL(X.CGST_Amount, 0) AS cgst_amt
            FROM Acct_Bill_Mst_Tax X LEFT JOIN Acct_Tax_Mst T ON X.fk_taxId = T.pk_Id
            WHERE X.fk_billId = ?
        """, [bid])
        counters = BillTrackingModel.get_budget_counters(
            mst.get('Fk_FinId'), mst.get('Fk_ddoId'), mst.get('Fk_SectorId'),
            mst.get('Fk_FundId'), mst.get('Fk_Anc'), mst.get('resolved_soe_id')
        )
        approvals = DB.fetch_all("""
            SELECT ISNULL(AL.LevelName, 'Level') AS level_name, A.ApprovedStatus,
                   ISNULL(A.ApprovedRemark, '') AS remark, ISNULL(U.loginname, CAST(A.fk_userId AS VARCHAR(20))) AS by_user,
                   CONVERT(VARCHAR(10), A.ApprovalDate, 103) AS app_date
            FROM Acct_BillApproval_Detail A
            LEFT JOIN Acct_ApprovalLevel_Master AL ON A.fk_appId = AL.Pk_Id
            LEFT JOIN UM_Users_Mst U ON A.fk_userId = U.pk_userId
            WHERE A.fk_billId = ? ORDER BY A.pkId
        """, [bid])
        med_hdr = DB.fetch_one("""
            SELECT MB.*, CONVERT(VARCHAR(10), MB.Fromdate, 103) AS from_date,
                   CONVERT(VARCHAR(10), MB.Todate, 103) AS to_date,
                   ISNULL(E.empcode, '') AS empcode, ISNULL(E.empname, '') AS empname,
                   ISNULL(DS.designation, '') AS designation
            FROM Acct_Medical_Bill MB
            LEFT JOIN SAL_Employee_Mst E ON MB.fk_empId = E.pk_empid
            LEFT JOIN SAL_Designation_Mst DS ON E.fk_desgid = DS.pk_desgid
            WHERE MB.fk_billId = ?
        """, [bid])
        med_relations = DB.fetch_all("""
            SELECT pk_Id, CONVERT(VARCHAR(10), Fromdate, 103) AS from_date,
                   CONVERT(VARCHAR(10), Todate, 103) AS to_date,
                   ISNULL(Amount, 0) AS amount, ISNULL(Relation, '') AS relation,
                   ISNULL(Name, '') AS patient_name, ISNULL(Age, '') AS age,
                   ISNULL(Remarks, '') AS remarks
            FROM Acct_Medical_RelationMap
            WHERE fk_Billid = ?
            ORDER BY pk_Id ASC
        """, [bid])
        ta_hdr = DB.fetch_one("""
            SELECT TB.*, CONVERT(VARCHAR(10), TB.Meeting_Date, 103) AS meeting_date,
                   ISNULL(E.empcode, '') AS empcode,
                   COALESCE(NULLIF(LTRIM(RTRIM(E.empname)), ''), ISNULL(TB.EmpName, '')) AS empname,
                   COALESCE(NULLIF(LTRIM(RTRIM(DS.designation)), ''), ISNULL(TB.EmpDesg, '')) AS designation
            FROM Acct_TA_Bill TB
            LEFT JOIN SAL_Employee_Mst E ON TB.fk_empId = E.pk_empid
            LEFT JOIN SAL_Designation_Mst DS ON E.fk_desgid = DS.pk_desgid
            WHERE TB.fk_billId = ?
        """, [bid])
        ta_details = DB.fetch_all("""
            SELECT TD.PkID, ISNULL(TD.From_Station, '') AS from_station,
                   CONVERT(VARCHAR(10), TD.FromDate, 103) AS from_date,
                   ISNULL(TD.FromHour, '') AS from_hour, ISNULL(TD.FromMinute, '') AS from_min, ISNULL(TD.FromTimetype, '') AS from_ampm,
                   ISNULL(TD.To_Station, '') AS to_station,
                   CONVERT(VARCHAR(10), TD.ToDate, 103) AS to_date,
                   ISNULL(TD.ToHour, '') AS to_hour, ISNULL(TD.ToMinute, '') AS to_min, ISNULL(TD.ToTimeType, '') AS to_ampm,
                   ISNULL(JM.name, '') AS mode_name, ISNULL(TD.JourneyKm, '') AS journey_km,
                   ISNULL(TD.JourneyAmount, 0) AS journey_amt, ISNULL(TD.MileageAmount, 0) AS mileage_amt,
                   ISNULL(TD.AllowanceAmount, 0) AS allowance_amt, ISNULL(TD.ExpenseAmount, 0) AS expense_amt,
                   ISNULL(TD.AccomudationCharges, '') AS accom_amt, ISNULL(TD.TotalAmount, '0') AS total_amt
            FROM Acct_TA_Bill_Details TD
            LEFT JOIN Acct_Bill_Journey_Mst JM ON TD.ModeJourney = JM.pk_jm
            WHERE TD.fk_billId = ?
            ORDER BY TD.PkID ASC
        """, [bid])
        ded_map = DB.fetch_one("""
            SELECT TOP 1 DM.fk_Salbillid, DM.fk_partyid, ISNULL(P.[Party Name], '') AS party_name,
                   ISNULL(SB.billno, '') AS sal_billno
            FROM Acct_DeductionBillParty_Mapp DM
            LEFT JOIN Acct_Party_Mst P ON DM.fk_partyid = P.pk_partyid
            LEFT JOIN SAL_Salary_Bill_Mst SB ON DM.fk_Salbillid = SB.pk_billid
            WHERE DM.fk_Billid = ?
        """, [bid])
        sal_map = DB.fetch_one("""
            SELECT TOP 1 SM.fk_SalBillId, ISNULL(SB.billno, '') AS sal_billno
            FROM Acct_BillSalaryID_Mapping SM
            LEFT JOIN SAL_Salary_Bill_Mst SB ON SM.fk_SalBillId = SB.pk_billid
            WHERE SM.fk_billid = ?
        """, [bid])
        hrms_counters = None
        if mst.get('Fk_BillTypeId') in (7, 8, 34, 39, 41):
            hrms_counters = {
                'pay': BillTrackingModel.get_budget_counters(mst.get('Fk_FinId'), mst.get('Fk_ddoId'), mst.get('Fk_SectorId'), mst.get('Fk_FundId'), mst.get('Fk_Anc'), 1),
                'da': BillTrackingModel.get_budget_counters(mst.get('Fk_FinId'), mst.get('Fk_ddoId'), mst.get('Fk_SectorId'), mst.get('Fk_FundId'), mst.get('Fk_Anc'), 2),
                'cpf': BillTrackingModel.get_budget_counters(mst.get('Fk_FinId'), mst.get('Fk_ddoId'), mst.get('Fk_SectorId'), mst.get('Fk_FundId'), mst.get('Fk_Anc'), 3),
            }
        adv_items = DB.fetch_all("""
            SELECT A.Pk_id AS pkId, P.fk_partyCatId AS cat_id, ISNULL(C.Description, '') AS cat_name,
                   A.fk_partyId AS party_id, ISNULL(P.[Party Name], '') AS party_name,
                   ISNULL(A.Remarks, '') AS Description, '' AS FarmBillNo, '' AS firm_date,
                   ISNULL(A.Amount, 0) AS amount,
                   ISNULL(P.[Acc No], '') AS acc_no,
                   ISNULL(P.[Ifsc Code], '') AS ifsc_code,
                   ISNULL(P.[Bank Name], '') AS bank_name,
                   ISNULL(P.[Branch Name], '') AS branch_name
            FROM Acct_Advance_Bill A
            LEFT JOIN Acct_Party_Mst P ON A.fk_partyId = P.pk_partyid
            LEFT JOIN Acct_Party_Category_Mst C ON P.fk_partyCatId = C.pk_partyCatId
            WHERE A.fk_billId = ?
            ORDER BY A.Pk_id ASC
        """, [bid])
        if not fvc and adv_items:
            fvc = adv_items
        stipend_items = DB.fetch_all("""
            SELECT SB.Pk_stp_id, SB.fk_sid,
                   ISNULL(S.fullname, 'List of students enclosed') AS student_name,
                   ISNULL(S.enrollmentno, '---------') AS roll_no,
                   ISNULL(D.degreename, '') AS degree_name,
                   CONVERT(VARCHAR(10), SB.Fromdate, 103) AS from_date,
                   CONVERT(VARCHAR(10), SB.Todate, 103) AS to_date,
                   ISNULL(SB.rate, 0) AS rate,
                   ISNULL(SB.Amount, 0) AS amount,
                   ISNULL(SB.Remarks, '') AS remarks
            FROM Acct_Student_Stipend_Bill SB
            LEFT JOIN SMS_Student_Mst S ON SB.fk_sid = S.pk_sid
            LEFT JOIN SMS_Degree_Mst D ON S.fk_degreeid = D.pk_degreeid
            WHERE SB.fk_billid = ?
            ORDER BY SB.Pk_stp_id ASC
        """, [bid])
        vch_info = DB.fetch_one("""
            SELECT TOP 1
                   CASE WHEN ISNULL(V.Cvoucherno, '') <> '' THEN
                       CAST(V.Cvoucherno AS VARCHAR(30)) + CASE WHEN V.Cvouchercode = 31 THEN '-PA' ELSE '-A' END
                   ELSE '' END AS voucher_no,
                   CONVERT(VARCHAR(10), V.Cvoucherdate, 103) AS voucher_date,
                   V.Cvoucherdate AS voucher_dt_raw
            FROM Acct_Comp_Voucher_Mst V
            WHERE V.fk_billid = ?
            ORDER BY V.pk_vnoid DESC
        """, [bid]) or {}
        pay_info = DB.fetch_one("""
            SELECT TOP 1 P.Instno AS cheque_no,
                   CONVERT(VARCHAR(10), P.Instdate, 103) AS cheque_date,
                   P.Instdate AS cheque_dt_raw
            FROM Acct_Voucher_BillDetail VB
            INNER JOIN Acct_Voucher_PaymentDetail P ON P.fk_voucherid = VB.fk_voucherid
            WHERE VB.fk_billid = ? AND ISNULL(P.Instno, '') <> ''
            ORDER BY P.Pk_PDID DESC
        """, [bid])
        if pay_info:
            vch_info['cheque_no'] = pay_info.get('cheque_no') or ''
            vch_info['cheque_date'] = pay_info.get('cheque_date') or ''
            vch_info['cheque_dt_raw'] = pay_info.get('cheque_dt_raw')
            if not vch_info.get('voucher_date') and pay_info.get('cheque_date'):
                vch_info['voucher_date'] = pay_info['cheque_date']

        # Exact live Auditor Approval Details trail (Internal/External Auditor, RAO, Voucher Marking, Cheque Marking)
        def _fmt_sql_dt(dt_val):
            if not dt_val or not hasattr(dt_val, 'strftime'):
                return ''
            mon = dt_val.strftime('%b')
            day = str(dt_val.day)
            yr = dt_val.strftime('%Y')
            hr = dt_val.hour % 12 or 12
            ampm = 'PM' if dt_val.hour >= 12 else 'AM'
            ms = int(dt_val.microsecond / 1000)
            return f"{mon} {day} {yr} {hr:2d}:{dt_val.minute:02d}:{dt_val.second:02d}:{ms:03d}{ampm}"

        audit_trail = []
        if mst.get('AuditorId') and mst.get('AuditorApprovedTime'):
            aud = DB.fetch_one("""
                SELECT TOP 1 ISNULL(AM.LevelName, 'Auditor') AS lvl_name, ISNULL(U.loginname, '') AS ulogin
                FROM UM_Users_Mst U
                LEFT JOIN Acct_Auditor_Mst AM ON AM.Fk_userId = U.pk_userId
                WHERE U.pk_userId = ?
            """, [mst['AuditorId']])
            aud_lbl = f"{aud['lvl_name']}/ {aud['ulogin']}" if aud else str(mst['AuditorId'])
            st_map = {'A': 'Approved', 'R': 'Rejected', 'P': 'Pending', 'T': 'Transferred'}
            audit_trail.append({
                'level': aud_lbl,
                'status': st_map.get((mst.get('AuditorStatus') or '').strip().upper(), ''),
                'date': _fmt_sql_dt(mst.get('AuditorApprovedTime')),
                'remarks': (mst.get('AuditorRemarks') or '').strip(),
            })
        rao_rows = DB.fetch_all("""
            SELECT ISNULL(AL.LevelName, 'RAO') AS lvl_name, A.ApprovedStatus, A.ApprovalDate, ISNULL(A.ApprovedRemark, '') AS rem
            FROM Acct_BillApproval_Detail A
            LEFT JOIN Acct_ApprovalLevel_Master AL ON A.fk_appId = AL.Pk_Id
            WHERE A.fk_billId = ? AND UPPER(ISNULL(AL.LevelName, '')) LIKE '%RAO%' AND A.ApprovalDate IS NOT NULL
            ORDER BY A.pkId ASC
        """, [bid])
        for rr in rao_rows:
            st_map = {'A': 'Approved', 'R': 'Rejected', 'P': 'Pending'}
            audit_trail.append({
                'level': rr['lvl_name'],
                'status': st_map.get((rr.get('ApprovedStatus') or '').strip().upper(), ''),
                'date': _fmt_sql_dt(rr.get('ApprovalDate')),
                'remarks': (rr.get('rem') or '').strip(),
            })
        if vch_info.get('voucher_dt_raw'):
            audit_trail.append({'level': 'Voucher Marking', 'status': '', 'date': _fmt_sql_dt(vch_info['voucher_dt_raw']), 'remarks': ''})
        if vch_info.get('cheque_dt_raw'):
            audit_trail.append({'level': 'Cheque Marking', 'status': '', 'date': _fmt_sql_dt(vch_info['cheque_dt_raw']), 'remarks': ''})

        return {
            'mst': mst, 'fvc': fvc, 'adv_items': adv_items, 'stipend_items': stipend_items,
            'vch_info': vch_info, 'audit_trail': audit_trail,
            'taxes': taxes, 'approvals': approvals, 'counters': counters,
            'med_hdr': med_hdr, 'med_relations': med_relations, 'ta_hdr': ta_hdr, 'ta_details': ta_details,
            'ded_map': ded_map, 'sal_map': sal_map, 'hrms_counters': hrms_counters,
        }

    @staticmethod
    def get_bill_print_balance_summary(bill_id, soe_id=None):
        """Fast set-based replica of live dbo.Acct_BillBalance_Summary(bill_id, soe_id)."""
        bid = safe_str(bill_id, 40)
        m = DB.fetch_one("""
            SELECT M.Pk_BillId, M.Fk_ddoId, M.Fk_SectorId, M.Fk_FundId, M.Fk_Anc, M.Fk_FinId,
                   M.Fk_BillTypeId, M.BillDate, M.SNo, M.GrossBillAmount, M.BillAmount, M.IsReject,
                   COALESCE(?, M.Fk_BudgetHeadId, (SELECT TOP 1 T.fk_budgetheadid FROM Acct_BillBudgetHead_Trn T WHERE T.fk_billid = M.Pk_BillId)) AS soe_id
            FROM Acct_Bill_Master M
            WHERE M.Pk_BillId = ?
        """, [soe_id, bid])
        if not m or not m.get('soe_id'):
            amt = float((m or {}).get('GrossBillAmount') or (m or {}).get('BillAmount') or 0)
            return {'allotted': 0.0, 'bill_amount': amt, 'prev_bills': 0.0, 'total_todate': amt, 'balance': -amt}

        ddo_id = m['Fk_ddoId']
        sec_id = m['Fk_SectorId']
        fund_id = m['Fk_FundId']
        anc_id = m['Fk_Anc']
        fin_id = m['Fk_FinId']
        bh_id = m['soe_id']
        bill_dt = m['BillDate']
        sno = m['SNo']

        try:
            allotted = float(DB.fetch_scalar(
                "SELECT ISNULL(dbo.GetBudgetOfBudgetHead(?, ?, ?, ?, ?, 2, ?, GETDATE()), 0)",
                [fin_id, ddo_id, fund_id, sec_id, anc_id, bh_id]
            ) or 0)
        except Exception:
            allotted = float(BillTrackingModel.get_budget_counters(fin_id, ddo_id, sec_id, fund_id, anc_id, bh_id).get('allotted', 0))

        try:
            bill_amt = float(DB.fetch_scalar(
                "SELECT ISNULL(dbo.Acct_GetActual_BillAmount(?, ?), 0)", [bid, bh_id]
            ) or 0)
        except Exception:
            bill_amt = float(m.get('GrossBillAmount') or m.get('BillAmount') or 0)

        prev_amt, run_amt = 0.0, 0.0
        try:
            agg = DB.fetch_one("""
                SELECT
                    ISNULL(SUM(CASE WHEN (B.BillDate < ? OR (B.BillDate = ? AND B.SNo < ?))
                        THEN CASE
                            WHEN B.Fk_BillTypeId = 7 AND T.Fk_BudgetHeadId = 3
                                THEN CAST(ISNULL(B.CPF_Amt, 0) AS DECIMAL(18,2)) + CAST(ISNULL(B.GPF_Amt, 0) AS DECIMAL(18,2)) + CAST(ISNULL(B.NPS_Amt, 0) AS DECIMAL(18,2))
                            WHEN B.Fk_BillTypeId IN (7,8,9,17,18,19,20,21,22,23,24,25,26,32,34,38,39,41)
                                THEN ISNULL(T.Amount, 0)
                            WHEN B.Fk_BillTypeId IN (2,5,6)
                                THEN ISNULL(B.GrossBillAmount, ISNULL(B.BillAmount, 0)) + ISNULL(B.TaxTotal, 0)
                            WHEN B.Fk_BillTypeId = 3
                                THEN ISNULL(MB.med_amt, ISNULL(B.BillAmount, ISNULL(T.Amount, 0))) - ISNULL(MB.adv_amt, 0)
                            WHEN B.Fk_BillTypeId = 4
                                THEN ISNULL(B.GrossBillAmount, ISNULL(B.BillAmount, 0)) - ISNULL(TA.adv_amt, 0)
                            ELSE ISNULL(B.BillAmount, ISNULL(T.Amount, 0))
                        END
                        ELSE 0 END), 0) AS prev_amt,
                    ISNULL(SUM(CASE WHEN (B.BillDate < ? OR (B.BillDate = ? AND B.SNo <= ?))
                        THEN CASE
                            WHEN B.Fk_BillTypeId = 7 AND T.Fk_BudgetHeadId = 3
                                THEN CAST(ISNULL(B.CPF_Amt, 0) AS DECIMAL(18,2)) + CAST(ISNULL(B.GPF_Amt, 0) AS DECIMAL(18,2)) + CAST(ISNULL(B.NPS_Amt, 0) AS DECIMAL(18,2))
                            WHEN B.Fk_BillTypeId IN (7,8,9,17,18,19,20,21,22,23,24,25,26,32,34,38,39,41)
                                THEN ISNULL(T.Amount, 0)
                            WHEN B.Fk_BillTypeId IN (2,5,6)
                                THEN ISNULL(B.GrossBillAmount, ISNULL(B.BillAmount, 0)) + ISNULL(B.TaxTotal, 0)
                            WHEN B.Fk_BillTypeId = 3
                                THEN ISNULL(MB.med_amt, ISNULL(B.BillAmount, ISNULL(T.Amount, 0))) - ISNULL(MB.adv_amt, 0)
                            WHEN B.Fk_BillTypeId = 4
                                THEN ISNULL(B.GrossBillAmount, ISNULL(B.BillAmount, 0)) - ISNULL(TA.adv_amt, 0)
                            ELSE ISNULL(B.BillAmount, ISNULL(T.Amount, 0))
                        END
                        ELSE 0 END), 0) AS run_amt
                FROM Acct_Bill_Master B
                INNER JOIN Acct_BillBudgetHead_Trn T ON B.Pk_BillId = T.fk_billId
                LEFT JOIN (
                    SELECT fk_billId, SUM(ISNULL(Amount, 0)) AS med_amt, SUM(ISNULL(AdvanceAmount, 0)) AS adv_amt
                    FROM Acct_Medical_Bill GROUP BY fk_billId
                ) MB ON MB.fk_billId = B.Pk_BillId AND B.Fk_BillTypeId = 3
                LEFT JOIN (
                    SELECT fk_billId, SUM(ISNULL(AdvanceAmount, 0)) AS adv_amt
                    FROM Acct_TA_Bill GROUP BY fk_billId
                ) TA ON TA.fk_billId = B.Pk_BillId AND B.Fk_BillTypeId = 4
                WHERE B.Fk_FinId = ? AND B.Fk_ddoId = ? AND ISNULL(B.Fk_SectorId, 0) = ISNULL(?, 0)
                  AND B.Fk_FundId = ? AND B.Fk_Anc = ?
                  AND T.Fk_BudgetHeadId = ?
                  AND B.BillDate <= ? AND ISNULL(B.IsReject, 0) <> 1
            """, [bill_dt, bill_dt, sno, bill_dt, bill_dt, sno, fin_id, ddo_id, sec_id, fund_id, anc_id, bh_id, bill_dt])
            if agg:
                prev_amt = float(agg.get('prev_amt') or 0)
                run_amt = float(agg.get('run_amt') or 0)
        except Exception:
            prev_amt, run_amt = 0.0, (0.0 if m.get('IsReject') else bill_amt)

        # Apply Bill Transfers, Reappropriations, and Expenditure Transfers up to BillDate
        try:
            tf_out = float(DB.fetch_scalar("""
                SELECT ISNULL(SUM(ISNULL(B.BillAmount, T.Amount)), 0)
                FROM Acct_Bill_Master B
                INNER JOIN Acct_BillBudgetHead_Trn T ON B.Pk_BillId = T.fk_billId
                INNER JOIN Acct_TransferBill_Trn TB ON TB.Fk_billId = B.Pk_BillId
                INNER JOIN Acct_TransferBill_Mst TM ON TM.Pk_TransferId = TB.Fk_TransferId
                WHERE TM.Fk_FromddoId = ? AND ISNULL(TM.Fk_FromSectorId, 0) = ISNULL(?, 0) AND TM.Fk_FromFundId = ? AND TM.Fk_FromAnc = ?
                  AND TM.Fk_FromSOE = ? AND TM.Fk_FromFinId = ? AND TM.Transfer_Date <= ?
            """, [ddo_id, sec_id, fund_id, anc_id, bh_id, fin_id, bill_dt]) or 0)
            tf_in = float(DB.fetch_scalar("""
                SELECT ISNULL(SUM(ISNULL(B.BillAmount, T.Amount)), 0)
                FROM Acct_Bill_Master B
                INNER JOIN Acct_BillBudgetHead_Trn T ON B.Pk_BillId = T.fk_billId
                INNER JOIN Acct_TransferBill_Trn TB ON TB.Fk_billId = B.Pk_BillId
                INNER JOIN Acct_TransferBill_Mst TM ON TM.Pk_TransferId = TB.Fk_TransferId
                WHERE TM.Fk_ToddoId = ? AND ISNULL(TM.Fk_ToSectorId, 0) = ISNULL(?, 0) AND TM.Fk_ToFundId = ? AND TM.Fk_ToAnc = ?
                  AND TM.Fk_ToSOE = ? AND TM.Fk_ToFinId = ? AND TM.Transfer_Date <= ?
            """, [ddo_id, sec_id, fund_id, anc_id, bh_id, fin_id, bill_dt]) or 0)
            reapp_plus = float(DB.fetch_scalar("""
                SELECT ISNULL(SUM(M.Total_Amt), 0)
                FROM BMS_SubDept_Allocation M
                WHERE M.Fk_FromFinId = ? AND M.fk_fromddoid = ? AND M.Fk_FromFundId = ?
                  AND ISNULL(M.Fk_FromSectorId, 0) = ISNULL(?, 0) AND M.Fk_FromAnc = ? AND M.Fk_FromSOE = ?
                  AND M.CreateDate <= ?
            """, [fin_id, ddo_id, fund_id, sec_id, anc_id, bh_id, bill_dt]) or 0)
            exp_in = float(DB.fetch_scalar("""
                SELECT ISNULL(SUM(B.BillAmount), 0)
                FROM Acct_Bill_Master B
                INNER JOIN Acct_Expenditure_Transfer TM ON TM.Fk_BillId = B.Pk_BillId
                WHERE TM.Fk_ToDDOId = ? AND ISNULL(TM.Fk_ToSectorId, 0) = ISNULL(?, 0) AND TM.Fk_ToFundId = ? AND TM.Fk_ToAnc = ?
                  AND TM.Fk_ToSOE = ? AND TM.Fk_ToFinId = ? AND B.Fk_BillTypeId = 30
                  AND TM.CreateDate <= ? AND ISNULL(TM.IsFinalApprove, 0) = 1
            """, [ddo_id, sec_id, fund_id, anc_id, bh_id, fin_id, bill_dt]) or 0)
            exp_out = float(DB.fetch_scalar("""
                SELECT ISNULL(SUM(B.BillAmount), 0)
                FROM Acct_Bill_Master B
                INNER JOIN Acct_Expenditure_Transfer TM ON TM.Fk_BillId = B.Pk_BillId
                WHERE TM.Fk_FromDDOId = ? AND ISNULL(TM.Fk_FromSectorId, 0) = ISNULL(?, 0) AND TM.Fk_FromFundId = ? AND TM.Fk_FromAnc = ?
                  AND TM.Fk_FromSOE = ? AND TM.Fk_FromFinId = ? AND B.Fk_BillTypeId = 30
                  AND TM.CreateDate <= ? AND ISNULL(TM.IsFinalApprove, 0) = 1
            """, [ddo_id, sec_id, fund_id, anc_id, bh_id, fin_id, bill_dt]) or 0)
            prev_amt = prev_amt - tf_out + tf_in + reapp_plus
            run_amt = run_amt - tf_out + tf_in + exp_in - exp_out + reapp_plus
        except Exception:
            pass

        balance = allotted - run_amt
        return {
            'allotted': allotted,
            'bill_amount': bill_amt,
            'prev_bills': prev_amt,
            'total_todate': run_amt,
            'balance': balance,
        }

    @staticmethod
    def get_hrms_bill_print_payload(bill_id):
        """Fetch full HRMS Salary/Arrear cover totals, deduction heads, Pay/ADA budgets, and linked sub-vouchers."""
        bid = safe_str(bill_id, 40)
        mst = DB.fetch_one("SELECT * FROM Acct_Bill_Master WHERE Pk_BillId = ?", [bid])
        if not mst:
            return None
        is_arrear = mst.get('Fk_BillTypeId') in (8, 34, 39, 41) or ('{AR}' in (mst.get('AutogenerateBillNo') or '').upper())

        # Pay (SOE 1) & DA (SOE 2) amounts from Acct_BillBudgetHead_Trn
        trns = DB.fetch_all("SELECT fk_budgetheadid, ISNULL(Amount, 0) AS amt FROM Acct_BillBudgetHead_Trn WHERE fk_billid = ?", [bid])
        soe_map = {int(t['fk_budgetheadid']): float(t['amt'] or 0) for t in trns if t.get('fk_budgetheadid')}
        pay_amt = soe_map.get(1, 0.0)
        da_amt = soe_map.get(2, 0.0)
        if not pay_amt and not da_amt:
            pay_amt = float(mst.get('GrossBillAmount') or mst.get('BillAmount') or 0)
        gross_total = pay_amt + da_amt

        sal_map = DB.fetch_one("SELECT TOP 1 * FROM Acct_BillSalaryID_Mapping WHERE fk_billid = ?", [bid]) or {}
        sal_bill_id = sal_map.get('fk_SalBillId')
        arr_bill_id = sal_map.get('fk_ArrearBillId')
        # Fallback match by billno if mapping missing
        if not sal_bill_id and not is_arrear:
            sal_bill_id = DB.fetch_scalar("SELECT TOP 1 pk_billid FROM SAL_Salary_Bill_Mst WHERE billno = ?", [mst.get('AutogenerateBillNo')])
        if not arr_bill_id and is_arrear:
            arr_bill_id = DB.fetch_scalar("SELECT TOP 1 pk_billid FROM SAL_Arrear_Bill_Mst WHERE billno = ?", [mst.get('AutogenerateBillNo')])

        ded_list = []
        ded_by_cat = {}  # canonical keys for Page 2 landscape breakdown
        loan_head_ids = []
        other_head_ids = []
        ctrl_office = ''
        sal_month = safe_int(mst.get('Fk_MonthId'), 0)
        sal_year = safe_int(mst.get('Fk_YearId'), 0)
        sal_ddo_id = mst.get('fk_APPDDOID') or mst.get('Fk_ddoId') or ''

        if not is_arrear and sal_bill_id:
            sb = DB.fetch_one("""
                SELECT B.*, ISNULL(CO.description, '') AS ctrl_name
                FROM SAL_Salary_Bill_Mst B
                LEFT JOIN Sal_ControllingOffice_Mst CO ON B.fk_controllingid = CO.pk_Controllid
                WHERE B.pk_billid = ?
            """, [sal_bill_id])
            if sb:
                ctrl_office = (sb.get('ctrl_name') or '').strip()
                sal_month = sal_month or safe_int(sb.get('fk_monthId'), 0)
                sal_year = sal_year or safe_int(sb.get('fk_yearId'), 0)
                sal_ddo_id = sb.get('fk_ddoid') or sal_ddo_id

            # Collect all non-zero employee deductions (excluding employer contributions 106/114/149)
            hd_rows = DB.fetch_all("""
                SELECT H.pk_headid, LTRIM(RTRIM(ISNULL(H.description, ''))) AS hname,
                       SUM(ISNULL(D.paid_amount, 0)) AS amt
                FROM SAL_Salary_Master S
                INNER JOIN SAL_SalaryHead_Details D ON S.pk_salid = D.fk_salid
                INNER JOIN SAL_Head_Mst H ON D.fk_headid = H.pk_headid
                WHERE S.fk_billid = ? AND UPPER(ISNULL(H.headtype, '')) = 'D'
                  AND H.pk_headid NOT IN (106, 114, 149)
                GROUP BY H.pk_headid, H.description
                HAVING SUM(ISNULL(D.paid_amount, 0)) > 0
                ORDER BY H.pk_headid
            """, [sal_bill_id])
            ln_rows = DB.fetch_all("""
                SELECT L.fk_headid AS pk_headid, LTRIM(RTRIM(ISNULL(H.description, 'Loan'))) AS hname,
                       SUM(ISNULL(L.amount, 0)) AS amt
                FROM SAL_Salary_Master S
                INNER JOIN SAL_SalaryLoan_Details L ON S.pk_salid = L.fk_salid
                LEFT JOIN SAL_Head_Mst H ON L.fk_headid = H.pk_headid
                WHERE S.fk_billid = ?
                GROUP BY L.fk_headid, H.description
                HAVING SUM(ISNULL(L.amount, 0)) > 0
            """, [sal_bill_id])
            ins_rows = DB.fetch_all("""
                SELECT I.fk_headid AS pk_headid, LTRIM(RTRIM(ISNULL(H.description, 'Insurance'))) AS hname,
                       SUM(ISNULL(I.amount, 0)) AS amt
                FROM SAL_Salary_Master S
                INNER JOIN SAL_SalaryInsurance_Details I ON S.pk_salid = I.fk_salid
                LEFT JOIN SAL_Head_Mst H ON I.fk_headid = H.pk_headid
                WHERE S.fk_billid = ?
                GROUP BY I.fk_headid, H.description
                HAVING SUM(ISNULL(I.amount, 0)) > 0
            """, [sal_bill_id])
            it_amt = float(DB.fetch_scalar("SELECT ISNULL(SUM(ISNULL(IT, 0)), 0) FROM SAL_Salary_Master WHERE fk_billid = ?", [sal_bill_id]) or 0)
            # Track loan heads (excluding GPF Adv 27 & CPF Adv 91 which belong to GPF/CPF vouchers) and other deduction heads
            loan_head_ids = [int(r['pk_headid']) for r in ln_rows if r.get('pk_headid') and int(r['pk_headid']) not in (27, 91)]
            other_pref = [95, 96, 94, 98, 21, 33, 92, 102, 116, 150]
            present_hd = {int(r['pk_headid']) for r in hd_rows if r.get('pk_headid')}
            other_head_ids = [h for h in other_pref if h in present_hd]
            merged = {}
            for r in (hd_rows + ln_rows + ins_rows):
                nm = r['hname']
                merged[nm] = merged.get(nm, 0.0) + float(r['amt'] or 0)
            if it_amt > 0:
                merged['Income Tax'] = merged.get('Income Tax', 0.0) + it_amt
            for k, v in merged.items():
                if v > 0:
                    ded_list.append({'head': k, 'amount': v})
        elif is_arrear and arr_bill_id:
            ab = DB.fetch_one("""
                SELECT B.*, ISNULL(CO.description, '') AS ctrl_name
                FROM SAL_Arrear_Bill_Mst B
                LEFT JOIN Sal_ControllingOffice_Mst CO ON B.fk_Controllid = CO.pk_Controllid
                WHERE B.pk_billid = ?
            """, [arr_bill_id])
            if ab:
                ctrl_office = (ab.get('ctrl_name') or '').strip()
                sal_month = sal_month or safe_int(ab.get('fk_monthId'), 0)
                sal_year = sal_year or safe_int(ab.get('fk_yearId'), 0)
                sal_ddo_id = ab.get('fk_ddoid') or sal_ddo_id
            ahd = DB.fetch_all("""
                SELECT H.pk_headid, LTRIM(RTRIM(ISNULL(H.description, ''))) AS hname,
                       SUM(ISNULL(D.paid_amount, 0)) AS amt
                FROM SAL_Employee_Arrear_Mst A
                INNER JOIN SAL_Employee_ArrearHead_Mst D ON A.pk_arrearid = D.fk_arrearid
                INNER JOIN SAL_Head_Mst H ON D.fk_headid = H.pk_headid
                WHERE A.fk_billid = ? AND UPPER(ISNULL(H.headtype, '')) = 'D'
                  AND H.pk_headid NOT IN (106, 114, 149)
                GROUP BY H.pk_headid, H.description
                HAVING SUM(ISNULL(D.paid_amount, 0)) > 0
            """, [arr_bill_id])
            it_amt = float(DB.fetch_scalar("SELECT ISNULL(SUM(ISNULL(IT, 0)), 0) FROM SAL_Employee_Arrear_Mst WHERE fk_billid = ?", [arr_bill_id]) or 0)
            merged = {}
            for r in ahd:
                merged[r['hname']] = merged.get(r['hname'], 0.0) + float(r['amt'] or 0)
            if it_amt > 0:
                merged['Income Tax'] = merged.get('Income Tax', 0.0) + it_amt
            for k, v in merged.items():
                if v > 0:
                    ded_list.append({'head': k, 'amount': v})

        # Sort deductions cleanly matching live order (GPF Adv, GPF Sub, GPF Opt, Community, Faculty, EWF, GSLIS, IT, LIC, Licence Fee, Marriage Loan, NPS)
        order_keys = ['gpf adv', 'gpf(sub)', 'gpf sub', 'gpf(opt)', 'gpf opt', 'cpf(sub)', 'cpf(adv)', 'cpf(opt)', 'community', 'faculty', 'welfare', 'gslis', 'income tax', 'lic', 'licence', 'house rent', 'marriage', 'nps', 'new pension']
        def _sort_k(item):
            low = item['head'].lower()
            for idx, kw in enumerate(order_keys):
                if kw in low:
                    return (idx, low)
            return (99, low)
        ded_list.sort(key=_sort_k)

        tot_ded = sum(x['amount'] for x in ded_list)
        if not ded_list and gross_total > float(mst.get('BillAmount') or 0):
            tot_ded = gross_total - float(mst.get('BillAmount') or 0)
        net_pay = float(mst.get('BillAmount') or (gross_total - tot_ded))

        # Map canonical deduction buckets for Page 2 Landscape Summary
        for d in ded_list:
            low = d['head'].lower()
            v = d['amount']
            if 'gpf' in low and 'adv' in low: ded_by_cat['gpf_adv'] = ded_by_cat.get('gpf_adv', 0) + v
            elif 'gpf' in low and 'opt' in low: ded_by_cat['gpf_opt'] = ded_by_cat.get('gpf_opt', 0) + v
            elif 'gpf' in low: ded_by_cat['gpf_sub'] = ded_by_cat.get('gpf_sub', 0) + v
            elif 'cpf' in low and 'adv' in low: ded_by_cat['cpf_adv'] = ded_by_cat.get('cpf_adv', 0) + v
            elif 'cpf' in low and 'opt' in low: ded_by_cat['cpf_opt'] = ded_by_cat.get('cpf_opt', 0) + v
            elif 'cpf' in low: ded_by_cat['cpf_sub'] = ded_by_cat.get('cpf_sub', 0) + v
            elif 'nps' in low or 'new pension' in low: ded_by_cat['nps_sub'] = ded_by_cat.get('nps_sub', 0) + v
            elif 'income tax' in low or low == 'it': ded_by_cat['income_tax'] = ded_by_cat.get('income_tax', 0) + v
            elif 'licence' in low or 'house rent' in low: ded_by_cat['house_rent'] = ded_by_cat.get('house_rent', 0) + v
            elif 'gslis' in low: ded_by_cat['gslis'] = ded_by_cat.get('gslis', 0) + v
            elif 'welfare' in low: ded_by_cat['ewf'] = ded_by_cat.get('ewf', 0) + v
            elif 'adarsh' in low: ded_by_cat['adarsh'] = ded_by_cat.get('adarsh', 0) + v
            elif 'co-op' in low or 'coop' in low: ded_by_cat['coop'] = ded_by_cat.get('coop', 0) + v
            elif 'house build' in low or 'hba' in low: ded_by_cat['hbl'] = ded_by_cat.get('hbl', 0) + v
            elif 'festiv' in low: ded_by_cat['festive'] = ded_by_cat.get('festive', 0) + v
            elif 'community' in low: ded_by_cat['ecc'] = ded_by_cat.get('ecc', 0) + v
            elif 'electric' in low: ded_by_cat['elec'] = ded_by_cat.get('elec', 0) + v
            elif 'faculty' in low: ded_by_cat['faculty'] = ded_by_cat.get('faculty', 0) + v
            elif 'lic' in low: ded_by_cat['lic'] = ded_by_cat.get('lic', 0) + v
            elif 'marriage' in low and 'int' in low: ded_by_cat['marriage_int'] = ded_by_cat.get('marriage_int', 0) + v
            elif 'marriage' in low: ded_by_cat['marriage_loan'] = ded_by_cat.get('marriage_loan', 0) + v
            elif 'water' in low: ded_by_cat['water'] = ded_by_cat.get('water', 0) + v
            elif 'wheat' in low: ded_by_cat['wheat'] = ded_by_cat.get('wheat', 0) + v
            elif 'union' in low: ded_by_cat['union'] = ded_by_cat.get('union', 0) + v
            elif 'corona' in low: ded_by_cat['corona'] = ded_by_cat.get('corona', 0) + v
            elif 'misc' in low: ded_by_cat['misc_rec'] = ded_by_cat.get('misc_rec', 0) + v
            else: ded_by_cat['other_rec'] = ded_by_cat.get('other_rec', 0) + v

        pay_bal = BillTrackingModel.get_bill_print_balance_summary(bid, soe_id=1)
        da_bal = BillTrackingModel.get_bill_print_balance_summary(bid, soe_id=2)
        return {
            'is_arrear': is_arrear,
            'sal_bill_id': sal_bill_id,
            'arr_bill_id': arr_bill_id,
            'ctrl_office': ctrl_office,
            'sal_month': sal_month,
            'sal_year': sal_year,
            'sal_ddo_id': sal_ddo_id,
            'pay_amt': pay_amt,
            'da_amt': da_amt,
            'gross_total': gross_total,
            'ded_list': ded_list,
            'tot_ded': tot_ded,
            'net_pay': net_pay,
            'ded_by_cat': ded_by_cat,
            'loan_head_ids': loan_head_ids,
            'other_head_ids': other_head_ids,
            'pay_bal': pay_bal,
            'da_bal': da_bal,
        }

    # ------------------------------------------------------------------
    # APPROVAL PROCESS (ALL 5 LIVE PAGES)
    # ------------------------------------------------------------------
    @staticmethod
    def get_reject_reasons():
        rows = DB.fetch_all("""
            SELECT pk_id AS id, LTRIM(RTRIM(DescriptionEnglish)) AS name
            FROM Acct_Reject_Reason
            WHERE ISNULL(LTRIM(RTRIM(DescriptionEnglish)), '') <> ''
            ORDER BY pk_id ASC
        """)
        if rows:
            return [r['name'] for r in rows]
        return [
            'In Complete Information',
            'Totals are Incorrect',
            'DDO Signature is required at mentioned place',
            'Bill No & Date is not mentioned',
            'Bill is not in prescribed Format',
            'Wrong DDO Bill No',
            'Budget Insufficient',
        ]

    @staticmethod
    def get_approval_ddos(user_id=None, is_admin=False):
        """Return DDOs mapped to the user's Approval Levels (e.g., 51 for RSA_HAU, 1 for HOD_MATH)."""
        if is_admin or not user_id:
            return BillTrackingModel.get_ddos()
        rows = DB.fetch_all("""
            SELECT DISTINCT D.pk_ddoid AS id,
                   CASE WHEN ISNULL(D.Code, '') <> '' THEN '[' + LTRIM(RTRIM(D.Code)) + '] ' + D.Description ELSE D.Description END AS name,
                   D.Description AS short_name
            FROM Acct_ApprovalLevel_UserMapping UM
            INNER JOIN Acct_ApprovalLevel_Master AM ON UM.Fk_appId = AM.Pk_Id
            INNER JOIN DDO_Mst D ON AM.Fk_ddoId = D.pk_ddoid
            WHERE UM.Fk_UserId = ? AND ISNULL(UM.IsActive, 1) = 1 AND ISNULL(AM.IsActive, 1) = 1
            ORDER BY D.Description ASC
        """, [safe_str(user_id, 25)])
        return rows if rows else BillTrackingModel.get_ddos()

    @staticmethod
    def get_approval_bill_types(ddo_id='', sector_id='', user_id=None, is_admin=False):
        """Return Bill Types mapped to the user's Approval Levels for DDO/Sub-Department (exact live cascade)."""
        if is_admin or not user_id:
            return BillTrackingModel.get_bill_types(True)
        where = (
            "WHERE ISNULL(A.IsActive, 1) = 1 "
            "AND EXISTS (SELECT 1 FROM Acct_ApprovalLevel_UserMapping UM "
            "            WHERE UM.Fk_appId = A.Pk_Id AND UM.Fk_UserId = ? AND ISNULL(UM.IsActive, 1) = 1)"
        )
        params = [safe_str(user_id, 25)]
        if ddo_id:
            where += " AND A.Fk_ddoId = ?"
            params.append(safe_str(ddo_id, 25))
        if sector_id:
            where += " AND ISNULL(A.Fk_sectorId, 1) = ?"
            params.append(safe_int(sector_id, 1))
        rows = DB.fetch_all(f"""
            SELECT DISTINCT BT.pk_billTypeId AS id, BT.Billtype AS name
            FROM Acct_ApprovalLevel_Master A
            INNER JOIN Acct_BillType_Mst BT ON A.Fk_billTypeId = BT.pk_billTypeId
            {where}
            ORDER BY BT.Billtype ASC
        """, params)
        if not rows and sector_id:
            # Live Acct_Approve_SentBills populates user's mapped Bill Types across their DDO even if sector differs
            rows = DB.fetch_all("""
                SELECT DISTINCT BT.pk_billTypeId AS id, BT.Billtype AS name
                FROM Acct_ApprovalLevel_Master A
                INNER JOIN Acct_BillType_Mst BT ON A.Fk_billTypeId = BT.pk_billTypeId
                WHERE ISNULL(A.IsActive, 1) = 1
                  AND EXISTS (SELECT 1 FROM Acct_ApprovalLevel_UserMapping UM
                              WHERE UM.Fk_appId = A.Pk_Id AND UM.Fk_UserId = ? AND ISNULL(UM.IsActive, 1) = 1)
                ORDER BY BT.Billtype ASC
            """, [safe_str(user_id, 25)])
        return rows

    @staticmethod
    def get_bill_approval_summary(bill_id, stage='bills', user_id=None, is_admin=False):
        """Exact live 'List of Uploaded Files' + 10-field 'Bill Details' payload for Set Status panel."""
        bid = safe_str(bill_id, 40)
        if not bid:
            return None
        m = DB.fetch_one("""
            SELECT M.Pk_BillId, M.Fk_ddoId, M.fk_APPDDOID, M.Fk_SectorId, M.Fk_BillTypeId, M.fk_locid,
                   ISNULL(D.Description, M.Fk_ddoId) AS ddo_name,
                   ISNULL(S.Description, '-') AS sector_name,
                   ISNULL(F.fundtype, '') AS fund_type,
                   CASE WHEN ISNULL(H.Headcode, '') <> '' THEN H.Headcode + '-' + ISNULL(H.HeadDescription, '') ELSE ISNULL(H.HeadDescription, '') END AS scheme_name,
                   ISNULL(BH.Description, '') AS soe_name,
                   ISNULL(BT.Billtype, '') AS bill_type,
                   ISNULL(M.AutogenerateBillNo, M.ManualBillNo) AS bill_no,
                   ISNULL(M.BillAmount, 0) AS net_amt,
                   ISNULL(M.GrossBillAmount, M.BillAmount) AS gross_amt,
                   ISNULL(M.IsExternalAuditor, 0) AS is_ext,
                   ISNULL(M.IsSenttoAcc, 0) AS is_sent_acct,
                   CONVERT(VARCHAR(10), M.SentToAccDate, 103) AS sent_acct_date,
                   ISNULL(M.scroll_no, '') AS scroll_no,
                   ISNULL(M.InFavourOf, '') AS in_favour_of,
                   ISNULL(M.Remarks, '') AS bill_remarks,
                   M.AuditorId
            FROM Acct_Bill_Master M
            LEFT JOIN DDO_Mst D ON M.Fk_ddoId = D.pk_ddoid
            LEFT JOIN BMS_Sector_Mst S ON M.Fk_SectorId = S.Pk_SectorId
            LEFT JOIN fundtype_master F ON M.Fk_FundId = F.pk_fundid
            LEFT JOIN Acct_HeadCode H ON M.Fk_Anc = H.pk_anc
            LEFT JOIN BMS_BudgetHead_Mst BH ON M.Fk_BudgetHeadId = BH.Pk_BudgetHeadId
            LEFT JOIN Acct_BillType_Mst BT ON M.Fk_BillTypeId = BT.pk_billTypeId
            WHERE M.Pk_BillId = ?
        """, [bid])
        if not m:
            return None
        # Collect ALL SOEs via Acct_BillBudgetHead_Trn (e.g. Salary bills have (Pay), (DA), (CPF/GPF/NPS))
        soe_rows = DB.fetch_all("""
            SELECT DISTINCT LTRIM(RTRIM(BH.Description)) AS soe
            FROM Acct_BillBudgetHead_Trn T
            INNER JOIN BMS_BudgetHead_Mst BH ON T.fk_budgetheadid = BH.Pk_BudgetHeadId
            WHERE T.fk_billid = ? AND ISNULL(LTRIM(RTRIM(BH.Description)), '') <> ''
            ORDER BY soe ASC
        """, [bid])
        soe_list = [r['soe'] for r in soe_rows]
        if not soe_list and m['soe_name']:
            soe_list = [m['soe_name'].strip()]
        soe_str = ', '.join(f"({x})" for x in soe_list)
        # Party names from Acct_Fvc_Bill or InFavourOf fallback
        parties = [r['pname'] for r in DB.fetch_all("""
            SELECT DISTINCT ISNULL(P.[Party Name], '') AS pname
            FROM Acct_Fvc_Bill FB
            INNER JOIN Acct_Party_Mst P ON FB.fk_partyId = P.pk_partyid
            WHERE FB.fk_billId = ? AND ISNULL(P.[Party Name], '') <> ''
        """, [bid])]
        party_str = '(' + ', '.join(parties) + ')' if parties else (m['in_favour_of'] or '')
        # Current user's / stage's approval row status, level label, remarks
        uid = safe_str(user_id, 25)
        st_code, st_remarks, lvl_label, cur_app_id = 'P', '', '', None
        if stage in ('bills', 'rsa'):
            ap_row = None
            if uid and not is_admin:
                ap_row = DB.fetch_one("""
                    SELECT TOP 1 AD.fk_appId, AD.ApprovedStatus, ISNULL(AD.ApprovedRemark, '') AS rem,
                           CAST(AM.LevelOrder AS VARCHAR(5)) + '/' + ISNULL(AM.LevelName, '') AS lvl
                    FROM Acct_BillApproval_Detail AD
                    LEFT JOIN Acct_ApprovalLevel_Master AM ON AD.fk_appId = AM.Pk_Id
                    WHERE AD.fk_billId = ?
                      AND (EXISTS (SELECT 1 FROM Acct_ApprovalLevel_UserMapping UM WHERE UM.Fk_appId = AD.fk_appId AND UM.Fk_UserId = ? AND ISNULL(UM.IsActive, 1) = 1)
                           OR AD.fk_userId = ?)
                    ORDER BY CASE WHEN AD.ApprovedStatus = 'P' THEN 0 ELSE 1 END, AD.pkId DESC
                """, [bid, uid, uid])
            if not ap_row:
                ap_row = DB.fetch_one("""
                    SELECT TOP 1 AD.fk_appId, AD.ApprovedStatus, ISNULL(AD.ApprovedRemark, '') AS rem,
                           CAST(AM.LevelOrder AS VARCHAR(5)) + '/' + ISNULL(AM.LevelName, '') AS lvl
                    FROM Acct_BillApproval_Detail AD
                    LEFT JOIN Acct_ApprovalLevel_Master AM ON AD.fk_appId = AM.Pk_Id
                    WHERE AD.fk_billId = ?
                    ORDER BY CASE WHEN AD.ApprovedStatus = 'P' THEN 0 ELSE 1 END, AD.pkId DESC
                """, [bid])
            if ap_row:
                cur_app_id = ap_row.get('fk_appId')
                st_code = (ap_row.get('ApprovedStatus') or 'P').strip().upper()[:1]
                st_remarks = ap_row.get('rem') or ''
                lvl_label = ap_row.get('lvl') or ''
        elif stage in ('internal', 'external'):
            at = 'E' if stage == 'external' else 'I'
            au = DB.fetch_one("""
                SELECT TOP 1 AU.BillStatus, ISNULL(AU.Auditor_Remarks, '') AS rem, ISNULL(AM.LevelName, '') AS lvl
                FROM Acct_AuditorApproval_Details AU
                INNER JOIN Acct_Auditor_Mst AM ON AU.Fk_AuditorId = AM.Pk_auditorId
                WHERE AU.Fk_BillId = ? AND AM.AuditorType = ?
                ORDER BY CASE WHEN AU.BillStatus = 'P' THEN 0 ELSE 1 END, AU.Pk_Id DESC
            """, [bid, at])
            if au:
                st_code = (au.get('BillStatus') or 'P').strip().upper()[:1]
                st_remarks = au.get('rem') or ''
                lvl_label = au.get('lvl') or ''
        elif stage == 'paycell':
            pc = DB.fetch_one("""
                SELECT TOP 1 PC.BillStatus, ISNULL(PC.Remarks, '') AS rem, ISNULL(PM.LevelName, 'Pay Cell') AS lvl
                FROM Acct_PayCellApproval_Details PC
                LEFT JOIN Acct_PayCell_Mst PM ON PC.fk_PayId = PM.Pk_PayId
                WHERE PC.Fk_BillId = ?
                ORDER BY CASE WHEN PC.BillStatus = 'P' THEN 0 ELSE 1 END, PC.Pk_Id DESC
            """, [bid])
            if pc:
                st_code = (pc.get('BillStatus') or 'P').strip().upper()[:1]
                st_remarks = pc.get('rem') or ''
                lvl_label = pc.get('lvl') or 'Pay Cell'

        # Auditor display string matching live
        aud_name = ''
        if m.get('AuditorId'):
            ar = DB.fetch_one("""
                SELECT TOP 1 ISNULL(U.loginname, '') AS uname, ISNULL(A.LevelName, '') AS lvl
                FROM Acct_Auditor_Mst A
                LEFT JOIN UM_Users_Mst U ON A.Fk_userId = U.pk_userId
                WHERE A.Fk_userId = ? OR CAST(A.Pk_auditorId AS VARCHAR(20)) = ?
            """, [safe_str(m['AuditorId'], 30), safe_str(m['AuditorId'], 30)])
            if ar:
                aud_name = f"{ar['uname']} ({ar['lvl']}) ({'External' if m['is_ext'] else 'Internal'})"
        if not aud_name:
            aud_name = 'External' if m['is_ext'] else 'Internal'

        # Uploaded files from Acct_Bill_FileUpload_Dtls
        files = DB.fetch_all("""
            SELECT Pk_FileId AS id, ISNULL(Files_Name, Files_Unique_Name) AS name
            FROM Acct_Bill_FileUpload_Dtls
            WHERE Fk_BillId = ?
            ORDER BY Pk_FileId ASC
        """, [bid])
        # Check if this stage is the final approval level (shows Bill Receipt No + Send To Account on live!)
        is_final_level = False
        if stage in ('bills', 'rsa') and cur_app_id:
            eff_ddo = m.get('fk_APPDDOID') or m['Fk_ddoId']
            steps = BillTrackingModel._resolve_bill_hierarchy_steps(
                eff_ddo, m['Fk_SectorId'], m['Fk_BillTypeId'],
                bool(m.get('is_ext')), m.get('AuditorId'), m.get('fk_locid') or '',
            )
            for s in steps:
                if s['kind'] == 'app' and int(s['ref_id']) == int(cur_app_id) and s.get('is_sent_to_acct'):
                    is_final_level = True
                    break

        return {
            'bill_id': bid,
            'ddo_name': m['ddo_name'],
            'sector_name': m['sector_name'],
            'fund_type': m['fund_type'],
            'scheme_name': m['scheme_name'],
            'soe_name': soe_str,
            'bill_type': m['bill_type'],
            'bill_no': m['bill_no'],
            'level_label': lvl_label,
            'party_name': party_str,
            'net_amt': f"{float(m['net_amt'] or 0):.2f}",
            'auditor_label': aud_name,
            'status_code': st_code,
            'remarks': st_remarks,
            'is_editable': (st_code == 'P'),
            'is_final_level': is_final_level,
            'is_sent_acct': bool(m.get('is_sent_acct')),
            'sent_acct_date': m.get('sent_acct_date') or datetime.now().strftime('%d/%m/%Y'),
            'scroll_no': m.get('scroll_no') or '',
            'files': files,
        }

    @staticmethod
    def get_approval_bills_paginated(filters, stage='bills', page=1, per_page=10, user_id=None, is_admin=False):
        offset = max(0, (page - 1) * per_page)
        where, params = "WHERE 1=1", []
        joins = ""
        app_dt_expr = "CONVERT(VARCHAR(10), ISNULL(M.AuditorApprovedTime, M.ModifiedTime), 103)"
        lvl_expr = "''"
        order_by = "M.BillDate DESC, M.Pk_BillId DESC"
        uid = safe_str(user_id, 25)

        if stage in ('bills', 'rsa'):
            joins = (
                " INNER JOIN Acct_BillApproval_Detail AD ON AD.fk_billId = M.Pk_BillId "
                " LEFT JOIN Acct_ApprovalLevel_Master AM ON AD.fk_appId = AM.Pk_Id "
            )
            app_dt_expr = "CONVERT(VARCHAR(10), AD.ApprovalDate, 103)"
            lvl_expr = "ISNULL(CAST(AM.LevelOrder AS VARCHAR(5)) + '-' + ISNULL(AM.LevelName, ''), '')"
            order_by = "M.BillDate ASC, M.AutogenerateBillNo ASC, M.Pk_BillId ASC" if stage == 'bills' else "M.BillDate DESC, M.AutogenerateBillNo ASC, M.Pk_BillId DESC"
            st = (filters.get('status') or 'P').strip().upper()[:1]
            where += " AND AD.ApprovedStatus = ?"
            params.append(st)
            if filters.get('approval_level_id'):
                where += " AND AD.fk_appId = ?"
                params.append(safe_int(filters['approval_level_id'], 0))
            if uid and not is_admin:
                # Strict live scoping: approver only sees rows for their mapped Acct_ApprovalLevel_UserMapping levels (or rows they personally acted on)
                where += (
                    " AND (EXISTS (SELECT 1 FROM Acct_ApprovalLevel_UserMapping UM "
                    "              WHERE UM.Fk_appId = AD.fk_appId AND UM.Fk_UserId = ? AND ISNULL(UM.IsActive, 1) = 1) "
                    "      OR AD.fk_userId = ?)"
                )
                params.extend([uid, uid])
            elif stage == 'rsa':
                where += (
                    " AND (ISNULL(AM.LevelOrder, 0) >= 3 OR UPPER(ISNULL(AM.LevelName, '')) LIKE '%RSA%' "
                    "      OR UPPER(ISNULL(AM.LevelName, '')) LIKE '%JD%' OR UPPER(ISNULL(AM.LevelName, '')) LIKE '%GOV%' "
                    "      OR UPPER(ISNULL(AM.LevelName, '')) LIKE '%HAU%')"
                )
        elif stage == 'paycell':
            joins = (
                " INNER JOIN Acct_PayCellApproval_Details PC ON PC.Fk_BillId = M.Pk_BillId "
                " LEFT JOIN Acct_PayCell_Mst PM ON PC.fk_PayId = PM.Pk_PayId "
            )
            app_dt_expr = "CONVERT(VARCHAR(10), PC.Status_Date, 103)"
            lvl_expr = "ISNULL(PM.LevelName, 'Pay Cell')"
            order_by = "(SELECT MAX(AD2.ApprovalDate) FROM Acct_BillApproval_Detail AD2 WHERE AD2.fk_billId = M.Pk_BillId AND AD2.ApprovedStatus = 'A') ASC, M.BillDate ASC, M.Pk_BillId ASC"
            if filters.get('pay_cell_id'):
                where += " AND PC.fk_PayId = ?"
                params.append(safe_int(filters['pay_cell_id'], 0))
            elif uid and not is_admin:
                pc_ids = BillTrackingModel.get_user_paycell_ids(uid)
                if not pc_ids:
                    return [], 0
                ph = ','.join('?' for _ in pc_ids)
                where += f" AND PC.fk_PayId IN ({ph})"
                params.extend(pc_ids)
            st = (filters.get('status') or 'P').strip().upper()[:1]
            where += " AND PC.BillStatus = ?"
            params.append(st)
        else:
            # Exact live Acct_Internal_Auditor.aspx ('internal', AuditorType='I') & Acct_External_Auditor.aspx ('external', AuditorType='E')
            aud_type = 'E' if stage == 'external' else 'I'
            joins = (
                " INNER JOIN Acct_AuditorApproval_Details AU ON AU.Fk_BillId = M.Pk_BillId "
                " INNER JOIN Acct_Auditor_Mst AM ON AU.Fk_AuditorId = AM.Pk_auditorId "
            )
            app_dt_expr = "CONVERT(VARCHAR(10), AU.Status_Date, 103)"
            lvl_expr = "ISNULL(AM.LevelName, '')"
            order_by = "M.AutogenerateBillNo ASC, M.BillDate ASC, M.Pk_BillId ASC"
            where += " AND AM.AuditorType = ?"
            params.append(aud_type)
            if uid and not is_admin:
                aud_ids = BillTrackingModel.get_user_auditor_ids(uid, aud_type)
                if not aud_ids:
                    return [], 0
                ph = ','.join('?' for _ in aud_ids)
                where += f" AND AU.Fk_AuditorId IN ({ph})"
                params.extend(aud_ids)
            st = (filters.get('status') or 'P').strip().upper()[:1]
            where += " AND AU.BillStatus = ?"
            params.append(st)

        if filters.get('fin_id'):
            where += " AND M.Fk_FinId = ?"
            params.append(filters['fin_id'])
        if filters.get('ddo_id'):
            where += " AND (M.Fk_ddoId = ? OR M.fk_APPDDOID = ?)"
            params.extend([filters['ddo_id'], filters['ddo_id']])
        if filters.get('sector_id'):
            where += " AND M.Fk_SectorId = ?"
            params.append(safe_int(filters['sector_id'], 0))
        if filters.get('fund_id'):
            where += " AND M.Fk_FundId = ?"
            params.append(filters['fund_id'])
        if filters.get('anc_id'):
            where += " AND M.Fk_Anc = ?"
            params.append(safe_int(filters['anc_id'], 0))
        if filters.get('soe_id'):
            where += " AND (M.Fk_BudgetHeadId = ? OR EXISTS (SELECT 1 FROM Acct_BillBudgetHead_Trn BT2 WHERE BT2.fk_billid = M.Pk_BillId AND BT2.fk_budgetheadid = ?))"
            sid = safe_int(filters['soe_id'], 0)
            params.extend([sid, sid])
        if filters.get('bill_type_id'):
            where += " AND M.Fk_BillTypeId = ?"
            params.append(safe_int(filters['bill_type_id'], 0))
        if filters.get('from_date'):
            fd = safe_date_iso(filters['from_date'])
            if fd:
                where += " AND M.BillDate >= ?"
                params.append(fd)
        if filters.get('to_date'):
            td = safe_date_iso(filters['to_date'])
            if td:
                where += " AND M.BillDate <= DATEADD(day, 1, CAST(? AS DATE))"
                params.append(td)
        if filters.get('bill_no'):
            where += " AND M.AutogenerateBillNo LIKE ?"
            params.append(f"%{filters['bill_no']}%")
        if filters.get('manual_bill_no'):
            where += " AND M.ManualBillNo LIKE ?"
            params.append(f"%{filters['manual_bill_no']}%")
        if filters.get('scroll_no'):
            where += " AND (M.scroll_no LIKE ? OR M.ManualVoucherNo LIKE ?)"
            params.extend([f"%{filters['scroll_no']}%", f"%{filters['scroll_no']}%"])
        if filters.get('gross_amt'):
            ga = safe_float(filters['gross_amt'], -1.0)
            if ga >= 0:
                where += " AND ROUND(ISNULL(M.GrossBillAmount, M.BillAmount), 2) = ROUND(?, 2)"
                params.append(ga)
        if filters.get('net_amt'):
            na = safe_float(filters['net_amt'], -1.0)
            if na >= 0:
                where += " AND ROUND(ISNULL(M.BillAmount, 0), 2) = ROUND(?, 2)"
                params.append(na)

        total = DB.fetch_scalar(f"SELECT COUNT(*) FROM Acct_Bill_Master M {joins} {where}", params) or 0
        rows = DB.fetch_all(f"""
            SELECT M.Pk_BillId AS id,
                   CONVERT(VARCHAR(10), ISNULL(M.CreateBillDate, M.CreatedTime), 103) AS create_date,
                   CONVERT(VARCHAR(10), M.BillDate, 103) AS bill_date,
                   {app_dt_expr} AS approved_date,
                   {lvl_expr} AS level_name,
                   ISNULL(M.AutogenerateBillNo, '') AS bill_no,
                   ISNULL(M.ManualBillNo, '') AS manual_bill_no,
                   M.Fk_BillTypeId AS bill_type_id,
                   ISNULL(BT.Billtype, '') AS bill_type,
                   ISNULL(M.IsBankScroll, 0) AS is_bank_scroll,
                   ISNULL(
                       (SELECT TOP 1 '(' + P.[Party Name] + ')'
                        FROM Acct_Fvc_Bill FB INNER JOIN Acct_Party_Mst P ON FB.fk_partyId = P.pk_partyid
                        WHERE FB.fk_billId = M.Pk_BillId AND ISNULL(P.[Party Name], '') <> ''),
                       ISNULL(
                           (SELECT TOP 1 '(' + P.[Party Name] + ')'
                            FROM Acct_DeductionBillParty_Mapp DM INNER JOIN Acct_Party_Mst P ON DM.fk_partyid = P.pk_partyid
                            WHERE DM.fk_Billid = M.Pk_BillId AND ISNULL(P.[Party Name], '') <> ''),
                           CASE WHEN ISNULL(M.InFavourOf, '') <> '' THEN '(' + M.InFavourOf + ')' ELSE '' END
                       )
                   ) AS party_name,
                   ISNULL(D.Description, M.Fk_ddoId) AS ddo_name,
                   ISNULL(D2.Description, ISNULL(D.Description, M.Fk_ddoId)) AS sal_ddo_name,
                   ISNULL((SELECT TOP 1 CONVERT(VARCHAR(20), AD3.ApprovalDate, 100) FROM Acct_BillApproval_Detail AD3 WHERE AD3.fk_billId = M.Pk_BillId AND AD3.ApprovedStatus = 'A' ORDER BY AD3.ApprovalDate DESC), '') AS rao_sub_date,
                   ISNULL(S.Description, '-') AS sector_name,
                   ISNULL(M.GrossBillAmount, M.BillAmount) AS gross_amt,
                   ISNULL(M.BillAmount, 0) AS net_amt
            FROM Acct_Bill_Master M
            {joins}
            LEFT JOIN Acct_BillType_Mst BT ON M.Fk_BillTypeId = BT.pk_billTypeId
            LEFT JOIN DDO_Mst D ON M.Fk_ddoId = D.pk_ddoid
            LEFT JOIN DDO_Mst D2 ON M.fk_APPDDOID = D2.pk_ddoid
            LEFT JOIN BMS_Sector_Mst S ON M.Fk_SectorId = S.Pk_SectorId
            {where}
            ORDER BY {order_by}
            OFFSET {offset} ROWS FETCH NEXT {per_page} ROWS ONLY
        """, params)
        return rows, int(total)

    @staticmethod
    def _advance_bill_after_step(bill_row, cur_kind, cur_ref_id, force_send_acct=False, scroll_no='', send_acct_date=None):
        """Advance a bill to the next step in Acct_BillApproval_Hierarchy / Acct_ApprovalLevel_Master, or mark Sent to Accounts."""
        bid = bill_row['Pk_BillId']
        eff_ddo = bill_row.get('fk_APPDDOID') or bill_row['Fk_ddoId']
        steps = BillTrackingModel._resolve_bill_hierarchy_steps(
            eff_ddo, bill_row['Fk_SectorId'], bill_row['Fk_BillTypeId'],
            bool(bill_row.get('IsExternalAuditor')), bill_row.get('AuditorId'), bill_row.get('fk_locid') or '',
        )
        cur_idx = -1
        for i, s in enumerate(steps):
            if s['kind'] == cur_kind and int(s['ref_id']) == int(cur_ref_id or 0):
                cur_idx = i
                break
        if cur_idx == -1:
            # Fallback match by kind only if ref_id differed (e.g. admin acting on behalf of a level)
            for i, s in enumerate(steps):
                if s['kind'] == cur_kind:
                    cur_idx = i
                    break

        next_step = steps[cur_idx + 1] if (cur_idx >= 0 and cur_idx + 1 < len(steps)) else None
        cur_marks_acct = (cur_idx >= 0 and steps[cur_idx].get('is_sent_to_acct'))
        if next_step:
            BillTrackingModel._seed_bill_step(bid, next_step)
        if force_send_acct or cur_marks_acct or not next_step:
            dt_iso = safe_date_iso(send_acct_date)
            sc = safe_str(scroll_no, 30)
            if dt_iso:
                DB.execute(
                    "UPDATE Acct_Bill_Master SET IsSenttoAcc = 1, SentToAccDate = ?, scroll_no = CASE WHEN ? <> '' THEN ? ELSE scroll_no END, IsReject = 0 WHERE Pk_BillId = ?",
                    [dt_iso, sc, sc, bid],
                )
            else:
                DB.execute(
                    "UPDATE Acct_Bill_Master SET IsSenttoAcc = 1, SentToAccDate = ISNULL(SentToAccDate, GETDATE()), scroll_no = CASE WHEN ? <> '' THEN ? ELSE scroll_no END, IsReject = 0 WHERE Pk_BillId = ?",
                    [sc, sc, bid],
                )
            if not next_step:
                DB.execute("UPDATE Acct_Bill_Master SET IsFinalApproved = 1, isapproved = 1, approvedstatus = 'A' WHERE Pk_BillId = ?", [bid])
        return next_step

    @staticmethod
    def approve_bill(bill_id, stage, status, remarks, user_id, send_to_acct=False, default_ddo_id='', is_admin=False, reject_reasons=None, scroll_no='', send_acct_date=None):
        bid = safe_str(bill_id, 40)
        if not bid:
            return False, 'warning', 'Invalid Bill ID.'
        uid = safe_str(user_id, 25)
        if not BillTrackingModel.can_user_access_bill(bid, uid, default_ddo_id=default_ddo_id, is_admin=is_admin):
            return False, 'danger', 'Unauthorized: You do not have permission to act on this bill.'
        st = (safe_str(status, 2) or 'A').upper()[:1]
        if st not in ('A', 'R', 'P', 'T'):
            st = 'A'
        rem_parts = [safe_str(remarks, 250)] if remarks else []
        if reject_reasons:
            rem_parts.extend([safe_str(x, 120) for x in reject_reasons if x])
        rem = '; '.join([p for p in rem_parts if p])[:300]

        bill = DB.fetch_one("""
            SELECT Pk_BillId, Fk_ddoId, fk_APPDDOID, Fk_SectorId, Fk_BillTypeId, fk_locid, AuditorId,
                   ISNULL(IsExternalAuditor, 0) AS IsExternalAuditor,
                   ISNULL(IsFinalApproved, 0) AS fin, ISNULL(IsReject, 0) AS rej, ISNULL(IsSenttoAcc, 0) AS sent
            FROM Acct_Bill_Master WHERE Pk_BillId = ?
        """, [bid])
        if not bill:
            return False, 'warning', 'Bill not found.'
        if st == 'R' and bill['rej']:
            return False, 'warning', 'This bill is already marked as Objection/Rejected.'

        if stage == 'paycell':
            pc_ids = BillTrackingModel.get_user_paycell_ids(uid) if not is_admin else []
            if not is_admin and not pc_ids:
                return False, 'danger', 'Unauthorized: You are not assigned to Pay Cell.'
            pend = DB.fetch_one("""
                SELECT TOP 1 Pk_Id, fk_PayId FROM Acct_PayCellApproval_Details
                WHERE Fk_BillId = ? AND BillStatus = 'P'
                ORDER BY Pk_Id ASC
            """, [bid])
            pay_id = pend['fk_PayId'] if pend else (pc_ids[0] if pc_ids else (DB.fetch_scalar("SELECT TOP 1 Pk_PayId FROM Acct_PayCell_Mst WHERE ISNULL(IsActive, 1) = 1") or 1))
            if pend:
                DB.execute("UPDATE Acct_PayCellApproval_Details SET BillStatus = ?, Remarks = ?, Status_Date = GETDATE() WHERE Pk_Id = ?", [st, rem, pend['Pk_Id']])
            else:
                DB.execute("INSERT INTO Acct_PayCellApproval_Details (Fk_BillId, BillStatus, Remarks, Status_Date, fk_PayId) VALUES (?, ?, ?, GETDATE(), ?)", [bid, st, rem, pay_id])
            if st == 'A':
                nxt = BillTrackingModel._advance_bill_after_step(bill, 'paycell', pay_id, force_send_acct=send_to_acct, scroll_no=scroll_no, send_acct_date=send_acct_date)
                return True, 'success', f"Pay Cell approved Bill #{bid}" + (" & forwarded to next stage." if nxt else " & Sent to Accounts.")
            if st == 'R':
                DB.execute("UPDATE Acct_Bill_Master SET IsReject = 1, Remarks = ? WHERE Pk_BillId = ?", [rem or bill.get('Remarks'), bid])
                if reject_reasons:
                    for rsn in reject_reasons:
                        rid = DB.fetch_scalar("SELECT TOP 1 pk_id FROM Acct_Reject_Reason WHERE LTRIM(RTRIM(DescriptionEnglish)) = ?", [safe_str(rsn, 200)])
                        if rid:
                            DB.execute("INSERT INTO Acct_BillApproval_RejectReasons (fk_rejectReasonId, fk_billId) VALUES (?, ?)", [int(rid), bid])
                return True, 'success', f"Pay Cell Objection recorded for Bill #{bid}."
            return True, 'success', f"Pay Cell status updated to Pending for Bill #{bid}."

        if stage in ('internal', 'external'):
            aud_type = 'E' if stage == 'external' else 'I'
            aud_ids = BillTrackingModel.get_user_auditor_ids(uid, aud_type) if not is_admin else []
            if not is_admin and not aud_ids:
                return False, 'danger', f"Unauthorized: You are not assigned as an {'External' if aud_type == 'E' else 'Internal'} Auditor."
            if aud_ids:
                ph = ','.join('?' for _ in aud_ids)
                pend = DB.fetch_one(f"SELECT TOP 1 Pk_Id, Fk_AuditorId FROM Acct_AuditorApproval_Details WHERE Fk_BillId = ? AND BillStatus = 'P' AND Fk_AuditorId IN ({ph}) ORDER BY Pk_Id ASC", [bid] + aud_ids)
            else:
                pend = DB.fetch_one("""
                    SELECT TOP 1 AU.Pk_Id, AU.Fk_AuditorId
                    FROM Acct_AuditorApproval_Details AU
                    INNER JOIN Acct_Auditor_Mst AM ON AU.Fk_AuditorId = AM.Pk_auditorId
                    WHERE AU.Fk_BillId = ? AND AU.BillStatus = 'P' AND AM.AuditorType = ?
                    ORDER BY AU.Pk_Id ASC
                """, [bid, aud_type])
            aud_id = pend['Fk_AuditorId'] if pend else (aud_ids[0] if aud_ids else DB.fetch_scalar("SELECT TOP 1 Pk_auditorId FROM Acct_Auditor_Mst WHERE AuditorType = ? AND ISNULL(IsActive, 1) = 1", [aud_type]))
            if pend:
                DB.execute("UPDATE Acct_AuditorApproval_Details SET BillStatus = ?, Auditor_Remarks = ?, Status_Date = GETDATE() WHERE Pk_Id = ?", [st, rem, pend['Pk_Id']])
            else:
                DB.execute("INSERT INTO Acct_AuditorApproval_Details (Fk_BillId, BillStatus, Auditor_Remarks, Status_Date, Fk_AuditorId) VALUES (?, ?, ?, GETDATE(), ?)", [bid, st, rem, aud_id])
            DB.execute("UPDATE Acct_Bill_Master SET AuditorStatus = ?, AuditorRemarks = ?, AuditorId = ?, AuditorApprovedTime = GETDATE(), IsReject = ? WHERE Pk_BillId = ?",
                       [st, rem, uid, 1 if st == 'R' else 0, bid])
            if st == 'T':
                # Transfer Auditor -> Any target Auditor (Internal or External, exact live pnlAuditor behavior)
                chosen_aud = safe_int(reject_reasons[0], 0) if (reject_reasons and str(reject_reasons[0]).isdigit()) else 0
                target = None
                if chosen_aud:
                    target = DB.fetch_one("SELECT Pk_auditorId, AuditorType FROM Acct_Auditor_Mst WHERE Pk_auditorId = ? AND ISNULL(IsActive, 1) = 1", [chosen_aud])
                if not target:
                    target_type = 'E' if aud_type == 'I' else 'I'
                    target = DB.fetch_one("SELECT TOP 1 Pk_auditorId, AuditorType FROM Acct_Auditor_Mst WHERE AuditorType = ? AND ISNULL(IsActive, 1) = 1 ORDER BY Pk_auditorId ASC", [target_type])
                if target:
                    is_tgt_ext = 1 if (target.get('AuditorType') or '').strip().upper() == 'E' else 0
                    DB.execute("UPDATE Acct_Bill_Master SET IsExternalAuditor = ? WHERE Pk_BillId = ?", [is_tgt_ext, bid])
                    BillTrackingModel._seed_bill_step(bid, {'kind': 'aud', 'ref_id': int(target['Pk_auditorId']), 'is_sent_to_acct': False})
                return True, 'success', f"Bill #{bid} transferred to selected Auditor."
            if st == 'R' and reject_reasons:
                for rsn in reject_reasons:
                    rid = DB.fetch_scalar("SELECT TOP 1 pk_id FROM Acct_Reject_Reason WHERE LTRIM(RTRIM(DescriptionEnglish)) = ?", [safe_str(rsn, 200)])
                    if rid:
                        DB.execute("INSERT INTO Acct_BillApproval_RejectReasons (fk_rejectReasonId, fk_billId) VALUES (?, ?)", [int(rid), bid])
            if st == 'A':
                nxt = BillTrackingModel._advance_bill_after_step(bill, 'aud', aud_id, force_send_acct=send_to_acct)
                return True, 'success', f"Auditor approved Bill #{bid}" + (" & forwarded to next level." if nxt else " & Sent to Accounts.")
            return True, 'success', f"Auditor status ({'Objection' if st == 'R' else 'Pending'}) updated for Bill #{bid}."

        # Standard Approval Bills ('bills') & RSA/RAO_HAU/JD Auditor ('rsa') -> Acct_BillApproval_Detail
        lvl_ids = BillTrackingModel.get_user_approval_level_ids(uid) if not is_admin else []
        if not is_admin and not lvl_ids:
            return False, 'danger', 'Unauthorized: You are not mapped to any Bill Approval Level.'
        if lvl_ids:
            ph = ','.join('?' for _ in lvl_ids)
            pend = DB.fetch_one(f"SELECT TOP 1 pkId, fk_appId FROM Acct_BillApproval_Detail WHERE fk_billId = ? AND ApprovedStatus = 'P' AND fk_appId IN ({ph}) ORDER BY pkId ASC", [bid] + lvl_ids)
            if not pend:
                return False, 'warning', 'No pending approval found at your assigned level for this bill.'
        else:
            pend = DB.fetch_one("SELECT TOP 1 pkId, fk_appId FROM Acct_BillApproval_Detail WHERE fk_billId = ? AND ApprovedStatus = 'P' ORDER BY pkId ASC", [bid])

        app_id = pend['fk_appId'] if pend else (lvl_ids[0] if lvl_ids else None)
        if pend:
            DB.execute(
                "UPDATE Acct_BillApproval_Detail SET ApprovedStatus = ?, ApprovedRemark = ?, fk_userId = ?, ApprovalDate = GETDATE() WHERE pkId = ?",
                [st, rem, uid, pend['pkId']],
            )
        else:
            DB.execute(
                "INSERT INTO Acct_BillApproval_Detail (fk_billId, fk_appId, ApprovedStatus, ApprovedRemark, fk_userId, ApprovalDate) VALUES (?, ?, ?, ?, ?, GETDATE())",
                [bid, app_id, st, rem, uid],
            )
        if st == 'A':
            nxt = BillTrackingModel._advance_bill_after_step(bill, 'app', app_id, force_send_acct=send_to_acct, scroll_no=scroll_no, send_acct_date=send_acct_date)
            return True, 'success', f"Bill #{bid} Approved" + (" & forwarded to next stage." if nxt else " & Sent to Accounts.")
        if st == 'R':
            DB.execute("UPDATE Acct_Bill_Master SET approvedstatus = 'R', IsReject = 1 WHERE Pk_BillId = ?", [bid])
            return True, 'success', f"Bill #{bid} marked Objection successfully."
        return True, 'success', f"Bill #{bid} status updated to Pending."

    # ------------------------------------------------------------------
    # BILL TRACKING REPORTS (ALL 7 LIVE PAGES)
    # ------------------------------------------------------------------
    @staticmethod
    def get_fin_id_for_date(date_val, fallback_fin_id=''):
        iso = safe_date_iso(date_val)
        if iso:
            fid = DB.fetch_scalar("""
                SELECT TOP 1 pk_finid
                FROM SAL_Financial_Year
                WHERE CAST(? AS DATE) BETWEEN CAST(date1 AS DATE) AND CAST(date2 AS DATE)
                ORDER BY date1 DESC
            """, [iso])
            if fid:
                return fid
        return fallback_fin_id or ''

    @staticmethod
    def get_budget_register(filters):
        """Exact 11-column Budget Register ledger (Budget_Register.aspx): sanction banner + running expenditure/balance."""
        fin_id = BillTrackingModel.get_fin_id_for_date(filters.get('from_date'), filters.get('fin_id') or '')
        ddo_id = filters.get('ddo_id') or ''
        sector_id = safe_int(filters.get('sector_id'), 0)
        fund_id = filters.get('fund_id') or ''
        anc_id = safe_int(filters.get('anc_id'), 0)
        soe_id = safe_int(filters.get('soe_id'), 0)

        sanction = 0.0
        if ddo_id and fund_id and anc_id and soe_id:
            try:
                sanction = float(DB.fetch_scalar(
                    "SELECT ISNULL(dbo.GetBudgetOfBudgetHead(?, ?, ?, ?, ?, 2, ?, GETDATE()), 0)",
                    [fin_id, ddo_id, fund_id, sector_id or 1, anc_id, soe_id]
                ) or 0.0)
            except Exception:
                cnt = BillTrackingModel.get_budget_counters(fin_id, ddo_id, sector_id or None, fund_id, anc_id, soe_id)
                sanction = float(cnt.get('allotted') or 0.0)

        where = "WHERE ISNULL(M.IsReject, 0) = 0"
        params = []
        if fin_id:
            where += " AND M.Fk_FinId = ?"
            params.append(fin_id)
        if ddo_id:
            where += " AND M.Fk_ddoId = ?"
            params.append(ddo_id)
        if sector_id:
            where += " AND ISNULL(M.Fk_SectorId, 0) = ?"
            params.append(sector_id)
        if fund_id:
            where += " AND M.Fk_FundId = ?"
            params.append(fund_id)
        if anc_id:
            where += " AND M.Fk_Anc = ?"
            params.append(anc_id)

        soe_join = ""
        soe_params = []
        if soe_id:
            soe_join = """
                LEFT JOIN (
                    SELECT fk_billid, SUM(ISNULL(Amount, 0)) AS trn_amt
                    FROM Acct_BillBudgetHead_Trn
                    WHERE fk_budgetheadid = ?
                    GROUP BY fk_billid
                ) BT ON BT.fk_billid = M.Pk_BillId
            """
            soe_params.append(soe_id)
            where += " AND (M.Fk_BudgetHeadId = ? OR BT.fk_billid IS NOT NULL)"
            params.append(soe_id)
        else:
            soe_join = "LEFT JOIN (SELECT NULL AS fk_billid, CAST(NULL AS DECIMAL(18,2)) AS trn_amt) BT ON 1 = 0"

        if filters.get('from_date'):
            fd = safe_date_iso(filters['from_date'])
            if fd:
                where += " AND M.BillDate >= ?"
                params.append(fd)
        if filters.get('to_date'):
            td = safe_date_iso(filters['to_date'])
            if td:
                where += " AND M.BillDate <= DATEADD(day, 1, CAST(? AS DATE))"
                params.append(td)

        raw = DB.fetch_all(f"""
            SELECT TOP 500
                   M.Fk_BillTypeId AS bill_type_id,
                   CONVERT(VARCHAR(10), M.BillDate, 103) AS bill_date,
                   ISNULL(M.AutogenerateBillNo, ISNULL(M.ManualBillNo, '')) AS bill_no,
                   ISNULL(M.Remarks, '') AS remarks,
                   CASE
                       WHEN M.Fk_BillTypeId = 7 AND ? = 3
                           THEN CAST(ISNULL(M.CPF_Amt, 0) AS DECIMAL(18,2)) + CAST(ISNULL(M.GPF_Amt, 0) AS DECIMAL(18,2)) + CAST(ISNULL(M.NPS_Amt, 0) AS DECIMAL(18,2))
                       WHEN M.Fk_BillTypeId IN (7,8,9,17,18,19,20,21,22,23,24,25,26,32,33,34,37,38,39,41) AND BT.trn_amt IS NOT NULL
                           THEN BT.trn_amt
                       ELSE ISNULL(M.GrossBillAmount, ISNULL(M.BillAmount, ISNULL(BT.trn_amt, 0)))
                   END AS gross_amt,
                   CASE
                       WHEN M.Fk_BillTypeId = 7 AND ? = 3
                           THEN CAST(ISNULL(M.CPF_Amt, 0) AS DECIMAL(18,2)) + CAST(ISNULL(M.GPF_Amt, 0) AS DECIMAL(18,2)) + CAST(ISNULL(M.NPS_Amt, 0) AS DECIMAL(18,2))
                       WHEN M.Fk_BillTypeId IN (7,8,9,17,18,19,20,21,22,23,24,25,26,32,33,34,37,38,39,41) AND BT.trn_amt IS NOT NULL
                           THEN BT.trn_amt
                       WHEN M.Fk_BillTypeId IN (2,5,6)
                           THEN ISNULL(M.GrossBillAmount, ISNULL(M.BillAmount, 0)) + ISNULL(M.TaxTotal, 0)
                       WHEN M.Fk_BillTypeId = 3
                           THEN ISNULL(MB.med_amt, ISNULL(M.BillAmount, ISNULL(BT.trn_amt, 0))) - ISNULL(MB.adv_amt, 0)
                       WHEN M.Fk_BillTypeId = 4
                           THEN ISNULL(M.GrossBillAmount, ISNULL(M.BillAmount, 0)) - ISNULL(TA.adv_amt, 0)
                       ELSE ISNULL(M.BillAmount, ISNULL(BT.trn_amt, 0))
                   END AS net_amt,
                   CASE WHEN ISNULL(M.IsBillTransfer, 0) = 1 THEN 'Transferred' ELSE '' END AS transfer_info,
                   CASE WHEN ISNULL(M.IsBillSubmit, 0) = 1 THEN 'True' ELSE 'False' END AS is_submitted
            FROM Acct_Bill_Master M
            {soe_join}
            LEFT JOIN (
                SELECT fk_billId, SUM(ISNULL(Amount, 0)) AS med_amt, SUM(ISNULL(AdvanceAmount, 0)) AS adv_amt
                FROM Acct_Medical_Bill GROUP BY fk_billId
            ) MB ON MB.fk_billId = M.Pk_BillId AND M.Fk_BillTypeId = 3
            LEFT JOIN (
                SELECT fk_billId, SUM(ISNULL(AdvanceAmount, 0)) AS adv_amt
                FROM Acct_TA_Bill GROUP BY fk_billId
            ) TA ON TA.fk_billId = M.Pk_BillId AND M.Fk_BillTypeId = 4
            {where}
            ORDER BY M.BillDate ASC, M.SNo ASC, M.Pk_BillId ASC
        """, [soe_id, soe_id] + soe_params + params)

        running_exp = 0.0
        rows = []
        for r in raw:
            n = float(r.get('net_amt') or 0)
            running_exp += n
            bal = sanction - running_exp
            r['total_exp'] = round(running_exp, 2)
            r['balance'] = round(bal, 2)
            bt = r.get('bill_type_id')
            if n > 0:
                r['narration'] = f"{n:.2f}" if bt in (7, 8, 9) else f"{n:.2f} Paid"
            else:
                r['narration'] = ''
            rows.append(r)
        return {'sanction': round(sanction, 2), 'rows': rows}

    @staticmethod
    def get_bill_cycle_report_data(bill_id):
        """Exact live Bill Cycle Report payload backed by dbo.Acct_BillCycle_Data + dbo.Acct_GetSOEs."""
        bid = safe_str(bill_id, 40)
        hdr = DB.fetch_one("""
            SELECT M.Pk_BillId,
                   ISNULL(M.AutogenerateBillNo, '') AS bill_no,
                   ISNULL(M.ManualBillNo, '') AS manual_bill_no,
                   ISNULL(H.Headcode, '') AS scheme_code,
                   ISNULL(H.HeadDescription, '') AS scheme_desc,
                   CONVERT(VARCHAR(10), M.BillDate, 103) AS bill_date,
                   ISNULL(BT.Billtype, '') AS bill_type,
                   CAST(ISNULL(M.GrossBillAmount, ISNULL(M.BillAmount, 0)) AS FLOAT) AS gross_amt,
                   CAST(ISNULL(M.BillAmount, 0) AS FLOAT) AS net_amt,
                   ISNULL(dbo.Acct_GetSOEs(M.Pk_BillId), '') AS soe_list
            FROM Acct_Bill_Master M
            LEFT JOIN Acct_HeadCode H ON M.Fk_Anc = H.pk_anc
            LEFT JOIN Acct_BillType_Mst BT ON M.Fk_BillTypeId = BT.pk_billTypeId
            WHERE M.Pk_BillId = ?
        """, [bid])
        if not hdr:
            return None
        if not hdr.get('soe_list'):
            soes = DB.fetch_all("""
                SELECT DISTINCT LTRIM(RTRIM(BH.Description)) AS nm
                FROM Acct_BillBudgetHead_Trn T
                INNER JOIN BMS_BudgetHead_Mst BH ON T.fk_budgetheadid = BH.Pk_BudgetHeadId
                WHERE T.fk_billid = ?
            """, [bid])
            hdr['soe_list'] = ', '.join(f"({s['nm']})" for s in soes if s.get('nm'))
        try:
            steps = DB.fetch_all("""
                SELECT pkid, ISNULL(DDO, '') AS ddo, ISNULL(LevelName, '') AS level_name,
                       ISNULL(LevelOrder, '') AS level_order,
                       LTRIM(RTRIM(ISNULL(BillStatus, ''))) AS bill_status,
                       LTRIM(RTRIM(ISNULL(StatusDate, ''))) AS status_date,
                       LTRIM(RTRIM(ISNULL(Remark, ''))) AS remark,
                       LTRIM(RTRIM(ISNULL(CurrentLocation, '0'))) AS current_location
                FROM dbo.Acct_BillCycle_Data(?)
                ORDER BY pkid ASC
            """, [bid])
        except Exception:
            steps = []
        st_map = {'A': 'Approved', 'P': 'Pending', 'R': 'Rejected', 'M': 'Marked', 'T': 'Transferred', 'C': 'Cheque Alloted'}
        for s in steps:
            raw_st = (s.get('bill_status') or '').strip()
            s['status_display'] = st_map.get(raw_st.upper(), raw_st)
            s['is_current'] = (str(s.get('current_location') or '0').strip() == '1')
        return {'hdr': hdr, 'steps': steps}

    @staticmethod
    def get_bill_receipt_register(filters):
        """Exact live Bill Receipt Register (BILL RECEIPT REPORT) query + resolved filter labels."""
        where = "WHERE ISNULL(M.AuditorStatus, '') <> ''"
        params = []
        if filters.get('ddo_id'):
            where += " AND M.Fk_ddoId = ?"
            params.append(safe_str(filters['ddo_id'], 25))
        if filters.get('sector_id'):
            where += " AND M.Fk_SectorId = ?"
            params.append(safe_int(filters['sector_id'], 0))
        if filters.get('fund_id'):
            where += " AND M.Fk_FundId = ?"
            params.append(safe_str(filters['fund_id'], 25))
        if filters.get('anc_id'):
            where += " AND M.Fk_Anc = ?"
            params.append(safe_int(filters['anc_id'], 0))
        if filters.get('soe_id'):
            sid = safe_int(filters['soe_id'], 0)
            where += " AND (M.Fk_BudgetHeadId = ? OR EXISTS (SELECT 1 FROM Acct_BillBudgetHead_Trn T WHERE T.fk_billid = M.Pk_BillId AND T.fk_budgetheadid = ?))"
            params.extend([sid, sid])
        if filters.get('bill_type_id'):
            where += " AND M.Fk_BillTypeId = ?"
            params.append(safe_int(filters['bill_type_id'], 0))
        at = (filters.get('auditor_type') or '').strip().lower()
        if at == 'external':
            where += " AND (ISNULL(M.IsExternalAuditor, 0) = 1 OR UPPER(LTRIM(RTRIM(ISNULL(AU.AuditorType, '')))) = 'E')"
        elif at == 'internal':
            where += " AND ISNULL(M.IsExternalAuditor, 0) = 0 AND UPPER(LTRIM(RTRIM(ISNULL(AU.AuditorType, 'I')))) <> 'E'"
        sa = (filters.get('sent_to_acct') or 'All').strip().lower()
        if sa == 'yes':
            where += " AND ISNULL(M.IsSenttoAcc, 0) = 1"
        elif sa == 'no':
            where += " AND ISNULL(M.IsSenttoAcc, 0) = 0"
        if filters.get('from_date'):
            fd = safe_date_iso(filters['from_date'])
            if fd:
                where += " AND M.BillDate >= ?"
                params.append(fd)
        if filters.get('to_date'):
            td = safe_date_iso(filters['to_date'])
            if td:
                where += " AND M.BillDate <= ?"
                params.append(td)

        rows = DB.fetch_all(f"""
            SELECT LTRIM(RTRIM(ISNULL(M.scroll_no, ''))) AS receipt_no,
                   CONVERT(VARCHAR(10), M.BillDate, 103) AS bill_date,
                   ISNULL(M.AutogenerateBillNo, ISNULL(M.ManualBillNo, '')) AS bill_no,
                   LTRIM(RTRIM(ISNULL(M.Remarks, ''))) AS particulars,
                   CAST(ISNULL(M.BillAmount, 0) + ISNULL(TX.tax_amt, 0) AS FLOAT) AS gross_amt,
                   CAST(ISNULL(M.BillAmount, 0) AS FLOAT) AS net_amt,
                   CASE UPPER(LTRIM(RTRIM(ISNULL(M.AuditorStatus, ''))))
                       WHEN 'A' THEN 'Approved'
                       WHEN 'R' THEN 'Rejected'
                       WHEN 'P' THEN 'Pending'
                       ELSE LTRIM(RTRIM(ISNULL(M.AuditorStatus, '')))
                   END AS status,
                   CASE WHEN ISNULL(M.IsExternalAuditor, 0) = 1 OR UPPER(LTRIM(RTRIM(ISNULL(AU.AuditorType, '')))) = 'E'
                        THEN 'External' ELSE 'Internal' END AS auditor_type,
                   CASE WHEN M.AuditorApprovedTime IS NOT NULL THEN CONVERT(VARCHAR(10), M.AuditorApprovedTime, 103) ELSE '' END AS auditor_date,
                   CASE WHEN ISNULL(M.IsSenttoAcc, 0) = 1 THEN 'Yes' ELSE 'No' END AS sent_to_acct,
                   CASE WHEN ISNULL(M.IsReject, 0) = 1 OR UPPER(LTRIM(RTRIM(ISNULL(M.AuditorStatus, '')))) = 'R'
                        THEN LTRIM(RTRIM(ISNULL(M.AuditorRemarks, ''))) ELSE '' END AS rejected_reason
            FROM Acct_Bill_Master M
            OUTER APPLY (
                SELECT TOP 1 A.AuditorType FROM Acct_Auditor_Mst A
                WHERE CAST(A.Fk_userId AS VARCHAR(30)) = CAST(M.AuditorId AS VARCHAR(30))
            ) AU
            LEFT JOIN (
                SELECT fk_billid, SUM(ISNULL(Amount, 0)) AS tax_amt
                FROM Acct_Bill_Mst_Tax GROUP BY fk_billid
            ) TX ON TX.fk_billid = M.Pk_BillId
            {where}
            ORDER BY LTRIM(RTRIM(ISNULL(M.scroll_no, ''))) ASC, M.BillDate ASC, M.SNo ASC
        """, params)

        def _fmt_dmony(dstr):
            iso = safe_date_iso(dstr)
            if iso:
                try:
                    return datetime.strptime(iso, '%Y-%m-%d').strftime('%d/%b/%Y')
                except Exception:
                    pass
            return dstr or ''

        ddo_lbl = DB.fetch_scalar("SELECT Description FROM DDO_Mst WHERE pk_ddoid = ?", [filters['ddo_id']]) if filters.get('ddo_id') else 'All'
        sec_lbl = DB.fetch_scalar("SELECT Description FROM BMS_Sector_Mst WHERE Pk_SectorId = ?", [safe_int(filters['sector_id'], 0)]) if filters.get('sector_id') else 'All'
        fund_lbl = DB.fetch_scalar("SELECT fundtype FROM fundtype_master WHERE pk_fundid = ?", [filters['fund_id']]) if filters.get('fund_id') else 'All'
        sch_lbl = DB.fetch_scalar("SELECT CASE WHEN ISNULL(Headcode,'')<>'' THEN Headcode + ' - ' + HeadDescription ELSE HeadDescription END FROM Acct_HeadCode WHERE pk_anc = ?", [safe_int(filters['anc_id'], 0)]) if filters.get('anc_id') else 'All'
        soe_lbl = DB.fetch_scalar("SELECT Description FROM BMS_BudgetHead_Mst WHERE Pk_BudgetHeadId = ?", [safe_int(filters['soe_id'], 0)]) if filters.get('soe_id') else 'All'
        bt_lbl = DB.fetch_scalar("SELECT Billtype FROM Acct_BillType_Mst WHERE pk_billTypeId = ?", [safe_int(filters['bill_type_id'], 0)]) if filters.get('bill_type_id') else 'All'

        meta = {
            'from_lbl': _fmt_dmony(filters.get('from_date')),
            'to_lbl': _fmt_dmony(filters.get('to_date')),
            'ddo': (ddo_lbl or 'All').strip(),
            'sector': (sec_lbl or 'All').strip(),
            'soe': (soe_lbl or 'All').strip(),
            'scheme': (sch_lbl or 'All').strip(),
            'fund': (fund_lbl or 'All').strip(),
            'auditor_type': (filters.get('auditor_type') or 'All').strip() or 'All',
            'bill_type': (bt_lbl or 'All').strip(),
        }
        return rows, meta

    @staticmethod
    def get_bill_approval_report(filters, page=1, per_page=10):
        """Exact live columns & workflow timestamps of Acct_MasterBill_Report.aspx (paginated 10/page; per_page=0 for full export)."""
        where = "WHERE 1=1"
        params = []
        if filters.get('fin_id'):
            where += " AND M.Fk_FinId = ?"
            params.append(filters['fin_id'])
        if filters.get('ddo_id'):
            where += " AND ISNULL(NULLIF(LTRIM(RTRIM(M.fk_APPDDOID)), ''), M.Fk_ddoId) = ?"
            params.append(filters['ddo_id'])
        if filters.get('sector_id'):
            where += " AND M.Fk_SectorId = ?"
            params.append(safe_int(filters['sector_id'], 0))
        if filters.get('fund_id'):
            where += " AND M.Fk_FundId = ?"
            params.append(filters['fund_id'])
        if filters.get('anc_id'):
            where += " AND M.Fk_Anc = ?"
            params.append(safe_int(filters['anc_id'], 0))
        if filters.get('soe_id'):
            sid = safe_int(filters['soe_id'], 0)
            where += " AND (M.Fk_BudgetHeadId = ? OR EXISTS (SELECT 1 FROM Acct_BillBudgetHead_Trn T WHERE T.fk_billid = M.Pk_BillId AND T.fk_budgetheadid = ?))"
            params.extend([sid, sid])
        if filters.get('bill_type_id'):
            where += " AND M.Fk_BillTypeId = ?"
            params.append(safe_int(filters['bill_type_id'], 0))
        else:
            # Live Acct_MasterBill_Report excludes child Salary Deduction bills (Fk_BillTypeId=15) unless explicitly selected
            where += " AND M.Fk_BillTypeId <> 15"
        if filters.get('party_id'):
            where += " AND EXISTS (SELECT 1 FROM Acct_Fvc_Bill FB WHERE FB.fk_billId = M.Pk_BillId AND FB.fk_partyId = ?)"
            params.append(safe_int(filters['party_id'], 0))
        elif filters.get('party_cat_id'):
            where += " AND EXISTS (SELECT 1 FROM Acct_Fvc_Bill FB INNER JOIN Acct_Party_Mst P ON FB.fk_partyId = P.pk_partyid WHERE FB.fk_billId = M.Pk_BillId AND P.fk_partyCatId = ?)"
            params.append(safe_int(filters['party_cat_id'], 0))
        if filters.get('from_date'):
            fd = safe_date_iso(filters['from_date'])
            if fd:
                where += " AND CAST(M.BillDate AS DATE) >= CAST(? AS DATE)"
                params.append(fd)
        if filters.get('to_date'):
            td = safe_date_iso(filters['to_date'])
            if td:
                where += " AND CAST(M.BillDate AS DATE) <= CAST(? AS DATE)"
                params.append(td)
        if filters.get('bill_no'):
            where += " AND (M.AutogenerateBillNo LIKE ? OR M.ManualBillNo LIKE ?)"
            params.extend([f"%{filters['bill_no']}%", f"%{filters['bill_no']}%"])
        if filters.get('manual_bill_no'):
            where += " AND M.ManualBillNo LIKE ?"
            params.append(f"%{filters['manual_bill_no']}%")
        if filters.get('scroll_no'):
            where += " AND M.scroll_no LIKE ?"
            params.append(f"%{filters['scroll_no']}%")
        if filters.get('gross_amt'):
            ga = safe_float(filters['gross_amt'], -1.0)
            if ga >= 0:
                where += " AND ROUND(ISNULL(M.GrossBillAmount, M.BillAmount), 2) = ROUND(?, 2)"
                params.append(ga)
        if filters.get('net_amt'):
            na = safe_float(filters['net_amt'], -1.0)
            if na >= 0:
                where += " AND ROUND(ISNULL(M.BillAmount, 0), 2) = ROUND(?, 2)"
                params.append(na)
        if filters.get('is_paycell'):
            where += " AND EXISTS (SELECT 1 FROM Acct_PayCellApproval_Details PC WHERE PC.Fk_BillId = M.Pk_BillId)"

        total = DB.fetch_scalar(f"SELECT COUNT(*) FROM Acct_Bill_Master M {where}", params) or 0
        offset = max(0, (page - 1) * per_page) if per_page else 0
        paging_sql = f"OFFSET {offset} ROWS FETCH NEXT {int(per_page)} ROWS ONLY" if per_page else ""
        rows = DB.fetch_all(f"""
            SELECT M.Pk_BillId AS id,
                   ISNULL(D.Description, M.Fk_ddoId) AS budget_dept,
                   CONVERT(VARCHAR(10), M.BillDate, 103) AS bill_date,
                   ISNULL(M.AutogenerateBillNo, M.ManualBillNo) AS bill_no,
                   ISNULL(BT.Billtype, '') AS bill_type,
                   ISNULL(FVC.party_name, '') AS party_name,
                   ISNULL(ADDO.Description, ISNULL(D.Description, '-')) AS bill_dept,
                   ISNULL(M.BillAmount, 0) AS net_amt,
                   ISNULL(M.GrossBillAmount, M.BillAmount) AS gross_amt,
                   ISNULL(CAST(DDOA.ApprovedStatus AS VARCHAR(5)), 'P') AS ddo_st,
                   CONVERT(VARCHAR(30), DDOA.ApprovalDate, 100) AS ddo_dt,
                   ISNULL(CAST(AUDA.BillStatus AS VARCHAR(5)), 'P') AS auditor_st,
                   CONVERT(VARCHAR(30), AUDA.Status_Date, 100) AS auditor_dt,
                   ISNULL(CAST(RAOA.ApprovedStatus AS VARCHAR(5)), 'A') AS rao_st,
                   CONVERT(VARCHAR(30), RAOA.ApprovalDate, 100) AS rao_dt,
                   ISNULL(CAST(PCA.BillStatus AS VARCHAR(5)), 'N/A') AS paycell_st,
                   CONVERT(VARCHAR(30), PCA.Status_Date, 100) AS paycell_dt,
                   ISNULL(VMK.v_mark, 'P') AS voucher_marking,
                   CONVERT(VARCHAR(30), VMK.Cvoucherdate, 100) AS voucher_dt,
                   ISNULL(CMK.chq_mark, 'P') AS cheque_marking,
                   CONVERT(VARCHAR(30), CMK.chqdate, 100) AS cheque_dt,
                   CASE WHEN BPOST.VoucherDate IS NOT NULL THEN 'A' ELSE 'P' END AS bill_posting,
                   CONVERT(VARCHAR(30), BPOST.VoucherDate, 100) AS posting_dt
            FROM Acct_Bill_Master M
            LEFT JOIN Acct_BillType_Mst BT ON M.Fk_BillTypeId = BT.pk_billTypeId
            LEFT JOIN DDO_Mst D ON M.Fk_ddoId = D.pk_ddoid
            LEFT JOIN DDO_Mst ADDO ON M.fk_APPDDOID = ADDO.pk_ddoid
            OUTER APPLY (
                SELECT TOP 1 P.[Party Name] AS party_name
                FROM Acct_Fvc_Bill FB
                INNER JOIN Acct_Party_Mst P ON P.pk_partyid = FB.fk_partyId
                WHERE FB.fk_billId = M.Pk_BillId
            ) FVC
            OUTER APPLY (
                SELECT TOP 1 AD.ApprovedStatus, AD.ApprovalDate
                FROM Acct_BillApproval_Detail AD
                INNER JOIN Acct_ApprovalLevel_Master AL ON AL.Pk_Id = AD.fk_appId
                WHERE AD.fk_billId = M.Pk_BillId AND ISNULL(AL.IsRAO, 0) = 0
                ORDER BY AL.LevelOrder ASC, AD.pkId ASC
            ) DDOA
            OUTER APPLY (
                SELECT TOP 1 AU.BillStatus, AU.Status_Date
                FROM Acct_AuditorApproval_Details AU
                WHERE AU.Fk_BillId = M.Pk_BillId
                ORDER BY AU.Pk_Id DESC
            ) AUDA
            OUTER APPLY (
                SELECT TOP 1 AD.ApprovedStatus, AD.ApprovalDate
                FROM Acct_BillApproval_Detail AD
                INNER JOIN Acct_ApprovalLevel_Master AL ON AL.Pk_Id = AD.fk_appId
                WHERE AD.fk_billId = M.Pk_BillId AND ISNULL(AL.IsRAO, 0) = 1
                ORDER BY AD.pkId DESC
            ) RAOA
            OUTER APPLY (
                SELECT TOP 1 PC.BillStatus, PC.Status_Date
                FROM Acct_PayCellApproval_Details PC
                WHERE PC.Fk_BillId = M.Pk_BillId
                ORDER BY PC.Pk_Id DESC
            ) PCA
            OUTER APPLY (
                SELECT TOP 1 CAST(CV.Cvoucherno AS VARCHAR(25)) + '-' + ISNULL(VC.description, '') AS v_mark, CV.Cvoucherdate
                FROM Acct_Comp_Voucher_Mst CV
                LEFT JOIN Acct_VoucherCode_Mst VC ON VC.pk_vrcodeid = CV.Cvouchercode
                WHERE CV.fk_billid = M.Pk_BillId
                ORDER BY CV.pk_vnoid DESC
            ) VMK
            OUTER APPLY (
                SELECT TOP 1 NULLIF(LTRIM(RTRIM(T.chqno)), '') AS chq_mark, T.chqdate
                FROM Acct_Comp_Voucher_Mst CV
                INNER JOIN Acct_ChequeReserve_Detail R ON R.fk_vnoid = CV.pk_vnoid
                INNER JOIN Acct_ChequeEntry_Trn T ON T.fk_chequemasterid = R.fk_chequemasterid
                WHERE CV.fk_billid = M.Pk_BillId AND ISNULL(T.chqno, '') <> ''
                ORDER BY R.pk_chqueVouchID DESC
            ) CMK
            OUTER APPLY (
                SELECT TOP 1 VM.VoucherDate
                FROM Acct_Voucher_BillDetail VB
                INNER JOIN Acct_Voucher_Master VM ON VM.pk_voucherid = VB.fk_voucherid
                WHERE VB.fk_billid = M.Pk_BillId AND VM.fk_vtid IN (1, 2)
                ORDER BY VM.VoucherDate DESC
            ) BPOST
            {where}
            ORDER BY M.BillDate ASC, M.SNo ASC, M.Pk_BillId ASC
            {paging_sql}
        """, params)
        return rows, int(total)

    @staticmethod
    def get_designations():
        return DB.fetch_all("SELECT pk_desgid AS id, designation AS name FROM SAL_Designation_Mst ORDER BY designation")

    @staticmethod
    def get_medical_register(filters):
        """Exact 6-column Employee-Wise aggregated Medical Bill Register (Acct_Medical_YearReport.aspx)."""
        where = "WHERE 1=1"
        params = []
        if filters.get('ddo_id'):
            where += " AND M.Fk_ddoId = ?"
            params.append(filters['ddo_id'])
        if filters.get('sector_id'):
            where += " AND M.Fk_SectorId = ?"
            params.append(safe_int(filters['sector_id'], 0))
        if filters.get('fund_id'):
            where += " AND M.Fk_FundId = ?"
            params.append(filters['fund_id'])
        if filters.get('anc_id'):
            where += " AND M.Fk_Anc = ?"
            params.append(safe_int(filters['anc_id'], 0))
        if filters.get('soe_id'):
            where += " AND M.Fk_BudgetHeadId = ?"
            params.append(safe_int(filters['soe_id'], 0))
        if filters.get('desig_id'):
            where += " AND E.fk_desgid = ?"
            params.append(filters['desig_id'])
        if filters.get('emp_code'):
            where += " AND E.empcode LIKE ?"
            params.append(f"%{filters['emp_code']}%")
        if filters.get('emp_name'):
            where += " AND E.empname LIKE ?"
            params.append(f"%{filters['emp_name']}%")
        if filters.get('from_date'):
            fd = safe_date_iso(filters['from_date'])
            if fd:
                where += " AND M.BillDate >= ?"
                params.append(fd)
        if filters.get('to_date'):
            td = safe_date_iso(filters['to_date'])
            if td:
                where += " AND M.BillDate <= DATEADD(day, 1, CAST(? AS DATE))"
                params.append(td)
        return DB.fetch_all(f"""
            SELECT TOP 300
                   ISNULL(E.pk_empid, '') AS emp_id,
                   ISNULL(E.empcode, '') AS empcode,
                   ISNULL(E.empname, '') AS empname,
                   ISNULL(DS.designation, '') AS designation,
                   SUM(ISNULL(MB.Amount, 0)) AS total_amount
            FROM Acct_Medical_Bill MB
            INNER JOIN Acct_Bill_Master M ON MB.fk_billId = M.Pk_BillId
            LEFT JOIN SAL_Employee_Mst E ON MB.fk_empId = E.pk_empid
            LEFT JOIN SAL_Designation_Mst DS ON E.fk_desgid = DS.pk_desgid
            {where}
            GROUP BY E.pk_empid, E.empcode, E.empname, DS.designation
            ORDER BY E.empname ASC, E.empcode ASC
        """, params)

    @staticmethod
    def get_medical_employee_bills(emp_id, from_date='', to_date=''):
        """Exact live Employee-Wise Medical Reimbursement Bill claimed Register query."""
        eid = safe_str(emp_id, 30)
        rows = DB.fetch_all("""
            SELECT CONVERT(VARCHAR(10), M.BillDate, 103) AS bill_date,
                   ISNULL(M.AutogenerateBillNo, '') AS auto_bill_no,
                   ISNULL(M.ManualBillNo, ISNULL(M.AutogenerateBillNo, '')) AS manual_bill_no,
                   ISNULL(M.AutogenerateBillNo, M.ManualBillNo) AS bill_no,
                   ISNULL(E.empcode, '') AS empcode,
                   ISNULL(E.empname, '') AS empname,
                   ISNULL(DS.designation, '') AS designation,
                   CONVERT(VARCHAR(10), MB.Fromdate, 103) AS from_date,
                   CONVERT(VARCHAR(10), MB.Todate, 103) AS to_date,
                   CAST(ISNULL(MB.Amount, 0) AS FLOAT) AS amount,
                   LTRIM(RTRIM(COALESCE(NULLIF(LTRIM(RTRIM(ISNULL(M.Remarks, ''))), ''), NULLIF(LTRIM(RTRIM(ISNULL(MB.Description, ''))), ''), ISNULL(MB.remarks, '')))) AS remarks
            FROM Acct_Medical_Bill MB
            INNER JOIN Acct_Bill_Master M ON MB.fk_billId = M.Pk_BillId
            LEFT JOIN SAL_Employee_Mst E ON MB.fk_empId = E.pk_empid
            LEFT JOIN SAL_Designation_Mst DS ON E.fk_desgid = DS.pk_desgid
            WHERE MB.fk_empId = ? AND ISNULL(M.IsReject, 0) = 0
            ORDER BY M.BillDate ASC, M.SNo ASC, MB.pkId ASC
        """, [eid])
        return rows

    # ------------------------------------------------------------------
    # TTP / RTP TOUR DIARY (ALL 9 LIVE PAGES)
    # ------------------------------------------------------------------
    @staticmethod
    def get_tour_programs(filters=None, page=1, per_page=15):
        filters = filters or {}
        offset = max(0, (page - 1) * per_page)
        where = "WHERE 1=1"
        params = []
        if filters.get('fin_id'):
            where += " AND M.Fk_FinId = ?"
            params.append(filters['fin_id'])
        if filters.get('dept_id'):
            where += " AND E.fk_deptid = ?"
            params.append(filters['dept_id'])
        if filters.get('status') == 'A':
            where += " AND ISNULL(M.IsFinalApproved, 0) = 1"
        elif filters.get('status') == 'R':
            where += " AND ISNULL(M.IsReject, 0) = 1"
        elif filters.get('status') == 'P':
            where += " AND ISNULL(M.IsFinalApproved, 0) = 0 AND ISNULL(M.IsReject, 0) = 0"
        total = DB.fetch_scalar(f"SELECT COUNT(*) FROM Acct_Tour_Progrm_Mst M LEFT JOIN SAL_Employee_Mst E ON M.Fk_EmpId = E.pk_empid {where}", params) or 0
        rows = DB.fetch_all(f"""
            SELECT M.Pk_Id AS id, ISNULL(M.Auto_Generate_No, '') AS tour_no,
                   ISNULL(E.empcode, '') AS empcode, ISNULL(E.empname, '') AS empname,
                   ISNULL(DP.description, '') AS dept_name,
                   M.Month, M.Year, CONVERT(VARCHAR(10), M.CreatedDate, 103) AS created_date,
                   ISNULL(M.IsSubmit, 0) AS is_submit, ISNULL(M.IsFinalApproved, 0) AS is_approved, ISNULL(M.IsReject, 0) AS is_reject,
                   (SELECT TOP 1 ISNULL(D.From_Station, '') + ' -> ' + ISNULL(D.To_Station, '') FROM Acct_Tour_Progrm_Details D WHERE D.Fk_Tour_PrgmId = M.Pk_Id) AS route_summary
            FROM Acct_Tour_Progrm_Mst M
            LEFT JOIN SAL_Employee_Mst E ON M.Fk_EmpId = E.pk_empid
            LEFT JOIN Department_Mst DP ON E.fk_deptid = DP.pk_deptid
            {where}
            ORDER BY M.Pk_Id DESC
            OFFSET {offset} ROWS FETCH NEXT {per_page} ROWS ONLY
        """, params)
        return rows, int(total)

    @staticmethod
    def save_tour_program(data, emp_id, user_id, fin_id):
        month = safe_int(data.get('month'), datetime.now().month, 1, 12)
        year = safe_int(data.get('year'), datetime.now().year, 2000, 2099)
        from_st = safe_str(data.get('from_station'), 100)
        to_st = safe_str(data.get('to_station'), 100)
        from_dt = safe_date_iso(data.get('from_date')) or datetime.now().strftime('%Y-%m-%d')
        to_dt = safe_date_iso(data.get('to_date')) or from_dt
        mode = safe_str(data.get('mode_journey'), 50)
        purpose = safe_str(data.get('purpose'), 300)
        work_done = safe_str(data.get('work_done'), 300)
        dist = safe_float(data.get('distance'), 0.0, 0.0)
        ta_da = safe_str(data.get('ta_da') or 'No', 10)
        is_sub = 1 if data.get('submit_tour') else 0
        if not (from_st and to_st):
            return False, 'From Station and To Station are required.'
        seq = (DB.fetch_scalar("SELECT ISNULL(MAX(Pk_Id), 0) + 1 FROM Acct_Tour_Progrm_Mst") or 1)
        auto_no = f"RTP/{year}/{seq}"
        uid = safe_str(user_id, 20)
        eid = safe_str(emp_id or user_id, 20)
        DB.execute("""
            INSERT INTO Acct_Tour_Progrm_Mst (Fk_EmpId, Fk_UserId, IsSubmit, IsReject, IsFinalApproved, Auto_Generate_No, CreatedDate, Fk_FinId, TA_DA, Month, Year, Fk_InsUserID)
            VALUES (?, ?, ?, 0, 0, ?, GETDATE(), ?, ?, ?, ?, ?)
        """, [eid, uid, is_sub, auto_no, fin_id, ta_da, month, year, uid])
        tid = DB.fetch_scalar("SELECT MAX(Pk_Id) FROM Acct_Tour_Progrm_Mst WHERE Auto_Generate_No = ?", [auto_no])
        if tid:
            DB.execute("""
                INSERT INTO Acct_Tour_Progrm_Details (Fk_Tour_PrgmId, FromDate, ToDate, ModeJourney, Purpose, Work_Done, From_Station, To_Station, Distance, TA_DA, Is_Submit, Is_Reject)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 0)
            """, [tid, from_dt, to_dt, mode, purpose, work_done, from_st, to_st, dist, ta_da, is_sub])
        return True, f"Tour Program saved successfully ({auto_no})."

    @staticmethod
    def approve_tour_program(tour_id, level_label, status, remarks, user_id):
        tid = safe_int(tour_id, 0)
        st = (safe_str(status, 2) or 'A').upper()[:1]
        rem = safe_str(remarks, 300)
        uid = safe_str(user_id, 25)
        row = DB.fetch_one("SELECT Pk_Id, ISNULL(IsFinalApproved, 0) AS fin, ISNULL(IsReject, 0) AS rej FROM Acct_Tour_Progrm_Mst WHERE Pk_Id = ?", [tid])
        if not row:
            return False, 'warning', 'Tour program not found.'
        if st == 'A' and row['fin']:
            return False, 'warning', 'This tour program is already approved.'
        DB.execute("""
            INSERT INTO Acct_High_Lvl_Approval_Details (Fk_Tour_PrgmId, BillStatus, Remarks, Status_Date, Level_Type, Fk_UserId)
            VALUES (?, ?, ?, GETDATE(), ?, ?)
        """, [tid, st, rem, safe_str(level_label, 30), uid])
        if st == 'A':
            DB.execute("UPDATE Acct_Tour_Progrm_Mst SET IsFinalApproved = 1, IsReject = 0 WHERE Pk_Id = ?", [tid])
        elif st == 'R':
            DB.execute("UPDATE Acct_Tour_Progrm_Mst SET IsReject = 1 WHERE Pk_Id = ?", [tid])
        return True, 'success', f"Tour Program #{tid} {'Approved' if st == 'A' else 'Rejected'} ({level_label})."

    @staticmethod
    def get_td_configured_depts():
        return DB.fetch_all("""
            SELECT DISTINCT L.Fk_deptId AS id, ISNULL(D.description, L.Fk_deptId) AS name
            FROM Acct_TD_Aprvl_lvl_Mst L
            LEFT JOIN Department_Mst D ON L.Fk_deptId = D.pk_deptid
            WHERE ISNULL(L.IsActive, 1) = 1
            ORDER BY name ASC
        """)

    @staticmethod
    def get_tour_approval_rows(filters, stage='approve_vc', page=1, per_page=10):
        offset = max(0, (page - 1) * per_page)
        st = (filters.get('status') or 'P').strip().upper()[:1]
        where, params = "WHERE 1=1", []
        month_names = {
            1: 'JANUARY', 2: 'FEBRUARY', 3: 'MARCH', 4: 'APRIL', 5: 'MAY', 6: 'JUNE',
            7: 'JULY', 8: 'AUGUST', 9: 'SEPTEMBER', 10: 'OCTOBER', 11: 'NOVEMBER', 12: 'DECEMBER',
        }
        if stage == 'approve_assistant':
            where += " AND A.ApprovedStatus = ?"
            params.append(st)
            if filters.get('level_id'):
                where += " AND A.fk_appId = ?"
                params.append(safe_int(filters['level_id'], 0))
            if filters.get('dept_id'):
                where += " AND E.fk_deptid = ?"
                params.append(filters['dept_id'])
            if filters.get('from_date'):
                fd = safe_date_iso(filters['from_date'])
                if fd:
                    where += " AND ISNULL(A.ApprovalDate, M.CreatedDate) >= ?"
                    params.append(fd)
            if filters.get('to_date'):
                td = safe_date_iso(filters['to_date'])
                if td:
                    where += " AND ISNULL(A.ApprovalDate, M.CreatedDate) <= DATEADD(day, 1, CAST(? AS DATE))"
                    params.append(td)
            total = DB.fetch_scalar(f"""
                SELECT COUNT(*) FROM Acct_TD_BillApproval_Detail A
                INNER JOIN Acct_Tour_Progrm_Mst M ON A.Fk_Tour_PrgmId = M.Pk_Id
                LEFT JOIN SAL_Employee_Mst E ON M.Fk_EmpId = E.pk_empid {where}
            """, params) or 0
            raw = DB.fetch_all(f"""
                SELECT M.Pk_Id AS id,
                       ISNULL(CO.description, '') + CASE WHEN ISNULL(CO.description,'')<>'' AND ISNULL(D.description,'')<>'' THEN ' / ' ELSE '' END + ISNULL(D.description, '') AS ctrl_dept,
                       M.Month, M.Year, ISNULL(E.empname, '') AS empname,
                       CONVERT(VARCHAR(10), A.ApprovalDate, 103) AS approved_date,
                       ISNULL(A.Tour_Type, ISNULL(M.Tour_Type, 'T')) AS tour_type_code
                FROM Acct_TD_BillApproval_Detail A
                INNER JOIN Acct_Tour_Progrm_Mst M ON A.Fk_Tour_PrgmId = M.Pk_Id
                LEFT JOIN SAL_Employee_Mst E ON M.Fk_EmpId = E.pk_empid
                LEFT JOIN Department_Mst D ON E.fk_deptid = D.pk_deptid
                LEFT JOIN SAL_ControllingOffice_Mst CO ON E.fk_controllingid = CO.pk_Controllid
                {where}
                ORDER BY A.ApprovalDate ASC, A.pkId ASC
                OFFSET {offset} ROWS FETCH NEXT {per_page} ROWS ONLY
            """, params)
        else:
            lvl_map = {
                'approve_hod': 'HOD',
                'approve_controlling': 'Comptrolling Officer',
                'approve_vc': 'Vice Chancellor',
            }
            where += " AND H.Level_Type = ? AND H.BillStatus = ?"
            params.extend([lvl_map.get(stage, 'Vice Chancellor'), st])
            if filters.get('dept_id'):
                where += " AND E.fk_deptid = ?"
                params.append(filters['dept_id'])
            if filters.get('emp_id'):
                where += " AND M.Fk_EmpId = ?"
                params.append(filters['emp_id'])
            if filters.get('from_date'):
                fd = safe_date_iso(filters['from_date'])
                if fd:
                    where += " AND M.CreatedDate >= ?"
                    params.append(fd)
            if filters.get('to_date'):
                td = safe_date_iso(filters['to_date'])
                if td:
                    where += " AND M.CreatedDate <= DATEADD(day, 1, CAST(? AS DATE))"
                    params.append(td)
            total = DB.fetch_scalar(f"""
                SELECT COUNT(*) FROM Acct_High_Lvl_Approval_Details H
                INNER JOIN Acct_Tour_Progrm_Mst M ON H.Fk_Tour_PrgmId = M.Pk_Id
                LEFT JOIN SAL_Employee_Mst E ON M.Fk_EmpId = E.pk_empid {where}
            """, params) or 0
            raw = DB.fetch_all(f"""
                SELECT M.Pk_Id AS id,
                       ISNULL(CO.description, '') + CASE WHEN ISNULL(CO.description,'')<>'' AND ISNULL(D.description,'')<>'' THEN ' / ' ELSE '' END + ISNULL(D.description, '') AS ctrl_dept,
                       M.Month, M.Year, ISNULL(E.empname, '') AS empname,
                       CONVERT(VARCHAR(10), H.Status_Date, 103) AS approved_date,
                       ISNULL(M.Tour_Type, 'T') AS tour_type_code
                FROM Acct_High_Lvl_Approval_Details H
                INNER JOIN Acct_Tour_Progrm_Mst M ON H.Fk_Tour_PrgmId = M.Pk_Id
                LEFT JOIN SAL_Employee_Mst E ON M.Fk_EmpId = E.pk_empid
                LEFT JOIN Department_Mst D ON E.fk_deptid = D.pk_deptid
                LEFT JOIN SAL_ControllingOffice_Mst CO ON E.fk_controllingid = CO.pk_Controllid
                {where}
                ORDER BY H.Status_Date ASC, H.Pk_Id ASC
                OFFSET {offset} ROWS FETCH NEXT {per_page} ROWS ONLY
            """, params)
        for r in raw:
            mnum = safe_int(r.get('Month'), 0)
            r['tour_month'] = month_names.get(mnum, str(r.get('Month') or ''))
            tc = (r.get('tour_type_code') or 'T').strip().upper()
            r['tour_type'] = 'Revised' if tc == 'R' else 'Tentative'
        return raw, int(total)

    @staticmethod
    def get_td_levels(page=1, per_page=10):
        offset = max(0, (page - 1) * per_page)
        total = DB.fetch_scalar("SELECT COUNT(*) FROM Acct_TD_Aprvl_lvl_Mst WHERE ISNULL(IsActive, 1) = 1") or 0
        rows = DB.fetch_all(f"""
            SELECT L.Pk_Id AS id, L.Fk_deptId AS dept_id,
                   ISNULL(D.description, CAST(L.Fk_deptId AS VARCHAR(20))) AS dept_name,
                   L.LevelName, L.LevelOrder
            FROM Acct_TD_Aprvl_lvl_Mst L
            LEFT JOIN Department_Mst D ON L.Fk_deptId = D.pk_deptid
            WHERE ISNULL(L.IsActive, 1) = 1
            ORDER BY L.Pk_Id DESC
            OFFSET {offset} ROWS FETCH NEXT {per_page} ROWS ONLY
        """)
        return rows, int(total)

    @staticmethod
    def save_td_level(data, user_id):
        pk_id = safe_int(data.get('pk_id'), 0)
        dept_id = safe_str(data.get('dept_id'), 20)
        lname = safe_str(data.get('level_name'), 100)
        lord = safe_int(data.get('level_order'), 1, 1, 99)
        if not (dept_id and lname):
            return False, 'Department and Level Name are required.'
        if pk_id:
            DB.execute("UPDATE Acct_TD_Aprvl_lvl_Mst SET Fk_deptId = ?, LevelName = ?, LevelOrder = ? WHERE Pk_Id = ?", [dept_id, lname, lord, pk_id])
            return True, 'Approval Level updated successfully.'
        DB.execute("INSERT INTO Acct_TD_Aprvl_lvl_Mst (Fk_deptId, LevelName, LevelOrder, IsActive) VALUES (?, ?, ?, 1)", [dept_id, lname, lord])
        return True, 'Approval Level saved successfully.'

    @staticmethod
    def delete_td_level(pk_id):
        return DB.execute("UPDATE Acct_TD_Aprvl_lvl_Mst SET IsActive = 0 WHERE Pk_Id = ?", [safe_int(pk_id, 0)])

    @staticmethod
    def get_td_user_maps():
        return DB.fetch_all("""
            SELECT M.Pk_Id AS id, L.Fk_deptId AS dept_id, M.Fk_appId AS app_id, M.Fk_UserId AS user_id,
                   ISNULL(D.description, '') AS dept_name,
                   ISNULL(L.LevelName, '') AS level_name,
                   ISNULL(U.loginname, CAST(M.Fk_UserId AS VARCHAR(20))) AS user_name
            FROM Acct_TD_Aprvl_Lvl_UserMapping M
            LEFT JOIN Acct_TD_Aprvl_lvl_Mst L ON M.Fk_appId = L.Pk_Id
            LEFT JOIN Department_Mst D ON L.Fk_deptId = D.pk_deptid
            LEFT JOIN UM_Users_Mst U ON M.Fk_UserId = U.pk_userId
            WHERE ISNULL(M.IsActive, 1) = 1 ORDER BY M.Pk_Id DESC
        """)

    @staticmethod
    def save_td_user_map(data):
        pk_id = safe_int(data.get('pk_id'), 0)
        app_id = safe_int(data.get('app_id'), 0)
        uid = safe_str(data.get('map_user_id'), 30)
        if not (app_id and uid):
            return False, 'Approval Level and User Name are required.'
        if pk_id:
            DB.execute("UPDATE Acct_TD_Aprvl_Lvl_UserMapping SET Fk_appId = ?, Fk_UserId = ? WHERE Pk_Id = ?", [app_id, uid, pk_id])
            return True, 'User mapping updated successfully.'
        DB.execute("INSERT INTO Acct_TD_Aprvl_Lvl_UserMapping (Fk_appId, Fk_UserId, IsActive) VALUES (?, ?, 1)", [app_id, uid])
        return True, 'User mapping saved successfully.'

    @staticmethod
    def delete_td_user_map(pk_id):
        return DB.execute("UPDATE Acct_TD_Aprvl_Lvl_UserMapping SET IsActive = 0 WHERE Pk_Id = ?", [safe_int(pk_id, 0)])

    @staticmethod
    def get_specializations():
        return DB.fetch_all("SELECT Pk_BranchId AS id, Branchname AS name FROM SMS_BranchMst WHERE ISNULL(Branchname,'') <> '' ORDER BY Branchname")

    @staticmethod
    def get_adfas_mappings():
        rows = DB.fetch_all("""
            SELECT MIN(C.Pk_Id) AS id, C.Fk_SpecId AS spec_id, C.Fk_empid AS emp_id,
                   ISNULL(B.Branchname, '') AS branch_name,
                   ISNULL(E.empname, CAST(C.Fk_empid AS VARCHAR(20))) AS emp_name,
                   COUNT(DISTINCT C.Fk_DeptId) AS dept_count
            FROM Acct_TD_ComptApproval_Process C
            LEFT JOIN SMS_BranchMst B ON C.Fk_SpecId = B.Pk_BranchId
            LEFT JOIN SAL_Employee_Mst E ON C.Fk_empid = E.pk_empid
            GROUP BY C.Fk_SpecId, C.Fk_empid, B.Branchname, E.empname
            ORDER BY B.Branchname ASC, E.empname ASC
        """)
        all_depts = DB.fetch_all("SELECT Fk_SpecId, Fk_empid, Fk_DeptId FROM Acct_TD_ComptApproval_Process")
        dmap = {}
        for x in all_depts:
            k = (x['Fk_SpecId'], x['Fk_empid'])
            dmap.setdefault(k, []).append(str(x['Fk_DeptId']))
        for r in rows:
            r['dept_ids'] = dmap.get((r['spec_id'], r['emp_id']), [])
        return rows

    @staticmethod
    def save_adfas_mapping(data):
        spec_id = safe_int(data.get('spec_id'), 0)
        emp_id = safe_str(data.get('emp_id'), 30)
        dept_ids = [safe_str(d, 20) for d in data.getlist('dept_ids') if safe_str(d, 20)] if hasattr(data, 'getlist') else []
        if not (spec_id and emp_id and dept_ids):
            return False, 'Specialization, Employee, and at least one Department are required.'
        DB.execute("DELETE FROM Acct_TD_ComptApproval_Process WHERE Fk_SpecId = ? AND Fk_empid = ?", [spec_id, emp_id])
        for did in dept_ids:
            DB.execute("INSERT INTO Acct_TD_ComptApproval_Process (Fk_SpecId, Fk_empid, Fk_DeptId) VALUES (?, ?, ?)", [spec_id, emp_id, did])
        return True, f'AD(FAS) Mapping saved for {len(dept_ids)} department(s).'

    @staticmethod
    def delete_adfas_mapping(pk_id):
        row = DB.fetch_one("SELECT Fk_SpecId, Fk_empid FROM Acct_TD_ComptApproval_Process WHERE Pk_Id = ?", [safe_int(pk_id, 0)])
        if not row:
            return False
        return DB.execute("DELETE FROM Acct_TD_ComptApproval_Process WHERE Fk_SpecId = ? AND Fk_empid = ?", [row['Fk_SpecId'], row['Fk_empid']])
