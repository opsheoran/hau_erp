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
            if act == 'DELETE':
                if not perm.get('AllowDelete'):
                    flash("Delete permission denied.", "danger")
                else:
                    EstablishmentExtModel.delete_sar_employee(request.form.get('delete_id'))
                    flash("SAR Employee mapping deleted.", "success")
                return redirect(url_for('establishment.sar_employee_master'))
            if not perm.get('AllowAdd') and not perm.get('AllowUpdate'):
                flash("Permission denied.", "danger")
                return redirect(url_for('establishment.sar_employee_master'))
            uploaded_filename = None
            sar_file = request.files.get('sar_file')
            if sar_file and sar_file.filename:
                import os
                uploaded_filename = safe_filename(f"SAR_{datetime.now().strftime('%Y%m%d%H%M%S')}_{sar_file.filename}")
                upload_dir = os.path.join('app', 'static', 'uploads', 'sar_files')
                os.makedirs(upload_dir, exist_ok=True)
                sar_file.save(os.path.join(upload_dir, uploaded_filename))
            try:
                EstablishmentExtModel.save_sar_employee(request.form, user_id, uploaded_filename=uploaded_filename)
                flash("SAR Employee Master saved successfully.", "success")
            except ValueError as ve:
                flash(str(ve), "warning")
            except Exception as ex:
                flash(f"Unable to save SAR Employee mapping: {str(ex)}", "danger")
            return redirect(url_for('establishment.sar_employee_master'))

        f_ddo = safe_str(request.args.get('f_ddo'), 30)
        f_fin = safe_str(request.args.get('f_fin'), 20)
        f_cat = safe_str(request.args.get('f_cat'), 10)
        f_search = safe_str(request.args.get('f_search'), 100)
        page = safe_int(request.args.get('page'), 1, 1, 1000)

        rows, total = EstablishmentExtModel.get_sar_employees(
            ddo_id=f_ddo or None, fin_id=f_fin or None, cat_id=f_cat or None,
            search=f_search or None, page=page, per_page=15
        )
        pagination = _make_pagination(page, total, 15)

        edit_id = safe_int(request.args.get('edit_id'), 0)
        edit_data = EstablishmentExtModel.get_sar_employee_by_id(edit_id) if edit_id else None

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
        categories = DB.fetch_all("SELECT pk_categoryid as id, description as name FROM SAR_Category_Mst ORDER BY description")
        employees = DB.fetch_all("""
            SELECT pk_empid as id, empname + ' | ' + empcode as name
            FROM SAL_Employee_Mst
            WHERE employeeleftstatus = 'N'
            ORDER BY empname
        """)
        return render_template(
            'establishment/sar_employee_master.html',
            rows=rows,
            pagination=pagination,
            edit_data=edit_data,
            ddos=ddos,
            fin_years=fin_years,
            default_fin=default_fin,
            categories=categories,
            employees=employees,
            filters={'f_ddo': f_ddo, 'f_fin': f_fin, 'f_cat': f_cat, 'f_search': f_search},
            perm=perm,
        )

    @establishment_bp.route('/api/employee_meta/<emp_id>')
    def api_employee_meta(emp_id):
        eid = safe_str(emp_id, 30)
        row = DB.fetch_one("""
            SELECT E.pk_empid, E.empcode, E.empname, E.fk_ddoid,
                   DS.designation, DC.description as desg_category, SEC.description as section_name,
                   DP.description as department, DDO.Description as ddo_name,
                   CTRL.description as ctrl_name,
                   CONVERT(varchar, O.dateofbirth, 103) as dob_fmt,
                   CONVERT(varchar, O.dateofretirement, 103) as dor_fmt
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

    # ==========================================================================
    # 8. CHECK LIST DETAILS
    # ==========================================================================
    @establishment_bp.route('/checklist_details', methods=['GET', 'POST'])
    @permission_required('Check List Details')
    def checklist_details():
        perm = request.page_perms
        user_id = session['user_id']
        emp_id = safe_str(request.form.get('fk_empid') or request.args.get('emp_id'), 30)

        if request.method == 'POST':
            act = (request.form.get('action') or 'SAVE').strip().upper()
            if act == 'RESET':
                return redirect(url_for('establishment.checklist_details'))
            if not perm.get('AllowAdd') and not perm.get('AllowUpdate'):
                flash("Permission denied.", "danger")
                return redirect(url_for('establishment.checklist_details', emp_id=emp_id))
            try:
                EstablishmentExtModel.save_employee_checklist(request.form, user_id)
                flash("Employee checklist saved successfully.", "success")
            except ValueError as ve:
                flash(str(ve), "warning")
            except Exception as ex:
                flash(f"Unable to save employee checklist: {str(ex)}", "danger")
            return redirect(url_for('establishment.checklist_details', emp_id=emp_id))

        emp_info = EmployeeModel.get_employee_full_details(emp_id) if emp_id else None
        mst, items = EstablishmentExtModel.get_employee_checklist(emp_id) if emp_id else (None, EstablishmentExtModel.get_checklists())
        saved_list = EstablishmentExtModel.get_saved_checklists()
        employees = DB.fetch_all("""
            SELECT pk_empid as id, empcode + ' || ' + empname as name
            FROM SAL_Employee_Mst
            WHERE employeeleftstatus = 'N'
            ORDER BY empname
        """)
        return render_template(
            'establishment/checklist_details.html',
            emp_id=emp_id,
            emp_info=emp_info,
            mst=mst,
            items=items,
            saved_list=saved_list,
            employees=employees,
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
                resp.headers['Content-Disposition'] = f'inline; filename="ServiceBook_{view_emp_id}.pdf"'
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
    # 10. ESTABLISHMENT OFFICE-WISE REPORT
    # ==========================================================================
    @establishment_bp.route('/report/office_wise', methods=['GET'])
    @permission_required('Establishment OfficeWise Report')
    def report_office_wise():
        from flask import make_response
        from app.report_engine import generate_crystal_pdf
        perm = request.page_perms
        ddos = EstablishmentExtModel.get_report_lookups()['ddos']
        filters = {
            'emp_code': safe_str(request.args.get('emp_code'), 25),
            'manual_code': safe_str(request.args.get('manual_code'), 50),
            'emp_name': safe_str(request.args.get('emp_name'), 255),
            'ddo_id': safe_str(request.args.get('ddo_id'), 30),
        }
        summary, employees = EstablishmentExtModel.get_office_wise_report(filters)

        export_fmt = (request.args.get('export') or '').lower()
        if export_fmt == 'pdf':
            hdrs = ['S.No.', 'Office / DDO', 'Emp Code', 'Employee Name', 'Designation', 'Department', 'Cadre', 'DOJ', 'DOR', 'Basic Pay']
            prows = [
                [i + 1, r['ddo_name'], r['empcode'], r['empname'], r['designation'], r['department'],
                 r['cadre'], r['doj_fmt'] or '-', r['dor_fmt'] or '-', f"{float(r['curbasic'] or 0):,.2f}"]
                for i, r in enumerate(employees)
            ]
            buf = generate_crystal_pdf(
                title='ESTABLISHMENT OFFICE-WISE REPORT',
                subtitle='CCS HAU Establishment — DDO / Office Strength & Employee Roster',
                filters_meta={'Offices': len(summary), 'Employees Listed': len(prows)},
                headers=hdrs,
                rows=prows,
                landscape_mode=True,
                right_align_cols={9},
                signature_labels=['Prepared By', 'Verified By', 'DDO / Officer Incharge'],
            )
            resp = make_response(buf.getvalue())
            resp.headers['Content-Type'] = 'application/pdf'
            resp.headers['Content-Disposition'] = 'inline; filename="Establishment_OfficeWise_Report.pdf"'
            return resp

        if export_fmt == 'excel':
            hdrs = ["S.No.", "Office / DDO", "Emp Code", "Manual Code", "Employee Name", "Designation", "Department", "Cadre", "DOJ", "DOR", "Basic Pay"]
            xrows = [
                [i + 1, r['ddo_name'], r['empcode'], r['manualempcode'] or '-', r['empname'],
                 r['designation'], r['department'], r['cadre'], r['doj_fmt'] or '-', r['dor_fmt'] or '-',
                 float(r['curbasic'] or 0)]
                for i, r in enumerate(employees)
            ]
            return _export_excel_rows("Establishment Office-Wise Report", hdrs, xrows, "Establishment_OfficeWise_Report")

        return render_template(
            'establishment/report_office_wise.html',
            ddos=ddos,
            filters=filters,
            summary=summary,
            employees=employees,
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
                filters_meta={'Controlling Offices': totals['offices'], 'Departments': totals['depts'], 'Total Active': totals['active_emp']},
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
    @establishment_bp.route('/report/seniority_list', methods=['GET'])
    @permission_required('Generate Seniority List')
    def report_seniority_list():
        from flask import make_response
        from app.report_engine import generate_crystal_pdf
        perm = request.page_perms
        lookups = EstablishmentExtModel.get_report_lookups()
        raw_rt = safe_str(request.args.get('report_type') or 'PP', 40)
        rt_norm = {
            'PP': 'Probation Period',
            'Probation Period': 'Probation Period',
            'DE': 'Departmental Exam',
            'Departmental Exam': 'Departmental Exam',
            'SL': 'Seniority List',
            'Seniority List': 'Seniority List',
        }.get(raw_rt, 'Probation Period')
        filters = {
            'ctrl_id': safe_str(request.args.get('ctrl_id'), 30),
            'ddo_id': safe_str(request.args.get('ddo_id'), 30),
            'dept_id': safe_str(request.args.get('dept_id'), 30),
            'desg_id': safe_str(request.args.get('desg_id'), 30),
            'from_date': safe_str(request.args.get('from_date'), 20),
            'to_date': safe_str(request.args.get('to_date'), 20),
            'report_type': rt_norm,
        }

        rows = EstablishmentExtModel.get_seniority_list(filters)

        if filters['report_type'] == 'Departmental Exam':
            c1, c2, c3 = "Exam Name", "Passing Year", "Order No."
        elif filters['report_type'] == 'Probation Period':
            c1, c2, c3 = "Probation Date", "Due Date PP", "Order No."
        else:
            c1, c2, c3 = "Date of Retirement", "Seniority Level", "Category"

        export_fmt = (request.args.get('export') or '').lower()
        if export_fmt == 'pdf':
            hdrs = ["Sr. No.", "Emp Code", "Employee Name", "Designation", "Department", "DDO", "DOJ", "DOB", c1, c2, c3]
            prows = [
                [i + 1, r['empcode'], r['empname'], r['designation'], r['department'], r['ddo_name'],
                 r['doj_fmt'] or '-', r['dob_fmt'] or '-', r['extra_col1'] or '-', r['extra_col2'] or '-', r['extra_col3'] or '-']
                for i, r in enumerate(rows)
            ]
            buf = generate_crystal_pdf(
                title=f"GENERATE PROBATION PERIOD COMPLETE ({filters['report_type'].upper()})",
                subtitle='CCS HAU Establishment — Probation / Departmental Exam / Seniority Register',
                filters_meta={
                    'Report Type': filters['report_type'],
                    'From Date': filters['from_date'] or 'All',
                    'To Date': filters['to_date'] or 'All',
                    'Records': len(prows),
                },
                headers=hdrs,
                rows=prows,
                landscape_mode=True,
                signature_labels=['Prepared By', 'Verified By', 'Registrar / Controlling Officer'],
            )
            resp = make_response(buf.getvalue())
            resp.headers['Content-Type'] = 'application/pdf'
            resp.headers['Content-Disposition'] = 'inline; filename="Generate_Seniority_Probation_Report.pdf"'
            return resp

        if export_fmt == 'excel':
            hdrs = ["Sr. No.", "Emp Code", "Manual Code", "Employee Name", "Designation", "Department", "DDO", "DOJ", "DOB", c1, c2, c3]
            xrows = [
                [i + 1, r['empcode'], r['manualempcode'] or '-', r['empname'], r['designation'],
                 r['department'], r['ddo_name'], r['doj_fmt'] or '-', r['dob_fmt'] or '-',
                 r['extra_col1'] or '-', r['extra_col2'] or '-', r['extra_col3'] or '-']
                for i, r in enumerate(rows)
            ]
            return _export_excel_rows(f"Generate Probation Period Complete ({filters['report_type']})", hdrs, xrows, "Seniority_List")

        return render_template(
            'establishment/report_seniority_list.html',
            lookups=lookups,
            filters=filters,
            rows=rows,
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
                except Exception as e:
                    flash(f'Error syncing Service Book records: {str(e)}', 'danger')
                return redirect(url_for('establishment.service_book_sync', emp_id=target_emp_id))

        data = ServiceBookSyncModel.fetch_all_for_employee(emp_id) if emp_id else None
        return render_template(
            'establishment/service_book_sync.html',
            emp_id=emp_id,
            emp_code=emp_code,
            data=data,
        )
