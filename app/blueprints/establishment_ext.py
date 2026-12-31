"""
Extended Establishment Module (Module 72) Routes for exact live ERP parity.
Covers all 12 missing live Establishment masters, transactions, and reports,
plus OWASP-safe Excel exports and digitized printable Service Book.
"""
import io
import math
from datetime import datetime
from flask import render_template, request, redirect, url_for, session, flash, make_response, jsonify
from app.db import DB
from app.models import NavModel, EmployeeModel
from app.models.establishment_ext import EstablishmentExtModel, SAR_ACTIVITY_TYPES
from app.models.portal_ext import PortalExtModel
from app.security import safe_str, safe_int, safe_excel_cell, safe_filename
from app.utils import get_pagination_range


def _make_pagination(page, total, per_page=15):
    total_pages = max(1, math.ceil(total / per_page)) if total else 1
    return {
        'page': page,
        'per_page': per_page,
        'total': total,
        'total_pages': total_pages,
        'has_prev': page > 1,
        'has_next': page < total_pages,
    }


def _export_excel_rows(title, headers, rows, filename_prefix):
    from openpyxl import Workbook
    from openpyxl.styles import Font, Alignment, Border, Side, PatternFill
    from openpyxl.utils import get_column_letter

    wb = Workbook()
    ws = wb.active
    ws.title = "Report"
    col_cnt = max(1, len(headers))
    ws.merge_cells(start_row=1, start_column=1, end_row=1, end_column=col_cnt)
    ws['A1'] = "CHAUDHARY CHARAN SINGH HARYANA AGRICULTURAL UNIVERSITY, HISAR"
    ws['A1'].font = Font(size=13, bold=True)
    ws['A1'].alignment = Alignment(horizontal="center")

    ws.merge_cells(start_row=2, start_column=1, end_row=2, end_column=col_cnt)
    ws['A2'] = safe_excel_cell(title, 200)
    ws['A2'].font = Font(size=11, bold=True)
    ws['A2'].alignment = Alignment(horizontal="center")

    hdr_fill = PatternFill(start_color="2d5a27", end_color="2d5a27", fill_type="solid")
    hdr_font = Font(color="FFFFFF", bold=True)
    thin = Border(left=Side(style='thin'), right=Side(style='thin'), top=Side(style='thin'), bottom=Side(style='thin'))

    for c_idx, h in enumerate(headers, 1):
        cell = ws.cell(row=4, column=c_idx, value=safe_excel_cell(h, 80))
        cell.fill = hdr_fill
        cell.font = hdr_font
        cell.alignment = Alignment(horizontal="center")
        cell.border = thin
        ws.column_dimensions[get_column_letter(c_idx)].width = 22 if c_idx > 1 else 8

    for r_idx, row in enumerate(rows, 5):
        for c_idx, val in enumerate(row, 1):
            c_val = val if isinstance(val, (int, float)) else safe_excel_cell(val, 400)
            cell = ws.cell(row=r_idx, column=c_idx, value=c_val)
            cell.border = thin

    out = io.BytesIO()
    wb.save(out)
    out.seek(0)
    fname = safe_filename(f"{filename_prefix}_{datetime.now().strftime('%Y%m%d')}.xlsx", default="report.xlsx", ext=".xlsx")
    resp = make_response(out.getvalue())
    resp.headers['Content-Type'] = 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet'
    resp.headers['Content-Disposition'] = f'attachment; filename="{fname}"'
    return resp


def register_establishment_ext_routes(establishment_bp, permission_required):
    # ==========================================================================
    # 1. CHECK LIST MASTER
    # ==========================================================================
    @establishment_bp.route('/checklist_master', methods=['GET', 'POST'])
    @permission_required('Check List Master')
    def checklist_master():
        perm = request.page_perms
        user_id = session['user_id']
        if request.method == 'POST':
            act = (request.form.get('action') or 'SAVE').strip().upper()
            if act == 'RESET':
                return redirect(url_for('establishment.checklist_master'))
            if act == 'DELETE':
                if not perm.get('AllowDelete'):
                    flash("You do not have delete permission.", "danger")
                else:
                    EstablishmentExtModel.delete_checklist(request.form.get('delete_id'))
                    flash("Checklist question deleted successfully.", "success")
                return redirect(url_for('establishment.checklist_master'))
            if not perm.get('AllowAdd') and not perm.get('AllowUpdate'):
                flash("Permission denied.", "danger")
                return redirect(url_for('establishment.checklist_master'))
            try:
                EstablishmentExtModel.save_checklist(request.form, user_id)
                flash("Checklist question saved successfully.", "success")
            except ValueError as ve:
                flash(str(ve), "warning")
            except Exception:
                flash("Unable to save checklist question.", "danger")
            return redirect(url_for('establishment.checklist_master'))

        rows = EstablishmentExtModel.get_checklists()
        edit_id = safe_int(request.args.get('edit_id'), 0)
        edit_data = EstablishmentExtModel.get_checklist_by_id(edit_id) if edit_id else None
        return render_template('establishment/checklist_master.html', rows=rows, edit_data=edit_data, perm=perm)

    # ==========================================================================
    # 2. CREATE COMMITTEE MEMBER
    # ==========================================================================
    @establishment_bp.route('/committee_member', methods=['GET', 'POST'])
    @permission_required('Create Committee Member')
    def committee_member():
        perm = request.page_perms
        user_id = session['user_id']
        if request.method == 'POST':
            act = (request.form.get('action') or 'SAVE').strip().upper()
            if act == 'RESET':
                return redirect(url_for('establishment.committee_member'))
            if act == 'DELETE':
                if not perm.get('AllowDelete'):
                    flash("You do not have delete permission.", "danger")
                else:
                    EstablishmentExtModel.delete_committee(request.form.get('delete_id'))
                    flash("Committee deleted successfully.", "success")
                return redirect(url_for('establishment.committee_member'))
            if not perm.get('AllowAdd') and not perm.get('AllowUpdate'):
                flash("Permission denied.", "danger")
                return redirect(url_for('establishment.committee_member'))
            try:
                EstablishmentExtModel.save_committee(request.form, user_id)
                flash("Committee and members saved successfully.", "success")
            except ValueError as ve:
                flash(str(ve), "warning")
            except Exception:
                flash("Unable to save committee details.", "danger")
            return redirect(url_for('establishment.committee_member'))

        committees = EstablishmentExtModel.get_committees()
        edit_id = safe_int(request.args.get('edit_id'), 0)
        edit_data = EstablishmentExtModel.get_committee_by_id(edit_id) if edit_id else None
        employees = DB.fetch_all("""
            SELECT pk_empid as id, empname + ' | ' + empcode as name
            FROM SAL_Employee_Mst
            WHERE employeeleftstatus = 'N'
            ORDER BY empname
        """)
        return render_template(
            'establishment/committee_member.html',
            committees=committees,
            edit_data=edit_data,
            employees=employees,
            perm=perm,
        )

    # ==========================================================================
    # 3. RECRUITMENT EMPLOYEE IMPORT
    # ==========================================================================
    @establishment_bp.route('/recruitment_employee_import', methods=['GET', 'POST'])
    @permission_required('Recruitment Employee Import')
    def recruitment_employee_import():
        perm = request.page_perms
        lookups = EstablishmentExtModel.get_report_lookups()
        filters = {
            'ddo_id': safe_str(request.args.get('ddo_id'), 30),
            'dept_id': safe_str(request.args.get('dept_id'), 30),
            'desg_id': safe_str(request.args.get('desg_id'), 30),
            'search': safe_str(request.args.get('search'), 100),
        }
        employees = EstablishmentExtModel.get_recent_recruited_employees(
            ddo_id=filters['ddo_id'] or None,
            dept_id=filters['dept_id'] or None,
            desg_id=filters['desg_id'] or None,
            search=filters['search'] or None,
        )
        return render_template(
            'establishment/recruitment_employee_import.html',
            employees=employees,
            lookups=lookups,
            filters=filters,
            perm=perm,
        )

    # ==========================================================================
    # 4. SAR CATEGORY MASTER
    # ==========================================================================
    @establishment_bp.route('/sar_category_master', methods=['GET', 'POST'])
    @permission_required('SAR Category Master')
    def sar_category_master():
        perm = request.page_perms
        if request.method == 'POST':
            act = (request.form.get('action') or 'SAVE').strip().upper()
            if act == 'RESET':
                return redirect(url_for('establishment.sar_category_master'))
            if act == 'DELETE':
                if not perm.get('AllowDelete'):
                    flash("Delete permission denied.", "danger")
                else:
                    EstablishmentExtModel.delete_sar_category(request.form.get('delete_id'))
                    flash("SAR Category deleted.", "success")
                return redirect(url_for('establishment.sar_category_master'))
            if not perm.get('AllowAdd') and not perm.get('AllowUpdate'):
                flash("Permission denied.", "danger")
                return redirect(url_for('establishment.sar_category_master'))
            try:
                EstablishmentExtModel.save_sar_category(request.form)
                flash("SAR Category saved successfully.", "success")
            except ValueError as ve:
                flash(str(ve), "warning")
            except Exception:
                flash("Unable to save SAR Category.", "danger")
            return redirect(url_for('establishment.sar_category_master'))

        categories = EstablishmentExtModel.get_sar_categories()
        edit_id = safe_int(request.args.get('edit_id'), 0)
        edit_data = EstablishmentExtModel.get_sar_category_by_id(edit_id) if edit_id else None
        designations = DB.fetch_all("SELECT pk_desgid as id, designation as name FROM SAL_Designation_Mst ORDER BY designation")
        return render_template(
            'establishment/sar_category_master.html',
            categories=categories,
            edit_data=edit_data,
            designations=designations,
            perm=perm,
        )

    # ==========================================================================
    # 5. SAR ACTIVITY MASTER
    # ==========================================================================
    @establishment_bp.route('/sar_activity_master', methods=['GET', 'POST'])
    @permission_required('SAR Activity Master')
    def sar_activity_master():
        perm = request.page_perms
        if request.method == 'POST':
            act = (request.form.get('action') or 'SAVE').strip().upper()
            if act == 'RESET':
                return redirect(url_for('establishment.sar_activity_master'))
            if act == 'DELETE':
                if not perm.get('AllowDelete'):
                    flash("Delete permission denied.", "danger")
                else:
                    EstablishmentExtModel.delete_sar_activity(request.form.get('delete_id'))
                    flash("SAR Activity deleted.", "success")
                return redirect(url_for('establishment.sar_activity_master'))
            if not perm.get('AllowAdd') and not perm.get('AllowUpdate'):
                flash("Permission denied.", "danger")
                return redirect(url_for('establishment.sar_activity_master'))
            try:
                EstablishmentExtModel.save_sar_activity(request.form)
                flash("SAR Activity saved successfully.", "success")
            except ValueError as ve:
                flash(str(ve), "warning")
            except Exception:
                flash("Unable to save SAR Activity.", "danger")
            return redirect(url_for('establishment.sar_activity_master'))

        rows = EstablishmentExtModel.get_sar_activities()
        categories = DB.fetch_all("SELECT pk_categoryid as id, description as name FROM SAR_Category_Mst ORDER BY description")
        edit_id = safe_int(request.args.get('edit_id'), 0)
        edit_data = EstablishmentExtModel.get_sar_activity_by_id(edit_id) if edit_id else None
        return render_template(
            'establishment/sar_activity_master.html',
            rows=rows,
            categories=categories,
            act_types=SAR_ACTIVITY_TYPES,
            edit_data=edit_data,
            perm=perm,
        )

    # ==========================================================================
    # 6. SAR GRADE MASTER
    # ==========================================================================
    @establishment_bp.route('/sar_grade_master', methods=['GET', 'POST'])
    @permission_required('SAR Grade Master')
    def sar_grade_master():
        perm = request.page_perms
        if request.method == 'POST':
            act = (request.form.get('action') or 'SAVE').strip().upper()
            if act == 'RESET':
                return redirect(url_for('establishment.sar_grade_master'))
            if act == 'DELETE':
                if not perm.get('AllowDelete'):
                    flash("Delete permission denied.", "danger")
                else:
                    EstablishmentExtModel.delete_sar_grade(request.form.get('delete_id'))
                    flash("SAR Grade deleted.", "success")
                return redirect(url_for('establishment.sar_grade_master'))
            if not perm.get('AllowAdd') and not perm.get('AllowUpdate'):
                flash("Permission denied.", "danger")
                return redirect(url_for('establishment.sar_grade_master'))
            try:
                EstablishmentExtModel.save_sar_grade(request.form)
                flash("SAR Grade saved successfully.", "success")
            except ValueError as ve:
                flash(str(ve), "warning")
            except Exception:
                flash("Unable to save SAR Grade.", "danger")
            return redirect(url_for('establishment.sar_grade_master'))

        rows = EstablishmentExtModel.get_sar_grades()
        edit_id = safe_int(request.args.get('edit_id'), 0)
        edit_data = EstablishmentExtModel.get_sar_grade_by_id(edit_id) if edit_id else None
        return render_template('establishment/sar_grade_master.html', rows=rows, edit_data=edit_data, perm=perm)

    # ==========================================================================
    # ==========================================================================
    # 7. SAR EMPLOYEE MASTER
    # ==========================================================================
    @establishment_bp.route('/sar_employee_master', methods=['GET', 'POST'])
    @permission_required('SAR Employee Master')
    def sar_employee_master():
        perm = request.page_perms
        user_id = session['user_id']
        if request.method == 'POST':
            act = (request.form.get('action') or 'SAVE').strip().upper()
            if act == 'RESET':
                return redirect(url_for('establishment.sar_employee_master'))
            redir_ddo = safe_str(request.form.get('fk_ddoid') or request.form.get('ret_ddo'), 30)
            redir_fin = safe_str(request.form.get('fk_finid') or request.form.get('ret_fin'), 20)
            redir_cat = safe_str(request.form.get('fk_categoryid') or request.form.get('ret_cat'), 10)
            if act == 'DELETE':
                if not perm.get('AllowDelete'):
                    flash("Delete permission denied.", "danger")
                else:
                    EstablishmentExtModel.delete_sar_employee(request.form.get('delete_id'))
                    flash("SAR Employee mapping deleted.", "success")
                return redirect(url_for('establishment.sar_employee_master', ddo_id=redir_ddo, fin_id=redir_fin, cat_id=redir_cat))
            if not perm.get('AllowAdd') and not perm.get('AllowUpdate'):
                flash("Permission denied.", "danger")
                return redirect(url_for('establishment.sar_employee_master', ddo_id=redir_ddo, fin_id=redir_fin, cat_id=redir_cat))
            try:
                EstablishmentExtModel.save_sar_employee(request.form, user_id)
                flash("SAR Employee Master saved successfully.", "success")
            except ValueError as ve:
                flash(str(ve), "warning")
            except Exception:
                flash("Unable to save SAR Employee mapping.", "danger")
            return redirect(url_for('establishment.sar_employee_master', ddo_id=redir_ddo, fin_id=redir_fin, cat_id=redir_cat))

        ddos = DB.fetch_all("""
            SELECT pk_ddoid as id,
                   CASE WHEN ISNULL(Code, '') <> '' THEN '[ ' + Code + ' ] ' + Description ELSE Description END as name
            FROM DDO_Mst
            ORDER BY Code, Description
        """)
        fin_years = DB.fetch_all("""
            SELECT pk_finid as id,
                   CAST(YEAR(date1) AS VARCHAR) + ' -- ' + CAST(YEAR(date2) AS VARCHAR) as name,
                   ISNULL(active, 'N') as active
            FROM SAL_Financial_Year
            ORDER BY date1 ASC
        """)
        default_fin = next((fy['id'] for fy in fin_years if str(fy.get('active')).upper() == 'Y'), '')
        if not default_fin and fin_years:
            default_fin = fin_years[-1]['id']
        default_ddo = 'VC-37'
        sel_loc = (session.get('selected_loc') or '').strip()
        if sel_loc:
            loc_ddo = DB.fetch_scalar("SELECT TOP 1 fk_ddoid FROM DDO_Loc_Mapping WHERE fk_locid = ?", [sel_loc])
            if loc_ddo:
                default_ddo = str(loc_ddo).strip()

        edit_id = safe_int(request.args.get('edit_id'), 0)
        edit_data = EstablishmentExtModel.get_sar_employee_by_id(edit_id) if edit_id else None

        sel_ddo = safe_str(request.args.get('ddo_id'), 30) or (str(edit_data['fk_ddoid']) if edit_data and edit_data.get('fk_ddoid') else default_ddo)
        sel_fin = safe_str(request.args.get('fin_id'), 20) or (str(edit_data['fk_finid']) if edit_data and edit_data.get('fk_finid') else default_fin)
        sel_cat = safe_str(request.args.get('cat_id'), 10) or (str(edit_data['fk_categoryid']) if edit_data and edit_data.get('fk_categoryid') else '')
        page = safe_int(request.args.get('page'), 1, 1, 1000)

        rows, total = EstablishmentExtModel.get_sar_employees(
            ddo_id=sel_ddo or None, fin_id=sel_fin or None, cat_id=sel_cat or None,
            page=page, per_page=10
        )
        pagination = _make_pagination(page, total, 10)
        page_range = get_pagination_range(pagination['page'], pagination['total_pages'])

        categories = DB.fetch_all("SELECT pk_categoryid as id, description as name FROM SAR_Category_Mst ORDER BY description")
        ddo_employees = EstablishmentExtModel.get_sar_ddo_employees(
            ddo_id=sel_ddo, cat_id=sel_cat,
            include_emp_id=edit_data['fk_empid'] if edit_data else None,
        )
        officers = EstablishmentExtModel.get_all_sar_officers()
        return render_template(
            'establishment/sar_employee_master.html',
            rows=rows,
            pagination=pagination,
            page_range=page_range,
            edit_data=edit_data,
            ddos=ddos,
            fin_years=fin_years,
            categories=categories,
            ddo_employees=ddo_employees,
            officers=officers,
            sel_ddo=sel_ddo,
            sel_fin=sel_fin,
            sel_cat=sel_cat,
            perm=perm,
        )

    @establishment_bp.route('/api/employee_meta/<emp_id>')
    def api_employee_meta(emp_id):
        eid = safe_str(emp_id, 30)
        row = DB.fetch_one("""
            SELECT E.pk_empid, E.empcode, E.empname,
                   E.fk_controllingid, E.fk_ddoid, E.fk_deptid, E.fk_desgid,
                   DS.designation, DC.description as desg_category, SEC.description as section_name,
                   DP.description as department, DDO.Description as ddo_name,
                   CTRL.description as ctrl_name,
                   CONVERT(varchar, O.dateofbirth, 103) as dob_fmt,
                   CONVERT(varchar, O.dateofretirement, 103) as dor_fmt,
                   CONVERT(varchar, O.dateofbirth, 106) as dob_mon,
                   CONVERT(varchar, O.dateofretirement, 106) as dor_mon
            FROM SAL_Employee_Mst E
            LEFT JOIN SAL_EmployeeOther_Details O ON E.pk_empid = O.fk_empid
            LEFT JOIN SAL_Designation_Mst DS ON E.fk_desgid = DS.pk_desgid
            LEFT JOIN SAL_DesignationCat_Mst DC ON DS.fk_desgcat = DC.pk_desgcat
            LEFT JOIN SAL_Section_Mst SEC ON E.fk_sectionid = SEC.pk_sectionid
            LEFT JOIN Department_Mst DP ON E.fk_deptid = DP.pk_deptid
            LEFT JOIN DDO_Mst DDO ON E.fk_ddoid = DDO.pk_ddoid
            LEFT JOIN Sal_ControllingOffice_Mst CTRL ON E.fk_controllingid = CTRL.pk_Controllid
            WHERE E.pk_empid = ?
        """, [eid])
        return jsonify(row or {})

    @establishment_bp.route('/api/checklist_employees')
    def api_checklist_employees():
        q = safe_str(request.args.get('q'), 250)
        ctrl_id = safe_str(request.args.get('ctrl_id'), 30)
        ddo_id = safe_str(request.args.get('ddo_id'), 30)
        dept_id = safe_str(request.args.get('dept_id'), 30)
        desg_id = safe_str(request.args.get('desg_id'), 30)
        rows = EstablishmentExtModel.search_checklist_employees(
            q=q, ctrl_id=ctrl_id, ddo_id=ddo_id, dept_id=dept_id, desg_id=desg_id
        )
        return jsonify(rows)

    # ==========================================================================
    # 8. CHECK LIST DETAILS
    # ==========================================================================
    @establishment_bp.route('/checklist_details', methods=['GET', 'POST'])
    @permission_required('Check List Details')
    def checklist_details():
        perm = request.page_perms
        user_id = session['user_id']
        emp_id = safe_str(request.form.get('fk_empid') or request.args.get('emp_id'), 30)
        q_filter = safe_str(request.form.get('q') or request.args.get('q'), 250)

        if request.method == 'POST':
            act = (request.form.get('action') or 'SAVE').strip().upper()
            if act == 'RESET':
                return redirect(url_for('establishment.checklist_details'))
            if act == 'DELETE':
                if not perm.get('AllowDelete'):
                    flash("Permission denied.", "danger")
                else:
                    del_id = safe_int(request.form.get('del_id'))
                    EstablishmentExtModel.delete_employee_checklist(del_id)
                    flash("Record Deleted Successfully.", "success")
                return redirect(url_for('establishment.checklist_details', emp_id=emp_id, view=1, q=q_filter))
            if not perm.get('AllowAdd') and not perm.get('AllowUpdate'):
                flash("Permission denied.", "danger")
                return redirect(url_for('establishment.checklist_details', emp_id=emp_id, view=1, q=q_filter))
            try:
                EstablishmentExtModel.save_employee_checklist(request.form, user_id)
                flash("Record Saved Successfully.", "success")
            except ValueError as ve:
                flash(str(ve), "warning")
            except Exception:
                flash("Unable to save employee checklist.", "danger")
            return redirect(url_for('establishment.checklist_details', emp_id=emp_id, view=1, q=q_filter))

        view_clicked = (request.args.get('view') == '1') and bool(emp_id)
        lookups = EstablishmentExtModel.get_checklist_lookups()
        emp_info = EstablishmentExtModel.get_checklist_employee_info(emp_id) if emp_id else None
        mst, items = EstablishmentExtModel.get_employee_checklist(emp_id) if view_clicked else (None, [])
        saved_list = EstablishmentExtModel.get_saved_checklists(emp_id) if view_clicked else []

        sel_ctrl = safe_str(request.args.get('ctrl_id') or (emp_info.get('fk_controllingid') if emp_info else ''), 30)
        sel_ddo = safe_str(request.args.get('ddo_id') or (emp_info.get('fk_ddoid') if emp_info else ''), 30)
        sel_dept = safe_str(request.args.get('dept_id') or (emp_info.get('fk_deptid') if emp_info else ''), 30)
        sel_desg = safe_str(request.args.get('desg_id') or (emp_info.get('fk_desgid') if emp_info else ''), 30)

        return render_template(
            'establishment/checklist_details.html',
            emp_id=emp_id,
            q_filter=q_filter,
            view_clicked=view_clicked,
            emp_info=emp_info,
            mst=mst,
            items=items,
            saved_list=saved_list,
            employees=lookups['employees'],
            controlling_offices=lookups['controlling_offices'],
            ddos=lookups['ddos'],
            departments=lookups['departments'],
            designations=lookups['designations'],
            sel_ctrl=sel_ctrl,
            sel_ddo=sel_ddo,
            sel_dept=sel_dept,
            sel_desg=sel_desg,
            perm=perm,
        )

    # ==========================================================================
    # 9. EMPLOYEE SERVICE BOOK REPORT
    # ==========================================================================
    @establishment_bp.route('/report/service_book', methods=['GET'])
    @permission_required('Employee Service Book Report')
    def report_service_book():
        from flask import make_response
        from app.report_engine import generate_crystal_pdf, generate_service_book_pdf
        perm = request.page_perms
        lookups = EstablishmentExtModel.get_report_lookups()
        view_emp_id = safe_str(request.args.get('view_emp_id'), 30)
        if view_emp_id:
            sb = PortalExtModel.get_service_book_data(view_emp_id)
            if (request.args.get('export') or '').lower() == 'pdf':
                buf = generate_service_book_pdf(sb)
                resp = make_response(buf.getvalue())
                resp.headers['Content-Type'] = 'application/pdf'
                sb_fname = safe_filename(f"ServiceBook_{view_emp_id}.pdf", default="ServiceBook.pdf", ext=".pdf")
                resp.headers['Content-Disposition'] = f'inline; filename="{sb_fname}"'
                return resp
            return render_template('establishment/report_service_book_view.html', sb=sb, view_emp_id=view_emp_id, perm=perm)

        filters = {
            'emp_code': safe_str(request.args.get('emp_code'), 25),
            'manual_code': safe_str(request.args.get('manual_code'), 50),
            'emp_name': safe_str(request.args.get('emp_name'), 255),
            'ctrl_id': safe_str(request.args.get('ctrl_id'), 30),
            'ddo_id': safe_str(request.args.get('ddo_id'), 30),
            'loc_id': safe_str(request.args.get('loc_id'), 30),
            'dept_id': safe_str(request.args.get('dept_id'), 30),
            'desg_id': safe_str(request.args.get('desg_id'), 30),
            'nature_id': safe_str(request.args.get('nature_id'), 30),
            'city_id': safe_str(request.args.get('city_id'), 30),
            'sort1': safe_str(request.args.get('sort1') or 'fk_locid', 20),
            'sort2': safe_str(request.args.get('sort2') or 'empcode', 20),
            'report_type': safe_str(request.args.get('report_type') or 'Service Book Details', 40),
        }
        has_search = any(request.args.get(k) for k in ('view', 'emp_code', 'manual_code', 'emp_name', 'ctrl_id', 'ddo_id', 'loc_id', 'dept_id', 'desg_id', 'nature_id', 'city_id', 'export'))
        rows = EstablishmentExtModel.search_service_book_employees(filters) if has_search else []

        export_fmt = (request.args.get('export') or '').lower()
        if export_fmt == 'pdf':
            if not has_search:
                rows = EstablishmentExtModel.search_service_book_employees(filters)
            hdrs = ['S.No.', 'Emp Code', 'Manual Code', 'Employee Name', 'Designation', 'Department', 'DDO', 'DOJ', 'DOR', 'Basic Pay']
            prows = [
                [i + 1, r['empcode'], r['manualempcode'] or '-', r['empname'], r['designation'] or '-',
                 r['department'] or '-', r['ddo_name'] or '-', r['doj_fmt'] or '-', r['dor_fmt'] or '-',
                 f"{float(r['curbasic'] or 0):,.2f}"]
                for i, r in enumerate(rows)
            ]
            buf = generate_crystal_pdf(
                title='EMPLOYEE SERVICE BOOK REPORT',
                subtitle='CCS HAU Establishment — Employee Service Book Roster',
                filters_meta={'Report Type': filters['report_type'], 'Matching Employees': len(prows)},
                headers=hdrs,
                rows=prows,
                landscape_mode=True,
                right_align_cols={9},
                signature_labels=['Prepared By', 'Verified By', 'Controlling Officer'],
            )
            resp = make_response(buf.getvalue())
            resp.headers['Content-Type'] = 'application/pdf'
            resp.headers['Content-Disposition'] = 'inline; filename="Employee_Service_Book_Report.pdf"'
            return resp

        if export_fmt == 'excel' and rows:
            hdrs = ["S.No.", "Emp Code", "Manual Code", "Employee Name", "Designation", "Department", "DDO", "Location", "Nature", "DOB", "DOJ", "DOR", "Basic Pay"]
            xrows = [
                [i + 1, r['empcode'], r['manualempcode'] or '-', r['empname'], r['designation'] or '-',
                 r['department'] or '-', r['ddo_name'] or '-', r['location_name'] or '-',
                 r['nature_type'] or '-', r['dob_fmt'] or '-', r['doj_fmt'] or '-', r['dor_fmt'] or '-',
                 float(r['curbasic'] or 0)]
                for i, r in enumerate(rows)
            ]
            return _export_excel_rows("Employee Service Book Roster Report", hdrs, xrows, "Service_Book_Roster")

        return render_template(
            'establishment/report_service_book.html',
            lookups=lookups,
            filters=filters,
            rows=rows,
            has_search=has_search,
            perm=perm,
        )

    # ==========================================================================
    # 10. ESTABLISHMENT OFFICE-WISE REPORT (Exact Live Submitted PDF Format)
    # ==========================================================================
    def _build_office_wise_pdf(rows):
        import io
        import os
        from collections import OrderedDict
        from datetime import datetime
        from xml.sax.saxutils import escape
        from reportlab.lib import colors
        from reportlab.lib.enums import TA_CENTER, TA_LEFT, TA_RIGHT
        from reportlab.lib.pagesizes import A4
        from reportlab.lib.styles import ParagraphStyle
        from reportlab.platypus import (
            BaseDocTemplate, Frame, NextPageTemplate, PageBreak, PageTemplate,
            Paragraph, Table, TableStyle,
        )

        buf = io.BytesIO()
        page_w, page_h = A4  # 595.27 x 841.89 pt
        margin_lr = 16
        margin_bottom = 38
        usable_w = page_w - 2 * margin_lr  # 563.27 pt

        # Group rows by Office / DDO name preserving SQL order
        grouped = OrderedDict()
        for r in rows:
            office = (r.get('ddo_name') or 'Unassigned Office').strip()
            grouped.setdefault(office, []).append(r)

        now = datetime.now()
        date_str = now.strftime('%d/%m/%Y')
        time_str = now.strftime('%I:%M:%S%p').lstrip('0')
        logo_path = os.path.join(os.getcwd(), 'app', 'static', 'images', 'logo.png')

        # Track active office name during build so onPage header draws the exact office on every page
        state = {'office': next(iter(grouped.keys()), '')}

        class _SetOffice(Table):
            pass

        from reportlab.platypus import Flowable

        class _OfficeMarker(Flowable):
            def __init__(self, office_name):
                super().__init__()
                self.office_name = office_name
                self.width = 0
                self.height = 0

            def draw(self):
                state['office'] = self.office_name

        def _draw_page(canvas, doc, is_first_page=False):
            canvas.saveState()
            if is_first_page:
                # Top-left CCS HAU circular logo
                if os.path.exists(logo_path):
                    try:
                        canvas.drawImage(
                            logo_path, 22, page_h - 82, width=58, height=58,
                            preserveAspectRatio=True, mask='auto',
                        )
                    except Exception:
                        pass
                # Centered University Title
                canvas.setFont('Helvetica-Bold', 11)
                canvas.setFillColor(colors.black)
                canvas.drawCentredString(page_w / 2.0 + 10, page_h - 46, 'CHAUDHARY CHARAN SINGH HARYANA AGRICULTURAL')
                canvas.drawCentredString(page_w / 2.0 + 10, page_h - 60, 'UNIVERSITY, HISAR')

                # Top-right Date & Time
                canvas.setFont('Helvetica-Bold', 7.5)
                canvas.drawRightString(page_w - 64, page_h - 36, 'Date :')
                canvas.drawRightString(page_w - 64, page_h - 48, 'Time :')
                canvas.setFont('Helvetica', 7.5)
                canvas.drawString(page_w - 60, page_h - 36, date_str)
                canvas.drawString(page_w - 60, page_h - 48, time_str)

                # Group Sub-header on Page 1
                canvas.setFont('Helvetica-Bold', 9.5)
                canvas.drawCentredString(page_w / 2.0, page_h - 102, f"Name Of Office : {state['office']}")
            else:
                # Group Sub-header on subsequent pages (no university banner, exact match to live PDF)
                canvas.setFont('Helvetica-Bold', 9.5)
                canvas.setFillColor(colors.black)
                canvas.drawCentredString(page_w / 2.0, page_h - 34, f"Name Of Office : {state['office']}")

            # Plain centered page number at bottom
            canvas.setFont('Helvetica', 8.5)
            canvas.setFillColor(colors.black)
            canvas.drawCentredString(page_w / 2.0 + 16, 24, str(doc.page))
            canvas.restoreState()

        doc = BaseDocTemplate(
            buf, pagesize=A4,
            leftMargin=margin_lr, rightMargin=margin_lr,
            topMargin=110, bottomMargin=margin_bottom,
            title='Establishment Office-Wise Report',
        )
        frame_first = Frame(margin_lr, margin_bottom, usable_w, page_h - 110 - margin_bottom,
                            leftPadding=0, rightPadding=0, topPadding=0, bottomPadding=0, id='first')
        frame_later = Frame(margin_lr, margin_bottom, usable_w, page_h - 44 - margin_bottom,
                            leftPadding=0, rightPadding=0, topPadding=0, bottomPadding=0, id='later')
        doc.addPageTemplates([
            PageTemplate(id='First', frames=[frame_first], onPage=lambda c, d: _draw_page(c, d, True)),
            PageTemplate(id='Later', frames=[frame_later], onPage=lambda c, d: _draw_page(c, d, False)),
        ])

        hdr_style = ParagraphStyle(
            'OffHdr', fontName='Helvetica-Bold', fontSize=7.3, leading=9.0,
            textColor=colors.black, alignment=TA_LEFT,
        )
        hdr_sno_style = ParagraphStyle(
            'OffHdrSno', parent=hdr_style, alignment=TA_RIGHT,
        )
        cell_style = ParagraphStyle(
            'OffCell', fontName='Helvetica', fontSize=7.3, leading=9.3,
            textColor=colors.black, alignment=TA_LEFT,
        )
        cell_sno_style = ParagraphStyle(
            'OffCellSno', parent=cell_style, alignment=TA_RIGHT,
        )

        # 11 exact columns summing to usable_w (~563 pt)
        col_widths = [23, 52, 50, 35, 58, 66, 65, 58, 52, 52, 52]
        headers = [
            Paragraph('S. No.', hdr_sno_style),
            Paragraph('Head<br/>Description', hdr_style),
            Paragraph('Type of<br/>Scheme / Plan /<br/>Non Plan /<br/>Other Agency /<br/>ICAR / KVI', hdr_style),
            Paragraph('Budget<br/>Head', hdr_style),
            Paragraph('Name of<br/>Employee', hdr_style),
            Paragraph('Designation of<br/>the Sanction<br/>Post', hdr_style),
            Paragraph('Department', hdr_style),
            Paragraph('Location', hdr_style),
            Paragraph('Date of<br/>Birth', hdr_style),
            Paragraph('Date of<br/>Joining', hdr_style),
            Paragraph('Category -<br/>GEN / OBC<br/>/ SC / ST', hdr_style),
        ]

        story = [NextPageTemplate('Later')]
        offices = list(grouped.items())
        for idx_o, (office_name, office_rows) in enumerate(offices):
            if idx_o > 0:
                story.append(_OfficeMarker(office_name))
                story.append(PageBreak())
            else:
                state['office'] = office_name

            table_data = [headers]
            for s_no, r in enumerate(office_rows, 1):
                table_data.append([
                    Paragraph(str(s_no), cell_sno_style),
                    Paragraph(escape(r.get('head_description') or ''), cell_style),
                    Paragraph(escape(r.get('scheme_type') or ''), cell_style),
                    Paragraph(escape(r.get('budget_head') or ''), cell_style),
                    Paragraph(escape(r.get('empname') or ''), cell_style),
                    Paragraph(escape(r.get('designation') or ''), cell_style),
                    Paragraph(escape(r.get('department') or ''), cell_style),
                    Paragraph(escape(r.get('location_name') or ''), cell_style),
                    Paragraph(escape(r.get('dob_fmt') or ''), cell_style),
                    Paragraph(escape(r.get('doj_fmt') or ''), cell_style),
                    Paragraph(escape(r.get('category_name') or ''), cell_style),
                ])

            t = Table(table_data, colWidths=col_widths, repeatRows=1)
            style_cmds = [
                ('VALIGN', (0, 0), (-1, -1), 'TOP'),
                ('LEFTPADDING', (0, 0), (-1, -1), 2.5),
                ('RIGHTPADDING', (0, 0), (-1, -1), 2.5),
                ('TOPPADDING', (0, 0), (-1, 0), 2),
                ('BOTTOMPADDING', (0, 0), (-1, 0), 6),
                ('TOPPADDING', (0, 1), (-1, -1), 4),
                ('BOTTOMPADDING', (0, 1), (-1, -1), 22),
                # Dotted divider below column header row
                ('LINEBELOW', (0, 0), (-1, 0), 0.7, colors.HexColor('#444444'), 1, (1.0, 2.5)),
                # Dotted divider below every employee row
                ('LINEBELOW', (0, 1), (-1, -1), 0.65, colors.HexColor('#555555'), 1, (1.0, 2.5)),
            ]
            t.setStyle(TableStyle(style_cmds))
            story.append(t)

        doc.build(story)
        buf.seek(0)
        return buf

    @establishment_bp.route('/report/office_wise', methods=['GET'])
    @permission_required('Establishment OfficeWise Report')
    def report_office_wise():
        from flask import make_response
        perm = request.page_perms
        ddos = EstablishmentExtModel.get_office_wise_ddos()
        has_query = bool(request.args)
        default_ddo = '' if has_query else EstablishmentExtModel.get_default_ddo_for_location(session.get('selected_loc'))
        filters = {
            'emp_code': safe_str(request.args.get('emp_code'), 25),
            'manual_code': safe_str(request.args.get('manual_code'), 50),
            'emp_name': safe_str(request.args.get('emp_name'), 255),
            'ddo_id': safe_str(request.args.get('ddo_id'), 30) if has_query else default_ddo,
        }

        export_fmt = (request.args.get('export') or '').lower()
        msg = ''
        if export_fmt in ('pdf', 'excel'):
            rows = EstablishmentExtModel.get_office_wise_report(filters)
            if not rows:
                msg = 'No record found!'
            elif export_fmt == 'pdf':
                buf = _build_office_wise_pdf(rows)
                resp = make_response(buf.getvalue())
                resp.headers['Content-Type'] = 'application/pdf'
                resp.headers['Content-Disposition'] = 'inline; filename="Establishment_OfficeWise_Report.pdf"'
                return resp
            elif export_fmt == 'excel':
                hdrs = [
                    'S. No.', 'Name Of Office', 'Head Description',
                    'Type of Scheme/Plan/Non Plan/Other Agency/ICAR/KVI',
                    'Budget Head', 'Name of Employee', 'Designation of the Sanction Post',
                    'Department', 'Location', 'Date of Birth', 'Date of Joining',
                    'Category - GEN /OBC /SC / ST',
                ]
                xrows = [
                    [
                        i + 1, r['ddo_name'], r['head_description'], r['scheme_type'],
                        r['budget_head'], r['empname'], r['designation'], r['department'],
                        r['location_name'], r['dob_fmt'], r['doj_fmt'], r['category_name'],
                    ]
                    for i, r in enumerate(rows)
                ]
                return _export_excel_rows('Establishment Office-Wise Report', hdrs, xrows, 'Establishment_OfficeWise_Report')

        return render_template(
            'establishment/report_office_wise.html',
            ddos=ddos,
            filters=filters,
            msg=msg,
            perm=perm,
        )

    # ==========================================================================
    # 11. ORGANISATION DATA
    # ==========================================================================
    @establishment_bp.route('/report/organisation_data', methods=['GET'])
    @permission_required('Organisation Data')
    def report_organisation_data():
        from flask import make_response
        from app.report_engine import generate_crystal_pdf
        perm = request.page_perms
        lookups = EstablishmentExtModel.get_report_lookups()
        filters = {
            'ctrl_id': safe_str(request.args.get('ctrl_id'), 30),
            'ddo_id': safe_str(request.args.get('ddo_id'), 30),
            'dept_id': safe_str(request.args.get('dept_id'), 30),
            'q': safe_str(request.args.get('q'), 100),
        }
        rows, totals = EstablishmentExtModel.get_organisation_data(filters)

        export_fmt = (request.args.get('export') or '').lower()
        if export_fmt == 'pdf':
            hdrs = ['Controlling Office', 'DDO', 'Department', 'Section', 'Specialization', 'Employee Code', 'Employee']
            prows = [
                [r['ctrl_office'], r['ddo_name'], r['department'], r['section_name'],
                 r['specialization'], r['empcode'], r['employee_label']]
                for r in rows
            ]
            buf = generate_crystal_pdf(
                title='ORGANISATION DATA',
                subtitle='CCS HAU Organisational Hierarchy & Employee Posting Directory',
                filters_meta={'Controlling Offices': totals['offices'], 'Departments': totals['depts'], 'Total Employees': totals['total_emp']},
                headers=hdrs,
                rows=prows,
                landscape_mode=True,
                signature_labels=['Prepared By', 'Verified By', 'Registrar'],
            )
            resp = make_response(buf.getvalue())
            resp.headers['Content-Type'] = 'application/pdf'
            resp.headers['Content-Disposition'] = 'inline; filename="Organisation_Data.pdf"'
            return resp

        if export_fmt == 'excel':
            hdrs = ["Controlling Office", "DDO", "Department", "Section", "Specialization", "Employee Code", "Employee"]
            xrows = [
                [r['ctrl_office'], r['ddo_name'], r['department'], r['section_name'],
                 r['specialization'], r['empcode'], r['employee_label']]
                for r in rows
            ]
            return _export_excel_rows("CCS HAU Organisation Data", hdrs, xrows, "Organisation_Data")

        return render_template(
            'establishment/report_organisation_data.html',
            rows=rows,
            totals=totals,
            lookups=lookups,
            filters=filters,
            perm=perm,
        )

    # ==========================================================================
    # 12. GENERATE SENIORITY LIST / PROBATION PERIOD COMPLETE
    # ==========================================================================
    @establishment_bp.route('/api/seniority_ddos/<ctrl_id>')
    def api_seniority_ddos(ctrl_id):
        from flask import jsonify
        return jsonify(EstablishmentExtModel.get_seniority_ddos_by_ctrl(safe_str(ctrl_id, 30)))

    @establishment_bp.route('/api/seniority_depts/<ddo_id>')
    def api_seniority_depts(ddo_id):
        from flask import jsonify
        return jsonify(EstablishmentExtModel.get_seniority_depts_by_ddo(safe_str(ddo_id, 30)))

    @establishment_bp.route('/report/seniority_list', methods=['GET'])
    @permission_required('Generate Seniority List')
    def report_seniority_list():
        from flask import make_response
        from app.report_engine import generate_crystal_pdf
        from app.blueprints.establishment import _paginate_list
        perm = request.page_perms
        lookups = EstablishmentExtModel.get_report_lookups()

        raw_rt = safe_str(request.args.get('report_type'), 20).upper()
        if raw_rt not in ('PP', 'DE'):
            raw_rt = ''
        raw_det = safe_str(request.args.get('dept_exam_type'), 10).upper()
        if raw_det not in ('C', 'NC'):
            raw_det = ''

        filters = {
            'ctrl_id': safe_str(request.args.get('ctrl_id'), 30),
            'ddo_id': safe_str(request.args.get('ddo_id'), 30),
            'dept_id': safe_str(request.args.get('dept_id'), 30),
            'desg_id': safe_str(request.args.get('desg_id'), 30),
            'from_date': safe_str(request.args.get('from_date'), 20),
            'to_date': safe_str(request.args.get('to_date'), 20),
            'report_type': raw_rt,
            'dept_exam_type': raw_det,
        }
        searched = (request.args.get('searched') == '1') or bool(raw_rt)
        show_all = (request.args.get('show_all') == '1')
        page = safe_int(request.args.get('page'), 1, 1)

        # Cascading dropdown options matching live Controlling Office -> DDO -> Department
        ddos = EstablishmentExtModel.get_seniority_ddos_by_ctrl(filters['ctrl_id']) if filters['ctrl_id'] else []
        depts = EstablishmentExtModel.get_seniority_depts_by_ddo(filters['ddo_id']) if filters['ddo_id'] else []

        all_rows = []
        msg = ''
        if searched:
            if not raw_rt:
                msg = 'Please select Report Type.'
            elif raw_rt == 'DE' and not raw_det:
                msg = 'Please select Departmental Exam (Clear / Non Clear).'
            else:
                all_rows = EstablishmentExtModel.get_seniority_list(filters)
                if not all_rows:
                    msg = 'No record found!'

        rt_label = 'Probation Period Completed' if raw_rt == 'PP' else (
            f"Departmental Exam ({'Clear' if raw_det == 'C' else 'Non Clear'})" if raw_rt == 'DE' else 'Probation Period Complete'
        )

        export_fmt = (request.args.get('export') or '').lower()
        if export_fmt == 'pdf' and all_rows:
            hdrs = ['S. No.', 'Employee Code', 'Name', 'Designation', 'Department', 'Level']
            prows = [
                [r['sr_no'], r['empcode'], r['empname'], r['designation'], r['department'], r['level_type']]
                for r in all_rows
            ]
            buf = generate_crystal_pdf(
                title=rt_label.upper(),
                subtitle='CHAUDHARY CHARAN SINGH HARYANA AGRICULTURAL UNIVERSITY, HISAR',
                filters_meta={
                    'Report Type': rt_label,
                    'From Date': filters['from_date'] or 'All',
                    'To Date': filters['to_date'] or 'All',
                    'Total Records': len(prows),
                },
                headers=hdrs,
                rows=prows,
                landscape_mode=False,
                col_width_ratios=[0.08, 0.14, 0.22, 0.22, 0.22, 0.12],
                signature_labels=[],
            )
            resp = make_response(buf.getvalue())
            resp.headers['Content-Type'] = 'application/pdf'
            resp.headers['Content-Disposition'] = 'inline; filename="Probation_Period_Completed.pdf"'
            return resp

        if export_fmt == 'excel' and all_rows:
            hdrs = ['S. No.', 'Employee Code', 'Name', 'Designation', 'Department', 'Level']
            xrows = [
                [r['sr_no'], r['empcode'], r['empname'], r['designation'], r['department'], r['level_type']]
                for r in all_rows
            ]
            return _export_excel_rows(rt_label, hdrs, xrows, 'Probation_Period_Completed')

        if show_all:
            rows = all_rows
            pagination = None
        else:
            rows, pagination, _ = _paginate_list(all_rows, page, 10)

        return render_template(
            'establishment/report_seniority_list.html',
            lookups=lookups,
            ddos=ddos,
            depts=depts,
            filters=filters,
            rows=rows,
            total_count=len(all_rows),
            pagination=pagination,
            searched=searched,
            show_all=show_all,
            rt_label=rt_label,
            msg=msg,
            perm=perm,
        )

    # ==========================================================================
    # 13. SERVICE BOOK PAYROLL SYNC & PAPER VERIFICATION CONSOLE
    # ==========================================================================
    @establishment_bp.route('/service_book_sync', methods=['GET', 'POST'])
    def service_book_sync():
        from app.models.establishment_ext import ServiceBookSyncModel
        from app.blueprints.establishment import _has_establishment_access
        if not session.get('user_id') or not _has_establishment_access():
            flash('You do not have permission to access Service Book Payroll Sync.', 'danger')
            return redirect(url_for('main.index'))

        user_id = session.get('user_id')
        loc_id = session.get('selected_loc') or ''
        perm_sb = NavModel.check_permission(user_id, loc_id, 'Employee Service Book', module_id=72)
        perm_dm = NavModel.check_permission(user_id, loc_id, 'Employee Demographic Details', module_id=72)
        can_view = bool((perm_sb and perm_sb.get('AllowView')) or (perm_dm and perm_dm.get('AllowView')))
        can_write = bool(
            (perm_sb and (perm_sb.get('AllowAdd') or perm_sb.get('AllowUpdate')))
            or (perm_dm and (perm_dm.get('AllowAdd') or perm_dm.get('AllowUpdate')))
        )
        if not can_view:
            flash('You do not have Employee Service Book / Demographic page rights for this location.', 'danger')
            return redirect(url_for('main.index'))
        if request.method == 'POST' and not can_write:
            flash('You do not have Add/Update permission for Service Book Sync.', 'danger')
            return redirect(url_for('establishment.service_book_sync'))
        emp_id = safe_str(request.args.get('emp_id'), 20)
        emp_code = safe_str(request.args.get('emp_code'), 30)

        if not emp_id and emp_code:
            row = DB.fetch_one(
                "SELECT TOP 1 pk_empid FROM SAL_Employee_Mst WHERE empcode = ? OR manualempcode = ?",
                [emp_code, emp_code],
            )
            if row:
                emp_id = row['pk_empid']
            else:
                flash(f"No employee found matching code '{emp_code}'.", 'warning')

        if request.method == 'POST':
            target_emp_id = safe_str(request.form.get('target_emp_id') or emp_id, 20)
            action = (request.form.get('action') or '').strip().upper()
            if not target_emp_id:
                flash('Please select an employee first.', 'warning')
                return redirect(url_for('establishment.service_book_sync'))
            if action == 'SYNC_ALL':
                try:
                    counts = ServiceBookSyncModel.sync_selected(target_emp_id, request.form, user_id)
                    total = sum(counts.values())
                    if total == 0:
                        flash('No rows were selected to sync. Check at least one row or add a paper entry first.', 'warning')
                    else:
                        parts = []
                        if counts['increments']: parts.append(f"{counts['increments']} Increment/PayRev")
                        if counts['promotions']: parts.append(f"{counts['promotions']} Promotion/Transfer")
                        if counts['ltc']: parts.append(f"{counts['ltc']} LTC")
                        if counts['loans']: parts.append(f"{counts['loans']} Loan")
                        if counts['verifications']: parts.append(f"{counts['verifications']} Service Verification")
                        flash(f"Successfully synced {total} record(s) into Establishment Service Book tables: {', '.join(parts)}.", 'success')
                except Exception:
                    flash('Error syncing Service Book records. Please verify the entered values and try again.', 'danger')
                return redirect(url_for('establishment.service_book_sync', emp_id=target_emp_id))

        data = ServiceBookSyncModel.fetch_all_for_employee(emp_id) if emp_id else None
        return render_template(
            'establishment/service_book_sync.html',
            emp_id=emp_id,
            emp_code=emp_code,
            data=data,
        )
