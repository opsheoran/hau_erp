from flask import Blueprint, render_template, request, jsonify, session, redirect, url_for, flash, make_response, current_app
from app.db import DB
from app.models import (
    LeaveModel,
    NavModel,
    EmployeeModel,
    LeaveAssignmentModel,
    LeaveEncashmentModel,
    LeaveReportModel,
    LeaveConfigModel,
    HolidayModel,
    WeeklyOffModel,
    LeaveTypeModel,
)
from app.models.leave import _date_id
from app.report_engine import generate_crystal_pdf
from app.security import safe_date_iso, safe_filename, safe_excel_cell, resolve_portal_emp_id
from app.utils import clean_json_data
from functools import wraps
from datetime import datetime, timedelta
import math
import io
import os

leave_bp = Blueprint('leave', __name__)

LEAVE_MENU_CONFIG = {
    'Master': {
        'Main Menu': {
            'Leave Masters': [
                'Common Holidays Master',
                'Holiday Location Master',
                'Location Wise Holidays Master',
                'Weekly Off Master',
                'Leave Type Master',
            ]
        }
    },
    'Transaction': {
        'Main Menu': {
            'Leave Transactions': [
                'Employee Previous Leave Assign',
                'Leave Request',
                'Service Departure Details',
                'Employee Leave Assignment',
                'Service Departure Status',
                'Service Departure from Admin',
                'Employee CPL Assignment',
                'Service Joining Date',
                'Leave Approval',
                'Service Joining Status',
                'Leave Adjustment Request',
                'Leave Adjustment Approval',
                'Leave Extend Request',
                'Cancel Approved Leaves',
                'Leave Encashment',
                'Service Joining from Admin',
                'Leave Transaction',
                'Update Earned Leave Balance',
            ]
        }
    },
    'Reports': {
        'Main Menu': {
            'Leave Reports': [
                'Leave Transaction Reports',
                'Leave Reconcilliation Report',
                'Employee Leave Details',
            ]
        }
    },
}


def _make_pagination(page, total, per_page=10):
    total_pages = math.ceil(total / per_page) if total else 1
    return {
        'page': page,
        'per_page': per_page,
        'total': total,
        'total_pages': total_pages,
        'has_prev': page > 1,
        'has_next': page < total_pages,
    }


def _has_any_permission(user_id, loc_id, captions):
    for cap in captions:
        perm = NavModel.check_permission(user_id, loc_id, cap)
        if perm and perm.get('AllowView'):
            return perm
    return None


@leave_bp.before_request
def ensure_module():
    if 'user_id' not in session:
        return redirect(url_for('auth.login'))

    if session.get('ui_mode') == 'portal':
        session['current_module_id'] = 63
        resolve_portal_emp_id()
    else:
        session['current_module_id'] = 75


_RO_PORTAL_APPROVAL_CAPTIONS = {
    'Leave Approval',
    'Leave Adjustment Approval',
    'Leave Cancel Approval',
}


def permission_required(page_caption):
    def decorator(f):
        @wraps(f)
        def decorated_function(*args, **kwargs):
            if 'user_id' not in session:
                return redirect(url_for('auth.login'))
            user_id = session['user_id']
            loc_id = session.get('selected_loc')
            captions = page_caption if isinstance(page_caption, (list, tuple)) else [page_caption]
            perm = _has_any_permission(user_id, loc_id, captions)
            if not perm:
                # Allow Reporting Officers / HODs to act on subordinate leave approvals from Employee Portal
                if any(c in _RO_PORTAL_APPROVAL_CAPTIONS for c in captions):
                    from app.security import is_reporting_officer
                    if is_reporting_officer(session.get('emp_id')):
                        return f(*args, **kwargs)
                cap_lbl = captions[0] if captions else 'this Leave page'
                flash(f'Access Denied: You do not have View right for "{cap_lbl}" at this location.', 'perm_denied')
                return redirect(url_for('main.index'))
            return f(*args, **kwargs)

        return decorated_function

    return decorator


# ==============================================================================
# JSON & PRINT APIs
# ==============================================================================

def _can_view_leave_request(mst):
    """OWASP A01: Verify current user may view a leave request (owner, RO, recommender, or Leave Admin)."""
    if not mst:
        return False
    from app.security import is_portal_admin
    user_id = session.get('user_id')
    emp_id = session.get('emp_id')
    loc_id = session.get('selected_loc')
    if is_portal_admin(user_id):
        return True
    if str(mst.get('fk_reqempid')) == str(emp_id) or str(mst.get('fk_requesterid')) == str(user_id):
        return True
    if any(str(mst.get(k)) == str(emp_id) for k in ('fk_reportingto', 'recommendEmpCode', 'recommendEmpCode2', 'recommendEmpCode3')):
        return True
    if _has_any_permission(user_id, loc_id, ['Leave Transaction', 'Service Joining from Admin', 'Service Departure from Admin']):
        return True
    return False


@leave_bp.route('/api/request_details/<req_id>')
def api_request_details(req_id):
    res = LeaveModel.get_request_details(req_id)
    if not res or not res.get('master'):
        return jsonify({'error': 'Leave request not found'}), 404
    if not _can_view_leave_request(res['master']):
        return jsonify({'error': 'Forbidden'}), 403
    return jsonify(clean_json_data(res))


@leave_bp.route('/api/lookups')
def api_lookups():
    lookups = LeaveAssignmentModel.get_all_filter_lookups()
    return jsonify({
        'depts': lookups['departments'],
        'ddos': lookups['ddos'],
        'locs': lookups['locations'],
        'desgs': lookups['designations'],
        'natures': lookups['natures'],
        'controlling_officers': lookups['controlling_officers'],
        'sections': lookups['sections'],
        'cities': lookups['cities'],
        'classes': lookups['classes'],
    })


@leave_bp.route('/api/cascade_ddos')
def api_cascade_ddos():
    """Return DDOs mapped to selected Controlling Officer (exact live DDO_Mst.fk_Controllid)."""
    controlling_id = (request.args.get('controlling_id') or '').strip()
    ddos = LeaveAssignmentModel.get_ddos_by_controlling(controlling_id or None)
    return jsonify({'ddos': clean_json_data(ddos)})


@leave_bp.route('/api/cascade_ddo_children')
def api_cascade_ddo_children():
    """Return Locations (DDO_Loc_Mapping) & Departments (Sal_DDO_Dept_Map_Mst/Dtl) for selected DDO."""
    ddo_id = (request.args.get('ddo_id') or '').strip()
    empty_if_none = request.args.get('empty_if_none') == '1'
    if ddo_id:
        locs = LeaveAssignmentModel.get_locations_by_ddo(ddo_id)
        depts = LeaveAssignmentModel.get_departments_by_ddo(ddo_id)
    elif empty_if_none:
        locs, depts = [], []
    else:
        locs = LeaveAssignmentModel.get_locations_by_ddo(None)
        depts = LeaveAssignmentModel.get_departments_by_ddo(None)
    return jsonify({
        'locations': clean_json_data(locs),
        'departments': clean_json_data(depts),
    })


@leave_bp.route('/api/employee/search')
def api_employee_search():
    term = (request.args.get('term') or '').strip()
    if len(term) < 2:
        return jsonify([])
    query = """
        SELECT TOP 100
            E.pk_empid as id,
            E.empname as name,
            E.empcode as code,
            ISNULL(E.manualempcode, E.empcode) as manual_code,
            ISNULL(DS.designation, '') as designation,
            ISNULL(DP.description, '') as department,
            ISNULL(DDO.Description, '') as ddo,
            ISNULL(L.locname, '') as location,
            COALESCE(NULLIF(LTRIM(RTRIM(O.corresContactNo)), ''), NULLIF(LTRIM(RTRIM(O.permanentContactNo)), ''), ISNULL(E.permanentcontactno, '')) as contact,
            E.fk_locid as loc_id,
            E.fk_ddoid as ddo_id,
            E.fk_deptid as dept_id,
            E.fk_desgid as desg_id
        FROM SAL_Employee_Mst E
        LEFT JOIN SAL_EmployeeOther_Details O ON E.pk_empid = O.fk_empid
        LEFT JOIN SAL_Designation_Mst DS ON E.fk_desgid = DS.pk_desgid
        LEFT JOIN Department_Mst DP ON E.fk_deptid = DP.pk_deptid
        LEFT JOIN DDO_Mst DDO ON E.fk_ddoid = DDO.pk_ddoid
        LEFT JOIN Location_Mst L ON E.fk_locid = L.pk_locid
        WHERE (E.empname LIKE ? OR E.empcode LIKE ? OR E.manualempcode LIKE ?)
          AND E.employeeleftstatus = 'N'
        ORDER BY E.empname
    """
    return jsonify(DB.fetch_all(query, [f'%{term}%', f'%{term}%', f'%{term}%']))


@leave_bp.route('/api/employee/search_advanced')
def api_employee_search_advanced():
    code = (request.args.get('emp_code') or '').strip()
    manual = (request.args.get('manual_code') or '').strip()
    name = (request.args.get('emp_name') or '').strip()
    ddo = (request.args.get('ddo_id') or '').strip()
    loc = (request.args.get('loc_id') or '').strip()
    dept = (request.args.get('dept_id') or '').strip()
    desg = (request.args.get('desg_id') or '').strip()
    controlling = (request.args.get('controlling_id') or '').strip()
    nature = (request.args.get('nature_id') or '').strip()
    class_id = (request.args.get('class_id') or '').strip()
    section = (request.args.get('section_id') or '').strip()
    city = (request.args.get('city_id') or '').strip()

    where = ["E.employeeleftstatus = 'N'"]
    params = []

    if code:
        where.append("E.empcode LIKE ?")
        params.append(f"%{code}%")
    if manual:
        where.append("E.manualempcode LIKE ?")
        params.append(f"%{manual}%")
    if name:
        where.append("E.empname LIKE ?")
        params.append(f"%{name}%")
    if ddo:
        where.append("(E.fk_ddoid = ? OR E.postingddo = ?)")
        params.extend([ddo, ddo])
    if loc:
        where.append("E.fk_locid = ?")
        params.append(loc)
    if dept:
        where.append("E.fk_deptid = ?")
        params.append(dept)
    if desg:
        where.append("E.fk_desgid = ?")
        params.append(desg)
    if controlling:
        where.append("(E.fk_controllingid = ? OR E.fk_postedcontrollingid = ?)")
        params.extend([controlling, controlling])
    if nature:
        where.append("E.fk_natureid = ?")
        params.append(nature)
    if class_id:
        where.append("DS.fk_classId = ?")
        params.append(class_id)
    if section:
        where.append("(E.fk_sectionid = ? OR E.fk_postedsectionid = ?)")
        params.extend([section, section])
    if city:
        where.append("E.fk_cityid = ?")
        params.append(city)

    query = f"""
        SELECT TOP 150
            E.pk_empid as id,
            E.empname as name,
            E.empcode as code,
            ISNULL(E.manualempcode, E.empcode) as manual_code,
            ISNULL(DS.designation, '') as designation,
            ISNULL(DP.description, '') as department,
            ISNULL(DDO.Description, '') as ddo,
            ISNULL(L.locname, '') as location,
            COALESCE(NULLIF(LTRIM(RTRIM(O.corresContactNo)), ''), NULLIF(LTRIM(RTRIM(O.permanentContactNo)), ''), ISNULL(E.permanentcontactno, '')) as contact,
            E.fk_locid as loc_id,
            E.fk_ddoid as ddo_id,
            E.fk_deptid as dept_id,
            E.fk_desgid as desg_id
        FROM SAL_Employee_Mst E
        LEFT JOIN SAL_EmployeeOther_Details O ON E.pk_empid = O.fk_empid
        LEFT JOIN SAL_Designation_Mst DS ON E.fk_desgid = DS.pk_desgid
        LEFT JOIN Department_Mst DP ON E.fk_deptid = DP.pk_deptid
        LEFT JOIN DDO_Mst DDO ON E.fk_ddoid = DDO.pk_ddoid
        LEFT JOIN Location_Mst L ON E.fk_locid = L.pk_locid
        WHERE {' AND '.join(where)}
        ORDER BY E.empname
    """
    return jsonify(DB.fetch_all(query, params))


@leave_bp.route('/api/holiday_details/<locholiday_id>')
def api_holiday_details(locholiday_id):
    query = """
        SELECT C.pk_commonholidayid, C.commonholiday as Holiday,
               HT.holidaytype as HolidayType,
               CONVERT(varchar, T.holidaydate, 103) as FromDate,
               CONVERT(varchar, T.todate, 103) as ToDate,
               T.remarks as Remarks
        FROM SAL_CommonHolidays_Mst C
        LEFT JOIN SAL_LocationWiseHolidays_Trn T ON C.pk_commonholidayid = T.fk_commonholidayid
             AND T.fk_locholidayid = ?
        LEFT JOIN SAL_HolidayType_Mst HT ON C.fk_holidaytypeid = HT.pk_holidaytypeid
        ORDER BY C.displayorder
    """
    return jsonify(DB.fetch_all(query, [locholiday_id]))


@leave_bp.route('/api/common_holidays')
def api_common_holidays():
    query = """
        SELECT C.pk_commonholidayid, C.commonholiday, HT.holidaytype
        FROM SAL_CommonHolidays_Mst C
        LEFT JOIN SAL_HolidayType_Mst HT ON C.fk_holidaytypeid = HT.pk_holidaytypeid
        ORDER BY C.displayorder
    """
    return jsonify(DB.fetch_all(query))


@leave_bp.route('/api/el_balance')
def api_el_balance():
    from app.security import is_portal_admin
    req_emp = request.args.get('emp_id')
    own_emp = session.get('emp_id')
    if req_emp and str(req_emp) != str(own_emp):
        if not (is_portal_admin() or _has_any_permission(
            session.get('user_id'), session.get('selected_loc'),
            ['Leave Transaction', 'Leave Encashment', 'Leave Approval', 'Update Earned Leave Balance']
        )):
            req_emp = own_emp
    emp_id = req_emp or own_emp
    balance = 0.0
    if emp_id:
        try:
            calc = DB.fetch_scalar("SELECT dbo.SAL_SP_CalculateEL_CurrentBalance(?, 2)", [emp_id])
            if calc is not None and float(calc) > 0:
                balance = float(calc)
        except Exception:
            pass
        if balance <= 0:
            res = DB.fetch_one(
                "SELECT TOP 1 el_balance FROM SAL_EarnedLeave_Details WHERE fk_empid = ? ORDER BY sno_for_emp DESC, pk_elid DESC",
                [emp_id],
            )
            if res and res.get('el_balance') is not None:
                balance = float(res['el_balance'])
    return jsonify({'balance': f"{balance:.2f}"})


@leave_bp.route('/api/holiday_locations')
def api_holiday_locations():
    return jsonify(HolidayModel.get_holiday_locations())


@leave_bp.route('/api/check_mapping_exists')
def api_check_mapping_exists():
    hloc_id = request.args.get('hloc_id')
    lyear = request.args.get('lyear')
    if not hloc_id or not lyear:
        return jsonify({'exists': False})
    mapping = DB.fetch_one(
        "SELECT pk_locholidayid FROM SAL_LocationWiseHolidays_Mst WHERE fk_holidaylocid = ? AND fk_yearid = ?",
        [hloc_id, lyear],
    )
    if mapping:
        return jsonify({'exists': True, 'id': mapping['pk_locholidayid']})
    return jsonify({'exists': False})


@leave_bp.route('/api/loc_holiday/print/<int:locholiday_id>')
def api_loc_holiday_print(locholiday_id):
    mst, rows = HolidayModel.get_loc_holiday_print_rows(locholiday_id)
    if not mst:
        return "Location-wise holiday record not found.", 404
    pdf_rows = []
    for idx, r in enumerate(rows, 1):
        to_str = r['to_fmt'] if r.get('to_fmt') and r['to_fmt'] != r.get('from_fmt') else (r.get('from_fmt') or '')
        pdf_rows.append([
            str(idx),
            r.get('commonholiday') or '',
            r.get('holidaytype') or '',
            r.get('from_fmt') or '',
            to_str,
            r.get('day_name') or '',
            r.get('remarks') or '',
        ])
    pdf_buf = generate_crystal_pdf(
        title='LOCATION WISE HOLIDAY CALENDAR',
        subtitle=f"Holiday Location : {mst.get('holidayloc')}   |   Year : {mst.get('fk_yearid')}",
        headers=['S.No.', 'Holiday', 'Holiday Type', 'From Date', 'To Date', 'Day', 'Remarks'],
        rows=pdf_rows or [['-', 'No holidays assigned.', '-', '-', '-', '-', '-']],
        landscape_mode=False,
        page_size='A4',
        col_width_ratios=[0.07, 0.28, 0.14, 0.12, 0.12, 0.12, 0.15],
        signature_labels=['Prepared By', 'Assistant Registrar', 'Registrar'],
    )
    fname = safe_filename(f"Holiday_Calendar_{mst.get('holidayloc')}_{mst.get('fk_yearid')}.pdf", default="Holiday_Calendar.pdf", ext=".pdf")
    resp = make_response(pdf_buf.getvalue())
    resp.headers['Content-Type'] = 'application/pdf'
    resp.headers['Content-Disposition'] = f'inline; filename="{fname}"'
    return resp


@leave_bp.route('/api/calculate_days')
def api_calculate_days():
    f, t = request.args.get('from'), request.args.get('to')
    loc = request.args.get('loc_id') or session.get('selected_loc')
    leave_id = request.args.get('leave_id')
    emp_id = request.args.get('emp_id') or session.get('emp_id')
    is_short = request.args.get('short') == 'true'
    is_commuted = request.args.get('commuted') == 'true'

    if not (f and t and leave_id):
        return jsonify({'days': 0, 'total_days': 0, 'rows': []})

    try:
        leave_days, total_days, rows = LeaveModel.calculate_breakup(
            f, t, loc_id=loc, emp_id=emp_id, leave_id=leave_id,
            is_short=is_short, is_commuted=is_commuted,
        )

        nearby_rh = []
        if str(leave_id) == '7' and leave_days == 0 and loc:
            try:
                year = datetime.strptime(f, "%Y-%m-%d").year
                valid_rh = sorted(list(LeaveModel._get_rh_dates_for_loc(loc, year)))
                f_date = datetime.strptime(f, "%Y-%m-%d").date()
                nearby = sorted([(abs((rh - f_date).days), rh) for rh in valid_rh])
                nearby_rh = [rh.strftime("%d/%m/%Y") for _, rh in nearby[:3]]
            except Exception:
                pass

        return jsonify({
            'days': leave_days,
            'total_days': total_days,
            'rows': rows,
            'nearby_rh': nearby_rh,
            'is_commuted': is_commuted,
        })
    except Exception:
        current_app.logger.exception("Leave calculate_days failed")
        return jsonify({'days': 0, 'total_days': 0, 'rows': [], 'error': 'Unable to calculate leave days for the selected dates.'})


@leave_bp.route('/api/taken_daywise/<taken_id>')
def api_taken_daywise(taken_id):
    emp_id = session.get('emp_id')
    taken = LeaveModel.get_leave_taken_details(taken_id)
    if not taken:
        return jsonify({'rows': []})
    from app.security import is_portal_admin
    if not is_portal_admin() and str(taken.get('fk_empid')) != str(emp_id):
        return jsonify({'error': 'Forbidden'}), 403
    rows = LeaveModel.get_leave_daywise_details_by_taken_id(taken_id)
    return jsonify({'rows': clean_json_data(rows), 'taken': clean_json_data(taken)})


@leave_bp.route('/leave_information')
def leave_information():
    """Printable CCS HAU Leave Rules & Information Guide (Download Leave Information parity)."""
    leave_types = DB.fetch_all(
        """
        SELECT L.pk_leaveid, L.leavetype, L.shortdesc,
               CASE L.leavenature WHEN 'N' THEN 'Normal' ELSE ISNULL(L.leavenature, 'Normal') END AS leavenature,
               CASE L.gender WHEN 'B' THEN 'Both' WHEN 'M' THEN 'Male' WHEN 'F' THEN 'Female' ELSE 'Both' END AS gender,
               ISNULL(L.remarks, '') AS remarks
        FROM SAL_Leavetype_Mst L
        ORDER BY L.leavetype
        """
    )
    return render_template('leave/leave_information.html', leave_types=leave_types)


@leave_bp.route('/leave_information/pdf')
def leave_information_pdf():
    """Crystal Reports PDF version of CCS HAU Leave Rules & Types Information Guide."""
    leave_types = DB.fetch_all(
        """
        SELECT L.pk_leaveid, L.leavetype, L.shortdesc,
               CASE L.leavenature WHEN 'N' THEN 'Normal' WHEN 'L' THEN 'Leave Without Allowance'
                    WHEN 'O' THEN 'Weekly Off' WHEN 'H' THEN 'Holiday' WHEN 'F' THEN 'Half Holiday'
                    WHEN 'R' THEN 'Restricted Holiday' ELSE ISNULL(L.leavenature, 'Normal') END AS leavenature,
               CASE L.gender WHEN 'B' THEN 'Both' WHEN 'M' THEN 'Male' WHEN 'F' THEN 'Female' ELSE 'Both' END AS gender,
               ISNULL(L.remarks, '') AS remarks
        FROM SAL_Leavetype_Mst L
        ORDER BY L.leavetype
        """
    )
    rows = [
        [str(i), lt.get('leavetype') or '', lt.get('shortdesc') or '', lt.get('leavenature') or '', lt.get('gender') or 'Both', lt.get('remarks') or '']
        for i, lt in enumerate(leave_types, 1)
    ]
    pdf_buf = generate_crystal_pdf(
        title='CCS HAU LEAVE RULES & LEAVE TYPES INFORMATION',
        headers=['S.No.', 'Leave Type', 'Short Code', 'Nature', 'Applicable Gender', 'Remarks'],
        rows=rows or [['-', 'No leave types defined', '-', '-', '-', '-']],
        landscape_mode=False,
        page_size='A4',
        col_width_ratios=[0.08, 0.28, 0.12, 0.18, 0.14, 0.20],
    )
    resp = make_response(pdf_buf.getvalue())
    resp.headers['Content-Type'] = 'application/pdf'
    resp.headers['Content-Disposition'] = 'inline; filename="CCS_HAU_Leave_Information.pdf"'
    return resp


@leave_bp.route('/order/<int:req_id>')
def leave_order(req_id):
    """Crystal Reports PDF: Official CCS HAU Leave Application / Sanction Order."""
    from app.security import is_portal_admin
    details = LeaveModel.get_request_details(req_id)
    if not details or not details.get('master'):
        flash("Leave record not found.", "warning")
        return redirect(url_for('leave.leave_request'))
    mst = details['master']
    emp_id = session.get('emp_id')
    user_id = session.get('user_id')
    allowed = (
        is_portal_admin()
        or str(mst.get('fk_reqempid')) == str(emp_id)
        or str(mst.get('fk_requesterid')) == str(user_id)
        or str(mst.get('fk_reportingto')) == str(emp_id)
        or str(mst.get('recommendEmpCode')) == str(emp_id)
        or str(mst.get('recommendEmpCode2')) == str(emp_id)
        or str(mst.get('recommendEmpCode3')) == str(emp_id)
    )
    if not allowed:
        flash("You are not authorized to view this leave order.", "danger")
        return redirect(url_for('leave.leave_request'))

    def _fmt_d(v):
        if not v:
            return '-'
        if hasattr(v, 'strftime'):
            return v.strftime('%d/%m/%Y')
        return str(v)[:10]

    status_map = {'A': 'Approved / Sanctioned', 'R': 'Rejected', 'S': 'Pending / Submitted', 'C': 'Cancelled'}
    status_lbl = status_map.get(str(mst.get('leavestatus') or '').upper(), str(mst.get('leavestatus') or 'Pending'))
    summary_rows = [
        ['1', 'Employee Name & Code', f"{mst.get('RequesterName') or '-'} ({mst.get('RequesterCode') or '-'})"],
        ['2', 'Designation & Department', f"{mst.get('RequesterDesg') or '-'} / {mst.get('RequesterDept') or '-'}"],
        ['3', 'Leave Type', mst.get('LeaveTypeName') or '-'],
        ['4', 'Leave Period', f"{_fmt_d(mst.get('fromdate'))} to {_fmt_d(mst.get('todate'))} ({float(mst.get('totalleavedays') or 0):.2f} Day(s))"],
        ['5', 'Station Leave Period', f"{_fmt_d(mst.get('Stationfromdate'))} to {_fmt_d(mst.get('Stationtodate'))}" if mst.get('Stationfromdate') else 'N/A'],
        ['6', 'Reporting / Sanctioning Officer', f"{mst.get('ReportingName') or '-'} ({mst.get('ReportingDesg') or ''})"],
        ['7', 'Contact Number', mst.get('contactno') or '-'],
        ['8', 'Reason for Leave', mst.get('reasonforleave') or '-'],
        ['9', 'Address During Leave', mst.get('addInstitution') or '-'],
        ['10', 'Application Status', status_lbl],
    ]
    for idx, fup in enumerate(details.get('followups') or [], 1):
        summary_rows.append([
            str(10 + idx),
            f"Approval Action #{idx}",
            f"{fup.get('ApproverName') or '-'} | {fup.get('StatusName') or fup.get('status') or '-'} | {_fmt_d(fup.get('responsedate'))} | {fup.get('appcomments') or ''}",
        ])
    pdf_buf = generate_crystal_pdf(
        title='LEAVE APPLICATION / SANCTION ORDER',
        subtitle=f"Request ID : {req_id}   |   Request Date : {_fmt_d(mst.get('reqdate'))}",
        headers=['S.No.', 'Particulars', 'Details'],
        rows=summary_rows,
        landscape_mode=False,
        page_size='A4',
        col_width_ratios=[0.08, 0.34, 0.58],
        signature_labels=['Signature of Applicant', 'Recommended By', 'Sanctioning Authority'],
    )
    fname = safe_filename(f"Leave_Order_{req_id}.pdf", default="Leave_Order.pdf", ext=".pdf")
    disp = 'attachment' if request.args.get('download') == '1' else 'inline'
    resp = make_response(pdf_buf.getvalue())
    resp.headers['Content-Type'] = 'application/pdf'
    resp.headers['Content-Disposition'] = f'{disp}; filename="{fname}"'
    return resp


@leave_bp.route('/api/balance/<leave_id>')
def api_get_balance(leave_id):
    from app.security import is_portal_admin
    req_emp = request.args.get('emp_id')
    own_emp = session.get('emp_id')
    if req_emp and str(req_emp) != str(own_emp):
        if not (is_portal_admin() or _has_any_permission(session.get('user_id'), session.get('selected_loc'), ['Leave Transaction', 'Leave Encashment', 'Leave Approval'])):
            req_emp = own_emp
    emp_id = req_emp or own_emp
    balances = LeaveModel.get_leave_balance(emp_id)
    bal = next((b for b in balances if str(b['pk_leaveid']) == str(leave_id)), None)
    if not bal and emp_id:
        row = DB.fetch_one(
            """
            SELECT ISNULL(currentyearleaves,0) + ISNULL(totalleavesearned,0) - ISNULL(leaveavailed,0) AS balance
            FROM SAL_EmployeeLeave_Details WHERE fk_empid = ? AND fk_leaveid = ?
            """,
            [emp_id, leave_id],
        )
        if row:
            bal = {'pk_leaveid': leave_id, 'balance': float(row['balance'] or 0)}
    return jsonify(bal or {'balance': 0})


@leave_bp.route('/api/encashment/profile/<emp_id>')
@permission_required('Leave Encashment')
def api_encashment_profile(emp_id):
    leave_id = request.args.get('leave_id', '2')
    prof = LeaveEncashmentModel.get_emp_encashment_profile(emp_id, leave_id)
    if not prof:
        return jsonify({'error': 'Employee not found'}), 404
    return jsonify(clean_json_data(prof))


@leave_bp.route('/api/encashment/calc')
@permission_required('Leave Encashment')
def api_encashment_calc():
    emp_id = request.args.get('emp_id')
    leave_id = request.args.get('leave_id', '2')
    days = request.args.get('days', '0')
    tax_pct = request.args.get('tax_pct', '0')
    if not emp_id:
        return jsonify({'error': 'Please select an employee first.'}), 400
    res = LeaveEncashmentModel.calculate_encashment(emp_id, leave_id, days, tax_pct)
    return jsonify(res)


@leave_bp.route('/api/leave_type/<lt_id>')
@permission_required('Leave Type Master')
def api_leave_type_master_details(lt_id):
    master = LeaveTypeModel.get_leave_type_by_id(lt_id)
    details = LeaveTypeModel.get_leave_type_details(lt_id)
    return jsonify(clean_json_data({'master': master, 'details': details}))


@leave_bp.route('/api/leave_type/detail/<did>')
@permission_required('Leave Type Master')
def api_leave_type_single_detail(did):
    detail = DB.fetch_one("SELECT * FROM SAL_Leavetype_Details WHERE pk_id = ?", [did])
    return jsonify(clean_json_data(detail))


@leave_bp.route('/api/weekly_off/<woff_id>')
@permission_required('Weekly Off Master')
def api_weekly_off_details(woff_id):
    master = WeeklyOffModel.get_by_id(woff_id)
    employees = WeeklyOffModel.get_employees(woff_id)
    return jsonify(clean_json_data({'master': master, 'employees': employees}))


# ==============================================================================
# LEAVE DASHBOARD
# ==============================================================================

@leave_bp.route('/dashboard')
def leave_dashboard():
    emp_id = session.get('emp_id')
    user_id = session.get('user_id')
    stats = LeaveModel.get_dashboard_stats(emp_id, user_id)
    balances = LeaveModel.get_leave_balance(emp_id) if emp_id else []
    return render_template('leave/leave_dashboard.html', stats=stats, balances=balances)


# ==============================================================================
# 5 LEAVE MASTERS
# ==============================================================================

@leave_bp.route('/common_holiday_master', methods=['GET', 'POST'])
@permission_required('Common Holidays Master')
def common_holiday_master():
    if request.method == 'POST':
        action = (request.form.get('action') or 'SAVE').upper().strip()
        if action == 'DELETE':
            try:
                h_id = request.form.get('id')
                used = DB.fetch_scalar(
                    "SELECT COUNT(*) FROM SAL_LocationWiseHolidays_Trn WHERE fk_commonholidayid = ?", [h_id]
                )
                if used > 0:
                    flash("Cannot delete: This holiday is assigned to one or more locations.", "warning")
                else:
                    DB.execute("DELETE FROM SAL_CommonHolidays_Mst WHERE pk_commonholidayid = ?", [h_id])
                    flash("Holiday deleted successfully.", "success")
            except Exception as e:
                current_app.logger.exception("Leave module error"); flash("Unable to complete the requested leave operation. Please verify your inputs and try again.", "danger")
            return redirect(url_for('leave.common_holiday_master'))

        data = {
            'id': request.form.get('id'),
            'type_id': request.form.get('type_id'),
            'name': request.form.get('name'),
            'order': request.form.get('order'),
            'remarks': request.form.get('remarks'),
        }
        try:
            if HolidayModel.save_common_holiday(data, session['user_id']):
                flash("Holiday saved successfully.", "success")
        except Exception as e:
            current_app.logger.exception("Leave module error"); flash("Unable to complete the requested leave operation. Please verify your inputs and try again.", "danger")
        return redirect(url_for('leave.common_holiday_master'))

    from app.utils import get_pagination

    page = request.args.get('page', 1, type=int)
    pagination, sql_limit = get_pagination(
        "SAL_CommonHolidays_Mst", page, per_page=10, order_by="ORDER BY displayorder ASC"
    )
    query = f"""
        SELECT C.*, HT.holidaytype
        FROM SAL_CommonHolidays_Mst C
        LEFT JOIN SAL_HolidayType_Mst HT ON C.fk_holidaytypeid = HT.pk_holidaytypeid
        {sql_limit}
    """
    holidays = DB.fetch_all(query)
    types = HolidayModel.get_holiday_types()
    return render_template(
        'leave/master_common_holiday.html',
        holidays=holidays,
        types=types,
        pagination=pagination,
    )


@leave_bp.route('/holiday_location_master', methods=['GET', 'POST'])
@permission_required('Holiday Location Master')
def holiday_location_master():
    if request.method == 'POST':
        action = (request.form.get('action') or 'SAVE').upper().strip()
        if action == 'DELETE':
            try:
                loc_id = request.form.get('id')
                used = DB.fetch_scalar(
                    "SELECT COUNT(*) FROM SAL_LocationWiseHolidays_Mst WHERE fk_holidaylocid = ?", [loc_id]
                )
                if used > 0:
                    flash("Cannot delete: This location has holidays assigned to it.", "warning")
                else:
                    DB.execute("DELETE FROM SAL_HolidayLocation_Mst WHERE pk_holidaylocid = ?", [loc_id])
                    flash("Holiday location deleted successfully.", "success")
            except Exception as e:
                current_app.logger.exception("Leave module error"); flash("Unable to complete the requested leave operation. Please verify your inputs and try again.", "danger")
            return redirect(url_for('leave.holiday_location_master'))

        data = {
            'id': request.form.get('id'),
            'name': request.form.get('name'),
            'order': request.form.get('order'),
            'remarks': request.form.get('remarks'),
        }
        try:
            if HolidayModel.save_holiday_location(data, session['user_id']):
                flash("Holiday location saved successfully.", "success")
        except Exception as e:
            current_app.logger.exception("Leave module error"); flash("Unable to complete the requested leave operation. Please verify your inputs and try again.", "danger")
        return redirect(url_for('leave.holiday_location_master'))

    from app.utils import get_pagination

    page = request.args.get('page', 1, type=int)
    pagination, sql_limit = get_pagination(
        "SAL_HolidayLocation_Mst", page, per_page=10, order_by="ORDER BY displayorder ASC"
    )
    locations = DB.fetch_all(f"SELECT * FROM SAL_HolidayLocation_Mst {sql_limit}")
    return render_template(
        'leave/master_holiday_location.html',
        locations=locations,
        pagination=pagination,
    )


@leave_bp.route('/loc_wise_holiday_master', methods=['GET', 'POST'])
@permission_required('Location Wise Holidays Master')
def loc_wise_holiday_master():
    user_id = session['user_id']
    if request.method == 'POST':
        action = (request.form.get('action') or 'SAVE').upper().strip()
        dt_id = _date_id()
        try:
            if action == 'SAVE':
                pk_id = (request.form.get('pk_id') or '').strip()
                hloc_id = request.form.get('holiday_loc_id')
                year_id = request.form.get('year_id')
                loc_id = 'VC-52' if str(hloc_id) == '1' else 'VC-1'
                remarks = request.form.get('remarks') or ''

                if pk_id:
                    DB.execute(
                        """
                        UPDATE SAL_LocationWiseHolidays_Mst
                        SET remarks=?, fk_updUserID=?, fk_updDateID=?
                        WHERE pk_locholidayid=?
                        """,
                        [remarks, user_id, dt_id, pk_id],
                    )
                    loc_holiday_id = pk_id
                else:
                    loc_holiday_id = DB.fetch_scalar(
                        """
                        INSERT INTO SAL_LocationWiseHolidays_Mst
                        (fk_holidaylocid, fk_yearid, fk_locid, remarks,
                         fk_insUserID, fk_insDateID, fk_updUserID, fk_updDateID)
                        OUTPUT INSERTED.pk_locholidayid
                        VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                        """,
                        [hloc_id, year_id, loc_id, remarks, user_id, dt_id, user_id, dt_id],
                    )

                h_ids = request.form.getlist('h_ids[]')
                f_dates = request.form.getlist('f_dates[]')
                t_dates = request.form.getlist('t_dates[]')
                h_remarks = request.form.getlist('h_remarks[]')

                for i, hid in enumerate(h_ids):
                    f_date = safe_date_iso(f_dates[i]) if i < len(f_dates) and f_dates[i] else None
                    t_date = safe_date_iso(t_dates[i]) if i < len(t_dates) and t_dates[i] else None
                    h_rem = h_remarks[i] if i < len(h_remarks) and h_remarks[i] else None
                    if f_date:
                        exists = DB.fetch_one(
                            "SELECT pk_locholidaytrnid FROM SAL_LocationWiseHolidays_Trn WHERE fk_locholidayid=? AND fk_commonholidayid=?",
                            [loc_holiday_id, hid],
                        )
                        if exists:
                            DB.execute(
                                """
                                UPDATE SAL_LocationWiseHolidays_Trn
                                SET holidaydate=?, todate=?, remarks=?, fk_updUserID=?, fk_updDateID=?
                                WHERE pk_locholidaytrnid=?
                                """,
                                [f_date, t_date, h_rem, user_id, dt_id, exists['pk_locholidaytrnid']],
                            )
                        else:
                            DB.execute(
                                """
                                INSERT INTO SAL_LocationWiseHolidays_Trn
                                (fk_locholidayid, fk_commonholidayid, holidaydate, todate, remarks, fk_updUserID, fk_updDateID)
                                VALUES (?, ?, ?, ?, ?, ?, ?)
                                """,
                                [loc_holiday_id, hid, f_date, t_date, h_rem, user_id, dt_id],
                            )
                    else:
                        DB.execute(
                            "DELETE FROM SAL_LocationWiseHolidays_Trn WHERE fk_locholidayid=? AND fk_commonholidayid=?",
                            [loc_holiday_id, hid],
                        )

                flash("Location-wise holiday details saved successfully.", "success")
            elif action == 'DELETE':
                h_id = request.form.get('id')
                DB.execute("DELETE FROM SAL_LocationWiseHolidays_Trn WHERE fk_locholidayid = ?", [h_id])
                DB.execute("DELETE FROM SAL_LocationWiseHolidays_Mst WHERE pk_locholidayid = ?", [h_id])
                flash("Location-wise holiday mapping deleted.", "success")
        except Exception as e:
            current_app.logger.exception("Leave module error"); flash("Unable to complete the requested leave operation. Please verify your inputs and try again.", "danger")
        return redirect(url_for('leave.loc_wise_holiday_master'))

    hloc_id = request.args.get('hloc_id')
    lyear = request.args.get('lyear')
    if hloc_id and not str(hloc_id).isdigit():
        hloc_id = None
    if lyear and not str(lyear).isdigit():
        lyear = None

    where = ""
    params = []
    if hloc_id:
        where += " AND M.fk_holidaylocid = ?"
        params.append(hloc_id)
    if lyear:
        where += " AND M.fk_yearid = ?"
        params.append(lyear)

    page = request.args.get('page', 1, type=int)
    per_page = 10
    total = DB.fetch_scalar(f"SELECT COUNT(*) FROM SAL_LocationWiseHolidays_Mst M WHERE 1=1 {where}", params)
    pagination = _make_pagination(page, total, per_page)
    offset = (page - 1) * per_page

    query = f"""
        SELECT M.*, H.holidayloc, L.locname, CAST(Y.Lyear as varchar) as year_name
        FROM SAL_LocationWiseHolidays_Mst M
        INNER JOIN SAL_HolidayLocation_Mst H ON M.fk_holidaylocid = H.pk_holidaylocid
        LEFT JOIN Location_Mst L ON M.fk_locid = L.pk_locid
        LEFT JOIN SAL_Financial_Year Y ON M.fk_yearid = Y.Lyear
        WHERE 1=1 {where}
        ORDER BY M.fk_yearid DESC, H.holidayloc ASC
        OFFSET {offset} ROWS FETCH NEXT {per_page} ROWS ONLY
    """
    holidays = DB.fetch_all(query, params)
    locations = DB.fetch_all("SELECT pk_locid as id, locname as name FROM Location_Mst ORDER BY locname")
    holiday_locations = HolidayModel.get_holiday_locations()
    years = NavModel.get_years()

    return render_template(
        'leave/master_loc_wise_holiday.html',
        holidays=holidays,
        locations=locations,
        holiday_locations=holiday_locations,
        years=years,
        pagination=pagination,
    )


@leave_bp.route('/weekly_off_master', methods=['GET', 'POST'])
@permission_required('Weekly Off Master')
def weekly_off_master():
    user_id = session['user_id']
    if request.method == 'POST':
        action = (request.form.get('action') or 'SAVE').upper().strip()
        if action == 'DELETE':
            try:
                woff_id = request.form.get('id')
                WeeklyOffModel.delete(woff_id)
                flash("Weekly off mapping deleted successfully.", "success")
            except Exception as e:
                current_app.logger.exception("Leave module error"); flash("Unable to complete the requested leave operation. Please verify your inputs and try again.", "danger")
            return redirect(url_for('leave.weekly_off_master'))

        try:
            days_data = {}
            for day in ['sun', 'mon', 'tue', 'wed', 'thur', 'fri', 'sat']:
                weeks = [request.form.get(f'{day}_w{w}', '0') for w in range(1, 6)]
                days_data[day] = ",".join(weeks)

            data = {
                'pk_id': request.form.get('pk_id'),
                'hloc_id': request.form.get('hloc_id'),
                'description': request.form.get('description'),
                'remarks': request.form.get('remarks'),
                'emp_ids': request.form.getlist('emp_ids[]'),
                **days_data,
            }
            WeeklyOffModel.save(data, user_id)
            flash("Weekly off details saved successfully.", "success")
        except Exception as e:
            current_app.logger.exception("Leave module error"); flash("Unable to complete the requested leave operation. Please verify your inputs and try again.", "danger")
        return redirect(url_for('leave.weekly_off_master'))

    page = request.args.get('page', 1, type=int)
    weekly_offs, total = WeeklyOffModel.get_all(page=page, per_page=10)
    pagination = _make_pagination(page, total, 10)
    holiday_locations = HolidayModel.get_holiday_locations()
    all_lookups = LeaveAssignmentModel.get_all_filter_lookups(empty_children_without_ddo=True)
    return render_template(
        'leave/master_weekly_off.html',
        locations=all_lookups['locations'],
        holiday_locations=holiday_locations,
        weekly_offs=weekly_offs,
        pagination=pagination,
        lookups=all_lookups,
    )


@leave_bp.route('/leave_type_master', methods=['GET', 'POST'])
@leave_bp.route('/type_master', methods=['GET', 'POST'])
@permission_required('Leave Type Master')
def leave_type_master():
    user_id = session['user_id']
    if request.method == 'POST':
        action = (request.form.get('action') or 'SAVE_MASTER').upper().strip()
        try:
            if action == 'SAVE_MASTER':
                data = {
                    'id': request.form.get('pk_leaveid'),
                    'leavetype': request.form.get('leavetype'),
                    'shortdesc': request.form.get('shortdesc'),
                    'fixed_id': request.form.get('fixed_id'),
                    'nature_code': request.form.get('nature_code'),
                    'gender': request.form.get('gender'),
                    'remarks': request.form.get('remarks'),
                }
                lt_id = LeaveTypeModel.save_leave_type(data, user_id)
                flash("Leave Type master saved successfully.", "success")
                return redirect(url_for('leave.leave_type_master', edit_id=lt_id))

            elif action == 'SAVE_DETAIL':
                data = {
                    'pk_id': request.form.get('pk_detail_id'),
                    'leave_id': request.form.get('pk_leaveid'),
                    'nature_id': request.form.get('nature_id'),
                    'category': request.form.get('category'),
                    'eligibility': request.form.get('eligibility', 0),
                    'limit_per_instance': request.form.get('limit_per_instance', 0),
                    'max_balance': request.form.get('max_balance', 0),
                    'max_per_year': request.form.get('max_per_year', 0),
                    'hpl': 1 if request.form.get('hpl') else 0,
                    'cf': 1 if request.form.get('cf') else 0,
                    'cf_limit': request.form.get('cf_limit', 0),
                    'cashable': 1 if request.form.get('cashable') else 0,
                    'encashment_after': request.form.get('encashment_after', 0),
                    'off_covered': 1 if request.form.get('off_covered') else 0,
                    'formula_id': request.form.get('formula_id'),
                    'amount': request.form.get('amount', 0),
                    'min_limit': request.form.get('min_limit', 0),
                    'days_before': request.form.get('days_before', 0),
                    'fixed_times': 0,
                    'total_times': 0,
                }
                LeaveTypeModel.save_leave_type_detail(data, user_id)
                flash("Leave Type detail saved successfully.", "success")
                return redirect(url_for('leave.leave_type_master', edit_id=data['leave_id']))

            elif action == 'DELETE_MASTER':
                lt_id = request.form.get('id')
                LeaveTypeModel.delete_leave_type(lt_id)
                flash("Leave Type and its details deleted.", "success")
                return redirect(url_for('leave.leave_type_master'))

            elif action == 'DELETE_DETAIL':
                did = request.form.get('did')
                lt_id = request.form.get('lt_id')
                LeaveTypeModel.delete_leave_type_detail(did)
                flash("Leave Type configuration detail deleted.", "success")
                return redirect(url_for('leave.leave_type_master', edit_id=lt_id))
        except Exception as e:
            current_app.logger.exception("Leave module error"); flash("Unable to complete the requested leave operation. Please verify your inputs and try again.", "danger")
            return redirect(url_for('leave.leave_type_master'))

    page = request.args.get('page', 1, type=int)
    leave_types, total = LeaveTypeModel.get_all_leave_types(page=page, per_page=10)
    pagination = _make_pagination(page, total, 10)
    lookups = LeaveTypeModel.get_lookups()

    edit_id = request.args.get('edit_id')
    master = None
    details = []
    if edit_id:
        master = LeaveTypeModel.get_leave_type_by_id(edit_id)
        details = LeaveTypeModel.get_leave_type_details(edit_id)

    return render_template(
        'leave/master_leave_type.html',
        leave_types=leave_types,
        lookups=lookups,
        master=master,
        details=details,
        pagination=pagination,
    )


# ==============================================================================
# 18 LEAVE TRANSACTIONS
# ==============================================================================

@leave_bp.route('/leave_request', methods=['GET', 'POST'])
def leave_request():
    emp_id = resolve_portal_emp_id()
    if not emp_id:
        flash("No employee profile is linked to this login account.", "warning")
        return redirect(url_for('main.index'))

    if request.method == 'POST':
        action = (request.form.get('action') or 'SUBMIT').upper().strip()
        req_id = request.form.get('req_id')

        if action == 'DELETE':
            try:
                if req_id and LeaveModel.cancel_leave_request(req_id, session['user_id']):
                    flash("Leave request cancelled.", "success")
                else:
                    flash("Unable to cancel this leave request (only pending requests can be cancelled).", "danger")
            except Exception as e:
                current_app.logger.exception("Leave module error"); flash("Unable to complete the requested leave operation. Please verify your inputs and try again.", "danger")
            return redirect(url_for('leave.leave_request'))

        sh = request.form.get('s_hour')
        sm = request.form.get('s_min')
        sa = request.form.get('s_ampm')
        is_short = request.form.get('is_short') == 'on'
        if is_short:
            if sh in (None, '', '00', '0', '-Hour-') or sm in (None, '', '-Minutes-') or sa in (None, ''):
                flash("Please select Start Time for Short Leave.", "danger")
                return redirect(url_for('leave.leave_request', edit_id=req_id) if req_id else url_for('leave.leave_request'))
            req_time = f"{sh}:{sm} {sa}"
        else:
            req_time = None

        def compose_time(prefix):
            hh = request.form.get(f'{prefix}_hour')
            mm = request.form.get(f'{prefix}_min')
            ap = request.form.get(f'{prefix}_ampm')
            if hh in (None, '', '0', '00', '-Hour-') or mm in (None, '', '-Minutes-') or ap in (None, ''):
                return None
            return f"{hh}:{mm} {ap}"

        half_day_dates = [d.strip() for d in request.form.getlist('half_day_dates') if d.strip()]
        is_commuted = request.form.get('is_commuted') == 'on'
        loc_val = request.form.get('loc_id') or session.get('selected_loc')
        # Recompute leave days server-side (OWASP A04/A08 integrity)
        calc_leave_days, calc_total_days, _ = LeaveModel.calculate_breakup(
            request.form.get('from_date'),
            request.form.get('to_date'),
            loc_id=loc_val,
            emp_id=emp_id,
            leave_id=request.form.get('leave_id'),
            is_short=is_short,
            is_commuted=is_commuted,
            half_day_dates=half_day_dates,
        )

        data = {
            'emp_id': emp_id,
            'leave_id': request.form.get('leave_id'),
            'from_date': request.form.get('from_date'),
            'to_date': request.form.get('to_date'),
            'total_days': calc_total_days,
            'leave_days': calc_leave_days,
            'reason': request.form.get('reason'),
            'contact': request.form.get('contact'),
            'reporting_to': request.form.get('reporting_to'),
            'loc_id': loc_val,
            'rec1': request.form.get('rec1') or None,
            'rec2': request.form.get('rec2') or None,
            'rec3': request.form.get('rec3') or None,
            'station_from': request.form.get('station_from') or None,
            'station_to': request.form.get('station_to') or None,
            'is_medical': request.form.get('is_medical') == 'on',
            'is_study': request.form.get('is_study') == 'on',
            'is_commuted': is_commuted,
            'add_inst': request.form.get('add_inst'),
            'is_short': is_short,
            'req_time': req_time,
            'station_start_time': compose_time('station_start'),
            'station_end_time': compose_time('station_end'),
            'half_day_dates': half_day_dates,
        }
        try:
            leave_days_val = float(data.get('leave_days') or 0)
            if leave_days_val <= 0:
                flash("Please click CALCULATE before submitting.", "danger")
                return redirect(url_for('leave.leave_request', edit_id=req_id) if req_id else url_for('leave.leave_request'))

            if req_id:
                if LeaveModel.update_leave_request(req_id, data, session['user_id']):
                    flash("Leave request updated successfully.", "success")
                else:
                    flash("Unable to update this leave request (only pending requests can be updated).", "danger")
            else:
                if LeaveModel.save_leave_request(data, session['user_id']):
                    flash("Leave request submitted successfully.", "success")
        except Exception as e:
            current_app.logger.exception("Leave module error"); flash("Unable to complete the requested leave operation. Please verify your inputs and try again.", "danger")
        return redirect(url_for('leave.leave_request'))

    emp_details = LeaveModel.get_employee_full_details(emp_id)
    leave_summary = LeaveModel.get_leave_summary(emp_id)
    leave_types = LeaveModel.get_leave_types(emp_id=emp_id)
    approvers = LeaveConfigModel.get_approvers()
    reporting_to = LeaveModel.get_reporting_officer(emp_id)

    edit_id = request.args.get('edit_id')
    edit_req = LeaveModel.get_leave_request_for_edit(edit_id, session['user_id']) if edit_id else None

    page = request.args.get('page', 1, type=int)
    requests_list, total_requests = LeaveModel.get_user_leaves(session['user_id'], page=page, per_page=10, emp_id=emp_id)
    recommended = LeaveModel.get_recommended_for(emp_id)
    pagination = _make_pagination(page, total_requests, 10)

    all_lkp = LeaveAssignmentModel.get_all_filter_lookups()
    search_lookups = {
        'ddos': all_lkp['ddos'],
        'depts': all_lkp['departments'],
        'desgs': all_lkp['designations'],
        'locs': all_lkp['locations'],
        'natures': all_lkp['natures'],
    }
    return render_template(
        'leave/leave_request.html',
        emp=emp_details,
        summary=leave_summary,
        leave_types=leave_types,
        approvers=approvers,
        requests=requests_list,
        recommended=recommended,
        ro=reporting_to,
        pagination=pagination,
        lookups=search_lookups,
        edit_req=edit_req,
    )


@leave_bp.route('/approvals', methods=['GET', 'POST'])
@permission_required('Leave Approval')
def approvals():
    user_id = session['user_id']
    emp_id = session.get('emp_id')
    loc_id = session.get('selected_loc')
    perm = NavModel.check_permission(user_id, loc_id, 'Leave Approval')

    if request.method == 'POST':
        action = (request.form.get('action') or '').upper().strip()
        req_id = (request.form.get('req_id') or '').strip()
        comments = request.form.get('comments', '')
        rec1 = (request.form.get('recommend_id') or '').strip() or None
        rec2 = (request.form.get('recommend_id2') or '').strip() or None
        rec3 = (request.form.get('recommend_id3') or '').strip() or None
        try:
            if not req_id:
                flash("No leave request selected to submit.", "warning")
            elif action not in ('A', 'R', 'M'):
                flash("Please select a valid action (Approve, Reject, or Recommend).", "warning")
            else:
                if any((rec1, rec2, rec3)):
                    DB.execute(
                        "UPDATE SAL_Leave_Request_Mst SET recommendEmpCode = COALESCE(?, recommendEmpCode), "
                        "recommendEmpCode2 = COALESCE(?, recommendEmpCode2), "
                        "recommendEmpCode3 = COALESCE(?, recommendEmpCode3) WHERE pk_leavereqid = ?",
                        [rec1, rec2, rec3, req_id],
                    )
                _ok, _cat, _msg = LeaveModel.take_action(req_id, action, user_id, emp_id, comments)
                flash(_msg, _cat)
        except Exception as e:
            current_app.logger.exception("Leave module error"); flash("Unable to complete the requested leave operation. Please verify your inputs and try again.", "danger")
        return redirect(url_for('leave.approvals'))

    search_name = (request.args.get('search_name') or '').strip()
    search_date = (request.args.get('search_date') or '').strip()

    selected_req = None
    selected_balances = []
    req_id = request.args.get('req_id')
    if req_id:
        selected_req = LeaveModel.get_request_details(req_id)
        if selected_req and selected_req.get('master'):
            selected_balances = LeaveModel.get_leave_balance(selected_req['master'].get('fk_reqempid'))

    page_p = request.args.get('page_p', 1, type=int)
    page_h = request.args.get('page_h', 1, type=int)
    page_r = request.args.get('page_r', 1, type=int)
    page_l = request.args.get('page_l', 1, type=int)
    page_u = request.args.get('page_u', 1, type=int)
    per_page = 10

    def _load_leave_appr_grids():
        tp = LeaveModel.get_pending_approvals_count(emp_id, search_name=search_name, search_date=search_date)
        p_rows = LeaveModel.get_pending_approvals(emp_id, page=page_p, per_page=per_page, search_name=search_name, search_date=search_date)
        h_rows, th = LeaveModel.get_approved_recent(emp_id, page=page_h, per_page=per_page, search_name=search_name, search_date=search_date)
        r_rows, tr = LeaveModel.get_rejected_requests(emp_id, page=page_r, per_page=per_page, search_name=search_name, search_date=search_date)
        l_rows, tl = LeaveModel.get_lower_level_stats(emp_id, page=page_l, per_page=per_page)
        u_rows, tu = LeaveModel.get_upper_level_stats(emp_id, page=page_u, per_page=per_page)
        return (tp, p_rows, h_rows, th, r_rows, tr, l_rows, tl, u_rows, tu)

    if not search_name and not search_date:
        from app.cache import data_cache, cached_call
        total_p, pending, history, total_h, rejected, total_r, lower_level, total_l, upper_level, total_u = cached_call(
            data_cache,
            ('leave_appr_grids_v1', str(emp_id or ''), page_p, page_h, page_r, page_l, page_u),
            45.0,
            _load_leave_appr_grids,
        )
    else:
        total_p, pending, history, total_h, rejected, total_r, lower_level, total_l, upper_level, total_u = _load_leave_appr_grids()
    lower_approved = [x for x in lower_level if x.get('Status') == 'Approved']
    lower_rejected = [x for x in lower_level if x.get('Status') != 'Approved']
    upper_approved = [x for x in upper_level if x.get('Status') == 'Approved']
    upper_rejected = [x for x in upper_level if x.get('Status') != 'Approved']

    return render_template(
        'leave/leave_approvals.html',
        pending=pending,
        history=history,
        rejected=rejected,
        lower_level=lower_level,
        upper_level=upper_level,
        lower_approved=lower_approved,
        lower_rejected=lower_rejected,
        upper_approved=upper_approved,
        upper_rejected=upper_rejected,
        pagination_p=_make_pagination(page_p, total_p, per_page),
        pagination_h=_make_pagination(page_h, total_h, per_page),
        pagination_r=_make_pagination(page_r, total_r, per_page),
        pagination_l=_make_pagination(page_l, total_l, per_page),
        pagination_u=_make_pagination(page_u, total_u, per_page),
        perm=perm,
        selected_req=selected_req,
        selected_balances=selected_balances,
        search_name=search_name,
        search_date=search_date,
    )


@leave_bp.route('/adjustment', methods=['GET', 'POST'])
@permission_required('Leave Adjustment Request')
def leave_adjustment():
    return _render_leave_adjustment_extend(redirect_endpoint='leave.leave_adjustment')


@leave_bp.route('/adj_approvals', methods=['GET', 'POST'])
@permission_required('Leave Adjustment Approval')
def adj_approvals():
    user_id = session['user_id']
    emp_id = session.get('emp_id')
    loc_id = session.get('selected_loc')
    perm = NavModel.check_permission(user_id, loc_id, 'Leave Adjustment Approval')

    if request.method == 'POST':
        action = (request.form.get('action') or '').upper().strip()
        adj_id = (request.form.get('adj_id') or '').strip()
        comments = request.form.get('comments', '')
        status = 'A' if action in ('A', 'APPROVE') else 'R'
        try:
            _ok, _cat, _msg = LeaveModel.take_adj_action(adj_id, status, user_id, emp_id, comments)
            flash(_msg, _cat)
        except Exception as e:
            current_app.logger.exception("Leave module error"); flash("Unable to complete the requested leave operation. Please verify your inputs and try again.", "danger")
        return redirect(url_for('leave.adj_approvals'))

    adj_id = request.args.get('adj_id')
    pending = LeaveModel.get_pending_adj_approvals(emp_id)
    selected_adj = next((item for item in pending if str(item.get('adj_id')) == str(adj_id)), None) if adj_id else None
    balances = LeaveModel.get_leave_balance(selected_adj.get('requester_empid')) if selected_adj else []
    daywise = LeaveModel.get_leave_daywise_details_by_taken_id(selected_adj.get('fk_leavetakenid')) if selected_adj else []

    page = request.args.get('page', 1, type=int)
    history, total_history = LeaveModel.get_adj_approval_history(emp_id, page=page)

    return render_template(
        'leave/leave_adj_approvals.html',
        pending=pending,
        history=history,
        perm=perm,
        selected_adj=selected_adj,
        balances=balances,
        daywise=daywise,
        pagination=_make_pagination(page, total_history, 10),
    )


def _render_leave_adjustment_extend(redirect_endpoint='leave.leave_extend_request'):
    user_id = session['user_id']
    emp_id = session.get('emp_id')
    loc_id = session.get('selected_loc')

    if request.method == 'POST':
        action = (request.form.get('action') or 'SUBMIT').upper().strip()
        try:
            if action == 'DELETE':
                adj_id = request.form.get('adj_id')
                LeaveModel.delete_adj_request(adj_id, emp_id)
                flash("Pending adjustment/extend request deleted.", "success")
                return redirect(url_for(redirect_endpoint))

            purpose = (request.form.get('purpose') or 'Leave Extend').strip()
            taken_id = request.form.get('taken_id')
            taken = LeaveModel.get_leave_taken_details(taken_id) if taken_id else None

            if purpose == 'Leave Reduce':
                if not taken:
                    flash("Please select an approved leave request to reduce.", "warning")
                    return redirect(url_for(redirect_endpoint))
                adj_days = request.form.get('leave_days') or request.form.get('adj_days') or taken.get('totalleavedays')
                LeaveModel.create_adj_request(
                    {
                        'leave_id': taken_id,
                        'purpose': 'Leave Reduce',
                        'adj_days': adj_days,
                        'remarks': request.form.get('remarks') or request.form.get('reason') or '',
                    },
                    emp_id,
                    user_id,
                    loc_id,
                )
                flash("Leave Reduce request submitted successfully.", "success")
            else:
                from_date = request.form.get('from_date')
                to_date = request.form.get('to_date')
                leave_id = request.form.get('leave_id') or (taken['fk_leaveid'] if taken else None)
                if not (from_date and to_date and leave_id):
                    flash("Please select Leave Type, From Date, and To Date.", "warning")
                    return redirect(url_for(redirect_endpoint))

                is_commuted = request.form.get('is_commuted') == 'on'
                leave_days, total_days, _ = LeaveModel.calculate_breakup(
                    from_date, to_date, loc_id, emp_id, leave_id, is_commuted=is_commuted
                )
                if leave_days <= 0:
                    flash("Calculated leave days must be greater than 0.", "warning")
                    return redirect(url_for(redirect_endpoint))

                ro = LeaveModel.get_reporting_officer(emp_id)
                data = {
                    'emp_id': emp_id,
                    'leave_id': leave_id,
                    'from_date': from_date,
                    'to_date': to_date,
                    'total_days': total_days,
                    'leave_days': leave_days,
                    'reason': request.form.get('reason') or request.form.get('remarks') or 'Leave Extension',
                    'contact': request.form.get('contact') or (taken.get('contact') if taken else ''),
                    'reporting_to': request.form.get('reporting_to') or (ro['id'] if ro else None),
                    'loc_id': loc_id,
                    'rec1': request.form.get('rec1') or None,
                    'station_from': request.form.get('station_from') or None,
                    'station_to': request.form.get('station_to') or None,
                    'is_medical': request.form.get('is_medical') == 'on',
                    'is_study': request.form.get('is_study') == 'on',
                    'is_commuted': request.form.get('is_commuted') == 'on',
                    'add_inst': request.form.get('add_inst') or '',
                    'extend_id': taken.get('fk_leavereqid') if taken else None,
                }
                new_req_id = LeaveModel.save_leave_request(data, user_id)
                flash(f"Leave Extension request submitted successfully (ID: {new_req_id}).", "success")
        except Exception as e:
            current_app.logger.exception("Leave module error"); flash("Unable to complete the requested leave operation. Please verify your inputs and try again.", "danger")
        return redirect(url_for(redirect_endpoint))

    selected_taken_id = request.args.get('taken_id')
    selected_taken = LeaveModel.get_leave_taken_details(selected_taken_id) if selected_taken_id else None
    approved_leaves = LeaveModel.get_approved_leaves_for_adj(emp_id)
    leave_types = LeaveModel.get_leave_types(emp_id=emp_id)
    ro = LeaveModel.get_reporting_officer(emp_id)
    emp_details = LeaveModel.get_employee_full_details(emp_id)
    balances = LeaveModel.get_leave_balance(emp_id)

    page = request.args.get('page', 1, type=int)
    history, total = LeaveModel.get_adj_requests(emp_id, page=page, per_page=10)
    all_lkp = LeaveAssignmentModel.get_all_filter_lookups()
    search_lookups = {
        'ddos': all_lkp['ddos'],
        'depts': all_lkp['departments'],
        'desgs': all_lkp['designations'],
        'locs': all_lkp['locations'],
        'natures': all_lkp['natures'],
    }
    return render_template(
        'leave/leave_extend_request.html',
        leaves=approved_leaves,
        selected_taken=selected_taken,
        balances=balances,
        selected_taken_id=selected_taken_id,
        leave_types=leave_types,
        ro=ro,
        emp=emp_details,
        history=history,
        pagination=_make_pagination(page, total, 10),
        lookups=search_lookups,
    )


@leave_bp.route('/extend_request', methods=['GET', 'POST'])
@permission_required('Leave Extend Request')
def leave_extend_request():
    return _render_leave_adjustment_extend(redirect_endpoint='leave.leave_extend_request')


def _render_cancel_leaves(page_mode='cancel_req'):
    user_id = session['user_id']
    emp_id = session.get('emp_id')
    loc_id = session.get('selected_loc')

    if request.method == 'POST':
        try:
            data = {
                'leave_id': request.form.get('leave_id'),
                'remarks': request.form.get('remarks'),
            }
            if not data['leave_id']:
                flash("Please select an approved leave to cancel.", "warning")
            else:
                LeaveModel.create_cancel_request(data, emp_id, user_id, loc_id)
                flash("Cancellation request submitted successfully.", "success")
        except Exception as e:
            current_app.logger.exception("Leave module error"); flash("Unable to complete the requested leave operation. Please verify your inputs and try again.", "danger")
        return redirect(url_for(request.endpoint))

    selected_leave_id = request.args.get('leave_id')
    daywise_details = LeaveModel.get_leave_daywise_details_by_taken_id(selected_leave_id) if selected_leave_id else None
    taken_details = LeaveModel.get_leave_taken_details(selected_leave_id) if selected_leave_id else None

    page = request.args.get('page', 1, type=int)
    leaves_for_cancel = LeaveModel.get_approved_leaves_for_adj(emp_id)
    cancel_history, total_cancel = LeaveModel.get_cancel_requests(emp_id, page=page)
    balances = LeaveModel.get_leave_balance(emp_id)
    reporting_to = LeaveModel.get_reporting_officer(emp_id)
    emp_details = LeaveModel.get_employee_full_details(emp_id)

    return render_template(
        'leave/leave_cancel.html',
        page_mode=page_mode,
        emp=emp_details,
        leaves=leaves_for_cancel,
        history=cancel_history,
        balances=balances,
        reporting_to=reporting_to,
        selected_leave_id=selected_leave_id,
        taken_details=taken_details,
        daywise_details=daywise_details,
        pagination=_make_pagination(page, total_cancel, 10),
    )


@leave_bp.route('/cancel_approved', methods=['GET', 'POST'])
@permission_required('Cancel Approved Leaves')
def cancel_approved():
    user_id = session['user_id']
    emp_id = session.get('emp_id')
    if request.method == 'POST':
        req_id = (request.form.get('req_id') or '').strip()
        remarks = (request.form.get('remarks') or '').strip()
        if req_id:
            try:
                from app.security import is_portal_admin
                det = LeaveModel.get_request_details(req_id)
                mst = det.get('master') if det else None
                if not mst or (not is_portal_admin(user_id) and str(mst.get('fk_reportingto')) != str(emp_id)):
                    flash("You are not authorized to cancel this leave request.", "danger")
                    return redirect(url_for('leave.cancel_approved'))
                LeaveModel.cancel_leave_request(req_id, user_id)
                if remarks:
                    DB.execute("UPDATE SAL_Leave_Request_Mst SET reasonforleave = LEFT(ISNULL(reasonforleave,'') + ' [Cancelled: ' + ? + ']', 500) WHERE pk_leavereqid = ?", [remarks, req_id])
                flash("Approved leave cancelled successfully.", "success")
            except Exception:
                current_app.logger.exception("Error cancelling approved leave req_id=%s", req_id)
                flash("Unable to cancel the approved leave. Please verify details and try again.", "danger")
        return redirect(url_for('leave.cancel_approved'))

    req_id = request.args.get('req_id')
    selected_req = LeaveModel.get_request_details(req_id) if req_id else None
    page = request.args.get('page', 1, type=int)
    rows, total = LeaveModel.get_ro_approved_leaves_for_cancel(emp_id, page=page, per_page=10)
    return render_template(
        'leave/cancel_approved_leaves.html',
        rows=rows,
        selected_req=selected_req,
        pagination=_make_pagination(page, total, 10),
    )


@leave_bp.route('/cancel', methods=['GET', 'POST'])
@permission_required(('Cancel Approved Leaves', 'Leave Cancel Request'))
def leave_cancel():
    return _render_cancel_leaves(page_mode='cancel_req')


@leave_bp.route('/cancel_approvals', methods=['GET', 'POST'])
@permission_required(('Leave Cancel Approval', 'Leave Approval'))
def cancel_approvals():
    user_id = session['user_id']
    emp_id = session.get('emp_id')
    loc_id = session.get('selected_loc')
    perm = _has_any_permission(user_id, loc_id, ['Leave Cancel Approval', 'Leave Approval'])

    if request.method == 'POST':
        action = (request.form.get('action') or '').upper().strip()
        adj_id = (request.form.get('adj_id') or '').strip()
        comments = request.form.get('comments', '')
        status = 'A' if action in ('A', 'APPROVE') else 'R'
        try:
            _ok, _cat, _msg = LeaveModel.take_cancel_action(adj_id, status, user_id, emp_id, comments)
            flash(_msg, _cat)
        except Exception as e:
            current_app.logger.exception("Leave module error"); flash("Unable to complete the requested leave operation. Please verify your inputs and try again.", "danger")
        return redirect(url_for('leave.cancel_approvals'))

    adj_id = request.args.get('adj_id')
    pending = LeaveModel.get_pending_cancel_approvals(emp_id)
    selected_adj = next((item for item in pending if str(item.get('adj_id')) == str(adj_id)), None) if adj_id else None
    balances = None
    daywise = None
    if selected_adj:
        balances = LeaveModel.get_leave_balance(selected_adj.get('requester_empid'))
        taken_res = DB.fetch_one(
            "SELECT fk_leavetakenid FROM SAL_LeaveAdjustmentRequest_Mst WHERE pk_leaveadjreqid = ?", [adj_id]
        )
        if taken_res:
            daywise = LeaveModel.get_leave_daywise_details_by_taken_id(taken_res.get('fk_leavetakenid'))

    page = request.args.get('page', 1, type=int)
    history, total_history = LeaveModel.get_cancel_approval_history(emp_id, page=page)
    return render_template(
        'leave/leave_cancel_approvals.html',
        pending=pending,
        history=history,
        perm=perm,
        selected_adj=selected_adj,
        balances=balances,
        daywise=daywise,
        pagination=_make_pagination(page, total_history, 10),
    )


@leave_bp.route('/transaction', methods=['GET', 'POST'])
@permission_required('Leave Transaction')
def leave_transaction():
    user_id = session['user_id']
    target_emp_id = (request.form.get('emp_id') or request.args.get('emp_id') or '').strip()

    if request.method == 'POST':
        action = (request.form.get('action') or 'SAVE').upper().strip()
        try:
            if action == 'DELETE':
                taken_id = request.form.get('taken_id')
                LeaveModel.delete_leave_transaction(taken_id)
                flash("Leave transaction deleted successfully.", "success")
            else:
                trn_loc = request.form.get('loc_id') or session.get('selected_loc')
                is_commuted = request.form.get('is_commuted') == 'on'
                calc_days, _, _ = LeaveModel.calculate_breakup(
                    request.form.get('from_date'),
                    request.form.get('to_date'),
                    loc_id=trn_loc,
                    emp_id=target_emp_id,
                    leave_id=request.form.get('leave_id'),
                    is_commuted=is_commuted,
                )
                data = {
                    'taken_id': request.form.get('taken_id'),
                    'emp_id': target_emp_id,
                    'leave_id': request.form.get('leave_id'),
                    'from_date': request.form.get('from_date'),
                    'to_date': request.form.get('to_date'),
                    'leave_days': calc_days if calc_days > 0 else request.form.get('leave_days'),
                    'contact': request.form.get('contact'),
                    'remarks': request.form.get('remarks'),
                    'is_medical': request.form.get('is_medical') == 'on',
                    'is_commuted': is_commuted,
                    'is_study': request.form.get('is_study') == 'on',
                    'loc_id': trn_loc,
                }
                tid = LeaveModel.save_leave_transaction(data, user_id)
                flash(f"Leave transaction saved successfully (ID: {tid}).", "success")
        except Exception as e:
            current_app.logger.exception("Leave module error"); flash("Unable to complete the requested leave operation. Please verify your inputs and try again.", "danger")
        return redirect(url_for('leave.leave_transaction', emp_id=target_emp_id))

    emp_details = LeaveModel.get_employee_full_details(target_emp_id) if target_emp_id else None
    balances = LeaveModel.get_leave_balance(target_emp_id) if target_emp_id else []
    leave_types = LeaveModel.get_leave_types(emp_id=target_emp_id) if target_emp_id else []
    edit_id = request.args.get('edit_id')
    edit_rec = LeaveModel.get_leave_taken_details(edit_id) if edit_id else None

    page = request.args.get('page', 1, type=int)
    history, total = LeaveModel.get_leaves_taken(target_emp_id, page=page, per_page=10)
    all_lkp = LeaveAssignmentModel.get_all_filter_lookups()
    search_lookups = {
        'ddos': all_lkp['ddos'],
        'depts': all_lkp['departments'],
        'desgs': all_lkp['designations'],
        'locs': all_lkp['locations'],
        'natures': all_lkp['natures'],
    }
    return render_template(
        'leave/leave_transaction.html',
        emp=emp_details,
        balances=balances,
        leave_types=leave_types,
        ddos=all_lkp['ddos'],
        history=history,
        edit_rec=edit_rec,
        pagination=_make_pagination(page, total, 10),
        lookups=search_lookups,
    )


@leave_bp.route('/encashment', methods=['GET', 'POST'])
@permission_required('Leave Encashment')
def leave_encashment():
    user_id = session['user_id']
    emp_id = request.args.get('emp_id') or request.form.get('emp_id') or ''

    if request.method == 'POST':
        action = (request.form.get('action') or 'SAVE').upper().strip()
        try:
            if action == 'DELETE':
                pk_id = request.form.get('pk_id')
                LeaveEncashmentModel.delete_encashment(pk_id)
                flash("Leave encashment record deleted successfully.", "success")
            else:
                data = {
                    'pk_id': request.form.get('pk_id'),
                    'emp_id': request.form.get('emp_id'),
                    'leave_id': request.form.get('leave_id') or '2',
                    'encash_date': request.form.get('encash_date'),
                    'days': request.form.get('days'),
                    'payamount': request.form.get('payamount'),
                    'daamount': request.form.get('daamount'),
                    'totalamount': request.form.get('totalamount'),
                    'tax_pct': request.form.get('tax_pct'),
                    'tax_amt': request.form.get('tax_amt'),
                    'net_amt': request.form.get('net_amt'),
                    'remarks': request.form.get('remarks'),
                }
                LeaveEncashmentModel.apply_encashment(data, user_id)
                flash("Leave encashment saved successfully.", "success")
        except Exception as e:
            current_app.logger.exception("Leave module error"); flash("Unable to complete the requested leave operation. Please verify your inputs and try again.", "danger")
        return redirect(url_for('leave.leave_encashment', emp_id=emp_id or None))

    edit_id = request.args.get('edit_id')
    edit_rec = LeaveEncashmentModel.get_encashment_by_id(edit_id) if edit_id else None
    if edit_rec and not emp_id:
        emp_id = edit_rec.get('fk_empid') or ''

    emp_profile = LeaveEncashmentModel.get_emp_encashment_profile(
        emp_id, edit_rec.get('fk_leaveid', 2) if edit_rec else 2
    ) if emp_id else None
    cashable_types = LeaveEncashmentModel.get_cashable_leave_types()

    page = request.args.get('page', 1, type=int)
    history, total = LeaveEncashmentModel.get_encashment_history(emp_id=emp_id, page=page, per_page=10) if emp_id else ([], 0)
    all_lkp = LeaveAssignmentModel.get_all_filter_lookups()
    search_lookups = {
        'ddos': all_lkp['ddos'],
        'depts': all_lkp['departments'],
        'desgs': all_lkp['designations'],
        'locs': all_lkp['locations'],
        'natures': all_lkp['natures'],
    }
    return render_template(
        'leave/leave_encashment.html',
        history=history,
        pagination=_make_pagination(page, total, 10),
        selected_emp=emp_id,
        emp_profile=emp_profile,
        leave_types=cashable_types,
        edit_rec=edit_rec,
        lookups=search_lookups,
    )


def _extract_emp_filters():
    src = request.form if request.method == 'POST' else request.args
    return {
        'emp_code': (src.get('emp_code') or '').strip(),
        'manual_code': (src.get('manual_code') or '').strip(),
        'emp_name': (src.get('emp_name') or '').strip(),
        'controlling_id': (src.get('controlling_id') or '').strip(),
        'loc_id': (src.get('loc_id') or src.get('location') or '').strip(),
        'ddo_id': (src.get('ddo_id') or src.get('ddo') or '').strip(),
        'desg_id': (src.get('desg_id') or '').strip(),
        'dept_id': (src.get('dept_id') or src.get('dept') or '').strip(),
        'section_id': (src.get('section_id') or '').strip(),
        'city_id': (src.get('city_id') or '').strip(),
        'nature_id': (src.get('nature_id') or '').strip(),
        'class_id': (src.get('class_id') or '').strip(),
        'emp_category': (src.get('emp_category') or '').strip(),
        'emp_id': (src.get('emp_id') or '').strip(),
    }


@leave_bp.route('/assignment', methods=['GET', 'POST'])
@permission_required('Employee Leave Assignment')
def leave_assignment():
    user_id = session['user_id']
    curr_fin = NavModel.get_current_fin_year()

    filters = _extract_emp_filters()
    lookups = LeaveAssignmentModel.get_all_filter_lookups(
        controlling_id=filters['controlling_id'],
        ddo_id=filters['ddo_id'],
        empty_children_without_ddo=True,
    )
    src = request.form if request.method == 'POST' else request.args
    selected_leave = (src.get('leave_type') or '').strip()
    selected_fin = (src.get('fin_year') or '').strip()
    leave_days = (src.get('leave_days') or '0').strip()
    if not selected_fin or not str(selected_fin).isdigit():
        selected_fin = str(curr_fin.get('Lyear') or datetime.now().year)

    do_view = bool(src.get('view')) or request.method == 'POST'

    if request.method == 'POST':
        action = (request.form.get('action') or '').upper().strip()
        emp_ids = request.form.getlist('emp_ids[]')
        try:
            if action == 'DELETE':
                assign_id = request.form.get('assign_id')
                LeaveAssignmentModel.delete_assignment(assign_id)
                flash("Leave assignment removed.", "success")
            elif action in ('ASSIGN', 'UPDATE', 'PROCESS', 'UNPROCESS'):
                if not emp_ids:
                    flash("Please select at least one employee.", "warning")
                elif not selected_leave:
                    flash("Please select a Leave Type.", "warning")
                elif action in ('ASSIGN', 'UPDATE'):
                    for eid in emp_ids:
                        per_days = request.form.get(f'days_{eid}')
                        dval = per_days if per_days not in (None, '') else leave_days
                        LeaveAssignmentModel.save_assignments([eid], selected_leave, selected_fin, dval, user_id)
                    flash(f"Successfully assigned leave for {len(emp_ids)} employee(s).", "success")
                elif action == 'PROCESS':
                    LeaveAssignmentModel.process_assignments(emp_ids, selected_leave, selected_fin, user_id)
                    flash(f"Successfully locked/processed leave for {len(emp_ids)} employee(s).", "success")
                elif action == 'UNPROCESS':
                    LeaveAssignmentModel.unprocess_assignments(emp_ids, selected_leave, selected_fin, user_id)
                    flash(f"Successfully unlocked leave for {len(emp_ids)} employee(s).", "success")
        except Exception as e:
            current_app.logger.exception("Leave module error"); flash("Unable to complete the requested leave operation. Please verify your inputs and try again.", "danger")

    unassigned, assigned, locked = [], [], []
    if do_view and selected_leave and selected_fin:
        unassigned, assigned, locked = LeaveAssignmentModel.get_assignment_lists(selected_leave, selected_fin, filters)

    return render_template(
        'leave/leave_assignment.html',
        lookups=lookups,
        filters=filters,
        selected_leave=selected_leave,
        selected_fin=selected_fin,
        leave_days=leave_days,
        unassigned=unassigned,
        assigned=assigned,
        locked=locked,
        searched=do_view,
    )


@leave_bp.route('/employee_previous_leave_assign', methods=['GET', 'POST'])
@permission_required('Employee Previous Leave Assign')
def employee_previous_leave_assign():
    user_id = session['user_id']
    curr_fin = NavModel.get_current_fin_year()

    filters = _extract_emp_filters()
    lookups = LeaveAssignmentModel.get_all_filter_lookups(
        leave_mode='carry_forward',
        controlling_id=filters['controlling_id'],
        ddo_id=filters['ddo_id'],
        empty_children_without_ddo=True,
    )
    src = request.form if request.method == 'POST' else request.args
    selected_leave = (src.get('leave_type') or '').strip()
    selected_fin = (src.get('fin_year') or '').strip()
    leave_days = (src.get('leave_days') or '0').strip()
    if not selected_fin or not str(selected_fin).isdigit():
        selected_fin = str(curr_fin.get('Lyear') or datetime.now().year)

    do_view = bool(src.get('view')) or request.method == 'POST'

    if request.method == 'POST':
        action = (request.form.get('action') or '').upper().strip()
        try:
            if action == 'DELETE':
                LeaveAssignmentModel.delete_assignment(request.form.get('assign_id'))
                flash("Previous leave assignment deleted.", "success")
            elif action in ('ASSIGN', 'PROCESS'):
                emp_ids = request.form.getlist('emp_ids[]')
                if not emp_ids or not selected_leave:
                    flash("Please select Leave Type and at least one employee.", "warning")
                else:
                    for eid in emp_ids:
                        per_days = request.form.get(f'days_{eid}')
                        per_dated = request.form.get(f'dated_{eid}')
                        dval = per_days if per_days not in (None, '') else leave_days
                        LeaveAssignmentModel.save_previous_leave_assign([eid], selected_leave, selected_fin, dval, user_id, dated=per_dated)
                    flash(f"Previous leave balance processed for {len(emp_ids)} employee(s).", "success")
            elif action == 'UNPROCESS':
                emp_ids = request.form.getlist('emp_ids[]')
                if not emp_ids or not selected_leave:
                    flash("Please select at least one assigned employee to unprocess.", "warning")
                else:
                    cnt = LeaveAssignmentModel.unprocess_previous_leave_assign(emp_ids, selected_leave)
                    flash(f"Unprocessed previous leave assignment for {cnt} employee(s).", "success")
        except Exception as e:
            current_app.logger.exception("Leave module error"); flash("Unable to complete the requested leave operation. Please verify your inputs and try again.", "danger")

    not_assigned, assigned, locked = [], [], []
    if do_view and selected_leave:
        not_assigned, assigned, locked = LeaveAssignmentModel.get_previous_leave_lists(selected_leave, selected_fin, filters)

    return render_template(
        'leave/leave_assign_previous.html',
        lookups=lookups,
        filters=filters,
        selected_leave=selected_leave,
        selected_fin=selected_fin,
        leave_days=leave_days,
        employees=not_assigned,
        not_assigned=not_assigned,
        assigned=assigned,
        locked=locked,
        searched=do_view,
    )


@leave_bp.route('/employee_cpl_assignment', methods=['GET', 'POST'])
@permission_required('Employee CPL Assignment')
def employee_cpl_assignment():
    user_id = session['user_id']
    curr_fin = NavModel.get_current_fin_year()

    filters = _extract_emp_filters()
    lookups = LeaveAssignmentModel.get_all_filter_lookups(
        controlling_id=filters['controlling_id'],
        ddo_id=filters['ddo_id'],
        empty_children_without_ddo=True,
    )
    cpl_lt = next((lt for lt in lookups['leave_types'] if 'CPL' in (lt.get('shortdesc') or '').upper() or 'CPL' in (lt.get('name') or '').upper()), None)
    default_cpl_id = str(cpl_lt['id']) if cpl_lt else '47'
    src = request.form if request.method == 'POST' else request.args
    selected_leave = (src.get('leave_type') or default_cpl_id).strip()
    selected_fin = (src.get('fin_year') or '').strip()
    leave_days = (src.get('leave_days') or '0').strip()
    if not selected_fin or not str(selected_fin).isdigit():
        selected_fin = str(curr_fin.get('Lyear') or datetime.now().year)

    do_view = bool(src.get('view')) or request.method == 'POST'

    if request.method == 'POST':
        action = (request.form.get('action') or '').upper().strip()
        try:
            if action == 'DELETE':
                LeaveAssignmentModel.delete_cpl_assignment(request.form.get('assign_id'), user_id)
                flash("CPL assignment deleted and balance reversed.", "success")
            elif action == 'PROCESS':
                emp_ids = request.form.getlist('emp_ids[]')
                if not emp_ids:
                    flash("Please select at least one employee.", "warning")
                else:
                    for eid in emp_ids:
                        per_days = request.form.get(f'days_{eid}')
                        dval = per_days if per_days not in (None, '') else leave_days
                        LeaveAssignmentModel.save_cpl_assignments([eid], selected_leave, selected_fin, dval, user_id)
                    flash(f"CPL assigned/processed for {len(emp_ids)} employee(s).", "success")
        except Exception as e:
            current_app.logger.exception("Leave module error"); flash("Unable to complete the requested leave operation. Please verify your inputs and try again.", "danger")

    employees, assigned = [], []
    if do_view:
        employees, assigned = LeaveAssignmentModel.get_cpl_lists(selected_leave, selected_fin, filters)

    return render_template(
        'leave/employee_cpl_assignment.html',
        lookups=lookups,
        filters=filters,
        selected_leave=selected_leave,
        selected_fin=selected_fin,
        leave_days=leave_days,
        employees=employees,
        assigned=assigned,
        searched=do_view,
    )


@leave_bp.route('/api/el_emp_info/<emp_id>')
@permission_required('Update Earned Leave Balance')
def api_el_emp_info(emp_id):
    emp = LeaveModel.get_employee_full_details(emp_id)
    if not emp:
        return jsonify({'error': 'Not found'}), 404
    return jsonify({
        'empname': emp.get('empname') or '',
        'empcode': emp.get('empcode') or '',
        'designation': emp.get('designation') or '',
        'department': emp.get('department') or '',
        'left_status': emp.get('employeeleftstatus') or 'N',
    })


@leave_bp.route('/update_el', methods=['GET', 'POST'])
@permission_required('Update Earned Leave Balance')
def leave_update_el():
    user_id = session['user_id']
    emp_code = (request.args.get('emp_code') or request.form.get('emp_code') or '').strip()
    emp_id = (request.args.get('emp_id') or request.form.get('emp_id') or '').strip()
    do_view = bool(request.args.get('view') or emp_id or emp_code)

    if not emp_id and emp_code:
        found = DB.fetch_one(
            "SELECT TOP 1 pk_empid FROM SAL_Employee_Mst WHERE empcode = ? OR manualempcode = ? OR empcode LIKE ?",
            [emp_code, emp_code, f"%{emp_code}%"],
        )
        if found:
            emp_id = found['pk_empid']

    if request.method == 'POST':
        action = (request.form.get('action') or 'UPDATE').upper().strip()
        if not emp_id:
            flash("Please select an employee first.", "warning")
            return redirect(url_for('leave.leave_update_el'))
        try:
            if action == 'UPDATE':
                el_ids = request.form.getlist('pk_elid[]')
                rows_data = []
                for eid_row in el_ids:
                    rows_data.append({
                        'pk_elid': eid_row,
                        'el_earned': request.form.get(f'el_earned_{eid_row}'),
                        'el_total': request.form.get(f'el_total_{eid_row}'),
                        'el_balance': request.form.get(f'el_balance_{eid_row}'),
                    })
                LeaveReportModel.update_el_ledger_rows(emp_id, rows_data, user_id)
                flash(f"Updated {len(rows_data)} Earned Leave ledger row(s) successfully.", "success")
        except Exception as e:
            current_app.logger.exception("Leave module error"); flash("Unable to complete the requested leave operation. Please verify your inputs and try again.", "danger")
        return redirect(url_for('leave.leave_update_el', emp_id=emp_id, emp_code=emp_code, view=1))

    # Match live SAL_Update_EL_Balance.aspx: loads all employees (active + retired) for EL reconciliation
    employees_dropdown = DB.fetch_all(
        """
        SELECT pk_empid AS id,
               empname + ' | ' + empcode AS label,
               ISNULL(employeeleftstatus, 'N') AS left_status
        FROM SAL_Employee_Mst
        WHERE empname IS NOT NULL AND LTRIM(RTRIM(empname)) <> ''
        ORDER BY empname ASC, empcode ASC
        """
    )
    emp_details = LeaveModel.get_employee_full_details(emp_id) if emp_id else None
    el_rows = LeaveReportModel.get_el_reconciliation(emp_id) if (emp_id and do_view) else []
    return render_template(
        'leave/update_el_balance.html',
        employees=employees_dropdown,
        emp=emp_details,
        emp_id=emp_id,
        emp_code=emp_code,
        el_rows=el_rows,
        searched=do_view,
    )


# ==============================================================================
# SERVICE JOINING & SERVICE DEPARTURE (6 SCREENS + 2 PDF REPORTS)
# ==============================================================================

@leave_bp.route('/joining_date', methods=['GET', 'POST'])
@permission_required('Service Joining Date')
def service_joining_date():
    user_id = session['user_id']
    emp_id = session.get('emp_id')

    if request.method == 'POST':
        req_id = request.form.get('req_id')
        j_date = request.form.get('joining_date')
        j_period = request.form.get('joining_period', '1')
        j_remark = request.form.get('joining_remark')
        try:
            det = LeaveModel.get_request_details(req_id) if req_id else None
            mst = det.get('master') if det else None
            if not mst or str(mst.get('fk_reqempid')) != str(emp_id):
                flash("You can only submit joining details for your own leave request.", "danger")
            elif LeaveModel.submit_joining_date(req_id, j_date, j_remark, user_id, period=j_period):
                flash("Joining date submitted successfully.", "success")
            else:
                flash("Failed to submit joining date.", "danger")
        except Exception:
            current_app.logger.exception("Error submitting joining date req_id=%s", req_id)
            flash("Unable to save joining date. Please check inputs and try again.", "danger")
        return redirect(url_for('leave.service_joining_date'))

    req_id = request.args.get('req_id')
    selected_req = None
    if req_id:
        res = LeaveModel.get_request_details(req_id)
        if res:
            selected_req = res['master']

    page = request.args.get('page', 1, type=int)
    pending = LeaveModel.get_approved_leaves_pending_joining(emp_id)
    history, total = LeaveModel.get_joining_history(emp_id, page=page, per_page=10)
    return render_template(
        'leave/service_joining_date.html',
        pending=pending,
        selected_req=selected_req,
        history=history,
        pagination=_make_pagination(page, total, 10),
    )


@leave_bp.route('/service_joining_admin', methods=['GET', 'POST'])
@permission_required('Service Joining from Admin')
def service_joining_admin():
    user_id = session['user_id']
    emp_code = (request.args.get('emp_code') or request.form.get('emp_code') or '').strip()
    status = (request.args.get('status') or request.form.get('status') or 'pending').strip().lower()

    if request.method == 'POST':
        req_id = request.form.get('req_id')
        j_date = request.form.get('joining_date')
        j_period = request.form.get('joining_period', '1')
        j_remark = request.form.get('joining_remark', '')
        try:
            if req_id and j_date:
                LeaveModel.submit_joining_date(req_id, j_date, j_remark, user_id, period=j_period)
                flash("Joining date updated by Admin successfully.", "success")
            else:
                flash("Please provide a valid Joining Date.", "warning")
        except Exception as e:
            current_app.logger.exception("Leave module error"); flash("Unable to complete the requested leave operation. Please verify your inputs and try again.", "danger")
        return redirect(url_for('leave.service_joining_admin', emp_code=emp_code, status=status))

    selected_req = None
    req_id = request.args.get('req_id')
    if req_id:
        res = LeaveModel.get_request_details(req_id)
        if res:
            selected_req = res['master']

    page = request.args.get('page', 1, type=int)
    ro_scope = None if NavModel._is_super_admin(user_id) else session.get('emp_id')
    rows, total = LeaveModel.get_admin_joining_leaves(
        emp_code=emp_code, status=status, page=page, per_page=10, ro_emp_id=ro_scope
    )
    return render_template(
        'leave/service_joining_admin.html',
        rows=rows,
        selected_req=selected_req,
        filters={'emp_code': emp_code, 'status': status},
        pagination=_make_pagination(page, total, 10),
    )


@leave_bp.route('/joining_status')
@permission_required('Service Joining Status')
def service_joining_status():
    emp_id = session.get('emp_id')
    emp_code = (request.args.get('emp_code') or '').strip()
    page = request.args.get('page', 1, type=int)
    history, total = LeaveModel.get_ro_joining_status(emp_id, emp_code=emp_code, page=page, per_page=10)
    return render_template(
        'leave/service_joining_status.html',
        history=history,
        emp_code=emp_code,
        pagination=_make_pagination(page, total, 10),
    )


@leave_bp.route('/joining_report/<req_id>')
def download_joining_report(req_id):
    if 'user_id' not in session:
        return redirect(url_for('auth.login'))
    emp_id = session.get('emp_id')
    user_id = session.get('user_id')
    loc_id = session.get('selected_loc')

    res = LeaveModel.get_request_details(req_id)
    if not res:
        return "Report not found", 404
    req = res['master']

    is_admin = bool(_has_any_permission(user_id, loc_id, ['Service Joining from Admin', 'Leave Approval']))
    if str(req.get('fk_reqempid')) != str(emp_id) and str(req.get('fk_reportingto')) != str(emp_id) and not is_admin:
        return "Access denied", 403

    from reportlab.pdfgen import canvas
    from reportlab.lib.pagesizes import A4
    from reportlab.lib.units import inch

    buffer = io.BytesIO()
    c = canvas.Canvas(buffer, pagesize=A4)
    width, height = A4
    margin = 1 * inch
    curr_y = height - margin

    logo_path = os.path.join(os.path.dirname(os.path.dirname(__file__)), 'static', 'images', 'logo.png')
    if os.path.exists(logo_path):
        c.drawImage(logo_path, width / 2 - 0.3 * inch, curr_y - 0.6 * inch, width=0.6 * inch, height=0.6 * inch, mask='auto')

    curr_y -= 0.8 * inch
    c.setFont("Helvetica-Bold", 12)
    c.drawCentredString(width / 2, curr_y, "Chaudhary Charan Singh Haryana Agricultural University, HISAR")

    curr_y -= 0.4 * inch
    c.setFont("Helvetica", 11)
    c.drawString(margin, curr_y, "To")
    curr_y -= 0.2 * inch
    ro_line = req.get('ReportingDesg') or req.get('ReportingName') or 'The Controlling Officer'
    c.drawString(margin + 0.2 * inch, curr_y, f"{ro_line}")
    curr_y -= 0.2 * inch
    c.drawString(margin + 0.2 * inch, curr_y, "CCSHAU, HISAR")

    curr_y -= 0.5 * inch
    c.setFont("Helvetica-Bold", 11)
    c.drawString(margin, curr_y, "Subject: Joining Report")

    curr_y -= 0.4 * inch
    c.setFont("Helvetica", 11)
    from_date_val = req.get('fromdate')
    to_date_val = req.get('todate')
    from_date = from_date_val.strftime('%d/%m/%Y') if hasattr(from_date_val, 'strftime') else str(from_date_val)
    to_date = to_date_val.strftime('%d/%m/%Y') if hasattr(to_date_val, 'strftime') else str(to_date_val)
    j_val = req.get('JoiningDate')
    j_date = j_val.strftime('%d/%m/%Y') if j_val and hasattr(j_val, 'strftime') else "__________"
    period = "(AN)" if str(req.get('ANFNJoining') or '') == '2' else "(FN)"

    c.drawString(margin, curr_y, f"After availing {req.get('LeaveTypeName', '')} from {from_date} to {to_date} (along with prefix and suffix holiday).")
    curr_y -= 0.3 * inch
    c.drawString(margin, curr_y, f"I hereby submit my joining report today i.e. {j_date} {period}. This is for your information, please.")

    curr_y -= 1.5 * inch
    c.setFont("Helvetica-Bold", 11)
    c.drawRightString(width - margin, curr_y, f"({req.get('RequesterName', '')})")
    curr_y -= 0.2 * inch
    c.drawRightString(width - margin, curr_y, f"{req.get('RequesterCode', '')}")

    c.showPage()
    c.save()
    pdf_out = buffer.getvalue()
    buffer.close()

    response = make_response(pdf_out)
    response.headers['Content-Type'] = 'application/pdf'
    response.headers['Content-Disposition'] = f'attachment; filename=Joining_Report_{req_id}.pdf'
    return response


@leave_bp.route('/departure_details', methods=['GET', 'POST'])
@permission_required(('Service Departure Details', 'Service Departure Status', 'Service Departure from Admin'))
def service_departure_details():
    user_id = session['user_id']
    emp_id = session.get('emp_id')

    if request.method == 'POST':
        req_id = request.form.get('req_id')
        d_date = request.form.get('departure_date')
        d_period = request.form.get('departure_period', '1')
        d_remark = request.form.get('departure_remark')
        try:
            det = LeaveModel.get_request_details(req_id) if req_id else None
            mst = det.get('master') if det else None
            if not mst or str(mst.get('fk_reqempid')) != str(emp_id):
                flash("You can only submit departure details for your own leave request.", "danger")
            elif LeaveModel.submit_departure_date(req_id, d_date, d_remark, user_id, period=d_period):
                flash("Departure details submitted successfully.", "success")
            else:
                flash("Failed to submit departure date.", "danger")
        except Exception:
            current_app.logger.exception("Error submitting departure date req_id=%s", req_id)
            flash("Unable to save departure date. Please check inputs and try again.", "danger")
        return redirect(url_for('leave.service_departure_details'))

    req_id = request.args.get('req_id')
    selected_req = None
    if req_id:
        res = LeaveModel.get_request_details(req_id)
        if res:
            selected_req = res['master']

    page = request.args.get('page', 1, type=int)
    pending = LeaveModel.get_approved_leaves_pending_departure(emp_id)
    history, total = LeaveModel.get_departure_history(emp_id, page=page, per_page=10)
    return render_template(
        'leave/service_departure_details.html',
        pending=pending,
        history=history,
        selected_req=selected_req,
        pagination=_make_pagination(page, total, 10),
    )


@leave_bp.route('/departure_admin', methods=['GET', 'POST'])
@permission_required('Service Departure from Admin')
def departure_admin():
    user_id = session['user_id']
    emp_code = (request.args.get('emp_code') or request.form.get('emp_code') or '').strip()
    status = (request.args.get('status') or request.form.get('status') or 'pending').strip().lower()

    if request.method == 'POST':
        req_id = request.form.get('req_id')
        d_date = request.form.get('date') or request.form.get('departure_date')
        period = request.form.get('period') or request.form.get('departure_period') or '1'
        remark = request.form.get('remark') or request.form.get('departure_remark') or ''
        try:
            if LeaveModel.submit_departure_details(req_id, d_date, period, remark, user_id):
                flash("Departure details submitted successfully.", "success")
            else:
                flash("Failed to submit departure details.", "danger")
        except Exception as e:
            current_app.logger.exception("Leave module error"); flash("Unable to complete the requested leave operation. Please verify your inputs and try again.", "danger")
        return redirect(url_for('leave.departure_admin', emp_code=emp_code, status=status))

    selected_req = None
    req_id = request.args.get('req_id')
    if req_id:
        res = LeaveModel.get_request_details(req_id)
        if res:
            selected_req = res['master']

    page = request.args.get('page', 1, type=int)
    ro_scope = None if NavModel._is_super_admin(user_id) else session.get('emp_id')
    history, total = LeaveModel.get_admin_departure_leaves(
        emp_code=emp_code, status=status, page=page, per_page=10, ro_emp_id=ro_scope
    )
    return render_template(
        'leave/departure_admin.html',
        history=history,
        selected_req=selected_req,
        filters={'emp_code': emp_code, 'status': status},
        pagination=_make_pagination(page, total, 10),
    )


@leave_bp.route('/departure_status')
@permission_required('Service Departure Status')
def service_departure_status():
    emp_id = session.get('emp_id')
    emp_code = (request.args.get('emp_code') or '').strip()
    page = request.args.get('page', 1, type=int)
    history, total = LeaveModel.get_ro_departure_list(emp_id, emp_code=emp_code, page=page, per_page=10)
    return render_template(
        'leave/service_departure_status.html',
        history=history,
        emp_code=emp_code,
        pagination=_make_pagination(page, total, 10),
    )


@leave_bp.route('/departure_report/<req_id>')
def download_departure_report(req_id):
    if 'user_id' not in session:
        return redirect(url_for('auth.login'))
    emp_id = session.get('emp_id')
    user_id = session.get('user_id')
    loc_id = session.get('selected_loc')

    res = LeaveModel.get_request_details(req_id)
    if not res:
        return "Report not found", 404
    req = res['master']

    is_admin = bool(_has_any_permission(user_id, loc_id, ['Service Departure from Admin', 'Leave Approval']))
    if str(req.get('fk_reqempid')) != str(emp_id) and str(req.get('fk_reportingto')) != str(emp_id) and not is_admin:
        return "Access denied", 403

    from reportlab.pdfgen import canvas
    from reportlab.lib.pagesizes import A4
    from reportlab.lib.units import inch

    buffer = io.BytesIO()
    c = canvas.Canvas(buffer, pagesize=A4)
    width, height = A4
    margin = 1 * inch
    curr_y = height - margin

    logo_path = os.path.join(os.path.dirname(os.path.dirname(__file__)), 'static', 'images', 'logo.png')
    if os.path.exists(logo_path):
        c.drawImage(logo_path, width / 2 - 0.3 * inch, curr_y - 0.6 * inch, width=0.6 * inch, height=0.6 * inch, mask='auto')

    curr_y -= 0.8 * inch
    c.setFont("Helvetica-Bold", 12)
    c.drawCentredString(width / 2, curr_y, "Chaudhary Charan Singh Haryana Agricultural University, HISAR")

    curr_y -= 0.4 * inch
    c.setFont("Helvetica", 11)
    c.drawString(margin, curr_y, "To")
    curr_y -= 0.2 * inch
    ro_line = req.get('ReportingDesg') or req.get('ReportingName') or 'The Controlling Officer'
    c.drawString(margin + 0.2 * inch, curr_y, f"{ro_line}")
    curr_y -= 0.2 * inch
    c.drawString(margin + 0.2 * inch, curr_y, "CCSHAU, HISAR")

    curr_y -= 0.5 * inch
    c.setFont("Helvetica-Bold", 11)
    c.drawString(margin, curr_y, "Subject: Departure Report")

    curr_y -= 0.4 * inch
    c.setFont("Helvetica", 11)
    from_date_val = req.get('fromdate')
    to_date_val = req.get('todate')
    from_date = from_date_val.strftime('%d/%m/%Y') if hasattr(from_date_val, 'strftime') else str(from_date_val)
    to_date = to_date_val.strftime('%d/%m/%Y') if hasattr(to_date_val, 'strftime') else str(to_date_val)
    d_val = req.get('DepartureDate')
    d_date = d_val.strftime('%d/%m/%Y') if d_val and hasattr(d_val, 'strftime') else from_date
    period = "(AN)" if str(req.get('ANFN') or '') == '2' else "(FN)"
    total_days = float(req.get('totalleavedays') or 0)

    c.drawString(margin, curr_y, f"I hereby submit my departure report today i.e. dated {d_date} {period} to avail {req.get('LeaveTypeName', '')}")
    curr_y -= 0.25 * inch
    c.drawString(margin, curr_y, f"for {total_days:.2f} days from {from_date} to {to_date} along with prefix and suffix holiday.")
    curr_y -= 0.35 * inch
    c.drawString(margin, curr_y, "This is for your information, please.")

    curr_y -= 1.2 * inch
    c.setFont("Helvetica-Bold", 11)
    c.drawRightString(width - margin, curr_y, f"({req.get('RequesterName', '')})")
    curr_y -= 0.2 * inch
    c.drawRightString(width - margin, curr_y, f"{req.get('RequesterCode', '')}")

    c.showPage()
    c.save()
    pdf_out = buffer.getvalue()
    buffer.close()

    response = make_response(pdf_out)
    response.headers['Content-Type'] = 'application/pdf'
    response.headers['Content-Disposition'] = f'attachment; filename=Departure_Report_{req_id}.pdf'
    return response


# ==============================================================================
# 3 LEAVE REPORTS + WORKFLOW
# ==============================================================================

LIVE_LEAVE_REPORT_TYPES = [
    'Leave Transaction Details',
    'Consolidated Leave Transaction Details',
    'Leave Order',
    'Leave Order (EL)',
    'Leave Order (HPL)',
    'Leave Order (Commuted)',
    'Leave Order (Extra Orinary)',
    'Leave Order (Maternity Leave)',
    'Leave Order (CCL)',
    'Leave Apply Details',
    'Leave Encashment Order (Teaching)',
    'Leave Encashment Order (Non-Teaching)',
    'Leave Order (Study Leave)',
]


def _extract_trn_report_filters():
    src = request.form if request.method == 'POST' else request.args
    filters = _extract_emp_filters()
    filters['from_date'] = (src.get('from_date') or '').strip()
    filters['to_date'] = (src.get('to_date') or '').strip()
    filters['leave_id'] = (src.get('leave_id') or '').strip()
    filters['sort_by'] = (src.get('sort_by') or 'empcode').strip()
    filters['report_type'] = (src.get('report_type') or 'Leave Transaction Details').strip()
    selected_emp_ids = request.form.getlist('emp_ids[]') if request.method == 'POST' else request.args.getlist('emp_ids[]')
    if selected_emp_ids:
        filters['emp_ids'] = selected_emp_ids
    return filters, selected_emp_ids


@leave_bp.route('/report/transactions', methods=['GET', 'POST'])
@permission_required('Leave Transaction Reports')
def leave_report_transactions():
    src = request.form if request.method == 'POST' else request.args
    action = (src.get('action') or '').upper().strip()
    filters, selected_emp_ids = _extract_trn_report_filters()
    lookups = LeaveAssignmentModel.get_all_filter_lookups(
        leave_mode='all',
        controlling_id=filters['controlling_id'],
        ddo_id=filters['ddo_id'],
        empty_children_without_ddo=True,
    )

    employees = []
    transactions = []
    pagination = _make_pagination(1, 0, 20)

    if action in ('VIEW', 'PREVIEW') or request.args.get('page'):
        employees = LeaveReportModel.get_filtered_employees(filters, sort_by=filters['sort_by'])
        if action == 'PREVIEW' or request.args.get('preview') == '1' or request.args.get('page'):
            page = request.args.get('page', 1, type=int)
            per_page = 25
            total = LeaveReportModel.get_leave_transactions_count(filters)
            pagination = _make_pagination(page, total, per_page)
            offset = (page - 1) * per_page
            transactions = LeaveReportModel.get_leave_transactions(
                filters, f"OFFSET {offset} ROWS FETCH NEXT {per_page} ROWS ONLY"
            )

    return render_template(
        'leave/report_transactions.html',
        lookups=lookups,
        report_types=LIVE_LEAVE_REPORT_TYPES,
        filters=filters,
        employees=employees,
        transactions=transactions,
        selected_emp_ids=selected_emp_ids,
        action=action,
        pagination=pagination,
    )


@leave_bp.route('/report/transactions/pdf', methods=['GET', 'POST'])
@permission_required('Leave Transaction Reports')
def leave_report_transactions_pdf():
    filters, _ = _extract_trn_report_filters()
    rows_raw = LeaveReportModel.get_leave_transactions(filters, "OFFSET 0 ROWS FETCH NEXT 500 ROWS ONLY")
    pdf_rows = [
        [
            str(i),
            r.get('manualempcode') or r.get('empcode') or '',
            r.get('empname') or '',
            r.get('department') or '',
            r.get('designation') or '',
            r.get('leavetype') or '',
            r.get('fromdate_fmt') or '',
            r.get('todate_fmt') or '',
            f"{float(r.get('totalleavedays') or 0):.2f}",
            (r.get('remarks') or '')[:80],
        ]
        for i, r in enumerate(rows_raw, 1)
    ]
    total_days = sum(float(r.get('totalleavedays') or 0) for r in rows_raw)
    totals = ['', '', 'TOTAL', '', '', f'{len(rows_raw)} Record(s)', '', '', f'{total_days:.2f}', ''] if pdf_rows else None
    meta = []
    if filters.get('from_date') or filters.get('to_date'):
        meta.append(('Period', f"{filters.get('from_date') or '-'} to {filters.get('to_date') or '-'}"))
    meta.append(('Report Type', filters.get('report_type') or 'Leave Transaction Details'))
    pdf_buf = generate_crystal_pdf(
        title=(filters.get('report_type') or 'LEAVE TRANSACTION REPORT').upper(),
        filters_meta=meta,
        headers=['S.No.', 'Emp Code', 'Employee Name', 'Department', 'Designation', 'Leave Type', 'From Date', 'To Date', 'Days', 'Remarks'],
        rows=pdf_rows or [['-', '-', 'No leave transactions found for the selected criteria.', '-', '-', '-', '-', '-', '-', '-']],
        totals_row=totals,
        landscape_mode=True,
        page_size='A4',
        col_width_ratios=[0.05, 0.09, 0.14, 0.14, 0.12, 0.12, 0.08, 0.08, 0.06, 0.12],
        signature_labels=['Prepared By', 'Checked By', 'Registrar / Controlling Officer'],
    )
    fname = safe_filename(f"Leave_Transactions_{filters.get('report_type', 'Report')}.pdf", default="Leave_Transactions_Report.pdf", ext=".pdf")
    resp = make_response(pdf_buf.getvalue())
    resp.headers['Content-Type'] = 'application/pdf'
    resp.headers['Content-Disposition'] = f'inline; filename="{fname}"'
    return resp


@leave_bp.route('/report/transactions/excel', methods=['GET', 'POST'])
@permission_required('Leave Transaction Reports')
def leave_report_transactions_excel():
    from app.blueprints.budget_reports_pdf import build_styled_excel_bytes
    filters, _ = _extract_trn_report_filters()
    rows_raw = LeaveReportModel.get_leave_transactions(filters, "OFFSET 0 ROWS FETCH NEXT 2000 ROWS ONLY")
    headers = ['S.No.', 'Emp Code', 'Employee Name', 'Department', 'Designation', 'Leave Type', 'From Date', 'To Date', 'Days', 'Remarks']
    xl_rows = [
        [
            i,
            safe_excel_cell(r.get('manualempcode') or r.get('empcode') or ''),
            safe_excel_cell(r.get('empname') or ''),
            safe_excel_cell(r.get('department') or ''),
            safe_excel_cell(r.get('designation') or ''),
            safe_excel_cell(r.get('leavetype') or ''),
            safe_excel_cell(r.get('fromdate_fmt') or ''),
            safe_excel_cell(r.get('todate_fmt') or ''),
            round(float(r.get('totalleavedays') or 0), 2),
            safe_excel_cell((r.get('remarks') or '')[:120]),
        ]
        for i, r in enumerate(rows_raw, 1)
    ]
    if xl_rows:
        tot_days = round(sum(float(r.get('totalleavedays') or 0) for r in rows_raw), 2)
        xl_rows.append(['', '', 'TOTAL', '', '', f'{len(rows_raw)} Record(s)', '', '', tot_days, ''])
    sub = f"Period: {filters.get('from_date') or '-'} to {filters.get('to_date') or '-'} | Report Type: {filters.get('report_type') or 'Leave Transaction Details'}"
    raw_xl = build_styled_excel_bytes(
        headers=headers,
        rows=xl_rows,
        title=(filters.get('report_type') or 'LEAVE TRANSACTION REPORT').upper(),
        subtitle=sub,
        sheet_name='Leave Transactions',
    )
    fname = safe_filename(f"Leave_Transactions_{filters.get('report_type', 'Report')}.xlsx", default="Leave_Transactions_Report.xlsx", ext=".xlsx")
    resp = make_response(raw_xl)
    resp.headers['Content-Type'] = 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet'
    resp.headers['Content-Disposition'] = f'attachment; filename="{fname}"'
    return resp


@leave_bp.route('/report/el_reconciliation', methods=['GET', 'POST'])
@permission_required('Leave Reconcilliation Report')
def leave_report_el_reconciliation():
    src = request.form if request.method == 'POST' else request.args
    action = (src.get('action') or '').upper().strip()

    filters = _extract_emp_filters()
    lookups = LeaveAssignmentModel.get_all_filter_lookups(
        leave_mode='carry_forward',
        controlling_id=filters['controlling_id'],
        ddo_id=filters['ddo_id'],
        empty_children_without_ddo=True,
    )
    filters['leave_id'] = (src.get('leave_id') or '2').strip()
    selected_emp_ids = request.form.getlist('emp_ids[]') if request.method == 'POST' else request.args.getlist('emp_ids[]')

    employees = []
    results = []
    if action in ('VIEW', 'PREVIEW') or filters['emp_id']:
        employees = LeaveReportModel.get_filtered_employees(filters)
        if action == 'PREVIEW':
            target_ids = selected_emp_ids or ([filters['emp_id']] if filters['emp_id'] else [e['pk_empid'] for e in employees[:25]])
            if target_ids:
                results = LeaveReportModel.get_el_reconciliation(emp_ids=target_ids)
        elif filters['emp_id']:
            results = LeaveReportModel.get_el_reconciliation(emp_id=filters['emp_id'])

    return render_template(
        'leave/report_el_reconciliation.html',
        lookups=lookups,
        filters=filters,
        employees=employees,
        results=results,
        selected_emp_ids=selected_emp_ids,
        action=action,
    )


@leave_bp.route('/report/el_reconciliation/pdf', methods=['GET', 'POST'])
@permission_required('Leave Reconcilliation Report')
def leave_report_el_reconciliation_pdf():
    src = request.form if request.method == 'POST' else request.args
    filters = _extract_emp_filters()
    selected_emp_ids = request.form.getlist('emp_ids[]') if request.method == 'POST' else request.args.getlist('emp_ids[]')
    if selected_emp_ids:
        target_ids = selected_emp_ids
    elif filters.get('emp_id'):
        target_ids = [filters['emp_id']]
    else:
        emps = LeaveReportModel.get_filtered_employees(filters)
        target_ids = [e['pk_empid'] for e in emps[:25]]
    results = LeaveReportModel.get_el_reconciliation(emp_ids=target_ids) if target_ids else []
    pdf_rows = [
        [
            str(i),
            f"{r.get('empname') or ''} ({r.get('empcode') or ''})",
            r.get('dutyfrom_fmt') or '-',
            r.get('dytyto_fmt') or '-',
            str(r.get('totaldays') if r.get('totaldays') is not None else '-'),
            str(r.get('dutydays') if r.get('dutydays') is not None else 0),
            f"{float(r.get('el_earned') or 0):.3f}",
            f"{float(r.get('el_total') or 0):.3f}",
            r.get('leavefrom_fmt') or '-',
            r.get('leaveto_fmt') or '-',
            f"{float(r.get('leave_days') or 0):.2f}",
            f"{float(r.get('el_balance') or 0):.3f}",
        ]
        for i, r in enumerate(results[:500], 1)
    ]
    pdf_buf = generate_crystal_pdf(
        title='EARNED LEAVE RECONCILIATION REPORT (1/11th DUTY CALCULATION)',
        headers=['S.No.', 'Employee', 'Duty From', 'Duty To', 'Tot Days', 'Duty Days', 'EL Earned', 'EL Total', 'Leave From', 'Leave To', 'Availed', 'EL Balance'],
        rows=pdf_rows or [['-', 'No Earned Leave reconciliation records found.', '-', '-', '-', '-', '-', '-', '-', '-', '-', '-']],
        landscape_mode=True,
        page_size='A4',
        col_width_ratios=[0.04, 0.18, 0.08, 0.08, 0.06, 0.06, 0.08, 0.08, 0.08, 0.08, 0.08, 0.10],
        signature_labels=['Prepared By', 'Checked By', 'Controlling Officer'],
    )
    resp = make_response(pdf_buf.getvalue())
    resp.headers['Content-Type'] = 'application/pdf'
    resp.headers['Content-Disposition'] = 'inline; filename="EL_Reconciliation_Report.pdf"'
    return resp


@leave_bp.route('/report/el_reconciliation/excel', methods=['GET', 'POST'])
@permission_required('Leave Reconcilliation Report')
def leave_report_el_reconciliation_excel():
    from app.blueprints.budget_reports_pdf import build_styled_excel_bytes
    filters = _extract_emp_filters()
    selected_emp_ids = request.form.getlist('emp_ids[]') if request.method == 'POST' else request.args.getlist('emp_ids[]')
    if selected_emp_ids:
        target_ids = selected_emp_ids
    elif filters.get('emp_id'):
        target_ids = [filters['emp_id']]
    else:
        emps = LeaveReportModel.get_filtered_employees(filters)
        target_ids = [e['pk_empid'] for e in emps[:50]]
    results = LeaveReportModel.get_el_reconciliation(emp_ids=target_ids) if target_ids else []
    headers = ['S.No.', 'Employee', 'Duty From', 'Duty To', 'Tot Days', 'Duty Days', 'EL Earned', 'EL Total', 'Leave From', 'Leave To', 'Availed', 'EL Balance']
    xl_rows = [
        [
            i,
            safe_excel_cell(f"{r.get('empname') or ''} ({r.get('empcode') or ''})"),
            safe_excel_cell(r.get('dutyfrom_fmt') or '-'),
            safe_excel_cell(r.get('dytyto_fmt') or '-'),
            r.get('totaldays') if r.get('totaldays') is not None else '-',
            r.get('dutydays') if r.get('dutydays') is not None else 0,
            round(float(r.get('el_earned') or 0), 3),
            round(float(r.get('el_total') or 0), 3),
            safe_excel_cell(r.get('leavefrom_fmt') or '-'),
            safe_excel_cell(r.get('leaveto_fmt') or '-'),
            round(float(r.get('leave_days') or 0), 2),
            round(float(r.get('el_balance') or 0), 3),
        ]
        for i, r in enumerate(results[:2000], 1)
    ]
    raw_xl = build_styled_excel_bytes(
        headers=headers,
        rows=xl_rows,
        title='EARNED LEAVE RECONCILIATION REPORT (1/11th DUTY CALCULATION)',
        subtitle=f"Records: {len(xl_rows)}",
        sheet_name='EL Reconciliation',
    )
    resp = make_response(raw_xl)
    resp.headers['Content-Type'] = 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet'
    resp.headers['Content-Disposition'] = 'attachment; filename="EL_Reconciliation_Report.xlsx"'
    return resp


@leave_bp.route('/report/emp_details')
@permission_required('Employee Leave Details')
def employee_leave_details():
    today = datetime.now()
    default_dmy = today.strftime('%d/%m/%Y')

    do_view = bool(request.args.get('view'))
    filters = {
        'controlling_id': (request.args.get('controlling_id') or '').strip(),
        'ddo_id': (request.args.get('ddo_id') or '').strip(),
        'dept_id': (request.args.get('dept_id') or '').strip(),
        'section_id': (request.args.get('section_id') or '').strip(),
        'from_date': (request.args.get('from_date') or default_dmy).strip(),
        'to_date': (request.args.get('to_date') or default_dmy).strip(),
        'type': (request.args.get('type') or 'Leave').strip(),
    }
    lookups = LeaveAssignmentModel.get_all_filter_lookups(
        controlling_id=filters['controlling_id'],
        ddo_id=filters['ddo_id'],
        empty_children_without_ddo=False,
    )
    rows = LeaveReportModel.get_employee_leave_details_report(filters) if do_view else []
    return render_template(
        'leave/report_employee_leave_details.html',
        lookups=lookups,
        filters=filters,
        rows=rows,
        searched=do_view,
    )


@leave_bp.route('/report/emp_details/pdf')
@permission_required('Employee Leave Details')
def employee_leave_details_pdf():
    today_dmy = datetime.now().strftime('%d/%m/%Y')
    filters = {
        'controlling_id': (request.args.get('controlling_id') or '').strip(),
        'ddo_id': (request.args.get('ddo_id') or '').strip(),
        'dept_id': (request.args.get('dept_id') or '').strip(),
        'section_id': (request.args.get('section_id') or '').strip(),
        'from_date': (request.args.get('from_date') or today_dmy).strip(),
        'to_date': (request.args.get('to_date') or today_dmy).strip(),
        'type': (request.args.get('type') or 'Leave').strip(),
    }
    rows = LeaveReportModel.get_employee_leave_details_report(filters)
    if filters['type'] == 'Balance':
        headers = ['S.No.', 'Emp Code', 'Employee Name', 'Department', 'Designation', 'Leave Type', 'Total Leaves', 'Availed', 'Balance']
        pdf_rows = [
            [
                str(i), r.get('empcode') or '', r.get('empname') or '', r.get('department') or '',
                r.get('designation') or '', r.get('leavetype') or '',
                f"{float(r.get('total_leaves') or 0):.2f}", f"{float(r.get('availed_leaves') or 0):.2f}",
                f"{float(r.get('balance') or 0):.3f}",
            ]
            for i, r in enumerate(rows[:500], 1)
        ]
        ratios = [0.05, 0.09, 0.16, 0.16, 0.14, 0.14, 0.08, 0.08, 0.10]
        title = 'EMPLOYEE LEAVE BALANCE DETAILS'
    else:
        headers = ['S.No.', 'Employee Name', 'Department', 'Leave Type', 'Req Date', 'From Date', 'To Date', 'Days', 'Contact No.', 'Reason']
        pdf_rows = [
            [
                str(i), f"{r.get('empname') or ''} ({r.get('empcode') or ''})", r.get('department') or '',
                r.get('leavetype') or '', r.get('req_date_fmt') or '', r.get('from_fmt') or '',
                r.get('to_fmt') or '', f"{float(r.get('totalleavedays') or 0):.2f}",
                r.get('contactno') or '', (r.get('reasonforleave') or '')[:60],
            ]
            for i, r in enumerate(rows[:500], 1)
        ]
        ratios = [0.04, 0.15, 0.14, 0.12, 0.08, 0.08, 0.08, 0.06, 0.09, 0.16]
        title = 'EMPLOYEE LEAVE DETAILS (APPROVED LEAVE REQUESTS)'

    pdf_buf = generate_crystal_pdf(
        title=title,
        filters_meta=[('Period', f"{filters['from_date']} to {filters['to_date']}"), ('Type', filters['type'])],
        headers=headers,
        rows=pdf_rows or [['-'] + ['No records found.'] + ['-'] * (len(headers) - 2)],
        landscape_mode=True,
        page_size='A4',
        col_width_ratios=ratios,
        signature_labels=['Prepared By', 'Checked By', 'Controlling Officer'],
    )
    resp = make_response(pdf_buf.getvalue())
    resp.headers['Content-Type'] = 'application/pdf'
    resp.headers['Content-Disposition'] = f'inline; filename="Employee_Leave_Details_{filters["type"]}.pdf"'
    return resp


@leave_bp.route('/report/emp_details/excel')
@permission_required('Employee Leave Details')
def employee_leave_details_excel():
    from app.blueprints.budget_reports_pdf import build_styled_excel_bytes
    today_dmy = datetime.now().strftime('%d/%m/%Y')
    filters = {
        'controlling_id': (request.args.get('controlling_id') or '').strip(),
        'ddo_id': (request.args.get('ddo_id') or '').strip(),
        'dept_id': (request.args.get('dept_id') or '').strip(),
        'section_id': (request.args.get('section_id') or '').strip(),
        'from_date': (request.args.get('from_date') or today_dmy).strip(),
        'to_date': (request.args.get('to_date') or today_dmy).strip(),
        'type': (request.args.get('type') or 'Leave').strip(),
    }
    rows = LeaveReportModel.get_employee_leave_details_report(filters)
    if filters['type'] == 'Balance':
        headers = ['S.No.', 'Emp Code', 'Employee Name', 'Department', 'Designation', 'Leave Type', 'Total Leaves', 'Availed', 'Balance']
        xl_rows = [
            [
                i, safe_excel_cell(r.get('empcode') or ''), safe_excel_cell(r.get('empname') or ''),
                safe_excel_cell(r.get('department') or ''), safe_excel_cell(r.get('designation') or ''),
                safe_excel_cell(r.get('leavetype') or ''),
                round(float(r.get('total_leaves') or 0), 2), round(float(r.get('availed_leaves') or 0), 2),
                round(float(r.get('balance') or 0), 3),
            ]
            for i, r in enumerate(rows[:2000], 1)
        ]
        title = 'EMPLOYEE LEAVE BALANCE DETAILS'
    else:
        headers = ['S.No.', 'Employee Name', 'Department', 'Leave Type', 'Req Date', 'From Date', 'To Date', 'Days', 'Contact No.', 'Reason']
        xl_rows = [
            [
                i, safe_excel_cell(f"{r.get('empname') or ''} ({r.get('empcode') or ''})"),
                safe_excel_cell(r.get('department') or ''), safe_excel_cell(r.get('leavetype') or ''),
                safe_excel_cell(r.get('req_date_fmt') or ''), safe_excel_cell(r.get('from_fmt') or ''),
                safe_excel_cell(r.get('to_fmt') or ''), round(float(r.get('totalleavedays') or 0), 2),
                safe_excel_cell(r.get('contactno') or ''), safe_excel_cell((r.get('reasonforleave') or '')[:100]),
            ]
            for i, r in enumerate(rows[:2000], 1)
        ]
        title = 'EMPLOYEE LEAVE DETAILS (APPROVED LEAVE REQUESTS)'

    raw_xl = build_styled_excel_bytes(
        headers=headers,
        rows=xl_rows,
        title=title,
        subtitle=f"Period: {filters['from_date']} to {filters['to_date']} | Type: {filters['type']}",
        sheet_name='Leave Details',
    )
    fname = safe_filename(f"Employee_Leave_Details_{filters['type']}.xlsx", default="Employee_Leave_Details.xlsx", ext=".xlsx")
    resp = make_response(raw_xl)
    resp.headers['Content-Type'] = 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet'
    resp.headers['Content-Disposition'] = f'attachment; filename="{fname}"'
    return resp


@leave_bp.route('/workflow', methods=['GET', 'POST'])
@permission_required(('Leave Work Flow', 'Employee Leave Assignment'))
def leave_workflow():
    user_id = session['user_id']
    if request.method == 'POST':
        emp_id = request.form.get('emp_id')
        approver_id = request.form.get('approver_id')
        if not emp_id or not approver_id:
            flash("Please select both Employee and Reporting Officer.", "warning")
        else:
            try:
                if LeaveConfigModel.update_workflow(emp_id, approver_id, user_id):
                    flash("Workflow updated successfully.", "success")
                else:
                    flash("Failed to update workflow.", "danger")
            except Exception as e:
                current_app.logger.exception("Leave module error"); flash("Unable to complete the requested leave operation. Please verify your inputs and try again.", "danger")
        return redirect(url_for('leave.leave_workflow'))

    approvers = LeaveConfigModel.get_approvers()
    return render_template('leave/leave_workflow.html', approvers=approvers)


# ==============================================================================
# LEAVE MANAGEMENT MODULE ANALYTICS DASHBOARD (Module 75)
# ==============================================================================

@leave_bp.route('/module_dashboard')
def module_dashboard():
    if 'user_id' not in session:
        return redirect(url_for('auth.login'))
    session['current_module_id'] = '75'
    session['ui_mode'] = 'standard'
    years = DB.fetch_all("""
        SELECT DISTINCT YEAR(reqdate) AS yr
        FROM SAL_Leave_Request_Mst
        WHERE reqdate IS NOT NULL AND YEAR(reqdate) >= 2018
        ORDER BY yr DESC
    """)
    leave_types = DB.fetch_all("""
        SELECT pk_leaveid AS id, LTRIM(RTRIM(leavetype)) AS name
        FROM SAL_Leavetype_Mst
        ORDER BY leavetype
    """)
    default_year = int(years[0]['yr']) if years else datetime.now().year
    # If latest year has very few rows vs previous year, still default to latest active year
    return render_template(
        'leave/module_dashboard.html',
        years=[int(y['yr']) for y in years],
        leave_types=leave_types,
        default_year=default_year,
    )


@leave_bp.route('/api/dashboard_stats')
def api_leave_dashboard_stats():
    if 'user_id' not in session:
        return jsonify({'error': 'Unauthorized'}), 401
    from app.cache import data_cache
    from app.security import safe_int, safe_str

    year = safe_int(request.args.get('year'), 0)
    leave_type_id = safe_int(request.args.get('leave_type_id'), 0)
    status = safe_str(request.args.get('status'), 4).upper()

    cache_key = ('leave_dash_v1', year, leave_type_id, status)
    cached, hit = data_cache.get(cache_key)
    if hit:
        return jsonify(cached)

    where = ["r.reqdate IS NOT NULL"]
    params = []
    if year:
        where.append("YEAR(r.reqdate) = ?")
        params.append(year)
    if leave_type_id:
        where.append("r.fk_leaveid = ?")
        params.append(leave_type_id)
    if status in ('A', 'S', 'R'):
        where.append("r.leavestatus = ?")
        params.append(status)
    w_sql = " AND ".join(where)

    # 1. KPI summary
    kpi_row = DB.fetch_one(f"""
        SELECT
            COUNT(*) AS total_req,
            COUNT(DISTINCT r.fk_reqempid) AS unique_emp,
            SUM(CASE WHEN r.leavestatus = 'A' AND ISNULL(r.iscancelled,'N') <> 'Y' THEN 1 ELSE 0 END) AS approved_cnt,
            SUM(CASE WHEN r.leavestatus = 'S' AND ISNULL(r.iscancelled,'N') <> 'Y' THEN 1 ELSE 0 END) AS pending_cnt,
            SUM(CASE WHEN r.leavestatus = 'R' THEN 1 ELSE 0 END) AS rejected_cnt,
            SUM(CASE WHEN ISNULL(r.iscancelled,'N') = 'Y' THEN 1 ELSE 0 END) AS cancelled_cnt,
            SUM(ISNULL(r.totalleavedays, 0)) AS total_days
        FROM SAL_Leave_Request_Mst r
        WHERE {w_sql}
    """, params) or {}

    adj_cnt = DB.fetch_scalar(
        "SELECT COUNT(*) FROM SAL_LeaveAdjustmentRequest_Mst" + (" WHERE YEAR(adjreqdate) = ?" if year else ""),
        [year] if year else None,
    ) or 0
    enc_row = DB.fetch_one(
        "SELECT COUNT(*) AS cnt, ISNULL(SUM(encashedleaves), 0) AS days FROM SAL_Leave_Encashment_Trn" + (" WHERE fk_yearid = ?" if year else ""),
        [year] if year else None,
    ) or {}

    # 2. Monthly trend (1-12 for selected year or across all years)
    m_rows = DB.fetch_all(f"""
        SELECT MONTH(r.reqdate) AS m, COUNT(*) AS cnt, SUM(ISNULL(r.totalleavedays, 0)) AS days
        FROM SAL_Leave_Request_Mst r
        WHERE {w_sql}
        GROUP BY MONTH(r.reqdate)
        ORDER BY m
    """, params)
    m_map = {int(r['m']): (int(r['cnt'] or 0), round(float(r['days'] or 0), 1)) for r in m_rows}
    m_names = ['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec']

    # 3. Year-over-year volume (last 8 years)
    yr_rows = DB.fetch_all("""
        SELECT TOP 8 YEAR(reqdate) AS yr, COUNT(*) AS cnt, SUM(ISNULL(totalleavedays, 0)) AS days
        FROM SAL_Leave_Request_Mst
        WHERE reqdate IS NOT NULL AND YEAR(reqdate) >= 2018
        GROUP BY YEAR(reqdate)
        ORDER BY yr DESC
    """)
    yr_rows = list(reversed(yr_rows))

    # 4. Leave Type breakdown (Top 10)
    lt_rows = DB.fetch_all(f"""
        SELECT TOP 10
            LTRIM(RTRIM(ISNULL(l.leavetype, 'Other'))) AS name,
            COUNT(*) AS cnt,
            SUM(ISNULL(r.totalleavedays, 0)) AS days
        FROM SAL_Leave_Request_Mst r
        LEFT JOIN SAL_Leavetype_Mst l ON r.fk_leaveid = l.pk_leaveid
        WHERE {w_sql}
        GROUP BY l.pk_leaveid, l.leavetype
        ORDER BY cnt DESC
    """, params)

    # 5. Top Departments by Leave Requests & Days
    dept_rows = DB.fetch_all(f"""
        SELECT TOP 12
            LTRIM(RTRIM(ISNULL(d.description, 'Unassigned'))) AS dept_name,
            COUNT(*) AS req_cnt,
            COUNT(DISTINCT r.fk_reqempid) AS emp_cnt,
            SUM(CASE WHEN r.leavestatus = 'A' THEN 1 ELSE 0 END) AS approved_cnt,
            SUM(CASE WHEN r.leavestatus = 'S' THEN 1 ELSE 0 END) AS pending_cnt,
            SUM(ISNULL(r.totalleavedays, 0)) AS total_days
        FROM SAL_Leave_Request_Mst r
        LEFT JOIN SAL_Employee_Mst e ON r.fk_reqempid = e.pk_empid
        LEFT JOIN Department_Mst d ON e.fk_deptid = d.pk_deptid
        WHERE {w_sql}
        GROUP BY d.pk_deptid, d.description
        ORDER BY req_cnt DESC
    """, params)

    total_req = int(kpi_row.get('total_req') or 0)
    approved_cnt = int(kpi_row.get('approved_cnt') or 0)
    pending_cnt = int(kpi_row.get('pending_cnt') or 0)
    rejected_cnt = int(kpi_row.get('rejected_cnt') or 0)
    cancelled_cnt = int(kpi_row.get('cancelled_cnt') or 0)
    app_rate = round((approved_cnt / total_req) * 100, 1) if total_req > 0 else 0.0

    payload = {
        'kpi': {
            'total_req': total_req,
            'unique_emp': int(kpi_row.get('unique_emp') or 0),
            'approved_cnt': approved_cnt,
            'approval_rate': app_rate,
            'pending_cnt': pending_cnt,
            'rejected_cnt': rejected_cnt,
            'total_days': round(float(kpi_row.get('total_days') or 0), 1),
            'adj_cnt': int(adj_cnt),
            'enc_cnt': int(enc_row.get('cnt') or 0),
            'enc_days': round(float(enc_row.get('days') or 0), 1),
        },
        'monthly': {
            'categories': m_names,
            'requests': [m_map.get(i, (0, 0))[0] for i in range(1, 13)],
            'days': [m_map.get(i, (0, 0))[1] for i in range(1, 13)],
        },
        'yearly': {
            'categories': [str(r['yr']) for r in yr_rows],
            'requests': [int(r['cnt'] or 0) for r in yr_rows],
        },
        'status_pie': [
            {'name': 'Approved', 'y': approved_cnt, 'color': '#16a34a'},
            {'name': 'Pending', 'y': pending_cnt, 'color': '#d97706'},
            {'name': 'Rejected', 'y': rejected_cnt, 'color': '#dc2626'},
            {'name': 'Cancelled', 'y': cancelled_cnt, 'color': '#64748b'},
        ],
        'leave_types': {
            'categories': [r['name'] for r in lt_rows],
            'requests': [int(r['cnt'] or 0) for r in lt_rows],
            'days': [round(float(r['days'] or 0), 1) for r in lt_rows],
        },
        'dept_chart': {
            'categories': [r['dept_name'] for r in dept_rows[:10]],
            'requests': [int(r['req_cnt'] or 0) for r in dept_rows[:10]],
            'days': [round(float(r['total_days'] or 0), 1) for r in dept_rows[:10]],
        },
        'dept_table': [
            {
                'dept_name': r['dept_name'],
                'employees': int(r['emp_cnt'] or 0),
                'requests': int(r['req_cnt'] or 0),
                'approved': int(r['approved_cnt'] or 0),
                'pending': int(r['pending_cnt'] or 0),
                'days': round(float(r['total_days'] or 0), 1),
            }
            for r in dept_rows
        ],
    }
    data_cache.set(cache_key, payload, ttl=120)
    return jsonify(payload)
