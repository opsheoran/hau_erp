from flask import render_template, request, session, redirect, url_for, jsonify, flash
from app.blueprints.examination import examination_bp, permission_required
from app.models.academics import InfrastructureModel
from app.db import DB
import random

@examination_bp.route('/rollno_encryption', methods=['GET', 'POST'])
@permission_required('RollNumber Encryption')
def rollno_encryption():
    loc_id = session.get('selected_loc', '')
    
    filters = {
        'college_id': request.args.get('college_id') or request.form.get('college_id', ''),
        'session_id': request.args.get('session_id') or request.form.get('session_id', ''),
        'degree_id': request.args.get('degree_id') or request.form.get('degree_id', ''),
        'semester_id': request.args.get('semester_id') or request.form.get('semester_id', ''),
        'branch_id': request.args.get('branch_id') or request.form.get('branch_id', ''),
        'year_id': request.args.get('year_id') or request.form.get('year_id', ''),
        'config_id': request.args.get('config_id') or request.form.get('config_id', ''),
        'prefix': request.args.get('prefix') or request.form.get('prefix', ''),
        'rollno_pattern': request.args.get('rollno_pattern') or request.form.get('rollno_pattern', '1'),
        'pattern': request.args.get('pattern') or request.form.get('pattern', '1'),
        'cut': request.args.get('cut') or request.form.get('cut', '0'),
        'encrypt_prefix': request.args.get('encrypt_prefix') or request.form.get('encrypt_prefix', ''),
    }

    degrees = []
    if filters['college_id']:
        degrees = DB.fetch_all("""
            SELECT DISTINCT D.pk_degreeid as id, D.degreename as name
            FROM SMS_CollegeDegreeBranchMap_Mst M
            INNER JOIN SMS_Degree_Mst D ON M.fk_degreeid = D.pk_degreeid
            WHERE M.fk_collegeid = ? AND D.degreename NOT LIKE '%---%'
            ORDER BY D.degreename
        """, [filters['college_id']])
    exam_configs = []
    if filters['degree_id'] and filters['session_id']:
        from app.models.examination import ExaminationModel
        exam_configs = ExaminationModel.get_formatted_exam_configs(filters['degree_id'], filters['session_id'])

    colleges_list = DB.fetch_all("SELECT pk_collegeid as id, collegename + ' (' + ISNULL(collegecode, '') + ')' as name FROM SMS_College_Mst WHERE fk_locid = ? ORDER BY collegename", [loc_id]) if loc_id else []
    if not colleges_list:
        colleges_list = DB.fetch_all("SELECT pk_collegeid as id, collegename + ' (' + ISNULL(collegecode, '') + ')' as name FROM SMS_College_Mst ORDER BY collegename")
    lookups = {
        'colleges': colleges_list,
        'sessions': InfrastructureModel.get_sessions(),
        'degrees': degrees,
        'semesters': DB.fetch_all("SELECT pk_semesterid as id, semester_roman as name FROM SMS_Semester_Mst ORDER BY semesterorder"),
        'departments': DB.fetch_all("SELECT pk_deptid as id, description as name FROM Department_Mst ORDER BY description"),
        'years': DB.fetch_all("SELECT pk_degreeyearid as id, degreeyear_char as name FROM SMS_DegreeYear_Mst ORDER BY dgyearorder"),
        'exam_configs': exam_configs,
    }

    students = []
    
    if request.method == 'POST':
        action = request.form.get('action')
        
        if action in ('GET_STUDENTS', 'VIEW'):
            if all([filters['college_id'], filters['session_id'], filters['degree_id'], filters['semester_id'], filters['year_id']]):
                query = """
                    SELECT S.pk_sid, S.fullname, S.enrollmentno, S.AdmissionNo,
                           D.originalRollNo, D.EncryptRoll, D.RollNumber
                    FROM SMS_Student_Mst S
                    INNER JOIN SMS_StuCourseAllocation A ON S.pk_sid = A.fk_sturegid
                    INNER JOIN SMS_DegreeCycle_Mst DC ON A.fk_degreecycleid = DC.pk_degreecycleid
                    LEFT JOIN SMS_RollNumber_Dtl D ON S.pk_sid = D.fk_sturegid
                    WHERE S.fk_collegeid = ? AND A.fk_dgacasessionid = ? AND DC.fk_degreeid = ? 
                      AND DC.fk_semesterid = ? AND DC.fk_degreeyearid = ?
                    GROUP BY S.pk_sid, S.fullname, S.enrollmentno, S.AdmissionNo, D.originalRollNo, D.EncryptRoll, D.RollNumber
                    ORDER BY S.enrollmentno
                """
                params = [filters['college_id'], filters['session_id'], filters['degree_id'], filters['semester_id'], filters['year_id']]
                students = DB.fetch_all(query, params)
                
        elif action == 'ENCRYPT':
            student_ids = request.form.getlist('chk_student[]')
            prefix = filters['prefix']
            
            if not student_ids:
                flash("Please select students to encrypt roll numbers.", "warning")
            else:
                try:
                    # Create or find Master record
                    mst = DB.fetch_one("""
                        SELECT Pk_rollnoid FROM SMS_RollNumber_Mst
                        WHERE fk_collegeid = ? AND fk_sessionid = ? AND pk_semesterid = ? AND fk_degreeyearid = ?
                    """, [filters['college_id'], filters['session_id'], filters['semester_id'], filters['year_id']])
                    
                    if mst:
                        roll_mst_id = mst['Pk_rollnoid']
                    else:
                        pat = int(filters['rollno_pattern']) if str(filters['rollno_pattern']).isdigit() else 1
                        cut_val = int(filters['cut']) if str(filters['cut']).isdigit() else 0
                        ep_pat = int(filters['pattern']) if str(filters['pattern']).isdigit() else 1
                        enc_pref = filters['encrypt_prefix'] or prefix
                        DB.execute("""
                            INSERT INTO SMS_RollNumber_Mst 
                            (fk_collegeid, fk_exconfigid, fk_degreeyearid, prefix, pk_semesterid, fk_sessionid, pattern, cut, encryptpattern, ENCRYPTPREFIX)
                            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                        """, [filters['college_id'], filters['config_id'] or None, filters['year_id'], prefix, filters['semester_id'], filters['session_id'], pat, cut_val, ep_pat, enc_pref])
                        roll_mst_id = DB.fetch_scalar("SELECT @@IDENTITY")
                        
                    # Encrypt each student
                    for sid in student_ids:
                        stu = DB.fetch_one("SELECT enrollmentno, AdmissionNo FROM SMS_Student_Mst WHERE pk_sid = ?", [sid])
                        orig_roll = stu['enrollmentno'] or stu['AdmissionNo'] or str(sid)
                        # Generate unique dummy number
                        dummy_num = f"{prefix}-{random.randint(10000, 99999)}"
                        
                        exists = DB.fetch_one("SELECT pk_rollnodtlid FROM SMS_RollNumber_Dtl WHERE fk_sturegid = ? AND fk_RollNoid = ?", [sid, roll_mst_id])
                        if exists:
                            DB.execute("UPDATE SMS_RollNumber_Dtl SET originalRollNo = ?, EncryptRoll = ? WHERE pk_rollnodtlid = ?", [orig_roll, dummy_num, exists['pk_rollnodtlid']])
                        else:
                            DB.execute("INSERT INTO SMS_RollNumber_Dtl (fk_RollNoid, fk_sturegid, RollNumber, originalRollNo, EncryptRoll) VALUES (?, ?, ?, ?, ?)", [roll_mst_id, sid, random.randint(100, 999), orig_roll, dummy_num])
                    
                    flash(f"Successfully generated secret dummy roll numbers for {len(student_ids)} student(s).", "success")
                except Exception as e:
                    flash(f"Error encrypting roll numbers: {str(e)}", "danger")

    return render_template('examination/rollno_encryption.html',
                           lookups=lookups,
                           filters=filters,
                           students=students)
