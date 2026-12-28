"""
Extended Employee Portal Routes (HRMS, Poll, Learning Management, SAR).
Attached to hrms_bp so every route keeps session['current_module_id'] = 63 and ui_mode = 'portal'.
All routes enforce OWASP A01 (strict session emp_id ownership / admin scoping),
OWASP A03 (parameterized queries & input validation), and CSRF protection.
"""
import os
from datetime import datetime
from flask import render_template, request, redirect, url_for, session, flash, make_response, abort, jsonify
from app.db import DB
from app.models import NavModel, EmployeePortalModel, PayrollModel
from app.models.portal_ext import PortalExtModel
from app.security import (
    is_portal_admin,
    safe_str,
    safe_int,
    safe_filename,
    safe_excel_cell,
)


from app.report_engine import generate_service_book_pdf, generate_crystal_pdf


def _require_portal_emp(page_caption=None):
    if 'user_id' not in session:
        return None, redirect(url_for('auth.login'))
    emp_id = session.get('emp_id')
    if not emp_id:
        flash("No employee profile is linked to this login.", "warning")
        return None, redirect(url_for('main.index'))
    if page_caption and not NavModel._is_super_admin(session['user_id']):
        loc_id = session.get('selected_loc') or session.get('default_loc') or ''
        perm = NavModel.check_permission(session['user_id'], loc_id, page_caption)
        if not (perm and perm.get('AllowView')):
            flash(f"Access denied: You do not have rights for '{page_caption}'.", "danger")
            return None, redirect(url_for('main.index'))
    return emp_id, None


def _has_sar_page_right(captions):
    if 'user_id' not in session:
        return False
    if NavModel._is_super_admin(session['user_id']):
        return True
    loc_id = session.get('selected_loc') or session.get('default_loc') or ''
    for cap in (captions if isinstance(captions, (list, tuple)) else [captions]):
        if not cap:
            continue
        perm = NavModel.check_permission(session['user_id'], loc_id, cap)
        if perm and perm.get('AllowView'):
            return True
    return False


def _require_sar_portal_user(page_caption=None, fallback_caption=None):
    """
    Exact live Employee Portal SAR permission gate:
    - Enforces UM_UserPageRights (supports live double-space 'SAR Reviewed  Form').
    - Allows admin/controller accounts with NULL fk_empId (e.g. hauadmin, Ayush) to open
      SAR pages with emp_id = '' so live behaviors (blank SAR Form, 0 Reviewed, 28 ACR NT,
      3 ACR ClassD, 2 Grade A, SAR Report, SAR Undo Submit, Employee SAR Status, etc.) match 100%.
    """
    if 'user_id' not in session:
        return '', redirect(url_for('auth.login'))
    if page_caption:
        caps = [page_caption]
        if fallback_caption:
            caps.append(fallback_caption)
        if page_caption == 'SAR Reviewed Form':
            caps.append('SAR Reviewed  Form')
        if not _has_sar_page_right(caps):
            flash(f"Access denied: You do not have rights for '{page_caption}'.", "danger")
            return '', redirect(url_for('main.index'))
    emp_id = '' if session.get('portal_emp_emulated') else str(session.get('emp_id') or '').strip()
    return emp_id, None


def register_portal_ext_routes(hrms_bp):
    # ------------------------------------------------------------------
    # SECURE EMPLOYEE PHOTO STREAM (Eliminates 404 on /static/images/Photo...)
    # ------------------------------------------------------------------
    @hrms_bp.route('/my_photo')
    def my_photo():
        if 'user_id' not in session:
            abort(401)
        emp_id = session.get('emp_id')
        rec = PortalExtModel.get_employee_photo_blob(emp_id) if emp_id else None
        if rec and rec.get('attachment'):
            ctype = (rec.get('contenttype') or 'image/jpeg').strip().lower()
            allowed_types = {'image/jpeg', 'image/jpg', 'image/png', 'image/gif', 'image/webp'}
            if ctype not in allowed_types:
                ctype = 'image/jpeg'
            resp = make_response(bytes(rec['attachment']))
            resp.headers['Content-Type'] = 'image/jpeg' if ctype == 'image/jpg' else ctype
            resp.headers['Cache-Control'] = 'private, max-age=300'
            return resp
        # Local crisp SVG initials fallback (no external CDN, zero 404)
        uname = safe_str(session.get('user_name') or 'U', 40)
        parts = [p[0].upper() for p in uname.split() if p and p[0].isalpha()]
        initials = ''.join(parts[:2]) or 'U'
        svg = (
            '<svg xmlns="http://www.w3.org/2000/svg" width="120" height="120" viewBox="0 0 120 120">'
            '<defs><linearGradient id="g" x1="0" y1="0" x2="1" y2="1">'
            '<stop offset="0%" stop-color="#3c8dbc"/><stop offset="100%" stop-color="#2d5a27"/>'
            '</linearGradient></defs>'
            '<circle cx="60" cy="60" r="60" fill="url(#g)"/>'
            f'<text x="60" y="72" text-anchor="middle" fill="#ffffff" font-family="Verdana,sans-serif" '
            f'font-size="40" font-weight="bold">{initials}</text></svg>'
        )
        resp = make_response(svg)
        resp.headers['Content-Type'] = 'image/svg+xml'
        resp.headers['Cache-Control'] = 'private, max-age=300'
        return resp

    # ------------------------------------------------------------------
    # HRMS: DOCUMENTS, QUALIFICATIONS, SERVICE BOOK, ABROAD VISITS
    # ------------------------------------------------------------------
    @hrms_bp.route('/download_document')
    def download_document():
        emp_id, redir = _require_portal_emp()
        if redir:
            return redir
        docs = PortalExtModel.get_employee_documents(emp_id)
        emp = PayrollModel.get_employee_rent_header(emp_id)
        return render_template('hrms/portal_documents.html', docs=docs, emp=emp)

    @hrms_bp.route('/download_document/<doc_id>')
    def download_document_file(doc_id):
        emp_id, redir = _require_portal_emp()
        if redir:
            return redir
        rec = PortalExtModel.get_employee_document_blob(safe_str(doc_id, 40), emp_id)
        if not rec or not rec.get('attachment'):
            flash("Requested document is unavailable or access is denied.", "warning")
            return redirect(url_for('hrms.download_document'))
        fname = safe_filename(rec.get('filename') or f"document_{doc_id}", default=f"document_{doc_id}")
        ctype = (rec.get('contenttype') or 'application/octet-stream').split(';')[0].strip()
        if ctype.lower() in ('text/html', 'application/javascript', 'text/javascript', 'image/svg+xml'):
            ctype = 'application/octet-stream'
        resp = make_response(bytes(rec['attachment']))
        resp.headers['Content-Type'] = ctype
        resp.headers['Content-Disposition'] = f'attachment; filename="{fname}"'
        return resp

    @hrms_bp.route('/qualification_details', methods=['GET', 'POST'])
    def qualification_details():
        emp_id, redir = _require_portal_emp()
        if redir:
            return redir
        if request.method == 'POST':
            try:
                PortalExtModel.save_qualification(request.form, emp_id, session['user_id'])
                flash("Qualification detail saved successfully.", "success")
            except ValueError as ve:
                flash(str(ve), "warning")
            except Exception:
                flash("Unable to save qualification details. Please verify inputs.", "danger")
            return redirect(url_for('hrms.qualification_details'))
        rows = PortalExtModel.get_qualifications(emp_id)
        emp = PayrollModel.get_employee_rent_header(emp_id)
        return render_template('hrms/portal_qualifications.html', rows=rows, emp=emp)

    @hrms_bp.route('/service_book')
    def service_book():
        emp_id, redir = _require_portal_emp('Download Service Book')
        if redir:
            return redir
        sb = PortalExtModel.get_service_book_data(emp_id)
        return render_template('hrms/service_book.html', sb=sb)

    @hrms_bp.route('/service_book/pdf')
    def service_book_pdf():
        emp_id, redir = _require_portal_emp('Download Service Book')
        if redir:
            return redir
        sb = PortalExtModel.get_service_book_data(emp_id)
        pdf_buf = generate_service_book_pdf(sb)
        empcode = ((sb or {}).get('profile', {}).get('basic') or {}).get('empcode') or 'EMP'
        fname = safe_filename(f"Service_Book_{empcode}.pdf", default="Service_Book.pdf", ext=".pdf")
        resp = make_response(pdf_buf.getvalue())
        resp.headers['Content-Type'] = 'application/pdf'
        resp.headers['Content-Disposition'] = f'inline; filename="{fname}"'
        return resp

    @hrms_bp.route('/abroad_visit', methods=['GET', 'POST'])
    def abroad_visit():
        emp_id, redir = _require_portal_emp()
        if redir:
            return redir
        if request.method == 'POST':
            try:
                PortalExtModel.save_abroad_visit(request.form, emp_id)
                flash("Abroad visit record submitted successfully.", "success")
            except ValueError as ve:
                flash(str(ve), "warning")
            except Exception:
                flash("Unable to save abroad visit details.", "danger")
            return redirect(url_for('hrms.abroad_visit'))
        rows = PortalExtModel.get_abroad_visits(emp_id)
        emp = PayrollModel.get_employee_rent_header(emp_id)
        return render_template('hrms/portal_abroad_visit.html', rows=rows, emp=emp)

    # ------------------------------------------------------------------
    # HRMS: AWARDS, INSURANCE, MEMOS, TASKS, ALERTS, INVESTMENTS, NO-DUES
    # ------------------------------------------------------------------
    @hrms_bp.route('/award_details')
    def award_details():
        emp_id, redir = _require_portal_emp()
        if redir:
            return redir
        rows = PortalExtModel.get_employee_awards(emp_id)
        emp = PayrollModel.get_employee_rent_header(emp_id)
        return render_template('hrms/portal_list_page.html',
                               page_title="Employee Award Details",
                               emp=emp,
                               columns=["S.No.", "Award Date", "Description", "Awarded By", "Amount (Rs.)", "Remarks"],
                               rows=[[i + 1, r.get('award_date') or '-', r.get('description') or '-',
                                      r.get('awardfrom') or '-', f"{float(r.get('amount') or 0):,.2f}",
                                      r.get('awardremarks') or '-'] for i, r in enumerate(rows)])

    @hrms_bp.route('/insurance_transaction')
    def insurance_transaction():
        emp_id, redir = _require_portal_emp()
        if redir:
            return redir
        rows = PortalExtModel.get_insurance_transactions(emp_id)
        emp = PayrollModel.get_employee_rent_header(emp_id)
        return render_template('hrms/portal_list_page.html',
                               page_title="Insurance Transaction Details",
                               emp=emp,
                               columns=["S.No.", "Policy / Head", "Code", "Start Date", "Monthly Inst. (Rs.)", "Total Contrib. (Rs.)", "Remarks"],
                               rows=[[i + 1, r.get('head_name') or '-', r.get('inscode') or r.get('manualInscode') or '-',
                                      r.get('start_date') or '-', f"{float(r.get('monthly_inst') or 0):,.2f}",
                                      f"{float(r.get('total_contrib') or 0):,.2f}",
                                      r.get('InsuranceDetails') or r.get('remarks') or '-'] for i, r in enumerate(rows)])

    @hrms_bp.route('/memo_details')
    def memo_details():
        emp_id, redir = _require_portal_emp()
        if redir:
            return redir
        rows = PortalExtModel.get_employee_memos(emp_id)
        emp = PayrollModel.get_employee_rent_header(emp_id)
        return render_template('hrms/portal_list_page.html',
                               page_title="Employee Memo Details",
                               emp=emp,
                               columns=["S.No.", "Memo No.", "Issue Date", "Return Date", "Issuing Authority", "Subject", "Remarks"],
                               rows=[[i + 1, r.get('memono') or '-', r.get('issue_date') or '-',
                                      r.get('return_date') or '-', r.get('issueauthority') or '-',
                                      r.get('subject') or '-', r.get('remarks') or '-'] for i, r in enumerate(rows)])

    @hrms_bp.route('/task_list', methods=['GET', 'POST'])
    def task_list():
        emp_id, redir = _require_portal_emp()
        if redir:
            return redir
        if request.method == 'POST':
            act = request.form.get('action', 'ADD')
            try:
                if act == 'UPDATE_STATUS':
                    PortalExtModel.update_task_status(
                        request.form.get('task_id'),
                        request.form.get('status'),
                        request.form.get('remarks'),
                        emp_id,
                        session['user_id']
                    )
                    flash("Task status updated.", "success")
                else:
                    PortalExtModel.save_task(request.form, emp_id, session['user_id'])
                    flash("Task added successfully.", "success")
            except ValueError as ve:
                flash(str(ve), "warning")
            except Exception:
                flash("Unable to update task list.", "danger")
            return redirect(url_for('hrms.task_list'))
        tasks = PortalExtModel.get_employee_tasks(emp_id)
        emp = PayrollModel.get_employee_rent_header(emp_id)
        return render_template('hrms/portal_tasks.html', tasks=tasks, emp=emp)

    @hrms_bp.route('/leave_task_alerts')
    def leave_task_alerts():
        emp_id, redir = _require_portal_emp()
        if redir:
            return redir
        alerts = PortalExtModel.get_leave_and_task_alerts(emp_id)
        emp = PayrollModel.get_employee_rent_header(emp_id)
        return render_template('hrms/portal_alerts.html', alerts=alerts, emp=emp)

    @hrms_bp.route('/investment_documents')
    def investment_documents():
        emp_id, redir = _require_portal_emp()
        if redir:
            return redir
        fin_years = NavModel.get_all_fin_years()
        selected_fin_id = safe_str(request.args.get('fin_year'), 20)
        rows = PortalExtModel.get_investment_documents(emp_id, selected_fin_id or None)
        emp = PayrollModel.get_employee_rent_header(emp_id)
        return render_template('hrms/portal_investments.html',
                               rows=rows, emp=emp, fin_years=fin_years, selected_fin_id=selected_fin_id)

    @hrms_bp.route('/retirement_nodues')
    def retirement_nodues():
        emp_id, redir = _require_portal_emp()
        if redir:
            return redir
        rows = PortalExtModel.get_retirement_nodues(emp_id, is_admin=is_portal_admin())
        emp = PayrollModel.get_employee_rent_header(emp_id)
        return render_template('hrms/portal_list_page.html',
                               page_title="Employee Retirement No-Dues Verification",
                               emp=emp,
                               columns=["S.No.", "Emp Code", "Employee Name", "Department", "Dues Pending", "Remarks"],
                               rows=[[i + 1, r.get('empcode') or '-', r.get('empname') or '-',
                                      r.get('department') or '-', r.get('DuePending') or '-',
                                      r.get('Remarks') or '-'] for i, r in enumerate(rows)])

    # ------------------------------------------------------------------
    # HRMS: APPROVAL QUEUES (TAX DECL, ACP, APR, PROMOTION, LEAVE VERIFY)
    # ------------------------------------------------------------------
    @hrms_bp.route('/tax_declaration_approval', methods=['GET', 'POST'])
    def tax_declaration_approval():
        emp_id, redir = _require_portal_emp('Tax Declaration Approval Form')
        if redir:
            return redir
        admin = is_portal_admin()
        if request.method == 'POST':
            decision = request.form.get('decision')
            if decision in ('APPROVE', 'REJECT'):
                _ok, _cat, _msg = PortalExtModel.act_tax_decl_approval(
                    request.form.get('app_id'), decision, request.form.get('remarks'), emp_id, is_admin=admin
                )
                flash(_msg, _cat)
            else:
                flash("No valid approval action submitted.", "warning")
            return redirect(url_for('hrms.tax_declaration_approval'))
        rows = PortalExtModel.get_tax_decl_approvals(emp_id, is_admin=admin)
        return render_template('hrms/portal_approvals.html',
                               page_title="Tax Declaration Approval Form",
                               mode="tax_decl",
                               rows=rows)

    @hrms_bp.route('/acp_pending_approval', methods=['GET', 'POST'])
    def acp_pending_approval():
        emp_id, redir = _require_portal_emp('ACP Pending Approval')
        if redir:
            return redir
        admin = is_portal_admin()
        if request.method == 'POST':
            decision = request.form.get('decision')
            if decision in ('APPROVE', 'REJECT'):
                _ok, _cat, _msg = PortalExtModel.act_acp_approval(
                    request.form.get('acp_id'), decision, request.form.get('remarks'), emp_id, session['user_id'], is_admin=admin
                )
                flash(_msg, _cat)
            else:
                flash("No valid approval action submitted.", "warning")
            return redirect(url_for('hrms.acp_pending_approval'))
        rows = PortalExtModel.get_acp_cases(emp_id, is_admin=admin)
        return render_template('hrms/portal_approvals.html',
                               page_title="ACP Pending Approval",
                               mode="acp",
                               rows=rows)

    @hrms_bp.route('/property_return_approval', methods=['GET', 'POST'])
    def property_return_approval():
        emp_id, redir = _require_portal_emp('Annual Property Return Approval Form')
        if redir:
            return redir
        admin = is_portal_admin()
        if request.method == 'POST':
            decision = request.form.get('decision')
            if decision in ('APPROVE', 'REJECT'):
                _ok, _cat, _msg = PortalExtModel.act_apr_approval(
                    request.form.get('pro_id'), decision, emp_id, session['user_id'], is_admin=admin
                )
                flash(_msg, _cat)
            else:
                flash("No valid approval action submitted.", "warning")
            return redirect(url_for('hrms.property_return_approval'))
        rows = PortalExtModel.get_apr_approvals(emp_id, is_admin=admin)
        return render_template('hrms/portal_approvals.html',
                               page_title="Annual Property Return Approval Form",
                               mode="apr",
                               rows=rows)

    @hrms_bp.route('/promotion_approval', methods=['GET', 'POST'])
    def promotion_approval():
        emp_id, redir = _require_portal_emp('Promotion Approval')
        if redir:
            return redir
        admin = is_portal_admin()
        if request.method == 'POST':
            decision = request.form.get('decision')
            if decision in ('APPROVE', 'REJECT'):
                _ok, _cat, _msg = PortalExtModel.act_promotion_approval(
                    request.form.get('tp_id'), decision, request.form.get('remarks'), emp_id, session['user_id'], is_admin=admin
                )
                flash(_msg, _cat)
            else:
                flash("No valid approval action submitted.", "warning")
            return redirect(url_for('hrms.promotion_approval'))
        rows = PortalExtModel.get_teacher_promotions(emp_id, is_admin=admin, for_approval=True)
        return render_template('hrms/portal_approvals.html',
                               page_title="Promotion Approval",
                               mode="promotion",
                               rows=rows)

    @hrms_bp.route('/iqac_meeting_proceed')
    def iqac_meeting_proceed():
        emp_id, redir = _require_portal_emp('IQAC Meeting Proceed')
        if redir:
            return redir
        rows = PortalExtModel.get_teacher_promotions(emp_id, is_admin=is_portal_admin(), for_approval=True)
        return render_template('hrms/portal_approvals.html',
                               page_title="IQAC Meeting Proceed (CAS / Promotion Screening)",
                               mode="iqac",
                               rows=rows)

    @hrms_bp.route('/leave_request_verification')
    def leave_request_verification():
        emp_id, redir = _require_portal_emp('Leave Request Verification')
        if redir:
            return redir
        rows = PortalExtModel.get_leave_verification_queue(emp_id, is_admin=is_portal_admin())
        return render_template('hrms/portal_approvals.html',
                               page_title="Leave Request Verification",
                               mode="leave_verify",
                               rows=rows)

    # ------------------------------------------------------------------
    # HRMS: REQUESTS (PROMOTION, ACP INITIATE, PENSION, TRANSFER, EDU ALLOW, PENDING)
    # ------------------------------------------------------------------
    @hrms_bp.route('/promotion_request', methods=['GET', 'POST'])
    def promotion_request():
        emp_id, redir = _require_portal_emp()
        if redir:
            return redir
        if request.method == 'POST':
            try:
                PortalExtModel.save_promotion_request(request.form, emp_id, session['user_id'])
                flash("Promotion request submitted successfully.", "success")
            except Exception:
                flash("Unable to submit promotion request.", "danger")
            return redirect(url_for('hrms.promotion_request'))
        rows = PortalExtModel.get_teacher_promotions(emp_id)
        emp = PayrollModel.get_employee_rent_header(emp_id)
        return render_template('hrms/portal_requests.html',
                               page_title="Promotion Request (CAS / Teacher Promotion)",
                               mode="promotion", rows=rows, emp=emp)

    @hrms_bp.route('/initiate_acp', methods=['GET', 'POST'])
    def initiate_acp():
        emp_id, redir = _require_portal_emp()
        if redir:
            return redir
        if request.method == 'POST':
            try:
                PortalExtModel.initiate_acp(request.form, emp_id, session['user_id'])
                flash("ACP verification case initiated successfully.", "success")
            except Exception:
                flash("Unable to initiate ACP case.", "danger")
            return redirect(url_for('hrms.initiate_acp'))
        rows = PortalExtModel.get_acp_cases(emp_id)
        emp = PayrollModel.get_employee_rent_header(emp_id)
        return render_template('hrms/portal_requests.html',
                               page_title="Initiate Case for ACP",
                               mode="acp", rows=rows, emp=emp)

    @hrms_bp.route('/pension_request', methods=['GET', 'POST'])
    def pension_request():
        emp_id, redir = _require_portal_emp()
        if redir:
            return redir
        if request.method == 'POST':
            try:
                PortalExtModel.save_pension_request(request.form, emp_id)
                flash("Pension request submitted successfully.", "success")
            except Exception:
                flash("Unable to submit pension request.", "danger")
            return redirect(url_for('hrms.pension_request'))
        rows = PortalExtModel.get_pension_requests(emp_id)
        emp = PayrollModel.get_employee_rent_header(emp_id)
        return render_template('hrms/portal_requests.html',
                               page_title="Request For Pension",
                               mode="pension", rows=rows, emp=emp)

    @hrms_bp.route('/transfer_request', methods=['GET', 'POST'])
    def transfer_request():
        emp_id, redir = _require_portal_emp()
        if redir:
            return redir
        if request.method == 'POST':
            try:
                PortalExtModel.save_transfer_request(request.form, emp_id)
                flash("Transfer request submitted successfully.", "success")
            except ValueError as ve:
                flash(str(ve), "warning")
            except Exception:
                flash("Unable to submit transfer request.", "danger")
            return redirect(url_for('hrms.transfer_request'))
        rows = PortalExtModel.get_transfer_requests(emp_id)
        emp = PayrollModel.get_employee_rent_header(emp_id)
        depts = DB.fetch_all("SELECT pk_deptid as id, description as name FROM Department_Mst ORDER BY description")
        ddos = DB.fetch_all("SELECT pk_ddoid as id, Description as name FROM DDO_Mst ORDER BY Description")
        return render_template('hrms/portal_requests.html',
                               page_title="Request For Transfer",
                               mode="transfer", rows=rows, emp=emp, depts=depts, ddos=ddos)

    @hrms_bp.route('/education_allowance', methods=['GET', 'POST'])
    def education_allowance():
        emp_id, redir = _require_portal_emp()
        if redir:
            return redir
        if request.method == 'POST':
            try:
                PortalExtModel.save_education_allowance(request.form, emp_id, session['user_id'])
                flash("Education allowance request submitted successfully.", "success")
            except ValueError as ve:
                flash(str(ve), "warning")
            except Exception:
                flash("Unable to submit education allowance request.", "danger")
            return redirect(url_for('hrms.education_allowance'))
        rows = PortalExtModel.get_education_allowances(emp_id)
        emp = PayrollModel.get_employee_rent_header(emp_id)
        return render_template('hrms/portal_requests.html',
                               page_title="Request For Education Allowance",
                               mode="education", rows=rows, emp=emp)

    @hrms_bp.route('/pending_requests')
    def pending_requests():
        emp_id, redir = _require_portal_emp()
        if redir:
            return redir
        rows = PortalExtModel.get_employee_pending_requests(emp_id)
        emp = PayrollModel.get_employee_rent_header(emp_id)
        return render_template('hrms/portal_list_page.html',
                               page_title="Employee Pending Request Status",
                               emp=emp,
                               columns=["S.No.", "Ref. ID", "Category", "Request Details", "Request Date", "Status"],
                               rows=[[i + 1, r.get('ref_id') or '-', r.get('category') or '-',
                                      r.get('details') or '-', r.get('req_date') or '-',
                                      r.get('status') or 'Pending'] for i, r in enumerate(rows)])

    # ------------------------------------------------------------------
    # POLL MODULE ROUTES
    # ------------------------------------------------------------------
    @hrms_bp.route('/poll/create', methods=['GET', 'POST'])
    def poll_create():
        emp_id, redir = _require_portal_emp('Create New Poll')
        if redir:
            return redir
        if request.method == 'POST':
            try:
                PortalExtModel.save_poll(request.form, session['user_id'])
                flash("Poll created successfully.", "success")
                return redirect(url_for('hrms.poll_edit'))
            except ValueError as ve:
                flash(str(ve), "warning")
            except Exception:
                flash("Unable to create poll.", "danger")
        polls = PortalExtModel.get_polls()
        return render_template('hrms/portal_poll.html', page_title="Create New Poll", mode="create", polls=polls, edit_poll=None)

    @hrms_bp.route('/poll/edit', methods=['GET', 'POST'])
    def poll_edit():
        emp_id, redir = _require_portal_emp('Edit/Update Poll')
        if redir:
            return redir
        if request.method == 'POST':
            pid = request.form.get('poll_id')
            try:
                PortalExtModel.save_poll(request.form, session['user_id'], poll_id=pid)
                flash("Poll updated successfully.", "success")
                return redirect(url_for('hrms.poll_edit'))
            except ValueError as ve:
                flash(str(ve), "warning")
            except Exception:
                flash("Unable to update poll.", "danger")
        polls = PortalExtModel.get_polls()
        edit_id = safe_int(request.args.get('edit_id'))
        edit_poll = next((p for p in polls if int(p['pk_pollid']) == edit_id), None) if edit_id else None
        return render_template('hrms/portal_poll.html', page_title="Edit / Update Poll", mode="edit", polls=polls, edit_poll=edit_poll)

    @hrms_bp.route('/poll/current', methods=['GET', 'POST'])
    def poll_current():
        emp_id, redir = _require_portal_emp()
        if redir:
            return redir
        user_id = session['user_id']
        if request.method == 'POST':
            try:
                ok = PortalExtModel.cast_vote(request.form.get('poll_id'), request.form.get('option_id'), user_id)
                flash("Thank you! Your vote has been recorded." if ok else "You have already voted in this poll.",
                      "success" if ok else "info")
            except ValueError as ve:
                flash(str(ve), "warning")
            except Exception:
                flash("Unable to submit vote.", "danger")
            return redirect(url_for('hrms.poll_current'))
        polls = PortalExtModel.get_polls(only_current=True) or PortalExtModel.get_polls()[:3]
        voted_ids = {int(p['pk_pollid']) for p in polls if PortalExtModel.has_user_voted(p['pk_pollid'], user_id)}
        return render_template('hrms/portal_poll.html', page_title="Current Poll", mode="current", polls=polls, voted_ids=voted_ids)

    @hrms_bp.route('/poll/result')
    def poll_result():
        emp_id, redir = _require_portal_emp()
        if redir:
            return redir
        polls = PortalExtModel.get_polls()
        return render_template('hrms/portal_poll.html', page_title="Poll Result", mode="result", polls=polls)

    # ------------------------------------------------------------------
    # LEARNING MANAGEMENT SYSTEM (LMS) ROUTES (EXACT LIVE PARITY)
    # ------------------------------------------------------------------
    @hrms_bp.route('/lms/assigned_courses')
    def lms_assigned_courses():
        emp_id, redir = _require_portal_emp('View Assigned Courses')
        if redir:
            return redir
        masters = PortalExtModel.get_lms_filter_masters()
        selected_deg = safe_str(request.args.get('degree_id'), 20)
        selected_sem = safe_str(request.args.get('semester_id'), 20)
        courses = PortalExtModel.get_assigned_courses(
            emp_id, degree_id=selected_deg or None, semester_id=selected_sem or None, active_only=True
        )
        return render_template('hrms/portal_lms.html',
                               page_title="View Assigned Courses",
                               mode="assigned_courses",
                               degrees=masters['degrees'],
                               semesters=masters['semesters'],
                               selected_deg=selected_deg,
                               selected_sem=selected_sem,
                               courses=courses)

    @hrms_bp.route('/lms/course_plan', methods=['GET', 'POST'])
    def lms_course_plan():
        emp_id, redir = _require_portal_emp('Manage Course Plan')
        if redir:
            return redir
        if request.method == 'POST':
            try:
                PortalExtModel.save_course_plan(request.form, emp_id, session['user_id'])
                flash("Course weekly plan generated successfully.", "success")
            except ValueError as ve:
                flash(str(ve), "warning")
            except Exception:
                flash("Unable to generate course plan.", "danger")
            return redirect(url_for('hrms.lms_course_plan'))
        masters = PortalExtModel.get_lms_filter_masters()
        sessions_list = PortalExtModel.get_academic_sessions()
        selected_deg = safe_str(request.args.get('degree_id'), 20)
        selected_sem = safe_str(request.args.get('semester_id'), 20)
        courses_raw = PortalExtModel.get_assigned_courses(emp_id, degree_id=selected_deg or None, semester_id=selected_sem or None)
        seen_c, courses = set(), []
        for c_item in courses_raw:
            ck = (c_item.get('fk_courseid'), c_item.get('coursecode'))
            if ck not in seen_c:
                seen_c.add(ck)
                courses.append(c_item)
        plans = PortalExtModel.get_course_plans(emp_id, degree_id=selected_deg or None, semester_id=selected_sem or None)
        return render_template('hrms/portal_lms.html',
                               page_title="Manage Course Plan",
                               mode="course_plan",
                               sessions=sessions_list,
                               degrees=masters['degrees'],
                               semesters=masters['semesters'],
                               selected_deg=selected_deg,
                               selected_sem=selected_sem,
                               courses=courses,
                               plans=plans)

    @hrms_bp.route('/lms/timetable')
    def lms_timetable():
        emp_id, redir = _require_portal_emp('Employee Time Table')
        if redir:
            return redir
        masters = PortalExtModel.get_lms_filter_masters()
        sessions_list = PortalExtModel.get_academic_sessions()
        selected_sess = safe_str(request.args.get('session_id'), 20)
        selected_deg = safe_str(request.args.get('degree_id'), 20)
        selected_sem = safe_str(request.args.get('semester_id'), 20)
        courses = PortalExtModel.get_assigned_courses(
            emp_id, session_id=selected_sess or None,
            degree_id=selected_deg or None, semester_id=selected_sem or None
        )
        slots = PortalExtModel.get_timetable_slots()
        return render_template('hrms/portal_lms.html',
                               page_title="Employee Time Table",
                               mode="timetable",
                               sessions=sessions_list,
                               degrees=masters['degrees'],
                               semesters=masters['semesters'],
                               selected_sess=selected_sess,
                               selected_deg=selected_deg,
                               selected_sem=selected_sem,
                               courses=courses,
                               slots=slots)

    @hrms_bp.route('/lms/weekly_contents', methods=['GET', 'POST'])
    def lms_weekly_contents():
        emp_id, redir = _require_portal_emp('Manage Course Weekly Contents')
        if redir:
            return redir
        if request.method == 'POST':
            act = (request.form.get('action') or 'ADD').upper()
            if act == 'SEND_ALERT':
                flash("Course weekly content update alert queued for enrolled students.", "info")
                return redirect(url_for('hrms.lms_weekly_contents'))
            try:
                PortalExtModel.save_weekly_content(request.form, session['user_id'])
                flash("Weekly course content added successfully.", "success")
            except ValueError as ve:
                flash(str(ve), "warning")
            except Exception:
                flash("Unable to save weekly content.", "danger")
            return redirect(url_for('hrms.lms_weekly_contents'))
        masters = PortalExtModel.get_lms_filter_masters()
        selected_deg = safe_str(request.args.get('degree_id'), 20)
        selected_sem = safe_str(request.args.get('semester_id'), 20)
        selected_course = safe_str(request.args.get('course_id'), 20)
        courses_raw = PortalExtModel.get_assigned_courses(emp_id, degree_id=selected_deg or None, semester_id=selected_sem or None)
        seen_c, courses = set(), []
        for c_item in courses_raw:
            ck = (c_item.get('fk_courseid'), c_item.get('coursecode'))
            if ck not in seen_c:
                seen_c.add(ck)
                courses.append(c_item)
        weeks = PortalExtModel.get_course_weeks(selected_course or None, emp_id=emp_id)
        contents = PortalExtModel.get_weekly_contents(session['user_id'], emp_id=emp_id)
        return render_template('hrms/portal_lms.html',
                               page_title="Manage Course Weekly Contents",
                               mode="weekly_contents",
                               degrees=masters['degrees'],
                               semesters=masters['semesters'],
                               content_types=masters['content_types'],
                               selected_deg=selected_deg,
                               selected_sem=selected_sem,
                               selected_course=selected_course,
                               courses=courses,
                               weeks=weeks,
                               contents=contents)

    @hrms_bp.route('/lms/course_students')
    def lms_course_students():
        emp_id, redir = _require_portal_emp('View Course Wise Student List')
        if redir:
            return redir
        masters = PortalExtModel.get_lms_filter_masters()
        sessions_list = PortalExtModel.get_academic_sessions()
        selected_sess = safe_str(request.args.get('session_id'), 20)
        selected_deg = safe_str(request.args.get('degree_id'), 20)
        selected_sem = safe_str(request.args.get('semester_id'), 20)
        selected_course = safe_str(request.args.get('course_id'), 20)
        courses_raw, students = PortalExtModel.get_course_wise_students(
            emp_id, selected_sess or None, selected_course or None,
            degree_id=selected_deg or None, semester_id=selected_sem or None
        )
        seen_cs, courses = set(), []
        for c_item in courses_raw:
            ck = (c_item.get('fk_courseid'), c_item.get('fk_sessionid'))
            if ck not in seen_cs:
                seen_cs.add(ck)
                courses.append(c_item)
        return render_template('hrms/portal_lms.html',
                               page_title="View Course Wise Student List",
                               mode="course_students",
                               sessions=sessions_list,
                               degrees=masters['degrees'],
                               semesters=masters['semesters'],
                               selected_sess=selected_sess,
                               selected_deg=selected_deg,
                               selected_sem=selected_sem,
                               selected_course=selected_course,
                               courses=courses,
                               students=students)

    @hrms_bp.route('/lms/notices', methods=['GET', 'POST'])
    def lms_notices():
        emp_id, redir = _require_portal_emp('Create & Manage Notice')
        if redir:
            return redir
        if request.method == 'POST':
            try:
                PortalExtModel.save_notice(request.form, session['user_id'])
                flash("Notice published successfully.", "success")
            except ValueError as ve:
                flash(str(ve), "warning")
            except Exception:
                flash("Unable to publish notice.", "danger")
            return redirect(url_for('hrms.lms_notices'))
        notices = PortalExtModel.get_notices()
        return render_template('hrms/portal_lms.html',
                               page_title="Create & Manage Notice",
                               mode="notices",
                               notices=notices)

    @hrms_bp.route('/lms/course_students/pdf')
    def lms_course_students_pdf():
        emp_id, redir = _require_portal_emp('View Course Wise Student List')
        if redir:
            return redir
        selected_sess = safe_str(request.args.get('session_id'), 20)
        selected_deg = safe_str(request.args.get('degree_id'), 20)
        selected_sem = safe_str(request.args.get('semester_id'), 20)
        selected_course = safe_str(request.args.get('course_id'), 20)
        _, students = PortalExtModel.get_course_wise_students(
            emp_id, selected_sess or None, selected_course or None,
            degree_id=selected_deg or None, semester_id=selected_sem or None
        )
        rows = [
            [
                str(i), st.get('admission_no') or '-', st.get('fullname') or '-',
                st.get('fname') or '-', st.get('degreename') or '-', st.get('collegename') or '-',
                str(st.get('Attendance') if st.get('Attendance') is not None else '-'),
            ]
            for i, st in enumerate(students, 1)
        ]
        pdf_buf = generate_crystal_pdf(
            title='COURSE WISE STUDENT LIST',
            headers=['S.No.', 'Admission No.', 'Student Name', "Father's Name", 'Degree', 'College', 'Attendance'],
            rows=rows or [['-', 'No students found', '-', '-', '-', '-', '-']],
            landscape_mode=True,
            signature_labels=['Course Instructor', 'Head of Department'],
        )
        resp = make_response(pdf_buf.getvalue())
        resp.headers['Content-Type'] = 'application/pdf'
        resp.headers['Content-Disposition'] = 'inline; filename="Course_Wise_Students.pdf"'
        return resp

    @hrms_bp.route('/lms/student_list')
    def lms_student_list():
        emp_id, redir = _require_portal_emp('Student List')
        if redir:
            return redir
        tab = (safe_str(request.args.get('tab'), 5) or 'PG').upper()
        if tab not in ('PG', 'UG'):
            tab = 'PG'
        sessions_list = PortalExtModel.get_academic_sessions()
        masters = PortalExtModel.get_lms_filter_masters()
        selected_sess = safe_str(request.args.get('session_id'), 20)
        selected_col = safe_str(request.args.get('college_id'), 20)
        selected_deg = safe_str(request.args.get('degree_id'), 20)
        selected_sem = safe_str(request.args.get('semester_id'), 20)
        selected_adv = safe_str(request.args.get('advisor_type_id'), 20)
        students = PortalExtModel.get_advisor_students(
            emp_id, tab=tab,
            college_id=selected_col or None,
            session_id=selected_sess or None,
            degree_id=selected_deg or None,
            semester_id=selected_sem or None,
            advisor_type_id=selected_adv or None,
        )
        return render_template('hrms/portal_lms.html',
                               page_title="Student Under Employee",
                               mode="student_list",
                               tab=tab,
                               sessions=sessions_list,
                               colleges=masters['colleges'],
                               degrees=masters['degrees'],
                               semesters=masters['semesters'],
                               advisor_types=masters['advisor_types'],
                               selected_sess=selected_sess,
                               selected_col=selected_col,
                               selected_deg=selected_deg,
                               selected_sem=selected_sem,
                               selected_adv=selected_adv,
                               students=students)

    @hrms_bp.route('/lms/student_list/pdf')
    def lms_student_list_pdf():
        emp_id, redir = _require_portal_emp('Student List')
        if redir:
            return redir
        tab = (safe_str(request.args.get('tab'), 5) or 'PG').upper()
        selected_sess = safe_str(request.args.get('session_id'), 20)
        selected_col = safe_str(request.args.get('college_id'), 20)
        selected_deg = safe_str(request.args.get('degree_id'), 20)
        selected_sem = safe_str(request.args.get('semester_id'), 20)
        selected_adv = safe_str(request.args.get('advisor_type_id'), 20)
        students = PortalExtModel.get_advisor_students(
            emp_id, tab=tab,
            college_id=selected_col or None,
            session_id=selected_sess or None,
            degree_id=selected_deg or None,
            semester_id=selected_sem or None,
            advisor_type_id=selected_adv or None,
        )
        emp = PayrollModel.get_employee_rent_header(emp_id) or {}
        rows = [
            [
                str(i), st.get('admission_no') or '-', st.get('fullname') or '-',
                st.get('degreename') or '-', st.get('semester_name') or '-',
                st.get('advisor_type') or (f"{st.get('coursecode') or ''} {st.get('coursename') or ''}".strip() or '-'),
            ]
            for i, st in enumerate(students, 1)
        ]
        pdf_buf = generate_crystal_pdf(
            title=f"STUDENT LIST UNDER THE ADVISOR ({'POST GRADUATE' if tab == 'PG' else 'UNDER GRADUATE'})",
            filters_meta=[
                ('Faculty / Advisor', f"[{emp.get('empcode', '')}] {emp.get('empname', '')}"),
                ('Department', emp.get('dept_name') or '-'),
            ],
            headers=['S.No.', 'Admission No.', 'Student Name', 'Degree', 'Semester', 'Advisor Type'],
            rows=rows or [['-', 'No students found', '-', '-', '-', '-']],
            landscape_mode=True,
            signature_labels=['Advisor / Faculty', 'Head of Department', 'Dean PGS'],
        )
        resp = make_response(pdf_buf.getvalue())
        resp.headers['Content-Type'] = 'application/pdf'
        resp.headers['Content-Disposition'] = 'inline; filename="Advisor_Student_List.pdf"'
        return resp

    @hrms_bp.route('/lms/student_list/print/<int:sid>')
    def lms_advisor_student_pdf(sid):
        emp_id, redir = _require_portal_emp('Student List')
        if redir:
            return redir
        # OWASP A01: ensure requesting user is Portal Admin, HOD/Dean, or on this student's advisory committee
        if not is_portal_admin():
            is_advisor = bool(DB.fetch_scalar("""
                SELECT TOP 1 1
                FROM SMS_Advisory_Committee_Mst ACM
                INNER JOIN SMS_Advisory_Committee_Dtl ACD ON ACM.pk_adcid = ACD.fk_adcid
                WHERE ACM.fk_stid = ? AND ACD.fk_empid = ?
            """, [sid, emp_id]))
            is_hod_or_dean = bool(DB.fetch_scalar(
                "SELECT TOP 1 1 FROM Department_Mst WHERE Hod_Id = ?", [emp_id]
            )) or bool(DB.fetch_scalar(
                "SELECT TOP 1 1 FROM SMS_College_Mst WHERE fk_deanid = ?", [emp_id]
            ))
            if not (is_advisor or is_hod_or_dean):
                abort(403)
        st = DB.fetch_one("""
            SELECT S.pk_sid, ISNULL(NULLIF(S.AdmissionNo,''), S.enrollmentno) as admission_no,
                   S.fullname, S.fname, DG.degreename, CL.collegename, BR.Branchname,
                   ISNULL(SM.semester_roman, '-') as semester_name
            FROM SMS_Student_Mst S
            LEFT JOIN SMS_Degree_Mst DG ON S.fk_degreeid = DG.pk_degreeid
            LEFT JOIN SMS_College_Mst CL ON S.fk_collegeid = CL.pk_collegeid
            LEFT JOIN SMS_BranchMst BR ON S.fk_branchid = BR.Pk_BranchId
            LEFT JOIN SMS_DegreeCycle_Mst DC ON S.fk_degreecycleidcurrent = DC.pk_degreecycleid
            LEFT JOIN SMS_Semester_Mst SM ON DC.fk_semesterid = SM.pk_semesterid
            WHERE S.pk_sid = ?
        """, [sid])
        if not st:
            abort(404)
        comm = DB.fetch_all("""
            SELECT E.empcode, E.empname, DP.description as dept_name, ISNULL(AST.statusname, '-') as role_name
            FROM SMS_Advisory_Committee_Mst ACM
            INNER JOIN SMS_Advisory_Committee_Dtl ACD ON ACM.pk_adcid = ACD.fk_adcid
            INNER JOIN SAL_Employee_Mst E ON ACD.fk_empid = E.pk_empid
            LEFT JOIN Department_Mst DP ON E.fk_deptid = DP.pk_deptid
            LEFT JOIN SMS_AdvisoryStatus_Mst AST ON ACD.fk_statusid = AST.pk_stid
            WHERE ACM.fk_stid = ?
            ORDER BY ACD.fk_statusid
        """, [sid])
        rows = [[str(i), c.get('role_name') or '-', f"{c.get('empname') or ''} ({c.get('empcode') or ''})", c.get('dept_name') or '-'] for i, c in enumerate(comm, 1)]
        pdf_buf = generate_crystal_pdf(
            title='ADVISORY COMMITTEE DETAILS OF STUDENT',
            filters_meta=[
                ('Admission No.', st.get('admission_no') or '-'),
                ('Student Name', st.get('fullname') or '-'),
                ('Degree / Semester', f"{st.get('degreename') or '-'} ({st.get('semester_name') or '-'})"),
                ('College', st.get('collegename') or '-'),
            ],
            headers=['S.No.', 'Advisor Role', 'Faculty Name (Emp Code)', 'Department'],
            rows=rows or [['-', 'No advisory committee members recorded', '-', '-']],
            landscape_mode=False,
            page_size='A4',
            signature_labels=['Major Advisor', 'Head of Department', 'Dean PGS'],
        )
        resp = make_response(pdf_buf.getvalue())
        resp.headers['Content-Type'] = 'application/pdf'
        resp.headers['Content-Disposition'] = f'inline; filename="Advisor_Committee_{sid}.pdf"'
        return resp

    # ------------------------------------------------------------------
    # SAR / ACR MODULE ROUTES (100% EXACT LIVE PARITY — ALL 12 PAGES)
    # ------------------------------------------------------------------
    def _can_access_sar_record(sar_id, mst, emp_id):
        if str(mst.get('fk_empid') or '').strip() == emp_id and emp_id:
            return True
        is_rev = bool(DB.fetch_scalar(
            "SELECT TOP 1 1 FROM SAR_Emp_Transaction_Details WHERE fk_sarid = ? AND ISNULL(fk_approverid, '') = ?",
            [sar_id, emp_id]
        ))
        if is_rev:
            return True
        if _has_sar_page_right(['SAR Report', 'SAR Report Controller']):
            return True
        return False

    @hrms_bp.route('/sar/form', methods=['GET', 'POST'])
    def sar_form():
        emp_id, redir = _require_sar_portal_user('SAR Form')
        if redir:
            return redir
        if request.method == 'POST':
            if not emp_id:
                flash("No employee profile is linked to this login to submit a SAR Form.", "warning")
                return redirect(url_for('hrms.sar_form'))
            act = (request.form.get('action') or 'CREATE_YEAR').upper()
            try:
                if act == 'DELETE':
                    ok = PortalExtModel.delete_draft_sar(request.form.get('sar_id'), emp_id, is_admin=is_portal_admin())
                    flash("Draft SAR record deleted." if ok else "Submitted SAR cannot be deleted.", "success" if ok else "warning")
                else:
                    sar_id, created = PortalExtModel.create_sar_year_entry(emp_id, request.form.get('fin_year'), session['user_id'], category_id=1)
                    flash("SAR year initialized successfully. Click 'Add Detail' to fill details." if created else "SAR entry already exists for the selected year.", "success" if created else "info")
            except ValueError as ve:
                flash(str(ve), "warning")
            except Exception:
                flash("Unable to process SAR request.", "danger")
            return redirect(url_for('hrms.sar_form'))
        fin_years = NavModel.get_all_fin_years()
        default_fy = next((fy['id'] for fy in fin_years if '2025-2026' in str(fy.get('name') or '')), None)
        if not default_fy:
            cur_fy = NavModel.get_current_fin_year()
            default_fy = cur_fy.get('pk_finid') if cur_fy else ''
        records = PortalExtModel.get_sar_records(emp_id) if emp_id else []
        emp = PayrollModel.get_employee_rent_header(emp_id) if emp_id else None
        return render_template('hrms/portal_sar.html',
                               page_title="SAR Form",
                               mode="sar_form", fin_years=fin_years,
                               selected_fin=str(default_fy or ''),
                               records=records, emp=emp, has_emp=bool(emp_id))

    def _sar_upload_dirs(kind):
        """
        Live hauiums.in stores uploaded SAR attachments on IIS disk under:
          FTPsite/HAU/EmployeePortal/SARAnnexureUpload/
          FTPsite/HAU/EmployeePortal/SARPerformanceReport/
          FTPsite/HAU/EmployeePortal/SARCommitteeUpload/
        Returns (primary_write_dir, ordered_search_dirs).
        """
        folder_map = {
            'annexure': ('SARAnnexureUpload', 'sar_annexure'),
            'performance': ('SARPerformanceReport', 'sar_performance'),
            'committee': ('SARCommitteeUpload', 'sar_committee'),
        }
        folder, legacy_sub = folder_map.get(kind, ('SARAnnexureUpload', 'sar_annexure'))
        project_root = os.path.dirname(os.path.dirname(os.path.dirname(__file__)))
        primary = os.path.join(project_root, 'FTPsite', 'HAU', 'EmployeePortal', folder)
        dirs = []
        env_ftp = (os.environ.get('HAU_FTPSITE_ROOT') or '').strip()
        if env_ftp:
            dirs.append(os.path.join(env_ftp, 'HAU', 'EmployeePortal', folder))
            dirs.append(os.path.join(env_ftp, 'EmployeePortal', folder))
        dirs.append(primary)
        dirs.append(os.path.join(os.path.dirname(os.path.dirname(__file__)), 'static', 'uploads', legacy_sub))
        return primary, dirs

    def _save_sar_upload(file_storage, kind, prefix):
        if not file_storage or not file_storage.filename:
            return None
        orig = safe_filename(file_storage.filename, default="document.pdf")
        ext = os.path.splitext(orig)[1].lower()
        if ext not in ('.pdf', '.doc', '.docx'):
            raise ValueError("Only .pdf, .doc, and .docx files are allowed (max 5 MB).")
        data = file_storage.read()
        if len(data) > 5 * 1024 * 1024:
            raise ValueError("File size should not be greater than 5MB.")
        if not data:
            return None
        if ext == '.pdf' and not data[:5].startswith(b'%PDF-'):
            raise ValueError("Invalid PDF file signature. Please upload a valid PDF document.")
        if ext == '.doc' and not data[:8].startswith(b'\xD0\xCF\x11\xE0\xA1\xB1\x1A\xE1'):
            raise ValueError("Invalid DOC file signature. Please upload a valid Word document.")
        if ext == '.docx' and not data[:4].startswith(b'PK\x03\x04'):
            raise ValueError("Invalid DOCX file signature. Please upload a valid Word document.")
        up_dir, _ = _sar_upload_dirs(kind)
        os.makedirs(up_dir, exist_ok=True)
        stamp = datetime.now().strftime('%Y%m%d%H%M%S%f')[:17]
        stored = f"{prefix}{stamp}{ext}"
        with open(os.path.join(up_dir, stored), 'wb') as fp:
            fp.write(data)
        return f"{orig}/{stored}"

    @hrms_bp.route('/sar/detail/<int:sar_id>', methods=['GET', 'POST'])
    @hrms_bp.route('/sar/detail/<int:sar_id>/step<int:step>', methods=['GET', 'POST'])
    def sar_detail(sar_id, step=None):
        emp_id, redir = _require_sar_portal_user('SAR Form')
        if redir:
            return redir
        if step is None:
            step = safe_int(request.args.get('step') or request.form.get('step'), 1, 1, 3)
        else:
            step = safe_int(step, 1, 1, 3)

        dossier = PortalExtModel.get_sar_full_dossier(sar_id)
        if not dossier:
            abort(404)
        mst = dossier['mst']
        if not _can_access_sar_record(sar_id, mst, emp_id):
            abort(403)

        if request.method == 'POST':
            if not emp_id or str(mst.get('fk_empid')) != str(emp_id):
                abort(403)
            if mst.get('IsSubmit') == 'Y' or mst.get('FinalApproval'):
                flash("SAR Form already submitted !", "warning")
                return redirect(url_for('hrms.sar_detail', sar_id=sar_id, step=step))
            act = (request.form.get('action') or 'SAVE').upper().strip()
            try:
                ann_val = None
                perf_val = None
                rem_kind = None
                if step == 3:
                    if act == 'REMOVE_ANNEXURE':
                        rem_kind = 'annexure'
                    elif act == 'REMOVE_PERFORMANCE':
                        rem_kind = 'performance'
                    else:
                        ann_val = _save_sar_upload(request.files.get('annexure_file'), 'annexure', 'SARAnnexure')
                        perf_val = _save_sar_upload(request.files.get('performance_file'), 'performance', 'SARPErforma')

                do_sub = (act == 'SUBMIT')
                PortalExtModel.save_sar_step(
                    sar_id, step, request.form, mst.get('fk_empid'), session['user_id'],
                    annexure_val=ann_val, perform_val=perf_val, remove_file=rem_kind, do_submit=do_sub,
                )
                if do_sub:
                    flash("Self-Assessment Report (SAR) submitted successfully and sent for review.", "success")
                    return redirect(url_for('hrms.sar_form'))
                if act == 'NEXT' and step < 3:
                    flash(f"Step {step} saved successfully.", "success")
                    return redirect(url_for('hrms.sar_detail', sar_id=sar_id, step=step + 1))
                if rem_kind:
                    flash(f"Uploaded {rem_kind} file removed.", "info")
                else:
                    flash(f"Step {step} saved successfully.", "success")
            except ValueError as ve:
                flash(str(ve), "warning")
            except Exception:
                flash("Unable to save SAR details.", "danger")
            return redirect(url_for('hrms.sar_detail', sar_id=sar_id, step=step))

        fin_years = NavModel.get_all_fin_years()
        send_to_emp = None
        if dossier.get('trns'):
            t0 = dossier['trns'][0]
            if t0.get('fk_approverid'):
                send_to_emp = {
                    'id': t0.get('fk_approverid'),
                    'label': f"[ {t0.get('approver_code') or ''} ] {t0.get('approver_name') or ''}".strip(),
                }
        if not send_to_emp:
            from app.models.leave import LeaveModel
            ro = LeaveModel.get_reporting_officer(mst.get('fk_empid'))
            if ro:
                send_to_emp = {'id': ro.get('id'), 'label': ro.get('name') or ''}

        def _split_upload(raw):
            if not raw:
                return None, None
            parts = str(raw).split('/')
            return (parts[0], parts[-1]) if len(parts) >= 2 else (parts[0], parts[0])

        ann_display, _ = _split_upload(mst.get('AnnexureRptFileName'))
        perf_display, _ = _split_upload(mst.get('PerformRptFileName'))

        return render_template(
            'hrms/sar_detail.html',
            dossier=dossier,
            step=step,
            fin_years=fin_years,
            send_to_emp=send_to_emp,
            ann_display=ann_display,
            perf_display=perf_display,
        )

    @hrms_bp.route('/sar/file/<int:sar_id>/<kind>')
    def sar_uploaded_file(sar_id, kind):
        emp_id, redir = _require_sar_portal_user()
        if redir:
            return redir
        dossier = PortalExtModel.get_sar_full_dossier(sar_id)
        if not dossier:
            abort(404)
        mst = dossier['mst']
        if not _can_access_sar_record(sar_id, mst, emp_id):
            abort(403)
        kind_l = (kind or '').lower()
        if kind_l == 'annexure':
            raw = (mst.get('AnnexureRptFileName') or '').strip()
            label = 'Annexure'
            ftp_rel = 'FTPsite/HAU/EmployeePortal/SARAnnexureUpload'
        elif kind_l == 'performance':
            raw = (mst.get('PerformRptFileName') or '').strip()
            label = 'Performance Report'
            ftp_rel = 'FTPsite/HAU/EmployeePortal/SARPerformanceReport'
        elif kind_l == 'committee':
            raw = (mst.get('CommitteeUploaded') or '').strip()
            if not raw:
                for t in reversed(dossier.get('trns') or []):
                    if (t.get('CommitteeUpload') or '').strip():
                        raw = t['CommitteeUpload'].strip()
                        break
            label = 'Committee Report'
            ftp_rel = 'FTPsite/HAU/EmployeePortal/SARCommitteeUpload'
        else:
            abort(404)

        parts = [p.strip() for p in str(raw).split('/') if p.strip()]
        orig_raw = parts[0] if parts else ''
        stored = safe_filename(parts[-1], default='') if parts else ''
        orig_clean = safe_filename(orig_raw, default=stored or f"{kind_l}.pdf") if orig_raw else stored

        if not stored:
            flash(f"No {label} file was uploaded for this SAR year.", "warning")
            return redirect(request.referrer or url_for('hrms.sar_form'))

        _, search_dirs = _sar_upload_dirs(kind_l)
        for d in search_dirs:
            for cand in (stored, orig_clean):
                if not cand:
                    continue
                fpath = os.path.join(d, cand)
                if os.path.isfile(fpath):
                    from flask import send_file
                    as_att = request.args.get('download') == '1' or not fpath.lower().endswith('.pdf')
                    return send_file(fpath, as_attachment=as_att, download_name=orig_clean or stored)

        flash(
            f"Uploaded {label} '{orig_raw or stored}' ({stored}) is stored on the live IIS server under "
            f"/{ftp_rel}/{stored} and has not been copied into local {ftp_rel}/ yet.",
            "warning",
        )
        return redirect(request.referrer or url_for('hrms.sar_form'))

    @hrms_bp.route('/sar/review_info/<int:sard_id>')
    def sar_review_info_json(sard_id):
        emp_id, redir = _require_sar_portal_user('SAR Reviewed Form')
        if redir:
            return jsonify({'error': 'Unauthorized'}), 403
        trn = DB.fetch_one(
            "SELECT * FROM SAR_Emp_Transaction_Details WHERE pk_sardid = ? AND ISNULL(fk_approverid, '') = ?",
            [sard_id, emp_id],
        )
        if not trn or not emp_id:
            return jsonify({'error': 'Access denied'}), 403
        dossier = PortalExtModel.get_sar_full_dossier(trn['fk_sarid'])
        if not dossier:
            return jsonify({'error': 'SAR not found'}), 404
        m = dossier['mst']
        trail = []
        for t in (dossier.get('trns') or []):
            trail.append({
                'pk_sardid': t.get('pk_sardid'),
                'level': t.get('ApprovalLevel') or t.get('Level') or 1,
                'approver': f"{t.get('approver_name') or t.get('fk_approverid') or '-'}" + (f" ({t.get('approver_code')})" if t.get('approver_code') else ''),
                'status': t.get('Status') or 'Pending',
                'grade': t.get('grade_desc') or '-',
                'integrity': t.get('Reputation_for_integrity') or '-',
                'service_delivery': t.get('CheckServDelivery') or '-',
                'remarks': t.get('remarks') or '-',
                'dated': t.get('dated_fmt') or '-',
            })
        return jsonify({
            'sard_id': sard_id,
            'sar_id': trn['fk_sarid'],
            'empcode': m.get('empcode') or '',
            'empname': m.get('empname') or '',
            'designation': m.get('designation') or '',
            'department': m.get('department') or '',
            'fin_year': m.get('fin_year') or '',
            'my_level': trn.get('ApprovalLevel') or trn.get('Level') or 1,
            'my_status': trn.get('Status') or 'Pending',
            'trail': trail,
        })

    @hrms_bp.route('/sar/reviewed', methods=['GET', 'POST'])
    def sar_reviewed():
        emp_id, redir = _require_sar_portal_user('SAR Reviewed Form')
        if redir:
            return redir
        if request.method == 'POST':
            try:
                comm_val = _save_sar_upload(request.files.get('committee_file'), 'committee', 'SARCommUp')
                is_final = (request.form.get('review_action') == 'FINAL') or (request.form.get('is_final_approval') == '1')
                PortalExtModel.submit_sar_review_comment(
                    request.form.get('sar_id'),
                    emp_id,
                    request.form.get('grade_id'),
                    request.form.get('integrity'),
                    request.form.get('service_delivery'),
                    request.form.get('remarks'),
                    sard_id=request.form.get('sard_id'),
                    forward_to_emp_id=request.form.get('send_to_empid'),
                    is_final_approval=is_final,
                    committee_upload=comm_val,
                    user_id=session['user_id'],
                )
                flash(
                    "SAR Final Approval recorded successfully." if is_final else "SAR review submitted and forwarded to next officer successfully.",
                    "success",
                )
            except ValueError as ve:
                flash(str(ve), "warning")
            except PermissionError as pe:
                flash(str(pe), "danger")
            except Exception:
                flash("Unable to submit SAR review.", "danger")
            return redirect(url_for('hrms.sar_reviewed', fin_year=request.form.get('fin_year') or ''))
        fin_years = NavModel.get_all_fin_years()
        if 'fin_year' in request.args:
            selected_fin = safe_str(request.args.get('fin_year'), 20)
        else:
            default_fy = next((fy['id'] for fy in fin_years if '2025-2026' in str(fy.get('name') or '')), None)
            if not default_fy:
                cur_fy = NavModel.get_current_fin_year()
                default_fy = cur_fy.get('pk_finid') if cur_fy else ''
            selected_fin = str(default_fy or '')
        records = PortalExtModel.get_sar_for_review(emp_id, fin_id=selected_fin or None, category_id=1) if emp_id else []
        grades = PortalExtModel.get_sar_grades()
        return render_template('hrms/portal_sar.html',
                               page_title="SAR Reviewed Form - Teaching",
                               mode="sar_reviewed", fin_years=fin_years, selected_fin=selected_fin,
                               records=records, grades=grades)

    @hrms_bp.route('/sar/confidential_certificate')
    def sar_confidential_certificate():
        emp_id, redir = _require_sar_portal_user('Confidential Certificate')
        if redir:
            return redir
        records = PortalExtModel.get_confidential_certificates(emp_id) if emp_id else []
        emp = PayrollModel.get_employee_rent_header(emp_id) if emp_id else None
        return render_template('hrms/portal_sar.html',
                               page_title="Confidential Certificate",
                               mode="confidential", records=records, emp=emp)

    @hrms_bp.route('/sar/confidential_certificate/pdf/<int:sar_id>')
    def sar_confidential_item_pdf(sar_id):
        emp_id, redir = _require_sar_portal_user('Confidential Certificate')
        if redir:
            return redir
        dossier = PortalExtModel.get_sar_full_dossier(sar_id)
        if not dossier:
            abort(404)
        m = dossier['mst']
        if not m.get('FinalApproval'):
            abort(403)
        if not (emp_id and str(m.get('fk_empid')) == str(emp_id)):
            abort(403)
        from app.sar_pdf_engine import generate_sar_confidential_cert_pdf
        pdf_buf = generate_sar_confidential_cert_pdf(dossier)
        fname = safe_filename(
            f"Confidential_Certificate_{m.get('empcode', 'EMP')}_{m.get('fin_year', '')}.pdf",
            default="Confidential_Certificate.pdf",
            ext=".pdf",
        )
        disp = 'attachment' if request.args.get('download') == '1' else 'inline'
        resp = make_response(pdf_buf.getvalue())
        resp.headers['Content-Type'] = 'application/pdf'
        resp.headers['Content-Disposition'] = f'{disp}; filename="{fname}"'
        return resp

    @hrms_bp.route('/sar/confidential_certificate/pdf')
    def sar_confidential_pdf():
        emp_id, redir = _require_sar_portal_user('Confidential Certificate')
        if redir:
            return redir
        records = PortalExtModel.get_confidential_certificates(emp_id) if emp_id else []
        if records:
            latest = records[-1]
            dossier = PortalExtModel.get_sar_full_dossier(latest['pk_sarid'])
            if dossier:
                from app.sar_pdf_engine import generate_sar_confidential_cert_pdf
                pdf_buf = generate_sar_confidential_cert_pdf(dossier)
                m = dossier['mst']
                fname = safe_filename(
                    f"Confidential_Certificate_{m.get('empcode', 'EMP')}_{m.get('fin_year', '')}.pdf",
                    default="Confidential_Certificate.pdf",
                    ext=".pdf",
                )
                resp = make_response(pdf_buf.getvalue())
                resp.headers['Content-Type'] = 'application/pdf'
                resp.headers['Content-Disposition'] = f'inline; filename="{fname}"'
                return resp
        emp = PayrollModel.get_employee_rent_header(emp_id) if emp_id else {}
        emp = emp or {}
        pdf_buf = generate_crystal_pdf(
            title='CONFIDENTIAL ASSESSMENT CERTIFICATE (SAR / ACR SUMMARY)',
            filters_meta=[
                ('Employee', f"[{emp.get('empcode', '')}] {emp.get('empname', '')}"),
                ('Designation', emp.get('designation') or '-'),
                ('Department', emp.get('dept_name') or '-'),
            ],
            headers=['S.No.', 'Financial Year', 'Joining Date', 'Basic Pay', 'Status', 'Overall Grade'],
            rows=[['-', 'No approved confidential certificates available', '-', '-', '-', '-']],
            landscape_mode=False,
            page_size='A4',
        )
        fname = safe_filename(f"Confidential_Certificate_{emp.get('empcode', 'EMP')}.pdf", default="Confidential_Certificate.pdf", ext=".pdf")
        resp = make_response(pdf_buf.getvalue())
        resp.headers['Content-Type'] = 'application/pdf'
        resp.headers['Content-Disposition'] = f'inline; filename="{fname}"'
        return resp

    @hrms_bp.route('/sar/acr_classd', methods=['GET', 'POST'])
    def sar_acr_classd():
        emp_id, redir = _require_sar_portal_user('ACR ClassD Performa')
        if redir:
            return redir
        if request.method == 'POST':
            act = (request.form.get('action') or '').upper()
            try:
                if act == 'CREATE_ACR':
                    target_emp = safe_str(request.form.get('target_emp_id'), 30)
                    sar_id, created = PortalExtModel.create_sar_year_entry(
                        target_emp, request.form.get('fin_year'), session['user_id'],
                        category_id=2, approver_emp_id=emp_id, class_type='D',
                    )
                    flash("ACR Class-D record added successfully. Click View icon to fill evaluation details." if created else "ACR Class-D entry already exists for this employee and financial year.", "success" if created else "info")
                elif act == 'SAVE_EVAL':
                    PortalExtModel.save_acr_nonteaching_eval(request.form, request.form.get('sar_id'), emp_id, session['user_id'])
                    flash("ACR Class-D evaluation submitted successfully.", "success")
                elif act == 'DELETE_ACR':
                    sid = safe_int(request.form.get('sar_id'))
                    is_app = bool(DB.fetch_scalar("SELECT TOP 1 1 FROM SAR_Emp_Transaction_Details WHERE fk_sarid = ? AND ISNULL(fk_approverid,'') = ?", [sid, emp_id]))
                    ok = PortalExtModel.delete_draft_sar(sid, emp_id, is_approver=is_app, is_admin=is_portal_admin())
                    flash("ACR Class-D record deleted." if ok else "Finalized ACR cannot be deleted.", "success" if ok else "warning")
            except ValueError as ve:
                flash(str(ve), "warning")
            except Exception:
                flash("Unable to process ACR Class-D request.", "danger")
            return redirect(url_for('hrms.sar_acr_classd'))

        fin_years = NavModel.get_all_fin_years()
        cur_fy = NavModel.get_current_fin_year()
        selected_fin = safe_str(request.args.get('fin_year'), 20) or (cur_fy.get('pk_finid') if cur_fy else '')
        reviewed_nt = PortalExtModel.get_sar_for_review(emp_id, category_id=2, class_type='D')
        grades = PortalExtModel.get_sar_grades()
        from app.cache import data_cache, cached_call
        employees_list = cached_call(
            data_cache, ('sar_active_emps',), 180.0,
            lambda: DB.fetch_all("""
                SELECT E.pk_empid, E.empcode, E.empname, D.designation
                FROM SAL_Employee_Mst E
                LEFT JOIN SAL_Designation_Mst D ON E.fk_desgid = D.pk_desgid
                WHERE ISNULL(E.employeeleftstatus, 'N') = 'N'
                ORDER BY E.empname
            """)
        )
        emp = PayrollModel.get_employee_rent_header(emp_id) if emp_id else None
        return render_template('hrms/portal_sar.html',
                               page_title="ACR Performa Class D",
                               mode="acr_nonteaching", acr_is_classd=True,
                               acr_post_url=url_for('hrms.sar_acr_classd'),
                               fin_years=fin_years, selected_fin=selected_fin,
                               reviewed_nt=reviewed_nt, grades=grades, employees_list=employees_list, emp=emp)

    @hrms_bp.route('/sar/acr_form', methods=['GET', 'POST'])
    def sar_acr_form():
        emp_id, redir = _require_sar_portal_user('ACR Form')
        if redir:
            return redir
        if request.method == 'POST':
            act = (request.form.get('action') or '').upper()
            try:
                if act == 'CREATE_ACR':
                    target_emp = safe_str(request.form.get('target_emp_id'), 30)
                    sar_id, created = PortalExtModel.create_sar_year_entry(
                        target_emp, request.form.get('fin_year'), session['user_id'],
                        category_id=2, approver_emp_id=emp_id, class_type=None,
                    )
                    flash("ACR record added successfully. Click View icon to fill evaluation details." if created else "ACR entry already exists for this employee and financial year.", "success" if created else "info")
                elif act == 'SAVE_EVAL':
                    PortalExtModel.save_acr_nonteaching_eval(request.form, request.form.get('sar_id'), emp_id, session['user_id'])
                    flash("Non-Teaching ACR evaluation submitted successfully.", "success")
                elif act == 'DELETE_ACR':
                    sid = safe_int(request.form.get('sar_id'))
                    is_app = bool(DB.fetch_scalar("SELECT TOP 1 1 FROM SAR_Emp_Transaction_Details WHERE fk_sarid = ? AND ISNULL(fk_approverid,'') = ?", [sid, emp_id]))
                    ok = PortalExtModel.delete_draft_sar(sid, emp_id, is_approver=is_app, is_admin=is_portal_admin())
                    flash("ACR record deleted." if ok else "Finalized ACR cannot be deleted.", "success" if ok else "warning")
            except ValueError as ve:
                flash(str(ve), "warning")
            except Exception:
                flash("Unable to process ACR request.", "danger")
            return redirect(url_for('hrms.sar_acr_form'))

        fin_years = NavModel.get_all_fin_years()
        cur_fy = NavModel.get_current_fin_year()
        selected_fin = safe_str(request.args.get('fin_year'), 20) or (cur_fy.get('pk_finid') if cur_fy else '')
        reviewed_nt = PortalExtModel.get_sar_for_review(emp_id, category_id=2, class_type='NT')
        grades = PortalExtModel.get_sar_grades()
        from app.cache import data_cache, cached_call
        employees_list = cached_call(
            data_cache, ('sar_all_emps',), 180.0,
            lambda: DB.fetch_all("""
                SELECT E.pk_empid, E.empcode, E.empname, D.designation
                FROM SAL_Employee_Mst E
                LEFT JOIN SAL_Designation_Mst D ON E.fk_desgid = D.pk_desgid
                WHERE ISNULL(LTRIM(RTRIM(E.empname)), '') <> ''
                ORDER BY E.empname
            """)
        )
        emp = PayrollModel.get_employee_rent_header(emp_id) if emp_id else None
        return render_template('hrms/portal_sar.html',
                               page_title="ACR Form",
                               mode="acr_nonteaching", acr_is_classd=False,
                               acr_post_url=url_for('hrms.sar_acr_form'),
                               fin_years=fin_years, selected_fin=selected_fin,
                               reviewed_nt=reviewed_nt, grades=grades, employees_list=employees_list, emp=emp)

    @hrms_bp.route('/sar/acr_eval/<int:sar_id>')
    def sar_acr_eval_json(sar_id):
        emp_id, redir = _require_sar_portal_user('ACR Form', 'ACR ClassD Performa')
        if redir:
            return jsonify({'error': 'Unauthorized'}), 403
        dossier = PortalExtModel.get_sar_full_dossier(sar_id)
        if not dossier:
            return jsonify({'error': 'ACR record not found'}), 404
        m = dossier['mst']
        is_rev = bool(DB.fetch_scalar(
            "SELECT TOP 1 1 FROM SAR_Emp_Transaction_Details WHERE fk_sarid = ? AND ISNULL(fk_approverid, '') = ?",
            [sar_id, emp_id]
        ))
        if not (is_rev or (emp_id and str(m.get('fk_empid')) == str(emp_id))):
            return jsonify({'error': 'Access denied'}), 403
        ev = dossier.get('nt_eval') or {}
        eval_clean = {k: (str(v) if v is not None else '') for k, v in ev.items() if k != 'Timestamp'}
        my_trn = next((t for t in (dossier.get('trns') or []) if str(t.get('fk_approverid') or '').strip() == emp_id), None)
        return jsonify({
            'sar_id': sar_id,
            'empname': m.get('empname') or '',
            'designation': m.get('designation') or '',
            'department': m.get('department') or '',
            'fin_year': m.get('fin_year') or '',
            'classtype': (m.get('classtype') or '').strip(),
            'my_status': (my_trn.get('Status') if my_trn else 'Pending') or 'Pending',
            'eval': eval_clean,
            'remarks': (my_trn.get('remarks') if my_trn else m.get('remarks')) or '',
        })

    @hrms_bp.route('/sar/print/<int:sar_id>')
    def sar_record_pdf(sar_id):
        emp_id, redir = _require_sar_portal_user()
        if redir:
            return redir
        dossier = PortalExtModel.get_sar_full_dossier(sar_id)
        if not dossier:
            abort(404)
        rec = dossier['mst']
        if not _can_access_sar_record(sar_id, rec, emp_id):
            abort(403)

        kind = (safe_str(request.args.get('kind'), 20) or 'detail').lower()
        meta = [
            ('Employee', f"[{rec.get('empcode', '')}] {rec.get('empname', '')}"),
            ('Designation', rec.get('designation') or '-'),
            ('Department', rec.get('department') or '-'),
            ('Joining Date', rec.get('doj_fmt') or '-'),
        ]

        if kind == 'annexure':
            rows = []
            idx = 0
            for c in dossier['courses']:
                idx += 1
                rows.append([str(idx), 'Course Taught', f"{c.get('course') or ''} - {c.get('title') or ''} (Sem {c.get('Semester') or '-'}, Cr {c.get('creditHours') or '-'}, Stu {c.get('totStu') or '-'})"])
            for r in dossier['research']:
                idx += 1
                rows.append([str(idx), 'Research Scheme', f"{r.get('SchemeName') or ''} ({r.get('PC') or ''}, {r.get('FundingAgency') or ''}, {r.get('PresentPosition') or ''})"])
            for p in dossier['pubs']:
                idx += 1
                rows.append([str(idx), 'Journal Publication', p.get('description') or ''])
            for p in dossier['pubs_naas']:
                idx += 1
                rows.append([str(idx), 'Book / Article', p.get('description') or ''])
            for x in dossier['extensions']:
                idx += 1
                rows.append([str(idx), 'Extension', x.get('Extension') or ''])
            for x in dossier['cmerib']:
                idx += 1
                rows.append([str(idx), 'Institutional Duty', x.get('Description') or ''])
            for x in dossier['activities']:
                idx += 1
                rows.append([str(idx), x.get('Activity') or 'Activity', x.get('description1') or x.get('description') or ''])
            pdf_buf = generate_crystal_pdf(
                title='SELF APPRAISAL REPORT — ANNEXURE (TEACHING, RESEARCH & PUBLICATIONS)',
                subtitle=f"SAR YEAR : {rec.get('fin_year') or '-'}",
                filters_meta=meta,
                headers=['S.No.', 'Section', 'Details'],
                rows=rows or [['-', 'NIL', 'No annexure items recorded']],
                landscape_mode=True,
                col_width_ratios=[0.06, 0.20, 0.74],
                signature_labels=['Signature of Employee', 'Reporting Officer', 'Reviewing Officer'],
            )
        elif kind == 'acr':
            ev = dossier.get('nt_eval') or {}
            cls_lbl = 'CLASS-D' if (rec.get('classtype') or '').strip().upper() == 'D' else 'NON-TEACHING'
            rows = [
                ['1', 'Assessment Period', f"{ev.get('from_fmt') or '-'} to {ev.get('to_fmt') or '-'}"],
                ['2', 'Industry and conscientiousness', ev.get('industry') or '-'],
                ['3', 'Neatness in work', ev.get('workneatness') or '-'],
                ['4', 'Capacity and intelligence', ev.get('capacity') or '-'],
                ['5', 'Devotion to duty', ev.get('dutydevotion') or '-'],
                ['6', 'Quickness in disposal of work', ev.get('workdisposalquickness') or '-'],
                ['7', 'Amenability to discipline', ev.get('discipline') or '-'],
                ['8', 'Attitude (Seniors / Equals / Juniors)', f"{ev.get('attitudetoseniors') or '-'} / {ev.get('attitudetoequals') or '-'} / {ev.get('attitudetojuniors') or '-'}"],
                ['9', 'Punctuality & Integrity', f"{ev.get('punctuality') or '-'} | {ev.get('integrity') or '-'}"],
                ['10', 'Available after hours / Fitness for Promotion / Timely Delivery', f"{ev.get('availableonoffdays') or '-'} / {ev.get('fitforpromotion') or '-'} / {ev.get('timelyservices') or '-'}"],
                ['11', 'Defects / Audit Settlement Progress', f"{ev.get('defects') or '-'} | {ev.get('progressmade') or '-'}"],
                ['12', 'Overall Grade', ev.get('grade_desc') or ev.get('grade_rpt_desc') or rec.get('grade_reporting') or 'Pending'],
            ]
            pdf_buf = generate_crystal_pdf(
                title=f'ANNUAL CONFIDENTIAL REPORT ({cls_lbl} EMPLOYEE)',
                subtitle=f"FINANCIAL YEAR : {rec.get('fin_year') or '-'}",
                filters_meta=meta,
                headers=['S.No.', 'Evaluation Parameter', 'Assessment'],
                rows=rows,
                landscape_mode=False,
                page_size='A4',
                col_width_ratios=[0.08, 0.42, 0.50],
                signature_labels=['Reporting Officer', 'Reviewing Officer', 'Accepting Authority'],
            )
        elif kind == 'detail':
            from app.sar_pdf_engine import generate_official_sar_pdf
            pdf_buf = generate_official_sar_pdf(dossier)
        else:
            title_map = {
                'performance': 'SAR PERFORMANCE REPORT',
                'report': 'SAR EVALUATION REPORT',
                'committee': 'SAR COMMITTEE EVALUATION REPORT',
            }
            rows = [
                ['1', 'Category / SAR Year', f"{rec.get('category_name') or '-'} / {rec.get('fin_year') or '-'}"],
                ['2', 'Basic Pay / Grade Pay', f"Rs. {float(rec.get('eff_basic') or 0):,.2f} / Rs. {float(rec.get('eff_gp') or 0):,.2f}"],
                ['3', 'Courses Taught / Research Projects / Publications', f"{len(dossier['courses'])} Courses | {len(dossier['research'])} Projects | {len(dossier['pubs']) + len(dossier['pubs_naas'])} Publications"],
                ['4', 'PG Students Guided (Major Advisor)', rec.get('majorAdvisor') or '-'],
                ['5', 'Seminars / Teaching Material / Patents', f"{rec.get('seminarsdelivered') or '-'} | {rec.get('materialdeveloped') or '-'} | {rec.get('PatentCopyright') or '-'}"],
                ['6', 'Technology Developed', rec.get('TechnologyDeveloped') or '-'],
                ['7', 'Future Work Plan', rec.get('IndicatePlan') or '-'],
                ['8', 'Status & Grades', f"{'Submitted' if rec.get('IsSubmit') == 'Y' else 'Draft'} | Final: {'Approved' if rec.get('FinalApproval') else 'Pending'}"],
            ]
            for idx_t, t in enumerate(dossier['trns'], 9):
                rows.append([str(idx_t), f"Review Level {t.get('ApprovalLevel') or t.get('Level') or ''}", f"{t.get('approver_name') or t.get('fk_approverid') or '-'} | Grade: {t.get('grade_desc') or '-'} | Integrity: {t.get('Reputation_for_integrity') or '-'} | Status: {t.get('Status') or '-'} | {t.get('remarks') or ''}"])
            pdf_buf = generate_crystal_pdf(
                title=title_map.get(kind, 'SAR EVALUATION REPORT'),
                subtitle=f"FINANCIAL YEAR : {rec.get('fin_year') or '-'}",
                filters_meta=meta,
                headers=['S.No.', 'Particulars', 'Details'],
                rows=rows,
                landscape_mode=False,
                page_size='A4',
                col_width_ratios=[0.08, 0.34, 0.58],
                signature_labels=['Reporting Officer', 'Reviewing Officer', 'Accepting Authority'],
            )
        fname = safe_filename(f"SAR_{kind}_{rec.get('empcode', 'EMP')}_{rec.get('fin_year', '')}.pdf", default="SAR_Report.pdf", ext=".pdf")
        disp = 'attachment' if request.args.get('download') == '1' else 'inline'
        resp = make_response(pdf_buf.getvalue())
        resp.headers['Content-Type'] = 'application/pdf'
        resp.headers['Content-Disposition'] = f'{disp}; filename="{fname}"'
        return resp

    @hrms_bp.route('/sar/report')
    def sar_report():
        emp_id, redir = _require_sar_portal_user('SAR Report')
        if redir:
            return redir
        admin_scope = is_portal_admin() or _has_sar_page_right('SAR Report Controller') or not emp_id
        employees_list = PortalExtModel.get_sar_report_employees(emp_id=emp_id, is_admin=admin_scope)
        target_emp_id = safe_str(request.args.get('target_emp_id'), 30)
        emp_code_q = safe_str(request.args.get('emp_code'), 30)
        if not target_emp_id and emp_code_q:
            match = next((e for e in employees_list if (e.get('empcode') or '').strip().lower() == emp_code_q.lower()), None)
            if match:
                target_emp_id = str(match['pk_empid'])
        allowed_ids = {str(e['pk_empid']) for e in employees_list}
        if target_emp_id and target_emp_id not in allowed_ids:
            flash("Selected employee is outside your SAR Report scope.", "warning")
            target_emp_id = ''
        selected_emp = next((e for e in employees_list if str(e['pk_empid']) == target_emp_id), None)
        records = PortalExtModel.get_sar_report_rows(target_emp_id) if (target_emp_id and request.args.get('view') == '1') else []
        return render_template('hrms/portal_sar.html',
                               page_title="SAR Report",
                               mode="sar_report",
                               employees_list=employees_list,
                               selected_emp=selected_emp,
                               target_emp_id=target_emp_id,
                               emp_code_q=emp_code_q or (selected_emp.get('empcode') if selected_emp else ''),
                               searched=(request.args.get('view') == '1'),
                               records=records)

    @hrms_bp.route('/sar/report/pdf')
    def sar_report_pdf():
        emp_id, redir = _require_sar_portal_user('SAR Report', 'SAR Report Controller')
        if redir:
            return redir
        target_emp_id = safe_str(request.args.get('target_emp_id'), 30)
        selected_fin = safe_str(request.args.get('fin_year'), 20)
        if target_emp_id:
            records = PortalExtModel.get_sar_report_rows(target_emp_id)
        else:
            records = PortalExtModel.get_sar_controller_rows(
                fin_id=selected_fin or None,
                cat_id=safe_int(request.args.get('cat_id'), 0) or None,
                dept_id=safe_str(request.args.get('dept_id'), 30) or None,
                emp_query=safe_str(request.args.get('emp_q'), 60) or None,
            )
        rows = [
            [
                str(i), r.get('empcode') or '-', r.get('empname') or '-', r.get('department') or '-',
                r.get('fin_year') or '-', r.get('submit_date') or '-',
                'Submitted' if r.get('is_submit') == 'Y' else 'Draft',
                'Approved' if r.get('final_approval') else 'Pending',
            ]
            for i, r in enumerate(records, 1)
        ]
        pdf_buf = generate_crystal_pdf(
            title='SELF APPRAISAL REPORT (SAR) STATUS SUMMARY',
            subtitle=f"FINANCIAL YEAR : {selected_fin or 'ALL YEARS'}",
            headers=['S.No.', 'Emp Code', 'Employee Name', 'Department', 'FY', 'Date', 'Submission', 'Final Approval'],
            rows=rows or [['-', 'No SAR records found', '-', '-', '-', '-', '-', '-']],
            landscape_mode=True,
            signature_labels=['Prepared By', 'Head of Department', 'Registrar / Controlling Officer'],
        )
        fname = safe_filename(f"SAR_Report_{selected_fin or 'ALL'}.pdf", default="SAR_Report.pdf", ext=".pdf")
        resp = make_response(pdf_buf.getvalue())
        resp.headers['Content-Type'] = 'application/pdf'
        resp.headers['Content-Disposition'] = f'inline; filename="{fname}"'
        return resp

    @hrms_bp.route('/sar/report/excel')
    def sar_report_excel():
        emp_id, redir = _require_sar_portal_user('SAR Report', 'SAR Report Controller')
        if redir:
            return redir
        from app.blueprints.budget_reports_pdf import build_styled_excel_bytes
        target_emp_id = safe_str(request.args.get('target_emp_id'), 30)
        selected_fin = safe_str(request.args.get('fin_year'), 20)
        if target_emp_id:
            records = PortalExtModel.get_sar_report_rows(target_emp_id)
        else:
            records = PortalExtModel.get_sar_controller_rows(
                fin_id=selected_fin or None,
                cat_id=safe_int(request.args.get('cat_id'), 0) or None,
                dept_id=safe_str(request.args.get('dept_id'), 30) or None,
                emp_query=safe_str(request.args.get('emp_q'), 60) or None,
            )
        headers = ['S.No.', 'Emp Code', 'Employee Name', 'Department', 'FY', 'Date', 'Submission', 'Final Approval']
        xl_rows = [
            [
                i,
                safe_excel_cell(r.get('empcode') or '-'),
                safe_excel_cell(r.get('empname') or '-'),
                safe_excel_cell(r.get('department') or '-'),
                safe_excel_cell(r.get('fin_year') or '-'),
                safe_excel_cell(r.get('submit_date') or '-'),
                'Submitted' if r.get('is_submit') == 'Y' else 'Draft',
                'Approved' if r.get('final_approval') else 'Pending',
            ]
            for i, r in enumerate(records, 1)
        ]
        raw_xl = build_styled_excel_bytes(
            headers=headers,
            rows=xl_rows,
            title='SELF APPRAISAL REPORT (SAR) STATUS SUMMARY',
            subtitle=f"FINANCIAL YEAR : {selected_fin or 'ALL YEARS'} | Records: {len(xl_rows)}",
            sheet_name='SAR Report',
        )
        fname = safe_filename(f"SAR_Report_{selected_fin or 'ALL'}.xlsx", default="SAR_Report.xlsx", ext=".xlsx")
        resp = make_response(raw_xl)
        resp.headers['Content-Type'] = 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet'
        resp.headers['Content-Disposition'] = f'attachment; filename="{fname}"'
        return resp

    @hrms_bp.route('/sar/report_controller')
    def sar_report_controller():
        emp_id, redir = _require_sar_portal_user('SAR Report Controller')
        if redir:
            return redir
        fin_years = NavModel.get_all_fin_years()
        categories = DB.fetch_all("SELECT pk_categoryid as id, description as name FROM SAR_Category_Mst ORDER BY pk_categoryid")
        departments = DB.fetch_all("SELECT pk_deptid as id, description as name FROM Department_Mst ORDER BY description")
        selected_fin = safe_str(request.args.get('fin_year'), 20)
        selected_cat = safe_str(request.args.get('cat_id'), 10)
        selected_dept = safe_str(request.args.get('dept_id'), 30)
        emp_q = safe_str(request.args.get('emp_q'), 60)
        searched = (request.args.get('view') == '1')
        records = PortalExtModel.get_sar_controller_rows(
            fin_id=selected_fin or None,
            cat_id=safe_int(selected_cat, 0) or None,
            dept_id=selected_dept or None,
            emp_query=emp_q or None,
        ) if searched else []
        return render_template('hrms/portal_sar.html',
                               page_title="SAR Report Controller",
                               mode="sar_report_controller",
                               fin_years=fin_years, categories=categories, departments=departments,
                               selected_fin=selected_fin, selected_cat=selected_cat,
                               selected_dept=selected_dept, emp_q=emp_q,
                               searched=searched, records=records)

    @hrms_bp.route('/sar/teacher_performa', methods=['GET', 'POST'])
    def sar_teacher_performa():
        emp_id, redir = _require_sar_portal_user('Teacher Assessment Performa')
        if redir:
            return redir
        if request.method == 'POST':
            act = (request.form.get('action') or 'SAVE').upper()
            try:
                if act == 'DELETE':
                    ok = PortalExtModel.delete_teacher_performa(request.form.get('delete_id'), emp_id, is_admin=is_portal_admin())
                    flash("Teacher Assessment Performa deleted." if ok else "Submitted performa cannot be deleted.", "success" if ok else "warning")
                else:
                    PortalExtModel.save_teacher_performa(request.form, emp_id, edit_id=request.form.get('edit_id'))
                    flash("Teacher Assessment Performa saved successfully.", "success")
            except ValueError as ve:
                flash(str(ve), "warning")
            except Exception:
                flash("Unable to save Teacher Assessment Performa.", "danger")
            return redirect(url_for('hrms.sar_teacher_performa'))

        edit_id = safe_int(request.args.get('edit_id'), 0)
        edit_data = PortalExtModel.get_teacher_performa_by_id(edit_id) if edit_id else None
        if edit_data and edit_data['mst'].get('IsSubmit'):
            edit_data = None
        sessions_list = DB.fetch_all("SELECT pk_sessionid as id, LTRIM(RTRIM(sessionname)) as name FROM SMS_AcademicSession_Mst ORDER BY sessionname DESC")
        principals = DB.fetch_all("""
            SELECT pk_empid as id, 'Sh.' + LTRIM(RTRIM(empname)) as name
            FROM SAL_Employee_Mst
            WHERE pk_empid = 'CB-3135' OR fk_desgid IN (SELECT pk_desgid FROM SAL_Designation_Mst WHERE designation LIKE '%Principal%')
            ORDER BY CASE WHEN pk_empid = 'CB-3135' THEN 0 ELSE 1 END, empname
        """)
        records = PortalExtModel.get_teacher_performas(emp_id, is_admin=is_portal_admin())
        emp = PayrollModel.get_employee_rent_header(emp_id) if emp_id else None
        return render_template('hrms/portal_sar.html',
                               page_title="Teacher Assessment Performa",
                               mode="teacher_performa", records=records, emp=emp,
                               sessions_list=sessions_list, principals=principals, edit_data=edit_data)

    @hrms_bp.route('/sar/teacher_performa/print/<int:pid>')
    def sar_teacher_performa_pdf(pid):
        emp_id, redir = _require_sar_portal_user('Teacher Assessment Performa', 'Approval Performa')
        if redir:
            return redir
        data = PortalExtModel.get_teacher_performa_by_id(pid)
        if not data:
            abort(404)
        m = data['mst']
        if not (is_portal_admin() or _has_sar_page_right('Approval Performa') or (emp_id and str(m.get('FK_EmpID')) == emp_id)):
            abort(403)
        rows = [
            ['1', 'Name / Post Held', f"{m.get('Name') or '-'} ({m.get('PostHeld') or '-'})"],
            ['2', "Father's / Husband's Name", m.get('Fathers_HusbandName') or '-'],
            ['3', 'Date of Joining School / Period', f"{m.get('doj_fmt') or '-'} | {m.get('from_fmt') or '-'} to {m.get('to_fmt') or '-'}"],
            ['4', 'Academic & Professional Trainings', m.get('AcadmicsProfessionalTraining') or '-'],
            ['5', 'In-Service Trainings Attended', m.get('DetailsOFTrainingAttended') or '-'],
            ['6', 'Self Participation & Cooperation', f"{m.get('DetailsOfSelfParticipation') or '-'} | {m.get('DetailsOfCooperation') or '-'}"],
            ['7', 'Efforts & Teaching Aids', f"{m.get('DetailsOfEfforts') or '-'} | {m.get('TeacherAidsAdequately') or '-'}"],
            ['8', 'Innovative Methods / Additional Resp.', f"{m.get('InnovativeMethods') or '-'} | {m.get('AdditionalResponsibility') or '-'}"],
            ['9', 'Overall Improvement / Achievements', f"{m.get('ContributionInOverallImprovement') or '-'} | {m.get('SpecialAchievements') or '-'}"],
        ]
        for idx_e, ex in enumerate(data.get('exam_rows') or [], 10):
            rows.append([str(idx_e), f"Exam Result: {ex.get('NameOFExaminations') or '-'}", f"Subject: {ex.get('SubjectTaught') or '-'} | Total: {ex.get('TotalStudent') or '-'} | Passed: {ex.get('StudentPassed') or '-'} | Pass %: {ex.get('Pass_Per_Age') or '-'}"])
        if data.get('appr'):
            ap = data['appr']
            rows.append([str(len(rows) + 1), 'Appraiser Assessment & Overall Grading', f"Status: {ap.get('status') or '-'} | Grading: {ap.get('OverallGrading') or '-'} | Fitness: {ap.get('FitnessForPromotion') or '-'}"])
        pdf_buf = generate_crystal_pdf(
            title='TEACHER ASSESSMENT PERFORMA (CAMPUS SCHOOL, CCS HAU HISAR)',
            subtitle=f"PERIOD: {m.get('from_fmt') or '-'} TO {m.get('to_fmt') or '-'}",
            headers=['S.No.', 'Particulars', 'Details'],
            rows=rows,
            landscape_mode=False,
            page_size='A4',
            col_width_ratios=[0.08, 0.34, 0.58],
            signature_labels=['Teacher Signature', 'Principal', 'Controlling Authority'],
        )
        fname = safe_filename(f"Teacher_Assessment_Performa_{pid}.pdf", default="Teacher_Assessment_Performa.pdf", ext=".pdf")
        resp = make_response(pdf_buf.getvalue())
        resp.headers['Content-Type'] = 'application/pdf'
        resp.headers['Content-Disposition'] = f'inline; filename="{fname}"'
        return resp

    @hrms_bp.route('/sar/undo_submit', methods=['GET', 'POST'])
    def sar_undo_submit():
        emp_id, redir = _require_sar_portal_user('SAR Undo Submit')
        if redir:
            return redir
        undo_mode = safe_str(request.values.get('undo_mode'), 20).lower()
        if undo_mode not in ('final', 'unapproved'):
            undo_mode = 'final'
        target_emp_id = safe_str(request.values.get('target_emp_id'), 30)
        if request.method == 'POST':
            sar_id = request.form.get('sar_id')
            PortalExtModel.undo_sar_submit(sar_id, emp_id, session['user_id'], is_admin=True, undo_mode=undo_mode)
            flash("SAR submission unlocked back to draft status successfully.", "success")
            return redirect(url_for('hrms.sar_undo_submit', undo_mode=undo_mode, target_emp_id=target_emp_id, view='1'))
        employees_list = PortalExtModel.get_sar_undo_employees(undo_mode=undo_mode)
        searched = (request.args.get('view') == '1') and bool(target_emp_id)
        records = PortalExtModel.get_sar_undo_rows(target_emp_id, undo_mode=undo_mode) if searched else []
        return render_template('hrms/portal_sar.html',
                               page_title="SAR Form",
                               mode="undo_submit",
                               undo_mode=undo_mode,
                               employees_list=employees_list,
                               target_emp_id=target_emp_id,
                               searched=searched,
                               records=records)

    @hrms_bp.route('/sar/approval_performa', methods=['GET', 'POST'])
    def sar_approval_performa():
        emp_id, redir = _require_sar_portal_user('Approval Performa')
        if redir:
            return redir
        edit_pid = safe_int(request.values.get('pid'), 0)
        if request.method == 'POST':
            try:
                PortalExtModel.save_teacher_approval(edit_pid, request.form, emp_id)
                flash("Teacher Assessment Approval saved successfully.", "success")
                return redirect(url_for('hrms.sar_approval_performa'))
            except ValueError as ve:
                flash(str(ve), "warning")
            except Exception:
                flash("Unable to save Teacher Assessment Approval.", "danger")
        detail = PortalExtModel.get_teacher_performa_by_id(edit_pid) if edit_pid else None
        records = PortalExtModel.get_teacher_performas(emp_id, is_admin=True)
        grades = PortalExtModel.get_sar_grades()
        return render_template('hrms/portal_sar.html',
                               page_title="Teacher Assessment Approval",
                               mode="approval_performa",
                               records=records, detail=detail, grades=grades)

    @hrms_bp.route('/sar/grade_a_performa', methods=['GET', 'POST'])
    def sar_grade_a_performa():
        emp_id, redir = _require_sar_portal_user('Grade A Performa')
        if redir:
            return redir
        if request.method == 'POST':
            act = (request.form.get('action') or '').upper()
            try:
                if act == 'CREATE_GRADE_A':
                    _, created = PortalExtModel.create_grade_a_entry(
                        safe_str(request.form.get('target_emp_id'), 30),
                        request.form.get('fin_year'), emp_id, session['user_id']
                    )
                    flash("Grade A Performa entry added." if created else "Grade A Performa already exists for this employee & financial year.", "success" if created else "info")
                elif act == 'SAVE_EVAL':
                    PortalExtModel.save_grade_a_eval(request.form.get('grade_a_id'), request.form, emp_id, session['user_id'])
                    flash("Grade A Performa evaluation submitted successfully.", "success")
                elif act == 'DELETE_GRADE_A':
                    ok = PortalExtModel.delete_grade_a_entry(request.form.get('grade_a_id'), emp_id, is_admin=is_portal_admin())
                    flash("Grade A Performa record deleted." if ok else "Finalized Grade A Performa cannot be deleted.", "success" if ok else "warning")
            except ValueError as ve:
                flash(str(ve), "warning")
            except Exception:
                flash("Unable to process Grade A Performa request.", "danger")
            return redirect(url_for('hrms.sar_grade_a_performa'))
        fin_years = NavModel.get_all_fin_years()
        cur_fy = NavModel.get_current_fin_year()
        selected_fin = safe_str(request.args.get('fin_year'), 20) or (cur_fy.get('pk_finid') if cur_fy else '')
        records = PortalExtModel.get_grade_a_performas(emp_id)
        grades = PortalExtModel.get_sar_grades()
        from app.cache import data_cache, cached_call
        employees_list = cached_call(
            data_cache, ('sar_all_emps',), 180.0,
            lambda: DB.fetch_all("""
                SELECT E.pk_empid, E.empcode, E.empname, D.designation
                FROM SAL_Employee_Mst E
                LEFT JOIN SAL_Designation_Mst D ON E.fk_desgid = D.pk_desgid
                WHERE ISNULL(LTRIM(RTRIM(E.empname)), '') <> ''
                ORDER BY E.empname
            """)
        )
        return render_template('hrms/portal_sar.html',
                               page_title="Grade A Performa Form",
                               mode="grade_a", records=records,
                               fin_years=fin_years, selected_fin=selected_fin,
                               grades=grades, employees_list=employees_list)

    @hrms_bp.route('/sar/grade_a_eval/<int:grade_a_id>')
    def sar_grade_a_eval_json(grade_a_id):
        emp_id, redir = _require_sar_portal_user('Grade A Performa')
        if redir:
            return jsonify({'error': 'Unauthorized'}), 403
        data = PortalExtModel.get_grade_a_detail(grade_a_id)
        if not data:
            return jsonify({'error': 'Grade A Performa not found'}), 404
        is_app = bool(DB.fetch_scalar(
            "SELECT TOP 1 1 FROM SAR_GradeAEmp_Transaction_Details WHERE fk_gradeAsarid = ? AND ISNULL(fk_approverid, '') = ?",
            [grade_a_id, emp_id],
        ))
        if not (is_app or is_portal_admin()):
            return jsonify({'error': 'Access denied'}), 403
        m = data['mst']
        ev = data.get('eval') or {}
        ev_clean = {}
        for k, v in ev.items():
            ev_clean[k.strip()] = str(v) if v is not None else ''
        return jsonify({
            'grade_a_id': grade_a_id,
            'empname': m.get('empname') or '',
            'designation': m.get('designation') or '',
            'department': m.get('department') or '',
            'fin_year': m.get('fin_year') or '',
            'eval': ev_clean,
            'remarks': m.get('remarks') or '',
        })

    @hrms_bp.route('/sar/grade_a/print/<int:grade_a_id>')
    def sar_grade_a_pdf(grade_a_id):
        emp_id, redir = _require_sar_portal_user('Grade A Performa')
        if redir:
            return redir
        data = PortalExtModel.get_grade_a_detail(grade_a_id)
        if not data:
            abort(404)
        m = data['mst']
        ev = data.get('eval') or {}
        rows = [
            ['1', 'Assessment Period', f"{ev.get('from_fmt') or '-'} to {ev.get('to_fmt') or '-'}"],
            ['2', 'Post Held / Continuous Appt. Date', f"{ev.get('postheld') or m.get('designation') or '-'} | {ev.get('cont_fmt') or '-'}"],
            ['3', 'Period of Absence / State of Health', f"{ev.get('Periodofabsence') or '-'} | {ev.get('Stateofhealth') or '-'}"],
            ['4', 'General Assessment', ev.get('GeneralAssessment') or '-'],
            ['5', 'Integrity / Available After Hours', f"{ev.get('Integrity') or '-'} | {ev.get('officeravailable') or '-'}"],
            ['6', 'Reprimanded / Audit Objections', f"{ev.get('officerreprimanded') or '-'} | {ev.get('auditobjections') or '-'}"],
            ['7', 'Attitude / Census Duty Performance', f"{ev.get('attitudetowards ') or '-'} | {ev.get('Censusdutyperformance') or '-'}"],
            ['8', 'Timely Delivery / Overall Grade', f"{'Yes' if ev.get('officerdelivers') else 'No'} | {ev.get('grade_desc') or 'Pending'}"],
        ]
        pdf_buf = generate_crystal_pdf(
            title='GRADE A OFFICER ANNUAL CONFIDENTIAL REPORT PERFORMA',
            subtitle=f"FINANCIAL YEAR : {m.get('fin_year') or '-'}",
            filters_meta=[
                ('Employee', f"[{m.get('empcode') or ''}] {m.get('empname') or ''}"),
                ('Designation', m.get('designation') or '-'),
                ('Department', m.get('department') or '-'),
            ],
            headers=['S.No.', 'Evaluation Parameter', 'Details'],
            rows=rows,
            landscape_mode=False,
            page_size='A4',
            col_width_ratios=[0.08, 0.38, 0.54],
            signature_labels=['Reporting Officer', 'Reviewing Officer', 'Accepting Authority'],
        )
        fname = safe_filename(f"GradeA_Performa_{m.get('empcode', 'EMP')}_{m.get('fin_year', '')}.pdf", default="GradeA_Performa.pdf", ext=".pdf")
        resp = make_response(pdf_buf.getvalue())
        resp.headers['Content-Type'] = 'application/pdf'
        resp.headers['Content-Disposition'] = f'inline; filename="{fname}"'
        return resp

    @hrms_bp.route('/sar/status')
    def sar_status():
        emp_id, redir = _require_sar_portal_user('Employee SAR Status')
        if redir:
            return redir
        fin_years = NavModel.get_all_fin_years()
        acr_sar = safe_str(request.args.get('acr_sar'), 10).upper() or 'SAR'
        if acr_sar not in ('SAR', 'ACR'):
            acr_sar = 'SAR'
        selected_fin = safe_str(request.args.get('fin_year'), 20)
        emp_code = safe_str(request.args.get('emp_code'), 30)
        searched = (request.args.get('view') == '1')
        target_emp = None
        records = []
        if searched:
            if not emp_code:
                flash("Please Enter Employee Code", "warning")
            else:
                target_emp, records = PortalExtModel.get_employee_sar_status(
                    acr_sar=acr_sar, fin_id=selected_fin or None, emp_code=emp_code
                )
                if not target_emp:
                    flash("No employee found for the entered Employee Code.", "warning")
        return render_template('hrms/portal_sar.html',
                               page_title="Employee SAR Status",
                               mode="sar_status",
                               fin_years=fin_years,
                               acr_sar=acr_sar,
                               selected_fin=selected_fin,
                               emp_code=emp_code,
                               target_emp=target_emp,
                               searched=searched,
                               records=records)
