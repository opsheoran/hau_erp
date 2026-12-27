"""
Centralized OWASP Top-10 & Zero-Injection Security Helpers for HAU ERP.

Covers:
- A01 Broken Access Control / IDOR (strict session emp_id scoping & ownership verification)
- A03 Injection (Excel/CSV formula neutralization, strict allowlisted identifiers, typed coercion)
- A05 Security Misconfiguration (OWASP HTTP response headers & cache-control)
- A07/A08 Data Integrity (safe filenames, safe date parsing, bounded numbers)
"""
from flask import session
from datetime import datetime
import re

from app.db import DB


# Formula trigger prefixes for Excel / LibreOffice / Google Sheets (OWASP CSV/Formula Injection)
_FORMULA_PREFIXES = ('=', '+', '-', '@', '\t', '\r', '\n')

# Strict allowlist for tables & PK columns that use next_prefixed_id()
_ALLOWED_PK_TABLES = {
    ('SAL_EmployeeRent_Details', 'pk_emprentid'),
    ('SAL_ITaxComputation_Mst', 'pk_compuid'),
    ('SAL_Employee_SectionDocStatus', 'pk_docid'),
    ('SAL_LoanApply_Mst', 'pk_applyid'),
    ('SAL_EmployeeQualification_Details', 'pk_qualiid'),
    ('Pen_Pension_Request_Mst', 'Pk_id'),
    # UMM non-identity varchar PK master tables
    ('DDO_Mst', 'pk_ddoid'),
    ('Department_Mst', 'pk_deptid'),
    ('UM_Users_Mst', 'pk_userId'),
    ('Location_Mst', 'pk_locid'),
    ('SAL_Section_Mst', 'pk_sectionid'),
    ('SAL_Grade_Mst', 'pk_gradeid'),
    ('SAL_Designation_Mst', 'pk_desgid'),
    ('SAL_Class_Mst', 'pk_classid'),
    ('Sal_ControllingOffice_Mst', 'pk_Controllid'),
    ('Religion_Mst', 'pk_religionid'),
    ('DDO_Loc_Mapping', 'pk_mapid'),
    ('Comm_Country_State_City_Mst', 'Pk_Id'),
    ('LRS_FinYear_Mst', 'pk_finyearid'),
    ('SAL_Financial_Year', 'pk_finid'),
    # Establishment non-identity varchar PK master tables
    ('SAL_CityCategory_Mst', 'pk_ccid'),
    ('SAL_City_Mst', 'pk_cityid'),
    ('SAL_Category_Mst', 'pk_catid'),
    ('SAL_Discipline_Mst', 'pk_disid'),
    ('SAL_GadNongad_Mst', 'pk_gadid'),
    # Establishment employee sub-form non-identity varchar PK tables
    ('SAL_EmployeeDocument_Details', 'pk_empdocid'),
    ('SAL_EmployeeFamily_Details', 'pk_familyid'),
    ('SAL_EmployeeMemo_Details', 'pk_issueid'),
    ('SAL_EmployeePreviousJob_Details', 'pk_pjobid'),
    ('SAL_EmployeeForeignVisit_Details', 'pk_visitid'),
    ('SAL_EmployeeTraining_Details', 'pk_trainingid'),
    ('SAL_EmployeeDepartmentalExam_Details', 'pk_deptexamid'),
    ('EST_Disciplinary_Action_Details', 'pk_discid'),
    ('SAL_EmpPromotion_Details', 'pk_pid'),
    # HRMS Payroll non-identity varchar PK tables
    ('SAL_Nature_Mst', 'pk_natureid'),
    ('SAL_Formula_Mst', 'pk_formulaid'),
    ('SAL_LoanNature_Mst', 'pk_lnatureid'),
    ('SAL_Quarter_Mst', 'pk_quarterid'),
    ('SAL_QuarterCategory_Mst', 'pk_qcatid'),
    ('SAL_Bank_Mst', 'pk_bankid'),
    ('SAL_DesignationFundType_Map', 'pk_mapid'),
    ('SAL_HeadSlab_Details', 'pk_trnid'),
    ('SAL_Employee_Increment', 'pk_iid'),
    ('SAL_EmployeeQuarter_Details', 'pk_trnid'),
    ('SAL_Employee_Mst', 'pk_empid'),
    ('SAL_LoanTransaction_Mst', 'pk_lid'),
    ('SAL_InsuranceTransaction_Details', 'pk_insid'),
    ('SAL_EmployeeQuarter_Details', 'pk_trnid'),
    ('SAL_Salary_Master', 'pk_salid'),
    ('SAL_Salary_Bill_Mst', 'pk_billid'),
    ('Acct_Bill_Master', 'Pk_BillId'),
    ('SAL_Arrear_Bill_Mst', 'pk_billid'),
    ('SAL_Employee_Arrear_Mst', 'pk_arrearid'),
    ('SAL_Employee_Arrear_Details', 'pk_detailid'),
    ('SAL_LTC_Bill_Mst', 'pk_billid'),
    ('SAL_PLEncashment_Bill_Mst', 'pk_billid'),
    ('Acct_Remuneration_Bill_Master', 'Pk_BillId'),
    # Tax Management (Module 73) non-identity varchar PK tables
    ('SAL_Sections_Mst', 'pk_secid'),
    ('SAL_SubSections_Mst', 'pk_subsecid'),
    ('SAL_TaxDeductor_Mst', 'pk_dedId'),
    ('SAL_Employee_OtherIncome_Loss', 'pk_trnid'),
    ('SAL_PreTax_Details', 'pk_pretaxid'),
    ('SAL_TaxChallan_Mst', 'pk_challanid'),
    ('SAL_Icometaxcalaculation_Mst', 'pk_transcode'),
}


def safe_excel_cell(val, max_len=500):
    """Sanitize untrusted text placed into Excel/CSV cells to neutralize formula injection."""
    if val is None:
        return ""
    s = str(val).replace('\x00', '').strip()
    if len(s) > max_len:
        s = s[:max_len]
    if s and s[0] in _FORMULA_PREFIXES:
        return "'" + s
    return s


def safe_str(val, max_len=500, default=''):
    """Clean untrusted text input: strip NUL bytes and enforce bounded length."""
    if val is None:
        return default
    s = str(val).replace('\x00', '').strip()
    if len(s) > max_len:
        s = s[:max_len]
    return s


def safe_float(val, default=0.0, min_val=None, max_val=None):
    """Safely parse finite float with optional range clamping."""
    try:
        if val is None or str(val).strip() == '':
            num = float(default)
        else:
            num = float(val)
        if num != num or num in (float('inf'), float('-inf')):
            num = float(default)
    except (TypeError, ValueError):
        num = float(default)
    if min_val is not None and num < min_val:
        num = float(min_val)
    if max_val is not None and num > max_val:
        num = float(max_val)
    return num


def safe_int(val, default=0, min_val=None, max_val=None):
    """Safely parse integer with optional range clamping."""
    try:
        if val is None or str(val).strip() == '':
            num = int(default)
        else:
            num = int(float(val))
    except (TypeError, ValueError):
        num = int(default)
    if min_val is not None and num < min_val:
        num = int(min_val)
    if max_val is not None and num > max_val:
        num = int(max_val)
    return num


def safe_date_iso(val):
    """Validate and normalize date input (YYYY-MM-DD or DD/MM/YYYY) into ISO YYYY-MM-DD."""
    if not val:
        return None
    s = str(val).strip()
    for fmt in ('%Y-%m-%d', '%d/%m/%Y', '%d-%m-%Y'):
        try:
            return datetime.strptime(s, fmt).strftime('%Y-%m-%d')
        except ValueError:
            continue
    return None


def safe_filename(name, default='download', ext=''):
    """Strip path traversal, CRLF, quotes, and special characters from filenames."""
    raw = str(name or '').replace('\x00', '').replace('\r', '').replace('\n', '')
    raw = raw.split('/')[-1].split('\\')[-1]
    cleaned = re.sub(r'[^A-Za-z0-9._-]+', '_', raw).strip('._')
    if not cleaned:
        cleaned = default
    if ext and not cleaned.lower().endswith(ext.lower()):
        cleaned = f"{cleaned}{ext}"
    return cleaned[:120]


def date_id_15():
    """Return legacy <=15-char date stamp matching HAU ERP varchar(15) audit columns."""
    return datetime.now().strftime("%b %d %Y %H:")[:15]


def is_portal_admin(user_id=None):
    """Return True only if user is a super admin or explicit Administrator role."""
    uid = user_id or session.get('user_id')
    if not uid:
        return False
    from app.models.nav import NavModel
    if NavModel._is_super_admin(uid):
        return True
    role = (session.get('role') or '').strip().lower()
    return role in ('super admin', 'superadmin', 'admin', 'administrator')


def is_reporting_officer(emp_id):
    """Return True if emp_id acts as a Reporting Officer, HOD, Controlling Officer, or approver."""
    if not emp_id:
        return False
    try:
        checks = [
            ("SELECT TOP 1 1 FROM SAL_Leave_Request_Mst WHERE fk_reportingto = ?", [emp_id]),
            ("SELECT TOP 1 1 FROM Department_Mst WHERE Hod_Id = ?", [emp_id]),
            ("SELECT TOP 1 1 FROM Sal_ControllingOffice_Mst WHERE ControllingOfficer_Id = ?", [emp_id]),
            ("SELECT TOP 1 1 FROM Emp_AnnualProperty_return_Mst WHERE fk_EmpIDSendTo = ?", [emp_id]),
            ("SELECT TOP 1 1 FROM EMP_NonTeachingACPVerify_Approval WHERE SendToEmpId = ?", [emp_id]),
            ("SELECT TOP 1 1 FROM sal_emp_teachersPromotion_Approval WHERE fk_apprEmpID = ?", [emp_id]),
        ]
        for sql, params in checks:
            if DB.fetch_scalar(sql, params):
                return True
    except Exception:
        return False
    return False


def resolve_portal_emp_id():
    """
    Resolve active employee ID for Employee Portal screens.
    - Normal employees are strictly locked to their own session['emp_id'] (OWASP A01).
    - Super Admins whose UM_Users_Mst.fk_empId is NULL (e.g. rsingh1 / admin) automatically
      resolve to their selected portal_emp_id or a matching active employee so all
      Employee Portal links (Leave Request, My Profile, Salary Slip, SAR, LMS, etc.) work.
    """
    emp_id = session.get('emp_id')
    if emp_id:
        return emp_id
    if not session.get('user_id') or not is_portal_admin():
        return None
    cached = session.get('portal_emp_id')
    if cached:
        session['emp_id'] = cached
        return cached
    # Try matching admin's name (exact or close) to an active employee first
    uname = (session.get('user_name') or '').strip()
    row = None
    if uname:
        row = DB.fetch_one(
            "SELECT TOP 1 pk_empid FROM SAL_Employee_Mst "
            "WHERE ISNULL(employeeleftstatus, 'N') = 'N' AND LOWER(LTRIM(RTRIM(empname))) = LOWER(?)",
            [uname],
        )
        if not row and ' ' in uname:
            first_tok = uname.split()[0]
            last_tok = uname.split()[-1]
            row = DB.fetch_one(
                "SELECT TOP 1 pk_empid FROM SAL_Employee_Mst "
                "WHERE ISNULL(employeeleftstatus, 'N') = 'N' AND empname LIKE ? AND empname LIKE ?",
                [f"%{first_tok[:4]}%", f"%{last_tok}%"],
            )
    if not row:
        row = DB.fetch_one(
            "SELECT TOP 1 pk_empid FROM SAL_Employee_Mst "
            "WHERE pk_empid = 'ES-271' AND ISNULL(employeeleftstatus, 'N') = 'N'"
        ) or DB.fetch_one(
            "SELECT TOP 1 pk_empid FROM SAL_Employee_Mst WHERE ISNULL(employeeleftstatus, 'N') = 'N' ORDER BY pk_empid"
        )
    if row and row.get('pk_empid'):
        resolved = str(row['pk_empid'])
        session['portal_emp_id'] = resolved
        session['emp_id'] = resolved
        session['portal_emp_emulated'] = True
        return resolved
    return None


def resolve_scoped_emp_id(requested_emp_id=None, allow_admin_override=False):
    """
    Prevent IDOR (OWASP A01):
    - Normal employees are ALWAYS locked to session['emp_id'].
    - Admins may view another employee only when allow_admin_override=True and requested_emp_id is valid.
    """
    session_emp = resolve_portal_emp_id()
    if allow_admin_override and requested_emp_id and is_portal_admin():
        cand = safe_str(requested_emp_id, max_len=30)
        if cand and re.match(r'^[A-Za-z0-9_-]{1,30}$', cand):
            exists = DB.fetch_scalar("SELECT TOP 1 pk_empid FROM SAL_Employee_Mst WHERE pk_empid = ?", [cand])
            if exists:
                return str(exists)
    return session_emp


def is_record_owner(record_emp_id, allow_admin=False):
    """Strict ownership verification for record read/update/delete/download."""
    if allow_admin and is_portal_admin():
        return True
    session_emp = session.get('emp_id')
    if not session_emp or not record_emp_id:
        return False
    return str(record_emp_id).strip().lower() == str(session_emp).strip().lower()


def next_prefixed_id(table, pk_col, prefix='EP-'):
    """Safely generate next varchar primary key for allowlisted legacy tables without IDENTITY."""
    if (table, pk_col) not in _ALLOWED_PK_TABLES:
        raise ValueError("Table/column pair not in PK generation allowlist")
    if not re.match(r'^[A-Za-z0-9_-]{1,10}$', prefix):
        raise ValueError("Invalid prefix")
    plen = len(prefix)
    sql = (
        f"SELECT MAX(TRY_CAST(SUBSTRING([{pk_col}], ?, 18) AS BIGINT)) "
        f"FROM [{table}] WHERE [{pk_col}] LIKE ?"
    )
    max_num = DB.fetch_scalar(sql, [plen + 1, f"{prefix}%"]) or 0
    return f"{prefix}{int(max_num) + 1}"


def apply_owasp_headers(response, path=''):
    """Apply OWASP recommended HTTP security headers on every response."""
    response.headers.setdefault('X-Content-Type-Options', 'nosniff')
    response.headers.setdefault('X-Frame-Options', 'SAMEORIGIN')
    response.headers.setdefault('Referrer-Policy', 'strict-origin-when-cross-origin')
    response.headers.setdefault('Permissions-Policy', 'geolocation=(), microphone=(), camera=()')
    # Compatible CSP that prevents framing/object/form hijacking while supporting existing UI libraries
    response.headers.setdefault(
        'Content-Security-Policy',
        "default-src 'self' https://cdn.jsdelivr.net https://cdnjs.cloudflare.com https://code.jquery.com https://fonts.googleapis.com https://fonts.gstatic.com; "
        "img-src 'self' data: blob: https://cdn-icons-png.flaticon.com; "
        "style-src 'self' 'unsafe-inline' https://cdn.jsdelivr.net https://cdnjs.cloudflare.com https://fonts.googleapis.com; "
        "script-src 'self' 'unsafe-inline' 'unsafe-eval' https://cdn.jsdelivr.net https://cdnjs.cloudflare.com https://code.jquery.com; "
        "object-src 'none'; base-uri 'self'; frame-ancestors 'self'; form-action 'self';"
    )
    # Prevent browser/proxy caching of sensitive personal/financial/authenticated screens & dynamic PDFs
    sensitive_prefixes = (
        '/hrms/', '/leave/', '/payroll/', '/auth/', '/establishment/', '/umm/',
        '/attendance/', '/fee/', '/research/', '/tax/', '/rti/', '/farm/',
        '/student/', '/academics/', '/examination/', '/pre_exam/',
        '/budget/', '/accounts/', '/pension/', '/pf/', '/bill_tracking/',
        '/sar_admin/', '/preadmission/',
    )
    if (
        (any(path.startswith(p) for p in sensitive_prefixes) or path == '/' or response.mimetype == 'application/pdf')
        and not path.startswith('/static/')
    ):
        response.headers['Cache-Control'] = 'no-store, no-cache, must-revalidate, private, max-age=0'
        response.headers['Pragma'] = 'no-cache'
        response.headers['Expires'] = '0'
    return response
