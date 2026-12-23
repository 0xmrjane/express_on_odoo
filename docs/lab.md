# Express on Odoo 18 — Lab guide / คู่มือทดสอบ

## ภาษาไทย

ตัวเชื่อมทางเดียวสำหรับฐานทดลอง อ่านสำเนา DBF ภาษาไทยจาก Express แล้วสร้างหรือแก้ไขข้อมูลหลักใน Odoo 18 ผ่าน ORM

1. **Phase 1** วางโฟลเดอร์โครงการข้าง ExpressI แล้วรัน python inspect_dbf.py เพื่อดูโครงสร้างและผลจับคู่ตาราง
2. **Phase 2** รัน python export_preview.py เพื่อดูชื่อและรหัสใน CSV เก็บผลลัพธ์ไว้ในเครื่อง ไม่ต้องนำ CSV เข้าก่อนซิงค์
3. **Phase 3** เพิ่มโฟลเดอร์ addons ของโครงการใน addons_path แล้วติดตั้ง express_bridge บนฐานทดลองใหม่ express_bridge_lab โดยไม่โหลด demo ของ Odoo
4. คัดลอก ARMAS.DBF, APMAS.DBF และ STMAS.DBF จาก ExpressI/test ชุดเดียวกันมาไว้ใน snapshot ที่รากโครงการ เปิด Odoo shell จากรากโครงการด้วยฐานนี้ แล้วรันคำสั่งด้านล่าง สคริปต์จะตั้งค่าฐาน บริษัท และพาธ เรียกงานจริง บันทึกผล แล้วทดสอบการแก้ชื่อในสำเนาชั่วคราวและย้อนกลับ

แนวทางนี้ใช้บริษัทเดียวและชุดทดสอบเดียว ถ้าต้องการลองตามเวลาให้เปิด Scheduled Actions → Express Bridge - Sync master data และเปิด cron worker งานจะอ่านสำเนาทุก 15 นาที ต้องอัปเดตสำเนาเองเมื่อข้อมูลต้นทางเปลี่ยน การรันซ้ำจะเขียนทับฟิลด์ที่เชื่อมไว้จาก Express และไม่ลบรายการที่หายไป ห้ามใช้กับฐานจริง

## English

This lab imports CP874 master records from a local, consistent DBF snapshot. Phase 1 inspects schemas and joins. Phase 2 exports optional previews. Phase 3 reads DBFs directly through the Odoo addon.

Add this repository's addons directory to the existing Odoo 18 addons_path. Create an empty express_bridge_lab database and install express_bridge without demo data. From the repository root, put the three test files listed below in snapshot/ and run the following with your local Odoo connection settings.

~~~sh
python /path/to/odoo-bin shell -d express_bridge_lab --no-http
~~~

~~~python
exec(open("verify_lab.py").read())
~~~

| Source | Target | Fields |
| --- | --- | --- |
| ARMAS.DBF | res.partner | Customer rank, reference, name, phone, two address lines, ZIP |
| APMAS.DBF | res.partner | Vendor rank, reference, name, phone, two address lines, ZIP |
| STMAS.DBF | product.template | Name, internal reference, original unit code |

The script sets express_bridge.folder, express_bridge.database and express_bridge.company, triggers the scheduled action and **commits** the sample import. It expects 8 customers, 4 vendors and 31 products. It repeats the import and tests a temporary name change with rollback.

The 15-minute action ships disabled. Enable it in Scheduled Actions with a running cron worker only for this lab. Refresh the snapshot separately between runs. Each run scans all three files and writes changed fields only. A failed import rolls back as a batch. Missing rows are retained. External IDs use express_test plus table and code. Different tables stay separate, even for the same business. Do not switch datasets or mix in existing contacts.

Unit conversion, prices, tax IDs, balances, stock moves and invoices are outside this test. Review Odoo defaults before using any product. See [PLAN.md](../PLAN.md) for the roadmap.

## Phase 4 | ใบขายและใบซื้อแบบร่าง

ใช้เฉพาะฐาน express_bridge_lab หลังทำ Phase 3 แล้ว คัดลอก ARTRN.DBF, APTRN.DBF และ STCRD.DBF จากชุดเดียวกับข้อมูลหลักไปไว้ใน snapshot เปิด Odoo shell ใหม่ตามคำสั่งด้านบนแล้วรัน

~~~python
exec(open("verify_drafts.py").read())
~~~

สคริปต์จะเปลี่ยนสกุลเงินบริษัทเป็นบาทหากฐานยังไม่มีรายการบัญชี สร้างภาษีทดลอง 7% สำหรับซื้อและขาย และบันทึกใบแจ้งหนี้ลูกค้า HS/IV กับใบเรียกเก็บเงินผู้ขาย HP/RR เป็น Draft ตรวจผลใน draft_check.csv ที่รากโครงการ ไฟล์นี้ถูกสร้างใหม่ทุกครั้งที่ทดสอบสำเร็จ

รองรับชุดทดสอบที่มี 10 ใบขายและ 7 ใบซื้อ ไม่รวมยอดยกมา IVBF/RRBF การรับจ่ายเงิน ใบปรับปรุง และการเคลื่อนไหวสต็อก หากข้อมูลเปลี่ยนระบบจะหยุดให้ตรวจ ไม่เขียนทับเอกสารเดิม ไม่ผูกกับงานอัตโนมัติของ Phase 3

### Draft reconciliation in English

After Phase 3, add ARTRN.DBF, APTRN.DBF and STCRD.DBF from the same snapshot. Restart the Odoo shell and execute the snippet above. This manual lab script switches the company to THB only when no moves exist, adds separate 7% test taxes and commits the sample drafts. It expects exactly 10 customer invoices and 7 vendor bills in the entire database. Do not use it in production.

The importer checks the party, date, product, quantity, price, line discount, subtotal, tax and gross total. Kit allocations are excluded. Only tax-exclusive examples with unit factor 1 and no header discount or advance are supported. Opening balances, adjustments, payments and stock transfers are outside this run. No posting or automatic refresh is performed.

The verification repeats the import, simulates a price edit inside a savepoint and rolls it back after confirming the conflict. Review the regenerated draft_check.csv locally. Existing drafts with differences require manual review. The Phase 3 scheduled action remains limited to master data.

## Phase 5 | สต็อกตั้งต้นแยกคลัง

ใช้เฉพาะ express_bridge_lab หลัง Phase 4 ที่ยังไม่มีสต็อก ติดตั้ง express_bridge_stock จาก addons แล้วคัดลอก STLOC.DBF จากชุดเดียวกับ STMAS.DBF ไปไว้ใน snapshot เปิด Odoo shell ใหม่ที่รากโครงการแล้วรัน

~~~python
exec(open("verify_stock.py").read())
~~~

รอบแรกสร้างคลัง EX01 และ EX02 เปิดการติดตามสต็อกให้สินค้า 25 รหัส และเปลี่ยนหมวดสินค้าเป็น Express Lab AVCO ใช้การตีราคาแบบไม่ลงบัญชีอัตโนมัติ บันทึกรายการสต็อกจริงเฉพาะในฐานทดสอบ เอกสารบัญชี 17 ใบต้องคงสถานะร่าง ตรวจยอดรายสินค้าใน stock_check.csv ที่สร้างในเครื่อง

ใช้ LOCBAL และ LOCVAL เป็นยอดตั้งต้น ไม่บวกความเคลื่อนไหวเดิมซ้ำ ต้นทุนรายคลังคำนวณจากมูลค่าหารจำนวน ส่วน Odoo เก็บต้นทุนเฉลี่ยระดับบริษัท ยอดติดลบสองรายการมี UNITPR เป็นศูนย์ จึงใช้มูลค่าติดลบหารจำนวนติดลบ ควรตรวจสอบต้นเหตุและหน่วยนับก่อนใช้จริง รอบถัดไปตรวจอย่างเดียว หากต่างจะหยุดโดยไม่ปรับยอดทับ

### Opening stock lab

Install express_bridge_stock in the Phase 4 lab with empty inventory. Copy STLOC.DBF from the same snapshot as STMAS.DBF and run the snippet above in a fresh Odoo shell. The first run commits completed stock moves, changes the 25 mapped products to a dedicated manual-valuation AVCO category and creates EX01 and EX02. No invoice posting or historical replay is involved.

The test compares all 50 SKU/location pairs against stock quants and opening valuation layers, including zero rows, then checks product totals and company-wide average costs. The local stock_check.csv separates the source unit price from the implied opening cost per location. For negative quantities with zero UNITPR, signed LOCVAL divided by LOCBAL supplies the initial cost. Review shortages and unit mappings before further use.

This is a one-time opening balance import. Repeats check the same snapshot without adding moves. The location calculation only covers opening layers, not subsequent transfers. No cron is enabled for stock.

## Phase 6 | Express Desktop

ติดตั้ง express_desktop หลัง Phase 5 แล้วเปิด Express Desktop จากเมนูแอป Odoo 18 หรือไปที่ /odoo/express-desktop ด้วยผู้ใช้กลุ่ม Settings

เมนูซ้ายเปิดภาพรวม ใบขาย ใบซื้อ สต็อกแยกคลัง สินค้า ลูกค้า และผู้จำหน่าย กดแถวเพื่อเปิดรายละเอียดในแท็บใหม่ กด × เพื่อปิดแท็บ คำค้นและตัวกรองจะอยู่จนปิดแท็บหรือโหลดหน้าเว็บใหม่ ปุ่มอัปเดตอ่านข้อมูลล่าสุดจาก Odoo เท่านั้น ปุ่มอัปเดตไม่สั่งซิงค์ DBF หรือบันทึกบัญชี

### Desktop workspace

Install express_desktop after Phase 5. Open the app as a Settings user. This Thai Odoo client action shows imported company-currency drafts, products and contacts for the current company. Warehouse counts use internal quants under EX01 and EX02. Cost is the company average. Tabs live in memory while this action is open. Refresh reads Odoo without running an import.

For the sample database, call check_desktop(page) from verify_desktop.py with an authenticated synchronous Playwright page at /odoo/express-desktop. The test opens lists and details, checks warehouse totals and shortages, closes an invoice, and returns to the filtered stock tab. Playwright is only needed for this browser test.


<a id="editor"></a>
## Phase 7 | Draft editor / แบบฟอร์มเอกสารร่าง

Upgrade express_desktop before refreshing the browser. Run the command with the same addons path and database settings as Phase 6, then restart the lab server. Use a Settings user with Billing access. Editing is limited to express_bridge_lab, the current THB company and the Phase 4 exclusive 7% taxes.

~~~sh
python /path/to/odoo-bin -d express_bridge_lab -u express_desktop --stop-after-init --no-http
~~~

อัปเกรดโมดูลแล้วเปิดเซิร์ฟเวอร์ใหม่ รีเฟรชหน้าเว็บด้วย Ctrl+F5 ใช้บัญชีที่มีทั้งสิทธิ์ Settings และ Billing ฟอร์มรองรับสินค้าแบบตัวเลือกเดียว 1–100 บรรทัด หากไม่ระบุวันครบกำหนดจะใช้วันที่เอกสาร ราคาต่อหน่วยยังไม่รวม VAT ส่วนลดคิดเป็นเปอร์เซ็นต์ต่อบรรทัด ยอดในฟอร์มเป็นประมาณการ ให้ตรวจยอดที่ Odoo คำนวณหลังบันทึก

Run the earlier fixture checks before creating extra documents. From the repository root, pass an authenticated synchronous Playwright page at /odoo/express-desktop to the helper. Use a fresh prefix each run.

~~~python
from verify_editor import check_editor
check_editor(page, "LAB-EXAMPLE-01")
~~~

The test saves two drafts and leaves them in the test database. Each starts at THB 192.60, then changes to THB 321.00 after a quantity change and an additional line. Canceling the final edit must leave that total unchanged. Saving the form does not post, pay or move stock. It rebuilds product lines on save. Use only simple lab drafts without payment terms or custom line metadata.

ชุดทดสอบจะเพิ่มใบขายและใบซื้ออย่างละหนึ่งใบในฐานทดลอง ควรทดสอบระยะก่อนหน้าให้เสร็จก่อน เพราะสคริปต์เดิมตรวจจำนวนเอกสารแบบตายตัว การบันทึกจะสร้างบรรทัดสินค้าใหม่ ใช้กับเอกสารตัวอย่างแบบง่ายเท่านั้น หากข้อมูลเปลี่ยนระหว่างแก้ไข ให้ยกเลิกแล้วกดอัปเดตก่อนเปิดใหม่

<a id="warehouse"></a>
## Phase 8 | Warehouse deliveries and receipts / จ่ายและรับสินค้า

Upgrade express_desktop before launching the lab. The new picking link requires a database upgrade. Use a separate copy named express_bridge_lab_p8 of the Phase 5 snapshot with 17 original drafts and no extra documents. Keep the filestore with the copy. Disable scheduled workers and delivery email. The Desktop requires Settings, Billing and Inventory access.

~~~sh
python /path/to/odoo-bin -d express_bridge_lab_p8 -u express_desktop --stop-after-init --no-http
~~~

ใช้สำเนาฐานทดลองพร้อม filestore และอัปเกรดโมดูลก่อนเปิดใช้งาน ปิดงานตามเวลาและอีเมลแจ้งส่งของ ใช้บัญชีที่มีสิทธิ์ Settings, Billing และ Inventory เฉพาะใบใหม่ใน Desktop เท่านั้นที่จ่ายหรือรับได้ ทั้งฐาน express_bridge_lab และ express_bridge_lab_p8 รองรับการทำงานนี้

1. Create a local draft with stock products. Saving alone leaves inventory unchanged.
2. Select EX01 or EX02 on the document detail page. Confirming creates one completed picking for the entire document. Insufficient stock blocks delivery. Incoming unit cost uses the discounted line subtotal before VAT divided by quantity.
3. Check the picking reference, warehouse balance and draft status. The Desktop blocks another transfer or edit. The lab supports one-step warehouses and untracked manual AVCO products. Partial transfers and backorders are unsupported. Phase 9 adds full returns.

> จ่ายหรือรับได้ทั้งใบครั้งเดียว เลือกได้หนึ่งคลังต่อใบ ถ้าสินค้าไม่พอจะไม่จ่ายบางส่วน ราคาทุนรับเข้าคิดจากยอดหลังหักส่วนลดก่อน VAT หารจำนวน รองรับสินค้าต้นทุนเฉลี่ยที่ไม่ติดตามล็อตหรือซีเรียลและไม่ลงบัญชีอัตโนมัติ การคืนทั้งใบอยู่ใน Phase 9 ห้ามรันการตรวจยอดตั้งต้นซ้ำบนฐานที่เคลื่อนไหวแล้ว

Run check_transfer(page, "LAB-P8") from verify_transfer.py on a fresh copy using an authenticated Playwright page. It first tries an unavailable warehouse and then saves a delivery and a receipt. In an Odoo shell from the repository root, run the following readback after the browser test.

~~~python
exec(open("verify_transfer.py", encoding="utf-8").read())
check_transfer_records(env)
~~~

The test intentionally leaves two drafts and two completed pickings in the copy. For sample SKU 01-INTL-CL-600, EX01 goes from 14 to 12 and EX02 from 0 to 3. Use a fresh copy to repeat the test.

<a id="returns"></a>
## Phase 9 | Returns and cancellations / คืนสินค้าและยกเลิก

Clone the database and filestore **after** the Phase 8 test into express_bridge_lab_p9. Upgrade express_desktop with the same addons path before starting the isolated server. Keep the Phase 8 permissions, single company, THB currency, manual inventory valuation and notification settings. Use the original DBF snapshot for verification.

~~~sh
python /path/to/odoo-bin -d express_bridge_lab_p9 -u express_desktop --stop-after-init --no-http
~~~

| Action / คำสั่ง | Stock / สต็อก | Document / เอกสาร |
| --- | --- | --- |
| Customer return / รับคืนจากลูกค้า | Back into the original warehouse / รับกลับคลังเดิม | Draft |
| Vendor return / คืนผู้จำหน่าย | Out of the original warehouse / จ่ายออกจากคลังเดิม | Draft |
| Cancel / ยกเลิกเอกสาร | Reverse only if still outstanding / ย้อนเฉพาะใบที่ยังไม่คืน | Cancelled |
| Cancel before transfer / ยกเลิกก่อนรับหรือจ่าย | No stock change / ไม่เปลี่ยนยอด | Cancelled |

Enter a reason and review all quantities before confirming. Only unposted local Desktop drafts qualify. A completed return stays linked to the original picking. A failed reversal rolls back the cancellation. This full-return action does not create a credit note. Use Phase 10 for partial quantities.

> ตรวจเลขใบ คลังเดิม และจำนวนก่อนยืนยัน กรอกเหตุผลทุกครั้ง คืนได้ทั้งใบเฉพาะเอกสารที่สร้างใน Desktop และยังไม่เคยลงบัญชี เมื่อคืนแล้วจะคืนซ้ำไม่ได้ หากคืนผู้ขายแล้วสินค้าไม่พอ ระบบจะไม่ยกเลิกเอกสาร ปุ่มคืนทั้งใบไม่ออกใบลดหนี้ หากต้องการคืนบางส่วนให้ใช้ขั้นตอน Phase 10

### Cost reconciliation / การตรวจต้นทุน

For a full reversal in this lab the target is the original transaction value. Odoo uses current average cost for an outgoing vendor return. When that differs from the original receipt, the addon uses the manual revaluation wizard for the difference and records the adjustment against the document. A nonzero difference without positive remaining company stock stops the operation. This is a lab policy for reversing test transfers.

> ตัวอย่าง EX02 รับเข้า 3 ชิ้น มูลค่า 9,720.00 บาท ขณะคืน Odoo ตัดตามต้นทุนเฉลี่ย 10,069.71 บาท ระบบจึงบันทึกการปรับมูลค่าสต็อกเพิ่ม 349.71 บาท โดยแยกจากใบคืนสินค้า ไม่สร้างรายการบัญชี การปรับนี้เป็นมูลค่าระดับบริษัท ส่วนจำนวนสินค้าตรวจแยกตามคลัง

Run check_returns(page) from verify_returns.py on the authenticated Phase 9 page with the LAB-P8 pair from the previous test. The browser check cancels the vendor bill with a return and returns the sale before cancelling it. From the repository root, use Odoo shell for the readback.

~~~python
exec(open("verify_returns.py", encoding="utf-8").read())
check_return_records(env)
~~~

The check compares 50 location balances against STLOC and product quantities and values against STMAS. It also checks the 17 imported drafts, linked return pickings, duplicate prevention and absence of posted entries. Use a fresh copy for each independent run.

<a id="credits"></a>
## Phase 10 | Partial returns and draft credits / คืนสินค้าและออกใบลดหนี้

Use a separate database and filestore copied from Phase 8 **before** the Phase 9 reversals. Upgrade express_desktop and launch the lab with the same permissions and isolated settings as Phase 8.

~~~sh
python /path/to/odoo-bin -d express_bridge_lab_p10 -u express_desktop --stop-after-init --no-http
~~~

ใช้สำเนาฐาน Phase 8 ที่ยังไม่ได้คืนสินค้า เปิดใบขายหรือใบซื้อที่เคลื่อนไหวสต็อกแล้ว กด **เลือกจำนวนคืน + ใบลดหนี้** กรอกจำนวนเฉพาะรายการที่ต้องการ ระบบแสดงยอดคืนแล้วและจำนวนที่เหลือให้ตรวจ ใส่เหตุผลแล้วกดยืนยัน

| Source / ใบเดิม | Selection / จำนวนคืน | Before VAT | VAT | Credit / ลดหนี้ | Net / คงเหลือ |
| --- | --- | ---: | ---: | ---: | ---: |
| LAB-P8-SALE | 1 of 2 · EX01 | 3,240.00 | 226.80 | 3,466.80 | 3,466.80 |
| LAB-P8-BILL | 1 of 3 · EX02 | 3,240.00 | 226.80 | 3,466.80 | 6,933.60 |
| LAB-P10-MULTI | Line 2 only · 1 of 2 | 2,850.00 | 199.50 | 3,049.50 | 19,313.50 |

Quantities and prices come from the original Desktop draft and its completed shipment. The server accepts only source line IDs and requested quantities for the return lines. It reuses the price, discount, unit and exclusive 7% tax. Each return creates a completed picking and a draft refund together. Inconsistent totals roll back both. The lab does not issue payments or post invoices. Inventory cost follows the original valuation layers, not the gross credit amount.

> ยอดลดหนี้ใช้ราคาหลังส่วนลดบวก VAT ส่วนมูลค่าสต็อกใช้ต้นทุนของรายการเดิม ตัวอย่างการคืนผู้ขายมีการปรับมูลค่าสต็อกเฉลี่ยเพิ่ม 118.39 บาทแยกจากใบลดหนี้ ยอดหน้าใบเดิมยังเท่าเดิม ตัวเลขหลังลดหนี้เป็นยอดเปรียบเทียบใน Desktop เท่านั้น ไม่มีการรับหรือจ่ายเงินจริง

Only previously transferred, unposted local drafts without an earlier full reversal qualify. Use quantities supported by the product unit, up to two decimal places. A rounding conflict stops the return for review. After issuing a draft credit, continue through the partial return action for the remaining lines. Editing or cancelling the credits outside Desktop is outside this workflow.

Run check_credits(page) from verify_credits.py once on a fresh Phase 10 browser session. It leaves three draft credits and their completed returns in the copy. Verify them from Odoo shell at the repository root.

~~~python
exec(open("verify_credits.py", encoding="utf-8").read())
check_credit_records(env)
~~~

The readback checks the source links, VAT, totals and 50 product/location quantities. It attempts excess, duplicate and stale requests, then returns every remaining quantity in a savepoint. It verifies the full totals and the original stock values before rolling back the extra test operations.

<a id="void-credit"></a>
## Phase 11 | Cancel a draft credit / ยกเลิกใบลดหนี้และย้อนสต็อก

Copy the Phase 10 database and its filestore after all three sample credits have been saved. Use express_bridge_lab_p11 and the same isolated settings, permissions and snapshot files. Upgrade the addon before opening the workspace.

~~~sh
python /path/to/odoo-bin -d express_bridge_lab_p11 -u express_desktop --stop-after-init --no-http
~~~

Select a draft under **ใบลดหนี้**. Click **ยกเลิกใบลดหนี้** and check the direction and warehouse. Enter a reason, then confirm. The action reverses the entire selected credit. Other active credits stay in effect. The cancellation, stock picking and AVCO adjustments are committed together. The original invoice remains a draft. No payments or journal postings are made.

> ใช้สำเนาฐาน Phase 10 ที่มีใบลดหนี้ร่างครบ 3 ใบพร้อม filestore เลือกใบที่ต้องการยกเลิก ตรวจทิศทาง จำนวนสินค้า และยอดรวมภาษี ใส่เหตุผลก่อนยืนยัน หากสต็อกพร้อมจ่ายไม่พอ ระบบจะหยุดและคงใบลดหนี้เดิมไว้ เมื่อสำเร็จให้ดูเลขใบย้อนในเมนูรายการยกเลิก การออกใบลดหนี้ใหม่ใช้เลขใหม่เสมอ

| Credit / ใบลดหนี้ | Stock reversal / ย้อนสต็อก | Credit incl. VAT / ยอดที่คืนกลับ | Source total / ยอดใบต้นทาง |
| --- | --- | ---: | ---: |
| CN-30-01 | EX01 · −1 · 02-GIGA-6VX7 | 3,049.50 | 22,363.00 |
| CN-23-01 | EX02 · +1 · 01-INTL-CL-600 | 3,466.80 | 10,400.40 |
| CN-22-01 | EX01 · −1 · 01-INTL-CL-600 | 3,466.80 | 6,933.60 |

This restores the balances just before the three credits, including the valid Phase 8 and Phase 10 deliveries and receipt. The original opening balance is a different checkpoint. Manual valuation adjustments are identified by the original picking, return and document reference. If those adjustments cannot be reconciled, review the transaction before retrying.

> มูลค่าสต็อกหลังยกเลิกเท่ากับ 403,121.24 บาท ซึ่งรวมผลจากการซื้อขายก่อนออกใบลดหนี้ไว้แล้ว ยอดเปรียบเทียบบน Desktop ไม่นับใบลดหนี้ที่ยกเลิก ส่วนเอกสารต้นทางยังเป็น Draft ไม่ใช่หลักฐานรับหรือจ่ายเงิน

### Repeat the checks / ทดสอบซ้ำ

1. In Odoo shell at the repository root, load verify_void.py and run check_blocked_void(env) before cancelling. The test rolls back a temporary reservation.
2. Call check_void_ui(page) on an authenticated Playwright page with the three sample credits. This saves the cancellations. The UI test uses the sample reference numbers above.
3. Run the checks below in a fresh Odoo shell. The reissue and out-of-order tests use savepoints and leave the cancelled records intact.

~~~python
exec(open("verify_void.py", encoding="utf-8").read())
check_void_records(env)
check_out_of_order(env)
~~~

<a id="planning"></a>
## Phase 12 | Draft payment planning / แผนรับ–จ่ายจากฉบับร่าง

Use a database and filestore copy of the completed Phase 11 lab named express_bridge_lab_p12. Restart Odoo with the updated express_desktop addon and open /odoo/express-desktop. The Phase 12 copy stays outside the write-enabled lab list. The two planning tabs require no payment journal.

> เปิด **แผนรับเงิน** เพื่อดูใบขายหรือ **แผนจ่ายเงิน** เพื่อดูใบซื้อ เอกสารเรียงตามวันครบกำหนด ฟิลเตอร์เทียบวันที่กับวันปัจจุบันของผู้ใช้ Odoo เลือกชื่อคู่ค้า ค้นหาเลขที่เอกสาร หรือเปิดดูต้นทางในอีกแท็บได้

| Sample / ชุดข้อมูล | Sales / รับจากใบขาย | Bills / จ่ายตามใบซื้อ |
| --- | ---: | ---: |
| Phase 10 · 3 active draft credits | 185,063.99 | 483,329.70 |
| Phase 12 · 3 cancelled credits | 191,580.29 | 486,796.50 |

The plan uses gross draft totals less linked draft credits in THB. It is a projection only. It does not use payment history or post entries. Filters restrict the summary to visible rows. **ล้างยอดจำลองทั้งแท็บ** clears all inputs in the current planning tab, including hidden rows. Switching tabs preserves inputs. Closing a tab or reloading the browser discards them.

> ลองค้นหา LAB-P8-SALE แล้วกรอก 1000.10 ในฐาน Phase 12 ยอดจำลองคงเหลือ 5,933.50 บาท หากกรอกเกินยอด ติดลบ หรือเกินสองตำแหน่ง ระบบเตือนและไม่นำค่าที่กรอกมาหัก ตัวเลขนี้ยังไม่ได้ตรวจสอบกับยอดชำระจริง

Run check_plan(page) from verify_plan.py in a fresh authenticated Playwright session on the Phase 12 copy. Use check_plan(page, active=True) on the Phase 10 sample to test active credits. The browser test covers filtering, overpayment, partial amounts, navigating to a document, independent tab state and reset.

<a id="draft-payments"></a>
## Phase 13 | Persistent draft payments / บันทึกใบรับ–จ่าย

Copy the Phase 12 database and filestore into express_bridge_lab_p13. Use the same isolated Odoo 18 configuration with the repository addons path. Install the optional addon and restart the lab.

~~~sh
python /path/to/odoo-bin -d express_bridge_lab_p13 -i express_payment_draft --stop-after-init --no-http
~~~

Use a Settings user with Billing access in the THB company. The addon enables creation in the Phase 13 and 14 labs. The earlier lab retains its preview. Choose a manual payment method on a cash or bank journal. Only visible rows with positive amounts are submitted. Confirm the date, partner, journal and allocations before saving.

> เข้าเมนูใบรับเงินสำหรับลูกค้า หรือใบจ่ายเงินสำหรับผู้จำหน่าย เลือกคู่ค้า กรอกจำนวนเงินในช่องครั้งนี้ได้หลายบิลต่อใบ กรองแล้วระบบจะรวมเฉพาะบิลที่แสดงในหน้าตรวจสอบ คอลัมน์ใน Draft คือยอดที่จัดสรรไว้ก่อนหน้า ยังไม่ใช่การชำระหนี้จริง

| Note / หมายเหตุ | Journal / สมุดรายวัน | Allocation / แบ่งยอด | THB |
| --- | --- | --- | ---: |
| P13-R1 | Bank | IV0000002 · 10,000.25 + IV0000005 · 2,000.00 | 12,000.25 |
| P13-R2 | Cash | IV0000002 · 15,679.75 | 15,679.75 |
| P13-P1 | Bank | HP0000001 · 18,000.00 + RR0000002 · 3,276.10 | 21,276.10 |
| P13-P2 | Cash | RR0000002 · 3,999.90 | 3,999.90 |

Open **ประวัติรับ–จ่าย** to search by note, partner, receipt/payment reference or source bill. Open a row to see each amount and follow the bill reference. The draft amounts are stored on account.payment and express.payment.allocation. Allocation records have no direct user ACL. The bridge limits both ends of the lookup to accessible records. Odoo may warn about the missing direct ACL at installation.

> ข้อมูลเก็บถาวรในฐานทดลอง เปิดดูได้หลังโหลดหน้าใหม่ ระบบกันการจัดสรรเกินยอดสุทธิหลังลดหนี้และกันคำขอซ้ำ ใบที่สร้างผ่านหน้าจอนี้คงสถานะ Draft ในฐาน Phase 13 ยังแก้ไขหรือยกเลิกไม่ได้ ดู Phase 14 สำหรับขั้นตอนดังกล่าว ไม่มีการผ่านรายการ กระทบยอดหนี้ หรือโอนเงินจริง

Run check_payments(page) from verify_payment.py once on a fresh authenticated Phase 13 Desktop session. It leaves four draft payments. For readback run the following in Odoo shell from the repository root. Additional save attempts are rolled back.

~~~python
exec(open("verify_payment.py", encoding="utf-8").read())
check_payment_records(env)
~~~

<a id="payment-revisions"></a>
## Phase 14 | Edit and cancel payment drafts / แก้ไขและยกเลิกใบรับ–จ่าย

Copy the completed Phase 13 database and filestore into express_bridge_lab_p14. Keep the same isolated Odoo settings and update both addons before restarting. Use the Settings and Billing permissions from Phase 13.

~~~sh
python /path/to/odoo-bin -d express_bridge_lab_p14 -u express_desktop,express_payment_draft --stop-after-init --no-http
~~~

Open **ประวัติรับ–จ่าย** and select a draft. Keep the original partner, direction and reference. Set a line to zero to remove it or allocate a positive amount to another bill for that partner. At least one positive allocation must remain after an edit. Each edit or cancellation requires a reason. An outdated form is rejected. Refresh and review the latest history before trying again.

> ระบบคำนวณเพดานต่อบิลจากยอดหลังลดหนี้ หักเฉพาะยอดที่ใบอื่นจองไว้ เมื่อยกเลิกแล้วใบจะยังอยู่ในประวัติพร้อมยอดเดิม แต่จะไม่จองยอดอีกและแก้ไขซ้ำไม่ได้ ยอดที่คืนคือยอดที่นำไปจัดสรรใหม่ได้ ไม่มีการคืนเงินจริงหรือกลับรายการบัญชี

| Bill / บิล | Available before / ก่อนแก้ | After edit / หลังแก้ | After cancellation / หลังยกเลิก |
| --- | ---: | ---: | ---: |
| IV0000002 | 0.00 | 2,000.25 | 10,000.25 |
| IV0000005 | 30,902.50 | 30,702.50 | 32,902.50 |
| HP0000001 | 35,928.00 | 38,928.00 | 53,928.00 |
| RR0000002 | 0.00 | 3,276.10 | 3,276.10 |
| HP0000002 | 14,637.60 | 13,436.85 | 14,637.60 |

RR0000002 was removed during the edit. Cancelling the voucher must not release that amount a second time. Other drafts still allocate 15,679.75 to IV0000002 and 3,999.90 to RR0000002. Expand each event to compare the payment date, journal, note and allocations. The history records the actor, timestamp and reason. No posted payment or journal entry is supported by this editor.

> ตัวอย่าง RR0000002 ถูกนำออกตอนแก้ไขแล้ว จึงไม่คืนยอดเพิ่มตอนยกเลิก เปิดประวัติแต่ละเหตุการณ์เพื่อดูว่าบิลใดเพิ่ม ลด หรือนำออก ค้นหาด้วยเลขบิลเดิมหรือเหตุผลได้ด้วย

Run check_revisions(page) from verify_revision.py once on the unchanged four-voucher sample. It edits and cancels RC-000002 and PV-000004, then reloads the browser to verify both histories. In an Odoo shell at the repository root run the readback below. Additional probes use savepoints.

~~~python
exec(open("verify_revision.py", encoding="utf-8").read())
check_revision_records(env)
~~~

<a id="posting"></a>
## Phase 15 · Post and reconcile / ลงบัญชีและกระทบยอด

Restore the Phase 14 fixture and filestore as express_bridge_lab_p15. Upgrade express_payment_draft and express_desktop. Serve this copy alone on localhost port 8086 with cron disabled. Use a system administrator with Accounting Manager access. The posting tab uses existing drafts and manual THB cash vouchers. Bank payments, foreign currency and installment schedules are outside this test.

เปิด **ลงบัญชี** ในฐานทดลอง เลือก Post ใบขายและใบซื้อก่อน แล้วตรวจยอดจัดสรรในหน้าต่างยืนยันของใบรับเงินและใบจ่ายเงิน กด **ยืนยันลงบัญชี** ทีละใบ ระบบบันทึกเงินสดโดยตรงและกระทบยอดบิลในธุรกรรมเดียวกัน

| Bill / บิล | Gross / รวม | Cash / ชำระ | Open / ค้าง |
| --- | ---: | ---: | ---: |
| IV0000002 | 25,680.00 | 15,679.75 | 10,000.25 |
| RR0000002 | 7,276.00 | 3,999.90 | 3,276.10 |

Debit and credit each total THB 52,635.65 across four entries. Cash increased by THB 11,679.85. The sample tax lines use income and expense accounts. Separate VAT account mapping remains unverified.

> เดบิตและเครดิตเท่ากันทั้งสี่รายการ บรรทัด VAT ขาย 1,680 บาทและ VAT ซื้อ 476 บาทยังใช้บัญชีรายได้และค่าใช้จ่ายตามชุดทดสอบ ต้องตรวจการแยกบัญชีภาษีก่อนใช้จริง

Run check_post(page) from verify_post.py on the authenticated Desktop fixture. This writes four entries. Verify in an Odoo shell from the repository root.

~~~python
exec(open("verify_post.py", encoding="utf-8").read())
check_post_records(env)
~~~

<a id="tax-reports"></a>
## Phase 16 · Tax accounts and reports / แยกบัญชีภาษีและตรวจรายงาน

Restore the Phase 15 fixture and filestore to express_bridge_lab_p16. Bind it to localhost port 8087 with cron disabled. Upgrade express_desktop and express_payment_draft. From the repository root run this once in the copy’s Odoo shell.

~~~python
exec(open("setup_tax_lab.py", encoding="utf-8").read())
setup_tax_lab(env)
env.cr.commit()
~~~

The setup maps both lab VAT taxes, updates 18 drafts and posts two dated corrections for the original VAT lines. Historical reports before the adjustment date retain the original classification. Run check_reports(page) from verify_reports.py in an authenticated Desktop session. It posts one invoice and one bill, records two manual withholding amounts, then compares the three views after reload.

> เลือกช่วงวันที่ในแต่ละแท็บได้อิสระ บัญชีแยกประเภทแสดงยอดยกมาและยอดสะสม งบทดลองแยกยอดเคลื่อนไหวออกจากยอดคงเหลือปลายงวด เลือก **ทุกงวด** เพื่อเทียบกับตารางนี้ รายการปรับปรุง VAT มีผลตั้งแต่วันที่บันทึก

| Account / บัญชี | Debit balance / เดบิต | Credit balance / เครดิต |
| --- | ---: | ---: |
| 131000 · Input VAT / ภาษีซื้อ | 2,282.00 | — |
| 251000 · Output VAT / ภาษีขาย | — | 2,450.00 |
| 131100 · WHT receivable / ภาษีถูกหัก | 330.00 | — |
| 251100 · WHT payable / ภาษีรอนำส่ง | — | 720.00 |

Manual withholding is one amount per open bill in this lab. It settles that portion against receivables or payables without a cash movement. The amounts are fixtures. There is no automatic rate selection, certificate generation or tax filing.

> จำนวนหักเป็นข้อมูลสมมติ กรอกได้ครั้งเดียวต่อบิล ไม่มีการจ่ายเงินสดจากปุ่มนี้ ตรวจครบ 10 รายการ ยอดเคลื่อนไหวฝั่งละ 95,217.65 บาท ยอดปลายงวดฝั่งละ 68,332.10 บาท

Verify posted lines, open balances and duplicate protection in Odoo shell.

~~~python
exec(open("verify_reports.py", encoding="utf-8").read())
check_accounts(env)
~~~

<a id="statements"></a>
## Phase 17 · Financial statements and tax exports / งบการเงินและภาษี

Clone the Phase 16 database and filestore to express_bridge_lab_p17. Upgrade express_desktop and express_payment_draft. Use port 8088 with cron off and the same administrator and accounting roles. PDF generation uses Windows Edge at C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe with a temporary browser profile. The server uses xlsxwriter and num2words. Run check_statements(page) from verify_statements.py in the authenticated lab with Playwright, openpyxl and pypdf. This checks five PDF and five XLSX downloads plus the January cutoff.

| Check / รายการ | Posted figures / ตัวเลขจากฐานทดลอง (THB) |
| --- | --- |
| Profit / กำไร | 35,000.00 − 32,600.00 = 2,400.00 |
| Assets / สินทรัพย์ | 33,332.10 liabilities + 2,400.00 equity = 35,732.10 |
| Purchases / ซื้อ | 32,600.00 + 2,282.00 VAT = 34,882.00 |
| Sales / ขาย | 35,000.00 + 2,450.00 VAT = 37,450.00 |

Financial reports use posting dates. The balance sheet includes unclosed earnings through the chosen date. January profit is 3,604.00 before the December VAT corrections. VAT registers use invoice dates and signed invoice amounts for the single-rate THB sample. Do not add the adjustment journals a second time.

> ใช้วันที่บัญชีสำหรับงบและวันที่เอกสารสำหรับรายงาน VAT เอกสารตัวอย่างใช้ภาษีอัตราเดียว เลขอ้างอิงนำเข้าและเลขประจำตัวผู้เสียภาษีต้องตรวจสอบก่อนใช้จริง

Only the outgoing withholding liability of 720.00 appears in the draft certificate. The 330.00 receivable belongs to the other direction. The lab does not infer the income type, payment date, amount paid or tax IDs from a withholding entry. Missing fields remain marked. Input is temporary and the draft has no issuance register or digital signature.

> ร่าง 50 ทวิแสดงข้อมูลตามรายการหักและพิมพ์ PDF สองฉบับ ใช้ตรวจข้อมูลในฐานทดลองเท่านั้น ตรวจรูปแบบและข้อมูลที่ต้องกรอกกับ [ตัวอย่างกรมสรรพากร](https://www.rd.go.th/fileadmin/tax_pdf/withhold/approve_wh3_081156.pdf) ก่อนพัฒนาระบบออกหนังสือรับรองจริง

<a id="register"></a>
## Phase 18 · Register and close / ทะเบียนและปิดงวด

Restore Phase 17 as express_bridge_lab_p18 with its filestore. Upgrade express_payment_draft and express_desktop. Use the same accounting administrator on port 8089. Run check_register(page) from verify_register.py with the original December 2026 fixture. It posts one extra THB 90 deduction, issues two numbered lab certificates and sets the company fiscal lock through January 31, 2026.

> ในหน้าลงบัญชี กรอกฐานเงินได้และอัตราเอง ระบบปัดเศษครึ่งขึ้นถึงสตางค์ ในหน้า 50 ทวิ เลือกยอดหักฝั่งจ่าย กรอกฐาน อัตรา ประเภทเงินได้ แบบ และวันที่จ่ายตรงกับรายการหัก ตรวจยอดก่อนออกเลข ข้อมูลทะเบียนเก็บเป็นสำเนา ณ วันออก เลขผู้เสียภาษีที่ขาดยังต้องตรวจสอบ

Use December 2026 for the register and PND summaries. The simulated categories and 3% rate exercise both paths. The lab does not infer taxpayer status. Compare THB 810 to account 251100. January PP30 uses invoice dates and the lab's single 7% rate. Output 2,450 less input 2,282 gives 168 before carryovers. These are review summaries with no electronic filing. See the Revenue Department's [withholding services](https://www.rd.go.th/62978.html) and [PP30 instructions](https://www.rd.go.th/fileadmin/tax_pdf/vat/2568/pp30_010968.pdf).

> ปิดงวดบัญชีใช้วันที่ล็อกสะสมของ Odoo ถึงสิ้นเดือนที่เลือก ตรวจยอดและจำนวน Draft ก่อนยืนยัน เอกสารร่างยังอยู่และ Desktop ป้องกันการผ่านรายการย้อนหลัง การล็อกนี้ไม่สร้างรายการปิดกำไรขาดทุน และผู้มีสิทธิ์จัดการวันที่ล็อกใน Odoo ยังเปลี่ยนการตั้งค่าได้

Run in Odoo shell from the repository root to check balances and rejection of backdated and duplicate requests.

~~~python
exec(open("verify_register.py", encoding="utf8").read())
check_register_records(env)
~~~
