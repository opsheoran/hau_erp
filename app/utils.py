import io
import os
from reportlab.lib.pagesizes import A4, landscape
from reportlab.platypus import SimpleDocTemplate, Table, TableStyle, Paragraph, Spacer, Image, PageBreak
from reportlab.lib import colors
from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle
from reportlab.lib.units import cm
from reportlab.lib.enums import TA_CENTER, TA_JUSTIFY, TA_LEFT

def generate_programme_of_work_pdf(students_data):
    import os
    buffer = io.BytesIO()
    doc = SimpleDocTemplate(buffer, pagesize=A4, rightMargin=1.2*cm, leftMargin=1.2*cm, topMargin=1.2*cm, bottomMargin=1.2*cm)
    styles = getSampleStyleSheet()
    
    # Custom Styles matching legacy Verdana 10.5pt look
    style_centered = ParagraphStyle(name='Centered', parent=styles['Normal'], alignment=TA_CENTER, fontName='Helvetica-Bold', fontSize=12, leading=14)
    style_title = ParagraphStyle(name='Title', parent=styles['Normal'], alignment=TA_CENTER, fontName='Helvetica-Bold', fontSize=11, spaceAfter=8, textTransform='uppercase')
    style_normal = ParagraphStyle(name='NormalSmall', parent=styles['Normal'], fontSize=10, leading=13)
    style_justify = ParagraphStyle(name='Justify', parent=styles['Normal'], fontSize=10, leading=13, alignment=TA_JUSTIFY)
    style_table_header = ParagraphStyle(name='THeader', parent=styles['Normal'], fontSize=9, fontName='Helvetica-Bold', alignment=TA_CENTER)
    style_table_cell = ParagraphStyle(name='TCell', parent=styles['Normal'], fontSize=9, leading=11)
    style_table_cell_center = ParagraphStyle(name='TCellCenter', parent=styles['Normal'], fontSize=9, leading=11, alignment=TA_CENTER)
    
    elements = []
    logo_path = os.path.join(os.getcwd(), "app", "static", "images", "logo.png")

    for s_data in students_data:
        info = s_data['info']
        
        # Header with Logo
        logo = Image(logo_path, width=1.6*cm, height=1.6*cm) if os.path.exists(logo_path) else ""
        header_table = Table([
            [logo, Paragraph("CHAUDHARY CHARAN SINGH HARYANA AGRICULTURAL UNIVERSITY<br/><br/>PROGRAMME OF WORK FOR POSTGRADUATE STUDIES", style_centered)]
        ], colWidths=[2*cm, 16*cm])
        header_table.setStyle(TableStyle([('VALIGN', (0,0), (-1,-1), 'MIDDLE')]))
        elements.append(header_table)
        elements.append(Spacer(1, 0.4*cm))

        # To Section
        elements.append(Paragraph("To", style_normal))
        elements.append(Paragraph("&nbsp;&nbsp;&nbsp;&nbsp;The Dean, Postgraduate Studies", style_normal))
        elements.append(Spacer(1, 0.3*cm))

        # Main Narrative Paragraph - Exact wording
        para_text = f"The Advisory Committee of <b>{info['fullname']}</b> Admission No <b>{info['AdmissionNo']}</b> admitted to {info['degreename']} programme in the college of <b>{info['collegename']}</b> in <b>II</b> semester <b>{info['sessionname']}</b>, majoring in <b>{info['Branchname']}</b> after a conference with his/her submit the following statement and recommendations:"
        elements.append(Paragraph(para_text, style_justify))
        elements.append(Spacer(1, 0.4*cm))

        # Major/Minor Fields - Using &nbsp; to prevent collapse
        box_data = [
            [Paragraph("<b>His/Her Major Field</b>", style_table_cell), Paragraph(info['Branchname'] or "&nbsp;", style_table_cell)],
            [Paragraph("<b>His/Her Minor field</b>", style_table_cell), Paragraph(s_data.get('minor_field', '') or "&nbsp;", style_table_cell)]
        ]
        box_table = Table(box_data, colWidths=[5.5*cm, 13.1*cm])
        box_table.setStyle(TableStyle([
            ('GRID', (0,0), (-1,-1), 1, colors.black),
            ('VALIGN', (0,0), (-1,-1), 'MIDDLE'),
            ('LEFTPADDING', (0,0), (-1,-1), 6),
            ('BOTTOMPADDING', (0,0), (-1,-1), 5),
            ('TOPPADDING', (0,0), (-1,-1), 5),
        ]))
        elements.append(box_table)

        # 1. ACADEMIC QUALIFICATION
        elements.append(Spacer(1, 0.2*cm))
        elements.append(Paragraph("ACADEMIC QUALIFICATION PRIOR TO JOINING THE UNIVERSITY", style_title))
        qual_data = [[Paragraph(h, style_table_header) for h in ["Degree or Diploma", "Year of Passing", "Division", "Aggregate % / GPA", "Institution", "Major Subject"]]]
        for q in s_data['qualifications']:
            qual_data.append([
                Paragraph(q['examname'] or "&nbsp;", style_table_cell),
                Paragraph(str(q['yearofpassing']) or "&nbsp;", style_table_cell_center),
                Paragraph(q['division'] or "&nbsp;", style_table_cell_center),
                Paragraph(str(q['percentage']) or "&nbsp;", style_table_cell_center),
                Paragraph(q['Bord_Univ'] or "&nbsp;", style_table_cell),
                Paragraph(q['Specialization'] or "&nbsp;", style_table_cell)
            ])
        while len(qual_data) < 3: qual_data.append([Paragraph("&nbsp;", style_table_cell)]*6)

        qual_table = Table(qual_data, colWidths=[3.1*cm, 2.5*cm, 2*cm, 3.5*cm, 3.7*cm, 3.8*cm], rowHeights=None)
        qual_table.setStyle(TableStyle([
            ('GRID', (0,0), (-1,-1), 1, colors.black),
            ('VALIGN', (0,0), (-1,-1), 'MIDDLE'),
            ('BOTTOMPADDING', (0,0), (-1,-1), 5),
            ('TOPPADDING', (0,0), (-1,-1), 5),
        ]))
        elements.append(qual_table)

        # 2. Undergraduate Preparation
        elements.append(Spacer(1, 0.2*cm))
        elements.append(Paragraph("Undergraduate Prepration Of Major Field", style_title))
        ug_data = [[Paragraph(h, style_table_header) for h in ["S.No.", "Courses or Subjects Take", "Course Code", "Credit Hours", "Grade"]]]
        for idx, c in enumerate(s_data['ug_prep'], 1):
            ug_data.append([
                Paragraph(str(idx), style_table_cell_center),
                Paragraph(c['coursename'] or "&nbsp;", style_table_cell),
                Paragraph(c['coursecode'] or "&nbsp;", style_table_cell_center),
                Paragraph(f"{c['crtheory']}+{c['crpractical']}", style_table_cell_center),
                Paragraph(str(c['grade']) or "&nbsp;", style_table_cell_center)
            ])
        while len(ug_data) < 5: ug_data.append([Paragraph(str(len(ug_data)), style_table_cell_center), Paragraph("&nbsp;", style_table_cell), Paragraph("&nbsp;", style_table_cell), Paragraph("&nbsp;", style_table_cell), Paragraph("&nbsp;", style_table_cell)])

        ug_table = Table(ug_data, colWidths=[1.2*cm, 8.8*cm, 3.5*cm, 2.8*cm, 2.3*cm], rowHeights=None)
        ug_table.setStyle(TableStyle([
            ('GRID', (0,0), (-1,-1), 1, colors.black),
            ('VALIGN', (0,0), (-1,-1), 'MIDDLE'),
            ('BOTTOMPADDING', (0,0), (-1,-1), 5),
            ('TOPPADDING', (0,0), (-1,-1), 5),
        ]))
        elements.append(ug_table)

        # 3. Previous PG Training
        elements.append(Spacer(1, 0.2*cm))
        elements.append(Paragraph("Previous postgraduate training, if any, for the major and minor fields", style_title))
        prev_pg_data = [[Paragraph(h, style_table_header) for h in ["Classification of Courses", "Course No.", "Title of the Course", "Credit Hours", "Grade"]]]
        pg_cats = [('DE', 'i) Deficienicies to be completed'), ('MA', 'ii) Major Subject'), ('MI', 'iii) Minor Subject'), ('SU', 'iv) Supporting Subject'), ('CP', 'v) Non Credit Compulsory Courses')]
        for code, label in pg_cats:
            prev_pg_data.append([Paragraph(f"<b>{label}</b>", style_table_cell), Paragraph("&nbsp;", style_table_cell), Paragraph("&nbsp;", style_table_cell), Paragraph("&nbsp;", style_table_cell), Paragraph("&nbsp;", style_table_cell)])
            cat_courses = [c for c in s_data['pg_training'] if c['classification'] == code]
            if cat_courses:
                for c in cat_courses:
                    prev_pg_data.append([
                        Paragraph("&nbsp;", style_table_cell), 
                        Paragraph(c['coursecode'] or "&nbsp;", style_table_cell_center), 
                        Paragraph(c['coursename'] or "&nbsp;", style_table_cell), 
                        Paragraph(f"{c['crtheory']}+{c['crpractical']}", style_table_cell_center), 
                        Paragraph(str(c['grade']) or "&nbsp;", style_table_cell_center)
                    ])
            else:
                prev_pg_data.append([Paragraph("1", style_table_cell_center), Paragraph("&nbsp;", style_table_cell), Paragraph("&nbsp;", style_table_cell), Paragraph("&nbsp;", style_table_cell), Paragraph("&nbsp;", style_table_cell)])

        prev_pg_table = Table(prev_pg_data, colWidths=[5.5*cm, 3*cm, 6.5*cm, 2.3*cm, 1.3*cm], rowHeights=None)
        prev_pg_table.setStyle(TableStyle([
            ('GRID', (0,0), (-1,-1), 1, colors.black),
            ('VALIGN', (0,0), (-1,-1), 'MIDDLE'),
            ('BOTTOMPADDING', (0,0), (-1,-1), 5),
            ('TOPPADDING', (0,0), (-1,-1), 5),
        ]))
        elements.append(prev_pg_table)
        
        # New Page for requirements
        elements.append(PageBreak())

        # 4. Courses to be completed
        type_label = "Ph.D." if "Ph.D" in info['degreename'] else "M.Sc."
        elements.append(Paragraph(f"Course to be completed by the student to meet post-graduate ({type_label}) requirment:", style_title))
        curr_pg_data = [[Paragraph(h, style_table_header) for h in ["Classification of course", "Course No.", "Title Of Course", "Credit Hour"]]]
        pg_sections = [('DE', 'i) Deficiencies to be completed'), ('MA', 'ii) Major Subject'), ('MI', 'iii) Minor Subject'), ('RE', 'iv) Research Subject'), ('SE', 'v) Seminar Subject'), ('CP', 'vi) Non Credit Compulsory Courses')]
        
        for code, label in pg_sections:
            curr_pg_data.append([Paragraph(f"<b>{label}</b>", style_table_cell), Paragraph("&nbsp;", style_table_cell), Paragraph("&nbsp;", style_table_cell), Paragraph("&nbsp;", style_table_cell)])
            sect_courses = s_data['grouped_courses'].get(code, [])
            if sect_courses:
                for idx, c in enumerate(sect_courses, 1):
                    curr_pg_data.append([
                        Paragraph(str(idx), style_table_cell_center), 
                        Paragraph(c['coursecode'] or "&nbsp;", style_table_cell_center), 
                        Paragraph(c['coursename'] or "&nbsp;", style_table_cell), 
                        Paragraph(f"{c['crhrth']}+{c['crhrpr']}", style_table_cell_center)
                    ])
                total_cr = sum(c['crhrth'] + c['crhrpr'] for c in sect_courses)
                curr_pg_data.append(["", "", Paragraph("<b>Total Credit Hours</b>", style_table_cell), Paragraph(f"<b>{total_cr}</b>", style_table_header)])
            else:
                curr_pg_data.append([Paragraph("1", style_table_cell_center), Paragraph("&nbsp;", style_table_cell), Paragraph("&nbsp;", style_table_cell), Paragraph("0", style_table_cell_center)])

        curr_pg_table = Table(curr_pg_data, colWidths=[5.5*cm, 3.2*cm, 7.4*cm, 2.5*cm], rowHeights=None)
        curr_pg_table.setStyle(TableStyle([
            ('GRID', (0,0), (-1,-1), 1, colors.black),
            ('VALIGN', (0,0), (-1,-1), 'MIDDLE'),
            ('BOTTOMPADDING', (0,0), (-1,-1), 5),
            ('TOPPADDING', (0,0), (-1,-1), 5),
        ]))
        elements.append(curr_pg_table)
        elements.append(Spacer(1, 0.5*cm))

        # 5. Advisory Committee
        elements.append(Paragraph("ADVISORY COMMITTEE", style_title))
        adv_data = [["", Paragraph("Status", style_table_header), Paragraph("Name", style_table_header), Paragraph("Designation", style_table_header), Paragraph("Department", style_table_header), Paragraph("Sign", style_table_header)]]
        for idx, m in enumerate(s_data['committee']['all'], 1):
            adv_data.append([
                Paragraph(str(idx), style_table_cell_center), 
                Paragraph(m['role_name'] or "&nbsp;", style_table_cell), 
                Paragraph(m['empname'] or "&nbsp;", style_table_cell), 
                Paragraph(m['designation'] or "&nbsp;", style_table_cell), 
                Paragraph(m['department'] or "&nbsp;", style_table_cell), 
                Paragraph("&nbsp;", style_table_cell)
            ])
        while len(adv_data) < 6: adv_data.append([Paragraph(str(len(adv_data)), style_table_cell_center), Paragraph("&nbsp;", style_table_cell), Paragraph("&nbsp;", style_table_cell), Paragraph("&nbsp;", style_table_cell), Paragraph("&nbsp;", style_table_cell), Paragraph("&nbsp;", style_table_cell)])

        adv_table = Table(adv_data, colWidths=[1*cm, 3.5*cm, 4.2*cm, 3.5*cm, 4.4*cm, 2*cm], rowHeights=None)
        adv_table.setStyle(TableStyle([
            ('GRID', (0,0), (-1,-1), 1, colors.black),
            ('VALIGN', (0,0), (-1,-1), 'MIDDLE'),
            ('BOTTOMPADDING', (0,0), (-1,-1), 5),
            ('TOPPADDING', (0,0), (-1,-1), 5),
        ]))
        elements.append(adv_table)
        elements.append(Spacer(1, 0.4*cm))

        # Signatures
        elements.append(Paragraph("Forwarded (6copies) to the Dean,Postgraduate studies for approval", style_normal))
        elements.append(Spacer(1, 1.2*cm))
        sig_data = [
            ["", "", Paragraph("<b>Head Of Department</b>", style_centered)],
            [Paragraph("&nbsp;", style_normal), "", ""],
            [Paragraph("<b>Approved</b>", style_normal), "", ""],
            [Paragraph("&nbsp;", style_normal), "", ""],
            [Paragraph("<b>Dean,Postgraduate studies</b>", style_normal), "", ""]
        ]
        sig_table = Table(sig_data, colWidths=[7.5*cm, 4.5*cm, 6.6*cm])
        sig_table.setStyle(TableStyle([('VALIGN', (0,0), (-1,-1), 'MIDDLE')]))
        elements.append(sig_table)

        if not s_data == students_data[-1]: elements.append(PageBreak())

    doc.build(elements)
    buffer.seek(0)
    return buffer

def clean_json_data(data):
    if isinstance(data, dict):
        return {k: clean_json_data(v) for k, v in data.items()}
    elif isinstance(data, list):
        return [clean_json_data(i) for i in data]
    elif isinstance(data, bytes):
        return None 
    elif hasattr(data, 'strftime'):
        return data.strftime('%d/%m/%Y')
    return data

def to_int(val):
    if val is None: return None
    if isinstance(val, (int, float)): return int(val)
    if isinstance(val, str) and val.strip():
        try:
            return int(val)
        except ValueError:
            return None

def number_to_words(n):
    if n == 0: return "ZERO"
    units = ["", "ONE", "TWO", "THREE", "FOUR", "FIVE", "SIX", "SEVEN", "EIGHT", "NINE"]
    teens = ["TEN", "ELEVEN", "TWELVE", "THIRTEEN", "FOURTEEN", "FIFTEEN", "SIXTEEN", "SEVENTEEN", "EIGHTEEN", "NINETEEN"]
    tens = ["", "", "TWENTY", "THIRTY", "FORTY", "FIFTY", "SIXTY", "SEVENTY", "EIGHTY", "NINETY"]
    def convert_below_1000(num):
        res = ""
        if num >= 100:
            res += units[num // 100] + " HUNDRED "
            num %= 100
        if num >= 20:
            res += tens[num // 10] + " "
            num %= 10
        elif num >= 10:
            res += teens[num - 10] + " "
            return res
        if num > 0:
            res += units[num] + " "
        return res
    result = ""
    if n >= 10000000:
        result += convert_below_1000(n // 10000000) + "CRORE "
        n %= 10000000
    if n >= 100000:
        result += convert_below_1000(n // 100000) + "LAKH "
        n %= 100000
    if n >= 1000:
        result += convert_below_1000(n // 1000) + "THOUSAND "
        n %= 1000
    result += convert_below_1000(n)
    return result.strip() + " ONLY"

def get_pagination_range(current_page, total_pages):
    if total_pages <= 15: return range(1, total_pages + 1)
    res = []
    if current_page <= 10:
        for i in range(1, 11): res.append(i)
        res.extend(['...', total_pages - 1, total_pages])
    elif current_page >= total_pages - 9:
        res.extend([1, 2, '...'])
        for i in range(total_pages - 10, total_pages + 1): res.append(i)
    else:
        res.extend([1, 2, '...'])
        for i in range(current_page - 3, current_page + 4): res.append(i)
        res.extend(['...', total_pages - 1, total_pages])
    return res

def get_pagination(table, page, per_page=10, where="", params=None, order_by=""):
    from app.db import DB
    if params is None:
        params = []
    try:
        page = max(1, min(int(page or 1), 100000))
    except (TypeError, ValueError):
        page = 1
    try:
        per_page = max(1, min(int(per_page or 10), 500))
    except (TypeError, ValueError):
        per_page = 10
    
    # Remove ORDER BY from the count query
    count_query = f"SELECT COUNT(*) FROM {table} {where}"
    total = DB.fetch_scalar(count_query, params) or 0
    
    total_pages = (total + per_page - 1) // per_page if total > 0 else 1
    offset = max(0, (page - 1) * per_page)
    pagination = {'page': page, 'per_page': per_page, 'total': total, 'total_pages': total_pages, 'has_prev': page > 1, 'has_next': page < total_pages}
    
    sql_limit = ""
    if order_by:
        sql_limit = f"{order_by} OFFSET {offset} ROWS FETCH NEXT {per_page} ROWS ONLY"
    else:
        # SQL Server requires ORDER BY for OFFSET/FETCH
        sql_limit = f"ORDER BY (SELECT NULL) OFFSET {offset} ROWS FETCH NEXT {per_page} ROWS ONLY"
        
    return pagination, sql_limit

def get_page_url(page_name):
    from flask import url_for
    # Disambiguate duplicate captions across modules
    try:
        from flask import session
        curr_mod = str(session.get('current_module_id') or '')
        norm_page = ' '.join(str(page_name).strip().split())
        
        if curr_mod == '30': # UMM
            mapping = {
                'Department Master': 'umm.department_master',
                'Designation Master': 'umm.designation_master',
                'Class Master': 'umm.class_master',
                'Section Master': 'umm.section_master',
                'Religion Master': 'umm.religion_master',
                'Category Master': 'establishment.category_master',
                'Database Backup': 'umm.database_backup',
                'Password Policies': 'umm.password_policies',
                'Scheme Master': 'umm.scheme_master',
                'User Location Scheme Map': 'umm.user_location_scheme_map',
                'Financial Year Master': 'umm.financial_year_master',
                'Change Financial Year': 'umm.change_financial_year',
            }
            if norm_page in mapping: return url_for(mapping[norm_page])
            
        elif curr_mod == '72': # Establishment
            mapping = {
                'Department Master': 'establishment.department_master',
                'Designation Master': 'establishment.designation_master',
                'Class Master': 'establishment.class_master',
                'Section Master': 'establishment.section_master',
                'Religion Master': 'establishment.religion_master',
                'Category Master': 'establishment.category_master',
                'Designation Category': 'establishment.designation_category_master',
                'Designation Category Master': 'establishment.designation_category_master'
            }
            if norm_page in mapping: return url_for(mapping[norm_page])

        elif curr_mod == '13': # HRMS / Payroll
            mapping = {
                'Bank Master': 'payroll.bank_master',
                'Grade Master': 'payroll.grade_master',
                'Category Master': 'establishment.category_master',
                'Employee Demographic Details': 'establishment.employee_demographic_details',
                'Employee Previous Job Details': 'establishment.employee_previous_job_details',
                'Employee Nominee Details': 'establishment.employee_nominee_details',
            }
            if norm_page in mapping: return url_for(mapping[norm_page])
            pf_slugs = {
                'PF Rate Percentage': ('pf.master_page', 'rate_percentage'),
                'PF Opening Balance': ('pf.master_page', 'opening_balance'),
                'Employee Final Payment': ('pf.master_page', 'final_payment'),
                'Yearly Manual PF Process': ('pf.details_page', 'yearly_manual'),
                'Yearly PF Process': ('pf.details_page', 'yearly_manual'),
                'Yearly PF Process(On Deputation)': ('pf.details_page', 'monthly_deputation'),
                'GPF/CPF Advance Bill': ('pf.details_page', 'advance_bill'),
                'Monthly PF Report': ('pf.report_page', 'monthly_report'),
                'Yearly PF Report': ('pf.report_page', 'yearly_report'),
                'Yearly PF Process(Retired Employees)': ('pf.report_page', 'yearly_retired'),
            }
            if norm_page in pf_slugs:
                ep, sl = pf_slugs[norm_page]
                return url_for(ep, slug=sl)
            
        elif curr_mod == '55': # Academics
            mapping = {
                'Category Master': 'academics.category_master'
            }
            if norm_page in mapping: return url_for(mapping[norm_page])

        elif curr_mod == '63' or session.get('ui_mode') == 'portal': # Employee Portal
            mapping = {
                'Insurance Transaction': 'hrms.insurance_transaction',
                'Student List': 'hrms.lms_student_list',
                'SAR Reviewed Form': 'hrms.sar_reviewed',
            }
            if norm_page in mapping: return url_for(mapping[norm_page])

        elif curr_mod == '75': # Leave Management
            mapping = {
                'Leave Encashment': 'leave.leave_encashment',
            }
            if norm_page in mapping: return url_for(mapping[norm_page])

        elif curr_mod == '64': # Fee Management
            mapping = {
                'Bank Master': 'fee.bank_master',
                'Student List': 'fee.student_list',
            }
            if norm_page in mapping: return url_for(mapping[norm_page])

        elif curr_mod == '74': # Student Attendance
            mapping = {
                'Attendance Configuration': 'attendance.attendance_config',
                'Time Table': 'attendance.timetable',
            }
            if norm_page in mapping: return url_for(mapping[norm_page])

        elif curr_mod == '84': # PreAdmission
            mapping = {
                'Dash Board': 'preadmission.dashboard',
                'Dashboard': 'preadmission.dashboard',
            }
            if norm_page in mapping: return url_for(mapping[norm_page])

        elif curr_mod == '81': # SAR Module (Admin)
            mapping = {
                'Category Master': 'sar_admin.category_master',
                'Activity Master': 'sar_admin.activity_master',
                'Employee Master': 'sar_admin.employee_master',
                'Grade Master': 'sar_admin.grade_master',
                'SAR Admin Transaction': 'sar_admin.admin_transaction',
                'SAR/ACR Admin Transaction': 'sar_admin.admin_transaction',
            }
            if norm_page in mapping: return url_for(mapping[norm_page])

        elif curr_mod == '82': # Bill Tracking
            bt_masters = {
                'Approval Level Master': 'approval_level',
                'Approval Level & Employee Mapping': 'approval_emp_map',
                'Party Category Master': 'party_category',
                'Party Master': 'party_master',
                'Party Ledger Mapping': 'party_ledger_map',
                'Auditor Master': 'auditor_master',
                'Party Search': 'party_search',
                'Station Master': 'station_master',
                'Change Financial Year': 'change_fin_year',
                'Tax/Other Deduction Master': 'tax_master',
                'Approval Level Hierarchy': 'approval_hierarchy',
                'METACON Approval Hierarchy': 'metacon_hierarchy',
                'DA Rate Master': 'da_rate',
                'Student Stipend Marking': 'stipend_marking',
                'Bill Configuration': 'bill_config',
            }
            if norm_page in bt_masters:
                return url_for('bill_tracking.master_page', slug=bt_masters[norm_page])
            bt_bills = {
                'Temporary Advance Bill': 'temporary_advance',
                'Imprest Advance Bill': 'imprest_advance',
                'Imprest Bill': 'imprest_bill',
                'Contingent Bill': 'contingent_bill',
                'Refund Security Bill': 'refund_security',
                'Medical Bill': 'medical_bill',
                'Travelling Allowance': 'travelling_allowance',
                'Salary Deduction/Tax Bill': 'salary_deduction_tax',
                'HRMS Bill': 'hrms_bill',
                'Transfer Bill': 'transfer_bill',
                'Income Transfer Bill': 'income_transfer',
                'Expenditure Provision': 'expenditure_provision',
                'Budget Expenditure Transfer': 'expenditure_transfer',
                'GST Deduction Bill': 'gst_deduction',
                'TDS/TCS Deduction Bill': 'tds_deduction',
                'Water Deduction Bill': 'water_deduction',
                'Electricity Deduction Bill': 'electricity_deduction',
                'Security Deduction Bill': 'security_deduction',
                'Labour Cess Deduction Bill': 'labour_cess_deduction',
                'Student Stipend/Scholorship Bill': 'student_stipend',
                'Recovery Deduction Bill': 'recovery_deduction',
            }
            if norm_page in bt_bills:
                return url_for('bill_tracking.bill_entry', slug=bt_bills[norm_page])
            bt_approvals = {
                'Approval Bills': 'bills',
                'Approve Internal Auditor': 'internal',
                'Approve RSA/JD Auditor': 'rsa',
                'Approve External Auditor': 'external',
                'Pay Cell Approval': 'paycell',
            }
            if norm_page in bt_approvals:
                return url_for('bill_tracking.approval_page', stage=bt_approvals[norm_page])
            bt_reports = {
                'Budget Register': 'budget_register',
                'Salary Slip / Pay Sheet': 'salary_slip',
                'Bill Cycle Report': 'bill_cycle',
                'Deductions Pay Sheet': 'deductions_pay_sheet',
                'Bill Receipt Register': 'bill_receipt_register',
                'Medical Bill Register (Employee Wise)': 'medical_register',
                'Bill Approval Report': 'bill_approval_report',
            }
            if norm_page in bt_reports:
                return url_for('bill_tracking.report_page', slug=bt_reports[norm_page])
            bt_tours = {
                'RTP': 'rtp',
                'TTP': 'ttp',
                'TTP/RTP Approval Level Master': 'level_master',
                'TTP/RTP Approval Level User Mapping': 'user_map',
                'AD(FAS) Mapping With Subject': 'adfas_map',
                'TTP/RTP Assistant Approval': 'approve_assistant',
                'TTP/RTP HOD Approval': 'approve_hod',
                'TTP/RTP Controlling Officer Approval': 'approve_controlling',
                'TTP/RTP VC Approval': 'approve_vc',
            }
            if norm_page in bt_tours:
                return url_for('bill_tracking.tour_page', slug=bt_tours[norm_page])

        elif curr_mod == '47': # Budget Management
            bms_masters = {
                'Sub-Department Master': 'sub_department',
                'Fund Category Master': 'fund_category',
                'Fund Type Master': 'fund_type',
                'Scheme Group Master': 'scheme_group',
                'Approval Level Master': 'approval_level',
                'Budget Approval Level Employee Mapping': 'approval_emp_map',
                'DA Rate Master': 'da_rate',
                'Approval Process Mapping': 'approval_process_map',
                'Major Head': 'major_head',
                'Minor Head': 'minor_head',
                'Sub Major Head': 'sub_major_head',
                'Sub Minor Head': 'sub_minor_head',
                'Govt. Head Code': 'govt_head_code',
                'Scheme Master': 'scheme_master',
                'Source Of Income Master': 'source_of_income',
                'SOE Group Master': 'soe_group',
                'SOE Master': 'soe_master',
                'Department & Scheme Mapping (Income)': 'dept_scheme_map_inc',
                'Department & SOE Mapping (Expenditure)': 'dept_soe_map_exp',
            }
            if norm_page in bms_masters:
                return url_for('budget.master_page', slug=bms_masters[norm_page])
            bms_txns = {
                'Create Actual Income Budget Allocation': 'actual_income',
                'Create Estimated Income Budget Allocation': 'est_income',
                'Estimated Income Budget Allocation Approval @ Department': 'est_income_app_dept',
                'Estimated Income Budget Allocation Sanction @Department': 'est_income_sanc_dept',
                'Revise Estimated Income Budget Allocation': 'rev_income',
                'Revise Income Budget Allocation Approval @Department': 'rev_income_app_dept',
                'Revise Income Budget Allocation Sanction @Department': 'rev_income_sanc_dept',
                'Create Actual Budget Allocation': 'actual_exp',
                'Create Estimated Budget Allocation': 'est_exp',
                'Estimated Budget Allocation Approval @Department': 'est_exp_app_dept',
                'Estimated Budget Allocation Approval @Controlling Officer': 'est_exp_app_co',
                'Estimated Budget Allocation Approval @AAO': 'est_exp_app_aao',
                'Estimated Budget Allocation Approval @ Comptroller Cons.': 'est_exp_app_compt',
                'Estimated Budget Allocation Approval @Consolidated': 'est_exp_app_cons',
                'Estimated Budget Allocation Sanction @Department': 'est_exp_sanc_dept',
                'Revise Estimated Budget Allocation': 'rev_exp',
                'Revise Budget Allocation Approval @Department': 'rev_exp_app_dept',
                'Revised Budget Allocation Approval @Controlling': 'rev_exp_app_co',
                'Revised Budget Allocation Approval @AAO': 'rev_exp_app_aao',
                'Revised Budget Allocation Approval @ Comptroller Cons.': 'rev_exp_app_compt',
                'Revised Budget Allocation Approval @Consolidated': 'rev_exp_app_cons',
                'Revise Budget Allocation Sanction @Department': 'rev_exp_sanc_dept',
                'Update Budget Sanction Amount': 'update_sanction',
            }
            if norm_page == 'Budget Tracking Report':
                return url_for('budget.budget_tracking_report')
            if norm_page in bms_txns:
                return url_for('budget.transaction_page', slug=bms_txns[norm_page])
            bms_reapp = {
                'Budget Reappropriation': 'reappropriation',
                'Budget Sub-Department Allocation': 'sub_dept_allocation',
                'Budget Reallocation': 'reallocation',
            }
            if norm_page in bms_reapp:
                return url_for('budget.reappropriation_page', slug=bms_reapp[norm_page])
            bms_reports = {
                'SOE Report': 'soe_report',
                'BM2 Report': 'bm2_report',
                'AUC Report': 'auc_report',
                'BM3 Report': 'bm3_report',
                'DDO Level Report': 'ddo_level_report',
                'BM 10 Report': 'bm10_report',
                'Consolidated Report': 'consolidated_report',
                'DDO Wise SOE Wise Report': 'ddo_soe_report',
                'Scheme Wise Budget Report': 'scheme_wise_report',
                'Budget Control Register': 'budget_control_register',
                'SNE Reports': 'sne_reports',
                'BM10 Consolidated': 'bm10_consolidated',
                'SNE Report Consolidated': 'sne_consolidated',
                'Consolidated_Scheme_AllControllingReport': 'consolidated_all_controlling',
            }
            if norm_page in bms_reports:
                return url_for('budget.report_page', slug=bms_reports[norm_page])

        elif curr_mod == '14': # Financial Accounts
            fa_masters = {
                'Group Master': 'group_master',
                'Parent Ledger Category Master': 'parent_ledger_cat',
                'Ledger Category Master': 'ledger_cat',
                'Government ledger Code Master': 'gov_ledger_code',
                'Ledger Code Master': 'ledger_code',
                'Ledger Master': 'ledger_master',
                'Manage Opening Balance': 'opening_balance',
                'Narration Master': 'narration_master',
                'Change Financial Year': 'change_fin_year',
                'Open Ledger': 'open_ledger',
                'Schedule Master': 'schedule_master',
                'Fee Type Master': 'fee_type_master',
                'Receipt Configuration': 'receipt_config',
                'Bill Posting Configuration': 'bill_posting_config',
                'Voucher Approval Configuration': 'voucher_approval_config',
                'Level Name Mapping Configuration': 'level_name_config',
                'SOE & Ledger Mapping': 'soe_ledger_map',
                'Party Ledger Mapping': 'party_ledger_map',
                'Salary/Salary Arrear Configuration': 'salary_arrear_config',
                'Manage GUC': 'manage_guc',
            }
            if norm_page in fa_masters:
                return url_for('accounts.master_page', slug=fa_masters[norm_page])
            fa_vouchers = {
                'Payment Voucher': 'payment',
                'Receipt Voucher': 'receipt',
                'Contra Voucher': 'contra',
                'Journal Voucher': 'journal',
                'Voucher Approval': 'approval',
                'Voucher UnApproval': 'unapproval',
                'Voucher Cancellation': 'cancellation',
                'Fixed Asset Entry': 'fixed_asset',
            }
            if norm_page in fa_vouchers:
                return url_for('accounts.voucher_page', slug=fa_vouchers[norm_page])
            fa_ops = {
                'Bank Reconciliation Entry': 'bank_reconcile_entry',
                'Bank Reconciliation Report': 'bank_reconcile_report',
                'Cheque Printing Process': 'cheque_printing',
                'RTGS Transfer': 'rtgs_transfer',
                'Approve Income Transfer Entry': 'approve_income_transfer',
                'Bill Posting': 'bill_posting',
                'Bill Reversal Process': 'bill_reversal',
                'Bill Un-Posting Process': 'bill_unposting',
                'Manage Voucher Marking & Cheque Entry': 'voucher_marking',
                'Salary/Salary Arrear Posting': 'salary_posting',
                'Receipt Challan': 'receipt_challan',
                'Approve Receipt Challan': 'approve_receipt_challan',
                'Receipt Challan Posting': 'post_receipt_challan',
                'Receipt Challan Posting Verification': 'verify_receipt_challan',
            }
            if norm_page in fa_ops:
                return url_for('accounts.ops_page', slug=fa_ops[norm_page])
            fa_reports = {
                'Bank Book': 'bank_book',
                'Cash Book': 'cash_book',
                'Ledger Book Scheme Dependent': 'ledger_book_scheme',
                'Ledger Book': 'ledger_book',
                'Trial Balance': 'trial_balance',
                'Schedule': 'schedule_summary',
                'Balance Sheet': 'balance_sheet',
                'Classified Abstract Of Expenditure Report': 'classified_abstract',
                'Month Wise Expense Report': 'month_wise_expense',
                'Deductions Details': 'deductions_details',
                'Cash (Receipt & Payment) Expense Report': 'cash_rp_expense',
                'Cash (Receipt and Payment) Income Report': 'cash_rp_income',
                'Income & Expenditure Report': 'income_expenditure',
                'Month Wise Ledger Report': 'month_wise_ledger',
                'Month Wise Income Report': 'month_wise_income',
                'Date Wise Income Report': 'date_wise_income',
                'Department Monthly Income Report': 'dept_monthly_income',
                'Department Yearly Income Report': 'dept_yearly_income',
                'Security Report': 'security_report',
                'MonthWise Income Statement': 'monthwise_income_stmt',
                'Monthly Bank Ledger': 'monthly_bank_ledger',
                'Monthly Undrawn List': 'monthly_undrawn',
                'GUC Report': 'guc_report',
                'GUC Report New': 'guc_report_new',
                'Bank Statement': 'bank_statement',
                'NPS Statement': 'nps_statement',
                'Arrear Bank Statement': 'arrear_bank_statement',
                'Bank Statement Consolidate': 'bank_statement_consolidate',
                'Schedule 1 - Corpus/Capital Fund': 'schedule_1',
                'Schedule 2 - Reserves And Surplus': 'schedule_2',
                'Schedule 3 - Earmarked/Endowment Fund': 'schedule_3',
                'Schedule 4 - Secured Loans And Borrowings': 'schedule_4',
                'Schedule 5 - Unsecured Loans And Borrowings': 'schedule_5',
                'Schedule 6 - Deferred Credit Liabilities': 'schedule_6',
                'Schedule 7 - Current Liabilities And Provisions': 'schedule_7',
                'Schedule 8 - Fixed Assets': 'schedule_8',
                'Schedule 9 - Investments From Earmarked / Endowment Funds': 'schedule_9',
                'Schedule 10 - Investment Others': 'schedule_10',
                'Schedule 11 - Current Assets, Loans, Advances': 'schedule_11',
                'Schedule 12 - Income From Sales / Service': 'schedule_12',
                'Schedule 13 - Grants And Subsidies': 'schedule_13',
                'Schedule 14 - Fees / Subscriptions': 'schedule_14',
                'Schedule 15 - Income From Investments': 'schedule_15',
                'Schedule 16 - Royalty / Publications': 'schedule_16',
                'Schedule 17 - Interest Earned': 'schedule_17',
                'Schedule 18 - Other Income': 'schedule_18',
                'Schedule 20 - Establishment Expenses': 'schedule_20',
                'Schedule 21 - Other Administrative Expenses': 'schedule_21',
                'Schedule 22 - Expenditure on Grants and Subsidies': 'schedule_22',
                'Schedule 23 - Interest': 'schedule_23',
            }
            if norm_page in fa_reports:
                return url_for('accounts.report_page', slug=fa_reports[norm_page])

        elif curr_mod == '76': # Pension Management
            pen_masters = {
                'Pension Bank Master': 'bank_master',
                'Pension Configuration': 'config',
                'Pension Master': 'pension_master',
                'Pension Employee Master': 'employee_master',
                'Pension Formula Master': 'formula_master',
                'Pension Head Assign': 'head_assign',
                'Pension Head Master': 'head_master',
                'Pension Employee Document Details': 'emp_document',
                'Change Financial Year': 'change_fin_year',
                'Pension Arrear Configuration': 'arrear_config',
                'Previous Qualifying Service Detail': 'prev_qual_service',
                'Family Pension Master': 'family_pension',
                'Gratuity DA Rate Master': 'da_rate',
            }
            if norm_page in pen_masters:
                return url_for('pension.master_page', slug=pen_masters[norm_page])
            pen_txns = {
                'Pension Process': 'pension_process',
                'Pension Salary Detail': 'salary_detail',
                'Pension Allowance Process': 'allowance_process',
                'Pension Arrear Process': 'arrear_process',
                'Pension Arrear Adjustment': 'arrear_adjustment',
                'Create Pension Bill': 'create_bill',
                'Pension Revision': 'revision',
                'Pension Arrer Bill Creation': 'arrear_bill',
                'Pension Calculation': 'calculation',
                'Pension Request Pending': 'request_pending',
                'Income Tax Manual Process': 'it_manual',
            }
            if norm_page in pen_txns:
                return url_for('pension.txn_page', slug=pen_txns[norm_page])
            pen_reports = {
                'Pension Reports': 'pension_reports',
                'Pension Bank List': 'pension_bank_list',
                'Pension Yearly Reports': 'pension_yearly',
                'Pension Calculation Statement': 'calculation_stmt',
                'Pension Arrear Report': 'arrear_report',
                'Pension Summary Report': 'pension_summary',
                'Download Reports': 'download_forms',
                'Pension Gratuity sanction Approval Cycle': 'gratuity_approval_cycle',
            }
            if norm_page in pen_reports:
                return url_for('pension.report_page', slug=pen_reports[norm_page])

        elif curr_mod == '87': # PF / Provident Fund
            pf_masters = {
                'PF Rate Percentage': 'rate_percentage',
                'PF Opening Balance': 'opening_balance',
                'Employee Final Payment': 'final_payment',
                'Loan Purpose Master': 'loan_purpose',
                'Loan Purpose Details': 'loan_purpose_details',
                'Employee Nominee Details': 'nominee_details',
            }
            if norm_page in pf_masters:
                return url_for('pf.master_page', slug=pf_masters[norm_page])
            pf_details = {
                'GPF/CPF Voucher Receiving': 'voucher_receiving',
                'Monthly PF Process': 'monthly_process',
                'Yearly Manual PF Process': 'yearly_manual',
                'PF Active/Deactive': 'active_deactive',
                'PF Account Transfer': 'account_transfer',
                'Monthly PF Process(On Deputation)': 'monthly_deputation',
                'Employee Final Bill Payment': 'final_bill_payment',
                'GPF/CPF Advance Bill': 'advance_bill',
            }
            if norm_page in pf_details:
                return url_for('pf.details_page', slug=pf_details[norm_page])
            pf_reports = {
                'Monthly PF Report': 'monthly_report',
                'Yearly PF Report': 'yearly_report',
                'Loan Advance/Final Payment Report': 'loan_final_report',
                'Yearly PF Process(Retired Employees)': 'yearly_retired',
            }
            if norm_page in pf_reports:
                return url_for('pf.report_page', slug=pf_reports[norm_page])

        elif curr_mod == '86': # Pre-Examination
            pe_sitting = {
                'Roll Number Generation': 'roll_generation',
                'Examination Slot Creation': 'slot_creation',
                'Examination Slot Configuration': 'slot_config',
                'Examination Schedule Creation': 'schedule_creation',
                'Examination Centre Master': 'center_master',
                'Examination Centre Configuration': 'center_config',
                'Sitting plan Configuration': 'sitting_config',
                'Sitting Allocation': 'sitting_allocation',
                'Assign Invigilator in Hall': 'assign_invigilator',
                'Invigilator DutiesCount': 'invigilator_duties',
            }
            if norm_page in pe_sitting:
                return url_for('pre_exam.sitting_page', slug=pe_sitting[norm_page])
            pe_reports = {
                'Admit Card Generation': 'admit_card',
                'Center-Hall- Attendance Sheet': 'attendance_sheet',
                'Center - Hall Seat Allocation Report': 'hall_seat_allocation',
                'Exam Schedule Report': 'exam_schedule_report',
                'Exam Center Invigilator Report': 'invigilator_report',
                'Center Seat Allocation Report': 'center_seat_allocation',
                'Roll Number Report': 'roll_number_report',
                'Exam Stationary Report': 'stationary_report',
            }
            if norm_page in pe_reports:
                return url_for('pre_exam.report_page', slug=pe_reports[norm_page])

        elif curr_mod == '59': # Research Management
            rsm_masters = {
                'Research Center Master': 'research_center',
                'Financer Category Master': 'financer_category',
                'Financer Master': 'financer_master',
                'Publication Master': 'publication_master',
                'Research Category Master': 'research_category',
                'Research Sector Master': 'research_sector',
                'Research Agency Master': 'research_agency',
                'Role Master': 'role_master',
                'Member Master': 'member_master',
                'Committee Master': 'committee_master',
            }
            if norm_page in rsm_masters:
                return url_for('research.master_page', slug=rsm_masters[norm_page])
            rsm_subs = {
                'Research Project Proposal Details': 'proposal_details',
                'Meeting Detail': 'meeting_detail',
                'Submission to DR': 'submission_to_dr',
                'Research Approval': 'research_approval',
                'Technical Program Meeting': 'tp_meeting',
                'Submission of HOD Report': 'hod_report',
                'Technical Program Work': 'tp_work',
                'Technical/Research Programme Wise PG Students List': 'pg_students_list',
                'Department wise Scheme Detail': 'dept_scheme_detail',
                'Intimation To Committee Members': 'intimation_members',
                'Objective Experiment-wise Result Achieved': 'obj_exp_result',
                'Research Scheme Budget Detail': 'scheme_budget_detail',
            }
            if norm_page in rsm_subs:
                return url_for('research.submission_page', slug=rsm_subs[norm_page])
            rsm_prog = {
                'Research component or SOE head': 'soe_head',
                'Half yearly Research Progress Detail': 'half_yearly',
                'Yearly Research Progress Detail': 'yearly',
                'Final Research Submission Detail': 'final_submission',
                'Utilization Certificate Detail': 'utilization_cert',
            }
            if norm_page in rsm_prog:
                return url_for('research.progress_page', slug=rsm_prog[norm_page])
            rsm_ipr = {
                'Publication Management': 'publication_mgmt',
                'Patent Management': 'patent_mgmt',
                'Technology Management': 'tech_mgmt',
                'Technology Issuance Management': 'tech_issuance',
            }
            if norm_page in rsm_ipr:
                return url_for('research.ipr_page', slug=rsm_ipr[norm_page])
            rsm_reports = {
                'Monthly Progress Research Report': 'mpr_report',
                'TP Performa Report': 'tp_performa',
                'Annual Performa Report': 'annual_performa',
                'District wise Target Achievements': 'district_target',
                'Annual Progress Report': 'annual_progress',
                'Project Completion Report': 'project_completion',
                'Cost Detail Report': 'cost_detail_report',
                'Publication Report': 'publication_report',
                'Scheme-wise Staff Details': 'scheme_staff_details',
                'Research Observation & Action Report': 'observation_action_report',
                'Technical Program Details': 'tp_details',
                'Technical Program Details HOD-wise': 'tp_details_hod',
                'Technical Program Details User-wise': 'tp_details_user',
                'HOD Report Download': 'hod_report_download',
            }
            if norm_page in rsm_reports:
                return url_for('research.report_page', slug=rsm_reports[norm_page])

        elif curr_mod == '73': # Tax Management
            tax_masters = {
                'Tax Deductor Master': 'tax_deductor',
                'Tax Configuration': 'tax_config',
                'Tax Deduction Slab': 'tax_slab',
                'Professional Tax Slab': 'prof_tax_slab',
                'Sections Master': 'sections_master',
                'Sub-Sections Master': 'subsections_master',
            }
            if norm_page in tax_masters:
                return url_for('tax.master_page', slug=tax_masters[norm_page])
            tax_txns = {
                'Employee ChapVI Doc Status': 'chap_vi_doc',
                'Employee Monthly Rent Details': 'monthly_rent',
                'Employee Other Income Loss': 'other_income_loss',
                'Employee Pre. Tax Details': 'pre_tax_details',
                'Income Tax Process': 'it_process',
                'Manual/Adjustment Income Tax': 'manual_it',
                'Income Tax Computation': 'it_computation',
                'Monthly Tax Challan': 'monthly_challan',
            }
            if norm_page in tax_txns:
                return url_for('tax.txn_page', slug=tax_txns[norm_page])
            if norm_page == 'Form 16 Generation':
                return url_for('tax.form16_report')

        elif curr_mod == '85': # RTI Module
            rti_masters = {
                'Information Mode': 'info_mode',
                'RTI Configuration': 'rti_config',
                'Subject Master': 'subject_master',
                'Application Type': 'application_type',
                'Applicant Identity': 'applicant_identity',
                'SPIO Master': 'spio_master',
                'Self Reply Master': 'self_reply_master',
            }
            if norm_page in rti_masters:
                return url_for('rti.master_page', slug=rti_masters[norm_page])
            rti_txns = {
                'RTI Application': 'rti_application',
                'RTI Appeals': 'rti_appeals',
                'RTI Received for Reply': 'received_for_reply',
                'Legal Cell': 'legal_cell',
                'RTI Reply Page ASPIO': 'asgio_reply',
                'RTI Self Reply Application': 'self_reply_app',
            }
            if norm_page in rti_txns:
                return url_for('rti.txn_page', slug=rti_txns[norm_page])
            rti_reports = {
                'RTI Applicant Report': 'applicant_report',
                'RTI Status Report': 'status_report',
                'RTI Application Received': 'app_received',
                'RTI Response': 'response_report',
                'RTI Monitoring Report': 'monitoring_report',
                'RTI Quarterly Report': 'quarterly_report',
                'RTI Annual Report': 'annual_report',
                'RTI Detail Report': 'detail_report',
                'RTI ASPIO Detail Report': 'asgio_detail_report',
            }
            if norm_page in rti_reports:
                return url_for('rti.report_page', slug=rti_reports[norm_page])

        elif curr_mod == '88': # Agriculture Farm Management
            afm_masters = {
                'Seed Catagory Master': 'seed_category',
                'Crop Master': 'crop_master',
                'Customer Type Master': 'customer_type',
                'Seed Master': 'seed_master',
                'Seeds Rate Fixing Details': 'rate_fixing',
                'Farm Expense Head Master': 'expense_head',
                'Class Type Master': 'class_type',
                'Farm Details': 'farm_details',
            }
            if norm_page in afm_masters:
                return url_for('farm.master_page', slug=afm_masters[norm_page])
            afm_fuel = {'Inward Fuel': 'inward_fuel', 'Fuel Issue': 'fuel_issue'}
            if norm_page in afm_fuel:
                return url_for('farm.fuel_page', slug=afm_fuel[norm_page])
            afm_txns = {
                'Inward Seed': 'inward_seed',
                'Seed Issue Detail': 'seed_issue',
                'Seed Issue Stock Entry': 'seed_issue_stock',
                'Seed Result': 'seed_result',
                'Farm Expense Detail': 'farm_expense',
                'Crop Convertion Detail': 'crop_conversion',
                'Seed Issue For Packing': 'seed_packing',
                'Seed Sowing Details': 'seed_sowing',
                'Seed Harvesting Details': 'seed_harvesting',
            }
            if norm_page in afm_txns:
                return url_for('farm.txn_page', slug=afm_txns[norm_page])
            afm_reports = {
                'Seed Details Report': 'seed_report',
                'Farm Expense Detail Report': 'expense_report',
                'Fuel Details Report': 'fuel_report',
                'Crop Summary': 'crop_summary',
                'Crop Yield Assessment Report': 'crop_yield',
            }
            if norm_page in afm_reports:
                return url_for('farm.report_page', slug=afm_reports[norm_page])

        elif curr_mod == '13': # HRMS / Payroll
            mapping = {
                'Bank Master': 'payroll.bank_master',
                'Grade Master': 'payroll.grade_master',
                'Employee Master': 'payroll.employee_master',
                'Employee Master Scheme Wise': 'payroll.employee_master_schemewise',
                'Create Financial Year': 'payroll.create_financial_year',
                'Change Financial Year': 'payroll.change_financial_year',
                'Financial Year Master': 'payroll.create_financial_year',
            }
            if norm_page in mapping: return url_for(mapping[norm_page])
    except Exception:
        pass
    endpoint = PAGE_URL_MAPPING.get(page_name)
    if not endpoint and page_name:
        norm = " ".join(str(page_name).strip().split())
        # Try normalized match (handles minor spacing differences between DB captions and config captions)
        for k, v in PAGE_URL_MAPPING.items():
            if " ".join(str(k).strip().split()) == norm:
                endpoint = v
                break
    if not endpoint or endpoint == '#':
        from app.blueprints.academics import ACADEMIC_MENU_CONFIG
        from app.blueprints.examination import EXAMINATION_MENU_CONFIG
        found = False
        for main in ACADEMIC_MENU_CONFIG.values():
            for sub in main.values():
                for ss, tabs in sub.items():
                    if page_name in tabs or page_name == ss: found = True; break
        if found: return url_for('academics.generic_page_handler', page_name=page_name)
        # fallback to DB pagepath when mapping missing (helps when DB stores non-mapped pages)
        try:
            from app.db import DB
            row = DB.fetch_one(
                'SELECT TOP 1 pagepath FROM UM_WebPage_Mst WHERE REPLACE(LTRIM(RTRIM(menucaption)), '  ' , ' ' ) = ?',
                [norm]
            )
            if row:
                pp = (row.get('pagepath') or '').strip()
                if pp.startswith('/'):
                    return pp
        except Exception:
            pass

        for main in EXAMINATION_MENU_CONFIG.values():
            for sub in main.values():
                for folder, pages in sub.items():
                    if page_name in pages or page_name == folder: found = True; break
        if found: return url_for('examination.generic_page_handler', page_name=page_name)
        return '#'
    try: return url_for(endpoint)
    except: return '#'

PAGE_URL_MAPPING = {
    'Marks Process for UG and MBA': 'examination.marks_process_ug_mba',
    'Marks Process for PG': 'examination.marks_process_pg_phd',
    'DeanPGS Marks Approval': 'examination.deanpgs_marks_approval',
    'DeanPGS Approval': 'examination.deanpgs_approval_form',
    'Registrar Approval': 'examination.registrar_approval',
    'COE Marks Approval': 'examination.coe_marks_approval',
    'COE Approval': 'examination.coe_approval_form',
    'District Master': 'umm.district_master',
    'Location Master': 'umm.location_master',
    'Class Master': 'umm.class_master',
    'Religion Master': 'umm.religion_master',
    'Designation Specialization Master': 'umm.designation_specialization_master',
    'DDO Master': 'umm.ddo_master',
    'Section Master': 'umm.section_master',
    'Department Master': 'umm.department_master',
    'Grade Master': 'umm.grade_master',
    'Designation Master': 'umm.designation_master',
    'DDO Location Mapping': 'umm.ddo_location_mapping',
    'Controlling Office Master': 'umm.controlling_office_master',
    'Office Type Master': 'umm.office_type_master',
    'Country State District City Master': 'umm.country_state_dist_city_master',
    'User Master': 'umm.user_master',
    'Page Type Master': 'umm.page_type_master',
    'Role Master': 'umm.role_master',
    'Role Level Master': 'umm.role_level_master',
    'Module Master': 'umm.module_master',
    'Reset Password': 'umm.reset_password',
    'Manage Page Rights': 'umm.manage_page_rights',
    'Web Page Master': 'umm.web_page_master',
    # Examination & Results
    'Exam Master': 'examination.exam_master',
    'Degree Exam Master': 'examination.degree_exam_master',
    'Exam Config Master': 'examination.exam_config_master',
    'Degree Exam Wise Weightage': 'examination.degree_exam_wise_weightage',
    'External Examiner Detail': 'examination.external_examiner_detail',
    'External Examiner Communication': 'examination.external_examiner_communication',
    'Update Weightage Post Marks Entry': 'examination.update_weightage_post_marks_entry',
    'Student Marks Entry(@COE)': 'examination.student_marks_entry_coe',
    'Student Marks Entry(UG and MBA)': 'examination.student_marks_entry_ug',
    'Student Marks Entry(ExternalUser)': 'examination.student_marks_entry_external_user',
    'Teacher Assigned Courses for Student Marks Entry(PG/PHD)': 'examination.teacher_assigned_courses_pgphd',
    'Student Marks Entry(PG/PHD) By Teacher': 'examination.student_marks_entry_pg_phd',
    'Student Marks Entry(Re-Evaluation)': 'examination.student_marks_entry_re_evaluation',
    'Student Marks Entry(Revised)': 'examination.student_marks_entry_revised',
    'Student Marks Entry(Igrade)': 'examination.student_marks_entry_igrade',
    'Student Marks Entry(Revised PG/PHD)': 'examination.student_marks_entry_revised_pg_phd',
    'Student Marks Entry PG/PhD Summer': 'examination.student_marks_entry_pg_phd_summer',
    'Student Grading (NCC/NSS)': 'examination.student_marks_entry_ncc_nss',
    'HOD Marks Approval': 'examination.hod_marks_approval',
    'Student Marks Entry (Supplementary)': 'examination.student_marks_entry_supplementary',
    # Establishment - Personal Details
    'Employee Demographic Details': 'establishment.employee_demographic_details',
    'Employee Document Details': 'establishment.employee_document_details',
    'Education Qualification Details': 'establishment.employee_qualification_details',
    'Employee Permission of Qualification Details': 'establishment.employee_permission_details',
    'Employee Family Details': 'establishment.employee_family_details',
    'Employee Nominee Details': 'establishment.employee_nominee_details',
    'Employee Books Details': 'establishment.employee_book_details',
    'LTC Detail': 'establishment.employee_ltc_details',
    'Earned Leave Details': 'establishment.employee_earned_leave_details',
    # Establishment - Job Details
    'Employee Previous Job Details': 'establishment.employee_previous_job_details',
    'Employee Foreign Visit Details': 'establishment.employee_foreign_visit_details',
    'Employee Training Details': 'establishment.employee_training_details',
    'Employee Departmental Exam Details': 'establishment.employee_departmental_exam_details',
    'Employee Service Verification Details': 'establishment.employee_service_verification_details',
    'Disciplinary Action/Reward Details': 'establishment.employee_disciplinary_details',
    'Employee Loan Details': 'establishment.employee_loan_details',
    'Employee Book Grant Amount Details': 'establishment.employee_book_grant_details',
    'Employee Bonus Amount Details': 'establishment.employee_bonus_details',
    # Establishment - Increment/Promotion
    'SAR/ACR Admin Transaction': 'establishment.sar_admin_transaction',
    'Employee First Appointment Details': 'establishment.employee_first_appointment_details',
    'Emp Increment Payrevision': 'establishment.employee_increment_payrevision',
    'Employee Promotion/Financial Up-gradation': 'establishment.employee_promotion_details',
    'Service Book Payroll Sync': 'establishment.service_book_sync',
    'Employee No-Dues Detail': 'establishment.employee_no_dues_details',
    'Appointing Authority': 'establishment.appointing_authority',
    'Controlling DDO Department Reliving': 'establishment.controlling_ddo_department_reliving',
    'Controlling DDO Department Joining': 'establishment.controlling_ddo_department_joining',
    'Non Teaching Employee Promotion Verification': 'establishment.non_teaching_promotion_verification',
    'Non Teaching Employee Promotion Approval': 'establishment.non_teaching_promotion_approval',
    'Non Teaching VC Promotion Approval': 'establishment.non_teaching_vc_promotion_approval',
    # Establishment - Extended Live Parity Masters, Transactions & Reports
    'Check List Master': 'establishment.checklist_master',
    'Create Committee Member': 'establishment.committee_member',
    'Recruitment Employee Import': 'establishment.recruitment_employee_import',
    'SAR Category Master': 'establishment.sar_category_master',
    'SAR Activity Master': 'establishment.sar_activity_master',
    'SAR Grade Master': 'establishment.sar_grade_master',
    'SAR Employee Master': 'establishment.sar_employee_master',
    'Check List Details': 'establishment.checklist_details',
    'Employee Service Book Report': 'establishment.report_service_book',
    'Establishment OfficeWise Report': 'establishment.report_office_wise',
    'Organisation Data': 'establishment.report_organisation_data',
    'Generate Seniority List': 'establishment.report_seniority_list',
    'User Login Management': 'umm.login_image_management',
    'Module Rights Detail': 'umm.module_rights',
    'Fetch Password': 'umm.fetch_password',
    'Multiple Users Page Rights': 'umm.multiple_user_page_rights',
    'PageType-Role Link': 'umm.page_type_role_link',
    'Role Page Rights': 'umm.role_page_rights',
    'User Wise Log': 'umm.user_wise_log',
    'Send Message': 'umm.send_message',
    'Database Backup': 'umm.database_backup',
    'Password Policies': 'umm.password_policies',
    'Scheme Master': 'umm.scheme_master',
    'User Location Scheme Map': 'umm.user_location_scheme_map',
    'Financial Year Master': 'umm.financial_year_master',
    'Change Financial Year': 'umm.change_financial_year',
    'Department Master (UMM)': 'umm.department_master',
    'Leave Request': 'leave.leave_request',
    'Leave Approval': 'leave.approvals',
    'Leave Transaction': 'leave.leave_transaction',
    'Leave Cancel Request': 'leave.leave_cancel',
    'Leave Cancel Approval': 'leave.cancel_approvals',
    'Leave Adjustment Request': 'leave.leave_adjustment',
    'Leave Adjustment': 'leave.leave_adjustment',
    'Leave Adjustment Approval': 'leave.adj_approvals',
    'Employee Leave Assignment': 'leave.leave_assignment',
    'Leave Assignment': 'leave.leave_assignment',
    'Leave Transaction Reports': 'leave.leave_report_transactions',
    'Leave Reconcilliation Report': 'leave.leave_report_el_reconciliation',
    'Employee Leave Details': 'leave.employee_leave_details',
    'Leave Encashment': 'leave.leave_encashment',
    'Update Earned Leave Balance': 'leave.leave_update_el',
    'Leave Type Master': 'leave.leave_type_master',
    'Leave Work Flow': 'leave.leave_workflow',
    'Common Holidays Master': 'leave.common_holiday_master',
    'Holiday Location Master': 'leave.holiday_location_master',
    'Location Wise Holidays Master': 'leave.loc_wise_holiday_master',
    'Weekly Off Master': 'leave.weekly_off_master',
    'Leave Extend Request': 'leave.leave_extend_request',
    'Service Joining Date': 'leave.service_joining_date',
    'Service Joining Status': 'leave.service_joining_status',
    'Service Departure Details': 'leave.service_departure_details',
    'Service Departure Status': 'leave.service_departure_status',
    'Service Departure from Admin': 'leave.departure_admin',
    'Cancel Approved Leaves': 'leave.cancel_approved',
    'Service joining from Admin': 'leave.service_joining_admin',
    'Service Joining from Admin': 'leave.service_joining_admin',
    'GPF/CPF/NPS Detail': 'hrms.gpf_details',
    'Loan Apply': 'hrms.loan_apply',
    'Income tax Certificate': 'hrms.income_tax_cert',
    'Income Tax Certificate': 'hrms.income_tax_cert',
    'Manage IT Detail': 'hrms.income_tax_cert',
    'Apply for LTC': 'hrms.ltc_apply',
    'TA Bill': 'hrms.ta_bill_view',
    'House rent Detail Submission': 'hrms.rent_submission',
    'House Rent Detail Submission': 'hrms.rent_submission',
    'Form 16': 'hrms.form16_generation',
    'Form 16 Generation': 'hrms.form16_generation',
    'Tax Declaration': 'hrms.form16',
    'Tax Declaration Form': 'hrms.form16',
    'Form 16 Process': 'hrms.form16_process',
    'Tax deduction Form': 'hrms.tax_deduction_form',
    'Annual Property Return Form': 'hrms.property_return',
    'My Profile': 'hrms.employee_portal',
    'Download Salary Slip': 'hrms.salary_slip',
    'Salary Slip': 'hrms.salary_slip',
    'Salary Slip PDF': 'hrms.salary_slip',
    'Download Document': 'hrms.download_document',
    'Employee Qualification Details': 'hrms.qualification_details',
    'Download Service Book': 'hrms.service_book',
    'Employee Abroad Visit Details': 'hrms.abroad_visit',
    'Leave Request Verification': 'hrms.leave_request_verification',
    'Employee Award Details': 'hrms.award_details',
    'Insurance Transaction': 'hrms.insurance_transaction',
    'Leave & Task Alerts': 'hrms.leave_task_alerts',
    'Employee Task List': 'hrms.task_list',
    'Investment Document Detail': 'hrms.investment_documents',
    'Employee Memo Details': 'hrms.memo_details',
    'Employee Retirement No-Dues Verification': 'hrms.retirement_nodues',
    'Tax Declaration Approval Form': 'hrms.tax_declaration_approval',
    'Promotion Request': 'hrms.promotion_request',
    'Promotion Approval': 'hrms.promotion_approval',
    'IQAC Meeting Proceed': 'hrms.iqac_meeting_proceed',
    'Request For Pension': 'hrms.pension_request',
    'Request For Transfer': 'hrms.transfer_request',
    'Request For Education Allowance': 'hrms.education_allowance',
    'Employee Pending Request': 'hrms.pending_requests',
    'Initiate Case for ACP': 'hrms.initiate_acp',
    'ACP Pending Approval': 'hrms.acp_pending_approval',
    'Annual Property Return Approval Form': 'hrms.property_return_approval',
    # Poll Portal
    'Create New Poll': 'hrms.poll_create',
    'Edit/Update Poll': 'hrms.poll_edit',
    'Poll Result': 'hrms.poll_result',
    'Current Poll': 'hrms.poll_current',
    # Learning Management Portal
    'View Assigned Courses': 'hrms.lms_assigned_courses',
    'Manage Course Plan': 'hrms.lms_course_plan',
    'Employee Time Table': 'hrms.lms_timetable',
    'Manage Course Weekly Contents': 'hrms.lms_weekly_contents',
    'View Course Wise Student List': 'hrms.lms_course_students',
    'Create & Manage Notice': 'hrms.lms_notices',
    'Student List': 'hrms.lms_student_list',
    # SAR Portal
    'SAR Form': 'hrms.sar_form',
    'SAR Reviewed Form': 'hrms.sar_reviewed',
    'SAR Reviewed  Form': 'hrms.sar_reviewed',
    'Confidential Certificate': 'hrms.sar_confidential_certificate',
    'ACR ClassD Performa': 'hrms.sar_acr_classd',
    'ACR Form': 'hrms.sar_acr_form',
    'SAR Report': 'hrms.sar_report',
    'SAR Report Controller': 'hrms.sar_report_controller',
    'Teacher Assessment Performa': 'hrms.sar_teacher_performa',
    'SAR Undo Submit': 'hrms.sar_undo_submit',
    'Approval Performa': 'hrms.sar_approval_performa',
    'Grade A Performa': 'hrms.sar_grade_a_performa',
    'Employee SAR Status': 'hrms.sar_status',
    'Exam Master': 'examination.exam_master',
    'Establishment Master': 'establishment.list_masters',
    'City-Category Master': 'establishment.city_category_master',
    'City Master': 'establishment.city_master',
    'Salutation Master': 'establishment.salutation_master',
    'Religion Master': 'establishment.religion_master',
    'Relation Master': 'establishment.relation_master',
    'Category Master': 'establishment.category_master',
    'Gad-Nongad Master': 'establishment.gad_nongad_master',
    'Class Master': 'establishment.class_master',
    'Discipline Master': 'establishment.discipline_master',
    'Department Master': 'establishment.department_master',
    'Section Master': 'establishment.section_master',
    'Designation Master': 'establishment.designation_master',
    'Employee Master': 'establishment.employee_master',
    'Employee Master Scheme Wise': 'establishment.employee_master_scheme_wise',
    'Employee Master Scheme Wise (Establishment)': 'establishment.employee_master_scheme_wise',
    'Employee Demographic Details': 'establishment.employee_demographic_details',
    'Marital Status Master': 'establishment.marital_status_master',
    'Funds Sponsor Master': 'establishment.fund_sponsor_master',
    'ExamType Master': 'establishment.exam_type_master',
    'Designation Category': 'establishment.designation_category_master',
    'Designation Category Master': 'establishment.designation_category_master',
    'City-Category Master': 'establishment.city_category_master',
    'City Category Master': 'establishment.city_category_master',
    'Common Masters preparation': 'academics.common_master_preparation',
    'Academic Session Master': 'academics.session_master',
    'Faculty Master': 'academics.faculty_master',
    'Degree Year Master': 'academics.degree_year_master',
    'Semester Master [Add Semester]': 'academics.semester_master',
    'Specialization Master [PG/PHD]': 'academics.branch_master',
    'Discipline Master [PG/PHD]': 'academics.branch_master',
    'College Type Master': 'academics.college_type_master',
    'Degree Type Master': 'academics.degree_type_master',
    'Qualifying/Institution Quota': 'academics.rank_master',
    'Employee- Degree Map': 'academics.employee_degree_map',
    'College Master [Create College]': 'academics.college_master',
    'Degree Master [Create Degree]': 'academics.degree_master',
    'Degree Cycle Master': 'academics.degree_cycle_master',
    'Col-Deg-Specialization Master': 'academics.col_deg_spec_master',
    'Degree wise Credit Hours': 'academics.degree_crhr',
    'Class - Batch Master': 'academics.batch_master',
    'Moderation Marks Detail': 'academics.moderation_marks',
    'Degree Wise Credit Hours(Course Plan)': 'academics.degree_crhr_courseplan',
    'Course Type Master': 'academics.course_type_master',
    'Paper/Course Title Master': 'academics.paper_title_master',
    'Course/Subject Master': 'academics.course_master',
    'Activity Master': 'academics.activity_master',
    'Activity Course Master': 'academics.activity_course_master',
    'Package Master': 'academics.package_master',
    'Course Detail Report': 'academics.course_detail_report',
    'Syllabus Creation [Master]': 'academics.syllabus_creation',
    'PGS Course Limit [Master]': 'academics.pgs_course_limit_master',
    'Nationality Master': 'academics.nationality_master',
    'Category Master': 'academics.category_master',
    'Board Master': 'academics.board_master',
    'Entitlement Master': 'academics.entitlement_master',
    'Certificates Master': 'academics.certificate_master',
    'Certificate Batch Master': 'academics.cert_batch_master',
    'Student BioData': 'academics.student_biodata',
    'Student Bio data': 'academics.student_biodata',
    'Student Biodata Updation': 'academics.student_biodata_updation',
    'Student BioData Updation': 'academics.student_biodata_updation',
    'Student Bio data Updation': 'academics.student_biodata_updation',
    'Achievement/ Disciplinary ': 'academics.achievement_disciplinary',
    'Achievement / Disciplinary Approval': 'academics.achievement_disciplinary_approval',
    'Student Activity Management': 'academics.student_activity_management',
    'Student Personal Detail Report': 'academics.student_personal_detail_report',
    'Admission No Configuration': 'academics.admission_no_configuration',
    'Admission No Generation': 'academics.admission_no_generation',
    'Batch Assignment': 'academics.batch_assignment',
    'Degree Complete Detail': 'academics.degree_complete_detail',
    'HOD Approval': 'academics.hod_approval_advisory',
    'Event Master': 'academics_mgmt.event_master',
    'Event Assignment': 'academics_mgmt.event_assignment',
    'Semester Registration': 'academics_mgmt.semester_registration',
    'Academic Counselling Meeting': 'academics_mgmt.academic_counselling_meeting',
    'Previous Question Paper Uploads': 'academics_mgmt.previous_paper_uploads',
    'SMS And Mail': 'academics_mgmt.sms_and_mail',
    'Student Extension': 'academics_mgmt.student_extension',
    'Extension Management': 'academics_mgmt.extension_management',
    'Student Transfer Details': 'academics_mgmt.student_transfer_details',
    'Registration Cancel': 'academics_mgmt.registration_cancel',
    'Student Semester Change': 'academics_mgmt.student_semester_change',
    'Course Approval Status': 'academics_mgmt.course_approval_status',
    'rechecking Approval By Hod(PG)': 'academics_mgmt.rechecking_approval_hod_pg',
    'Rechecking Approval By Advisor[UG]': 'academics_mgmt.rechecking_approval_advisor_ug',
    'Rechecking Approval By Dean[UG]': 'academics_mgmt.rechecking_approval_dean_ug',
    'Revised Result': 'academics_mgmt.revised_result',
    'Course Allocation For UG[Reguler]': 'course_allocation.course_allocation_ug_regular',
    'Advisor Allocation(For UG)': 'academics_mgmt.advisor_allocation_ug',
    'Course Allocation Approval For UG/PG[By Advisor]': 'academics.student_course_approval_advisor',
    'Course Allocation Approval For UG/PG[By Teacher]': 'academics.course_allocation_approval',
    'Course Allocation Approval For UG/PG[By DSW]': 'academics.student_course_approval_dsw',
    'Course Allocation Approval For UG/PG[By Library]': 'academics.student_course_approval_library',
    'Course Allocation Fee Approval For UG/PG': 'academics.student_course_approval_fee',
    'Course Allocation Approval For UG/PG [By Dean]': 'academics.student_course_approval_dean',
    'Course Allocation Approval For PG [By DeanPGS]': 'academics.student_course_approval_deanpgs',
    'Course Allocation Approval For UG/PG [By Registrar]': 'course_allocation.student_course_approval_registrar',
    'Course Allocation(HOD on Request)': 'course_allocation.course_allocation_hod_request',
    'Compartment & Year Back': 'course_allocation.compartment_year_back',
    'Course Allocation Report-Regular': 'course_allocation.course_allocation_report_regular',
    'Activity Allocation': 'course_allocation.activity_allocation',
    'Course Allocation Report-Regular(Consolidate)': 'course_allocation.course_allocation_report_consolidate',
    'Course Allocation Re-Appear': 'course_allocation.course_allocation_reappear',
    'Course Allocation Report-Compart': 'course_allocation.course_allocation_report_compart',
    'Course Offer And Teacher Course Assignment Report(For HOD)': 'course_allocation.teacher_course_assignment_report_hod',
    'Course Allocation Report-Regular(Consolidate-PG)': 'course_allocation.course_allocation_report_consolidate_pg',
    'NSS/NCC Course updation': 'course_allocation.nss_ncc_course_updation',
    # Admission miscellaneous Reports (Mwpid=4735 — 10 tabs)
    'Registration Number Generation': 'academics_reports.report_registration_no_generation',
    'Registration No. Certificate': 'academics_reports.report_registration_no_certificate',
    'Admission No Certificate': 'academics_reports.report_admission_no_certificate',
    'Admission Register': 'academics_reports.report_admission_register',
    'Registration Cancel [Report]': 'academics_reports.report_registration_cancel',
    'Student Registration [Report]': 'academics_reports.report_student_registration',
    'Student Enrolled Summary(For Teacher)': 'academics_reports.report_student_enrolled_teacher',
    'Course Assignment Report(Card Entry)': 'academics_reports.report_course_assignment_card',
    'Student List CourseWise': 'academics_reports.report_student_list_coursewise',
    'Fee Payment Status Report': 'academics_reports.report_fee_payment_status',
    # Academic miscellaneous Reports (Mwpid=4736 — 11 tabs) + Course Content Upload (Mwpid=8474 — 1 page)
    'counsellor or Advisory': 'academics_reports.report_counsellor_advisory',
    'Student Count Report': 'academics_reports.report_student_count',
    'Game Wise Student List(Regular/Back)': 'academics_reports.report_game_wise_students',
    'Teacher Course Allocation(on Hod login)': 'academics_reports.report_teacher_course_hod',
    'Student Count List(CourseCodeWise)': 'academics_reports.report_student_count_coursecode',
    'Student Registration Card': 'academics_reports.report_student_registration_card',
    'Back course (Course wise/Student wise)': 'academics_reports.report_back_course_wise',
    'student Count Categorywise Report': 'academics_reports.report_student_count_categorywise',
    'Student Back Course List': 'academics_reports.report_student_back_course_list',
    'HOD Department Student List': 'academics_reports.report_hod_dept_student_list',
    'Course Master Log Report': 'academics_reports.report_course_master_log',
    'Course content upload report': 'academics_reports.report_course_content_upload',
    'Dean PGS approval (Course plan)': 'academics.dean_pgs_course_plan_approval',
    'Major Advisor': 'academics.major_advisor',
    'College Dean Approval': 'academics.college_dean_approval',
    'Dean PGS approval (advisory committee)': 'academics.dean_pgs_approval',
    'College Degree Wise Seat Detail': 'academics.college_degree_seat_detail',
    'Specialization Assignment': 'academics.specialization_assignment',
    'Limit Assignment': 'academics.limit_assignment',
    'Student Registration': 'academics.student_registration',
    'Student Password': 'academics.student_password',
    'View Student Password': 'academics.view_student_password',
    'Back Course Entry': 'academics.back_course_entry',
    'College Degree Seat Report': 'academics.college_degree_seat_report',
    'Prepare Course Plan': 'academics.prepare_course_plan',
    'Member of Minor and supporting': 'academics.minor_advisor',
    'Course Allocation(For PG)': 'academics.course_allocation_pg',
    'Course Offer (By HOD)': 'academics.course_offer_hod',
    'Teacher Course Assignment': 'academics.teacher_course_assignment',
    'PG Mandates Submission by HOD': 'academics.pg_mandates_submission',
    'Programme of work(PG)': 'academics.programme_of_work_pg',
    'Addition/withdrawal Approval by Teacher': 'academics.add_with_approval_teacher',
    'Addition/withdrawal Approval by Major Advisor': 'academics.add_with_approval_major_advisor',
    'Student Thesis Detail': 'academics.student_thesis_detail',
    'Addition/Withdrawal Approval Status': 'academics.addition_withdrawal_approval_status',
    'Advisory Creation And Approval Status': 'academics.advisory_creation_approval_status',
    'I-Grade Approval by Teacher': 'academics.igrade_approval_teacher',
    'I-Grade Approval By Dean Pgs': 'academics.igrade_approval_dean_pgs',
    'I Grade Approval Status': 'academics.igrade_approval_status',

    # --- PORTAL & EXPANDED MODULE MAPPINGS ---
    'My Profile': 'hrms.employee_portal',
    'Employee Profile': 'hrms.employee_portal',
    'Family Details': 'hrms.employee_portal',
    'Previous Service Details': 'hrms.service_book',
    'Promotion Details': 'hrms.service_book',
    'Transfer Details': 'hrms.transfer_request',
    'Department Exam Details': 'hrms.qualification_details',
    'Punishment Details': 'hrms.memo_details',
    'Award Details': 'hrms.award_details',
    'Direct Recruitment Details': 'hrms.service_book',
    'Training Details': 'hrms.service_book',
    'Foreign Visit Details': 'hrms.abroad_visit',
    'Additional Charge Details': 'hrms.service_book',
    'HCS Training Details': 'hrms.service_book',
    'LTC Details': 'hrms.ltc_apply',
    'LTC Intimation': 'hrms.ltc_apply',
    'Annual Property Return (APR)': 'hrms.property_return',
    'SAR Form': 'hrms.sar_form',
    'Self Appraisal Form': 'hrms.sar_form',
    'View APR Details': 'hrms.property_return',
    'View Leave Ledger': 'leave.leave_transaction',
    'Apply Leave': 'leave.leave_request',
    'Leave Application': 'leave.leave_request',
    'Leave Approval': 'leave.approvals',
    'Leave Adjustment': 'leave.leave_adjustment',
    'Leave Cancellation': 'leave.leave_cancel',
    'Leave Cancel Approval': 'leave.cancel_approvals',
    'Joining Report': 'leave.service_joining_date',
    'Joining Approval': 'leave.service_joining_status',
    'Joining Status': 'leave.service_joining_status',
    'Departure Report': 'leave.service_departure_details',
    'Departure Approval': 'leave.service_departure_status',
    'Departure Status': 'leave.service_departure_status',
    'Service Departure Details': 'leave.service_departure_details',
    'Service Departure Status': 'leave.service_departure_status',
    'Service Departure Admin': 'leave.departure_admin',
    'Service Joining from Admin': 'leave.service_joining_admin',
    'Employee Previous Leave Assign': 'leave.employee_previous_leave_assign',
    'Employee CPL Assignment': 'leave.employee_cpl_assignment',
    'Leave Dashboard': 'leave.leave_dashboard',
    'Salary Slip': 'payroll.salary_slip',
    'Salary Register': 'payroll.salary_register',
    'Auto Salary Process': 'payroll.auto_salary_process',
    'Salary Head Master': 'payroll.salary_head_master',
    'Pay Matrix Master': 'payroll.paymatrix_master',
    'Arrear Process': 'payroll.arrear_process',
    'Deductions Pay Sheet': 'payroll.deductions_pay_sheet',
    'Monthly Salary Status': 'payroll.monthly_salary_status',
    'Financial Year Master': 'payroll.financial_year_master',
    'Create Financial Year': 'payroll.create_financial_year',
    'Change Financial Year': 'payroll.change_financial_year',
    'Association Master': 'payroll.association_master',
    'Nature Master': 'payroll.nature_master',
    'Pensioner Master': 'pension.pension_employee_master',
    'Pension Process': 'pension.pension_process',
    'Pension Summary Report': 'pension.pension_summary_report',
    'Pension Calculation Statement': 'pension.pension_calculation_statement',
    'Pension Bank List': 'pension.pension_bank_list',
    'Pension Head Master': 'pension.pension_head_master',
    'Yearly PF Report': 'pf.yearly_report',
    'Monthly PF Process': 'pf.monthly_pf_process',
    'PF Opening Balance': 'pf.opening_balance',
    'GPF / CPF Advance Bill': 'pf.gpf_cpf_advance_bill',
    'GPF Optional Share': 'pf.gpf_optional_share',
    'Budget Allocation': 'bms.budget_allocation',
    'Budget Approval': 'bms.budget_approval',
    'Budget Reappropriation': 'bms.budget_reappropriation',
    'Budget Reports': 'bms.budget_reports',
    'SOE Master': 'bms.soe_master',
    'Budget Control Register': 'bms.budget_control_register',
    'Bill Register': 'accounts.bill_register',
    'Bill Creation': 'accounts.bill_creation',
    'Bill Approval': 'accounts.bill_approval',
    'Voucher Entry': 'accounts.voucher_entry',
    'Cheque Entry': 'accounts.cheque_entry',
    'Ledger Master': 'accounts.ledger_master',
    'Cash Book': 'accounts.cash_book',
    'BRS Statement': 'accounts.brs_statement',
    'Marks Process for Summer': 'examination.marks_process_summer',
    'Marks Process for Supplementary': 'examination.marks_process_supplementary',
    'Roll No Encryption': 'examination.rollno_encryption',
    'RollNumber Encryption': 'examination.rollno_encryption',
    'Master and Configuration Management': 'examination.exam_master',
    'Marks Entry': 'examination.student_marks_entry_coe',
    'Grace Marks': 'examination.grace_marks',
    'Grace Marks(Supplementary/Summer)': 'examination.grace_marks_supply_summer',
    'Print Result Report': 'examination.print_result_report',
    'Encrypted Roll Number Report': 'examination.encrypted_rollno_report',
    'Rechecking Status': 'examination.rechecking_status',
    'Marks Entry Status for UG and MBA': 'examination.marks_entry_status_ug',
    'Marks Entry Status For PG/PHD': 'examination.marks_entry_status_pg',
    'Marks Entry Status for Supplementary/Summer': 'examination.marks_entry_status_supply',
    'Student Result for UG': 'examination.student_result_ug',
    'Student Result for Supplementary': 'examination.student_result_supply',
    'Student Result for PG and MBA': 'examination.student_result_pg',
    'Student Result for Summer': 'examination.student_result_summer',
    'Consolidate Results': 'examination.consolidate_results',
    'DMC & Notification Report': 'examination.dmc_notification_report',
    'Print Degree Certificates for UG': 'examination.degree_certificates_ug',
    'Print Degree Certificates for PG': 'examination.degree_certificates_pg',
    'Weightage Consolidate Report': 'examination.weightage_consolidate_report',
    'College/Subject Wise Topper List': 'examination.topper_list',
    'Student Certificate Report': 'examination.student_certificate_report',
    'Revised & ReChecking Old_New Marks Report': 'examination.revised_rechecking_report',
    'UMC Report': 'examination.umc_report',
    'Active Poll': 'hrms.poll_current',
    'Poll Result': 'hrms.poll_result',
    'Notice & Circular': 'hrms.lms_notices',
    'Circular Upload': 'hrms.lms_notices',
    # Student Attendance (Module 74 — 21 live pages)
    'Attendance Configuration and Management': 'attendance.attendance_config',
    'Attendance Miscellaneous Reports': 'attendance.report_consolidated',
    'Manage Time Table': 'attendance.timetable',
    'Master & Configurations': 'fee.structure_config',
    'Transactions Management': 'fee.student_list',
    'Miscellaneous Reports': 'fee.report_structure',
    'Online Payment': 'fee.online_transactions',
    'Attendance Configuration': 'attendance.attendance_config',
    'Student Attendance UG and MBA': 'attendance.mark_ug',
    'Student Attendance PG': 'attendance.mark_pg',
    'Back Student Attendance': 'attendance.mark_back',
    'College Wise Suspend Classes': 'attendance.suspend_classes',
    'Attendance List (HOD)': 'attendance.list_hod',
    'Attendance List': 'attendance.list_all',
    'Student Approval': 'attendance.student_approval',
    'Attendance Benefits': 'attendance.attendance_benefits',
    "Student's Attendance": 'attendance.report_consolidated',
    'Attendance Status': 'attendance.report_status',
    'Monthly Attendance Report': 'attendance.report_monthly',
    'Monthly Attendance Report(Back)': 'attendance.report_monthly_back',
    'Monthly Consolidated Attendance Report': 'attendance.report_monthly_consolidated',
    'Monthly Consolidated Attendance Report(Back)': 'attendance.report_monthly_consolidated_back',
    'Attendance Benefit Report': 'attendance.report_benefits',
    'Attendance Report': 'attendance.report_min_percentage',
    'SMS Student Attendance': 'attendance.report_sms',
    'Course-Wise Aggregate Attendance Report': 'attendance.report_coursewise',
    'Time Table': 'attendance.timetable',
    'Time Table Day Wise Report': 'attendance.timetable_report',
    # Fee Management (Module 64 — 18 live pages)
    'Fee Structure Configuration': 'fee.structure_config',
    'Fee Type Master': 'fee.fee_type_master',
    'Fee Head Master': 'fee.fee_head_master',
    'Bank Master (Fee)': 'fee.bank_master',
    'Fee Structure': 'fee.fee_structure',
    'Late Fee Structure': 'fee.late_fee_structure',
    'Exam Fee Configuration': 'fee.exam_fee_config',
    'Fee Exemption Details': 'fee.exemption',
    'Student List (Fee)': 'fee.student_list',
    'Fee Collection': 'fee.fee_collection',
    'Fee Refund': 'fee.fee_refund',
    'Fee Cancel/Refund Approval': 'fee.cancel_refund_approval',
    'Fee Structure Report': 'fee.report_structure',
    'Fee Collections': 'fee.report_collections',
    'Fee Collections Head wise': 'fee.report_collections_headwise',
    'Fee Receipt': 'fee.report_receipt',
    'Student Dues': 'fee.report_dues',
    'Student Online Transactions': 'fee.online_transactions',
    # HRMS / Payroll (Module 13 — all 83 live pages)
    'Year Master': 'payroll.year_master',
    'LTC Block Year Master': 'payroll.ltc_block_year_master',
    'Formula Master': 'payroll.formula_master',
    'Loan Nature Master': 'payroll.loan_nature_master',
    'DA Rate Master': 'payroll.da_rate_master',
    'Head Slab Master': 'payroll.head_slab_master',
    'PayMatrix Master': 'payroll.paymatrix_master',
    'DDO Department Mapping': 'payroll.ddo_dept_mapping',
    'Designation Fund Type Mapping': 'payroll.designation_fund_mapping',
    'Quarter Category Master': 'payroll.quarter_category_master',
    'Quarter Master': 'payroll.quarter_master',
    'Retired Employee Details': 'payroll.retired_employee_details',
    'Employee Head Assign': 'payroll.employee_head_assign',
    'GPF Optional Share': 'payroll.gpf_optional_share',
    'FMA Approval Master': 'payroll.fma_approval_master',
    'Employee Attendance': 'payroll.employee_attendance',
    'Attendance Adjustment': 'payroll.attendance_adjustment',
    'Electricity Unit Details': 'payroll.electricity_unit_details',
    'Loan/Advance Transaction': 'payroll.loan_advance_transaction',
    'Loan/Advance Recovery': 'payroll.loan_advance_recovery',
    'Insurance Transaction': 'payroll.insurance_transaction',
    'Quarter Transaction': 'payroll.quarter_transaction',
    'Salary Nominee Details': 'payroll.salary_nominee_details',
    'Income Tax Process': 'payroll.income_tax_process',
    'Manual/Adjustment Income Tax': 'payroll.manual_income_tax',
    'Auto Salary Process SchemeWise': 'payroll.auto_salary_process_schemewise',
    'Pay Stopped Salary': 'payroll.pay_stopped_salary',
    'Salary Bill Creation': 'payroll.salary_bill_creation',
    'Salary Recovery Remarks': 'payroll.salary_recovery_remarks',
    'Salary Increment Date Wise': 'payroll.salary_increment_datewise',
    'Employee Promotion/Transfer Details': 'payroll.employee_promotion_transfer',
    'Employee Promotion/Transfer Details Scheme Wise': 'payroll.employee_promotion_transfer_schemewise',
    'Arrear Type Master': 'payroll.arrear_type_master',
    'Arrear Adjustment': 'payroll.arrear_adjustment',
    'Arrear Bill Creation': 'payroll.arrear_bill_creation',
    'Old Arrear Process': 'payroll.old_arrear_process',
    'Old Arrear Adjustment': 'payroll.old_arrear_adjustment',
    'LTC process': 'payroll.ltc_process',
    'LTC Bill Creation': 'payroll.ltc_bill_creation',
    'Leave Encashment': 'payroll.leave_encashment',
    'Leave Encashment Bill Creation': 'payroll.leave_encashment_bill',
    'Leave Encashment Arrear': 'payroll.leave_encashment_arrear',
    'Leave Encashment Arrear Bill Creation': 'payroll.leave_encashment_arrear_bill',
    'Gratuity Bill': 'payroll.gratuity_bill',
    'Gratuity Arrear Bill': 'payroll.gratuity_arrear_bill',
    'Loan/Advance Bill Creation': 'payroll.loan_advance_bill',
    'Marriage Loan Bill Creation': 'payroll.marriage_loan_bill',
    'Fixed Medical Allowance (FMA) Bill': 'payroll.fma_bill_step1',
    'Fixed Medical Allowance (FMA) Bill Step1': 'payroll.fma_bill_step1',
    'Fixed Medical Allowance (FMA) Bill Step2': 'payroll.fma_bill_step2',
    'Fixed Medical Allowance (FMA) Bill Arrear': 'payroll.fma_bill_arrear',
    'Employee Remuneration Bill': 'payroll.remuneration_bill',
    'Education Allowance Bill': 'payroll.education_allowance_bill',
    'Salary Slip / Register Reports': 'payroll.salary_register',
    'Deductions Details': 'payroll.deductions_pay_sheet',
    'Bank Statement': 'payroll.report_bank_statement',
    'Month/Year Wise Register': 'payroll.report_month_year_register',
    'Monthly Salary Status Report': 'payroll.monthly_salary_status',
    'Gross Salary Class Wise Report': 'payroll.report_gross_classwise',
    'Arrear Report': 'payroll.report_arrear',
    'Arrear Bank Statement': 'payroll.report_arrear_bank_statement',
    'Monthly Arrear Status Report': 'payroll.report_monthly_arrear_status',
    'Yearly Status Report': 'payroll.report_yearly_status',
    'Post Details': 'payroll.report_post_details',
    'List of Employee': 'payroll.report_list_of_employee',
    'Retired Employee Report': 'payroll.report_retired_employees',
    'Suspended/Stop Salary Employee Details': 'payroll.report_suspended_stopped',
    'Employee Master Records In Excel': 'payroll.report_employee_excel',
    'List of Masters': 'payroll.report_list_of_masters',
    'Quarter List': 'payroll.report_quarter_list',
    'Marriage Loan Interest Rpt': 'payroll.report_marriage_loan_interest',
    'Challan Master': 'payroll.challan_master',
    'Challan Master Report': 'payroll.report_challan_master',
}

def generate_igrade_status_pdf(status_list, filters_info=None):
    buffer = io.BytesIO()
    doc = SimpleDocTemplate(buffer, pagesize=landscape(A4), rightMargin=1*cm, leftMargin=1*cm, topMargin=1*cm, bottomMargin=1*cm)
    styles = getSampleStyleSheet()
    
    style_centered = ParagraphStyle(name='Centered', parent=styles['Normal'], alignment=TA_CENTER, fontName='Helvetica-Bold', fontSize=12)
    style_table_header = ParagraphStyle(name='THeader', parent=styles['Normal'], fontSize=8, fontName='Helvetica-Bold', alignment=TA_CENTER)
    style_table_cell = ParagraphStyle(name='TCell', parent=styles['Normal'], fontSize=7, leading=9)
    style_table_cell_center = ParagraphStyle(name='TCellCenter', parent=styles['Normal'], fontSize=7, leading=9, alignment=TA_CENTER)
    
    elements = []
    logo_path = os.path.join(os.getcwd(), "app", "static", "images", "logo.png")
    
    logo = Image(logo_path, width=1.6*cm, height=1.6*cm) if os.path.exists(logo_path) else ""
    header_table = Table([
        [logo, Paragraph("CHAUDHARY CHARAN SINGH HARYANA AGRICULTURAL UNIVERSITY<br/><br/>I-GRADE APPROVAL STATUS REPORT", style_centered)]
    ], colWidths=[2*cm, 24*cm])
    header_table.setStyle(TableStyle([('VALIGN', (0,0), (-1,-1), 'MIDDLE')]))
    elements.append(header_table)
    elements.append(Spacer(1, 0.5*cm))
    
    if filters_info:
        elements.append(Paragraph(f"Session: {filters_info.get('session', 'N/A')} | Degree: {filters_info.get('degree', 'N/A')}", styles['Normal']))
        elements.append(Spacer(1, 0.3*cm))

    headers = ["S.No", "Adm. No", "Name", "Specialisation", "Semester", "Course", "Applied Date", "Instructor", "Instructor Date", "Dean PGS", "Dean Date"]
    data = [[Paragraph(h, style_table_header) for h in headers]]
    
    for idx, s in enumerate(status_list, 1):
        data.append([
            Paragraph(str(idx), style_table_cell_center),
            Paragraph(s['AdmissionNo'] or '', style_table_cell),
            Paragraph(s['fullname'] or '', style_table_cell),
            Paragraph(s['Branchname'] or '', style_table_cell),
            Paragraph(s['semester_roman'] or '', style_table_cell_center),
            Paragraph(s['CourseName'] or '', style_table_cell),
            Paragraph(s['DateOfApply'].strftime('%d/%m/%Y') if s['DateOfApply'] else '', style_table_cell_center),
            Paragraph(s['TeacherStatus'] or '', style_table_cell_center),
            Paragraph(s['TeacherDate'] or '', style_table_cell_center),
            Paragraph(s['DeanStatus'] or '', style_table_cell_center),
            Paragraph(s['DeanDate'] or '', style_table_cell_center)
        ])
        
    table = Table(data, colWidths=[0.8*cm, 2*cm, 3*cm, 2.5*cm, 1.2*cm, 3.5*cm, 2*cm, 2*cm, 2*cm, 2*cm, 2*cm], repeatRows=1)
    table.setStyle(TableStyle([
        ('GRID', (0,0), (-1,-1), 0.5, colors.black),
        ('VALIGN', (0,0), (-1,-1), 'MIDDLE'),
        ('BACKGROUND', (0,0), (-1,0), colors.lightgrey),
    ]))
    elements.append(table)
    
    doc.build(elements)
    buffer.seek(0)
    return buffer

def generate_batch_assignment_pdf(report_data, filters_info=None):
    buffer = io.BytesIO()
    doc = SimpleDocTemplate(buffer, pagesize=A4, rightMargin=1*cm, leftMargin=1*cm, topMargin=1*cm, bottomMargin=1*cm)
    styles = getSampleStyleSheet()
    
    style_centered = ParagraphStyle(name='Centered', parent=styles['Normal'], alignment=TA_CENTER, fontName='Helvetica-Bold', fontSize=12)
    style_table_header = ParagraphStyle(name='THeader', parent=styles['Normal'], fontSize=9, fontName='Helvetica-Bold', alignment=TA_CENTER)
    style_table_cell = ParagraphStyle(name='TCell', parent=styles['Normal'], fontSize=9, leading=11)
    style_table_cell_center = ParagraphStyle(name='TCellCenter', parent=styles['Normal'], fontSize=9, leading=11, alignment=TA_CENTER)
    
    elements = []
    logo_path = os.path.join(os.getcwd(), "app", "static", "images", "logo.png")
    
    logo = Image(logo_path, width=1.6*cm, height=1.6*cm) if os.path.exists(logo_path) else ""
    header_table = Table([
        [logo, Paragraph("CHAUDHARY CHARAN SINGH HARYANA AGRICULTURAL UNIVERSITY<br/><br/>BATCH ASSIGNMENT REPORT", style_centered)]
    ], colWidths=[2*cm, 16*cm])
    header_table.setStyle(TableStyle([('VALIGN', (0,0), (-1,-1), 'MIDDLE')]))
    elements.append(header_table)
    elements.append(Spacer(1, 0.5*cm))
    
    if filters_info:
        elements.append(Paragraph(f"College: {filters_info.get('college', 'N/A')}", styles['Normal']))
        elements.append(Paragraph(f"Session: {filters_info.get('session', 'N/A')} | Degree: {filters_info.get('degree', 'N/A')} | Type: {filters_info.get('type', 'N/A')}", styles['Normal']))
        elements.append(Spacer(1, 0.3*cm))

    headers = ["S.No", "Admission No", "Enrollment No", "Student Name", "Batch Name"]
    data = [[Paragraph(h, style_table_header) for h in headers]]
    
    for idx, s in enumerate(report_data, 1):
        data.append([
            Paragraph(str(idx), style_table_cell_center),
            Paragraph(s['AdmissionNo'] or '-', style_table_cell_center),
            Paragraph(s['enrollmentno'] or '-', style_table_cell_center),
            Paragraph(s['fullname'] or '', style_table_cell),
            Paragraph(s['BatchName'] or 'None', style_table_cell_center)
        ])
        
    table = Table(data, colWidths=[1*cm, 3.5*cm, 3.5*cm, 7*cm, 3.5*cm], repeatRows=1)
    table.setStyle(TableStyle([
        ('GRID', (0,0), (-1,-1), 0.5, colors.black),
        ('VALIGN', (0,0), (-1,-1), 'MIDDLE'),
        ('BACKGROUND', (0,0), (-1,0), colors.lightgrey),
    ]))
    elements.append(table)
    
    doc.build(elements)
    buffer.seek(0)
    return buffer

def generate_thesis_detail_pdf(students_data, filters_info=None):
    import os
    buffer = io.BytesIO()
    doc = SimpleDocTemplate(buffer, pagesize=A4, rightMargin=1*cm, leftMargin=1*cm, topMargin=1*cm, bottomMargin=1*cm)
    styles = getSampleStyleSheet()
    
    style_centered = ParagraphStyle(name='Centered', parent=styles['Normal'], alignment=TA_CENTER, fontName='Helvetica-Bold', fontSize=12)
    style_table_header = ParagraphStyle(name='THeader', parent=styles['Normal'], fontSize=8, fontName='Helvetica-Bold', alignment=TA_CENTER)
    style_table_cell = ParagraphStyle(name='TCell', parent=styles['Normal'], fontSize=7, leading=9)
    style_table_cell_center = ParagraphStyle(name='TCellCenter', parent=styles['Normal'], fontSize=7, leading=9, alignment=TA_CENTER)
    
    elements = []
    logo_path = os.path.join(os.getcwd(), "app", "static", "images", "logo.png")
    
    # Header with Logo
    logo = Image(logo_path, width=1.6*cm, height=1.6*cm) if os.path.exists(logo_path) else ""
    header_table = Table([
        [logo, Paragraph("CHAUDHARY CHARAN SINGH HARYANA AGRICULTURAL UNIVERSITY<br/><br/>STUDENT THESIS DETAIL REPORT", style_centered)]
    ], colWidths=[2*cm, 16*cm])
    header_table.setStyle(TableStyle([('VALIGN', (0,0), (-1,-1), 'MIDDLE')]))
    elements.append(header_table)
    elements.append(Spacer(1, 0.5*cm))
    
    if filters_info:
        elements.append(Paragraph(f"College: {filters_info.get('college', 'N/A')} | Session: {filters_info.get('session', 'N/A')} | Degree: {filters_info.get('degree', 'N/A')}", styles['Normal']))
        elements.append(Spacer(1, 0.3*cm))

    # Table Header
    headers = ["S.No", "Adm. No.", "Student Name", "Total Sem", "Thesis Sub. Date", "MC Date", "Viva Date", "Result Date", "Thesis Title"]
    data = [[Paragraph(h, style_table_header) for h in headers]]
    
    for idx, s in enumerate(students_data, 1):
        data.append([
            Paragraph(str(idx), style_table_cell_center),
            Paragraph(s['AdmissionNo'] or '', style_table_cell),
            Paragraph(s['fullname'] or '', style_table_cell),
            Paragraph(str(s['TotalSem'] or ''), style_table_cell_center),
            Paragraph(s['ThesisSubmissionDate'].strftime('%d/%m/%Y') if s['ThesisSubmissionDate'] else '', style_table_cell_center),
            Paragraph(s['MCDate'].strftime('%d/%m/%Y') if s['MCDate'] else '', style_table_cell_center),
            Paragraph(s['VivaNotificationDate'].strftime('%d/%m/%Y') if s['VivaNotificationDate'] else '', style_table_cell_center),
            Paragraph(s['ResultPublishDate'].strftime('%d/%m/%Y') if s['ResultPublishDate'] else '', style_table_cell_center),
            Paragraph(s['ThesisTitle'] or '', style_table_cell)
        ])
        
    table = Table(data, colWidths=[0.8*cm, 2*cm, 3*cm, 1.2*cm, 2.2*cm, 2.2*cm, 2.2*cm, 2.2*cm, 3.2*cm], repeatRows=1)
    table.setStyle(TableStyle([
        ('GRID', (0,0), (-1,-1), 0.5, colors.black),
        ('VALIGN', (0,0), (-1,-1), 'MIDDLE'),
        ('BACKGROUND', (0,0), (-1,0), colors.lightgrey),
    ]))
    elements.append(table)
    
    doc.build(elements)
    buffer.seek(0)
    return buffer

def generate_add_with_status_pdf(status_list, filters_info=None):
    buffer = io.BytesIO()
    doc = SimpleDocTemplate(buffer, pagesize=A4, rightMargin=1*cm, leftMargin=1*cm, topMargin=1*cm, bottomMargin=1*cm)
    styles = getSampleStyleSheet()
    
    style_centered = ParagraphStyle(name='Centered', parent=styles['Normal'], alignment=TA_CENTER, fontName='Helvetica-Bold', fontSize=12)
    style_table_header = ParagraphStyle(name='THeader', parent=styles['Normal'], fontSize=8, fontName='Helvetica-Bold', alignment=TA_CENTER)
    style_table_cell = ParagraphStyle(name='TCell', parent=styles['Normal'], fontSize=7, leading=9)
    style_table_cell_center = ParagraphStyle(name='TCellCenter', parent=styles['Normal'], fontSize=7, leading=9, alignment=TA_CENTER)
    
    elements = []
    logo_path = os.path.join(os.getcwd(), "app", "static", "images", "logo.png")
    
    # Header with Logo
    logo = Image(logo_path, width=1.6*cm, height=1.6*cm) if os.path.exists(logo_path) else ""
    header_table = Table([
        [logo, Paragraph("CHAUDHARY CHARAN SINGH HARYANA AGRICULTURAL UNIVERSITY<br/><br/>ADDITION/WITHDRAWAL APPROVAL STATUS REPORT", style_centered)]
    ], colWidths=[2*cm, 16*cm])
    header_table.setStyle(TableStyle([('VALIGN', (0,0), (-1,-1), 'MIDDLE')]))
    elements.append(header_table)
    elements.append(Spacer(1, 0.5*cm))
    
    if filters_info:
        elements.append(Paragraph(f"Session: {filters_info.get('session', 'N/A')} | Degree: {filters_info.get('degree', 'N/A')}", styles['Normal']))
        elements.append(Spacer(1, 0.3*cm))

    headers = ["S.No", "Adm. No", "Name", "Specialisation", "Semester", "Course", "Type", "Applied Date", "Instructor", "Advisor", "Fee"]
    data = [[Paragraph(h, style_table_header) for h in headers]]
    
    for idx, s in enumerate(status_list, 1):
        data.append([
            Paragraph(str(idx), style_table_cell_center),
            Paragraph(s['AdmissionNo'] or '', style_table_cell),
            Paragraph(s['fullname'] or '', style_table_cell),
            Paragraph(s['Branchname'] or '', style_table_cell),
            Paragraph(s['semester_roman'] or '', style_table_cell_center),
            Paragraph(s['CourseName'] or '', style_table_cell),
            Paragraph(s['RequestType'] or '', style_table_cell_center),
            Paragraph(s['DateOfApply'].strftime('%d/%m/%Y') if s['DateOfApply'] else '', style_table_cell_center),
            Paragraph(s['InstructorStatus'] or '', style_table_cell_center),
            Paragraph(s['AdvisorStatus'] or '', style_table_cell_center),
            Paragraph('Paid' if s['Approval'] else 'Unpaid', style_table_cell_center)
        ])
        
    table = Table(data, colWidths=[0.8*cm, 1.8*cm, 2.5*cm, 2*cm, 1.2*cm, 2.5*cm, 1.5*cm, 1.8*cm, 1.6*cm, 1.6*cm, 1.5*cm], repeatRows=1)
    table.setStyle(TableStyle([
        ('GRID', (0,0), (-1,-1), 0.5, colors.black),
        ('VALIGN', (0,0), (-1,-1), 'MIDDLE'),
        ('BACKGROUND', (0,0), (-1,0), colors.lightgrey),
    ]))
    elements.append(table)
    
    doc.build(elements)
    buffer.seek(0)
    return buffer

def generate_advisory_status_pdf(status_list, filters_info=None):
    buffer = io.BytesIO()
    doc = SimpleDocTemplate(buffer, pagesize=landscape(A4), rightMargin=1*cm, leftMargin=1*cm, topMargin=1*cm, bottomMargin=1*cm)
    styles = getSampleStyleSheet()
    
    style_centered = ParagraphStyle(name='Centered', parent=styles['Normal'], alignment=TA_CENTER, fontName='Helvetica-Bold', fontSize=12)
    style_table_header = ParagraphStyle(name='THeader', parent=styles['Normal'], fontSize=7, fontName='Helvetica-Bold', alignment=TA_CENTER)
    style_table_cell = ParagraphStyle(name='TCell', parent=styles['Normal'], fontSize=6, leading=8)
    style_table_cell_center = ParagraphStyle(name='TCellCenter', parent=styles['Normal'], fontSize=6, leading=8, alignment=TA_CENTER)
    
    elements = []
    logo_path = os.path.join(os.getcwd(), "app", "static", "images", "logo.png")
    
    # Header with Logo
    logo = Image(logo_path, width=1.6*cm, height=1.6*cm) if os.path.exists(logo_path) else ""
    header_table = Table([
        [logo, Paragraph("CHAUDHARY CHARAN SINGH HARYANA AGRICULTURAL UNIVERSITY<br/><br/>ADVISORY CREATION AND APPROVAL STATUS REPORT", style_centered)]
    ], colWidths=[2*cm, 24*cm])
    header_table.setStyle(TableStyle([('VALIGN', (0,0), (-1,-1), 'MIDDLE')]))
    elements.append(header_table)
    elements.append(Spacer(1, 0.5*cm))
    
    if filters_info:
        elements.append(Paragraph(f"College: {filters_info.get('college', 'N/A')} | Session: {filters_info.get('session', 'N/A')} | Degree: {filters_info.get('degree', 'N/A')}", styles['Normal']))
        elements.append(Spacer(1, 0.3*cm))

    headers = ["S.No", "Adm. No", "Name", "Department", "Major Advisor", "Spec. Made", "Minor/Supp", "HOD Appr.", "HOD Date", "Dean Appr.", "Dean Date", "PGS Appr.", "PGS Date", "CP Made", "CP Appr.", "CP Date"]
    data = [[Paragraph(h, style_table_header) for h in headers]]
    
    for idx, s in enumerate(status_list, 1):
        data.append([
            Paragraph(str(idx), style_table_cell_center),
            Paragraph(s['AdmissionNo'] or '', style_table_cell),
            Paragraph(s['fullname'] or '', style_table_cell),
            Paragraph(s['Branchname'] or '', style_table_cell),
            Paragraph(s['MajorAdvisorMade'] or '', style_table_cell_center),
            Paragraph(s['SpecializationMade'] or '', style_table_cell_center),
            Paragraph(s['MemberMinorMade'] or '', style_table_cell_center),
            Paragraph(s['HodApproval'] or '', style_table_cell),
            Paragraph(s['HodApprovalDate'] or '', style_table_cell_center),
            Paragraph(s['CollegeDeanApproval'] or '', style_table_cell),
            Paragraph(s['CollegeDeanApprovalDate'] or '', style_table_cell_center),
            Paragraph(s['DeanPgsApproval'] or '', style_table_cell),
            Paragraph(s['DeanPgsApprovalDate'] or '', style_table_cell_center),
            Paragraph(s['CoursePlanMade'] or '', style_table_cell_center),
            Paragraph(s['CoursePlanApproval'] or '', style_table_cell_center),
            Paragraph(s['CoursePlanApprovalDate'] or '', style_table_cell_center)
        ])
        
    table = Table(data, colWidths=[0.7*cm, 1.5*cm, 2.5*cm, 2*cm, 1.2*cm, 1.2*cm, 1.2*cm, 2.5*cm, 1.5*cm, 2.5*cm, 1.5*cm, 2.5*cm, 1.5*cm, 1.2*cm, 1.2*cm, 1.5*cm], repeatRows=1)
    table.setStyle(TableStyle([
        ('GRID', (0,0), (-1,-1), 0.5, colors.black),
        ('VALIGN', (0,0), (-1,-1), 'MIDDLE'),
        ('BACKGROUND', (0,0), (-1,0), colors.lightgrey),
    ]))
    elements.append(table)

    doc.build(elements)
    buffer.seek(0)
    return buffer

def generate_teacher_course_assignment_pdf(report_data):
    from datetime import datetime
    buffer = io.BytesIO()
    doc = SimpleDocTemplate(buffer, pagesize=A4, rightMargin=1*cm, leftMargin=1*cm, topMargin=1*cm, bottomMargin=1*cm)
    styles = getSampleStyleSheet()

    style_center = ParagraphStyle(name='Center', parent=styles['Normal'], alignment=TA_CENTER, fontName='Helvetica-Bold', fontSize=14)
    style_title = ParagraphStyle(name='Title', parent=styles['Normal'], alignment=TA_CENTER, fontName='Helvetica-Bold', fontSize=12, spaceAfter=10)
    style_normal = ParagraphStyle(name='NormalSmall', parent=styles['Normal'], fontSize=9)
    style_bold = ParagraphStyle(name='BoldSmall', parent=styles['Normal'], fontName='Helvetica-Bold', fontSize=9)

    elements = []

    # Header
    elements.append(Paragraph("CHAUDHARY CHARAN SINGH HARYANA AGRICULTURAL UNIVERSITY, HISAR", style_center))
    elements.append(Paragraph("Course Offer and Teacher Course Assignment Report", style_title))
    elements.append(Spacer(1, 0.2*cm))

    # Info Section
    info = report_data[0]
    info_data = [
        [Paragraph(f"<b>College:</b> {info['collegename']}", style_normal), Paragraph(f"<b>Session:</b> {info['sessionname']}", style_normal)],
        [Paragraph(f"<b>Degree:</b> {info['degreename']}", style_normal), Paragraph(f"<b>Class:</b> {info['semestername']}", style_normal)],
        [Paragraph(f"<b>Print Date:</b> {datetime.now().strftime('%d-%m-%Y %H:%M:%S')}", style_normal), ""]
    ]
    info_table = Table(info_data, colWidths=[12*cm, 7*cm])
    info_table.setStyle(TableStyle([
        ('VALIGN', (0,0), (-1,-1), 'TOP'),
    ]))
    elements.append(info_table)
    elements.append(Spacer(1, 0.4*cm))

    # Data Table
    table_data = [[
        Paragraph("S.No", style_bold),
        Paragraph("Course Code", style_bold),
        Paragraph("Course Name", style_bold),
        Paragraph("Credits (T+P)", style_bold),
        Paragraph("Assignment Type", style_bold)
    ]]

    # Group by teacher
    grouped = {}
    for row in report_data:
        t_key = f"{row['teacher_code']} - {row['teacher_name']}"
        if t_key not in grouped:
            grouped[t_key] = []
        grouped[t_key].append(row)

    s_no = 1
    for teacher, courses in grouped.items():
        table_data.append([
            None,
            Paragraph(f"<b>Teacher: {teacher}</b>", style_bold),
            None, None, None
        ])
        for c in courses:
            table_data.append([
                Paragraph(str(s_no), style_normal),
                Paragraph(c['coursecode'] or '', style_normal),
                Paragraph(c['coursename'] or '', style_normal),
                Paragraph(f"{c['crhr_theory']}+{c['crhr_practical']}", style_normal),
                Paragraph("Main Teacher" if c['IsMainTeacher'] else "Co-Teacher", style_normal)
            ])
            s_no += 1

    data_table = Table(table_data, colWidths=[1.2*cm, 3.5*cm, 8.8*cm, 2.5*cm, 3*cm], repeatRows=1)
    data_table.setStyle(TableStyle([
        ('GRID', (0,0), (-1,-1), 0.5, colors.black),
        ('VALIGN', (0,0), (-1,-1), 'MIDDLE'),
        ('BACKGROUND', (0,0), (4,0), colors.lightgrey),
    ]))

    elements.append(data_table)

    doc.build(elements)
    buffer.seek(0)
    return buffer





# ──────────────────────────────────────────────────────────────────────────────
#  English -> Hindi (Devanagari) phonetic transliteration
# ──────────────────────────────────────────────────────────────────────────────
def english_to_hindi(text):
    """Transliterate English-spelled Indian names to Devanagari.
    Returns text unchanged if already non-ASCII (already Hindi).
    """
    if not text or not isinstance(text, str):
        return text or ""
    if any(ord(c) > 127 for c in text):
        return text

    HINDI_NUMS = dict(zip("0123456789", "०१२३४५६७८९"))
    HALANT = "्"

    # Consonant clusters — all lowercase, longest first, NO retroflex defaults.
    CONS = [
        # 3-char clusters (must come before 2-char)
        ("ksh", "क्ष"),  ("gya", "ज्ञ"),  ("shr", "श्र"),
        ("sch", "श्च"),  ("ddh", "द्ध"),  ("tth", "त्थ"),
        ("chh", "छ"),    ("ngh", "ंह"),   # ngh->ंह (SINGH=सिंह)
        # 2-char aspirates
        ("gh", "घ"),  ("kh", "ख"),
        ("ch", "च"),  ("jh", "झ"),  ("ny", "ञ"),
        ("th", "थ"),  ("dh", "ध"),  ("sh", "श"),
        ("ph", "फ"),  ("bh", "भ"),
        # nasal + consonant -> anusvara (must come before single n)
        ("ng", "ंग"),   # ng->ंग (MANGO, GANG)
        # geminate (doubled) consonants
        ("nn", "न्न"),  ("mm", "म्म"),  ("ll", "ल्ल"),
        ("tt", "त्त"),  ("dd", "द्द"),  ("ss", "स्स"),
        ("kk", "क्क"),  ("pp", "प्प"),  ("bb", "ब्ब"),
        ("rr", "र्र"),
        # single consonants
        ("k", "क"),  ("g", "ग"),  ("c", "क"),  ("j", "ज"),
        ("t", "त"),  ("d", "द"),  ("n", "न"),  ("p", "प"),
        ("f", "फ"),  ("b", "ब"),  ("m", "म"),  ("y", "य"),
        ("r", "र"),  ("l", "ल"),  ("v", "व"),  ("w", "व"),
        ("s", "स"),  ("h", "ह"),  ("q", "क"),  ("z", "ज"),
        ("x", "क्स"),
    ]

    VOWELS_FULL = [
        ("aa", "आ"), ("ee", "ई"), ("ii", "ई"), ("oo", "ऊ"), ("uu", "ऊ"),
        ("ai", "ऐ"), ("au", "औ"), ("ow", "औ"),
        ("a", "अ"), ("e", "ए"), ("i", "इ"), ("o", "ओ"), ("u", "उ"),
    ]

    MATRAS = [
        ("aa", "ा"), ("ee", "ी"), ("ii", "ी"), ("oo", "ू"), ("uu", "ू"),
        ("ai", "ै"), ("au", "ौ"), ("ow", "ौ"),
        ("a",  "ा"), ("e",  "े"), ("i",  "ि"), ("o",  "ो"), ("u",  "ु"),
    ]

    def _word(w):
        result = []
        i = 0
        n = len(w)
        after_cons = False
        prev_was_vowel = True   # treat word-start as "after vowel"

        while i < n:
            ch = w[i]

            if ch.isdigit():
                after_cons = False
                prev_was_vowel = False
                result.append(HINDI_NUMS.get(ch, ch))
                i += 1
                continue

            if not ch.isalpha():
                after_cons = False
                prev_was_vowel = False
                result.append(ch)
                i += 1
                continue

            # consonant match (case-insensitive)
            matched_deva = None
            matched_end  = None
            matched_rom  = None
            for roman, deva in CONS:
                end = i + len(roman)
                if w[i:end].lower() == roman:
                    matched_deva = deva
                    matched_end  = end
                    matched_rom  = roman
                    break

            if matched_deva is not None:
                _prev_was_vowel = prev_was_vowel
                if after_cons:
                    result.append(HALANT)
                result.append(matched_deva)
                after_cons = True
                prev_was_vowel = False
                i = matched_end

                # peek for explicit vowel matra
                vm_matra = None
                vm_end   = None
                for vrom, matra in MATRAS:
                    vend = i + len(vrom)
                    if w[i:vend].lower() == vrom:
                        vm_matra = matra
                        vm_end   = vend
                        break

                if vm_matra is not None:
                    result.append(vm_matra)   # always add (fixed "skip a" bug)
                    after_cons = False
                    prev_was_vowel = True
                    i = vm_end
                elif matched_rom == "y" and _prev_was_vowel:
                    # Y after vowel with no explicit following vowel =
                    # standalone "ya" — don't chain halant to next consonant
                    after_cons = False
                    prev_was_vowel = True
                continue

            # standalone vowel
            sv_full = None
            sv_end  = None
            for vrom, vfull in VOWELS_FULL:
                vend = i + len(vrom)
                if w[i:vend].lower() == vrom:
                    sv_full = vfull
                    sv_end  = vend
                    break

            if sv_full is not None:
                if after_cons:
                    for vrom2, matra2 in MATRAS:
                        if w[i:i+len(vrom2)].lower() == vrom2:
                            result.append(matra2)
                            i += len(vrom2)
                            break
                    else:
                        result.append(sv_full)
                        i = sv_end
                else:
                    result.append(sv_full)
                    i = sv_end
                after_cons = False
                prev_was_vowel = True
                continue

            # unrecognised — pass through
            after_cons = False
            prev_was_vowel = False
            result.append(w[i])
            i += 1

        out = "".join(result)
        # Final short-i -> long-i  (most Indian name-final I = long ī)
        if out.endswith("ि"):
            out = out[:-1] + "ी"
        return out

    import re
    parts = re.split(r"(\s+)", text.strip())
    return "".join(_word(p) if not p.isspace() else p for p in parts)
