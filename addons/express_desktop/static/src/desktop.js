/** @odoo-module **/
import { planRows, creditCents } from "./planner";
import { Component, useState, onWillStart } from "@odoo/owl";
import { registry } from "@web/core/registry";
import { useService } from "@web/core/utils/hooks";

class Desktop extends Component {
    static template = "express_desktop.Workspace";
    static props = ["*"];
    setup() {
        this.orm = useService("orm");
        this.menu = {
            home: ["ภาพรวม", "th-large"], sales: ["ใบขาย", "file-text-o"],
            bills: ["ใบซื้อ", "shopping-cart"], stock: ["สต็อกแยกคลัง", "cubes"],
            products: ["สินค้า", "cube"], customers: ["ลูกค้า", "users"], vendors: ["ผู้จำหน่าย", "truck"],
            credits: ["ใบลดหนี้", "file-o"],
            incoming: ["แผนรับเงิน", "arrow-circle-down"], outgoing: ["แผนจ่ายเงิน", "arrow-circle-up"],
            cancelled: ["รายการยกเลิก", "ban"],
        };
        this.periods = {late:"เลยกำหนด", today:"วันนี้", future:"ยังไม่ถึงกำหนด", missing:"ไม่ระบุ"};
        this.labels = {code:"รหัส", name:"ชื่อ", date:"วันที่", amount:"ยอดสุทธิ", base:"ก่อนภาษี",
            tax:"VAT", qty:"คงเหลือ", cost:"ต้นทุนเฉลี่ยบริษัท", loc:"คลัง", phone:"โทรศัพท์", address:"ที่อยู่"};
        this.state = useState({data:{}, tabs:[], active:"", busy:false, compact:false});
        this.open("home");
        onWillStart(() => this.reload());
    }
    edit(row) {
        const kind = this.tab.kind;
        this.state.form = row ? JSON.parse(JSON.stringify({...row, kind})) : {
            kind, code:"", date:this.state.data.today, due:"", partner:"", lines:[],
        };
        if (!row) this.addLine();
        this.state.error = "";
    }
    addLine() {
        this.state.form.lines.push({product:"", qty:1, price:0, discount:0});
    }
    get estimate() {
        return this.state.form.lines.reduce((sum,l) =>
            sum + Math.round(l.qty*l.price*(100-l.discount))/100, 0);
    }
    creditSum(doc) {
        return creditCents(this.state.data, doc) / 100;
    }
    get planning() { return ["incoming","outgoing"].includes(this.tab.kind); }
    get plan() {
        const rows = planRows(this.state.data, this.tab);
        const totals = ["credit","net","applied","left"].map(key =>
            this.money(rows.reduce((sum,r) => sum + r[key], 0) / 100));
        const partners = new Set(rows.filter(r=>r.applied>0).map(r=>r.doc.partner));
        return {rows, totals, mixed:partners.size>1, ready:partners.size===1 && !rows.some(r=>r.invalid)};
    }
    get parties() {
        const docs = this.state.data[this.tab.kind === "incoming" ? "sales" : "bills"];
        return Array.from(new Map(docs.map(d => [d.partner, d.name])), ([id,name]) => ({id,name}));
    }
    startRevision(v, operation) {
        const kind = v.direction === "inbound" ? "sales" : "bills";
        const rows = this.state.data[kind].filter(d => d.partner === v.partner).map(doc => {
            const old = v.allocations.find(a => a.id === doc.id)?.amount || 0;
            const available = Math.round(doc.amount*100) - creditCents(this.state.data, doc)
                - Math.round((doc.reserved || 0)*100) + Math.round(old*100);
            return {doc, old, available, input:operation === "cancel" ? "0" : String(old)};
        }).filter(r => r.old || (operation === "edit" && r.available > 0));
        this.state.error = "";
        this.state.revision = {v, operation, rows, reason:"", day:v.date, note:v.note, method:String(v.method)};
    }
    get revisedTotal() {
        return this.state.revision.rows.reduce((s,r) => s + Math.round(Number(r.input)*100), 0);
    }
    historyLines(event) {
        const rows = new Map();
        for (const key of ["before","after"]) {
            for (const line of event[key].lines) {
                if (!rows.has(line.id)) rows.set(line.id, {id:line.id, code:line.code, before:0, after:0});
                rows.get(line.id)[key] = line.amount;
            }
        }
        return [...rows.values()];
    }
    async saveRevision() {
        if (this.state.busy) return;
        const f = this.state.revision;
        const allocations = f.rows.filter(r => Number(r.input)>0).map(r => ({
            id:r.doc.id, cents:Math.round(Number(r.input)*100), available:r.available, version:r.doc.version,
        }));
        this.state.busy = true;
        this.state.error = "";
        try {
            await this.orm.call("express.bridge", "desktop_revise_payment", [
                f.v.id, f.v.version, f.operation, f.reason,
                {allocations, day:f.day, method:Number(f.method), note:f.note},
            ]);
            this.state.revision = null;
            await this.reload();
        } catch (e) {
            if (!this.state.revision) throw e;
            this.state.error = e.data?.message || e.message;
        } finally { this.state.busy = false; }
    }
    prepareVoucher() {
        const tab = this.tab;
        const rows = this.plan.rows.filter(r => r.applied > 0);
        const direction = tab.kind === "incoming" ? "inbound" : "outbound";
        this.state.error = "";
        this.state.voucher = {
            rows, direction, day:this.state.data.today, note:"", method:"",
            token:crypto.randomUUID(), total:rows.reduce((n,r)=>n+r.applied,0),
        };
    }
    async saveVoucher() {
        if (this.state.busy) return;
        const v = this.state.voucher;
        this.state.error = "";
        this.state.busy = true;
        try {
            const parts = v.rows.map(r => ({
                id:r.doc.id, cents:r.applied, available:r.net, version:r.doc.version,
            }));
            const id = await this.orm.call("express.bridge", "desktop_payment",
                [v.token, v.direction, Number(v.method), v.day, v.note, parts]);
            for (const r of v.rows) delete this.tab.plan[r.doc.id];
            this.state.voucher = null;
            await this.reload();
            const row = this.state.data.vouchers.find(p => p.id === id);
            if (row) this.open("vouchers", row);
        } catch (e) {
            if (!this.state.voucher) throw e;
            this.state.error = e.data?.message || e.message;
        } finally { this.state.busy = false; }
    }
    clearPlan() { this.tab.plan = {}; }
    async voidCredit() {
        if (this.state.busy) return;
        const {doc, reason} = this.state.voidCredit;
        this.state.busy = true;
        this.state.error = "";
        try {
            await this.orm.call("express.bridge", "desktop_void_credit", [doc.id, doc.version, reason]);
            this.state.voidCredit = null;
            await this.reload();
            const old = this.state.tabs.find(t => t.kind === "credits" && t.id === doc.id);
            if (old) this.close(old);
            const entry = this.state.data.cancelled.find(r => r.id === doc.id);
            if (entry) this.open("cancelled", entry);
        } catch (e) {
            if (!this.state.voidCredit) throw e;
            this.state.error = e.data?.message || e.message;
        } finally { this.state.busy = false; }
    }
    startCredit(doc) {
        this.state.error = "";
        this.state.credit = {doc, reason:"", lines:doc.lines.map(l => ({
            ...l, remaining:Number((l.qty - (l.credited || 0)).toFixed(2)), take:0,
        }))};
    }
    get creditEstimate() {
        let base = 0, vat = 0;
        for (const l of this.state.credit.lines) {
            const cents = Math.round(l.price * Number(l.take) * (100 - l.discount));
            base += cents;
            vat += Math.round(cents * 0.07);
        }
        return {base:base/100, vat:vat/100, total:(base+vat)/100};
    }
    async confirmCredit() {
        if (this.state.busy) return;
        const {doc, lines, reason} = this.state.credit;
        const selected = lines.filter(l => Number(l.take)>0).map(l => ({id:l.line_id, qty:Number(l.take)}));
        if (!selected.length) return;
        this.state.busy = true;
        this.state.error = "";
        try {
            const id = await this.orm.call("express.bridge", "desktop_credit", [doc.id, doc.version, selected, reason]);
            this.state.credit = null;
            await this.reload();
            const credit = this.state.data.credits.find(r => r.id === id);
            if (credit) this.open("credits", credit);
        } catch (e) {
            if (!this.state.credit) throw e;
            this.state.error = e.data?.message || e.message;
        } finally { this.state.busy = false; }
    }
    startReverse(doc, action) {
        this.state.error = "";
        this.state.reverse = {doc, action, reason:"", kind:this.tab.kind};
    }
    async confirmReverse() {
        if (this.state.busy) return;
        const {doc, action, reason, kind} = this.state.reverse;
        this.state.busy = true;
        this.state.error = "";
        try {
            await this.orm.call("express.bridge", "desktop_reverse", [doc.id, doc.version, action, reason]);
            this.state.reverse = null;
            await this.reload();
            if (action === "cancel") {
                const old = this.state.tabs.find(t => t.kind === kind && t.id === doc.id);
                if (old) this.close(old);
                const entry = this.state.data.cancelled.find(r => r.id === doc.id);
                if (entry) this.open("cancelled", entry);
            }
        } catch (e) {
            if (!this.state.reverse) throw e;
            this.state.error = e.data?.message || e.message;
        } finally { this.state.busy = false; }
    }
    async confirmTransfer() {
        if (this.state.busy) return;
        const {doc, kind, warehouse} = this.state.transfer;
        this.state.busy = true;
        this.state.error = "";
        try {
            await this.orm.call("express.bridge", "desktop_transfer", [doc.id, doc.version, kind, warehouse]);
            this.state.transfer = null;
            await this.reload();
        } catch (e) {
            if (!this.state.transfer) throw e;
            this.state.error = e.data?.message || e.message;
        } finally { this.state.busy = false; }
    }
    async saveDraft() {
        if (this.state.busy) return;
        this.state.busy = true;
        this.state.error = "";
        const form = this.state.form;
        try {
            const payload = {...form, partner:Number(form.partner), lines:form.lines.map(l=>({
                product:Number(l.product), qty:Number(l.qty), price:Number(l.price), discount:Number(l.discount)
            }))};
            const id = await this.orm.call("express.bridge", "desktop_save", [payload]);
            this.state.form = null;
            await this.reload();
            const doc = this.state.data[form.kind].find(d => d.id === id);
            if (doc) this.open(form.kind, doc);
        } catch (e) {
            if (!this.state.form) throw e;
            this.state.error = e.data?.message || e.message;
        } finally { this.state.busy = false; }
    }

    get cashSummary() {
        const t = this.tab;
        let opening = 0, incoming = 0, outgoing = 0, transfers = 0;
        const rows = [];
        for (const line of this.state.data.flows) {
            const amount = Math.round(line.amount * 100);
            if (t.start && line.day < t.start) opening += amount;
            else if (!t.end || line.day <= t.end) {
                rows.push(line);
                if (line.internal) transfers += amount;
                else if (amount > 0) incoming += amount;
                else outgoing -= amount;
            }
        }
        return {rows,opening,incoming,outgoing,transfers,closing:opening+incoming-outgoing+transfers};
    }
    bankProfile(source) {
        const profile = {year:source === "KBANK" ? "20" : "",day:"",ref:"",amount:"",out:"",in:""};
        if (source !== "Auto") {
            try {
                Object.assign(profile, JSON.parse(localStorage.getItem("express.bank.columns." + source)));
            } catch { /* Storage may be disabled. */ }
        }
        return profile;
    }
    changeSource(ev) {
        const t = this.tab;
        t.preview = [];
        t.error = "";
        t.source = ev.target.value;
        t.profile = this.bankProfile(t.source);
    }
    get reconciliation() {
        const selected = this.rows.filter(i => this.tab.selected.includes(i.id) && !i.matched);
        const bank = selected.filter(i => i.imported);
        const books = selected.filter(i => !i.imported);
        const total = rows => rows.reduce((a,i) => a + Math.round(i.amount * 100), 0);
        const difference = total(bank) - total(books);
        const valid = selected.length <= 201 && bank.length > 0 && books.length > 0 &&
            (this.state.data.bankMany || Math.min(bank.length,books.length) === 1) &&
            difference === 0 && selected.every(i => i.bank === selected[0].bank &&
                Math.sign(i.amount) === Math.sign(selected[0].amount));
        const adjustable = this.state.data.bankDifferences &&
            (this.state.data.multiCharges ? bank.length > 0 : bank.length === 1) &&
            selected.length <= 201 && (difference !== 0 || this.state.data.multiCharges) && selected.every(i =>
                i.bank === bank[0].bank && Math.sign(i.amount) === Math.sign(bank[0].amount));
        const fields = this.tab.charges;
        const amount = key => Math.round(Number(fields[key]) * 100);
        const remainder = difference - amount("earned") + amount("fee") + amount("paid");
        const ready = adjustable && Object.values(fields).some(v => Number(v) > 0) && remainder === 0 && Object.values(fields).every(v =>
            v === "" || (/^[0-9]+([.][0-9]{1,2})?$/.test(String(v)) && Number(v) <= 20000000));
        return {adjustable, ready, remainder, statement:Math.min(...bank.map(i => i.id)),
            postingDate:bank.map(i => i.day).sort().pop(),
            bank:bank.length, books:books.length, incoming:total(bank), ledger:total(books),
            difference, valid:valid && !Object.values(fields).some(v => Number(v) > 0), ids:selected.map(i => i.id)};
    }
    fillCharge(key) {
        const fields = {fee:"", earned:"", paid:""};
        fields[key] = (Math.abs(this.reconciliation.difference) / 100).toFixed(2);
        Object.assign(this.tab.charges, fields);
    }
    sendAdjustment() {
        const g = this.reconciliation;
        if (g.ready) return this.review("adjustment", "bank:" + g.statement,
            {ids:g.ids, ...this.tab.charges});
    }
    toggleBank(id) {
        Object.assign(this.tab.charges, {fee:"", earned:"", paid:""});
        const t = this.tab;
        t.selected = t.selected.includes(id) ? t.selected.filter(n => n !== id) : [...t.selected,id];
    }
    sendGroup() {
        const g = this.reconciliation;
        if (g.valid) return this.review("group", "group:" + Math.min(...g.ids), {ids:g.ids});
    }
    editAmount(row) {
        this.tab.inspect = null;
        this.tab.partial = null;
        this.tab.selected = [];
        this.tab.slice = {row, value:"", book:row.books?.length === 1 ? String(row.books[0].id) : ""};
        requestAnimationFrame(() => document.querySelector(".treasury .amount-review")?.scrollIntoView({block:"nearest"}));
    }
    get sliceTotals() {
        const {row, value, book} = this.tab.slice;
        const entry = row.books?.find(b => b.id === Number(book));
        const limit = Math.abs(Math.round(row.amount * 100));
        const other = row.matched ? Math.abs(entry?.cents || 0) : limit;
        const n = Math.round(Number(value) * 100);
        return {valid:/^\d+(?:[.]\d{1,2})?$/.test(String(value)) && n > 0 && n < Math.min(limit, other),
            left: (limit-n)/100, other:(other-n)/100};
    }
    submitAmount() {
        const {row, value, book} = this.tab.slice;
        if (!this.sliceTotals.valid) return;
        const payload = {row:row.id, amount:value};
        if (row.matched) return this.review("undo_amount",row.undoKey,{...payload,ids:row.ids,book:Number(book)});
        return this.review("split_open","bank:"+row.id,payload);
    }
    openPartial(row) {
        this.tab.slice = null;
        this.tab.partial = {row, selected:[], cuts:Object.fromEntries(row.parts.map(i => [i.id,""])),
            charges:{fee:"", earned:"", paid:""}};
        this.tab.inspect = null;
        this.tab.selected = [];
        requestAnimationFrame(() => document.querySelector(".treasury .partial-review")?.scrollIntoView({block:"nearest"}));
    }
    togglePartial(id) {
        const p = this.tab.partial;
        p.selected = p.selected.includes(id) ? p.selected.filter(n => n !== id) : [...p.selected,id];
    }
    get adjustedTotals() {
        const {row, cuts, charges} = this.tab.partial;
        let valid = true, bank = 0, books = 0, total = 0;
        const read = (s, max) => {
            const n = Math.round(Number(s)*100);
            if ((s !== "" && !/^[0-9]+([.][0-9]{1,2})?$/.test(String(s))) || n > max) valid = false;
            return n;
        };
        for (const i of row.parts) {
            const n = Math.sign(i.cents) * read(cuts[i.id], Math.abs(i.cents));
            if (i.imported) { total += i.cents; bank += n; }
            else books += n;
        }
        const left = {};
        let difference = bank - books;
        for (const key of Object.keys(charges)) {
            const n = read(charges[key], row.limits[key]);
            difference += key === "earned" ? -n : n;
            left[key] = row.limits[key] - n;
        }
        return {bank, books, keep:total-bank, difference, left,
            valid:valid && bank !== 0 && bank !== total && difference === 0};
    }
    get partialTotals() {
        if (this.tab.partial.row.limits) return this.adjustedTotals;
        const {row, selected} = this.tab.partial;
        let bank = 0, books = 0, total = 0;
        for (const i of row.parts) {
            if (i.imported) total += i.cents;
            if (!selected.includes(i.id)) continue;
            if (i.imported) bank += i.cents;
            else books += i.cents;
        }
        return {bank, books, keep:total-bank, valid:bank !== 0 && bank === books && bank !== total};
    }
    sendPartial() {
        const {row, selected} = this.tab.partial;
        if (this.partialTotals.valid && row.limits) {
            const p = this.tab.partial;
            return this.review("reduce_adjustment", row.undoKey, {ids:row.ids,cuts:{...p.cuts},...p.charges});
        }
        if (this.partialTotals.valid) {
            return this.review("partial_undo", row.undoKey, {ids:row.ids, selected:[...selected]});
        }
    }
    sendUndo(row) {
        const entries = this.rows.filter(i => row.ids.includes(i.id));
        const list = entries.map(i => i.day + " " + i.ref + " " + this.money(i.amount)).join("\n");
        if (window.confirm("ย้อนทั้งกลุ่มในวันเดิมและเปิดบัญชีพักอีกครั้ง?\n" + row.bank +
                "\n" + list + "\nบัญชี: " + row.peer + (row.adjustment ? "\nย้อนส่วนต่างด้วย " + row.adjustment : ""))) {
            return this.review(row.adjustment ? "undo_adjustment" : "unmatch", row.undoKey, {ids:row.ids});
        }
    }
    inspectBank(row) {
        const candidates = this.state.data.bankItems.filter(i =>
            !i.imported && !i.matched && i.bank === row.bank && i.amount === row.amount);
        const gap = i => Math.abs(Date.parse(i.day) - Date.parse(row.day));
        candidates.sort((a,b) => Number(b.ref === row.ref) - Number(a.ref === row.ref) || gap(a) - gap(b));
        this.tab.inspect = {...row, candidates, choice:"", original:{...row}};
    }
    resolveBank(action) {
        const r = this.tab.inspect;
        return this.review(action, "bank:" + r.id, action === "pair"
            ? {peer:Number(r.choice)} : {day:r.day,ref:r.ref,amount:r.amount});
    }
    async previewBank(ev) {
        const t = this.tab, file = ev.target.files[0];
        t.preview = [];
        t.error = "";
        if (!file) return;
        if (file.size > 1000000) { t.error = "ไฟล์เกิน 1 MB"; return; }
        const bank = t.bank;
        this.state.busy = true;
        try {
            const bytes = new Uint8Array(await file.arrayBuffer());
            let raw = "";
            for (let i=0; i<bytes.length; i+=8192) raw += String.fromCharCode(...bytes.subarray(i,i+8192));
            const rows = await this.orm.call("express.bridge","desktop_bank_preview",[bank,file.name,btoa(raw),{...t.profile}]);
            if (bank === t.bank) {
                t.preview = rows;
                if (t.source !== "Auto") {
                    try {
                        localStorage.setItem("express.bank.columns." + t.source, JSON.stringify(t.profile));
                    } catch { /* Preview still works without storage. */ }
                }
            }
        } catch(e) { t.error = e.data?.message || e.message; }
        finally { this.state.busy = false; ev.target.value = ""; }
    }
    get odDaily() {
        const t = this.tab;
        const bank = this.state.data.overdraft.find(b => b.code === t.historyBank);
        const end = this.state.data.odToday;
        const holds = this.state.data.odReservations && !t.documentView;
        const incomplete = holds && !bank.historyVerified;
        let pending = 0, clearing = 0;
        const rows = [];
        let balance = 0, limit = 0, threshold = 80, index = 0, peak = 0, breaches = 0;
        if (t.historyMonth && t.historyMonth <= end.slice(0,7)) {
            const start = t.historyMonth + "-01";
            const advance = entry => {
                if (holds) {
                    balance = entry.liveBalance ?? (balance + (entry.recorded || 0));
                    pending = entry.pending ?? pending;
                    clearing = entry.clearing ?? clearing;
                } else balance += entry.net || 0;
                limit = entry.limit ?? limit;
                threshold = entry.threshold ?? threshold;
            };
            while (bank.history[index]?.day < start) advance(bank.history[index++]);
            const date = new Date(start + "T00:00:00Z");
            for (let n=0; n<31; n++, date.setUTCDate(date.getUTCDate()+1)) {
                const day = date.toISOString().slice(0,10);
                if (day > end || !day.startsWith(t.historyMonth)) break;
                const opening = balance;
                if (bank.history[index]?.day === day) advance(bank.history[index++]);
                const available = balance + limit - pending - clearing;
                const used = Math.max(0, limit - available);
                const unknown = incomplete && day !== end;
                peak = Math.max(peak,used);
                if (used > limit) breaches++;
                rows.push({estimated:holds && bank.history[index-1]?.day === day && bank.history[index-1].estimated,day,opening,net:balance-opening,balance,limit,threshold,used,pending,clearing,available,unknown,
                    status:day === end ? "วันนี้ · " : ""});
            }
        }
        const detail = holds && rows.find(r => !r.unknown && r.day === t.detailDay);
        let changes = [], p = 0, c = 0;
        if (detail) {
            for (const change of bank.holdDetails || []) {
                const day = change.time.slice(0,10);
                if (day > detail.day) break;
                p += change.pending;
                c += change.clearing;
                changes.push(change);
                // Retain the open cycle and all movements on the selected day.
                if (day < detail.day && !p && !c) changes = [];
            }
        }
        const legacy = (bank.legacy || []).filter(m =>
            m.estimates.some(time => time.startsWith(t.historyMonth + "-")));
        return {legacy,rows:rows.reverse(),peak,breaches,holds,incomplete,detail,changes,
            consistent:detail && p === detail.pending && c === detail.clearing};
    }
    requestPostingTime(move) {
        return this.review("od_time", "ODTime:" + move.id, {
            bank:this.tab.historyBank, move:move.id, time:this.tab.times[move.id],
        });
    }
    requestThreshold() {
        const t = this.tab;
        const value = Number(t.alertPercent);
        if (Number.isInteger(value) && value > 0 && value <= 100) {
            return this.review("od_alert","Alert:"+t.odBank,{bank:t.odBank,percent:value});
        }
    }
    odMessage(available, limit, threshold=80) {
        if (available < 0) return "เกินวงเงิน OD " + this.money(-available / 100) + " บาท";
        if (available === 0) return "วงเงินพร้อมใช้หมด";
        if (available < limit) {
            const used = limit - available;
            return (used * 100 >= limit * threshold ? "เตือน · ใช้ OD ตั้งแต่ " + threshold + "% · " : "ใช้ OD ") +
                this.money(used / 100) + " บาท";
        }
        return "ยังไม่ใช้ OD";
    }
    get odPreview() {
        const t = this.tab;
        const bank = this.state.data.overdraft?.find(b => b.code === t.bank);
        if (!bank || !["pay","transfer"].includes(t.op)) return null;
        const amount = Math.round(Number(t.amount || 0) * 100);
        const after = bank.available - amount;
        return {after, available:bank.available, message:this.odMessage(after,bank.limit,bank.threshold)};
    }
    get odChange() {
        const t = this.tab;
        const bank = this.state.data.overdraft.find(b => b.code === t.odBank);
        const raw = t.odLimit;
        const n = Math.round(Number(raw) * 100);
        const valid = /^[0-9]{1,8}([.][0-9]{1,2})?$/.test(String(raw)) && n <= 2000000000;
        const after = bank.available - bank.limit + n;
        return {bank, valid, after, ready:valid && after >= 0 && bank.limit !== n && bank.proposed === null};
    }
    requestLimit() {
        const t = this.tab;
        if (this.odChange.ready) return this.review("od_limit", "OD:" + t.odBank,
            {bank:t.odBank, limit:t.odLimit});
    }
    submitCash() {
        if (this.tab.kind === "cashbook" && this.odPreview?.after < 0) return;
        const t = this.tab;
        if (t.kind === "bankItems") {
            return this.review("statement",t.bank+"/"+t.preview[0].ref,{bank:t.bank,rows:t.preview,source:t.source});
        }
        return this.review(t.op,t.ref.trim(),{bank:t.bank,other:t.bank==="BNK1"?"BNK2":"BNK1",
            day:t.day,bill:t.bill,amount:t.amount});
    }
    get maker() { return this.state.data.roles?.includes("maker"); }
    get checker() { return this.state.data.roles?.includes("checker"); }
    reviewLabel(action) {
        return {order_confirm:"ยืนยันคำสั่งซื้อขาย", od_time:"แก้เวลาลงบัญชี OD", od_alert:"เกณฑ์เตือน OD", od_limit:"ปรับวงเงิน OD", blocked:"บล็อกวงเงิน OD", fund:"เติมเงินสดย่อย",expense:"จ่ายเงินสดย่อย",return_cash:"คืนเงินสดย่อย",
                receive:"รับผ่านธนาคาร",pay:"จ่ายผ่านธนาคาร",transfer:"โอนระหว่างธนาคาร",
                reduce_adjustment:"ย้อนบางส่วนพร้อมส่วนต่าง", adjustment:"ลงบัญชีส่วนต่าง", undo_adjustment:"ย้อนส่วนต่างและกระทบยอด", split_open:"แบ่งยอด", undo_amount:"ย้อนตามจำนวนเงิน", partial_undo:"ย้อนบางส่วน", group:"จับคู่แบบกลุ่ม", unmatch:"ย้อนกระทบยอด", pair:"ยืนยันคู่ธนาคาร", correct:"แก้ไข Statement", statement:"นำเข้า Statement",post:"ลงบัญชี", withhold:"หักภาษี", cancel:"ยกเลิก 50 ทวิ", replace:"ออก 50 ทวิแทน",
                issue:"ออก 50 ทวิ", close:"ปิดงวด", reopen:"เปิดงวด", approved:"อนุมัติ",
                rejected:"ปฏิเสธ", pending:"ส่งคำขอ"}[action];
    }
    async review(action, target, values={}) {
        if (this.state.busy) return;
        const reason = window.prompt("ระบุเหตุผล · " + this.reviewLabel(action));
        if (!reason?.trim()) return;
        this.state.busy = true;
        try {
            const decision = ["approved","rejected"].includes(action);
            const outcome = await this.orm.call("express.bridge", decision ? "desktop_decide" : "desktop_request",
                decision ? [target, action === "approved", reason] : [action,target,values,reason]);
            if (outcome?.blocked) {
                window.alert(outcome.blocked);
                await this.reload();
                this.open("audit");
                return;
            }
            if (action === "od_alert") this.tab.alertPercent = "";
            if (action === "od_limit") this.tab.odLimit = "";
            if (this.tab.kind === "bankItems") { this.tab.preview = []; this.tab.inspect = null; this.tab.selected = []; Object.assign(this.tab.charges, {fee:"", earned:"", paid:""}); this.tab.partial = null; this.tab.slice = null; }
            if (this.tab.kind === "cashbook") { this.tab.amount = ""; this.tab.ref = ""; }
            this.state.posting = null;
            await this.reload();
            this.open(decision ? "audit" : "queue");
        } catch (e) {
            window.alert(e.data?.message || e.message);
        } finally { this.state.busy = false; }
    }
    monthly(kind) {
        return ["register","pnd3","pnd53","pp30","closing"].includes(kind);
    }
    async commitTax() {
        if (this.state.busy) return;
        const t = this.tab;
        const close = t.kind === "closing";
        if (this.state.data.roles) {
            return close ? this.review("close",this.statement.period,{drafts:this.statement.drafts})
                : this.review("issue",t.choice || this.statement.choice,{details:t.details});
        }
        const sheet = this.statement;
        if (!window.confirm(close ? "ล็อกถึงสิ้นเดือน " + sheet.period + " รวม Draft " + sheet.drafts + " ใบ?" :
            "ยืนยันออกเลขทะเบียน 50 ทวิในฐานทดลอง?")) return;
        this.state.busy = true;
        try {
            const choice = t.choice || sheet.choice;
            const month = sheet.period;
            await this.orm.call("express.bridge", close ? "desktop_close" : "desktop_issue",
                close ? [month, sheet.drafts] : [choice, t.details]);
            await this.reload();
            t.details = {};
            if (close) t.start = month;
            else t.choice = choice;
            await this.loadStatement();
        } catch (e) {
            t.error = e.data?.message || e.message;
        } finally { this.state.busy = false; }
    }
    get statement() {
        return this.tab.sheet || this.state.data.statements?.[this.tab.kind];
    }
    async loadStatement(fmt="") {
        if (this.state.busy) return;
        const t = this.tab;
        this.state.busy = true;
        t.error = "";
        try {
            const args = [t.kind, t.start, t.end, t.choice, t.details];
            t.sheet = await this.orm.call("express.bridge", "desktop_statement", args);
            if (t.kind === "cert") t.choice = t.sheet.choice || "";
            if (!fmt) return;
            const data = await this.orm.call("express.bridge", "desktop_statement", [...args, fmt]);
            const link = document.createElement("a");
            const bytes = Uint8Array.from(atob(data), c => c.charCodeAt(0));
            link.href = URL.createObjectURL(new Blob([bytes], {type:fmt === "pdf" ? "application/pdf" :
                "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"}));
            link.download = "Express-" + t.kind + "." + fmt;
            link.click();
            setTimeout(() => URL.revokeObjectURL(link.href), 30000);
        } catch (e) {
            t.error = e.data?.message || e.message;
        } finally { this.state.busy = false; }
    }
    get report() {
        const t = this.tab;
        const all = this.state.data.entries;
        const accounts = [...new Map(all.map(l => [l.code, l.name]))].sort();
        const account = t.account || accounts[0]?.[0];
        const trial = t.kind === "trial";
        const gl = t.kind === "general";
        const sums = new Map();
        const rows = [];
        let debit = 0, credit = 0, opening = 0;
        for (const l of all) {
            if ((t.end && l.date > t.end) || (gl && l.code !== account)) continue;
            if (!sums.has(l.code)) sums.set(l.code, {id:l.code, code:l.code, name:l.name, opening:0, debit:0, credit:0});
            const s = sums.get(l.code);
            if (t.start && l.date < t.start) {
                s.opening += l.debit - l.credit;
                opening += l.debit - l.credit;
                continue;
            }
            s.debit += l.debit;
            s.credit += l.credit;
            debit += l.debit;
            credit += l.credit;
            if (!trial) rows.push({...l, balance:opening + debit - credit});
        }
        let dr = 0, cr = 0;
        if (trial) {
            for (const s of [...sums.values()].sort((a,b) => a.code.localeCompare(b.code))) {
                const net = s.opening + s.debit - s.credit;
                s.dr = Math.max(net, 0);
                s.cr = Math.max(-net, 0);
                dr += s.dr;
                cr += s.cr;
                rows.push(s);
            }
        }
        return {rows,accounts,account,trial,gl,debit,credit,opening,dr,cr};
    }
    async confirmPost() {
        if (this.state.data.roles) {
            const r = this.state.posting;
            return this.review(r.wht?"withhold":"post",r.key,{version:r.version,base:r.base,rate:r.rate});
        }
        if (this.state.busy) return;
        this.state.busy = true;
        const r = this.state.posting;
        try {
            if (r.wht) {
                if (this.state.data.taxMonth) {
                    await this.orm.call("express.bridge", "desktop_calculated_wht", [r.key,r.version,r.base,r.rate]);
                } else {
                    await this.orm.call("express.bridge", "desktop_withhold", [r.key, r.version, Number(r.value)]);
                }
            } else {
                await this.orm.call("express.bridge", "desktop_post", [r.key, r.version]);
            }
            this.state.posting = null;
            await this.reload();
        } catch (e) {
            if (!this.state.posting) throw e;
            this.state.error = e.data?.message || e.message;
        } finally { this.state.busy = false; }
    }
    ledgerLabel(kind) {
        return {out_invoice:"ใบขาย", in_invoice:"ใบซื้อ", inbound:"รับชำระ", outbound:"จ่ายชำระ"}[kind];
    }
    openBalance(kind) {
        return this.money(this.state.data.ledger.reduce((sum, r) =>
            sum + (r.kind === kind ? r.balance || 0 : 0), 0));
    }
    async reload() {
        this.state.busy = true;
        try {
            this.state.data = await this.orm.call("express.bridge", "desktop_data", []);
            if (this.state.data.quotes) this.menu = {
                home:this.menu.home, quotes:["ใบเสนอราคา","file-text-o"], saleOrders:["ใบสั่งขาย","shopping-basket"],
                purchaseOrders:["ใบสั่งซื้อ","cart-plus"], ...this.menu,
            };
            if (this.state.data.vouchers) {
                this.menu.incoming[0] = "ใบรับเงิน";
                this.menu.outgoing[0] = "ใบจ่ายเงิน";
                this.menu.vouchers = ["ประวัติรับ–จ่าย", "history"];
            }
            if (this.state.data.ledger) this.menu.ledger = ["ลงบัญชี", "book"];
            if (this.state.data.entries) Object.assign(this.menu, {
                journal:["สมุดรายวัน","list-alt"], general:["บัญชีแยกประเภท","book"], trial:["งบทดลอง","balance-scale"],
            });
            if (this.state.data.cashbook) Object.assign(this.menu,{
                cashbook:["เงินสดและธนาคาร","money"], bankItems:["กระทบยอดธนาคาร","exchange"],
                flows:["กระแสเงินสด","line-chart"],
            });
            if (this.state.data.roles) {
                this.menu = {home:this.menu.home, queue:["รออนุมัติ","tasks"], audit:["Audit Log","history"], ...this.menu};
            }
            if (this.state.data.taxMonth) Object.assign(this.menu, {
                register:["ทะเบียน 50 ทวิ","list"], pnd3:["ภ.ง.ด.3","file-text"],
                pnd53:["ภ.ง.ด.53","file-text"], pp30:["ภ.พ.30","file-text"], closing:["ปิดงวดบัญชี","lock"],
            });
            if (this.state.data.statements) {
                Object.assign(this.menu, {
                    profit:["งบกำไรขาดทุน","line-chart"], position:["งบแสดงฐานะการเงิน","bank"],
                    vatin:["รายงานภาษีซื้อ","arrow-down"], vatout:["รายงานภาษีขาย","arrow-up"],
                    cert:["50 ทวิ","file-text-o"],
                });
                for (const t of this.state.tabs) {
                    if (t.sheet) {
                        t.sheet = null;
                        t.start = this.monthly(t.kind)?this.state.data.taxMonth:"";
                        t.end = t.choice = t.error = "";
                        t.details = {};
                    }
                }
            }
            this.state.time = new Date().toLocaleTimeString("th-TH");
        } finally { this.state.busy = false; }
    }
    orderEdit(row=null) {
        const t = this.tab;
        t.order = row ? JSON.parse(JSON.stringify(row)) : {
            kind:t.kind, partner:"", wh:"EX01", due:this.state.data.today, lines:[],
        };
        if (!row) this.orderLine();
    }
    orderLine() {
        this.tab.order.lines.push({product:"",qty:1,price:0,discount:0});
    }
    async saveOrder(row, cancel=false) {
        if (this.state.busy || (cancel && !window.confirm("ยกเลิกร่าง " + row.code + "?"))) return;
        const t = this.tab;
        this.state.busy = true;
        try {
            const vals = {kind:row.kind,id:row.id,version:row.version,wh:row.wh,due:row.due,
                partner:Number(row.partner),lines:row.lines.map(l=>({product:Number(l.product),
                    qty:Number(l.qty),price:Number(l.price),discount:Number(l.discount)}))};
            await this.orm.call("express.bridge","desktop_order",[vals,cancel]);
            t.order = null;
            t.q = "";
            await this.reload();
        } catch(e) {
            window.alert(e.data?.message || e.message);
        } finally { this.state.busy = false; }
    }
    requestOrder(row) {
        const {kind,id,version} = row;
        return this.review("order_confirm",kind+":"+id,{kind,id,version});
    }
    get tab() { return this.state.tabs.find(t => t.key === this.state.active); }
    open(kind, row=null) {
        const key = row ? kind + ":" + row.id : kind;
        if (!this.state.tabs.some(t => t.key === key)) {
            this.state.tabs.push({kind, key, id:row?.id, title:row?.code || this.menu[kind][0],
                bank:"BNK1",odBank:"BNK1",odLimit:"",alertPercent:"",times:{},detailDay:"",historyBank:"BNK1",documentView:false,historyMonth:this.state.data.odToday?.slice(0,7),charges:{fee:"",earned:"",paid:""},slice:null,partial:null,selected:[],source:"Auto",profile:this.bankProfile("Auto"),inspect:null,preview:[],op:"fund",ref:"",amount:"",day:this.state.data.today,bill:"",
                sheet:null, details:{}, choice:"", error:"", start:this.monthly(kind)?this.state.data.taxMonth:"", end:"", account:"", q:"", direction:"", period:"", party:"", plan:{}, loc:"", negative:false});
        }
        this.state.active = key;
    }
    close(t) {
        const i = this.state.tabs.findIndex(x => x.key === t.key);
        this.state.tabs.splice(i, 1);
        if (t.key === this.state.active) this.state.active = this.state.tabs[i-1].key;
    }
    get columns() {
        if (["sales","bills","cancelled","credits"].includes(this.tab.kind)) return ["code","date","name","base","tax","amount"];
        if (this.tab.kind === "stock") return ["loc","code","name","qty","cost"];
        if (this.tab.kind === "products") return ["code","name","qty","cost"];
        return ["code","name","phone","address"];
    }
    get rows() {
        const t = this.tab;
        if (["queue","audit"].includes(t.kind)) return this.state.data[t.kind];
        if (t.kind === "flows") return this.cashSummary.rows;
        if (["cashbook","bankItems"].includes(t.kind)) return this.state.data[t.kind];
        if (this.statement) return this.statement.rows;
        if (["journal","general","trial"].includes(t.kind)) return this.report.rows;
        if (t.kind === "ledger") {
            return this.state.data.ledger.filter(r => [r.code,r.name,r.number,this.ledgerLabel(r.kind)]
                .some(v => v && v.toLowerCase().includes(t.q.trim().toLowerCase())));
        }
        if (t.kind === "vouchers") {
            return this.state.data.vouchers.filter(v => t.id ? v.id === t.id :
                (!t.direction || v.direction === t.direction) &&
                [v.code,v.name,v.note,...v.allocations.map(a=>a.code),...(v.history||[]).flatMap(e=>[e.reason,...e.before.lines.map(l=>l.code)])].some(s =>
                    s.toLowerCase().includes(t.q.trim().toLowerCase())));
        }
        return this.state.data[t.kind].filter(r => t.id ? r.id === t.id :
            (!t.loc || r.loc === t.loc) && (!t.negative || r.qty < 0) &&
            this.columns.some(k => String(r[k]).toLowerCase().includes(t.q.trim().toLowerCase())));
    }
    get recent() {
        return ["sales","bills"].flatMap(kind => this.state.data[kind].map(r => ({...r,kind})))
            .sort((a,b) => b.date.localeCompare(a.date)).slice(0,7);
    }
    get shortages() { return this.state.data.stock.filter(r => r.qty < 0); }
    money(n) { return n.toLocaleString("en-US",{minimumFractionDigits:2,maximumFractionDigits:2}); }
    total(kind) { return this.money(this.state.data[kind].reduce((s,r) => s+r.amount,0)); }
    show(r,k) { return ["amount","tax","base","cost"].includes(k) ? this.money(r[k]) : r[k]; }
}
registry.category("actions").add("express_desktop.workspace", Desktop);
