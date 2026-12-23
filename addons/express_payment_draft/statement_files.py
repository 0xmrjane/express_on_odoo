from html import escape
from io import BytesIO
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory

import xlsxwriter


def render(info, fmt):
    header = [info["title"], info["company"] + " · " + info["period"], info["note"]]
    table = [info["columns"], *info["rows"]]
    if fmt == "xlsx":
        stream = BytesIO()
        with xlsxwriter.Workbook(stream, {"in_memory": True, "strings_to_formulas": False,
                                          "strings_to_urls": False}) as book:
            sheet = book.add_worksheet("Express")
            sheet.set_landscape()
            sheet.fit_to_pages(1, 0)
            sheet.freeze_panes(4, 0)
            sheet.repeat_rows(0, 3)
            bar = book.add_format(dict(bg_color="#12314A", font_color="white", bold=True))
            amount = book.add_format(dict(num_format="#,##0.00;[Red](#,##0.00);0.00"))
            wrap = book.add_format(dict(text_wrap=True, valign="vcenter"))
            for i in range(len(table[0])):
                sheet.set_column(i, i, (32 if i == 0 else 76) if len(table[0]) == 2 else
                                 53 if len(table[0]) == 3 and i == 1 else 32 if i == 2 else 20)
            for i, label in enumerate(header):
                sheet.merge_range(i, 0, i, len(table[0]) - 1, label, bar)
                sheet.set_row(i, 23)
            for i, row in enumerate(table, 3):
                sheet.set_row(i, 48 if i > 3 else 24)
                for j, v in enumerate(row):
                    sheet.write(i, j, v, bar if i == 3 else amount if isinstance(v, (int, float)) else wrap)
        return stream.getvalue()

    # Render Thai with the lab browser's native text shaping, in a disposable profile.
    def cell(v):
        if isinstance(v, (int, float)):
            return f'<td class="num">{v:,.2f}</td>'
        return "<td>" + escape(str(v)) + "</td>"

    paper = "landscape" if len(table[0]) > 3 else "portrait"
    html = """<!doctype html><meta charset=utf-8><style>
    @page{size:A4 PAPER;margin:14mm}
    body{font:13px Tahoma,sans-serif;color:#16334a}
    h1{border-top:6px solid #087e78;padding-top:12px;font-size:22px}
    table{border-collapse:collapse;width:100%} tr{break-inside:avoid}
    td{padding:8px;border-bottom:1px solid #d3dfe6;overflow-wrap:anywhere}
    thead,tbody tr:last-child{color:#04635c;background:#def3ef;font-weight:bold}
    .num{text-align:right;white-space:nowrap} p{color:#52697a}
    </style>""".replace("PAPER", paper)
    html += "<h1>" + escape(header[0]) + "</h1>" + "".join("<p>" + escape(h) + "</p>" for h in header[1:])
    html += "<table><thead><tr>" + "".join(map(cell, table[0])) + "</tr></thead><tbody>"
    html += "".join("<tr>" + "".join(map(cell, row)) + "</tr>" for row in table[1:]) + "</tbody></table>"
    if info["inputs"] or info.get("registered"):
        style, body = html.split("</style>")
        html = style + "td{padding:5px} td:first-child{width:37%} h1{font-size:18px} </style>"
        for number, purpose in [(1, "แนบแบบแสดงรายการ"), (2, "เก็บไว้เป็นหลักฐาน")]:
            if number == 2:
                html += '<div style="break-before:page"></div>'
            html += f"<b>ฉบับร่าง · ฉบับที่ {number} · {purpose}</b>" + body
            html += "<p>ลงชื่อ .............................................................. ผู้จ่ายเงิน</p>"
    edge = Path(r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe")
    with TemporaryDirectory(ignore_cleanup_errors=True) as folder:
        source = Path(folder) / "statement.html"
        target = source.with_suffix(".pdf")
        source.write_text(html, encoding="utf-8")
        subprocess.run([str(edge), "--headless", "--no-first-run", "--disable-background-networking",
                        "--disable-extensions", "--no-pdf-header-footer", "--user-data-dir=" + folder + "/profile",
                        "--print-to-pdf=" + str(target), source.as_uri()], timeout=45, check=True,
                       creationflags=subprocess.CREATE_NO_WINDOW)
        return target.read_bytes()
