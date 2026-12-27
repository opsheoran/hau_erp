"""
Extended Employee Portal Models (HRMS, Poll, Learning Management, SAR).
All queries use 100% parameterized SQL (OWASP A03) and strict emp_id scoping (OWASP A01).
"""
from datetime import datetime
from app.db import DB
from app.security import (
    safe_str,
    safe_float,
    safe_int,
    safe_date_iso,
    date_id_15,
    next_prefixed_id,
)


class PortalExtModel:
    # ==========================================================================
    # HRMS: PHOTO, DOCUMENTS, QUALIFICATIONS, SERVICE BOOK, ABROAD VISITS
    # ==========================================================================

    @staticmethod
    def get_employee_photo_blob(emp_id):
        if not emp_id:
            return None
        return DB.fetch_one("""
            SELECT TOP 1 attachment, contenttype, filename
            FROM SAL_EmployeeDocument_Details
            WHERE fk_empid = ? AND fk_doccatid = 1 AND attachment IS NOT NULL
            ORDER BY dated DESC
        """, [emp_id])

    @staticmethod
    def get_employee_documents(emp_id):
        return DB.fetch_all("""
            SELECT
                D.pk_empdocid, D.fk_doccatid,
                ISNULL(C.description, 'Document') as category_name,
                D.att_designation, D.filename, D.contenttype,
                CASE WHEN D.attachment IS NOT NULL THEN 1 ELSE 0 END as has_blob,
                CONVERT(varchar, D.dated, 103) as upload_date,
                D.isactive
            FROM SAL_EmployeeDocument_Details D
            LEFT JOIN SAL_EmployeeDocumentCategory_Mst C ON D.fk_doccatid = C.pk_doccatid
            WHERE D.fk_empid = ?
            ORDER BY D.dated DESC, D.pk_empdocid DESC
        """, [emp_id])

    @staticmethod
    def get_employee_document_blob(doc_id, emp_id):
        return DB.fetch_one("""
            SELECT pk_empdocid, fk_empid, filename, contenttype, attachment
            FROM SAL_EmployeeDocument_Details
            WHERE pk_empdocid = ? AND fk_empid = ?
        """, [doc_id, emp_id])

    @staticmethod
    def get_qualifications(emp_id):
        return DB.fetch_all("""
            SELECT
                pk_qualiid, exampassed, examiningbody, subject, specilization,
                division, marksobtained, percentage, inservice, istechnical,
                fk_finid, filename
            FROM SAL_EmployeeQualification_Details
            WHERE fk_empid = ?
            ORDER BY pk_qualiid DESC
        """, [emp_id])

    @staticmethod
    def save_qualification(form, emp_id, user_id):
        exam = safe_str(form.get('exampassed'), 150)
        body = safe_str(form.get('examiningbody'), 150)
        subj = safe_str(form.get('subject'), 150)
        if not exam or not body or not subj:
            raise ValueError("Exam Passed, Examining Body, and Subject are required.")
        spec = safe_str(form.get('specilization'), 150)
        div = safe_str(form.get('division'), 50)
        marks = safe_float(form.get('marksobtained'), 0.0, 0.0, 100000.0)
        pct = safe_float(form.get('percentage'), 0.0, 0.0, 100.0)
        inservice = 1 if form.get('inservice') in ('1', 'on', 'Y', 'true') else 0
        istech = 1 if form.get('istechnical') in ('1', 'on', 'Y', 'true') else 0
        d_id = date_id_15()
        new_pk = next_prefixed_id('SAL_EmployeeQualification_Details', 'pk_qualiid', 'EQ-')
        return DB.execute("""
            INSERT INTO SAL_EmployeeQualification_Details (
                pk_qualiid, fk_empid, exampassed, examiningbody, subject, specilization,
                division, marksobtained, percentage, inservice, istechnical,
                fk_insUserID, fk_updUserID, fk_insDateID, fk_updDateID
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """, [new_pk, emp_id, exam, body, subj, spec, div, marks, pct, inservice, istech, user_id, user_id, d_id, d_id])

    @staticmethod
    def get_service_book_data(emp_id):
        from app.models.hrms import EmployeePortalModel
        profile = EmployeePortalModel.get_full_profile(emp_id)

        first_appt = DB.fetch_all("""
            SELECT
                ISNULL(PromotionTittle, 'First Appointment') as title,
                OrdeNo as OrderNo, NewDesignation as Designation,
                NewDepartment as Department, NewDDO as DDO,
                NewBasic as BasicPay, NewPayScale as PayScale, JoiningTime,
                CONVERT(varchar, DateofAppointment, 103) as appt_date,
                CONVERT(varchar, DateofJoinning, 103) as join_date,
                CONVERT(varchar, ProbationCompleted, 103) as prob_date,
                Remarks as remarks
            FROM sal_emp_promotion_increment_payrevision_detail
            WHERE fk_empid = ? AND LTRIM(RTRIM(Status)) = 'F'
            ORDER BY DateofJoinning ASC, pk_proincid ASC
        """, [emp_id])
        if not first_appt:
            first_appt = DB.fetch_all("""
                SELECT
                    ISNULL(NULLIF(LTRIM(RTRIM(FA.title)), ''), 'First Appointment') as title,
                    ISNULL(O.OrderNo, '') as OrderNo,
                    ISNULL(DS.designation, '') as Designation,
                    ISNULL(DP.description, '') as Department,
                    ISNULL(DDO.Description, '') as DDO,
                    NULL as BasicPay,
                    '' as PayScale,
                    ISNULL(O.AppointmentTime, '') as JoiningTime,
                    CONVERT(varchar, O.dateofappointment, 103) as appt_date,
                    CONVERT(varchar, O.dateofjoining, 103) as join_date,
                    CONVERT(varchar, O.dateOfConfirmation, 103) as prob_date,
                    ISNULL(NULLIF(LTRIM(RTRIM(FA.remarks)), ''), FA.description) as remarks
                FROM SAL_FirstAppointment_Details FA
                LEFT JOIN SAL_EmployeeOther_Details O ON FA.fk_empid = O.fk_empid
                LEFT JOIN SAL_Designation_Mst DS ON O.fk_desgid_j = DS.pk_desgid
                LEFT JOIN SAL_Employee_Mst E ON FA.fk_empid = E.pk_empid
                LEFT JOIN Department_Mst DP ON E.fk_deptid = DP.pk_deptid
                LEFT JOIN DDO_Mst DDO ON COALESCE(O.fk_ddoid_j, O.joiningddo, E.fk_ddoid) = DDO.pk_ddoid
                WHERE FA.fk_empid = ?
                ORDER BY FA.pk_appointmentid ASC
            """, [emp_id])

        status_labels = {
            'I': 'Annual Increment', 'A': 'ACP', 'V': 'Pay Revision', 'P': 'Promotion',
            'H': 'Higher Grade', 'T': 'Transfer', 'D': 'PhD Increment', 'N': 'New CAS',
            'O': 'Old CAS', 'R': 'Termination', 'S': 'Suspended', 'U': 'Deputation',
            'PP': 'Personal Pay', 'AI': 'Additional Increment', 'RC': 'Re-cast',
            'RV': 'Reversion', 'S2': 'Stage - II', 'S3': 'Stage - III',
            'RD': 'Redesignation', 'CC': 'Change Cadre', 'AD': 'Adjusted',
        }
        inc_rows = DB.fetch_all("""
            SELECT pk_proincid,
                   DateofPromotion as eff_date,
                   DateofPromotionOther as order_date,
                   OrdeNo as order_no,
                   LTRIM(RTRIM(Status)) as status_code,
                   ISNULL(OldDDO, '') as old_ddo, ISNULL(NewDDO, '') as new_ddo,
                   ISNULL(OldDepartment, '') as old_dept, ISNULL(NewDepartment, '') as new_dept,
                   ISNULL(OldDesignation, '') as old_desig, ISNULL(NewDesignation, '') as new_desig,
                   ISNULL(PreviousPayScale, '') as old_scale, ISNULL(NewPayScale, '') as new_scale,
                   ISNULL(OldBasic, '') as old_basic, ISNULL(NewBasic, '') as new_basic,
                   ISNULL(GradePay_GP, '') as old_gp, ISNULL(NewGradePay_GP, '') as new_gp,
                   ISNULL(Remarks, '') as remarks
            FROM sal_emp_promotion_increment_payrevision_detail
            WHERE fk_empid = ? AND LTRIM(RTRIM(ISNULL(Status, ''))) <> 'F'
            ORDER BY pk_proincid ASC
        """, [emp_id])
        for r in inc_rows:
            r['status_label'] = status_labels.get((r.get('status_code') or '').upper(), r.get('status_code') or '-')

        promotions = DB.fetch_all("""
            SELECT TOP 100
                P.promotioncode,
                CONVERT(varchar, P.dated, 103) as order_date,
                CONVERT(varchar, P.dateofjoining, 103) as join_date,
                D1.designation as old_desig, D2.designation as new_desig,
                DP1.description as old_dept, DP2.description as new_dept,
                P.earlierbasic, P.newbasic, P.earliergradepay, P.newgradepay,
                P.levelname, P.cellnumber,
                LTRIM(RTRIM(P.ptstatus)) as ptstatus, P.title, P.remarks
            FROM SAL_EmpPromotion_Details P
            LEFT JOIN SAL_Designation_Mst D1 ON P.fk_desgid = D1.pk_desgid
            LEFT JOIN SAL_Designation_Mst D2 ON P.fk_newdesgid = D2.pk_desgid
            LEFT JOIN Department_Mst DP1 ON P.fk_deptid = DP1.pk_deptid
            LEFT JOIN Department_Mst DP2 ON P.fk_newdeptid = DP2.pk_deptid
            WHERE P.fk_empid = ?
            ORDER BY P.dated ASC, P.pk_pid ASC
        """, [emp_id])
        for r in promotions:
            r['status_label'] = status_labels.get((r.get('ptstatus') or '').upper(), r.get('title') or r.get('ptstatus') or '-')

        verifications = DB.fetch_all("""
            SELECT TOP 100
                CONVERT(varchar, datefrom, 103) as from_date,
                CONVERT(varchar, dateto, 103) as to_date,
                payscalewithoffice, allowances, remarks
            FROM SAL_EmployeeServiceVerification_Details
            WHERE fk_empid = ?
            ORDER BY datefrom ASC
        """, [emp_id])

        family = DB.fetch_all("""
            SELECT F.membername,
                   COALESCE(NULLIF(LTRIM(RTRIM(R.Relation_name)), ''), F.relation, '') as relation,
                   CONVERT(varchar, F.dob, 103) as dob_fmt,
                   F.FMstatus, F.Remarks
            FROM SAL_EmployeeFamily_Details F
            LEFT JOIN Relation_MST R ON F.fk_relid = R.Pk_Relid
            WHERE F.fk_empid = ?
            ORDER BY F.pk_familyid
        """, [emp_id])

        qualifications = PortalExtModel.get_qualifications(emp_id)
        dept_exams = DB.fetch_all("""
            SELECT E.examname, E.rollno, E.subject, E.passingyear, E.OrderNo, E.Status, E.remarks,
                   ISNULL(ET.ExamType, '') as exam_type
            FROM SAL_EmployeeDepartmentalExam_Details E
            LEFT JOIN SAL_ExamType_Mst ET ON E.FK_EType_Id = ET.PK_EType_Id
            WHERE E.fk_empid = ?
            ORDER BY E.passingyear ASC
        """, [emp_id])

        earned_leave = DB.fetch_all("""
            SELECT sno_for_emp,
                   CONVERT(varchar, dutyfrom_date, 103) as duty_from,
                   CONVERT(varchar, dytyto_date, 103) as duty_to,
                   COALESCE(dutydays, totaldays, 0) as duty_days,
                   ISNULL(el_earned, 0) as el_earned,
                   ISNULL(el_total, 0) as el_total,
                   CONVERT(varchar, leavefrom_date, 103) as leave_from,
                   CONVERT(varchar, leaveto_date, 103) as leave_to,
                   ISNULL(leave_days, 0) as leave_days,
                   ISNULL(el_balance, 0) as el_balance
            FROM SAL_EarnedLeave_Details
            WHERE fk_empid = ?
            ORDER BY ISNULL(sno_for_emp, pk_elid) ASC
        """, [emp_id])

        ltc_hist = DB.fetch_all("""
            SELECT pk_ltcid, fromdate, todate, ISNULL(PaidAmount, 0) as paid_amount, remarks
            FROM SAL_LTC_Detail
            WHERE fk_empid = ?
            ORDER BY pk_ltcid ASC
        """, [emp_id])

        previous_jobs = DB.fetch_all("""
            SELECT location, desg, grade, pdepartment,
                   CONVERT(varchar, fromdate, 103) as from_date,
                   CONVERT(varchar, todate, 103) as to_date,
                   ISNULL(basicpay, 0) as basicpay, reasonsforLeavingJob
            FROM SAL_EmployeePreviousJob_Details
            WHERE fk_empid = ?
            ORDER BY fromdate ASC
        """, [emp_id])

        trainings = DB.fetch_all("""
            SELECT T.description, T.venue, T.TrainingType, T.torganizationdtl, T.remarks,
                   CONVERT(varchar, T.fromdate, 103) as from_date,
                   CONVERT(varchar, T.todate, 103) as to_date,
                   ISNULL(FS.FName, '') as sponsor
            FROM SAL_EmployeeTraining_Details T
            LEFT JOIN SAL_FundSponsor_Mst FS ON T.FK_FSponsor_Id = FS.PK_FSponsor_Id
            WHERE T.fk_empid = ?
            ORDER BY T.fromdate ASC
        """, [emp_id])

        foreign_visits = DB.fetch_all("""
            SELECT V.description, V.location, V.fvisitremarks as remarks,
                   CONVERT(varchar, V.fromdate, 103) as from_date,
                   CONVERT(varchar, V.todate, 103) as to_date,
                   ISNULL(FS.FName, '') as sponsor
            FROM SAL_EmployeeForeignVisit_Details V
            LEFT JOIN SAL_FundSponsor_Mst FS ON V.FK_FSponsor_Id = FS.PK_FSponsor_Id
            WHERE V.fk_empid = ?
            ORDER BY V.fromdate ASC
        """, [emp_id])

        awards = PortalExtModel.get_employee_awards(emp_id)

        disciplinary = DB.fetch_all("""
            SELECT CONVERT(varchar, dated, 103) as dated_fmt,
                   discaction, OrderNo, ActionTypes, remarks
            FROM EST_Disciplinary_Action_Details
            WHERE fk_empid = ? AND ISNULL(IsDeleted, 0) = 0
            ORDER BY dated ASC
        """, [emp_id])

        return {
            'profile': profile,
            'first_appt': first_appt,
            'increments_history': inc_rows,
            'promotions': promotions,
            'verifications': verifications,
            'family': family,
            'nominees': (profile or {}).get('nominees') or [],
            'qualifications': qualifications,
            'dept_exams': dept_exams,
            'earned_leave': earned_leave,
            'ltc': ltc_hist,
            'previous_jobs': previous_jobs,
            'trainings': trainings,
            'foreign_visits': foreign_visits,
            'awards': awards,
            'disciplinary': disciplinary,
        }

    @staticmethod
    def get_abroad_visits(emp_id):
        visits_new = DB.fetch_all("""
            SELECT pk_visit_id as id, visit_type, address,
                   CONVERT(varchar, fromdate, 103) as from_date,
                   CONVERT(varchar, todate, 103) as to_date,
                   ISNULL(Status, 'Submitted') as status,
                   VisitRemarks as remarks, filename
            FROM EMP_Abroad_Visit_Details
            WHERE fk_empid = ?
            ORDER BY fromdate DESC
        """, [emp_id])
        visits_old = DB.fetch_all("""
            SELECT pk_visitid as id, description as visit_type, location as address,
                   CONVERT(varchar, fromdate, 103) as from_date,
                   CONVERT(varchar, todate, 103) as to_date,
                   'Recorded' as status, fvisitremarks as remarks, '' as filename
            FROM SAL_EmployeeForeignVisit_Details
            WHERE fk_empid = ?
            ORDER BY fromdate DESC
        """, [emp_id])
        return visits_new + visits_old

    @staticmethod
    def save_abroad_visit(form, emp_id):
        fdate = safe_date_iso(form.get('fromdate'))
        tdate = safe_date_iso(form.get('todate'))
        vtype = safe_str(form.get('visit_type'), 100)
        addr = safe_str(form.get('address'), 250)
        remarks = safe_str(form.get('remarks'), 500)
        if not fdate or not tdate or not vtype:
            raise ValueError("From Date, To Date, and Visit Type are required.")
        if tdate < fdate:
            raise ValueError("To Date cannot be earlier than From Date.")
        return DB.execute("""
            INSERT INTO EMP_Abroad_Visit_Details (
                fk_empid, fromdate, todate, visit_type, address, Status, VisitRemarks
            ) VALUES (?, ?, ?, ?, ?, 'Pending', ?)
        """, [emp_id, fdate, tdate, vtype, addr, remarks])

    # ==========================================================================
    # HRMS: LTC, TA BILL, AWARDS, INSURANCE, MEMOS, TASKS, ALERTS, INVESTMENTS
    # ==========================================================================

    @staticmethod
    def get_ltc_blocks():
        return DB.fetch_all("""
            SELECT Pk_blockid as id, FromYear, ToYear, description, active
            FROM SAL_LTCBlock_Mst
            ORDER BY FromYear DESC
        """)

    @staticmethod
    def get_ltc_applications(emp_id):
        return DB.fetch_all("""
            SELECT
                A.Pk_applyid, A.fk_blockid,
                ISNULL(B.description, CAST(B.FromYear AS varchar) + '-' + CAST(B.ToYear AS varchar)) as block_name,
                CONVERT(varchar, A.dated, 103) as apply_date,
                A.fk_monthid, A.fk_yearid,
                CASE WHEN A.isspouse_working = 'Y' THEN 'Yes' ELSE 'No' END as spouse_working,
                A.sendTo, A.filename
            FROM SAL_LTCApply_Mst A
            LEFT JOIN SAL_LTCBlock_Mst B ON A.fk_blockid = B.Pk_blockid
            WHERE A.fk_empid = ?
            ORDER BY A.dated DESC
        """, [emp_id])

    @staticmethod
    def get_ltc_history(emp_id):
        return DB.fetch_all("""
            SELECT pk_ltcid, fromdate, todate, ISNULL(PaidAmount, 0) as paid_amount, remarks
            FROM SAL_LTC_Detail
            WHERE fk_empid = ?
            ORDER BY pk_ltcid DESC
        """, [emp_id])

    @staticmethod
    def save_ltc_application(form, emp_id):
        edit_id = safe_int(form.get('edit_id'), 0, 1, 99999999)
        block_id = safe_int(form.get('block_id'), 0, 1, 9999)
        month_id = safe_int(form.get('month_id'), datetime.now().month, 1, 12)
        year_id = safe_int(form.get('year_id'), datetime.now().year, 1985, 2100)
        spouse = 'Y' if form.get('isspouse_working') == 'Y' else 'N'
        send_to = safe_str(form.get('send_to'), 50)
        if not block_id:
            raise ValueError("Please select an LTC Block Year.")
        if edit_id:
            return DB.execute("""
                UPDATE SAL_LTCApply_Mst
                SET fk_blockid = ?, fk_monthid = ?, fk_yearid = ?, isspouse_working = ?
                WHERE Pk_applyid = ? AND fk_empid = ?
            """, [block_id, month_id, year_id, spouse, edit_id, emp_id])
        emp = DB.fetch_one(
            "SELECT fk_ddoid, fk_locid, fk_deptid, fk_desgid FROM SAL_Employee_Mst WHERE pk_empid = ?",
            [emp_id]
        ) or {}
        return DB.execute("""
            INSERT INTO SAL_LTCApply_Mst (
                fk_blockid, fk_empid, dated, fk_monthid, fk_yearid,
                fk_ddoid, fk_locid, fk_deptid, fk_desigid,
                isspouse_working, sendTo
            ) VALUES (?, ?, GETDATE(), ?, ?, ?, ?, ?, ?, ?, ?)
        """, [
            block_id, emp_id, month_id, year_id,
            emp.get('fk_ddoid'), emp.get('fk_locid'), emp.get('fk_deptid'), emp.get('fk_desgid'),
            spouse, send_to
        ])

    @staticmethod
    def get_employee_awards(emp_id):
        return DB.fetch_all("""
            SELECT pk_awardid, CONVERT(varchar, dated, 103) as award_date,
                   description, awardfrom, ISNULL(amount, 0) as amount, awardremarks
            FROM SAL_EmployeeAward_Details
            WHERE fk_empid = ?
            ORDER BY dated DESC
        """, [emp_id])

    @staticmethod
    def get_insurance_transactions(emp_id):
        return DB.fetch_all("""
            SELECT
                I.pk_insid, I.inscode, I.manualInscode,
                ISNULL(H.description, 'Insurance') as head_name,
                CONVERT(varchar, I.dated, 103) as start_date,
                CONVERT(varchar, I.LastInsDate, 103) as last_date,
                I.InsuranceDetails,
                ISNULL(I.monthlyInstalment, 0) as monthly_inst,
                ISNULL(I.totalcontribution, 0) as total_contrib,
                ISNULL(I.TotInstalment, 0) as total_inst,
                I.remarks
            FROM SAL_InsuranceTransaction_Details I
            LEFT JOIN SAL_Head_Mst H ON I.fk_headid = H.pk_headid
            WHERE I.fk_empid = ?
            ORDER BY I.dated DESC
        """, [emp_id])

    @staticmethod
    def get_employee_memos(emp_id):
        return DB.fetch_all("""
            SELECT pk_issueid, memono,
                   CONVERT(varchar, issuedate, 103) as issue_date,
                   CONVERT(varchar, returndate, 103) as return_date,
                   issueauthority, subject, filename, remarks
            FROM SAL_EmployeeMemo_Details
            WHERE fk_empid = ?
            ORDER BY issuedate DESC
        """, [emp_id])

    @staticmethod
    def get_employee_tasks(emp_id):
        return DB.fetch_all("""
            SELECT
                T.pk_tasklistid, T.tasktitle, T.taskdetail,
                CONVERT(varchar, T.startdate, 103) as start_date,
                CONVERT(varchar, T.enddate, 103) as end_date,
                T.priority, ISNULL(T.status, 'Pending') as status,
                T.remarks,
                EBY.empname as assigned_by,
                ETO.empname as assigned_to,
                T.empidby, T.empidto
            FROM SAL_EmployeeTask_Details T
            LEFT JOIN SAL_Employee_Mst EBY ON T.empidby = EBY.pk_empid
            LEFT JOIN SAL_Employee_Mst ETO ON T.empidto = ETO.pk_empid
            WHERE T.empidto = ? OR T.empidby = ?
            ORDER BY T.createdate DESC, T.pk_tasklistid DESC
        """, [emp_id, emp_id])

    @staticmethod
    def save_task(form, emp_id, user_id):
        title = safe_str(form.get('tasktitle'), 150)
        detail = safe_str(form.get('taskdetail'), 500)
        sdate = safe_date_iso(form.get('startdate')) or datetime.now().strftime('%Y-%m-%d')
        edate = safe_date_iso(form.get('enddate')) or sdate
        prio = safe_str(form.get('priority'), 1).upper()
        if prio not in ('H', 'M', 'L'):
            prio = 'M'
        if not title:
            raise ValueError("Task title is required.")
        return DB.execute("""
            INSERT INTO SAL_EmployeeTask_Details (
                empidby, empidto, taskdetail, tasktitle, startdate, enddate,
                priority, status, updatedate, remarks, fk_insUserID, fk_updUserID, createdate
            ) VALUES (?, ?, ?, ?, ?, ?, ?, 'Pending', GETDATE(), ?, ?, ?, GETDATE())
        """, [emp_id, emp_id, detail, title, sdate, edate, prio, safe_str(form.get('remarks'), 250), user_id, user_id])

    @staticmethod
    def update_task_status(task_id, new_status, remarks, emp_id, user_id):
        allowed = ('Pending', 'In Progress', 'Completed')
        status = new_status if new_status in allowed else 'Pending'
        return DB.execute("""
            UPDATE SAL_EmployeeTask_Details
            SET status = ?, remarks = ?, updatedate = GETDATE(), fk_updUserID = ?
            WHERE pk_tasklistid = ? AND (empidto = ? OR empidby = ?)
        """, [status, safe_str(remarks, 250), user_id, safe_int(task_id), emp_id, emp_id])

    @staticmethod
    def get_leave_and_task_alerts(emp_id):
        leaves_to_approve = DB.fetch_all("""
            SELECT TOP 20
                R.pk_leavereqid, E.empname, E.empcode, L.leavetype,
                CONVERT(varchar, R.fromdate, 103) as from_date,
                CONVERT(varchar, R.todate, 103) as to_date,
                R.totalleavedays
            FROM SAL_Leave_Request_Mst R
            LEFT JOIN SAL_Employee_Mst E ON R.fk_reqempid = E.pk_empid
            LEFT JOIN SAL_Leavetype_Mst L ON R.fk_leaveid = L.pk_leaveid
            WHERE R.fk_reportingto = ? AND R.leavestatus = 'S'
            ORDER BY R.reqdate DESC
        """, [emp_id])
        my_pending_leaves = DB.fetch_all("""
            SELECT TOP 20
                R.pk_leavereqid, L.leavetype,
                CONVERT(varchar, R.fromdate, 103) as from_date,
                CONVERT(varchar, R.todate, 103) as to_date,
                R.totalleavedays, R.leavestatus
            FROM SAL_Leave_Request_Mst R
            LEFT JOIN SAL_Leavetype_Mst L ON R.fk_leaveid = L.pk_leaveid
            WHERE R.fk_reqempid = ? AND R.leavestatus = 'S'
            ORDER BY R.reqdate DESC
        """, [emp_id])
        open_tasks = DB.fetch_all("""
            SELECT TOP 20 pk_tasklistid, tasktitle, priority, status,
                   CONVERT(varchar, enddate, 103) as due_date
            FROM SAL_EmployeeTask_Details
            WHERE empidto = ? AND ISNULL(status, 'Pending') <> 'Completed'
            ORDER BY enddate ASC
        """, [emp_id])
        return {
            'leaves_to_approve': leaves_to_approve,
            'my_pending_leaves': my_pending_leaves,
            'open_tasks': open_tasks,
        }

    @staticmethod
    def get_investment_documents(emp_id, fin_id=None):
        sql = """
            SELECT
                D.pk_docid, S.code as sec_code, S.description as section_name,
                ISNULL(SS.description, '-') as subsection_name,
                D.docsub_Amt, ISNULL(D.Actual_Amount, D.docsub_Amt) as actual_amt,
                D.docsub_status, D.billno,
                CONVERT(varchar, D.submitdate, 103) as submit_date,
                CAST(YEAR(F.date1) AS varchar) + '-' + CAST(YEAR(F.date2) AS varchar) as fin_year,
                D.remarks
            FROM SAL_Employee_SectionDocStatus D
            INNER JOIN SAL_Sections_Mst S ON D.fk_secid = S.pk_secid
            LEFT JOIN SAL_SubSections_Mst SS ON D.fk_subsecid = SS.pk_subsecid
            LEFT JOIN SAL_Financial_Year F ON D.fk_finid = F.pk_finid
            WHERE D.fk_empid = ?
        """
        params = [emp_id]
        if fin_id:
            sql += " AND D.fk_finid = ?"
            params.append(fin_id)
        sql += " ORDER BY D.submitdate DESC, S.orderby"
        return DB.fetch_all(sql, params)

    @staticmethod
    def get_retirement_nodues(emp_id, is_admin=False):
        if is_admin:
            return DB.fetch_all("""
                SELECT TOP 100
                    N.pk_DueId, E.empcode, E.empname, DP.description as department,
                    N.DuePending, N.Remarks
                FROM SAL_Employee_NoDues_Detail N
                LEFT JOIN SAL_Employee_Mst E ON N.fk_empid = E.pk_empid
                LEFT JOIN Department_Mst DP ON N.fk_deptid = DP.pk_deptid
                ORDER BY N.pk_DueId DESC
            """)
        return DB.fetch_all("""
            SELECT
                N.pk_DueId, E.empcode, E.empname, DP.description as department,
                N.DuePending, N.Remarks
            FROM SAL_Employee_NoDues_Detail N
            LEFT JOIN SAL_Employee_Mst E ON N.fk_empid = E.pk_empid
            LEFT JOIN Department_Mst DP ON N.fk_deptid = DP.pk_deptid
            WHERE N.fk_empid = ?
            ORDER BY N.pk_DueId DESC
        """, [emp_id])

    # ==========================================================================
    # HRMS: APPROVAL QUEUES (TAX DECL, ACP, APR, PROMOTION, LEAVE VERIFICATION)
    # ==========================================================================

    @staticmethod
    def get_tax_decl_approvals(emp_id, is_admin=False):
        if is_admin:
            return DB.fetch_all("""
                SELECT TOP 100
                    A.Pk_Appid, A.fk_empid, A.reqempid, E.empcode, E.empname,
                    DS.designation, DP.description as department,
                    ISNULL(A.status, 'Pending') as status, A.remarks,
                    CONVERT(varchar, A.RequestDate, 103) as req_date,
                    CONVERT(varchar, A.ResponseDate, 103) as resp_date
                FROM SAL_EmployeeTaxDeclartionApprove A
                LEFT JOIN SAL_Employee_Mst E ON ISNULL(A.reqempid, A.fk_empid) = E.pk_empid
                LEFT JOIN SAL_Designation_Mst DS ON E.fk_desgid = DS.pk_desgid
                LEFT JOIN Department_Mst DP ON E.fk_deptid = DP.pk_deptid
                ORDER BY A.Pk_Appid DESC
            """)
        return DB.fetch_all("""
            SELECT TOP 100
                A.Pk_Appid, A.fk_empid, A.reqempid, E.empcode, E.empname,
                DS.designation, DP.description as department,
                ISNULL(A.status, 'Pending') as status, A.remarks,
                CONVERT(varchar, A.RequestDate, 103) as req_date,
                CONVERT(varchar, A.ResponseDate, 103) as resp_date
            FROM SAL_EmployeeTaxDeclartionApprove A
            LEFT JOIN SAL_Employee_Mst E ON ISNULL(A.reqempid, A.fk_empid) = E.pk_empid
            LEFT JOIN SAL_Designation_Mst DS ON E.fk_desgid = DS.pk_desgid
            LEFT JOIN Department_Mst DP ON E.fk_deptid = DP.pk_deptid
            WHERE A.fk_empid = ? OR A.reqempid = ?
            ORDER BY A.Pk_Appid DESC
        """, [emp_id, emp_id])

    @staticmethod
    def act_tax_decl_approval(app_id, decision, remarks, emp_id, is_admin=False):
        aid = safe_int(app_id)
        if not aid:
            return False, 'warning', 'No tax declaration record selected to submit.'
        st = 'Approved' if decision == 'APPROVE' else 'Rejected'
        if is_admin:
            row = DB.fetch_one(
                "SELECT Pk_Appid, status FROM SAL_EmployeeTaxDeclartionApprove WHERE Pk_Appid = ?",
                [aid]
            )
        else:
            row = DB.fetch_one(
                "SELECT Pk_Appid, status FROM SAL_EmployeeTaxDeclartionApprove WHERE Pk_Appid = ? AND fk_empid = ?",
                [aid, emp_id]
            )
        if not row:
            return False, 'warning', 'Tax declaration record not found or not authorized.'
        cur = (row.get('status') or '').strip().lower()
        if cur in ('approved', 'rejected', 'a', 'r'):
            cur_txt = 'Approved' if cur in ('approved', 'a') else 'Rejected'
            return False, 'warning', f'This tax declaration request is already {cur_txt}.'
        if is_admin:
            DB.execute(
                "UPDATE SAL_EmployeeTaxDeclartionApprove SET status = ?, remarks = ?, ResponseDate = GETDATE() WHERE Pk_Appid = ?",
                [st, safe_str(remarks, 250), aid]
            )
        else:
            DB.execute(
                "UPDATE SAL_EmployeeTaxDeclartionApprove SET status = ?, remarks = ?, ResponseDate = GETDATE() WHERE Pk_Appid = ? AND fk_empid = ?",
                [st, safe_str(remarks, 250), aid, emp_id]
            )
        return True, 'success', f'Tax declaration request {st.lower()} successfully.'

    @staticmethod
    def get_acp_cases(emp_id, is_admin=False):
        if is_admin:
            return DB.fetch_all("""
                SELECT TOP 100
                    M.Pk_AcpVerId, M.fk_EmpId, E.empcode, E.empname,
                    DS.designation, DP.description as department,
                    M.OrderNo, CONVERT(varchar, M.OrderDate, 103) as order_date,
                    ISNULL(M.status, 'Pending') as status, M.Remarks, M.IsFinalApp
                FROM EMP_NonTeachingACPVerify_Mst M
                LEFT JOIN SAL_Employee_Mst E ON M.fk_EmpId = E.pk_empid
                LEFT JOIN SAL_Designation_Mst DS ON M.fk_desgid = DS.pk_desgid
                LEFT JOIN Department_Mst DP ON M.fk_deptid = DP.pk_deptid
                ORDER BY M.Pk_AcpVerId DESC
            """)
        return DB.fetch_all("""
            SELECT TOP 100
                M.Pk_AcpVerId, M.fk_EmpId, E.empcode, E.empname,
                DS.designation, DP.description as department,
                M.OrderNo, CONVERT(varchar, M.OrderDate, 103) as order_date,
                ISNULL(M.status, 'Pending') as status, M.Remarks, M.IsFinalApp
            FROM EMP_NonTeachingACPVerify_Mst M
            LEFT JOIN SAL_Employee_Mst E ON M.fk_EmpId = E.pk_empid
            LEFT JOIN SAL_Designation_Mst DS ON M.fk_desgid = DS.pk_desgid
            LEFT JOIN Department_Mst DP ON M.fk_deptid = DP.pk_deptid
            WHERE M.fk_EmpId = ?
               OR EXISTS (SELECT 1 FROM EMP_NonTeachingACPVerify_Approval A WHERE A.Fk_AcpVerId = M.Pk_AcpVerId AND A.SendToEmpId = ?)
            ORDER BY M.Pk_AcpVerId DESC
        """, [emp_id, emp_id])

    @staticmethod
    def initiate_acp(form, emp_id, user_id):
        order_no = safe_str(form.get('order_no'), 80)
        order_dt = safe_date_iso(form.get('order_date')) or datetime.now().strftime('%Y-%m-%d')
        remarks = safe_str(form.get('remarks'), 400)
        emp = DB.fetch_one(
            "SELECT fk_controllingid, fk_ddoid, fk_deptid, fk_sectionid, fk_desgid FROM SAL_Employee_Mst WHERE pk_empid = ?",
            [emp_id]
        ) or {}
        d_id = date_id_15()
        return DB.execute("""
            INSERT INTO EMP_NonTeachingACPVerify_Mst (
                status, fk_EmpId, OrderNo, OrderDate, fk_controllingid, fk_ddoid,
                fk_deptid, fk_sectionid, fk_desgid, Remarks,
                Fk_InsDateId, Fk_InsUserId, Fk_UpdDateId, Fk_UpdUserId, IsFinalApp
            ) VALUES ('Pending', ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 0)
        """, [
            emp_id, order_no, order_dt,
            emp.get('fk_controllingid'), emp.get('fk_ddoid'), emp.get('fk_deptid'),
            emp.get('fk_sectionid'), emp.get('fk_desgid'),
            remarks, d_id, user_id, d_id, user_id
        ])

    @staticmethod
    def act_acp_approval(acp_id, decision, remarks, emp_id, user_id, is_admin=False):
        aid = safe_int(acp_id)
        if not aid:
            return False, 'warning', 'No ACP case selected to submit.'
        st = 'Approved' if decision == 'APPROVE' else 'Rejected'
        is_final = 1 if decision == 'APPROVE' else 0
        d_id = date_id_15()
        if not is_admin:
            allowed = DB.fetch_scalar(
                "SELECT TOP 1 1 FROM EMP_NonTeachingACPVerify_Approval WHERE Fk_AcpVerId = ? AND SendToEmpId = ?",
                [aid, emp_id]
            )
            if not allowed:
                return False, 'danger', 'Not authorized for this ACP case.'
        row = DB.fetch_one("SELECT Pk_AcpVerId, status FROM EMP_NonTeachingACPVerify_Mst WHERE Pk_AcpVerId = ?", [aid])
        if not row:
            return False, 'warning', 'ACP case record not found.'
        cur = (row.get('status') or '').strip().lower()
        if cur in ('approved', 'rejected', 'a', 'r'):
            cur_txt = 'Approved' if cur in ('approved', 'a') else 'Rejected'
            return False, 'warning', f'This ACP case is already {cur_txt}.'
        DB.execute("""
            UPDATE EMP_NonTeachingACPVerify_Mst
            SET status = ?, Remarks = ?, IsFinalApp = ?, Fk_UpdUserId = ?, Fk_UpdDateId = ?
            WHERE Pk_AcpVerId = ?
        """, [st, safe_str(remarks, 400), is_final, user_id, d_id, aid])
        DB.execute("""
            UPDATE EMP_NonTeachingACPVerify_Approval
            SET status = ?, Remarks = ?, ApproveDate = GETDATE(), ApproverEmpId = ?
            WHERE Fk_AcpVerId = ? AND (SendToEmpId = ? OR ? = 1)
        """, [st, safe_str(remarks, 400), emp_id, aid, emp_id, 1 if is_admin else 0])
        return True, 'success', f'ACP case {st.lower()} successfully.'

    @staticmethod
    def get_apr_approvals(emp_id, is_admin=False):
        if is_admin:
            return DB.fetch_all("""
                SELECT TOP 100
                    R.PkAnnualID, R.Fk_empid, E.empcode, E.empname,
                    DS.designation, DP.description as department,
                    CAST(YEAR(F.date1) AS varchar) + '-' + CAST(YEAR(F.date2) AS varchar) as fin_year,
                    R.Insertdate, ISNULL(R.IsFinalApp, 'N') as status,
                    R.fk_EmpIDSendTo, R.fk_EmpNameSendTo
                FROM Emp_AnnualProperty_return_Mst R
                LEFT JOIN SAL_Employee_Mst E ON R.Fk_empid = E.pk_empid
                LEFT JOIN SAL_Designation_Mst DS ON E.fk_desgid = DS.pk_desgid
                LEFT JOIN Department_Mst DP ON E.fk_deptid = DP.pk_deptid
                LEFT JOIN SAL_Financial_Year F ON R.Fk_Finid = F.pk_finid
                ORDER BY R.PkAnnualID DESC
            """)
        return DB.fetch_all("""
            SELECT TOP 100
                R.PkAnnualID, R.Fk_empid, E.empcode, E.empname,
                DS.designation, DP.description as department,
                CAST(YEAR(F.date1) AS varchar) + '-' + CAST(YEAR(F.date2) AS varchar) as fin_year,
                R.Insertdate, ISNULL(R.IsFinalApp, 'N') as status,
                R.fk_EmpIDSendTo, R.fk_EmpNameSendTo
            FROM Emp_AnnualProperty_return_Mst R
            LEFT JOIN SAL_Employee_Mst E ON R.Fk_empid = E.pk_empid
            LEFT JOIN SAL_Designation_Mst DS ON E.fk_desgid = DS.pk_desgid
            LEFT JOIN Department_Mst DP ON E.fk_deptid = DP.pk_deptid
            LEFT JOIN SAL_Financial_Year F ON R.Fk_Finid = F.pk_finid
            WHERE R.fk_EmpIDSendTo = ? OR E.fk_deptid IN (SELECT pk_deptid FROM Department_Mst WHERE Hod_Id = ?)
            ORDER BY R.PkAnnualID DESC
        """, [emp_id, emp_id])

    @staticmethod
    def act_apr_approval(pro_id, decision, emp_id, user_id, is_admin=False):
        pid = safe_int(pro_id)
        if not pid:
            return False, 'warning', 'No Annual Property Return record selected to submit.'
        flag = 'A' if decision == 'APPROVE' else 'R'
        verb = 'approved' if flag == 'A' else 'rejected'
        if is_admin:
            row = DB.fetch_one("SELECT PkAnnualID, IsFinalApp FROM Emp_AnnualProperty_return_Mst WHERE PkAnnualID = ?", [pid])
        else:
            row = DB.fetch_one("""
                SELECT R.PkAnnualID, R.IsFinalApp
                FROM Emp_AnnualProperty_return_Mst R
                LEFT JOIN SAL_Employee_Mst E ON R.Fk_empid = E.pk_empid
                WHERE R.PkAnnualID = ?
                  AND (R.fk_EmpIDSendTo = ? OR E.fk_deptid IN (SELECT pk_deptid FROM Department_Mst WHERE Hod_Id = ?))
            """, [pid, emp_id, emp_id])
        if not row:
            return False, 'warning', 'Annual Property Return record not found or not authorized.'
        cur = (row.get('IsFinalApp') or '').strip().upper()
        if cur in ('A', 'R'):
            cur_txt = 'approved' if cur == 'A' else 'rejected'
            return False, 'warning', f'This Annual Property Return is already {cur_txt}.'
        DB.execute(
            "UPDATE Emp_AnnualProperty_return_Mst SET IsFinalApp = ?, Updateuserid = ?, UpdateDate = GETDATE() WHERE PkAnnualID = ?",
            [flag, user_id, pid]
        )
        return True, 'success', f'Annual Property Return {verb} successfully.'

    @staticmethod
    def get_teacher_promotions(emp_id, is_admin=False, for_approval=False):
        if is_admin:
            return DB.fetch_all("""
                SELECT TOP 100
                    P.pk_TPid, P.fk_empid, E.empcode, ISNULL(P.Name, E.empname) as empname,
                    DS.designation, P.GradePayFrom, P.GradePayTo,
                    CONVERT(varchar, P.Entitlement_Date, 103) as entitlement_date,
                    CONVERT(varchar, P.InsDate, 103) as apply_date,
                    P.NetQual_Service, P.HighSigni_Contri,
                    ISNULL(P.FinalApproved, 'Pending') as status
                FROM sal_emp_TeachersPromotion_Details P
                LEFT JOIN SAL_Employee_Mst E ON P.fk_empid = E.pk_empid
                LEFT JOIN SAL_Designation_Mst DS ON P.fk_desigId = DS.pk_desgid
                ORDER BY P.pk_TPid DESC
            """)
        if for_approval:
            return DB.fetch_all("""
                SELECT TOP 100
                    P.pk_TPid, P.fk_empid, E.empcode, ISNULL(P.Name, E.empname) as empname,
                    DS.designation, P.GradePayFrom, P.GradePayTo,
                    CONVERT(varchar, P.Entitlement_Date, 103) as entitlement_date,
                    CONVERT(varchar, P.InsDate, 103) as apply_date,
                    P.NetQual_Service, P.HighSigni_Contri,
                    ISNULL(A.status, ISNULL(P.FinalApproved, 'Pending')) as status,
                    A.Approval_Level, A.Remarks as app_remarks
                FROM sal_emp_TeachersPromotion_Details P
                LEFT JOIN sal_emp_teachersPromotion_Approval A ON P.pk_TPid = A.fk_TPid
                LEFT JOIN SAL_Employee_Mst E ON P.fk_empid = E.pk_empid
                LEFT JOIN SAL_Designation_Mst DS ON P.fk_desigId = DS.pk_desgid
                WHERE A.fk_apprEmpID = ? OR E.fk_deptid IN (SELECT pk_deptid FROM Department_Mst WHERE Hod_Id = ?)
                ORDER BY P.pk_TPid DESC
            """, [emp_id, emp_id])
        return DB.fetch_all("""
            SELECT
                P.pk_TPid, P.fk_empid, E.empcode, ISNULL(P.Name, E.empname) as empname,
                DS.designation, P.GradePayFrom, P.GradePayTo,
                CONVERT(varchar, P.Entitlement_Date, 103) as entitlement_date,
                CONVERT(varchar, P.InsDate, 103) as apply_date,
                P.NetQual_Service, P.HighSigni_Contri,
                ISNULL(P.FinalApproved, 'Pending') as status
            FROM sal_emp_TeachersPromotion_Details P
            LEFT JOIN SAL_Employee_Mst E ON P.fk_empid = E.pk_empid
            LEFT JOIN SAL_Designation_Mst DS ON P.fk_desigId = DS.pk_desgid
            WHERE P.fk_empid = ?
            ORDER BY P.pk_TPid DESC
        """, [emp_id])

    @staticmethod
    def save_promotion_request(form, emp_id, user_id):
        emp = DB.fetch_one(
            "SELECT E.empname, E.fk_desgid, E.fk_disid, O.dateofbirth, O.dateofjoining FROM SAL_Employee_Mst E LEFT JOIN SAL_EmployeeOther_Details O ON E.pk_empid = O.fk_empid WHERE E.pk_empid = ?",
            [emp_id]
        ) or {}
        gp_from = safe_int(form.get('gp_from'), 0, 0, 100000)
        gp_to = safe_int(form.get('gp_to'), 0, 0, 100000)
        ent_date = safe_date_iso(form.get('entitlement_date')) or datetime.now().strftime('%Y-%m-%d')
        net_svc = safe_str(form.get('net_service'), 100)
        contrib = safe_str(form.get('contribution'), 500)
        return DB.execute("""
            INSERT INTO sal_emp_TeachersPromotion_Details (
                fk_empid, GradePayFrom, GradePayTo, Name, fk_desigId, DOB, fk_disid,
                DOJ_Univ, NetQual_Service, Entitlement_Date, HighSigni_Contri,
                fk_insUserId, fk_UpdUserId, InsDate, UpdDate, FinalApproved
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, GETDATE(), GETDATE(), 'P')
        """, [
            emp_id, gp_from, gp_to, emp.get('empname'), emp.get('fk_desgid'), emp.get('dateofbirth'),
            emp.get('fk_disid'), emp.get('dateofjoining'), net_svc, ent_date, contrib, user_id, user_id
        ])

    @staticmethod
    def act_promotion_approval(tp_id, decision, remarks, emp_id, user_id, is_admin=False):
        tid = safe_int(tp_id)
        if not tid:
            return False, 'warning', 'No promotion case selected to submit.'
        st = 'A' if decision == 'APPROVE' else 'R'
        verb = 'approved' if st == 'A' else 'rejected'
        if not is_admin:
            ok = DB.fetch_scalar("""
                SELECT TOP 1 1 FROM sal_emp_TeachersPromotion_Details P
                LEFT JOIN sal_emp_teachersPromotion_Approval A ON P.pk_TPid = A.fk_TPid
                LEFT JOIN SAL_Employee_Mst E ON P.fk_empid = E.pk_empid
                WHERE P.pk_TPid = ? AND (A.fk_apprEmpID = ? OR E.fk_deptid IN (SELECT pk_deptid FROM Department_Mst WHERE Hod_Id = ?))
            """, [tid, emp_id, emp_id])
            if not ok:
                return False, 'danger', 'Not authorized for this promotion case.'
        row = DB.fetch_one("SELECT pk_TPid, FinalApproved FROM sal_emp_TeachersPromotion_Details WHERE pk_TPid = ?", [tid])
        if not row:
            return False, 'warning', 'Promotion case record not found.'
        cur = (row.get('FinalApproved') or '').strip().upper()
        if cur in ('A', 'R', 'APPROVED', 'REJECTED'):
            cur_txt = 'approved' if cur in ('A', 'APPROVED') else 'rejected'
            return False, 'warning', f'This promotion case is already {cur_txt}.'
        DB.execute(
            "UPDATE sal_emp_TeachersPromotion_Details SET FinalApproved = ?, FinalApprovedBy = ?, fk_UpdUserId = ?, UpdDate = GETDATE() WHERE pk_TPid = ?",
            [st, emp_id, user_id, tid]
        )
        DB.execute(
            "UPDATE sal_emp_teachersPromotion_Approval SET status = ?, Remarks = ?, Approval_Date = GETDATE(), fk_approvedBy = ? WHERE fk_TPid = ?",
            [st, safe_str(remarks, 300), emp_id, tid]
        )
        return True, 'success', f'Promotion case {verb} successfully.'

    # ==========================================================================
    # HRMS: PENSION, TRANSFER, EDUCATION ALLOWANCE, PENDING REQUESTS, LEAVE VERIFY
    # ==========================================================================

    @staticmethod
    def get_pension_requests(emp_id):
        return DB.fetch_all("""
            SELECT P.Pk_id, P.Emp_Code, P.Name, P.Gpf_Cpf_No,
                   COALESCE(
                       NULLIF(LTRIM(RTRIM(P.Pension_Proposed)), ''),
                       CASE UPPER(LTRIM(RTRIM(ISNULL(P.Classification, ''))))
                           WHEN 'S' THEN 'Superannuation Pension'
                           WHEN 'R' THEN 'Retiring Pension'
                           WHEN 'V' THEN 'Voluntary Pension'
                           ELSE NULLIF(LTRIM(RTRIM(P.Classification)), '')
                       END,
                       '-'
                   ) AS Pension_Proposed,
                   COALESCE(NULLIF(LTRIM(RTRIM(B.bankname)), ''), P.Bank_Name, '-') AS Bank_Name,
                   P.Account_No, P.Medical_Allowance, P.Status, P.Remarks,
                   CONVERT(varchar, P.ReqDate, 103) as req_date
            FROM Pen_Pension_Request_Mst P
            LEFT JOIN PEN_Bank_Mst B ON P.Bank_Name = B.pk_bankid
            WHERE P.fk_empid = ?
            ORDER BY P.ReqDate DESC
        """, [emp_id])

    @staticmethod
    def save_pension_request(form, emp_id):
        emp = DB.fetch_one("""
            SELECT E.empcode, E.empname, E.bankaccountno, B.bankname, D.designation, G.gpfno
            FROM SAL_Employee_Mst E
            LEFT JOIN SAL_Bank_Mst B ON E.fk_bankid = B.pk_bankid
            LEFT JOIN SAL_Designation_Mst D ON E.fk_desgid = D.pk_desgid
            LEFT JOIN gpf_employee_details G ON E.pk_empid = G.fk_empid
            WHERE E.pk_empid = ?
        """, [emp_id]) or {}
        fy = DB.fetch_scalar("SELECT TOP 1 pk_finid FROM SAL_Financial_Year WHERE active = 'Y' ORDER BY date1 DESC") or 'CO-18'
        new_pk = next_prefixed_id('Pen_Pension_Request_Mst', 'Pk_id', 'PEN-')
        return DB.execute("""
            INSERT INTO Pen_Pension_Request_Mst (
                Pk_id, fk_empid, fk_finid, Emp_Code, Name, Gpf_Cpf_No,
                Present_Address, Address_After_Retirement, Commutation_Pension,
                Pension_Proposed, Bank_Name, Account_No, Designation,
                ReqDate, Medical_Allowance, Status, Remarks, dated
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, GETDATE(), ?, 'Pending', ?, GETDATE())
        """, [
            new_pk, emp_id, fy, emp.get('empcode'), emp.get('empname'), emp.get('gpfno') or '',
            safe_str(form.get('present_address'), 250),
            safe_str(form.get('retire_address'), 250),
            1 if form.get('commutation') in ('1', 'on', 'Y') else 0,
            safe_str(form.get('pension_proposed'), 100) or 'Superannuation',
            safe_str(form.get('bank_name'), 100) or emp.get('bankname') or '',
            safe_str(form.get('account_no'), 50) or emp.get('bankaccountno') or '',
            emp.get('designation') or '',
            safe_str(form.get('medical_allowance'), 50) or 'Yes',
            safe_str(form.get('remarks'), 300),
        ])

    @staticmethod
    def get_transfer_requests(emp_id):
        return DB.fetch_all("""
            SELECT
                T.pk_req_trn_id,
                DP1.description as old_dept, DP2.description as new_dept,
                D1.Description as old_ddo, D2.Description as new_ddo,
                T.against_the_post, T.against_empcode,
                CONVERT(varchar, T.applied_date, 103) as apply_date,
                ISNULL(T.status, 'Pending') as status
            FROM SAL_Emp_Request_Transfer T
            LEFT JOIN Department_Mst DP1 ON T.old_fk_deptid = DP1.pk_deptid
            LEFT JOIN Department_Mst DP2 ON T.new_fk_deptid = DP2.pk_deptid
            LEFT JOIN DDO_Mst D1 ON T.old_fk_ddoid = D1.pk_ddoid
            LEFT JOIN DDO_Mst D2 ON T.new_fk_ddoid = D2.pk_ddoid
            WHERE T.fk_empid = ?
            ORDER BY T.applied_date DESC
        """, [emp_id])

    @staticmethod
    def save_transfer_request(form, emp_id):
        emp = DB.fetch_one(
            "SELECT fk_controllingid, fk_ddoid, fk_deptid FROM SAL_Employee_Mst WHERE pk_empid = ?",
            [emp_id]
        ) or {}
        new_dept = safe_str(form.get('new_dept_id'), 30)
        new_ddo = safe_str(form.get('new_ddo_id'), 30) or emp.get('fk_ddoid')
        if not new_dept:
            raise ValueError("Please select the requested Department.")
        return DB.execute("""
            INSERT INTO SAL_Emp_Request_Transfer (
                fk_empid, old_fk_controllingid, old_fk_ddoid, old_fk_deptid,
                new_fk_controllingid, new_fk_ddoid, new_fk_deptid,
                against_the_post, against_empcode, applied_date, status
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, GETDATE(), 'Pending')
        """, [
            emp_id, emp.get('fk_controllingid'), emp.get('fk_ddoid'), emp.get('fk_deptid'),
            emp.get('fk_controllingid'), new_ddo, new_dept,
            safe_str(form.get('against_post'), 100), safe_str(form.get('against_empcode'), 50)
        ])

    @staticmethod
    def get_education_allowances(emp_id):
        return DB.fetch_all("""
            SELECT PK_ReqId, school, classname,
                   CONVERT(varchar, frommonth, 103) as from_date,
                   CONVERT(varchar, tomonth, 103) as to_date,
                   undertaking, ISNULL(status, 'Pending') as status,
                   CONVERT(varchar, insertdate, 103) as apply_date
            FROM EMP_Education_Allowance_Request
            WHERE fk_empid = ?
            ORDER BY PK_ReqId DESC
        """, [emp_id])

    @staticmethod
    def save_education_allowance(form, emp_id, user_id):
        school = safe_str(form.get('school'), 200)
        cls = safe_str(form.get('classname'), 80)
        fdate = safe_date_iso(form.get('frommonth'))
        tdate = safe_date_iso(form.get('tomonth'))
        if not school or not cls or not fdate or not tdate:
            raise ValueError("School, Class, From Date, and To Date are required.")
        return DB.execute("""
            INSERT INTO EMP_Education_Allowance_Request (
                school, classname, frommonth, tomonth, undertaking,
                fk_empid, insertuserid, updateuserid, insertdate, updatedate, status
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, GETDATE(), GETDATE(), 'Pending')
        """, [
            school, cls, fdate, tdate,
            1 if form.get('undertaking') in ('1', 'on', 'Y') else 0,
            emp_id, user_id, user_id
        ])

    @staticmethod
    def get_employee_pending_requests(emp_id):
        items = []
        for r in DB.fetch_all("""
            SELECT TOP 20 R.pk_leavereqid as ref_id, 'Leave Request' as category,
                   ISNULL(L.leavetype, 'Leave') + ' (' + CONVERT(varchar, R.fromdate, 103) + ' - ' + CONVERT(varchar, R.todate, 103) + ')' as details,
                   CONVERT(varchar, R.reqdate, 103) as req_date,
                   CASE R.leavestatus WHEN 'S' THEN 'Pending' WHEN 'A' THEN 'Approved' WHEN 'R' THEN 'Rejected' ELSE R.leavestatus END as status
            FROM SAL_Leave_Request_Mst R
            LEFT JOIN SAL_Leavetype_Mst L ON R.fk_leaveid = L.pk_leaveid
            WHERE R.fk_reqempid = ?
            ORDER BY R.reqdate DESC
        """, [emp_id]):
            items.append(r)
        for r in DB.fetch_all("""
            SELECT TOP 10 pk_applyid as ref_id, 'Loan Application' as category,
                   ISNULL(LoanPurpose, 'Loan') + ' (Rs. ' + CAST(CAST(ISNULL(amount,0) AS int) AS varchar) + ')' as details,
                   CONVERT(varchar, dated, 103) as req_date, 'Submitted' as status
            FROM SAL_LoanApply_Mst WHERE fk_empid = ? ORDER BY dated DESC
        """, [emp_id]):
            items.append(r)
        for r in DB.fetch_all("""
            SELECT TOP 10 CAST(Pk_applyid AS varchar) as ref_id, 'LTC Application' as category,
                   'Block #' + CAST(fk_blockid AS varchar) + ' (' + CAST(fk_monthid AS varchar) + '/' + CAST(fk_yearid AS varchar) + ')' as details,
                   CONVERT(varchar, dated, 103) as req_date, 'Submitted' as status
            FROM SAL_LTCApply_Mst WHERE fk_empid = ? ORDER BY dated DESC
        """, [emp_id]):
            items.append(r)
        for r in DB.fetch_all("""
            SELECT TOP 10 CAST(pk_req_trn_id AS varchar) as ref_id, 'Transfer Request' as category,
                   ISNULL(against_the_post, 'Department Transfer') as details,
                   CONVERT(varchar, applied_date, 103) as req_date, ISNULL(status, 'Pending') as status
            FROM SAL_Emp_Request_Transfer WHERE fk_empid = ? ORDER BY applied_date DESC
        """, [emp_id]):
            items.append(r)
        for r in DB.fetch_all("""
            SELECT TOP 10 CAST(PK_ReqId AS varchar) as ref_id, 'Education Allowance' as category,
                   school + ' (' + classname + ')' as details,
                   CONVERT(varchar, insertdate, 103) as req_date, ISNULL(status, 'Pending') as status
            FROM EMP_Education_Allowance_Request WHERE fk_empid = ? ORDER BY PK_ReqId DESC
        """, [emp_id]):
            items.append(r)
        for r in DB.fetch_all("""
            SELECT TOP 10 CAST(PkAnnualID AS varchar) as ref_id, 'Annual Property Return' as category,
                   'FY ' + ISNULL(Fk_Finid, '') as details,
                   ISNULL(Insertdate, '') as req_date,
                   CASE IsFinalApp WHEN 'Y' THEN 'Submitted' WHEN 'A' THEN 'Approved' WHEN 'R' THEN 'Rejected' ELSE 'Draft' END as status
            FROM Emp_AnnualProperty_return_Mst WHERE Fk_empid = ? ORDER BY PkAnnualID DESC
        """, [emp_id]):
            items.append(r)
        return items

    @staticmethod
    def get_leave_verification_queue(emp_id, is_admin=False):
        if is_admin:
            return DB.fetch_all("""
                SELECT TOP 100
                    R.pk_leavereqid, E.empcode, E.empname, L.leavetype,
                    CONVERT(varchar, R.fromdate, 103) as from_date,
                    CONVERT(varchar, R.todate, 103) as to_date,
                    R.totalleavedays, R.leavestatus,
                    RO.empname as reporting_officer, R.reasonforleave
                FROM SAL_Leave_Request_Mst R
                LEFT JOIN SAL_Employee_Mst E ON R.fk_reqempid = E.pk_empid
                LEFT JOIN SAL_Employee_Mst RO ON R.fk_reportingto = RO.pk_empid
                LEFT JOIN SAL_Leavetype_Mst L ON R.fk_leaveid = L.pk_leaveid
                ORDER BY R.reqdate DESC
            """)
        return DB.fetch_all("""
            SELECT TOP 100
                R.pk_leavereqid, E.empcode, E.empname, L.leavetype,
                CONVERT(varchar, R.fromdate, 103) as from_date,
                CONVERT(varchar, R.todate, 103) as to_date,
                R.totalleavedays, R.leavestatus,
                RO.empname as reporting_officer, R.reasonforleave
            FROM SAL_Leave_Request_Mst R
            LEFT JOIN SAL_Employee_Mst E ON R.fk_reqempid = E.pk_empid
            LEFT JOIN SAL_Employee_Mst RO ON R.fk_reportingto = RO.pk_empid
            LEFT JOIN SAL_Leavetype_Mst L ON R.fk_leaveid = L.pk_leaveid
            WHERE R.fk_reportingto = ? OR R.fk_reqempid = ?
            ORDER BY R.reqdate DESC
        """, [emp_id, emp_id])

    # ==========================================================================
    # POLL MODULE
    # ==========================================================================

    @staticmethod
    def get_polls(only_current=False):
        where = "WHERE Currentpoll = 1 AND active = 1" if only_current else ""
        polls = DB.fetch_all(f"""
            SELECT pk_pollid, fk_userid, pollname, polldesc, pollfor, question,
                   CONVERT(varchar, pollcreationdate, 103) as created_date,
                   active, Currentpoll
            FROM poll_master
            {where}
            ORDER BY pk_pollid DESC
        """)
        for p in polls:
            p['options'] = DB.fetch_all("""
                SELECT O.pk_optionid, O.options,
                       (SELECT COUNT(*) FROM poll_userlogs U WHERE U.fk_pollid = O.fk_pollid AND U.fk_optionid = O.pk_optionid) as votes
                FROM Poll_QuestionOptions_Details O
                WHERE O.fk_pollid = ?
                ORDER BY O.pk_optionid
            """, [p['pk_pollid']])
            p['total_votes'] = sum(int(o['votes'] or 0) for o in p['options'])
        return polls

    @staticmethod
    def save_poll(form, user_id, poll_id=None):
        name = safe_str(form.get('pollname'), 150)
        desc = safe_str(form.get('polldesc'), 300)
        question = safe_str(form.get('question'), 400)
        pollfor = safe_str(form.get('pollfor'), 1) or 'E'
        active = 1 if form.get('active') in ('1', 'on', 'Y') else 0
        current = 1 if form.get('Currentpoll') in ('1', 'on', 'Y') else 0
        opts = [safe_str(o, 200) for o in form.getlist('options[]') if safe_str(o, 200)]
        if not name or not question or len(opts) < 2:
            raise ValueError("Poll Name, Question, and at least 2 options are required.")
        if current:
            DB.execute("UPDATE poll_master SET Currentpoll = 0")
        if poll_id:
            DB.execute("""
                UPDATE poll_master
                SET pollname = ?, polldesc = ?, pollfor = ?, question = ?, active = ?, Currentpoll = ?
                WHERE pk_pollid = ?
            """, [name, desc, pollfor, question, active, current, safe_int(poll_id)])
            DB.execute("DELETE FROM Poll_QuestionOptions_Details WHERE fk_pollid = ?", [safe_int(poll_id)])
            pid = safe_int(poll_id)
        else:
            DB.execute("""
                INSERT INTO poll_master (fk_userid, pollname, polldesc, pollfor, question, pollcreationdate, active, Currentpoll)
                VALUES (?, ?, ?, ?, ?, GETDATE(), ?, ?)
            """, [user_id, name, desc, pollfor, question, active, current])
            pid = DB.fetch_scalar("SELECT MAX(pk_pollid) FROM poll_master WHERE fk_userid = ?", [user_id])
        for opt in opts:
            DB.execute("INSERT INTO Poll_QuestionOptions_Details (fk_pollid, options) VALUES (?, ?)", [pid, opt])
        return pid

    @staticmethod
    def cast_vote(poll_id, option_id, user_id):
        pid = safe_int(poll_id)
        oid = safe_int(option_id)
        if not pid or not oid:
            raise ValueError("Invalid poll or option selection.")
        valid_opt = DB.fetch_scalar(
            "SELECT TOP 1 1 FROM Poll_QuestionOptions_Details WHERE pk_optionid = ? AND fk_pollid = ?",
            [oid, pid]
        )
        if not valid_opt:
            raise ValueError("Selected option does not belong to this poll.")
        exists = DB.fetch_scalar(
            "SELECT TOP 1 1 FROM poll_userlogs WHERE fk_pollid = ? AND fk_userid = ?",
            [pid, user_id]
        )
        if exists:
            return False
        DB.execute("INSERT INTO poll_userlogs (fk_pollid, fk_userid, fk_optionid) VALUES (?, ?, ?)", [pid, user_id, oid])
        return True

    @staticmethod
    def has_user_voted(poll_id, user_id):
        return bool(DB.fetch_scalar(
            "SELECT TOP 1 1 FROM poll_userlogs WHERE fk_pollid = ? AND fk_userid = ?",
            [safe_int(poll_id), user_id]
        ))

    # ==========================================================================
    # LEARNING MANAGEMENT SYSTEM (LMS)
    # ==========================================================================

    @staticmethod
    def get_academic_sessions():
        return DB.fetch_all("""
            SELECT pk_sessionid as id, sessionname as name
            FROM SMS_AcademicSession_Mst
            ORDER BY sessionorder DESC, pk_sessionid DESC
        """)

    @staticmethod
    def get_lms_filter_masters():
        colleges = DB.fetch_all("SELECT pk_collegeid as id, collegename as name FROM SMS_College_Mst ORDER BY collegename")
        degrees = DB.fetch_all("SELECT pk_degreeid as id, degreename as name FROM SMS_Degree_Mst ORDER BY degreename")
        semesters = DB.fetch_all("SELECT pk_semesterid as id, semester_roman as name FROM SMS_Semester_Mst ORDER BY semesterorder, pk_semesterid")
        advisor_types = DB.fetch_all("""
            SELECT MIN(pk_stid) as id, LTRIM(RTRIM(statusname)) as name
            FROM SMS_AdvisoryStatus_Mst
            WHERE statusname IS NOT NULL AND LTRIM(RTRIM(statusname)) <> ''
            GROUP BY LTRIM(RTRIM(statusname))
            ORDER BY MIN(pk_stid)
        """)
        content_types = DB.fetch_all("SELECT Pk_WCTid as id, contenttype as name FROM SMS_WeeklyContentType_Mst ORDER BY Pk_WCTid")
        return {
            'colleges': colleges, 'degrees': degrees, 'semesters': semesters,
            'advisor_types': advisor_types, 'content_types': content_types,
        }

    @staticmethod
    def get_assigned_courses(emp_id, session_id=None, degree_id=None, semester_id=None, active_only=False):
        """Exact live SMS_TeacherCourse_Dtl.aspx query with Theory/Practical, Batch Name, Regular & Back counts."""
        sql = """
            SELECT TOP 150
                M.pk_tcourseallocid, M.fk_sessionid, M.fk_degreeid, M.fk_semesterid,
                S.sessionname, CL.collegename, DG.degreename,
                ISNULL(SM.semester_roman, CAST(M.fk_semesterid AS varchar)) as semester_name,
                D.fk_courseid, C.coursecode, C.coursename,
                C.crhr_theory, C.crhr_practical,
                CASE WHEN UPPER(LTRIM(RTRIM(ISNULL(M.coursetype,'')))) IN ('P','PRACTICAL') THEN 'Practical' ELSE 'Theory' END as theory_practical,
                ISNULL(NULLIF(BD.name_of_batch, ''), 'ALL') as batch_name,
                D.IsMainTeacher,
                (SELECT COUNT(*) FROM SMS_StuCourseAllocation SCA
                 WHERE SCA.fk_courseid = D.fk_courseid AND SCA.fk_dgacasessionid = M.fk_sessionid AND ISNULL(SCA.isbacklog, 0) = 0) as regular_count,
                (SELECT COUNT(*) FROM SMS_StuCourseAllocation SCA
                 WHERE SCA.fk_courseid = D.fk_courseid AND SCA.fk_dgacasessionid = M.fk_sessionid AND ISNULL(SCA.isbacklog, 0) = 1) as back_count,
                (SELECT COUNT(*) FROM SMS_StuCourseAllocation SCA
                 WHERE SCA.fk_courseid = D.fk_courseid AND SCA.fk_dgacasessionid = M.fk_sessionid) as enrolled_count
            FROM SMS_TCourseAlloc_Mst M
            INNER JOIN SMS_TCourseAlloc_Dtl D ON M.pk_tcourseallocid = D.fk_tcourseallocid
            INNER JOIN SMS_Course_Mst C ON D.fk_courseid = C.pk_courseid
            LEFT JOIN SMS_AcademicSession_Mst S ON M.fk_sessionid = S.pk_sessionid
            LEFT JOIN SMS_College_Mst CL ON M.fk_collegeid = CL.pk_collegeid
            LEFT JOIN SMS_Degree_Mst DG ON M.fk_degreeid = DG.pk_degreeid
            LEFT JOIN SMS_Semester_Mst SM ON M.fk_semesterid = SM.pk_semesterid
            LEFT JOIN SMS_Batch_Dtl BD ON M.fk_batchdtlid = BD.pk_batchdtl
            WHERE M.fk_employeeid = ? AND ISNULL(D.Isactive, 1) = 1
        """
        params = [emp_id]
        if active_only and not session_id:
            act_sess = DB.fetch_scalar("SELECT TOP 1 pk_sessionid FROM SMS_AcademicSession_Mst ORDER BY ISNULL(isadmissionopen, 0) DESC, sessionorder DESC, pk_sessionid DESC")
            if act_sess:
                sql += " AND M.fk_sessionid = ? AND ISNULL(D.IsMainTeacher, 1) = 1"
                params.append(int(act_sess))
        if session_id:
            sql += " AND M.fk_sessionid = ?"
            params.append(safe_int(session_id))
        if degree_id:
            sql += " AND M.fk_degreeid = ?"
            params.append(safe_int(degree_id))
        if semester_id:
            sql += " AND M.fk_semesterid = ?"
            params.append(safe_int(semester_id))
        sql += " ORDER BY M.fk_sessionid DESC, C.coursecode"
        return DB.fetch_all(sql, params)

    @staticmethod
    def get_course_wise_students(emp_id, session_id=None, course_id=None, degree_id=None, semester_id=None):
        courses = PortalExtModel.get_assigned_courses(emp_id, session_id, degree_id=degree_id, semester_id=semester_id)
        if not courses:
            return courses, []
        target_course_id = safe_int(course_id) if course_id else int(courses[0]['fk_courseid'])
        target_session_id = safe_int(session_id) if session_id else int(courses[0]['fk_sessionid'])
        allowed_cids = {int(c['fk_courseid']) for c in courses}
        if target_course_id not in allowed_cids:
            target_course_id = int(courses[0]['fk_courseid'])
        students = DB.fetch_all("""
            SELECT TOP 200
                ST.pk_sid, ISNULL(NULLIF(ST.AdmissionNo, ''), ST.provisionalno) as admission_no,
                ST.fullname, ST.fname, DG.degreename, CL.collegename,
                SCA.Attendance, SCA.ispassed, SCA.isbacklog
            FROM SMS_StuCourseAllocation SCA
            INNER JOIN SMS_Student_Mst ST ON SCA.fk_sturegid = ST.pk_sid
            LEFT JOIN SMS_Degree_Mst DG ON ST.fk_degreeid = DG.pk_degreeid
            LEFT JOIN SMS_College_Mst CL ON ST.fk_collegeid = CL.pk_collegeid
            WHERE SCA.fk_courseid = ? AND SCA.fk_dgacasessionid = ?
            ORDER BY ST.AdmissionNo, ST.fullname
        """, [target_course_id, target_session_id])
        return courses, students

    @staticmethod
    def get_course_plans(emp_id, session_id=None, degree_id=None, semester_id=None):
        sql = """
            SELECT TOP 100
                CP.Pk_CPid, S.sessionname, DG.degreename,
                ISNULL(SM.semester_roman, CAST(CP.Fk_semesterid AS varchar)) as semester_name,
                C.coursecode, C.coursename,
                CONVERT(varchar, CP.startdate, 103) as start_date,
                CP.weekcount, CP.LastModifiedBy,
                CONVERT(varchar, CP.LastModifiedDate, 103) as modified_date
            FROM SMS_CoursePlan_Mst CP
            INNER JOIN SMS_Course_Mst C ON CP.Fk_courseid = C.pk_courseid
            LEFT JOIN SMS_AcademicSession_Mst S ON CP.Fk_sessionid = S.pk_sessionid
            LEFT JOIN SMS_Degree_Mst DG ON CP.fk_degreeid = DG.pk_degreeid
            LEFT JOIN SMS_Semester_Mst SM ON CP.Fk_semesterid = SM.pk_semesterid
            WHERE EXISTS (
                SELECT 1 FROM SMS_TCourseAlloc_Mst M
                INNER JOIN SMS_TCourseAlloc_Dtl D ON M.pk_tcourseallocid = D.fk_tcourseallocid
                WHERE M.fk_employeeid = ? AND D.fk_courseid = CP.Fk_courseid
            )
        """
        params = [emp_id]
        if session_id:
            sql += " AND CP.Fk_sessionid = ?"
            params.append(safe_int(session_id))
        if degree_id:
            sql += " AND CP.fk_degreeid = ?"
            params.append(safe_int(degree_id))
        if semester_id:
            sql += " AND CP.Fk_semesterid = ?"
            params.append(safe_int(semester_id))
        sql += " ORDER BY CP.Pk_CPid DESC"
        return DB.fetch_all(sql, params)

    @staticmethod
    def save_course_plan(form, emp_id, user_id):
        from datetime import timedelta
        sess_id = safe_int(form.get('session_id'))
        course_id = safe_int(form.get('course_id'))
        deg_id = safe_int(form.get('degree_id'), 1)
        sem_id = safe_int(form.get('semester_id'), 1, 1, 12)
        sdate = safe_date_iso(form.get('startdate')) or datetime.now().strftime('%Y-%m-%d')
        weeks = safe_int(form.get('weekcount'), 16, 1, 52)
        if not sess_id:
            latest_s = DB.fetch_scalar("SELECT TOP 1 pk_sessionid FROM SMS_AcademicSession_Mst ORDER BY sessionorder DESC, pk_sessionid DESC")
            sess_id = safe_int(latest_s, 1)
        if not course_id:
            raise ValueError("Degree, Semester, and Course are required.")
        DB.execute("""
            INSERT INTO SMS_CoursePlan_Mst (
                Fk_sessionid, fk_degreeid, Fk_semesterid, Fk_courseid,
                startdate, weekcount, LastModifiedBy, LastModifiedDate
            ) VALUES (?, ?, ?, ?, ?, ?, ?, GETDATE())
        """, [sess_id, deg_id, sem_id, course_id, sdate, weeks, user_id])
        cp_id = DB.fetch_scalar("SELECT MAX(Pk_CPid) FROM SMS_CoursePlan_Mst WHERE Fk_courseid = ?", [course_id])
        if cp_id:
            base_dt = datetime.strptime(sdate, '%Y-%m-%d')
            for w in range(weeks):
                ws = base_dt + timedelta(days=w * 7)
                we = ws + timedelta(days=6)
                DB.execute(
                    "INSERT INTO SMS_CourseWeeklyPlan_Mst (Fk_CPid, startdate, enddate) VALUES (?, ?, ?)",
                    [cp_id, ws.strftime('%Y-%m-%d'), we.strftime('%Y-%m-%d')]
                )
        return cp_id

    @staticmethod
    def get_course_weeks(course_id=None, emp_id=None):
        sql = """
            SELECT TOP 60 W.Pk_CWPid, W.Fk_CPid, C.coursecode,
                   CONVERT(varchar, W.startdate, 103) as start_fmt,
                   CONVERT(varchar, W.enddate, 103) as end_fmt
            FROM SMS_CourseWeeklyPlan_Mst W
            INNER JOIN SMS_CoursePlan_Mst P ON W.Fk_CPid = P.Pk_CPid
            INNER JOIN SMS_Course_Mst C ON P.Fk_courseid = C.pk_courseid
            WHERE 1=1
        """
        params = []
        if course_id:
            sql += " AND P.Fk_courseid = ?"
            params.append(safe_int(course_id))
        elif emp_id:
            sql += """
                AND EXISTS (
                    SELECT 1 FROM SMS_TCourseAlloc_Mst M
                    INNER JOIN SMS_TCourseAlloc_Dtl D ON M.pk_tcourseallocid = D.fk_tcourseallocid
                    WHERE M.fk_employeeid = ? AND D.fk_courseid = P.Fk_courseid
                )
            """
            params.append(emp_id)
        sql += " ORDER BY W.Pk_CWPid DESC"
        return DB.fetch_all(sql, params)

    @staticmethod
    def get_timetable_slots():
        return DB.fetch_all("SELECT TOP 50 * FROM SMS_timeTableSlot_mst")

    @staticmethod
    def get_weekly_contents(user_id, emp_id=None):
        import re
        rows = DB.fetch_all("""
            SELECT TOP 100
                pk_WCID, Name, Description, ContentDetail,
                CONVERT(varchar, StartDate, 103) as start_date,
                CONVERT(varchar, DueDate, 103) as due_date,
                AssignmentType, IsActive, LastModifiedBy
            FROM SMS_WeeklyContent_Dtl
            WHERE ISNULL(IsActive, 1) = 1
              AND (LastModifiedBy = ? OR ? IS NULL)
            ORDER BY pk_WCID DESC
        """, [str(user_id), str(user_id)])
        for r in rows:
            for col in ('Description', 'ContentDetail'):
                if r.get(col):
                    r[col] = ' '.join(re.sub(r'<[^>]+>', ' ', str(r[col])).split())
        return rows

    @staticmethod
    def save_weekly_content(form, user_id):
        name = safe_str(form.get('name'), 200)
        desc = safe_str(form.get('description'), 1000)
        detail = safe_str(form.get('content_detail'), 2000)
        sdate = safe_date_iso(form.get('start_date')) or datetime.now().strftime('%Y-%m-%d')
        ddate = safe_date_iso(form.get('due_date')) or sdate
        atype = safe_str(form.get('assignment_type'), 50) or 'Lecture Material'
        if not name:
            raise ValueError("Topic / Content Title is required.")
        return DB.execute("""
            INSERT INTO SMS_WeeklyContent_Dtl (
                Name, Description, ContentDetail, StartDate, DueDate,
                AllowLateSubmission, AssignmentType, IsActive, LastModifiedBy, LastModifiedDate
            ) VALUES (?, ?, ?, ?, ?, 0, ?, 1, ?, GETDATE())
        """, [name, desc, detail, sdate, ddate, atype, user_id])

    @staticmethod
    def get_notices():
        return DB.fetch_all("""
            SELECT TOP 100
                N.Pk_Noticid, N.NoticSubject, N.Contant, N.Attachment,
                CONVERT(varchar, N.sentdate, 103) as sent_date,
                N.Noticefor, N.Lastupdatedby, CL.collegename
            FROM SSSP_Notice_dtls N
            LEFT JOIN SMS_College_Mst CL ON N.fk_collegeid = CL.pk_collegeid
            WHERE ISNULL(N.isDactive, 0) = 0
            ORDER BY N.sentdate DESC, N.Pk_Noticid DESC
        """)

    @staticmethod
    def save_notice(form, user_id):
        subj = safe_str(form.get('subject'), 250)
        content = safe_str(form.get('content'), 3000)
        nfor = safe_str(form.get('notice_for'), 1) or 'A'
        if not subj or not content:
            raise ValueError("Notice Subject and Content are required.")
        return DB.execute("""
            INSERT INTO SSSP_Notice_dtls (
                NoticSubject, Contant, sentdate, isDactive, Lastupdatedby, Noticefor, IsSpecific
            ) VALUES (?, ?, GETDATE(), 0, ?, ?, 0)
        """, [subj, content, user_id, nfor])

    @staticmethod
    def get_advisor_students(emp_id, tab='PG', college_id=None, session_id=None, degree_id=None, semester_id=None, advisor_type_id=None):
        """Exact live StudentList_AdvisorWise.aspx query via SMS_Advisory_Committee_Dtl."""
        if str(tab).upper() == 'UG':
            return PortalExtModel.get_teacher_student_directory(emp_id, session_id)
        sql = """
            SELECT DISTINCT TOP 250
                S.pk_sid,
                ISNULL(NULLIF(LTRIM(RTRIM(S.enrollmentno)), ''), ISNULL(NULLIF(LTRIM(RTRIM(S.AdmissionNo)), ''), S.provisionalno)) as admission_no,
                S.fullname, S.fname,
                ISNULL(DG.degreename, '-') as degreename,
                ISNULL(CL.collegename, '-') as collegename,
                ISNULL(SM.semester_roman, '-') as semester_name,
                ISNULL(AST.statusname, '-') as advisor_type,
                SES.sessionname
            FROM SMS_Advisory_Committee_Dtl ACD
            INNER JOIN SMS_Advisory_Committee_Mst ACM ON ACD.fk_adcid = ACM.pk_adcid
            INNER JOIN SMS_Student_Mst S ON ACM.fk_stid = S.pk_sid
            LEFT JOIN SMS_Degree_Mst DG ON ACM.fk_degreeid = DG.pk_degreeid
            LEFT JOIN SMS_College_Mst CL ON ACM.fk_colgid = CL.pk_collegeid
            LEFT JOIN SMS_DegreeCycle_Mst DC ON S.fk_degreecycleidcurrent = DC.pk_degreecycleid
            LEFT JOIN SMS_Semester_Mst SM ON DC.fk_semesterid = SM.pk_semesterid
            LEFT JOIN SMS_AdvisoryStatus_Mst AST ON ACD.fk_statusid = AST.pk_stid
            LEFT JOIN SMS_AcademicSession_Mst SES ON ACM.fk_sessionid = SES.pk_sessionid
            WHERE ACD.fk_empid = ? AND ISNULL(S.IsRegCancel, 0) = 0
        """
        params = [emp_id]
        if college_id:
            sql += " AND ACM.fk_colgid = ?"
            params.append(safe_int(college_id))
        if session_id:
            sql += " AND ACM.fk_sessionid = ?"
            params.append(safe_int(session_id))
        if degree_id:
            sql += " AND ACM.fk_degreeid = ?"
            params.append(safe_int(degree_id))
        if semester_id:
            sql += " AND DC.fk_semesterid = ?"
            params.append(safe_int(semester_id))
        if advisor_type_id:
            sql += " AND ACD.fk_statusid = ?"
            params.append(safe_int(advisor_type_id))
        sql += " ORDER BY admission_no, S.fullname"
        return DB.fetch_all(sql, params)

    @staticmethod
    def get_teacher_student_directory(emp_id, session_id=None):
        courses = PortalExtModel.get_assigned_courses(emp_id, session_id)
        if not courses:
            return []
        sess_id = safe_int(session_id) if session_id else int(courses[0]['fk_sessionid'])
        return DB.fetch_all("""
            SELECT DISTINCT TOP 200
                ST.pk_sid, ISNULL(NULLIF(ST.AdmissionNo, ''), ST.provisionalno) as admission_no,
                ST.fullname, ST.fname, DG.degreename, CL.collegename,
                C.coursecode, C.coursename
            FROM SMS_TCourseAlloc_Mst M
            INNER JOIN SMS_TCourseAlloc_Dtl D ON M.pk_tcourseallocid = D.fk_tcourseallocid
            INNER JOIN SMS_StuCourseAllocation SCA ON SCA.fk_courseid = D.fk_courseid AND SCA.fk_dgacasessionid = M.fk_sessionid
            INNER JOIN SMS_Student_Mst ST ON SCA.fk_sturegid = ST.pk_sid
            INNER JOIN SMS_Course_Mst C ON D.fk_courseid = C.pk_courseid
            LEFT JOIN SMS_Degree_Mst DG ON ST.fk_degreeid = DG.pk_degreeid
            LEFT JOIN SMS_College_Mst CL ON ST.fk_collegeid = CL.pk_collegeid
            WHERE M.fk_employeeid = ? AND M.fk_sessionid = ?
            ORDER BY C.coursecode, ST.fullname
        """, [emp_id, sess_id])

    # ==========================================================================
    # SAR / ACR MODULE
    # ==========================================================================

    @staticmethod
    def get_sar_records(emp_id, fin_id=None):
        if not emp_id:
            return []
        sql = """
            SELECT TOP 50
                S.pk_sarid, S.fk_finid,
                E.empcode, E.empname, ISNULL(PDS.designation, DS.designation) as designation, DP.description as department,
                CONVERT(varchar, COALESCE(O.dateofjoining, (SELECT TOP 1 FA.DateofJoinning FROM sal_emp_promotion_increment_payrevision_detail FA WHERE FA.fk_empid = E.pk_empid AND LTRIM(RTRIM(FA.Status)) = 'F' ORDER BY FA.DateofJoinning ASC, FA.pk_proincid ASC)), 103) as doj_fmt,
                ISNULL(NULLIF(S.basicpay, 0), ISNULL(E.curbasic, 0)) as basicpay,
                ISNULL(NULLIF(S.gradepay, 0), ISNULL(E.gradepay, 0)) as gradepay,
                CAST(YEAR(F.date1) AS varchar) + '-' + CAST(YEAR(F.date2) AS varchar) as fin_year,
                ISNULL(C.description, 'General') as category_name,
                CONVERT(varchar, S.dated, 103) as submit_date,
                ISNULL(S.IsSubmit, 'N') as is_submit,
                ISNULL(S.FinalApproval, 0) as final_approval,
                G1.description as grade_reporting,
                G2.description as grade_reviewing,
                G3.description as grade_accepting,
                S.remarks, S.majorAdvisor, S.seminarsdelivered, S.materialdeveloped,
                S.PatentCopyright, S.VarietiesReleased, S.TechnologyDeveloped, S.IndicatePlan,
                S.AnnexureRptFileName, S.PerformRptFileName
            FROM SAR_Employee_Mst S
            LEFT JOIN SAL_Employee_Mst E ON S.fk_empid = E.pk_empid
            LEFT JOIN SAL_EmployeeOther_Details O ON E.pk_empid = O.fk_empid
            LEFT JOIN SAL_Designation_Mst DS ON E.fk_desgid = DS.pk_desgid
            LEFT JOIN SAL_Designation_Mst PDS ON E.fk_pdesgid = PDS.pk_desgid
            LEFT JOIN Department_Mst DP ON E.fk_deptid = DP.pk_deptid
            LEFT JOIN SAL_Financial_Year F ON S.fk_finid = F.pk_finid
            LEFT JOIN SAR_Category_Mst C ON S.fk_categoryid = C.pk_categoryid
            LEFT JOIN SAR_Grade_Mst G1 ON S.fk_sgradeid1 = G1.pk_sgradeid
            LEFT JOIN SAR_Grade_Mst G2 ON S.fk_sgradeid2 = G2.pk_sgradeid
            LEFT JOIN SAR_Grade_Mst G3 ON S.fk_sgradeid3 = G3.pk_sgradeid
            WHERE S.fk_empid = ? AND S.fk_categoryid = 1
        """
        params = [emp_id]
        if fin_id:
            sql += " AND S.fk_finid = ?"
            params.append(fin_id)
        sql += " ORDER BY CASE WHEN ISNULL(S.FinalApproval, 0) = 0 THEN 0 ELSE 1 END, F.date1 ASC, S.pk_sarid ASC"
        return DB.fetch_all(sql, params)

    @staticmethod
    def get_confidential_certificates(emp_id):
        """Exact live Emp_Confidential_Certificate.aspx query: FinalApproval = 1 ordered chronologically ascending."""
        if not emp_id:
            return []
        return DB.fetch_all("""
            SELECT
                S.pk_sarid, S.fk_finid,
                E.empcode, E.empname, ISNULL(PDS.designation, DS.designation) as designation,
                ISNULL(PDS.designation, ISNULL(DS_SAR.designation, DS.designation)) as sar_designation,
                DP.description as department,
                CONVERT(varchar, COALESCE(O.dateofjoining, (SELECT TOP 1 FA.DateofJoinning FROM sal_emp_promotion_increment_payrevision_detail FA WHERE FA.fk_empid = E.pk_empid AND LTRIM(RTRIM(FA.Status)) = 'F' ORDER BY FA.DateofJoinning ASC, FA.pk_proincid ASC)), 103) as doj_fmt,
                ISNULL(NULLIF(E.curbasic, 0), ISNULL(S.basicpay, 0)) as basicpay,
                CAST(YEAR(F.date1) AS varchar) + '-' + CAST(YEAR(F.date2) AS varchar) as fin_year,
                CONVERT(varchar, S.dated, 103) as submit_date,
                ISNULL(S.IsSubmit, 'N') as is_submit,
                ISNULL(S.FinalApproval, 0) as final_approval
            FROM SAR_Employee_Mst S
            LEFT JOIN SAL_Employee_Mst E ON S.fk_empid = E.pk_empid
            LEFT JOIN SAL_EmployeeOther_Details O ON E.pk_empid = O.fk_empid
            LEFT JOIN SAL_Designation_Mst DS ON E.fk_desgid = DS.pk_desgid
            LEFT JOIN SAL_Designation_Mst PDS ON E.fk_pdesgid = PDS.pk_desgid
            LEFT JOIN SAL_Designation_Mst DS_SAR ON S.fk_desgid = DS_SAR.pk_desgid
            LEFT JOIN Department_Mst DP ON E.fk_deptid = DP.pk_deptid
            LEFT JOIN SAL_Financial_Year F ON S.fk_finid = F.pk_finid
            WHERE S.fk_empid = ? AND ISNULL(S.FinalApproval, 0) = 1
            ORDER BY F.date1 ASC, S.pk_sarid ASC
        """, [emp_id])

    @staticmethod
    def save_sar_form(form, emp_id, user_id):
        fin_id = safe_str(form.get('fin_year'), 20)
        if not fin_id:
            raise ValueError("Please select a Financial Year.")
        emp = DB.fetch_one(
            "SELECT fk_ddoid, fk_desgid, fk_natureid, fk_gradeid, curbasic, gradepay FROM SAL_Employee_Mst WHERE pk_empid = ?",
            [emp_id]
        ) or {}
        d_id = date_id_15()
        is_sub = 'Y' if form.get('submit_final') == '1' else 'N'
        existing = DB.fetch_one("SELECT pk_sarid FROM SAR_Employee_Mst WHERE fk_empid = ? AND fk_finid = ?", [emp_id, fin_id])
        fields = [
            safe_str(form.get('majorAdvisor'), 500),
            safe_str(form.get('seminarsdelivered'), 500),
            safe_str(form.get('materialdeveloped'), 500),
            safe_str(form.get('PatentCopyright'), 500),
            safe_str(form.get('TechnologyDeveloped'), 500),
            safe_str(form.get('IndicatePlan'), 500),
            safe_str(form.get('remarks'), 500),
            is_sub,
        ]
        if existing:
            return DB.execute("""
                UPDATE SAR_Employee_Mst SET
                    majorAdvisor = ?, seminarsdelivered = ?, materialdeveloped = ?,
                    PatentCopyright = ?, TechnologyDeveloped = ?, IndicatePlan = ?,
                    remarks = ?, IsSubmit = ?, dated = GETDATE(),
                    fk_updUserID = ?, fk_updDateID = ?
                WHERE pk_sarid = ? AND fk_empid = ?
            """, fields + [user_id, d_id, existing['pk_sarid'], emp_id])
        return DB.execute("""
            INSERT INTO SAR_Employee_Mst (
                fk_ddoid, fk_categoryid, fk_finid, fk_empid, fk_desgid, fk_natureid, fk_gradeid,
                dated, basicpay, gradepay, majorAdvisor, seminarsdelivered, materialdeveloped,
                PatentCopyright, TechnologyDeveloped, IndicatePlan, remarks, IsSubmit,
                fk_insUserID, fk_updUserID, fk_insDateID, fk_updDateID
            ) VALUES (?, 1, ?, ?, ?, ?, ?, GETDATE(), ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """, [
            emp.get('fk_ddoid') or 'CO-1', fin_id, emp_id,
            emp.get('fk_desgid') or 'CO-1', emp.get('fk_natureid') or 'KG-1', emp.get('fk_gradeid') or 'CO-1',
            emp.get('curbasic') or 0, emp.get('gradepay') or 0,
            *fields, user_id, user_id, d_id, d_id
        ])

    @staticmethod
    def get_sar_full_dossier(sar_id):
        """Fetch complete Teaching/Non-Teaching SAR dossier across all SAR_* child tables."""
        sid = safe_int(sar_id)
        if not sid:
            return None
        mst = DB.fetch_one("""
            SELECT S.*, E.empcode, E.empname, E.fk_desgid as emp_desgid, E.fk_deptid as emp_deptid,
                   E.fK_DesignspecId as emp_specid,
                   DS.designation,
                   ISNULL(DS_SAR.designation, DS.designation) as sar_designation,
                   DP.description as department,
                   ISNULL(BR.Branchname, '') as specialization,
                   CONVERT(varchar, S.dated, 103) as submit_date_fmt,
                   CONVERT(varchar, COALESCE(O.dateofjoining, (SELECT TOP 1 FA.DateofJoinning FROM sal_emp_promotion_increment_payrevision_detail FA WHERE FA.fk_empid = E.pk_empid AND LTRIM(RTRIM(FA.Status)) = 'F' ORDER BY FA.DateofJoinning ASC, FA.pk_proincid ASC)), 103) as doj_fmt,
                   CONVERT(varchar, COALESCE(O.dateofjoining, (SELECT TOP 1 FA.DateofJoinning FROM sal_emp_promotion_increment_payrevision_detail FA WHERE FA.fk_empid = E.pk_empid AND LTRIM(RTRIM(FA.Status)) = 'F' ORDER BY FA.DateofJoinning ASC, FA.pk_proincid ASC)), 106) as doj_long_fmt,
                   CONVERT(varchar, S.JoiningPostDate, 103) as joining_post_fmt,
                   CONVERT(varchar, S.JoiningPostDate, 106) as joining_post_long_fmt,
                   ISNULL(NULLIF(S.basicpay, 0), ISNULL(E.curbasic, 0)) as eff_basic,
                   ISNULL(NULLIF(S.gradepay, 0), ISNULL(E.gradepay, 0)) as eff_gp,
                    CAST(YEAR(F.date1) AS varchar) + '-' + CAST(YEAR(F.date2) AS varchar) as fin_year,
                    ISNULL(C.description, 'General') as category_name,
                    ISNULL(DDO.Description, '') as ddo_name,
                    E1.empname as reporting_officer_name, E1.empcode as reporting_officer_code,
                    E2.empname as review_officer_name, E2.empcode as review_officer_code,
                    E3.empname as accepting_officer_name, E3.empcode as accepting_officer_code,
                    G1.description as grade_reporting, G2.description as grade_reviewing, G3.description as grade_accepting
             FROM SAR_Employee_Mst S
             INNER JOIN SAL_Employee_Mst E ON S.fk_empid = E.pk_empid
             LEFT JOIN SAL_EmployeeOther_Details O ON E.pk_empid = O.fk_empid
             LEFT JOIN SAL_Designation_Mst DS ON E.fk_desgid = DS.pk_desgid
             LEFT JOIN SAL_Designation_Mst DS_SAR ON S.fk_desgid = DS_SAR.pk_desgid
             LEFT JOIN Department_Mst DP ON E.fk_deptid = DP.pk_deptid
             LEFT JOIN SMS_BranchMst BR ON E.fK_DesignspecId = BR.Pk_BranchId
             LEFT JOIN DDO_Mst DDO ON S.fk_ddoid = DDO.pk_ddoid
             LEFT JOIN SAL_Employee_Mst E1 ON S.fk_empid1 = E1.pk_empid
             LEFT JOIN SAL_Employee_Mst E2 ON S.fk_empid2 = E2.pk_empid
             LEFT JOIN SAL_Employee_Mst E3 ON S.fk_empid3 = E3.pk_empid
             LEFT JOIN SAL_Financial_Year F ON S.fk_finid = F.pk_finid
            LEFT JOIN SAR_Category_Mst C ON S.fk_categoryid = C.pk_categoryid
            LEFT JOIN SAR_Grade_Mst G1 ON S.fk_sgradeid1 = G1.pk_sgradeid
            LEFT JOIN SAR_Grade_Mst G2 ON S.fk_sgradeid2 = G2.pk_sgradeid
            LEFT JOIN SAR_Grade_Mst G3 ON S.fk_sgradeid3 = G3.pk_sgradeid
            WHERE S.pk_sarid = ?
        """, [sid])
        if not mst:
            return None
        courses = DB.fetch_all("SELECT * FROM SAR_Employee_Courses WHERE fk_sarid = ? ORDER BY Semester, pk_trnid", [sid])
        courses_ind = [c for c in courses if (c.get('SharedIndependent') or 'Independent').strip().lower() != 'shared']
        courses_sh = [c for c in courses if (c.get('SharedIndependent') or '').strip().lower() == 'shared']
        research = DB.fetch_all("SELECT * FROM SAR_Employee_Research WHERE fk_sarid = ? ORDER BY pk_trnid", [sid])
        pubs = DB.fetch_all("SELECT * FROM SAR_Employee_Publication WHERE fk_sarid = ? ORDER BY sno, pk_trnid", [sid])
        pubs_naas = DB.fetch_all("SELECT * FROM SAR_Employee_PublicationNASS WHERE fk_sarid = ? ORDER BY sno, pk_trnid", [sid])
        extensions = DB.fetch_all("SELECT * FROM SAR_Employee_Extension WHERE fk_sarid = ? ORDER BY S_No, pk_trnid", [sid])
        activities = DB.fetch_all("SELECT * FROM SAR_Employee_Activity WHERE fk_sarid = ? ORDER BY orderby, pk_trnid", [sid])
        cmerib = DB.fetch_all("SELECT * FROM SAR_Employee_CMERIB WHERE fk_sarid = ? ORDER BY S_No, pk_tranid", [sid])
        nissw = DB.fetch_all("SELECT * FROM SAR_Employee_NISSW WHERE fk_sarid = ? ORDER BY pk_tranid", [sid])
        leaves = DB.fetch_all("""
            SELECT L.*,
                   COALESCE(CONVERT(varchar, TRY_CONVERT(date, L.fromdate, 103), 103), CONVERT(varchar, TRY_CONVERT(date, L.fromdate, 23), 103), L.fromdate) as from_fmt,
                   COALESCE(CONVERT(varchar, TRY_CONVERT(date, L.todate, 103), 103), CONVERT(varchar, TRY_CONVERT(date, L.todate, 23), 103), L.todate) as to_fmt
            FROM SAR_Leave_Details L
            WHERE L.fk_sarid = ?
            ORDER BY L.leaveid, L.pk_sldid
        """, [sid])
        leaves_by_cat = {1: [], 2: [], 3: [], 4: []}
        for lv in leaves:
            cid = safe_int(lv.get('leaveid'), 1, 1, 4)
            leaves_by_cat.setdefault(cid, []).append(lv)
        nt_eval = DB.fetch_one("""
            SELECT TOP 1 A.*, CONVERT(varchar, A.FromDate, 103) as from_fmt, CONVERT(varchar, A.ToDate, 103) as to_fmt,
                   G1.description as grade_desc, G2.description as grade_rpt_desc
            FROM SAR_NonTeaching_Employee A
            LEFT JOIN SAR_Grade_Mst G1 ON A.fk_sgradeid = G1.pk_sgradeid
            LEFT JOIN SAR_Grade_Mst G2 ON A.fk_sgradeid_Rpt = G2.pk_sgradeid
            WHERE A.fk_sarid = ?
            ORDER BY A.pk_sid DESC
        """, [sid])
        fc_eval = DB.fetch_one("""
            SELECT TOP 1 FC.*,
                   G1.description as grade_rpt_desc, G2.description as grade_acc_desc, G3.description as grade_final_desc,
                   CONVERT(varchar, FC.Dated_reporting, 103) as rpt_date_fmt,
                   CONVERT(varchar, FC.Dated_accepting, 103) as acc_date_fmt
            FROM SAR_FourthClass_Employee FC
            LEFT JOIN SAR_Grade_Mst G1 ON FC.fk_sgradeid_reporting = G1.pk_sgradeid
            LEFT JOIN SAR_Grade_Mst G2 ON FC.fk_sgradeid_accepting = G2.pk_sgradeid
            LEFT JOIN SAR_Grade_Mst G3 ON FC.fk_sgradeid_final = G3.pk_sgradeid
            WHERE FC.fk_sarid = ?
            ORDER BY FC.pk_sid DESC
        """, [sid])
        trns = DB.fetch_all("""
            SELECT T.*, E.empcode as approver_code, E.empname as approver_name,
                   G.description as grade_desc, CONVERT(varchar, T.dated, 103) as dated_fmt
            FROM SAR_Emp_Transaction_Details T
            LEFT JOIN SAL_Employee_Mst E ON T.fk_approverid = E.pk_empid
            LEFT JOIN SAR_Grade_Mst G ON TRY_CONVERT(int, T.fk_gradeid) = G.pk_sgradeid
            WHERE T.fk_sarid = ?
            ORDER BY ISNULL(T.ApprovalLevel, ISNULL(T.Level, 99)), T.pk_sardid
        """, [sid])
        return {
            'mst': mst, 'courses': courses,
            'courses_ind': courses_ind, 'courses_sh': courses_sh,
            'research': research,
            'pubs': pubs, 'pubs_naas': pubs_naas, 'extensions': extensions,
            'activities': activities, 'cmerib': cmerib, 'nissw': nissw,
            'leaves': leaves, 'leaves_by_cat': leaves_by_cat,
            'nt_eval': nt_eval, 'fc_eval': fc_eval, 'trns': trns,
        }

    @staticmethod
    def save_sar_full_dossier(sar_id, req_form, emp_id, user_id):
        """Persist every official Teaching SAR section (1 through 6) across SAR_Employee_Mst & all 9 child tables."""
        sid = safe_int(sar_id)
        if not sid:
            raise ValueError("Invalid SAR ID.")
        mst = DB.fetch_one("SELECT pk_sarid, fk_empid, fk_finid, ISNULL(IsSubmit,'N') as IsSubmit, ISNULL(FinalApproval,0) as FinalApproval FROM SAR_Employee_Mst WHERE pk_sarid = ?", [sid])
        if not mst:
            raise ValueError("SAR record not found.")
        if mst.get('IsSubmit') == 'Y' or mst.get('FinalApproval'):
            raise ValueError("SAR Form already submitted !")

        d_id = date_id_15()
        fin_id = mst.get('fk_finid') or ''
        is_sub = 'Y' if req_form.get('submit_final') == '1' else 'N'
        j_post = safe_date_iso(req_form.get('JoiningPostDate'))

        DB.execute("""
            UPDATE SAR_Employee_Mst SET
                JoiningPostDate = COALESCE(?, JoiningPostDate),
                PatentCopyright = ?, VarietiesReleased = ?, TechnologyDeveloped = ?,
                majorAdvisor = ?, seminarsdelivered = ?, materialdeveloped = ?,
                SchemeSubmitted = ?, IndicatePlan = ?, AHR = ?, remarks = ?,
                IsSubmit = ?, dated = GETDATE(),
                fk_updUserID = ?, fk_updDateID = ?
            WHERE pk_sarid = ?
        """, [
            j_post,
            safe_str(req_form.get('PatentCopyright'), 2000),
            safe_str(req_form.get('VarietiesReleased'), 2000),
            safe_str(req_form.get('TechnologyDeveloped'), 4000),
            safe_str(req_form.get('majorAdvisor'), 2000),
            safe_str(req_form.get('seminarsdelivered'), 2000),
            safe_str(req_form.get('materialdeveloped'), 2000),
            safe_str(req_form.get('SchemeSubmitted'), 3000),
            safe_str(req_form.get('IndicatePlan'), 4000),
            safe_str(req_form.get('AHR'), 2000),
            safe_str(req_form.get('remarks'), 1000),
            is_sub, user_id, d_id, sid,
        ])

        # 1(e) Leaves (categories 1..4) - live schema stores fromdate/todate as DD/MM/YYYY varchar(12) and nodays as int
        DB.execute("DELETE FROM SAR_Leave_Details WHERE fk_sarid = ?", [sid])
        for cat_id in (1, 2, 3, 4):
            f_list = req_form.getlist(f'leave_{cat_id}_from[]')
            t_list = req_form.getlist(f'leave_{cat_id}_to[]')
            d_list = req_form.getlist(f'leave_{cat_id}_days[]')
            for i in range(max(len(f_list), len(t_list), len(d_list))):
                fd_iso = safe_date_iso(f_list[i] if i < len(f_list) else '')
                td_iso = safe_date_iso(t_list[i] if i < len(t_list) else '')
                nd_int = safe_int(d_list[i] if i < len(d_list) else '', 0, 0, 3650)
                fd_dmy = datetime.strptime(fd_iso, '%Y-%m-%d').strftime('%d/%m/%Y') if fd_iso else None
                td_dmy = datetime.strptime(td_iso, '%Y-%m-%d').strftime('%d/%m/%Y') if td_iso else None
                if fd_iso and td_iso and not nd_int:
                    try:
                        dt1 = datetime.strptime(fd_iso, '%Y-%m-%d')
                        dt2 = datetime.strptime(td_iso, '%Y-%m-%d')
                        nd_int = max(1, (dt2 - dt1).days + 1)
                    except Exception:
                        nd_int = 0
                if fd_dmy or td_dmy or nd_int:
                    DB.execute(
                        "INSERT INTO SAR_Leave_Details (fk_sarid, leaveid, fromdate, todate, nodays) VALUES (?, ?, ?, ?, ?)",
                        [sid, cat_id, fd_dmy, td_dmy, nd_int if nd_int > 0 else None],
                    )

        # 2.1 Publications NAAS >= 6.0 (SAR_Employee_Publication)
        DB.execute("DELETE FROM SAR_Employee_Publication WHERE fk_sarid = ?", [sid])
        sno = 0
        for desc in req_form.getlist('pub_hi[]'):
            v = safe_str(desc, 3000)
            if v:
                sno += 1
                DB.execute("INSERT INTO SAR_Employee_Publication (fk_sarid, sno, description) VALUES (?, ?, ?)", [sid, sno, v])

        # 2.2 Publications NAAS < 6.0 (SAR_Employee_PublicationNASS)
        DB.execute("DELETE FROM SAR_Employee_PublicationNASS WHERE fk_sarid = ?", [sid])
        sno = 0
        for desc in req_form.getlist('pub_lo[]'):
            v = safe_str(desc, 3000)
            if v:
                sno += 1
                DB.execute("INSERT INTO SAR_Employee_PublicationNASS (fk_sarid, sno, description) VALUES (?, ?, ?)", [sid, sno, v])

        # 3(a)(i) Courses Taught: Independent & Shared (SAR_Employee_Courses)
        DB.execute("DELETE FROM SAR_Employee_Courses WHERE fk_sarid = ?", [sid])
        for mode_key, mode_val in (('ind', 'Independent'), ('sh', 'Shared')):
            sems = req_form.getlist(f'course_{mode_key}_sem[]')
            codes = req_form.getlist(f'course_{mode_key}_name[]')
            titles = req_form.getlist(f'course_{mode_key}_title[]')
            crs = req_form.getlist(f'course_{mode_key}_cr[]')
            stus = req_form.getlist(f'course_{mode_key}_stu[]')
            shws = req_form.getlist(f'course_{mode_key}_with[]') if mode_key == 'sh' else []
            for i in range(max(len(codes), len(titles))):
                cn = safe_str(codes[i] if i < len(codes) else '', 150)
                ct = safe_str(titles[i] if i < len(titles) else '', 300)
                ch = safe_str(crs[i] if i < len(crs) else '', 40)
                ns = safe_str(stus[i] if i < len(stus) else '', 20)
                sw = safe_str(shws[i] if i < len(shws) else '', 250)
                sm = safe_int(sems[i] if i < len(sems) else 1, 1, 1, 8)
                if cn or ct:
                    DB.execute("""
                        INSERT INTO SAR_Employee_Courses
                        (fk_sarid, semYear, course, title, creditHours, totLecture, totStu, Semester, SharedIndependent)
                        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """, [sid, fin_id, cn, ct, ch, sw or None, ns, sm, mode_val])

        # 3(b) Research Schemes (SAR_Employee_Research)
        DB.execute("DELETE FROM SAR_Employee_Research WHERE fk_sarid = ?", [sid])
        r_names = req_form.getlist('res_scheme[]')
        r_scis = req_form.getlist('res_scientist[]')
        r_pcs = req_form.getlist('res_pc[]')
        r_funds = req_form.getlist('res_funding[]')
        r_pos = req_form.getlist('res_pos[]')
        for i in range(max(len(r_names), len(r_scis))):
            sn = safe_str(r_names[i] if i < len(r_names) else '', 400)
            sc = safe_str(r_scis[i] if i < len(r_scis) else '', 250)
            pc = safe_str(r_pcs[i] if i < len(r_pcs) else '', 50)
            fn = safe_str(r_funds[i] if i < len(r_funds) else '', 150)
            pp = safe_str(r_pos[i] if i < len(r_pos) else '', 100)
            if sn or sc:
                DB.execute("""
                    INSERT INTO SAR_Employee_Research (fk_sarid, SchemeName, Scientistname, PC, FundingAgency, PresentPosition)
                    VALUES (?, ?, ?, ?, ?, ?)
                """, [sid, sn, sc, pc, fn, pp])

        # 3(c) Extension (SAR_Employee_Extension)
        DB.execute("DELETE FROM SAR_Employee_Extension WHERE fk_sarid = ?", [sid])
        sno = 0
        for ext in req_form.getlist('ext_desc[]'):
            v = safe_str(ext, 2000)
            if v:
                sno += 1
                DB.execute("INSERT INTO SAR_Employee_Extension (fk_sarid, S_No, Extension) VALUES (?, ?, ?)", [sid, sno, v])

        # 3(d) Capacity Building / CMERIB (SAR_Employee_CMERIB)
        DB.execute("DELETE FROM SAR_Employee_CMERIB WHERE fk_sarid = ?", [sid])
        sno = 0
        for cm in req_form.getlist('cmerib_desc[]'):
            v = safe_str(cm, 2000)
            if v:
                sno += 1
                DB.execute("INSERT INTO SAR_Employee_CMERIB (fk_sarid, S_No, Description) VALUES (?, ?, ?)", [sid, sno, v])

        # 5(i) National/International Symposia (SAR_Employee_NISSW)
        DB.execute("DELETE FROM SAR_Employee_NISSW WHERE fk_sarid = ?", [sid])
        for nw in req_form.getlist('nissw_desc[]'):
            v = safe_str(nw, 2000)
            if v:
                DB.execute("INSERT INTO SAR_Employee_NISSW (fk_sarid, Description) VALUES (?, ?)", [sid, v])

        # 6. Any Other Work Undertaken (SAR_Employee_Activity)
        DB.execute("DELETE FROM SAR_Employee_Activity WHERE fk_sarid = ?", [sid])
        sno = 0
        for ac in req_form.getlist('other_work[]'):
            v = safe_str(ac, 4000)
            if v:
                sno += 1
                DB.execute(
                    "INSERT INTO SAR_Employee_Activity (fk_sarid, Activity, description1, orderby) VALUES (?, 'Other', ?, ?)",
                    [sid, v, sno],
                )
        return True

    @staticmethod
    def save_sar_step(sar_id, step, req_form, emp_id, user_id, annexure_val=None, perform_val=None, remove_file=None, do_submit=False):
        """Exact live 3-step SAR_Form_Step1 / Step2 / Step3 persistence + file uploads + Send To submission."""
        sid = safe_int(sar_id)
        if not sid:
            raise ValueError("Invalid SAR ID.")
        mst = DB.fetch_one(
            "SELECT pk_sarid, fk_empid, fk_finid, ISNULL(IsSubmit,'N') as IsSubmit, ISNULL(FinalApproval,0) as FinalApproval FROM SAR_Employee_Mst WHERE pk_sarid = ?",
            [sid],
        )
        if not mst:
            raise ValueError("SAR record not found.")
        if mst.get('IsSubmit') == 'Y' or mst.get('FinalApproval'):
            raise ValueError("SAR Form already submitted !")

        d_id = date_id_15()
        fin_id = mst.get('fk_finid') or ''

        if step == 1:
            j_post = safe_date_iso(req_form.get('JoiningPostDate'))
            DB.execute("""
                UPDATE SAR_Employee_Mst
                SET JoiningPostDate = COALESCE(?, JoiningPostDate), dated = GETDATE(), fk_updUserID = ?, fk_updDateID = ?
                WHERE pk_sarid = ?
            """, [j_post, user_id, d_id, sid])

            DB.execute("DELETE FROM SAR_Leave_Details WHERE fk_sarid = ?", [sid])
            for cat_id in (1, 2, 3, 4):
                f_list = req_form.getlist(f'leave_{cat_id}_from[]')
                t_list = req_form.getlist(f'leave_{cat_id}_to[]')
                d_list = req_form.getlist(f'leave_{cat_id}_days[]')
                for i in range(max(len(f_list), len(t_list), len(d_list))):
                    fd_iso = safe_date_iso(f_list[i] if i < len(f_list) else '')
                    td_iso = safe_date_iso(t_list[i] if i < len(t_list) else '')
                    nd_int = safe_int(d_list[i] if i < len(d_list) else '', 0, 0, 3650)
                    fd_dmy = datetime.strptime(fd_iso, '%Y-%m-%d').strftime('%d/%m/%Y') if fd_iso else None
                    td_dmy = datetime.strptime(td_iso, '%Y-%m-%d').strftime('%d/%m/%Y') if td_iso else None
                    if fd_iso and td_iso and not nd_int:
                        try:
                            dt1 = datetime.strptime(fd_iso, '%Y-%m-%d')
                            dt2 = datetime.strptime(td_iso, '%Y-%m-%d')
                            nd_int = max(1, (dt2 - dt1).days + 1)
                        except Exception:
                            nd_int = 0
                    if fd_dmy or td_dmy or nd_int:
                        DB.execute(
                            "INSERT INTO SAR_Leave_Details (fk_sarid, leaveid, fromdate, todate, nodays) VALUES (?, ?, ?, ?, ?)",
                            [sid, cat_id, fd_dmy, td_dmy, nd_int if nd_int > 0 else None],
                        )

            DB.execute("DELETE FROM SAR_Employee_Publication WHERE fk_sarid = ?", [sid])
            sno = 0
            for desc in req_form.getlist('pub_hi[]'):
                v = safe_str(desc, 50000)
                if v:
                    sno += 1
                    DB.execute("INSERT INTO SAR_Employee_Publication (fk_sarid, sno, description) VALUES (?, ?, ?)", [sid, sno, v])

            DB.execute("DELETE FROM SAR_Employee_PublicationNASS WHERE fk_sarid = ?", [sid])
            sno = 0
            for desc in req_form.getlist('pub_lo[]'):
                v = safe_str(desc, 50000)
                if v:
                    sno += 1
                    DB.execute("INSERT INTO SAR_Employee_PublicationNASS (fk_sarid, sno, description) VALUES (?, ?, ?)", [sid, sno, v])

        elif step == 2:
            DB.execute("""
                UPDATE SAR_Employee_Mst
                SET PatentCopyright = ?, VarietiesReleased = ?, TechnologyDeveloped = ?,
                    majorAdvisor = ?, seminarsdelivered = ?, materialdeveloped = ?,
                    dated = GETDATE(), fk_updUserID = ?, fk_updDateID = ?
                WHERE pk_sarid = ?
            """, [
                safe_str(req_form.get('PatentCopyright'), 50000),
                safe_str(req_form.get('VarietiesReleased'), 50000),
                safe_str(req_form.get('TechnologyDeveloped'), 50000),
                safe_str(req_form.get('majorAdvisor'), 50000),
                safe_str(req_form.get('seminarsdelivered'), 50000),
                safe_str(req_form.get('materialdeveloped'), 50000),
                user_id, d_id, sid,
            ])

            DB.execute("DELETE FROM SAR_Employee_Courses WHERE fk_sarid = ?", [sid])
            for mode_key, mode_val in (('ind', 'Independent'), ('sh', 'Shared')):
                sems = req_form.getlist(f'course_{mode_key}_sem[]')
                codes = req_form.getlist(f'course_{mode_key}_name[]')
                titles = req_form.getlist(f'course_{mode_key}_title[]')
                crs = req_form.getlist(f'course_{mode_key}_cr[]')
                stus = req_form.getlist(f'course_{mode_key}_stu[]')
                shws = req_form.getlist(f'course_{mode_key}_with[]') if mode_key == 'sh' else []
                for i in range(max(len(codes), len(titles))):
                    cn = safe_str(codes[i] if i < len(codes) else '', 5000)
                    ct = safe_str(titles[i] if i < len(titles) else '', 5000)
                    ch = safe_str(crs[i] if i < len(crs) else '', 20)
                    ns = safe_str(stus[i] if i < len(stus) else '', 20)
                    sw = safe_str(shws[i] if i < len(shws) else '', 5000)
                    sm = safe_int(sems[i] if i < len(sems) else 1, 1, 1, 8)
                    if cn or ct:
                        DB.execute("""
                            INSERT INTO SAR_Employee_Courses
                            (fk_sarid, semYear, course, title, creditHours, totLecture, totStu, Semester, SharedIndependent)
                            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                        """, [sid, fin_id, cn, ct, ch, sw or None, ns, sm, mode_val])

        elif step == 3:
            if remove_file == 'annexure':
                DB.execute("UPDATE SAR_Employee_Mst SET AnnexureRptFileName = NULL, fk_updUserID = ?, fk_updDateID = ? WHERE pk_sarid = ?", [user_id, d_id, sid])
            elif remove_file == 'performance':
                DB.execute("UPDATE SAR_Employee_Mst SET PerformRptFileName = NULL, fk_updUserID = ?, fk_updDateID = ? WHERE pk_sarid = ?", [user_id, d_id, sid])

            DB.execute("""
                UPDATE SAR_Employee_Mst
                SET SchemeSubmitted = ?, IndicatePlan = ?, AHR = ?,
                    AnnexureRptFileName = COALESCE(?, AnnexureRptFileName),
                    PerformRptFileName = COALESCE(?, PerformRptFileName),
                    dated = GETDATE(), fk_updUserID = ?, fk_updDateID = ?
                WHERE pk_sarid = ?
            """, [
                safe_str(req_form.get('SchemeSubmitted'), 50000),
                safe_str(req_form.get('IndicatePlan'), 50000),
                safe_str(req_form.get('AHR'), 50000),
                annexure_val,
                perform_val,
                user_id, d_id, sid,
            ])

            DB.execute("DELETE FROM SAR_Employee_Research WHERE fk_sarid = ?", [sid])
            r_names = req_form.getlist('res_scheme[]')
            r_scis = req_form.getlist('res_scientist[]')
            r_pcs = req_form.getlist('res_pc[]')
            r_funds = req_form.getlist('res_funding[]')
            r_pos = req_form.getlist('res_pos[]')
            for i in range(max(len(r_names), len(r_scis))):
                sn = safe_str(r_names[i] if i < len(r_names) else '', 50000)
                sc = safe_str(r_scis[i] if i < len(r_scis) else '', 50000)
                pc = safe_str(r_pcs[i] if i < len(r_pcs) else '', 100)
                fn = safe_str(r_funds[i] if i < len(r_funds) else '', 500)
                pp = safe_str(r_pos[i] if i < len(r_pos) else '', 500)
                if sn or sc:
                    DB.execute("""
                        INSERT INTO SAR_Employee_Research (fk_sarid, SchemeName, Scientistname, PC, FundingAgency, PresentPosition)
                        VALUES (?, ?, ?, ?, ?, ?)
                    """, [sid, sn, sc, pc, fn, pp])

            DB.execute("DELETE FROM SAR_Employee_Extension WHERE fk_sarid = ?", [sid])
            sno = 0
            for ext in req_form.getlist('ext_desc[]'):
                v = safe_str(ext, 50000)
                if v:
                    sno += 1
                    DB.execute("INSERT INTO SAR_Employee_Extension (fk_sarid, S_No, Extension) VALUES (?, ?, ?)", [sid, sno, v])

            DB.execute("DELETE FROM SAR_Employee_CMERIB WHERE fk_sarid = ?", [sid])
            sno = 0
            for cm in req_form.getlist('cmerib_desc[]'):
                v = safe_str(cm, 50000)
                if v:
                    sno += 1
                    DB.execute("INSERT INTO SAR_Employee_CMERIB (fk_sarid, S_No, Description) VALUES (?, ?, ?)", [sid, sno, v])

            DB.execute("DELETE FROM SAR_Employee_NISSW WHERE fk_sarid = ?", [sid])
            for nw in req_form.getlist('nissw_desc[]'):
                v = safe_str(nw, 50000)
                if v:
                    DB.execute("INSERT INTO SAR_Employee_NISSW (fk_sarid, Description) VALUES (?, ?)", [sid, v])

            DB.execute("DELETE FROM SAR_Employee_Activity WHERE fk_sarid = ?", [sid])
            sno = 0
            for ac in req_form.getlist('other_work[]'):
                v = safe_str(ac, 50000)
                if v:
                    sno += 1
                    DB.execute(
                        "INSERT INTO SAR_Employee_Activity (fk_sarid, Activity, description1, orderby) VALUES (?, 'Other', ?, ?)",
                        [sid, v, sno],
                    )

            if do_submit:
                send_to = safe_str(req_form.get('send_to_empid'), 30)
                if not send_to:
                    raise ValueError("Please select a 'Send To' reviewing officer before final SUBMIT.")
                DB.execute(
                    "UPDATE SAR_Employee_Mst SET IsSubmit = 'Y', fk_empid1 = ?, dated = GETDATE(), fk_updUserID = ?, fk_updDateID = ? WHERE pk_sarid = ?",
                    [send_to, user_id, d_id, sid],
                )
                has_trn = DB.fetch_one(
                    "SELECT TOP 1 pk_sardid FROM SAR_Emp_Transaction_Details WHERE fk_sarid = ? AND fk_approverid = ?",
                    [sid, send_to],
                )
                if not has_trn:
                    DB.execute("""
                        INSERT INTO SAR_Emp_Transaction_Details (fk_sarid, fk_empid, fk_approverid, Status, Level, ApprovalLevel)
                        VALUES (?, ?, ?, 'Pending', 1, 1)
                    """, [sid, mst['fk_empid'], send_to])
        return True

    @staticmethod
    def create_sar_year_entry(emp_id, fin_id, user_id, category_id=1, approver_emp_id=None, class_type=None):
        """Exact live SAR_Form.aspx / ACR_Form.aspx / ACR_Performa_ClassD.aspx SAVE action."""
        fin_id = safe_str(fin_id, 20)
        if not fin_id or not emp_id:
            raise ValueError("Employee and Financial Year are required.")
        cls_val = (class_type or '').strip().upper() or None
        if cls_val == 'D':
            existing = DB.fetch_one(
                "SELECT pk_sarid FROM SAR_Employee_Mst WHERE fk_empid = ? AND fk_finid = ? AND fk_categoryid = ? AND UPPER(ISNULL(classtype,'')) = 'D'",
                [emp_id, fin_id, int(category_id)]
            )
        else:
            existing = DB.fetch_one(
                "SELECT pk_sarid FROM SAR_Employee_Mst WHERE fk_empid = ? AND fk_finid = ? AND fk_categoryid = ? AND UPPER(ISNULL(classtype,'')) <> 'D'",
                [emp_id, fin_id, int(category_id)]
            )
        if existing:
            return existing['pk_sarid'], False
        emp = DB.fetch_one(
            "SELECT fk_ddoid, fk_desgid, fk_natureid, fk_gradeid, curbasic, gradepay FROM SAL_Employee_Mst WHERE pk_empid = ?",
            [emp_id]
        ) or {}
        d_id = date_id_15()
        DB.execute("""
            INSERT INTO SAR_Employee_Mst (
                fk_ddoid, fk_categoryid, fk_finid, fk_empid, fk_desgid, fk_natureid, fk_gradeid,
                dated, basicpay, gradepay, IsSubmit, FinalApproval, classtype,
                fk_insUserID, fk_updUserID, fk_insDateID, fk_updDateID
            ) VALUES (?, ?, ?, ?, ?, ?, ?, GETDATE(), ?, ?, 'N', 0, ?, ?, ?, ?, ?)
        """, [
            emp.get('fk_ddoid') or 'CO-1', int(category_id), fin_id, emp_id,
            emp.get('fk_desgid') or 'CO-1', emp.get('fk_natureid') or 'KG-1', emp.get('fk_gradeid') or 'CO-1',
            emp.get('curbasic') or 0, emp.get('gradepay') or 0, cls_val,
            user_id, user_id, d_id, d_id
        ])
        sar_id = DB.fetch_scalar(
            "SELECT MAX(pk_sarid) FROM SAR_Employee_Mst WHERE fk_empid = ? AND fk_finid = ? AND fk_categoryid = ?",
            [emp_id, fin_id, int(category_id)]
        )
        if sar_id and int(category_id) == 2:
            app_val = str(approver_emp_id or '').strip()
            DB.execute("""
                INSERT INTO SAR_Emp_Transaction_Details (fk_sarid, fk_empid, fk_approverid, Status, Level, ApprovalLevel)
                VALUES (?, ?, ?, 'Pending', 1, 1)
            """, [sar_id, emp_id, app_val])
        return sar_id, True

    @staticmethod
    def delete_draft_sar(sar_id, emp_id, is_approver=False, is_admin=False):
        sid = safe_int(sar_id)
        if not sid:
            return False
        rec = DB.fetch_one("SELECT fk_empid, ISNULL(IsSubmit,'N') as IsSubmit, ISNULL(FinalApproval,0) as FinalApproval FROM SAR_Employee_Mst WHERE pk_sarid = ?", [sid])
        if not rec or rec.get('IsSubmit') == 'Y' or rec.get('FinalApproval'):
            return False
        if not (is_admin or (emp_id and str(rec.get('fk_empid')) == str(emp_id)) or is_approver):
            return False
        DB.execute("DELETE FROM SAR_Emp_Transaction_Details WHERE fk_sarid = ?", [sid])
        DB.execute("DELETE FROM SAR_NonTeaching_Employee WHERE fk_sarid = ?", [sid])
        DB.execute("DELETE FROM SAR_FourthClass_Employee WHERE fk_sarid = ?", [sid])
        DB.execute("DELETE FROM SAR_Employee_Mst WHERE pk_sarid = ?", [sid])
        return True

    @staticmethod
    def submit_sar_review_comment(sar_id, approver_emp_id, grade_id, integrity, service_delivery, remarks,
                                  sard_id=None, forward_to_emp_id=None, is_final_approval=False,
                                  committee_upload=None, user_id=None):
        """
        Complete multi-level HOD -> Dean -> VC review/forwarding/final-approval transition
        matching live SAR_ReviewedForm.aspx (SAR_Emp_Transaction_Details + SAR_Employee_Mst).
        """
        sid = safe_int(sar_id)
        if not sid:
            raise ValueError("Invalid SAR ID.")
        app_id = str(approver_emp_id or '').strip()
        if not app_id:
            raise PermissionError("You are not an assigned reviewer for this SAR.")
        tid = safe_int(sard_id, 0)
        if tid:
            trn = DB.fetch_one(
                "SELECT TOP 1 * FROM SAR_Emp_Transaction_Details WHERE pk_sardid = ? AND fk_sarid = ? AND fk_approverid = ?",
                [tid, sid, app_id]
            )
        else:
            trn = DB.fetch_one(
                "SELECT TOP 1 * FROM SAR_Emp_Transaction_Details WHERE fk_sarid = ? AND fk_approverid = ? ORDER BY pk_sardid DESC",
                [sid, app_id]
            )
        if not trn:
            raise PermissionError("You are not an assigned reviewer for this SAR.")
        if (trn.get('Status') or '').strip().lower() == 'success':
            raise ValueError("You have already submitted status !")

        gid = safe_int(grade_id, 0)
        if not gid:
            raise ValueError("Please select a Grade.")
        fwd_id = safe_str(forward_to_emp_id, 30)
        if not is_final_approval and not fwd_id:
            raise ValueError("Please either select a 'Send To' officer to forward, or check 'Final Approval'.")
        if not is_final_approval and fwd_id == app_id:
            raise ValueError("You cannot forward a SAR to yourself.")

        d_id = date_id_15()
        cur_lvl = safe_int(trn.get('ApprovalLevel') or trn.get('Level'), 1, 1, 20)
        rem_clean = safe_str(remarks, 1000)
        int_clean = safe_str(integrity, 100)
        srv_clean = safe_str(service_delivery, 50)

        DB.execute("""
            UPDATE SAR_Emp_Transaction_Details
            SET fk_gradeid = ?, Reputation_for_integrity = ?, CheckServDelivery = ?,
                remarks = ?, CommitteeUpload = COALESCE(?, CommitteeUpload),
                Status = 'Success', dated = GETDATE()
            WHERE pk_sardid = ? AND fk_approverid = ?
        """, [str(gid), int_clean, srv_clean, rem_clean, committee_upload, trn['pk_sardid'], app_id])

        if committee_upload:
            DB.execute(
                "UPDATE SAR_Employee_Mst SET CommitteeUploaded = ?, fk_updUserID = ?, fk_updDateID = ? WHERE pk_sarid = ?",
                [committee_upload, user_id or app_id, d_id, sid],
            )

        if is_final_approval:
            DB.execute("""
                UPDATE SAR_Employee_Mst
                SET FinalApproval = 1, FinalApprovalId = ?,
                    fk_sgradeid3 = ?, graderemarks3 = ?,
                    Reputation_for_integrity = COALESCE(NULLIF(?, ''), Reputation_for_integrity),
                    fk_updUserID = ?, fk_updDateID = ?
                WHERE pk_sarid = ?
            """, [app_id, gid, rem_clean, int_clean, user_id or app_id, d_id, sid])
        else:
            # Record level 1/2 grade summary & insert next ApprovalLevel Pending row
            if cur_lvl == 1:
                DB.execute(
                    "UPDATE SAR_Employee_Mst SET fk_sgradeid1 = ?, graderemarks1 = ?, dated1 = GETDATE(), fk_updUserID = ?, fk_updDateID = ? WHERE pk_sarid = ?",
                    [gid, rem_clean, user_id or app_id, d_id, sid],
                )
            else:
                DB.execute(
                    "UPDATE SAR_Employee_Mst SET fk_sgradeid2 = ?, graderemarks2 = ?, fk_updUserID = ?, fk_updDateID = ? WHERE pk_sarid = ?",
                    [gid, rem_clean, user_id or app_id, d_id, sid],
                )
            next_lvl = cur_lvl + 1
            DB.execute("""
                INSERT INTO SAR_Emp_Transaction_Details (fk_sarid, fk_empid, fk_approverid, Status, Level, ApprovalLevel)
                VALUES (?, ?, ?, 'Pending', ?, ?)
            """, [sid, trn.get('fk_empid'), fwd_id, next_lvl, next_lvl])
        return True

    @staticmethod
    def save_acr_nonteaching_eval(form, sar_id, approver_emp_id, user_id):
        """Persist exact 21-field live ACR_Form.aspx & ACR_Performa_ClassD.aspx evaluation modal."""
        sid = safe_int(sar_id)
        if not sid:
            raise ValueError("Invalid ACR record ID.")
        rec = DB.fetch_one("SELECT pk_sarid, fk_empid, classtype FROM SAR_Employee_Mst WHERE pk_sarid = ?", [sid])
        if not rec:
            raise ValueError("ACR master record not found.")
        fdate = safe_date_iso(form.get('from_date'))
        tdate = safe_date_iso(form.get('to_date'))
        grade_id = safe_int(form.get('grade_id'), 0)
        remarks = safe_str(form.get('remarks'), 500)
        if not fdate or not tdate or not grade_id:
            raise ValueError("From Date, To Date, and Grade are required.")
        d_id = date_id_15()
        vals = [
            safe_str(form.get('industry'), 200),
            safe_str(form.get('workneatness'), 50),
            safe_str(form.get('capacity'), 50),
            safe_str(form.get('dutydevotion'), 50),
            safe_str(form.get('workdisposalquickness'), 50),
            safe_str(form.get('discipline'), 200),
            safe_str(form.get('attitudetoseniors'), 200),
            safe_str(form.get('attitudetoequals'), 200),
            safe_str(form.get('attitudetojuniors'), 200),
            safe_str(form.get('punctuality'), 200),
            safe_str(form.get('integrity'), 200),
            'Yes' if form.get('availableonoffdays') == 'Yes' else 'No',
            safe_str(form.get('defects'), 200),
            'Yes' if form.get('fitforpromotion') == 'Yes' else 'No',
            'Yes' if form.get('timelyservices') == 'Yes' else 'No',
            safe_str(form.get('progressmade'), 200),
            grade_id,
            fdate,
            tdate,
            safe_str(form.get('ReadWritePHE'), 100),
            safe_str(form.get('PreparedToRetain'), 50),
        ]
        existing = DB.fetch_one("SELECT TOP 1 pk_sid FROM SAR_NonTeaching_Employee WHERE fk_sarid = ?", [sid])
        if existing:
            DB.execute("""
                UPDATE SAR_NonTeaching_Employee
                SET industry=?, workneatness=?, capacity=?, dutydevotion=?, workdisposalquickness=?,
                    discipline=?, attitudetoseniors=?, attitudetoequals=?, attitudetojuniors=?,
                    punctuality=?, integrity=?, availableonoffdays=?, defects=?, fitforpromotion=?,
                    timelyservices=?, progressmade=?, fk_sgradeid=?, FromDate=?, ToDate=?,
                    ReadWritePHE=?, PreparedToRetain=?,
                    Dated=GETDATE(), fk_updUserID=?, fk_updDateID=?
                WHERE pk_sid = ?
            """, vals + [user_id, d_id, existing['pk_sid']])
        else:
            DB.execute("""
                INSERT INTO SAR_NonTeaching_Employee (
                    fk_sarid, fk_empid, industry, workneatness, capacity, dutydevotion, workdisposalquickness,
                    discipline, attitudetoseniors, attitudetoequals, attitudetojuniors,
                    punctuality, integrity, availableonoffdays, defects, fitforpromotion,
                    timelyservices, progressmade, fk_sgradeid, FromDate, ToDate,
                    ReadWritePHE, PreparedToRetain,
                    Dated, fk_insUserID, fk_updUserID, fk_insDateID, fk_updDateID
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, GETDATE(), ?, ?, ?, ?)
            """, [sid, rec['fk_empid']] + vals + [user_id, user_id, d_id, d_id])

        app_val = str(approver_emp_id or '').strip()
        cur_trn = DB.fetch_one(
            "SELECT TOP 1 pk_sardid, COALESCE(ApprovalLevel, [Level], 1) as lvl FROM SAR_Emp_Transaction_Details WHERE fk_sarid = ? AND ISNULL(fk_approverid, '') = ? ORDER BY pk_sardid DESC",
            [sid, app_val]
        )
        if cur_trn:
            DB.execute("""
                UPDATE SAR_Emp_Transaction_Details
                SET fk_gradeid = ?, remarks = ?, Status = 'Success', dated = GETDATE()
                WHERE pk_sardid = ?
            """, [str(grade_id), remarks, cur_trn['pk_sardid']])
            cur_lvl = safe_int(cur_trn.get('lvl'), 1, 1, 20)
        else:
            cur_lvl = 1

        is_final = (form.get('is_final_approval') == '1')
        send_to = safe_str(form.get('send_to_empid'), 30)
        if is_final:
            DB.execute(
                "UPDATE SAR_Employee_Mst SET IsSubmit = 'Y', FinalApproval = 1, FinalApprovalId = ?, fk_updUserID = ?, fk_updDateID = ? WHERE pk_sarid = ?",
                [app_val or user_id, user_id, d_id, sid],
            )
            DB.execute("UPDATE SAR_NonTeaching_Employee SET fk_sgradeid_Accept = ? WHERE fk_sarid = ?", [grade_id, sid])
        else:
            DB.execute(
                "UPDATE SAR_Employee_Mst SET IsSubmit = 'Y', fk_updUserID = ?, fk_updDateID = ? WHERE pk_sarid = ?",
                [user_id, d_id, sid],
            )
            if send_to and send_to != app_val:
                DB.execute("""
                    INSERT INTO SAR_Emp_Transaction_Details (fk_sarid, fk_empid, fk_approverid, Status, Level, ApprovalLevel)
                    VALUES (?, ?, ?, 'Pending', ?, ?)
                """, [sid, rec['fk_empid'], send_to, cur_lvl + 1, cur_lvl + 1])
        return True

    @staticmethod
    def get_sar_for_review(emp_id, is_admin=False, fin_id=None, category_id=None, class_type=None):
        """
        Exact live SAR_ReviewedForm.aspx / ACR_Form.aspx / ACR_Performa_ClassD.aspx query.
        Strictly filters on ISNULL(T.fk_approverid, '') = emp_id WITHOUT DISTINCT so every
        assigned review transaction row (pk_sardid) matches live counts identically:
          - hauadmin (emp_id=''): Teaching=0, ACR NT=28, ACR ClassD=3
          - HAU00212 (ES-271): Teaching CO-18=9, CO-17=12, ACR NT=1
          - HAU00245 (ES-347): Teaching CO-18=76, CO-17=66, ACR NT=31, ACR ClassD=7
          - HAU00405 (ES-821): Teaching CO-18=463
        """
        app_val = str(emp_id or '').strip()
        sql = """
            SELECT
                T.pk_sardid,
                S.pk_sarid, S.fk_empid, E.empcode, E.empname,
                ISNULL(PDS.designation, DS.designation) as designation,
                DP.description as department,
                CONVERT(varchar, COALESCE(O.dateofjoining, (SELECT TOP 1 FA.DateofJoinning FROM sal_emp_promotion_increment_payrevision_detail FA WHERE FA.fk_empid = E.pk_empid AND LTRIM(RTRIM(FA.Status)) = 'F' ORDER BY FA.DateofJoinning ASC, FA.pk_proincid ASC)), 103) as doj_fmt,
                ISNULL(NULLIF(S.basicpay, 0), ISNULL(E.curbasic, 0)) as basicpay,
                ISNULL(NULLIF(S.gradepay, 0), ISNULL(E.gradepay, 0)) as gradepay,
                S.fk_finid, S.fk_categoryid, S.classtype,
                CAST(YEAR(F.date1) AS varchar) + '-' + CAST(YEAR(F.date2) AS varchar) as fin_year,
                CONVERT(varchar, S.dated, 103) as submit_date,
                ISNULL(S.IsSubmit, 'N') as is_submit,
                ISNULL(S.FinalApproval, 0) as final_approval,
                G1.description as grade_reporting, G2.description as grade_reviewing,
                S.graderemarks1, S.graderemarks2,
                S.AnnexureRptFileName, S.PerformRptFileName, S.CommitteeUploaded,
                ISNULL(T.Status, 'Pending') as my_review_status,
                COALESCE(T.ApprovalLevel, T.[Level], 1) as my_level,
                T.CommitteeUpload as committee_upload
            FROM SAR_Emp_Transaction_Details T
            INNER JOIN SAR_Employee_Mst S ON T.fk_sarid = S.pk_sarid
            INNER JOIN SAL_Employee_Mst E ON S.fk_empid = E.pk_empid
            LEFT JOIN SAL_EmployeeOther_Details O ON E.pk_empid = O.fk_empid
            LEFT JOIN SAL_Designation_Mst DS ON E.fk_desgid = DS.pk_desgid
            LEFT JOIN SAL_Designation_Mst PDS ON E.fk_pdesgid = PDS.pk_desgid
            LEFT JOIN Department_Mst DP ON E.fk_deptid = DP.pk_deptid
            LEFT JOIN SAL_Financial_Year F ON S.fk_finid = F.pk_finid
            LEFT JOIN SAR_Grade_Mst G1 ON S.fk_sgradeid1 = G1.pk_sgradeid
            LEFT JOIN SAR_Grade_Mst G2 ON S.fk_sgradeid2 = G2.pk_sgradeid
            WHERE ISNULL(T.fk_approverid, '') = ?
        """
        params = [app_val]
        if category_id is not None:
            sql += " AND S.fk_categoryid = ?"
            params.append(int(category_id))
            if int(category_id) == 1:
                sql += " AND S.IsSubmit = 'Y'"
        if class_type == 'D':
            sql += " AND UPPER(ISNULL(S.classtype, '')) = 'D'"
        elif class_type == 'NT':
            sql += " AND UPPER(ISNULL(S.classtype, '')) <> 'D'"
        if fin_id:
            sql += " AND S.fk_finid = ?"
            params.append(fin_id)
        sql += " ORDER BY T.pk_sardid ASC"
        return DB.fetch_all(sql, params)

    @staticmethod
    def get_sar_report_employees(emp_id=None, is_admin=False):
        """Employees for SAR Report dropdown (live: EmpName | EmpCode ordered by empname)."""
        if is_admin or not emp_id:
            return DB.fetch_all("""
                SELECT DISTINCT E.pk_empid, E.empcode, E.empname,
                       ISNULL(PDS.designation, DS.designation) as designation
                FROM SAR_Employee_Mst S
                INNER JOIN SAL_Employee_Mst E ON S.fk_empid = E.pk_empid
                LEFT JOIN SAL_Designation_Mst DS ON E.fk_desgid = DS.pk_desgid
                LEFT JOIN SAL_Designation_Mst PDS ON E.fk_pdesgid = PDS.pk_desgid
                WHERE S.fk_categoryid = 1 AND S.IsSubmit = 'Y'
                ORDER BY E.empname ASC, E.empcode ASC
            """)
        return DB.fetch_all("""
            SELECT DISTINCT E.pk_empid, E.empcode, E.empname,
                   ISNULL(PDS.designation, DS.designation) as designation
            FROM SAR_Employee_Mst S
            INNER JOIN SAL_Employee_Mst E ON S.fk_empid = E.pk_empid
            LEFT JOIN SAL_Designation_Mst DS ON E.fk_desgid = DS.pk_desgid
            LEFT JOIN SAL_Designation_Mst PDS ON E.fk_pdesgid = PDS.pk_desgid
            WHERE S.fk_categoryid = 1 AND S.IsSubmit = 'Y'
              AND (
                  S.fk_empid = ?
                  OR EXISTS (SELECT 1 FROM SAR_Emp_Transaction_Details T WHERE T.fk_sarid = S.pk_sarid AND T.fk_approverid = ?)
                  OR EXISTS (SELECT 1 FROM Department_Mst D WHERE D.pk_deptid = E.fk_deptid AND D.Hod_Id = ?)
              )
            ORDER BY E.empname ASC, E.empcode ASC
        """, [emp_id, emp_id, emp_id])

    @staticmethod
    def get_sar_report_rows(target_emp_id):
        """Exact live SAR_Report.aspx grid rows for a selected employee."""
        if not target_emp_id:
            return []
        return DB.fetch_all("""
            SELECT
                S.pk_sarid, S.fk_empid, E.empcode, E.empname,
                ISNULL(PDS.designation, DS.designation) as designation,
                DP.description as department,
                CONVERT(varchar, COALESCE(O.dateofjoining, (SELECT TOP 1 FA.DateofJoinning FROM sal_emp_promotion_increment_payrevision_detail FA WHERE FA.fk_empid = E.pk_empid AND LTRIM(RTRIM(FA.Status)) = 'F' ORDER BY FA.DateofJoinning ASC, FA.pk_proincid ASC)), 103) as doj_fmt,
                CAST(YEAR(F.date1) AS varchar) + '-' + CAST(YEAR(F.date2) AS varchar) as fin_year,
                ISNULL(NULLIF(S.basicpay, 0), ISNULL(E.curbasic, 0)) as basicpay,
                CONVERT(varchar, S.dated, 103) as submit_date,
                ISNULL(S.IsSubmit, 'N') as is_submit,
                ISNULL(S.FinalApproval, 0) as final_approval,
                S.AnnexureRptFileName, S.PerformRptFileName, S.CommitteeUploaded
            FROM SAR_Employee_Mst S
            INNER JOIN SAL_Employee_Mst E ON S.fk_empid = E.pk_empid
            LEFT JOIN SAL_EmployeeOther_Details O ON E.pk_empid = O.fk_empid
            LEFT JOIN SAL_Designation_Mst DS ON E.fk_desgid = DS.pk_desgid
            LEFT JOIN SAL_Designation_Mst PDS ON E.fk_pdesgid = PDS.pk_desgid
            LEFT JOIN Department_Mst DP ON E.fk_deptid = DP.pk_deptid
            LEFT JOIN SAL_Financial_Year F ON S.fk_finid = F.pk_finid
            WHERE S.fk_empid = ? AND S.fk_categoryid = 1 AND S.IsSubmit = 'Y'
            ORDER BY F.date1 ASC, S.pk_sarid ASC
        """, [target_emp_id])

    @staticmethod
    def get_sar_controller_rows(fin_id=None, cat_id=None, dept_id=None, emp_query=None):
        """Controller-level SAR report search across FY / Category / Department / Employee."""
        where = ["S.IsSubmit = 'Y'"]
        params = []
        if fin_id:
            where.append("S.fk_finid = ?")
            params.append(fin_id)
        if cat_id:
            where.append("S.fk_categoryid = ?")
            params.append(int(cat_id))
        if dept_id:
            where.append("E.fk_deptid = ?")
            params.append(dept_id)
        if emp_query:
            where.append("(E.empcode LIKE ? OR E.empname LIKE ?)")
            params.extend([f"%{emp_query}%", f"%{emp_query}%"])
        return DB.fetch_all(f"""
            SELECT TOP 500
                S.pk_sarid, S.fk_empid, E.empcode, E.empname,
                ISNULL(PDS.designation, DS.designation) as designation,
                DP.description as department,
                CONVERT(varchar, COALESCE(O.dateofjoining, (SELECT TOP 1 FA.DateofJoinning FROM sal_emp_promotion_increment_payrevision_detail FA WHERE FA.fk_empid = E.pk_empid AND LTRIM(RTRIM(FA.Status)) = 'F' ORDER BY FA.DateofJoinning ASC, FA.pk_proincid ASC)), 103) as doj_fmt,
                CAST(YEAR(F.date1) AS varchar) + '-' + CAST(YEAR(F.date2) AS varchar) as fin_year,
                ISNULL(C.description, 'Teaching') as category_name,
                ISNULL(NULLIF(S.basicpay, 0), ISNULL(E.curbasic, 0)) as basicpay,
                CONVERT(varchar, S.dated, 103) as submit_date,
                ISNULL(S.IsSubmit, 'N') as is_submit,
                ISNULL(S.FinalApproval, 0) as final_approval,
                S.AnnexureRptFileName, S.PerformRptFileName, S.CommitteeUploaded
            FROM SAR_Employee_Mst S
            INNER JOIN SAL_Employee_Mst E ON S.fk_empid = E.pk_empid
            LEFT JOIN SAL_EmployeeOther_Details O ON E.pk_empid = O.fk_empid
            LEFT JOIN SAL_Designation_Mst DS ON E.fk_desgid = DS.pk_desgid
            LEFT JOIN SAL_Designation_Mst PDS ON E.fk_pdesgid = PDS.pk_desgid
            LEFT JOIN Department_Mst DP ON E.fk_deptid = DP.pk_deptid
            LEFT JOIN SAL_Financial_Year F ON S.fk_finid = F.pk_finid
            LEFT JOIN SAR_Category_Mst C ON S.fk_categoryid = C.pk_categoryid
            WHERE {' AND '.join(where)}
            ORDER BY F.date1 DESC, E.empname ASC
        """, params)

    @staticmethod
    def get_sar_undo_employees(undo_mode='final'):
        """Exact live SAR_Form_UndoSubmit.aspx Employee dropdown."""
        cond = "ISNULL(S.FinalApproval, 0) = 1" if undo_mode == 'final' else "S.IsSubmit = 'Y' AND ISNULL(S.FinalApproval, 0) = 0"
        return DB.fetch_all(f"""
            SELECT DISTINCT E.pk_empid, E.empcode, E.empname,
                   ISNULL(PDS.designation, DS.designation) as designation
            FROM SAR_Employee_Mst S
            INNER JOIN SAL_Employee_Mst E ON S.fk_empid = E.pk_empid
            LEFT JOIN SAL_Designation_Mst DS ON E.fk_desgid = DS.pk_desgid
            LEFT JOIN SAL_Designation_Mst PDS ON E.fk_pdesgid = PDS.pk_desgid
            WHERE {cond}
            ORDER BY E.empname ASC, E.empcode ASC
        """)

    @staticmethod
    def get_sar_undo_rows(target_emp_id, undo_mode='final'):
        """Exact live SAR_Form_UndoSubmit.aspx grid rows."""
        if not target_emp_id:
            return []
        cond = "ISNULL(S.FinalApproval, 0) = 1" if undo_mode == 'final' else "S.IsSubmit = 'Y' AND ISNULL(S.FinalApproval, 0) = 0"
        return DB.fetch_all(f"""
            SELECT
                S.pk_sarid, S.fk_empid, E.empcode, E.empname,
                ISNULL(PDS.designation, DS.designation) as designation,
                DP.description as department,
                CONVERT(varchar, COALESCE(O.dateofjoining, (SELECT TOP 1 FA.DateofJoinning FROM sal_emp_promotion_increment_payrevision_detail FA WHERE FA.fk_empid = E.pk_empid AND LTRIM(RTRIM(FA.Status)) = 'F' ORDER BY FA.DateofJoinning ASC, FA.pk_proincid ASC)), 103) as doj_fmt,
                CAST(YEAR(F.date1) AS varchar) + '-' + CAST(YEAR(F.date2) AS varchar) as fin_year,
                ISNULL(NULLIF(S.basicpay, 0), ISNULL(E.curbasic, 0)) as basicpay,
                ISNULL(S.IsSubmit, 'N') as is_submit,
                ISNULL(S.FinalApproval, 0) as final_approval
            FROM SAR_Employee_Mst S
            INNER JOIN SAL_Employee_Mst E ON S.fk_empid = E.pk_empid
            LEFT JOIN SAL_EmployeeOther_Details O ON E.pk_empid = O.fk_empid
            LEFT JOIN SAL_Designation_Mst DS ON E.fk_desgid = DS.pk_desgid
            LEFT JOIN SAL_Designation_Mst PDS ON E.fk_pdesgid = PDS.pk_desgid
            LEFT JOIN Department_Mst DP ON E.fk_deptid = DP.pk_deptid
            LEFT JOIN SAL_Financial_Year F ON S.fk_finid = F.pk_finid
            WHERE S.fk_empid = ? AND {cond}
            ORDER BY F.date1 ASC, S.pk_sarid ASC
        """, [target_emp_id])

    @staticmethod
    def undo_sar_submit(sar_id, emp_id, user_id, is_admin=False, undo_mode='unapproved'):
        sid = safe_int(sar_id)
        if not sid:
            return False
        d_id = date_id_15()
        if is_admin:
            if undo_mode == 'final':
                DB.execute(
                    "UPDATE SAR_Employee_Mst SET IsSubmit = 'N', FinalApproval = 0, FinalApprovalId = NULL, fk_updUserID = ?, fk_updDateID = ? WHERE pk_sarid = ?",
                    [user_id, d_id, sid]
                )
            else:
                DB.execute(
                    "UPDATE SAR_Employee_Mst SET IsSubmit = 'N', fk_updUserID = ?, fk_updDateID = ? WHERE pk_sarid = ? AND ISNULL(FinalApproval, 0) = 0",
                    [user_id, d_id, sid]
                )
            DB.execute("DELETE FROM SAR_Emp_Transaction_Details WHERE fk_sarid = ? AND ISNULL(Status, 'Pending') = 'Pending'", [sid])
            return True
        return DB.execute(
            "UPDATE SAR_Employee_Mst SET IsSubmit = 'N', fk_updUserID = ?, fk_updDateID = ? WHERE pk_sarid = ? AND fk_empid = ? AND ISNULL(FinalApproval, 0) = 0",
            [user_id, d_id, sid, emp_id]
        )

    @staticmethod
    def get_employee_sar_status(acr_sar='SAR', fin_id=None, emp_code=None):
        """
        Exact live EmployeeSar_Status.aspx query:
        Returns (emp_info, rows) with columns: Approved By | Approval Level Status | Submit Status | Approved Level.
        """
        code = safe_str(emp_code, 30)
        if not code:
            return None, []
        emp = DB.fetch_one("""
            SELECT E.pk_empid, E.empcode, E.empname, ISNULL(PDS.designation, DS.designation) as designation, DP.description as department
            FROM SAL_Employee_Mst E
            LEFT JOIN SAL_Designation_Mst DS ON E.fk_desgid = DS.pk_desgid
            LEFT JOIN SAL_Designation_Mst PDS ON E.fk_pdesgid = PDS.pk_desgid
            LEFT JOIN Department_Mst DP ON E.fk_deptid = DP.pk_deptid
            WHERE UPPER(LTRIM(RTRIM(E.empcode))) = UPPER(?)
        """, [code])
        if not emp:
            return None, []
        cat_id = 2 if (acr_sar or '').upper() == 'ACR' else 1
        where = ["S.fk_empid = ?", "S.fk_categoryid = ?"]
        params = [emp['pk_empid'], cat_id]
        if fin_id:
            where.append("S.fk_finid = ?")
            params.append(fin_id)
        rows = DB.fetch_all(f"""
            SELECT
                T.pk_sardid, S.pk_sarid,
                ISNULL(A.empname, ISNULL(T.fk_approverid, '-')) as approved_by,
                ISNULL(T.Status, 'Pending') as approval_status,
                CASE WHEN ISNULL(S.IsSubmit, 'N') = 'Y' THEN 'Yes' ELSE 'No' END as submit_status,
                COALESCE(T.ApprovalLevel, T.[Level], 1) as approved_level,
                CAST(YEAR(F.date1) AS varchar) + '-' + CAST(YEAR(F.date2) AS varchar) as fin_year
            FROM SAR_Emp_Transaction_Details T
            INNER JOIN SAR_Employee_Mst S ON T.fk_sarid = S.pk_sarid
            LEFT JOIN SAL_Employee_Mst A ON T.fk_approverid = A.pk_empid
            LEFT JOIN SAL_Financial_Year F ON S.fk_finid = F.pk_finid
            WHERE {' AND '.join(where)}
            ORDER BY F.date1 DESC, COALESCE(T.ApprovalLevel, T.[Level], 99) ASC, T.pk_sardid ASC
        """, params)
        return emp, rows

    @staticmethod
    def get_acr_nonteaching(emp_id, is_admin=False):
        if is_admin:
            return DB.fetch_all("""
                SELECT TOP 100
                    A.pk_sid, E.empcode, E.empname,
                    CONVERT(varchar, A.FromDate, 103) as from_date,
                    CONVERT(varchar, A.ToDate, 103) as to_date,
                    A.industry, A.discipline, A.integrity, A.punctuality,
                    G1.description as grade_self, G2.description as grade_rpt,
                    CONVERT(varchar, A.Dated, 103) as dated_fmt
                FROM SAR_NonTeaching_Employee A
                LEFT JOIN SAL_Employee_Mst E ON A.fk_empid = E.pk_empid
                LEFT JOIN SAR_Grade_Mst G1 ON A.fk_sgradeid = G1.pk_sgradeid
                LEFT JOIN SAR_Grade_Mst G2 ON A.fk_sgradeid_Rpt = G2.pk_sgradeid
                ORDER BY A.pk_sid DESC
            """)
        return DB.fetch_all("""
            SELECT TOP 50
                A.pk_sid, E.empcode, E.empname,
                CONVERT(varchar, A.FromDate, 103) as from_date,
                CONVERT(varchar, A.ToDate, 103) as to_date,
                A.industry, A.discipline, A.integrity, A.punctuality,
                G1.description as grade_self, G2.description as grade_rpt,
                CONVERT(varchar, A.Dated, 103) as dated_fmt
            FROM SAR_NonTeaching_Employee A
            LEFT JOIN SAL_Employee_Mst E ON A.fk_empid = E.pk_empid
            LEFT JOIN SAR_Grade_Mst G1 ON A.fk_sgradeid = G1.pk_sgradeid
            LEFT JOIN SAR_Grade_Mst G2 ON A.fk_sgradeid_Rpt = G2.pk_sgradeid
            WHERE A.fk_empid = ?
            ORDER BY A.pk_sid DESC
        """, [emp_id])

    @staticmethod
    def get_teacher_performas(emp_id, is_admin=False):
        base_sql = """
            SELECT TOP 100
                M.PK_TPerformaID, M.Fk_SessionID, M.Name, M.Fathers_HusbandName, M.PostHeld,
                CONVERT(varchar, M.DateOFJoiningSchool, 23) as doj_iso,
                CONVERT(varchar, M.DateOFJoiningSchool, 105) as doj_dmy,
                CONVERT(varchar, M.fromDate, 23) as from_iso,
                CONVERT(varchar, M.Todate, 23) as to_iso,
                CONVERT(varchar, M.fromDate, 103) as from_date,
                CONVERT(varchar, M.Todate, 103) as to_date,
                M.InnovativeMethods, M.SpecialAchievements,
                ISNULL(M.IsSubmit, 0) as IsSubmit,
                ISNULL(M.status, CASE WHEN ISNULL(M.IsSubmit, 0) = 1 THEN 'Pending' ELSE 'Draft' END) as status,
                M.Remarks, M.FK_EmpID, M.Fk_PrincipalID
            FROM ACR_TeacherPerforma_Mst M
        """
        if is_admin or not emp_id:
            return DB.fetch_all(base_sql + " ORDER BY M.PK_TPerformaID ASC")
        return DB.fetch_all(base_sql + " WHERE M.FK_EmpID = ? OR M.Fk_PrincipalID = ? ORDER BY M.PK_TPerformaID DESC", [emp_id, emp_id])

    @staticmethod
    def get_teacher_performa_by_id(pid):
        tid = safe_int(pid)
        if not tid:
            return None
        mst = DB.fetch_one("""
            SELECT M.*,
                   CONVERT(varchar, M.DateOFJoiningSchool, 103) as doj_fmt,
                   CONVERT(varchar, M.DateOFJoiningSchool, 105) as doj_dmy,
                   CONVERT(varchar, M.fromDate, 103) as from_fmt,
                   CONVERT(varchar, M.Todate, 103) as to_fmt
            FROM ACR_TeacherPerforma_Mst M
            WHERE M.PK_TPerformaID = ?
        """, [tid])
        if not mst:
            return None
        exam_rows = DB.fetch_all(
            "SELECT * FROM ACR_TeacherPerforma_Details WHERE FK_TPerformaID = ? ORDER BY PK_TPerformaID_trn ASC",
            [tid],
        )
        appr = DB.fetch_one(
            "SELECT TOP 1 * FROM ACR_TeacherPerformaApproval_Mst WHERE FK_TPerformaID = ? ORDER BY PK_TApprovalID DESC",
            [tid],
        )
        appr_exams = []
        if appr:
            appr_exams = DB.fetch_all(
                "SELECT * FROM ACR_TeacherPerformaApproval_details WHERE FK_TApprovalID = ? ORDER BY PK_Approval_trn ASC",
                [appr['PK_TApprovalID']],
            )
        return {'mst': mst, 'exam_rows': exam_rows, 'appr': appr, 'appr_exams': appr_exams}

    @staticmethod
    def save_teacher_performa(form, emp_id, edit_id=None):
        fdate = safe_date_iso(form.get('fromDate'))
        tdate = safe_date_iso(form.get('Todate'))
        doj = safe_date_iso(form.get('DateOFJoiningSchool'))
        if not (fdate and tdate and doj):
            raise ValueError("From Date, To Date, and Date Of Joining In School are required.")
        is_sub = 1 if form.get('IsSubmit') == '1' else 0
        vals = [
            safe_str(form.get('session_id'), 30),
            safe_str(form.get('Name'), 150),
            safe_str(form.get('Fathers_HusbandName'), 150),
            safe_str(form.get('PostHeld'), 150),
            doj,
            safe_str(form.get('AcadmicsProfessionalTraining'), 1000),
            safe_str(form.get('DetailsOFTrainingAttended'), 1000),
            safe_str(form.get('Detailsofactivitiesoutofclass'), 1000),
            safe_str(form.get('DetailsOfSelfParticipation'), 1000),
            safe_str(form.get('DetailsOfCooperation'), 1000),
            safe_str(form.get('DetailsOfEfforts'), 1000),
            safe_str(form.get('MaintainTeachersDiary'), 500),
            safe_str(form.get('TeacherAidsAdequately'), 1000),
            safe_str(form.get('AdequatelyCorrected'), 500),
            safe_str(form.get('InnovativeMethods'), 1000),
            safe_str(form.get('AdditionalResponsibility'), 1000),
            safe_str(form.get('ContributionInOverallImprovement'), 1000),
            safe_str(form.get('ImprovingDiscipline'), 1000),
            safe_str(form.get('SpecialAchievements'), 1000),
            fdate, tdate, is_sub,
            safe_str(form.get('Fk_PrincipalID'), 30) or 'CB-3135',
            'Pending' if is_sub else 'Draft',
        ]
        eid = safe_int(edit_id, 0)
        if eid:
            DB.execute("""
                UPDATE ACR_TeacherPerforma_Mst SET
                    Fk_SessionID=?, Name=?, Fathers_HusbandName=?, PostHeld=?, DateOFJoiningSchool=?,
                    AcadmicsProfessionalTraining=?, DetailsOFTrainingAttended=?, Detailsofactivitiesoutofclass=?,
                    DetailsOfSelfParticipation=?, DetailsOfCooperation=?, DetailsOfEfforts=?,
                    MaintainTeachersDiary=?, TeacherAidsAdequately=?, AdequatelyCorrected=?,
                    InnovativeMethods=?, AdditionalResponsibility=?, ContributionInOverallImprovement=?,
                    ImprovingDiscipline=?, SpecialAchievements=?, fromDate=?, Todate=?, IsSubmit=?,
                    Fk_PrincipalID=?, status=?
                WHERE PK_TPerformaID = ? AND ISNULL(IsSubmit, 0) = 0
            """, vals + [eid])
            pid = eid
        else:
            DB.execute("""
                INSERT INTO ACR_TeacherPerforma_Mst (
                    Fk_SessionID, Name, Fathers_HusbandName, PostHeld, DateOFJoiningSchool,
                    AcadmicsProfessionalTraining, DetailsOFTrainingAttended, Detailsofactivitiesoutofclass,
                    DetailsOfSelfParticipation, DetailsOfCooperation, DetailsOfEfforts,
                    MaintainTeachersDiary, TeacherAidsAdequately, AdequatelyCorrected,
                    InnovativeMethods, AdditionalResponsibility, ContributionInOverallImprovement,
                    ImprovingDiscipline, SpecialAchievements, fromDate, Todate, IsSubmit,
                    Fk_PrincipalID, status, FK_EmpID
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """, vals + [emp_id or ''])
            pid = DB.fetch_scalar("SELECT MAX(PK_TPerformaID) FROM ACR_TeacherPerforma_Mst")

        if pid:
            DB.execute("DELETE FROM ACR_TeacherPerforma_Details WHERE FK_TPerformaID = ?", [pid])
            ex_names = form.getlist('exam_name[]')
            ex_subjs = form.getlist('exam_subj[]')
            ex_tots = form.getlist('exam_total[]')
            ex_pass = form.getlist('exam_passed[]')
            ex_pcts = form.getlist('exam_pct[]')
            for i in range(max(len(ex_names), len(ex_subjs))):
                en = safe_str(ex_names[i] if i < len(ex_names) else '', 150)
                es = safe_str(ex_subjs[i] if i < len(ex_subjs) else '', 150)
                et = safe_int(ex_tots[i] if i < len(ex_tots) else 0, 0, 0, 99999)
                ep = safe_str(ex_pass[i] if i < len(ex_pass) else '', 20)
                ec = safe_str(ex_pcts[i] if i < len(ex_pcts) else '', 20)
                if en or es:
                    DB.execute("""
                        INSERT INTO ACR_TeacherPerforma_Details
                        (FK_TPerformaID, NameOFExaminations, SubjectTaught, TotalStudent, StudentPassed, Pass_Per_Age)
                        VALUES (?, ?, ?, ?, ?, ?)
                    """, [pid, en, es, et, ep, ec])
        return pid

    @staticmethod
    def delete_teacher_performa(pid, emp_id, is_admin=False):
        tid = safe_int(pid)
        if not tid:
            return False
        rec = DB.fetch_one("SELECT FK_EmpID, ISNULL(IsSubmit, 0) as IsSubmit FROM ACR_TeacherPerforma_Mst WHERE PK_TPerformaID = ?", [tid])
        if not rec or rec.get('IsSubmit'):
            return False
        if not (is_admin or (emp_id and str(rec.get('FK_EmpID')) == str(emp_id))):
            return False
        DB.execute("DELETE FROM ACR_TeacherPerforma_Details WHERE FK_TPerformaID = ?", [tid])
        DB.execute("DELETE FROM ACR_TeacherPerforma_Mst WHERE PK_TPerformaID = ?", [tid])
        return True

    @staticmethod
    def save_teacher_approval(pid, form, approver_emp_id):
        """Exact live ACR_ApprovalForm.aspx SAVE handler (ACR_TeacherPerformaApproval_Mst + details)."""
        tid = safe_int(pid)
        if not tid:
            raise ValueError("Invalid Teacher Performa ID.")
        st = safe_str(form.get('status'), 30)
        if st not in ('Forward To', 'Approved', 'Rejected'):
            raise ValueError("Please select Status (Forward To / Approved / Rejected).")
        vals = [
            safe_str(form.get('AcadmicsProfessionalTraining'), 1000),
            safe_str(form.get('DetailsOFTrainingAttended'), 1000),
            safe_str(form.get('Detailsofactivitiesoutofclass'), 1000),
            safe_str(form.get('DetailsOfSelfParticipation'), 1000),
            safe_str(form.get('DetailsOfCooperation'), 1000),
            safe_str(form.get('DetailsOfEfforts'), 1000),
            safe_str(form.get('teacherResponsible'), 500),
            safe_str(form.get('teacherShownImprovment'), 500),
            safe_str(form.get('Punctuality'), 500),
            safe_str(form.get('Industry'), 500),
            safe_str(form.get('Honesty'), 500),
            safe_str(form.get('RelationInPrincipalAndOtherTeachers'), 500),
            safe_str(form.get('RelationInGeneral'), 500),
            safe_str(form.get('BehaviourWithStudents'), 500),
            safe_str(form.get('ImprovementOfSchool'), 500),
            safe_str(form.get('LatestTechnologyTeaching'), 500),
            safe_str(form.get('StepsForWeakerBrilliantStudent'), 500),
            safe_str(form.get('TeacherAvailable'), 500),
            safe_str(form.get('PhysicalEducation'), 500),
            safe_str(form.get('ContributionActivity'), 500),
            safe_str(form.get('Defects'), 500),
            safe_str(form.get('SpecialAchievements'), 500),
            safe_str(form.get('ServiceDispose'), 500),
            safe_str(form.get('FitnessForPromotion'), 500),
            safe_str(form.get('OverallGrading'), 100),
            safe_str(form.get('SendTo'), 30),
            st,
            approver_emp_id or '',
        ]
        existing = DB.fetch_one("SELECT TOP 1 PK_TApprovalID FROM ACR_TeacherPerformaApproval_Mst WHERE FK_TPerformaID = ?", [tid])
        if existing:
            aid = existing['PK_TApprovalID']
            DB.execute("""
                UPDATE ACR_TeacherPerformaApproval_Mst SET
                    AcadmicsProfessionalTraining=?, DetailsOFTrainingAttended=?, Detailsofactivitiesoutofclass=?,
                    DetailsOfSelfParticipation=?, DetailsOfCooperation=?, DetailsOfEfforts=?,
                    teacherResponsible=?, teacherShownImprovment=?, Punctuality=?, Industry=?, Honesty=?,
                    RelationInPrincipalAndOtherTeachers=?, RelationInGeneral=?, BehaviourWithStudents=?,
                    ImprovementOfSchool=?, LatestTechnologyTeaching=?, StepsForWeakerBrilliantStudent=?,
                    TeacherAvailable=?, PhysicalEducation=?, ContributionActivity=?, Defects=?,
                    SpecialAchievements=?, ServiceDispose=?, FitnessForPromotion=?, OverallGrading=?,
                    SendTo=?, status=?, fk_aprrovalid=?
                WHERE PK_TApprovalID = ?
            """, vals + [aid])
        else:
            DB.execute("""
                INSERT INTO ACR_TeacherPerformaApproval_Mst (
                    FK_TPerformaID, AcadmicsProfessionalTraining, DetailsOFTrainingAttended, Detailsofactivitiesoutofclass,
                    DetailsOfSelfParticipation, DetailsOfCooperation, DetailsOfEfforts,
                    teacherResponsible, teacherShownImprovment, Punctuality, Industry, Honesty,
                    RelationInPrincipalAndOtherTeachers, RelationInGeneral, BehaviourWithStudents,
                    ImprovementOfSchool, LatestTechnologyTeaching, StepsForWeakerBrilliantStudent,
                    TeacherAvailable, PhysicalEducation, ContributionActivity, Defects,
                    SpecialAchievements, ServiceDispose, FitnessForPromotion, OverallGrading,
                    SendTo, status, fk_aprrovalid
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """, [tid] + vals)
            aid = DB.fetch_scalar("SELECT MAX(PK_TApprovalID) FROM ACR_TeacherPerformaApproval_Mst WHERE FK_TPerformaID = ?", [tid])

        if aid:
            DB.execute("DELETE FROM ACR_TeacherPerformaApproval_details WHERE FK_TApprovalID = ?", [aid])
            a_ex = form.getlist('appr_exam[]')
            a_sub = form.getlist('appr_subj[]')
            a_no = form.getlist('appr_examinees[]')
            a_pct = form.getlist('appr_pct[]')
            a_brd = form.getlist('appr_board[]')
            a_dif = form.getlist('appr_diff[]')
            for i in range(max(len(a_ex), len(a_sub))):
                en = safe_str(a_ex[i] if i < len(a_ex) else '', 150)
                es = safe_str(a_sub[i] if i < len(a_sub) else '', 150)
                if en or es:
                    DB.execute("""
                        INSERT INTO ACR_TeacherPerformaApproval_details
                        (FK_TApprovalID, NameOFExaminations, SubjectTaught, NoOfExaminee, Pass_Per_Age, BoardSchoolPassAge, Differences)
                        VALUES (?, ?, ?, ?, ?, ?, ?)
                    """, [
                        aid, en, es,
                        safe_str(a_no[i] if i < len(a_no) else '', 30),
                        safe_str(a_pct[i] if i < len(a_pct) else '', 30),
                        safe_str(a_brd[i] if i < len(a_brd) else '', 30),
                        safe_str(a_dif[i] if i < len(a_dif) else '', 50),
                    ])

        DB.execute(
            "UPDATE ACR_TeacherPerforma_Mst SET status = ?, IsApproved = ?, fk_aprrovalid = ? WHERE PK_TPerformaID = ?",
            [st, 1 if st == 'Approved' else 0, approver_emp_id or '', tid],
        )
        return aid

    @staticmethod
    def get_grade_a_performas(emp_id, is_admin=False):
        """Exact live GradeAPerforma.aspx grid using SAR_GradeAEmp_Transaction_Details.fk_approverid."""
        app_val = str(emp_id or '').strip()
        return DB.fetch_all("""
            SELECT
                T.pk_gradeAsardid,
                G.pk_gradeAsarid, G.fk_empid, E.empcode, E.empname,
                ISNULL(PDS.designation, DS.designation) as designation,
                DP.description as department,
                CONVERT(varchar, COALESCE(O.dateofjoining, (SELECT TOP 1 FA.DateofJoinning FROM sal_emp_promotion_increment_payrevision_detail FA WHERE FA.fk_empid = E.pk_empid AND LTRIM(RTRIM(FA.Status)) = 'F' ORDER BY FA.DateofJoinning ASC, FA.pk_proincid ASC)), 103) as doj_fmt,
                CAST(YEAR(F.date1) AS varchar) + '-' + CAST(YEAR(F.date2) AS varchar) as fin_year,
                ISNULL(NULLIF(G.basicpay, 0), ISNULL(E.curbasic, 0)) as basicpay,
                ISNULL(NULLIF(G.gradepay, 0), ISNULL(E.gradepay, 0)) as gradepay,
                CONVERT(varchar, G.dated, 103) as submit_date,
                ISNULL(G.IsSubmit, 'N') as is_submit,
                ISNULL(G.FinalApproval, 0) as FinalApproval,
                ISNULL(T.Status, 'Pending') as my_status,
                G.remarks
            FROM SAR_GradeAEmp_Transaction_Details T
            INNER JOIN SAR_GradeA_Employee_Mst G ON T.fk_gradeAsarid = G.pk_gradeAsarid
            LEFT JOIN SAL_Employee_Mst E ON G.fk_empid = E.pk_empid
            LEFT JOIN SAL_EmployeeOther_Details O ON E.pk_empid = O.fk_empid
            LEFT JOIN SAL_Designation_Mst DS ON E.fk_desgid = DS.pk_desgid
            LEFT JOIN SAL_Designation_Mst PDS ON E.fk_pdesgid = PDS.pk_desgid
            LEFT JOIN Department_Mst DP ON E.fk_deptid = DP.pk_deptid
            LEFT JOIN SAL_Financial_Year F ON G.fk_finid = F.pk_finid
            WHERE ISNULL(T.fk_approverid, '') = ?
            ORDER BY T.pk_gradeAsardid ASC
        """, [app_val])

    @staticmethod
    def create_grade_a_entry(target_emp_id, fin_id, approver_emp_id, user_id):
        fin_id = safe_str(fin_id, 20)
        if not (target_emp_id and fin_id):
            raise ValueError("Employee and Financial Year are required.")
        existing = DB.fetch_one(
            "SELECT pk_gradeAsarid FROM SAR_GradeA_Employee_Mst WHERE fk_empid = ? AND fk_finid = ?",
            [target_emp_id, fin_id],
        )
        if existing:
            return existing['pk_gradeAsarid'], False
        emp = DB.fetch_one(
            "SELECT fk_ddoid, fk_desgid, fk_natureid, fk_gradeid, curbasic, gradepay FROM SAL_Employee_Mst WHERE pk_empid = ?",
            [target_emp_id],
        ) or {}
        d_id = date_id_15()
        DB.execute("""
            INSERT INTO SAR_GradeA_Employee_Mst (
                fk_ddoid, fk_categoryid, fk_finid, fk_empid, fk_desgid, fk_natureid, fk_gradeid,
                dated, basicpay, gradepay, IsSubmit, FinalApproval,
                fk_insUserID, fk_updUserID, fk_insDateID, fk_updDateID
            ) VALUES (?, 2, ?, ?, ?, ?, ?, GETDATE(), ?, ?, 'N', 0, ?, ?, ?, ?)
        """, [
            emp.get('fk_ddoid') or 'CO-1', fin_id, target_emp_id,
            emp.get('fk_desgid') or 'CO-1', emp.get('fk_natureid') or 'KG-1', emp.get('fk_gradeid') or 'CO-1',
            emp.get('curbasic') or 0, emp.get('gradepay') or 0,
            user_id, user_id, d_id, d_id,
        ])
        gid = DB.fetch_scalar(
            "SELECT MAX(pk_gradeAsarid) FROM SAR_GradeA_Employee_Mst WHERE fk_empid = ? AND fk_finid = ?",
            [target_emp_id, fin_id],
        )
        if gid:
            DB.execute("""
                INSERT INTO SAR_GradeAEmp_Transaction_Details (fk_gradeAsarid, fk_empid, fk_approverid, Status, Level, ApprovalLevel)
                VALUES (?, ?, ?, 'Pending', 1, 1)
            """, [gid, target_emp_id, str(approver_emp_id or '').strip()])
        return gid, True

    @staticmethod
    def get_grade_a_detail(grade_a_id):
        gid = safe_int(grade_a_id)
        if not gid:
            return None
        mst = DB.fetch_one("""
            SELECT G.*, E.empcode, E.empname,
                   ISNULL(PDS.designation, DS.designation) as designation,
                   DP.description as department,
                   CAST(YEAR(F.date1) AS varchar) + '-' + CAST(YEAR(F.date2) AS varchar) as fin_year
            FROM SAR_GradeA_Employee_Mst G
            LEFT JOIN SAL_Employee_Mst E ON G.fk_empid = E.pk_empid
            LEFT JOIN SAL_Designation_Mst DS ON E.fk_desgid = DS.pk_desgid
            LEFT JOIN SAL_Designation_Mst PDS ON E.fk_pdesgid = PDS.pk_desgid
            LEFT JOIN Department_Mst DP ON E.fk_deptid = DP.pk_deptid
            LEFT JOIN SAL_Financial_Year F ON G.fk_finid = F.pk_finid
            WHERE G.pk_gradeAsarid = ?
        """, [gid])
        if not mst:
            return None
        ev = DB.fetch_one("""
            SELECT TOP 1 E.*,
                   CONVERT(varchar, E.FromDate, 103) as from_fmt,
                   CONVERT(varchar, E.ToDate, 103) as to_fmt,
                   CONVERT(varchar, E.continuousappointmentdate, 103) as cont_fmt,
                   G1.description as grade_desc
            FROM SAR_GradeA_Employee E
            LEFT JOIN SAR_Grade_Mst G1 ON E.fk_sgradeid = G1.pk_sgradeid
            WHERE E.fk_gradeAsarid = ?
            ORDER BY E.pk_sid DESC
        """, [gid])
        trns = DB.fetch_all("""
            SELECT T.*, A.empname as approver_name, A.empcode as approver_code,
                   G1.description as grade_desc, CONVERT(varchar, T.dated, 103) as dated_fmt
            FROM SAR_GradeAEmp_Transaction_Details T
            LEFT JOIN SAL_Employee_Mst A ON T.fk_approverid = A.pk_empid
            LEFT JOIN SAR_Grade_Mst G1 ON TRY_CONVERT(int, T.fk_gradeid) = G1.pk_sgradeid
            WHERE T.fk_gradeAsarid = ?
            ORDER BY COALESCE(T.ApprovalLevel, T.[Level], 99), T.pk_gradeAsardid
        """, [gid])
        return {'mst': mst, 'eval': ev, 'trns': trns}

    @staticmethod
    def save_grade_a_eval(grade_a_id, form, approver_emp_id, user_id):
        gid = safe_int(grade_a_id)
        if not gid:
            raise ValueError("Invalid Grade A Performa ID.")
        rec = DB.fetch_one("SELECT pk_gradeAsarid, fk_empid FROM SAR_GradeA_Employee_Mst WHERE pk_gradeAsarid = ?", [gid])
        if not rec:
            raise ValueError("Grade A record not found.")
        fdate = safe_date_iso(form.get('from_date'))
        tdate = safe_date_iso(form.get('to_date'))
        cdate = safe_date_iso(form.get('continuousappointmentdate'))
        grade_id = safe_int(form.get('grade_id'), 0)
        if not grade_id:
            raise ValueError("Please select a Grade.")
        d_id = date_id_15()
        vals = [
            safe_str(form.get('Stateofhealth'), 200),
            safe_str(form.get('GeneralAssessment'), 500),
            safe_str(form.get('Integrity'), 200),
            safe_str(form.get('officeravailable'), 200),
            safe_str(form.get('officerreprimanded'), 200),
            safe_str(form.get('auditobjections'), 300),
            safe_str(form.get('attitudetowards'), 300),
            safe_str(form.get('Censusdutyperformance'), 300),
            1 if form.get('officerdelivers') == 'Yes' else 0,
            grade_id, fdate, tdate, cdate,
            safe_str(form.get('postheld'), 200),
            safe_str(form.get('Periodofabsence'), 200),
        ]
        existing = DB.fetch_one("SELECT TOP 1 pk_sid FROM SAR_GradeA_Employee WHERE fk_gradeAsarid = ?", [gid])
        if existing:
            DB.execute("""
                UPDATE SAR_GradeA_Employee SET
                    Stateofhealth=?, GeneralAssessment=?, Integrity=?, officeravailable=?,
                    officerreprimanded=?, auditobjections=?, [attitudetowards ]=?, Censusdutyperformance=?,
                    officerdelivers=?, fk_sgradeid=?, FromDate=?, ToDate=?, continuousappointmentdate=?,
                    postheld=?, Periodofabsence=?, fk_updUserID=?, fk_updDateID=?
                WHERE pk_sid = ?
            """, vals + [user_id, d_id, existing['pk_sid']])
        else:
            DB.execute("""
                INSERT INTO SAR_GradeA_Employee (
                    fk_gradeAsarid, fk_empid, Stateofhealth, GeneralAssessment, Integrity, officeravailable,
                    officerreprimanded, auditobjections, [attitudetowards ], Censusdutyperformance,
                    officerdelivers, fk_sgradeid, FromDate, ToDate, continuousappointmentdate,
                    postheld, Periodofabsence, fk_insUserID, fk_updUserID, fk_insDateID, fk_updDateID
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """, [gid, rec['fk_empid']] + vals + [user_id, user_id, d_id, d_id])

        app_val = str(approver_emp_id or '').strip()
        remarks = safe_str(form.get('remarks'), 500)
        DB.execute("""
            UPDATE SAR_GradeAEmp_Transaction_Details
            SET fk_gradeid = ?, remarks = ?, Status = 'Success', dated = GETDATE()
            WHERE fk_gradeAsarid = ? AND ISNULL(fk_approverid, '') = ?
        """, [str(grade_id), remarks, gid, app_val])
        is_final = (form.get('is_final_approval') == '1')
        send_to = safe_str(form.get('send_to_empid'), 30)
        if is_final:
            DB.execute("UPDATE SAR_GradeA_Employee_Mst SET IsSubmit = 'Y', FinalApproval = 1, FinalApprovalId = ?, remarks = ? WHERE pk_gradeAsarid = ?",
                       [app_val or user_id, remarks, gid])
            DB.execute("UPDATE SAR_GradeA_Employee SET fk_sgradeid_Accept = ? WHERE fk_gradeAsarid = ?", [grade_id, gid])
        else:
            DB.execute("UPDATE SAR_GradeA_Employee_Mst SET IsSubmit = 'Y', remarks = ? WHERE pk_gradeAsarid = ?", [remarks, gid])
            if send_to and send_to != app_val:
                next_l = (DB.fetch_scalar("SELECT MAX(COALESCE(ApprovalLevel, [Level], 1)) FROM SAR_GradeAEmp_Transaction_Details WHERE fk_gradeAsarid = ?", [gid]) or 1) + 1
                DB.execute("""
                    INSERT INTO SAR_GradeAEmp_Transaction_Details (fk_gradeAsarid, fk_empid, fk_approverid, Status, Level, ApprovalLevel)
                    VALUES (?, ?, ?, 'Pending', ?, ?)
                """, [gid, rec['fk_empid'], send_to, next_l, next_l])
        return True

    @staticmethod
    def delete_grade_a_entry(grade_a_id, emp_id, is_admin=False):
        gid = safe_int(grade_a_id)
        if not gid:
            return False
        rec = DB.fetch_one("SELECT fk_empid, ISNULL(FinalApproval, 0) as FinalApproval FROM SAR_GradeA_Employee_Mst WHERE pk_gradeAsarid = ?", [gid])
        if not rec or rec.get('FinalApproval'):
            return False
        is_app = bool(DB.fetch_scalar("SELECT TOP 1 1 FROM SAR_GradeAEmp_Transaction_Details WHERE fk_gradeAsarid = ? AND ISNULL(fk_approverid, '') = ?", [gid, str(emp_id or '').strip()]))
        if not (is_admin or is_app):
            return False
        DB.execute("DELETE FROM SAR_GradeAEmp_Transaction_Details WHERE fk_gradeAsarid = ?", [gid])
        DB.execute("DELETE FROM SAR_GradeA_Employee WHERE fk_gradeAsarid = ?", [gid])
        DB.execute("DELETE FROM SAR_GradeA_Employee_Mst WHERE pk_gradeAsarid = ?", [gid])
        return True

    @staticmethod
    def get_sar_grades():
        return DB.fetch_all("SELECT pk_sgradeid as id, description as name FROM SAR_Grade_Mst ORDER BY pk_sgradeid")
