# Phase 19 · Desktop approvals / ระบบอนุมัติ

Restore the Phase 18 database and filestore as `express_bridge_lab_p19`. Upgrade `express_desktop` and `express_payment_draft`. Run on localhost port 8090 with cron disabled. In Settings → Users, assign Express Desktop groups to internal users in the lab company.

| Group / บทบาท | Desktop access / สิทธิ์ |
| --- | --- |
| Requester | Submit a reason and request posting, tax changes or period changes / ส่งคำขอพร้อมเหตุผล |
| Approver | Approve or reject another user's request / ตรวจและตัดสินคำขอของผู้อื่น |
| Auditor | Inspect the queue, history and reports / ดูงานและประวัติแบบอ่านอย่างเดียว |

Use separate internal accounts without native accounting or administration rights for the three roles. These checks cover Express Desktop actions in Phase 19. Independent Odoo administration, direct accounting access and database maintenance remain outside the approval workflow. The dashboard shows the lab company's shared accounting data. The event log covers submitted requests and decisions, not every read or failed attempt.

## Walkthrough / วิธีใช้งาน

1. เลือก **ลงบัญชี → ขอ Post** ตรวจยอดแล้วกด **ส่งคำขอ** พร้อมเหตุผล สถานะยังเป็น Draft
2. ผู้อนุมัติเปิด **รออนุมัติ** ตรวจเอกสาร ยอด และผู้ขอ กดอนุมัติหรือปฏิเสธพร้อมเหตุผล ระบบทำรายการที่อนุมัติทันที หากข้อมูลเปลี่ยนให้ปฏิเสธแล้วส่งใหม่
3. ใน **50 ทวิ** เลือก **ขอออกแทน** เพื่อเก็บฉบับเดิมและออกเลขใหม่ด้วยรายละเอียดเดิม หากต้องแก้ไขข้อมูล ให้ขอยกเลิกก่อน เมื่ออนุมัติแล้วกรอกรายละเอียดใหม่และส่งคำขอออกเลขอีกครั้ง การยกเลิกใบรับรองไม่ย้อนรายการบัญชีภาษี
4. เปิด **ปิดงวดบัญชี** เพื่อขอเปิดเดือนล่าสุดที่ล็อก การอนุมัติเลื่อนวันล็อกของทั้งบริษัทไปวันสุดท้ายของเดือนก่อนหน้า ต้องขอปิดอีกครั้งหลังตรวจงานเสร็จ
5. เปิด **Audit Log** เพื่อดูเลขคำขอ เวลา UTC ผู้ทำรายการ เหตุผล และผลการตัดสิน กดอัปเดตเพื่อรับข้อมูลล่าสุด

## Reproduce / ทดสอบ

For a fresh December 2026 sample copy, create lab19_maker, lab19_checker and lab19_reader in the respective roles. Supply their passwords via the MAKER, CHECKER and READER environment variables locally. Run `python verify_approval.py` with Playwright and Edge. This changes the copy. Run the following readback from Odoo shell at the repository root.

~~~python
import verify_approval
verify_approval.check_review(env)
env.cr.rollback()
~~~

| Check / รายการ | Lab result / ผลทดสอบ |
| --- | --- |
| Decisions | 5 approved · 1 rejected · 12 events · 0 pending |
| Posted sales and purchases | THB 8,792.19 + 14,637.60 |
| Ledger | 13 entries · debit and credit each THB 118,737.44 |
| Replacement | WHT-000001 → WHT-000003 · WHT-000002 active · THB 810 total |
| Fiscal lock | 2026-01-31 → 2025-12-31 → 2026-01-31 |

Separate cancellation and corrected reissue use a rolled-back savepoint. Direct Desktop posting, duplicate requests, decision replay, self-approval and direct event access are rejected in the role checks. Tax forms remain lab samples.
