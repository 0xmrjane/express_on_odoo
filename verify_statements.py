"""Read all ten browser downloads in memory from the isolated lab."""
from io import BytesIO

import openpyxl
from playwright.sync_api import expect
from pypdf import PdfReader


def check_statements(page):
    assert page.url.startswith("http://127.0.0.1:8088/")
    page.locator(".cards").wait_for(timeout=75000)
    area = page.locator(".statement")
    for menu, values in [
        ("งบกำไรขาดทุน", [35000, 32600, 2400]),
        ("งบแสดงฐานะการเงิน", [35732.10, 33332.10, 2400]),
        ("รายงานภาษีซื้อ", [32600, 2282, 34882]),
        ("รายงานภาษีขาย", [35000, 2450, 37450]),
        ("50 ทวิ", [720]),
    ]:
        page.locator(f'aside [title="{menu}"]').click(timeout=8000)
        expect(area.locator("h4")).to_contain_text(menu)
        if menu == "50 ทวิ":
            area.locator('[name="serial"]').fill("TEST-001")
            area.get_by_text("แสดงรายงาน", exact=True).click()
            expect(area.locator("table")).to_contain_text("TEST-001")
        for v in values:
            expect(area.locator("table")).to_contain_text(f"{v:,.2f}")
        for button in ("PDF", "Excel"):
            with page.expect_download(timeout=20000) as dl:
                area.get_by_text(button, exact=True).click()
            stream = BytesIO(dl.value.path().read_bytes())
            if button == "PDF":
                pages = PdfReader(stream).pages
                text = "".join(p.extract_text() for p in pages).replace(" ", "")
                for value in values:
                    assert f"{value:,.2f}" in text, (menu, value)
                if menu == "50 ทวิ":
                    assert "TEST-001" in text and len(pages) == 2
            else:
                cells = [v for row in openpyxl.load_workbook(stream).active.values for v in row]
                assert all(v in cells for v in values)
                if menu == "50 ทวิ":
                    assert "TEST-001" in cells
            print(dl.value.suggested_filename, "OK", flush=True)
    page.locator('aside [title="งบกำไรขาดทุน"]').click()
    expect(area.locator("input[type=date]")).to_have_count(2)
    area.locator("input[type=date]").last.fill("2026-01-31")
    area.get_by_text("แสดงรายงาน", exact=True).click()
    expect(area.locator("tbody tr").last).to_contain_text("3,604.00")
    print("January before December reclassification OK")
