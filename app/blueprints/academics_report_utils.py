"""
Shared export helpers for Admission & Academics Crystal PDF, Excel (.xlsx), and Word (.doc) reports.
Uses exact CCS HAU Crystal Reports engine (app/report_engine.py) with Windows TrueType Verdana/Arial
and university logo (app/static/images/logo.png).
"""
import io
from html import escape as html_escape
from flask import make_response
from app.report_engine import generate_crystal_pdf
from app.security import safe_excel_cell, safe_filename


def export_academic_report(
    title,
    subtitle,
    filters_meta,
    headers,
    rows,
    rpt_format='3',
    filename_base='Academic_Report',
    landscape_mode=False,
    right_align_cols=None,
    col_width_ratios=None,
    signature_labels=None,
    totals_row=None,
):
    """Export tabular academic/admission report in Word ('1'), Excel ('2'), or Crystal PDF ('3')."""
    fmt = str(rpt_format or '3').strip()
    if fmt not in {'1', '2', '3'}:
        fmt = '3'

    safe_rows = [[str(c if c is not None else '') for c in r] for r in (rows or [])]

    if fmt == '2':
        from app.blueprints.budget_reports_pdf import build_styled_excel_bytes
        meta_parts = [f"{k}: {v}" for k, v in (filters_meta or {}).items() if v]
        sub_text = " | ".join([p for p in [subtitle] + meta_parts if p]) or "Admission & Academics Report"
        ex_rows = [[safe_excel_cell(c) for c in r] for r in safe_rows]
        if totals_row:
            ex_rows.append([safe_excel_cell(c if c is not None else '') for c in totals_row])
        raw_bytes = build_styled_excel_bytes(
            headers=[safe_excel_cell(h) for h in headers],
            rows=ex_rows,
            title=str(title or 'ACADEMIC REPORT').upper(),
            subtitle=sub_text,
            sheet_name='Report',
        )
        fname = safe_filename(filename_base, ext='.xlsx')
        resp = make_response(raw_bytes)
        resp.headers['Content-Type'] = 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet'
        resp.headers['Content-Disposition'] = f'attachment; filename={fname}'
        return resp

    if fmt == '1':
        meta_parts = []
        for k, v in (filters_meta or {}).items():
            if v:
                meta_parts.append(f"<b>{html_escape(str(k))}:</b> {html_escape(str(v))}")
        meta_line = " &nbsp;|&nbsp; ".join(meta_parts)

        th_html = "".join(f"<th>{html_escape(str(h))}</th>" for h in headers)
        body_rows = []
        for r in safe_rows:
            tds = "".join(f"<td>{html_escape(c)}</td>" for c in r)
            body_rows.append(f"<tr>{tds}</tr>")
        if totals_row:
            tds = "".join(f"<td><b>{html_escape(str(c if c is not None else ''))}</b></td>" for c in totals_row)
            body_rows.append(f"<tr>{tds}</tr>")
        if not body_rows:
            body_rows.append(f"<tr><td colspan='{len(headers)}' style='text-align:center;'>No records found.</td></tr>")

        doc_html = (
            "<html><head><meta charset='utf-8'><style>"
            "body{font-family:Verdana,Arial,sans-serif;font-size:9pt;color:#000;}"
            "h2,h4{text-align:center;margin:4px 0;}"
            "p.meta{text-align:center;font-size:8.5pt;margin:4px 0 10px 0;}"
            "table{width:100%;border-collapse:collapse;margin-top:8px;}"
            "th,td{border:1px solid #000;padding:4px 6px;font-size:8.5pt;}"
            "th{background:#f0f0f0;font-weight:bold;}"
            "</style></head><body>"
            "<h2>CHAUDHARY CHARAN SINGH HARYANA AGRICULTURAL UNIVERSITY, HISAR</h2>"
            f"<h4>{html_escape(str(title))}</h4>"
            + (f"<p class='meta'>{html_escape(str(subtitle))}</p>" if subtitle else "")
            + (f"<p class='meta'>{meta_line}</p>" if meta_line else "")
            + f"<table><thead><tr>{th_html}</tr></thead><tbody>{''.join(body_rows)}</tbody></table>"
            "</body></html>"
        )
        resp = make_response(doc_html.encode('utf-8'))
        resp.headers['Content-Type'] = 'application/msword; charset=utf-8'
        resp.headers['Content-Disposition'] = f'attachment; filename={filename_base}.doc'
        return resp

    pdf_buf = generate_crystal_pdf(
        title=title,
        subtitle=subtitle or '',
        filters_meta=filters_meta or {},
        headers=headers,
        rows=safe_rows,
        totals_row=totals_row,
        landscape_mode=landscape_mode,
        right_align_cols=right_align_cols or set(),
        signature_labels=signature_labels or ['DEAN / HOD', 'REGISTRAR'],
        page_size='A4',
        show_logo=True,
        col_width_ratios=col_width_ratios,
    )
    resp = make_response(pdf_buf.getvalue())
    resp.headers['Content-Type'] = 'application/pdf'
    resp.headers['Content-Disposition'] = f'inline; filename={filename_base}.pdf'
    return resp
