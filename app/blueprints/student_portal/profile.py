from flask import render_template, session, redirect, url_for, flash
from app.blueprints.student_portal import student_portal_bp, student_login_required
from app.db import DB


@student_portal_bp.route('/profile')
@student_login_required
def profile():
    student_id = session.get('student_id')

    query = '''
        SELECT S.*,
               ISNULL(LTRIM(RTRIM(SAL.salutation)), '') AS salutation_txt,
               LTRIM(RTRIM(ISNULL(C.collegename, '')))
                 + CASE WHEN ISNULL(LTRIM(RTRIM(C.collegecode)), '') <> '' THEN ' ( ' + LTRIM(RTRIM(C.collegecode)) + ' )' ELSE '' END AS collegename,
               LTRIM(RTRIM(ISNULL(D.degreename, ''))) AS degreename,
               LTRIM(RTRIM(ISNULL(B.branchname, ''))) AS branchname,
               LTRIM(RTRIM(ISNULL(SM.semester_roman, ''))) AS current_semester,
               LTRIM(RTRIM(ISNULL(ADMSESS.sessionname, ''))) AS admitted_session,
               LTRIM(RTRIM(ISNULL(DY.degreeyear_char, ''))) AS current_year,
               LTRIM(RTRIM(ISNULL(SEAT.seatype, ''))) AS seat_type,
               LTRIM(RTRIM(ISNULL(CAT.category, ''))) AS category_name,
               LTRIM(RTRIM(ISNULL(NAT.nationality, ''))) AS nationality_name,
               LTRIM(RTRIM(ISNULL(REL.religiontype, ''))) AS religion_name,
               LTRIM(RTRIM(ISNULL(ST.Description, ''))) AS state_name,
               LTRIM(RTRIM(ISNULL(THB.name_of_batch, ''))) AS theory_batch_name,
               LTRIM(RTRIM(ISNULL(PRB.name_of_batch, ''))) AS practical_batch_name,
               COALESCE(
                   NULLIF(LTRIM(RTRIM(ISNULL(ESAL_PG.Salutation_Name, '') + ' ' + ISNULL(EMP_PG.empname, ''))), ''),
                   NULLIF(LTRIM(RTRIM(ISNULL(ESAL_UG.Salutation_Name, '') + ' ' + ISNULL(EMP_UG.empname, ''))), '')
               ) AS advisor_name,
               LTRIM(RTRIM(ISNULL(RANKMST.Rankname, ''))) AS quota_name,
               LTRIM(RTRIM(ISNULL(BLM.name, ''))) AS blood_group_name
        FROM SMS_Student_Mst S
        LEFT JOIN SMS_Salutation_Mst SAL ON S.fk_salutationid = SAL.pk_salutationid
        LEFT JOIN SMS_College_Mst C ON S.fk_collegeid = C.pk_collegeid
        LEFT JOIN SMS_Degree_Mst D ON S.fk_degreeid = D.pk_degreeid
        LEFT JOIN SMS_BranchMst B ON S.fk_branchid = B.pk_branchid
        LEFT JOIN SMS_DegreeCycle_Mst DC ON S.fk_degreecycleidcurrent = DC.pk_degreecycleid
        LEFT JOIN SMS_Semester_Mst SM ON DC.fk_semesterid = SM.pk_semesterid
        LEFT JOIN SMS_DegreeYear_Mst DY ON DC.fk_degreeyearid = DY.pk_degreeyearid
        LEFT JOIN SMS_AcademicSession_Mst ADMSESS ON S.fk_adm_session = ADMSESS.pk_sessionid
        LEFT JOIN SMS_SeatType_Mst SEAT ON S.fk_seattypeid = SEAT.pk_seatypeid
        LEFT JOIN SMS_Category_Mst CAT ON S.fk_catid = CAT.pk_catid
        LEFT JOIN SMS_RankMst RANKMST ON S.fk_rankid = RANKMST.pk_rankid
        LEFT JOIN SMS_Nationality_Mst NAT ON S.fk_nid = NAT.pk_nid
        LEFT JOIN Religion_Mst REL ON S.fk_religionid = REL.pk_religionid
        LEFT JOIN Common_State_mst ST ON S.fk_stateid = ST.pk_StateID
        LEFT JOIN SMS_Batch_Dtl THB ON S.fk_batchid_Th = THB.pk_batchdtl
        LEFT JOIN SMS_Batch_Dtl PRB ON S.fk_batchid_Pr = PRB.pk_batchdtl
        LEFT JOIN SMS_Advisory_Committee_Mst ACM ON S.pk_sid = ACM.fk_stid
        LEFT JOIN SMS_Advisory_Committee_Dtl ACD ON ACM.pk_adcid = ACD.fk_adcid AND ACD.fk_statusid = 1
        LEFT JOIN SAL_Employee_Mst EMP_PG ON ACD.fk_empid = EMP_PG.pk_empid
        LEFT JOIN SAL_Salutation_Mst ESAL_PG ON EMP_PG.fK_Salutation_ID = ESAL_PG.PK_Salutation_ID
        LEFT JOIN sms_AdvisoryStudentApproval ADV ON S.pk_sid = ADV.fk_sturegid AND ADV.fk_stid = 1 AND ADV.ApprovalStatus = 1
        LEFT JOIN SAL_Employee_Mst EMP_UG ON ADV.fk_empid = EMP_UG.pk_empid
        LEFT JOIN SAL_Salutation_Mst ESAL_UG ON EMP_UG.fK_Salutation_ID = ESAL_UG.PK_Salutation_ID
        LEFT JOIN SMS_blood_mst BLM ON S.B_Group = CAST(BLM.id AS NVARCHAR)
        WHERE S.pk_sid = ?
    '''
    student = DB.fetch_one(query, [student_id])
    if not student:
        flash('Student profile not found.', 'danger')
        return redirect(url_for('student_portal.dashboard'))

    # Tab 2: Qualification
    qualifications = DB.fetch_all('''
        SELECT examname, subject, yearofpassing, enrollmentno, addofinst, percentage, Bord_Univ
        FROM SMS_Stu_Quali_Dtl
        WHERE fk_sid = ?
        ORDER BY yearofpassing ASC
    ''', [student_id])

    # Tab 3: Certificate checklist (exact 60 distinct certificates from SMS_Certificate_Mst)
    submitted_rows = DB.fetch_all('''
        SELECT C.certificatename FROM SMS_Student_Certificate_Dtl D
        INNER JOIN SMS_Certificate_Mst C ON D.fk_cetificateid = C.pk_certificateid
        WHERE D.fk_sid = ?
        UNION
        SELECT C.certificatename FROM Sms_StudentCertificateUpload_Dtl U
        INNER JOIN SMS_Certificate_Mst C ON U.fk_certificateId = C.pk_certificateid
        WHERE U.fk_sid = ?
    ''', [student_id, student_id])
    submitted_names = {(r['certificatename'] or '').strip().lower() for r in submitted_rows}

    cert_master = DB.fetch_all('''
        SELECT LTRIM(RTRIM(certificatename)) AS name,
               MAX(CAST(ISNULL(isrequired, 0) AS INT)) AS is_req
        FROM SMS_Certificate_Mst
        WHERE ISNULL(LTRIM(RTRIM(certificatename)), '') <> ''
        GROUP BY LTRIM(RTRIM(certificatename))
        ORDER BY LTRIM(RTRIM(certificatename)) ASC
    ''')
    certificate_checklist = [
        {
            'label': f"{c['name']} (R)" if c['is_req'] else c['name'],
            'checked': c['name'].strip().lower() in submitted_names,
        }
        for c in cert_master
    ]

    # Tab 4: Achievement
    achievements = DB.fetch_all('''
        SELECT A.pk_activity,
               ISNULL(S.sessionname, '') AS session_name,
               ISNULL(CAST(A.fk_entitleid AS VARCHAR(30)), '') AS event_info,
               ISNULL(CAST(A.fk_prizeid AS VARCHAR(30)), '') AS prize_info
        FROM SMS_Student_Activity_Detail A
        LEFT JOIN SMS_AcademicSession_Mst S ON A.fk_curr_session = S.pk_sessionid
        WHERE A.fk_studentid = ?
        ORDER BY A.pk_activity DESC
    ''', [student_id])

    # Tab 5: Disciplianry
    disciplinary = DB.fetch_all('''
        SELECT P.pk_punid, ISNULL(CAST(P.fk_punishmentid AS VARCHAR(50)), '') AS punishment_info
        FROM SMS_StudentPunishment_Dtl P
        WHERE P.fk_sturegid = ?
        ORDER BY P.pk_punid DESC
    ''', [student_id])

    # Tab 6: BioData (SMS_StuBioData_DTL fallback to SMS_Student_Mst)
    biodata_row = DB.fetch_one("SELECT TOP 1 * FROM SMS_StuBioData_DTL WHERE fk_Sid = ? ORDER BY PK_BDid DESC", [student_id]) or {}
    schooling = DB.fetch_all("SELECT * FROM SMS_StudentSchooling_dtl WHERE Fk_Sturegid = ? ORDER BY 1", [student_id])
    siblings = DB.fetch_all("SELECT * FROM SMS_StudentSibling_dtl WHERE FK_Sturegid = ? ORDER BY 1", [student_id])
    preadm = DB.fetch_all("SELECT * FROM SMS_StudentPreAdmission_dtl WHERE FK_Sturegid = ? ORDER BY 1", [student_id])

    return render_template(
        'student_portal/profile.html',
        student=student,
        qualifications=qualifications,
        certificate_checklist=certificate_checklist,
        achievements=achievements,
        disciplinary=disciplinary,
        biodata=biodata_row,
        schooling=schooling,
        siblings=siblings,
        preadm=preadm,
    )
