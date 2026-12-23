"""Run in an Odoo shell with express_payment_draft installed."""
from base64 import b64encode

from odoo.addons.express_payment_draft.treasury import parse_file
from odoo.exceptions import UserError


def read(text, profile=None):
    return parse_file("test.csv", b64encode(text.encode("utf-8-sig")), profile)


def verify():
    cases = [
        ("date,reference,amount\n2026-12-22,ABC,-123.45", None),
        ("Date/Time,Withdrawal (Debit),Deposit (Credit),Description\n22/12/2026 10:00,123.45,,ABC", None),
        ("วัน/เวลา (Date/Time),ยอดถอน (Withdrawal (Debit)),ยอดฝาก (Deposit (Credit))\n22/12/2569,123.45,-", None),
        ("Txn Date;Debit Amount;Credit Amount\n22.12.2026;123.45;0", None),
        ("วันที่\tถอนเงิน\tฝากเงิน\n22-12-26\t123.45\t-", {"year":"20"}),
        ("วันบัญชี,หัก,เพิ่ม\n22/12/69,123.45,", {"year":"25","day":"วันบัญชี","out":"หัก","in":"เพิ่ม"}),
        ("Posting Date,Debit,Credit\n2026-12-22,123.45,", None),
        ("วันที่ทำรายการ,เลขอ้างอิง,จำนวนเงิน\n22/12/2569,กข,-123.45", None),
    ]
    for data, profile in cases:
        row, = read(data, profile)
        assert row["day"] == "2026-12-22" and row["amount"] == -123.45 and row["ref"]
    assert read('Date,Amount\n22/12/2026,"1,234.56"')[0]["amount"] == 1234.56
    for bad in ("22/12/26,1,0","31/02/2026,1,0","22/12/2026,10,9","22/12/2026,0,0",
                "22/12/2026,-1,0","22/12/2026,5.555,0","22/12/2026,2,000,0"):
        try:
            read("Date,Debit,Credit\n" + bad)
        except UserError:
            continue
        raise AssertionError(bad)
    print("Statement parser: 9 valid and 7 invalid cases passed")


verify()
