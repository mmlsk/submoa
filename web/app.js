"use strict";
/* Draws what the program stored. It never scores or judges anything. */

const ETFS = ["SPY", "QQQ", "IWM"];
const NEEDED = 9, MOST = 13;
const TIMING = { on_time: "On time", late: "Late", target_hit: "Target already hit",
  stop_hit: "Stop already hit", no_price: "No ETF price" };
const DECISION = { opened: "Traded", position_open: "Skipped: position open", observe_only: "Recorded only",
  no_live_option: "Skipped: no live option quote", not_on_time: "Left out" };
const PAUSE = { opening_range: "opening range", throttle: "15 min pause", chop: "choppy market" };
const GATE = { opening_range: "opening range", throttle: "15 min after a signal", chop: "choppy market" };
const EXIT = { TP1: "Target", SL: "Stop", TIME: "End of day" };
const PARTS = { structure: "Market structure", bos_mss: "Break of structure", ema_cross: "EMA 9 / 20",
  vwap: "Side of VWAP", orb: "Opening range", momentum_flip: "Momentum", liquidity_sweep: "Liquidity sweep",
  fvg: "Fair value gap", supply_demand: "Supply and demand", volume_profile: "Volume profile",
  pdh_pdl: "Previous high / low", open_price: "Day's open", htf_mtf_bias: "15 min / 1 h trend" };
const LEVELS = { pdh: "Prev. high", orb_high: "Range high", orb_low: "Range low", pdl: "Prev. low" };
const STATE = { ok: ["Working", "up"], problem: ["Problem", "down"], unknown: ["Not known yet", "warn"] };

const $ = (id) => document.getElementById(id);
const esc = (v) => String(v).replace(/[&<>"]/g, (c) => `&#${c.charCodeAt(0)};`);
const num = (v, d = 2) => (v == null ? "–" : Number(v).toFixed(d));
/* Scores keep their hundredths: 8.95 must not look like 9. */
const score = (v) => (v == null ? "–" : v.toFixed(2).replace(/0$/, ""));
const signed = (v, d = 2) => `${v < 0 ? "−" : "+"}${Math.abs(v).toFixed(d)}`;
const usd = (v) => `<span class="${v >= 0 ? "up" : "down"}">${signed(v)} USD</span>`;
const plural = (n, word) => `${n} ${word}${n === 1 ? "" : "s"}`;
const warsaw = (iso, options) => new Date(iso).toLocaleString("en-GB", { timeZone: "Europe/Warsaw", ...options });
const clock = (iso) => warsaw(iso, { hour: "2-digit", minute: "2-digit" });
const date = (iso) => warsaw(iso, { day: "numeric", month: "short" });
const when = (iso) => `${date(iso)}, ${clock(iso)}`;
const day = (text) => date(`${text}T12:00:00Z`);
/* The clock decides whether the market is open: the stored figures are from the last
   update, which outside the session can be a day old. */
const session = () => {
  const m = data.live.market;
  if (!m) return { open: data.live.market_open };
  const from = Date.parse(m.opens_at), to = Date.parse(m.closes_at), now = Date.now();
  return { open: now >= from && now < to, from, to, now };
};
const contract = (ticker) => {
  const m = /^\+(\w+)\.(\d+)([A-Z]+)\d+\.([CP])(.+)$/.exec(ticker || "");
  return m ? `${m[1]} ${m[5]} ${m[4] === "C" ? "call" : "put"}` : "–";
};

/* Until you pick an ETF, the chart follows the open position. */
let chosen = sessionStorage.getItem("etf"), selected = chosen || "SPY";
let data = null, cursor = null, received = "";

/* ---- drawing helpers ---- */

const line = (x1, y1, x2, y2, extra = "") => `<line x1="${x1.toFixed(1)}" y1="${y1.toFixed(1)}" x2="${x2.toFixed(1)}" y2="${y2.toFixed(1)}" ${extra}/>`;
const text = (x, y, content, extra = "") => `<text x="${x.toFixed(1)}" y="${y.toFixed(1)}" ${extra}>${esc(content)}</text>`;
const rect = (x, y, w, h, extra = "") => `<rect x="${x.toFixed(1)}" y="${y.toFixed(1)}" width="${Math.max(w, 0).toFixed(1)}" height="${Math.max(h, 0).toFixed(1)}" ${extra}/>`;
const path = (points, extra) => `<path d="${points}" fill="none" stroke-linejoin="round" stroke-linecap="round" ${extra}/>`;

/* Points with gaps: null starts a new piece, so a gap is never bridged.
   A point with no neighbour is drawn as a short dash, or it would be invisible. */
const pieces = (points) => {
  let d = "", pen = "M";
  points.forEach((p, i) => {
    if (!p) { pen = "M"; return; }
    const alone = pen === "M" && !points[i + 1];
    d += `${pen}${(p[0] - (alone ? 2 : 0)).toFixed(1)},${p[1].toFixed(1)}${alone ? "h4" : ""}`;
    pen = "L";
  });
  return d;
};

const steps = (low, high, count) => {
  const raw = (high - low) / count, power = 10 ** Math.floor(Math.log10(raw));
  const step = [1, 2, 5, 10].map((m) => m * power).find((s) => s >= raw * 0.8);
  const out = [];
  for (let v = Math.ceil(low / step) * step; v <= high + step / 1e6; v += step) out.push(v);
  return out;
};

const put = (id, height, label, body, note = "") => {
  const box = $(id), width = box.clientWidth;
  box.setAttribute("aria-label", label);
  box.innerHTML = `<svg viewBox="0 0 ${width} ${height}" height="${height}" aria-hidden="true">${body(width)}</svg>${note ? `<p class="note">${esc(note)}</p>` : ""}`;
};

/* ---- price and score ---- */

function layout(chart, width) {
  const small = width < 560;
  const right = 58, plot = width - right, slot = plot / chart.slots;
  const top = 8, priceHeight = small ? 210 : 290, scoreTop = top + priceHeight + 34, scoreHeight = small ? 78 : 96;
  const x = (minute) => ((minute - 570) / 5 + 0.5) * slot;
  return { small, right, plot, slot, top, priceHeight, scoreTop, scoreHeight, x,
    height: scoreTop + scoreHeight + 24 };
}

const minuteTime = (chart, minute) => clock(new Date(Date.parse(chart.opens_at) + (minute - 570) * 60000));

function drawPrice() {
  const chart = data.charts[selected];
  if (!chart || !chart.bars.length) {
    $("price").innerHTML = `<div class="empty">No price bars yet. They arrive a few seconds after SubMOA starts.</div>`;
    return;
  }
  const live = data.live, position = live.open_position && live.open_position.symbol === selected ? live.open_position : null;
  const signals = live.recent_signals.filter((s) => s.symbol === selected && s.signal_ts.slice(0, 10) === chart.date);
  const last = chart.bars[chart.bars.length - 1];
  const g = layout(chart, $("price").clientWidth);

  let low = Math.min(...chart.bars.map((b) => Math.min(b[3], b[5]))), high = Math.max(...chart.bars.map((b) => Math.max(b[2], b[5])));
  if (position) { low = Math.min(low, position.stop, position.tp1); high = Math.max(high, position.stop, position.tp1); }
  const span = high - low || 1;
  /* A level just outside the day's range is worth seeing; a distant one would flatten the bars. */
  for (const value of Object.values(chart.levels)) {
    if (value != null && value > high && value - high < span * 0.25) high = value;
    if (value != null && value < low && low - value < span * 0.25) low = value;
  }
  /* The first bars of a day would otherwise fill the whole height. */
  const spare = Math.max(0, last[4] * 0.004 - (high - low)) / 2;
  low -= spare; high += spare;
  const pad = (high - low) * 0.06 || 1;
  low -= pad; high += pad;
  const y = (v) => g.top + g.priceHeight * (high - v) / (high - low);
  const s = (v) => g.scoreTop + g.scoreHeight * (1 - v / MOST);

  put("price", g.height, `${selected} on ${day(chart.date)}: last price ${num(last[4])}, VWAP ${num(last[5])}, ${plural(signals.length, "signal")}. Use the arrow keys to read single bars.`, () => {
    let out = "";
    for (const v of steps(low, high, g.small ? 4 : 7)) {
      out += line(0, y(v), g.plot, y(v), 'class="grid"');
      if (Math.abs(y(v) - y(last[4])) > 18) out += text(g.plot + 8, y(v) + 4, num(v, 2));
    }
    for (let m = 570; m <= 570 + chart.slots * 5; m += g.small ? 120 : 60) {
      const at = (m - 570) / 5 * g.slot;
      if (m > 570) out += line(at, g.top, at, g.scoreTop + g.scoreHeight, 'class="grid"');
      out += text(at, g.height - 4, minuteTime(chart, m), m === 570 ? "" : m === 570 + chart.slots * 5 ? 'text-anchor="end"' : 'text-anchor="middle"');
    }
    /* Names stand at the right, where the day's bars arrive last, and never on each other. */
    const used = [];
    let names = "";
    const level = (v, name, stroke, extra = "") => {
      out += line(0, y(v), g.plot, y(v), stroke);
      let at = y(v) - 5;
      while (used.some((u) => Math.abs(u - at) < 13)) at += 13;
      used.push(at);
      names += text(g.plot - 6, at, `${name} ${num(v)}`, `text-anchor="end" ${extra}`);
    };
    if (position) {
      level(position.tp1, "Target", 'stroke="var(--up)"', 'style="fill:var(--up)"');
      level(position.stop, "Stop", 'stroke="var(--down)"', 'style="fill:var(--down)"');
    }
    for (const [key, name] of Object.entries(LEVELS)) {
      const v = chart.levels[key];
      if (v != null && v >= low && v <= high) level(v, name, 'stroke="#7f8189" stroke-dasharray="2 4"');
    }
    const body = Math.max(2, Math.min(9, g.slot * 0.62));
    for (const [minute, o, h, l, c] of chart.bars) {
      const colour = c >= o ? "var(--bar-up)" : "var(--bar-down)", at = g.x(minute);
      out += line(at, y(h), at, y(l), `stroke="${colour}"`);
      out += rect(at - body / 2, y(Math.max(o, c)), body, Math.max(1, Math.abs(y(o) - y(c))), `fill="${colour}"`);
    }
    out += path(pieces(chart.bars.map((b) => [g.x(b[0]), y(b[5])])), 'stroke="var(--accent)" stroke-width="1.5"');
    out += names;
    for (const signal of signals) {
      const minute = 570 + Math.round((Date.parse(signal.signal_ts) - Date.parse(chart.opens_at)) / 60000);
      const bar = chart.bars.find((b) => b[0] === minute);
      if (!bar) continue;
      const up = signal.direction === "CALL" ? 1 : -1, at = g.x(minute), tip = y(up > 0 ? bar[3] : bar[2]) + up * 6;
      out += `<path d="M${at},${tip}l-5.5,${9 * up}h11z" ${signal.timing === "on_time" ? 'fill="var(--accent)"' : 'fill="var(--surface)" stroke="#96989f" stroke-width="1.5"'}/>`;
    }
    out += rect(g.plot + 2, y(last[4]) - 10, g.right - 2, 20, 'rx="3" fill="#2f2e34"');
    out += text(g.plot + 8, y(last[4]) + 4, num(last[4]), 'class="strong tag"');

    /* scores under the bars, on the same time scale */
    out += rect(0, g.scoreTop, g.plot, s(NEEDED) - g.scoreTop, 'fill="#6aa3e6" opacity=".07"');
    out += line(0, s(NEEDED), g.plot, s(NEEDED), 'stroke="var(--accent)" stroke-dasharray="3 4"');
    out += line(0, s(0), g.plot, s(0), 'class="grid"');
    out += text(0, g.scoreTop - 8, "Score out of 13", 'class="strong"');
    out += text(g.plot + 8, s(NEEDED) + 4, "9 signal") + text(g.plot + 8, s(0) + 4, "0");
    out += path(pieces(chart.bars.map((b) => (b[7] == null ? null : [g.x(b[0]), s(b[7])]))), 'stroke="#8d9099" stroke-width="1.5" stroke-dasharray="3 4"');
    out += path(pieces(chart.bars.map((b) => (b[6] == null ? null : [g.x(b[0]), s(b[6])]))), 'stroke="#f4f4f6" stroke-width="1.5"');
    for (const b of chart.bars) {
      const best = Math.max(b[6] ?? 0, b[7] ?? 0);
      if (best >= NEEDED) out += `<circle cx="${g.x(b[0]).toFixed(1)}" cy="${s(best).toFixed(1)}" r="3" fill="var(--accent)"/>`;
    }
    const picked = chart.bars[cursor];
    if (picked) out += line(g.x(picked[0]), g.top, g.x(picked[0]), g.scoreTop + g.scoreHeight, 'stroke="#fff" opacity=".45"');
    return out;
  });
  drawReadout(chart);
}

function drawReadout(chart) {
  const bar = chart.bars[cursor];
  const key = (colour, name, dash) => `<span><i class="${dash ? "dash" : ""}" style="border-color:${colour}"></i>${name}</span>`;
  $("readout").innerHTML = bar
    ? `<b>${minuteTime(chart, bar[0])}</b><span>Open ${num(bar[1])}</span><span>High ${num(bar[2])}</span><span>Low ${num(bar[3])}</span><span>Close ${num(bar[4])}</span><span>VWAP ${num(bar[5])}</span>${
      bar[6] == null ? `<span>Not scored: ${esc(GATE[bar[8]] || "waiting")}</span>` : `<span>Call ${score(bar[6])}</span><span>Put ${score(bar[7])}</span>`}`
    : `<span>${day(chart.date)}, 5-minute bars</span>${key("var(--accent)", "VWAP")}${key("#f4f4f6", "Call score")}${key("#8d9099", "Put score", true)}<span><em></em>Score of 9 or more</span>`;
}

function drawTabs() {
  $("tabs").innerHTML = ETFS.map((etf) => {
    const chart = data.charts[etf], price = chart && chart.bars.length ? chart.bars[chart.bars.length - 1][4] : null;
    const change = price && chart.previous_close ? 100 * (price / chart.previous_close - 1) : null;
    if (etf === selected) $("view").setAttribute("aria-labelledby", `tab-${etf}`);
    return `<button role="tab" id="tab-${etf}" aria-controls="view" data-etf="${etf}" aria-selected="${etf === selected}" tabindex="${etf === selected ? 0 : -1}"><b>${etf}</b><span>${num(price)}</span>${change == null ? "" : `<span>${signed(change)}%</span>`}</button>`;
  }).join("");
}

/* ---- score by condition ---- */

function drawComponents() {
  const state = data.state.symbols[selected];
  const today = scoredToday(state), first = data.live.coverage ? `First score at ${clock(Date.parse(data.live.coverage.first_at) + 300000)}` : "Not scored yet";
  $("score-at").textContent = today ? `${selected}, ${when(state.evaluated_ts)}` : first;
  if (!state || !state.component_max) {
    $("components").innerHTML = `<div class="faint">The 13 conditions appear here after the first scan.</div>`;
    return;
  }
  const most = Math.max(...Object.values(state.component_max));
  const side = (name, value, max) => `<div class="${name}" style="width:${100 * max / most}%"><i style="width:${100 * Math.min(1, value / max)}%"></i></div>`;
  const cell = (v) => `<b class="${v ? "" : "zero"}">${score(v)}</b>`;
  const part = (side, key) => (today ? state[`${side}_components`][key] : null);
  const plan = today ? state.plan : null, name = plan && (plan.direction === "CALL" ? "call" : "put");
  $("components").innerHTML = `<div class="pair sides"><b>Call</b><span></span><span>condition</span><span></span><b>Put</b></div>${
    Object.entries(PARTS).map(([key, name]) => {
      const call = part("call", key), putScore = part("put", key), max = state.component_max[key];
      return `<div class="pair">${cell(call)}${side("call", call, max)}<span>${name}</span>${side("put", putScore, max)}${cell(putScore)}</div>`;
    }).join("")}<div class="pair total"><b>${score(today ? state.call_score : null)}</b><span>out of 13, signal at 9${state.gate ? `<br>Waiting: ${esc(GATE[state.gate] || state.gate)}` : ""}</span><b>${score(today ? state.put_score : null)}</b></div>${plan ? `<dl class="plan"><div><dt>Entry if ${name}</dt><dd>${num(plan.entry)}</dd></div><div><dt>Stop</dt><dd>${num(plan.stop)}</dd></div><div><dt>Target</dt><dd>${num(plan.tp1)}</dd></div></dl>` : ""}`;
}

/* ---- paper position, results, outcomes ---- */

/* A score from today's session. Before the first one, the stored score is yesterday's. */
const scoredToday = (s) => Boolean(s && s.evaluated_ts && !(s.gate_ts && s.gate_ts.slice(0, 10) !== s.evaluated_ts.slice(0, 10)));

/* How near each ETF is to a signal. Shown while nothing is open; a signal that
   arrives while a position is open is skipped. */
function nearness(etf) {
  const s = data.state.symbols[etf], scored = scoredToday(s);
  const best = scored ? Math.max(s.call_score, s.put_score) : 0;
  const side = !scored ? "" : s.call_score > s.put_score ? " call" : s.put_score > s.call_score ? " put" : "";
  const told = s && s.gate ? esc(PAUSE[s.gate] || s.gate)
    : !scored ? "not scored yet" : best >= NEEDED ? score(best) : `${score(best)} of ${NEEDED}`;
  return `<div class="near${s && s.gate ? " paused" : ""}" title="A signal needs ${NEEDED} out of ${MOST}"><b>${etf}${side}</b><span>${told}</span><div><i class="${best >= NEEDED ? "full" : ""}" style="width:${Math.min(100, 100 * best / NEEDED)}%"></i></div></div>`;
}

function drawPosition() {
  const { open_position: p, open_position_mark: mark, open_position_usd: value, open_marks: marks = [], recent_positions: past } = data.live;
  const box = $("position");
  box.classList.toggle("none", !p);
  if (!p) {
    const last = past[0];
    box.innerHTML = `<div><b>No open position</b><div class="faint">${
      !last ? "The first on-time SPY or QQQ signal with a live option quote opens one."
        : last.status === "unpriced" ? `Last trade: ${contract(last.option_ticker)}, no exit price found`
          : `Last trade: ${contract(last.option_ticker)}, ${EXIT[last.exit_reason].toLowerCase()}, ${usd(last.pnl_usd)}`}</div></div>${ETFS.map(nearness).join("")}`;
    return;
  }
  const up = p.direction === "CALL" ? 1 : -1;
  const at = (x) => Math.max(0, Math.min(100, 100 * up * (x - p.stop) / Math.abs(p.tp1 - p.stop)));
  const bids = marks.filter((m) => m.bid != null), all = [p.entry_ask, ...bids.map((m) => m.bid)];
  const low = Math.min(...all), high = Math.max(...all), y = (v) => 4 + 44 * (high - v) / (high - low || 1);
  box.innerHTML = `<div><b>${contract(p.option_ticker)}</b><div>${value == null ? "No option quote yet" : `${usd(value)} if sold now`}</div>
      <div class="faint">Paper, one contract, since ${clock(p.opened_at)}</div></div>
    <div><div class="ends"><span>Stop ${num(p.stop)}</span><span>${p.symbol} ${num(mark && mark.spot)}</span><span>Target ${num(p.tp1)}</span></div>
      <div class="track"><s class="loss" style="width:${at(p.entry_spot)}%"></s><s class="gain" style="width:${100 - at(p.entry_spot)}%"></s><i style="left:${at(p.entry_spot)}%" title="Entry ${num(p.entry_spot)}"></i>${mark && mark.spot != null ? `<i class="now" style="left:${at(mark.spot)}%" title="Now ${num(mark.spot)}"></i>` : ""}</div></div>
    <div><svg viewBox="0 0 200 52" height="52" width="100%" preserveAspectRatio="none" role="img" aria-label="Option bid since entry">${
      line(0, y(p.entry_ask), 200, y(p.entry_ask), 'stroke="#7f8189" stroke-dasharray="3 4" vector-effect="non-scaling-stroke"')}${
      path(pieces(bids.map((m, i) => [200 * i / Math.max(1, bids.length - 1), y(m.bid)])), 'stroke="#f4f4f6" stroke-width="1.5" vector-effect="non-scaling-stroke"')}</svg>
      <div class="faint">Paid ${num(p.entry_ask)}, bid now ${num(mark && mark.bid)}</div></div>`;
}

function drawResults() {
  const rows = data.live.results || [], paper = data.live.paper;
  $("results-note").textContent = rows.length
    ? `Bar: one trade. Line: total of ${plural(rows.length, "trade")}, ${signed(paper.total_usd_one_contract)} USD${paper.unpriced ? `, ${paper.unpriced} without an exit price` : ""}` : "USD with one contract, after costs";
  const height = 344, foot = 26;
  put("results", height, rows.length ? `Running paper result ${num(paper.total_usd_one_contract)} USD after ${rows.length} trades` : "No closed paper trades yet", (width) => {
    const plot = width - 58, values = rows.flatMap((r) => [r.pnl_usd, r.running_usd]);
    let low = Math.min(0, ...values), high = Math.max(0, ...values);
    if (!rows.length) { low = -100; high = 100; }
    const pad = (high - low) * 0.08; low -= low < 0 ? pad : 0; high += high > 0 ? pad : 0;
    const y = (v) => 6 + (height - foot - 6) * (high - v) / (high - low);
    const slot = plot / Math.max(rows.length, 12), x = (i) => (i + 0.5) * slot;
    let out = "";
    for (const v of steps(low, high, 4)) {
      out += line(0, y(v), plot, y(v), `class="grid"`) + text(plot + 8, y(v) + 4, v === 0 ? "0" : signed(v, 0));
    }
    out += line(0, y(0), plot, y(0), 'stroke="#7f8189"');
    if (!rows.length) return out;
    const bar = Math.max(1.5, Math.min(16, slot * 0.55));
    rows.forEach((r, i) => {
      out += rect(x(i) - bar / 2, y(Math.max(r.pnl_usd, 0)), bar, Math.max(1, Math.abs(y(r.pnl_usd) - y(0))),
        `fill="var(${r.pnl_usd >= 0 ? "--up" : "--down"})" opacity=".55"`);
    });
    out += path(pieces(rows.map((r, i) => [x(i), y(r.running_usd)])), 'stroke="#f4f4f6" stroke-width="2"');
    let shown = "", edge = -99;
    rows.forEach((r, i) => {
      const label = date(r.closed_at);
      if (label !== shown && x(i) - edge > 64 && x(i) < plot - 40) { out += text(x(i) - bar / 2, height - 6, label); edge = x(i); }
      shown = label;
    });
    out += `<circle cx="${x(rows.length - 1).toFixed(1)}" cy="${y(rows[rows.length - 1].running_usd).toFixed(1)}" r="3.5" fill="#f4f4f6"/>`;
    return out;
  }, rows.length ? "" : "The first result appears here when a paper trade closes.");
}

function drawOutcomes() {
  const { timing, decisions, signals } = data.live;
  const rows = [["Traded on paper", decisions.opened, "traded"], ["Skipped: a position was open", decisions.position_open],
    ["Skipped: no live option quote", decisions.no_live_option], ["IWM: recorded only", decisions.observe_only],
    ["Left out: found late", timing.late], ["Left out: target already hit", timing.target_hit],
    ["Left out: stop already hit", timing.stop_hit], ["Left out: no ETF price", timing.no_price]];
  $("funnel-note").textContent = plural(signals, "signal");
  $("funnel").innerHTML = rows.map(([name, n = 0, kind = ""]) => `<div class="outcome ${kind}"><span>${name}</span><b class="${n ? "" : "zero"}">${n}</b><div><i style="width:${signals ? 100 * n / signals : 0}%"></i></div></div>`).join("");
}

/* ---- the test, bars received, VIX, channels ---- */

function drawRule() {
  const rule = data.live.rule;
  if (!rule) { $("rule").innerHTML = `<div class="faint">Not available right now.</div>`; return; }
  const total = 240, done = rule.counted_sessions, looks = [40, 80, 160, 240];
  const results = Object.fromEntries(rule.looks.map((l) => [l.sessions, l.result]));
  const name = { COLLECTING: "Collecting", CONTINUE: "Continue", PASS: "Pass", STOP: "Stop", INCONCLUSIVE: "Inconclusive", INVALID: "Invalid" }[rule.verdict];
  $("rule-note").textContent = `${name}. ${plural(done, "counted session")}${rule.not_counted.length ? `, ${rule.not_counted.length} not counted` : ""}. ${rule.meaning}`;
  put("rule", 78, `${done} of 240 sessions counted`, (width) => {
    const slot = width / total, bar = Math.max(1, slot - 1.5);
    let out = "";
    for (let i = 0; i < total; i += 1) out += rect(i * slot, 24, bar, 22, `fill="${i < done ? "var(--accent)" : "var(--raised)"}"`);
    for (const look of looks) {
      const at = look * slot - 1, small = width < 640;
      out += line(at, 16, at, 54, 'stroke="#f4f4f6"');
      const label = small ? `${look}` : look === 40 ? "40, can only stop" : `${look} sessions`;
      const below = results[look] || (rule.due[look] ? `${small ? "" : "from "}${day(rule.due[look])}${rule.due[look].slice(0, 4) === "2027" && !small ? " 2027" : ""}` : "");
      out += text(at, 11, label, 'text-anchor="end" class="strong"') + text(at, 70, below, 'text-anchor="end"');
    }
    return out;
  });
}

function drawCoverage() {
  const cover = data.live.coverage;
  if (!cover) { $("coverage").innerHTML = ""; return; }
  const got = cover.bars.filter((b) => b === "in_time").length, missed = cover.bars.filter((b) => b === "missed").length;
  const share = Math.floor(100 * got / cover.bars.length);
  $("coverage-note").textContent = `${day(cover.date)}: ${got + missed ? `${share}% in time${missed ? `, ${missed} missed` : ""}` : "not started"}. A session needs ${100 * cover.needed}% to count.`;
  const fill = { in_time: "var(--up)", missed: "var(--warn)", waiting: "var(--raised)" };
  put("coverage", 44, `${got} of ${cover.bars.length} bars in time`, (width) => {
    const slot = width / cover.bars.length, start = Date.parse(cover.first_at);
    let out = "";
    cover.bars.forEach((state, i) => { out += rect(i * slot, 0, Math.max(1.5, slot - 2), 20, `rx="1" fill="${fill[state]}"`); });
    const every = width < 560 ? 24 : 12;
    for (let i = 0; i < cover.bars.length - 4; i += every) out += text(i * slot, 38, clock(new Date(start + i * 300000)));
    return out + text(width, 38, clock(new Date(start + cover.bars.length * 300000)), 'text-anchor="end"');
  });
}

function drawVix() {
  const points = data.live.vix_today || [], now = data.live.vix, market = data.live.market;
  $("vix-note").textContent = now ? `${num(now.value)} at ${when(now.quote_at)}` : "";
  put("vix", 176, now ? `VIX ${num(now.value)}` : "No VIX yet", (width) => {
    const plot = width - 58, values = points.map((p) => p.value);
    const middle = now ? now.value : 17;
    const low = Math.min(middle - 0.5, ...values), high = Math.max(middle + 0.5, ...values);
    const y = (v) => 6 + 142 * (high - v) / (high - low);
    let out = "";
    for (const v of steps(low, high, 3)) out += line(0, y(v), plot, y(v), 'class="grid"') + text(plot + 8, y(v) + 4, num(v, 1));
    if (points.length < 2) return out;
    /* After the close, closes_at already names the next session. */
    const first = Date.parse(points[0].quote_at), last = Date.parse(points[points.length - 1].quote_at), close = Date.parse(market.closes_at);
    const end = close - first > 43200000 ? last : Math.max(close, last);
    const x = (iso) => plot * (Date.parse(iso) - first) / (end - first || 1);
    out += path(pieces(points.map((p) => [x(p.quote_at), y(p.value)])), 'stroke="#f4f4f6" stroke-width="1.5"');
    return out + text(0, 172, clock(points[0].quote_at)) + text(plot, 172, clock(new Date(end)), 'text-anchor="end"');
  }, points.length > 1 ? "" : session().open ? "The line starts with the next readings." : `The line starts when the market opens${market ? `, ${when(market.opens_at)}` : ""}.`);
}

function drawChannels() {
  const channels = data.live.channels;
  $("channels-note").textContent = channels ? `checked ${clock(channels.at)}` : "";
  $("channels").innerHTML = channels ? channels.rows.map(([name, state, detail]) => `<li><span>${esc(name)}</span><span class="${STATE[state][1]}">${STATE[state][0]}</span><small>${esc(detail)}</small></li>`).join("")
    : `<li class="faint">The first check runs right after the start.</li>`;
}

/* ---- tables ---- */

const table = (heads, rows, empty) => (!rows.length ? `<div class="empty">${empty}</div>`
  : `<table><thead><tr>${heads.map(([h, c = ""]) => `<th scope="col" class="${c}">${h}</th>`).join("")}</tr></thead><tbody>${
    rows.map((r) => `<tr>${r.map((v, i) => `<td class="${heads[i][1] || ""}">${v}</td>`).join("")}</tr>`).join("")}</tbody></table>`);

function drawTables() {
  const { live, state } = data;
  $("signals").innerHTML = table([["Time"], ["Signal"], ["Found"], ["Result"], ["Contract"], ["Bid / ask", "num"], ["VIX", "num"]],
    live.recent_signals.slice(0, 12).map((s) => [when(s.first_seen_at), `${s.symbol} ${s.direction.toLowerCase()}`,
      `<span class="${s.timing === "on_time" ? "" : "warn"}">${TIMING[s.timing]}</span> <span class="faint">${s.lag_minutes < 60 ? `${num(s.lag_minutes, 1)} min` : `${num(s.lag_minutes / 60, 1)} h`}</span>`,
      DECISION[s.decision], contract(s.option_ticker), s.option_bid == null ? "–" : `${num(s.option_bid)} / ${num(s.option_ask)}`, num(s.vix, 1)]),
    `No signals since recording started${state.forward_start_utc ? ` on ${when(state.forward_start_utc)}` : ""}. Earlier ones are not added. A signal needs a score of 9 out of 13.`);
  $("trades").innerHTML = table([["Opened"], ["Contract"], ["Paid", "num"], ["Sold", "num"], ["Exit"], ["Result", "num"]],
    live.recent_positions.slice(0, 12).map((p) => [when(p.opened_at), contract(p.option_ticker), num(p.entry_ask), num(p.exit_bid),
      p.status === "open" ? "Open" : p.status === "unpriced" ? "No exit price" : `${EXIT[p.exit_reason]}, ${clock(p.closed_at)}`,
      p.pnl_usd == null ? "–" : usd(p.pnl_usd)]), "No paper trades yet.");
}

/* ---- page ---- */

function drawStatus() {
  const { live, state } = data, { open, from, to, now } = session(), quality = state.data_quality || {};
  const age = (Date.now() - Date.parse(live.updated_at)) / 1000;
  /* The first bar of the day is complete 5 minutes after the open; nothing is due before it. */
  const stopped = open && age > 150 && !(now < from + 420000);
  const next = !from ? "" : open ? `, closes ${clock(to)}` : from > now ? `, opens ${when(from)}` : "";
  const late = [...(quality.degraded_symbols || []), ...(quality.lagging_symbols || [])];
  $("status").innerHTML = `<span class="${open ? "up" : ""}">US market ${open ? "open" : "closed"}${next}</span>
    <span>VIX ${num(live.vix && live.vix.value)}</span><span class="${stopped ? "down" : ""}">Updated ${age > 43200 ? when(live.updated_at) : clock(live.updated_at)}</span>`;
  $("alert").textContent = stopped ? "No update for over two minutes. SubMOA may have stopped. Start it with: submoa start"
    : live.errors.length ? `Data problem: ${live.errors.join("; ")}`
      : late.length ? `Price bars are late or incomplete for ${late.join(", ")}. SubMOA asks again every minute.` : "";
  const held = live.open_position;
  document.title = held ? `${live.open_position_usd == null ? "Open" : signed(live.open_position_usd)} · ${contract(held.option_ticker)} · SubMOA` : "SubMOA";
  $("notes").textContent = `Times are Warsaw time. Results are for one contract after 0.65 USD commission each way, bought at the ask and sold at the bid. Running figures are not a verdict. SubMOA ${live.version}.`;
}

function drawSelected() { drawTabs(); drawPrice(); drawComponents(); }

function draw() {
  $("main").hidden = false;
  /* One panel that cannot be drawn must not take the others with it. */
  for (const part of [drawStatus, drawPosition, drawTabs, drawPrice, drawComponents, drawResults, drawOutcomes,
    drawRule, drawCoverage, drawVix, drawChannels, drawTables]) {
    try { part(); } catch (error) { console.error(part.name, error); }
  }
}

async function refresh() {
  const get = async (file, missing) => {
    const answer = await fetch(file, { cache: "no-store" });
    if (answer.ok) return answer.text();
    if (missing) return missing;
    throw new Error("starting");
  };
  let files;
  try {
    files = await Promise.all([get("/sniper_state.json"), get("/live_paper.json"), get("/chart.json", "{}")]);
  } catch (error) {
    $("alert").textContent = error.message === "starting" ? "SubMOA has just started. The first figures appear in a few seconds."
      : "SubMOA is not answering. Start it with: submoa start";
    if (!data) $("status").textContent = "";
    return;
  }
  /* Nothing new: leave the page alone, so selected text and the reading position stay. */
  if (files.join() === received) { drawStatus(); return; }
  received = files.join();
  const focused = document.activeElement && document.activeElement.dataset.etf;
  const [state, live, charts] = files.map((file) => JSON.parse(file));
  data = { state, live, charts };
  if (!chosen && data.live.open_position) selected = data.live.open_position.symbol;
  draw();
  if (focused) $("tabs").querySelector(`[data-etf="${selected}"]`).focus();
}

function choose(etf, focus) {
  chosen = selected = etf; cursor = null;
  sessionStorage.setItem("etf", etf);
  drawSelected();
  if (focus) $("tabs").querySelector(`[data-etf="${etf}"]`).focus();
}

$("tabs").addEventListener("click", (event) => {
  const button = event.target.closest("button");
  if (button) choose(button.dataset.etf, true);
});
$("tabs").addEventListener("keydown", (event) => {
  const move = { ArrowRight: 1, ArrowLeft: -1 }[event.key];
  if (move) { event.preventDefault(); choose(ETFS[(ETFS.indexOf(selected) + move + ETFS.length) % ETFS.length], true); }
});

const bars = () => (data && data.charts[selected] ? data.charts[selected].bars : []);
const point = (index) => { if (index !== cursor) { cursor = index; drawPrice(); } };
$("price").addEventListener("pointermove", (event) => {
  if (!bars().length) return;
  const box = $("price").getBoundingClientRect(), g = layout(data.charts[selected], box.width);
  const minute = 570 + 5 * Math.floor((event.clientX - box.left) / g.slot);
  const index = bars().findIndex((b) => b[0] === minute);
  point(index < 0 ? null : index);
});
$("price").addEventListener("pointerleave", () => point(null));
$("price").addEventListener("blur", () => point(null));
$("price").addEventListener("keydown", (event) => {
  const end = bars().length - 1, from = cursor ?? end + 1;
  const to = { ArrowRight: Math.min(end, from + 1), ArrowLeft: from - 1, Home: 0, End: end, Escape: null }[event.key];
  if (to === undefined || end < 0) return;
  event.preventDefault();
  point(to === null ? null : Math.max(0, to));
});

let width = innerWidth;
addEventListener("resize", () => { if (data && innerWidth !== width) { width = innerWidth; draw(); } });
refresh();
setInterval(refresh, 10000);
addEventListener("visibilitychange", () => { if (!document.hidden) refresh(); });
