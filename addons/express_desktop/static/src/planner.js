/** @odoo-module **/

// Keep monetary calculations in minor units. Only draft credits affect this preview.
export const cents = value => Math.round(value * 100);

export function creditCents(data, doc) {
    return data.credits.filter(c => c.source_id === doc.id)
        .reduce((sum, c) => sum + cents(c.amount), 0);
}

export function planRows(data, tab) {
    const kind = tab.kind === "incoming" ? "sales" : "bills";
    const today = data.today;
    return data[kind].map(doc => {
        const credit = creditCents(data, doc);
        const net = cents(doc.amount) - credit - cents(doc.reserved || 0);
        const input = tab.plan[doc.id] || "";
        const proposed = cents(Number(input));
        const invalid = net < 0 || (input !== "" &&
            (!/^\d+(\.\d{0,2})?$/.test(input) || proposed > net));
        const applied = invalid ? 0 : proposed;
        const bucket = !doc.due ? "missing" : doc.due < today ? "late" :
            doc.due === today ? "today" : "future";
        return {doc, kind, credit, net, input, invalid, applied, left:net-applied, bucket};
    }).filter(r => (!tab.period || r.bucket === tab.period) &&
        (!tab.party || String(r.doc.partner) === String(tab.party)) &&
        [r.doc.code, r.doc.name].some(s => s.toLowerCase().includes(tab.q.trim().toLowerCase())))
        .sort((a,b) => (a.doc.due || "9999").localeCompare(b.doc.due || "9999"));
}
