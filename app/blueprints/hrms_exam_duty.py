"""
Employee Portal integration for Entrance Test / Invigilator Duty Letters
dispatched from the CCS HAU Pre-Admission Portal (`HAU_Preadmission_Client_Backup`).

Routes registered on `hrms_bp`:
- GET  /hrms/exam-duty-letters
- GET  /hrms/exam-duty-letters/download/<int:dispatch_id>
- POST /hrms/exam-duty-letters/acknowledge/<int:dispatch_id>
"""
import io
import os
import re
from datetime import datetime
from xml.sax.saxutils import escape as xml_escape

from flask import (
    abort, current_app, flash, make_response, redirect, render_template,
    request, session, url_for
)
from app.db import DB
from app.security import is_portal_admin, safe_filename

_PREADM_RAW = os.environ.get('PREADM_DB_NAME', 'HAU_Preadmission_Client_Backup').strip()
PREADM_DB = _PREADM_RAW if re.fullmatch(r'[A-Za-z0-9_]+', _PREADM_RAW) else 'HAU_Preadmission_Client_Backup'

_VERDANA_READY = False
_FONT_REG = 'Helvetica'
_FONT_BOLD = 'Helvetica-Bold'


def _ensure_verdana_fonts():
    """Register Windows TrueType Verdana font family for exact live Duty Letter visual match."""
    global _VERDANA_READY, _FONT_REG, _FONT_BOLD
    if _VERDANA_READY:
        return _FONT_REG, _FONT_BOLD
    _VERDANA_READY = True
    try:
        from reportlab.pdfbase import pdfmetrics
        from reportlab.pdfbase.pdfmetrics import registerFontFamily
        from reportlab.pdfbase.ttfonts import TTFont
        fdir = r'C:\Windows\Fonts'
        reg_p = os.path.join(fdir, 'verdana.ttf')
        bold_p = os.path.join(fdir, 'verdanab.ttf')
        ital_p = os.path.join(fdir, 'verdanai.ttf')
        bi_p = os.path.join(fdir, 'verdanaz.ttf')
        if os.path.isfile(reg_p) and os.path.isfile(bold_p):
            pdfmetrics.registerFont(TTFont('Verdana', reg_p))
            pdfmetrics.registerFont(TTFont('Verdana-Bold', bold_p))
            if os.path.isfile(ital_p):
                pdfmetrics.registerFont(TTFont('Verdana-Italic', ital_p))
            if os.path.isfile(bi_p):
                pdfmetrics.registerFont(TTFont('Verdana-BoldItalic', bi_p))
            registerFontFamily(
                'Verdana',
                normal='Verdana',
                bold='Verdana-Bold',
                italic='Verdana-Italic' if os.path.isfile(ital_p) else 'Verdana',
                boldItalic='Verdana-BoldItalic' if os.path.isfile(bi_p) else 'Verdana-Bold',
            )
            _FONT_REG = 'Verdana'
            _FONT_BOLD = 'Verdana-Bold'
    except Exception:
        _FONT_REG = 'Helvetica'
        _FONT_BOLD = 'Helvetica-Bold'
    return _FONT_REG, _FONT_BOLD


def _resolve_emp_identity():
    """Return (emp_id, emp_code) for the currently logged-in Employee Portal user."""
    emp_id = (session.get('emp_id') or '').strip()
    emp_code = (session.get('emp_code') or session.get('login_name') or '').strip()
    if emp_id and not emp_code:
        try:
            row = DB.fetch_one("SELECT LTRIM(RTRIM(ISNULL(empcode, ''))) AS empcode FROM SAL_Employee_Mst WHERE pk_empid = ?", [emp_id])
            if row and row.get('empcode'):
                emp_code = row['empcode']
        except Exception:
            pass
    elif emp_code and not emp_id:
        try:
            row = DB.fetch_one("SELECT LTRIM(RTRIM(pk_empid)) AS pk_empid FROM SAL_Employee_Mst WHERE empcode = ?", [emp_code])
            if row and row.get('pk_empid'):
                emp_id = row['pk_empid']
        except Exception:
            pass
    return emp_id, emp_code


def get_portal_exam_duty_summary(emp_id=None, emp_code=None):
    """Fetch published Entrance Test Duty Letters for an employee (safe if bridge table absent)."""
    if not emp_id and not emp_code:
        emp_id, emp_code = _resolve_emp_identity()
    if not emp_id and not emp_code:
        return 0, 0, []
    try:
        rows = DB.fetch_all(f"""
            SELECT d.Pk_DispatchID, d.Fk_TrnID, d.Fk_ETID, d.Emp_Id, d.EmpCode,
                   d.StaffName, d.Department, d.Designation, d.ContactNo,
                   d.ExamCenter, d.DutyCategory, d.RoomNo, d.ETName, d.ETDate,
                   d.FromDate, d.ToDate,
                   COALESCE(NULLIF(LTRIM(RTRIM(et.LetterNo)), ''), d.LetterNo) AS LetterNo,
                   CASE WHEN et.LetterDate IS NOT NULL
                        THEN CONVERT(varchar, et.LetterDate, 104)
                        ELSE '' END AS et_letter_date_str,
                   d.AttachmentFile, d.SentBy,
                   CONVERT(varchar, d.SentAt, 103) + ' ' + CONVERT(varchar(5), d.SentAt, 108) AS sent_at_str,
                   ISNULL(d.IsAcknowledged, 0) AS is_ack,
                   CASE WHEN d.AcknowledgedAt IS NOT NULL
                        THEN CONVERT(varchar, d.AcknowledgedAt, 103) + ' ' + CONVERT(varchar(5), d.AcknowledgedAt, 108)
                        ELSE '' END AS ack_at_str
            FROM [{PREADM_DB}].dbo.PA_Portal_DutyLetter_Dispatch d
            LEFT JOIN [{PREADM_DB}].dbo.PA_ET_Master et ON d.Fk_ETID = et.Pk_ETID
            WHERE (d.Emp_Id = ? AND ? <> '') OR (d.EmpCode = ? AND ? <> '')
            ORDER BY d.SentAt DESC, d.Pk_DispatchID DESC
        """, [emp_id or '', emp_id or '', emp_code or '', emp_code or '']) or []
        unack = sum(1 for r in rows if not r.get('is_ack'))
        return len(rows), unack, rows
    except Exception as e:
        print(f"[ExamDuty] get_portal_exam_duty_summary error: {e}", flush=True)
        return 0, 0, []


def _e(val, default=''):
    if val is None:
        return xml_escape(str(default))
    s = str(val).strip()
    return xml_escape(s if s else str(default))


def _format_letter_no(raw_no):
    s = (raw_no or '').strip()
    if not s:
        return 'No. COE/ET-1/2025/475-1475'
    if s.lower().startswith('no.'):
        return s
    return f'No. {s}'


def _build_duty_letter_pdf_bytes(rec: dict, sign_path: str = None) -> bytes:
    """Generate the official 3-page CCS HAU Invigilator Duty Letter PDF matching live sample bit-by-bit."""
    from reportlab.lib import colors
    from reportlab.lib.enums import TA_CENTER, TA_JUSTIFY, TA_LEFT
    from reportlab.lib.pagesizes import A4
    from reportlab.lib.styles import ParagraphStyle
    from reportlab.lib.units import cm
    from reportlab.lib.utils import ImageReader
    from reportlab.platypus import Image, PageBreak, Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

    f_reg, f_bold = _ensure_verdana_fonts()

    buf = io.BytesIO()
    doc = SimpleDocTemplate(
        buf,
        pagesize=A4,
        leftMargin=1.4 * cm,
        rightMargin=1.4 * cm,
        topMargin=1.25 * cm,
        bottomMargin=1.2 * cm,
    )

    indent_pt = 1.35 * cm
    st_norm = ParagraphStyle('pdl_norm', fontName=f_reg, fontSize=8.9, leading=13.5, alignment=TA_LEFT)
    st_indent = ParagraphStyle('pdl_ind', fontName=f_reg, fontSize=8.9, leading=13.5, leftIndent=indent_pt, alignment=TA_LEFT)
    st_indent_b = ParagraphStyle('pdl_ind_b', fontName=f_bold, fontSize=8.9, leading=13.8, leftIndent=indent_pt, alignment=TA_LEFT)
    st_just = ParagraphStyle('pdl_just', fontName=f_reg, fontSize=8.9, leading=14.0, firstLineIndent=indent_pt, alignment=TA_JUSTIFY, spaceAfter=9)
    st_just_tight = ParagraphStyle('pdl_just_t', fontName=f_reg, fontSize=8.9, leading=14.0, firstLineIndent=indent_pt, alignment=TA_JUSTIFY, spaceAfter=2.5)
    st_just_b_tight = ParagraphStyle('pdl_just_bt', fontName=f_bold, fontSize=8.9, leading=14.0, firstLineIndent=indent_pt, alignment=TA_JUSTIFY, spaceAfter=2.5)
    st_just_b = ParagraphStyle('pdl_just_b', fontName=f_bold, fontSize=8.9, leading=14.0, firstLineIndent=indent_pt, alignment=TA_JUSTIFY, spaceAfter=10)
    st_hdr_u = ParagraphStyle('pdl_hdru', fontName=f_bold, fontSize=8.8, leading=12.5, alignment=TA_LEFT, spaceAfter=8)
    st_hdr_c = ParagraphStyle('pdl_hdrc', fontName=f_bold, fontSize=8.8, leading=12.5, alignment=TA_CENTER, spaceAfter=10)
    st_inst = ParagraphStyle('pdl_inst', fontName=f_reg, fontSize=8.1, leading=11.7, alignment=TA_JUSTIFY, spaceAfter=2.4)
    st_inst_b = ParagraphStyle('pdl_inst_b', fontName=f_bold, fontSize=8.1, leading=11.7, alignment=TA_LEFT, spaceAfter=8)
    st_tbl_l = ParagraphStyle('pdl_tbll', fontName=f_reg, fontSize=8.2, leading=11, alignment=TA_CENTER)
    st_tbl_r = ParagraphStyle('pdl_tblr', fontName=f_reg, fontSize=7.4, leading=10.5, alignment=TA_CENTER)
    st_sub_num = ParagraphStyle('pdl_subn', fontName=f_reg, fontSize=8.1, leading=11.6, alignment=TA_LEFT)
    st_sub_txt = ParagraphStyle('pdl_subt', fontName=f_reg, fontSize=8.1, leading=11.6, alignment=TA_LEFT)
    st_sig = ParagraphStyle('pdl_sig', fontName=f_bold, fontSize=8.9, leading=13, alignment=TA_CENTER)

    et_desc = _e(rec.get('ETName'), 'ET-I (2025-26)')
    et_date = _e(rec.get('ETDate'), '28.06.2025')
    letter_no_str = _e(_format_letter_no(rec.get('et_letter_no') or rec.get('LetterNo')))
    letter_date_str = _e(rec.get('et_letter_date_str') or datetime.now().strftime('%d.%m.%Y'))
    staff_name = _e(rec.get('StaffName'))
    desig = _e(rec.get('Designation'))
    cat_desc = _e(rec.get('DutyCategory'), 'Invigilator')
    center_name = _e(rec.get('ExamCenter'), 'Examination Centre')

    phone_tbl = Table(
        [
            [Paragraph('COE', st_norm), Paragraph('-', st_norm), Paragraph('01662 - 289515, 255310, or 255501, 94660 07435', st_norm)],
            [Paragraph('Supdt. - (Control Room)', st_norm), Paragraph('', st_norm), Paragraph('&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;9992911570', st_norm)],
        ],
        colWidths=[4.2 * cm, 1.1 * cm, 11.55 * cm],
    )
    phone_tbl.setStyle(TableStyle([
        ('SPAN', (0, 1), (1, 1)),
        ('LEFTPADDING', (0, 0), (-1, -1), 0),
        ('RIGHTPADDING', (0, 0), (-1, -1), 2),
        ('TOPPADDING', (0, 0), (-1, -1), 1.5),
        ('BOTTOMPADDING', (0, 0), (-1, -1), 1.5),
        ('VALIGN', (0, 0), (-1, -1), 'TOP'),
    ]))
    phone_wrap = Table([['', phone_tbl]], colWidths=[indent_pt, 18.2 * cm - indent_pt])
    phone_wrap.setStyle(TableStyle([
        ('LEFTPADDING', (0, 0), (-1, -1), 0),
        ('RIGHTPADDING', (0, 0), (-1, -1), 0),
        ('TOPPADDING', (0, 0), (-1, -1), 0),
        ('BOTTOMPADDING', (0, 0), (-1, -1), 0),
    ]))

    timing_tbl = Table(
        [[
            Paragraph('Ph.D.', st_tbl_l),
            Paragraph('10:30 am to 12:30 pm', st_tbl_l),
            Paragraph('30 minutes are for completing pre exam activities<br/>and 2 hours exam', st_tbl_r),
        ]],
        colWidths=[5.1 * cm, 5.2 * cm, 7.9 * cm],
    )
    timing_tbl.setStyle(TableStyle([
        ('BOX', (0, 0), (-1, -1), 0.75, colors.black),
        ('VALIGN', (0, 0), (-1, -1), 'MIDDLE'),
        ('TOPPADDING', (0, 0), (-1, -1), 11),
        ('BOTTOMPADDING', (0, 0), (-1, -1), 11),
        ('LEFTPADDING', (0, 0), (-1, -1), 6),
        ('RIGHTPADDING', (0, 0), (-1, -1), 6),
    ]))

    sig_rows = []
    if sign_path and os.path.isfile(sign_path):
        try:
            ir = ImageReader(sign_path)
            iw, ih = ir.getSize()
            w = 3.8 * cm
            h = w * (ih / float(iw)) if iw else 1.5 * cm
            sig_rows.append([Image(sign_path, width=w, height=h)])
            sig_rows.append([Spacer(1, 6)])
        except Exception:
            pass
    sig_rows.append([Paragraph('(Dr. Pawan Kumar)', st_sig)])
    sig_inner = Table(sig_rows, colWidths=[6.2 * cm])
    sig_inner.setStyle(TableStyle([
        ('ALIGN', (0, 0), (-1, -1), 'CENTER'),
        ('LEFTPADDING', (0, 0), (-1, -1), 0),
        ('RIGHTPADDING', (0, 0), (-1, -1), 0),
        ('TOPPADDING', (0, 0), (-1, -1), 0),
        ('BOTTOMPADDING', (0, 0), (-1, -1), 0),
    ]))
    sig_tbl = Table([['', sig_inner]], colWidths=[11.2 * cm, 7.0 * cm])
    sig_tbl.setStyle(TableStyle([
        ('ALIGN', (1, 0), (1, 0), 'CENTER'),
        ('VALIGN', (0, 0), (-1, -1), 'TOP'),
    ]))

    p2_top = [
        f'1.&nbsp;&nbsp;Reach your allotted centre on <b>{et_date} by 8:00 am.</b>',
        '2.&nbsp;&nbsp;Mark your attendance and collect duty cards from staff at the gate. Your duty room will be mentioned on duty cards/attendance sheets.',
        '3.&nbsp;&nbsp;Please report to your Centre Supdt. immediately for instructions in one of the rooms/ hall <b>(between 8:30-8:45 am)</b>.',
        '4.&nbsp;&nbsp;Display seating arrangement on the entrance door of your room. Check roll number slips on the seats. It should match with seating plan. It may either be line pattern or as zig zag pattern. If any problem, pl. contact your Dy. Supdt.',
        '5.&nbsp;&nbsp;The examination work will start at <b>10:00 am.</b> The candidates will fill up the OMR sheets Side-I and complete other formalities (attendance, thumb impression, Q.B. no., Q.B series etc.) between <b>10:00 am to 10:30 am.</b>',
        '6.&nbsp;&nbsp;<b>The program wise timings of test will be :</b>',
    ]
    p2_bot = [
        '7.&nbsp;&nbsp;<b>Allow the entry of the candidates at 9:00 am.</b>',
        '8.&nbsp;&nbsp;Only those candidates possessing <b>VALID ADMIT CARDS</b> of your room and whose roll numbers figure in the list of a particular room will be allowed. Do not allow the candidates to enter in the room without colour photo duly self attested on the admit card.',
        '9.&nbsp;&nbsp;Kindly check while candidates entering in your room that he/she does not possess any mobile or objectionable items (as listed at Sr. No. 11) in the room.',
        '10.&nbsp;No candidate will be allowed to enter the centre 30 minutes after the start of examination.',
        '11.&nbsp;Following items are not allowed to carry inside the examination centre/examination room under any circumstances; all ornaments/jewellery, religious symbol etc., any metallic item personal belongings like bag etc., wrist watch, camera, calculator, mobile phone, pager, blue tooth, earphones, purse, log tables, health band, electronic gadgets with or without built-in-calculators, geometry/plastic pouch, blank or printed papers, written chits etc.<br/><b>Candidates found possessing any of the these items will CONSTITUTE AS USE OF UNFAIR MEANS AND WILL BE DISQUALIFIED FOR HIS/HER RIGHT TO ADMISSION.</b>',
        '12.&nbsp;<b>No arrangement will be made at the centre for keeping any articles/ items belonging to the candidates.</b>',
        '13.&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;<b>Please ensure that candidates should not have goggles/sunglasses and caps during examination. Please ensure that candidate should not have face covered with cloth/mask during photography.</b>',
        '14.&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;In case of any discrepancy/enquiry regarding the roll number/Centre/Admit Card etc. contact the Centre Superintendent.',
        '15.&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;<b>Invigilator will sign on the Admit Card of the candidate after duly verification of his/her identity.</b>',
        '16.&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;The candidate will hand over OMR Sheet &amp; Admit Card (University copy) to the Invigilator(s) before leaving the examination hall.',
        '17.&nbsp;<b>Candidates appearing for UG Entrance Test may be allowed to carry away the question booklet after the examination is over, Candidates are not allowed to carry away the question booklet in case of PG. So collect the used Question Booklets from candidates.</b>',
        '18.&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;Photography of the candidates will be taken with their photography roll number sheet.',
        '19.&nbsp;No candidate should be allowed to leave the room before the end of the examination. A candidate may, however, be allowed to leave the room under very exceptional circumstances such as serious illness with the prior permission of the Centre Supdt.',
        "20.&nbsp;<b>Please ensure that candidates 'absent' be marked with RED pen on the attendance sheet by encircling the same.</b>",
    ]
    p3_before = [
        '1.&nbsp;&nbsp;Ensure that the candidates are seated according to seating plan on his/her allotted seat.',
        '2.&nbsp;&nbsp;<b>Distribute the OMR sheets at 10:00 am as per seating plan and instruct the candidates for its proper filling.</b>',
        '3.&nbsp;&nbsp;Take the attendance, thumb impression (left for male and right for female), QB no., QB series etc. on prescribed <b>proforma between 10:00 am to 10:30 am.</b>',
        '4.&nbsp;&nbsp;Sealed packets of the question booklets will be opened by the Invigilators 5 minutes (<b>10:25 am</b>) before the start of the examination. <b>Please ensure that the order in which the OMR/Question booklets are arranged is not disturbed.</b>',
        '5.&nbsp;&nbsp;Distribute Question booklets and OMR sheets strictly as per the prescribed procedure (explained during the instructions) and as per list. <b>It will be in ascending order.</b>',
        '6.&nbsp;&nbsp;<b>If any candidate is absent, leave question booklet and OMR sheet on his/her seat. Collect those 30 minutes after the start of the test.</b>',
        '7.&nbsp;&nbsp;Direct the candidates to fill up his/her particulars on the OMR sheet with black/blue pens only. No pencil or other colour is allowed.',
        '8.&nbsp;&nbsp;Direct the candidates to check the question booklet thoroughly before writing their roll numbers on them. If it is <b>defective, the same should be replaced by the one having the same series e.g. A be replaced by A only.</b>',
        '9.&nbsp;&nbsp;Make announcement in your room that If, by chance, a question is unanswerable or having multiple answers, such questions shall be judged by experts for any errors (post exam moderation) and due advantage would be given to all the candidates.',
        '10.&nbsp;Direct the candidates to fill up the roll numbers <b>in words and figures</b> on the question booklets also.',
        '11.&nbsp;<b>Both the invigilator(s) must check thoroughly the roll numbers of the candidate both on question booklets and OMR sheets, and thereafter should put their signatures. Any OMR found signed by invigilator (s) without checking or not having roll numbers or without dark circles or proper roll numbers are liable for strict action by the authority.</b>',
        '12.&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;The candidates should be informed that questions are to be attempted on OMR sheets by filling/darkening the circle as described in the instructions on admit card.',
        '13.&nbsp;Collect <b>UNUSED</b> question booklets and <b>OMR</b> sheets of absentees <b>30 minutes</b> after the start of examination and hand over these to the Dy. Supdt.',
        '14.&nbsp;<b>No candidate should be allowed to leave the room before the end of the examination. A candidate may, however, be allowed to leave the room under very exceptional circumstances such as serious illness with the prior permission of the Centre Supdt.</b>',
        '15.&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;The members of the photography team carrying appropriate Duty Cards are allowed entry in the room for photography.',
    ]
    p3_after = [
        '1.&nbsp;&nbsp;The Invigilators will collect the <b>USED OMR</b> sheets and <b>ADMIT CARDS</b> at the end of examination.',
        '2.&nbsp;&nbsp;Please arrange OMR sheets roll number-wise and hand over these to the Dy. Supdt. The invigilator(s) must ensure that <b>the number of Used/ Unused Question Booklets, Used/ Unused OMR sheets must tally with the number of candidates listed as present in the attendance sheet.</b>',
        '3.&nbsp;&nbsp;Hand over the following materials to Dy. Supdt.',
    ]
    sub_items = [
        ('i.', 'Attendance sheets'),
        ('ii.', 'Envelopes of Used and Unused OMR sheets'),
        ('iii.', 'Envelopes of Used/Unused Question booklets'),
        ('iv.', 'Envelope of photography roll numbers'),
        ('v.', 'Envelope of Admit Cards'),
        ('vi.', 'Check list duly signed'),
        ('vii.', 'All other materials related to exam.'),
    ]
    sub_tbl = Table(
        [[Paragraph(rn, st_sub_num), Paragraph(tx, st_sub_txt)] for rn, tx in sub_items],
        colWidths=[1.05 * cm, 17.15 * cm],
    )
    sub_tbl.setStyle(TableStyle([
        ('LEFTPADDING', (0, 0), (-1, -1), 0),
        ('RIGHTPADDING', (0, 0), (-1, -1), 0),
        ('TOPPADDING', (0, 0), (-1, -1), 1.5),
        ('BOTTOMPADDING', (0, 0), (-1, -1), 1.5),
        ('VALIGN', (0, 0), (-1, -1), 'TOP'),
    ]))

    story = [
        # Page 1
        Paragraph('From', st_norm),
        Spacer(1, 10),
        Paragraph(f'Registrar-cum-Coordinator, {et_desc}<br/>CCS HAU, Hisar', st_indent),
        Spacer(1, 24),
        Paragraph('To', st_norm),
        Spacer(1, 10),
        Paragraph(f'{staff_name}<br/>{desig}', st_indent_b),
        Spacer(1, 22),
        Paragraph(f'{letter_no_str}<br/>Dated:{letter_date_str}', st_indent_b),
        Spacer(1, 14),
        Paragraph(f'<b>Subject:</b> Duty Letter, {et_desc}', st_norm),
        Spacer(1, 12),
        Paragraph('Dear Colleague,', st_norm),
        Spacer(1, 10),
        Paragraph(
            f'I have been authorized by the Vice Chancellor, CCS HAU, Hisar to coordinate the conduct '
            f'and evaluation work of {et_desc} scheduled to be held on <b>{et_date}.</b> In this connection, '
            f'you have been detailed for duty as <b>{cat_desc}</b> in <b>{center_name}</b> on <b>{et_date}</b> at '
            f'<b>8:00 a.m.</b> onwards till the completion of this test.',
            st_just
        ),
        Paragraph('For this assignment you will be paid honorarium as per approved rates of the University.', st_just_tight),
        Paragraph('Please intimate personally to the office of the undersigned if your ward/blood relative is appearing in the test.', st_just_b_tight),
        Paragraph('You are also requested not to carry mobile phone etc. in the examination centre on the day of entrance test.', st_just_b),
        Paragraph('You may contact <b>Dr. Somveer, Supdt. (Control Room)</b> in person for any clarification or additional information. The telephone numbers are:-', st_just),
        phone_wrap,
        Spacer(1, 12),
        Paragraph('As per the orders of the Vice Chancellor, absence from duty without valid reason and prior permission from the undersigned shall be considered as an act of indiscipline.', st_just_b),
        Paragraph('Your cooperation is solicited for the smooth and fair conduct of the entrance test.', st_just),
        Spacer(1, 12),
        sig_tbl,
        # Page 2
        PageBreak(),
        Paragraph('<u>GENERAL INSTRUCTIONS</u>', st_hdr_u),
        *[Paragraph(t, st_inst) for t in p2_top],
        Spacer(1, 14),
        timing_tbl,
        Spacer(1, 16),
        Paragraph('Kindly follow the timing schedule strictly as per respective programme in your centre.', st_inst_b),
        *[Paragraph(t, st_inst) for t in p2_bot],
        # Page 3
        PageBreak(),
        Paragraph('<u>BEFORE AND DURING THE TEST</u>', st_hdr_c),
        *[Paragraph(t, st_inst) for t in p3_before],
        Spacer(1, 6),
        Paragraph('<u>AFTER THE TEST</u>', st_hdr_u),
        *[Paragraph(t, st_inst) for t in p3_after],
        Spacer(1, 2),
        sub_tbl,
    ]
    doc.build(story)
    return buf.getvalue()


def register_exam_duty_routes(hrms_bp):
    @hrms_bp.route('/exam-duty-letters')
    def exam_duty_letters():
        if 'user_id' not in session:
            return redirect(url_for('auth.login'))
        emp_id, emp_code = _resolve_emp_identity()
        total_cnt, unack_cnt, duties = get_portal_exam_duty_summary(emp_id, emp_code)
        return render_template(
            'hrms/exam_duty_letters.html',
            duties=duties,
            total_cnt=total_cnt,
            unack_cnt=unack_cnt,
            emp_code=emp_code,
        )

    @hrms_bp.route('/exam-duty-letters/download/<int:dispatch_id>')
    def download_exam_duty_letter(dispatch_id):
        if 'user_id' not in session:
            return redirect(url_for('auth.login'))
        emp_id, emp_code = _resolve_emp_identity()
        try:
            rec = DB.fetch_one(f"""
                SELECT d.*,
                       LTRIM(RTRIM(ISNULL(et.LetterNo, ''))) AS et_letter_no,
                       CASE WHEN et.LetterDate IS NOT NULL
                            THEN CONVERT(varchar, et.LetterDate, 104)
                            ELSE '' END AS et_letter_date_str
                FROM [{PREADM_DB}].dbo.PA_Portal_DutyLetter_Dispatch d
                LEFT JOIN [{PREADM_DB}].dbo.PA_ET_Master et ON d.Fk_ETID = et.Pk_ETID
                WHERE d.Pk_DispatchID = ?
            """, [dispatch_id])
        except Exception as e:
            print(f"[ExamDuty] download fetch error: {e}", flush=True)
            rec = None
        if not rec:
            abort(404)

        rec_emp_id = (rec.get('Emp_Id') or '').strip()
        rec_emp_code = (rec.get('EmpCode') or '').strip()
        if not is_portal_admin() and rec_emp_id != emp_id and (not emp_code or rec_emp_code.lower() != emp_code.lower()):
            abort(403)

        sign_path = os.path.join(current_app.root_path, 'static', 'images', 'pawan_kumar_sign.png')
        pdf_bytes = _build_duty_letter_pdf_bytes(rec, sign_path=sign_path)
        fname = safe_filename(
            f"Duty_Letter_{rec_emp_code or rec_emp_id}_{rec.get('ETName') or dispatch_id}.pdf",
            default="Invigilator_Duty_Letter.pdf",
            ext=".pdf",
        )
        resp = make_response(pdf_bytes)
        resp.headers['Content-Type'] = 'application/pdf'
        resp.headers['Content-Disposition'] = f'inline; filename="{fname}"'
        return resp

    @hrms_bp.route('/exam-duty-letters/acknowledge/<int:dispatch_id>', methods=['POST'])
    def acknowledge_exam_duty_letter(dispatch_id):
        if 'user_id' not in session:
            return redirect(url_for('auth.login'))
        emp_id, emp_code = _resolve_emp_identity()
        try:
            rec = DB.fetch_one(f"""
                SELECT Pk_DispatchID, Emp_Id, EmpCode FROM [{PREADM_DB}].dbo.PA_Portal_DutyLetter_Dispatch
                WHERE Pk_DispatchID = ?
            """, [dispatch_id])
            if not rec:
                abort(404)
            rec_emp_id = (rec.get('Emp_Id') or '').strip()
            rec_emp_code = (rec.get('EmpCode') or '').strip()
            if not is_portal_admin() and rec_emp_id != emp_id and (not emp_code or rec_emp_code.lower() != emp_code.lower()):
                abort(403)
            DB.execute(f"""
                UPDATE [{PREADM_DB}].dbo.PA_Portal_DutyLetter_Dispatch
                SET IsAcknowledged = 1, AcknowledgedAt = GETDATE()
                WHERE Pk_DispatchID = ?
            """, [dispatch_id])
            flash('Entrance Test Duty Letter receipt acknowledged successfully.', 'success')
        except Exception as e:
            flash(f'Could not acknowledge duty letter: {e}', 'danger')
        return redirect(url_for('hrms.exam_duty_letters'))
