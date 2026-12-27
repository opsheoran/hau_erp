from flask import render_template, request, session, redirect, url_for, jsonify, flash
from app.blueprints.examination import examination_bp, permission_required
from app.blueprints.examination.student_marks_entry_coe import _get_coe_colleges, _get_coe_branches
from app.blueprints.examination.student_marks_entry_re_evaluation import _get_all_college_degrees
from app.models.academics import InfrastructureModel
from app.models.examination import ExaminationModel
from app.db import DB
import re


def _parse_int(val, default=0):
    try:
        s = str(val).strip()
        if s == '' or s.lower() == 'none':
            return default
        return int(float(s))
    except Exception:
        return default


def _get_year_for_semester_id(semester_id):
    if not semester_id:
        return None
    return DB.fetch_one("""
        SELECT Y.pk_degreeyearid AS id, Y.degreeyear_char AS name
        FROM SMS_Semester_Mst S
        INNER JOIN SMS_DegreeYear_Mst Y ON S.fk_degreeyearid = Y.pk_degreeyearid
        WHERE S.pk_semesterid = ?
    """, [semester_id])


def _get_rollno_mst(college_id, session_id, semester_id, config_id):
    if not (college_id and session_id and semester_id and config_id):
        return None
    return DB.fetch_one("""
        SELECT TOP 1 Pk_rollnoid, fk_collegeid, fk_exconfigid, fk_degreeyearid,
               prefix, pk_semesterid, fk_sessionid, pattern, cut,
               encryptpattern, ENCRYPTPREFIX
        FROM SMS_RollNumber_Mst
        WHERE fk_collegeid = ? AND fk_sessionid = ?
          AND pk_semesterid = ? AND fk_exconfigid = ?
        ORDER BY Pk_rollnoid DESC
    """, [college_id, session_id, semester_id, config_id])


@examination_bp.route('/api/get_year_for_semester')
def get_year_for_semester():
    sem_id = request.args.get('semester_id', '').strip()
    yr = _get_year_for_semester_id(sem_id)
    return jsonify(yr or {})


@examination_bp.route('/api/get_rollno_config_details')
def get_rollno_config_details():
    """Return existing SMS_RollNumber_Mst pattern details for auto-fill & lock (live Coding Generation)."""
    college_id = request.args.get('college_id', '').strip()
    session_id = request.args.get('session_id', '').strip()
    semester_id = request.args.get('semester_id', '').strip()
    config_id = request.args.get('config_id', '').strip()

    mst = _get_rollno_mst(college_id, session_id, semester_id, config_id)
    if not mst:
        return jsonify({'exists': False})

    has_enc = (mst.get('encryptpattern') is not None) or bool((mst.get('ENCRYPTPREFIX') or '').strip())
    return jsonify({
        'exists': True,
        'pk_rollnoid': mst['Pk_rollnoid'],
        'prefix': (mst.get('prefix') or '').strip(),
        'rollno_pattern': '' if mst.get('pattern') is None else str(mst['pattern']),
        'pattern': '' if mst.get('encryptpattern') is None else str(mst['encryptpattern']),
        'cut': '' if mst.get('cut') is None else str(mst['cut']),
        'encrypt_prefix': (mst.get('ENCRYPTPREFIX') or '').strip(),
        'locked': bool((mst.get('prefix') or '').strip() and has_enc),
    })


def _compute_preview_numbers(ungenerated_rows, prefix, rollno_pattern, enc_pattern, cut, enc_prefix, existing_max_seq=0):
    """
    Compute live CCS HAU Roll Number and deck-cut Encrypted Roll Number (`encryptuniv`):
      - RollNumber = rollno_pattern + 1, rollno_pattern + 2, ... (or continuing after existing_max_seq)
      - originalRollNo = f"{prefix}-{RollNumber}"
      - Deck-cut rotation on `cut`:
          indices `cut .. N-1` get `enc_pattern + 1 ..`
          indices `0 .. cut-1` wrap to the end after `N - cut`
      - encryptuniv = f"{enc_prefix}-{enc_num}"
    """
    n = len(ungenerated_rows)
    if n == 0:
        return

    base_seq = existing_max_seq if existing_max_seq > 0 else rollno_pattern
    cut_val = max(0, min(cut, n))

    # Build rotated order: indices [cut..n-1] then [0..cut-1]
    enc_order = list(range(cut_val, n)) + list(range(0, cut_val))
    enc_num_by_idx = {}
    for pos, idx in enumerate(enc_order, start=1):
        enc_num_by_idx[idx] = enc_pattern + pos

    for idx, row in enumerate(ungenerated_rows):
        seq = base_seq + idx + 1
        row['calc_roll_int'] = seq
        row['calc_original_roll'] = f"{prefix}-{seq}" if prefix else str(seq)
        e_num = enc_num_by_idx[idx]
        row['calc_encrypt_univ'] = f"{enc_prefix}-{e_num}" if enc_prefix else str(e_num)


@examination_bp.route('/rollno_encryption', methods=['GET', 'POST'])
@permission_required('RollNumber Encryption')
def rollno_encryption():
    loc_id = session.get('selected_loc', '')

    filters = {
        'college_id': (request.values.get('college_id') or '').strip(),
        'session_id': (request.values.get('session_id') or '').strip(),
        'degree_id': (request.values.get('degree_id') or '').strip(),
        'semester_id': (request.values.get('semester_id') or '').strip(),
        'branch_id': (request.values.get('branch_id') or '').strip(),
        'year_id': (request.values.get('year_id') or '').strip(),
        'config_id': (request.values.get('config_id') or '').strip(),
        'prefix': (request.values.get('prefix') or '').strip(),
        'rollno_pattern': (request.values.get('rollno_pattern') or '').strip(),
        'pattern': (request.values.get('pattern') or '').strip(),
        'cut': (request.values.get('cut') or '').strip(),
        'encrypt_prefix': (request.values.get('encrypt_prefix') or '').strip(),
    }

    # Auto-derive year from selected semester (matches live disabled Year dropdown)
    if filters['semester_id'] and not filters['year_id']:
        yr = _get_year_for_semester_id(filters['semester_id'])
        if yr:
            filters['year_id'] = str(yr['id'])

    # Auto-populate pattern config from SMS_RollNumber_Mst if already exists
    mst = _get_rollno_mst(filters['college_id'], filters['session_id'], filters['semester_id'], filters['config_id'])
    config_locked = False
    if mst:
        if not filters['prefix'] and mst.get('prefix'):
            filters['prefix'] = str(mst['prefix']).strip()
        if filters['rollno_pattern'] == '' and mst.get('pattern') is not None:
            filters['rollno_pattern'] = str(mst['pattern'])
        if filters['pattern'] == '' and mst.get('encryptpattern') is not None:
            filters['pattern'] = str(mst['encryptpattern'])
        if filters['cut'] == '' and mst.get('cut') is not None:
            filters['cut'] = str(mst['cut'])
        if not filters['encrypt_prefix'] and mst.get('ENCRYPTPREFIX'):
            filters['encrypt_prefix'] = str(mst['ENCRYPTPREFIX']).strip()
        if (mst.get('prefix') or '').strip() and (mst.get('encryptpattern') is not None or (mst.get('ENCRYPTPREFIX') or '').strip()):
            config_locked = True

    colleges = _get_coe_colleges(loc_id)
    degrees = _get_all_college_degrees(filters['college_id']) if filters['college_id'] else []
    semesters = []
    if filters['degree_id']:
        semesters = DB.fetch_all("""
            SELECT DISTINCT S.pk_semesterid AS id, S.semester_roman AS name, S.semesterorder
            FROM SMS_DegreeCycle_Mst DC
            INNER JOIN SMS_Semester_Mst S ON DC.fk_semesterid = S.pk_semesterid
            WHERE DC.fk_degreeid = ?
            ORDER BY S.semesterorder
        """, [filters['degree_id']])
    branches = _get_coe_branches(filters['college_id'], filters['degree_id']) if (filters['college_id'] and filters['degree_id']) else []
    years = DB.fetch_all("SELECT pk_degreeyearid AS id, degreeyear_char AS name FROM SMS_DegreeYear_Mst ORDER BY dgyearorder")
    exam_configs = ExaminationModel.get_formatted_exam_configs(filters['degree_id'], filters['session_id']) if (filters['degree_id'] and filters['session_id']) else []

    lookups = {
        'colleges': colleges,
        'sessions': InfrastructureModel.get_sessions(),
        'degrees': degrees,
        'semesters': semesters,
        'branches': branches,
        'years': years,
        'exam_configs': exam_configs,
    }

    students = []
    has_ungenerated = False
    view_triggered = False

    if request.method == 'POST':
        action = (request.form.get('action') or '').strip().upper()

        if action == 'SAVE':
            student_ids = request.form.getlist('stu_id[]')
            if not student_ids:
                flash("No students to save.", "warning")
            elif not all([filters['college_id'], filters['session_id'], filters['degree_id'], filters['semester_id'], filters['config_id']]):
                flash("Please select College, Academic Session, Degree, Class, and Exam Config.", "warning")
            else:
                try:
                    yr_id = filters['year_id']
                    if not yr_id:
                        yr = _get_year_for_semester_id(filters['semester_id'])
                        yr_id = str(yr['id']) if yr else None

                    mst = _get_rollno_mst(filters['college_id'], filters['session_id'], filters['semester_id'], filters['config_id'])
                    pat = _parse_int(filters['rollno_pattern'], 0)
                    cut_val = _parse_int(filters['cut'], 0)
                    ep_pat = _parse_int(filters['pattern'], 0)
                    prefix = filters['prefix']
                    enc_pref = filters['encrypt_prefix']

                    if mst:
                        roll_mst_id = mst['Pk_rollnoid']
                        if not config_locked:
                            DB.execute("""
                                UPDATE SMS_RollNumber_Mst
                                SET prefix = ?, pattern = ?, cut = ?, encryptpattern = ?, ENCRYPTPREFIX = ?
                                WHERE Pk_rollnoid = ?
                            """, [prefix, pat, cut_val, ep_pat, enc_pref, roll_mst_id])
                    else:
                        DB.execute("""
                            INSERT INTO SMS_RollNumber_Mst
                            (fk_collegeid, fk_exconfigid, fk_degreeyearid, prefix, pk_semesterid, fk_sessionid, pattern, cut, encryptpattern, ENCRYPTPREFIX)
                            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                        """, [filters['college_id'], filters['config_id'], yr_id, prefix, filters['semester_id'], filters['session_id'], pat, cut_val, ep_pat, enc_pref])
                        roll_mst_id = DB.fetch_scalar("SELECT @@IDENTITY")

                    saved_cnt = 0
                    for sid in student_ids:
                        orig_val = (request.form.get(f'orig_roll_{sid}') or '').strip()
                        enc_val = (request.form.get(f'enc_roll_{sid}') or '').strip()
                        if not orig_val and not enc_val:
                            continue

                        # Extract trailing integer for RollNumber column
                        m_num = re.search(r'(\d+)$', orig_val)
                        roll_int = int(m_num.group(1)) if m_num else saved_cnt + 1

                        exists = DB.fetch_one(
                            "SELECT pk_rollnodtlid FROM SMS_RollNumber_Dtl WHERE fk_sturegid = ? AND fk_RollNoid = ?",
                            [sid, roll_mst_id]
                        )
                        if exists:
                            DB.execute("""
                                UPDATE SMS_RollNumber_Dtl
                                SET RollNumber = ?, originalRollNo = ?, encryptuniv = ?
                                WHERE pk_rollnodtlid = ?
                            """, [roll_int, orig_val, enc_val, exists['pk_rollnodtlid']])
                        else:
                            DB.execute("""
                                INSERT INTO SMS_RollNumber_Dtl
                                (fk_RollNoid, fk_sturegid, RollNumber, originalRollNo, EncryptRoll, encryptuniv)
                                VALUES (?, ?, ?, ?, ?, ?)
                            """, [roll_mst_id, sid, roll_int, orig_val, enc_val, enc_val])
                        saved_cnt += 1

                    flash(f"Roll numbers and encrypted roll numbers saved successfully for {saved_cnt} student(s).", "success")
                    action = 'VIEW'
                    mst = _get_rollno_mst(filters['college_id'], filters['session_id'], filters['semester_id'], filters['config_id'])
                except Exception:
                    flash("Unable to save coding generation. Please verify inputs and try again.", "danger")

        if action in ('VIEW', 'GET_STUDENTS'):
            view_triggered = True
            if not all([filters['college_id'], filters['session_id'], filters['degree_id'], filters['semester_id'], filters['config_id']]):
                flash("Please select all mandatory (*) fields.", "warning")
            else:
                branch_cond = ""
                params = []
                mst_id = mst['Pk_rollnoid'] if mst else -1

                params.extend([mst_id, filters['college_id'], filters['session_id'], filters['degree_id'], filters['semester_id']])
                if filters['branch_id']:
                    branch_cond = " AND DC.fk_branchid = ?"
                    params.append(filters['branch_id'])

                rows = DB.fetch_all(f"""
                    SELECT DISTINCT
                           S.pk_sid,
                           LTRIM(RTRIM(ISNULL(S.fullname, ''))) AS fullname,
                           LTRIM(RTRIM(ISNULL(S.enrollmentno, ''))) AS enrollmentno,
                           LTRIM(RTRIM(ISNULL(S.AdmissionNo, ''))) AS AdmissionNo,
                           D.pk_rollnodtlid,
                           D.RollNumber,
                           LTRIM(RTRIM(ISNULL(D.originalRollNo, ''))) AS originalRollNo,
                           LTRIM(RTRIM(ISNULL(D.EncryptRoll, ''))) AS EncryptRoll,
                           LTRIM(RTRIM(ISNULL(D.encryptuniv, ''))) AS encryptuniv
                    FROM SMS_Student_Mst S
                    INNER JOIN SMS_StuCourseAllocation A ON S.pk_sid = A.fk_sturegid
                    INNER JOIN SMS_DegreeCycle_Mst DC ON A.fk_degreecycleid = DC.pk_degreecycleid
                    LEFT JOIN SMS_RollNumber_Dtl D ON S.pk_sid = D.fk_sturegid AND D.fk_RollNoid = ?
                    WHERE S.fk_collegeid = ?
                      AND A.fk_dgacasessionid = ?
                      AND DC.fk_degreeid = ?
                      AND DC.fk_semesterid = ?
                      AND ISNULL(S.IsRegCancel, 0) = 0
                      {branch_cond}
                    ORDER BY LTRIM(RTRIM(ISNULL(S.fullname, ''))), LTRIM(RTRIM(ISNULL(S.enrollmentno, '')))
                """, params)

                # Separate ungenerated (N) first, then already-generated at tail (exact live order!)
                ungenerated = []
                generated = []
                existing_max_seq = 0
                for r in rows:
                    has_roll = bool(r['originalRollNo']) and bool(r['encryptuniv'] or r['EncryptRoll'])
                    r['is_generated'] = has_roll
                    r['display_enc'] = r['encryptuniv'] or r['EncryptRoll'] or ''
                    r['display_adm'] = r['enrollmentno'] or r['AdmissionNo'] or ''
                    if has_roll:
                        if r['RollNumber'] and int(r['RollNumber']) > existing_max_seq:
                            existing_max_seq = int(r['RollNumber'])
                        generated.append(r)
                    else:
                        ungenerated.append(r)

                if ungenerated:
                    has_ungenerated = True
                    _compute_preview_numbers(
                        ungenerated,
                        filters['prefix'],
                        _parse_int(filters['rollno_pattern'], 0),
                        _parse_int(filters['pattern'], 0),
                        _parse_int(filters['cut'], 0),
                        filters['encrypt_prefix'],
                        existing_max_seq=existing_max_seq,
                    )

                # Sort generated rows by RollNumber ascending (exact live tail order: A4-3, A4-4...)
                generated.sort(key=lambda x: (x['RollNumber'] or 999999, x['enrollmentno']))
                students = ungenerated + generated

                if not students:
                    flash("No Records Found!!", "warning")

    return render_template(
        'examination/rollno_encryption.html',
        lookups=lookups,
        filters=filters,
        students=students,
        has_ungenerated=has_ungenerated,
        config_locked=config_locked,
        view_triggered=view_triggered,
    )
