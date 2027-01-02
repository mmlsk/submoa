// Deterministic setup and emulator audit. Never contacts a data or order endpoint.
import {strict as assert} from "node:assert";
import {execFileSync} from "node:child_process";
import {readFileSync} from "node:fs";
import {PineTS} from "pinets";

const program = readFileSync("SubMOA-Path-Setup-v6.pine", "utf8");
const scriptArgs = process.argv.slice(2);
assert.equal(scriptArgs.length, 0, "Synthetic fixtures only");
const f = JSON.parse(execFileSync("python3", ["-IB","path_cases.py",...scriptArgs],
    {maxBuffer:32_000_000, encoding:"utf8"}));
const info = {type:"stock", timezone:"America/New_York", ticker:f.ticker, prefix:"NASDAQ",
    tickerid:"NASDAQ:"+f.ticker, pointvalue:1, mincontract:1, minmove:1, pricescale:100,
    mintick:0.01, session:"regular",currency:"USD"};
async function run(bars, tf="15") {
    const provider = {getMarketData:async()=>bars,getSymbolInfo:async()=>info};
    const p = new PineTS(provider,info.tickerid,tf);
    p.setAlertMode("all");
    const ctx = await p.run(program);
    const names = {raw:"Path setup",submit:"Submission",timed:"Timed close",atr:"ATR diagnostic",
        ret:"Lagged price return",bal:"Up minus down",ticks:"Protection ticks",stop:"Protected level"};
    const series = Object.fromEntries(Object.keys(names).map(k=>[k,ctx.plots[names[k]].data.map(
        x=>Number.isFinite(x.value)?x.value:null)]));
    return {ctx,series};
}
const log = x=>console.log(JSON.stringify(x));
const result = await run(f.bars);
const series = result.series;
const near = (a,b)=>a===b || (a!==null && b!==null && Math.abs(a-b)<1e-8);
let diffs={};
for(const key of Object.keys(series)) {
    assert.equal(series[key].length, f.bars.length);
    const pairs = f.expected.flatMap((r,i)=>near(r[key],series[key][i])?[]:[[i,r[key],series[key][i]]]);
    diffs[key] = pairs.length;
    if(pairs.length) log({field:key,examples:pairs.slice(0,4)});
}
const alerts = result.ctx.alerts ?? [];
const closed = result.ctx.strategy.closedtrades;
log({kind:f.kind,symbol:f.ticker,sessions:f.sessions,bars:f.bars.length,
     clockSlots:series.ret.filter(x=>x!==null).length,setups:series.raw.filter(Boolean).length,
     orders:series.submit.filter(Boolean).length,alerts:alerts.length,closed:closed.length,
     expectedExits:f.trades.map(t=>t.why),mismatches:diffs});
assert.ok(Object.values(diffs).every(x=>x===0), "parity mismatch");
assert.equal(result.ctx.strategy.opentrades.length,0);
assert.equal(closed.length,f.trades.length);
assert.equal(alerts.length,f.trades.length);
let ids = new Set();
const priceDelta = [];
for(const [i,t] of f.trades.entries()) {
    const a=alerts[i], m=JSON.parse(a.message), trade=closed[i], b=f.bars[t.signal];
    ids.add(m.id);
    assert.equal(m.schema,"submoa.research.v1"); assert.equal(m.event,"SETUP");
    assert.equal(m.definition,"submoa_path_setup_v1");assert.equal(m.bias,"LONG");
    assert.equal(m.symbol,info.tickerid);assert.equal(m.simulation_only,true);
    assert.equal(m.portfolio_ranked,false);
    assert.equal(a.bar_index,t.signal);assert.equal(m.bar_start_ms,b.openTime);
    assert.equal(m.decision_ms,b.closeTime); assert.equal(m.intended_ms,f.bars[t.entry].openTime);
    assert.equal(m.balance,f.expected[t.signal].bal);
    assert.equal(m.risk_ticks,t.ticks);
    assert.equal(trade.size,25); assert.equal(trade.entry_bar_index,t.entry);
    assert.equal(trade.exit_bar_index,t.exit);
    assert.ok(near(trade.entry_price,t.price));
    assert.ok(near(trade.entry_price-t.ticks*.01,t.stop));
    assert.ok(near(trade.commission,5));
    if(!near(trade.exit_price,t.sale)) priceDelta.push({case:t.why,python:t.sale,pinets:trade.exit_price});
}
assert.equal(ids.size,alerts.length);
assert.deepEqual(priceDelta,[]);
log({setupClockSide:"PASS",bracketsAndExitBars:closed.length?"PASS":"not applicable",
     fees:closed.length?"PASS":"not applicable",emulatorExitPriceDifferences:priceDelta});
{
    assert.ok(["entry_stop","stop","time","gap"].every(reason=>f.trades.some(t=>t.why===reason)));
    const k=3268;
    const changed=f.bars.map((b,i)=>i<k?b:{...b,high:b.high+9,low:b.low-5,close:b.close+3});
    const rerun=await run(changed);
    for(const name of Object.keys(series)) assert.deepEqual(rerun.series[name].slice(0,k),series[name].slice(0,k));
    await assert.rejects(run(f.bars.slice(0,10).concat(f.bars.slice(11,44))),/Missing or duplicated/);
    await assert.rejects(run(f.bars.slice(0,26).concat(f.bars.slice(52,65))),/Missing session/);
    await assert.rejects(run(f.bars.slice(0,12),"5"),/standard 15-minute/);
    const muted=await run(f.bars.slice(0,78).map(b=>({...b,openTime:b.openTime+4*365*86400000,
        closeTime:b.closeTime+4*365*86400000})));
    assert.ok(!muted.series.raw.some(Boolean) && !muted.series.atr.some(Number.isFinite));
    assert.equal(muted.ctx.strategy.closedtrades.length,0);
    log({unchangedPrefix:k,missingBar:"PASS",missingSession:"PASS",wrongInterval:"PASS",outsideDevSynthetic:"PASS"});
}
