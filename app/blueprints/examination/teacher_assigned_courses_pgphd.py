from flask import render_template, request, session, jsonify
from app.blueprints.examination import examination_bp, permission_required
from app.models import InfrastructureModel
from app.db import DB


@examination_bp.route('/teacher_assigned_courses_pgphd', methods=['GET', 'POST'])
@permission_required('Teacher Assigned Courses for Student Marks Entry(PG/PHD)')
def teacher_assigned_courses_pgphd():
    filters = {
        'session_id': request.args.get('session_id', ''),
        'semester_id': request.args.get('semester_id', '0')
    }

    lookups = {
        'sessions': InfrastructureModel.get_sessions()
    }

    return render_template(
        'examination/teacher_assigned_courses_pgphd.html',
        lookups=lookups,
        filters=filters
    )


@examination_bp.route('/api/get_assigned_courses_pgphd')
def get_assigned_courses_pgphd():
    session_id = request.args.get('session_id', '').strip()
    semester_type = request.args.get('semester_id', '0').strip()

    if not session_id or semester_type not in ('1', '2'):
        return jsonify({'error': 'Please select Academic Session and Semester.'})

    semester_mod = 1 if semester_type == '1' else 0
    user_id = session.get('user_id')

    emp_row = DB.fetch_one("SELECT TOP 1 fk_empId FROM UM_Users_Mst WHERE pk_userId = ?", [user_id])
    emp_id = (emp_row['fk_empId'] or '').strip() if emp_row and emp_row.get('fk_empId') else ''

    if not emp_id:
        return jsonify({'courses': []})

    courses = DB.fetch_all("""
        SELECT DISTINCT
               c.pk_courseid as course_id,
               LTRIM(RTRIM(c.coursecode)) + ' || ' + LTRIM(RTRIM(c.coursename))
                   + ' (' + CAST(ISNULL(c.crhr_theory, 0) AS VARCHAR)
                   + '+' + CAST(ISNULL(c.crhr_practical, 0) AS VARCHAR) + ')' as coursecode,
               LTRIM(RTRIM(col.collegename)) as collegename,
               col.pk_collegeid as college_id,
               LTRIM(RTRIM(d.degreename)) as degreename,
               d.pk_degreeid as degree_id,
               LTRIM(RTRIM(sem.semester_roman)) as semester_name,
               sem.pk_semesterid as class_id,
               LTRIM(RTRIM(ISNULL(dy.degreeyear_char, ''))) as year_char,
               ISNULL(dc.fk_degreeyearid, sem.fk_degreeyearid) as year_id,
               ISNULL(a.fk_exconfigid, 0) as exam_config_id,
               a.fk_sessionid as session_id,
               CASE WHEN ISNULL(sca.isbacklog, 0) = 1 THEN 'B' ELSE 'R' END as regular_back
        FROM SMS_TCourseAlloc_Dtl ad
        INNER JOIN SMS_TCourseAlloc_Mst a ON a.pk_tcourseallocid = ad.fk_tcourseallocid
        LEFT JOIN SMS_Semester_Mst a_sem ON a.fk_semesterid = a_sem.pk_semesterid
        INNER JOIN SMS_Course_Mst c ON c.pk_courseid = ad.fk_courseid
        INNER JOIN SMS_Degree_Mst d ON d.pk_degreeid = a.fk_degreeid
        INNER JOIN SMS_StuCourseAllocation sca
            ON sca.fk_courseid = ad.fk_courseid AND sca.fk_dgacasessionid = a.fk_sessionid
        INNER JOIN SMS_DegreeCycle_Mst dc
            ON sca.fk_degreecycleid = dc.pk_degreecycleid AND dc.fk_degreeid = a.fk_degreeid
        INNER JOIN SMS_Semester_Mst sem ON sem.pk_semesterid = dc.fk_semesterid
        INNER JOIN SMS_Student_Mst s
            ON sca.fk_sturegid = s.pk_sid AND s.fk_collegeid = a.fk_collegeid
        INNER JOIN SMS_College_Mst col ON col.pk_collegeid = a.fk_collegeid
        LEFT JOIN SMS_DegreeYear_Mst dy ON ISNULL(dc.fk_degreeyearid, sem.fk_degreeyearid) = dy.pk_degreeyearid
        WHERE a.fk_sessionid = ?
          AND a.fk_employeeid = ?
          AND ISNULL(ad.Isactive, 1) = 1
          AND ISNULL(s.IsRegCancel, 0) = 0
          AND ISNULL(sca.IsSummer, 0) = 0
          AND d.fk_degreetypeid IN (2, 4)
          AND d.degreename NOT LIKE '%MBA%'
          AND sem.semesterorder % 2 = ?
          AND (a.fk_semesterid IS NULL OR a.fk_semesterid = 0 OR a_sem.semesterorder % 2 = sem.semesterorder % 2)
          AND (
              NOT (ISNULL(c.IsResearch, 0) = 1 OR c.coursecode LIKE '%599%' OR c.coursecode LIKE '%699%')
              OR EXISTS (
                  SELECT 1 FROM SMS_Advisory_Committee_Mst AM
                  INNER JOIN SMS_Advisory_Committee_Dtl AD ON AM.pk_adcid = AD.fk_adcid
                  WHERE AM.fk_stid = s.pk_sid AND AD.fk_empid = ? AND AD.fk_statusid = 1
              )
              OR EXISTS (
                  SELECT 1 FROM sms_AdvisoryStudentApproval ASA
                  WHERE ASA.fk_sturegid = s.pk_sid AND ASA.fk_empid = ? AND ASA.fk_stid = 1
              )
          )
        ORDER BY collegename, degreename, semester_name, coursecode
    """, [session_id, emp_id, semester_mod, emp_id, emp_id])

    return jsonify({'courses': courses})
