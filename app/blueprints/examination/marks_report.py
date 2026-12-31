import io
import os
import datetime
from xml.sax.saxutils import escape as xml_escape
from flask import make_response
from reportlab.lib.pagesizes import letter, portrait
from reportlab.lib import colors
from reportlab.platypus import SimpleDocTemplate, Table, TableStyle, Paragraph
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.enums import TA_LEFT, TA_CENTER, TA_RIGHT
from reportlab.pdfgen import canvas
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont


# ---------------------------------------------------------------------------
# Register real Windows TrueType fonts (Times New Roman & Arial) to match the
# live CCS HAU Crystal Reports PDF (StudentMarksReportPG_PHD.pdf) bit-for-bit.
# ---------------------------------------------------------------------------
_FONTS_REGISTERED = False
_FONT_SERIF = 'Times-Roman'
_FONT_SERIF_B = 'Times-Bold'
_FONT_SANS = 'Helvetica'
_FONT_SANS_B = 'Helvetica-Bold'


def _ensure_fonts():
    global _FONTS_REGISTERED, _FONT_SERIF, _FONT_SERIF_B, _FONT_SANS, _FONT_SANS_B
    if _FONTS_REGISTERED:
        return
    win_fonts = os.path.join(os.environ.get('WINDIR', r'C:\Windows'), 'Fonts')
    mapping = [
        ('TNR', 'times.ttf'),
        ('TNR-Bold', 'timesbd.ttf'),
        ('ArialTTF', 'arial.ttf'),
        ('ArialTTF-Bold', 'arialbd.ttf'),
    ]
    loaded = {}
    for name, fname in mapping:
        fpath = os.path.join(win_fonts, fname)
        if os.path.isfile(fpath):
            try:
                pdfmetrics.registerFont(TTFont(name, fpath))
                loaded[name] = True
            except Exception:
                loaded[name] = False
    if loaded.get('TNR'):
        _FONT_SERIF = 'TNR'
    if loaded.get('TNR-Bold'):
        _FONT_SERIF_B = 'TNR-Bold'
    if loaded.get('ArialTTF'):
        _FONT_SANS = 'ArialTTF'
    if loaded.get('ArialTTF-Bold'):
        _FONT_SANS_B = 'ArialTTF-Bold'
    _FONTS_REGISTERED = True


def _esc(val):
    return xml_escape(str(val if val is not None else ''))


def _format_exam_col_header(col_name, max_val):
    """
    Matches exact live Crystal Reports 2-line header style:
      'Midterm Theory' + 'Marks (30)'
      'Final Theory'   + 'Marks (45)'
      'Practical'      + 'Marks (25)'
    """
    clean = (
        str(col_name or '')
        .replace(' PG', '')
        .replace(' UG', '')
        .replace(' PG ', ' ')
        .replace(' UG ', ' ')
        .strip()
    )
    if clean.lower().endswith('marks'):
        return f"{_esc(clean)}<br/>({_esc(max_val)})"
    return f"{_esc(clean)}<br/>Marks ({_esc(max_val)})"


def build_internal_marks_report_pdf_bytes(course_info, students, exam_columns, is_submitted, is_pg_phd=False):
    """
    Renders the exact CCS HAU Internal Awards / Grade Submission Report matching
    live Crystal Reports `StudentMarksReportPG_PHD.pdf` bit-for-bit:
      - US Letter portrait (612 x 792 pt), left/right margin 29.5 pt (table width 560.5 pt)
      - Times New Roman Bold headings (18.05 / 12.35 / 10.65 / 14.45 pt) & labels (12.35 pt)
      - Arial Bold date/time (10.5 pt) & Submitted status (12.25 pt)
      - Arial Regular (8.95 pt) values inside metadata box & student rows (26.0 pt row height!)
      - Times New Roman Bold (10.65 pt) marks table headers (31.3 pt header height) & 3-part signature footer
    """
    _ensure_fonts()
    buffer = io.BytesIO()

    degree_name = str(course_info.get('degree_name', '') or '')
    if not is_pg_phd:
        is_pg_phd = any(x in degree_name for x in ['M.Sc', 'Ph.D', 'M.Tech', 'MBA', 'PG Diploma', 'M.F.Sc'])

    # Exact live page geometry (612 x 792 pt US Letter)
    PAGE_W, PAGE_H = portrait(letter)  # 612.0, 792.0
    LEFT_X = 29.5
    RIGHT_X = 590.0
    CONTENT_W = RIGHT_X - LEFT_X       # 560.5 pt
    CENTER_X = 297.0                   # Exact visual center matching live PDF (188.1..405.2 mid = 296.65)

    # Exact live date & time format: "12/29/2026" and "7:19:06PM"
    now_dt = datetime.datetime.now()
    date_str = f"{now_dt.month}/{now_dt.day}/{now_dt.year}"
    time_str = now_dt.strftime("%I:%M:%S%p").lstrip('0')
    status_str = "Submitted" if is_submitted else "Not Submitted"

    # Styles matching exact Crystal Reports font faces & sizes
    st_meta_lbl = ParagraphStyle(
        'CR_MetaLbl', fontName=_FONT_SERIF_B, fontSize=12.35, leading=14.2,
        alignment=TA_LEFT, textColor=colors.black,
    )
    st_meta_val = ParagraphStyle(
        'CR_MetaVal', fontName=_FONT_SANS, fontSize=8.95, leading=11.4,
        alignment=TA_LEFT, textColor=colors.black,
    )
    st_tbl_hdr = ParagraphStyle(
        'CR_TblHdr', fontName=_FONT_SERIF_B, fontSize=10.65, leading=13.8,
        alignment=TA_CENTER, textColor=colors.black,
    )
    st_tbl_hdr_l = ParagraphStyle(
        'CR_TblHdrL', fontName=_FONT_SERIF_B, fontSize=10.65, leading=13.8,
        alignment=TA_LEFT, textColor=colors.black,
    )
    st_cell_sno = ParagraphStyle(
        'CR_Sno', fontName=_FONT_SANS, fontSize=9.85, leading=11.5,
        alignment=TA_CENTER, textColor=colors.black,
    )
    st_cell_c = ParagraphStyle(
        'CR_CellC', fontName=_FONT_SANS, fontSize=8.95, leading=11.0,
        alignment=TA_CENTER, textColor=colors.black,
    )
    st_cell_l = ParagraphStyle(
        'CR_CellL', fontName=_FONT_SANS, fontSize=8.95, leading=11.2,
        alignment=TA_LEFT, textColor=colors.black,
    )

    # Pre-build the 4-row Metadata Table (exact Crystal Reports column widths & min row heights!)
    # Vertical line Xs in live PDF: 29.8, 150.8, 266.2, 409.2, 590.5 -> widths 121.0, 115.4, 143.0, 181.1 = 560.5 pt
    meta_col_widths = [121.0, 115.4, 143.0, 181.1]
    crhr = f"{course_info.get('crhr_theory', 0)}+{course_info.get('crhr_practical', 0)}"
    sess_name = str(course_info.get('session_name', '') or '')
    sem_name = str(course_info.get('semester_name', '') or '')
    course_code_str = f"{course_info.get('course_code', '')}( {crhr} )" if course_info.get('course_code') else ''

    meta_data = [
        [
            Paragraph("Name of the Deptt.", st_meta_lbl),
            Paragraph(_esc(course_info.get('dept_name', '')), st_meta_val),
            Paragraph("Name of Instructor(s)", st_meta_lbl),
            Paragraph(_esc(course_info.get('instructor_name', '')), st_meta_val),
        ],
        [
            Paragraph("Course No.", st_meta_lbl),
            Paragraph(_esc(course_code_str), st_meta_val),
            Paragraph("Course Title", st_meta_lbl),
            Paragraph(_esc(course_info.get('course_name', '')), st_meta_val),
        ],
        [
            Paragraph("Degree", st_meta_lbl),
            Paragraph(_esc(degree_name), st_meta_val),
            Paragraph("Semester", st_meta_lbl),
            Paragraph(_esc(sem_name), st_meta_val),
        ],
        [
            Paragraph("Exam", st_meta_lbl),
            Paragraph(_esc(sess_name), st_meta_val),
            Paragraph("Max. Marks", st_meta_lbl),
            Paragraph(_esc(course_info.get('total_max_marks', '')), st_meta_val),
        ],
    ]

    # Exact live row heights: [26.8, 29.4, 28.3, 26.5] = 111.0 pt (auto-expands cleanly if long text wraps!)
    min_meta_heights = [26.8, 29.4, 28.3, 26.5]
    meta_style_cmds = [
        ('GRID', (0, 0), (-1, -1), 1.0, colors.black),
        ('BOX', (0, 0), (-1, -1), 1.0, colors.black),
        ('VALIGN', (0, 0), (-1, -1), 'MIDDLE'),
        ('LEFTPADDING', (0, 0), (0, -1), 5.5),
        ('LEFTPADDING', (1, 0), (1, -1), 4.5),
        ('LEFTPADDING', (2, 0), (2, -1), 4.5),
        ('LEFTPADDING', (3, 0), (3, -1), 4.5),
        ('RIGHTPADDING', (0, 0), (-1, -1), 4.0),
        ('TOPPADDING', (0, 0), (-1, -1), 3.0),
        ('BOTTOMPADDING', (0, 0), (-1, -1), 3.0),
    ]

    # Measure natural height of each metadata row so long college/dept names never clip while preserving exact min heights
    probe_meta = Table(meta_data, colWidths=meta_col_widths)
    probe_meta.setStyle(TableStyle(meta_style_cmds))
    probe_meta.wrap(CONTENT_W, 300)
    final_meta_heights = [
        max(min_h, nat_h)
        for min_h, nat_h in zip(min_meta_heights, probe_meta._rowHeights)
    ]
    meta_total_h = sum(final_meta_heights)  # 111.0 pt standard

    # Top margin: meta box starts at y_top = 124.0, gap below meta box = 24.2 pt -> marks table starts at 124.0 + meta_total_h + 24.2
    META_TOP_Y_FROM_TOP = 124.0
    MARKS_TOP_Y_FROM_TOP = META_TOP_Y_FROM_TOP + meta_total_h + 24.2  # 259.2 pt exact!

    class CrystalMarksCanvas(canvas.Canvas):
        def __init__(self, *args, **kwargs):
            canvas.Canvas.__init__(self, *args, **kwargs)
            self._saved_page_states = []

        def showPage(self):
            self._saved_page_states.append(dict(self.__dict__))
            self._startPage()

        def save(self):
            num_pages = len(self._saved_page_states)
            for state in self._saved_page_states:
                self.__dict__.update(state)
                self.draw_header_footer(num_pages)
                canvas.Canvas.showPage(self)
            canvas.Canvas.save(self)

        def draw_header_footer(self, page_count):
            self.saveState()
            self.setFillColor(colors.black)

            # 1. Exact Top Headings (y_from_bottom = PAGE_H - y_baseline_from_top)
            self.setFont(_FONT_SERIF_B, 18.05)
            main_heading = "Dean Post Graduate Studies" if is_pg_phd else "Controller of Examination"
            self.drawCentredString(CENTER_X, PAGE_H - 36.5, main_heading)

            # Date & Time at top right (exact live x/y: Arial Bold 10.5 pt)
            self.setFont(_FONT_SANS_B, 10.50)
            self.drawRightString(529.0, PAGE_H - 34.0, date_str)
            self.drawRightString(RIGHT_X, PAGE_H - 34.0, time_str)

            # University Subtitle (Times New Roman Bold 12.35 pt)
            self.setFont(_FONT_SERIF_B, 12.35)
            univ_str = "CCS Haryana Agricultural University,Hisar" if is_pg_phd else "CCS Haryana Agricultural University, Hisar"
            self.drawCentredString(CENTER_X, PAGE_H - 58.0, univ_str)

            # Final Examination & Semester (Times New Roman Bold 10.65 pt)
            self.setFont(_FONT_SERIF_B, 10.65)
            self.drawCentredString(CENTER_X, PAGE_H - 83.0, f"Final Examination : {sess_name}  Semester : {sem_name}")

            # Internal Awards (Times New Roman Bold 14.45 pt)
            self.setFont(_FONT_SERIF_B, 14.45)
            self.drawCentredString(CENTER_X, PAGE_H - 101.8, "Internal Awards")

            # Submitted / Not Submitted (Arial Bold 12.25 pt, right above metadata box!)
            self.setFont(_FONT_SANS_B, 12.25)
            self.drawRightString(566.0, PAGE_H - 116.0, status_str)

            # 2. Metadata Table (exact position y_top = 124.0, width = 560.5 pt)
            m_tbl = Table(meta_data, colWidths=meta_col_widths, rowHeights=final_meta_heights)
            m_tbl.setStyle(TableStyle(meta_style_cmds))
            m_tbl.wrap(CONTENT_W, 300)
            m_tbl.drawOn(self, LEFT_X, PAGE_H - META_TOP_Y_FROM_TOP - meta_total_h)

            # 3. Signature Footer (Times New Roman Bold 10.65 pt at y_top = 768.0 -> y_from_bottom = 24.0 pt)
            self.setFont(_FONT_SERIF_B, 10.65)
            sig_y = PAGE_H - 767.5  # 24.5 pt from bottom (exact live y=758..770!)
            if is_pg_phd:
                self.drawString(33.8, sig_y, "Signature of Instructor")
                self.drawCentredString(CENTER_X, sig_y, "Head of Department")
                self.drawRightString(573.0, sig_y, "Dean Post Graduate Studies")
            else:
                self.drawString(33.8, sig_y, "Controller of Examination")
                self.drawCentredString(CENTER_X, sig_y, "Head of Department")
                self.drawRightString(573.0, sig_y, "Signature of Instructor")
                self.setFont(_FONT_SANS, 8.95)
                self.drawCentredString(CENTER_X, sig_y - 12.0, "Online Approved Yes/No")

            # Only show Page X of Y when multi-page (keeps 1-page report 100% clean like live Crystal Report!)
            if page_count > 1:
                self.setFont(_FONT_SANS, 8.5)
                self.drawRightString(RIGHT_X, 11.0, f"Page {self._pageNumber} of {page_count}")

            self.restoreState()

    doc = SimpleDocTemplate(
        buffer,
        pagesize=portrait(letter),
        leftMargin=LEFT_X,
        rightMargin=PAGE_W - RIGHT_X,
        topMargin=MARKS_TOP_Y_FROM_TOP,
        bottomMargin=52.0,
    )

    # -----------------------------------------------------------------------
    # Build Marks Grid (Exact Crystal Reports column widths & 26.0 pt rows!)
    # -----------------------------------------------------------------------
    if is_pg_phd:
        marks_header = [
            Paragraph("S.No", st_tbl_hdr),
            Paragraph("Admn.No.", st_tbl_hdr),
            Paragraph("Name Of Student", st_tbl_hdr_l),
        ]
    else:
        marks_header = [
            Paragraph("S.No", st_tbl_hdr),
            Paragraph("Roll No.", st_tbl_hdr),
            Paragraph("Admn.No.", st_tbl_hdr),
            Paragraph("Name Of Student", st_tbl_hdr_l),
        ]

    for col in exam_columns:
        marks_header.append(Paragraph(_format_exam_col_header(col.get('name', ''), col.get('max_val', '')), st_tbl_hdr))
    marks_header.append(Paragraph("Total", st_tbl_hdr))

    marks_data = [marks_header]

    for idx, student in enumerate(students):
        roll_no = student.get('originalRollNo') or student.get('AdmissionNo') or student.get('roll_no') or ''
        enr_no = student.get('enrollmentno') or ''
        full_name = str(student.get('fullname', '') or '')

        if is_pg_phd:
            row = [
                Paragraph(str(idx + 1), st_cell_sno),
                Paragraph(_esc(enr_no), st_cell_c),
                Paragraph(_esc(full_name), st_cell_l),
            ]
        else:
            row = [
                Paragraph(str(idx + 1), st_cell_sno),
                Paragraph(_esc(roll_no), st_cell_c),
                Paragraph(_esc(enr_no), st_cell_c),
                Paragraph(_esc(full_name), st_cell_l),
            ]

        total = 0
        has_num = False
        for col in exam_columns:
            mark_data = student.get('marks', {}).get(str(col['id']), {})
            if mark_data.get('absent'):
                row.append(Paragraph("Absent", st_cell_c))
            else:
                val = mark_data.get('val', '')
                if val is not None and val != '':
                    try:
                        v = float(val)
                        if v.is_integer():
                            v = int(v)
                        total += v
                        has_num = True
                        row.append(Paragraph(str(v), st_cell_c))
                    except Exception:
                        row.append(Paragraph(_esc(val), st_cell_c))
                else:
                    row.append(Paragraph("", st_cell_c))

        if has_num:
            if isinstance(total, float) and total.is_integer():
                total = int(total)
            row.append(Paragraph(str(total), st_cell_c))
        else:
            row.append(Paragraph("", st_cell_c))
        marks_data.append(row)

    # If zero students, still render 1 empty bordered row (matches live StudentMarksReportPG_PHD.pdf!)
    if len(marks_data) == 1:
        marks_data.append([Paragraph("", st_cell_c) for _ in range(len(marks_header))])

    # Exact column widths matching live Crystal Report Xs (29.0, 60.5, 141.8, 245.5, ..., 528.8, 589.0)
    num_exams = len(exam_columns)
    total_col_w = 60.2
    if is_pg_phd:
        base_widths = [31.5, 81.3, 103.7]  # S.No, Admn.No., Name Of Student
        if num_exams == 3:
            # Exact live 3-exam widths (97.3, 99.4, 87.1 -> sum = 283.8 pt)
            exam_widths = [97.3, 99.4, 87.1]
        elif num_exams > 0:
            rem = CONTENT_W - sum(base_widths) - total_col_w
            exam_widths = [rem / num_exams] * num_exams
        else:
            # Give extra space to Name if 0 exams
            base_widths[2] += CONTENT_W - sum(base_widths) - total_col_w
            exam_widths = []
    else:
        base_widths = [31.5, 54.0, 78.0, 118.0]  # S.No, Roll No., Admn.No., Name Of Student
        rem = CONTENT_W - sum(base_widths) - total_col_w
        exam_widths = ([rem / num_exams] * num_exams) if num_exams > 0 else []

    col_widths = base_widths + exam_widths + [total_col_w]

    # Exact Crystal Reports row heights: header = 31.3 pt, every student row = 26.0 pt (auto-expands if name wraps to 3 lines)
    tbl_style_cmds = [
        ('GRID', (0, 0), (-1, -1), 1.0, colors.black),
        ('BOX', (0, 0), (-1, -1), 1.0, colors.black),
        ('VALIGN', (0, 0), (-1, -1), 'MIDDLE'),
        ('LEFTPADDING', (0, 0), (-1, -1), 3.0),
        ('RIGHTPADDING', (0, 0), (-1, -1), 3.0),
        ('TOPPADDING', (0, 0), (-1, -1), 3.0),
        ('BOTTOMPADDING', (0, 0), (-1, -1), 3.0),
    ]
    probe_marks = Table(marks_data, colWidths=col_widths)
    probe_marks.setStyle(TableStyle(tbl_style_cmds))
    probe_marks.wrap(CONTENT_W, 10000)
    row_heights = [
        max(31.3 if r_i == 0 else 26.0, nat_h)
        for r_i, nat_h in enumerate(probe_marks._rowHeights)
    ]

    marks_table = Table(marks_data, colWidths=col_widths, rowHeights=row_heights, repeatRows=1)
    marks_table.setStyle(TableStyle(tbl_style_cmds))

    doc.build([marks_table], canvasmaker=CrystalMarksCanvas)

    pdf = buffer.getvalue()
    buffer.close()
    return pdf


def generate_internal_marks_report_pdf(course_info, students, exam_columns, is_submitted, is_pg_phd=False):
    pdf = build_internal_marks_report_pdf_bytes(course_info, students, exam_columns, is_submitted, is_pg_phd=is_pg_phd)
    response = make_response(pdf)
    response.headers['Content-Type'] = 'application/pdf'
    response.headers['Content-Disposition'] = 'inline; filename=Internal_Marks_Report.pdf'
    return response
