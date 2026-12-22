from flask import render_template, session, redirect, url_for, flash, request
from app.blueprints.student_portal import student_portal_bp, student_login_required
from app.db import DB

@student_portal_bp.route('/question_papers')
@student_login_required
def question_papers():
    student_id = session.get('student_id')
    student = DB.fetch_one("""
        SELECT S.fullname, S.enrollmentno, S.fk_curr_session, DC.fk_semesterid
        FROM SMS_Student_Mst S
        LEFT JOIN SMS_DegreeCycle_Mst DC ON S.fk_degreecycleidcurrent = DC.pk_degreecycleid
        WHERE S.pk_sid = ?
    """, [student_id])
    if not student:
        flash('Student not found.', 'danger')
        return redirect(url_for('student_portal.dashboard'))
    semesters = DB.fetch_all("SELECT pk_semesterid, semester_roman FROM SMS_Semester_Mst ORDER BY semesterorder")
    selected_semester = request.args.get('semester_id') or (str(student['fk_semesterid']) if student['fk_semesterid'] else '')
    selected_course = request.args.get('course_id', '')
    courses = []
    if selected_semester:
        courses = DB.fetch_all("""
            SELECT DISTINCT C.pk_courseid, C.coursecode, C.coursename
            FROM SMS_StuCourseAllocation SCA
            INNER JOIN SMS_Course_Mst C ON SCA.fk_courseid = C.pk_courseid
            WHERE SCA.fk_sturegid = ? AND SCA.fk_dgacasessionid = ?
            ORDER BY C.coursecode
        """, [student_id, student['fk_curr_session']])
    papers = []
    if selected_course:
        papers = DB.fetch_all("""
            SELECT F.pk_file_id,
                   ISNULL(CAST(YEAR(F.[Date]) AS VARCHAR(10)), 'N/A') AS PaperYear,
                   ISNULL(C.coursename, F.uploadfileName) AS SubjectName,
                   ISNULL(F.uploadfileName, '') AS FileName,
                   ISNULL(F.File_Unique_Name, F.uploadfileName) AS FilePath
            FROM Common_File_Upload F
            LEFT JOIN SMS_Course_Mst C ON TRY_CAST(F.fk_docid AS INT) = C.pk_courseid
            WHERE (F.Page_Name = 'sms_prevpaper_upload.aspx' OR F.Page_Type = 'QuestionPaper')
              AND (CAST(F.fk_docid AS VARCHAR(50)) = ? OR F.uploadfileName LIKE '%' + ISNULL(C.coursecode, '') + '%')
            ORDER BY F.[Date] DESC, F.pk_file_id DESC
        """, [str(selected_course)])
    return render_template('student_portal/question_papers.html',
                           student=student, semesters=semesters, courses=courses,
                           papers=papers, selected_semester=selected_semester, selected_course=selected_course)
