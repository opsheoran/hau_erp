from flask import render_template, request, redirect, url_for, flash
from app.blueprints.examination import examination_bp, permission_required
from app.models.examination import ExaminationModel
from app.utils import get_pagination, get_pagination_range
from app.db import DB


@examination_bp.route('/exam_master', methods=['GET', 'POST'])
@permission_required('Exam Master')
def exam_master():
    if request.method == 'POST':
        action = (request.form.get('action') or '').strip().upper()
        if action == 'DELETE':
            pk_id = request.form.get('id')
            try:
                if ExaminationModel.delete_exam(pk_id):
                    flash('Exam deleted successfully!', 'success')
                else:
                    flash('Error deleting exam.', 'danger')
            except Exception:
                flash('Unable to delete exam because dependent records exist.', 'danger')
        else:
            is_update = bool((request.form.get('pk_id') or '').strip())
            try:
                if ExaminationModel.save_exam(request.form):
                    flash('Exam updated successfully!' if is_update else 'Exam saved successfully!', 'success')
                else:
                    flash('Error saving exam.', 'danger')
            except ValueError as ve:
                flash(str(ve), 'danger')
            except Exception:
                flash('Unable to save exam. Please verify your inputs and try again.', 'danger')
        return redirect(url_for('examination.exam_master'))

    from app.security import safe_int
    page = safe_int(request.args.get('page'), 1, 1, 100000)
    pagination, sql_limit = get_pagination("SMS_Exam_Mst", page, per_page=20, order_by="ORDER BY LTRIM(RTRIM(exam)) ASC")
    exams = DB.fetch_all(f"SELECT * FROM SMS_Exam_Mst {sql_limit}")
    page_range = get_pagination_range(pagination['page'], pagination['total_pages'])

    return render_template(
        'examination/exam_master.html',
        exams=exams,
        pagination=pagination,
        page_range=page_range,
    )
