"""
Extended User Management (UMM — Module 30) Models.
100% parameterized SQL against real HAU_Client_Backup tables + OWASP-compliant helpers.
"""
import secrets
import string
from datetime import datetime

from app.db import DB
from app.security import (
    date_id_15,
    next_prefixed_id,
    safe_date_iso,
    safe_int,
    safe_str,
)


class PasswordPolicyModel:
    """Live table: UM_PasswordPilicy_Config"""

    DEFAULT_POLICY = {
        'Pk_ConfigId': None,
        'MinLength': 8,
        'MinUpperCaseChar': 1,
        'MinNumericChar': 1,
        'MinSpecialChar': 1,
        'Allow_Pass_equal_userid': 0,
    }

    @staticmethod
    def get_policy():
        row = DB.fetch_one(
            "SELECT TOP 1 Pk_ConfigId, MinLength, MinUpperCaseChar, MinNumericChar, "
            "MinSpecialChar, Allow_Pass_equal_userid "
            "FROM UM_PasswordPilicy_Config ORDER BY Pk_ConfigId DESC"
        )
        if not row:
            return dict(PasswordPolicyModel.DEFAULT_POLICY)
        return {
            'Pk_ConfigId': row.get('Pk_ConfigId'),
            'MinLength': safe_int(row.get('MinLength'), 8, 4, 64),
            'MinUpperCaseChar': 1 if row.get('MinUpperCaseChar') else 0,
            'MinNumericChar': 1 if row.get('MinNumericChar') else 0,
            'MinSpecialChar': 1 if row.get('MinSpecialChar') else 0,
            'Allow_Pass_equal_userid': 1 if row.get('Allow_Pass_equal_userid') else 0,
        }

    @staticmethod
    def save_policy(min_length, req_upper, req_numeric, req_special, allow_equal):
        min_len = safe_int(min_length, 8, 4, 64)
        u = 1 if req_upper else 0
        n = 1 if req_numeric else 0
        s = 1 if req_special else 0
        eq = 1 if allow_equal else 0

        existing = DB.fetch_one(
            "SELECT TOP 1 Pk_ConfigId FROM UM_PasswordPilicy_Config ORDER BY Pk_ConfigId DESC"
        )
        if existing:
            DB.execute(
                "UPDATE UM_PasswordPilicy_Config "
                "SET MinLength = ?, MinUpperCaseChar = ?, MinNumericChar = ?, "
                "    MinSpecialChar = ?, Allow_Pass_equal_userid = ? "
                "WHERE Pk_ConfigId = ?",
                [min_len, u, n, s, eq, existing['Pk_ConfigId']],
            )
        else:
            DB.execute(
                "INSERT INTO UM_PasswordPilicy_Config "
                "(MinLength, MinUpperCaseChar, MinNumericChar, MinSpecialChar, Allow_Pass_equal_userid) "
                "VALUES (?, ?, ?, ?, ?)",
                [min_len, u, n, s, eq],
            )
        return PasswordPolicyModel.get_policy()

    @staticmethod
    def validate_password(password, login_id=''):
        """Validate a password against UM_PasswordPilicy_Config. Returns list of error messages."""
        policy = PasswordPolicyModel.get_policy()
        pwd = str(password or '')
        errors = []
        if len(pwd) < policy['MinLength']:
            errors.append(f"Password must be at least {policy['MinLength']} characters long.")
        if policy['MinUpperCaseChar'] and not any(c.isupper() for c in pwd):
            errors.append("Password must contain at least one uppercase letter (A-Z).")
        if policy['MinNumericChar'] and not any(c.isdigit() for c in pwd):
            errors.append("Password must contain at least one numeric digit (0-9).")
        if policy['MinSpecialChar'] and not any(not c.isalnum() for c in pwd):
            errors.append("Password must contain at least one special character (e.g. @, #, $, !).")
        if not policy['Allow_Pass_equal_userid'] and login_id:
            if pwd.strip().lower() == str(login_id).strip().lower():
                errors.append("Password cannot be equal to the User ID.")
        return errors

    @staticmethod
    def generate_compliant_password(login_id=''):
        """Generate a cryptographically random password satisfying active UM_PasswordPilicy_Config."""
        policy = PasswordPolicyModel.get_policy()
        target_len = max(policy['MinLength'], 10)
        specials = '@#$%&*!'
        uppers = 'ABCDEFGHJKLMNPQRSTUVWXYZ'
        lowers = 'abcdefghijkmnopqrstuvwxyz'
        digits = '23456789'

        for _ in range(10):
            chars = [
                secrets.choice(uppers),
                secrets.choice(lowers),
                secrets.choice(digits),
                secrets.choice(specials),
            ]
            pool = uppers + lowers + digits + specials
            while len(chars) < target_len:
                chars.append(secrets.choice(pool))
            secrets.SystemRandom().shuffle(chars)
            candidate = ''.join(chars)
            if not PasswordPolicyModel.validate_password(candidate, login_id):
                return candidate
        return 'Hau@' + secrets.token_hex(4)


class DatabaseBackupModel:
    """
    OWASP-safe Database Backup & Audit Snapshot Utility (Comm_DbOperations.aspx parity).
    Never executes user-supplied OS file paths or raw BACKUP DATABASE TO DISK strings.
    Provides live SQL Server health/backup history & downloadable schema/UMM metadata snapshot.
    """

    @staticmethod
    def get_db_summary():
        db_name = DB.fetch_scalar("SELECT DB_NAME()") or 'HAU_Client_Backup'
        table_count = DB.fetch_scalar("SELECT COUNT(*) FROM INFORMATION_SCHEMA.TABLES WHERE TABLE_TYPE = 'BASE TABLE'") or 0
        size_mb = DB.fetch_scalar(
            "SELECT CAST(SUM(size) * 8.0 / 1024 AS DECIMAL(12, 2)) FROM sys.database_files"
        ) or 0
        users_count = DB.fetch_scalar("SELECT COUNT(*) FROM UM_Users_Mst WHERE active = 1") or 0
        modules_count = DB.fetch_scalar("SELECT COUNT(*) FROM UM_Module_Mst WHERE active = 1") or 0
        pages_count = DB.fetch_scalar("SELECT COUNT(*) FROM UM_WebPage_Mst WHERE ISNULL(activestatus, 1) = 1") or 0
        logs_count = DB.fetch_scalar("SELECT COUNT(*) FROM UM_UserLoginLog") or 0
        return {
            'db_name': db_name,
            'table_count': int(table_count),
            'size_mb': float(size_mb),
            'active_users': int(users_count),
            'active_modules': int(modules_count),
            'active_pages': int(pages_count),
            'login_logs': int(logs_count),
            'server_time': datetime.now().strftime('%d/%m/%Y %H:%M:%S'),
        }

    @staticmethod
    def get_backup_history(limit=15):
        lim = safe_int(limit, 15, 1, 50)
        try:
            return DB.fetch_all(
                f"""
                SELECT TOP {lim}
                    database_name,
                    CASE type
                        WHEN 'D' THEN 'Full Database'
                        WHEN 'I' THEN 'Differential'
                        WHEN 'L' THEN 'Transaction Log'
                        ELSE type
                    END AS backup_type,
                    backup_start_date,
                    backup_finish_date,
                    CAST(backup_size / 1048576.0 AS DECIMAL(12, 2)) AS size_mb,
                    user_name
                FROM msdb.dbo.backupset
                WHERE database_name = DB_NAME()
                ORDER BY backup_finish_date DESC
                """
            )
        except Exception:
            return []

    @staticmethod
    def build_metadata_snapshot(target='ERP'):
        """Build a clean read-only JSON/dict configuration backup snapshot (no credentials!)."""
        target_clean = 'Portal' if str(target).strip().lower() == 'portal' else 'ERP'
        summary = DatabaseBackupModel.get_db_summary()
        modules = DB.fetch_all(
            "SELECT pk_moduleId, modulename, active, moduletype, mappedalias "
            "FROM UM_Module_Mst ORDER BY pk_moduleId"
        )
        roles = DB.fetch_all(
            "SELECT pk_roleId, rolename, mappedalias, fk_rolelevelId, remarks "
            "FROM UM_Role_Mst ORDER BY pk_roleId"
        )
        locations = DB.fetch_all(
            "SELECT pk_locid, locname, locationAlias, fk_officeid, fk_districid "
            "FROM Location_Mst ORDER BY locname"
        )
        fin_years = DB.fetch_all(
            "SELECT pk_finid, CONVERT(varchar(10), date1, 120) AS date1, "
            "CONVERT(varchar(10), date2, 120) AS date2, active, orderno "
            "FROM SAL_Financial_Year ORDER BY date1 DESC"
        )
        policy = PasswordPolicyModel.get_policy()
        top_tables = DB.fetch_all(
            """
            SELECT TOP 50 t.name AS table_name, SUM(p.rows) AS row_count
            FROM sys.tables t
            INNER JOIN sys.partitions p ON t.object_id = p.object_id AND p.index_id IN (0, 1)
            GROUP BY t.name
            ORDER BY SUM(p.rows) DESC
            """
        )
        return {
            'snapshot_type': target_clean,
            'generated_at': datetime.now().isoformat(timespec='seconds'),
            'database_summary': summary,
            'password_policy': policy,
            'modules': modules,
            'roles': roles,
            'locations': locations,
            'financial_years': fin_years,
            'top_tables_by_rows': top_tables,
        }


class SchemeMasterModel:
    """Live table: LRS_Scheme_Mst (Farms/Plants > Scheme Master)."""

    @staticmethod
    def get_fund_types():
        return DB.fetch_all(
            "SELECT pk_fundid AS id, fundtype AS name FROM fundtype_master ORDER BY fundtype"
        )

    @staticmethod
    def get_modules():
        return DB.fetch_all(
            "SELECT pk_moduleId AS id, modulename AS name FROM UM_Module_Mst WHERE active = 1 ORDER BY modulename"
        )

    @staticmethod
    def list_schemes(search_name='', module_id=None, page=1, per_page=10):
        page = safe_int(page, 1, 1, 10000)
        per_page = safe_int(per_page, 10, 5, 100)
        where = ["1=1"]
        params = []
        if search_name:
            where.append("(S.schemename LIKE ? OR S.fundingagency LIKE ? OR S.prefix LIKE ?)")
            like = f"%{safe_str(search_name, 100)}%"
            params.extend([like, like, like])
        if module_id and str(module_id).isdigit():
            where.append("S.fk_moduleId = ?")
            params.append(int(module_id))

        where_sql = " AND ".join(where)
        total = DB.fetch_scalar(f"SELECT COUNT(*) FROM LRS_Scheme_Mst S WHERE {where_sql}", params) or 0
        total_pages = max(1, (total + per_page - 1) // per_page)
        page = min(page, total_pages)
        offset = (page - 1) * per_page

        rows = DB.fetch_all(
            f"""
            SELECT S.pk_schemeid AS id, S.schemename, S.startdate, S.enddate,
                   S.fundingagency, S.fk_anc, S.fk_fundtypeid, F.fundtype AS fund_type_name,
                   S.prefix, S.isactive, S.remarks, S.fk_moduleId, M.modulename AS module_name
            FROM LRS_Scheme_Mst S
            LEFT JOIN fundtype_master F ON S.fk_fundtypeid = F.pk_fundid
            LEFT JOIN UM_Module_Mst M ON S.fk_moduleId = M.pk_moduleId
            WHERE {where_sql}
            ORDER BY S.pk_schemeid DESC
            OFFSET ? ROWS FETCH NEXT ? ROWS ONLY
            """,
            params + [offset, per_page],
        )
        pagination = {
            'page': page,
            'per_page': per_page,
            'total': int(total),
            'total_pages': total_pages,
            'has_prev': page > 1,
            'has_next': page < total_pages,
        }
        return rows, pagination

    @staticmethod
    def get_scheme(pk):
        sid = safe_int(pk, 0, 1)
        if not sid:
            return None
        row = DB.fetch_one("SELECT * FROM LRS_Scheme_Mst WHERE pk_schemeid = ?", [sid])
        if row:
            if row.get('startdate') and hasattr(row['startdate'], 'strftime'):
                row['startdate_iso'] = row['startdate'].strftime('%Y-%m-%d')
            if row.get('enddate') and hasattr(row['enddate'], 'strftime'):
                row['enddate_iso'] = row['enddate'].strftime('%Y-%m-%d')
        return row

    @staticmethod
    def save_scheme(data, actor_user_id):
        edit_id = safe_int(data.get('edit_id'), 0, 0)
        schemename = safe_str(data.get('schemename'), 200)
        if not schemename:
            raise ValueError("Scheme Name is required.")
        startdate = safe_date_iso(data.get('startdate'))
        enddate = safe_date_iso(data.get('enddate'))
        if not startdate or not enddate:
            raise ValueError("Valid Start Date and End Date are required.")
        if startdate > enddate:
            raise ValueError("End Date must be on or after Start Date.")

        fund_type_id = safe_str(data.get('fk_fundtypeid'), 15)
        if not fund_type_id:
            raise ValueError("Fund Type is required.")
        prefix = safe_str(data.get('prefix'), 2).upper()
        if not prefix:
            prefix = schemename[:2].upper()

        fundingagency = safe_str(data.get('fundingagency'), 200)
        fk_anc = safe_int(data.get('fk_anc'), 1, 0, 999999)
        isactive = 1 if data.get('isactive') else 0
        remarks = safe_str(data.get('remarks'), 200)
        fk_module = safe_int(data.get('fk_moduleId'), 0, 0) or None
        dt_id = date_id_15()
        actor = safe_str(actor_user_id, 15)

        if edit_id:
            DB.execute(
                """
                UPDATE LRS_Scheme_Mst
                SET schemename = ?, startdate = ?, enddate = ?, fundingagency = ?,
                    fk_anc = ?, fk_fundtypeid = ?, prefix = ?, isactive = ?,
                    remarks = ?, fk_moduleId = ?, fk_updUserID = ?, fk_updDateID = ?
                WHERE pk_schemeid = ?
                """,
                [
                    schemename, startdate, enddate, fundingagency,
                    fk_anc, fund_type_id, prefix, isactive,
                    remarks, fk_module, actor, dt_id, edit_id,
                ],
            )
            return 'updated'

        DB.execute(
            """
            INSERT INTO LRS_Scheme_Mst
                (schemename, startdate, enddate, fundingagency, fk_anc, fk_fundtypeid,
                 prefix, isactive, remarks, fk_insUserID, fk_updUserID, fk_insDateID, fk_updDateID, fk_moduleId)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            [
                schemename, startdate, enddate, fundingagency, fk_anc, fund_type_id,
                prefix, isactive, remarks, actor, actor, dt_id, dt_id, fk_module,
            ],
        )
        return 'saved'

    @staticmethod
    def delete_scheme(pk):
        sid = safe_int(pk, 0, 1)
        if not sid:
            raise ValueError("Invalid Scheme ID.")
        DB.execute("DELETE FROM LRS_Scheme_Mst WHERE pk_schemeid = ?", [sid])


class UserLocationSchemeMapModel:
    """Live table: LRS_UserLoc_SchemeMapping_Mst (Farms/Plants > User Location Scheme Map)."""

    @staticmethod
    def get_modules():
        return DB.fetch_all(
            "SELECT pk_moduleId AS id, modulename AS name FROM UM_Module_Mst WHERE active = 1 ORDER BY modulename"
        )

    @staticmethod
    def get_users():
        return DB.fetch_all(
            "SELECT pk_userId AS id, loginname, ISNULL(name, loginname) AS name "
            "FROM UM_Users_Mst WHERE active = 1 ORDER BY name, loginname"
        )

    @staticmethod
    def get_locations():
        return DB.fetch_all(
            "SELECT pk_locid AS id, locname AS name FROM Location_Mst ORDER BY locname"
        )

    @staticmethod
    def get_schemes(module_id=None):
        if module_id and str(module_id).isdigit():
            rows = DB.fetch_all(
                "SELECT pk_schemeid AS id, schemename AS name FROM LRS_Scheme_Mst "
                "WHERE isactive = 1 AND (fk_moduleId = ? OR fk_moduleId IS NULL) ORDER BY schemename",
                [int(module_id)],
            )
            if rows:
                return rows
        return DB.fetch_all(
            "SELECT pk_schemeid AS id, schemename AS name FROM LRS_Scheme_Mst WHERE isactive = 1 ORDER BY schemename"
        )

    @staticmethod
    def get_species(module_id=None):
        if module_id and str(module_id).isdigit():
            rows = DB.fetch_all(
                "SELECT pk_speciesid AS id, speciesname AS name FROM LRS_Species_Mst "
                "WHERE fk_moduleId = ? OR fk_moduleId IS NULL ORDER BY speciesname",
                [int(module_id)],
            )
            if rows:
                return rows
        return DB.fetch_all(
            "SELECT pk_speciesid AS id, speciesname AS name FROM LRS_Species_Mst ORDER BY speciesname"
        )

    @staticmethod
    def list_mappings(module_id=None, target_user_id=None, page=1, per_page=15):
        page = safe_int(page, 1, 1, 10000)
        per_page = safe_int(per_page, 15, 5, 100)
        where = ["1=1"]
        params = []
        if module_id and str(module_id).isdigit():
            where.append("M.fk_moduleId = ?")
            params.append(int(module_id))
        if target_user_id:
            where.append("M.fk_userid = ?")
            params.append(safe_str(target_user_id, 15))

        where_sql = " AND ".join(where)
        total = DB.fetch_scalar(
            f"SELECT COUNT(*) FROM LRS_UserLoc_SchemeMapping_Mst M WHERE {where_sql}", params
        ) or 0
        total_pages = max(1, (total + per_page - 1) // per_page)
        page = min(page, total_pages)
        offset = (page - 1) * per_page

        rows = DB.fetch_all(
            f"""
            SELECT M.pk_userlocschemeid AS id, M.fk_userid,
                   ISNULL(U.name, U.loginname) AS user_name, U.loginname,
                   M.fk_locid, L.locname AS loc_name,
                   M.fk_schemeid, S.schemename AS scheme_name,
                   M.fk_moduleId, MOD.modulename AS module_name,
                   M.fk_speciesid, SP.speciesname AS species_name,
                   M.remarks
            FROM LRS_UserLoc_SchemeMapping_Mst M
            LEFT JOIN UM_Users_Mst U ON M.fk_userid = U.pk_userId
            LEFT JOIN Location_Mst L ON M.fk_locid = L.pk_locid
            LEFT JOIN LRS_Scheme_Mst S ON M.fk_schemeid = S.pk_schemeid
            LEFT JOIN UM_Module_Mst MOD ON M.fk_moduleId = MOD.pk_moduleId
            LEFT JOIN LRS_Species_Mst SP ON M.fk_speciesid = SP.pk_speciesid
            WHERE {where_sql}
            ORDER BY M.pk_userlocschemeid DESC
            OFFSET ? ROWS FETCH NEXT ? ROWS ONLY
            """,
            params + [offset, per_page],
        )
        pagination = {
            'page': page,
            'per_page': per_page,
            'total': int(total),
            'total_pages': total_pages,
            'has_prev': page > 1,
            'has_next': page < total_pages,
        }
        return rows, pagination

    @staticmethod
    def save_mappings(module_id, target_user_id, loc_ids, scheme_id, species_id, remarks, actor_user_id):
        mod = safe_int(module_id, 0, 1)
        uid = safe_str(target_user_id, 15)
        sid = safe_int(scheme_id, 0, 1)
        sp_id = safe_int(species_id, 0, 0) or None
        rem = safe_str(remarks, 200)
        actor = safe_str(actor_user_id, 15)
        dt_id = date_id_15()

        if not mod:
            raise ValueError("Module Name is required.")
        if not uid:
            raise ValueError("User is required.")
        if not loc_ids:
            raise ValueError("Please select at least one Location.")
        if not sid:
            raise ValueError("Scheme is required.")

        saved_count = 0
        for raw_loc in loc_ids:
            loc = safe_str(raw_loc, 15)
            if not loc:
                continue
            exists = DB.fetch_one(
                "SELECT pk_userlocschemeid FROM LRS_UserLoc_SchemeMapping_Mst "
                "WHERE fk_userid = ? AND fk_locid = ? AND fk_schemeid = ? AND ISNULL(fk_moduleId, 0) = ?",
                [uid, loc, sid, mod],
            )
            if exists:
                DB.execute(
                    "UPDATE LRS_UserLoc_SchemeMapping_Mst "
                    "SET remarks = ?, fk_speciesid = ?, fk_updUserID = ?, fk_updDateID = ? "
                    "WHERE pk_userlocschemeid = ?",
                    [rem, sp_id, actor, dt_id, exists['pk_userlocschemeid']],
                )
            else:
                DB.execute(
                    """
                    INSERT INTO LRS_UserLoc_SchemeMapping_Mst
                        (fk_userid, fk_locid, fk_schemeid, remarks,
                         fk_insUserID, fk_updUserID, fk_insDateID, fk_updDateID, fk_moduleId, fk_speciesid)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    [uid, loc, sid, rem, actor, actor, dt_id, dt_id, mod, sp_id],
                )
            saved_count += 1
        return saved_count

    @staticmethod
    def delete_mapping(pk):
        mid = safe_int(pk, 0, 1)
        if not mid:
            raise ValueError("Invalid mapping ID.")
        DB.execute("DELETE FROM LRS_UserLoc_SchemeMapping_Mst WHERE pk_userlocschemeid = ?", [mid])


class UmmFinancialYearModel:
    """
    Live tables:
      - Financial Year Master (LRS_FinYear_Mst.aspx) -> LRS_FinYear_Mst
      - Change Financial Year (LRS_Change_FinancialYear.aspx) -> SAL_Financial_Year
    """

    @staticmethod
    def list_lrs_fin_years():
        return DB.fetch_all(
            """
            SELECT pk_finyearid AS id, datefrom, dateto, ISNULL(isactive, 0) AS isactive
            FROM LRS_FinYear_Mst
            ORDER BY datefrom DESC
            """
        )

    @staticmethod
    def get_lrs_fin_year(pk):
        fid = safe_str(pk, 15)
        if not fid:
            return None
        row = DB.fetch_one(
            "SELECT pk_finyearid AS id, datefrom, dateto, ISNULL(isactive, 0) AS isactive "
            "FROM LRS_FinYear_Mst WHERE pk_finyearid = ?",
            [fid],
        )
        if row:
            if row.get('datefrom') and hasattr(row['datefrom'], 'strftime'):
                row['datefrom_iso'] = row['datefrom'].strftime('%Y-%m-%d')
                row['start_year'] = row['datefrom'].year
            if row.get('dateto') and hasattr(row['dateto'], 'strftime'):
                row['dateto_iso'] = row['dateto'].strftime('%Y-%m-%d')
        return row

    @staticmethod
    def save_lrs_fin_year(data, actor_user_id):
        edit_id = safe_str(data.get('edit_id'), 15)
        datefrom = safe_date_iso(data.get('datefrom'))
        dateto = safe_date_iso(data.get('dateto'))
        if not datefrom or not dateto:
            year_val = safe_int(data.get('year'), 0, 1980, 2100)
            if year_val:
                datefrom = f"{year_val}-04-01"
                dateto = f"{year_val + 1}-03-31"
        if not datefrom or not dateto:
            raise ValueError("Valid From Date and To Date are required.")
        if datefrom >= dateto:
            raise ValueError("To Date must be after From Date.")

        actor = safe_str(actor_user_id, 15)
        dt_id = date_id_15()

        if edit_id:
            DB.execute(
                """
                UPDATE LRS_FinYear_Mst
                SET datefrom = ?, dateto = ?, fk_updUserID = ?, fk_updDateID = ?
                WHERE pk_finyearid = ?
                """,
                [datefrom, dateto, actor, dt_id, edit_id],
            )
            return 'updated'

        dup = DB.fetch_one(
            "SELECT pk_finyearid FROM LRS_FinYear_Mst WHERE CAST(datefrom AS DATE) = ? AND CAST(dateto AS DATE) = ?",
            [datefrom, dateto],
        )
        if dup:
            raise ValueError("This Financial Year already exists.")

        new_id = next_prefixed_id('LRS_FinYear_Mst', 'pk_finyearid', 'CO-')
        DB.execute(
            """
            INSERT INTO LRS_FinYear_Mst
                (pk_finyearid, datefrom, dateto, isactive, fk_insUserID, fk_updUserID, fk_insDateID, fk_updDateID)
            VALUES (?, ?, ?, 0, ?, ?, ?, ?)
            """,
            [new_id, datefrom, dateto, actor, actor, dt_id, dt_id],
        )
        return 'saved'

    @staticmethod
    def set_active_lrs_fin_year(pk, actor_user_id):
        fid = safe_str(pk, 15)
        if not fid:
            raise ValueError("Please select a Financial Year.")
        exists = DB.fetch_one("SELECT pk_finyearid FROM LRS_FinYear_Mst WHERE pk_finyearid = ?", [fid])
        if not exists:
            raise ValueError("Selected Financial Year not found.")
        actor = safe_str(actor_user_id, 15)
        dt_id = date_id_15()
        DB.execute("UPDATE LRS_FinYear_Mst SET isactive = 0")
        DB.execute(
            "UPDATE LRS_FinYear_Mst SET isactive = 1, fk_updUserID = ?, fk_updDateID = ? WHERE pk_finyearid = ?",
            [actor, dt_id, fid],
        )

    @staticmethod
    def delete_lrs_fin_year(pk):
        fid = safe_str(pk, 15)
        if not fid:
            raise ValueError("Invalid Financial Year ID.")
        row = DB.fetch_one("SELECT isactive FROM LRS_FinYear_Mst WHERE pk_finyearid = ?", [fid])
        if not row:
            raise ValueError("Financial Year record not found.")
        if row.get('isactive'):
            raise ValueError("Cannot delete the currently active Financial Year.")
        DB.execute("DELETE FROM LRS_FinYear_Mst WHERE pk_finyearid = ?", [fid])

    @staticmethod
    def list_sal_fin_years():
        return DB.fetch_all(
            """
            SELECT pk_finid AS id, date1, date2, Lyear, active, orderno
            FROM SAL_Financial_Year
            ORDER BY date1 DESC
            """
        )

    @staticmethod
    def get_active_sal_fin_year():
        return DB.fetch_one(
            "SELECT TOP 1 pk_finid AS id, date1, date2, Lyear, active "
            "FROM SAL_Financial_Year WHERE active = 'Y' ORDER BY date1 DESC"
        )

    @staticmethod
    def set_active_sal_fin_year(pk_finid, actor_user_id):
        fid = safe_str(pk_finid, 15)
        if not fid:
            raise ValueError("Please select a Financial Year.")
        exists = DB.fetch_one("SELECT pk_finid FROM SAL_Financial_Year WHERE pk_finid = ?", [fid])
        if not exists:
            raise ValueError("Selected Financial Year does not exist.")
        actor = safe_str(actor_user_id, 15)
        dt_id = date_id_15()
        DB.execute("UPDATE SAL_Financial_Year SET active = 'N' WHERE active = 'Y'")
        DB.execute(
            "UPDATE SAL_Financial_Year SET active = 'Y', fk_updUserID = ?, fk_updDateID = ? WHERE pk_finid = ?",
            [actor, dt_id, fid],
        )
