from datetime import datetime
from app.db import DB
from app.security import safe_date_iso, safe_float, safe_int, safe_str


class FarmManagementModel:
    """SQL Server data access layer for Agriculture Farm Management (Module 88 — all 24 live leaves backed by AFM_* tables)."""

    @staticmethod
    def get_seed_types():
        return DB.fetch_all("SELECT Pk_SeedTypeID AS id, LTRIM(RTRIM(SeedType)) AS name FROM AFM_SeedType_Master ORDER BY Displayorder, SeedType")

    @staticmethod
    def get_crops():
        return DB.fetch_all("SELECT pk_SeedCatagoryId AS id, LTRIM(RTRIM(SeedCatagory)) AS name FROM AFM_SeedCatagory_Master ORDER BY SeedCatagory")

    @staticmethod
    def get_class_types():
        return DB.fetch_all("SELECT pk_ClassTypeID AS id, LTRIM(RTRIM(ClassType)) AS name FROM AFM_ClassTypeMaster ORDER BY ClassType")

    @staticmethod
    def get_units():
        return DB.fetch_all("SELECT pk_SUnitid AS id, LTRIM(RTRIM(SeedUnit)) AS name FROM AFM_SeedUnitMaster ORDER BY pk_SUnitid")

    @staticmethod
    def get_customer_types():
        return DB.fetch_all("SELECT pk_CustomerTypeId AS id, LTRIM(RTRIM(CustomerType)) AS name FROM AFM_CustomerType_Master ORDER BY DisplayOrder, CustomerType")

    @staticmethod
    def get_fuels():
        return DB.fetch_all("SELECT pk_fuelId AS id, LTRIM(RTRIM(FuelName)) AS name FROM AFM_FuelMaster ORDER BY pk_fuelId")

    @staticmethod
    def get_paymodes():
        return DB.fetch_all("SELECT PaymodeID AS id, LTRIM(RTRIM(PayMode)) AS name FROM AFM_PaymentMode_Master ORDER BY PaymodeID")

    @staticmethod
    def get_fields():
        return DB.fetch_all("SELECT PK_FieldID AS id, LTRIM(RTRIM(FieldName)) AS name FROM AFM_Field_Mst ORDER BY FieldName")

    @staticmethod
    def get_seeds():
        return DB.fetch_all("SELECT pk_SeedID AS id, LTRIM(RTRIM(ISNULL(SeedCode,'') + ' - ' + ISNULL(SeedName,''))) AS name FROM AFM_Seed_Master WHERE ISNULL(isDeleted, 0) = 0 ORDER BY SeedName")

    @staticmethod
    def get_fin_years():
        return DB.fetch_all("""
            SELECT pk_finid AS id,
                   CASE WHEN date1 IS NOT NULL AND date2 IS NOT NULL
                        THEN CAST(YEAR(date1) AS VARCHAR(4)) + '-' + CAST(YEAR(date2) AS VARCHAR(4))
                        ELSE ISNULL(CAST(Lyear AS VARCHAR(10)), pk_finid) END AS name
            FROM SAL_Financial_Year ORDER BY ISNULL(orderno, 0) DESC, pk_finid DESC
        """)

    @staticmethod
    def get_expense_heads():
        return DB.fetch_all("SELECT pk_ExpenseHeadID AS id, LTRIM(RTRIM(HeadName)) AS name FROM AFM_ExpenseHeadMaster ORDER BY HeadName")

    @staticmethod
    def get_departments():
        return DB.fetch_all("SELECT pk_deptid AS id, LTRIM(RTRIM(description)) AS name FROM Department_Mst ORDER BY description")

    # ------------------------------------------------------------------
    # 8 MASTERS CONFIGURATION
    # ------------------------------------------------------------------
    @staticmethod
    def get_master_rows(slug, page=1, per_page=15):
        offset = max(0, (page - 1) * per_page)
        if slug == 'seed_category':
            total = DB.fetch_scalar("SELECT COUNT(*) FROM AFM_SeedType_Master") or 0
            rows = DB.fetch_all(f"""
                SELECT Pk_SeedTypeID AS id, LTRIM(RTRIM(ISNULL(SeedType,''))) AS name,
                       LTRIM(RTRIM(ISNULL(Alias,''))) AS alias, ISNULL(Displayorder, 1) AS disp_ord
                FROM AFM_SeedType_Master ORDER BY Displayorder, Pk_SeedTypeID
                OFFSET {offset} ROWS FETCH NEXT {per_page} ROWS ONLY
            """)
            return rows, int(total)

        if slug == 'crop_master':
            total = DB.fetch_scalar("SELECT COUNT(*) FROM AFM_SeedCatagory_Master") or 0
            rows = DB.fetch_all(f"""
                SELECT pk_SeedCatagoryId AS id, LTRIM(RTRIM(ISNULL(SeedCatagory,''))) AS name, ISNULL(Remarks,'') AS remarks
                FROM AFM_SeedCatagory_Master ORDER BY pk_SeedCatagoryId
                OFFSET {offset} ROWS FETCH NEXT {per_page} ROWS ONLY
            """)
            return rows, int(total)

        if slug == 'customer_type':
            total = DB.fetch_scalar("SELECT COUNT(*) FROM AFM_CustomerType_Master") or 0
            rows = DB.fetch_all(f"""
                SELECT pk_CustomerTypeId AS id, LTRIM(RTRIM(ISNULL(CustomerType,''))) AS name,
                       LTRIM(RTRIM(ISNULL(Alias,''))) AS alias, ISNULL(DisplayOrder, 1) AS disp_ord
                FROM AFM_CustomerType_Master ORDER BY DisplayOrder, pk_CustomerTypeId
                OFFSET {offset} ROWS FETCH NEXT {per_page} ROWS ONLY
            """)
            return rows, int(total)

        if slug == 'seed_master':
            total = DB.fetch_scalar("SELECT COUNT(*) FROM AFM_Seed_Master WHERE ISNULL(isDeleted, 0) = 0") or 0
            rows = DB.fetch_all(f"""
                SELECT S.pk_SeedID AS id, LTRIM(RTRIM(ISNULL(S.SeedName,''))) AS name,
                       LTRIM(RTRIM(ISNULL(S.SeedCode,''))) AS code,
                       ISNULL(ST.SeedType,'-') AS stype_name,
                       ISNULL(SC.SeedCatagory,'-') AS crop_name,
                       ISNULL(U.SeedUnit,'-') AS unit_name,
                       ISNULL(CONVERT(VARCHAR(10), S.EntryDate, 103), '-') AS entry_date,
                       ISNULL(S.OpeningBal, 0) AS op_bal, ISNULL(S.ClosingBal, 0) AS cl_bal,
                       S.SeedTypeid AS stype_id, S.seedCatagoryid AS crop_id, S.SeedUnit AS unit_id
                FROM AFM_Seed_Master S
                LEFT JOIN AFM_SeedType_Master ST ON S.SeedTypeid = ST.Pk_SeedTypeID
                LEFT JOIN AFM_SeedCatagory_Master SC ON S.seedCatagoryid = SC.pk_SeedCatagoryId
                LEFT JOIN AFM_SeedUnitMaster U ON S.SeedUnit = U.pk_SUnitid
                WHERE ISNULL(S.isDeleted, 0) = 0
                ORDER BY S.pk_SeedID ASC
                OFFSET {offset} ROWS FETCH NEXT {per_page} ROWS ONLY
            """)
            return rows, int(total)

        if slug == 'rate_fixing':
            total = DB.fetch_scalar("SELECT COUNT(*) FROM AFM_SeedFIxRateDetail") or 0
            rows = DB.fetch_all(f"""
                SELECT pk_fixrateId AS id, ISNULL(ItemName,'') AS name,
                       ISNULL(CONVERT(VARCHAR(10), MeetingDate, 103), '-') AS mdate,
                       ISNULL(Quantity, 0) AS qty, ISNULL(ApprovedRate, 0) AS rate,
                       ISNULL(PackingType, '-') AS pack_type, ISNULL(Reamarks, '') AS remarks
                FROM AFM_SeedFIxRateDetail ORDER BY pk_fixrateId DESC
                OFFSET {offset} ROWS FETCH NEXT {per_page} ROWS ONLY
            """)
            return rows, int(total)

        if slug == 'expense_head':
            total = DB.fetch_scalar("SELECT COUNT(*) FROM AFM_ExpenseHeadMaster") or 0
            rows = DB.fetch_all(f"""
                SELECT E.pk_ExpenseHeadID AS id, LTRIM(RTRIM(ISNULL(E.HeadName,''))) AS name,
                       ISNULL(CASE WHEN F.date1 IS NOT NULL AND F.date2 IS NOT NULL
                                   THEN CAST(YEAR(F.date1) AS VARCHAR(4)) + '-' + CAST(YEAR(F.date2) AS VARCHAR(4))
                                   ELSE NULL END, E.fk_finid) AS fy_name,
                       ISNULL(E.Amount, 0) AS amount, ISNULL(E.Remarks,'') AS remarks
                FROM AFM_ExpenseHeadMaster E
                LEFT JOIN SAL_Financial_Year F ON E.fk_finid = F.pk_finid
                ORDER BY E.pk_ExpenseHeadID DESC
                OFFSET {offset} ROWS FETCH NEXT {per_page} ROWS ONLY
            """)
            return rows, int(total)

        if slug == 'class_type':
            total = DB.fetch_scalar("SELECT COUNT(*) FROM AFM_ClassTypeMaster") or 0
            rows = DB.fetch_all(f"""
                SELECT pk_ClassTypeID AS id, LTRIM(RTRIM(ISNULL(ClassType,''))) AS name, ISNULL(Remarks,'') AS remarks
                FROM AFM_ClassTypeMaster ORDER BY pk_ClassTypeID
                OFFSET {offset} ROWS FETCH NEXT {per_page} ROWS ONLY
            """)
            return rows, int(total)

        # farm_details
        total = DB.fetch_scalar("SELECT COUNT(*) FROM AFM_Field_Mst") or 0
        rows = DB.fetch_all(f"""
            SELECT F.PK_FieldID AS id, LTRIM(RTRIM(ISNULL(F.FieldName,''))) AS name,
                   ISNULL(F.Area, 0) AS area, ISNULL(F.Remarks,'') AS remarks,
                   (SELECT COUNT(*) FROM AFM_Field_Dtl B WHERE B.FK_FieldID = F.PK_FieldID) AS blocks_cnt
            FROM AFM_Field_Mst F ORDER BY F.PK_FieldID DESC
            OFFSET {offset} ROWS FETCH NEXT {per_page} ROWS ONLY
        """)
        return rows, int(total)

    @staticmethod
    def save_master(slug, form, user_id, loc_id):
        pk = safe_int(form.get('pk_id'), 0)
        uid, lid = safe_str(user_id, 20), safe_str(loc_id or 'VC-52', 20)
        name, rem = safe_str(form.get('name'), 120), safe_str(form.get('remarks'), 250)
        if slug == 'seed_category':
            alias, ordn = safe_str(form.get('alias'), 10), safe_int(form.get('disp_ord'), 1)
            if not (name and alias): return False, 'Seed Category and Alias are required.'
            if pk: DB.execute("UPDATE AFM_SeedType_Master SET SeedType=?, Alias=?, Displayorder=?, fk_updUserId=?, lastUpddate=GETDATE() WHERE Pk_SeedTypeID=?", [name, alias, ordn, uid, pk])
            else: DB.execute("INSERT INTO AFM_SeedType_Master (SeedType, Alias, Displayorder, fk_insUserId, lastinsdate, fk_locid) VALUES (?, ?, ?, ?, GETDATE(), ?)", [name, alias, ordn, uid, lid])
            return True, 'Seed Category saved successfully.'
        if slug == 'crop_master':
            if not name: return False, 'Crop Name is required.'
            if pk: DB.execute("UPDATE AFM_SeedCatagory_Master SET SeedCatagory=?, Remarks=?, fk_updUserId=?, lastUpddate=GETDATE() WHERE pk_SeedCatagoryId=?", [name, rem, uid, pk])
            else: DB.execute("INSERT INTO AFM_SeedCatagory_Master (SeedCatagory, Remarks, fk_insUserId, lastinsdate, fk_locid) VALUES (?, ?, ?, GETDATE(), ?)", [name, rem, uid, lid])
            return True, 'Crop saved successfully.'
        if slug == 'customer_type':
            alias, ordn = safe_str(form.get('alias'), 10), safe_int(form.get('disp_ord'), 1)
            if not (name and alias): return False, 'Customer Type and Alias are required.'
            if pk: DB.execute("UPDATE AFM_CustomerType_Master SET CustomerType=?, Alias=?, DisplayOrder=?, fk_updUserId=?, lastUpddate=GETDATE() WHERE pk_CustomerTypeId=?", [name, alias, ordn, uid, pk])
            else: DB.execute("INSERT INTO AFM_CustomerType_Master (CustomerType, Alias, DisplayOrder, fk_insUserId, lastinsdate, fk_locid) VALUES (?, ?, ?, ?, GETDATE(), ?)", [name, alias, ordn, uid, lid])
            return True, 'Customer Type saved successfully.'
        if slug == 'seed_master':
            code = safe_str(form.get('code'), 30)
            st, cr, un = safe_int(form.get('stype_id'), 0) or None, safe_int(form.get('crop_id'), 0) or None, safe_int(form.get('unit_id'), 0) or None
            op = safe_float(form.get('op_bal'), 0.0)
            if not name: return False, 'Seed / Crop Name is required.'
            if pk: DB.execute("UPDATE AFM_Seed_Master SET SeedName=?, SeedCode=?, SeedTypeid=?, seedCatagoryid=?, SeedUnit=?, OpeningBal=?, Remarks=?, fk_updUserId=?, lastUpddate=GETDATE() WHERE pk_SeedID=?", [name, code, st, cr, un, op, rem, uid, pk])
            else: DB.execute("INSERT INTO AFM_Seed_Master (SeedName, SeedCode, SeedTypeid, seedCatagoryid, SeedUnit, EntryDate, OpeningBal, ClosingBal, Remarks, fk_insUserId, lastinsdate, fk_locid, isDeleted) VALUES (?, ?, ?, ?, ?, GETDATE(), ?, ?, ?, ?, GETDATE(), ?, 0)", [name, code, st, cr, un, op, op, rem, uid, lid])
            return True, 'Seed Master saved successfully.'
        if slug == 'rate_fixing':
            if not name: return False, 'Item Name is required.'
            mdt = safe_date_iso(form.get('mdate')) or datetime.now().strftime('%Y-%m-%d')
            DB.execute("INSERT INTO AFM_SeedFIxRateDetail (ItemName, MeetingDate, Quantity, ApprovedRate, PackingType, Reamarks, fk_insUserId, lastinsdate, fk_locid) VALUES (?, ?, ?, ?, ?, ?, ?, GETDATE(), ?)",
                       [name, mdt, safe_float(form.get('qty'), 0), safe_float(form.get('rate'), 0), safe_str(form.get('pack_type') or 'With Bag', 30), rem, uid, lid])
            return True, 'Seed Rate Fixing detail saved.'
        if slug == 'expense_head':
            if not name: return False, 'Expense Head Name is required.'
            fy = safe_str(form.get('fin_id'), 20) or None
            amt = safe_float(form.get('amount'), 0.0)
            if pk: DB.execute("UPDATE AFM_ExpenseHeadMaster SET HeadName=?, fk_finid=?, Amount=?, Remarks=?, fk_UpdUserID=?, UpdDate=GETDATE() WHERE pk_ExpenseHeadID=?", [name, fy, amt, rem, uid, pk])
            else: DB.execute("INSERT INTO AFM_ExpenseHeadMaster (HeadName, fk_finid, Amount, Remarks, fk_InsUserID, InsDate, fk_Locid) VALUES (?, ?, ?, ?, ?, GETDATE(), ?)", [name, fy, amt, rem, uid, lid])
            return True, 'Farm Expense Head saved successfully.'
        if slug == 'class_type':
            if not name: return False, 'Class Type is required.'
            if pk: DB.execute("UPDATE AFM_ClassTypeMaster SET ClassType=?, Remarks=?, fk_updUserId=?, lastUpddate=GETDATE() WHERE pk_ClassTypeID=?", [name, rem, uid, pk])
            else: DB.execute("INSERT INTO AFM_ClassTypeMaster (ClassType, Remarks, fk_insUserId, lastinsdate, fk_locid) VALUES (?, ?, ?, GETDATE(), ?)", [name, rem, uid, lid])
            return True, 'Class Type saved successfully.'
        if slug == 'farm_details':
            area = safe_float(form.get('area'), 0.0)
            if not name: return False, 'Name of Farm / KVK / RRS is required.'
            if pk: DB.execute("UPDATE AFM_Field_Mst SET FieldName=?, Area=?, Remarks=?, LastModifiedBy=?, LastModifiedDate=GETDATE() WHERE PK_FieldID=?", [name, area, rem, uid, pk])
            else: DB.execute("INSERT INTO AFM_Field_Mst (FieldName, Area, Remarks, FK_LocId, LastModifiedBy, LastModifiedDate) VALUES (?, ?, ?, ?, ?, GETDATE())", [name, area, rem, lid, uid])
            return True, 'Farm Details saved successfully.'
        return False, 'Unsupported Farm master.'

    @staticmethod
    def delete_master(slug, pk_id):
        pid = safe_int(pk_id, 0)
        tbl_map = {
            'seed_category': ('AFM_SeedType_Master', 'Pk_SeedTypeID'),
            'crop_master': ('AFM_SeedCatagory_Master', 'pk_SeedCatagoryId'),
            'customer_type': ('AFM_CustomerType_Master', 'pk_CustomerTypeId'),
            'seed_master': ('AFM_Seed_Master', 'pk_SeedID'),
            'rate_fixing': ('AFM_SeedFIxRateDetail', 'pk_fixrateId'),
            'expense_head': ('AFM_ExpenseHeadMaster', 'pk_ExpenseHeadID'),
            'class_type': ('AFM_ClassTypeMaster', 'pk_ClassTypeID'),
            'farm_details': ('AFM_Field_Mst', 'PK_FieldID'),
        }
        if slug not in tbl_map:
            return False
        tbl, col = tbl_map[slug]
        return DB.execute(f"DELETE FROM [{tbl}] WHERE [{col}] = ?", [pid])

    # ------------------------------------------------------------------
    # FUEL MANAGEMENT (2 LIVE PAGES: INWARD FUEL & FUEL ISSUE)
    # ------------------------------------------------------------------
    @staticmethod
    def get_fuel_rows(slug, page=1, per_page=15):
        offset = max(0, (page - 1) * per_page)
        if slug == 'inward_fuel':
            total = DB.fetch_scalar("SELECT COUNT(*) FROM AFM_InwardFuel") or 0
            rows = DB.fetch_all(f"""
                SELECT I.pk_InwardfuelId AS id, ISNULL(I.InwardFuelCode, CAST(I.pk_InwardfuelId AS VARCHAR(20))) AS col1,
                       ISNULL(CONVERT(VARCHAR(10), I.InwardDate, 103), '-') AS col2,
                       ISNULL(F.FuelName, CAST(I.fk_fuelId AS VARCHAR(10))) AS col3,
                       ISNULL(I.OrderNo, '-') AS col4,
                       ISNULL(I.Quantity, 0) AS col5, ISNULL(I.Amount, 0) AS col6
                FROM AFM_InwardFuel I LEFT JOIN AFM_FuelMaster F ON I.fk_fuelId = F.pk_fuelId
                ORDER BY I.pk_InwardfuelId ASC
                OFFSET {offset} ROWS FETCH NEXT {per_page} ROWS ONLY
            """)
            return ['S.No.', 'Inward Code', 'Inward Date', 'Fuel Type', 'Order No.', 'Quantity (Ltr)', 'Amount (Rs.)'], rows, int(total)

        # fuel_issue
        total = DB.fetch_scalar("SELECT COUNT(*) FROM AFM_FuelDetails") or 0
        rows = DB.fetch_all(f"""
            SELECT D.pk_FIssueId AS id, ISNULL(NULLIF(LTRIM(RTRIM(ISNULL(D.ReceiptNo,''))), ''), ISNULL(D.IndentNo, '-')) AS col1,
                   ISNULL(CONVERT(VARCHAR(10), D.Date, 103), '-') AS col2,
                   ISNULL(F.FuelName, CAST(D.FuelType AS VARCHAR(15))) AS col3,
                   ISNULL(D.VehicleNo, '-') AS col4,
                   ISNULL(NULLIF(LTRIM(RTRIM(ISNULL(D.EmpName,''))), ''), ISNULL(D.DepartmentName, '-')) AS col5,
                   ISNULL(D.QuantityLtr, 0) AS col6, ISNULL(D.Amount, 0) AS col7
            FROM AFM_FuelDetails D LEFT JOIN AFM_FuelMaster F ON CAST(D.FuelType AS VARCHAR(20)) = CAST(F.pk_fuelId AS VARCHAR(20))
            ORDER BY D.pk_FIssueId ASC
            OFFSET {offset} ROWS FETCH NEXT {per_page} ROWS ONLY
        """)
        return ['S.No.', 'Receipt / Indent No.', 'Date', 'Fuel Type', 'Vehicle No.', 'Employee / Dept', 'Qty (Ltr)', 'Amount (Rs.)'], rows, int(total)

    @staticmethod
    def delete_fuel(slug, pk_id):
        pid = safe_int(pk_id, 0)
        if not pid:
            return False
        if slug == 'inward_fuel':
            return DB.execute("DELETE FROM AFM_InwardFuel WHERE pk_InwardfuelId = ?", [pid])
        if slug == 'fuel_issue':
            return DB.execute("DELETE FROM AFM_FuelDetails WHERE pk_FIssueId = ?", [pid])
        return False

    @staticmethod
    def save_fuel(slug, form, user_id, loc_id):
        uid, lid = safe_str(user_id, 20), safe_str(loc_id or 'VC-52', 20)
        if slug == 'inward_fuel':
            fid = safe_int(form.get('fuel_id'), 0)
            amt, qty = safe_float(form.get('amount'), 0), safe_float(form.get('quantity'), 0)
            dt = safe_date_iso(form.get('inward_date')) or datetime.now().strftime('%Y-%m-%d')
            if not (fid and qty > 0): return False, 'Fuel Type and Quantity are required.'
            code = safe_str(form.get('fuel_code'), 30) or f"IF/{datetime.now().strftime('%Y%m%d%H%M')}"
            DB.execute("""
                INSERT INTO AFM_InwardFuel (InwardFuelCode, InwardDate, OrderNo, OrderDate, fk_fuelId, Amount, Quantity, InsertDate, fk_insUserId, fk_locid, HSNCode, FuelCode, Remarks)
                VALUES (?, ?, ?, ?, ?, ?, ?, GETDATE(), ?, ?, ?, ?, ?)
            """, [code, dt, safe_str(form.get('order_no'), 40), dt, fid, amt, qty, uid, lid, safe_str(form.get('hsn_code'), 20), code, safe_str(form.get('remarks'), 200)])
            return True, 'Inward Fuel entry saved successfully.'

        rcpt = safe_str(form.get('receipt_no'), 40)
        veh = safe_str(form.get('vehicle_no'), 30)
        fid = safe_int(form.get('fuel_id'), 0)
        qty, amt = safe_float(form.get('quantity'), 0), safe_float(form.get('amount'), 0)
        dt = safe_date_iso(form.get('issue_date')) or datetime.now().strftime('%Y-%m-%d')
        if not (rcpt and veh and fid): return False, 'Receipt No., Vehicle No., and Fuel Type are required.'
        DB.execute("""
            INSERT INTO AFM_FuelDetails (ReceiptNo, Date, EmpName, EmpCode, ContactNo, VehicleNo, Amount, FuelType, PaymentMode, QuantityLtr, InsertDate, fk_insUserId, fk_locid)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, GETDATE(), ?, ?)
        """, [rcpt, dt, safe_str(form.get('emp_name'), 100), safe_str(form.get('emp_code'), 30), safe_str(form.get('contact_no'), 20), veh, amt, fid, safe_int(form.get('paymode_id'), 1), qty, uid, lid])
        return True, 'Fuel Issue entry saved successfully.'

    # ------------------------------------------------------------------
    # 9 SEED & FIELD TRANSACTIONS
    # ------------------------------------------------------------------
    @staticmethod
    def get_txn_rows(slug, page=1, per_page=15):
        offset = max(0, (page - 1) * per_page)
        if slug == 'inward_seed':
            total = DB.fetch_scalar("SELECT COUNT(*) FROM AFM_SeedInward_Mst WHERE ISNULL(isDeleted,0)=0") or 0
            rows = DB.fetch_all(f"""
                SELECT pk_InwId AS id, ISNULL(InwardCode,'-') AS col1, ISNULL(CONVERT(VARCHAR(10), InwardDate, 103),'-') AS col2,
                       ISNULL(OrderNo,'-') AS col3, ISNULL(VoucherNo,'-') AS col4, ISNULL(Remarks,'') AS col5
                FROM AFM_SeedInward_Mst WHERE ISNULL(isDeleted,0)=0 ORDER BY pk_InwId DESC
                OFFSET {offset} ROWS FETCH NEXT {per_page} ROWS ONLY
            """)
            return ['S.No.', 'Inward Code', 'Inward Date', 'Order No.', 'Voucher No.', 'Remarks'], rows, int(total)
        if slug in ('seed_issue', 'seed_issue_stock'):
            total = DB.fetch_scalar("SELECT COUNT(*) FROM AFM_SeedIssue_Mst") or 0
            rows = DB.fetch_all(f"""
                SELECT pk_seedissueId AS id, ISNULL(IssueCode,'-') AS col1, ISNULL(CONVERT(VARCHAR(10), IssueDate, 103),'-') AS col2,
                       ISNULL(CustomerName,'-') AS col3, ISNULL(ContactNo,'-') AS col4, ISNULL(TotalPaidAmount, 0) AS col5
                FROM AFM_SeedIssue_Mst ORDER BY pk_seedissueId DESC
                OFFSET {offset} ROWS FETCH NEXT {per_page} ROWS ONLY
            """)
            return ['S.No.', 'Issue Code', 'Issue Date', 'Customer Name', 'Contact No.', 'Total Paid (Rs.)'], rows, int(total)
        if slug == 'seed_result':
            total = DB.fetch_scalar("SELECT COUNT(*) FROM AFM_SeedResult") or 0
            rows = DB.fetch_all(f"""
                SELECT pk_seedResult AS id, CAST(ISNULL(fk_inwardseedid,0) AS VARCHAR(20)) AS col1,
                       CAST(ISNULL(SeedNameid,0) AS VARCHAR(20)) AS col2, ISNULL(Result,'-') AS col3,
                       ISNULL(RemarkSeedResult,'') AS col4, '' AS col5
                FROM AFM_SeedResult ORDER BY pk_seedResult DESC
                OFFSET {offset} ROWS FETCH NEXT {per_page} ROWS ONLY
            """)
            return ['S.No.', 'Inward ID', 'Seed ID', 'Result', 'Remarks', ''], rows, int(total)
        if slug == 'farm_expense':
            total = DB.fetch_scalar("SELECT COUNT(*) FROM AFM_ResearchExpenseDetail") or 0
            rows = DB.fetch_all(f"""
                SELECT E.PK_ResearchExpenseID AS id, ISNULL(E.ExpenseID,'-') AS col1,
                       ISNULL(CONVERT(VARCHAR(10), E.Date, 103),'-') AS col2,
                       ISNULL(H.HeadName,'-') AS col3, ISNULL(E.Quantity,0) AS col4, ISNULL(E.Amount,0) AS col5
                FROM AFM_ResearchExpenseDetail E LEFT JOIN AFM_ExpenseHeadMaster H ON E.fk_ExpenseHeadID = H.pk_ExpenseHeadID
                ORDER BY E.PK_ResearchExpenseID DESC
                OFFSET {offset} ROWS FETCH NEXT {per_page} ROWS ONLY
            """)
            return ['S.No.', 'Expense ID', 'Date', 'Expense Head', 'Quantity', 'Amount (Rs.)'], rows, int(total)
        if slug == 'crop_conversion':
            total = DB.fetch_scalar("SELECT COUNT(*) FROM AFM_CropConversion_Master WHERE ISNULL(isDeleted,0)=0") or 0
            rows = DB.fetch_all(f"""
                SELECT pk_SeedConvertionID AS id, ISNULL(TransactionNo,'-') AS col1,
                       ISNULL(CONVERT(VARCHAR(10), TransactionDate, 103),'-') AS col2, ISNULL(Remarks,'') AS col3, '' AS col4, '' AS col5
                FROM AFM_CropConversion_Master WHERE ISNULL(isDeleted,0)=0 ORDER BY pk_SeedConvertionID DESC
                OFFSET {offset} ROWS FETCH NEXT {per_page} ROWS ONLY
            """)
            return ['S.No.', 'Transaction No.', 'Transaction Date', 'Remarks', '', ''], rows, int(total)
        if slug == 'seed_packing':
            total = DB.fetch_scalar("SELECT COUNT(*) FROM AFM_SeedIssueForPacking_Mst") or 0
            rows = DB.fetch_all(f"""
                SELECT pk_SeedIssueID AS id, ISNULL(IssueCode,'-') AS col1, ISNULL(CONVERT(VARCHAR(10), IssueDate, 103),'-') AS col2,
                       ISNULL(IssueNo,'-') AS col3, ISNULL(Remarks,'') AS col4, '' AS col5
                FROM AFM_SeedIssueForPacking_Mst ORDER BY pk_SeedIssueID DESC
                OFFSET {offset} ROWS FETCH NEXT {per_page} ROWS ONLY
            """)
            return ['S.No.', 'Issue Code', 'Issue Date', 'Issue No.', 'Remarks', ''], rows, int(total)
        if slug == 'seed_sowing':
            total = DB.fetch_scalar("SELECT COUNT(*) FROM AFM_SeedSowing_Mst") or 0
            rows = DB.fetch_all(f"""
                SELECT S.PK_SowId AS id, ISNULL(S.SowingNumber,'-') AS col1, ISNULL(CONVERT(VARCHAR(10), S.SowingDate, 103),'-') AS col2,
                       ISNULL(F.FieldName,'-') AS col3, ISNULL(S.Remarks,'') AS col4, '' AS col5
                FROM AFM_SeedSowing_Mst S LEFT JOIN AFM_Field_Mst F ON S.FK_FieldId = F.PK_FieldID
                ORDER BY S.PK_SowId DESC
                OFFSET {offset} ROWS FETCH NEXT {per_page} ROWS ONLY
            """)
            return ['S.No.', 'Sowing No.', 'Sowing Date', 'Farm / Field', 'Remarks', ''], rows, int(total)
        # seed_harvesting
        total = DB.fetch_scalar("SELECT COUNT(*) FROM AFM_SeedHarvesting_Mst") or 0
        rows = DB.fetch_all(f"""
            SELECT H.pk_harvestId AS id, ISNULL(H.HarvestNumber,'-') AS col1,
                   ISNULL(CONVERT(VARCHAR(10), H.HarvestDate, 103),'-') AS col2,
                   ISNULL(H.LetterNumber,'-') AS col3, ISNULL(H.CommiteeName,'-') AS col4, ISNULL(H.Remarks,'') AS col5
            FROM AFM_SeedHarvesting_Mst H ORDER BY H.pk_harvestId DESC
            OFFSET {offset} ROWS FETCH NEXT {per_page} ROWS ONLY
        """)
        return ['S.No.', 'Harvest No.', 'Harvest Date', 'Letter No.', 'Committee Name', 'Remarks'], rows, int(total)

    # ------------------------------------------------------------------
    # 5 FARM REPORTS
    # ------------------------------------------------------------------
    @staticmethod
    def get_report_data(slug, filters):
        fdt = safe_date_iso((filters or {}).get('from_date'))
        tdt = safe_date_iso((filters or {}).get('to_date'))
        rtype = safe_str((filters or {}).get('report_type'), 60).lower()

        if slug == 'seed_report':
            if 'daily' in rtype or 'issue' in rtype:
                where, p = ["1=1"], []
                if fdt: where.append("CAST(IssueDate AS DATE) >= ?"); p.append(fdt)
                if tdt: where.append("CAST(IssueDate AS DATE) <= ?"); p.append(tdt)
                ic = safe_str((filters or {}).get('issue_code'), 40)
                if ic: where.append("IssueCode LIKE ?"); p.append(f"%{ic}%")
                rows = DB.fetch_all(f"""
                    SELECT ISNULL(IssueCode,'-') AS code, ISNULL(CONVERT(VARCHAR(10), IssueDate, 103),'-') AS dt,
                           ISNULL(CustomerName,'-') AS cust, ISNULL(ContactNo,'-') AS contact,
                           ISNULL(SubTotal, 0) AS sub_tot, ISNULL(TotalGST, 0) AS gst,
                           ISNULL(TotalSubsidyAmount, 0) AS sub_amt, ISNULL(TotalPaidAmount, 0) AS paid
                    FROM AFM_SeedIssue_Mst
                    WHERE {' AND '.join(where)}
                    ORDER BY pk_seedissueId ASC
                """, p)
                return ['S.No.', 'Issue Code', 'Issue Date', 'Customer Name', 'Contact No.', 'Sub Total (Rs.)', 'GST (Rs.)', 'Subsidy (Rs.)', 'Total Paid (Rs.)'], \
                       [[i, r['code'], r['dt'], r['cust'], r['contact'], f"{float(r['sub_tot'] or 0):,.2f}", f"{float(r['gst'] or 0):,.2f}", f"{float(r['sub_amt'] or 0):,.2f}", f"{float(r['paid'] or 0):,.2f}"] for i, r in enumerate(rows, 1)]
            where, p = ["ISNULL(S.isDeleted,0) = 0"], []
            if fdt: where.append("CAST(S.EntryDate AS DATE) >= ?"); p.append(fdt)
            if tdt: where.append("CAST(S.EntryDate AS DATE) <= ?"); p.append(tdt)
            rows = DB.fetch_all(f"""
                SELECT LTRIM(RTRIM(ISNULL(S.SeedCode,''))) AS code, LTRIM(RTRIM(ISNULL(S.SeedName,''))) AS name,
                       ISNULL(ST.SeedType,'-') AS stype, ISNULL(SC.SeedCatagory,'-') AS crop,
                       ISNULL(U.SeedUnit,'-') AS unit, ISNULL(CONVERT(VARCHAR(10), S.EntryDate, 103),'-') AS edt,
                       ISNULL(S.OpeningBal,0) AS op, ISNULL(S.ClosingBal,0) AS cl
                FROM AFM_Seed_Master S
                LEFT JOIN AFM_SeedType_Master ST ON S.SeedTypeid = ST.Pk_SeedTypeID
                LEFT JOIN AFM_SeedCatagory_Master SC ON S.seedCatagoryid = SC.pk_SeedCatagoryId
                LEFT JOIN AFM_SeedUnitMaster U ON S.SeedUnit = U.pk_SUnitid
                WHERE {' AND '.join(where)} ORDER BY S.pk_SeedID ASC
            """, p)
            return ['S.No.', 'Seed Variety', 'Crop Name', 'Category', 'Crop', 'Unit', 'Entry Date', 'Opening Bal', 'Closing Bal'], \
                   [[i, r['code'], r['name'], r['stype'], r['crop'], r['unit'], r['edt'], f"{float(r['op'] or 0):,.2f}", f"{float(r['cl'] or 0):,.2f}"] for i, r in enumerate(rows, 1)]

        if slug == 'fuel_report':
            fid = safe_int((filters or {}).get('fuel_id'), 0)
            if 'daily' in rtype or 'issue' in rtype:
                where, p = ["1=1"], []
                if fdt: where.append("CAST(D.Date AS DATE) >= ?"); p.append(fdt)
                if tdt: where.append("CAST(D.Date AS DATE) <= ?"); p.append(tdt)
                if fid: where.append("CAST(D.FuelType AS VARCHAR(20)) = ?"); p.append(str(fid))
                rows = DB.fetch_all(f"""
                    SELECT ISNULL(NULLIF(LTRIM(RTRIM(ISNULL(D.ReceiptNo,''))), ''), ISNULL(D.IndentNo,'-')) AS rcpt,
                           ISNULL(CONVERT(VARCHAR(10), D.Date, 103),'-') AS dt,
                           ISNULL(F.FuelName, CAST(D.FuelType AS VARCHAR(15))) AS fuel,
                           ISNULL(D.VehicleNo,'-') AS veh,
                           ISNULL(NULLIF(LTRIM(RTRIM(ISNULL(D.EmpName,''))), ''), ISNULL(D.DepartmentName,'-')) AS emp,
                           ISNULL(D.QuantityLtr, 0) AS qty, ISNULL(D.Amount, 0) AS amt
                    FROM AFM_FuelDetails D
                    LEFT JOIN AFM_FuelMaster F ON CAST(D.FuelType AS VARCHAR(20)) = CAST(F.pk_fuelId AS VARCHAR(20))
                    WHERE {' AND '.join(where)}
                    ORDER BY D.pk_FIssueId ASC
                """, p)
                return ['S.No.', 'Receipt / Indent No.', 'Date', 'Fuel Type', 'Vehicle No.', 'Employee / Dept', 'Qty (Ltr)', 'Amount (Rs.)'], \
                       [[i, r['rcpt'], r['dt'], r['fuel'], r['veh'], r['emp'], f"{float(r['qty'] or 0):,.2f}", f"{float(r['amt'] or 0):,.2f}"] for i, r in enumerate(rows, 1)]
            where, p = ["ISNULL(R.IsDeleted, 0) = 0"], []
            if fdt: where.append("CAST(R.TransactionDate AS DATE) >= ?"); p.append(fdt)
            if tdt: where.append("CAST(R.TransactionDate AS DATE) <= ?"); p.append(tdt)
            if fid: where.append("R.fk_fuelId = ?"); p.append(fid)
            rows = DB.fetch_all(f"""
                SELECT ISNULL(F.FuelName, CAST(R.fk_fuelId AS VARCHAR(10))) AS fuel,
                       COUNT(*) AS txns,
                       SUM(ISNULL(R.InItem, 0)) AS total_in,
                       SUM(ISNULL(R.OutIem, 0)) AS total_out,
                       SUM(ISNULL(R.InItem, 0) - ISNULL(R.OutIem, 0)) AS bal
                FROM AFM_FuelRunningStock R
                LEFT JOIN AFM_FuelMaster F ON R.fk_fuelId = F.pk_fuelId
                WHERE {' AND '.join(where)}
                GROUP BY F.FuelName, R.fk_fuelId ORDER BY fuel
            """, p)
            return ['S.No.', 'Fuel Type', 'Transactions', 'Total Inward (Ltr)', 'Total Issued (Ltr)', 'Current Balance (Ltr)'], \
                   [[i, r['fuel'], r['txns'], f"{float(r['total_in'] or 0):,.2f}", f"{float(r['total_out'] or 0):,.2f}", f"{float(r['bal'] or 0):,.2f}"] for i, r in enumerate(rows, 1)]

        if slug == 'expense_report':
            where, p = ["1=1"], []
            if fdt: where.append("CAST(E.Date AS DATE) >= ?"); p.append(fdt)
            if tdt: where.append("CAST(E.Date AS DATE) <= ?"); p.append(tdt)
            eid = safe_str((filters or {}).get('expense_id'), 40)
            if eid: where.append("E.ExpenseID LIKE ?"); p.append(f"%{eid}%")
            rows = DB.fetch_all(f"""
                SELECT ISNULL(E.ExpenseID,'-') AS eid, ISNULL(CONVERT(VARCHAR(10), E.Date, 103),'-') AS dt,
                       ISNULL(H.HeadName,'-') AS head, ISNULL(E.Quantity,0) AS qty, ISNULL(E.Amount,0) AS amt
                FROM AFM_ResearchExpenseDetail E LEFT JOIN AFM_ExpenseHeadMaster H ON E.fk_ExpenseHeadID = H.pk_ExpenseHeadID
                WHERE {' AND '.join(where)}
                ORDER BY E.PK_ResearchExpenseID DESC
            """, p)
            return ['S.No.', 'Expense ID', 'Date', 'Expense Head', 'Quantity', 'Amount (Rs.)'], \
                   [[i, r['eid'], r['dt'], r['head'], r['qty'], f"{float(r['amt'] or 0):,.2f}"] for i, r in enumerate(rows, 1)]

        # crop_summary / crop_yield
        where, p = ["1=1"], []
        if fdt: where.append("CAST(M.HarvestDate AS DATE) >= ?"); p.append(fdt)
        if tdt: where.append("CAST(M.HarvestDate AS DATE) <= ?"); p.append(tdt)
        rows = DB.fetch_all(f"""
            SELECT ISNULL(M.HarvestNumber,'-') AS hno, ISNULL(CONVERT(VARCHAR(10), M.HarvestDate, 103),'-') AS hdt,
                   ISNULL(S.SeedName, CAST(D.fk_SeedId AS VARCHAR(20))) AS seed,
                   ISNULL(D.SowingArea, 0) AS area, ISNULL(D.EstimatedQty, 0) AS est_q, ISNULL(D.ActualQty, 0) AS act_q
            FROM AFM_SeedHarvesting_Dtl D
            INNER JOIN AFM_SeedHarvesting_Mst M ON D.fk_harvestId = M.pk_harvestId
            LEFT JOIN AFM_Seed_Master S ON D.fk_SeedId = S.pk_SeedID
            WHERE {' AND '.join(where)}
            ORDER BY M.pk_harvestId DESC
        """, p)
        return ['S.No.', 'Harvest No.', 'Harvest Date', 'Seed / Crop', 'Sowing Area', 'Estimated Qty', 'Actual Qty'], \
               [[i, r['hno'], r['hdt'], r['seed'], r['area'], r['est_q'], r['act_q']] for i, r in enumerate(rows, 1)]
