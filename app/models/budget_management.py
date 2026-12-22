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
    def get_user_default_ddo(user_id=None):
        if user_id:
            ddo = DB.fetch_scalar("""
                SELECT TOP 1 E.fk_ddoid
                FROM UM_Users_Mst U
                INNER JOIN SAL_Employee_Mst E ON U.fk_empId = E.pk_empid
                WHERE U.pk_userId = ? AND ISNULL(E.fk_ddoid, '') <> ''
            """, [str(user_id)])
            if ddo:
                return ddo
        return DB.fetch_scalar("SELECT TOP 1 pk_ddoid FROM DDO_Mst WHERE Description = 'Comptroller'") or 'VC-37'

    @staticmethod
    def get_ddos():
        return DB.fetch_all("SELECT pk_ddoid AS id, Description AS name FROM DDO_Mst WHERE ISNULL(Description, '') <> '' ORDER BY Description")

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
    def get_exp_soe_entry_lines(budget_id=None, fin_id='', ddo_id='', fund_id='', sector_id=1, anc_id=None, budget_type_id=1):
        bid = safe_int(budget_id, 0)
        if bid:
            hdr = DB.fetch_one("""
                SELECT M.fk_finid, M.fk_ddoID, M.fk_SectorID, M.fk_fundType, SD.fk_anc
                FROM BMS_Budget_Mst M
                OUTER APPLY (SELECT TOP 1 fk_anc FROM BMS_Budget_Scheme_Dtl WHERE fk_budgetid = M.pk_budgetID) SD
                WHERE M.pk_budgetID = ?
            """, [bid])
            if not hdr:
                return {'labels': BudgetManagementModel._income_fy_labels(fin_id), 'rows': [], 'grand_total': 0.0}
            fin_id = hdr['fk_finid']
            ddo_id = hdr['fk_ddoID']
            sector_id = hdr['fk_SectorID'] or 1
            anc_id = hdr['fk_anc']
            raw_rows = DB.fetch_all("""
                SELECT D.pk_BudgetDtlID AS dtl_id, D.fk_budgetheadid AS soe_id,
                       ISNULL(N.Description, '') AS nature_name, ISNULL(N.Pk_BudgetNatureId, 99) AS nature_ord,
                       ISNULL(G.[Order], '') AS group_code, ISNULL(G.Description, '') AS group_name,
                       ISNULL(H.BudgetHeadCode, '') AS soe_code, ISNULL(H.Description, '') AS soe_name,
                       ISNULL(D.Amount, 0) AS amount,
                       ISNULL(D.ApprovReqAmount, 0) AS app_amt,
                       ISNULL(D.SanctionAmount, 0) AS sanc_amt,
                       ISNULL(D.Remarks, '') AS remarks
                FROM BMS_Budget_Dtl D
                INNER JOIN BMS_BudgetHead_Mst H ON D.fk_budgetheadid = H.Pk_BudgetHeadId
                LEFT JOIN BMS_BudgetGroup_Mst G ON H.Fk_budgetgroupid = G.Pk_groupid
                LEFT JOIN BMS_BudgetNature_Mst N ON G.Fk_BudgetNatureID = N.Pk_BudgetNatureId
                WHERE D.fk_budgetID = ?
                ORDER BY CASE WHEN ISNULL(N.Pk_BudgetNatureId, 6) = 6 THEN 0 ELSE 1 END,
                         D.pk_BudgetDtlID ASC
            """, [bid])
        else:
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
                               ISNULL(N.Description, '') AS nature_name,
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
                           ISNULL(N.Description, '') AS nature_name,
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

        # Historical Revised (FY-2, type 3) & Original Provision (FY-1, type 1)
        hist_map = {}
        if ddo_id and anc_id and raw_rows:
            hist_rows = DB.fetch_all("""
                SELECT D.fk_budgetheadid AS soe_id, M.fk_budgetType AS btype, YEAR(FY.date1) AS yr,
                       SUM(ISNULL(NULLIF(D.SanctionAmount, 0), ISNULL(D.Amount, 0))) AS amt
                FROM BMS_Budget_Mst M
                INNER JOIN BMS_Budget_Scheme_Dtl SD ON SD.fk_budgetid = M.pk_budgetID
                INNER JOIN BMS_Budget_Dtl D ON D.fk_budgetID = M.pk_budgetID
                INNER JOIN SAL_Financial_Year FY ON M.fk_finid = FY.pk_finid
                WHERE ISNULL(M.fk_budgetcatid, 2) = 2 AND M.fk_ddoID = ? AND ISNULL(M.fk_SectorID, 1) = ?
                  AND SD.fk_anc = ? AND YEAR(FY.date1) IN (?, ?)
                GROUP BY D.fk_budgetheadid, M.fk_budgetType, YEAR(FY.date1)
            """, [ddo_id, safe_int(sector_id, 1) or 1, safe_int(anc_id, 0), y1 - 2, y1 - 1])
            for h in hist_rows:
                hist_map[(h['soe_id'], h['btype'], int(h['yr']))] = float(h['amt'] or 0)

        out, tot = [], 0.0
        for r in raw_rows:
            sid = r['soe_id']
            amt = float(r['amount'] or 0.0)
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
                'amount': round(amt, 2),
                'app_amt': round(float(r['app_amt'] or amt), 2),
                'sanc_amt': round(float(r['sanc_amt'] or 0.0), 2),
                'remarks': r['remarks'] or '',
            })
        return {'labels': labels, 'rows': out, 'grand_total': round(tot, 2)}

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
    def save_sanction_amount_update(data, user_id):
        bid = safe_int(data.get('budget_id'), 0)
        letter_no = safe_str(data.get('letter_no'), 80)
        if not bid:
            return False, 'No budget found for the selected Financial Year, Department, Fund Type, Sub-Department, and Scheme.'
        if not letter_no:
            return False, 'Letter No is required.'
        soe_ids = [safe_int(x, 0) for x in data.getlist('upd_soe_id') if safe_int(x, 0)] if hasattr(data, 'getlist') else []
        if not soe_ids:
            return False, 'Please click CREATE to load SOE sanction rows before updating.'
        tot_sanc = 0.0
        for sid in soe_ids:
            val = safe_float(data.get(f'upd_sanc_{sid}'), 0.0, 0.0)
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
            'co': 2,
            'aao': 3,
            'compt_cons': 4,
            'consolidated': 5,
            'sanction': 6,
            'sanction_update': 6,
        }.get((stage or '').strip().lower(), 1)

    @staticmethod
    def get_exp_approval_queues(btype_id, mode, filters, page=1, per_page=10, user_id=None, default_ddo_id='', active_fin_id=''):
        base = "WHERE ISNULL(M.fk_budgetcatid, 2) = 2 AND M.fk_budgetType = ?"
        f_where, f_params = "", []
        has_explicit_search = any((filters.get(k) or '').strip() for k in ('fin_id', 'ddo_id', 'fund_id', 'co_id'))

        # Exact live scoping: on initial load (no explicit Show Search), scope to active Financial Year
        # and the logged-in user's mapped DDO / Controlling Office / approval role so empty queues stay empty like live.
        if filters.get('fin_id'):
            f_where += " AND M.fk_finid = ?"
            f_params.append(filters['fin_id'])
        elif active_fin_id:
            f_where += " AND M.fk_finid = ?"
            f_params.append(active_fin_id)

        if filters.get('ddo_id'):
            f_where += " AND M.fk_ddoID = ?"
            f_params.append(filters['ddo_id'])
        elif not has_explicit_search:
            if mode in ('dept', 'sanction'):
                mapped_ddos = []
                if user_id:
                    mapped_ddos = [
                        r['Fk_ddoId'] for r in DB.fetch_all("""
                            SELECT DISTINCT A.Fk_ddoId
                            FROM Acct_BudgetApprovalLevel_UserMapping U
                            INNER JOIN Acct_ApprovalLevelBudget_Master A ON U.Fk_appId = A.Pk_Id
                            WHERE U.Fk_UserId = ? AND ISNULL(U.IsActive, 1) = 1 AND ISNULL(A.Fk_ddoId, '') <> ''
                        """, [safe_str(user_id, 25)])
                    ]
                if mapped_ddos:
                    ph = ','.join('?' for _ in mapped_ddos)
                    f_where += f" AND M.fk_ddoID IN ({ph})"
                    f_params.extend(mapped_ddos)
                elif default_ddo_id:
                    f_where += " AND M.fk_ddoID = ?"
                    f_params.append(default_ddo_id)
            elif mode == 'co':
                co_ddos = []
                if user_id:
                    co_ddos = [
                        r['fk_ddoid'] for r in DB.fetch_all("""
                            SELECT DISTINCT fk_ddoid
                            FROM BMS_Budget_DDO_Controlling_Mapping
                            WHERE ControllingOfficeUserId = ? AND ISNULL(fk_ddoid, '') <> ''
                        """, [safe_str(user_id, 25)])
                    ]
                if co_ddos:
                    ph = ','.join('?' for _ in co_ddos)
                    f_where += f" AND M.fk_ddoID IN ({ph})"
                    f_params.extend(co_ddos)
                else:
                    # User is not mapped as Controlling Officer for any DDO -> exact live empty queue
                    f_where += " AND 1 = 0"

        if filters.get('fund_id'):
            f_where += " AND M.fk_fundType = ?"
            f_params.append(filters['fund_id'])
        if filters.get('co_id'):
            f_where += """
                AND (
                    EXISTS (SELECT 1 FROM BMS_Budget_DDO_Controlling_Mapping CM WHERE CM.fk_ddoid = M.fk_ddoID AND UPPER(LTRIM(RTRIM(CM.ControllingOfficeId))) = UPPER(LTRIM(RTRIM(?))))
                    OR EXISTS (SELECT 1 FROM BMS_ControllingOffice_ddo_Mapping COM WHERE UPPER(LTRIM(RTRIM(COM.Controlling_id))) = UPPER(LTRIM(RTRIM(?))) AND COM.fk_ddoid = M.fk_ddoID)
                )
            """
            f_params.extend([filters['co_id'], filters['co_id']])

        if mode == 'dept':
            pend_cond = "AND ISNULL(M.IsSubmit, 0) = 1 AND ISNULL(M.IsApprove, 0) = 0 AND ISNULL(M.Status, '') <> 'R'"
            app_cond = "AND ISNULL(M.IsApprove, 0) = 1"
        elif mode == 'co':
            pend_cond = "AND ISNULL(M.IsApprove, 0) = 1 AND ISNULL(M.IsApproveAAO, 0) = 0 AND ISNULL(M.IsSanction, 0) = 0 AND ISNULL(M.Status, '') <> 'R'"
            app_cond = "AND ISNULL(M.IsApprove, 0) = 1 AND ISNULL(M.IsApproveAAO, 0) = 1"
        elif mode == 'aao':
            pend_cond = "AND ISNULL(M.IsApprove, 0) = 1 AND ISNULL(M.IsApproveAAO, 0) = 0 AND ISNULL(M.Status, '') <> 'R'"
            if not has_explicit_search:
                # On live, AAO queue only shows pending budgets if user is an AAO approver
                is_aao_user = bool(user_id and DB.fetch_scalar("""
                    SELECT TOP 1 1 FROM UM_Users_Mst WHERE pk_userId = ? AND UPPER(ISNULL(loginname, '')) LIKE '%AAO%'
                """, [safe_str(user_id, 25)]))
                if not is_aao_user:
                    pend_cond += " AND 1 = 0"
            app_cond = "AND ISNULL(M.IsApproveAAO, 0) = 1"
        elif mode == 'compt_cons':
            pend_cond = "AND ISNULL(M.IsApproveAAO, 0) = 1 AND ISNULL(M.IsApproveComptrollerCons, 0) = 0 AND ISNULL(M.Status, '') <> 'R'"
            app_cond = "AND ISNULL(M.IsApproveComptrollerCons, 0) = 1"
        elif mode == 'consolidated':
            pend_cond = "AND ISNULL(M.IsApproveComptrollerCons, 0) = 1 AND ISNULL(M.IsApproveVC, 0) = 0 AND ISNULL(M.Status, '') <> 'R'"
            app_cond = "AND ISNULL(M.IsApproveVC, 0) = 1"
        else:  # sanction
            pend_cond = "AND ISNULL(M.IsApproveVC, 0) = 1 AND ISNULL(M.IsSanction, 0) = 0 AND ISNULL(M.Status, '') <> 'R'"
            app_cond = "AND ISNULL(M.IsSanction, 0) = 1"

        select_cols = """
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
                   ISNULL(M.Reason, '') AS remarks
            FROM BMS_Budget_Mst M
            LEFT JOIN SAL_Financial_Year FY ON M.fk_finid = FY.pk_finid
            LEFT JOIN DDO_Mst D ON M.fk_ddoID = D.pk_ddoid
            LEFT JOIN BMS_Sector_Mst S ON M.fk_SectorID = S.Pk_SectorId
            LEFT JOIN fundtype_master F ON M.fk_fundType = F.pk_fundid
            OUTER APPLY (SELECT TOP 1 fk_anc FROM BMS_Budget_Scheme_Dtl WHERE fk_budgetid = M.pk_budgetID) SD
            LEFT JOIN Acct_HeadCode H ON SD.fk_anc = H.pk_anc
        """
        offset = max(0, (page - 1) * per_page)
        unapproved = DB.fetch_all(
            f"{select_cols} {base} {pend_cond} {f_where} ORDER BY FY.date1 DESC, M.pk_budgetID DESC OFFSET 0 ROWS FETCH NEXT 15 ROWS ONLY",
            [btype_id] + f_params,
        )
        total_app = DB.fetch_scalar(
            f"SELECT COUNT(*) FROM BMS_Budget_Mst M {base} {app_cond} {f_where}",
            [btype_id] + f_params,
        ) or 0
        approved = DB.fetch_all(
            f"{select_cols} {base} {app_cond} {f_where} ORDER BY FY.date1 DESC, M.pk_budgetID DESC OFFSET {offset} ROWS FETCH NEXT {per_page} ROWS ONLY",
            [btype_id] + f_params,
        )
        rejected = DB.fetch_all(
            f"{select_cols} {base} AND ISNULL(M.Status, '') = 'R' {f_where} ORDER BY FY.date1 DESC, M.pk_budgetID DESC OFFSET 0 ROWS FETCH NEXT 15 ROWS ONLY",
            [btype_id] + f_params,
        )
        return unapproved, approved, int(total_app), rejected

    @staticmethod
    def process_exp_approval(data, stage, user_id):
        bid = safe_int(data.get('budget_id') or data.get('pk_id'), 0)
        if not bid:
            return False, 'warning', 'Please select a budget proposal from the Un-Approved list first.'
        st = (safe_str(data.get('action_status'), 10) or 'APPROVE').upper()
        st_code = 'R' if st.startswith('R') else 'A'
        rem = safe_str(data.get('remarks'), 250)
        uid = safe_str(user_id, 25) or 'LU-1'
        soe_ids = [safe_int(x, 0) for x in data.getlist('exp_soe_id') if safe_int(x, 0)] if hasattr(data, 'getlist') else []
        if soe_ids and st_code == 'A':
            tot = 0.0
            for sid in soe_ids:
                val = safe_float(data.get(f'exp_amt_{sid}'), 0.0, 0.0)
                srem = safe_str(data.get(f'exp_rem_{sid}'), 250)
                tot += val
                if stage == 'sanction':
                    DB.execute("UPDATE BMS_Budget_Dtl SET SanctionAmount=?, Remarks=? WHERE fk_budgetID=? AND fk_budgetheadid=?", [val, srem, bid, sid])
                elif stage == 'aao':
                    DB.execute("UPDATE BMS_Budget_Dtl SET ApproveAmountAAO=?, ApprovReqAmount=?, Remarks=? WHERE fk_budgetID=? AND fk_budgetheadid=?", [val, val, srem, bid, sid])
                elif stage == 'compt_cons':
                    DB.execute("UPDATE BMS_Budget_Dtl SET ApproveAmountComptrCons=?, ApprovReqAmount=?, Remarks=? WHERE fk_budgetID=? AND fk_budgetheadid=?", [val, val, srem, bid, sid])
                elif stage == 'consolidated':
                    DB.execute("UPDATE BMS_Budget_Dtl SET ApproveAmountVC=?, ApprovReqAmount=?, Remarks=? WHERE fk_budgetID=? AND fk_budgetheadid=?", [val, val, srem, bid, sid])
                else:
                    DB.execute("UPDATE BMS_Budget_Dtl SET ApprovReqAmount=?, Remarks=? WHERE fk_budgetID=? AND fk_budgetheadid=?", [val, srem, bid, sid])
            if stage == 'sanction':
                DB.execute("UPDATE BMS_Budget_Scheme_Dtl SET TotalSanctionAmount=? WHERE fk_budgetid=?", [tot, bid])
            else:
                DB.execute("UPDATE BMS_Budget_Scheme_Dtl SET TotalApprovReqAmount=? WHERE fk_budgetid=?", [tot, bid])
        return BudgetManagementModel.approve_or_sanction_budget(bid, stage, st_code, rem, uid)

    @staticmethod
    def finalize_consolidated_budget(data, btype_id, user_id, undo=False):
        fin_id = safe_str(data.get('cons_fin_id'), 15)
        fund_id = safe_str(data.get('cons_fund_id'), 15)
        anc_id = safe_int(data.get('cons_anc_id'), 0)
        if not (fin_id and fund_id and anc_id):
            return False, 'Financial Year, Fund Type, and Scheme are required for consolidated action.'
        val = 0 if undo else 1
        cnt = DB.fetch_scalar("""
            SELECT COUNT(*) FROM BMS_Budget_Mst M
            INNER JOIN BMS_Budget_Scheme_Dtl SD ON SD.fk_budgetid = M.pk_budgetID
            WHERE ISNULL(M.fk_budgetcatid, 2) = 2 AND M.fk_budgetType = ?
              AND M.fk_finid = ? AND M.fk_fundType = ? AND SD.fk_anc = ?
        """, [btype_id, fin_id, fund_id, anc_id]) or 0
        if not cnt:
            return False, 'No matching Expense budgets found for the selected Financial Year, Fund Type, and Scheme.'
        DB.execute("""
            UPDATE M SET M.IsConsSubmit = ?, M.IsFinalize = ?, M.Fk_UpdUserId = ?, M.Fk_UpdDateId = ?
            FROM BMS_Budget_Mst M
            INNER JOIN BMS_Budget_Scheme_Dtl SD ON SD.fk_budgetid = M.pk_budgetID
            WHERE ISNULL(M.fk_budgetcatid, 2) = 2 AND M.fk_budgetType = ?
              AND M.fk_finid = ? AND M.fk_fundType = ? AND SD.fk_anc = ?
        """, [val, val, safe_str(user_id, 15) or 'LU-1', BudgetManagementModel._get_date_id(), btype_id, fin_id, fund_id, anc_id])
        lbl = 'Undo Finalize Consolidated Budget' if undo else 'Finalize Consolidated Budget'
        return True, f'{lbl} completed for {cnt} matching budget proposal(s).'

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
        return DB.fetch_all("SELECT Pk_FundCatID AS id, Category AS name, ISNULL(Remaks, '') AS remarks FROM Acct_FundCategory_Mst ORDER BY Category ASC")

    @staticmethod
    def get_fund_types(include_dash=False):
        where = "" if include_dash else "WHERE ISNULL(F.fundtype, '') NOT IN ('', '---')"
        return DB.fetch_all(f"""
            SELECT F.pk_fundid AS id, F.fundtype AS name, ISNULL(FC.Category, '') AS category_name,
                   ISNULL(FA.fundingAgencyName, '') AS agency_name, F.fk_fundcatid, F.fk_fundagencyid, F.OrderNo
            FROM fundtype_master F
            LEFT JOIN Acct_FundCategory_Mst FC ON F.fk_fundcatid = FC.Pk_FundCatID
            LEFT JOIN Acct_Funding_Agency_Mst FA ON F.fk_fundagencyid = FA.pk_fundAgencyId
            {where}
            ORDER BY F.fundtype ASC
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
        rem = safe_str(data.get('remarks'), 250)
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
            ORDER BY {"M.pk_budgetID ASC" if cat_id == 1 else "FY.date1 DESC, M.pk_budgetID DESC"}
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
    def get_income_budget_lines(budget_id=None, fin_id='', ddo_id='', sector_id=1):
        bid = safe_int(budget_id, 0)
        if bid:
            hdr = DB.fetch_one("SELECT fk_finid, fk_ddoID, fk_SectorID FROM BMS_Budget_Mst WHERE pk_budgetID = ?", [bid])
            if not hdr:
                return {'labels': BudgetManagementModel._income_fy_labels(fin_id), 'rows': []}
            fin_id = hdr['fk_finid']
            ddo_id = hdr['fk_ddoID']
            sector_id = hdr['fk_SectorID'] or 1
            raw_rows = DB.fetch_all("""
                SELECT SD.Pk_SID AS sid, SD.fk_anc AS anc_id,
                       ISNULL(H.Headcode, '') AS scheme_code,
                       ISNULL(H.HeadDescription, '') AS scheme_desc,
                       ISNULL(SD.TotalAmount, 0) AS anticipated,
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
            sec = safe_int(sector_id, 1) or 1
            raw_rows = DB.fetch_all("""
                SELECT 0 AS sid, T.fk_anc AS anc_id,
                       ISNULL(H.Headcode, '') AS scheme_code,
                       ISNULL(H.HeadDescription, '') AS scheme_desc,
                       CAST(0.00 AS DECIMAL(18,2)) AS anticipated,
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
        # Look up historical Actual (FY-3, type 7), Revised (FY-2, type 3), Budgeted (FY-1, type 1)
        hist_map = {}
        if ddo_id and raw_rows:
            hist_rows = DB.fetch_all("""
                SELECT SD.fk_anc AS anc_id, M.fk_budgetType AS btype, YEAR(FY.date1) AS yr,
                       SUM(ISNULL(SD.TotalAmount, 0)) AS amt
                FROM BMS_Budget_Mst M
                INNER JOIN BMS_Budget_Scheme_Dtl SD ON SD.fk_budgetid = M.pk_budgetID
                INNER JOIN SAL_Financial_Year FY ON M.fk_finid = FY.pk_finid
                WHERE M.fk_budgetcatid = 1 AND M.fk_ddoID = ? AND ISNULL(M.fk_SectorID, 1) = ?
                  AND YEAR(FY.date1) IN (?, ?, ?)
                GROUP BY SD.fk_anc, M.fk_budgetType, YEAR(FY.date1)
            """, [ddo_id, safe_int(sector_id, 1) or 1, y1 - 3, y1 - 2, y1 - 1])
            for h in hist_rows:
                hist_map[(h['anc_id'], h['btype'], int(h['yr']))] = float(h['amt'] or 0)

        out = []
        for r in raw_rows:
            anc = r['anc_id']
            act_p3 = hist_map.get((anc, 7, y1 - 3), 0.0)
            rev_p2 = hist_map.get((anc, 3, y1 - 2), 0.0)
            bud_p1 = hist_map.get((anc, 1, y1 - 1), 0.0)
            ant = float(r['anticipated'] or 0.0)
            out.append({
                'sid': r['sid'],
                'anc_id': anc,
                'scheme_code': r['scheme_code'],
                'scheme_desc': r['scheme_desc'],
                'actual_prev3': round(act_p3, 2),
                'revised_prev2': round(rev_p2, 2),
                'budgeted_prev1': round(bud_p1, 2),
                'anticipated': round(ant, 2),
                'var1': round(bud_p1 - rev_p2, 2),
                'var2': round(ant - bud_p1, 2),
                'remarks': r['remarks'] or '',
                'soi_id': r['soi_id'],
                'soi_name': r['soi_name'] or '',
            })
        return {'labels': labels, 'rows': out}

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
    def process_income_approval(budget_id, stage, status, remarks, user_id, form_data=None):
        bid = safe_int(budget_id, 0)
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

        DB.execute("""
            INSERT INTO BMS_BudgetApproval_Detail (fk_budgetId, ApprovedStatus, ApprovedRemark, fk_userId, ApprovalDate, isSubmit, [Level])
            VALUES (?, ?, ?, ?, GETDATE(), 1, ?)
        """, [bid, st, rem, uid, BudgetManagementModel._stage_level_int(stage)])

        sids = DB.fetch_all("SELECT Pk_SID, TotalAmount, TotalApprovReqAmount FROM BMS_Budget_Scheme_Dtl WHERE fk_budgetid = ?", [bid])
        for s in sids:
            sid = s['Pk_SID']
            if stage == 'sanction':
                val = safe_float((form_data.get(f'inc_app_amt_{sid}') if form_data else None), float(s['TotalApprovReqAmount'] or s['TotalAmount'] or 0), 0.0)
                if st == 'A':
                    DB.execute("UPDATE BMS_Budget_Scheme_Dtl SET TotalSanctionAmount = ? WHERE Pk_SID = ?", [val, sid])
            else:
                val = safe_float((form_data.get(f'inc_app_amt_{sid}') if form_data else None), float(s['TotalAmount'] or 0), 0.0)
                if st == 'A':
                    DB.execute("UPDATE BMS_Budget_Scheme_Dtl SET TotalApprovReqAmount = ? WHERE Pk_SID = ?", [val, sid])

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
    def save_budget_proposal(data, cat_id, budget_type_id, user_id):
        pk_id = safe_int(data.get('pk_id'), 0)
        fin_id = safe_str(data.get('fin_id'), 15)
        ddo_id = safe_str(data.get('ddo_id'), 15)
        sec_id = safe_int(data.get('sector_id'), 1) or 1
        fund_id = safe_str(data.get('fund_id'), 15)
        anc_id = safe_int(data.get('anc_id'), 0) or None
        soe_id = safe_int(data.get('soe_id'), 0) or None
        manual_code = safe_str(data.get('manual_code'), 50)
        amt = safe_float(data.get('amount'), 0.0, 0.0)
        rem = safe_str(data.get('remarks'), 250)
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
                a_amt = safe_float(data.get(f'inc_amt_{a_id}'), 0.0, 0.0)
                a_rem = safe_str(data.get(f'inc_rem_{a_id}'), 250)
                a_soi = safe_int(data.get(f'inc_soi_{a_id}'), 0) or None
                if a_amt > 0 and not a_soi:
                    return False, 'Please select Source Of Income for every scheme with Anticipated Income > 0.'
                scheme_lines.append((a_id, a_amt, a_rem, a_soi))
            if not any(x[1] > 0 for x in scheme_lines):
                return False, 'Please enter a positive Anticipated Income for at least one scheme.'

            if pk_id:
                DB.execute("""
                    UPDATE BMS_Budget_Mst SET fk_finid=?, fk_fundType=?, fk_SectorID=?, fk_ddoID=?, ManualBudgetCode=?,
                           IsSubmit=?, Reason=?, Fk_UpdUserId=?, Fk_UpdDateId=? WHERE pk_budgetID=? AND ISNULL(IsSubmit, 0) = 0
                """, [fin_id, fund_id, sec_id, ddo_id, manual_code, is_sub, rem, uid, did, pk_id])
                DB.execute("DELETE FROM BMS_Budget_Scheme_Dtl WHERE fk_budgetid = ?", [pk_id])
                for a_id, a_amt, a_rem, a_soi in scheme_lines:
                    DB.execute(
                        "INSERT INTO BMS_Budget_Scheme_Dtl (fk_budgetid, fk_anc, TotalAmount, Remarks, fk_Soid) VALUES (?, ?, ?, ?, ?)",
                        [pk_id, a_id, a_amt, a_rem, a_soi],
                    )
                return True, f'Income Budget Allocation #{pk_id} updated successfully.'

            fy_row = DB.fetch_one("SELECT CAST(YEAR(date1) AS VARCHAR(4)) + '-' + CAST(YEAR(date2) AS VARCHAR(4)) AS fy FROM SAL_Financial_Year WHERE pk_finid = ?", [fin_id])
            fy_txt = (fy_row['fy'] if fy_row else '') or datetime.now().strftime('%Y')
            tag = {7: 'ACT', 1: 'EST', 3: 'REV'}.get(budget_type_id, 'EST')
            code = f"CU/{tag} {fy_txt}"[:25]
            DB.execute("""
                INSERT INTO BMS_Budget_Mst
                    (fk_budgetType, fk_finid, fk_fundType, fk_SectorID, fk_ddoID, AutoBudgetCode, ManualBudgetCode,
                     CreationDate, IsSubmit, fk_budgetcatid, Fk_InsUserId, Fk_UpdUserId, Fk_InsDateId, Fk_UpdDateId, Status, Reason)
                VALUES (?, ?, ?, ?, ?, ?, ?, GETDATE(), ?, 1, ?, ?, ?, ?, 'P', ?)
            """, [budget_type_id, fin_id, fund_id, sec_id, ddo_id, code, manual_code or '', is_sub, uid, uid, did, did, rem])
            bid = DB.fetch_scalar("SELECT MAX(pk_budgetID) FROM BMS_Budget_Mst WHERE fk_ddoID = ? AND fk_finid = ? AND fk_budgetcatid = 1", [ddo_id, fin_id])
            if bid:
                for a_id, a_amt, a_rem, a_soi in scheme_lines:
                    DB.execute(
                        "INSERT INTO BMS_Budget_Scheme_Dtl (fk_budgetid, fk_anc, TotalAmount, Remarks, fk_Soid) VALUES (?, ?, ?, ?, ?)",
                        [bid, a_id, a_amt, a_rem, a_soi],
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
                s_amt = safe_float(data.get(f'exp_amt_{sid}'), 0.0, 0.0)
                s_rem = safe_str(data.get(f'exp_rem_{sid}'), 250)
                tot_amt += s_amt
                soe_rows.append((sid, s_amt, s_rem))
            if pk_id:
                DB.execute("""
                    UPDATE BMS_Budget_Mst SET fk_finid=?, fk_fundType=?, fk_SectorID=?, fk_ddoID=?, ManualBudgetCode=?,
                           IsSubmit=?, Reason=?, Fk_UpdUserId=?, Fk_UpdDateId=? WHERE pk_budgetID=? AND ISNULL(IsSubmit, 0) = 0
                """, [fin_id, fund_id, sec_id, ddo_id, manual_code, is_sub, rem, uid, did, pk_id])
                DB.execute("UPDATE BMS_Budget_Scheme_Dtl SET TotalAmount=?, Remarks=? WHERE fk_budgetid=?", [tot_amt, rem, pk_id])
                DB.execute("DELETE FROM BMS_Budget_Dtl WHERE fk_budgetID = ?", [pk_id])
                for sid, s_amt, s_rem in soe_rows:
                    DB.execute("INSERT INTO BMS_Budget_Dtl (fk_budgetID, fk_budgetheadid, Amount, Remarks) VALUES (?, ?, ?, ?)", [pk_id, sid, s_amt, s_rem])
                return True, f'Expense Budget Allocation #{pk_id} {"updated & submitted" if is_sub else "updated"} successfully (Total: Rs. {tot_amt:,.2f}).'

            fy_row = DB.fetch_one("SELECT CAST(YEAR(date1) AS VARCHAR(4)) + '-' + CAST(YEAR(date2) AS VARCHAR(4)) AS fy FROM SAL_Financial_Year WHERE pk_finid = ?", [fin_id])
            fy_txt = (fy_row['fy'] if fy_row else '') or datetime.now().strftime('%Y')
            tag = {7: 'ACT', 1: 'EST', 3: 'REV'}.get(budget_type_id, 'EST')
            code = f"CU/{tag} {fy_txt}"[:25]
            DB.execute("""
                INSERT INTO BMS_Budget_Mst
                    (fk_budgetType, fk_finid, fk_fundType, fk_SectorID, fk_ddoID, AutoBudgetCode, ManualBudgetCode,
                     CreationDate, IsSubmit, fk_budgetcatid, Fk_InsUserId, Fk_UpdUserId, Fk_InsDateId, Fk_UpdDateId, Status, Reason)
                VALUES (?, ?, ?, ?, ?, ?, ?, GETDATE(), ?, 2, ?, ?, ?, ?, 'P', ?)
            """, [budget_type_id, fin_id, fund_id, sec_id, ddo_id, code, manual_code or '', is_sub, uid, uid, did, did, rem])
            bid = DB.fetch_scalar("SELECT MAX(pk_budgetID) FROM BMS_Budget_Mst WHERE fk_ddoID = ? AND fk_finid = ? AND fk_budgetcatid = 2", [ddo_id, fin_id])
            if bid:
                DB.execute("INSERT INTO BMS_Budget_Scheme_Dtl (fk_budgetid, fk_anc, TotalAmount, Remarks) VALUES (?, ?, ?, ?)", [bid, anc_id, tot_amt, rem])
                for sid, s_amt, s_rem in soe_rows:
                    DB.execute("INSERT INTO BMS_Budget_Dtl (fk_budgetID, fk_budgetheadid, Amount, Remarks) VALUES (?, ?, ?, ?)", [bid, sid, s_amt, s_rem])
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
    def delete_budget_proposal(budget_id):
        bid = safe_int(budget_id, 0)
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
    def undo_submit_budget(budget_id):
        bid = safe_int(budget_id, 0)
        row = DB.fetch_one("SELECT pk_budgetID, ISNULL(IsSubmit, 0) AS sub, ISNULL(IsApprove, 0) AS app, ISNULL(IsSanction, 0) AS sanc FROM BMS_Budget_Mst WHERE pk_budgetID = ?", [bid])
        if not row:
            return False, 'Budget proposal not found.'
        if row['app'] or row['sanc']:
            return False, 'Approved/Sanctioned proposals cannot be un-submitted.'
        DB.execute("UPDATE BMS_Budget_Mst SET IsSubmit = 0 WHERE pk_budgetID = ?", [bid])
        return True, f'Budget Proposal #{bid} unlocked (Undo Submit) successfully.'

    @staticmethod
    def approve_or_sanction_budget(budget_id, stage, status, remarks, user_id, new_amount=None, letter_no=''):
        bid = safe_int(budget_id, 0)
        st = (safe_str(status, 2) or 'A').upper()[:1]
        rem = safe_str(remarks, 250)
        uid = safe_str(user_id, 25)
        row = DB.fetch_one("SELECT pk_budgetID, ISNULL(IsApprove, 0) AS app, ISNULL(IsSanction, 0) AS sanc FROM BMS_Budget_Mst WHERE pk_budgetID = ?", [bid])
        if not row:
            return False, 'warning', 'Budget record not found.'
        if stage == 'sanction' and st == 'A' and row['sanc']:
            return False, 'warning', f'Budget #{bid} is already sanctioned.'

        DB.execute("""
            INSERT INTO BMS_BudgetApproval_Detail (fk_budgetId, ApprovedStatus, ApprovedRemark, fk_userId, ApprovalDate, isSubmit, [Level])
            VALUES (?, ?, ?, ?, GETDATE(), 1, ?)
        """, [bid, st, rem, uid, BudgetManagementModel._stage_level_int(stage)])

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
                       [1 if st == 'A' else 0, 1 if st == 'A' else 0, st, rem, bid])
            if st == 'A':
                DB.execute("UPDATE BMS_Budget_Dtl SET SanctionAmount = CASE WHEN ISNULL(SanctionAmount, 0) = 0 THEN ISNULL(NULLIF(ApprovReqAmount, 0), Amount) ELSE SanctionAmount END WHERE fk_budgetID = ?", [bid])
                DB.execute("UPDATE BMS_Budget_Scheme_Dtl SET TotalSanctionAmount = CASE WHEN ISNULL(TotalSanctionAmount, 0) = 0 THEN ISNULL(NULLIF(TotalApprovReqAmount, 0), TotalAmount) ELSE TotalSanctionAmount END WHERE fk_budgetid = ?", [bid])
            return True, 'success', f"Budget #{bid} {'Sanctioned' if st == 'A' else 'Returned'} successfully."

        col_map = {
            'dept': 'IsApprove',
            'co': 'IsApprove',
            'aao': 'IsApproveAAO',
            'compt_cons': 'IsApproveComptrollerCons',
            'consolidated': 'IsApproveVC',
        }
        flag_col = col_map.get(stage, 'IsApprove')
        DB.execute(f"UPDATE BMS_Budget_Mst SET {flag_col} = ?, Status = ?, Reason = ? WHERE pk_budgetID = ?",
                   [1 if st == 'A' else 0, st, rem, bid])
        if st == 'A':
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
    # RE-APPROPRIATION, SUB-DEPT ALLOCATION & REALLOCATION (EXACT LIVE COLUMNS)
    # ------------------------------------------------------------------
    @staticmethod
    def get_reappropriations(filters, transfer_mode='reapp', page=1, per_page=10):
        offset = max(0, (page - 1) * per_page)
        where, params = "WHERE 1=1", []
        if filters.get('fin_id'):
            where += " AND M.fk_finid = ?"
            params.append(filters['fin_id'])
        if filters.get('ddo_id'):
            where += " AND (M.fk_fromddoid = ? OR M.fk_toddoid = ?)"
            params.extend([filters['ddo_id'], filters['ddo_id']])
        if filters.get('fund_id'):
            where += " AND M.fk_fundid = ?"
            params.append(filters['fund_id'])
        if transfer_mode == 'realloc':
            where += " AND M.fk_fromddoid <> M.fk_toddoid"
        elif transfer_mode == 'subdept':
            where += " AND UPPER(LTRIM(RTRIM(ISNULL(M.TransferType, '')))) = 'A'"
        total = DB.fetch_scalar(f"SELECT COUNT(*) FROM BMS_BudgetReAppropriation_Mst M {where}", params) or 0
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
                   ISNULL(FH.Headcode, '') + CASE WHEN ISNULL(FH.HeadDescription, '') <> '' THEN '/' + FH.HeadDescription ELSE '' END AS from_scheme,
                   ISNULL(TH.Headcode, ISNULL(FH.Headcode, '')) + CASE WHEN ISNULL(TH.HeadDescription, ISNULL(FH.HeadDescription, '')) <> '' THEN '/' + ISNULL(TH.HeadDescription, FH.HeadDescription) ELSE '' END AS to_scheme,
                   ISNULL(FS.Description, '-') AS from_soe,
                   ISNULL(TS.Description, '-') AS to_soe,
                   ISNULL(T.Amount, 0) AS amount,
                   ISNULL(M.Reason, '') AS reason,
                   ISNULL(M.TransferType, '') AS transfer_type
            FROM BMS_BudgetReAppropriation_Mst M
            LEFT JOIN BMS_BudgetReAppropriation_Trn T ON T.Fk_ReAppID = M.Pk_ReAppID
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
            ORDER BY M.CreationDate DESC, M.Pk_ReAppID DESC
            OFFSET {offset} ROWS FETCH NEXT {per_page} ROWS ONLY
        """, params)
        return rows, int(total)

    @staticmethod
    def save_reappropriation(data, user_id, transfer_type='Reappropriation'):
        fin_id = safe_str(data.get('fin_id') or data.get('fin_id_hid'), 15)
        from_ddo = safe_str(data.get('from_ddo_id') or data.get('from_ddo_id_hid'), 15)
        to_ddo = safe_str(data.get('to_ddo_id') or data.get('to_ddo_id_hid'), 15) or from_ddo
        fund_id = safe_str(data.get('fund_id'), 15)
        to_fund_id = safe_str(data.get('to_fund_id'), 15) or fund_id
        sec_id = safe_int(data.get('sector_id'), 1) or 1
        to_sec_id = safe_int(data.get('to_sector_id'), 0) or sec_id
        anc_id = safe_int(data.get('anc_id'), 0)
        to_anc_id = safe_int(data.get('to_anc_id'), 0) or anc_id
        from_soe = safe_int(data.get('from_soe_id'), 0)
        to_soe = safe_int(data.get('to_soe_id'), 0)
        amt = safe_float(data.get('amount'), 0.0, 0.0)
        reason = safe_str(data.get('reason'), 255) or safe_str(transfer_type, 255)
        entry_dt = safe_date_iso(data.get('entry_date')) or datetime.now().strftime('%Y-%m-%d')
        tt_raw = (transfer_type or 'R').strip().upper()
        tt_code = 'A' if (tt_raw == 'A' or 'SUB' in tt_raw or 'ALLOCATION' in tt_raw) else 'R'
        if not (fin_id and from_ddo and fund_id and anc_id and from_soe and to_soe and amt > 0):
            return False, 'Financial Year, Fund Type, Department, Scheme, From/To SOE, and positive Amount are required.'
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
        return True, f'{transfer_type} of Rs. {amt:,.2f} saved successfully.'

    # ------------------------------------------------------------------
    # ALL 14 BUDGET REPORTS (LIVE CASCADES, BM10 WORKSHEET, 39-COL PIVOT)
    # ------------------------------------------------------------------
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
                       ISNULL(H.Headcode, '') + CASE WHEN ISNULL(H.HeadDescription, '') <> '' THEN ' - ' + H.HeadDescription ELSE '' END AS ddo_dept_scheme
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
            mst = DB.fetch_one(f"SELECT TOP 1 pk_GA, ISNULL(IsSubmit, 0) AS is_submit FROM BMS_Bm10_Mst {where} ORDER BY pk_GA DESC", params)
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
        return {'ga_id': (mst['pk_GA'] if mst else None), 'is_submit': bool(mst['is_submit']) if mst else False, 'rows': rows}

    @staticmethod
    def get_ddo_soe_pivot(fin_id='', fund_cat_id='', btype_id='', fund_id='', suppress_zero=False):
        soes = DB.fetch_all("SELECT Pk_BudgetHeadId AS id, Description AS name FROM BMS_BudgetHead_Mst ORDER BY Description ASC")
        soe_names = [s['name'] for s in soes]
        soe_id_to_idx = {s['id']: i for i, s in enumerate(soes)}
        where, params = "WHERE ISNULL(M.fk_budgetcatid, 2) = 2", []
        if fin_id:
            where += " AND M.fk_finid = ?"
            params.append(fin_id)
        if btype_id:
            where += " AND M.fk_budgetType = ?"
            params.append(safe_int(btype_id, 1))
        if fund_id:
            where += " AND M.fk_fundType = ?"
            params.append(fund_id)
        elif fund_cat_id:
            where += " AND F.fk_fundcatid = ?"
            params.append(safe_int(fund_cat_id, 0))
        raw = DB.fetch_all(f"""
            SELECT ISNULL(H.Headcode, '') AS scheme_no,
                   ISNULL(D.Description, M.fk_ddoID) AS ddo_name,
                   DT.fk_budgetheadid AS soe_id,
                   SUM(ISNULL(DT.Amount, 0)) AS amt
            FROM BMS_Budget_Mst M
            INNER JOIN BMS_Budget_Dtl DT ON DT.fk_budgetID = M.pk_budgetID
            LEFT JOIN BMS_Budget_Scheme_Dtl SD ON SD.fk_budgetid = M.pk_budgetID
            LEFT JOIN Acct_HeadCode H ON SD.fk_anc = H.pk_anc
            LEFT JOIN DDO_Mst D ON M.fk_ddoID = D.pk_ddoid
            LEFT JOIN fundtype_master F ON M.fk_fundType = F.pk_fundid
            {where}
            GROUP BY H.Headcode, D.Description, M.fk_ddoID, DT.fk_budgetheadid
            ORDER BY H.Headcode, ddo_name
        """, params)
        grouped = {}
        for r in raw:
            key = (r['scheme_no'], r['ddo_name'])
            if key not in grouped:
                grouped[key] = [0.0] * len(soes)
            idx = soe_id_to_idx.get(r['soe_id'])
            if idx is not None:
                grouped[key][idx] += float(r['amt'] or 0.0)
        pivot_rows = []
        col_totals = [0.0] * len(soes)
        grand_total = 0.0
        sno = 1
        for (sc_no, ddo_name), vals in grouped.items():
            row_tot = sum(vals)
            if suppress_zero and row_tot == 0:
                continue
            for i, v in enumerate(vals):
                col_totals[i] += v
            grand_total += row_tot
            pivot_rows.append({'sno': sno, 'scheme_no': sc_no, 'ddo_name': ddo_name, 'vals': vals, 'total': row_tot})
            sno += 1
        fy_name = DB.fetch_scalar("SELECT CAST(YEAR(date1) AS VARCHAR(4)) + '-' + CAST(YEAR(date2) AS VARCHAR(4)) FROM SAL_Financial_Year WHERE pk_finid = ?", [fin_id]) or fin_id
        return {'fy_name': fy_name, 'soe_names': soe_names, 'rows': pivot_rows, 'col_totals': col_totals, 'grand_total': grand_total}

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

        if slug in ('scheme_wise_report', 'budget_control_register', 'consolidated_all_controlling'):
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
