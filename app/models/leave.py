from datetime import datetime, timedelta
import math
from flask import has_app_context
from app.db import DB
from app.models.nav import NavModel
from app.security import safe_date_iso


def _parse_date_iso(val):
    """Normalize DD/MM/YYYY or YYYY-MM-DD date input to ISO YYYY-MM-DD (or None)."""
    return safe_date_iso(val)


def _date_id():
    """Return a clean <=15-char date stamp matching legacy varchar(15) fk_insDateID/fk_updDateID columns."""
    return datetime.now().strftime("%d %b %Y")


def _safe_float(val, default=0.0):
    try:
        return float(val) if val not in (None, "") else default
    except Exception:
        return default


def _safe_int(val, default=0):
    try:
        return int(float(val)) if val not in (None, "") else default
    except Exception:
        return default


def _next_str_pk(table, pk_col, prefix):
    """Safely generate next prefixed string primary key (e.g. WOFF-12, LA-14500) without COUNT(*) collisions."""
    rows = DB.fetch_all(
        f"SELECT [{pk_col}] AS pk FROM dbo.[{table}] WHERE [{pk_col}] LIKE ?",
        [f"{prefix}-%"],
    )
    max_num = 0
    for r in rows:
        pk = str(r.get("pk") or "")
        part = pk[len(prefix) + 1 :]
        if part.isdigit():
            n = int(part)
            if n > max_num:
                max_num = n
    return f"{prefix}-{max_num + 1}"


def _build_emp_filter_where(filters, alias="E"):
    """Build standard live ERP Employee filter SQL fragment + params."""
    where = [f"{alias}.employeeleftstatus = 'N'"]
    params = []
    emp_code = (filters.get("emp_code") or "").strip()
    manual_code = (filters.get("manual_code") or "").strip()
    emp_name = (filters.get("emp_name") or "").strip()
    controlling_id = (filters.get("controlling_id") or "").strip()
    loc_id = (filters.get("loc_id") or filters.get("location") or "").strip()
    ddo_id = (filters.get("ddo_id") or filters.get("ddo") or "").strip()
    desg_id = (filters.get("desg_id") or "").strip()
    dept_id = (filters.get("dept_id") or filters.get("dept") or "").strip()
    section_id = (filters.get("section_id") or "").strip()
    city_id = (filters.get("city_id") or "").strip()
    nature_id = (filters.get("nature_id") or "").strip()
    class_id = (filters.get("class_id") or "").strip()
    emp_cat = (filters.get("emp_category") or "").strip().upper()
    emp_id = (filters.get("emp_id") or "").strip()

    if emp_id:
        where.append(f"{alias}.pk_empid = ?")
        params.append(emp_id)
    if emp_code:
        where.append(f"{alias}.empcode LIKE ?")
        params.append(f"%{emp_code}%")
    if manual_code:
        where.append(f"{alias}.manualempcode LIKE ?")
        params.append(f"%{manual_code}%")
    if emp_name:
        where.append(f"{alias}.empname LIKE ?")
        params.append(f"%{emp_name}%")
    if controlling_id:
        where.append(f"({alias}.fk_controllingid = ? OR {alias}.fk_postedcontrollingid = ?)")
        params.extend([controlling_id, controlling_id])
    if loc_id:
        where.append(f"{alias}.fk_locid = ?")
        params.append(loc_id)
    if ddo_id:
        where.append(f"({alias}.fk_ddoid = ? OR {alias}.postingddo = ?)")
        params.extend([ddo_id, ddo_id])
    if desg_id:
        where.append(f"{alias}.fk_desgid = ?")
        params.append(desg_id)
    if dept_id:
        where.append(f"{alias}.fk_deptid = ?")
        params.append(dept_id)
    if section_id:
        where.append(f"({alias}.fk_sectionid = ? OR {alias}.fk_postedsectionid = ?)")
        params.extend([section_id, section_id])
    if city_id:
        where.append(f"{alias}.fk_cityid = ?")
        params.append(city_id)
    if nature_id:
        where.append(f"{alias}.fk_natureid = ?")
        params.append(nature_id)
    if class_id:
        where.append("DS.fk_classId = ?")
        params.append(class_id)
    if emp_cat == "TEACHING":
        where.append("ISNULL(DS.isteaching, 0) = 1")
    elif emp_cat == "NON-TEACHING":
        where.append("ISNULL(DS.isteaching, 0) = 0")

    return " AND ".join(where), params


class HolidayModel:
    @staticmethod
    def get_holiday_types():
        return DB.fetch_all("SELECT pk_holidaytypeid, holidaytype FROM SAL_HolidayType_Mst ORDER BY displayorder")

    @staticmethod
    def get_common_holidays():
        query = """
            SELECT C.*, T.holidaytype
            FROM SAL_CommonHolidays_Mst C
            LEFT JOIN SAL_HolidayType_Mst T ON C.fk_holidaytypeid = T.pk_holidaytypeid
            ORDER BY C.displayorder
        """
        return DB.fetch_all(query)

    @staticmethod
    def save_common_holiday(data, user_id):
        if data.get("id"):
            sql = """
                UPDATE SAL_CommonHolidays_Mst
                SET commonholiday=?, fk_holidaytypeid=?, displayorder=?, remarks=?,
                    lastupdatedby=?, lastupdateddate=GETDATE()
                WHERE pk_commonholidayid=?
            """
            return DB.execute(
                sql,
                [data["name"], data["type_id"], _safe_int(data.get("order"), 1), data.get("remarks"), user_id, data["id"]],
            )
        sql = """
            INSERT INTO SAL_CommonHolidays_Mst
            (commonholiday, fk_holidaytypeid, displayorder, remarks, lastupdatedby, lastupdateddate)
            VALUES (?, ?, ?, ?, ?, GETDATE())
        """
        return DB.execute(
            sql,
            [data["name"], data["type_id"], _safe_int(data.get("order"), 1), data.get("remarks"), user_id],
        )

    @staticmethod
    def get_holiday_locations():
        return DB.fetch_all(
            "SELECT pk_holidaylocid as id, holidayloc as name, displayorder, remarks FROM SAL_HolidayLocation_Mst ORDER BY displayorder"
        )

    @staticmethod
    def save_holiday_location(data, user_id):
        if data.get("id"):
            sql = """
                UPDATE SAL_HolidayLocation_Mst
                SET holidayloc=?, displayorder=?, remarks=?,
                    lastupdatedby=?, lastupdateddate=GETDATE()
                WHERE pk_holidaylocid=?
            """
            return DB.execute(
                sql,
                [data["name"], _safe_int(data.get("order"), 1), data.get("remarks"), user_id, data["id"]],
            )
        sql = """
            INSERT INTO SAL_HolidayLocation_Mst
            (holidayloc, displayorder, remarks, lastupdatedby, lastupdateddate)
            VALUES (?, ?, ?, ?, GETDATE())
        """
        return DB.execute(sql, [data["name"], _safe_int(data.get("order"), 1), data.get("remarks"), user_id])

    @staticmethod
    def get_loc_wise_holidays(hloc_id=None, lyear=None, univ_loc_id=None):
        query = (
            "SELECT M.*, H.holidayloc, L.locname "
            "FROM SAL_LocationWiseHolidays_Mst M "
            "INNER JOIN SAL_HolidayLocation_Mst H ON M.fk_holidaylocid = H.pk_holidaylocid "
            "INNER JOIN Location_Mst L ON M.fk_locid = L.pk_locid WHERE 1=1"
        )
        params = []
        if hloc_id:
            query += " AND M.fk_holidaylocid = ?"
            params.append(hloc_id)
        if lyear:
            query += " AND M.fk_yearid = ?"
            params.append(lyear)
        if univ_loc_id:
            query += " AND M.fk_locid = ?"
            params.append(univ_loc_id)
        return DB.fetch_all(query, params)

    @staticmethod
    def get_loc_holiday_print_rows(locholiday_id):
        mst = DB.fetch_one(
            """
            SELECT M.*, H.holidayloc, L.locname
            FROM SAL_LocationWiseHolidays_Mst M
            INNER JOIN SAL_HolidayLocation_Mst H ON M.fk_holidaylocid = H.pk_holidaylocid
            LEFT JOIN Location_Mst L ON M.fk_locid = L.pk_locid
            WHERE M.pk_locholidayid = ?
            """,
            [locholiday_id],
        )
        rows = DB.fetch_all(
            """
            SELECT C.commonholiday, HT.holidaytype,
                   CONVERT(varchar, T.holidaydate, 103) AS from_fmt,
                   CONVERT(varchar, T.todate, 103) AS to_fmt,
                   DATENAME(dw, T.holidaydate) AS day_name,
                   ISNULL(T.remarks, '') AS remarks
            FROM SAL_LocationWiseHolidays_Trn T
            INNER JOIN SAL_CommonHolidays_Mst C ON T.fk_commonholidayid = C.pk_commonholidayid
            LEFT JOIN SAL_HolidayType_Mst HT ON C.fk_holidaytypeid = HT.pk_holidaytypeid
            WHERE T.fk_locholidayid = ?
            ORDER BY T.holidaydate ASC, C.displayorder ASC
            """,
            [locholiday_id],
        )
        return mst, rows


class WeeklyOffModel:
    @staticmethod
    def get_all(page=1, per_page=10):
        total = DB.fetch_scalar("SELECT COUNT(*) FROM SAL_WeeklyOff_Mst")
        offset = (page - 1) * per_page
        rows = DB.fetch_all(
            f"""
            SELECT W.pk_woffid as id, W.Description, W.Remarks, H.holidayloc
            FROM SAL_WeeklyOff_Mst W
            LEFT JOIN SAL_HolidayLocation_Mst H ON W.fk_holidaylocid = H.pk_holidaylocid
            ORDER BY W.Description
            OFFSET {offset} ROWS FETCH NEXT {per_page} ROWS ONLY
            """
        )
        return rows, total

    @staticmethod
    def get_by_id(woff_id):
        return DB.fetch_one("SELECT * FROM SAL_WeeklyOff_Mst WHERE pk_woffid = ?", [woff_id])

    @staticmethod
    def get_employees(woff_id):
        query = """
            SELECT E.pk_empid, E.empname, E.empcode, ISNULL(D.designation, '') AS designation
            FROM SAL_WeeklyOff_Employee WE
            INNER JOIN SAL_Employee_Mst E ON WE.fk_empid = E.pk_empid
            LEFT JOIN SAL_Designation_Mst D ON E.fk_desgid = D.pk_desgid
            WHERE WE.fk_woffid = ?
            ORDER BY E.empname
        """
        return DB.fetch_all(query, [woff_id])

    @staticmethod
    def save(data, user_id):
        pk_id = (data.get("pk_id") or "").strip()
        is_new = not pk_id
        hloc_id = (data.get("hloc_id") or "").strip() or None
        loc_id = "VC-52" if str(hloc_id or "1") == "1" else "VC-1"
        dt_id = _date_id()

        if is_new:
            pk_id = _next_str_pk("SAL_WeeklyOff_Mst", "pk_woffid", "WOFF")
            sql = """
                INSERT INTO SAL_WeeklyOff_Mst
                (pk_woffid, fk_locid, sun, mon, tue, wed, thur, fri, sat, fk_holidaylocid,
                 Description, Remarks, fk_insUserID, fk_insDateID, fk_updUserID, fk_updDateID)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """
            params = [
                pk_id, loc_id, data.get("sun"), data.get("mon"),
                data.get("tue"), data.get("wed"), data.get("thur"), data.get("fri"),
                data.get("sat"), hloc_id, data.get("description"),
                data.get("remarks") or "", user_id, dt_id, user_id, dt_id,
            ]
            DB.execute(sql, params)
        else:
            sql = """
                UPDATE SAL_WeeklyOff_Mst
                SET fk_locid=?, sun=?, mon=?, tue=?, wed=?, thur=?, fri=?, sat=?,
                    fk_holidaylocid=?, Description=?, Remarks=?,
                    fk_updUserID=?, fk_updDateID=?
                WHERE pk_woffid=?
            """
            params = [
                loc_id, data.get("sun"), data.get("mon"),
                data.get("tue"), data.get("wed"), data.get("thur"), data.get("fri"),
                data.get("sat"), hloc_id, data.get("description"),
                data.get("remarks") or "", user_id, dt_id, pk_id,
            ]
            DB.execute(sql, params)

        emp_ids = data.get("emp_ids", [])
        if not is_new:
            DB.execute("DELETE FROM SAL_WeeklyOff_Employee WHERE fk_woffid = ?", [pk_id])
        for eid in emp_ids:
            if eid:
                DB.execute("INSERT INTO SAL_WeeklyOff_Employee (fk_woffid, fk_empid) VALUES (?, ?)", [pk_id, eid])
        return pk_id

    @staticmethod
    def delete(woff_id):
        DB.execute("DELETE FROM SAL_WeeklyOff_Employee WHERE fk_woffid = ?", [woff_id])
        return DB.execute("DELETE FROM SAL_WeeklyOff_Mst WHERE pk_woffid = ?", [woff_id])


class LeaveEncashmentModel:
    @staticmethod
    def get_cashable_leave_types():
        rows = DB.fetch_all(
            """
            SELECT DISTINCT L.pk_leaveid AS id, L.leavetype AS name
            FROM SAL_Leavetype_Mst L
            LEFT JOIN SAL_Leavetype_Details D ON L.pk_leaveid = D.fk_leaveid
            WHERE L.pk_leaveid = 2 OR ISNULL(D.cashable, 0) = 1
            ORDER BY L.leavetype
            """
        )
        return rows or DB.fetch_all("SELECT pk_leaveid AS id, leavetype AS name FROM SAL_Leavetype_Mst WHERE pk_leaveid = 2")

    @staticmethod
    def get_emp_encashment_profile(emp_id, leave_id=2):
        emp = DB.fetch_one(
            """
            SELECT E.pk_empid, E.empcode, E.empname, ISNULL(E.curbasic, 0) AS curbasic,
                   E.fk_controllingid,
                   ISNULL(DDO.Description, '') AS ddo_name,
                   ISNULL(DEPT.description, '') AS dept_name,
                   ISNULL(DS.designation, '') AS desg_name,
                   CASE WHEN ISNULL(DS.isteaching, 0) = 1 THEN 'TEACHING' ELSE 'NON-TEACHING' END AS emp_category
            FROM SAL_Employee_Mst E
            LEFT JOIN DDO_Mst DDO ON E.fk_ddoid = DDO.pk_ddoid
            LEFT JOIN Department_Mst DEPT ON E.fk_deptid = DEPT.pk_deptid
            LEFT JOIN SAL_Designation_Mst DS ON E.fk_desgid = DS.pk_desgid
            WHERE E.pk_empid = ?
            """,
            [emp_id],
        )
        if not emp:
            return None

        # Fetch live Basic Pay (head 1) and ADA/DA (head 3) from SAL_EmployeeHead_Details
        heads = DB.fetch_all(
            """
            SELECT fk_headid, ISNULL(amount, 0) AS amount
            FROM SAL_EmployeeHead_Details
            WHERE fk_empid = ? AND fk_headid IN (1, 3)
            """,
            [emp_id],
        )
        head_map = {int(h["fk_headid"]): float(h["amount"] or 0) for h in heads}
        basic_pay = head_map.get(1) or float(emp.get("curbasic") or 0)
        da_monthly = head_map.get(3) or round(basic_pay * 0.58, 2)

        # Fetch leave balance (for EL=2 check SAL_EarnedLeave_Details first, fallback to LeaveModel)
        bal = 0.0
        if str(leave_id) == "2":
            el_row = DB.fetch_one(
                "SELECT TOP 1 el_balance FROM SAL_EarnedLeave_Details WHERE fk_empid = ? ORDER BY sno_for_emp DESC, pk_elid DESC",
                [emp_id],
            )
            if el_row and el_row.get("el_balance") is not None:
                bal = float(el_row["el_balance"])
        if bal <= 0:
            bals = LeaveModel.get_leave_balance(emp_id)
            match = next((b for b in bals if str(b["pk_leaveid"]) == str(leave_id)), None)
            if match:
                bal = float(match.get("balance") or 0)

        # Max cashable limit (standard HAU rule: up to 300 days or leave balance)
        cashable_days = min(bal, 300.0) if bal > 0 else 0.0
        emp["basic_pay"] = round(basic_pay, 2)
        emp["da_monthly"] = round(da_monthly, 2)
        emp["leave_balance"] = round(bal, 3)
        emp["cashable_leaves"] = round(cashable_days, 2)
        return emp

    @staticmethod
    def calculate_encashment(emp_id, leave_id, days, tax_pct=0.0):
        prof = LeaveEncashmentModel.get_emp_encashment_profile(emp_id, leave_id)
        if not prof:
            return {"error": "Employee not found"}
        days_f = max(0.0, _safe_float(days, 0.0))
        tax_p = max(0.0, _safe_float(tax_pct, 0.0))
        pay_amt = round((prof["basic_pay"] / 30.0) * days_f)
        da_amt = round((prof["da_monthly"] / 30.0) * days_f)
        total_amt = pay_amt + da_amt
        tax_amt = round(total_amt * (tax_p / 100.0))
        net_amt = total_amt - tax_amt
        return {
            "payamount": float(pay_amt),
            "daamount": float(da_amt),
            "totalamount": float(total_amt),
            "incometax": float(tax_amt),
            "netpayment": float(net_amt),
            "basic_pay": prof["basic_pay"],
            "da_monthly": prof["da_monthly"],
            "leave_balance": prof["leave_balance"],
            "cashable_leaves": prof["cashable_leaves"],
        }

    @staticmethod
    def get_encashment_history(emp_id=None, page=1, per_page=10):
        where = "WHERE 1=1"
        params = []
        if emp_id:
            where += " AND T.fk_empid = ?"
            params.append(emp_id)
        total = DB.fetch_scalar(f"SELECT COUNT(*) FROM SAL_Leave_Encashment_Trn T {where}", params)
        offset = (page - 1) * per_page
        query = f"""
            SELECT T.pk_encashmentid, T.fk_empid, T.fk_leaveid,
                   E.empname, E.empcode, L.leavetype,
                   CONVERT(varchar, T.encashdate, 103) AS encashdate_fmt,
                   CONVERT(varchar, T.encashdate, 23) AS encashdate_iso,
                   ISNULL(T.encashedleaves, 0) AS encashedleaves,
                   ISNULL(T.payamount, 0) AS payamount,
                   ISNULL(T.daamount, 0) AS daamount,
                   ISNULL(T.totalamount, 0) AS totalamount,
                   ISNULL(T.IncomTaxPercent, 0) AS IncomTaxPercent,
                   ISNULL(T.IncomeTax, 0) AS IncomeTax,
                   ISNULL(T.NetPayment, 0) AS NetPayment,
                   ISNULL(T.remarks, '') AS remarks
            FROM SAL_Leave_Encashment_Trn T
            INNER JOIN SAL_Employee_Mst E ON T.fk_empid = E.pk_empid
            INNER JOIN SAL_Leavetype_Mst L ON T.fk_leaveid = L.pk_leaveid
            {where}
            ORDER BY T.encashdate DESC, T.pk_encashmentid DESC
            OFFSET {offset} ROWS FETCH NEXT {per_page} ROWS ONLY
        """
        return DB.fetch_all(query, params), total

    @staticmethod
    def get_encashment_by_id(pk_id):
        return DB.fetch_one(
            """
            SELECT T.*, CONVERT(varchar, T.encashdate, 23) AS encashdate_iso,
                   CONVERT(varchar, T.encashdate, 103) AS encashdate_fmt
            FROM SAL_Leave_Encashment_Trn T
            WHERE T.pk_encashmentid = ?
            """,
            [pk_id],
        )

    @staticmethod
    def apply_encashment(data, user_id):
        emp_id = data.get("emp_id")
        leave_id = _safe_int(data.get("leave_id"), 2)
        days = _safe_float(data.get("days"), 0.0)
        encash_date = _parse_date_iso(data.get("encash_date")) or datetime.now().strftime("%Y-%m-%d")
        pay_amt = _safe_float(data.get("payamount"), 0.0)
        da_amt = _safe_float(data.get("daamount"), 0.0)
        total_amt = _safe_float(data.get("totalamount") or data.get("amount"), pay_amt + da_amt)
        tax_pct = _safe_float(data.get("tax_pct"), 0.0)
        tax_amt = _safe_float(data.get("tax_amt"), round(total_amt * tax_pct / 100.0))
        net_amt = _safe_float(data.get("net_amt"), total_amt - tax_amt)
        remarks = (data.get("remarks") or "").strip()
        pk_id = (data.get("pk_id") or "").strip()

        if not emp_id or days <= 0:
            raise ValueError("Employee and positive Leaves to be Encashed are required.")

        fy = NavModel.get_current_fin_year()
        fin_id = fy.get("pk_finid")
        dt_obj = datetime.strptime(encash_date, "%Y-%m-%d")
        dt_id = _date_id()
        emp = DB.fetch_one("SELECT fk_controllingid, curbasic FROM SAL_Employee_Mst WHERE pk_empid = ?", [emp_id])
        ctrl_id = emp.get("fk_controllingid") if emp else None
        basic_pay = float(emp.get("curbasic") or 0) if emp else 0.0

        if pk_id:
            sql = """
                UPDATE SAL_Leave_Encashment_Trn
                SET fk_leaveid=?, encashdate=?, encashedleaves=?, payamount=?, daamount=?,
                    totalamount=?, IncomTaxPercent=?, IncomeTax=?, NetPayment=?, remarks=?,
                    fk_updUserID=?, fk_updDateID=?
                WHERE pk_encashmentid=?
            """
            return DB.execute(
                sql,
                [leave_id, encash_date, days, pay_amt, da_amt, total_amt, tax_pct, tax_amt, net_amt, remarks, user_id, dt_id, pk_id],
            )

        sql = """
            INSERT INTO SAL_Leave_Encashment_Trn
            (fk_leaveid, fk_Controllid, fk_empid, fk_finid, fk_monthid, fk_yearid,
             encashdate, encashedleaves, BasicPay, payamount, daamount, totalamount,
             IncomTaxPercent, IncomeTax, ECessCharge, NetPayment, remarks,
             fk_insUserID, fk_updUserID, fk_insDateID, fk_updDateID)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 0, ?, ?, ?, ?, ?, ?)
        """
        return DB.execute(
            sql,
            [
                leave_id, ctrl_id, emp_id, fin_id, dt_obj.month, dt_obj.year,
                encash_date, days, basic_pay, pay_amt, da_amt, total_amt,
                tax_pct, tax_amt, net_amt, remarks, user_id, user_id, dt_id, dt_id,
            ],
        )

    @staticmethod
    def delete_encashment(pk_id):
        return DB.execute("DELETE FROM SAL_Leave_Encashment_Trn WHERE pk_encashmentid = ?", [pk_id])


class LeaveAssignmentModel:
    @staticmethod
    def get_ddos_by_controlling(controlling_id=None):
        """Exact live Controlling Officer -> Posting DDO mapping via DDO_Mst.fk_Controllid."""
        cid = (controlling_id or "").strip()
        label_expr = "CASE WHEN ISNULL(Code, '') <> '' THEN '[ ' + LTRIM(RTRIM(Code)) + ' ] ' + Description ELSE Description END AS name"
        if cid:
            return DB.fetch_all(
                f"""
                SELECT pk_ddoid AS id, {label_expr}
                FROM DDO_Mst
                WHERE fk_Controllid = ?
                ORDER BY TRY_CONVERT(int, Code), Code, Description
                """,
                [cid],
            )
        return DB.fetch_all(
            f"""
            SELECT pk_ddoid AS id, {label_expr}
            FROM DDO_Mst
            ORDER BY TRY_CONVERT(int, Code), Code, Description
            """
        )

    @staticmethod
    def get_locations_by_ddo(ddo_id=None):
        """Exact live Posting DDO -> Location mapping via DDO_Loc_Mapping."""
        did = (ddo_id or "").strip()
        if did:
            return DB.fetch_all(
                """
                SELECT DISTINCT L.pk_locid AS id, L.locname AS name
                FROM DDO_Loc_Mapping M
                INNER JOIN Location_Mst L ON M.fk_locid = L.pk_locid
                WHERE M.fk_ddoid = ?
                ORDER BY L.locname
                """,
                [did],
            )
        return DB.fetch_all("SELECT pk_locid AS id, locname AS name FROM Location_Mst ORDER BY locname")

    @staticmethod
    def get_departments_by_ddo(ddo_id=None):
        """Exact live Posting DDO -> Department mapping via Sal_DDO_Dept_Map_Mst/Dtl."""
        did = (ddo_id or "").strip()
        if did:
            return DB.fetch_all(
                """
                SELECT DISTINCT D.pk_deptid AS id, D.description AS name
                FROM Sal_DDO_Dept_Map_Mst M
                INNER JOIN Sal_DDO_Dept_Map_Dtl T ON M.pk_ddmid = T.fk_ddmid
                INNER JOIN Department_Mst D ON T.fk_deptid = D.pk_deptid
                WHERE M.fk_ddoid = ?
                ORDER BY D.description
                """,
                [did],
            )
        return DB.fetch_all("SELECT pk_deptid AS id, description AS name FROM Department_Mst ORDER BY description")

    @staticmethod
    def get_all_filter_lookups(leave_mode="assignment", controlling_id=None, ddo_id=None, empty_children_without_ddo=False):
        did = (ddo_id or "").strip()
        if did:
            locs = LeaveAssignmentModel.get_locations_by_ddo(did)
            depts = LeaveAssignmentModel.get_departments_by_ddo(did)
        elif empty_children_without_ddo:
            locs = []
            depts = []
        else:
            locs = LeaveAssignmentModel.get_locations_by_ddo(None)
            depts = LeaveAssignmentModel.get_departments_by_ddo(None)
        return {
            "controlling_officers": DB.fetch_all(
                "SELECT pk_Controllid AS id, description AS name FROM Sal_ControllingOffice_Mst ORDER BY description"
            ),
            "locations": locs,
            "ddos": LeaveAssignmentModel.get_ddos_by_controlling(controlling_id),
            "designations": DB.fetch_all("SELECT pk_desgid AS id, designation AS name FROM SAL_Designation_Mst ORDER BY designation"),
            "departments": depts,
            "sections": DB.fetch_all("SELECT pk_sectionid AS id, description AS name FROM SAL_Section_Mst ORDER BY description"),
            "cities": DB.fetch_all("SELECT pk_cityid AS id, cityname AS name FROM SAL_City_Mst ORDER BY cityname"),
            "natures": DB.fetch_all("SELECT pk_natureid AS id, nature AS name FROM SAL_Nature_Mst ORDER BY nature"),
            "classes": DB.fetch_all("SELECT pk_classid AS id, classname AS name FROM SAL_Class_Mst ORDER BY classname"),
            "years": NavModel.get_years(),
            "leave_types": LeaveModel.get_leave_types(is_admin=(leave_mode == "all"), mode=leave_mode),
        }

    @staticmethod
    def get_assignment_lists(leave_id, year_id, filters):
        """Return live 3-tier lists: unassigned, assigned (unlocked), locked (processed)."""
        fid = _safe_int(year_id, 0)
        where_sql, emp_params = _build_emp_filter_where(filters, alias="E")

        base_select = """
            SELECT E.pk_empid, E.empcode, ISNULL(E.manualempcode, E.empcode) AS manualempcode,
                   E.empname, ISNULL(COF.description, ISNULL(DDO.Description, '')) AS controlling_officer,
                   ISNULL(DS.designation, '') AS designation, ISNULL(DP.description, '') AS department,
                   ISNULL(N.nature, '') AS nature,
                   ISNULL(LTD.maxperyear, 0) AS inst_balance,
                   ISNULL(B.totalleavesearned, 0) AS prev_balance,
                   ISNULL(B.currentyearleaves, 0) AS cur_balance
        """
        base_joins = """
            FROM SAL_Employee_Mst E
            LEFT JOIN SAL_Designation_Mst DS ON E.fk_desgid = DS.pk_desgid
            LEFT JOIN Department_Mst DP ON E.fk_deptid = DP.pk_deptid
            LEFT JOIN DDO_Mst DDO ON E.fk_ddoid = DDO.pk_ddoid
            LEFT JOIN Sal_ControllingOffice_Mst COF ON E.fk_controllingid = COF.pk_Controllid
            LEFT JOIN SAL_Nature_Mst N ON E.fk_natureid = N.pk_natureid
            LEFT JOIN SAL_EmployeeLeave_Details B ON E.pk_empid = B.fk_empid AND B.fk_leaveid = ?
            LEFT JOIN (
                SELECT fk_leaveid, fk_natureid, MAX(ISNULL(maxperyear, 0)) AS maxperyear
                FROM SAL_Leavetype_Details
                GROUP BY fk_leaveid, fk_natureid
            ) LTD ON LTD.fk_leaveid = ? AND LTD.fk_natureid = E.fk_natureid
        """

        unassigned_q = f"""
            {base_select}
            {base_joins}
            WHERE {where_sql}
              AND NOT EXISTS (
                  SELECT 1 FROM SAL_LeaveAssignment_Details A
                  WHERE A.fk_empid = E.pk_empid AND A.fk_leaveid = ? AND A.fk_yearid = ?
              )
            ORDER BY E.empname
        """
        unassigned = DB.fetch_all(unassigned_q, [leave_id, leave_id] + emp_params + [leave_id, fid])

        assigned_q = f"""
            {base_select},
                   A.pk_leaveassignid,
                   ISNULL(A.leaveassigned, 0) AS leaveassigned,
                   ISNULL(A.currentyearleaves, 0) AS assigned_cur,
                   CASE WHEN B.pk_assignid IS NOT NULL AND ISNULL(B.currentyearleaves, 0) = ISNULL(A.leaveassigned, 0) AND ISNULL(A.leaveassigned, 0) > 0
                        THEN 1 ELSE 0 END AS is_locked
            {base_joins}
            INNER JOIN SAL_LeaveAssignment_Details A
                ON E.pk_empid = A.fk_empid AND A.fk_leaveid = ? AND A.fk_yearid = ?
            WHERE {where_sql}
            ORDER BY E.empname
        """
        all_assigned = DB.fetch_all(assigned_q, [leave_id, leave_id, leave_id, fid] + emp_params)
        assigned = [r for r in all_assigned if not r["is_locked"]]
        locked = [r for r in all_assigned if r["is_locked"]]
        return unassigned, assigned, locked

    @staticmethod
    def get_unassigned_employees(lid, fid, ddoid, locid, deptid, emp_code):
        u, _, _ = LeaveAssignmentModel.get_assignment_lists(
            lid, fid, {"ddo_id": ddoid, "loc_id": locid, "dept_id": deptid, "emp_code": emp_code}
        )
        return u

    @staticmethod
    def get_assigned_employees(lid, fid, ddoid, locid, deptid, emp_code):
        _, a, lk = LeaveAssignmentModel.get_assignment_lists(
            lid, fid, {"ddo_id": ddoid, "loc_id": locid, "dept_id": deptid, "emp_code": emp_code}
        )
        for r in a:
            r["is_processed"] = 0
        for r in lk:
            r["is_processed"] = 1
        return a + lk

    @staticmethod
    def save_assignments(emp_ids, lid, fid, days, user_id):
        fid = _safe_int(fid, 0)
        days_f = _safe_float(days, 0.0)
        dt_id = _date_id()
        for eid in emp_ids:
            exists = DB.fetch_one(
                "SELECT pk_leaveassignid FROM SAL_LeaveAssignment_Details WHERE fk_empid=? AND fk_leaveid=? AND fk_yearid=?",
                [eid, lid, fid],
            )
            if exists:
                DB.execute(
                    "UPDATE SAL_LeaveAssignment_Details SET leaveassigned=?, currentyearleaves=?, fk_updUserID=?, fk_updDateID=? WHERE pk_leaveassignid=?",
                    [days_f, days_f, user_id, dt_id, exists["pk_leaveassignid"]],
                )
            else:
                DB.execute(
                    """
                    INSERT INTO SAL_LeaveAssignment_Details
                    (fk_empid, fk_leaveid, fk_yearid, installment, currentyearleaves, availedfromcurrent,
                     leaveavailed, totalleavesearned, leaveassigned, fk_insUserID, fk_insDateID, fk_updUserID, fk_updDateID)
                    VALUES (?, ?, ?, 1, ?, 0, 0, 0, ?, ?, ?, ?, ?)
                    """,
                    [eid, lid, fid, days_f, days_f, user_id, dt_id, user_id, dt_id],
                )
        return True

    @staticmethod
    def process_assignments(emp_ids, lid, fid, user_id):
        fid = _safe_int(fid, 0)
        dt_id = _date_id()
        for eid in emp_ids:
            assign = DB.fetch_one(
                "SELECT leaveassigned FROM SAL_LeaveAssignment_Details WHERE fk_empid=? AND fk_leaveid=? AND fk_yearid=?",
                [eid, lid, fid],
            )
            if not assign:
                continue
            days = _safe_float(assign["leaveassigned"], 0.0)
            exists = DB.fetch_one(
                "SELECT pk_assignid FROM SAL_EmployeeLeave_Details WHERE fk_empid=? AND fk_leaveid=?",
                [eid, lid],
            )
            if exists:
                DB.execute(
                    "UPDATE SAL_EmployeeLeave_Details SET currentyearleaves=?, fk_updUserID=?, fk_updDateID=? WHERE pk_assignid=?",
                    [days, user_id, dt_id, exists["pk_assignid"]],
                )
            else:
                new_pk = _next_str_pk("SAL_EmployeeLeave_Details", "pk_assignid", "LA")
                DB.execute(
                    """
                    INSERT INTO SAL_EmployeeLeave_Details
                    (pk_assignid, fk_empid, fk_leaveid, currentyearleaves, availedfromcurrent,
                     leaveavailed, totalleavesearned, fk_insUserID, fk_insDateID, fk_updUserID, fk_updDateID, dated)
                    VALUES (?, ?, ?, ?, 0, 0, 0, ?, ?, ?, ?, GETDATE())
                    """,
                    [new_pk, eid, lid, days, user_id, dt_id, user_id, dt_id],
                )
        return True

    @staticmethod
    def unprocess_assignments(emp_ids, lid, fid, user_id=None):
        dt_id = _date_id()
        for eid in emp_ids:
            DB.execute(
                "UPDATE SAL_EmployeeLeave_Details SET currentyearleaves=0, fk_updDateID=? WHERE fk_empid=? AND fk_leaveid=?",
                [dt_id, eid, lid],
            )
        return True

    @staticmethod
    def delete_assignment(assign_id):
        return DB.execute("DELETE FROM SAL_LeaveAssignment_Details WHERE pk_leaveassignid = ?", [assign_id])

    # ---- Employee Previous Leave Assign (SAL_LeaveAssign.aspx) ----
    @staticmethod
    def get_previous_leave_lists(leave_id, year_id, filters):
        """Return exact live 3-tier lists for SAL_LeaveAssign.aspx: not_assigned, assigned, locked."""
        where_sql, emp_params = _build_emp_filter_where(filters, alias="E")
        base_select = """
            SELECT TOP 250
                   E.pk_empid, E.empcode, ISNULL(E.manualempcode, E.empcode) AS manualempcode,
                   E.empname, ISNULL(DP.description, '') AS department,
                   ISNULL(DS.designation, '') AS designation,
                   ISNULL(COF.description, ISNULL(DDO.Description, '')) AS controlling_officer,
                   ISNULL(N.nature, '') AS nature,
                   B.pk_assignid,
                   ISNULL(B.totalleavesearned, 0) AS prev_balance,
                   B.currentyearleaves AS cur_balance,
                   CONVERT(varchar, B.dated, 103) AS dated_fmt
            FROM SAL_Employee_Mst E
            LEFT JOIN Department_Mst DP ON E.fk_deptid = DP.pk_deptid
            LEFT JOIN SAL_Designation_Mst DS ON E.fk_desgid = DS.pk_desgid
            LEFT JOIN DDO_Mst DDO ON E.fk_ddoid = DDO.pk_ddoid
            LEFT JOIN Sal_ControllingOffice_Mst COF ON E.fk_controllingid = COF.pk_Controllid
            LEFT JOIN SAL_Nature_Mst N ON E.fk_natureid = N.pk_natureid
            LEFT JOIN SAL_EmployeeLeave_Details B ON E.pk_empid = B.fk_empid AND B.fk_leaveid = ?
        """
        not_assigned = DB.fetch_all(
            f"{base_select} WHERE {where_sql} AND B.pk_assignid IS NULL ORDER BY E.empname",
            [leave_id] + emp_params,
        )
        assigned = DB.fetch_all(
            f"""
            {base_select}
            WHERE {where_sql}
              AND B.pk_assignid IS NOT NULL
              AND ISNULL(B.currentyearleaves, 0) = 0
              AND NOT EXISTS (
                  SELECT 1 FROM SAL_LeavesTaken_Mst T
                  WHERE T.fk_empid = E.pk_empid AND T.fk_leaveid = ?
              )
            ORDER BY E.empname
            """,
            [leave_id] + emp_params + [leave_id],
        )
        locked = DB.fetch_all(
            f"""
            {base_select}
            WHERE {where_sql}
              AND B.pk_assignid IS NOT NULL
              AND (
                  ISNULL(B.currentyearleaves, 0) <> 0
                  OR EXISTS (
                      SELECT 1 FROM SAL_LeavesTaken_Mst T
                      WHERE T.fk_empid = E.pk_empid AND T.fk_leaveid = ?
                  )
              )
            ORDER BY E.empname
            """,
            [leave_id] + emp_params + [leave_id],
        )
        return not_assigned, assigned, locked

    @staticmethod
    def save_previous_leave_assign(emp_ids, leave_id, year_id, days, user_id, dated=None):
        fid = _safe_int(year_id, 0)
        days_f = _safe_float(days, 0.0)
        dated_iso = _parse_date_iso(dated) or datetime.now().strftime("%Y-%m-%d")
        dt_id = _date_id()
        for eid in emp_ids:
            bal = DB.fetch_one(
                "SELECT pk_assignid FROM SAL_EmployeeLeave_Details WHERE fk_empid=? AND fk_leaveid=?",
                [eid, leave_id],
            )
            if bal:
                DB.execute(
                    "UPDATE SAL_EmployeeLeave_Details SET totalleavesearned=?, dated=?, fk_updUserID=?, fk_updDateID=? WHERE pk_assignid=?",
                    [days_f, dated_iso, user_id, dt_id, bal["pk_assignid"]],
                )
            else:
                new_pk = _next_str_pk("SAL_EmployeeLeave_Details", "pk_assignid", "LA")
                DB.execute(
                    """
                    INSERT INTO SAL_EmployeeLeave_Details
                    (pk_assignid, fk_empid, fk_leaveid, currentyearleaves, availedfromcurrent,
                     leaveavailed, totalleavesearned, fk_insUserID, fk_insDateID, fk_updUserID, fk_updDateID, dated)
                    VALUES (?, ?, ?, 0, 0, 0, ?, ?, ?, ?, ?, ?)
                    """,
                    [new_pk, eid, leave_id, days_f, user_id, dt_id, user_id, dt_id, dated_iso],
                )
            if fid:
                exists = DB.fetch_one(
                    "SELECT pk_leaveassignid FROM SAL_LeaveAssignment_Details WHERE fk_empid=? AND fk_leaveid=? AND fk_yearid=?",
                    [eid, leave_id, fid],
                )
                if exists:
                    DB.execute(
                        "UPDATE SAL_LeaveAssignment_Details SET totalleavesearned=?, leaveassigned=?, fk_updUserID=?, fk_updDateID=? WHERE pk_leaveassignid=?",
                        [days_f, days_f, user_id, dt_id, exists["pk_leaveassignid"]],
                    )
                else:
                    DB.execute(
                        """
                        INSERT INTO SAL_LeaveAssignment_Details
                        (fk_empid, fk_leaveid, fk_yearid, installment, currentyearleaves, availedfromcurrent,
                         leaveavailed, totalleavesearned, leaveassigned, fk_insUserID, fk_insDateID, fk_updUserID, fk_updDateID)
                        VALUES (?, ?, ?, 1, 0, 0, 0, ?, ?, ?, ?, ?, ?)
                        """,
                        [eid, leave_id, fid, days_f, days_f, user_id, dt_id, user_id, dt_id],
                    )
        return True

    @staticmethod
    def unprocess_previous_leave_assign(emp_ids, leave_id):
        """Remove unlocked previous leave assignments (only if no leave taken / currentyearleaves = 0)."""
        removed = 0
        for eid in emp_ids:
            taken = DB.fetch_scalar(
                "SELECT COUNT(*) FROM SAL_LeavesTaken_Mst WHERE fk_empid = ? AND fk_leaveid = ?",
                [eid, leave_id],
            )
            if taken and int(taken) > 0:
                continue
            DB.execute(
                "DELETE FROM SAL_EmployeeLeave_Details WHERE fk_empid = ? AND fk_leaveid = ? AND ISNULL(currentyearleaves, 0) = 0",
                [eid, leave_id],
            )
            removed += 1
        return removed

    # ---- Employee CPL Assignment (SAL_CPLAssignment_Details) ----
    @staticmethod
    def get_cpl_lists(leave_id, year_id, filters):
        fid = _safe_int(year_id, 0)
        where_sql, emp_params = _build_emp_filter_where(filters, alias="E")
        emps = DB.fetch_all(
            f"""
            SELECT TOP 200
                   E.pk_empid, E.empcode, ISNULL(E.manualempcode, E.empcode) AS manualempcode,
                   E.empname, ISNULL(COF.description, ISNULL(DDO.Description, '')) AS controlling_officer,
                   ISNULL(DS.designation, '') AS designation, ISNULL(DP.description, '') AS department,
                   ISNULL(N.nature, '') AS nature,
                   ISNULL(B.currentyearleaves, 0) AS cur_balance
            FROM SAL_Employee_Mst E
            LEFT JOIN SAL_Designation_Mst DS ON E.fk_desgid = DS.pk_desgid
            LEFT JOIN Department_Mst DP ON E.fk_deptid = DP.pk_deptid
            LEFT JOIN DDO_Mst DDO ON E.fk_ddoid = DDO.pk_ddoid
            LEFT JOIN Sal_ControllingOffice_Mst COF ON E.fk_controllingid = COF.pk_Controllid
            LEFT JOIN SAL_Nature_Mst N ON E.fk_natureid = N.pk_natureid
            LEFT JOIN SAL_EmployeeLeave_Details B ON E.pk_empid = B.fk_empid AND B.fk_leaveid = ?
            WHERE {where_sql}
            ORDER BY E.empname
            """,
            [leave_id] + emp_params,
        )
        assigned = DB.fetch_all(
            f"""
            SELECT TOP 200
                   C.pk_leaveassignid, E.pk_empid, E.empcode, ISNULL(E.manualempcode, E.empcode) AS manualempcode,
                   E.empname, ISNULL(DS.designation, '') AS designation,
                   C.fk_yearid, ISNULL(C.leaveassigned, 0) AS leaveassigned,
                   ISNULL(L.leavetype, 'CPL') AS leavetype
            FROM SAL_CPLAssignment_Details C
            INNER JOIN SAL_Employee_Mst E ON C.fk_empid = E.pk_empid
            LEFT JOIN SAL_Designation_Mst DS ON E.fk_desgid = DS.pk_desgid
            LEFT JOIN SAL_Leavetype_Mst L ON C.fk_leaveid = L.pk_leaveid
            WHERE {where_sql} AND C.fk_leaveid = ? AND C.fk_yearid = ?
            ORDER BY C.pk_leaveassignid DESC
            """,
            emp_params + [leave_id, fid],
        )
        return emps, assigned

    @staticmethod
    def save_cpl_assignments(emp_ids, leave_id, year_id, days, user_id):
        fid = _safe_int(year_id, 0)
        days_f = _safe_float(days, 0.0)
        dt_id = _date_id()
        for eid in emp_ids:
            bal = DB.fetch_one(
                "SELECT pk_assignid, ISNULL(currentyearleaves, 0) AS cur FROM SAL_EmployeeLeave_Details WHERE fk_empid=? AND fk_leaveid=?",
                [eid, leave_id],
            )
            prev_cur = float(bal["cur"]) if bal else 0.0
            DB.execute(
                """
                INSERT INTO SAL_CPLAssignment_Details
                (fk_empid, fk_leaveid, fk_yearid, installment, currentyearleaves, availedfromcurrent,
                 leaveavailed, totalleavesearned, leaveassigned, fk_insUserID, fk_insDateID, fk_updUserID, fk_updDateID)
                VALUES (?, ?, ?, 1, ?, 0, 0, 0, ?, ?, ?, ?, ?)
                """,
                [eid, leave_id, fid, prev_cur, days_f, user_id, dt_id, user_id, dt_id],
            )
            if bal:
                DB.execute(
                    "UPDATE SAL_EmployeeLeave_Details SET currentyearleaves = ISNULL(currentyearleaves, 0) + ?, fk_updUserID=?, fk_updDateID=? WHERE pk_assignid=?",
                    [days_f, user_id, dt_id, bal["pk_assignid"]],
                )
            else:
                new_pk = _next_str_pk("SAL_EmployeeLeave_Details", "pk_assignid", "LA")
                DB.execute(
                    """
                    INSERT INTO SAL_EmployeeLeave_Details
                    (pk_assignid, fk_empid, fk_leaveid, currentyearleaves, availedfromcurrent,
                     leaveavailed, totalleavesearned, fk_insUserID, fk_insDateID, fk_updUserID, fk_updDateID, dated)
                    VALUES (?, ?, ?, ?, 0, 0, 0, ?, ?, ?, ?, GETDATE())
                    """,
                    [new_pk, eid, leave_id, days_f, user_id, dt_id, user_id, dt_id],
                )
        return True

    @staticmethod
    def delete_cpl_assignment(assign_id, user_id):
        row = DB.fetch_one("SELECT fk_empid, fk_leaveid, ISNULL(leaveassigned, 0) AS days FROM SAL_CPLAssignment_Details WHERE pk_leaveassignid = ?", [assign_id])
        if row:
            dt_id = _date_id()
            DB.execute(
                "UPDATE SAL_EmployeeLeave_Details SET currentyearleaves = CASE WHEN ISNULL(currentyearleaves,0) >= ? THEN ISNULL(currentyearleaves,0) - ? ELSE 0 END, fk_updUserID=?, fk_updDateID=? WHERE fk_empid=? AND fk_leaveid=?",
                [row["days"], row["days"], user_id, dt_id, row["fk_empid"], row["fk_leaveid"]],
            )
            DB.execute("DELETE FROM SAL_CPLAssignment_Details WHERE pk_leaveassignid = ?", [assign_id])
            return True
        return False


class LeaveReportModel:
    @staticmethod
    def get_filtered_employees(filters, sort_by="empname"):
        where_sql, params = _build_emp_filter_where(filters, alias="E")
        order_map = {
            "empname": "E.empname ASC",
            "empcode": "E.empcode ASC",
            "manualempcode": "E.manualempcode ASC",
            "fk_locid": "L.locname ASC, E.empname ASC",
            "fk_deptid": "DP.description ASC, E.empname ASC",
            "fk_natureid": "E.fk_natureid ASC, E.empname ASC",
            "fk_cityid": "E.fk_cityid ASC, E.empname ASC",
            "designation": "DS.designation ASC, E.empname ASC",
            "department": "DP.description ASC, E.empname ASC",
        }
        order_sql = order_map.get(sort_by, "E.empname ASC")
        return DB.fetch_all(
            f"""
            SELECT TOP 250
                   E.pk_empid, E.empcode, ISNULL(E.manualempcode, E.empcode) AS manualempcode,
                   E.empname, ISNULL(DDO.Description, '') AS ddo_name,
                   ISNULL(L.locname, '') AS locname,
                   ISNULL(DP.description, '') AS department,
                   ISNULL(DS.designation, '') AS designation
            FROM SAL_Employee_Mst E
            LEFT JOIN DDO_Mst DDO ON E.fk_ddoid = DDO.pk_ddoid
            LEFT JOIN Location_Mst L ON E.fk_locid = L.pk_locid
            LEFT JOIN Department_Mst DP ON E.fk_deptid = DP.pk_deptid
            LEFT JOIN SAL_Designation_Mst DS ON E.fk_desgid = DS.pk_desgid
            WHERE {where_sql}
            ORDER BY {order_sql}
            """,
            params,
        )

    @staticmethod
    def _report_type_clause(report_type):
        """Map all 13 live SAL_LeavesTaken_SelCriteria.aspx Report Types to SQL leave-type filters."""
        rt = (report_type or "").strip().lower()
        if "(el)" in rt:
            return " AND T.fk_leaveid = 2"
        if "(hpl)" in rt:
            return " AND T.fk_leaveid = 12"
        if "(commuted)" in rt:
            return " AND (T.fk_leaveid IN (12, 14) OR L.leavetype LIKE '%Comut%')"
        if "extra orinary" in rt or "extra ordinary" in rt or "eol" in rt:
            return " AND T.fk_leaveid = 17"
        if "maternity" in rt:
            return " AND L.leavetype LIKE '%Maternity%'"
        if "(ccl)" in rt:
            return " AND T.fk_leaveid = 8"
        if "study leave" in rt:
            return " AND T.fk_leaveid = 16"
        return ""

    @staticmethod
    def get_leave_transactions(filters, sql_limit=""):
        rt = (filters.get("report_type") or "").strip()
        rt_low = rt.lower()
        fdate = _parse_date_iso(filters.get("from_date"))
        tdate = _parse_date_iso(filters.get("to_date"))

        # Leave Encashment Orders (Teaching / Non-Teaching) pull from SAL_Leave_Encashment_Trn
        if "encashment order" in rt_low:
            query = """
                SELECT T.pk_encashmentid AS pk_leavetakenid, T.fk_empid, T.fk_leaveid,
                       CONVERT(varchar, T.encashdate, 103) AS fromdate_fmt,
                       CONVERT(varchar, T.encashdate, 103) AS todate_fmt,
                       CONVERT(varchar, T.encashdate, 103) AS reqdate_fmt,
                       T.encashdate AS fromdate, T.encashdate AS todate,
                       ISNULL(T.encashedleaves, 0) AS totalleavedays,
                       ISNULL(T.NetPayment, 0) AS leavetaken,
                       ISNULL(T.remarks, '') + ' [Net: Rs. ' + CAST(CAST(ISNULL(T.NetPayment,0) AS DECIMAL(12,2)) AS VARCHAR) + ']' AS remarks,
                       E.empname, E.empcode, ISNULL(E.manualempcode, E.empcode) AS manualempcode,
                       L.leavetype, ISNULL(DDO.Description, '') AS DDO,
                       ISNULL(DP.description, '') AS department,
                       ISNULL(DS.designation, '') AS designation
                FROM SAL_Leave_Encashment_Trn T
                INNER JOIN SAL_Employee_Mst E ON T.fk_empid = E.pk_empid
                INNER JOIN SAL_Leavetype_Mst L ON T.fk_leaveid = L.pk_leaveid
                LEFT JOIN DDO_Mst DDO ON E.fk_ddoid = DDO.pk_ddoid
                LEFT JOIN Department_Mst DP ON E.fk_deptid = DP.pk_deptid
                LEFT JOIN SAL_Designation_Mst DS ON E.fk_desgid = DS.pk_desgid
                WHERE 1=1
            """
            params = []
            if "non-teaching" in rt_low:
                query += " AND UPPER(ISNULL(E.emptype, '')) <> 'T'"
            elif "teaching" in rt_low:
                query += " AND UPPER(ISNULL(E.emptype, '')) = 'T'"
            if fdate:
                query += " AND T.encashdate >= ?"
                params.append(fdate)
            if tdate:
                query += " AND T.encashdate <= ?"
                params.append(tdate)
            if filters.get("emp_ids"):
                placeholders = ",".join("?" for _ in filters["emp_ids"])
                query += f" AND T.fk_empid IN ({placeholders})"
                params.extend(filters["emp_ids"])
            elif filters.get("emp_id"):
                query += " AND T.fk_empid = ?"
                params.append(filters["emp_id"])
            if filters.get("ddo_id"):
                query += " AND E.fk_ddoid = ?"
                params.append(filters["ddo_id"])
            if filters.get("loc_id"):
                query += " AND E.fk_locid = ?"
                params.append(filters["loc_id"])
            if filters.get("dept_id"):
                query += " AND E.fk_deptid = ?"
                params.append(filters["dept_id"])
            if filters.get("desg_id"):
                query += " AND E.fk_desgid = ?"
                params.append(filters["desg_id"])
            if filters.get("nature_id"):
                query += " AND E.fk_natureid = ?"
                params.append(filters["nature_id"])
            if filters.get("city_id"):
                query += " AND E.fk_cityid = ?"
                params.append(filters["city_id"])
            return DB.fetch_all(query + f" ORDER BY T.encashdate DESC {sql_limit}", params)

        # Leave Apply Details pulls from SAL_Leave_Request_Mst
        if "leave apply details" in rt_low:
            query = """
                SELECT T.pk_leavereqid AS pk_leavetakenid, T.fk_reqempid AS fk_empid, T.fk_leaveid,
                       CONVERT(varchar, T.fromdate, 103) AS fromdate_fmt,
                       CONVERT(varchar, T.todate, 103) AS todate_fmt,
                       CONVERT(varchar, T.reqdate, 103) AS reqdate_fmt,
                       T.fromdate, T.todate, ISNULL(T.totalleavedays, 0) AS totalleavedays,
                       ISNULL(T.totalleavedays, 0) AS leavetaken,
                       ISNULL(T.reasonforleave, '') + ' [' +
                       CASE T.leavestatus WHEN 'A' THEN 'Approved' WHEN 'R' THEN 'Rejected' ELSE 'Pending' END + ']' AS remarks,
                       E.empname, E.empcode, ISNULL(E.manualempcode, E.empcode) AS manualempcode,
                       L.leavetype, ISNULL(DDO.Description, '') AS DDO,
                       ISNULL(DP.description, '') AS department,
                       ISNULL(DS.designation, '') AS designation
                FROM SAL_Leave_Request_Mst T
                INNER JOIN SAL_Employee_Mst E ON T.fk_reqempid = E.pk_empid
                INNER JOIN SAL_Leavetype_Mst L ON T.fk_leaveid = L.pk_leaveid
                LEFT JOIN DDO_Mst DDO ON E.fk_ddoid = DDO.pk_ddoid
                LEFT JOIN Department_Mst DP ON E.fk_deptid = DP.pk_deptid
                LEFT JOIN SAL_Designation_Mst DS ON E.fk_desgid = DS.pk_desgid
                WHERE 1=1
            """
            params = []
            if fdate:
                query += " AND T.fromdate >= ?"
                params.append(fdate)
            if tdate:
                query += " AND T.todate <= ?"
                params.append(tdate)
            if filters.get("emp_ids"):
                placeholders = ",".join("?" for _ in filters["emp_ids"])
                query += f" AND T.fk_reqempid IN ({placeholders})"
                params.extend(filters["emp_ids"])
            elif filters.get("emp_id"):
                query += " AND T.fk_reqempid = ?"
                params.append(filters["emp_id"])
            if filters.get("leave_id"):
                query += " AND T.fk_leaveid = ?"
                params.append(filters["leave_id"])
            if filters.get("ddo_id"):
                query += " AND E.fk_ddoid = ?"
                params.append(filters["ddo_id"])
            if filters.get("loc_id"):
                query += " AND E.fk_locid = ?"
                params.append(filters["loc_id"])
            if filters.get("dept_id"):
                query += " AND E.fk_deptid = ?"
                params.append(filters["dept_id"])
            if filters.get("desg_id"):
                query += " AND E.fk_desgid = ?"
                params.append(filters["desg_id"])
            if filters.get("nature_id"):
                query += " AND E.fk_natureid = ?"
                params.append(filters["nature_id"])
            if filters.get("city_id"):
                query += " AND E.fk_cityid = ?"
                params.append(filters["city_id"])
            return DB.fetch_all(query + f" ORDER BY T.fromdate DESC {sql_limit}", params)

        query = """
            SELECT T.pk_leavetakenid, T.fk_empid, T.fk_leaveid,
                   CONVERT(varchar, T.fromdate, 103) AS fromdate_fmt,
                   CONVERT(varchar, T.todate, 103) AS todate_fmt,
                   CONVERT(varchar, T.reqdate, 103) AS reqdate_fmt,
                   T.fromdate, T.todate, T.totalleavedays, T.leavetaken, T.remarks,
                   E.empname, E.empcode, ISNULL(E.manualempcode, E.empcode) AS manualempcode,
                   L.leavetype, ISNULL(DDO.Description, '') AS DDO,
                   ISNULL(DP.description, '') AS department,
                   ISNULL(DS.designation, '') AS designation
            FROM SAL_LeavesTaken_Mst T
            INNER JOIN SAL_Employee_Mst E ON T.fk_empid = E.pk_empid
            INNER JOIN SAL_Leavetype_Mst L ON T.fk_leaveid = L.pk_leaveid
            LEFT JOIN DDO_Mst DDO ON E.fk_ddoid = DDO.pk_ddoid
            LEFT JOIN Department_Mst DP ON E.fk_deptid = DP.pk_deptid
            LEFT JOIN SAL_Designation_Mst DS ON E.fk_desgid = DS.pk_desgid
            WHERE 1=1
        """ + LeaveReportModel._report_type_clause(rt)
        params = []
        if fdate:
            query += " AND T.fromdate >= ?"
            params.append(fdate)
        if tdate:
            query += " AND T.todate <= ?"
            params.append(tdate)
        if filters.get("emp_ids"):
            placeholders = ",".join("?" for _ in filters["emp_ids"])
            query += f" AND T.fk_empid IN ({placeholders})"
            params.extend(filters["emp_ids"])
        elif filters.get("emp_id"):
            query += " AND T.fk_empid = ?"
            params.append(filters["emp_id"])
        if filters.get("leave_id"):
            query += " AND T.fk_leaveid = ?"
            params.append(filters["leave_id"])
        if filters.get("ddo_id"):
            query += " AND E.fk_ddoid = ?"
            params.append(filters["ddo_id"])
        if filters.get("loc_id"):
            query += " AND E.fk_locid = ?"
            params.append(filters["loc_id"])
        if filters.get("dept_id"):
            query += " AND E.fk_deptid = ?"
            params.append(filters["dept_id"])
        if filters.get("desg_id"):
            query += " AND E.fk_desgid = ?"
            params.append(filters["desg_id"])
        if filters.get("nature_id"):
            query += " AND E.fk_natureid = ?"
            params.append(filters["nature_id"])
        if filters.get("city_id"):
            query += " AND E.fk_cityid = ?"
            params.append(filters["city_id"])
        return DB.fetch_all(query + f" ORDER BY T.fromdate DESC {sql_limit}", params)

    @staticmethod
    def get_leave_transactions_count(filters):
        rt = (filters.get("report_type") or "").strip()
        rt_low = rt.lower()
        fdate = _parse_date_iso(filters.get("from_date"))
        tdate = _parse_date_iso(filters.get("to_date"))
        params = []
        if "encashment order" in rt_low:
            query = "SELECT COUNT(*) FROM SAL_Leave_Encashment_Trn T INNER JOIN SAL_Employee_Mst E ON T.fk_empid = E.pk_empid WHERE 1=1"
            if "non-teaching" in rt_low:
                query += " AND UPPER(ISNULL(E.emptype, '')) <> 'T'"
            elif "teaching" in rt_low:
                query += " AND UPPER(ISNULL(E.emptype, '')) = 'T'"
            if fdate:
                query += " AND T.encashdate >= ?"
                params.append(fdate)
            if tdate:
                query += " AND T.encashdate <= ?"
                params.append(tdate)
            if filters.get("emp_ids"):
                placeholders = ",".join("?" for _ in filters["emp_ids"])
                query += f" AND T.fk_empid IN ({placeholders})"
                params.extend(filters["emp_ids"])
            elif filters.get("emp_id"):
                query += " AND T.fk_empid = ?"
                params.append(filters["emp_id"])
        elif "leave apply details" in rt_low:
            query = "SELECT COUNT(*) FROM SAL_Leave_Request_Mst T INNER JOIN SAL_Employee_Mst E ON T.fk_reqempid = E.pk_empid WHERE 1=1"
            if fdate:
                query += " AND T.fromdate >= ?"
                params.append(fdate)
            if tdate:
                query += " AND T.todate <= ?"
                params.append(tdate)
            if filters.get("emp_ids"):
                placeholders = ",".join("?" for _ in filters["emp_ids"])
                query += f" AND T.fk_reqempid IN ({placeholders})"
                params.extend(filters["emp_ids"])
            elif filters.get("emp_id"):
                query += " AND T.fk_reqempid = ?"
                params.append(filters["emp_id"])
            if filters.get("leave_id"):
                query += " AND T.fk_leaveid = ?"
                params.append(filters["leave_id"])
        else:
            query = """
                SELECT COUNT(*)
                FROM SAL_LeavesTaken_Mst T
                INNER JOIN SAL_Employee_Mst E ON T.fk_empid = E.pk_empid
                INNER JOIN SAL_Leavetype_Mst L ON T.fk_leaveid = L.pk_leaveid
                WHERE 1=1
            """ + LeaveReportModel._report_type_clause(rt)
            if fdate:
                query += " AND T.fromdate >= ?"
                params.append(fdate)
            if tdate:
                query += " AND T.todate <= ?"
                params.append(tdate)
            if filters.get("emp_ids"):
                placeholders = ",".join("?" for _ in filters["emp_ids"])
                query += f" AND T.fk_empid IN ({placeholders})"
                params.extend(filters["emp_ids"])
            elif filters.get("emp_id"):
                query += " AND T.fk_empid = ?"
                params.append(filters["emp_id"])
            if filters.get("leave_id"):
                query += " AND T.fk_leaveid = ?"
                params.append(filters["leave_id"])
        if filters.get("ddo_id"):
            query += " AND E.fk_ddoid = ?"
            params.append(filters["ddo_id"])
        if filters.get("loc_id"):
            query += " AND E.fk_locid = ?"
            params.append(filters["loc_id"])
        if filters.get("dept_id"):
            query += " AND E.fk_deptid = ?"
            params.append(filters["dept_id"])
        if filters.get("desg_id"):
            query += " AND E.fk_desgid = ?"
            params.append(filters["desg_id"])
        if filters.get("nature_id"):
            query += " AND E.fk_natureid = ?"
            params.append(filters["nature_id"])
        if filters.get("city_id"):
            query += " AND E.fk_cityid = ?"
            params.append(filters["city_id"])
        return DB.fetch_scalar(query, params)

    @staticmethod
    def get_el_reconciliation(emp_id=None, emp_ids=None):
        if emp_ids:
            placeholders = ",".join("?" for _ in emp_ids)
            query = f"""
                SELECT E.empcode, E.empname, ISNULL(DS.designation, '') AS designation,
                       ISNULL(DP.description, '') AS department, EL.*,
                       CONVERT(varchar, EL.dutyfrom_date, 103) AS dutyfrom_fmt,
                       CONVERT(varchar, EL.dytyto_date, 103) AS dytyto_fmt,
                       CONVERT(varchar, EL.leavefrom_date, 103) AS leavefrom_fmt,
                       CONVERT(varchar, EL.leaveto_date, 103) AS leaveto_fmt,
                       CONVERT(varchar, EL.dutyfrom_date, 23) AS dutyfrom_iso,
                       CONVERT(varchar, EL.dytyto_date, 23) AS dytyto_iso,
                       CONVERT(varchar, EL.leavefrom_date, 23) AS leavefrom_iso,
                       CONVERT(varchar, EL.leaveto_date, 23) AS leaveto_iso
                FROM SAL_EarnedLeave_Details EL
                INNER JOIN SAL_Employee_Mst E ON EL.fk_empid = E.pk_empid
                LEFT JOIN SAL_Designation_Mst DS ON E.fk_desgid = DS.pk_desgid
                LEFT JOIN Department_Mst DP ON E.fk_deptid = DP.pk_deptid
                WHERE EL.fk_empid IN ({placeholders})
                ORDER BY E.empname ASC, EL.sno_for_emp ASC, EL.pk_elid ASC
            """
            return DB.fetch_all(query, emp_ids)
        if not emp_id:
            return []
        query = """
            SELECT E.empcode, E.empname, ISNULL(DS.designation, '') AS designation,
                   ISNULL(DP.description, '') AS department, EL.*,
                   CONVERT(varchar, EL.dutyfrom_date, 103) AS dutyfrom_fmt,
                   CONVERT(varchar, EL.dytyto_date, 103) AS dytyto_fmt,
                   CONVERT(varchar, EL.leavefrom_date, 103) AS leavefrom_fmt,
                   CONVERT(varchar, EL.leaveto_date, 103) AS leaveto_fmt,
                   CONVERT(varchar, EL.dutyfrom_date, 105) AS dutyfrom_dash,
                   CONVERT(varchar, EL.dytyto_date, 105) AS dytyto_dash,
                   CONVERT(varchar, EL.leavefrom_date, 105) AS leavefrom_dash,
                   CONVERT(varchar, EL.leaveto_date, 105) AS leaveto_dash,
                   CONVERT(varchar, EL.dutyfrom_date, 23) AS dutyfrom_iso,
                   CONVERT(varchar, EL.dytyto_date, 23) AS dytyto_iso,
                   CONVERT(varchar, EL.leavefrom_date, 23) AS leavefrom_iso,
                   CONVERT(varchar, EL.leaveto_date, 23) AS leaveto_iso
            FROM SAL_EarnedLeave_Details EL
            INNER JOIN SAL_Employee_Mst E ON EL.fk_empid = E.pk_empid
            LEFT JOIN SAL_Designation_Mst DS ON E.fk_desgid = DS.pk_desgid
            LEFT JOIN Department_Mst DP ON E.fk_deptid = DP.pk_deptid
            WHERE EL.fk_empid = ?
            ORDER BY EL.sno_for_emp ASC, EL.pk_elid ASC
        """
        return DB.fetch_all(query, [emp_id])

    @staticmethod
    def update_el_ledger_rows(emp_id, rows_data, user_id):
        """Exact live SAL_Update_EL_Balance.aspx UPDATE: updates ONLY el_earned, el_total, el_balance and syncs latest balance."""
        latest_bal = None
        for r in rows_data:
            pk_elid = r.get("pk_elid")
            if not pk_elid:
                continue
            ee = _safe_float(r.get("el_earned"), 0.0)
            et = _safe_float(r.get("el_total"), 0.0)
            eb = _safe_float(r.get("el_balance"), 0.0)
            DB.execute(
                """
                UPDATE SAL_EarnedLeave_Details
                SET el_earned=?, el_total=?, el_balance=?
                WHERE pk_elid=? AND fk_empid=?
                """,
                [ee, et, eb, pk_elid, emp_id],
            )
            latest_bal = eb

        if latest_bal is not None:
            dt_id = _date_id()
            exists = DB.fetch_one(
                "SELECT pk_assignid FROM SAL_EmployeeLeave_Details WHERE fk_empid=? AND fk_leaveid=2",
                [emp_id],
            )
            if exists:
                DB.execute(
                    "UPDATE SAL_EmployeeLeave_Details SET totalleavesearned=?, fk_updUserID=?, fk_updDateID=? WHERE pk_assignid=?",
                    [latest_bal, user_id, dt_id, exists["pk_assignid"]],
                )
            else:
                new_pk = _next_str_pk("SAL_EmployeeLeave_Details", "pk_assignid", "LA")
                DB.execute(
                    """
                    INSERT INTO SAL_EmployeeLeave_Details
                    (pk_assignid, fk_empid, fk_leaveid, currentyearleaves, availedfromcurrent,
                     leaveavailed, totalleavesearned, fk_insUserID, fk_insDateID, fk_updUserID, fk_updDateID, dated)
                    VALUES (?, ?, 2, 0, 0, 0, ?, ?, ?, ?, ?, GETDATE())
                    """,
                    [new_pk, emp_id, latest_bal, user_id, dt_id, user_id, dt_id],
                )
        return True

    @staticmethod
    def update_el_balance(emp_id, user_id):
        last = DB.fetch_one(
            "SELECT TOP 1 * FROM SAL_EarnedLeave_Details WHERE fk_empid = ? ORDER BY sno_for_emp DESC, pk_elid DESC",
            [emp_id],
        )
        if not last:
            last_to = datetime(datetime.now().year, 1, 1)
            last_bal = 0.0
            sno = 1
        else:
            last_to = last["dytyto_date"] or last["leaveto_date"] or datetime(datetime.now().year, 1, 1)
            last_bal = float(last["el_balance"] or 0)
            sno = int(last["sno_for_emp"] or 0) + 1

        curr_date = datetime.now()
        if last_to >= curr_date:
            return False

        total_days = (curr_date - last_to).days
        if total_days <= 0:
            return False

        other_leaves = DB.fetch_scalar(
            """
            SELECT ISNULL(SUM(totalleavedays), 0)
            FROM SAL_LeavesTaken_Mst
            WHERE fk_empid = ? AND fromdate > ? AND todate <= ? AND fk_leaveid != 9
            """,
            [emp_id, last_to, curr_date],
        )
        duty_days = max(0.0, total_days - float(other_leaves or 0))
        el_earned = round(duty_days / 11.0, 3)
        if el_earned <= 0:
            return False

        new_total = round(last_bal + el_earned, 3)
        DB.execute(
            """
            INSERT INTO SAL_EarnedLeave_Details
            (fk_empid, sno_for_emp, dutyfrom_date, dytyto_date, totaldays, dutydays, el_earned, el_total, el_balance, leave_days)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, 0)
            """,
            [emp_id, sno, last_to + timedelta(days=1), curr_date, total_days, duty_days, el_earned, new_total, new_total],
        )
        dt_id = _date_id()
        exists = DB.fetch_one(
            "SELECT pk_assignid FROM SAL_EmployeeLeave_Details WHERE fk_empid=? AND fk_leaveid=2",
            [emp_id],
        )
        if exists:
            DB.execute(
                "UPDATE SAL_EmployeeLeave_Details SET totalleavesearned = ?, fk_updUserID = ?, fk_updDateID = ? WHERE pk_assignid = ?",
                [new_total, user_id, dt_id, exists["pk_assignid"]],
            )
        else:
            new_pk = _next_str_pk("SAL_EmployeeLeave_Details", "pk_assignid", "LA")
            DB.execute(
                """
                INSERT INTO SAL_EmployeeLeave_Details
                (pk_assignid, fk_empid, fk_leaveid, currentyearleaves, availedfromcurrent,
                 leaveavailed, totalleavesearned, fk_insUserID, fk_insDateID, fk_updUserID, fk_updDateID, dated)
                VALUES (?, ?, 2, 0, 0, 0, ?, ?, ?, ?, ?, GETDATE())
                """,
                [new_pk, emp_id, new_total, user_id, dt_id, user_id, dt_id],
            )
        return True

    @staticmethod
    def get_employee_leave_details_report(filters):
        """Matches live SAL_EmpLeaveDetails.aspx (Type = 'Leave' or 'Balance')."""
        rtype = (filters.get("type") or "Leave").strip()
        ctrl = (filters.get("controlling_id") or "").strip()
        ddo = (filters.get("ddo_id") or "").strip()
        dept = (filters.get("dept_id") or "").strip()
        sec = (filters.get("section_id") or "").strip()
        fdate = _parse_date_iso(filters.get("from_date"))
        tdate = _parse_date_iso(filters.get("to_date"))

        where = ["E.employeeleftstatus = 'N'"]
        params = []
        if ctrl:
            where.append("(E.fk_controllingid = ? OR E.fk_postedcontrollingid = ?)")
            params.extend([ctrl, ctrl])
        if ddo:
            where.append("(E.fk_ddoid = ? OR E.postingddo = ?)")
            params.extend([ddo, ddo])
        if dept:
            where.append("E.fk_deptid = ?")
            params.append(dept)
        if sec:
            where.append("(E.fk_sectionid = ? OR E.fk_postedsectionid = ?)")
            params.extend([sec, sec])

        if rtype == "Balance":
            fy = NavModel.get_current_fin_year()
            lyear = fy.get("Lyear")
            rows = DB.fetch_all(
                f"""
                SELECT TOP 300
                       E.empcode, E.empname, ISNULL(DP.description, '') AS department,
                       ISNULL(DS.designation, '') AS designation,
                       L.leavetype,
                       CASE WHEN L.pk_leaveid = 2 THEN (ISNULL(B.currentyearleaves,0) + ISNULL(B.totalleavesearned,0))
                            ELSE ISNULL(LA.leaveassigned, ISNULL(B.currentyearleaves,0)) END AS total_leaves,
                       ISNULL(B.leaveavailed, 0) AS availed_leaves
                FROM SAL_Employee_Mst E
                LEFT JOIN Department_Mst DP ON E.fk_deptid = DP.pk_deptid
                LEFT JOIN SAL_Designation_Mst DS ON E.fk_desgid = DS.pk_desgid
                INNER JOIN SAL_EmployeeLeave_Details B ON B.fk_empid = E.pk_empid
                INNER JOIN SAL_Leavetype_Mst L ON L.pk_leaveid = B.fk_leaveid
                LEFT JOIN SAL_LeaveAssignment_Details LA ON LA.fk_empid = E.pk_empid AND LA.fk_leaveid = B.fk_leaveid AND LA.fk_yearid = ?
                WHERE {' AND '.join(where)}
                ORDER BY E.empname ASC, L.leavetype ASC
                """,
                [lyear] + params,
            )
            for r in rows:
                t = float(r.get("total_leaves") or 0)
                a = float(r.get("availed_leaves") or 0)
                r["balance"] = round(t - a, 3)
            return rows

        # Default Type == 'Leave': Approved Leave Requests matching live grid columns
        if fdate:
            where.append("R.fromdate >= ?")
            params.append(fdate)
        if tdate:
            where.append("R.todate <= ?")
            params.append(tdate)
        return DB.fetch_all(
            f"""
            SELECT TOP 500
                   R.pk_leavereqid, E.empname, E.empcode, ISNULL(DP.description, '') AS department,
                   L.leavetype,
                   CONVERT(varchar(16), R.submitdate, 103) + ' ' + CONVERT(varchar(5), R.submitdate, 108) AS req_datetime,
                   CONVERT(varchar, R.reqdate, 103) AS req_date_fmt,
                   CONVERT(varchar, R.fromdate, 103) AS from_fmt,
                   CONVERT(varchar, R.todate, 103) AS to_fmt,
                   CASE WHEN R.Stationfromdate IS NULL OR R.Stationfromdate = '1900-01-01' THEN '' ELSE CONVERT(varchar, R.Stationfromdate, 103) END AS sfrom_fmt,
                   CASE WHEN R.Stationtodate IS NULL OR R.Stationtodate = '1900-01-01' THEN '' ELSE CONVERT(varchar, R.Stationtodate, 103) END AS sto_fmt,
                   ISNULL(R.totalleavedays, 0) AS totalleavedays,
                   ISNULL(R.contactno, '') AS contactno,
                   ISNULL(R.reasonforleave, '') AS reasonforleave,
                   ISNULL((SELECT TOP 1 appcomments FROM SAL_Leave_Response_Dtls WHERE fk_leavereqid = R.pk_leavereqid ORDER BY pk_leaverespid DESC), '') AS comments
            FROM SAL_Leave_Request_Mst R
            INNER JOIN SAL_Employee_Mst E ON R.fk_reqempid = E.pk_empid
            LEFT JOIN Department_Mst DP ON E.fk_deptid = DP.pk_deptid
            INNER JOIN SAL_Leavetype_Mst L ON R.fk_leaveid = L.pk_leaveid
            WHERE R.leavestatus = 'A' AND ISNULL(R.iscancelled, 'N') = 'N' AND {' AND '.join(where)}
            ORDER BY R.fromdate DESC
            """,
            params,
        )


class LeaveConfigModel:
    @staticmethod
    def get_leave_types_full():
        return DB.fetch_all("SELECT pk_leaveid, leavetype, shortdesc, leavenature, gender, remarks FROM SAL_Leavetype_Mst ORDER BY leavetype")

    @staticmethod
    def get_leave_type_details(leave_id):
        query = "SELECT D.*, N.nature FROM SAL_Leavetype_Details D INNER JOIN SAL_Nature_Mst N ON D.fk_natureid = N.pk_natureid WHERE D.fk_leaveid = ?"
        return DB.fetch_all(query, [leave_id])

    @staticmethod
    def get_approvers():
        return DB.fetch_all("SELECT pk_empid as id, empname + ' | ' + empcode as name FROM SAL_Employee_Mst WHERE employeeleftstatus='N' ORDER BY empname")

    @staticmethod
    def update_workflow(emp_id, approver_id, user_id):
        return DB.execute(
            "UPDATE SAL_Employee_Mst SET reportingto = ?, fk_updUserID = ?, fk_updDateID = ? WHERE pk_empid = ?",
            [approver_id, user_id, _date_id(), emp_id],
        )


class LeaveModel:
    @staticmethod
    def get_leave_types(emp_id=None, is_admin=False, mode=None):
        """Return exact live-parity Leave Type options per screen/employee."""
        if mode == "assignment":
            # Exact 16 assignable leave types shown on live Employee Leave / CPL Assignment
            return DB.fetch_all(
                """
                SELECT DISTINCT L.pk_leaveid AS id, L.leavetype AS name, L.shortdesc
                FROM SAL_Leavetype_Mst L
                INNER JOIN SAL_Leavetype_Details D ON L.pk_leaveid = D.fk_leaveid
                WHERE ISNULL(L.leavenature, 'N') NOT IN ('H', 'F', 'O')
                  AND L.pk_leaveid <> 2
                ORDER BY L.leavetype ASC
                """
            )
        if mode == "carry_forward":
            # Exact 6 carry-forward leave types shown on live Previous Leave Assign & EL Reconciliation
            return DB.fetch_all(
                """
                SELECT DISTINCT L.pk_leaveid AS id, L.leavetype AS name, L.shortdesc
                FROM SAL_Leavetype_Mst L
                INNER JOIN SAL_Leavetype_Details D ON L.pk_leaveid = D.fk_leaveid
                WHERE ISNULL(D.cf, 0) = 1
                  AND ISNULL(L.leavenature, 'N') NOT IN ('H', 'F', 'O')
                ORDER BY L.leavetype ASC
                """
            )
        if emp_id:
            # Live parity: ONLY leave types assigned to THIS employee in SAL_EmployeeLeave_Details
            # (e.g., for HAU00212: Casual Leave, Duty Leave, Earned Leave, Restricted Holiday, Station Leave)
            return DB.fetch_all(
                """
                SELECT DISTINCT L.pk_leaveid AS id, L.leavetype AS name, L.shortdesc
                FROM SAL_EmployeeLeave_Details B
                INNER JOIN SAL_Leavetype_Mst L ON B.fk_leaveid = L.pk_leaveid
                WHERE B.fk_empid = ?
                  AND ISNULL(L.leavenature, 'N') NOT IN ('H', 'F', 'O')
                ORDER BY L.leavetype ASC
                """,
                [emp_id],
            )
        if is_admin:
            return DB.fetch_all(
                """
                SELECT pk_leaveid AS id, leavetype AS name, shortdesc
                FROM SAL_Leavetype_Mst
                WHERE ISNULL(leavenature, 'N') NOT IN ('H', 'F', 'O')
                ORDER BY leavetype ASC
                """
            )
        return []

    @staticmethod
    def get_employee_full_details(emp_id):
        query = """
            SELECT E.pk_empid, E.empcode, E.manualempcode, E.empname,
                   COALESCE(
                       NULLIF(LTRIM(RTRIM(O.corresContactNo)), ''),
                       NULLIF(LTRIM(RTRIM(O.permanentContactNo)), ''),
                       NULLIF(LTRIM(RTRIM(E.permanentcontactno)), ''),
                       ''
                   ) AS cell_number,
                   COALESCE(
                       NULLIF(LTRIM(RTRIM(O.corresContactNo)), ''),
                       NULLIF(LTRIM(RTRIM(O.permanentContactNo)), ''),
                       NULLIF(LTRIM(RTRIM(E.permanentcontactno)), ''),
                       ''
                   ) AS contact_no,
                   E.fk_locid,
                   ISNULL(PD.designation, ISNULL(D.designation, '')) AS designation,
                   ISNULL(DEPT.description, '') AS department,
                   ISNULL(L.locname, '') AS collegename,
                   ISNULL(DDO.Description, '') AS ddo_name
            FROM SAL_Employee_Mst E
            LEFT JOIN SAL_EmployeeOther_Details O ON E.pk_empid = O.fk_empid
            LEFT JOIN SAL_Designation_Mst D ON E.fk_desgid = D.pk_desgid
            LEFT JOIN SAL_Designation_Mst PD ON E.fk_pdesgid = PD.pk_desgid
            LEFT JOIN Department_Mst DEPT ON E.fk_deptid = DEPT.pk_deptid
            LEFT JOIN Location_Mst L ON E.fk_locid = L.pk_locid
            LEFT JOIN DDO_Mst DDO ON E.fk_ddoid = DDO.pk_ddoid
            WHERE E.pk_empid = ?
        """
        return DB.fetch_one(query, [emp_id])

    @staticmethod
    def get_dashboard_stats(emp_id, user_id):
        fy = NavModel.get_current_fin_year()
        d1, d2 = fy["date1"], fy["date2"]
        total_fy = DB.fetch_scalar(
            "SELECT COUNT(*) FROM SAL_Leave_Request_Mst WHERE fromdate BETWEEN ? AND ?",
            [d1, d2],
        )
        pending_ro = DB.fetch_scalar(
            "SELECT COUNT(*) FROM SAL_Leave_Request_Mst WHERE fk_reportingto = ? AND leavestatus = 'S' AND ISNULL(iscancelled,'N') = 'N'",
            [emp_id],
        ) if emp_id else 0
        pending_all = DB.fetch_scalar(
            "SELECT COUNT(*) FROM SAL_Leave_Request_Mst WHERE leavestatus = 'S' AND ISNULL(iscancelled,'N') = 'N' AND fromdate BETWEEN ? AND ?",
            [d1, d2],
        )
        approved_fy = DB.fetch_scalar(
            "SELECT COUNT(*) FROM SAL_Leave_Request_Mst WHERE leavestatus = 'A' AND ISNULL(iscancelled,'N') = 'N' AND fromdate BETWEEN ? AND ?",
            [d1, d2],
        )
        rejected_fy = DB.fetch_scalar(
            "SELECT COUNT(*) FROM SAL_Leave_Request_Mst WHERE leavestatus = 'R' AND fromdate BETWEEN ? AND ?",
            [d1, d2],
        )
        adj_pending = DB.fetch_scalar(
            "SELECT COUNT(*) FROM SAL_LeaveAdjustmentRequest_Mst WHERE leaveadjstatus = 'S'"
        )
        recent = DB.fetch_all(
            """
            SELECT TOP 10 R.pk_leavereqid, E.empname, E.empcode, L.leavetype,
                   CONVERT(varchar, R.reqdate, 103) AS reqdate_fmt,
                   CONVERT(varchar, R.fromdate, 103) AS from_fmt,
                   CONVERT(varchar, R.todate, 103) AS to_fmt,
                   R.totalleavedays,
                   CASE WHEN R.leavestatus='A' THEN 'Approved'
                        WHEN R.leavestatus='R' THEN 'Rejected'
                        WHEN R.iscancelled='Y' THEN 'Cancelled'
                        ELSE 'Pending' END AS status_label
            FROM SAL_Leave_Request_Mst R
            INNER JOIN SAL_Employee_Mst E ON R.fk_reqempid = E.pk_empid
            INNER JOIN SAL_Leavetype_Mst L ON R.fk_leaveid = L.pk_leaveid
            ORDER BY R.pk_leavereqid DESC
            """
        )
        return {
            "total_applied": total_fy,
            "pending": pending_ro,
            "pending_all": pending_all,
            "approved": approved_fy,
            "rejected": rejected_fy,
            "adj_pending": adj_pending,
            "fy_label": f"{fy.get('Lyear', '')}",
            "recent": recent,
        }

    @staticmethod
    def get_recommended_for(emp_id):
        query = """
            SELECT R.pk_leavereqid as id, E.empname as EmployeeName, L.leavetype as LeaveType,
                   CONVERT(varchar, R.fromdate, 103) as FromDate,
                   CONVERT(varchar, R.todate, 103) as ToDate,
                   R.totalleavedays as Days, R.reasonforleave as Reason,
                   R.contactno as Contact, '' as Comment
            FROM SAL_Leave_Request_Mst R
            INNER JOIN SAL_Employee_Mst E ON R.fk_reqempid = E.pk_empid
            INNER JOIN SAL_Leavetype_Mst L ON R.fk_leaveid = L.pk_leaveid
            WHERE (R.recommendEmpCode = ? OR R.recommendEmpCode2 = ? OR R.recommendEmpCode3 = ?)
              AND R.leavestatus = 'S' AND ISNULL(R.iscancelled, 'N') = 'N'
        """
        return DB.fetch_all(query, [emp_id, emp_id, emp_id])

    @staticmethod
    def get_leave_balance(emp_id):
        """Exact live gvEmpLeaves query using live SQL Server scalar functions (cached with instant write invalidation)."""
        if not emp_id:
            return []
        from app.cache import data_cache, cached_call
        return cached_call(
            data_cache, ('leave_balance_v1', str(emp_id).strip()), 60.0,
            lambda: LeaveModel._get_leave_balance_uncached(emp_id),
        )

    @staticmethod
    def _get_leave_balance_uncached(emp_id):
        query = """
            SELECT L.leavetype, L.pk_leaveid,
                   (ISNULL(B.currentyearleaves, 0) + ISNULL(B.totalleavesearned, 0)) AS total,
                   ISNULL(dbo.SAL_FN_GetAvailedLeave(?, L.pk_leaveid), 0) AS availed,
                   ISNULL(dbo.SAL_FN_GetAdjustedLeave(?, L.pk_leaveid), 0) AS adjusted,
                   ISNULL(dbo.SAL_FN_GetAppliedLeave(?, L.pk_leaveid), 0) AS applied
            FROM SAL_EmployeeLeave_Details B
            INNER JOIN SAL_Leavetype_Mst L ON B.fk_leaveid = L.pk_leaveid
            WHERE B.fk_empid = ?
              AND L.pk_leaveid <> 44
              AND ISNULL(L.leavenature, 'N') NOT IN ('H', 'F', 'O')
              AND (
                  (ISNULL(B.currentyearleaves, 0) + ISNULL(B.totalleavesearned, 0)) > 0
                  OR ISNULL(dbo.SAL_FN_GetAvailedLeave(?, L.pk_leaveid), 0) > 0
                  OR ISNULL(dbo.SAL_FN_GetAppliedLeave(?, L.pk_leaveid), 0) > 0
              )
            ORDER BY L.leavetype ASC
        """
        res = DB.fetch_all(query, [emp_id, emp_id, emp_id, emp_id, emp_id, emp_id])
        for r in res:
            t = float(r.get("total") or 0)
            v = float(r.get("availed") or 0)
            adj = float(r.get("adjusted") or 0)
            app = float(r.get("applied") or 0)
            r["total"] = t
            r["availed"] = v
            r["adjusted"] = adj
            r["applied"] = app
            r["balance"] = round(t - v, 3)
            r["applied_balance"] = round((t - v) - app, 3)
        return res

    @staticmethod
    def get_leave_summary(emp_id):
        return LeaveModel.get_leave_balance(emp_id)

    @staticmethod
    def get_request_details(req_id):
        query = """
            SELECT R.*, L.leavetype as LeaveTypeName,
                   E.empname as RequesterName, E.empcode as RequesterCode,
                   ISNULL(DS.designation, '') AS RequesterDesg,
                   ISNULL(DP.description, '') AS RequesterDept,
                   ISNULL(REP.empname, '') as ReportingName, ISNULL(REP.empcode, '') as ReportingCode,
                   ISNULL(RDS.designation, '') AS ReportingDesg
            FROM SAL_Leave_Request_Mst R
            INNER JOIN SAL_Leavetype_Mst L ON R.fk_leaveid = L.pk_leaveid
            INNER JOIN SAL_Employee_Mst E ON R.fk_reqempid = E.pk_empid
            LEFT JOIN SAL_Designation_Mst DS ON E.fk_desgid = DS.pk_desgid
            LEFT JOIN Department_Mst DP ON E.fk_deptid = DP.pk_deptid
            LEFT JOIN SAL_Employee_Mst REP ON R.fk_reportingto = REP.pk_empid
            LEFT JOIN SAL_Designation_Mst RDS ON REP.fk_desgid = RDS.pk_desgid
            WHERE R.pk_leavereqid = ?
        """
        mst = DB.fetch_one(query, [req_id])
        if not mst:
            return None
        dtls = DB.fetch_all(
            """
            SELECT CONVERT(varchar, D.leavedate, 103) AS leavedate_fmt,
                   DATENAME(dw, D.leavedate) AS day_name,
                   L.leavetype,
                   ISNULL(D.ishalfday, 0) AS ishalfday,
                   ISNULL(D.halfdaytype, 'N') AS halfdaytype
            FROM SAL_Leave_Request_Dtls D
            INNER JOIN SAL_Leavetype_Mst L ON D.fk_leaveid = L.pk_leaveid
            WHERE D.fk_leavereqid = ?
            ORDER BY D.leavedate ASC
            """,
            [req_id],
        )
        try:
            followups = DB.fetch_all(
                """
                SELECT ISNULL(E.empname, ISNULL(U.name, R.fk_responseby)) AS approver_name,
                       ISNULL(DS.designation, '') AS approver_desg,
                       CASE R.leavestatus
                           WHEN 'A' THEN 'Approved'
                           WHEN 'R' THEN 'Rejected'
                           WHEN 'M' THEN 'Recommended'
                           ELSE 'Assigned'
                       END AS status_label,
                       CASE WHEN R.responsedate IS NULL THEN '--' ELSE CONVERT(varchar, R.responsedate, 103) END AS resp_date,
                       ISNULL(R.appcomments, '--') AS comments
                FROM SAL_Leave_Response_Dtls R
                LEFT JOIN UM_Users_Mst U ON R.fk_responseby = U.pk_userId
                LEFT JOIN SAL_Employee_Mst E ON U.fk_empId = E.pk_empid
                LEFT JOIN SAL_Designation_Mst DS ON E.fk_desgid = DS.pk_desgid
                WHERE R.fk_leavereqid = ?
                ORDER BY R.pk_leaverespid ASC
                """,
                [req_id],
            )
        except Exception:
            followups = []
        if not followups:
            rep_label = mst.get('ReportingName') or ''
            if mst.get('ReportingDesg'):
                rep_label = f"{rep_label} | {mst['ReportingDesg']}"
            st_map = {'A': 'Approved', 'R': 'Rejected', 'M': 'Recommended', 'S': 'Assigned'}
            followups = [{
                'approver_name': rep_label or '--',
                'approver_desg': '',
                'status_label': st_map.get(mst.get('leavestatus'), 'Assigned'),
                'resp_date': '--',
                'comments': '--',
            }]
        return {"master": mst, "details": dtls, "followups": followups}

    @staticmethod
    def take_action(req_id, status, user_id, emp_id, comments=""):
        if not req_id or not str(req_id).strip():
            return False, "warning", "No leave request selected to submit."
        conn = DB.get_connection()
        cursor = conn.cursor()
        dt_id = _date_id()
        try:
            cursor.execute(
                """
                SELECT fk_reqempid, fk_leaveid, totalleavedays, fromdate, todate, reasonforleave, HPLWMed, contactno, reqdate, leavestatus
                FROM SAL_Leave_Request_Mst
                WHERE pk_leavereqid = ? AND fk_reportingto = ?
                """,
                [req_id, emp_id],
            )
            row = cursor.fetchone()
            if not row:
                return False, "danger", "Action failed (request not found or not assigned to your reporting queue)."
            columns = [column[0] for column in cursor.description]
            req = dict(zip(columns, row))
            cur_st = (req.get("leavestatus") or "").strip().upper()
            if cur_st in ("A", "R"):
                cur_label = "Approved" if cur_st == "A" else "Rejected"
                return False, "warning", f"This leave request is already {cur_label}."
            if status == "M" and cur_st == "M":
                return False, "warning", "This leave request is already Recommended."

            # 1. Update Master Status
            cursor.execute(
                "UPDATE SAL_Leave_Request_Mst SET leavestatus = ?, responsedate = GETDATE(), fk_responseby = ?, fk_updUserID = ?, fk_updDateID = ? WHERE pk_leavereqid = ?",
                [status, user_id, user_id, dt_id, req_id],
            )

            # 2. Log Response Detail ONCE (fixed duplicate insert bug!)
            cursor.execute(
                """
                INSERT INTO SAL_Leave_Response_Dtls
                (fk_reqempid, fk_leavereqid, fk_approverid, appcomments, leavestatus, approvelevel, reassigndate, approvedate, appfromdate, apptodate)
                VALUES (?, ?, ?, ?, ?, 0, GETDATE(), GETDATE(), ?, ?)
                """,
                [req["fk_reqempid"], req_id, emp_id, comments, status, req["fromdate"], req["todate"]],
            )

            if status == "A":
                fy = NavModel.get_current_fin_year()
                fin_id = fy["pk_finid"]
                taken_id = f"LT-{req_id}"[:15]

                # Insert into SAL_LeavesTaken_Mst
                cursor.execute(
                    """
                    INSERT INTO SAL_LeavesTaken_Mst
                    (pk_leavetakenid, fk_leavereqid, fk_empid, fk_leaveid, fromdate, todate,
                     totalleavedays, leavetaken, remarks, reqdate, contactno, fk_finid,
                     fk_insUserID, fk_insDateID, fk_updUserID, fk_updDateID, HPLWMed)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    [
                        taken_id, req_id, req["fk_reqempid"], req["fk_leaveid"],
                        req["fromdate"], req["todate"], req["totalleavedays"], req["totalleavedays"],
                        comments or req["reasonforleave"], req["reqdate"], req["contactno"], fin_id,
                        user_id, dt_id, user_id, dt_id, 1 if req["HPLWMed"] else 0,
                    ],
                )

                # Copy day-wise breakup into SAL_LeavesTaken_Details
                cursor.execute(
                    "SELECT fk_leaveid, leavedate, ISNULL(ishalfday,0), ISNULL(halfdaytype,'N'), ISNULL(remarks,'') FROM SAL_Leave_Request_Dtls WHERE fk_leavereqid = ? ORDER BY leavedate",
                    [req_id],
                )
                req_dtls = cursor.fetchall()
                for idx, drow in enumerate(req_dtls, 1):
                    cursor.execute(
                        """
                        INSERT INTO SAL_LeavesTaken_Details
                        (fk_leavetakenid, sno, fk_leaveid, dated, ishalfday, isapproved, remarks, isadjust, fk_updUserID, fk_updDateID, halfdaytype)
                        VALUES (?, ?, ?, ?, ?, 1, ?, 0, ?, ?, ?)
                        """,
                        [taken_id, idx, drow[0], drow[1], drow[2], drow[4], user_id, dt_id, drow[3]],
                    )

            conn.commit()
            verb = "Approved" if status == "A" else ("Recommended" if status == "M" else "Rejected")
            return True, "success", f"Leave request {verb} successfully."
        except Exception as e:
            conn.rollback()
            raise e
        finally:
            if not has_app_context():
                conn.close()

    @staticmethod
    def save_leave_request(data, user_id):
        conn = DB.get_connection()
        cursor = conn.cursor()
        dt_id = _date_id()
        try:
            req_time = data.get("req_time") if data.get("is_short") else None
            s_from = data.get("station_from") or None
            s_to = data.get("station_to") or None
            extend_id = data.get("extend_id") or None

            sql = """
                INSERT INTO SAL_Leave_Request_Mst
                (fk_requesterid, fk_reqempid, reqdate, fk_leaveid, fromdate, todate,
                 totaldays, totalleavedays, reasonforleave, contactno, issubmit,
                 submitdate, iscancelled, fk_reportingto, leavestatus, fk_insUserID,
                 fk_insDateID, fk_updUserID, fk_updDateID, fk_locid, recommendEmpCode,
                 recommendEmpCode2, recommendEmpCode3, Stationfromdate, Stationtodate,
                 HPLWMed, HPLFStd, addInstitution, CommutedLeave, IsShortLeave,
                 StartTime, StationStartTime, StationEndTime, Extend_pk_leavereqid)
                OUTPUT INSERTED.pk_leavereqid
                VALUES (?, ?, CONVERT(date, GETDATE()), ?, ?, ?, ?, ?, ?, ?, 'Y',
                        GETDATE(), 'N', ?, 'S', ?, ?, ?, ?, ?, ?, ?,
                        ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """
            params = [
                user_id, data["emp_id"], data["leave_id"], data["from_date"], data["to_date"],
                _safe_float(data.get("total_days"), 0), _safe_float(data.get("leave_days"), 0), data.get("reason"),
                data.get("contact"), data.get("reporting_to"), user_id, dt_id, user_id, dt_id,
                data.get("loc_id"), data.get("rec1"), data.get("rec2"), data.get("rec3"),
                s_from, s_to, 1 if data.get("is_medical") else 0, 1 if data.get("is_study") else 0,
                data.get("add_inst"), 1 if data.get("is_commuted") else 0,
                1 if data.get("is_short") else 0, req_time,
                data.get("station_start_time"), data.get("station_end_time"), extend_id,
            ]
            cursor.execute(sql, params)
            req_id = cursor.fetchone()[0]

            half_set = set(data.get("half_day_dates") or [])
            _, _, rows = LeaveModel.calculate_breakup(
                data["from_date"], data["to_date"], data.get("loc_id"),
                data["emp_id"], data["leave_id"],
                is_short=bool(data.get("is_short")),
                is_commuted=bool(data.get("is_commuted")),
                half_day_dates=half_set,
            )
            for r in rows:
                if not r.get("counted", True):
                    continue
                d_obj = datetime.strptime(r["date"], "%d/%m/%Y")
                is_hd = 1 if r["date"] in half_set else 0
                hd_type = "F" if is_hd else "N"
                cursor.execute(
                    """
                    INSERT INTO SAL_Leave_Request_Dtls
                    (fk_leavereqid, fk_leaveid, leavedate, ishalfday, halfdaytype, remarks)
                    VALUES (?, ?, ?, ?, ?, '')
                    """,
                    [req_id, data["leave_id"], d_obj, is_hd, hd_type],
                )

            conn.commit()
            return req_id
        except Exception as e:
            conn.rollback()
            raise e
        finally:
            if not has_app_context():
                conn.close()

    @staticmethod
    def save_leave_transaction(data, user_id):
        """Admin direct Leave Transaction entry/update in SAL_LeavesTaken_Mst + SAL_LeavesTaken_Details."""
        conn = DB.get_connection()
        cursor = conn.cursor()
        dt_id = _date_id()
        try:
            emp_id = data["emp_id"]
            leave_id = data["leave_id"]
            from_date = data["from_date"]
            to_date = data["to_date"]
            loc_id = data.get("loc_id")
            total_days = _safe_float(data.get("leave_days"), 0.0)
            if total_days <= 0:
                total_days, _, rows = LeaveModel.calculate_breakup(from_date, to_date, loc_id, emp_id, leave_id)
            else:
                _, _, rows = LeaveModel.calculate_breakup(from_date, to_date, loc_id, emp_id, leave_id)
            if total_days <= 0:
                raise ValueError("Calculated leave days must be greater than 0.")

            fy = NavModel.get_current_fin_year()
            fin_id = fy.get("pk_finid")
            taken_id = (data.get("taken_id") or "").strip()

            if taken_id:
                cursor.execute(
                    """
                    UPDATE SAL_LeavesTaken_Mst
                    SET fk_leaveid=?, fromdate=?, todate=?, leavetaken=?, totalleavedays=?,
                        remarks=?, contactno=?, HPLWMed=?, fk_updUserID=?, fk_updDateID=?
                    WHERE pk_leavetakenid=?
                    """,
                    [
                        leave_id, from_date, to_date, total_days, total_days,
                        data.get("remarks") or "", data.get("contact") or "",
                        1 if data.get("is_medical") else 0, user_id, dt_id, taken_id,
                    ],
                )
                cursor.execute("DELETE FROM SAL_LeavesTaken_Details WHERE fk_leavetakenid = ?", [taken_id])
            else:
                taken_id = _next_str_pk("SAL_LeavesTaken_Mst", "pk_leavetakenid", "TR")
                cursor.execute(
                    """
                    INSERT INTO SAL_LeavesTaken_Mst
                    (pk_leavetakenid, fk_empid, fk_finid, fk_leaveid, fromdate, todate,
                     leavetaken, totalleavedays, remarks, reqdate, contactno,
                     fk_insUserID, fk_insDateID, fk_updUserID, fk_updDateID, HPLWMed, RequestBy)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, CONVERT(date, GETDATE()), ?, ?, ?, ?, ?, ?, 'ADMIN')
                    """,
                    [
                        taken_id, emp_id, fin_id, leave_id, from_date, to_date,
                        total_days, total_days, data.get("remarks") or "", data.get("contact") or "",
                        user_id, dt_id, user_id, dt_id, 1 if data.get("is_medical") else 0,
                    ],
                )

            for idx, r in enumerate([x for x in rows if x.get("counted", True)], 1):
                d_obj = datetime.strptime(r["date"], "%d/%m/%Y")
                cursor.execute(
                    """
                    INSERT INTO SAL_LeavesTaken_Details
                    (fk_leavetakenid, sno, fk_leaveid, dated, ishalfday, isapproved, remarks, isadjust, fk_updUserID, fk_updDateID, halfdaytype)
                    VALUES (?, ?, ?, ?, 0, 1, ?, 0, ?, ?, 'N')
                    """,
                    [taken_id, idx, leave_id, d_obj, data.get("remarks") or "", user_id, dt_id],
                )

            conn.commit()
            return taken_id
        except Exception as e:
            conn.rollback()
            raise e
        finally:
            if not has_app_context():
                conn.close()

    @staticmethod
    def delete_leave_transaction(taken_id):
        DB.execute("DELETE FROM SAL_LeavesTaken_Details WHERE fk_leavetakenid = ?", [taken_id])
        return DB.execute("DELETE FROM SAL_LeavesTaken_Mst WHERE pk_leavetakenid = ?", [taken_id])

    @staticmethod
    def get_leave_request_for_edit(req_id, user_id):
        query = """
            SELECT R.pk_leavereqid as id, R.fk_leaveid as leave_id,
                   CONVERT(varchar, R.fromdate, 23) as from_iso,
                   CONVERT(varchar, R.todate, 23) as to_iso,
                   CONVERT(varchar, R.Stationfromdate, 23) as station_from_iso,
                   CONVERT(varchar, R.Stationtodate, 23) as station_to_iso,
                   R.totaldays, R.totalleavedays, R.reasonforleave as reason, R.contactno as contact,
                   R.fk_reportingto as reporting_to,
                   (RO.empname + ' | ' + RO.empcode + ' | ' + ISNULL(ROD.designation, '')) as reporting_to_name,
                   R.recommendEmpCode as rec1, R.recommendEmpCode2 as rec2, R.recommendEmpCode3 as rec3,
                   (R1.empname + ' | ' + R1.empcode + ' | ' + ISNULL(R1D.designation, '')) as rec1_name,
                   (R2.empname + ' | ' + R2.empcode + ' | ' + ISNULL(R2D.designation, '')) as rec2_name,
                   (R3.empname + ' | ' + R3.empcode + ' | ' + ISNULL(R3D.designation, '')) as rec3_name,
                   R.HPLWMed as is_medical, R.HPLFStd as is_study, R.CommutedLeave as is_commuted,
                   R.addInstitution as add_inst, R.IsShortLeave as is_short,
                   R.StartTime as start_time, R.StationStartTime as station_start_time,
                   R.StationEndTime as station_end_time, R.leavestatus, R.iscancelled
            FROM SAL_Leave_Request_Mst R
            LEFT JOIN SAL_Employee_Mst RO ON R.fk_reportingto = RO.pk_empid
            LEFT JOIN SAL_Designation_Mst ROD ON RO.fk_desgid = ROD.pk_desgid
            LEFT JOIN SAL_Employee_Mst R1 ON R.recommendEmpCode = R1.pk_empid
            LEFT JOIN SAL_Designation_Mst R1D ON R1.fk_desgid = R1D.pk_desgid
            LEFT JOIN SAL_Employee_Mst R2 ON R.recommendEmpCode2 = R2.pk_empid
            LEFT JOIN SAL_Designation_Mst R2D ON R2.fk_desgid = R2D.pk_desgid
            LEFT JOIN SAL_Employee_Mst R3 ON R.recommendEmpCode3 = R3.pk_empid
            LEFT JOIN SAL_Designation_Mst R3D ON R3.fk_desgid = R3D.pk_desgid
            WHERE R.pk_leavereqid = ? AND R.fk_requesterid = ?
        """
        row = DB.fetch_one(query, [req_id, user_id])
        if row:
            hd_rows = DB.fetch_all(
                "SELECT CONVERT(varchar, leavedate, 103) AS d FROM SAL_Leave_Request_Dtls WHERE fk_leavereqid = ? AND ISNULL(ishalfday, 0) = 1",
                [req_id],
            )
            row["half_days"] = [r["d"] for r in hd_rows]
        return row

    @staticmethod
    def update_leave_request(req_id, data, user_id):
        conn = DB.get_connection()
        cursor = conn.cursor()
        dt_id = _date_id()
        try:
            cursor.execute(
                "SELECT pk_leavereqid FROM SAL_Leave_Request_Mst WHERE pk_leavereqid = ? AND fk_requesterid = ? AND leavestatus = 'S' AND ISNULL(iscancelled,'N') = 'N'",
                [req_id, user_id],
            )
            if not cursor.fetchone():
                return False

            req_time = data.get("req_time") if data.get("is_short") else None
            s_from = data.get("station_from") or None
            s_to = data.get("station_to") or None

            sql = """
                UPDATE SAL_Leave_Request_Mst SET
                fk_leaveid = ?, fromdate = ?, todate = ?, totaldays = ?, totalleavedays = ?,
                reasonforleave = ?, contactno = ?, fk_reportingto = ?, recommendEmpCode = ?,
                recommendEmpCode2 = ?, recommendEmpCode3 = ?, Stationfromdate = ?,
                Stationtodate = ?, HPLWMed = ?, HPLFStd = ?, addInstitution = ?,
                CommutedLeave = ?, IsShortLeave = ?, StartTime = ?,
                StationStartTime = ?, StationEndTime = ?, fk_updUserID = ?,
                fk_updDateID = ?
                WHERE pk_leavereqid = ? AND fk_requesterid = ?
            """
            params = [
                data["leave_id"], data["from_date"], data["to_date"],
                _safe_float(data.get("total_days"), 0), _safe_float(data.get("leave_days"), 0), data.get("reason"),
                data.get("contact"), data.get("reporting_to"), data.get("rec1"),
                data.get("rec2"), data.get("rec3"), s_from, s_to,
                1 if data.get("is_medical") else 0, 1 if data.get("is_study") else 0,
                data.get("add_inst"), 1 if data.get("is_commuted") else 0,
                1 if data.get("is_short") else 0, req_time,
                data.get("station_start_time"), data.get("station_end_time"),
                user_id, dt_id, req_id, user_id,
            ]
            cursor.execute(sql, params)
            cursor.execute("DELETE FROM SAL_Leave_Request_Dtls WHERE fk_leavereqid = ?", [req_id])

            half_set = set(data.get("half_day_dates") or [])
            _, _, rows = LeaveModel.calculate_breakup(
                data["from_date"], data["to_date"], data.get("loc_id"),
                data["emp_id"], data["leave_id"],
                is_short=bool(data.get("is_short")),
                is_commuted=bool(data.get("is_commuted")),
                half_day_dates=half_set,
            )
            for r in rows:
                if not r.get("counted", True):
                    continue
                d_obj = datetime.strptime(r["date"], "%d/%m/%Y")
                is_hd = 1 if r["date"] in half_set else 0
                hd_type = "F" if is_hd else "N"
                cursor.execute(
                    """
                    INSERT INTO SAL_Leave_Request_Dtls
                    (fk_leavereqid, fk_leaveid, leavedate, ishalfday, halfdaytype, remarks)
                    VALUES (?, ?, ?, ?, ?, '')
                    """,
                    [req_id, data["leave_id"], d_obj, is_hd, hd_type],
                )
            conn.commit()
            return True
        except Exception as e:
            conn.rollback()
            raise e
        finally:
            if not has_app_context():
                conn.close()

    @staticmethod
    def cancel_leave_request(req_id, user_id):
        exists = DB.fetch_one(
            "SELECT pk_leavereqid FROM SAL_Leave_Request_Mst WHERE pk_leavereqid = ? AND fk_requesterid = ? AND leavestatus = 'S' AND ISNULL(iscancelled,'N') = 'N'",
            [req_id, user_id],
        )
        if not exists:
            return False
        return DB.execute(
            "UPDATE SAL_Leave_Request_Mst SET iscancelled = 'Y', fk_updUserID = ?, fk_updDateID = ? WHERE pk_leavereqid = ? AND fk_requesterid = ?",
            [user_id, _date_id(), req_id, user_id],
        )

    @staticmethod
    def get_reporting_officer(empid):
        if not empid:
            return None
        emp = DB.fetch_one(
            "SELECT pk_empid, fk_deptid, fk_controllingid, reportingto FROM SAL_Employee_Mst WHERE pk_empid = ?",
            [empid],
        )
        if not emp:
            return None
        is_hod = False
        dept = None
        if emp["fk_deptid"]:
            dept = DB.fetch_one("SELECT Hod_Id, Description FROM Department_Mst WHERE pk_deptid = ?", [emp["fk_deptid"]])
            if dept and dept["Hod_Id"] == empid:
                is_hod = True
        if not is_hod and dept and dept["Hod_Id"]:
            res = DB.fetch_one(
                "SELECT RO.pk_empid as id, RO.empname + ' | ' + RO.empcode + ' | ' + ISNULL(D.designation, '') as name FROM SAL_Employee_Mst RO LEFT JOIN SAL_Designation_Mst D ON RO.fk_desgid = D.pk_desgid WHERE RO.pk_empid = ?",
                [dept["Hod_Id"]],
            )
            if res:
                return res
        if emp["fk_controllingid"]:
            res = DB.fetch_one(
                "SELECT RO.pk_empid as id, RO.empname + ' | ' + RO.empcode + ' | ' + ISNULL(D.designation, '') as name FROM Sal_ControllingOffice_Mst C INNER JOIN SAL_Employee_Mst RO ON C.ControllingOfficer_Id = RO.pk_empid LEFT JOIN SAL_Designation_Mst D ON RO.fk_desgid = D.pk_desgid WHERE C.pk_Controllid = ?",
                [emp["fk_controllingid"]],
            )
            if res and res["id"] != empid:
                return res
        if emp["reportingto"]:
            res = DB.fetch_one(
                "SELECT RO.pk_empid as id, RO.empname + ' | ' + RO.empcode + ' | ' + ISNULL(D.designation, '') as name FROM SAL_Employee_Mst RO LEFT JOIN SAL_Designation_Mst D ON RO.fk_desgid = D.pk_desgid WHERE RO.pk_empid = ?",
                [emp["reportingto"]],
            )
            if res and res["id"] != empid:
                return res
        return DB.fetch_one(
            "SELECT TOP 1 RO.pk_empid as id, RO.empname + ' | ' + RO.empcode + ' | ' + ISNULL(D.designation, '') as name FROM SAL_Leave_Request_Mst R INNER JOIN SAL_Employee_Mst RO ON R.fk_reportingto = RO.pk_empid LEFT JOIN SAL_Designation_Mst D ON RO.fk_desgid = D.pk_desgid WHERE R.fk_reqempid = ? AND R.leavestatus = 'A' ORDER BY R.reqdate DESC",
            [empid],
        )

    @staticmethod
    def get_pending_approvals_count(emp_id, search_name=None, search_date=None):
        where = "R.fk_reportingto = ? AND R.leavestatus = 'S' AND ISNULL(R.iscancelled,'N') = 'N'"
        params = [emp_id]
        if search_name:
            where += " AND (E.empname LIKE ? OR E.empcode LIKE ?)"
            params.extend([f"%{search_name}%", f"%{search_name}%"])
        if search_date:
            where += " AND CONVERT(date, R.fromdate) = ?"
            params.append(search_date)
        return DB.fetch_scalar(
            f"SELECT COUNT(*) FROM SAL_Leave_Request_Mst R INNER JOIN SAL_Employee_Mst E ON R.fk_reqempid = E.pk_empid WHERE {where}",
            params,
        )

    @staticmethod
    def get_pending_approvals(emp_id, page=1, per_page=10, search_name=None, search_date=None):
        offset = (page - 1) * per_page
        where = "R.fk_reportingto = ? AND R.leavestatus = 'S' AND ISNULL(R.iscancelled,'N') = 'N'"
        params = [emp_id]
        if search_name:
            where += " AND (E.empname LIKE ? OR E.empcode LIKE ?)"
            params.extend([f"%{search_name}%", f"%{search_name}%"])
        if search_date:
            where += " AND CONVERT(date, R.fromdate) = ?"
            params.append(search_date)
        query = f"""
            SELECT R.pk_leavereqid as RequestID, E.pk_empid as emp_id, E.empname as EmployeeName, E.empcode,
                   CASE WHEN ISNULL(R.IsShortLeave, 0) = 1 THEN (L.leavetype + ' (Short Leave)') ELSE L.leavetype END as LeaveType,
                   CONVERT(varchar, R.reqdate, 103) as RequestDate,
                   CASE
                       WHEN R.submitdate IS NOT NULL AND CONVERT(varchar(5), R.submitdate, 108) <> '00:00' THEN CONVERT(varchar(5), R.submitdate, 108)
                       WHEN R.responsedate IS NOT NULL AND CONVERT(varchar(5), R.responsedate, 108) <> '00:00' THEN CONVERT(varchar(5), R.responsedate, 108)
                       ELSE ISNULL(R.StartTime, '')
                   END as RequestTime,
                   CONVERT(varchar, R.fromdate, 103) as FromDate,
                   CONVERT(varchar, R.todate, 103) as ToDate,
                   CASE WHEN R.Stationfromdate IS NULL OR R.Stationfromdate = '1900-01-01' THEN ''
                        ELSE CONVERT(varchar, R.Stationfromdate, 103) + CASE WHEN ISNULL(R.StationStartTime, '') <> '' THEN '(' + R.StationStartTime + ')' ELSE '' END END as SFrom,
                   CASE WHEN R.Stationtodate IS NULL OR R.Stationtodate = '1900-01-01' THEN ''
                        ELSE CONVERT(varchar, R.Stationtodate, 103) + CASE WHEN ISNULL(R.StationEndTime, '') <> '' THEN '(' + R.StationEndTime + ')' ELSE '' END END as STo,
                   CASE WHEN ISNULL(R.IsShortLeave, 0) = 1 THEN ISNULL(R.StartTime, '') ELSE '' END as ShortStartTime,
                   CASE WHEN R.Extend_pk_leavereqid IS NOT NULL THEN 'Extend' ELSE '' END as AdjType,
                   R.totalleavedays as Days, R.leavestatus, R.contactno, R.reasonforleave as Reason
            FROM SAL_Leave_Request_Mst R
            INNER JOIN SAL_Employee_Mst E ON R.fk_reqempid = E.pk_empid
            INNER JOIN SAL_Leavetype_Mst L ON R.fk_leaveid = L.pk_leaveid
            WHERE {where}
            ORDER BY R.reqdate DESC, R.pk_leavereqid DESC
            OFFSET {offset} ROWS FETCH NEXT {per_page} ROWS ONLY
        """
        return DB.fetch_all(query, params)

    @staticmethod
    def get_approved_recent(emp_id, page=1, per_page=10, search_name=None, search_date=None):
        offset = (page - 1) * per_page
        where = "R.fk_reportingto = ? AND R.leavestatus = 'A' AND ISNULL(R.iscancelled, 'N') = 'N'"
        params = [emp_id]
        if search_name:
            where += " AND (E.empname LIKE ? OR E.empcode LIKE ?)"
            params.extend([f"%{search_name}%", f"%{search_name}%"])
        if search_date:
            where += " AND CONVERT(date, R.fromdate) = ?"
            params.append(search_date)
        total = DB.fetch_scalar(
            f"SELECT COUNT(*) FROM SAL_Leave_Request_Mst R INNER JOIN SAL_Employee_Mst E ON R.fk_reqempid = E.pk_empid WHERE {where}",
            params,
        )
        query = f"""
            SELECT R.pk_leavereqid as RequestID, E.empname as EmployeeName, E.empcode,
                   CASE WHEN ISNULL(R.IsShortLeave, 0) = 1 THEN (L.leavetype + ' (Short Leave)') ELSE L.leavetype END as LeaveType,
                   CONVERT(varchar, R.reqdate, 103) as RequestDate,
                   COALESCE(
                       (SELECT CONVERT(varchar(5), MIN(RD.reassigndate), 108) FROM SAL_Leave_Response_Dtls RD WHERE RD.fk_leavereqid = R.pk_leavereqid AND RD.reassigndate IS NOT NULL),
                       CASE
                           WHEN R.submitdate IS NOT NULL AND CONVERT(varchar(5), R.submitdate, 108) <> '00:00' THEN CONVERT(varchar(5), R.submitdate, 108)
                           WHEN R.responsedate IS NOT NULL AND CONVERT(varchar(5), R.responsedate, 108) <> '00:00' THEN CONVERT(varchar(5), R.responsedate, 108)
                           ELSE ISNULL(R.StartTime, '')
                       END
                   ) as RequestTime,
                   CONVERT(varchar, R.fromdate, 103) as FromDate,
                   CONVERT(varchar, R.todate, 103) as ToDate,
                   CASE WHEN R.Stationfromdate IS NULL OR R.Stationfromdate = '1900-01-01' THEN ''
                        ELSE CONVERT(varchar, R.Stationfromdate, 103) + CASE WHEN ISNULL(R.StationStartTime, '') <> '' THEN '(' + R.StationStartTime + ')' ELSE '' END END as SFrom,
                   CASE WHEN R.Stationtodate IS NULL OR R.Stationtodate = '1900-01-01' THEN ''
                        ELSE CONVERT(varchar, R.Stationtodate, 103) + CASE WHEN ISNULL(R.StationEndTime, '') <> '' THEN '(' + R.StationEndTime + ')' ELSE '' END END as STo,
                   R.totalleavedays as Days, 'Approved' as Status,
                   CONVERT(varchar, R.responsedate, 103) as ApprovedDate,
                   R.contactno, R.reasonforleave as Reason,
                   ISNULL((SELECT TOP 1 appcomments FROM SAL_Leave_Response_Dtls WHERE fk_leavereqid = R.pk_leavereqid ORDER BY pk_leaverespid DESC), '') as Comments
            FROM SAL_Leave_Request_Mst R
            INNER JOIN SAL_Employee_Mst E ON R.fk_reqempid = E.pk_empid
            INNER JOIN SAL_Leavetype_Mst L ON R.fk_leaveid = L.pk_leaveid
            WHERE {where}
            ORDER BY R.reqdate DESC, R.pk_leavereqid DESC
            OFFSET {offset} ROWS FETCH NEXT {per_page} ROWS ONLY
        """
        return DB.fetch_all(query, params), total

    @staticmethod
    def get_rejected_requests(emp_id, page=1, per_page=10, search_name=None, search_date=None):
        offset = (page - 1) * per_page
        where = "R.fk_reportingto = ? AND R.leavestatus = 'R'"
        params = [emp_id]
        if search_name:
            where += " AND (E.empname LIKE ? OR E.empcode LIKE ?)"
            params.extend([f"%{search_name}%", f"%{search_name}%"])
        if search_date:
            where += " AND CONVERT(date, R.fromdate) = ?"
            params.append(search_date)
        total = DB.fetch_scalar(
            f"SELECT COUNT(*) FROM SAL_Leave_Request_Mst R INNER JOIN SAL_Employee_Mst E ON R.fk_reqempid = E.pk_empid WHERE {where}",
            params,
        )
        query = f"""
            SELECT R.pk_leavereqid as RequestID, E.empname as EmployeeName, E.empcode,
                   CASE WHEN ISNULL(R.IsShortLeave, 0) = 1 THEN (L.leavetype + ' (Short Leave)') ELSE L.leavetype END as LeaveType,
                   CONVERT(varchar, R.reqdate, 103) as RequestDate,
                   COALESCE(
                       (SELECT CONVERT(varchar(5), MIN(RD.reassigndate), 108) FROM SAL_Leave_Response_Dtls RD WHERE RD.fk_leavereqid = R.pk_leavereqid AND RD.reassigndate IS NOT NULL),
                       ISNULL(R.StartTime, '')
                   ) as RequestTime, CONVERT(varchar, R.fromdate, 103) as FromDate,
                   CONVERT(varchar, R.todate, 103) as ToDate, R.totalleavedays as Days,
                   R.contactno,
                   CONVERT(varchar, R.responsedate, 103) as ActionDate, R.reasonforleave as Reason,
                   ISNULL((SELECT TOP 1 appcomments FROM SAL_Leave_Response_Dtls WHERE fk_leavereqid = R.pk_leavereqid ORDER BY pk_leaverespid DESC), '') as Comments
            FROM SAL_Leave_Request_Mst R
            INNER JOIN SAL_Employee_Mst E ON R.fk_reqempid = E.pk_empid
            INNER JOIN SAL_Leavetype_Mst L ON R.fk_leaveid = L.pk_leaveid
            WHERE {where}
            ORDER BY R.reqdate DESC, R.pk_leavereqid DESC
            OFFSET {offset} ROWS FETCH NEXT {per_page} ROWS ONLY
        """
        return DB.fetch_all(query, params), total

    @staticmethod
    def get_lower_level_stats(emp_id, page=1, per_page=10):
        offset = (page - 1) * per_page
        total = DB.fetch_scalar(
            """
            SELECT COUNT(DISTINCT R.pk_leavereqid)
            FROM SAL_Leave_Response_Dtls D_me
            INNER JOIN SAL_Leave_Request_Mst R ON D_me.fk_leavereqid = R.pk_leavereqid
            INNER JOIN SAL_Leave_Response_Dtls D_lo ON D_lo.fk_leavereqid = R.pk_leavereqid AND D_lo.approvelevel < D_me.approvelevel
            WHERE D_me.fk_approverid = ? AND D_lo.leavestatus IN ('A', 'R')
            """,
            [emp_id],
        )
        if total == 0:
            return [], 0
        rows = DB.fetch_all(
            f"""
            SELECT DISTINCT R.pk_leavereqid as RequestID, E.empname as EmployeeName, L.leavetype as LeaveType,
                   CONVERT(varchar, R.reqdate, 103) as RequestDate,
                   CONVERT(varchar, R.fromdate, 103) as FromDate,
                   CONVERT(varchar, R.todate, 103) as ToDate, R.totalleavedays as Days,
                   CASE WHEN D_lo.leavestatus='A' THEN 'Approved' ELSE 'Rejected' END AS Status,
                   R.contactno, ISNULL(D_lo.appcomments, '') AS Comments, R.reqdate
            FROM SAL_Leave_Response_Dtls D_me
            INNER JOIN SAL_Leave_Request_Mst R ON D_me.fk_leavereqid = R.pk_leavereqid
            INNER JOIN SAL_Leave_Response_Dtls D_lo ON D_lo.fk_leavereqid = R.pk_leavereqid AND D_lo.approvelevel < D_me.approvelevel
            INNER JOIN SAL_Employee_Mst E ON R.fk_reqempid = E.pk_empid
            INNER JOIN SAL_Leavetype_Mst L ON R.fk_leaveid = L.pk_leaveid
            WHERE D_me.fk_approverid = ? AND D_lo.leavestatus IN ('A', 'R')
            ORDER BY R.reqdate DESC, R.pk_leavereqid DESC
            OFFSET {offset} ROWS FETCH NEXT {per_page} ROWS ONLY
            """,
            [emp_id],
        )
        return rows, total

    @staticmethod
    def get_upper_level_stats(emp_id, page=1, per_page=10):
        offset = (page - 1) * per_page
        total = DB.fetch_scalar(
            """
            SELECT COUNT(DISTINCT R.pk_leavereqid)
            FROM SAL_Leave_Response_Dtls D_me
            INNER JOIN SAL_Leave_Request_Mst R ON D_me.fk_leavereqid = R.pk_leavereqid
            INNER JOIN SAL_Leave_Response_Dtls D_up ON D_up.fk_leavereqid = R.pk_leavereqid AND D_up.approvelevel > D_me.approvelevel
            WHERE D_me.fk_approverid = ? AND D_me.leavestatus = 'M' AND D_up.leavestatus IN ('A', 'R')
            """,
            [emp_id],
        )
        if total == 0:
            return [], 0
        query = f"""
            SELECT DISTINCT R.pk_leavereqid as RequestID, E.empname as EmployeeName, L.leavetype as LeaveType,
                   CONVERT(varchar, R.reqdate, 103) as RequestDate,
                   CONVERT(varchar, R.fromdate, 103) as FromDate,
                   CONVERT(varchar, R.todate, 103) as ToDate, R.totalleavedays as Days,
                   CASE WHEN D_up.leavestatus='A' THEN 'Approved' ELSE 'Rejected' END AS Status,
                   ISNULL(D_up.appcomments, '') as Comments,
                   R.contactno, R.reqdate
            FROM SAL_Leave_Response_Dtls D_me
            INNER JOIN SAL_Leave_Request_Mst R ON D_me.fk_leavereqid = R.pk_leavereqid
            INNER JOIN SAL_Leave_Response_Dtls D_up ON D_up.fk_leavereqid = R.pk_leavereqid AND D_up.approvelevel > D_me.approvelevel
            INNER JOIN SAL_Employee_Mst E ON R.fk_reqempid = E.pk_empid
            INNER JOIN SAL_Leavetype_Mst L ON R.fk_leaveid = L.pk_leaveid
            WHERE D_me.fk_approverid = ? AND D_me.leavestatus = 'M' AND D_up.leavestatus IN ('A', 'R')
            ORDER BY R.reqdate DESC, R.pk_leavereqid DESC
            OFFSET {offset} ROWS FETCH NEXT {per_page} ROWS ONLY
        """
        return DB.fetch_all(query, [emp_id]), total

    @staticmethod
    def get_user_leaves(user_id, page=1, per_page=10, emp_id=None):
        offset = (page - 1) * per_page
        if emp_id:
            where_sql = "R.fk_reqempid = ?"
            w_params = [emp_id]
        else:
            where_sql = "R.fk_requesterid = ?"
            w_params = [user_id]
        total = DB.fetch_scalar(f"SELECT COUNT(*) FROM SAL_Leave_Request_Mst R WHERE {where_sql}", w_params)
        query = f"""
            SELECT R.pk_leavereqid as RequestID,
                   CASE WHEN ISNULL(DS.designation, '') <> '' THEN (E.empname + ' | ' + DS.designation) ELSE ISNULL(E.empname, '') END as ReportingTo,
                   CASE WHEN ISNULL(R.IsShortLeave, 0) = 1 THEN (L.leavetype + ' (Short Leave)') ELSE L.leavetype END as LeaveType,
                   CONVERT(varchar, R.reqdate, 103) as RequestDate,
                   COALESCE(
                       (SELECT CONVERT(varchar(5), MIN(RD.reassigndate), 108) FROM SAL_Leave_Response_Dtls RD WHERE RD.fk_leavereqid = R.pk_leavereqid AND RD.reassigndate IS NOT NULL),
                       CASE
                           WHEN R.submitdate IS NOT NULL AND CONVERT(varchar(5), R.submitdate, 108) <> '00:00' THEN CONVERT(varchar(5), R.submitdate, 108)
                           WHEN R.responsedate IS NOT NULL AND CONVERT(varchar(5), R.responsedate, 108) <> '00:00' THEN CONVERT(varchar(5), R.responsedate, 108)
                           ELSE ISNULL(R.StartTime, '')
                       END
                   ) as RequestTime,
                   CONVERT(varchar, R.fromdate, 103) as FromDate, CONVERT(varchar, R.todate, 103) as ToDate,
                   CASE WHEN R.Stationfromdate IS NULL OR R.Stationfromdate = '1900-01-01' THEN '' ELSE CONVERT(varchar, R.Stationfromdate, 103) END as SFrom,
                   CASE WHEN R.Stationtodate IS NULL OR R.Stationtodate = '1900-01-01' THEN '' ELSE CONVERT(varchar, R.Stationtodate, 103) END as STo,
                   R.totalleavedays as Days, R.leavestatus as StatusCode, R.iscancelled as IsCancelled,
                   CASE WHEN ISNULL(R.iscancelled, 'N') = 'Y' THEN 'Cancelled'
                        WHEN R.leavestatus = 'A' THEN 'Approved'
                        WHEN R.leavestatus = 'R' THEN 'Rejected'
                        WHEN R.leavestatus = 'S' THEN 'Assigned'
                        ELSE R.leavestatus END as Status
            FROM SAL_Leave_Request_Mst R
            LEFT JOIN SAL_Leavetype_Mst L ON R.fk_leaveid = L.pk_leaveid
            LEFT JOIN SAL_Employee_Mst E ON R.fk_reportingto = E.pk_empid
            LEFT JOIN SAL_Designation_Mst DS ON E.fk_desgid = DS.pk_desgid
            WHERE {where_sql}
            ORDER BY R.reqdate DESC, R.pk_leavereqid DESC
            OFFSET {offset} ROWS FETCH NEXT {per_page} ROWS ONLY
        """
        return DB.fetch_all(query, w_params), total

    @staticmethod
    def get_approved_leaves_for_adj(emp_id):
        if not emp_id:
            return []
        query = """
            SELECT T.pk_leavetakenid as RequestID,
                   T.fk_leavereqid as LeaveReqID,
                   (CASE WHEN ISNULL(R.IsShortLeave, 0) = 1 THEN L.leavetype + ' (Short Leave)' ELSE L.leavetype END)
                   + ' | ' + CONVERT(varchar, T.fromdate, 103) + ' | ' + CONVERT(varchar, T.todate, 103) as display_text,
                   ISNULL(RO.empname + ' | ' + RO.empcode, '') as reporting_to_name,
                   R.fk_reportingto as reporting_to_id,
                   T.fk_leaveid, CONVERT(varchar, T.fromdate, 23) as from_iso,
                   CONVERT(varchar, T.todate, 23) as to_iso,
                   T.totalleavedays, ISNULL(T.contactno, '') as contactno
            FROM SAL_LeavesTaken_Mst T
            INNER JOIN SAL_Leavetype_Mst L ON T.fk_leaveid = L.pk_leaveid
            LEFT JOIN SAL_Leave_Request_Mst R ON T.fk_leavereqid = R.pk_leavereqid
            LEFT JOIN SAL_Employee_Mst RO ON R.fk_reportingto = RO.pk_empid
            WHERE T.fk_empid = ?
            ORDER BY T.fromdate DESC
        """
        return DB.fetch_all(query, [emp_id])

    @staticmethod
    def get_adj_requests(emp_id, page=1, per_page=10):
        offset = (page - 1) * per_page
        total = DB.fetch_scalar(
            "SELECT COUNT(*) FROM SAL_LeaveAdjustmentRequest_Mst WHERE fk_reqempid = ? AND ISNULL(IsCancel, 0) = 0",
            [emp_id],
        )
        query = f"""
            SELECT M.pk_leaveadjreqid as RequestID,
                   ISNULL(L.leavetype, '-') as LeaveType,
                   CONVERT(varchar, M.adjreqdate, 103) as RequestDate,
                   CONVERT(varchar, COALESCE(T.fromdate, (SELECT MIN(D.leavedate) FROM SAL_LeaveAdjustmentRequest_Dtls D WHERE D.fk_leaveadjreqid = M.pk_leaveadjreqid)), 103) as FromDate,
                   CONVERT(varchar, COALESCE(T.todate, (SELECT MAX(D.leavedate) FROM SAL_LeaveAdjustmentRequest_Dtls D WHERE D.fk_leaveadjreqid = M.pk_leaveadjreqid)), 103) as ToDate,
                   M.totaladjleave as Days, M.leaveadjstatus as StatusCode,
                   CASE WHEN M.leaveadjstatus = 'A' THEN 'Approved'
                        WHEN M.leaveadjstatus = 'R' THEN 'Rejected'
                        ELSE 'Pending' END as Status,
                   CASE WHEN ISNULL(DS.designation, '') <> '' THEN (ISNULL(E.empname, '') + ' | ' + DS.designation) ELSE ISNULL(E.empname, '') END as ReportingTo,
                   ISNULL(M.remarks, '') as Remarks
            FROM SAL_LeaveAdjustmentRequest_Mst M
            LEFT JOIN SAL_LeavesTaken_Mst T ON M.fk_leavetakenid = T.pk_leavetakenid
            LEFT JOIN SAL_Leavetype_Mst L ON COALESCE(T.fk_leaveid, (SELECT TOP 1 D.fk_leaveid FROM SAL_LeaveAdjustmentRequest_Dtls D WHERE D.fk_leaveadjreqid = M.pk_leaveadjreqid)) = L.pk_leaveid
            LEFT JOIN SAL_Employee_Mst E ON M.fk_reportingto = E.pk_empid
            LEFT JOIN SAL_Designation_Mst DS ON E.fk_desgid = DS.pk_desgid
            WHERE M.fk_reqempid = ? AND ISNULL(M.IsCancel, 0) = 0
            ORDER BY M.adjreqdate DESC, M.pk_leaveadjreqid DESC
            OFFSET {offset} ROWS FETCH NEXT {per_page} ROWS ONLY
        """
        return DB.fetch_all(query, [emp_id]), total

    @staticmethod
    def delete_adj_request(adj_id, emp_id):
        return DB.execute(
            "DELETE FROM SAL_LeaveAdjustmentRequest_Mst WHERE pk_leaveadjreqid = ? AND fk_reqempid = ? AND leaveadjstatus = 'S'",
            [adj_id, emp_id],
        )

    @staticmethod
    def get_cancel_requests(emp_id, page=1, per_page=10):
        offset = (page - 1) * per_page
        total = DB.fetch_scalar(
            "SELECT COUNT(*) FROM SAL_LeaveAdjustmentRequest_Mst WHERE fk_reqempid = ?",
            [emp_id],
        )
        query = f"""
            SELECT M.pk_leaveadjreqid as RequestID,
                   ISNULL(L.leavetype, '-') as LeaveType,
                   CONVERT(varchar, M.adjreqdate, 103) as RequestDate,
                   CONVERT(varchar, COALESCE(T.fromdate, (SELECT MIN(D.leavedate) FROM SAL_LeaveAdjustmentRequest_Dtls D WHERE D.fk_leaveadjreqid = M.pk_leaveadjreqid)), 103) as FromDate,
                   CONVERT(varchar, COALESCE(T.todate, (SELECT MAX(D.leavedate) FROM SAL_LeaveAdjustmentRequest_Dtls D WHERE D.fk_leaveadjreqid = M.pk_leaveadjreqid)), 103) as ToDate,
                   M.totaladjleave as Days, M.leaveadjstatus as StatusCode,
                   CASE WHEN M.leaveadjstatus = 'A' THEN 'Approved'
                        WHEN M.leaveadjstatus = 'R' THEN 'Rejected'
                        ELSE 'Pending' END as Status,
                   CASE WHEN ISNULL(DS.designation, '') <> '' THEN (ISNULL(E.empname, '') + ' | ' + DS.designation) ELSE ISNULL(E.empname, '') END as ReportingTo,
                   ISNULL(M.remarks, '') as Remarks
            FROM SAL_LeaveAdjustmentRequest_Mst M
            LEFT JOIN SAL_LeavesTaken_Mst T ON M.fk_leavetakenid = T.pk_leavetakenid
            LEFT JOIN SAL_Leavetype_Mst L ON COALESCE(T.fk_leaveid, (SELECT TOP 1 D.fk_leaveid FROM SAL_LeaveAdjustmentRequest_Dtls D WHERE D.fk_leaveadjreqid = M.pk_leaveadjreqid)) = L.pk_leaveid
            LEFT JOIN SAL_Employee_Mst E ON M.fk_reportingto = E.pk_empid
            LEFT JOIN SAL_Designation_Mst DS ON E.fk_desgid = DS.pk_desgid
            WHERE M.fk_reqempid = ?
            ORDER BY M.adjreqdate DESC, M.pk_leaveadjreqid DESC
            OFFSET {offset} ROWS FETCH NEXT {per_page} ROWS ONLY
        """
        return DB.fetch_all(query, [emp_id]), total

    @staticmethod
    def get_pending_cancel_approvals(emp_id):
        query = """
            SELECT A.pk_leaveadjreqid as adj_id, E.empname, E.empcode, L.leavetype,
                   CONVERT(varchar, A.adjreqdate, 103) as RequestDate, A.totaladjleave as Days,
                   CONVERT(varchar, T.fromdate, 103) as FromDate, CONVERT(varchar, T.todate, 103) as ToDate,
                   T.totalleavedays as totaldays, A.leaveadjstatus,
                   CASE WHEN A.leaveadjstatus = 'S' THEN 'Assigned' ELSE A.leaveadjstatus END as CurrentStatus,
                   ISNULL(A.remarks, '') as remarks,
                   ISNULL(NULLIF(T.contactno, ''), COALESCE(NULLIF(LTRIM(RTRIM(O.corresContactNo)), ''), NULLIF(LTRIM(RTRIM(O.permanentContactNo)), ''), ISNULL(E.permanentcontactno, ''))) as contactno,
                   E.pk_empid as requester_empid
            FROM SAL_LeaveAdjustmentRequest_Mst A
            INNER JOIN SAL_Employee_Mst E ON A.fk_reqempid = E.pk_empid
            LEFT JOIN SAL_EmployeeOther_Details O ON E.pk_empid = O.fk_empid
            INNER JOIN SAL_LeavesTaken_Mst T ON A.fk_leavetakenid = T.pk_leavetakenid
            INNER JOIN SAL_Leavetype_Mst L ON T.fk_leaveid = L.pk_leaveid
            WHERE A.fk_reportingto = ? AND A.leaveadjstatus = 'S' AND ISNULL(A.iscancelled, 'N') = 'N'
            ORDER BY A.adjreqdate DESC, A.pk_leaveadjreqid DESC
        """
        return DB.fetch_all(query, [emp_id])

    @staticmethod
    def take_cancel_action(adj_id, status, user_id, emp_id, comments=""):
        if not adj_id or not str(adj_id).strip():
            return False, "warning", "No leave cancellation request selected to submit."
        conn = DB.get_connection()
        cursor = conn.cursor()
        dt_id = _date_id()
        try:
            exists = DB.fetch_one(
                "SELECT pk_leaveadjreqid, leaveadjstatus FROM SAL_LeaveAdjustmentRequest_Mst WHERE pk_leaveadjreqid = ? AND fk_reportingto = ?",
                [adj_id, emp_id],
            )
            if not exists:
                return False, "danger", "Cancellation request not found or not assigned to your reporting queue."
            cur_st = (exists.get("leaveadjstatus") or "").strip().upper()
            if cur_st in ("A", "R"):
                cur_label = "Approved" if cur_st == "A" else "Rejected"
                return False, "warning", f"This cancellation request is already {cur_label}."
            cursor.execute(
                "UPDATE SAL_LeaveAdjustmentRequest_Mst SET leaveadjstatus = ?, fk_responseby = ?, responsedate = GETDATE(), fk_updUserID = ?, fk_updDateID = ? WHERE pk_leaveadjreqid = ?",
                [status, emp_id, user_id, dt_id, adj_id],
            )
            cursor.execute(
                "SELECT TOP 1 pk_leaveadjrespid FROM SAL_LeaveAdjustment_Response_Dtls WHERE fk_leaveadjreqid = ? AND fk_approverid = ? ORDER BY pk_leaveadjrespid DESC",
                [adj_id, emp_id],
            )
            resp_row = cursor.fetchone()
            if resp_row:
                cursor.execute(
                    "UPDATE SAL_LeaveAdjustment_Response_Dtls SET leaveadjstatus = ?, appcomments = ?, approvedate = GETDATE() WHERE pk_leaveadjrespid = ?",
                    [status, comments or '', resp_row[0]],
                )
            else:
                adj_emp = DB.fetch_scalar("SELECT fk_reqempid FROM SAL_LeaveAdjustmentRequest_Mst WHERE pk_leaveadjreqid = ?", [adj_id])
                cursor.execute(
                    """INSERT INTO SAL_LeaveAdjustment_Response_Dtls
                       (fk_reqempid, fk_leaveadjreqid, fk_approverid, appcomments, leaveadjstatus, approvelevel, reassigndate, duedate, approvedate)
                       VALUES (?, ?, ?, ?, ?, 0, GETDATE(), DATEADD(day, 2, GETDATE()), GETDATE())""",
                    [adj_emp, adj_id, emp_id, comments or '', status],
                )
            if status == "A":
                adj = DB.fetch_one(
                    "SELECT fk_leavetakenid, totaladjleave, fk_reqempid FROM SAL_LeaveAdjustmentRequest_Mst WHERE pk_leaveadjreqid = ?",
                    [adj_id],
                )
                taken = DB.fetch_one(
                    "SELECT fk_leaveid, leavetaken, fk_leavereqid FROM SAL_LeavesTaken_Mst WHERE pk_leavetakenid = ?",
                    [adj["fk_leavetakenid"]],
                ) if adj and adj.get("fk_leavetakenid") else None
                if taken:
                    cursor.execute(
                        "UPDATE SAL_EmployeeLeave_Details SET leaveavailed = CASE WHEN ISNULL(leaveavailed,0) >= ? THEN ISNULL(leaveavailed,0) - ? ELSE 0 END, fk_updUserID = ?, fk_updDateID = ? WHERE fk_empid = ? AND fk_leaveid = ?",
                        [taken["leavetaken"], taken["leavetaken"], user_id, dt_id, adj["fk_reqempid"], taken["fk_leaveid"]],
                    )
            conn.commit()
            verb = "Approved" if status == "A" else "Rejected"
            return True, "success", f"Cancellation request {verb} successfully."
        except Exception as e:
            conn.rollback()
            raise e
        finally:
            if not has_app_context():
                conn.close()

    @staticmethod
    def get_pending_adj_approvals(emp_id):
        query = """
            SELECT A.pk_leaveadjreqid as adj_id, E.pk_empid as requester_empid,
                   E.empname, E.empcode, L.leavetype, A.fk_leavetakenid,
                   CONVERT(varchar, A.adjreqdate, 103) as RequestDate, A.totaladjleave as Days,
                   CONVERT(varchar, T.fromdate, 103) as FromDate, CONVERT(varchar, T.todate, 103) as ToDate,
                   ISNULL(T.remarks, '') as OriginalReason,
                   ISNULL(NULLIF(T.contactno, ''), COALESCE(NULLIF(LTRIM(RTRIM(O.corresContactNo)), ''), NULLIF(LTRIM(RTRIM(O.permanentContactNo)), ''), ISNULL(E.permanentcontactno, ''))) as OriginalContact,
                   ISNULL(A.remarks, '') as AdjRemarks
            FROM SAL_LeaveAdjustmentRequest_Mst A
            INNER JOIN SAL_Employee_Mst E ON A.fk_reqempid = E.pk_empid
            LEFT JOIN SAL_EmployeeOther_Details O ON E.pk_empid = O.fk_empid
            INNER JOIN SAL_LeavesTaken_Mst T ON A.fk_leavetakenid = T.pk_leavetakenid
            INNER JOIN SAL_Leavetype_Mst L ON T.fk_leaveid = L.pk_leaveid
            WHERE A.fk_reportingto = ? AND A.leaveadjstatus = 'S'
              AND ISNULL(A.issubmit, 'Y') = 'Y'
              AND ISNULL(A.iscancelled, 'N') = 'N'
            ORDER BY A.adjreqdate DESC, A.pk_leaveadjreqid DESC
        """
        return DB.fetch_all(query, [emp_id])

    @staticmethod
    def take_adj_action(adj_id, status, user_id, emp_id, comments=""):
        if not adj_id or not str(adj_id).strip():
            return False, "warning", "No leave adjustment request selected to submit."
        conn = DB.get_connection()
        cursor = conn.cursor()
        dt_id = _date_id()
        try:
            exists = DB.fetch_one(
                "SELECT pk_leaveadjreqid, leaveadjstatus FROM SAL_LeaveAdjustmentRequest_Mst WHERE pk_leaveadjreqid = ? AND fk_reportingto = ?",
                [adj_id, emp_id],
            )
            if not exists:
                return False, "danger", "Adjustment request not found or not assigned to your reporting queue."
            cur_st = (exists.get("leaveadjstatus") or "").strip().upper()
            if cur_st in ("A", "R"):
                cur_label = "Approved" if cur_st == "A" else "Rejected"
                return False, "warning", f"This leave adjustment request is already {cur_label}."
            cursor.execute(
                "UPDATE SAL_LeaveAdjustmentRequest_Mst SET leaveadjstatus = ?, fk_responseby = ?, responsedate = GETDATE(), fk_updUserID = ?, fk_updDateID = ? WHERE pk_leaveadjreqid = ?",
                [status, emp_id, user_id, dt_id, adj_id],
            )
            cursor.execute(
                "SELECT TOP 1 pk_leaveadjrespid FROM SAL_LeaveAdjustment_Response_Dtls WHERE fk_leaveadjreqid = ? AND fk_approverid = ? ORDER BY pk_leaveadjrespid DESC",
                [adj_id, emp_id],
            )
            resp_row = cursor.fetchone()
            if resp_row:
                cursor.execute(
                    "UPDATE SAL_LeaveAdjustment_Response_Dtls SET leaveadjstatus = ?, appcomments = ?, approvedate = GETDATE() WHERE pk_leaveadjrespid = ?",
                    [status, comments or '', resp_row[0]],
                )
            else:
                adj_emp = DB.fetch_scalar("SELECT fk_reqempid FROM SAL_LeaveAdjustmentRequest_Mst WHERE pk_leaveadjreqid = ?", [adj_id])
                cursor.execute(
                    """INSERT INTO SAL_LeaveAdjustment_Response_Dtls
                       (fk_reqempid, fk_leaveadjreqid, fk_approverid, appcomments, leaveadjstatus, approvelevel, reassigndate, duedate, approvedate)
                       VALUES (?, ?, ?, ?, ?, 0, GETDATE(), DATEADD(day, 2, GETDATE()), GETDATE())""",
                    [adj_emp, adj_id, emp_id, comments or '', status],
                )
            if status == "A":
                adj = DB.fetch_one(
                    "SELECT fk_leavetakenid, totaladjleave, fk_reqempid FROM SAL_LeaveAdjustmentRequest_Mst WHERE pk_leaveadjreqid = ?",
                    [adj_id],
                )
                taken = DB.fetch_one(
                    "SELECT fk_leaveid, totalleavedays FROM SAL_LeavesTaken_Mst WHERE pk_leavetakenid = ?",
                    [adj["fk_leavetakenid"]],
                ) if adj and adj.get("fk_leavetakenid") else None
                if taken:
                    diff = float(adj["totaladjleave"] or 0) - float(taken["totalleavedays"] or 0)
                    fy = NavModel.get_current_fin_year()
                    cursor.execute(
                        "UPDATE SAL_LeaveAssignment_Details SET leaveavailed = ISNULL(leaveavailed, 0) + ?, fk_updUserID = ?, fk_updDateID = ? WHERE fk_empid = ? AND fk_leaveid = ? AND fk_yearid = ?",
                        [diff, user_id, dt_id, adj["fk_reqempid"], taken["fk_leaveid"], fy["Lyear"]],
                    )
                    cursor.execute(
                        "UPDATE SAL_LeavesTaken_Mst SET totalleavedays = ?, leavetaken = ?, fk_updUserID = ?, fk_updDateID = ? WHERE pk_leavetakenid = ?",
                        [adj["totaladjleave"], adj["totaladjleave"], user_id, dt_id, adj["fk_leavetakenid"]],
                    )
            conn.commit()
            verb = "Approved" if status == "A" else "Rejected"
            return True, "success", f"Leave adjustment request {verb} successfully."
        except Exception as e:
            conn.rollback()
            raise e
        finally:
            if not has_app_context():
                conn.close()

    @staticmethod
    def get_adj_approval_history(emp_id, page=1, per_page=10):
        offset = (page - 1) * per_page
        total = DB.fetch_scalar(
            "SELECT COUNT(*) FROM SAL_LeaveAdjustmentRequest_Mst WHERE fk_reportingto = ? AND leaveadjstatus IN ('A','R') AND ISNULL(IsCancel, 0) = 0",
            [emp_id],
        )
        query = f"""
            SELECT A.*, E.empname, E.empcode,
                   COALESCE(NULLIF(LTRIM(RTRIM(O.corresContactNo)), ''), NULLIF(LTRIM(RTRIM(O.permanentContactNo)), ''), ISNULL(E.permanentcontactno, '')) AS contactno,
                   ISNULL(L.leavetype, '-') as leavetype,
                   CONVERT(varchar, A.adjreqdate, 103) as adjreqdate_fmt,
                   CONVERT(varchar, A.responsedate, 103) as responsedate_fmt,
                   CONVERT(varchar, COALESCE(T.fromdate, (SELECT MIN(D.leavedate) FROM SAL_LeaveAdjustmentRequest_Dtls D WHERE D.fk_leaveadjreqid = A.pk_leaveadjreqid)), 103) as from_fmt,
                   CONVERT(varchar, COALESCE(T.todate, (SELECT MAX(D.leavedate) FROM SAL_LeaveAdjustmentRequest_Dtls D WHERE D.fk_leaveadjreqid = A.pk_leaveadjreqid)), 103) as to_fmt
            FROM SAL_LeaveAdjustmentRequest_Mst A
            INNER JOIN SAL_Employee_Mst E ON A.fk_reqempid = E.pk_empid
            LEFT JOIN SAL_EmployeeOther_Details O ON E.pk_empid = O.fk_empid
            LEFT JOIN SAL_LeavesTaken_Mst T ON A.fk_leavetakenid = T.pk_leavetakenid
            LEFT JOIN SAL_Leavetype_Mst L ON COALESCE(T.fk_leaveid, (SELECT TOP 1 D.fk_leaveid FROM SAL_LeaveAdjustmentRequest_Dtls D WHERE D.fk_leaveadjreqid = A.pk_leaveadjreqid)) = L.pk_leaveid
            WHERE A.fk_reportingto = ? AND A.leaveadjstatus IN ('A','R') AND ISNULL(A.IsCancel, 0) = 0
            ORDER BY ISNULL(A.responsedate, A.adjreqdate) DESC, A.pk_leaveadjreqid DESC
            OFFSET {offset} ROWS FETCH NEXT {per_page} ROWS ONLY
        """
        return DB.fetch_all(query, [emp_id]), total

    @staticmethod
    def get_cancel_approval_history(emp_id, page=1, per_page=10):
        offset = (page - 1) * per_page
        total = DB.fetch_scalar(
            "SELECT COUNT(*) FROM SAL_LeaveAdjustmentRequest_Mst WHERE fk_reportingto = ? AND leaveadjstatus IN ('A','R') AND ISNULL(iscancelled, 'N') = 'N'",
            [emp_id],
        )
        query = f"""
            SELECT A.*, E.empname, E.empcode,
                   ISNULL(L.leavetype, '-') as leavetype,
                   CONVERT(varchar, A.adjreqdate, 103) as adjreqdate_fmt,
                   CONVERT(varchar, A.responsedate, 103) as responsedate_fmt,
                   CONVERT(varchar, COALESCE(T.fromdate, (SELECT MIN(D.leavedate) FROM SAL_LeaveAdjustmentRequest_Dtls D WHERE D.fk_leaveadjreqid = A.pk_leaveadjreqid)), 103) as from_fmt,
                   CONVERT(varchar, COALESCE(T.todate, (SELECT MAX(D.leavedate) FROM SAL_LeaveAdjustmentRequest_Dtls D WHERE D.fk_leaveadjreqid = A.pk_leaveadjreqid)), 103) as to_fmt,
                   ISNULL(NULLIF(T.contactno, ''), COALESCE(NULLIF(LTRIM(RTRIM(O.corresContactNo)), ''), NULLIF(LTRIM(RTRIM(O.permanentContactNo)), ''), ISNULL(E.permanentcontactno, ''))) as contactno,
                   ISNULL((SELECT TOP 1 R.appcomments FROM SAL_LeaveAdjustment_Response_Dtls R
                           WHERE R.fk_leaveadjreqid = A.pk_leaveadjreqid ORDER BY R.pk_leaveadjrespid DESC), '') as resp_comments
            FROM SAL_LeaveAdjustmentRequest_Mst A
            INNER JOIN SAL_Employee_Mst E ON A.fk_reqempid = E.pk_empid
            LEFT JOIN SAL_EmployeeOther_Details O ON E.pk_empid = O.fk_empid
            LEFT JOIN SAL_LeavesTaken_Mst T ON A.fk_leavetakenid = T.pk_leavetakenid
            LEFT JOIN SAL_Leavetype_Mst L ON COALESCE(T.fk_leaveid, (SELECT TOP 1 D.fk_leaveid FROM SAL_LeaveAdjustmentRequest_Dtls D WHERE D.fk_leaveadjreqid = A.pk_leaveadjreqid)) = L.pk_leaveid
            WHERE A.fk_reportingto = ? AND A.leaveadjstatus IN ('A','R') AND ISNULL(A.iscancelled, 'N') = 'N'
            ORDER BY ISNULL(A.responsedate, A.adjreqdate) DESC, A.pk_leaveadjreqid DESC
            OFFSET {offset} ROWS FETCH NEXT {per_page} ROWS ONLY
        """
        return DB.fetch_all(query, [emp_id]), total

    @staticmethod
    def get_leave_taken_details(taken_id):
        query = """
            SELECT T.*, L.leavetype, ISNULL(RO.empname + ' | ' + RO.empcode, '') as reporting_to_name,
                   CONVERT(varchar, T.fromdate, 23) as from_iso,
                   CONVERT(varchar, T.todate, 23) as to_iso,
                   CONVERT(varchar, T.fromdate, 103) as from_fmt,
                   CONVERT(varchar, T.todate, 103) as to_fmt,
                   CONVERT(varchar, R.Stationfromdate, 23) as sfrom_iso,
                   CONVERT(varchar, R.Stationtodate, 23) as sto_iso,
                   CONVERT(varchar, R.Stationfromdate, 103) as sfrom_fmt,
                   CONVERT(varchar, R.Stationtodate, 103) as sto_fmt,
                   ISNULL(R.reasonforleave, T.remarks) as reason,
                   ISNULL(R.addInstitution, '') as address,
                   ISNULL(R.contactno, T.contactno) as contact,
                   R.HPLWMed, R.HPLFStd, R.CommutedLeave, R.IsShortLeave, R.recommendEmpCode
            FROM SAL_LeavesTaken_Mst T
            INNER JOIN SAL_Leavetype_Mst L ON T.fk_leaveid = L.pk_leaveid
            LEFT JOIN SAL_Leave_Request_Mst R ON T.fk_leavereqid = R.pk_leavereqid
            LEFT JOIN SAL_Employee_Mst RO ON R.fk_reportingto = RO.pk_empid
            WHERE T.pk_leavetakenid = ?
        """
        return DB.fetch_one(query, [taken_id])

    @staticmethod
    def create_adj_request(data, emp_id, user_id, loc_id):
        ro = LeaveModel.get_reporting_officer(emp_id)
        ro_id = ro["id"] if ro else None
        taken = DB.fetch_one(
            "SELECT fk_leavereqid, totalleavedays FROM SAL_LeavesTaken_Mst WHERE pk_leavetakenid = ?",
            [data["leave_id"]],
        )
        dt_id = _date_id()
        adj_days = _safe_float(data.get("adj_days"), float(taken["totalleavedays"]) if taken else 0.0)
        remarks = (data.get("remarks") or "").strip()
        if data.get("purpose"):
            remarks = f"[{data['purpose']}] {remarks}".strip()
        sql = """
            INSERT INTO SAL_LeaveAdjustmentRequest_Mst
            (fk_reqempid, fk_leavetakenid, fk_leavereqid, adjreqdate, totaladjleave, issubmit, submitdate,
             iscancelled, fk_reportingto, leaveadjstatus, remarks, fk_insUserID, fk_insDateID, fk_updUserID, fk_updDateID, fk_locid, IsCancel)
            VALUES (?, ?, ?, GETDATE(), ?, 'Y', GETDATE(), 'N', ?, 'S', ?, ?, ?, ?, ?, ?, 0)
        """
        params = [
            emp_id, data["leave_id"], taken["fk_leavereqid"] if taken else None,
            adj_days, ro_id, remarks, user_id, dt_id, user_id, dt_id, loc_id,
        ]
        return DB.execute(sql, params)

    @staticmethod
    def create_cancel_request(data, emp_id, user_id, loc_id):
        ro = LeaveModel.get_reporting_officer(emp_id)
        ro_id = ro["id"] if ro else None
        taken = DB.fetch_one(
            "SELECT fk_leavereqid, totalleavedays FROM SAL_LeavesTaken_Mst WHERE pk_leavetakenid = ?",
            [data["leave_id"]],
        )
        dt_id = _date_id()
        total_days = float(taken["totalleavedays"]) if taken else 0.0
        sql = """
            INSERT INTO SAL_LeaveAdjustmentRequest_Mst
            (fk_reqempid, fk_leavetakenid, fk_leavereqid, adjreqdate, totaladjleave, issubmit, submitdate,
             iscancelled, fk_reportingto, leaveadjstatus, remarks, fk_insUserID, fk_insDateID, fk_updUserID, fk_updDateID, fk_locid, IsCancel)
            VALUES (?, ?, ?, GETDATE(), ?, 'Y', GETDATE(), 'N', ?, 'S', ?, ?, ?, ?, ?, ?, 1)
        """
        params = [
            emp_id, data["leave_id"], taken["fk_leavereqid"] if taken else None,
            total_days, ro_id, data.get("remarks") or "", user_id, dt_id, user_id, dt_id, loc_id,
        ]
        return DB.execute(sql, params)

    # ---- Service Joining & Departure (Employee, Admin & Status) ----
    @staticmethod
    def get_approved_leaves_pending_joining(emp_id):
        query = """
            SELECT R.pk_leavereqid as RequestID, E.empname as EmployeeName, L.leavetype as LeaveType,
                   CONVERT(varchar, R.reqdate, 103) as RequestedDate,
                   CONVERT(varchar, R.fromdate, 103) as FromDate,
                   CONVERT(varchar, R.todate, 103) as ToDate,
                   R.totalleavedays as Days, R.reasonforleave as Reason, R.contactno,
                   'Approved' as CurrentStatus
            FROM SAL_Leave_Request_Mst R
            INNER JOIN SAL_Employee_Mst E ON R.fk_reqempid = E.pk_empid
            INNER JOIN SAL_Leavetype_Mst L ON R.fk_leaveid = L.pk_leaveid
            WHERE R.fk_reqempid = ? AND R.leavestatus = 'A'
              AND R.JoiningDate IS NULL AND ISNULL(R.iscancelled,'N') = 'N'
              AND L.leavetype NOT IN ('Casual Leave', 'Restricted Holiday', 'Station Leave', 'Duty Leave')
              AND NOT EXISTS (
                  SELECT 1 FROM SAL_LeaveAdjustmentRequest_Mst A
                  INNER JOIN SAL_LeavesTaken_Mst T ON A.fk_leavetakenid = T.pk_leavetakenid
                  WHERE T.fk_leavereqid = R.pk_leavereqid AND A.leaveadjstatus = 'A' AND ISNULL(A.iscancelled, 'N') = 'N'
              )
            ORDER BY R.reqdate DESC, R.pk_leavereqid DESC
        """
        return DB.fetch_all(query, [emp_id])

    @staticmethod
    def submit_joining_date(req_id, joining_date, joining_remark, user_id, period="1"):
        anfn = "2" if str(period).upper() in ("2", "AN", "AFTERNOON") else "1"
        return DB.execute(
            "UPDATE SAL_Leave_Request_Mst SET JoiningDate = ?, ANFNJoining = ?, JoiningRemark = ?, fk_updUserID = ?, fk_updDateID = ? WHERE pk_leavereqid = ?",
            [joining_date, anfn, joining_remark or "", user_id, _date_id(), req_id],
        )

    @staticmethod
    def get_joining_history(emp_id, page=1, per_page=10):
        offset = (page - 1) * per_page
        adj_excl = """
            AND NOT EXISTS (
                SELECT 1 FROM SAL_LeaveAdjustmentRequest_Mst A
                INNER JOIN SAL_LeavesTaken_Mst T ON A.fk_leavetakenid = T.pk_leavetakenid
                WHERE T.fk_leavereqid = R.pk_leavereqid AND A.leaveadjstatus = 'A' AND ISNULL(A.iscancelled, 'N') = 'N'
            )
        """
        total = DB.fetch_scalar(
            f"SELECT COUNT(*) FROM SAL_Leave_Request_Mst R WHERE R.fk_reqempid = ? AND R.JoiningDate IS NOT NULL AND ISNULL(R.iscancelled,'N') = 'N' {adj_excl}",
            [emp_id],
        )
        query = f"""
            SELECT R.pk_leavereqid as RequestID, E.empname as EmployeeName, L.leavetype as LeaveType,
                   CONVERT(varchar, R.reqdate, 103) as RequestedDate,
                   CONVERT(varchar, R.fromdate, 103) as FromDate,
                   CONVERT(varchar, R.todate, 103) as ToDate,
                   R.totalleavedays as Days, R.contactno,
                   CONVERT(varchar, R.JoiningDate, 103) as JoinedOn,
                   CASE WHEN R.ANFNJoining = '2' THEN 'AN' ELSE 'FN' END as JoiningPeriod,
                   ISNULL(R.JoiningRemark, '') as JoiningRemark,
                   'Approved' as Status
            FROM SAL_Leave_Request_Mst R
            INNER JOIN SAL_Employee_Mst E ON R.fk_reqempid = E.pk_empid
            INNER JOIN SAL_Leavetype_Mst L ON R.fk_leaveid = L.pk_leaveid
            WHERE R.fk_reqempid = ? AND R.JoiningDate IS NOT NULL AND ISNULL(R.iscancelled,'N') = 'N' {adj_excl}
            ORDER BY R.reqdate DESC, R.pk_leavereqid DESC
            OFFSET {offset} ROWS FETCH NEXT {per_page} ROWS ONLY
        """
        data = DB.fetch_all(query, [emp_id])
        for d in data:
            d["JoiningDate_fmt"] = d["JoinedOn"]
        return data, total

    @staticmethod
    def get_admin_joining_leaves(emp_code="", status="pending", page=1, per_page=15, ro_emp_id=None):
        offset = (page - 1) * per_page
        where = [
            "R.leavestatus = 'A'",
            "ISNULL(R.iscancelled,'N') = 'N'",
            "L.leavetype NOT IN ('Casual Leave', 'Restricted Holiday', 'Station Leave', 'Duty Leave')",
            """NOT EXISTS (
                SELECT 1 FROM SAL_LeaveAdjustmentRequest_Mst A
                INNER JOIN SAL_LeavesTaken_Mst T ON A.fk_leavetakenid = T.pk_leavetakenid
                WHERE T.fk_leavereqid = R.pk_leavereqid AND A.leaveadjstatus IN ('S', 'A') AND ISNULL(A.iscancelled, 'N') = 'N'
            )""",
        ]
        params = []
        if ro_emp_id:
            where.append("R.fk_reportingto = ?")
            params.append(ro_emp_id)
        if emp_code:
            where.append("(E.empcode LIKE ? OR E.empname LIKE ? OR E.manualempcode LIKE ?)")
            params.extend([f"%{emp_code}%", f"%{emp_code}%", f"%{emp_code}%"])
        if status == "pending":
            where.append("R.JoiningDate IS NULL")
        elif status == "submitted":
            where.append("R.JoiningDate IS NOT NULL")

        w_sql = " AND ".join(where)
        total = DB.fetch_scalar(
            f"SELECT COUNT(*) FROM SAL_Leave_Request_Mst R INNER JOIN SAL_Employee_Mst E ON R.fk_reqempid = E.pk_empid INNER JOIN SAL_Leavetype_Mst L ON R.fk_leaveid = L.pk_leaveid WHERE {w_sql}",
            params,
        )
        rows = DB.fetch_all(
            f"""
            SELECT R.pk_leavereqid as RequestID, E.empname as EmployeeName, E.empcode,
                   L.leavetype as LeaveType, CONVERT(varchar, R.reqdate, 103) as RequestedDate,
                   CONVERT(varchar, R.fromdate, 103) as FromDate, CONVERT(varchar, R.todate, 103) as ToDate,
                   CONVERT(varchar, R.todate, 23) as ToDateIso,
                   R.totalleavedays as Days, ISNULL(R.contactno, '') as contactno,
                   'Approved' as CurrentStatus,
                   CONVERT(varchar, R.JoiningDate, 103) as JoiningDateFmt,
                   CONVERT(varchar, R.JoiningDate, 23) as JoiningDateIso,
                   CASE WHEN R.ANFNJoining = '2' THEN 'AN' ELSE 'FN' END as JoiningSession,
                   ISNULL(R.JoiningRemark, '') as JoiningRemark
            FROM SAL_Leave_Request_Mst R
            INNER JOIN SAL_Employee_Mst E ON R.fk_reqempid = E.pk_empid
            INNER JOIN SAL_Leavetype_Mst L ON R.fk_leaveid = L.pk_leaveid
            WHERE {w_sql}
            ORDER BY R.reqdate DESC, R.pk_leavereqid DESC
            OFFSET {offset} ROWS FETCH NEXT {per_page} ROWS ONLY
            """,
            params,
        )
        return rows, total

    @staticmethod
    def get_ro_joining_status(ro_emp_id, emp_code="", page=1, per_page=10):
        offset = (page - 1) * per_page
        where = [
            "R.leavestatus = 'A'",
            "ISNULL(R.iscancelled,'N') = 'N'",
            "R.JoiningDate IS NOT NULL",
            "L.leavetype NOT IN ('Casual Leave', 'Restricted Holiday', 'Station Leave', 'Duty Leave')",
            """NOT EXISTS (
                SELECT 1 FROM SAL_LeaveAdjustmentRequest_Mst A
                INNER JOIN SAL_LeavesTaken_Mst T ON A.fk_leavetakenid = T.pk_leavetakenid
                WHERE T.fk_leavereqid = R.pk_leavereqid AND A.leaveadjstatus = 'A' AND ISNULL(A.iscancelled, 'N') = 'N'
            )""",
        ]
        params = []
        if ro_emp_id:
            where.append("R.fk_reportingto = ?")
            params.append(ro_emp_id)
        if emp_code:
            where.append("(E.empcode LIKE ? OR E.empname LIKE ?)")
            params.extend([f"%{emp_code}%", f"%{emp_code}%"])
        w_sql = " AND ".join(where)
        total = DB.fetch_scalar(
            f"SELECT COUNT(*) FROM SAL_Leave_Request_Mst R INNER JOIN SAL_Employee_Mst E ON R.fk_reqempid = E.pk_empid INNER JOIN SAL_Leavetype_Mst L ON R.fk_leaveid = L.pk_leaveid WHERE {w_sql}",
            params,
        )
        query = f"""
            SELECT R.pk_leavereqid as RequestID, E.empname as EmployeeName, E.empcode,
                   L.leavetype as LeaveType, CONVERT(varchar, R.reqdate, 103) as RequestedDate,
                   CONVERT(varchar, R.fromdate, 103) as FromDate, CONVERT(varchar, R.todate, 103) as ToDate,
                   R.totalleavedays, ISNULL(R.contactno, '') as contactno,
                   CONVERT(varchar, R.JoiningDate, 103) as JoiningDate,
                   CASE WHEN R.ANFNJoining = '2' THEN 'AN' WHEN R.ANFNJoining = '1' THEN 'FN' ELSE '' END as JoiningPeriod,
                   ISNULL(R.JoiningRemark, '') as JoiningRemark
            FROM SAL_Leave_Request_Mst R
            INNER JOIN SAL_Employee_Mst E ON R.fk_reqempid = E.pk_empid
            INNER JOIN SAL_Leavetype_Mst L ON R.fk_leaveid = L.pk_leaveid
            WHERE {w_sql}
            ORDER BY R.reqdate DESC, R.pk_leavereqid DESC
            OFFSET {offset} ROWS FETCH NEXT {per_page} ROWS ONLY
        """
        return DB.fetch_all(query, params), total

    @staticmethod
    def get_ro_approved_leaves_for_cancel(ro_emp_id, page=1, per_page=10):
        offset = (page - 1) * per_page
        where = "R.fk_reportingto = ? AND R.leavestatus = 'A' AND ISNULL(R.iscancelled, 'N') = 'N' AND CONVERT(date, R.todate) >= CONVERT(date, GETDATE())"
        total = DB.fetch_scalar(f"SELECT COUNT(*) FROM SAL_Leave_Request_Mst R WHERE {where}", [ro_emp_id])
        rows = DB.fetch_all(f"""
            SELECT R.pk_leavereqid as RequestID, E.empname as EmployeeName, E.empcode,
                   CASE WHEN ISNULL(R.IsShortLeave, 0) = 1 THEN (L.leavetype + ' (Short Leave)') ELSE L.leavetype END as LeaveType,
                   CONVERT(varchar, R.reqdate, 103) as RequestedDate,
                   CONVERT(varchar, R.fromdate, 103) as FromDate,
                   CONVERT(varchar, R.todate, 103) as ToDate,
                   R.totalleavedays as Days,
                   'Approved' as CurrentStatus,
                   ISNULL(R.contactno, '') as contactno,
                   ISNULL(R.reasonforleave, '') as Reason
            FROM SAL_Leave_Request_Mst R
            INNER JOIN SAL_Employee_Mst E ON R.fk_reqempid = E.pk_empid
            INNER JOIN SAL_Leavetype_Mst L ON R.fk_leaveid = L.pk_leaveid
            WHERE {where}
            ORDER BY R.reqdate DESC, R.fromdate ASC, R.pk_leavereqid DESC
            OFFSET {offset} ROWS FETCH NEXT {per_page} ROWS ONLY
        """, [ro_emp_id])
        return rows, total

    @staticmethod
    def get_approved_leaves_pending_departure(emp_id):
        query = """
            SELECT R.pk_leavereqid as RequestID, E.empname as EmployeeName, L.leavetype as LeaveType,
                   CONVERT(varchar, R.reqdate, 103) as RequestedDate,
                   CONVERT(varchar, R.fromdate, 103) as FromDate,
                   CONVERT(varchar, R.todate, 103) as ToDate,
                   R.totalleavedays as Days, R.reasonforleave as Reason, R.contactno
            FROM SAL_Leave_Request_Mst R
            INNER JOIN SAL_Employee_Mst E ON R.fk_reqempid = E.pk_empid
            INNER JOIN SAL_Leavetype_Mst L ON R.fk_leaveid = L.pk_leaveid
            WHERE R.fk_reqempid = ? AND R.leavestatus = 'A'
              AND R.DepartureDate IS NULL AND ISNULL(R.iscancelled,'N') = 'N'
              AND L.leavetype NOT IN ('Casual Leave', 'Restricted Holiday', 'Station Leave', 'Duty Leave')
              AND CONVERT(date, R.todate) >= CONVERT(date, GETDATE())
              AND NOT EXISTS (
                  SELECT 1 FROM SAL_LeaveAdjustmentRequest_Mst A
                  INNER JOIN SAL_LeavesTaken_Mst T ON A.fk_leavetakenid = T.pk_leavetakenid
                  WHERE T.fk_leavereqid = R.pk_leavereqid AND A.leaveadjstatus = 'A' AND ISNULL(A.iscancelled, 'N') = 'N'
              )
            ORDER BY R.reqdate DESC, R.pk_leavereqid DESC
        """
        return DB.fetch_all(query, [emp_id])

    @staticmethod
    def submit_departure_date(req_id, departure_date, departure_remark, user_id, period="1"):
        anfn = "2" if str(period).upper() in ("2", "AN", "AFTERNOON") else "1"
        return DB.execute(
            "UPDATE SAL_Leave_Request_Mst SET DepartureDate = ?, ANFN = ?, DepartureRemarks = ?, fk_updUserID = ?, fk_updDateID = ? WHERE pk_leavereqid = ?",
            [departure_date, anfn, departure_remark or "", user_id, _date_id(), req_id],
        )

    @staticmethod
    def submit_departure_details(req_id, d_date, period, remark, user_id):
        """Alias used by Service Departure from Admin."""
        return LeaveModel.submit_departure_date(req_id, d_date, remark, user_id, period=period or "1")

    @staticmethod
    def get_departure_history(emp_id, page=1, per_page=10):
        offset = (page - 1) * per_page
        adj_excl = """
            AND NOT EXISTS (
                SELECT 1 FROM SAL_LeaveAdjustmentRequest_Mst A
                INNER JOIN SAL_LeavesTaken_Mst T ON A.fk_leavetakenid = T.pk_leavetakenid
                WHERE T.fk_leavereqid = R.pk_leavereqid AND A.leaveadjstatus = 'A' AND ISNULL(A.iscancelled, 'N') = 'N'
            )
        """
        total = DB.fetch_scalar(
            f"SELECT COUNT(*) FROM SAL_Leave_Request_Mst R WHERE R.fk_reqempid = ? AND R.DepartureDate IS NOT NULL AND ISNULL(R.iscancelled,'N') = 'N' {adj_excl}",
            [emp_id],
        )
        query = f"""
            SELECT R.pk_leavereqid as RequestID, L.leavetype as LeaveType, E.empname as EmployeeName,
                   R.totalleavedays, ISNULL(R.contactno, '') as contactno,
                   CONVERT(varchar, R.reqdate, 103) as RequestedDate,
                   CONVERT(varchar, R.fromdate, 103) as FromDate,
                   CONVERT(varchar, R.todate, 103) as ToDate,
                   CONVERT(varchar, R.DepartureDate, 103) as DepartureOn,
                   CASE WHEN R.ANFN = '2' THEN 'AN' ELSE 'FN' END as DeparturePeriod,
                   ISNULL(R.DepartureRemarks, '') as DepartureRemarks
            FROM SAL_Leave_Request_Mst R
            INNER JOIN SAL_Leavetype_Mst L ON R.fk_leaveid = L.pk_leaveid
            INNER JOIN SAL_Employee_Mst E ON R.fk_reqempid = E.pk_empid
            WHERE R.fk_reqempid = ? AND R.DepartureDate IS NOT NULL AND ISNULL(R.iscancelled,'N') = 'N' {adj_excl}
            ORDER BY R.reqdate DESC, R.pk_leavereqid DESC
            OFFSET {offset} ROWS FETCH NEXT {per_page} ROWS ONLY
        """
        return DB.fetch_all(query, [emp_id]), total

    @staticmethod
    def get_admin_departure_leaves(emp_code="", status="pending", page=1, per_page=15, ro_emp_id=None):
        offset = (page - 1) * per_page
        where = [
            "R.leavestatus = 'A'",
            "ISNULL(R.iscancelled,'N') = 'N'",
            "L.leavetype NOT IN ('Casual Leave', 'Restricted Holiday', 'Station Leave', 'Duty Leave')",
            """NOT EXISTS (
                SELECT 1 FROM SAL_LeaveAdjustmentRequest_Mst A
                INNER JOIN SAL_LeavesTaken_Mst T ON A.fk_leavetakenid = T.pk_leavetakenid
                WHERE T.fk_leavereqid = R.pk_leavereqid AND A.leaveadjstatus IN ('S', 'A') AND ISNULL(A.iscancelled, 'N') = 'N'
            )""",
        ]
        params = []
        if ro_emp_id:
            where.append("R.fk_reportingto = ?")
            params.append(ro_emp_id)
        if emp_code:
            where.append("(E.empcode LIKE ? OR E.empname LIKE ? OR E.manualempcode LIKE ?)")
            params.extend([f"%{emp_code}%", f"%{emp_code}%", f"%{emp_code}%"])
        if status == "pending":
            where.append("R.DepartureDate IS NULL")
        elif status == "submitted":
            where.append("R.DepartureDate IS NOT NULL")

        w_sql = " AND ".join(where)
        total = DB.fetch_scalar(
            f"SELECT COUNT(*) FROM SAL_Leave_Request_Mst R INNER JOIN SAL_Employee_Mst E ON R.fk_reqempid = E.pk_empid INNER JOIN SAL_Leavetype_Mst L ON R.fk_leaveid = L.pk_leaveid WHERE {w_sql}",
            params,
        )
        rows = DB.fetch_all(
            f"""
            SELECT R.pk_leavereqid as RequestID, E.empname as EmployeeName, E.empcode,
                   L.leavetype as LeaveType, CONVERT(varchar, R.reqdate, 103) as RequestedDate,
                   CONVERT(varchar, R.fromdate, 103) as FromDate, CONVERT(varchar, R.todate, 103) as ToDate,
                   CONVERT(varchar, R.fromdate, 23) as FromDateIso,
                   R.totalleavedays, ISNULL(R.contactno, '') as contactno,
                   'Approved' as leavestatus,
                   CASE WHEN R.ANFN = '2' THEN 'AN' WHEN R.ANFN = '1' THEN 'FN' ELSE '' END as ANFN,
                   ISNULL(R.DepartureRemarks, '') as DepartureRemarks,
                   CONVERT(varchar, R.DepartureDate, 103) as DepartureOn,
                   CONVERT(varchar, R.DepartureDate, 23) as DepartureDateIso
            FROM SAL_Leave_Request_Mst R
            INNER JOIN SAL_Employee_Mst E ON R.fk_reqempid = E.pk_empid
            INNER JOIN SAL_Leavetype_Mst L ON R.fk_leaveid = L.pk_leaveid
            WHERE {w_sql}
            ORDER BY R.reqdate DESC, R.pk_leavereqid DESC
            OFFSET {offset} ROWS FETCH NEXT {per_page} ROWS ONLY
            """,
            params,
        )
        return rows, total

    @staticmethod
    def get_ro_departure_list(ro_emp_id, emp_code="", page=1, per_page=10):
        offset = (page - 1) * per_page
        where = [
            "R.leavestatus = 'A'",
            "ISNULL(R.iscancelled,'N') = 'N'",
            "R.DepartureDate IS NOT NULL",
            "L.leavetype NOT IN ('Casual Leave', 'Restricted Holiday', 'Station Leave', 'Duty Leave')",
            """NOT EXISTS (
                SELECT 1 FROM SAL_LeaveAdjustmentRequest_Mst A
                INNER JOIN SAL_LeavesTaken_Mst T ON A.fk_leavetakenid = T.pk_leavetakenid
                WHERE T.fk_leavereqid = R.pk_leavereqid AND A.leaveadjstatus IN ('S', 'A') AND ISNULL(A.iscancelled, 'N') = 'N'
            )""",
        ]
        params = []
        if ro_emp_id:
            where.append("R.fk_reportingto = ?")
            params.append(ro_emp_id)
        if emp_code:
            where.append("(E.empcode LIKE ? OR E.empname LIKE ?)")
            params.extend([f"%{emp_code}%", f"%{emp_code}%"])
        w_sql = " AND ".join(where)
        total = DB.fetch_scalar(
            f"SELECT COUNT(*) FROM SAL_Leave_Request_Mst R INNER JOIN SAL_Employee_Mst E ON R.fk_reqempid = E.pk_empid INNER JOIN SAL_Leavetype_Mst L ON R.fk_leaveid = L.pk_leaveid WHERE {w_sql}",
            params,
        )
        query = f"""
            SELECT R.pk_leavereqid as RequestID, E.empname as EmployeeName, E.empcode,
                   L.leavetype as LeaveType, CONVERT(varchar, R.reqdate, 103) as RequestedDate,
                   CONVERT(varchar, R.fromdate, 103) as FromDate, CONVERT(varchar, R.todate, 103) as ToDate,
                   R.totalleavedays, ISNULL(R.contactno, '') as contactno,
                   CASE WHEN R.DepartureDate IS NOT NULL THEN 'Submitted' ELSE 'Pending' END as leavestatus,
                   CASE WHEN R.ANFN = '2' THEN 'AN' WHEN R.ANFN = '1' THEN 'FN' ELSE '' END as ANFN,
                   ISNULL(R.DepartureRemarks, '') as DepartureRemarks,
                   CONVERT(varchar, R.DepartureDate, 103) as DepartureOn
            FROM SAL_Leave_Request_Mst R
            INNER JOIN SAL_Employee_Mst E ON R.fk_reqempid = E.pk_empid
            INNER JOIN SAL_Leavetype_Mst L ON R.fk_leaveid = L.pk_leaveid
            WHERE {w_sql}
            ORDER BY R.reqdate DESC, R.pk_leavereqid DESC
            OFFSET {offset} ROWS FETCH NEXT {per_page} ROWS ONLY
        """
        return DB.fetch_all(query, params), total

    @staticmethod
    def get_ro_approved_leaves_for_cancel(ro_emp_id, page=1, per_page=10):
        offset = (page - 1) * per_page
        where = "R.fk_reportingto = ? AND R.leavestatus = 'A' AND ISNULL(R.iscancelled, 'N') = 'N' AND CONVERT(date, R.todate) >= CONVERT(date, GETDATE())"
        total = DB.fetch_scalar(f"SELECT COUNT(*) FROM SAL_Leave_Request_Mst R WHERE {where}", [ro_emp_id])
        rows = DB.fetch_all(f"""
            SELECT R.pk_leavereqid as RequestID, E.empname as EmployeeName, E.empcode,
                   CASE WHEN ISNULL(R.IsShortLeave, 0) = 1 THEN (L.leavetype + ' (Short Leave)') ELSE L.leavetype END as LeaveType,
                   CONVERT(varchar, R.reqdate, 103) as RequestedDate,
                   CONVERT(varchar, R.fromdate, 103) as FromDate,
                   CONVERT(varchar, R.todate, 103) as ToDate,
                   R.totalleavedays as Days,
                   'Approved' as CurrentStatus,
                   ISNULL(R.contactno, '') as contactno,
                   ISNULL(R.reasonforleave, '') as Reason
            FROM SAL_Leave_Request_Mst R
            INNER JOIN SAL_Employee_Mst E ON R.fk_reqempid = E.pk_empid
            INNER JOIN SAL_Leavetype_Mst L ON R.fk_leaveid = L.pk_leaveid
            WHERE {where}
            ORDER BY R.reqdate DESC, R.fromdate ASC, R.pk_leavereqid DESC
            OFFSET {offset} ROWS FETCH NEXT {per_page} ROWS ONLY
        """, [ro_emp_id])
        return rows, total

    @staticmethod
    def get_leaves_taken(emp_id, page=1, per_page=10):
        if not emp_id:
            return [], 0
        offset = (page - 1) * per_page
        total = DB.fetch_scalar("SELECT COUNT(*) FROM SAL_LeavesTaken_Mst WHERE fk_empid = ?", [emp_id])
        query = f"""
            SELECT T.pk_leavetakenid, T.fk_leaveid, L.leavetype,
                   CONVERT(varchar, T.fromdate, 103) as FromDate,
                   CONVERT(varchar, T.todate, 103) as ToDate,
                   CONVERT(varchar, T.fromdate, 23) as from_iso,
                   CONVERT(varchar, T.todate, 23) as to_iso,
                   CONVERT(varchar, ISNULL(T.reqdate, T.fromdate), 103) as RequestDate,
                   T.totalleavedays as Days, ISNULL(T.remarks, '') as remarks,
                   ISNULL(T.contactno, '') as contactno, ISNULL(T.HPLWMed, 0) as HPLWMed
            FROM SAL_LeavesTaken_Mst T
            INNER JOIN SAL_Leavetype_Mst L ON T.fk_leaveid = L.pk_leaveid
            WHERE T.fk_empid = ?
            ORDER BY T.fromdate DESC
            OFFSET {offset} ROWS FETCH NEXT {per_page} ROWS ONLY
        """
        return DB.fetch_all(query, [emp_id]), total

    @staticmethod
    def get_leaves_taken_for_adj(emp_id):
        return DB.fetch_all(
            "SELECT T.*, L.leavetype FROM SAL_LeavesTaken_Mst T INNER JOIN SAL_Leavetype_Mst L ON T.fk_leaveid = L.pk_leaveid WHERE T.fk_empid = ?",
            [emp_id],
        )

    @staticmethod
    def get_leave_daywise_details_by_taken_id(taken_id):
        res = DB.fetch_all(
            "SELECT CONVERT(varchar, D.dated, 103) as leavedate, DATENAME(dw, D.dated) as day_name, L.leavetype as LeaveType FROM SAL_LeavesTaken_Details D INNER JOIN SAL_LeavesTaken_Mst T ON D.fk_leavetakenid = T.pk_leavetakenid INNER JOIN SAL_Leavetype_Mst L ON T.fk_leaveid = L.pk_leaveid WHERE D.fk_leavetakenid = ?",
            [taken_id],
        )
        if not res:
            res = DB.fetch_all(
                "SELECT CONVERT(varchar, D.leavedate, 103) as leavedate, DATENAME(dw, D.leavedate) as day_name, L.leavetype as LeaveType FROM SAL_Leave_Request_Dtls D INNER JOIN SAL_LeavesTaken_Mst T ON D.fk_leavereqid = T.fk_leavereqid INNER JOIN SAL_Leavetype_Mst L ON T.fk_leaveid = L.pk_leaveid WHERE T.pk_leavetakenid = ?",
                [taken_id],
            )
        return res

    @staticmethod
    def get_offcovered_flag(leave_id, emp_id):
        query = """
            SELECT TOP 1 D.offcovered
            FROM SAL_Leavetype_Details D
            INNER JOIN SAL_Employee_Mst E ON E.pk_empid = ?
            WHERE D.fk_leaveid = ? AND (D.fk_natureid = E.fk_natureid OR ISNULL(D.fk_natureid, '') = '')
            ORDER BY CASE WHEN D.fk_natureid = E.fk_natureid THEN 0 ELSE 1 END, D.pk_id DESC
        """
        row = DB.fetch_one(query, [emp_id, leave_id])
        return bool(row["offcovered"]) if row and row.get("offcovered") is not None else True

    @staticmethod
    def get_holiday_dates_for_loc(loc_id, year_id):
        mst = DB.fetch_one(
            "SELECT TOP 1 pk_locholidayid FROM SAL_LocationWiseHolidays_Mst WHERE fk_locid = ? AND fk_yearid = ? ORDER BY pk_locholidayid DESC",
            [loc_id, year_id],
        )
        if not mst:
            mst = DB.fetch_one(
                "SELECT TOP 1 pk_locholidayid FROM SAL_LocationWiseHolidays_Mst WHERE fk_yearid = ? ORDER BY pk_locholidayid DESC",
                [year_id],
            )
        if not mst:
            return set()
        rows = DB.fetch_all(
            "SELECT holidaydate, todate FROM SAL_LocationWiseHolidays_Trn WHERE fk_locholidayid = ?",
            [mst["pk_locholidayid"]],
        )
        holiday_dates = set()
        for r in rows:
            d1 = r.get("holidaydate")
            d2 = r.get("todate") or d1
            if not d1:
                continue
            cur = d1.date() if hasattr(d1, "date") else d1
            end = d2.date() if hasattr(d2, "date") else d2
            while cur <= end:
                holiday_dates.add(cur)
                cur = cur + timedelta(days=1)
        return holiday_dates

    @staticmethod
    def get_weekly_off_days_for_loc(loc_id):
        row = DB.fetch_one(
            "SELECT TOP 1 sun, mon, tue, wed, thur, fri, sat FROM SAL_WeeklyOff_Mst WHERE fk_locid = ? ORDER BY pk_woffid DESC",
            [loc_id],
        )
        if not row:
            return {6}  # Default Sunday weekly off
        def is_full_off(v):
            s = str(v or "").strip().lower()
            if s in {"y", "yes", "1", "true", "t", "on"}:
                return True
            parts = [p.strip() for p in s.split(",") if p.strip()]
            return len(parts) >= 4 and all(p == "1" for p in parts[:4])
        mapping = {
            6: is_full_off(row.get("sun")),
            0: is_full_off(row.get("mon")),
            1: is_full_off(row.get("tue")),
            2: is_full_off(row.get("wed")),
            3: is_full_off(row.get("thur")),
            4: is_full_off(row.get("fri")),
            5: is_full_off(row.get("sat")),
        }
        return {wd for wd, enabled in mapping.items() if enabled}

    @staticmethod
    def _get_rh_dates_for_loc(loc_id, year_id):
        mst = DB.fetch_one(
            "SELECT TOP 1 pk_locholidayid FROM SAL_LocationWiseHolidays_Mst WHERE fk_locid = ? AND fk_yearid = ? ORDER BY pk_locholidayid DESC",
            [loc_id, year_id],
        )
        if not mst:
            mst = DB.fetch_one(
                "SELECT TOP 1 pk_locholidayid FROM SAL_LocationWiseHolidays_Mst WHERE fk_yearid = ? ORDER BY pk_locholidayid DESC",
                [year_id],
            )
        if not mst:
            return set()
        rows = DB.fetch_all(
            """
            SELECT T.holidaydate, T.todate
            FROM SAL_LocationWiseHolidays_Trn T
            INNER JOIN SAL_CommonHolidays_Mst C ON T.fk_commonholidayid = C.pk_commonholidayid
            WHERE T.fk_locholidayid = ? AND C.fk_holidaytypeid = 20
            """,
            [mst["pk_locholidayid"]],
        )
        rh_dates = set()
        for r in rows:
            d1 = r.get("holidaydate")
            d2 = r.get("todate") or d1
            if not d1:
                continue
            cur = d1.date() if hasattr(d1, "date") else d1
            end = d2.date() if hasattr(d2, "date") else d2
            while cur <= end:
                rh_dates.add(cur)
                cur = cur + timedelta(days=1)
        return rh_dates

    @staticmethod
    def calculate_breakup(from_date, to_date, loc_id, emp_id, leave_id, is_short=False, is_commuted=False, half_day_dates=None):
        try:
            d1 = datetime.strptime(from_date, "%Y-%m-%d").date()
            d2 = datetime.strptime(to_date, "%Y-%m-%d").date()
        except Exception:
            return 0, 0, []
        if d2 < d1:
            return 0, 0, []
        if is_short:
            return 1.0, 1.0, [{
                "date": d1.strftime("%d/%m/%Y"),
                "day": d1.strftime("%A"),
                "counted": True,
                "day_status": "Short Leave",
                "half_day_eligible": False,
                "is_half": False,
            }]

        total_days = float((d2 - d1).days + 1)
        offcovered = LeaveModel.get_offcovered_flag(leave_id, emp_id)

        holiday_dates = set()
        weekly_off_wds = set()
        rh_dates = set()
        if loc_id:
            for yr in range(d1.year, d2.year + 1):
                holiday_dates |= LeaveModel.get_holiday_dates_for_loc(loc_id, yr)
                rh_dates |= LeaveModel._get_rh_dates_for_loc(loc_id, yr)
            weekly_off_wds = LeaveModel.get_weekly_off_days_for_loc(loc_id)

        leave_id_int = _safe_int(leave_id, -1)
        half_set = set(half_day_dates or [])
        rows = []
        leave_days_sum = 0.0
        cur = d1
        while cur <= d2:
            d_str = cur.strftime("%d/%m/%Y")
            is_h = cur in holiday_dates
            is_w = cur.weekday() in weekly_off_wds if weekly_off_wds else False
            is_rh = cur in rh_dates
            if leave_id_int == 7:
                counted = is_rh
                day_status = "Restricted Holiday" if is_rh else "Not RH"
            elif offcovered:
                counted = True
                day_status = "Holiday (Covered)" if is_h else ("Weekly Off (Covered)" if is_w else "Leave")
            else:
                if is_h:
                    counted = False
                    day_status = "Holiday"
                elif is_w:
                    counted = False
                    day_status = "Weekly Off"
                else:
                    counted = True
                    day_status = "Leave"

            # Casual Leave (pk_leaveid=1) & Duty/Station leaves support half-day toggle on working days
            hd_eligible = counted and (leave_id_int in (1, 9, 10))
            is_half = hd_eligible and (d_str in half_set)
            if counted:
                leave_days_sum += 0.5 if is_half else 1.0

            rows.append({
                "date": d_str,
                "day": cur.strftime("%A"),
                "counted": counted,
                "day_status": day_status,
                "half_day_eligible": hd_eligible,
                "is_half": is_half,
            })
            cur = cur + timedelta(days=1)

        if is_commuted and leave_days_sum > 0:
            # CCS HAU rule: Commuted leave debits double HPL days
            leave_days_sum = round(leave_days_sum * 2.0, 2)

        return round(leave_days_sum, 2), total_days, rows

    @staticmethod
    def calculate_days(from_date, to_date, loc_id, is_short=False, emp_id=None, leave_id=None):
        if emp_id and leave_id:
            ld, _, _ = LeaveModel.calculate_breakup(from_date, to_date, loc_id, emp_id, leave_id, is_short=is_short)
            return ld
        if is_short:
            return 1.0
        try:
            d1 = datetime.strptime(from_date, "%Y-%m-%d")
            d2 = datetime.strptime(to_date, "%Y-%m-%d")
            return float((d2 - d1).days + 1)
        except Exception:
            return 0.0


class LeaveTypeModel:
    @staticmethod
    def get_all_leave_types(page=1, per_page=10):
        total = DB.fetch_scalar("SELECT COUNT(*) FROM SAL_Leavetype_Mst")
        offset = (page - 1) * per_page
        rows = DB.fetch_all(
            f"SELECT pk_leaveid as id, leavetype as name, shortdesc FROM SAL_Leavetype_Mst ORDER BY leavetype OFFSET {offset} ROWS FETCH NEXT {per_page} ROWS ONLY"
        )
        return rows, total

    @staticmethod
    def get_leave_type_by_id(lt_id):
        return DB.fetch_one("SELECT * FROM SAL_Leavetype_Mst WHERE pk_leaveid = ?", [lt_id])

    @staticmethod
    def get_leave_type_details(lt_id):
        query = """
            SELECT D.*, N.nature, F.formula_desc
            FROM SAL_Leavetype_Details D
            LEFT JOIN SAL_Nature_Mst N ON D.fk_natureid = N.pk_natureid
            LEFT JOIN SAL_Formula_Mst F ON D.fk_formulaid = F.pk_formulaid
            WHERE D.fk_leaveid = ?
            ORDER BY D.pk_id ASC
        """
        return DB.fetch_all(query, [lt_id])

    @staticmethod
    def get_lookups():
        return {
            "natures": DB.fetch_all("SELECT pk_natureid as id, nature FROM SAL_Nature_Mst ORDER BY nature"),
            "fixed_types": DB.fetch_all("SELECT pk_leavefixedid as id, shortdesc as name FROM SAL_LeaveTypeFixed_Mst WHERE isactive='Y'"),
            "formulas": DB.fetch_all("SELECT pk_formulaid as id, formula_desc as name FROM SAL_Formula_Mst ORDER BY formula_desc"),
        }

    @staticmethod
    def save_leave_type(data, user_id):
        lt_id = (data.get("id") or "").strip()
        dt_id = _date_id()
        fixed_id = data.get("fixed_id") or None
        if lt_id:
            DB.execute(
                """
                UPDATE SAL_Leavetype_Mst
                SET leavetype=?, shortdesc=?, fk_leavefixedid=?, leavenature=?, gender=?, remarks=?, fk_updUserID=?, fk_updDateID=?
                WHERE pk_leaveid=?
                """,
                [data["leavetype"], data["shortdesc"], fixed_id, data["nature_code"], data["gender"], data.get("remarks") or "", user_id, dt_id, lt_id],
            )
            return lt_id
        # pk_leaveid is IDENTITY! Never explicitly insert it.
        new_id = DB.fetch_scalar(
            """
            INSERT INTO SAL_Leavetype_Mst
            (leavetype, shortdesc, fk_leavefixedid, leavenature, gender, remarks, fk_insUserID, fk_insDateID, fk_updUserID, fk_updDateID)
            OUTPUT INSERTED.pk_leaveid
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            [data["leavetype"], data["shortdesc"], fixed_id, data["nature_code"], data["gender"], data.get("remarks") or "", user_id, dt_id, user_id, dt_id],
        )
        return new_id

    @staticmethod
    def save_leave_type_detail(data, user_id):
        pk_id = (data.get("pk_id") or "").strip()
        dt_id = _date_id()
        formula_id = data.get("formula_id") or None
        if pk_id:
            sql = """
                UPDATE SAL_Leavetype_Details
                SET fk_natureid=?, maxperyear=?, cf=?, totalleavelimit=?, leavelimitperinstance=?,
                    fixedtimesissue=?, totaltimesissue=?, cashable=?, amount=?, eligibilityinmonth=?,
                    offcovered=?, totalleavebalancelimit=?, fk_formulaid=?, encashmentdays=?,
                    employeecategory=?, hpl=?, MinimumAvailedLimit=?, Daysbeforeapplyleave=?,
                    fk_updUserID=?, fk_updDateID=?
                WHERE pk_id=?
            """
            params = [
                data["nature_id"], _safe_float(data.get("max_per_year")), data["cf"],
                _safe_float(data.get("cf_limit")), _safe_float(data.get("limit_per_instance")),
                _safe_int(data.get("fixed_times")), _safe_int(data.get("total_times")),
                data["cashable"], _safe_float(data.get("amount")), _safe_int(data.get("eligibility")),
                data["off_covered"], _safe_float(data.get("max_balance")), formula_id,
                _safe_float(data.get("encashment_after")), data["category"], data["hpl"],
                _safe_float(data.get("min_limit")), _safe_int(data.get("days_before")),
                user_id, dt_id, pk_id,
            ]
            DB.execute(sql, params)
        else:
            sql = """
                INSERT INTO SAL_Leavetype_Details
                (fk_leaveid, fk_natureid, maxperyear, cf, totalleavelimit, leavelimitperinstance,
                 fixedtimesissue, totaltimesissue, cashable, amount, eligibilityinmonth, offcovered,
                 totalleavebalancelimit, fk_formulaid, encashmentdays, employeecategory, hpl,
                 MinimumAvailedLimit, Daysbeforeapplyleave, fk_updUserID, fk_updDateID)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """
            params = [
                data["leave_id"], data["nature_id"], _safe_float(data.get("max_per_year")), data["cf"],
                _safe_float(data.get("cf_limit")), _safe_float(data.get("limit_per_instance")),
                _safe_int(data.get("fixed_times")), _safe_int(data.get("total_times")),
                data["cashable"], _safe_float(data.get("amount")), _safe_int(data.get("eligibility")),
                data["off_covered"], _safe_float(data.get("max_balance")), formula_id,
                _safe_float(data.get("encashment_after")), data["category"], data["hpl"],
                _safe_float(data.get("min_limit")), _safe_int(data.get("days_before")),
                user_id, dt_id,
            ]
            DB.execute(sql, params)

    @staticmethod
    def delete_leave_type(lt_id):
        DB.execute("DELETE FROM SAL_Leavetype_Details WHERE fk_leaveid = ?", [lt_id])
        return DB.execute("DELETE FROM SAL_Leavetype_Mst WHERE pk_leaveid = ?", [lt_id])

    @staticmethod
    def delete_leave_type_detail(did):
        return DB.execute("DELETE FROM SAL_Leavetype_Details WHERE pk_id = ?", [did])
