# Express on Odoo 18 Community

[Desktop preview / ภาพหน้าจอ](#desktop) · [Quick start / เริ่มใช้งาน](#start) · [Lab guide / คู่มือทดสอบ](docs/lab.md) · [Roadmap / แผนพัฒนา](PLAN.md)

[ตรวจความครอบคลุม Express Demo](docs/features/README.md) · [รายการที่ยังขาดและรอทดสอบ](docs/features/gaps.md)

## Overview / ภาพรวม

**Express on Odoo** imports customers, vendors, products, draft invoices and opening stock from Express DBF snapshots into an isolated Odoo 18 database. The Thai desktop lets you check an invoice, look up stock in another tab and return to the same filtered list.

> **Express on Odoo** ช่วยให้ทดลองย้ายข้อมูลจาก Express เข้า Odoo ทีละส่วน เริ่มจากคู่ค้าและสินค้า แล้วตรวจยอดใบขาย ใบซื้อ และสต็อกแยกคลัง เปิดหลายแท็บเพื่อตรวจเอกสารเทียบกับสินค้าคงเหลือได้โดยไม่ต้องค้นหาใหม่

![Express Desktop showing draft totals, recent documents, warehouse balances and shortages](docs/images/overview.png)

*Odoo 18 interface with fictional example data · ภาพจากหน้าจอ Odoo 18 ใช้ข้อมูลสมมติเพื่อสาธิต*

<a id="desktop"></a>
## Screenshots / ภาพหน้าจอ

<details>
<summary><strong>01 · Review a draft invoice / ตรวจยอดใบขายก่อนลงบัญชี</strong></summary>

Open a document from the overview to compare line items, the untaxed amount, VAT and the final total.

> คลิกเลขเอกสารเพื่อดูรายการสินค้า ยอดก่อนภาษี VAT และยอดสุทธิในแท็บใหม่ โดยเอกสารยังอยู่ในสถานะร่าง

![Draft invoice with its product lines and VAT breakdown](docs/images/invoice.png)

</details>

<details>
<summary><strong>02 · Check stock by warehouse / ตรวจสินค้าคงเหลือแยกคลัง</strong></summary>

Choose a warehouse or show only negative quantities. The cost column shows the company average.

> เลือกคลังแล้วค้นหาสินค้า หรือเลือก **เฉพาะติดลบ** เพื่อดูรายการที่ควรตรวจสอบ จำนวนคงเหลือแยกตามคลัง ส่วนต้นทุนเฉลี่ยแสดงในระดับบริษัท

![Warehouse EX01 with product codes, on-hand quantities and average costs](docs/images/stock.png)

</details>

## Workflow / ขั้นตอนการทำงาน

| Step / ขั้นตอน | What happens in Odoo | ผลที่ตรวจสอบได้ |
| --- | --- | --- |
| 01 · [Master data](addons/express_bridge) | Match customers, vendors and products by source ID. | รันซ้ำแล้วไม่สร้างคู่ค้าหรือสินค้าซ้ำ |
| 02 · [Drafts](addons/express_bridge/invoices.py) | Compare invoice lines, discounts, VAT and totals. | หากยอดต่าง ระบบหยุดให้ตรวจโดยไม่เขียนทับเอกสาร |
| 03 · [Opening stock](addons/express_bridge_stock) | Load quantities and values once per warehouse. | เทียบยอดสินค้าและมูลค่ากับ Express รวมรายการติดลบ |
| 04 · [Desktop](addons/express_desktop) | Review records in tabs and edit lab drafts. | เปิดหลายแท็บ สร้างและแก้ไขเอกสารร่างในฐานทดลอง |

<a id="start"></a>
## Quick Start / เริ่มใช้งาน

> [!IMPORTANT]
> **Test database only.** The scripts commit records and complete opening stock moves. They leave invoices as drafts and use manual inventory valuation.
>
> **ใช้เฉพาะฐานทดสอบ** สคริปต์บันทึกข้อมูลและยืนยันการเคลื่อนไหวสต็อกตั้งต้นจริงในฐานนี้ ใบขายและใบซื้อยังเป็นฉบับร่าง และไม่มีการลงบัญชีสต็อกอัตโนมัติ

1. Add this repository’s [addons](addons) directory to the Odoo 18 addons path. Create an empty database named `express_bridge_lab` without demo data.
2. Follow the [lab guide](docs/lab.md) in order using a consistent local DBF snapshot. The sample files are excluded from Git.
3. Install `express_desktop` and open **Express Desktop** from the app menu as a Settings user.

> เพิ่มโฟลเดอร์ `addons` ใน `addons_path` สร้างฐานเปล่า `express_bridge_lab` โดยไม่โหลดข้อมูลสาธิต แล้วทำตาม[คู่มือทดสอบ](docs/lab.md) ทีละขั้น ใช้สำเนา DBF จากชุดเดียวกัน เมื่อติดตั้งครบแล้ว ให้เปิด **Express Desktop** ด้วยบัญชีที่มีสิทธิ์ Settings

## Draft editor / สร้างและแก้ไขใบขายและใบซื้อ

Open **ใบขาย** (customer invoices) or **ใบซื้อ** (vendor bills) and choose **+ สร้าง**. Select a partner, enter a reference and add products. Use **บันทึกฉบับร่าง** to save or **แก้ไขฉบับร่าง** to revise a draft. The reference stays fixed. Odoo calculates the final totals with the lab’s exclusive 7% VAT.

> เลือก **ใบขาย** หรือ **ใบซื้อ** แล้วกดปุ่มสร้าง กรอกเลขอ้างอิง เลือกคู่ค้าและสินค้า ใส่จำนวน ราคาต่อหน่วย และส่วนลดเป็นเปอร์เซ็นต์ จากนั้นกด **บันทึกฉบับร่าง** หากต้องการแก้ไข ให้เปิดเอกสารแล้วกด **แก้ไขฉบับร่าง** เลขอ้างอิงจะเปลี่ยนไม่ได้หลังบันทึก

> [!NOTE]
> Changes stay in Odoo. Editing an imported draft may stop the next reconciliation. For a walkthrough, create a fresh draft instead. [Phase 7 setup and tests](docs/lab.md#editor)
>
> การแก้ไขมีผลเฉพาะใน Odoo หากแก้ใบที่นำเข้าจาก Express ระบบอาจหยุดเมื่อตรวจเทียบครั้งต่อไป แนะนำให้สร้างใบใหม่เมื่อลองใช้งาน การบันทึกฉบับร่างไม่เปลี่ยนสต็อก

## Warehouse selection / จ่ายและรับสินค้า

Open a new Desktop draft and choose **จ่ายสินค้าออกจากคลัง** for a sale or **รับสินค้าเข้าคลัง** for a bill. Select EX01 or EX02 and confirm the full quantity once. The picking is completed immediately. The invoice stays in draft and the Desktop locks it against further edits.

> เปิดใบที่สร้างใหม่ใน Desktop เลือกจ่ายหรือรับสินค้า เลือกคลังแล้วตรวจจำนวนทุกบรรทัดก่อนยืนยัน ระบบจะเปลี่ยนสต็อกทันทีและแสดงเลขใบส่งหรือใบรับ เอกสารบัญชียังเป็น Draft ใบที่นำเข้าจาก Express ไม่มีปุ่มนี้เพื่อป้องกันการนับซ้ำกับยอดตั้งต้น

[Phase 8 lab walkthrough / คู่มือทดลองแยกคลัง](docs/lab.md#warehouse)

## Returns & cancellations / คืนสินค้าและยกเลิกเอกสาร

Open a Desktop draft to return the full shipment to its original warehouse or send the receipt back to the supplier. **Return** keeps the invoice in draft. **Cancel** reverses any outstanding transfer first, then moves the document to the cancellation history. Both actions require a reason.

> เลือก **รับคืนจากลูกค้า** หรือ **คืนผู้จำหน่าย** เพื่อย้อนสินค้าทั้งใบโดยคงเอกสารเป็น Draft หากเลือก **ยกเลิกเอกสาร** ระบบจะย้อนเฉพาะรายการที่ยังไม่ได้คืน แล้วเก็บเอกสารพร้อมเหตุผลและเลขใบคืนไว้ในเมนู **รายการยกเลิก** หากยังไม่เคยรับหรือจ่ายสินค้า การยกเลิกจะไม่เปลี่ยนสต็อก

[Phase 9 reconciliation / ตรวจสอบยอดหลังคืนสินค้า](docs/lab.md#returns)

## Partial returns & draft credits / คืนบางส่วนและออกใบลดหนี้

Choose **เลือกจำนวนคืน + ใบลดหนี้** on a transferred Desktop draft. Enter quantities only on the lines being returned. Confirming moves stock immediately and creates a linked customer or vendor credit note in Draft. No payment or journal posting is made.

> เปิดใบที่จ่ายหรือรับสินค้าแล้ว เลือก **เลือกจำนวนคืน + ใบลดหนี้** ใส่จำนวนที่ต้องการคืน เว้นบรรทัดอื่นไว้ที่ 0 ระบุเหตุผลแล้วตรวจยอดก่อนยืนยัน ดูใบลดหนี้ได้จากเมนู **ใบลดหนี้** หรือจากใบต้นทาง ซึ่งแสดงยอดลดหนี้สะสมและยอดหลังลดหนี้

The original draft keeps its face value. While any credit remains active, use the same action for remaining quantities. The older full-return and cancellation buttons are disabled on that document.

> ยอดหน้าใบเดิมไม่เปลี่ยน ระหว่างที่ยังมีใบลดหนี้ที่ใช้งานอยู่ ให้คืนส่วนที่เหลือผ่านปุ่มเดิม ระบบปิดการย้อนทั้งใบและการยกเลิกเพื่อป้องกันคืนซ้ำ

[Phase 10 examples and checks / ตัวอย่างและวิธีตรวจยอด](docs/lab.md#credits)

## Cancel a draft credit / ยกเลิกใบลดหนี้

Open **ใบลดหนี้**, select a Desktop credit and choose **ยกเลิกใบลดหนี้**. Review the warehouse, quantities and amount, then enter the reason. The original invoice stays in draft. The cancellation history keeps the original return and the new counter-transfer.

> ใบลดหนี้ฝั่งขายจะจ่ายสินค้าออกจากคลังที่เคยรับคืน ส่วนฝั่งซื้อจะรับสินค้ากลับเข้าคลังเดิม เมื่อยืนยันแล้ว ยอดที่หักไว้จะกลับเข้าใบต้นทางและคืนสิทธิ์การคืนสินค้าเฉพาะจำนวนในใบที่ยกเลิก ดูเหตุผลและเลขใบย้อนสต็อกได้ใน **รายการยกเลิก**

[Phase 11 checks / ตรวจยอดหลังยกเลิกใบลดหนี้](docs/lab.md#void-credit)

## Draft payment planning / จำลองแผนรับและจ่ายเงิน

Open **แผนรับเงิน** or **แผนจ่ายเงิน** to review draft amounts by partner and due date. Only active draft credits linked to each invoice reduce its projected amount. Enter a partial amount to preview the remainder, or click the reference to inspect the source in another tab.

> เลือกคู่ค้าและกำหนดชำระ แล้วกรอกยอดที่ต้องการลองรับหรือจ่าย ตารางสรุปเฉพาะแถวที่แสดงและไม่รวมค่าที่กรอกผิด ยอดจำลองแยกตามแท็บและหายเมื่อปิดแท็บหรือโหลดหน้าเว็บใหม่ ไม่มีการสร้างรายการชำระเงิน

These figures describe drafts only. They do not show posted receivables, payables or payment history. [Phase 12 lab checks / วิธีตรวจยอด](docs/lab.md#planning)

## Draft receipts & payments / ใบรับเงินและใบจ่ายเงินฉบับร่าง

The optional [express_payment_draft](addons/express_payment_draft) addon saves native Odoo payment drafts in the Phase 13 lab. Allocate one payment across several bills from a single partner, or split one bill across several payments. Search the history by payment number, source reference, partner or note.

> เลือก **ใบรับเงิน** หรือ **ใบจ่ายเงิน** กรอกยอดที่ต้องการจัดสรรให้บิลของคู่ค้ารายเดียวกัน ตรวจรายการและเลือกสมุดรายวันเงินสดหรือธนาคาร แล้วกด **บันทึกฉบับร่าง** เปิด **ประวัติรับ–จ่าย** เพื่อดูยอดแยกรายบิลและกลับไปดูเอกสารต้นทาง

Saved amounts reduce the amount available for another draft. They do not settle invoices, move money or create journal entries. [Setup and sample allocations / การติดตั้งและตัวอย่าง](docs/lab.md#draft-payments)

## Edit or cancel payment drafts / แก้ไขและยกเลิกใบรับ–จ่าย

In the Phase 14 lab, open **ประวัติรับ–จ่าย** and select a draft. Change the date, manual journal, note or bill amounts for the same partner. A cancellation releases only that voucher’s allocations. Its original reference, amounts and revision history remain visible.

> เปิด **ประวัติรับ–จ่าย** เลือกใบที่ยังเป็น Draft แล้วกด **แก้ไขฉบับร่าง** หรือ **ยกเลิกใบรับ–จ่าย** ใส่เหตุผลก่อนยืนยัน ดูยอดก่อนและหลังแยกรายบิล พร้อมผู้ดำเนินการและเวลาได้ที่ **ประวัติการแก้ไข**

[Phase 14 examples and checks / ตัวอย่างการคืนยอดและวิธีทดสอบ](docs/lab.md#payment-revisions)

## Phase 15 · Journal posting / ลงบัญชี

Open **ลงบัญชี** in the Phase 15 lab. Post the invoice or bill first, then confirm the matching cash voucher. The tab shows the Odoo entry number and remaining balance after refresh.

> เลือก **ลงบัญชี** ตรวจคู่ค้า ยอดเงิน และสมุดรายวันก่อนกดยืนยัน ระบบจะตัดชำระตามยอดที่จัดสรรไว้ในใบรับหรือจ่ายเงินสด ดูเลขรายการบัญชีและยอดค้างได้ในแท็บเดิม

[Journal checks and tax mapping limits / วิธีตรวจยอดและข้อจำกัดบัญชีภาษี](docs/lab.md#posting)

## Phase 16 · Tax accounts and reports / บัญชีภาษีและรายงาน

Open **สมุดรายวัน** to trace posted entries. Select an account in **บัญชีแยกประเภท** to check its opening and running balances. Compare period activity and closing balances in **งบทดลอง**.

> เปิด **ลงบัญชี** แล้วเลือก **หัก ณ ที่จ่าย** ที่บิลค้างชำระ กรอกจำนวนตามเอกสารหนึ่งครั้งต่อบิล ระบบแยกยอดถูกหักและยอดรอนำส่ง พร้อมลดลูกหนี้หรือเจ้าหนี้ตามจำนวนที่บันทึก

[Phase 16 account mapping and checks / ผังบัญชีและวิธีตรวจรายงาน](docs/lab.md#tax-reports)

## Phase 17 · Statements and exports / งบการเงินและส่งออก

| Desktop / เมนู | Lab check / ยอดทดสอบ (THB) |
| --- | ---: |
| Profit and loss · งบกำไรขาดทุน | 2,400.00 |
| Financial position · งบแสดงฐานะการเงิน | 35,732.10 |
| Input VAT · ภาษีซื้อ | 2,282.00 |
| Output VAT · ภาษีขาย | 2,450.00 |
| Withholding certificate draft · ร่าง 50 ทวิ | 720.00 |

Select dates, preview and download **PDF** or **Excel** from each report. Certificate details stay in the current tab until refresh. The two-copy PDF is a lab draft.

> เลือกช่วงวันที่แล้วกด **แสดงรายงาน** หรือส่งออกได้ทันที สำหรับ **50 ทวิ** เลือกรายการที่บริษัทหักผู้รับเงิน กรอกข้อมูลเพิ่มเติมก่อนส่งออก ข้อมูลที่กรอกจะหายเมื่อรีเฟรชหรือเปลี่ยนรายการ

[Phase 17 setup and checks / วิธีทดสอบและข้อจำกัด](docs/lab.md#statements)

## Phase 18 · Withholding register and month close / ทะเบียนภาษีและปิดงวด

Open **ลงบัญชี** to calculate withholding from a base and rate. In **50 ทวิ**, select the posted deduction, verify the payment date and classification, then issue a numbered lab record. Use **ทะเบียน 50 ทวิ** to review both forms by month.

> เลือกเดือนใน ภ.ง.ด.3 ภ.ง.ด.53 หรือ ภ.พ.30 แล้วกดแสดงรายงาน ข้อมูลทดสอบใช้ฐานเงินได้และประเภทแบบสมมติ ห้ามนำไปยื่นจริง

| December 2026 / ธันวาคม 2569 | Base / ฐาน | Tax / ภาษี |
| --- | ---: | ---: |
| WHT-000001 · ภ.ง.ด.3 | 24,000.00 | 720.00 |
| WHT-000002 · ภ.ง.ด.53 | 3,000.00 | 90.00 |

[Period lock and test instructions / วิธีปิดงวดและตรวจยอด](docs/lab.md#register)

## Phase 19 · Approval dashboard / งานรออนุมัติ

**Requester → Approver → Audit Log** · A separate reviewer approves or rejects the request. Approval executes the action in the same transaction.

> ผู้ขอส่งเอกสารจากเมนูลงบัญชี ผู้อนุมัติตรวจยอดใน **รออนุมัติ** ผู้ตรวจสอบดูเหตุผลและผลย้อนหลังใน **Audit Log** ใช้ขั้นตอนเดียวกันสำหรับออกใบแทน 50 ทวิและเปิดงวดล่าสุด

[Role setup and lab results / กำหนดสิทธิ์และผลทดสอบ](docs/phase19.md)

## Phase 20 · Cash and banks / เงินสดและธนาคาร

ใน Express Desktop ผู้ขอทำรายการเงินสดย่อย รับชำระ จ่ายชำระ หรือโอนระหว่างธนาคาร ผู้อนุมัติตรวจรายการก่อนลงบัญชีและกระทบยอด ดูยอดตามช่วงวันที่ได้ใน **กระแสเงินสด**

[Statement format and lab results / รูปแบบไฟล์และผลทดสอบ](docs/phase20.md)

## Phase 21 · Thai bank statements / ตรวจคู่และแก้ไขรายการ

เลือกธนาคารและตั้งชื่อคอลัมน์ตามไฟล์ CSV/XLSX ใน **กระทบยอดธนาคาร** ตรวจคู่ที่ยอดตรงแต่วันหรือเลขอ้างอิงต่างกัน และส่งแก้ไขรายการค้างผ่านผู้อนุมัติ

[รูปแบบไฟล์ วิธีตรวจคู่ ข้อจำกัด และผลทดสอบ](docs/phase21.md)

## Phase 22 · Group matching and reversal / จับคู่กลุ่มและย้อนกระทบยอด

ใน **กระทบยอดธนาคาร** เลือกหลายรายการฝั่ง Statement หรือฝั่งบัญชี ตรวจผลต่าง แล้วส่งให้ผู้อนุมัติอีกคนตรวจสอบ ย้อนทั้งกลุ่มเพื่อเปิดรายการให้จับคู่ใหม่ได้ พร้อมเลขเอกสารใน Audit Log

[วิธีใช้ เงื่อนไขการย้อน และผลทดสอบ](docs/phase22.md)

## Phase 23 · Many-to-many reconciliation / จับคู่หลายต่อหลายและย้อนบางส่วน

เลือกได้หลายแถวทั้งฝั่ง Statement และฝั่งบัญชี ส่งย้อนเฉพาะชุดที่ยอดตรงกัน และตรวจเอกสารที่ย้อนกับเอกสารที่คงไว้ผ่านหน้ารออนุมัติและ Audit Log

[วิธีใช้ ขอบเขต และผลทดสอบ Phase 23](docs/phase23.md)

## Bank reconciliation · แบ่งยอดและย้อนตามจำนวนเงิน

เปิด **กระทบยอดธนาคาร** เพื่อแบ่งแถวที่ยังเปิดอยู่ หรือย้อนบางส่วนในแถวที่จับคู่แล้ว เช่น เปิดใหม่ 300 บาทจาก 1,000 บาท คงยอด 700 บาทในเอกสารเดิม ทุกคำขอผ่านผู้อนุมัติอีกคนและตรวจย้อนหลังได้ใน Audit Log

[วิธีทำงาน ตัวอย่าง และผลทดสอบ](docs/bank-amounts.md)

## Bank fees and interest · ค่าธรรมเนียมและดอกเบี้ย

เลือก Statement และรายการบัญชีใน **กระทบยอดธนาคาร** ระบุประเภทส่วนต่างแล้วส่งผู้อนุมัติ ระบบลงบัญชีส่วนต่าง ปิดบัญชีพัก และบันทึกเลขเอกสารใน Audit Log เมื่ออนุมัติ

[วิธีใช้ ผังบัญชีทดลอง และผลทดสอบ](docs/bank-adjustments.md)

## Adjusted groups · กระทบยอดหลายต่อหลายพร้อมส่วนต่าง

เลือกหลายแถวทั้งฝั่ง Statement และบัญชี ระบุค่าธรรมเนียม ดอกเบี้ยรับ และดอกเบี้ยจ่ายรวมกันได้ เมื่อย้อนบางส่วน ให้ระบุยอดรายแถวและส่วนต่างแต่ละประเภทที่จะย้อน ผู้อนุมัติเห็นทั้งยอดที่เปิดใหม่และยอดที่คงไว้

[วิธีใช้ ตัวอย่างการย้อน และผลทดสอบ](docs/adjusted-groups.md)

## Overdraft limits · วงเงินเบิกเกินบัญชีรายธนาคาร

เปิด **เงินสดและธนาคาร** เพื่อดูวงเงิน OD ยอดที่กันไว้ และยอดพร้อมใช้ ผู้ขอส่งปรับวงเงินให้ผู้อนุมัติอีกคนตรวจ ระบบตรวจซ้ำก่อนจ่ายหรือโอนและบันทึกผลใน Audit Log

[วิธีตั้งวงเงิน สูตรคำนวณ และผลทดสอบ](docs/overdraft.md)

## OD alerts and daily history · เกณฑ์เตือนและรายงาน OD รายวัน

ใน **เงินสดและธนาคาร** ตั้งเกณฑ์เตือนแยกตามบัญชีผ่านผู้อนุมัติอีกคน และเปิดรายงานเพื่อตรวจยอดใช้ OD สูงสุดและจำนวนวันที่เกินวงเงิน

[การตั้งเกณฑ์และวิธีอ่านรายงาน](docs/od-history.md)

รายงาน OD รายวันแยกยอดรออนุมัติและรอกระทบยอด พร้อมแสดงยอดพร้อมใช้จริง ณ สิ้นวัน
รายงานรุ่นล่าสุดใช้เวลาลงบัญชีจริงและกดวันที่เพื่อดูรายละเอียดเงินกันไว้ได้
ตรวจสอบใบสำคัญที่มีเครื่องหมาย * และขอแก้เวลาผ่านผู้อนุมัติพร้อม Audit Log ได้
[วิธีอ่านยอดพร้อมใช้และผลทดสอบ](docs/od-reservations.md)

## ใบเสนอราคา ใบสั่งขาย และใบสั่งซื้อ

ฐานทดลอง `express_bridge_lab_p33` ติดตั้งโมดูล `express_orders` ซึ่งใช้ sale_stock และ purchase_stock ของ Odoo 18 พร้อมโมดูลเดิมทั้งสี่ เปิด Express Desktop แล้วเลือกประเภทเอกสารจากเมนูด้านซ้าย

1. ผู้ขอเลือกคู่ค้าจากทะเบียนและคลัง EX01 หรือ EX02 ระบุวันสิ้นสุดใบเสนอราคาหรือวันกำหนดรับสินค้า เพิ่มสินค้า จำนวน ราคาต่อหน่วย และส่วนลดต่อบรรทัด ใช้เงินบาทและ VAT แยกนอก 7% ตามข้อมูลทดลอง ถ้าไม่มีตารางราคาเงินบาทของบริษัท ระบบสร้าง Express THB ให้โดยไม่เปลี่ยนตารางราคาเดิม
2. บันทึกร่างแล้วกดเลขเอกสารเพื่อดูรายการและตรวจยอด แก้ไขหรือยกเลิกร่างได้ก่อนส่งอนุมัติ เมื่อส่งแล้วเอกสารจะถูกล็อกใน Desktop จนกว่าจะมีผลพิจารณา
3. ผู้อนุมัติอีกคนเปิด **รออนุมัติ** ตรวจสินค้า คลังและยอด แล้วอนุมัติหรือปฏิเสธพร้อมเหตุผล ตรวจผลใน Audit Log หากปฏิเสธ ผู้ขอแก้ร่างแล้วส่งใหม่ได้
4. ใบเสนอราคาที่อนุมัติย้ายไปเมนูใบสั่งขายเลขเดิม หรือสร้างใบสั่งขายโดยตรงได้ ใบสั่งขายที่ยืนยันสร้างงานส่งสินค้า ส่วนใบสั่งซื้อสร้างงานรับสินค้าตามประเภทสินค้าและเส้นทางคลังของ Odoo ตรวจเลขงานในคอลัมน์สถานะ การยืนยันอาจจองสินค้าแต่ยังไม่ตรวจรับหรือส่งของจริง และไม่ออกใบแจ้งหนี้อัตโนมัติ

[ทดสอบหน้าจอ](verify_orders_ui.py) บนสำเนาฐานทดลองด้วยตัวแปร MAKER และ CHECKER สคริปต์สร้างเอกสารจริงในฐานทดลองและอนุมัติผ่าน Edge ส่วน [ทดสอบกฎเอกสาร](verify_orders.py) เรียก check(env) ใน Odoo shell และ rollback เมื่อจบ

## Testing / ผลทดสอบ

The table summarizes the original lab run. The screenshots above use a separate fictional dataset.

> ผลด้านล่างมาจากการทดสอบในฐานแยก ภาพประกอบใช้ข้อมูลสมมติอีกชุดหนึ่ง

| Check / รายการ | Lab result / ผลทดสอบ | Script |
| --- | --- | --- |
| Master data / ข้อมูลหลัก | 8 customers · 4 vendors · 31 products | [verify_lab.py](verify_lab.py) |
| Draft reconciliation / กระทบยอดเอกสาร | 10 ใบขาย · 7 ใบซื้อ · ผลต่าง 0.00 บาท | [verify_drafts.py](verify_drafts.py) |
| Opening stock / สต็อกตั้งต้น | 25 รหัส × 2 คลัง · ตรงกัน 50 รายการ | [verify_stock.py](verify_stock.py) |
| Desktop / หน้าจอ | 7 เมนู · เปิดและปิดแท็บ · คงตัวกรอง | [verify_desktop.py](verify_desktop.py) |
| Draft editor / ฟอร์มเอกสาร | สร้าง แก้ไข เพิ่มสินค้า และยกเลิกการแก้ไขทั้งใบขายและใบซื้อ | [verify_editor.py](verify_editor.py) |
| Warehouse selection / เลือกคลัง | EX01 จ่าย 2 · EX02 รับ 3 · ไม่ลงบัญชี | [verify_transfer.py](verify_transfer.py) |
| Returns / คืนสินค้า | ยอดตรง 50 คู่สินค้า–คลัง · ไม่มีรายการบัญชีที่ผ่านรายการ | [verify_returns.py](verify_returns.py) |
| Partial returns / คืนบางส่วน | ใบลดหนี้ร่าง 3 ใบ · ตรวจยอดรายบรรทัดและคงเหลือ 50 คู่ | [verify_credits.py](verify_credits.py) |
| Credit cancellation / ยกเลิกใบลดหนี้ | ย้อน 3 ใบ · ตรวจ 50 คู่สินค้าและคลัง · ทดสอบออกใหม่สลับลำดับ | [verify_void.py](verify_void.py) |
| Draft planning / แผนรับ–จ่าย | ตรวจเอกสาร 20 ใบ ทั้งก่อนและหลังยกเลิกใบลดหนี้ | [verify_plan.py](verify_plan.py) |
| Payment drafts / ใบรับ–จ่าย | 4 Draft · 6 รายการจัดสรร · เปิดประวัติหลังโหลดหน้าใหม่ | [verify_payment.py](verify_payment.py) |
| Voucher revisions / แก้ไขและคืนยอด | แก้ไขและยกเลิก 2 ใบ · 4 เหตุการณ์ · ตรวจยอดหลังโหลดใหม่ | [verify_revision.py](verify_revision.py) |
| Journal posting / ลงบัญชี | 4 รายการ · กระทบยอดลูกหนี้และเจ้าหนี้แล้ว · ผลต่างเดบิตเครดิต 0.00 บาท | [verify_post.py](verify_post.py) |
| Tax reports / รายงานภาษีและบัญชี | ตรวจ 10 รายการ 9 บัญชี · งบทดลองสมดุล | [verify_reports.py](verify_reports.py) |
| Statements / งบและภาษี | 5 หน้ารายงาน · ตรวจไฟล์ PDF และ Excel รวม 10 ไฟล์ | [verify_statements.py](verify_statements.py) |
| Register / ทะเบียนภาษี | 2 ใบ · 810 บาท · ล็อกร่าง 5 ใบ | [verify_register.py](verify_register.py) |

## Known Limitations / ข้อจำกัดปัจจุบัน

The lab assumes one company and a specific sample dataset. Only master data supports scheduled imports, disabled by default. Desktop refresh reads Odoo. Opening stock is a one-time load, and later transfers are outside the reconciliation.

> ระบบทดสอบรองรับบริษัทเดียวและตรวจตามชุดข้อมูลตัวอย่าง งานตามเวลาครอบคลุมเฉพาะข้อมูลหลักและปิดไว้เมื่อเริ่มต้น ปุ่มอัปเดตบนหน้าจออ่านข้อมูลจาก Odoo เท่านั้น การตรวจสต็อกครอบคลุมยอดตั้งต้น ยังไม่รวมการโอนย้ายภายหลัง

## License / สัญญาอนุญาต

All five Odoo addons declare **LGPL-3** in their manifests.

> โมดูล Odoo ทั้งห้าตัวระบุสัญญาอนุญาต **LGPL-3** ในไฟล์ manifest
