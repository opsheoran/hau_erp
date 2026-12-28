from flask import render_template, session, redirect, url_for, flash, request
from app.blueprints.student_portal import student_portal_bp, student_login_required
from app.db import DB


def _bval(v):
    if v in (True, 1, '1', 'True', 'true', 'Y', 'Yes'):
        return True
    if v in (False, 0, '0', 'False', 'false', 'N', 'No'):
        return False
    return None


@student_portal_bp.route('/biodata', methods=['GET', 'POST'])
@student_login_required
def biodata():
    sid = session.get('student_id')
    student = DB.fetch_one("""
        SELECT S.*,
               LTRIM(RTRIM(ISNULL(C.collegename, '')))
                 + CASE WHEN ISNULL(LTRIM(RTRIM(C.collegecode)), '') <> '' THEN ' ( ' + LTRIM(RTRIM(C.collegecode)) + ' )' ELSE '' END AS college_disp,
               LTRIM(RTRIM(ISNULL(D.degreename, ''))) AS degreename,
               LTRIM(RTRIM(ISNULL(SS.sessionname, ''))) AS curr_session,
               LTRIM(RTRIM(ISNULL(ADMS.sessionname, ''))) AS adm_session,
               LTRIM(RTRIM(ISNULL(CAT.category, ''))) AS category_name,
               LTRIM(RTRIM(ISNULL(REL.religiontype, ''))) AS religion_name
        FROM SMS_Student_Mst S
        LEFT JOIN SMS_College_Mst C ON S.fk_collegeid = C.pk_collegeid
        LEFT JOIN SMS_Degree_Mst D ON S.fk_degreeid = D.pk_degreeid
        LEFT JOIN SMS_AcademicSession_Mst SS ON S.fk_curr_session = SS.pk_sessionid
        LEFT JOIN SMS_AcademicSession_Mst ADMS ON S.fk_adm_session = ADMS.pk_sessionid
        LEFT JOIN SMS_Category_Mst CAT ON S.fk_catid = CAT.pk_catid
        LEFT JOIN Religion_Mst REL ON S.fk_religionid = REL.pk_religionid
        WHERE S.pk_sid = ?
    """, [sid])
    if not student:
        flash('Student record not found.', 'danger')
        return redirect(url_for('student_portal.dashboard'))

    enr = (student.get('enrollmentno') or student.get('AdmissionNo') or '').strip()
    bd = DB.fetch_one("""
        SELECT TOP 1 * FROM SMS_StuBioData_DTL
        WHERE fk_Sid = ? OR LTRIM(RTRIM(ISNULL(AdmissionNo, ''))) = ?
        ORDER BY PK_BDid DESC
    """, [sid, enr])

    if request.method == 'POST':
        step = request.form.get('step', '1')
        if not (bd and bd.get('PK_BDid')):
            # Create initial biodata record for newly admitted students
            DB.execute("""
                INSERT INTO SMS_StuBioData_DTL (fk_Sid, AdmissionNo, FullName, Submitstatus)
                VALUES (?, ?, ?, 0)
            """, [sid, enr, (student.get('fullname') or '').strip()])
            bd = DB.fetch_one(
                "SELECT TOP 1 * FROM SMS_StuBioData_DTL WHERE fk_Sid = ? ORDER BY PK_BDid DESC",
                [sid],
            )
        if bd and bd.get('PK_BDid'):
            bdid = bd['PK_BDid']
            if step == '1':
                DB.execute("""
                    UPDATE SMS_StuBioData_DTL
                    SET fk_salutationid = ?, FK_occuidF = ?, OccuAddressF = ?, FK_EduQuaid = ?,
                        FK_occuidM = ?, OccuAddressM = ?, MotherQual = ?, FamilyAnnualIncome = ?
                    WHERE PK_BDid = ?
                """, [
                    request.form.get('salutation_id') or None,
                    request.form.get('f_occu') or None,
                    (request.form.get('f_occu_addr') or '').strip(),
                    request.form.get('f_qual') or None,
                    request.form.get('m_occu') or None,
                    (request.form.get('m_occu_addr') or '').strip(),
                    (request.form.get('m_qual') or '').strip() or None,
                    (request.form.get('annual_income') or '').strip(),
                    bdid,
                ])
                flash('Biodata Step 1 saved successfully.', 'success')
            elif step == '2':
                DB.execute("""
                    UPDATE SMS_StuBioData_DTL
                    SET Cast = ?, AdharNo = ?, Telephoneno = ?, CorrPhoneno = ?,
                        EmailID = ?, PContactNoLandline = ?, CorrAddress = ?, PerAddress = ?,
                        PAddressType = ?, CriminalCase = ?
                    WHERE PK_BDid = ?
                """, [
                    (request.form.get('caste') or '').strip(),
                    (request.form.get('adhar') or '').strip(),
                    (request.form.get('tel_resi') or '').strip(),
                    (request.form.get('corr_phone') or '').strip(),
                    (request.form.get('email') or '').strip(),
                    (request.form.get('landline') or '').strip(),
                    (request.form.get('corr_addr') or '').strip(),
                    (request.form.get('per_addr') or '').strip(),
                    request.form.get('addr_type') or None,
                    1 if request.form.get('criminal_case') == '1' else 0,
                    bdid,
                ])
                flash('Student Basic Details saved successfully.', 'success')
            elif step == '3':
                DB.execute("""
                    UPDATE SMS_StuBioData_DTL
                    SET MembersInGovJob = ?, StartAgeSchooling = ?, IsFamilyJoint = ?,
                        IsBPL = ?, HaveLand = ?, HouseDisc = ?, Hobbies = ?,
                        PetOwnedDisc = ?, WhyOptVS = ?
                    WHERE PK_BDid = ?
                """, [
                    request.form.get('govt_job_cnt') or None,
                    request.form.get('start_school_age') or None,
                    1 if request.form.get('family_type') == 'Joint' else (0 if request.form.get('family_type') == 'Nuclear' else None),
                    1 if request.form.get('bpl_apl') == 'BPL' else (0 if request.form.get('bpl_apl') == 'APL' else None),
                    1 if request.form.get('have_land') == '1' else 0,
                    request.form.get('house_type') or None,
                    (request.form.get('hobbies') or '').strip(),
                    (request.form.get('pets') or '').strip(),
                    (request.form.get('why_opt') or '').strip(),
                    bdid,
                ])
                flash('Sibling & Family Details saved successfully.', 'success')
            elif step == '4':
                is_sub = 1 if request.form.get('action') == 'SUBMIT' else (bd.get('Submitstatus') or 0)
                DB.execute("""
                    UPDATE SMS_StuBioData_DTL
                    SET ParticipatioInsports = ?, HavePassport = ?, ReadNewsPaper = ?, NewsPaperDtl = ?,
                        IsVisitedAbroad = ?, IsStayingAbroad = ?, DidCoaching = ?, HavePCLaptop = ?,
                        IntendAfterDegree = ?, IsLandPossess = ?, HaveNetconnection = ?,
                        TwoMjrLineIntCom = ?, HaveVehicle = ?, fk_vehicle = ?, VehicleDtl = ?,
                        Submitstatus = ?
                    WHERE PK_BDid = ?
                """, [
                    1 if request.form.get('sports') == '1' else 0,
                    1 if request.form.get('passport') == '1' else 0,
                    1 if request.form.get('newspaper') == '1' else 0,
                    (request.form.get('newspaper_dtl') or '').strip(),
                    1 if request.form.get('abroad') == '1' else 0,
                    1 if request.form.get('stay_abroad') == '1' else 0,
                    1 if request.form.get('coaching') == '1' else 0,
                    1 if request.form.get('laptop') == '1' else 0,
                    (request.form.get('intend_after') or '').strip(),
                    1 if request.form.get('land_own') == '1' else 0,
                    1 if request.form.get('net_conn') == '1' else 0,
                    (request.form.get('net_lines') or '').strip(),
                    1 if request.form.get('vehicle') == '1' else 0,
                    request.form.get('vehicle_type') or None,
                    (request.form.get('vehicle_dtl') or '').strip(),
                    is_sub,
                    bdid,
                ])
                flash('Biodata submitted successfully!' if request.form.get('action') == 'SUBMIT' else 'Biodata Step 4 saved successfully.', 'success')
        return redirect(url_for('student_portal.biodata', step=step))

    active_step = request.args.get('step', '1')
    bdid = bd['PK_BDid'] if bd else 0

    salutations = DB.fetch_all("SELECT pk_salutationid AS id, LTRIM(RTRIM(salutation)) AS name FROM SMS_Salutation_Mst ORDER BY pk_salutationid")
    occupations = DB.fetch_all("SELECT PK_occuid AS id, LTRIM(RTRIM(Discription)) AS name FROM SMS_Occupation_MST ORDER BY PK_occuid")
    edu_quals = DB.fetch_all("SELECT Pk_EduQuaid AS id, LTRIM(RTRIM(Discription)) AS name FROM SMS_EducationalQualification_MST ORDER BY displayorder, Pk_EduQuaid")
    school_types = DB.fetch_all("SELECT PK_schooltypeid AS id, LTRIM(RTRIM(SchoolType)) AS name FROM SMS_SchoolingType_Mst ORDER BY PK_schooltypeid")
    vehicles = DB.fetch_all("SELECT Pk_vehicle AS id, LTRIM(RTRIM(Type)) AS name FROM SMS_Vehicle_Detail ORDER BY Pk_vehicle")
    degrees = DB.fetch_all("SELECT pk_degreeid AS id, LTRIM(RTRIM(degreename)) AS name FROM SMS_Degree_Mst WHERE degreename NOT LIKE '%---%' ORDER BY degreename")

    siblings = []
    if bdid:
        siblings = DB.fetch_all("""
            SELECT S.*,
                   CASE S.fk_siblingid WHEN 1 THEN 'Brother' WHEN 2 THEN 'Sister' ELSE 'Sibling' END AS sib_rel,
                   ISNULL(ST1.SchoolType, '') AS school_type_name,
                   ISNULL(ST2.SchoolType, '') AS comp_edu_name,
                   ISNULL(O.Discription, '') AS occu_name
            FROM SMS_sibling_dtl S
            LEFT JOIN SMS_SchoolingType_Mst ST1 ON S.fk_Edutypeid = ST1.PK_schooltypeid
            LEFT JOIN SMS_SchoolingType_Mst ST2 ON S.fk_complitededucation = ST2.PK_schooltypeid
            LEFT JOIN SMS_Occupation_MST O ON S.fK_occuid = O.PK_occuid
            WHERE S.FK_BDid = ?
        """, [bdid])

    ug_mst = DB.fetch_one("""
        SELECT TOP 1 U.*, D.degreename AS prev_deg_name
        FROM SMS_UndergradDetail_Mst U
        LEFT JOIN SMS_Degree_Mst D ON U.fk_degreeid = D.pk_degreeid
        WHERE U.fk_sid = ? OR (? > 0 AND U.fk_Bdid = ?)
        ORDER BY U.pk_unid DESC
    """, [sid, bdid, bdid]) or {}

    ug_courses = DB.fetch_all("""
        SELECT U.Pk_unid,
               COALESCE(LTRIM(RTRIM(C.coursename)) + ' - [' + LTRIM(RTRIM(C.coursecode)) + ']', ISNULL(U.coursename, '')) AS course_disp,
               ISNULL(UPPER(CT.coursetype), '') AS ctype_disp,
               U.crtheory, U.crpractical,
               CASE WHEN LTRIM(RTRIM(ISNULL(U.isgrade, ''))) = '1' THEN 'S' ELSE LTRIM(RTRIM(ISNULL(U.isgrade, ''))) END AS grade_disp,
               ISNULL(U.marks, '') AS marks
        FROM SMS_UnderGradDetail_dtl U
        LEFT JOIN SMS_Course_Mst C ON U.fk_courseid = C.pk_courseid
        LEFT JOIN SMS_CourseType_Mst CT ON U.fk_coursetypeid = CT.pk_coursetypeid
        WHERE U.fk_sid = ? OR (? > 0 AND U.fk_Bdid = ?)
        ORDER BY U.Pk_unid ASC
    """, [sid, bdid, bdid])

    return render_template(
        'student_portal/biodata.html',
        student=student,
        bd=bd or {},
        active_step=active_step,
        salutations=salutations,
        occupations=occupations,
        edu_quals=edu_quals,
        school_types=school_types,
        vehicles=vehicles,
        degrees=degrees,
        siblings=siblings,
        ug_mst=ug_mst,
        ug_courses=ug_courses,
    )
