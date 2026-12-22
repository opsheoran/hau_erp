from flask import render_template, request, session, redirect, url_for, flash
from app.blueprints.student_portal import student_portal_bp, student_login_required
from app.models.academics import StudentModel
from app.db import DB


@student_portal_bp.route('/change_password', methods=['GET', 'POST'])
@student_login_required
def change_password():
    student_id   = session.get('student_id')
    enrollment   = session.get('student_enrollment', '')

    if request.method == 'POST':
        old_pass  = request.form.get('old_password', '').strip()
        new_pass  = request.form.get('new_password', '').strip()
        conf_pass = request.form.get('confirm_password', '').strip()

        if not old_pass or not new_pass or not conf_pass:
            flash('All fields are required.', 'danger')
            return redirect(url_for('student_portal.change_password'))

        if new_pass != conf_pass:
            flash('New password and confirm password do not match.', 'danger')
            return redirect(url_for('student_portal.change_password'))

        if len(new_pass) < 6:
            flash('New password must be at least 6 characters.', 'danger')
            return redirect(url_for('student_portal.change_password'))

        # Verify old password using the same method as login
        stored = StudentModel.get_student_password(enrollment)
        if not stored or stored != old_pass:
            flash('Current password is incorrect.', 'danger')
            return redirect(url_for('student_portal.change_password'))

        # Update password (plain text — same as how the system stores it)
        DB.execute(
            "UPDATE SMS_Student_Mst SET Password = ? WHERE pk_sid = ?",
            [new_pass, student_id]
        )
        flash('Password changed successfully!', 'success')
        return redirect(url_for('student_portal.dashboard'))

    return render_template('student_portal/change_password.html')
