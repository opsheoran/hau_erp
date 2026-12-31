from flask import Blueprint, render_template, request, redirect, url_for, flash, session, jsonify
from app.db import DB
from app.models import NavModel
from app.security import (
    date_id_15,
    is_portal_admin,
    next_prefixed_id,
    safe_date_iso,
    safe_filename,
    safe_int,
    safe_str,
)
from functools import wraps
from datetime import datetime
from app.utils import get_pagination, to_int
import hashlib
import os

umm_bp = Blueprint('umm', __name__)

UMM_MENU_CONFIG = {
    'Create Masters': {
        'Masters': {
            'Create Masters': [
                'District Master', 'DDO Master', 'Office Type Master', 'Location Master',
                'Section Master', 'Department Master', 'Class Master', 'Grade Master',
                'Designation Master', 'Religion Master', 'DDO Location Mapping',
                'Country State District City Master', 'Designation Specialization Master',
                'Controlling Office Master'
            ]
        }
    },
    'Manage Users': {
        'User Management': {
            'Manage Users': [
                'User Master', 'Reset Password', 'Manage Page Rights', 'Page Type Master',
                'Role Page Rights', 'Role Level Master', 'Role Master', 'PageType-Role Link',
                'Module Master', 'Web Page Master', 'User Login Management', 'Module Rights Detail',
                'Fetch Password', 'Multiple Users Page Rights'
            ]
        }
    },
    'View User Logs': {
        'Logs': {
            'View User Logs': ['User Wise Log', 'Send Message']
        }
    },
    'Backup': {
        'Database': {
            'Backup': ['Database Backup']
        }
    },
    'Other Configurations': {
        'Security': {
            'Other Configurations': ['Password Policies']
        }
    },
    'Farms/Plants': {
        'Farms/Plants': {
            'Farms/Plants': [
                'Scheme Master',
                'User Location Scheme Map',
                'Financial Year Master',
                'Change Financial Year',
            ]
        }
    },
}


def _has_umm_access():
    """Verify current user has User Management (Module 30) authorization (OWASP A01)."""
    uid = session.get('user_id')
    if not uid:
        return False
    if is_portal_admin(uid):
        return True
    loc_id = session.get('selected_loc')
    try:
        mods = NavModel.get_user_modules(uid, loc_id) or []
        if any(str(m.get('pk_moduleId')) == '30' for m in mods):
            return True
    except Exception:
        pass
    return False


@umm_bp.before_request
def ensure_module():
    if 'user_id' not in session:
        if (request.path or '').startswith('/umm/api/'):
            return jsonify({'error': 'Authentication required'}), 401
        return redirect(url_for('auth.login'))
    if (request.path or '').startswith('/umm/api/'):
        if not _has_umm_access():
            return jsonify({'error': 'Forbidden: User Management privileges required'}), 403
    session['current_module_id'] = 30
    session['ui_mode'] = 'standard'

def permission_required(page_caption):
    def decorator(f):
        @wraps(f)
        def decorated_function(*args, **kwargs):
            if 'user_id' not in session:
                return redirect(url_for('auth.login'))
            user_id = session['user_id']
            loc_id = session.get('selected_loc')
            perm = NavModel.check_permission(user_id, loc_id, page_caption)
            if not perm or not perm.get('AllowView'):
                flash(f'Access Denied: You do not have View right for "{page_caption}" at this location.', 'perm_denied')
                return redirect(url_for('main.index'))
            if request.method == 'POST':
                action = (request.form.get('action') or '').strip().upper()
                write_actions = {
                    'SAVE', 'SUBMIT', 'ADD', 'CREATE', 'INSERT', 'UPDATE',
                    'EDIT', 'DELETE', 'REMOVE', 'UPLOAD', 'CHANGE', 'ADD_DETAIL', 'DELETE_DETAIL'
                }
                if action in write_actions:
                    if action in {'DELETE', 'REMOVE', 'DELETE_DETAIL'} and not perm.get('AllowDelete'):
                        flash(f'Access Denied: You do not have Delete right for "{page_caption}".', 'perm_denied')
                        return redirect(url_for('main.index'))
                    if action in {'ADD', 'CREATE', 'INSERT', 'ADD_DETAIL'} and not perm.get('AllowAdd'):
                        flash(f'Access Denied: You do not have Add right for "{page_caption}".', 'perm_denied')
                        return redirect(url_for('main.index'))
                    if action in {'SAVE', 'SUBMIT', 'UPDATE', 'EDIT', 'UPLOAD', 'CHANGE'} and not (perm.get('AllowAdd') or perm.get('AllowUpdate')):
                        flash(f'Access Denied: You do not have Add/Update right for "{page_caption}".', 'perm_denied')
                        return redirect(url_for('main.index'))
            return f(*args, **kwargs)
        return decorated_function
    return decorator

# --- DDO MASTER ---
@umm_bp.route('/ddo_master', methods=['GET', 'POST'])
@permission_required('DDO Master')
def ddo_master():
    user_id = session['user_id']; loc_id = session.get('selected_loc'); perm = NavModel.check_permission(user_id, loc_id, 'DDO Master')
    if request.method == 'POST':
        action = (request.form.get('action') or '').strip().upper()
        if action == 'DELETE':
            delete_id = request.form.get('delete_id')
            try:
                DB.execute("DELETE FROM DDO_Mst WHERE pk_ddoid = ?", [delete_id])
                flash("DDO deleted successfully.", "success")
            except Exception: flash("Operation could not be completed. Record may be in use or invalid.", "danger")
            return redirect(url_for('umm.ddo_master'))
        
        edit_id = safe_str(request.form.get('edit_id'), 15)
        code = safe_str(request.form.get('code'), 15)
        desc = safe_str(request.form.get('description'), 100)
        dated = safe_date_iso(request.form.get('dated'))
        alias = safe_str(request.form.get('alias'), 2) or (code[:2] if code else 'DD')
        tan = safe_str(request.form.get('tan'), 20)
        dist_id = safe_int(request.form.get('district_id'), 0, 0) or None
        cont_off_id = safe_str(request.form.get('controlling_id'), 15) or None
        officer_id = safe_str(request.form.get('officer_id'), 15) or None
        address1 = safe_str(request.form.get('address1'), 250)
        address2 = safe_str(request.form.get('address2'), 250)
        remarks = safe_str(request.form.get('remarks'), 500)
        dt_id = date_id_15()

        params = [code, desc, dated, alias, tan, dist_id, cont_off_id, officer_id, address1, address2, remarks]
        try:
            if edit_id:
                DB.execute("""
                    UPDATE DDO_Mst SET Code=?, Description=?, Dated=?, ddoAlias=?, TANNo=?,
                           fk_districid=?, fk_Controllid=?, fk_DDOOfficerID=?, Address1=?, Address2=?, Remarks=?,
                           fk_updUserID=?, fk_updDateID=?
                    WHERE pk_ddoid=?
                """, params + [user_id, dt_id, edit_id])
                flash("Record Updated Successfully !", "success")
            else:
                new_id = next_prefixed_id('DDO_Mst', 'pk_ddoid', 'DD-')
                DB.execute("""
                    INSERT INTO DDO_Mst (pk_ddoid, Code, Description, Dated, ddoAlias, TANNo,
                           fk_districid, fk_Controllid, fk_DDOOfficerID, Address1, Address2, Remarks,
                           fk_insUserID, fk_updUserID, fk_insDateID, fk_updDateID)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """, [new_id] + params + [user_id, user_id, dt_id, dt_id])
                flash("Record Saved Successfully !", "success")
        except Exception: flash("Operation could not be completed. Record may be in use or invalid.", "danger")
        return redirect(url_for('umm.ddo_master'))

    s_type = safe_str(request.args.get('s_type'), 30) or '--Select--'
    s_val = safe_str(request.args.get('s_val'), 100)
    where_sql = ""
    w_params = []
    if s_val:
        if s_type == 'DDO Code':
            where_sql = " WHERE D.Code LIKE ?"; w_params.append(f"%{s_val}%")
        elif s_type == 'District':
            where_sql = " WHERE DIST.Description LIKE ?"; w_params.append(f"%{s_val}%")
        elif s_type == 'Alias':
            where_sql = " WHERE D.ddoAlias LIKE ?"; w_params.append(f"%{s_val}%")
        else:
            where_sql = " WHERE (D.Code LIKE ? OR D.Description LIKE ? OR DIST.Description LIKE ?)"
            w_params.extend([f"%{s_val}%", f"%{s_val}%", f"%{s_val}%"])

    page = safe_int(request.args.get('page'), 1, 1, 10000)
    pagination, sql_limit = get_pagination(
        "DDO_Mst D LEFT JOIN distric_mst DIST ON D.fk_districid = DIST.pk_districid",
        page, where=where_sql, params=w_params,
        order_by="ORDER BY TRY_CONVERT(INT, D.Code), D.Code, D.Description"
    )
    ddos = DB.fetch_all(f"""
        SELECT D.pk_ddoid as id, D.Code, D.Description, DIST.Description as District, 
               CO.description as ContOffice, D.ddoAlias
        FROM DDO_Mst D
        LEFT JOIN distric_mst DIST ON D.fk_districid = DIST.pk_districid
        LEFT JOIN Sal_ControllingOffice_Mst CO ON D.fk_Controllid = CO.pk_Controllid
        {where_sql}
        {sql_limit}
    """, w_params)
    districts = DB.fetch_all("SELECT pk_districid as id, Description as name FROM distric_mst ORDER BY Description")
    cont_offices = DB.fetch_all("SELECT pk_Controllid as id, description as name FROM Sal_ControllingOffice_Mst ORDER BY description")
    
    edit_data = None; edit_id = request.args.get('edit_id')
    if edit_id:
        edit_data = DB.fetch_one("""
            SELECT D.*, E.empcode + ' ~ ' + E.empname as officer_name 
            FROM DDO_Mst D 
            LEFT JOIN SAL_Employee_Mst E ON D.fk_DDOOfficerID = E.pk_empid 
            WHERE D.pk_ddoid = ?
        """, [edit_id])
        if edit_data and edit_data.get('Dated') and hasattr(edit_data['Dated'], 'strftime'):
            edit_data['Dated_dmy'] = edit_data['Dated'].strftime('%d/%m/%Y')
        
    return render_template('umm/ddo_master.html', ddos=ddos, districts=districts, cont_offices=cont_offices, edit_data=edit_data, perm=perm, pagination=pagination, s_type=s_type, s_val=s_val)

# --- OFFICE TYPE MASTER ---
@umm_bp.route('/office_type_master', methods=['GET', 'POST'])
@permission_required('Office Type Master')
def office_type_master():
    user_id = session['user_id']; loc_id = session.get('selected_loc'); perm = NavModel.check_permission(user_id, loc_id, 'Office Type Master')
    if request.method == 'POST':
        action = (request.form.get('action') or '').strip().upper()
        if action == 'DELETE':
            delete_id = request.form.get('delete_id')
            try:
                DB.execute("DELETE FROM OfficeTypeMaster WHERE OfficeTypeID = ?", [delete_id])
                flash("Office Type deleted successfully.", "success")
            except Exception: flash("Operation could not be completed. Record may be in use or invalid.", "danger")
            return redirect(url_for('umm.office_type_master'))
        
        name = request.form.get('name'); code = request.form.get('code'); edit_id = request.form.get('edit_id')
        try:
            if edit_id:
                DB.execute("UPDATE OfficeTypeMaster SET OfficeName = ?, code = ? WHERE OfficeTypeID = ?", [name, code, edit_id])
                flash("Record Updated Successfully !", "success")
            else:
                DB.execute("INSERT INTO OfficeTypeMaster (OfficeName, code) VALUES (?, ?)", [name, code])
                flash("Record Saved Successfully !", "success")
        except Exception: flash("Operation could not be completed. Record may be in use or invalid.", "danger")
        return redirect(url_for('umm.office_type_master'))
    
    page = safe_int(request.args.get('page'), 1, 1, 10000); pagination, sql_limit = get_pagination("OfficeTypeMaster", page, order_by="ORDER BY OfficeName")
    types = DB.fetch_all(f"SELECT OfficeTypeID as id, OfficeName as name, code FROM OfficeTypeMaster {sql_limit}")
    edit_data = None; edit_id = request.args.get('edit_id')
    if edit_id: edit_data = DB.fetch_one("SELECT OfficeTypeID as id, OfficeName as name, code FROM OfficeTypeMaster WHERE OfficeTypeID = ?", [edit_id])
    return render_template('umm/office_type_master.html', types=types, edit_data=edit_data, perm=perm, pagination=pagination)

# --- SECTION MASTER ---
@umm_bp.route('/section_master', methods=['GET', 'POST'])
@permission_required('Section Master')
def section_master():
    user_id = session['user_id']; loc_id = session.get('selected_loc'); perm = NavModel.check_permission(user_id, loc_id, 'Section Master')
    if request.method == 'POST':
        action = (request.form.get('action') or '').strip().upper()
        if action == 'DELETE':
            delete_id = request.form.get('delete_id')
            try:
                DB.execute("DELETE FROM SAL_Section_Mst WHERE pk_sectionid = ?", [delete_id])
                flash("Section deleted successfully.", "success")
            except Exception: flash("Operation could not be completed. Record may be in use or invalid.", "danger")
            return redirect(url_for('umm.section_master'))
        
        edit_id = safe_str(request.form.get('edit_id'), 15)
        dept_id = safe_str(request.form.get('dept_id'), 15) or None
        description = safe_str(request.form.get('description'), 100)
        sod_id = safe_str(request.form.get('sod_id'), 15) or None
        email = safe_str(request.form.get('email'), 100)
        alias = safe_str(request.form.get('alias'), 4)
        
        try:
            if edit_id:
                DB.execute("""
                    UPDATE SAL_Section_Mst 
                    SET description = ?, fk_deptid = ?, SOD_Id = ?, Email_Id = ?, SectionAlias = ? 
                    WHERE pk_sectionid = ?
                """, [description, dept_id, sod_id, email, alias, edit_id])
                flash("Record Updated Successfully !", "success")
            else:
                new_id = next_prefixed_id('SAL_Section_Mst', 'pk_sectionid', 'SE-')
                DB.execute("""
                    INSERT INTO SAL_Section_Mst (pk_sectionid, description, fk_deptid, SOD_Id, Email_Id, SectionAlias)
                    VALUES (?, ?, ?, ?, ?, ?)
                """, [new_id, description, dept_id, sod_id, email, alias])
                flash("Record Saved Successfully !", "success")
        except Exception: flash("Operation could not be completed. Record may be in use or invalid.", "danger")
        return redirect(url_for('umm.section_master'))

    page = safe_int(request.args.get('page'), 1, 1, 10000); pagination, sql_limit = get_pagination("SAL_Section_Mst S", page, order_by="ORDER BY S.description")
    sections = DB.fetch_all(f"""
        SELECT S.pk_sectionid as id, S.description, D.description as dept_name, 
               E.empcode + ' ~ ' + E.empname as officer_name, S.SectionAlias as alias
        FROM SAL_Section_Mst S
        LEFT JOIN Department_Mst D ON S.fk_deptid = D.pk_deptid
        LEFT JOIN SAL_Employee_Mst E ON S.SOD_Id = E.pk_empid
        {sql_limit}
    """)
    departments = DB.fetch_all("SELECT pk_deptid as id, description as name FROM Department_Mst ORDER BY description")
    
    edit_data = None; edit_id = request.args.get('edit_id')
    if edit_id:
        edit_data = DB.fetch_one("""
            SELECT S.*, E.empcode + ' ~ ' + E.empname as officer_name 
            FROM SAL_Section_Mst S 
            LEFT JOIN SAL_Employee_Mst E ON S.SOD_Id = E.pk_empid 
            WHERE S.pk_sectionid = ?
        """, [edit_id])
        
    return render_template('umm/section_master.html', sections=sections, departments=departments, edit_data=edit_data, perm=perm, pagination=pagination)

# --- GRADE MASTER ---
@umm_bp.route('/grade_master', methods=['GET', 'POST'])
@permission_required('Grade Master')
def grade_master():
    user_id = session['user_id']; loc_id = session.get('selected_loc'); perm = NavModel.check_permission(user_id, loc_id, 'Grade Master')
    
    if request.method == 'POST':
        action = (request.form.get('action') or '').strip().upper()
        edit_id = request.form.get('edit_id')
        
        if action == 'DELETE':
            delete_id = request.form.get('delete_id')
            try:
                DB.execute("DELETE FROM SAL_Grade_Mst WHERE pk_gradeid = ?", [delete_id])
                DB.execute("DELETE FROM Sal_Grade_Dtl WHERE fk_gradeid = ?", [delete_id])
                flash("Grade deleted successfully.", "success")
            except Exception: flash("Operation could not be completed. Record may be in use or invalid.", "danger")
            return redirect(url_for('umm.grade_master'))
        
        if action == 'ADD_DETAIL':
            if not edit_id:
                flash("Please save the Grade Master first before adding details.", "warning")
                return redirect(url_for('umm.grade_master'))
            
            detail_id = request.form.get('detail_id')
            g1 = request.form.get('g1') or 0
            g2 = request.form.get('g2') or 0
            g3 = request.form.get('g3') or 0
            g4 = request.form.get('g4') or 0
            g5 = request.form.get('g5') or 0
            g6 = request.form.get('g6') or 0
            order = request.form.get('order') or 1
            
            try:
                if detail_id:
                    DB.execute("""
                        UPDATE Sal_Grade_Dtl 
                        SET G1amount=?, G2amount=?, G3amount=?, G4amount=?, G5amount=?, G6amount=?, Gorder=?
                        WHERE pk_gdtlid=?
                    """, [g1, g2, g3, g4, g5, g6, order, detail_id])
                    flash("Detail Updated Successfully !", "success")
                else:
                    DB.execute("""
                        INSERT INTO Sal_Grade_Dtl (fk_gradeid, G1amount, G2amount, G3amount, G4amount, G5amount, G6amount, Gorder)
                        VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                    """, [edit_id, g1, g2, g3, g4, g5, g6, order])
                    flash("Detail Added Successfully !", "success")
            except Exception: flash("Operation could not be completed. Record may be in use or invalid.", "danger")
            return redirect(url_for('umm.grade_master', edit_id=edit_id))

        if action == 'DELETE_DETAIL':
            detail_id = request.form.get('detail_id')
            try:
                DB.execute("DELETE FROM Sal_Grade_Dtl WHERE pk_gdtlid = ?", [detail_id])
                flash("Detail Deleted Successfully !", "success")
            except Exception: flash("Operation could not be completed. Record may be in use or invalid.", "danger")
            return redirect(url_for('umm.grade_master', edit_id=edit_id))

        # Main Save/Update
        gname = safe_str(request.form.get('gname'), 150)
        gpay = safe_int(request.form.get('gpay'), 0, 0)
        inc_type = (safe_str(request.form.get('inc_type'), 1) or 'F')
        gcode = safe_str(request.form.get('gcode'), 15)
        remarks = safe_str(request.form.get('remarks'), 255)
        dt_id = date_id_15()

        try:
            if edit_id:
                DB.execute("""
                    UPDATE SAL_Grade_Mst
                    SET gradename = ?, gradedetails = ?, gradepay = ?, inctype = ?, gradecode = ?, remarks = ?,
                        fk_updUserID = ?, fk_updDateID = ?
                    WHERE pk_gradeid = ?
                """, [gname, gname or 'Grade', gpay, inc_type, gcode, remarks, user_id, dt_id, edit_id])
                flash("Record Updated Successfully !", "success")
            else:
                new_id = next_prefixed_id('SAL_Grade_Mst', 'pk_gradeid', 'GR-')
                DB.execute("""
                    INSERT INTO SAL_Grade_Mst
                        (pk_gradeid, gradename, gradedetails, gradepay, inctype, gradecode, remarks,
                         fk_insUserID, fk_updUserID, fk_insDateID, fk_updDateID)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """, [new_id, gname, gname or 'Grade', gpay, inc_type, gcode, remarks, user_id, user_id, dt_id, dt_id])
                flash("Record Saved Successfully !", "success")
                edit_id = new_id
        except Exception: flash("Operation could not be completed. Record may be in use or invalid.", "danger")
        return redirect(url_for('umm.grade_master', edit_id=edit_id))

    page = safe_int(request.args.get('page'), 1, 1, 10000); pagination, sql_limit = get_pagination("SAL_Grade_Mst", page, order_by="ORDER BY gradename")
    grades = DB.fetch_all(f"SELECT pk_gradeid as id, gradename, gradedetails, gradepay, inctype FROM SAL_Grade_Mst {sql_limit}")
    
    edit_data = None; details = []; edit_id = request.args.get('edit_id')
    if edit_id:
        edit_data = DB.fetch_one("SELECT * FROM SAL_Grade_Mst WHERE pk_gradeid = ?", [edit_id])
        details = DB.fetch_all("SELECT * FROM Sal_Grade_Dtl WHERE fk_gradeid = ? ORDER BY Gorder", [edit_id])
        
    return render_template('umm/grade_master.html', grades=grades, edit_data=edit_data, details=details, perm=perm, pagination=pagination)
# --- DESIGNATION MASTER ---
@umm_bp.route('/designation_master', methods=['GET', 'POST'])
@permission_required('Designation Master')
def designation_master():
    user_id = session['user_id']; loc_id = session.get('selected_loc'); perm = NavModel.check_permission(user_id, loc_id, 'Designation Master')
    if request.method == 'POST':
        action = (request.form.get('action') or '').strip().upper()
        if action == 'DELETE':
            delete_id = request.form.get('delete_id')
            try:
                DB.execute("DELETE FROM SAL_Designation_Mst WHERE pk_desgid = ?", [delete_id])
                flash("Designation deleted successfully.", "success")
            except Exception: flash("Operation could not be completed. Record may be in use or invalid.", "danger")
            return redirect(url_for('umm.designation_master'))
        
        edit_id = request.form.get('edit_id')
        name = request.form.get('name')
        grade_id = request.form.get('grade_id')
        cat_id = request.form.get('cat_id')
        class_id = request.form.get('class_id')
        retire_age = safe_int(request.form.get('retire_age'), 60, 18, 80)
        sen_level = safe_int(request.form.get('sen_level'), 1, 0, 9999)
        qualification = safe_str(request.form.get('qualification'), 255)
        remarks = safe_str(request.form.get('remarks'), 255)
        is_auth = 1 if request.form.get('is_auth') else 0
        next_desg = safe_str(request.form.get('next_desg'), 15) or None
        app_auth = safe_str(request.form.get('app_auth'), 25) or ''

        # Determine if teaching based on category (logic from live DB seems to link it)
        is_teaching = 1 if str(cat_id) == '9' else 0
        dt_id = date_id_15()

        params = [name, grade_id, cat_id, class_id, retire_age, sen_level, qualification, remarks, is_auth, next_desg, app_auth, is_teaching]
        try:
            if edit_id:
                DB.execute("""
                    UPDATE SAL_Designation_Mst
                    SET designation = ?, fk_gradeid = ?, fk_desgcat = ?, fk_classId = ?,
                        retireage = ?, senioritylevel = ?, qualification = ?, remarks = ?,
                        Chk_AppointingAuth = ?, fk_Prodesig = ?, Appointing_Auth = ?, isteaching = ?,
                        fk_updUserID = ?, fk_updDateID = ?
                    WHERE pk_desgid = ?
                """, params + [user_id, dt_id, edit_id])
                flash("Record Updated Successfully !", "success")
            else:
                new_id = next_prefixed_id('SAL_Designation_Mst', 'pk_desgid', 'DS-')
                DB.execute("""
                    INSERT INTO SAL_Designation_Mst (pk_desgid, designation, fk_gradeid, fk_desgcat, fk_classId,
                                                   retireage, senioritylevel, qualification, remarks,
                                                   Chk_AppointingAuth, fk_Prodesig, Appointing_Auth, isteaching,
                                                   fk_insUserID, fk_updUserID, fk_insDateID, fk_updDateID)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """, [new_id] + params + [user_id, user_id, dt_id, dt_id])
                flash("Record Saved Successfully !", "success")
        except Exception: flash("Operation could not be completed. Record may be in use or invalid.", "danger")
        return redirect(url_for('umm.designation_master'))

    page = safe_int(request.args.get('page'), 1, 1, 10000); pagination, sql_limit = get_pagination("SAL_Designation_Mst D", page, order_by="ORDER BY D.designation")
    designations = DB.fetch_all(f"""
        SELECT D.pk_desgid as id, D.designation as name, C.description as cat_name, 
               CL.classname as class_name, G.gradedetails as grade_name, 
               D.senioritylevel, D.retireage
        FROM SAL_Designation_Mst D
        LEFT JOIN SAL_DesignationCat_Mst C ON D.fk_desgcat = C.pk_desgcat
        LEFT JOIN SAL_Class_Mst CL ON D.fk_classId = CL.pk_classid
        LEFT JOIN SAL_Grade_Mst G ON D.fk_gradeid = G.pk_gradeid
        {sql_limit}
    """)
    
    grades = DB.fetch_all("SELECT pk_gradeid as id, gradedetails as name, gradepay FROM SAL_Grade_Mst ORDER BY gradedetails")
    categories = DB.fetch_all("SELECT pk_desgcat as id, description as name FROM SAL_DesignationCat_Mst ORDER BY OrderNo")
    classes = DB.fetch_all("SELECT pk_classid as id, classname as name FROM SAL_Class_Mst ORDER BY classname")
    all_desgs = DB.fetch_all("SELECT pk_desgid as id, designation as name FROM SAL_Designation_Mst ORDER BY designation")
    appointing_auths = DB.fetch_all("SELECT pk_desgid as id, designation as name FROM SAL_Designation_Mst WHERE Chk_AppointingAuth = 1 ORDER BY designation")
    
    edit_data = None; edit_id = request.args.get('edit_id')
    if edit_id:
        edit_data = DB.fetch_one("""
            SELECT D.*, ISNULL(G.gradepay, 0) as gradepay
            FROM SAL_Designation_Mst D
            LEFT JOIN SAL_Grade_Mst G ON D.fk_gradeid = G.pk_gradeid
            WHERE D.pk_desgid = ?
        """, [edit_id])
        
    return render_template('umm/designation_master.html', 
                           designations=designations, grades=grades, categories=categories, 
                           classes=classes, all_desgs=all_desgs, appointing_auths=appointing_auths,
                           edit_data=edit_data, perm=perm, pagination=pagination)

# --- CONTROLLING OFFICE MASTER ---
@umm_bp.route('/controlling_office_master', methods=['GET', 'POST'])
@permission_required('Controlling Office Master')
def controlling_office_master():
    user_id = session['user_id']; loc_id = session.get('selected_loc'); perm = NavModel.check_permission(user_id, loc_id, 'Controlling Office Master')
    emp_search_results = []
    
    if request.method == 'POST':
        action = (request.form.get('action') or '').strip().upper()
        
        if action == 'RESET':
            return redirect(url_for('umm.controlling_office_master'))
            
        if action == 'SEARCH_EMP':
            # Employee search logic for the popup/modal
            e_code = (request.form.get('s_emp_code') or '').strip()
            e_name = (request.form.get('s_emp_name') or '').strip()
            where_e = ["1=1"]
            params_e = []
            if e_code: where_e.append("empcode LIKE ?"); params_e.append(f"%{e_code}%")
            if e_name: where_e.append("empname LIKE ?"); params_e.append(f"%{e_name}%")
            emp_search_results = DB.fetch_all(f"SELECT TOP 20 pk_empid, empcode, empname FROM SAL_Employee_Mst WHERE {' AND '.join(where_e)}", params_e)
            # We'll need to return this to the template to show the results
        
        elif action == 'DELETE':
            if not perm.get('AllowDelete'):
                flash("You do not have permission to delete.", "danger")
                return redirect(url_for('umm.controlling_office_master'))
            delete_id = request.form.get('delete_id')
            try:
                DB.execute("DELETE FROM Sal_ControllingOffice_Mst WHERE pk_Controllid = ?", [delete_id])
                flash("Controlling Office deleted successfully.", "success")
            except Exception: flash("Operation could not be completed. Record may be in use or invalid.", "danger")
            return redirect(url_for('umm.controlling_office_master'))
        
        elif action == 'SAVE' or action == 'UPDATE':
            name = safe_str(request.form.get('name'), 100)
            officer_id = safe_str(request.form.get('officer_id'), 15) or None
            email = safe_str(request.form.get('email'), 15)
            alias = safe_str(request.form.get('alias'), 4)
            edit_id = safe_str(request.form.get('edit_id'), 15)
            
            if edit_id and not perm.get('AllowUpdate'):
                flash("You do not have permission to update.", "danger")
                return redirect(url_for('umm.controlling_office_master'))
            if not edit_id and not perm.get('AllowAdd'):
                flash("You do not have permission to add.", "danger")
                return redirect(url_for('umm.controlling_office_master'))
            
            params = [name, officer_id, email, alias]
            dt_id = date_id_15()
            try:
                if edit_id:
                    DB.execute("""
                        UPDATE Sal_ControllingOffice_Mst
                        SET description = ?, ControllingOfficer_Id = ?, Email_Id = ?, Alias = ?,
                            fk_updUserID = ?, fk_updDateID = ?
                        WHERE pk_Controllid = ?
                    """, params + [user_id, dt_id, edit_id])
                    flash("Record Updated Successfully !", "success")
                else:
                    new_id = next_prefixed_id('Sal_ControllingOffice_Mst', 'pk_Controllid', 'CO-')
                    DB.execute("""
                        INSERT INTO Sal_ControllingOffice_Mst
                            (pk_Controllid, description, ControllingOfficer_Id, Email_Id, Alias,
                             fk_insUserID, fk_updUserID, fk_insDateID, fk_updDateID)
                        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """, [new_id] + params + [user_id, user_id, dt_id, dt_id])
                    flash("Record Saved Successfully !", "success")
            except Exception: flash("Operation could not be completed. Record may be in use or invalid.", "danger")
            return redirect(url_for('umm.controlling_office_master'))

    page = safe_int(request.args.get('page'), 1, 1, 10000); pagination, sql_limit = get_pagination("Sal_ControllingOffice_Mst C", page, order_by="ORDER BY C.description")
    offices = DB.fetch_all(f"""
        SELECT C.pk_Controllid as id, C.description as name, 
               E.empcode + ' ~ ' + E.empname as officer_name, C.Alias
        FROM Sal_ControllingOffice_Mst C
        LEFT JOIN SAL_Employee_Mst E ON C.ControllingOfficer_Id = E.pk_empid
        {sql_limit}
    """)
    
    edit_data = None; edit_id = request.args.get('edit_id')
    if edit_id:
        edit_data = DB.fetch_one("""
            SELECT C.pk_Controllid as id, C.description as name, C.ControllingOfficer_Id as officer_id,
                   E.empcode + ' ~ ' + E.empname as officer_text, C.Email_Id as email, C.Alias
            FROM Sal_ControllingOffice_Mst C
            LEFT JOIN SAL_Employee_Mst E ON C.ControllingOfficer_Id = E.pk_empid
            WHERE C.pk_Controllid = ?
        """, [edit_id])
        
    return render_template('umm/controlling_office_master.html', 
                           offices=offices, edit_data=edit_data, perm=perm, 
                           pagination=pagination, emp_search_results=emp_search_results)

# --- DDO LOCATION MAPPING ---
@umm_bp.route('/ddo_location_mapping', methods=['GET', 'POST'])
@permission_required('DDO Location Mapping')
def ddo_location_mapping():
    user_id = session['user_id']; loc_id = session.get('selected_loc'); perm = NavModel.check_permission(user_id, loc_id, 'DDO Location Mapping')
    
    selected_ddo = request.args.get('ddo_id') or request.form.get('ddo_id')
    
    if request.method == 'POST':
        action = (request.form.get('action') or '').strip().upper()
        if action == 'DELETE':
            delete_id = request.form.get('delete_id')
            try:
                DB.execute("DELETE FROM DDO_Loc_Mapping WHERE pk_mapid = ?", [delete_id])
                flash("Mapping deleted successfully.", "success")
            except Exception: flash("Operation could not be completed. Record may be in use or invalid.", "danger")
            return redirect(url_for('umm.ddo_location_mapping'))
        
        edit_id = request.form.get('edit_id'); ddo_id = request.form.get('ddo_id'); loc_id_target = request.form.get('loc_id')
        try:
            if edit_id:
                DB.execute("UPDATE DDO_Loc_Mapping SET fk_ddoid = ?, fk_locid = ? WHERE pk_mapid = ?", [ddo_id, loc_id_target, edit_id])
                flash("Record Updated Successfully !", "success")
            else:
                existing = DB.fetch_one("SELECT pk_mapid FROM DDO_Loc_Mapping WHERE fk_ddoid = ? AND fk_locid = ?", [ddo_id, loc_id_target])
                if existing: flash("This mapping already exists.", "warning")
                else:
                    new_id = next_prefixed_id('DDO_Loc_Mapping', 'pk_mapid', 'DM-')
                    DB.execute("INSERT INTO DDO_Loc_Mapping (pk_mapid, fk_ddoid, fk_locid) VALUES (?, ?, ?)", [new_id, ddo_id, loc_id_target])
                    flash("Record Saved Successfully !", "success")
        except Exception: flash("Operation could not be completed. Record may be in use or invalid.", "danger")
        rargs = {}
        if request.args.get('page'):
            rargs['page'] = request.args.get('page')
        if request.args.get('ddo_id'):
            rargs['ddo_id'] = request.args.get('ddo_id')
        return redirect(url_for('umm.ddo_location_mapping', **rargs))

    # Search + Pagination
    s_type = request.args.get('s_type', '--Select--')
    s_val = (request.args.get('s_val') or '').strip()

    where = ["1=1"]
    params = []

    # Priority 1: Filter by selected DDO (onchange behavior)
    if selected_ddo:
        where.append("M.fk_ddoid = ?")
        params.append(selected_ddo)
    # Priority 2: Manual search filters
    elif s_val and s_type != '--Select--':
        if s_type == 'DDOName':
            where.append("D.Description LIKE ?")
            params.append(f"%{s_val}%")
        elif s_type == 'LocName':
            where.append("L.locname LIKE ?")
            params.append(f"%{s_val}%")

    page = safe_int(request.args.get('page'), 1, 1, 10000);
    pagination, sql_limit = get_pagination("DDO_Loc_Mapping M LEFT JOIN DDO_Mst D ON M.fk_ddoid = D.pk_ddoid LEFT JOIN Location_Mst L ON M.fk_locid = L.pk_locid",
                                           page, where=" WHERE "+" AND ".join(where), params=params, order_by="ORDER BY D.Description, L.locname")

    mappings = DB.fetch_all(f"""
        SELECT M.pk_mapid as id, D.Description as ddo, L.locname as location
        FROM DDO_Loc_Mapping M
        LEFT JOIN DDO_Mst D ON M.fk_ddoid = D.pk_ddoid
        LEFT JOIN Location_Mst L ON M.fk_locid = L.pk_locid
        WHERE {" AND ".join(where)}
        {sql_limit}
    """, params)

    ddos = DB.fetch_all("SELECT pk_ddoid as id, '[ ' + Code + ' ] ' + Description as name FROM DDO_Mst ORDER BY Code ASC")

    edit_data = None; edit_id = request.args.get('edit_id')
    if edit_id: edit_data = DB.fetch_one("SELECT * FROM DDO_Loc_Mapping WHERE pk_mapid = ?", [edit_id])

    effective_ddo = selected_ddo or (edit_data['fk_ddoid'] if edit_data else None)

    # Live cascade logic: unmapped locations (not in DDO_Loc_Mapping) + locations mapped to selected DDO
    allowed_locations = []
    if effective_ddo:
        allowed_locations = DB.fetch_all("""
            SELECT pk_locid as id, locname as name
            FROM Location_Mst
            WHERE pk_locid NOT IN (SELECT fk_locid FROM DDO_Loc_Mapping WHERE fk_locid IS NOT NULL)
               OR pk_locid IN (SELECT fk_locid FROM DDO_Loc_Mapping WHERE fk_ddoid = ?)
            ORDER BY CASE WHEN pk_locid IN (SELECT fk_locid FROM DDO_Loc_Mapping WHERE fk_ddoid = ?) THEN 1 ELSE 0 END, locname
        """, [effective_ddo, effective_ddo])
        if edit_data and edit_data.get('fk_locid'):
            if not any(str(l['id']) == str(edit_data['fk_locid']) for l in allowed_locations):
                extra_loc = DB.fetch_one("SELECT pk_locid as id, locname as name FROM Location_Mst WHERE pk_locid = ?", [edit_data['fk_locid']])
                if extra_loc:
                    allowed_locations.append(extra_loc)
    
    return render_template('umm/ddo_location_mapping.html', 
                           mappings=mappings, ddos=ddos, locations=allowed_locations, 
                           edit_data=edit_data, perm=perm, pagination=pagination,
                           s_type=s_type, s_val=s_val, selected_ddo=effective_ddo)

# --- COUNTRY STATE DISTRICT CITY MASTER ---
@umm_bp.route('/country_state_dist_city_master', methods=['GET', 'POST'])
@permission_required('Country State District City Master')
def country_state_dist_city_master():
    user_id = session['user_id']; loc_id = session.get('selected_loc'); perm = NavModel.check_permission(user_id, loc_id, 'Country State District City Master')
    if request.method == 'POST':
        action = (request.form.get('action') or '').strip().upper()
        if action == 'DELETE':
            delete_id = request.form.get('delete_id')
            try:
                DB.execute("DELETE FROM Comm_Country_State_City_Mst WHERE Pk_Id = ?", [delete_id])
                flash("Record deleted successfully.", "success")
            except Exception: flash("Operation could not be completed. Record may be in use or invalid.", "danger")
            return redirect(url_for('umm.country_state_dist_city_master'))
        
        edit_id = safe_int(request.form.get('edit_id'), 0, 0)
        fk_office_type = safe_int(request.form.get('type'), 0, 1)
        description = safe_str(request.form.get('name'), 100)
        parent_id = safe_int(request.form.get('parent_id'), 0, 0) or None
        nationality = safe_str(request.form.get('nationality'), 50)
        is_default = 1 if request.form.get('is_default') else 0
        
        params = [fk_office_type, description, parent_id, nationality, is_default]
        try:
            if edit_id:
                DB.execute("UPDATE Comm_Country_State_City_Mst SET Fk_OfficeTypeId=?, Description=?, ParentId=?, Nationality=?, IsDefault=? WHERE Pk_Id=?", params + [edit_id])
                flash("Record Updated Successfully !", "success")
            else:
                DB.execute("INSERT INTO Comm_Country_State_City_Mst (Fk_OfficeTypeId, Description, ParentId, Nationality, IsDefault) VALUES (?, ?, ?, ?, ?)", params)
                flash("Record Saved Successfully !", "success")
        except Exception: flash("Operation could not be completed. Record may be in use or invalid.", "danger")
        return redirect(url_for('umm.country_state_dist_city_master'))

    page = safe_int(request.args.get('page'), 1, 1, 10000); pagination, sql_limit = get_pagination("Comm_Country_State_City_Mst C", page, order_by="ORDER BY C.Description")
    entries = DB.fetch_all(f"""
        SELECT C.Pk_Id as id, C.Description as name, C.Nationality, C.IsDefault as is_default,
               P.Description as parent_name, T.OfficeName as type_name
        FROM Comm_Country_State_City_Mst C
        LEFT JOIN Comm_Country_State_City_Mst P ON C.ParentId = P.Pk_Id
        LEFT JOIN OfficeTypeMaster T ON C.Fk_OfficeTypeId = T.OfficeTypeID
        {sql_limit}
    """)
    types = DB.fetch_all("SELECT OfficeTypeID as id, OfficeName as name FROM OfficeTypeMaster ORDER BY OfficeName")
    parents = DB.fetch_all("SELECT Pk_Id as id, Description as name FROM Comm_Country_State_City_Mst ORDER BY Description")
    edit_data = None; edit_id = request.args.get('edit_id')
    if edit_id:
        edit_data = DB.fetch_one("SELECT Pk_Id as pk_countryid, Fk_OfficeTypeId as Type, Description as countryname, ParentId as parentid, Nationality, IsDefault as isdefault FROM Comm_Country_State_City_Mst WHERE Pk_Id = ?", [edit_id])
    return render_template('umm/country_state_dist_city_master.html', entries=entries, types=types, parents=parents, edit_data=edit_data, perm=perm, pagination=pagination)
# --- DISTRICT MASTER ---
@umm_bp.route('/district_master', methods=['GET', 'POST'])
@permission_required('District Master')
def district_master():
    user_id = session['user_id']
    loc_id = session.get('selected_loc')
    perm = NavModel.check_permission(user_id, loc_id, 'District Master')
    if request.method == 'POST':
        action = (request.form.get('action') or '').strip().upper()
        if action == 'DELETE':
            delete_id = request.form.get('delete_id')
            try:
                DB.execute("DELETE FROM distric_mst WHERE pk_districid = ?", [delete_id])
                flash("District deleted successfully.", "success")
            except Exception: flash("Operation could not be completed. Record may be in use or invalid.", "danger")
            return redirect(url_for('umm.district_master'))
        code = safe_str(request.form.get('code'), 5)
        name = safe_str(request.form.get('name'), 20)
        edit_id = safe_int(request.form.get('edit_id'), 0, 0)
        try:
            if edit_id:
                DB.execute("UPDATE distric_mst SET District_Code = ?, Description = ? WHERE pk_districid = ?", [code, name, edit_id])
                flash("Record Updated Successfully !", "success")
            else:
                DB.execute("INSERT INTO distric_mst (District_Code, Description, fk_Stateid) VALUES (?, ?, 5)", [code, name])
                flash("Record Saved Successfully !", "success")
        except Exception: flash("Operation could not be completed. Record may be in use or invalid.", "danger")
        return redirect(url_for('umm.district_master'))
    page = safe_int(request.args.get('page'), 1, 1, 10000)
    search_type = request.args.get('search_type')
    search_val = request.args.get('search_val', '')
    where = ""
    params = []
    if search_type == 'Code' and search_val:
        where = " WHERE District_Code LIKE ?"; params.append(f'%{search_val}%')
    elif search_type == 'Description' and search_val:
        where = " WHERE Description LIKE ?"; params.append(f'%{search_val}%')
    pagination, sql_limit = get_pagination("distric_mst", page, where=where, params=params, order_by="ORDER BY Description")
    districts = DB.fetch_all(f"SELECT pk_districid as id, District_Code as code, Description as name FROM distric_mst {where} {sql_limit}", params)
    edit_data = None
    if request.args.get('edit_id'):
        edit_data = DB.fetch_one("SELECT pk_districid as id, District_Code as code, Description as name FROM distric_mst WHERE pk_districid = ?", [request.args.get('edit_id')])
    return render_template('umm/district_master.html', districts=districts, edit_data=edit_data, perm=perm, pagination=pagination)

# --- LOCATION MASTER ---
@umm_bp.route('/location_master', methods=['GET', 'POST'])
@permission_required('Location Master')
def location_master():
    user_id = session['user_id']
    loc_id = session.get('selected_loc')
    perm = NavModel.check_permission(user_id, loc_id, 'Location Master')
    if request.method == 'POST':
        action = (request.form.get('action') or '').strip().upper()
        if action == 'DELETE':
            delete_id = request.form.get('delete_id')
            try:
                DB.execute("DELETE FROM Location_Mst WHERE pk_locid = ?", [delete_id])
                flash("Location deleted successfully.", "success")
            except Exception: flash("Operation could not be completed. Record may be in use or invalid.", "danger")
            return redirect(url_for('umm.location_master'))
        name = safe_str(request.form.get('name'), 255); office_id = safe_int(request.form.get('office_id'), 1, 1); dist_id = safe_int(request.form.get('dist_id'), 0, 0) or None
        parent_id = safe_str(request.form.get('parent_id'), 15) or None; alias = safe_str(request.form.get('alias'), 2); address = safe_str(request.form.get('address'), 255)
        remarks = safe_str(request.form.get('remarks'), 255); holiday_loc_id = safe_int(request.form.get('holiday_loc_id'), 1, 1); edit_id = safe_str(request.form.get('edit_id'), 15)
        remove_file = request.form.get('remove_file') == '1'
        up_file = request.files.get('map_file')
        up_filename = None
        up_content_type = None
        up_bytes = None
        if up_file and up_file.filename:
            clean_fn = safe_filename(up_file.filename, default='location_map')
            raw = up_file.read(5 * 1024 * 1024 + 1)
            if len(raw) <= 5 * 1024 * 1024 and len(raw) > 0:
                up_filename = clean_fn
                up_content_type = safe_str(up_file.mimetype, 50)
                up_bytes = raw
        dt_id = date_id_15()
        try:
            if edit_id:
                if up_bytes is not None:
                    DB.execute("UPDATE Location_Mst SET locname = ?, fk_officeid = ?, fk_districid = ?, fk_locid = ?, locationAlias = ?, address = ?, remarks = ?, fk_holidaylocid = ?, filename = ?, contenttype = ?, attachment = ?, fk_updUserID = ?, fk_updDateID = ? WHERE pk_locid = ?", [name, office_id, dist_id, parent_id, alias, address, remarks, holiday_loc_id, up_filename, up_content_type, up_bytes, user_id, dt_id, edit_id])
                elif remove_file:
                    DB.execute("UPDATE Location_Mst SET locname = ?, fk_officeid = ?, fk_districid = ?, fk_locid = ?, locationAlias = ?, address = ?, remarks = ?, fk_holidaylocid = ?, filename = NULL, contenttype = NULL, attachment = NULL, fk_updUserID = ?, fk_updDateID = ? WHERE pk_locid = ?", [name, office_id, dist_id, parent_id, alias, address, remarks, holiday_loc_id, user_id, dt_id, edit_id])
                else:
                    DB.execute("UPDATE Location_Mst SET locname = ?, fk_officeid = ?, fk_districid = ?, fk_locid = ?, locationAlias = ?, address = ?, remarks = ?, fk_holidaylocid = ?, fk_updUserID = ?, fk_updDateID = ? WHERE pk_locid = ?", [name, office_id, dist_id, parent_id, alias, address, remarks, holiday_loc_id, user_id, dt_id, edit_id])
                flash("Record Updated Successfully !", "success")
            else:
                new_id = next_prefixed_id('Location_Mst', 'pk_locid', 'LO-')
                DB.execute("INSERT INTO Location_Mst (pk_locid, locname, fk_officeid, fk_districid, fk_locid, locationAlias, address, remarks, fk_holidaylocid, filename, contenttype, attachment, fk_insUserID, fk_updUserID, fk_insDateID, fk_updDateID) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)", [new_id, name, office_id, dist_id, parent_id, alias, address, remarks, holiday_loc_id, up_filename, up_content_type, up_bytes, user_id, user_id, dt_id, dt_id])
                flash("Record Saved Successfully !", "success")
        except Exception: flash("Operation could not be completed. Record may be in use or invalid.", "danger")
        return redirect(url_for('umm.location_master'))
    page = safe_int(request.args.get('page'), 1, 1, 10000)
    s_type = request.args.get('s_type', '--Select--')
    s_val = (request.args.get('s_val') or '').strip()
    where = ""
    params = []
    if s_val:
        if s_type == 'Location':
            where = " WHERE L.locname LIKE ?"; params.append(f"%{s_val}%")
        elif s_type == 'Parent Location':
            where = " WHERE P.locname LIKE ?"; params.append(f"%{s_val}%")
        elif s_type == 'Alias':
            where = " WHERE L.locationAlias LIKE ?"; params.append(f"%{s_val}%")
        elif s_type == 'File Name':
            where = " WHERE L.filename LIKE ?"; params.append(f"%{s_val}%")
    pagination, sql_limit = get_pagination("Location_Mst L LEFT JOIN Location_Mst P ON L.fk_locid = P.pk_locid", page, where=where, params=params, order_by="ORDER BY L.locname")
    locations = DB.fetch_all(f"SELECT L.pk_locid as id, L.locname as name, L.locationAlias as alias, L.filename, P.locname as parent_name FROM Location_Mst L LEFT JOIN Location_Mst P ON L.fk_locid = P.pk_locid {where} {sql_limit}", params)
    offices = DB.fetch_all("SELECT OfficeTypeID as id, OfficeName as name FROM OfficeTypeMaster ORDER BY OfficeName")
    districts = DB.fetch_all("SELECT pk_districid as id, Description as name FROM distric_mst ORDER BY Description")
    parent_locations = DB.fetch_all("SELECT pk_locid as id, locname as name FROM Location_Mst ORDER BY locname")
    holiday_locations = DB.fetch_all("SELECT pk_holidaylocid as id, holidayloc as name FROM SAL_HolidayLocation_Mst ORDER BY holidayloc")
    edit_data = None
    if request.args.get('edit_id'):
        edit_data = DB.fetch_one("SELECT pk_locid as id, locname as name, fk_officeid as office_id, fk_districid as dist_id, fk_locid as parent_id, locationAlias as alias, address, remarks, fk_holidaylocid as holiday_loc_id, filename FROM Location_Mst WHERE pk_locid = ?", [request.args.get('edit_id')])
    return render_template('umm/location_master.html', locations=locations, offices=offices, districts=districts, parent_locations=parent_locations, holiday_locations=holiday_locations, edit_data=edit_data, perm=perm, pagination=pagination, s_type=s_type, s_val=s_val)

# --- CLASS MASTER ---
@umm_bp.route('/class_master', methods=['GET', 'POST'])
@permission_required('Class Master')
def class_master():
    user_id = session['user_id']; loc_id = session.get('selected_loc'); perm = NavModel.check_permission(user_id, loc_id, 'Class Master')
    if request.method == 'POST':
        action = (request.form.get('action') or '').strip().upper()
        if action == 'DELETE':
            delete_id = request.form.get('delete_id')
            try:
                DB.execute("DELETE FROM SAL_Class_Mst WHERE pk_classid = ?", [delete_id])
                flash("Class deleted successfully.", "success")
            except Exception: flash("Operation could not be completed. Record may be in use or invalid.", "danger")
            return redirect(url_for('umm.class_master'))
        name = safe_str(request.form.get('name'), 50); gad_id = safe_str(request.form.get('gad_id'), 15); is_teaching = 1 if request.form.get('is_teaching') else 0
        is_non_teaching = 1 if request.form.get('is_non_teaching') else 0; edit_id = safe_str(request.form.get('edit_id'), 15)
        dt_id = date_id_15()
        try:
            if edit_id:
                DB.execute("UPDATE SAL_Class_Mst SET classname = ?, fk_gadid = ?, isTeaching = ?, isOfficer = ?, fk_updUserID = ?, fk_updDateID = ? WHERE pk_classid = ?", [name, gad_id, is_teaching, is_non_teaching, user_id, dt_id, edit_id])
                flash("Record Updated Successfully !", "success")
            else:
                new_id = next_prefixed_id('SAL_Class_Mst', 'pk_classid', 'CL-')
                DB.execute("INSERT INTO SAL_Class_Mst (pk_classid, classname, fk_gadid, isTeaching, isOfficer, fk_insUserID, fk_updUserID, fk_insDateID, fk_updDateID) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)", [new_id, name, gad_id, is_teaching, is_non_teaching, user_id, user_id, dt_id, dt_id])
                flash("Record Saved Successfully !", "success")
        except Exception: flash("Operation could not be completed. Record may be in use or invalid.", "danger")
        return redirect(url_for('umm.class_master'))
    classes = DB.fetch_all("SELECT C.pk_classid as id, C.classname as name, G.gadnongad as gad_name, CASE WHEN C.isTeaching = 1 THEN 'Yes' ELSE 'No' END as is_teaching, CASE WHEN C.isOfficer = 1 THEN 'Yes' ELSE 'No' END as is_non_teaching FROM SAL_Class_Mst C LEFT JOIN SAL_GadNongad_Mst G ON C.fk_gadid = G.pk_gadid ORDER BY C.classname")
    gad_list = DB.fetch_all("SELECT pk_gadid as id, gadnongad as name FROM SAL_GadNongad_Mst ORDER BY gadnongad")
    edit_data = None
    if request.args.get('edit_id'):
        edit_data = DB.fetch_one("SELECT pk_classid as id, classname as name, fk_gadid as gad_id, isTeaching as is_teaching, isOfficer as is_non_teaching FROM SAL_Class_Mst WHERE pk_classid = ?", [request.args.get('edit_id')])
    return render_template('umm/class_master.html', classes=classes, gad_list=gad_list, edit_data=edit_data, perm=perm)

# --- RELIGION MASTER ---
@umm_bp.route('/religion_master', methods=['GET', 'POST'])
@permission_required('Religion Master')
def religion_master():
    user_id = session['user_id']; loc_id = session.get('selected_loc'); perm = NavModel.check_permission(user_id, loc_id, 'Religion Master')
    if request.method == 'POST':
        action = (request.form.get('action') or '').strip().upper()
        if action == 'DELETE':
            delete_id = request.form.get('delete_id')
            try:
                DB.execute("DELETE FROM Religion_Mst WHERE pk_religionid = ?", [delete_id])
                flash("Religion deleted successfully.", "success")
            except Exception: flash("Operation could not be completed. Record may be in use or invalid.", "danger")
            return redirect(url_for('umm.religion_master'))
        name = safe_str(request.form.get('name'), 50); edit_id = safe_str(request.form.get('edit_id'), 15)
        dt_id = date_id_15()
        try:
            if edit_id:
                DB.execute("UPDATE Religion_Mst SET religiontype = ?, fk_updUserID = ?, fk_updDateID = ? WHERE pk_religionid = ?", [name, user_id, dt_id, edit_id])
                flash("Record Updated Successfully !", "success")
            else:
                new_id = next_prefixed_id('Religion_Mst', 'pk_religionid', 'RG-')
                DB.execute("INSERT INTO Religion_Mst (pk_religionid, religiontype, fk_insUserID, fk_updUserID, fk_insDateID, fk_updDateID) VALUES (?, ?, ?, ?, ?, ?)", [new_id, name, user_id, user_id, dt_id, dt_id])
                flash("Record Saved Successfully !", "success")
        except Exception: flash("Operation could not be completed. Record may be in use or invalid.", "danger")
        return redirect(url_for('umm.religion_master'))
    religions = DB.fetch_all("SELECT pk_religionid as id, religiontype as name FROM Religion_Mst ORDER BY religiontype")
    edit_data = None
    if request.args.get('edit_id'):
        edit_data = DB.fetch_one("SELECT pk_religionid as id, religiontype as name FROM Religion_Mst WHERE pk_religionid = ?", [request.args.get('edit_id')])
    return render_template('umm/religion_master.html', religions=religions, edit_data=edit_data, perm=perm)

# --- DESIGNATION SPECIALIZATION MASTER ---
@umm_bp.route('/designation_specialization_master', methods=['GET', 'POST'])
@permission_required('Designation Specialization Master')
def designation_specialization_master():
    user_id = session['user_id']; loc_id = session.get('selected_loc'); perm = NavModel.check_permission(user_id, loc_id, 'Designation Specialization Master')
    if request.method == 'POST':
        action = (request.form.get('action') or '').strip().upper()
        if action == 'RESET':
            return redirect(url_for('umm.designation_specialization_master'))
        if action == 'SEARCH':
            s_type = request.form.get('s_type')
            s_val = request.form.get('s_val')
            return redirect(url_for('umm.designation_specialization_master', s_type=s_type, s_val=s_val))
        if action == 'DELETE':
            if not perm.get('AllowDelete'):
                flash("You do not have permission to delete.", "danger")
                return redirect(url_for('umm.designation_specialization_master'))
            delete_id = request.form.get('delete_id')
            try:
                DB.execute("DELETE FROM SMS_BranchMst WHERE Pk_BranchId = ?", [delete_id])
                flash("Specialization deleted successfully.", "success")
            except Exception: flash("Operation could not be completed. Record may be in use or invalid.", "danger")
            return redirect(url_for('umm.designation_specialization_master'))
        
        name = request.form.get('name'); edit_id = request.form.get('edit_id')
        try:
            if edit_id:
                if not perm.get('AllowUpdate'):
                    flash("You do not have permission to update.", "danger")
                    return redirect(url_for('umm.designation_specialization_master'))
                DB.execute("UPDATE SMS_BranchMst SET Branchname = ?, Remarks = ? WHERE Pk_BranchId = ?", [name, name, edit_id])
                flash("Record Updated Successfully !", "success")
            else:
                if not perm.get('AllowAdd'):
                    flash("You do not have permission to add.", "danger")
                    return redirect(url_for('umm.designation_specialization_master'))
                DB.execute("INSERT INTO SMS_BranchMst (Branchname, Remarks, Isactive) VALUES (?, ?, 1)", [name, name])
                flash("Record Saved Successfully !", "success")
        except Exception: flash("Operation could not be completed. Record may be in use or invalid.", "danger")
        return redirect(url_for('umm.designation_specialization_master'))
    
    # Search + Pagination
    s_type = request.args.get('s_type', '--Select--')
    s_val = (request.args.get('s_val') or '').strip()
    
    where = " WHERE 1=1"
    params = []
    if s_val and s_type == 'Desig.Specialization':
        where += " AND Branchname LIKE ?"
        params.append(f"%{s_val}%")

    page = safe_int(request.args.get('page'), 1, 1, 10000); pagination, sql_limit = get_pagination("SMS_BranchMst", page, where=where, params=params, order_by="ORDER BY Branchname")
    specs = DB.fetch_all(f"SELECT Pk_BranchId as id, Branchname as name FROM SMS_BranchMst {where} {sql_limit}", params)
    
    edit_data = None; edit_id = request.args.get('edit_id')
    if edit_id:
        edit_data = DB.fetch_one("SELECT Pk_BranchId as id, Branchname as name FROM SMS_BranchMst WHERE Pk_BranchId = ?", [edit_id])
        
    return render_template('umm/designation_specialization_master.html', specs=specs, edit_data=edit_data, perm=perm, pagination=pagination, s_type=s_type, s_val=s_val)


# --- PAGE TYPE MASTER ---
@umm_bp.route('/page_type_master', methods=['GET', 'POST'])
@permission_required('Page Type Master')
def page_type_master():
    user_id = session['user_id']; loc_id = session.get('selected_loc'); perm = NavModel.check_permission(user_id, loc_id, 'Page Type Master')
    if request.method == 'POST':
        action = (request.form.get('action') or '').strip().upper()
        if action == 'DELETE':
            delete_id = request.form.get('delete_id')
            try:
                DB.execute("DELETE FROM UM_PageType_Mst WHERE pk_pagetypeId = ?", [delete_id])
                flash("Page Type deleted successfully.", "success")
            except Exception: flash("Operation could not be completed. Record may be in use or invalid.", "danger")
            return redirect(url_for('umm.page_type_master'))
        page_type = safe_str(request.form.get('page_type'), 50); remarks = safe_str(request.form.get('remarks'), 255) or ''; edit_id = safe_int(request.form.get('edit_id'), 0, 0)
        try:
            if edit_id:
                DB.execute("UPDATE UM_PageType_Mst SET pagetypename = ?, remarks = ? WHERE pk_pagetypeId = ?", [page_type, remarks, edit_id])
                flash("Page Type updated successfully.", "success")
            else:
                DB.execute("INSERT INTO UM_PageType_Mst (pagetypename, remarks) VALUES (?, ?)", [page_type, remarks])
                flash("Page Type created successfully.", "success")
        except Exception: flash("Operation could not be completed. Record may be in use or invalid.", "danger")
        return redirect(url_for('umm.page_type_master'))
    page = safe_int(request.args.get('page'), 1, 1, 10000); pagination, sql_limit = get_pagination("UM_PageType_Mst", page, order_by="ORDER BY pagetypename")
    page_types = DB.fetch_all(f"SELECT pk_pagetypeId as id, pagetypename, remarks FROM UM_PageType_Mst {sql_limit}")
    edit_data = None
    if request.args.get('edit_id'):
        edit_data = DB.fetch_one("SELECT pk_pagetypeId as id, pagetypename as pagetypename, remarks FROM UM_PageType_Mst WHERE pk_pagetypeId = ?", [request.args.get('edit_id')])
    return render_template('umm/page_type_master.html', page_types=page_types, edit_data=edit_data, perm=perm, pagination=pagination)

# --- ROLE MASTER ---
@umm_bp.route('/role_master', methods=['GET', 'POST'])
@permission_required('Role Master')
def role_master():
    user_id = session['user_id']; loc_id = session.get('selected_loc'); perm = NavModel.check_permission(user_id, loc_id, 'Role Master')
    if request.method == 'POST':
        action = (request.form.get('action') or '').strip().upper()
        if action == 'DELETE':
            delete_id = request.form.get('delete_id')
            try:
                DB.execute("DELETE FROM UM_Role_Mst WHERE pk_roleId = ?", [delete_id])
                flash("Role deleted successfully.", "success")
            except Exception: flash("Operation could not be completed. Record may be in use or invalid.", "danger")
            return redirect(url_for('umm.role_master'))
        role_name = safe_str(request.form.get('role_name'), 50); alias = safe_str(request.form.get('alias'), 3); role_level = safe_int(request.form.get('role_level'), 1, 1); remarks = safe_str(request.form.get('remarks'), 255); edit_id = safe_int(request.form.get('edit_id'), 0, 0)
        try:
            if edit_id:
                DB.execute("UPDATE UM_Role_Mst SET rolename = ?, mappedalias = ?, fk_rolelevelId = ?, remarks = ? WHERE pk_roleId = ?", [role_name, alias, role_level, remarks, edit_id])
                flash("Role updated successfully.", "success")
            else:
                DB.execute("INSERT INTO UM_Role_Mst (rolename, mappedalias, fk_rolelevelId, remarks) VALUES (?, ?, ?, ?)", [role_name, alias, role_level, remarks])
                flash("Role created successfully.", "success")
        except Exception: flash("Operation could not be completed. Record may be in use or invalid.", "danger")
        return redirect(url_for('umm.role_master'))
    page = safe_int(request.args.get('page'), 1, 1, 10000); pagination, sql_limit = get_pagination("UM_Role_Mst R", page, order_by="ORDER BY R.rolename")
    roles = DB.fetch_all(f"SELECT R.pk_roleId as id, R.rolename, R.mappedalias as alias, L.rolelevelname as role_level, R.remarks FROM UM_Role_Mst R LEFT JOIN UM_RoleLevel_Mst L ON R.fk_rolelevelId = L.pk_rolelevelId {sql_limit}")
    role_levels = DB.fetch_all("SELECT pk_rolelevelId as id, rolelevelname as name FROM UM_RoleLevel_Mst ORDER BY pk_rolelevelId")
    edit_data = None
    if request.args.get('edit_id'):
        edit_data = DB.fetch_one("SELECT pk_roleId as id, rolename as role_name, mappedalias as alias, fk_rolelevelId as role_level, remarks FROM UM_Role_Mst WHERE pk_roleId = ?", [request.args.get('edit_id')])
    return render_template('umm/role_master.html', roles=roles, role_levels=role_levels, edit_data=edit_data, perm=perm, pagination=pagination)

# --- USER MASTER ---
@umm_bp.route('/user_master', methods=['GET', 'POST'])
@permission_required('User Master')
def user_master():
    user_id = session['user_id']; loc_id = session.get('selected_loc'); perm = NavModel.check_permission(user_id, loc_id, 'User Master')
    if request.method == 'POST':
        data = request.form; action = (data.get('action') or '').strip().upper() or 'SAVE'
        if action in {'DELETE', 'REMOVE'}:
            delete_id = data.get('delete_id')
            if delete_id:
                try:
                    DB.execute("DELETE FROM UM_Users_Mst WHERE pk_userId = ?", [delete_id])
                    flash("User deleted successfully.", "success")
                except Exception: flash("Operation could not be completed. Record may be in use or invalid.", "danger")
            return redirect(url_for('umm.user_master'))
        if action == 'RESET': return redirect(url_for('umm.user_master'))
        edit_id = safe_str(data.get('edit_id'), 15); password_plain = (data.get('password_plain') or data.get('password') or '').strip()
        password_hash = (data.get('password_hash') or data.get('hash') or '').strip()
        role_id = safe_int(data.get('role'), 0, 1); login_id = safe_str(data.get('login_id'), 50); active = 1 if data.get('active') else 0
        is_doctor = 1 if data.get('is_doctor') else 0; default_location = safe_str(data.get('location'), 15) or None; ddo_id = safe_str(data.get('ddo'), 15) or None; emp_id = safe_str(data.get('emp_id'), 15) or None; fin_id = safe_str(data.get('fin_id'), 15) or None
        if password_plain:
            from app.models.umm_ext import PasswordPolicyModel
            pwd_errs = PasswordPolicyModel.validate_password(password_plain, login_id)
            if pwd_errs:
                flash("Password Policy violation: " + " ".join(pwd_errs), "danger")
                return redirect(url_for('umm.user_master', edit_id=edit_id) if edit_id else url_for('umm.user_master'))
        if password_plain and not password_hash: password_hash = hashlib.sha1(password_plain.encode('utf-8')).hexdigest()
        if edit_id and not password_plain:
            existing = DB.fetch_one("SELECT password, Plain_text FROM UM_Users_Mst WHERE pk_userId = ?", [edit_id]) or {}
            password_hash = existing.get('password') or password_hash; password_plain = existing.get('Plain_text') or password_plain
        dt_id = date_id_15()
        params_common = [role_id, login_id, password_hash, safe_str(data.get('emp_name'), 100), safe_str(data.get('father_name'), 100), safe_str(data.get('department'), 100), safe_str(data.get('designation'), 100), safe_str(data.get('email'), 100), active, safe_str(data.get('remarks'), 255), default_location, is_doctor, password_plain, fin_id]
        try:
            if edit_id:
                DB.execute(
                    "UPDATE UM_Users_Mst SET fk_roleId = ?, loginname = ?, password = ?, name = ?, fathername = ?, "
                    "dept = ?, desig = ?, email = ?, active = ?, remarks = ?, fk_defaultlocation = ?, Isdocstatus = ?, "
                    "Plain_text = ?, fk_finid = ?, fk_empId = ?, fk_updUserID = ?, fk_updDateID = ? WHERE pk_userId = ?",
                    params_common + [emp_id, user_id, dt_id, edit_id]
                )
                flash("User updated successfully.", "success")
            else:
                if not login_id or not password_hash:
                    flash("Login ID and Password are required to create a user.", "danger")
                    return redirect(url_for('umm.user_master'))
                dup_u = DB.fetch_one("SELECT pk_userId FROM UM_Users_Mst WHERE LOWER(LTRIM(RTRIM(loginname))) = LOWER(?)", [login_id])
                if dup_u:
                    flash("A user with this Login ID already exists.", "warning")
                    return redirect(url_for('umm.user_master'))
                new_uid = next_prefixed_id('UM_Users_Mst', 'pk_userId', 'US-')
                DB.execute(
                    "INSERT INTO UM_Users_Mst (pk_userId, fk_roleId, loginname, password, name, fathername, "
                    "dept, desig, email, active, remarks, fk_defaultlocation, Isdocstatus, Plain_text, fk_finid, fk_empId, "
                    "fk_insUserID, fk_updUserID, fk_insDateID, fk_updDateID) "
                    "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                    [new_uid] + params_common + [emp_id, user_id, user_id, dt_id, dt_id]
                )
                flash("User created successfully.", "success")
        except Exception:
            flash("Unable to save user record. Please verify inputs and try again.", "danger")
        return redirect(url_for('umm.user_master'))
    office_types = DB.fetch_all("SELECT OfficeTypeID as id, OfficeName as name FROM OfficeTypeMaster ORDER BY OfficeName")
    locations = DB.fetch_all("SELECT pk_locid as id, locname as name FROM Location_Mst ORDER BY locname")
    roles = DB.fetch_all("SELECT pk_roleId as id, rolename as name FROM UM_Role_Mst ORDER BY rolename")
    ddos = DB.fetch_all("SELECT pk_ddoid as id, '[ ' + Code + ' ] ' + Description as name FROM DDO_Mst ORDER BY Code ASC")
    fin_years = DB.fetch_all("""
        SELECT pk_finid as id,
               CASE WHEN date1 IS NOT NULL AND date2 IS NOT NULL
                    THEN CAST(YEAR(date1) AS VARCHAR(4)) + '-' + CAST(YEAR(date2) AS VARCHAR(4))
                    ELSE CAST(Lyear AS VARCHAR(20)) END as name
        FROM SAL_Financial_Year
        ORDER BY date1 DESC
    """)
    s_login = (request.args.get('s_login') or '').strip(); s_name = (request.args.get('s_name') or '').strip(); s_dept = (request.args.get('s_dept') or '').strip(); s_desig = (request.args.get('s_desig') or '').strip(); s_role = (request.args.get('s_role') or '').strip(); s_active = (request.args.get('s_active') or '').strip()
    where = ["1=1"]; params = []
    if s_login: where.append("U.loginname LIKE ?"); params.append(f"%{s_login}%")
    if s_name: where.append("U.name LIKE ?"); params.append(f"%{s_name}%")
    if s_dept: where.append("U.dept LIKE ?"); params.append(f"%{s_dept}%")
    if s_desig: where.append("U.desig LIKE ?"); params.append(f"%{s_desig}%")
    if s_role and s_role.isdigit(): where.append("U.fk_roleId = ?"); params.append(s_role)
    if s_active in {'0', '1'}: where.append("U.active = ?"); params.append(int(s_active))
    page = safe_int(request.args.get('page'), 1, 1, 10000)
    pagination, sql_limit = get_pagination("UM_Users_Mst U", page, where=" WHERE "+" AND ".join(where), params=params, order_by="ORDER BY U.loginname")
    users = DB.fetch_all(f"SELECT U.pk_userId as id, U.loginname, U.name, U.dept as department, U.desig as designation, R.rolename as role, CASE WHEN U.active = 1 THEN 'Yes' ELSE 'No' END as active FROM UM_Users_Mst U LEFT JOIN UM_Role_Mst R ON R.pk_roleId = U.fk_roleId WHERE {' AND '.join(where)} {sql_limit}", params)
    edit_data = None; edit_id = request.args.get('edit_id')
    if edit_id:
        edit_data = DB.fetch_one("""
            SELECT U.pk_userId as id, U.loginname as login_id, U.Plain_text as password, U.fk_roleId as role,
                   U.fk_defaultlocation as location, U.active, U.name as emp_name, U.fathername as father_name,
                   U.dept as department, U.desig as designation, U.email, U.remarks, U.Isdocstatus as is_doctor,
                   U.fk_empId as emp_id, U.fk_finid as fin_id, E.fk_ddoid as ddo,
                   E.empcode + ' - ' + E.empname as emp_label
            FROM UM_Users_Mst U
            LEFT JOIN SAL_Employee_Mst E ON U.fk_empId = E.pk_empid
            WHERE U.pk_userId = ?
        """, [edit_id])
    return render_template('umm/user_master.html', office_types=office_types, locations=locations, roles=roles, ddos=ddos, fin_years=fin_years, users=users, edit_data=edit_data, perm=perm, pagination=pagination, s_login=s_login, s_name=s_name, s_dept=s_dept, s_desig=s_desig, s_role=s_role, s_active=s_active)

# --- ROLE LEVEL MASTER ---
@umm_bp.route('/role_level_master', methods=['GET', 'POST'])
@permission_required('Role Level Master')
def role_level_master():
    user_id = session['user_id']; loc_id = session.get('selected_loc'); perm = NavModel.check_permission(user_id, loc_id, 'Role Level Master')
    if request.method == 'POST':
        action = (request.form.get('action') or '').strip().upper()
        if action == 'DELETE':
            delete_id = request.form.get('delete_id')
            try:
                DB.execute("DELETE FROM UM_RoleLevel_Mst WHERE pk_rolelevelId = ?", [delete_id])
                flash("Role Level deleted successfully.", "success")
            except Exception: flash("Operation could not be completed. Record may be in use or invalid.", "danger")
            return redirect(url_for('umm.role_level_master'))
        name = request.form.get('level_name'); priority = request.form.get('priority'); remarks = request.form.get('remarks'); edit_id = request.form.get('edit_id')
        try:
            if edit_id:
                DB.execute("UPDATE UM_RoleLevel_Mst SET rolelevelname = ?, prioritylevel = ?, remarks = ? WHERE pk_rolelevelId = ?", [name, priority, remarks, edit_id])
                flash("Role Level updated successfully.", "success")
            else:
                DB.execute("INSERT INTO UM_RoleLevel_Mst (rolelevelname, prioritylevel, remarks) VALUES (?, ?, ?)", [name, priority, remarks])
                flash("Role Level created successfully.", "success")
        except Exception: flash("Operation could not be completed. Record may be in use or invalid.", "danger")
        return redirect(url_for('umm.role_level_master'))
    page = safe_int(request.args.get('page'), 1, 1, 10000); pagination, sql_limit = get_pagination("UM_RoleLevel_Mst", page, order_by="ORDER BY prioritylevel")
    levels = DB.fetch_all(f"SELECT pk_rolelevelId as id, rolelevelname as name, prioritylevel as priority, remarks FROM UM_RoleLevel_Mst {sql_limit}")
    edit_data = None; edit_id = request.args.get('edit_id')
    if edit_id: edit_data = DB.fetch_one("SELECT pk_rolelevelId as id, rolelevelname as name, prioritylevel as priority, remarks FROM UM_RoleLevel_Mst WHERE pk_rolelevelId = ?", [edit_id])
    return render_template('umm/role_level_master.html', levels=levels, edit_data=edit_data, perm=perm, pagination=pagination)

# --- MODULE MASTER ---
@umm_bp.route('/module_master', methods=['GET', 'POST'])
@permission_required('Module Master')
def module_master():
    user_id = session['user_id']; loc_id = session.get('selected_loc'); perm = NavModel.check_permission(user_id, loc_id, 'Module Master')
    if request.method == 'POST':
        action = (request.form.get('action') or '').strip().upper()
        if action == 'DELETE':
            delete_id = request.form.get('delete_id')
            try:
                DB.execute("DELETE FROM UM_Module_Mst WHERE pk_moduleId = ?", [delete_id])
                flash("Module deleted successfully.", "success")
            except Exception: flash("Operation could not be completed. Record may be in use or invalid.", "danger")
            return redirect(url_for('umm.module_master'))
        name = safe_str(request.form.get('module_name'), 100); m_type = 1 if request.form.get('type') == 'rdoWeb' else 0
        active = 1 if request.form.get('active') else 0; alias_raw = (request.form.get('alias') or '').strip(); alias = safe_int(alias_raw, 0, 0) if alias_raw.isdigit() else None; remarks = safe_str(request.form.get('remarks'), 255); edit_id = safe_int(request.form.get('edit_id'), 0, 0)
        try:
            if edit_id:
                DB.execute("UPDATE UM_Module_Mst SET modulename = ?, remarks = ?, active = ?, moduletype = ?, mappedalias = ? WHERE pk_moduleId = ?", [name, remarks, active, m_type, alias, edit_id])
                flash("Record Updated Successfully !", "success")
            else:
                DB.execute("INSERT INTO UM_Module_Mst (modulename, remarks, active, moduletype, mappedalias) VALUES (?, ?, ?, ?, ?)", [name, remarks, active, m_type, alias])
                flash("Record Saved Successfully !", "success")
        except Exception: flash("Operation could not be completed. Record may be in use or invalid.", "danger")
        return redirect(url_for('umm.module_master'))
    page = safe_int(request.args.get('page'), 1, 1, 10000); pagination, sql_limit = get_pagination("UM_Module_Mst", page, order_by="ORDER BY pk_moduleId")
    modules = DB.fetch_all(f"SELECT pk_moduleId as id, modulename as name, CASE WHEN moduletype = 1 THEN 'Web' ELSE 'Window' END as type, mappedalias as alias, CASE WHEN active = 1 THEN 'Yes' ELSE 'No' END as active, remarks FROM UM_Module_Mst {sql_limit}")
    edit_data = None; edit_id = request.args.get('edit_id')
    if edit_id: edit_data = DB.fetch_one("SELECT pk_moduleId as id, modulename as name, remarks, active, CASE WHEN moduletype = 1 THEN 'rdoWeb' ELSE 'rdoWin' END as type, mappedalias as alias FROM UM_Module_Mst WHERE pk_moduleId = ?", [edit_id])
    return render_template('umm/module_master.html', modules=modules, edit_data=edit_data, perm=perm, pagination=pagination)

# --- RESET PASSWORD ---
@umm_bp.route('/reset_password', methods=['GET', 'POST'])
@permission_required('Reset Password')
def reset_password():
    user_id = session['user_id']; loc_id = session.get('selected_loc'); perm = NavModel.check_permission(user_id, loc_id, 'Reset Password')
    new_pwd_display = None
    if request.method == 'POST':
        if not (is_portal_admin() or perm.get('AllowUpdate')):
            flash("You do not have permission to reset user passwords.", "danger")
            return redirect(url_for('umm.reset_password'))
        target_user_id = safe_str(request.form.get('target_user_id'), 15)
        target_row = DB.fetch_one("SELECT pk_userId, loginname FROM UM_Users_Mst WHERE pk_userId = ?", [target_user_id])
        if not target_row:
            flash("Please select a valid user.", "warning")
            return redirect(url_for('umm.reset_password'))
        from app.models.umm_ext import PasswordPolicyModel
        new_pwd = PasswordPolicyModel.generate_compliant_password(target_row.get('loginname') or '')
        try:
            pwd_hash = hashlib.sha1(new_pwd.encode('utf-8')).hexdigest()
            dt_id = date_id_15()
            DB.execute(
                "UPDATE UM_Users_Mst SET Plain_text = ?, password = ?, fk_updUserID = ?, fk_updDateID = ? WHERE pk_userId = ?",
                [new_pwd, pwd_hash, user_id, dt_id, target_user_id]
            )
            new_pwd_display = new_pwd
            flash("Password reset successfully for selected user (policy-compliant temporary password generated).", "success")
        except Exception: flash("Operation could not be completed. Record may be in use or invalid.", "danger")
    users_list = DB.fetch_all("SELECT pk_userId as id, loginname FROM UM_Users_Mst ORDER BY active DESC, loginname ASC")
    return render_template('umm/reset_password.html', users_list=users_list, new_pwd_display=new_pwd_display, perm=perm)

# --- DEPARTMENT MASTER ---
@umm_bp.route('/department_master', methods=['GET', 'POST'])
@permission_required('Department Master')
def department_master():
    user_id = session['user_id']; loc_id = session.get('selected_loc'); perm = NavModel.check_permission(user_id, loc_id, 'Department Master')
    if request.method == 'POST':
        action = (request.form.get('action') or '').strip().upper()
        if action == 'DELETE':
            delete_id = safe_str(request.form.get('delete_id'), 15)
            try:
                DB.execute("DELETE FROM Department_Mst WHERE pk_deptid = ?", [delete_id])
                flash("Department deleted successfully.", "success")
            except Exception: flash("Operation could not be completed. Record may be in use or invalid.", "danger")
            return redirect(url_for('umm.department_master'))
        dept_name = safe_str(request.form.get('department'), 200); hod_id = safe_str(request.form.get('hod_id'), 15) or None
        email = safe_str(request.form.get('email'), 100); alias = safe_str(request.form.get('alias'), 50); edit_id = safe_str(request.form.get('edit_id'), 15)
        dt_id = date_id_15()
        try:
            if edit_id:
                DB.execute("UPDATE Department_Mst SET description = ?, Hod_Id = ?, Email_Id = ?, DeptAlias = ?, fk_updUserID = ?, fk_updDateID = ? WHERE pk_deptid = ?", [dept_name, hod_id, email, alias, user_id, dt_id, edit_id])
                flash("Department updated successfully.", "success")
            else:
                new_id = next_prefixed_id('Department_Mst', 'pk_deptid', 'DP-')
                DB.execute("INSERT INTO Department_Mst (pk_deptid, description, Hod_Id, Email_Id, DeptAlias, fk_insUserID, fk_updUserID, fk_insDateID, fk_updDateID) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)", [new_id, dept_name, hod_id, email, alias, user_id, user_id, dt_id, dt_id])
                flash("Department created successfully.", "success")
        except Exception: flash("Operation could not be completed. Record may be in use or invalid.", "danger")
        return redirect(url_for('umm.department_master'))
    s_type = safe_str(request.args.get('s_type'), 30) or '--Select--'
    s_val = safe_str(request.args.get('s_val'), 100)
    where_sql = ""
    w_params = []
    if s_val and (s_type == 'Department' or s_type == '--Select--'):
        where_sql = " WHERE D.description LIKE ?"
        w_params.append(f"%{s_val}%")
    page = safe_int(request.args.get('page'), 1, 1, 10000); pagination, sql_limit = get_pagination("Department_Mst D", page, where=where_sql, params=w_params, order_by="ORDER BY D.description")
    departments = DB.fetch_all(f"SELECT D.pk_deptid as id, D.description as dept_name, E.empname as hod_name, E.empcode as hod_code, D.DeptAlias as alias FROM Department_Mst D LEFT JOIN SAL_Employee_Mst E ON D.Hod_Id = E.pk_empid {where_sql} {sql_limit}", w_params)
    edit_data = None; edit_id = request.args.get('edit_id')
    if edit_id: edit_data = DB.fetch_one("SELECT D.pk_deptid as id, D.description as department, D.Hod_Id as hod_id, E.empcode + ' ~ ' + E.empname as hod_text, D.Email_Id as email, D.DeptAlias as alias FROM Department_Mst D LEFT JOIN SAL_Employee_Mst E ON D.Hod_Id = E.pk_empid WHERE D.pk_deptid = ?", [edit_id])
    return render_template('umm/department_master.html', departments=departments, edit_data=edit_data, perm=perm, pagination=pagination, s_type=s_type, s_val=s_val)

# --- MODULE RIGHTS DETAIL ---
@umm_bp.route('/module_rights', methods=['GET', 'POST'])
@permission_required('Module Rights Detail')
def module_rights():
    user_id = session['user_id']; loc_id = session.get('selected_loc'); perm = NavModel.check_permission(user_id, loc_id, 'Module Rights Detail')
    if request.method == 'POST':
        target_user_id = request.form.get('target_user_id'); target_loc_id = request.form.get('target_loc_id'); selected_modules = request.form.getlist('module_ids')
        try:
            dt_id = date_id_15()
            DB.execute("DELETE FROM UM_UserModuleDetails WHERE fk_userId = ? AND fk_locid = ?", [target_user_id, target_loc_id])
            for mid in selected_modules: DB.execute("INSERT INTO UM_UserModuleDetails (fk_userId, fk_locid, fk_moduleId, Fk_InsUserId, Fk_UpdUserId, fk_insDateID, fk_updDateID) VALUES (?, ?, ?, ?, ?, ?, ?)", [target_user_id, target_loc_id, safe_int(mid, 0, 1), user_id, user_id, dt_id, dt_id])
            from app.cache import auth_cache
            from app.models.approvals import PendingApprovalsModel
            auth_cache.invalidate_all()
            PendingApprovalsModel.invalidate_all_caches()
            flash("Module rights updated successfully.", "success")
        except Exception: flash("Operation could not be completed. Record may be in use or invalid.", "danger")
        return redirect(url_for('umm.module_rights', user_id=target_user_id, loc_id=target_loc_id))
    users = DB.fetch_all("SELECT pk_userId as id, loginname, name FROM UM_Users_Mst ORDER BY active DESC, loginname ASC")
    locations = DB.fetch_all("SELECT pk_locid as id, locname as name FROM Location_Mst ORDER BY locname")
    all_modules = DB.fetch_all("SELECT pk_moduleId as id, modulename as name FROM UM_Module_Mst WHERE active = 1 ORDER BY modulename")
    selected_user = safe_str(request.args.get('user_id'), 15)
    selected_loc = safe_str(request.args.get('loc_id'), 15)
    selected_module = safe_str(request.args.get('module_id'), 15)
    selected_webpage = safe_str(request.args.get('webpage_id'), 15)
    assigned_module_ids = []
    if selected_user and selected_loc:
        res = DB.fetch_all("SELECT fk_moduleId FROM UM_UserModuleDetails WHERE fk_userId = ? AND fk_locid = ?", [selected_user, selected_loc])
        assigned_module_ids = [r['fk_moduleId'] for r in res]
    webpages = []
    if selected_module and selected_module.isdigit():
        webpages = DB.fetch_all("SELECT pk_webpageId as id, menucaption as name FROM UM_WebPage_Mst WHERE fk_moduleId = ? AND ISNULL(activestatus, 1) = 1 ORDER BY menucaption", [int(selected_module)])
    else:
        webpages = DB.fetch_all("SELECT TOP 200 pk_webpageId as id, menucaption as name FROM UM_WebPage_Mst WHERE ISNULL(activestatus, 1) = 1 AND ISNULL(selectable, 1) = 1 ORDER BY menucaption")
    rights_rows = []
    if selected_user or selected_loc or selected_module or selected_webpage:
        rw = ["1=1"]
        rp = []
        if selected_user:
            rw.append("UD.fk_userId = ?"); rp.append(selected_user)
        if selected_loc:
            rw.append("UD.fk_locid = ?"); rp.append(selected_loc)
        if selected_module and selected_module.isdigit():
            rw.append("UD.fk_moduleId = ?"); rp.append(int(selected_module))
        if selected_webpage and selected_webpage.isdigit():
            rw.append("PR.fk_webpageId = ?"); rp.append(int(selected_webpage))
        rights_rows = DB.fetch_all(f"""
            SELECT TOP 500 U.loginname, U.name as user_name, L.locname, M.modulename, W.menucaption,
                   ISNULL(PR.AllowAdd, 0) as AllowAdd, ISNULL(PR.AllowUpdate, 0) as AllowUpdate,
                   ISNULL(PR.AllowDelete, 0) as AllowDelete, ISNULL(PR.AllowView, 0) as AllowView
            FROM UM_UserModuleDetails UD
            INNER JOIN UM_Users_Mst U ON UD.fk_userId = U.pk_userId
            LEFT JOIN Location_Mst L ON UD.fk_locid = L.pk_locid
            INNER JOIN UM_Module_Mst M ON UD.fk_moduleId = M.pk_moduleId
            LEFT JOIN UM_UserPageRights PR ON PR.fk_usermoddetailId = UD.pk_usermoddetailId
            LEFT JOIN UM_WebPage_Mst W ON PR.fk_webpageId = W.pk_webpageId
            WHERE {' AND '.join(rw)}
            ORDER BY U.loginname, L.locname, M.modulename, W.menucaption
        """, rp)
    return render_template('umm/module_rights.html', users=users, locations=locations, all_modules=all_modules, webpages=webpages, rights_rows=rights_rows, selected_user=selected_user, selected_loc=selected_loc, selected_module=selected_module, selected_webpage=selected_webpage, assigned_module_ids=assigned_module_ids, perm=perm)

# --- MULTIPLE USERS PAGE RIGHTS ---
@umm_bp.route('/multiple_user_page_rights', methods=['GET', 'POST'])
@permission_required('Multiple Users Page Rights')
def multiple_user_page_rights():
    user_id = session['user_id']; loc_id = session.get('selected_loc'); perm = NavModel.check_permission(user_id, loc_id, 'Multiple Users Page Rights')
    if request.method == 'POST':
        module_id = request.form.get('module_id'); loc_id_target = request.form.get('loc_id'); user_ids = request.form.getlist('user_ids'); page_ids = request.form.getlist('page_ids')
        global_view = 1 if request.form.get('allow_view') else 0; global_add = 1 if request.form.get('allow_add') else 0
        global_update = 1 if request.form.get('allow_update') else 0; global_delete = 1 if request.form.get('allow_delete') else 0
        try:
            for uid in user_ids:
                mod_detail = DB.fetch_one("SELECT pk_usermoddetailId FROM UM_UserModuleDetails WHERE fk_userId = ? AND fk_locid = ? AND fk_moduleId = ?", [uid, loc_id_target, module_id])
                if not mod_detail:
                    dt_id = date_id_15()
                    DB.execute("INSERT INTO UM_UserModuleDetails (fk_userId, fk_locid, fk_moduleId, Fk_InsUserId, Fk_UpdUserId, fk_insDateID, fk_updDateID) VALUES (?, ?, ?, ?, ?, ?, ?)", [uid, loc_id_target, safe_int(module_id, 0, 1), user_id, user_id, dt_id, dt_id])
                    mod_detail = DB.fetch_one("SELECT TOP 1 pk_usermoddetailId FROM UM_UserModuleDetails WHERE fk_userId = ? AND fk_locid = ? AND fk_moduleId = ? ORDER BY pk_usermoddetailId DESC", [uid, loc_id_target, module_id])
                    mod_detail_id = mod_detail['pk_usermoddetailId'] if mod_detail else None
                else: mod_detail_id = mod_detail['pk_usermoddetailId']
                if not mod_detail_id: continue
                for pid in page_ids:
                    allow_view = 1 if (request.form.get(f'view_{pid}') or global_view) else 0
                    allow_add = 1 if (request.form.get(f'add_{pid}') or global_add) else 0
                    allow_update = 1 if (request.form.get(f'update_{pid}') or global_update) else 0
                    allow_delete = 1 if (request.form.get(f'delete_{pid}') or global_delete) else 0
                    existing = DB.fetch_one("SELECT pk_pagerightid FROM UM_UserPageRights WHERE fk_usermoddetailId = ? AND fk_webpageId = ?", [mod_detail_id, pid])
                    if existing: DB.execute("UPDATE UM_UserPageRights SET AllowView=?, AllowAdd=?, AllowUpdate=?, AllowDelete=? WHERE pk_pagerightid = ?", [allow_view, allow_add, allow_update, allow_delete, existing['pk_pagerightid']])
                    else: DB.execute("INSERT INTO UM_UserPageRights (fk_usermoddetailId, fk_webpageId, AllowView, AllowAdd, AllowUpdate, AllowDelete) VALUES (?, ?, ?, ?, ?, ?)", [mod_detail_id, pid, allow_view, allow_add, allow_update, allow_delete])
            from app.cache import auth_cache
            from app.models.approvals import PendingApprovalsModel
            auth_cache.invalidate_all()
            PendingApprovalsModel.invalidate_all_caches()
            flash("Rights updated successfully for multiple users.", "success")
        except Exception: flash("Operation could not be completed. Record may be in use or invalid.", "danger")
        return redirect(url_for('umm.multiple_user_page_rights', module_id=module_id, loc_id=loc_id_target, user_type=request.form.get('user_type', 'HOD')))
    modules = DB.fetch_all("SELECT pk_moduleId as id, modulename as name FROM UM_Module_Mst WHERE active = 1 ORDER BY modulename")
    locations = DB.fetch_all("SELECT pk_locid as id, locname as name FROM Location_Mst ORDER BY locname")
    sel_module = request.args.get('module_id'); sel_loc = request.args.get('loc_id'); sel_type = request.args.get('user_type', 'HOD')
    pages = []
    if sel_module: pages = DB.fetch_all("SELECT W.pk_webpageId as id, W.menucaption as name, ISNULL(P.menucaption, 'Top Level') as parent_name FROM UM_WebPage_Mst W LEFT JOIN UM_WebPage_Mst P ON W.parentId = P.pk_webpageId WHERE W.fk_moduleId = ? AND ISNULL(W.activestatus, 1) = 1 AND ISNULL(W.selectable, 1) = 1 ORDER BY W.menucaption", [sel_module])
    if sel_type == 'HOD':
        users = DB.fetch_all("SELECT DISTINCT U.pk_userId as id, U.loginname, U.name, D.description as dept_name FROM UM_Users_Mst U INNER JOIN Department_Mst D ON U.fk_empId = D.Hod_Id WHERE U.active = 1 ORDER BY D.description, U.name")
    else:
        users = DB.fetch_all("SELECT DISTINCT U.pk_userId as id, U.loginname, U.name, D.description as dept_name FROM UM_Users_Mst U INNER JOIN SAL_Employee_Mst E ON U.fk_empId = E.pk_empid LEFT JOIN Department_Mst D ON E.fk_deptid = D.pk_deptid INNER JOIN SAL_Designation_Mst DESG ON E.fk_desgid = DESG.pk_desgid WHERE U.active = 1 AND DESG.isteaching = 1 ORDER BY U.name")
    return render_template('umm/multiple_user_page_rights.html', modules=modules, locations=locations, users=users, pages=pages, sel_module=sel_module, sel_loc=sel_loc, sel_type=sel_type, perm=perm)

# --- PAGETYPE-ROLE LINK ---
@umm_bp.route('/page_type_role_link', methods=['GET', 'POST'])
@permission_required('PageType-Role Link')
def page_type_role_link():
    user_id = session['user_id']; loc_id = session.get('selected_loc'); perm = NavModel.check_permission(user_id, loc_id, 'PageType-Role Link')
    if request.method == 'POST':
        action = (request.form.get('action') or '').strip().upper(); role_id = request.form.get('role_id')
        if action == 'DELETE':
            try: DB.execute("DELETE FROM UM_PageTypeRoleDetails WHERE fk_roleId = ?", [role_id]); flash("Page type role mapping deleted successfully.", "success")
            except Exception: flash("Operation could not be completed. Record may be in use or invalid.", "danger")
            return redirect(url_for('umm.page_type_role_link'))
        selected_page_types = request.form.getlist('page_type_ids')
        try:
            DB.execute("DELETE FROM UM_PageTypeRoleDetails WHERE fk_roleId = ?", [role_id])
            for ptid in selected_page_types: DB.execute("INSERT INTO UM_PageTypeRoleDetails (fk_roleId, fk_pagetypeId) VALUES (?, ?)", [role_id, ptid])
            flash("Page type role mapping updated.", "success")
        except Exception: flash("Operation could not be completed. Record may be in use or invalid.", "danger")
        return redirect(url_for('umm.page_type_role_link', role_id=role_id))
    roles = DB.fetch_all("SELECT pk_roleId as id, rolename as name FROM UM_Role_Mst ORDER BY rolename"); page_types = DB.fetch_all("SELECT pk_pagetypeId as id, pagetypename as name FROM UM_PageType_Mst ORDER BY pagetypename")
    assigned_roles = DB.fetch_all("SELECT DISTINCT R.pk_roleId as id, R.rolename as name FROM UM_Role_Mst R INNER JOIN UM_PageTypeRoleDetails RD ON R.pk_roleId = RD.fk_roleId ORDER BY R.rolename")
    selected_role = request.args.get('role_id'); assigned_pt_ids = []
    if selected_role:
        res = DB.fetch_all("SELECT fk_pagetypeId FROM UM_PageTypeRoleDetails WHERE fk_roleId = ?", [selected_role])
        assigned_pt_ids = [str(r['fk_pagetypeId']) for r in res]
    return render_template('umm/page_type_role_link.html', roles=roles, page_types=page_types, assigned_roles=assigned_roles, selected_role=selected_role, assigned_pt_ids=assigned_pt_ids, perm=perm)

# --- ROLE PAGE RIGHTS ---
@umm_bp.route('/role_page_rights', methods=['GET', 'POST'])
@permission_required('Role Page Rights')
def role_page_rights():
    user_id = session['user_id']; loc_id = session.get('selected_loc'); perm = NavModel.check_permission(user_id, loc_id, 'Role Page Rights')
    if request.method == 'POST':
        sel_role = request.form.get('role_id'); sel_module = request.form.get('module_id')
        try:
            role_mod = DB.fetch_one("SELECT pk_rolemodid FROM UM_RoleModule_Details WHERE fk_roleId = ? AND fk_moduleId = ?", [sel_role, sel_module])
            if not role_mod:
                DB.execute("INSERT INTO UM_RoleModule_Details (fk_roleId, fk_moduleId) VALUES (?, ?)", [sel_role, sel_module])
                role_mod = DB.fetch_one("SELECT @@IDENTITY as id"); role_mod_id = role_mod['id']
            else: role_mod_id = role_mod['pk_rolemodid']
            pages = DB.fetch_all("SELECT pk_webpageId as id FROM UM_WebPage_Mst WHERE fk_moduleId = ?", [sel_module])
            for p in pages:
                pid = str(p['id']); allow_view = 1 if request.form.get(f'view_{pid}') else 0; allow_add = 1 if request.form.get(f'add_{pid}') else 0; allow_update = 1 if request.form.get(f'update_{pid}') else 0; allow_delete = 1 if request.form.get(f'delete_{pid}') else 0
                existing = DB.fetch_one("SELECT pk_rpagerightid FROM UM_RolePage_Rights WHERE fk_rolemodid = ? AND fk_webpageId = ?", [role_mod_id, pid])
                if existing: DB.execute("UPDATE UM_RolePage_Rights SET AllowView=?, AllowAdd=?, AllowUpdate=?, AllowDelete=? WHERE pk_rpagerightid = ?", [allow_view, allow_add, allow_update, allow_delete, existing['pk_rpagerightid']])
                elif allow_view or allow_add or allow_update or allow_delete: DB.execute("INSERT INTO UM_RolePage_Rights (fk_rolemodid, fk_webpageId, AllowView, AllowAdd, AllowUpdate, AllowDelete) VALUES (?, ?, ?, ?, ?, ?)", [role_mod_id, pid, allow_view, allow_add, allow_update, allow_delete])
            from app.cache import auth_cache
            from app.models.approvals import PendingApprovalsModel
            auth_cache.invalidate_all()
            PendingApprovalsModel.invalidate_all_caches()
            flash("Role rights updated.", "success")
        except Exception: flash("Operation could not be completed. Record may be in use or invalid.", "danger")
        return redirect(url_for('umm.role_page_rights', role_id=sel_role, module_id=sel_module))
    roles = DB.fetch_all("SELECT pk_roleId as id, rolename as name FROM UM_Role_Mst ORDER BY rolename"); all_modules = DB.fetch_all("SELECT pk_moduleId as id, modulename as name FROM UM_Module_Mst WHERE active = 1 ORDER BY modulename")
    sel_role = request.args.get('role_id'); sel_module = request.args.get('module_id'); pages = []
    if sel_role and sel_module:
        role_mod = DB.fetch_one("SELECT pk_rolemodid FROM UM_RoleModule_Details WHERE fk_roleId = ? AND fk_moduleId = ?", [sel_role, sel_module])
        role_mod_id = role_mod['pk_rolemodid'] if role_mod else None
        pages = DB.fetch_all("""
            SELECT W.pk_webpageId as id, W.menucaption as name,
                   ISNULL(W.pagedescription, '') as description,
                   ISNULL(P.menucaption, '') as parent_name
            FROM UM_WebPage_Mst W
            LEFT JOIN UM_WebPage_Mst P ON W.parentId = P.pk_webpageId
            WHERE W.fk_moduleId = ? AND ISNULL(W.activestatus, 1) = 1 AND ISNULL(W.selectable, 1) = 1
            ORDER BY W.menucaption
        """, [sel_module])
        for p in pages:
            p['rights'] = {'AllowView': 0, 'AllowAdd': 0, 'AllowUpdate': 0, 'AllowDelete': 0}
            if role_mod_id:
                rights = DB.fetch_one("SELECT AllowView, AllowAdd, AllowUpdate, AllowDelete FROM UM_RolePage_Rights WHERE fk_rolemodid = ? AND fk_webpageId = ?", [role_mod_id, p['id']])
                if rights: p['rights'] = rights
    return render_template('umm/role_page_rights.html', roles=roles, all_modules=all_modules, pages=pages, sel_role=sel_role, sel_module=sel_module, perm=perm)

# --- MANAGE PAGE RIGHTS ---
@umm_bp.route('/manage_page_rights', methods=['GET', 'POST'])
@permission_required('Manage Page Rights')
def manage_page_rights():
    user_id = session['user_id']; loc_id = session.get('selected_loc'); perm = NavModel.check_permission(user_id, loc_id, 'Manage Page Rights')
    if request.method == 'POST':
        sel_loc = request.form.get('loc_id'); sel_user = request.form.get('user_id'); sel_module = request.form.get('module_id'); action = (request.form.get('action') or '').strip().upper() or 'UPDATE'
        if action == 'RESET': return redirect(url_for('umm.manage_page_rights'))
        try:
            mod_detail = DB.fetch_one("SELECT pk_usermoddetailId FROM UM_UserModuleDetails WHERE fk_userId = ? AND fk_locid = ? AND fk_moduleId = ?", [sel_user, sel_loc, sel_module])
            if not mod_detail:
                dt_id = date_id_15()
                DB.execute("INSERT INTO UM_UserModuleDetails (fk_userId, fk_locid, fk_moduleId, Fk_InsUserId, Fk_UpdUserId, fk_insDateID, fk_updDateID) VALUES (?, ?, ?, ?, ?, ?, ?)", [sel_user, sel_loc, safe_int(sel_module, 0, 1), user_id, user_id, dt_id, dt_id])
                mod_detail = DB.fetch_one("SELECT TOP 1 pk_usermoddetailId FROM UM_UserModuleDetails WHERE fk_userId = ? AND fk_locid = ? AND fk_moduleId = ? ORDER BY pk_usermoddetailId DESC", [sel_user, sel_loc, sel_module]); mod_detail_id = mod_detail['pk_usermoddetailId'] if mod_detail else None
            else: mod_detail_id = mod_detail['pk_usermoddetailId']
            if not mod_detail_id: raise RuntimeError("Unable to resolve user-module detail id.")
            pages = DB.fetch_all("SELECT pk_webpageId as id FROM UM_WebPage_Mst WHERE fk_moduleId = ?", [sel_module])
            for p in pages:
                pid = str(p['id']); allow_view = 1 if request.form.get(f'view_{pid}') else 0; allow_add = 1 if request.form.get(f'add_{pid}') else 0; allow_update = 1 if request.form.get(f'update_{pid}') else 0; allow_delete = 1 if request.form.get(f'delete_{pid}') else 0
                existing = DB.fetch_one("SELECT pk_pagerightid FROM UM_UserPageRights WHERE fk_usermoddetailId = ? AND fk_webpageId = ?", [mod_detail_id, pid])
                if existing: DB.execute("UPDATE UM_UserPageRights SET AllowView=?, AllowAdd=?, AllowUpdate=?, AllowDelete=? WHERE pk_pagerightid = ?", [allow_view, allow_add, allow_update, allow_delete, existing['pk_pagerightid']])
                elif allow_view or allow_add or allow_update or allow_delete: DB.execute("INSERT INTO UM_UserPageRights (fk_usermoddetailId, fk_webpageId, AllowView, AllowAdd, AllowUpdate, AllowDelete) VALUES (?, ?, ?, ?, ?, ?)", [mod_detail_id, pid, allow_view, allow_add, allow_update, allow_delete])
            from app.cache import auth_cache
            from app.models.approvals import PendingApprovalsModel
            auth_cache.invalidate_all()
            PendingApprovalsModel.invalidate_all_caches()
            flash("User page rights updated successfully.", "success")
        except Exception: flash("Operation could not be completed. Record may be in use or invalid.", "danger")
        return redirect(url_for('umm.manage_page_rights', loc_id=sel_loc, user_id=sel_user, module_id=sel_module))
    locations = DB.fetch_all("SELECT pk_locid as id, locname as name FROM Location_Mst ORDER BY locname"); all_modules = DB.fetch_all("SELECT pk_moduleId as id, modulename as name FROM UM_Module_Mst WHERE active = 1 ORDER BY modulename")
    sel_loc = request.args.get('loc_id'); sel_user = request.args.get('user_id'); sel_module = request.args.get('module_id')
    users = DB.fetch_all("SELECT pk_userId as id, loginname, name FROM UM_Users_Mst WHERE active = 1 ORDER BY loginname")
    pages = []
    if sel_user and sel_loc and sel_module:
        mod_detail = DB.fetch_one("SELECT pk_usermoddetailId FROM UM_UserModuleDetails WHERE fk_userId = ? AND fk_locid = ? AND fk_moduleId = ?", [sel_user, sel_loc, sel_module]); mod_detail_id = mod_detail['pk_usermoddetailId'] if mod_detail else None
        pages = DB.fetch_all("SELECT W.pk_webpageId as id, W.menucaption as name, ISNULL(P.menucaption, '') as parent_name FROM UM_WebPage_Mst W LEFT JOIN UM_WebPage_Mst P ON W.parentId = P.pk_webpageId WHERE W.fk_moduleId = ? AND ISNULL(W.activestatus, 1) = 1 AND ISNULL(W.selectable, 1) = 1 ORDER BY W.menucaption", [sel_module])
        rights_map = {}
        if mod_detail_id and pages:
            placeholders = ",".join(["?"] * len(pages))
            rows = DB.fetch_all(f"SELECT fk_webpageId as id, AllowView, AllowAdd, AllowUpdate, AllowDelete FROM UM_UserPageRights WHERE fk_usermoddetailId = ? AND fk_webpageId IN ({placeholders})", [mod_detail_id] + [p['id'] for p in pages])
            rights_map = {str(r['id']): r for r in rows}
        for p in pages:
            rights = rights_map.get(str(p['id'])) or {}; p['rights'] = {'AllowView': int(rights.get('AllowView') or 0), 'AllowAdd': int(rights.get('AllowAdd') or 0), 'AllowUpdate': int(rights.get('AllowUpdate') or 0), 'AllowDelete': int(rights.get('AllowDelete') or 0)}
    return render_template('umm/manage_page_rights.html', locations=locations, users=users, all_modules=all_modules, pages=pages, sel_loc=sel_loc, sel_user=sel_user, sel_module=sel_module, perm=perm)

# --- WEB PAGE MASTER ---
@umm_bp.route('/web_page_master', methods=['GET', 'POST'])
@permission_required('Web Page Master')
def web_page_master():
    user_id = session['user_id']; loc_id = session.get('selected_loc'); perm = NavModel.check_permission(user_id, loc_id, 'Web Page Master')
    if request.method == 'POST':
        data = request.form; action = (data.get('action') or '').strip().upper()
        if action == 'DELETE':
            delete_id = data.get('delete_id')
            try: DB.execute("DELETE FROM UM_WebPage_Mst WHERE pk_webpageId = ?", [delete_id]); flash("Web Page deleted successfully.", "success")
            except Exception: flash("Operation could not be completed. Record may be in use or invalid.", "danger")
            return redirect(url_for('umm.web_page_master'))
        edit_id = safe_int(data.get('edit_id'), 0, 0)
        caption = safe_str(data.get('menu_caption') or data.get('caption'), 150)
        page_name = safe_str(data.get('page_name') or caption, 150)
        page_path = safe_str(data.get('url') or data.get('path'), 255)
        tooltip = safe_str(data.get('tool_tip') or data.get('tooltip'), 255)
        parent_id = safe_int(data.get('parent_id'), 0, 0)
        display_order = safe_int(data.get('display_order') or data.get('order'), 0, 0, 999)
        active = 1 if data.get('active') else 0
        module_id = safe_int(data.get('module_id'), 0, 1)
        page_type_id = safe_int(data.get('page_type_id'), 1, 1)
        description = safe_str(data.get('remarks') or data.get('description'), 500)
        selectable = 1 if data.get('selectable') else 0
        params = [caption, page_name, page_path, tooltip, parent_id, display_order, active, module_id, page_type_id, description, selectable]
        try:
            if edit_id: DB.execute("UPDATE UM_WebPage_Mst SET menucaption=?, webpagename=?, pagepath=?, tooltip=?, parentId=?, displayorder=?, activestatus=?, fk_moduleId=?, fk_pagetypeId=?, pagedescription=?, selectable=? WHERE pk_webpageId=?", params + [edit_id]); flash("Web page updated successfully.", "success")
            else: DB.execute("INSERT INTO UM_WebPage_Mst (menucaption, webpagename, pagepath, tooltip, parentId, displayorder, activestatus, fk_moduleId, fk_pagetypeId, pagedescription, selectable) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)", params); flash("Web page created successfully.", "success")
        except Exception: flash("Operation could not be completed. Record may be in use or invalid.", "danger")
        return redirect(url_for('umm.web_page_master'))
    page = safe_int(request.args.get('page'), 1, 1, 10000)
    pagination, sql_limit = get_pagination("UM_WebPage_Mst W LEFT JOIN UM_Module_Mst M ON W.fk_moduleId = M.pk_moduleId", 
                                           page, order_by="ORDER BY M.modulename, W.displayorder")
    
    modules = DB.fetch_all("SELECT pk_moduleId as id, modulename as name FROM UM_Module_Mst ORDER BY modulename")
    page_types = DB.fetch_all("SELECT pk_pagetypeId as id, pagetypename as name FROM UM_PageType_Mst ORDER BY pagetypename")
    edit_data = None; edit_id = safe_int(request.args.get('edit_id'), 0, 0)
    if edit_id:
        edit_data = DB.fetch_one("""
            SELECT pk_webpageId as id, menucaption as name, webpagename as page_name,
                   pagepath as url, tooltip as tool_tip, parentId as parent_id,
                   displayorder as display_order, activestatus as active,
                   fk_moduleId as module_id, fk_pagetypeId as page_type_id,
                   pagedescription as remarks, selectable
            FROM UM_WebPage_Mst WHERE pk_webpageId = ?
        """, [edit_id])
    if edit_data and edit_data.get('module_id'):
        parent_pages = DB.fetch_all("SELECT pk_webpageId as id, menucaption as name FROM UM_WebPage_Mst WHERE fk_moduleId = ? AND ISNULL(activestatus, 1) = 1 ORDER BY menucaption", [edit_data['module_id']])
    else:
        parent_pages = DB.fetch_all("SELECT pk_webpageId as id, menucaption as name FROM UM_WebPage_Mst WHERE parentId = 0 OR parentId IS NULL ORDER BY menucaption")
    pages = DB.fetch_all(f"SELECT W.pk_webpageId as id, W.menucaption, M.modulename as modulename, W.displayorder, W.activestatus FROM UM_WebPage_Mst W LEFT JOIN UM_Module_Mst M ON W.fk_moduleId = M.pk_moduleId {sql_limit}")
    return render_template('umm/web_page_master.html', pages=pages, modules=modules, page_types=page_types, parent_pages=parent_pages, edit_data=edit_data, perm=perm, pagination=pagination)

# --- API ENDPOINTS ---
@umm_bp.route('/api/ddo/available_locations')
def api_umm_available_locations_by_ddo():
    ddo_id = safe_str(request.args.get('ddo'), 15)
    if not ddo_id: return jsonify([])
    locations = DB.fetch_all("""
        SELECT pk_locid as id, locname as name
        FROM Location_Mst
        WHERE pk_locid NOT IN (SELECT fk_locid FROM DDO_Loc_Mapping WHERE fk_locid IS NOT NULL)
           OR pk_locid IN (SELECT fk_locid FROM DDO_Loc_Mapping WHERE fk_ddoid = ?)
        ORDER BY CASE WHEN pk_locid IN (SELECT fk_locid FROM DDO_Loc_Mapping WHERE fk_ddoid = ?) THEN 1 ELSE 0 END, locname
    """, [ddo_id, ddo_id])
    return jsonify(locations)

@umm_bp.route('/api/location/employees')
def api_umm_employees_by_location():
    loc_id = safe_str(request.args.get('loc'), 15)
    ddo_id = safe_str(request.args.get('ddo'), 15)
    if not loc_id and not ddo_id:
        return jsonify([])
    where = ["1=1"]
    params = []
    if ddo_id:
        where.append("fk_ddoid = ?"); params.append(ddo_id)
    elif loc_id:
        where.append("fk_locid = ?"); params.append(loc_id)
    query = f"SELECT pk_empid as id, empcode as code, empname as name FROM SAL_Employee_Mst WHERE {' AND '.join(where)} ORDER BY empname"
    return jsonify(DB.fetch_all(query, params))

@umm_bp.route('/api/employee/details/<emp_id>')
def api_umm_employee_details(emp_id):
    query = """
        SELECT E.empname as name, D.description as department, DG.designation, E.email
        FROM SAL_Employee_Mst E
        LEFT JOIN Department_Mst D ON E.fk_deptid = D.pk_deptid
        LEFT JOIN SAL_Designation_Mst DG ON E.fk_desgid = DG.pk_desgid
        WHERE E.pk_empid = ?
    """
    return jsonify(DB.fetch_one(query, [emp_id]) or {})
@umm_bp.route('/api/employee/details_by_code')
def api_umm_employee_details_by_code():
    code = request.args.get('code')
    res = DB.fetch_one("""
        SELECT pk_empid as id, empname as name FROM SAL_Employee_Mst WHERE empcode = ?
    """, [code])
    return jsonify(res or {})

@umm_bp.route('/api/location/users')
def api_umm_users_by_location():
    loc_id = request.args.get('loc')
    if not loc_id: return jsonify([])
    query = "SELECT DISTINCT U.pk_userId as id, U.loginname, U.name FROM UM_Users_Mst U INNER JOIN UM_UserModuleDetails UD ON U.pk_userId = UD.fk_userId WHERE UD.fk_locid = ? AND U.active = 1 ORDER BY U.loginname"
    return jsonify(DB.fetch_all(query, [loc_id]))

@umm_bp.route('/api/user/modules')
def api_umm_modules_by_user_loc():
    user_id = request.args.get('user_id'); loc_id = request.args.get('loc')
    if not user_id or not loc_id: return jsonify([])
    query = "SELECT DISTINCT M.pk_moduleId as id, M.modulename as name FROM UM_UserModuleDetails UD INNER JOIN UM_Module_Mst M ON UD.fk_moduleId = M.pk_moduleId WHERE UD.fk_userId = ? AND UD.fk_locid = ? ORDER BY M.modulename"
    return jsonify(DB.fetch_all(query, [user_id, loc_id]))

@umm_bp.route('/api/module/pages')
def api_umm_pages_by_module():
    module_id = request.args.get('module_id')
    if not module_id: return jsonify([])
    query = "SELECT pk_webpageId as id, menucaption as name FROM UM_WebPage_Mst WHERE fk_moduleId = ? AND ISNULL(activestatus, 1) = 1 ORDER BY menucaption"
    return jsonify(DB.fetch_all(query, [module_id]))

# --- OTHER ROUTES ---
@umm_bp.route('/fetch_password', methods=['GET', 'POST'])
@permission_required('Fetch Password')
def fetch_password():
    if not is_portal_admin():
        flash("Access denied: Super Administrator privilege required.", "danger")
        return redirect(url_for('main.index'))
    user_id = session['user_id']; loc_id = session.get('selected_loc'); perm = NavModel.check_permission(user_id, loc_id, 'Fetch Password')
    users_list = DB.fetch_all("SELECT pk_userId as id, loginname FROM UM_Users_Mst ORDER BY active DESC, loginname ASC")
    password_info = None; selected_user_id = None
    if request.method == 'POST':
        selected_user_id = safe_str(request.form.get('target_user_id'), 15)
        if selected_user_id:
            password_info = DB.fetch_one("SELECT pk_userId as id, loginname, Plain_text as plain_text, password as password_hash FROM UM_Users_Mst WHERE pk_userId = ?", [selected_user_id])
            if password_info:
                from app.models.audit import AuditModel, get_client_ip, parse_browser_version
                AuditModel.log_action(
                    user_id=user_id, formname='FetchPass.aspx (/umm/fetch_password)',
                    action='FETCH_PASSWORD', ip_addr=get_client_ip(request),
                    browser=parse_browser_version(request.headers.get('User-Agent', '')),
                    primarykey=selected_user_id, tablename='UM_Users_Mst',
                    details=f'{{"target_login":"{password_info.get("loginname") or ""}"}}',
                    loc_id=loc_id or '',
                )
    return render_template('umm/fetch_password.html', users_list=users_list, selected_user_id=selected_user_id, password_info=password_info, perm=perm)

@umm_bp.route('/user_wise_log', methods=['GET', 'POST'])
@permission_required('User Wise Log')
def user_wise_log():
    from app.models.audit import AuditModel, get_client_ip, parse_browser_version
    from app.utils import get_pagination_range

    user_id = session['user_id']; loc_id = session.get('selected_loc'); perm = NavModel.check_permission(user_id, loc_id, 'User Wise Log')
    tab = safe_str(request.values.get('tab'), 20).lower()
    if tab not in ('logins', 'audit', 'sessions'):
        tab = 'logins'

    if request.method == 'POST':
        post_act = (request.form.get('action') or '').strip().upper()
        if post_act == 'FORCE_LOGOUT':
            if not is_portal_admin():
                flash("Only Administrator users can terminate active sessions.", "danger")
            else:
                ok = AuditModel.force_logout_session(
                    request.form.get('session_pk'),
                    actor_user_id=user_id,
                    ip_addr=get_client_ip(request),
                    user_agent=request.headers.get('User-Agent', ''),
                    loc_id=loc_id or '',
                )
                flash("Active session terminated successfully." if ok else "Session not found or already inactive.", "success" if ok else "warning")
            return redirect(url_for('umm.user_wise_log', tab='sessions'))
        if post_act == 'CLEAR_STALE':
            if not is_portal_admin():
                flash("Only Administrator users can clear stale sessions.", "danger")
            else:
                hrs = safe_int(request.form.get('hours'), 8, 1, 720)
                cleared = AuditModel.clear_stale_sessions(
                    hours=hrs,
                    actor_user_id=user_id,
                    ip_addr=get_client_ip(request),
                    user_agent=request.headers.get('User-Agent', ''),
                    loc_id=loc_id or '',
                )
                flash(f"Cleared {cleared:,} stale/abandoned active session record(s).", "success")
            return redirect(url_for('umm.user_wise_log', tab='sessions'))

    users = DB.fetch_all("SELECT pk_userId as id, loginname, ISNULL(name, '') as name FROM UM_Users_Mst ORDER BY active DESC, loginname ASC")
    today = datetime.now().strftime('%Y-%m-%d')
    sel_user = safe_str(request.values.get('user_id'), 25)
    ip_filter = safe_str(request.values.get('ip_filter'), 40)
    action_filter = safe_str(request.values.get('action_filter'), 30)
    form_filter = safe_str(request.values.get('form_filter'), 80)
    hours_window = safe_int(request.values.get('hours'), 24, 1, 720)
    show_all_active = (request.values.get('show_all') == '1')
    page = safe_int(request.values.get('page'), 1, 1, 10000)

    raw_from = request.values.get('from_date')
    raw_to = request.values.get('to_date')
    from_date = safe_date_iso(raw_from) or today
    to_date = safe_date_iso(raw_to) or today
    if from_date > to_date:
        from_date, to_date = to_date, from_date

    logs, audit_rows, active_sessions = [], [], []
    pagination = {'page': 1, 'per_page': 25, 'total': 0, 'total_pages': 1, 'has_prev': False, 'has_next': False}

    if tab == 'logins':
        logs, pagination, from_date, to_date = AuditModel.search_login_logs(
            user_id=sel_user, from_date=from_date, to_date=to_date, ip_filter=ip_filter, page=page, per_page=25
        )
    elif tab == 'audit':
        aud_from = safe_date_iso(raw_from) if raw_from else ''
        aud_to = safe_date_iso(raw_to) if raw_to else ''
        audit_rows, pagination = AuditModel.search_audit_trail(
            user_id=sel_user, action_filter=action_filter, form_filter=form_filter,
            ip_filter=ip_filter, from_date=aud_from, to_date=aud_to, page=page, per_page=25
        )
    else:
        active_sessions = AuditModel.get_active_sessions(
            hours=hours_window, user_filter=form_filter, show_all_active=show_all_active
        )

    page_range = get_pagination_range(pagination['page'], pagination['total_pages'])
    from_date_dmy = datetime.strptime(from_date, '%Y-%m-%d').strftime('%d/%m/%Y') if from_date else ''
    to_date_dmy = datetime.strptime(to_date, '%Y-%m-%d').strftime('%d/%m/%Y') if to_date else ''
    online_now = AuditModel.get_online_users_count()

    return render_template('umm/user_wise_log.html',
                           tab=tab, users=users, logs=logs, audit_rows=audit_rows,
                           active_sessions=active_sessions, total_count=pagination['total'],
                           pagination=pagination, page_range=page_range,
                           sel_user=sel_user, ip_filter=ip_filter,
                           action_filter=action_filter, form_filter=form_filter,
                           hours_window=hours_window, show_all_active=show_all_active,
                           from_date=from_date, to_date=to_date,
                           from_date_dmy=from_date_dmy, to_date_dmy=to_date_dmy,
                           online_now=online_now, is_admin=is_portal_admin(), perm=perm)


@umm_bp.route('/user_track/<target_user_id>', methods=['GET', 'POST'])
@permission_required('User Wise Log')
def user_track(target_user_id):
    from app.models.audit import AuditModel, get_client_ip
    user_id = session['user_id']; loc_id = session.get('selected_loc')
    tid = safe_str(target_user_id, 25)
    if request.method == 'POST' and (request.form.get('action') or '').strip().upper() == 'FORCE_LOGOUT':
        if not is_portal_admin():
            flash("Only Administrator users can terminate active sessions.", "danger")
        else:
            ok = AuditModel.force_logout_session(
                request.form.get('session_pk'), actor_user_id=user_id,
                ip_addr=get_client_ip(request), user_agent=request.headers.get('User-Agent', ''),
                loc_id=loc_id or '',
            )
            flash("Session terminated successfully." if ok else "Session already inactive.", "success" if ok else "warning")
        return redirect(url_for('umm.user_track', target_user_id=tid))

    dossier = AuditModel.get_user_full_track(tid)
    if not dossier:
        flash("User record not found.", "warning")
        return redirect(url_for('umm.user_wise_log'))
    return render_template('umm/user_track.html', dossier=dossier, is_admin=is_portal_admin())

@umm_bp.route('/send_message', methods=['GET', 'POST'])
@permission_required('Send Message')
def send_message():
    user_id = session['user_id']; loc_id = session.get('selected_loc'); perm = NavModel.check_permission(user_id, loc_id, 'Send Message')

    if request.method == 'POST':
        action = (request.form.get('action') or '').strip().upper()

        if action == 'RESET':
            return redirect(url_for('umm.send_message'))

        if action == 'DELETE':
            if not perm.get('AllowDelete'):
                flash("You do not have permission to delete.", "danger")
                return redirect(url_for('umm.send_message'))
            delete_id = safe_int(request.form.get('delete_id'), 0, 1)
            try:
                if delete_id:
                    DB.execute("DELETE FROM UM_CommonMessaging WHERE Pk_MsgId = ?", [delete_id])
                    flash("Message deleted successfully.", "success")
            except Exception: flash("Operation could not be completed. Record may be in use or invalid.", "danger")
            return redirect(url_for('umm.send_message'))

        if action == 'SAVE' or action == 'UPDATE':
            msg = safe_str(request.form.get('message'), 2000)
            is_active = 1 if request.form.get('is_active') else 0
            pub_date = safe_date_iso(request.form.get('publish_date')) or datetime.now().strftime('%Y-%m-%d')
            edit_id = safe_int(request.form.get('edit_id'), 0, 0)

            if not msg:
                flash("Message text is required.", "warning")
                return redirect(url_for('umm.send_message'))
            if edit_id and not perm.get('AllowUpdate'):
                flash("You do not have permission to update.", "danger")
                return redirect(url_for('umm.send_message'))
            if not edit_id and not perm.get('AllowAdd'):
                flash("You do not have permission to add.", "danger")
                return redirect(url_for('umm.send_message'))

            try:
                if edit_id:
                    DB.execute("""
                        UPDATE UM_CommonMessaging
                        SET Messages = ?, PublishDate = ?, isactive = ?
                        WHERE Pk_MsgId = ?
                    """, [msg, pub_date, is_active, edit_id])
                    flash("Message updated successfully.", "success")
                else:
                    DB.execute("""
                        INSERT INTO UM_CommonMessaging (Messages, PublishDate, isactive)
                        VALUES (?, ?, ?)
                    """, [msg, pub_date, is_active])
                    flash("Message saved successfully.", "success")
            except Exception: flash("Operation could not be completed. Record may be in use or invalid.", "danger")
            return redirect(url_for('umm.send_message'))

    messages_list = DB.fetch_all("""
        SELECT M.Pk_MsgId as id, M.Messages as message, M.PublishDate, M.isactive,
               D.Description as ddo_name, L.locname as loc_name
        FROM UM_CommonMessaging M
        LEFT JOIN DDO_Mst D ON M.fk_ddoid = D.pk_ddoid
        LEFT JOIN Location_Mst L ON M.fk_locid = L.pk_locid
        ORDER BY M.PublishDate DESC
    """)

    edit_data = None; edit_id = safe_int(request.args.get('edit_id'), 0, 0)
    if edit_id:
        edit_data = DB.fetch_one("SELECT Pk_MsgId as id, Messages as message, PublishDate, isactive FROM UM_CommonMessaging WHERE Pk_MsgId = ?", [edit_id])
        if edit_data and edit_data['PublishDate']:
            edit_data['PublishDate'] = edit_data['PublishDate'].strftime('%d/%m/%Y')

    return render_template('umm/send_message.html',
                           messages_list=messages_list, edit_data=edit_data,
                           perm=perm)

@umm_bp.route('/login_image_management', methods=['GET', 'POST'])
@permission_required('User Login Management')
def login_image_management():
    user_id = session['user_id']; loc_id = session.get('selected_loc'); perm = NavModel.check_permission(user_id, loc_id, 'User Login Management')
    allowed_exts = {'.png', '.jpg', '.jpeg', '.gif', '.webp'}
    max_bytes = 5 * 1024 * 1024
    if request.method == 'POST':
        action = (request.form.get('action') or '').strip().lower()
        if action == 'upload':
            if not perm.get('AllowAdd'):
                flash("You do not have permission to upload images.", "danger")
                return redirect(url_for('umm.login_image_management'))
            file = request.files.get('image_file')
            if not file or not file.filename:
                flash("Please select an image file to upload.", "warning")
                return redirect(url_for('umm.login_image_management'))
            clean_name = safe_filename(file.filename, default='login_banner')
            ext = os.path.splitext(clean_name)[1].lower()
            if ext not in allowed_exts:
                flash("Invalid file type. Allowed image formats: PNG, JPG, JPEG, GIF, WEBP.", "danger")
                return redirect(url_for('umm.login_image_management'))
            file.seek(0, os.SEEK_END)
            size = file.tell()
            file.seek(0)
            if size <= 0 or size > max_bytes:
                flash("Image must be non-empty and under 5 MB.", "danger")
                return redirect(url_for('umm.login_image_management'))
            upload_dir = os.path.join(os.getcwd(), 'app', 'static', 'uploads', 'login_images')
            os.makedirs(upload_dir, exist_ok=True)
            ts_name = f"{datetime.now().strftime('%Y%m%d%H%M%S')}_{clean_name}"
            file.save(os.path.join(upload_dir, ts_name))
            rel_path = f"/static/uploads/login_images/{ts_name}"
            DB.execute(
                "INSERT INTO LoginPageImgManage_mst (ImageName, Imagepath, isActive, IsActiveStdPortal, UserId, Date) "
                "VALUES (?, ?, 0, 0, ?, GETDATE())",
                [ts_name, rel_path, user_id]
            )
            flash("Image uploaded successfully.", "success")
        elif request.form.get('delete_id'):
            if not perm.get('AllowDelete'):
                flash("You do not have permission to delete images.", "danger")
                return redirect(url_for('umm.login_image_management'))
            del_id = safe_int(request.form.get('delete_id'), 0, 1)
            if del_id:
                DB.execute("DELETE FROM LoginPageImgManage_mst WHERE Pk_Lpgid = ?", [del_id])
                flash("Image deleted.", "success")
        elif action == 'update':
            if not perm.get('AllowUpdate'):
                flash("You do not have permission to update settings.", "danger")
                return redirect(url_for('umm.login_image_management'))
            DB.execute("UPDATE LoginPageImgManage_mst SET isActive = 0, IsActiveStdPortal = 0")
            for key in request.form:
                if key.startswith('active_'):
                    iid = safe_int(key.split('_', 1)[1], 0, 1)
                    if iid:
                        DB.execute("UPDATE LoginPageImgManage_mst SET isActive = 1 WHERE Pk_Lpgid = ?", [iid])
                if key.startswith('student_'):
                    iid = safe_int(key.split('_', 1)[1], 0, 1)
                    if iid:
                        DB.execute("UPDATE LoginPageImgManage_mst SET IsActiveStdPortal = 1 WHERE Pk_Lpgid = ?", [iid])
            flash("Settings updated.", "success")
        return redirect(url_for('umm.login_image_management'))
    images = DB.fetch_all("SELECT Pk_Lpgid as id, ImageName as filename, Imagepath as url, isActive as active, IsActiveStdPortal as student_active FROM LoginPageImgManage_mst ORDER BY Pk_Lpgid DESC")
    return render_template('umm/login_image_management.html', images=images, perm=perm)


# Register extended UMM Module 30 routes (Database Backup, Password Policies, Scheme Master,
# User Location Scheme Map, Financial Year Master, Change Financial Year, Login Log Export)
from app.blueprints import umm_ext  # noqa: E402, F401


# ==============================================================================
# USER MANAGEMENT ANALYTICS DASHBOARD (Module 30)
# ==============================================================================

@umm_bp.route('/')
@umm_bp.route('/dashboard')
def dashboard():
    if 'user_id' not in session:
        return redirect(url_for('auth.login'))
    if not _has_umm_access():
        flash('You do not have permission to access User Management.', 'danger')
        return redirect(url_for('main.index'))
    session['current_module_id'] = '30'
    session['ui_mode'] = 'standard'
    roles = DB.fetch_all("SELECT pk_roleId AS id, LTRIM(RTRIM(rolename)) AS name FROM UM_Role_Mst ORDER BY rolename")
    return render_template('umm/dashboard.html', roles=roles)


@umm_bp.route('/api/dashboard_stats')
def api_umm_dashboard_stats():
    if 'user_id' not in session:
        return jsonify({'error': 'Unauthorized'}), 401
    if not _has_umm_access():
        return jsonify({'error': 'Forbidden'}), 403
    from app.cache import data_cache
    from app.models.audit import AuditModel
    role_id = safe_int(request.args.get('role_id'), 0)
    active_f = safe_str(request.args.get('active'), 4)

    cache_key = ('umm_dash_v2', role_id, active_f)
    cached, hit = data_cache.get(cache_key)
    if hit:
        return jsonify(cached)

    u_where = ["1=1"]
    u_params = []
    if role_id:
        u_where.append("u.fk_roleId = ?")
        u_params.append(role_id)
    if active_f in ('1', '0'):
        u_where.append("ISNULL(u.active, 0) = ?")
        u_params.append(int(active_f))
    uw_sql = " AND ".join(u_where)

    u_kpi = DB.fetch_one(f"""
        SELECT
            COUNT(*) AS total_users,
            SUM(CASE WHEN ISNULL(u.active, 0) = 1 THEN 1 ELSE 0 END) AS active_users,
            SUM(CASE WHEN ISNULL(u.active, 0) = 0 THEN 1 ELSE 0 END) AS inactive_users
        FROM UM_Users_Mst u
        WHERE {uw_sql}
    """, u_params) or {}

    roles_cnt = DB.fetch_scalar("SELECT COUNT(*) FROM UM_Role_Mst") or 0
    mods_cnt = DB.fetch_scalar("SELECT COUNT(*) FROM UM_Module_Mst") or 0
    pages_cnt = DB.fetch_scalar("SELECT COUNT(*) FROM UM_WebPage_Mst WHERE ISNULL(activestatus, 1) = 1") or 0
    rights_cnt = DB.fetch_scalar("""
        SELECT SUM(p.rows) FROM sys.partitions p
        INNER JOIN sys.tables t ON p.object_id = t.object_id
        WHERE t.name = 'UM_UserPageRights' AND p.index_id IN (0, 1)
    """) or 0
    login_total = DB.fetch_scalar("""
        SELECT SUM(p.rows) FROM sys.partitions p
        INNER JOIN sys.tables t ON p.object_id = t.object_id
        WHERE t.name = 'UM_UserLoginLog' AND p.index_id IN (0, 1)
    """) or 0
    audit_total = DB.fetch_scalar("""
        SELECT SUM(p.rows) FROM sys.partitions p
        INNER JOIN sys.tables t ON p.object_id = t.object_id
        WHERE t.name = 'AuditTrial' AND p.index_id IN (0, 1)
    """) or 0
    online_users = AuditModel.get_online_users_count()

    # 1. Users by Role
    role_rows = DB.fetch_all(f"""
        SELECT LTRIM(RTRIM(ISNULL(r.rolename, 'Unassigned'))) AS name, COUNT(*) AS cnt
        FROM UM_Users_Mst u
        LEFT JOIN UM_Role_Mst r ON u.fk_roleId = r.pk_roleId
        WHERE {uw_sql}
        GROUP BY r.rolename
        ORDER BY cnt DESC
    """, u_params)

    # 2. Module Access Summary (Users & Pages per Module)
    mod_rows = DB.fetch_all("""
        SELECT TOP 15
            m.pk_moduleId,
            LTRIM(RTRIM(m.modulename)) AS module_name,
            ISNULL(uc.user_cnt, 0) AS users,
            ISNULL(pc.page_cnt, 0) AS pages
        FROM UM_Module_Mst m
        LEFT JOIN (
            SELECT fk_moduleId, COUNT(DISTINCT fk_userId) AS user_cnt
            FROM UM_UserModuleDetails GROUP BY fk_moduleId
        ) uc ON m.pk_moduleId = uc.fk_moduleId
        LEFT JOIN (
            SELECT fk_moduleId, COUNT(*) AS page_cnt
            FROM UM_WebPage_Mst WHERE ISNULL(activestatus, 1) = 1 GROUP BY fk_moduleId
        ) pc ON m.pk_moduleId = pc.fk_moduleId
        WHERE ISNULL(uc.user_cnt, 0) > 0 OR ISNULL(pc.page_cnt, 0) > 0
        ORDER BY users DESC, pages DESC
    """)

    # 3. Top Locations by Default Users
    loc_rows = DB.fetch_all(f"""
        SELECT TOP 10
            LTRIM(RTRIM(ISNULL(l.locname, ISNULL(u.fk_defaultlocation, 'Unassigned')))) AS loc_name,
            COUNT(*) AS cnt
        FROM UM_Users_Mst u
        LEFT JOIN Location_Mst l ON u.fk_defaultlocation = l.pk_locid
        WHERE {uw_sql}
        GROUP BY l.locname, u.fk_defaultlocation
        ORDER BY cnt DESC
    """, u_params)

    # 4. Recent 14-day Login Activity (fast indexed scan on last 50k rows)
    log_rows = DB.fetch_all("""
        SELECT TOP 14 CONVERT(varchar(10), logintime, 120) AS dt, COUNT(*) AS cnt
        FROM (SELECT TOP 50000 logintime FROM UM_UserLoginLog ORDER BY pk_ulogid DESC) x
        WHERE logintime IS NOT NULL
        GROUP BY CONVERT(varchar(10), logintime, 120)
        ORDER BY dt DESC
    """)
    log_rows = list(reversed(log_rows))

    # 5. Top Web Pages by Module (Top 10)
    page_mods = sorted(mod_rows, key=lambda x: int(x['pages'] or 0), reverse=True)[:10]

    payload = {
        'kpi': {
            'total_users': int(u_kpi.get('total_users') or 0),
            'active_users': int(u_kpi.get('active_users') or 0),
            'inactive_users': int(u_kpi.get('inactive_users') or 0),
            'roles_cnt': int(roles_cnt),
            'mods_cnt': int(mods_cnt),
            'pages_cnt': int(pages_cnt),
            'rights_cnt': int(rights_cnt),
            'login_total': int(login_total),
            'audit_total': int(audit_total),
            'online_users': int(online_users),
        },
        'roles': {
            'categories': [r['name'] for r in role_rows],
            'counts': [int(r['cnt'] or 0) for r in role_rows],
        },
        'status_pie': [
            {'name': 'Active Users', 'y': int(u_kpi.get('active_users') or 0), 'color': '#16a34a'},
            {'name': 'Inactive Users', 'y': int(u_kpi.get('inactive_users') or 0), 'color': '#dc2626'},
        ],
        'mod_users': {
            'categories': [r['module_name'] for r in mod_rows[:12]],
            'users': [int(r['users'] or 0) for r in mod_rows[:12]],
        },
        'mod_pages': {
            'categories': [r['module_name'] for r in page_mods],
            'pages': [int(r['pages'] or 0) for r in page_mods],
        },
        'locations': {
            'categories': [r['loc_name'] for r in loc_rows],
            'counts': [int(r['cnt'] or 0) for r in loc_rows],
        },
        'login_trend': {
            'categories': [r['dt'] for r in log_rows],
            'counts': [int(r['cnt'] or 0) for r in log_rows],
        },
        'mod_table': [
            {
                'id': int(r['pk_moduleId']),
                'name': r['module_name'],
                'users': int(r['users'] or 0),
                'pages': int(r['pages'] or 0),
            }
            for r in mod_rows
        ],
    }
    data_cache.set(cache_key, payload, ttl=120)
    return jsonify(payload)
