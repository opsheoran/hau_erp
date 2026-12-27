from datetime import datetime
from app.cache import cached_call, data_cache
from app.db import DB
from app.security import safe_date_iso, safe_float, safe_int, safe_str


class FinancialAccountsModel:
    """SQL Server data access layer for Financial Accounts (Module 14 — all 107 active live pages)."""

    # ------------------------------------------------------------------
    # DASHBOARD CHARTS (2 LIVE HIGHCHARTS CARDS ON Admin_Home.aspx?MID=MTQ=)
    # ------------------------------------------------------------------
    @staticmethod
    def get_locations():
        return cached_call(
            data_cache, ('fa_locations',), 300,
            lambda: DB.fetch_all("SELECT pk_locid AS id, locname AS name FROM Location_Mst WHERE ISNULL(locname,'') <> '' ORDER BY locname"),
        )

    @staticmethod
    def get_location_name(loc_id):
        lid = safe_str(loc_id, 25)
        if not lid:
            return 'Comptroller, Hisar'
        for loc in FinancialAccountsModel.get_locations():
            if str(loc['id']) == lid:
                return loc['name']
        return 'Comptroller, Hisar'

    @staticmethod
    def get_default_dashboard_fin_id():
        def _load():
            row = DB.fetch_one("""
                SELECT TOP 1 V.fk_finid AS id
                FROM Acct_Voucher_Master V
                INNER JOIN SAL_Financial_Year FY ON V.fk_finid = FY.pk_finid
                ORDER BY FY.date1 DESC
            """)
            return row['id'] if row else FinancialAccountsModel.get_active_fin_year()['id']
        return cached_call(data_cache, ('fa_default_dash_fin',), 120, _load)

    @staticmethod
    def get_dashboard_voucher_stats(fin_id='', loc_id=''):
        def _load():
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
        return cached_call(data_cache, ('fa_dash_stats', str(fin_id or ''), str(loc_id or '')), 60, _load)

    # ------------------------------------------------------------------
    # COMMON LOOKUPS (Cached in data_cache — instant invalidation on any DB write)
    # ------------------------------------------------------------------
    @staticmethod
    def get_fin_years():
        return cached_call(
            data_cache, ('fa_fin_years',), 300,
            lambda: DB.fetch_all("""
                SELECT pk_finid AS id,
                       CAST(YEAR(date1) AS VARCHAR(4)) + '-' + CAST(YEAR(date2) AS VARCHAR(4)) AS name,
                       CONVERT(VARCHAR(10), date1, 103) AS start_dmy,
                       CONVERT(VARCHAR(10), date2, 103) AS end_dmy,
                       CONVERT(VARCHAR(10), date1, 23) AS start_iso,
                       CONVERT(VARCHAR(10), date2, 23) AS end_iso
                FROM SAL_Financial_Year ORDER BY date1 DESC
            """),
        )

    @staticmethod
    def get_active_fin_year(user_id=None):
        uid = str(user_id or '')
        def _load():
            if uid:
                row = DB.fetch_one("""
                    SELECT TOP 1 FY.pk_finid AS id,
                           CAST(YEAR(FY.date1) AS VARCHAR(4)) + '-' + CAST(YEAR(FY.date2) AS VARCHAR(4)) AS name,
                           CONVERT(VARCHAR(10), FY.date1, 103) AS start_dmy,
                           CONVERT(VARCHAR(10), FY.date2, 103) AS end_dmy
                    FROM Acct_User_Configuration C
                    INNER JOIN SAL_Financial_Year FY ON C.finid = FY.pk_finid
                    WHERE C.userid = ?
                """, [uid])
                if row:
                    row['is_customized'] = True
                    return row
            row = DB.fetch_one("""
                SELECT TOP 1 pk_finid AS id,
                       CAST(YEAR(date1) AS VARCHAR(4)) + '-' + CAST(YEAR(date2) AS VARCHAR(4)) AS name,
                       CONVERT(VARCHAR(10), date1, 103) AS start_dmy,
                       CONVERT(VARCHAR(10), date2, 103) AS end_dmy
                FROM SAL_Financial_Year WHERE active = 'Y' OR active = '1' ORDER BY date1 DESC
            """)
            if row:
                row['is_customized'] = False
                return row
            fallback = DB.fetch_one("""
                SELECT TOP 1 pk_finid AS id,
                       CAST(YEAR(date1) AS VARCHAR(4)) + '-' + CAST(YEAR(date2) AS VARCHAR(4)) AS name,
                       CONVERT(VARCHAR(10), date1, 103) AS start_dmy,
                       CONVERT(VARCHAR(10), date2, 103) AS end_dmy
                FROM SAL_Financial_Year ORDER BY date1 DESC
            """) or {'id': 'ES-28', 'name': '2025-2026', 'start_dmy': '01/04/2025', 'end_dmy': '31/03/2026'}
            fallback['is_customized'] = False
            return fallback
        return dict(cached_call(data_cache, ('fa_active_fy', uid), 120, _load))

    @staticmethod
    def get_default_ddo_for_location(loc_id=''):
        lid = safe_str(loc_id, 25)
        def _load():
            if lid:
                row = DB.fetch_one("""
                    SELECT TOP 1 D.pk_ddoid AS id, D.Description AS name
                    FROM DDO_Loc_Mapping DL
                    INNER JOIN DDO_Mst D ON DL.fk_ddoid = D.pk_ddoid
                    WHERE DL.fk_locid = ? AND ISNULL(D.Description, '') <> ''
                    ORDER BY D.Description
                """, [lid])
                if row:
                    return (row['id'], row['name'])
            row = DB.fetch_one("SELECT TOP 1 pk_ddoid AS id, Description AS name FROM DDO_Mst WHERE Description = 'Comptroller'")
            if row:
                return (row['id'], row['name'])
            return ('VC-37', 'Comptroller')
        return cached_call(data_cache, ('fa_def_ddo', lid), 300, _load)

    @staticmethod
    def get_ddos(loc_id=None, location_scoped=False):
        lid = safe_str(loc_id, 25) if loc_id else ''
        def _load():
            if lid and location_scoped:
                default_ddo_id, _ = FinancialAccountsModel.get_default_ddo_for_location(lid)
                if default_ddo_id != 'VC-37':
                    rows = DB.fetch_all("""
                        SELECT DISTINCT D.pk_ddoid AS id, D.Description AS name
                        FROM DDO_Loc_Mapping DL
                        INNER JOIN DDO_Mst D ON DL.fk_ddoid = D.pk_ddoid
                        WHERE DL.fk_locid = ? AND ISNULL(D.Description, '') <> ''
                        ORDER BY D.Description
                    """, [lid])
                    if rows:
                        return rows
            return DB.fetch_all("SELECT pk_ddoid AS id, Description AS name FROM DDO_Mst WHERE ISNULL(Description, '') <> '' ORDER BY Description")
        return cached_call(data_cache, ('fa_ddos', lid, bool(location_scoped)), 300, _load)

    @staticmethod
    def get_departments(loc_id=None, ddo_id=None):
        """Return departments mapped to the selected DDO or active Location via DDO_Loc_Mapping + Sal_DDO_Dept_Map_Mst/Dtl."""
        did = safe_str(ddo_id, 25) if ddo_id else ''
        lid = safe_str(loc_id, 25) if loc_id else ''
        def _load():
            if did:
                rows = DB.fetch_all("""
                    SELECT DISTINCT D.pk_deptid AS id, D.description AS name
                    FROM Sal_DDO_Dept_Map_Mst M
                    INNER JOIN Sal_DDO_Dept_Map_Dtl MD ON M.pk_ddmid = MD.fk_ddmid
                    INNER JOIN Department_Mst D ON MD.fk_deptid = D.pk_deptid
                    WHERE M.fk_ddoid = ? AND ISNULL(D.description, '') <> ''
                    ORDER BY D.description
                """, [did])
                if rows:
                    return rows
                rows = DB.fetch_all("""
                    SELECT DISTINCT D.pk_deptid AS id, D.description AS name
                    FROM SAL_Employee_Mst E
                    INNER JOIN Department_Mst D ON E.fk_deptid = D.pk_deptid
                    WHERE E.fk_ddoid = ? AND ISNULL(D.description, '') <> ''
                    ORDER BY D.description
                """, [did])
                if rows:
                    return rows
            if lid:
                rows = DB.fetch_all("""
                    SELECT DISTINCT D.pk_deptid AS id, D.description AS name
                    FROM DDO_Loc_Mapping DL
                    INNER JOIN Sal_DDO_Dept_Map_Mst M ON DL.fk_ddoid = M.fk_ddoid
                    INNER JOIN Sal_DDO_Dept_Map_Dtl MD ON M.pk_ddmid = MD.fk_ddmid
                    INNER JOIN Department_Mst D ON MD.fk_deptid = D.pk_deptid
                    WHERE DL.fk_locid = ? AND ISNULL(D.description, '') <> ''
                    ORDER BY D.description
                """, [lid])
                if rows:
                    return rows
                rows = DB.fetch_all("""
                    SELECT DISTINCT D.pk_deptid AS id, D.description AS name
                    FROM SAL_Employee_Mst E
                    INNER JOIN Department_Mst D ON E.fk_deptid = D.pk_deptid
                    WHERE E.fk_locid = ? AND ISNULL(D.description, '') <> ''
                    ORDER BY D.description
                """, [lid])
                if rows:
                    return rows
            return DB.fetch_all("SELECT pk_deptid AS id, description AS name FROM Department_Mst WHERE ISNULL(description, '') <> '' ORDER BY description")
        return cached_call(data_cache, ('fa_depts', lid, did), 300, _load)

    @staticmethod
    def get_sections(dept_id=None):
        dep = safe_str(dept_id, 25) if dept_id else ''
        if not dep:
            return []
        return cached_call(
            data_cache, ('fa_sections', dep), 300,
            lambda: DB.fetch_all("""
                SELECT pk_sectionid AS id, description AS name
                FROM SAL_Section_Mst
                WHERE fk_deptid = ? AND ISNULL(description, '') <> ''
                ORDER BY description
            """, [dep]),
        )

    @staticmethod
    def get_sectors(ddo_id=None):
        did = safe_str(ddo_id, 25) if ddo_id else ''
        # Central Comptroller (VC-37) operates across all Sub-Departments (matches live 109-item dropdown)
        eff_did = '' if (not did or did == 'VC-37') else did
        def _load():
            if eff_did:
                rows = DB.fetch_all("""
                    SELECT DISTINCT S.Pk_SectorId AS id, S.Description AS name, ISNULL(S.Sorder, 9999) AS ord
                    FROM BMS_Sector_Mst S
                    INNER JOIN BMS_DDOBudgetHeadMapp_Mst M ON M.fk_sectorid = S.Pk_SectorId
                    WHERE M.fk_ddoid = ?
                    ORDER BY ISNULL(S.Sorder, 9999), S.Description
                """, [eff_did])
                if rows:
                    return [{'id': r['id'], 'name': r['name']} for r in rows]
            return DB.fetch_all("SELECT Pk_SectorId AS id, Description AS name FROM BMS_Sector_Mst ORDER BY ISNULL(Sorder, 9999), Description")
        return cached_call(data_cache, ('fa_sectors', eff_did), 300, _load)

    @staticmethod
    def get_fund_types():
        return cached_call(
            data_cache, ('fa_fund_types',), 300,
            lambda: DB.fetch_all("SELECT pk_fundid AS id, fundtype AS name FROM fundtype_master WHERE ISNULL(fundtype, '') NOT IN ('', '---') ORDER BY fundtype"),
        )

    @staticmethod
    def get_schemes(fund_id=None, limit=1000):
        fid = safe_str(fund_id, 25) if fund_id else ''
        lim = int(limit)
        def _load():
            if fid:
                return DB.fetch_all(f"""
                    SELECT TOP {lim} pk_anc AS id, ISNULL(Headcode, '') + ' - ' + ISNULL(HeadDescription, '') AS name
                    FROM Acct_HeadCode WHERE fk_fundid = ? AND ISNULL(Active, 1) = 1 ORDER BY Headcode, HeadDescription
                """, [fid])
            return DB.fetch_all(f"""
                SELECT TOP {lim} pk_anc AS id, ISNULL(Headcode, '') + ' - ' + ISNULL(HeadDescription, '') AS name
                FROM Acct_HeadCode WHERE ISNULL(Active, 1) = 1 ORDER BY Headcode, HeadDescription
            """)
        return cached_call(data_cache, ('fa_schemes', fid, lim), 300, _load)

    @staticmethod
    def get_voucher_types():
        return cached_call(
            data_cache, ('fa_vtypes',), 300,
            lambda: DB.fetch_all("SELECT pk_vtid AS id, VoucherName AS name FROM Acct_VoucherType_Master ORDER BY pk_vtid"),
        )

    @staticmethod
    def get_voucher_codes():
        return cached_call(
            data_cache, ('fa_vcodes',), 300,
            lambda: DB.fetch_all("SELECT pk_vrcodeid AS id, LTRIM(RTRIM(description)) AS name FROM Acct_VoucherCode_Mst WHERE ISNULL(LTRIM(RTRIM(description)), '') <> '' ORDER BY description ASC"),
        )

    @staticmethod
    def get_user_mapped_fund_id(user_id):
        """Return locked fk_fundid from Acct_Fundtype_User_Mapping for section users (acc_plan=VC-3, acc_icar=VC-5, acc_non=VC-1)."""
        uid = safe_str(user_id, 25)
        if not uid:
            return ''
        def _load():
            val = DB.fetch_scalar("SELECT TOP 1 fk_fundid FROM Acct_Fundtype_User_Mapping WHERE fk_userid = ?", [uid])
            return safe_str(val, 20) if val else ''
        return cached_call(data_cache, ('fa_user_fund', uid), 300, _load)

    @staticmethod
    def get_payment_modes():
        return cached_call(
            data_cache, ('fa_pay_modes',), 300,
            lambda: DB.fetch_all("SELECT Pk_PaymentMode AS id, Description AS name FROM Acct_PaymentMode ORDER BY Pk_PaymentMode"),
        )

    @staticmethod
    def get_payment_modes_alpha():
        return cached_call(
            data_cache, ('fa_pay_modes_alpha',), 300,
            lambda: DB.fetch_all("SELECT Pk_PaymentMode AS id, Description AS name FROM Acct_PaymentMode ORDER BY Description"),
        )

    @staticmethod
    def get_next_receipt_challan_no(ddo_id, fy):
        did = safe_str(ddo_id, 25)
        alias = ''
        if did:
            alias = (DB.fetch_scalar("SELECT ddoAlias FROM DDO_Mst WHERE pk_ddoid = ?", [did]) or '').strip()
        prefix = alias or 'CU'
        fy_name = (fy or {}).get('name') or ''
        parts = fy_name.split('-')
        if len(parts) == 2 and len(parts[0]) == 4 and len(parts[1]) == 4:
            fy_code = f"{parts[0][2:]}{parts[1][2:]}"
        else:
            yr = datetime.now().strftime('%y')
            fy_code = f"{yr}{int(yr)+1:02d}"
        cnt = DB.fetch_scalar(
            "SELECT COUNT(*) + 1 FROM Acct_DDOIncomeLedgerExcel_Mst WHERE fk_ddoId = ? AND fk_finId = ?",
            [did, (fy or {}).get('id', '')],
        ) or 1
        return f"{prefix}/RC/{fy_code}-{int(cnt)}"

    @staticmethod
    def get_receipt_challan_ledgers(ddo_id, fee_id, fund_id, anc_id, dept_id=''):
        did = safe_str(ddo_id, 25)
        fid = safe_int(fee_id, 0)
        fund = safe_str(fund_id, 25)
        anc = safe_int(anc_id, 0)
        dep = safe_str(dept_id, 25)
        if not (did and fid and fund and anc):
            return []
        map_row = None
        if dep:
            map_row = DB.fetch_one("""
                SELECT TOP 1 pk_emaplid
                FROM Acct_DDO_IncomeLedgerMapping_Mst
                WHERE fk_ddoid = ? AND fk_feeid = ? AND Fk_FundId = ? AND Fk_anc = ? AND Fk_deptid = ?
                ORDER BY pk_emaplid DESC
            """, [did, fid, fund, anc, dep])
        if not map_row:
            map_row = DB.fetch_one("""
                SELECT TOP 1 pk_emaplid
                FROM Acct_DDO_IncomeLedgerMapping_Mst
                WHERE fk_ddoid = ? AND fk_feeid = ? AND Fk_FundId = ? AND Fk_anc = ?
                  AND (Fk_deptid IS NULL OR LTRIM(RTRIM(Fk_deptid)) = '')
                ORDER BY pk_emaplid DESC
            """, [did, fid, fund, anc])
        if not map_row:
            map_row = DB.fetch_one("""
                SELECT TOP 1 pk_emaplid
                FROM Acct_DDO_IncomeLedgerMapping_Mst
                WHERE fk_ddoid = ? AND fk_feeid = ? AND Fk_FundId = ? AND Fk_anc = ?
                ORDER BY pk_emaplid DESC
            """, [did, fid, fund, anc])
        if not map_row:
            return []
        return DB.fetch_all("""
            SELECT T.Pk_ID AS trn_id, T.fk_lid AS id, ISNULL(L.LedgerName, T.fk_lid) AS name,
                   ISNULL(G.GroupName, '') AS group_name, ISNULL(T.OrderBy, 0) AS ord
            FROM Acct_DDO_IncomeLedgerMapping_Trn T
            LEFT JOIN Acct_Ledger_Master L ON T.fk_lid = L.pk_lid
            LEFT JOIN Acct_Group_Master G ON L.fk_grid = G.pk_grid
            WHERE T.fk_Emaplid = ?
            ORDER BY ISNULL(T.OrderBy, 0), T.Pk_ID
        """, [map_row['pk_emaplid']])

    @staticmethod
    def save_receipt_challan(form, user_id, fy):
        ddo_id = safe_str(form.get('ddo_id'), 25)
        fee_id = safe_int(form.get('fee_id'), 0)
        dept_id = safe_str(form.get('dept_id'), 25)
        sec_id = safe_str(form.get('section_id'), 25) or None
        fund_id = safe_str(form.get('fund_id'), 25)
        anc_id = safe_int(form.get('anc_id'), 0)
        challan_dt = safe_date_iso(form.get('challan_date')) or datetime.now().strftime('%Y-%m-%d')
        is_submit = 1 if form.get('submit_rc') else 0
        if not (ddo_id and fee_id and dept_id and fund_id and anc_id):
            return False, 'DDO, Receipt Type, Department, Fund Type, and Scheme are required.'

        ledgers = form.getlist('row_ledger_id')
        pay_modes = form.getlist('row_pay_mode')
        chq_nos = form.getlist('row_chq_no')
        rcpt_dts = form.getlist('row_rcpt_date')
        book_nos = form.getlist('row_book_no')
        rcpt_froms = form.getlist('row_rcpt_from')
        rcpt_tos = form.getlist('row_rcpt_to')
        qtys = form.getlist('row_qty')
        rates = form.getlist('row_rate')
        amts = form.getlist('row_amt')
        sgsts = form.getlist('row_sgst')
        cgsts = form.getlist('row_cgst')
        igsts = form.getlist('row_igst')
        tot_gsts = form.getlist('row_tot_gst')
        gross_amts = form.getlist('row_gross_amt')
        remarks_list = form.getlist('row_remarks')

        valid_rows = []
        for i, lid in enumerate(ledgers):
            lid_s = safe_str(lid, 25)
            amt = safe_float(amts[i] if i < len(amts) else 0, 0.0, 0.0)
            sgst = safe_float(sgsts[i] if i < len(sgsts) else 0, 0.0, 0.0)
            cgst = safe_float(cgsts[i] if i < len(cgsts) else 0, 0.0, 0.0)
            igst = safe_float(igsts[i] if i < len(igsts) else 0, 0.0, 0.0)
            tot_gst = safe_float(tot_gsts[i] if i < len(tot_gsts) else 0, 0.0, 0.0) or round(sgst + cgst + igst, 2)
            gross = safe_float(gross_amts[i] if i < len(gross_amts) else 0, 0.0, 0.0) or round(amt + tot_gst, 2)
            if not lid_s or (amt <= 0 and gross <= 0):
                continue
            valid_rows.append({
                'lid': lid_s,
                'pm': safe_int(pay_modes[i] if i < len(pay_modes) else 4, 4),
                'chq_no': safe_str(chq_nos[i] if i < len(chq_nos) else '', 30),
                'dt': safe_date_iso(rcpt_dts[i] if i < len(rcpt_dts) else '') or challan_dt,
                'book_no': safe_int(book_nos[i] if i < len(book_nos) else 0, 0) or None,
                'r_from': safe_int(rcpt_froms[i] if i < len(rcpt_froms) else 0, 0) or None,
                'r_to': safe_int(rcpt_tos[i] if i < len(rcpt_tos) else 0, 0) or None,
                'qty': safe_float(qtys[i] if i < len(qtys) else 0, 0.0, 0.0),
                'rate': safe_float(rates[i] if i < len(rates) else 0, 0.0, 0.0),
                'amt': amt,
                'sgst': sgst,
                'cgst': cgst,
                'igst': igst,
                'tot_gst': tot_gst,
                'gross': gross,
                'rem': safe_str(remarks_list[i] if i < len(remarks_list) else '', 250),
            })

        if not valid_rows:
            return False, 'Please enter Amount / Gross Amount for at least one income ledger before saving.'

        excel_no = FinancialAccountsModel.get_next_receipt_challan_no(ddo_id, fy)
        uid = safe_str(user_id, 25) or 'ES-2162'
        DB.execute("""
            INSERT INTO Acct_DDOIncomeLedgerExcel_Mst
                (ExcelNo, Remarks, fk_feeId, fk_ddoId, fk_deptid, fk_sectionid, CreatedDate, CreatedBy,
                 ExcelDate, fk_finId, Fk_FundTypeId, Fk_anc, IsSubmit, IsApproved, Is_Reject)
            VALUES (?, '', ?, ?, ?, ?, GETDATE(), ?, ?, ?, ?, ?, ?, 0, 0)
        """, [excel_no, fee_id, ddo_id, dept_id, sec_id, uid, challan_dt, (fy or {}).get('id', ''), fund_id, anc_id, is_submit])
        excel_id = DB.fetch_scalar("SELECT MAX(Pk_Id) FROM Acct_DDOIncomeLedgerExcel_Mst WHERE ExcelNo = ? AND fk_ddoId = ?", [excel_no, ddo_id])
        if not excel_id:
            return False, 'Failed to create Receipt Challan master record.'

        for row in valid_rows:
            DB.execute(
                "INSERT INTO Acct_DDOIncomeLedgerExcel_Tran (Fk_ExcelId, ReceiveBy, Fk_lid) VALUES (?, ?, ?)",
                [excel_id, row['rem'][:100], row['lid']],
            )
            trn_id = DB.fetch_scalar("SELECT MAX(Pk_Id) FROM Acct_DDOIncomeLedgerExcel_Tran WHERE Fk_ExcelId = ? AND Fk_lid = ?", [excel_id, row['lid']])
            DB.execute("""
                INSERT INTO Acct_DDOIncomeLedgerExcelChequeDetail_Tran
                    (Fk_DDOIncomeLedgerExcelLedgerId, Fk_PaymentMode, ChequeDate, ChequeNo, Amount, BankName,
                     ReceiptFrom, ReceiptTo, Quanty, Rate, Fk_lid, BookNo, Remarks, SGST, CGST, IGST, TotalGSTAmt, GrossAmt)
                VALUES (?, ?, ?, ?, ?, '', ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """, [trn_id, row['pm'], row['dt'], row['chq_no'], row['amt'],
                  row['r_from'], row['r_to'], row['qty'], row['rate'], row['lid'],
                  row['book_no'], row['rem'], row['sgst'], row['cgst'], row['igst'], row['tot_gst'], row['gross']])

        return True, f'Receipt Challan {excel_no} saved successfully ({len(valid_rows)} income row(s)).'

    @staticmethod
    def get_receipt_config_map(ddo_id, fee_id, fund_id, anc_id, dept_id=''):
        did = safe_str(ddo_id, 25)
        fid = safe_int(fee_id, 0)
        fund = safe_str(fund_id, 25)
        anc = safe_int(anc_id, 0)
        dep = safe_str(dept_id, 25)
        if not (did and fid and fund and anc):
            return {}
        row = None
        if dep:
            row = DB.fetch_one("""
                SELECT TOP 1 pk_emaplid FROM Acct_DDO_IncomeLedgerMapping_Mst
                WHERE fk_ddoid = ? AND fk_feeid = ? AND Fk_FundId = ? AND Fk_anc = ? AND Fk_deptid = ?
                ORDER BY pk_emaplid DESC
            """, [did, fid, fund, anc, dep])
        if not row:
            row = DB.fetch_one("""
                SELECT TOP 1 pk_emaplid FROM Acct_DDO_IncomeLedgerMapping_Mst
                WHERE fk_ddoid = ? AND fk_feeid = ? AND Fk_FundId = ? AND Fk_anc = ?
                  AND (Fk_deptid IS NULL OR LTRIM(RTRIM(Fk_deptid)) = '')
                ORDER BY pk_emaplid DESC
            """, [did, fid, fund, anc])
        if not row:
            return {}
        trns = DB.fetch_all("SELECT fk_lid, ISNULL(OrderBy, 0) AS ord FROM Acct_DDO_IncomeLedgerMapping_Trn WHERE fk_Emaplid = ?", [row['pk_emaplid']])
        return {str(t['fk_lid']): int(t['ord'] or 0) for t in trns}

    @staticmethod
    def save_receipt_config(form, default_ddo_id):
        ddo_id = safe_str(form.get('ddo_id'), 25) or default_ddo_id
        fee_id = safe_int(form.get('fee_id'), 0)
        fund_id = safe_str(form.get('fund_id'), 25)
        anc_id = safe_int(form.get('anc_id'), 0)
        dept_id = safe_str(form.get('dept_id'), 25) or None
        lids = [safe_str(x, 25) for x in form.getlist('ledger_ids') if safe_str(x, 25)]
        if not (ddo_id and fee_id and fund_id and anc_id):
            return False, 'DDO, Fee Type, Fund Type, and Scheme are required.'
        if not lids:
            return False, 'Please select at least one Income Ledger.'
        if dept_id:
            existing = DB.fetch_scalar("""
                SELECT TOP 1 pk_emaplid FROM Acct_DDO_IncomeLedgerMapping_Mst
                WHERE fk_ddoid = ? AND fk_feeid = ? AND Fk_FundId = ? AND Fk_anc = ? AND Fk_deptid = ?
            """, [ddo_id, fee_id, fund_id, anc_id, dept_id])
        else:
            existing = DB.fetch_scalar("""
                SELECT TOP 1 pk_emaplid FROM Acct_DDO_IncomeLedgerMapping_Mst
                WHERE fk_ddoid = ? AND fk_feeid = ? AND Fk_FundId = ? AND Fk_anc = ?
                  AND (Fk_deptid IS NULL OR LTRIM(RTRIM(Fk_deptid)) = '')
            """, [ddo_id, fee_id, fund_id, anc_id])
        if existing:
            DB.execute("DELETE FROM Acct_DDO_IncomeLedgerMapping_Trn WHERE fk_Emaplid = ?", [existing])
            map_id = existing
        else:
            DB.execute("""
                INSERT INTO Acct_DDO_IncomeLedgerMapping_Mst (fk_ddoid, fk_feeid, Fk_FundId, Fk_anc, Fk_deptid, Fk_sectionid)
                VALUES (?, ?, ?, ?, ?, NULL)
            """, [ddo_id, fee_id, fund_id, anc_id, dept_id])
            map_id = DB.fetch_scalar("SELECT MAX(pk_emaplid) FROM Acct_DDO_IncomeLedgerMapping_Mst WHERE fk_ddoid = ? AND fk_feeid = ? AND Fk_FundId = ? AND Fk_anc = ?", [ddo_id, fee_id, fund_id, anc_id])
        for lid in lids:
            ord_v = safe_int(form.get(f'ord_{lid}'), 0)
            DB.execute("INSERT INTO Acct_DDO_IncomeLedgerMapping_Trn (fk_Emaplid, fk_lid, OrderBy) VALUES (?, ?, ?)", [map_id, lid, ord_v])
        return True, f'Receipt Configuration saved successfully ({len(lids)} income ledger(s) mapped).'

    @staticmethod
    def get_approve_receipt_challans(filters=None):
        filters = filters or {}
        base_where, base_params = "WHERE ISNULL(M.Is_Reject, 0) = 0", []
        if filters.get('ddo_id'):
            base_where += " AND M.fk_ddoId = ?"
            base_params.append(filters['ddo_id'])
        if filters.get('dept_id'):
            base_where += " AND M.fk_deptid = ?"
            base_params.append(filters['dept_id'])
        if filters.get('section_id'):
            base_where += " AND M.fk_sectionid = ?"
            base_params.append(filters['section_id'])
        if filters.get('fee_id'):
            base_where += " AND M.fk_feeId = ?"
            base_params.append(safe_int(filters['fee_id'], 0))
        if filters.get('q'):
            base_where += " AND M.ExcelNo LIKE ?"
            base_params.append(f"%{filters['q']}%")
        fdt = safe_date_iso(filters.get('from_date'))
        tdt = safe_date_iso(filters.get('to_date'))
        if fdt:
            base_where += " AND M.ExcelDate >= ?"
            base_params.append(fdt)
        if tdt:
            base_where += " AND M.ExcelDate <= ?"
            base_params.append(tdt)
        sel = """
            SELECT TOP 100 M.Pk_Id AS id, ISNULL(M.ExcelNo, CAST(M.Pk_Id AS VARCHAR(20))) AS challan_no,
                   CONVERT(VARCHAR(10), M.ExcelDate, 103) AS challan_date,
                   ISNULL(D.Description, M.fk_ddoId) AS ddo_name,
                   ISNULL(DP.description, '') AS dept_name,
                   ISNULL(FT.FeeType, '-') AS fee_type,
                   ISNULL(F.fundtype, '') AS fund_type,
                   ISNULL(H.Headcode, '') + ' ' + ISNULL(H.HeadDescription, '') AS scheme_name,
                   ISNULL((SELECT SUM(ISNULL(C.GrossAmt, ISNULL(C.Amount, 0))) FROM Acct_DDOIncomeLedgerExcel_Tran T
                           INNER JOIN Acct_DDOIncomeLedgerExcelChequeDetail_Tran C ON C.Fk_DDOIncomeLedgerExcelLedgerId = T.Pk_Id
                           WHERE T.Fk_ExcelId = M.Pk_Id), 0) AS total_amt,
                   ISNULL(M.IsApproved, 0) AS is_approved, ISNULL(M.fk_voucherid, '') AS voucher_id
            FROM Acct_DDOIncomeLedgerExcel_Mst M
            LEFT JOIN DDO_Mst D ON M.fk_ddoId = D.pk_ddoid
            LEFT JOIN Department_Mst DP ON M.fk_deptid = DP.pk_deptid
            LEFT JOIN Acct_FeeType_Mst FT ON M.fk_feeId = FT.Pk_FeeId
            LEFT JOIN fundtype_master F ON M.Fk_FundTypeId = F.pk_fundid
            LEFT JOIN Acct_HeadCode H ON M.Fk_anc = H.pk_anc
        """
        unapp = DB.fetch_all(f"{sel} {base_where} AND ISNULL(M.IsSubmit, 0) = 1 AND ISNULL(M.IsApproved, 0) = 0 ORDER BY M.Pk_Id DESC", list(base_params))
        app_rows = DB.fetch_all(f"{sel} {base_where} AND ISNULL(M.IsApproved, 0) = 1 ORDER BY M.Pk_Id DESC", list(base_params))
        return unapp, app_rows

    @staticmethod
    def get_fixed_asset_masters():
        return DB.fetch_all("SELECT pk_asstid AS id, Description AS name FROM Acct_Fixed_Asset_Mst ORDER BY pk_asstid")

    @staticmethod
    def get_current_asset_masters():
        return DB.fetch_all("SELECT pk_casstid AS id, Description AS name, ISNULL(Type, 'L') AS cat FROM Acct_Current_Asset_Mst ORDER BY pk_casstid")

    @staticmethod
    def save_fixed_asset_entry(form, loc_id=''):
        fin_id = safe_str(form.get('fin_id'), 20)
        ddo_id = safe_str(form.get('ddo_id'), 20)
        dept_id = safe_str(form.get('dept_id'), 25)
        lid = safe_str(loc_id, 20)
        if not (fin_id and ddo_id and dept_id):
            return False, 'Financial Year, DDO, and Department are required.'
        existing = DB.fetch_scalar(
            "SELECT TOP 1 pk_FAentryid FROM Acct_FixedAsset_Entry_Mst WHERE fk_finid = ? AND fk_locid = ? AND fk_ddoid = ? AND fk_deptid = ?",
            [fin_id, lid, ddo_id, dept_id],
        )
        if existing:
            DB.execute("DELETE FROM Acct_FixedAsset_Entry_Trn WHERE fk_FAentryid = ?", [existing])
            entry_id = existing
        else:
            DB.execute(
                "INSERT INTO Acct_FixedAsset_Entry_Mst (fk_locid, fk_deptid, fk_finid, fk_ddoid) VALUES (?, ?, ?, ?)",
                [lid, dept_id, fin_id, ddo_id],
            )
            entry_id = DB.fetch_scalar("SELECT MAX(pk_FAentryid) FROM Acct_FixedAsset_Entry_Mst WHERE fk_finid = ? AND fk_ddoid = ? AND fk_deptid = ?", [fin_id, ddo_id, dept_id])
        saved_cnt = 0
        for a in FinancialAccountsModel.get_fixed_asset_masters():
            aid = a['id']
            add_v = safe_float(form.get(f'fa_add_{aid}'), 0.0, 0.0)
            ded_v = safe_float(form.get(f'fa_ded_{aid}'), 0.0, 0.0)
            dep_v = safe_float(form.get(f'fa_dep_{aid}'), 0.0, 0.0)
            DB.execute(
                "INSERT INTO Acct_FixedAsset_Entry_Trn (fk_FAentryid, fk_asstid, addition, deduction, rate) VALUES (?, ?, ?, ?, ?)",
                [entry_id, aid, add_v, ded_v, dep_v],
            )
            if add_v > 0 or ded_v > 0 or dep_v > 0:
                saved_cnt += 1
        return True, f'Fixed Asset Entry saved successfully ({saved_cnt} non-zero asset row(s)).'

    @staticmethod
    def get_next_voucher_no(vtid, fin_id, loc_id='', ddo_id=''):
        def _load_next_vno():
            prefix_map = {1: 'BR', 2: 'BP', 3: 'CV', 4: 'JV'}
            vcode = prefix_map.get(safe_int(vtid, 0), 'VC')
            alias = ''
            if loc_id:
                alias = (DB.fetch_scalar("SELECT locationAlias FROM Location_Mst WHERE pk_locid = ?", [loc_id]) or '').strip()
            if not alias and ddo_id:
                alias = (DB.fetch_scalar("SELECT ddoAlias FROM DDO_Mst WHERE pk_ddoid = ?", [ddo_id]) or '').strip()
            if not alias and loc_id:
                did, _ = FinancialAccountsModel.get_default_ddo_for_location(loc_id)
                alias = (DB.fetch_scalar("SELECT ddoAlias FROM DDO_Mst WHERE pk_ddoid = ?", [did]) or '').strip()
            alias = alias or 'CO'
            where, params = "WHERE fk_vtid = ? AND fk_finid = ?", [vtid, fin_id]
            if loc_id:
                where += " AND fk_locid = ?"
                params.append(loc_id)
            max_no = DB.fetch_scalar(f"""
                SELECT ISNULL(MAX(TRY_CAST(SUBSTRING(voucherNo, CHARINDEX('-', voucherNo) + 1, 20) AS INT)), 0)
                FROM Acct_Voucher_Master {where} AND CHARINDEX('-', ISNULL(voucherNo, '')) > 0
            """, params)
            cnt = int(max_no or 0) + 1 if max_no else int(DB.fetch_scalar(f"SELECT COUNT(*) + 1 FROM Acct_Voucher_Master {where}", params) or 1)
            return f"{alias}/{vcode}-{cnt}"[:15]
        return cached_call(data_cache, ('fa_next_vno', safe_int(vtid, 0), str(fin_id or ''), str(loc_id or ''), str(ddo_id or '')), 60, _load_next_vno)

    @staticmethod
    def get_groups():
        return cached_call(
            data_cache, ('fa_groups',), 300,
            lambda: DB.fetch_all("""
                SELECT G.pk_grid AS id, G.GroupName AS name, ISNULL(P.GroupName, '-') AS parent_name,
                       ISNULL(G.GroupNature, '') AS nature, ISNULL(G.GroupType, '') AS group_type,
                       ISNULL(G.GroupAlias, '') AS alias, ISNULL(G.IsSchemeDependent, 0) AS is_scheme_dep,
                       G.fk_Parentgrid
                FROM Acct_Group_Master G
                LEFT JOIN Acct_Group_Master P ON G.fk_Parentgrid = P.pk_grid
                ORDER BY G.GroupName
            """),
        )

    @staticmethod
    def get_ledgers(group_id=None, group_type=None, limit=800):
        gid = safe_int(group_id, 0) if group_id else 0
        gt = safe_str(group_type, 5) if group_type else ''
        lim = int(limit)
        def _load():
            where, params = "WHERE 1=1", []
            if gid:
                where += " AND L.fk_grid = ?"
                params.append(gid)
            if gt:
                where += " AND LTRIM(RTRIM(ISNULL(G.GroupType, ''))) = ?"
                params.append(gt)
            return DB.fetch_all(f"""
                SELECT TOP {lim} L.pk_lid AS id, L.LedgerName AS name,
                       ISNULL(L.DisplayLedgerName, L.LedgerName) AS display_name,
                       ISNULL(G.GroupName, '') AS group_name, ISNULL(G.GroupNature, '') AS nature,
                       ISNULL(G.GroupType, '') AS group_type, L.fk_grid
                FROM Acct_Ledger_Master L
                LEFT JOIN Acct_Group_Master G ON L.fk_grid = G.pk_grid
                {where} ORDER BY L.LedgerName
            """, params)
        return cached_call(data_cache, ('fa_ledgers', gid, gt, lim), 300, _load)

    @staticmethod
    def get_soes():
        return cached_call(
            data_cache, ('fa_soes',), 300,
            lambda: DB.fetch_all("SELECT Pk_BudgetHeadId AS id, LTRIM(RTRIM(Description)) AS name FROM BMS_BudgetHead_Mst WHERE ISNULL(LTRIM(RTRIM(Description)), '') <> '' ORDER BY Description ASC"),
        )

    @staticmethod
    def get_bill_types():
        return cached_call(
            data_cache, ('fa_bill_types',), 300,
            lambda: DB.fetch_all("SELECT pk_billTypeId AS id, Billtype AS name FROM Acct_BillType_Mst WHERE ISNULL(Active, 1) = 1 ORDER BY Billtype"),
        )

    @staticmethod
    def get_fee_types():
        return cached_call(
            data_cache, ('fa_fee_types',), 300,
            lambda: DB.fetch_all("SELECT Pk_FeeId AS id, FeeType AS name, ISNULL(Remarks, '') AS remarks, ISNULL(IsForCashReceipt, 0) AS is_cash FROM Acct_FeeType_Mst ORDER BY Pk_FeeId ASC"),
        )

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
        return cached_call(
            data_cache, ('fa_schedules',), 300,
            lambda: DB.fetch_all("""
                SELECT S.pk_sc AS id, ISNULL(S.Code, CAST(S.pk_sc AS VARCHAR(10))) AS code,
                       S.schedulename AS name, ISNULL(S.scheduledescription, '') AS description,
                       ISNULL(G.GroupName, '-') AS group_name, S.fk_grid
                FROM Acct_Schedule_Mst S
                LEFT JOIN Acct_Group_Master G ON S.fk_grid = G.pk_grid
                ORDER BY ISNULL(G.GroupName, 'ZZZ') ASC, S.pk_sc ASC
            """),
        )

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
            ORDER BY C.Description ASC, C.Pk_LedgerCodeID ASC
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
            ORDER BY G.GroupName ASC, L.pk_lid ASC
            OFFSET {offset} ROWS FETCH NEXT {per_page} ROWS ONLY
        """, params)
        return rows, int(total)

    @staticmethod
    def get_salary_payment_mapping(loc_id=''):
        """Return the 9 live Salary Payment Mapping rows from Acct_Salary_Head_Define for Salary/Salary Arrear Configuration."""
        row = None
        if loc_id:
            row = DB.fetch_one("SELECT TOP 1 * FROM Acct_Salary_Head_Define WHERE fk_locid = ?", [safe_str(loc_id, 20)])
        if not row:
            row = DB.fetch_one("SELECT TOP 1 * FROM Acct_Salary_Head_Define ORDER BY pk_saldef ASC")
        fields = [
            ('Pay', 'SALARY'),
            ('DA', 'DA'),
            ('GPF/NPS/CPF', 'BONUS'),
            ('Transfer Salary To Bank', 'BANK'),
            ('Pay Salary through Cheque', 'CHEQUE'),
            ('Pay Salary through Cash', 'CASH'),
            ('Net Payable', 'Net_Payable'),
            ('IT', 'IT'),
            ('Edu. Sur Charge', 'PT'),
        ]
        lids = list({row.get(col) for _, col in fields if row and row.get(col)})
        lmap = {}
        if lids:
            ph = ','.join(['?'] * len(lids))
            for r in DB.fetch_all(f"""
                SELECT L.pk_lid, L.LedgerName, ISNULL(G.GroupName, '') AS GroupName
                FROM Acct_Ledger_Master L
                LEFT JOIN Acct_Group_Master G ON L.fk_grid = G.pk_grid
                WHERE L.pk_lid IN ({ph})
            """, lids):
                lmap[r['pk_lid']] = f"{r['LedgerName']} (Under Group : {r['GroupName']})"
        return [{'label': lbl, 'col': col, 'ledger_id': (row.get(col) if row else '') or '', 'display': lmap.get(row.get(col) if row else '', '-')} for lbl, col in fields]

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
    def get_opening_balances(page=1, per_page=15, fin_id='', group_id='', q='', loc_id='', fund_id='', anc_id=''):
        offset = max(0, (page - 1) * per_page)
        where, params = "WHERE 1=1", []
        if loc_id:
            where += " AND O.fk_locid = ?"
            params.append(loc_id)
        if fin_id:
            where += " AND O.fk_finid = ?"
            params.append(fin_id)
        if fund_id:
            where += " AND H.fk_fundid = ?"
            params.append(fund_id)
        if anc_id:
            where += " AND O.fk_anc = ?"
            params.append(safe_int(anc_id, 0))
        if group_id:
            where += " AND L.fk_grid = ?"
            params.append(safe_int(group_id, 0))
        if q:
            where += " AND L.LedgerName LIKE ?"
            params.append(f"%{q}%")
        total = DB.fetch_scalar(f"SELECT COUNT(*) FROM Acct_Opening_balance O LEFT JOIN Acct_Ledger_Master L ON O.fk_lid = L.pk_lid LEFT JOIN Acct_HeadCode H ON O.fk_anc = H.pk_anc {where}", params) or 0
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
        loc_val = safe_str(loc_id, 15) or 'VC-52'
        if not (lid and fin_id):
            return False, 'Ledger and Financial Year are required.'
        exists = DB.fetch_scalar("SELECT COUNT(*) FROM Acct_Opening_balance WHERE fk_lid = ? AND fk_finid = ? AND fk_locid = ? AND ISNULL(fk_anc, 0) = ?", [lid, fin_id, loc_val, anc_id])
        if exists:
            DB.execute("UPDATE Acct_Opening_balance SET opbaldr=?, opbalcr=?, CurrentBalance=? WHERE fk_lid=? AND fk_finid=? AND fk_locid=? AND ISNULL(fk_anc, 0)=?",
                       [dr, cr, dr - cr, lid, fin_id, loc_val, anc_id])
            return True, 'Opening balance updated successfully.'
        DB.execute("INSERT INTO Acct_Opening_balance (fk_lid, fk_finid, fk_anc, opbaldr, opbalcr, CurrentBalance, fk_locid) VALUES (?, ?, ?, ?, ?, ?, ?)",
                   [lid, fin_id, anc_id, dr, cr, dr - cr, loc_val])
        return True, 'Opening balance saved successfully.'

    @staticmethod
    def get_narrations(vtid='', loc_id=''):
        where, params = "WHERE 1=1", []
        if loc_id:
            where += " AND (N.fk_locid = ? OR N.fk_locid IS NULL OR LTRIM(RTRIM(N.fk_locid)) = '')"
            params.append(loc_id)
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
    def get_vouchers(filters, vtid=None, page=1, per_page=15, sort_dir='DESC'):
        offset = max(0, (page - 1) * per_page)
        direction = 'ASC' if str(sort_dir).upper() == 'ASC' else 'DESC'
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
        if filters.get('loc_id'):
            where += " AND V.fk_locid = ?"
            params.append(filters['loc_id'])
        if filters.get('ddo_id'):
            where += " AND V.fk_ddoid = ?"
            params.append(filters['ddo_id'])
        if filters.get('fund_id'):
            where += " AND V.fk_fundid = ?"
            params.append(filters['fund_id'])
        if filters.get('anc_id'):
            where += " AND V.fk_anc = ?"
            params.append(safe_int(filters['anc_id'], 0))
        if filters.get('inst_no'):
            where += " AND EXISTS (SELECT 1 FROM Acct_Voucher_PaymentDetail P WHERE P.fk_voucherid = V.pk_voucherid AND P.Instno LIKE ?)"
            params.append(f"%{filters['inst_no']}%")
        if filters.get('voucher_no'):
            where += " AND (V.voucherNo LIKE ? OR V.manualvno LIKE ?)"
            params.extend([f"%{filters['voucher_no']}%", f"%{filters['voucher_no']}%"])
        if filters.get('manual_vno'):
            mv = f"%{filters['manual_vno']}%"
            where += """ AND (V.manualvno LIKE ? OR EXISTS (
                SELECT 1 FROM Acct_Voucher_BillDetail VB
                INNER JOIN Acct_Comp_Voucher_Mst CV ON CV.fk_billid = VB.fk_billid
                LEFT JOIN Acct_VoucherCode_Mst VC ON CV.Cvouchercode = VC.pk_vrcodeid
                WHERE VB.fk_voucherid = V.pk_voucherid
                  AND (LTRIM(RTRIM(ISNULL(CV.Cvoucherno, ''))) + ' ' + LTRIM(RTRIM(ISNULL(VC.description, '')))) LIKE ?
            ))"""
            params.extend([mv, mv])
        if filters.get('amount'):
            amt_v = safe_float(filters['amount'], -1.0)
            if amt_v >= 0:
                where += " AND ABS(ISNULL(V.VoucherTotal, 0) - ?) < 0.01"
                params.append(amt_v)
        # Live "Show Search By Bill" criteria on Voucher Approval (Acct_VoucherPosting.aspx)
        if filters.get('bill_no') or filters.get('manual_bill_no') or filters.get('bill_gross') or filters.get('bill_net') or filters.get('warrant_no'):
            bw, bp = "VB.fk_voucherid = V.pk_voucherid", []
            if filters.get('bill_no'):
                bw += " AND B.AutogenerateBillNo LIKE ?"; bp.append(f"%{filters['bill_no']}%")
            if filters.get('manual_bill_no'):
                bw += " AND B.ManualBillNo LIKE ?"; bp.append(f"%{filters['manual_bill_no']}%")
            if filters.get('warrant_no'):
                bw += " AND B.scroll_no LIKE ?"; bp.append(f"%{filters['warrant_no']}%")
            if filters.get('bill_gross'):
                bg = safe_float(filters['bill_gross'], -1.0)
                if bg >= 0:
                    bw += " AND ABS(ISNULL(B.GrossBillAmount, B.BillAmount) - ?) < 0.01"; bp.append(bg)
            if filters.get('bill_net'):
                bn = safe_float(filters['bill_net'], -1.0)
                if bn >= 0:
                    bw += " AND ABS(ISNULL(B.BillAmount, 0) - ?) < 0.01"; bp.append(bn)
            where += f" AND EXISTS (SELECT 1 FROM Acct_Voucher_BillDetail VB INNER JOIN Acct_Bill_Master B ON VB.fk_billid = B.Pk_BillId WHERE {bw})"
            params.extend(bp)
        if filters.get('from_receipt_challan'):
            where += " AND EXISTS (SELECT 1 FROM Acct_DDOIncomeLedgerExcel_Mst M WHERE M.fk_voucherid = V.pk_voucherid)"
            where += " AND ISNULL(V.IsCancel, 0) = 0"
        if filters.get('from_date'):
            fd = safe_date_iso(filters['from_date'])
            if fd:
                where += " AND V.voucherDate >= CAST(? AS DATE)"
                params.append(fd)
        if filters.get('to_date'):
            td = safe_date_iso(filters['to_date'])
            if td:
                where += " AND V.voucherDate < DATEADD(day, 1, CAST(? AS DATE))"
                params.append(td)
        if filters.get('status') == 'P':
            where += " AND ISNULL(V.Approved, 0) = 0 AND ISNULL(V.IsCancel, 0) = 0"
        elif filters.get('status') == 'A':
            where += " AND ISNULL(V.Approved, 0) = 1 AND ISNULL(V.IsCancel, 0) = 0"
        elif filters.get('status') == 'CANCELLABLE':
            # Live Voucher Cancellation lists unapproved, non-cancelled non-JV vouchers (Payment/Receipt/Contra)
            where += " AND ISNULL(V.Approved, 0) = 0 AND ISNULL(V.IsCancel, 0) = 0 AND V.fk_vtid <> 4"
        elif filters.get('status') == 'C':
            where += " AND ISNULL(V.IsCancel, 0) = 1"

        total = DB.fetch_scalar(f"SELECT COUNT(*) FROM Acct_Voucher_Master V {where}", params) or 0
        rows = DB.fetch_all(f"""
            SELECT V.pk_voucherid AS id, ISNULL(V.voucherNo, V.pk_voucherid) AS voucher_no,
                   LTRIM(RTRIM(ISNULL(V.manualvno, ''))) AS manual_vno,
                   CONVERT(VARCHAR(10), V.voucherDate, 103) AS voucher_date,
                   ISNULL(VT.VoucherName, '') AS voucher_type,
                   ISNULL(D.Description, V.fk_ddoid) AS ddo_name,
                   ISNULL(F.fundtype, '') AS fund_type,
                   ISNULL(H.Headcode, '') AS scheme_code,
                   ISNULL(H.Headcode, '') + CASE WHEN ISNULL(H.HeadDescription, '') <> '' THEN ' - ' + H.HeadDescription ELSE '' END AS scheme_name,
                   ISNULL(V.VoucherTotal, 0) AS amount,
                   ISNULL(V.Narration, '') AS narration,
                   ISNULL(PD.Instno, '') AS inst_no,
                   ISNULL(V.Approved, 0) AS is_approved,
                   ISNULL(V.IsCancel, 0) AS is_cancel,
                   ISNULL(V.CancelReason, '') AS cancel_reason
            FROM Acct_Voucher_Master V
            LEFT JOIN Acct_VoucherType_Master VT ON V.fk_vtid = VT.pk_vtid
            LEFT JOIN DDO_Mst D ON V.fk_ddoid = D.pk_ddoid
            LEFT JOIN fundtype_master F ON V.fk_fundid = F.pk_fundid
            LEFT JOIN Acct_HeadCode H ON V.fk_anc = H.pk_anc
            OUTER APPLY (
                SELECT TOP 1 LTRIM(RTRIM(ISNULL(P.Instno, ''))) AS Instno
                FROM Acct_Voucher_PaymentDetail P
                WHERE P.fk_voucherid = V.pk_voucherid
                ORDER BY P.Pk_PDID ASC
            ) PD
            {where}
            ORDER BY V.voucherDate {direction},
                     TRY_CAST(SUBSTRING(V.voucherNo, CHARINDEX('-', V.voucherNo) + 1, 20) AS INT) {direction},
                     V.pk_voucherid {direction}
            OFFSET {offset} ROWS FETCH NEXT {per_page} ROWS ONLY
        """, params)
        # Populate live Manual Voucher No. ("984 A, 985 A" / "1 PA") from Acct_Comp_Voucher_Mst for rows where V.manualvno is blank
        blank_ids = [r['id'] for r in rows if not r.get('manual_vno')]
        if blank_ids:
            ph = ','.join(['?'] * len(blank_ids))
            mv_rows = DB.fetch_all(f"""
                SELECT VB.fk_voucherid AS vid,
                       LTRIM(RTRIM(ISNULL(CV.Cvoucherno, ''))) AS cno,
                       LTRIM(RTRIM(ISNULL(VC.description, ''))) AS vcd
                FROM Acct_Voucher_BillDetail VB
                INNER JOIN Acct_Comp_Voucher_Mst CV ON CV.fk_billid = VB.fk_billid
                LEFT JOIN Acct_VoucherCode_Mst VC ON CV.Cvouchercode = VC.pk_vrcodeid
                WHERE VB.fk_voucherid IN ({ph})
                ORDER BY VB.pk_BDtlId ASC
            """, blank_ids)
            mv_map = {}
            for mvr in mv_rows:
                lbl = f"{mvr['cno']} {mvr['vcd']}".strip() if mvr['cno'] else ''
                if lbl:
                    lst = mv_map.setdefault(mvr['vid'], [])
                    if lbl not in lst:
                        lst.append(lbl)
            for r in rows:
                if not r.get('manual_vno') and r['id'] in mv_map:
                    r['manual_vno'] = ', '.join(mv_map[r['id']])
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
        client = DB.fetch_one("SELECT TOP 1 compname, email FROM Common_Client_Details ORDER BY pk_clientid ASC") or {}
        mst['client_name'] = (client.get('compname') or 'CHAUDHARY CHARAN SINGH HARYANA AGRICULTURAL UNIVERSITY, HISAR').strip()
        mst['client_email'] = (client.get('email') or 'deancdstmty@hau.ac.in').strip()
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
            ORDER BY P.Pk_PDID ASC
        """, [vid])
        bills = DB.fetch_all("""
            SELECT B.Pk_BillId AS bill_id,
                   ISNULL(D.Description, B.Fk_ddoId) AS department,
                   ISNULL(B.AutogenerateBillNo, ISNULL(B.ManualBillNo, '')) AS bill_no,
                   CONVERT(VARCHAR(10), B.BillDate, 103) AS bill_date,
                   ISNULL(BT.Billtype, '') AS bill_type,
                   ISNULL(SH.Description, '') AS ded_head_name,
                   LTRIM(RTRIM(ISNULL(B.ManualVoucherNo, ''))) AS bill_manual_vno,
                   LTRIM(RTRIM(ISNULL(CV.Cvoucherno, ''))) AS comp_vno,
                   LTRIM(RTRIM(ISNULL(VC.description, ''))) AS comp_vcode,
                   ISNULL(B.scroll_no, '') AS scroll_no,
                   ISNULL(B.CPF_Amt, 0) + ISNULL(B.GPF_Amt, 0) AS cgn_contrib,
                   ISNULL(B.NPS_Amt, 0) AS cgn_pension,
                   ISNULL(B.BillAmount, 0) AS amount
            FROM Acct_Voucher_BillDetail VB
            INNER JOIN Acct_Bill_Master B ON VB.fk_billid = B.Pk_BillId
            LEFT JOIN Acct_BillType_Mst BT ON B.Fk_BillTypeId = BT.pk_billTypeId
            LEFT JOIN SAL_Head_Mst SH ON B.Fk_DeductionHeadId = SH.pk_headid
            LEFT JOIN DDO_Mst D ON B.Fk_ddoId = D.pk_ddoid
            OUTER APPLY (
                SELECT TOP 1 C.Cvoucherno, C.Cvouchercode
                FROM Acct_Comp_Voucher_Mst C
                WHERE C.fk_billid = B.Pk_BillId
                ORDER BY C.pk_vnoid DESC
            ) CV
            LEFT JOIN Acct_VoucherCode_Mst VC ON CV.Cvouchercode = VC.pk_vrcodeid
            WHERE VB.fk_voucherid = ?
            ORDER BY VB.pk_BDtlId ASC
        """, [vid])
        manual_vnos = []
        for b in bills:
            # Format Voucher No. as "42 PA" / "983 A" (Cvoucherno + VoucherCode description)
            comp_no = (b.get('comp_vno') or '').strip()
            comp_cd = (b.get('comp_vcode') or '').strip()
            bvno = (f"{comp_no} {comp_cd}".strip() if comp_no else '') or (b.get('bill_manual_vno') or '').strip()
            b['bill_voucher_no'] = bvno
            if bvno and bvno not in manual_vnos:
                manual_vnos.append(bvno)
            # Format Deduction sub-type e.g. "Deduction (INCOME TAX)"
            bt = (b.get('bill_type') or '').strip()
            if bt.lower() == 'deduction':
                ded_lbl = (b.get('ded_head_name') or '').strip()
                if not ded_lbl:
                    bno_str = (b.get('bill_no') or '').strip()
                    if '-' in bno_str:
                        tail = bno_str.rsplit('-', 1)[-1].strip()
                        if tail and not tail.isdigit():
                            ded_lbl = tail
                if ded_lbl:
                    b['bill_type'] = f"{bt} ({ded_lbl})"
        if not (mst.get('manualvno') or '').strip() and manual_vnos:
            mst['manualvno'] = ', '.join(manual_vnos)
        return {'mst': mst, 'lines': lines, 'payments': payments, 'bills': bills}

    @staticmethod
    def save_voucher(data, vtid, user_id, loc_id=''):
        fin_id = safe_str(data.get('fin_id'), 20)
        ddo_id = safe_str(data.get('ddo_id'), 20) or None
        if not ddo_id and loc_id:
            ddo_id, _ = FinancialAccountsModel.get_default_ddo_for_location(loc_id)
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
        vid = f"{prefix}-{datetime.now().strftime('%y%m%d%H%M%S')}"[:15]
        vno = FinancialAccountsModel.get_next_voucher_no(vtid, fin_id, loc_id=loc_id, ddo_id=ddo_id)
        uid = safe_str(user_id, 15) or 'ES-2162'
        eff_loc = safe_str(loc_id, 15) or 'VC-52'
        DB.execute("""
            INSERT INTO Acct_Voucher_Master
                (pk_voucherid, voucherNo, manualvno, voucherDate, fk_locid, fk_fundid, fk_ddoid, fk_vtid,
                 VoucherTotal, Narration, fk_finid, fk_anc, voucherentrydate, fk_InsUserId, Approved, IsCancel, fk_sectorid)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, GETDATE(), ?, 0, 0, ?)
        """, [vid, vno, manual_no or vno, vdate, eff_loc, fund_id, ddo_id, vtid, amt, narration, fin_id, anc_id, uid, sec_id])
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
    def get_fixed_assets(fin_id='', loc_id=''):
        where, params = "WHERE 1=1", []
        if fin_id:
            where += " AND M.fk_finid = ?"
            params.append(fin_id)
        if loc_id:
            default_ddo_id, _ = FinancialAccountsModel.get_default_ddo_for_location(loc_id)
            if default_ddo_id != 'VC-37':
                where += " AND M.fk_locid = ?"
                params.append(loc_id)
        return DB.fetch_all(f"""
            SELECT T.pk_fatrnid AS id,
                   ISNULL(CAST(YEAR(FY.date1) AS VARCHAR(4)) + '-' + CAST(YEAR(FY.date2) AS VARCHAR(4)), M.fk_finid) AS fin_year,
                   ISNULL(L.locname, ISNULL(M.fk_locid, '')) AS loc_name,
                   ISNULL(D.Description, M.fk_ddoid) AS ddo_name,
                   ISNULL(DP.description, '') AS dept_name,
                   ISNULL(A.Description, '') AS asset_name,
                   ISNULL(T.addition, 0) AS addition, ISNULL(T.deduction, 0) AS deduction, ISNULL(T.rate, 0) AS dep_rate
            FROM Acct_FixedAsset_Entry_Trn T
            INNER JOIN Acct_FixedAsset_Entry_Mst M ON T.fk_FAentryid = M.pk_FAentryid
            LEFT JOIN Acct_Fixed_Asset_Mst A ON T.fk_asstid = A.pk_asstid
            LEFT JOIN Location_Mst L ON M.fk_locid = L.pk_locid
            LEFT JOIN DDO_Mst D ON M.fk_ddoid = D.pk_ddoid
            LEFT JOIN Department_Mst DP ON M.fk_deptid = DP.pk_deptid
            LEFT JOIN SAL_Financial_Year FY ON M.fk_finid = FY.pk_finid
            {where} ORDER BY T.pk_fatrnid DESC
        """, params)

    # ------------------------------------------------------------------
    # BANK RECONCILIATION, CHEQUE PRINTING & RTGS PAYMENTS
    # ------------------------------------------------------------------
    @staticmethod
    def get_bank_reconcile_masters(bank_id='', loc_id=''):
        """Return master rows from Acct_BankReconcileMst for Bank Reconciliation Entry (matches live 1-row grid)."""
        where, params = "WHERE 1=1", []
        if bank_id:
            where += " AND CAST(M.fk_BankId AS VARCHAR(20)) = ?"
            params.append(str(bank_id))
        return DB.fetch_all(f"""
            SELECT M.Pk_Id AS id,
                   CONVERT(VARCHAR(10), M.EntryDate, 103) AS entry_date,
                   ISNULL(L.LedgerName, CAST(M.fk_BankId AS VARCHAR(30))) AS bank_name,
                   ISNULL(M.StatementNo, '') AS stmt_no,
                   CAST(M.fk_BankId AS VARCHAR(20)) AS bank_id
            FROM Acct_BankReconcileMst M
            LEFT JOIN Acct_Ledger_Master L ON CAST(M.fk_BankId AS VARCHAR(20)) = L.pk_lid
            {where}
            ORDER BY M.Pk_Id DESC
        """, params)

    @staticmethod
    def get_bank_reconciliation(bank_id='', month='', loc_id=''):
        where, params = "WHERE 1=1", []
        if bank_id:
            where += " AND CAST(M.fk_BankId AS VARCHAR(20)) = ?"
            params.append(str(bank_id))
        if month:
            m_map = {
                'JANUARY': 1, 'FEBRUARY': 2, 'MARCH': 3, 'APRIL': 4, 'MAY': 5, 'JUNE': 6,
                'JULY': 7, 'AUGUST': 8, 'SEPTEMBER': 9, 'OCTOBER': 10, 'NOVEMBER': 11, 'DECEMBER': 12,
            }
            m_num = m_map.get(str(month).strip().upper(), safe_int(month, 0))
            if m_num:
                where += " AND (MONTH(T.EntryDate) = ? OR M.MonthID = ?)"
                params.extend([m_num, m_num])
        if loc_id:
            default_ddo_id, _ = FinancialAccountsModel.get_default_ddo_for_location(loc_id)
            if default_ddo_id != 'VC-37':
                where += " AND (T.Fk_VoucherID IS NULL OR EXISTS (SELECT 1 FROM Acct_Voucher_Master V WHERE V.pk_voucherid = T.Fk_VoucherID AND V.fk_locid = ?))"
                params.append(loc_id)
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
    def get_cheques_and_payments(mode='cheque', filters=None, page=1, per_page=15, loc_id=''):
        filters = filters or {}
        offset = max(0, (page - 1) * per_page)
        if mode == 'cheque':
            where, params = "WHERE 1=1", []
            if filters.get('bank_id'):
                where += " AND T.fk_ledgerid = ?"
                params.append(filters['bank_id'])
            if filters.get('q'):
                where += " AND (T.chqno LIKE ? OR T.infavourof LIKE ? OR T.remarks LIKE ?)"
                params.extend([f"%{filters['q']}%", f"%{filters['q']}%", f"%{filters['q']}%"])
            if filters.get('amount'):
                av = safe_float(filters['amount'], -1.0)
                if av >= 0:
                    where += " AND ABS(ISNULL(T.amount, 0) - ?) < 0.01"
                    params.append(av)
            fdt = safe_date_iso(filters.get('from_date'))
            tdt = safe_date_iso(filters.get('to_date'))
            if fdt:
                where += " AND T.chqdate >= ?"
                params.append(fdt)
            if tdt:
                where += " AND T.chqdate <= ?"
                params.append(tdt)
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

        # RTGS / Payment Details (location-scoped via Acct_Voucher_Master)
        where, params = "WHERE 1=1", []
        if mode == 'rtgs':
            where += " AND (ISNULL(P.IsRTGS, 0) = 1 OR P.fk_paymentmode IN (3, 6))"
        if loc_id:
            where += " AND V.fk_locid = ?"
            params.append(loc_id)
        if filters.get('q'):
            where += " AND (P.Instno LIKE ? OR P.Infavourof LIKE ? OR P.AccountNo LIKE ? OR V.voucherNo LIKE ?)"
            params.extend([f"%{filters['q']}%", f"%{filters['q']}%", f"%{filters['q']}%", f"%{filters['q']}%"])
        total = DB.fetch_scalar(f"SELECT COUNT(*) FROM Acct_Voucher_PaymentDetail P LEFT JOIN Acct_Voucher_Master V ON P.fk_voucherid = V.pk_voucherid {where}", params) or 0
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
    def get_bill_posting_queue(mode='post', filters=None, page=1, per_page=25, loc_id=''):
        filters = filters or {}
        offset = max(0, (page - 1) * per_page)
        where, params = "WHERE ISNULL(B.IsReject, 0) = 0", []
        if mode in ('post', 'reversal'):
            # Un-Posted bills sent to Accounts (used by both Bill Posting [Un-Posted] and Bill Reversal Process)
            where += """ AND ISNULL(B.IsSenttoAcc, 0) = 1
                AND NOT EXISTS (
                    SELECT 1 FROM Acct_Voucher_BillDetail VB
                    INNER JOIN Acct_Voucher_Master V ON VB.fk_voucherid = V.pk_voucherid
                    WHERE VB.fk_billid = B.Pk_BillId AND ISNULL(V.IsCancel, 0) = 0
                )"""
        else:
            # Posted bills (linked to non-cancelled voucher)
            where += """ AND EXISTS (
                SELECT 1 FROM Acct_Voucher_BillDetail VB
                INNER JOIN Acct_Voucher_Master V ON VB.fk_voucherid = V.pk_voucherid
                WHERE VB.fk_billid = B.Pk_BillId AND ISNULL(V.IsCancel, 0) = 0
            )"""
        if filters.get('fin_id'):
            where += " AND B.Fk_FinId = ?"
            params.append(filters['fin_id'])
        if filters.get('ddo_id'):
            where += " AND B.Fk_ddoId = ?"
            params.append(filters['ddo_id'])
        elif loc_id:
            default_ddo_id, _ = FinancialAccountsModel.get_default_ddo_for_location(loc_id)
            if default_ddo_id != 'VC-37':
                where += " AND (B.fk_locid = ? OR B.Fk_ddoId = ?)"
                params.extend([loc_id, default_ddo_id])
        if filters.get('sector_id'):
            where += " AND B.Fk_SectorId = ?"
            params.append(safe_int(filters['sector_id'], 0))
        if filters.get('fund_id'):
            where += " AND B.Fk_FundId = ?"
            params.append(filters['fund_id'])
        if filters.get('anc_id'):
            where += " AND B.Fk_Anc = ?"
            params.append(safe_int(filters['anc_id'], 0))
        if filters.get('soe_id'):
            where += " AND B.Fk_BudgetHeadId = ?"
            params.append(safe_int(filters['soe_id'], 0))
        if filters.get('bill_type_id'):
            where += " AND B.Fk_BillTypeId = ?"
            params.append(safe_int(filters['bill_type_id'], 0))
        m_v = safe_int(filters.get('month'), 0)
        y_v = safe_int(filters.get('year'), 0)
        if m_v:
            if mode == 'posted':
                where += """ AND (
                    EXISTS (SELECT 1 FROM Acct_Comp_Voucher_Mst CV2 WHERE CV2.fk_billid = B.Pk_BillId AND CV2.fk_monthid = ? AND (? = 0 OR CV2.fk_yearID = ?))
                    OR (MONTH(B.BillDate) = ? AND (? = 0 OR YEAR(B.BillDate) = ?))
                )"""
                params.extend([m_v, y_v, y_v, m_v, y_v, y_v])
            else:
                where += " AND (MONTH(B.BillDate) = ? OR B.Fk_MonthId = ?)"
                params.extend([m_v, m_v])
                if y_v:
                    where += " AND (YEAR(B.BillDate) = ? OR B.Fk_YearId = ?)"
                    params.extend([y_v, y_v])
        if filters.get('bill_no'):
            where += " AND (B.AutogenerateBillNo LIKE ? OR B.ManualBillNo LIKE ?)"
            params.extend([f"%{filters['bill_no']}%", f"%{filters['bill_no']}%"])
        if filters.get('manual_bill_no'):
            where += " AND B.ManualBillNo LIKE ?"
            params.append(f"%{filters['manual_bill_no']}%")
        if filters.get('warrant_no'):
            where += " AND B.scroll_no LIKE ?"
            params.append(f"%{filters['warrant_no']}%")
        if filters.get('gross_amt'):
            ga = safe_float(filters['gross_amt'], -1.0)
            if ga >= 0:
                where += " AND ABS(ISNULL(B.GrossBillAmount, B.BillAmount) - ?) < 0.01"
                params.append(ga)
        if filters.get('net_amt'):
            na = safe_float(filters['net_amt'], -1.0)
            if na >= 0:
                where += " AND ABS(ISNULL(B.BillAmount, 0) - ?) < 0.01"
                params.append(na)
        fdt = safe_date_iso(filters.get('from_date'))
        tdt = safe_date_iso(filters.get('to_date'))
        if fdt:
            where += " AND B.BillDate >= CAST(? AS DATE)"
            params.append(fdt)
        if tdt:
            where += " AND B.BillDate <= CAST(? AS DATE)"
            params.append(tdt)

        order_sql = (
            "ORDER BY B.BillDate ASC, B.Pk_BillId ASC"
            if mode == 'reversal'
            else (
                "ORDER BY ISNULL(PV.voucherDate, B.BillDate) DESC, TRY_CAST(CV.Cvoucherno AS INT) ASC, B.Pk_BillId DESC"
                if mode == 'posted'
                else "ORDER BY B.BillDate DESC, B.Pk_BillId DESC"
            )
        )

        total = DB.fetch_scalar(f"SELECT COUNT(*) FROM Acct_Bill_Master B {where}", params) or 0
        rows = DB.fetch_all(f"""
            SELECT B.Pk_BillId AS id,
                   CONVERT(VARCHAR(10), B.BillDate, 103) AS bill_date,
                   ISNULL(B.AutogenerateBillNo, B.ManualBillNo) AS bill_no,
                   LTRIM(RTRIM(ISNULL(CV.Cvoucherno, ''))) + CASE WHEN ISNULL(VC.description, '') <> '' THEN ' ' + LTRIM(RTRIM(VC.description)) ELSE '' END AS vr_no,
                   ISNULL(BT.Billtype, '') AS bill_type,
                   ISNULL(D.Description, B.Fk_ddoId) AS ddo_name,
                   ISNULL(F.fundtype, '') AS fund_type,
                   ISNULL(H.Headcode, '') AS scheme_code,
                   ISNULL(H.Headcode, '') + CASE WHEN ISNULL(H.HeadDescription, '') <> '' THEN '/' + H.HeadDescription ELSE '' END AS scheme_disp,
                   COALESCE(NULLIF(LTRIM(RTRIM(ISNULL(B.InFavourOf, ''))), ''), NULLIF(LTRIM(RTRIM(ISNULL(FVP.party_name, ''))), ''), '') AS party_name,
                   ISNULL(B.GrossBillAmount, B.BillAmount) AS gross_amt,
                   ISNULL(B.BillAmount, 0) AS net_amt,
                   ISNULL(B.scroll_no, '') AS scroll_no,
                   ISNULL(B.Remarks, '') AS remarks,
                   LTRIM(RTRIM(ISNULL(AU.name, ''))) + CASE WHEN ISNULL(AM.LevelName, '') <> '' THEN ' (' + AM.LevelName + ')' ELSE '' END AS approved_by,
                   CONVERT(VARCHAR(10), B.AuditorApprovedTime, 103) AS auditor_date,
                   CONVERT(VARCHAR(10), PV.voucherDate, 103) AS posting_date,
                   ISNULL(PV.pk_voucherid, '') AS voucher_id,
                   ISNULL(PV.voucherNo, '-') AS voucher_no
            FROM Acct_Bill_Master B
            LEFT JOIN Acct_BillType_Mst BT ON B.Fk_BillTypeId = BT.pk_billTypeId
            LEFT JOIN DDO_Mst D ON B.Fk_ddoId = D.pk_ddoid
            LEFT JOIN fundtype_master F ON B.Fk_FundId = F.pk_fundid
            LEFT JOIN Acct_HeadCode H ON B.Fk_Anc = H.pk_anc
            LEFT JOIN UM_Users_Mst AU ON B.AuditorId = AU.pk_userId
            OUTER APPLY (
                SELECT TOP 1 CV1.Cvoucherno, CV1.Cvouchercode
                FROM Acct_Comp_Voucher_Mst CV1
                WHERE CV1.fk_billid = B.Pk_BillId
                ORDER BY CV1.pk_vnoid DESC
            ) CV
            LEFT JOIN Acct_VoucherCode_Mst VC ON CV.Cvouchercode = VC.pk_vrcodeid
            OUTER APPLY (
                SELECT TOP 1 P1.[Party Name] AS party_name
                FROM Acct_Fvc_Bill FB1
                INNER JOIN Acct_Party_Mst P1 ON FB1.fk_partyId = P1.pk_partyid
                WHERE FB1.fk_billId = B.Pk_BillId
                ORDER BY FB1.pkId ASC
            ) FVP
            OUTER APPLY (
                SELECT TOP 1 AM1.LevelName
                FROM Acct_AuditorApproval_Details AAD1
                INNER JOIN Acct_Auditor_Mst AM1 ON AAD1.Fk_AuditorId = AM1.Pk_auditorId
                WHERE AAD1.Fk_BillId = B.Pk_BillId
                ORDER BY AAD1.Pk_Id DESC
            ) AM
            OUTER APPLY (
                SELECT TOP 1 V1.pk_voucherid, V1.voucherNo, V1.voucherDate
                FROM Acct_Voucher_BillDetail VB1
                INNER JOIN Acct_Voucher_Master V1 ON VB1.fk_voucherid = V1.pk_voucherid
                WHERE VB1.fk_billid = B.Pk_BillId AND ISNULL(V1.IsCancel, 0) = 0
                ORDER BY CASE WHEN V1.fk_vtid = 2 THEN 0 ELSE 1 END, V1.voucherDate DESC
            ) PV
            {where}
            {order_sql}
            OFFSET {offset} ROWS FETCH NEXT {per_page} ROWS ONLY
        """, params)
        return rows, int(total)

    @staticmethod
    def get_bill_unposting_vouchers(filters=None, page=1, per_page=25, loc_id=''):
        """Return posted Payment Vouchers linked to bills for Bill Un-Posting(Reject Bills) — matches live 6-col ASC grid."""
        filters = filters or {}
        offset = max(0, (page - 1) * per_page)
        where = "WHERE V.fk_vtid = 2 AND ISNULL(V.IsCancel, 0) = 0 AND ISNULL(V.Approved, 0) = 0"
        params = []
        if filters.get('fin_id'):
            where += " AND V.fk_finid = ?"
            params.append(filters['fin_id'])
        if loc_id:
            where += " AND V.fk_locid = ?"
            params.append(loc_id)
        fdt = safe_date_iso(filters.get('from_date'))
        tdt = safe_date_iso(filters.get('to_date'))
        if fdt:
            where += " AND V.voucherDate >= CAST(? AS DATE)"
            params.append(fdt)
        if tdt:
            where += " AND V.voucherDate < DATEADD(day, 1, CAST(? AS DATE))"
            params.append(tdt)
        if filters.get('net_amt'):
            na = safe_float(filters['net_amt'], -1.0)
            if na >= 0:
                where += " AND ABS(ISNULL(V.VoucherTotal, 0) - ?) < 0.01"
                params.append(na)

        # Combine all bill-level criteria into ONE sargable EXISTS (uses IX_Acct_Bill_Master_BillDate!)
        bw, bp = "VB.fk_voucherid = V.pk_voucherid", []
        m_v = safe_int(filters.get('month'), 0)
        y_v = safe_int(filters.get('year'), 0)
        if m_v and 1 <= m_v <= 12:
            if y_v and 1990 <= y_v <= 2100:
                start_m = f"{y_v:04d}-{m_v:02d}-01"
                end_m = f"{y_v + 1:04d}-01-01" if m_v == 12 else f"{y_v:04d}-{m_v + 1:02d}-01"
                bw += " AND B.BillDate >= CAST(? AS DATE) AND B.BillDate < CAST(? AS DATE)"
                bp.extend([start_m, end_m])
            else:
                bw += " AND MONTH(B.BillDate) = ?"
                bp.append(m_v)
        if filters.get('ddo_id') and filters.get('ddo_id') != 'VC-37':
            bw += " AND B.Fk_ddoId = ?"
            bp.append(filters['ddo_id'])
        if filters.get('fund_id'):
            bw += " AND B.Fk_FundId = ?"
            bp.append(filters['fund_id'])
        if filters.get('anc_id'):
            bw += " AND B.Fk_Anc = ?"
            bp.append(safe_int(filters['anc_id'], 0))
        if filters.get('bill_type_id'):
            bw += " AND B.Fk_BillTypeId = ?"
            bp.append(safe_int(filters['bill_type_id'], 0))
        if bp:
            where += f" AND EXISTS (SELECT 1 FROM Acct_Voucher_BillDetail VB INNER JOIN Acct_Bill_Master B ON VB.fk_billid = B.Pk_BillId WHERE {bw})"
            params.extend(bp)
        else:
            where += " AND EXISTS (SELECT 1 FROM Acct_Voucher_BillDetail VB WHERE VB.fk_voucherid = V.pk_voucherid)"
        if filters.get('bill_no'):
            bn = f"%{filters['bill_no']}%"
            where += " AND (V.voucherNo LIKE ? OR EXISTS (SELECT 1 FROM Acct_Voucher_BillDetail VB INNER JOIN Acct_Bill_Master B ON VB.fk_billid = B.Pk_BillId WHERE VB.fk_voucherid = V.pk_voucherid AND (B.AutogenerateBillNo LIKE ? OR B.ManualBillNo LIKE ?)))"
            params.extend([bn, bn, bn])

        total = DB.fetch_scalar(f"SELECT COUNT(*) FROM Acct_Voucher_Master V {where}", params) or 0
        rows = DB.fetch_all(f"""
            SELECT V.pk_voucherid AS id,
                   ISNULL(V.voucherNo, V.pk_voucherid) AS voucher_no,
                   CONVERT(VARCHAR(10), V.voucherDate, 103) AS voucher_date,
                   ISNULL(V.VoucherTotal, 0) AS amount,
                   ISNULL(V.Narration, '') AS narration
            FROM Acct_Voucher_Master V
            {where}
            ORDER BY V.voucherDate ASC,
                     TRY_CAST(SUBSTRING(V.voucherNo, CHARINDEX('-', V.voucherNo) + 1, 20) AS INT) ASC,
                     V.pk_voucherid ASC
            OFFSET {offset} ROWS FETCH NEXT {per_page} ROWS ONLY
        """, params)
        return rows, int(total)

    @staticmethod
    def get_posted_receipt_challans_for_verification(filters=None, page=1, per_page=50):
        """Return posted receipt challans (fk_voucherid present) ordered ASC for Receipt Challan Posting Verification."""
        filters = filters or {}
        offset = max(0, (page - 1) * per_page)
        where = (
            "WHERE ISNULL(M.Is_Reject, 0) = 0 "
            "AND M.fk_voucherid IS NOT NULL AND LTRIM(RTRIM(M.fk_voucherid)) <> ''"
        )
        params = []
        if filters.get('ddo_id'):
            where += " AND M.fk_ddoId = ?"
            params.append(filters['ddo_id'])
        if filters.get('fee_id'):
            where += " AND M.fk_feeId = ?"
            params.append(safe_int(filters['fee_id'], 0))
        if filters.get('q'):
            where += " AND M.ExcelNo LIKE ?"
            params.append(f"%{filters['q']}%")
        fdt = safe_date_iso(filters.get('from_date'))
        tdt = safe_date_iso(filters.get('to_date'))
        if fdt:
            where += " AND M.ExcelDate >= CAST(? AS DATE)"
            params.append(fdt)
        if tdt:
            where += " AND M.ExcelDate <= CAST(? AS DATE)"
            params.append(tdt)
        total = DB.fetch_scalar(f"SELECT COUNT(*) FROM Acct_DDOIncomeLedgerExcel_Mst M {where}", params) or 0
        rows = DB.fetch_all(f"""
            SELECT M.Pk_Id AS id,
                   ISNULL(M.ExcelNo, CAST(M.Pk_Id AS VARCHAR(20))) AS challan_no,
                   CONVERT(VARCHAR(10), M.ExcelDate, 103) AS challan_date,
                   ISNULL(D.Description, M.fk_ddoId) AS ddo_name,
                   ISNULL(FT.FeeType, '-') AS fee_type,
                   LTRIM(RTRIM(ISNULL(M.fk_voucherid, ''))) AS voucher_id
            FROM Acct_DDOIncomeLedgerExcel_Mst M
            LEFT JOIN DDO_Mst D ON M.fk_ddoId = D.pk_ddoid
            LEFT JOIN Acct_FeeType_Mst FT ON M.fk_feeId = FT.Pk_FeeId
            {where}
            ORDER BY M.Pk_Id ASC
            OFFSET {offset} ROWS FETCH NEXT {per_page} ROWS ONLY
        """, params)
        return rows, int(total)

    @staticmethod
    def post_or_unpost_bills(bill_ids, mode, reason, user_id, loc_id=''):
        if not bill_ids:
            return False, 'warning', 'Please select at least one record.'
        uid = safe_str(user_id, 20)
        ok_cnt = 0
        if mode == 'bill_unposting':
            # Bill Un-Posting (Reject Bills) operates on voucher IDs linked to posted bills
            for raw_vid in bill_ids:
                vid = safe_str(raw_vid, 30)
                vrow = DB.fetch_one("SELECT pk_voucherid FROM Acct_Voucher_Master WHERE pk_voucherid = ? AND ISNULL(IsCancel, 0) = 0", [vid])
                if not vrow:
                    continue
                linked = [r['fk_billid'] for r in DB.fetch_all("SELECT fk_billid FROM Acct_Voucher_BillDetail WHERE fk_voucherid = ?", [vid])]
                DB.execute(
                    "UPDATE Acct_Voucher_Master SET IsCancel = 1, Approved = 0, CancelReason = ?, canceldate = GETDATE() WHERE pk_voucherid = ?",
                    [safe_str(reason, 200) or 'Un-Posted by Accounts', vid],
                )
                DB.execute("DELETE FROM Acct_Voucher_BillDetail WHERE fk_voucherid = ?", [vid])
                for bid in linked:
                    DB.execute("INSERT INTO Acct_UnPostBill_Trn (fk_billid, RejectionReason, fk_InsUserId) VALUES (?, ?, ?)",
                               [bid, safe_str(reason, 200) or 'Bill Un-Posting', uid])
                ok_cnt += 1
            if ok_cnt == 0:
                return False, 'warning', 'Selected voucher(s) are already un-posted or ineligible.'
            return True, 'success', f'{ok_cnt} voucher(s) un-posted successfully.'

        for raw_bid in bill_ids:
            bid = safe_str(raw_bid, 40)
            b = DB.fetch_one("SELECT Pk_BillId, Fk_FinId, Fk_ddoId, Fk_FundId, Fk_Anc, Fk_SectorId, BillAmount, GrossBillAmount, AutogenerateBillNo, Fk_BudgetHeadId, ISNULL(IsSenttoAcc, 0) AS sent FROM Acct_Bill_Master WHERE Pk_BillId = ?", [bid])
            if not b:
                continue
            if mode == 'post':
                if DB.fetch_scalar("SELECT COUNT(*) FROM Acct_Voucher_BillDetail VB INNER JOIN Acct_Voucher_Master V ON VB.fk_voucherid = V.pk_voucherid WHERE VB.fk_billid = ? AND ISNULL(V.IsCancel, 0) = 0", [bid]):
                    continue
                vid = f"BP-{datetime.now().strftime('%y%m%d%H%M%S')}"[:15]
                eff_loc = safe_str(loc_id, 15) or 'VC-52'
                vno = FinancialAccountsModel.get_next_voucher_no(2, b['Fk_FinId'], loc_id=eff_loc, ddo_id=b['Fk_ddoId'])
                amt = float(b['BillAmount'] or b['GrossBillAmount'] or 0)
                DB.execute("""
                    INSERT INTO Acct_Voucher_Master
                        (pk_voucherid, voucherNo, manualvno, voucherDate, fk_locid, fk_fundid, fk_ddoid, fk_vtid,
                         VoucherTotal, Narration, fk_finid, fk_anc, voucherentrydate, fk_InsUserId, Approved, IsCancel, fk_sectorid)
                    VALUES (?, ?, ?, GETDATE(), ?, ?, ?, 2, ?, ?, ?, ?, GETDATE(), ?, 0, 0, ?)
                """, [vid, vno, safe_str(b['AutogenerateBillNo'] or vno, 50), eff_loc, b['Fk_FundId'], b['Fk_ddoId'],
                      amt, f"Posted Bill {b['AutogenerateBillNo'] or bid}", b['Fk_FinId'], b['Fk_Anc'], uid[:15], b['Fk_SectorId']])
                DB.execute("INSERT INTO Acct_Voucher_BillDetail (fk_voucherid, fk_billid, IsFullFinal) VALUES (?, ?, 1)", [vid, bid])
                ok_cnt += 1
            elif mode == 'bill_reversal':
                # Reverses an unposted bill sent to Accounts back out of the Accounts queue
                if not b['sent']:
                    continue
                if DB.fetch_scalar("SELECT COUNT(*) FROM Acct_Voucher_BillDetail VB INNER JOIN Acct_Voucher_Master V ON VB.fk_voucherid = V.pk_voucherid WHERE VB.fk_billid = ? AND ISNULL(V.IsCancel, 0) = 0", [bid]):
                    continue
                DB.execute("UPDATE Acct_Bill_Master SET IsSenttoAcc = 0, SentToAccDate = NULL WHERE Pk_BillId = ?", [bid])
                DB.execute("INSERT INTO Acct_UnPostBill_Trn (fk_billid, RejectionReason, fk_InsUserId) VALUES (?, ?, ?)",
                           [bid, safe_str(reason, 200) or 'Bill Reversal Process', uid])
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
    def get_cash_bank_ledgers():
        return DB.fetch_all("""
            SELECT L.pk_lid AS id, L.LedgerName AS name, LTRIM(RTRIM(ISNULL(G.GroupType, ''))) AS group_type
            FROM Acct_Ledger_Master L
            INNER JOIN Acct_Group_Master G ON L.fk_grid = G.pk_grid
            WHERE LTRIM(RTRIM(ISNULL(G.GroupType, ''))) IN ('B', 'C')
            ORDER BY L.LedgerName
        """)

    @staticmethod
    def get_unposted_receipt_challans(filters=None, page=1, per_page=200):
        filters = filters or {}
        offset = max(0, (page - 1) * per_page)
        where = (
            "WHERE ISNULL(M.IsApproved, 0) = 1 "
            "AND ISNULL(M.Is_Reject, 0) = 0 "
            "AND (M.fk_voucherid IS NULL OR LTRIM(RTRIM(M.fk_voucherid)) = '')"
        )
        params = []
        if filters.get('ddo_id'):
            where += " AND M.fk_ddoId = ?"
            params.append(filters['ddo_id'])
        # Exact live stored-procedure behavior: ISNULL(M.fk_deptid, '') = ISNULL(@dept_id, '')
        dept_val = (filters.get('dept_id') or '').strip()
        if dept_val:
            where += " AND M.fk_deptid = ?"
            params.append(dept_val)
        else:
            where += " AND (M.fk_deptid IS NULL OR LTRIM(RTRIM(M.fk_deptid)) = '')"
        if filters.get('section_id'):
            where += " AND M.fk_sectionid = ?"
            params.append(filters['section_id'])
        if filters.get('fee_id'):
            where += " AND M.fk_feeId = ?"
            params.append(safe_int(filters['fee_id'], 0))
        if filters.get('q'):
            where += " AND M.ExcelNo LIKE ?"
            params.append(f"%{filters['q']}%")
        fdt = safe_date_iso(filters.get('from_date'))
        tdt = safe_date_iso(filters.get('to_date'))
        if fdt:
            where += " AND M.ExcelDate >= ?"
            params.append(fdt)
        if tdt:
            where += " AND M.ExcelDate <= ?"
            params.append(tdt)
        total = DB.fetch_scalar(f"""
            SELECT COUNT(DISTINCT M.Pk_Id)
            FROM Acct_DDOIncomeLedgerExcel_Mst M
            INNER JOIN Acct_DDOIncomeLedgerExcel_Tran T ON T.Fk_ExcelId = M.Pk_Id
            INNER JOIN Acct_DDOIncomeLedgerExcelChequeDetail_Tran C ON C.Fk_DDOIncomeLedgerExcelLedgerId = T.Pk_Id
            {where}
        """, params) or 0
        rows = DB.fetch_all(f"""
            SELECT M.Pk_Id AS id, ISNULL(M.ExcelNo, CAST(M.Pk_Id AS VARCHAR(20))) AS challan_no,
                   CONVERT(VARCHAR(10), M.ExcelDate, 103) AS challan_date,
                   M.fk_ddoId AS ddo_id,
                   ISNULL(D.Description, M.fk_ddoId) AS ddo_name,
                   ISNULL(FT.FeeType, '-') AS fee_type,
                   SUM(ISNULL(C.GrossAmt, ISNULL(C.Amount, 0))) AS total_amt
            FROM Acct_DDOIncomeLedgerExcel_Mst M
            INNER JOIN Acct_DDOIncomeLedgerExcel_Tran T ON T.Fk_ExcelId = M.Pk_Id
            INNER JOIN Acct_DDOIncomeLedgerExcelChequeDetail_Tran C ON C.Fk_DDOIncomeLedgerExcelLedgerId = T.Pk_Id
            LEFT JOIN DDO_Mst D ON M.fk_ddoId = D.pk_ddoid
            LEFT JOIN Acct_FeeType_Mst FT ON M.fk_feeId = FT.Pk_FeeId
            {where}
            GROUP BY M.Pk_Id, M.ExcelNo, M.ExcelDate, M.fk_ddoId, D.Description, FT.FeeType
            ORDER BY M.Pk_Id ASC
            OFFSET {offset} ROWS FETCH NEXT {per_page} ROWS ONLY
        """, params)
        return rows, int(total)

    @staticmethod
    def get_receipt_challan_detail(challan_id):
        cid = safe_int(challan_id, 0)
        if not cid:
            return None
        mst = DB.fetch_one("""
            SELECT M.Pk_Id AS id, ISNULL(M.ExcelNo, CAST(M.Pk_Id AS VARCHAR(20))) AS challan_no,
                   CONVERT(VARCHAR(10), M.ExcelDate, 103) AS challan_date,
                   M.fk_ddoId AS ddo_id, ISNULL(D.Description, M.fk_ddoId) AS ddo_name,
                   M.fk_deptid AS dept_id, ISNULL(DP.description, '') AS dept_name,
                   M.fk_feeId AS fee_id, ISNULL(FT.FeeType, '-') AS fee_type,
                   M.Fk_FundTypeId AS fund_id, ISNULL(F.fundtype, '') AS fund_name,
                   M.Fk_anc AS anc_id,
                   CASE WHEN H.Headcode IS NOT NULL THEN '[' + H.Headcode + ']' + ISNULL(H.HeadDescription, '') ELSE '' END AS scheme_name,
                   M.fk_finId AS fin_id, ISNULL(M.fk_voucherid, '') AS voucher_id
            FROM Acct_DDOIncomeLedgerExcel_Mst M
            LEFT JOIN DDO_Mst D ON M.fk_ddoId = D.pk_ddoid
            LEFT JOIN Department_Mst DP ON M.fk_deptid = DP.pk_deptid
            LEFT JOIN Acct_FeeType_Mst FT ON M.fk_feeId = FT.Pk_FeeId
            LEFT JOIN fundtype_master F ON M.Fk_FundTypeId = F.pk_fundid
            LEFT JOIN Acct_HeadCode H ON M.Fk_anc = H.pk_anc
            WHERE M.Pk_Id = ?
        """, [cid])
        if not mst:
            return None
        items = DB.fetch_all("""
            SELECT T.Pk_Id AS trn_id, COALESCE(C.Fk_lid, T.Fk_lid) AS ledger_id,
                   ISNULL(L.LedgerName, COALESCE(C.Fk_lid, T.Fk_lid)) AS ledger_name,
                   ISNULL(PM.Description, 'Cash') AS pay_mode,
                   ISNULL(C.Fk_PaymentMode, 4) AS pay_mode_id,
                   ISNULL(C.ChequeNo, '') AS inst_no,
                   CONVERT(VARCHAR(10), C.ChequeDate, 103) AS inst_date,
                   ISNULL(C.BankName, '') AS bank_name,
                   ISNULL(C.Amount, 0) AS base_amt,
                   ISNULL(C.CGST, 0) AS cgst,
                   ISNULL(C.SGST, 0) AS sgst,
                   ISNULL(C.IGST, 0) AS igst,
                   ISNULL(C.GrossAmt, ISNULL(C.Amount, 0)) AS amount,
                   COALESCE(NULLIF(LTRIM(RTRIM(ISNULL(C.Remarks, ''))), ''), NULLIF(LTRIM(RTRIM(ISNULL(T.ReceiveBy, ''))), ''), '') AS in_favour_of
            FROM Acct_DDOIncomeLedgerExcel_Tran T
            INNER JOIN Acct_DDOIncomeLedgerExcelChequeDetail_Tran C ON C.Fk_DDOIncomeLedgerExcelLedgerId = T.Pk_Id
            LEFT JOIN Acct_Ledger_Master L ON COALESCE(C.Fk_lid, T.Fk_lid) = L.pk_lid
            LEFT JOIN Acct_PaymentMode PM ON C.Fk_PaymentMode = PM.Pk_PaymentMode
            WHERE T.Fk_ExcelId = ?
            ORDER BY T.Pk_Id ASC, C.Pk_Id ASC
        """, [cid])
        cr_map = {}
        cr_rows = []
        total_amt = 0.0
        tot_cgst, tot_sgst, tot_igst = 0.0, 0.0, 0.0
        for it in items:
            gross = float(it['amount'] or 0)
            base = float(it['base_amt'] or 0)
            cg = float(it['cgst'] or 0)
            sg = float(it['sgst'] or 0)
            ig = float(it['igst'] or 0)
            has_gst = (cg > 0 or sg > 0 or ig > 0)
            cr_base = base if (base > 0 or has_gst) else gross
            total_amt += gross
            tot_cgst += cg
            tot_sgst += sg
            tot_igst += ig
            lid = it['ledger_id']
            if lid not in cr_map:
                entry = {'ledger_id': lid, 'ledger_name': it['ledger_name'], 'amount': 0.0}
                cr_map[lid] = entry
                cr_rows.append(entry)
            cr_map[lid]['amount'] += cr_base
        # Append separate CGST / SGST / IGST credit ledger lines matching live Acct_PostReceiptVoucher.aspx
        if tot_cgst > 0 or tot_sgst > 0 or tot_igst > 0:
            gst_lids = {
                r['LedgerName'].strip().upper(): r['pk_lid']
                for r in DB.fetch_all("SELECT pk_lid, LedgerName FROM Acct_Ledger_Master WHERE LedgerName IN ('CGST', 'SGST', 'IGST')")
            }
            if tot_cgst > 0:
                cr_rows.append({'ledger_id': gst_lids.get('CGST', 'CO-173'), 'ledger_name': 'CGST', 'amount': tot_cgst})
            if tot_sgst > 0:
                cr_rows.append({'ledger_id': gst_lids.get('SGST', 'CO-174'), 'ledger_name': 'SGST', 'amount': tot_sgst})
            if tot_igst > 0:
                cr_rows.append({'ledger_id': gst_lids.get('IGST', 'CO-191'), 'ledger_name': 'IGST', 'amount': tot_igst})
        files = DB.fetch_all(
            "SELECT Pk_FileId AS id, Files_Name AS name, File_Path AS path FROM Acct_ReceiptChallan_FileUpload_Dtls WHERE Fk_Excelid = ? ORDER BY Pk_FileId",
            [cid],
        )
        return {'mst': mst, 'cr_rows': cr_rows, 'instruments': items, 'files': files, 'total_amt': total_amt}

    @staticmethod
    def post_receipt_challan_voucher(form, user_id, loc_id, fy):
        cid = safe_int(form.get('challan_id'), 0)
        bank_lid = safe_str(form.get('bank_ledger_id'), 25)
        narration = safe_str(form.get('narration'), 500)
        manual_no = safe_str(form.get('manual_no'), 50)
        vdate = safe_date_iso(form.get('voucher_date')) or datetime.now().strftime('%Y-%m-%d')
        if not (cid and bank_lid and narration):
            return False, 'Challan selection, Cash/Bank Name, and Narration are required.'
        detail = FinancialAccountsModel.get_receipt_challan_detail(cid)
        if not detail:
            return False, 'Receipt Challan not found.'
        if detail['mst'].get('voucher_id'):
            return False, f"Receipt Challan {detail['mst']['challan_no']} is already posted (Voucher {detail['mst']['voucher_id']})."
        if detail['total_amt'] <= 0 or not detail['cr_rows']:
            return False, 'Selected Receipt Challan has no positive credit amounts to post.'

        m = detail['mst']
        fin_id = (fy or {}).get('id') or m.get('fin_id') or ''
        alias = (DB.fetch_scalar("SELECT ddoAlias FROM DDO_Mst WHERE pk_ddoid = ?", [m['ddo_id']]) or 'CO').strip()
        cnt = (DB.fetch_scalar("SELECT COUNT(*) + 1 FROM Acct_Voucher_Master WHERE fk_vtid = 1 AND fk_finid = ?", [fin_id]) or 1)
        vid = f"BR-{datetime.now().strftime('%y%m%d%H%M%S')}"[:15]
        vno = f"{alias}/BR-{cnt}"[:15]
        uid = safe_str(user_id, 15) or 'ES-2162'
        eff_loc = safe_str(loc_id, 15) or (DB.fetch_scalar("SELECT TOP 1 fk_locid FROM DDO_Loc_Mapping WHERE fk_ddoid = ?", [m['ddo_id']]) or 'CO-1')

        DB.execute("""
            INSERT INTO Acct_Voucher_Master
                (pk_voucherid, voucherNo, manualvno, voucherDate, fk_locid, fk_fundid, fk_ddoid, fk_vtid,
                 VoucherTotal, Narration, fk_finid, fk_anc, voucherentrydate, fk_InsUserId, Approved, IsCancel)
            VALUES (?, ?, ?, ?, ?, ?, ?, 1, ?, ?, ?, ?, GETDATE(), ?, 1, 0)
        """, [vid, vno, manual_no or m['challan_no'], vdate, eff_loc, m['fund_id'], m['ddo_id'],
              detail['total_amt'], narration, fin_id, m['anc_id'], uid])
        # Debit Cash/Bank
        DB.execute(
            "INSERT INTO Acct_Voucher_Details (fk_voucherid, sn, crdr, fk_ledgerid, Amount, ShortNarration, cdescription) VALUES (?, 1, 'Dr', ?, ?, ?, ?)",
            [vid, bank_lid, detail['total_amt'], narration[:15], narration[:250]],
        )
        # Credit each income head
        for idx, cr in enumerate(detail['cr_rows'], 2):
            DB.execute(
                "INSERT INTO Acct_Voucher_Details (fk_voucherid, sn, crdr, fk_ledgerid, Amount, ShortNarration, cdescription) VALUES (?, ?, 'Cr', ?, ?, ?, ?)",
                [vid, idx, cr['ledger_id'], cr['amount'], narration[:15], narration[:250]],
            )
        # Instrument details
        for inst in detail['instruments']:
            pm_id = safe_int(inst.get('pay_mode_id'), 4)
            DB.execute("""
                INSERT INTO Acct_Voucher_PaymentDetail (fk_voucherid, Instno, Instdate, InstBankName, Amount, Infavourof, Remarks, fk_paymentmode, IsCheque, IsRTGS)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """, [vid, safe_str(inst.get('inst_no'), 15), safe_date_iso(inst.get('inst_date')) or vdate,
                  safe_str(inst.get('bank_name'), 150) or '-', float(inst['amount'] or 0),
                  safe_str(inst.get('in_favour_of'), 250), narration[:250], pm_id,
                  1 if pm_id == 1 else 0, 1 if pm_id == 3 else 0])

        DB.execute(
            "UPDATE Acct_DDOIncomeLedgerExcel_Mst SET fk_voucherid = ?, ModifyBy = ?, ModifyDate = GETDATE() WHERE Pk_Id = ?",
            [vid, uid, cid],
        )
        return True, f"Receipt Challan {m['challan_no']} posted successfully as Receipt Voucher {vno}."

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
        if filters.get('dept_id'):
            where += " AND M.fk_deptid = ?"
            params.append(filters['dept_id'])
        if filters.get('section_id'):
            where += " AND M.fk_sectionid = ?"
            params.append(filters['section_id'])
        if filters.get('fee_id'):
            where += " AND M.fk_feeId = ?"
            params.append(safe_int(filters['fee_id'], 0))
        if filters.get('fund_id'):
            where += " AND M.Fk_FundTypeId = ?"
            params.append(filters['fund_id'])
        if filters.get('anc_id'):
            where += " AND M.Fk_anc = ?"
            params.append(safe_int(filters['anc_id'], 0))
        if filters.get('q'):
            where += " AND M.ExcelNo LIKE ?"
            params.append(f"%{filters['q']}%")
        fdt = safe_date_iso(filters.get('from_date'))
        tdt = safe_date_iso(filters.get('to_date'))
        if fdt:
            where += " AND M.ExcelDate >= ?"
            params.append(fdt)
        if tdt:
            where += " AND M.ExcelDate <= ?"
            params.append(tdt)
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
                   ISNULL((SELECT SUM(ISNULL(C.GrossAmt, ISNULL(C.Amount, 0))) FROM Acct_DDOIncomeLedgerExcel_Tran T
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
    def get_comp_vouchers(page=1, per_page=15, q='', filters=None, loc_id=''):
        filters = filters or {}
        offset = max(0, (page - 1) * per_page)
        where, params = "WHERE 1=1", []
        if q:
            where += " AND (C.Cvoucherno LIKE ? OR C.fk_billid LIKE ? OR B.AutogenerateBillNo LIKE ? OR B.ManualBillNo LIKE ?)"
            params.extend([f"%{q}%", f"%{q}%", f"%{q}%", f"%{q}%"])
        if filters.get('ddo_id'):
            where += " AND B.Fk_ddoId = ?"
            params.append(filters['ddo_id'])
        elif loc_id:
            default_ddo_id, _ = FinancialAccountsModel.get_default_ddo_for_location(loc_id)
            if default_ddo_id != 'VC-37':
                where += " AND (B.fk_locid = ? OR B.Fk_ddoId = ?)"
                params.extend([loc_id, default_ddo_id])
        if filters.get('sector_id'):
            where += " AND B.Fk_SectorId = ?"
            params.append(safe_int(filters['sector_id'], 0))
        if filters.get('fund_id'):
            where += " AND B.Fk_FundId = ?"
            params.append(filters['fund_id'])
        if filters.get('anc_id'):
            where += " AND B.Fk_Anc = ?"
            params.append(safe_int(filters['anc_id'], 0))
        fdt = safe_date_iso(filters.get('from_date'))
        tdt = safe_date_iso(filters.get('to_date'))
        if fdt:
            where += " AND C.Cvoucherdate >= ?"
            params.append(fdt)
        if tdt:
            where += " AND C.Cvoucherdate <= ?"
            params.append(tdt)
        total = DB.fetch_scalar(f"SELECT COUNT(*) FROM Acct_Comp_Voucher_Mst C LEFT JOIN Acct_Bill_Master B ON C.fk_billid = B.Pk_BillId {where}", params) or 0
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

    @staticmethod
    def get_alloted_bills(filters=None, page=1, per_page=50, loc_id='', user_id=''):
        """Return Alloted Bills from Acct_Comp_Voucher_Mst + Acct_Bill_Master scoped to the operator (C.fk_userid) matching live."""
        filters = filters or {}
        offset = max(0, (page - 1) * per_page)
        where, params = "WHERE ISNULL(B.IsReject, 0) = 0", []
        if user_id:
            where += " AND C.fk_userid = ?"
            params.append(safe_str(user_id, 25))
        if filters.get('fund_id'):
            where += " AND B.Fk_FundId = ?"
            params.append(filters['fund_id'])
        if loc_id:
            default_ddo_id, _ = FinancialAccountsModel.get_default_ddo_for_location(loc_id)
            if default_ddo_id != 'VC-37':
                where += " AND (B.fk_locid = ? OR B.Fk_ddoId = ?)"
                params.extend([loc_id, default_ddo_id])
        m_v = safe_int(filters.get('allot_month'), 0)
        y_v = safe_int(filters.get('allot_year'), 0)
        if m_v:
            where += " AND C.fk_monthid = ?"
            params.append(m_v)
        if y_v:
            where += " AND C.fk_yearID = ?"
            params.append(y_v)
        if filters.get('allot_net_amt'):
            na = safe_float(filters['allot_net_amt'], -1.0)
            if na >= 0:
                where += " AND ABS(ISNULL(B.BillAmount, 0) - ?) < 0.01"
                params.append(na)
        if filters.get('allot_vno'):
            where += " AND C.Cvoucherno LIKE ?"
            params.append(f"%{filters['allot_vno']}%")
        if filters.get('allot_vcode'):
            where += " AND C.Cvouchercode = ?"
            params.append(safe_int(filters['allot_vcode'], 0))

        total = DB.fetch_scalar(f"""
            SELECT COUNT(*)
            FROM Acct_Comp_Voucher_Mst C
            INNER JOIN Acct_Bill_Master B ON C.fk_billid = B.Pk_BillId
            {where}
        """, params) or 0
        rows = DB.fetch_all(f"""
            SELECT C.pk_vnoid AS id,
                   CONVERT(VARCHAR(10), B.BillDate, 103) AS bill_date,
                   ISNULL(B.AutogenerateBillNo, B.ManualBillNo) AS bill_no,
                   LTRIM(RTRIM(ISNULL(C.Cvoucherno, ''))) + CASE WHEN ISNULL(VC.description, '') <> '' THEN ' ' + LTRIM(RTRIM(VC.description)) ELSE '' END AS vr_no,
                   ISNULL(D.Description, B.Fk_ddoId) AS ddo_name,
                   ISNULL(H.Headcode, '') + CASE WHEN ISNULL(H.HeadDescription, '') <> '' THEN '/' + H.HeadDescription ELSE '' END AS scheme_disp,
                   COALESCE(NULLIF(LTRIM(RTRIM(ISNULL(B.InFavourOf, ''))), ''), NULLIF(LTRIM(RTRIM(ISNULL(FVP.party_name, ''))), ''), '') AS party_name,
                   ISNULL(BT.Billtype, '') AS bill_type,
                   ISNULL(B.GrossBillAmount, B.BillAmount) AS gross_amt,
                   ISNULL(B.BillAmount, 0) AS net_amt,
                   ISNULL(B.Remarks, '') AS remarks
            FROM Acct_Comp_Voucher_Mst C
            INNER JOIN Acct_Bill_Master B ON C.fk_billid = B.Pk_BillId
            LEFT JOIN Acct_VoucherCode_Mst VC ON C.Cvouchercode = VC.pk_vrcodeid
            LEFT JOIN DDO_Mst D ON B.Fk_ddoId = D.pk_ddoid
            LEFT JOIN Acct_HeadCode H ON B.Fk_Anc = H.pk_anc
            LEFT JOIN Acct_BillType_Mst BT ON B.Fk_BillTypeId = BT.pk_billTypeId
            OUTER APPLY (
                SELECT TOP 1 P1.[Party Name] AS party_name
                FROM Acct_Fvc_Bill FB1
                INNER JOIN Acct_Party_Mst P1 ON FB1.fk_partyId = P1.pk_partyid
                WHERE FB1.fk_billId = B.Pk_BillId
                ORDER BY FB1.pkId ASC
            ) FVP
            {where}
            ORDER BY C.Cvoucherno DESC, C.pk_vnoid ASC
            OFFSET {offset} ROWS FETCH NEXT {per_page} ROWS ONLY
        """, params)
        return rows, int(total)

    # ------------------------------------------------------------------
    # CORE ACCOUNTS REPORTS + ALL 22 ANNUAL SCHEDULES + RECEIPT REPORTS
    # ------------------------------------------------------------------
    @staticmethod
    def get_report_data(slug, filters):
        fin_id = filters.get('fin_id') or ''
        loc_id = filters.get('loc_id') or ''
        ddo_id = filters.get('ddo_id') or ''
        sector_id = safe_int(filters.get('sector_id'), 0)
        fund_id = filters.get('fund_id') or ''
        anc_id = safe_int(filters.get('anc_id'), 0)
        group_id = safe_int(filters.get('group_id'), 0)
        ledger_id = filters.get('ledger_id') or ''
        schedule_id = safe_int(filters.get('schedule_id'), 0)
        from_dt = safe_date_iso(filters.get('from_date'))
        to_dt = safe_date_iso(filters.get('to_date'))
        as_on_dt = safe_date_iso(filters.get('as_on_date'))
        date_mode = filters.get('date_mode') or 'day'
        suppress_zero = bool(filters.get('suppress_zero'))
        month_raw = (filters.get('month') or '').strip().upper()
        m_map = {
            'JANUARY': 1, 'FEBRUARY': 2, 'MARCH': 3, 'APRIL': 4, 'MAY': 5, 'JUNE': 6,
            'JULY': 7, 'AUGUST': 8, 'SEPTEMBER': 9, 'OCTOBER': 10, 'NOVEMBER': 11, 'DECEMBER': 12,
        }
        month_num = m_map.get(month_raw, safe_int(month_raw, 0)) if month_raw and month_raw != 'ALL' else 0

        # 1. Bank Book / Cash Book / Ledger Book / Scheme-Dependent Ledger Book / Monthly Bank Ledger
        if slug in ('bank_book', 'cash_book', 'ledger_book', 'ledger_book_scheme', 'monthly_bank_ledger'):
            base_where, base_p = "WHERE ISNULL(V.IsCancel, 0) = 0", []
            if fin_id: base_where += " AND V.fk_finid = ?"; base_p.append(fin_id)
            if loc_id: base_where += " AND V.fk_locid = ?"; base_p.append(loc_id)
            if ddo_id: base_where += " AND V.fk_ddoid = ?"; base_p.append(ddo_id)
            if fund_id: base_where += " AND V.fk_fundid = ?"; base_p.append(fund_id)
            if anc_id: base_where += " AND V.fk_anc = ?"; base_p.append(anc_id)
            if group_id: base_where += " AND L.fk_grid = ?"; base_p.append(group_id)
            if ledger_id:
                base_where += " AND D.fk_ledgerid = ?"; base_p.append(ledger_id)
            elif slug in ('bank_book', 'monthly_bank_ledger'):
                base_where += " AND LTRIM(RTRIM(ISNULL(G.GroupType, ''))) = 'B'"
            elif slug == 'cash_book':
                base_where += " AND LTRIM(RTRIM(ISNULL(G.GroupType, ''))) = 'C'"

            # Compute Opening Balance = Acct_Opening_balance (opbaldr - opbalcr) + prior vouchers before from_dt
            op_bal = 0.0
            op_w, op_p = "WHERE 1=1", []
            if fin_id: op_w += " AND O.fk_finid = ?"; op_p.append(fin_id)
            if loc_id: op_w += " AND O.fk_locid = ?"; op_p.append(loc_id)
            if anc_id: op_w += " AND O.fk_anc = ?"; op_p.append(anc_id)
            if ledger_id:
                op_w += " AND O.fk_lid = ?"; op_p.append(ledger_id)
            elif group_id:
                op_w += " AND L.fk_grid = ?"; op_p.append(group_id)
            elif slug in ('bank_book', 'monthly_bank_ledger'):
                op_w += " AND LTRIM(RTRIM(ISNULL(G.GroupType, ''))) = 'B'"
            elif slug == 'cash_book':
                op_w += " AND LTRIM(RTRIM(ISNULL(G.GroupType, ''))) = 'C'"
            op_row = DB.fetch_one(f"""
                SELECT SUM(ISNULL(O.opbaldr, 0) - ISNULL(O.opbalcr, 0)) AS net_op
                FROM Acct_Opening_balance O
                LEFT JOIN Acct_Ledger_Master L ON O.fk_lid = L.pk_lid
                LEFT JOIN Acct_Group_Master G ON L.fk_grid = G.pk_grid
                {op_w}
            """, op_p)
            op_bal += float((op_row or {}).get('net_op') or 0)

            if from_dt:
                prior_row = DB.fetch_one(f"""
                    SELECT SUM(CASE WHEN UPPER(LTRIM(RTRIM(D.crdr))) = 'DR' THEN ISNULL(D.Amount, 0) ELSE -ISNULL(D.Amount, 0) END) AS prior_net
                    FROM Acct_Voucher_Details D
                    INNER JOIN Acct_Voucher_Master V ON D.fk_voucherid = V.pk_voucherid
                    LEFT JOIN Acct_Ledger_Master L ON D.fk_ledgerid = L.pk_lid
                    LEFT JOIN Acct_Group_Master G ON L.fk_grid = G.pk_grid
                    {base_where} AND V.voucherDate < CAST(? AS DATE)
                """, list(base_p) + [from_dt])
                op_bal += float((prior_row or {}).get('prior_net') or 0)

            where, p = base_where, list(base_p)
            if from_dt:
                where += " AND V.voucherDate >= ?"; p.append(from_dt)
                if date_mode == 'day':
                    where += " AND V.voucherDate < DATEADD(day, 1, CAST(? AS DATE))"; p.append(from_dt)
            if to_dt and date_mode == 'between':
                where += " AND V.voucherDate < DATEADD(day, 1, CAST(? AS DATE))"; p.append(to_dt)

            rows = DB.fetch_all(f"""
                SELECT TOP 5000 CONVERT(VARCHAR(10), V.voucherDate, 103) AS vdate,
                       ISNULL(V.voucherNo, V.pk_voucherid) AS vno,
                       ISNULL(V.Narration, D.ShortNarration) AS narration,
                       CASE WHEN UPPER(LTRIM(RTRIM(D.crdr))) = 'DR' THEN ISNULL(D.Amount, 0) ELSE 0 END AS dr_amt,
                       CASE WHEN UPPER(LTRIM(RTRIM(D.crdr))) = 'CR' THEN ISNULL(D.Amount, 0) ELSE 0 END AS cr_amt
                FROM Acct_Voucher_Details D
                INNER JOIN Acct_Voucher_Master V ON D.fk_voucherid = V.pk_voucherid
                LEFT JOIN Acct_Ledger_Master L ON D.fk_ledgerid = L.pk_lid
                LEFT JOIN Acct_Group_Master G ON L.fk_grid = G.pk_grid
                {where} ORDER BY V.voucherDate, V.pk_voucherid, D.sn
            """, p)
            headers = ['S.No.', 'Voucher No.', 'Dated', 'Narration', 'Dr (Rs)', 'Cr (Rs)', 'Balance (Rs)']
            bal = op_bal
            op_txt = f"{abs(bal):,.2f} {'Dr' if bal >= 0 else 'Cr'}"
            data = [['', '', '', 'Opening Balance', '', '', op_txt]]
            tot_dr, tot_cr = 0.0, 0.0
            for i, r in enumerate(rows, 1):
                dr, cr = float(r['dr_amt'] or 0), float(r['cr_amt'] or 0)
                tot_dr += dr
                tot_cr += cr
                bal += (dr - cr)
                bal_txt = f"{abs(bal):,.2f} {'Dr' if bal >= 0 else 'Cr'}"
                data.append([
                    i, r['vno'], r['vdate'] or '-', (r['narration'] or '').strip(),
                    f"{dr:,.2f}" if dr else '0.00', f"{cr:,.2f}" if cr else '0.00', bal_txt,
                ])
            cl_txt = f"{abs(bal):,.2f} {'Dr' if bal >= 0 else 'Cr'}"
            data.append(['', '', '', 'Total', f"{tot_dr:,.2f}", f"{tot_cr:,.2f}", ''])
            data.append(['', '', '', 'Closing Balance', '', '', cl_txt])
            return headers, data

        # 2. Trial Balance
        if slug == 'trial_balance':
            where, p = "WHERE ISNULL(V.IsCancel, 0) = 0", []
            if fin_id: where += " AND V.fk_finid = ?"; p.append(fin_id)
            if loc_id: where += " AND V.fk_locid = ?"; p.append(loc_id)
            if ddo_id: where += " AND V.fk_ddoid = ?"; p.append(ddo_id)
            if fund_id: where += " AND V.fk_fundid = ?"; p.append(fund_id)
            if anc_id: where += " AND V.fk_anc = ?"; p.append(anc_id)
            if as_on_dt: where += " AND V.voucherDate < DATEADD(day, 1, CAST(? AS DATE))"; p.append(as_on_dt)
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

        # 3A. Balance Sheet (Single-Pass SQL for Schedules 1-11, Current vs Previous Year — ~20x faster)
        if slug == 'balance_sheet':
            fy_row = DB.fetch_one("SELECT pk_finid, date1, date2 FROM SAL_Financial_Year WHERE pk_finid = ?", [fin_id]) if fin_id else None
            fy_start = fy_row['date1'].strftime('%Y-%m-%d') if (fy_row and fy_row.get('date1')) else '2026-04-01'
            cur_as_on = as_on_dt or (fy_row['date2'].strftime('%Y-%m-%d') if (fy_row and fy_row.get('date2')) else datetime.now().strftime('%Y-%m-%d'))
            prev_row = DB.fetch_one("SELECT TOP 1 pk_finid, date1, date2 FROM SAL_Financial_Year WHERE date1 < CAST(? AS DATE) ORDER BY date1 DESC", [fy_start])
            prev_fin = prev_row['pk_finid'] if prev_row else ''
            prev_start = prev_row['date1'].strftime('%Y-%m-%d') if (prev_row and prev_row.get('date1')) else ''
            prev_end = prev_row['date2'].strftime('%Y-%m-%d') if (prev_row and prev_row.get('date2')) else ''

            liab_defs = [
                ('CORPUS/CAPITAL FUND', '1'),
                ('RESERVES AND SURPLUS', '2'),
                ('Earmarked/Endowment Fund', '3'),
                ('Secured Loans and Borrowings', '4'),
                ('Unsecured Loans and Borrowings', '5'),
                ('DEFERRED CREDIT LIABILITIES', '6'),
                ('Current Liabilities & Provisions', '7'),
            ]
            asset_defs = [
                ('Fixed Assets', '8'),
                ('Investments from Earmarked/Endowment Funds', '9'),
                ('Investment Others', '10'),
                ('Current Assets, Loans And Advances Etc.', '11'),
            ]

            # 1) Single-pass voucher aggregation across ALL BS Schedules (1-7, 9-11 + Loans & Advances grid=19)
            w, p = "WHERE ISNULL(V.IsCancel, 0) = 0 AND ISNULL(V.Approved, 0) = 1", []
            if loc_id: w += " AND V.fk_locid = ?"; p.append(loc_id)
            if ddo_id: w += " AND V.fk_ddoid = ?"; p.append(ddo_id)
            if fund_id: w += " AND V.fk_fundid = ?"; p.append(fund_id)
            if anc_id: w += " AND V.fk_anc = ?"; p.append(anc_id)
            min_dt = prev_start or fy_start
            max_dt = cur_as_on if (not prev_end or cur_as_on >= prev_end) else prev_end
            bal_rows = DB.fetch_all(f"""
                WITH Roots AS (
                    SELECT Code AS sc_code, fk_grid AS root_gid
                    FROM Acct_Schedule_Mst
                    WHERE Code IN ('1','2','3','4','5','6','7','9','10','11') AND fk_grid IS NOT NULL
                    UNION ALL
                    SELECT CAST('11' AS VARCHAR(20)) AS sc_code, 19 AS root_gid
                ),
                GTree AS (
                    SELECT sc_code, root_gid AS pk_grid FROM Roots
                    UNION ALL
                    SELECT T.sc_code, G.pk_grid FROM Acct_Group_Master G INNER JOIN GTree T ON G.fk_Parentgrid = T.pk_grid
                )
                SELECT T.sc_code,
                       SUM(CASE WHEN V.voucherDate >= CAST(? AS DATE) AND V.voucherDate < DATEADD(day, 1, CAST(? AS DATE))
                                THEN CASE WHEN UPPER(LTRIM(RTRIM(D.crdr))) = 'CR' THEN ISNULL(D.Amount, 0) ELSE -ISNULL(D.Amount, 0) END ELSE 0 END) AS cur_cr_net,
                       SUM(CASE WHEN ? <> '' AND ? <> '' AND V.voucherDate >= CAST(? AS DATE) AND V.voucherDate < DATEADD(day, 1, CAST(? AS DATE))
                                THEN CASE WHEN UPPER(LTRIM(RTRIM(D.crdr))) = 'CR' THEN ISNULL(D.Amount, 0) ELSE -ISNULL(D.Amount, 0) END ELSE 0 END) AS prev_cr_net
                FROM Acct_Voucher_Details D
                INNER JOIN Acct_Voucher_Master V ON D.fk_voucherid = V.pk_voucherid
                INNER JOIN Acct_Ledger_Master L ON D.fk_ledgerid = L.pk_lid
                INNER JOIN GTree T ON L.fk_grid = T.pk_grid
                {w} AND V.voucherDate >= CAST(? AS DATE) AND V.voucherDate < DATEADD(day, 1, CAST(? AS DATE))
                GROUP BY T.sc_code
            """, [fy_start, cur_as_on, prev_start or '', prev_end or '', prev_start or '1900-01-01', prev_end or '1900-01-01'] + p + [min_dt, max_dt])
            cr_map = {str(r['sc_code']): (float(r['cur_cr_net'] or 0), float(r['prev_cr_net'] or 0)) for r in bal_rows}

            # 2) Single query for Schedule 8 (Fixed Assets) across cur & prev FY
            s8_c, s8_p = 0.0, 0.0
            f8_ids = [x for x in (fin_id, prev_fin) if x]
            if f8_ids:
                w8, p8 = f"WHERE M.fk_finid IN ({','.join(['?'] * len(f8_ids))})", list(f8_ids)
                if loc_id: w8 += " AND M.fk_locid = ?"; p8.append(loc_id)
                if ddo_id: w8 += " AND M.fk_ddoid = ?"; p8.append(ddo_id)
                if fund_id: w8 += " AND M.fk_fundid = ?"; p8.append(fund_id)
                if anc_id: w8 += " AND M.fk_anc = ?"; p8.append(anc_id)
                for r8 in DB.fetch_all(f"SELECT M.fk_finid, SUM(ISNULL(T.net_curyear_end, 0)) AS amt FROM Acct_Schedule8_Trn T INNER JOIN Acct_Schedule8_mst M ON T.fk_scid = M.scdl_id {w8} GROUP BY M.fk_finid", p8):
                    if str(r8['fk_finid']) == str(fin_id):
                        s8_c = float(r8['amt'] or 0)
                    if prev_fin and str(r8['fk_finid']) == str(prev_fin):
                        s8_p = float(r8['amt'] or 0)

            headers = ['CORPUS/CAPITAL FUND AND LIABILITIES', 'Schedule', 'Current Year (Rs.)', 'Previous Year (Rs.)']
            data = []
            liab_c, liab_p = 0.0, 0.0
            for lbl, sc in liab_defs:
                vc, vp = cr_map.get(sc, (0.0, 0.0))
                liab_c += vc; liab_p += vp
                data.append([lbl, sc, f"{vc:,.2f}", f"{vp:,.2f}"])
            data.append(['TOTAL', '', f"{liab_c:,.2f}", f"{liab_p:,.2f}"])
            data.append(['ASSETS', '', '', ''])
            ass_c, ass_p = 0.0, 0.0
            for lbl, sc in asset_defs:
                if sc == '8':
                    vc, vp = s8_c, s8_p
                else:
                    raw_c, raw_p = cr_map.get(sc, (0.0, 0.0))
                    vc, vp = -raw_c, -raw_p  # Asset side is DR - CR
                ass_c += vc; ass_p += vp
                data.append([lbl, sc, f"{vc:,.2f}", f"{vp:,.2f}"])
            data.append(['TOTAL', '', f"{ass_c:,.2f}", f"{ass_p:,.2f}"])
            return headers, data

        # 3B. Income & Expenditure Report (Single-Pass SQL for Schedules 12-23 — ~30x faster)
        if slug == 'income_expenditure':
            fy_row = DB.fetch_one("SELECT pk_finid, date1, date2 FROM SAL_Financial_Year WHERE pk_finid = ?", [fin_id]) if fin_id else None
            fy_start = fy_row['date1'].strftime('%Y-%m-%d') if (fy_row and fy_row.get('date1')) else '2026-04-01'
            cur_as_on = as_on_dt or fy_start
            prev_row = DB.fetch_one("SELECT TOP 1 pk_finid, date1, date2 FROM SAL_Financial_Year WHERE date1 < CAST(? AS DATE) ORDER BY date1 DESC", [fy_start])
            prev_start = prev_row['date1'].strftime('%Y-%m-%d') if (prev_row and prev_row.get('date1')) else ''
            prev_end = prev_row['date2'].strftime('%Y-%m-%d') if (prev_row and prev_row.get('date2')) else ''

            w, p = "WHERE ISNULL(V.IsCancel, 0) = 0 AND ISNULL(V.Approved, 0) = 1", []
            if loc_id: w += " AND V.fk_locid = ?"; p.append(loc_id)
            if ddo_id: w += " AND V.fk_ddoid = ?"; p.append(ddo_id)
            if fund_id: w += " AND V.fk_fundid = ?"; p.append(fund_id)
            if anc_id: w += " AND V.fk_anc = ?"; p.append(anc_id)
            if sector_id: w += " AND V.fk_sectorid = ?"; p.append(sector_id)
            min_dt = prev_start or fy_start
            max_dt = cur_as_on if (not prev_end or cur_as_on >= prev_end) else prev_end
            ie_rows = DB.fetch_all(f"""
                WITH GTree AS (
                    SELECT Code AS sc_code, fk_grid AS pk_grid
                    FROM Acct_Schedule_Mst
                    WHERE Code IN ('12','13','14','15','16','17','18','19','20','21','22','23') AND fk_grid IS NOT NULL
                    UNION ALL
                    SELECT T.sc_code, G.pk_grid FROM Acct_Group_Master G INNER JOIN GTree T ON G.fk_Parentgrid = T.pk_grid
                )
                SELECT T.sc_code,
                       SUM(CASE WHEN V.voucherDate >= CAST(? AS DATE) AND V.voucherDate < DATEADD(day, 1, CAST(? AS DATE))
                                THEN CASE WHEN UPPER(LTRIM(RTRIM(D.crdr))) = 'CR' THEN ISNULL(D.Amount, 0) ELSE -ISNULL(D.Amount, 0) END ELSE 0 END) AS cur_cr_net,
                       SUM(CASE WHEN ? <> '' AND ? <> '' AND V.voucherDate >= CAST(? AS DATE) AND V.voucherDate < DATEADD(day, 1, CAST(? AS DATE))
                                THEN CASE WHEN UPPER(LTRIM(RTRIM(D.crdr))) = 'CR' THEN ISNULL(D.Amount, 0) ELSE -ISNULL(D.Amount, 0) END ELSE 0 END) AS prev_cr_net
                FROM Acct_Voucher_Details D
                INNER JOIN Acct_Voucher_Master V ON D.fk_voucherid = V.pk_voucherid
                INNER JOIN Acct_Ledger_Master L ON D.fk_ledgerid = L.pk_lid
                INNER JOIN GTree T ON L.fk_grid = T.pk_grid
                {w} AND V.voucherDate >= CAST(? AS DATE) AND V.voucherDate < DATEADD(day, 1, CAST(? AS DATE))
                GROUP BY T.sc_code
            """, [fy_start, cur_as_on, prev_start or '', prev_end or '', prev_start or '1900-01-01', prev_end or '1900-01-01'] + p + [min_dt, max_dt])
            cr_map = {str(r['sc_code']): (float(r['cur_cr_net'] or 0), float(r['prev_cr_net'] or 0)) for r in ie_rows}

            inc_defs = [
                ('By Income from Sales / Services', '12'),
                ('By Grants / Subsidies', '13'),
                ('By Fees / Subscriptions', '14'),
                ('By Income from Investments', '15'),
                ('By Income from Royalty, Publication etc.', '16'),
                ('By Interest Earned', '17'),
                ('By Other Income', '18'),
                ('By Increase / (decrease) in stock of Finished goods & WIP', '19'),
            ]
            exp_defs = [
                ('To Establishment Expenses', '20'),
                ('To Other Administrative Expenses etc.', '21'),
                ('To Expenditue on Grants, Subsidies etc.', '22'),
                ('To Interest', '23'),
            ]
            headers = ['S.No.', 'INCOME / EXPENDITURE', 'Schedule', 'Current Year (Rs.)', 'Previous Year (Rs.)']
            data = [['', 'INCOME', '', '', '']]
            inc_c, inc_p = 0.0, 0.0
            for idx, (lbl, sc) in enumerate(inc_defs, 1):
                vc, vp = cr_map.get(sc, (0.0, 0.0))
                inc_c += vc; inc_p += vp
                data.append([idx, lbl, sc, f"{vc:,.2f}", f"{vp:,.2f}"])
            data.append(['', 'Total (A)', '', f"{inc_c:,.2f}", f"{inc_p:,.2f}"])
            data.append(['', 'EXPENDITURE', '', '', ''])
            exp_c, exp_p = 0.0, 0.0
            for idx, (lbl, sc) in enumerate(exp_defs, 1):
                raw_c, raw_p = cr_map.get(sc, (0.0, 0.0))
                vc, vp = -raw_c, -raw_p  # Expense side is DR - CR
                exp_c += vc; exp_p += vp
                data.append([idx, lbl, sc, f"{vc:,.2f}", f"{vp:,.2f}"])
            data.append([5, 'Depreciation (Net Total at the year-end - corresponding to Schedule 8)', '', '0.00', '0.00'])
            data.append(['', 'Total (B)', '', f"{exp_c:,.2f}", f"{exp_p:,.2f}"])
            data.append(['', 'Balance being excess of Income over Expenditure (A-B)', '', f"{abs(inc_c - exp_c):,.2f}", f"{abs(inc_p - exp_p):,.2f}"])
            data.append(['', 'SIGNIFICANT ACCOUNTING POLICIES', '24', '', ''])
            data.append(['', 'CONTINGENT LIB. AND NOTES ON ACCOUNTS', '25', '', ''])
            return headers, data

        # 3C. Consolidated Schedule (Standard Format — Single-Pass SQL across all Schedules)
        if slug == 'schedule_summary':
            fy_row = DB.fetch_one("SELECT pk_finid, date1, date2 FROM SAL_Financial_Year WHERE pk_finid = ?", [fin_id]) if fin_id else None
            fy_start = fy_row['date1'].strftime('%Y-%m-%d') if (fy_row and fy_row.get('date1')) else '2026-04-01'
            cur_as_on = as_on_dt or (fy_row['date2'].strftime('%Y-%m-%d') if (fy_row and fy_row.get('date2')) else datetime.now().strftime('%Y-%m-%d'))
            sw, sp = "WHERE 1=1", []
            if schedule_id: sw += " AND S.pk_sc = ?"; sp.append(schedule_id)
            if group_id: sw += " AND S.fk_grid = ?"; sp.append(group_id)
            sch_list = DB.fetch_all(f"""
                SELECT S.pk_sc, S.Code, S.schedulename, S.fk_grid,
                       CASE G.GroupNature WHEN 'A' THEN 'Asset' WHEN 'L' THEN 'Liability' WHEN 'I' THEN 'Income' WHEN 'E' THEN 'Expenditure' ELSE ISNULL(G.GroupNature, '-') END AS nature_lbl
                FROM Acct_Schedule_Mst S
                LEFT JOIN Acct_Group_Master G ON S.fk_grid = G.pk_grid
                {sw}
                ORDER BY TRY_CAST(S.Code AS INT), S.pk_sc
            """, sp)
            vw, vp = "WHERE ISNULL(V.IsCancel, 0) = 0 AND ISNULL(V.Approved, 0) = 1", []
            if loc_id: vw += " AND V.fk_locid = ?"; vp.append(loc_id)
            if ddo_id: vw += " AND V.fk_ddoid = ?"; vp.append(ddo_id)
            if fund_id: vw += " AND V.fk_fundid = ?"; vp.append(fund_id)
            if anc_id: vw += " AND V.fk_anc = ?"; vp.append(anc_id)
            if sector_id: vw += " AND V.fk_sectorid = ?"; vp.append(sector_id)
            vw += " AND V.voucherDate >= CAST(? AS DATE) AND V.voucherDate < DATEADD(day, 1, CAST(? AS DATE))"
            vp.extend([fy_start, cur_as_on])
            bal_map = {}
            if sch_list:
                bal_rows = DB.fetch_all(f"""
                    WITH GTree AS (
                        SELECT S.pk_sc, S.fk_grid AS pk_grid
                        FROM Acct_Schedule_Mst S
                        {sw} AND S.fk_grid IS NOT NULL
                        UNION ALL
                        SELECT T.pk_sc, G.pk_grid FROM Acct_Group_Master G INNER JOIN GTree T ON G.fk_Parentgrid = T.pk_grid
                    )
                    SELECT T.pk_sc,
                           SUM(CASE WHEN UPPER(LTRIM(RTRIM(D.crdr))) = 'DR' THEN ISNULL(D.Amount, 0) ELSE 0 END) AS dr_amt,
                           SUM(CASE WHEN UPPER(LTRIM(RTRIM(D.crdr))) = 'CR' THEN ISNULL(D.Amount, 0) ELSE 0 END) AS cr_amt
                    FROM Acct_Voucher_Details D
                    INNER JOIN Acct_Voucher_Master V ON D.fk_voucherid = V.pk_voucherid
                    INNER JOIN Acct_Ledger_Master L ON D.fk_ledgerid = L.pk_lid
                    INNER JOIN GTree T ON L.fk_grid = T.pk_grid
                    {vw}
                    GROUP BY T.pk_sc
                """, sp + vp)
                bal_map = {r['pk_sc']: (float(r['dr_amt'] or 0), float(r['cr_amt'] or 0)) for r in bal_rows}
            headers = ['S.No.', 'Schedule', 'Category', 'Account Head / Group', 'Debit (Rs.)', 'Credit (Rs.)', 'Net Balance (Rs.)']
            data = []
            tot_dr, tot_cr = 0.0, 0.0
            for sc in sch_list:
                dr, cr = bal_map.get(sc['pk_sc'], (0.0, 0.0))
                net = abs(dr - cr)
                if suppress_zero and net < 0.005:
                    continue
                tot_dr += dr; tot_cr += cr
                data.append([len(data)+1, sc['Code'], sc['nature_lbl'], (sc['schedulename'] or '').strip(), f"{dr:,.2f}", f"{cr:,.2f}", f"{net:,.2f}"])
            if data:
                data.append(['', '', '', 'TOTAL', f"{tot_dr:,.2f}", f"{tot_cr:,.2f}", f"{abs(tot_dr - tot_cr):,.2f}"])
            return headers, data

        # 4. Annual Account Schedules 1 to 23 (Full Live Hierarchy: All Heads Always Shown with 0.00 + Current & Previous Year)
        if slug.startswith('schedule_'):
            sch_num = slug.replace('schedule_', '')
            fy_row = DB.fetch_one("SELECT pk_finid, date1, date2 FROM SAL_Financial_Year WHERE pk_finid = ?", [fin_id]) if fin_id else None
            fy_start = fy_row['date1'].strftime('%Y-%m-%d') if (fy_row and fy_row.get('date1')) else '2026-04-01'
            cur_as_on = as_on_dt or (fy_row['date2'].strftime('%Y-%m-%d') if (fy_row and fy_row.get('date2')) else datetime.now().strftime('%Y-%m-%d'))
            prev_row = DB.fetch_one("SELECT TOP 1 pk_finid, date1, date2 FROM SAL_Financial_Year WHERE date1 < CAST(? AS DATE) ORDER BY date1 DESC", [fy_start])
            prev_start = prev_row['date1'].strftime('%Y-%m-%d') if (prev_row and prev_row.get('date1')) else ''
            prev_end = prev_row['date2'].strftime('%Y-%m-%d') if (prev_row and prev_row.get('date2')) else ''

            if sch_num == '8':
                # Always list every Fixed Asset head from Acct_Fixed_Asset_Mst (0.00 when no Schedule 8 entry exists)
                w8, p8 = "WHERE 1=1", []
                if fin_id: w8 += " AND M.fk_finid = ?"; p8.append(fin_id)
                if loc_id: w8 += " AND M.fk_locid = ?"; p8.append(loc_id)
                if ddo_id: w8 += " AND M.fk_ddoid = ?"; p8.append(ddo_id)
                if fund_id: w8 += " AND M.fk_fundid = ?"; p8.append(fund_id)
                if anc_id: w8 += " AND M.fk_anc = ?"; p8.append(anc_id)
                trn_rows = DB.fetch_all(f"""
                    SELECT T.fk_asstid,
                           MAX(ISNULL(T.rate, 0)) AS rate,
                           SUM(ISNULL(T.gross_cost_beg, 0)) AS g_beg,
                           SUM(ISNULL(T.gross_addition, 0)) AS g_add,
                           SUM(ISNULL(T.gross_deduction, 0)) AS g_ded,
                           SUM(ISNULL(T.gross_cost_end, 0)) AS g_end,
                           SUM(ISNULL(T.depr_total, 0)) AS dep_tot,
                           SUM(ISNULL(T.net_curyear_end, 0)) AS net_cur,
                           SUM(ISNULL(T.net_prev_end, 0)) AS net_prev
                    FROM Acct_Schedule8_Trn T
                    INNER JOIN Acct_Schedule8_mst M ON T.fk_scid = M.scdl_id
                    {w8} GROUP BY T.fk_asstid
                """, p8)
                tmap = {r['fk_asstid']: r for r in trn_rows}
                assets = DB.fetch_all("SELECT pk_asstid AS id, Description AS name FROM Acct_Fixed_Asset_Mst ORDER BY pk_asstid ASC")
                headers = ['S.No.', 'Fixed Asset Description', 'Rate %', 'Gross Opening', 'Additions', 'Deductions', 'Gross Closing', 'Total Depr.', 'Net Current Year', 'Net Prev Year']
                data = []
                tots = [0.0] * 7
                for idx, a in enumerate(assets, 1):
                    r = tmap.get(a['id']) or {}
                    vals = [float(r.get(k) or 0) for k in ('g_beg', 'g_add', 'g_ded', 'g_end', 'dep_tot', 'net_cur', 'net_prev')]
                    for j, v in enumerate(vals):
                        tots[j] += v
                    data.append([idx, a['name'], f"{float(r.get('rate') or 0):.1f}%"] + [f"{v:,.2f}" for v in vals])
                data.append(['', 'TOTAL', ''] + [f"{v:,.2f}" for v in tots])
                return headers, data

            sch = DB.fetch_one("SELECT pk_sc, Code, schedulename, fk_grid FROM Acct_Schedule_Mst WHERE Code = ?", [sch_num])
            grid = sch['fk_grid'] if sch else 0
            nature_raw = (DB.fetch_scalar("SELECT GroupNature FROM Acct_Group_Master WHERE pk_grid = ?", [grid]) or 'E').strip().upper() if grid else 'E'
            sign_expr = (
                "CASE WHEN UPPER(LTRIM(RTRIM(D.crdr))) = 'CR' THEN ISNULL(D.Amount, 0) ELSE -ISNULL(D.Amount, 0) END"
                if nature_raw in ('L', 'I')
                else "CASE WHEN UPPER(LTRIM(RTRIM(D.crdr))) = 'DR' THEN ISNULL(D.Amount, 0) ELSE -ISNULL(D.Amount, 0) END"
            )

            def _build_tree_rows(root_gid):
                if not root_gid:
                    return [], 0.0, 0.0
                nodes = DB.fetch_all("""
                    WITH GTree AS (
                        SELECT pk_grid, GroupName, fk_Parentgrid, 0 AS lvl,
                               CAST(RIGHT('0000' + CAST(pk_grid AS VARCHAR(10)), 4) AS VARCHAR(400)) AS path
                        FROM Acct_Group_Master WHERE pk_grid = ?
                        UNION ALL
                        SELECT G.pk_grid, G.GroupName, G.fk_Parentgrid, T.lvl + 1,
                               CAST(T.path + '.' + RIGHT('0000' + CAST(G.pk_grid AS VARCHAR(10)), 4) AS VARCHAR(400))
                        FROM Acct_Group_Master G INNER JOIN GTree T ON G.fk_Parentgrid = T.pk_grid
                    )
                    SELECT pk_grid, GroupName, fk_Parentgrid, lvl, path FROM GTree ORDER BY path
                """, [root_gid])
                w_common, p_common = "WHERE ISNULL(V.IsCancel, 0) = 0 AND ISNULL(V.Approved, 0) = 1", []
                if loc_id: w_common += " AND V.fk_locid = ?"; p_common.append(loc_id)
                if ddo_id: w_common += " AND V.fk_ddoid = ?"; p_common.append(ddo_id)
                if fund_id: w_common += " AND V.fk_fundid = ?"; p_common.append(fund_id)
                if anc_id: w_common += " AND V.fk_anc = ?"; p_common.append(anc_id)
                if sector_id: w_common += " AND V.fk_sectorid = ?"; p_common.append(sector_id)
                min_dt = prev_start or fy_start
                max_dt = cur_as_on if (not prev_end or cur_as_on >= prev_end) else prev_end
                bal_rows = DB.fetch_all(f"""
                    WITH GTree AS (
                        SELECT pk_grid FROM Acct_Group_Master WHERE pk_grid = ?
                        UNION ALL
                        SELECT G.pk_grid FROM Acct_Group_Master G INNER JOIN GTree T ON G.fk_Parentgrid = T.pk_grid
                    )
                    SELECT L.fk_grid AS gid, D.fk_ledgerid AS lid, L.LedgerName AS lname,
                           SUM(CASE WHEN V.voucherDate >= CAST(? AS DATE) AND V.voucherDate < DATEADD(day, 1, CAST(? AS DATE)) THEN {sign_expr} ELSE 0 END) AS cur_amt,
                           SUM(CASE WHEN ? <> '' AND ? <> '' AND V.voucherDate >= CAST(? AS DATE) AND V.voucherDate < DATEADD(day, 1, CAST(? AS DATE)) THEN {sign_expr} ELSE 0 END) AS prev_amt
                    FROM Acct_Voucher_Details D
                    INNER JOIN Acct_Voucher_Master V ON D.fk_voucherid = V.pk_voucherid
                    INNER JOIN Acct_Ledger_Master L ON D.fk_ledgerid = L.pk_lid
                    INNER JOIN GTree T ON L.fk_grid = T.pk_grid
                    {w_common} AND V.voucherDate >= CAST(? AS DATE) AND V.voucherDate < DATEADD(day, 1, CAST(? AS DATE))
                    GROUP BY L.fk_grid, D.fk_ledgerid, L.LedgerName
                """, [root_gid, fy_start, cur_as_on, prev_start or '', prev_end or '', prev_start or '1900-01-01', prev_end or '1900-01-01'] + p_common + [min_dt, max_dt])

                direct_grp_cur, direct_grp_prev = {}, {}
                led_by_grp = {}
                for br in bal_rows:
                    g = br['gid']
                    cv, pv = float(br['cur_amt'] or 0), float(br['prev_amt'] or 0)
                    direct_grp_cur[g] = direct_grp_cur.get(g, 0.0) + cv
                    direct_grp_prev[g] = direct_grp_prev.get(g, 0.0) + pv
                    if abs(cv) >= 0.005 or abs(pv) >= 0.005:
                        led_by_grp.setdefault(g, []).append((br['lname'].strip(), cv, pv))

                children_map = {}
                for n in nodes:
                    if n['lvl'] > 0:
                        children_map.setdefault(n['fk_Parentgrid'], []).append(n['pk_grid'])

                sub_cur, sub_prev = {}, {}
                for n in sorted(nodes, key=lambda x: -x['lvl']):
                    g = n['pk_grid']
                    c_sum = direct_grp_cur.get(g, 0.0)
                    p_sum = direct_grp_prev.get(g, 0.0)
                    for ch in children_map.get(g, []):
                        c_sum += sub_cur.get(ch, 0.0)
                        p_sum += sub_prev.get(ch, 0.0)
                    sub_cur[g] = c_sum
                    sub_prev[g] = p_sum

                out = []
                sno = 0
                child_nodes = [n for n in nodes if n['lvl'] > 0]
                if not child_nodes:
                    # Single-group schedules (e.g. Schedule 15, Schedule 16, Schedule 19): list every ledger under root group with 0.00
                    root_ledgers = DB.fetch_all("SELECT pk_lid, LedgerName FROM Acct_Ledger_Master WHERE fk_grid = ? ORDER BY LedgerName ASC", [root_gid])
                    bal_by_lid = {br['lid']: (float(br['cur_amt'] or 0), float(br['prev_amt'] or 0)) for br in bal_rows}
                    for rl in root_ledgers:
                        sno += 1
                        cv, pv = bal_by_lid.get(rl['pk_lid'], (0.0, 0.0))
                        out.append([sno, rl['LedgerName'].strip(), f"{cv:,.2f}", f"{pv:,.2f}"])
                    if not out:
                        root_nm = nodes[0]['GroupName'].strip() if nodes else f'Schedule {sch_num}'
                        out.append([1, root_nm, f"{sub_cur.get(root_gid, 0.0):,.2f}", f"{sub_prev.get(root_gid, 0.0):,.2f}"])
                    return out, sub_cur.get(root_gid, 0.0), sub_prev.get(root_gid, 0.0)

                # If root itself has direct non-zero ledgers (e.g., Schedule 7 Net Payable), display them first
                if root_gid in led_by_grp:
                    for lname, cv, pv in sorted(led_by_grp[root_gid]):
                        sno += 1
                        out.append([sno, lname, f"{cv:,.2f}", f"{pv:,.2f}"])

                for n in child_nodes:
                    g = n['pk_grid']
                    prefix = ('\u00a0\u00a0\u00a0\u00a0' * (n['lvl'] - 1)) + ('- ' if n['lvl'] > 1 else '')
                    cv, pv = sub_cur.get(g, 0.0), sub_prev.get(g, 0.0)
                    if n['lvl'] == 1:
                        sno += 1
                        row_sno = sno
                    else:
                        row_sno = ''
                    out.append([row_sno, f"{prefix}{n['GroupName'].strip()}", f"{cv:,.2f}", f"{pv:,.2f}"])
                    # Show non-zero ledger breakdown under leaf sub-groups (e.g. Schedule 22 -> Salary -> Pay, DA; Schedule 7 -> Duties & Taxes -> GPF, IT, NPS)
                    if g in led_by_grp and len(led_by_grp[g]) <= 25:
                        lprefix = '\u00a0\u00a0\u00a0\u00a0' * n['lvl'] + '• '
                        for lname, lcv, lpv in sorted(led_by_grp[g]):
                            out.append(['', f"{lprefix}{lname}", f"{lcv:,.2f}", f"{lpv:,.2f}"])

                return out, sub_cur.get(root_gid, 0.0), sub_prev.get(root_gid, 0.0)

            headers = ['S.No.', 'Particulars', 'Current Year (Rs.)', 'Previous Year (Rs.)']

            # Schedule 1: Standard CCS HAU Non-Profit Corpus / Capital Fund lines (always rendered with 0.00)
            if sch_num == '1':
                _, c_add, p_add = _build_tree_rows(grid)
                data = [
                    [1, 'Balance as at the beginning of the year', '0.00', '0.00'],
                    [2, 'Add: Contributions towards Corpus/Capital Fund', f"{c_add:,.2f}", f"{p_add:,.2f}"],
                    [3, 'Add/(Deduct): Balance of net income/(expenditure) transferred from the Income and Expenditure Account', '0.00', '0.00'],
                    ['', 'BALANCE AS AT THE YEAR-END', f"{c_add:,.2f}", f"{p_add:,.2f}"],
                ]
                return headers, data

            # Schedule 11: Combines Section A (Current Assets, grid=4) + Section B (Loans, Advances & Other Assets, grid=19)
            if sch_num == '11':
                rows_a, ca, pa = _build_tree_rows(grid)
                rows_b, cb, pb = _build_tree_rows(19)
                data = [['', 'A. CURRENT ASSETS', '', '']]
                data.extend(rows_a)
                data.append(['', 'TOTAL (A)', f"{ca:,.2f}", f"{pa:,.2f}"])
                data.append(['', 'B. LOANS, ADVANCES AND OTHER ASSETS', '', ''])
                data.extend(rows_b)
                data.append(['', 'TOTAL (B)', f"{cb:,.2f}", f"{pb:,.2f}"])
                data.append(['', 'TOTAL (A + B)', f"{ca + cb:,.2f}", f"{pa + pb:,.2f}"])
                return headers, data

            # All other Schedules (2, 3, 4, 5, 6, 7, 9, 10, 12-23)
            sch_rows, tot_c, tot_p = _build_tree_rows(grid)
            data = sch_rows + [['', 'TOTAL', f"{tot_c:,.2f}", f"{tot_p:,.2f}"]]
            return headers, data

        # 5A. Month Wise Expense Report (Exact Live 16-Col Apr..Mar Pivot on Acct_Bill_Master.GrossBillAmount)
        if slug == 'month_wise_expense':
            fy_row = DB.fetch_one("SELECT date1, date2 FROM SAL_Financial_Year WHERE pk_finid = ?", [fin_id]) if fin_id else None
            y1 = str(fy_row['date1'].year)[2:] if (fy_row and fy_row.get('date1')) else '26'
            y2 = str(fy_row['date2'].year)[2:] if (fy_row and fy_row.get('date2')) else '27'
            crit = (filters.get('report_criteria') or 'SUB').strip().upper()
            where, p = "WHERE ISNULL(B.IsReject, 0) = 0", []
            if crit == 'ACC':
                where += " AND ISNULL(B.IsSenttoAcc, 0) = 1"
            elif crit == 'POST':
                where += " AND EXISTS (SELECT 1 FROM Acct_Voucher_BillDetail VB INNER JOIN Acct_Voucher_Master V ON VB.fk_voucherid = V.pk_voucherid WHERE VB.fk_billid = B.Pk_BillId AND ISNULL(V.IsCancel, 0) = 0)"
            elif crit == 'CHQ':
                where += " AND EXISTS (SELECT 1 FROM Acct_Voucher_BillDetail VB INNER JOIN Acct_Voucher_Master V ON VB.fk_voucherid = V.pk_voucherid INNER JOIN Acct_Voucher_PaymentDetail P ON P.fk_voucherid = V.pk_voucherid WHERE VB.fk_billid = B.Pk_BillId AND ISNULL(V.IsCancel, 0) = 0 AND ISNULL(P.Instno, '') <> '')"
            else:
                where += " AND ISNULL(B.IsBillSubmit, 0) = 1"
            if fin_id: where += " AND B.Fk_FinId = ?"; p.append(fin_id)
            if ddo_id: where += " AND B.Fk_ddoId = ?"; p.append(ddo_id)
            if fund_id: where += " AND B.Fk_FundId = ?"; p.append(fund_id)
            if anc_id: where += " AND B.Fk_Anc = ?"; p.append(anc_id)
            if sector_id: where += " AND B.Fk_SectorId = ?"; p.append(sector_id)
            rows = DB.fetch_all(f"""
                SELECT ISNULL(D.Description, B.Fk_ddoId) AS ddo_name,
                       ISNULL(S.Description, '-') AS sec_name,
                       ISNULL(H.Headcode, '') AS scheme_code,
                       MONTH(B.BillDate) AS mn,
                       SUM(ISNULL(B.GrossBillAmount, ISNULL(B.BillAmount, 0))) AS amt
                FROM Acct_Bill_Master B
                LEFT JOIN DDO_Mst D ON B.Fk_ddoId = D.pk_ddoid
                LEFT JOIN BMS_Sector_Mst S ON B.Fk_SectorId = S.Pk_SectorId
                LEFT JOIN Acct_HeadCode H ON B.Fk_Anc = H.pk_anc
                {where}
                GROUP BY D.Description, B.Fk_ddoId, S.Description, H.Headcode, MONTH(B.BillDate)
                ORDER BY ddo_name, scheme_code
            """, p)
            fy_months = [4, 5, 6, 7, 8, 9, 10, 11, 12, 1, 2, 3]
            m_labels = [f'Apr-{y1}', f'May-{y1}', f'Jun-{y1}', f'Jul-{y1}', f'Aug-{y1}', f'Sep-{y1}', f'Oct-{y1}', f'Nov-{y1}', f'Dec-{y1}', f'Jan-{y2}', f'Feb-{y2}', f'Mar-{y2}']
            grouped = {}
            for r in rows:
                key = (f"{r['ddo_name']} ({r['sec_name']})", r['scheme_code'])
                bucket = grouped.setdefault(key, {m: 0.0 for m in fy_months})
                mn = int(r['mn'] or 0)
                if mn in bucket:
                    bucket[mn] += float(r['amt'] or 0)
            headers = ['Sr.No.', 'Department', 'Scheme'] + m_labels + ['Total']
            data = []
            col_tots = [0.0] * 13
            for (dept_lbl, sch_cd), mp in sorted(grouped.items()):
                vals = [mp[m] for m in fy_months]
                row_tot = sum(vals)
                if suppress_zero and row_tot < 0.005:
                    continue
                for idx_c, v in enumerate(vals):
                    col_tots[idx_c] += v
                col_tots[12] += row_tot
                data.append([len(data) + 1, dept_lbl, sch_cd] + [f"{v:,.2f}" for v in vals] + [f"{row_tot:,.2f}"])
            if data:
                data.append(['', 'Total', ''] + [f"{v:,.2f}" for v in col_tots])
            return headers, data

        # 5B. Month Wise Ledger Dr/Cr Report (Exact Live 4-Col Monthly Table + Opening Balance)
        if slug == 'month_wise_ledger':
            fy_row = DB.fetch_one("SELECT date1, date2 FROM SAL_Financial_Year WHERE pk_finid = ?", [fin_id]) if fin_id else None
            fy_start_dmy = fy_row['date1'].strftime('%d/%m/%Y') if (fy_row and fy_row.get('date1')) else '01/04/2026'
            where, p = "WHERE ISNULL(V.IsCancel, 0) = 0", []
            if fin_id: where += " AND V.fk_finid = ?"; p.append(fin_id)
            if loc_id: where += " AND V.fk_locid = ?"; p.append(loc_id)
            if ddo_id: where += " AND V.fk_ddoid = ?"; p.append(ddo_id)
            if fund_id: where += " AND V.fk_fundid = ?"; p.append(fund_id)
            if anc_id: where += " AND V.fk_anc = ?"; p.append(anc_id)
            if ledger_id: where += " AND D.fk_ledgerid = ?"; p.append(ledger_id)
            op_w, op_p = "WHERE 1=1", []
            if fin_id: op_w += " AND fk_finid = ?"; op_p.append(fin_id)
            if loc_id: op_w += " AND fk_locid = ?"; op_p.append(loc_id)
            if anc_id: op_w += " AND fk_anc = ?"; op_p.append(anc_id)
            if ledger_id: op_w += " AND fk_lid = ?"; op_p.append(ledger_id)
            op_val = float(DB.fetch_scalar(f"SELECT SUM(ISNULL(opbaldr, 0) - ISNULL(opbalcr, 0)) FROM Acct_Opening_balance {op_w}", op_p) or 0)
            rows = DB.fetch_all(f"""
                SELECT YEAR(V.voucherDate) AS yr, MONTH(V.voucherDate) AS mn,
                       SUM(CASE WHEN UPPER(LTRIM(RTRIM(D.crdr))) = 'DR' THEN ISNULL(D.Amount, 0) ELSE 0 END) AS dr_amt,
                       SUM(CASE WHEN UPPER(LTRIM(RTRIM(D.crdr))) = 'CR' THEN ISNULL(D.Amount, 0) ELSE 0 END) AS cr_amt
                FROM Acct_Voucher_Details D
                INNER JOIN Acct_Voucher_Master V ON D.fk_voucherid = V.pk_voucherid
                {where}
                GROUP BY YEAR(V.voucherDate), MONTH(V.voucherDate)
                ORDER BY yr ASC, mn ASC
            """, p)
            m_names = {1:'January',2:'February',3:'March',4:'April',5:'May',6:'June',7:'July',8:'August',9:'September',10:'October',11:'November',12:'December'}
            headers = ['S.No.', 'Month', 'Dr Amount (Rs.)', 'Cr Amount (Rs.)']
            data = [['', f"Opening Balance As On {fy_start_dmy} ({abs(op_val):,.2f} {'Dr' if op_val >= 0 else 'Cr'})", '', '']]
            t_dr, t_cr = 0.0, 0.0
            for idx, r in enumerate(rows, 1):
                dr, cr = float(r['dr_amt'] or 0), float(r['cr_amt'] or 0)
                t_dr += dr; t_cr += cr
                data.append([idx, f"{m_names.get(int(r['mn'] or 0), r['mn'])} {r['yr']}", f"{dr:,.2f}", f"{cr:,.2f}"])
            data.append(['', 'Total', f"{t_dr:,.2f}", f"{t_cr:,.2f}"])
            return headers, data

        # 5C. Receipt Accounting Income Reports (6 reports) & Cash Receipt/Payment Income
        if slug in ('month_wise_income', 'date_wise_income', 'dept_monthly_income', 'dept_yearly_income', 'security_report', 'monthwise_income_stmt', 'cash_rp_income'):
            if slug == 'dept_yearly_income':
                where, p = "WHERE ISNULL(M.Is_Reject, 0) = 0 AND ISNULL(M.IsApproved, 0) = 1", []
                if fin_id: where += " AND M.fk_finId = ?"; p.append(fin_id)
                if ddo_id: where += " AND M.fk_ddoId = ?"; p.append(ddo_id)
                if fund_id: where += " AND M.Fk_FundTypeId = ?"; p.append(fund_id)
                if anc_id: where += " AND M.Fk_anc = ?"; p.append(anc_id)
                rows = DB.fetch_all(f"""
                    SELECT MONTH(M.ExcelDate) AS mn, SUM(ISNULL(C.GrossAmt, ISNULL(C.Amount, 0))) AS amt
                    FROM Acct_DDOIncomeLedgerExcel_Mst M
                    LEFT JOIN Acct_DDOIncomeLedgerExcel_Tran T ON T.Fk_ExcelId = M.Pk_Id
                    LEFT JOIN Acct_DDOIncomeLedgerExcelChequeDetail_Tran C ON C.Fk_DDOIncomeLedgerExcelLedgerId = T.Pk_Id
                    {where} GROUP BY MONTH(M.ExcelDate)
                """, p)
                mp = {int(r['mn'] or 0): float(r['amt'] or 0) for r in rows}
                fy_m = [(4,'April'),(5,'May'),(6,'June'),(7,'July'),(8,'August'),(9,'September'),(10,'October'),(11,'November'),(12,'December'),(1,'January'),(2,'February'),(3,'March')]
                headers = ['S.No.', 'Month', 'Income (Rs.)']
                data, tot_inc = [], 0.0
                for i, (mnum, mnm) in enumerate(fy_m, 1):
                    v = mp.get(mnum, 0.0)
                    tot_inc += v
                    data.append([i, mnm, f"{v:,.2f}"])
                data.append(['', 'Total', f"{tot_inc:,.2f}"])
                return headers, data

            if slug == 'monthwise_income_stmt':
                where, p = "WHERE ISNULL(M.Is_Reject, 0) = 0 AND ISNULL(M.IsApproved, 0) = 1 AND ISNULL(M.fk_voucherid, '') <> ''", []
                if from_dt: where += " AND M.ExcelDate >= CAST(? AS DATE)"; p.append(from_dt)
                if to_dt: where += " AND M.ExcelDate <= CAST(? AS DATE)"; p.append(to_dt)
                if fund_id: where += " AND M.Fk_FundTypeId = ?"; p.append(fund_id)
                rows = DB.fetch_all(f"""
                    SELECT CONVERT(VARCHAR(10), M.ExcelDate, 103) AS dt, M.ExcelDate AS raw_dt,
                           ISNULL(H.Headcode, '') + ' ' + ISNULL(F.fundtype, '') + ' ' + ISNULL(D.Description, M.fk_ddoId) AS sch_dept,
                           SUM(CASE WHEN M.fk_feeId = 8 OR LOWER(ISNULL(FT.FeeType, '')) LIKE '%security%' THEN ISNULL(C.GrossAmt, ISNULL(C.Amount, 0)) ELSE 0 END) AS sec_amt,
                           SUM(CASE WHEN NOT (M.fk_feeId = 8 OR LOWER(ISNULL(FT.FeeType, '')) LIKE '%security%') THEN ISNULL(C.GrossAmt, ISNULL(C.Amount, 0)) ELSE 0 END) AS inc_amt
                    FROM Acct_DDOIncomeLedgerExcel_Mst M
                    INNER JOIN Acct_DDOIncomeLedgerExcel_Tran T ON T.Fk_ExcelId = M.Pk_Id
                    INNER JOIN Acct_DDOIncomeLedgerExcelChequeDetail_Tran C ON C.Fk_DDOIncomeLedgerExcelLedgerId = T.Pk_Id
                    LEFT JOIN DDO_Mst D ON M.fk_ddoId = D.pk_ddoid
                    LEFT JOIN Acct_FeeType_Mst FT ON M.fk_feeId = FT.Pk_FeeId
                    LEFT JOIN fundtype_master F ON M.Fk_FundTypeId = F.pk_fundid
                    LEFT JOIN Acct_HeadCode H ON M.Fk_anc = H.pk_anc
                    {where}
                    GROUP BY M.ExcelDate, H.Headcode, F.fundtype, D.Description, M.fk_ddoId
                    ORDER BY M.ExcelDate ASC, sch_dept ASC
                """, p)
                headers = ['S.No.', 'Date', 'Scheme / Department', 'Income (Rs.)', 'Security (Rs.)', 'Total (Rs.)', 'Deposit in Bank (Rs.)']
                data, g_inc, g_sec = [], 0.0, 0.0
                for idx, r in enumerate(rows, 1):
                    iv, sv = float(r['inc_amt'] or 0), float(r['sec_amt'] or 0)
                    tot_v = iv + sv
                    g_inc += iv; g_sec += sv
                    data.append([idx, r['dt'], r['sch_dept'], f"{iv:,.2f}", f"{sv:,.2f}", f"{tot_v:,.2f}", f"{tot_v:,.2f}"])
                if data:
                    data.append(['', 'Total', '', f"{g_inc:,.2f}", f"{g_sec:,.2f}", f"{g_inc + g_sec:,.2f}", f"{g_inc + g_sec:,.2f}"])
                return headers, data

            if slug == 'date_wise_income':
                where, p = "WHERE ISNULL(M.Is_Reject, 0) = 0 AND ISNULL(M.IsApproved, 0) = 1", []
                if from_dt: where += " AND M.ExcelDate >= CAST(? AS DATE)"; p.append(from_dt)
                if to_dt: where += " AND M.ExcelDate <= CAST(? AS DATE)"; p.append(to_dt)
                if fund_id: where += " AND M.Fk_FundTypeId = ?"; p.append(fund_id)
                if anc_id: where += " AND M.Fk_anc = ?"; p.append(anc_id)
                if ddo_id: where += " AND M.fk_ddoId = ?"; p.append(ddo_id)
                rows = DB.fetch_all(f"""
                    SELECT CONVERT(VARCHAR(10), M.ExcelDate, 103) AS dt, M.ExcelDate AS raw_dt,
                           ISNULL(H.Headcode, '') + ' ' + ISNULL(H.HeadDescription, '') AS scheme_name,
                           SUM(ISNULL(C.GrossAmt, ISNULL(C.Amount, 0))) AS amt
                    FROM Acct_DDOIncomeLedgerExcel_Mst M
                    INNER JOIN Acct_DDOIncomeLedgerExcel_Tran T ON T.Fk_ExcelId = M.Pk_Id
                    INNER JOIN Acct_DDOIncomeLedgerExcelChequeDetail_Tran C ON C.Fk_DDOIncomeLedgerExcelLedgerId = T.Pk_Id
                    LEFT JOIN Acct_HeadCode H ON M.Fk_anc = H.pk_anc
                    {where}
                    GROUP BY M.ExcelDate, H.Headcode, H.HeadDescription
                    ORDER BY M.ExcelDate ASC, scheme_name ASC
                """, p)
                headers = ['Sr.No.', 'Date', 'Scheme', 'Total (Rs.)']
                data, gt = [], 0.0
                for r in rows:
                    v = float(r['amt'] or 0)
                    if suppress_zero and v < 0.005:
                        continue
                    gt += v
                    data.append([len(data)+1, r['dt'], r['scheme_name'], f"{v:,.2f}"])
                if data:
                    data.append(['', 'Total', '', f"{gt:,.2f}"])
                return headers, data

            where, p = "WHERE ISNULL(M.Is_Reject, 0) = 0", []
            if slug in ('month_wise_income', 'dept_monthly_income'):
                where += " AND ISNULL(M.IsApproved, 0) = 1"
                if fin_id: where += " AND M.fk_finId = ?"; p.append(fin_id)
            else:
                if from_dt: where += " AND M.ExcelDate >= ?"; p.append(from_dt)
                if to_dt: where += " AND M.ExcelDate <= ?"; p.append(to_dt)
            if ddo_id: where += " AND M.fk_ddoId = ?"; p.append(ddo_id)
            if fund_id: where += " AND M.Fk_FundTypeId = ?"; p.append(fund_id)
            if anc_id: where += " AND M.Fk_anc = ?"; p.append(anc_id)
            if month_num: where += " AND MONTH(M.ExcelDate) = ?"; p.append(month_num)
            if slug == 'security_report':
                where += " AND (M.fk_feeId = 8 OR LOWER(ISNULL(FT.FeeType, '')) LIKE '%security%')"
            rows = DB.fetch_all(f"""
                SELECT TOP 300 ISNULL(D.Description, M.fk_ddoId) AS ddo_name,
                       ISNULL(FT.FeeType, '-') AS fee_type,
                       ISNULL(F.fundtype, '') AS fund_type,
                       ISNULL(H.Headcode, '') + ' ' + ISNULL(H.HeadDescription, '') AS scheme_name,
                       YEAR(M.ExcelDate) AS yr, MONTH(M.ExcelDate) AS mn,
                       COUNT(DISTINCT M.Pk_Id) AS challans,
                       SUM(ISNULL(C.GrossAmt, ISNULL(C.Amount, 0))) AS total_amt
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
            data = []
            for r in rows:
                amt_v = float(r['total_amt'] or 0)
                if suppress_zero and amt_v < 0.005:
                    continue
                data.append([len(data)+1, r['ddo_name'], r['fee_type'], r['fund_type'], r['scheme_name'],
                             f"{r['yr'] or ''}-{str(r['mn'] or '').zfill(2)}", r['challans'], f"{amt_v:,.2f}"])
            return headers, data

        # 6. GUC Reports
        if slug in ('guc_report', 'guc_report_new'):
            where, p = "WHERE 1=1", []
            if fin_id: where += " AND A.fk_finid = ?"; p.append(fin_id)
            if ddo_id: where += " AND A.fk_ddoid = ?"; p.append(ddo_id)
            if fund_id: where += " AND A.fk_fundid = ?"; p.append(fund_id)
            if anc_id: where += " AND A.fk_anc = ?"; p.append(anc_id)
            if from_dt: where += " AND A.[Date] >= ?"; p.append(from_dt)
            if to_dt: where += " AND A.[Date] <= ?"; p.append(to_dt)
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

        # 7. Classified Abstract / Cash RP Expense / Undrawn / Bank Statement Consolidate / NPS
        where, p = "WHERE ISNULL(V.IsCancel, 0) = 0", []
        if fin_id: where += " AND V.fk_finid = ?"; p.append(fin_id)
        if loc_id and slug != 'classified_abstract':
            where += " AND V.fk_locid = ?"; p.append(loc_id)
        if ddo_id: where += " AND V.fk_ddoid = ?"; p.append(ddo_id)
        if sector_id: where += " AND V.fk_sectorid = ?"; p.append(sector_id)
        if fund_id: where += " AND V.fk_fundid = ?"; p.append(fund_id)
        if anc_id: where += " AND V.fk_anc = ?"; p.append(anc_id)
        if month_num: where += " AND MONTH(V.voucherDate) = ?"; p.append(month_num)
        if from_dt and slug in ('cash_rp_expense', 'monthly_undrawn'):
            where += " AND V.voucherDate >= ?"; p.append(from_dt)
            if date_mode == 'day':
                where += " AND V.voucherDate < DATEADD(day, 1, CAST(? AS DATE))"; p.append(from_dt)
        if to_dt and date_mode == 'between' and slug in ('cash_rp_expense', 'monthly_undrawn'):
            where += " AND V.voucherDate < DATEADD(day, 1, CAST(? AS DATE))"; p.append(to_dt)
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
        data = []
        for r in rows:
            amt_v = float(r['total_amt'] or 0)
            if suppress_zero and amt_v < 0.005:
                continue
            data.append([len(data)+1, r['ddo_name'], r['fund_type'], r['scheme_name'],
                         f"{r['yr'] or ''}-{str(r['mn'] or '').zfill(2)}", r['v_cnt'], f"{amt_v:,.2f}"])
        return headers, data
