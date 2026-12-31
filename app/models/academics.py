from app.db import DB
from flask import has_app_context
from datetime import datetime
import os
import base64
import hashlib
import re

try:
    from cryptography.hazmat.primitives.ciphers import Cipher, modes
    try:
        from cryptography.hazmat.decrepit.ciphers.algorithms import TripleDES as _TripleDES
    except ImportError:
        from cryptography.hazmat.primitives.ciphers.algorithms import TripleDES as _TripleDES
    from cryptography.hazmat.backends import default_backend
except Exception:
    Cipher = None
    _TripleDES = None
    modes = None
    default_backend = None

class CertificateMasterModel:
    @staticmethod
    def get_certificates(page=1, per_page=10):
        offset = (page - 1) * per_page
        total = DB.fetch_scalar(
            "SELECT COUNT(DISTINCT LTRIM(RTRIM(certificatename))) FROM SMS_Certificate_Mst"
        ) or 0
        query = f"""
            SELECT MIN(pk_certificateid) AS id,
                   MIN(pk_certificateid) AS pk_certificateid,
                   LTRIM(RTRIM(certificatename)) AS name,
                   LTRIM(RTRIM(certificatename)) AS certificatename,
                   MAX(CAST(ISNULL(isrequired, 0) AS INT)) AS isrequired
            FROM SMS_Certificate_Mst
            GROUP BY LTRIM(RTRIM(certificatename))
            ORDER BY LTRIM(RTRIM(certificatename)) ASC
            OFFSET {int(offset)} ROWS FETCH NEXT {int(per_page)} ROWS ONLY
        """
        return DB.fetch_all(query), int(total)

    @staticmethod
    def save_certificate(data):
        is_req = 1 if data.get('is_required') else 0
        if data.get('pk_id'):
            return DB.execute("UPDATE SMS_Certificate_Mst SET certificatename=?, isrequired=? WHERE pk_certificateid=?",
                            [data['name'], is_req, data['pk_id']])
        return DB.execute("INSERT INTO SMS_Certificate_Mst (certificatename, isrequired) VALUES (?, ?)",
                        [data['name'], is_req])

    @staticmethod
    def delete_certificate(id):
        return DB.execute("DELETE FROM SMS_Certificate_Mst WHERE pk_certificateid = ?", [id])

class BoardMasterModel:
    @staticmethod
    def get_boards(page=1, per_page=10):
        offset = (page - 1) * per_page
        total = DB.fetch_scalar("SELECT COUNT(*) FROM SMS_Board_Mst")
        query = f"""
            SELECT pk_boardid as id, boardname as name, isapproved, orderby 
            FROM SMS_Board_Mst 
            ORDER BY boardname 
            OFFSET {offset} ROWS FETCH NEXT {per_page} ROWS ONLY
        """
        return DB.fetch_all(query), total

    @staticmethod
    def save_board(data):
        if data.get('pk_id'):
            return DB.execute("UPDATE SMS_Board_Mst SET boardname=? WHERE pk_boardid=?",
                            [data['name'], data['pk_id']])
        return DB.execute("INSERT INTO SMS_Board_Mst (boardname, isapproved, orderby) VALUES (?, 1, 1)",
                        [data['name']])

    @staticmethod
    def delete_board(id):
        return DB.execute("DELETE FROM SMS_Board_Mst WHERE pk_boardid = ?", [id])

class StudentConfigModel:
    @staticmethod
    def get_entitlements(page=1, per_page=10):
        offset = (page - 1) * per_page
        total = DB.fetch_scalar("SELECT COUNT(*) FROM SMS_Entitlement_Mst")
        query = f"""
            SELECT pk_entitleid, Entitlement_Name, orderno 
            FROM SMS_Entitlement_Mst 
            ORDER BY Entitlement_Name ASC 
            OFFSET {offset} ROWS FETCH NEXT {per_page} ROWS ONLY
        """
        return DB.fetch_all(query), total

    @staticmethod
    def save_entitlement(data):
        if data.get('pk_id'):
            return DB.execute("UPDATE SMS_Entitlement_Mst SET Entitlement_Name=?, orderno=? WHERE pk_entitleid=?",
                            [data['name'], data['order'], data['pk_id']])
        else:
            return DB.execute("INSERT INTO SMS_Entitlement_Mst (Entitlement_Name, orderno) VALUES (?, ?)",
                            [data['name'], data['order']])

    @staticmethod
    def get_ranks(page=1, per_page=10):
        offset = (page - 1) * per_page
        total = DB.fetch_scalar("SELECT COUNT(*) FROM SMS_RankMst")
        query = f"""
            SELECT pk_rankid as id, Rankname as name, Remarks 
            FROM SMS_RankMst 
            ORDER BY Rankname 
            OFFSET {offset} ROWS FETCH NEXT {per_page} ROWS ONLY
        """
        return DB.fetch_all(query), total

    @staticmethod
    def save_rank(data):
        if data.get('pk_id'):
            return DB.execute("UPDATE SMS_RankMst SET Rankname=?, Remarks=? WHERE pk_rankid=?",
                            [data['name'], data['remarks'], data['pk_id']])
        else:
            return DB.execute("INSERT INTO SMS_RankMst (Rankname, Remarks) VALUES (?, ?)",
                            [data['name'], data['remarks']])

    @staticmethod
    def delete_rank(id):
        return DB.execute("DELETE FROM SMS_RankMst WHERE pk_rankid = ?", [id])

    @staticmethod
    def delete_entitlement(id):
        return DB.execute("DELETE FROM SMS_Entitlement_Mst WHERE pk_entitleid = ?", [id])

class CourseModel:
    @staticmethod
    def get_all_paper_titles():
        return DB.fetch_all("SELECT pk_papertitleid, papertitle FROM SMS_PaperTitle_Mst ORDER BY papertitle")

    @staticmethod
    def get_paper_titles(page=1, per_page=10):
        offset = (page - 1) * per_page
        total = DB.fetch_scalar("SELECT COUNT(*) FROM SMS_PaperTitle_Mst")
        query = f"""
            SELECT pk_papertitleid, papertitle, TitleCode, rptorder 
            FROM SMS_PaperTitle_Mst 
            ORDER BY papertitle 
            OFFSET {offset} ROWS FETCH NEXT {per_page} ROWS ONLY
        """
        return DB.fetch_all(query), total

    @staticmethod
    def save_paper_title(data):
        if data.get('pk_id'):
            return DB.execute("UPDATE SMS_PaperTitle_Mst SET papertitle=?, TitleCode=?, rptorder=? WHERE pk_papertitleid=?",
                            [data['name'], data['code'], data['order'], data['pk_id']])
        else:
            return DB.execute("INSERT INTO SMS_PaperTitle_Mst (papertitle, TitleCode, rptorder) VALUES (?, ?, ?)", 
                            [data['name'], data['code'], data['order']])

    @staticmethod
    def delete_paper_title(id):
        return DB.execute("DELETE FROM SMS_PaperTitle_Mst WHERE pk_papertitleid = ?", [id])

    @staticmethod
    def get_courses(filters, page=1, per_page=10):
        offset = (page - 1) * per_page
        where_clause = "WHERE 1=1"
        params = []
        dept_id = (filters.get('dept_id') or '').strip()
        if dept_id and dept_id.lower() != 'none' and dept_id != '0':
            if dept_id.isdigit():
                where_clause += " AND (LTRIM(RTRIM(ISNULL(C.fk_DeptEmpid, ''))) = ? OR C.fk_Deptid = ?)"
                params.extend([dept_id, int(dept_id)])
            else:
                where_clause += " AND LTRIM(RTRIM(ISNULL(C.fk_DeptEmpid, ''))) = ?"
                params.append(dept_id)

        course_name = (filters.get('course_name') or '').strip()
        if course_name:
            where_clause += " AND C.coursename LIKE ?"
            params.append(f"%{course_name}%")

        course_code = (filters.get('course_code') or '').strip()
        if course_code:
            compact_code = course_code.replace(' ', '')
            where_clause += " AND (C.coursecode LIKE ? OR REPLACE(ISNULL(C.coursecode, ''), ' ', '') LIKE ?)"
            params.extend([f"%{course_code}%", f"%{compact_code}%"])

        term = (filters.get('term') or '').strip()
        if term and term.lower() != 'none':
            compact_term = term.replace(' ', '')
            where_clause += " AND (C.coursecode LIKE ? OR REPLACE(ISNULL(C.coursecode, ''), ' ', '') LIKE ? OR C.coursename LIKE ?)"
            params.extend([f"%{term}%", f"%{compact_term}%", f"%{term}%"])

        deg_id = filters.get('degree_id')
        sem_id = filters.get('semester_id')
        br_id = filters.get('branch_id')
        dtl_conds = []
        if deg_id and str(deg_id).strip() and str(deg_id) != '0':
            dtl_conds.append("DTL.fk_degreeid = ?")
            params.append(deg_id)
        if sem_id and str(sem_id).strip() and str(sem_id) != '0':
            dtl_conds.append("DTL.fk_semesterid = ?")
            params.append(sem_id)
        if br_id and str(br_id).strip() and str(br_id) != '0':
            dtl_conds.append("DTL.fk_branchid = ?")
            params.append(br_id)
        if dtl_conds:
            where_clause += f" AND EXISTS (SELECT 1 FROM SMS_Course_Mst_Dtl DTL WHERE DTL.fk_courseid = C.pk_courseid AND {' AND '.join(dtl_conds)})"
        
        total = DB.fetch_scalar(f"SELECT COUNT(*) FROM SMS_Course_Mst C {where_clause}", params)
        
        query = f"""
            SELECT C.*, COALESCE(LTRIM(RTRIM(HRD.description)), D.Departmentname) as department, T.coursetype
            FROM SMS_Course_Mst C
            LEFT JOIN Department_Mst HRD ON C.fk_DeptEmpid = HRD.pk_deptid
            LEFT JOIN SMS_Dept_Mst D ON C.fk_Deptid = D.pk_Deptid
            LEFT JOIN SMS_CourseType_Mst T ON C.fk_coursetypeid = T.pk_coursetypeid
            {where_clause}
            ORDER BY C.pk_courseid ASC
            OFFSET {offset} ROWS FETCH NEXT {per_page} ROWS ONLY
        """
        return DB.fetch_all(query, params), total

    @staticmethod
    def get_course_details(course_id):
        course = DB.fetch_one("SELECT * FROM SMS_Course_Mst WHERE pk_courseid = ?", [course_id])
        if course:
            mappings = DB.fetch_all("""
                SELECT M.*, S1.sessionname as session_from, S2.sessionname as session_upto, 
                       D.degreename, SEM.semester_roman
                FROM SMS_Course_Mst_Dtl M
                LEFT JOIN SMS_AcademicSession_Mst S1 ON M.fk_sessionid_from = S1.pk_sessionid
                LEFT JOIN SMS_AcademicSession_Mst S2 ON M.fk_sessionid_upto = S2.pk_sessionid
                LEFT JOIN SMS_Degree_Mst D ON M.fk_degreeid = D.pk_degreeid
                LEFT JOIN SMS_Semester_Mst SEM ON M.fk_semesterid = SEM.pk_semesterid
                WHERE M.fk_courseid = ?
            """, [course_id])
            course['mappings'] = mappings
        return course

    @staticmethod
    def get_courses_filtered(filters):
        # filters: degree_id, semester_id, branch_id
        session_id = filters.get('session_id')
        sql = """
            SELECT DISTINCT
                C.pk_courseid,
                C.coursecode,
                C.coursename,
                C.pk_courseid as id,
                C.coursecode + ' - ' + C.coursename as name,
                SEL.sessionname as sessionname
            FROM SMS_Course_Mst C
            INNER JOIN SMS_Course_Mst_Dtl D ON C.pk_courseid = D.fk_courseid
            LEFT JOIN SMS_AcademicSession_Mst SEL ON SEL.pk_sessionid = ?
            LEFT JOIN SMS_AcademicSession_Mst SFrom ON D.fk_sessionid_from = SFrom.pk_sessionid
            LEFT JOIN SMS_AcademicSession_Mst STo ON D.fk_sessionid_upto = STo.pk_sessionid
            WHERE D.fk_degreeid = ? AND D.fk_semesterid = ?
              AND (
                    ? IS NULL OR SEL.pk_sessionid IS NULL
                    OR (
                        SEL.sessionorder >= ISNULL(SFrom.sessionorder, SEL.sessionorder)
                        AND SEL.sessionorder <= ISNULL(STo.sessionorder, SEL.sessionorder)
                    )
                  )
        """
        params = [session_id, filters.get('degree_id'), filters.get('semester_id'), session_id]
        # Branch is often optional or all
        return DB.fetch_all(sql, params)

    @staticmethod
    @staticmethod
    def get_all_courses():
        return DB.fetch_all("SELECT pk_courseid, coursecode, coursename, crhr_theory, crhr_practical FROM SMS_Course_Mst ORDER BY coursecode")

    @staticmethod
    def get_syllabus_courses(session_from, session_to, degree_id, semester_id, dept_id=None):
        # Base query joining Detail and Master tables
        sql = """
            SELECT C.pk_courseid, C.coursecode, C.coursename, 
                   C.crhr_theory, C.crhr_practical, 
                   D.iscompuls, D.isactive,
                   COALESCE(LTRIM(RTRIM(HRD.description)), DEP.Departmentname) as dept_name
            FROM SMS_Course_Mst_Dtl D
            INNER JOIN SMS_Course_Mst C ON D.fk_courseid = C.pk_courseid
            LEFT JOIN Department_Mst HRD ON C.fk_DeptEmpid = HRD.pk_deptid
            LEFT JOIN SMS_Dept_Mst DEP ON C.fk_Deptid = DEP.pk_Deptid
            WHERE D.fk_degreeid = ? AND D.fk_semesterid = ?
        """
        params = [degree_id, semester_id]

        # Filter by Session From (mandatory in UI)
        if session_from and str(session_from) != '0':
            sql += " AND D.fk_sessionid_from = ?"
            params.append(session_from)
        
        # Filter by Session To (optional: ongoing courses have fk_sessionid_upto IS NULL/0)
        if session_to and str(session_to) != '0':
            sql += " AND (D.fk_sessionid_upto IS NULL OR D.fk_sessionid_upto = 0 OR D.fk_sessionid_upto = ?)"
            params.append(session_to)

        # Filter by Department (supports HR Department_Mst.pk_deptid, SMS_BranchMst.Pk_BranchId, or legacy SMS_Dept_Mst)
        dept_s = str(dept_id or '').strip()
        if dept_s and dept_s != '0':
            if dept_s.isdigit():
                iv = int(dept_s)
                sql += """ AND (
                    D.fk_branchid = ?
                    OR C.fk_DeptEmpid IN (SELECT fk_deptidDdo FROM SMS_BranchMst WHERE Pk_BranchId = ? AND fk_deptidDdo IS NOT NULL)
                    OR C.fk_Deptid = ?
                )"""
                params.extend([iv, iv, iv])
            else:
                sql += " AND LTRIM(RTRIM(ISNULL(C.fk_DeptEmpid, ''))) = ?"
                params.append(dept_s)

        sql += " ORDER BY C.coursecode"
        return DB.fetch_all(sql, params)

    @staticmethod
    def get_course_report_data(filters):
        sql = """
            SELECT 
                C.coursecode, C.coursename, 
                C.crhr_theory, C.crhr_practical,
                (C.crhr_theory + C.crhr_practical) as total_crhr,
                CASE WHEN D.iscompuls = 1 THEN 'Yes' ELSE 'No' END as compulsory,
                CASE WHEN D.isactive = 1 THEN 'Active' ELSE 'Inactive' END as status,
                S1.sessionname as session_from,
                S2.sessionname as session_upto,
                DEG.degreename,
                SEM.semester_roman,
                CT.coursetype,
                COALESCE(LTRIM(RTRIM(HRD.description)), DEPT.Departmentname) as dept_name
            FROM SMS_Course_Mst_Dtl D
            INNER JOIN SMS_Course_Mst C ON D.fk_courseid = C.pk_courseid
            LEFT JOIN SMS_AcademicSession_Mst S1 ON D.fk_sessionid_from = S1.pk_sessionid
            LEFT JOIN SMS_AcademicSession_Mst S2 ON D.fk_sessionid_upto = S2.pk_sessionid
            LEFT JOIN SMS_Degree_Mst DEG ON D.fk_degreeid = DEG.pk_degreeid
            LEFT JOIN SMS_Semester_Mst SEM ON D.fk_semesterid = SEM.pk_semesterid
            LEFT JOIN SMS_CourseType_Mst CT ON C.fk_coursetypeid = CT.pk_coursetypeid
            LEFT JOIN Department_Mst HRD ON C.fk_DeptEmpid = HRD.pk_deptid
            LEFT JOIN SMS_Dept_Mst DEPT ON C.fk_Deptid = DEPT.pk_Deptid
            WHERE 1=1
        """
        params = []
        
        if filters.get('session_from') and str(filters['session_from']) != '0':
            sql += " AND D.fk_sessionid_from = ?"
            params.append(filters['session_from'])
            
        if filters.get('session_upto') and str(filters['session_upto']) != '0':
            sql += " AND D.fk_sessionid_upto = ?"
            params.append(filters['session_upto'])
            
        if filters.get('degree_id') and str(filters['degree_id']) != '0':
            sql += " AND D.fk_degreeid = ?"
            params.append(filters['degree_id'])

        dept_s = str(filters.get('dept_id') or '').strip()
        if dept_s and dept_s != '0':
            if dept_s.isdigit():
                iv = int(dept_s)
                sql += """ AND (
                    D.fk_branchid = ?
                    OR C.fk_DeptEmpid IN (SELECT fk_deptidDdo FROM SMS_BranchMst WHERE Pk_BranchId = ? AND fk_deptidDdo IS NOT NULL)
                    OR C.fk_Deptid = ?
                )"""
                params.extend([iv, iv, iv])
            else:
                sql += " AND LTRIM(RTRIM(ISNULL(C.fk_DeptEmpid, ''))) = ?"
                params.append(dept_s)
            
        if filters.get('semester_id') and str(filters['semester_id']) != '0':
            sql += " AND D.fk_semesterid = ?"
            params.append(filters['semester_id'])
            
        if filters.get('year_id') and str(filters['year_id']) != '0':
            sql += " AND SEM.fk_degreeyearid = ?"
            params.append(filters['year_id'])

        sql += " ORDER BY DEG.degreename, SEM.semester_roman, C.coursecode"
        return DB.fetch_all(sql, params)

    @staticmethod
    def save_course(data, user_id):
        conn = DB.get_connection()
        cursor = conn.cursor()
        try:
            # 1. Save Master (matches live SMS_Course_Dtl.aspx: Course Department -> fk_DeptEmpid from Department_Mst)
            cols = ['coursecode', 'coursename', 'fk_DeptEmpid', 'fk_papertitleid', 'fk_coursetypeid',
                    'appfrom_sessionid', 'appupto_sessionid',
                    'crhr_theory', 'crhr_practical', 'reportorder', 'isobsolete', 'isNC', 'isinternship',
                    'isgrade', 'iselective', 'iscrhrbased', 'isThesis', 'IsResearch', 'IsSpecial',
                    'Isdeficiency', 'IsCompulsory', 'IsNcCompulsory', 'Isgrace', 'IsSeminar']

            def _opt_int(v):
                try:
                    iv = int(str(v).strip())
                    return iv if iv > 0 else None
                except Exception:
                    return None

            def _opt_str(v):
                s = str(v or '').strip()
                return s if (s and s != '0' and s.lower() != 'none') else None

            def _safe_num(v, default=0):
                try:
                    return int(float(str(v).strip()))
                except Exception:
                    return default

            def _safe_float(v, default=0.0):
                try:
                    return float(str(v).strip())
                except Exception:
                    return default

            vals = [data['coursecode'].strip(), data['coursename'].strip(),
                    _opt_str(data.get('dept_id')),
                    _opt_int(data.get('paper_title_id')),
                    _opt_int(data.get('course_type_id')),
                    _opt_int(data.get('session_from')),
                    _opt_int(data.get('session_upto')),
                    _safe_num(data.get('crhr_theory'), 0), _safe_num(data.get('crhr_practical'), 0),
                    _safe_num(data.get('report_order'), 1),
                    1 if data.get('is_obsolete') else 0,
                    1 if data.get('is_nc') else 0, 1 if data.get('is_internship') else 0,
                    1 if data.get('is_grade') else 0, 1 if data.get('is_elective') else 0,
                    1 if data.get('is_crhr_based') else 0, 1 if data.get('is_thesis') else 0,
                    1 if data.get('is_research') else 0, 1 if data.get('is_special') else 0,
                    1 if data.get('is_deficiency') else 0, 1 if data.get('is_compulsory') else 0,
                    1 if data.get('is_nc_compulsory') else 0, 1 if data.get('is_grace') else 0,
                    1 if data.get('is_seminar') else 0]

            if data.get('pk_id'):
                cid = data['pk_id']
                set_clause = ", ".join([f"{c}=?" for c in cols])
                cursor.execute(f"UPDATE SMS_Course_Mst SET {set_clause}, UpdatedBy=?, UpdatedDate=GETDATE() WHERE pk_courseid=?", 
                             vals + [user_id, cid])
                cursor.execute("DELETE FROM SMS_Course_Mst_Dtl WHERE fk_courseid=?", [cid])
            else:
                col_names = ", ".join(cols)
                placeholders = ", ".join(["?"] * len(cols))
                cursor.execute(f"INSERT INTO SMS_Course_Mst ({col_names}, InsertedBy, InsertedDate) OUTPUT INSERTED.pk_courseid VALUES ({placeholders}, ?, GETDATE())", 
                             vals + [user_id])
                cid = cursor.fetchone()[0]

            # 2. Save Mappings
            sess_from = data.getlist('map_sess_from[]')
            sess_upto = data.getlist('map_sess_upto[]')
            degrees = data.getlist('map_degree[]')
            branches = data.getlist('map_branch[]')
            semesters = data.getlist('map_sem[]')
            ogpas = data.getlist('map_ogpa[]')
            actives = data.getlist('map_active_val[]')
            compuls = data.getlist('map_compuls_val[]')

            for i in range(len(degrees)):
                if degrees[i] and str(degrees[i]).isdigit():
                    cursor.execute("""
                        INSERT INTO SMS_Course_Mst_Dtl (fk_courseid, fk_sessionid_from, fk_sessionid_upto, 
                                                       fk_degreeid, fk_branchid, fk_semesterid, OGPA, isactive, iscompuls)
                        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """, [cid, sess_from[i] if sess_from[i] and str(sess_from[i]) != '0' else None, 
                          sess_upto[i] if sess_upto[i] and str(sess_upto[i]) != '0' else None,
                          degrees[i], 
                          branches[i] if branches[i] and str(branches[i]) != '0' else None, 
                          semesters[i] if semesters[i] and str(semesters[i]) != '0' else None, 
                          _safe_float(ogpas[i], 0.0) if i < len(ogpas) else 0.0,
                          1 if (i < len(actives) and actives[i] == '1') else 0,
                          1 if (i < len(compuls) and compuls[i] == '1') else 0])
            
            conn.commit()
            return True
        except Exception as e:
            conn.rollback()
            raise e
        finally:
            conn.close()

    @staticmethod
    def delete_course(id):
        conn = DB.get_connection()
        cursor = conn.cursor()
        try:
            cursor.execute("DELETE FROM SMS_Course_Mst_Dtl WHERE fk_courseid = ?", [id])
            cursor.execute("DELETE FROM SMS_Course_Mst WHERE pk_courseid = ?", [id])
            conn.commit()
            return True
        except:
            conn.rollback()
            return False
        finally:
            conn.close()

class ActivityCertificateModel:
    @staticmethod
    def get_activities():
        return DB.fetch_all("""
            SELECT PK_Actid as id,
                   Activity_name + ' || ' + ISNULL(Activity_code, '') as name,
                   LTRIM(RTRIM(ISNULL(Activity_type, ''))) as activity_type,
                   Remarks
            FROM SMS_Activity_Mst
            ORDER BY PK_Actid ASC
        """)

    @staticmethod
    def get_activities_paginated(page=1, per_page=10):
        offset = (page - 1) * per_page
        total = DB.fetch_scalar("SELECT COUNT(*) FROM SMS_Activity_Mst")
        query = f"""
            SELECT PK_Actid as id, Activity_name as name, ISNULL(Activity_code, '') as code,
                   LTRIM(RTRIM(ISNULL(Activity_type, ''))) as activity_type, Remarks 
            FROM SMS_Activity_Mst 
            ORDER BY PK_Actid ASC 
            OFFSET {offset} ROWS FETCH NEXT {per_page} ROWS ONLY
        """
        return DB.fetch_all(query), total

    @staticmethod
    def save_activity(data):
        name = (data.get('name') or '').strip()
        remarks = (data.get('remarks') or '').strip()
        code = (data.get('code') or '').strip()
        act_type = (data.get('activity_type') or '').strip()[:2] or None
        if not code:
            code = (''.join(ch for ch in name if ch.isalnum())[:12] or 'ACT').upper()
        if data.get('pk_id'):
            return DB.execute(
                "UPDATE SMS_Activity_Mst SET Activity_name=?, Activity_code=?, Activity_type=?, Remarks=? WHERE PK_Actid=?",
                [name, code[:20], act_type, remarks[:50], data['pk_id']]
            )
        else:
            return DB.execute(
                "INSERT INTO SMS_Activity_Mst (Activity_name, Activity_code, Activity_type, Remarks) VALUES (?, ?, ?, ?)",
                [name, code[:20], act_type, remarks[:50]]
            )

    @staticmethod
    def delete_activity(id):
        return DB.execute("DELETE FROM SMS_Activity_Mst WHERE PK_Actid = ?", [id])

class CourseActivityModel:
    @staticmethod
    def get_activity_categories():
        return DB.fetch_all("SELECT pk_activityCategory_ID as id, ActivityCategory_Desc as name, ActivityCategory_Code as code FROM SMS_ActivityCategory_Mst ORDER BY ActivityCategory_Desc")

    @staticmethod
    def get_course_activities(page=1, per_page=10):
        offset = (page - 1) * per_page
        total = DB.fetch_scalar("SELECT COUNT(*) FROM SMS_CourseActivity_Mst")
        query = f"""
            SELECT M.*, S.sessionname, CAT.ActivityCategory_Desc,
                   CASE WHEN M.semesterid = 1 THEN 'Odd'
                        WHEN M.semesterid = 2 THEN 'Even'
                        ELSE '' END as classname
            FROM SMS_CourseActivity_Mst M
            LEFT JOIN SMS_AcademicSession_Mst S ON M.sessionid = S.pk_sessionid
            LEFT JOIN SMS_ActivityCategory_Mst CAT ON M.fk_ActivityCategory_ID = CAT.pk_activityCategory_ID
            ORDER BY ISNULL(S.sessionorder, 9999) ASC, M.pk_CourseActivityID ASC
            OFFSET {offset} ROWS FETCH NEXT {per_page} ROWS ONLY
        """
        return DB.fetch_all(query), total

    @staticmethod
    def get_course_activity_details(ca_id):
        master = DB.fetch_one("SELECT * FROM SMS_CourseActivity_Mst WHERE pk_CourseActivityID = ?", [ca_id])
        if master:
            details = DB.fetch_all("""
                SELECT D.*, A.Activity_name
                FROM SMS_CourseActivity_Dtl D
                LEFT JOIN SMS_Activity_Mst A ON D.fk_activityid = A.PK_Actid
                WHERE D.fk_CourseActivityID = ?
            """, [ca_id])
            master['details'] = details
        return master

    @staticmethod
    def save_course_activity(data):
        conn = DB.get_connection()
        cursor = conn.cursor()
        try:
            code = data['code']
            name = data['name']
            sess_id = data['session_id']
            sem_id = data['sem_id']
            cat_id = data.get('cat_id')
            order = data.get('order', 1)
            a_type = data.get('type', 'N')

            if data.get('pk_id'):
                ca_id = data['pk_id']
                cursor.execute("""
                    UPDATE SMS_CourseActivity_Mst SET CourseActivity_Code=?, CourseActivity_Name=?, 
                    sessionid=?, semesterid=?, CourseActivity_Order=?, Activity_type=?, fk_ActivityCategory_ID=?
                    WHERE pk_CourseActivityID=?
                """, [code, name, sess_id, sem_id, order, a_type, cat_id, ca_id])
                cursor.execute("DELETE FROM SMS_CourseActivity_Dtl WHERE fk_CourseActivityID=?", [ca_id])
            else:
                cursor.execute("""
                    INSERT INTO SMS_CourseActivity_Mst (CourseActivity_Code, CourseActivity_Name, 
                    sessionid, semesterid, CourseActivity_Order, Activity_type, fk_ActivityCategory_ID)
                    OUTPUT INSERTED.pk_CourseActivityID
                    VALUES (?, ?, ?, ?, ?, ?, ?)
                """, [code, name, sess_id, sem_id, order, a_type, cat_id])
                ca_id = cursor.fetchone()[0]

            act_ids = data.getlist('act_ids[]')
            c_names = data.getlist('c_names[]')
            c_codes = data.getlist('c_codes[]')
            c_orders = data.getlist('c_orders[]')
            caps = data.getlist('caps[]')

            for i in range(len(act_ids)):
                if act_ids[i]:
                    cursor.execute("""
                        INSERT INTO SMS_CourseActivity_Dtl (fk_CourseActivityID, CourseCode, CourseName, 
                                                           CourseOrder, capacity, fk_activityid)
                        VALUES (?, ?, ?, ?, ?, ?)
                    """, [ca_id, c_codes[i], c_names[i], c_orders[i], caps[i], act_ids[i]])
            
            conn.commit()
            return True
        except Exception as e:
            conn.rollback()
            raise e
        finally:
            conn.close()

    @staticmethod
    def delete_course_activity(ca_id):
        conn = DB.get_connection()
        cursor = conn.cursor()
        try:
            cursor.execute("DELETE FROM SMS_CourseActivity_Dtl WHERE fk_CourseActivityID=?", [ca_id])
            cursor.execute("DELETE FROM SMS_CourseActivity_Mst WHERE pk_CourseActivityID=?", [ca_id])
            conn.commit()
            return True
        except:
            conn.rollback()
            return False
        finally:
            conn.close()
    @staticmethod
    def get_activities():
        return DB.fetch_all("SELECT PK_Actid as id, Activity_name + ' || ' + ISNULL(Activity_code, '') as name, LTRIM(RTRIM(ISNULL(Activity_type, ''))) as activity_type, Remarks FROM SMS_Activity_Mst ORDER BY Activity_name")

    @staticmethod
    def save_activity(data):
        name = (data.get('name') or '').strip()
        remarks = (data.get('remarks') or '').strip()
        code = (data.get('code') or '').strip()
        act_type = (data.get('activity_type') or '').strip()[:2] or None
        if not code:
            code = (''.join(ch for ch in name if ch.isalnum())[:12] or 'ACT').upper()
        if data.get('pk_id'):
            return DB.execute(
                "UPDATE SMS_Activity_Mst SET Activity_name=?, Activity_code=?, Activity_type=?, Remarks=? WHERE PK_Actid=?",
                [name, code[:20], act_type, remarks[:50], data['pk_id']]
            )
        else:
            return DB.execute(
                "INSERT INTO SMS_Activity_Mst (Activity_name, Activity_code, Activity_type, Remarks) VALUES (?, ?, ?, ?)",
                [name, code[:20], act_type, remarks[:50]]
            )

    @staticmethod
    def delete_activity(id):
        return DB.execute("DELETE FROM SMS_Activity_Mst WHERE PK_Actid = ?", [id])

class ClassificationModel:
    @staticmethod
    def get_college_types():
        return DB.fetch_all("SELECT pk_collegetypeid as id, collegypedesc as name, * FROM SMS_CollegeTpye_Mst ORDER BY collegypedesc")

    @staticmethod
    def get_college_types_paginated(page=1, per_page=10):
        offset = (page - 1) * per_page
        total = DB.fetch_scalar("SELECT COUNT(*) FROM SMS_CollegeTpye_Mst")
        query = f"""
            SELECT pk_collegetypeid as id, collegypedesc as name, * FROM SMS_CollegeTpye_Mst 
            ORDER BY collegypedesc 
            OFFSET {offset} ROWS FETCH NEXT {per_page} ROWS ONLY
        """
        return DB.fetch_all(query), total

    @staticmethod
    def save_college_type(data):
        if data.get('pk_id'):
            return DB.execute("UPDATE SMS_CollegeTpye_Mst SET collegypedesc=?, Remarks=? WHERE pk_collegetypeid=?",
                            [data['name'], data['remarks'], data['pk_id']])
        else:
            return DB.execute("INSERT INTO SMS_CollegeTpye_Mst (collegypedesc, Remarks) VALUES (?, ?)",
                            [data['name'], data['remarks']])

    @staticmethod
    def delete_college_type(id):
        return DB.execute("DELETE FROM SMS_CollegeTpye_Mst WHERE pk_collegetypeid = ?", [id])

    @staticmethod
    def get_degree_types():
        return DB.fetch_all("SELECT pk_degreetypeid as id, degreetype as name, * FROM SMS_DegreeType_Mst ORDER BY degreetype")

    @staticmethod
    def get_degree_types_paginated(page=1, per_page=10):
        offset = (page - 1) * per_page
        total = DB.fetch_scalar("SELECT COUNT(*) FROM SMS_DegreeType_Mst")
        query = f"""
            SELECT pk_degreetypeid as id, degreetype as name, * FROM SMS_DegreeType_Mst
            ORDER BY degreetype
            OFFSET {offset} ROWS FETCH NEXT {per_page} ROWS ONLY
        """
        return DB.fetch_all(query), total

    @staticmethod
    def save_degree_type(data):
        if data.get('pk_id'):
            return DB.execute("UPDATE SMS_DegreeType_Mst SET degreetype=?, isug=?, Prefix=? WHERE pk_degreetypeid=?",
                            [data['name'], data['symbol'], data.get('prefix'), data['pk_id']])
        else:
            return DB.execute("INSERT INTO SMS_DegreeType_Mst (degreetype, isug, Prefix) VALUES (?, ?, ?)",
                            [data['name'], data['symbol'], data.get('prefix')])

    @staticmethod
    def delete_degree_type(id):
        return DB.execute("DELETE FROM SMS_DegreeType_Mst WHERE pk_degreetypeid = ?", [id])

    @staticmethod
    def get_course_types():
        return DB.fetch_all("SELECT pk_coursetypeid as id, coursetype as name, * FROM SMS_CourseType_Mst ORDER BY coursetype")

    @staticmethod
    def get_course_types_paginated(page=1, per_page=10):
        offset = (page - 1) * per_page
        total = DB.fetch_scalar("SELECT COUNT(*) FROM SMS_CourseType_Mst")
        query = f"""
            SELECT pk_coursetypeid as id, coursetype as name, * FROM SMS_CourseType_Mst
            ORDER BY ISNULL(CAST(coursetypeorderid AS INT), 999), coursetype
            OFFSET {offset} ROWS FETCH NEXT {per_page} ROWS ONLY
        """
        return DB.fetch_all(query), total

    @staticmethod
    def save_course_type(data):
        if data.get('pk_id'):
            return DB.execute("UPDATE SMS_CourseType_Mst SET coursetype=?, coursetypeorderid=? WHERE pk_coursetypeid=?",
                            [data['name'], data.get('order', 1), data['pk_id']])
        else:
            return DB.execute("INSERT INTO SMS_CourseType_Mst (coursetype, coursetypeorderid) VALUES (?, ?)",
                            [data['name'], data.get('order', 1)])

    @staticmethod
    def delete_course_type(id):
        return DB.execute("DELETE FROM SMS_CourseType_Mst WHERE pk_coursetypeid = ?", [id])

    @staticmethod
    def get_nationalities():
        return DB.fetch_all("SELECT pk_nid, nationality as name FROM SMS_Nationality_Mst ORDER BY nationality")

    @staticmethod
    def save_nationality(data):
        name = (data.get('name') or '').strip()
        if not name:
            return False, 'Nationality is required.'
        pk_id = (data.get('pk_id') or '').strip()
        if pk_id:
            dup = DB.fetch_scalar(
                "SELECT COUNT(*) FROM SMS_Nationality_Mst WHERE LOWER(LTRIM(RTRIM(nationality))) = LOWER(?) AND pk_nid <> ?",
                [name, pk_id]
            )
            if dup:
                return False, 'Duplicate record cannot be saved! Nationality already exists.'
            DB.execute("UPDATE SMS_Nationality_Mst SET nationality=? WHERE pk_nid=?", [name, pk_id])
            return True, 'Nationality updated successfully!'
        dup = DB.fetch_scalar(
            "SELECT COUNT(*) FROM SMS_Nationality_Mst WHERE LOWER(LTRIM(RTRIM(nationality))) = LOWER(?)",
            [name]
        )
        if dup:
            return False, 'Duplicate record cannot be saved! Nationality already exists.'
        DB.execute("INSERT INTO SMS_Nationality_Mst (nationality) VALUES (?)", [name])
        return True, 'Nationality saved successfully!'

    @staticmethod
    def delete_nationality(id):
        return DB.execute("DELETE FROM SMS_Nationality_Mst WHERE pk_nid = ?", [id])

    @staticmethod
    def get_categories(page=1, per_page=10):
        offset = (page - 1) * per_page
        total = DB.fetch_scalar("SELECT COUNT(*) FROM SMS_Category_Mst")
        query = f"""
            SELECT pk_catid as id, category as name, ISNULL(Code, '') as code
            FROM SMS_Category_Mst 
            ORDER BY category 
            OFFSET {offset} ROWS FETCH NEXT {per_page} ROWS ONLY
        """
        return DB.fetch_all(query), total

    @staticmethod
    def save_category(data):
        name = (data.get('name') or '').strip()
        code = (data.get('code') or '').strip()
        pk_id = (data.get('pk_id') or '').strip()
        if not name:
            return False, 'Category Name is required.'

        # Check duplicate Category Name (unique index IX_SMS_Category_Mst3)
        if pk_id:
            dup_name = DB.fetch_scalar(
                "SELECT COUNT(*) FROM SMS_Category_Mst WHERE LOWER(LTRIM(RTRIM(category))) = LOWER(?) AND pk_catid <> ?",
                [name, pk_id]
            )
        else:
            dup_name = DB.fetch_scalar(
                "SELECT COUNT(*) FROM SMS_Category_Mst WHERE LOWER(LTRIM(RTRIM(category))) = LOWER(?)",
                [name]
            )
        if dup_name:
            return False, 'Duplicate record cannot be saved! Category Name already exists.'

        # Check duplicate Code (unique index IX_SMS_Category_Mst2)
        if pk_id:
            dup_code = DB.fetch_scalar(
                "SELECT COUNT(*) FROM SMS_Category_Mst WHERE LOWER(LTRIM(RTRIM(ISNULL(Code, '')))) = LOWER(?) AND pk_catid <> ?",
                [code, pk_id]
            )
        else:
            dup_code = DB.fetch_scalar(
                "SELECT COUNT(*) FROM SMS_Category_Mst WHERE LOWER(LTRIM(RTRIM(ISNULL(Code, '')))) = LOWER(?)",
                [code]
            )
        if dup_code:
            msg = 'Duplicate record cannot be saved! Category Code already exists.' if code else 'Duplicate record cannot be saved! A category with blank Code already exists — please enter a unique Code.'
            return False, msg

        try:
            if pk_id:
                DB.execute(
                    "UPDATE SMS_Category_Mst SET category=?, Code=? WHERE pk_catid=?",
                    [name, code, pk_id]
                )
                return True, 'Category updated successfully!'
            DB.execute(
                "INSERT INTO SMS_Category_Mst (category, Code) VALUES (?, ?)",
                [name, code]
            )
            return True, 'Category saved successfully!'
        except Exception as e:
            err_s = str(e).lower()
            if '2627' in err_s or '2601' in err_s or 'unique' in err_s or 'duplicate' in err_s:
                return False, 'Duplicate record cannot be saved!'
            return False, f'Error saving category: {e}'

    @staticmethod
    def delete_category(id):
        return DB.execute("DELETE FROM SMS_Category_Mst WHERE pk_catid = ?", [id])

class InfrastructureModel:
    @staticmethod
    def get_months():
        from app.cache import data_cache, cached_call
        def _load():
            months = DB.fetch_all("SELECT pk_MonthId as id, descriptiion as name FROM Month_Mst ORDER BY pk_MonthId")
            for m in months:
                m['name'] = m['name'].capitalize()
            return months
        return cached_call(data_cache, ('infra_months',), 300.0, _load)

    @staticmethod
    def get_years():
        from app.cache import data_cache, cached_call
        return cached_call(
            data_cache, ('infra_years',), 300.0,
            lambda: DB.fetch_all("SELECT pk_yearID as id, description as name FROM Year_Mst ORDER BY description DESC")
        )

    @staticmethod
    def get_current_session_id():
        from app.cache import data_cache, cached_call
        def _load():
            res = DB.fetch_scalar("SELECT pk_sessionid FROM SMS_AcademicSession_Mst WHERE isadmissionopen = 1")
            if not res:
                res = DB.fetch_scalar("SELECT TOP 1 pk_sessionid FROM SMS_AcademicSession_Mst ORDER BY sessionorder DESC")
            return res
        return cached_call(data_cache, ('infra_curr_session',), 300.0, _load)

    @staticmethod
    def get_sessions():
        from app.cache import data_cache, cached_call
        return cached_call(
            data_cache, ('infra_sessions',), 300.0,
            lambda: DB.fetch_all("SELECT pk_sessionid as id, sessionname as name FROM SMS_AcademicSession_Mst ORDER BY sessionorder DESC")
        )

    @staticmethod
    def get_sessions_paginated(page=1, per_page=10):
        offset = (page - 1) * per_page
        total = DB.fetch_scalar("SELECT COUNT(*) FROM SMS_AcademicSession_Mst")
        query = f"""
            SELECT * FROM SMS_AcademicSession_Mst 
            ORDER BY sessionorder DESC
            OFFSET {offset} ROWS FETCH NEXT {per_page} ROWS ONLY
        """
        return DB.fetch_all(query), total

    @staticmethod
    def save_session(data):
        from app.security import safe_date_iso, safe_int, safe_str
        is_open = 1 if str(data.get('open', '1')).strip() not in ('', '0', 'false', 'False') else 0
        start_dt = safe_date_iso(data.get('start'))
        end_dt = safe_date_iso(data.get('end'))
        name = safe_str(data.get('name'), 49)
        if not name and start_dt and end_dt:
            name = f"{start_dt[:4]}-{end_dt[:4]}"
        raw_order = str(data.get('order', '')).strip()
        if raw_order:
            order_val = safe_int(raw_order, 1)
        else:
            order_val = int(DB.fetch_scalar("SELECT ISNULL(MAX(sessionorder), 0) + 1 FROM SMS_AcademicSession_Mst") or 1)
        remarks = safe_str(data.get('remarks'), 250)
        if data.get('pk_sessionid'):
            return DB.execute("""
                UPDATE SMS_AcademicSession_Mst 
                SET sessionname=?, sessionstart_dt=?, sessionend_dt=?, 
                    sessionorder=?, isadmissionopen=?, remarks=? 
                WHERE pk_sessionid=?
            """, [name, start_dt, end_dt, order_val, is_open, remarks, safe_int(data['pk_sessionid'], 0)])
        else:
            return DB.execute("""
                INSERT INTO SMS_AcademicSession_Mst 
                (sessionname, sessionstart_dt, sessionend_dt, sessionorder, isadmissionopen, remarks) 
                VALUES (?, ?, ?, ?, ?, ?)
            """, [name, start_dt, end_dt, order_val, is_open, remarks])

    @staticmethod
    def get_all_semesters():
        from app.cache import data_cache, cached_call
        return cached_call(
            data_cache, ('infra_all_sems',), 300.0,
            lambda: DB.fetch_all("SELECT pk_semesterid as id, LTRIM(RTRIM(semester_roman)) as name, * FROM SMS_Semester_Mst WHERE semesterorder <= 8 ORDER BY semesterorder")
        )

    @staticmethod
    def get_all_semesters_full():
        """Returns all semesters (I through XII) ordered by semesterorder for Course Master & 2+4 yr mappings."""
        from app.cache import data_cache, cached_call
        return cached_call(
            data_cache, ('infra_all_sems_full',), 300.0,
            lambda: DB.fetch_all("SELECT pk_semesterid as id, LTRIM(RTRIM(semester_roman)) as name, * FROM SMS_Semester_Mst ORDER BY semesterorder")
        )

    @staticmethod
    def get_extension_semesters():
        from app.cache import data_cache, cached_call
        return cached_call(
            data_cache, ('infra_ext_sems',), 300.0,
            lambda: DB.fetch_all("SELECT pk_semesterid as id, semester_roman as name, semesterorder FROM SMS_Semester_Mst WHERE semesterorder > 8 ORDER BY semesterorder")
        )

    @staticmethod
    def get_semesters():
        from app.cache import data_cache, cached_call
        return cached_call(
            data_cache, ('infra_sems',), 300.0,
            lambda: DB.fetch_all("SELECT pk_semesterid as id, semester_roman as name, semester_char, semesterorder, * FROM SMS_Semester_Mst WHERE semesterorder <= 8 ORDER BY semesterorder")
        )

    @staticmethod
    def get_semesters_paginated(page=1, per_page=10):
        offset = (page - 1) * per_page
        total = DB.fetch_scalar("SELECT COUNT(*) FROM SMS_Semester_Mst")
        query = f"""
            SELECT S.*, Y.degreeyear_char 
            FROM SMS_Semester_Mst S
            LEFT JOIN SMS_DegreeYear_Mst Y ON S.fk_degreeyearid = Y.pk_degreeyearid
            ORDER BY S.semesterorder 
            OFFSET {offset} ROWS FETCH NEXT {per_page} ROWS ONLY
        """
        return DB.fetch_all(query), total

    @staticmethod
    def save_semester(data):
        if data.get('pk_id'):
            return DB.execute("""
                UPDATE SMS_Semester_Mst 
                SET semester_roman=?, semester_char=?, semesterorder=?, fk_degreeyearid=? 
                WHERE pk_semesterid=?
            """, [data['roman'], data['char'], data['order'], data['year_id'], data['pk_id']])
        else:
            return DB.execute("""
                INSERT INTO SMS_Semester_Mst (semester_roman, semester_char, semesterorder, fk_degreeyearid) 
                VALUES (?, ?, ?, ?)
            """, [data['roman'], data['char'], data['order'], data['year_id']])

    @staticmethod
    def delete_semester(id):
        return DB.execute("DELETE FROM SMS_Semester_Mst WHERE pk_semesterid = ?", [id])

    @staticmethod
    def delete_session(id):
        return DB.execute("DELETE FROM SMS_AcademicSession_Mst WHERE pk_sessionid = ?", [id])


class SyllabusModel:
    @staticmethod
    def get_syllabus_courses(filters):
        session_from = str(filters.get('session_from') or '0').strip()
        session_to = str(filters.get('session_to') or '0').strip()
        degree_id = filters.get('degree_id')
        semester_id = filters.get('semester_id')
        dept_id = filters.get('dept_id')

        sql = """
            SELECT DISTINCT C.pk_courseid AS id, C.coursecode, C.coursename,
                   LTRIM(RTRIM(C.coursecode)) + ' - (' + LTRIM(RTRIM(C.coursename)) + ')' AS display_name,
                   S.syllabus
            FROM SMS_Course_Mst_Dtl D
            INNER JOIN SMS_Course_Mst C ON D.fk_courseid = C.pk_courseid
            OUTER APPLY (
                SELECT TOP 1 T.syllabus
                FROM SMS_syllabusCreation_forCourses_Mst M
                INNER JOIN SMS_syllabusCreation_forCourses_Trn T ON T.fk_syllforCourse = M.pk_syllforCourse
                WHERE M.fk_Degreeid = D.fk_degreeid
                  AND CAST(M.fromSession AS VARCHAR(20)) = ?
                  AND (? = '0' OR ISNULL(CAST(M.toSession AS VARCHAR(20)), '0') = ?)
                  AND T.fk_courseid = C.pk_courseid
                ORDER BY T.pk_id DESC
            ) S
            WHERE D.fk_degreeid = ? AND D.fk_semesterid = ?
              AND D.fk_sessionid_from = ?
        """
        params = [session_from, session_to, session_to, degree_id, semester_id, session_from]

        if session_to and session_to != '0':
            sql += " AND (D.fk_sessionid_upto IS NULL OR D.fk_sessionid_upto = 0 OR D.fk_sessionid_upto = ?)"
            params.append(session_to)

        dept_s = str(dept_id or '').strip()
        if dept_s and dept_s != '0':
            if dept_s.isdigit():
                iv = int(dept_s)
                sql += """ AND (
                    D.fk_branchid = ?
                    OR C.fk_DeptEmpid IN (SELECT fk_deptidDdo FROM SMS_BranchMst WHERE Pk_BranchId = ? AND fk_deptidDdo IS NOT NULL)
                    OR C.fk_Deptid = ?
                )"""
                params.extend([iv, iv, iv])
            else:
                sql += " AND LTRIM(RTRIM(ISNULL(C.fk_DeptEmpid, ''))) = ?"
                params.append(dept_s)

        sql += " ORDER BY C.coursecode"
        return DB.fetch_all(sql, params)

    @staticmethod
    def get_syllabus(degree_id, session_from, session_to, course_id):
        sql = """
            SELECT T.syllabus
            FROM SMS_syllabusCreation_forCourses_Mst M
            INNER JOIN SMS_syllabusCreation_forCourses_Trn T ON M.pk_syllforCourse = T.fk_syllforCourse
            WHERE M.fk_Degreeid = ? AND M.fromSession = ? AND T.fk_courseid = ?
        """
        params = [degree_id, session_from, course_id]
        if session_to and str(session_to) != '0':
            sql += " AND M.toSession = ?"
            params.append(session_to)
        res = DB.fetch_one(sql, params)
        return res['syllabus'] if res else ""

    @staticmethod
    def save_syllabus(data):
        degree_id = data.get('degree_id')
        session_from = data.get('session_from')
        session_to = data.get('session_to') or '0'
        course_id = data.get('course_id')
        syllabus = data.get('syllabus')

        conn = DB.get_connection()
        cursor = conn.cursor()
        try:
            cursor.execute("""
                SELECT pk_syllforCourse FROM SMS_syllabusCreation_forCourses_Mst 
                WHERE fk_Degreeid = ? AND fromSession = ? AND ISNULL(toSession, '0') = ?  
            """, [degree_id, session_from, session_to])
            mst = cursor.fetchone()

            if mst:
                mst_id = mst[0]
            else:
                cursor.execute("""
                    INSERT INTO SMS_syllabusCreation_forCourses_Mst (fk_Degreeid, fromSession, toSession)
                    OUTPUT INSERTED.pk_syllforCourse
                    VALUES (?, ?, ?)
                """, [degree_id, session_from, session_to])
                mst_id = cursor.fetchone()[0]

            cursor.execute("""
                SELECT pk_id FROM SMS_syllabusCreation_forCourses_Trn
                WHERE fk_syllforCourse = ? AND fk_courseid = ?
            """, [mst_id, course_id])
            trn = cursor.fetchone()

            if trn:
                cursor.execute("""
                    UPDATE SMS_syllabusCreation_forCourses_Trn SET syllabus = ?
                    WHERE pk_id = ?
                """, [syllabus, trn[0]])
            else:
                cursor.execute("""
                    INSERT INTO SMS_syllabusCreation_forCourses_Trn (fk_syllforCourse, fk_courseid, syllabus)
                    VALUES (?, ?, ?)
                """, [mst_id, course_id, syllabus])

            conn.commit()
            return True
        except Exception as e:
            conn.rollback()
            raise e
        finally:
            conn.close()

class PackageMasterModel:

    @staticmethod
    def get_packages(page=1, per_page=10, filters=None):
        offset = (page - 1) * per_page
        filters = filters or {}
        where = "WHERE 1=1"
        params = []
        deg_id = filters.get('degree_id')
        if deg_id and str(deg_id).strip() and str(deg_id) != '0':
            where += " AND M.fk_degreeid = ?"
            params.append(deg_id)
        pkg_name = (filters.get('package_name') or '').strip()
        if pkg_name:
            where += " AND M.PackageName LIKE ?"
            params.append(f"%{pkg_name}%")
        total = DB.fetch_scalar(f"SELECT COUNT(*) FROM SMS_CoursePackage_MST M {where}", params)
        query = f"""
            SELECT M.*, D.degreename, SEM.semester_roman
            FROM SMS_CoursePackage_MST M
            LEFT JOIN SMS_Degree_Mst D ON M.fk_degreeid = D.pk_degreeid
            LEFT JOIN SMS_Semester_Mst SEM ON M.fk_semesterid = SEM.pk_semesterid
            {where}
            ORDER BY M.pk_packageID ASC
            OFFSET {offset} ROWS FETCH NEXT {per_page} ROWS ONLY
        """
        return DB.fetch_all(query, params), total

    @staticmethod
    def get_package_details(pid):
        master = DB.fetch_one("SELECT * FROM SMS_CoursePackage_MST WHERE pk_packageID = ?", [pid])
        if master:
            details = DB.fetch_all("""
                SELECT D.*, C.coursename, C.coursecode
                FROM SMS_CoursePackage_DTL D
                INNER JOIN SMS_Course_Mst C ON D.fk_courseid = C.pk_courseid
                WHERE D.fk_packageID = ?
            """, [pid])
            master['details'] = details
        return master

    @staticmethod
    def save_package(data):
        conn = DB.get_connection()
        cursor = conn.cursor()
        try:
            name = (data.get('name') or '').strip()
            deg_id = int(data['degree_id'])
            sem_id = int(data['sem_id'])
            sf_raw = str(data.get('session_from') or '').strip()
            st_raw = str(data.get('session_to') or '').strip()
            sess_from = int(sf_raw) if sf_raw.isdigit() and int(sf_raw) > 0 else None
            sess_to = int(st_raw) if st_raw.isdigit() and int(st_raw) > 0 else None
            is_active = 1 if data.get('is_active') else 0

            if data.get('pk_id'):
                pid = data['pk_id']
                cursor.execute("""
                    UPDATE SMS_CoursePackage_MST SET PackageName=?, fk_degreeid=?, fk_semesterid=?,
                    fromsession=?, tosession=?, mstcourseactive=?
                    WHERE pk_packageID=?
                """, [name, deg_id, sem_id, sess_from, sess_to, is_active, pid])
                cursor.execute("DELETE FROM SMS_CoursePackage_DTL WHERE fk_packageID=?", [pid])
            else:
                cursor.execute("""
                    INSERT INTO SMS_CoursePackage_MST (PackageName, fk_degreeid, fk_semesterid, fromsession, tosession, mstcourseactive)
                    OUTPUT INSERTED.pk_packageID
                    VALUES (?, ?, ?, ?, ?, ?)
                """, [name, deg_id, sem_id, sess_from, sess_to, is_active])
                pid = cursor.fetchone()[0]

            course_ids = data.getlist('course_ids[]')
            active_vals = data.getlist('course_active_val[]')
            for i, cid in enumerate(course_ids):
                if cid and str(cid).strip().isdigit():
                    is_c_act = 1 if (i >= len(active_vals) or str(active_vals[i]) == '1') else 0
                    cursor.execute("INSERT INTO SMS_CoursePackage_DTL (fk_packageID, fk_courseid, activecourse) VALUES (?, ?, ?)", [pid, int(cid), is_c_act])
            
            conn.commit()
            return True
        except Exception as e:
            conn.rollback()
            raise e
        finally:
            conn.close()

    @staticmethod
    def delete_package(pid):
        conn = DB.get_connection()
        cursor = conn.cursor()
        try:
            cursor.execute("DELETE FROM SMS_CoursePackage_DTL WHERE fk_packageID=?", [pid])
            cursor.execute("DELETE FROM SMS_CoursePackage_MST WHERE pk_packageID=?", [pid])
            conn.commit()
            return True
        except:
            conn.rollback()
            return False
        finally:
            conn.close()

class AdmissionModel:

    @staticmethod
    def get_students_for_degree_complete(filters, is_completed=False):
        status_filter = "S.isdgcompleted = 1" if is_completed else "(S.isdgcompleted IS NULL OR S.isdgcompleted = 0)"
        
        # 1. Get Current Session Order
        curr_session = DB.fetch_one("SELECT sessionorder FROM SMS_AcademicSession_Mst WHERE pk_sessionid = ?", [filters['session_id']])
        if not curr_session: return []
        curr_session_order = curr_session['sessionorder']

        # 2. Get order of selected semester/class
        target_sem = DB.fetch_one("SELECT semesterorder FROM SMS_Semester_Mst WHERE pk_semesterid = ?", [filters['semester_id']])
        if not target_sem: return []
        sem_order = target_sem['semesterorder']

        # 3. Calculate Target Admission Session based on class (1 session back for sem 4, 2 for sem 6)
        sessions_back = (sem_order - 1) // 2
        target_session_order = curr_session_order - sessions_back
        
        target_adm_session = DB.fetch_one("SELECT pk_sessionid FROM SMS_AcademicSession_Mst WHERE sessionorder = ?", [target_session_order])
        if not target_adm_session: return []
        adm_session_id = target_adm_session['pk_sessionid']

        sql = f"""
            SELECT S.pk_sid, S.fullname, S.enrollmentno, S.AdmissionNo, S.dgcompleteddate, B.Branchname
            FROM SMS_Student_Mst S
            LEFT JOIN SMS_BranchMst B ON S.fk_branchid = B.Pk_BranchId
            WHERE S.fk_collegeid = ? AND S.fk_degreeid = ? AND S.fk_adm_session = ?
            AND (S.IsRegCancel IS NULL OR S.IsRegCancel = 0)
            AND {status_filter}
            AND EXISTS (
                SELECT 1 FROM SMS_StuCourseAllocation CA 
                INNER JOIN SMS_DegreeCycle_Mst DC ON CA.fk_degreecycleid = DC.pk_degreecycleid
                WHERE CA.fk_sturegid = S.pk_sid 
                  AND CA.fk_dgacasessionid = ? 
                  AND DC.fk_semesterid = ?
            )
        """
        params = [
            filters['college_id'], 
            filters['degree_id'], 
            adm_session_id,
            filters['session_id'],
            filters['semester_id']
        ]
        return DB.fetch_all(sql, params)

    @staticmethod
    def get_degree_completed_master_list(user_id=None, loc_id=None):
        # Live gvDgcompletedEdit shows SMS_StudentDegreeComplete_Mst records entered by current user
        # (with fallback to selected location colleges if user has none)
        base_sql = """
            SELECT M.PK_SDCId, M.fk_collegeId, M.fk_degreeId, M.fk_SessionId, M.fk_DegreeCycleId,
                   M.DegreeCompleteDate, C.collegename, D.degreename,
                   LTRIM(RTRIM(S.sessionname)) AS sessionname,
                   CONVERT(VARCHAR(10), M.DegreeCompleteDate, 103) AS comp_date_dmy
            FROM SMS_StudentDegreeComplete_Mst M
            LEFT JOIN SMS_College_Mst C ON M.fk_collegeId = C.pk_collegeid
            LEFT JOIN SMS_Degree_Mst D ON M.fk_degreeId = D.pk_degreeid
            LEFT JOIN SMS_AcademicSession_Mst S ON M.fk_SessionId = S.pk_sessionid
        """
        if user_id:
            rows = DB.fetch_all(base_sql + " WHERE M.FK_UserId = ? ORDER BY M.PK_SDCId ASC", [str(user_id)])
            if rows:
                return rows
        if loc_id:
            return DB.fetch_all(base_sql + " WHERE C.fk_locid = ? ORDER BY M.PK_SDCId DESC", [str(loc_id)])[:50]
        return DB.fetch_all(base_sql + " ORDER BY M.PK_SDCId DESC")[:50]

    @staticmethod
    def delete_degree_complete_master(sdc_id):
        conn = DB.get_connection()
        cursor = conn.cursor()
        try:
            cursor.execute("DELETE FROM SMS_StudentDegreeComplete_Dtl WHERE FK_SDCId = ?", [sdc_id])
            cursor.execute("DELETE FROM SMS_StudentDegreeComplete_Mst WHERE PK_SDCId = ?", [sdc_id])
            conn.commit()
            return True
        except Exception:
            conn.rollback()
            return False
        finally:
            conn.close()

    @staticmethod
    def save_degree_complete(student_ids, comp_date, college_id, degree_id, session_id, semester_id, user_id):
        conn = DB.get_connection()
        cursor = conn.cursor()
        count = 0
        try:
            # Parse DD/MM/YYYY to YYYY-MM-DD for SQL compatibility
            from datetime import datetime
            try:
                parsed_date = datetime.strptime(comp_date, '%d/%m/%Y').strftime('%Y-%m-%d')
            except ValueError:
                parsed_date = comp_date # Fallback if already YYYY-MM-DD or different format

            # 1. Ensure a master record exists
            cursor.execute("""
                SELECT PK_SDCId FROM SMS_StudentDegreeComplete_Mst 
                WHERE fk_collegeId=? AND fk_degreeId=? AND fk_SessionId=? AND fk_DegreeCycleId=? AND CAST(DegreeCompleteDate AS DATE)=?
            """, [college_id, degree_id, session_id, semester_id, parsed_date])
            row = cursor.fetchone()
            if row:
                mst_id = row[0]
            else:
                cursor.execute("""
                    INSERT INTO SMS_StudentDegreeComplete_Mst (fk_collegeId, fk_degreeId, fk_SessionId, fk_DegreeCycleId, DegreeCompleteDate, FK_UserId, EntryBy)
                    OUTPUT INSERTED.PK_SDCId
                    VALUES (?, ?, ?, ?, ?, ?, GETDATE())
                """, [college_id, degree_id, session_id, semester_id, parsed_date, user_id])
                mst_id = cursor.fetchone()[0]

            for sid in student_ids:
                # Update student master
                cursor.execute("UPDATE SMS_Student_Mst SET isdgcompleted = 1, dgcompleteddate = ? WHERE pk_sid = ?", [parsed_date, sid])
                
                # Check if dtl exists
                cursor.execute("SELECT PK_SDCDId FROM SMS_StudentDegreeComplete_Dtl WHERE Fk_Sid = ?", [sid])
                if not cursor.fetchone():
                    cursor.execute("INSERT INTO SMS_StudentDegreeComplete_Dtl (FK_SDCId, Fk_Sid) VALUES (?, ?)", [mst_id, sid])
                count += 1
                
            conn.commit()
            return count
        except Exception as e:
            conn.rollback()
            raise e
        finally:
            conn.close()

    @staticmethod
    def get_degree_complete_report(filters):
        from datetime import datetime
        try:
            parsed_from = datetime.strptime(filters['from_date'], '%d/%m/%Y').strftime('%Y-%m-%d')
        except ValueError:
            parsed_from = filters['from_date']

        try:
            parsed_to = datetime.strptime(filters['to_date'], '%d/%m/%Y').strftime('%Y-%m-%d')
        except ValueError:
            parsed_to = filters['to_date']

        sql = """
            SELECT ISNULL(S.enrollmentno, S.AdmissionNo) as AdmissionNo,
                   S.fullname, ISNULL(S.fullname_h, '') as fullname_h, S.gender,
                   S.fname, ISNULL(S.Fnamehindi, '') as Fnamehindi,
                   S.mname, ISNULL(S.Mnamehindi, '') as Mnamehindi,
                   S.dgcompleteddate, B.Branchname,
                   ISNULL(B.Branchname_hindi, '') as Branchname_hindi,
                   S.AdharNo, S.StuImage,
                   DG.degreename, ISNULL(DG.degreename_hindi, '') as degreename_hindi,
                   ISNULL(RES.final_cgpa, '') as final_cgpa
            FROM SMS_Student_Mst S
            LEFT JOIN SMS_BranchMst B  ON S.fk_branchid  = B.Pk_BranchId
            LEFT JOIN SMS_Degree_Mst DG ON S.fk_degreeid = DG.pk_degreeid
            LEFT JOIN (
                SELECT SCA2.fk_sturegid,
                       MAX(CAST(MC2.OGPA AS FLOAT)) as final_cgpa
                FROM SMS_StuCourseAllocation SCA2
                INNER JOIN SMS_StuExamMarks_Cld MC2
                        ON SCA2.Pk_stucourseallocid = MC2.fk_stucourseallocid
                WHERE MC2.OGPA IS NOT NULL
                GROUP BY SCA2.fk_sturegid
            ) RES ON RES.fk_sturegid = S.pk_sid
            WHERE S.fk_collegeid = ? AND S.fk_degreeid = ? AND S.isdgcompleted = 1
            AND S.dgcompleteddate >= ? AND S.dgcompleteddate <= ?
            ORDER BY S.AdmissionNo
        """
        return DB.fetch_all(sql, [filters['college_id'], filters['degree_id'], parsed_from, parsed_to])
    @staticmethod
    def get_certificates(page=1, per_page=10):
        offset = (page - 1) * per_page
        total = DB.fetch_scalar(
            "SELECT COUNT(DISTINCT LTRIM(RTRIM(certificatename))) FROM SMS_Certificate_Mst"
        ) or 0
        query = f"""
            SELECT MIN(pk_certificateid) AS pk_certificateid,
                   LTRIM(RTRIM(certificatename)) AS certificatename,
                   MAX(CAST(ISNULL(isrequired, 0) AS INT)) AS isrequired
            FROM SMS_Certificate_Mst
            GROUP BY LTRIM(RTRIM(certificatename))
            ORDER BY LTRIM(RTRIM(certificatename)) ASC
            OFFSET {int(offset)} ROWS FETCH NEXT {int(per_page)} ROWS ONLY
        """
        return DB.fetch_all(query), int(total)

    @staticmethod
    def save_certificate(data):
        params = [data['name'], 1 if data.get('is_required') else 0]
        if data.get('pk_id'):
            return DB.execute("UPDATE SMS_Certificate_Mst SET certificatename=?, isrequired=? WHERE pk_certificateid=?", params + [data['pk_id']])
        else:
            return DB.execute("INSERT INTO SMS_Certificate_Mst (certificatename, isrequired) VALUES (?, ?)", params)

    @staticmethod
    def get_students_for_admission_no(college_id, session_id, degree_id):
        query = """
            SELECT pk_sid, fullname, AdmissionNo, provisionalno
            FROM SMS_Student_Mst
            WHERE fk_collegeid = ? AND fk_adm_session = ? AND fk_degreeid = ?
            ORDER BY fullname
        """
        return DB.fetch_all(query, [college_id, session_id, degree_id])

    @staticmethod
    def get_admission_config(college_id, degree_id, session_id):
        # Find config matching college, degree and session
        query = """
            SELECT TOP 1 * FROM SMS_AdmissionConfigurations_Mst
            WHERE Fk_collegeid = ? AND Degree = ? 
            AND ? BETWEEN SessionFrom AND ISNULL(SessionTo, SessionFrom)
            ORDER BY pk_AdmConid DESC
        """
        return DB.fetch_one(query, [college_id, degree_id, session_id])

    @staticmethod
    def get_admission_configs_for_degree(college_id, degree_id, session_id):
        query = """
            SELECT pk_AdmConid,
                   ISNULL(Separator, '') AS separator,
                   LTRIM(RTRIM(ISNULL(suffix, ''))) AS prefix,
                   LTRIM(RTRIM(ISNULL(Prefix, ''))) AS suffix
            FROM SMS_AdmissionConfigurations_Mst
            WHERE Fk_collegeid = ? AND Degree = ?
              AND ? BETWEEN SessionFrom AND ISNULL(SessionTo, SessionFrom)
            ORDER BY pk_AdmConid DESC
        """
        return DB.fetch_all(query, [college_id, degree_id, session_id])

    @staticmethod
    def get_students_for_generation(filters):
        sql = """
            SELECT S.pk_sid,
                   LTRIM(RTRIM(ISNULL(S.fullname, ''))) AS fullname,
                   LTRIM(RTRIM(ISNULL(S.fname, ''))) AS fname,
                   LTRIM(RTRIM(ISNULL(S.enrollmentno, ''))) AS enrollmentno,
                   LTRIM(RTRIM(ISNULL(S.manualRegno, ''))) AS manualRegno,
                   LTRIM(RTRIM(ISNULL(S.AdmissionNo, ''))) AS AdmissionNo,
                   ISNULL(S.isSubmit, 0) AS isSubmit,
                   ISNULL(S.isEnrollmentLocked, 0) AS isEnrollmentLocked,
                   ISNULL(B.Branchname, '') AS Branchname
            FROM SMS_Student_Mst S
            LEFT JOIN SMS_BranchMst B ON S.fk_branchid = B.Pk_BranchId
            WHERE S.fk_collegeid = ? AND S.fk_adm_session = ? AND S.fk_degreeid = ?
              AND ISNULL(S.IsRegCancel, 0) = 0
        """
        params = [filters['college_id'], filters['session_id'], filters['degree_id']]

        if filters.get('branch_id') and str(filters['branch_id']) not in ('', '0'):
            sql += " AND S.fk_branchid = ?"
            params.append(filters['branch_id'])

        sql += " ORDER BY LTRIM(RTRIM(ISNULL(S.fullname, ''))) ASC, S.pk_sid ASC"
        return DB.fetch_all(sql, params)

    @staticmethod
    def get_next_serial(college_id, degree_id, session_id, prefix, suffix, separator):
        import re
        prefix = (prefix or '').strip()
        suffix = (suffix or '').strip()
        sep = separator or ''
        pattern = f"{prefix}{sep}%{sep}{suffix}" if sep else f"{prefix}%{suffix}"
        rows = DB.fetch_all("""
            SELECT LTRIM(RTRIM(ISNULL(enrollmentno, ''))) AS eno
            FROM SMS_Student_Mst
            WHERE enrollmentno LIKE ?
        """, [pattern])
        rx = re.compile(
            r'^' + re.escape(prefix) + re.escape(sep) + r'(\d+)' + re.escape(sep) + re.escape(suffix) + r'$',
            re.IGNORECASE
        )
        max_serial = 0
        for r in (rows or []):
            m = rx.match(r.get('eno') or '')
            if m:
                val = int(m.group(1))
                if val > max_serial:
                    max_serial = val
        return max_serial + 1

    @staticmethod
    def save_admission_no(student_id, admission_no, lock=False):
        admission_no = (admission_no or '').strip()
        if not admission_no:
            return False
        if lock:
            return DB.execute("""
                UPDATE SMS_Student_Mst
                SET manualRegno = COALESCE(NULLIF(LTRIM(RTRIM(manualRegno)), ''), enrollmentno),
                    enrollmentno = ?,
                    isSubmit = 1,
                    isEnrollmentLocked = 1
                WHERE pk_sid = ? AND ISNULL(isEnrollmentLocked, 0) = 0
            """, [admission_no, student_id])
        return DB.execute("""
            UPDATE SMS_Student_Mst
            SET manualRegno = COALESCE(NULLIF(LTRIM(RTRIM(manualRegno)), ''), enrollmentno),
                enrollmentno = ?,
                isSubmit = 1
            WHERE pk_sid = ? AND ISNULL(isEnrollmentLocked, 0) = 0
        """, [admission_no, student_id])

    @staticmethod
    def unprocess_admission_nos(college_id, session_id, degree_id, branch_id=None):
        sql = """
            UPDATE SMS_Student_Mst
            SET isSubmit = 0, isEnrollmentLocked = 0
            WHERE fk_collegeid = ? AND fk_adm_session = ? AND fk_degreeid = ?
              AND ISNULL(IsRegCancel, 0) = 0
        """
        params = [college_id, session_id, degree_id]
        if branch_id and str(branch_id) not in ('', '0'):
            sql += " AND fk_branchid = ?"
            params.append(branch_id)
        return DB.execute(sql, params)

    @staticmethod
    def get_students_for_degree_completion(filters):
        # Strictly require semester_id to be selected
        if not filters.get('semester_id') or str(filters['semester_id']) == '0':
            return []

        # 1. Get Session Start Year
        session_name = DB.fetch_scalar("SELECT sessionname FROM SMS_AcademicSession_Mst WHERE pk_sessionid = ?", [filters['session_id']])
        if not session_name: return []
        import re
        year_match = re.search(r'(\d{4})', session_name)
        if not year_match: return []
        session_start_year = int(year_match.group(1))

        # 2. Get order of selected semester/class
        target_sem = DB.fetch_one("SELECT semesterorder FROM SMS_Semester_Mst WHERE pk_semesterid = ?", [filters['semester_id']])
        if not target_sem: return []
        sem_order = target_sem['semesterorder']

        # 3. Calculate Target Enrollment Year (Batch Year)
        # Class IV (4) in 2025-26 -> Started in 2024-25.
        # Max Batch Year = SessionYear - floor((SemOrder - 1) / 2)
        max_enroll_year = session_start_year - ((sem_order - 1) // 2)

        sql = """
            SELECT DISTINCT S.pk_sid, S.fullname, S.enrollmentno, S.AdmissionNo
            FROM SMS_Student_Mst S
            WHERE S.fk_collegeid = ? 
              AND S.fk_degreeid = ?
              AND (S.fk_curr_session = ? OR S.fk_adm_session = ?)
              -- BATCH CONSTRAINT: Must be from an eligible year (e.g. 2024 or earlier for Class IV in 2025)
              AND ISNUMERIC(LEFT(S.enrollmentno, 4)) = 1
              AND CAST(LEFT(S.enrollmentno, 4) AS INT) <= ?
              -- EXCLUSIONS
              AND (S.isdgcompleted IS NULL OR S.isdgcompleted = 0)
              AND S.pk_sid NOT IN (SELECT Fk_Sid FROM SMS_StudentDegreeComplete_Dtl)
              AND S.pk_sid NOT IN (SELECT fk_sturegid FROM SMS_RegCancel_Detail WHERE Approved = 1)
            ORDER BY S.enrollmentno
        """
        params = [filters['college_id'], filters['degree_id'], filters['session_id'], filters['session_id'], max_enroll_year]
        return DB.fetch_all(sql, params)

    @staticmethod
    def get_degree_max_sem(degree_id):
        return DB.fetch_scalar("SELECT maxsem FROM SMS_Degree_Mst WHERE pk_degreeid = ?", [degree_id])

    @staticmethod
    def get_all_configs(page=1, per_page=500, loc_id=None):
        offset = (page - 1) * per_page
        
        where_clause = " WHERE 1=1 "
        params = []
        if loc_id:
            where_clause += " AND C.fk_locid = ? "
            params.append(str(loc_id))

        total_sql = "SELECT COUNT(*) FROM SMS_AdmissionConfigurations_Mst A INNER JOIN SMS_College_Mst C ON A.Fk_collegeid = C.pk_collegeid" + where_clause
        total = DB.fetch_scalar(total_sql, params)
        
        query = f"""
            SELECT A.*, C.collegename, D.degreename,
                   LTRIM(RTRIM(S1.sessionname)) as sess_from,
                   LTRIM(RTRIM(S2.sessionname)) as sess_to
            FROM SMS_AdmissionConfigurations_Mst A
            INNER JOIN SMS_College_Mst C ON A.Fk_collegeid = C.pk_collegeid
            INNER JOIN SMS_Degree_Mst D ON A.Degree = D.pk_degreeid
            LEFT JOIN SMS_AcademicSession_Mst S1 ON A.SessionFrom = S1.pk_sessionid
            LEFT JOIN SMS_AcademicSession_Mst S2 ON A.SessionTo = S2.pk_sessionid
            {where_clause}
            ORDER BY ISNULL(S1.sessionorder, 9999) ASC, A.pk_AdmConid ASC
            OFFSET {offset} ROWS FETCH NEXT {per_page} ROWS ONLY
        """
        return DB.fetch_all(query, params), total

    @staticmethod
    def save_admission_config(data):
        params = [
            data['degree_id'], data['college_id'], data['session_from'],
            data.get('session_to') if data.get('session_to') and str(data.get('session_to')) != '0' else None,
            data.get('separator', ''), data.get('suffix', ''), data.get('prefix', '')
        ]
        if data.get('pk_id'):
            return DB.execute("""
                UPDATE SMS_AdmissionConfigurations_Mst 
                SET Degree=?, Fk_collegeid=?, SessionFrom=?, SessionTo=?, Separator=?, suffix=?, Prefix=?
                WHERE pk_AdmConid=?
            """, params + [data['pk_id']])
        else:
            return DB.execute("""
                INSERT INTO SMS_AdmissionConfigurations_Mst (Degree, Fk_collegeid, SessionFrom, SessionTo, Separator, suffix, Prefix)
                VALUES (?, ?, ?, ?, ?, ?, ?)
            """, params)

    @staticmethod
    def delete_admission_config(id):
        return DB.execute("DELETE FROM SMS_AdmissionConfigurations_Mst WHERE pk_AdmConid = ?", [id])

class SeatDetailModel:
    @staticmethod
    def _seat_where(filters=None):
        filters = filters or {}
        clauses = ["1=1"]
        params = []
        if filters.get('college_id') and str(filters['college_id']).isdigit() and int(filters['college_id']) > 0:
            clauses.append("S.fk_collegeid = ?")
            params.append(int(filters['college_id']))
        if filters.get('session_id') and str(filters['session_id']).isdigit() and int(filters['session_id']) > 0:
            clauses.append("S.fk_sessionid = ?")
            params.append(int(filters['session_id']))
        if filters.get('degree_id') and str(filters['degree_id']).isdigit() and int(filters['degree_id']) > 0:
            clauses.append("S.fk_degreeid = ?")
            params.append(int(filters['degree_id']))
        if filters.get('branch_id') and str(filters['branch_id']).isdigit() and int(filters['branch_id']) > 0:
            clauses.append("S.fk_branchid = ?")
            params.append(int(filters['branch_id']))
        return " AND ".join(clauses), params

    @staticmethod
    def get_seat_details(page=1, per_page=10, filters=None):
        offset = max(0, (int(page) - 1) * int(per_page))
        where_sql, params = SeatDetailModel._seat_where(filters)
        total = DB.fetch_scalar(f"""
            SELECT COUNT(*)
            FROM SMS_Clg_DegreeSeat_dtl S
            INNER JOIN SMS_College_Mst C ON S.fk_collegeid = C.pk_collegeid
            INNER JOIN SMS_Degree_Mst D ON S.fk_degreeid = D.pk_degreeid
            LEFT JOIN SMS_BranchMst B ON S.fk_branchid = B.Pk_BranchId
            INNER JOIN SMS_AcademicSession_Mst SES ON S.fk_sessionid = SES.pk_sessionid
            WHERE {where_sql}
        """, params) or 0
        query = f"""
            SELECT S.*, C.collegename, D.degreename, ISNULL(B.Branchname, '') AS Branchname,
                   LTRIM(RTRIM(SES.sessionname)) AS sessionname,
                   (ISNULL(S.totseat, 0) - ISNULL((
                       SELECT COUNT(*) FROM SMS_Student_Mst STU
                       WHERE STU.fk_collegeid = S.fk_collegeid
                         AND STU.fk_degreeid = S.fk_degreeid
                         AND STU.fk_adm_session = S.fk_sessionid
                         AND (S.fk_branchid IS NULL OR S.fk_branchid = 0 OR STU.fk_branchid = S.fk_branchid)
                         AND ISNULL(STU.IsRegCancel, 0) = 0
                   ), 0)) AS seat_left
            FROM SMS_Clg_DegreeSeat_dtl S
            INNER JOIN SMS_College_Mst C ON S.fk_collegeid = C.pk_collegeid
            INNER JOIN SMS_Degree_Mst D ON S.fk_degreeid = D.pk_degreeid
            LEFT JOIN SMS_BranchMst B ON S.fk_branchid = B.Pk_BranchId
            INNER JOIN SMS_AcademicSession_Mst SES ON S.fk_sessionid = SES.pk_sessionid
            WHERE {where_sql}
            ORDER BY C.collegename ASC, D.degreename ASC, ISNULL(B.Branchname, '') ASC, SES.sessionname ASC
            OFFSET {offset} ROWS FETCH NEXT {int(per_page)} ROWS ONLY
        """
        return DB.fetch_all(query, params), int(total)

    @staticmethod
    def get_seat_details_all(filters=None):
        where_sql, params = SeatDetailModel._seat_where(filters)
        query = f"""
            SELECT S.*, C.collegename, D.degreename, ISNULL(B.Branchname, '') AS Branchname,
                   LTRIM(RTRIM(SES.sessionname)) AS sessionname,
                   (ISNULL(S.totseat, 0) - ISNULL((
                       SELECT COUNT(*) FROM SMS_Student_Mst STU
                       WHERE STU.fk_collegeid = S.fk_collegeid
                         AND STU.fk_degreeid = S.fk_degreeid
                         AND STU.fk_adm_session = S.fk_sessionid
                         AND (S.fk_branchid IS NULL OR S.fk_branchid = 0 OR STU.fk_branchid = S.fk_branchid)
                         AND ISNULL(STU.IsRegCancel, 0) = 0
                   ), 0)) AS seat_left
            FROM SMS_Clg_DegreeSeat_dtl S
            INNER JOIN SMS_College_Mst C ON S.fk_collegeid = C.pk_collegeid
            INNER JOIN SMS_Degree_Mst D ON S.fk_degreeid = D.pk_degreeid
            LEFT JOIN SMS_BranchMst B ON S.fk_branchid = B.Pk_BranchId
            INNER JOIN SMS_AcademicSession_Mst SES ON S.fk_sessionid = SES.pk_sessionid
            WHERE {where_sql}
            ORDER BY C.collegename ASC, D.degreename ASC, ISNULL(B.Branchname, '') ASC, SES.sessionname ASC
        """
        return DB.fetch_all(query, params)

    @staticmethod
    def get_seat_report(filters):
        where_extra = ""
        params = [filters['session_id'], filters['college_id']]
        if filters.get('degree_id') and str(filters['degree_id']) not in ('', '0'):
            where_extra += " AND SD.fk_degreeid = ?"
            params.append(filters['degree_id'])
        if filters.get('branch_id') and str(filters['branch_id']) not in ('', '0'):
            where_extra += " AND SD.fk_branchid = ?"
            params.append(filters['branch_id'])

        rows = DB.fetch_all(f"""
            SELECT SD.pk_clg_degree_seat_dtl,
                   LTRIM(RTRIM(C.collegename)) AS collegename,
                   LTRIM(RTRIM(D.degreename)) AS degreename,
                   LTRIM(RTRIM(ISNULL(B.Branchname, ''))) AS Branchname,
                   LTRIM(RTRIM(SES.sessionname)) AS sessionname,
                   ISNULL(SD.totseat, 0) AS totseat,
                   SD.fk_degreeid, SD.fk_branchid,
                   ISNULL((
                       SELECT COUNT(STU.pk_sid)
                       FROM SMS_Student_Mst STU
                       WHERE STU.fk_collegeid = SD.fk_collegeid
                         AND STU.fk_degreeid = SD.fk_degreeid
                         AND STU.fk_adm_session = SD.fk_sessionid
                         AND (SD.fk_branchid IS NULL OR SD.fk_branchid = 0 OR STU.fk_branchid = SD.fk_branchid)
                   ), 0) AS filled
            FROM SMS_Clg_DegreeSeat_dtl SD
            INNER JOIN SMS_College_Mst C ON SD.fk_collegeid = C.pk_collegeid
            INNER JOIN SMS_Degree_Mst D ON SD.fk_degreeid = D.pk_degreeid
            LEFT JOIN SMS_BranchMst B ON SD.fk_branchid = B.Pk_BranchId
            INNER JOIN SMS_AcademicSession_Mst SES ON SD.fk_sessionid = SES.pk_sessionid
            WHERE SD.fk_sessionid = ? AND SD.fk_collegeid = ?{where_extra}
            ORDER BY D.degreename, ISNULL(B.Branchname, '')
        """, params)

        # Student counts per degree/branch/seat-type for same college+session
        type_rows = DB.fetch_all("""
            SELECT S.fk_degreeid, S.fk_branchid, ST.seatype, COUNT(S.pk_sid) AS cnt
            FROM SMS_Student_Mst S
            INNER JOIN SMS_SeatType_Mst ST ON S.fk_seattypeid = ST.pk_seatypeid
            WHERE S.fk_collegeid = ? AND S.fk_adm_session = ?
            GROUP BY S.fk_degreeid, S.fk_branchid, ST.seatype
        """, [filters['college_id'], filters['session_id']])

        type_map = {}
        seat_types_set = []
        seen = set()
        for r in type_rows:
            key = (r['fk_degreeid'], r['fk_branchid'])
            type_map.setdefault(key, {})[r['seatype']] = r['cnt']
            if r['seatype'] not in seen:
                seen.add(r['seatype'])
                seat_types_set.append(r['seatype'])
        seat_types_set.sort()

        result = []
        for row in rows:
            d = dict(row)
            key = (row['fk_degreeid'], row['fk_branchid'])
            d['seat_types'] = type_map.get(key, {})
            d['totseat'] = int(d.get('totseat') or 0)
            d['filled'] = int(d.get('filled') or 0)
            d['vacant'] = d['totseat'] - d['filled']
            result.append(d)

        return result, seat_types_set

    @staticmethod
    def save_seat_detail(data):
        params = [
            data['college_id'], data['degree_id'], 
            data.get('branch_id') if data.get('branch_id') and str(data.get('branch_id')) != '0' else None,
            data['session_id'], data['total_seats']
        ]
        if data.get('pk_id'):
            return DB.execute("""
                UPDATE SMS_Clg_DegreeSeat_dtl 
                SET fk_collegeid=?, fk_degreeid=?, fk_branchid=?, fk_sessionid=?, totseat=?
                WHERE pk_clg_degree_seat_dtl=?
            """, params + [data['pk_id']])
        else:
            return DB.execute("""
                INSERT INTO SMS_Clg_DegreeSeat_dtl (fk_collegeid, fk_degreeid, fk_branchid, fk_sessionid, totseat)
                VALUES (?, ?, ?, ?, ?)
            """, params)

    @staticmethod
    def delete_seat_detail(id):
        return DB.execute("DELETE FROM SMS_Clg_DegreeSeat_dtl WHERE pk_clg_degree_seat_dtl = ?", [id])

class RecheckingModel:
    @staticmethod
    def _table_columns(table_name):
        # Some DBs block INFORMATION_SCHEMA; use cursor.description.
        try:
            conn = DB.get_connection()
            cur = conn.cursor()
            cur.execute(f"SELECT TOP 0 * FROM {table_name}")
            return {str(d[0]).lower() for d in (cur.description or [])}
        except Exception:
            return set()

    @staticmethod
    def get_rechecking_requests(filters, processed=False):
        # Live SMS_RecheckingApproval_*.aspx queries SMS_Igrade_Mst WHERE app_type = 'RE'
        role = (filters.get('role') or '').upper()
        programme = (filters.get('programme') or '').upper()
        loc_id = filters.get('loc_id')

        sql = """
            SELECT I.Pk_Ig AS pk_id, I.fk_Stid, I.fk_courseid, I.fk_sessionid, I.fk_semesterid, I.fk_degreeid,
                   I.Teach_approv, I.dean_approv, I.Hod_approv,
                   ISNULL(I.remarks, '') AS remarks,
                   ISNULL(I.Remarks_By_Dean, '') AS Remarks_By_Dean,
                   ISNULL(I.remarks_by_hod, '') AS remarks_by_hod,
                   S.fullname AS studentname,
                   COALESCE(NULLIF(LTRIM(RTRIM(S.enrollmentno)), ''), NULLIF(LTRIM(RTRIM(S.AdmissionNo)), '')) AS AdmissionNo,
                   S.enrollmentno,
                   ISNULL(D.degreename, '') AS degreename,
                   ISNULL(B.Branchname, '') AS specialization,
                   ISNULL(LTRIM(RTRIM(SEM.semester_roman)), '') AS semester_roman,
                   ISNULL(C.coursecode, '') AS coursecode,
                   ISNULL(C.coursename, '') AS coursename
            FROM SMS_Igrade_Mst I
            INNER JOIN SMS_Student_Mst S ON I.fk_Stid = S.pk_sid
            LEFT JOIN SMS_College_Mst CLG ON S.fk_collegeid = CLG.pk_collegeid
            LEFT JOIN SMS_Degree_Mst D ON COALESCE(I.fk_degreeid, S.fk_degreeid) = D.pk_degreeid
            LEFT JOIN SMS_DegreeType_Mst DT ON D.fk_degreetypeid = DT.pk_degreetypeid
            LEFT JOIN SMS_BranchMst B ON S.fk_branchid = B.Pk_BranchId
            LEFT JOIN SMS_Semester_Mst SEM ON I.fk_semesterid = SEM.pk_semesterid
            LEFT JOIN SMS_Course_Mst C ON I.fk_courseid = C.pk_courseid
            WHERE I.app_type = 'RE' AND I.fk_sessionid = ?
        """
        params = [filters['session_id']]

        if loc_id:
            sql += " AND CLG.fk_locid = ?"
            params.append(str(loc_id))
        if filters.get('college_id'):
            sql += " AND S.fk_collegeid = ?"
            params.append(filters['college_id'])
        if filters.get('degree_id'):
            sql += " AND COALESCE(I.fk_degreeid, S.fk_degreeid) = ?"
            params.append(filters['degree_id'])
        if programme == 'UG':
            sql += " AND ISNULL(DT.isug, 'B') IN ('B', 'U', 'D')"
        elif programme == 'PG':
            sql += " AND ISNULL(DT.isug, '') IN ('M', 'P')"

        if role == 'DEAN':
            if processed:
                sql += " AND I.dean_approv IN ('A', 'R')"
            else:
                sql += " AND I.Teach_approv = 'A' AND (I.dean_approv IS NULL OR LTRIM(RTRIM(I.dean_approv)) = '')"
        elif role == 'ADVISOR':
            if processed:
                sql += " AND I.Teach_approv IN ('A', 'R')"
            else:
                sql += " AND (I.Teach_approv IS NULL OR LTRIM(RTRIM(I.Teach_approv)) = '')"
        elif role == 'HOD':
            if processed:
                sql += " AND I.Hod_approv IN ('A', 'R')"
            else:
                sql += " AND (I.Hod_approv IS NULL OR LTRIM(RTRIM(I.Hod_approv)) = '')"

        sql += " ORDER BY I.Pk_Ig ASC"
        rows = DB.fetch_all(sql, params)

        for r in rows:
            raw_st = (r.get('dean_approv') if role == 'DEAN' else (r.get('Hod_approv') if role == 'HOD' else r.get('Teach_approv'))) or ''
            st_u = str(raw_st).strip().upper()
            r['status_label'] = 'Approved' if st_u == 'A' else ('Rejected' if st_u == 'R' else 'Pending')
            r['hod_status'] = r['status_label']
            r['course_display'] = f"{r['coursename']}({r['coursecode']})" if r['coursecode'] else r['coursename']
            r['display_remarks'] = (r.get('remarks') or r.get('Remarks_By_Dean') or r.get('remarks_by_hod') or '').strip()

        return rows

    @staticmethod
    def update_rechecking_decision(pk_id, role, decision, remarks, emp_id=None, user_id=None):
        """
        Approve or reject a Rechecking request (SMS_Igrade_Mst WHERE app_type = 'RE').
        role: 'ADVISOR' (UG Advisor -> Teach_approv), 'HOD' (PG HOD -> Hod_approv), 'DEAN' (UG Dean -> dean_approv + Is_finalApproved).
        """
        if not pk_id:
            return False, 'warning', "No rechecking record selected to submit."
        decision = (decision or 'A').strip().upper()
        if decision not in ('A', 'R'):
            decision = 'A'
        remarks = (remarks or '').strip()[:200]
        role_u = (role or '').strip().upper()

        actor = (emp_id or '').strip()
        if not actor and user_id:
            actor = (DB.fetch_scalar("SELECT fk_empId FROM UM_Users_Mst WHERE pk_userId = ?", [user_id]) or str(user_id)).strip()
        actor = actor[:20]

        rec = DB.fetch_one("""
            SELECT Pk_Ig, fk_Stid, fk_courseid, fk_sessionid, Teach_approv, Hod_approv, dean_approv
            FROM SMS_Igrade_Mst
            WHERE Pk_Ig = ? AND LTRIM(RTRIM(ISNULL(app_type, ''))) = 'RE'
        """, [pk_id])
        if not rec:
            return False, 'warning', "Rechecking request record not found."

        verb = 'approved' if decision == 'A' else 'rejected'
        if role_u == 'ADVISOR':
            cur = (rec.get('Teach_approv') or '').strip().upper()
            if cur in ('A', 'R'):
                return False, 'warning', f"This rechecking request is already {'approved' if cur == 'A' else 'rejected'} by Advisor."
            DB.execute("""
                UPDATE SMS_Igrade_Mst
                SET Teach_approv = ?, Remarks_By_Teach = ?, TApprov_By = ?, Teacher_approvedate = GETDATE()
                WHERE Pk_Ig = ?
            """, [decision, remarks, actor, pk_id])
            return True, 'success', f"Rechecking request {verb} by Advisor successfully."
        elif role_u == 'HOD':
            cur = (rec.get('Hod_approv') or '').strip().upper()
            if cur in ('A', 'R'):
                return False, 'warning', f"This rechecking request is already {'approved' if cur == 'A' else 'rejected'} by HOD."
            DB.execute("""
                UPDATE SMS_Igrade_Mst
                SET Hod_approv = ?, remarks_by_hod = ?, Hod_approv_by = ?, Hod_approv_date = GETDATE(),
                    Is_finalApproved = CASE WHEN ? = 'A' THEN 1 ELSE 0 END
                WHERE Pk_Ig = ?
            """, [decision, remarks[:100], actor[:10], decision, pk_id])
            if decision == 'A':
                DB.execute("""
                    UPDATE SMS_StuCourseAllocation
                    SET IsRe_Evaluation = 1, LastUpdated = GETDATE()
                    WHERE fk_sturegid = ? AND fk_courseid = ? AND fk_dgacasessionid = ?
                """, [rec['fk_Stid'], rec['fk_courseid'], rec['fk_sessionid']])
            return True, 'success', f"Rechecking request {verb} by HOD successfully."
        elif role_u == 'DEAN':
            cur = (rec.get('dean_approv') or '').strip().upper()
            if cur in ('A', 'R'):
                return False, 'warning', f"This rechecking request is already {'approved' if cur == 'A' else 'rejected'} by Dean."
            is_final = 1 if decision == 'A' else 0
            DB.execute("""
                UPDATE SMS_Igrade_Mst
                SET dean_approv = ?, Remarks_By_Dean = ?, DApprov_By = ?, dean_approvdate = GETDATE(),
                    Is_finalApproved = ?
                WHERE Pk_Ig = ?
            """, [decision, remarks, actor, is_final, pk_id])
            if decision == 'A':
                DB.execute("""
                    UPDATE SMS_StuCourseAllocation
                    SET IsRe_Evaluation = 1, LastUpdated = GETDATE()
                    WHERE fk_sturegid = ? AND fk_courseid = ? AND fk_dgacasessionid = ?
                """, [rec['fk_Stid'], rec['fk_courseid'], rec['fk_sessionid']])
            return True, 'success', f"Rechecking request {verb} by Dean successfully."
        return False, 'danger', "Unsupported rechecking approval role."

    @staticmethod
    def update_hod_decision(pk_id, decision, remarks, user_id=None):
        return RecheckingModel.update_rechecking_decision(pk_id, 'HOD', decision, remarks, user_id=user_id)

    @staticmethod
    def _pick_first(cols, candidates):
        cols = {c.lower() for c in (cols or [])}
        for c in candidates:
            if c.lower() in cols:
                return c
        return None

    @staticmethod
    def _truthy_approved_expr(col_sql):
        # Treat numeric 1/2 etc OR char 'A'/'Y' as approved.
        return f"""(
            TRY_CONVERT(INT, {col_sql}) = 1
            OR UPPER(CONVERT(VARCHAR(20), {col_sql})) IN ('A','Y','YES','APPROVED')
        )"""

    @staticmethod
    def get_rechecking_requests_by_session(session_id, stage, processed=False):
        """
        Live behavior: only Academic Session is used on these pages.
        stage: 'HOD', 'ADVISOR', 'DEAN'
        """
        if not session_id:
            return []

        cols = RecheckingModel._table_columns('sms_stuexammarks_dtl_reval')
        pk_col = next((c for c in ('pk_stumarksdtlid', 'pk_marksdtlid', 'pk_revalid', 'pk_id') if c in cols), None)
        if not pk_col:
            return []

        hod_col = next((c for c in ('isapprovedbyhod', 'hod_approved', 'hodapprove', 'is_hod_approved') if c in cols), None)
        adv_col = next((c for c in ('isapprovedbyadvisor', 'isapprovedbymajoradvisor', 'advisor_approved', 'majoradvisor_approved') if c in cols), None)
        dean_col = next((c for c in ('isapprovedbydean', 'dean_approved', 'is_dean_approved') if c in cols), None)

        stage = (stage or '').upper()
        stage_col = {'HOD': hod_col, 'ADVISOR': adv_col, 'DEAN': dean_col}.get(stage)
        if not stage_col:
            return []

        sql = f"""
            SELECT R.*, S.fullname as studentname,
                   COALESCE(NULLIF(LTRIM(RTRIM(S.AdmissionNo)), ''), NULLIF(LTRIM(RTRIM(S.enrollmentno)), '')) AS AdmissionNo,
                   C.coursecode, C.coursename, C.crhr_theory as crhrth, C.crhr_practical as crhrpr
            FROM sms_stuexammarks_dtl_reval R
            INNER JOIN SMS_StuCourseAllocation SCA ON R.fk_stucourseallocid = SCA.Pk_stucourseallocid
            INNER JOIN SMS_Student_Mst S ON SCA.fk_sturegid = S.pk_sid
            LEFT JOIN SMS_Course_Mst C ON SCA.fk_courseid = C.pk_courseid
            WHERE (SCA.fk_dgacasessionid = ? OR S.fk_curr_session = ? OR S.fk_adm_session = ?)
        """
        params = [session_id, session_id, session_id]

        # Gate by previous stages for Advisor/Dean if those columns exist.
        if stage == 'ADVISOR' and hod_col:
            sql += f" AND {RecheckingModel._truthy_approved_expr('R.' + hod_col)}"
        if stage == 'DEAN':
            if hod_col:
                sql += f" AND {RecheckingModel._truthy_approved_expr('R.' + hod_col)}"
            if adv_col:
                sql += f" AND {RecheckingModel._truthy_approved_expr('R.' + adv_col)}"

        if processed:
            sql += f" AND R.{stage_col} IS NOT NULL"
        else:
            sql += f" AND R.{stage_col} IS NULL"

        sql += f" ORDER BY R.{pk_col} DESC"
        rows = DB.fetch_all(sql, params)

        # Normalize for templates.
        for r in rows:
            r['pk_id'] = r.get(pk_col)
            val = r.get(stage_col)
            if val is None:
                r['stage_status'] = ''
            elif str(val).strip() in ('1', 'A', 'Y', 'YES', 'Approved', 'APPROVED'):
                r['stage_status'] = 'Approved'
            else:
                r['stage_status'] = 'Rejected'
        return rows

    @staticmethod
    def update_stage_decision(pk_id, stage, decision, remarks, user_id=None):
        """
        stage: 'HOD'|'ADVISOR'|'DEAN'
        """
        stage = (stage or '').upper()
        decision = (decision or 'A').upper()
        if decision not in ('A', 'R'):
            decision = 'A'
        remarks = (remarks or '').strip()

        cols = RecheckingModel._table_columns('sms_stuexammarks_dtl_reval')
        pk_col = next((c for c in ('pk_stumarksdtlid', 'pk_marksdtlid', 'pk_revalid', 'pk_id') if c in cols), None)
        if not pk_col:
            return False, "Primary key column not found."

        hod_col = next((c for c in ('isapprovedbyhod', 'hod_approved', 'hodapprove', 'is_hod_approved') if c in cols), None)
        adv_col = next((c for c in ('isapprovedbyadvisor', 'isapprovedbymajoradvisor', 'advisor_approved', 'majoradvisor_approved') if c in cols), None)
        dean_col = next((c for c in ('isapprovedbydean', 'dean_approved', 'is_dean_approved') if c in cols), None)
        stage_col = {'HOD': hod_col, 'ADVISOR': adv_col, 'DEAN': dean_col}.get(stage)
        if not stage_col:
            return False, f"{stage} decision column not found."

        # remarks/date/by columns vary; best-effort.
        if stage == 'HOD':
            rem_col = next((c for c in ('remarksbyhod', 'remarks_by_hod', 'hodremarks', 'hod_remarks', 'remarks_hod') if c in cols), None)
            date_col = next((c for c in ('hod_approvedate', 'hod_approved_date', 'hod_approvaldate', 'hod_approvdate', 'hod_approvedon') if c in cols), None)
            by_col = next((c for c in ('hod_approvedby', 'hod_by', 'hod_byid', 'hod_by_id', 'hodappid') if c in cols), None)
        elif stage == 'ADVISOR':
            rem_col = next((c for c in ('remarksbyadvisor', 'remarks_by_advisor', 'advisorremarks', 'advisor_remarks') if c in cols), None)
            date_col = next((c for c in ('advisor_approvedate', 'advisor_approved_date', 'advisor_approvaldate', 'advisor_approvdate') if c in cols), None)
            by_col = next((c for c in ('advisor_approvedby', 'advisor_by', 'advisor_byid') if c in cols), None)
        else:
            rem_col = next((c for c in ('remarksbydean', 'remarks_by_dean', 'deanremarks', 'dean_remarks') if c in cols), None)
            date_col = next((c for c in ('dean_approvedate', 'dean_approved_date', 'dean_approvaldate', 'dean_approvdate') if c in cols), None)
            by_col = next((c for c in ('dean_approvedby', 'dean_by', 'dean_byid') if c in cols), None)

        num_val = 1 if decision == 'A' else 0
        char_val = 'A' if decision == 'A' else 'R'

        set_parts = [f"{stage_col} = ?"]
        params = [num_val]
        if rem_col:
            set_parts.append(f"{rem_col} = ?")
            params.append(remarks)
        if by_col:
            set_parts.append(f"{by_col} = ?")
            params.append(str(user_id) if user_id is not None else None)
        if date_col:
            set_parts.append(f"{date_col} = GETDATE()")

        sql = f"UPDATE sms_stuexammarks_dtl_reval SET {', '.join(set_parts)} WHERE {pk_col} = ?"
        try:
            DB.execute(sql, params + [pk_id])
            return True, "Saved successfully."
        except Exception:
            # retry char
            set_parts[0] = f"{stage_col} = ?"
            params2 = [char_val] + params[1:]
            DB.execute(sql, params2 + [pk_id])
            return True, "Saved successfully."

class RevisedResultModel:
    @staticmethod
    def get_revised_results(filters):
        is_pg = filters.get('is_pg')
        table = 'sms_stuexammarks_dtl_revisedPGPHD' if is_pg else 'sms_stuexammarks_dtl_revised'
        
        sql = f"""
            SELECT R.*, S.fullname as studentname, S.AdmissionNo, C.coursecode, C.coursename
            FROM {table} R
            INNER JOIN SMS_StuCourseAllocation SCA ON R.fk_stucourseallocid = SCA.Pk_stucourseallocid
            INNER JOIN SMS_Student_Mst S ON SCA.fk_sturegid = S.pk_sid
            LEFT JOIN SMS_Course_Mst C ON SCA.fk_courseid = C.pk_courseid
            WHERE S.fk_collegeid = ? AND S.fk_curr_session = ? AND S.fk_degreeid = ?
        """
        params = [filters['college_id'], filters['session_id'], filters['degree_id']]
        return DB.fetch_all(sql, params)

class MiscAcademicsModel:
    @staticmethod
    def get_transfers_paginated(page=1, per_page=10):
        offset = (page - 1) * per_page
        sql = """
            SELECT T.*, S.fullname as studentname, S.AdmissionNo
            FROM SMS_Student_Transfer_Details T
            INNER JOIN SMS_Student_Mst S ON T.fk_sturegid = S.pk_sid
            ORDER BY T.pk_stutransferid DESC OFFSET ? ROWS FETCH NEXT ? ROWS ONLY
        """
        items = DB.fetch_all(sql, [offset, per_page])
        count = DB.fetch_one("SELECT COUNT(*) as cnt FROM SMS_Student_Transfer_Details")['cnt']
        return items, count

    @staticmethod
    def get_students_for_transfer_paginated(filters, search=None, page=1, per_page=20):
        """
        Live page shows "List of Students" filtered by College/Session/Degree/Class (semester)
        with optional Department + search by Admission No / Name.
        """
        search = search or {}
        offset = (page - 1) * per_page

        base_sql = """
            SELECT
                S.pk_sid,
                S.fullname,
                S.enrollmentno,
                COALESCE(NULLIF(LTRIM(RTRIM(S.AdmissionNo)), ''), NULLIF(LTRIM(RTRIM(S.enrollmentno)), '')) AS AdmissionNo,
                S.fk_collegeid,
                S.fk_adm_session,
                S.fk_degreeid,
                S.fk_branchid,
                B.Branchname AS department_name,
                DC.fk_semesterid,
                SEM.semester_roman
            FROM SMS_Student_Mst S
            LEFT JOIN SMS_DegreeCycle_Mst DC ON S.fk_degreecycleidcurrent = DC.pk_degreecycleid
            LEFT JOIN SMS_Semester_Mst SEM ON DC.fk_semesterid = SEM.pk_semesterid
            LEFT JOIN SMS_BranchMst B ON S.fk_branchid = B.Pk_BranchId
            WHERE 1=1
        """
        params = []

        if filters.get('college_id'):
            base_sql += " AND S.fk_collegeid = ?"
            params.append(filters['college_id'])
        if filters.get('session_id'):
            # Live label is "Academic Session" (admitted session)
            base_sql += " AND S.fk_adm_session = ?"
            params.append(filters['session_id'])
        if filters.get('degree_id'):
            base_sql += " AND S.fk_degreeid = ?"
            params.append(filters['degree_id'])
        if filters.get('semester_id'):
            base_sql += " AND DC.fk_semesterid = ?"
            params.append(filters['semester_id'])
        if filters.get('branch_id') and str(filters['branch_id']) != '0':
            base_sql += " AND S.fk_branchid = ?"
            params.append(filters['branch_id'])

        admission_no = (search.get('admission_no') or '').strip()
        if admission_no:
            base_sql += " AND (S.AdmissionNo LIKE ? OR S.enrollmentno LIKE ?)"
            like = f"%{admission_no}%"
            params.extend([like, like])

        student_name = (search.get('student_name') or '').strip()
        if student_name:
            base_sql += " AND S.fullname LIKE ?"
            params.append(f"%{student_name}%")

        count_sql = f"SELECT COUNT(*) as cnt FROM ({base_sql}) t"
        total = DB.fetch_one(count_sql, params)['cnt']

        page_sql = base_sql + " ORDER BY S.fullname OFFSET ? ROWS FETCH NEXT ? ROWS ONLY"
        page_params = params + [offset, per_page]
        items = DB.fetch_all(page_sql, page_params)
        return items, total

    @staticmethod
    def get_students_for_transfer(filters, search=None):
        search = search or {}
        sql = """
            SELECT
                S.pk_sid,
                S.fullname,
                S.enrollmentno,
                COALESCE(NULLIF(LTRIM(RTRIM(S.AdmissionNo)), ''), NULLIF(LTRIM(RTRIM(S.enrollmentno)), '')) AS AdmissionNo,
                B.Branchname AS department_name,
                SEM.semester_roman
            FROM SMS_Student_Mst S
            LEFT JOIN SMS_DegreeCycle_Mst DC ON S.fk_degreecycleidcurrent = DC.pk_degreecycleid
            LEFT JOIN SMS_Semester_Mst SEM ON DC.fk_semesterid = SEM.pk_semesterid
            LEFT JOIN SMS_BranchMst B ON S.fk_branchid = B.Pk_BranchId
            WHERE 1=1
        """
        params = []

        if filters.get('college_id'):
            sql += " AND S.fk_collegeid = ?"
            params.append(filters['college_id'])
        if filters.get('session_id'):
            sql += " AND S.fk_adm_session = ?"
            params.append(filters['session_id'])
        if filters.get('degree_id'):
            sql += " AND S.fk_degreeid = ?"
            params.append(filters['degree_id'])
        if filters.get('semester_id'):
            sql += " AND DC.fk_semesterid = ?"
            params.append(filters['semester_id'])
        if filters.get('branch_id') and str(filters['branch_id']) != '0':
            sql += " AND S.fk_branchid = ?"
            params.append(filters['branch_id'])

        admission_no = (search.get('admission_no') or '').strip()
        if admission_no:
            sql += " AND (S.AdmissionNo LIKE ? OR S.enrollmentno LIKE ?)"
            like = f"%{admission_no}%"
            params.extend([like, like])

        student_name = (search.get('student_name') or '').strip()
        if student_name:
            sql += " AND S.fullname LIKE ?"
            params.append(f"%{student_name}%")

        sql += " ORDER BY S.fullname"
        return DB.fetch_all(sql, params)

    @staticmethod
    def find_student_by_admission_no(college_id, admission_no):
        admission_no = (admission_no or '').strip()
        if not (college_id and admission_no):
            return None
        sql = """
            SELECT TOP 1
                pk_sid,
                fullname,
                enrollmentno,
                COALESCE(NULLIF(LTRIM(RTRIM(AdmissionNo)), ''), NULLIF(LTRIM(RTRIM(enrollmentno)), '')) AS AdmissionNo
            FROM SMS_Student_Mst
            WHERE fk_collegeid = ?
              AND (LTRIM(RTRIM(AdmissionNo)) = ? OR LTRIM(RTRIM(enrollmentno)) = ?)
        """
        return DB.fetch_one(sql, [college_id, admission_no, admission_no])

    @staticmethod
    def transfer_single_student(college_id, old_adm_no, new_adm_no, user_id=None):
        """
        Change a student's AdmissionNo from old -> new within a college.
        (We only update SMS_Student_Mst.AdmissionNo; the live system stores its own history.)
        """
        old_adm_no = (old_adm_no or '').strip()
        new_adm_no = (new_adm_no or '').strip()

        if not college_id:
            return False, "College is required."
        if not old_adm_no or not new_adm_no:
            return False, "Old and New Admission No. are required."
        if old_adm_no == new_adm_no:
            return False, "Old and New Admission No. cannot be same."

        existing_new = MiscAcademicsModel.find_student_by_admission_no(college_id, new_adm_no)
        if existing_new:
            return False, f"New Admission No. '{new_adm_no}' is already assigned to another student."

        stu = MiscAcademicsModel.find_student_by_admission_no(college_id, old_adm_no)
        if not stu:
            return False, f"No student found for Old Admission No. '{old_adm_no}'."

        conn = DB.get_connection()
        cur = conn.cursor()
        try:
            cur.execute(
                "UPDATE SMS_Student_Mst SET AdmissionNo = ? WHERE pk_sid = ?",
                [new_adm_no, stu['pk_sid']]
            )
            conn.commit()
            return True, "Admission No. updated successfully."
        except Exception as e:
            conn.rollback()
            return False, f"Failed to update Admission No.: {e}"

    @staticmethod
    def swap_students(college_id, adm_no_1, adm_no_2, user_id=None):
        adm_no_1 = (adm_no_1 or '').strip()
        adm_no_2 = (adm_no_2 or '').strip()

        if not college_id:
            return False, "College is required."
        if not adm_no_1 or not adm_no_2:
            return False, "Both Admission No. values are required."
        if adm_no_1 == adm_no_2:
            return False, "Admission No. values cannot be same."

        s1 = MiscAcademicsModel.find_student_by_admission_no(college_id, adm_no_1)
        s2 = MiscAcademicsModel.find_student_by_admission_no(college_id, adm_no_2)
        if not s1:
            return False, f"No student found for First Admission No. '{adm_no_1}'."
        if not s2:
            return False, f"No student found for Second Admission No. '{adm_no_2}'."

        # Swap only AdmissionNo field (do not touch enrollmentno).
        a1 = (s1.get('AdmissionNo') or '').strip()
        a2 = (s2.get('AdmissionNo') or '').strip()
        if not a1 or not a2:
            return False, "Cannot swap: one of the students has blank Admission No."

        conn = DB.get_connection()
        cur = conn.cursor()
        try:
            cur.execute("UPDATE SMS_Student_Mst SET AdmissionNo = ? WHERE pk_sid = ?", [a2, s1['pk_sid']])
            cur.execute("UPDATE SMS_Student_Mst SET AdmissionNo = ? WHERE pk_sid = ?", [a1, s2['pk_sid']])
            conn.commit()
            return True, "Admission No. swapped successfully."
        except Exception as e:
            conn.rollback()
            return False, f"Failed to swap Admission No.: {e}"

    @staticmethod
    def get_registrations_cancel_paginated(page=1, per_page=10):
        offset = (page - 1) * per_page
        sql = """
            SELECT R.*, S.fullname as studentname, S.AdmissionNo
            FROM SMS_RegCancel_Detail R
            INNER JOIN SMS_Student_Mst S ON R.fk_sturegid = S.pk_sid
            ORDER BY R.fk_sturegid DESC OFFSET ? ROWS FETCH NEXT ? ROWS ONLY
        """
        items = DB.fetch_all(sql, [offset, per_page])
        count = DB.fetch_one("SELECT COUNT(*) as cnt FROM SMS_RegCancel_Detail")['cnt']
        return items, count

    @staticmethod
    def _table_columns(table_name):
        # Some DBs block INFORMATION_SCHEMA. Fallback to cursor.description.
        cols = set()
        try:
            rows = DB.fetch_all(
                "SELECT COLUMN_NAME FROM INFORMATION_SCHEMA.COLUMNS WHERE TABLE_NAME = ?",
                [table_name]
            )
            cols = {str(r['COLUMN_NAME']).lower() for r in rows}
        except Exception:
            cols = set()

        if cols:
            return cols

        try:
            conn = DB.get_connection()
            cur = conn.cursor()
            cur.execute(f"SELECT TOP 0 * FROM {table_name}")
            cols = {str(d[0]).lower() for d in (cur.description or [])}
            # Close only if not in flask context is handled by DB; here we may be in app context.
            return cols
        except Exception:
            return set()

    @staticmethod
    def get_students_for_registration_cancel(filters, page=1, per_page=500):
        """
        Exact live SMS_Registration_Cancel.aspx query:
        Matches SMS_Student_Mst by fk_collegeid + fk_curr_session + fk_degreeid + Class (fk_degreecycleidcurrent -> fk_semesterid),
        INCLUDING IsRegCancel=1 (shown checked with their Remarks_For_RegCancel) matching all 27 live rows for COA+2024-25+Ag 4yr+Class I!
        """
        offset = (page - 1) * per_page
        where = "WHERE S.fk_collegeid = ? AND S.fk_curr_session = ? AND S.fk_degreeid = ? AND DC.fk_semesterid = ?"
        params = [filters['college_id'], filters['session_id'], filters['degree_id'], filters['semester_id']]

        if filters.get('branch_id') and str(filters['branch_id']) not in ('0', '', 'None'):
            where += " AND S.fk_branchid = ?"
            params.append(filters['branch_id'])

        total = DB.fetch_scalar(f"""
            SELECT COUNT(*)
            FROM SMS_Student_Mst S
            INNER JOIN SMS_DegreeCycle_Mst DC ON S.fk_degreecycleidcurrent = DC.pk_degreecycleid
            {where}
        """, params) or 0

        sql = f"""
            SELECT S.pk_sid,
                   LTRIM(RTRIM(ISNULL(S.fullname, ''))) AS Name,
                   COALESCE(NULLIF(LTRIM(RTRIM(S.enrollmentno)), ''), NULLIF(LTRIM(RTRIM(S.AdmissionNo)), '')) AS Admission_No,
                   ISNULL(S.IsRegCancel, 0) AS IsRegCancel,
                   ISNULL(S.Remarks_For_RegCancel, '') AS Remarks,
                   CAST(0 AS INT) AS returnAmount
            FROM SMS_Student_Mst S
            INNER JOIN SMS_DegreeCycle_Mst DC ON S.fk_degreecycleidcurrent = DC.pk_degreecycleid
            {where}
            ORDER BY COALESCE(NULLIF(LTRIM(RTRIM(S.enrollmentno)), ''), NULLIF(LTRIM(RTRIM(S.AdmissionNo)), '')) ASC
            OFFSET ? ROWS FETCH NEXT ? ROWS ONLY
        """
        items = DB.fetch_all(sql, params + [offset, per_page])
        return items, int(total)

    @staticmethod
    def _legacy_get_students_for_registration_cancel_unused(filters, page=1, per_page=20):
        """
        Mimics live: filters (College, Session, Degree, Class, Department, Year[derived]) -> List of Students.
        Excludes already cancelled (IsRegCancel=1) and already approved in RegCancel detail.
        """
        offset = (page - 1) * per_page

        # Prefer SMS_SemesterRegistration for "Class" filtering (most reliable).
        # We detect actual column names at runtime and only fall back if we can't.
        def _run_variant(join_sql, where_sql, params):
            count_sql = f"SELECT COUNT(*) as cnt FROM ({join_sql} {where_sql}) t"
            total = DB.fetch_one(count_sql, params)['cnt']
            page_sql = join_sql + where_sql + " ORDER BY S.fullname OFFSET ? ROWS FETCH NEXT ? ROWS ONLY"
            items = DB.fetch_all(page_sql, params + [(page - 1) * per_page, per_page])
            return items, total

        base_select = """
            SELECT
                S.pk_sid,
                S.fullname AS Name,
                COALESCE(NULLIF(LTRIM(RTRIM(S.AdmissionNo)), ''), NULLIF(LTRIM(RTRIM(S.enrollmentno)), '')) AS Admission_No,
                CAST(0 AS INT) AS returnAmount
            FROM SMS_Student_Mst S
        """
        if filters.get('branch_id') and str(filters['branch_id']) != '0':
            # PG/PhD specialization can be stored in discipline table; include it for filtering.
            base_select += " LEFT JOIN SMS_stuDiscipline_dtl SD ON SD.fk_sturegid = S.pk_sid "

        common_where = """
            WHERE 1=1
              AND (S.IsRegCancel IS NULL OR S.IsRegCancel = 0)
              AND S.pk_sid NOT IN (SELECT fk_sturegid FROM SMS_RegCancel_Detail WHERE Approved = 1)
        """
        common_params = []
        if filters.get('college_id'):
            common_where += " AND S.fk_collegeid = ?"
            common_params.append(filters['college_id'])
        if filters.get('degree_id'):
            common_where += " AND S.fk_degreeid = ?"
            common_params.append(filters['degree_id'])
        if filters.get('branch_id') and str(filters['branch_id']) != '0':
            # For PG/PHD, specialization/department might be stored in SMS_stuDiscipline_dtl.
            # Use an OR filter across Student_Mst branch and discipline major/minor/supporting.
            extra_or = "S.fk_branchid = ? OR SD.fk_desciplineidMajor = ? OR SD.fk_desciplineidMinor = ? OR SD.fk_desciplineidSupporting = ?"
            extra_params = [filters['branch_id'], filters['branch_id'], filters['branch_id'], filters['branch_id']]

            stu_cols = MiscAcademicsModel._table_columns('SMS_Student_Mst')
            if 'fk_specializationid' in stu_cols:
                extra_or += " OR S.fk_specializationid = ?"
                extra_params.append(filters['branch_id'])
            if 'fk_specialisationid' in stu_cols:
                extra_or += " OR S.fk_specialisationid = ?"
                extra_params.append(filters['branch_id'])

            common_where += f" AND ({extra_or})"
            common_params.extend(extra_params)

        # Try SR join using detected column names.
        if filters.get('session_id') and filters.get('semester_id'):
            import os
            sr_cols = MiscAcademicsModel._table_columns('SMS_SemesterRegistration')
            sid_col = next((c for c in ('fk_sturegid', 'fk_sid', 'fk_stid', 'fk_studentid', 'fk_student_id') if c in sr_cols), None)
            session_col = next((c for c in ('fk_sessionid', 'fk_acdsession', 'fk_acdsessionid', 'fk_curr_session', 'fk_session_id') if c in sr_cols), None)
            sem_col = next((c for c in ('fk_semesterid', 'fk_semid', 'fk_semester_id', 'fk_classid', 'fk_class_id') if c in sr_cols), None)

            if sid_col and session_col and sem_col:
                join_sql = base_select + f" INNER JOIN SMS_SemesterRegistration SR ON SR.{sid_col} = S.pk_sid "
                # Live systems sometimes store session/semester as order instead of PK.
                sr_where_variants = [
                    (f" AND SR.{session_col} = ? AND SR.{sem_col} = ?", [filters['session_id'], filters['semester_id']]),
                    (f" AND SR.{session_col} = (SELECT sessionorder FROM SMS_AcademicSession_Mst WHERE pk_sessionid = ?) AND SR.{sem_col} = ?", [filters['session_id'], filters['semester_id']]),
                    (f" AND SR.{session_col} = ? AND SR.{sem_col} = (SELECT semesterorder FROM SMS_Semester_Mst WHERE pk_semesterid = ?)", [filters['session_id'], filters['semester_id']]),
                    (f" AND SR.{session_col} = (SELECT sessionorder FROM SMS_AcademicSession_Mst WHERE pk_sessionid = ?) AND SR.{sem_col} = (SELECT semesterorder FROM SMS_Semester_Mst WHERE pk_semesterid = ?)", [filters['session_id'], filters['semester_id']]),
                ]

                for extra_where, extra_params in sr_where_variants:
                    where_sql = common_where + extra_where
                    params = common_params + extra_params
                    try:
                        items, total = _run_variant(join_sql, where_sql, params)
                        # If DEBUG mode, log which SR mapping worked (helps field debugging).
                        if os.getenv('DEBUG', '').lower() == 'true':
                            print(f"[registration_cancel] SR join used cols sid={sid_col} session={session_col} sem={sem_col}; total={total}")
                        if total:
                            return items, total
                    except Exception as e:
                        if os.getenv('DEBUG', '').lower() == 'true':
                            print(f"[registration_cancel] SR join failed for cols sid={sid_col} session={session_col} sem={sem_col}: {e}")
                        continue

        # Fallback to DegreeCycle (best-effort)
        join_sql = base_select + " LEFT JOIN SMS_DegreeCycle_Mst DC ON S.fk_degreecycleidcurrent = DC.pk_degreecycleid "
        where_sql = common_where
        params = list(common_params)
        if filters.get('session_id'):
            where_sql += " AND (S.fk_curr_session = ? OR S.fk_adm_session = ?)"
            params.extend([filters['session_id'], filters['session_id']])
        if filters.get('semester_id'):
            where_sql += " AND DC.fk_semesterid = ?"
            params.append(filters['semester_id'])

        items, total = _run_variant(join_sql, where_sql, params)

        # Try to compute due/return amount if an appropriate FMS table exists.
        # If it fails (table/columns not present), keep 0 (never crash the page).
        try:
            cols = MiscAcademicsModel._table_columns('FMS_CancelRefund_Approval')
            if cols:
                # Heuristic: common patterns used in fee modules.
                # We only override returnAmount if we can fetch a numeric value.
                for it in items:
                    sid = it.get('pk_sid')
                    if not sid:
                        continue
                    amt = None
                    if 'fk_sid' in cols and 'refundamount' in cols:
                        amt = DB.fetch_scalar(
                            "SELECT TOP 1 refundamount FROM FMS_CancelRefund_Approval WHERE fk_sid = ? ORDER BY 1 DESC",
                            [sid]
                        )
                    elif 'fk_sid' in cols and 'amount' in cols:
                        amt = DB.fetch_scalar(
                            "SELECT TOP 1 amount FROM FMS_CancelRefund_Approval WHERE fk_sid = ? ORDER BY 1 DESC",
                            [sid]
                        )
                    if amt is not None:
                        try:
                            it['returnAmount'] = int(amt)
                        except Exception:
                            pass
        except Exception:
            pass

        return items, total

    @staticmethod
    def update_registration_cancel(selected_rows, user_id=None):
        """
        selected_rows: list of dicts {pk_sid:int, remarks:str, returnAmount:int/str}
        - Upserts into SMS_RegCancel_Detail
        - Sets SMS_Student_Mst.IsRegCancel = 1
        """
        if not selected_rows:
            return False, "Please select at least one student."

        cols = MiscAcademicsModel._table_columns('SMS_RegCancel_Detail')
        if not cols:
            return False, "SMS_RegCancel_Detail table columns not readable."

        conn = DB.get_connection()
        cur = conn.cursor()
        try:
            for row in selected_rows:
                sid = row.get('pk_sid')
                if not sid:
                    continue

                remarks = (row.get('remarks') or '').strip()
                amt_raw = row.get('returnAmount')
                try:
                    amt = int(float(amt_raw)) if amt_raw not in (None, '') else 0
                except Exception:
                    amt = 0

                # Ensure student is marked cancelled
                cur.execute("UPDATE SMS_Student_Mst SET IsRegCancel = 1 WHERE pk_sid = ?", [sid])

                exists = DB.fetch_one("SELECT TOP 1 fk_sturegid FROM SMS_RegCancel_Detail WHERE fk_sturegid = ?", [sid])
                if exists:
                    set_parts = []
                    params = []
                    if 'remarks' in cols:
                        set_parts.append("Remarks = ?")
                        params.append(remarks)
                    if 'returnamount' in cols:
                        set_parts.append("returnAmount = ?")
                        params.append(amt)
                    if 'approved' in cols:
                        set_parts.append("Approved = 1")
                    if 'updated_by' in cols:
                        set_parts.append("updated_by = ?")
                        params.append(str(user_id) if user_id is not None else None)
                    if 'updated_date' in cols:
                        set_parts.append("updated_date = GETDATE()")

                    if set_parts:
                        sql = "UPDATE SMS_RegCancel_Detail SET " + ", ".join(set_parts) + " WHERE fk_sturegid = ?"
                        cur.execute(sql, params + [sid])
                else:
                    insert_cols = ['fk_sturegid']
                    insert_vals = ['?']
                    params = [sid]

                    if 'remarks' in cols:
                        insert_cols.append('Remarks')
                        insert_vals.append('?')
                        params.append(remarks)
                    if 'returnamount' in cols:
                        insert_cols.append('returnAmount')
                        insert_vals.append('?')
                        params.append(amt)
                    if 'approved' in cols:
                        insert_cols.append('Approved')
                        insert_vals.append('1')
                    if 'insert_date' in cols:
                        insert_cols.append('Insert_date')
                        insert_vals.append('GETDATE()')
                    if 'createdby' in cols:
                        insert_cols.append('CreatedBy')
                        insert_vals.append('?')
                        params.append(str(user_id) if user_id is not None else None)

                    sql = f"INSERT INTO SMS_RegCancel_Detail ({', '.join(insert_cols)}) VALUES ({', '.join(insert_vals)})"
                    cur.execute(sql, params)

            conn.commit()
            return True, "Registration cancel updated successfully."
        except Exception as e:
            conn.rollback()
            return False, f"Update failed: {e}"

    @staticmethod
    def get_semester_changes_paginated(page=1, per_page=10):
        offset = (page - 1) * per_page
        sql = """
            SELECT R.*, S.fullname as studentname, S.AdmissionNo, SEM.semester_roman, R.Insert_date as Datecurrent
            FROM SMS_StuRevisedcourseallocation R
            INNER JOIN SMS_Student_Mst S ON R.fk_sturegid = S.pk_sid
            LEFT JOIN SMS_Semester_Mst SEM ON R.fk_semesterid = SEM.pk_semesterid
            ORDER BY R.Pk_sturevised DESC OFFSET ? ROWS FETCH NEXT ? ROWS ONLY
        """
        items = DB.fetch_all(sql, [offset, per_page])
        count = DB.fetch_one("SELECT COUNT(*) as cnt FROM SMS_StuRevisedcourseallocation")['cnt']
        return items, count

    @staticmethod
    def get_extension_management_paginated(filters, page=1, per_page=10):
        offset = (page - 1) * per_page
        sql = """
            SELECT E.*, S.fullname as studentname, S.AdmissionNo, C.coursecode, C.coursename
            FROM SMS_StuCourseAllocationExtensionPGPHD E
            INNER JOIN SMS_Student_Mst S ON E.fk_sturegid = S.pk_sid
            LEFT JOIN SMS_Course_Mst C ON E.fk_courseid = C.pk_courseid
            WHERE 1=1
        """
        params = []
        if filters.get('college_id'):
            sql += " AND S.fk_collegeid = ?"
            params.append(filters['college_id'])
        if filters.get('degree_id'):
            sql += " AND S.fk_degreeid = ?"
            params.append(filters['degree_id'])
            
        count_sql = f"SELECT COUNT(*) as cnt FROM ({sql}) AS t"
        total = DB.fetch_one(count_sql, params)['cnt']
        
        sql += f" ORDER BY E.pk_excourseallocid DESC OFFSET {offset} ROWS FETCH NEXT {per_page} ROWS ONLY"
        items = DB.fetch_all(sql, params)
        return items, total

    @staticmethod
    def get_course_approval_status(filters):
        # Filters: college_id, session_id, degree_id, semester_id
        sql = """
            SELECT S.pk_sid, S.fullname as studentname, S.AdmissionNo,
                   ST.status_desc as AdvisorStatus,
                   ST2.status_desc as TeacherStatus,
                   CA.submitbit
            FROM SMS_Student_Mst S
            LEFT JOIN Sms_course_Approval CA ON S.pk_sid = CA.fk_sturegid
            LEFT JOIN SMS_StuCourseAllocation_Approval_staffwise ASW ON S.pk_sid = ASW.fk_sturegid
            LEFT JOIN SMS_AdvisoryStatus_Mst ST ON ASW.Adv_AprrovalStatus = ST.pk_advstatusid
            LEFT JOIN SMS_AdvisoryStatus_Mst ST2 ON ASW.Teach_AprrovalStatus = ST2.pk_advstatusid
            WHERE S.fk_collegeid = ? AND S.fk_curr_session = ? AND S.fk_degreeid = ?
        """
        params = [filters['college_id'], filters['session_id'], filters['degree_id']]
        if filters.get('semester_id'):
            sql += " AND CA.fk_semesterid = ?"
            params.append(filters['semester_id'])
            
        return DB.fetch_all(sql, params)

    @staticmethod
    def get_course_approval_status_degree_semesterwise(filters):
        """
        Live SMS_Approval_Status.aspx "Status Semester And Degreewise" grid:
        Academic Session + Degree + Odd/Even Semester + Exam Config (Regular='R' / Back='B')
        -> returns rows for each semester showing YES/NO for each approval stage.
        """
        college_id = filters.get('college_id')
        session_id = filters.get('session_id')
        degree_id = filters.get('degree_id')
        sem_type = int(filters.get('sem_type') or 0)  # 1=Odd, 2=Even
        exconfig_id = str(filters.get('exconfig_id') or '').strip()

        if not all([college_id, session_id, degree_id, sem_type, exconfig_id]):
            return []

        max_sem = DB.fetch_scalar("SELECT maxsem FROM SMS_Degree_Mst WHERE pk_degreeid = ?", [degree_id]) or 8
        parity = 1 if sem_type == 1 else 0
        min_ord = 3 if (sem_type == 1 and exconfig_id.upper() == 'R') else 1
        semesters = DB.fetch_all(
            """
            SELECT pk_semesterid AS semester_id, LTRIM(RTRIM(semester_roman)) AS semester_roman, semesterorder
            FROM SMS_Semester_Mst
            WHERE semesterorder BETWEEN ? AND ? AND (semesterorder % 2) = ?
            ORDER BY semesterorder
            """,
            [min_ord, max_sem, parity]
        )
        degree_name = (DB.fetch_scalar("SELECT LTRIM(RTRIM(degreename)) FROM SMS_Degree_Mst WHERE pk_degreeid = ?", [degree_id]) or "").strip()

        app_cols = MiscAcademicsModel._table_columns('SMS_StuCourseAllocation_Approval_staffwise')
        colmap = {
            'advisor': next((c for c in ('adv_aprrovalstatus', 'adv_approvalstatus', 'advisor_approvalstatus', 'advisorstatus') if c in app_cols), None),
            'teacher': next((c for c in ('teacher_aprrovalstatus', 'teach_aprrovalstatus', 'teach_approvalstatus', 'teacher_approvalstatus') if c in app_cols), None),
            'dsw': next((c for c in ('dsw_aprrovalstatus', 'dsw_approvalstatus') if c in app_cols), None),
            'library': next((c for c in ('lib_aprrovalstatus', 'library_aprrovalstatus', 'librarian_aprrovalstatus') if c in app_cols), None),
            'fee': next((c for c in ('fee_aprrovalstatus', 'fee_approvalstatus') if c in app_cols), None),
            'dean': next((c for c in ('dean_aprrovalstatus', 'dean_approvalstatus') if c in app_cols), None),
            'deanpgs': next((c for c in ('deanpgs_aprrovalstatus', 'deanpgs_approvalstatus') if c in app_cols), None),
            'registrar': next((c for c in ('registrar_aprrovalstatus', 'registrar_approvalstatus', 'reg_aprrovalstatus', 'reg_approvalstatus') if c in app_cols), None),
        }

        ex_clause = ""
        ex_params = []
        if exconfig_id.upper() == 'R':
            ex_clause = " AND ISNULL(A.isrepeat, 0) = 0"
        elif exconfig_id.upper() == 'B':
            ex_clause = " AND ISNULL(A.isrepeat, 0) = 1"
        elif exconfig_id.isdigit():
            ex_clause = " AND A.fk_exconfigid = ?"
            ex_params = [int(exconfig_id)]

        results = []
        for sem in semesters:
            sem_id = sem['semester_id']
            base_params = [college_id, degree_id, session_id, sem_id] + ex_params

            total = DB.fetch_scalar(
                f"""
                SELECT COUNT(*) FROM (
                    SELECT DISTINCT A.fk_sturegid, A.fk_courseid
                    FROM SMS_StuCourseAllocation A
                    INNER JOIN SMS_Student_Mst S ON A.fk_sturegid = S.pk_sid
                    INNER JOIN SMS_DegreeCycle_Mst DC ON A.fk_degreecycleid = DC.pk_degreecycleid
                    WHERE S.fk_collegeid = ? AND S.fk_degreeid = ?
                      AND A.fk_dgacasessionid = ? AND DC.fk_semesterid = ?
                      {ex_clause}
                ) t
                """,
                base_params
            ) or 0

            def stage_status(stage_key):
                col = colmap.get(stage_key)
                if not col or not total:
                    return 'NO'
                pending = DB.fetch_scalar(
                    f"""
                    SELECT COUNT(*) FROM (
                        SELECT DISTINCT A.fk_sturegid, A.fk_courseid
                        FROM SMS_StuCourseAllocation A
                        INNER JOIN SMS_Student_Mst S ON A.fk_sturegid = S.pk_sid
                        INNER JOIN SMS_DegreeCycle_Mst DC ON A.fk_degreecycleid = DC.pk_degreecycleid
                        LEFT JOIN SMS_StuCourseAllocation_Approval_staffwise APP
                            ON APP.fk_sturegid = A.fk_sturegid
                           AND APP.fk_courseid = A.fk_courseid
                           AND APP.fk_dgacasessionid = A.fk_dgacasessionid
                        WHERE S.fk_collegeid = ? AND S.fk_degreeid = ?
                          AND A.fk_dgacasessionid = ? AND DC.fk_semesterid = ?
                          {ex_clause}
                          AND ISNULL(APP.{col}, 0) = 0
                    ) p
                    """,
                    base_params
                )
                return 'YES' if pending == 0 else 'NO'

            results.append({
                'degree_name': degree_name,
                'semester_id': sem_id,
                'semester_roman': sem['semester_roman'],
                'advisor': stage_status('advisor'),
                'teacher': stage_status('teacher'),
                'dsw': stage_status('dsw'),
                'library': stage_status('library'),
                'fee': stage_status('fee'),
                'dean': stage_status('dean'),
                'deanpgs': stage_status('deanpgs'),
                'registrar': stage_status('registrar'),
            })

        return results

    @staticmethod
    def get_course_approval_pending_students(filters, detail_semester_id):
        """
        Details for the "Rejected/Pending Student List" section.
        Returns students who have any pending approval in the selected semester.
        """
        college_id = filters.get('college_id')
        session_id = filters.get('session_id')
        degree_id = filters.get('degree_id')
        exconfig_id = filters.get('exconfig_id')
        if not all([college_id, session_id, degree_id, exconfig_id, detail_semester_id]):
            return []

        app_cols = MiscAcademicsModel._table_columns('SMS_StuCourseAllocation_Approval_staffwise')
        stages = [
            ('Advisor', next((c for c in ('adv_aprrovalstatus', 'adv_approvalstatus', 'advisor_approvalstatus', 'advisorstatus') if c in app_cols), None)),
            ('Teacher', next((c for c in ('teacher_aprrovalstatus', 'teach_aprrovalstatus', 'teach_approvalstatus', 'teacher_approvalstatus', 'teacherstatus') if c in app_cols), None)),
            ('DSW', next((c for c in ('dsw_aprrovalstatus', 'dsw_approvalstatus') if c in app_cols), None)),
            ('Library', next((c for c in ('lib_aprrovalstatus', 'library_aprrovalstatus', 'librarian_aprrovalstatus') if c in app_cols), None)),
            ('Fee', next((c for c in ('fee_aprrovalstatus', 'fee_approvalstatus') if c in app_cols), None)),
            ('Dean', next((c for c in ('dean_aprrovalstatus', 'dean_approvalstatus') if c in app_cols), None)),
            ('DeanPGS', next((c for c in ('deanpgs_aprrovalstatus', 'deanpgs_approvalstatus') if c in app_cols), None)),
            ('Registrar', next((c for c in ('registrar_aprrovalstatus', 'registrar_approvalstatus', 'reg_aprrovalstatus', 'reg_approvalstatus') if c in app_cols), None)),
        ]
        stages = [(label, col) for (label, col) in stages if col]
        if not stages:
            return []

        def _pending_expr(col):
            return f"""(
                {col} IS NULL OR NOT (
                    TRY_CONVERT(INT, {col}) > 0
                    OR UPPER(CONVERT(VARCHAR(20), {col})) IN ('A','Y','YES','APPROVED')
                    OR EXISTS (
                        SELECT 1 FROM SMS_AdvisoryStatus_Mst ST
                        WHERE ST.pk_advstatusid = TRY_CONVERT(INT, {col})
                          AND ST.status_desc LIKE 'Approved%'
                    )
                )
            )"""

        # Aggregate per-student pending flags across all allocated courses.
        select_flags = []
        for label, col in stages:
            alias = f"pend_{label.lower().replace(' ', '')}"
            select_flags.append(f"MAX(CASE WHEN {_pending_expr('APP.' + col)} THEN 1 ELSE 0 END) AS {alias}")

        sql = f"""
            SELECT
                S.pk_sid,
                S.fullname,
                COALESCE(NULLIF(LTRIM(RTRIM(S.AdmissionNo)), ''), NULLIF(LTRIM(RTRIM(S.enrollmentno)), '')) AS AdmissionNo,
                {', '.join(select_flags)}
            FROM SMS_StuCourseAllocation A
            INNER JOIN SMS_Student_Mst S ON A.fk_sturegid = S.pk_sid
            LEFT JOIN SMS_StuCourseAllocation_Approval_staffwise APP
                ON APP.fk_sturegid = A.fk_sturegid
               AND APP.fk_courseid = A.fk_courseid
               AND APP.fk_exconfigid = A.fk_exconfigid
            WHERE S.fk_collegeid = ? AND S.fk_degreeid = ?
              AND A.fk_dgacasessionid = ? AND A.fk_exconfigid = ?
              AND A.fk_degreecycleid = ?
            GROUP BY S.pk_sid, S.fullname, S.AdmissionNo, S.enrollmentno
        """
        rows = DB.fetch_all(sql, [college_id, degree_id, session_id, exconfig_id, detail_semester_id])

        out = []
        for r in rows:
            pending = []
            for label, _col in stages:
                alias = f"pend_{label.lower().replace(' ', '')}"
                try:
                    is_pend = int(r.get(alias) or 0) == 1
                except Exception:
                    is_pend = False
                if is_pend:
                    pending.append(label)
            if pending:
                r['pending_stages'] = ", ".join(pending)
                out.append(r)

        out.sort(key=lambda x: (x.get('fullname') or '').lower())
        return out

    @staticmethod
    def get_course_approval_student_courses(filters, detail_semester_id, student_id):
        college_id = filters.get('college_id')
        session_id = filters.get('session_id')
        degree_id = filters.get('degree_id')
        exconfig_id = filters.get('exconfig_id')
        if not all([college_id, session_id, degree_id, exconfig_id, detail_semester_id, student_id]):
            return []

        sql = """
            SELECT
                C.coursecode,
                C.coursename,
                A.crhrth,
                A.crhrpr
            FROM SMS_StuCourseAllocation A
            INNER JOIN SMS_Course_Mst C ON A.fk_courseid = C.pk_courseid
            INNER JOIN SMS_Student_Mst S ON A.fk_sturegid = S.pk_sid
            WHERE S.fk_collegeid = ? AND S.fk_degreeid = ?
              AND A.fk_dgacasessionid = ? AND A.fk_exconfigid = ?
              AND A.fk_degreecycleid = ?
              AND A.fk_sturegid = ?
            ORDER BY C.coursecode
        """
        return DB.fetch_all(sql, [college_id, degree_id, session_id, exconfig_id, detail_semester_id, student_id])

class StudentExtensionModel:
    @staticmethod
    def get_students_for_extension(filters):
        sql = """
            SELECT
                S.pk_sid,
                S.fullname,
                S.enrollmentno,
                COALESCE(NULLIF(LTRIM(RTRIM(S.AdmissionNo)), ''), NULLIF(LTRIM(RTRIM(S.enrollmentno)), '')) AS AdmissionNo
            FROM SMS_Student_Mst S
            LEFT JOIN SMS_DegreeCycle_Mst DC ON S.fk_degreecycleidcurrent = DC.pk_degreecycleid
            WHERE S.fk_collegeid = ? AND S.fk_curr_session = ? AND S.fk_degreeid = ?
        """
        params = [filters['college_id'], filters['session_id'], filters['degree_id']]

        if filters.get('semester_id'):
            sql += " AND DC.fk_semesterid = ?"
            params.append(filters['semester_id'])

        if filters.get('branch_id') and str(filters['branch_id']) != '0':
            sql += " AND S.fk_branchid = ?"
            params.append(filters['branch_id'])

        enrollment_term = (filters.get('enrollment_no') or '').strip()
        if enrollment_term:
            sql += " AND S.enrollmentno LIKE ?"
            params.append(f"%{enrollment_term}%")

        sql += " ORDER BY S.fullname"
        return DB.fetch_all(sql, params)

    @staticmethod
    def get_extensions_paginated(search_term=None, page=1, per_page=10):
        offset = (page - 1) * per_page
        sql = """
            SELECT E.*, S.fullname as s_name,
                   COALESCE(NULLIF(LTRIM(RTRIM(S.AdmissionNo)), ''), NULLIF(LTRIM(RTRIM(S.enrollmentno)), '')) AS AdmissionNo,
                   SEM1.semester_roman as from_sem, SEM2.semester_roman as to_sem,
                   SES1.sessionname as from_session, SES2.sessionname as to_session
            FROM SMS_StuExtension_Mst E
            INNER JOIN SMS_Student_Mst S ON E.fk_sid = S.pk_sid
            LEFT JOIN SMS_Semester_Mst SEM1 ON E.fk_ext_fromSem = SEM1.pk_semesterid
            LEFT JOIN SMS_Semester_Mst SEM2 ON E.fk_extToSem = SEM2.pk_semesterid
            LEFT JOIN SMS_AcademicSession_Mst SES1 ON E.fk_ext_from_session = SES1.pk_sessionid
            LEFT JOIN SMS_AcademicSession_Mst SES2 ON E.fk_ext_to_sesion = SES2.pk_sessionid
        """
        params = []
        if search_term:
            sql += " WHERE S.fullname LIKE ? OR S.AdmissionNo LIKE ? OR S.enrollmentno LIKE ?"
            params.extend([f'%{search_term}%', f'%{search_term}%'])
            params.append(f'%{search_term}%')
            
        sql += f" ORDER BY E.alloc_date DESC OFFSET {offset} ROWS FETCH NEXT {per_page} ROWS ONLY"
        items = DB.fetch_all(sql, params)
        
        count_sql = "SELECT COUNT(*) as cnt FROM SMS_StuExtension_Mst E INNER JOIN SMS_Student_Mst S ON E.fk_sid = S.pk_sid"
        if search_term:
            count_sql += " WHERE S.fullname LIKE ? OR S.AdmissionNo LIKE ? OR S.enrollmentno LIKE ?"
            total = DB.fetch_one(count_sql, params)['cnt']
        else:
            total = DB.fetch_one(count_sql)['cnt']
            
        return items, total

    @staticmethod
    def save_extensions(data):
        student_ids = data.getlist('student_ids')
        if not student_ids:
            return False

        from_session = data.get('session_id')
        from_semester = data.get('semester_id')

        # Best-effort insert matching expected legacy table fields.
        sql = """
            INSERT INTO SMS_StuExtension_Mst
                (fk_sid, fk_ext_from_session, fk_ext_fromSem, fk_ext_to_sesion, fk_extToSem, alloc_date, remarks)
            VALUES (?, ?, ?, ?, ?, GETDATE(), ?)
        """

        for sid in student_ids:
            to_session = data.get(f'to_session_{sid}') or from_session
            to_semester = data.get(f'to_semester_{sid}')
            remarks = (data.get(f'remarks_{sid}') or '').strip()

            if not to_semester or str(to_semester).strip() in ('0', '-- Select Semester --', ' -- Select Semester -- '):
                continue

            DB.execute(sql, [sid, from_session, from_semester, to_session, to_semester, remarks])

        return True


class ExtensionManagementModel:
    @staticmethod
    def get_students(filters):
        # In the live system, the student dropdown is driven by students who have an extension record
        # for the selected session + semester.
        sql = """
            SELECT DISTINCT
                S.pk_sid,
                S.enrollmentno,
                S.fullname
            FROM SMS_StuExtension_Mst E
            INNER JOIN SMS_Student_Mst S ON E.fk_sid = S.pk_sid
            WHERE S.fk_collegeid = ?
              AND S.fk_degreeid = ?
              AND E.fk_ext_to_sesion = ?
              AND E.fk_extToSem = ?
        """
        params = [filters['college_id'], filters['degree_id'], filters.get('session_id'), filters.get('semester_id')]

        if filters.get('branch_id') and str(filters['branch_id']) != '0':
            sql += " AND S.fk_branchid = ?"
            params.append(filters['branch_id'])

        sql += " ORDER BY S.enrollmentno, S.fullname"
        return DB.fetch_all(sql, params)

    @staticmethod
    def get_courses(filters):
        student_id = filters.get('student_id')
        semester_id = filters.get('semester_id')
        session_id = filters.get('session_id')

        # Primary source for Extension Management: extension course allocation table.
        # This matches the legacy Extension Management screen (courses shown per selected extended student).
        if student_id:
            sql = """
                SELECT DISTINCT
                    C.pk_courseid,
                    C.coursename,
                    C.coursecode,
                    COALESCE(
                        CASE CP.courseplan
                            WHEN 'MA' THEN 'MAJOR'
                            WHEN 'MI' THEN 'MINOR'
                            WHEN 'SU' THEN 'SUPPORTING'
                            WHEN 'NC' THEN 'NON CREDIT'
                            WHEN 'DE' THEN 'DEFICIENCY'
                            WHEN 'CP' THEN 'COMMON'
                            WHEN 'OP' THEN 'OPTIONAL'
                            WHEN 'RE' THEN 'RESEARCH'
                            ELSE NULL
                        END,
                        T.coursetype,
                        ''
                    ) as coursetype,
                    ISNULL(C.crhr_theory, 0) as cr_th,
                    ISNULL(C.crhr_practical, 0) as cr_pr
                FROM SMS_StuCourseAllocationExtensionPGPHD E
                INNER JOIN SMS_Course_Mst C ON E.fk_courseid = C.pk_courseid
                LEFT JOIN Sms_course_Approval CP ON CP.fk_sturegid = E.fk_sturegid AND CP.fk_courseid = E.fk_courseid
                LEFT JOIN SMS_CourseType_Mst T ON C.fk_coursetypeid = T.pk_coursetypeid
                WHERE E.fk_sturegid = ?
                ORDER BY C.coursecode
            """
            rows = DB.fetch_all(sql, [student_id])
            if rows:
                return rows

        # Live page shows the student's "Programme of Work" / approved course plan (Major/Minor/Non-credit/etc)
        # even for extension semesters, so do not filter by semester here.
        if student_id:
            plan_rows = AdvisoryModel.get_student_course_plan(student_id)
            if plan_rows:
                res = []
                for r in plan_rows:
                    res.append({
                        'pk_courseid': r.get('fk_courseid') or r.get('pk_courseid'),
                        'coursename': r.get('coursename'),
                        'coursecode': r.get('coursecode'),
                        'coursetype': (r.get('type_name') or r.get('coursetype') or '').upper(),
                        'cr_th': r.get('crhr_theory', 0),
                        'cr_pr': r.get('crhr_practical', 0),
                    })
                return res

        # Fallback: show the student's actually allocated courses for the selected session+semester.
        # This avoids over-showing "possible" courses that the student hasn't taken.
        if student_id:
            alloc_sql = """
                SELECT DISTINCT
                    C.pk_courseid,
                    C.coursename,
                    C.coursecode,
                    COALESCE(
                        CASE CP.courseplan
                            WHEN 'MA' THEN 'MAJOR'
                            WHEN 'MI' THEN 'MINOR'
                            WHEN 'SU' THEN 'SUPPORTING'
                            WHEN 'NC' THEN 'NON CREDIT'
                            WHEN 'DE' THEN 'DEFICIENCY'
                            WHEN 'CP' THEN 'COMMON'
                            WHEN 'OP' THEN 'OPTIONAL'
                            WHEN 'RE' THEN 'RESEARCH'
                            ELSE NULL
                        END,
                        T.coursetype,
                        ''
                    ) as coursetype,
                    ISNULL(C.crhr_theory, 0) as cr_th,
                    ISNULL(C.crhr_practical, 0) as cr_pr
                FROM SMS_StuCourseAllocation A
                INNER JOIN SMS_Course_Mst C ON A.fk_courseid = C.pk_courseid
                LEFT JOIN SMS_DegreeCycle_Mst DC ON A.fk_degreecycleid = DC.pk_degreecycleid
                LEFT JOIN Sms_course_Approval CP ON CP.fk_sturegid = A.fk_sturegid AND CP.fk_courseid = A.fk_courseid
                LEFT JOIN SMS_CourseType_Mst T ON C.fk_coursetypeid = T.pk_coursetypeid
                WHERE A.fk_sturegid = ?
                  AND (? IS NULL OR A.fk_dgacasessionid = ?)
                  AND (? IS NULL OR DC.fk_semesterid = ?)
                ORDER BY C.coursecode
            """
            alloc_rows = DB.fetch_all(alloc_sql, [student_id, session_id, session_id, semester_id, semester_id])
            if alloc_rows:
                return alloc_rows

        # Fallback: degree/semester/session-specific course list.
        sql = """
            SELECT DISTINCT
                C.pk_courseid,
                C.coursename,
                C.coursecode,
                ISNULL(T.coursetype, '') AS coursetype,
                ISNULL(C.crhr_theory, 0) AS cr_th,
                ISNULL(C.crhr_practical, 0) AS cr_pr
            FROM SMS_Course_Mst_Dtl D
            INNER JOIN SMS_Course_Mst C ON D.fk_courseid = C.pk_courseid
            LEFT JOIN SMS_CourseType_Mst T ON C.fk_coursetypeid = T.pk_coursetypeid
            LEFT JOIN SMS_AcademicSession_Mst SEL ON SEL.pk_sessionid = ?
            LEFT JOIN SMS_AcademicSession_Mst SFrom ON D.fk_sessionid_from = SFrom.pk_sessionid
            LEFT JOIN SMS_AcademicSession_Mst STo ON D.fk_sessionid_upto = STo.pk_sessionid
            WHERE D.fk_degreeid = ? AND D.fk_semesterid = ?
              AND (
                    ? IS NULL OR SEL.pk_sessionid IS NULL
                    OR (
                        SEL.sessionorder >= ISNULL(SFrom.sessionorder, SEL.sessionorder)
                        AND SEL.sessionorder <= ISNULL(STo.sessionorder, SEL.sessionorder)
                    )
                  )
            ORDER BY C.coursecode
        """
        params = [filters.get('session_id'), filters.get('degree_id'), semester_id, filters.get('session_id')]
        return DB.fetch_all(sql, params)

class MessagingModel:
    @staticmethod
    def get_students_for_messaging(filters):
        sql = """
            SELECT
                S.pk_sid,
                S.fullname as studentname,
                COALESCE(NULLIF(LTRIM(RTRIM(S.AdmissionNo)), ''), NULLIF(LTRIM(RTRIM(S.enrollmentno)), '')) AS AdmissionNo,
                S.p_emailid as emailid,
                S.phoneno as mobileno
            FROM SMS_Student_Mst S
            LEFT JOIN SMS_DegreeCycle_Mst DC ON S.fk_degreecycleidcurrent = DC.pk_degreecycleid
            WHERE S.fk_collegeid = ? AND S.fk_curr_session = ? AND S.fk_degreeid = ?
        """
        params = [filters['college_id'], filters['session_id'], filters['degree_id']]
        
        if filters.get('semester_id'):
            sql += " AND DC.fk_semesterid = ?"
            params.append(filters['semester_id'])
            
        if filters.get('branch_id') and str(filters['branch_id']) != '0':
            sql += " AND S.fk_branchid = ?"
            params.append(filters['branch_id'])
            
        return DB.fetch_all(sql, params)

    @staticmethod
    def log_message(data):
        sql = """
            INSERT INTO SMS_SMSlog_Status
                (enrollmentno, SMSSendDate, SMSDescription, fk_SMSSent_to, fk_SMSsent_by, IPAddress)
            VALUES (?, GETDATE(), ?, ?, ?, ?)
        """
        msg_text = str(data.get('message') or '')[:500]
        sent_by = str(data.get('user_id') or '')[:10]
        ip_addr = str(data.get('ip_address') or '')[:60]
        for sid in data.get('student_ids', []):
            stu = DB.fetch_one(
                "SELECT COALESCE(NULLIF(LTRIM(RTRIM(enrollmentno)), ''), NULLIF(LTRIM(RTRIM(AdmissionNo)), '')) AS enroll, phoneno FROM SMS_Student_Mst WHERE pk_sid = ?",
                [sid]
            ) or {}
            enroll = str(stu.get('enroll') or sid)[:25]
            sent_to = str(stu.get('phoneno') or '')[:30]
            DB.execute(sql, [enroll, msg_text, sent_to, sent_by, ip_addr])
        return True

class AcademicsModel:
    @staticmethod
    def get_faculties():
        return DB.fetch_all("SELECT * FROM SMS_Faculty_Mst ORDER BY faculty")

    @staticmethod
    def save_faculty(data):
        if data.get('pk_facultyid'):
            return DB.execute("UPDATE SMS_Faculty_Mst SET faculty=?, facultyshort=?, rpt_order=?, Remarks=? WHERE pk_facultyid=?",
                            [data['faculty'], data['facultyshort'], data['rpt_order'], data['remarks'], data['pk_facultyid']])
        else:
            return DB.execute("INSERT INTO SMS_Faculty_Mst (faculty, facultyshort, rpt_order, Remarks) VALUES (?, ?, ?, ?)",
                            [data['faculty'], data['facultyshort'], data['rpt_order'], data['remarks']])

    @staticmethod
    def get_colleges_simple():
        from app.cache import data_cache, cached_call
        return cached_call(
            data_cache, ('acad_colleges_simple',), 300.0,
            lambda: DB.fetch_all("SELECT pk_collegeid as id, collegename as name FROM SMS_College_Mst ORDER BY collegename")
        )

    @staticmethod
    def get_colleges(page=1, per_page=10):
        offset = (page - 1) * per_page
        total = DB.fetch_scalar("SELECT COUNT(*) FROM SMS_College_Mst")
        query = f"""
            SELECT C.*, T.collegypedesc as college_type
            FROM SMS_College_Mst C
            LEFT JOIN SMS_CollegeTpye_Mst T ON C.fk_collegetypeid = T.pk_collegetypeid
            ORDER BY C.pk_collegeid ASC
            OFFSET {offset} ROWS FETCH NEXT {per_page} ROWS ONLY
        """
        return DB.fetch_all(query), total

    @staticmethod
    def save_college(data):
        conn = DB.get_connection()
        cursor = conn.cursor()
        try:
            def to_int_or_none(val):
                if val is None:
                    return None
                sval = str(val).strip()
                if not sval or not sval.isdigit():
                    return None
                return int(sval)

            loc_id = data.get('loc_id')
            if loc_id is not None:
                loc_id = str(loc_id).strip()
                if not loc_id:
                    loc_id = None
            type_id = to_int_or_none(data.get('type_id'))
            raw_city = data.get('city_id')
            city_id = to_int_or_none(raw_city)
            if city_id is None and raw_city:
                sval = str(raw_city).strip()
                m = re.search(r'(\d+)$', sval)
                if m:
                    city_id = int(m.group(1))

            if data.get('pk_id'):
                cid = data['pk_id']
                cursor.execute("""
                    UPDATE SMS_College_Mst SET collegename=?, collegecode=?, address=?, contactperson=?, contactno=?,
                    emailid=?, websiteaddress=?, fk_locid=?, remarks=?, fk_collegetypeid=?, fk_cityid=? WHERE pk_collegeid=?
                """, [data['name'], data['code'], data['address'], data['contactperson'], data['contactno'],
                    data['email'], data['website'], loc_id, data['remarks'], 
                    type_id, city_id, cid])
                cursor.execute("DELETE FROM SMS_College_Dtl WHERE fk_collegeid=?", [cid])
            else:
                cursor.execute("""
                    INSERT INTO SMS_College_Mst (collegename, collegecode, address, contactperson, contactno, emailid, websiteaddress, fk_locid, remarks, fk_collegetypeid, fk_cityid)
                    OUTPUT INSERTED.pk_collegeid
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """, [data['name'], data['code'], data['address'], data['contactperson'], data['contactno'],
                    data['email'], data['website'], loc_id, data['remarks'], 
                    type_id, city_id])
                cid = cursor.fetchone()[0]

            deans = data.getlist('dean_id[]')
            dean_names = data.getlist('dean_name[]')
            dean_abouts = data.getlist('dean_about[]')
            from_dates = data.getlist('from_date[]')
            to_dates = data.getlist('to_date[]')

            from app.security import safe_date_iso
            for i in range(len(deans)):
                if deans[i] and str(deans[i]).strip():
                    cursor.execute("""
                        INSERT INTO SMS_College_Dtl (fk_collegeid, fk_deanid, Deanname, deanhistory, fromdate, todate)
                        VALUES (?, ?, ?, ?, ?, ?)
                    """, [cid, deans[i], dean_names[i], dean_abouts[i], 
                          safe_date_iso(from_dates[i]) if i < len(from_dates) else None, 
                          safe_date_iso(to_dates[i]) if i < len(to_dates) else None])
            
            conn.commit()
            return True
        except Exception as e:
            conn.rollback()
            raise e
        finally:
            conn.close()

    @staticmethod
    def get_cities():
        return DB.fetch_all("""
            SELECT pk_countryid AS id,
                   LTRIM(RTRIM(REPLACE(REPLACE(countryname, CHAR(13), ''), CHAR(10), ''))) AS name
            FROM CountryState_Master
            WHERE Type = 3
            ORDER BY pk_countryid
        """)

    @staticmethod
    def get_college_full_details(college_id):
        college = DB.fetch_one("""
            SELECT *
            FROM SMS_College_Mst
            WHERE pk_collegeid = ?
        """, [college_id])
        if college:
            college['locname'] = None
            college['cityname'] = None
            if college.get('fk_locid'):
                try:
                    college['locname'] = DB.fetch_scalar("SELECT locname FROM Location_Mst WHERE pk_locid = ?", [college['fk_locid']])
                except Exception:
                    college['locname'] = None
            if college.get('fk_cityid'):
                try:
                    college['cityname'] = DB.fetch_scalar(
                        "SELECT LTRIM(RTRIM(REPLACE(REPLACE(countryname, CHAR(13), ''), CHAR(10), ''))) FROM CountryState_Master WHERE pk_countryid = ?",
                        [college['fk_cityid']]
                    )
                except Exception:
                    college['cityname'] = None
            if college.get('locname') and ',' in str(college.get('locname')):
                try:
                    loc_city = str(college.get('locname')).split(',', 1)[1].strip()
                    if loc_city:
                        college['cityname'] = loc_city
                except Exception:
                    pass
            if not college.get('cityname'):
                for key in college.keys():
                    k = str(key).lower()
                    if k in ('city', 'cityname', 'city_name') and college.get(key):
                        college['cityname'] = college.get(key)
                        break
            details = DB.fetch_all("SELECT * FROM SMS_College_Dtl WHERE fk_collegeid = ?", [college_id])
            for d in details:
                raw_from = d.get('fromdate')
                raw_to = d.get('todate')
                d['fromdate_fmt'] = raw_from.strftime('%d/%m/%Y') if hasattr(raw_from, 'strftime') else ''
                d['todate_fmt'] = raw_to.strftime('%d/%m/%Y') if hasattr(raw_to, 'strftime') else ''
                for k in list(d.keys()):
                    if hasattr(d[k], 'strftime'):
                        d[k] = d[k].strftime('%Y-%m-%d')
                if d.get('fromdate'):
                    d['fromdate_iso'] = d['fromdate']
                if d.get('todate'):
                    d['todate_iso'] = d['todate']
            # Convert any datetime in the college record too
            for k in list(college.keys()):
                if hasattr(college[k], 'strftime'):
                    college[k] = college[k].strftime('%Y-%m-%d')
            college['details'] = details
        return college

    @staticmethod
    def get_all_degrees():
        from app.cache import data_cache, cached_call
        return cached_call(
            data_cache, ('acad_all_degrees',), 300.0,
            lambda: DB.fetch_all("""
                SELECT D.pk_degreeid as id, D.degreename as name, T.isug, D.isphd
                FROM SMS_Degree_Mst D
                LEFT JOIN SMS_DegreeType_Mst T ON D.fk_degreetypeid = T.pk_degreetypeid
                WHERE D.degreename NOT LIKE '%---%'
                ORDER BY D.degreename
            """)
        )

    @staticmethod
    def get_pg_phd_degrees():
        from app.cache import data_cache, cached_call
        return cached_call(
            data_cache, ('acad_pg_phd_degrees',), 300.0,
            lambda: DB.fetch_all("""
                SELECT D.pk_degreeid as id, D.degreename as name, T.isug, D.isphd
                FROM SMS_Degree_Mst D
                LEFT JOIN SMS_DegreeType_Mst T ON D.fk_degreetypeid = T.pk_degreetypeid
                WHERE D.degreename NOT LIKE '%---%' AND D.fk_degreetypeid IN (1, 2, 4)
                ORDER BY D.degreename
            """)
        )

    @staticmethod
    def get_degrees_paginated(page=1, per_page=10):
        offset = (page - 1) * per_page
        total = DB.fetch_scalar("SELECT COUNT(*) FROM SMS_Degree_Mst")
        query = f"""
            SELECT D.*, T.degreetype
            FROM SMS_Degree_Mst D
            LEFT JOIN SMS_DegreeType_Mst T ON D.fk_degreetypeid = T.pk_degreetypeid
            ORDER BY D.degreename
            OFFSET {offset} ROWS FETCH NEXT {per_page} ROWS ONLY
        """
        return DB.fetch_all(query), total

    @staticmethod
    def save_degree(data):
        is_phd = 1 if data.get('isphd') else 0
        dept_req = 1 if data.get('deptreq') else 0
        if data.get('pk_id'):
            return DB.execute("""
                UPDATE SMS_Degree_Mst SET degreename=?, degree_desc=?, DegreeCode=?, fk_degreetypeid=?,
                minsem=?, maxsem=?, isphd=?, isdepartmentreq=?, degreename_hindi=? WHERE pk_degreeid=?
            """, [data['name'], data.get('desc', ''), data['code'], data['type_id'],
                data.get('min_sem', 1), data.get('max_sem', 8), is_phd, dept_req, data.get('hindi_name'), data['pk_id']])
        else:
            return DB.execute("""
                INSERT INTO SMS_Degree_Mst (degreename, degree_desc, DegreeCode, fk_degreetypeid, minsem, maxsem, isphd, isdepartmentreq, degreename_hindi)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
            """, [data['name'], data.get('desc', ''), data['code'], data['type_id'],
                data.get('min_sem', 1), data.get('max_sem', 8), is_phd, dept_req, data.get('hindi_name')])

    @staticmethod
    def get_college_all_degrees(college_id):
        from app.cache import data_cache, cached_call
        return cached_call(
            data_cache, ('acad_col_all_deg', str(college_id)), 300.0,
            lambda: DB.fetch_all("""
                SELECT DISTINCT D.pk_degreeid as id, D.degreename as name
                FROM SMS_CollegeDegreeBranchMap_Mst M
                INNER JOIN SMS_Degree_Mst D ON M.fk_Degreeid = D.pk_degreeid
                WHERE M.fk_CollegeId = ?
                ORDER BY D.degreename
            """, [college_id])
        )

    @staticmethod
    def get_college_pg_degrees(college_id):
        from app.cache import data_cache, cached_call
        return cached_call(
            data_cache, ('acad_col_pg_deg', str(college_id)), 300.0,
            lambda: DB.fetch_all("""
                SELECT DISTINCT D.pk_degreeid as id, D.degreename as name
                FROM SMS_CollegeDegreeBranchMap_Mst M
                INNER JOIN SMS_Degree_Mst D ON M.fk_Degreeid = D.pk_degreeid
                INNER JOIN SMS_DegreeType_Mst T ON D.fk_degreetypeid = T.pk_degreetypeid
                WHERE M.fk_CollegeId = ? AND T.isug IN ('M', 'P')
                ORDER BY D.degreename
            """, [college_id])
        )

    @staticmethod
    def get_college_ug_degrees(college_id):
        from app.cache import data_cache, cached_call
        return cached_call(
            data_cache, ('acad_col_ug_deg', str(college_id)), 300.0,
            lambda: DB.fetch_all("""
                SELECT DISTINCT D.pk_degreeid as id, D.degreename as name
                FROM SMS_CollegeDegreeBranchMap_Mst M
                INNER JOIN SMS_Degree_Mst D ON M.fk_Degreeid = D.pk_degreeid
                INNER JOIN SMS_DegreeType_Mst T ON D.fk_degreetypeid = T.pk_degreetypeid
                WHERE M.fk_CollegeId = ? AND T.isug = 'B'
                ORDER BY D.degreename
            """, [college_id])
        )

    @staticmethod
    def get_college_degrees(college_id):
        from app.cache import data_cache, cached_call
        return cached_call(
            data_cache, ('acad_col_deg', str(college_id)), 300.0,
            lambda: DB.fetch_all("""
                SELECT DISTINCT D.pk_degreeid as id, D.degreename as name, T.isug, D.isphd
                FROM SMS_CollegeDegreeBranchMap_Mst M
                INNER JOIN SMS_Degree_Mst D ON M.fk_Degreeid = D.pk_degreeid
                LEFT JOIN SMS_DegreeType_Mst T ON D.fk_degreetypeid = T.pk_degreetypeid
                WHERE M.fk_CollegeId = ?
                ORDER BY D.degreename
            """, [college_id])
        )

    @staticmethod
    def get_college_degree_specializations(college_id, degree_id, scope_for_user=True):
        # Fetches specializations for a college-degree combination
        # Try primary mapping table first
        query = """
        SELECT DISTINCT B.Pk_BranchId as id, B.Branchname as name, B.fk_deptidDdo
        FROM SMS_CollegeDegreeBranchMap_dtl D
        INNER JOIN SMS_CollegeDegreeBranchMap_Mst M ON D.fk_Coldgbrmapid = M.PK_Coldgbrid
        INNER JOIN SMS_BranchMst B ON D.fk_BranchId = B.Pk_BranchId
        WHERE M.fk_CollegeId = ? AND M.fk_Degreeid = ?
        ORDER BY B.Branchname
        """
        results = DB.fetch_all(query, [college_id, degree_id])
        
        if not results:
            # Try new mapping table
            query_new = """
            SELECT DISTINCT B.Pk_BranchId as id, B.Branchname as name, B.fk_deptidDdo
            FROM SMS_BranchMst B
            INNER JOIN SMS_CollegeDegreeBranchMap_dtlnew D ON B.Pk_BranchId = D.branchid   
            INNER JOIN SMS_CollegeDegreeBranchMap_Mst M ON D.fk_Coldgbrmapnewid = M.PK_Coldgbrid
            WHERE M.fk_CollegeId = ? AND M.fk_Degreeid = ?
            ORDER BY B.Branchname
            """
            results = DB.fetch_all(query_new, [college_id, degree_id])
            
        if not results:
            # Fallback: Get branches that are actually assigned to students of this degree
            query_stu = """
            SELECT DISTINCT B.Pk_BranchId as id, B.Branchname as name, B.fk_deptidDdo
            FROM SMS_BranchMst B
            INNER JOIN SMS_Student_Mst S ON B.Pk_BranchId = S.fk_branchid
            WHERE S.fk_collegeid = ? AND S.fk_degreeid = ?
            ORDER BY B.Branchname
            """
            results = DB.fetch_all(query_stu, [college_id, degree_id])

        if scope_for_user:
            results = AcademicsModel.filter_branches_for_current_user(results)
        return results

    @staticmethod
    def get_branches(faculty_id=None, sql_limit=""):
        query = "SELECT B.Pk_BranchId as id, B.Branchname as name, B.*, F.faculty FROM SMS_BranchMst B LEFT JOIN SMS_Faculty_Mst F ON B.Fk_Faculty_id = F.pk_facultyid"
        params = []
        if faculty_id:
            query += " WHERE B.Fk_Faculty_id = ?"
            params.append(faculty_id)
        query += f" ORDER BY B.Branchname {sql_limit}"
        return DB.fetch_all(query, params)

    @staticmethod
    def get_branches_paginated(page=1, per_page=10):
        offset = (page - 1) * per_page
        total = DB.fetch_scalar("SELECT COUNT(*) FROM SMS_BranchMst")
        query = f"""
            SELECT B.*, F.faculty, LTRIM(RTRIM(D.description)) AS dept_name
            FROM SMS_BranchMst B 
            LEFT JOIN SMS_Faculty_Mst F ON B.Fk_Faculty_id = F.pk_facultyid
            LEFT JOIN Department_Mst D ON B.fk_deptidDdo = D.pk_deptid
            ORDER BY B.Branchname 
            OFFSET {offset} ROWS FETCH NEXT {per_page} ROWS ONLY
        """
        return DB.fetch_all(query), total

    @staticmethod
    def save_branch(data):
        dept_ddo = (data.get('fk_deptidDdo') or '').strip() or None
        if data.get('pk_id'):
            return DB.execute(
                "UPDATE SMS_BranchMst SET Branchname=?, alias=?, Branchname_hindi=?, Fk_Faculty_id=?, Isactive=?, Remarks=?, fk_deptidDdo=? WHERE Pk_BranchId=?",
                [data['branchname'], data['alias'], data['branchname_hindi'], data['faculty_id'] or None, 1 if data.get('active') else 0, data['remarks'], dept_ddo, data['pk_id']]
            )
        else:
            return DB.execute(
                "INSERT INTO SMS_BranchMst (Branchname, alias, Branchname_hindi, Fk_Faculty_id, Isactive, Remarks, fk_deptidDdo) VALUES (?, ?, ?, ?, ?, ?, ?)",
                [data['branchname'], data['alias'], data['branchname_hindi'], data['faculty_id'] or None, 1 if data.get('active') else 0, data['remarks'], dept_ddo]
            )

    @staticmethod
    def get_mapping_details(map_id):
        details = []
        # Major specializations from legacy detail table
        rows = DB.fetch_all("""
            SELECT D.fk_BranchId, D.Remarks, D.coursetype, B.Branchname as specialization
            FROM SMS_CollegeDegreeBranchMap_dtl D
            INNER JOIN SMS_BranchMst B ON D.fk_BranchId = B.Pk_BranchId
            WHERE D.fk_Coldgbrmapid = ?
        """, [map_id])
        for r in rows:
            ct = (r.get('coursetype') or '').strip()
            spec_type = 'Major'
            if ct:
                if ct.upper() in ('MA', 'M', 'MAJOR'):
                    spec_type = 'Major'
                elif ct.upper() in ('MI', 'MINOR'):
                    spec_type = 'Minor'
                elif ct.upper() in ('S', 'SUP', 'SUPPORTING'):
                    spec_type = 'Supporting'
            details.append({
                'fk_BranchId': r.get('fk_BranchId'),
                'Remarks': r.get('Remarks'),
                'SpecializationType': spec_type,
                'specialization': r.get('specialization')
            })

        # Minor/Supporting from new detail table if present
        if AcademicsModel._table_exists('SMS_CollegeDegreeBranchMap_dtlnew'):
            rows2 = DB.fetch_all("""
                SELECT D.branchid as fk_BranchId, D.Remarks, D.coursetype, B.Branchname as specialization
                FROM SMS_CollegeDegreeBranchMap_dtlnew D
                INNER JOIN SMS_BranchMst B ON D.branchid = B.Pk_BranchId
                WHERE D.fk_Coldgbrmapnewid = ?
            """, [map_id])
            for r in rows2:
                ct = (r.get('coursetype') or '').strip().upper()
                if ct in ('M', 'MI', 'MINOR'):
                    spec_type = 'Minor'
                elif ct in ('S', 'SUP', 'SUPPORTING'):
                    spec_type = 'Supporting'
                else:
                    spec_type = 'Supporting'
                details.append({
                    'fk_BranchId': r.get('fk_BranchId'),
                    'Remarks': r.get('Remarks'),
                    'SpecializationType': spec_type,
                    'specialization': r.get('specialization')
                })

        def type_rank(t):
            if t == 'Major':
                return 1
            if t == 'Minor':
                return 2
            if t == 'Supporting':
                return 3
            return 9
        details.sort(key=lambda x: ((x.get('specialization') or '').lower(), type_rank(x.get('SpecializationType'))))
        return details

    @staticmethod
    def get_college_degree_mappings_paginated(page=1, per_page=10):
        offset = (page - 1) * per_page
        total = DB.fetch_scalar("SELECT COUNT(*) FROM SMS_CollegeDegreeBranchMap_Mst")
        query = f"""
            SELECT M.*, C.collegename, D.degreename
            FROM SMS_CollegeDegreeBranchMap_Mst M
            INNER JOIN SMS_College_Mst C ON M.fk_CollegeId = C.pk_collegeid
            INNER JOIN SMS_Degree_Mst D ON M.fk_Degreeid = D.pk_degreeid
            ORDER BY M.PK_Coldgbrid ASC
            OFFSET {offset} ROWS FETCH NEXT {per_page} ROWS ONLY
        """
        return DB.fetch_all(query), total

    @staticmethod
    def get_college_degree_spec_types():
        # As per live template: Major, Minor, Supporting
        return [
            {'id': 'Major', 'name': 'Major'},
            {'id': 'Minor', 'name': 'Minor'},
            {'id': 'Supporting', 'name': 'Supporting'}
        ]

    @staticmethod
    def save_mapping(data):
        conn = DB.get_connection()
        cursor = conn.cursor()
        try:
            college_id = data['college_id']
            degree_id = data['degree_id']
            remarks = data.get('remarks')
            spec_ids = data.getlist('spec_ids[]')
            spec_types = data.getlist('spec_types[]')
            spec_remarks = data.getlist('spec_remarks[]')

            degree_meta = DB.fetch_one("""
                SELECT D.isphd, T.isug
                FROM SMS_Degree_Mst D
                LEFT JOIN SMS_DegreeType_Mst T ON D.fk_degreetypeid = T.pk_degreetypeid
                WHERE D.pk_degreeid = ?
            """, [degree_id])
            allow_specs = False
            if degree_meta:
                isug = (degree_meta.get('isug') or '').strip()
                if isug in ('M', 'P'):
                    allow_specs = True
                elif degree_meta.get('isphd'):
                    allow_specs = True

            if data.get('pk_id'):
                map_id = data['pk_id']
                cursor.execute("UPDATE SMS_CollegeDegreeBranchMap_Mst SET fk_CollegeId=?, fk_Degreeid=?, Remarks=? WHERE PK_Coldgbrid=?",
                               [college_id, degree_id, remarks, map_id])
                cursor.execute("DELETE FROM SMS_CollegeDegreeBranchMap_dtl WHERE fk_Coldgbrmapid=?", [map_id])
                if AcademicsModel._table_exists('SMS_CollegeDegreeBranchMap_dtlnew'):
                    cursor.execute("DELETE FROM SMS_CollegeDegreeBranchMap_dtlnew WHERE fk_Coldgbrmapnewid=?", [map_id])
            else:
                cursor.execute("INSERT INTO SMS_CollegeDegreeBranchMap_Mst (fk_CollegeId, fk_Degreeid, Remarks) OUTPUT INSERTED.PK_Coldgbrid VALUES (?, ?, ?)",
                               [college_id, degree_id, remarks])
                map_id = cursor.fetchone()[0]

            if allow_specs:
                for i in range(len(spec_ids)):
                    if spec_ids[i]:
                        stype = (spec_types[i] or '').strip()
                        if stype.lower() == 'major':
                            cursor.execute("INSERT INTO SMS_CollegeDegreeBranchMap_dtl (fk_Coldgbrmapid, fk_BranchId, coursetype, Remarks) VALUES (?, ?, ?, ?)",
                                           [map_id, spec_ids[i], 'Ma', spec_remarks[i]])
                        elif stype.lower() == 'minor':
                            if AcademicsModel._table_exists('SMS_CollegeDegreeBranchMap_dtlnew'):
                                cursor.execute("INSERT INTO SMS_CollegeDegreeBranchMap_dtlnew (fk_Coldgbrmapnewid, branchid, coursetype, Remarks) VALUES (?, ?, ?, ?)",
                                               [map_id, spec_ids[i], 'M', spec_remarks[i]])
                        elif stype.lower() == 'supporting':
                            if AcademicsModel._table_exists('SMS_CollegeDegreeBranchMap_dtlnew'):
                                cursor.execute("INSERT INTO SMS_CollegeDegreeBranchMap_dtlnew (fk_Coldgbrmapnewid, branchid, coursetype, Remarks) VALUES (?, ?, ?, ?)",
                                               [map_id, spec_ids[i], 'S', spec_remarks[i]])

            conn.commit()
            return True
        except Exception as e:
            conn.rollback()
            raise e
        finally:
            conn.close()

    @staticmethod
    def delete_mapping(id):
        return DB.execute("DELETE FROM SMS_CollegeDegreeBranchMap_Mst WHERE PK_Coldgbrid = ?", [id])

    @staticmethod
    def get_degree_years():
        from app.cache import data_cache, cached_call
        return cached_call(
            data_cache, ('acad_deg_years',), 300.0,
            lambda: DB.fetch_all("SELECT * FROM SMS_DegreeYear_Mst ORDER BY dgyearorder")
        )

    @staticmethod
    def get_degree_years_paginated(page=1, per_page=10):
        offset = (page - 1) * per_page
        total = DB.fetch_scalar("SELECT COUNT(*) FROM SMS_DegreeYear_Mst")
        query = f"""
            SELECT * FROM SMS_DegreeYear_Mst 
            ORDER BY dgyearorder 
            OFFSET {offset} ROWS FETCH NEXT {per_page} ROWS ONLY
        """
        return DB.fetch_all(query), total

    @staticmethod
    def save_degree_year(data):
        from app.security import safe_int, safe_str
        char_val = safe_str(data.get('char'), 20)
        int_val = safe_int(data.get('int_val'), 0)
        roman_map = {1: 'I', 2: 'II', 3: 'III', 4: 'IV', 5: 'V', 6: 'VI', 7: 'VII', 8: 'VIII', 9: 'IX', 10: 'X'}
        roman_val = safe_str(data.get('roman'), 10) or roman_map.get(int_val, str(int_val))
        raw_order = str(data.get('order', '')).strip()
        order_val = safe_int(raw_order, int_val) if raw_order else int_val
        if data.get('pk_id'):
            return DB.execute("UPDATE SMS_DegreeYear_Mst SET degreeyear_char=?, degreeyear_int=?, degreeyear_roman=?, dgyearorder=? WHERE pk_degreeyearid=?",
                [char_val, int_val, roman_val, order_val, safe_int(data['pk_id'], 0)])
        else:
            return DB.execute("INSERT INTO SMS_DegreeYear_Mst (degreeyear_char, degreeyear_int, degreeyear_roman, dgyearorder) VALUES (?, ?, ?, ?)",
                [char_val, int_val, roman_val, order_val])

    @staticmethod
    def get_degree_cycles_paginated(page=1, per_page=10):
        offset = (page - 1) * per_page
        total = DB.fetch_scalar("SELECT COUNT(*) FROM SMS_DegreeCycle_Mst")
        query = f"""
            SELECT C.*, D.degreename, B.Branchname,
                   LTRIM(RTRIM(Y.degreeyear_char)) AS degreeyear_char,
                   LTRIM(RTRIM(S.semester_char)) AS semester_char,
                   LTRIM(RTRIM(S.semester_roman)) AS semester_roman
            FROM SMS_DegreeCycle_Mst C
            INNER JOIN SMS_Degree_Mst D ON C.fk_degreeid = D.pk_degreeid
            LEFT JOIN SMS_BranchMst B ON C.fk_branchid = B.Pk_BranchId
            LEFT JOIN SMS_DegreeYear_Mst Y ON C.fk_degreeyearid = Y.pk_degreeyearid
            LEFT JOIN SMS_Semester_Mst S ON C.fk_semesterid = S.pk_semesterid
            ORDER BY D.degreename ASC, Y.degreeyear_char ASC, S.semester_char ASC
            OFFSET {offset} ROWS FETCH NEXT {per_page} ROWS ONLY
        """
        return DB.fetch_all(query), total

    @staticmethod
    def save_degree_cycle(data):
        min_ogpa = data.get('min_ogpa', 0)
        auto_alloc = 1 if data.get('auto_alloc') else 0
        inc_num = data.get('inc_num', 0)
        inc_by = data.get('inc_by', 0)
        
        if data.get('pk_id'):
            return DB.execute("""
                UPDATE SMS_DegreeCycle_Mst SET fk_degreeid=?, fk_branchid=?, fk_degreeyearid=?,
                fk_semesterid=?, MinOGPA=?, AutoCourseAlloc=?, incnum=?, incby=? WHERE pk_degreecycleid=?
            """, [data['degree_id'], data.get('branch_id'), data['year_id'], data['sem_id'],
                min_ogpa, auto_alloc, inc_num, inc_by, data['pk_id']])
        else:
            return DB.execute("""
                INSERT INTO SMS_DegreeCycle_Mst (fk_degreeid, fk_branchid, fk_degreeyearid, fk_semesterid, MinOGPA, AutoCourseAlloc, incnum, incby)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            """, [data['degree_id'], data.get('branch_id'), data['year_id'], data['sem_id'],
                min_ogpa, auto_alloc, inc_num, inc_by])

    @staticmethod
    def get_employee_degree_mappings_paginated(page=1, per_page=10):
        offset = (page - 1) * per_page
        total = DB.fetch_scalar("SELECT COUNT(*) FROM SMS_EmployeeDegreeMap")
        query = f"""
            SELECT M.*, E.empname, D.degreename, C.collegename
            FROM SMS_EmployeeDegreeMap M 
            INNER JOIN UM_Users_Mst U ON M.FK_USERID = U.pk_userId
            INNER JOIN SAL_Employee_Mst E ON U.fk_empId = E.pk_empid 
            INNER JOIN SMS_Degree_Mst D ON M.FK_DegreeID = D.pk_degreeid 
            LEFT JOIN SMS_College_Mst C ON M.fk_collegeid = C.pk_collegeid
            ORDER BY E.empname 
            OFFSET {offset} ROWS FETCH NEXT {per_page} ROWS ONLY
        """
        return DB.fetch_all(query), total

    @staticmethod
    def get_degree_branches(degree_id, scope_for_user=True):
        rows = DB.fetch_all("""
            SELECT DISTINCT B.Pk_BranchId as id, B.BranchName as name, B.fk_deptidDdo
            FROM SMS_BranchMst B
            INNER JOIN SMS_CollegeDegreeBranchMap_dtl D ON B.Pk_BranchId = D.fk_branchid
            INNER JOIN SMS_CollegeDegreeBranchMap_Mst M ON D.fk_Coldgbrmapid = M.PK_Coldgbrid
            WHERE M.fk_Degreeid = ?
            ORDER BY B.BranchName
        """, [degree_id])
        if scope_for_user:
            rows = AcademicsModel.filter_branches_for_current_user(rows)
        return rows

    @staticmethod
    def get_degree_departments(degree_id, scope_for_user=True):
        query = """
        SELECT DISTINCT B.Pk_BranchId as id, B.Branchname as name, B.fk_deptidDdo
        FROM SMS_CollegeDegreeBranchMap_dtl D
        INNER JOIN SMS_BranchMst B ON D.fk_BranchId = B.Pk_BranchId
        INNER JOIN SMS_CollegeDegreeBranchMap_Mst M ON D.fk_Coldgbrmapid = M.PK_Coldgbrid
        WHERE M.fk_Degreeid = ?
        ORDER BY B.Branchname
        """
        rows = DB.fetch_all(query, [degree_id])
        if scope_for_user:
            rows = AcademicsModel.filter_branches_for_current_user(rows)
        return rows

    @staticmethod
    def save_employee_degree_mapping(data):
        user_id = data['user_id']
        college_id = data['college_id']
        degree_ids = data.getlist('degree_ids')
        conn = DB.get_connection()
        cursor = conn.cursor()
        try:
            for did in degree_ids:
                exists = DB.fetch_scalar("SELECT COUNT(*) FROM SMS_EmployeeDegreeMap WHERE FK_USERID=? AND FK_DegreeID=? AND fk_collegeid=?", [user_id, did, college_id])
                if not exists:
                    cursor.execute("INSERT INTO SMS_EmployeeDegreeMap (FK_USERID, FK_DegreeID, fk_collegeid, createdDate) VALUES (?, ?, ?, GETDATE())",
                                 [user_id, did, college_id])
            conn.commit()
            return True
        except:
            conn.rollback()
            return False
        finally:
            conn.close()

    @staticmethod
    def delete_employee_degree_mapping(map_id):
        return DB.execute("DELETE FROM SMS_EmployeeDegreeMap WHERE PK_EmDgMapID = ?", [map_id])

    @staticmethod
    def get_degree_config_details(degree_id):
        return DB.fetch_all("""
            SELECT Pk_degreedtlid, Fk_degreeid, Session_From, Session_Upto,
                   ISNULL(maxfailsubjectper, 0) AS maxfailsubjectper,
                   ISNULL(grading, 10) AS grading,
                   ISNULL(attempts, 1) AS attempts,
                   ISNULL(CGPA, 10.00) AS CGPA,
                   ISNULL(rptorder, 0) AS rptorder
            FROM SMS_Degree_Dtl
            WHERE Fk_degreeid = ?
            ORDER BY Pk_degreedtlid ASC
        """, [degree_id])

    @staticmethod
    def save_degree_config_details(degree_id, form):
        if not degree_id:
            return False
        s_from = form.getlist('cfg_session_from[]')
        s_to = form.getlist('cfg_session_to[]')
        max_fail = form.getlist('cfg_max_fail[]')
        grading = form.getlist('cfg_grading[]')
        attempts = form.getlist('cfg_attempts[]')
        cgpa = form.getlist('cfg_cgpa[]')
        rpt_order = form.getlist('cfg_rpt_order[]')
        conn = DB.get_connection()
        cur = conn.cursor()
        try:
            cur.execute("DELETE FROM SMS_Degree_Dtl WHERE Fk_degreeid = ?", [degree_id])
            for i in range(len(s_from)):
                sf = int(s_from[i]) if s_from[i] and str(s_from[i]).isdigit() else None
                st = int(s_to[i]) if i < len(s_to) and s_to[i] and str(s_to[i]).isdigit() else None
                if not sf:
                    continue
                mf = int(max_fail[i]) if i < len(max_fail) and str(max_fail[i]).strip().isdigit() else 0
                gr = int(grading[i]) if i < len(grading) and str(grading[i]).strip().isdigit() else 10
                at = int(attempts[i]) if i < len(attempts) and str(attempts[i]).strip().isdigit() else 1
                try:
                    cg = float(cgpa[i]) if i < len(cgpa) and str(cgpa[i]).strip() else 10.0
                except ValueError:
                    cg = 10.0
                ro = int(rpt_order[i]) if i < len(rpt_order) and str(rpt_order[i]).strip().isdigit() else 0
                cur.execute("""
                    INSERT INTO SMS_Degree_Dtl (Fk_degreeid, Session_From, Session_Upto, maxfailsubjectper, grading, attempts, CGPA, rptorder)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                """, [degree_id, sf, st, mf, gr, at, cg, ro])
            conn.commit()
            return True
        except Exception:
            conn.rollback()
            return False
        finally:
            conn.close()

    @staticmethod
    def get_degree_crhr(page=1, per_page=20):
        offset = (page - 1) * per_page
        total = DB.fetch_scalar("SELECT COUNT(*) FROM SMS_Degreewise_crhr")
        query = f"""
            SELECT C.pk_degreewise_crhr as id,
                   ISNULL(C.totalmincrhr, (SELECT TOP 1 crhrmin FROM SMS_Degreewise_crhr_Trn WHERE fk_degreewise_crhr = C.pk_degreewise_crhr)) as total_crhr,
                   D.degreename, S.semester_roman, C.fk_degreeid, C.fk_semesterid
            FROM SMS_Degreewise_crhr C
            INNER JOIN SMS_Degree_Mst D ON C.fk_degreeid = D.pk_degreeid
            INNER JOIN SMS_Semester_Mst S ON C.fk_semesterid = S.pk_semesterid
            ORDER BY D.degreename, S.semesterorder
            OFFSET {offset} ROWS FETCH NEXT {per_page} ROWS ONLY
        """
        return DB.fetch_all(query), total

    @staticmethod
    def get_degree_crhr_details(crhr_id):
        master = DB.fetch_one("SELECT pk_degreewise_crhr AS id, fk_degreeid, fk_semesterid, totalmincrhr FROM SMS_Degreewise_crhr WHERE pk_degreewise_crhr = ?", [crhr_id])
        details = DB.fetch_all("""
            SELECT pk_crhr_Trn AS trn_id, fk_coursetypeid, ISNULL(crhrmin, 0) AS crhrmin, ISNULL(crhrmax, 0) AS crhrmax
            FROM SMS_Degreewise_crhr_Trn
            WHERE fk_degreewise_crhr = ?
            ORDER BY pk_crhr_Trn ASC
        """, [crhr_id])
        return master, details
    @staticmethod
    def _get_table_columns(table_name):
        cols = DB.fetch_all("SELECT COLUMN_NAME FROM INFORMATION_SCHEMA.COLUMNS WHERE TABLE_NAME = ?", [table_name])
        return [c['COLUMN_NAME'] for c in cols]

    @staticmethod
    def _table_exists(table_name):
        return DB.fetch_scalar("SELECT COUNT(*) FROM INFORMATION_SCHEMA.TABLES WHERE TABLE_NAME = ?", [table_name]) > 0

    @staticmethod
    def _pick_column(cols, preferred):
        lower_map = {c.lower(): c for c in cols}
        for key in preferred:
            if key.lower() in lower_map:
                return lower_map[key.lower()]
        return None

    @staticmethod
    def _pick_pk(cols):
        for c in cols:
            cl = c.lower()
            if cl.startswith('pk_') and 'crhr' in cl:
                return c
        for c in cols:
            if c.lower().startswith('pk_'):
                return c
        return cols[0] if cols else None

    @staticmethod
    def _pick_degree_col(cols):
        return AcademicsModel._pick_column(cols, ['fk_degreeid', 'degreeid', 'fk_degree_id'])

    @staticmethod
    def _pick_fk_col(cols, master_pk):
        if master_pk and master_pk.lower().startswith('pk_'):
            candidate = f"fk_{master_pk[3:]}"
            picked = AcademicsModel._pick_column(cols, [candidate])
            if picked:
                return picked
        for c in cols:
            cl = c.lower()
            if cl.startswith('fk_') and 'crhr' in cl and 'id' in cl:
                return c
        return None

    @staticmethod
    def _pick_course_type_col(cols):
        return AcademicsModel._pick_column(cols, ['fk_coursetypeid', 'courseplanid', 'fk_courseplanid', 'fk_coursetype_id'])

    @staticmethod
    def _pick_min_col(cols):
        for c in cols:
            cl = c.lower()
            if 'min' in cl and ('crhr' in cl or 'credit' in cl):
                return c
        return None

    @staticmethod
    def _pick_max_col(cols):
        for c in cols:
            cl = c.lower()
            if 'max' in cl and ('crhr' in cl or 'credit' in cl):
                return c
        return None

    @staticmethod
    def _quote_ident(name):
        return f"[{name.replace(']', ']]')}]"

    @staticmethod
    def _get_table_columns_info(table_name):
        return DB.fetch_all("SELECT COLUMN_NAME FROM INFORMATION_SCHEMA.COLUMNS WHERE TABLE_NAME = ?", [str(table_name or '')])

    @staticmethod
    def _pick_batch_type_column(cols):
        # Prefer explicit theory/practical columns, then type
        for key in ['theory_practical', 'theorypractical', 'theory_pract', 'type_tp', 'batch_type', 'type']:
            picked = AcademicsModel._pick_column(cols, [key])
            if picked:
                return picked
        # Fallback: any column containing theory/practical/type
        for c in cols:
            cl = c.lower()
            if 'theory' in cl or 'practical' in cl or cl.endswith('type') or '_type' in cl:
                return c
        return None

    @staticmethod
    def _get_batch_type_fk_info():
        fk_rows = DB.fetch_all("""
            SELECT pc.name as parent_col, rt.name as ref_table, rc.name as ref_col
            FROM sys.foreign_key_columns fkc
            INNER JOIN sys.tables pt ON fkc.parent_object_id = pt.object_id
            INNER JOIN sys.columns pc ON fkc.parent_object_id = pc.object_id AND fkc.parent_column_id = pc.column_id
            INNER JOIN sys.tables rt ON fkc.referenced_object_id = rt.object_id
            INNER JOIN sys.columns rc ON fkc.referenced_object_id = rc.object_id AND fkc.referenced_column_id = rc.column_id
            WHERE pt.name = 'SMS_Batch_Mst'
        """)
        if not fk_rows:
            return None
        batch_cols = [c['COLUMN_NAME'] for c in AcademicsModel._get_table_columns_info('SMS_Batch_Mst')]
        type_col = AcademicsModel._pick_batch_type_column(batch_cols)
        if type_col:
            for r in fk_rows:
                if (r.get('parent_col') or '').lower() == type_col.lower():
                    return r
        skip_cols = {'fk_collegeid', 'fk_sessionid', 'fk_degreeid', 'fk_semesterid', 'fk_branchid'}
        candidates = []
        for r in fk_rows:
            parent_col = r['parent_col']
            if parent_col and parent_col.lower() in skip_cols:
                continue
            candidates.append(r)
        if not candidates:
            return None
        # Prefer fk column with theory/practical/type in its name or ref table
        for r in candidates:
            pc = r['parent_col'].lower()
            rt = r['ref_table'].lower()
            if 'theory' in pc or 'practical' in pc or 'type' in pc or 'theory' in rt or 'practical' in rt or 'type' in rt:
                return r
        return candidates[0]

    @staticmethod
    def get_batch_type_lookup():
        # Try FK-based lookup first
        fk_info = AcademicsModel._get_batch_type_fk_info()
        if fk_info:
            ref_table = fk_info['ref_table']
            cols = AcademicsModel._get_table_columns_info(ref_table)
            col_list = [c['COLUMN_NAME'] for c in cols]
            name_col = AcademicsModel._pick_column(col_list, ['typename', 'type', 'name', 'description', 'theory_practical'])
            if name_col:
                ref_table_q = AcademicsModel._quote_ident(ref_table)
                name_col_q = AcademicsModel._quote_ident(name_col)
                ref_col_q = AcademicsModel._quote_ident(fk_info['ref_col'])
                rows = DB.fetch_all(f"SELECT {ref_col_q} as id, {name_col_q} as name FROM {ref_table_q} ORDER BY {name_col_q}")
                if rows:
                    return rows
        # Fallback: distinct values from batch table
        batch_cols = [c['COLUMN_NAME'] for c in AcademicsModel._get_table_columns_info('SMS_Batch_Mst')]
        type_col = AcademicsModel._pick_batch_type_column(batch_cols)
        if not type_col:
            return []
        type_col_q = AcademicsModel._quote_ident(type_col)
        rows = DB.fetch_all(f"SELECT DISTINCT {type_col_q} as id FROM SMS_Batch_Mst WHERE {type_col_q} IS NOT NULL ORDER BY {type_col_q}")
        result = []
        for r in rows:
            val = r['id']
            norm = str(val).strip()
            label = norm
            if norm.upper() in ('T', 'TH', 'THEORY', '1'):
                label = 'Theory'
            elif norm.upper() in ('P', 'PR', 'PRACTICAL', '0'):
                label = 'Practical'
            result.append({'id': norm, 'name': label})
        return result

    @staticmethod
    def get_degree_crhr_courseplan_paginated(page=1, per_page=10):
        master_table = 'SMS_Degreewise_crhr_CoursePlan'
        if not AcademicsModel._table_exists(master_table):
            return [], 0
        cols = AcademicsModel._get_table_columns(master_table)
        pk_col = AcademicsModel._pick_pk(cols)
        deg_col = AcademicsModel._pick_degree_col(cols)
        if not pk_col or not deg_col:
            return [], 0

        offset = (page - 1) * per_page
        total = DB.fetch_scalar(f"SELECT COUNT(*) FROM {master_table}")
        query = f"""
            SELECT M.{pk_col} as id, M.{deg_col} as degree_id, D.degreename
            FROM {master_table} M
            INNER JOIN SMS_Degree_Mst D ON M.{deg_col} = D.pk_degreeid
            ORDER BY M.{pk_col} ASC
            OFFSET {offset} ROWS FETCH NEXT {per_page} ROWS ONLY
        """
        return DB.fetch_all(query), total

    @staticmethod
    def get_degree_crhr_courseplan_details(master_id):
        master_table = 'SMS_Degreewise_crhr_CoursePlan'
        detail_table = 'SMS_Degreewise_crhr_Trn_CP'
        if not AcademicsModel._table_exists(master_table) or not AcademicsModel._table_exists(detail_table):
            return None, []

        mcols = AcademicsModel._get_table_columns(master_table)
        pk_col = AcademicsModel._pick_pk(mcols)
        deg_col = AcademicsModel._pick_degree_col(mcols)
        if not pk_col:
            return None, []

        dcols = AcademicsModel._get_table_columns(detail_table)
        fk_col = AcademicsModel._pick_fk_col(dcols, pk_col)
        ct_col = AcademicsModel._pick_course_type_col(dcols)
        min_col = AcademicsModel._pick_min_col(dcols)
        max_col = AcademicsModel._pick_max_col(dcols)
        if not fk_col or not ct_col:
            return None, []

        master = DB.fetch_one(f"SELECT * FROM {master_table} WHERE {pk_col} = ?", [master_id])
        if master and deg_col:
            master['degree_id'] = master.get(deg_col)
        details = DB.fetch_all(f"""
            SELECT D.{ct_col} as course_type_id,
                   T.coursetype as course_type,
                   {min_col if min_col else 'NULL'} as min_crhr,
                   {max_col if max_col else 'NULL'} as max_crhr
            FROM {detail_table} D
            LEFT JOIN SMS_CourseType_Mst T ON D.{ct_col} = T.pk_coursetypeid
            WHERE D.{fk_col} = ?
            ORDER BY D.pk_crhr_Trn_CP ASC
        """, [master_id])
        return master, details

    @staticmethod
    def save_degree_crhr_courseplan(data):
        master_table = 'SMS_Degreewise_crhr_CoursePlan'
        detail_table = 'SMS_Degreewise_crhr_Trn_CP'
        if not AcademicsModel._table_exists(master_table) or not AcademicsModel._table_exists(detail_table):
            return False

        mcols = AcademicsModel._get_table_columns(master_table)
        pk_col = AcademicsModel._pick_pk(mcols)
        deg_col = AcademicsModel._pick_degree_col(mcols)
        if not pk_col or not deg_col:
            return False

        dcols = AcademicsModel._get_table_columns(detail_table)
        fk_col = AcademicsModel._pick_fk_col(dcols, pk_col)
        ct_col = AcademicsModel._pick_course_type_col(dcols)
        min_col = AcademicsModel._pick_min_col(dcols)
        max_col = AcademicsModel._pick_max_col(dcols)
        if not fk_col or not ct_col:
            return False

        conn = DB.get_connection()
        cursor = conn.cursor()
        try:
            degree_id = data.get('degree_id')
            pk_id = data.get('pk_id')
            if pk_id:
                cursor.execute(f"UPDATE {master_table} SET {deg_col}=? WHERE {pk_col}=?", [degree_id, pk_id])
                master_id = pk_id
                cursor.execute(f"DELETE FROM {detail_table} WHERE {fk_col}=?", [master_id])
            else:
                cursor.execute(f"INSERT INTO {master_table} ({deg_col}) OUTPUT INSERTED.{pk_col} VALUES (?)", [degree_id])
                master_id = cursor.fetchone()[0]

            course_types = data.getlist('course_type_id[]')
            min_vals = data.getlist('min_crhr[]')
            max_vals = data.getlist('max_crhr[]')

            for i in range(len(course_types)):
                ct = course_types[i]
                if ct and str(ct).strip():
                    vals = [master_id, ct]
                    cols = [fk_col, ct_col]
                    if min_col:
                        cols.append(min_col)
                        vals.append(min_vals[i] if i < len(min_vals) and str(min_vals[i]).strip() else None)
                    if max_col:
                        cols.append(max_col)
                        vals.append(max_vals[i] if i < len(max_vals) and str(max_vals[i]).strip() else None)
                    col_list = ", ".join(cols)
                    q_marks = ", ".join(["?"] * len(vals))
                    cursor.execute(f"INSERT INTO {detail_table} ({col_list}) VALUES ({q_marks})", vals)

            conn.commit()
            return True
        except Exception as e:
            conn.rollback()
            raise e
        finally:
            conn.close()

    @staticmethod
    def delete_degree_crhr_courseplan(master_id):
        master_table = 'SMS_Degreewise_crhr_CoursePlan'
        detail_table = 'SMS_Degreewise_crhr_Trn_CP'
        if not AcademicsModel._table_exists(master_table) or not AcademicsModel._table_exists(detail_table):
            return False

        mcols = AcademicsModel._get_table_columns(master_table)
        pk_col = AcademicsModel._pick_pk(mcols)
        if not pk_col:
            return False

        dcols = AcademicsModel._get_table_columns(detail_table)
        fk_col = AcademicsModel._pick_fk_col(dcols, pk_col)
        if not fk_col:
            return False

        conn = DB.get_connection()
        cursor = conn.cursor()
        try:
            cursor.execute(f"DELETE FROM {detail_table} WHERE {fk_col}=?", [master_id])
            cursor.execute(f"DELETE FROM {master_table} WHERE {pk_col}=?", [master_id])
            conn.commit()
            return True
        except:
            conn.rollback()
            return False
        finally:
            conn.close()

    @staticmethod
    def save_degree_crhr(data):
        from app.security import safe_int, safe_float
        deg_id = safe_int(data.get('degree_id'), 0)
        sem_id = safe_int(data.get('sem_id'), 0)
        mins = data.getlist('crhr_min[]') if hasattr(data, 'getlist') else []
        maxs = data.getlist('crhr_max[]') if hasattr(data, 'getlist') else []
        total_cr = int(round(safe_float(mins[0] if mins else data.get('total_crhr'), 0.0)))
        conn = DB.get_connection()
        cur = conn.cursor()
        try:
            pk_id = safe_int(data.get('pk_id'), 0)
            if pk_id:
                cur.execute("UPDATE SMS_Degreewise_crhr SET fk_degreeid=?, fk_semesterid=?, totalmincrhr=? WHERE pk_degreewise_crhr=?",
                            [deg_id, sem_id, total_cr, pk_id])
                cur.execute("DELETE FROM SMS_Degreewise_crhr_Trn WHERE fk_degreewise_crhr=?", [pk_id])
            else:
                cur.execute("INSERT INTO SMS_Degreewise_crhr (fk_degreeid, fk_semesterid, totalmincrhr) OUTPUT INSERTED.pk_degreewise_crhr VALUES (?, ?, ?)",
                            [deg_id, sem_id, total_cr])
                pk_id = cur.fetchone()[0]
            if mins or maxs:
                for i in range(max(len(mins), len(maxs))):
                    mn = int(round(safe_float(mins[i] if i < len(mins) else 0, 0.0)))
                    mx = int(round(safe_float(maxs[i] if i < len(maxs) else 0, 0.0)))
                    cur.execute("INSERT INTO SMS_Degreewise_crhr_Trn (fk_degreewise_crhr, fk_coursetypeid, crhrmin, crhrmax) VALUES (?, 1, ?, ?)",
                                [pk_id, mn, mx])
            conn.commit()
            return True
        except Exception:
            conn.rollback()
            return False
        finally:
            conn.close()

    @staticmethod
    def get_batches(page=1, per_page=10, college_id=None, session_id=None, degree_id=None):
        offset = (page - 1) * per_page
        where_parts = ["1=1"]
        params = []
        if college_id and str(college_id).isdigit():
            where_parts.append("B.fk_collegeid = ?")
            params.append(int(college_id))
        if session_id and str(session_id).isdigit():
            where_parts.append("B.fk_sessionid = ?")
            params.append(int(session_id))
        if degree_id and str(degree_id).isdigit():
            where_parts.append("B.fk_degreeid = ?")
            params.append(int(degree_id))
        where_sql = "WHERE " + " AND ".join(where_parts)
        total = DB.fetch_scalar(f"SELECT COUNT(*) FROM SMS_Batch_Mst B {where_sql}", params)
        batch_cols = [c['COLUMN_NAME'] for c in AcademicsModel._get_table_columns_info('SMS_Batch_Mst')]
        type_col = AcademicsModel._pick_batch_type_column(batch_cols) or 'theory_practical'
        type_col_q = AcademicsModel._quote_ident(type_col)
        fk_info = AcademicsModel._get_batch_type_fk_info()
        join_sql = ""
        label_select = f"""
            CASE 
                WHEN UPPER(LTRIM(RTRIM(CAST(B.{type_col_q} as varchar(10))))) IN ('T','TH','THEORY') THEN 'Theory'
                WHEN UPPER(LTRIM(RTRIM(CAST(B.{type_col_q} as varchar(10))))) IN ('P','PR','PRACTICAL') THEN 'Practical'
                WHEN TRY_CONVERT(int, B.{type_col_q}) = 1 THEN 'Theory'
                WHEN TRY_CONVERT(int, B.{type_col_q}) = 0 THEN 'Practical'
                ELSE LTRIM(RTRIM(CAST(B.{type_col_q} as varchar(10))))
            END as theory_practical_label
        """
        if fk_info:
            ref_table_q = AcademicsModel._quote_ident(fk_info['ref_table'])
            ref_col_q = AcademicsModel._quote_ident(fk_info['ref_col'])
            parent_col_q = AcademicsModel._quote_ident(fk_info['parent_col'])
            cols = AcademicsModel._get_table_columns_info(fk_info['ref_table'])
            col_list = [c['COLUMN_NAME'] for c in cols]
            name_col = AcademicsModel._pick_column(col_list, ['typename', 'type', 'name', 'description', 'theory_practical'])
            if name_col:
                name_col_q = AcademicsModel._quote_ident(name_col)
                join_sql = f"LEFT JOIN {ref_table_q} BT ON B.{parent_col_q} = BT.{ref_col_q}"
                label_select = f"BT.{name_col_q} as theory_practical_label"
                type_col_q = parent_col_q

        query = f"""
            SELECT B.*, C.collegename, S.sessionname, D.degreename, SEM.semester_roman, BR.Branchname as specialization,
                   {label_select},
                   LTRIM(RTRIM(CAST(B.{type_col_q} as varchar(10)))) as theory_practical_value
            FROM SMS_Batch_Mst B
            INNER JOIN SMS_College_Mst C ON B.fk_collegeid = C.pk_collegeid
            INNER JOIN SMS_AcademicSession_Mst S ON B.fk_sessionid = S.pk_sessionid
            INNER JOIN SMS_Degree_Mst D ON B.fk_degreeid = D.pk_degreeid
            INNER JOIN SMS_Semester_Mst SEM ON B.fk_semesterid = SEM.pk_semesterid
            LEFT JOIN SMS_BranchMst BR ON B.fk_branchid = BR.Pk_BranchId
            {join_sql}
            {where_sql}
            ORDER BY B.pk_batchid ASC
            OFFSET {offset} ROWS FETCH NEXT {per_page} ROWS ONLY
        """
        return DB.fetch_all(query, params), total

    @staticmethod
    def get_batches_filtered(filters):
        where_clause = "WHERE 1=1"
        params = []
        if filters.get('college_id') and str(filters['college_id']) != '0':
            where_clause += " AND B.fk_collegeid = ?"
            params.append(filters['college_id'])
        if filters.get('session_id') and str(filters['session_id']) != '0':
            where_clause += " AND B.fk_sessionid = ?"
            params.append(filters['session_id'])
        if filters.get('degree_id') and str(filters['degree_id']) != '0':
            where_clause += " AND B.fk_degreeid = ?"
            params.append(filters['degree_id'])
        if filters.get('semester_id') and str(filters['semester_id']) != '0':
            where_clause += " AND B.fk_semesterid = ?"
            params.append(filters['semester_id'])

        batch_cols = [c['COLUMN_NAME'] for c in AcademicsModel._get_table_columns_info('SMS_Batch_Mst')]
        type_col = AcademicsModel._pick_batch_type_column(batch_cols) or 'theory_practical'
        type_col_q = AcademicsModel._quote_ident(type_col)
        fk_info = AcademicsModel._get_batch_type_fk_info()
        join_sql = ""
        label_select = f"""
            CASE 
                WHEN UPPER(LTRIM(RTRIM(CAST(B.{type_col_q} as varchar(10))))) IN ('T','TH','THEORY') THEN 'Theory'
                WHEN UPPER(LTRIM(RTRIM(CAST(B.{type_col_q} as varchar(10))))) IN ('P','PR','PRACTICAL') THEN 'Practical'
                WHEN TRY_CONVERT(int, B.{type_col_q}) = 1 THEN 'Theory'
                WHEN TRY_CONVERT(int, B.{type_col_q}) = 0 THEN 'Practical'
                ELSE LTRIM(RTRIM(CAST(B.{type_col_q} as varchar(10))))
            END as theory_practical_label
        """
        if fk_info:
            ref_table_q = AcademicsModel._quote_ident(fk_info['ref_table'])
            ref_col_q = AcademicsModel._quote_ident(fk_info['ref_col'])
            parent_col_q = AcademicsModel._quote_ident(fk_info['parent_col'])
            cols = AcademicsModel._get_table_columns_info(fk_info['ref_table'])
            col_list = [c['COLUMN_NAME'] for c in cols]
            name_col = AcademicsModel._pick_column(col_list, ['typename', 'type', 'name', 'description', 'theory_practical'])
            if name_col:
                name_col_q = AcademicsModel._quote_ident(name_col)
                join_sql = f"LEFT JOIN {ref_table_q} BT ON B.{parent_col_q} = BT.{ref_col_q}"
                label_select = f"BT.{name_col_q} as theory_practical_label"
                type_col_q = parent_col_q

        query = f"""
            SELECT B.*, C.collegename, S.sessionname, D.degreename, SEM.semester_roman, BR.Branchname as specialization,
                   {label_select},
                   LTRIM(RTRIM(CAST(B.{type_col_q} as varchar(10)))) as theory_practical_value
            FROM SMS_Batch_Mst B
            INNER JOIN SMS_College_Mst C ON B.fk_collegeid = C.pk_collegeid
            INNER JOIN SMS_AcademicSession_Mst S ON B.fk_sessionid = S.pk_sessionid
            INNER JOIN SMS_Degree_Mst D ON B.fk_degreeid = D.pk_degreeid
            INNER JOIN SMS_Semester_Mst SEM ON B.fk_semesterid = SEM.pk_semesterid
            LEFT JOIN SMS_BranchMst BR ON B.fk_branchid = BR.Pk_BranchId
            {join_sql}
            {where_clause}
            ORDER BY S.sessionorder ASC, C.collegename, D.degreename, SEM.semesterorder
        """
        return DB.fetch_all(query, params)

    @staticmethod
    def save_batch(data):
        batch_cols = [c['COLUMN_NAME'] for c in AcademicsModel._get_table_columns_info('SMS_Batch_Mst')]
        college_col = AcademicsModel._pick_column(batch_cols, ['fk_collegeid', 'fk_college_id'])
        session_col = AcademicsModel._pick_column(batch_cols, ['fk_sessionid', 'fk_session_id'])
        degree_col = AcademicsModel._pick_column(batch_cols, ['fk_degreeid', 'fk_degree_id'])
        sem_col = AcademicsModel._pick_column(batch_cols, ['fk_semesterid', 'fk_semester_id'])
        branch_col = AcademicsModel._pick_column(batch_cols, ['fk_branchid', 'fk_branch_id'])
        count_col = AcademicsModel._pick_column(batch_cols, ['no_of_batch', 'no_of_batches', 'noofbatch', 'noofbatches'])

        type_col = AcademicsModel._pick_batch_type_column(batch_cols)
        fk_info = AcademicsModel._get_batch_type_fk_info()
        if fk_info:
            type_col = fk_info['parent_col']

        if not all([college_col, session_col, degree_col, sem_col, type_col, count_col]):
            return False

        def to_int_or_none(val):
            if val is None or str(val).strip() == '' or str(val) == '0':
                return None
            return val

        values = {
            college_col: data.get('college_id'),
            session_col: data.get('session_id'),
            degree_col: data.get('degree_id'),
            sem_col: data.get('sem_id'),
            type_col: data.get('type'),
            count_col: data.get('count', 1)
        }
        if branch_col:
            values[branch_col] = to_int_or_none(data.get('branch_id'))

        cols_q = [AcademicsModel._quote_ident(c) for c in values.keys()]
        vals = list(values.values())

        conn = DB.get_connection()
        cur = conn.cursor()
        try:
            batch_names = data.getlist('batch_name[]') if hasattr(data, 'getlist') else []
            if data.get('pk_id'):
                bid = int(data['pk_id'])
                set_clause = ", ".join([f"{c}=?" for c in cols_q])
                cur.execute(f"UPDATE SMS_Batch_Mst SET {set_clause} WHERE pk_batchid=?", vals + [bid])
                if batch_names:
                    cur.execute("DELETE FROM SMS_Batch_Dtl WHERE fk_batchid=?", [bid])
                    for bn in batch_names:
                        if (bn or '').strip():
                            cur.execute("INSERT INTO SMS_Batch_Dtl (fk_batchid, name_of_batch) VALUES (?, ?)", [bid, bn.strip()[:100]])
            else:
                col_list = ", ".join(cols_q)
                q_marks = ", ".join(["?"] * len(vals))
                cur.execute(f"INSERT INTO SMS_Batch_Mst ({col_list}) OUTPUT INSERTED.pk_batchid VALUES ({q_marks})", vals)
                bid = cur.fetchone()[0]
                for bn in batch_names:
                    if (bn or '').strip():
                        cur.execute("INSERT INTO SMS_Batch_Dtl (fk_batchid, name_of_batch) VALUES (?, ?)", [bid, bn.strip()[:100]])
            conn.commit()
            return True
        except Exception:
            conn.rollback()
            return False
        finally:
            conn.close()

    @staticmethod
    def get_batch_details(batch_id):
        return DB.fetch_all("SELECT pk_batchdtl, fk_batchid, name_of_batch FROM SMS_Batch_Dtl WHERE fk_batchid = ? ORDER BY pk_batchdtl ASC", [batch_id])

    @staticmethod
    def get_moderation_marks(page=1, per_page=10):
        offset = (page - 1) * per_page
        total = DB.fetch_scalar("SELECT COUNT(*) FROM SMS_Moderation_Mst") or 0
        query = f"""
            SELECT M.pk_moderationid AS id, M.fk_collegeid, M.fk_degreeid, M.fk_sessionid, M.fk_degreeyearid,
                   ISNULL(M.max_modmarks, 0) AS max_modmarks,
                   C.collegename, S.sessionname, D.degreename, Y.degreeyear_char
            FROM SMS_Moderation_Mst M
            LEFT JOIN SMS_College_Mst C ON M.fk_collegeid = C.pk_collegeid
            LEFT JOIN SMS_AcademicSession_Mst S ON M.fk_sessionid = S.pk_sessionid
            LEFT JOIN SMS_Degree_Mst D ON M.fk_degreeid = D.pk_degreeid
            LEFT JOIN SMS_DegreeYear_Mst Y ON M.fk_degreeyearid = Y.pk_degreeyearid
            ORDER BY M.pk_moderationid ASC
            OFFSET {offset} ROWS FETCH NEXT {per_page} ROWS ONLY
        """
        return DB.fetch_all(query), total

    @staticmethod
    def save_moderation_marks(data):
        cid = data.get('college_id')
        sid = data.get('session_id')
        did = data.get('degree_id')
        yid = data.get('year_id')
        if not all([cid, sid, did, yid]):
            return False
        if data.get('pk_id'):
            return DB.execute("""
                UPDATE SMS_Moderation_Mst SET fk_collegeid=?, fk_sessionid=?, fk_degreeid=?, fk_degreeyearid=?, max_modmarks=?
                WHERE pk_moderationid=?
            """, [cid, sid, did, yid, data.get('max_modmarks') or 0, data['pk_id']])
        else:
            return DB.execute("""
                INSERT INTO SMS_Moderation_Mst (fk_collegeid, fk_sessionid, fk_degreeid, fk_degreeyearid, max_modmarks)
                VALUES (?, ?, ?, ?, ?)
            """, [cid, sid, did, yid, data.get('max_modmarks') or 0])

    @staticmethod
    def delete_moderation_marks(id):
        DB.execute("DELETE FROM SMS_Moderation_Dtl WHERE fk_moderationid = ?", [id])
        return DB.execute("DELETE FROM SMS_Moderation_Mst WHERE pk_moderationid = ?", [id])

    @staticmethod
    def delete_batch(batch_id):
        DB.execute("DELETE FROM SMS_Batch_Dtl WHERE fk_batchid = ?", [batch_id])
        return DB.execute("DELETE FROM SMS_Batch_Mst WHERE pk_batchid = ?", [batch_id])

    @staticmethod
    def delete_degree_crhr(crhr_id):
        DB.execute("DELETE FROM SMS_Degreewise_crhr_Trn WHERE fk_degreewise_crhr = ?", [crhr_id])
        return DB.execute("DELETE FROM SMS_Degreewise_crhr WHERE pk_degreewise_crhr = ?", [crhr_id])

    @staticmethod
    def delete_degree_cycle(cycle_id):
        return DB.execute("DELETE FROM SMS_DegreeCycle_Mst WHERE pk_degreecycleid = ?", [cycle_id])

    @staticmethod
    def delete_faculty(id):
        return DB.execute("DELETE FROM SMS_Faculty_Mst WHERE pk_facultyid = ?", [id])

    @staticmethod
    def delete_college(id):
        DB.execute("DELETE FROM SMS_College_Dtl WHERE fk_collegeid = ?", [id])
        return DB.execute("DELETE FROM SMS_College_Mst WHERE pk_collegeid = ?", [id])

    @staticmethod
    def delete_degree(id):
        return DB.execute("DELETE FROM SMS_Degree_Mst WHERE pk_degreeid = ?", [id])

    @staticmethod
    def delete_degree_year(id):
        return DB.execute("DELETE FROM SMS_DegreeYear_Mst WHERE pk_degreeyearid = ?", [id])

    @staticmethod
    def delete_branch(id):
        return DB.execute("DELETE FROM SMS_BranchMst WHERE Pk_BranchId = ?", [id])

    @staticmethod
    def delete_degree_type(id):
        return DB.execute("DELETE FROM SMS_DegreeType_Mst WHERE pk_degreetypeid = ?", [id])

    @staticmethod
    def get_departments():
        return DB.fetch_all("SELECT pk_Deptid as id, Departmentname as name FROM SMS_Dept_Mst ORDER BY Departmentname")

    @staticmethod
    def get_hr_departments():
        """Returns all HR departments from Department_Mst (exact source for live Course/Subject Master fk_DeptEmpid)."""
        return DB.fetch_all("""
            SELECT LTRIM(RTRIM(pk_deptid)) AS id, LTRIM(RTRIM(description)) AS name
            FROM Department_Mst
            WHERE ISNULL(LTRIM(RTRIM(description)), '') <> ''
            ORDER BY description
        """)

    @staticmethod
    def get_degree_semesters_for_degree(degree_id):
        semesters = DB.fetch_all("""
            SELECT DISTINCT S.pk_semesterid as id, S.semester_roman as name, S.semesterorder
            FROM SMS_DegreeCycle_Mst C
            INNER JOIN SMS_Semester_Mst S ON C.fk_semesterid = S.pk_semesterid
            WHERE C.fk_degreeid = ?
            ORDER BY S.semesterorder
        """, [degree_id])
        if semesters:
            return semesters
        degree = DB.fetch_one("SELECT minsem, maxsem FROM SMS_Degree_Mst WHERE pk_degreeid = ?", [degree_id])
        if not degree:
            return []
        min_sem = degree.get('minsem') or 1
        max_sem = degree.get('maxsem') or 8
        if min_sem < 1:
            min_sem = 1
        if max_sem < min_sem:
            max_sem = min_sem
        return DB.fetch_all("""
            SELECT pk_semesterid as id, semester_roman as name, semesterorder
            FROM SMS_Semester_Mst
            WHERE semesterorder BETWEEN ? AND ?
            ORDER BY semesterorder
        """, [min_sem, max_sem])

    @staticmethod
    def get_semesters_for_degree_year(degree_id, year_id):
        if not degree_id or not year_id:
            return []
        rows = DB.fetch_all("""
            SELECT DISTINCT fk_semesterid
            FROM SMS_DegreeCycle_Mst
            WHERE fk_degreeid = ? AND fk_degreeyearid = ?
            ORDER BY fk_semesterid
        """, [degree_id, year_id])
        return [r['fk_semesterid'] for r in rows]

    @staticmethod
    def get_courses_for_degree_semester(degree_id, semester_id, course_type=None, sms_dept_ids=None, code_prefixes=None, is_hod_view=False, hod_hr_dept_ids=None, is_ug=None):
        """
        Live-verified Course Offer (By HOD) relational query:
          - Joins SMS_Course_Mst -> SMS_Course_Mst_Dtl on fk_courseid
          - Strictly scoped to selected degree (D.fk_degreeid = degree_id) & active syllabus rows (D.isactive = 1, C.isobsolete = 0)
          - Department scoping via SMS_Course_Mst.fk_DeptEmpid IN (hod_hr_dept_ids) [exact live mapping!]
          - UG degrees (isug='B') additionally filter by D.fk_semesterid = semester_id;
            PG/PhD HOD offerings show all active department courses mapped to that degree (matches live 22/22 cases 100%).
        """
        if not degree_id:
            return []
        if is_ug is None:
            deg_row = DB.fetch_one("""
                SELECT DT.isug FROM SMS_Degree_Mst D
                LEFT JOIN SMS_DegreeType_Mst DT ON D.fk_degreetypeid = DT.pk_degreetypeid
                WHERE D.pk_degreeid = ?
            """, [degree_id])
            is_ug = bool(deg_row and (deg_row.get('isug') == 'B'))

        sql = """
            SELECT DISTINCT C.pk_courseid, C.coursecode, C.coursename,
                   C.crhr_theory, C.crhr_practical
            FROM SMS_Course_Mst C
            INNER JOIN SMS_Course_Mst_Dtl D ON C.pk_courseid = D.fk_courseid
            WHERE D.fk_degreeid = ?
              AND ISNULL(D.isactive, 1) = 1
              AND ISNULL(C.isobsolete, 0) = 0
        """
        params = [degree_id]

        if is_hod_view and hod_hr_dept_ids:
            ph = ",".join(["?"] * len(hod_hr_dept_ids))
            sql += f" AND C.fk_DeptEmpid IN ({ph})"
            params.extend(list(hod_hr_dept_ids))
        elif is_hod_view and sms_dept_ids:
            ph = ",".join(["?"] * len(sms_dept_ids))
            sql += f" AND (C.fk_Deptid IN ({ph}) OR D.fk_branchid IN ({ph}))"
            params.extend(list(sms_dept_ids))
            params.extend(list(sms_dept_ids))

        if (is_ug or not is_hod_view) and semester_id:
            sql += " AND D.fk_semesterid = ?"
            params.append(semester_id)

        if course_type == 'T':
            sql += " AND ISNULL(C.crhr_theory, 0) > 0"
        elif course_type == 'P':
            sql += " AND ISNULL(C.crhr_practical, 0) > 0"

        sql += " ORDER BY C.coursecode ASC, C.coursename ASC"
        return DB.fetch_all(sql, params)

    @staticmethod
    def get_courses_for_degree_semesters(degree_id, semester_ids, course_type=None, sms_dept_ids=None, code_prefixes=None, is_hod_view=False, hod_hr_dept_ids=None, is_ug=None):
        if not degree_id:
            return []
        if is_ug is None:
            deg_row = DB.fetch_one("""
                SELECT DT.isug FROM SMS_Degree_Mst D
                LEFT JOIN SMS_DegreeType_Mst DT ON D.fk_degreetypeid = DT.pk_degreetypeid
                WHERE D.pk_degreeid = ?
            """, [degree_id])
            is_ug = bool(deg_row and (deg_row.get('isug') == 'B'))

        sql = """
            SELECT DISTINCT C.pk_courseid, C.coursecode, C.coursename,
                   C.crhr_theory, C.crhr_practical
            FROM SMS_Course_Mst C
            INNER JOIN SMS_Course_Mst_Dtl D ON C.pk_courseid = D.fk_courseid
            WHERE D.fk_degreeid = ?
              AND ISNULL(D.isactive, 1) = 1
              AND ISNULL(C.isobsolete, 0) = 0
        """
        params = [degree_id]

        if is_hod_view and hod_hr_dept_ids:
            ph = ",".join(["?"] * len(hod_hr_dept_ids))
            sql += f" AND C.fk_DeptEmpid IN ({ph})"
            params.extend(list(hod_hr_dept_ids))
        elif is_hod_view and sms_dept_ids:
            ph = ",".join(["?"] * len(sms_dept_ids))
            sql += f" AND (C.fk_Deptid IN ({ph}) OR D.fk_branchid IN ({ph}))"
            params.extend(list(sms_dept_ids))
            params.extend(list(sms_dept_ids))

        if (is_ug or not is_hod_view) and semester_ids:
            ph_s = ",".join(["?"] * len(semester_ids))
            sql += f" AND D.fk_semesterid IN ({ph_s})"
            params.extend(list(semester_ids))

        if course_type == 'T':
            sql += " AND ISNULL(C.crhr_theory, 0) > 0"
        elif course_type == 'P':
            sql += " AND ISNULL(C.crhr_practical, 0) > 0"

        sql += " ORDER BY C.coursecode ASC, C.coursename ASC"
        return DB.fetch_all(sql, params)

    @staticmethod
    def get_course_offer_master(filters, emp_id=None, hod_hr_dept_ids=None):
        base_where = """
            M.fk_collegeid = ? AND M.fk_dgacasessionid = ? AND M.degreeid = ?
            AND M.fk_semesterid = ? AND M.fk_exconfigid = ?
            AND ISNULL(M.fk_specializationid, 0) = ?
            AND M.Yearid = ?
        """
        base_params = [
            filters.get('college_id'),
            filters.get('session_id'),
            filters.get('degree_id'),
            filters.get('semester_id'),
            filters.get('exconfig_id'),
            filters.get('branch_id') or 0,
            filters.get('year_id')
        ]
        # Priority 1: Exact HOD employee's offer row
        if emp_id:
            row = DB.fetch_one(f"""
                SELECT TOP 1 M.Pk_courseallocid
                FROM SMS_CourseAllocationSemesterwiseByHOD M
                WHERE {base_where} AND M.fk_Empid = ?
                ORDER BY M.Pk_courseallocid DESC
            """, base_params + [emp_id])
            if row:
                return row
        # Priority 2: Same HR department HOD's offer row (handles HOD rotation e.g. ES-379 -> ES-271)
        if hod_hr_dept_ids:
            ph = ",".join(["?"] * len(hod_hr_dept_ids))
            row = DB.fetch_one(f"""
                SELECT TOP 1 M.Pk_courseallocid
                FROM SMS_CourseAllocationSemesterwiseByHOD M
                INNER JOIN SAL_Employee_Mst E ON M.fk_Empid = E.pk_empid
                WHERE {base_where} AND E.fk_deptid IN ({ph})
                ORDER BY M.Pk_courseallocid DESC
            """, base_params + list(hod_hr_dept_ids))
            return row
        # Unscoped fallback only for non-employee admin accounts
        return DB.fetch_one(f"""
            SELECT TOP 1 M.Pk_courseallocid
            FROM SMS_CourseAllocationSemesterwiseByHOD M
            WHERE {base_where}
            ORDER BY M.Pk_courseallocid DESC
        """, base_params)

    @staticmethod
    def get_course_offer_selected_course_ids(master_id):
        rows = DB.fetch_all("""
            SELECT fk_courseid
            FROM SMS_CourseAllocationSemesterwiseByHOD_Dtl
            WHERE fk_courseallocid = ?
              AND ISNULL(courseActive, 0) = 1
        """, [master_id])
        return [r['fk_courseid'] for r in rows]

    @staticmethod
    def get_courses_offered_by_hod(filters, course_type=None, sms_dept_ids=None, code_prefixes=None, hod_hr_dept_ids=None):
        # Show only active courses mapped to this degree that belong to the HOD's HR department(s)
        return AcademicsModel.get_courses_for_degree_semester(
            filters.get('degree_id'),
            filters.get('semester_id'),
            course_type,
            sms_dept_ids,
            code_prefixes,
            is_hod_view=bool(hod_hr_dept_ids or sms_dept_ids),
            hod_hr_dept_ids=hod_hr_dept_ids,
        )

    @staticmethod
    def get_hod_department_context(emp_id):
        if not emp_id:
            return {'hr_departments': [], 'sms_dept_ids': [], 'branch_ids': [], 'branches': [], 'code_prefixes': []}
        from app.cache import data_cache, cached_call
        return cached_call(
            data_cache, ('hod_dept_ctx', str(emp_id).strip()), 180.0,
            lambda: AcademicsModel._get_hod_department_context_uncached(emp_id),
        )

    @staticmethod
    def _get_hod_department_context_uncached(emp_id):
        dept_rows = DB.fetch_all("SELECT pk_deptid, description FROM Department_Mst WHERE Hod_Id = ?", [emp_id])
        if not dept_rows:
            emp_row = DB.fetch_one("SELECT fk_deptid FROM SAL_Employee_Mst WHERE pk_empid = ?", [emp_id])
            if emp_row and emp_row.get('fk_deptid'):
                extra = DB.fetch_one("SELECT pk_deptid, description FROM Department_Mst WHERE pk_deptid = ?", [emp_row['fk_deptid']])
                if extra:
                    dept_rows.append(extra)
        seen = set()
        hr_depts = []
        for d in dept_rows:
            key = str(d['pk_deptid']).strip()
            if key in seen:
                continue
            seen.add(key)
            hr_depts.append({'id': d['pk_deptid'], 'name': d['description']})
        
        # Get SMS Dept IDs by matching names
        sms_dept_ids = []
        if hr_depts:
            for d in hr_depts:
                clean_name = d['name'].replace('Department of', '').replace('Department Of', '').strip()
                # Split by 'and' or '&' to handle combined departments
                parts = [p.strip() for p in clean_name.replace(' and ', '|').replace('&', '|').split('|')]
                for p in parts:
                    if len(p) < 3: continue
                    res = DB.fetch_all("SELECT pk_Deptid FROM SMS_Dept_Mst WHERE Departmentname LIKE ?", [f"%{p}%"])
                    for r in res:
                        sms_dept_ids.append(r['pk_Deptid'])

        branches = []
        if hr_depts:
            placeholders = ",".join(["?"] * len(hr_depts))
            hr_dept_ids = [d['id'] for d in hr_depts]
            branches = DB.fetch_all(
                f"SELECT Pk_BranchId as id, Branchname as name, alias, fk_deptidDdo FROM SMS_BranchMst WHERE fk_deptidDdo IN ({placeholders}) AND ISNULL(Isactive, 1) = 1 ORDER BY Branchname",
                hr_dept_ids
            )
        
        sms_dept_ids = list(set(sms_dept_ids))
        # Fallback to branch_ids if no SMS dept IDs found (often they are same)
        if not sms_dept_ids and branches:
            sms_dept_ids = [b['id'] for b in branches]

        code_prefixes = []
        for b in branches:
            alias = (b.get('alias') or b.get('name') or '')
            alias = "".join([c for c in alias.upper() if c.isalpha()])
            if not alias:
                continue
            code_prefixes.append(alias)
            if alias.endswith('S') and len(alias) > 4:
                code_prefixes.append(alias[:-1])
            if len(alias) > 4:
                code_prefixes.append(alias[:4])
        
        return {
            'hr_departments': hr_depts,
            'sms_dept_ids': sms_dept_ids,
            'branch_ids': [b['id'] for b in branches],
            'branches': branches,
            'code_prefixes': list(dict.fromkeys(code_prefixes))
        }

    @staticmethod
    def get_user_specialization_scope(user_id=None, emp_id=None, force_hod_scope=False):
        """
        Return a set of allowed SMS_BranchMst.Pk_BranchId ints when the logged-in user
        is a Department HOD whose specialization dropdowns should be restricted to their
        department's mapped specializations (SMS_BranchMst.fk_deptidDdo -> Department_Mst.pk_deptid).
        Returns None when unscoped (Portal Admin, Dean, Dean PGS, Registrar, COE, DSW, Director, or non-HOD).
        """
        from flask import has_request_context, session as flask_session, g
        from app.security import is_portal_admin

        if user_id is None or emp_id is None:
            if not has_request_context():
                return None
            if user_id is None:
                user_id = flask_session.get('user_id')
            if emp_id is None:
                emp_id = flask_session.get('emp_id')

        emp_id = (str(emp_id or '')).strip()
        if not emp_id or is_portal_admin(user_id):
            return None

        cache_key = f"_hod_spec_scope_{user_id}_{emp_id}_{int(bool(force_hod_scope))}"
        if has_request_context() and hasattr(g, cache_key):
            return getattr(g, cache_key)

        def _store(val):
            if has_request_context():
                setattr(g, cache_key, val)
            return val

        hod_depts = DB.fetch_all(
            "SELECT pk_deptid, LTRIM(RTRIM(ISNULL(description, ''))) AS description FROM Department_Mst WHERE Hod_Id = ?",
            [emp_id]
        )
        if not hod_depts:
            return _store(None)

        if not force_hod_scope:
            # College Deans, Dean PGS, Registrar, COE, DSW, Director of Research, Vice-Chancellor stay unscoped
            is_col_dean = DB.fetch_scalar("SELECT COUNT(*) FROM SMS_College_Mst WHERE fk_deanid = ?", [emp_id])
            if is_col_dean:
                return _store(None)

            exec_dept_kw = (
                'dean office', 'dean, post graduate', 'associate dean', 'registrar',
                'controller of exam', 'vice chancellor', 'director students welfare',
                'directorate of research', 'college of '
            )
            for d in hod_depts:
                dn = (d.get('description') or '').lower()
                if any(k in dn for k in exec_dept_kw):
                    return _store(None)

            desg_row = DB.fetch_one("""
                SELECT LTRIM(RTRIM(ISNULL(DES.designation, ''))) AS desg
                FROM SAL_Employee_Mst E
                LEFT JOIN SAL_Designation_Mst DES ON E.fk_desgid = DES.pk_desgid
                WHERE E.pk_empid = ?
            """, [emp_id])
            desg = (desg_row.get('desg') if desg_row else '').lower()
            if any(k in desg for k in ('dean', 'registrar', 'controller', 'vice chancellor', 'director of research', 'director students welfare')):
                return _store(None)

            # Also check if the user holds university/college-wide approval rights (e.g. Dean PGS / College Dean / Registrar)
            if user_id and has_request_context():
                loc_id = flask_session.get('selected_loc')
                if loc_id:
                    from app.models.nav import NavModel
                    rights = NavModel.get_user_page_rights(user_id, loc_id) or []
                    wide_caps = {
                        'dean pgs approval', 'dean pgs approval (advisory committee)',
                        'college dean approval', 'course allocation approval for ug/pg[by registrar]',
                        'course allocation approval for ug/pg[by college dean]',
                        'course allocation approval for pg [by deanpgs]',
                    }
                    for r in rights:
                        if r.get('AllowView') and (r.get('PageName') or '').strip().lower() in wide_caps:
                            return _store(None)

        hod_dept_ids = [d['pk_deptid'] for d in hod_depts]
        ph = ",".join(["?"] * len(hod_dept_ids))
        br_rows = DB.fetch_all(
            f"SELECT Pk_BranchId FROM SMS_BranchMst WHERE fk_deptidDdo IN ({ph}) AND ISNULL(Isactive, 1) = 1",
            hod_dept_ids
        )
        if not br_rows:
            return _store(None)
        return _store({int(r['Pk_BranchId']) for r in br_rows if r.get('Pk_BranchId') is not None})

    @staticmethod
    def filter_branches_for_current_user(branches, force_hod_scope=False):
        """Filter a list of branch dicts ({id/Pk_BranchId, name}) to the current HOD's mapped specializations."""
        allowed_ids = AcademicsModel.get_user_specialization_scope(force_hod_scope=force_hod_scope)
        if allowed_ids is None:
            return branches
        out = []
        for b in (branches or []):
            bid = b.get('id') if b.get('id') is not None else b.get('Pk_BranchId')
            try:
                if bid is not None and int(bid) in allowed_ids:
                    out.append(b)
            except (TypeError, ValueError):
                continue
        return out

    @staticmethod
    def get_hod_departments(emp_id):
        ctx = AcademicsModel.get_hod_department_context(emp_id)
        return ctx.get('hr_departments', [])


    @staticmethod
    def get_teaching_employees(dept_ids=None, term=None, include_left=False, loc_id=None):
        cols = DB.fetch_all("SELECT COLUMN_NAME FROM INFORMATION_SCHEMA.COLUMNS WHERE TABLE_NAME='SAL_Designation_Mst'")
        col_set = {c['COLUMN_NAME'].lower() for c in cols}
        join_desg = "LEFT JOIN SAL_Designation_Mst DESG ON E.fk_desgid = DESG.pk_desgid"
        where = ["1=1"] if include_left else ["E.employeeleftstatus = 'N'"]
        params = []
        if 'isteaching' in col_set:
            where.append("ISNULL(DESG.isteaching, 0) = 1")
        if dept_ids:
            placeholders = ",".join(["?"] * len(dept_ids))
            where.append(f"E.fk_deptid IN ({placeholders})")
            params.extend(dept_ids)
        elif loc_id:
            where.append("E.fk_locid = ?")
            params.append(loc_id)
        if term:
            where.append("(E.empname LIKE ? OR E.empcode LIKE ?)")
            params.extend([f"%{term}%", f"%{term}%"])
        sql = f"""
            SELECT E.pk_empid as id, E.empname + ' || ' + E.empcode as name
            FROM SAL_Employee_Mst E
            {join_desg}
            WHERE {" AND ".join(where)}
            ORDER BY E.empname
        """
        return DB.fetch_all(sql, params)

    @staticmethod
    def save_course_offer_by_hod(filters, course_ids, user_id, emp_id, hod_hr_dept_ids=None, all_course_ids=None):
        conn = DB.get_connection()
        cursor = conn.cursor()
        try:
            cycle = DB.fetch_one("""
                SELECT pk_degreecycleid
                FROM SMS_DegreeCycle_Mst
                WHERE fk_degreeid = ? AND fk_semesterid = ?
            """, [filters.get('degree_id'), filters.get('semester_id')])
            cycle_id = cycle['pk_degreecycleid'] if cycle else None
            branch_id = filters.get('branch_id') or 0
            existing = AcademicsModel.get_course_offer_master(filters, emp_id=emp_id, hod_hr_dept_ids=hod_hr_dept_ids)
            if existing:
                course_alloc_id = existing['Pk_courseallocid']
                cursor.execute("""
                    UPDATE SMS_CourseAllocationSemesterwiseByHOD
                    SET fk_degreecycleid=?, fk_dgacasessionid=?, fk_exconfigid=?,
                        LastUpdated=GETDATE(), Lastupdatedby=?, Yearid=?,
                        degreeid=?, fk_semesterid=?, semesterid=?,
                        fk_collegeid=?, fk_specializationid=?, fk_Empid=?
                    WHERE Pk_courseallocid=?
                """, [
                    cycle_id, filters.get('session_id'), filters.get('exconfig_id'),
                    str(user_id), filters.get('year_id'),
                    filters.get('degree_id'), filters.get('semester_id'), filters.get('semester_id'),
                    filters.get('college_id'), branch_id, emp_id, course_alloc_id
                ])
            else:
                cursor.execute("""
                    INSERT INTO SMS_CourseAllocationSemesterwiseByHOD
                    (fk_degreecycleid, fk_dgacasessionid, AllocDate, fk_exconfigid, LastUpdated, Lastupdatedby,
                     Yearid, degreeid, fk_semesterid, semesterid, created_by, fk_collegeid, fk_specializationid, fk_Empid)
                    OUTPUT INSERTED.Pk_courseallocid
                    VALUES (?, ?, GETDATE(), ?, GETDATE(), ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """, [
                    cycle_id, filters.get('session_id'), filters.get('exconfig_id'), str(user_id),
                    filters.get('year_id'), filters.get('degree_id'), filters.get('semester_id'),
                    filters.get('semester_id'), str(user_id), filters.get('college_id'), branch_id, emp_id
                ])
                course_alloc_id = cursor.fetchone()[0]

            cursor.execute("DELETE FROM SMS_CourseAllocationSemesterwiseByHOD_Dtl WHERE fk_courseallocid = ?", [course_alloc_id])
            selected_set = set(str(cid) for cid in (course_ids or []))
            save_list = list(dict.fromkeys([str(c) for c in (all_course_ids or course_ids or [])]))
            # Ensure any checked course not in all_course_ids is still saved
            for sc in selected_set:
                if sc not in save_list:
                    save_list.append(sc)
            for cid in save_list:
                is_act = 1 if cid in selected_set else 0
                cursor.execute("""
                    INSERT INTO SMS_CourseAllocationSemesterwiseByHOD_Dtl
                    (fk_courseallocid, fk_courseid, semesterid, branchid, courseActive, lastupdated, Lastupdatedby)
                    VALUES (?, ?, ?, ?, ?, GETDATE(), ?)
                """, [course_alloc_id, int(cid), filters.get('semester_id'), branch_id, is_act, str(user_id)])
            conn.commit()
            return True
        except Exception as e:
            conn.rollback()
            raise e
        finally:
            conn.close()

    @staticmethod
    def get_courses_assigned_to_hod_offering(filters, emp_id=None, hod_hr_dept_ids=None):
        # Fetches courses actively offered (courseActive=1) by HOD for this College, Session, Degree, Semester, Exam Config
        sql = """
            SELECT DISTINCT C.pk_courseid, C.coursecode, C.coursename,
                   C.crhr_theory, C.crhr_practical
            FROM SMS_CourseAllocationSemesterwiseByHOD_Dtl DTL
            INNER JOIN SMS_CourseAllocationSemesterwiseByHOD MST ON DTL.fk_courseallocid = MST.Pk_courseallocid
            INNER JOIN SMS_Course_Mst C ON DTL.fk_courseid = C.pk_courseid
            LEFT JOIN SAL_Employee_Mst E ON MST.fk_Empid = E.pk_empid
            WHERE MST.fk_dgacasessionid = ?
              AND MST.degreeid = ?
              AND MST.fk_semesterid = ?
              AND MST.fk_exconfigid = ?
              AND ISNULL(DTL.courseActive, 0) = 1
        """
        params = [filters['session_id'], filters['degree_id'], filters['semester_id'], filters['exconfig_id']]
        if filters.get('college_id'):
            sql += " AND MST.fk_collegeid = ?"
            params.append(filters['college_id'])
        if hod_hr_dept_ids:
            ph = ",".join(["?"] * len(hod_hr_dept_ids))
            sql += f" AND (E.fk_deptid IN ({ph}) OR C.fk_DeptEmpid IN ({ph}))"
            params.extend(list(hod_hr_dept_ids) + list(hod_hr_dept_ids))
        elif emp_id:
            sql += " AND MST.fk_Empid = ?"
            params.append(emp_id)

        type_tp = filters.get('coursetype')
        if type_tp == 'T':
            sql += " AND ISNULL(C.crhr_theory, 0) > 0"
        elif type_tp == 'P':
            sql += " AND ISNULL(C.crhr_practical, 0) > 0"

        sql += " ORDER BY C.coursecode ASC"
        return DB.fetch_all(sql, params)

    @staticmethod
    def get_teacher_course_assignment_master(filters):
        batch_id = filters.get('batch_id') or 0
        params = [
            filters.get('session_id'),
            filters.get('college_id'),
            filters.get('degree_id'),
            filters.get('semester_id'),
            filters.get('exconfig_id'),
            filters.get('employee_id'),
            batch_id,
            filters.get('branch_id') or 0,
            (filters.get('coursetype') or '').strip()
        ]
        row = DB.fetch_one("""
            SELECT TOP 1 pk_tcourseallocid
            FROM SMS_TCourseAlloc_Mst
            WHERE fk_sessionid=? AND fk_collegeid=? AND fk_degreeid=? AND fk_semesterid=?
              AND fk_exconfigid=? AND fk_employeeid=? AND ISNULL(fk_batchdtlid, 0)=?
              AND ISNULL(fk_branchid, 0)=? AND RTRIM(ISNULL(coursetype, ''))=?
            ORDER BY pk_tcourseallocid DESC
        """, params)
        if row or not batch_id:
            return row
        # Fallback: match by normalized batch name (e.g. 'ALL') in case an older session's batch_id was passed
        bname = DB.fetch_scalar("SELECT UPPER(LTRIM(RTRIM(name_of_batch))) FROM SMS_Batch_Dtl WHERE pk_batchdtl = ?", [batch_id])
        if bname:
            return DB.fetch_one("""
                SELECT TOP 1 M.pk_tcourseallocid
                FROM SMS_TCourseAlloc_Mst M
                LEFT JOIN SMS_Batch_Dtl BD ON BD.pk_batchdtl = M.fk_batchdtlid
                WHERE M.fk_sessionid=? AND M.fk_collegeid=? AND M.fk_degreeid=? AND M.fk_semesterid=?
                  AND M.fk_exconfigid=? AND M.fk_employeeid=?
                  AND ISNULL(M.fk_branchid, 0)=? AND RTRIM(ISNULL(M.coursetype, ''))=?
                  AND (UPPER(LTRIM(RTRIM(ISNULL(BD.name_of_batch, '')))) = ? OR (? LIKE 'ALL%' AND UPPER(LTRIM(RTRIM(ISNULL(BD.name_of_batch, '')))) LIKE 'ALL%'))
                ORDER BY M.pk_tcourseallocid DESC
            """, [
                filters.get('session_id'),
                filters.get('college_id'),
                filters.get('degree_id'),
                filters.get('semester_id'),
                filters.get('exconfig_id'),
                filters.get('employee_id'),
                filters.get('branch_id') or 0,
                (filters.get('coursetype') or '').strip(),
                bname,
                bname,
            ])
        return None

    @staticmethod
    def get_teacher_course_assignment_details(master_id):
        rows = DB.fetch_all("""
            SELECT fk_courseid, IsMainTeacher
            FROM SMS_TCourseAlloc_Dtl
            WHERE fk_tcourseallocid = ?
        """, [master_id])
        assigned = set()
        main_teacher = set()
        for r in rows:
            assigned.add(r['fk_courseid'])
            if r.get('IsMainTeacher'):
                main_teacher.add(r['fk_courseid'])
        return assigned, main_teacher

    @staticmethod
    def save_teacher_course_assignment(filters, course_ids, main_course_ids, user_id):
        conn = DB.get_connection()
        cursor = conn.cursor()
        try:
            existing = AcademicsModel.get_teacher_course_assignment_master(filters)
            if existing:
                master_id = existing['pk_tcourseallocid']
                cursor.execute("""
                    UPDATE SMS_TCourseAlloc_Mst
                    SET fk_sessionid=?, fk_collegeid=?, fk_employeeid=?, fk_degreeid=?,
                        fk_semesterid=?, fk_exconfigid=?, fk_branchid=?, coursetype=?, fk_batchdtlid=?
                    WHERE pk_tcourseallocid=?
                """, [
                    filters.get('session_id'), filters.get('college_id'), filters.get('employee_id'),
                    filters.get('degree_id'), filters.get('semester_id'), filters.get('exconfig_id'),
                    filters.get('branch_id') or None, filters.get('coursetype'), filters.get('batch_id') or None,
                    master_id
                ])
            else:
                cursor.execute("""
                    INSERT INTO SMS_TCourseAlloc_Mst
                    (fk_sessionid, fk_collegeid, fk_employeeid, fk_degreeid, fk_semesterid, fk_exconfigid,
                     fk_branchid, coursetype, fk_batchdtlid, trialorder)
                    OUTPUT INSERTED.pk_tcourseallocid
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, 0)
                """, [
                    filters.get('session_id'), filters.get('college_id'), filters.get('employee_id'),
                    filters.get('degree_id'), filters.get('semester_id'), filters.get('exconfig_id'),
                    filters.get('branch_id') or None, filters.get('coursetype'), filters.get('batch_id') or None
                ])
                master_id = cursor.fetchone()[0]

            cursor.execute("DELETE FROM SMS_TCourseAlloc_Dtl WHERE fk_tcourseallocid = ?", [master_id])
            main_set = {str(cid) for cid in main_course_ids}
            for cid in course_ids:
                is_main = 1 if str(cid) in main_set else 0
                cursor.execute("""
                    INSERT INTO SMS_TCourseAlloc_Dtl (fk_tcourseallocid, fk_courseid, IsMainTeacher, Isactive)
                    VALUES (?, ?, ?, ?)
                """, [master_id, cid, is_main, 1])
            conn.commit()
            return True
        except Exception as e:
            conn.rollback()
            raise e
        finally:
            conn.close()

    @staticmethod
    def delete_teacher_course_assignment_courses(filters, course_ids):
        conn = DB.get_connection()
        cursor = conn.cursor()
        try:
            master = AcademicsModel.get_teacher_course_assignment_master(filters)
            if not master:
                return False
            master_id = master['pk_tcourseallocid']
            if not course_ids:
                cursor.execute("DELETE FROM SMS_TCourseAlloc_Dtl WHERE fk_tcourseallocid = ?", [master_id])
                cursor.execute("DELETE FROM SMS_TCourseAlloc_Mst WHERE pk_tcourseallocid = ?", [master_id])
                conn.commit()
                return True
            placeholders = ",".join(["?"] * len(course_ids))
            cursor.execute(
                f"DELETE FROM SMS_TCourseAlloc_Dtl WHERE fk_tcourseallocid = ? AND fk_courseid IN ({placeholders})",
                [master_id] + course_ids
            )
            remaining = DB.fetch_scalar("SELECT COUNT(*) FROM SMS_TCourseAlloc_Dtl WHERE fk_tcourseallocid = ?", [master_id])
            if remaining == 0:
                cursor.execute("DELETE FROM SMS_TCourseAlloc_Mst WHERE pk_tcourseallocid = ?", [master_id])
            conn.commit()
            return True
        except Exception as e:
            conn.rollback()
            raise e
        finally:
            conn.close()

class AdvisoryModel:

    @staticmethod
    def get_academic_context_lookups(user_id, loc_id, level, req_args):
        context = {
            'college_id': req_args.get('college_id'),
            'session_id': req_args.get('session_id'),
            'degree_id': req_args.get('degree_id'),
            'branch_id': req_args.get('branch_id', req_args.get('filter_branch_id')),
            'user_dept': None,
            'colleges': [],
            'sessions': [],
            'degrees': [],
            'branches': [],
            'all_branches': []
        }

        # 1. Fetch Session (Default to current if not provided)
        if not context['session_id']:
            context['session_id'] = str(InfrastructureModel.get_current_session_id())
        context['sessions'] = InfrastructureModel.get_sessions()

        # 2. Fetch User Dept for strict filtering (Teachers and HODs)
        hod_dept_ids = []
        if user_id and level in ['TEACHER', 'HOD']:
            user_info = DB.fetch_one('''
                SELECT U.fk_empId, E.fk_deptid
                FROM UM_Users_Mst U
                JOIN SAL_Employee_Mst E ON U.fk_empId = E.pk_empid
                WHERE U.pk_userId = ?''', [str(user_id)])
            if user_info:
                emp_id = user_info.get('fk_empId')
                if emp_id:
                    hod_rows = DB.fetch_all("SELECT pk_deptid FROM Department_Mst WHERE Hod_Id = ?", [emp_id])
                    hod_dept_ids = [r['pk_deptid'] for r in hod_rows if r.get('pk_deptid')]
                if not hod_dept_ids and user_info.get('fk_deptid'):
                    hod_dept_ids = [user_info.get('fk_deptid')]
                if hod_dept_ids:
                    context['user_dept'] = hod_dept_ids[0]

        # 3. Fetch Allowed Colleges Based on Access Level
        if hod_dept_ids and level in ['TEACHER', 'HOD']:
            ph_d = ",".join(["?"] * len(hod_dept_ids))
            context['colleges'] = DB.fetch_all(f'''
                SELECT DISTINCT C.pk_collegeid as id, C.collegename as name
                FROM SMS_BranchMst B
                JOIN SMS_CollegeDegreeBranchMap_dtl D ON B.Pk_BranchId = D.fk_BranchId
                JOIN SMS_CollegeDegreeBranchMap_Mst M ON D.fk_Coldgbrmapid = M.PK_Coldgbrid
                JOIN SMS_College_Mst C ON M.fk_CollegeId = C.pk_collegeid
                WHERE B.fk_deptidDdo IN ({ph_d})
            ''', hod_dept_ids)
        elif loc_id and level == 'DEAN':
            context['colleges'] = DB.fetch_all("SELECT pk_collegeid as id, collegename as name FROM SMS_College_Mst WHERE fk_locid = ? ORDER BY collegename", [str(loc_id)])

        # Fallback to all colleges if not explicitly restricted
        if not context['colleges']:
            context['colleges'] = AcademicsModel.get_colleges_simple()

        # Auto-select the college if there is only 1 option or none selected yet
        if not context['college_id'] and len(context['colleges']) >= 1 and level != 'PGS':
            # Try to auto-select based on location if possible
            if loc_id:
                loc_col = DB.fetch_scalar("SELECT pk_collegeid FROM SMS_College_Mst WHERE fk_locid = ?", [str(loc_id)])
                if loc_col:
                    context['college_id'] = str(loc_col)

            # If still not selected, only default to the first one if there's exactly 1 college
            if not context['college_id'] and len(context['colleges']) == 1:
                context['college_id'] = str(context['colleges'][0]['id'])

        # 4. Fetch Degrees (Filtered by selected college)
        if context['college_id']:
            context['degrees'] = AcademicsModel.get_college_pg_degrees(context['college_id'])

        # 5. Fetch Branches (Strictly filtered by Dept if HOD/Teacher)
        if context['college_id'] and context['degree_id'] and str(context['degree_id']) != '0':
            all_branches = AcademicsModel.get_college_degree_specializations(context['college_id'], context['degree_id'], scope_for_user=False)
            if not all_branches:
                all_branches = AcademicsModel.get_degree_branches(context['degree_id'], scope_for_user=False)
            
            context['all_branches'] = all_branches
            
            if hod_dept_ids and level in ['TEACHER', 'HOD']:
                dept_set = {str(d) for d in hod_dept_ids}
                branches = [b for b in all_branches if str(b.get('fk_deptidDdo')) in dept_set]
            else:
                branches = AcademicsModel.filter_branches_for_current_user(all_branches)
                
            context['branches'] = branches

        return context

    @staticmethod
    def save_student_discipline(data, user_id):
        sid = data.get('sid')
        major_id = data.get('major_id')
        minor_id = data.get('minor_id')
        supporting_id = data.get('supporting_id')
        
        if not sid: return False
        
        conn = DB.get_connection()
        cursor = conn.cursor()
        try:
            # 1. Upsert SMS_stuDiscipline_dtl
            cursor.execute("SELECT pk_stuDesciplineDtlID FROM SMS_stuDiscipline_dtl WHERE fk_sturegid = ?", [sid])
            existing_disc = cursor.fetchone()
            
            if existing_disc:
                cursor.execute("""
                    UPDATE SMS_stuDiscipline_dtl 
                    SET fk_desciplineidMajor = ?, fk_desciplineidMinor = ?, fk_desciplineidSupporting = ?
                    WHERE fk_sturegid = ?
                """, [major_id, minor_id, supporting_id, sid])
            else:
                cursor.execute("""
                    INSERT INTO SMS_stuDiscipline_dtl (fk_sturegid, fk_desciplineidMajor, fk_desciplineidMinor, fk_desciplineidSupporting)
                    VALUES (?, ?, ?, ?)
                """, [sid, major_id, minor_id, supporting_id])
            
            # 2. Update Major Advisor (statusid = 1)
            cursor.execute("SELECT pk_adcid FROM SMS_Advisory_Committee_Mst WHERE fk_stid = ?", [sid])
            mst = cursor.fetchone()
            if not mst:
                stu = DB.fetch_one("SELECT fk_collegeid, fk_adm_session, fk_degreeid, fk_branchid FROM SMS_Student_Mst WHERE pk_sid=?", [sid])
                if stu:
                    cursor.execute("""
                        INSERT INTO SMS_Advisory_Committee_Mst (fk_colgid, fk_sessionid, fk_degreeid, fk_branchid, fk_stid, createdby, creationdate, approvalstatus)
                        OUTPUT INSERTED.pk_adcid
                        VALUES (?, ?, ?, ?, ?, ?, GETDATE(), 'P')
                    """, [stu['fk_collegeid'], stu['fk_adm_session'], stu['fk_degreeid'], major_id, sid, user_id])
                    adcid = cursor.fetchone()[0]
                else:
                    raise Exception("Student not found")
            else:
                adcid = mst[0]
                cursor.execute("UPDATE SMS_Advisory_Committee_Mst SET fk_branchid = ?, updated_by = ?, updated_date = GETDATE() WHERE pk_adcid = ?", [major_id, user_id, adcid])

            # 3. Update SMS_Student_Mst main branch
            cursor.execute("UPDATE SMS_Student_Mst SET fk_branchid = ? WHERE pk_sid = ?", [major_id, sid])

            conn.commit()
            return True
        except Exception as e:
            conn.rollback()
            print(f"Error saving disciplines: {e}")
            return False
        # Do not manually close the connection if in app context; teardown_db will handle it.

    @staticmethod
    def get_student_limits(page=1, per_page=10, loc_id=None, filters=None):
        offset = (page - 1) * per_page
        filters = filters or {}
        where = "WHERE 1=1"
        params = []
        if loc_id:
            where += " AND C.fk_locid = ?"
            params.append(str(loc_id))
        if filters.get('college_id') and str(filters['college_id']) not in ('', '0'):
            where += " AND L.Fk_collegeid = ?"
            params.append(filters['college_id'])
        if filters.get('session_id') and str(filters['session_id']) not in ('', '0'):
            where += " AND L.Fk_Sessionid = ?"
            params.append(filters['session_id'])
        if filters.get('degree_id') and str(filters['degree_id']) not in ('', '0'):
            where += " AND L.FK_Degreeid = ?"
            params.append(filters['degree_id'])
        if filters.get('branch_id') and str(filters['branch_id']) not in ('', '0'):
            where += " AND L.FK_branchid = ?"
            params.append(filters['branch_id'])
        if filters.get('student_limit') and str(filters['student_limit']).strip():
            where += " AND L.StudentLimit = ?"
            params.append(filters['student_limit'].strip())

        total = DB.fetch_scalar(f"""
            SELECT COUNT(*)
            FROM SMS_AdvisoryStudentLimit_mst L
            INNER JOIN SMS_College_Mst C ON L.Fk_collegeid = C.pk_collegeid
            {where}
        """, params)
        query = f"""
            SELECT L.*, C.collegename, D.degreename, ISNULL(B.Branchname, '') AS Branchname,
                   LTRIM(RTRIM(SES.sessionname)) AS sessionname
            FROM SMS_AdvisoryStudentLimit_mst L
            INNER JOIN SMS_College_Mst C ON L.Fk_collegeid = C.pk_collegeid
            INNER JOIN SMS_Degree_Mst D ON L.FK_Degreeid = D.pk_degreeid
            LEFT JOIN SMS_BranchMst B ON L.FK_branchid = B.Pk_BranchId
            INNER JOIN SMS_AcademicSession_Mst SES ON L.Fk_Sessionid = SES.pk_sessionid
            {where}
            ORDER BY L.pk_limitid ASC
            OFFSET {offset} ROWS FETCH NEXT {per_page} ROWS ONLY
        """
        return DB.fetch_all(query, params), total

    @staticmethod
    def save_student_limit(data):
        pk_id = data.get('pk_id') or data.get('id')
        params = [
            data['college_id'], data['session_id'], data['degree_id'],
            data.get('branch_id') if data.get('branch_id') and str(data.get('branch_id')) != '0' else None,
            data['student_limit']
        ]
        if pk_id:
            return DB.execute("""
                UPDATE SMS_AdvisoryStudentLimit_mst 
                SET Fk_collegeid=?, Fk_Sessionid=?, FK_Degreeid=?, FK_branchid=?, StudentLimit=?
                WHERE pk_limitid=?
            """, params + [pk_id])
        else:
            return DB.execute("""
                INSERT INTO SMS_AdvisoryStudentLimit_mst (Fk_collegeid, Fk_Sessionid, FK_Degreeid, FK_branchid, StudentLimit, Entrydate)
                VALUES (?, ?, ?, ?, ?, GETDATE())
            """, params)

    @staticmethod
    def get_advisory_lookups(college_id=None, degree_id=None):
        degrees = []
        branches = []
        if college_id:
            degrees = AcademicsModel.get_college_pg_degrees(college_id)
            if degree_id:
                branches = AcademicsModel.get_college_degree_specializations(college_id, degree_id)

        return {
            'colleges': AcademicsModel.get_colleges_simple(),
            'sessions': InfrastructureModel.get_sessions(),
            'degrees': degrees,
            'branches': branches,
            'employees': DB.fetch_all("SELECT E.pk_empid as id, E.empname + ' | ' + E.empcode + ' | (' + ISNULL(D.description, 'No Dept') + ')' as name FROM SAL_Employee_Mst E LEFT JOIN Department_Mst D ON E.fk_deptid = D.pk_deptid WHERE E.employeeleftstatus = 'N' ORDER BY E.empname")
        }

    @staticmethod
    def get_students_for_advisory(filters, page=None, per_page=10):
        acm_join = "INNER JOIN" if filters.get('only_with_advisory') else "LEFT JOIN"
        sd_join = "INNER JOIN" if filters.get('only_with_discipline') else "LEFT JOIN"
        query = f"""
            SELECT S.pk_sid, S.fullname, S.AdmissionNo, S.enrollmentno,
                   B_MST.Branchname, S.fk_branchid,
                   D.fk_empid as fk_advisorid, E.empname as advisor_name, M.pk_adcid,
                   B_MAJ.Branchname as major_name,
                   B_MIN.Branchname as minor_name,
                   B_SUP.Branchname as supporting_name,
                   CLG.collegename, DEG.degreename, SES.sessionname,
                   S.fk_collegeid, S.fk_adm_session, S.fk_degreeid,
                   M.submitdate, M.approvalstatus, M.responsedate, M.responseremarks,
                   ISNULL(SES.sessionorder, 0) as _sorder,
                   ISNULL(M.pk_adcid, 0) as _adcid_ord,
                   ISNULL(SD.pk_stuDesciplineDtlID, 0) as _sd_ord
            FROM SMS_Student_Mst S
            LEFT JOIN SMS_BranchMst B_MST ON S.fk_branchid = B_MST.Pk_BranchId
            {acm_join} SMS_Advisory_Committee_Mst M ON S.pk_sid = M.fk_stid
            LEFT JOIN SMS_Advisory_Committee_Dtl D ON M.pk_adcid = D.fk_adcid AND D.fk_statusid = 1
            LEFT JOIN SAL_Employee_Mst E ON D.fk_empid = E.pk_empid
            {sd_join} SMS_stuDiscipline_dtl SD ON S.pk_sid = SD.fk_sturegid
            LEFT JOIN SMS_BranchMst B_MAJ ON SD.fk_desciplineidMajor = B_MAJ.Pk_BranchId
            LEFT JOIN SMS_BranchMst B_MIN ON SD.fk_desciplineidMinor = B_MIN.Pk_BranchId
            LEFT JOIN SMS_BranchMst B_SUP ON SD.fk_desciplineidSupporting = B_SUP.Pk_BranchId
            LEFT JOIN SMS_College_Mst CLG ON S.fk_collegeid = CLG.pk_collegeid
            LEFT JOIN SMS_Degree_Mst DEG ON S.fk_degreeid = DEG.pk_degreeid
            LEFT JOIN SMS_AcademicSession_Mst SES ON S.fk_adm_session = SES.pk_sessionid
            WHERE DEG.fk_degreetypeid IN (2, 4)
              AND ISNULL(S.IsRegCancel, 0) = 0
        """
        params = []
        if filters.get('only_active_degree'):
            query += " AND ISNULL(S.isdgcompleted, 0) = 0"
        if filters.get('college_id') and str(filters['college_id']) != '0':
            query += " AND S.fk_collegeid = ?"
            params.append(filters['college_id'])
        if filters.get('session_id') and str(filters['session_id']) != '0':
            query += " AND S.fk_adm_session = ?"
            params.append(filters['session_id'])
        if filters.get('degree_id') and str(filters['degree_id']) != '0':
            query += " AND S.fk_degreeid = ?"
            params.append(filters['degree_id'])
        if filters.get('branch_id') and str(filters['branch_id']) != '0':
            query += " AND S.fk_branchid = ?"
            params.append(filters['branch_id'])
        if filters.get('dept_id') and str(filters['dept_id']) != '0':
            query += " AND B_MST.fk_deptidDdo = ?"
            params.append(filters['dept_id'])
        if filters.get('dept_ids'):
            dids = list(filters['dept_ids'])
            ph = ",".join(["?"] * len(dids))
            query += f" AND B_MST.fk_deptidDdo IN ({ph})"
            params.extend(dids)
        if filters.get('admission_no'):
            query += " AND (S.AdmissionNo LIKE ? OR S.enrollmentno LIKE ?)"
            params.extend([f"%{filters['admission_no']}%", f"%{filters['admission_no']}%"])
        if filters.get('status') and filters['status'] != '-1':
            query += " AND ISNULL(M.approvalstatus, 'P') = ?"
            params.append(filters['status'])
        if filters.get('major_advisor_emp_id'):
            query += " AND D.fk_empid = ?"
            params.append(filters['major_advisor_emp_id'])

        if filters.get('only_with_discipline'):
            order_clause = " ORDER BY ISNULL(SES.sessionorder, 0) DESC, ISNULL(SD.pk_stuDesciplineDtlID, 0) DESC, S.fullname"
        else:
            order_clause = " ORDER BY ISNULL(SES.sessionorder, 0) DESC, ISNULL(M.pk_adcid, 0) DESC, S.fullname"

        if page:
            count_query = f"SELECT COUNT(*) FROM ({query}) as cnt"
            total = DB.fetch_scalar(count_query, params)

            offset = (page - 1) * per_page
            paginated_query = query + order_clause + f" OFFSET {offset} ROWS FETCH NEXT {per_page} ROWS ONLY"
            return DB.fetch_all(paginated_query, params), total

        return DB.fetch_all(query + order_clause, params)

    @staticmethod
    def delete_major_advisor(sid):
        conn = DB.get_connection()
        cursor = conn.cursor()
        try:
            cursor.execute("SELECT pk_adcid, approvalstatus FROM SMS_Advisory_Committee_Mst WHERE fk_stid = ?", [sid])
            mst = cursor.fetchone()
            if mst:
                adcid, status = mst
                if status == 'A':
                    return False, "Cannot delete approved advisory."
                cursor.execute("DELETE FROM SMS_Advisory_Committee_Dtl WHERE fk_adcid = ? AND fk_statusid = 1", [adcid])
                
                cursor.execute("SELECT COUNT(*) FROM SMS_Advisory_Committee_Dtl WHERE fk_adcid = ?", [adcid])
                count = cursor.fetchone()[0]
                if count == 0:
                    cursor.execute("DELETE FROM SMS_Advisory_Committee_Mst WHERE pk_adcid = ?", [adcid])
                conn.commit()
                return True, "Major Advisor deleted successfully."
            return False, "Advisory record not found."
        except Exception as e:
            conn.rollback()
            return False, str(e)
        finally:
            conn.close()

    @staticmethod
    def save_major_advisor(sid, advisor_id, user_id):
        # 1. Find or Create Mst record for student
        mst = DB.fetch_one("SELECT pk_adcid FROM SMS_Advisory_Committee_Mst WHERE fk_stid = ?", [sid])
        
        if not mst:
            # Get student info to populate mst
            stu = DB.fetch_one("SELECT fk_collegeid, fk_adm_session, fk_degreeid, fk_branchid FROM SMS_Student_Mst WHERE pk_sid=?", [sid])
            if not stu: return False
            
            conn = DB.get_connection()
            cursor = conn.cursor()
            try:
                cursor.execute("""
                    INSERT INTO SMS_Advisory_Committee_Mst (fk_colgid, fk_sessionid, fk_degreeid, fk_branchid, fk_stid, createdby, creationdate, approvalstatus)
                    OUTPUT INSERTED.pk_adcid
                    VALUES (?, ?, ?, ?, ?, ?, GETDATE(), 'P')
                """, [stu['fk_collegeid'], stu['fk_adm_session'], stu['fk_degreeid'], stu['fk_branchid'], sid, user_id])
                adcid = cursor.fetchone()[0]
                conn.commit()
            except Exception as e:
                conn.rollback()
                print(f"Error creating advisory master: {e}")
                return False
            finally:
                if not has_app_context(): conn.close()
        else:
            adcid = mst['pk_adcid']

        # 2. Upsert Dtl record for Major Advisor (statusid=1)
        existing_dtl = DB.fetch_scalar("SELECT fk_adcid FROM SMS_Advisory_Committee_Dtl WHERE fk_adcid=? AND fk_statusid=1", [adcid])
        if existing_dtl:
            return DB.execute("UPDATE SMS_Advisory_Committee_Dtl SET fk_empid=? WHERE fk_adcid=? AND fk_statusid=1", [advisor_id, adcid])
        else:
            return DB.execute("INSERT INTO SMS_Advisory_Committee_Dtl (fk_adcid, fk_statusid, fk_empid) VALUES (?, 1, ?)", [adcid, advisor_id])

    @staticmethod
    def save_nominee(adcid, advisor_id):
        # statusid 5 is Dean PGS Nominee
        existing = DB.fetch_scalar("SELECT fk_adcid FROM SMS_Advisory_Committee_Dtl WHERE fk_adcid=? AND fk_statusid=5", [adcid])
        if existing:
            return DB.execute("UPDATE SMS_Advisory_Committee_Dtl SET fk_empid=? WHERE fk_adcid=? AND fk_statusid=5", [advisor_id, adcid])
        else:
            return DB.execute("INSERT INTO SMS_Advisory_Committee_Dtl (fk_adcid, fk_statusid, fk_empid) VALUES (?, 5, ?)", [adcid, advisor_id])

    @staticmethod
    def get_student_advisory_committee(sid):
        student_info = DB.fetch_one("""
            SELECT fullname, fk_collegeid, fk_adm_session, fk_degreeid, fk_branchid
            FROM SMS_Student_Mst
            WHERE pk_sid = ?
        """, [sid])

        if not student_info:
            return {'error': 'Student not found'}

        mst = DB.fetch_one("""
            SELECT M.pk_adcid, M.approvalstatus, M.responseremarks, M.fk_branchid
            FROM SMS_Advisory_Committee_Mst M
            WHERE M.fk_stid=?
        """, [sid])

        if not mst:
            return {
                'student_name': student_info['fullname'],
                'fk_collegeid': student_info['fk_collegeid'],
                'fk_adm_session': student_info['fk_adm_session'],
                'fk_degreeid': student_info['fk_degreeid'],
                'fk_branchid': student_info['fk_branchid'],
                'major': None, 'minor': None, 'nominee': None, 'all': [], 'details': []
            }

        details = DB.fetch_all("""
            SELECT D.*, E.empname, DESG.designation as designation, DEPT.description as department,
                   EMP_BR.Branchname as specialization,
                   STAT.statusname as role_name
            FROM SMS_Advisory_Committee_Dtl D
            LEFT JOIN SAL_Employee_Mst E ON D.fk_empid = E.pk_empid
            LEFT JOIN SAL_Designation_Mst DESG ON E.fk_desgid = DESG.pk_desgid
            LEFT JOIN Department_Mst DEPT ON E.fk_deptid = DEPT.pk_deptid
            LEFT JOIN SMS_BranchMst EMP_BR ON E.fK_DesignspecId = EMP_BR.Pk_BranchId
            LEFT JOIN SMS_AdvisoryStatus_Mst STAT ON D.fk_statusid = STAT.pk_stid
            WHERE D.fk_adcid = ?
            ORDER BY D.fk_statusid
        """, [mst['pk_adcid']])

        res = {
            'adcid': mst['pk_adcid'],
            'approval_status': mst['approvalstatus'],
            'remarks': mst['responseremarks'],
            'student_name': student_info['fullname'],
            'fk_collegeid': student_info['fk_collegeid'],
            'fk_adm_session': student_info['fk_adm_session'],
            'fk_degreeid': student_info['fk_degreeid'],
            'fk_branchid': student_info['fk_branchid'],
            'details': details,
            'major': next((d for d in details if d['fk_statusid'] == 1), None),
            'minor': next((d for d in details if d['fk_statusid'] == 2), None),
            'nominee': next((d for d in details if d['fk_statusid'] == 6), None),
            'all': details
        }
        return res

    @staticmethod
    def approve_advisory(adcid, status, user_id, level='PGS', remarks=None):
        if not adcid or not str(adcid).strip():
            return False, 'warning', 'No advisory committee record selected to submit.'
        # Explicit mapping based on verified DB schema
        mappings = {
            'HOD': {
                'status': 'hod_approval',
                'id': 'hod_id',
                'date': 'hod_date',
                'remarks': 'hod_remarks',
                'label': 'HOD'
            },
            'DEAN': {
                'status': 'college_deanapproval',
                'id': 'collegedean_id',
                'date': 'Collegedean_date',
                'remarks': 'college_deanremarks',
                'label': 'College Dean'
            },
            'PGS': {
                'status': 'approvalstatus',
                'id': 'deanpgs_id',
                'date': 'responsedate',
                'remarks': 'responseremarks',
                'label': 'Dean PGS'
            }
        }
        
        m = mappings.get(level, mappings['PGS'])
        existing = DB.fetch_one(
            f"SELECT pk_adcid, {m['status']} AS cur_status FROM SMS_Advisory_Committee_Mst WHERE pk_adcid = ?",
            [adcid]
        )
        if not existing:
            return False, 'warning', 'Advisory committee record not found.'
        cur_st = (existing.get('cur_status') or '').strip().upper()
        if cur_st in ('A', 'R'):
            cur_word = 'approved' if cur_st == 'A' else 'rejected'
            return False, 'warning', f"This advisory committee is already {cur_word} by {m['label']}."

        sql = f"""
            UPDATE SMS_Advisory_Committee_Mst 
            SET {m['status']} = ?, 
                {m['id']} = ?, 
                {m['date']} = GETDATE(), 
                {m['remarks']} = ?
            WHERE pk_adcid = ?
        """
        DB.execute(sql, [status, user_id, remarks, adcid])
        verb = 'approved' if status == 'A' else 'rejected'
        return True, 'success', f"Advisory committee {verb} by {m['label']} successfully."

    @staticmethod
    def get_pending_advisory_approvals(filters, level='PGS'):
        status_col = {
            'HOD': 'ISNULL(M.hod_approval_status, \'P\')',
            'DEAN': 'ISNULL(M.dean_approval_status, \'P\')',
            'PGS': 'ISNULL(M.approvalstatus, \'P\')'
        }[level]

        query = f"""
            SELECT DISTINCT M.pk_adcid, S.pk_sid, S.fullname, S.AdmissionNo, S.enrollmentno,
                   D.degreename, B.Branchname,
                   E.empname as advisor_name
            FROM SMS_Advisory_Committee_Mst M
            INNER JOIN SMS_Student_Mst S ON M.fk_stid = S.pk_sid
            LEFT JOIN SMS_Advisory_Committee_Dtl ACD ON ACD.fk_adcid = M.pk_adcid AND ACD.fk_statusid = 1
            LEFT JOIN SAL_Employee_Mst E ON E.pk_empid = ACD.fk_empid
            LEFT JOIN SMS_Degree_Mst D ON S.fk_degreeid = D.pk_degreeid
            LEFT JOIN SMS_BranchMst B ON S.fk_branchid = B.Pk_BranchId
            WHERE S.fk_collegeid = ? AND S.fk_adm_session = ? AND S.fk_degreeid = ?
              AND {status_col} = 'P'
        """
        if level == 'DEAN':
            query += " AND M.hod_approval_status = 'A'"
        elif level == 'PGS':
            query += " AND M.dean_approval_status = 'A'"

        query += " ORDER BY S.fullname"
        return DB.fetch_all(query, [filters['college_id'], filters['session_id'], filters['degree_id']])

    @staticmethod
    def get_students_for_specialization(college_id, session_id, degree_id):
        query = """
            SELECT S.pk_sid, S.fullname, S.AdmissionNo, S.enrollmentno, B.Branchname as current_branch
            FROM SMS_Student_Mst S
            LEFT JOIN SMS_BranchMst B ON S.fk_branchid = B.Pk_BranchId
            WHERE S.fk_collegeid = ? AND S.fk_adm_session = ? AND S.fk_degreeid = ?
            ORDER BY S.fullname
        """
        return DB.fetch_all(query, [college_id, session_id, degree_id])

    @staticmethod
    def update_student_specialization(student_ids, branch_id):
        if not student_ids: return False
        placeholders = ",".join(["?"] * len(student_ids))
        query = f"UPDATE SMS_Student_Mst SET fk_branchid = ? WHERE pk_sid IN ({placeholders})"
        return DB.execute(query, [branch_id] + student_ids)

    @staticmethod
    def get_credit_load(sid):
        sql = """
            SELECT 
                ISNULL(SUM(CA.crhrth + CA.crhrpr), 0) as total,
                ISNULL(SUM(CASE WHEN CA.courseplan = 'MA' THEN CA.crhrth + CA.crhrpr ELSE 0 END), 0) as major,
                ISNULL(SUM(CASE WHEN CA.courseplan = 'MI' THEN CA.crhrth + CA.crhrpr ELSE 0 END), 0) as minor,
                ISNULL(SUM(CASE WHEN CA.courseplan = 'SU' THEN CA.crhrth + CA.crhrpr ELSE 0 END), 0) as supporting,
                ISNULL(SUM(CASE WHEN C.isThesis = 1 THEN CA.crhrth + CA.crhrpr ELSE 0 END), 0) as research,
                ISNULL(SUM(CASE WHEN C.IsSeminar = 1 THEN CA.crhrth + CA.crhrpr ELSE 0 END), 0) as seminar,
                ISNULL(SUM(CASE WHEN CA.courseplan = 'NC' THEN CA.crhrth + CA.crhrpr ELSE 0 END), 0) as non_credit,
                ISNULL(SUM(CASE WHEN CA.courseplan = 'DE' THEN CA.crhrth + CA.crhrpr ELSE 0 END), 0) as deficiency
            FROM Sms_course_Approval CA
            INNER JOIN SMS_Course_Mst C ON CA.fk_courseid = C.pk_courseid
            WHERE CA.fk_sturegid = ?
        """
        return DB.fetch_one(sql, [sid])

    @staticmethod
    def get_required_credit_load(sid):
        # Fetch from SMS_Degreewise_crhr based on student's degree
        sql = """
            SELECT totalmincrhr as min_total, 495 as max_total
            FROM SMS_Degreewise_crhr R
            INNER JOIN SMS_Student_Mst S ON R.fk_degreeid = S.fk_degreeid
            WHERE S.pk_sid = ?
        """
        res = DB.fetch_one(sql, [sid])
        if not res:
            return {'min_total': 0, 'max_total': 495}
        return res

    @staticmethod
    def get_available_courses(sid):
        # 1. Get student details
        stu = DB.fetch_one("SELECT fk_degreeid FROM SMS_Student_Mst WHERE pk_sid = ?", [sid])
        if not stu: return []
        
        disc = DB.fetch_one("""
            SELECT fk_desciplineidMajor, fk_desciplineidMinor, fk_desciplineidSupporting 
            FROM SMS_stuDiscipline_dtl WHERE fk_sturegid = ?
        """, [sid])
        
        deg_id = stu['fk_degreeid']
        maj_id = disc['fk_desciplineidMajor'] if disc else 0
        min_id = disc['fk_desciplineidMinor'] if disc else 0
        sup_id = disc['fk_desciplineidSupporting'] if disc else 0

        # 2. Query courses following the logic:
        # - Any course already assigned to the student (highest priority for type)
        # - Courses mapped to Major branch for this degree -> 'MA'
        # - Courses mapped to Minor branch for this degree -> 'MI'
        # - Courses mapped to Supporting branch for this degree -> 'SU'
        # - PGS Courses -> 'CP'
        
        sql = """
            SELECT C.pk_courseid, C.coursecode, C.coursename, C.crhr_theory, C.crhr_practical, best_t.default_type
            FROM SMS_Course_Mst C
            INNER JOIN (
                SELECT id, default_type, ROW_NUMBER() OVER(PARTITION BY id ORDER BY priority) as rn
                FROM (
                -- 1. Already allocated courses (guarantee they show up with their assigned type)
                SELECT fk_courseid as id, courseplan as default_type, 1 as priority
                FROM Sms_course_Approval WHERE fk_sturegid = ?
                
                UNION ALL
                
                -- 2. Major Branch Courses
                SELECT fk_courseid as id, 'MA' as default_type, 2 as priority
                FROM SMS_Course_Mst_Dtl WHERE fk_degreeid = ? AND fk_branchid = ? AND isactive = 1
                
                UNION ALL
                
                -- 3. Minor Branch Courses
                SELECT fk_courseid as id, 'MI' as default_type, 3 as priority
                FROM SMS_Course_Mst_Dtl WHERE fk_degreeid = ? AND fk_branchid = ? AND isactive = 1
                
                UNION ALL
                
                -- 4. Supporting Branch Courses
                SELECT fk_courseid as id, 'SU' as default_type, 4 as priority
                FROM SMS_Course_Mst_Dtl WHERE fk_degreeid = ? AND fk_branchid = ? AND isactive = 1
                
                UNION ALL
                
                -- 5. PGS Courses
                SELECT pk_courseid as id, 'CP' as default_type, 5 as priority
                FROM SMS_Course_Mst WHERE (coursecode LIKE 'PGS%' OR coursecode LIKE 'PGS %' OR fk_Deptid = 50) AND isobsolete = 0
            ) t
            INNER JOIN SMS_Course_Mst C ON t.id = C.pk_courseid
            -- Use ROW_NUMBER to pick the best type if a course appears in multiple branches
            INNER JOIN (
                SELECT id, default_type, ROW_NUMBER() OVER(PARTITION BY id ORDER BY priority) as rn
                FROM (
                    SELECT fk_courseid as id, courseplan as default_type, 1 as priority FROM Sms_course_Approval WHERE fk_sturegid = ?
                    UNION ALL
                    SELECT fk_courseid as id, 'MA' as default_type, 2 as priority FROM SMS_Course_Mst_Dtl WHERE fk_degreeid = ? AND fk_branchid = ? AND isactive = 1
                    UNION ALL
                    SELECT fk_courseid as id, 'MI' as default_type, 3 as priority FROM SMS_Course_Mst_Dtl WHERE fk_degreeid = ? AND fk_branchid = ? AND isactive = 1
                    UNION ALL
                    SELECT fk_courseid as id, 'SU' as default_type, 4 as priority FROM SMS_Course_Mst_Dtl WHERE fk_degreeid = ? AND fk_branchid = ? AND isactive = 1
                    UNION ALL
                    SELECT pk_courseid as id, 'CP' as default_type, 5 as priority FROM SMS_Course_Mst WHERE (coursecode LIKE 'PGS%' OR coursecode LIKE 'PGS %' OR fk_Deptid = 50) AND isobsolete = 0
                ) sub
            ) best_t ON C.pk_courseid = best_t.id AND best_t.rn = 1
            WHERE C.isobsolete = 0
            ORDER BY C.coursecode
        """
        
        params = [sid, deg_id, maj_id, deg_id, min_id, deg_id, sup_id, 
                  sid, deg_id, maj_id, deg_id, min_id, deg_id, sup_id]
        
        return DB.fetch_all(sql, params)

    @staticmethod
    def get_student_course_plan(sid):
        sql = """
            SELECT CP.*, C.coursecode, C.coursename, CP.crhrth as crhr_theory, CP.crhrpr as crhr_practical,
                   CASE CP.courseplan 
                        WHEN 'MA' THEN 'Major' WHEN 'MI' THEN 'Minor' 
                        WHEN 'SU' THEN 'Supporting' WHEN 'NC' THEN 'Non Credit'
                        WHEN 'DE' THEN 'Deficiency' WHEN 'CP' THEN 'Common PGS'
                        WHEN 'OP' THEN 'Optional' ELSE CP.courseplan 
                   END as type_name,
                   CP.courseplan as coursetype
            FROM Sms_course_Approval CP
            INNER JOIN SMS_Course_Mst C ON CP.fk_courseid = C.pk_courseid
            WHERE CP.fk_sturegid = ?
            ORDER BY CP.pk_stucourseapprove
        """
        return DB.fetch_all(sql, [sid])

    @staticmethod
    def save_course_plan(sid, courses, user_id):
        conn = DB.get_connection()
        cursor = conn.cursor()
        try:
            cursor.execute("DELETE FROM Sms_course_Approval WHERE fk_sturegid = ?", [sid])
            for c in courses:
                if c.get('course_id'):
                    course_info = DB.fetch_one("SELECT crhr_theory, crhr_practical, fk_coursetypeid FROM SMS_Course_Mst WHERE pk_courseid=?", [c['course_id']])
                    if course_info:
                        cursor.execute("""
                            INSERT INTO Sms_course_Approval (fk_sturegid, fk_courseid, courseplan, crhrth, crhrpr, fk_coursetypeid)
                            VALUES (?, ?, ?, ?, ?, ?)
                        """, [sid, c['course_id'], c['type'], course_info['crhr_theory'], course_info['crhr_practical'], course_info['fk_coursetypeid']])
            conn.commit()
            return True
        except Exception as e:
            print(f"Error saving course plan: {e}")
            conn.rollback()
            return False
        finally:
            conn.close()

    @staticmethod
    def approve_course_plan(sid, status, user_id, level='PGS'):
        if not sid or not str(sid).strip():
            return False, 'warning', 'No student selected to approve course plan.'
        val = 1 if status == 'A' else 0
        rows = DB.fetch_all("SELECT pk_stucourseapprove, ISNULL(submitbit, 0) AS submitbit FROM Sms_course_Approval WHERE fk_sturegid = ?", [sid])
        if not rows:
            return False, 'warning', 'No course plan records found for the selected student.'
        already_same = sum(1 for r in rows if int(r.get('submitbit') or 0) == val)
        if already_same == len(rows):
            state_txt = 'approved' if val == 1 else 'rejected/unapproved'
            return False, 'warning', f'This student course plan is already {state_txt} — no changes made.'
        sql = "UPDATE Sms_course_Approval SET submitbit = ? WHERE fk_sturegid = ?"
        DB.execute(sql, [val, sid])
        verb = 'approved' if val == 1 else 'rejected'
        return True, 'success', f'Course plan {verb} successfully ({len(rows)} course(s) updated).'

    @staticmethod
    def get_pending_course_plan_approvals(filters, level='PGS'):
        # For now, fetching students who have records in Sms_course_Approval but maybe not 'approved'
        query = """
            SELECT DISTINCT S.pk_sid, S.fullname, S.AdmissionNo, S.enrollmentno,
                   D.degreename, B.Branchname
            FROM Sms_course_Approval CP
            INNER JOIN SMS_Student_Mst S ON CP.fk_sturegid = S.pk_sid
            LEFT JOIN SMS_Degree_Mst D ON S.fk_degreeid = D.pk_degreeid
            LEFT JOIN SMS_BranchMst B ON S.fk_branchid = B.Pk_BranchId
            WHERE S.fk_collegeid = ? AND S.fk_adm_session = ? AND S.fk_degreeid = ?
              AND (CP.submitbit IS NULL OR CP.submitbit = 0)
        """
        return DB.fetch_all(query, [filters['college_id'], filters['session_id'], filters['degree_id']])

    @staticmethod
    def get_pending_approvals(filters, role, emp_id):
        query = '''
            SELECT S.pk_sid, S.AdmissionNo, S.fullname, D.degreename, B.Branchname, A.pk_adcid
            FROM SMS_Advisory_Committee_Mst A
            JOIN SMS_Student_Mst S ON A.fk_stid = S.pk_sid
            JOIN SMS_Degree_Mst D ON S.fk_degreeid = D.pk_degreeid
            JOIN SMS_DegreeType_Mst T ON D.fk_degreetypeid = T.pk_degreetypeid
            JOIN SMS_BranchMst B ON S.fk_branchid = B.Pk_BranchId
            WHERE T.isug IN ('M', 'P')
        '''
        params = []
        
        if filters.get('college_id') and filters.get('college_id') != '0':
            query += " AND A.fk_colgid = ?"
            params.append(filters['college_id'])
        
        if filters.get('degree_id') and filters['degree_id'] != '0':
            query += " AND A.fk_degreeid = ?"
            params.append(filters['degree_id'])

        if filters.get('session_id') and filters['session_id'] != '0':
            query += " AND A.fk_sessionid = ?"
            params.append(filters['session_id'])
            
        if filters.get('branch_id') and filters['branch_id'] != '0':
            query += " AND A.fk_branchid = ?"
            params.append(filters['branch_id'])

        # Check for HOD department restriction
        if filters.get('user_dept'):
            query += " AND B.fk_deptidDdo = ?"
            params.append(filters['user_dept'])

        if role == 'hod':
            query += " AND (A.hod_approval IS NULL OR A.hod_approval = 'P')"
        elif role == 'dean':
            query += " AND A.hod_approval = 'A' AND (A.college_deanapproval IS NULL OR A.college_deanapproval = 'P')"
        elif role == 'dean_pgs':
            query += " AND A.college_deanapproval = 'A' AND (A.approvalstatus IS NULL OR A.approvalstatus = 'P')"

        query += " ORDER BY S.AdmissionNo"
        
        return DB.fetch_all(query, params)

    @staticmethod
    def update_approval_status(adcid, role, action, emp_id, remarks=''):
        act = (action or '').strip().lower()
        status = 'A' if act == 'approve' else 'R'
        verb = 'approved' if status == 'A' else 'rejected'
        adcids = adcid if isinstance(adcid, (list, tuple, set)) else ([adcid] if adcid else [])
        adcids = [str(x).strip() for x in adcids if x is not None and str(x).strip()]
        if not adcids:
            return False, 'warning', 'Please select at least one advisory committee record to submit.'

        role_map = {
            'hod': ('hod_approval', 'hod_id', 'hod_date', 'hod_remarks', 'HOD'),
            'dean': ('college_deanapproval', 'collegedean_id', 'Collegedean_date', 'college_deanremarks', 'College Dean'),
            'dean_pgs': ('approvalstatus', 'deanpgs_id', 'deanpgs_date', 'responseremarks', 'Dean PGS'),
        }
        if role not in role_map:
            return False, 'danger', 'Invalid approval role.'
        st_col, id_col, dt_col, rem_col, label = role_map[role]

        updated = 0
        already = 0
        missing = 0
        for aid in adcids:
            row = DB.fetch_one(f"SELECT pk_adcid, {st_col} AS cur_st FROM SMS_Advisory_Committee_Mst WHERE pk_adcid = ?", [aid])
            if not row:
                missing += 1
                continue
            cur = (row.get('cur_st') or '').strip().upper()
            if cur in ('A', 'R'):
                already += 1
                continue
            DB.execute(
                f"UPDATE SMS_Advisory_Committee_Mst SET {st_col} = ?, {id_col} = ?, {dt_col} = GETDATE(), {rem_col} = ? WHERE pk_adcid = ?",
                [status, emp_id, remarks, aid]
            )
            updated += 1

        if updated == 0:
            if already > 0:
                return False, 'warning', f'Selected {already} committee record(s) are already processed by {label} — no changes made.'
            return False, 'warning', 'No matching pending advisory committee records found to update.'
        extra = f' ({already} already processed)' if already else ''
        return True, 'success', f'Successfully {verb} {updated} committee record(s) by {label}{extra}.'

    @staticmethod
    def get_students_for_course_plan(filters):
        query = '''
            SELECT S.pk_sid, S.AdmissionNo, S.fullname
            FROM SMS_Student_Mst S
            WHERE S.fk_collegeid = ? AND S.fk_degreeid = ? AND S.fk_branchid = ?
        '''
        params = [filters['college_id'], filters['degree_id'], filters['branch_id']]
        if filters.get('session_id') and filters['session_id'] != '0':
            query += " AND S.fk_adm_session = ?"
            params.append(filters['session_id'])
            
        query += " ORDER BY S.fullname"
        return DB.fetch_all(query, params)

    @staticmethod
    def get_student_course_plan_advisory(sid):
        query = '''
            SELECT CA.pk_stucourseapprove, CA.fk_courseid as pk_courseid, C.coursecode, C.coursename, 
                   (CA.crhrth + CA.crhrpr) as credits,
                   CASE CA.courseplan
                        WHEN 'MA' THEN 'Major Courses'
                        WHEN 'MI' THEN 'Minor Courses'
                        WHEN 'SU' THEN 'Supporting Courses'
                        WHEN 'CP' THEN 'Compulsory Courses'
                        WHEN 'DE' THEN 'Deficiency Courses'
                        WHEN '1' THEN 'Major Courses'
                        WHEN '2' THEN 'Minor Courses'
                        WHEN '3' THEN 'Supporting Courses'
                        WHEN '4' THEN 'Compulsory Courses'
                        WHEN '5' THEN 'Deficiency Courses'
                        ELSE 'Other' END as category_name
            FROM Sms_course_Approval CA
            JOIN SMS_Course_Mst C ON CA.fk_courseid = C.pk_courseid
            WHERE CA.fk_sturegid = ?
        '''
        return DB.fetch_all(query, [sid])

    @staticmethod
    def save_course_plan(sid, course_ids, emp_id):
        try:
            # Simple replace mechanism for now (real logic might be more complex)
            DB.execute("DELETE FROM Sms_course_Approval WHERE fk_sturegid = ?", [sid])
            for cid in course_ids:
                # Fetch course details
                cd = DB.fetch_one("SELECT crhrth, crhrpr FROM SMS_Course_Mst WHERE pk_courseid = ?", [cid])
                if cd:
                    DB.execute('''
                        INSERT INTO Sms_course_Approval (fk_sturegid, fk_courseid, crhrth, crhrpr, courseplan)
                        VALUES (?, ?, ?, ?, 'MA')
                    ''', [sid, cid, cd.get('crhrth', 0), cd.get('crhrpr', 0)])
        except Exception as e:
            print(f"Error saving course plan: {e}")

    @staticmethod
    def get_advisory_approvals_list(filters, role, page=None, per_page=10):
        # Base query to fetch all students (pending or approved) for the grid
        query = '''
            SELECT S.pk_sid, S.AdmissionNo, S.enrollmentno, S.fullname, 
                   CLG.collegename, D.degreename, SES.sessionname, B.Branchname, A.pk_adcid,
                   A.hod_approval, A.college_deanapproval, A.approvalstatus,
                   A.hod_remarks, A.college_deanremarks, A.responseremarks
            FROM SMS_Advisory_Committee_Mst A
            JOIN SMS_Student_Mst S ON A.fk_stid = S.pk_sid
            JOIN SMS_Degree_Mst D ON S.fk_degreeid = D.pk_degreeid
            JOIN SMS_DegreeType_Mst T ON D.fk_degreetypeid = T.pk_degreetypeid
            JOIN SMS_BranchMst B ON S.fk_branchid = B.Pk_BranchId
            JOIN SMS_College_Mst CLG ON A.fk_colgid = CLG.pk_collegeid
            JOIN SMS_AcademicSession_Mst SES ON A.fk_sessionid = SES.pk_sessionid
            WHERE T.isug IN ('M', 'P')
              AND ISNULL(S.IsRegCancel, 0) = 0
        '''
        params = []
        
        if filters.get('college_id') and filters.get('college_id') != '0':
            query += " AND A.fk_colgid = ?"
            params.append(filters['college_id'])

        if filters.get('degree_id') and filters.get('degree_id') != '0':
            query += " AND A.fk_degreeid = ?"
            params.append(filters['degree_id'])

        if filters.get('session_id') and filters.get('session_id') != '0':
            query += " AND A.fk_sessionid = ?"
            params.append(filters['session_id'])
            
        if filters.get('branch_id') and filters.get('branch_id') != '0':
            query += " AND A.fk_branchid = ?"
            params.append(filters['branch_id'])

        if filters.get('user_dept'):
            query += " AND B.fk_deptidDdo = ?"
            params.append(filters['user_dept'])

        # Role specific filtering to show what's relevant to them
        if role == 'dean':
            query += " AND A.hod_approval = 'A'"
        elif role == 'dean_pgs':
            query += " AND A.college_deanapproval = 'A'"

        order_sql = " ORDER BY ISNULL(SES.sessionorder, 0) DESC, A.pk_adcid DESC, S.fullname"
        if page:
            count_query = "SELECT COUNT(*) " + query[query.upper().find("FROM"):]
            total = DB.fetch_scalar(count_query, params)
            
            query += f"{order_sql} OFFSET {(page - 1) * per_page} ROWS FETCH NEXT {per_page} ROWS ONLY"
            return DB.fetch_all(query, params), total
        else:
            query += order_sql
            return DB.fetch_all(query, params)

class StudentModel:
    @staticmethod
    def get_student_profile_basic(sid):
        sql = """
            SELECT 
                S.pk_sid, S.fullname, S.enrollmentno, S.AdmissionNo, S.fname as FatherName, S.mname as MotherName, 
                S.gender, S.dob, S.phoneno as MobileNo, S.s_emailid as Emailid, S.StuImage as student_image,
                C.collegename, D.degreename, SM.semester_roman, B.Branchname as branchname, SES.sessionname as adm_session
            FROM SMS_Student_Mst S
            LEFT JOIN SMS_College_Mst C ON S.fk_collegeid = C.pk_collegeid
            LEFT JOIN SMS_Degree_Mst D ON S.fk_degreeid = D.pk_degreeid
            LEFT JOIN SMS_DegreeCycle_Mst DC ON S.fk_degreecycleidcurrent = DC.pk_degreecycleid
            LEFT JOIN SMS_Semester_Mst SM ON DC.fk_semesterid = SM.pk_semesterid
            LEFT JOIN SMS_BranchMst B ON S.fk_branchid = B.Pk_BranchId
            LEFT JOIN SMS_AcademicSession_Mst SES ON S.fk_adm_session = SES.pk_sessionid
            WHERE S.pk_sid = ?
        """
        return DB.fetch_one(sql, [sid])

    @staticmethod
    def get_student_info(sid):
        return DB.fetch_one("SELECT pk_sid, fullname, enrollmentno, AdmissionNo, fk_degreeid, fk_collegeid, fk_adm_session, fk_branchid FROM SMS_Student_Mst WHERE pk_sid = ?", [sid])

    _pwd_hist_cols_cache = None
    _legacy_keys_cache = None

    @staticmethod
    def _is_plausible_password(text):
        if not text:
            return False
        text = text.strip()
        if not (4 <= len(text) <= 64):
            return False
        # Restrict to common password characters; blocks decrypt garbage.
        if not re.fullmatch(r"[A-Za-z0-9@._/\-]+", text):
            return False
        # Must be either date-like, numeric-only, or mixed alpha+digit.
        if "/" in text:
            return True
        if text.isdigit() and len(text) >= 6:
            return True
        has_alpha = any(c.isalpha() for c in text)
        has_digit = any(c.isdigit() for c in text)
        return has_alpha and has_digit

    @staticmethod
    def _looks_like_base64(value):
        if not value or not isinstance(value, str):
            return False
        try:
            raw = base64.b64decode(value, validate=True)
            return len(raw) > 0 and (len(raw) % 8 == 0)
        except Exception:
            return False

    @staticmethod
    def _decrypt_3des_legacy(ciphertext_b64, key_text):
        if not Cipher or not key_text:
            return None
        try:
            data = base64.b64decode(ciphertext_b64)
        except Exception:
            return None

        key_bytes = key_text.encode('utf-8')
        md5_hash = hashlib.md5(key_bytes).digest()
        key = md5_hash + md5_hash[:8]
        iv = b'\0' * 8

        for mode in (modes.CBC(iv), modes.ECB()):
            try:
                cipher = Cipher(algorithms.TripleDES(key), mode, backend=default_backend())
                decryptor = cipher.decryptor()
                dec = decryptor.update(data) + decryptor.finalize()

                # Try PKCS#7 unpadding if present.
                pad_len = dec[-1]
                if 1 <= pad_len <= 8 and dec.endswith(bytes([pad_len]) * pad_len):
                    dec = dec[:-pad_len]

                plain = dec.decode('utf-8', errors='ignore').strip('\x00').strip()
                # Accept only sane printable candidates; reject short random gibberish.
                if StudentModel._is_plausible_password(plain):
                    return plain
            except Exception:
                continue
        return None

    @staticmethod
    def _get_pwd_history_columns():
        if StudentModel._pwd_hist_cols_cache is not None:
            return StudentModel._pwd_hist_cols_cache
        try:
            rows = DB.fetch_all("""
                SELECT COLUMN_NAME
                FROM INFORMATION_SCHEMA.COLUMNS
                WHERE TABLE_NAME = 'SMS_PwdUpdDtl_Mst'
            """)
            cols = {str(r['COLUMN_NAME']).lower() for r in rows}
            StudentModel._pwd_hist_cols_cache = cols
            return cols
        except Exception:
            StudentModel._pwd_hist_cols_cache = set()
            return set()

    @staticmethod
    def _best_order_column(cols):
        for c in ['pk_pwdupdid', 'lastupdated', 'fk_upddateid', 'upd_date', 'updateddate', 'lastupdateddate', 'createddate', 'insdate']:
            if c in cols:
                return c
        return None

    # Exact live IUMS student password cipher:
    # Single DES-CBC (K1=K2=K3 in 3DES), PKCS#7 padding, UTF-8, Base64
    # Verified 100.00% on 826/826 SMS_PwdUpdDtl_Mst rows & 10,667/10,667 SMS_Student_Mst rows.
    _DES_KEY_24 = bytes([1, 2, 3, 4, 5, 6, 7, 8]) * 3
    _DES_IV_8 = bytes([8, 7, 6, 5, 4, 3, 2, 1])

    @staticmethod
    def encrypt_password(plain_text):
        """Encrypt student password using exact live HAU IUMS DES-CBC algorithm."""
        if not plain_text:
            return ''
        text = str(plain_text)
        if not Cipher or not _TripleDES:
            return text
        raw = text.encode('utf-8')
        pad_len = 8 - (len(raw) % 8)
        padded = raw + bytes([pad_len] * pad_len)
        encryptor = Cipher(_TripleDES(StudentModel._DES_KEY_24), modes.CBC(StudentModel._DES_IV_8), backend=default_backend()).encryptor()
        ct = encryptor.update(padded) + encryptor.finalize()
        return base64.b64encode(ct).decode('ascii')

    @staticmethod
    def _decrypt_des_iums(ciphertext_b64):
        """Decrypt student password using exact live HAU IUMS DES-CBC algorithm."""
        if not Cipher or not _TripleDES or not ciphertext_b64:
            return None
        try:
            raw = base64.b64decode(ciphertext_b64.strip(), validate=True)
            if not raw or (len(raw) % 8 != 0):
                return None
            decryptor = Cipher(_TripleDES(StudentModel._DES_KEY_24), modes.CBC(StudentModel._DES_IV_8), backend=default_backend()).decryptor()
            pt = decryptor.update(raw) + decryptor.finalize()
            pad_len = pt[-1]
            if not (1 <= pad_len <= 8 and pt.endswith(bytes([pad_len]) * pad_len)):
                return None
            plain = pt[:-pad_len].decode('utf-8')
            if plain and all(32 <= ord(ch) < 127 for ch in plain):
                return plain
        except Exception:
            return None
        return None

    @staticmethod
    def update_student_password(enrollment_no, new_password, updated_by='Admin'):
        en = (enrollment_no or '').strip()
        pwd = (new_password or '').strip()
        if not en or not pwd:
            return False, 'Enrollment No. and New Password are required.'
        stu = DB.fetch_one(
            "SELECT TOP 1 pk_sid, fullname, enrollmentno, AdmissionNo FROM SMS_Student_Mst "
            "WHERE UPPER(LTRIM(RTRIM(ISNULL(enrollmentno, '')))) = UPPER(?) "
            "   OR UPPER(LTRIM(RTRIM(ISNULL(AdmissionNo, '')))) = UPPER(?)",
            [en, en],
        )
        if not stu:
            return False, f'Student not found for Enrollment No.: {en}'
        enc_pwd = StudentModel.encrypt_password(pwd)
        DB.execute("UPDATE SMS_Student_Mst SET Password = ? WHERE pk_sid = ?", [enc_pwd, stu['pk_sid']])
        try:
            DB.execute(
                "INSERT INTO SMS_PwdUpdDtl_Mst (Fk_sid, Fullname, Password, Updated_by, lastupdated, EnrollmentNo, encryptedpassword) "
                "VALUES (?, ?, ?, ?, CAST(GETDATE() AS DATE), ?, ?)",
                [stu['pk_sid'], (stu.get('fullname') or '')[:100], pwd[:50], str(updated_by or 'Admin')[:50], stu.get('enrollmentno') or en, enc_pwd[:100]],
            )
        except Exception:
            pass
        return True, f"Password updated successfully for {stu.get('fullname') or en}!"

    @staticmethod
    def get_back_courses(enrollment_no):
        en = (enrollment_no or '').strip()
        if not en:
            return []
        return DB.fetch_all("""
            SELECT B.b_id, B.RollNo, B.course_id, B.Sem, B.Currentsem,
                   ISNULL(C.coursecode, '') AS coursecode,
                   ISNULL(C.coursename, '') AS coursename,
                   ISNULL(S.semester_roman, '') AS semester_roman,
                   CONVERT(VARCHAR(10), B.Date, 103) AS entry_date,
                   ISNULL(B.ExamType, 'Back') AS ExamType
            FROM Sms_backdetails_mst B
            LEFT JOIN SMS_Course_Mst C ON B.course_id = C.pk_courseid
            LEFT JOIN SMS_Semester_Mst S ON B.Sem = S.pk_semesterid
            WHERE UPPER(LTRIM(RTRIM(ISNULL(B.RollNo, '')))) = UPPER(?)
            ORDER BY B.b_id DESC
        """, [en])

    @staticmethod
    def delete_back_course(b_id):
        if not b_id:
            return False
        DB.execute("DELETE FROM Sms_backdetails_mst WHERE b_id = ?", [b_id])
        return True

    @staticmethod
    def save_back_course(enrollment_no, course_id, semester_id):
        en = (enrollment_no or '').strip()
        if not en or not course_id:
            return False, 'Enrollment No. and Course are required.'
        stu = DB.fetch_one(
            "SELECT TOP 1 pk_sid, enrollmentno, fk_degreeid, fk_curr_session, fk_adm_session FROM SMS_Student_Mst "
            "WHERE UPPER(LTRIM(RTRIM(ISNULL(enrollmentno, '')))) = UPPER(?) "
            "   OR UPPER(LTRIM(RTRIM(ISNULL(AdmissionNo, '')))) = UPPER(?)",
            [en, en],
        )
        if not stu:
            return False, f'Student not found for Enrollment No.: {en}'
        sem_val = int(semester_id) if semester_id and str(semester_id).isdigit() else None
        DB.execute(
            "INSERT INTO Sms_backdetails_mst (course_id, Sem, Currentsem, Degreeid, Date, RollNo, Session_id, ExamType) "
            "VALUES (?, ?, ?, ?, CAST(GETDATE() AS DATE), ?, ?, 'Back')",
            [int(course_id), sem_val, sem_val, stu.get('fk_degreeid'), stu.get('enrollmentno') or en, stu.get('fk_curr_session') or stu.get('fk_adm_session')],
        )
        return True, 'Back course entry saved successfully!'

    @staticmethod
    def _discover_legacy_keys():
        if StudentModel._legacy_keys_cache is not None:
            return StudentModel._legacy_keys_cache

        keys = []
        # Env-provided keys first.
        key_single = os.getenv('LEGACY_STUDENT_PWD_KEY', '').strip()
        if key_single:
            keys.append(key_single)
        key_list = os.getenv('LEGACY_STUDENT_PWD_KEYS', '').strip()
        if key_list:
            keys.extend([k.strip() for k in key_list.split(',') if k.strip()])

        # Discover candidate key values from DB metadata (dynamic).
        try:
            meta = DB.fetch_all("""
                SELECT TABLE_NAME, COLUMN_NAME
                FROM INFORMATION_SCHEMA.COLUMNS
                WHERE DATA_TYPE IN ('varchar','nvarchar','char','nchar')
                  AND (
                    LOWER(COLUMN_NAME) LIKE '%key%'
                    OR LOWER(COLUMN_NAME) LIKE '%secret%'
                    OR LOWER(COLUMN_NAME) LIKE '%encrypt%'
                    OR LOWER(COLUMN_NAME) LIKE '%crypto%'
                  )
            """)
            for m in meta:
                table = m.get('TABLE_NAME')
                col = m.get('COLUMN_NAME')
                if not table or not col:
                    continue
                try:
                    rows = DB.fetch_all(
                        f"SELECT TOP 25 [{col}] AS val FROM [{table}] "
                        f"WHERE [{col}] IS NOT NULL AND LTRIM(RTRIM(CAST([{col}] AS varchar(200)))) <> ''"
                    )
                    for r in rows:
                        v = str(r.get('val') or '').strip()
                        if 1 <= len(v) <= 64:
                            keys.append(v)
                except Exception:
                    continue
        except Exception:
            pass

        # Common defaults as last resort.
        keys.extend(['HAU', 'CCS', 'LUVAS', 'ERP', 'ADMIN'])

        # De-duplicate preserving order.
        seen = set()
        out = []
        for k in keys:
            if k and k not in seen:
                seen.add(k)
                out.append(k)
        StudentModel._legacy_keys_cache = out
        return out

    @staticmethod
    def _get_plain_from_password_history(encrypted_text, enrollment_no=None):
        """
        Dynamic fallback for legacy data: resolves plaintext from historical
        password update table when direct decrypt is not possible.
        """
        if not encrypted_text and not enrollment_no:
            return None

        cols = StudentModel._get_pwd_history_columns()
        if not cols:
            return None

        plain_candidates = [c for c in cols if ('pass' in c and 'encrypt' not in c) or c in ('plain_text', 'plaintext')]
        enc_candidates = [c for c in cols if ('encrypt' in c and 'pass' in c) or c in ('encryptedpassword', 'encpassword')]
        if not plain_candidates:
            return None
        order_col = StudentModel._best_order_column(cols)
        order_sql = f" ORDER BY [{order_col}] DESC" if order_col else ""

        # 1) Fast path: match by encrypted value directly.
        if encrypted_text and enc_candidates:
            for enc_col in enc_candidates:
                for plain_col in plain_candidates:
                    try:
                        sql = f"""
                            SELECT TOP 1 [{plain_col}] AS plain_val
                            FROM SMS_PwdUpdDtl_Mst
                            WHERE LTRIM(RTRIM([{enc_col}])) = ?
                              AND [{plain_col}] IS NOT NULL
                              AND LTRIM(RTRIM([{plain_col}])) <> ''
                            {order_sql}
                        """
                        row = DB.fetch_one(sql, [encrypted_text.strip()])
                        if row and row.get('plain_val'):
                            candidate = str(row['plain_val']).strip()
                            if StudentModel._is_plausible_password(candidate):
                                return candidate
                    except Exception:
                        pass

        if not enrollment_no:
            return None
        enrollment_no = enrollment_no.strip()

        # 2) If table stores enrollment/admission directly.
        direct_id_cols = [c for c in ['enrollmentno', 'admissionno', 'loginname'] if c in cols]
        for c in direct_id_cols:
            for plain_col in plain_candidates:
                try:
                    sql = f"""
                        SELECT TOP 1 [{plain_col}] AS plain_val
                        FROM SMS_PwdUpdDtl_Mst
                        WHERE LTRIM(RTRIM([{c}])) = ?
                          AND [{plain_col}] IS NOT NULL
                          AND LTRIM(RTRIM([{plain_col}])) <> ''
                        {order_sql}
                    """
                    row = DB.fetch_one(sql, [enrollment_no])
                    if row and row.get('plain_val'):
                        candidate = str(row['plain_val']).strip()
                        if StudentModel._is_plausible_password(candidate):
                            return candidate
                except Exception:
                    pass

        # 3) If table stores student id, join via SMS_Student_Mst.
        sid_cols = [c for c in ['fk_sid', 'sid', 'pk_sid', 'fk_stuid'] if c in cols]
        for sid_col in sid_cols:
            for plain_col in plain_candidates:
                try:
                    sql = f"""
                        SELECT TOP 1 H.[{plain_col}] AS plain_val
                        FROM SMS_PwdUpdDtl_Mst H
                        INNER JOIN SMS_Student_Mst S
                            ON S.pk_sid = H.[{sid_col}]
                        WHERE (LTRIM(RTRIM(S.enrollmentno)) = ?
                           OR LTRIM(RTRIM(S.AdmissionNo)) = ?)
                          AND H.[{plain_col}] IS NOT NULL
                        {order_sql.replace('[', 'H.[')}
                    """
                    row = DB.fetch_one(sql, [enrollment_no, enrollment_no])
                    if row and row.get('plain_val'):
                        candidate = str(row['plain_val']).strip()
                        if StudentModel._is_plausible_password(candidate):
                            return candidate
                except Exception:
                    pass

        # 4) If table stores UM user id, join via UM_Users_Mst.loginname.
        user_id_cols = [c for c in ['fk_userid', 'userid', 'pk_userid'] if c in cols]
        for user_col in user_id_cols:
            for plain_col in plain_candidates:
                try:
                    sql = f"""
                        SELECT TOP 1 H.[{plain_col}] AS plain_val
                        FROM SMS_PwdUpdDtl_Mst H
                        INNER JOIN UM_Users_Mst U
                            ON U.pk_userId = H.[{user_col}]
                        WHERE LTRIM(RTRIM(U.loginname)) = ?
                          AND H.[{plain_col}] IS NOT NULL
                        {order_sql.replace('[', 'H.[')}
                    """
                    row = DB.fetch_one(sql, [enrollment_no])
                    if row and row.get('plain_val'):
                        candidate = str(row['plain_val']).strip()
                        if StudentModel._is_plausible_password(candidate):
                            return candidate
                except Exception:
                    pass

        return None

    @staticmethod
    def save_student(data):
        # Full logic to save to SMS_Student_Mst and related tables
        pk_sid = data.get('pk_sid')
        if pk_sid:
            return StudentModel.update_student(pk_sid, data)

        def _int(v, default=None):
            try:
                s = str(v).strip() if v is not None else ''
                return int(s) if s and s != '0' else default
            except (ValueError, TypeError):
                return default

        def _str(v):
            s = str(v).strip() if v is not None else ''
            return s if s else None

        def _date(v):
            s = str(v).strip() if v is not None else ''
            if not s:
                return None
            from datetime import datetime as _dt
            for fmt in ('%d/%m/%Y', '%Y-%m-%d', '%d-%m-%Y'):
                try:
                    return _dt.strptime(s[:10], fmt).strftime('%Y-%m-%d')
                except ValueError:
                    continue
            return s

        try:
            salutation_id = _int(data.get('salutation_id'), 1)
            adm_session = _int(data.get('session_id')) or InfrastructureModel.get_current_session_id()
            curr_session = _int(data.get('curr_session_id')) or adm_session
            degree_id = _int(data.get('degree_id'))
            semester_id = _int(data.get('semester_id'))
            cycle_id = None
            if degree_id and semester_id:
                crow = DB.fetch_one(
                    "SELECT TOP 1 pk_degreecycleid FROM SMS_DegreeCycle_Mst WHERE fk_degreeid = ? AND fk_semesterid = ?",
                    [degree_id, semester_id]
                )
                cycle_id = crow['pk_degreecycleid'] if crow else None

            dob_iso = _date(data.get('dob'))
            default_enc_pwd = None
            if dob_iso and len(dob_iso) == 10 and dob_iso[4] == '-':
                default_enc_pwd = StudentModel.encrypt_password(f"{dob_iso[8:10]}/{dob_iso[5:7]}/{dob_iso[0:4]}")

            sql = """INSERT INTO SMS_Student_Mst (
                     fk_salutationid, fullname, mname, fname, Sname, Mnamehindi, Fnamehindi,
                     fk_collegeid, fk_adm_session, fk_curr_session, AdmissionNo, fk_degreeid,
                     fk_degreecycleidadm, fk_degreecycleidcurrent, fk_branchid, gender, dob,
                     fk_rankid, ranknumber, fk_nid, fk_stateid, fk_religionid, fk_districid,
                     fk_catid, fk_seattypeid, s_emailid, phoneno, p_emailid, p_phoneno,
                     passportno, PassportIssuePlace, PassportExpirydate, date_of_adm,
                     birthplace, reportdate, isPhysicalHandicapped, SpotAddmission, isFeeNotExempt,
                     IsResidency, Remarks, MaritalStatus, AdharNo, Lateral_Entry, USID, B_Group,
                     bankname, bankaccountnumber, IFSCcode, paddress, postaladdress, Password, InsertDate)
                     OUTPUT INSERTED.pk_sid
                     VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, GETDATE())"""
            params = [
                salutation_id,
                _str(data.get('fullname')), _str(data.get('mname')), _str(data.get('fname')),
                _str(data.get('fullname_hindi')), _str(data.get('mname_hindi')), _str(data.get('fname_hindi')),
                _int(data.get('college_id')), adm_session, curr_session,
                _str(data.get('admission_no')), degree_id, cycle_id, cycle_id,
                _int(data.get('branch_id')), _str(data.get('gender')), dob_iso,
                _int(data.get('rank_id')), _str(data.get('rank_no')),
                _int(data.get('nid')), _int(data.get('state_id')), _int(data.get('religion_id')),
                _int(data.get('district_id')), _int(data.get('cat_id')), _int(data.get('seat_type_id')),
                _str(data.get('email')), _str(data.get('mobile')),
                _str(data.get('p_email')), _str(data.get('p_mobile')),
                _str(data.get('passport_no')), _str(data.get('passport_place')),
                _date(data.get('passport_expiry')), _date(data.get('doa')),
                _str(data.get('birth_place')), _date(data.get('report_date')),
                1 if data.get('is_ph') else 0, 1 if data.get('is_spot') else 0,
                0 if str(data.get('fee_exempted')) == '1' else 1,
                1 if data.get('is_domicile') else 0,
                _str(data.get('remarks')), _str(data.get('marital_status')), _str(data.get('aadhaar_no')),
                1 if data.get('is_lateral') else 0, _str(data.get('usid')), _str(data.get('blood_group')),
                _str(data.get('bank_name')), _str(data.get('bank_ac')), _str(data.get('bank_ifsc')),
                _str(data.get('p_address')), _str(data.get('postal_address')), default_enc_pwd
            ]
            conn = DB.get_connection()
            cur = conn.cursor()
            try:
                cur.execute(sql, params)
                row = cur.fetchone()
                conn.commit()
                return int(row[0]) if row else True
            finally:
                conn.close()
        except Exception as e:
            print(f"Error saving student: {e}")
            return str(e)

    @staticmethod
    def get_student_lookups():
        sorted_certs = DB.fetch_all("""
            SELECT MIN(pk_certificateid) AS id,
                   LTRIM(RTRIM(certificatename)) AS name,
                   MAX(CAST(ISNULL(isrequired, 0) AS INT)) AS required
            FROM SMS_Certificate_Mst
            WHERE ISNULL(LTRIM(RTRIM(certificatename)), '') <> ''
            GROUP BY LTRIM(RTRIM(certificatename))
            ORDER BY LTRIM(RTRIM(certificatename)) ASC
        """)
        colleges = DB.fetch_all("""
            SELECT pk_collegeid AS id,
                   LTRIM(RTRIM(collegename)) + CASE WHEN ISNULL(LTRIM(RTRIM(collegecode)), '') <> ''
                        THEN ' ( ' + LTRIM(RTRIM(collegecode)) + ' )' ELSE '' END AS name
            FROM SMS_College_Mst ORDER BY collegename ASC
        """)

        return {
            'salutations': DB.fetch_all("SELECT pk_salutationid as id, salutation as name FROM SMS_Salutation_Mst ORDER BY pk_salutationid"),
            'occupations': DB.fetch_all("SELECT PK_occuid as id, Discription as name FROM SMS_Occupation_MST ORDER BY Discription"),
            'qualifications': DB.fetch_all("SELECT Pk_EduQuaid as id, Discription as name FROM SMS_EducationalQualification_MST ORDER BY displayorder"),
            'religions': DB.fetch_all("SELECT pk_religionid as id, religiontype as name FROM Religion_Mst ORDER BY religiontype"),
            'nationalities': DB.fetch_all("SELECT pk_nid as id, nationality as name FROM SMS_Nationality_Mst ORDER BY nationality"),
            'categories': DB.fetch_all("SELECT pk_catid as id, category as name FROM SMS_Category_Mst ORDER BY category"),
            'states': DB.fetch_all("SELECT pk_StateID as id, Description as name FROM Common_State_mst ORDER BY Description"),
            'districts': DB.fetch_all("SELECT pk_districid as id, Description as name FROM distric_mst ORDER BY Description"),
            'colleges': colleges,
            'degrees': AcademicsModel.get_all_degrees(),
            'sessions': InfrastructureModel.get_sessions(),
            'exams': DB.fetch_all("SELECT ID as id, description as name FROM SMS_Stu_qualification ORDER BY ID"),
            'boards': DB.fetch_all("SELECT pk_boardid as id, boardname as name FROM SMS_Board_Mst ORDER BY boardname"),
            'edu_types': DB.fetch_all("SELECT pk_Edutypeid as id, Description as name FROM SMS_educationtype_mst ORDER BY Description"),
            'grades': [{'id': 'A', 'name': 'A'}, {'id': 'B', 'name': 'B'}, {'id': 'C', 'name': 'C'}, {'id': 'D', 'name': 'D'}, {'id': 'F', 'name': 'F'}],
            'course_types': DB.fetch_all("SELECT pk_coursetypeid as id, coursetype as name FROM SMS_CourseType_Mst ORDER BY coursetype"),
            'courses': DB.fetch_all("SELECT pk_courseid as id, coursecode + ' - ' + coursename as name, coursecode, coursename FROM SMS_Course_Mst ORDER BY coursecode"),
            'ranks': DB.fetch_all("SELECT pk_rankid as id, Rankname as name FROM SMS_RankMst ORDER BY Rankname"),
            'branches': AcademicsModel.get_branches(),
            'seat_types': DB.fetch_all("SELECT pk_seatypeid as id, seatype as name FROM SMS_SeatType_Mst ORDER BY seatype"),
            'semesters': InfrastructureModel.get_all_semesters(),
            'years': AcademicsModel.get_degree_years(),
            'certificates': sorted_certs
        }

    @staticmethod
    def update_student(sid, data):
        def _int(v):
            try:
                v = str(v).strip() if v is not None else ''
                return int(v) if v and v != '0' else None
            except (ValueError, TypeError):
                return None

        def _str(v):
            s = str(v).strip() if v is not None else ''
            return s if s else None

        def _date(v):
            s = str(v).strip() if v is not None else ''
            if not s:
                return None
            from datetime import datetime as _dt
            for fmt in ('%d/%m/%Y', '%Y-%m-%d', '%d-%m-%Y'):
                try:
                    return _dt.strptime(s[:10], fmt).strftime('%Y-%m-%d')
                except ValueError:
                    continue
            return s

        try:
            degree_id = _int(data.get('degree_id'))
            semester_id = _int(data.get('semester_id'))
            cycle_clause = ""
            extra_params = []
            if degree_id and semester_id:
                crow = DB.fetch_one(
                    "SELECT TOP 1 pk_degreecycleid FROM SMS_DegreeCycle_Mst WHERE fk_degreeid = ? AND fk_semesterid = ?",
                    [degree_id, semester_id]
                )
                if crow:
                    cycle_clause = ", fk_degreecycleidcurrent=?"
                    extra_params.append(crow['pk_degreecycleid'])
            curr_sess = _int(data.get('curr_session_id'))
            if curr_sess:
                cycle_clause += ", fk_curr_session=?"
                extra_params.append(curr_sess)

            sql = f"""UPDATE SMS_Student_Mst SET
                     fk_salutationid=?, fullname=?, mname=?, fname=?, Sname=?, Mnamehindi=?, Fnamehindi=?,
                     fk_collegeid=?, fk_adm_session=?, fk_degreeid=?, fk_branchid=?,
                     gender=?, dob=?, fk_rankid=?, ranknumber=?, fk_nid=?, fk_stateid=?, fk_religionid=?,
                     fk_districid=?, fk_catid=?, fk_seattypeid=?, s_emailid=?, phoneno=?, p_emailid=?, p_phoneno=?,
                     passportno=?, PassportIssuePlace=?, PassportExpirydate=?, date_of_adm=?, birthplace=?,
                     reportdate=?, isPhysicalHandicapped=?, SpotAddmission=?, isFeeNotExempt=?, IsResidency=?,
                     Remarks=?, MaritalStatus=?, AdharNo=?, Lateral_Entry=?, USID=?, B_Group=?, bankname=?,
                     bankaccountnumber=?, IFSCcode=?, paddress=?, postaladdress=?, last_updated_date=GETDATE(){cycle_clause}
                     WHERE pk_sid=?"""
            params = [
                _int(data.get('salutation_id')) or 1,
                _str(data.get('fullname')), _str(data.get('mname')), _str(data.get('fname')),
                _str(data.get('fullname_hindi')), _str(data.get('mname_hindi')), _str(data.get('fname_hindi')),
                _int(data.get('college_id')), _int(data.get('session_id')),
                degree_id, _int(data.get('branch_id')),
                _str(data.get('gender')), _date(data.get('dob')),
                _int(data.get('rank_id')), _str(data.get('rank_no')),
                _int(data.get('nid')), _int(data.get('state_id')), _int(data.get('religion_id')),
                _int(data.get('district_id')), _int(data.get('cat_id')), _int(data.get('seat_type_id')),
                _str(data.get('email')), _str(data.get('mobile')),
                _str(data.get('p_email')), _str(data.get('p_mobile')),
                _str(data.get('passport_no')), _str(data.get('passport_place')),
                _date(data.get('passport_expiry')), _date(data.get('doa')),
                _str(data.get('birth_place')), _date(data.get('report_date')),
                1 if data.get('is_ph') else 0, 1 if data.get('is_spot') else 0,
                0 if str(data.get('fee_exempted')) == '1' else 1,
                1 if data.get('is_domicile') else 0,
                _str(data.get('remarks')), _str(data.get('marital_status')), _str(data.get('aadhaar_no')),
                1 if data.get('is_lateral') else 0, _str(data.get('usid')), _str(data.get('blood_group')),
                _str(data.get('bank_name')), _str(data.get('bank_ac')), _str(data.get('bank_ifsc')),
                _str(data.get('p_address')), _str(data.get('postal_address'))
            ] + extra_params + [sid]
            return DB.execute(sql, params)
        except Exception as e:
            print(f"Error updating student: {e}")
            return str(e)

    @staticmethod
    def save_registration_cancel(sid, data, user_id=None):
        is_cancel = 1 if data.get('is_reg_cancelled') else 0
        cancel_sess = int(data['cancel_session_id']) if str(data.get('cancel_session_id') or '').isdigit() else None
        cancel_sem = int(data['cancel_semester_id']) if str(data.get('cancel_semester_id') or '').isdigit() else None
        remarks = (data.get('cancel_remarks') or '').strip()
        return DB.execute("""
            UPDATE SMS_Student_Mst
            SET IsRegCancel = ?, RegCancelSession = ?, RegCancelSemester = ?,
                Remarks_For_RegCancel = ?, reg_cancel_by = ?, last_updated_date = GETDATE()
            WHERE pk_sid = ?
        """, [is_cancel, cancel_sess, cancel_sem, remarks, str(user_id or ''), sid])

    @staticmethod
    def save_student_photo_signature(sid, photo_bytes=None, photo_ct=None, photo_fn=None,
                                     sign_bytes=None, sign_ct=None, sign_fn=None):
        sets, params = [], []
        if photo_bytes is not None:
            sets.extend(["photoimage = ?", "photobind = ?", "contenttype_p = ?", "filename_p = ?"])
            params.extend([photo_bytes, photo_bytes, photo_ct or 'image/jpeg', photo_fn or 'photo.jpg'])
        if sign_bytes is not None:
            sets.extend(["imgattach_s = ?", "contenttype_s = ?", "filename_s = ?"])
            params.extend([sign_bytes, sign_ct or 'image/jpeg', sign_fn or 'sign.jpg'])
        if not sets:
            return True
        params.append(sid)
        return DB.execute(f"UPDATE SMS_Student_Mst SET {', '.join(sets)}, last_updated_date = GETDATE() WHERE pk_sid = ?", params)

    @staticmethod
    def delete_student(sid):
        # Safe delete only when student has no dependent course allocations/marks
        alloc_cnt = DB.fetch_scalar("SELECT COUNT(*) FROM SMS_StuCourseAllocation WHERE fk_sturegid = ?", [sid]) or 0
        if alloc_cnt > 0:
            return False, f"Cannot delete student: {alloc_cnt} course allocation record(s) exist."
        DB.execute("DELETE FROM SMS_Stu_Quali_Dtl WHERE fk_sid = ?", [sid])
        DB.execute("DELETE FROM Sms_StudentCertificateUpload_Dtl WHERE fk_sid = ?", [sid])
        DB.execute("DELETE FROM SMS_Student_Mst WHERE pk_sid = ?", [sid])
        return True, "Student deleted successfully!"

    @staticmethod
    def get_last_student_entry():
        return DB.fetch_one("""
            SELECT TOP 1 S.fk_collegeid, S.fk_adm_session, S.fk_curr_session, S.fk_degreeid,
                   S.fk_branchid, S.fk_nid, S.fk_stateid, S.fk_religionid, S.fk_districid,
                   S.fk_catid, S.fk_seattypeid, S.fk_rankid, S.date_of_adm, S.reportdate,
                   DC.fk_semesterid AS curr_semester_id, DC.fk_degreeyearid AS curr_year_id
            FROM SMS_Student_Mst S
            LEFT JOIN SMS_DegreeCycle_Mst DC ON S.fk_degreecycleidcurrent = DC.pk_degreecycleid
            ORDER BY S.pk_sid DESC
        """)

    @staticmethod
    def get_students_by_filter(filters):
        sql = """
            SELECT S.pk_sid, S.fullname, S.AdmissionNo, S.enrollmentno,
                   C.collegename, D.degreename, SM.semester_roman,
                   B.Branchname as branchname, ST.seatype, CAT.category,
                   CASE WHEN S.IsRegCancel = 1 THEN 'Cancelled' ELSE 'Registered' END as reg_status,
                   SES.sessionname as adm_session_name
            FROM SMS_Student_Mst S
            LEFT JOIN SMS_College_Mst C ON S.fk_collegeid = C.pk_collegeid
            LEFT JOIN SMS_Degree_Mst D ON S.fk_degreeid = D.pk_degreeid
            LEFT JOIN SMS_DegreeCycle_Mst DC ON S.fk_degreecycleidcurrent = DC.pk_degreecycleid
            LEFT JOIN SMS_Semester_Mst SM ON DC.fk_semesterid = SM.pk_semesterid
            LEFT JOIN SMS_BranchMst B ON S.fk_branchid = B.Pk_BranchId
            LEFT JOIN SMS_SeatType_Mst ST ON S.fk_seattypeid = ST.pk_seatypeid
            LEFT JOIN SMS_Category_Mst CAT ON S.fk_catid = CAT.pk_catid
            LEFT JOIN SMS_AcademicSession_Mst SES ON S.fk_adm_session = SES.pk_sessionid
            WHERE 1=1
        """
        params = []
        if filters.get('name'):
            sql += " AND S.fullname LIKE ?"
            params.append('%' + filters['name'] + '%')
        if filters.get('gender'):
            sql += " AND S.gender = ?"
            params.append(filters['gender'])
        if filters.get('college_id'):
            sql += " AND S.fk_collegeid = ?"
            params.append(filters['college_id'])
        if filters.get('session_id'):
            sql += " AND S.fk_adm_session = ?"
            params.append(filters['session_id'])
        if filters.get('degree_id'):
            sql += " AND S.fk_degreeid = ?"
            params.append(filters['degree_id'])
        if filters.get('semester_id'):
            sql += " AND DC.fk_semesterid = ?"
            params.append(filters['semester_id'])
        if filters.get('branch_id'):
            sql += " AND S.fk_branchid = ?"
            params.append(filters['branch_id'])
        if filters.get('seat_type_id'):
            sql += " AND S.fk_seattypeid = ?"
            params.append(filters['seat_type_id'])
        if filters.get('cat_id'):
            sql += " AND S.fk_catid = ?"
            params.append(filters['cat_id'])
        if filters.get('admission_no'):
            sql += " AND (S.AdmissionNo LIKE ? OR S.enrollmentno LIKE ?)"
            params.extend(['%' + filters['admission_no'] + '%', '%' + filters['admission_no'] + '%'])
        if filters.get('reg_status') == 'cancelled':
            sql += " AND S.IsRegCancel = 1"
        elif filters.get('reg_status') == 'registered':
            sql += " AND (S.IsRegCancel = 0 OR S.IsRegCancel IS NULL)"

        sql += " ORDER BY S.fullname"
        return DB.fetch_all(sql, params)

    @staticmethod
    def get_student_personal_detail_report(filters):
        sql = """
            SELECT
                ISNULL(S.fullname, '') as fullname,
                ISNULL(S.fname, '') as fname,
                ISNULL(S.mname, '') as mname,
                ISNULL(S.gender, '') as gender,
                S.dob,
                ISNULL(S.phoneno, '') as phoneno,
                ISNULL(S.postaladdress, ISNULL(S.paddress, '')) as address,
                S.date_of_adm as DateOfAdmission,
                0 as is_resident,
                ISNULL(S.AdmissionNo, '') as AdmissionNo,
                ISNULL(S.enrollmentno, '') as enrollmentno,
                ISNULL(C.collegename, '') as collegename,
                ISNULL(D.degreename, '') as degreename,
                ISNULL(SM.semester_roman, '') as semester_roman,
                ISNULL(ST.seatype, '') as seatype,
                ISNULL(CAT.category, '') as category,
                ISNULL(SES.sessionname, '') as sessionname,
                ISNULL(EQ.Discription, '') as qual_exam,
                ISNULL(PA.Univ_Board, '') as board_university,
                ISNULL(B.Branchname, '') as specialization,
                CASE WHEN S.IsRegCancel = 1 THEN 'Cancelled' ELSE 'Registered' END as reg_status
            FROM SMS_Student_Mst S
            LEFT JOIN SMS_College_Mst C ON S.fk_collegeid = C.pk_collegeid
            LEFT JOIN SMS_Degree_Mst D ON S.fk_degreeid = D.pk_degreeid
            LEFT JOIN SMS_DegreeCycle_Mst DC ON S.fk_degreecycleidcurrent = DC.pk_degreecycleid
            LEFT JOIN SMS_Semester_Mst SM ON DC.fk_semesterid = SM.pk_semesterid
            LEFT JOIN SMS_SeatType_Mst ST ON S.fk_seattypeid = ST.pk_seatypeid
            LEFT JOIN SMS_Category_Mst CAT ON S.fk_catid = CAT.pk_catid
            LEFT JOIN SMS_AcademicSession_Mst SES ON S.fk_adm_session = SES.pk_sessionid
            LEFT JOIN SMS_BranchMst B ON S.fk_branchid = B.Pk_BranchId
            OUTER APPLY (
                SELECT TOP 1 fk_ExamId, Univ_Board
                FROM SMS_StudentPreAdmission_dtl
                WHERE FK_Sturegid = S.pk_sid
                ORDER BY (SELECT NULL)
            ) PA
            LEFT JOIN SMS_EducationalQualification_MST EQ ON PA.fk_ExamId = EQ.Pk_EduQuaid
            WHERE 1=1
        """
        params = []
        if filters.get('college_id') and str(filters['college_id']) != '0':
            sql += " AND S.fk_collegeid = ?"
            params.append(filters['college_id'])
        if filters.get('session_id') and str(filters['session_id']) != '0':
            sql += " AND S.fk_adm_session = ?"
            params.append(filters['session_id'])
        if filters.get('degree_id') and str(filters['degree_id']) != '0':
            sql += " AND S.fk_degreeid = ?"
            params.append(filters['degree_id'])
        if filters.get('semester_id') and str(filters['semester_id']) != '0':
            sql += " AND DC.fk_semesterid = ?"
            params.append(filters['semester_id'])
        if filters.get('branch_id') and str(filters['branch_id']) != '0':
            sql += " AND S.fk_branchid = ?"
            params.append(filters['branch_id'])
        rpt_type = str(filters.get('rpt_type', '1'))
        if rpt_type == '1':
            sql += " AND (S.IsRegCancel = 0 OR S.IsRegCancel IS NULL)"
        elif rpt_type == '2':
            sql += " AND S.IsRegCancel = 1"
        sql += " ORDER BY S.fullname"
        return DB.fetch_all(sql, params)

    @staticmethod
    def get_student_by_enrollment(enrollment_no):
        sql = "SELECT * FROM SMS_Student_Mst WHERE AdmissionNo = ? OR enrollmentno = ?"
        return DB.fetch_one(sql, [enrollment_no, enrollment_no])

    @staticmethod
    def _find_student_sid_by_enrollment(enrollment_no):
        en = (enrollment_no or '').strip()
        if not en:
            return None
        row = DB.fetch_one("""
            SELECT TOP 1 pk_sid, fullname, enrollmentno, AdmissionNo
            FROM SMS_Student_Mst
            WHERE UPPER(LTRIM(RTRIM(ISNULL(enrollmentno, '')))) = UPPER(?)
               OR UPPER(LTRIM(RTRIM(ISNULL(AdmissionNo, '')))) = UPPER(?)
               OR UPPER(LTRIM(RTRIM(ISNULL(manualRegno, '')))) = UPPER(?)
        """, [en, en, en])
        return row

    @staticmethod
    def unprocess_student(enrollment_no):
        """Unprocesses student registration/enrollment lock (isSubmit=0, isEnrollmentLocked=0)."""
        stu = StudentModel._find_student_sid_by_enrollment(enrollment_no)
        if not stu:
            return False
        DB.execute(
            "UPDATE SMS_Student_Mst SET isSubmit = 0, isEnrollmentLocked = 0 WHERE pk_sid = ?",
            [stu['pk_sid']]
        )
        return True

    @staticmethod
    def unlock_student_biodata(enrollment_no):
        """Sets Submitstatus = 0 in SMS_StuBioData_DTL for the student."""
        stu = StudentModel._find_student_sid_by_enrollment(enrollment_no)
        if not stu:
            return False
        DB.execute("UPDATE SMS_StuBioData_DTL SET Submitstatus = 0 WHERE fk_Sid = ?", [stu['pk_sid']])
        return True

    @staticmethod
    def update_card_entry_status(enrollment_no):
        """Marks CardEntrySubmit = 1 on SMS_Student_Mst for the student."""
        stu = StudentModel._find_student_sid_by_enrollment(enrollment_no)
        if not stu:
            return False
        DB.execute("UPDATE SMS_Student_Mst SET CardEntrySubmit = 1 WHERE pk_sid = ?", [stu['pk_sid']])
        return True

    @staticmethod
    def decrypt_password(encrypted_text):
        if not encrypted_text:
            return None

        encrypted_text = encrypted_text.strip()

        # 1. Primary: Exact live HAU IUMS DES-CBC decryption (100% match across all students)
        exact_plain = StudentModel._decrypt_des_iums(encrypted_text)
        if exact_plain is not None:
            return exact_plain

        # 2. Plaintext fallback for any unencrypted values
        if not StudentModel._looks_like_base64(encrypted_text):
            return encrypted_text

        # 3. Historical fallback
        hist_plain = StudentModel._get_plain_from_password_history(encrypted_text)
        if hist_plain:
            return hist_plain

        return None

    @staticmethod
    def get_student_password(enrollment_no):
        enrollment_no = (enrollment_no or '').strip()
        if not enrollment_no:
            return None

        # 1. Primary: SMS_Student_Mst (Student portal)
        sql_sms = """
            SELECT TOP 1 Password
            FROM SMS_Student_Mst
            WHERE UPPER(LTRIM(RTRIM(ISNULL(enrollmentno, '')))) = UPPER(?)
               OR UPPER(LTRIM(RTRIM(ISNULL(AdmissionNo, '')))) = UPPER(?)
               OR UPPER(LTRIM(RTRIM(ISNULL(manualRegno, '')))) = UPPER(?)
        """
        res_sms = DB.fetch_one(sql_sms, [enrollment_no, enrollment_no, enrollment_no])

        if res_sms and res_sms.get('Password'):
            enc = res_sms['Password']
            if isinstance(enc, (bytes, bytearray)):
                enc = enc.decode('utf-8', errors='ignore')
            enc = (enc or '').strip()
            plain = StudentModel.decrypt_password(enc)
            if plain:
                return plain
            hist_plain = StudentModel._get_plain_from_password_history(enc, enrollment_no)
            if hist_plain:
                return hist_plain

        # 2. Fallback: UM_Users_Mst (System users/Employee login)
        sql_um = """
            SELECT TOP 1 Plain_text
            FROM UM_Users_Mst
            WHERE UPPER(LTRIM(RTRIM(ISNULL(loginname, '')))) = UPPER(?)
        """
        res_um = DB.fetch_one(sql_um, [enrollment_no])
        if res_um and res_um.get('Plain_text'):
            return res_um['Plain_text']

        return None

    @staticmethod
    def get_student_all_details(sid):
        res = {}
        res['basic'] = DB.fetch_one("""
            SELECT S.*,
                   DC.fk_semesterid AS curr_semester_id,
                   DC.fk_degreeyearid AS curr_year_id
            FROM SMS_Student_Mst S
            LEFT JOIN SMS_DegreeCycle_Mst DC ON S.fk_degreecycleidcurrent = DC.pk_degreecycleid
            WHERE S.pk_sid = ?
        """, [sid])
        if not res['basic']: return None
        
        res['schooling'] = DB.fetch_all("SELECT * FROM SMS_stuSchooling_dtl WHERE FK_BDid = ?", [sid])
        res['preadmission'] = DB.fetch_all("SELECT * FROM SMS_StudentPreAdmission_dtl WHERE FK_Sturegid = ?", [sid])
        res['sports'] = DB.fetch_all("SELECT * FROM SMS_StudentSportsRecreation_dtl WHERE FK_Sturegid = ?", [sid])
        
        # Join with SMS_Course_Mst to get course name/code if not present in detail table
        res['ug_detail'] = DB.fetch_all("""
            SELECT U.*, 
                   ISNULL(U.coursename, C.coursename) as coursename,
                   ISNULL(U.coursecode, C.coursecode) as coursecode
            FROM SMS_UnderGradDetail_dtl U
            LEFT JOIN SMS_Course_Mst C ON U.fk_courseid = C.pk_courseid
            WHERE U.fk_sid = ?
        """, [sid])
        
        res['pg_detail'] = DB.fetch_all("""
            SELECT P.*, 
                   ISNULL(P.coursename, C.coursename) as coursename,
                   ISNULL(P.coursecode, C.coursecode) as coursecode
            FROM SMS_PostGrad_Dtl P
            LEFT JOIN SMS_Course_Mst C ON P.fk_courseid = C.pk_courseid
            WHERE P.fk_sid = ?
        """, [sid])
        return res

    @staticmethod
    def get_student_qualifications(sid):
        return DB.fetch_all("""
            SELECT pk_qdlid, fk_examid, ISNULL(examname, '') AS examname,
                   ISNULL(addofinst, '') AS addofinst,
                   ISNULL(Bord_Univ, '') AS Bord_Univ,
                   ISNULL(yearofpassing, '') AS yearofpassing,
                   ISNULL(enrollmentno, '') AS enrollmentno,
                   ISNULL(marks_s, '') AS marks_s,
                   percentage, ISNULL(subject, '') AS subject,
                   ISNULL(CGPA, '') AS CGPA
            FROM SMS_Stu_Quali_Dtl
            WHERE fk_sid = ?
            ORDER BY pk_qdlid
        """, [sid])

    @staticmethod
    def save_student_qualifications(sid, rows):
        """rows = list of dicts from form"""
        DB.execute("DELETE FROM SMS_Stu_Quali_Dtl WHERE fk_sid = ?", [sid])
        for r in rows:
            if not r.get('exam_id') and not r.get('exam_name') and not r.get('board') and not r.get('year'):
                continue
            exam_id = int(r['exam_id']) if str(r.get('exam_id') or '').isdigit() else None
            exam_name = (r.get('exam_name') or '').strip()
            if not exam_name and exam_id:
                erow = DB.fetch_one("SELECT description FROM SMS_Stu_qualification WHERE ID = ?", [exam_id])
                if erow and erow.get('description'):
                    exam_name = str(erow['description'])[:100]
            if not exam_name:
                exam_name = 'Qualification'
            add_inst = (r.get('addofinst') or '')[:100]
            per_val = None
            try:
                if str(r.get('per') or '').strip():
                    per_val = float(str(r.get('per')).strip())
            except ValueError:
                per_val = None
            DB.execute("""
                INSERT INTO SMS_Stu_Quali_Dtl
                    (fk_sid, examname, addofinst, fk_examid, Bord_Univ, yearofpassing, enrollmentno,
                     marks_s, percentage, subject, CGPA)
                VALUES (?,?,?,?,?,?,?,?,?,?,?)
            """, [
                sid,
                exam_name,
                add_inst,
                exam_id,
                (r.get('board') or '')[:150],
                (r.get('year') or '')[:10],
                (r.get('roll_no') or '')[:50],
                (r.get('max_marks') or r.get('cgpa') or None),
                per_val,
                (r.get('subjects') or '')[:250],
                (r.get('cgpa') or '')[:20],
            ])
        return True

    @staticmethod
    def get_student_certificates(sid):
        return DB.fetch_all("""
            SELECT U.Pk_StuCertId, U.OriginalFileName, U.UploadCertificateFileName,
                   U.IsVerified, U.fk_certificateId,
                   C.certificatename
            FROM Sms_StudentCertificateUpload_Dtl U
            LEFT JOIN SMS_Certificate_Mst C ON U.fk_certificateId = C.pk_certificateid
            WHERE U.fk_sid = ?
            ORDER BY U.Pk_StuCertId
        """, [sid])

    @staticmethod
    def get_achievement_approvals():
        return DB.fetch_all("""
            SELECT A.Pk_SsrId, A.FK_Sturegid, S.fullname, S.enrollmentno, S.AdmissionNo,
                   ISNULL(AT.ActivityName, ISNULL(A.OtherActivityTypeDtl, '')) AS activity_type,
                   ISNULL(A.Activity, '') AS activity,
                   ISNULL(P.prize, 'None') AS prize,
                   CASE WHEN ISNULL(A.apprv_status_dean, 0) = 1 THEN 'Approved' ELSE 'Pending' END AS approval_status,
                   ISNULL(A.apprv_status_dean, 0) AS is_approved
            FROM SMS_StudentSportsRecreation_dtl A
            INNER JOIN SMS_Student_Mst S ON A.FK_Sturegid = S.pk_sid
            LEFT JOIN SMS_ActivityType_Mst AT ON A.fk_activitytypeid = AT.pk_activitytypeid
            LEFT JOIN SMS_Prize_Mst P ON A.fk_prizeid = P.pk_prizeid
            ORDER BY A.Pk_SsrId ASC
        """)

    @staticmethod
    def update_achievement_approvals(all_ids, approved_ids):
        valid_ids = [int(rid) for rid in all_ids if str(rid).isdigit()]
        if not valid_ids:
            return False, 'warning', 'No achievement records available to submit.'
        approved_set = {int(x) for x in approved_ids if str(x).isdigit()}
        ph = ','.join(['?'] * len(valid_ids))
        existing_rows = DB.fetch_all(
            f"SELECT Pk_SsrId, ISNULL(apprv_status_dean, 0) AS st FROM SMS_StudentSportsRecreation_dtl WHERE Pk_SsrId IN ({ph})",
            valid_ids
        )
        if not existing_rows:
            return False, 'warning', 'No matching achievement records found.'
        existing_map = {int(r['Pk_SsrId']): int(r['st'] or 0) for r in existing_rows}
        newly_app = 0
        newly_unapp = 0
        already_app = 0
        for rid in valid_ids:
            if rid not in existing_map:
                continue
            want = 1 if rid in approved_set else 0
            cur = existing_map[rid]
            if want == 1 and cur == 1:
                already_app += 1
            elif want != cur:
                DB.execute("UPDATE SMS_StudentSportsRecreation_dtl SET apprv_status_dean = ? WHERE Pk_SsrId = ?", [want, rid])
                if want == 1:
                    newly_app += 1
                else:
                    newly_unapp += 1
        if newly_app == 0 and newly_unapp == 0:
            if already_app > 0:
                return False, 'warning', f'Selected {already_app} achievement record(s) are already approved — no changes made.'
            return False, 'warning', 'Please select at least one achievement record to approve.'
        parts = []
        if newly_app:
            parts.append(f'approved {newly_app}')
        if newly_unapp:
            parts.append(f'unapproved {newly_unapp}')
        extra = f' ({already_app} already approved)' if already_app else ''
        return True, 'success', f"Student Achievement approvals updated: {', '.join(parts)} record(s){extra}."

    @staticmethod
    def get_disciplinary_approvals():
        return DB.fetch_all("""
            SELECT D.pk_discid, D.fk_sturegid, S.fullname, S.enrollmentno, S.AdmissionNo,
                   ISNULL(D.ComplaintDetail, '') AS complaint_detail,
                   ISNULL(D.ReportedByAndDate, '') AS reported_by_date,
                   ISNULL(D.DisciplinaryActionTaken, '') AS action_taken,
                   CASE WHEN ISNULL(D.apprv_statusDis_dean, 0) = 1 THEN 'Approved' ELSE 'Pending' END AS approval_status,
                   ISNULL(D.apprv_statusDis_dean, 0) AS is_approved
            FROM SMS_StuDisciplinary_Dtl D
            INNER JOIN SMS_Student_Mst S ON D.fk_sturegid = S.pk_sid
            ORDER BY D.pk_discid ASC
        """)

    @staticmethod
    def update_disciplinary_approvals(all_ids, approved_ids):
        valid_ids = [int(rid) for rid in all_ids if str(rid).isdigit()]
        if not valid_ids:
            return False, 'warning', 'No disciplinary records available to submit.'
        approved_set = {int(x) for x in approved_ids if str(x).isdigit()}
        ph = ','.join(['?'] * len(valid_ids))
        existing_rows = DB.fetch_all(
            f"SELECT pk_discid, ISNULL(apprv_statusDis_dean, 0) AS st FROM SMS_StuDisciplinary_Dtl WHERE pk_discid IN ({ph})",
            valid_ids
        )
        if not existing_rows:
            return False, 'warning', 'No matching disciplinary records found.'
        existing_map = {int(r['pk_discid']): int(r['st'] or 0) for r in existing_rows}
        newly_app = 0
        newly_unapp = 0
        already_app = 0
        for rid in valid_ids:
            if rid not in existing_map:
                continue
            want = 1 if rid in approved_set else 0
            cur = existing_map[rid]
            if want == 1 and cur == 1:
                already_app += 1
            elif want != cur:
                DB.execute("UPDATE SMS_StuDisciplinary_Dtl SET apprv_statusDis_dean = ? WHERE pk_discid = ?", [want, rid])
                if want == 1:
                    newly_app += 1
                else:
                    newly_unapp += 1
        if newly_app == 0 and newly_unapp == 0:
            if already_app > 0:
                return False, 'warning', f'Selected {already_app} disciplinary record(s) are already approved — no changes made.'
            return False, 'warning', 'Please select at least one disciplinary record to approve.'
        parts = []
        if newly_app:
            parts.append(f'approved {newly_app}')
        if newly_unapp:
            parts.append(f'unapproved {newly_unapp}')
        extra = f' ({already_app} already approved)' if already_app else ''
        return True, 'success', f"Student Disciplinary approvals updated: {', '.join(parts)} record(s){extra}."

    @staticmethod
    def save_student_biodata(data, user_id):
        sid = data.get('pk_sid')
        if not sid: return False

        def _d(v):
            s = str(v).strip() if v is not None else ''
            if not s:
                return None
            from datetime import datetime as _dt
            for fmt in ('%d/%m/%Y', '%Y-%m-%d', '%d-%m-%Y'):
                try:
                    return _dt.strptime(s[:10], fmt).strftime('%Y-%m-%d')
                except ValueError:
                    continue
            return s

        # 1. Update SMS_Student_Mst
        basic_fields = {
            'fk_salutationid': data.get('salutation_id'),
            'fullname': data.get('fullname'),
            'dob': _d(data.get('dob')),
            'fname': data.get('fname'),
            'FatherDOB': _d(data.get('f_dob')),
            'FK_occuidF': data.get('f_occu_id') or None,
            'OccuAddressF': data.get('f_occu_addr'),
            'FK_EduQuaid': data.get('f_edu_id') or None,
            'mname': data.get('mname'),
            'MotherDOB': _d(data.get('m_dob')),
            'FK_occuidM': data.get('m_occu_id') or None,
            'OccuAddressM': data.get('m_occu_addr'),
            'FK_EduQuaidM': data.get('m_edu_id') or None,
            'FamilyAnnualIncome': data.get('family_income') or 0,
            'fk_collegeid': data.get('college_id'),
            'fk_degreeid': data.get('degree_id'),
            'fk_adm_session': data.get('session_id'),
            'fk_catid': data.get('cat_id'),
            'fk_religionid': data.get('rel_id'),
            'Cast': data.get('caste'),
            'AdharNo': data.get('aadhar_no'),
            'Telephoneno': data.get('tel_res'),
            'phoneno': data.get('ph_no'),
            'CorrPhoneno': data.get('stu_mobile'),
            'PContactMobileNo': data.get('parent_mobile'),
            's_emailid': data.get('email'),
            'PContactNoLandline': data.get('landline'),
            'postaladdress': data.get('postal_address'),
            'paddress': data.get('p_address'),
            'PAddressType': data.get('addr_type'),
            'CriminalCase': data.get('criminal', 'N'),
            'NoOfSiblingBro': data.get('sib_bro') or 0,
            'NoOfSiblingSis': data.get('sib_sis') or 0,
            'MembersInGovJob': data.get('gov_job') or 0,
            'IsBPL': data.get('bpl_apl'),
            'HaveLand': data.get('have_land', 'N'),
            'StartAgeSchooling': data.get('start_school') or None,
            'IsFamilyJoint': data.get('family_type'),
            'HouseDisc': data.get('house_type'),
            'Hobbies': data.get('hobbies'),
            'PerentMarriedDate': data.get('married_since') or None,
            'PetOwnedDisc': data.get('pets'),
            'WhyOptVS': data.get('why_vet'),
            'ParticipatioInsports': data.get('sports_part', 'N'),
            'HavePassport': data.get('have_passport', 'N'),
            'PassportDetails': data.get('passport_dtl'),
            'ReadNewsPaper': data.get('read_news', 'N'),
            'NewsPaperDtl': data.get('news_dtl'),
            'IsVisitedAbroad': data.get('travel_abroad', 'N'),
            'AbroadVisitDisc': data.get('abroad_dtl'),
            'IsStayingAbroad': data.get('relative_abroad', 'N'),
            'AbroadStayDetails': data.get('relative_dtl'),
            'DidCoaching': data.get('coaching', 'N'),
            'HavePCLaptop': data.get('pc_laptop', 'N'),
            'HaveNetconnection': data.get('net_conn', 'N'),
            'InternetSourse': data.get('net_lines'),
            'HaveVehicle': data.get('have_vehicle', 'N'),
            'VehicleDtl': data.get('vehicle_dtl'),
            'IsLandPossess': data.get('land_possess', 'N'),
            'IntendAfterDegree': data.get('intend'),
            'Updated_by': user_id,
            'last_updated_date': 'GETDATE()'
        }

        set_clause = ", ".join([f"{k}=?" for k in basic_fields.keys() if k != 'last_updated_date'])
        set_clause += ", last_updated_date=GETDATE()"
        params = [v for k, v in basic_fields.items() if k != 'last_updated_date']
        params.append(sid)
        
        DB.execute(f"UPDATE SMS_Student_Mst SET {set_clause} WHERE pk_sid=?", params)

        # 2. Update Schooling Details
        DB.execute("DELETE FROM SMS_stuSchooling_dtl WHERE FK_BDid=?", [sid])
        edu_types = data.getlist('edu_type_id[]')
        school_types = data.getlist('school_type[]')
        school_dtls = data.getlist('school_dtl[]')
        for i in range(len(edu_types)):
            if edu_types[i]:
                DB.execute("INSERT INTO SMS_stuSchooling_dtl (FK_BDid, fk_Edutypeid, fK_schooltypeid, details) VALUES (?, ?, ?, ?)",
                           [sid, edu_types[i], school_types[i], school_dtls[i]])

        # 3. Update UG Prep
        DB.execute("DELETE FROM SMS_UnderGradDetail_dtl WHERE fk_sid=?", [sid])
        ug_cids = data.getlist('ug_cid[]')
        ug_cnames = data.getlist('ug_cname[]')
        ug_ccodes = data.getlist('ug_ccode[]')
        ug_ctypes = data.getlist('ug_ctype[]')
        ug_ths = data.getlist('ug_th[]')
        ug_prs = data.getlist('ug_pr[]')
        ug_grades = data.getlist('ug_grade[]')
        ug_marks = data.getlist('ug_marks[]')
        for i in range(len(ug_cnames)):
            if ug_cnames[i]:
                DB.execute("INSERT INTO SMS_UnderGradDetail_dtl (fk_sid, fk_courseid, coursename, coursecode, fk_coursetypeid, crtheory, crpractical, isgrade, marks) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
                           [sid, ug_cids[i] or None, ug_cnames[i], ug_ccodes[i], ug_ctypes[i], ug_ths[i], ug_prs[i], ug_grades[i], ug_marks[i]])

        # 4. Update PG Prep
        DB.execute("DELETE FROM SMS_PostGrad_Dtl WHERE fk_sid=?", [sid])
        pg_cids = data.getlist('pg_cid[]')
        pg_cnames = data.getlist('pg_cname[]')
        pg_ccodes = data.getlist('pg_ccode[]')
        pg_ctypes = data.getlist('pg_ctype[]')
        pg_ths = data.getlist('pg_th[]')
        pg_prs = data.getlist('pg_pr[]')
        pg_grades = data.getlist('pg_grade[]')
        pg_marks = data.getlist('pg_marks[]')
        for i in range(len(pg_cnames)):
            if pg_cnames[i]:
                DB.execute("INSERT INTO SMS_PostGrad_Dtl (fk_sid, fk_courseid, coursename, coursecode, fk_coursetypeid, crtheory, crpractical, isgrade, marks) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
                           [sid, pg_cids[i] or None, pg_cnames[i], pg_ccodes[i], pg_ctypes[i], pg_ths[i], pg_prs[i], pg_grades[i], pg_marks[i]])

        # 5. Update PreAdmission
        DB.execute("DELETE FROM SMS_StudentPreAdmission_dtl WHERE FK_Sturegid=?", [sid])
        pre_exams = data.getlist('pre_exam[]')
        pre_univs = data.getlist('pre_univ[]')
        pre_years = data.getlist('pre_year[]')
        pre_rolls = data.getlist('pre_roll[]')
        pre_maxs = data.getlist('pre_max[]')
        pre_obts = data.getlist('pre_obt[]')
        pre_pers = data.getlist('pre_per[]')
        pre_subs = data.getlist('pre_sub[]')
        for i in range(len(pre_exams)):
            if pre_exams[i]:
                DB.execute("INSERT INTO SMS_StudentPreAdmission_dtl (FK_Sturegid, fk_ExamId, Univ_Board, Year, RollNo, MaxMarks, MarksObtained, Percentage, SubjectDetails) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
                           [sid, pre_exams[i], pre_univs[i], pre_years[i], pre_rolls[i], pre_maxs[i], pre_obts[i], pre_pers[i], pre_subs[i]])

        return True

class PgsCourseLimitModel:
    @staticmethod
    def get_limits(page=1, per_page=10, college_ids=None):
        offset = (page - 1) * per_page
        where = "WHERE 1=1"
        params = []
        if college_ids:
            placeholders = ",".join(["?"] * len(college_ids))
            where += f" AND L.fk_collegeid IN ({placeholders})"
            params.extend(college_ids)
        total = DB.fetch_scalar(f"SELECT COUNT(*) FROM SMS_Sessionwise_PGS_CourseLimit_Mst L {where}", params)
        query = f"""
            SELECT L.pk_PgsId, L.CourseCapacity, L.fk_classId,
                   ISNULL(C.collegename, 'Applicable to All') as collegename,
                   CO.coursecode, CO.coursename,
                   CASE WHEN L.fk_classId = 1 THEN 'Odd Semester'
                        WHEN L.fk_classId = 2 THEN 'Even Semester'
                        ELSE '' END as classname,
                   S.sessionname
            FROM SMS_Sessionwise_PGS_CourseLimit_Mst L
            LEFT JOIN SMS_College_Mst C ON L.fk_collegeid = C.pk_collegeid
            LEFT JOIN SMS_Course_Mst CO ON L.fk_courseId = CO.pk_courseid
            LEFT JOIN SMS_AcademicSession_Mst S ON L.fk_SessionId = S.pk_sessionid
            {where}
            ORDER BY CO.coursecode ASC, ISNULL(S.sessionorder, 9999) ASC, L.fk_classId ASC, L.pk_PgsId ASC
            OFFSET {offset} ROWS FETCH NEXT {per_page} ROWS ONLY
        """
        return DB.fetch_all(query, params), total

    @staticmethod
    def save_limit(data):
        # Data validation and prep
        college_id = data.get('college_id') or 0
        course_id = data.get('course_id')
        session_id = data.get('session_id')
        class_id = data.get('class_id') # 1=Odd, 2=Even
        capacity = data.get('capacity')
        user_id = data.get('user_id')

        if not all([course_id, session_id, class_id, capacity]):
            return False

        # Helper function for single upsert
        def upsert_single(col_id, crs_id, sess_id, cls_id, cap, uid):
            # Check if exists
            existing = DB.fetch_scalar("""
                SELECT pk_PgsId FROM SMS_Sessionwise_PGS_CourseLimit_Mst 
                WHERE fk_collegeid=? AND fk_courseId=? AND fk_SessionId=? AND fk_classId=?
            """, [col_id, crs_id, sess_id, cls_id])

            if existing:
                return DB.execute("""
                    UPDATE SMS_Sessionwise_PGS_CourseLimit_Mst 
                    SET CourseCapacity=?, UserId=?
                    WHERE pk_PgsId=?
                """, [cap, uid, existing])
            else:
                return DB.execute("""
                    INSERT INTO SMS_Sessionwise_PGS_CourseLimit_Mst 
                    (fk_collegeid, fk_courseId, fk_SessionId, fk_classId, CourseCapacity, Createdate, UserId) 
                    VALUES (?, ?, ?, ?, ?, GETDATE(), ?)
                """, [col_id, crs_id, sess_id, cls_id, cap, uid])

        if str(college_id) == '0':
            # Apply to ALL colleges
            colleges = DB.fetch_all("SELECT pk_collegeid FROM SMS_College_Mst")
            success = True
            for col in colleges:
                if not upsert_single(col['pk_collegeid'], course_id, session_id, class_id, capacity, user_id):
                    success = False
            return success
        else:
            # Single college
            return upsert_single(college_id, course_id, session_id, class_id, capacity, user_id)

    @staticmethod
    def get_limit_by_id(limit_id):
        return DB.fetch_one("""
            SELECT pk_PgsId, fk_collegeid, fk_courseId, fk_SessionId, fk_classId, CourseCapacity
            FROM SMS_Sessionwise_PGS_CourseLimit_Mst
            WHERE pk_PgsId = ?
        """, [limit_id])

    @staticmethod
    def delete_limit(limit_id):
        return DB.execute(
            "DELETE FROM SMS_Sessionwise_PGS_CourseLimit_Mst WHERE pk_PgsId = ?",
            [limit_id]
        )

class PaperUploadModel:
    @staticmethod
    def get_uploaded_papers(filters):
        # filters: college_id, session_id, degree_id, semester_id, course_id
        # We'll use a specific Page_Name or custom logic to identify these in Common_File_Upload
        # or assuming a table structure if it's missing from my scans
        sql = """
            SELECT U.*, C.coursecode, C.coursename
            FROM Common_File_Upload U
            INNER JOIN SMS_Course_Mst C ON U.fk_docid = CAST(C.pk_courseid AS VARCHAR)
            WHERE U.Page_Name = 'sms_prevpaper_upload.aspx'
        """
        params = []
        if filters.get('course_id'):
            sql += " AND C.pk_courseid = ?"
            params.append(filters['course_id'])
            
        return DB.fetch_all(sql, params)

    @staticmethod
    def save_paper(data, filename, user_id):
        course_id = data.get('course_id')
        sql = """
            INSERT INTO Common_File_Upload (fk_docid, Page_Type, uploadfileName, file_ext, FilePath, Date, Page_Name)
            VALUES (?, 'QuestionPaper', ?, 'pdf', ?, GETDATE(), 'sms_prevpaper_upload.aspx')
        """
        # FilePath simulation
        filepath = f"uploads/papers/{filename}"
        return DB.execute(sql, [course_id, filename, filepath])

class CounsellingModel:
    @staticmethod
    def _normalize_meeting_date(date_value):
        if date_value is None or date_value == "":
            return None
        if hasattr(date_value, "strftime"):
            return date_value

        if not isinstance(date_value, str):
            return date_value

        date_str = date_value.strip()
        if not date_str:
            return None

        for fmt in ("%Y-%m-%d", "%d/%m/%Y", "%d-%m-%Y"):
            try:
                return datetime.strptime(date_str, fmt).date()
            except ValueError:
                pass

        # Fall back to original value (e.g., DB expects a varchar date format).
        return date_str

    @staticmethod
    def get_meetings_paginated(search_term=None, page=1, per_page=10):
        offset = (page - 1) * per_page
        sql = """
            SELECT *,
                CONVERT(varchar(10),
                    COALESCE(
                        TRY_CONVERT(date, meetingdate, 103),  -- dd/mm/yyyy
                        TRY_CONVERT(date, meetingdate, 105),  -- dd-mm-yyyy
                        TRY_CONVERT(date, meetingdate)        -- 'Nov 23 2017 12:00AM' / ISO / datetime
                    ),
                23) AS meetingdate_iso
            FROM SMS_Acad_Counselling_Meeting
            WHERE 1=1
        """
        params = []
        if search_term:
            sql += " AND meetingname LIKE ?"
            params.append(f"%{search_term}%")
        
        total = DB.fetch_scalar(f"SELECT COUNT(*) FROM ({sql}) AS T", params)
        # Sort by meeting date (legacy UI behavior), but meetingdate may be stored as:
        # - datetime/date (ideal)
        # - varchar like '23/11/2017'
        # - varchar like 'Nov 23 2017 12:00AM'
        # Use a best-effort parse for ordering and fall back to pk desc.
        sql += """
            ORDER BY pk_Meetingid ASC
        """
        sql += f" OFFSET {offset} ROWS FETCH NEXT {per_page} ROWS ONLY"
        return DB.fetch_all(sql, params), total

    @staticmethod
    def save_meeting(data, filename=None):
        pk_id = data.get('id')
        name = data.get('meeting_name')
        date = CounsellingModel._normalize_meeting_date(data.get('meeting_date'))
        agenda = data.get('meeting_agenda')
        
        if pk_id:
            if filename:
                sql = "UPDATE SMS_Acad_Counselling_Meeting SET meetingname=?, meetingdate=?, meetingagenda=?, filename=? WHERE pk_Meetingid=?"
                return DB.execute(sql, [name, date, agenda, filename, pk_id])
            else:
                sql = "UPDATE SMS_Acad_Counselling_Meeting SET meetingname=?, meetingdate=?, meetingagenda=? WHERE pk_Meetingid=?"
                return DB.execute(sql, [name, date, agenda, pk_id])
        else:
            sql = "INSERT INTO SMS_Acad_Counselling_Meeting (meetingname, meetingdate, meetingagenda, filename) VALUES (?, ?, ?, ?)"
            return DB.execute(sql, [name, date, agenda, filename])

    @staticmethod
    def delete_meeting(pk_id):
        return DB.execute("DELETE FROM SMS_Acad_Counselling_Meeting WHERE pk_Meetingid = ?", [pk_id])

class SemesterRegistrationModel:
    @staticmethod
    def get_registrations_paginated(page=1, per_page=10):
        offset = (page - 1) * per_page
        sql = """
            SELECT SR.*,
                   LTRIM(RTRIM(C.collegename)) + CASE WHEN ISNULL(LTRIM(RTRIM(C.collegecode)), '') <> '' THEN ' || ' + LTRIM(RTRIM(C.collegecode)) ELSE '' END AS collegename,
                   ISNULL(NULLIF(LTRIM(RTRIM(D.DegreeCode)), ''), LTRIM(RTRIM(D.degreename))) AS degreename,
                   LTRIM(RTRIM(S.sessionname)) AS sessionname,
                   LTRIM(RTRIM(SEM.semester_roman)) AS semester_roman,
                   CONVERT(VARCHAR(11), SR.SemRegister_Date, 106) AS SemRegister_Date_Display,
                   CONVERT(VARCHAR(10), SR.SemRegister_Date, 103) AS SemRegister_Date_Input
            FROM SMS_SemesterRegistration SR
            INNER JOIN SMS_College_Mst C ON SR.fk_collegeid = C.pk_collegeid
            INNER JOIN SMS_Degree_Mst D ON SR.fk_degreeid = D.pk_degreeid
            INNER JOIN SMS_AcademicSession_Mst S ON SR.fk_Sessionid = S.pk_sessionid
            INNER JOIN SMS_Semester_Mst SEM ON SR.fk_semesterid = SEM.pk_semesterid
            ORDER BY C.collegename ASC, SR.pk_SemRegisterID ASC
        """
        total = DB.fetch_scalar("SELECT COUNT(*) FROM SMS_SemesterRegistration")
        sql += f" OFFSET {offset} ROWS FETCH NEXT {per_page} ROWS ONLY"
        return DB.fetch_all(sql), total

    @staticmethod
    def save_registration(data):
        pk_id = data.get('id')
        college_id = data.get('college_id')
        degree_id = data.get('degree_id')
        session_id = data.get('session_id')
        semester_id = data.get('semester_id')
        year_id = data.get('year_id')
        reg_date_raw = str(data.get('reg_date') or '').strip()
        reg_date = CounsellingModel._normalize_meeting_date(reg_date_raw) if reg_date_raw else None
        
        if pk_id:
            sql = """
                UPDATE SMS_SemesterRegistration 
                SET fk_collegeid=?, fk_degreeid=?, fk_Sessionid=?, fk_semesterid=?, fk_degreeyearid=?, SemRegister_Date=?
                WHERE pk_SemRegisterID=?
            """
            return DB.execute(sql, [college_id, degree_id, session_id, semester_id, year_id, reg_date, pk_id])
        else:
            sql = """
                INSERT INTO SMS_SemesterRegistration (fk_collegeid, fk_degreeid, fk_Sessionid, fk_semesterid, fk_degreeyearid, SemRegister_Date)
                VALUES (?, ?, ?, ?, ?, ?)
            """
            return DB.execute(sql, [college_id, degree_id, session_id, semester_id, year_id, reg_date])

    @staticmethod
    def delete_registration(pk_id):
        return DB.execute("DELETE FROM SMS_SemesterRegistration WHERE pk_SemRegisterID = ?", [pk_id])

class EventAssignmentModel:
    @staticmethod
    def get_assignments_paginated(page=1, per_page=10, loc_id=None, filters=None):
        offset = (page - 1) * per_page
        filters = filters or {}
        where = "WHERE 1=1"
        params = []
        if loc_id:
            where += " AND C.fk_locid = ?"
            params.append(str(loc_id))
        if filters.get('f_college_id') and str(filters['f_college_id']) not in ('', '0'):
            where += " AND M.fk_collegeid = ?"
            params.append(filters['f_college_id'])
        if filters.get('f_session_id') and str(filters['f_session_id']) not in ('', '0'):
            where += " AND M.fk_sessionid = ?"
            params.append(filters['f_session_id'])
        if filters.get('f_degree_id') and str(filters['f_degree_id']) not in ('', '0'):
            where += " AND M.fk_degreeid = ?"
            params.append(filters['f_degree_id'])
        if filters.get('f_year_id') and str(filters['f_year_id']) not in ('', '0'):
            where += " AND M.fk_degreeyearid = ?"
            params.append(filters['f_year_id'])

        total = DB.fetch_scalar(f"""
            SELECT COUNT(*)
            FROM SMS_DegreeWiseCalenderEvent M
            LEFT JOIN SMS_College_Mst C ON M.fk_collegeid = C.pk_collegeid
            {where}
        """, params) or 0
        query = f"""
            SELECT M.pk_dwceid, M.fk_collegeid, M.fk_sessionid, M.fk_degreeid, M.fk_degreeyearid,
                   ISNULL(D.degreename, '') AS degreename,
                   ISNULL(Y.degreeyear_char, '') AS degreeyear_char,
                   LTRIM(RTRIM(ISNULL(S.sessionname, ''))) AS sessionname
            FROM SMS_DegreeWiseCalenderEvent M
            LEFT JOIN SMS_College_Mst C ON M.fk_collegeid = C.pk_collegeid
            LEFT JOIN SMS_Degree_Mst D ON M.fk_degreeid = D.pk_degreeid
            LEFT JOIN SMS_DegreeYear_Mst Y ON M.fk_degreeyearid = Y.pk_degreeyearid
            LEFT JOIN SMS_AcademicSession_Mst S ON M.fk_sessionid = S.pk_sessionid
            {where}
            ORDER BY ISNULL(S.sessionorder, 0) DESC, D.degreename ASC, ISNULL(Y.degreeyear_int, 0) ASC
            OFFSET {offset} ROWS FETCH NEXT {per_page} ROWS ONLY
        """
        return DB.fetch_all(query, params), int(total)

    @staticmethod
    def delete_assignment(dwce_id):
        DB.execute("DELETE FROM SMS_DegreeWiseCalenderEvent_trn WHERE fk_dwceid = ?", [dwce_id])
        return DB.execute("DELETE FROM SMS_DegreeWiseCalenderEvent WHERE pk_dwceid = ?", [dwce_id])

    @staticmethod
    def get_assignment_master(filters):
        # filters: college_id, session_id, degree_id, year_id
        sql = """
            SELECT * FROM SMS_DegreeWiseCalenderEvent 
            WHERE fk_collegeid = ? AND fk_sessionid = ? AND fk_degreeid = ? AND fk_degreeyearid = ?
        """
        return DB.fetch_one(sql, [filters['college_id'], filters['session_id'], filters['degree_id'], filters['year_id']])

    @staticmethod
    def get_assignment_details(dwce_id):
        sql = "SELECT * FROM SMS_DegreeWiseCalenderEvent_trn WHERE fk_dwceid = ?"
        rows = DB.fetch_all(sql, [dwce_id])
        # Map by event_id for easy template access
        return {r['fk_eventid']: r for r in rows}

    @staticmethod
    def save_assignment(filters, event_data, user_id):
        # event_data: list of dicts with event_id, odd_from, odd_to, even_from, even_to, remarks, events_for
        # First, ensure master exists
        master = EventAssignmentModel.get_assignment_master(filters)
        if master:
            dwce_id = master['pk_dwceid']
        else:
            sql_master = """
                INSERT INTO SMS_DegreeWiseCalenderEvent (fk_collegeid, fk_sessionid, fk_degreeid, fk_degreeyearid, CreatedOn, fk_userId)
                VALUES (?, ?, ?, ?, GETDATE(), ?)
            """
            DB.execute(sql_master, [filters['college_id'], filters['session_id'], filters['degree_id'], filters['year_id'], user_id])
            master = EventAssignmentModel.get_assignment_master(filters)
            dwce_id = master['pk_dwceid']

        for ed in event_data:
            of = CounsellingModel._normalize_meeting_date(ed.get('odd_from'))
            ot = CounsellingModel._normalize_meeting_date(ed.get('odd_to'))
            ef = CounsellingModel._normalize_meeting_date(ed.get('even_from'))
            et = CounsellingModel._normalize_meeting_date(ed.get('even_to'))
            exists = DB.fetch_one("SELECT pk_dwcetrn_id FROM SMS_DegreeWiseCalenderEvent_trn WHERE fk_dwceid = ? AND fk_eventid = ?", [dwce_id, ed['event_id']])
            if exists:
                sql = """
                    UPDATE SMS_DegreeWiseCalenderEvent_trn SET
                        odd_fromDate=?, odd_toDate=?, even_fromDate=?, even_toDate=?,
                        remarks=?, events_for=?, CreatedOn=GETDATE()
                    WHERE pk_dwcetrn_id = ?
                """
                DB.execute(sql, [of, ot, ef, et, ed['remarks'], ed['events_for'], exists['pk_dwcetrn_id']])
            else:
                sql = """
                    INSERT INTO SMS_DegreeWiseCalenderEvent_trn (fk_dwceid, fk_eventid, odd_fromDate, odd_toDate, even_fromDate, even_toDate, remarks, events_for, CreatedOn)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, GETDATE())
                """
                DB.execute(sql, [dwce_id, ed['event_id'], of, ot, ef, et, ed['remarks'], ed['events_for']])
        return True

class EventModel:
    @staticmethod
    def get_events_paginated(page=1, per_page=10):
        offset = (page - 1) * per_page
        sql = "SELECT * FROM SMS_EventCalender_Mst ORDER BY Event_order"
        total = DB.fetch_scalar("SELECT COUNT(*) FROM SMS_EventCalender_Mst")
        sql += f" OFFSET {offset} ROWS FETCH NEXT {per_page} ROWS ONLY"
        return DB.fetch_all(sql), total

    @staticmethod
    def save_event(data):
        # data: id (for edit), event_name, code_alias (int NOT NULL), event_order (int), remarks
        pk_id = data.get('id')
        name = (data.get('event_name') or '').strip()
        raw_alias = str(data.get('code_alias') or '').strip()
        raw_order = str(data.get('event_order') or '').strip()
        remarks = (data.get('remarks') or '').strip()

        try:
            alias = int(raw_alias)
        except (ValueError, TypeError):
            nxt = DB.fetch_scalar("SELECT ISNULL(MAX(Code_alias), 0) + 1 FROM SMS_EventCalender_Mst")
            alias = int(nxt or 1)

        try:
            order = int(raw_order) if raw_order else alias
        except (ValueError, TypeError):
            order = alias

        if pk_id:
            sql = "UPDATE SMS_EventCalender_Mst SET Event_name=?, Code_alias=?, Event_order=?, Remarks=? WHERE pk_eventid=?"
            return DB.execute(sql, [name, alias, order, remarks, pk_id])
        else:
            sql = "INSERT INTO SMS_EventCalender_Mst (Event_name, Code_alias, Event_order, Remarks) VALUES (?, ?, ?, ?)"
            return DB.execute(sql, [name, alias, order, remarks])

    @staticmethod
    def delete_event(pk_id):
        return DB.execute("DELETE FROM SMS_EventCalender_Mst WHERE pk_eventid = ?", [pk_id])

    @staticmethod
    def get_all_events():
        return DB.fetch_all("SELECT pk_eventid as id, Event_name as name FROM SMS_EventCalender_Mst ORDER BY Event_order")

class StaffwiseApprovalHelper:
    """Shared validation & feedback wrapper for all 8 staffwise course-allocation approvals
    (Advisor, Teacher, DSW, Library, Fee, Dean, DeanPGS, Registrar).
    Enforces: no-records warning, empty-selection warning, already-approved guard,
    and accurate updated counts."""

    @staticmethod
    def save_with_feedback(model_cls, status_col_candidates, data, emp_id, user_id, label, pgs_only=False, teacher_emp_id=None):
        import re
        action = (data.get('action') or 'APPROVE').strip().upper()
        student_ids = [str(s).strip() for s in data.getlist('student_ids') if str(s).strip()]
        approved_ids = {str(s).strip() for s in data.getlist('approved_ids') if str(s).strip()}
        exconfig_id = (data.get('exconfig_id') or '').strip()

        if not student_ids:
            return False, 'warning', f'{label}: No student records available to submit.'
        if not exconfig_id:
            return False, 'warning', f'{label}: Exam Config is missing. Please reload the student list first.'

        cols = MiscAcademicsModel._table_columns('SMS_StuCourseAllocation_Approval_staffwise')
        status_col = next((c for c in status_col_candidates if c.lower() in cols), None)
        if not status_col or not re.match(r'^[A-Za-z0-9_]+$', status_col):
            return False, 'danger', f'{label}: Approval status column not found in database.'

        approved_expr = f"(TRY_CONVERT(INT, APP.{status_col}) > 0 OR UPPER(CONVERT(VARCHAR(20), APP.{status_col})) IN ('A','Y','YES','APPROVED'))"
        pgs_join = "INNER JOIN SMS_Course_Mst C ON A.fk_courseid = C.pk_courseid" if pgs_only else ""
        pgs_where = "AND C.coursecode LIKE 'PGS%'" if pgs_only else ""
        teach_where = ""
        teach_params = []
        if teacher_emp_id:
            teach_where = """AND EXISTS (
                SELECT 1 FROM SMS_TCourseAlloc_Mst TM
                INNER JOIN SMS_TCourseAlloc_Dtl TD ON TM.pk_tcourseallocid = TD.fk_tcourseallocid
                WHERE TM.fk_employeeid = ? AND TM.fk_exconfigid = A.fk_exconfigid AND TD.fk_courseid = A.fk_courseid
                  AND ISNULL(TD.Isactive, 1) = 1
            )"""
            teach_params = [teacher_emp_id]

        total_allocs_all = 0
        already_approved_selected = 0
        newly_approved = 0
        newly_unapproved = 0

        for sid in student_ids:
            row = DB.fetch_one(f"""
                SELECT
                    COUNT(A.Pk_stucourseallocid) AS tot_cnt,
                    SUM(CASE WHEN APP.Pk_stucoursealloc_staffid IS NOT NULL AND {approved_expr} THEN 1 ELSE 0 END) AS app_cnt
                FROM SMS_StuCourseAllocation A
                {pgs_join}
                LEFT JOIN SMS_StuCourseAllocation_Approval_staffwise APP
                  ON A.fk_sturegid = APP.fk_sturegid
                 AND A.fk_courseid = APP.fk_courseid
                 AND A.fk_exconfigid = APP.fk_exconfigid
                WHERE A.fk_sturegid = ? AND A.fk_exconfigid = ? {pgs_where} {teach_where}
            """, [sid, exconfig_id] + teach_params) or {}
            tot = int(row.get('tot_cnt') or 0)
            app_cnt = int(row.get('app_cnt') or 0)
            total_allocs_all += tot
            if tot == 0:
                continue
            is_curr_app = (app_cnt == tot)
            if action == 'HOLD':
                if is_curr_app:
                    newly_unapproved += 1
            else:
                if sid in approved_ids:
                    if is_curr_app:
                        already_approved_selected += 1
                    else:
                        newly_approved += 1
                else:
                    if is_curr_app:
                        newly_unapproved += 1

        if total_allocs_all == 0:
            return False, 'warning', f'{label}: No matching student course allocations found to update.'

        if action == 'HOLD':
            if newly_unapproved == 0:
                return False, 'warning', f'{label}: All {len(student_ids)} listed student(s) are already on Hold / unapproved — no changes made.'
            ok = model_cls.save_approvals(data, emp_id, user_id)
            if not ok:
                return False, 'danger', f'{label}: Error updating Hold status.'
            return True, 'success', f'{label}: Marked {newly_unapproved} student(s) on Hold successfully.'

        # APPROVE action
        if not approved_ids and newly_unapproved == 0:
            return False, 'warning', f'{label}: Please select at least one student to approve.'
        if newly_approved == 0 and newly_unapproved == 0 and already_approved_selected > 0:
            return False, 'warning', f'{label}: Selected {already_approved_selected} student(s) are already approved — no changes made.'

        ok = model_cls.save_approvals(data, emp_id, user_id)
        if not ok:
            return False, 'danger', f'{label}: Error updating approvals.'

        parts = []
        if newly_approved:
            parts.append(f'approved {newly_approved}')
        if newly_unapproved:
            parts.append(f'unapproved {newly_unapproved}')
        extra = f' ({already_approved_selected} already approved)' if already_approved_selected else ''
        return True, 'success', f"{label}: Successfully {', '.join(parts)} student(s){extra}."


class AdvisorApprovalModel:
    @staticmethod
    def get_students_for_approval(filters, advisor_id):
        # 1. Determine if UG or PG
        degree_info = DB.fetch_one("""
            SELECT T.isug FROM SMS_Degree_Mst D 
            INNER JOIN SMS_DegreeType_Mst T ON D.fk_degreetypeid = T.pk_degreetypeid
            WHERE D.pk_degreeid = ?
        """, [filters.get('degree_id')])
        
        is_ug = (degree_info and degree_info.get('isug') == 'B')
        
        # Base SQL for student info and their allocated courses (properly grouped per student)
        sql = """
            SELECT S.pk_sid,
                   COALESCE(NULLIF(LTRIM(RTRIM(S.enrollmentno)), ''), NULLIF(LTRIM(RTRIM(S.AdmissionNo)), '')) AS AdmissionNo,
                   S.fullname,
                   (SELECT STUFF((SELECT '|' + C.coursename + ' / ' + C.coursecode + ' [' + SES.sessionname + ' ](' + CAST(ISNULL(A.crhrth1, ISNULL(A.crhrth, 0)) as varchar) + '+' + CAST(ISNULL(A.crhrpr1, ISNULL(A.crhrpr, 0)) as varchar) + ')'
                                  FROM SMS_StuCourseAllocation A
                                  INNER JOIN SMS_Course_Mst C ON A.fk_courseid = C.pk_courseid
                                  INNER JOIN SMS_AcademicSession_Mst SES ON A.fk_dgacasessionid = SES.pk_sessionid
                                  WHERE A.fk_sturegid = S.pk_sid AND A.fk_exconfigid = ?
                                  FOR XML PATH('')), 1, 1, '')) AS courses_info,
                   CASE
                       WHEN COUNT(APP.fk_courseid) = 0 THEN CAST(0 AS BIT)
                       WHEN SUM(CASE WHEN ISNULL(APP.Adv_AprrovalStatus, 0) = 1 THEN 0 ELSE 1 END) = 0 THEN CAST(1 AS BIT)
                       ELSE CAST(0 AS BIT)
                   END AS approved,
                   MAX(CONVERT(VARCHAR(2000), APP.Remarks_by_Adv)) AS remarks
            FROM SMS_Student_Mst S
            INNER JOIN SMS_StuCourseAllocation SCA ON S.pk_sid = SCA.fk_sturegid
            LEFT JOIN SMS_DegreeCycle_Mst DC ON SCA.fk_degreecycleid = DC.pk_degreecycleid
            LEFT JOIN SMS_StuCourseAllocation_Approval_staffwise APP ON SCA.fk_sturegid = APP.fk_sturegid
                 AND SCA.fk_courseid = APP.fk_courseid AND SCA.fk_exconfigid = APP.fk_exconfigid
            WHERE S.fk_collegeid = ? AND SCA.fk_dgacasessionid = ? AND S.fk_degreeid = ?
              AND SCA.fk_exconfigid = ?
        """
        params = [filters.get('exconfig_id'), filters.get('college_id'), filters.get('session_id'), filters.get('degree_id'), filters.get('exconfig_id')]

        if filters.get('semester_id') and str(filters['semester_id']) != '0':
            sql += " AND DC.fk_semesterid = ?"
            params.append(filters['semester_id'])

        if filters.get('branch_id') and str(filters['branch_id']) != '0':
            sql += " AND S.fk_branchid = ?"
            params.append(filters['branch_id'])

        if is_ug:
            # UG Advisor Mapping
            sql += """ AND EXISTS (
                SELECT 1 FROM sms_AdvisoryStudentApproval ASA
                WHERE ASA.fk_sturegid = S.pk_sid AND ASA.fk_empid = ? AND ASA.fk_stid = 1
            )"""
        else:
            # PG Advisor Mapping
            sql += """ AND EXISTS (
                SELECT 1 FROM SMS_Advisory_Committee_Dtl ACD
                INNER JOIN SMS_Advisory_Committee_Mst ACM ON ACD.fk_adcid = ACM.pk_adcid
                WHERE ACM.fk_stid = S.pk_sid AND ACD.fk_empid = ? AND ACD.fk_statusid = 1
            )"""

        params.append(advisor_id)

        sql += " GROUP BY S.pk_sid, S.enrollmentno, S.AdmissionNo, S.fullname ORDER BY S.fullname"
        return DB.fetch_all(sql, params)

    @staticmethod
    def save_approvals(data, advisor_id, user_id):
        # data: student_ids[], approved_ids[], remarks[], action
        action = data.get('action')
        student_ids = data.getlist('student_ids')
        approved_ids = set(data.getlist('approved_ids'))
        remarks = data.getlist('remarks')
        exconfig_id = data.get('exconfig_id')
        
        for i, sid in enumerate(student_ids):
            # If action is 'Hold', we set approved to 0 regardless of checkbox
            if action == 'Hold':
                is_approved = 0
            else:
                is_approved = 1 if sid in approved_ids else 0
                
            rem = remarks[i] if i < len(remarks) else ''
            
            allocations = DB.fetch_all("SELECT * FROM SMS_StuCourseAllocation WHERE fk_sturegid = ? AND fk_exconfigid = ?", [sid, exconfig_id])
            
            for alloc in allocations:
                exists = DB.fetch_one("SELECT Pk_stucoursealloc_staffid FROM SMS_StuCourseAllocation_Approval_staffwise WHERE fk_sturegid = ? AND fk_courseid = ? AND fk_exconfigid = ?", [sid, alloc['fk_courseid'], exconfig_id])
                
                if exists:
                    sql = """
                        UPDATE SMS_StuCourseAllocation_Approval_staffwise
                        SET Adv_AprrovalStatus = ?, Remarks_by_Adv = ?, fk_Advid = ?, 
                            Lastupdatedby = ?, lastupdated = GETDATE()
                        WHERE Pk_stucoursealloc_staffid = ?
                    """
                    DB.execute(sql, [is_approved, rem, advisor_id, user_id, exists['Pk_stucoursealloc_staffid']])
                else:
                    sql = """
                        INSERT INTO SMS_StuCourseAllocation_Approval_staffwise (
                            fk_sturegid, fk_courseid, fk_degreecycleid_alloc, fk_degreecycleid,
                            fk_dgacasessionid_alloc, fk_dgacasessionid, fk_exconfigid,
                            Adv_AprrovalStatus, Remarks_by_Adv, fk_Advid, Lastupdatedby, lastupdated,
                            fk_stucourseallocid
                        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, GETDATE(), ?)
                    """
                    DB.execute(sql, [
                        sid, alloc['fk_courseid'], alloc['fk_degreecycleid_alloc'], alloc['fk_degreecycleid'],
                        alloc['fk_dgacasessionid_alloc'], alloc['fk_dgacasessionid'], exconfig_id,
                        is_approved, rem, advisor_id, user_id, alloc['Pk_stucourseallocid']
                    ])
        return True

class TeacherApprovalModel:
    @staticmethod
    def _resolve_staffwise_columns():
        cols = MiscAcademicsModel._table_columns('SMS_StuCourseAllocation_Approval_staffwise')
        status_col = next(
            (
                c for c in (
                    'teach_aprrovalstatus', 'teach_approvalstatus', 'teacher_approvalstatus', 'teacherstatus',
                    'teacher_aprrovalstatus', 'teacheraprrovalstatus', 'teach_appr_status'
                )
                if c in cols
            ),
            None
        )
        remarks_col = next(
            (
                c for c in (
                    'remarks_by_teach', 'remarks_by_teacher', 'teach_remarks', 'teacher_remarks', 'remarks_teacher'
                )
                if c in cols
            ),
            None
        )
        teacher_id_col = next(
            (
                c for c in (
                    'fk_teaid', 'fk_teacherid', 'fk_teachid', 'fk_teacher_id', 'teacherid', 'teachid'
                )
                if c in cols
            ),
            None
        )
        return cols, status_col, remarks_col, teacher_id_col

    @staticmethod
    def _approved_expr(col_name):
        return f"""(
            ISNULL(TRY_CONVERT(INT, {col_name}), 0) > 0
            OR UPPER(LTRIM(RTRIM(ISNULL(CONVERT(VARCHAR(20), {col_name}), '')))) IN ('A','Y','YES','APPROVED')
        )"""

    @staticmethod
    def get_students_for_approval(filters, teacher_id):
        cols, status_col, remarks_col, _teacher_id_col = TeacherApprovalModel._resolve_staffwise_columns()
        if not status_col:
            return []

        status_col_sql = status_col
        remarks_select_sql = f"MAX(CONVERT(VARCHAR(2000), APP.{remarks_col}))" if remarks_col else "NULL"

        approved_case = f"""
            CASE
                WHEN COUNT(APP.fk_courseid) = 0 THEN CAST(0 AS BIT)
                WHEN SUM(CASE WHEN {TeacherApprovalModel._approved_expr('APP.' + status_col_sql)} THEN 0 ELSE 1 END) = 0 THEN CAST(1 AS BIT)
                ELSE CAST(0 AS BIT)
            END
        """

        sql = f"""
            SELECT
                S.pk_sid,
                COALESCE(NULLIF(LTRIM(RTRIM(S.enrollmentno)), ''), NULLIF(LTRIM(RTRIM(S.AdmissionNo)), '')) AS AdmissionNo,
                S.fullname,
                (SELECT STUFF((SELECT '|' + C.coursename + ' / ' + C.coursecode + ' [' + SES.sessionname + ' ](' + CAST(A.crhrth as varchar) + '+' + CAST(A.crhrpr as varchar) + ')'
                              FROM SMS_StuCourseAllocation A
                              INNER JOIN SMS_Course_Mst C ON A.fk_courseid = C.pk_courseid
                              INNER JOIN SMS_AcademicSession_Mst SES ON A.fk_dgacasessionid = SES.pk_sessionid
                              WHERE A.fk_sturegid = S.pk_sid AND A.fk_exconfigid = ?
                              AND EXISTS (
                                  SELECT 1 FROM SMS_TCourseAlloc_Mst TM
                                  INNER JOIN SMS_TCourseAlloc_Dtl TD ON TM.pk_tcourseallocid = TD.fk_tcourseallocid
                                  WHERE TM.fk_employeeid = ? AND TM.fk_exconfigid = A.fk_exconfigid AND TD.fk_courseid = A.fk_courseid
                              )
                              AND (
                                  NOT (ISNULL(C.IsResearch, 0) = 1 OR C.coursecode LIKE '%599%' OR C.coursecode LIKE '%699%')
                                  OR EXISTS (
                                      SELECT 1 FROM SMS_Advisory_Committee_Mst AM
                                      INNER JOIN SMS_Advisory_Committee_Dtl AD ON AM.pk_adcid = AD.fk_adcid
                                      WHERE AM.fk_stid = S.pk_sid AND AD.fk_empid = ? AND AD.fk_statusid = 1
                                  )
                                  OR EXISTS (
                                      SELECT 1 FROM sms_AdvisoryStudentApproval ASA
                                      WHERE ASA.fk_sturegid = S.pk_sid AND ASA.fk_empid = ? AND ASA.fk_stid = 1
                                  )
                              )
                              FOR XML PATH('')), 1, 1, '')) AS courses_info,
                {approved_case} AS approved,
                {remarks_select_sql} AS remarks
            FROM SMS_Student_Mst S
            INNER JOIN SMS_StuCourseAllocation SCA ON S.pk_sid = SCA.fk_sturegid
            INNER JOIN SMS_Course_Mst CMAIN ON SCA.fk_courseid = CMAIN.pk_courseid
            LEFT JOIN SMS_StuCourseAllocation_Approval_staffwise APP
              ON SCA.fk_sturegid = APP.fk_sturegid
             AND SCA.fk_courseid = APP.fk_courseid
             AND SCA.fk_exconfigid = APP.fk_exconfigid
            WHERE S.fk_collegeid = ? AND SCA.fk_dgacasessionid = ? AND S.fk_degreeid = ?
              AND SCA.fk_exconfigid = ?
              AND EXISTS (
                  SELECT 1 FROM SMS_TCourseAlloc_Mst TM
                  INNER JOIN SMS_TCourseAlloc_Dtl TD ON TM.pk_tcourseallocid = TD.fk_tcourseallocid
                  WHERE TM.fk_employeeid = ? AND TM.fk_exconfigid = SCA.fk_exconfigid AND TD.fk_courseid = SCA.fk_courseid
              )
              AND (
                  NOT (ISNULL(CMAIN.IsResearch, 0) = 1 OR CMAIN.coursecode LIKE '%599%' OR CMAIN.coursecode LIKE '%699%')
                  OR EXISTS (
                      SELECT 1 FROM SMS_Advisory_Committee_Mst AM
                      INNER JOIN SMS_Advisory_Committee_Dtl AD ON AM.pk_adcid = AD.fk_adcid
                      WHERE AM.fk_stid = S.pk_sid AND AD.fk_empid = ? AND AD.fk_statusid = 1
                  )
                  OR EXISTS (
                      SELECT 1 FROM sms_AdvisoryStudentApproval ASA
                      WHERE ASA.fk_sturegid = S.pk_sid AND ASA.fk_empid = ? AND ASA.fk_stid = 1
                  )
              )
        """
        params = [
            filters.get('exconfig_id'),
            teacher_id, # for subquery courses_info
            teacher_id, teacher_id, # for 599/699 guide scope in subquery
            filters.get('college_id'),
            filters.get('session_id'),
            filters.get('degree_id'),
            filters.get('exconfig_id'),
            teacher_id, # for main WHERE clause
            teacher_id, teacher_id, # for 599/699 guide scope in main WHERE
        ]

        if filters.get('branch_id') and str(filters['branch_id']) != '0':
            sql += " AND S.fk_branchid = ?"
            params.append(filters['branch_id'])

        sql += " GROUP BY S.pk_sid, S.enrollmentno, S.AdmissionNo, S.fullname ORDER BY S.fullname"
        return DB.fetch_all(sql, params)

    @staticmethod
    def save_approvals(data, teacher_id, user_id):
        cols, status_col, remarks_col, teacher_id_col = TeacherApprovalModel._resolve_staffwise_columns()
        if not status_col:
            return False

        action = data.get('action')
        student_ids = data.getlist('student_ids')
        approved_ids = set(data.getlist('approved_ids'))
        remarks = data.getlist('remarks')
        exconfig_id = data.get('exconfig_id')

        def _safe_col(name):
            import re
            if not name:
                return None
            if not re.match(r'^[A-Za-z0-9_]+$', name):
                return None
            if name.lower() not in cols:
                return None
            return name

        status_col = _safe_col(status_col)
        remarks_col = _safe_col(remarks_col) if remarks_col else None
        teacher_id_col = _safe_col(teacher_id_col) if teacher_id_col else None
        if not status_col:
            return False

        ts_col = _safe_col('lastupdated_teacher')
        for i, sid in enumerate(student_ids):
            is_approved = 0 if action == 'Hold' else (1 if sid in approved_ids else 0)
            rem = (remarks[i] if i < len(remarks) else '') if remarks_col else None

            # Strictly scope to courses taught by THIS teacher so Teacher A never overwrites Teacher B's courses
            allocations = DB.fetch_all(
                """SELECT A.* FROM SMS_StuCourseAllocation A
                   WHERE A.fk_sturegid = ? AND A.fk_exconfigid = ?
                     AND EXISTS (
                         SELECT 1 FROM SMS_TCourseAlloc_Mst TM
                         INNER JOIN SMS_TCourseAlloc_Dtl TD ON TM.pk_tcourseallocid = TD.fk_tcourseallocid
                         WHERE TM.fk_employeeid = ? AND TM.fk_exconfigid = A.fk_exconfigid AND TD.fk_courseid = A.fk_courseid
                           AND ISNULL(TD.Isactive, 1) = 1
                     )""",
                [sid, exconfig_id, teacher_id]
            )

            for alloc in allocations:
                exists = DB.fetch_one(
                    "SELECT Pk_stucoursealloc_staffid FROM SMS_StuCourseAllocation_Approval_staffwise WHERE fk_sturegid = ? AND fk_courseid = ? AND fk_exconfigid = ?",
                    [sid, alloc['fk_courseid'], exconfig_id]
                )

                if exists:
                    sets = [
                        f"{status_col} = ?",
                        "Lastupdatedby = ?",
                        "lastupdated = GETDATE()",
                    ]
                    params = [is_approved, user_id]
                    if remarks_col:
                        sets.insert(1, f"{remarks_col} = ?")
                        params.insert(1, rem)
                    if teacher_id_col:
                        sets.insert(1, f"{teacher_id_col} = ?")
                        params.insert(1, teacher_id)
                    if ts_col:
                        sets.append(f"{ts_col} = GETDATE()")
                    sql = f"""
                        UPDATE SMS_StuCourseAllocation_Approval_staffwise
                        SET {", ".join(sets)}
                        WHERE Pk_stucoursealloc_staffid = ?
                    """
                    DB.execute(sql, params + [exists['Pk_stucoursealloc_staffid']])
                else:
                    insert_cols = [
                        "fk_sturegid", "fk_courseid", "fk_degreecycleid_alloc", "fk_degreecycleid",
                        "fk_dgacasessionid_alloc", "fk_dgacasessionid", "fk_exconfigid",
                        "Lastupdatedby", "lastupdated", "fk_stucourseallocid",
                        status_col,
                    ]
                    insert_vals = [
                        sid, alloc['fk_courseid'], alloc.get('fk_degreecycleid_alloc'), alloc.get('fk_degreecycleid'),
                        alloc.get('fk_dgacasessionid_alloc'), alloc.get('fk_dgacasessionid'), exconfig_id,
                        user_id, None, alloc.get('Pk_stucourseallocid'),
                        is_approved,
                    ]
                    if remarks_col:
                        insert_cols.append(remarks_col)
                        insert_vals.append(rem)
                    if teacher_id_col:
                        insert_cols.append(teacher_id_col)
                        insert_vals.append(teacher_id)

                    lastupdated_idx = insert_cols.index("lastupdated")
                    placeholders_list = ["?"] * len(insert_cols)
                    placeholders_list[lastupdated_idx] = "GETDATE()"
                    insert_vals.pop(lastupdated_idx)
                    if ts_col:
                        insert_cols.append(ts_col)
                        placeholders_list.append("GETDATE()")
                    cols_sql = ", ".join(insert_cols)
                    placeholders_sql = ", ".join(placeholders_list)
                    sql = f"INSERT INTO SMS_StuCourseAllocation_Approval_staffwise ({cols_sql}) VALUES ({placeholders_sql})"
                    DB.execute(sql, insert_vals)

        return True

class DswApprovalModel:
    @staticmethod
    def _resolve_staffwise_columns():
        cols = MiscAcademicsModel._table_columns('SMS_StuCourseAllocation_Approval_staffwise')
        status_col = next(
            (
                c for c in (
                    'dsw_aprrovalstatus', 'dsw_approvalstatus', 'dsw_approval_status', 'dswstatus',
                    'dswaprrovalstatus', 'dswapprovalstatus'
                )
                if c in cols
            ),
            None
        )
        remarks_col = next(
            (
                c for c in (
                    'remarks_by_dsw', 'dsw_remarks', 'remarks_dsw'
                )
                if c in cols
            ),
            None
        )
        dsw_id_col = next(
            (
                c for c in (
                    'fk_dswid', 'fk_dsw_id', 'dswid'
                )
                if c in cols
            ),
            None
        )
        teacher_status_col = next(
            (
                c for c in (
                    'teach_aprrovalstatus', 'teach_approvalstatus', 'teacher_approvalstatus', 'teacherstatus',
                    'teacher_aprrovalstatus'
                )
                if c in cols
            ),
            None
        )
        return cols, status_col, remarks_col, dsw_id_col, teacher_status_col

    @staticmethod
    def _approved_expr(col_name):
        return f"""(
            ISNULL(TRY_CONVERT(INT, {col_name}), 0) > 0
            OR UPPER(LTRIM(RTRIM(ISNULL(CONVERT(VARCHAR(20), {col_name}), '')))) IN ('A','Y','YES','APPROVED')
        )"""

    @staticmethod
    def get_students_for_approval(filters, dsw_emp_id):
        cols, status_col, remarks_col, _dsw_id_col, teacher_status_col = DswApprovalModel._resolve_staffwise_columns()
        if not status_col:
            return []

        remarks_select_sql = f"MAX(CONVERT(VARCHAR(2000), APP.{remarks_col}))" if remarks_col else "NULL"

        approved_case = f"""
            CASE
                WHEN COUNT(APP.fk_courseid) = 0 THEN CAST(0 AS BIT)
                WHEN SUM(CASE WHEN {DswApprovalModel._approved_expr('APP.' + status_col)} THEN 0 ELSE 1 END) = 0 THEN CAST(1 AS BIT)
                ELSE CAST(0 AS BIT)
            END
        """

        sql = f"""
            SELECT
                S.pk_sid,
                COALESCE(NULLIF(LTRIM(RTRIM(S.enrollmentno)), ''), NULLIF(LTRIM(RTRIM(S.AdmissionNo)), '')) AS AdmissionNo,
                S.fullname,
                (SELECT STUFF((SELECT '|' + C.coursename + ' / ' + C.coursecode + ' [' + SES.sessionname + ' ](' + CAST(ISNULL(A.crhrth1, ISNULL(A.crhrth, 0)) as varchar) + '+' + CAST(ISNULL(A.crhrpr1, ISNULL(A.crhrpr, 0)) as varchar) + ')'
                              FROM SMS_StuCourseAllocation A
                              INNER JOIN SMS_Course_Mst C ON A.fk_courseid = C.pk_courseid
                              INNER JOIN SMS_AcademicSession_Mst SES ON A.fk_dgacasessionid = SES.pk_sessionid
                              WHERE A.fk_sturegid = S.pk_sid AND A.fk_exconfigid = SCA.fk_exconfigid
                              FOR XML PATH('')), 1, 1, '')) AS courses_info,
                {approved_case} AS approved,
                {remarks_select_sql} AS remarks
            FROM SMS_Student_Mst S
            INNER JOIN SMS_StuCourseAllocation SCA ON S.pk_sid = SCA.fk_sturegid
            LEFT JOIN SMS_DegreeCycle_Mst DC ON SCA.fk_degreecycleid = DC.pk_degreecycleid
            LEFT JOIN SMS_StuCourseAllocation_Approval_staffwise APP
              ON SCA.fk_sturegid = APP.fk_sturegid
             AND SCA.fk_courseid = APP.fk_courseid
             AND SCA.fk_exconfigid = APP.fk_exconfigid
            WHERE S.fk_collegeid = ? AND SCA.fk_dgacasessionid = ? AND S.fk_degreeid = ?
              AND SCA.fk_exconfigid = ?
        """
        params = [
            filters.get('college_id'),
            filters.get('session_id'),
            filters.get('degree_id'),
            filters.get('exconfig_id'),
        ]

        if filters.get('semester_id') and str(filters['semester_id']) != '0':
            sql += " AND DC.fk_semesterid = ?"
            params.append(filters['semester_id'])

        if filters.get('branch_id') and str(filters['branch_id']) != '0':
            sql += " AND S.fk_branchid = ?"
            params.append(filters['branch_id'])

        sql += " GROUP BY S.pk_sid, S.enrollmentno, S.AdmissionNo, S.fullname, SCA.fk_exconfigid ORDER BY S.fullname"
        return DB.fetch_all(sql, params)

    @staticmethod
    def get_pending_students(filters, dsw_emp_id):
        cols, status_col, _remarks_col, _dsw_id_col, teacher_status_col = DswApprovalModel._resolve_staffwise_columns()
        if not status_col:
            return []

        # Previous level status columns
        adv_status_col = next((c for c in ('adv_aprrovalstatus', 'adv_approvalstatus', 'advisor_approvalstatus') if c in cols), None)

        def _get_status_expr(col):
            if col:
                return DswApprovalModel._approved_expr('APP.' + col)
            return "1=1"

        sql = f"""
            SELECT * FROM (
                SELECT
                    COALESCE(NULLIF(LTRIM(RTRIM(S.enrollmentno)), ''), NULLIF(LTRIM(RTRIM(S.AdmissionNo)), '')) AS AdmissionNo,
                    S.fullname,
                    'Pending' as approval_status,
                    'On Advisor Level' as remarks,
                    1 as sort_order
                FROM SMS_Student_Mst S
                WHERE S.fk_collegeid = ? AND S.fk_degreeid = ?
                  AND EXISTS (
                      SELECT 1 FROM SMS_StuCourseAllocation SCA
                      LEFT JOIN SMS_StuCourseAllocation_Approval_staffwise APP
                        ON SCA.fk_sturegid = APP.fk_sturegid AND SCA.fk_courseid = APP.fk_courseid AND SCA.fk_exconfigid = APP.fk_exconfigid
                      LEFT JOIN SMS_DegreeCycle_Mst DC ON SCA.fk_degreecycleid = DC.pk_degreecycleid
                      WHERE SCA.fk_sturegid = S.pk_sid
                        AND SCA.fk_dgacasessionid = ?
                        AND SCA.fk_exconfigid = ?
                        AND ({'1=1' if not filters.get('semester_id') or str(filters['semester_id']) == '0' else 'DC.fk_semesterid = ?'})
                        AND NOT ({_get_status_expr(adv_status_col)})
                  )

                UNION ALL

                SELECT
                    COALESCE(NULLIF(LTRIM(RTRIM(S.enrollmentno)), ''), NULLIF(LTRIM(RTRIM(S.AdmissionNo)), '')) AS AdmissionNo,
                    S.fullname,
                    'Pending' as approval_status,
                    'On Teacher Level' as remarks,
                    2 as sort_order
                FROM SMS_Student_Mst S
                WHERE S.fk_collegeid = ? AND S.fk_degreeid = ?
                  AND EXISTS (
                      SELECT 1 FROM SMS_StuCourseAllocation SCA
                      LEFT JOIN SMS_StuCourseAllocation_Approval_staffwise APP
                        ON SCA.fk_sturegid = APP.fk_sturegid AND SCA.fk_courseid = APP.fk_courseid AND SCA.fk_exconfigid = APP.fk_exconfigid
                      LEFT JOIN SMS_DegreeCycle_Mst DC ON SCA.fk_degreecycleid = DC.pk_degreecycleid
                      WHERE SCA.fk_sturegid = S.pk_sid
                        AND SCA.fk_dgacasessionid = ?
                        AND SCA.fk_exconfigid = ?
                        AND ({'1=1' if not filters.get('semester_id') or str(filters['semester_id']) == '0' else 'DC.fk_semesterid = ?'})
                        AND ({_get_status_expr(adv_status_col)})
                        AND NOT ({_get_status_expr(teacher_status_col)})
                  )

                UNION ALL

                SELECT
                    COALESCE(NULLIF(LTRIM(RTRIM(S.enrollmentno)), ''), NULLIF(LTRIM(RTRIM(S.AdmissionNo)), '')) AS AdmissionNo,
                    S.fullname,
                    'Pending' as approval_status,
                    'On DSW Level' as remarks,
                    3 as sort_order
                FROM SMS_Student_Mst S
                WHERE S.fk_collegeid = ? AND S.fk_degreeid = ?
                  AND EXISTS (
                      SELECT 1 FROM SMS_StuCourseAllocation SCA
                      LEFT JOIN SMS_StuCourseAllocation_Approval_staffwise APP
                        ON SCA.fk_sturegid = APP.fk_sturegid AND SCA.fk_courseid = APP.fk_courseid AND SCA.fk_exconfigid = APP.fk_exconfigid
                      LEFT JOIN SMS_DegreeCycle_Mst DC ON SCA.fk_degreecycleid = DC.pk_degreecycleid
                      WHERE SCA.fk_sturegid = S.pk_sid
                        AND SCA.fk_dgacasessionid = ?
                        AND SCA.fk_exconfigid = ?
                        AND ({'1=1' if not filters.get('semester_id') or str(filters['semester_id']) == '0' else 'DC.fk_semesterid = ?'})
                        AND ({_get_status_expr(adv_status_col)})
                        AND ({_get_status_expr(teacher_status_col)})
                        AND NOT ({DswApprovalModel._approved_expr('APP.' + status_col)})
                  )
            ) t
            ORDER BY AdmissionNo, sort_order
        """
        p = [filters.get('college_id'), filters.get('degree_id'), filters.get('session_id'), filters.get('exconfig_id')]
        if filters.get('semester_id') and str(filters['semester_id']) != '0': p.append(filters['semester_id'])
        
        params = p + p + p # 3 unions
        return DB.fetch_all(sql, params)

    @staticmethod
    def save_approvals(data, dsw_emp_id, user_id):
        cols, status_col, remarks_col, dsw_id_col, _teacher_status_col = DswApprovalModel._resolve_staffwise_columns()
        if not status_col:
            return False

        action = data.get('action')
        student_ids = data.getlist('student_ids')
        approved_ids = set(data.getlist('approved_ids'))
        remarks = data.getlist('remarks')
        exconfig_id = data.get('exconfig_id')

        def _safe_col(name):
            import re
            if not name:
                return None
            if not re.match(r'^[A-Za-z0-9_]+$', name):
                return None
            if name.lower() not in cols:
                return None
            return name

        status_col = _safe_col(status_col)
        remarks_col = _safe_col(remarks_col) if remarks_col else None
        dsw_id_col = _safe_col(dsw_id_col) if dsw_id_col else None
        if not status_col:
            return False

        ts_col = _safe_col('lastupdated_dsw')
        for i, sid in enumerate(student_ids):
            is_approved = 0 if action == 'Hold' else (1 if sid in approved_ids else 0)
            rem = (remarks[i] if i < len(remarks) else '') if remarks_col else None

            allocations = DB.fetch_all(
                "SELECT * FROM SMS_StuCourseAllocation WHERE fk_sturegid = ? AND fk_exconfigid = ?",
                [sid, exconfig_id]
            )

            for alloc in allocations:
                exists = DB.fetch_one(
                    "SELECT Pk_stucoursealloc_staffid FROM SMS_StuCourseAllocation_Approval_staffwise WHERE fk_sturegid = ? AND fk_courseid = ? AND fk_exconfigid = ?",
                    [sid, alloc['fk_courseid'], exconfig_id]
                )

                if exists:
                    sets = [
                        f"{status_col} = ?",
                        "Lastupdatedby = ?",
                        "lastupdated = GETDATE()",
                    ]
                    params = [is_approved, user_id]
                    if remarks_col:
                        sets.insert(1, f"{remarks_col} = ?")
                        params.insert(1, rem)
                    if dsw_id_col:
                        sets.insert(1, f"{dsw_id_col} = ?")
                        params.insert(1, dsw_emp_id)
                    if ts_col:
                        sets.append(f"{ts_col} = GETDATE()")
                    sql = f"""
                        UPDATE SMS_StuCourseAllocation_Approval_staffwise
                        SET {", ".join(sets)}
                        WHERE Pk_stucoursealloc_staffid = ?
                    """
                    DB.execute(sql, params + [exists['Pk_stucoursealloc_staffid']])
                else:
                    insert_cols = [
                        "fk_sturegid", "fk_courseid", "fk_degreecycleid_alloc", "fk_degreecycleid",
                        "fk_dgacasessionid_alloc", "fk_dgacasessionid", "fk_exconfigid",
                        "Lastupdatedby", "lastupdated", "fk_stucourseallocid",
                        status_col,
                    ]
                    insert_vals = [
                        sid, alloc['fk_courseid'], alloc.get('fk_degreecycleid_alloc'), alloc.get('fk_degreecycleid'),
                        alloc.get('fk_dgacasessionid_alloc'), alloc.get('fk_dgacasessionid'), exconfig_id,
                        user_id, None, alloc.get('Pk_stucourseallocid'),
                        is_approved,
                    ]
                    if remarks_col:
                        insert_cols.append(remarks_col)
                        insert_vals.append(rem)
                    if dsw_id_col:
                        insert_cols.append(dsw_id_col)
                        insert_vals.append(dsw_emp_id)

                    lastupdated_idx = insert_cols.index("lastupdated")
                    placeholders_list = ["?"] * len(insert_cols)
                    placeholders_list[lastupdated_idx] = "GETDATE()"
                    insert_vals.pop(lastupdated_idx)
                    if ts_col:
                        insert_cols.append(ts_col)
                        placeholders_list.append("GETDATE()")
                    cols_sql = ", ".join(insert_cols)
                    placeholders_sql = ", ".join(placeholders_list)
                    sql = f"INSERT INTO SMS_StuCourseAllocation_Approval_staffwise ({cols_sql}) VALUES ({placeholders_sql})"
                    DB.execute(sql, insert_vals)

        return True

class LibraryApprovalModel:
    @staticmethod
    def _resolve_staffwise_columns():
        cols = MiscAcademicsModel._table_columns('SMS_StuCourseAllocation_Approval_staffwise')
        status_col = next(
            (
                c for c in (
                    'lib_aprrovalstatus', 'lib_approvalstatus', 'library_aprrovalstatus', 'library_approvalstatus',
                    'librarian_aprrovalstatus', 'librarian_approvalstatus', 'libstatus', 'librarystatus'
                )
                if c in cols
            ),
            None
        )
        remarks_col = next(
            (
                c for c in (
                    'remarks_by_lib', 'remarks_by_library', 'remarks_by_librarian', 'lib_remarks', 'library_remarks', 'remarks_library'
                )
                if c in cols
            ),
            None
        )
        lib_id_col = next(
            (
                c for c in (
                    'fk_libid', 'fk_libraryid', 'fk_librarianid', 'fk_lib_id', 'libid', 'libraryid'
                )
                if c in cols
            ),
            None
        )
        dsw_status_col = next(
            (
                c for c in (
                    'dsw_aprrovalstatus', 'dsw_approvalstatus', 'dsw_approval_status', 'dswstatus',
                    'dswaprrovalstatus', 'dswapprovalstatus'
                )
                if c in cols
            ),
            None
        )
        return cols, status_col, remarks_col, lib_id_col, dsw_status_col

    @staticmethod
    def _approved_expr(col_name):
        return f"""(
            ISNULL(TRY_CONVERT(INT, {col_name}), 0) > 0
            OR UPPER(LTRIM(RTRIM(ISNULL(CONVERT(VARCHAR(20), {col_name}), '')))) IN ('A','Y','YES','APPROVED')
        )"""

    @staticmethod
    def get_students_for_approval(filters, lib_emp_id):
        cols, status_col, remarks_col, _lib_id_col, dsw_status_col = LibraryApprovalModel._resolve_staffwise_columns()
        if not status_col:
            return []

        remarks_select_sql = f"MAX(CONVERT(VARCHAR(2000), APP.{remarks_col}))" if remarks_col else "NULL"

        approved_case = f"""
            CASE
                WHEN COUNT(APP.fk_courseid) = 0 THEN CAST(0 AS BIT)
                WHEN SUM(CASE WHEN {LibraryApprovalModel._approved_expr('APP.' + status_col)} THEN 0 ELSE 1 END) = 0 THEN CAST(1 AS BIT)
                ELSE CAST(0 AS BIT)
            END
        """

        sql = f"""
            SELECT
                S.pk_sid,
                COALESCE(NULLIF(LTRIM(RTRIM(S.enrollmentno)), ''), NULLIF(LTRIM(RTRIM(S.AdmissionNo)), '')) AS AdmissionNo,
                S.fullname,
                (SELECT STUFF((SELECT '|' + C.coursename + ' / ' + C.coursecode + ' [' + SES.sessionname + ' ](' + CAST(ISNULL(A.crhrth1, ISNULL(A.crhrth, 0)) as varchar) + '+' + CAST(ISNULL(A.crhrpr1, ISNULL(A.crhrpr, 0)) as varchar) + ')'
                              FROM SMS_StuCourseAllocation A
                              INNER JOIN SMS_Course_Mst C ON A.fk_courseid = C.pk_courseid
                              INNER JOIN SMS_AcademicSession_Mst SES ON A.fk_dgacasessionid = SES.pk_sessionid
                              WHERE A.fk_sturegid = S.pk_sid AND A.fk_exconfigid = SCA.fk_exconfigid
                              FOR XML PATH('')), 1, 1, '')) AS courses_info,
                {approved_case} AS approved,
                {remarks_select_sql} AS remarks
            FROM SMS_Student_Mst S
            INNER JOIN SMS_StuCourseAllocation SCA ON S.pk_sid = SCA.fk_sturegid
            LEFT JOIN SMS_DegreeCycle_Mst DC ON SCA.fk_degreecycleid = DC.pk_degreecycleid
            LEFT JOIN SMS_StuCourseAllocation_Approval_staffwise APP
              ON SCA.fk_sturegid = APP.fk_sturegid
             AND SCA.fk_courseid = APP.fk_courseid
             AND SCA.fk_exconfigid = APP.fk_exconfigid
            WHERE S.fk_collegeid = ? AND SCA.fk_dgacasessionid = ? AND S.fk_degreeid = ?
              AND SCA.fk_exconfigid = ?
        """
        params = [
            filters.get('college_id'),
            filters.get('session_id'),
            filters.get('degree_id'),
            filters.get('exconfig_id'),
        ]

        if filters.get('semester_id') and str(filters['semester_id']) != '0':
            sql += " AND DC.fk_semesterid = ?"
            params.append(filters['semester_id'])

        if filters.get('branch_id') and str(filters['branch_id']) != '0':
            sql += " AND S.fk_branchid = ?"
            params.append(filters['branch_id'])

        sql += " GROUP BY S.pk_sid, S.enrollmentno, S.AdmissionNo, S.fullname, SCA.fk_exconfigid ORDER BY S.fullname"
        return DB.fetch_all(sql, params)

    @staticmethod
    def save_approvals(data, lib_emp_id, user_id):
        cols, status_col, remarks_col, lib_id_col, _dsw_status_col = LibraryApprovalModel._resolve_staffwise_columns()
        if not status_col:
            return False

        action = data.get('action')
        student_ids = data.getlist('student_ids')
        approved_ids = set(data.getlist('approved_ids'))
        remarks = data.getlist('remarks')
        exconfig_id = data.get('exconfig_id')

        def _safe_col(name):
            import re
            if not name:
                return None
            if not re.match(r'^[A-Za-z0-9_]+$', name):
                return None
            if name.lower() not in cols:
                return None
            return name

        status_col = _safe_col(status_col)
        remarks_col = _safe_col(remarks_col) if remarks_col else None
        lib_id_col = _safe_col(lib_id_col) if lib_id_col else None
        if not status_col:
            return False

        ts_col = _safe_col('lastupdated_lib')
        for i, sid in enumerate(student_ids):
            is_approved = 0 if action == 'Hold' else (1 if sid in approved_ids else 0)
            rem = (remarks[i] if i < len(remarks) else '') if remarks_col else None

            allocations = DB.fetch_all(
                "SELECT * FROM SMS_StuCourseAllocation WHERE fk_sturegid = ? AND fk_exconfigid = ?",
                [sid, exconfig_id]
            )

            for alloc in allocations:
                exists = DB.fetch_one(
                    "SELECT Pk_stucoursealloc_staffid FROM SMS_StuCourseAllocation_Approval_staffwise WHERE fk_sturegid = ? AND fk_courseid = ? AND fk_exconfigid = ?",
                    [sid, alloc['fk_courseid'], exconfig_id]
                )

                if exists:
                    sets = [
                        f"{status_col} = ?",
                        "Lastupdatedby = ?",
                        "lastupdated = GETDATE()",
                    ]
                    params = [is_approved, user_id]
                    if remarks_col:
                        sets.insert(1, f"{remarks_col} = ?")
                        params.insert(1, rem)
                    if lib_id_col:
                        sets.insert(1, f"{lib_id_col} = ?")
                        params.insert(1, lib_emp_id)
                    if ts_col:
                        sets.append(f"{ts_col} = GETDATE()")
                    sql = f"""
                        UPDATE SMS_StuCourseAllocation_Approval_staffwise
                        SET {', '.join(sets)}
                        WHERE Pk_stucoursealloc_staffid = ?
                    """
                    DB.execute(sql, params + [exists['Pk_stucoursealloc_staffid']])
                else:
                    insert_cols = [
                        "fk_sturegid", "fk_courseid", "fk_degreecycleid_alloc", "fk_degreecycleid",
                        "fk_dgacasessionid_alloc", "fk_dgacasessionid", "fk_exconfigid",
                        "Lastupdatedby", "lastupdated", "fk_stucourseallocid",
                        status_col,
                    ]
                    insert_vals = [
                        sid, alloc['fk_courseid'], alloc.get('fk_degreecycleid_alloc'), alloc.get('fk_degreecycleid'),
                        alloc.get('fk_dgacasessionid_alloc'), alloc.get('fk_dgacasessionid'), exconfig_id,
                        user_id, None, alloc.get('Pk_stucourseallocid'),
                        is_approved,
                    ]
                    if remarks_col:
                        insert_cols.append(remarks_col)
                        insert_vals.append(rem)
                    if lib_id_col:
                        insert_cols.append(lib_id_col)
                        insert_vals.append(lib_emp_id)

                    lastupdated_idx = insert_cols.index("lastupdated")
                    placeholders_list = ["?"] * len(insert_cols)
                    placeholders_list[lastupdated_idx] = "GETDATE()"
                    insert_vals.pop(lastupdated_idx)
                    if ts_col:
                        insert_cols.append(ts_col)
                        placeholders_list.append("GETDATE()")
                    cols_sql = ", ".join(insert_cols)
                    placeholders_sql = ", ".join(placeholders_list)
                    sql = f"INSERT INTO SMS_StuCourseAllocation_Approval_staffwise ({cols_sql}) VALUES ({placeholders_sql})"
                    DB.execute(sql, insert_vals)

        return True

    @staticmethod
    def get_pending_students(filters, lib_emp_id):
        cols, status_col, _remarks_col, _lib_id_col, dsw_status_col = LibraryApprovalModel._resolve_staffwise_columns()
        if not status_col:
            return []

        # Previous level status columns
        adv_status_col = next((c for c in ('adv_aprrovalstatus', 'adv_approvalstatus', 'advisor_approvalstatus') if c in cols), None)
        teacher_status_col = next((c for c in ('teacher_aprrovalstatus', 'teach_aprrovalstatus', 'teach_approvalstatus', 'teacher_approvalstatus', 'teacherstatus') if c in cols), None)

        def _get_status_expr(col):
            if col:
                return LibraryApprovalModel._approved_expr('APP.' + col)
            return "1=1"

        sql = f"""
            SELECT * FROM (
                SELECT
                    COALESCE(NULLIF(LTRIM(RTRIM(S.enrollmentno)), ''), NULLIF(LTRIM(RTRIM(S.AdmissionNo)), '')) AS AdmissionNo,
                    S.fullname,
                    'Pending' as approval_status,
                    'On Advisor Level' as remarks,
                    1 as sort_order
                FROM SMS_Student_Mst S
                WHERE S.fk_collegeid = ? AND S.fk_degreeid = ?
                  AND EXISTS (
                      SELECT 1 FROM SMS_StuCourseAllocation SCA
                      LEFT JOIN SMS_StuCourseAllocation_Approval_staffwise APP
                        ON SCA.fk_sturegid = APP.fk_sturegid AND SCA.fk_courseid = APP.fk_courseid AND SCA.fk_exconfigid = APP.fk_exconfigid
                      LEFT JOIN SMS_DegreeCycle_Mst DC ON SCA.fk_degreecycleid = DC.pk_degreecycleid
                      WHERE SCA.fk_sturegid = S.pk_sid
                        AND SCA.fk_dgacasessionid = ?
                        AND SCA.fk_exconfigid = ?
                        AND ({'1=1' if not filters.get('semester_id') or str(filters['semester_id']) == '0' else 'DC.fk_semesterid = ?'})
                        AND NOT ({_get_status_expr(adv_status_col)})
                  )

                UNION ALL

                SELECT
                    COALESCE(NULLIF(LTRIM(RTRIM(S.enrollmentno)), ''), NULLIF(LTRIM(RTRIM(S.AdmissionNo)), '')) AS AdmissionNo,
                    S.fullname,
                    'Pending' as approval_status,
                    'On Teacher Level' as remarks,
                    2 as sort_order
                FROM SMS_Student_Mst S
                WHERE S.fk_collegeid = ? AND S.fk_degreeid = ?
                  AND EXISTS (
                      SELECT 1 FROM SMS_StuCourseAllocation SCA
                      LEFT JOIN SMS_StuCourseAllocation_Approval_staffwise APP
                        ON SCA.fk_sturegid = APP.fk_sturegid AND SCA.fk_courseid = APP.fk_courseid AND SCA.fk_exconfigid = APP.fk_exconfigid
                      LEFT JOIN SMS_DegreeCycle_Mst DC ON SCA.fk_degreecycleid = DC.pk_degreecycleid
                      WHERE SCA.fk_sturegid = S.pk_sid
                        AND SCA.fk_dgacasessionid = ?
                        AND SCA.fk_exconfigid = ?
                        AND ({'1=1' if not filters.get('semester_id') or str(filters['semester_id']) == '0' else 'DC.fk_semesterid = ?'})
                        AND ({_get_status_expr(adv_status_col)})
                        AND NOT ({_get_status_expr(teacher_status_col)})
                  )

                UNION ALL

                SELECT
                    COALESCE(NULLIF(LTRIM(RTRIM(S.enrollmentno)), ''), NULLIF(LTRIM(RTRIM(S.AdmissionNo)), '')) AS AdmissionNo,
                    S.fullname,
                    'Pending' as approval_status,
                    'On DSW Level' as remarks,
                    3 as sort_order
                FROM SMS_Student_Mst S
                WHERE S.fk_collegeid = ? AND S.fk_degreeid = ?
                  AND EXISTS (
                      SELECT 1 FROM SMS_StuCourseAllocation SCA
                      LEFT JOIN SMS_StuCourseAllocation_Approval_staffwise APP
                        ON SCA.fk_sturegid = APP.fk_sturegid AND SCA.fk_courseid = APP.fk_courseid AND SCA.fk_exconfigid = APP.fk_exconfigid
                      LEFT JOIN SMS_DegreeCycle_Mst DC ON SCA.fk_degreecycleid = DC.pk_degreecycleid
                      WHERE SCA.fk_sturegid = S.pk_sid
                        AND SCA.fk_dgacasessionid = ?
                        AND SCA.fk_exconfigid = ?
                        AND ({'1=1' if not filters.get('semester_id') or str(filters['semester_id']) == '0' else 'DC.fk_semesterid = ?'})
                        AND ({_get_status_expr(adv_status_col)})
                        AND ({_get_status_expr(teacher_status_col)})
                        AND NOT ({_get_status_expr(dsw_status_col)})
                  )

                UNION ALL

                SELECT
                    COALESCE(NULLIF(LTRIM(RTRIM(S.enrollmentno)), ''), NULLIF(LTRIM(RTRIM(S.AdmissionNo)), '')) AS AdmissionNo,
                    S.fullname,
                    'Pending' as approval_status,
                    'On Library Level' as remarks,
                    4 as sort_order
                FROM SMS_Student_Mst S
                WHERE S.fk_collegeid = ? AND S.fk_degreeid = ?
                  AND EXISTS (
                      SELECT 1 FROM SMS_StuCourseAllocation SCA
                      LEFT JOIN SMS_StuCourseAllocation_Approval_staffwise APP
                        ON SCA.fk_sturegid = APP.fk_sturegid AND SCA.fk_courseid = APP.fk_courseid AND SCA.fk_exconfigid = APP.fk_exconfigid
                      LEFT JOIN SMS_DegreeCycle_Mst DC ON SCA.fk_degreecycleid = DC.pk_degreecycleid
                      WHERE SCA.fk_sturegid = S.pk_sid
                        AND SCA.fk_dgacasessionid = ?
                        AND SCA.fk_exconfigid = ?
                        AND ({'1=1' if not filters.get('semester_id') or str(filters['semester_id']) == '0' else 'DC.fk_semesterid = ?'})
                        AND ({_get_status_expr(adv_status_col)})
                        AND ({_get_status_expr(teacher_status_col)})
                        AND ({_get_status_expr(dsw_status_col)})
                        AND NOT ({LibraryApprovalModel._approved_expr('APP.' + status_col)})
                  )
            ) t
            ORDER BY AdmissionNo, sort_order
        """
        p = [filters.get('college_id'), filters.get('degree_id'), filters.get('session_id'), filters.get('exconfig_id')]
        if filters.get('semester_id') and str(filters['semester_id']) != '0': p.append(filters['semester_id'])
        
        params = p + p + p + p # 4 unions
        return DB.fetch_all(sql, params)

class FeeApprovalModel:
    @staticmethod
    def _resolve_staffwise_columns():
        cols = MiscAcademicsModel._table_columns('SMS_StuCourseAllocation_Approval_staffwise')
        status_col = next(
            (
                c for c in (
                    'fee_aprrovalstatus', 'fee_approvalstatus', 'fee_approval_status',
                    'feeemp_aprrovalstatus', 'feeemp_approvalstatus', 'feeemp_approval_status',
                    'fee_emp_aprrovalstatus', 'fee_emp_approvalstatus', 'fee_emp_approval_status',
                    'feestatus', 'fee_status'
                )
                if c in cols
            ),
            None
        )
        remarks_col = next(
            (
                c for c in (
                    'remarks_by_fee', 'remarks_by_feeemp', 'remarks_by_fee_employee',
                    'fee_remarks', 'feeemp_remarks', 'remarks_fee'
                )
                if c in cols
            ),
            None
        )
        fee_id_col = next(
            (
                c for c in (
                    'fk_feeid', 'fk_feeempid', 'fk_fee_empid', 'fk_feeemployeeid',
                    'feeid', 'feeempid'
                )
                if c in cols
            ),
            None
        )
        lib_status_col = next(
            (
                c for c in (
                    'lib_aprrovalstatus', 'lib_approvalstatus', 'library_aprrovalstatus', 'library_approvalstatus',
                    'librarian_aprrovalstatus', 'librarian_approvalstatus', 'libstatus', 'librarystatus'
                )
                if c in cols
            ),
            None
        )
        return cols, status_col, remarks_col, fee_id_col, lib_status_col

    @staticmethod
    def _approved_expr(col_name):
        return f"""(
            ISNULL(TRY_CONVERT(INT, {col_name}), 0) > 0
            OR UPPER(LTRIM(RTRIM(ISNULL(CONVERT(VARCHAR(20), {col_name}), '')))) IN ('A','Y','YES','APPROVED')
        )"""

    @staticmethod
    def get_students_for_approval(filters, fee_emp_id):
        cols, status_col, remarks_col, _fee_id_col, lib_status_col = FeeApprovalModel._resolve_staffwise_columns()
        if not status_col:
            return []

        remarks_select_sql = f"MAX(CONVERT(VARCHAR(2000), APP.{remarks_col}))" if remarks_col else "NULL"

        approved_case = f"""
            CASE
                WHEN COUNT(APP.fk_courseid) = 0 THEN CAST(0 AS BIT)
                WHEN SUM(CASE WHEN {FeeApprovalModel._approved_expr('APP.' + status_col)} THEN 0 ELSE 1 END) = 0 THEN CAST(1 AS BIT)
                ELSE CAST(0 AS BIT)
            END
        """

        sql = f"""
            SELECT
                S.pk_sid,
                COALESCE(NULLIF(LTRIM(RTRIM(S.enrollmentno)), ''), NULLIF(LTRIM(RTRIM(S.AdmissionNo)), '')) AS AdmissionNo,
                S.fullname,
                (SELECT STUFF((SELECT '|' + C.coursename + ' / ' + C.coursecode + ' [' + SES.sessionname + ' ](' + CAST(A.crhrth as varchar) + '+' + CAST(A.crhrpr as varchar) + ')'
                              FROM SMS_StuCourseAllocation A
                              INNER JOIN SMS_Course_Mst C ON A.fk_courseid = C.pk_courseid
                              INNER JOIN SMS_AcademicSession_Mst SES ON A.fk_dgacasessionid = SES.pk_sessionid
                              WHERE A.fk_sturegid = S.pk_sid AND A.fk_exconfigid = SCA.fk_exconfigid
                              FOR XML PATH('')), 1, 1, '')) AS courses_info,
                {approved_case} AS approved,
                {remarks_select_sql} AS remarks
            FROM SMS_Student_Mst S
            INNER JOIN SMS_StuCourseAllocation SCA ON S.pk_sid = SCA.fk_sturegid
            LEFT JOIN SMS_StuCourseAllocation_Approval_staffwise APP
              ON SCA.fk_sturegid = APP.fk_sturegid
             AND SCA.fk_courseid = APP.fk_courseid
             AND SCA.fk_exconfigid = APP.fk_exconfigid
            LEFT JOIN SMS_DegreeCycle_Mst DC ON SCA.fk_degreecycleid = DC.pk_degreecycleid
            WHERE S.fk_collegeid = ? AND SCA.fk_dgacasessionid = ? AND S.fk_degreeid = ?
              AND SCA.fk_exconfigid = ?
        """
        params = [
            filters.get('college_id'),
            filters.get('session_id'),
            filters.get('degree_id'),
            filters.get('exconfig_id'),
        ]

        if filters.get('semester_id') and str(filters['semester_id']) != '0':
            sql += " AND DC.fk_semesterid = ?"
            params.append(filters['semester_id'])

        if filters.get('branch_id') and str(filters['branch_id']) != '0':
            sql += " AND S.fk_branchid = ?"
            params.append(filters['branch_id'])

        sql += " GROUP BY S.pk_sid, S.enrollmentno, S.AdmissionNo, S.fullname, SCA.fk_exconfigid ORDER BY S.fullname"
        return DB.fetch_all(sql, params)

    @staticmethod
    def save_approvals(data, fee_emp_id, user_id):
        cols, status_col, remarks_col, fee_id_col, _lib_status_col = FeeApprovalModel._resolve_staffwise_columns()
        if not status_col:
            return False

        action = data.get('action')
        student_ids = data.getlist('student_ids')
        approved_ids = set(data.getlist('approved_ids'))
        remarks = data.getlist('remarks')
        exconfig_id = data.get('exconfig_id')

        def _safe_col(name):
            import re
            if not name:
                return None
            if not re.match(r'^[A-Za-z0-9_]+$', name):
                return None
            if name.lower() not in cols:
                return None
            return name

        status_col = _safe_col(status_col)
        remarks_col = _safe_col(remarks_col) if remarks_col else None
        fee_id_col = _safe_col(fee_id_col) if fee_id_col else None
        if not status_col:
            return False

        for i, sid in enumerate(student_ids):
            is_approved = 0 if action == 'Hold' else (1 if sid in approved_ids else 0)
            rem = (remarks[i] if i < len(remarks) else '') if remarks_col else None

            allocations = DB.fetch_all(
                "SELECT * FROM SMS_StuCourseAllocation WHERE fk_sturegid = ? AND fk_exconfigid = ?",
                [sid, exconfig_id]
            )

            for alloc in allocations:
                exists = DB.fetch_one(
                    "SELECT Pk_stucoursealloc_staffid FROM SMS_StuCourseAllocation_Approval_staffwise WHERE fk_sturegid = ? AND fk_courseid = ? AND fk_exconfigid = ?",
                    [sid, alloc['fk_courseid'], exconfig_id]
                )

                if exists:
                    sets = [
                        f"{status_col} = ?",
                        "Lastupdatedby = ?",
                        "lastupdated = GETDATE()",
                    ]
                    params = [is_approved, user_id]
                    if remarks_col:
                        sets.insert(1, f"{remarks_col} = ?")
                        params.insert(1, rem)
                    if fee_id_col:
                        sets.insert(1, f"{fee_id_col} = ?")
                        params.insert(1, fee_emp_id)

                    sql = f"""
                        UPDATE SMS_StuCourseAllocation_Approval_staffwise
                        SET {", ".join(sets)}
                        WHERE Pk_stucoursealloc_staffid = ?
                    """
                    DB.execute(sql, params + [exists['Pk_stucoursealloc_staffid']])
                else:
                    insert_cols = [
                        "fk_sturegid", "fk_courseid", "fk_degreecycleid_alloc", "fk_degreecycleid",
                        "fk_dgacasessionid_alloc", "fk_dgacasessionid", "fk_exconfigid",
                        "Lastupdatedby", "lastupdated", "fk_stucourseallocid",
                        status_col,
                    ]
                    insert_vals = [
                        sid, alloc['fk_courseid'], alloc.get('fk_degreecycleid_alloc'), alloc.get('fk_degreecycleid'),
                        alloc.get('fk_dgacasessionid_alloc'), alloc.get('fk_dgacasessionid'), exconfig_id,
                        user_id, None, alloc.get('Pk_stucourseallocid'),
                        is_approved,
                    ]
                    if remarks_col:
                        insert_cols.append(remarks_col)
                        insert_vals.append(rem)
                    if fee_id_col:
                        insert_cols.append(fee_id_col)
                        insert_vals.append(fee_emp_id)

                    lastupdated_idx = insert_cols.index("lastupdated")
                    cols_sql = ", ".join(insert_cols)
                    placeholders_list = ["?"] * len(insert_cols)
                    placeholders_list[lastupdated_idx] = "GETDATE()"
                    placeholders_sql = ", ".join(placeholders_list)
                    sql = f"INSERT INTO SMS_StuCourseAllocation_Approval_staffwise ({cols_sql}) VALUES ({placeholders_sql})"
                    insert_vals.pop(lastupdated_idx)
                    DB.execute(sql, insert_vals)

        return True

    @staticmethod
    def get_pending_students(filters, fee_emp_id):
        cols, status_col, _remarks_col, _fee_id_col, lib_status_col = FeeApprovalModel._resolve_staffwise_columns()
        if not status_col:
            return []

        # Previous level status columns
        adv_status_col = next((c for c in ('adv_aprrovalstatus', 'adv_approvalstatus', 'advisor_approvalstatus') if c in cols), None)
        teacher_status_col = next((c for c in ('teacher_aprrovalstatus', 'teach_aprrovalstatus', 'teach_approvalstatus', 'teacher_approvalstatus', 'teacherstatus') if c in cols), None)
        dsw_status_col = next((c for c in ('dsw_aprrovalstatus', 'dsw_approvalstatus', 'dsw_approval_status') if c in cols), None)

        def _get_status_expr(col):
            if col:
                return FeeApprovalModel._approved_expr('APP.' + col)
            return "1=1"

        sql = f"""
            SELECT * FROM (
                SELECT
                    COALESCE(NULLIF(LTRIM(RTRIM(S.enrollmentno)), ''), NULLIF(LTRIM(RTRIM(S.AdmissionNo)), '')) AS AdmissionNo,
                    S.fullname,
                    'Pending' as approval_status,
                    'On Advisor Level' as remarks,
                    1 as sort_order
                FROM SMS_Student_Mst S
                WHERE S.fk_collegeid = ? AND S.fk_degreeid = ?
                  AND EXISTS (
                      SELECT 1 FROM SMS_StuCourseAllocation SCA
                      LEFT JOIN SMS_StuCourseAllocation_Approval_staffwise APP
                        ON SCA.fk_sturegid = APP.fk_sturegid AND SCA.fk_courseid = APP.fk_courseid AND SCA.fk_exconfigid = APP.fk_exconfigid
                      LEFT JOIN SMS_DegreeCycle_Mst DC ON SCA.fk_degreecycleid = DC.pk_degreecycleid
                      WHERE SCA.fk_sturegid = S.pk_sid 
                        AND SCA.fk_dgacasessionid = ?
                        AND SCA.fk_exconfigid = ?
                        AND ({'1=1' if not filters.get('semester_id') or str(filters['semester_id']) == '0' else 'DC.fk_semesterid = ?'})
                        AND NOT ({_get_status_expr(adv_status_col)})
                  )
                
                UNION ALL

                SELECT
                    COALESCE(NULLIF(LTRIM(RTRIM(S.enrollmentno)), ''), NULLIF(LTRIM(RTRIM(S.AdmissionNo)), '')) AS AdmissionNo,
                    S.fullname,
                    'Pending' as approval_status,
                    'On Teacher Level' as remarks,
                    2 as sort_order
                FROM SMS_Student_Mst S
                WHERE S.fk_collegeid = ? AND S.fk_degreeid = ?
                  AND EXISTS (
                      SELECT 1 FROM SMS_StuCourseAllocation SCA
                      LEFT JOIN SMS_StuCourseAllocation_Approval_staffwise APP
                        ON SCA.fk_sturegid = APP.fk_sturegid AND SCA.fk_courseid = APP.fk_courseid AND SCA.fk_exconfigid = APP.fk_exconfigid
                      LEFT JOIN SMS_DegreeCycle_Mst DC ON SCA.fk_degreecycleid = DC.pk_degreecycleid
                      WHERE SCA.fk_sturegid = S.pk_sid 
                        AND SCA.fk_dgacasessionid = ?
                        AND SCA.fk_exconfigid = ?
                        AND ({'1=1' if not filters.get('semester_id') or str(filters['semester_id']) == '0' else 'DC.fk_semesterid = ?'})
                        AND ({_get_status_expr(adv_status_col)})
                        AND NOT ({_get_status_expr(teacher_status_col)})
                  )

                UNION ALL

                SELECT
                    COALESCE(NULLIF(LTRIM(RTRIM(S.enrollmentno)), ''), NULLIF(LTRIM(RTRIM(S.AdmissionNo)), '')) AS AdmissionNo,
                    S.fullname,
                    'Pending' as approval_status,
                    'On DSW Level' as remarks,
                    3 as sort_order
                FROM SMS_Student_Mst S
                WHERE S.fk_collegeid = ? AND S.fk_degreeid = ?
                  AND EXISTS (
                      SELECT 1 FROM SMS_StuCourseAllocation SCA
                      LEFT JOIN SMS_StuCourseAllocation_Approval_staffwise APP
                        ON SCA.fk_sturegid = APP.fk_sturegid AND SCA.fk_courseid = APP.fk_courseid AND SCA.fk_exconfigid = APP.fk_exconfigid
                      LEFT JOIN SMS_DegreeCycle_Mst DC ON SCA.fk_degreecycleid = DC.pk_degreecycleid
                      WHERE SCA.fk_sturegid = S.pk_sid 
                        AND SCA.fk_dgacasessionid = ?
                        AND SCA.fk_exconfigid = ?
                        AND ({'1=1' if not filters.get('semester_id') or str(filters['semester_id']) == '0' else 'DC.fk_semesterid = ?'})
                        AND ({_get_status_expr(adv_status_col)})
                        AND ({_get_status_expr(teacher_status_col)})
                        AND NOT ({_get_status_expr(dsw_status_col)})
                  )

                UNION ALL

                SELECT
                    COALESCE(NULLIF(LTRIM(RTRIM(S.enrollmentno)), ''), NULLIF(LTRIM(RTRIM(S.AdmissionNo)), '')) AS AdmissionNo,
                    S.fullname,
                    'Pending' as approval_status,
                    'On Library Level' as remarks,
                    4 as sort_order
                FROM SMS_Student_Mst S
                WHERE S.fk_collegeid = ? AND S.fk_degreeid = ?
                  AND EXISTS (
                      SELECT 1 FROM SMS_StuCourseAllocation SCA
                      LEFT JOIN SMS_StuCourseAllocation_Approval_staffwise APP
                        ON SCA.fk_sturegid = APP.fk_sturegid AND SCA.fk_courseid = APP.fk_courseid AND SCA.fk_exconfigid = APP.fk_exconfigid
                      LEFT JOIN SMS_DegreeCycle_Mst DC ON SCA.fk_degreecycleid = DC.pk_degreecycleid
                      WHERE SCA.fk_sturegid = S.pk_sid 
                        AND SCA.fk_dgacasessionid = ?
                        AND SCA.fk_exconfigid = ?
                        AND ({'1=1' if not filters.get('semester_id') or str(filters['semester_id']) == '0' else 'DC.fk_semesterid = ?'})
                        AND ({_get_status_expr(adv_status_col)})
                        AND ({_get_status_expr(teacher_status_col)})
                        AND ({_get_status_expr(dsw_status_col)})
                        AND NOT ({_get_status_expr(lib_status_col)})
                  )

                UNION ALL

                SELECT
                    COALESCE(NULLIF(LTRIM(RTRIM(S.enrollmentno)), ''), NULLIF(LTRIM(RTRIM(S.AdmissionNo)), '')) AS AdmissionNo,
                    S.fullname,
                    'Pending' as approval_status,
                    'On Fee Level' as remarks,
                    5 as sort_order
                FROM SMS_Student_Mst S
                WHERE S.fk_collegeid = ? AND S.fk_degreeid = ?
                  AND EXISTS (
                      SELECT 1 FROM SMS_StuCourseAllocation SCA
                      LEFT JOIN SMS_StuCourseAllocation_Approval_staffwise APP
                        ON SCA.fk_sturegid = APP.fk_sturegid AND SCA.fk_courseid = APP.fk_courseid AND SCA.fk_exconfigid = APP.fk_exconfigid
                      LEFT JOIN SMS_DegreeCycle_Mst DC ON SCA.fk_degreecycleid = DC.pk_degreecycleid
                      WHERE SCA.fk_sturegid = S.pk_sid 
                        AND SCA.fk_dgacasessionid = ?
                        AND SCA.fk_exconfigid = ?
                        AND ({'1=1' if not filters.get('semester_id') or str(filters['semester_id']) == '0' else 'DC.fk_semesterid = ?'})
                        AND ({_get_status_expr(adv_status_col)})
                        AND ({_get_status_expr(teacher_status_col)})
                        AND ({_get_status_expr(dsw_status_col)})
                        AND ({_get_status_expr(lib_status_col)})
                        AND NOT ({FeeApprovalModel._approved_expr('APP.' + status_col)})
                  )
            ) t
            ORDER BY AdmissionNo, sort_order
        """
        p = [filters.get('college_id'), filters.get('degree_id'), filters.get('session_id'), filters.get('exconfig_id')]
        if filters.get('semester_id') and str(filters['semester_id']) != '0': p.append(filters['semester_id'])
        
        params = p + p + p + p + p # 5 unions
        return DB.fetch_all(sql, params)

class DeanApprovalModel:
    @staticmethod
    def _resolve_staffwise_columns():
        cols = MiscAcademicsModel._table_columns('SMS_StuCourseAllocation_Approval_staffwise')
        status_col = next(
            (
                c for c in (
                    'dean_aprrovalstatus', 'dean_approvalstatus', 'dean_approval_status',
                    'deanapprovalstatus', 'deanstatus', 'dean_status'
                )
                if c in cols
            ),
            None
        )
        remarks_col = next(
            (
                c for c in (
                    'remarks_by_dean', 'dean_remarks', 'remarks_dean'
                )
                if c in cols
            ),
            None
        )
        dean_id_col = next(
            (
                c for c in (
                    'fk_deanid', 'fk_dean_id', 'deanid'
                )
                if c in cols
            ),
            None
        )
        fee_status_col = next(
            (
                c for c in (
                    'fee_aprrovalstatus', 'fee_approvalstatus', 'fee_approval_status',
                    'feeemp_aprrovalstatus', 'feeemp_approvalstatus', 'feeemp_approval_status',
                    'fee_emp_aprrovalstatus', 'fee_emp_approvalstatus', 'fee_emp_approval_status',
                    'feestatus', 'fee_status'
                )
                if c in cols
            ),
            None
        )
        return cols, status_col, remarks_col, dean_id_col, fee_status_col

    @staticmethod
    def _approved_expr(col_name):
        return f"""(
            ISNULL(TRY_CONVERT(INT, {col_name}), 0) > 0
            OR UPPER(LTRIM(RTRIM(ISNULL(CONVERT(VARCHAR(20), {col_name}), '')))) IN ('A','Y','YES','APPROVED')
        )"""

    @staticmethod
    def get_students_for_approval(filters, dean_emp_id):
        cols, status_col, remarks_col, _dean_id_col, fee_status_col = DeanApprovalModel._resolve_staffwise_columns()
        if not status_col:
            return []

        remarks_select_sql = f"MAX(CONVERT(VARCHAR(2000), APP.{remarks_col}))" if remarks_col else "NULL"

        approved_case = f"""
            CASE
                WHEN COUNT(APP.fk_courseid) = 0 THEN CAST(0 AS BIT)
                WHEN SUM(CASE WHEN {DeanApprovalModel._approved_expr('APP.' + status_col)} THEN 0 ELSE 1 END) = 0 THEN CAST(1 AS BIT)
                ELSE CAST(0 AS BIT)
            END
        """

        sql = f"""
            SELECT
                S.pk_sid,
                COALESCE(NULLIF(LTRIM(RTRIM(S.enrollmentno)), ''), NULLIF(LTRIM(RTRIM(S.AdmissionNo)), '')) AS AdmissionNo,
                S.fullname,
                {approved_case} AS approved,
                {remarks_select_sql} AS remarks
            FROM SMS_Student_Mst S
            INNER JOIN SMS_StuCourseAllocation SCA ON S.pk_sid = SCA.fk_sturegid
            LEFT JOIN SMS_StuCourseAllocation_Approval_staffwise APP
              ON SCA.fk_sturegid = APP.fk_sturegid
             AND SCA.fk_courseid = APP.fk_courseid
             AND SCA.fk_exconfigid = APP.fk_exconfigid
            LEFT JOIN SMS_DegreeCycle_Mst DC ON SCA.fk_degreecycleid = DC.pk_degreecycleid
            WHERE S.fk_collegeid = ? AND SCA.fk_dgacasessionid = ? AND S.fk_degreeid = ?
              AND SCA.fk_exconfigid = ?
        """
        params = [
            filters.get('college_id'),
            filters.get('session_id'),
            filters.get('degree_id'),
            filters.get('exconfig_id'),
        ]

        if filters.get('semester_id') and str(filters['semester_id']) != '0':
            sql += " AND DC.fk_semesterid = ?"
            params.append(filters['semester_id'])

        if filters.get('branch_id') and str(filters['branch_id']) != '0':
            sql += " AND S.fk_branchid = ?"
            params.append(filters['branch_id'])

        # Dean stage typically comes after Fee. If Fee status column exists, show only where all course rows are Fee-approved.
        if fee_status_col:
            sql += f"""
              AND NOT EXISTS (
                    SELECT 1
                    FROM SMS_StuCourseAllocation A2
                    LEFT JOIN SMS_StuCourseAllocation_Approval_staffwise APP2
                      ON A2.fk_sturegid = APP2.fk_sturegid
                     AND A2.fk_courseid = APP2.fk_courseid
                     AND A2.fk_exconfigid = APP2.fk_exconfigid
                    WHERE A2.fk_sturegid = S.pk_sid AND A2.fk_exconfigid = ?
                      AND (APP2.{fee_status_col} IS NULL OR NOT ({DeanApprovalModel._approved_expr('APP2.' + fee_status_col)}))
              )
            """
            params.append(filters.get('exconfig_id'))

        sql += " GROUP BY S.pk_sid, S.enrollmentno, S.AdmissionNo, S.fullname ORDER BY S.fullname"
        students = DB.fetch_all(sql, params)

        for stu in students:
            courses = DB.fetch_all(
                """
                SELECT
                    C.pk_courseid as course_id,
                    C.coursename,
                    C.coursecode,
                    SES.sessionname,
                    A.crhrth,
                    A.crhrpr
                FROM SMS_StuCourseAllocation A
                INNER JOIN SMS_Course_Mst C ON A.fk_courseid = C.pk_courseid
                INNER JOIN SMS_AcademicSession_Mst SES ON A.fk_dgacasessionid = SES.pk_sessionid
                LEFT JOIN SMS_DegreeCycle_Mst DC ON A.fk_degreecycleid = DC.pk_degreecycleid
                WHERE A.fk_sturegid = ? AND A.fk_exconfigid = ?
                  AND (? IS NULL OR DC.fk_semesterid = ?)
                ORDER BY C.coursename
                """,
                [stu['pk_sid'], filters.get('exconfig_id'), filters.get('semester_id') or None, filters.get('semester_id') or None],
            )
            stu['courses'] = [
                {
                    'label': f"{c.get('coursename','')} / {c.get('coursecode','')} [{(c.get('sessionname') or '').strip()} ]({c.get('crhrth',0)}+{c.get('crhrpr',0)})",
                }
                for c in courses
            ]

        return students

    @staticmethod
    def save_approvals(data, dean_emp_id, user_id):
        cols, status_col, remarks_col, dean_id_col, _fee_status_col = DeanApprovalModel._resolve_staffwise_columns()
        if not status_col:
            return False

        action = data.get('action')
        student_ids = data.getlist('student_ids')
        approved_ids = set(data.getlist('approved_ids'))
        remarks = data.getlist('remarks')
        exconfig_id = data.get('exconfig_id')

        def _safe_col(name):
            import re
            if not name:
                return None
            if not re.match(r'^[A-Za-z0-9_]+$', name):
                return None
            if name.lower() not in cols:
                return None
            return name

        status_col = _safe_col(status_col)
        remarks_col = _safe_col(remarks_col) if remarks_col else None
        dean_id_col = _safe_col(dean_id_col) if dean_id_col else None
        if not status_col:
            return False

        for i, sid in enumerate(student_ids):
            is_approved = 0 if action == 'Hold' else (1 if sid in approved_ids else 0)
            rem = (remarks[i] if i < len(remarks) else '') if remarks_col else None

            allocations = DB.fetch_all(
                "SELECT * FROM SMS_StuCourseAllocation WHERE fk_sturegid = ? AND fk_exconfigid = ?",
                [sid, exconfig_id]
            )

            for alloc in allocations:
                exists = DB.fetch_one(
                    "SELECT Pk_stucoursealloc_staffid FROM SMS_StuCourseAllocation_Approval_staffwise WHERE fk_sturegid = ? AND fk_courseid = ? AND fk_exconfigid = ?",
                    [sid, alloc['fk_courseid'], exconfig_id]
                )

                if exists:
                    sets = [
                        f"{status_col} = ?",
                        "Lastupdatedby = ?",
                        "lastupdated = GETDATE()",
                    ]
                    params = [is_approved, user_id]
                    if remarks_col:
                        sets.insert(1, f"{remarks_col} = ?")
                        params.insert(1, rem)
                    if dean_id_col:
                        sets.insert(1, f"{dean_id_col} = ?")
                        params.insert(1, dean_emp_id)

                    sql = f"""
                        UPDATE SMS_StuCourseAllocation_Approval_staffwise
                        SET {', '.join(sets)}
                        WHERE Pk_stucoursealloc_staffid = ?
                    """
                    DB.execute(sql, params + [exists['Pk_stucoursealloc_staffid']])
                else:
                    insert_cols = [
                        "fk_sturegid", "fk_courseid", "fk_degreecycleid_alloc", "fk_degreecycleid",
                        "fk_dgacasessionid_alloc", "fk_dgacasessionid", "fk_exconfigid",
                        "Lastupdatedby", "lastupdated", "fk_stucourseallocid",
                        status_col,
                    ]
                    insert_vals = [
                        sid, alloc['fk_courseid'], alloc.get('fk_degreecycleid_alloc'), alloc.get('fk_degreecycleid'),
                        alloc.get('fk_dgacasessionid_alloc'), alloc.get('fk_dgacasessionid'), exconfig_id,
                        user_id, None, alloc.get('Pk_stucourseallocid'),
                        is_approved,
                    ]
                    if remarks_col:
                        insert_cols.append(remarks_col)
                        insert_vals.append(rem)
                    if dean_id_col:
                        insert_cols.append(dean_id_col)
                        insert_vals.append(dean_emp_id)

                    lastupdated_idx = insert_cols.index("lastupdated")
                    cols_sql = ", ".join(insert_cols)
                    placeholders_list = ["?"] * len(insert_cols)
                    placeholders_list[lastupdated_idx] = "GETDATE()"
                    placeholders_sql = ", ".join(placeholders_list)
                    sql = f"INSERT INTO SMS_StuCourseAllocation_Approval_staffwise ({cols_sql}) VALUES ({placeholders_sql})"
                    insert_vals.pop(lastupdated_idx)
                    DB.execute(sql, insert_vals)

                # Sync College Dean approval back to SMS_StuCourseAllocation
                DB.execute(
                    """UPDATE SMS_StuCourseAllocation
                       SET IsCollegeApproved = ?,
                           CollegeApproveDate = CASE WHEN ? = 1 THEN GETDATE() ELSE NULL END,
                           LastUpdated = GETDATE()
                       WHERE Pk_stucourseallocid = ?""",
                    [is_approved, is_approved, alloc['Pk_stucourseallocid']]
                )

        return True

    @staticmethod
    def get_pending_students(filters, dean_emp_id):
        cols, status_col, _remarks_col, _dean_id_col, fee_status_col = DeanApprovalModel._resolve_staffwise_columns()
        if not status_col:
            return []

        sql = f"""
            SELECT
                S.pk_sid,
                COALESCE(NULLIF(LTRIM(RTRIM(S.enrollmentno)), ''), NULLIF(LTRIM(RTRIM(S.AdmissionNo)), '')) AS AdmissionNo,
                S.fullname
            FROM SMS_Student_Mst S
            INNER JOIN SMS_StuCourseAllocation SCA ON S.pk_sid = SCA.fk_sturegid
            LEFT JOIN SMS_StuCourseAllocation_Approval_staffwise APP
              ON SCA.fk_sturegid = APP.fk_sturegid
             AND SCA.fk_courseid = APP.fk_courseid
             AND SCA.fk_exconfigid = APP.fk_exconfigid
            LEFT JOIN SMS_DegreeCycle_Mst DC ON SCA.fk_degreecycleid = DC.pk_degreecycleid
            WHERE S.fk_collegeid = ? AND SCA.fk_dgacasessionid = ? AND S.fk_degreeid = ?
              AND SCA.fk_exconfigid = ?
        """
        params = [
            filters.get('college_id'),
            filters.get('session_id'),
            filters.get('degree_id'),
            filters.get('exconfig_id'),
        ]

        if filters.get('semester_id') and str(filters['semester_id']) != '0':
            sql += " AND DC.fk_semesterid = ?"
            params.append(filters['semester_id'])

        if filters.get('branch_id') and str(filters['branch_id']) != '0':
            sql += " AND S.fk_branchid = ?"
            params.append(filters['branch_id'])

        if fee_status_col:
            sql += f"""
              AND NOT EXISTS (
                    SELECT 1
                    FROM SMS_StuCourseAllocation A2
                    LEFT JOIN SMS_StuCourseAllocation_Approval_staffwise APP2
                      ON A2.fk_sturegid = APP2.fk_sturegid
                     AND A2.fk_courseid = APP2.fk_courseid
                     AND A2.fk_exconfigid = APP2.fk_exconfigid
                    WHERE A2.fk_sturegid = S.pk_sid AND A2.fk_exconfigid = ?
                      AND (APP2.{fee_status_col} IS NULL OR NOT ({DeanApprovalModel._approved_expr('APP2.' + fee_status_col)}))
              )
            """
            params.append(filters.get('exconfig_id'))

        # Pending/Rejected at Dean stage => any course row not approved.
        sql += f"""
            GROUP BY S.pk_sid, S.enrollmentno, S.AdmissionNo, S.fullname
            HAVING SUM(CASE WHEN {DeanApprovalModel._approved_expr('APP.' + status_col)} THEN 0 ELSE 1 END) > 0
            ORDER BY S.fullname
        """
        return DB.fetch_all(sql, params)

class DeanPgsApprovalModel:
    @staticmethod
    def _resolve_staffwise_columns():
        cols = MiscAcademicsModel._table_columns('SMS_StuCourseAllocation_Approval_staffwise')
        status_col = next(
            (
                c for c in (
                    'deanpgs_aprrovalstatus', 'deanpgs_approvalstatus', 'deanpgs_approval_status',
                    'dean_pgs_aprrovalstatus', 'dean_pgs_approvalstatus', 'dean_pgs_approval_status',
                    'pgsdean_aprrovalstatus', 'pgsdean_approvalstatus',
                    'deanpgsstatus', 'deanpgs_status'
                )
                if c in cols
            ),
            None
        )
        remarks_col = next(
            (
                c for c in (
                    'remarks_by_deanpgs', 'remarks_by_dean_pgs', 'deanpgs_remarks', 'dean_pgs_remarks', 'remarks_deanpgs'
                )
                if c in cols
            ),
            None
        )
        deanpgs_id_col = next(
            (
                c for c in (
                    'fk_deanpgsid', 'fk_deanpgs_id', 'deanpgsid', 'fk_dean_pgsid', 'fk_dean_pgs_id'
                )
                if c in cols
            ),
            None
        )

        # DeanPGS stage usually comes after Dean. If Dean status exists, enforce it. Otherwise fall back to Fee if present.
        dean_status_col = next(
            (
                c for c in (
                    'dean_aprrovalstatus', 'dean_approvalstatus', 'dean_approval_status',
                    'deanapprovalstatus', 'deanstatus', 'dean_status'
                )
                if c in cols
            ),
            None
        )
        fee_status_col = next(
            (
                c for c in (
                    'fee_aprrovalstatus', 'fee_approvalstatus', 'fee_approval_status',
                    'feeemp_aprrovalstatus', 'feeemp_approvalstatus', 'feeemp_approval_status',
                    'fee_emp_aprrovalstatus', 'fee_emp_approvalstatus', 'fee_emp_approval_status',
                    'feestatus', 'fee_status'
                )
                if c in cols
            ),
            None
        )
        return cols, status_col, remarks_col, deanpgs_id_col, dean_status_col, fee_status_col

    @staticmethod
    def _approved_expr(col_name):
        return f"""(
            ISNULL(TRY_CONVERT(INT, {col_name}), 0) > 0
            OR UPPER(LTRIM(RTRIM(ISNULL(CONVERT(VARCHAR(20), {col_name}), '')))) IN ('A','Y','YES','APPROVED')
        )"""

    @staticmethod
    def get_students_for_approval(filters, deanpgs_emp_id):
        cols, status_col, remarks_col, _deanpgs_id_col, dean_status_col, fee_status_col = DeanPgsApprovalModel._resolve_staffwise_columns()
        if not status_col:
            return []

        remarks_select_sql = f"MAX(CONVERT(VARCHAR(2000), APP.{remarks_col}))" if remarks_col else "NULL"

        approved_case = f"""
            CASE
                WHEN COUNT(APP.fk_courseid) = 0 THEN CAST(0 AS BIT)
                WHEN SUM(CASE WHEN {DeanPgsApprovalModel._approved_expr('APP.' + status_col)} THEN 0 ELSE 1 END) = 0 THEN CAST(1 AS BIT)
                ELSE CAST(0 AS BIT)
            END
        """

        sql = f"""
            SELECT
                S.pk_sid,
                COALESCE(NULLIF(LTRIM(RTRIM(S.enrollmentno)), ''), NULLIF(LTRIM(RTRIM(S.AdmissionNo)), '')) AS AdmissionNo,
                S.fullname,
                {approved_case} AS approved,
                {remarks_select_sql} AS remarks
            FROM SMS_Student_Mst S
            INNER JOIN SMS_StuCourseAllocation SCA ON S.pk_sid = SCA.fk_sturegid
            LEFT JOIN SMS_StuCourseAllocation_Approval_staffwise APP
              ON SCA.fk_sturegid = APP.fk_sturegid
             AND SCA.fk_courseid = APP.fk_courseid
             AND SCA.fk_exconfigid = APP.fk_exconfigid
            LEFT JOIN SMS_DegreeCycle_Mst DC ON SCA.fk_degreecycleid = DC.pk_degreecycleid
            WHERE S.fk_collegeid = ? AND SCA.fk_dgacasessionid = ? AND S.fk_degreeid = ?
              AND SCA.fk_exconfigid = ?
        """
        params = [
            filters.get('college_id'),
            filters.get('session_id'),
            filters.get('degree_id'),
            filters.get('exconfig_id'),
        ]

        if filters.get('semester_id') and str(filters['semester_id']) != '0':
            sql += " AND DC.fk_semesterid = ?"
            params.append(filters['semester_id'])

        if filters.get('branch_id') and str(filters['branch_id']) != '0':
            sql += " AND S.fk_branchid = ?"
            params.append(filters['branch_id'])

        gate_col = dean_status_col or fee_status_col
        if gate_col:
            sql += f"""
              AND NOT EXISTS (
                    SELECT 1
                    FROM SMS_StuCourseAllocation A2
                    LEFT JOIN SMS_StuCourseAllocation_Approval_staffwise APP2
                      ON A2.fk_sturegid = APP2.fk_sturegid
                     AND A2.fk_courseid = APP2.fk_courseid
                     AND A2.fk_exconfigid = APP2.fk_exconfigid
                    WHERE A2.fk_sturegid = S.pk_sid AND A2.fk_exconfigid = ?
                      AND (APP2.{gate_col} IS NULL OR NOT ({DeanPgsApprovalModel._approved_expr('APP2.' + gate_col)}))
              )
            """
            params.append(filters.get('exconfig_id'))

        sql += " GROUP BY S.pk_sid, S.enrollmentno, S.AdmissionNo, S.fullname ORDER BY S.fullname"
        students = DB.fetch_all(sql, params)

        for stu in students:
            courses = DB.fetch_all(
                """
                SELECT
                    C.pk_courseid as course_id,
                    C.coursename,
                    C.coursecode,
                    SES.sessionname,
                    A.crhrth,
                    A.crhrpr
                FROM SMS_StuCourseAllocation A
                INNER JOIN SMS_Course_Mst C ON A.fk_courseid = C.pk_courseid
                INNER JOIN SMS_AcademicSession_Mst SES ON A.fk_dgacasessionid = SES.pk_sessionid
                LEFT JOIN SMS_DegreeCycle_Mst DC ON A.fk_degreecycleid = DC.pk_degreecycleid
                WHERE A.fk_sturegid = ? AND A.fk_exconfigid = ?
                  AND (? IS NULL OR DC.fk_semesterid = ?)
                ORDER BY C.coursename
                """,
                [stu['pk_sid'], filters.get('exconfig_id'), filters.get('semester_id') or None, filters.get('semester_id') or None],
            )
            stu['courses'] = [
                {
                    'label': f"{c.get('coursename','')} / {c.get('coursecode','')} [{(c.get('sessionname') or '').strip()} ]({c.get('crhrth',0)}+{c.get('crhrpr',0)})",
                }
                for c in courses
            ]

        return students

    @staticmethod
    def save_approvals(data, deanpgs_emp_id, user_id):
        cols, status_col, remarks_col, deanpgs_id_col, _dean_status_col, _fee_status_col = DeanPgsApprovalModel._resolve_staffwise_columns()
        if not status_col:
            return False

        action = data.get('action')
        student_ids = data.getlist('student_ids')
        approved_ids = set(data.getlist('approved_ids'))
        remarks = data.getlist('remarks')
        exconfig_id = data.get('exconfig_id')

        def _safe_col(name):
            import re
            if not name:
                return None
            if not re.match(r'^[A-Za-z0-9_]+$', name):
                return None
            if name.lower() not in cols:
                return None
            return name

        status_col = _safe_col(status_col)
        remarks_col = _safe_col(remarks_col) if remarks_col else None
        deanpgs_id_col = _safe_col(deanpgs_id_col) if deanpgs_id_col else None
        if not status_col:
            return False

        for i, sid in enumerate(student_ids):
            is_approved = 0 if action == 'Hold' else (1 if sid in approved_ids else 0)
            rem = (remarks[i] if i < len(remarks) else '') if remarks_col else None

            allocations = DB.fetch_all(
                "SELECT * FROM SMS_StuCourseAllocation WHERE fk_sturegid = ? AND fk_exconfigid = ?",
                [sid, exconfig_id]
            )

            for alloc in allocations:
                exists = DB.fetch_one(
                    "SELECT Pk_stucoursealloc_staffid FROM SMS_StuCourseAllocation_Approval_staffwise WHERE fk_sturegid = ? AND fk_courseid = ? AND fk_exconfigid = ?",
                    [sid, alloc['fk_courseid'], exconfig_id]
                )

                if exists:
                    sets = [
                        f"{status_col} = ?",
                        "Lastupdatedby = ?",
                        "lastupdated = GETDATE()",
                    ]
                    params = [is_approved, user_id]
                    if remarks_col:
                        sets.insert(1, f"{remarks_col} = ?")
                        params.insert(1, rem)
                    if deanpgs_id_col:
                        sets.insert(1, f"{deanpgs_id_col} = ?")
                        params.insert(1, deanpgs_emp_id)

                    sql = f"""
                        UPDATE SMS_StuCourseAllocation_Approval_staffwise
                        SET {', '.join(sets)}
                        WHERE Pk_stucoursealloc_staffid = ?
                    """
                    DB.execute(sql, params + [exists['Pk_stucoursealloc_staffid']])
                else:
                    insert_cols = [
                        "fk_sturegid", "fk_courseid", "fk_degreecycleid_alloc", "fk_degreecycleid",
                        "fk_dgacasessionid_alloc", "fk_dgacasessionid", "fk_exconfigid",
                        "Lastupdatedby", "lastupdated", "fk_stucourseallocid",
                        status_col,
                    ]
                    insert_vals = [
                        sid, alloc['fk_courseid'], alloc.get('fk_degreecycleid_alloc'), alloc.get('fk_degreecycleid'),
                        alloc.get('fk_dgacasessionid_alloc'), alloc.get('fk_dgacasessionid'), exconfig_id,
                        user_id, None, alloc.get('Pk_stucourseallocid'),
                        is_approved,
                    ]
                    if remarks_col:
                        insert_cols.append(remarks_col)
                        insert_vals.append(rem)
                    if deanpgs_id_col:
                        insert_cols.append(deanpgs_id_col)
                        insert_vals.append(deanpgs_emp_id)

                    lastupdated_idx = insert_cols.index("lastupdated")
                    cols_sql = ", ".join(insert_cols)
                    placeholders_list = ["?"] * len(insert_cols)
                    placeholders_list[lastupdated_idx] = "GETDATE()"
                    placeholders_sql = ", ".join(placeholders_list)
                    sql = f"INSERT INTO SMS_StuCourseAllocation_Approval_staffwise ({cols_sql}) VALUES ({placeholders_sql})"
                    insert_vals.pop(lastupdated_idx)
                    DB.execute(sql, insert_vals)

        return True

    @staticmethod
    def get_pending_students(filters, deanpgs_emp_id):
        cols, status_col, _remarks_col, _deanpgs_id_col, dean_status_col, fee_status_col = DeanPgsApprovalModel._resolve_staffwise_columns()
        if not status_col:
            return []

        sql = f"""
            SELECT
                S.pk_sid,
                COALESCE(NULLIF(LTRIM(RTRIM(S.enrollmentno)), ''), NULLIF(LTRIM(RTRIM(S.AdmissionNo)), '')) AS AdmissionNo,
                S.fullname
            FROM SMS_Student_Mst S
            INNER JOIN SMS_StuCourseAllocation SCA ON S.pk_sid = SCA.fk_sturegid
            LEFT JOIN SMS_StuCourseAllocation_Approval_staffwise APP
              ON SCA.fk_sturegid = APP.fk_sturegid
             AND SCA.fk_courseid = APP.fk_courseid
             AND SCA.fk_exconfigid = APP.fk_exconfigid
            LEFT JOIN SMS_DegreeCycle_Mst DC ON SCA.fk_degreecycleid = DC.pk_degreecycleid
            WHERE S.fk_collegeid = ? AND SCA.fk_dgacasessionid = ? AND S.fk_degreeid = ?
              AND SCA.fk_exconfigid = ?
        """
        params = [
            filters.get('college_id'),
            filters.get('session_id'),
            filters.get('degree_id'),
            filters.get('exconfig_id'),
        ]

        if filters.get('semester_id') and str(filters['semester_id']) != '0':
            sql += " AND DC.fk_semesterid = ?"
            params.append(filters['semester_id'])

        if filters.get('branch_id') and str(filters['branch_id']) != '0':
            sql += " AND S.fk_branchid = ?"
            params.append(filters['branch_id'])

        gate_col = dean_status_col or fee_status_col
        if gate_col:
            sql += f"""
              AND NOT EXISTS (
                    SELECT 1
                    FROM SMS_StuCourseAllocation A2
                    LEFT JOIN SMS_StuCourseAllocation_Approval_staffwise APP2
                      ON A2.fk_sturegid = APP2.fk_sturegid
                     AND A2.fk_courseid = APP2.fk_courseid
                     AND A2.fk_exconfigid = APP2.fk_exconfigid
                    WHERE A2.fk_sturegid = S.pk_sid AND A2.fk_exconfigid = ?
                      AND (APP2.{gate_col} IS NULL OR NOT ({DeanPgsApprovalModel._approved_expr('APP2.' + gate_col)}))
              )
            """
            params.append(filters.get('exconfig_id'))

        sql += f"""
            GROUP BY S.pk_sid, S.enrollmentno, S.AdmissionNo, S.fullname
            HAVING SUM(CASE WHEN {DeanPgsApprovalModel._approved_expr('APP.' + status_col)} THEN 0 ELSE 1 END) > 0
            ORDER BY S.fullname
        """
        return DB.fetch_all(sql, params)


class RegistrarApprovalModel:
    """8th & final approval stage: Course Allocation Approval For UG/PG [By Registrar]
    Uses SMS_StuCourseAllocation_Approval_staffwise.Registrar_AprrovalStatus,
    Remarks_by_Registrar, fk_registrarid, lastupdated_registrar."""

    @staticmethod
    def _resolve_staffwise_columns():
        cols = MiscAcademicsModel._table_columns('SMS_StuCourseAllocation_Approval_staffwise')
        status_col = next((c for c in ('registrar_aprrovalstatus', 'registrar_approvalstatus') if c in cols), None)
        remarks_col = next((c for c in ('remarks_by_registrar', 'registrar_remarks') if c in cols), None)
        reg_id_col = next((c for c in ('fk_registrarid', 'registrarid') if c in cols), None)
        ts_col = next((c for c in ('lastupdated_registrar',) if c in cols), None)
        dean_status_col = next((c for c in ('dean_aprrovalstatus', 'dean_approvalstatus') if c in cols), None)
        return cols, status_col, remarks_col, reg_id_col, ts_col, dean_status_col

    @staticmethod
    def _approved_expr(col_name):
        return DeanPgsApprovalModel._approved_expr(col_name)

    @staticmethod
    def get_students_for_approval(filters, registrar_emp_id=None):
        cols, status_col, remarks_col, _reg_id_col, _ts_col, dean_status_col = RegistrarApprovalModel._resolve_staffwise_columns()
        if not status_col:
            return []

        remarks_select_sql = f"MAX(CONVERT(VARCHAR(2000), APP.{remarks_col}))" if remarks_col else "NULL"
        approved_case = f"""
            CASE
                WHEN COUNT(APP.fk_courseid) = 0 THEN CAST(0 AS BIT)
                WHEN SUM(CASE WHEN {RegistrarApprovalModel._approved_expr('APP.' + status_col)} THEN 0 ELSE 1 END) = 0 THEN CAST(1 AS BIT)
                ELSE CAST(0 AS BIT)
            END
        """
        sql = f"""
            SELECT
                S.pk_sid,
                COALESCE(NULLIF(LTRIM(RTRIM(S.enrollmentno)), ''), NULLIF(LTRIM(RTRIM(S.AdmissionNo)), '')) AS AdmissionNo,
                S.fullname,
                {approved_case} AS approved,
                {remarks_select_sql} AS remarks
            FROM SMS_Student_Mst S
            INNER JOIN SMS_StuCourseAllocation SCA ON S.pk_sid = SCA.fk_sturegid
            LEFT JOIN SMS_StuCourseAllocation_Approval_staffwise APP
              ON SCA.fk_sturegid = APP.fk_sturegid
             AND SCA.fk_courseid = APP.fk_courseid
             AND SCA.fk_exconfigid = APP.fk_exconfigid
            LEFT JOIN SMS_DegreeCycle_Mst DC ON SCA.fk_degreecycleid = DC.pk_degreecycleid
            WHERE S.fk_collegeid = ? AND SCA.fk_dgacasessionid = ? AND S.fk_degreeid = ?
              AND SCA.fk_exconfigid = ?
        """
        params = [
            filters.get('college_id'),
            filters.get('session_id'),
            filters.get('degree_id'),
            filters.get('exconfig_id'),
        ]
        if filters.get('semester_id') and str(filters['semester_id']) != '0':
            sql += " AND DC.fk_semesterid = ?"
            params.append(filters['semester_id'])
        if filters.get('branch_id') and str(filters['branch_id']) != '0':
            sql += " AND S.fk_branchid = ?"
            params.append(filters['branch_id'])
        if dean_status_col:
            sql += f"""
              AND NOT EXISTS (
                    SELECT 1
                    FROM SMS_StuCourseAllocation A2
                    LEFT JOIN SMS_StuCourseAllocation_Approval_staffwise APP2
                      ON A2.fk_sturegid = APP2.fk_sturegid
                     AND A2.fk_courseid = APP2.fk_courseid
                     AND A2.fk_exconfigid = APP2.fk_exconfigid
                    WHERE A2.fk_sturegid = S.pk_sid AND A2.fk_exconfigid = ?
                      AND (APP2.{dean_status_col} IS NULL OR NOT ({RegistrarApprovalModel._approved_expr('APP2.' + dean_status_col)}))
              )
            """
            params.append(filters.get('exconfig_id'))

        sql += " GROUP BY S.pk_sid, S.enrollmentno, S.AdmissionNo, S.fullname ORDER BY S.fullname"
        students = DB.fetch_all(sql, params)
        for stu in students:
            courses = DB.fetch_all(
                """
                SELECT C.pk_courseid as course_id, C.coursename, C.coursecode, SES.sessionname, A.crhrth, A.crhrpr
                FROM SMS_StuCourseAllocation A
                INNER JOIN SMS_Course_Mst C ON A.fk_courseid = C.pk_courseid
                INNER JOIN SMS_AcademicSession_Mst SES ON A.fk_dgacasessionid = SES.pk_sessionid
                LEFT JOIN SMS_DegreeCycle_Mst DC ON A.fk_degreecycleid = DC.pk_degreecycleid
                WHERE A.fk_sturegid = ? AND A.fk_exconfigid = ?
                  AND (? IS NULL OR DC.fk_semesterid = ?)
                ORDER BY C.coursename
                """,
                [stu['pk_sid'], filters.get('exconfig_id'), filters.get('semester_id') or None, filters.get('semester_id') or None],
            )
            stu['courses'] = [
                {'label': f"{c.get('coursename','')} / {c.get('coursecode','')} [{(c.get('sessionname') or '').strip()}]({c.get('crhrth',0)}+{c.get('crhrpr',0)})"}
                for c in courses
            ]
        return students

    @staticmethod
    def save_approvals(data, registrar_emp_id, user_id):
        import re
        cols, status_col, remarks_col, reg_id_col, ts_col, _dean_col = RegistrarApprovalModel._resolve_staffwise_columns()
        if not status_col:
            return False

        def _safe_col(name):
            if not name or not re.match(r'^[A-Za-z0-9_]+$', name) or name.lower() not in cols:
                return None
            return name

        status_col = _safe_col(status_col)
        remarks_col = _safe_col(remarks_col)
        reg_id_col = _safe_col(reg_id_col)
        ts_col = _safe_col(ts_col)
        if not status_col:
            return False

        action = (data.get('action') or '').strip().lower()
        student_ids = data.getlist('student_ids')
        approved_ids = set(data.getlist('approved_ids'))
        remarks = data.getlist('remarks')
        exconfig_id = data.get('exconfig_id')

        for i, sid in enumerate(student_ids):
            is_approved = 0 if action == 'hold' else (1 if sid in approved_ids else 0)
            rem = (remarks[i] if i < len(remarks) else '') if remarks_col else None
            allocations = DB.fetch_all(
                "SELECT * FROM SMS_StuCourseAllocation WHERE fk_sturegid = ? AND fk_exconfigid = ?",
                [sid, exconfig_id],
            )
            for alloc in allocations:
                exists = DB.fetch_one(
                    "SELECT Pk_stucoursealloc_staffid FROM SMS_StuCourseAllocation_Approval_staffwise WHERE fk_sturegid = ? AND fk_courseid = ? AND fk_exconfigid = ?",
                    [sid, alloc['fk_courseid'], exconfig_id],
                )
                if exists:
                    sets = [f"{status_col} = ?", "Lastupdatedby = ?", "lastupdated = GETDATE()"]
                    params = [is_approved, user_id]
                    if remarks_col:
                        sets.insert(1, f"{remarks_col} = ?")
                        params.insert(1, rem)
                    if reg_id_col:
                        sets.insert(1, f"{reg_id_col} = ?")
                        params.insert(1, registrar_emp_id)
                    if ts_col:
                        sets.append(f"{ts_col} = GETDATE()")
                    DB.execute(
                        f"UPDATE SMS_StuCourseAllocation_Approval_staffwise SET {', '.join(sets)} WHERE Pk_stucoursealloc_staffid = ?",
                        params + [exists['Pk_stucoursealloc_staffid']],
                    )
                else:
                    insert_cols = [
                        "fk_sturegid", "fk_courseid", "fk_degreecycleid_alloc", "fk_degreecycleid",
                        "fk_dgacasessionid_alloc", "fk_dgacasessionid", "fk_exconfigid",
                        "Lastupdatedby", "lastupdated", "fk_stucourseallocid", status_col,
                    ]
                    insert_vals = [
                        sid, alloc['fk_courseid'], alloc.get('fk_degreecycleid_alloc'), alloc.get('fk_degreecycleid'),
                        alloc.get('fk_dgacasessionid_alloc'), alloc.get('fk_dgacasessionid'), exconfig_id,
                        user_id, None, alloc.get('Pk_stucourseallocid'), is_approved,
                    ]
                    if remarks_col:
                        insert_cols.append(remarks_col)
                        insert_vals.append(rem)
                    if reg_id_col:
                        insert_cols.append(reg_id_col)
                        insert_vals.append(registrar_emp_id)
                    lastupdated_idx = insert_cols.index("lastupdated")
                    placeholders = ["?"] * len(insert_cols)
                    placeholders[lastupdated_idx] = "GETDATE()"
                    insert_vals.pop(lastupdated_idx)
                    if ts_col:
                        insert_cols.append(ts_col)
                        placeholders.append("GETDATE()")
                    DB.execute(
                        f"INSERT INTO SMS_StuCourseAllocation_Approval_staffwise ({', '.join(insert_cols)}) VALUES ({', '.join(placeholders)})",
                        insert_vals,
                    )
                # Sync Registrar final approval back to SMS_StuCourseAllocation
                DB.execute(
                    """UPDATE SMS_StuCourseAllocation
                       SET fk_UnivApproveid = CASE WHEN ? = 1 THEN 1 ELSE fk_UnivApproveid END,
                           LastUpdated = GETDATE()
                       WHERE Pk_stucourseallocid = ?""",
                    [is_approved, alloc['Pk_stucourseallocid']]
                )
        return True

    @staticmethod
    def get_pending_students(filters, registrar_emp_id=None):
        cols, status_col, _remarks_col, _reg_id_col, _ts_col, dean_status_col = RegistrarApprovalModel._resolve_staffwise_columns()
        if not status_col:
            return []
        sql = f"""
            SELECT
                S.pk_sid,
                COALESCE(NULLIF(LTRIM(RTRIM(S.enrollmentno)), ''), NULLIF(LTRIM(RTRIM(S.AdmissionNo)), '')) AS AdmissionNo,
                S.fullname
            FROM SMS_Student_Mst S
            INNER JOIN SMS_StuCourseAllocation SCA ON S.pk_sid = SCA.fk_sturegid
            LEFT JOIN SMS_StuCourseAllocation_Approval_staffwise APP
              ON SCA.fk_sturegid = APP.fk_sturegid
             AND SCA.fk_courseid = APP.fk_courseid
             AND SCA.fk_exconfigid = APP.fk_exconfigid
            LEFT JOIN SMS_DegreeCycle_Mst DC ON SCA.fk_degreecycleid = DC.pk_degreecycleid
            WHERE S.fk_collegeid = ? AND SCA.fk_dgacasessionid = ? AND S.fk_degreeid = ?
              AND SCA.fk_exconfigid = ?
        """
        params = [filters.get('college_id'), filters.get('session_id'), filters.get('degree_id'), filters.get('exconfig_id')]
        if filters.get('semester_id') and str(filters['semester_id']) != '0':
            sql += " AND DC.fk_semesterid = ?"
            params.append(filters['semester_id'])
        if filters.get('branch_id') and str(filters['branch_id']) != '0':
            sql += " AND S.fk_branchid = ?"
            params.append(filters['branch_id'])
        if dean_status_col:
            sql += f"""
              AND NOT EXISTS (
                    SELECT 1
                    FROM SMS_StuCourseAllocation A2
                    LEFT JOIN SMS_StuCourseAllocation_Approval_staffwise APP2
                      ON A2.fk_sturegid = APP2.fk_sturegid
                     AND A2.fk_courseid = APP2.fk_courseid
                     AND A2.fk_exconfigid = APP2.fk_exconfigid
                    WHERE A2.fk_sturegid = S.pk_sid AND A2.fk_exconfigid = ?
                      AND (APP2.{dean_status_col} IS NULL OR NOT ({RegistrarApprovalModel._approved_expr('APP2.' + dean_status_col)}))
              )
            """
            params.append(filters.get('exconfig_id'))
        sql += f"""
            GROUP BY S.pk_sid, S.enrollmentno, S.AdmissionNo, S.fullname
            HAVING SUM(CASE WHEN {RegistrarApprovalModel._approved_expr('APP.' + status_col)} THEN 0 ELSE 1 END) > 0
            ORDER BY S.fullname
        """
        return DB.fetch_all(sql, params)

class CourseAllocationModel:
    @staticmethod
    def get_exam_configs(degree_id, session_id=None, semester_id=None):
        sql = """
            SELECT M.pk_exconfigid as id, 
                   ISNULL(UPPER(MF.descriptiion), '') + ' ' + ISNULL(YF.description, '') + ' - ' + ISNULL(UPPER(MT.descriptiion), '') + ' ' + ISNULL(YT.description, '') as period,
                   (SELECT STUFF((SELECT ', ' + ISNULL(RTRIM(S.semester_roman), 'Sem ' + CAST(D.fk_semesterid AS VARCHAR)) + '  - ' + D.ExamType 
                                  FROM SMS_ExamConfig_Dtl D
                                  LEFT JOIN SMS_Semester_Mst S ON D.fk_semesterid = S.pk_semesterid
                                  WHERE D.fk_exconfigid = M.pk_exconfigid
                                  ORDER BY D.fk_semesterid
                                  FOR XML PATH('')), 1, 2, '')) as sem_config
            FROM SMS_ExamConfig_Mst M
            LEFT JOIN Month_Mst MF ON M.fk_monthid_from = MF.pk_MonthId
            LEFT JOIN Year_Mst YF ON M.fk_yearid_From = YF.pk_yearID
            LEFT JOIN Month_Mst MT ON M.fk_monthid_to = MT.pk_MonthId
            LEFT JOIN Year_Mst YT ON M.fk_yearid_To = YT.pk_yearID
            WHERE M.fk_degreeid = ?
        """
        params = [degree_id]
        if session_id and str(session_id) not in ['0', 'None', '']:
            sql += " AND (M.fk_sessionid = ? OR M.fk_sessionid IS NULL OR M.fk_sessionid = 0)"
            params.append(session_id)
            
        sql += " ORDER BY M.isactive DESC, M.pk_exconfigid DESC"
        rows = DB.fetch_all(sql, params)
        for r in rows:
            period = r['period'] or ''
            for m in ['JANUARY', 'FEBRUARY', 'MARCH', 'APRIL', 'MAY', 'JUNE', 'JULY', 'AUGUST', 'SEPTEMBER', 'OCTOBER', 'NOVEMBER', 'DECEMBER']:
                if m in period:
                    period = period.replace(m, m[:3])
            sem_config = r['sem_config'] or ''
            r['display_name'] = f"{period} -->{sem_config}"
        return rows

    @staticmethod
    def get_allocated_courses(sid, exconfig_id):
        sql = """
            SELECT A.Pk_stucourseallocid, C.coursecode, C.coursename, 
                   S.semester_roman + ' (' + SES.sessionname + ')' as semester_info
            FROM SMS_StuCourseAllocation A
            INNER JOIN SMS_Course_Mst C ON A.fk_courseid = C.pk_courseid
            INNER JOIN SMS_Semester_Mst S ON A.fk_degreecycleid = S.pk_semesterid
            INNER JOIN SMS_AcademicSession_Mst SES ON A.fk_dgacasessionid = SES.pk_sessionid
            WHERE A.fk_sturegid = ? AND A.fk_exconfigid = ?
        """
        return DB.fetch_all(sql, [sid, exconfig_id])

    @staticmethod
    def get_student_course_plan_for_allocation(sid):
        # Refined query to include ispassed status and exact semester formatting
        # Formatting: (2024-2025) I  <-- No space between ) and semester
        sql = """
            SELECT C.pk_courseid as fk_courseid, C.coursecode, C.coursename, 
                   '(' + LTRIM(RTRIM(SES.sessionname)) + ') ' + SEM.semester_roman as plan_semester,
                   CYC.fk_semesterid as plan_semester_id,
                   CAST(ISNULL(ALLOC.ispassed, 0) AS BIT) as is_passed
            FROM SMS_StuCourseAllocation ALLOC
            INNER JOIN SMS_Course_Mst C ON ALLOC.fk_courseid = C.pk_courseid
            INNER JOIN SMS_DegreeCycle_Mst CYC ON ALLOC.fk_degreecycleid = CYC.pk_degreecycleid
            INNER JOIN SMS_Semester_Mst SEM ON CYC.fk_semesterid = SEM.pk_semesterid
            INNER JOIN SMS_AcademicSession_Mst SES ON ALLOC.fk_dgacasessionid = SES.pk_sessionid
            WHERE ALLOC.fk_sturegid = ?
            
            UNION ALL
            
            SELECT C.pk_courseid as fk_courseid, C.coursecode, C.coursename,
                   '' as plan_semester,
                   CP.fk_semesterid as plan_semester_id,
                   0 as is_passed
            FROM Sms_course_Approval CP
            INNER JOIN SMS_Course_Mst C ON CP.fk_courseid = C.pk_courseid
            WHERE CP.fk_sturegid = ? 
              AND CP.fk_courseid NOT IN (SELECT fk_courseid FROM SMS_StuCourseAllocation WHERE fk_sturegid = ?)
            
            ORDER BY plan_semester_id, coursecode
        """
        return DB.fetch_all(sql, [sid, sid, sid])

    @staticmethod
    def allocate_courses(sid, course_ids, exconfig_id, user_id, semester_id):
        # Need degree and session from exconfig
        exconfig = DB.fetch_one("SELECT fk_sessionid, fk_degreeid FROM SMS_ExamConfig_Mst WHERE pk_exconfigid = ?", [exconfig_id])
        if not exconfig: return False
        
        # Find correct degree cycle for this degree and semester (fallback to student's current cycle)
        cycle = DB.fetch_one("SELECT TOP 1 pk_degreecycleid FROM SMS_DegreeCycle_Mst WHERE fk_degreeid = ? AND fk_semesterid = ?", [exconfig['fk_degreeid'], semester_id])
        cycle_id = cycle['pk_degreecycleid'] if cycle else DB.fetch_scalar("SELECT fk_degreecycleidcurrent FROM SMS_Student_Mst WHERE pk_sid = ?", [sid])
        if not cycle_id:
            return False

        for cid in course_ids:
            # Check if already allocated
            exists = DB.fetch_scalar("SELECT COUNT(*) FROM SMS_StuCourseAllocation WHERE fk_sturegid=? AND fk_courseid=? AND fk_exconfigid=?", [sid, cid, exconfig_id])
            if not exists:
                DB.execute("""
                    INSERT INTO SMS_StuCourseAllocation (
                        fk_sturegid, fk_courseid, fk_degreecycleid_alloc, fk_degreecycleid,
                        fk_dgacasessionid_alloc, fk_dgacasessionid, fk_exconfigid, AllocDate, Lastupdatedby
                    )
                    VALUES (?, ?, ?, ?, ?, ?, ?, GETDATE(), ?)
                """, [sid, cid, cycle_id, cycle_id, exconfig['fk_sessionid'], exconfig['fk_sessionid'], exconfig_id, str(user_id)[:15]])
        return True

    @staticmethod
    def delete_allocated_courses(sid, alloc_ids):
        if not alloc_ids: return False
        placeholders = ",".join(["?"] * len(alloc_ids))
        return DB.execute(f"DELETE FROM SMS_StuCourseAllocation WHERE fk_sturegid=? AND Pk_stucourseallocid IN ({placeholders})", [sid] + alloc_ids)

    @staticmethod
    def get_courses_not_in_plan(sid):
        # Fetch all active courses that are NOT in the student's plan
        # Format: coursecode[coursename] as per live template
        sql = """
            SELECT pk_courseid, coursecode + '[' + coursename + ']' as display_name
            FROM SMS_Course_Mst
            WHERE isobsolete = 0
              AND pk_courseid NOT IN (SELECT fk_courseid FROM Sms_course_Approval WHERE fk_sturegid = ?)
            ORDER BY coursecode
        """
        return DB.fetch_all(sql, [sid])

    @staticmethod
    def get_courses_for_allocation(filters):
        # Fast UNION over Syllabus, HOD Offerings, and Teacher Course Allocation (all scoped to degree + semester)
        degree_id = filters.get('degree_id')
        semester_id = filters.get('semester_id')
        session_id = filters.get('session_id')
        college_id = filters.get('college_id')
        if not (degree_id and semester_id):
            return []

        sql = """
            SELECT C.pk_courseid AS id,
                   LTRIM(RTRIM(C.coursename)) AS name,
                   LTRIM(RTRIM(C.coursecode)) AS code,
                   ISNULL(MAX(X.session_name), '') AS session_name
            FROM SMS_Course_Mst C
            INNER JOIN (
                -- Case 1: Mapped in syllabus for this degree/sem and active
                SELECT CD.fk_courseid, LTRIM(RTRIM(ISNULL(S.sessionname, ''))) AS session_name
                FROM SMS_Course_Mst_Dtl CD
                LEFT JOIN SMS_AcademicSession_Mst S ON CD.fk_sessionid_from = S.pk_sessionid
                WHERE CD.fk_degreeid = ? AND CD.fk_semesterid = ? AND ISNULL(CD.isactive, 1) = 1
                UNION
                -- Case 2: Explicitly offered by HOD for this session/degree/sem
                SELECT HD.fk_courseid, LTRIM(RTRIM(ISNULL(S2.sessionname, ''))) AS session_name
                FROM SMS_CourseAllocationSemesterwiseByHOD_Dtl HD
                INNER JOIN SMS_CourseAllocationSemesterwiseByHOD HM ON HD.fk_courseallocid = HM.Pk_courseallocid
                LEFT JOIN SMS_AcademicSession_Mst S2 ON HM.fk_dgacasessionid = S2.pk_sessionid
                WHERE HM.degreeid = ? AND HM.fk_semesterid = ? AND HM.fk_dgacasessionid = ? AND ISNULL(HD.courseActive, 1) = 1
                UNION
                -- Case 3: Offered in teacher course assignment for this college/session/degree/sem
                SELECT TD.fk_courseid, LTRIM(RTRIM(ISNULL(S3.sessionname, ''))) AS session_name
                FROM SMS_TCourseAlloc_Dtl TD
                INNER JOIN SMS_TCourseAlloc_Mst TM ON TD.fk_tcourseallocid = TM.pk_tcourseallocid
                LEFT JOIN SMS_AcademicSession_Mst S3 ON TM.fk_sessionid = S3.pk_sessionid
                WHERE TM.fk_degreeid = ? AND TM.fk_semesterid = ? AND TM.fk_sessionid = ? AND TM.fk_collegeid = ?
            ) X ON C.pk_courseid = X.fk_courseid
            WHERE ISNULL(C.isobsolete, 0) = 0
              AND C.coursename NOT LIKE '%to be deleted%'
              AND C.coursename NOT LIKE '%to be delete%'
            GROUP BY C.pk_courseid, C.coursename, C.coursecode
            ORDER BY C.coursename
        """
        params = [
            degree_id, semester_id,
            degree_id, semester_id, session_id,
            degree_id, semester_id, session_id, college_id,
        ]
        return DB.fetch_all(sql, params)

    @staticmethod
    def get_pg_students_for_allocation(filters):
        # Match live SMS_StuCourseAllocPG.aspx: includes students currently in that session+sem
        # OR students who have allocated courses in that session+sem (so 2024-2025 works accurately!)
        sql = """
            SELECT DISTINCT S.pk_sid, S.pk_sid as id, S.fullname, S.fullname as name,
                   S.enrollmentno, S.enrollmentno as admission_no, S.enrollmentno as AdmissionNo,
                   ISNULL((
                       SELECT STUFF((
                           SELECT ' | ' + LTRIM(RTRIM(C.coursecode))
                           FROM SMS_StuCourseAllocation A2
                           INNER JOIN SMS_DegreeCycle_Mst DC2 ON A2.fk_degreecycleid = DC2.pk_degreecycleid
                           INNER JOIN SMS_Course_Mst C ON A2.fk_courseid = C.pk_courseid
                           WHERE A2.fk_sturegid = S.pk_sid
                             AND A2.fk_dgacasessionid = ?
                             AND DC2.fk_semesterid = ?
                           ORDER BY C.coursecode DESC
                           FOR XML PATH(''), TYPE
                       ).value('.', 'NVARCHAR(MAX)'), 1, 3, '')
                   ), '') AS allocated_courses_str
            FROM SMS_Student_Mst S
            LEFT JOIN SMS_DegreeCycle_Mst DC_CURR ON S.fk_degreecycleidcurrent = DC_CURR.pk_degreecycleid
            WHERE S.fk_collegeid = ?
              AND S.fk_degreeid = ?
              AND ISNULL(S.IsRegCancel, 0) = 0
              AND (
                  EXISTS (
                      SELECT 1
                      FROM SMS_StuCourseAllocation A
                      INNER JOIN SMS_DegreeCycle_Mst DC ON A.fk_degreecycleid = DC.pk_degreecycleid
                      WHERE A.fk_sturegid = S.pk_sid
                        AND A.fk_dgacasessionid = ?
                        AND DC.fk_semesterid = ?
                  )
                  OR (S.fk_curr_session = ? AND DC_CURR.fk_semesterid = ? AND ISNULL(S.isdgcompleted, 0) = 0)
              )
        """
        params = [
            filters.get('session_id'), filters.get('semester_id'),
            filters.get('college_id'), filters.get('degree_id'),
            filters.get('session_id'), filters.get('semester_id'),
            filters.get('session_id'), filters.get('semester_id'),
        ]
        if filters.get('branch_id') and str(filters['branch_id']) not in ('0', '', 'None'):
            sql += " AND S.fk_branchid = ?"
            params.append(filters['branch_id'])
        elif filters.get('hod_branch_ids'):
            h_ids = list(filters['hod_branch_ids'])
            ph = ",".join(["?"] * len(h_ids))
            sql += f" AND S.fk_branchid IN ({ph})"
            params.extend(h_ids)
        sql += " ORDER BY S.enrollmentno ASC"
        return DB.fetch_all(sql, params)

    @staticmethod
    def get_students_for_allocation(filters):
        # Match live system count (e.g. 150 students)
        # Using fk_curr_session and joining with DegreeCycle for semester filtering.
        sql = """
            SELECT DISTINCT S.pk_sid as id, S.fullname as name, S.enrollmentno as admission_no
            FROM SMS_Student_Mst S
            INNER JOIN SMS_DegreeCycle_Mst DC ON S.fk_degreecycleidcurrent = DC.pk_degreecycleid
            WHERE S.fk_collegeid = ? 
              AND S.fk_degreeid = ?
              AND S.fk_curr_session = ?
              AND DC.fk_semesterid = ?
              AND (S.IsRegCancel IS NULL OR S.IsRegCancel = 0)
              AND (S.isdgcompleted IS NULL OR S.isdgcompleted = 0)
        """
        params = [filters.get('college_id'), filters.get('degree_id'), filters.get('session_id'), filters.get('semester_id')]

        if filters.get('branch_id') and str(filters['branch_id']) != '0':
            sql += " AND S.fk_branchid = ?"
            params.append(filters['branch_id'])
        
        sql += " ORDER BY S.fullname"
        return DB.fetch_all(sql, params)

    @staticmethod
    def save_ug_regular_allocation(filters, student_ids, course_ids, user_id):
        if not student_ids or not course_ids:
            return False, "No students or courses selected."
            
        exconfig_id = filters.get('exconfig_id')
        if not exconfig_id:
            return False, "Exam Configuration is missing."

        # Get session and degree from exconfig to ensure consistency
        exconfig = DB.fetch_one("SELECT fk_sessionid, fk_degreeid FROM SMS_ExamConfig_Mst WHERE pk_exconfigid = ?", [exconfig_id])
        if not exconfig:
            return False, "Invalid Exam Config."
            
        fk_dgacasessionid = exconfig['fk_sessionid']
        fk_degreeid = exconfig['fk_degreeid']
        fk_semesterid = filters.get('semester_id')

        fk_branchid = filters.get('branch_id')
        cycle_params = [fk_degreeid, fk_semesterid]
        cycle_sql = "SELECT TOP 1 pk_degreecycleid FROM SMS_DegreeCycle_Mst WHERE fk_degreeid = ? AND fk_semesterid = ?"
        if fk_branchid and str(fk_branchid) not in ('0', 'None', ''):
            cycle_sql_b = cycle_sql + " AND fk_branchid = ?"
            cycle_row = DB.fetch_one(cycle_sql_b, cycle_params + [fk_branchid])
        else:
            cycle_row = None
        if not cycle_row:
            cycle_row = DB.fetch_one(cycle_sql, cycle_params)
        default_cycle_id = cycle_row['pk_degreecycleid'] if cycle_row else None

        count = 0
        try:
            for sid in student_ids:
                stu_cycle = default_cycle_id or DB.fetch_scalar(
                    "SELECT fk_degreecycleidcurrent FROM SMS_Student_Mst WHERE pk_sid = ?", [sid]
                )
                if not stu_cycle:
                    continue
                for cid in course_ids:
                    # Check duplication
                    exists = DB.fetch_scalar("""
                        SELECT COUNT(*) FROM SMS_StuCourseAllocation 
                        WHERE fk_sturegid = ? AND fk_courseid = ? AND fk_exconfigid = ?
                    """, [sid, cid, exconfig_id])
                    
                    if exists == 0:
                        DB.execute("""
                            INSERT INTO SMS_StuCourseAllocation 
                            (fk_sturegid, fk_courseid, fk_degreecycleid_alloc, fk_degreecycleid,
                             fk_dgacasessionid_alloc, fk_dgacasessionid, fk_exconfigid,
                             AllocDate, Lastupdatedby, isstudentApproved)
                            VALUES (?, ?, ?, ?, ?, ?, ?, GETDATE(), ?, 1)
                        """, [sid, cid, stu_cycle, stu_cycle, fk_dgacasessionid, fk_dgacasessionid, exconfig_id, str(user_id)[:15]])
                        count += 1
            return True, f"Successfully allocated courses to {len(student_ids)} students."
        except Exception as e:
            return False, str(e)

    @staticmethod
    def get_allocated_students(filters):
        # Match Live gvStuSel: load immediately after GET STUDENT (even if Exam Config is not yet chosen),
        # scoped to College + Session + Degree + Semester (+ optional Branch & Exam Config).
        college_id = filters.get('college_id')
        session_id = filters.get('session_id')
        degree_id = filters.get('degree_id')
        semester_id = filters.get('semester_id')
        if not (college_id and session_id and degree_id and semester_id):
            return []

        exconfig_id = filters.get('exconfig_id')
        if not exconfig_id or str(exconfig_id) in ('0', 'None', ''):
            exconfig_id = None

        if exconfig_id:
            course_sub_where = "A2.fk_sturegid = S.pk_sid AND A2.fk_exconfigid = ? AND DC2.fk_semesterid = ?"
            sub_params = [exconfig_id, semester_id]
        else:
            course_sub_where = "A2.fk_sturegid = S.pk_sid AND A2.fk_dgacasessionid = ? AND DC2.fk_semesterid = ?"
            sub_params = [session_id, semester_id]

        sql = f"""
            SELECT DISTINCT S.pk_sid AS id,
                   LTRIM(RTRIM(S.fullname)) AS name,
                   COALESCE(NULLIF(LTRIM(RTRIM(S.enrollmentno)), ''), NULLIF(LTRIM(RTRIM(S.AdmissionNo)), '')) AS admission_no,
                   ISNULL((
                       SELECT STUFF((
                           SELECT ' | ' + LTRIM(RTRIM(C.coursecode))
                           FROM SMS_StuCourseAllocation A2
                           INNER JOIN SMS_Course_Mst C ON A2.fk_courseid = C.pk_courseid
                           INNER JOIN SMS_DegreeCycle_Mst DC2 ON A2.fk_degreecycleid = DC2.pk_degreecycleid
                           WHERE {course_sub_where}
                           ORDER BY A2.Pk_stucourseallocid
                           FOR XML PATH(''), TYPE
                       ).value('.', 'NVARCHAR(MAX)'), 1, 3, '')
                   ), '') AS courses
            FROM SMS_Student_Mst S
            INNER JOIN SMS_DegreeCycle_Mst DC ON S.fk_degreecycleidcurrent = DC.pk_degreecycleid
            WHERE S.fk_collegeid = ?
              AND S.fk_degreeid = ?
              AND S.fk_curr_session = ?
              AND DC.fk_semesterid = ?
              AND ISNULL(S.IsRegCancel, 0) = 0
              AND ISNULL(S.isdgcompleted, 0) = 0
        """
        params = sub_params + [college_id, degree_id, session_id, semester_id]

        if filters.get('branch_id') and str(filters['branch_id']) not in ('0', '', 'None'):
            sql += " AND S.fk_branchid = ?"
            params.append(filters['branch_id'])
        elif filters.get('hod_branch_ids'):
            h_ids = list(filters['hod_branch_ids'])
            ph = ",".join(["?"] * len(h_ids))
            sql += f" AND S.fk_branchid IN ({ph})"
            params.extend(h_ids)

        sql += " ORDER BY name"
        return DB.fetch_all(sql, params)

    @staticmethod
    def deallocate_student_courses(sid, exconfig_id, user_id, session_id=None, semester_id=None):
        if exconfig_id and str(exconfig_id) not in ('0', 'None', ''):
            return DB.execute(
                "DELETE FROM SMS_StuCourseAllocation WHERE fk_sturegid = ? AND fk_exconfigid = ?",
                [sid, exconfig_id],
            )
        if session_id and semester_id:
            return DB.execute(
                """
                DELETE A FROM SMS_StuCourseAllocation A
                INNER JOIN SMS_DegreeCycle_Mst DC ON A.fk_degreecycleid = DC.pk_degreecycleid
                WHERE A.fk_sturegid = ? AND A.fk_dgacasessionid = ? AND DC.fk_semesterid = ?
                """,
                [sid, session_id, semester_id],
            )
        return False

class AddWithModel:
    @staticmethod
    def _resolve_emp_id(user_id):
        if not user_id:
            return ''
        emp_id = DB.fetch_scalar("SELECT fk_empId FROM UM_Users_Mst WHERE pk_userId = ?", [user_id])
        return str(emp_id or user_id).strip()

    @staticmethod
    def get_teacher_requests(filters, teacher_id, processed=False):
        # Filtering logic for teacher approvals (strictly matched on session + active teacher allocation)
        sql = """
            SELECT AW.*, S.fullname, S.enrollmentno, C.coursecode, C.coursename,
                   SES.sessionname, SEM.semester_roman
            FROM SMS_CourseAdditionWithdrawal_Mst AW
            INNER JOIN SMS_Student_Mst S ON AW.fk_Stid = S.pk_sid
            INNER JOIN SMS_Course_Mst C ON AW.fk_courseid = C.pk_courseid
            INNER JOIN SMS_AcademicSession_Mst SES ON AW.fk_sessionid = SES.pk_sessionid
            INNER JOIN SMS_Semester_Mst SEM ON AW.fk_semesterid = SEM.pk_semesterid
            WHERE AW.fk_sessionid = ?
              AND ISNULL(S.IsRegCancel, 0) = 0
              AND EXISTS (
                  SELECT 1
                  FROM SMS_TCourseAlloc_Dtl DTL
                  INNER JOIN SMS_TCourseAlloc_Mst MST ON DTL.fk_tcourseallocid = MST.pk_tcourseallocid
                  WHERE MST.fk_employeeid = (SELECT fk_empId FROM UM_Users_Mst WHERE pk_userId = ?)
                    AND MST.fk_sessionid = AW.fk_sessionid
                    AND DTL.fk_courseid = AW.fk_courseid
                    AND ISNULL(DTL.Isactive, 1) = 1
              )
        """
        params = [filters.get('session_id'), teacher_id]

        if processed:
            sql += " AND AW.Teach_approv IN ('A', 'R')"
        else:
            sql += " AND (AW.Teach_approv IS NULL OR LTRIM(RTRIM(AW.Teach_approv)) = '')"

        sql += " ORDER BY AW.DateOfApply DESC, AW.Pk_AddWith DESC"
        return DB.fetch_all(sql, params)

    @staticmethod
    def approve_by_teacher(pk_id, status, remarks, user_id):
        # status: 'A' for Approved, 'R' for Rejected
        if not pk_id or not str(pk_id).strip():
            return False, 'warning', 'No course addition/withdrawal request selected to submit.'
        existing = DB.fetch_one(
            "SELECT Pk_AddWith, Teach_approv FROM SMS_CourseAdditionWithdrawal_Mst WHERE Pk_AddWith = ?",
            [pk_id]
        )
        if not existing:
            return False, 'warning', 'Addition/Withdrawal request record not found.'
        cur = (existing.get('Teach_approv') or '').strip().upper()
        if cur in ('A', 'R'):
            cur_txt = 'approved' if cur == 'A' else 'rejected'
            return False, 'warning', f'This request is already {cur_txt} by Teacher.'
        approver_emp = AddWithModel._resolve_emp_id(user_id)[:20]
        sql = """
            UPDATE SMS_CourseAdditionWithdrawal_Mst
            SET Teach_approv = ?, Remarks_By_Teach = ?, TApprov_By = ?, Teach_approv_date = GETDATE()
            WHERE Pk_AddWith = ?
        """
        DB.execute(sql, [status, (remarks or '').strip()[:200], approver_emp, pk_id])
        verb = 'approved' if status == 'A' else 'rejected'
        return True, 'success', f'Request {verb} successfully.'

    @staticmethod
    def get_major_advisor_requests(filters, advisor_id, processed=False):
        # Supports BOTH PG Major Advisor (SMS_Advisory_Committee_Dtl) AND UG Advisor (sms_AdvisoryStudentApproval)
        sql = """
            SELECT AW.*, S.fullname, S.enrollmentno, C.coursecode, C.coursename,
                   SES.sessionname, SEM.semester_roman
            FROM SMS_CourseAdditionWithdrawal_Mst AW
            INNER JOIN SMS_Student_Mst S ON AW.fk_Stid = S.pk_sid
            INNER JOIN SMS_Course_Mst C ON AW.fk_courseid = C.pk_courseid
            INNER JOIN SMS_AcademicSession_Mst SES ON AW.fk_sessionid = SES.pk_sessionid
            INNER JOIN SMS_Semester_Mst SEM ON AW.fk_semesterid = SEM.pk_semesterid
            WHERE AW.fk_sessionid = ?
              AND ISNULL(S.IsRegCancel, 0) = 0
              AND (
                  EXISTS (
                      SELECT 1 FROM SMS_Advisory_Committee_Mst ACM
                      INNER JOIN SMS_Advisory_Committee_Dtl ACD ON ACM.pk_adcid = ACD.fk_adcid
                      WHERE ACM.fk_stid = S.pk_sid
                        AND ACD.fk_empid = (SELECT fk_empId FROM UM_Users_Mst WHERE pk_userId = ?)
                        AND ACD.fk_statusid = 1
                  )
                  OR EXISTS (
                      SELECT 1 FROM sms_AdvisoryStudentApproval ASA
                      WHERE ASA.fk_sturegid = S.pk_sid
                        AND ASA.fk_empid = (SELECT fk_empId FROM UM_Users_Mst WHERE pk_userId = ?)
                        AND ASA.fk_stid = 1
                  )
              )
        """
        params = [filters.get('session_id'), advisor_id, advisor_id]

        if processed:
            sql += " AND AW.dean_approv IN ('A', 'R')"
        else:
            sql += " AND (AW.dean_approv IS NULL OR LTRIM(RTRIM(AW.dean_approv)) = '') AND AW.Teach_approv = 'A'"

        sql += " ORDER BY AW.DateOfApply DESC, AW.Pk_AddWith DESC"
        return DB.fetch_all(sql, params)

    @staticmethod
    def approve_by_major_advisor(pk_id, status, remarks, user_id):
        # Major Advisor approval updates dean_approv AND applies Addition/Withdrawal to SMS_StuCourseAllocation!
        if not pk_id or not str(pk_id).strip():
            return False, 'warning', 'No course addition/withdrawal request selected to submit.'
        existing = DB.fetch_one(
            """SELECT Pk_AddWith, fk_Stid, fk_courseid, fk_sessionid, fk_semesterid, fk_degreeid,
                      Addwith_type, crhr_th, crhr_pr, Teach_approv, dean_approv
               FROM SMS_CourseAdditionWithdrawal_Mst WHERE Pk_AddWith = ?""",
            [pk_id]
        )
        if not existing:
            return False, 'warning', 'Addition/Withdrawal request record not found.'
        cur = (existing.get('dean_approv') or '').strip().upper()
        if cur in ('A', 'R'):
            cur_txt = 'approved' if cur == 'A' else 'rejected'
            return False, 'warning', f'This request is already {cur_txt} by Major Advisor.'
        if (existing.get('Teach_approv') or '').strip().upper() != 'A':
            return False, 'warning', 'Course Teacher approval is required before Major Advisor sanction.'

        approver_emp = AddWithModel._resolve_emp_id(user_id)[:20]
        sql = """
            UPDATE SMS_CourseAdditionWithdrawal_Mst
            SET dean_approv = ?, Remarks_By_Dean = ?, DApprov_By = ?, dean_approv_date = GETDATE()
            WHERE Pk_AddWith = ?
        """
        DB.execute(sql, [status, (remarks or '').strip()[:200], approver_emp, pk_id])

        # Synchronize approved Addition or Withdrawal directly into SMS_StuCourseAllocation
        sync_note = ''
        if status == 'A':
            req_type = (existing.get('Addwith_type') or '').strip().upper()
            sid = existing['fk_Stid']
            cid = existing['fk_courseid']
            ses_id = existing['fk_sessionid']
            sem_id = existing['fk_semesterid']
            deg_id = existing['fk_degreeid']

            if req_type == 'W':
                # Withdrawal: remove allocation & staffwise rows for this course in this session/semester (if no marks exist)
                allocs = DB.fetch_all("""
                    SELECT A.Pk_stucourseallocid
                    FROM SMS_StuCourseAllocation A
                    LEFT JOIN SMS_DegreeCycle_Mst DC ON A.fk_degreecycleid_alloc = DC.pk_degreecycleid
                    WHERE A.fk_sturegid = ? AND A.fk_courseid = ? AND A.fk_dgacasessionid = ?
                      AND (? IS NULL OR DC.fk_semesterid = ?)
                """, [sid, cid, ses_id, sem_id, sem_id])
                removed = 0
                for a in allocs:
                    has_marks = DB.fetch_scalar(
                        "SELECT COUNT(*) FROM SMS_StuExamMarks_Dtl WHERE fk_stucourseallocid = ?",
                        [a['Pk_stucourseallocid']]
                    ) or 0
                    if not has_marks:
                        DB.execute("DELETE FROM SMS_StuCourseAllocation_Approval_staffwise WHERE fk_stucourseallocid = ?", [a['Pk_stucourseallocid']])
                        DB.execute("DELETE FROM SMS_StuCourseAllocation WHERE Pk_stucourseallocid = ?", [a['Pk_stucourseallocid']])
                        removed += 1
                if removed:
                    sync_note = ' Course removed from student registration.'
            elif req_type == 'A':
                # Addition: insert into SMS_StuCourseAllocation if not already allocated
                already = DB.fetch_scalar("""
                    SELECT COUNT(*) FROM SMS_StuCourseAllocation A
                    LEFT JOIN SMS_DegreeCycle_Mst DC ON A.fk_degreecycleid_alloc = DC.pk_degreecycleid
                    WHERE A.fk_sturegid = ? AND A.fk_courseid = ? AND A.fk_dgacasessionid = ?
                      AND (? IS NULL OR DC.fk_semesterid = ?)
                """, [sid, cid, ses_id, sem_id, sem_id]) or 0
                if not already:
                    stu = DB.fetch_one("SELECT fk_degreecycleidcurrent, fk_degreeid FROM SMS_Student_Mst WHERE pk_sid = ?", [sid]) or {}
                    dc_id = stu.get('fk_degreecycleidcurrent')
                    if not dc_id and deg_id and sem_id:
                        dc_id = DB.fetch_scalar(
                            "SELECT TOP 1 pk_degreecycleid FROM SMS_DegreeCycle_Mst WHERE fk_degreeid = ? AND fk_semesterid = ?",
                            [deg_id, sem_id]
                        )
                    exconfig_id = DB.fetch_scalar("""
                        SELECT TOP 1 fk_exconfigid FROM SMS_StuCourseAllocation
                        WHERE fk_sturegid = ? AND fk_dgacasessionid = ? AND fk_exconfigid IS NOT NULL
                        ORDER BY Pk_stucourseallocid DESC
                    """, [sid, ses_id]) or DB.fetch_scalar("""
                        SELECT TOP 1 pk_exconfigid FROM SMS_ExamConfig_Mst
                        WHERE fk_degreeid = ? AND fk_sessionid = ? AND ISNULL(isactive, 1) = 1
                        ORDER BY pk_exconfigid DESC
                    """, [deg_id or stu.get('fk_degreeid'), ses_id])
                    if dc_id and exconfig_id:
                        pow_row = DB.fetch_one(
                            "SELECT TOP 1 courseplan, fk_coursetypeid, crhrth, crhrpr FROM Sms_course_Approval WHERE fk_sturegid = ? AND fk_courseid = ?",
                            [sid, cid]
                        ) or {}
                        cm = DB.fetch_one("SELECT crhr_theory, crhr_practical, ISNULL(isNC, 0) AS isNC FROM SMS_Course_Mst WHERE pk_courseid = ?", [cid]) or {}
                        cp_map = {'MA': 1, 'MI': 2, 'SU': 7, 'NC': 9, 'CP': 9, 'DF': 36}
                        ctype_id = pow_row.get('fk_coursetypeid') or cp_map.get((pow_row.get('courseplan') or '').strip().upper(), 9 if cm.get('isNC') else 1)
                        th = existing.get('crhr_th') if existing.get('crhr_th') is not None else (pow_row.get('crhrth') or cm.get('crhr_theory') or 0)
                        pr = existing.get('crhr_pr') if existing.get('crhr_pr') is not None else (pow_row.get('crhrpr') or cm.get('crhr_practical') or 0)
                        DB.execute("""
                            INSERT INTO SMS_StuCourseAllocation (
                                fk_sturegid, fk_courseid, fk_degreecycleid_alloc, fk_degreecycleid,
                                fk_dgacasessionid_alloc, fk_dgacasessionid,
                                ispassed, isbacklog, isyearback, trialorder, AllocDate,
                                fk_exconfigid, isstudentApproved, stuapprovedDate,
                                IsCollegeApproved, IsAllowed, Remarks,
                                LastUpdated, Lastupdatedby, fk_coursetypeid,
                                crhrth, crhrpr, Allocated_By_Stud, crhrth1, crhrpr1
                            ) VALUES (
                                ?, ?, ?, ?,
                                ?, ?,
                                0, 0, 0, 0, GETDATE(),
                                ?, 1, GETDATE(),
                                0, 0, 'Added via Add/Drop Approval',
                                GETDATE(), ?, ?,
                                ?, ?, ?, ?, ?
                            )
                        """, [
                            sid, cid, dc_id, dc_id,
                            ses_id, ses_id,
                            exconfig_id,
                            approver_emp[:15], ctype_id,
                            th, pr, str(sid)[:8], th, pr,
                        ])
                        sync_note = ' Course added to student registration.'

        verb = 'approved' if status == 'A' else 'rejected'
        return True, 'success', f'Request {verb} successfully.{sync_note}'

    @staticmethod
    def get_add_with_status(filters):
        # filters: session_id, degree_id, semester_id, branch_id
        sql = """
            SELECT AW.*, S.fullname, S.enrollmentno as AdmissionNo, B.Branchname,
                   SEM.semester_roman, C.coursecode + ' ' + C.coursename as CourseName,
                   CASE WHEN AW.Addwith_type = 'A' THEN 'Addition' ELSE 'Withdrawal' END as RequestType,
                   AW.DateOfApply,
                   CASE WHEN AW.Teach_approv = 'A' THEN 'Approved' 
                        WHEN AW.Teach_approv = 'R' THEN 'Rejected' 
                        ELSE 'Pending' END as InstructorStatus,
                   CASE WHEN AW.dean_approv = 'A' THEN 'Approved' 
                        WHEN AW.dean_approv = 'R' THEN 'Rejected' 
                        ELSE 'Pending' END as AdvisorStatus
            FROM SMS_CourseAdditionWithdrawal_Mst AW
            INNER JOIN SMS_Student_Mst S ON AW.fk_Stid = S.pk_sid
            INNER JOIN SMS_Course_Mst C ON AW.fk_courseid = C.pk_courseid
            INNER JOIN SMS_AcademicSession_Mst SES ON AW.fk_sessionid = SES.pk_sessionid
            INNER JOIN SMS_Semester_Mst SEM ON AW.fk_semesterid = SEM.pk_semesterid
            LEFT JOIN SMS_BranchMst B ON S.fk_branchid = B.Pk_BranchId
            WHERE AW.fk_sessionid = ? AND AW.fk_degreeid = ?
        """
        params = [filters.get('session_id'), filters.get('degree_id')]
        
        if filters.get('semester_id') and str(filters['semester_id']) != '0':
            sql += " AND AW.fk_semesterid = ?"
            params.append(filters['semester_id'])
            
        if filters.get('branch_id') and str(filters['branch_id']) != '0':
            sql += " AND S.fk_branchid = ?"
            params.append(filters['branch_id'])
            
        sql += " ORDER BY AW.DateOfApply DESC"
        return DB.fetch_all(sql, params)

class ResearchModel:
    @staticmethod
    def get_students_for_mandates(filters):
        # Match live SMS_Research_PaperSubmission.aspx: Academic Session + Class matches
        # students registered in that session+semester (e.g. 2024-25 Sem IV = 2023 cohort!)
        sess_id = filters.get('session_id')
        sem_id = filters.get('semester_id')
        sql = """
            SELECT DISTINCT S.pk_sid, S.enrollmentno as AdmissionNo, S.fullname
            FROM SMS_Student_Mst S
            LEFT JOIN SMS_DegreeCycle_Mst DC_CURR ON S.fk_degreecycleidcurrent = DC_CURR.pk_degreecycleid
            WHERE S.fk_collegeid = ? AND S.fk_degreeid = ?
              AND ISNULL(S.IsRegCancel, 0) = 0
        """
        params = [filters.get('college_id'), filters.get('degree_id')]

        if sem_id and str(sem_id) not in ('0', '', 'None'):
            sql += """
              AND (
                  EXISTS (
                      SELECT 1
                      FROM SMS_StuCourseAllocation A
                      INNER JOIN SMS_DegreeCycle_Mst DC ON A.fk_degreecycleid = DC.pk_degreecycleid
                      WHERE A.fk_sturegid = S.pk_sid
                        AND A.fk_dgacasessionid = ?
                        AND DC.fk_semesterid = ?
                  )
                  OR (S.fk_curr_session = ? AND DC_CURR.fk_semesterid = ?)
              )
            """
            params.extend([sess_id, sem_id, sess_id, sem_id])
        else:
            sql += " AND S.fk_adm_session = ?"
            params.append(sess_id)

        if filters.get('branch_id') and str(filters['branch_id']) not in ('0', '', 'None'):
            sql += " AND S.fk_branchid = ?"
            params.append(filters['branch_id'])
        elif filters.get('hod_branch_ids'):
            h_ids = list(filters['hod_branch_ids'])
            ph = ",".join(["?"] * len(h_ids))
            sql += f" AND S.fk_branchid IN ({ph})"
            params.extend(h_ids)

        sql += " ORDER BY S.enrollmentno ASC"
        students = DB.fetch_all(sql, params)
        
        # Determine degree type for mandates
        stu_info = DB.fetch_one("""
            SELECT DT.isug 
            FROM SMS_Degree_Mst D 
            INNER JOIN SMS_DegreeType_Mst DT ON D.fk_degreetypeid = DT.pk_degreetypeid 
            WHERE D.pk_degreeid = ?
        """, [filters['degree_id']])
        is_phd = (stu_info and stu_info['isug'] == 'P')

        for s in students:
            # Fetch existing mandates for this student dynamically
            s['mandates'] = ResearchModel.get_student_mandates(s['pk_sid'], is_phd)
            
        return students

    @staticmethod
    def get_student_mandates(sid, is_phd=False):
        # Define dynamic types
        if is_phd:
            types = [
                {'id': 3, 'name': 'Synopsis Seminar'},
                {'id': 1, 'name': 'Comprehensive Exam'},
                {'id': 4, 'name': 'Thesis Seminar'},
                {'id': 2, 'name': 'Final Thesis Viva'}
            ]
        else:
            # Master's
            types = [
                {'id': 1, 'name': 'Comprehensive Exam'},
                {'id': 2, 'name': 'Final Thesis Viva'},
                {'id': 3, 'name': 'Synopsis Seminar'},
                {'id': 4, 'name': 'Thesis Seminar'}
            ]

        # Fetch current statuses from SMS_ResearchPaperSub_dtl
        # Combining Name and Code for 'Submitted By' column
        sql = """
            SELECT D.*, U.name + ' | ' + U.loginname as username
            FROM SMS_ResearchPaperSub_dtl D
            LEFT JOIN UM_Users_Mst U ON D.updated_by = CAST(U.pk_userId AS VARCHAR)
            WHERE D.fk_sid = ?
        """
        existing = DB.fetch_all(sql, [sid])
        existing_map = {e['fk_Coursetypeid']: e for e in existing}
        
        res = []
        for mt in types:
            ext = existing_map.get(mt['id'], {})
            res.append({
                'mandate_id': mt['id'],
                'mandate_name': mt['name'],
                'pk_Resdtl_id': ext.get('pk_Resdtl_id'),
                'is_submitted': ext.get('issubmitted', False),
                'remarks': ext.get('Remarks', ''),
                'submission_date': ext.get('submission_date', datetime.now().strftime('%d/%m/%Y')),
                'username': ext.get('username', '')
            })
        return res

    @staticmethod
    def update_mandate(sid, mandate_id, remarks, submission_date, is_submitted, user_id, filters):
        # 1. Ensure master record exists in SMS_ResearchPaperSub_Mst
        mst_id = DB.fetch_scalar("""
            SELECT pk_ResPapSub_id FROM SMS_ResearchPaperSub_Mst 
            WHERE fk_college_id=? AND fk_degree_id=? AND fk_session_id=? AND fk_branchid=?
        """, [filters['college_id'], filters['degree_id'], filters['session_id'], filters['branch_id']])
        
        if not mst_id:
            DB.execute("""
                INSERT INTO SMS_ResearchPaperSub_Mst 
                (fk_college_id, fk_degree_id, fk_session_id, fk_branchid, fk_semesterid, creation_date)
                VALUES (?, ?, ?, ?, ?, GETDATE())
            """, [filters['college_id'], filters['degree_id'], filters['session_id'], filters['branch_id'], filters['semester_id']])
            
            mst_id = DB.fetch_scalar("""
                SELECT @@IDENTITY
            """)

        # 2. Check if detail record exists
        existing_id = DB.fetch_scalar("SELECT pk_Resdtl_id FROM SMS_ResearchPaperSub_dtl WHERE fk_sid=? AND fk_Coursetypeid=? AND fk_ResPapSub_id=?", [sid, mandate_id, mst_id])
        
        if existing_id:
            sql = """
                UPDATE SMS_ResearchPaperSub_dtl 
                SET Remarks=?, submission_date=?, issubmitted=?, updated_by=?, datecurrent=GETDATE()
                WHERE pk_Resdtl_id=?
            """
            return DB.execute(sql, [remarks, submission_date, 1 if is_submitted else 0, str(user_id), existing_id])
        else:
            sql = """
                INSERT INTO SMS_ResearchPaperSub_dtl (fk_sid, fk_Coursetypeid, fk_ResPapSub_id, Remarks, submission_date, issubmitted, updated_by, datecurrent)
                VALUES (?, ?, ?, ?, ?, ?, ?, GETDATE())
            """
            return DB.execute(sql, [sid, mandate_id, mst_id, remarks, submission_date, 1 if is_submitted else 0, str(user_id)])

    @staticmethod
    def get_students_for_work_programme(filters):
        # Fetch students matching criteria with basic info
        sql = """
            SELECT S.pk_sid, S.enrollmentno as AdmissionNo, S.fullname,
                   D.degreename, B.Branchname, S.fname as fathername, S.enrollmentno,
                   C.collegename, SES.sessionname
            FROM SMS_Student_Mst S
            LEFT JOIN SMS_College_Mst C ON S.fk_collegeid = C.pk_collegeid
            LEFT JOIN SMS_Degree_Mst D ON S.fk_degreeid = D.pk_degreeid
            LEFT JOIN SMS_BranchMst B ON S.fk_branchid = B.Pk_BranchId
            LEFT JOIN SMS_AcademicSession_Mst SES ON S.fk_adm_session = SES.pk_sessionid
            WHERE S.fk_collegeid = ? AND S.fk_adm_session = ? AND S.fk_degreeid = ?
        """
        params = [filters.get('college_id'), filters.get('session_id'), filters.get('degree_id')]
        if filters.get('branch_id') and str(filters['branch_id']) != '0':
            sql += " AND S.fk_branchid = ?"
            params.append(filters['branch_id'])
            
        students_raw = DB.fetch_all(sql, params)
        
        detailed_students = []
        for s in students_raw:
            sid = s['pk_sid']
            
            # 1. Minor Field Name
            minor_field = DB.fetch_scalar("""
                SELECT B.Branchname FROM SMS_stuDiscipline_dtl D 
                INNER JOIN SMS_BranchMst B ON D.fk_desciplineidMinor = B.Pk_BranchId 
                WHERE D.fk_sturegid = ?
            """, [sid])
            
            # 2. Academic Qualifications
            qualifications = DB.fetch_all("""
                SELECT examname, yearofpassing, division, percentage, Bord_Univ, Specialization
                FROM SMS_Stu_Quali_Dtl
                WHERE fk_sid = ?
                ORDER BY fk_examid DESC
            """, [sid])
            
            # 3. Undergraduate Preparation
            ug_prep = DB.fetch_all("""
                SELECT C.coursecode, C.coursename, U.crtheory, U.crpractical, U.marks as grade
                FROM SMS_UnderGradDetail_dtl U
                INNER JOIN SMS_Course_Mst C ON U.fk_courseid = C.pk_courseid
                WHERE U.fk_sid = ?
            """, [sid])

            # 4. Previous postgraduate training
            pg_training = DB.fetch_all("""
                SELECT C.coursecode, C.coursename, P.crtheory, P.crpractical, P.marks as grade, T.coursetype as classification
                FROM SMS_PostGrad_Dtl P
                INNER JOIN SMS_Course_Mst C ON P.fk_courseid = C.pk_courseid
                LEFT JOIN SMS_CourseType_Mst T ON P.fk_coursetypeid = T.pk_coursetypeid
                WHERE P.fk_sid = ?
            """, [sid])

            # 5. Advisory Committee
            committee = AdvisoryModel.get_student_advisory_committee(sid)
            
            # 6. Approved Courses Grouped by Type
            courses_raw = DB.fetch_all("""
                SELECT A.*, C.coursecode, C.coursename, T.coursetype as type_name
                FROM Sms_course_Approval A
                INNER JOIN SMS_Course_Mst C ON A.fk_courseid = C.pk_courseid
                LEFT JOIN SMS_Coursetype_Mst T ON A.courseplanid = T.pk_coursetypeid
                WHERE A.fk_sturegid = ?
                ORDER BY A.courseplanid, C.coursecode
            """, [sid])
            
            grouped_courses = {}
            for c in courses_raw:
                plan = c['courseplan'] or 'OTHER'
                if plan not in grouped_courses: grouped_courses[plan] = []
                grouped_courses[plan].append(c)
                
            # 7. Credit Summary
            summary = {
                'major': sum((c['crhrth'] + c['crhrpr']) for c in courses_raw if c['courseplan'] == 'MA'),
                'minor': sum((c['crhrth'] + c['crhrpr']) for c in courses_raw if c['courseplan'] == 'MI'),
                'supporting': sum((c['crhrth'] + c['crhrpr']) for c in courses_raw if c['courseplan'] == 'SU'),
                'common': sum((c['crhrth'] + c['crhrpr']) for c in courses_raw if c['courseplan'] == 'CP'),
                'research': sum((c['crhrth'] + c['crhrpr']) for c in courses_raw if 'RESEARCH' in (c['type_name'] or '').upper())
            }
            summary['total'] = sum(summary.values())
            
            detailed_students.append({
                'info': s,
                'minor_field': minor_field or '',
                'committee': committee,
                'qualifications': qualifications,
                'ug_prep': ug_prep,
                'pg_training': pg_training,
                'grouped_courses': grouped_courses,
                'summary': summary
            })

        return detailed_students





class AdvisoryStatusModel:
    @staticmethod
    def get_advisory_approval_status(filters):
        # filters: college_id, session_id, degree_id, semester_id, branch_id
        sql = """
            SELECT S.pk_sid, S.enrollmentno as AdmissionNo, S.fullname, B.Branchname,
                   ACM.pk_adcid, 
                   CASE WHEN ACM.pk_adcid IS NOT NULL THEN 'YES' ELSE 'NO' END as MajorAdvisorMade,
                   CASE WHEN EXISTS(SELECT 1 FROM SMS_stuDiscipline_dtl D WHERE D.fk_sturegid = S.pk_sid) THEN 'YES' ELSE 'NO' END as SpecializationMade,
                   CASE WHEN EXISTS(SELECT 1 FROM SMS_Advisory_Committee_Dtl ACD WHERE ACD.fk_adcid = ACM.pk_adcid AND ACD.fk_statusid IN (2,3,4)) THEN 'YES' ELSE 'NO' END as MemberMinorMade,
                   
                   CASE WHEN ACM.hod_approval = 'A' THEN 'Approved [' + ISNULL(EH.empname, 'HOD') + ']'
                        WHEN ACM.hod_approval = 'R' THEN 'Rejected'
                        ELSE 'Pending' END as HodApproval,
                   CONVERT(VARCHAR, ACM.hod_date, 103) as HodApprovalDate,
                   
                   CASE WHEN ACM.college_deanapproval = 'A' THEN 'Approved [' + ISNULL(ECD.empname, 'Dean') + ']'
                        WHEN ACM.college_deanapproval = 'R' THEN 'Rejected'
                        ELSE 'Pending' END as CollegeDeanApproval,
                   CONVERT(VARCHAR, ACM.Collegedean_date, 103) as CollegeDeanApprovalDate,
                   
                   CASE WHEN ACM.app_advstatus = 'A' THEN 'Approved [' + ISNULL(EPGS.empname, 'Dean PGS') + ']'
                        WHEN ACM.app_advstatus = 'R' THEN 'Rejected'
                        ELSE 'Pending' END as DeanPgsApproval,
                   CONVERT(VARCHAR, ACM.deanpgs_date, 103) as DeanPgsApprovalDate,
                   
                   CASE WHEN EXISTS(SELECT 1 FROM Sms_course_Approval CA WHERE CA.fk_sturegid = S.pk_sid) THEN 'Created' ELSE 'NO' END as CoursePlanMade,
                   CASE WHEN ACM.approvalstatus = 'A' THEN 'Approved' 
                        WHEN ACM.approvalstatus = 'R' THEN 'Rejected'
                        ELSE 'Pending' END as CoursePlanApproval,
                   CONVERT(VARCHAR, ACM.responsedate, 103) as CoursePlanApprovalDate
            FROM SMS_Student_Mst S
            LEFT JOIN SMS_BranchMst B ON S.fk_branchid = B.Pk_BranchId
            LEFT JOIN SMS_Advisory_Committee_Mst ACM ON S.pk_sid = ACM.fk_stid
            LEFT JOIN SAL_Employee_Mst EH ON ACM.hod_id = EH.pk_empid
            LEFT JOIN SAL_Employee_Mst ECD ON ACM.collegedean_id = ECD.pk_empid
            LEFT JOIN SAL_Employee_Mst EPGS ON ACM.deanpgs_id = EPGS.pk_empid
            WHERE S.fk_collegeid = ? AND S.fk_adm_session = ? AND S.fk_degreeid = ?
        """
        params = [filters.get('college_id'), filters.get('session_id'), filters.get('degree_id')]
        
        if filters.get('branch_id') and str(filters['branch_id']) != '0':
            sql += " AND S.fk_branchid = ?"
            params.append(filters['branch_id'])
            
        sql += " ORDER BY S.fullname"
        return DB.fetch_all(sql, params)

class ThesisModel:
    @staticmethod
    def get_students_for_thesis(filters):
        # Match live SMS_StuThesis_Dtl.aspx: Academic Session + Class matches students
        # registered in that session+semester (e.g., 2024-25 Sem IV -> 2023A01M Abubakar...)
        sess_id = filters.get('session_id')
        sem_id = filters.get('semester_id')
        sql = """
            SELECT DISTINCT S.pk_sid, S.enrollmentno as AdmissionNo, S.fullname,
                   T.pk_StuThesisDtl_ID as pk_stuthesisid,
                   T.IsfeeRemitted as IsFeeRemitted,
                   T.totSem as TotalSem,
                   T.thesis_date as ThesisSubmissionDate,
                   T.Thesis_comp_date as MCDate,
                   T.Thesis_viva_date as VivaNotificationDate,
                   T.Thesis_result_date as ResultPublishDate,
                   T.Notificationno as ThesisNotificationNo,
                   T.VivaNotificationno as VivaNotificationNo,
                   T.ResultNotificationno as ResultNotificationNo,
                   T.ThesisTitle,
                   T.Adjudicator_remarks as AdjudicatorRemarks,
                   T.ReSubmission_Dtl as Resubmission,
                   T.Remarks
            FROM SMS_Student_Mst S
            LEFT JOIN SMS_Student_Thesis_Dtl T ON S.pk_sid = T.fk_sid
            LEFT JOIN SMS_DegreeCycle_Mst DC_CURR ON S.fk_degreecycleidcurrent = DC_CURR.pk_degreecycleid
            WHERE S.fk_collegeid = ? AND S.fk_degreeid = ?
              AND ISNULL(S.IsRegCancel, 0) = 0
        """
        params = [filters.get('college_id'), filters.get('degree_id')]

        if sem_id and str(sem_id) not in ('0', '', 'None'):
            sql += """
              AND (
                  EXISTS (
                      SELECT 1
                      FROM SMS_StuCourseAllocation A
                      INNER JOIN SMS_DegreeCycle_Mst DC ON A.fk_degreecycleid = DC.pk_degreecycleid
                      WHERE A.fk_sturegid = S.pk_sid
                        AND A.fk_dgacasessionid = ?
                        AND DC.fk_semesterid = ?
                  )
                  OR (S.fk_curr_session = ? AND DC_CURR.fk_semesterid = ?)
              )
            """
            params.extend([sess_id, sem_id, sess_id, sem_id])
        else:
            sql += " AND S.fk_adm_session = ?"
            params.append(sess_id)

        if filters.get('branch_id') and str(filters['branch_id']) not in ('0', '', 'None'):
            sql += " AND S.fk_branchid = ?"
            params.append(filters['branch_id'])
        elif filters.get('hod_branch_ids'):
            h_ids = list(filters['hod_branch_ids'])
            ph = ",".join(["?"] * len(h_ids))
            sql += f" AND S.fk_branchid IN ({ph})"
            params.extend(h_ids)

        sql += " ORDER BY S.enrollmentno ASC"
        return DB.fetch_all(sql, params)

    @staticmethod
    def update_thesis_detail(sid, data, user_id):
        exists = DB.fetch_scalar("SELECT COUNT(*) FROM SMS_Student_Thesis_Dtl WHERE fk_sid = ?", [sid])
        
        def clean_date(d):
            if not d or str(d).strip() == '':
                return None
            s = str(d).strip()
            for fmt in ('%d/%m/%Y', '%Y-%m-%d'):
                try:
                    return datetime.strptime(s, fmt).strftime('%Y-%m-%d')
                except ValueError:
                    continue
            return None

        params = [
            1 if data.get('is_fee_remitted') else 0,
            data.get('total_sem') or None,
            clean_date(data.get('thesis_sub_date')),
            clean_date(data.get('mc_date')),
            clean_date(data.get('viva_date')),
            clean_date(data.get('result_date')),
            data.get('thesis_not_no') or None,
            data.get('viva_not_no') or None,
            data.get('result_not_no') or None,
            data.get('thesis_title') or None,
            data.get('adjudicator_remarks') or None,
            data.get('resubmission') or None,
            data.get('remarks') or None,
        ]

        if exists:
            sql = """
                UPDATE SMS_Student_Thesis_Dtl SET
                    IsfeeRemitted=?, totSem=?, thesis_date=?,
                    Thesis_comp_date=?, Thesis_viva_date=?, Thesis_result_date=?,
                    Notificationno=?, VivaNotificationno=?, ResultNotificationno=?,
                    ThesisTitle=?, Adjudicator_remarks=?, ReSubmission_Dtl=?, Remarks=?
                WHERE fk_sid=?
            """
            params.append(sid)
            return DB.execute(sql, params)
        else:
            sql = """
                INSERT INTO SMS_Student_Thesis_Dtl (
                    IsfeeRemitted, totSem, thesis_date,
                    Thesis_comp_date, Thesis_viva_date, Thesis_result_date,
                    Notificationno, VivaNotificationno, ResultNotificationno,
                    ThesisTitle, Adjudicator_remarks, ReSubmission_Dtl, Remarks,
                    fk_sid
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """
            params.append(sid)
            return DB.execute(sql, params)

class AdvisorAllocationModel:
    @staticmethod
    @staticmethod
    def get_teachers_for_dropdown(college_id):
        # Format: Name || Code || Department || Specialization
        if not college_id:
            return []
            
        # Get loc_id of the college
        loc_id = DB.fetch_scalar("SELECT fk_locid FROM SMS_College_Mst WHERE pk_collegeid = ?", [college_id])
        if not loc_id:
            return []

        sql = """
            SELECT E.pk_empid as id,
                   E.empname + ' || ' + E.empcode
                   + ' || ' + ISNULL(DP.description, '')
                   + ' || ' + ISNULL(B.Branchname, '') as display_name
            FROM SAL_Employee_Mst E
            INNER JOIN SAL_Designation_Mst DSG ON E.fk_desgid = DSG.pk_desgid
            LEFT JOIN Department_Mst DP ON E.fk_deptid = DP.pk_deptid
            LEFT JOIN SMS_BranchMst B ON TRY_CAST(E.fK_PDesignspecId AS INT) = B.Pk_BranchId
            WHERE (E.employeeleftstatus IS NULL OR E.employeeleftstatus = 'N')
              AND E.fk_locid = ?
              AND DSG.isteaching = 1
              AND DSG.designation NOT LIKE '%School%'
              AND DSG.designation NOT LIKE '%Campus School%'
              AND DSG.designation NOT LIKE '%Nursery Teacher%'
              AND DSG.designation NOT LIKE '%Primary Teacher%'
            ORDER BY E.empname
        """
        return DB.fetch_all(sql, [loc_id])

    @staticmethod
    def get_students_for_advisor_allocation(filters):
        # Filters: college_id, session_id, degree_id, branch_id
        sql = """
            SELECT S.pk_sid as id, S.fullname as name, 
                   COALESCE(NULLIF(LTRIM(RTRIM(S.enrollmentno)), ''), NULLIF(LTRIM(RTRIM(S.AdmissionNo)), '')) AS admission_no,
                   ISNULL(EM.empname + ' || ' + EM.empcode, 'No Advisor Assigned') as advisor_name
            FROM SMS_Student_Mst S
            LEFT JOIN SMS_StuGuideAlloc_Dtl AD ON S.pk_sid = AD.fk_sturegid
            LEFT JOIN SMS_StuGuideAlloc_Mst AM ON AD.fk_stuguide_alloc = AM.pk_stuguide_alloc 
                 AND AM.fk_sessionid = S.fk_adm_session 
                 AND AM.fk_degreeid = S.fk_degreeid
            LEFT JOIN SAL_Employee_Mst EM ON AM.fk_empid = EM.pk_empid
            WHERE S.fk_collegeid = ? 
              AND S.fk_adm_session = ? 
              AND S.fk_degreeid = ?
              AND (S.IsRegCancel IS NULL OR S.IsRegCancel = 0)
              AND (S.isdgcompleted IS NULL OR S.isdgcompleted = 0)
        """
        params = [filters.get('college_id'), filters.get('session_id'), filters.get('degree_id')]
        
        if filters.get('branch_id') and str(filters['branch_id']) != '0':
            sql += " AND S.fk_branchid = ?"
            params.append(filters['branch_id'])
            
        sql += " ORDER BY S.fullname"
        return DB.fetch_all(sql, params)

    @staticmethod
    def save_advisor_allocation(filters, student_ids, teacher_id, user_id):
        if not student_ids or not teacher_id:
            return False, "Please select students and a teacher."
            
        conn = DB.get_connection()
        cursor = conn.cursor()
        try:
            # 1. Get or Create Master record for this teacher/degree/session context
            college_id = filters.get('college_id')
            session_id = filters.get('session_id')
            degree_id = filters.get('degree_id')
            branch_id = filters.get('branch_id') or 0
            
            cursor.execute("""
                SELECT pk_stuguide_alloc FROM SMS_StuGuideAlloc_Mst 
                WHERE fk_empid = ? AND fk_collegeid = ? AND fk_degreeid = ? AND fk_sessionid = ?
            """, [teacher_id, college_id, degree_id, session_id])
            mst_row = cursor.fetchone()
            
            if mst_row:
                mst_id = mst_row[0]
            else:
                cursor.execute("""
                    INSERT INTO SMS_StuGuideAlloc_Mst (fk_empid, fk_collegeid, fk_degreeid, fk_branchid, fk_sessionid)
                    VALUES (?, ?, ?, ?, ?)
                """, [teacher_id, college_id, degree_id, branch_id, session_id])
                cursor.execute("SELECT SCOPE_IDENTITY()")
                mst_id = cursor.fetchone()[0]

            # 2. Assign students to this master record
            for sid in student_ids:
                # Targeted delete: Remove student from any advisor allocation for THIS degree and session
                cursor.execute("""
                    DELETE D FROM SMS_StuGuideAlloc_Dtl D
                    INNER JOIN SMS_StuGuideAlloc_Mst M ON D.fk_stuguide_alloc = M.pk_stuguide_alloc
                    WHERE D.fk_sturegid = ? AND M.fk_degreeid = ? AND M.fk_sessionid = ?
                """, [sid, degree_id, session_id])
                
                cursor.execute("""
                    INSERT INTO SMS_StuGuideAlloc_Dtl (fk_stuguide_alloc, fk_sturegid, Updated_by)
                    VALUES (?, ?, ?)
                """, [mst_id, sid, str(user_id)])
            
            conn.commit()
            return True, f"Advisor successfully allocated to {len(student_ids)} students."
        except Exception as e:
            conn.rollback()
            return False, f"Error saving allocation: {str(e)}"
        finally:
            conn.close()

class IGradeModel:
    @staticmethod
    def _resolve_emp_id(user_id):
        if not user_id:
            return ''
        emp_id = DB.fetch_scalar("SELECT fk_empId FROM UM_Users_Mst WHERE pk_userId = ?", [user_id])
        return str(emp_id or user_id).strip()

    @staticmethod
    def get_teacher_requests(filters, teacher_id, processed=False):
        # Strictly I-Grade requests (app_type = 'I'), excluding Rechecking ('RE')
        sql = """
            SELECT IG.*, S.fullname, S.enrollmentno as AdmissionNo, C.coursecode, C.coursename,
                   C.crhr_theory as crhr_th, C.crhr_practical as crhr_pr,
                   D.degreename, B.Branchname, SEM.semester_roman
            FROM SMS_Igrade_Mst IG
            INNER JOIN SMS_Student_Mst S ON IG.fk_Stid = S.pk_sid
            INNER JOIN SMS_Course_Mst C ON IG.fk_courseid = C.pk_courseid
            INNER JOIN SMS_AcademicSession_Mst SES ON IG.fk_sessionid = SES.pk_sessionid
            INNER JOIN SMS_Semester_Mst SEM ON IG.fk_semesterid = SEM.pk_semesterid
            LEFT JOIN SMS_Degree_Mst D ON IG.fk_degreeid = D.pk_degreeid
            LEFT JOIN SMS_BranchMst B ON S.fk_branchid = B.Pk_BranchId
            WHERE IG.fk_sessionid = ?
              AND LTRIM(RTRIM(ISNULL(IG.app_type, 'I'))) = 'I'
              AND ISNULL(S.IsRegCancel, 0) = 0
              AND EXISTS (
                SELECT 1
                FROM SMS_TCourseAlloc_Dtl DTL
                INNER JOIN SMS_TCourseAlloc_Mst MST ON DTL.fk_tcourseallocid = MST.pk_tcourseallocid
                WHERE MST.fk_employeeid = (SELECT fk_empId FROM UM_Users_Mst WHERE pk_userId = ?)
                  AND MST.fk_sessionid = IG.fk_sessionid
                  AND MST.fk_collegeid = S.fk_collegeid
                  AND MST.fk_degreeid = IG.fk_degreeid
                  AND DTL.fk_courseid = IG.fk_courseid
                  AND ISNULL(DTL.Isactive, 1) = 1
              )
        """
        params = [filters.get('session_id'), teacher_id]

        if processed:
            sql += " AND IG.Teach_approv IN ('A', 'R')"
        else:
            sql += " AND (IG.Teach_approv IS NULL OR LTRIM(RTRIM(IG.Teach_approv)) = '')"

        sql += " ORDER BY IG.DateOfApply DESC, IG.Pk_Ig DESC"
        return DB.fetch_all(sql, params)

    @staticmethod
    def approve_by_teacher(pk_id, status, remarks, user_id):
        # status: 'A' for Approved, 'R' for Rejected
        if not pk_id or not str(pk_id).strip():
            return False, 'warning', 'No I-Grade request selected to submit.'
        existing = DB.fetch_one("SELECT Pk_Ig, Teach_approv FROM SMS_Igrade_Mst WHERE Pk_Ig = ?", [pk_id])
        if not existing:
            return False, 'warning', 'I-Grade request record not found.'
        cur = (existing.get('Teach_approv') or '').strip().upper()
        if cur in ('A', 'R'):
            cur_txt = 'approved' if cur == 'A' else 'rejected'
            return False, 'warning', f'This I-Grade request is already {cur_txt} by Teacher.'
        approver_emp = IGradeModel._resolve_emp_id(user_id)[:20]
        sql = """
            UPDATE SMS_Igrade_Mst
            SET Teach_approv = ?, Remarks_By_Teach = ?, TApprov_By = ?, Teacher_approvedate = GETDATE()
            WHERE Pk_Ig = ?
        """
        DB.execute(sql, [status, (remarks or '').strip()[:200], approver_emp, pk_id])
        verb = 'approved' if status == 'A' else 'rejected'
        return True, 'success', f'I-Grade request {verb} successfully.'

    @staticmethod
    def get_dean_requests(filters, processed=False):
        # Dean PGS requests - strictly I-Grade (app_type='I') & Teacher-approved
        sql = """
            SELECT IG.*, S.fullname, S.enrollmentno as AdmissionNo, C.coursecode, C.coursename,
                   C.crhr_theory as crhr_th, C.crhr_practical as crhr_pr,
                   D.degreename, B.Branchname, SEM.semester_roman
            FROM SMS_Igrade_Mst IG
            INNER JOIN SMS_Student_Mst S ON IG.fk_Stid = S.pk_sid
            INNER JOIN SMS_Course_Mst C ON IG.fk_courseid = C.pk_courseid
            INNER JOIN SMS_AcademicSession_Mst SES ON IG.fk_sessionid = SES.pk_sessionid
            INNER JOIN SMS_Semester_Mst SEM ON IG.fk_semesterid = SEM.pk_semesterid
            LEFT JOIN SMS_Degree_Mst D ON IG.fk_degreeid = D.pk_degreeid
            LEFT JOIN SMS_BranchMst B ON S.fk_branchid = B.Pk_BranchId
            WHERE IG.fk_sessionid = ?
              AND LTRIM(RTRIM(ISNULL(IG.app_type, 'I'))) = 'I'
              AND ISNULL(S.IsRegCancel, 0) = 0
        """
        params = [filters.get('session_id')]

        if processed:
            sql += " AND IG.dean_approv IN ('A', 'R')"
        else:
            sql += " AND IG.Teach_approv = 'A' AND (IG.dean_approv IS NULL OR LTRIM(RTRIM(IG.dean_approv)) = '')"

        sql += " ORDER BY IG.DateOfApply DESC, IG.Pk_Ig DESC"
        return DB.fetch_all(sql, params)

    @staticmethod
    def approve_by_dean(pk_id, status, remarks, user_id):
        if not pk_id or not str(pk_id).strip():
            return False, 'warning', 'No I-Grade request selected to submit.'
        existing = DB.fetch_one(
            "SELECT Pk_Ig, fk_Stid, fk_courseid, fk_sessionid, Teach_approv, dean_approv FROM SMS_Igrade_Mst WHERE Pk_Ig = ?",
            [pk_id]
        )
        if not existing:
            return False, 'warning', 'I-Grade request record not found.'
        cur = (existing.get('dean_approv') or '').strip().upper()
        if cur in ('A', 'R'):
            cur_txt = 'approved' if cur == 'A' else 'rejected'
            return False, 'warning', f'This I-Grade request is already {cur_txt} by Dean PGS.'
        if (existing.get('Teach_approv') or '').strip().upper() != 'A':
            return False, 'warning', 'Course Teacher approval is required before Dean PGS sanction.'

        approver_emp = IGradeModel._resolve_emp_id(user_id)[:20]
        is_final = 1 if status == 'A' else 0
        sql = """
            UPDATE SMS_Igrade_Mst
            SET dean_approv = ?, Remarks_By_Dean = ?, DApprov_By = ?, dean_approvdate = GETDATE(),
                Is_finalApproved = ?
            WHERE Pk_Ig = ?
        """
        DB.execute(sql, [status, (remarks or '').strip()[:200], approver_emp, is_final, pk_id])

        # Sync final Dean PGS I-Grade approval to SMS_StuCourseAllocation.Is_Igrade
        if status == 'A':
            DB.execute("""
                UPDATE SMS_StuCourseAllocation
                SET Is_Igrade = 1, LastUpdated = GETDATE()
                WHERE fk_sturegid = ? AND fk_courseid = ? AND fk_dgacasessionid = ?
            """, [existing['fk_Stid'], existing['fk_courseid'], existing['fk_sessionid']])

        verb = 'approved' if status == 'A' else 'rejected'
        return True, 'success', f'I-Grade request {verb} by Dean PGS successfully.'

    @staticmethod
    def get_igrade_status(filters):
        sql = """
            SELECT IG.*, S.fullname, S.enrollmentno as AdmissionNo, B.Branchname,
                   SEM.semester_roman, C.coursecode + ' ' + C.coursename as CourseName,
                   C.crhr_theory as crhr_th, C.crhr_practical as crhr_pr,
                   CASE WHEN IG.Teach_approv = 'A' THEN 'Approved [' + ISNULL(ET.empname, 'Teacher') + ']'
                        WHEN IG.Teach_approv = 'R' THEN 'Rejected'
                        ELSE 'Pending' END as TeacherStatus,
                   CONVERT(VARCHAR, IG.Teacher_approvedate, 103) as TeacherDate,
                   CASE WHEN IG.dean_approv = 'A' THEN 'Approved [' + ISNULL(ED.empname, 'Dean') + ']'
                        WHEN IG.dean_approv = 'R' THEN 'Rejected'
                        ELSE 'Pending' END as DeanStatus,
                   CONVERT(VARCHAR, IG.dean_approvdate, 103) as DeanDate,
                   (SELECT TOP 1 F.ReceptNo + ' [' + CONVERT(VARCHAR, F.Paydate, 103) + ']'
                    FROM FMS_Feecollection_Mst F
                    INNER JOIN FMS_Feecollection_Dtls FD ON F.Pk_colId = FD.Fk_colId
                    WHERE F.Fk_Sid = IG.fk_Stid
                      AND FD.Fk_Headid IN (32, 83) -- I Grade Fees
                      AND ISNULL(F.Iscancel, 0) = 0
                    ORDER BY F.Paydate DESC) as FeePaidInfo
            FROM SMS_Igrade_Mst IG
            INNER JOIN SMS_Student_Mst S ON IG.fk_Stid = S.pk_sid
            INNER JOIN SMS_Course_Mst C ON IG.fk_courseid = C.pk_courseid
            INNER JOIN SMS_AcademicSession_Mst SES ON IG.fk_sessionid = SES.pk_sessionid
            INNER JOIN SMS_Semester_Mst SEM ON IG.fk_semesterid = SEM.pk_semesterid
            LEFT JOIN SMS_BranchMst B ON S.fk_branchid = B.Pk_BranchId
            LEFT JOIN SAL_Employee_Mst ET ON LTRIM(RTRIM(IG.TApprov_By)) = ET.pk_empid
            LEFT JOIN SAL_Employee_Mst ED ON LTRIM(RTRIM(IG.DApprov_By)) = ED.pk_empid
            WHERE IG.fk_sessionid = ? AND IG.fk_degreeid = ?
              AND LTRIM(RTRIM(ISNULL(IG.app_type, 'I'))) = 'I'
        """
        params = [filters.get('session_id'), filters.get('degree_id')]
        
        if filters.get('semester_id') and str(filters['semester_id']) != '0':
            sql += " AND IG.fk_semesterid = ?"
            params.append(filters['semester_id'])
            
        if filters.get('branch_id') and str(filters['branch_id']) != '0':
            sql += " AND S.fk_branchid = ?"
            params.append(filters['branch_id'])
            
        sql += " ORDER BY IG.DateOfApply DESC"
        return DB.fetch_all(sql, params)

class BatchModel:
    @staticmethod
    def get_batches(college_id, degree_id, semester_id, type_tp, session_id=None):
        # type_tp: 'T' for Theory, 'P' for Practical
        # Dynamically resolve the theory/practical column name
        batch_cols = [c['COLUMN_NAME'] for c in AcademicsModel._get_table_columns_info('SMS_Batch_Mst')]
        type_col = AcademicsModel._pick_batch_type_column(batch_cols) or 'theory_Practical'
        type_col_q = AcademicsModel._quote_ident(type_col)
        is_theory = str(type_tp).upper() in ('T', 'TH', 'THEORY')

        # Try FK-based lookup first to get actual stored type ID
        fk_info = AcademicsModel._get_batch_type_fk_info()
        type_filter = ""
        type_params = []
        if fk_info:
            ref_table = fk_info['ref_table']
            ref_col = fk_info['ref_col']
            parent_col = fk_info['parent_col']
            cols = AcademicsModel._get_table_columns_info(ref_table)
            col_list = [c['COLUMN_NAME'] for c in cols]
            name_col = AcademicsModel._pick_column(col_list, ['typename', 'type', 'name', 'description', 'theory_practical'])
            if name_col:
                ref_table_q = AcademicsModel._quote_ident(ref_table)
                name_col_q = AcademicsModel._quote_ident(name_col)
                ref_col_q = AcademicsModel._quote_ident(ref_col)
                parent_col_q = AcademicsModel._quote_ident(parent_col)
                # Find the type record matching Theory or Practical
                keyword = 'theory' if is_theory else 'practical'
                type_rows = DB.fetch_all(
                    f"SELECT {ref_col_q} as id FROM {ref_table_q} WHERE LOWER({name_col_q}) LIKE ?",
                    [f'%{keyword}%']
                )
                if type_rows:
                    placeholders = ','.join(['?' for _ in type_rows])
                    type_ids = [r['id'] for r in type_rows]
                    type_filter = f"AND M.{parent_col_q} IN ({placeholders})"
                    type_params = type_ids
                    type_col_q = parent_col_q

        if not type_filter:
            # Fallback: flexible string/int matching
            if is_theory:
                type_filter = f"""AND (
                    UPPER(LTRIM(RTRIM(CAST(M.{type_col_q} as varchar(20))))) IN ('T','TH','THEORY')
                    OR TRY_CONVERT(int, M.{type_col_q}) = 1
                )"""
            else:
                type_filter = f"""AND (
                    UPPER(LTRIM(RTRIM(CAST(M.{type_col_q} as varchar(20))))) IN ('P','PR','PRACTICAL')
                    OR TRY_CONVERT(int, M.{type_col_q}) = 0
                )"""

        rows = []
        if session_id and str(session_id).isdigit() and int(session_id) > 0:
            sql_sess = f"""
                SELECT D.pk_batchdtl as id, LTRIM(RTRIM(D.name_of_batch)) as name
                FROM SMS_Batch_Dtl D
                INNER JOIN SMS_Batch_Mst M ON D.fk_batchid = M.pk_batchid
                WHERE M.fk_sessionid = ? AND M.fk_collegeid = ? AND M.fk_degreeid = ?
                  AND M.fk_semesterid = ? {type_filter}
                ORDER BY D.pk_batchdtl ASC
            """
            rows = DB.fetch_all(sql_sess, [int(session_id), college_id, degree_id, semester_id] + type_params)
        if not rows:
            # Fall back strictly to the SINGLE latest SMS_Batch_Mst row (never mixing legacy names across old sessions!)
            latest_bid = DB.fetch_scalar(f"""
                SELECT TOP 1 M.pk_batchid
                FROM SMS_Batch_Mst M
                WHERE M.fk_collegeid = ? AND M.fk_degreeid = ?
                  AND M.fk_semesterid = ? {type_filter}
                ORDER BY M.fk_sessionid DESC, M.pk_batchid DESC
            """, [college_id, degree_id, semester_id] + type_params)
            if latest_bid:
                rows = DB.fetch_all("""
                    SELECT D.pk_batchdtl as id, LTRIM(RTRIM(D.name_of_batch)) as name
                    FROM SMS_Batch_Dtl D
                    WHERE D.fk_batchid = ?
                    ORDER BY D.pk_batchdtl ASC
                """, [latest_bid])
        seen = set()
        final_batches = []
        for r in rows:
            key = (r['name'] or '').strip().upper()
            if key and key not in seen:
                final_batches.append(r)
                seen.add(key)
        return final_batches

    @staticmethod
    def get_students_for_batch(filters):
        # Filters: college_id, session_id, degree_id, semester_id, type_tp, batch_id
        type_tp = filters.get('type_tp', 'T')
        batch_col = 'fk_batchid_Th' if type_tp == 'T' else 'fk_batchid_Pr'

        sql = f"""
            SELECT S.pk_sid, S.fullname, S.AdmissionNo, S.enrollmentno,
                   BD.name_of_batch as BatchName, S.{batch_col} as CurrentBatchId,
                   0 as AttCount
            FROM SMS_Student_Mst S
            LEFT JOIN SMS_Batch_Dtl BD ON S.{batch_col} = BD.pk_batchdtl
            WHERE S.fk_collegeid = ? AND S.fk_adm_session = ? AND S.fk_degreeid = ?
        """
        params = [filters['college_id'], filters['session_id'], filters['degree_id']]

        if filters.get('branch_id') and str(filters['branch_id']) != '0':
            sql += " AND S.fk_branchid = ?"
            params.append(filters['branch_id'])

        batch_id = filters.get('batch_id')
        if batch_id and str(batch_id) not in ('0', ''):
            sql += f" AND S.{batch_col} = ?"
            params.append(batch_id)

        sql += " ORDER BY S.fullname"
        return DB.fetch_all(sql, params)

    @staticmethod
    def assign_batch(student_ids, batch_id, type_tp):
        batch_col = 'fk_batchid_Th' if type_tp == 'T' else 'fk_batchid_Pr'
        if not student_ids: return True
        
        sql = f"UPDATE SMS_Student_Mst SET {batch_col} = ? WHERE pk_sid IN ({','.join(['?' for _ in student_ids])})"
        return DB.execute(sql, [batch_id] + student_ids)

    @staticmethod
    def get_batch_report(filters):
        # Similar to get_students_for_batch but used for final reporting
        type_tp = filters.get('type_tp', 'T')
        batch_col = 'fk_batchid_Th' if type_tp == 'T' else 'fk_batchid_Pr'
        
        sql = f"""
            SELECT S.fullname, S.AdmissionNo, S.enrollmentno,
                   BD.name_of_batch as BatchName
            FROM SMS_Student_Mst S
            LEFT JOIN SMS_Batch_Dtl BD ON S.{batch_col} = BD.pk_batchdtl
            WHERE S.fk_collegeid = ? AND S.fk_adm_session = ? AND S.fk_degreeid = ?
        """
        params = [filters['college_id'], filters['session_id'], filters['degree_id']]
        
        if filters.get('semester_id') and str(filters['semester_id']) != '0':
            # Note: student master doesn't have current semester, usually linked via course allocation
            # but for basic batch listing, we rely on degree/session
            pass

        if filters.get('batch_id') and str(filters['batch_id']) not in ('0', ''):
            sql += f" AND S.{batch_col} = ?"
            params.append(filters['batch_id'])

        sql += " ORDER BY BD.name_of_batch, S.fullname"
        return DB.fetch_all(sql, params)


class AcademicsDashboardModel:
    """Role-aware Highcharts statistics engine for Admission & Academics Home (MID=55).
    Adapts KPIs, filters, and all 6 interactive charts strictly to the logged-in user's scope:
      - Teacher    : My Assigned Courses, My Students (599/699 advisee-scoped), Marks & Attendance graphs
      - HOD        : Department-only courses, faculty workload, marks pipeline & dept admissions
      - Dean       : Whole College statistics (strictly scoped to Dean's college(s))
      - Dean PGS   : Whole University PG & Ph.D. students ONLY
      - University : Whole University (Admin / Registrar / COE / VC)
    """

    @staticmethod
    def get_filter_lookups(scope=None):
        role = (scope or {}).get('role', 'university')
        sessions = DB.fetch_all("""
            SELECT pk_sessionid AS id, LTRIM(RTRIM(sessionname)) AS name, sessionorder
            FROM SMS_AcademicSession_Mst
            ORDER BY sessionorder DESC, pk_sessionid DESC
        """)
        if role == 'teacher':
            return sessions, [], []

        col_where = ["1=1"]
        col_params = []
        cids = (scope or {}).get('college_ids') or []
        if role in ('dean', 'office_loc') and cids:
            col_where.append(f"pk_collegeid IN ({','.join(['?'] * len(cids))})")
            col_params.extend(cids)
        colleges = DB.fetch_all(f"""
            SELECT pk_collegeid AS id, LTRIM(RTRIM(collegename)) AS name
            FROM SMS_College_Mst
            WHERE {' AND '.join(col_where)}
            ORDER BY collegename ASC
        """, col_params) if role not in ('hod',) else []

        deg_where = ["D.degreename NOT LIKE '%---%'"]
        deg_params = []
        if role == 'dean_pgs':
            from app.models.dashboard_scope import DashboardScopeModel
            deg_where.append(DashboardScopeModel.pg_degree_sql('D'))
        elif role in ('dean', 'office_loc') and cids:
            deg_where.append(f"EXISTS (SELECT 1 FROM SMS_CollegeDegreeBranchMap_Mst M WHERE M.fk_Degreeid = D.pk_degreeid AND M.fk_CollegeId IN ({','.join(['?'] * len(cids))}))")
            deg_params.extend(cids)
        elif role == 'hod':
            br_ids = (scope or {}).get('branch_ids') or []
            hr_ids = (scope or {}).get('hr_dept_ids') or []
            conds = []
            if br_ids:
                conds.append(f"EXISTS (SELECT 1 FROM SMS_Student_Mst S WHERE S.fk_degreeid = D.pk_degreeid AND S.fk_branchid IN ({','.join(['?'] * len(br_ids))}))")
                deg_params.extend(br_ids)
            if hr_ids:
                conds.append(f"EXISTS (SELECT 1 FROM SMS_Course_Mst_Dtl CD INNER JOIN SMS_Course_Mst C ON C.pk_courseid = CD.fk_courseid WHERE CD.fk_degreeid = D.pk_degreeid AND C.fk_DeptEmpid IN ({','.join(['?'] * len(hr_ids))}))")
                deg_params.extend(hr_ids)
            if conds:
                deg_where.append(f"({' OR '.join(conds)})")
        degrees = DB.fetch_all(f"""
            SELECT DISTINCT D.pk_degreeid AS id, LTRIM(RTRIM(D.degreename)) AS name
            FROM SMS_Degree_Mst D
            WHERE {' AND '.join(deg_where)}
            ORDER BY name ASC
        """, deg_params)
        return sessions, colleges, degrees

    @staticmethod
    def get_default_session_id(scope=None):
        role = (scope or {}).get('role', 'university')
        eid = (scope or {}).get('emp_id') or ''
        if role == 'teacher' and eid:
            from app.models.smart_desk import SmartDeskModel
            ds = SmartDeskModel.get_teacher_default_session(eid)
            if ds and ds.get('id'):
                return int(ds['id'])
        row = DB.fetch_one("""
            SELECT TOP 1 S.pk_sessionid AS id
            FROM SMS_Student_Mst ST
            INNER JOIN SMS_AcademicSession_Mst S ON ST.fk_adm_session = S.pk_sessionid
            GROUP BY S.pk_sessionid, S.sessionorder
            HAVING COUNT(*) > 0
            ORDER BY S.sessionorder DESC
        """)
        if row and row.get('id'):
            return int(row['id'])
        latest = DB.fetch_one("SELECT TOP 1 pk_sessionid AS id FROM SMS_AcademicSession_Mst ORDER BY sessionorder DESC")
        return int(latest['id']) if latest else 72

    @staticmethod
    def _scope_meta(scope):
        sc = scope or {}
        return {
            'role': sc.get('role', 'university'),
            'primary_role': sc.get('primary_role', sc.get('role', 'university')),
            'role_label': sc.get('role_label', 'University View'),
            'primary_role_label': sc.get('primary_role_label', sc.get('role_label', 'University View')),
            'scope_subtitle': sc.get('scope_subtitle', 'Whole University — All Colleges & Programs'),
            'badge_color': sc.get('badge_color', '#1e3a8a'),
            'can_choose_college': bool(sc.get('can_choose_college', True)),
            'can_view_nirf': bool(sc.get('can_view_nirf', True)),
            'has_teaching_load': bool(sc.get('has_teaching_load', False)),
            'is_downward_view': bool(sc.get('is_downward_view', False)),
        }

    @staticmethod
    def _get_teacher_dashboard_stats(sid, sess_name, scope):
        from app.models.smart_desk import SmartDeskModel
        from app.models.smart_desk_ext import SmartDeskExtModel

        emp_id = scope.get('emp_id') or ''
        courses = SmartDeskModel.get_teacher_courses_summary(emp_id, sid) if emp_id else []
        adv_sids = SmartDeskModel.get_advisor_student_ids(emp_id) if emp_id else set()

        # Active research advisees enrolled in this session
        active_advisees = 0
        if adv_sids:
            ph_a = ','.join(['?'] * len(adv_sids))
            active_advisees = int(DB.fetch_scalar(f"""
                SELECT COUNT(DISTINCT A.fk_sturegid)
                FROM SMS_StuCourseAllocation A
                INNER JOIN SMS_Student_Mst S ON S.pk_sid = A.fk_sturegid
                WHERE A.fk_dgacasessionid = ? AND ISNULL(S.IsRegCancel, 0) = 0
                  AND A.fk_sturegid IN ({ph_a})
            """, [sid] + list(adv_sids)) or 0)

        # Pending inline approvals across teacher's courses
        try:
            appr_map = SmartDeskExtModel.get_teacher_approval_counts_by_course(emp_id, sid)
            pending_approvals = sum(int(v.get('total') or 0) for v in appr_map.values())
        except Exception:
            pending_approvals = 0

        # Aggregate KPIs & chart series from courses (already 599/699 advisee-scoped!)
        total_courses = len(courses)
        ug_courses = sum(1 for c in courses if 'UG' in (c.get('level_badge') or ''))
        pg_courses = sum(1 for c in courses if 'PG' in (c.get('level_badge') or ''))
        total_students = sum(int(c.get('student_count') or 0) for c in courses)
        total_marked = sum(int(c.get('marked_count') or 0) for c in courses)
        total_locked = sum(int(c.get('locked_count') or 0) for c in courses)
        total_hod_app = sum(int(c.get('hod_approved_count') or 0) for c in courses)
        total_lectures = sum(int(c.get('classes_taken') or 0) for c in courses)

        # Aggregate by Degree & College across teacher's courses
        deg_totals = {}
        col_totals = {}
        for c in courses:
            for d in (c.get('degrees') or []):
                cnt = int(d.get('count') or 0)
                if cnt > 0:
                    deg_totals[d['name']] = deg_totals.get(d['name'], 0) + cnt
            for cl in (c.get('colleges') or []):
                cnt = int(cl.get('count') or 0)
                if cnt > 0:
                    col_totals[cl['name']] = col_totals.get(cl['name'], 0) + cnt

        # Gender breakdown across THIS teacher's courses (respecting 599/699 Major Advisor scope!)
        gender_by_course = {}
        if courses and emp_id:
            from app.models.dashboard_scope import DashboardScopeModel
            t_sql, t_params = DashboardScopeModel.teacher_alloc_sql(emp_id, ca_alias='A', st_alias='S', c_alias='C', dc_alias='DC')
            g_rows = DB.fetch_all(f"""
                SELECT LTRIM(RTRIM(C.coursecode)) AS coursecode,
                       COUNT(DISTINCT CASE WHEN UPPER(LTRIM(RTRIM(ISNULL(S.gender, '')))) = 'M' THEN S.pk_sid END) AS male,
                       COUNT(DISTINCT CASE WHEN UPPER(LTRIM(RTRIM(ISNULL(S.gender, '')))) = 'F' THEN S.pk_sid END) AS female
                FROM SMS_StuCourseAllocation A
                INNER JOIN SMS_Student_Mst S ON S.pk_sid = A.fk_sturegid
                INNER JOIN SMS_Course_Mst C ON C.pk_courseid = A.fk_courseid
                INNER JOIN SMS_DegreeCycle_Mst DC ON DC.pk_degreecycleid = A.fk_degreecycleid
                WHERE A.fk_dgacasessionid = ? AND ISNULL(S.IsRegCancel, 0) = 0
                  AND {t_sql}
                GROUP BY C.coursecode
            """, [sid] + t_params)
            for gr in g_rows:
                gender_by_course[gr['coursecode']] = (int(gr['male'] or 0), int(gr['female'] or 0))

        # Order courses with students first for crisp charts
        chart_courses = sorted(courses, key=lambda x: (-int(x.get('student_count') or 0), x.get('coursecode') or ''))[:14]
        deg_sorted = sorted(deg_totals.items(), key=lambda x: -x[1])[:10]
        col_sorted = sorted(col_totals.items(), key=lambda x: -x[1])[:10]

        lock_pct = round((total_locked / total_students) * 100, 1) if total_students > 0 else 0.0
        hod_pct = round((total_hod_app / total_students) * 100, 1) if total_students > 0 else 0.0

        return {
            'mode': 'teacher',
            'scope': AcademicsDashboardModel._scope_meta(scope),
            'session_id': sid,
            'session_name': sess_name,
            'college_id': '',
            'degree_id': '',
            'kpis': {
                'my_courses': total_courses,
                'ug_pg_split': f"{ug_courses} UG · {pg_courses} PG/PhD",
                'my_students': total_students,
                'marks_locked': total_locked,
                'lock_pct': lock_pct,
                'hod_approved': total_hod_app,
                'hod_pct': hod_pct,
                'lectures_taken': total_lectures,
                'my_advisees': active_advisees,
                'pending_approvals': pending_approvals,
                'marks_entered': total_marked,
            },
            'teacher_charts': {
                'course_students': {
                    'categories': [c['coursecode'] for c in chart_courses],
                    'names': [c['coursename'] for c in chart_courses],
                    'counts': [int(c.get('student_count') or 0) for c in chart_courses],
                },
                'marks_status': {
                    'categories': [c['coursecode'] for c in chart_courses],
                    'hod_approved': [int(c.get('hod_approved_count') or 0) for c in chart_courses],
                    'locked_pending_hod': [max(0, int(c.get('locked_count') or 0) - int(c.get('hod_approved_count') or 0)) for c in chart_courses],
                    'pending': [max(0, int(c.get('student_count') or 0) - int(c.get('locked_count') or 0)) for c in chart_courses],
                },
                'degree_pie': [{'name': k, 'y': v} for k, v in deg_sorted],
                'college_bar': {
                    'categories': [k for k, _ in col_sorted],
                    'counts': [v for _, v in col_sorted],
                },
                'attendance_bar': {
                    'categories': [c['coursecode'] for c in chart_courses],
                    'lectures': [int(c.get('classes_taken') or 0) for c in chart_courses],
                },
                'gender_course': {
                    'categories': [c['coursecode'] for c in chart_courses],
                    'male': [gender_by_course.get(c['coursecode'], (0, 0))[0] for c in chart_courses],
                    'female': [gender_by_course.get(c['coursecode'], (0, 0))[1] for c in chart_courses],
                },
            },
            'courses_table': [
                {
                    'course_id': c['course_id'],
                    'coursecode': c['coursecode'],
                    'coursename': c['coursename'],
                    'level_badge': c['level_badge'],
                    'crhr_label': c['crhr_label'],
                    'is_guide_scoped': bool(c.get('is_guide_scoped')),
                    'college_count': c['college_count'],
                    'student_count': c['student_count'],
                    'marked_count': c['marked_count'],
                    'locked_count': c['locked_count'],
                    'hod_approved_count': c['hod_approved_count'],
                    'classes_taken': c['classes_taken'],
                    'status_label': c['status_label'],
                    'status_color': c['status_color'],
                }
                for c in courses
            ],
        }

    @staticmethod
    def _get_hod_dashboard_stats(sid, sess_name, sess_ord, did, scope):
        from app.models.dashboard_scope import DashboardScopeModel

        hr_ids = scope.get('hr_dept_ids') or []
        sms_ids = scope.get('sms_dept_ids') or []
        br_ids = scope.get('branch_ids') or []

        c_sql, c_params = DashboardScopeModel.hod_course_or_branch_sql(scope, c_alias='C', st_alias=None)
        deg_cond = " AND DC.fk_degreeid = ?" if did else ""
        deg_p = [did] if did else []

        # 1. Department Courses Enrolled (Top 12 courses owned by this department in this session)
        course_rows = DB.fetch_all(f"""
            SELECT TOP 12
                C.pk_courseid,
                LTRIM(RTRIM(C.coursecode)) AS coursecode,
                LTRIM(RTRIM(C.coursename)) AS coursename,
                COUNT(DISTINCT A.fk_sturegid) AS stu_cnt
            FROM SMS_StuCourseAllocation A
            INNER JOIN SMS_Student_Mst S ON S.pk_sid = A.fk_sturegid
            INNER JOIN SMS_Course_Mst C ON C.pk_courseid = A.fk_courseid
            INNER JOIN SMS_DegreeCycle_Mst DC ON DC.pk_degreecycleid = A.fk_degreecycleid
            WHERE A.fk_dgacasessionid = ? AND ISNULL(S.IsRegCancel, 0) = 0
              AND {c_sql} {deg_cond}
            GROUP BY C.pk_courseid, C.coursecode, C.coursename
            ORDER BY stu_cnt DESC, C.coursecode
        """, [sid] + c_params + deg_p)

        # 2. Department Marks Submission & Approval Pipeline
        marks_row = DB.fetch_one(f"""
            SELECT
                COUNT(DISTINCT A.fk_courseid) AS active_courses,
                COUNT(DISTINCT A.fk_sturegid) AS enrolled_students,
                COUNT(M.Pk_Stumarksdtlid) AS marks_entered,
                SUM(CASE WHEN ISNULL(M.islocked, 0) = 1 THEN 1 ELSE 0 END) AS t_locked,
                SUM(CASE WHEN ISNULL(M.IsApprovedByHOD, 0) = 1 OR ISNULL(M.islockedbyHOD, 0) = 1 THEN 1 ELSE 0 END) AS hod_app,
                SUM(CASE WHEN ISNULL(M.IsApprovedByDeanPGS, 0) = 1 OR ISNULL(M.IsApprovedByCOE, 0) = 1 OR ISNULL(M.IsApprovedByRegistrar, 0) = 1 THEN 1 ELSE 0 END) AS final_app
            FROM SMS_StuCourseAllocation A
            INNER JOIN SMS_Student_Mst S ON S.pk_sid = A.fk_sturegid
            INNER JOIN SMS_Course_Mst C ON C.pk_courseid = A.fk_courseid
            INNER JOIN SMS_DegreeCycle_Mst DC ON DC.pk_degreecycleid = A.fk_degreecycleid
            LEFT JOIN SMS_StuExamMarks_Dtl M ON M.fk_stucourseallocid = A.Pk_stucourseallocid
            WHERE A.fk_dgacasessionid = ? AND ISNULL(S.IsRegCancel, 0) = 0
              AND {c_sql} {deg_cond}
        """, [sid] + c_params + deg_p) or {}

        # 3. Department Faculty Workload (Teachers assigned to this department's courses)
        fac_rows = DB.fetch_all(f"""
            SELECT TOP 12
                E.pk_empid,
                LTRIM(RTRIM(ISNULL(E.empname, ''))) AS empname,
                COUNT(DISTINCT TD.fk_courseid) AS courses_cnt
            FROM SMS_TCourseAlloc_Mst TM
            INNER JOIN SMS_TCourseAlloc_Dtl TD ON TD.fk_tcourseallocid = TM.pk_tcourseallocid
            INNER JOIN SMS_Course_Mst C ON C.pk_courseid = TD.fk_courseid
            INNER JOIN SAL_Employee_Mst E ON E.pk_empid = TM.fk_employeeid
            WHERE TM.fk_sessionid = ? AND ISNULL(TD.Isactive, 1) = 1
              AND {c_sql}
              {"AND TM.fk_degreeid = ?" if did else ""}
            GROUP BY E.pk_empid, E.empname
            ORDER BY courses_cnt DESC, E.empname
        """, [sid] + c_params + deg_p)

        # 4. Department Degree Breakdown (students enrolled in department courses)
        deg_rows = DB.fetch_all(f"""
            SELECT TOP 10
                LTRIM(RTRIM(D.degreename)) AS deg_name,
                COUNT(DISTINCT A.fk_sturegid) AS stu_cnt
            FROM SMS_StuCourseAllocation A
            INNER JOIN SMS_Student_Mst S ON S.pk_sid = A.fk_sturegid
            INNER JOIN SMS_Course_Mst C ON C.pk_courseid = A.fk_courseid
            INNER JOIN SMS_DegreeCycle_Mst DC ON DC.pk_degreecycleid = A.fk_degreecycleid
            INNER JOIN SMS_Degree_Mst D ON D.pk_degreeid = DC.fk_degreeid
            WHERE A.fk_dgacasessionid = ? AND ISNULL(S.IsRegCancel, 0) = 0
              AND {c_sql} {deg_cond}
            GROUP BY D.pk_degreeid, D.degreename
            ORDER BY stu_cnt DESC
        """, [sid] + c_params + deg_p)

        # 5 & 6. Department Admissions / Registrations & 5-Session Gender Trend (strictly dept branches!)
        five_sessions = DB.fetch_all("""
            SELECT TOP 5 S.pk_sessionid AS id, LTRIM(RTRIM(S.sessionname)) AS name, S.sessionorder
            FROM SMS_AcademicSession_Mst S
            WHERE S.sessionorder <= ?
              AND EXISTS (SELECT 1 FROM SMS_Student_Mst ST WHERE ST.fk_adm_session = S.pk_sessionid)
            ORDER BY S.sessionorder DESC
        """, [sess_ord])
        five_sessions = list(reversed(five_sessions)) or [{'id': sid, 'name': sess_name, 'sessionorder': sess_ord}]
        five_ids = [int(s['id']) for s in five_sessions]
        in_ph = ','.join(['?'] * len(five_ids))

        if br_ids:
            br_sql = f"ST.fk_branchid IN ({','.join(['?'] * len(br_ids))})"
            br_params = list(br_ids)
        else:
            br_sql = "1=0"
            br_params = []
        st_deg_sql = " AND ST.fk_degreeid = ?" if did else ""

        reg_row = DB.fetch_one(f"""
            SELECT COUNT(*) AS total_reg,
                   SUM(CASE WHEN ISNULL(ST.IsRegCancel, 0) = 1 THEN 1 ELSE 0 END) AS reg_cancel,
                   SUM(CASE WHEN ISNULL(ST.IsRegCancel, 0) = 0 THEN 1 ELSE 0 END) AS active_reg
            FROM SMS_Student_Mst ST
            WHERE ST.fk_adm_session = ? AND {br_sql} {st_deg_sql}
        """, [sid] + br_params + deg_p) or {}

        trend_rows = DB.fetch_all(f"""
            SELECT ST.fk_adm_session AS sid,
                   COUNT(*) AS total_adm,
                   SUM(CASE WHEN UPPER(LTRIM(RTRIM(ISNULL(ST.gender, '')))) = 'M' THEN 1 ELSE 0 END) AS male,
                   SUM(CASE WHEN UPPER(LTRIM(RTRIM(ISNULL(ST.gender, '')))) = 'F' THEN 1 ELSE 0 END) AS female
            FROM SMS_Student_Mst ST
            WHERE ST.fk_adm_session IN ({in_ph}) AND {br_sql} {st_deg_sql}
            GROUP BY ST.fk_adm_session
        """, five_ids + br_params + deg_p)
        t_map = {int(r['sid']): r for r in trend_rows}

        dept_faculty_cnt = 0
        if hr_ids:
            dept_faculty_cnt = int(DB.fetch_scalar(
                f"SELECT COUNT(*) FROM SAL_Employee_Mst WHERE fk_deptid IN ({','.join(['?'] * len(hr_ids))}) AND ISNULL(employeeleftstatus, 'N') = 'N'",
                hr_ids,
            ) or 0)

        m_ent = int(marks_row.get('marks_entered') or 0)
        m_lck = int(marks_row.get('t_locked') or 0)
        m_hod = int(marks_row.get('hod_app') or 0)
        m_fin = int(marks_row.get('final_app') or 0)

        return {
            'mode': 'hod',
            'scope': AcademicsDashboardModel._scope_meta(scope),
            'session_id': sid,
            'session_name': sess_name,
            'college_id': '',
            'degree_id': did or '',
            'kpis': {
                'dept_courses': int(marks_row.get('active_courses') or 0),
                'dept_students': int(marks_row.get('enrolled_students') or 0),
                'dept_faculty': dept_faculty_cnt,
                'dept_admissions': int(reg_row.get('total_reg') or 0),
                'dept_reg_cancel': int(reg_row.get('reg_cancel') or 0),
                'marks_locked': m_lck,
                'marks_entered': m_ent,
                'hod_approved': m_hod,
                'hod_pct': round((m_hod / m_lck) * 100, 1) if m_lck > 0 else 0.0,
                'pending_hod': max(0, m_lck - m_hod),
            },
            'hod_charts': {
                'course_students': {
                    'categories': [r['coursecode'] for r in course_rows],
                    'names': [r['coursename'] for r in course_rows],
                    'counts': [int(r['stu_cnt'] or 0) for r in course_rows],
                },
                'marks_pipeline': {
                    'categories': ['Marks Entered', 'Teacher Locked', 'HOD Approved', 'Dean PGS / COE / Reg'],
                    'counts': [m_ent, m_lck, m_hod, m_fin],
                },
                'faculty_workload': {
                    'categories': [r['empname'] for r in fac_rows],
                    'courses': [int(r['courses_cnt'] or 0) for r in fac_rows],
                },
                'degree_breakdown': {
                    'categories': [r['deg_name'] for r in deg_rows],
                    'counts': [int(r['stu_cnt'] or 0) for r in deg_rows],
                },
                'gender_trend': {
                    'categories': [s['name'] for s in five_sessions],
                    'male': [int((t_map.get(int(s['id'])) or {}).get('male') or 0) for s in five_sessions],
                    'female': [int((t_map.get(int(s['id'])) or {}).get('female') or 0) for s in five_sessions],
                },
                'reg_cancel': {
                    'session_name': sess_name,
                    'registration': int(reg_row.get('total_reg') or 0),
                    'reg_cancel': int(reg_row.get('reg_cancel') or 0),
                },
            },
        }

    @staticmethod
    def get_dashboard_stats(session_id=None, college_id=None, degree_id=None, scope=None):
        from app.cache import data_cache
        from app.models.dashboard_scope import DashboardScopeModel

        role = (scope or {}).get('role', 'university')
        sid = int(session_id) if session_id and str(session_id).isdigit() else AcademicsDashboardModel.get_default_session_id(scope=scope)
        cid = int(college_id) if college_id and str(college_id).isdigit() and int(college_id) > 0 else None
        did = int(degree_id) if degree_id and str(degree_id).isdigit() and int(degree_id) > 0 else None

        # OWASP A01: server-side clamp college_id strictly to allowed colleges for non-university roles
        allowed_cids = (scope or {}).get('college_ids') or []
        if role in ('dean', 'office_loc') and allowed_cids:
            if cid and cid not in allowed_cids:
                cid = allowed_cids[0]
            elif len(allowed_cids) == 1:
                cid = allowed_cids[0]

        cache_key = ('acad_dash_v2', (scope or {}).get('cache_tag', ('univ',)), sid, cid or 0, did or 0)
        cached_val, hit = data_cache.get(cache_key)
        if hit:
            return cached_val

        sess_row = DB.fetch_one(
            "SELECT pk_sessionid AS id, LTRIM(RTRIM(sessionname)) AS name, sessionorder FROM SMS_AcademicSession_Mst WHERE pk_sessionid = ?",
            [sid],
        ) or {'id': sid, 'name': str(sid), 'sessionorder': 99}
        sess_name = sess_row['name']
        sess_ord = int(sess_row.get('sessionorder') or 99)

        if role == 'teacher':
            res = AcademicsDashboardModel._get_teacher_dashboard_stats(sid, sess_name, scope)
            data_cache.set(cache_key, res, ttl=90)
            return res

        if role == 'hod':
            res = AcademicsDashboardModel._get_hod_dashboard_stats(sid, sess_name, sess_ord, did, scope)
            data_cache.set(cache_key, res, ttl=90)
            return res

        # Standard Admission & Academics 6-chart dashboard (University / Dean PGS / College Dean / Office)
        extra_where = ""
        extra_params = []
        if cid:
            extra_where += " AND ST.fk_collegeid = ?"
            extra_params.append(cid)
        elif role in ('dean', 'office_loc') and allowed_cids:
            extra_where += f" AND ST.fk_collegeid IN ({','.join(['?'] * len(allowed_cids))})"
            extra_params.extend(allowed_cids)
        if did:
            extra_where += " AND ST.fk_degreeid = ?"
            extra_params.append(did)
        if role == 'dean_pgs':
            pg_cond = DashboardScopeModel.pg_degree_sql('DG_PG')
            extra_where += f" AND EXISTS (SELECT 1 FROM SMS_Degree_Mst DG_PG WHERE DG_PG.pk_degreeid = ST.fk_degreeid AND {pg_cond})"

        # 5-session window ending at selected session (chronological left-to-right like live)
        five_sessions = DB.fetch_all("""
            SELECT TOP 5 S.pk_sessionid AS id, LTRIM(RTRIM(S.sessionname)) AS name, S.sessionorder
            FROM SMS_AcademicSession_Mst S
            WHERE S.sessionorder <= ?
              AND EXISTS (SELECT 1 FROM SMS_Student_Mst ST WHERE ST.fk_adm_session = S.pk_sessionid)
            ORDER BY S.sessionorder DESC
        """, [sess_ord])
        five_sessions = list(reversed(five_sessions))
        if not five_sessions:
            five_sessions = [{'id': sid, 'name': sess_name, 'sessionorder': sess_ord}]
        five_ids = [int(s['id']) for s in five_sessions]
        in_placeholders = ','.join(['?'] * len(five_ids))

        # Card 1: Registration Details (Registration vs Registration Cancel for selected session)
        reg_row = DB.fetch_one(f"""
            SELECT COUNT(*) AS total_reg,
                   SUM(CASE WHEN ISNULL(ST.IsRegCancel, 0) = 1 THEN 1 ELSE 0 END) AS reg_cancel,
                   SUM(CASE WHEN ISNULL(ST.IsRegCancel, 0) = 0 THEN 1 ELSE 0 END) AS active_reg,
                   SUM(CASE WHEN UPPER(LTRIM(RTRIM(ISNULL(ST.gender, '')))) = 'M' THEN 1 ELSE 0 END) AS male,
                   SUM(CASE WHEN UPPER(LTRIM(RTRIM(ISNULL(ST.gender, '')))) = 'F' THEN 1 ELSE 0 END) AS female,
                   SUM(CASE WHEN UPPER(LTRIM(RTRIM(ISNULL(ST.gender, '')))) NOT IN ('M', 'F', '') THEN 1 ELSE 0 END) AS transgender,
                   SUM(CASE WHEN ISNULL(ST.IsResidency, 0) = 1 THEN 1 ELSE 0 END) AS haryana_res,
                   SUM(CASE WHEN ISNULL(ST.IsResidency, 0) = 0 THEN 1 ELSE 0 END) AS outside_res,
                   COUNT(DISTINCT ST.fk_collegeid) AS colleges_cnt,
                   COUNT(DISTINCT ST.fk_degreeid) AS degrees_cnt
            FROM SMS_Student_Mst ST
            WHERE ST.fk_adm_session = ? {extra_where}
        """, [sid] + extra_params) or {}

        # Course allocations count for selected session (KPI card)
        alloc_cnt = DB.fetch_scalar(f"""
            SELECT COUNT(*)
            FROM SMS_StuCourseAllocation A
            INNER JOIN SMS_Student_Mst ST ON A.fk_sturegid = ST.pk_sid
            WHERE A.fk_dgacasessionid = ? {extra_where}
        """, [sid] + extra_params) or 0

        # Card 2 & 3: 5-Session Gender Wise Admission & Session Wise Admission
        trend_rows = DB.fetch_all(f"""
            SELECT ST.fk_adm_session AS sid,
                   COUNT(*) AS total_adm,
                   SUM(CASE WHEN UPPER(LTRIM(RTRIM(ISNULL(ST.gender, '')))) = 'M' THEN 1 ELSE 0 END) AS male,
                   SUM(CASE WHEN UPPER(LTRIM(RTRIM(ISNULL(ST.gender, '')))) = 'F' THEN 1 ELSE 0 END) AS female,
                   SUM(CASE WHEN UPPER(LTRIM(RTRIM(ISNULL(ST.gender, '')))) NOT IN ('M', 'F', '') THEN 1 ELSE 0 END) AS transgender,
                   SUM(CASE WHEN ISNULL(ST.IsResidency, 0) = 1 THEN 1 ELSE 0 END) AS haryana_res,
                   SUM(CASE WHEN ISNULL(ST.IsResidency, 0) = 0 THEN 1 ELSE 0 END) AS outside_res
            FROM SMS_Student_Mst ST
            WHERE ST.fk_adm_session IN ({in_placeholders}) {extra_where}
            GROUP BY ST.fk_adm_session
        """, five_ids + extra_params)
        t_map = {int(r['sid']): r for r in trend_rows}

        sess_labels = [s['name'] for s in five_sessions]
        gender_male = [int((t_map.get(int(s['id'])) or {}).get('male') or 0) for s in five_sessions]
        gender_female = [int((t_map.get(int(s['id'])) or {}).get('female') or 0) for s in five_sessions]
        gender_trans = [int((t_map.get(int(s['id'])) or {}).get('transgender') or 0) for s in five_sessions]
        sess_totals = [int((t_map.get(int(s['id'])) or {}).get('total_adm') or 0) for s in five_sessions]
        res_haryana_trend = [int((t_map.get(int(s['id'])) or {}).get('haryana_res') or 0) for s in five_sessions]
        res_outside_trend = [int((t_map.get(int(s['id'])) or {}).get('outside_res') or 0) for s in five_sessions]

        # Card 4: Category Wise Admission Details (selected session)
        cat_rows = DB.fetch_all(f"""
            SELECT COALESCE(NULLIF(LTRIM(RTRIM(C.Code)), ''), NULLIF(LTRIM(RTRIM(C.category)), ''), 'Other') AS cat_code,
                   ISNULL(NULLIF(LTRIM(RTRIM(C.category)), ''), 'Other') AS cat_name,
                   COUNT(*) AS cnt
            FROM SMS_Student_Mst ST
            LEFT JOIN SMS_Category_Mst C ON ST.fk_catid = C.pk_catid
            WHERE ST.fk_adm_session = ? {extra_where}
            GROUP BY COALESCE(NULLIF(LTRIM(RTRIM(C.Code)), ''), NULLIF(LTRIM(RTRIM(C.category)), ''), 'Other'),
                     ISNULL(NULLIF(LTRIM(RTRIM(C.category)), ''), 'Other')
            ORDER BY cnt DESC
        """, [sid] + extra_params)

        # Card 5: Degree Wise Admission (selected session, top 15 degrees)
        deg_rows = DB.fetch_all(f"""
            SELECT TOP 15 ISNULL(NULLIF(LTRIM(RTRIM(D.degreename)), ''), 'Unknown') AS deg_name,
                   COUNT(*) AS cnt
            FROM SMS_Student_Mst ST
            LEFT JOIN SMS_Degree_Mst D ON ST.fk_degreeid = D.pk_degreeid
            WHERE ST.fk_adm_session = ? {extra_where}
            GROUP BY ISNULL(NULLIF(LTRIM(RTRIM(D.degreename)), ''), 'Unknown')
            ORDER BY cnt DESC
        """, [sid] + extra_params)

        payload = {
            'mode': 'standard',
            'scope': AcademicsDashboardModel._scope_meta(scope),
            'session_id': sid,
            'session_name': sess_name,
            'college_id': cid or '',
            'degree_id': did or '',
            'kpis': {
                'total_admissions': int(reg_row.get('total_reg') or 0),
                'active_registered': int(reg_row.get('active_reg') or 0),
                'reg_cancelled': int(reg_row.get('reg_cancel') or 0),
                'male': int(reg_row.get('male') or 0),
                'female': int(reg_row.get('female') or 0),
                'transgender': int(reg_row.get('transgender') or 0),
                'haryana_resident': int(reg_row.get('haryana_res') or 0),
                'outside_resident': int(reg_row.get('outside_res') or 0),
                'colleges_cnt': int(reg_row.get('colleges_cnt') or 0),
                'degrees_cnt': int(reg_row.get('degrees_cnt') or 0),
                'course_allocations': int(alloc_cnt or 0),
            },
            'registration_chart': {
                'session_name': sess_name,
                'registration': int(reg_row.get('total_reg') or 0),
                'reg_cancel': int(reg_row.get('reg_cancel') or 0),
            },
            'gender_chart': {
                'categories': sess_labels,
                'male': gender_male,
                'female': gender_female,
                'transgender': gender_trans,
            },
            'session_chart': {
                'categories': sess_labels,
                'admissions': sess_totals,
            },
            'category_chart': {
                'categories': [r['cat_code'] for r in cat_rows],
                'names': [r['cat_name'] for r in cat_rows],
                'counts': [int(r['cnt'] or 0) for r in cat_rows],
            },
            'degree_chart': {
                'categories': [r['deg_name'] for r in deg_rows],
                'counts': [int(r['cnt'] or 0) for r in deg_rows],
            },
            'residential_chart': {
                'categories': sess_labels,
                'haryana': res_haryana_trend,
                'outside': res_outside_trend,
                'selected_haryana': int(reg_row.get('haryana_res') or 0),
                'selected_outside': int(reg_row.get('outside_res') or 0),
            },
        }
        data_cache.set(cache_key, payload, ttl=120)
        return payload
