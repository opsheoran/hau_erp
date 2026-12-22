from datetime import datetime
from app.db import DB
from app.security import safe_date_iso, safe_float, safe_int, safe_str


class FinancialAccountsModel:
    """SQL Server data access layer for Financial Accounts (Module 14 — all 107 active live pages)."""

    # ------------------------------------------------------------------
    # DASHBOARD CHARTS (2 LIVE HIGHCHARTS CARDS ON Admin_Home.aspx?MID=MTQ=)
    # ------------------------------------------------------------------
    @staticmethod
    def get_locations():
        return DB.fetch_all("SELECT pk_locid AS id, locname AS name FROM Location_Mst WHERE ISNULL(locname,'') <> '' ORDER BY locname")

    @staticmethod
    def get_default_dashboard_fin_id():
        row = DB.fetch_one("""
            SELECT TOP 1 V.fk_finid AS id
            FROM Acct_Voucher_Master V
            INNER JOIN SAL_Financial_Year FY ON V.fk_finid = FY.pk_finid
            ORDER BY FY.date1 DESC
        """)
        if row:
            return row['id']
        return FinancialAccountsModel.get_active_fin_year()['id']

    @staticmethod
    def get_dashboard_voucher_stats(fin_id='', loc_id=''):
        where, params = "WHERE ISNULL(V.IsCancel, 0) = 0", []
        if fin_id:
            where += " AND V.fk_finid = ?"
            params.append(fin_id)
        if loc_id:
            where += " AND V.fk_locid = ?"
            params.append(loc_id)
        rows = DB.fetch_all(f"""
            SELECT ISNULL(VT.VoucherName, 'VOUCHER') AS vtype,
                   COUNT(*) AS total,
                   SUM(CASE WHEN ISNULL(V.Approved, 0) = 1 THEN 1 ELSE 0 END) AS approved,
                   SUM(CASE WHEN ISNULL(V.Approved, 0) = 0 THEN 1 ELSE 0 END) AS disapproved
            FROM Acct_Voucher_Master V
            LEFT JOIN Acct_VoucherType_Master VT ON V.fk_vtid = VT.pk_vtid
            {where}
            GROUP BY ISNULL(VT.VoucherName, 'VOUCHER')
            ORDER BY vtype ASC
        """, params)
        return {
            'categories': [r['vtype'] for r in rows],
            'totals': [int(r['total'] or 0) for r in rows],
            'approved': [int(r['approved'] or 0) for r in rows],
            'disapproved': [int(r['disapproved'] or 0) for r in rows],
        }

    # ------------------------------------------------------------------
    # COMMON LOOKUPS
    # ------------------------------------------------------------------
    @staticmethod
    def get_fin_years():
        return DB.fetch_all("""
            SELECT pk_finid AS id,
                   CAST(YEAR(date1) AS VARCHAR(4)) + '-' + CAST(YEAR(date2) AS VARCHAR(4)) AS name,
                   CONVERT(VARCHAR(10), date1, 103) AS start_dmy,
                   CONVERT(VARCHAR(10), date2, 103) AS end_dmy,
                   CONVERT(VARCHAR(10), date1, 23) AS start_iso,
                   CONVERT(VARCHAR(10), date2, 23) AS end_iso
            FROM SAL_Financial_Year ORDER BY date1 DESC
        """)

    @staticmethod
    def get_active_fin_year(user_id=None):
        if user_id:
            row = DB.fetch_one("""
                SELECT TOP 1 FY.pk_finid AS id,
                       CAST(YEAR(FY.date1) AS VARCHAR(4)) + '-' + CAST(YEAR(FY.date2) AS VARCHAR(4)) AS name,
                       CONVERT(VARCHAR(10), FY.date1, 103) AS start_dmy,
                       CONVERT(VARCHAR(10), FY.date2, 103) AS end_dmy
                FROM Acct_User_Configuration C
                INNER JOIN SAL_Financial_Year FY ON C.finid = FY.pk_finid
                WHERE C.userid = ?
            """, [str(user_id)])
            if row:
                return row
        row = DB.fetch_one("""
            SELECT TOP 1 pk_finid AS id,
                   CAST(YEAR(date1) AS VARCHAR(4)) + '-' + CAST(YEAR(date2) AS VARCHAR(4)) AS name,
                   CONVERT(VARCHAR(10), date1, 103) AS start_dmy,
                   CONVERT(VARCHAR(10), date2, 103) AS end_dmy
            FROM SAL_Financial_Year WHERE active = 'Y' OR active = '1' ORDER BY date1 DESC
        """)
        if row:
            return row
        return DB.fetch_one("""
            SELECT TOP 1 pk_finid AS id,
                   CAST(YEAR(date1) AS VARCHAR(4)) + '-' + CAST(YEAR(date2) AS VARCHAR(4)) AS name,
                   CONVERT(VARCHAR(10), date1, 103) AS start_dmy,
                   CONVERT(VARCHAR(10), date2, 103) AS end_dmy
            FROM SAL_Financial_Year ORDER BY date1 DESC
        """) or {'id': 'ES-28', 'name': '2025-2026', 'start_dmy': '01/04/2025', 'end_dmy': '31/03/2026'}

    @staticmethod
    def get_ddos():
        return DB.fetch_all("SELECT pk_ddoid AS id, Description AS name FROM DDO_Mst WHERE ISNULL(Description, '') <> '' ORDER BY Description")

    @staticmethod
    def get_sectors():
        return DB.fetch_all("SELECT Pk_SectorId AS id, Description AS name FROM BMS_Sector_Mst ORDER BY ISNULL(Sorder, 9999), Description")

    @staticmethod
    def get_fund_types():
        return DB.fetch_all("SELECT pk_fundid AS id, fundtype AS name FROM fundtype_master WHERE ISNULL(fundtype, '') NOT IN ('', '---') ORDER BY fundtype")

    @staticmethod
    def get_schemes(fund_id=None, limit=800):
        if fund_id:
            return DB.fetch_all(f"""
                SELECT TOP {int(limit)} pk_anc AS id, ISNULL(Headcode, '') + ' - ' + ISNULL(HeadDescription, '') AS name
                FROM Acct_HeadCode WHERE fk_fundid = ? AND ISNULL(Active, 1) = 1 ORDER BY Headcode
            """, [fund_id])
        return DB.fetch_all(f"""
            SELECT TOP {int(limit)} pk_anc AS id, ISNULL(Headcode, '') + ' - ' + ISNULL(HeadDescription, '') AS name
            FROM Acct_HeadCode WHERE ISNULL(Active, 1) = 1 ORDER BY Headcode
        """)

    @staticmethod
    def get_voucher_types():
        return DB.fetch_all("SELECT pk_vtid AS id, VoucherName AS name FROM Acct_VoucherType_Master ORDER BY pk_vtid")

    @staticmethod
    def get_payment_modes():
        return DB.fetch_all("SELECT Pk_PaymentMode AS id, Description AS name FROM Acct_PaymentMode ORDER BY Pk_PaymentMode")

    @staticmethod
    def get_groups():
        return DB.fetch_all("""
            SELECT G.pk_grid AS id, G.GroupName AS name, ISNULL(P.GroupName, '-') AS parent_name,
                   ISNULL(G.GroupNature, '') AS nature, ISNULL(G.GroupType, '') AS group_type,
                   ISNULL(G.GroupAlias, '') AS alias, ISNULL(G.IsSchemeDependent, 0) AS is_scheme_dep,
                   G.fk_Parentgrid
            FROM Acct_Group_Master G
            LEFT JOIN Acct_Group_Master P ON G.fk_Parentgrid = P.pk_grid
            ORDER BY G.GroupName
        """)

    @staticmethod
    def get_ledgers(group_id=None, group_type=None, limit=800):
        where, params = "WHERE 1=1", []
        if group_id:
            where += " AND L.fk_grid = ?"
            params.append(safe_int(group_id, 0))
        if group_type:
            where += " AND LTRIM(RTRIM(ISNULL(G.GroupType, ''))) = ?"
            params.append(group_type)
        return DB.fetch_all(f"""
            SELECT TOP {int(limit)} L.pk_lid AS id, L.LedgerName AS name,
                   ISNULL(L.DisplayLedgerName, L.LedgerName) AS display_name,
                   ISNULL(G.GroupName, '') AS group_name, ISNULL(G.GroupNature, '') AS nature,
                   ISNULL(G.GroupType, '') AS group_type, L.fk_grid
            FROM Acct_Ledger_Master L
            LEFT JOIN Acct_Group_Master G ON L.fk_grid = G.pk_grid
            {where} ORDER BY L.LedgerName
        """, params)

    @staticmethod
    def get_soes():
        return DB.fetch_all("SELECT Pk_BudgetHeadId AS id, ISNULL(BudgetHeadCode, '') + ' - ' + Description AS name FROM BMS_BudgetHead_Mst ORDER BY BudgetHeadCode, Description")

    @staticmethod
    def get_bill_types():
        return DB.fetch_all("SELECT pk_billTypeId AS id, Billtype AS name FROM Acct_BillType_Mst WHERE ISNULL(Active, 1) = 1 ORDER BY Billtype")

    @staticmethod
    def get_fee_types():
        return DB.fetch_all("SELECT Pk_FeeId AS id, FeeType AS name, ISNULL(Remarks, '') AS remarks, ISNULL(IsForCashReceipt, 0) AS is_cash FROM Acct_FeeType_Mst ORDER BY FeeType")

    @staticmethod
    def get_groups_paginated(page=1, per_page=10, parent_id='', nature=''):
        offset = max(0, (page - 1) * per_page)
        where, params = "WHERE 1=1", []
        if parent_id:
            where += " AND G.fk_Parentgrid = ?"
            params.append(safe_int(parent_id, 0))
        if nature and nature != 'All':
            where += " AND UPPER(LTRIM(RTRIM(ISNULL(G.GroupNature, '')))) LIKE ?"
            params.append(f"{nature[0].upper()}%")
        total = DB.fetch_scalar(f"SELECT COUNT(*) FROM Acct_Group_Master G {where}", params) or 0
        rows = DB.fetch_all(f"""
            SELECT G.pk_grid AS id, G.GroupName AS name,
                   ISNULL(G.GroupAlias, G.GroupName) AS alias,
                   ISNULL(P.GroupName, 'Primary') AS parent_name,
                   ISNULL(G.GroupNature, '') AS nature,
                   CASE UPPER(LTRIM(RTRIM(ISNULL(G.GroupNature, ''))))
                        WHEN 'A' THEN 'Asset' WHEN 'L' THEN 'Liability'
                        WHEN 'I' THEN 'Income' WHEN 'E' THEN 'Expenses'
                        ELSE ISNULL(G.GroupNature, '') END AS nature_label,
                   ISNULL(G.GroupType, '') AS group_type,
                   ISNULL(G.IsSchemeDependent, 0) AS is_scheme_dep,
                   G.fk_Parentgrid,
                   CASE WHEN G.fk_Parentgrid IS NULL OR G.fk_Parentgrid = 0 OR G.GroupName IN ('Direct Expense','Current Assets','Cash In Hand','Cash at Bank','Current Liabilities & Provisions','Medical Expenses') THEN 1 ELSE 0 END AS is_system
            FROM Acct_Group_Master G
            LEFT JOIN Acct_Group_Master P ON G.fk_Parentgrid = P.pk_grid
            {where}
            ORDER BY G.pk_grid ASC
            OFFSET {offset} ROWS FETCH NEXT {per_page} ROWS ONLY
        """, params)
        return rows, int(total)

    @staticmethod
    def get_schedules_paginated(page=1, per_page=10):
        offset = max(0, (page - 1) * per_page)
        total = DB.fetch_scalar("SELECT COUNT(*) FROM Acct_Schedule_Mst") or 0
        rows = DB.fetch_all(f"""
            SELECT S.pk_sc AS id, ISNULL(S.Code, CAST(S.pk_sc AS VARCHAR(10))) AS code,
                   S.schedulename AS name, ISNULL(S.scheduledescription, '') AS description,
                   ISNULL(G.GroupName, '-') AS group_name, S.fk_grid
            FROM Acct_Schedule_Mst S
            LEFT JOIN Acct_Group_Master G ON S.fk_grid = G.pk_grid
            ORDER BY ISNULL(G.GroupName, 'ZZZ') ASC, S.pk_sc ASC
            OFFSET {offset} ROWS FETCH NEXT {per_page} ROWS ONLY
        """)
        return rows, int(total)

    @staticmethod
    def get_schedules():
        return DB.fetch_all("""
            SELECT S.pk_sc AS id, ISNULL(S.Code, CAST(S.pk_sc AS VARCHAR(10))) AS code,
                   S.schedulename AS name, ISNULL(S.scheduledescription, '') AS description,
                   ISNULL(G.GroupName, '-') AS group_name, S.fk_grid
            FROM Acct_Schedule_Mst S
            LEFT JOIN Acct_Group_Master G ON S.fk_grid = G.pk_grid
            ORDER BY ISNULL(G.GroupName, 'ZZZ') ASC, S.pk_sc ASC
        """)

    # ------------------------------------------------------------------
    # ACCOUNT MASTERS CRUD (11 LIVE PAGES)
    # ------------------------------------------------------------------
    @staticmethod
    def save_group(data, loc_id=''):
        pk_id = safe_int(data.get('pk_id'), 0)
        name = safe_str(data.get('group_name'), 200)
        parent = safe_int(data.get('parent_id'), 0) or None
        nature = safe_str(data.get('nature'), 2)
        if not nature and parent:
            nature = DB.fetch_scalar("SELECT TOP 1 GroupNature FROM Acct_Group_Master WHERE pk_grid = ?", [parent]) or 'E'
        nature = nature or 'E'
        gtype = safe_str(data.get('group_type'), 2) or ' '
        alias = safe_str(data.get('alias'), 50)
        sch_dep = 1 if data.get('is_scheme_dep') else 0
        loc_val = safe_str(loc_id, 15) or 'CO-1'
        if not name:
            return False, 'Group Name is required.'
        if pk_id:
            DB.execute("UPDATE Acct_Group_Master SET GroupName=?, fk_Parentgrid=?, GroupNature=?, GroupType=?, GroupAlias=?, IsSchemeDependent=? WHERE pk_grid=?",
                       [name, parent, nature, gtype, alias, sch_dep, pk_id])
            return True, 'Account Group updated successfully.'
        DB.execute("""
            INSERT INTO Acct_Group_Master (GroupName, fk_Parentgrid, GroupNature, GroupType, fk_locationid, SubLedger, GroupInUse, GroupAlias, IsSchemeDependent)
            VALUES (?, ?, ?, ?, ?, 0, 1, ?, ?)
        """, [name, parent, nature, gtype, loc_val, alias, sch_dep])
        return True, 'Account Group saved successfully.'

    @staticmethod
    def delete_group(pk_id):
        return DB.execute("DELETE FROM Acct_Group_Master WHERE pk_grid = ?", [safe_int(pk_id, 0)])

    @staticmethod
    def get_parent_ledger_cats():
        return DB.fetch_all("SELECT PK_ParentLedCatID AS id, ParentLedgerCategory AS name, ISNULL(OrderLevel, 0) AS ord, ISNULL(CatType, '') AS cat_type, ISNULL(Remarks, '') AS remarks FROM Acct_ParentLedgerCategory_Mst ORDER BY OrderLevel, PK_ParentLedCatID")

    @staticmethod
    def save_parent_ledger_cat(data):
        pk_id = safe_int(data.get('pk_id'), 0)
        name = safe_str(data.get('name'), 100)
        if not name:
            return False, 'Parent Ledger Category is required.'
        ord_val = safe_int(data.get('order_level'), 1)
        raw_ct = safe_str(data.get('cat_type'), 20).upper()
        ctype = raw_ct[0] if raw_ct in ('I', 'E', 'INCOME', 'EXPENDITURE') else ' '
        rem = safe_str(data.get('remarks'), 255)
        if pk_id:
            DB.execute("UPDATE Acct_ParentLedgerCategory_Mst SET ParentLedgerCategory=?, OrderLevel=?, CatType=?, Remarks=? WHERE PK_ParentLedCatID=?",
                       [name, ord_val, ctype, rem, pk_id])
            return True, 'Parent Ledger Category updated.'
        DB.execute("INSERT INTO Acct_ParentLedgerCategory_Mst (ParentLedgerCategory, OrderLevel, CatType, Remarks) VALUES (?, ?, ?, ?)",
                   [name, ord_val, ctype, rem])
        return True, 'Parent Ledger Category saved.'

    @staticmethod
    def delete_parent_ledger_cat(pk_id):
        return DB.execute("DELETE FROM Acct_ParentLedgerCategory_Mst WHERE PK_ParentLedCatID = ?", [safe_int(pk_id, 0)])

    @staticmethod
    def get_ledger_cats():
        return DB.fetch_all("""
            SELECT C.PK_LCID AS id, C.LedgerCategory AS name, C.FK_ParentLedCatID AS parent_id,
                   ISNULL(P.ParentLedgerCategory, '-') AS parent_name,
                   ISNULL(C.OrderLevel, 0) AS ord, ISNULL(C.Remarks, '') AS remarks
            FROM Acct_LedgerCategory_Mst C
            LEFT JOIN Acct_ParentLedgerCategory_Mst P ON C.FK_ParentLedCatID = P.PK_ParentLedCatID
            ORDER BY C.OrderLevel, C.PK_LCID
        """)

    @staticmethod
    def save_ledger_cat(data):
        pk_id = safe_int(data.get('pk_id'), 0)
        name = safe_str(data.get('name'), 120)
        if not name:
            return False, 'Ledger Category is required.'
        pid = safe_int(data.get('parent_id'), 0) or None
        ord_val = safe_int(data.get('order_level'), 1)
        rem = safe_str(data.get('remarks'), 200)
        if pk_id:
            DB.execute("UPDATE Acct_LedgerCategory_Mst SET LedgerCategory=?, FK_ParentLedCatID=?, OrderLevel=?, Remarks=? WHERE PK_LCID=?",
                       [name, pid, ord_val, rem, pk_id])
            return True, 'Ledger Category updated.'
        DB.execute("INSERT INTO Acct_LedgerCategory_Mst (LedgerCategory, FK_ParentLedCatID, OrderLevel, Remarks) VALUES (?, ?, ?, ?)",
                   [name, pid, ord_val, rem])
        return True, 'Ledger Category saved.'

    @staticmethod
    def delete_ledger_cat(pk_id):
        return DB.execute("DELETE FROM Acct_LedgerCategory_Mst WHERE PK_LCID = ?", [safe_int(pk_id, 0)])

    @staticmethod
    def get_gov_ledger_codes():
        return DB.fetch_all("SELECT Pk_GovLedgerCodeID AS id, GovLedgerCode AS code, Description AS name, ISNULL(IsBudgetHead, 0) AS is_bh, ISNULL(OrderLevel, 0) AS ord FROM Acct_GovLedgerCode_Mst ORDER BY OrderLevel, Pk_GovLedgerCodeID")

    @staticmethod
    def save_gov_ledger_code(data):
        pk_id = safe_int(data.get('pk_id'), 0)
        code_raw = safe_str(data.get('code'), 20)
        desc = safe_str(data.get('description'), 100)
        if not (code_raw and desc):
            return False, 'Code and Description are required.'
        code_int = safe_int(code_raw, -1)
        if code_int < 0:
            return False, 'Government Ledger Code must be a valid non-negative integer.'
        bh = 1 if data.get('is_bh') else 0
        ord_val = safe_int(data.get('order_level'), 1)
        if pk_id:
            DB.execute("UPDATE Acct_GovLedgerCode_Mst SET GovLedgerCode=?, Description=?, IsBudgetHead=?, OrderLevel=? WHERE Pk_GovLedgerCodeID=?",
                       [code_int, desc, bh, ord_val, pk_id])
            return True, 'Government Ledger Code updated.'
        DB.execute("INSERT INTO Acct_GovLedgerCode_Mst (GovLedgerCode, Description, IsBudgetHead, OrderLevel) VALUES (?, ?, ?, ?)",
                   [code_int, desc, bh, ord_val])
        return True, 'Government Ledger Code saved.'

    @staticmethod
    def delete_gov_ledger_code(pk_id):
        return DB.execute("DELETE FROM Acct_GovLedgerCode_Mst WHERE Pk_GovLedgerCodeID = ?", [safe_int(pk_id, 0)])

    @staticmethod
    def get_ledger_codes():
        return DB.fetch_all("""
            SELECT C.Pk_LedgerCodeID AS id, C.LedgerCode AS code, C.Description AS name,
                   C.fk_GovLedCodeID AS gov_id, ISNULL(G.GovLedgerCode, '-') AS gov_code,
                   ISNULL(C.IsBudgetHead, 0) AS is_bh,
                   ISNULL(C.IsIncome, 0) AS is_inc, ISNULL(C.IsExpenses, 0) AS is_exp, ISNULL(C.OrderLevel, 0) AS ord
            FROM Acct_LedgerCode_Mst C
            LEFT JOIN Acct_GovLedgerCode_Mst G ON C.fk_GovLedCodeID = G.Pk_GovLedgerCodeID
            ORDER BY C.OrderLevel, C.Pk_LedgerCodeID
        """)

    @staticmethod
    def save_ledger_code(data):
        pk_id = safe_str(data.get('pk_id'), 15)
        code = safe_str(data.get('code'), 15)
        desc = safe_str(data.get('description'), 100)
        if not (code and desc):
            return False, 'Ledger Code and Description are required.'
        gid = safe_int(data.get('gov_id'), 0) or None
        bh = 1 if data.get('is_bh') else 0
        ord_val = safe_int(data.get('order_level'), 1)
        if pk_id:
            DB.execute("UPDATE Acct_LedgerCode_Mst SET LedgerCode=?, Description=?, fk_GovLedCodeID=?, IsBudgetHead=?, OrderLevel=? WHERE Pk_LedgerCodeID=?",
                       [code, desc, gid, bh, ord_val, pk_id])
            return True, 'Ledger Code updated.'
        next_pk = str(DB.fetch_scalar("SELECT ISNULL(MAX(TRY_CAST(Pk_LedgerCodeID AS INT)), 0) + 1 FROM Acct_LedgerCode_Mst") or 1)[:15]
        DB.execute("INSERT INTO Acct_LedgerCode_Mst (Pk_LedgerCodeID, LedgerCode, Description, fk_GovLedCodeID, IsBudgetHead, IsIncome, IsExpenses, OrderLevel) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                   [next_pk, code, desc, gid, bh, 1 if data.get('is_inc') else 0, 1 if data.get('is_exp') else 0, ord_val])
        return True, 'Ledger Code saved.'

    @staticmethod
    def delete_ledger_code(pk_id):
        return DB.execute("DELETE FROM Acct_LedgerCode_Mst WHERE Pk_LedgerCodeID = ?", [safe_str(pk_id, 15)])

    @staticmethod
    def get_ledgers_paginated(page=1, per_page=10, group_id='', q='', lcid=''):
        offset = max(0, (page - 1) * per_page)
        where, params = "WHERE 1=1", []
        if group_id:
            where += " AND L.fk_grid = ?"
            params.append(safe_int(group_id, 0))
        if lcid:
            where += " AND L.fk_lcid = ?"
            params.append(safe_int(lcid, 0))
        if q:
            where += " AND (L.LedgerName LIKE ? OR L.DisplayLedgerName LIKE ? OR L.pk_lid LIKE ?)"
            params.extend([f"%{q}%", f"%{q}%", f"%{q}%"])
        total = DB.fetch_scalar(f"SELECT COUNT(*) FROM Acct_Ledger_Master L {where}", params) or 0
        rows = DB.fetch_all(f"""
            SELECT L.pk_lid AS id, L.LedgerName AS name, ISNULL(L.DisplayLedgerName, L.LedgerName) AS display_name,
                   L.fk_grid AS group_id, L.fk_lcid AS lcid, L.fk_ledgercodeid AS lcode_id,
                   ISNULL(G.GroupName, '') AS group_name, ISNULL(G.GroupNature, '') AS nature,
                   ISNULL(LC.LedgerCategory, '-') AS category_name,
                   ISNULL(LCO.LedgerCode, '-') AS ledger_code,
                   ISNULL(L.Remarks, '') AS remarks
            FROM Acct_Ledger_Master L
            LEFT JOIN Acct_Group_Master G ON L.fk_grid = G.pk_grid
            LEFT JOIN Acct_LedgerCategory_Mst LC ON L.fk_lcid = LC.PK_LCID
            LEFT JOIN Acct_LedgerCode_Mst LCO ON L.fk_ledgercodeid = LCO.Pk_LedgerCodeID
            {where}
            ORDER BY L.LedgerName
            OFFSET {offset} ROWS FETCH NEXT {per_page} ROWS ONLY
        """, params)
        return rows, int(total)

    @staticmethod
    def save_ledger(data, user_id):
        pk_id = safe_str(data.get('pk_id'), 15)
        name = safe_str(data.get('ledger_name'), 255)
        disp = safe_str(data.get('display_name'), 255) or name
        grid = safe_int(data.get('group_id'), 0)
        lcid = safe_int(data.get('lcid'), 0)
        lcode_id = safe_str(data.get('lcode_id'), 15)
        rem = safe_str(data.get('remarks'), 200)
        uid = safe_str(user_id, 15) or 'ES-2162'
        dt_id = datetime.now().strftime('%Y%m%d')
        if not (name and grid and lcid and lcode_id):
            return False, 'Ledger Name, Group, Ledger Category, and Ledger Code are required.'
        if pk_id:
            DB.execute("UPDATE Acct_Ledger_Master SET LedgerName=?, DisplayLedgerName=?, fk_grid=?, fk_lcid=?, fk_ledgercodeid=?, Remarks=?, fk_UpdUserId=?, fk_UpdDateId=? WHERE pk_lid=?",
                       [name, disp, grid, lcid, lcode_id, rem, uid, dt_id, pk_id])
            return True, 'Ledger updated successfully.'
        new_id = f"LG-{datetime.now().strftime('%m%d%H%M%S')}"[:15]
        DB.execute("""
            INSERT INTO Acct_Ledger_Master
                (pk_lid, LedgerName, DisplayLedgerName, fk_grid, fk_lcid, fk_ledgercodeid, Remarks, fk_InsUserId, fk_UpdUserId, fk_InsDateId, fk_UpdDateId)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """, [new_id, name, disp, grid, lcid, lcode_id, rem, uid, uid, dt_id, dt_id])
        return True, f'Ledger created successfully ({new_id}).'

    @staticmethod
    def delete_ledger(pk_id):
        return DB.execute("DELETE FROM Acct_Ledger_Master WHERE pk_lid = ?", [safe_str(pk_id, 15)])

    @staticmethod
    def get_opening_balances(page=1, per_page=15, fin_id='', group_id='', q=''):
        offset = max(0, (page - 1) * per_page)
        where, params = "WHERE 1=1", []
        if fin_id:
            where += " AND O.fk_finid = ?"
            params.append(fin_id)
        if group_id:
            where += " AND L.fk_grid = ?"
            params.append(safe_int(group_id, 0))
        if q:
            where += " AND L.LedgerName LIKE ?"
            params.append(f"%{q}%")
        total = DB.fetch_scalar(f"SELECT COUNT(*) FROM Acct_Opening_balance O LEFT JOIN Acct_Ledger_Master L ON O.fk_lid = L.pk_lid {where}", params) or 0
        rows = DB.fetch_all(f"""
            SELECT O.fk_lid AS ledger_id, O.fk_finid AS fin_id,
                   ISNULL(CAST(YEAR(FY.date1) AS VARCHAR(4)) + '-' + CAST(YEAR(FY.date2) AS VARCHAR(4)), O.fk_finid) AS fin_year,
                   ISNULL(L.LedgerName, O.fk_lid) AS ledger_name,
                   ISNULL(G.GroupName, '-') AS group_name,
                   ISNULL(H.Headcode, '') + CASE WHEN ISNULL(H.HeadDescription, '') <> '' THEN ' - ' + H.HeadDescription ELSE '' END AS scheme_name,
                   ISNULL(O.opbaldr, 0) AS op_dr, ISNULL(O.opbalcr, 0) AS op_cr, ISNULL(O.CurrentBalance, 0) AS cur_bal
            FROM Acct_Opening_balance O
            LEFT JOIN SAL_Financial_Year FY ON O.fk_finid = FY.pk_finid
            LEFT JOIN Acct_Ledger_Master L ON O.fk_lid = L.pk_lid
            LEFT JOIN Acct_Group_Master G ON L.fk_grid = G.pk_grid
            LEFT JOIN Acct_HeadCode H ON O.fk_anc = H.pk_anc
            {where}
            ORDER BY L.LedgerName
            OFFSET {offset} ROWS FETCH NEXT {per_page} ROWS ONLY
        """, params)
        return rows, int(total)

    @staticmethod
    def save_opening_balance(data, loc_id=''):
        lid = safe_str(data.get('ledger_id'), 15)
        fin_id = safe_str(data.get('fin_id'), 15)
        anc_id = safe_int(data.get('anc_id'), 0)
        dr = safe_float(data.get('op_dr'), 0.0, 0.0)
        cr = safe_float(data.get('op_cr'), 0.0, 0.0)
        if not (lid and fin_id):
            return False, 'Ledger and Financial Year are required.'
        exists = DB.fetch_scalar("SELECT COUNT(*) FROM Acct_Opening_balance WHERE fk_lid = ? AND fk_finid = ?", [lid, fin_id])
        if exists:
            DB.execute("UPDATE Acct_Opening_balance SET opbaldr=?, opbalcr=?, CurrentBalance=? WHERE fk_lid=? AND fk_finid=?",
                       [dr, cr, dr - cr, lid, fin_id])
            return True, 'Opening balance updated successfully.'
        DB.execute("INSERT INTO Acct_Opening_balance (fk_lid, fk_finid, fk_anc, opbaldr, opbalcr, CurrentBalance, fk_locid) VALUES (?, ?, ?, ?, ?, ?, ?)",
                   [lid, fin_id, anc_id, dr, cr, dr - cr, safe_str(loc_id, 15) or 'CO-1'])
        return True, 'Opening balance saved successfully.'

    @staticmethod
    def get_narrations(vtid=''):
        where, params = "WHERE 1=1", []
        if vtid and vtid != 'ALL':
            if vtid == 'COMMON':
                where += " AND N.fk_vtid IS NULL"
            else:
                where += " AND N.fk_vtid = ?"
                params.append(safe_int(vtid, 0))
        return DB.fetch_all(f"""
            SELECT N.pk_naid AS id, N.Narration AS narration, N.fk_vtid AS vtid,
                   ISNULL(VT.VoucherName, 'COMMON') AS voucher_type
            FROM Acct_NarrationMaster N
            LEFT JOIN Acct_VoucherType_Master VT ON N.fk_vtid = VT.pk_vtid
            {where}
            ORDER BY N.pk_naid DESC
        """, params)

    @staticmethod
    def save_narration(data, loc_id=''):
        pk_id = safe_int(data.get('pk_id'), 0)
        nar = safe_str(data.get('narration'), 300)
        vtid = safe_int(data.get('vtid'), 0) or None
        if not nar:
            return False, 'Narration Details are required.'
        if pk_id:
            DB.execute("UPDATE Acct_NarrationMaster SET Narration=?, fk_vtid=? WHERE pk_naid=?", [nar, vtid, pk_id])
            return True, 'Narration updated successfully.'
        DB.execute("INSERT INTO Acct_NarrationMaster (Narration, fk_vtid, fk_locid) VALUES (?, ?, ?)", [nar, vtid, safe_str(loc_id, 20)])
        return True, 'Narration saved successfully.'

    @staticmethod
    def delete_narration(pk_id):
        return DB.execute("DELETE FROM Acct_NarrationMaster WHERE pk_naid = ?", [safe_int(pk_id, 0)])

    @staticmethod
    def save_schedule(data):
        pk_id = safe_int(data.get('pk_id'), 0)
        code = safe_str(data.get('code'), 20)
        name = safe_str(data.get('schedulename'), 150)
        desc = safe_str(data.get('description'), 250)
        grid = safe_int(data.get('group_id'), 0) or None
        if not name:
            return False, 'Schedule Name is required.'
        if pk_id:
            DB.execute("UPDATE Acct_Schedule_Mst SET Code=?, schedulename=?, scheduledescription=?, fk_grid=? WHERE pk_sc=?",
                       [code, name, desc, grid, pk_id])
            return True, 'Schedule updated successfully.'
        DB.execute("INSERT INTO Acct_Schedule_Mst (Code, schedulename, scheduledescription, fk_grid) VALUES (?, ?, ?, ?)", [code, name, desc, grid])
        return True, 'Schedule saved successfully.'

    @staticmethod
    def delete_schedule(pk_id):
        return DB.execute("DELETE FROM Acct_Schedule_Mst WHERE pk_sc = ?", [safe_int(pk_id, 0)])

    @staticmethod
    def change_fin_year(user_id, fin_id):
        uid, fid = safe_str(user_id, 30), safe_str(fin_id, 20)
        if not (uid and fid):
            return False, 'Financial Year is required.'
        if DB.fetch_scalar("SELECT COUNT(*) FROM Acct_User_Configuration WHERE userid = ?", [uid]):
            DB.execute("UPDATE Acct_User_Configuration SET finid = ? WHERE userid = ?", [fid, uid])
        else:
            DB.execute("INSERT INTO Acct_User_Configuration (userid, finid) VALUES (?, ?)", [uid, fid])
        return True, 'Financial Year changed successfully.'

    # ------------------------------------------------------------------
    # VOUCHER TRANSACTIONS, APPROVAL, UNAPPROVAL, CANCELLATION & FIXED ASSETS
    # ------------------------------------------------------------------
    @staticmethod
    def get_vouchers(filters, vtid=None, page=1, per_page=15):
        offset = max(0, (page - 1) * per_page)
        where, params = "WHERE 1=1", []
        if vtid:
            where += " AND V.fk_vtid = ?"
            params.append(vtid)
        elif filters.get('vtid'):
            where += " AND V.fk_vtid = ?"
            params.append(safe_int(filters['vtid'], 0))
        if filters.get('fin_id'):
            where += " AND V.fk_finid = ?"
            params.append(filters['fin_id'])
        if filters.get('ddo_id'):
            where += " AND V.fk_ddoid = ?"
            params.append(filters['ddo_id'])
        if filters.get('fund_id'):
            where += " AND V.fk_fundid = ?"
            params.append(filters['fund_id'])
        if filters.get('voucher_no'):
            where += " AND (V.voucherNo LIKE ? OR V.manualvno LIKE ?)"
            params.extend([f"%{filters['voucher_no']}%", f"%{filters['voucher_no']}%"])
        if filters.get('from_date'):
            fd = safe_date_iso(filters['from_date'])
            if fd:
                where += " AND V.voucherDate >= ?"
                params.append(fd)
        if filters.get('to_date'):
            td = safe_date_iso(filters['to_date'])
            if td:
                where += " AND V.voucherDate <= DATEADD(day, 1, CAST(? AS DATE))"
                params.append(td)
        if filters.get('status') == 'P':
            where += " AND ISNULL(V.Approved, 0) = 0 AND ISNULL(V.IsCancel, 0) = 0"
        elif filters.get('status') == 'A':
            where += " AND ISNULL(V.Approved, 0) = 1 AND ISNULL(V.IsCancel, 0) = 0"
        elif filters.get('status') == 'C':
            where += " AND ISNULL(V.IsCancel, 0) = 1"

        total = DB.fetch_scalar(f"SELECT COUNT(*) FROM Acct_Voucher_Master V {where}", params) or 0
        rows = DB.fetch_all(f"""
            SELECT V.pk_voucherid AS id, ISNULL(V.voucherNo, V.pk_voucherid) AS voucher_no,
                   ISNULL(V.manualvno, '') AS manual_vno,
                   CONVERT(VARCHAR(10), V.voucherDate, 103) AS voucher_date,
                   ISNULL(VT.VoucherName, '') AS voucher_type,
                   ISNULL(D.Description, V.fk_ddoid) AS ddo_name,
                   ISNULL(F.fundtype, '') AS fund_type,
                   ISNULL(H.Headcode, '') + CASE WHEN ISNULL(H.HeadDescription, '') <> '' THEN ' - ' + H.HeadDescription ELSE '' END AS scheme_name,
                   ISNULL(V.VoucherTotal, 0) AS amount,
                   ISNULL(V.Narration, '') AS narration,
                   ISNULL(V.Approved, 0) AS is_approved,
                   ISNULL(V.IsCancel, 0) AS is_cancel,
                   ISNULL(V.CancelReason, '') AS cancel_reason
            FROM Acct_Voucher_Master V
            LEFT JOIN Acct_VoucherType_Master VT ON V.fk_vtid = VT.pk_vtid
            LEFT JOIN DDO_Mst D ON V.fk_ddoid = D.pk_ddoid
            LEFT JOIN fundtype_master F ON V.fk_fundid = F.pk_fundid
            LEFT JOIN Acct_HeadCode H ON V.fk_anc = H.pk_anc
            {where}
            ORDER BY V.voucherDate DESC, V.pk_voucherid DESC
            OFFSET {offset} ROWS FETCH NEXT {per_page} ROWS ONLY
        """, params)
        return rows, int(total)

    @staticmethod
    def get_voucher_detail(voucher_id):
        vid = safe_str(voucher_id, 20)
        mst = DB.fetch_one("""
            SELECT V.*, CONVERT(VARCHAR(10), V.voucherDate, 103) AS voucher_date_fmt,
                   ISNULL(VT.VoucherName, '') AS voucher_type,
                   ISNULL(D.Description, V.fk_ddoid) AS ddo_name,
                   ISNULL(F.fundtype, '') AS fund_type,
                   ISNULL(H.Headcode, '') + ' ' + ISNULL(H.HeadDescription, '') AS scheme_name,
                   CAST(YEAR(FY.date1) AS VARCHAR(4)) + '-' + CAST(YEAR(FY.date2) AS VARCHAR(4)) AS fin_year
            FROM Acct_Voucher_Master V
            LEFT JOIN Acct_VoucherType_Master VT ON V.fk_vtid = VT.pk_vtid
            LEFT JOIN DDO_Mst D ON V.fk_ddoid = D.pk_ddoid
            LEFT JOIN fundtype_master F ON V.fk_fundid = F.pk_fundid
            LEFT JOIN Acct_HeadCode H ON V.fk_anc = H.pk_anc
            LEFT JOIN SAL_Financial_Year FY ON V.fk_finid = FY.pk_finid
            WHERE V.pk_voucherid = ?
        """, [vid])
        if not mst:
            return None
        lines = DB.fetch_all("""
            SELECT D.sn, D.crdr, D.fk_ledgerid, ISNULL(L.LedgerName, D.fk_ledgerid) AS ledger_name,
                   ISNULL(G.GroupName, '') AS group_name, ISNULL(D.Amount, 0) AS amount, ISNULL(D.ShortNarration, '') AS short_nar
            FROM Acct_Voucher_Details D
            LEFT JOIN Acct_Ledger_Master L ON D.fk_ledgerid = L.pk_lid
            LEFT JOIN Acct_Group_Master G ON L.fk_grid = G.pk_grid
            WHERE D.fk_voucherid = ? ORDER BY D.sn
        """, [vid])
        payments = DB.fetch_all("""
            SELECT P.Instno, CONVERT(VARCHAR(10), P.Instdate, 103) AS inst_date, P.InstBankName,
                   ISNULL(P.Amount, 0) AS amount, P.Infavourof, ISNULL(PM.Description, '') AS mode
            FROM Acct_Voucher_PaymentDetail P
            LEFT JOIN Acct_PaymentMode PM ON P.fk_paymentmode = PM.Pk_PaymentMode
            WHERE P.fk_voucherid = ?
        """, [vid])
        return {'mst': mst, 'lines': lines, 'payments': payments}

    @staticmethod
    def save_voucher(data, vtid, user_id, loc_id=''):
        fin_id = safe_str(data.get('fin_id'), 20)
        ddo_id = safe_str(data.get('ddo_id'), 20) or None
        fund_id = safe_str(data.get('fund_id'), 15) or None
        anc_id = safe_int(data.get('anc_id'), 0) or None
        sec_id = safe_int(data.get('sector_id'), 0) or None
        vdate = safe_date_iso(data.get('voucher_date')) or datetime.now().strftime('%Y-%m-%d')
        manual_no = safe_str(data.get('manual_vno'), 50)
        narration = safe_str(data.get('narration'), 500)
        dr_lid = safe_str(data.get('dr_ledger_id'), 15)
        cr_lid = safe_str(data.get('cr_ledger_id'), 15)
        amt = safe_float(data.get('amount'), 0.0, 0.0)
        if not (fin_id and dr_lid and cr_lid and amt > 0):
            return False, 'Financial Year, Debit Ledger, Credit Ledger, and positive Amount are required.', None
        if dr_lid == cr_lid:
            return False, 'Debit Ledger and Credit Ledger cannot be identical.', None

        prefix = {1: 'BR', 2: 'BP', 3: 'CV', 4: 'JV'}.get(vtid, 'VC')
        cnt = (DB.fetch_scalar("SELECT COUNT(*) + 1 FROM Acct_Voucher_Master WHERE fk_vtid = ? AND fk_finid = ?", [vtid, fin_id]) or 1)
        vid = f"{prefix}-{datetime.now().strftime('%y%m%d%H%M%S')}"[:15]
        vno = f"CO/{prefix}-{cnt}"[:15]
        uid = safe_str(user_id, 15) or 'ES-2162'
        DB.execute("""
            INSERT INTO Acct_Voucher_Master
                (pk_voucherid, voucherNo, manualvno, voucherDate, fk_locid, fk_fundid, fk_ddoid, fk_vtid,
                 VoucherTotal, Narration, fk_finid, fk_anc, voucherentrydate, fk_InsUserId, Approved, IsCancel, fk_sectorid)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, GETDATE(), ?, 0, 0, ?)
        """, [vid, vno, manual_no or vno, vdate, safe_str(loc_id, 15) or 'CO-1', fund_id, ddo_id, vtid, amt, narration, fin_id, anc_id, uid, sec_id])
        DB.execute("INSERT INTO Acct_Voucher_Details (fk_voucherid, sn, crdr, fk_ledgerid, Amount, ShortNarration, cdescription) VALUES (?, 1, 'Dr', ?, ?, ?, ?)",
                   [vid, dr_lid, amt, narration[:15], narration[:250]])
        DB.execute("INSERT INTO Acct_Voucher_Details (fk_voucherid, sn, crdr, fk_ledgerid, Amount, ShortNarration, cdescription) VALUES (?, 2, 'Cr', ?, ?, ?, ?)",
                   [vid, cr_lid, amt, narration[:15], narration[:250]])
        inst_no = safe_str(data.get('inst_no'), 15)
        if inst_no:
            bank_nm = safe_str(data.get('bank_name'), 150) or '-'
            DB.execute("""
                INSERT INTO Acct_Voucher_PaymentDetail (fk_voucherid, Instno, Instdate, InstBankName, Amount, Infavourof, Remarks, fk_paymentmode, IsCheque, IsRTGS, AccountNo, IFSC, BankBranchPlace)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """, [vid, inst_no, safe_date_iso(data.get('inst_date')) or vdate, bank_nm, amt, safe_str(data.get('in_favour_of'), 250),
                  narration[:250], safe_int(data.get('payment_mode'), 1), 1 if safe_int(data.get('payment_mode'), 1) == 1 else 0,
                  1 if safe_int(data.get('payment_mode'), 1) == 3 else 0,
                  safe_str(data.get('beneficiary_acc_no'), 30), safe_str(data.get('beneficiary_ifsc'), 50), safe_str(data.get('beneficiary_branch'), 250)])
        return True, f'Voucher {vno} created successfully.', vid

    @staticmethod
    def voucher_action(voucher_ids, action_mode, reason=''):
        if not voucher_ids:
            return False, 'warning', 'Please select at least one voucher.'
        ok_cnt = 0
        for raw_vid in voucher_ids:
            vid = safe_str(raw_vid, 20)
            row = DB.fetch_one("SELECT pk_voucherid, ISNULL(Approved, 0) AS app, ISNULL(IsCancel, 0) AS canc FROM Acct_Voucher_Master WHERE pk_voucherid = ?", [vid])
            if not row:
                continue
            if action_mode == 'approve':
                if row['app'] or row['canc']:
                    continue
                DB.execute("UPDATE Acct_Voucher_Master SET Approved = 1, approveddate = GETDATE() WHERE pk_voucherid = ?", [vid])
                ok_cnt += 1
            elif action_mode == 'unapprove':
                if not row['app'] or row['canc']:
                    continue
                DB.execute("UPDATE Acct_Voucher_Master SET Approved = 0, approveddate = NULL WHERE pk_voucherid = ?", [vid])
                ok_cnt += 1
            elif action_mode == 'cancel':
                if row['canc']:
                    continue
                DB.execute("UPDATE Acct_Voucher_Master SET IsCancel = 1, Approved = 0, CancelReason = ?, canceldate = GETDATE() WHERE pk_voucherid = ?",
                           [safe_str(reason, 250) or 'Cancelled by Admin', vid])
                ok_cnt += 1
        if ok_cnt == 0:
            return False, 'warning', 'Selected voucher(s) are already in that state or ineligible.'
        lbl = {'approve': 'Approved', 'unapprove': 'Un-Approved', 'cancel': 'Cancelled'}.get(action_mode, 'Updated')
        return True, 'success', f'{ok_cnt} voucher(s) {lbl} successfully.'

    @staticmethod
    def get_fixed_assets(fin_id=''):
        where, params = "WHERE 1=1", []
        if fin_id:
            where += " AND M.fk_finid = ?"
            params.append(fin_id)
        return DB.fetch_all(f"""
            SELECT T.pk_fatrnid AS id,
                   ISNULL(CAST(YEAR(FY.date1) AS VARCHAR(4)) + '-' + CAST(YEAR(FY.date2) AS VARCHAR(4)), M.fk_finid) AS fin_year,
                   ISNULL(D.Description, M.fk_ddoid) AS ddo_name,
                   ISNULL(A.Description, '') AS asset_name,
                   ISNULL(T.addition, 0) AS addition, ISNULL(T.deduction, 0) AS deduction, ISNULL(T.rate, 0) AS dep_rate
            FROM Acct_FixedAsset_Entry_Trn T
            INNER JOIN Acct_FixedAsset_Entry_Mst M ON T.fk_FAentryid = M.pk_FAentryid
            LEFT JOIN Acct_Fixed_Asset_Mst A ON T.fk_asstid = A.pk_asstid
            LEFT JOIN DDO_Mst D ON M.fk_ddoid = D.pk_ddoid
            LEFT JOIN SAL_Financial_Year FY ON M.fk_finid = FY.pk_finid
            {where} ORDER BY T.pk_fatrnid DESC
        """, params)

    # ------------------------------------------------------------------
    # BANK RECONCILIATION, CHEQUE PRINTING & RTGS PAYMENTS
    # ------------------------------------------------------------------
    @staticmethod
    def get_bank_reconciliation(bank_id=''):
        where, params = "WHERE 1=1", []
        if bank_id:
            where += " AND M.fk_BankId = ?"
            params.append(bank_id)
        return DB.fetch_all(f"""
            SELECT T.Pk_Id AS id, CONVERT(VARCHAR(10), T.EntryDate, 103) AS entry_date,
                   ISNULL(M.StatementNo, '') AS stmt_no, ISNULL(L.LedgerName, M.fk_BankId) AS bank_name,
                   ISNULL(T.InFavour, '') AS in_favour, ISNULL(T.ChqNo, '') AS chq_no,
                   ISNULL(T.DrCr, '') AS drcr, ISNULL(T.Amount, 0) AS amount,
                   ISNULL(T.Fk_VoucherID, '') AS voucher_id, ISNULL(T.Flag, '') AS flag
            FROM Acct_BankReconcileTrn T
            INNER JOIN Acct_BankReconcileMst M ON T.Fk_BankRecID = M.Pk_Id
            LEFT JOIN Acct_Ledger_Master L ON CAST(M.fk_BankId AS VARCHAR(20)) = L.pk_lid
            {where} ORDER BY T.Pk_Id DESC
        """, params)

    @staticmethod
    def get_cheques_and_payments(mode='cheque', filters=None, page=1, per_page=15):
        filters = filters or {}
        offset = max(0, (page - 1) * per_page)
        if mode == 'cheque':
            where, params = "WHERE 1=1", []
            if filters.get('q'):
                where += " AND (T.chqno LIKE ? OR T.infavourof LIKE ?)"
                params.extend([f"%{filters['q']}%", f"%{filters['q']}%"])
            total = DB.fetch_scalar(f"SELECT COUNT(*) FROM Acct_ChequeEntry_Trn T {where}", params) or 0
            rows = DB.fetch_all(f"""
                SELECT T.pk_chqid AS id, ISNULL(T.chqno, '') AS chq_no,
                       CONVERT(VARCHAR(10), T.chqdate, 103) AS chq_date,
                       ISNULL(L.LedgerName, T.fk_ledgerid) AS bank_ledger,
                       ISNULL(T.infavourof, '') AS in_favour_of,
                       ISNULL(PM.Description, 'Cheque') AS pay_mode,
                       ISNULL(T.amount, 0) AS amount, ISNULL(T.remarks, '') AS remarks
                FROM Acct_ChequeEntry_Trn T
                LEFT JOIN Acct_Ledger_Master L ON T.fk_ledgerid = L.pk_lid
                LEFT JOIN Acct_PaymentMode PM ON T.fk_paymentmodeid = PM.Pk_PaymentMode
                {where} ORDER BY T.pk_chqid DESC
                OFFSET {offset} ROWS FETCH NEXT {per_page} ROWS ONLY
            """, params)
            return rows, int(total)

        # RTGS / Payment Details
        where, params = "WHERE 1=1", []
        if mode == 'rtgs':
            where += " AND (ISNULL(P.IsRTGS, 0) = 1 OR P.fk_paymentmode IN (3, 6))"
        if filters.get('q'):
            where += " AND (P.Instno LIKE ? OR P.Infavourof LIKE ? OR P.AccountNo LIKE ?)"
            params.extend([f"%{filters['q']}%", f"%{filters['q']}%", f"%{filters['q']}%"])
        total = DB.fetch_scalar(f"SELECT COUNT(*) FROM Acct_Voucher_PaymentDetail P {where}", params) or 0
        rows = DB.fetch_all(f"""
            SELECT P.Pk_PDID AS id, P.fk_voucherid AS voucher_id,
                   ISNULL(V.voucherNo, P.fk_voucherid) AS voucher_no,
                   ISNULL(P.Instno, '') AS inst_no, CONVERT(VARCHAR(10), P.Instdate, 103) AS inst_date,
                   ISNULL(P.Infavourof, '') AS in_favour_of, ISNULL(P.AccountNo, '') AS acc_no,
                   ISNULL(P.IFSC, '') AS ifsc, ISNULL(P.Benificiary_Bank_Name, P.InstBankName) AS bank_name,
                   ISNULL(P.Amount, 0) AS amount, ISNULL(P.Status, 'Pending') AS status_txt
            FROM Acct_Voucher_PaymentDetail P
            LEFT JOIN Acct_Voucher_Master V ON P.fk_voucherid = V.pk_voucherid
            {where} ORDER BY P.Pk_PDID DESC
            OFFSET {offset} ROWS FETCH NEXT {per_page} ROWS ONLY
        """, params)
        return rows, int(total)

    # ------------------------------------------------------------------
    # ACCOUNTS POSTING, SALARY POSTING & RECEIPT ACCOUNTING
    # ------------------------------------------------------------------
    @staticmethod
    def get_bill_posting_queue(mode='post', filters=None, page=1, per_page=15):
        filters = filters or {}
        offset = max(0, (page - 1) * per_page)
        where, params = "WHERE ISNULL(B.IsReject, 0) = 0", []
        if mode == 'post':
            where += " AND ISNULL(B.IsSenttoAcc, 0) = 1 AND NOT EXISTS (SELECT 1 FROM Acct_Voucher_BillDetail VB WHERE VB.fk_billid = B.Pk_BillId)"
        else:
            where += " AND EXISTS (SELECT 1 FROM Acct_Voucher_BillDetail VB WHERE VB.fk_billid = B.Pk_BillId)"
        if filters.get('fin_id'):
            where += " AND B.Fk_FinId = ?"
            params.append(filters['fin_id'])
        if filters.get('ddo_id'):
            where += " AND B.Fk_ddoId = ?"
            params.append(filters['ddo_id'])
        if filters.get('bill_no'):
            where += " AND (B.AutogenerateBillNo LIKE ? OR B.ManualBillNo LIKE ?)"
            params.extend([f"%{filters['bill_no']}%", f"%{filters['bill_no']}%"])

        total = DB.fetch_scalar(f"SELECT COUNT(*) FROM Acct_Bill_Master B {where}", params) or 0
        rows = DB.fetch_all(f"""
            SELECT B.Pk_BillId AS id, CONVERT(VARCHAR(10), B.BillDate, 103) AS bill_date,
                   ISNULL(B.AutogenerateBillNo, B.ManualBillNo) AS bill_no,
                   ISNULL(BT.Billtype, '') AS bill_type, ISNULL(D.Description, B.Fk_ddoId) AS ddo_name,
                   ISNULL(F.fundtype, '') AS fund_type, ISNULL(H.Headcode, '') AS scheme_code,
                   ISNULL(B.GrossBillAmount, B.BillAmount) AS gross_amt, ISNULL(B.BillAmount, 0) AS net_amt,
                   ISNULL((SELECT TOP 1 V.voucherNo FROM Acct_Voucher_BillDetail VB INNER JOIN Acct_Voucher_Master V ON VB.fk_voucherid = V.pk_voucherid WHERE VB.fk_billid = B.Pk_BillId), '-') AS voucher_no
            FROM Acct_Bill_Master B
            LEFT JOIN Acct_BillType_Mst BT ON B.Fk_BillTypeId = BT.pk_billTypeId
            LEFT JOIN DDO_Mst D ON B.Fk_ddoId = D.pk_ddoid
            LEFT JOIN fundtype_master F ON B.Fk_FundId = F.pk_fundid
            LEFT JOIN Acct_HeadCode H ON B.Fk_Anc = H.pk_anc
            {where} ORDER BY B.BillDate DESC, B.Pk_BillId DESC
            OFFSET {offset} ROWS FETCH NEXT {per_page} ROWS ONLY
        """, params)
        return rows, int(total)

    @staticmethod
    def post_or_unpost_bills(bill_ids, mode, reason, user_id, loc_id=''):
        if not bill_ids:
            return False, 'warning', 'Please select at least one bill.'
        uid = safe_str(user_id, 20)
        ok_cnt = 0
        for raw_bid in bill_ids:
            bid = safe_str(raw_bid, 40)
            b = DB.fetch_one("SELECT Pk_BillId, Fk_FinId, Fk_ddoId, Fk_FundId, Fk_Anc, Fk_SectorId, BillAmount, GrossBillAmount, AutogenerateBillNo, Fk_BudgetHeadId FROM Acct_Bill_Master WHERE Pk_BillId = ?", [bid])
            if not b:
                continue
            if mode == 'post':
                if DB.fetch_scalar("SELECT COUNT(*) FROM Acct_Voucher_BillDetail WHERE fk_billid = ?", [bid]):
                    continue
                vid = f"BP-{datetime.now().strftime('%y%m%d%H%M%S')}"[:15]
                cnt = (DB.fetch_scalar("SELECT COUNT(*) + 1 FROM Acct_Voucher_Master WHERE fk_vtid = 2 AND fk_finid = ?", [b['Fk_FinId']]) or 1)
                vno = f"CO/BP-{cnt}"[:15]
                amt = float(b['BillAmount'] or b['GrossBillAmount'] or 0)
                DB.execute("""
                    INSERT INTO Acct_Voucher_Master
                        (pk_voucherid, voucherNo, manualvno, voucherDate, fk_locid, fk_fundid, fk_ddoid, fk_vtid,
                         VoucherTotal, Narration, fk_finid, fk_anc, voucherentrydate, fk_InsUserId, Approved, IsCancel, fk_sectorid)
                    VALUES (?, ?, ?, GETDATE(), ?, ?, ?, 2, ?, ?, ?, ?, GETDATE(), ?, 1, 0, ?)
                """, [vid, vno, safe_str(b['AutogenerateBillNo'] or vno, 50), safe_str(loc_id, 15) or 'CO-1', b['Fk_FundId'], b['Fk_ddoId'],
                      amt, f"Posted Bill {b['AutogenerateBillNo'] or bid}", b['Fk_FinId'], b['Fk_Anc'], uid[:15], b['Fk_SectorId']])
                DB.execute("INSERT INTO Acct_Voucher_BillDetail (fk_voucherid, fk_billid, IsFullFinal) VALUES (?, ?, 1)", [vid, bid])
                ok_cnt += 1
            else:
                vids = [r['fk_voucherid'] for r in DB.fetch_all("SELECT fk_voucherid FROM Acct_Voucher_BillDetail WHERE fk_billid = ?", [bid])]
                if not vids:
                    continue
                for v in vids:
                    DB.execute("UPDATE Acct_Voucher_Master SET IsCancel = 1, CancelReason = ?, canceldate = GETDATE() WHERE pk_voucherid = ?",
                               [safe_str(reason, 200) or f'{mode} by admin', v])
                DB.execute("DELETE FROM Acct_Voucher_BillDetail WHERE fk_billid = ?", [bid])
                DB.execute("INSERT INTO Acct_UnPostBill_Trn (fk_billid, RejectionReason, fk_InsUserId) VALUES (?, ?, ?)",
                           [bid, safe_str(reason, 200) or mode, uid])
                ok_cnt += 1
        if ok_cnt == 0:
            return False, 'warning', 'Selected bill(s) are already processed or ineligible.'
        return True, 'success', f'{ok_cnt} bill(s) processed ({mode}) successfully.'

    @staticmethod
    def get_receipt_challans(filters=None, page=1, per_page=15):
        filters = filters or {}
        offset = max(0, (page - 1) * per_page)
        where, params = "WHERE 1=1", []
        if filters.get('fin_id'):
            where += " AND M.fk_finId = ?"
            params.append(filters['fin_id'])
        if filters.get('ddo_id'):
            where += " AND M.fk_ddoId = ?"
            params.append(filters['ddo_id'])
        if filters.get('status') == 'P':
            where += " AND ISNULL(M.IsApproved, 0) = 0 AND ISNULL(M.Is_Reject, 0) = 0"
        elif filters.get('status') == 'A':
            where += " AND ISNULL(M.IsApproved, 0) = 1"
        total = DB.fetch_scalar(f"SELECT COUNT(*) FROM Acct_DDOIncomeLedgerExcel_Mst M {where}", params) or 0
        rows = DB.fetch_all(f"""
            SELECT M.Pk_Id AS id, ISNULL(M.ExcelNo, CAST(M.Pk_Id AS VARCHAR(20))) AS challan_no,
                   CONVERT(VARCHAR(10), M.ExcelDate, 103) AS challan_date,
                   ISNULL(D.Description, M.fk_ddoId) AS ddo_name,
                   ISNULL(FT.FeeType, '-') AS fee_type,
                   ISNULL(F.fundtype, '') AS fund_type,
                   ISNULL(H.Headcode, '') + ' ' + ISNULL(H.HeadDescription, '') AS scheme_name,
                   ISNULL((SELECT SUM(ISNULL(C.Amount, 0)) FROM Acct_DDOIncomeLedgerExcel_Tran T
                           INNER JOIN Acct_DDOIncomeLedgerExcelChequeDetail_Tran C ON C.Fk_DDOIncomeLedgerExcelLedgerId = T.Pk_Id
                           WHERE T.Fk_ExcelId = M.Pk_Id), 0) AS total_amt,
                   ISNULL(M.IsApproved, 0) AS is_approved, ISNULL(M.Is_Reject, 0) AS is_reject,
                   ISNULL(M.fk_voucherid, '') AS voucher_id, ISNULL(M.Remarks, '') AS remarks
            FROM Acct_DDOIncomeLedgerExcel_Mst M
            LEFT JOIN DDO_Mst D ON M.fk_ddoId = D.pk_ddoid
            LEFT JOIN Acct_FeeType_Mst FT ON M.fk_feeId = FT.Pk_FeeId
            LEFT JOIN fundtype_master F ON M.Fk_FundTypeId = F.pk_fundid
            LEFT JOIN Acct_HeadCode H ON M.Fk_anc = H.pk_anc
            {where} ORDER BY M.Pk_Id DESC
            OFFSET {offset} ROWS FETCH NEXT {per_page} ROWS ONLY
        """, params)
        return rows, int(total)

    @staticmethod
    def get_comp_vouchers(page=1, per_page=15, q=''):
        offset = max(0, (page - 1) * per_page)
        where, params = "WHERE 1=1", []
        if q:
            where += " AND (C.Cvoucherno LIKE ? OR C.fk_billid LIKE ?)"
            params.extend([f"%{q}%", f"%{q}%"])
        total = DB.fetch_scalar(f"SELECT COUNT(*) FROM Acct_Comp_Voucher_Mst C {where}", params) or 0
        rows = DB.fetch_all(f"""
            SELECT C.pk_vnoid AS id, ISNULL(C.Cvoucherno, '') AS vno, ISNULL(C.Cvouchercode, '') AS vcode,
                   CONVERT(VARCHAR(10), C.Cvoucherdate, 103) AS vdate,
                   ISNULL(C.fk_billid, '') AS bill_id,
                   ISNULL(B.AutogenerateBillNo, B.ManualBillNo) AS bill_no,
                   ISNULL(B.BillAmount, 0) AS amount,
                   ISNULL(D.Description, B.Fk_ddoId) AS ddo_name
            FROM Acct_Comp_Voucher_Mst C
            LEFT JOIN Acct_Bill_Master B ON C.fk_billid = B.Pk_BillId
            LEFT JOIN DDO_Mst D ON B.Fk_ddoId = D.pk_ddoid
            {where} ORDER BY C.pk_vnoid DESC
            OFFSET {offset} ROWS FETCH NEXT {per_page} ROWS ONLY
        """, params)
        return rows, int(total)

    # ------------------------------------------------------------------
    # CORE ACCOUNTS REPORTS + ALL 22 ANNUAL SCHEDULES + RECEIPT REPORTS
    # ------------------------------------------------------------------
    @staticmethod
    def get_report_data(slug, filters):
        fin_id = filters.get('fin_id') or ''
        ddo_id = filters.get('ddo_id') or ''
        fund_id = filters.get('fund_id') or ''
        anc_id = safe_int(filters.get('anc_id'), 0)
        ledger_id = filters.get('ledger_id') or ''
        from_dt = safe_date_iso(filters.get('from_date'))
        to_dt = safe_date_iso(filters.get('to_date'))

        # 1. Bank Book / Cash Book / Ledger Book / Scheme-Dependent Ledger Book / Monthly Bank Ledger
        if slug in ('bank_book', 'cash_book', 'ledger_book', 'ledger_book_scheme', 'monthly_bank_ledger'):
            where, p = "WHERE ISNULL(V.IsCancel, 0) = 0", []
            if fin_id: where += " AND V.fk_finid = ?"; p.append(fin_id)
            if ddo_id: where += " AND V.fk_ddoid = ?"; p.append(ddo_id)
            if fund_id: where += " AND V.fk_fundid = ?"; p.append(fund_id)
            if anc_id: where += " AND V.fk_anc = ?"; p.append(anc_id)
            if from_dt: where += " AND V.voucherDate >= ?"; p.append(from_dt)
            if to_dt: where += " AND V.voucherDate <= DATEADD(day, 1, CAST(? AS DATE))"; p.append(to_dt)
            if ledger_id:
                where += " AND D.fk_ledgerid = ?"; p.append(ledger_id)
            elif slug in ('bank_book', 'monthly_bank_ledger'):
                where += " AND LTRIM(RTRIM(ISNULL(G.GroupType, ''))) = 'B'"
            elif slug == 'cash_book':
                where += " AND LTRIM(RTRIM(ISNULL(G.GroupType, ''))) = 'C'"

            rows = DB.fetch_all(f"""
                SELECT TOP 300 CONVERT(VARCHAR(10), V.voucherDate, 103) AS vdate,
                       ISNULL(V.voucherNo, V.pk_voucherid) AS vno,
                       ISNULL(VT.VoucherName, '') AS vtype,
                       ISNULL(L.LedgerName, D.fk_ledgerid) AS ledger_name,
                       ISNULL(H.Headcode, '-') AS scheme_code,
                       ISNULL(V.Narration, D.ShortNarration) AS narration,
                       CASE WHEN UPPER(LTRIM(RTRIM(D.crdr))) = 'DR' THEN ISNULL(D.Amount, 0) ELSE 0 END AS dr_amt,
                       CASE WHEN UPPER(LTRIM(RTRIM(D.crdr))) = 'CR' THEN ISNULL(D.Amount, 0) ELSE 0 END AS cr_amt
                FROM Acct_Voucher_Details D
                INNER JOIN Acct_Voucher_Master V ON D.fk_voucherid = V.pk_voucherid
                LEFT JOIN Acct_VoucherType_Master VT ON V.fk_vtid = VT.pk_vtid
                LEFT JOIN Acct_Ledger_Master L ON D.fk_ledgerid = L.pk_lid
                LEFT JOIN Acct_Group_Master G ON L.fk_grid = G.pk_grid
                LEFT JOIN Acct_HeadCode H ON V.fk_anc = H.pk_anc
                {where} ORDER BY V.voucherDate, V.pk_voucherid, D.sn
            """, p)
            headers = ['S.No.', 'Date', 'Voucher No.', 'Type', 'Ledger Account', 'Scheme', 'Particulars / Narration', 'Debit (Rs.)', 'Credit (Rs.)', 'Balance (Rs.)']
            data, bal = [], 0.0
            for i, r in enumerate(rows):
                dr, cr = float(r['dr_amt'] or 0), float(r['cr_amt'] or 0)
                bal += (dr - cr)
                bal_txt = f"{abs(bal):,.2f} {'Dr' if bal >= 0 else 'Cr'}"
                data.append([i+1, r['vdate'] or '-', r['vno'], r['vtype'], r['ledger_name'], r['scheme_code'],
                             (r['narration'] or '')[:70], f"{dr:,.2f}" if dr else '-', f"{cr:,.2f}" if cr else '-', bal_txt])
            return headers, data

        # 2. Trial Balance
        if slug == 'trial_balance':
            where, p = "WHERE ISNULL(V.IsCancel, 0) = 0", []
            if fin_id: where += " AND V.fk_finid = ?"; p.append(fin_id)
            if ddo_id: where += " AND V.fk_ddoid = ?"; p.append(ddo_id)
            if fund_id: where += " AND V.fk_fundid = ?"; p.append(fund_id)
            if anc_id: where += " AND V.fk_anc = ?"; p.append(anc_id)
            rows = DB.fetch_all(f"""
                SELECT TOP 400 L.pk_lid, L.LedgerName AS ledger_name, ISNULL(G.GroupName, '-') AS group_name,
                       ISNULL(G.GroupNature, '') AS nature,
                       SUM(CASE WHEN UPPER(LTRIM(RTRIM(D.crdr))) = 'DR' THEN ISNULL(D.Amount, 0) ELSE 0 END) AS dr_total,
                       SUM(CASE WHEN UPPER(LTRIM(RTRIM(D.crdr))) = 'CR' THEN ISNULL(D.Amount, 0) ELSE 0 END) AS cr_total
                FROM Acct_Voucher_Details D
                INNER JOIN Acct_Voucher_Master V ON D.fk_voucherid = V.pk_voucherid
                INNER JOIN Acct_Ledger_Master L ON D.fk_ledgerid = L.pk_lid
                LEFT JOIN Acct_Group_Master G ON L.fk_grid = G.pk_grid
                {where}
                GROUP BY L.pk_lid, L.LedgerName, G.GroupName, G.GroupNature
                ORDER BY G.GroupName, L.LedgerName
            """, p)
            headers = ['S.No.', 'Account Group', 'Nature', 'Ledger Name', 'Total Debit (Rs.)', 'Total Credit (Rs.)', 'Closing Dr (Rs.)', 'Closing Cr (Rs.)']
            data = []
            tot_dr, tot_cr, tot_cdr, tot_ccr = 0.0, 0.0, 0.0, 0.0
            suppress_zero = bool(filters.get('suppress_zero'))
            for r in rows:
                dr, cr = float(r['dr_total'] or 0), float(r['cr_total'] or 0)
                diff = dr - cr
                if suppress_zero and abs(diff) < 0.005:
                    continue
                tot_dr += dr; tot_cr += cr
                if diff > 0: tot_cdr += diff
                else: tot_ccr += abs(diff)
                data.append([len(data)+1, r['group_name'], r['nature'], r['ledger_name'],
                             f"{dr:,.2f}", f"{cr:,.2f}", f"{diff:,.2f}" if diff > 0 else '0.00', f"{abs(diff):,.2f}" if diff < 0 else '0.00'])
            if data:
                data.append(['', 'TOTAL', '', f'{len(data)} Ledgers', f"{tot_dr:,.2f}", f"{tot_cr:,.2f}", f"{tot_cdr:,.2f}", f"{tot_ccr:,.2f}"])
            return headers, data

        # 3. Balance Sheet / Income & Expenditure / Consolidated Schedule
        if slug in ('balance_sheet', 'income_expenditure', 'schedule_summary'):
            where, p = "WHERE ISNULL(V.IsCancel, 0) = 0", []
            if fin_id: where += " AND V.fk_finid = ?"; p.append(fin_id)
            if fund_id: where += " AND V.fk_fundid = ?"; p.append(fund_id)
            if slug == 'balance_sheet':
                where += " AND G.GroupNature IN ('A', 'L')"
            elif slug == 'income_expenditure':
                where += " AND G.GroupNature IN ('I', 'E')"
            rows = DB.fetch_all(f"""
                SELECT ISNULL(S.Code, '-') AS sch_code, ISNULL(S.schedulename, G.GroupName) AS head_name,
                       CASE G.GroupNature WHEN 'A' THEN 'Asset' WHEN 'L' THEN 'Liability' WHEN 'I' THEN 'Income' WHEN 'E' THEN 'Expenditure' ELSE G.GroupNature END AS nature_lbl,
                       SUM(CASE WHEN UPPER(LTRIM(RTRIM(D.crdr))) = 'DR' THEN ISNULL(D.Amount, 0) ELSE 0 END) AS dr_amt,
                       SUM(CASE WHEN UPPER(LTRIM(RTRIM(D.crdr))) = 'CR' THEN ISNULL(D.Amount, 0) ELSE 0 END) AS cr_amt
                FROM Acct_Voucher_Details D
                INNER JOIN Acct_Voucher_Master V ON D.fk_voucherid = V.pk_voucherid
                INNER JOIN Acct_Ledger_Master L ON D.fk_ledgerid = L.pk_lid
                INNER JOIN Acct_Group_Master G ON L.fk_grid = G.pk_grid
                LEFT JOIN Acct_Schedule_Mst S ON S.fk_grid = G.pk_grid OR S.fk_grid = G.fk_Parentgrid
                {where}
                GROUP BY S.Code, S.schedulename, G.GroupName, G.GroupNature
                ORDER BY nature_lbl, sch_code, head_name
            """, p)
            headers = ['S.No.', 'Schedule', 'Category', 'Account Head / Group', 'Debit (Rs.)', 'Credit (Rs.)', 'Net Balance (Rs.)']
            data = []
            for i, r in enumerate(rows):
                dr, cr = float(r['dr_amt'] or 0), float(r['cr_amt'] or 0)
                net = abs(dr - cr)
                data.append([i+1, r['sch_code'], r['nature_lbl'], r['head_name'], f"{dr:,.2f}", f"{cr:,.2f}", f"{net:,.2f}"])
            return headers, data

        # 4. Annual Account Schedules 1 to 23
        if slug.startswith('schedule_'):
            sch_num = slug.replace('schedule_', '')
            if sch_num == '8':
                where, p = "WHERE 1=1", []
                if fin_id: where += " AND M.fk_finid = ?"; p.append(fin_id)
                rows = DB.fetch_all(f"""
                    SELECT ISNULL(A.Description, CAST(T.fk_asstid AS VARCHAR(20))) AS asset_name,
                           ISNULL(T.rate, 0) AS rate, ISNULL(T.gross_cost_beg, 0) AS g_beg,
                           ISNULL(T.gross_addition, 0) AS g_add, ISNULL(T.gross_deduction, 0) AS g_ded,
                           ISNULL(T.gross_cost_end, 0) AS g_end, ISNULL(T.depr_total, 0) AS dep_tot,
                           ISNULL(T.net_curyear_end, 0) AS net_cur, ISNULL(T.net_prev_end, 0) AS net_prev
                    FROM Acct_Schedule8_Trn T
                    INNER JOIN Acct_Schedule8_mst M ON T.fk_scid = M.scdl_id
                    LEFT JOIN Acct_Fixed_Asset_Mst A ON T.fk_asstid = A.pk_asstid
                    {where} ORDER BY T.Tscdl_id
                """, p)
                headers = ['S.No.', 'Fixed Asset Description', 'Rate %', 'Gross Opening', 'Additions', 'Deductions', 'Gross Closing', 'Total Depr.', 'Net Current Year', 'Net Prev Year']
                data = [[i+1, r['asset_name'], f"{float(r['rate'] or 0):.1f}%", f"{float(r['g_beg'] or 0):,.2f}",
                         f"{float(r['g_add'] or 0):,.2f}", f"{float(r['g_ded'] or 0):,.2f}", f"{float(r['g_end'] or 0):,.2f}",
                         f"{float(r['dep_tot'] or 0):,.2f}", f"{float(r['net_cur'] or 0):,.2f}", f"{float(r['net_prev'] or 0):,.2f}"] for i, r in enumerate(rows)]
                return headers, data

            sch = DB.fetch_one("SELECT pk_sc, Code, schedulename, fk_grid FROM Acct_Schedule_Mst WHERE Code = ?", [sch_num])
            grid = sch['fk_grid'] if sch else 0
            where, p = "WHERE ISNULL(V.IsCancel, 0) = 0", []
            if fin_id: where += " AND V.fk_finid = ?"; p.append(fin_id)
            if grid:
                where += " AND (G.pk_grid = ? OR G.fk_Parentgrid = ? OR G.fk_BaseGroupID = ?)"
                p.extend([grid, grid, grid])
            rows = DB.fetch_all(f"""
                SELECT TOP 300 ISNULL(G.GroupName, '') AS group_name, L.LedgerName AS ledger_name,
                       SUM(CASE WHEN UPPER(LTRIM(RTRIM(D.crdr))) = 'DR' THEN ISNULL(D.Amount, 0) ELSE 0 END) AS dr_amt,
                       SUM(CASE WHEN UPPER(LTRIM(RTRIM(D.crdr))) = 'CR' THEN ISNULL(D.Amount, 0) ELSE 0 END) AS cr_amt
                FROM Acct_Voucher_Details D
                INNER JOIN Acct_Voucher_Master V ON D.fk_voucherid = V.pk_voucherid
                INNER JOIN Acct_Ledger_Master L ON D.fk_ledgerid = L.pk_lid
                INNER JOIN Acct_Group_Master G ON L.fk_grid = G.pk_grid
                {where} GROUP BY G.GroupName, L.LedgerName ORDER BY G.GroupName, L.LedgerName
            """, p)
            headers = ['S.No.', 'Sub-Group', 'Ledger Account', 'Debit (Rs.)', 'Credit (Rs.)', 'Net Schedule Amount (Rs.)']
            data = [[i+1, r['group_name'], r['ledger_name'], f"{float(r['dr_amt'] or 0):,.2f}",
                     f"{float(r['cr_amt'] or 0):,.2f}", f"{abs(float(r['dr_amt'] or 0) - float(r['cr_amt'] or 0)):,.2f}"] for i, r in enumerate(rows)]
            return headers, data

        # 5. Receipt Accounting Income Reports (6 reports) & Cash Receipt/Payment Expense/Income
        if slug in ('month_wise_income', 'date_wise_income', 'dept_monthly_income', 'dept_yearly_income', 'security_report', 'monthwise_income_stmt', 'cash_rp_income'):
            where, p = "WHERE ISNULL(M.Is_Reject, 0) = 0", []
            if fin_id: where += " AND M.fk_finId = ?"; p.append(fin_id)
            if ddo_id: where += " AND M.fk_ddoId = ?"; p.append(ddo_id)
            if fund_id: where += " AND M.Fk_FundTypeId = ?"; p.append(fund_id)
            rows = DB.fetch_all(f"""
                SELECT TOP 300 ISNULL(D.Description, M.fk_ddoId) AS ddo_name,
                       ISNULL(FT.FeeType, '-') AS fee_type,
                       ISNULL(F.fundtype, '') AS fund_type,
                       ISNULL(H.Headcode, '') + ' ' + ISNULL(H.HeadDescription, '') AS scheme_name,
                       YEAR(M.ExcelDate) AS yr, MONTH(M.ExcelDate) AS mn,
                       COUNT(DISTINCT M.Pk_Id) AS challans,
                       SUM(ISNULL(C.Amount, 0)) AS total_amt
                FROM Acct_DDOIncomeLedgerExcel_Mst M
                LEFT JOIN Acct_DDOIncomeLedgerExcel_Tran T ON T.Fk_ExcelId = M.Pk_Id
                LEFT JOIN Acct_DDOIncomeLedgerExcelChequeDetail_Tran C ON C.Fk_DDOIncomeLedgerExcelLedgerId = T.Pk_Id
                LEFT JOIN DDO_Mst D ON M.fk_ddoId = D.pk_ddoid
                LEFT JOIN Acct_FeeType_Mst FT ON M.fk_feeId = FT.Pk_FeeId
                LEFT JOIN fundtype_master F ON M.Fk_FundTypeId = F.pk_fundid
                LEFT JOIN Acct_HeadCode H ON M.Fk_anc = H.pk_anc
                {where}
                GROUP BY D.Description, M.fk_ddoId, FT.FeeType, F.fundtype, H.Headcode, H.HeadDescription, YEAR(M.ExcelDate), MONTH(M.ExcelDate)
                ORDER BY yr DESC, mn DESC, total_amt DESC
            """, p)
            headers = ['S.No.', 'DDO / Department', 'Fee Type', 'Fund Type', 'Scheme', 'Year/Month', 'Challans', 'Total Income (Rs.)']
            data = [[i+1, r['ddo_name'], r['fee_type'], r['fund_type'], r['scheme_name'],
                     f"{r['yr'] or ''}-{str(r['mn'] or '').zfill(2)}", r['challans'], f"{float(r['total_amt'] or 0):,.2f}"] for i, r in enumerate(rows)]
            return headers, data

        # 6. GUC Reports
        if slug in ('guc_report', 'guc_report_new'):
            where, p = "WHERE 1=1", []
            if fin_id: where += " AND A.fk_finid = ?"; p.append(fin_id)
            if ddo_id: where += " AND A.fk_ddoid = ?"; p.append(ddo_id)
            rows = DB.fetch_all(f"""
                SELECT ISNULL(D.Description, A.fk_ddoid) AS ddo_name, ISNULL(F.fundtype, '') AS fund_type,
                       ISNULL(H.Headcode, '') + ' ' + ISNULL(H.HeadDescription, '') AS scheme_name,
                       ISNULL(A.nameauthority, '') AS authority, ISNULL(A.letterno, '') AS letter_no,
                       CONVERT(VARCHAR(10), A.[Date], 103) AS dt, ISNULL(A.amount, 0) AS amount, ISNULL(A.details, '') AS details
                FROM BMS_AUCDetails A
                LEFT JOIN DDO_Mst D ON A.fk_ddoid = D.pk_ddoid
                LEFT JOIN fundtype_master F ON A.fk_fundid = F.pk_fundid
                LEFT JOIN Acct_HeadCode H ON A.fk_anc = H.pk_anc
                {where} ORDER BY A.pk_aucid DESC
            """, p)
            headers = ['S.No.', 'DDO', 'Fund Type', 'Scheme', 'Sanctioning Authority', 'Letter No.', 'Date', 'Amount (Rs.)', 'Details']
            data = [[i+1, r['ddo_name'], r['fund_type'], r['scheme_name'], r['authority'], r['letter_no'], r['dt'] or '-', f"{float(r['amount'] or 0):,.2f}", r['details']] for i, r in enumerate(rows)]
            return headers, data

        # 7. Classified Abstract / Month Wise Expense / Cash RP Expense / Month Wise Ledger / Undrawn / Bank Statement Consolidate / NPS
        where, p = "WHERE ISNULL(V.IsCancel, 0) = 0", []
        if fin_id: where += " AND V.fk_finid = ?"; p.append(fin_id)
        if ddo_id: where += " AND V.fk_ddoid = ?"; p.append(ddo_id)
        if fund_id: where += " AND V.fk_fundid = ?"; p.append(fund_id)
        if anc_id: where += " AND V.fk_anc = ?"; p.append(anc_id)
        if slug == 'monthly_undrawn':
            where += " AND ISNULL(V.Approved, 0) = 0"
        rows = DB.fetch_all(f"""
            SELECT TOP 300 ISNULL(D.Description, V.fk_ddoid) AS ddo_name,
                   ISNULL(F.fundtype, '') AS fund_type,
                   ISNULL(H.Headcode, '') + ' ' + ISNULL(H.HeadDescription, '') AS scheme_name,
                   YEAR(V.voucherDate) AS yr, MONTH(V.voucherDate) AS mn,
                   COUNT(*) AS v_cnt, SUM(ISNULL(V.VoucherTotal, 0)) AS total_amt
            FROM Acct_Voucher_Master V
            LEFT JOIN DDO_Mst D ON V.fk_ddoid = D.pk_ddoid
            LEFT JOIN fundtype_master F ON V.fk_fundid = F.pk_fundid
            LEFT JOIN Acct_HeadCode H ON V.fk_anc = H.pk_anc
            {where}
            GROUP BY D.Description, V.fk_ddoid, F.fundtype, H.Headcode, H.HeadDescription, YEAR(V.voucherDate), MONTH(V.voucherDate)
            ORDER BY yr DESC, mn DESC, total_amt DESC
        """, p)
        headers = ['S.No.', 'DDO / Department', 'Fund Type', 'Scheme', 'Year-Month', 'Vouchers', 'Total Amount (Rs.)']
        data = [[i+1, r['ddo_name'], r['fund_type'], r['scheme_name'],
                 f"{r['yr'] or ''}-{str(r['mn'] or '').zfill(2)}", r['v_cnt'], f"{float(r['total_amt'] or 0):,.2f}"] for i, r in enumerate(rows)]
        return headers, data
