"""
Extended User Management (UMM — Module 30) Routes:
  1. Database Backup (/umm/database_backup)
  2. Password Policies (/umm/password_policies)
  3. Scheme Master (/umm/scheme_master)
  4. User Location Scheme Map (/umm/user_location_scheme_map)
  5. Financial Year Master (/umm/financial_year_master)
  6. Change Financial Year (/umm/change_financial_year)
  7. User Wise Log Excel Export (/umm/user_wise_log/export)
"""
import io
import json
from datetime import datetime

from flask import (
    Response,
    flash,
    redirect,
    render_template,
    request,
    send_file,
    session,
    url_for,
)
from openpyxl import Workbook
from openpyxl.styles import Alignment, Font, PatternFill

from app.blueprints.umm import permission_required, umm_bp
from app.db import DB
from app.models import NavModel
from app.models.umm_ext import (
    DatabaseBackupModel,
    PasswordPolicyModel,
    SchemeMasterModel,
    UmmFinancialYearModel,
    UserLocationSchemeMapModel,
)
from app.security import (
    is_portal_admin,
    safe_date_iso,
    safe_excel_cell,
    safe_filename,
    safe_int,
    safe_str,
)


# ---------------------------------------------------------------------------
# 1. DATABASE BACKUP (Backup > Database Backup)
# ---------------------------------------------------------------------------
@umm_bp.route('/database_backup', methods=['GET', 'POST'])
@permission_required('Database Backup')
def database_backup():
    user_id = session['user_id']
    loc_id = session.get('selected_loc')
    perm = NavModel.check_permission(user_id, loc_id, 'Database Backup')

    if request.method == 'POST':
        action = (request.form.get('action') or '').strip().upper()
        if action == 'RESET':
            return redirect(url_for('umm.database_backup'))
        if not is_portal_admin():
            flash("Only Administrator users are authorized to export database backup snapshots.", "danger")
            return redirect(url_for('umm.database_backup'))

        raw_name = safe_str(request.form.get('backup_name'), 80)
        target = safe_str(request.form.get('backup_target'), 20) or 'ERP'
        if target not in ('ERP', 'Portal'):
            target = 'ERP'
        if not raw_name:
            flash("Please enter a valid Backup File Name.", "warning")
            return redirect(url_for('umm.database_backup'))

        fname = safe_filename(raw_name, default=f"HAU_{target}_Backup", ext='.json')
        try:
            snapshot = DatabaseBackupModel.build_metadata_snapshot(target=target)
            payload = json.dumps(snapshot, indent=2, default=str).encode('utf-8')
            return Response(
                payload,
                mimetype='application/json; charset=utf-8',
                headers={
                    'Content-Disposition': f'attachment; filename="{fname}"',
                    'X-Content-Type-Options': 'nosniff',
                },
            )
        except ValueError as ve:
            flash(str(ve), "warning")
            return redirect(url_for('umm.database_backup'))
        except Exception:
            flash("Unable to generate backup snapshot.", "danger")
            return redirect(url_for('umm.database_backup'))

    summary = DatabaseBackupModel.get_db_summary()
    history = DatabaseBackupModel.get_backup_history(limit=15)
    default_name = f"HAU_ERP_Snapshot_{datetime.now().strftime('%Y%m%d_%H%M')}"
    return render_template(
        'umm/database_backup.html',
        summary=summary,
        history=history,
        default_name=default_name,
        perm=perm,
        is_admin=is_portal_admin(),
    )


# ---------------------------------------------------------------------------
# 2. PASSWORD POLICIES (Other Configurations > Password Policies)
# ---------------------------------------------------------------------------
@umm_bp.route('/password_policies', methods=['GET', 'POST'])
@permission_required('Password Policies')
def password_policies():
    user_id = session['user_id']
    loc_id = session.get('selected_loc')
    perm = NavModel.check_permission(user_id, loc_id, 'Password Policies')

    if request.method == 'POST':
        if not (perm.get('AllowAdd') or perm.get('AllowUpdate')):
            flash("You do not have permission to update password policies.", "danger")
            return redirect(url_for('umm.password_policies'))
        try:
            min_length = safe_int(request.form.get('min_length'), 8, 4, 64)
            req_upper = (request.form.get('req_upper') == '1')
            req_numeric = (request.form.get('req_numeric') == '1')
            req_special = (request.form.get('req_special') == '1')
            allow_equal = (request.form.get('allow_equal') == '1')
            PasswordPolicyModel.save_policy(
                min_length, req_upper, req_numeric, req_special, allow_equal
            )
            flash("Password policy saved successfully !", "success")
        except ValueError as ve:
            flash(str(ve), "warning")
        except Exception:
            flash("Unable to save password policy.", "danger")
        return redirect(url_for('umm.password_policies'))

    policy = PasswordPolicyModel.get_policy()
    return render_template('umm/password_policies.html', policy=policy, perm=perm)


# ---------------------------------------------------------------------------
# 3. SCHEME MASTER (Farms/Plants > Scheme Master)
# ---------------------------------------------------------------------------
@umm_bp.route('/scheme_master', methods=['GET', 'POST'])
@permission_required('Scheme Master')
def scheme_master():
    user_id = session['user_id']
    loc_id = session.get('selected_loc')
    perm = NavModel.check_permission(user_id, loc_id, 'Scheme Master')

    if request.method == 'POST':
        action = (request.form.get('action') or '').strip().upper()
        if action == 'RESET':
            return redirect(url_for('umm.scheme_master'))
        if action == 'DELETE':
            if not perm.get('AllowDelete'):
                flash("You do not have permission to delete.", "danger")
                return redirect(url_for('umm.scheme_master'))
            try:
                SchemeMasterModel.delete_scheme(request.form.get('delete_id'))
                flash("Scheme deleted successfully.", "success")
            except ValueError as ve:
                flash(str(ve), "warning")
            except Exception:
                flash("Unable to delete scheme (it may be referenced by existing records).", "danger")
            return redirect(url_for('umm.scheme_master'))

        edit_id = request.form.get('edit_id')
        if edit_id and not perm.get('AllowUpdate'):
            flash("You do not have permission to update.", "danger")
            return redirect(url_for('umm.scheme_master'))
        if not edit_id and not perm.get('AllowAdd'):
            flash("You do not have permission to add.", "danger")
            return redirect(url_for('umm.scheme_master'))

        try:
            status = SchemeMasterModel.save_scheme(request.form, user_id)
            flash(
                "Record Updated Successfully !" if status == 'updated' else "Record Saved Successfully !",
                "success",
            )
        except ValueError as ve:
            flash(str(ve), "warning")
        except Exception:
            flash("Unable to process request. Please check your inputs and try again.", "danger")
        return redirect(url_for('umm.scheme_master'))

    search_name = safe_str(request.args.get('s_name'), 100)
    search_module = safe_str(request.args.get('s_module'), 15)
    page = safe_int(request.args.get('page'), 1, 1, 10000)

    schemes, pagination = SchemeMasterModel.list_schemes(
        search_name=search_name, module_id=search_module, page=page, per_page=10
    )
    fund_types = SchemeMasterModel.get_fund_types()
    modules = SchemeMasterModel.get_modules()
    edit_data = SchemeMasterModel.get_scheme(request.args.get('edit_id')) if request.args.get('edit_id') else None

    return render_template(
        'umm/scheme_master.html',
        schemes=schemes,
        fund_types=fund_types,
        modules=modules,
        edit_data=edit_data,
        pagination=pagination,
        s_name=search_name,
        s_module=search_module,
        perm=perm,
    )


# ---------------------------------------------------------------------------
# 4. USER LOCATION SCHEME MAP (Farms/Plants > User Location Scheme Map)
# ---------------------------------------------------------------------------
@umm_bp.route('/user_location_scheme_map', methods=['GET', 'POST'])
@permission_required('User Location Scheme Map')
def user_location_scheme_map():
    user_id = session['user_id']
    loc_id = session.get('selected_loc')
    perm = NavModel.check_permission(user_id, loc_id, 'User Location Scheme Map')

    if request.method == 'POST':
        action = (request.form.get('action') or '').strip().upper()
        if action == 'RESET':
            return redirect(url_for('umm.user_location_scheme_map'))
        if action == 'DELETE':
            if not perm.get('AllowDelete'):
                flash("You do not have permission to delete.", "danger")
                return redirect(url_for('umm.user_location_scheme_map'))
            try:
                UserLocationSchemeMapModel.delete_mapping(request.form.get('delete_id'))
                flash("Mapping deleted successfully.", "success")
            except ValueError as ve:
                flash(str(ve), "warning")
            except Exception:
                flash("Unable to delete scheme (it may be referenced by existing records).", "danger")
            return redirect(url_for('umm.user_location_scheme_map'))

        if not (perm.get('AllowAdd') or perm.get('AllowUpdate')):
            flash("You do not have permission to save mappings.", "danger")
            return redirect(url_for('umm.user_location_scheme_map'))

        try:
            cnt = UserLocationSchemeMapModel.save_mappings(
                module_id=request.form.get('module_id'),
                target_user_id=request.form.get('target_user_id'),
                loc_ids=request.form.getlist('loc_ids'),
                scheme_id=request.form.get('scheme_id'),
                species_id=request.form.get('species_id'),
                remarks=request.form.get('remarks'),
                actor_user_id=user_id,
            )
            flash(f"User-Location-Scheme mapping saved ({cnt} location(s)) !", "success")
        except ValueError as ve:
            flash(str(ve), "warning")
        except Exception:
            flash("Unable to process request. Please check your inputs and try again.", "danger")
        return redirect(
            url_for(
                'umm.user_location_scheme_map',
                module_id=request.form.get('module_id') or '',
                target_user_id=request.form.get('target_user_id') or '',
            )
        )

    sel_module = safe_str(request.args.get('module_id'), 15)
    sel_user = safe_str(request.args.get('target_user_id'), 15)
    page = safe_int(request.args.get('page'), 1, 1, 10000)

    modules = UserLocationSchemeMapModel.get_modules()
    users = UserLocationSchemeMapModel.get_users()
    locations = UserLocationSchemeMapModel.get_locations()
    schemes = UserLocationSchemeMapModel.get_schemes(sel_module)
    species_list = UserLocationSchemeMapModel.get_species(sel_module)
    mappings, pagination = UserLocationSchemeMapModel.list_mappings(
        module_id=sel_module, target_user_id=sel_user, page=page, per_page=15
    )

    return render_template(
        'umm/user_location_scheme_map.html',
        modules=modules,
        users=users,
        locations=locations,
        schemes=schemes,
        species_list=species_list,
        mappings=mappings,
        pagination=pagination,
        sel_module=sel_module,
        sel_user=sel_user,
        perm=perm,
    )


# ---------------------------------------------------------------------------
# 5. FINANCIAL YEAR MASTER (Farms/Plants > Financial Year Master)
# ---------------------------------------------------------------------------
@umm_bp.route('/financial_year_master', methods=['GET', 'POST'])
@permission_required('Financial Year Master')
def financial_year_master():
    user_id = session['user_id']
    loc_id = session.get('selected_loc')
    perm = NavModel.check_permission(user_id, loc_id, 'Financial Year Master')

    if request.method == 'POST':
        action = (request.form.get('action') or '').strip().upper()
        if action == 'RESET':
            return redirect(url_for('umm.financial_year_master'))
        if action == 'DELETE':
            if not perm.get('AllowDelete'):
                flash("You do not have permission to delete.", "danger")
                return redirect(url_for('umm.financial_year_master'))
            try:
                UmmFinancialYearModel.delete_lrs_fin_year(request.form.get('delete_id'))
                flash("Financial Year deleted successfully.", "success")
            except ValueError as ve:
                flash(str(ve), "warning")
            except Exception:
                flash("Unable to delete scheme (it may be referenced by existing records).", "danger")
            return redirect(url_for('umm.financial_year_master'))

        if action == 'CHANGE':
            if not perm.get('AllowUpdate'):
                flash("You do not have permission to change the active financial year.", "danger")
                return redirect(url_for('umm.financial_year_master'))
            try:
                UmmFinancialYearModel.set_active_lrs_fin_year(
                    request.form.get('active_fin_id'), user_id
                )
                flash("Active Financial Year updated successfully !", "success")
            except ValueError as ve:
                flash(str(ve), "warning")
            except Exception:
                flash("Unable to delete scheme (it may be referenced by existing records).", "danger")
            return redirect(url_for('umm.financial_year_master'))

        edit_id = request.form.get('edit_id')
        if edit_id and not perm.get('AllowUpdate'):
            flash("You do not have permission to update.", "danger")
            return redirect(url_for('umm.financial_year_master'))
        if not edit_id and not perm.get('AllowAdd'):
            flash("You do not have permission to add.", "danger")
            return redirect(url_for('umm.financial_year_master'))

        try:
            status = UmmFinancialYearModel.save_lrs_fin_year(request.form, user_id)
            flash(
                "Record Updated Successfully !" if status == 'updated' else "Record Saved Successfully !",
                "success",
            )
        except ValueError as ve:
            flash(str(ve), "warning")
        except Exception:
            flash("Unable to process request. Please check your inputs and try again.", "danger")
        return redirect(url_for('umm.financial_year_master'))

    fin_years = UmmFinancialYearModel.list_lrs_fin_years()
    edit_data = (
        UmmFinancialYearModel.get_lrs_fin_year(request.args.get('edit_id'))
        if request.args.get('edit_id')
        else None
    )
    year_choices = list(range(datetime.now().year + 2, 1984, -1))
    return render_template(
        'umm/financial_year_master.html',
        fin_years=fin_years,
        edit_data=edit_data,
        year_choices=year_choices,
        perm=perm,
    )


# ---------------------------------------------------------------------------
# 6. CHANGE FINANCIAL YEAR (Farms/Plants > Change Financial Year — LRS_FinYear_Mst)
# ---------------------------------------------------------------------------
@umm_bp.route('/change_financial_year', methods=['GET', 'POST'])
@permission_required('Change Financial Year')
def change_financial_year():
    user_id = session['user_id']
    loc_id = session.get('selected_loc')
    perm = NavModel.check_permission(user_id, loc_id, 'Change Financial Year')

    if request.method == 'POST':
        action = (request.form.get('action') or '').strip().upper()
        if action == 'RESET':
            return redirect(url_for('umm.change_financial_year'))
        if not (perm.get('AllowUpdate') or perm.get('AllowAdd')):
            flash("You do not have permission to change the Financial Year.", "danger")
            return redirect(url_for('umm.change_financial_year'))
        try:
            sel_fin_id = safe_str(request.form.get('fin_id'), 15)
            UmmFinancialYearModel.set_active_lrs_fin_year(sel_fin_id, user_id)
            flash("Financial Year changed successfully !", "success")
        except ValueError as ve:
            flash(str(ve), "warning")
        except Exception:
            flash("Unable to process request. Please check your inputs and try again.", "danger")
        return redirect(url_for('umm.change_financial_year'))

    fin_years = UmmFinancialYearModel.list_lrs_fin_years()
    current_fy = next((fy for fy in fin_years if fy.get('isactive')), fin_years[0] if fin_years else None)
    return render_template(
        'umm/change_financial_year.html',
        fin_years=fin_years,
        current_fy=current_fy,
        perm=perm,
    )


# ---------------------------------------------------------------------------
# 7. USER WISE LOG EXCEL EXPORT (OWASP Formula-Injection Protected)
# ---------------------------------------------------------------------------
@umm_bp.route('/user_wise_log/export', methods=['GET'])
@permission_required('User Wise Log')
def user_wise_log_export():
    sel_user = safe_str(request.args.get('user_id'), 20)
    today = datetime.now().strftime('%Y-%m-%d')
    from_date = safe_date_iso(request.args.get('from_date')) or today
    to_date = safe_date_iso(request.args.get('to_date')) or today

    where = ["L.logintime >= ?", "L.logintime < DATEADD(DAY, 1, CAST(? AS DATE))"]
    params = [from_date, to_date]
    if sel_user:
        where.append("L.fk_userid = ?")
        params.append(sel_user)

    logs = DB.fetch_all(
        f"""
        SELECT TOP 2000 U.loginname AS user_name, L.logintime, L.logouttime, L.UserIP
        FROM UM_UserLoginLog L
        LEFT JOIN UM_Users_Mst U ON L.fk_userid = U.pk_userId
        WHERE {' AND '.join(where)}
        ORDER BY L.logintime DESC
        """,
        params,
    )

    wb = Workbook()
    ws = wb.active
    ws.title = "User Login Logs"

    hdr_fill = PatternFill(start_color="2D5A27", end_color="2D5A27", fill_type="solid")
    hdr_font = Font(bold=True, color="FFFFFF", name="Verdana", size=10)
    title_font = Font(bold=True, name="Verdana", size=12)

    ws.merge_cells('A1:E1')
    ws['A1'] = "CCS HAU ERP - User Login Log Report"
    ws['A1'].font = title_font
    ws['A1'].alignment = Alignment(horizontal='center')

    ws.merge_cells('A2:E2')
    ws['A2'] = safe_excel_cell(f"Period: {from_date} to {to_date} | Exported: {datetime.now().strftime('%d/%m/%Y %H:%M')}")
    ws['A2'].alignment = Alignment(horizontal='center')

    headers = ["S.No.", "User Name", "Login Time", "Logout Time", "IP Address"]
    for col_idx, h in enumerate(headers, 1):
        c = ws.cell(row=4, column=col_idx, value=h)
        c.fill = hdr_fill
        c.font = hdr_font
        c.alignment = Alignment(horizontal='center')

    for idx, row in enumerate(logs, 1):
        r = idx + 4
        ws.cell(row=r, column=1, value=idx)
        ws.cell(row=r, column=2, value=safe_excel_cell(row.get('user_name') or ''))
        lt = row.get('logintime')
        lo = row.get('logouttime')
        ws.cell(row=r, column=3, value=lt.strftime('%d/%m/%Y %H:%M:%S') if hasattr(lt, 'strftime') else safe_excel_cell(lt))
        ws.cell(row=r, column=4, value=lo.strftime('%d/%m/%Y %H:%M:%S') if hasattr(lo, 'strftime') else safe_excel_cell(lo))
        ws.cell(row=r, column=5, value=safe_excel_cell(row.get('UserIP') or ''))

    for col_letter, width in [('A', 10), ('B', 28), ('C', 24), ('D', 24), ('E', 20)]:
        ws.column_dimensions[col_letter].width = width

    out = io.BytesIO()
    wb.save(out)
    out.seek(0)
    fname = safe_filename(f"User_Login_Logs_{from_date}_to_{to_date}", ext='.xlsx')
    return send_file(
        out,
        as_attachment=True,
        download_name=fname,
        mimetype='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',
    )


# ---------------------------------------------------------------------------
# 8. MODULE RIGHTS DETAIL EXCEL EXPORT (Live Module Rights Detail -> EXPORT)
# ---------------------------------------------------------------------------
@umm_bp.route('/module_rights/export', methods=['GET'])
@permission_required('Module Rights Detail')
def module_rights_export():
    sel_user = safe_str(request.args.get('user_id'), 15)
    sel_loc = safe_str(request.args.get('loc_id'), 15)
    sel_module = safe_str(request.args.get('module_id'), 15)
    sel_webpage = safe_str(request.args.get('webpage_id'), 15)

    rw = ["1=1"]
    rp = []
    if sel_user:
        rw.append("UD.fk_userId = ?")
        rp.append(sel_user)
    if sel_loc:
        rw.append("UD.fk_locid = ?")
        rp.append(sel_loc)
    if sel_module and sel_module.isdigit():
        rw.append("UD.fk_moduleId = ?")
        rp.append(int(sel_module))
    if sel_webpage and sel_webpage.isdigit():
        rw.append("PR.fk_webpageId = ?")
        rp.append(int(sel_webpage))

    rows = DB.fetch_all(
        f"""
        SELECT TOP 5000 U.loginname, U.name AS user_name, L.locname, M.modulename, W.menucaption,
               ISNULL(PR.AllowAdd, 0) AS AllowAdd, ISNULL(PR.AllowUpdate, 0) AS AllowUpdate,
               ISNULL(PR.AllowDelete, 0) AS AllowDelete, ISNULL(PR.AllowView, 0) AS AllowView
        FROM UM_UserModuleDetails UD
        INNER JOIN UM_Users_Mst U ON UD.fk_userId = U.pk_userId
        LEFT JOIN Location_Mst L ON UD.fk_locid = L.pk_locid
        INNER JOIN UM_Module_Mst M ON UD.fk_moduleId = M.pk_moduleId
        LEFT JOIN UM_UserPageRights PR ON PR.fk_usermoddetailId = UD.pk_usermoddetailId
        LEFT JOIN UM_WebPage_Mst W ON PR.fk_webpageId = W.pk_webpageId
        WHERE {' AND '.join(rw)}
        ORDER BY U.loginname, L.locname, M.modulename, W.menucaption
        """,
        rp,
    )

    wb = Workbook()
    ws = wb.active
    ws.title = "Module Rights Detail"

    hdr_fill = PatternFill(start_color="2D5A27", end_color="2D5A27", fill_type="solid")
    hdr_font = Font(bold=True, color="FFFFFF", name="Verdana", size=10)
    title_font = Font(bold=True, name="Verdana", size=12)

    ws.merge_cells('A1:I1')
    ws['A1'] = "CCS HAU ERP - Module Rights Detail Report"
    ws['A1'].font = title_font
    ws['A1'].alignment = Alignment(horizontal='center')

    headers = ["S.No.", "Login ID", "Employee Name", "Location", "Module Name", "WebPage Name", "Add", "Update", "Delete", "View"]
    for idx, h in enumerate(headers, 1):
        c = ws.cell(row=3, column=idx, value=h)
        c.fill = hdr_fill
        c.font = hdr_font
        c.alignment = Alignment(horizontal='center')

    for i, r in enumerate(rows, 1):
        rn = i + 3
        ws.cell(row=rn, column=1, value=i)
        ws.cell(row=rn, column=2, value=safe_excel_cell(r.get('loginname') or ''))
        ws.cell(row=rn, column=3, value=safe_excel_cell(r.get('user_name') or ''))
        ws.cell(row=rn, column=4, value=safe_excel_cell(r.get('locname') or ''))
        ws.cell(row=rn, column=5, value=safe_excel_cell(r.get('modulename') or ''))
        ws.cell(row=rn, column=6, value=safe_excel_cell(r.get('menucaption') or ''))
        ws.cell(row=rn, column=7, value='Yes' if r.get('AllowAdd') else 'No')
        ws.cell(row=rn, column=8, value='Yes' if r.get('AllowUpdate') else 'No')
        ws.cell(row=rn, column=9, value='Yes' if r.get('AllowDelete') else 'No')
        ws.cell(row=rn, column=10, value='Yes' if r.get('AllowView') else 'No')

    for col_letter, width in [('A', 8), ('B', 18), ('C', 26), ('D', 24), ('E', 24), ('F', 30), ('G', 9), ('H', 9), ('I', 9), ('J', 9)]:
        ws.column_dimensions[col_letter].width = width

    out = io.BytesIO()
    wb.save(out)
    out.seek(0)
    fname = safe_filename(f"Module_Rights_Detail_{datetime.now().strftime('%Y%m%d')}", ext='.xlsx')
    return send_file(
        out,
        as_attachment=True,
        download_name=fname,
        mimetype='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',
    )


# ---------------------------------------------------------------------------
# 9. LOCATION MASTER ATTACHMENT DOWNLOAD (downloadattachment.aspx parity)
# ---------------------------------------------------------------------------
@umm_bp.route('/location_attachment/<loc_id>', methods=['GET'])
@permission_required('Location Master')
def location_attachment(loc_id):
    lid = safe_str(loc_id, 15)
    row = DB.fetch_one(
        "SELECT filename, contenttype, attachment FROM Location_Mst WHERE pk_locid = ?",
        [lid],
    )
    if not row or not row.get('attachment'):
        flash("No uploaded attachment found for this location.", "warning")
        return redirect(url_for('umm.location_master'))
    fname = safe_filename(row.get('filename') or f"location_{lid}.bin")
    ctype = safe_str(row.get('contenttype'), 100) or 'application/octet-stream'
    return send_file(
        io.BytesIO(bytes(row['attachment'])),
        as_attachment=True,
        download_name=fname,
        mimetype=ctype,
    )


# ---------------------------------------------------------------------------
# 10. USER WISE LOG CRYSTAL REPORT PDF (Live Admin_UserLoginDetail_Rpt.aspx)
# ---------------------------------------------------------------------------
@umm_bp.route('/user_wise_log/pdf', methods=['GET'])
@permission_required('User Wise Log')
def user_wise_log_pdf():
    from app.report_engine import generate_crystal_pdf

    sel_user = safe_str(request.args.get('user_id'), 20)
    today = datetime.now().strftime('%Y-%m-%d')
    from_date = safe_date_iso(request.args.get('from_date')) or today
    to_date = safe_date_iso(request.args.get('to_date')) or today
    if from_date > to_date:
        from_date, to_date = to_date, from_date

    where = ["L.logintime >= ?", "L.logintime < DATEADD(DAY, 1, CAST(? AS DATE))"]
    params = [from_date, to_date]
    user_label = "All Users"
    if sel_user:
        where.append("L.fk_userid = ?")
        params.append(sel_user)
        urow = DB.fetch_one("SELECT loginname, name FROM UM_Users_Mst WHERE pk_userId = ?", [sel_user])
        if urow:
            user_label = f"{urow.get('loginname') or ''} ({urow.get('name') or ''})".strip()

    rows = DB.fetch_all(
        f"""
        SELECT TOP 1000 U.loginname AS user_name, L.logintime, L.logouttime, L.UserIP
        FROM UM_UserLoginLog L
        LEFT JOIN UM_Users_Mst U ON L.fk_userid = U.pk_userId
        WHERE {' AND '.join(where)}
        ORDER BY L.logintime DESC
        """,
        params,
    )
    from_dmy = datetime.strptime(from_date, '%Y-%m-%d').strftime('%d/%m/%Y')
    to_dmy = datetime.strptime(to_date, '%Y-%m-%d').strftime('%d/%m/%Y')

    data = []
    for idx, r in enumerate(rows, 1):
        lt = r.get('logintime')
        lo = r.get('logouttime')
        data.append([
            str(idx),
            r.get('user_name') or '',
            lt.strftime('%d/%m/%Y %H:%M:%S') if hasattr(lt, 'strftime') else str(lt or ''),
            lo.strftime('%d/%m/%Y %H:%M:%S') if hasattr(lo, 'strftime') else str(lo or ''),
            r.get('UserIP') or '',
        ])

    pdf_buf = generate_crystal_pdf(
        title="USER LOGIN LOG DETAILS REPORT",
        subtitle=f"User: {user_label} | Period: {from_dmy} to {to_dmy}",
        headers=["S. No.", "User Name", "Login Time", "Logout Time", "IP Address"],
        rows=data,
        col_width_ratios=[45, 130, 130, 130, 100],
        landscape_mode=False,
        show_logo=True,
    )
    fname = safe_filename(f"User_Login_Log_{from_date}_to_{to_date}", ext='.pdf')
    return send_file(pdf_buf, mimetype='application/pdf', as_attachment=False, download_name=fname)


# ---------------------------------------------------------------------------
# 11. UNIFIED UMM MASTER CRYSTAL REPORTS PDF (Replaces all window.print())
# ---------------------------------------------------------------------------
_UMM_PRINT_MASTERS = {
    'district': ('District Master', 'LIST OF DISTRICTS'),
    'ddo': ('DDO Master', 'LIST OF DDO'),
    'office_type': ('Office Type Master', 'LIST OF OFFICE TYPE'),
    'location': ('Location Master', 'LIST OF LOCATION(S)'),
    'section': ('Section Master', 'LIST OF SECTIONS'),
    'department': ('Department Master', 'LIST OF DEPARTMENTS'),
    'class': ('Class Master', 'LIST OF CLASS DETAILS'),
    'grade': ('Grade Master', 'LIST OF GRADES'),
    'designation': ('Designation Master', 'LIST OF DESIGNATIONS'),
    'ddo_location_mapping': ('DDO Location Mapping', 'LIST OF DDO & LOCATION MAPPING'),
    'designation_specialization': ('Designation Specialization Master', 'LIST OF DESIGNATION SPECIALIZATION'),
}


@umm_bp.route('/print_master/<master_key>', methods=['GET'])
def print_master_pdf(master_key):
    from app.report_engine import generate_crystal_pdf

    key = safe_str(master_key, 40).lower()
    if key not in _UMM_PRINT_MASTERS:
        flash("Unknown master report.", "warning")
        return redirect(url_for('main.index'))

    page_caption, title = _UMM_PRINT_MASTERS[key]
    user_id = session['user_id']
    loc_id = session.get('selected_loc')
    perm = NavModel.check_permission(user_id, loc_id, page_caption)
    if not perm or not perm.get('AllowView'):
        flash("You do not have permission to view this report.", "danger")
        return redirect(url_for('main.index'))

    s_type = safe_str(request.args.get('s_type') or request.args.get('search_type'), 40)
    s_val = safe_str(request.args.get('s_val') or request.args.get('search_val'), 100)
    ddo_id = safe_str(request.args.get('ddo_id'), 15)

    headers, col_widths, data = [], [], []
    orientation = 'portrait'
    subtitle = f"Generated on {datetime.now().strftime('%d/%m/%Y %H:%M')}"

    if key == 'district':
        where, params = "", []
        if s_val and s_type == 'Code':
            where, params = " WHERE District_Code LIKE ?", [f"%{s_val}%"]
        elif s_val and s_type == 'Description':
            where, params = " WHERE Description LIKE ?", [f"%{s_val}%"]
        rows = DB.fetch_all(f"SELECT District_Code, Description FROM distric_mst {where} ORDER BY Description", params)
        headers, col_widths = ["S. No.", "Code", "Description"], [55, 120, 360]
        data = [[str(i), r.get('District_Code') or '', r.get('Description') or ''] for i, r in enumerate(rows, 1)]

    elif key == 'ddo':
        where, params = "", []
        if s_val:
            if s_type == 'DDO Code':
                where, params = " WHERE D.Code LIKE ?", [f"%{s_val}%"]
            elif s_type == 'District':
                where, params = " WHERE DIST.Description LIKE ?", [f"%{s_val}%"]
            elif s_type == 'Alias':
                where, params = " WHERE D.ddoAlias LIKE ?", [f"%{s_val}%"]
        rows = DB.fetch_all(
            f"""
            SELECT D.Code, D.Description, DIST.Description AS District,
                   CO.description AS ContOffice, D.ddoAlias
            FROM DDO_Mst D
            LEFT JOIN distric_mst DIST ON D.fk_districid = DIST.pk_districid
            LEFT JOIN Sal_ControllingOffice_Mst CO ON D.fk_Controllid = CO.pk_Controllid
            {where}
            ORDER BY TRY_CONVERT(INT, D.Code), D.Code, D.Description
            """,
            params,
        )
        orientation = 'landscape'
        headers = ["S. No.", "DDO Code", "Description", "District", "Controlling Office", "Alias"]
        col_widths = [45, 70, 260, 120, 210, 55]
        data = [
            [str(i), r.get('Code') or '', r.get('Description') or '', r.get('District') or '', r.get('ContOffice') or '', r.get('ddoAlias') or '']
            for i, r in enumerate(rows, 1)
        ]

    elif key == 'office_type':
        rows = DB.fetch_all("SELECT code, OfficeName FROM OfficeTypeMaster ORDER BY OfficeName")
        headers, col_widths = ["S. No.", "Code", "Description"], [55, 130, 350]
        data = [[str(i), r.get('code') or '', r.get('OfficeName') or ''] for i, r in enumerate(rows, 1)]

    elif key == 'location':
        where, params = "", []
        if s_val:
            if s_type == 'Location':
                where, params = " WHERE L.locname LIKE ?", [f"%{s_val}%"]
            elif s_type == 'Parent Location':
                where, params = " WHERE P.locname LIKE ?", [f"%{s_val}%"]
            elif s_type == 'Alias':
                where, params = " WHERE L.locationAlias LIKE ?", [f"%{s_val}%"]
            elif s_type == 'File Name':
                where, params = " WHERE L.filename LIKE ?", [f"%{s_val}%"]
        rows = DB.fetch_all(
            f"""
            SELECT L.locname, P.locname AS parent_name, L.locationAlias, L.filename
            FROM Location_Mst L
            LEFT JOIN Location_Mst P ON L.fk_locid = P.pk_locid
            {where}
            ORDER BY L.locname
            """,
            params,
        )
        orientation = 'landscape'
        headers, col_widths = ["S. No.", "Location", "Parent Location", "Alias", "File Name"], [45, 250, 230, 65, 170]
        data = [
            [str(i), r.get('locname') or '', r.get('parent_name') or '', (r.get('locationAlias') or '').strip(), r.get('filename') or '']
            for i, r in enumerate(rows, 1)
        ]

    elif key == 'section':
        rows = DB.fetch_all(
            """
            SELECT D.description AS dept_name, S.description,
                   E.empcode + ' ~ ' + E.empname AS officer_name, S.SectionAlias
            FROM SAL_Section_Mst S
            LEFT JOIN Department_Mst D ON S.fk_deptid = D.pk_deptid
            LEFT JOIN SAL_Employee_Mst E ON S.SOD_Id = E.pk_empid
            ORDER BY S.description
            """
        )
        orientation = 'landscape'
        headers, col_widths = ["S. No.", "Department", "Section", "Section Officer", "Alias"], [45, 210, 200, 225, 80]
        data = [
            [str(i), r.get('dept_name') or '', r.get('description') or '', r.get('officer_name') or '', r.get('SectionAlias') or '']
            for i, r in enumerate(rows, 1)
        ]

    elif key == 'department':
        where, params = "", []
        if s_val:
            where, params = " WHERE D.description LIKE ?", [f"%{s_val}%"]
        rows = DB.fetch_all(
            f"""
            SELECT D.description AS dept_name,
                   CASE WHEN E.empcode IS NOT NULL THEN E.empcode + ' ~ ' + E.empname ELSE '' END AS hod_name,
                   D.DeptAlias
            FROM Department_Mst D
            LEFT JOIN SAL_Employee_Mst E ON D.Hod_Id = E.pk_empid
            {where}
            ORDER BY D.description
            """,
            params,
        )
        headers, col_widths = ["S. No.", "Department", "HOD Name", "Alias"], [45, 210, 205, 75]
        data = [
            [str(i), r.get('dept_name') or '', r.get('hod_name') or '', r.get('DeptAlias') or '']
            for i, r in enumerate(rows, 1)
        ]

    elif key == 'class':
        rows = DB.fetch_all(
            """
            SELECT C.classname, G.gadnongad,
                   CASE WHEN C.isTeaching = 1 THEN 'Yes' ELSE 'No' END AS is_t,
                   CASE WHEN C.isOfficer = 1 THEN 'Yes' ELSE 'No' END AS is_nt
            FROM SAL_Class_Mst C
            LEFT JOIN SAL_GadNongad_Mst G ON C.fk_gadid = G.pk_gadid
            ORDER BY C.classname
            """
        )
        headers = ["S. No.", "Class Name", "Gad-Nongad", "Is Teaching?", "Is Non Teaching?"]
        col_widths = [50, 145, 160, 90, 90]
        data = [[str(i), r.get('classname') or '', r.get('gadnongad') or '', r.get('is_t') or 'No', r.get('is_nt') or 'No'] for i, r in enumerate(rows, 1)]

    elif key == 'grade':
        rows = DB.fetch_all("SELECT gradedetails, gradepay, inctype FROM SAL_Grade_Mst ORDER BY gradename")
        headers, col_widths = ["S. No.", "Grade Details", "Grade Pay", "Increment Type"], [50, 285, 90, 110]
        data = [
            [str(i), r.get('gradedetails') or '', str(r.get('gradepay') or 0), 'Percent' if r.get('inctype') == 'P' else 'Fix Amount']
            for i, r in enumerate(rows, 1)
        ]

    elif key == 'designation':
        rows = DB.fetch_all(
            """
            SELECT D.designation, C.description AS cat_name, CL.classname,
                   G.gradedetails, D.senioritylevel, D.retireage
            FROM SAL_Designation_Mst D
            LEFT JOIN SAL_DesignationCat_Mst C ON D.fk_desgcat = C.pk_desgcat
            LEFT JOIN SAL_Class_Mst CL ON D.fk_classId = CL.pk_classid
            LEFT JOIN SAL_Grade_Mst G ON D.fk_gradeid = G.pk_gradeid
            ORDER BY D.designation
            """
        )
        orientation = 'landscape'
        headers = ["S. No.", "Designation Name", "Category", "Class", "Grade", "Sen. Level", "Retire Age"]
        col_widths = [40, 185, 175, 65, 185, 55, 55]
        data = [
            [str(i), r.get('designation') or '', r.get('cat_name') or '', r.get('classname') or '', r.get('gradedetails') or '', str(r.get('senioritylevel') or ''), str(r.get('retireage') or '')]
            for i, r in enumerate(rows, 1)
        ]

    elif key == 'ddo_location_mapping':
        where, params = ["1=1"], []
        if ddo_id:
            where.append("M.fk_ddoid = ?"); params.append(ddo_id)
        elif s_val and s_type == 'DDOName':
            where.append("D.Description LIKE ?"); params.append(f"%{s_val}%")
        elif s_val and s_type == 'LocName':
            where.append("L.locname LIKE ?"); params.append(f"%{s_val}%")
        rows = DB.fetch_all(
            f"""
            SELECT D.Description AS ddo, L.locname AS location
            FROM DDO_Loc_Mapping M
            LEFT JOIN DDO_Mst D ON M.fk_ddoid = D.pk_ddoid
            LEFT JOIN Location_Mst L ON M.fk_locid = L.pk_locid
            WHERE {' AND '.join(where)}
            ORDER BY D.Description, L.locname
            """,
            params,
        )
        headers, col_widths = ["S. No.", "DDO", "Location"], [55, 240, 240]
        data = [[str(i), r.get('ddo') or '', r.get('location') or ''] for i, r in enumerate(rows, 1)]

    elif key == 'designation_specialization':
        where, params = "", []
        if s_val:
            where, params = " WHERE Branchname LIKE ?", [f"%{s_val}%"]
        rows = DB.fetch_all(f"SELECT Branchname FROM SMS_BranchMst {where} ORDER BY Branchname", params)
        headers, col_widths = ["S. No.", "Desig. Specialization"], [60, 475]
        data = [[str(i), r.get('Branchname') or ''] for i, r in enumerate(rows, 1)]

    pdf_buf = generate_crystal_pdf(
        title=title,
        subtitle=f"{subtitle} | Total Records: {len(data)}",
        headers=headers,
        rows=data,
        col_width_ratios=col_widths,
        landscape_mode=(orientation == 'landscape'),
        show_logo=True,
    )
    fname = safe_filename(f"UMM_{key}_Master", ext='.pdf')
    return send_file(pdf_buf, mimetype='application/pdf', as_attachment=False, download_name=fname)


# ---------------------------------------------------------------------------
# 12. FULL USER ACTIVITY AUDIT TRAIL EXPORTS (Excel + PDF)
# ---------------------------------------------------------------------------
@umm_bp.route('/audit_trail/export', methods=['GET'])
@permission_required('User Wise Log')
def audit_trail_export():
    from app.models.audit import AuditModel
    from app.blueprints.budget_reports_pdf import build_styled_excel_bytes

    sel_user = safe_str(request.args.get('user_id'), 25)
    action_filter = safe_str(request.args.get('action_filter'), 30)
    form_filter = safe_str(request.args.get('form_filter'), 80)
    ip_filter = safe_str(request.args.get('ip_filter'), 40)
    from_date = safe_date_iso(request.args.get('from_date')) or ''
    to_date = safe_date_iso(request.args.get('to_date')) or ''

    rows, _ = AuditModel.search_audit_trail(
        user_id=sel_user, action_filter=action_filter, form_filter=form_filter,
        ip_filter=ip_filter, from_date=from_date, to_date=to_date, page=1, per_page=2000,
    )
    headers = ['S.No.', 'Date & Time', 'Login ID', 'User Name', 'Action', 'Form / Page', 'Record Key', 'IP Address', 'Browser', 'Location', 'Details']
    xl_rows = []
    for i, r in enumerate(rows, 1):
        ad = r.get('actiondate')
        xl_rows.append([
            i,
            ad.strftime('%d/%m/%Y %H:%M:%S') if hasattr(ad, 'strftime') else safe_excel_cell(ad or ''),
            safe_excel_cell(r.get('loginname') or ''),
            safe_excel_cell(r.get('full_name') or ''),
            safe_excel_cell(r.get('action') or ''),
            safe_excel_cell(r.get('formname') or ''),
            safe_excel_cell(r.get('primarykey') or ''),
            safe_excel_cell(r.get('IPaddress') or ''),
            safe_excel_cell(r.get('IEversion') or ''),
            safe_excel_cell(r.get('loc_name') or ''),
            safe_excel_cell(r.get('details') or ''),
        ])
    raw_xl = build_styled_excel_bytes(
        headers=headers,
        rows=xl_rows,
        title='CCS HAU ERP — FULL USER ACTIVITY AUDIT TRAIL',
        subtitle=f"Period: {from_date or 'All'} to {to_date or 'All'} | Records: {len(xl_rows)}",
        sheet_name='Audit Trail',
    )
    fname = safe_filename(f"User_Audit_Trail_{datetime.now().strftime('%Y%m%d')}.xlsx", default="User_Audit_Trail.xlsx", ext=".xlsx")
    return send_file(
        io.BytesIO(raw_xl),
        as_attachment=True,
        download_name=fname,
        mimetype='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',
    )


@umm_bp.route('/audit_trail/pdf', methods=['GET'])
@permission_required('User Wise Log')
def audit_trail_pdf():
    from app.models.audit import AuditModel
    from app.report_engine import generate_crystal_pdf

    sel_user = safe_str(request.args.get('user_id'), 25)
    action_filter = safe_str(request.args.get('action_filter'), 30)
    form_filter = safe_str(request.args.get('form_filter'), 80)
    ip_filter = safe_str(request.args.get('ip_filter'), 40)
    from_date = safe_date_iso(request.args.get('from_date')) or ''
    to_date = safe_date_iso(request.args.get('to_date')) or ''

    rows, _ = AuditModel.search_audit_trail(
        user_id=sel_user, action_filter=action_filter, form_filter=form_filter,
        ip_filter=ip_filter, from_date=from_date, to_date=to_date, page=1, per_page=500,
    )
    data = []
    for i, r in enumerate(rows, 1):
        ad = r.get('actiondate')
        data.append([
            str(i),
            ad.strftime('%d/%m/%Y %H:%M:%S') if hasattr(ad, 'strftime') else str(ad or ''),
            r.get('loginname') or '',
            r.get('action') or '',
            (r.get('formname') or '')[:48],
            r.get('primarykey') or '-',
            r.get('IPaddress') or '',
            r.get('IEversion') or '',
        ])
    pdf_buf = generate_crystal_pdf(
        title='FULL USER ACTIVITY AUDIT TRAIL REPORT',
        subtitle=f"Period: {from_date or 'All'} to {to_date or 'All'} | Records: {len(data)}",
        headers=['S.No.', 'Date & Time', 'User', 'Action', 'Form / Page', 'Key', 'IP Address', 'Browser'],
        rows=data or [['-', 'No audit records found', '-', '-', '-', '-', '-', '-']],
        col_width_ratios=[35, 105, 80, 75, 195, 65, 90, 75],
        landscape_mode=True,
        show_logo=True,
    )
    fname = safe_filename(f"User_Audit_Trail_{datetime.now().strftime('%Y%m%d')}.pdf", default="User_Audit_Trail.pdf", ext=".pdf")
    return send_file(pdf_buf, mimetype='application/pdf', as_attachment=False, download_name=fname)


# ---------------------------------------------------------------------------
# 13. PER-USER 360-DEGREE FULL TRACK EXPORTS (PDF + Excel)
# ---------------------------------------------------------------------------
@umm_bp.route('/user_track/<target_user_id>/pdf', methods=['GET'])
@permission_required('User Wise Log')
def user_track_pdf(target_user_id):
    from app.models.audit import AuditModel
    from app.report_engine import generate_crystal_pdf

    dossier = AuditModel.get_user_full_track(target_user_id)
    if not dossier:
        flash("User record not found.", "warning")
        return redirect(url_for('umm.user_wise_log'))
    u = dossier['user']
    st = dossier['stats']
    rows = []
    idx = 0
    for mr in dossier['module_rights']:
        idx += 1
        rows.append([
            str(idx), 'RIGHTS', mr.get('locname') or '-', mr.get('modulename') or '-',
            f"View:{mr.get('view_pages') or 0} Add:{mr.get('add_pages') or 0} Upd:{mr.get('update_pages') or 0} Del:{mr.get('delete_pages') or 0}",
            '-',
        ])
    for lg in dossier['recent_logins'][:30]:
        idx += 1
        lt = lg.get('logintime')
        lo = lg.get('logouttime')
        rows.append([
            str(idx), 'LOGIN', lt.strftime('%d/%m/%Y %H:%M:%S') if hasattr(lt, 'strftime') else str(lt or ''),
            f"Logout: {lo.strftime('%d/%m/%Y %H:%M:%S') if hasattr(lo, 'strftime') else 'Active/Open'}",
            f"IP: {lg.get('UserIP') or '-'}",
            str(lg.get('pk_ulogid') or ''),
        ])
    for au in dossier['recent_audits'][:60]:
        idx += 1
        ad = au.get('actiondate')
        rows.append([
            str(idx), au.get('action') or 'ACTION',
            ad.strftime('%d/%m/%Y %H:%M:%S') if hasattr(ad, 'strftime') else str(ad or ''),
            au.get('formname') or '-',
            f"IP: {au.get('IPaddress') or '-'} | {au.get('IEversion') or ''}",
            au.get('primarykey') or '-',
        ])
    pdf_buf = generate_crystal_pdf(
        title='COMPLETE 360-DEGREE USER TRACK & AUDIT DOSSIER',
        subtitle=f"User: {u.get('loginname')} ({u.get('name') or '-'}) | Role: {u.get('rolename') or '-'} | Total Logins: {st['total_logins']} | Total Actions: {st['total_actions']}",
        headers=['S.No.', 'Type / Action', 'Timestamp / Location', 'Module / Form', 'IP / Browser / Rights', 'Key'],
        rows=rows or [['-', 'No activity recorded', '-', '-', '-', '-']],
        col_width_ratios=[35, 80, 125, 220, 185, 75],
        landscape_mode=True,
        show_logo=True,
    )
    fname = safe_filename(f"User_Track_{u.get('loginname') or target_user_id}.pdf", default="User_Track.pdf", ext=".pdf")
    return send_file(pdf_buf, mimetype='application/pdf', as_attachment=False, download_name=fname)


@umm_bp.route('/user_track/<target_user_id>/excel', methods=['GET'])
@permission_required('User Wise Log')
def user_track_excel(target_user_id):
    from app.models.audit import AuditModel
    from app.blueprints.budget_reports_pdf import build_styled_excel_bytes

    dossier = AuditModel.get_user_full_track(target_user_id)
    if not dossier:
        flash("User record not found.", "warning")
        return redirect(url_for('umm.user_wise_log'))
    u = dossier['user']
    st = dossier['stats']
    headers = ['S.No.', 'Category', 'Date & Time', 'Action / Module', 'Form / Location', 'Record Key', 'IP Address', 'Browser / Rights Summary']
    xl_rows = []
    idx = 0
    for mr in dossier['module_rights']:
        idx += 1
        xl_rows.append([
            idx, 'MODULE RIGHTS', '-',
            safe_excel_cell(mr.get('modulename') or ''),
            safe_excel_cell(mr.get('locname') or ''),
            safe_excel_cell(str(mr.get('pk_moduleId') or '')),
            '-',
            f"View:{mr.get('view_pages') or 0}, Add:{mr.get('add_pages') or 0}, Upd:{mr.get('update_pages') or 0}, Del:{mr.get('delete_pages') or 0}",
        ])
    for lg in dossier['recent_logins']:
        idx += 1
        lt = lg.get('logintime')
        lo = lg.get('logouttime')
        xl_rows.append([
            idx, 'LOGIN SESSION',
            lt.strftime('%d/%m/%Y %H:%M:%S') if hasattr(lt, 'strftime') else '',
            'LOGIN',
            f"Logout: {lo.strftime('%d/%m/%Y %H:%M:%S') if hasattr(lo, 'strftime') else 'Open'}",
            str(lg.get('pk_ulogid') or ''),
            safe_excel_cell(lg.get('UserIP') or ''),
            f"{lg.get('duration_sec')} sec" if lg.get('duration_sec') is not None else 'Active',
        ])
    for au in dossier['recent_audits']:
        idx += 1
        ad = au.get('actiondate')
        xl_rows.append([
            idx, 'AUDIT ACTION',
            ad.strftime('%d/%m/%Y %H:%M:%S') if hasattr(ad, 'strftime') else '',
            safe_excel_cell(au.get('action') or ''),
            safe_excel_cell(au.get('formname') or ''),
            safe_excel_cell(au.get('primarykey') or ''),
            safe_excel_cell(au.get('IPaddress') or ''),
            safe_excel_cell(f"{au.get('IEversion') or ''} | {au.get('details') or ''}"),
        ])
    raw_xl = build_styled_excel_bytes(
        headers=headers,
        rows=xl_rows,
        title=f"FULL USER TRACK DOSSIER — {u.get('loginname')} ({u.get('name') or ''})",
        subtitle=f"Role: {u.get('rolename') or '-'} | Total Logins: {st['total_logins']} | Total Actions: {st['total_actions']}",
        sheet_name='User Track',
    )
    fname = safe_filename(f"User_Track_{u.get('loginname') or target_user_id}.xlsx", default="User_Track.xlsx", ext=".xlsx")
    return send_file(
        io.BytesIO(raw_xl),
        as_attachment=True,
        download_name=fname,
        mimetype='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',
    )
