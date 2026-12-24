from datetime import datetime
from app.db import DB
from app.security import safe_date_iso, safe_float, safe_int, safe_str


class RTIModel:
    """SQL Server data access layer for RTI Module (MID 85 — all 22 live leaves backed by RTI_* tables)."""

    @staticmethod
    def get_spios():
        return DB.fetch_all("SELECT Pk_spioid AS id, LTRIM(RTRIM(ISNULL(SPIO_Name, ''))) AS name FROM RTI_SPIO_Master ORDER BY SPIO_Name")

    @staticmethod
    def get_subjects():
        return DB.fetch_all("SELECT Pk_SubID AS id, LTRIM(RTRIM(ISNULL(Subject, ''))) AS name FROM RTI_Subject_Mst ORDER BY Subject")

    @staticmethod
    def get_app_types():
        return DB.fetch_all("SELECT Pk_Appl_id AS id, LTRIM(RTRIM(ISNULL(Appl_type_Name, ''))) AS name, ISNULL(ResponseTime, 30) AS days FROM RTI_Application_Type ORDER BY Pk_Appl_id")

    @staticmethod
    def get_sources():
        return DB.fetch_all("SELECT pk_AppSrcId AS id, LTRIM(RTRIM(ISNULL(AppSourceName, ''))) AS name FROM RTI_ApplicationSource ORDER BY pk_AppSrcId")

    @staticmethod
    def get_applicant_ids():
        return DB.fetch_all("SELECT Pk_ApplicantId AS id, LTRIM(RTRIM(ISNULL(ApplicantIDNo, ''))) AS name FROM RTI_ApplicantID_Mst ORDER BY Pk_ApplicantId")

    # ------------------------------------------------------------------
    # 7 COMMON MASTERS
    # ------------------------------------------------------------------
    @staticmethod
    def get_master_rows(slug, page=1, per_page=15):
        offset = max(0, (page - 1) * per_page)
        if slug == 'info_mode':
            total = DB.fetch_scalar("SELECT COUNT(*) FROM RTI_InformationMode") or 0
            rows = DB.fetch_all(f"""
                SELECT Pk_IModeID AS id, LTRIM(RTRIM(ISNULL(Information_Mode, ''))) AS name,
                       ISNULL(Remarks, '') AS remarks
                FROM RTI_InformationMode ORDER BY Pk_IModeID ASC
                OFFSET {offset} ROWS FETCH NEXT {per_page} ROWS ONLY
            """)
            return rows, int(total)

        if slug == 'rti_config':
            total = DB.fetch_scalar("SELECT COUNT(*) FROM RTI_Configuration_Mst") or 0
            rows = DB.fetch_all(f"""
                SELECT Pk_ConfigID AS id, ISNULL(CONVERT(VARCHAR(10), EffectiveDate, 103), '-') AS eff_date,
                       ISNULL(ResponseTime, 30) AS resp_days, ISNULL(StampFee, 10) AS stamp_fee,
                       ISNULL(EnableReminderDays, 0) AS rem_days,
                       CASE WHEN ISNULL(isActive, 0) = 1 THEN 'Yes' ELSE 'No' END AS active_lbl,
                       ISNULL(isActive, 0) AS is_active
                FROM RTI_Configuration_Mst ORDER BY Pk_ConfigID DESC
                OFFSET {offset} ROWS FETCH NEXT {per_page} ROWS ONLY
            """)
            return rows, int(total)

        if slug == 'subject_master':
            total = DB.fetch_scalar("SELECT COUNT(*) FROM RTI_Subject_Mst") or 0
            rows = DB.fetch_all(f"""
                SELECT Pk_SubID AS id, LTRIM(RTRIM(ISNULL(Subject, ''))) AS name, ISNULL(Remarks, '') AS remarks
                FROM RTI_Subject_Mst ORDER BY Pk_SubID ASC
                OFFSET {offset} ROWS FETCH NEXT {per_page} ROWS ONLY
            """)
            return rows, int(total)

        if slug == 'application_type':
            total = DB.fetch_scalar("SELECT COUNT(*) FROM RTI_Application_Type") or 0
            rows = DB.fetch_all(f"""
                SELECT Pk_Appl_id AS id, LTRIM(RTRIM(ISNULL(Appl_type_Name, ''))) AS name,
                       ISNULL(ResponseTime, 30) AS resp_days, ISNULL(Remarks, '') AS remarks
                FROM RTI_Application_Type ORDER BY Pk_Appl_id ASC
                OFFSET {offset} ROWS FETCH NEXT {per_page} ROWS ONLY
            """)
            return rows, int(total)

        if slug == 'applicant_identity':
            total = DB.fetch_scalar("SELECT COUNT(*) FROM RTI_ApplicantID_Mst") or 0
            rows = DB.fetch_all(f"""
                SELECT Pk_ApplicantId AS id, LTRIM(RTRIM(ISNULL(ApplicantIDNo, ''))) AS name, '' AS remarks
                FROM RTI_ApplicantID_Mst ORDER BY Pk_ApplicantId ASC
                OFFSET {offset} ROWS FETCH NEXT {per_page} ROWS ONLY
            """)
            return rows, int(total)

        if slug == 'spio_master':
            total = DB.fetch_scalar("SELECT COUNT(*) FROM RTI_SPIO_Master") or 0
            rows = DB.fetch_all(f"""
                SELECT S.Pk_spioid AS id, LTRIM(RTRIM(ISNULL(S.SPIO_Name, ''))) AS name,
                       ISNULL(L.locname, ISNULL(S.fk_locId, '')) AS loc_name,
                       CASE WHEN ISNULL(S.IsRTICell, 0) = 1 THEN 'Yes' ELSE 'No' END AS rti_cell,
                       ISNULL(S.Remarks, '') AS remarks
                FROM RTI_SPIO_Master S
                LEFT JOIN Location_Mst L ON S.fk_locId = L.pk_locid
                ORDER BY S.SPIO_Name ASC
                OFFSET {offset} ROWS FETCH NEXT {per_page} ROWS ONLY
            """)
            return rows, int(total)

        # self_reply_master
        total = DB.fetch_scalar("SELECT COUNT(*) FROM RTI_Self_ReplyMaster") or 0
        rows = DB.fetch_all(f"""
            SELECT pk_RepID AS id, LTRIM(RTRIM(ISNULL(RTIDescription, ''))) AS name, ISNULL(Remarks, '') AS remarks
            FROM RTI_Self_ReplyMaster ORDER BY pk_RepID ASC
            OFFSET {offset} ROWS FETCH NEXT {per_page} ROWS ONLY
        """)
        return rows, int(total)

    @staticmethod
    def save_master(slug, form, user_id, loc_id):
        pk = safe_int(form.get('pk_id'), 0)
        uid, lid = safe_str(user_id, 20), safe_str(loc_id or 'VC-52', 20)
        name, rem = safe_str(form.get('name'), 200), safe_str(form.get('remarks'), 250)
        if slug == 'info_mode':
            if not name: return False, 'Information Mode is required.'
            if pk: DB.execute("UPDATE RTI_InformationMode SET Information_Mode=?, Remarks=? WHERE Pk_IModeID=?", [name, rem, pk])
            else: DB.execute("INSERT INTO RTI_InformationMode (Information_Mode, Fk_locid, Remarks) VALUES (?, ?, ?)", [name, lid, rem])
            return True, 'Information Mode saved successfully.'
        if slug == 'rti_config':
            dt = safe_date_iso(form.get('eff_date')) or datetime.now().strftime('%Y-%m-%d')
            fee = safe_float(form.get('stamp_fee'), 10.0)
            rdays = safe_int(form.get('rem_days'), 5)
            act = 1 if form.get('is_active') else 0
            if pk: DB.execute("UPDATE RTI_Configuration_Mst SET EffectiveDate=?, StampFee=?, EnableReminderDays=?, isActive=? WHERE Pk_ConfigID=?", [dt, fee, rdays, act, pk])
            else: DB.execute("INSERT INTO RTI_Configuration_Mst (EffectiveDate, ResponseTime, StampFee, Fk_UserId, Fk_Locid, isActive, EnableReminderDays) VALUES (?, 30, ?, ?, ?, ?, ?)", [dt, fee, uid, lid, act, rdays])
            return True, 'RTI Configuration saved successfully.'
        if slug == 'subject_master':
            if not name: return False, 'Subject / Pertaining To is required.'
            if pk: DB.execute("UPDATE RTI_Subject_Mst SET Subject=?, Remarks=? WHERE Pk_SubID=?", [name, rem, pk])
            else: DB.execute("INSERT INTO RTI_Subject_Mst (Subject, Remarks, Fk_locid) VALUES (?, ?, ?)", [name, rem, lid])
            return True, 'Subject saved successfully.'
        if slug == 'application_type':
            days = safe_int(form.get('resp_days'), 30)
            if not name: return False, 'Application Type is required.'
            if pk: DB.execute("UPDATE RTI_Application_Type SET Appl_type_Name=?, ResponseTime=?, Remarks=? WHERE Pk_Appl_id=?", [name, days, rem, pk])
            else: DB.execute("INSERT INTO RTI_Application_Type (Appl_type_Name, ResponseTime, Remarks) VALUES (?, ?, ?)", [name, days, rem])
            return True, 'Application Type saved successfully.'
        if slug == 'applicant_identity':
            if not name: return False, 'Applicant Identity Type is required.'
            if pk: DB.execute("UPDATE RTI_ApplicantID_Mst SET ApplicantIDNo=? WHERE Pk_ApplicantId=?", [name, pk])
            else: DB.execute("INSERT INTO RTI_ApplicantID_Mst (ApplicantIDNo) VALUES (?)", [name])
            return True, 'Applicant Identity saved successfully.'
        if slug == 'spio_master':
            if not name: return False, 'SPIO Name is required.'
            is_cell = 1 if form.get('is_rti_cell') else 0
            if pk: DB.execute("UPDATE RTI_SPIO_Master SET SPIO_Name=?, Remarks=?, IsRTICell=? WHERE Pk_spioid=?", [name, rem, is_cell, pk])
            else: DB.execute("INSERT INTO RTI_SPIO_Master (SPIO_Name, fk_locId, Remarks, Userid, InsDate, IsRTICell) VALUES (?, ?, ?, ?, GETDATE(), ?)", [name, lid, rem, uid, is_cell])
            return True, 'SPIO Master saved successfully.'
        if slug == 'self_reply_master':
            if not name: return False, 'Description is required.'
            if pk: DB.execute("UPDATE RTI_Self_ReplyMaster SET RTIDescription=?, Remarks=?, fk_updUserId=?, lastUpddate=GETDATE() WHERE pk_RepID=?", [name, rem, uid, pk])
            else: DB.execute("INSERT INTO RTI_Self_ReplyMaster (RTIDescription, Remarks, fk_insUserId, lastinsdate, fk_locid) VALUES (?, ?, ?, GETDATE(), ?)", [name, rem, uid, lid])
            return True, 'Self Reply template saved successfully.'
        return False, 'Unsupported RTI master.'

    @staticmethod
    def delete_master(slug, pk_id):
        pid = safe_int(pk_id, 0)
        tbl_map = {
            'info_mode': ('RTI_InformationMode', 'Pk_IModeID'),
            'rti_config': ('RTI_Configuration_Mst', 'Pk_ConfigID'),
            'subject_master': ('RTI_Subject_Mst', 'Pk_SubID'),
            'application_type': ('RTI_Application_Type', 'Pk_Appl_id'),
            'applicant_identity': ('RTI_ApplicantID_Mst', 'Pk_ApplicantId'),
            'spio_master': ('RTI_SPIO_Master', 'Pk_spioid'),
            'self_reply_master': ('RTI_Self_ReplyMaster', 'pk_RepID'),
        }
        if slug not in tbl_map:
            return False
        tbl, col = tbl_map[slug]
        return DB.execute(f"DELETE FROM [{tbl}] WHERE [{col}] = ?", [pid])

    # ------------------------------------------------------------------
    # 6 RTI TRANSACTIONS
    # ------------------------------------------------------------------
    @staticmethod
    def get_transaction_rows(slug, filters, page=1, per_page=15):
        offset = max(0, (page - 1) * per_page)
        q = safe_str(filters.get('q'), 80)
        status = (filters.get('status') or '').strip().lower()
        from_dt = safe_date_iso(filters.get('from_date'))
        to_dt = safe_date_iso(filters.get('to_date'))

        if slug in ('rti_appeals', 'legal_cell'):
            where, p = ["ISNULL(A.isDeleted, 0) = 0"], []
            if q:
                where.append("(M.RTI_Code LIKE ? OR M.ApplicantName LIKE ? OR A.AP_ApplicantName LIKE ?)")
                p.extend([f'%{q}%', f'%{q}%', f'%{q}%'])
            if from_dt: where.append("A.AppealDate >= ?"); p.append(from_dt)
            if to_dt: where.append("A.AppealDate <= ?"); p.append(to_dt)
            total = DB.fetch_scalar(f"""
                SELECT COUNT(*) FROM RTI_Appeal_Mst A
                LEFT JOIN RTI_ApplicationInfo_Mst M ON A.fk_RtiID = M.pk_RtiId
                WHERE {' AND '.join(where)}
            """, p) or 0
            rows = DB.fetch_all(f"""
                SELECT A.Pk_AppealID AS id, ISNULL(M.RTI_Code, CAST(A.fk_RtiID AS VARCHAR(20))) AS col1,
                       COALESCE(NULLIF(LTRIM(RTRIM(A.AP_ApplicantName)), ''), M.ApplicantName, '') AS col2,
                       ISNULL(A.AppealType, 'First Appeal') AS col3,
                       ISNULL(CONVERT(VARCHAR(10), A.AppealDate, 103), '-') AS col4,
                       ISNULL(CONVERT(VARCHAR(10), A.HearingDate, 103), '-') AS col5,
                       ISNULL(A.LegalCellStatus, ISNULL(A.Remarks, 'Pending')) AS col6
                FROM RTI_Appeal_Mst A
                LEFT JOIN RTI_ApplicationInfo_Mst M ON A.fk_RtiID = M.pk_RtiId
                WHERE {' AND '.join(where)}
                ORDER BY A.Pk_AppealID DESC
                OFFSET {offset} ROWS FETCH NEXT {per_page} ROWS ONLY
            """, p)
            return ['S.No.', 'RTI No.', 'Applicant Name', 'Appeal Type', 'Appeal Date', 'Hearing Date', 'Status / Remarks'], rows, int(total)

        if slug == 'asgio_reply':
            where, p = ["1=1"], []
            if q:
                where.append("(M.RTI_Code LIKE ? OR M.ApplicantName LIKE ? OR A.SPIO_Name LIKE ?)")
                p.extend([f'%{q}%', f'%{q}%', f'%{q}%'])
            total = DB.fetch_scalar(f"""
                SELECT COUNT(*) FROM RTI_ASPIO_RTIDtl A
                LEFT JOIN RTI_ApplicationInfo_Mst M ON A.fk_RtiID = M.pk_RtiId
                WHERE {' AND '.join(where)}
            """, p) or 0
            rows = DB.fetch_all(f"""
                SELECT A.Pk_ASPIORTIDtl_id AS id, ISNULL(M.RTI_Code, CAST(A.fk_RtiID AS VARCHAR(20))) AS col1,
                       ISNULL(M.ApplicantName, '') AS col2,
                       ISNULL(S.SPIO_Name, ISNULL(A.SPIO_Name, '-')) AS col3,
                       ISNULL(CONVERT(VARCHAR(10), A.ReceivedDate, 103), '-') AS col4,
                       ISNULL(CONVERT(VARCHAR(10), A.ResponseDate, 103), 'Pending') AS col5,
                       ISNULL(A.Remarks, '') AS col6
                FROM RTI_ASPIO_RTIDtl A
                LEFT JOIN RTI_ApplicationInfo_Mst M ON A.fk_RtiID = M.pk_RtiId
                LEFT JOIN RTI_SPIO_Master S ON A.fk_spioid = S.Pk_spioid
                WHERE {' AND '.join(where)}
                ORDER BY A.Pk_ASPIORTIDtl_id DESC
                OFFSET {offset} ROWS FETCH NEXT {per_page} ROWS ONLY
            """, p)
            return ['S.No.', 'RTI No.', 'Applicant Name', 'SPIO / ASPIO', 'Received Date', 'Response Date', 'Remarks'], rows, int(total)

        # rti_application, received_for_reply, self_reply_app -> RTI_ApplicationInfo_Mst (1,304 rows!)
        where, p = ["ISNULL(M.isDeleted, 0) = 0"], []
        if q:
            where.append("(M.RTI_Code LIKE ? OR M.ApplicantName LIKE ? OR M.MobileNo LIKE ?)")
            p.extend([f'%{q}%', f'%{q}%', f'%{q}%'])
        if from_dt: where.append("M.ReceivedDate >= ?"); p.append(from_dt)
        if to_dt: where.append("M.ReceivedDate <= ?"); p.append(to_dt)
        if status == 'pending':
            where.append("M.ResponseDate IS NULL AND ISNULL(M.isPTransfer, 0) = 0")
        elif status == 'responded':
            where.append("M.ResponseDate IS NOT NULL")
        elif status == 'transferred':
            where.append("ISNULL(M.isPTransfer, 0) = 1")
        total = DB.fetch_scalar(f"SELECT COUNT(*) FROM RTI_ApplicationInfo_Mst M WHERE {' AND '.join(where)}", p) or 0
        rows = DB.fetch_all(f"""
            SELECT M.pk_RtiId AS id, LTRIM(RTRIM(ISNULL(M.RTI_Code, ''))) AS col1,
                   LTRIM(RTRIM(ISNULL(M.ApplicantName, ''))) AS col2,
                   ISNULL(CONVERT(VARCHAR(10), M.ReceivedDate, 103), '-') AS col3,
                   ISNULL(CONVERT(VARCHAR(10), M.DueDate, 103), '-') AS col4,
                   ISNULL(CONVERT(VARCHAR(10), M.ResponseDate, 103), 'Pending') AS col5,
                   CASE WHEN ISNULL(M.isBPL, 0) = 1 THEN 'Yes' ELSE 'No' END AS col6
            FROM RTI_ApplicationInfo_Mst M
            WHERE {' AND '.join(where)}
            ORDER BY M.pk_RtiId DESC
            OFFSET {offset} ROWS FETCH NEXT {per_page} ROWS ONLY
        """, p)
        return ['S.No.', 'RTI No./Code', 'Applicant Name', 'Received Date', 'Due Date', 'Response Date', 'Is BPL'], rows, int(total)

    @staticmethod
    def save_application(form, user_id, loc_id):
        name = safe_str(form.get('applicant_name'), 150)
        code = safe_str(form.get('rti_code'), 50) or f"RTI/{datetime.now().year}/CO/{DB.fetch_scalar('SELECT COUNT(*)+1 FROM RTI_ApplicationInfo_Mst') or 1:04d}"
        recv_dt = safe_date_iso(form.get('received_date')) or datetime.now().strftime('%Y-%m-%d')
        days = safe_int(form.get('resp_days'), 30)
        if not name:
            return False, 'Applicant Name is required.'
        DB.execute("""
            INSERT INTO RTI_ApplicationInfo_Mst
                (RTI_Code, ApplicantName, Email, MobileNo, Address, Gender, isBPL, ReceivedDate,
                 DueDate, Stampfee, ApplicationType, isDeleted, fk_UserId, fk_locid, InsDate, RTIresponse_days)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, DATEADD(day, ?, ?), ?, ?, 0, ?, ?, GETDATE(), ?)
        """, [
            code, name, safe_str(form.get('email'), 100), safe_str(form.get('mobile'), 20),
            safe_str(form.get('address'), 250), safe_str(form.get('gender') or 'Male', 15),
            1 if form.get('is_bpl') == '1' else 0, recv_dt, days, recv_dt,
            safe_float(form.get('stamp_fee'), 10.0), safe_str(form.get('app_type') or 'Normal', 30),
            safe_str(user_id, 20), safe_str(loc_id or 'VC-52', 20), days,
        ])
        return True, f'RTI Application "{code}" saved successfully.'

    # ------------------------------------------------------------------
    # ALL 9 RTI REPORTS
    # ------------------------------------------------------------------
    @staticmethod
    def get_report_data(slug, filters):
        from_dt = safe_date_iso(filters.get('from_date'))
        to_dt = safe_date_iso(filters.get('to_date'))
        spio_id = safe_int(filters.get('spio_id'), 0)

        if slug in ('status_report', 'response_report', 'asgio_detail_report') and spio_id:
            where, p = ["D.fk_spioID = ?"], [spio_id]
            if from_dt: where.append("M.ReceivedDate >= ?"); p.append(from_dt)
            if to_dt: where.append("M.ReceivedDate <= ?"); p.append(to_dt)
            rows = DB.fetch_all(f"""
                SELECT TOP 400 ISNULL(M.RTI_Code,'') AS code, ISNULL(M.ApplicantName,'') AS app,
                       ISNULL(S.SPIO_Name,'-') AS spio,
                       ISNULL(CONVERT(VARCHAR(10), M.ReceivedDate, 103), '-') AS rdt,
                       ISNULL(CONVERT(VARCHAR(10), D.ResponseDate, 103), 'Pending') AS resp_dt,
                       ISNULL(D.Remarks, '') AS rem
                FROM RTI_ApplicationInfo_Dtl D
                INNER JOIN RTI_ApplicationInfo_Mst M ON D.fk_RtiID = M.pk_RtiId
                LEFT JOIN RTI_SPIO_Master S ON D.fk_spioID = S.Pk_spioid
                WHERE {' AND '.join(where)} ORDER BY M.pk_RtiId DESC
            """, p)
            return ['S.No.', 'RTI No.', 'Applicant Name', 'SPIO / PIO', 'Received Date', 'Response Date', 'Remarks'], \
                   [[i, r['code'], r['app'], r['spio'], r['rdt'], r['resp_dt'], r['rem']] for i, r in enumerate(rows, 1)]

        if slug in ('monitoring_report', 'quarterly_report', 'annual_report'):
            where, p = ["ISNULL(M.isDeleted, 0) = 0"], []
            if from_dt: where.append("M.ReceivedDate >= ?"); p.append(from_dt)
            if to_dt: where.append("M.ReceivedDate <= ?"); p.append(to_dt)
            rows = DB.fetch_all(f"""
                SELECT YEAR(M.ReceivedDate) AS yr, MONTH(M.ReceivedDate) AS mo,
                       COUNT(*) AS received,
                       SUM(CASE WHEN M.ResponseDate IS NOT NULL THEN 1 ELSE 0 END) AS disposed,
                       SUM(CASE WHEN M.ResponseDate IS NULL AND ISNULL(M.isPTransfer,0)=0 THEN 1 ELSE 0 END) AS pending,
                       SUM(CASE WHEN ISNULL(M.isPTransfer,0)=1 THEN 1 ELSE 0 END) AS transferred,
                       SUM(CASE WHEN ISNULL(M.isBPL,0)=1 THEN 1 ELSE 0 END) AS bpl_cnt
                FROM RTI_ApplicationInfo_Mst M
                WHERE {' AND '.join(where)} AND M.ReceivedDate IS NOT NULL
                GROUP BY YEAR(M.ReceivedDate), MONTH(M.ReceivedDate)
                ORDER BY yr DESC, mo DESC
            """, p)
            return ['S.No.', 'Year', 'Month', 'Received', 'Disposed / Responded', 'Pending', 'Transferred', 'BPL'], \
                   [[i, r['yr'], r['mo'], r['received'], r['disposed'], r['pending'], r['transferred'], r['bpl_cnt']] for i, r in enumerate(rows, 1)]

        # Default detailed RTI register (Applicant, Received, Status, Detail)
        where, p = ["ISNULL(M.isDeleted, 0) = 0"], []
        if from_dt: where.append("M.ReceivedDate >= ?"); p.append(from_dt)
        if to_dt: where.append("M.ReceivedDate <= ?"); p.append(to_dt)
        rows = DB.fetch_all(f"""
            SELECT TOP 500 ISNULL(M.RTI_Code,'') AS code, ISNULL(M.ApplicantName,'') AS app,
                   ISNULL(M.MobileNo,'') AS mob, ISNULL(M.Place,'') AS place,
                   ISNULL(CONVERT(VARCHAR(10), M.ReceivedDate, 103), '-') AS rdt,
                   ISNULL(CONVERT(VARCHAR(10), M.DueDate, 103), '-') AS ddt,
                   ISNULL(CONVERT(VARCHAR(10), M.ResponseDate, 103), 'Pending') AS resp_dt,
                   CASE WHEN ISNULL(M.isBPL,0)=1 THEN 'Yes' ELSE 'No' END AS bpl
            FROM RTI_ApplicationInfo_Mst M
            WHERE {' AND '.join(where)} ORDER BY M.pk_RtiId DESC
        """, p)
        return ['S.No.', 'RTI No.', 'Applicant Name', 'Mobile', 'Place', 'Received Date', 'Due Date', 'Response Date', 'BPL'], \
               [[i, r['code'], r['app'], r['mob'], r['place'], r['rdt'], r['ddt'], r['resp_dt'], r['bpl']] for i, r in enumerate(rows, 1)]
