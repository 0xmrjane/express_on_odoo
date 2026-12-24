// Run with node verify_od_daily.cjs from the repository root.
const assert = require("node:assert/strict");
const fs = require("node:fs");
const js = fs.readFileSync("addons/express_desktop/static/src/desktop.js", "utf8");
const getter = js.slice(js.indexOf("    get odDaily()"), js.indexOf("    requestThreshold()"));
const Report = Function("return class Report {" + getter + "}")();
const report = new Report();
const bank = {code:"BNK2",historyVerified:true,history:[
    {day:"2026-11-30",limit:40000,recorded:50000,pending:60000,clearing:0},
    {day:"2026-12-02",recorded:0,pending:20000,clearing:60000},
    {day:"2026-12-03",recorded:0,pending:40000,clearing:60000},
    {day:"2026-12-04",recorded:-60000,pending:0,clearing:0},
    {day:"2026-12-06",liveBalance:-10000,pending:0,clearing:0}
]};
report.state = {data:{odReservations:true,odToday:"2026-12-06",overdraft:[bank]}};
report.tab = {historyMonth:"2026-12",historyBank:"BNK2"};
const daily = report.odDaily;
assert.deepEqual(daily.rows.map(r=>r.available), [30000,30000,30000,-10000,10000,30000]);
assert.equal(daily.rows.at(-1).pending,60000);
assert.equal(daily.rows.at(-1).opening,50000);
assert.equal(daily.peak,50000);
assert.equal(daily.breaches,1);
bank.holdDetails = [
    {time:"2026-11-30 23:59:59",pending:60000,clearing:0},
    {time:"2026-12-02 00:00:00",pending:-40000,clearing:60000},
];
report.tab.detailDay = "2026-12-01";
assert(report.odDaily.consistent);
assert.equal(report.odDaily.changes.length,1);
report.tab.detailDay = "2026-12-02";
assert(report.odDaily.consistent);
assert.equal(report.odDaily.changes.length,2);
report.tab.detailDay = "2026-12-03";
assert(!report.odDaily.consistent);
bank.historyVerified = false;
assert(report.odDaily.rows[1].unknown && !report.odDaily.rows[0].unknown);
report.tab.documentView = true;
assert(report.odDaily.rows.every(r=>!r.pending && !r.clearing && !r.unknown));
console.log("Daily carry, available balances, OD peak, breaches, incomplete history and ledger view OK");
