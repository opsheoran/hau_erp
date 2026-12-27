from __future__ import annotations

from datetime import datetime
from typing import Any, Dict, List, Optional, Tuple

from app.db import DB


def _parse_date(value: Optional[str]) -> Optional[str]:
    if not value:
        return None
    s = str(value).strip()
    if not s:
        return None

    for fmt in ("%Y-%m-%d", "%d/%m/%Y"):
        try:
            return datetime.strptime(s, fmt).strftime("%Y-%m-%d")
        except Exception:
            pass
    return None


class AppointingAuthorityModel:
    TABLE = "SAL_Appointing_Authority"
    _cols_cache: Optional[set] = None

    @staticmethod
    def _cols() -> set:
        if AppointingAuthorityModel._cols_cache is not None:
            return AppointingAuthorityModel._cols_cache
        try:
            rows = DB.fetch_all(
                "SELECT COLUMN_NAME FROM INFORMATION_SCHEMA.COLUMNS WHERE TABLE_NAME = ?",
                [AppointingAuthorityModel.TABLE],
            )
            AppointingAuthorityModel._cols_cache = {str(r["COLUMN_NAME"]).lower() for r in rows}
        except Exception:
            AppointingAuthorityModel._cols_cache = set()
        return AppointingAuthorityModel._cols_cache

    @staticmethod
    def _pk_col() -> str:
        cols = AppointingAuthorityModel._cols()
        # Common live column name
        if "pk_authid" in cols:
            return "Pk_AuthId"
        # Fallback
        return "Pk_AuthId"

    @staticmethod
    def _audit_fields(user_id: Any, mode: str) -> Dict[str, Any]:
        cols = AppointingAuthorityModel._cols()
        fields: Dict[str, Any] = {}

        if mode == "insert":
            if "fk_insuserid" in cols:
                fields["fk_insUserID"] = user_id
            if "fk_insdateid" in cols:
                fields["fk_insDateID"] = "GETDATE()"
            if "insertuserid" in cols:
                fields["InsertUserId"] = user_id
            if "insertdate" in cols:
                fields["InsertDate"] = "GETDATE()"

        if "fk_upduserid" in cols:
            fields["fk_updUserID"] = user_id
        if "fk_upddateid" in cols:
            fields["fk_updDateID"] = "GETDATE()"
        if "updateuserid" in cols:
            fields["UpdateUserId"] = user_id
        if "updatedate" in cols:
            fields["UpdateDate"] = "GETDATE()"

        return fields

    @staticmethod
    def _build_insert_sql(fields: Dict[str, Any]) -> Tuple[str, List[Any]]:
        col_names: List[str] = []
        placeholders: List[str] = []
        params: List[Any] = []

        for col, value in fields.items():
            if value is None:
                continue
            col_names.append(f"[{col}]")
            if isinstance(value, str) and value.upper() == "GETDATE()":
                placeholders.append("GETDATE()")
            else:
                placeholders.append("?")
                params.append(value)

        sql = f"INSERT INTO {AppointingAuthorityModel.TABLE} ({', '.join(col_names)}) VALUES ({', '.join(placeholders)})"
        return sql, params

    @staticmethod
    def _build_update_sql(pk_col: str, pk_val: Any, fields: Dict[str, Any]) -> Tuple[str, List[Any]]:
        sets: List[str] = []
        params: List[Any] = []

        for col, value in fields.items():
            if value is None:
                continue
            if isinstance(value, str) and value.upper() == "GETDATE()":
                sets.append(f"[{col}] = GETDATE()")
            else:
                sets.append(f"[{col}] = ?")
                params.append(value)

        sql = f"UPDATE {AppointingAuthorityModel.TABLE} SET {', '.join(sets)} WHERE [{pk_col}] = ?"
        params.append(pk_val)
        return sql, params

    @staticmethod
    def get_by_id(auth_id: Any) -> Optional[Dict[str, Any]]:
        pk = AppointingAuthorityModel._pk_col()
        try:
            return DB.fetch_one(f"SELECT * FROM {AppointingAuthorityModel.TABLE} WHERE [{pk}] = ?", [auth_id])
        except Exception:
            return None

    @staticmethod
    def delete(auth_id: Any) -> None:
        pk = AppointingAuthorityModel._pk_col()
        DB.execute(f"DELETE FROM {AppointingAuthorityModel.TABLE} WHERE [{pk}] = ?", [auth_id])

    @staticmethod
    def list_records(status: Optional[str] = None, limit: int = 200) -> List[Dict[str, Any]]:
        where = ""
        params: List[Any] = []
        if status:
            where = " WHERE A.Status = ?"
            params.append(status)

        top = max(1, min(int(limit or 200), 500))
        pk = AppointingAuthorityModel._pk_col()
        query = f"""
            SELECT TOP {top}
                A.[{pk}] as auth_id,
                A.fk_EmpId,
                A.OrderNo,
                CONVERT(varchar, A.OrderDate, 103) as order_date_fmt,
                CONVERT(varchar, A.RelievingDate, 103) as relieving_date_fmt,
                CONVERT(varchar, A.ApproveDate, 103) as approve_date_fmt,
                A.EmpCode,
                E.empname,
                DS.designation,
                ISNULL(ODP.description, DP.description) as dept_name,
                NDP.description as new_dept_name,
                A.Status,
                A.Remarks
            FROM {AppointingAuthorityModel.TABLE} A
            LEFT JOIN SAL_Employee_Mst E ON A.fk_EmpId = E.pk_empid
            LEFT JOIN SAL_Designation_Mst DS ON ISNULL(E.fk_desgid, A.Old_fk_desgid) = DS.pk_desgid
            LEFT JOIN Department_Mst ODP ON A.Old_fk_deptid = ODP.pk_deptid
            LEFT JOIN Department_Mst DP ON E.fk_deptid = DP.pk_deptid
            LEFT JOIN Department_Mst NDP ON A.New_fk_deptid = NDP.pk_deptid
            {where}
            ORDER BY A.[{pk}] ASC
        """
        try:
            return DB.fetch_all(query, params)
        except Exception:
            return []

    @staticmethod
    def save(form: Dict[str, Any], user_id: Any) -> None:
        cols = AppointingAuthorityModel._cols()
        pk = AppointingAuthorityModel._pk_col()
        auth_id = str(form.get("auth_id") or "").strip()

        fields: Dict[str, Any] = {}

        if "fk_empid" in cols:
            fields["fk_EmpId"] = form.get("emp_id")
        if "empcode" in cols:
            fields["EmpCode"] = form.get("emp_code")
        if "orderno" in cols:
            fields["OrderNo"] = form.get("order_no")
        if "orderdate" in cols:
            fields["OrderDate"] = _parse_date(form.get("order_date"))
        if "status" in cols:
            fields["Status"] = form.get("status")
        if "remarks" in cols:
            fields["Remarks"] = form.get("remarks")

        mapping_pairs = [
            ("Old_fk_controllingid", "old_controlling"),
            ("New_fk_controllingid", "new_controlling"),
            ("Old_fk_ddoid", "old_ddo"),
            ("New_fk_ddoid", "new_ddo"),
            ("Old_fk_deptid", "old_dept"),
            ("New_fk_deptid", "new_dept"),
            ("Old_fk_sectionid", "old_section"),
            ("New_fk_sectionid", "new_section"),
            ("Old_fk_desgid", "old_desg"),
            ("New_fk_desgid", "new_desg"),
            ("Old_fk_fundid", "old_fund"),
            ("New_fk_fundid", "new_fund"),
            ("Old_fk_SubGroupId", "old_scheme_group"),
            ("New_fk_SubGroupId", "new_scheme_group"),
            ("Old_fk_anc", "old_scheme_code"),
            ("New_fk_anc", "new_scheme_code"),
            ("JoinDirectorId", "join_director_id"),
        ]
        for col, key in mapping_pairs:
            if col.lower() in cols:
                v = (form.get(key) or "").strip() if isinstance(form.get(key), str) else form.get(key)
                if v in ("", None):
                    continue
                if col.endswith("_anc"):
                    try:
                        v = int(v)
                    except Exception:
                        continue
                fields[col] = v

        if auth_id:
            fields.update(AppointingAuthorityModel._audit_fields(user_id, mode="update"))
            sql, params = AppointingAuthorityModel._build_update_sql(pk, auth_id, fields)
            DB.execute(sql, params)
        else:
            fields.update(AppointingAuthorityModel._audit_fields(user_id, mode="insert"))
            sql, params = AppointingAuthorityModel._build_insert_sql(fields)
            DB.execute(sql, params)

    @staticmethod
    def save_reliving(form: Dict[str, Any], user_id: Any) -> None:
        cols = AppointingAuthorityModel._cols()
        fields: Dict[str, Any] = {}

        if "fk_empid" in cols:
            fields["fk_EmpId"] = form.get("emp_id")
        if "empcode" in cols:
            fields["EmpCode"] = form.get("emp_code")
        if "status" in cols:
            fields["Status"] = form.get("status")
        if "relievingdate" in cols:
            fields["RelievingDate"] = _parse_date(form.get("relieving_date"))
        if "remarks" in cols:
            fields["Remarks"] = form.get("remarks")

        if "orderdate" in cols and form.get("order_date"):
            fields["OrderDate"] = _parse_date(form.get("order_date"))
        if "relievingby" in cols:
            fields["Relievingby"] = user_id

        mapping_pairs = [
            ("Old_fk_controllingid", "old_controlling"),
            ("New_fk_controllingid", "new_controlling"),
            ("Old_fk_ddoid", "old_ddo"),
            ("New_fk_ddoid", "new_ddo"),
            ("Old_fk_deptid", "old_dept"),
            ("New_fk_deptid", "new_dept"),
            ("Old_fk_sectionid", "old_section"),
            ("New_fk_sectionid", "new_section"),
            ("Old_fk_desgid", "old_desg"),
            ("New_fk_desgid", "new_desg"),
        ]
        for col, key in mapping_pairs:
            if col.lower() in cols:
                v = (form.get(key) or "").strip() if isinstance(form.get(key), str) else form.get(key)
                if v not in ("", None):
                    fields[col] = v

        fields.update(AppointingAuthorityModel._audit_fields(user_id, mode="insert"))
        sql, params = AppointingAuthorityModel._build_insert_sql(fields)
        DB.execute(sql, params)

    @staticmethod
    def set_approve_date(emp_id: Any, approve_date: Optional[str], user_id: Any) -> int:
        cols = AppointingAuthorityModel._cols()
        if "approvedate" not in cols:
            return 0

        pk = AppointingAuthorityModel._pk_col()
        row = DB.fetch_one(
            f"""
            SELECT TOP 1 [{pk}] as auth_id
            FROM {AppointingAuthorityModel.TABLE}
            WHERE fk_EmpId = ? AND ApproveDate IS NULL
            ORDER BY [{pk}] DESC
            """,
            [emp_id],
        )
        if not row:
            return 0

        fields: Dict[str, Any] = {"ApproveDate": _parse_date(approve_date)}
        if "joiningdate" in cols:
            fields["JoiningDate"] = _parse_date(approve_date)
        if "joinedby" in cols:
            fields["JoinedBy"] = user_id
        fields.update(AppointingAuthorityModel._audit_fields(user_id, mode="update"))
        sql, params = AppointingAuthorityModel._build_update_sql(pk, row["auth_id"], fields)
        return DB.execute(sql, params)


class NonTeachingPromotionModel:
    TABLE_VERIFY = "SAL_NonTeachingPromotionVerification_Mst"
    TABLE_APPROVAL = "sal_emp_NonteachersPromotion_Approval"
    TABLE_VC_APPROVAL = "sal_emp_NonteachersPromotion_Approval"

    TABLE_VERIFY_CANDIDATES = [
        "SAL_NonTeachingPromotionVerification_Mst",
        "SAL_NonTeachingEmpPromotion_Verification",
        "SAL_NonTeachingEmpPromotionVerification_Mst",
        "SAL_NonTeachingPromotionVerification",
    ]
    TABLE_APPROVAL_CANDIDATES = [
        "sal_emp_NonteachersPromotion_Approval",
        "SAL_NonTeachingVerificationList",
        "SAL_NonTeachingPromotionApproval_Mst",
        "SAL_NonTeachingEmpPromotion_Approval",
        "SAL_NonTeachingPromotion_Approval",
    ]
    TABLE_VC_APPROVAL_CANDIDATES = [
        "SAL_NonTeachingEmpPromotion_VCApproval",
        "SAL_NonTeachingEmpPromotionVCApproval_Mst",
        "SAL_NonTeachingPromotionVCApproval_Mst",
        "SAL_NonTeachingPromotion_VCApproval",
        "sal_emp_NonteachersPromotion_Approval",
    ]

    @staticmethod
    def _cols(table: str) -> List[str]:
        table_name = str(table or "").strip()
        if not table_name:
            return []
        # Strip any schema/db prefix and brackets.
        if "." in table_name:
            table_name = table_name.split(".")[-1]
        table_name = table_name.strip("[]")
        try:
            rows = DB.fetch_all(
                "SELECT COLUMN_NAME FROM INFORMATION_SCHEMA.COLUMNS WHERE UPPER(TABLE_NAME) = UPPER(?) ORDER BY ORDINAL_POSITION",
                [table_name],
            )
            cols = [str(r["COLUMN_NAME"]) for r in rows]
            if cols:
                return cols
        except Exception:
            pass

        # Fallback for DBs that restrict INFORMATION_SCHEMA.
        try:
            rows = DB.fetch_all(
                """
                SELECT c.name as COLUMN_NAME
                FROM sys.columns c
                INNER JOIN sys.objects o ON c.object_id = o.object_id
                WHERE o.name = ?
                ORDER BY c.column_id
                """,
                [table_name],
            )
            return [str(r["COLUMN_NAME"]) for r in rows]
        except Exception:
            return []

    @staticmethod
    def _pick_table(candidates: List[str], fallback: str) -> str:
        for t in candidates or []:
            try:
                if NonTeachingPromotionModel._cols(t):
                    return t
            except Exception:
                continue
        return fallback

    @staticmethod
    def _emp_join(table: str) -> Optional[Dict[str, str]]:
        cols = NonTeachingPromotionModel._cols(table)
        if not cols:
            return None

        cols_lc = {c.lower(): c for c in cols}

        # Prefer joining via employee id if present.
        for key in (
            "fk_empid",
            "fk_emp_id",
            "fk_emp",
            "empid",
            "emp_id",
            "fk_employeeid",
            "fk_employee_id",
            "employeeid",
            "employee_id",
        ):
            col = cols_lc.get(key)
            if col:
                return {"col": col, "mode": "empid"}

        # Fallback: some tables store employee code instead of pk_empid.
        for key in ("empcode", "emp_code", "employee_code", "employeecode"):
            col = cols_lc.get(key)
            if col:
                return {"col": col, "mode": "empcode"}

        return None

    @staticmethod
    def _emp_join_cols(table: str) -> List[str]:
        cols = NonTeachingPromotionModel._cols(table)
        if not cols:
            return []

        cols_lc = {c.lower(): c for c in cols}

        join_cols: List[str] = []

        for key in (
            "fk_empid",
            "fk_emp_id",
            "fk_emp",
            "empid",
            "emp_id",
            "fk_employeeid",
            "fk_employee_id",
            "employeeid",
            "employee_id",
        ):
            col = cols_lc.get(key)
            if col and col not in join_cols:
                join_cols.append(col)

        for key in (
            "empcode",
            "emp_code",
            "employee_code",
            "employeecode",
            "employeecode1",
            "employeecode2",
            "employeecod",
            "employee_code1",
            "employee_code2",
        ):
            col = cols_lc.get(key)
            if col and col not in join_cols:
                join_cols.append(col)

        return join_cols

    @staticmethod
    def _pk_col(table: str) -> Optional[str]:
        cols = NonTeachingPromotionModel._cols(table)
        for c in cols:
            lc = c.lower()
            if lc.startswith("pk_") or lc.startswith("pk"):
                return c
        return cols[0] if cols else None

    @staticmethod
    def _emp_fk_col(table: str) -> Optional[str]:
        cols = NonTeachingPromotionModel._cols(table)
        for cand in ("fk_empid", "fk_emp_id", "empid", "emp_id"):
            for c in cols:
                if c.lower() == cand:
                    return c
        return None

    @staticmethod
    def _status_col(table: str) -> Optional[str]:
        cols = NonTeachingPromotionModel._cols(table)
        for cand in ("status", "verifystatus", "approvalstatus", "recommendstatus"):
            for c in cols:
                if c.lower() == cand:
                    return c
        return None

    @staticmethod
    def list_verify(status: Optional[str] = None, limit: int = 100) -> List[Dict[str, Any]]:
        table = NonTeachingPromotionModel._pick_table(
            NonTeachingPromotionModel.TABLE_VERIFY_CANDIDATES,
            NonTeachingPromotionModel.TABLE_VERIFY,
        )
        pk = NonTeachingPromotionModel._pk_col(table)
        emp_join_cols = NonTeachingPromotionModel._emp_join_cols(table)
        status_col = NonTeachingPromotionModel._status_col(table)

        where = ""
        params: List[Any] = []
        if status and status_col:
            where = f" WHERE V.[{status_col}] = ?"
            params.append(status)

        top = max(1, min(int(limit or 100), 500))
        order = f" ORDER BY V.[{pk}] DESC" if pk else ""

        join = ""
        select_emp = ""
        if emp_join_cols:
            conds = []
            for c in emp_join_cols:
                val = f"LTRIM(RTRIM(TRY_CONVERT(varchar(50), V.[{c}])))"
                conds.append(
                    f"({val} = LTRIM(RTRIM(TRY_CONVERT(varchar(50), E.pk_empid))) OR {val} = LTRIM(RTRIM(E.empcode)))"
                )
            join = f" LEFT JOIN SAL_Employee_Mst E ON ({' OR '.join(conds)}) LEFT JOIN SAL_Designation_Mst DS ON E.fk_desgid = DS.pk_desgid LEFT JOIN Department_Mst DP ON E.fk_deptid = DP.pk_deptid"
            select_emp = ", E.pk_empid as emp_id, E.empcode as empcode, E.empname as empname, DS.designation as designation, DP.description as dept_name"

        q = f"SELECT TOP {top} V.*{select_emp} FROM {table} V{join}{where}{order}"
        try:
            return DB.fetch_all(q, params)
        except Exception:
            return []

    @staticmethod
    def set_verify_status(row_id: Any, status: str):
        if not row_id or not str(row_id).strip():
            return False, "warning", "No promotion verification record selected to submit."
        if not status or not str(status).strip():
            return False, "warning", "Please select a valid status."
        table = NonTeachingPromotionModel._pick_table(
            NonTeachingPromotionModel.TABLE_VERIFY_CANDIDATES,
            NonTeachingPromotionModel.TABLE_VERIFY,
        )
        pk = NonTeachingPromotionModel._pk_col(table)
        status_col = NonTeachingPromotionModel._status_col(table)
        if not pk or not status_col:
            return False, "danger", "Verification table schema not configured."
        existing = DB.fetch_one(f"SELECT [{pk}], [{status_col}] AS cur_st FROM {table} WHERE [{pk}] = ?", [row_id])
        if not existing:
            return False, "warning", "Promotion verification record not found."
        cur = str(existing.get("cur_st") or "").strip().lower()
        if cur == str(status).strip().lower():
            return False, "warning", f"Record is already marked as '{status}' — no changes made."
        DB.execute(f"UPDATE {table} SET [{status_col}] = ? WHERE [{pk}] = ?", [status, row_id])
        return True, "success", f"Verification status updated to '{status}' successfully."

    @staticmethod
    def list_approval(
        status: Optional[str] = None,
        limit: int = 100,
        table_override: Optional[str] = None,
    ) -> List[Dict[str, Any]]:
        table = table_override or NonTeachingPromotionModel._pick_table(
            NonTeachingPromotionModel.TABLE_APPROVAL_CANDIDATES,
            NonTeachingPromotionModel.TABLE_APPROVAL,
        )
        pk = NonTeachingPromotionModel._pk_col(table)
        status_col = NonTeachingPromotionModel._status_col(table)

        where = ""
        params: List[Any] = []
        if status and status_col:
            where = f" WHERE A.[{status_col}] = ?"
            params.append(status)

        top = max(1, min(int(limit or 100), 500))
        order = f" ORDER BY A.[{pk}] DESC" if pk else ""

        # Approval table typically points to verification rows via fk_VerId. Emp details live in verification.
        a_cols = {c.lower(): c for c in NonTeachingPromotionModel._cols(table)}
        fk_ver_col = None
        for cand in ("fk_verid", "fk_ver_id", "fk_verificationid", "fk_verification_id"):
            fk_ver_col = a_cols.get(cand)
            if fk_ver_col:
                break

        v_table = NonTeachingPromotionModel._pick_table(
            NonTeachingPromotionModel.TABLE_VERIFY_CANDIDATES,
            NonTeachingPromotionModel.TABLE_VERIFY,
        )
        v_pk = NonTeachingPromotionModel._pk_col(v_table) or "Pk_VerId"
        v_cols = {c.lower(): c for c in NonTeachingPromotionModel._cols(v_table)}
        v_empid_col = None
        for cand in ("fk_empid", "fk_emp_id", "empid", "emp_id", "fk_employeeid", "employeeid"):
            v_empid_col = v_cols.get(cand)
            if v_empid_col:
                break

        v_desg_col = v_cols.get("fk_desgid") or v_cols.get("fk_desg_id") or v_cols.get("desgid") or v_cols.get("desg_id")
        v_empcode_col = v_cols.get("empcode") or v_cols.get("emp_code") or v_cols.get("employeecode")

        join = ""
        select_emp = ", E.pk_empid as emp_id, E.empcode as empcode, E.empname as empname, DS.designation as designation, DP.description as dept_name"
        if fk_ver_col:
            join = f" LEFT JOIN {v_table} V ON A.[{fk_ver_col}] = V.[{v_pk}]"
            if v_empid_col:
                join += f" LEFT JOIN SAL_Employee_Mst E ON V.[{v_empid_col}] = E.pk_empid"
            elif v_empcode_col:
                join += f" LEFT JOIN SAL_Employee_Mst E ON V.[{v_empcode_col}] = E.empcode"
            else:
                join += " LEFT JOIN SAL_Employee_Mst E ON 1=0"

            if v_desg_col:
                join += f" LEFT JOIN SAL_Designation_Mst DS ON V.[{v_desg_col}] = DS.pk_desgid"
            else:
                join += " LEFT JOIN SAL_Designation_Mst DS ON E.fk_desgid = DS.pk_desgid"
            join += " LEFT JOIN Department_Mst DP ON E.fk_deptid = DP.pk_deptid"
        else:
            # Fallback: if there's no fk_VerId, try joining directly by any emp columns on approval table.
            emp_join_cols = NonTeachingPromotionModel._emp_join_cols(table)
            if emp_join_cols:
                conds = []
                for c in emp_join_cols:
                    val = f"LTRIM(RTRIM(TRY_CONVERT(varchar(50), A.[{c}])))"
                    conds.append(
                        f"({val} = LTRIM(RTRIM(TRY_CONVERT(varchar(50), E.pk_empid))) OR {val} = LTRIM(RTRIM(E.empcode)))"
                    )
                join = f" LEFT JOIN SAL_Employee_Mst E ON ({' OR '.join(conds)}) LEFT JOIN SAL_Designation_Mst DS ON E.fk_desgid = DS.pk_desgid LEFT JOIN Department_Mst DP ON E.fk_deptid = DP.pk_deptid"
            else:
                select_emp = ""

        q = f"SELECT TOP {top} A.*{select_emp} FROM {table} A{join}{where}{order}"
        try:
            return DB.fetch_all(q, params)
        except Exception:
            return []

    @staticmethod
    def set_approval_status(row_id: Any, status: str, table_override: Optional[str] = None):
        if not row_id or not str(row_id).strip():
            return False, "warning", "No promotion approval record selected to submit."
        if not status or not str(status).strip():
            return False, "warning", "Please select a valid approval status."
        table = table_override or NonTeachingPromotionModel._pick_table(
            NonTeachingPromotionModel.TABLE_APPROVAL_CANDIDATES,
            NonTeachingPromotionModel.TABLE_APPROVAL,
        )
        pk = NonTeachingPromotionModel._pk_col(table)
        status_col = NonTeachingPromotionModel._status_col(table)
        if not pk or not status_col:
            return False, "danger", "Approval table schema not configured."
        existing = DB.fetch_one(f"SELECT [{pk}], [{status_col}] AS cur_st FROM {table} WHERE [{pk}] = ?", [row_id])
        if not existing:
            return False, "warning", "Promotion approval record not found."
        cur = str(existing.get("cur_st") or "").strip().lower()
        if cur == str(status).strip().lower():
            return False, "warning", f"Record is already marked as '{status}' — no changes made."
        DB.execute(f"UPDATE {table} SET [{status_col}] = ? WHERE [{pk}] = ?", [status, row_id])
        return True, "success", f"Approval status updated to '{status}' successfully."

    @staticmethod
    def list_verify_live(user_id=None, emp_id=None):
        """Match live SAL_NonTeachingEmpPromotion_Verification.aspx dgDetails (scoped by InsertUserId / officer when non-admin)."""
        where = ["""NOT EXISTS (
                SELECT 1 FROM sal_emp_NonteachersPromotion_Approval A
                WHERE A.fk_VerId = V.Pk_VerId AND LTRIM(RTRIM(ISNULL(A.status, ''))) = 'A'
            )"""]
        params: List[Any] = []
        if user_id or emp_id:
            conds = []
            if user_id:
                conds.append("V.InsertUserId = ?")
                params.append(str(user_id))
            if emp_id:
                conds.append("V.ControllingEmpID = ? OR V.DepartmentEmpID = ? OR V.SectionEmpID = ?")
                params.extend([str(emp_id), str(emp_id), str(emp_id)])
            where.append(f"({' OR '.join(conds)})")
        return DB.fetch_all(f"""
            SELECT V.Pk_VerId as row_id,
                   V.Pk_VerId,
                   V.fk_EmpId as emp_id,
                   V.OrderNo,
                   CONVERT(varchar, V.OrderDate, 103) as order_date_fmt,
                   E.empcode,
                   E.empname,
                   ISNULL(VDS.designation, DS.designation) as designation,
                   ISNULL(DP.description, VDP.description) as dept_name,
                   V.Status
            FROM SAL_NonTeachingPromotionVerification_Mst V
            LEFT JOIN SAL_Employee_Mst E ON V.fk_EmpId = E.pk_empid
            LEFT JOIN SAL_Designation_Mst DS ON E.fk_desgid = DS.pk_desgid
            LEFT JOIN SAL_Designation_Mst VDS ON V.fk_desgid = VDS.pk_desgid
            LEFT JOIN Department_Mst DP ON ISNULL(V.fk_deptid, E.fk_deptid) = DP.pk_deptid
            LEFT JOIN Department_Mst VDP ON E.fk_deptid = VDP.pk_deptid
            WHERE {' AND '.join(where)}
            ORDER BY V.Pk_VerId ASC
        """, params)

    @staticmethod
    def get_verify_by_id(ver_id):
        if not ver_id:
            return None
        return DB.fetch_one("""
            SELECT V.*,
                   CONVERT(varchar, V.OrderDate, 103) as order_date_fmt,
                   E.empcode as emp_code_mst,
                   E.empname as emp_name_mst
            FROM SAL_NonTeachingPromotionVerification_Mst V
            LEFT JOIN SAL_Employee_Mst E ON V.fk_EmpId = E.pk_empid
            WHERE V.Pk_VerId = ?
        """, [ver_id])

    @staticmethod
    def save_verify_entry(form: Dict[str, Any], user_id: Any):
        ver_id = str(form.get("ver_id") or "").strip()
        emp_id = str(form.get("target_emp_id") or "").strip()
        if not emp_id:
            raise ValueError("Please select an employee first.")
        emp = DB.fetch_one("SELECT pk_empid, empcode, fk_controllingid, fk_ddoid, fk_deptid, fk_sectionid, fk_desgid FROM SAL_Employee_Mst WHERE pk_empid = ?", [emp_id]) or {}
        emp_code = str(form.get("emp_code") or emp.get("empcode") or "").strip()
        order_no = str(form.get("order_no") or "").strip()
        order_date = _parse_date(form.get("order_date")) or datetime.now().strftime("%Y-%m-%d")
        ctrl_id = str(form.get("ctrl_id") or emp.get("fk_controllingid") or "").strip() or None
        ddo_id = str(form.get("ddo_id") or emp.get("fk_ddoid") or "").strip() or None
        dept_id = str(form.get("dept_id") or emp.get("fk_deptid") or "").strip() or None
        sec_id = str(form.get("section_id") or emp.get("fk_sectionid") or "").strip() or None
        desg_id = str(form.get("desg_id") or emp.get("fk_desgid") or "").strip() or None
        remarks = str(form.get("remarks") or "").strip()[:500]
        if ver_id:
            DB.execute("""
                UPDATE SAL_NonTeachingPromotionVerification_Mst SET
                    fk_EmpId = ?, EmpCode = ?, OrderNo = ?, OrderDate = ?,
                    fk_controllingid = ?, fk_ddoid = ?, fk_deptid = ?, fk_sectionid = ?, fk_desgid = ?,
                    Remarks = ?, UpdateUserId = ?, UpdateDate = GETDATE()
                WHERE Pk_VerId = ?
            """, [emp_id, emp_code, order_no, order_date, ctrl_id, ddo_id, dept_id, sec_id, desg_id, remarks, str(user_id), int(ver_id)])
            return int(ver_id)
        DB.execute("""
            INSERT INTO SAL_NonTeachingPromotionVerification_Mst (
                fk_EmpId, EmpCode, OrderNo, OrderDate,
                fk_controllingid, fk_ddoid, fk_deptid, fk_sectionid, fk_desgid,
                Remarks, Status, InsertUserId, InsertDate, UpdateUserId, UpdateDate, ProcessByAppointingAuthority
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'Promotion', ?, GETDATE(), ?, GETDATE(), 0)
        """, [emp_id, emp_code, order_no, order_date, ctrl_id, ddo_id, dept_id, sec_id, desg_id, remarks, str(user_id), str(user_id)])
        new_id = DB.fetch_scalar("SELECT MAX(Pk_VerId) FROM SAL_NonTeachingPromotionVerification_Mst WHERE fk_EmpId = ?", [emp_id])
        if new_id:
            DB.execute("""
                INSERT INTO sal_emp_NonteachersPromotion_Approval (fk_VerId, status, Approval_Level, SubmitDate)
                VALUES (?, 'P', 1, GETDATE())
            """, [new_id])
        return new_id

    @staticmethod
    def list_by_level(min_level: int, max_level: int, status: Optional[str] = None, limit: int = 100, approver_emp_id: Optional[str] = None, order_asc: bool = False) -> List[Dict[str, Any]]:
        where = ["A.Approval_Level BETWEEN ? AND ?"]
        params: List[Any] = [min_level, max_level]
        if status and status != '0':
            where.append("LTRIM(RTRIM(ISNULL(A.status, ''))) = ?")
            params.append(status)
        if approver_emp_id:
            where.append("LTRIM(RTRIM(ISNULL(A.fk_approvedBy, ''))) = ?")
            params.append(str(approver_emp_id).strip())
        order_dir = "ASC" if order_asc else "DESC"
        return DB.fetch_all(f"""
            SELECT TOP {int(limit)}
                A.Pk_AVerId as row_id,
                A.Pk_AVerId,
                A.fk_VerId,
                LTRIM(RTRIM(ISNULL(A.status, ''))) as Status,
                A.Approval_Level,
                CONVERT(varchar, A.Approval_Date, 103) as approval_date_fmt,
                A.Remarks as app_remarks,
                V.OrderNo,
                CONVERT(varchar, V.OrderDate, 103) as order_date_fmt,
                E.pk_empid as emp_id,
                E.empcode,
                E.empname,
                ISNULL(VDS.designation, DS.designation) as designation,
                ISNULL(DP.description, VDP.description) as dept_name,
                AP.empname as ApproveBy
            FROM sal_emp_NonteachersPromotion_Approval A
            LEFT JOIN SAL_NonTeachingPromotionVerification_Mst V ON A.fk_VerId = V.Pk_VerId
            LEFT JOIN SAL_Employee_Mst E ON V.fk_EmpId = E.pk_empid
            LEFT JOIN SAL_Designation_Mst DS ON E.fk_desgid = DS.pk_desgid
            LEFT JOIN SAL_Designation_Mst VDS ON V.fk_desgid = VDS.pk_desgid
            LEFT JOIN Department_Mst DP ON ISNULL(V.fk_deptid, E.fk_deptid) = DP.pk_deptid
            LEFT JOIN Department_Mst VDP ON E.fk_deptid = VDP.pk_deptid
            LEFT JOIN SAL_Employee_Mst AP ON A.fk_approvedBy = AP.pk_empid
            WHERE {' AND '.join(where)}
            ORDER BY A.Pk_AVerId {order_dir}
        """, params)

    @staticmethod
    def list_vc_approval(status: Optional[str] = None, limit: int = 100, approver_emp_id: Optional[str] = None) -> List[Dict[str, Any]]:
        return NonTeachingPromotionModel.list_by_level(8, 9, status=status, limit=limit, approver_emp_id=approver_emp_id, order_asc=True)

    @staticmethod
    def set_vc_approval_status(row_id: Any, status: str):
        table = NonTeachingPromotionModel._pick_table(
            NonTeachingPromotionModel.TABLE_VC_APPROVAL_CANDIDATES,
            NonTeachingPromotionModel.TABLE_VC_APPROVAL,
        )
        return NonTeachingPromotionModel.set_approval_status(row_id, status, table_override=table)
