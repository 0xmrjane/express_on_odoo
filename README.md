# Express on Odoo 18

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

Unit conversion, prices, tax IDs, balances, stock moves and invoices are outside this test. Review Odoo defaults before using any product. See [PLAN.md](PLAN.md) for the roadmap.
