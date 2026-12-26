from datetime import datetime
from app.db import DB
from app.security import safe_date_iso, safe_float, safe_int, safe_str


class BudgetManagementModel:
    """SQL Server data access layer for Budget Management (Module 47 — bit-by-bit live parity)."""

    # ------------------------------------------------------------------
    # DASHBOARD CHARTS (4 LIVE HIGHCHARTS CARDS ON Admin_Home.aspx?MID=NDc=)
    # ------------------------------------------------------------------
    @staticmethod
    def get_dashboard_fin_years():
        return DB.fetch_all("""
            SELECT pk_finid AS id,
                   CAST(YEAR(date1) AS VARCHAR(4)) + ' -- ' + CAST(YEAR(date2) AS VARCHAR(4)) AS label,
                   CAST(YEAR(date1) AS VARCHAR(4)) + '-' + CAST(YEAR(date2) AS VARCHAR(4)) AS name,
                   ISNULL(active, 'N') AS active
            FROM SAL_Financial_Year
            ORDER BY date1 ASC
        """)

    @staticmethod
    def get_default_dashboard_fin_id():
        # Prefer latest FY that has sanctioned budget data; fallback to active FY
        row = DB.fetch_one("""
            SELECT TOP 1 M.fk_finid AS id
            FROM BMS_Budget_Mst M
            INNER JOIN BMS_Budget_Dtl D ON D.fk_budgetID = M.pk_budgetID
            INNER JOIN SAL_Financial_Year FY ON M.fk_finid = FY.pk_finid
            WHERE ISNULL(D.SanctionAmount, 0) > 0
            ORDER BY FY.date1 DESC
        """)
        if row:
            return row['id']
        return BudgetManagementModel.get_active_fin_year()['id']

    @staticmethod
    def get_dashboard_stats(fin_id):
        """Returns exact live 4-card Budget Management dashboard dataset for selected Financial Year."""
        fy_row = DB.fetch_one("""
            SELECT pk_finid AS id,
                   CAST(YEAR(date1) AS VARCHAR(4)) + ' -- ' + CAST(YEAR(date2) AS VARCHAR(4)) AS label,
                   CAST(YEAR(date1) AS VARCHAR(4)) + '-' + CAST(YEAR(date2) AS VARCHAR(4)) AS name
            FROM SAL_Financial_Year WHERE pk_finid = ?
        """, [fin_id]) or {'id': fin_id, 'label': fin_id, 'name': fin_id}

        # Card 1: Total Allotted Budget vs Expenditure Budget vs Remaining Budget
        allotted = float(DB.fetch_scalar("""
            SELECT ISNULL(SUM(ISNULL(D.SanctionAmount, 0)), 0)
            FROM BMS_Budget_Dtl D
            INNER JOIN BMS_Budget_Mst M ON D.fk_budgetID = M.pk_budgetID
            WHERE M.fk_finid = ? AND ISNULL(M.fk_budgetcatid, 2) = 2 AND M.fk_budgetType = 1
        """, [fin_id]) or 0.0)

        expenditure = float(DB.fetch_scalar("""
            SELECT ISNULL(SUM(ISNULL(GrossBillAmount, 0)), 0)
            FROM Acct_Bill_Master
            WHERE Fk_FinId = ? AND ISNULL(IsBillSubmit, 0) = 1 AND ISNULL(IsReject, 0) = 0
        """, [fin_id]) or 0.0)

        remaining = max(0.0, round(allotted - expenditure, 2))
        exp_pct = round((expenditure / allotted) * 100.0, 2) if allotted > 0 else 0.0
        rem_pct = round(100.0 - exp_pct, 2) if allotted > 0 else 0.0

        # Card 2: Quarterly Expenditure of Allotted Budget (Q1 Apr-Jun, Q2 Jul-Sep, Q3 Oct-Dec, Q4 Jan-Mar)
        q_rows = DB.fetch_all("""
            SELECT CASE
                     WHEN MONTH(BillDate) IN (4, 5, 6) THEN 1
                     WHEN MONTH(BillDate) IN (7, 8, 9) THEN 2
                     WHEN MONTH(BillDate) IN (10, 11, 12) THEN 3
                     ELSE 4
                   END AS q,
                   ISNULL(SUM(ISNULL(GrossBillAmount, 0)), 0) AS amt
            FROM Acct_Bill_Master
            WHERE Fk_FinId = ? AND ISNULL(IsBillSubmit, 0) = 1 AND ISNULL(IsReject, 0) = 0
            GROUP BY CASE
                     WHEN MONTH(BillDate) IN (4, 5, 6) THEN 1
                     WHEN MONTH(BillDate) IN (7, 8, 9) THEN 2
                     WHEN MONTH(BillDate) IN (10, 11, 12) THEN 3
                     ELSE 4
                   END
        """, [fin_id])
        q_map = {int(r['q']): float(r['amt'] or 0.0) for r in q_rows}
        q_total = sum(q_map.values())
        quarters = []
        for qi in (1, 2, 3, 4):
            amt = round(q_map.get(qi, 0.0), 2)
            pct = round((amt / q_total) * 100.0, 2) if q_total > 0 else 0.0
            quarters.append({'q': qi, 'label': f'Quater{qi}', 'amount': amt, 'pct': pct})

        # Card 3: FundType Wise Budget Detail (ordered alphabetically like live X-axis)
        ft_budget = DB.fetch_all("""
            SELECT F.pk_fundid AS id, F.fundtype AS name,
                   ISNULL((
                       SELECT SUM(ISNULL(D.SanctionAmount, 0))
                       FROM BMS_Budget_Dtl D
                       INNER JOIN BMS_Budget_Mst M ON D.fk_budgetID = M.pk_budgetID
                       WHERE M.fk_finid = ? AND M.fk_fundType = F.pk_fundid
                         AND ISNULL(M.fk_budgetcatid, 2) = 2 AND M.fk_budgetType = 1
                   ), 0) AS amount
            FROM fundtype_master F
            ORDER BY F.fundtype ASC
        """, [fin_id])

        # Card 4: FundType Wise Scheme Detail (exact live X-axis order & counts)
        ft_schemes_raw = DB.fetch_all("""
            SELECT F.pk_fundid AS id, F.fundtype AS name,
                   COUNT(CASE WHEN ISNULL(H.Active, 1) = 1 THEN H.pk_anc END) AS scheme_count
            FROM fundtype_master F
            LEFT JOIN Acct_HeadCode H ON H.fk_fundid = F.pk_fundid
            GROUP BY F.pk_fundid, F.fundtype
        """)
        live_order = {'Other Agency': 1, 'Plan': 2, 'Centrally Sponsored': 3, 'ICAR': 4, '---': 5, 'Non-Plan': 6}
        ft_schemes = sorted(ft_schemes_raw, key=lambda r: live_order.get((r['name'] or '').strip(), 99))

        return {
            'fin_year': fy_row,
            'allotted': round(allotted, 2),
            'expenditure': round(expenditure, 2),
            'remaining': remaining,
            'exp_pct': exp_pct,
            'rem_pct': rem_pct,
            'quarters': quarters,
            'fund_budget': [{'name': r['name'], 'amount': round(float(r['amount'] or 0), 2)} for r in ft_budget],
            'fund_schemes': [{'name': r['name'], 'count': int(r['scheme_count'] or 0)} for r in ft_schemes],
        }

    # ------------------------------------------------------------------
    # COMMON LOOKUPS
    # ------------------------------------------------------------------
    @staticmethod
    def get_fin_years():
        return DB.fetch_all("""
            SELECT pk_finid AS id,
                   CAST(YEAR(date1) AS VARCHAR(4)) + '-' + CAST(YEAR(date2) AS VARCHAR(4)) AS name,
                   ISNULL(Lyear, '') AS lyear, ISNULL(active, 'N') AS active
            FROM SAL_Financial_Year ORDER BY date1 DESC
        """)

    @staticmethod
    def get_active_fin_year(user_id=None):
        if user_id:
            row = DB.fetch_one("""
                SELECT TOP 1 FY.pk_finid AS id,
                       CAST(YEAR(FY.date1) AS VARCHAR(4)) + '-' + CAST(YEAR(FY.date2) AS VARCHAR(4)) AS name
                FROM Acct_User_Configuration C
                INNER JOIN SAL_Financial_Year FY ON C.finid = FY.pk_finid
                WHERE C.userid = ?
            """, [str(user_id)])
            if row:
                return row
        row = DB.fetch_one("""
            SELECT TOP 1 pk_finid AS id,
                   CAST(YEAR(date1) AS VARCHAR(4)) + '-' + CAST(YEAR(date2) AS VARCHAR(4)) AS name
            FROM SAL_Financial_Year
            WHERE active = 'Y' OR active = '1'
            ORDER BY date1 DESC
        """)
        if row:
            return row
        row = DB.fetch_one("""
            SELECT TOP 1 pk_finid AS id,
                   CAST(YEAR(date1) AS VARCHAR(4)) + '-' + CAST(YEAR(date2) AS VARCHAR(4)) AS name
            FROM SAL_Financial_Year ORDER BY date1 DESC
        """)
        return row or {'id': 'CO-18', 'name': '2025-2026'}

    @staticmethod
    def get_budget_fin_year():
        row = DB.fetch_one("""
            SELECT TOP 1 pk_finid AS id,
                   CAST(YEAR(date1) AS VARCHAR(4)) + '-' + CAST(YEAR(date2) AS VARCHAR(4)) AS name
            FROM SAL_Financial_Year
            WHERE active = 'Y' OR active = '1'
            ORDER BY date1 DESC
        """)
        if row:
            return row
        return BudgetManagementModel.get_active_fin_year()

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
                SELECT TOP 1 E.fk_ddoid
                FROM UM_Users_Mst U
                INNER JOIN SAL_Employee_Mst E ON U.fk_empId = E.pk_empid
                WHERE U.pk_userId = ? AND ISNULL(E.fk_ddoid, '') <> ''
            """, [str(user_id)])
            if ddo:
                return ddo
            ddo = DB.fetch_scalar("""
                SELECT TOP 1 DL.fk_ddoid
                FROM UM_UserModuleDetails UM
                INNER JOIN DDO_Loc_Mapping DL ON UM.fk_locid = DL.fk_locid
                WHERE UM.fk_userId = ? AND ISNULL(DL.fk_ddoid, '') <> ''
                ORDER BY CASE WHEN UM.fk_moduleId = 47 THEN 0 ELSE 1 END
            """, [str(user_id)])
            if ddo:
                return ddo
        return DB.fetch_scalar("SELECT TOP 1 pk_ddoid FROM DDO_Mst WHERE Description = 'Comptroller'") or 'VC-37'

    @staticmethod
    def get_ddos():
        return DB.fetch_all("""
            SELECT pk_ddoid AS id, Description AS name,
                   ISNULL(NULLIF(LTRIM(RTRIM(ddoAlias)), ''), 'CU') AS alias
            FROM DDO_Mst
            WHERE ISNULL(Description, '') <> ''
            ORDER BY Description
        """)

    @staticmethod
    def get_ddo_sectors(ddo_id='', fin_id=''):
        if ddo_id:
            if fin_id:
                rows = DB.fetch_all("""
                    SELECT DISTINCT S.Pk_SectorId AS id, S.Description AS name
                    FROM BMS_DDOBudgetHeadMapp_Mst M
                    INNER JOIN BMS_Sector_Mst S ON M.fk_sectorid = S.Pk_SectorId
                    WHERE M.fk_ddoid = ? AND M.fk_finyearid = ?
                    ORDER BY S.Description ASC
                """, [ddo_id, fin_id])
                if rows:
                    return rows
            rows = DB.fetch_all("""
                SELECT DISTINCT S.Pk_SectorId AS id, S.Description AS name
                FROM BMS_DDOBudgetHeadMapp_Mst M
                INNER JOIN BMS_Sector_Mst S ON M.fk_sectorid = S.Pk_SectorId
                WHERE M.fk_ddoid = ?
                ORDER BY S.Description ASC
            """, [ddo_id])
            if rows:
                return rows
            dash = DB.fetch_all("SELECT Pk_SectorId AS id, Description AS name FROM BMS_Sector_Mst WHERE Pk_SectorId = 1")
            if dash:
                return dash
        return DB.fetch_all("SELECT Pk_SectorId AS id, Description AS name FROM BMS_Sector_Mst ORDER BY Description ASC")

    @staticmethod
    def get_ddo_cascaded_schemes(ddo_id='', fin_id='', fund_id='', sector_id=''):
        params = []
        where = "WHERE 1=1"
        if ddo_id:
            where += " AND M.fk_ddoid = ?"
            params.append(ddo_id)
        if fin_id:
            where += " AND M.fk_finyearid = ?"
            params.append(fin_id)
        if sector_id:
            where += " AND ISNULL(M.fk_sectorid, 1) = ?"
            params.append(safe_int(sector_id, 1))
        if fund_id:
            where += " AND H.fk_fundid = ?"
            params.append(fund_id)
        rows = DB.fetch_all(f"""
            SELECT DISTINCT H.pk_anc AS id,
                   ISNULL(H.Headcode, '') + CASE WHEN ISNULL(H.HeadDescription, '') <> '' THEN '/' + H.HeadDescription ELSE '' END AS name,
                   H.Headcode, H.HeadDescription, H.fk_fundid
            FROM BMS_DDOBudgetHeadMapp_Mst M
            INNER JOIN Acct_HeadCode H ON M.fk_anc = H.pk_anc
            {where} AND M.fk_budgetcatid = 2 AND ISNULL(H.Active, 1) = 1
            ORDER BY H.Headcode ASC
        """, params)
        if rows:
            return rows
        # Fallback: schemes for fund_id (or all active schemes)
        if fund_id:
            return DB.fetch_all("""
                SELECT TOP 500 pk_anc AS id,
                       ISNULL(Headcode, '') + CASE WHEN ISNULL(HeadDescription, '') <> '' THEN '/' + HeadDescription ELSE '' END AS name,
                       Headcode, HeadDescription, fk_fundid
                FROM Acct_HeadCode WHERE fk_fundid = ? AND ISNULL(Active, 1) = 1 ORDER BY Headcode ASC
            """, [fund_id])
        return DB.fetch_all("""
            SELECT TOP 500 pk_anc AS id,
                   ISNULL(Headcode, '') + CASE WHEN ISNULL(HeadDescription, '') <> '' THEN '/' + HeadDescription ELSE '' END AS name,
                   Headcode, HeadDescription, fk_fundid
            FROM Acct_HeadCode WHERE ISNULL(Active, 1) = 1 ORDER BY Headcode ASC
        """)

    @staticmethod
    def get_undo_submit_exp_budgets(budget_type_id=3):
        return DB.fetch_all("""
            SELECT M.pk_budgetID AS id, ISNULL(M.AutoBudgetCode, '') AS budget_code,
                   ISNULL(CAST(YEAR(FY.date1) AS VARCHAR(4)) + '-' + CAST(YEAR(FY.date2) AS VARCHAR(4)), M.fk_finid) AS fin_year,
                   ISNULL(D.Description, M.fk_ddoID) AS ddo_name,
                   ISNULL(F.fundtype, '') AS fund_type,
                   ISNULL(S.Description, '-') AS sector_name,
                   ISNULL(H.Headcode, '') + CASE WHEN ISNULL(H.HeadDescription, '') <> '' THEN '/' + H.HeadDescription ELSE '' END AS scheme_name
            FROM BMS_Budget_Mst M
            LEFT JOIN SAL_Financial_Year FY ON M.fk_finid = FY.pk_finid
            LEFT JOIN DDO_Mst D ON M.fk_ddoID = D.pk_ddoid
            LEFT JOIN fundtype_master F ON M.fk_fundType = F.pk_fundid
            LEFT JOIN BMS_Sector_Mst S ON M.fk_SectorID = S.Pk_SectorId
            OUTER APPLY (SELECT TOP 1 fk_anc FROM BMS_Budget_Scheme_Dtl WHERE fk_budgetid = M.pk_budgetID) SD
            LEFT JOIN Acct_HeadCode H ON SD.fk_anc = H.pk_anc
            WHERE ISNULL(M.fk_budgetcatid, 2) = 2 AND M.fk_budgetType = ?
              AND ISNULL(M.IsSubmit, 0) = 1 AND ISNULL(M.IsApprove, 0) = 0 AND ISNULL(M.IsSanction, 0) = 0
            ORDER BY FY.date1 DESC, M.pk_budgetID DESC
        """, [budget_type_id])

    @staticmethod
    def get_exp_soe_entry_lines(budget_id=None, fin_id='', ddo_id='', fund_id='', sector_id=1, anc_id=None, budget_type_id=1, sort_mode=''):
        bid = safe_int(budget_id, 0)
        existing_hdr = None
        if not bid and fin_id and ddo_id and fund_id and safe_int(anc_id, 0) and budget_type_id:
            sec = safe_int(sector_id, 1) or 1
            existing_hdr = DB.fetch_one("""
                SELECT TOP 1 M.pk_budgetID, M.fk_finid, M.fk_ddoID, M.fk_SectorID, M.fk_fundType, SD.fk_anc,
                       ISNULL(M.AutoBudgetCode, '') AS budget_code,
                       ISNULL(M.ManualBudgetCode, '') AS manual_code,
                       ISNULL(M.IsSubmit, 0) AS is_submit
                FROM BMS_Budget_Mst M
                INNER JOIN BMS_Budget_Scheme_Dtl SD ON SD.fk_budgetid = M.pk_budgetID
                WHERE ISNULL(M.fk_budgetcatid, 2) = 2 AND M.fk_budgetType = ?
                  AND M.fk_finid = ? AND M.fk_ddoID = ? AND M.fk_fundType = ?
                  AND ISNULL(M.fk_SectorID, 1) = ? AND SD.fk_anc = ?
                ORDER BY M.pk_budgetID DESC
            """, [safe_int(budget_type_id, 1), fin_id, ddo_id, fund_id, sec, safe_int(anc_id, 0)])
            if existing_hdr:
                bid = int(existing_hdr['pk_budgetID'])
        if bid:
            hdr = existing_hdr or DB.fetch_one("""
                SELECT M.pk_budgetID, M.fk_finid, M.fk_ddoID, M.fk_SectorID, M.fk_fundType, SD.fk_anc,
                       ISNULL(M.AutoBudgetCode, '') AS budget_code,
                       ISNULL(M.ManualBudgetCode, '') AS manual_code,
                       ISNULL(M.IsSubmit, 0) AS is_submit
                FROM BMS_Budget_Mst M
                OUTER APPLY (SELECT TOP 1 fk_anc FROM BMS_Budget_Scheme_Dtl WHERE fk_budgetid = M.pk_budgetID) SD
                WHERE M.pk_budgetID = ?
            """, [bid])
            if not hdr:
                return {'labels': BudgetManagementModel._income_fy_labels(fin_id), 'rows': [], 'grand_total': 0.0, 'existing_budget_id': None, 'is_submitted': False}
            fin_id = hdr['fk_finid']
            ddo_id = hdr['fk_ddoID']
            sector_id = hdr['fk_SectorID'] or 1
            anc_id = hdr['fk_anc']
            ord_sql = (
                "ORDER BY CASE WHEN ISNULL(N.Pk_BudgetNatureId, 6) = 6 THEN 0 ELSE 1 END, ISNULL(G.[Order], '') ASC, ISNULL(G.Description, '') ASC, ISNULL(H.Description, '') ASC, D.pk_BudgetDtlID ASC"
                if sort_mode in ('co', 'dept')
                else "ORDER BY CASE WHEN ISNULL(N.Pk_BudgetNatureId, 6) = 6 THEN 0 ELSE 1 END, D.pk_BudgetDtlID ASC"
            )
            raw_rows = DB.fetch_all(f"""
                SELECT D.pk_BudgetDtlID AS dtl_id, D.fk_budgetheadid AS soe_id,
                       CASE WHEN ISNULL(N.Pk_BudgetNatureId, 6) = 6 THEN 'Revenue Expenditure (Recurring)'
                            WHEN ISNULL(N.Pk_BudgetNatureId, 6) = 5 THEN 'Capital Expenditure'
                            ELSE ISNULL(N.Description, '') END AS nature_name,
                       ISNULL(N.Pk_BudgetNatureId, 99) AS nature_ord,
                       ISNULL(G.[Order], '') AS group_code, ISNULL(G.Description, '') AS group_name,
                       ISNULL(H.BudgetHeadCode, '') AS soe_code, ISNULL(H.Description, '') AS soe_name,
                       ISNULL(D.Amount, 0) AS amount,
                       ISNULL(D.ApprovReqAmount, 0) AS app_amt,
                       ISNULL(D.SanctionAmount, 0) AS sanc_amt,
                       ISNULL(D.ActualUpto, 0) AS actual_upto,
                       ISNULL(D.ExpenditureUptoMarch, 0) AS exp_upto_march,
                       ISNULL(D.Remarks, '') AS remarks
                FROM BMS_Budget_Dtl D
                INNER JOIN BMS_BudgetHead_Mst H ON D.fk_budgetheadid = H.Pk_BudgetHeadId
                LEFT JOIN BMS_BudgetGroup_Mst G ON H.Fk_budgetgroupid = G.Pk_groupid
                LEFT JOIN BMS_BudgetNature_Mst N ON G.Fk_BudgetNatureID = N.Pk_BudgetNatureId
                WHERE D.fk_budgetID = ?
                {ord_sql}
            """, [bid])
        else:
            hdr = None
            sec = safe_int(sector_id, 1) or 1
            anc = safe_int(anc_id, 0)
            raw_rows = []
            if ddo_id and anc:
                # Mapped SOEs for (fin_id, ddo_id, sector_id, anc_id) — fallback to latest FY mapping for same (ddo, sector, anc)
                map_ids = DB.fetch_all("""
                    SELECT Pk_MappId FROM BMS_DDOBudgetHeadMapp_Mst
                    WHERE fk_budgetcatid = 2 AND fk_ddoid = ? AND ISNULL(fk_sectorid, 1) = ? AND fk_anc = ? AND fk_finyearid = ?
                """, [ddo_id, sec, anc, fin_id])
                if not map_ids:
                    map_ids = DB.fetch_all("""
                        SELECT TOP 2 M.Pk_MappId FROM BMS_DDOBudgetHeadMapp_Mst M
                        LEFT JOIN SAL_Financial_Year FY ON M.fk_finyearid = FY.pk_finid
                        WHERE M.fk_budgetcatid = 2 AND M.fk_ddoid = ? AND ISNULL(M.fk_sectorid, 1) = ? AND M.fk_anc = ?
                        ORDER BY FY.date1 DESC, M.Pk_MappId DESC
                    """, [ddo_id, sec, anc])
                if map_ids:
                    placeholders = ','.join('?' for _ in map_ids)
                    raw_rows = DB.fetch_all(f"""
                        SELECT DISTINCT 0 AS dtl_id, H.Pk_BudgetHeadId AS soe_id,
                               CASE WHEN ISNULL(N.Pk_BudgetNatureId, 6) = 6 THEN 'Revenue Expenditure (Recurring)'
                                    WHEN ISNULL(N.Pk_BudgetNatureId, 6) = 5 THEN 'Capital Expenditure'
                                    ELSE ISNULL(N.Description, '') END AS nature_name,
                               CASE WHEN ISNULL(N.Pk_BudgetNatureId, 6) = 6 THEN 0 ELSE 1 END AS nature_ord,
                               ISNULL(G.[Order], '') AS group_code, ISNULL(G.Description, '') AS group_name,
                               ISNULL(H.BudgetHeadCode, '') AS soe_code, ISNULL(H.Description, '') AS soe_name,
                               CAST(0.00 AS DECIMAL(18,2)) AS amount,
                               CAST(0.00 AS DECIMAL(18,2)) AS app_amt,
                               CAST(0.00 AS DECIMAL(18,2)) AS sanc_amt,
                               '' AS remarks,
                               ISNULL(T.[order], 999) AS map_ord, H.Pk_BudgetHeadId AS hid_ord
                        FROM BMS_DDOBudgetHeadMapp_Trn T
                        INNER JOIN BMS_BudgetHead_Mst H ON T.fk_budgetheadid = H.Pk_BudgetHeadId
                        LEFT JOIN BMS_BudgetGroup_Mst G ON H.Fk_budgetgroupid = G.Pk_groupid
                        LEFT JOIN BMS_BudgetNature_Mst N ON G.Fk_BudgetNatureID = N.Pk_BudgetNatureId
                        WHERE T.fk_mapid IN ({placeholders}) AND T.fk_budgetheadid IS NOT NULL
                        ORDER BY nature_ord ASC, map_ord ASC, hid_ord ASC
                    """, [m['Pk_MappId'] for m in map_ids])
            if not raw_rows:
                # Fallback: all Expenditure SOEs ordered by Budget Nature (Revenue then Capital), Group, Pk
                raw_rows = DB.fetch_all("""
                    SELECT 0 AS dtl_id, H.Pk_BudgetHeadId AS soe_id,
                           CASE WHEN ISNULL(N.Pk_BudgetNatureId, 6) = 6 THEN 'Revenue Expenditure (Recurring)'
                                WHEN ISNULL(N.Pk_BudgetNatureId, 6) = 5 THEN 'Capital Expenditure'
                                ELSE ISNULL(N.Description, '') END AS nature_name,
                           CASE WHEN ISNULL(N.Pk_BudgetNatureId, 6) = 6 THEN 0 ELSE 1 END AS nature_ord,
                           ISNULL(G.[Order], '') AS group_code, ISNULL(G.Description, '') AS group_name,
                           ISNULL(H.BudgetHeadCode, '') AS soe_code, ISNULL(H.Description, '') AS soe_name,
                           CAST(0.00 AS DECIMAL(18,2)) AS amount,
                           CAST(0.00 AS DECIMAL(18,2)) AS app_amt,
                           CAST(0.00 AS DECIMAL(18,2)) AS sanc_amt,
                           '' AS remarks
                    FROM BMS_BudgetHead_Mst H
                    LEFT JOIN BMS_BudgetGroup_Mst G ON H.Fk_budgetgroupid = G.Pk_groupid
                    LEFT JOIN BMS_BudgetNature_Mst N ON G.Fk_BudgetNatureID = N.Pk_BudgetNatureId
                    WHERE ISNULL(G.fk_budgetcatid, 2) = 2
                    ORDER BY CASE WHEN ISNULL(N.Pk_BudgetNatureId, 6) = 6 THEN 0 ELSE 1 END,
                             G.Pk_groupid ASC, H.Pk_BudgetHeadId ASC
                """)

        labels = BudgetManagementModel._income_fy_labels(fin_id)
        y1 = labels['y1']
        labels['fy_full_prev2'] = f"{y1 - 2}-{y1 - 1}"
        labels['fy_full_prev1'] = f"{y1 - 1}-{y1}"

        # Historical Revised (FY-2, type 3) & Original Provision (FY-1, type 1) & Current FY Sanctioned Allotment (type 1)
        hist_map = {}
        curr_allot_map = {}
        if ddo_id and anc_id and raw_rows:
            hist_rows = DB.fetch_all("""
                SELECT D.fk_budgetheadid AS soe_id, M.fk_budgetType AS btype, YEAR(FY.date1) AS yr,
                       SUM(CASE WHEN ISNULL(M.IsSanction, 0) = 1 THEN ISNULL(D.SanctionAmount, 0) + ISNULL(D.ReAppropriateAmount, 0) ELSE 0 END) AS amt,
                       SUM(ISNULL(D.SanctionAmount, 0) + ISNULL(D.ReAppropriateAmount, 0)) AS allot_amt
                FROM BMS_Budget_Mst M
                INNER JOIN BMS_Budget_Scheme_Dtl SD ON SD.fk_budgetid = M.pk_budgetID
                INNER JOIN BMS_Budget_Dtl D ON D.fk_budgetID = M.pk_budgetID
                INNER JOIN SAL_Financial_Year FY ON M.fk_finid = FY.pk_finid
                WHERE ISNULL(M.fk_budgetcatid, 2) = 2 AND M.fk_ddoID = ? AND ISNULL(M.fk_SectorID, 1) = ?
                  AND SD.fk_anc = ? AND YEAR(FY.date1) IN (?, ?, ?)
                GROUP BY D.fk_budgetheadid, M.fk_budgetType, YEAR(FY.date1)
            """, [ddo_id, safe_int(sector_id, 1) or 1, safe_int(anc_id, 0), y1 - 2, y1 - 1, y1])
            for h in hist_rows:
                hist_map[(h['soe_id'], h['btype'], int(h['yr']))] = float(h['amt'] or 0)
                if h['btype'] == 1 and int(h['yr']) == y1:
                    curr_allot_map[h['soe_id']] = float(h['allot_amt'] or 0)

        out, tot = [], 0.0
        for r in raw_rows:
            sid = r['soe_id']
            amt = float(r['amount'] or 0.0)
            act_u = float(r.get('actual_upto') or 0.0)
            exp_m = float(r.get('exp_upto_march') or 0.0)
            rev_allot = float(curr_allot_map.get(sid, 0.0))
            tot_exp = round(act_u + exp_m, 2)
            excess = round(max(0.0, tot_exp - rev_allot), 2)
            saving = round(max(0.0, rev_allot - tot_exp), 2)
            tot += amt
            out.append({
                'dtl_id': r['dtl_id'],
                'soe_id': sid,
                'nature_name': r['nature_name'] or '',
                'group_code': r['group_code'] or '',
                'group_name': r['group_name'] or '',
                'soe_code': r['soe_code'] or '',
                'soe_name': r['soe_name'] or '',
                'rev_prev2': round(hist_map.get((sid, 3, y1 - 2), 0.0), 2),
                'orig_prev1': round(hist_map.get((sid, 1, y1 - 1), 0.0), 2),
                'rev_allotment': round(rev_allot, 2),
                'actual_upto': round(act_u, 2),
                'exp_upto_march': round(exp_m, 2),
                'total_exp': tot_exp,
                'excess': excess,
                'saving': saving,
                'liability': 0.0,
                'last_actual': round(hist_map.get((sid, 7, y1 - 1), 0.0), 2),
                'amount': round(amt, 2),
                'app_amt': round(float(r['app_amt'] or amt), 2),
                'sanc_amt': round(float(r['sanc_amt'] or 0.0), 2),
                'remarks': r['remarks'] or '',
            })
        return {
            'labels': labels,
            'rows': out,
            'grand_total': round(tot, 2),
            'existing_budget_id': int(hdr['pk_budgetID']) if hdr else None,
            'existing_budget_code': (hdr.get('budget_code') or '') if hdr else '',
            'existing_manual_code': (hdr.get('manual_code') or '') if hdr else '',
            'is_submitted': bool(hdr.get('is_submit')) if hdr else False,
        }

    @staticmethod
    def get_sanction_update_budget(fin_id, ddo_id, fund_id, sector_id, anc_id):
        sec = safe_int(sector_id, 1) or 1
        anc = safe_int(anc_id, 0)
        hdr = DB.fetch_one("""
            SELECT TOP 1 M.pk_budgetID AS id, ISNULL(M.AutoBudgetCode, '') AS budget_code,
                   ISNULL(M.ManualBudgetCode, '') AS manual_code
            FROM BMS_Budget_Mst M
            INNER JOIN BMS_Budget_Scheme_Dtl SD ON SD.fk_budgetid = M.pk_budgetID
            WHERE ISNULL(M.fk_budgetcatid, 2) = 2 AND M.fk_budgetType = 1
              AND M.fk_finid = ? AND M.fk_ddoID = ? AND M.fk_fundType = ?
              AND ISNULL(M.fk_SectorID, 1) = ? AND SD.fk_anc = ?
            ORDER BY ISNULL(M.IsSanction, 0) DESC, M.pk_budgetID DESC
        """, [fin_id, ddo_id, fund_id, sec, anc])
        if not hdr:
            return {'budget_id': None, 'budget_code': '', 'rows': [], 'grand_total': 0.0}
        data = BudgetManagementModel.get_exp_soe_entry_lines(budget_id=hdr['id'])
        sanc_tot = round(sum(float(x['sanc_amt'] or 0) for x in data['rows']), 2)
        return {
            'budget_id': hdr['id'],
            'budget_code': hdr['budget_code'],
            'labels': data['labels'],
            'rows': data['rows'],
            'grand_total': sanc_tot,
        }

    @staticmethod
    def save_sanction_amount_update(data, user_id, default_ddo_id='', is_admin=False):
        bid = safe_int(data.get('budget_id'), 0)
        letter_no = safe_str(data.get('letter_no'), 80)
        if not bid:
            return False, 'No budget found for the selected Financial Year, Department, Fund Type, Sub-Department, and Scheme.'
        if not BudgetManagementModel.can_user_access_budget(bid, user_id, default_ddo_id=default_ddo_id, is_admin=is_admin):
            return False, 'Unauthorized: You do not have permission to update this budget.'
        if not letter_no:
            return False, 'Letter No is required.'
        soe_ids = [safe_int(x, 0) for x in data.getlist('upd_soe_id') if safe_int(x, 0)] if hasattr(data, 'getlist') else []
        if not soe_ids:
            return False, 'Please click CREATE to load SOE sanction rows before updating.'
        tot_sanc = 0.0
        for sid in soe_ids:
            val = safe_float(data.get(f'upd_sanc_{sid}'), 0.0, 0.0, 1e12)
            tot_sanc += val
            DB.execute("UPDATE BMS_Budget_Dtl SET SanctionAmount = ? WHERE fk_budgetID = ? AND fk_budgetheadid = ?", [val, bid, sid])
            DB.execute(
                "INSERT INTO BMS_BudgetSanctionUpdate_dtl (fk_budgetID, fk_budgetheadid, Amount, UpdateDate, LetterNo) VALUES (?, ?, ?, GETDATE(), ?)",
                [bid, sid, val, letter_no],
            )
        DB.execute("UPDATE BMS_Budget_Scheme_Dtl SET TotalSanctionAmount = ? WHERE fk_budgetid = ?", [tot_sanc, bid])
        DB.execute("UPDATE BMS_Budget_Mst SET IsSanction = 1, Fk_UpdUserId = ?, Fk_UpdDateId = ? WHERE pk_budgetID = ?",
                   [safe_str(user_id, 15) or 'LU-1', BudgetManagementModel._get_date_id(), bid])
        return True, f'Sanction amounts updated for Budget #{bid} (Total: Rs. {tot_sanc:,.2f}, Letter No: {letter_no}).'

    @staticmethod
    def _stage_level_int(stage):
        return {
            'dept': 1,
            'co': 1,
            'aao': 1,
            'compt_cons': 1,
            'consolidated': 1,
            'sanction': 2,
            'sanction_update': 2,
        }.get((stage or '').strip().lower(), 1)

    @staticmethod
    def get_sal_controlling_offices():
        return DB.fetch_all("""
            SELECT pk_Controllid AS id, Description AS name
            FROM Sal_ControllingOffice_Mst
            WHERE ISNULL(Description, '') <> ''
            ORDER BY pk_Controllid
        """)

    @staticmethod
    def get_budget_tracking_report(fin_id='', btype_id=1, fund_id='', co_id='', ddo_id='', pending_lvl=''):
        where = "WHERE ISNULL(M.fk_budgetcatid, 2) = 2 AND M.fk_budgetType = ? AND SD.fk_anc IS NOT NULL"
        params = [safe_int(btype_id, 1)]
        if fin_id:
            where += " AND M.fk_finid = ?"
            params.append(fin_id)
        if fund_id:
            where += " AND M.fk_fundType = ?"
            params.append(fund_id)
        if ddo_id:
            where += " AND M.fk_ddoID = ?"
            params.append(ddo_id)
        if co_id:
            where += " AND D.fk_Controllid = ?"
            params.append(co_id)
        raw = DB.fetch_all(f"""
            SELECT M.pk_budgetID AS id,
                   ISNULL(M.AutoBudgetCode, '') AS budget_code,
                   ISNULL(CAST(YEAR(FY.date1) AS VARCHAR(4)) + '-' + CAST(YEAR(FY.date2) AS VARCHAR(4)), M.fk_finid) AS fin_year,
                   ISNULL(CO.Description, '-') AS co_name,
                   ISNULL(D.Description, M.fk_ddoID) AS ddo_name,
                   ISNULL(F.fundtype, '') AS fund_type,
                   ISNULL(S.Description, '-') AS sector_name,
                   ISNULL(H.Headcode, '') + CASE WHEN ISNULL(H.HeadDescription, '') <> '' THEN '/' + H.HeadDescription ELSE '' END AS scheme_name,
                   ISNULL(SD.TotalAmount, 0) AS req_amt,
                   ISNULL(M.IsSubmit, 0) AS is_submit,
                   ISNULL(M.IsApprove, 0) AS is_approve,
                   ISNULL(M.IsSanction, 0) AS is_sanction,
                   ISNULL(M.Status, '') AS status_txt,
                   CASE WHEN BC.pk_budgetConsID IS NOT NULL THEN 1 ELSE 0 END AS is_co_cons,
                   ISNULL(BC.IsApproveAAO, 0) AS is_aao,
                   ISNULL(BC.IsApproveComptroller, 0) AS is_compt
            FROM BMS_Budget_Mst M
            INNER JOIN BMS_Budget_Scheme_Dtl SD ON SD.fk_budgetid = M.pk_budgetID
            LEFT JOIN SAL_Financial_Year FY ON M.fk_finid = FY.pk_finid
            LEFT JOIN DDO_Mst D ON M.fk_ddoID = D.pk_ddoid
            LEFT JOIN Sal_ControllingOffice_Mst CO ON D.fk_Controllid = CO.pk_Controllid
            LEFT JOIN fundtype_master F ON M.fk_fundType = F.pk_fundid
            LEFT JOIN BMS_Sector_Mst S ON M.fk_SectorID = S.Pk_SectorId
            LEFT JOIN Acct_HeadCode H ON SD.fk_anc = H.pk_anc
            OUTER APPLY (
                SELECT TOP 1 C.pk_budgetConsID, C.IsApproveAAO, C.IsApproveComptroller
                FROM BMS_BudgetConsolidate_Mst C
                INNER JOIN BMS_BudgetConsolidate_Scheme_Dtl CSD ON CSD.fk_budgetConsID = C.pk_budgetConsID
                WHERE C.fk_finid = M.fk_finid AND C.fk_fundType = M.fk_fundType
                  AND C.fk_budgetType = M.fk_budgetType AND CSD.fk_anc = SD.fk_anc
                  AND (C.fk_controllerid = D.fk_Controllid OR C.fk_controllerid IS NULL)
                ORDER BY C.pk_budgetConsID DESC
            ) BC
            {where}
            ORDER BY CO.Description ASC, D.Description ASC, H.Headcode ASC
        """, params)
        summary = {
            'total': 0, 'draft': 0, 'pend_dept': 0, 'pend_co': 0,
            'pend_aao': 0, 'pend_compt': 0, 'pend_sanc': 0, 'sanctioned': 0, 'rejected': 0,
        }
        out = []
        for r in raw:
            if (r['status_txt'] or '').upper() == 'R':
                lvl_code, lvl_lbl = 'rejected', 'Rejected'
            elif r['is_sanction']:
                lvl_code, lvl_lbl = 'sanctioned', 'Sanctioned'
            elif not r['is_submit']:
                lvl_code, lvl_lbl = 'draft', 'Pending @Department (Draft)'
            elif not r['is_approve']:
                lvl_code, lvl_lbl = 'pend_dept', 'Pending @Department Approval'
            elif not r['is_co_cons']:
                lvl_code, lvl_lbl = 'pend_co', 'Pending @Controlling Officer'
            elif not r['is_aao']:
                lvl_code, lvl_lbl = 'pend_aao', 'Pending @AAO'
            elif not r['is_compt']:
                lvl_code, lvl_lbl = 'pend_compt', 'Pending @Comptroller Cons.'
            else:
                lvl_code, lvl_lbl = 'pend_sanc', 'Pending @Sanction / VC'
            summary['total'] += 1
            summary[lvl_code] += 1
            r['pending_code'] = lvl_code
            r['pending_level'] = lvl_lbl
            if not pending_lvl or pending_lvl == lvl_code:
                out.append(r)
        return out, summary

    @staticmethod
    def get_consolidate_soe_lines(cons_id):
        cid = safe_int(cons_id, 0)
        if not cid:
            return {'rows': [], 'grand_total': 0.0}
        rows = DB.fetch_all("""
            SELECT D.pk_BudgetConsDtlID AS dtl_id, D.fk_budgetheadid AS soe_id,
                   ISNULL(G.[Order], '') AS group_code, ISNULL(G.Description, '') AS group_name,
                   ISNULL(H.BudgetHeadCode, '') AS soe_code, ISNULL(H.Description, '') AS soe_name,
                   ISNULL(D.RequestedAmount, 0) AS amount,
                   ISNULL(NULLIF(D.ApproveReqAmountAAO, 0), ISNULL(D.RequestedAmount, 0)) AS aao_amt,
                   ISNULL(NULLIF(D.ApprovReqAmountComptr, 0), ISNULL(NULLIF(D.ApproveReqAmountAAO, 0), ISNULL(D.RequestedAmount, 0))) AS compt_amt,
                   ISNULL(D.SanctionAmount, 0) AS sanc_amt,
                   '' AS remarks
            FROM BMS_BudgetConsolidate_Dtl D
            INNER JOIN BMS_BudgetHead_Mst H ON D.fk_budgetheadid = H.Pk_BudgetHeadId
            LEFT JOIN BMS_BudgetGroup_Mst G ON H.Fk_budgetgroupid = G.Pk_groupid
            LEFT JOIN BMS_BudgetNature_Mst N ON G.Fk_BudgetNatureID = N.Pk_BudgetNatureId
            WHERE D.fk_budgetConsID = ?
            ORDER BY CASE WHEN ISNULL(N.Pk_BudgetNatureId, 6) = 6 THEN 0 ELSE 1 END, D.pk_BudgetConsDtlID ASC
        """, [cid])
        out, tot = [], 0.0
        for r in rows:
            a = float(r['amount'] or 0.0)
            tot += a
            out.append({
                'dtl_id': r['dtl_id'], 'soe_id': r['soe_id'],
                'group_code': r['group_code'] or '', 'group_name': r['group_name'] or '',
                'soe_code': r['soe_code'] or '', 'soe_name': r['soe_name'] or '',
                'amount': round(a, 2),
                'app_amt': round(float(r['aao_amt'] or 0.0), 2),
                'compt_amt': round(float(r['compt_amt'] or 0.0), 2),
                'sanc_amt': round(float(r['sanc_amt'] or 0.0), 2),
                'remarks': '',
            })
        return {'rows': out, 'grand_total': round(tot, 2)}

    @staticmethod
    def get_consolidate_da_soe_lines(da_id):
        did = safe_int(da_id, 0)
        if not did:
            return {'rows': [], 'grand_total': 0.0}
        rows = DB.fetch_all("""
            SELECT D.fk_budgetheadid AS soe_id,
                   ISNULL(G.[Order], '') AS group_code, ISNULL(G.Description, '') AS group_name,
                   ISNULL(H.BudgetHeadCode, '') AS soe_code, ISNULL(H.Description, '') AS soe_name,
                   SUM(ISNULL(D.Amount, 0)) AS amount,
                   SUM(ISNULL(NULLIF(D.ApproveAmountVC, 0), ISNULL(D.Amount, 0))) AS vc_amt
            FROM BMS_Budget_Dtl_ConsolidateDA D
            INNER JOIN BMS_BudgetHead_Mst H ON D.fk_budgetheadid = H.Pk_BudgetHeadId
            LEFT JOIN BMS_BudgetGroup_Mst G ON H.Fk_budgetgroupid = G.Pk_groupid
            LEFT JOIN BMS_BudgetNature_Mst N ON G.Fk_BudgetNatureID = N.Pk_BudgetNatureId
            WHERE D.fk_budgetIdDA = ?
            GROUP BY D.fk_budgetheadid, G.[Order], G.Description, H.BudgetHeadCode, H.Description, N.Pk_BudgetNatureId
            ORDER BY CASE WHEN ISNULL(N.Pk_BudgetNatureId, 6) = 6 THEN 0 ELSE 1 END, D.fk_budgetheadid ASC
        """, [did])
        out, tot = [], 0.0
        for r in rows:
            a = float(r['amount'] or 0.0)
            tot += a
            out.append({
                'dtl_id': 0, 'soe_id': r['soe_id'],
                'group_code': r['group_code'] or '', 'group_name': r['group_name'] or '',
                'soe_code': r['soe_code'] or '', 'soe_name': r['soe_name'] or '',
                'amount': round(a, 2),
                'app_amt': round(float(r['vc_amt'] or 0.0), 2),
                'sanc_amt': 0.0, 'remarks': '',
            })
        return {'rows': out, 'grand_total': round(tot, 2)}

    @staticmethod
    def get_exp_approval_queues(btype_id, mode, filters, page=1, per_page=10, user_id=None, default_ddo_id='', active_fin_id='', page_u=1):
        # @Consolidated reads directly from BMS_BudgetApproval_Detail + BMS_Budget_Mst_ConsolidateDA per logged-in user (VC / Comptroller / DHRM)
        if mode == 'consolidated':
            uid_s = safe_str(user_id, 25)
            if not uid_s:
                return [], 0, [], 0, []
            base_da = "WHERE A.fk_userId = ? AND C.fk_budgetType = ?"
            da_where, da_params = "", []
            if filters.get('fin_id'):
                da_where += " AND C.fk_finid = ?"
                da_params.append(filters['fin_id'])
            if filters.get('fund_id'):
                da_where += " AND C.fk_fundType = ?"
                da_params.append(filters['fund_id'])
            sel_da = """
                SELECT C.pk_budgetIdDA AS id,
                       C.fk_finid AS fin_id, C.fk_fundType AS fund_id,
                       ISNULL(CAST(YEAR(FY.date1) AS VARCHAR(4)) + '-' + CAST(YEAR(FY.date2) AS VARCHAR(4)), C.fk_finid) AS fin_year,
                       ISNULL(F.fundtype, '') AS fund_type,
                       ISNULL(C.IsSubmit, 0) AS is_submit,
                       ISNULL(C.IsApprovedVC, 0) AS is_approve,
                       2 AS is_cons_rec
                FROM BMS_BudgetApproval_Detail A
                INNER JOIN BMS_Budget_Mst_ConsolidateDA C ON A.fk_budgetIdDA = C.pk_budgetIdDA
                LEFT JOIN SAL_Financial_Year FY ON C.fk_finid = FY.pk_finid
                LEFT JOIN fundtype_master F ON C.fk_fundType = F.pk_fundid
            """
            off_u = max(0, (page_u - 1) * per_page)
            off = max(0, (page - 1) * per_page)
            tot_u = DB.fetch_scalar(
                f"SELECT COUNT(*) FROM BMS_BudgetApproval_Detail A INNER JOIN BMS_Budget_Mst_ConsolidateDA C ON A.fk_budgetIdDA = C.pk_budgetIdDA {base_da} AND A.ApprovedStatus = 'P' {da_where}",
                [uid_s, btype_id] + da_params,
            ) or 0
            unapp = DB.fetch_all(
                f"{sel_da} {base_da} AND A.ApprovedStatus = 'P' {da_where} ORDER BY FY.date1 ASC, C.pk_budgetIdDA ASC OFFSET {off_u} ROWS FETCH NEXT {per_page} ROWS ONLY",
                [uid_s, btype_id] + da_params,
            )
            tot_a = DB.fetch_scalar(
                f"SELECT COUNT(*) FROM BMS_BudgetApproval_Detail A INNER JOIN BMS_Budget_Mst_ConsolidateDA C ON A.fk_budgetIdDA = C.pk_budgetIdDA {base_da} AND A.ApprovedStatus = 'A' {da_where}",
                [uid_s, btype_id] + da_params,
            ) or 0
            app_rows = DB.fetch_all(
                f"{sel_da} {base_da} AND A.ApprovedStatus = 'A' {da_where} ORDER BY FY.date1 ASC, C.pk_budgetIdDA ASC OFFSET {off} ROWS FETCH NEXT {per_page} ROWS ONLY",
                [uid_s, btype_id] + da_params,
            )
            return unapp, int(tot_u), app_rows, int(tot_a), []

        # AAO & Comptroller Cons: Exact live grouped-by (FY, Fund Type, Controlling Office) queues
        if mode in ('aao', 'compt_cons'):
            lvl_type = 'AO' if mode == 'aao' else 'CT'
            allowed_users = [
                r['Fk_UserLevelId'] for r in DB.fetch_all(
                    "SELECT Fk_UserLevelId FROM BMS_BudgetApprovalLevel_Config WHERE Level_Type = ? AND ISNULL(Fk_UserLevelId, '') <> ''",
                    [lvl_type],
                )
            ]
            if not user_id or str(user_id) not in allowed_users:
                return [], 0, [], 0, []
            base_c = "WHERE ISNULL(C.fk_budgetcatid, 2) = 2 AND C.fk_budgetType = ?"
            c_where, c_params = "", []
            if filters.get('fin_id'):
                c_where += " AND C.fk_finid = ?"
                c_params.append(filters['fin_id'])
            if filters.get('fund_id'):
                c_where += " AND C.fk_fundType = ?"
                c_params.append(filters['fund_id'])
            if filters.get('co_id'):
                c_where += " AND C.fk_controllerid = ?"
                c_params.append(filters['co_id'])
            if mode == 'aao':
                p_cond = "AND ISNULL(C.IsSubmit, 0) = 1 AND ISNULL(C.IsApproveAAO, 0) = 0 AND ISNULL(C.Status, '') <> 'R' AND ISNULL(C.ApproverID, '') = ?"
                p_extra = [str(user_id)]
                a_cond = "AND ISNULL(C.IsApproveAAO, 0) = 1"
                a_extra = []
            else:
                p_cond = "AND ISNULL(C.IsApproveAAO, 0) = 1 AND ISNULL(C.IsSubmitAAO, 0) = 1 AND ISNULL(C.IsApproveComptroller, 0) = 0 AND ISNULL(C.Status, '') <> 'R'"
                p_extra = []
                a_cond = "AND ISNULL(C.IsApproveComptroller, 0) = 1"
                a_extra = []

            grp_from = """
                FROM BMS_BudgetConsolidate_Mst C
                INNER JOIN SAL_Financial_Year FY ON C.fk_finid = FY.pk_finid
                INNER JOIN fundtype_master F ON C.fk_fundType = F.pk_fundid
                INNER JOIN Sal_ControllingOffice_Mst CO ON C.fk_controllerid = CO.pk_Controllid
            """
            off_u = max(0, (page_u - 1) * per_page)
            off = max(0, (page - 1) * per_page)

            tot_u = DB.fetch_scalar(
                f"SELECT COUNT(*) FROM (SELECT DISTINCT C.fk_finid, C.fk_fundType, C.fk_controllerid {grp_from} {base_c} {p_cond} {c_where}) T",
                [btype_id] + p_extra + c_params,
            ) or 0
            unapp = DB.fetch_all(f"""
                SELECT MIN(C.pk_budgetConsID) AS id,
                       C.fk_finid AS fin_id, C.fk_fundType AS fund_id, C.fk_controllerid AS co_id,
                       CAST(YEAR(FY.date1) AS VARCHAR(4)) + '-' + CAST(YEAR(FY.date2) AS VARCHAR(4)) AS fin_year,
                       ISNULL(F.fundtype, '') AS fund_type,
                       ISNULL(CO.Description, C.fk_controllerid) AS co_name,
                       COUNT(*) AS scheme_count,
                       1 AS is_cons_group
                {grp_from}
                {base_c} {p_cond} {c_where}
                GROUP BY C.fk_finid, C.fk_fundType, C.fk_controllerid, FY.date1, FY.date2, F.fundtype, F.OrderNo, CO.Description
                ORDER BY FY.date1 ASC, ISNULL(F.OrderNo, 99) ASC, F.fundtype ASC, C.fk_controllerid ASC
                OFFSET {off_u} ROWS FETCH NEXT {per_page} ROWS ONLY
            """, [btype_id] + p_extra + c_params)

            tot_a = DB.fetch_scalar(
                f"SELECT COUNT(*) FROM (SELECT DISTINCT C.fk_finid, C.fk_fundType, C.fk_controllerid {grp_from} {base_c} {a_cond} {c_where}) T",
                [btype_id] + a_extra + c_params,
            ) or 0
            app_ord = "ORDER BY FY.date1 ASC, F.fundtype ASC, C.fk_controllerid ASC" if mode == 'compt_cons' else "ORDER BY FY.date1 DESC, F.fundtype ASC, CO.Description ASC"
            app_rows = DB.fetch_all(f"""
                SELECT MIN(C.pk_budgetConsID) AS id,
                       C.fk_finid AS fin_id, C.fk_fundType AS fund_id, C.fk_controllerid AS co_id,
                       CAST(YEAR(FY.date1) AS VARCHAR(4)) + '-' + CAST(YEAR(FY.date2) AS VARCHAR(4)) AS fin_year,
                       ISNULL(F.fundtype, '') AS fund_type,
                       ISNULL(CO.Description, C.fk_controllerid) AS co_name,
                       COUNT(*) AS scheme_count,
                       1 AS is_cons_group
                {grp_from}
                {base_c} {a_cond} {c_where}
                GROUP BY C.fk_finid, C.fk_fundType, C.fk_controllerid, FY.date1, FY.date2, F.fundtype, CO.Description
                {app_ord}
                OFFSET {off} ROWS FETCH NEXT {per_page} ROWS ONLY
            """, [btype_id] + a_extra + c_params)
            return unapp, int(tot_u), app_rows, int(tot_a), []

        # Exact live architecture for @Department, @Controlling Officer, and Sanction @Department:
        # Driven directly by BMS_BudgetApproval_Detail (ApprovedStatus = 'P' / 'A' / 'R') per logged-in user!
        uid_s = safe_str(user_id, 25)
        if not uid_s:
            return [], 0, [], 0, []

        f_where, f_params = "", []
        if filters.get('fin_id'):
            f_where += " AND M.fk_finid = ?"
            f_params.append(filters['fin_id'])
        if filters.get('fund_id'):
            f_where += " AND M.fk_fundType = ?"
            f_params.append(filters['fund_id'])
        if filters.get('ddo_id'):
            f_where += " AND M.fk_ddoID = ?"
            f_params.append(filters['ddo_id'])

        sel_join_ba = """
            SELECT M.pk_budgetID AS id,
                   A.pkId AS approval_pkid,
                   ISNULL(M.AutoBudgetCode, '') AS budget_code,
                   ISNULL(M.ManualBudgetCode, '') AS manual_code,
                   M.fk_finid AS fin_id, M.fk_ddoID AS ddo_id, M.fk_SectorID AS sector_id, M.fk_fundType AS fund_id,
                   ISNULL(CAST(YEAR(FY.date1) AS VARCHAR(4)) + '-' + CAST(YEAR(FY.date2) AS VARCHAR(4)), M.fk_finid) AS fin_year,
                   ISNULL(D.Description, M.fk_ddoID) AS ddo_name,
                   ISNULL(S.Description, '-') AS sector_name,
                   ISNULL(F.fundtype, '') AS fund_type,
                   SD.fk_anc AS anc_id,
                   ISNULL(H.Headcode, '') + CASE WHEN ISNULL(H.HeadDescription, '') <> '' THEN '/' + H.HeadDescription ELSE '' END AS scheme_name,
                   ISNULL(M.IsSubmit, 0) AS is_submit,
                   ISNULL(M.IsApprove, 0) AS is_approve,
                   ISNULL(M.IsSanction, 0) AS is_sanction,
                   ISNULL(M.Status, '') AS status_txt,
                   CASE WHEN ISNULL(M.IsSubmit, 0) = 1 THEN 'SUBMITTED' ELSE '' END AS remarks
            FROM BMS_BudgetApproval_Detail A
            INNER JOIN BMS_Budget_Mst M ON A.fk_budgetId = M.pk_budgetID
            INNER JOIN BMS_Budget_Scheme_Dtl SD ON SD.fk_budgetid = M.pk_budgetID
            LEFT JOIN SAL_Financial_Year FY ON M.fk_finid = FY.pk_finid
            LEFT JOIN DDO_Mst D ON M.fk_ddoID = D.pk_ddoid
            LEFT JOIN BMS_Sector_Mst S ON M.fk_SectorID = S.Pk_SectorId
            LEFT JOIN fundtype_master F ON M.fk_fundType = F.pk_fundid
            LEFT JOIN Acct_HeadCode H ON SD.fk_anc = H.pk_anc
        """
        sel_distinct_m = """
            SELECT M.pk_budgetID AS id,
                   ISNULL(M.AutoBudgetCode, '') AS budget_code,
                   ISNULL(M.ManualBudgetCode, '') AS manual_code,
                   M.fk_finid AS fin_id, M.fk_ddoID AS ddo_id, M.fk_SectorID AS sector_id, M.fk_fundType AS fund_id,
                   ISNULL(CAST(YEAR(FY.date1) AS VARCHAR(4)) + '-' + CAST(YEAR(FY.date2) AS VARCHAR(4)), M.fk_finid) AS fin_year,
                   ISNULL(D.Description, M.fk_ddoID) AS ddo_name,
                   ISNULL(S.Description, '-') AS sector_name,
                   ISNULL(F.fundtype, '') AS fund_type,
                   SD.fk_anc AS anc_id,
                   ISNULL(H.Headcode, '') + CASE WHEN ISNULL(H.HeadDescription, '') <> '' THEN '/' + H.HeadDescription ELSE '' END AS scheme_name,
                   ISNULL(M.IsSubmit, 0) AS is_submit,
                   ISNULL(M.IsApprove, 0) AS is_approve,
                   ISNULL(M.IsSanction, 0) AS is_sanction,
                   ISNULL(M.Status, '') AS status_txt,
                   CASE WHEN ISNULL(M.IsSubmit, 0) = 1 THEN 'SUBMITTED' ELSE '' END AS remarks
            FROM BMS_Budget_Mst M
            INNER JOIN BMS_Budget_Scheme_Dtl SD ON SD.fk_budgetid = M.pk_budgetID
            LEFT JOIN SAL_Financial_Year FY ON M.fk_finid = FY.pk_finid
            LEFT JOIN DDO_Mst D ON M.fk_ddoID = D.pk_ddoid
            LEFT JOIN BMS_Sector_Mst S ON M.fk_SectorID = S.Pk_SectorId
            LEFT JOIN fundtype_master F ON M.fk_fundType = F.pk_fundid
            LEFT JOIN Acct_HeadCode H ON SD.fk_anc = H.pk_anc
        """
        off_u = max(0, (page_u - 1) * per_page)
        off = max(0, (page - 1) * per_page)

        if mode == 'sanction':
            # Live BMS_SancReqEstimatedExpBudget.aspx:
            # Top Pending = Level 2, ApprovedStatus='P' (39 rows for CO_COBSH, 0 for Admin)
            # Bottom Sanctioned = Level 2, ApprovedStatus='A' & IsSanction=1 (64 rows for CO_COBSH, 1 row MG/EST 2020-2021 for hauadmin)
            pend_where = "WHERE A.fk_userId = ? AND A.[Level] = 2 AND A.ApprovedStatus = 'P' AND ISNULL(M.fk_budgetcatid, 2) = 2 AND M.fk_budgetType = ? AND SD.fk_anc IS NOT NULL"
            sanc_where = "WHERE A.fk_userId = ? AND A.[Level] = 2 AND A.ApprovedStatus = 'A' AND ISNULL(M.IsSanction, 0) = 1 AND ISNULL(M.fk_budgetcatid, 2) = 2 AND M.fk_budgetType = ? AND SD.fk_anc IS NOT NULL"
            rej_where = "WHERE A.fk_userId = ? AND A.[Level] = 2 AND A.ApprovedStatus = 'R' AND ISNULL(M.Status, '') = 'R' AND ISNULL(M.IsSanction, 0) = 0 AND ISNULL(M.fk_budgetcatid, 2) = 2 AND M.fk_budgetType = ? AND SD.fk_anc IS NOT NULL"
            tot_u = DB.fetch_scalar(
                f"SELECT COUNT(*) FROM BMS_BudgetApproval_Detail A INNER JOIN BMS_Budget_Mst M ON A.fk_budgetId = M.pk_budgetID INNER JOIN BMS_Budget_Scheme_Dtl SD ON SD.fk_budgetid = M.pk_budgetID {pend_where} {f_where}",
                [uid_s, btype_id] + f_params,
            ) or 0
            unapproved = DB.fetch_all(
                f"{sel_join_ba} {pend_where} {f_where} ORDER BY M.pk_budgetID DESC, A.pkId ASC OFFSET {off_u} ROWS FETCH NEXT {per_page} ROWS ONLY",
                [uid_s, btype_id] + f_params,
            )
            tot_a = DB.fetch_scalar(
                f"SELECT COUNT(*) FROM BMS_BudgetApproval_Detail A INNER JOIN BMS_Budget_Mst M ON A.fk_budgetId = M.pk_budgetID INNER JOIN BMS_Budget_Scheme_Dtl SD ON SD.fk_budgetid = M.pk_budgetID {sanc_where} {f_where}",
                [uid_s, btype_id] + f_params,
            ) or 0
            approved = DB.fetch_all(
                f"{sel_join_ba} {sanc_where} {f_where} ORDER BY FY.date1 DESC, D.Description ASC, H.Headcode ASC, A.ApprovalDate DESC, A.pkId ASC OFFSET {off} ROWS FETCH NEXT {per_page} ROWS ONLY",
                [uid_s, btype_id] + f_params,
            )
            rejected = DB.fetch_all(
                f"{sel_join_ba} {rej_where} {f_where} ORDER BY M.pk_budgetID DESC, A.pkId ASC OFFSET 0 ROWS FETCH NEXT 200 ROWS ONLY",
                [uid_s, btype_id] + f_params,
            )
            return unapproved, int(tot_u), approved, int(tot_a), rejected

        if mode == 'co':
            # Live BMS_ApprvReqEstimatedExpBudgetCO.aspx:
            # Top Un-Approved = ApprovedStatus='P' (exact across all COs/locations, e.g. 50 for CO_COBSH, 37 for CO_COA, 70 for CO_DR, 81 for CO_DEE)
            # Bottom Approved = Distinct M where IsApprove=1 & DDO=session default DDO & ApprovedStatus='A' (fallback all CO DDOs if selected location has 0 rows)
            pend_where = "WHERE A.fk_userId = ? AND A.ApprovedStatus = 'P' AND ISNULL(M.fk_budgetcatid, 2) = 2 AND M.fk_budgetType = ? AND SD.fk_anc IS NOT NULL"
            ddo_cond = " AND M.fk_ddoID = ?" if (default_ddo_id and not filters.get('ddo_id')) else ""
            ddo_p = [default_ddo_id] if (default_ddo_id and not filters.get('ddo_id')) else []
            app_where = (
                "WHERE ISNULL(M.fk_budgetcatid, 2) = 2 AND M.fk_budgetType = ? AND ISNULL(M.IsApprove, 0) = 1 AND SD.fk_anc IS NOT NULL"
                + ddo_cond
                + " AND EXISTS (SELECT 1 FROM BMS_BudgetApproval_Detail A WHERE A.fk_budgetId = M.pk_budgetID AND A.fk_userId = ? AND A.ApprovedStatus = 'A')"
            )
            rej_where = "WHERE A.fk_userId = ? AND A.ApprovedStatus = 'R' AND ISNULL(M.fk_budgetcatid, 2) = 2 AND M.fk_budgetType = ? AND SD.fk_anc IS NOT NULL"
            tot_u = DB.fetch_scalar(
                f"SELECT COUNT(*) FROM BMS_BudgetApproval_Detail A INNER JOIN BMS_Budget_Mst M ON A.fk_budgetId = M.pk_budgetID INNER JOIN BMS_Budget_Scheme_Dtl SD ON SD.fk_budgetid = M.pk_budgetID {pend_where} {f_where}",
                [uid_s, btype_id] + f_params,
            ) or 0
            unapproved = DB.fetch_all(
                f"{sel_join_ba} {pend_where} {f_where} ORDER BY M.pk_budgetID DESC, A.pkId ASC OFFSET {off_u} ROWS FETCH NEXT {per_page} ROWS ONLY",
                [uid_s, btype_id] + f_params,
            )
            tot_a = DB.fetch_scalar(
                f"SELECT COUNT(*) FROM BMS_Budget_Mst M INNER JOIN BMS_Budget_Scheme_Dtl SD ON SD.fk_budgetid = M.pk_budgetID {app_where} {f_where}",
                [btype_id] + ddo_p + [uid_s] + f_params,
            ) or 0
            if tot_a == 0 and ddo_cond:
                app_where = (
                    "WHERE ISNULL(M.fk_budgetcatid, 2) = 2 AND M.fk_budgetType = ? AND ISNULL(M.IsApprove, 0) = 1 AND SD.fk_anc IS NOT NULL"
                    + " AND EXISTS (SELECT 1 FROM BMS_BudgetApproval_Detail A WHERE A.fk_budgetId = M.pk_budgetID AND A.fk_userId = ? AND A.ApprovedStatus = 'A')"
                )
                ddo_p = []
                tot_a = DB.fetch_scalar(
                    f"SELECT COUNT(*) FROM BMS_Budget_Mst M INNER JOIN BMS_Budget_Scheme_Dtl SD ON SD.fk_budgetid = M.pk_budgetID {app_where} {f_where}",
                    [btype_id, uid_s] + f_params,
                ) or 0
            approved = DB.fetch_all(
                f"{sel_distinct_m} {app_where} {f_where} ORDER BY FY.date1 DESC, H.Headcode ASC, M.pk_budgetID ASC OFFSET {off} ROWS FETCH NEXT {per_page} ROWS ONLY",
                [btype_id] + ddo_p + [uid_s] + f_params,
            )
            rejected = DB.fetch_all(
                f"{sel_join_ba} {rej_where} {f_where} ORDER BY M.pk_budgetID DESC, A.pkId ASC OFFSET 0 ROWS FETCH NEXT 200 ROWS ONLY",
                [uid_s, btype_id] + f_params,
            )
            return unapproved, int(tot_u), approved, int(tot_a), rejected

        # mode == 'dept': Exact live BMS_ApprvReqEstimatedExpBudget.aspx (driven by Acct_ApprovalLevelBudget_Master + BMS_Budget_Approved_Details!)
        # For DDO_COBSH (CB-2649): Un-Approved = 94 (10 pgs), Approved = 227 (23 pgs), Rejected = 21 (3 pgs)
        has_dept_map = DB.fetch_scalar("""
            SELECT COUNT(*) FROM Acct_BudgetApprovalLevel_UserMapping
            WHERE Fk_UserId = ? AND ISNULL(IsActive, 1) = 1
        """, [uid_s]) or 0
        if has_dept_map:
            dept_scope = """
                AND EXISTS (
                    SELECT 1 FROM Acct_ApprovalLevelBudget_Master AM
                    INNER JOIN Acct_BudgetApprovalLevel_UserMapping UM ON UM.Fk_appId = AM.Pk_Id AND ISNULL(UM.IsActive, 1) = 1
                    WHERE UM.Fk_UserId = ? AND AM.Fk_ddoId = M.fk_ddoID AND ISNULL(AM.Fk_sectorId, 1) = ISNULL(M.fk_SectorID, 1)
                )
            """
            scope_p = [uid_s]
        elif default_ddo_id:
            dept_scope = "AND M.fk_ddoID = ?"
            scope_p = [default_ddo_id]
        else:
            return [], 0, [], 0, []

        pend_where = (
            "WHERE ISNULL(M.fk_budgetcatid, 2) = 2 AND M.fk_budgetType = ? AND SD.fk_anc IS NOT NULL "
            "AND ISNULL(M.IsSubmit, 0) = 1 AND ISNULL(M.Status, '') <> 'R' "
            "AND NOT EXISTS (SELECT 1 FROM BMS_Budget_Approved_Details AD WHERE AD.Fk_BudgetId = M.pk_budgetID) "
            + dept_scope
        )
        app_where = (
            "WHERE ISNULL(M.fk_budgetcatid, 2) = 2 AND M.fk_budgetType = ? AND SD.fk_anc IS NOT NULL "
            "AND ISNULL(M.IsApprove, 0) = 1 "
            "AND EXISTS (SELECT 1 FROM BMS_Budget_Approved_Details AD WHERE AD.Fk_BudgetId = M.pk_budgetID) "
            + dept_scope
        )
        rej_where = (
            "WHERE ISNULL(M.fk_budgetcatid, 2) = 2 AND M.fk_budgetType = ? AND SD.fk_anc IS NOT NULL "
            "AND ISNULL(M.Status, '') = 'R' "
            + dept_scope
        )
        tot_u = DB.fetch_scalar(
            f"SELECT COUNT(*) FROM BMS_Budget_Mst M INNER JOIN BMS_Budget_Scheme_Dtl SD ON SD.fk_budgetid = M.pk_budgetID {pend_where} {f_where}",
            [btype_id] + scope_p + f_params,
        ) or 0
        unapproved = DB.fetch_all(
            f"{sel_distinct_m} {pend_where} {f_where} ORDER BY FY.date1 DESC, M.pk_budgetID DESC OFFSET {off_u} ROWS FETCH NEXT {per_page} ROWS ONLY",
            [btype_id] + scope_p + f_params,
        )
        tot_a = DB.fetch_scalar(
            f"SELECT COUNT(*) FROM BMS_Budget_Mst M INNER JOIN BMS_Budget_Scheme_Dtl SD ON SD.fk_budgetid = M.pk_budgetID {app_where} {f_where}",
            [btype_id] + scope_p + f_params,
        ) or 0
        approved = DB.fetch_all(
            f"{sel_distinct_m} {app_where} {f_where} ORDER BY FY.date1 DESC, M.pk_budgetID DESC OFFSET {off} ROWS FETCH NEXT {per_page} ROWS ONLY",
            [btype_id] + scope_p + f_params,
        )
        rejected = DB.fetch_all(
            f"{sel_distinct_m} {rej_where} {f_where} ORDER BY FY.date1 DESC, M.pk_budgetID DESC OFFSET 0 ROWS FETCH NEXT 200 ROWS ONLY",
            [btype_id] + scope_p + f_params,
        )
        return unapproved, int(tot_u), approved, int(tot_a), rejected

    @staticmethod
    def resolve_level1_approver(ddo_id, sector_id=1, anc_id=0, fund_id=''):
        """Resolve exact Level-1 Controlling Officer / Dept Approver userId across all 60+ locations."""
        sec = safe_int(sector_id, 1) or 1
        anc = safe_int(anc_id, 0)
        if ddo_id and anc and fund_id:
            uid = DB.fetch_scalar("""
                SELECT TOP 1 ControllingOfficeUserId FROM BMS_Budget_DDO_Controlling_Mapping
                WHERE fk_ddoid = ? AND ISNULL(fk_sectorid, 1) = ? AND fk_anc = ? AND fk_fundtype = ?
                  AND ISNULL(ControllingOfficeUserId, '') <> ''
            """, [ddo_id, sec, anc, fund_id])
            if uid:
                return uid
            uid = DB.fetch_scalar("""
                SELECT TOP 1 ControllingOfficeUserId FROM BMS_Budget_DDO_Controlling_Mapping
                WHERE fk_ddoid = ? AND fk_anc = ? AND fk_fundtype = ?
                  AND ISNULL(ControllingOfficeUserId, '') <> ''
            """, [ddo_id, anc, fund_id])
            if uid:
                return uid
        if ddo_id:
            uid = DB.fetch_scalar("""
                SELECT TOP 1 ControllingOfficeUserId FROM BMS_Budget_DDO_Controlling_Mapping
                WHERE fk_ddoid = ? AND ISNULL(ControllingOfficeUserId, '') <> ''
                ORDER BY CASE WHEN ISNULL(fk_sectorid, 1) = ? THEN 0 ELSE 1 END
            """, [ddo_id, sec])
            if uid:
                return uid
            uid = DB.fetch_scalar("""
                SELECT TOP 1 U.pk_userId
                FROM BMS_ControllingOffice_ddo_Mapping CM
                INNER JOIN UM_Users_Mst U ON LOWER(LTRIM(RTRIM(CM.Controlling_id))) = LOWER(LTRIM(RTRIM(U.loginname)))
                WHERE CM.fk_ddoid = ?
            """, [ddo_id])
            if uid:
                return uid
            uid = DB.fetch_scalar("""
                SELECT TOP 1 UM.Fk_UserId
                FROM Acct_ApprovalLevelBudget_Master M
                INNER JOIN Acct_BudgetApprovalLevel_UserMapping UM ON UM.Fk_appId = M.Pk_Id AND ISNULL(UM.IsActive, 1) = 1
                WHERE M.Fk_ddoId = ? AND ISNULL(M.Fk_sectorId, 1) IN (?, 1)
                ORDER BY CASE WHEN ISNULL(M.Fk_sectorId, 1) = ? THEN 0 ELSE 1 END, M.LevelOrder ASC
            """, [ddo_id, sec, sec])
            if uid:
                return uid
        return None

    @staticmethod
    def resolve_controller_id_for_user(user_id, default_ddo_id=''):
        """Resolve Sal_ControllingOffice_Mst.pk_Controllid for any Controlling Officer login."""
        uid_s = safe_str(user_id, 25)
        if uid_s:
            cid = DB.fetch_scalar("""
                SELECT TOP 1 fk_controllerid FROM BMS_BudgetConsolidate_Mst
                WHERE Fk_InsUserId = ? AND ISNULL(fk_controllerid, '') <> ''
                ORDER BY pk_budgetConsID DESC
            """, [uid_s])
            if cid:
                return cid
            cid = DB.fetch_scalar("""
                SELECT TOP 1 D.fk_Controllid
                FROM BMS_Budget_DDO_Controlling_Mapping M
                INNER JOIN DDO_Mst D ON M.fk_ddoid = D.pk_ddoid
                WHERE M.ControllingOfficeUserId = ? AND ISNULL(D.fk_Controllid, '') <> ''
            """, [uid_s])
            if cid:
                return cid
        if default_ddo_id:
            cid = DB.fetch_scalar("SELECT fk_Controllid FROM DDO_Mst WHERE pk_ddoid = ?", [default_ddo_id])
            if cid:
                return cid
        return None

    @staticmethod
    def resolve_ddo_sanction_user(ddo_id, sector_id=1, exclude_uid=''):
        """Resolve the final Level-2 DDO sanction receiver (e.g. DDO_COBSH / DDO_COA / DDO_DEE)."""
        sec = safe_int(sector_id, 1) or 1
        uid = DB.fetch_scalar("""
            SELECT TOP 1 UM.Fk_UserId
            FROM Acct_ApprovalLevelBudget_Master M
            INNER JOIN Acct_BudgetApprovalLevel_UserMapping UM ON UM.Fk_appId = M.Pk_Id AND ISNULL(UM.IsActive, 1) = 1
            WHERE M.Fk_ddoId = ? AND ISNULL(M.Fk_sectorId, 1) IN (?, 1) AND UM.Fk_UserId <> ?
            ORDER BY CASE WHEN ISNULL(M.Fk_sectorId, 1) = ? THEN 0 ELSE 1 END, M.LevelOrder ASC
        """, [ddo_id, sec, safe_str(exclude_uid, 25), sec])
        if uid:
            return uid
        return DB.fetch_scalar("""
            SELECT TOP 1 U.pk_userId
            FROM BMS_ControllingOffice_ddo_Mapping CM
            INNER JOIN UM_Users_Mst U ON LOWER(LTRIM(RTRIM(CM.ddo_id))) = LOWER(LTRIM(RTRIM(U.loginname)))
            WHERE CM.fk_ddoid = ? AND U.pk_userId <> ?
        """, [ddo_id, safe_str(exclude_uid, 25)])

    @staticmethod
    def resolve_next_sanction_tier(budget_id, current_user_id):
        """
        Exact live CCS HAU Level-2 Sanction Chain:
          Comptroller (CT) -> AAO (AO) -> Controlling Officer (CO_*) -> DDO (DDO_*)
        Returns (dtl_col, next_user_id, is_final_tier).
        """
        uid_s = safe_str(current_user_id, 25)
        cfg = {
            r['Level_Type']: r['Fk_UserLevelId']
            for r in DB.fetch_all("SELECT Level_Type, Fk_UserLevelId FROM BMS_BudgetApprovalLevel_Config WHERE ISNULL(Fk_UserLevelId, '') <> ''")
        }
        hdr = DB.fetch_one("""
            SELECT M.fk_ddoID, M.fk_SectorID, M.fk_fundType, SD.fk_anc
            FROM BMS_Budget_Mst M
            OUTER APPLY (SELECT TOP 1 fk_anc FROM BMS_Budget_Scheme_Dtl WHERE fk_budgetid = M.pk_budgetID) SD
            WHERE M.pk_budgetID = ?
        """, [safe_int(budget_id, 0)])
        if not hdr:
            return 'SanctionAmount', None, True

        ct_uid = cfg.get('CT', '')
        ao_uid = cfg.get('AO', '')
        co_uid = BudgetManagementModel.resolve_level1_approver(hdr['fk_ddoID'], hdr['fk_SectorID'], hdr['fk_anc'], hdr['fk_fundType']) or ''
        ddo_uid = BudgetManagementModel.resolve_ddo_sanction_user(hdr['fk_ddoID'], hdr['fk_SectorID'], exclude_uid=co_uid) or ''

        if uid_s == ct_uid:
            return 'SanctionAmountComptroller', (ao_uid or co_uid or ddo_uid or None), False
        if uid_s == ao_uid:
            return 'SanctionAmountAAO', (co_uid or ddo_uid or None), False
        if uid_s == co_uid:
            return 'SanctionAmountControllingOffice', (ddo_uid if ddo_uid and ddo_uid != uid_s else None), not bool(ddo_uid and ddo_uid != uid_s)
        return 'SanctionAmountDDO', None, True

    @staticmethod
    def has_pending_co_consolidation(user_id, btype_id=1, default_ddo_id=''):
        ctrl_id = BudgetManagementModel.resolve_controller_id_for_user(user_id, default_ddo_id)
        if not ctrl_id:
            return False
        cnt = DB.fetch_scalar("""
            SELECT COUNT(*) FROM BMS_BudgetConsolidate_Mst
            WHERE ISNULL(fk_budgetcatid, 2) = 2 AND fk_budgetType = ?
              AND fk_controllerid = ? AND ISNULL(IsSubmit, 0) = 1 AND ISNULL(IsApproveAAO, 0) = 0
        """, [safe_int(btype_id, 1), ctrl_id]) or 0
        return int(cnt) > 0

    @staticmethod
    def get_draft_report_data(kind, fin_id, fund_id, anc_id, user_id, default_ddo_id='', btype_id=1):
        """Fetch live-equivalent draft report data for CO Consolidated / Department SOE Wise Draft Reports."""
        ctrl_id = BudgetManagementModel.resolve_controller_id_for_user(user_id, default_ddo_id)
        fy_txt = DB.fetch_scalar(
            "SELECT CAST(YEAR(date1) AS VARCHAR(4)) + '-' + CAST(YEAR(date2) AS VARCHAR(4)) FROM SAL_Financial_Year WHERE pk_finid = ?",
            [fin_id],
        ) or fin_id
        fund_txt = DB.fetch_scalar("SELECT fundtype FROM fundtype_master WHERE pk_fundid = ?", [fund_id]) or fund_id
        sc_row = DB.fetch_one("SELECT Headcode, HeadDescription FROM Acct_HeadCode WHERE pk_anc = ?", [safe_int(anc_id, 0)]) if safe_int(anc_id, 0) else None
        sc_txt = f"{sc_row['Headcode']}/{sc_row['HeadDescription']}" if sc_row else 'All Schemes'
        ctrl_name = DB.fetch_scalar("SELECT Description FROM Sal_ControllingOffice_Mst WHERE pk_Controllid = ?", [ctrl_id]) if ctrl_id else ''

        where = "WHERE ISNULL(M.fk_budgetcatid, 2) = 2 AND M.fk_budgetType = ? AND M.fk_finid = ? AND M.fk_fundType = ?"
        params = [safe_int(btype_id, 1), fin_id, fund_id]
        if safe_int(anc_id, 0):
            where += " AND SD.fk_anc = ?"
            params.append(safe_int(anc_id, 0))
        if ctrl_id:
            where += " AND (D.fk_Controllid = ? OR M.fk_ddoID IN (SELECT fk_ddoid FROM BMS_Budget_DDO_Controlling_Mapping WHERE ControllingOfficeUserId = ?))"
            params.extend([ctrl_id, safe_str(user_id, 25)])
        elif default_ddo_id:
            where += " AND M.fk_ddoID = ?"
            params.append(default_ddo_id)

        if kind == 'dept_soe':
            rows = DB.fetch_all(f"""
                SELECT ISNULL(D.Description, M.fk_ddoID) AS ddo_name,
                       ISNULL(S.Description, '-') AS sector_name,
                       ISNULL(G.[Order], '') AS group_code,
                       ISNULL(G.Description, '') AS group_name,
                       ISNULL(H.BudgetHeadCode, '') AS soe_code,
                       ISNULL(H.Description, '') AS soe_name,
                       SUM(ISNULL(DT.Amount, 0)) AS req_amt,
                       SUM(ISNULL(NULLIF(DT.ApprovReqAmount, 0), ISNULL(DT.Amount, 0))) AS app_amt,
                       SUM(ISNULL(DT.SanctionAmount, 0)) AS sanc_amt
                FROM BMS_Budget_Mst M
                INNER JOIN BMS_Budget_Scheme_Dtl SD ON SD.fk_budgetid = M.pk_budgetID
                INNER JOIN BMS_Budget_Dtl DT ON DT.fk_budgetID = M.pk_budgetID
                INNER JOIN BMS_BudgetHead_Mst H ON DT.fk_budgetheadid = H.Pk_BudgetHeadId
                LEFT JOIN BMS_BudgetGroup_Mst G ON H.Fk_budgetgroupid = G.Pk_groupid
                LEFT JOIN DDO_Mst D ON M.fk_ddoID = D.pk_ddoid
                LEFT JOIN BMS_Sector_Mst S ON M.fk_SectorID = S.Pk_SectorId
                {where}
                GROUP BY D.Description, M.fk_ddoID, S.Description, G.[Order], G.Description, H.BudgetHeadCode, H.Description
                HAVING SUM(ISNULL(DT.Amount, 0)) > 0 OR SUM(ISNULL(DT.ApprovReqAmount, 0)) > 0 OR SUM(ISNULL(DT.SanctionAmount, 0)) > 0
                ORDER BY D.Description ASC, S.Description ASC, G.[Order] ASC, H.Description ASC
            """, params)
            return {'fy': fy_txt, 'fund': fund_txt, 'scheme': sc_txt, 'ctrl_name': ctrl_name, 'rows': rows}

        rows = DB.fetch_all(f"""
            SELECT CASE WHEN ISNULL(N.Pk_BudgetNatureId, 6) = 5 THEN 'Capital Expenditure' ELSE 'Revenue Expenditure (Recurring)' END AS nature_name,
                   ISNULL(G.[Order], '') AS group_code,
                   ISNULL(G.Description, '') AS group_name,
                   ISNULL(H.BudgetHeadCode, '') AS soe_code,
                   ISNULL(H.Description, '') AS soe_name,
                   0.0 AS act3, 0.0 AS act2, 0.0 AS act1,
                   SUM(ISNULL(NULLIF(DT.ApprovReqAmount, 0), ISNULL(DT.Amount, 0))) AS req_amt
            FROM BMS_Budget_Mst M
            INNER JOIN BMS_Budget_Scheme_Dtl SD ON SD.fk_budgetid = M.pk_budgetID
            INNER JOIN BMS_Budget_Dtl DT ON DT.fk_budgetID = M.pk_budgetID
            INNER JOIN BMS_BudgetHead_Mst H ON DT.fk_budgetheadid = H.Pk_BudgetHeadId
            LEFT JOIN BMS_BudgetGroup_Mst G ON H.Fk_budgetgroupid = G.Pk_groupid
            LEFT JOIN BMS_BudgetNature_Mst N ON G.Fk_BudgetNatureID = N.Pk_BudgetNatureId
            LEFT JOIN DDO_Mst D ON M.fk_ddoID = D.pk_ddoid
            {where}
            GROUP BY N.Pk_BudgetNatureId, G.[Order], G.Description, H.BudgetHeadCode, H.Description
            ORDER BY CASE WHEN ISNULL(N.Pk_BudgetNatureId, 6) = 6 THEN 0 ELSE 1 END, G.[Order] ASC, H.Description ASC
        """, params)
        return {'fy': fy_txt, 'fund': fund_txt, 'scheme': sc_txt, 'ctrl_name': ctrl_name, 'rows': rows}

    @staticmethod
    def get_aao_pivot_matrix(fin_id, fund_id, co_id, btype_id=1, mode='aao', only_approved=False):
        """
        Exact live 40-column horizontal SOE pivot matrix for @AAO & @Comptroller Consolidated:
        Columns = Sr. No., Department, Sub-Department, Scheme Name, <35 Expense SOEs by Pk_BudgetHeadId ASC>, Total.
        """
        soes = DB.fetch_all("""
            SELECT H.Pk_BudgetHeadId AS id, ISNULL(H.Description, '') AS name
            FROM BMS_BudgetHead_Mst H
            LEFT JOIN BMS_BudgetGroup_Mst G ON H.Fk_budgetgroupid = G.Pk_groupid
            WHERE ISNULL(G.fk_budgetcatid, 2) = 2
            ORDER BY H.Pk_BudgetHeadId ASC
        """)
        if not (fin_id and fund_id and co_id):
            return {'soes': soes, 'rows': [], 'grand_total': 0.0, 'meta': {}}

        fy_txt = DB.fetch_scalar("SELECT CAST(YEAR(date1) AS VARCHAR(4)) + '-' + CAST(YEAR(date2) AS VARCHAR(4)) FROM SAL_Financial_Year WHERE pk_finid = ?", [fin_id]) or fin_id
        fund_txt = DB.fetch_scalar("SELECT fundtype FROM fundtype_master WHERE pk_fundid = ?", [fund_id]) or fund_id
        co_txt = DB.fetch_scalar("SELECT Description FROM Sal_ControllingOffice_Mst WHERE pk_Controllid = ?", [co_id]) or co_id

        # Find all BMS_BudgetConsolidate_Mst rows for this (fin_id, fund_id, co_id)
        if only_approved:
            st_cond = "AND ISNULL(C.IsApproveComptroller, 0) = 1" if mode == 'compt_cons' else "AND ISNULL(C.IsApproveAAO, 0) = 1"
        else:
            st_cond = "AND ISNULL(C.IsApproveAAO, 0) = 1 AND ISNULL(C.IsApproveComptroller, 0) = 0" if mode == 'compt_cons' else "AND ISNULL(C.IsSubmit, 0) = 1 AND ISNULL(C.IsApproveAAO, 0) = 0"
        cons_hdrs = DB.fetch_all(f"""
            SELECT C.pk_budgetConsID AS cid, C.Fk_InsUserId AS ins_uid, CSD.fk_anc AS anc_id,
                   ISNULL(H.Headcode, '') + CASE WHEN ISNULL(H.HeadDescription, '') <> '' THEN ' ' + H.HeadDescription ELSE '' END AS scheme_name
            FROM BMS_BudgetConsolidate_Mst C
            INNER JOIN BMS_BudgetConsolidate_Scheme_Dtl CSD ON CSD.fk_budgetConsID = C.pk_budgetConsID
            LEFT JOIN Acct_HeadCode H ON CSD.fk_anc = H.pk_anc
            WHERE ISNULL(C.fk_budgetcatid, 2) = 2 AND C.fk_budgetType = ?
              AND C.fk_finid = ? AND C.fk_fundType = ? AND C.fk_controllerid = ?
              {st_cond}
            ORDER BY H.Headcode ASC, C.pk_budgetConsID ASC
        """, [safe_int(btype_id, 1), fin_id, fund_id, co_id])
        if not cons_hdrs:
            return {'soes': soes, 'rows': [], 'grand_total': 0.0, 'meta': {'fy': fy_txt, 'fund': fund_txt, 'co': co_txt}}

        anc_ids = sorted({int(c['anc_id']) for c in cons_hdrs if c['anc_id']})
        ins_uids = sorted({str(c['ins_uid']) for c in cons_hdrs if c['ins_uid']})
        cids = [int(c['cid']) for c in cons_hdrs]

        # Pull underlying department-level BMS_Budget_Mst rows (matching D.fk_Controllid OR CO user mapping!)
        out_rows = []
        grand_total = 0.0
        if anc_ids:
            ph_a = ','.join('?' for _ in anc_ids)
            uid_cond = ""
            uid_params = []
            if ins_uids:
                ph_u = ','.join('?' for _ in ins_uids)
                uid_cond = f" OR M.fk_ddoID IN (SELECT fk_ddoid FROM BMS_Budget_DDO_Controlling_Mapping WHERE ControllingOfficeUserId IN ({ph_u}))"
                uid_params = ins_uids
            bud_hdrs = DB.fetch_all(f"""
                SELECT M.pk_budgetID AS bid, ISNULL(D.Description, M.fk_ddoID) AS ddo_name,
                       ISNULL(S.Description, '-') AS sector_name, SD.fk_anc AS anc_id,
                       ISNULL(H.Headcode, '') + CASE WHEN ISNULL(H.HeadDescription, '') <> '' THEN ' ' + H.HeadDescription ELSE '' END AS scheme_name
                FROM BMS_Budget_Mst M
                INNER JOIN BMS_Budget_Scheme_Dtl SD ON SD.fk_budgetid = M.pk_budgetID
                INNER JOIN DDO_Mst D ON M.fk_ddoID = D.pk_ddoid
                LEFT JOIN BMS_Sector_Mst S ON M.fk_SectorID = S.Pk_SectorId
                LEFT JOIN Acct_HeadCode H ON SD.fk_anc = H.pk_anc
                WHERE ISNULL(M.fk_budgetcatid, 2) = 2 AND M.fk_budgetType = ?
                  AND M.fk_finid = ? AND M.fk_fundType = ? AND SD.fk_anc IN ({ph_a})
                  AND ISNULL(M.IsApprove, 0) = 1
                  AND (D.fk_Controllid = ? {uid_cond})
                ORDER BY D.Description ASC, S.Description ASC, H.Headcode ASC, M.pk_budgetID ASC
            """, [safe_int(btype_id, 1), fin_id, fund_id] + anc_ids + [co_id] + uid_params)
            if bud_hdrs:
                bids = [int(b['bid']) for b in bud_hdrs]
                ph_b = ','.join('?' for _ in bids)
                dtl_rows = DB.fetch_all(f"""
                    SELECT fk_budgetID AS bid, fk_budgetheadid AS sid,
                           ISNULL(Amount, 0) AS amt, ISNULL(ApprovReqAmount, 0) AS app_amt,
                           ISNULL(ApproveAmountAAO, 0) AS aao_amt, ISNULL(ApproveAmountComptrCons, 0) AS ct_amt
                    FROM BMS_Budget_Dtl WHERE fk_budgetID IN ({ph_b})
                """, bids)
                val_map = {}
                for d in dtl_rows:
                    if mode == 'compt_cons':
                        v = float(d['ct_amt'] or d['aao_amt'] or d['app_amt'] or d['amt'] or 0)
                    else:
                        v = float(d['aao_amt'] or d['app_amt'] or d['amt'] or 0)
                    val_map[(int(d['bid']), int(d['sid']))] = round(v, 2)
                for b in bud_hdrs:
                    bid_i = int(b['bid'])
                    vals = {}
                    rtot = 0.0
                    for s in soes:
                        v = val_map.get((bid_i, int(s['id'])), 0.0)
                        vals[str(s['id'])] = v
                        rtot += v
                    grand_total += rtot
                    out_rows.append({
                        'row_key': f"b_{bid_i}",
                        'bid': bid_i, 'cid': 0,
                        'ddo_name': b['ddo_name'], 'sector_name': b['sector_name'],
                        'scheme_name': b['scheme_name'], 'vals': vals, 'total': round(rtot, 2),
                    })

        # Fallback: if no underlying BMS_Budget_Mst rows matched, show directly from BMS_BudgetConsolidate_Dtl
        if not out_rows and cids:
            ph_c = ','.join('?' for _ in cids)
            cdtls = DB.fetch_all(f"""
                SELECT fk_budgetConsID AS cid, fk_budgetheadid AS sid,
                       ISNULL(RequestedAmount, 0) AS req_amt,
                       ISNULL(ApproveReqAmountAAO, 0) AS aao_amt,
                       ISNULL(ApprovReqAmountComptr, 0) AS ct_amt
                FROM BMS_BudgetConsolidate_Dtl WHERE fk_budgetConsID IN ({ph_c})
            """, cids)
            cmap = {}
            for d in cdtls:
                v = float(d['ct_amt'] or d['aao_amt'] or d['req_amt'] or 0) if mode == 'compt_cons' else float(d['aao_amt'] or d['req_amt'] or 0)
                cmap[(int(d['cid']), int(d['sid']))] = round(v, 2)
            for c in cons_hdrs:
                cid_i = int(c['cid'])
                vals, rtot = {}, 0.0
                for s in soes:
                    v = cmap.get((cid_i, int(s['id'])), 0.0)
                    vals[str(s['id'])] = v
                    rtot += v
                grand_total += rtot
                out_rows.append({
                    'row_key': f"c_{cid_i}",
                    'bid': 0, 'cid': cid_i,
                    'ddo_name': co_txt, 'sector_name': '-',
                    'scheme_name': c['scheme_name'], 'vals': vals, 'total': round(rtot, 2),
                })

        return {
            'soes': soes,
            'rows': out_rows,
            'grand_total': round(grand_total, 2),
            'meta': {'fy': fy_txt, 'fund': fund_txt, 'co': co_txt, 'fin_id': fin_id, 'fund_id': fund_id, 'co_id': co_id},
        }

    @staticmethod
    def _is_central_budget_officer(user_id):
        uid_s = safe_str(user_id, 25)
        if not uid_s:
            return False
        return bool(DB.fetch_scalar("""
            SELECT TOP 1 1 FROM BMS_BudgetApprovalLevel_Config
            WHERE Level_Type IN ('AO', 'CT', 'VC') AND Fk_UserLevelId = ?
        """, [uid_s]))

    @staticmethod
    def can_user_access_stage(stage, user_id, is_admin=False):
        """OWASP A01: Enforce role-tier authorization for centralized approval stages."""
        if is_admin:
            return True
        uid_s = safe_str(user_id, 25)
        if not uid_s:
            return False
        if stage == 'aao':
            return bool(DB.fetch_scalar("SELECT TOP 1 1 FROM BMS_BudgetApprovalLevel_Config WHERE Level_Type='AO' AND Fk_UserLevelId=?", [uid_s]))
        if stage == 'compt_cons':
            return bool(DB.fetch_scalar("SELECT TOP 1 1 FROM BMS_BudgetApprovalLevel_Config WHERE Level_Type='CT' AND Fk_UserLevelId=?", [uid_s]))
        if stage == 'consolidated':
            if DB.fetch_scalar("SELECT TOP 1 1 FROM BMS_BudgetApprovalLevel_Config WHERE Level_Type IN ('CT','VC') AND Fk_UserLevelId=?", [uid_s]):
                return True
            return bool(DB.fetch_scalar("SELECT TOP 1 1 FROM BMS_BudgetApproval_Detail WHERE fk_budgetIdDA IS NOT NULL AND fk_userId=?", [uid_s]))
        return True

    @staticmethod
    def can_user_access_budget(budget_id, user_id, default_ddo_id='', is_admin=False):
        """OWASP A01 / IDOR Guard: Verify logged-in user belongs to this budget's DDO, CO, or Approval chain."""
        bid = safe_int(budget_id, 0)
        if not bid:
            return False
        if is_admin:
            return True
        uid_s = safe_str(user_id, 25)
        if not uid_s:
            return False
        if BudgetManagementModel._is_central_budget_officer(uid_s):
            return True
        row = DB.fetch_one("SELECT fk_ddoID, fk_SectorID, Fk_InsUserId FROM BMS_Budget_Mst WHERE pk_budgetID = ?", [bid])
        if not row:
            return False
        if default_ddo_id and str(row['fk_ddoID'] or '') == str(default_ddo_id):
            return True
        if str(row['Fk_InsUserId'] or '') == uid_s:
            return True
        if DB.fetch_scalar("SELECT TOP 1 1 FROM BMS_BudgetApproval_Detail WHERE fk_budgetId = ? AND fk_userId = ?", [bid, uid_s]):
            return True
        if DB.fetch_scalar("""
            SELECT TOP 1 1
            FROM Acct_ApprovalLevelBudget_Master AM
            INNER JOIN Acct_BudgetApprovalLevel_UserMapping UM ON UM.Fk_appId = AM.Pk_Id AND ISNULL(UM.IsActive, 1) = 1
            WHERE UM.Fk_UserId = ? AND AM.Fk_ddoId = ? AND ISNULL(AM.Fk_sectorId, 1) = ISNULL(?, 1)
        """, [uid_s, row['fk_ddoID'], row['fk_SectorID']]):
            return True
        if DB.fetch_scalar("SELECT TOP 1 1 FROM BMS_Budget_DDO_Controlling_Mapping WHERE fk_ddoid = ? AND ControllingOfficeUserId = ?", [row['fk_ddoID'], uid_s]):
            return True
        ctrl_id = BudgetManagementModel.resolve_controller_id_for_user(uid_s, default_ddo_id)
        if ctrl_id and DB.fetch_scalar("SELECT TOP 1 1 FROM DDO_Mst WHERE pk_ddoid = ? AND fk_Controllid = ?", [row['fk_ddoID'], ctrl_id]):
            return True
        return False

    @staticmethod
    def can_user_access_consolidated(cons_id, user_id, is_da=False, default_ddo_id='', is_admin=False):
        """OWASP A01 / IDOR Guard for BMS_BudgetConsolidate_Mst and BMS_Budget_Mst_ConsolidateDA."""
        cid = safe_int(cons_id, 0)
        if not cid:
            return False
        if is_admin:
            return True
        uid_s = safe_str(user_id, 25)
        if not uid_s:
            return False
        if BudgetManagementModel._is_central_budget_officer(uid_s):
            return True
        if is_da:
            return bool(DB.fetch_scalar("SELECT TOP 1 1 FROM BMS_BudgetApproval_Detail WHERE fk_budgetIdDA = ? AND fk_userId = ?", [cid, uid_s]))
        row = DB.fetch_one("SELECT Fk_InsUserId, fk_controllerid, ApproverID FROM BMS_BudgetConsolidate_Mst WHERE pk_budgetConsID = ?", [cid])
        if not row:
            return False
        if str(row['Fk_InsUserId'] or '') == uid_s or str(row['ApproverID'] or '') == uid_s:
            return True
        ctrl_id = BudgetManagementModel.resolve_controller_id_for_user(uid_s, default_ddo_id)
        return bool(ctrl_id and str(row['fk_controllerid'] or '') == str(ctrl_id))

    @staticmethod
    def process_exp_approval(data, stage, user_id, btype_id=1, default_ddo_id='', is_admin=False):
        if not BudgetManagementModel.can_user_access_stage(stage, user_id, is_admin=is_admin):
            return False, 'danger', 'Unauthorized: You are not assigned to this approval stage.'
        bid = safe_int(data.get('budget_id') or data.get('pk_id'), 0)
        piv_fin = safe_str(data.get('pivot_fin_id'), 15)
        piv_fund = safe_str(data.get('pivot_fund_id'), 15)
        piv_co = safe_str(data.get('pivot_co_id'), 15)
        if not bid and not (stage in ('aao', 'compt_cons') and piv_fin and piv_fund and piv_co):
            return False, 'warning', 'Please select a budget proposal from the Un-Approved list first.'
        if stage == 'consolidated':
            if not BudgetManagementModel.can_user_access_consolidated(bid, user_id, is_da=True, default_ddo_id=default_ddo_id, is_admin=is_admin):
                return False, 'danger', 'Unauthorized: You do not have access to this consolidated budget.'
        elif stage in ('aao', 'compt_cons'):
            if bid and not BudgetManagementModel.can_user_access_consolidated(bid, user_id, is_da=False, default_ddo_id=default_ddo_id, is_admin=is_admin):
                return False, 'danger', 'Unauthorized: You do not have access to this consolidated budget.'
        elif bid:
            if not BudgetManagementModel.can_user_access_budget(bid, user_id, default_ddo_id=default_ddo_id, is_admin=is_admin):
                return False, 'danger', 'Unauthorized: You do not have access to this budget proposal.'
        st = (safe_str(data.get('action_status'), 10) or 'APPROVE').upper()
        st_code = 'R' if st.startswith('R') else 'A'
        is_sub = 1 if (data.get('is_submit') or st_code == 'R') else 0
        rem = safe_str(data.get('reject_reason') or data.get('remarks'), 250)
        uid = safe_str(user_id, 25) or 'LU-1'
        did = BudgetManagementModel._get_date_id()
        soe_ids = [safe_int(x, 0) for x in data.getlist('exp_soe_id') if safe_int(x, 0)] if hasattr(data, 'getlist') else []
        cfg = {
            r['Level_Type']: r['Fk_UserLevelId']
            for r in DB.fetch_all("SELECT Level_Type, Fk_UserLevelId FROM BMS_BudgetApprovalLevel_Config WHERE ISNULL(Fk_UserLevelId, '') <> ''")
        }

        if stage == 'consolidated':
            for sid in soe_ids:
                val = safe_float(data.get(f'exp_amt_{sid}'), 0.0, 0.0)
                DB.execute("UPDATE BMS_Budget_Dtl_ConsolidateDA SET ApproveAmountVC=? WHERE fk_budgetIdDA=? AND fk_budgetheadid=?", [val, bid, sid])
            if not is_sub:
                return True, 'success', f"University Consolidated Budget #{bid} saved as draft (check SUBMIT to finalize)."
            DB.execute("UPDATE BMS_Budget_Mst_ConsolidateDA SET IsApprovedVC=?, IsSubmitVC=?, Status=?, Reason=? WHERE pk_budgetIdDA=?",
                       [1 if st_code == 'A' else 0, 1 if st_code == 'A' else 0, 'APPROVED' if st_code == 'A' else 'R', rem, bid])
            pend_pk = DB.fetch_scalar("SELECT TOP 1 pkId FROM BMS_BudgetApproval_Detail WHERE fk_budgetIdDA=? AND fk_userId=? AND ApprovedStatus='P' ORDER BY pkId ASC", [bid, uid])
            if pend_pk:
                DB.execute("UPDATE BMS_BudgetApproval_Detail SET ApprovedStatus=?, ApprovedRemark=?, ApprovalDate=GETDATE(), isSubmit=1 WHERE pkId=?", [st_code, rem, pend_pk])
            else:
                DB.execute("INSERT INTO BMS_BudgetApproval_Detail (fk_budgetIdDA, ApprovedStatus, ApprovedRemark, fk_userId, ApprovalDate, isSubmit, [Level]) VALUES (?, ?, ?, ?, GETDATE(), 1, 1)", [bid, st_code, rem, uid])
            # When VC approves consolidated budget, seed Level-2 Sanction pending rows for Comptroller (CT)
            if st_code == 'A' and cfg.get('CT'):
                da_hdr = DB.fetch_one("SELECT fk_finid, fk_fundType, fk_budgetType FROM BMS_Budget_Mst_ConsolidateDA WHERE pk_budgetIdDA=?", [bid])
                if da_hdr:
                    ct_uid = cfg['CT']
                    b_list = DB.fetch_all("""
                        SELECT pk_budgetID FROM BMS_Budget_Mst
                        WHERE ISNULL(fk_budgetcatid, 2) = 2 AND fk_budgetType = ? AND fk_finid = ? AND fk_fundType = ?
                          AND ISNULL(IsApprove, 0) = 1 AND ISNULL(IsSanction, 0) = 0
                    """, [da_hdr['fk_budgetType'], da_hdr['fk_finid'], da_hdr['fk_fundType']])
                    for b in b_list:
                        exists = DB.fetch_scalar("SELECT 1 FROM BMS_BudgetApproval_Detail WHERE fk_budgetId=? AND fk_userId=? AND [Level]=2", [b['pk_budgetID'], ct_uid])
                        if not exists:
                            DB.execute("INSERT INTO BMS_BudgetApproval_Detail (fk_budgetId, ApprovedStatus, fk_userId, isSubmit, [Level]) VALUES (?, 'P', ?, 0, 2)", [b['pk_budgetID'], ct_uid])
            return True, 'success', f"University Consolidated Budget #{bid} {'Approved & Submitted' if st_code == 'A' else 'Rejected'} successfully."

        if stage in ('aao', 'compt_cons'):
            # Support exact live grouped (fin_id, fund_id, co_id) 40-column SOE pivot save!
            piv_keys = [safe_str(x, 30) for x in data.getlist('piv_row_key') if safe_str(x, 30)] if hasattr(data, 'getlist') else []
            piv_soes = [safe_int(x, 0) for x in data.getlist('piv_soe_id') if safe_int(x, 0)] if hasattr(data, 'getlist') else []
            if piv_fin and piv_fund and piv_co:
                cons_ids = [
                    r['pk_budgetConsID'] for r in DB.fetch_all("""
                        SELECT pk_budgetConsID FROM BMS_BudgetConsolidate_Mst
                        WHERE ISNULL(fk_budgetcatid, 2) = 2 AND fk_budgetType = ?
                          AND fk_finid = ? AND fk_fundType = ? AND fk_controllerid = ?
                          AND ISNULL(IsSubmit, 0) = 1
                    """, [btype_id, piv_fin, piv_fund, piv_co])
                ]
                soe_totals = {}
                for rk in piv_keys:
                    is_b = rk.startswith('b_')
                    rec_id = safe_int(rk[2:], 0)
                    if not rec_id:
                        continue
                    for sid in piv_soes:
                        raw_v = data.get(f'piv_{rk}_{sid}')
                        if raw_v is None:
                            continue
                        val = safe_float(raw_v, 0.0, 0.0)
                        soe_totals[sid] = soe_totals.get(sid, 0.0) + val
                        if is_b:
                            if stage == 'aao':
                                DB.execute("UPDATE BMS_Budget_Dtl SET ApproveAmountAAO=? WHERE fk_budgetID=? AND fk_budgetheadid=?", [val, rec_id, sid])
                            else:
                                DB.execute("UPDATE BMS_Budget_Dtl SET ApproveAmountComptrCons=? WHERE fk_budgetID=? AND fk_budgetheadid=?", [val, rec_id, sid])
                        else:
                            if stage == 'aao':
                                DB.execute("UPDATE BMS_BudgetConsolidate_Dtl SET ApproveReqAmountAAO=? WHERE fk_budgetConsID=? AND fk_budgetheadid=?", [val, rec_id, sid])
                            else:
                                DB.execute("UPDATE BMS_BudgetConsolidate_Dtl SET ApprovReqAmountComptr=? WHERE fk_budgetConsID=? AND fk_budgetheadid=?", [val, rec_id, sid])
                if not is_sub:
                    return True, 'success', f"Consolidated SOE amounts saved as draft for {len(cons_ids)} scheme(s) (check SUBMIT to finalize)."
                for cid in cons_ids:
                    if stage == 'aao':
                        DB.execute("UPDATE BMS_BudgetConsolidate_Mst SET IsApproveAAO=?, IsSubmitAAO=?, Status=?, Fk_UpdUserId=?, Fk_UpdDateId=? WHERE pk_budgetConsID=?",
                                   [1 if st_code == 'A' else 0, 1 if st_code == 'A' else 0, st_code, uid, did, cid])
                    else:
                        DB.execute("UPDATE BMS_BudgetConsolidate_Mst SET IsApproveComptroller=?, IsFinalSubmitComptroller=?, Status=?, Fk_UpdUserId=?, Fk_UpdDateId=? WHERE pk_budgetConsID=?",
                                   [1 if st_code == 'A' else 0, 1 if st_code == 'A' else 0, st_code, uid, did, cid])
                    pend_pk = DB.fetch_scalar("SELECT TOP 1 pkId FROM BMS_BudgetApproval_Detail WHERE fk_budgetConsID=? AND fk_userId=? AND ApprovedStatus='P' ORDER BY pkId ASC", [cid, uid])
                    if pend_pk:
                        DB.execute("UPDATE BMS_BudgetApproval_Detail SET ApprovedStatus=?, ApprovedRemark=?, ApprovalDate=GETDATE(), isSubmit=1 WHERE pkId=?", [st_code, rem, pend_pk])
                    else:
                        DB.execute("INSERT INTO BMS_BudgetApproval_Detail (fk_budgetConsID, ApprovedStatus, ApprovedRemark, fk_userId, ApprovalDate, isSubmit) VALUES (?, ?, ?, ?, GETDATE(), 1)", [cid, st_code, rem, uid])
                    if stage == 'aao' and st_code == 'A' and cfg.get('CT'):
                        ct_uid = cfg['CT']
                        exists = DB.fetch_scalar("SELECT 1 FROM BMS_BudgetApproval_Detail WHERE fk_budgetConsID=? AND fk_userId=? AND ApprovedStatus='P'", [cid, ct_uid])
                        if not exists:
                            DB.execute("INSERT INTO BMS_BudgetApproval_Detail (fk_budgetConsID, ApprovedStatus, fk_userId, isSubmit) VALUES (?, 'P', ?, 0)", [cid, ct_uid])
                return True, 'success', f"Approved & forwarded {len(cons_ids)} consolidated budget scheme(s) at {stage.upper()} level."

            for sid in soe_ids:
                val = safe_float(data.get(f'exp_amt_{sid}'), 0.0, 0.0)
                if stage == 'aao':
                    DB.execute("UPDATE BMS_BudgetConsolidate_Dtl SET ApproveReqAmountAAO=? WHERE fk_budgetConsID=? AND fk_budgetheadid=?", [val, bid, sid])
                else:
                    DB.execute("UPDATE BMS_BudgetConsolidate_Dtl SET ApprovReqAmountComptr=? WHERE fk_budgetConsID=? AND fk_budgetheadid=?", [val, bid, sid])
            if not is_sub:
                return True, 'success', f"Consolidated Budget #{bid} amounts saved as draft (check SUBMIT to forward)."
            if stage == 'aao':
                DB.execute("UPDATE BMS_BudgetConsolidate_Mst SET IsApproveAAO=?, IsSubmitAAO=?, Status=?, Fk_UpdUserId=?, Fk_UpdDateId=? WHERE pk_budgetConsID=?",
                           [1 if st_code == 'A' else 0, 1 if st_code == 'A' else 0, st_code, uid, did, bid])
            else:
                DB.execute("UPDATE BMS_BudgetConsolidate_Mst SET IsApproveComptroller=?, IsFinalSubmitComptroller=?, Status=?, Fk_UpdUserId=?, Fk_UpdDateId=? WHERE pk_budgetConsID=?",
                           [1 if st_code == 'A' else 0, 1 if st_code == 'A' else 0, st_code, uid, did, bid])
            pend_pk = DB.fetch_scalar("SELECT TOP 1 pkId FROM BMS_BudgetApproval_Detail WHERE fk_budgetConsID=? AND fk_userId=? AND ApprovedStatus='P' ORDER BY pkId ASC", [bid, uid])
            if pend_pk:
                DB.execute("UPDATE BMS_BudgetApproval_Detail SET ApprovedStatus=?, ApprovedRemark=?, ApprovalDate=GETDATE(), isSubmit=1 WHERE pkId=?", [st_code, rem, pend_pk])
            else:
                DB.execute("INSERT INTO BMS_BudgetApproval_Detail (fk_budgetConsID, ApprovedStatus, ApprovedRemark, fk_userId, ApprovalDate, isSubmit) VALUES (?, ?, ?, ?, GETDATE(), 1)", [bid, st_code, rem, uid])
            if stage == 'aao' and st_code == 'A' and cfg.get('CT'):
                ct_uid = cfg['CT']
                exists = DB.fetch_scalar("SELECT 1 FROM BMS_BudgetApproval_Detail WHERE fk_budgetConsID=? AND fk_userId=? AND ApprovedStatus='P'", [bid, ct_uid])
                if not exists:
                    DB.execute("INSERT INTO BMS_BudgetApproval_Detail (fk_budgetConsID, ApprovedStatus, fk_userId, isSubmit) VALUES (?, 'P', ?, 0)", [bid, ct_uid])
            return True, 'success', f"Consolidated Budget #{bid} {'Approved & Forwarded' if st_code == 'A' else 'Rejected'} at {stage.upper()} level."

        # Regular Dept / CO Level-1 Approval OR Level-2 Sanction
        dtl_sanc_col, next_sanc_uid, is_final_sanc = ('SanctionAmount', None, True)
        if stage == 'sanction':
            dtl_sanc_col, next_sanc_uid, is_final_sanc = BudgetManagementModel.resolve_next_sanction_tier(bid, uid)

        if soe_ids and st_code == 'A':
            tot = 0.0
            tot_ant = 0.0
            for sid in soe_ids:
                val = safe_float(data.get(f'exp_amt_{sid}'), 0.0, 0.0)
                srem = safe_str(data.get(f'exp_rem_{sid}'), 250)
                tot += val
                if btype_id == 3:
                    ant_v = safe_float(data.get(f'exp_ant_{sid}'), val, 0.0)
                    tot_ant += ant_v
                    if stage == 'sanction':
                        DB.execute(f"UPDATE BMS_Budget_Dtl SET {dtl_sanc_col}=?, SanctionAmount=?, SancExpenditureUptoMarch=?, Remarks=? WHERE fk_budgetID=? AND fk_budgetheadid=?",
                                   [val, val, ant_v, srem, bid, sid])
                    else:
                        DB.execute("UPDATE BMS_Budget_Dtl SET ApprovReqAmount=?, AprvExpenditureUptoMarch=?, Remarks=? WHERE fk_budgetID=? AND fk_budgetheadid=?",
                                   [val, ant_v, srem, bid, sid])
                elif stage == 'sanction':
                    DB.execute(f"UPDATE BMS_Budget_Dtl SET {dtl_sanc_col}=?, SanctionAmount=?, Remarks=? WHERE fk_budgetID=? AND fk_budgetheadid=?",
                               [val, val, srem, bid, sid])
                else:
                    DB.execute("UPDATE BMS_Budget_Dtl SET ApprovReqAmount=?, Remarks=? WHERE fk_budgetID=? AND fk_budgetheadid=?",
                               [val, srem, bid, sid])
                if is_sub:
                    dtl_id = DB.fetch_scalar("SELECT TOP 1 pk_BudgetDtlID FROM BMS_Budget_Dtl WHERE fk_budgetID=? AND fk_budgetheadid=?", [bid, sid])
                    if dtl_id:
                        DB.execute(
                            "INSERT INTO BMS_Budget_Approved_Details (Fk_BudgetId, Fk_BudgetDtlid, Amount, Fk_ApproverId, ApprovalLevel, CreatedDate) VALUES (?, ?, ?, ?, ?, GETDATE())",
                            [bid, dtl_id, val, uid, 2 if stage == 'sanction' else 1],
                        )
            if stage == 'sanction':
                if btype_id == 3:
                    DB.execute("UPDATE BMS_Budget_Scheme_Dtl SET TotalSanctionAmount=?, TotalSancExpenditureUptoMarch=? WHERE fk_budgetid=?", [tot, tot_ant, bid])
                else:
                    DB.execute("UPDATE BMS_Budget_Scheme_Dtl SET TotalSanctionAmount=? WHERE fk_budgetid=?", [tot, bid])
            else:
                if btype_id == 3:
                    DB.execute("UPDATE BMS_Budget_Scheme_Dtl SET TotalApprovReqAmount=?, TotalAprvExpenditureUptoMarch=? WHERE fk_budgetid=?", [tot, tot_ant, bid])
                else:
                    DB.execute("UPDATE BMS_Budget_Scheme_Dtl SET TotalApprovReqAmount=? WHERE fk_budgetid=?", [tot, bid])

        if not is_sub and st_code == 'A':
            return True, 'success', f"Budget #{bid} amounts saved as draft (check SUBMIT and click SAVE to finalize)."

        ok, cat, msg = BudgetManagementModel.approve_or_sanction_budget(
            bid, stage, st_code, rem, uid, next_sanc_uid=next_sanc_uid if (stage == 'sanction' and st_code == 'A') else None,
            is_final_sanc=is_final_sanc,
        )
        # When DDO approves at @Department, forward Level-1 Pending ('P') to the Controlling Officer (e.g. CO_COBSH / CO_DR)!
        if ok and stage == 'dept' and st_code == 'A':
            hdr_b = DB.fetch_one("""
                SELECT M.fk_ddoID, M.fk_SectorID, M.fk_fundType, SD.fk_anc
                FROM BMS_Budget_Mst M
                OUTER APPLY (SELECT TOP 1 fk_anc FROM BMS_Budget_Scheme_Dtl WHERE fk_budgetid = M.pk_budgetID) SD
                WHERE M.pk_budgetID = ?
            """, [bid])
            if hdr_b:
                co_uid = BudgetManagementModel.resolve_level1_approver(hdr_b['fk_ddoID'], hdr_b['fk_SectorID'], hdr_b['fk_anc'], hdr_b['fk_fundType'])
                if co_uid and str(co_uid) != uid:
                    exists = DB.fetch_scalar("SELECT 1 FROM BMS_BudgetApproval_Detail WHERE fk_budgetId=? AND fk_userId=? AND ApprovedStatus='P' AND [Level]=1", [bid, str(co_uid)])
                    if not exists:
                        DB.execute("INSERT INTO BMS_BudgetApproval_Detail (fk_budgetId, ApprovedStatus, fk_userId, isSubmit, [Level]) VALUES (?, 'P', ?, 0, 1)", [bid, str(co_uid)])
        return ok, cat, msg

    @staticmethod
    def finalize_consolidated_budget(data, btype_id, user_id, undo=False, stage='co', default_ddo_id=''):
        fin_id = safe_str(data.get('cons_fin_id'), 15)
        fund_id = safe_str(data.get('cons_fund_id'), 15)
        anc_id = safe_int(data.get('cons_anc_id'), 0)
        manual_code = safe_str(data.get('cons_manual_code'), 50)
        uid = safe_str(user_id, 25) or 'LU-1'
        did = BudgetManagementModel._get_date_id()
        cfg = {
            r['Level_Type']: r['Fk_UserLevelId']
            for r in DB.fetch_all("SELECT Level_Type, Fk_UserLevelId FROM BMS_BudgetApprovalLevel_Config WHERE ISNULL(Fk_UserLevelId, '') <> ''")
        }

        # Comptroller Consolidated -> University Consolidated (BMS_Budget_Mst_ConsolidateDA -> VC)
        if stage == 'compt_cons':
            if not (fin_id and fund_id):
                return False, 'Financial Year and Fund Type are required to finalize University Consolidated Budget.'
            cons_rows = DB.fetch_all("""
                SELECT C.pk_budgetConsID, C.fk_controllerid
                FROM BMS_BudgetConsolidate_Mst C
                LEFT JOIN BMS_BudgetConsolidate_Scheme_Dtl CSD ON CSD.fk_budgetConsID = C.pk_budgetConsID
                WHERE ISNULL(C.fk_budgetcatid, 2) = 2 AND C.fk_budgetType = ?
                  AND C.fk_finid = ? AND C.fk_fundType = ? AND ISNULL(C.IsApproveComptroller, 0) = 1
                  AND (? = 0 OR CSD.fk_anc = ?)
            """, [btype_id, fin_id, fund_id, anc_id, anc_id])
            if not cons_rows:
                return False, 'No Comptroller-approved consolidated budgets found for the selected Financial Year & Fund Type.'
            DB.execute("""
                INSERT INTO BMS_Budget_Mst_ConsolidateDA (fk_budgetType, fk_finid, fk_fundType, Status, IsSubmit, IsApprovedComptroller, IsSubmitComptroller)
                VALUES (?, ?, ?, 'P', 1, 1, 1)
            """, [btype_id, fin_id, fund_id])
            da_id = DB.fetch_scalar("SELECT MAX(pk_budgetIdDA) FROM BMS_Budget_Mst_ConsolidateDA WHERE fk_finid=? AND fk_fundType=? AND fk_budgetType=?", [fin_id, fund_id, btype_id])
            if da_id:
                cids = [r['pk_budgetConsID'] for r in cons_rows]
                ph = ','.join('?' for _ in cids)
                dtls = DB.fetch_all(f"""
                    SELECT D.fk_budgetheadid, SUM(ISNULL(NULLIF(D.ApprovReqAmountComptr, 0), ISNULL(NULLIF(D.ApproveReqAmountAAO, 0), ISNULL(D.RequestedAmount, 0)))) AS amt
                    FROM BMS_BudgetConsolidate_Dtl D
                    WHERE D.fk_budgetConsID IN ({ph})
                    GROUP BY D.fk_budgetheadid
                """, cids)
                for d in dtls:
                    DB.execute("INSERT INTO BMS_Budget_Dtl_ConsolidateDA (fk_budgetIdDA, fk_budgetheadid, Amount, ApproveAmountComptroller) VALUES (?, ?, ?, ?)",
                               [da_id, d['fk_budgetheadid'], float(d['amt'] or 0), float(d['amt'] or 0)])
                vc_uid = cfg.get('VC')
                if vc_uid:
                    DB.execute("INSERT INTO BMS_BudgetApproval_Detail (fk_budgetIdDA, ApprovedStatus, fk_userId, isSubmit, [Level]) VALUES (?, 'P', ?, 0, 1)", [da_id, vc_uid])
            return True, f'University Consolidated Budget #{da_id} finalized and forwarded to VC ({len(cons_rows)} Controlling Office consolidation(s)).'

        # Controlling Officer Consolidation -> AAO (BMS_BudgetConsolidate_Mst / Scheme_Dtl / Dtl)
        if not (fin_id and fund_id and anc_id):
            return False, 'Financial Year, Fund Type, and Scheme are required for consolidated action.'
        ctrl_id = BudgetManagementModel.resolve_controller_id_for_user(uid, default_ddo_id)
        ctrl_where = ""
        ctrl_params = []
        if ctrl_id:
            ctrl_where = " AND (D.fk_Controllid = ? OR M.fk_ddoID IN (SELECT fk_ddoid FROM BMS_Budget_DDO_Controlling_Mapping WHERE ControllingOfficeUserId = ?))"
            ctrl_params = [ctrl_id, uid]
        elif default_ddo_id:
            ctrl_where = " AND M.fk_ddoID = ?"
            ctrl_params = [default_ddo_id]

        if undo:
            cons = DB.fetch_one("""
                SELECT TOP 1 C.pk_budgetConsID, ISNULL(C.IsApproveAAO, 0) AS aao_app
                FROM BMS_BudgetConsolidate_Mst C
                INNER JOIN BMS_BudgetConsolidate_Scheme_Dtl CSD ON CSD.fk_budgetConsID = C.pk_budgetConsID
                WHERE ISNULL(C.fk_budgetcatid, 2) = 2 AND C.fk_budgetType = ?
                  AND C.fk_finid = ? AND C.fk_fundType = ? AND CSD.fk_anc = ?
                  AND (? IS NULL OR C.fk_controllerid = ?)
                ORDER BY C.pk_budgetConsID DESC
            """, [btype_id, fin_id, fund_id, anc_id, ctrl_id, ctrl_id])
            if cons and cons['aao_app']:
                return False, 'Cannot Undo Finalize — this consolidated budget has already been approved by AAO.'
            if cons:
                cid = cons['pk_budgetConsID']
                DB.execute("DELETE FROM BMS_BudgetApproval_Detail WHERE fk_budgetConsID = ? AND ApprovedStatus = 'P'", [cid])
                DB.execute("DELETE FROM BMS_BudgetConsolidate_Dtl WHERE fk_budgetConsID = ?", [cid])
                DB.execute("DELETE FROM BMS_BudgetConsolidate_Scheme_Dtl WHERE fk_budgetConsID = ?", [cid])
                DB.execute("DELETE FROM BMS_BudgetConsolidate_Mst WHERE pk_budgetConsID = ?", [cid])
            DB.execute(f"""
                UPDATE M SET M.IsConsSubmit = 0, M.IsFinalize = 0, M.Fk_UpdUserId = ?, M.Fk_UpdDateId = ?
                FROM BMS_Budget_Mst M
                INNER JOIN BMS_Budget_Scheme_Dtl SD ON SD.fk_budgetid = M.pk_budgetID
                LEFT JOIN DDO_Mst D ON M.fk_ddoID = D.pk_ddoid
                WHERE ISNULL(M.fk_budgetcatid, 2) = 2 AND M.fk_budgetType = ?
                  AND M.fk_finid = ? AND M.fk_fundType = ? AND SD.fk_anc = ? {ctrl_where}
            """, [uid, did, btype_id, fin_id, fund_id, anc_id] + ctrl_params)
            return True, 'Undo Finalize Consolidated Budget completed successfully.'

        matching = DB.fetch_all(f"""
            SELECT M.pk_budgetID
            FROM BMS_Budget_Mst M
            INNER JOIN BMS_Budget_Scheme_Dtl SD ON SD.fk_budgetid = M.pk_budgetID
            LEFT JOIN DDO_Mst D ON M.fk_ddoID = D.pk_ddoid
            WHERE ISNULL(M.fk_budgetcatid, 2) = 2 AND M.fk_budgetType = ?
              AND M.fk_finid = ? AND M.fk_fundType = ? AND SD.fk_anc = ?
              AND ISNULL(M.IsApprove, 0) = 1 {ctrl_where}
        """, [btype_id, fin_id, fund_id, anc_id] + ctrl_params)
        if not matching:
            return False, 'No approved Expense budgets found under your Controlling Office for the selected Financial Year, Fund Type, and Scheme.'

        bids = [r['pk_budgetID'] for r in matching]
        ph = ','.join('?' for _ in bids)
        fy_txt = DB.fetch_scalar("SELECT CAST(YEAR(date1) AS VARCHAR(4)) + '-' + CAST(YEAR(date2) AS VARCHAR(4)) FROM SAL_Financial_Year WHERE pk_finid = ?", [fin_id]) or fin_id
        tag = {7: 'ACT', 1: 'EST', 3: 'REV'}.get(btype_id, 'EST')
        auto_code = f"{tag} {fy_txt}"[:25]
        ao_uid = cfg.get('AO', 'CO-3017')

        DB.execute("""
            INSERT INTO BMS_BudgetConsolidate_Mst
                (fk_budgetType, fk_finid, fk_fundType, fk_controllerid, AutoBudgetCode, ManualBudgetCode,
                 CreationDate, IsSubmit, fk_budgetcatid, Fk_InsUserId, Fk_UpdUserId, Fk_InsDateId, Fk_UpdDateId, ApproverID)
            VALUES (?, ?, ?, ?, ?, ?, GETDATE(), 1, 2, ?, ?, ?, ?, ?)
        """, [btype_id, fin_id, fund_id, ctrl_id, auto_code, manual_code, uid, uid, did, did, ao_uid])
        cons_id = DB.fetch_scalar("SELECT MAX(pk_budgetConsID) FROM BMS_BudgetConsolidate_Mst WHERE Fk_InsUserId=? AND fk_finid=? AND fk_fundType=?", [uid, fin_id, fund_id])
        if cons_id:
            soe_agg = DB.fetch_all(f"""
                SELECT fk_budgetheadid,
                       SUM(ISNULL(NULLIF(ApprovReqAmount, 0), ISNULL(Amount, 0))) AS req_amt,
                       SUM(ISNULL(AprvExpenditureUptoMarch, ISNULL(ExpenditureUptoMarch, 0))) AS aprv_m
                FROM BMS_Budget_Dtl
                WHERE fk_budgetID IN ({ph})
                GROUP BY fk_budgetheadid
            """, bids)
            tot_req = sum(float(x['req_amt'] or 0) for x in soe_agg)
            tot_m = sum(float(x['aprv_m'] or 0) for x in soe_agg)
            DB.execute("""
                INSERT INTO BMS_BudgetConsolidate_Scheme_Dtl (fk_budgetConsID, fk_anc, TotalRequestedAmount, TotalAprvExpenditureUptoMarch)
                VALUES (?, ?, ?, ?)
            """, [cons_id, anc_id, tot_req, tot_m if btype_id == 3 else None])
            for x in soe_agg:
                DB.execute("""
                    INSERT INTO BMS_BudgetConsolidate_Dtl (fk_budgetConsID, fk_budgetheadid, RequestedAmount, ApprovReqAmount, AprvExpenditureUptoMarch)
                    VALUES (?, ?, ?, ?, ?)
                """, [cons_id, x['fk_budgetheadid'], float(x['req_amt'] or 0), float(x['req_amt'] or 0), float(x['aprv_m'] or 0) if btype_id == 3 else None])
            if ao_uid:
                DB.execute("INSERT INTO BMS_BudgetApproval_Detail (fk_budgetConsID, ApprovedStatus, fk_userId, isSubmit) VALUES (?, 'P', ?, 0)", [cons_id, ao_uid])

        DB.execute(f"UPDATE BMS_Budget_Mst SET IsConsSubmit = 1, IsFinalize = 1, Fk_UpdUserId = ?, Fk_UpdDateId = ? WHERE pk_budgetID IN ({ph})", [uid, did] + bids)
        return True, f'Consolidated Budget #{cons_id} ({auto_code}) finalized and forwarded to AAO for {len(bids)} approved proposal(s).'

    @staticmethod
    def get_undo_submit_income_budgets(budget_type_id=1):
        return DB.fetch_all("""
            SELECT M.pk_budgetID AS id, ISNULL(M.AutoBudgetCode, '') AS budget_code,
                   ISNULL(CAST(YEAR(FY.date1) AS VARCHAR(4)) + '-' + CAST(YEAR(FY.date2) AS VARCHAR(4)), M.fk_finid) AS fin_year,
                   ISNULL(D.Description, M.fk_ddoID) AS ddo_name,
                   ISNULL(F.fundtype, '') AS fund_type,
                   ISNULL(S.Description, '-') AS sector_name
            FROM BMS_Budget_Mst M
            LEFT JOIN SAL_Financial_Year FY ON M.fk_finid = FY.pk_finid
            LEFT JOIN DDO_Mst D ON M.fk_ddoID = D.pk_ddoid
            LEFT JOIN fundtype_master F ON M.fk_fundType = F.pk_fundid
            LEFT JOIN BMS_Sector_Mst S ON M.fk_SectorID = S.Pk_SectorId
            WHERE M.fk_budgetcatid = 1 AND M.fk_budgetType = ?
              AND ISNULL(M.IsSubmit, 0) = 1 AND ISNULL(M.IsApprove, 0) = 0 AND ISNULL(M.IsSanction, 0) = 0
            ORDER BY M.pk_budgetID ASC
        """, [budget_type_id])

    @staticmethod
    def get_sectors():
        return DB.fetch_all("""
            SELECT Pk_SectorId AS id, ISNULL(SectorCode, '') AS code, Description AS name,
                   ISNULL(SectorAlias, '') AS alias, ISNULL(IsIncome, 0) AS is_income, ISNULL(IsExpenses, 0) AS is_expense,
                   ISNULL(Sorder, 0) AS sorder
            FROM BMS_Sector_Mst ORDER BY Description ASC, SectorCode ASC
        """)

    @staticmethod
    def get_sectors_paginated(page=1, per_page=10):
        offset = max(0, (page - 1) * per_page)
        total = DB.fetch_scalar("SELECT COUNT(*) FROM BMS_Sector_Mst") or 0
        rows = DB.fetch_all(f"""
            SELECT Pk_SectorId AS id, ISNULL(SectorCode, '') AS code, Description AS name,
                   ISNULL(SectorAlias, '') AS alias, ISNULL(IsIncome, 0) AS is_income, ISNULL(IsExpenses, 0) AS is_expense,
                   ISNULL(Sorder, 0) AS sorder
            FROM BMS_Sector_Mst
            ORDER BY Description ASC, SectorCode ASC
            OFFSET {offset} ROWS FETCH NEXT {per_page} ROWS ONLY
        """)
        return rows, int(total)

    @staticmethod
    def get_fund_categories():
        return DB.fetch_all("SELECT Pk_FundCatID AS id, Category AS name, ISNULL(Remaks, '') AS remarks FROM Acct_FundCategory_Mst ORDER BY Pk_FundCatID ASC")

    @staticmethod
    def get_fund_types(include_dash=False, order_by_id=False):
        where = "" if include_dash else "WHERE ISNULL(F.fundtype, '') NOT IN ('', '---')"
        order_sql = "ORDER BY F.pk_fundid ASC" if order_by_id else "ORDER BY F.fundtype ASC"
        return DB.fetch_all(f"""
            SELECT F.pk_fundid AS id, F.fundtype AS name, ISNULL(FC.Category, '') AS category_name,
                   ISNULL(FA.fundingAgencyName, '') AS agency_name, F.fk_fundcatid, F.fk_fundagencyid, F.OrderNo
            FROM fundtype_master F
            LEFT JOIN Acct_FundCategory_Mst FC ON F.fk_fundcatid = FC.Pk_FundCatID
            LEFT JOIN Acct_Funding_Agency_Mst FA ON F.fk_fundagencyid = FA.pk_fundAgencyId
            {where}
            {order_sql}
        """)

    @staticmethod
    def get_funding_agencies():
        return DB.fetch_all("SELECT pk_fundAgencyId AS id, fundingAgencyName AS name FROM Acct_Funding_Agency_Mst ORDER BY fundingAgencyName")

    @staticmethod
    def get_scheme_groups(fund_id=None):
        if fund_id:
            return DB.fetch_all("""
                SELECT G.Pk_SchemeGroupId AS id, G.SchemeGroupName AS name, ISNULL(G.SchemeDescription, '') AS description,
                       ISNULL(F.fundtype, '') AS fund_type, G.fk_fundid
                FROM BMS_SchemeGroup_Mst G LEFT JOIN fundtype_master F ON G.fk_fundid = F.pk_fundid
                WHERE G.fk_fundid = ? ORDER BY G.Pk_SchemeGroupId ASC
            """, [fund_id])
        return DB.fetch_all("""
            SELECT G.Pk_SchemeGroupId AS id, G.SchemeGroupName AS name, ISNULL(G.SchemeDescription, '') AS description,
                   ISNULL(F.fundtype, '') AS fund_type, G.fk_fundid
            FROM BMS_SchemeGroup_Mst G LEFT JOIN fundtype_master F ON G.fk_fundid = F.pk_fundid
            ORDER BY G.Pk_SchemeGroupId ASC
        """)

    @staticmethod
    def get_schemes(fund_id=None, limit=800):
        if fund_id:
            return DB.fetch_all(f"""
                SELECT TOP {int(limit)} pk_anc AS id,
                       ISNULL(Headcode, '') + CASE WHEN ISNULL(HeadDescription, '') <> '' THEN ' - ' + HeadDescription ELSE '' END AS name,
                       Headcode, HeadDescription, fk_fundid
                FROM Acct_HeadCode WHERE fk_fundid = ? AND ISNULL(Active, 1) = 1 ORDER BY Headcode ASC
            """, [fund_id])
        return DB.fetch_all(f"""
            SELECT TOP {int(limit)} pk_anc AS id,
                   ISNULL(Headcode, '') + CASE WHEN ISNULL(HeadDescription, '') <> '' THEN ' - ' + HeadDescription ELSE '' END AS name,
                   Headcode, HeadDescription, fk_fundid
            FROM Acct_HeadCode WHERE ISNULL(Active, 1) = 1 ORDER BY Headcode ASC
        """)

    @staticmethod
    def get_soe_groups():
        return DB.fetch_all("""
            SELECT G.Pk_groupid AS id, G.Description AS name, ISNULL(G.[Order], '') AS code,
                   ISNULL(C.Description, '') AS cat_name, ISNULL(N.Description, '') AS nature_name,
                   ISNULL(R.Description, '') AS rev_name, G.fk_budgetcatid, G.Fk_BudgetNatureID, G.Fk_BudgetRevenueId
            FROM BMS_BudgetGroup_Mst G
            LEFT JOIN BMS_BudgetCategory_Mst C ON G.fk_budgetcatid = C.Pk_BudgetCatID
            LEFT JOIN BMS_BudgetNature_Mst N ON G.Fk_BudgetNatureID = N.Pk_BudgetNatureId
            LEFT JOIN BMS_RevenueNature_Mst R ON G.Fk_BudgetRevenueId = R.Pk_RevID
            ORDER BY G.[Order] ASC, G.Description ASC
        """)

    @staticmethod
    def get_soes():
        return DB.fetch_all("""
            SELECT H.Pk_BudgetHeadId AS id, ISNULL(H.BudgetHeadCode, '') AS code, H.Description AS name,
                   ISNULL(H.ShortDesc, '') AS short_desc, ISNULL(H.SoeAlias, '') AS alias,
                   ISNULL(H.IsNegative, 0) AS is_negative,
                   ISNULL(G.Description, '') AS group_name, H.Fk_budgetgroupid,
                   ISNULL(C.Description, '') AS cat_name, ISNULL(N.Description, '') AS nature_name,
                   ISNULL(R.Description, '') AS rev_name
            FROM BMS_BudgetHead_Mst H
            LEFT JOIN BMS_BudgetGroup_Mst G ON H.Fk_budgetgroupid = G.Pk_groupid
            LEFT JOIN BMS_BudgetCategory_Mst C ON G.fk_budgetcatid = C.Pk_BudgetCatID
            LEFT JOIN BMS_BudgetNature_Mst N ON G.Fk_BudgetNatureID = N.Pk_BudgetNatureId
            LEFT JOIN BMS_RevenueNature_Mst R ON G.Fk_BudgetRevenueId = R.Pk_RevID
            ORDER BY H.Description ASC
        """)

    @staticmethod
    def _get_date_id():
        return DB.fetch_scalar("SELECT TOP 1 dateid FROM date_master ORDER BY dated DESC") or 'CO-2650'

    @staticmethod
    def get_soes_paginated(page=1, per_page=10, group_id='', cat_id='', soe_code='', q=''):
        offset = max(0, (page - 1) * per_page)
        where, params = "WHERE 1=1", []
        if group_id:
            where += " AND H.Fk_budgetgroupid = ?"
            params.append(safe_int(group_id, 0))
        if cat_id:
            where += " AND G.fk_budgetcatid = ?"
            params.append(safe_int(cat_id, 0))
        if soe_code:
            where += " AND ISNULL(H.BudgetHeadCode, '') LIKE ?"
            params.append(f"%{soe_code}%")
        if q:
            where += " AND (H.Description LIKE ? OR ISNULL(H.ShortDesc, '') LIKE ? OR ISNULL(H.SoeAlias, '') LIKE ?)"
            params.extend([f"%{q}%", f"%{q}%", f"%{q}%"])
        total = DB.fetch_scalar(f"""
            SELECT COUNT(*) FROM BMS_BudgetHead_Mst H
            LEFT JOIN BMS_BudgetGroup_Mst G ON H.Fk_budgetgroupid = G.Pk_groupid {where}
        """, params) or 0
        rows = DB.fetch_all(f"""
            SELECT H.Pk_BudgetHeadId AS id, ISNULL(H.BudgetHeadCode, '') AS code, H.Description AS name,
                   ISNULL(H.ShortDesc, '') AS short_desc, ISNULL(H.SoeAlias, '') AS alias,
                   ISNULL(H.IsNegative, 0) AS is_negative,
                   ISNULL(G.Description, '') AS group_name, H.Fk_budgetgroupid,
                   G.fk_budgetcatid, G.Fk_BudgetNatureID, G.Fk_BudgetRevenueId,
                   ISNULL(C.Description, '') AS cat_name, ISNULL(N.Description, '') AS nature_name,
                   ISNULL(R.Description, '') AS rev_name
            FROM BMS_BudgetHead_Mst H
            LEFT JOIN BMS_BudgetGroup_Mst G ON H.Fk_budgetgroupid = G.Pk_groupid
            LEFT JOIN BMS_BudgetCategory_Mst C ON G.fk_budgetcatid = C.Pk_BudgetCatID
            LEFT JOIN BMS_BudgetNature_Mst N ON G.Fk_BudgetNatureID = N.Pk_BudgetNatureId
            LEFT JOIN BMS_RevenueNature_Mst R ON G.Fk_BudgetRevenueId = R.Pk_RevID
            {where}
            ORDER BY H.Description ASC
            OFFSET {offset} ROWS FETCH NEXT {per_page} ROWS ONLY
        """, params)
        return rows, int(total)

    @staticmethod
    def get_mapped_items(map_id, cat_id=2):
        mid = safe_int(map_id, 0)
        if cat_id == 1:
            return DB.fetch_all("""
                SELECT T.fk_anc AS item_id, ISNULL(T.[order], 0) AS ord
                FROM BMS_DDOBudgetHeadMapp_Trn T
                WHERE T.fk_mapid = ? AND T.fk_anc IS NOT NULL
                ORDER BY CASE WHEN ISNULL(T.[order], 0) > 0 THEN 0 ELSE 1 END, T.[order] ASC, T.Pk_mapptrnid ASC
            """, [mid])
        return DB.fetch_all("""
            SELECT T.fk_budgetheadid AS item_id, ISNULL(T.[order], 0) AS ord
            FROM BMS_DDOBudgetHeadMapp_Trn T
            WHERE T.fk_mapid = ? AND T.fk_budgetheadid IS NOT NULL
            ORDER BY CASE WHEN ISNULL(T.[order], 0) > 0 THEN 0 ELSE 1 END, T.[order] ASC, T.Pk_mapptrnid ASC
        """, [mid])

    @staticmethod
    def get_all_schemes_for_mapping():
        return DB.fetch_all("""
            SELECT pk_anc AS id, ISNULL(Headcode, '') AS code, ISNULL(HeadDescription, '') AS description
            FROM Acct_HeadCode
            WHERE ISNULL(Active, 1) = 1
            ORDER BY pk_anc ASC
        """)

    @staticmethod
    def get_budget_types():
        return DB.fetch_all("SELECT Pk_BudgetType AS id, Description AS name FROM BMS_BudgetType ORDER BY Pk_BudgetType")

    @staticmethod
    def get_budget_categories():
        return DB.fetch_all("SELECT Pk_BudgetCatID AS id, Description AS name FROM BMS_BudgetCategory_Mst ORDER BY Pk_BudgetCatID")

    @staticmethod
    def get_budget_natures():
        return DB.fetch_all("SELECT Pk_BudgetNatureId AS id, Description AS name, Fk_BudgetCatId FROM BMS_BudgetNature_Mst ORDER BY Pk_BudgetNatureId")

    @staticmethod
    def get_revenue_natures():
        return DB.fetch_all("SELECT Pk_RevID AS id, Description AS name FROM BMS_RevenueNature_Mst ORDER BY Pk_RevID")

    @staticmethod
    def get_users(q='', limit=1000):
        where, params = "WHERE ISNULL(U.active, 1) = 1", []
        if q:
            like = f"%{q}%"
            where += " AND (U.loginname LIKE ? OR ISNULL(U.name, '') LIKE ? OR ISNULL(E.empname, '') LIKE ? OR ISNULL(E.empcode, '') LIKE ?)"
            params.extend([like, like, like, like])
        return DB.fetch_all(f"""
            SELECT TOP {int(limit)} U.pk_userId AS id,
                   U.loginname AS loginname,
                   U.loginname + CASE WHEN ISNULL(U.name, '') <> '' THEN ' ~ ' + U.name ELSE '' END AS name,
                   ISNULL(E.empname, ISNULL(U.name, '')) AS emp_name
            FROM UM_Users_Mst U
            LEFT JOIN SAL_Employee_Mst E ON U.fk_empId = E.pk_empid
            {where}
            ORDER BY U.loginname
        """, params)

    @staticmethod
    def get_approval_levels_filtered(ddo_id='', sector_id=''):
        where, params = "WHERE 1=1", []
        if ddo_id:
            where += " AND A.Fk_ddoId = ?"
            params.append(ddo_id)
        if sector_id:
            where += " AND A.Fk_sectorId = ?"
            params.append(safe_int(sector_id, 0))
        return DB.fetch_all(f"""
            SELECT A.Pk_Id AS id, A.Fk_ddoId AS ddo_id, A.Fk_sectorId AS sector_id,
                   ISNULL(D.Description, A.Fk_ddoId) AS ddo_name,
                   ISNULL(S.Description, '-') AS sector_name,
                   CAST(ISNULL(A.LevelOrder, 0) AS VARCHAR(10)) + '-' + ISNULL(A.LevelName, '') AS label,
                   A.LevelName, A.LevelOrder
            FROM Acct_ApprovalLevelBudget_Master A
            LEFT JOIN DDO_Mst D ON A.Fk_ddoId = D.pk_ddoid
            LEFT JOIN BMS_Sector_Mst S ON A.Fk_sectorId = S.Pk_SectorId
            {where}
            ORDER BY A.LevelOrder ASC, A.LevelName ASC, A.Pk_Id ASC
        """, params)

    @staticmethod
    def get_controlling_offices():
        return DB.fetch_all("SELECT pk_id AS id, LTRIM(RTRIM(Description)) AS name, ddo_id, Controlling_id, fk_ddoid FROM BMS_ControllingOffice_ddo_Mapping ORDER BY Description")

    # ------------------------------------------------------------------
    # MASTERS CRUD (ALL 19 LIVE BUDGET MASTERS — EXACT LIVE ORDER & EDIT/DELETE)
    # ------------------------------------------------------------------
    @staticmethod
    def save_sector(data):
        pk_id = safe_int(data.get('pk_id'), 0)
        code = safe_str(data.get('code'), 30)
        name = safe_str(data.get('description'), 250)
        alias = safe_str(data.get('alias'), 50)
        is_inc = 1 if data.get('is_income') else 0
        is_exp = 1 if data.get('is_expense', '1') else 0
        sord = safe_int(data.get('sorder'), 0)
        if not name:
            return False, 'Sub-Department description is required.'
        if DB.fetch_scalar("SELECT COUNT(*) FROM BMS_Sector_Mst WHERE LOWER(LTRIM(RTRIM(Description))) = LOWER(?) AND Pk_SectorId <> ?", [name, pk_id]):
            return False, f"Sub-Department '{name}' already exists."
        if pk_id:
            DB.execute("UPDATE BMS_Sector_Mst SET SectorCode=?, Description=?, SectorAlias=?, IsIncome=?, IsExpenses=?, Sorder=? WHERE Pk_SectorId=?",
                       [code, name, alias, is_inc, is_exp, sord, pk_id])
            return True, 'Sub-Department updated successfully.'
        DB.execute("INSERT INTO BMS_Sector_Mst (SectorCode, Description, SectorAlias, IsIncome, IsExpenses, Sorder) VALUES (?, ?, ?, ?, ?, ?)",
                   [code, name, alias, is_inc, is_exp, sord])
        return True, 'Sub-Department saved successfully.'

    @staticmethod
    def delete_sector(pk_id):
        return DB.execute("DELETE FROM BMS_Sector_Mst WHERE Pk_SectorId = ?", [safe_int(pk_id, 0)])

    @staticmethod
    def save_fund_category(data):
        pk_id = safe_int(data.get('pk_id'), 0)
        cat = safe_str(data.get('category'), 200)
        rem = safe_str(data.get('remarks'), 200)
        if not cat:
            return False, 'Fund Category is required.'
        if DB.fetch_scalar("SELECT COUNT(*) FROM Acct_FundCategory_Mst WHERE LOWER(LTRIM(RTRIM(Category))) = LOWER(?) AND Pk_FundCatID <> ?", [cat, pk_id]):
            return False, f"Fund Category '{cat}' already exists."
        if pk_id:
            DB.execute("UPDATE Acct_FundCategory_Mst SET Category=?, Remaks=? WHERE Pk_FundCatID=?", [cat, rem, pk_id])
            return True, 'Fund Category updated successfully.'
        DB.execute("INSERT INTO Acct_FundCategory_Mst (Category, Remaks) VALUES (?, ?)", [cat, rem])
        return True, 'Fund Category saved successfully.'

    @staticmethod
    def delete_fund_category(pk_id):
        return DB.execute("DELETE FROM Acct_FundCategory_Mst WHERE Pk_FundCatID = ?", [safe_int(pk_id, 0)])

    @staticmethod
    def save_fund_type(data):
        pk_id = safe_str(data.get('pk_id'), 15)
        name = safe_str(data.get('fundtype'), 50)
        fcat = safe_int(data.get('fundcat_id'), 0)
        fag = safe_int(data.get('agency_id'), 0)
        ordno = safe_int(data.get('order_no'), 0) or None
        if not (name and fcat and fag):
            return False, 'Fund Category, Funding Agency, and Description are required.'
        if DB.fetch_scalar("SELECT COUNT(*) FROM fundtype_master WHERE LOWER(LTRIM(RTRIM(fundtype))) = LOWER(?) AND pk_fundid <> ?", [name, pk_id or '']):
            return False, f"Fund Type '{name}' already exists."
        if pk_id:
            DB.execute("UPDATE fundtype_master SET fundtype=?, fk_fundcatid=?, fk_fundagencyid=?, OrderNo=? WHERE pk_fundid=?",
                       [name, fcat, fag, ordno, pk_id])
            return True, 'Fund Type updated successfully.'
        new_id = f"FT-{datetime.now().strftime('%H%M%S')}"
        DB.execute("INSERT INTO fundtype_master (pk_fundid, fundtype, fk_fundcatid, fk_fundagencyid, OrderNo) VALUES (?, ?, ?, ?, ?)",
                   [new_id, name, fcat, fag, ordno])
        return True, 'Fund Type saved successfully.'

    @staticmethod
    def delete_fund_type(pk_id):
        return DB.execute("DELETE FROM fundtype_master WHERE pk_fundid = ?", [safe_str(pk_id, 15)])

    @staticmethod
    def save_scheme_group(data):
        pk_id = safe_int(data.get('pk_id'), 0)
        name = safe_str(data.get('name'), 120)
        desc = safe_str(data.get('description'), 250)
        fid = safe_str(data.get('fund_id'), 15) or None
        if not name:
            return False, 'Scheme Group Name is required.'
        if pk_id:
            DB.execute("UPDATE BMS_SchemeGroup_Mst SET SchemeGroupName=?, SchemeDescription=?, fk_fundid=? WHERE Pk_SchemeGroupId=?",
                       [name, desc, fid, pk_id])
            return True, 'Scheme Group updated successfully.'
        DB.execute("INSERT INTO BMS_SchemeGroup_Mst (SchemeGroupName, SchemeDescription, fk_fundid) VALUES (?, ?, ?)", [name, desc, fid])
        return True, 'Scheme Group saved successfully.'

    @staticmethod
    def delete_scheme_group(pk_id):
        return DB.execute("DELETE FROM BMS_SchemeGroup_Mst WHERE Pk_SchemeGroupId = ?", [safe_int(pk_id, 0)])

    @staticmethod
    def get_approval_levels(page=1, per_page=10, ddo_id=''):
        offset = max(0, (page - 1) * per_page)
        where, params = "WHERE 1=1", []
        if ddo_id:
            where += " AND A.Fk_ddoId = ?"
            params.append(ddo_id)
        total = DB.fetch_scalar(f"SELECT COUNT(*) FROM Acct_ApprovalLevelBudget_Master A {where}", params) or 0
        rows = DB.fetch_all(f"""
            SELECT A.Pk_Id AS id, A.Fk_ddoId AS ddo_id, A.Fk_sectorId AS sector_id,
                   ISNULL(D.Description, A.Fk_ddoId) AS ddo_name,
                   ISNULL(S.Description, '-') AS sector_name,
                   A.LevelName, A.LevelOrder, ISNULL(A.IsCommon, 0) AS is_common_bit,
                   CASE WHEN ISNULL(A.IsCommon, 0) = 1 THEN 'Yes' ELSE 'No' END AS is_common
            FROM Acct_ApprovalLevelBudget_Master A
            LEFT JOIN DDO_Mst D ON A.Fk_ddoId = D.pk_ddoid
            LEFT JOIN BMS_Sector_Mst S ON A.Fk_sectorId = S.Pk_SectorId
            {where}
            ORDER BY A.LevelOrder ASC, A.Pk_Id ASC
            OFFSET {offset} ROWS FETCH NEXT {per_page} ROWS ONLY
        """, params)
        return rows, int(total)

    @staticmethod
    def save_approval_level(data, user_id):
        pk_id = safe_int(data.get('pk_id'), 0)
        ddo_id = safe_str(data.get('ddo_id'), 20)
        sec_id = safe_int(data.get('sector_id'), 0) or None
        lname = safe_str(data.get('level_name'), 100)
        lord = safe_int(data.get('level_order'), 1, 1, 50)
        is_c = 1 if data.get('is_common') else 0
        uid = safe_str(user_id, 20)
        if not lname:
            return False, 'Level Name is required.'
        if pk_id:
            DB.execute("""
                UPDATE Acct_ApprovalLevelBudget_Master
                SET Fk_ddoId=?, Fk_sectorId=?, LevelName=?, LevelOrder=?, IsCommon=?, Fk_updUserId=?, ModifyTime=GETDATE()
                WHERE Pk_Id=?
            """, [ddo_id or None, sec_id, lname, lord, is_c, uid, pk_id])
            return True, 'Budget Approval Level updated successfully.'
        DB.execute("""
            INSERT INTO Acct_ApprovalLevelBudget_Master (Fk_ddoId, Fk_sectorId, LevelName, LevelOrder, IsCommon, Fk_insUserId, InsertedTime)
            VALUES (?, ?, ?, ?, ?, ?, GETDATE())
        """, [ddo_id or None, sec_id, lname, lord, is_c, uid])
        return True, 'Budget Approval Level saved successfully.'

    @staticmethod
    def delete_approval_level(pk_id):
        return DB.execute("DELETE FROM Acct_ApprovalLevelBudget_Master WHERE Pk_Id = ?", [safe_int(pk_id, 0)])

    @staticmethod
    def get_approval_emp_mappings(page=1, per_page=10, ddo_id='', user_q=''):
        offset = max(0, (page - 1) * per_page)
        where, params = "WHERE 1=1", []
        if ddo_id:
            where += " AND A.Fk_ddoId = ?"
            params.append(ddo_id)
        if user_q:
            like = f"%{user_q}%"
            where += " AND (ISNULL(U.loginname, '') LIKE ? OR ISNULL(U.name, '') LIKE ? OR ISNULL(E.empname, '') LIKE ?)"
            params.extend([like, like, like])
        total = DB.fetch_scalar(f"""
            SELECT COUNT(*) FROM Acct_BudgetApprovalLevel_UserMapping M
            LEFT JOIN Acct_ApprovalLevelBudget_Master A ON M.Fk_appId = A.Pk_Id
            LEFT JOIN UM_Users_Mst U ON M.Fk_UserId = U.pk_userId
            LEFT JOIN SAL_Employee_Mst E ON U.fk_empId = E.pk_empid
            {where}
        """, params) or 0
        rows = DB.fetch_all(f"""
            SELECT M.Pk_Id AS id, M.Fk_appId AS app_id, M.Fk_UserId AS user_id,
                   A.Fk_ddoId AS ddo_id, A.Fk_sectorId AS sector_id,
                   ISNULL(D.Description, A.Fk_ddoId) AS ddo_name,
                   ISNULL(S.Description, '-') AS sector_name,
                   CAST(ISNULL(A.LevelOrder, 0) AS VARCHAR(10)) + '-' + ISNULL(A.LevelName, '') AS level_label,
                   ISNULL(A.LevelName, '') AS level_name, ISNULL(A.LevelOrder, 0) AS level_order,
                   ISNULL(U.loginname, CAST(M.Fk_UserId AS VARCHAR(20))) AS user_login,
                   ISNULL(E.empname, ISNULL(U.name, '')) AS emp_name,
                   ISNULL(U.name, '') AS user_name,
                   CASE WHEN ISNULL(M.IsActive, 1) = 1 THEN 'Active' ELSE 'Inactive' END AS status_txt
            FROM Acct_BudgetApprovalLevel_UserMapping M
            LEFT JOIN Acct_ApprovalLevelBudget_Master A ON M.Fk_appId = A.Pk_Id
            LEFT JOIN DDO_Mst D ON A.Fk_ddoId = D.pk_ddoid
            LEFT JOIN BMS_Sector_Mst S ON A.Fk_sectorId = S.Pk_SectorId
            LEFT JOIN UM_Users_Mst U ON M.Fk_UserId = U.pk_userId
            LEFT JOIN SAL_Employee_Mst E ON U.fk_empId = E.pk_empid
            {where}
            ORDER BY D.Description ASC, A.LevelOrder ASC, A.LevelName ASC, ISNULL(S.Description, '-') ASC, M.Pk_Id ASC
            OFFSET {offset} ROWS FETCH NEXT {per_page} ROWS ONLY
        """, params)
        return rows, int(total)

    @staticmethod
    def save_approval_emp_mapping(data):
        pk_id = safe_int(data.get('pk_id'), 0)
        app_id = safe_int(data.get('app_id'), 0)
        uid = safe_str(data.get('map_user_id'), 25)
        if not (app_id and uid):
            return False, 'Approval Level and Employee/User are required.'
        if pk_id:
            DB.execute("UPDATE Acct_BudgetApprovalLevel_UserMapping SET Fk_appId=?, Fk_UserId=? WHERE Pk_Id=?", [app_id, uid, pk_id])
            return True, 'Budget Approval Level Employee Mapping updated successfully.'
        DB.execute("INSERT INTO Acct_BudgetApprovalLevel_UserMapping (Fk_appId, Fk_UserId, IsActive) VALUES (?, ?, 1)", [app_id, uid])
        return True, 'Budget Approval Level Employee Mapping saved successfully.'

    @staticmethod
    def delete_approval_emp_mapping(pk_id):
        return DB.execute("DELETE FROM Acct_BudgetApprovalLevel_UserMapping WHERE Pk_Id = ?", [safe_int(pk_id, 0)])

    @staticmethod
    def get_ada_rates():
        return DB.fetch_all("""
            SELECT A.pk_AdaId AS id, A.Ada_Rate AS rate, A.Fk_Finid AS fin_id,
                   ISNULL(CAST(YEAR(FY.date1) AS VARCHAR(4)) + '-' + CAST(YEAR(FY.date2) AS VARCHAR(4)), A.Fk_Finid) AS fin_year
            FROM BMS_AdaRate_Mst A
            LEFT JOIN SAL_Financial_Year FY ON A.Fk_Finid = FY.pk_finid
            ORDER BY FY.date1 ASC, A.pk_AdaId ASC
        """)

    @staticmethod
    def save_ada_rate(data):
        pk_id = safe_int(data.get('pk_id'), 0)
        rate = safe_float(data.get('rate'), 0.0, 0.0, 500.0)
        fin_id = safe_str(data.get('fin_id'), 20)
        if not fin_id:
            return False, 'Financial Year is required.'
        if pk_id:
            DB.execute("UPDATE BMS_AdaRate_Mst SET Ada_Rate=?, Fk_Finid=? WHERE pk_AdaId=?", [rate, fin_id, pk_id])
            return True, 'DA Rate updated successfully.'
        DB.execute("INSERT INTO BMS_AdaRate_Mst (Ada_Rate, Fk_Finid) VALUES (?, ?)", [rate, fin_id])
        return True, 'DA Rate saved successfully.'

    @staticmethod
    def delete_ada_rate(pk_id):
        return DB.execute("DELETE FROM BMS_AdaRate_Mst WHERE pk_AdaId = ?", [safe_int(pk_id, 0)])

    @staticmethod
    def get_approval_process_mappings(page=1, per_page=10, ddo_id='', fund_id=''):
        offset = max(0, (page - 1) * per_page)
        where, params = "WHERE 1=1", []
        if ddo_id:
            where += " AND M.fk_ddoid = ?"
            params.append(ddo_id)
        if fund_id:
            where += " AND M.fk_fundtype = ?"
            params.append(fund_id)
        total = DB.fetch_scalar(f"SELECT COUNT(*) FROM BMS_Budget_DDO_Controlling_Mapping M {where}", params) or 0
        rows = DB.fetch_all(f"""
            SELECT M.pkid AS id, M.fk_ddoid AS ddo_id, M.fk_sectorid AS sector_id,
                   M.fk_fundtype AS fund_id, M.fk_anc AS anc_id,
                   ISNULL(D.Description, M.fk_ddoid) AS ddo_name,
                   ISNULL(S.Description, '-') AS sector_name,
                   ISNULL(F.fundtype, M.fk_fundtype) AS fund_type,
                   ISNULL(H.Headcode, '') + CASE WHEN ISNULL(H.HeadDescription, '') <> '' THEN ' / ' + H.HeadDescription ELSE '' END AS scheme_name,
                   ISNULL(CAST(M.ControllingOfficeId AS VARCHAR(50)), '-') AS controlling_office,
                   ISNULL(U.loginname, CAST(M.ControllingOfficeUserId AS VARCHAR(30))) AS controlling_user
            FROM BMS_Budget_DDO_Controlling_Mapping M
            LEFT JOIN DDO_Mst D ON M.fk_ddoid = D.pk_ddoid
            LEFT JOIN BMS_Sector_Mst S ON M.fk_sectorid = S.Pk_SectorId
            LEFT JOIN fundtype_master F ON M.fk_fundtype = F.pk_fundid
            LEFT JOIN Acct_HeadCode H ON M.fk_anc = H.pk_anc
            LEFT JOIN UM_Users_Mst U ON CAST(M.ControllingOfficeUserId AS VARCHAR(20)) = U.pk_userId
            {where}
            ORDER BY M.pkid ASC
            OFFSET {offset} ROWS FETCH NEXT {per_page} ROWS ONLY
        """, params)
        return rows, int(total)

    @staticmethod
    def save_approval_process_mapping(data):
        pk_id = safe_int(data.get('pk_id'), 0)
        ddo_id = safe_str(data.get('ddo_id'), 20)
        sec_id = safe_int(data.get('sector_id'), 0) or None
        fund_id = safe_str(data.get('fund_id'), 15) or None
        anc_id = safe_int(data.get('anc_id'), 0) or None
        co_id = safe_str(data.get('controlling_ddo_id'), 30) or None
        co_uid = safe_str(data.get('controlling_user_id'), 25) or None
        if not ddo_id:
            return False, 'DDO is required.'
        if pk_id:
            DB.execute("""
                UPDATE BMS_Budget_DDO_Controlling_Mapping
                SET fk_ddoid=?, fk_sectorid=?, fk_anc=?, fk_fundtype=?, ControllingOfficeId=?, ControllingOfficeUserId=?
                WHERE pkid=?
            """, [ddo_id, sec_id, anc_id, fund_id, co_id, co_uid, pk_id])
            return True, 'Approval Process Mapping updated successfully.'
        DB.execute("""
            INSERT INTO BMS_Budget_DDO_Controlling_Mapping (fk_ddoid, fk_sectorid, fk_anc, fk_fundtype, ControllingOfficeId, ControllingOfficeUserId)
            VALUES (?, ?, ?, ?, ?, ?)
        """, [ddo_id, sec_id, anc_id, fund_id, co_id, co_uid])
        return True, 'Approval Process Mapping saved successfully.'

    @staticmethod
    def delete_approval_process_mapping(pk_id):
        return DB.execute("DELETE FROM BMS_Budget_DDO_Controlling_Mapping WHERE pkid = ?", [safe_int(pk_id, 0)])

    @staticmethod
    def get_head_code_master(kind):
        cfg = {
            'major_head': ('Acct_MajorHead_Master', 'pk_mhid', 'MajorHeadCode', 'MajorHeadName'),
            'minor_head': ('Acct_MinorHead_Master', 'pk_mihid', 'MinorHeadCode', 'MinorHeadName'),
            'sub_major_head': ('Acct_SubMajorHead_Master', 'pk_smhid', 'SubMajorHeadCode', 'SubMajorHeadName'),
            'sub_minor_head': ('Acct_SubMinorHead_Master', 'pk_smihid', 'SubMinorHeadCode', 'SubMinorHeadName'),
        }
        if kind == 'govt_head_code':
            return DB.fetch_all("""
                SELECT G.pk_govtcodeid AS id, G.fk_majorheadid, G.fk_minorheadid, G.fk_submajorheadid, G.fk_subminorheadid,
                       ISNULL(MJ.MajorHeadCode, '-') + ' / ' + ISNULL(MJ.MajorHeadName, '-') AS major_head,
                       ISNULL(SMJ.SubMajorHeadCode, '-') + ' / ' + ISNULL(SMJ.SubMajorHeadName, '-') AS sub_major_head,
                       ISNULL(MN.MinorHeadCode, '-') + ' / ' + ISNULL(MN.MinorHeadName, '-') AS minor_head,
                       ISNULL(SMN.SubMinorHeadCode, '-') + ' / ' + ISNULL(SMN.SubMinorHeadName, '-') AS sub_minor_head,
                       ISNULL(G.Remarks, '') AS remarks, ISNULL(G.OrderLevel, 1) AS ord
                FROM Acct_GovtHeadCode_Mst G
                LEFT JOIN Acct_MajorHead_Master MJ ON G.fk_majorheadid = MJ.pk_mhid
                LEFT JOIN Acct_MinorHead_Master MN ON G.fk_minorheadid = MN.pk_mihid
                LEFT JOIN Acct_SubMajorHead_Master SMJ ON G.fk_submajorheadid = SMJ.pk_smhid
                LEFT JOIN Acct_SubMinorHead_Master SMN ON G.fk_subminorheadid = SMN.pk_smihid
                ORDER BY G.pk_govtcodeid ASC
            """)
        tbl, pk, code_c, name_c = cfg[kind]
        return DB.fetch_all(f"SELECT {pk} AS id, ISNULL({code_c}, '') AS code, ISNULL({name_c}, '') AS name FROM {tbl} ORDER BY {pk} ASC")

    @staticmethod
    def save_head_code_master(kind, data):
        cfg = {
            'major_head': ('Acct_MajorHead_Master', 'pk_mhid', 'MajorHeadCode', 'MajorHeadName'),
            'minor_head': ('Acct_MinorHead_Master', 'pk_mihid', 'MinorHeadCode', 'MinorHeadName'),
            'sub_major_head': ('Acct_SubMajorHead_Master', 'pk_smhid', 'SubMajorHeadCode', 'SubMajorHeadName'),
            'sub_minor_head': ('Acct_SubMinorHead_Master', 'pk_smihid', 'SubMinorHeadCode', 'SubMinorHeadName'),
        }
        pk_id = safe_int(data.get('pk_id'), 0)
        if kind == 'govt_head_code':
            vals = [safe_int(data.get('major_id'), 0) or None, safe_int(data.get('minor_id'), 0) or None,
                    safe_int(data.get('sub_major_id'), 0) or None, safe_int(data.get('sub_minor_id'), 0) or None,
                    safe_str(data.get('remarks'), 200), safe_int(data.get('order_level'), 1)]
            if pk_id:
                DB.execute("UPDATE Acct_GovtHeadCode_Mst SET fk_majorheadid=?, fk_minorheadid=?, fk_submajorheadid=?, fk_subminorheadid=?, Remarks=?, OrderLevel=? WHERE pk_govtcodeid=?",
                           vals + [pk_id])
                return True, 'Govt. Head Code updated successfully.'
            DB.execute("INSERT INTO Acct_GovtHeadCode_Mst (fk_majorheadid, fk_minorheadid, fk_submajorheadid, fk_subminorheadid, Remarks, OrderLevel) VALUES (?, ?, ?, ?, ?, ?)", vals)
            return True, 'Govt. Head Code saved successfully.'
        tbl, pk, code_c, name_c = cfg[kind]
        code = safe_str(data.get('code'), 40)
        name = safe_str(data.get('name'), 150)
        if not name:
            return False, 'Head Name is required.'
        if pk_id:
            DB.execute(f"UPDATE {tbl} SET {code_c}=?, {name_c}=? WHERE {pk}=?", [code, name, pk_id])
            return True, 'Head Code updated successfully.'
        DB.execute(f"INSERT INTO {tbl} ({code_c}, {name_c}) VALUES (?, ?)", [code, name])
        return True, 'Head Code saved successfully.'

    @staticmethod
    def delete_head_code_master(kind, pk_id):
        cfg = {
            'major_head': ('Acct_MajorHead_Master', 'pk_mhid'),
            'minor_head': ('Acct_MinorHead_Master', 'pk_mihid'),
            'sub_major_head': ('Acct_SubMajorHead_Master', 'pk_smhid'),
            'sub_minor_head': ('Acct_SubMinorHead_Master', 'pk_smihid'),
            'govt_head_code': ('Acct_GovtHeadCode_Mst', 'pk_govtcodeid'),
        }
        tbl, pk = cfg[kind]
        return DB.execute(f"DELETE FROM {tbl} WHERE {pk} = ?", [safe_int(pk_id, 0)])

    @staticmethod
    def get_scheme_sources(anc_id):
        return DB.fetch_all("""
            SELECT S.pk_HCSourceId AS id, S.fk_fundAgencyId AS agency_id,
                   ISNULL(A.fundingAgencyName, CAST(S.fk_fundAgencyId AS VARCHAR(20))) AS agency_name,
                   ISNULL(S.Percentage, 0) AS pct
            FROM Acct_HeadCodeSource S
            LEFT JOIN Acct_Funding_Agency_Mst A ON S.fk_fundAgencyId = A.pk_fundAgencyId
            WHERE S.fk_anc = ?
            ORDER BY S.pk_HCSourceId ASC
        """, [safe_int(anc_id, 0)])

    @staticmethod
    def get_scheme_start_years():
        db_yrs = [r['y'] for r in DB.fetch_all("SELECT DISTINCT LTRIM(RTRIM(yearStart)) AS y FROM Acct_HeadCode WHERE ISNULL(LTRIM(RTRIM(yearStart)), '') <> '' ORDER BY y DESC")]
        gen_yrs = [f"{y}-{str(y + 1)[-2:]}" for y in range(2028, 1969, -1)]
        seen, out = set(), []
        for y in db_yrs + gen_yrs:
            if y not in seen:
                seen.add(y)
                out.append(y)
        return out

    @staticmethod
    def get_schemes_paginated(page=1, per_page=10, fund_id='', q='', fund_cat_id='', scheme_group_id='', scheme_code='', is_active=''):
        offset = max(0, (page - 1) * per_page)
        where, params = "WHERE 1=1", []
        if fund_id:
            where += " AND H.fk_fundid = ?"
            params.append(fund_id)
        if fund_cat_id:
            where += " AND H.fk_FundCatID = ?"
            params.append(safe_int(fund_cat_id, 0))
        if scheme_group_id:
            where += " AND H.fk_SchemeGroupId = ?"
            params.append(safe_int(scheme_group_id, 0))
        if scheme_code:
            where += " AND H.Headcode LIKE ?"
            params.append(f"%{scheme_code}%")
        if is_active in ('0', '1'):
            where += " AND ISNULL(H.Active, 1) = ?"
            params.append(int(is_active))
        if q:
            where += " AND (H.Headcode LIKE ? OR H.HeadDescription LIKE ?)"
            params.extend([f"%{q}%", f"%{q}%"])
        total = DB.fetch_scalar(f"SELECT COUNT(*) FROM Acct_HeadCode H {where}", params) or 0
        rows = DB.fetch_all(f"""
            SELECT H.pk_anc AS id, ISNULL(H.Headcode, '') AS code, ISNULL(H.HeadDescription, '') AS name,
                   H.fk_govtcodeid,
                   ISNULL(MJ.MajorHeadCode, '-') + ' ' + ISNULL(SMJ.SubMajorHeadCode, '-') + ' ' + ISNULL(MN.MinorHeadCode, '-') + ' ' + ISNULL(SMN.SubMinorHeadCode, '-') AS govt_head,
                   ISNULL(F.fundtype, '') AS fund_type, ISNULL(FC.Category, '') AS fund_cat,
                   ISNULL(SG.SchemeGroupName, '-') AS scheme_group,
                   ISNULL(S.Description, '-') AS sector_name,
                   H.fk_fundid, H.fk_FundCatID, H.fk_SchemeGroupId, H.Fk_SectorId,
                   ISNULL(H.yearStart, '') AS year_start,
                   ISNULL(H.Remarks, '') AS remarks,
                   ISNULL(H.Expiry_Scheme, '') AS expiry_scheme,
                   ISNULL(H.HQDetails, '') AS hq_details,
                   ISNULL(H.IsIncome, 0) AS is_income_bit, ISNULL(H.IsExpenses, 0) AS is_expense_bit, ISNULL(H.Active, 1) AS active_bit,
                   CASE WHEN ISNULL(H.Active, 1) = 1 THEN 'Yes' ELSE 'No' END AS status_txt
            FROM Acct_HeadCode H
            LEFT JOIN Acct_GovtHeadCode_Mst G ON H.fk_govtcodeid = G.pk_govtcodeid
            LEFT JOIN Acct_MajorHead_Master MJ ON G.fk_majorheadid = MJ.pk_mhid
            LEFT JOIN Acct_SubMajorHead_Master SMJ ON G.fk_submajorheadid = SMJ.pk_smhid
            LEFT JOIN Acct_MinorHead_Master MN ON G.fk_minorheadid = MN.pk_mihid
            LEFT JOIN Acct_SubMinorHead_Master SMN ON G.fk_subminorheadid = SMN.pk_smihid
            LEFT JOIN fundtype_master F ON H.fk_fundid = F.pk_fundid
            LEFT JOIN Acct_FundCategory_Mst FC ON H.fk_FundCatID = FC.Pk_FundCatID
            LEFT JOIN BMS_SchemeGroup_Mst SG ON H.fk_SchemeGroupId = SG.Pk_SchemeGroupId
            LEFT JOIN BMS_Sector_Mst S ON H.Fk_SectorId = S.Pk_SectorId
            {where}
            ORDER BY H.Headcode ASC, H.pk_anc ASC
            OFFSET {offset} ROWS FETCH NEXT {per_page} ROWS ONLY
        """, params)
        return rows, int(total)

    @staticmethod
    def save_scheme(data, user_id):
        import json
        pk_id = safe_int(data.get('pk_id'), 0)
        govt_id = safe_int(data.get('govt_head_id'), 0) or None
        code = safe_str(data.get('head_code'), 50)
        desc = safe_str(data.get('head_desc'), 250)
        fund_id = safe_str(data.get('fund_id'), 15) or None
        fcat_id = safe_int(data.get('fund_cat_id'), 0) or None
        sg_id = safe_int(data.get('scheme_group_id'), 0) or None
        sec_id = safe_int(data.get('sector_id'), 0) or None
        yr_start = safe_str(data.get('year_start'), 15)
        expiry = safe_str(data.get('expiry_scheme'), 50)
        hq_det = safe_str(data.get('hq_details'), 250)
        is_inc = 1 if data.get('is_income') else 0
        is_exp = 1 if data.get('is_expense', '1') else 0
        active = 1 if data.get('is_active') else 0
        rem = safe_str(data.get('reject_reason') or data.get('remarks'), 250)
        uid = safe_str(user_id, 20)
        if not (code and desc):
            return False, 'Scheme Code and Scheme Name are required.'

        sources = []
        raw_src = (data.get('funding_sources_json') or '').strip()
        if raw_src:
            try:
                parsed = json.loads(raw_src)
                if isinstance(parsed, list):
                    for s in parsed:
                        aid = safe_int(s.get('agency_id'), 0)
                        pct = safe_float(s.get('pct'), 0.0, 0.0, 100.0)
                        if aid and pct > 0:
                            sources.append((aid, pct))
            except Exception:
                pass
        if sum(p for _, p in sources) > 100.01:
            return False, 'Total Funding Percentage across agencies cannot exceed 100%.'

        if pk_id:
            DB.execute("""
                UPDATE Acct_HeadCode SET fk_govtcodeid=?, Headcode=?, HeadDescription=?, fk_fundid=?, fk_FundCatID=?,
                       fk_SchemeGroupId=?, Fk_SectorId=?, yearStart=?, Expiry_Scheme=?, HQDetails=?,
                       IsIncome=?, IsExpenses=?, Active=?, Remarks=?, fk_updUserid=?, lastupddate=GETDATE()
                WHERE pk_anc=?
            """, [govt_id, code, desc, fund_id, fcat_id, sg_id, sec_id, yr_start, expiry, hq_det, is_inc, is_exp, active, rem, uid, pk_id])
            anc_id = pk_id
            msg = 'Scheme updated successfully.'
        else:
            DB.execute("""
                INSERT INTO Acct_HeadCode (fk_govtcodeid, Headcode, HeadDescription, fk_fundid, fk_FundCatID, fk_SchemeGroupId,
                    Fk_SectorId, yearStart, Expiry_Scheme, HQDetails, IsIncome, IsExpenses, Active, Remarks, fk_insUserid, lastinsdate)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, GETDATE())
            """, [govt_id, code, desc, fund_id, fcat_id, sg_id, sec_id, yr_start, expiry, hq_det, is_inc, is_exp, active, rem, uid])
            anc_id = DB.fetch_scalar("SELECT MAX(pk_anc) FROM Acct_HeadCode WHERE Headcode = ?", [code])
            msg = 'Scheme saved successfully.'

        if anc_id and raw_src != '':
            DB.execute("DELETE FROM Acct_HeadCodeSource WHERE fk_anc = ?", [anc_id])
            for aid, pct in sources:
                DB.execute("INSERT INTO Acct_HeadCodeSource (fk_fundAgencyId, fk_anc, Percentage) VALUES (?, ?, ?)", [aid, anc_id, pct])
        return True, msg

    @staticmethod
    def delete_scheme(pk_id):
        pid = safe_int(pk_id, 0)
        DB.execute("DELETE FROM Acct_HeadCodeSource WHERE fk_anc = ?", [pid])
        return DB.execute("DELETE FROM Acct_HeadCode WHERE pk_anc = ?", [pid])

    @staticmethod
    def get_sources_of_income():
        return DB.fetch_all("SELECT Pk_SoiID AS id, SOI_Description AS name FROM BMS_Source_Of_Income_Mst ORDER BY Pk_SoiID ASC")

    @staticmethod
    def save_source_of_income(data):
        pk_id = safe_int(data.get('pk_id'), 0)
        desc = safe_str(data.get('description'), 150)
        if not desc:
            return False, 'Source of Income description is required.'
        if pk_id:
            DB.execute("UPDATE BMS_Source_Of_Income_Mst SET SOI_Description=? WHERE Pk_SoiID=?", [desc, pk_id])
            return True, 'Source of Income updated.'
        DB.execute("INSERT INTO BMS_Source_Of_Income_Mst (SOI_Description) VALUES (?)", [desc])
        return True, 'Source of Income saved.'

    @staticmethod
    def delete_source_of_income(pk_id):
        return DB.execute("DELETE FROM BMS_Source_Of_Income_Mst WHERE Pk_SoiID = ?", [safe_int(pk_id, 0)])

    @staticmethod
    def save_soe_group(data, user_id, loc_id=''):
        pk_id = safe_int(data.get('pk_id'), 0)
        desc = safe_str(data.get('description'), 200)
        code = safe_str(data.get('group_code') or data.get('order_no'), 50)
        cat_id = safe_int(data.get('cat_id'), 2)
        nat_id = safe_int(data.get('nature_id'), 6 if cat_id == 2 else 7)
        rev_id = (safe_int(data.get('rev_id'), 0) or None) if nat_id == 6 else None
        uid = safe_str(user_id, 15)
        lid = safe_str(loc_id, 15) or None
        if not desc:
            return False, 'SOE Group Name is required.'
        if not code:
            return False, 'SOE Group Code is required.'
        dup = DB.fetch_scalar(
            "SELECT COUNT(*) FROM BMS_BudgetGroup_Mst WHERE LOWER(LTRIM(RTRIM([Order]))) = LOWER(?) AND fk_budgetcatid = ? AND Pk_groupid <> ?",
            [code, cat_id, pk_id],
        ) or 0
        if dup:
            return False, f"SOE Group Code '{code}' already exists for this Budget Category."
        if pk_id:
            DB.execute("""
                UPDATE BMS_BudgetGroup_Mst
                SET Description=?, [Order]=?, fk_budgetcatid=?, Fk_BudgetNatureID=?, Fk_BudgetRevenueId=?, fk_upuserID=?, [upDate]=GETDATE()
                WHERE Pk_groupid=?
            """, [desc, code, cat_id, nat_id, rev_id, uid, pk_id])
            return True, 'SOE Group updated successfully.'
        DB.execute("""
            INSERT INTO BMS_BudgetGroup_Mst
                (Description, [Order], fk_locid, fk_budgetcatid, Fk_BudgetNatureID, Fk_BudgetRevenueId, fk_insuserid, fk_upuserID, EntryDate, InsDate, [upDate])
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, GETDATE(), GETDATE(), GETDATE())
        """, [desc, code, lid, cat_id, nat_id, rev_id, uid, uid])
        return True, 'SOE Group saved successfully.'

    @staticmethod
    def delete_soe_group(pk_id):
        return DB.execute("DELETE FROM BMS_BudgetGroup_Mst WHERE Pk_groupid = ?", [safe_int(pk_id, 0)])

    @staticmethod
    def save_soe(data):
        pk_id = safe_int(data.get('pk_id'), 0)
        code = safe_str(data.get('code'), 30)
        desc = safe_str(data.get('description'), 500)
        gid = safe_int(data.get('group_id'), 0)
        sdesc = safe_str(data.get('short_desc'), 50)
        alias = safe_str(data.get('alias'), 50)
        neg = 1 if data.get('is_negative') else 0
        if not (gid and desc and sdesc and alias):
            return False, 'SOE Group, SOE Description, Short Description, and SOE Alias are required.'
        dup = DB.fetch_scalar(
            "SELECT COUNT(*) FROM BMS_BudgetHead_Mst WHERE ISNULL(BudgetHeadCode, '') = ? AND LOWER(LTRIM(RTRIM(Description))) = LOWER(?) AND Fk_budgetgroupid = ? AND Pk_BudgetHeadId <> ?",
            [code, desc, gid, pk_id],
        ) or 0
        if dup:
            return False, f"SOE '{desc}' already exists under this SOE Group."
        if pk_id:
            DB.execute("UPDATE BMS_BudgetHead_Mst SET BudgetHeadCode=?, Description=?, Fk_budgetgroupid=?, ShortDesc=?, SoeAlias=?, IsNegative=? WHERE Pk_BudgetHeadId=?",
                       [code, desc, gid, sdesc, alias, neg, pk_id])
            return True, 'SOE Master updated successfully.'
        DB.execute("INSERT INTO BMS_BudgetHead_Mst (BudgetHeadCode, Description, Fk_budgetgroupid, ShortDesc, SoeAlias, IsNegative) VALUES (?, ?, ?, ?, ?, ?)",
                   [code, desc, gid, sdesc, alias, neg])
        return True, 'SOE Master saved successfully.'

    @staticmethod
    def delete_soe(pk_id):
        return DB.execute("DELETE FROM BMS_BudgetHead_Mst WHERE Pk_BudgetHeadId = ?", [safe_int(pk_id, 0)])

    @staticmethod
    def get_ddo_soe_mappings(cat_id=2, page=1, per_page=10, fin_id='', ddo_id=''):
        offset = max(0, (page - 1) * per_page)
        where, params = "WHERE ISNULL(M.fk_budgetcatid, 2) = ?", [cat_id]
        if fin_id:
            where += " AND M.fk_finyearid = ?"
            params.append(fin_id)
        if ddo_id:
            where += " AND M.fk_ddoid = ?"
            params.append(ddo_id)
        total = DB.fetch_scalar(f"SELECT COUNT(*) FROM BMS_DDOBudgetHeadMapp_Mst M {where}", params) or 0
        rows = DB.fetch_all(f"""
            SELECT M.Pk_MappId AS id, M.fk_finyearid AS fin_id, M.fk_ddoid AS ddo_id,
                   M.fk_sectorid AS sector_id, M.fk_anc AS anc_id, M.fk_budgetnatureid AS nature_id,
                   H.fk_fundid AS fund_id,
                   ISNULL(D.Description, M.fk_ddoid) AS ddo_name,
                   ISNULL(S.Description, '-') AS sector_name,
                   ISNULL(CAST(YEAR(FY.date1) AS VARCHAR(4)) + '-' + CAST(YEAR(FY.date2) AS VARCHAR(4)), M.fk_finyearid) AS fin_year,
                   ISNULL(C.Description, CASE WHEN ISNULL(M.fk_budgetcatid, 2) = 1 THEN 'Income' ELSE 'Expenditure' END) AS cat_name,
                   ISNULL(H.Headcode, '') + CASE WHEN ISNULL(H.HeadDescription, '') <> '' THEN ' [' + H.HeadDescription + ']' ELSE '' END AS scheme_name,
                   ISNULL(N.Description, '-') AS nature_name,
                   (SELECT COUNT(*) FROM BMS_DDOBudgetHeadMapp_Trn T WHERE T.fk_mapid = M.Pk_MappId) AS soe_count
            FROM BMS_DDOBudgetHeadMapp_Mst M
            LEFT JOIN DDO_Mst D ON M.fk_ddoid = D.pk_ddoid
            LEFT JOIN BMS_Sector_Mst S ON M.fk_sectorid = S.Pk_SectorId
            LEFT JOIN SAL_Financial_Year FY ON M.fk_finyearid = FY.pk_finid
            LEFT JOIN BMS_BudgetCategory_Mst C ON M.fk_budgetcatid = C.Pk_BudgetCatID
            LEFT JOIN Acct_HeadCode H ON M.fk_anc = H.pk_anc
            LEFT JOIN BMS_BudgetNature_Mst N ON M.fk_budgetnatureid = N.Pk_BudgetNatureId
            {where}
            ORDER BY FY.date1 DESC, M.Pk_MappId DESC
            OFFSET {offset} ROWS FETCH NEXT {per_page} ROWS ONLY
        """, params)
        return rows, int(total)

    @staticmethod
    def save_ddo_soe_mapping(data, cat_id, user_id):
        pk_id = safe_int(data.get('pk_id'), 0)
        ddo_id = safe_str(data.get('ddo_id'), 15)
        sec_id = safe_int(data.get('sector_id'), 1) or 1
        fin_id = safe_str(data.get('fin_id'), 15)
        anc_id = None if cat_id == 1 else (safe_int(data.get('anc_id'), 0) or None)
        nat_id = safe_int(data.get('nature_id'), 6 if cat_id == 2 else 7)
        uid = safe_str(user_id, 15) or 'LU-1'
        did = BudgetManagementModel._get_date_id()
        if not (ddo_id and fin_id):
            return False, 'Financial Year and Department are required.'

        # Collect selected child rows + their individual Order values
        if cat_id == 1:
            sel_ids = [safe_int(x, 0) for x in data.getlist('scheme_ids') if safe_int(x, 0)] if hasattr(data, 'getlist') else []
            item_rows = [(sid, safe_int(data.get(f'scheme_order_{sid}'), 0)) for sid in sel_ids]
        else:
            sel_ids = [safe_int(x, 0) for x in data.getlist('soe_ids') if safe_int(x, 0)] if hasattr(data, 'getlist') else []
            item_rows = [(sid, safe_int(data.get(f'soe_order_{sid}'), 0)) for sid in sel_ids]

        if not item_rows:
            lbl = 'Scheme' if cat_id == 1 else 'SOE'
            return False, f'Please select at least one {lbl} before saving.'

        if pk_id:
            DB.execute("UPDATE BMS_DDOBudgetHeadMapp_Mst SET fk_ddoid=?, fk_sectorid=?, fk_finyearid=?, fk_budgetnatureid=?, fk_anc=?, Fk_UpdUserId=?, Fk_UpdDateId=? WHERE Pk_MappId=?",
                       [ddo_id, sec_id, fin_id, nat_id, anc_id, uid, did, pk_id])
            DB.execute("DELETE FROM BMS_DDOBudgetHeadMapp_Trn WHERE fk_mapid = ?", [pk_id])
            for item_id, ord_val in item_rows:
                if cat_id == 1:
                    DB.execute("INSERT INTO BMS_DDOBudgetHeadMapp_Trn (fk_mapid, fk_budgetheadid, [order], fk_anc) VALUES (?, NULL, ?, ?)", [pk_id, ord_val, item_id])
                else:
                    DB.execute("INSERT INTO BMS_DDOBudgetHeadMapp_Trn (fk_mapid, fk_budgetheadid, [order], fk_anc) VALUES (?, ?, ?, ?)", [pk_id, item_id, ord_val, anc_id])
            lbl = 'Scheme(s)' if cat_id == 1 else 'SOE(s)'
            return True, f'Department mapping updated successfully ({len(item_rows)} {lbl} mapped).'

        dup = DB.fetch_scalar(
            "SELECT COUNT(*) FROM BMS_DDOBudgetHeadMapp_Mst WHERE fk_ddoid=? AND fk_finyearid=? AND fk_budgetcatid=? AND fk_sectorid=? AND fk_budgetnatureid=? AND ISNULL(fk_anc,0)=ISNULL(?,0)",
            [ddo_id, fin_id, cat_id, sec_id, nat_id, anc_id],
        ) or 0
        if dup:
            return False, 'Mapping already exists for this Department, Year, Sub-Department, Nature and Scheme.'
        DB.execute("""
            INSERT INTO BMS_DDOBudgetHeadMapp_Mst
                (fk_ddoid, fk_sectorid, fk_finyearid, fk_budgetcatid, fk_budgetnatureid, fk_anc, Fk_InsUserId, Fk_UpdUserId, Fk_InsDateId, Fk_UpdDateId)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """, [ddo_id, sec_id, fin_id, cat_id, nat_id, anc_id, uid, uid, did, did])
        map_id = DB.fetch_scalar("SELECT MAX(Pk_MappId) FROM BMS_DDOBudgetHeadMapp_Mst WHERE fk_ddoid = ? AND fk_finyearid = ?", [ddo_id, fin_id])
        for item_id, ord_val in item_rows:
            if cat_id == 1:
                DB.execute("INSERT INTO BMS_DDOBudgetHeadMapp_Trn (fk_mapid, fk_budgetheadid, [order], fk_anc) VALUES (?, NULL, ?, ?)", [map_id, ord_val, item_id])
            else:
                DB.execute("INSERT INTO BMS_DDOBudgetHeadMapp_Trn (fk_mapid, fk_budgetheadid, [order], fk_anc) VALUES (?, ?, ?, ?)", [map_id, item_id, ord_val, anc_id])
        lbl = 'Scheme(s)' if cat_id == 1 else 'SOE(s)'
        return True, f'Department mapping saved successfully ({len(item_rows)} {lbl} mapped).'

    @staticmethod
    def delete_ddo_soe_mapping(pk_id):
        pid = safe_int(pk_id, 0)
        DB.execute("DELETE FROM BMS_DDOBudgetHeadMapp_Trn WHERE fk_mapid = ?", [pid])
        return DB.execute("DELETE FROM BMS_DDOBudgetHeadMapp_Mst WHERE Pk_MappId = ?", [pid])

    # ------------------------------------------------------------------
    # BUDGET ALLOCATION, APPROVAL & SANCTION WORKFLOWS (ALL 23 LIVE PAGES)
    # ------------------------------------------------------------------
    @staticmethod
    def get_budget_proposals(filters, cat_id=2, budget_type_id=1, page=1, per_page=10, list_filter=''):
        offset = max(0, (page - 1) * per_page)
        where = "WHERE ISNULL(M.fk_budgetcatid, 2) = ? AND M.fk_budgetType = ?"
        params = [cat_id, budget_type_id]
        if cat_id == 2:
            where += " AND EXISTS (SELECT 1 FROM BMS_Budget_Scheme_Dtl SD0 WHERE SD0.fk_budgetid = M.pk_budgetID AND SD0.fk_anc IS NOT NULL)"
        if list_filter == 'approved':
            where += " AND ISNULL(M.IsApprove, 0) = 1"
        elif list_filter == 'sanctioned':
            where += " AND ISNULL(M.IsSanction, 0) = 1"
        if filters.get('fin_id'):
            where += " AND M.fk_finid = ?"
            params.append(filters['fin_id'])
        if filters.get('ddo_id'):
            where += " AND M.fk_ddoID = ?"
            params.append(filters['ddo_id'])
        if filters.get('sector_id'):
            where += " AND M.fk_SectorID = ?"
            params.append(safe_int(filters['sector_id'], 0))
        if filters.get('fund_id'):
            where += " AND M.fk_fundType = ?"
            params.append(filters['fund_id'])
        if filters.get('anc_id'):
            where += " AND EXISTS (SELECT 1 FROM BMS_Budget_Scheme_Dtl SD WHERE SD.fk_budgetid = M.pk_budgetID AND SD.fk_anc = ?)"
            params.append(safe_int(filters['anc_id'], 0))
        if filters.get('status') == 'P':
            where += " AND ISNULL(M.IsSanction, 0) = 0"
        elif filters.get('status') == 'A':
            where += " AND ISNULL(M.IsApprove, 0) = 1"
        elif filters.get('status') == 'S':
            where += " AND ISNULL(M.IsSanction, 0) = 1"

        total = DB.fetch_scalar(f"SELECT COUNT(*) FROM BMS_Budget_Mst M {where}", params) or 0
        rows = DB.fetch_all(f"""
            SELECT M.pk_budgetID AS id,
                   ISNULL(M.AutoBudgetCode, '') AS budget_code,
                   ISNULL(M.ManualBudgetCode, '') AS manual_code,
                   CONVERT(VARCHAR(10), M.CreationDate, 103) AS creation_date,
                   M.fk_finid AS fin_id, M.fk_ddoID AS ddo_id, M.fk_SectorID AS sector_id, M.fk_fundType AS fund_id,
                   ISNULL(CAST(YEAR(FY.date1) AS VARCHAR(4)) + '-' + CAST(YEAR(FY.date2) AS VARCHAR(4)), M.fk_finid) AS fin_year,
                   ISNULL(D.Description, M.fk_ddoID) AS ddo_name,
                   ISNULL(S.Description, '-') AS sector_name,
                   ISNULL(F.fundtype, '') AS fund_type,
                   SD.fk_anc AS anc_id,
                   ISNULL(H.Headcode, '') + CASE WHEN ISNULL(H.HeadDescription, '') <> '' THEN '/' + H.HeadDescription ELSE '' END AS scheme_name,
                   ISNULL(SD.TotalAmount, (SELECT ISNULL(SUM(Amount), 0) FROM BMS_Budget_Dtl X WHERE X.fk_budgetID = M.pk_budgetID)) AS req_amt,
                   ISNULL(SD.TotalApprovReqAmount, (SELECT ISNULL(SUM(ApprovReqAmount), 0) FROM BMS_Budget_Dtl X WHERE X.fk_budgetID = M.pk_budgetID)) AS app_amt,
                   ISNULL(SD.TotalSanctionAmount, (SELECT ISNULL(SUM(SanctionAmount), 0) FROM BMS_Budget_Dtl X WHERE X.fk_budgetID = M.pk_budgetID)) AS sanc_amt,
                   ISNULL(M.IsSubmit, 0) AS is_submit,
                   ISNULL(M.IsApprove, 0) AS is_approve,
                   ISNULL(M.IsApproveAAO, 0) AS is_aao,
                   ISNULL(M.IsApproveComptroller, 0) AS is_compt,
                   ISNULL(M.IsApproveVC, 0) AS is_vc,
                   ISNULL(M.IsSanction, 0) AS is_sanction,
                   ISNULL(M.Status, '') AS status_txt,
                   ISNULL(M.Reason, '') AS remarks
            FROM BMS_Budget_Mst M
            LEFT JOIN SAL_Financial_Year FY ON M.fk_finid = FY.pk_finid
            LEFT JOIN DDO_Mst D ON M.fk_ddoID = D.pk_ddoid
            LEFT JOIN BMS_Sector_Mst S ON M.fk_SectorID = S.Pk_SectorId
            LEFT JOIN fundtype_master F ON M.fk_fundType = F.pk_fundid
            OUTER APPLY (SELECT TOP 1 fk_anc, TotalAmount, TotalApprovReqAmount, TotalSanctionAmount FROM BMS_Budget_Scheme_Dtl WHERE fk_budgetid = M.pk_budgetID) SD
            LEFT JOIN Acct_HeadCode H ON SD.fk_anc = H.pk_anc
            {where}
            ORDER BY {"M.pk_budgetID ASC" if cat_id == 1 else "FY.date1 DESC, H.Headcode ASC, M.pk_budgetID DESC"}
            OFFSET {offset} ROWS FETCH NEXT {per_page} ROWS ONLY
        """, params)
        return rows, int(total)

    @staticmethod
    def get_budget_header(budget_id):
        bid = safe_int(budget_id, 0)
        return DB.fetch_one("""
            SELECT M.pk_budgetID AS id, ISNULL(M.fk_budgetcatid, 2) AS cat_id,
                   ISNULL(M.AutoBudgetCode, '') AS budget_code, ISNULL(M.ManualBudgetCode, '') AS manual_code,
                   CONVERT(VARCHAR(10), M.CreationDate, 103) AS creation_date,
                   ISNULL(BT.Description, '') AS budget_type,
                   M.fk_finid AS fin_id, M.fk_ddoID AS ddo_id, M.fk_SectorID AS sector_id, M.fk_fundType AS fund_id,
                   ISNULL(CAST(YEAR(FY.date1) AS VARCHAR(4)) + '-' + CAST(YEAR(FY.date2) AS VARCHAR(4)), M.fk_finid) AS fin_year,
                   ISNULL(D.Description, M.fk_ddoID) AS ddo_name,
                   ISNULL(S.Description, '-') AS sector_name,
                   ISNULL(F.fundtype, '') AS fund_type,
                   ISNULL(H.Headcode, '') + ' / ' + ISNULL(H.HeadDescription, '') AS scheme_name,
                   ISNULL(M.Reason, '') AS remarks
            FROM BMS_Budget_Mst M
            LEFT JOIN BMS_BudgetType BT ON M.fk_budgetType = BT.Pk_BudgetType
            LEFT JOIN SAL_Financial_Year FY ON M.fk_finid = FY.pk_finid
            LEFT JOIN DDO_Mst D ON M.fk_ddoID = D.pk_ddoid
            LEFT JOIN BMS_Sector_Mst S ON M.fk_SectorID = S.Pk_SectorId
            LEFT JOIN fundtype_master F ON M.fk_fundType = F.pk_fundid
            OUTER APPLY (SELECT TOP 1 fk_anc FROM BMS_Budget_Scheme_Dtl WHERE fk_budgetid = M.pk_budgetID) SD
            LEFT JOIN Acct_HeadCode H ON SD.fk_anc = H.pk_anc
            WHERE M.pk_budgetID = ?
        """, [bid])

    @staticmethod
    def _income_fy_labels(fin_id):
        fy = DB.fetch_one("SELECT YEAR(date1) AS y1, YEAR(date2) AS y2 FROM SAL_Financial_Year WHERE pk_finid = ?", [fin_id])
        y1 = int(fy['y1']) if fy and fy.get('y1') else datetime.now().year
        def _fmt(yr):
            return f"{yr}-{str(yr + 1)[-2:]}"
        return {
            'y1': y1,
            'fy_full': f"{y1}-{y1 + 1}",
            'fy_curr': _fmt(y1),
            'fy_prev1': _fmt(y1 - 1),
            'fy_prev2': _fmt(y1 - 2),
            'fy_prev3': _fmt(y1 - 3),
        }

    @staticmethod
    def get_income_budget_lines(budget_id=None, fin_id='', ddo_id='', fund_id='', sector_id=1, budget_type_id=None):
        bid = safe_int(budget_id, 0)
        existing_hdr = None
        if not bid and fin_id and ddo_id and fund_id and budget_type_id:
            sec = safe_int(sector_id, 1) or 1
            existing_hdr = DB.fetch_one("""
                SELECT TOP 1 pk_budgetID, fk_finid, fk_ddoID, fk_SectorID, fk_fundType,
                       ISNULL(AutoBudgetCode, '') AS budget_code,
                       ISNULL(ManualBudgetCode, '') AS manual_code,
                       ISNULL(IsSubmit, 0) AS is_submit,
                       ISNULL(IsApprove, 0) AS is_approve,
                       ISNULL(IsSanction, 0) AS is_sanction
                FROM BMS_Budget_Mst
                WHERE fk_budgetcatid = 1 AND fk_budgetType = ?
                  AND fk_finid = ? AND fk_ddoID = ? AND fk_fundType = ?
                  AND ISNULL(fk_SectorID, 1) = ?
                ORDER BY pk_budgetID DESC
            """, [safe_int(budget_type_id, 1), fin_id, ddo_id, fund_id, sec])
            if existing_hdr:
                bid = int(existing_hdr['pk_budgetID'])

        if bid:
            hdr = existing_hdr or DB.fetch_one("""
                SELECT pk_budgetID, fk_finid, fk_ddoID, fk_SectorID, fk_fundType,
                       ISNULL(AutoBudgetCode, '') AS budget_code,
                       ISNULL(ManualBudgetCode, '') AS manual_code,
                       ISNULL(IsSubmit, 0) AS is_submit,
                       ISNULL(IsApprove, 0) AS is_approve,
                       ISNULL(IsSanction, 0) AS is_sanction
                FROM BMS_Budget_Mst WHERE pk_budgetID = ?
            """, [bid])
            if not hdr:
                return {'labels': BudgetManagementModel._income_fy_labels(fin_id), 'rows': [], 'existing_budget_id': None, 'is_submitted': False}
            fin_id = hdr['fk_finid']
            ddo_id = hdr['fk_ddoID']
            sector_id = hdr['fk_SectorID'] or 1
            raw_rows = DB.fetch_all("""
                SELECT SD.Pk_SID AS sid, SD.fk_anc AS anc_id,
                       ISNULL(H.Headcode, '') AS scheme_code,
                       ISNULL(H.HeadDescription, '') AS scheme_desc,
                       ISNULL(SD.TotalAmount, 0) AS anticipated,
                       ISNULL(SD.TotalActualUpto, 0) AS actual_upto,
                       ISNULL(SD.TotalExpUptoMarch, 0) AS exp_upto_march,
                       ISNULL(SD.Remarks, '') AS remarks,
                       SD.fk_Soid AS soi_id,
                       ISNULL(SOI.SOI_Description, '') AS soi_name
                FROM BMS_Budget_Scheme_Dtl SD
                LEFT JOIN Acct_HeadCode H ON SD.fk_anc = H.pk_anc
                LEFT JOIN BMS_Source_Of_Income_Mst SOI ON SD.fk_Soid = SOI.Pk_SoiID
                WHERE SD.fk_budgetid = ?
                ORDER BY SD.Pk_SID ASC
            """, [bid])
        else:
            hdr = None
            sec = safe_int(sector_id, 1) or 1
            raw_rows = DB.fetch_all("""
                SELECT 0 AS sid, T.fk_anc AS anc_id,
                       ISNULL(H.Headcode, '') AS scheme_code,
                       ISNULL(H.HeadDescription, '') AS scheme_desc,
                       CAST(0.00 AS DECIMAL(18,2)) AS anticipated,
                       CAST(0.00 AS DECIMAL(18,2)) AS actual_upto,
                       CAST(0.00 AS DECIMAL(18,2)) AS exp_upto_march,
                       '' AS remarks,
                       NULL AS soi_id,
                       '' AS soi_name
                FROM BMS_DDOBudgetHeadMapp_Mst M
                INNER JOIN BMS_DDOBudgetHeadMapp_Trn T ON T.fk_mapid = M.Pk_MappId
                INNER JOIN Acct_HeadCode H ON T.fk_anc = H.pk_anc
                WHERE M.fk_budgetcatid = 1 AND M.fk_finyearid = ? AND M.fk_ddoid = ? AND ISNULL(M.fk_sectorid, 1) = ?
                  AND T.fk_anc IS NOT NULL
                ORDER BY CASE WHEN ISNULL(T.[order], 0) > 0 THEN 0 ELSE 1 END, T.[order] ASC, T.Pk_mapptrnid ASC
            """, [fin_id, ddo_id, sec])

        labels = BudgetManagementModel._income_fy_labels(fin_id)
        y1 = labels['y1']
        # Look up historical Actual (FY-3, type 7), Revised (FY-2, type 3), Budgeted (FY-1, type 1), and current-FY Sanctioned Estimated (type 1)
        hist_map = {}
        curr_sanc_map = {}
        if ddo_id and raw_rows:
            hist_rows = DB.fetch_all("""
                SELECT SD.fk_anc AS anc_id, M.fk_budgetType AS btype, YEAR(FY.date1) AS yr,
                       SUM(ISNULL(SD.TotalAmount, 0)) AS amt,
                       SUM(ISNULL(SD.TotalSanctionAmount, 0)) AS sanc_amt
                FROM BMS_Budget_Mst M
                INNER JOIN BMS_Budget_Scheme_Dtl SD ON SD.fk_budgetid = M.pk_budgetID
                INNER JOIN SAL_Financial_Year FY ON M.fk_finid = FY.pk_finid
                WHERE M.fk_budgetcatid = 1 AND M.fk_ddoID = ? AND ISNULL(M.fk_SectorID, 1) = ?
                  AND YEAR(FY.date1) IN (?, ?, ?, ?)
                GROUP BY SD.fk_anc, M.fk_budgetType, YEAR(FY.date1)
            """, [ddo_id, safe_int(sector_id, 1) or 1, y1 - 3, y1 - 2, y1 - 1, y1])
            for h in hist_rows:
                hist_map[(h['anc_id'], h['btype'], int(h['yr']))] = float(h['amt'] or 0)
                if h['btype'] == 1 and int(h['yr']) == y1:
                    curr_sanc_map[h['anc_id']] = float(h['sanc_amt'] or 0)

        out = []
        for r in raw_rows:
            anc = r['anc_id']
            act_p3 = hist_map.get((anc, 7, y1 - 3), 0.0)
            rev_p2 = hist_map.get((anc, 3, y1 - 2), 0.0)
            bud_p1 = hist_map.get((anc, 1, y1 - 1), 0.0)
            bud_curr = curr_sanc_map.get(anc, 0.0)
            ant = float(r['anticipated'] or 0.0)
            out.append({
                'sid': r['sid'],
                'anc_id': anc,
                'scheme_code': r['scheme_code'],
                'scheme_desc': r['scheme_desc'],
                'actual_prev3': round(act_p3, 2),
                'revised_prev2': round(rev_p2, 2),
                'budgeted_prev1': round(bud_p1, 2),
                'budgeted_curr': round(bud_curr, 2),
                'actual_upto': round(float(r.get('actual_upto') or 0.0), 2),
                'exp_upto_march': round(float(r.get('exp_upto_march') or 0.0), 2),
                'anticipated': round(ant, 2),
                'var1': round(bud_p1 - rev_p2, 2),
                'var2': round(ant - bud_p1, 2),
                'remarks': r['remarks'] or '',
                'soi_id': r['soi_id'],
                'soi_name': r['soi_name'] or '',
            })
        return {
            'labels': labels,
            'rows': out,
            'existing_budget_id': int(hdr['pk_budgetID']) if hdr else None,
            'existing_budget_code': (hdr.get('budget_code') or '') if hdr else '',
            'existing_manual_code': (hdr.get('manual_code') or '') if hdr else '',
            'is_submitted': bool(hdr.get('is_submit')) if hdr else False,
            'is_approved': bool(hdr.get('is_approve')) if hdr else False,
            'is_sanctioned': bool(hdr.get('is_sanction')) if hdr else False,
        }

    @staticmethod
    def get_income_pending_approvals(budget_type_id=1, mode='dept', fin_id='', ddo_id='', fund_id='', sector_id='', consolidated=False):
        where = "WHERE M.fk_budgetcatid = 1 AND M.fk_budgetType = ?"
        params = [budget_type_id]
        if mode == 'sanction':
            where += " AND ISNULL(M.IsApprove, 0) = 1 AND ISNULL(M.IsSanction, 0) = 0"
        else:
            where += " AND ISNULL(M.IsSubmit, 0) = 1 AND ISNULL(M.IsApprove, 0) = 0"
        if not consolidated:
            if fin_id:
                where += " AND M.fk_finid = ?"
                params.append(fin_id)
            if ddo_id:
                where += " AND M.fk_ddoID = ?"
                params.append(ddo_id)
            if fund_id:
                where += " AND M.fk_fundType = ?"
                params.append(fund_id)
            if sector_id:
                where += " AND M.fk_SectorID = ?"
                params.append(safe_int(sector_id, 0))
        headers = DB.fetch_all(f"""
            SELECT M.pk_budgetID AS id, ISNULL(M.AutoBudgetCode, '') AS budget_code,
                   ISNULL(M.ManualBudgetCode, '') AS manual_code,
                   ISNULL(CAST(YEAR(FY.date1) AS VARCHAR(4)) + '-' + CAST(YEAR(FY.date2) AS VARCHAR(4)), M.fk_finid) AS fin_year,
                   ISNULL(D.Description, M.fk_ddoID) AS ddo_name,
                   ISNULL(F.fundtype, '') AS fund_type,
                   ISNULL(S.Description, '-') AS sector_name
            FROM BMS_Budget_Mst M
            LEFT JOIN SAL_Financial_Year FY ON M.fk_finid = FY.pk_finid
            LEFT JOIN DDO_Mst D ON M.fk_ddoID = D.pk_ddoid
            LEFT JOIN fundtype_master F ON M.fk_fundType = F.pk_fundid
            LEFT JOIN BMS_Sector_Mst S ON M.fk_SectorID = S.Pk_SectorId
            {where}
            ORDER BY M.pk_budgetID ASC
        """, params)
        result = []
        for h in headers:
            lines = BudgetManagementModel.get_income_budget_lines(budget_id=h['id'])
            h['labels'] = lines['labels']
            h['schemes'] = lines['rows']
            result.append(h)
        return result

    @staticmethod
    def process_income_approval(budget_id, stage, status, remarks, user_id, form_data=None, default_ddo_id='', is_admin=False):
        bid = safe_int(budget_id, 0)
        if not BudgetManagementModel.can_user_access_budget(bid, user_id, default_ddo_id=default_ddo_id, is_admin=is_admin):
            return False, 'danger', 'Unauthorized: You do not have access to this income budget proposal.'
        st = (safe_str(status, 2) or 'A').upper()[:1]
        rem = safe_str(remarks, 250)
        uid = safe_str(user_id, 25) or 'LU-1'
        row = DB.fetch_one("SELECT pk_budgetID, ISNULL(IsSubmit, 0) AS sub, ISNULL(IsApprove, 0) AS app, ISNULL(IsSanction, 0) AS sanc FROM BMS_Budget_Mst WHERE pk_budgetID = ? AND fk_budgetcatid = 1", [bid])
        if not row:
            return False, 'warning', 'Income budget proposal not found.'
        if stage == 'dept' and st == 'A' and row['app']:
            return False, 'warning', f'Budget #{bid} is already approved.'
        if stage == 'sanction' and st == 'A' and row['sanc']:
            return False, 'warning', f'Budget #{bid} is already sanctioned.'

        lvl_int = BudgetManagementModel._stage_level_int(stage)
        pend_pk = DB.fetch_scalar("""
            SELECT TOP 1 pkId FROM BMS_BudgetApproval_Detail
            WHERE fk_budgetId = ? AND fk_userId = ? AND ApprovedStatus = 'P'
              AND (? = 'co' OR [Level] = ?)
            ORDER BY pkId ASC
        """, [bid, uid, stage, lvl_int])
        if pend_pk:
            DB.execute("""
                UPDATE BMS_BudgetApproval_Detail
                SET ApprovedStatus = ?, ApprovedRemark = ?, ApprovalDate = GETDATE(), isSubmit = 1
                WHERE pkId = ?
            """, [st, rem, pend_pk])
        else:
            DB.execute("""
                INSERT INTO BMS_BudgetApproval_Detail (fk_budgetId, ApprovedStatus, ApprovedRemark, fk_userId, ApprovalDate, isSubmit, [Level])
                VALUES (?, ?, ?, ?, GETDATE(), 1, ?)
            """, [bid, st, rem, uid, lvl_int])

        sids = DB.fetch_all("SELECT Pk_SID, TotalAmount, TotalApprovReqAmount, Remarks FROM BMS_Budget_Scheme_Dtl WHERE fk_budgetid = ?", [bid])
        for s in sids:
            sid = s['Pk_SID']
            s_rem = safe_str(form_data.get(f'inc_app_rem_{sid}'), 255) if (form_data and f'inc_app_rem_{sid}' in form_data) else (s.get('Remarks') or '')
            if stage == 'sanction':
                val = safe_float((form_data.get(f'inc_app_amt_{sid}') if form_data else None), float(s['TotalApprovReqAmount'] or s['TotalAmount'] or 0), 0.0)
                if st == 'A':
                    DB.execute("UPDATE BMS_Budget_Scheme_Dtl SET TotalSanctionAmount = ?, Remarks = ? WHERE Pk_SID = ?", [val, s_rem, sid])
            else:
                val = safe_float((form_data.get(f'inc_app_amt_{sid}') if form_data else None), float(s['TotalAmount'] or 0), 0.0)
                if st == 'A':
                    DB.execute("UPDATE BMS_Budget_Scheme_Dtl SET TotalApprovReqAmount = ?, Remarks = ? WHERE Pk_SID = ?", [val, s_rem, sid])

        if stage == 'sanction':
            DB.execute("UPDATE BMS_Budget_Mst SET IsSanction = ?, IsSanctionFinalize = ?, Status = ?, Reason = ? WHERE pk_budgetID = ?",
                       [1 if st == 'A' else 0, 1 if st == 'A' else 0, st, rem, bid])
            return True, 'success', f"Income Budget #{bid} {'Sanctioned' if st == 'A' else 'Rejected'} successfully."
        DB.execute("UPDATE BMS_Budget_Mst SET IsApprove = ?, Status = ?, Reason = ? WHERE pk_budgetID = ?",
                   [1 if st == 'A' else 0, st, rem, bid])
        return True, 'success', f"Income Budget #{bid} {'Approved' if st == 'A' else 'Rejected'} successfully."

    @staticmethod
    def get_budget_lines(budget_id):
        bid = safe_int(budget_id, 0)
        return DB.fetch_all("""
            SELECT D.pk_BudgetDtlID AS id, D.fk_budgetheadid AS soe_id,
                   ISNULL(H.BudgetHeadCode, '') AS soe_code, ISNULL(H.Description, '') AS soe_name,
                   ISNULL(G.Description, '') AS group_name,
                   ISNULL(D.Amount, 0) AS req_amt,
                   ISNULL(D.ApprovReqAmount, 0) AS app_amt,
                   ISNULL(D.SanctionAmount, 0) AS sanc_amt,
                   ISNULL(D.ActualUpto, 0) AS actual_upto,
                   ISNULL(D.ReAppropriateAmount, 0) AS reapp_amt,
                   ISNULL(D.ApproveAmountAAO, 0) AS aao_amt,
                   ISNULL(D.ApproveAmountComptroller, 0) AS compt_amt,
                   ISNULL(D.ApproveAmountVC, 0) AS vc_amt,
                   ISNULL(D.Remarks, '') AS remarks
            FROM BMS_Budget_Dtl D
            LEFT JOIN BMS_BudgetHead_Mst H ON D.fk_budgetheadid = H.Pk_BudgetHeadId
            LEFT JOIN BMS_BudgetGroup_Mst G ON H.Fk_budgetgroupid = G.Pk_groupid
            WHERE D.fk_budgetID = ?
            ORDER BY ISNULL(G.[Order], ''), H.BudgetHeadCode, H.Description
        """, [bid])

    @staticmethod
    def save_budget_proposal(data, cat_id, budget_type_id, user_id, enforce_ddo_id=None):
        pk_id = safe_int(data.get('pk_id'), 0)
        fin_id = safe_str(data.get('fin_id') or data.get('fin_id_hid'), 15)
        ddo_id = safe_str(enforce_ddo_id, 15) if enforce_ddo_id else safe_str(data.get('ddo_id') or data.get('ddo_id_hid'), 15)
        sec_id = safe_int(data.get('sector_id') or data.get('sector_id_hid'), 1) or 1
        fund_id = safe_str(data.get('fund_id') or data.get('fund_id_hid'), 15)
        anc_id = safe_int(data.get('anc_id') or data.get('anc_id_hid'), 0) or None
        soe_id = safe_int(data.get('soe_id'), 0) or None
        manual_code = safe_str(data.get('manual_code'), 50)
        amt = safe_float(data.get('amount'), 0.0, 0.0, 1e12)
        if pk_id and enforce_ddo_id and not BudgetManagementModel.can_user_access_budget(pk_id, user_id, default_ddo_id=enforce_ddo_id, is_admin=False):
            return False, 'Unauthorized: You cannot modify another department budget proposal.'
        rem = safe_str(data.get('reject_reason') or data.get('remarks'), 250)
        sub_mode = (data.get('submit_mode') or '').strip().upper()
        is_sub = 1 if (data.get('is_submit') or sub_mode == 'SUBMIT') else 0
        uid = safe_str(user_id, 15) or 'LU-1'
        did = BudgetManagementModel._get_date_id()

        # Income Budget Allocation (multi-scheme grid stored in BMS_Budget_Scheme_Dtl with Source of Income)
        if cat_id == 1:
            fin_id = fin_id or safe_str(data.get('fin_id_hid'), 15)
            ddo_id = ddo_id or safe_str(data.get('ddo_id_hid'), 15)
            fund_id = fund_id or safe_str(data.get('fund_id_hid'), 15)
            sec_id = safe_int(data.get('sector_id') or data.get('sector_id_hid'), 1) or 1
            inc_anc_ids = [safe_int(x, 0) for x in data.getlist('inc_anc_id') if safe_int(x, 0)] if hasattr(data, 'getlist') else []
            if not (fin_id and ddo_id and fund_id):
                return False, 'Financial Year, Department, and Fund Type are required.'
            if not inc_anc_ids:
                return False, 'Please click CREATE to load mapped Schemes and enter Income amounts before saving.'
            scheme_lines = []
            for a_id in inc_anc_ids:
                a_act = safe_float(data.get(f'inc_act_{a_id}'), 0.0, 0.0)
                a_exp = safe_float(data.get(f'inc_exp_{a_id}'), 0.0, 0.0)
                a_amt = round(a_act + a_exp, 2) if budget_type_id == 3 else safe_float(data.get(f'inc_amt_{a_id}'), 0.0, 0.0)
                a_rem = safe_str(data.get(f'inc_rem_{a_id}'), 250)
                a_soi = safe_int(data.get(f'inc_soi_{a_id}'), 0) or None
                if a_amt > 0 and not a_soi:
                    return False, 'Please select Source Of Income for every scheme with Anticipated Income > 0.'
                scheme_lines.append((a_id, a_amt, a_act, a_exp, a_rem, a_soi))
            if not any(x[1] > 0 for x in scheme_lines):
                return False, 'Please enter a positive Anticipated Income for at least one scheme.'

            if pk_id:
                DB.execute("""
                    UPDATE BMS_Budget_Mst SET fk_finid=?, fk_fundType=?, fk_SectorID=?, fk_ddoID=?, ManualBudgetCode=?,
                           IsSubmit=?, Reason=?, Fk_UpdUserId=?, Fk_UpdDateId=? WHERE pk_budgetID=? AND ISNULL(IsSubmit, 0) = 0
                """, [fin_id, fund_id, sec_id, ddo_id, manual_code, is_sub, rem, uid, did, pk_id])
                DB.execute("DELETE FROM BMS_Budget_Scheme_Dtl WHERE fk_budgetid = ?", [pk_id])
                for a_id, a_amt, a_act, a_exp, a_rem, a_soi in scheme_lines:
                    DB.execute(
                        "INSERT INTO BMS_Budget_Scheme_Dtl (fk_budgetid, fk_anc, TotalAmount, TotalActualUpto, TotalExpUptoMarch, Remarks, fk_Soid) VALUES (?, ?, ?, ?, ?, ?, ?)",
                        [pk_id, a_id, a_amt, a_act if budget_type_id == 3 else None, a_exp if budget_type_id == 3 else None, a_rem, a_soi],
                    )
                return True, f'Income Budget Allocation #{pk_id} updated successfully.'

            fy_row = DB.fetch_one("SELECT CAST(YEAR(date1) AS VARCHAR(4)) + '-' + CAST(YEAR(date2) AS VARCHAR(4)) AS fy FROM SAL_Financial_Year WHERE pk_finid = ?", [fin_id])
            fy_txt = (fy_row['fy'] if fy_row else '') or datetime.now().strftime('%Y')
            ddo_alias = DB.fetch_scalar("SELECT ISNULL(NULLIF(LTRIM(RTRIM(ddoAlias)), ''), 'CU') FROM DDO_Mst WHERE pk_ddoid = ?", [ddo_id]) or 'CU'
            tag = {7: 'ACT', 1: 'EST', 3: 'REV'}.get(budget_type_id, 'EST')
            code = f"{ddo_alias}/{tag} {fy_txt}"[:25]
            DB.execute("""
                INSERT INTO BMS_Budget_Mst
                    (fk_budgetType, fk_finid, fk_fundType, fk_SectorID, fk_ddoID, AutoBudgetCode, ManualBudgetCode,
                     CreationDate, IsSubmit, fk_budgetcatid, Fk_InsUserId, Fk_UpdUserId, Fk_InsDateId, Fk_UpdDateId, Status, Reason)
                VALUES (?, ?, ?, ?, ?, ?, ?, GETDATE(), ?, 1, ?, ?, ?, ?, 'P', ?)
            """, [budget_type_id, fin_id, fund_id, sec_id, ddo_id, code, manual_code or '', is_sub, uid, uid, did, did, rem])
            bid = DB.fetch_scalar("SELECT MAX(pk_budgetID) FROM BMS_Budget_Mst WHERE fk_ddoID = ? AND fk_finid = ? AND fk_budgetcatid = 1", [ddo_id, fin_id])
            if bid:
                for a_id, a_amt, a_act, a_exp, a_rem, a_soi in scheme_lines:
                    DB.execute(
                        "INSERT INTO BMS_Budget_Scheme_Dtl (fk_budgetid, fk_anc, TotalAmount, TotalActualUpto, TotalExpUptoMarch, Remarks, fk_Soid) VALUES (?, ?, ?, ?, ?, ?, ?)",
                        [bid, a_id, a_amt, a_act if budget_type_id == 3 else None, a_exp if budget_type_id == 3 else None, a_rem, a_soi],
                    )
            return True, f'Income Budget Allocation {code} created successfully.'

        # Expenditure Budget Allocation (multi-SOE grid stored in BMS_Budget_Dtl + BMS_Budget_Scheme_Dtl)
        exp_soe_ids = [safe_int(x, 0) for x in data.getlist('exp_soe_id') if safe_int(x, 0)] if hasattr(data, 'getlist') else []
        if cat_id == 2 and exp_soe_ids:
            fin_id = fin_id or safe_str(data.get('fin_id_hid'), 15)
            ddo_id = ddo_id or safe_str(data.get('ddo_id_hid'), 15)
            fund_id = fund_id or safe_str(data.get('fund_id_hid'), 15)
            sec_id = safe_int(data.get('sector_id') or data.get('sector_id_hid'), 1) or 1
            anc_id = anc_id or (safe_int(data.get('anc_id_hid'), 0) or None)
            if not (fin_id and ddo_id and fund_id and anc_id):
                return False, 'Financial Year, Department, Fund Type, Sub-Department, and Scheme are required.'
            soe_rows, tot_amt = [], 0.0
            for sid in exp_soe_ids:
                s_act = safe_float(data.get(f'exp_act_{sid}'), 0.0, 0.0)
                s_ant = safe_float(data.get(f'exp_ant_{sid}'), 0.0, 0.0)
                s_amt = round(s_act + s_ant, 2) if budget_type_id == 3 else safe_float(data.get(f'exp_amt_{sid}'), 0.0, 0.0)
                s_rem = safe_str(data.get(f'exp_rem_{sid}'), 250)
                tot_amt += s_amt
                soe_rows.append((sid, s_amt, s_act, s_ant, s_rem))
            if pk_id:
                DB.execute("""
                    UPDATE BMS_Budget_Mst SET fk_finid=?, fk_fundType=?, fk_SectorID=?, fk_ddoID=?, ManualBudgetCode=?,
                           IsSubmit=?, Reason=?, Fk_UpdUserId=?, Fk_UpdDateId=? WHERE pk_budgetID=? AND ISNULL(IsSubmit, 0) = 0
                """, [fin_id, fund_id, sec_id, ddo_id, manual_code, is_sub, rem, uid, did, pk_id])
                DB.execute("UPDATE BMS_Budget_Scheme_Dtl SET TotalAmount=?, Remarks=? WHERE fk_budgetid=?", [tot_amt, rem, pk_id])
                DB.execute("DELETE FROM BMS_Budget_Dtl WHERE fk_budgetID = ?", [pk_id])
                for sid, s_amt, s_act, s_ant, s_rem in soe_rows:
                    DB.execute(
                        "INSERT INTO BMS_Budget_Dtl (fk_budgetID, fk_budgetheadid, Amount, ActualUpto, ExpenditureUptoMarch, Remarks) VALUES (?, ?, ?, ?, ?, ?)",
                        [pk_id, sid, s_amt, s_act if budget_type_id == 3 else None, s_ant if budget_type_id == 3 else None, s_rem],
                    )
                if is_sub:
                    has_dept_approver = DB.fetch_scalar("""
                        SELECT TOP 1 1 FROM Acct_ApprovalLevelBudget_Master AM
                        INNER JOIN Acct_BudgetApprovalLevel_UserMapping UM ON UM.Fk_appId = AM.Pk_Id AND ISNULL(UM.IsActive, 1) = 1
                        WHERE AM.Fk_ddoId = ? AND ISNULL(AM.Fk_sectorId, 1) = ?
                    """, [ddo_id, sec_id])
                    if not has_dept_approver:
                        approver_uid = BudgetManagementModel.resolve_level1_approver(ddo_id, sec_id, anc_id, fund_id)
                        if approver_uid:
                            exists = DB.fetch_scalar("SELECT 1 FROM BMS_BudgetApproval_Detail WHERE fk_budgetId=? AND fk_userId=? AND ApprovedStatus='P' AND [Level]=1", [pk_id, approver_uid])
                            if not exists:
                                DB.execute("INSERT INTO BMS_BudgetApproval_Detail (fk_budgetId, ApprovedStatus, fk_userId, isSubmit, [Level]) VALUES (?, 'P', ?, 0, 1)", [pk_id, approver_uid])
                return True, f'Expense Budget Allocation #{pk_id} {"updated & submitted" if is_sub else "updated"} successfully (Total: Rs. {tot_amt:,.2f}).'

            fy_row = DB.fetch_one("SELECT CAST(YEAR(date1) AS VARCHAR(4)) + '-' + CAST(YEAR(date2) AS VARCHAR(4)) AS fy FROM SAL_Financial_Year WHERE pk_finid = ?", [fin_id])
            fy_txt = (fy_row['fy'] if fy_row else '') or datetime.now().strftime('%Y')
            ddo_alias = DB.fetch_scalar("SELECT ISNULL(NULLIF(LTRIM(RTRIM(ddoAlias)), ''), 'CU') FROM DDO_Mst WHERE pk_ddoid = ?", [ddo_id]) or 'CU'
            tag = {7: 'ACT', 1: 'EST', 3: 'REV'}.get(budget_type_id, 'EST')
            code = f"{ddo_alias}/{tag} {fy_txt}"[:25]
            DB.execute("""
                INSERT INTO BMS_Budget_Mst
                    (fk_budgetType, fk_finid, fk_fundType, fk_SectorID, fk_ddoID, AutoBudgetCode, ManualBudgetCode,
                     CreationDate, IsSubmit, fk_budgetcatid, Fk_InsUserId, Fk_UpdUserId, Fk_InsDateId, Fk_UpdDateId, Status, Reason)
                VALUES (?, ?, ?, ?, ?, ?, ?, GETDATE(), ?, 2, ?, ?, ?, ?, 'P', ?)
            """, [budget_type_id, fin_id, fund_id, sec_id, ddo_id, code, manual_code or '', is_sub, uid, uid, did, did, rem])
            bid = DB.fetch_scalar("SELECT MAX(pk_budgetID) FROM BMS_Budget_Mst WHERE fk_ddoID = ? AND fk_finid = ? AND fk_budgetcatid = 2", [ddo_id, fin_id])
            if bid:
                DB.execute("INSERT INTO BMS_Budget_Scheme_Dtl (fk_budgetid, fk_anc, TotalAmount, Remarks) VALUES (?, ?, ?, ?)", [bid, anc_id, tot_amt, rem])
                for sid, s_amt, s_act, s_ant, s_rem in soe_rows:
                    DB.execute(
                        "INSERT INTO BMS_Budget_Dtl (fk_budgetID, fk_budgetheadid, Amount, ActualUpto, ExpenditureUptoMarch, Remarks) VALUES (?, ?, ?, ?, ?, ?)",
                        [bid, sid, s_amt, s_act if budget_type_id == 3 else None, s_ant if budget_type_id == 3 else None, s_rem],
                    )
                if is_sub:
                    has_dept_approver = DB.fetch_scalar("""
                        SELECT TOP 1 1 FROM Acct_ApprovalLevelBudget_Master AM
                        INNER JOIN Acct_BudgetApprovalLevel_UserMapping UM ON UM.Fk_appId = AM.Pk_Id AND ISNULL(UM.IsActive, 1) = 1
                        WHERE AM.Fk_ddoId = ? AND ISNULL(AM.Fk_sectorId, 1) = ?
                    """, [ddo_id, sec_id])
                    if not has_dept_approver:
                        approver_uid = BudgetManagementModel.resolve_level1_approver(ddo_id, sec_id, anc_id, fund_id)
                        if approver_uid:
                            DB.execute("INSERT INTO BMS_BudgetApproval_Detail (fk_budgetId, ApprovedStatus, fk_userId, isSubmit, [Level]) VALUES (?, 'P', ?, 0, 1)", [bid, approver_uid])
            return True, f'Expense Budget Allocation {code} {"created & submitted" if is_sub else "saved"} successfully (Total: Rs. {tot_amt:,.2f}).'

        if not (fin_id and ddo_id and fund_id and amt > 0):
            return False, 'Financial Year, Department, Fund Type, and positive Budget Amount are required.'
        if pk_id:
            DB.execute("""
                UPDATE BMS_Budget_Mst SET fk_finid=?, fk_fundType=?, fk_SectorID=?, fk_ddoID=?, ManualBudgetCode=?,
                       IsSubmit=?, Reason=?, Fk_UpdUserId=?, Fk_UpdDateId=? WHERE pk_budgetID=? AND ISNULL(IsSubmit, 0) = 0
            """, [fin_id, fund_id, sec_id, ddo_id, manual_code, is_sub, rem, uid, did, pk_id])
            DB.execute("UPDATE BMS_Budget_Scheme_Dtl SET TotalAmount=?, Remarks=? WHERE fk_budgetid=?", [amt, rem, pk_id])
            if soe_id:
                DB.execute("UPDATE BMS_Budget_Dtl SET Amount=?, Remarks=? WHERE fk_budgetID=? AND fk_budgetheadid=?", [amt, rem, pk_id, soe_id])
            return True, f'Budget Proposal #{pk_id} updated successfully.'

        tag = {7: 'ACT', 1: 'EST', 3: 'REV'}.get(budget_type_id, 'EST')
        code = f"CU/{tag}/{datetime.now().strftime('%y%m%d%H%M')}"[:25]
        DB.execute("""
            INSERT INTO BMS_Budget_Mst
                (fk_budgetType, fk_finid, fk_fundType, fk_SectorID, fk_ddoID, AutoBudgetCode, ManualBudgetCode,
                 CreationDate, IsSubmit, fk_budgetcatid, Fk_InsUserId, Fk_UpdUserId, Fk_InsDateId, Fk_UpdDateId, Status, Reason)
            VALUES (?, ?, ?, ?, ?, ?, ?, GETDATE(), ?, ?, ?, ?, ?, ?, 'P', ?)
        """, [budget_type_id, fin_id, fund_id, sec_id, ddo_id, code, manual_code or '', is_sub, cat_id, uid, uid, did, did, rem])
        bid = DB.fetch_scalar("SELECT MAX(pk_budgetID) FROM BMS_Budget_Mst WHERE AutoBudgetCode = ?", [code])
        if bid and anc_id:
            DB.execute("INSERT INTO BMS_Budget_Scheme_Dtl (fk_budgetid, fk_anc, TotalAmount, Remarks) VALUES (?, ?, ?, ?)", [bid, anc_id, amt, rem])
        if bid and soe_id:
            DB.execute("INSERT INTO BMS_Budget_Dtl (fk_budgetID, fk_budgetheadid, Amount, Remarks) VALUES (?, ?, ?, ?)", [bid, soe_id, amt, rem])
        return True, f'Budget Proposal {code} created successfully.'

    @staticmethod
    def delete_budget_proposal(budget_id, user_id=None, default_ddo_id='', is_admin=False):
        bid = safe_int(budget_id, 0)
        if user_id and not BudgetManagementModel.can_user_access_budget(bid, user_id, default_ddo_id=default_ddo_id, is_admin=is_admin):
            return False, 'Unauthorized: You cannot delete another department budget proposal.'
        row = DB.fetch_one("SELECT pk_budgetID, ISNULL(IsSubmit, 0) AS sub, ISNULL(IsSanction, 0) AS sanc FROM BMS_Budget_Mst WHERE pk_budgetID = ?", [bid])
        if not row:
            return False, 'Budget proposal not found.'
        if row['sub'] or row['sanc']:
            return False, 'Submitted or Sanctioned proposals cannot be deleted.'
        DB.execute("DELETE FROM BMS_Budget_Dtl WHERE fk_budgetID = ?", [bid])
        DB.execute("DELETE FROM BMS_Budget_Scheme_Dtl WHERE fk_budgetid = ?", [bid])
        DB.execute("DELETE FROM BMS_Budget_Mst WHERE pk_budgetID = ?", [bid])
        return True, f'Draft Budget Proposal #{bid} deleted successfully.'

    @staticmethod
    def undo_submit_budget(budget_id, user_id=None, default_ddo_id='', is_admin=False):
        bid = safe_int(budget_id, 0)
        if user_id and not BudgetManagementModel.can_user_access_budget(bid, user_id, default_ddo_id=default_ddo_id, is_admin=is_admin):
            return False, 'Unauthorized: You cannot unlock another department budget proposal.'
        row = DB.fetch_one("SELECT pk_budgetID, ISNULL(IsSubmit, 0) AS sub, ISNULL(IsApprove, 0) AS app, ISNULL(IsSanction, 0) AS sanc FROM BMS_Budget_Mst WHERE pk_budgetID = ?", [bid])
        if not row:
            return False, 'Budget proposal not found.'
        if row['app'] or row['sanc']:
            return False, 'Approved/Sanctioned proposals cannot be un-submitted.'
        DB.execute("UPDATE BMS_Budget_Mst SET IsSubmit = 0 WHERE pk_budgetID = ?", [bid])
        DB.execute("DELETE FROM BMS_BudgetApproval_Detail WHERE fk_budgetId = ? AND ApprovedStatus = 'P' AND ISNULL(isSubmit, 0) = 0", [bid])
        return True, f'Budget Proposal #{bid} unlocked (Undo Submit) successfully.'

    @staticmethod
    def undo_submit_budget_by_filter(cat_id, budget_type_id, fin_id, ddo_id, fund_id, sector_id, anc_id=None, enforce_ddo_id=None):
        if enforce_ddo_id:
            ddo_id = safe_str(enforce_ddo_id, 15)
        sec = safe_int(sector_id, 1) or 1
        params = [cat_id, budget_type_id, fin_id, ddo_id, fund_id, sec]
        anc_join = ""
        anc_where = ""
        if safe_int(anc_id, 0):
            anc_join = "INNER JOIN BMS_Budget_Scheme_Dtl SD ON SD.fk_budgetid = M.pk_budgetID"
            anc_where = "AND SD.fk_anc = ?"
            params.append(safe_int(anc_id, 0))
        row = DB.fetch_one(f"""
            SELECT TOP 1 M.pk_budgetID, ISNULL(M.AutoBudgetCode, '') AS code,
                   ISNULL(M.IsSubmit, 0) AS sub, ISNULL(M.IsApprove, 0) AS app, ISNULL(M.IsSanction, 0) AS sanc
            FROM BMS_Budget_Mst M {anc_join}
            WHERE ISNULL(M.fk_budgetcatid, 2) = ? AND M.fk_budgetType = ?
              AND M.fk_finid = ? AND M.fk_ddoID = ? AND M.fk_fundType = ?
              AND ISNULL(M.fk_SectorID, 1) = ? {anc_where}
            ORDER BY M.pk_budgetID DESC
        """, params)
        if not row:
            return False, 'No Record Found!'
        if not row['sub']:
            return False, f"Budget {row['code'] or row['pk_budgetID']} is not submitted."
        if row['app'] or row['sanc']:
            return False, 'Approved/Sanctioned proposals cannot be un-submitted.'
        DB.execute("UPDATE BMS_Budget_Mst SET IsSubmit = 0 WHERE pk_budgetID = ?", [row['pk_budgetID']])
        DB.execute("DELETE FROM BMS_BudgetApproval_Detail WHERE fk_budgetId = ? AND ApprovedStatus = 'P' AND ISNULL(isSubmit, 0) = 0", [row['pk_budgetID']])
        return True, f"Undo Submit successful for {row['code'] or row['pk_budgetID']}."

    @staticmethod
    def approve_or_sanction_budget(budget_id, stage, status, remarks, user_id, new_amount=None, letter_no='', next_sanc_uid=None, is_final_sanc=True):
        bid = safe_int(budget_id, 0)
        st = (safe_str(status, 2) or 'A').upper()[:1]
        rem = safe_str(remarks, 250)
        uid = safe_str(user_id, 25)
        row = DB.fetch_one("SELECT pk_budgetID, ISNULL(IsApprove, 0) AS app, ISNULL(IsSanction, 0) AS sanc FROM BMS_Budget_Mst WHERE pk_budgetID = ?", [bid])
        if not row:
            return False, 'warning', 'Budget record not found.'

        lvl_int = BudgetManagementModel._stage_level_int(stage)
        pend_pk = DB.fetch_scalar("""
            SELECT TOP 1 pkId FROM BMS_BudgetApproval_Detail
            WHERE fk_budgetId = ? AND fk_userId = ? AND ApprovedStatus = 'P'
              AND (? = 'co' OR [Level] = ?)
            ORDER BY pkId ASC
        """, [bid, uid, stage, lvl_int])
        if pend_pk:
            DB.execute("""
                UPDATE BMS_BudgetApproval_Detail
                SET ApprovedStatus = ?, ApprovedRemark = ?, ApprovalDate = GETDATE(), isSubmit = 1
                WHERE pkId = ?
            """, [st, rem, pend_pk])
        else:
            DB.execute("""
                INSERT INTO BMS_BudgetApproval_Detail (fk_budgetId, ApprovedStatus, ApprovedRemark, fk_userId, ApprovalDate, isSubmit, [Level])
                VALUES (?, ?, ?, ?, GETDATE(), 1, ?)
            """, [bid, st, rem, uid, lvl_int])

        if stage == 'sanction_update' and new_amount is not None:
            amt_val = safe_float(new_amount, 0.0, 0.0)
            DB.execute("UPDATE BMS_Budget_Dtl SET SanctionAmount = ? WHERE fk_budgetID = ?", [amt_val, bid])
            DB.execute("UPDATE BMS_Budget_Scheme_Dtl SET TotalSanctionAmount = ? WHERE fk_budgetid = ?", [amt_val, bid])
            soe = DB.fetch_scalar("SELECT TOP 1 fk_budgetheadid FROM BMS_Budget_Dtl WHERE fk_budgetID = ?", [bid])
            DB.execute("INSERT INTO BMS_BudgetSanctionUpdate_dtl (fk_budgetID, fk_budgetheadid, Amount, UpdateDate, LetterNo) VALUES (?, ?, ?, GETDATE(), ?)",
                       [bid, soe, amt_val, safe_str(letter_no, 80)])
            return True, 'success', f'Sanction amount updated to Rs. {amt_val:,.2f} for Budget #{bid}.'

        if stage == 'sanction':
            DB.execute("UPDATE BMS_Budget_Mst SET IsSanction = ?, IsSanctionFinalize = ?, Status = ?, Reason = ? WHERE pk_budgetID = ?",
                       [1 if st == 'A' else 0, 1 if (st == 'A' and is_final_sanc) else 0, st, rem, bid])
            if st == 'A':
                DB.execute("UPDATE BMS_Budget_Dtl SET SanctionAmount = CASE WHEN ISNULL(SanctionAmount, 0) = 0 THEN ISNULL(NULLIF(ApprovReqAmount, 0), Amount) ELSE SanctionAmount END WHERE fk_budgetID = ?", [bid])
                DB.execute("UPDATE BMS_Budget_Scheme_Dtl SET TotalSanctionAmount = CASE WHEN ISNULL(TotalSanctionAmount, 0) = 0 THEN ISNULL(NULLIF(TotalApprovReqAmount, 0), TotalAmount) ELSE TotalSanctionAmount END WHERE fk_budgetid = ?", [bid])
                if next_sanc_uid and str(next_sanc_uid) != uid:
                    exists = DB.fetch_scalar("SELECT 1 FROM BMS_BudgetApproval_Detail WHERE fk_budgetId=? AND fk_userId=? AND [Level]=2 AND ApprovedStatus='P'", [bid, str(next_sanc_uid)])
                    if not exists:
                        DB.execute("INSERT INTO BMS_BudgetApproval_Detail (fk_budgetId, ApprovedStatus, fk_userId, isSubmit, [Level]) VALUES (?, 'P', ?, 0, 2)", [bid, str(next_sanc_uid)])
            return True, 'success', f"Budget #{bid} {'Sanctioned & Forwarded' if (st == 'A' and next_sanc_uid) else ('Sanctioned' if st == 'A' else 'Returned')} successfully."

        col_map = {
            'dept': 'IsApprove',
            'co': 'IsApprove',
            'aao': 'IsApproveAAO',
            'compt_cons': 'IsApproveComptrollerCons',
            'consolidated': 'IsApproveVC',
        }
        flag_col = col_map.get(stage, 'IsApprove')
        if st == 'R':
            DB.execute(f"UPDATE BMS_Budget_Mst SET {flag_col} = 0, IsSubmit = 0, Status = 'R', Reason = ? WHERE pk_budgetID = ?", [rem, bid])
        else:
            DB.execute(f"UPDATE BMS_Budget_Mst SET {flag_col} = 1, Status = 'A', Reason = ? WHERE pk_budgetID = ?", [rem, bid])
            DB.execute("UPDATE BMS_Budget_Dtl SET ApprovReqAmount = CASE WHEN ISNULL(ApprovReqAmount, 0) = 0 THEN Amount ELSE ApprovReqAmount END WHERE fk_budgetID = ?", [bid])
            DB.execute("UPDATE BMS_Budget_Scheme_Dtl SET TotalApprovReqAmount = CASE WHEN ISNULL(TotalApprovReqAmount, 0) = 0 THEN TotalAmount ELSE TotalApprovReqAmount END WHERE fk_budgetid = ?", [bid])
        return True, 'success', f"Budget #{bid} {'Approved' if st == 'A' else 'Rejected'} at {stage.upper()} level."

    @staticmethod
    def get_consolidated_budgets(filters, page=1, per_page=10):
        offset = max(0, (page - 1) * per_page)
        where, params = "WHERE 1=1", []
        if filters.get('fin_id'):
            where += " AND M.fk_finid = ?"
            params.append(filters['fin_id'])
        if filters.get('fund_id'):
            where += " AND M.fk_fundType = ?"
            params.append(filters['fund_id'])
        if filters.get('budget_type_id'):
            where += " AND M.fk_budgetType = ?"
            params.append(safe_int(filters['budget_type_id'], 1))
        total = DB.fetch_scalar(f"SELECT COUNT(*) FROM BMS_BudgetConsolidate_Mst M {where}", params) or 0
        rows = DB.fetch_all(f"""
            SELECT M.pk_budgetConsID AS id,
                   ISNULL(M.AutoBudgetCode, M.ManualBudgetCode) AS code,
                   CONVERT(VARCHAR(10), M.CreationDate, 103) AS creation_date,
                   ISNULL(CAST(YEAR(FY.date1) AS VARCHAR(4)) + '-' + CAST(YEAR(FY.date2) AS VARCHAR(4)), M.fk_finid) AS fin_year,
                   ISNULL(BT.Description, '') AS budget_type,
                   ISNULL(F.fundtype, '') AS fund_type,
                   ISNULL(H.Headcode, '') + ' - ' + ISNULL(H.HeadDescription, '') AS scheme_name,
                   ISNULL(SD.TotalRequestedAmount, 0) AS req_amt,
                   ISNULL(SD.TotalSanctionAmount, 0) AS sanc_amt,
                   ISNULL(M.IsApproveAAO, 0) AS is_aao,
                   ISNULL(M.IsApproveComptroller, 0) AS is_compt,
                   ISNULL(M.Status, '') AS status_txt
            FROM BMS_BudgetConsolidate_Mst M
            LEFT JOIN SAL_Financial_Year FY ON M.fk_finid = FY.pk_finid
            LEFT JOIN BMS_BudgetType BT ON M.fk_budgetType = BT.Pk_BudgetType
            LEFT JOIN fundtype_master F ON M.fk_fundType = F.pk_fundid
            OUTER APPLY (SELECT TOP 1 fk_anc, TotalRequestedAmount, TotalSanctionAmount FROM BMS_BudgetConsolidate_Scheme_Dtl WHERE fk_budgetConsID = M.pk_budgetConsID) SD
            LEFT JOIN Acct_HeadCode H ON SD.fk_anc = H.pk_anc
            {where}
            ORDER BY FY.date1 DESC, M.pk_budgetConsID DESC
            OFFSET {offset} ROWS FETCH NEXT {per_page} ROWS ONLY
        """, params)
        return rows, int(total)

    # ------------------------------------------------------------------
    # RE-APPROPRIATION, SUB-DEPT ALLOCATION & REALLOCATION (EXACT LIVE TABLES)
    #   - Budget Sub-Department Allocation (BMS_SubDeptAllocation.aspx):
    #       Table: BMS_SubDept_Allocation (separate table; 0 rows on live)
    #   - Budget Reallocation (BMS_BudgetReAllocation.aspx):
    #       Tables: BMS_BudgetReAppropriation_Mst + BMS_BudgetReAppropriation_Trn
    #       Filter: fk_finid = current FY, TransferType = 'A', fk_fromddoid = user DDO
    #   - Budget Reappropriation (BMS_ReAppropriateBudget.aspx):
    #       Tables: BMS_BudgetReAppropriation_Mst + BMS_BudgetReAppropriation_Trn
    #       Filter: fk_finid = current FY, TransferType = 'R'
    # ------------------------------------------------------------------
    @staticmethod
    def get_sub_dept_allocations(filters, page=1, per_page=10):
        offset = max(0, (page - 1) * per_page)
        where, params = "WHERE 1=1", []
        if filters.get('fin_id'):
            where += " AND A.Fk_FromFinId = ?"
            params.append(filters['fin_id'])
        if filters.get('from_ddo_id'):
            where += " AND A.Fk_FromDDOId = ?"
            params.append(filters['from_ddo_id'])
        elif filters.get('ddo_id'):
            where += " AND (A.Fk_FromDDOId = ? OR A.Fk_ToDDOId = ?)"
            params.extend([filters['ddo_id'], filters['ddo_id']])
        if filters.get('fund_id'):
            where += " AND A.Fk_FromFundId = ?"
            params.append(filters['fund_id'])
        total = DB.fetch_scalar(f"SELECT COUNT(*) FROM BMS_SubDept_Allocation A {where}", params) or 0
        rows = DB.fetch_all(f"""
            SELECT A.Pk_AllotedId AS id,
                   A.Allotment_No AS allotment_no,
                   CONVERT(VARCHAR(10), ISNULL(A.Allotment_Date, A.CreateDate), 103) AS entry_date,
                   ISNULL(CAST(YEAR(FY.date1) AS VARCHAR(4)) + ' - ' + CAST(YEAR(FY.date2) AS VARCHAR(4)), A.Fk_FromFinId) AS fin_year,
                   ISNULL(FD.Description, A.Fk_FromDDOId) AS from_ddo,
                   ISNULL(TD.Description, A.Fk_ToDDOId) AS to_ddo,
                   ISNULL(FF.fundtype, '') AS from_fund_type,
                   ISNULL(TF.fundtype, ISNULL(FF.fundtype, '')) AS to_fund_type,
                   ISNULL(FSEC.Description, '-') AS from_sector,
                   ISNULL(TSEC.Description, '-') AS to_sector,
                   ISNULL(FH.Headcode, '') + CASE WHEN ISNULL(FH.HeadDescription, '') <> '' THEN ' / ' + FH.HeadDescription ELSE '' END AS from_scheme,
                   ISNULL(TH.Headcode, '') + CASE WHEN ISNULL(TH.HeadDescription, '') <> '' THEN ' / ' + TH.HeadDescription ELSE '' END AS to_scheme,
                   ISNULL(FS.Description, '-') AS from_soe,
                   ISNULL(TS.Description, '-') AS to_soe,
                   ISNULL(A.Total_Amt, 0) AS amount,
                   ISNULL(A.Reason, '') AS reason,
                   'SUBDEPT' AS transfer_type
            FROM BMS_SubDept_Allocation A
            LEFT JOIN SAL_Financial_Year FY ON A.Fk_FromFinId = FY.pk_finid
            LEFT JOIN DDO_Mst FD ON A.Fk_FromDDOId = FD.pk_ddoid
            LEFT JOIN DDO_Mst TD ON A.Fk_ToDDOId = TD.pk_ddoid
            LEFT JOIN fundtype_master FF ON A.Fk_FromFundId = FF.pk_fundid
            LEFT JOIN fundtype_master TF ON A.Fk_ToFundId = TF.pk_fundid
            LEFT JOIN BMS_Sector_Mst FSEC ON A.Fk_FromSectorId = FSEC.Pk_SectorId
            LEFT JOIN BMS_Sector_Mst TSEC ON A.Fk_ToSectorId = TSEC.Pk_SectorId
            LEFT JOIN Acct_HeadCode FH ON A.Fk_FromAnc = FH.pk_anc
            LEFT JOIN Acct_HeadCode TH ON A.Fk_ToAnc = TH.pk_anc
            LEFT JOIN BMS_BudgetHead_Mst FS ON A.Fk_FromSOE = FS.Pk_BudgetHeadId
            LEFT JOIN BMS_BudgetHead_Mst TS ON A.Fk_ToSOE = TS.Pk_BudgetHeadId
            {where}
            ORDER BY ISNULL(A.Allotment_Date, A.CreateDate) DESC, A.Pk_AllotedId DESC
            OFFSET {offset} ROWS FETCH NEXT {per_page} ROWS ONLY
        """, params)
        return rows, int(total)

    @staticmethod
    def get_sanctioned_budget_soes(fin_id, ddo_id, fund_id, sector_id, anc_id):
        """
        Exact live CREATE query for BMS_SubDeptAllocation / BMS_BudgetReAllocation / BMS_ReAppropriateBudget:
        Returns distinct SOEs from BMS_Budget_Dtl ONLY when a finalized sanctioned budget exists
        (IsSubmit=1, IsApprove=1, IsSanction=1, IsSanctionFinalize=1, fk_budgetType IN (1, 3)).
        """
        fid = safe_str(fin_id, 15)
        did = safe_str(ddo_id, 15)
        fnd = safe_str(fund_id, 15)
        sec = safe_int(sector_id, 0)
        anc = safe_int(anc_id, 0)
        if not (fid and did and fnd and sec and anc):
            return []
        return DB.fetch_all("""
            SELECT DISTINCT BH.Pk_BudgetHeadId AS id, LTRIM(RTRIM(ISNULL(BH.Description, ''))) AS name
            FROM BMS_Budget_Mst M
            INNER JOIN BMS_Budget_Scheme_Dtl SD ON SD.fk_budgetid = M.pk_budgetID
            INNER JOIN BMS_Budget_Dtl DT ON DT.fk_budgetID = M.pk_budgetID
            INNER JOIN BMS_BudgetHead_Mst BH ON DT.fk_budgetheadid = BH.Pk_BudgetHeadId
            WHERE M.fk_finid = ? AND M.fk_ddoID = ? AND M.fk_fundType = ?
              AND M.fk_SectorID = ? AND SD.fk_anc = ?
              AND ISNULL(M.fk_budgetcatid, 2) = 2
              AND M.fk_budgetType IN (1, 3)
              AND ISNULL(M.IsSubmit, 0) = 1
              AND ISNULL(M.IsApprove, 0) = 1
              AND ISNULL(M.IsSanction, 0) = 1
              AND ISNULL(M.IsSanctionFinalize, 0) = 1
            ORDER BY BH.Pk_BudgetHeadId ASC
        """, [fid, did, fnd, sec, anc])

    @staticmethod
    def get_expenditure_soes():
        """Exact 35 Expenditure SOEs ordered by Pk_BudgetHeadId ASC matching live BMS_ReAppropriateBudget.aspx."""
        return DB.fetch_all("""
            SELECT H.Pk_BudgetHeadId AS id, LTRIM(RTRIM(ISNULL(H.Description, ''))) AS name
            FROM BMS_BudgetHead_Mst H
            LEFT JOIN BMS_BudgetGroup_Mst G ON H.Fk_budgetgroupid = G.Pk_groupid
            WHERE ISNULL(G.fk_budgetcatid, 2) = 2
            ORDER BY H.Pk_BudgetHeadId ASC
        """)

    @staticmethod
    def get_soe_budget_balance(fin_id, ddo_id, fund_id, sector_id, anc_id, soe_id):
        """
        Exact replica of live dbo.Acct_GetBudget_Summary for Alloted Amount & Balance Amount:
          Alloted = dbo.GetBudgetOfBudgetHead(fin_id, ddo_id, fund_id, sector_id, anc_id, 2, soe_id, GETDATE())
          Balance = Alloted - ActualBills - TransferredInBills + ExpTransferIn - ExpTransferOut - SubDeptAllocOut - UnbilledProvisions
        """
        fid = safe_str(fin_id, 15)
        did = safe_str(ddo_id, 15)
        fnd = safe_str(fund_id, 15)
        sec = safe_int(sector_id, 0)
        anc = safe_int(anc_id, 0)
        soe = safe_int(soe_id, 0)
        if not (fid and did and fnd and sec and anc and soe):
            return {'alloted': 0.0, 'balance': 0.0}
        try:
            alloted = float(DB.fetch_scalar(
                "SELECT ISNULL(dbo.GetBudgetOfBudgetHead(?, ?, ?, ?, ?, '2', ?, GETDATE()), 0)",
                [fid, did, fnd, str(sec), str(anc), str(soe)],
            ) or 0.0)
        except Exception:
            alloted = float(DB.fetch_scalar("""
                SELECT ISNULL(SUM(ISNULL(DT.ReAppropriateAmount, ISNULL(DT.SanctionAmount, 0))), 0)
                FROM BMS_Budget_Mst M
                INNER JOIN BMS_Budget_Scheme_Dtl SD ON SD.fk_budgetid = M.pk_budgetID
                INNER JOIN BMS_Budget_Dtl DT ON DT.fk_budgetID = M.pk_budgetID
                WHERE M.fk_finid = ? AND M.fk_ddoID = ? AND M.fk_fundType = ?
                  AND M.fk_SectorID = ? AND SD.fk_anc = ? AND DT.fk_budgetheadid = ?
                  AND M.fk_budgetType = 1 AND ISNULL(M.IsSanction, 0) = 1
            """, [fid, did, fnd, sec, anc, soe]) or 0.0)

        try:
            bills = float(DB.fetch_scalar("""
                SELECT ISNULL(SUM(dbo.Acct_GetActual_BillAmount(B.Pk_BillId, T.Fk_BudgetHeadId)), 0)
                FROM Acct_Bill_Master B
                INNER JOIN Acct_BillBudgetHead_Trn T ON B.Pk_BillId = T.fk_billId
                WHERE B.Fk_FinId = ? AND B.Fk_ddoId = ? AND B.Fk_SectorId = ?
                  AND B.Fk_FundId = ? AND B.Fk_Anc = ? AND T.Fk_BudgetHeadId = ?
                  AND ISNULL(B.IsReject, 0) <> 1 AND ISNULL(B.IsBillTransfer, 0) = 0
            """, [fid, did, sec, fnd, anc, soe]) or 0.0)
        except Exception:
            bills = float(DB.fetch_scalar("""
                SELECT ISNULL(SUM(ISNULL(T.Amount, 0)), 0)
                FROM Acct_Bill_Master B
                INNER JOIN Acct_BillBudgetHead_Trn T ON B.Pk_BillId = T.fk_billId
                WHERE B.Fk_FinId = ? AND B.Fk_ddoId = ? AND B.Fk_SectorId = ?
                  AND B.Fk_FundId = ? AND B.Fk_Anc = ? AND T.Fk_BudgetHeadId = ?
                  AND ISNULL(B.IsReject, 0) <> 1 AND ISNULL(B.IsBillTransfer, 0) = 0
            """, [fid, did, sec, fnd, anc, soe]) or 0.0)

        tf_in = exp_in = exp_out = sub_out = prov = 0.0
        try:
            tf_in = float(DB.fetch_scalar("""
                SELECT ISNULL(SUM(ISNULL(B.BillAmount, 0)), 0)
                FROM Acct_Bill_Master B
                INNER JOIN Acct_BillBudgetHead_Trn T ON B.Pk_BillId = T.fk_billId
                INNER JOIN Acct_TransferBill_Trn TB ON TB.Fk_billId = B.Pk_BillId
                INNER JOIN Acct_TransferBill_Mst TM ON TM.Pk_TransferId = TB.Fk_TransferId
                WHERE TM.Fk_ToddoId = ? AND TM.Fk_ToSectorId = ? AND TM.Fk_ToFundId = ?
                  AND TM.Fk_ToAnc = ? AND TM.Fk_ToSOE = ? AND TM.Fk_ToFinId = ?
                  AND B.Fk_BillTypeId NOT IN (2, 5, 6) AND ISNULL(TM.IsFinalApprove, 0) = 1
            """, [did, sec, fnd, anc, soe, fid]) or 0.0)
            exp_in = float(DB.fetch_scalar("""
                SELECT ISNULL(SUM(ISNULL(B.BillAmount, 0)), 0)
                FROM Acct_Bill_Master B
                INNER JOIN Acct_Expenditure_Transfer TM ON TM.Fk_BillId = B.Pk_BillId
                WHERE TM.Fk_ToDDOId = ? AND TM.Fk_ToSectorId = ? AND TM.Fk_ToFundId = ?
                  AND TM.Fk_ToAnc = ? AND TM.Fk_ToSOE = ? AND TM.Fk_ToFinId = ?
                  AND B.Fk_BillTypeId = 30 AND ISNULL(TM.IsFinalApprove, 0) = 1
            """, [did, sec, fnd, anc, soe, fid]) or 0.0)
            exp_out = float(DB.fetch_scalar("""
                SELECT ISNULL(SUM(ISNULL(B.BillAmount, 0)), 0)
                FROM Acct_Bill_Master B
                INNER JOIN Acct_Expenditure_Transfer TM ON TM.Fk_BillId = B.Pk_BillId
                WHERE TM.Fk_FromDDOId = ? AND TM.Fk_FromSectorId = ? AND TM.Fk_FromFundId = ?
                  AND TM.Fk_FromAnc = ? AND TM.Fk_FromSOE = ? AND TM.Fk_FromFinId = ?
                  AND B.Fk_BillTypeId = 30 AND ISNULL(TM.IsFinalApprove, 0) = 1
            """, [did, sec, fnd, anc, soe, fid]) or 0.0)
            sub_out = float(DB.fetch_scalar("""
                SELECT ISNULL(SUM(ISNULL(M.Total_Amt, 0)), 0)
                FROM BMS_SubDept_Allocation M
                WHERE M.Fk_FromFinId = ? AND M.Fk_FromDDOId = ? AND M.Fk_FromFundId = ?
                  AND M.Fk_FromSectorId = ? AND M.Fk_FromAnc = ? AND M.Fk_FromSOE = ?
            """, [fid, did, fnd, sec, anc, soe]) or 0.0)
            prov = float(DB.fetch_scalar("""
                SELECT ISNULL(SUM(ISNULL(Amount, 0)), 0)
                FROM Acct_Expenditure_Provision
                WHERE fk_ddoId = ? AND fk_anc = ? AND fk_fundTypeId = ?
                  AND fk_finId = ? AND fk_budgetHeadId = ?
                  AND pkid NOT IN (SELECT ISNULL(fk_provisionId, 0) FROM Acct_Bill_Master WHERE ISNULL(IsReject, 0) <> 1)
            """, [did, anc, fnd, fid, soe]) or 0.0)
        except Exception:
            pass

        balance = alloted - bills - tf_in + exp_in - exp_out - sub_out - prov
        return {'alloted': round(alloted, 2), 'balance': round(balance, 2)}

    @staticmethod
    def _adjust_budget_dtl_reapp(fin_id, ddo_id, fund_id, sec_id, anc_id, soe_id, delta_amt):
        """Update BMS_Budget_Dtl.ReAppropriateAmount (matching live BMS_ReAppropriateBudget/ReAllocation behavior)."""
        bid = DB.fetch_scalar("""
            SELECT TOP 1 M.pk_budgetID
            FROM BMS_Budget_Mst M
            INNER JOIN BMS_Budget_Scheme_Dtl SD ON SD.fk_budgetid = M.pk_budgetID
            WHERE M.fk_finid = ? AND M.fk_ddoID = ? AND M.fk_fundType = ?
              AND M.fk_SectorID = ? AND SD.fk_anc = ?
              AND ISNULL(M.fk_budgetcatid, 2) = 2
              AND M.fk_budgetType IN (3, 1)
              AND ISNULL(M.IsSanction, 0) = 1
            ORDER BY CASE WHEN M.fk_budgetType = 3 THEN 0 ELSE 1 END, M.pk_budgetID DESC
        """, [fin_id, ddo_id, fund_id, sec_id, anc_id])
        if not bid:
            return
        dtl = DB.fetch_one(
            "SELECT pk_BudgetDtlID, SanctionAmount, ReAppropriateAmount FROM BMS_Budget_Dtl WHERE fk_budgetID = ? AND fk_budgetheadid = ?",
            [bid, soe_id],
        )
        if dtl:
            base = float(dtl['ReAppropriateAmount'] if dtl['ReAppropriateAmount'] is not None else (dtl['SanctionAmount'] or 0.0))
            new_val = round(base + float(delta_amt), 2)
            DB.execute("UPDATE BMS_Budget_Dtl SET ReAppropriateAmount = ? WHERE pk_BudgetDtlID = ?", [new_val, dtl['pk_BudgetDtlID']])
        else:
            DB.execute("""
                INSERT INTO BMS_Budget_Dtl (fk_budgetID, fk_budgetheadid, Amount, ApprovReqAmount, SanctionAmount, ReAppropriateAmount)
                VALUES (?, ?, 0, 0, 0, ?)
            """, [bid, soe_id, round(float(delta_amt), 2)])

    @staticmethod
    def save_sub_dept_allocation(data, user_id, loc_id='', enforce_ddo_id=None):
        fin_id = safe_str(data.get('fin_id') or data.get('fin_id_hid'), 15)
        from_ddo = safe_str(data.get('from_ddo_id') or data.get('from_ddo_id_hid'), 15)
        if enforce_ddo_id and from_ddo and from_ddo != safe_str(enforce_ddo_id, 15):
            return False, 'Unauthorized: You can only allocate from your own Department.'
        if enforce_ddo_id:
            from_ddo = safe_str(enforce_ddo_id, 15)
        to_ddo = safe_str(data.get('to_ddo_id') or data.get('to_ddo_id_hid'), 15)
        fund_id = safe_str(data.get('fund_id') or data.get('fund_id_hid'), 15)
        to_fund_id = safe_str(data.get('to_fund_id') or data.get('to_fund_id_hid'), 15) or fund_id
        sec_id = safe_int(data.get('sector_id') or data.get('sector_id_hid'), 0)
        to_sec_id = safe_int(data.get('to_sector_id') or data.get('to_sector_id_hid'), 0)
        anc_id = safe_int(data.get('anc_id') or data.get('anc_id_hid'), 0)
        to_anc_id = safe_int(data.get('to_anc_id') or data.get('to_anc_id_hid'), 0)
        from_soe = safe_int(data.get('from_soe_id'), 0)
        to_soe = safe_int(data.get('to_soe_id'), 0)
        amt = safe_float(data.get('amount'), 0.0, 0.0, 1e12)
        reason = safe_str(data.get('reason'), 500)
        allot_no = safe_str(data.get('allotment_no'), 50)
        entry_dt = safe_date_iso(data.get('entry_date')) or datetime.now().strftime('%Y-%m-%d')
        if not (fin_id and from_ddo and to_ddo and fund_id and to_fund_id and sec_id and to_sec_id and anc_id and to_anc_id and from_soe and to_soe and amt > 0 and reason and allot_no):
            return False, 'All mandatory From/To fields, SOEs, positive Amount, Allotment No., and Reason are required.'
        from_soes = BudgetManagementModel.get_sanctioned_budget_soes(fin_id, from_ddo, fund_id, sec_id, anc_id)
        if not from_soes or from_soe not in {int(s['id']) for s in from_soes}:
            return False, 'No Record Found To Reallocate !'
        to_soes = BudgetManagementModel.get_sanctioned_budget_soes(fin_id, to_ddo, to_fund_id, to_sec_id, to_anc_id)
        if not to_soes or to_soe not in {int(s['id']) for s in to_soes}:
            return False, 'No finalized sanctioned budget found for the selected To Sub-Department / Scheme / SOE.'
        bal_info = BudgetManagementModel.get_soe_budget_balance(fin_id, from_ddo, fund_id, sec_id, anc_id, from_soe)
        if amt > bal_info['balance'] + 0.005:
            return False, f"Allocation amount ({amt:.2f}) exceeds available Balance Amount ({bal_info['balance']:.2f})."
        uid = safe_str(user_id, 15) or 'LU-1'
        did = BudgetManagementModel._get_date_id()
        eff_loc = safe_str(loc_id, 15)
        if not eff_loc and user_id:
            eff_loc = DB.fetch_scalar("""
                SELECT TOP 1 E.fk_locid
                FROM UM_Users_Mst U
                INNER JOIN SAL_Employee_Mst E ON U.fk_empId = E.pk_empid
                WHERE U.pk_userId = ? AND ISNULL(E.fk_locid, '') <> ''
            """, [uid]) or ''
        if not eff_loc:
            eff_loc = DB.fetch_scalar("SELECT TOP 1 pk_locid FROM Location_Mst") or 'VC-1'
        bd_id = DB.fetch_scalar("""
            SELECT TOP 1 DT.pk_BudgetDtlID
            FROM BMS_Budget_Mst M
            INNER JOIN BMS_Budget_Scheme_Dtl SD ON SD.fk_budgetid = M.pk_budgetID
            INNER JOIN BMS_Budget_Dtl DT ON DT.fk_budgetID = M.pk_budgetID
            WHERE M.fk_finid = ? AND M.fk_ddoID = ? AND M.fk_fundType = ?
              AND M.fk_SectorID = ? AND SD.fk_anc = ? AND DT.fk_budgetheadid = ?
              AND ISNULL(M.fk_budgetcatid, 2) = 2
              AND ISNULL(M.IsSanction, 0) = 1 AND ISNULL(M.IsSanctionFinalize, 0) = 1
            ORDER BY M.pk_budgetID DESC
        """, [fin_id, from_ddo, fund_id, sec_id, anc_id, from_soe])
        DB.execute("""
            INSERT INTO BMS_SubDept_Allocation
                (Allotment_No, Fk_LocId, Fk_FromFundId, Fk_FromFinId, Fk_FromSectorId, Fk_FromAnc, Fk_FromDDOId, Fk_FromSOE,
                 Fk_ToFundId, Fk_ToFinId, Fk_ToSectorId, Fk_ToAnc, Fk_ToDDOId, Fk_ToSOE,
                 Reason, Fk_InsUserID, Fk_UpdUserID, Fk_InsDateID, Fk_UpdDateID,
                 Allotment_Date, Total_Amt, CreateDate, fk_budgetDtlID)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, GETDATE(), ?)
        """, [allot_no, eff_loc, fund_id, fin_id, sec_id, anc_id, from_ddo, from_soe,
              to_fund_id, fin_id, to_sec_id, to_anc_id, to_ddo, to_soe,
              reason, uid, uid, did, did, entry_dt, amt, bd_id])
        return True, f'Budget Sub-Department Allocation ({allot_no}) of Rs. {amt:,.2f} saved successfully.'

    @staticmethod
    def get_reappropriations(filters, transfer_mode='reapp', page=1, per_page=10):
        if transfer_mode == 'subdept':
            return BudgetManagementModel.get_sub_dept_allocations(filters, page=page, per_page=per_page)
        offset = max(0, (page - 1) * per_page)
        where, params = "WHERE 1=1", []
        if filters.get('fin_id'):
            where += " AND M.fk_finid = ?"
            params.append(filters['fin_id'])
        if filters.get('from_ddo_id'):
            where += " AND M.fk_fromddoid = ?"
            params.append(filters['from_ddo_id'])
        elif filters.get('ddo_id'):
            where += " AND (M.fk_fromddoid = ? OR M.fk_toddoid = ?)"
            params.extend([filters['ddo_id'], filters['ddo_id']])
        if filters.get('fund_id'):
            where += " AND M.fk_fundid = ?"
            params.append(filters['fund_id'])
        if transfer_mode == 'realloc':
            where += " AND UPPER(LTRIM(RTRIM(ISNULL(M.TransferType, '')))) = 'A'"
            order_by = "ORDER BY M.CreationDate DESC, FS.Description ASC, M.Pk_ReAppID ASC"
            scheme_sep = "' / '"
        else:
            where += " AND UPPER(LTRIM(RTRIM(ISNULL(M.TransferType, '')))) = 'R'"
            order_by = "ORDER BY M.Pk_ReAppID ASC"
            scheme_sep = "'/'"
        total = DB.fetch_scalar(f"""
            SELECT COUNT(*)
            FROM BMS_BudgetReAppropriation_Mst M
            INNER JOIN BMS_BudgetReAppropriation_Trn T ON T.Fk_ReAppID = M.Pk_ReAppID
            {where}
        """, params) or 0
        rows = DB.fetch_all(f"""
            SELECT M.Pk_ReAppID AS id,
                   CONVERT(VARCHAR(10), M.CreationDate, 103) AS entry_date,
                   ISNULL(CAST(YEAR(FY.date1) AS VARCHAR(4)) + ' - ' + CAST(YEAR(FY.date2) AS VARCHAR(4)), M.fk_finid) AS fin_year,
                   ISNULL(FD.Description, M.fk_fromddoid) AS from_ddo,
                   ISNULL(TD.Description, M.fk_toddoid) AS to_ddo,
                   ISNULL(FF.fundtype, '') AS from_fund_type,
                   ISNULL(TF.fundtype, ISNULL(FF.fundtype, '')) AS to_fund_type,
                   ISNULL(FSEC.Description, '-') AS from_sector,
                   ISNULL(TSEC.Description, ISNULL(FSEC.Description, '-')) AS to_sector,
                   ISNULL(FH.Headcode, '') + CASE WHEN ISNULL(FH.HeadDescription, '') <> '' THEN {scheme_sep} + FH.HeadDescription ELSE '' END AS from_scheme,
                   ISNULL(TH.Headcode, ISNULL(FH.Headcode, '')) + CASE WHEN ISNULL(TH.HeadDescription, ISNULL(FH.HeadDescription, '')) <> '' THEN {scheme_sep} + ISNULL(TH.HeadDescription, FH.HeadDescription) ELSE '' END AS to_scheme,
                   ISNULL(FS.Description, '-') AS from_soe,
                   ISNULL(TS.Description, '-') AS to_soe,
                   ISNULL(T.Amount, 0) AS amount,
                   ISNULL(M.Reason, '') AS reason,
                   ISNULL(M.TransferType, '') AS transfer_type
            FROM BMS_BudgetReAppropriation_Mst M
            INNER JOIN BMS_BudgetReAppropriation_Trn T ON T.Fk_ReAppID = M.Pk_ReAppID
            LEFT JOIN SAL_Financial_Year FY ON M.fk_finid = FY.pk_finid
            LEFT JOIN DDO_Mst FD ON M.fk_fromddoid = FD.pk_ddoid
            LEFT JOIN DDO_Mst TD ON M.fk_toddoid = TD.pk_ddoid
            LEFT JOIN fundtype_master FF ON M.fk_fundid = FF.pk_fundid
            LEFT JOIN fundtype_master TF ON M.fk_Tofundid = TF.pk_fundid
            LEFT JOIN BMS_Sector_Mst FSEC ON M.fk_sectorid = FSEC.Pk_SectorId
            LEFT JOIN BMS_Sector_Mst TSEC ON M.fk_Tosectorid = TSEC.Pk_SectorId
            LEFT JOIN Acct_HeadCode FH ON M.fk_anc = FH.pk_anc
            LEFT JOIN Acct_HeadCode TH ON M.To_Fk_anc = TH.pk_anc
            LEFT JOIN BMS_BudgetHead_Mst FS ON T.fk_frombudgetheadid = FS.Pk_BudgetHeadId
            LEFT JOIN BMS_BudgetHead_Mst TS ON T.fk_tobudgetheadid = TS.Pk_BudgetHeadId
            {where}
            {order_by}
            OFFSET {offset} ROWS FETCH NEXT {per_page} ROWS ONLY
        """, params)
        return rows, int(total)

    @staticmethod
    def save_reappropriation(data, user_id, transfer_type='Reappropriation', enforce_ddo_id=None):
        fin_id = safe_str(data.get('fin_id') or data.get('fin_id_hid'), 15)
        from_ddo = safe_str(data.get('from_ddo_id') or data.get('from_ddo_id_hid'), 15)
        if enforce_ddo_id and from_ddo and from_ddo != safe_str(enforce_ddo_id, 15):
            return False, 'Unauthorized: You can only transfer from your own Department.'
        if enforce_ddo_id:
            from_ddo = safe_str(enforce_ddo_id, 15)
        to_ddo = safe_str(data.get('to_ddo_id') or data.get('to_ddo_id_hid'), 15) or from_ddo
        fund_id = safe_str(data.get('fund_id') or data.get('fund_id_hid'), 15)
        to_fund_id = safe_str(data.get('to_fund_id') or data.get('to_fund_id_hid'), 15) or fund_id
        sec_id = safe_int(data.get('sector_id') or data.get('sector_id_hid'), 1) or 1
        to_sec_id = safe_int(data.get('to_sector_id') or data.get('to_sector_id_hid'), 0) or sec_id
        anc_id = safe_int(data.get('anc_id') or data.get('anc_id_hid'), 0)
        to_anc_id = safe_int(data.get('to_anc_id') or data.get('to_anc_id_hid'), 0) or anc_id
        from_soe = safe_int(data.get('from_soe_id'), 0)
        to_soe = safe_int(data.get('to_soe_id'), 0)
        amt = safe_float(data.get('amount'), 0.0, 0.0, 1e12)
        reason = safe_str(data.get('reason'), 255)
        entry_dt = safe_date_iso(data.get('entry_date')) or datetime.now().strftime('%Y-%m-%d')
        tt_raw = (transfer_type or 'R').strip().upper()
        tt_code = 'A' if (tt_raw == 'A' or 'REALLOC' in tt_raw or 'ALLOC' in tt_raw) else 'R'
        if not (fin_id and from_ddo and fund_id and anc_id and from_soe and to_soe and amt > 0 and reason):
            return False, 'Financial Year, Fund Type, Department, Scheme, From/To SOE, positive Amount, and Reason are required.'
        if tt_code == 'R' and from_soe == to_soe:
            return False, 'From SOE and To SOE cannot be the same for Budget Reappropriation.'
        if (from_ddo == to_ddo and fund_id == to_fund_id and sec_id == to_sec_id and anc_id == to_anc_id and from_soe == to_soe):
            return False, 'Source and Destination budget heads cannot be identical.'
        from_soes = BudgetManagementModel.get_sanctioned_budget_soes(fin_id, from_ddo, fund_id, sec_id, anc_id)
        if not from_soes or from_soe not in {int(s['id']) for s in from_soes}:
            return False, 'No Record Found To Reallocate !' if tt_code == 'A' else 'No Record Found To Reappropriate !'
        to_soes = BudgetManagementModel.get_sanctioned_budget_soes(fin_id, to_ddo, to_fund_id, to_sec_id, to_anc_id)
        if not to_soes or to_soe not in {int(s['id']) for s in to_soes}:
            return False, 'No finalized sanctioned budget found for the selected destination Sub-Department / Scheme / SOE.'
        bal_info = BudgetManagementModel.get_soe_budget_balance(fin_id, from_ddo, fund_id, sec_id, anc_id, from_soe)
        if amt > bal_info['balance'] + 0.005:
            return False, f"Transfer amount ({amt:.2f}) exceeds available Balance Amount ({bal_info['balance']:.2f})."
        uid = safe_str(user_id, 15) or 'LU-1'
        did = BudgetManagementModel._get_date_id()
        DB.execute("""
            INSERT INTO BMS_BudgetReAppropriation_Mst
                (fk_finid, fk_fundid, fk_sectorid, fk_anc, fk_fromddoid, fk_toddoid, fk_budgetcatid, Reason,
                 fk_InsUserId, fk_UpdUserId, fk_InsDateId, fk_UpdDateId, CreationDate, fk_Tofundid, fk_Tosectorid, To_Fk_anc, TransferType)
            VALUES (?, ?, ?, ?, ?, ?, 2, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """, [fin_id, fund_id, sec_id, anc_id, from_ddo, to_ddo, reason, uid, uid, did, did, entry_dt, to_fund_id, to_sec_id, to_anc_id, tt_code])
        rid = DB.fetch_scalar("SELECT MAX(Pk_ReAppID) FROM BMS_BudgetReAppropriation_Mst WHERE fk_fromddoid = ? AND fk_finid = ?", [from_ddo, fin_id])
        if rid:
            DB.execute("INSERT INTO BMS_BudgetReAppropriation_Trn (Fk_ReAppID, fk_frombudgetheadid, fk_tobudgetheadid, Amount) VALUES (?, ?, ?, ?)",
                       [rid, from_soe, to_soe, amt])
        # Sync BMS_Budget_Dtl.ReAppropriateAmount on From (-amt) and To (+amt), matching live ERP
        BudgetManagementModel._adjust_budget_dtl_reapp(fin_id, from_ddo, fund_id, sec_id, anc_id, from_soe, -amt)
        BudgetManagementModel._adjust_budget_dtl_reapp(fin_id, to_ddo, to_fund_id, to_sec_id, to_anc_id, to_soe, +amt)
        label = 'Budget Reallocation' if tt_code == 'A' else 'Budget Reappropriation'
        return True, f'{label} of Rs. {amt:,.2f} saved successfully.'

    # ------------------------------------------------------------------
    # ALL 14 BUDGET REPORTS (LIVE CASCADES, BM10 WORKSHEET, 39-COL PIVOT)
    # ------------------------------------------------------------------
    @staticmethod
    def get_ddo_cascaded_soes(ddo_id='', fin_id='', fund_id='', sector_id=0, anc_id=0):
        """Exact live Scheme -> SOE alphabetical cascade for Budget Control Register."""
        sec = safe_int(sector_id, 0)
        anc = safe_int(anc_id, 0)
        if not (ddo_id and anc):
            return []
        where = "WHERE M.fk_ddoID = ? AND SD.fk_anc = ? AND ISNULL(M.fk_budgetcatid, 2) = 2"
        params = [ddo_id, anc]
        if fin_id:
            where += " AND M.fk_finid = ?"
            params.append(fin_id)
        if fund_id:
            where += " AND M.fk_fundType = ?"
            params.append(fund_id)
        if sec:
            where += " AND M.fk_SectorID = ?"
            params.append(sec)
        rows = DB.fetch_all(f"""
            SELECT DISTINCT BH.Pk_BudgetHeadId AS id, LTRIM(RTRIM(ISNULL(BH.Description, ''))) AS name
            FROM BMS_Budget_Mst M
            INNER JOIN BMS_Budget_Scheme_Dtl SD ON SD.fk_budgetid = M.pk_budgetID
            INNER JOIN BMS_Budget_Dtl DT ON DT.fk_budgetID = M.pk_budgetID
            INNER JOIN BMS_BudgetHead_Mst BH ON DT.fk_budgetheadid = BH.Pk_BudgetHeadId
            {where}
            ORDER BY LTRIM(RTRIM(ISNULL(BH.Description, ''))) ASC
        """, params)
        if rows:
            return rows
        w2 = "WHERE M.fk_ddoid = ? AND M.fk_anc = ? AND ISNULL(M.fk_budgetcatid, 2) = 2"
        p2 = [ddo_id, anc]
        if sec:
            w2 += " AND M.fk_sectorid = ?"
            p2.append(sec)
        return DB.fetch_all(f"""
            SELECT DISTINCT BH.Pk_BudgetHeadId AS id, LTRIM(RTRIM(ISNULL(BH.Description, ''))) AS name
            FROM BMS_DDOBudgetHeadMapp_Mst M
            INNER JOIN BMS_DDOBudgetHeadMapp_Trn T ON T.fk_mapid = M.Pk_MappId
            INNER JOIN BMS_BudgetHead_Mst BH ON T.fk_budgetheadid = BH.Pk_BudgetHeadId
            {w2}
            ORDER BY LTRIM(RTRIM(ISNULL(BH.Description, ''))) ASC
        """, p2)

    @staticmethod
    def get_fund_types_by_category(fund_cat_id=''):
        cid = safe_int(fund_cat_id, 0)
        if cid:
            return DB.fetch_all(
                "SELECT pk_fundid AS id, fundtype AS name FROM fundtype_master WHERE fk_fundcatid = ? ORDER BY fundtype ASC",
                [cid],
            )
        return DB.fetch_all("SELECT pk_fundid AS id, fundtype AS name FROM fundtype_master ORDER BY fundtype ASC")

    @staticmethod
    def get_ddo_departments(ddo_id=''):
        if ddo_id:
            rows = DB.fetch_all("""
                SELECT DISTINCT DP.pk_deptid AS id, DP.description AS name
                FROM Sal_DDO_Dept_Map_Mst M
                INNER JOIN Sal_DDO_Dept_Map_Dtl D ON D.fk_ddmid = M.pk_ddmid
                INNER JOIN Department_Mst DP ON D.fk_deptid = DP.pk_deptid
                WHERE M.fk_ddoid = ? AND ISNULL(DP.description, '') <> ''
                ORDER BY DP.description ASC
            """, [ddo_id])
            if rows:
                return rows
            rows = DB.fetch_all("""
                SELECT DISTINCT DP.pk_deptid AS id, DP.description AS name
                FROM Department_Mst DP
                WHERE DP.pk_deptid IN (
                    SELECT fk_deptid FROM SAL_Employee_Mst WHERE fk_ddoid = ? AND fk_deptid IS NOT NULL
                    UNION
                    SELECT fk_deptid FROM BMS_Bm10_Mst WHERE FK_ddoid = ? AND fk_deptid IS NOT NULL
                )
                ORDER BY DP.description ASC
            """, [ddo_id, ddo_id])
            if rows:
                return rows
        return DB.fetch_all("SELECT pk_deptid AS id, description AS name FROM Department_Mst WHERE ISNULL(description,'')<>'' ORDER BY description ASC")

    @staticmethod
    def get_bm10_worksheet(fin_id='', ddo_id='', dept_id='', anc_id=0, consolidated=False):
        from decimal import Decimal, ROUND_HALF_UP

        def _r10(v):
            return float((Decimal(str(float(v or 0.0))) / Decimal('10')).quantize(Decimal('1'), rounding=ROUND_HALF_UP) * Decimal('10'))

        def _r100(v):
            return float((Decimal(str(float(v or 0.0))) / Decimal('100')).quantize(Decimal('1'), rounding=ROUND_HALF_UP) * Decimal('100'))

        anc = safe_int(anc_id, 0)
        mst = None
        rows = []
        if consolidated:
            where, params = "WHERE 1=1", []
            if fin_id:
                where += " AND M.fk_finid = ?"
                params.append(fin_id)
            if ddo_id:
                where += " AND M.FK_ddoid = ?"
                params.append(ddo_id)
            if dept_id:
                where += " AND M.fk_deptid = ?"
                params.append(dept_id)
            if anc:
                where += " AND M.Fk_ancid = ?"
                params.append(anc)
            rows = DB.fetch_all(f"""
                SELECT TOP 5000 DT.pk_GADetail AS id,
                       ISNULL(DS.designation, ISNULL(CAST(DT.fk_desgid AS VARCHAR(30)), '')) AS post_name,
                       ISNULL(E.empname, '') AS official_name,
                       ISNULL(DT.SanctionedParmanent, 0) AS sanc_perm,
                       ISNULL(DT.SanctionedTemporary, 0) AS sanc_temp,
                       ISNULL(DT.FilledUpParmanent, 0) AS fill_perm,
                       ISNULL(DT.FilledUpTemporary, 0) AS fill_temp,
                       ISNULL(DT.VacantParmanent, 0) AS vac_perm,
                       ISNULL(DT.VacantTemporary, 0) AS vac_temp,
                       ISNULL(DT.PBGPNPASP, '') AS pay_band,
                       ISNULL(DT.gradedetails, 0) AS basic_gp_sp,
                       ISNULL(DT.ProvisionAmount, 0) AS prov_pay_12m,
                       ISNULL(DT.incamount, 0) AS inc_amt,
                       ISNULL(DT.HRA, 0) AS hra,
                       ISNULL(DT.FMA, 0) AS fma,
                       ISNULL(DT.HonorariumAllowance, 0) AS honorarium,
                       ISNULL(DT.EduAllowanceHonor, 0) AS edu_allow,
                       ISNULL(DT.TotalProvisionWithIncrement, 0) AS total_prov,
                       ISNULL(DT.DA, 0) AS da,
                       ISNULL(DT.GPFNPS, 0) AS cpf_gpf_nps,
                       ISNULL(DT.GrandTotal, 0) AS grand_total,
                       ISNULL(CONVERT(VARCHAR(10), DT.Retirement, 103), '') AS retire_dt,
                       ISNULL(DT.remarks, '') AS remarks,
                       ISNULL(D.Description, M.FK_ddoid) + '/' + ISNULL(DP.description, '-') + '/' +
                       CASE WHEN ISNULL(H.HeadDescription, '') <> '' THEN LTRIM(RTRIM(H.HeadDescription)) ELSE ISNULL(H.Headcode, '') END AS ddo_dept_scheme
                FROM BMS_Bm10_Mst M
                INNER JOIN BMS_BM10_Details DT ON DT.fk_GA = M.pk_GA
                LEFT JOIN SAL_Designation_Mst DS ON DT.fk_desgid = DS.pk_desgid
                LEFT JOIN SAL_Employee_Mst E ON DT.fk_empid = E.pk_empid
                LEFT JOIN DDO_Mst D ON M.FK_ddoid = D.pk_ddoid
                LEFT JOIN Department_Mst DP ON M.fk_deptid = DP.pk_deptid
                LEFT JOIN Acct_HeadCode H ON M.Fk_ancid = H.pk_anc
                {where}
                ORDER BY D.Description ASC, DP.description ASC, H.Headcode ASC, DT.pk_GADetail ASC
            """, params)
        elif fin_id and ddo_id and anc:
            where = "WHERE fk_finid = ? AND FK_ddoid = ? AND Fk_ancid = ?"
            params = [fin_id, ddo_id, anc]
            if dept_id:
                where += " AND fk_deptid = ?"
                params.append(dept_id)
            mst = DB.fetch_one(
                f"SELECT TOP 1 pk_GA, ISNULL(IsSubmit, 0) AS is_submit, fk_budgetType FROM BMS_Bm10_Mst {where} ORDER BY ISNULL(IsSubmit, 0) DESC, pk_GA DESC",
                params,
            )
        if mst:
            rows = DB.fetch_all("""
                SELECT DT.pk_GADetail AS id,
                       ISNULL(DS.designation, ISNULL(CAST(DT.fk_desgid AS VARCHAR(30)), '')) AS post_name,
                       ISNULL(E.empname, '') AS official_name,
                       ISNULL(DT.SanctionedParmanent, 0) AS sanc_perm,
                       ISNULL(DT.SanctionedTemporary, 0) AS sanc_temp,
                       ISNULL(DT.FilledUpParmanent, 0) AS fill_perm,
                       ISNULL(DT.FilledUpTemporary, 0) AS fill_temp,
                       ISNULL(DT.VacantParmanent, 0) AS vac_perm,
                       ISNULL(DT.VacantTemporary, 0) AS vac_temp,
                       ISNULL(DT.PBGPNPASP, '') AS pay_band,
                       ISNULL(DT.gradedetails, 0) AS basic_gp_sp,
                       ISNULL(DT.ProvisionAmount, 0) AS prov_pay_12m,
                       ISNULL(DT.incamount, 0) AS inc_amt,
                       ISNULL(DT.HRA, 0) AS hra,
                       ISNULL(DT.FMA, 0) AS fma,
                       ISNULL(DT.HonorariumAllowance, 0) AS honorarium,
                       ISNULL(DT.EduAllowanceHonor, 0) AS edu_allow,
                       ISNULL(DT.TotalProvisionWithIncrement, 0) AS total_prov,
                       ISNULL(DT.DA, 0) AS da,
                       ISNULL(DT.GPFNPS, 0) AS cpf_gpf_nps,
                       ISNULL(DT.GrandTotal, 0) AS grand_total,
                       ISNULL(CONVERT(VARCHAR(10), DT.Retirement, 103), '') AS retire_dt,
                       ISNULL(DT.remarks, '') AS remarks,
                       ISNULL(D.Description, M.FK_ddoid) + '/' + ISNULL(DP.description, '-') + '/' +
                       ISNULL(H.Headcode, '') + CASE WHEN ISNULL(H.HeadDescription, '') <> '' THEN ' - ' + H.HeadDescription ELSE '' END AS ddo_dept_scheme
                FROM BMS_BM10_Details DT
                INNER JOIN BMS_Bm10_Mst M ON DT.fk_GA = M.pk_GA
                LEFT JOIN SAL_Designation_Mst DS ON DT.fk_desgid = DS.pk_desgid
                LEFT JOIN SAL_Employee_Mst E ON DT.fk_empid = E.pk_empid
                LEFT JOIN DDO_Mst D ON M.FK_ddoid = D.pk_ddoid
                LEFT JOIN Department_Mst DP ON M.fk_deptid = DP.pk_deptid
                LEFT JOIN Acct_HeadCode H ON M.Fk_ancid = H.pk_anc
                WHERE DT.fk_GA = ?
                ORDER BY DT.pk_GADetail ASC
            """, [mst['pk_GA']])
        if not rows:
            # Exact live default 2 rows when no saved BM10 worksheet exists yet
            rows = [
                {'id': 0, 'post_name': '', 'official_name': '', 'sanc_perm': 0, 'sanc_temp': 0, 'fill_perm': 0, 'fill_temp': 0,
                 'vac_perm': 0, 'vac_temp': 0, 'pay_band': 'Leave Encashment', 'basic_gp_sp': 0.0, 'prov_pay_12m': 0.0,
                 'inc_amt': 0.0, 'hra': 0.0, 'fma': 0.0, 'honorarium': 0.0, 'edu_allow': 0.0, 'total_prov': 0.0,
                 'da': 0.0, 'cpf_gpf_nps': 0.0, 'grand_total': 0.0, 'retire_dt': '', 'remarks': ''},
                {'id': 0, 'post_name': '', 'official_name': '', 'sanc_perm': 0, 'sanc_temp': 0, 'fill_perm': 0, 'fill_temp': 0,
                 'vac_perm': 0, 'vac_temp': 0, 'pay_band': 'FMA To Retiree', 'basic_gp_sp': 0.0, 'prov_pay_12m': 0.0,
                 'inc_amt': 0.0, 'hra': 0.0, 'fma': 0.0, 'honorarium': 0.0, 'edu_allow': 0.0, 'total_prov': 0.0,
                 'da': 0.0, 'cpf_gpf_nps': 0.0, 'grand_total': 0.0, 'retire_dt': '', 'remarks': ''},
            ]

        # Enrich rows with exact live Vacant [Post] (count) labels, nearest-10 row rounding, and nearest-100 Grand Totals
        totals = {
            'sanc_perm': 0, 'sanc_temp': 0, 'fill_perm': 0, 'fill_temp': 0, 'vac_perm': 0, 'vac_temp': 0,
            'basic_gp_sp': 0.0, 'prov_pay_12m': 0.0, 'inc_amt': 0.0, 'hra': 0.0, 'fma': 0.0,
            'honorarium': 0.0, 'edu_allow': 0.0, 'total_prov_raw': 0.0, 'da_raw': 0.0,
            'cpf_raw': 0.0, 'grand_total_raw': 0.0,
        }
        for r in rows:
            post_nm = (r.get('post_name') or '').strip()
            emp_nm = (r.get('official_name') or '').strip()
            rem = (r.get('remarks') or '').strip()
            sp = safe_int(r.get('sanc_perm'), 0)
            st = safe_int(r.get('sanc_temp'), 0)
            fp = safe_int(r.get('fill_perm'), 0)
            ft = safe_int(r.get('fill_temp'), 0)
            vp = safe_int(r.get('vac_perm'), 0)
            vt = safe_int(r.get('vac_temp'), 0)
            r['sanc_perm'], r['sanc_temp'] = sp, st
            r['fill_perm'], r['fill_temp'] = fp, ft
            r['vac_perm'], r['vac_temp'] = vp, vt

            if emp_nm:
                r['official_display'] = emp_nm
            elif post_nm and ((vp + vt) > 0 or 'vacant' in rem.lower()):
                r['official_display'] = f"Vacant [{post_nm}] ({vp + vt})"
            else:
                r['official_display'] = ''

            for k in ('basic_gp_sp', 'prov_pay_12m', 'inc_amt', 'hra', 'fma', 'honorarium', 'edu_allow',
                      'total_prov', 'da', 'cpf_gpf_nps', 'grand_total'):
                r[k] = float(r.get(k) or 0.0)

            r['total_prov_r10'] = _r10(r['total_prov'])
            r['da_r10'] = _r10(r['da'])
            r['cpf_r10'] = _r10(r['cpf_gpf_nps'])
            r['grand_total_r10'] = _r10(r['grand_total'])

            totals['sanc_perm'] += sp
            totals['sanc_temp'] += st
            totals['fill_perm'] += fp
            totals['fill_temp'] += ft
            totals['vac_perm'] += vp
            totals['vac_temp'] += vt
            totals['basic_gp_sp'] += r['basic_gp_sp']
            totals['prov_pay_12m'] += r['prov_pay_12m']
            totals['inc_amt'] += r['inc_amt']
            totals['hra'] += r['hra']
            totals['fma'] += r['fma']
            totals['honorarium'] += r['honorarium']
            totals['edu_allow'] += r['edu_allow']
            totals['total_prov_raw'] += r['total_prov']
            totals['da_raw'] += r['da']
            totals['cpf_raw'] += r['cpf_gpf_nps']
            totals['grand_total_raw'] += r['grand_total']

        totals['total_prov'] = _r100(totals['total_prov_raw'])
        totals['da'] = _r100(totals['da_raw'])
        totals['cpf_gpf_nps'] = _r100(totals['cpf_raw'])
        totals['grand_total'] = _r100(totals['grand_total_raw'])

        fin_year = DB.fetch_scalar(
            "SELECT CAST(YEAR(date1) AS VARCHAR(4)) + '-' + CAST(YEAR(date2) AS VARCHAR(4)) FROM SAL_Financial_Year WHERE pk_finid = ?",
            [fin_id],
        ) if fin_id else ''
        ddo_name = DB.fetch_scalar("SELECT Description FROM DDO_Mst WHERE pk_ddoid = ?", [ddo_id]) if ddo_id else ''
        dept_name = DB.fetch_scalar("SELECT description FROM Department_Mst WHERE pk_deptid = ?", [dept_id]) if dept_id else ''
        sc = DB.fetch_one("SELECT Headcode, HeadDescription FROM Acct_HeadCode WHERE pk_anc = ?", [anc]) if anc else {}
        sc = sc or {}

        return {
            'ga_id': (mst['pk_GA'] if mst else None),
            'is_submit': bool(mst['is_submit']) if mst else False,
            'meta': {
                'fin_id': fin_id,
                'fin_year': fin_year or '',
                'ddo_id': ddo_id,
                'ddo_name': ddo_name or '',
                'dept_id': dept_id,
                'dept_name': dept_name or '',
                'anc_id': anc,
                'scheme_code': sc.get('Headcode') or '',
                'scheme_desc': sc.get('HeadDescription') or '',
                'budget_type_name': 'REVISED',
            },
            'rows': rows,
            'totals': totals,
        }

    @staticmethod
    def get_ddo_soe_pivot(fin_id='', fund_cat_id='', btype_id='', fund_id='', suppress_zero=False):
        soes = DB.fetch_all("""
            SELECT H.Pk_BudgetHeadId AS id, LTRIM(RTRIM(ISNULL(H.Description, ''))) AS name
            FROM BMS_BudgetHead_Mst H
            LEFT JOIN BMS_BudgetGroup_Mst G ON H.Fk_budgetgroupid = G.Pk_groupid
            WHERE ISNULL(G.fk_budgetcatid, 2) = 2
            ORDER BY H.Description ASC
        """)
        soe_names = [s['name'] for s in soes]
        soe_id_to_idx = {s['id']: i for i, s in enumerate(soes)}
        where = "WHERE ISNULL(M.fk_budgetcatid, 2) = 2 AND ISNULL(BG.fk_budgetcatid, 2) = 2"
        params = []
        if fin_id:
            where += " AND M.fk_finid = ?"
            params.append(fin_id)
        if btype_id:
            where += " AND ISNULL(M.fk_budgetType, 1) = ?"
            params.append(safe_int(btype_id, 1))
        if fund_id:
            where += " AND M.fk_fundType = ?"
            params.append(fund_id)
        elif fund_cat_id:
            where += " AND F.fk_fundcatid = ?"
            params.append(safe_int(fund_cat_id, 0))
        raw = DB.fetch_all(f"""
            SELECT LTRIM(RTRIM(ISNULL(H.Headcode, ''))) AS head_code,
                   LTRIM(RTRIM(ISNULL(H.Headcode, ''))) + CASE WHEN LTRIM(RTRIM(ISNULL(H.HeadDescription, ''))) <> '' THEN '/' + LTRIM(RTRIM(H.HeadDescription)) ELSE '' END AS scheme_no,
                   LTRIM(RTRIM(ISNULL(D.Description, M.fk_ddoID))) AS ddo_name,
                   DT.fk_budgetheadid AS soe_id,
                   ISNULL(SUM(DT.ReAppropriateAmount), SUM(ISNULL(DT.SanctionAmount, 0))) AS amt
            FROM BMS_Budget_Mst M
            INNER JOIN BMS_Budget_Scheme_Dtl SD ON SD.fk_budgetid = M.pk_budgetID
            INNER JOIN BMS_Budget_Dtl DT ON DT.fk_budgetID = M.pk_budgetID
            LEFT JOIN Acct_HeadCode H ON SD.fk_anc = H.pk_anc
            LEFT JOIN DDO_Mst D ON M.fk_ddoID = D.pk_ddoid
            LEFT JOIN fundtype_master F ON M.fk_fundType = F.pk_fundid
            LEFT JOIN BMS_BudgetHead_Mst BH ON DT.fk_budgetheadid = BH.Pk_BudgetHeadId
            LEFT JOIN BMS_BudgetGroup_Mst BG ON BH.Fk_budgetgroupid = BG.Pk_groupid
            {where}
            GROUP BY H.Headcode, H.HeadDescription, D.Description, M.fk_ddoID, DT.fk_budgetheadid
            ORDER BY H.Headcode ASC, ddo_name ASC
        """, params)
        grouped = {}
        for r in raw:
            key = (r['head_code'], r['scheme_no'], r['ddo_name'])
            if key not in grouped:
                grouped[key] = [0.0] * len(soes)
            idx = soe_id_to_idx.get(r['soe_id'])
            if idx is not None:
                grouped[key][idx] += float(r['amt'] or 0.0)
        pivot_rows = []
        col_totals = [0.0] * len(soes)
        grand_total = 0.0
        sno = 1
        for (_, sc_no, ddo_name), vals in grouped.items():
            row_tot = sum(vals)
            if suppress_zero and row_tot == 0:
                continue
            for i, v in enumerate(vals):
                col_totals[i] += v
            grand_total += row_tot
            pivot_rows.append({'sno': sno, 'scheme_no': sc_no, 'ddo_name': ddo_name, 'vals': vals, 'total': row_tot})
            sno += 1
        fy_name = DB.fetch_scalar(
            "SELECT CAST(YEAR(date1) AS VARCHAR(4)) + '-' + CAST(YEAR(date2) AS VARCHAR(4)) FROM SAL_Financial_Year WHERE pk_finid = ?",
            [fin_id],
        ) or fin_id
        fund_name = DB.fetch_scalar("SELECT fundtype FROM fundtype_master WHERE pk_fundid = ?", [fund_id]) if fund_id else ''
        return {
            'fy_name': fy_name,
            'fund_name': fund_name or '',
            'soe_names': soe_names,
            'rows': pivot_rows,
            'col_totals': col_totals,
            'grand_total': grand_total,
        }

    @staticmethod
    def get_report_data(slug, filters):
        fin_id = filters.get('fin_id') or ''
        ddo_id = filters.get('ddo_id') or ''
        fund_id = filters.get('fund_id') or ''
        fund_cat_id = safe_int(filters.get('fund_cat_id'), 0)
        sec_id = safe_int(filters.get('sector_id'), 0)
        anc_id = safe_int(filters.get('anc_id'), 0)
        soe_id = safe_int(filters.get('soe_id'), 0)
        btype = safe_int(filters.get('budget_type_id'), 0)
        bcat = safe_int(filters.get('budget_cat_id'), 0)
        dept_id = filters.get('dept_id') or ''
        suppress_zero = bool(filters.get('suppress_zero'))

        if slug == 'soe_report':
            rows = DB.fetch_all("""
                SELECT H.BudgetHeadCode AS code, H.Description AS name,
                       ISNULL(G.[Order], '') AS grp_code, ISNULL(G.Description, '') AS grp_name,
                       ISNULL(N.Description, '') AS nature_name, ISNULL(H.ShortDesc, '') AS short_desc, ISNULL(H.SoeAlias, '') AS alias
                FROM BMS_BudgetHead_Mst H
                LEFT JOIN BMS_BudgetGroup_Mst G ON H.Fk_budgetgroupid = G.Pk_groupid
                LEFT JOIN BMS_BudgetNature_Mst N ON G.Fk_BudgetNatureID = N.Pk_BudgetNatureId
                WHERE ISNULL(G.fk_budgetcatid, 2) = ?
                ORDER BY G.[Order], H.Description
            """, [bcat or 2])
            headers = ['S.No.', 'SOE Code', 'SOE Description', 'SOE Group Code', 'SOE Group', 'Budget Nature', 'Short Desc', 'SOE Alias']
            data = [[i+1, r['code'] or '', r['name'] or '', r['grp_code'], r['grp_name'], r['nature_name'], r['short_desc'], r['alias']] for i, r in enumerate(rows)]
            return headers, data

        if slug == 'auc_report':
            where, p = "WHERE 1=1", []
            if fin_id: where += " AND A.fk_finid = ?"; p.append(fin_id)
            if ddo_id: where += " AND A.fk_ddoid = ?"; p.append(ddo_id)
            if fund_id: where += " AND A.fk_fundid = ?"; p.append(fund_id)
            if sec_id: where += " AND A.fk_SectorId = ?"; p.append(sec_id)
            if anc_id: where += " AND A.fk_anc = ?"; p.append(anc_id)
            rows = DB.fetch_all(f"""
                SELECT A.pk_aucid AS id, ISNULL(D.Description, A.fk_ddoid) AS ddo_name,
                       ISNULL(F.fundtype, '') AS fund_type,
                       ISNULL(H.Headcode, '') + ' ' + ISNULL(H.HeadDescription, '') AS scheme_name,
                       ISNULL(A.nameauthority, '') AS authority, ISNULL(A.letterno, '') AS letter_no,
                       CONVERT(VARCHAR(10), A.[Date], 103) AS auc_date,
                       ISNULL(A.cashbkno, '') AS cashbook_no, ISNULL(A.amount, 0) AS amount,
                       ISNULL(A.details, '') AS details
                FROM BMS_AUCDetails A
                LEFT JOIN DDO_Mst D ON A.fk_ddoid = D.pk_ddoid
                LEFT JOIN fundtype_master F ON A.fk_fundid = F.pk_fundid
                LEFT JOIN Acct_HeadCode H ON A.fk_anc = H.pk_anc
                {where} ORDER BY A.pk_aucid DESC
            """, p)
            headers = ['S.No.', 'DDO / Department', 'Fund Type', 'Scheme', 'Authority', 'Letter No.', 'Date', 'CashBook No.', 'Amount (Rs.)', 'Details']
            data = [[i+1, r['ddo_name'], r['fund_type'], r['scheme_name'], r['authority'], r['letter_no'], r['auc_date'] or '-', r['cashbook_no'], f"{float(r['amount'] or 0):,.2f}", r['details']] for i, r in enumerate(rows)]
            return headers, data

        if slug in ('bm10_report', 'bm10_consolidated', 'sne_reports', 'sne_consolidated'):
            where, p = "WHERE 1=1", []
            if fin_id: where += " AND M.fk_finid = ?"; p.append(fin_id)
            if ddo_id: where += " AND M.FK_ddoid = ?"; p.append(ddo_id)
            if dept_id: where += " AND M.fk_deptid = ?"; p.append(dept_id)
            if anc_id: where += " AND M.Fk_ancid = ?"; p.append(anc_id)
            if slug in ('sne_reports', 'sne_consolidated'):
                rows = DB.fetch_all(f"""
                    SELECT TOP 300 ISNULL(D.Description, M.FK_ddoid) AS ddo_name,
                           ISNULL(H.Headcode, '') + ' - ' + ISNULL(H.HeadDescription, '') AS scheme_name,
                           ISNULL(DS.designation, CAST(DT.fk_desgid AS VARCHAR(20))) AS designation,
                           SUM(ISNULL(DT.SanctionedParmanent, 0) + ISNULL(DT.SanctionedTemporary, 0)) AS sanctioned_posts,
                           SUM(ISNULL(DT.FilledUpParmanent, 0) + ISNULL(DT.FilledUpTemporary, 0)) AS filled_posts,
                           SUM(ISNULL(DT.VacantParmanent, 0) + ISNULL(DT.VacantTemporary, 0)) AS vacant_posts,
                           SUM(ISNULL(DT.GrandTotal, DT.AnnualSalary)) AS annual_provision
                    FROM BMS_Bm10_Mst M
                    INNER JOIN BMS_BM10_Details DT ON DT.fk_GA = M.pk_GA
                    LEFT JOIN DDO_Mst D ON M.FK_ddoid = D.pk_ddoid
                    LEFT JOIN Acct_HeadCode H ON M.Fk_ancid = H.pk_anc
                    LEFT JOIN SAL_Designation_Mst DS ON DT.fk_desgid = DS.pk_desgid
                    {where}
                    GROUP BY D.Description, M.FK_ddoid, H.Headcode, H.HeadDescription, DS.designation, DT.fk_desgid
                    ORDER BY ddo_name, designation
                """, p)
                headers = ['S.No.', 'DDO / Department', 'Scheme', 'Designation', 'Sanctioned Posts', 'Filled Posts', 'Vacant Posts', 'Annual Provision (Rs.)']
                data = [[i+1, r['ddo_name'], r['scheme_name'], r['designation'], r['sanctioned_posts'], r['filled_posts'], r['vacant_posts'], f"{float(r['annual_provision'] or 0):,.2f}"] for i, r in enumerate(rows)]
                return headers, data
            rows = DB.fetch_all(f"""
                SELECT TOP 300 ISNULL(D.Description, M.FK_ddoid) AS ddo_name,
                       ISNULL(H.Headcode, '') + ' - ' + ISNULL(H.HeadDescription, '') AS scheme_name,
                       COUNT(*) AS emp_rows,
                       SUM(ISNULL(DT.MarchSalary, 0)) AS march_sal,
                       SUM(ISNULL(DT.AnnualSalary, 0)) AS annual_sal,
                       SUM(ISNULL(DT.DA, 0)) AS da_amt,
                       SUM(ISNULL(DT.HRA, 0)) AS hra_amt,
                       SUM(ISNULL(DT.GrandTotal, DT.AnnualSalary)) AS grand_total
                FROM BMS_Bm10_Mst M
                INNER JOIN BMS_BM10_Details DT ON DT.fk_GA = M.pk_GA
                LEFT JOIN DDO_Mst D ON M.FK_ddoid = D.pk_ddoid
                LEFT JOIN Acct_HeadCode H ON M.Fk_ancid = H.pk_anc
                {where}
                GROUP BY D.Description, M.FK_ddoid, H.Headcode, H.HeadDescription
                ORDER BY grand_total DESC
            """, p)
            headers = ['S.No.', 'DDO / Department', 'Scheme', 'Post/Emp Entries', 'March Salary', 'Annual Salary', 'DA', 'HRA', 'Grand Total (Rs.)']
            data = [[i+1, r['ddo_name'], r['scheme_name'], r['emp_rows'], f"{float(r['march_sal'] or 0):,.2f}", f"{float(r['annual_sal'] or 0):,.2f}", f"{float(r['da_amt'] or 0):,.2f}", f"{float(r['hra_amt'] or 0):,.2f}", f"{float(r['grand_total'] or 0):,.2f}"] for i, r in enumerate(rows)]
            return headers, data

        if slug == 'consolidated_all_controlling':
            co_id = filters.get('co_id') or ''
            where, p = "WHERE ISNULL(M.fk_budgetcatid, 2) = 2 AND ISNULL(M.Status, '') <> 'R'", []
            if fin_id: where += " AND M.fk_finid = ?"; p.append(fin_id)
            if fund_id: where += " AND M.fk_fundType = ?"; p.append(fund_id)
            elif fund_cat_id: where += " AND F.fk_fundcatid = ?"; p.append(fund_cat_id)
            if btype: where += " AND M.fk_budgetType = ?"; p.append(btype)
            if co_id: where += " AND D.fk_Controllid = ?"; p.append(co_id)
            if anc_id: where += " AND SD.fk_anc = ?"; p.append(anc_id)
            rows = DB.fetch_all(f"""
                SELECT TOP 500
                       ISNULL(CO.description, 'Unassigned Controlling Officer') AS controlling_officer,
                       ISNULL(F.fundtype, '') AS fund_type,
                       LTRIM(RTRIM(ISNULL(H.Headcode, ''))) + CASE WHEN ISNULL(H.HeadDescription, '') <> '' THEN ' / ' + LTRIM(RTRIM(H.HeadDescription)) ELSE '' END AS scheme_name,
                       COUNT(DISTINCT M.fk_ddoID) AS ddo_cnt,
                       SUM(ISNULL(DT.Amount, 0)) AS proposed_amt,
                       SUM(ISNULL(DT.ApprovReqAmount, 0)) AS approved_amt,
                       SUM(ISNULL(DT.SanctionAmount, 0)) AS sanctioned_amt,
                       SUM(ISNULL(DT.ReAppropriateAmount, ISNULL(DT.SanctionAmount, 0))) AS effective_amt
                FROM BMS_Budget_Mst M
                INNER JOIN BMS_Budget_Dtl DT ON DT.fk_budgetID = M.pk_budgetID
                INNER JOIN BMS_Budget_Scheme_Dtl SD ON SD.fk_budgetid = M.pk_budgetID
                LEFT JOIN DDO_Mst D ON M.fk_ddoID = D.pk_ddoid
                LEFT JOIN Sal_ControllingOffice_Mst CO ON D.fk_Controllid = CO.pk_Controllid
                LEFT JOIN fundtype_master F ON M.fk_fundType = F.pk_fundid
                LEFT JOIN Acct_HeadCode H ON SD.fk_anc = H.pk_anc
                {where}
                GROUP BY CO.description, F.fundtype, H.Headcode, H.HeadDescription
                ORDER BY controlling_officer ASC, fund_type ASC, scheme_name ASC
            """, p)
            headers = ['S.No.', 'Controlling Officer', 'Fund Type', 'Scheme', 'DDOs', 'Proposed (Rs.)', 'Approved (Rs.)', 'Sanctioned (Rs.)', 'Effective Budget (Rs.)']
            data = []
            tot_ddo = 0
            tot_p = tot_a = tot_s = tot_e = 0.0
            idx = 1
            for r in rows:
                prop = float(r['proposed_amt'] or 0)
                appv = float(r['approved_amt'] or 0)
                sanc = float(r['sanctioned_amt'] or 0)
                eff = float(r['effective_amt'] or 0)
                if suppress_zero and prop == 0 and appv == 0 and sanc == 0 and eff == 0:
                    continue
                tot_ddo += int(r['ddo_cnt'] or 0)
                tot_p += prop; tot_a += appv; tot_s += sanc; tot_e += eff
                data.append([
                    idx, r['controlling_officer'], r['fund_type'], r['scheme_name'],
                    int(r['ddo_cnt'] or 0),
                    f"{prop:,.2f}", f"{appv:,.2f}", f"{sanc:,.2f}", f"{eff:,.2f}",
                ])
                idx += 1
            if data:
                data.append([
                    '', 'Grand Total', '', '', tot_ddo,
                    f"{tot_p:,.2f}", f"{tot_a:,.2f}", f"{tot_s:,.2f}", f"{tot_e:,.2f}",
                ])
            return headers, data

        if slug in ('scheme_wise_report', 'budget_control_register'):
            where, p = "WHERE 1=1", []
            if fin_id: where += " AND M.fk_finid = ?"; p.append(fin_id)
            if ddo_id: where += " AND M.fk_ddoID = ?"; p.append(ddo_id)
            if fund_id: where += " AND M.fk_fundType = ?"; p.append(fund_id)
            elif fund_cat_id: where += " AND F.fk_fundcatid = ?"; p.append(fund_cat_id)
            if sec_id: where += " AND M.fk_SectorID = ?"; p.append(sec_id)
            if anc_id: where += " AND SD.fk_anc = ?"; p.append(anc_id)
            if soe_id: where += " AND DT.fk_budgetheadid = ?"; p.append(soe_id)
            if btype: where += " AND M.fk_budgetType = ?"; p.append(btype)
            rows = DB.fetch_all(f"""
                SELECT TOP 300 ISNULL(D.Description, M.fk_ddoID) AS ddo_name,
                       ISNULL(F.fundtype, '') AS fund_type,
                       ISNULL(H.Headcode, '') + ' - ' + ISNULL(H.HeadDescription, '') AS scheme_name,
                       SUM(ISNULL(DT.Amount, 0)) AS proposed_amt,
                       SUM(ISNULL(DT.ApprovReqAmount, 0)) AS approved_amt,
                       SUM(ISNULL(DT.SanctionAmount, 0)) AS sanctioned_amt,
                       SUM(ISNULL(DT.ReAppropriateAmount, 0)) AS reapp_amt,
                       ISNULL((SELECT SUM(ISNULL(B.GrossBillAmount, B.BillAmount))
                               FROM Acct_Bill_Master B
                               WHERE B.Fk_FinId = M.fk_finid AND B.Fk_ddoId = M.fk_ddoID
                                 AND B.Fk_Anc = SD.fk_anc AND ISNULL(B.IsReject, 0) = 0), 0) AS expenditure_amt
                FROM BMS_Budget_Mst M
                INNER JOIN BMS_Budget_Dtl DT ON DT.fk_budgetID = M.pk_budgetID
                LEFT JOIN BMS_Budget_Scheme_Dtl SD ON SD.fk_budgetid = M.pk_budgetID
                LEFT JOIN DDO_Mst D ON M.fk_ddoID = D.pk_ddoid
                LEFT JOIN fundtype_master F ON M.fk_fundType = F.pk_fundid
                LEFT JOIN Acct_HeadCode H ON SD.fk_anc = H.pk_anc
                {where}
                GROUP BY M.fk_finid, M.fk_ddoID, D.Description, F.fundtype, SD.fk_anc, H.Headcode, H.HeadDescription
                ORDER BY sanctioned_amt DESC
            """, p)
            headers = ['S.No.', 'DDO / Department', 'Fund Type', 'Scheme', 'Proposed (Rs.)', 'Approved (Rs.)', 'Sanctioned (Rs.)', 'Re-Appr (Rs.)', 'Expenditure (Rs.)', 'Balance (Rs.)']
            data = []
            idx = 1
            for r in rows:
                prop = float(r['proposed_amt'] or 0)
                appv = float(r['approved_amt'] or 0)
                sanc_raw = float(r['sanctioned_amt'] or 0)
                reapp = float(r['reapp_amt'] or 0)
                exp = float(r['expenditure_amt'] or 0)
                if suppress_zero and prop == 0 and appv == 0 and sanc_raw == 0 and exp == 0:
                    continue
                data.append([idx, r['ddo_name'], r['fund_type'], r['scheme_name'],
                             f"{prop:,.2f}", f"{appv:,.2f}", f"{sanc_raw:,.2f}", f"{reapp:,.2f}",
                             f"{exp:,.2f}", f"{(sanc_raw + reapp - exp):,.2f}"])
                idx += 1
            return headers, data

        if slug == 'consolidated_report':
            rows, _ = BudgetManagementModel.get_consolidated_budgets(filters, 1, 300)
            headers = ['S.No.', 'Budget Code', 'Date', 'Fin. Year', 'Budget Type', 'Fund Type', 'Scheme', 'Requested (Rs.)', 'Sanctioned (Rs.)', 'Status']
            data = []
            idx = 1
            for r in rows:
                rq, sn = float(r['req_amt'] or 0), float(r['sanc_amt'] or 0)
                if suppress_zero and rq == 0 and sn == 0:
                    continue
                data.append([idx, r['code'], r['creation_date'] or '-', r['fin_year'], r['budget_type'], r['fund_type'], r['scheme_name'],
                             f"{rq:,.2f}", f"{sn:,.2f}", r['status_txt'] or 'Pending'])
                idx += 1
            return headers, data

        where, p = "WHERE 1=1", []
        if fin_id: where += " AND M.fk_finid = ?"; p.append(fin_id)
        if ddo_id: where += " AND M.fk_ddoID = ?"; p.append(ddo_id)
        if fund_id: where += " AND M.fk_fundType = ?"; p.append(fund_id)
        elif fund_cat_id: where += " AND F.fk_fundcatid = ?"; p.append(fund_cat_id)
        if sec_id: where += " AND M.fk_SectorID = ?"; p.append(sec_id)
        if anc_id: where += " AND EXISTS (SELECT 1 FROM BMS_Budget_Scheme_Dtl SD2 WHERE SD2.fk_budgetid = M.pk_budgetID AND SD2.fk_anc = ?)"; p.append(anc_id)
        if soe_id: where += " AND DT.fk_budgetheadid = ?"; p.append(soe_id)
        if btype: where += " AND M.fk_budgetType = ?"; p.append(btype)
        if bcat: where += " AND ISNULL(M.fk_budgetcatid, 2) = ?"; p.append(bcat)

        if slug in ('bm2_report', 'bm3_report'):
            rows = DB.fetch_all(f"""
                SELECT TOP 300 ISNULL(BH.BudgetHeadCode, '') AS soe_code, ISNULL(BH.Description, 'General') AS soe_name,
                       ISNULL(BG.Description, '') AS group_name,
                       COUNT(DISTINCT M.pk_budgetID) AS proposals,
                       SUM(ISNULL(DT.Amount, 0)) AS proposed_amt,
                       SUM(ISNULL(DT.ApprovReqAmount, 0)) AS approved_amt,
                       SUM(ISNULL(DT.SanctionAmount, 0)) AS sanctioned_amt,
                       SUM(ISNULL(DT.ReAppropriateAmount, 0)) AS reapp_amt
                FROM BMS_Budget_Mst M
                INNER JOIN BMS_Budget_Dtl DT ON DT.fk_budgetID = M.pk_budgetID
                LEFT JOIN fundtype_master F ON M.fk_fundType = F.pk_fundid
                LEFT JOIN BMS_BudgetHead_Mst BH ON DT.fk_budgetheadid = BH.Pk_BudgetHeadId
                LEFT JOIN BMS_BudgetGroup_Mst BG ON BH.Fk_budgetgroupid = BG.Pk_groupid
                {where}
                GROUP BY BH.BudgetHeadCode, BH.Description, BG.Description
                ORDER BY sanctioned_amt DESC
            """, p)
            headers = ['S.No.', 'SOE Code', 'SOE / Budget Head', 'SOE Group', 'Proposals', 'Proposed (Rs.)', 'Approved (Rs.)', 'Sanctioned (Rs.)', 'Re-Appropriation (Rs.)']
            data = []
            idx = 1
            for r in rows:
                pr, ap, sn, ra = float(r['proposed_amt'] or 0), float(r['approved_amt'] or 0), float(r['sanctioned_amt'] or 0), float(r['reapp_amt'] or 0)
                if suppress_zero and pr == 0 and ap == 0 and sn == 0 and ra == 0:
                    continue
                data.append([idx, r['soe_code'], r['soe_name'], r['group_name'], r['proposals'],
                             f"{pr:,.2f}", f"{ap:,.2f}", f"{sn:,.2f}", f"{ra:,.2f}"])
                idx += 1
            return headers, data

        rows = DB.fetch_all(f"""
            SELECT TOP 300 ISNULL(D.Description, M.fk_ddoID) AS ddo_name,
                   ISNULL(F.fundtype, '') AS fund_type,
                   ISNULL(BH.BudgetHeadCode, '') AS soe_code,
                   ISNULL(BH.Description, 'General') AS soe_name,
                   SUM(ISNULL(DT.Amount, 0)) AS proposed_amt,
                   SUM(ISNULL(DT.ApprovReqAmount, 0)) AS approved_amt,
                   SUM(ISNULL(DT.SanctionAmount, 0)) AS sanctioned_amt,
                   SUM(ISNULL(DT.ReAppropriateAmount, 0)) AS reapp_amt
            FROM BMS_Budget_Mst M
            INNER JOIN BMS_Budget_Dtl DT ON DT.fk_budgetID = M.pk_budgetID
            LEFT JOIN DDO_Mst D ON M.fk_ddoID = D.pk_ddoid
            LEFT JOIN fundtype_master F ON M.fk_fundType = F.pk_fundid
            LEFT JOIN BMS_BudgetHead_Mst BH ON DT.fk_budgetheadid = BH.Pk_BudgetHeadId
            {where}
            GROUP BY D.Description, M.fk_ddoID, F.fundtype, BH.BudgetHeadCode, BH.Description
            ORDER BY ddo_name, soe_code
        """, p)
        headers = ['S.No.', 'DDO / Department', 'Fund Type', 'SOE Code', 'SOE Name', 'Proposed (Rs.)', 'Approved (Rs.)', 'Sanctioned (Rs.)', 'Re-Appropriation (Rs.)']
        data = []
        idx = 1
        for r in rows:
            pr, ap, sn, ra = float(r['proposed_amt'] or 0), float(r['approved_amt'] or 0), float(r['sanctioned_amt'] or 0), float(r['reapp_amt'] or 0)
            if suppress_zero and pr == 0 and ap == 0 and sn == 0 and ra == 0:
                continue
            data.append([idx, r['ddo_name'], r['fund_type'], r['soe_code'], r['soe_name'],
                         f"{pr:,.2f}", f"{ap:,.2f}", f"{sn:,.2f}", f"{ra:,.2f}"])
            idx += 1
        return headers, data
