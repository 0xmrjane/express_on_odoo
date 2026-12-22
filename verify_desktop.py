from playwright.sync_api import expect


def check_desktop(page):
    """Exercise the Phase 6 workspace in an authenticated Playwright lab page."""
    ui = page.locator(".edesk")
    ui.locator(".cards").wait_for(timeout=15000)
    assert ui.locator(".wh b").all_text_contents() == ["140", "1", "-2", "-1"]
    assert ui.locator(".cards strong").all_text_contents() == ["162,283.69", "476,396.10", "31", "8"]
    ui.locator(".wh").first.click()
    expect(ui.locator("tbody tr")).to_have_count(25)
    ui.locator("input[type=checkbox]").check()
    expect(ui.locator("tbody tr")).to_have_count(2)
    ui.locator("input[type=search]").fill("CANN")
    expect(ui.locator("tbody tr")).to_have_count(1)
    ui.locator("tbody button").first.click()
    assert "-2" in ui.locator(".facts").inner_text()
    ui.locator("aside button[title='ใบขาย']").click()
    expect(ui.locator("tbody tr")).to_have_count(10)
    ui.locator("tbody button").first.click()
    assert "6,848.00" in ui.locator(".facts").inner_text()
    ui.locator("nav .sel button").last.click()
    expect(ui.locator("tbody tr")).to_have_count(10)
    for title, count in [("ใบซื้อ", 7), ("สินค้า", 31), ("ลูกค้า", 8), ("ผู้จำหน่าย", 4)]:
        ui.locator(f"aside button[title='{title}']").click()
        expect(ui.locator("tbody tr")).to_have_count(count)
    n = ui.locator("nav div").count()
    ui.locator("aside button[title='สต็อกแยกคลัง']").click()
    expect(ui.locator("nav div")).to_have_count(n)
    expect(ui.locator("input[type=search]")).to_have_value("CANN")
    expect(ui.locator("tbody tr")).to_have_count(1)
    ui.locator(".refresh").click()
    ui.locator(".refresh:enabled").wait_for()
    expect(ui.locator("tbody tr")).to_have_count(1)
    print("PASS desktop", flush=True)


