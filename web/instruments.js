"use strict";
/* Every reading the program stores, drawn as the instrument it is.
   Display only: nothing here scores, judges or changes a result. A figure that is
   not in the stored files is not shown, and one that is not known stays a grey dash. */

/* Marks on the scales. They are the fixed numbers scanner.py scores with; a test
   compares CHOP with the scanner's own setting so the page cannot drift from it. */
const CHOP = 0.15;
const MARKS = { rsi: [28, 50, 72], near: 0.3, far: 1.5 };

const LADDER = [["pdh", "Prev. high"], ["pdl", "Prev. low"], ["orb_high", "Range high"], ["orb_low", "Range low"],
  ["open_price", "Day's open"], ["prior_open_price", "Prev. open"], ["vwap_upper", "VWAP upper band"], ["vwap", "VWAP"],
  ["vwap_lower", "VWAP lower band"], ["vah", "Value area high"], ["poc", "Most traded price"], ["val", "Value area low"]];
/* Four ranges stand side by side, so one look tells which of them hold the price. */
const LANES = [["pdl", "pdh"], ["orb_low", "orb_high"], ["val", "vah"], ["vwap_lower", "vwap_upper"]];
const LANE_OF = { pdh: 0, pdl: 0, orb_high: 1, orb_low: 1, vah: 2, poc: 2, val: 2, vwap_upper: 3, vwap: 3, vwap_lower: 3 };
const OUTCOME = { TP1: "target first", SL: "stop first", EOD: "held to the close", open: "still open" };
const TESTS = { A: "Score of 10 or more", B: "Found 11:00 to 13:00 New York", C: "MSFT, IWM and SPY only", D: "Option-price gate",
  E: "Break and retest of a level", F: "Option wall ahead", G: "Pullback into a gap", H: "Third signal in one group",
  J: "Volume and direction agree" };

const nice = (v, marks = [1, 2, 5, 10]) => { const power = 10 ** Math.floor(Math.log10(v)); return marks.map((m) => m * power).find((s) => s >= v * 0.999); };
const dash = `<span class="faint">–</span>`;
const known = (v, show) => (v == null ? dash : show(v));
const r = (v, d = 2) => `${signed(v, d)} R`;
const cap = (words) => words.charAt(0).toUpperCase() + words.slice(1);
const anchorAt = (x, width) => (x < 14 ? "" : x > width - 14 ? 'text-anchor="end"' : 'text-anchor="middle"');
/* A mark that glides: drawn where it belongs, named so the next drawing can move it. */
const glide = (key, kind, to, body, origin = "", from = null) => `<g data-m="${key}" data-kind="${kind}" data-to="${to}"${from == null ? "" : ` data-from="${from}"`} style="transform:${POSE[kind](to)}${origin ? `;transform-origin:${origin}` : ""}">${body}</g>`;

/* ---- readings behind the score ---- */

function drawReadings() {
  const state = data.state.symbols[selected], today = scoredToday(state), { open } = session();
  const paused = open && state && state.gate ? `, paused: ${GATE[state.gate] || state.gate}` : "";
  $("readings-title").textContent = `${selected} readings behind the score`;
  $("readings-at").textContent = today ? `${clock(state.evaluated_ts)} bar${state.evaluated_ts.slice(0, 10) === sessionDate(Date.now()) ? "" : `, ${date(state.evaluated_ts)}`}${paused}` : "with the first score";
  const ready = today && state.detail && state.levels;
  $("readings-body").hidden = !ready;
  $("readings-empty").hidden = Boolean(ready);
  if (!ready) return;
  if (drawReadings.etf !== selected) { if (drawReadings.etf) phase("ladder", "swap", 320); drawReadings.etf = selected; }
  mark("ladder");
  drawLadder(state);
  drawGauges(state);
}

/* Price among its levels: each level at its true height, each name on its own row. */
function drawLadder(state) {
  const levels = state.levels, price = state.price;
  const rows = LADDER.filter(([key]) => levels[key] != null).map(([key, name]) => ({ key, name, v: levels[key] }));
  rows.push({ key: "price", name: `${selected} at the bar`, v: price });
  rows.sort((a, b) => b.v - a.v);
  const step = 23, top = 6, height = 2 * top + rows.length * step, high = rows[0].v, low = rows[rows.length - 1].v;
  put("ladder", height, `${selected} ${num(price)} among its levels: ${rows.filter((row) => row.key !== "price").map((row) => `${row.name} ${num(row.v)}`).join(", ")}`, (width) => {
    const y = (v) => top + step / 2 + (height - 2 * top - step) * (high - v) / (high - low || 1), row = (i) => top + step / 2 + i * step;
    const lane = (i) => 2 + i * 12, axis = 52, start = 62, names = 88, small = width < 300;
    let out = line(axis, top, axis, height - top, 'stroke="var(--control)"');
    LANES.forEach(([from, to], i) => {
      if (levels[from] == null || levels[to] == null) return;
      const holds = price >= levels[from] && price <= levels[to];
      out += glide(`lane-${i}`, "sy", 1, rect(lane(i), y(levels[to]), 6, Math.max(2, y(levels[from]) - y(levels[to])), `rx="1" fill="var(${i === 3 ? "--vwap" : holds ? "--muted" : "--control"})"${i === 3 && !holds ? ' opacity=".45"' : ""}`), `0 ${y(price).toFixed(1)}px`);
    });
    for (const key of ["poc", "vwap"]) if (levels[key] != null) out += line(lane(LANE_OF[key]) - 2, y(levels[key]), lane(LANE_OF[key]) + 8, y(levels[key]), `stroke="var(${key === "vwap" ? "--text" : "--surface"})" stroke-width="1.5"`);
    for (const key of ["open_price", "prior_open_price"]) if (levels[key] != null) out += line(axis - 4, y(levels[key]), axis + 4, y(levels[key]), 'stroke="var(--muted)"');
    rows.forEach((item, i) => {
      const own = item.key === "price", from = own ? 0 : item.key in LANE_OF ? lane(LANE_OF[item.key]) + 8 : axis + 4;
      const at = y(item.v), to = row(i), bend = (start + names - 6) / 2;
      out += line(from, at, start, at, `stroke="var(${own ? "--text" : "--control"})"${own ? ' stroke-width="1.5"' : ' stroke-dasharray="1 3" stroke-linecap="round"'}`);
      out += path(`M${start},${at.toFixed(1)}C${bend},${at.toFixed(1)} ${bend},${to.toFixed(1)} ${names - 6},${to.toFixed(1)}`, `stroke="var(${own ? "--text" : "--control"})"${own ? ' stroke-width="1.5"' : ""}`);
      out += text(names, to + 4, item.name, own ? 'class="ink"' : 'class="muted"');
      out += text(width - (small ? 0 : 56), to + 4, num(item.v), 'text-anchor="end" class="ink"');
      if (!own && !small) out += text(width, to + 4, signed(item.v - price), 'text-anchor="end"');
    });
    return out;
  });
}

/* One horizontal scale: a line, its marks, a bar from the zero point and a needle. */
function scale(width, key, { low, high, marks, value, zero = null, tint = "--text" }) {
  const x = (v) => 1 + (width - 2) * Math.max(0, Math.min(1, (v - low) / (high - low))), base = 14;
  let out = line(0, base, width, base, 'stroke="var(--control)"');
  for (const [v, label, tall] of marks) {
    out += line(x(v), base - (tall ? 7 : 4), x(v), base + (tall ? 7 : 4), `stroke="var(${tall ? "--faint" : "--control"})"`);
    if (label != null) out += text(x(v), 38, label, anchorAt(x(v), width));
  }
  if (value == null) return out;
  if (zero != null) out += glide(`bar-${key}`, "sx", ((x(value) - x(zero)) / width).toFixed(4), rect(x(zero), base - 3, width, 6, `fill="var(${tint})" opacity=".55"`), `${x(zero).toFixed(1)}px 0`);
  return out + glide(`pin-${key}`, "x", x(value).toFixed(1), rect(-1.5, base - 10, 3, 20, 'rx="1" fill="var(--text)"'), "", x(zero ?? low).toFixed(1));
}

/* A count as that many squares: light on the left, dark on the right. */
function tally(width, left, right, names) {
  const size = 7, gap = 3, room = Math.max(1, Math.floor((width / 2 - 10) / (size + gap)));
  let out = "";
  [left, right].forEach((n, side) => {
    const from = side * width / 2, shown = Math.min(n, room * 2);
    for (let i = 0; i < shown; i += 1) out += rect(from + (i % room) * (size + gap), 2 + Math.floor(i / room) * (size + gap), size, size, `rx="1" fill="var(${side ? "--bar-down" : "--bar-up"})"`);
    if (!n) out += rect(from + 0.5, 2.5, size - 1, size - 1, 'rx="1" fill="none" stroke="var(--control)"');
    out += text(from, 38, `${names[side]}${n > shown ? `, ${shown} drawn` : ""}`);
  });
  return out;
}

/* Two or three named lamps: lit, half lit, or out. */
function lamps(width, items) {
  let out = "";
  items.forEach(([name, lit, word], i) => {
    const from = i * width / items.length;
    out += lit === 2 ? `<circle cx="${from + 6}" cy="10" r="5" fill="var(--text)"/>`
      : `<circle cx="${from + 6}" cy="10" r="4.5" fill="${lit ? "var(--other)" : "none"}" stroke="var(${lit ? "--other" : "--control"})"/>`;
    out += text(from + 18, 14, name, `class="${lit ? "ink" : "muted"}"`) + text(from + 18, 34, word);
  });
  return out;
}

function gauges(state) {
  const d = state.detail, levels = state.levels, price = state.price, chart = data.charts[selected];
  const swing = [d.hh && "higher high", d.hl && "higher low", d.lh && "lower high", d.ll && "lower low"].filter(Boolean);
  const side = levels.vwap == null ? 0 : price >= levels.vwap ? 1 : -1, distance = d.vwap_dist_atr == null ? null : (side || 1) * d.vwap_dist_atr;
  const reach = Math.max(2, Math.ceil(Math.abs(distance || 0)));
  const swept = /^(BSL|SSL) @ (.+)$/.exec(d.last_sweep || "");
  const span = nice(Math.max(Math.abs(d.macd_hist || 0) * 1.5, (d.atr || 0) * 0.05, 1e-6));
  const pool = nice(Math.max(d.liq_bsl || 0, d.liq_ssl || 0, 1), [1, 1.5, 2, 3, 4, 5, 6, 8, 10]);
  const dayRange = chart && chart.bars.length ? Math.max(...chart.bars.map((b) => b[2])) - Math.min(...chart.bars.map((b) => b[3])) : null;
  const way = (v) => (v == null ? "not known" : v > 0 ? "up" : v < 0 ? "down" : "flat");
  const last = state.latest_signal, { open } = session(), gate = open ? state.gate : null;
  const arrowMark = (x, v) => (v ? `<path d="M${x},${v > 0 ? 18 : 4}v${v > 0 ? -12 : 12}m-4.5,${v > 0 ? 5 : -5}l4.5,${v > 0 ? -5 : 5}l4.5,${v > 0 ? 5 : -5}" fill="none" stroke="var(--text)" stroke-width="1.5" stroke-linecap="round" stroke-linejoin="round"/>`
    : line(x - 5, 11, x + 5, 11, 'stroke="var(--faint)" stroke-width="1.5" stroke-linecap="round"'));
  const lead = state.edge == null ? null : (state.put_score > state.call_score ? 1 : -1) * state.edge;
  return [
    { key: "lead", name: "Lead", value: lead == null ? "–" : lead ? `${lead > 0 ? "Put" : "Call"} by ${score(state.edge)}` : "Level", note: `Call ${scoreCol(state.call_score)} to the left, put ${scoreCol(state.put_score)} to the right`,
      draw: (w) => {
        const mid = w / 2, reachTo = (v) => (mid - 1) * (v || 0) / MOST, base = 14;
        return line(0, base, w, base, 'stroke="var(--control)"') + line(mid, base - 7, mid, base + 7, 'stroke="var(--faint)"')
          + glide("bar-lead-call", "sx", (-reachTo(state.call_score) / w).toFixed(4), rect(mid, base - 3, w, 6, `fill="var(${lead < 0 ? "--bar-up" : "--bar-down"})"`), `${mid.toFixed(1)}px 0`)
          + glide("bar-lead-put", "sx", (reachTo(state.put_score) / w).toFixed(4), rect(mid, base - 3, w, 6, `fill="var(${lead > 0 ? "--bar-up" : "--bar-down"})"`), `${mid.toFixed(1)}px 0`)
          + [-1, 1].map((sign) => line(mid + sign * reachTo(NEEDED), base - 8, mid + sign * reachTo(NEEDED), base + 8, 'stroke="var(--signal)" stroke-width="1.5"') + text(mid + sign * reachTo(NEEDED), 38, "9", 'text-anchor="middle" class="signal"')).join("")
          + text(0, 38, "13") + text(mid, 38, "0", 'text-anchor="middle"') + text(w, 38, "13", 'text-anchor="end"');
      } },
    { key: "structure", name: "Market structure", value: swing.length ? cap(swing.join(", ")) : "No new swing", note: "Sketch of the last two swing highs and lows",
      draw: (w) => {
        const xs = [0.08, 0.36, 0.64, 0.92].map((f) => f * w), highTo = 12 + (d.hh ? -7 : d.lh ? 7 : 0), lowTo = 30 + (d.hl ? -7 : d.ll ? 7 : 0);
        return line(xs[1], 12, xs[3], 12, 'stroke="var(--control)" stroke-dasharray="1 3" stroke-linecap="round"') + line(xs[0], 30, xs[2], 30, 'stroke="var(--control)" stroke-dasharray="1 3" stroke-linecap="round"')
          + path(`M${xs[0].toFixed(1)},30L${xs[1].toFixed(1)},12L${xs[2].toFixed(1)},${lowTo}L${xs[3].toFixed(1)},${highTo}`, 'class="trace" pathLength="1" stroke="var(--text)" stroke-width="1.5"')
          + `<circle cx="${xs[2].toFixed(1)}" cy="${lowTo}" r="3" fill="var(--text)"/><circle cx="${xs[3].toFixed(1)}" cy="${highTo}" r="3" fill="var(--text)"/>`;
      } },
    { key: "break", name: "Break of structure", value: d.bos_up && d.bos_down ? "Up and down" : d.bos_up ? "Upward" : d.bos_down ? "Downward" : "None on this bar", note: "A close beyond the last swing",
      draw: (w) => [[d.bos_up, 1, "Up"], [d.bos_down, -1, "Down"]].map(([lit, dir, name], i) => {
        const from = i * w / 2, tone = lit ? "--text" : "--control";
        return line(from, 14, from + w / 2 - 16, 14, `stroke="var(${lit ? "--faint" : "--control"})" stroke-dasharray="3 3"`)
          + `<path d="M${from + 10},${dir > 0 ? 26 : 2}v${dir > 0 ? -22 : 22}m-4.5,${dir > 0 ? 5 : -5}l4.5,${dir > 0 ? -5 : 5}l4.5,${dir > 0 ? 5 : -5}" fill="none" stroke="var(${tone})" stroke-width="1.5" stroke-linecap="round" stroke-linejoin="round"/>`
          + text(from, 38, `${name}: ${lit ? "yes" : "no"}`, lit ? 'class="ink"' : "");
      }).join("") },
    { key: "ema", name: "EMA 9 and 20", value: d.ema9 == null || d.ema20 == null ? "–" : d.ema9 > d.ema20 ? "9 above 20" : d.ema9 < d.ema20 ? "9 below 20" : "Level", note: `EMA 9 ${num(d.ema9)}, EMA 20 ${num(d.ema20)}. Dot: the price`,
      draw: (w) => {
        const all = [d.ema9, d.ema20, price], gap = Math.max(Math.max(...all) - Math.min(...all), (d.atr || 0) * 0.2, 1e-6);
        const low = Math.min(...all) - gap * 0.2, high = Math.max(...all) + gap * 0.2, x = (v) => 1 + (w - 2) * (v - low) / (high - low), base = 20;
        return line(0, base, w, base, 'stroke="var(--control)"')
          + glide("bar-ema", "sx", ((x(d.ema9) - x(d.ema20)) / w).toFixed(4), rect(x(d.ema20), base - 3, w, 6, 'fill="var(--text)" opacity=".4"'), `${x(d.ema20).toFixed(1)}px 0`)
          + line(x(d.ema20), base - 8, x(d.ema20), base + 8, 'stroke="var(--muted)" stroke-width="1.5"') + text(x(d.ema20), 40, "20", anchorAt(x(d.ema20), w))
          + glide("pin-ema", "x", x(d.ema9).toFixed(1), rect(-1, base - 8, 2, 16, 'fill="var(--text)"') + text(0, 8, "9", `${anchorAt(x(d.ema9), w)} class="ink"`), "", x(d.ema20).toFixed(1))
          + glide("dot-ema", "x", x(price).toFixed(1), `<circle cx="0" cy="${base}" r="3.5" fill="var(--text)" stroke="var(--surface)" stroke-width="1.5"/>`);
      } },
    { key: "vwap", name: "Distance from VWAP", value: distance == null ? "–" : `${num(Math.abs(distance))} ATR ${side < 0 ? "below" : side > 0 ? "above" : "away"}`, note: `Marks at ${MARKS.near} and ${MARKS.far} ATR, scale to ${reach} ATR`,
      draw: (w) => scale(w, "vwap", { low: -reach, high: reach, value: distance, zero: 0, tint: "--vwap",
        marks: [[0, "VWAP", 1], [-MARKS.near], [MARKS.near], [-MARKS.far, `−${MARKS.far}`], [MARKS.far, `+${MARKS.far}`], [-reach], [reach]] }) },
    { key: "rsi", name: "RSI, 14 bars", value: num(d.rsi, 1), note: `Scored between ${MARKS.rsi[0]} and ${MARKS.rsi[2]}, split at ${MARKS.rsi[1]}`,
      draw: (w) => scale(w, "rsi", { low: 0, high: 100, value: d.rsi, zero: 50, marks: [[0, "0"], [MARKS.rsi[0], "28"], [MARKS.rsi[1], "50", 1], [MARKS.rsi[2], "72"], [100, "100"]] }) },
    { key: "macd", name: "MACD histogram", value: d.macd_hist == null ? "–" : signed(d.macd_hist, 3), note: "12, 26 and 9 bars",
      draw: (w) => scale(w, "macd", { low: -span, high: span, value: d.macd_hist, zero: 0, marks: [[-span, `−${span}`], [0, "0", 1], [span, `+${span}`]] }) },
    { key: "sweep", name: "Liquidity sweep", value: swept ? `Last: ${swept[1] === "BSL" ? "highs" : "lows"}, ${swept[2]}` : "None yet", note: "A wick through a swing that closed back inside",
      draw: (w) => lamps(w, [["Highs", d.sweep_bsl ? 2 : d.recent_sweep_bsl ? 1 : 0, d.sweep_bsl ? "on this bar" : d.recent_sweep_bsl ? "recently" : "not swept"],
        ["Lows", d.sweep_ssl ? 2 : d.recent_sweep_ssl ? 1 : 0, d.sweep_ssl ? "on this bar" : d.recent_sweep_ssl ? "recently" : "not swept"]]) },
    { key: "pools", name: "Untouched swings", value: `${num(d.liq_ssl, 0)} below, ${num(d.liq_bsl, 0)} above`, note: `Swing lows under the price, highs over it. Scale to ${pool}`,
      draw: (w) => {
        const mid = w / 2, reachTo = (n) => (mid - 1) * (n || 0) / pool, base = 14;
        return line(0, base, w, base, 'stroke="var(--control)"') + line(mid, base - 7, mid, base + 7, 'stroke="var(--faint)"')
          + glide("bar-pool-low", "sx", (-reachTo(d.liq_ssl) / w).toFixed(4), rect(mid, base - 3, w, 6, 'fill="var(--bar-down)"'), `${mid.toFixed(1)}px 0`)
          + glide("bar-pool-high", "sx", (reachTo(d.liq_bsl) / w).toFixed(4), rect(mid, base - 3, w, 6, 'fill="var(--bar-up)"'), `${mid.toFixed(1)}px 0`)
          + text(0, 38, "below") + text(mid, 38, "price", 'text-anchor="middle"') + text(w, 38, "above", 'text-anchor="end"');
      } },
    { key: "fvg", name: "Fair value gaps", value: `${num(d.fvg_bull, 0)} up, ${num(d.fvg_bear, 0)} down`, note: "Open gaps from the last 100 bars",
      draw: (w) => tally(w, d.fvg_bull || 0, d.fvg_bear || 0, ["up", "down"]) },
    { key: "zones", name: "Supply and demand", value: `${num(d.zones_demand, 0)} demand, ${num(d.zones_supply, 0)} supply`, note: "Untested zones from the last 100 bars",
      draw: (w) => tally(w, d.zones_demand || 0, d.zones_supply || 0, ["demand", "supply"]) },
    { key: "trend", name: "15 min and 1 h trend", value: `${cap(way(d.htf_15m))}, ${way(d.htf_1h)}`, note: "From finished 15 min and 1 h bars only",
      draw: (w) => [["15 min", d.htf_15m], ["1 h", d.htf_1h]].map(([name, v], i) => arrowMark(i * w / 2 + 7, v) + text(i * w / 2 + 20, 15, name, 'class="ink"') + text(i * w / 2, 38, way(v))).join("") },
    { key: "efficiency", name: "Trend efficiency", value: num(d.efficiency_ratio), note: `Paused as choppy under ${CHOP}, if also near VWAP`,
      draw: (w) => scale(w, "er", { low: 0, high: 1, value: d.efficiency_ratio, zero: 0, marks: [[0, "0"], [CHOP, String(CHOP), 1], [0.5, "0.5"], [1, "1"]] }) },
    { key: "atr", name: "ATR, 14 bars", value: num(d.atr), note: dayRange == null ? "The average range of one 5-minute bar" : "One bar's average range against the whole day's",
      draw: (w) => {
        const share = dayRange ? Math.min(1, d.atr / dayRange) : 1;
        return rect(0, 11, w, 6, 'rx="1" fill="var(--raised)"') + glide("bar-atr", "sx", share.toFixed(4), rect(0, 11, w, 6, 'rx="1" fill="var(--text)"'), "0 0")
          + text(0, 38, "0") + (dayRange == null ? "" : text(w, 38, num(dayRange), 'text-anchor="end"'));
      } },
    { key: "gate", name: "Scoring", value: gate ? "Paused" : "Every bar", note: gate === "throttle" && state.throttle_until ? `15 min after a signal, scores again at ${clock(state.throttle_until)}` : gate ? `${cap(GATE[gate] || gate)}. Last scored bar ${clock(state.evaluated_ts)}` : `No pause. Last scored bar ${clock(state.evaluated_ts)}`,
      draw: (w) => lamps(w, [["Opening", gate === "opening_range" ? 2 : 0, gate === "opening_range" ? "now" : ""], ["Pause", gate === "throttle" ? 2 : 0, gate === "throttle" ? "now" : ""], ["Choppy", gate === "chop" ? 2 : 0, gate === "chop" ? "now" : ""]]) },
    { key: "last", name: `Last ${selected} signal`, value: last ? `${last.direction === "PUT" ? "Put" : "Call"} ${scoreCol(last.score)}` : "None yet",
      note: last ? `${cap(OUTCOME[last.status] || last.status)}${last.r_multiple == null ? "" : `, ${r(last.r_multiple)}`}. Side tests: lit met, hollow not, dashed not known` : "Recorded from the first signal on",
      draw: (w) => (last ? chips(w, last) : "") }
  ];
}

/* Side tests E to J of one signal: met, not met, or not known. */
function chips(width, row) {
  const letters = ["e", "f", "g", "h", "j"], size = Math.min(30, (width - 4 * 6) / letters.length);
  return letters.map((letter, i) => {
    const v = row[`shadow_${letter}`], x = i * (size + 6), name = letter.toUpperCase();
    const box = v == null ? rect(x + 0.5, 4.5, size - 1, 21, 'rx="3" fill="none" stroke="var(--control)" stroke-dasharray="2 3"')
      : rect(x + 0.5, 4.5, size - 1, 21, `rx="3" fill="${v ? "var(--text)" : "none"}" stroke="var(${v ? "--text" : "--control"})"`);
    return `<g><title>${esc(TESTS[name])}: ${v == null ? "not known" : v ? "met" : "not met"}</title>${box}${text(x + size / 2, 19.5, name, `text-anchor="middle" style="fill:var(${v == null ? "--faint" : v ? "--ground" : "--muted"});font-weight:600"`)}</g>`;
  }).join("");
}

function drawGauges(state) {
  const cells = gauges(state);
  $("gauges").innerHTML = cells.map((cell) => `<div class="gauge"><div class="gauge-head"><h3><button class="plot-link" data-key="gauge-${cell.key}" data-study="${cell.key}" aria-label="Show ${esc(cell.name)} on chart">${esc(cell.name)}</button></h3><b data-live="g-${cell.key}">${esc(cell.value)}</b></div><div class="chart" id="g-${cell.key}" role="img"></div><p>${esc(cell.note)}</p></div>`).join("");
  for (const cell of cells) put(`g-${cell.key}`, 42, `${cell.name}: ${cell.value}`, cell.draw);
}

/* ---- signals in R: how far each went against, how far in favour, where it closed ---- */

function drawLedger() {
  const { state, live } = data, stats = state.forward_stats || {}, day = state.latest_session;
  const rows = [...(state.recent_signals || [])].sort((a, b) => a.signal_ts.localeCompare(b.signal_ts) || a.id - b.id);
  $("rledger-note").textContent = stats.signals ? `${plural(stats.signals, "signal")}, ${stats.closed} closed${rows.length < stats.signals ? `, the last ${rows.length} drawn` : ""}` : "";
  const tall = drawLedger.tall || 208;
  put("excursions", tall, stats.signals ? `${stats.closed} closed signals, mean ${stats.expectancy_r == null ? "not known" : r(stats.expectancy_r)}` : "No signals yet", (width) => {
    const plot = width - 44, top = 10, foot = 24, height = tall;
    let low = Math.min(-1, ...rows.map((s) => -(s.mae_r || 0))), high = Math.max(1, ...rows.map((s) => Math.max(s.mfe_r || 0, s.r_multiple || 0)));
    low = Math.floor(low - 0.15); high = Math.ceil(high + 0.15);
    const y = (v) => top + (height - top - foot) * (high - v) / (high - low), slot = plot / Math.max(rows.length, 12), x = (i) => (i + 0.5) * slot;
    let out = "";
    for (const v of steps(low, high, 5)) out += line(0, y(v), plot, y(v), 'class="grid"') + text(plot + 8, y(v) + 4, Math.abs(v) < 1e-6 ? "Entry" : v === -1 ? "Stop" : signed(v, 0));
    out += line(0, y(0), plot, y(0), 'stroke="var(--other)"') + line(0, y(-1), plot, y(-1), 'stroke="var(--control)" stroke-dasharray="1 4" stroke-linecap="round"');
    let shownDay = "", edge = -99;
    rows.forEach((s, i) => {
      const closed = s.r_multiple != null, told = `${s.symbol} ${s.direction.toLowerCase()}, ${when(s.signal_ts)}: ${s.mae_r == null ? "" : `${num(s.mae_r)} R against, ${num(s.mfe_r)} R in favour, `}${OUTCOME[s.status] || s.status}${closed ? `, ${r(s.r_multiple)}` : ""}`;
      let one = "";
      if (s.mae_r != null && s.mfe_r != null) one += glide(`run-${s.id}`, "sy", 1, line(x(i), y(-s.mae_r), x(i), y(s.mfe_r), 'stroke="var(--other)" stroke-width="2" stroke-linecap="round"'), `0 ${y(0).toFixed(1)}px`);
      if (closed) one += `<circle cx="${x(i).toFixed(1)}" cy="${y(s.r_multiple).toFixed(1)}" r="4" fill="var(${s.r_multiple > 0 ? "--text" : "--surface"})" stroke="var(${s.r_multiple > 0 ? "--surface" : "--text"})" stroke-width="1.5"/>`;
      out += `<g><title>${esc(told)}</title>${rect(x(i) - slot / 2, top, slot, height - top - foot, 'fill="transparent"')}${one}</g>`;
      const label = date(s.signal_ts);
      if (label !== shownDay && x(i) - edge > 60 && x(i) < plot - 30) { out += text(Math.max(0, x(i) - 6), height - 4, label); edge = x(i); }
      shownDay = label;
    });
    return out;
  }, rows.length ? "" : "The first signal appears here when it is recorded.");

  const kinds = [["tp1", "target first", "won"], ["sl", "stop first", "lost"], ["eod", "held to the close", "flat"], ["open", "still open", "open"]].filter(([key]) => stats[key]);
  const counted = live.ledger_r_counted || {}, left = live.ledger_r_left_out || {}, back = state.backfill_stats || {};
  const key = (mark, name) => `<span class="key"><svg width="14" height="12" aria-hidden="true">${mark}</svg>${name}</span>`;
  $("rledger-facts").innerHTML = `<div class="keys"${rows.length ? "" : " hidden"}>${key(line(7, 1, 7, 11, 'stroke="var(--other)" stroke-width="2" stroke-linecap="round"'), "Furthest against and in favour")}${
    key('<circle cx="7" cy="6" r="4" fill="var(--text)"/>', "Closed above entry")}${key('<circle cx="7" cy="6" r="3.5" fill="none" stroke="var(--text)" stroke-width="1.5"/>', "Closed below")}</div>${
    stats.signals ? `<div class="outcomes" aria-hidden="true">${kinds.map(([k, , kind]) => `<i class="${kind}" style="flex-grow:${stats[k]}"></i>`).join("")}</div>
    <div class="legend">${kinds.map(([k, name, kind]) => `<span class="${kind}">${stats[k]} ${name}</span>`).join("")}</div>` : ""}
    <dl class="facts">${[["Mean", known(stats.expectancy_r, r)], ["Total", known(stats.signals ? stats.total_r : null, r)], ["Gains to losses", known(stats.profit_factor, (v) => num(v))], ["Average score", known(stats.avg_score, scoreCol)]]
    .map(([k, v]) => `<div><dt>${k}</dt><dd>${v}</dd></div>`).join("")}</dl>
    <p class="fine">Found in time: ${counted.closed ?? "–"} closed, mean ${counted.mean_r == null ? "–" : r(counted.mean_r)}. Left out: ${left.closed ?? "–"}${left.mean_r == null ? "" : `, mean ${r(left.mean_r)}`}.${
    day ? ` On ${date(`${day.date}T12:00:00Z`)}: ${plural(day.signals, "signal")}, ${day.open} open, ${r(day.closed_r)} closed.` : ""}${
    back.signals ? ` Replayed history is kept apart: ${plural(back.signals, "signal")}${back.expectancy_r == null ? "" : `, mean ${r(back.expectancy_r)}`}.` : ""} R is the ETF's move in units of the distance to the stop, before any option price.</p>`;
  drawPremiumMove();
  /* Beside the side tests, the chart takes the height they leave free. */
  const box = $("rledger"), free = box.getBoundingClientRect().bottom - parseFloat(getComputedStyle(box).paddingBottom) - $("move").getBoundingClientRect().bottom;
  const fits = $("sidetests").offsetTop === box.offsetTop ? Math.round(Math.max(208, Math.min(340, tall + free))) : 208;
  if (Math.abs(fits - tall) > 8 && !drawLedger.again) { drawLedger.tall = fits; drawLedger.again = true; drawLedger(); drawLedger.again = false; }
}

/* Each closed paper trade: what the ETF did in R against what the option returned. */
function drawPremiumMove() {
  const trades = data.live.recent_positions.filter((p) => p.status === "closed" && p.move_r != null && p.premium_return != null), mean = data.live.paper.mean_return_on_premium;
  $("move-note").textContent = trades.length ? `${plural(trades.length, "trade")}${mean == null ? "" : `, mean return ${signed(100 * mean, 1)}%`}` : "";
  put("move", 176, trades.length ? `Option return against the ETF move for ${plural(trades.length, "paper trade")}` : "No closed paper trades yet", (width) => {
    const plot = width - 44, top = 10, foot = 24, height = 176;
    const reachX = Math.max(1.5, Math.ceil(Math.max(...trades.map((p) => Math.abs(p.move_r)), 0) + 0.2)), reachY = nice(Math.max(0.5, ...trades.map((p) => Math.abs(p.premium_return) * 1.15)));
    const x = (v) => plot * (v + reachX) / (2 * reachX), y = (v) => top + (height - top - foot) * (reachY - v) / (2 * reachY);
    let out = "";
    for (const v of [-reachY, -reachY / 2, 0, reachY / 2, reachY]) out += line(0, y(v), plot, y(v), 'class="grid"') + text(plot + 8, y(v) + 4, v ? `${signed(100 * v, 0)}%` : "0");
    for (let v = -Math.floor(reachX); v <= reachX; v += 1) out += text(x(v), height - 4, v ? r(v, 0) : "Entry", 'text-anchor="middle"') + line(x(v), top, x(v), height - foot, 'class="grid"');
    out += line(0, y(0), plot, y(0), 'stroke="var(--other)"') + line(x(0), top, x(0), height - foot, 'stroke="var(--other)"');
    if (mean != null && trades.length) out += line(0, y(mean), plot, y(mean), 'stroke="var(--muted)" stroke-dasharray="1 4" stroke-linecap="round"');
    for (const p of trades) out += `<g><title>${esc(`${contract(p.option_ticker)}, ${when(p.opened_at)}: ETF ${r(p.move_r)}, option ${signed(100 * p.premium_return, 1)}%, ${signed(p.pnl_usd)} USD`)}</title><circle cx="${x(p.move_r).toFixed(1)}" cy="${y(p.premium_return).toFixed(1)}" r="4.5" fill="var(${p.pnl_usd >= 0 ? "--up" : "--down"})" stroke="var(--surface)" stroke-width="1.5"/></g>`;
    return out;
  }, trades.length ? "" : "Appears with the first closed paper trade.");
}

/* ---- side tests: recorded beside the ledger, they change nothing ---- */

function drawSideTests() {
  const { state } = data, tests = state.shadow_stats || {}, all = (state.forward_stats || {}).signals || 0;
  const rows = Object.entries(tests).map(([key, t]) => {
    const letter = key[0], since = /from_(\d{4}-\d\d-\d\d)/.exec(key);
    const judged = t.evaluated != null, not = judged ? (t.not_qualifying ?? t.not_flagged ?? 0) : t.blocked != null ? t.blocked : Math.max(0, all - t.signals);
    const unknown = t.unknown || 0, met = t.signals, whole = met + not + unknown;
    const rest = ["not_flagged", "not_qualifying"].find((name) => t[`${name}_closed`] != null);
    return { letter, name: TESTS[letter] || key.slice(2).replace(/_/g, " "), since: since && since[1], met, not, unknown, whole, t, rest };
  });
  $("sidetests-note").textContent = rows.length ? "Recorded beside the ledger. They change no signal." : "";
  if (!rows.length) { $("sidetests-table").innerHTML = `<p class="empty">No side test has been recorded yet.</p>`; drawPremium(); return; }
  const bar = (row) => (row.whole ? `<span class="mix" aria-hidden="true">${[["met", row.met], ["not", row.not], ["unknown", row.unknown]].filter(([, n]) => n).map(([kind, n]) => `<i class="${kind}" style="flex-grow:${n}"></i>`).join("")}</span>` : `<span class="mix" aria-hidden="true"><i class="none"></i></span>`);
  const mean = (v, key) => {
    if (v == null) return `<span class="num mean" data-label="Mean">${dash}</span>`;
    const share = Math.max(-1, Math.min(1, v / 1.5)) / 2;
    return `<span class="num mean" data-label="Mean"><span class="swing" aria-hidden="true"><i data-m="mean-${key}" data-to="${share.toFixed(4)}" style="transform:scaleX(${share.toFixed(4)})"></i></span>${r(v)}</span>`;
  };
  const head = `<div class="row top" role="row"><span role="columnheader">Test</span><span role="columnheader">Signals that met it</span><span class="num" role="columnheader">Closed</span><span class="num" role="columnheader">Target first</span><span class="num" role="columnheader">Mean</span><span class="num" role="columnheader">Total</span></div>`;
  $("sidetests-table").innerHTML = `<div class="tests" role="table" aria-label="Side tests">${head}${rows.map((row) => {
    const t = row.t, parts = [`${row.met} met`, ...(row.not ? [`${row.not} not`] : []), ...(row.unknown ? [`${row.unknown} not known`] : [])];
    const other = !row.rest ? "" : t[`${row.rest}_closed`] ? `<small class="rest">The rest: ${t[`${row.rest}_closed`]} closed, mean ${t[`${row.rest}_expectancy_r`] == null ? "–" : r(t[`${row.rest}_expectancy_r`])}, total ${r(t[`${row.rest}_total_r`] || 0)}</small>` : `<small class="rest">The rest: none closed yet</small>`;
    return `<div class="row" role="row"><span class="test-name" role="rowheader"><b>${row.letter}</b><span>${esc(row.name)}${row.since ? `<small>from ${day(row.since)}</small>` : ""}</span></span>
      <span class="met-cell">${bar(row)}<small>${row.whole ? parts.join(", ") : "none yet"}</small></span>
      <span class="num" data-label="Closed">${t.closed}</span><span class="num" data-label="Target first">${t.tp1_winrate == null ? dash : `${(100 * t.tp1_winrate).toFixed(0)}%`}</span>${mean(t.expectancy_r, row.letter)}<span class="num" data-label="Total">${t.closed ? r(t.total_r) : dash}</span>${other}</div>`;
  }).join("")}</div>
  <div class="legend mix-key"><span class="met">Met the test</span><span class="not">Did not</span><span class="unknown">Not known, never counted as a no</span></div>`;
  drawPremium();
}

/* The option-price estimate of R. Without a timely option snapshot it stays unknown. */
function drawPremium() {
  const p = data.state.premium_stats;
  if (!p) { $("premium").innerHTML = ""; return; }
  const fact = (name, v) => `<div><dt>${name}</dt><dd>${known(v, r)}</dd></div>`;
  const whole = (p.snapshot_ok || 0) + (p.unknown || 0);
  $("premium").innerHTML = `<div class="plan-head"><h3>R after the option price, an estimate</h3><span>${p.from ? `from ${day(p.from)}` : ""}</span></div>
    <div class="met-cell">${whole ? `<span class="mix" aria-hidden="true">${p.snapshot_ok ? `<i class="met" style="flex-grow:${p.snapshot_ok}"></i>` : ""}${p.unknown ? `<i class="unknown" style="flex-grow:${p.unknown}"></i>` : ""}</span>` : ""}
      <small>${p.snapshot_ok} of ${p.signals} signals have an option snapshot, ${p.unknown} not known. ${p.closed_with_premium_r} closed with an estimate.</small></div>
    <dl class="facts five">${fact("Mean", p.expectancy_premium_r)}${fact("With commission", p.expectancy_premium_r_freedom24_adj)}${fact("With markup", p.expectancy_premium_r_markup_adj)}${fact("IV 5 lower", p.expectancy_premium_r_iv_minus5)}${fact("IV 5 higher", p.expectancy_premium_r_iv_plus5)}</dl>
    ${p.model ? `<details class="fine"><summary>How it is estimated</summary><p>${esc(cap(p.model))}. Spread, mean: ${p.avg_spread_pct_of_mid == null ? "not known" : `${num(p.avg_spread_pct_of_mid, 1)}% of the mid price`}. Rate fallbacks: ${p.rate_fallbacks ?? "–"}. Parity degraded: ${p.parity_degraded ?? "–"}, not known: ${p.parity_unknown ?? "–"}.</p></details>` : ""}`;
}

/* ---- price bars of each ETF, as the quality check stored them ---- */

function drawBars() {
  const quality = (data.state.data_quality || {}).symbols || {}, rows = ETFS.filter((etf) => quality[etf]).map((etf) => quality[etf]);
  $("bars").hidden = !rows.length;
  if (!rows.length) return;
  const age = (minutes) => (minutes == null ? "age not known" : minutes < 90 ? `${num(minutes, 0)} min old` : `${num(minutes / 60, 1)} h old`);
  $("bars").innerHTML = `<div class="plan-head"><h3>Price bars by ETF</h3><span>${esc(cap((rows[0].source || "").replace("_", ", ").replace(/(\d+)m$/, "$1 min")))}</span></div><div class="bar-rows">${rows.map((q) => {
    const share = q.expected_bars ? Math.min(1, q.received_bars / q.expected_bars) : 0, fine = q.status === "ok";
    const counts = [[q.missing_bars, "missing"], [q.lag_bars, "late"], [q.duplicate_bars, "repeated"], [q.zero_volume_bars, "without volume"]];
    return `<div class="bar-row"><div class="gauge-head"><h3>${esc(q.symbol)}</h3><b>${q.received_bars ?? "–"} of ${q.expected_bars ?? "–"} bars</b></div>
      <div class="meter${fine ? "" : " short"}" aria-hidden="true"><i data-m="bars-${esc(q.symbol)}" data-to="${share.toFixed(4)}" style="transform:scaleX(${share.toFixed(4)})"></i></div>
      <p><span class="ch-state ${fine ? "up" : "down"}">${fine ? "Complete" : cap(String(q.status))}</span>${counts.map(([n, name]) => `<span class="${n ? "some" : ""}">${n ?? "–"} ${name}</span>`).join("")}<span>newest ${age(q.last_bar_age_minutes)}</span></p>
      ${(q.issues || []).length ? `<p class="issues">${esc(q.issues.join("; "))}</p>` : ""}</div>`;
  }).join("")}</div>`;
}

/* ---- one signal, unfolded ---- */

function signalDetail(s, trade, row) {
  const none = `<span class="faint">–</span>`, fact = (name, v) => `<div><dt>${name}</dt><dd>${v}</dd></div>`;
  const sent = (v, show) => (v == null ? none : v === 0 ? `0 <small>as sent</small>` : show(v));
  const parts = row && row.components ? Object.entries(PARTS).filter(([key]) => row.components[key] > 0) : [];
  const tests = row ? ["e", "f", "g", "h", "j"].map((letter) => {
    const v = row[`shadow_${letter}`], why = (row[`shadow_${letter}_detail`] || {}).reason, name = letter.toUpperCase();
    return `<li class="${v == null ? "unknown" : v ? "met" : "not"}"><b>${name}</b><span>${esc(TESTS[name])}<small>${v == null ? "Not known" : v ? "Met" : "Not met"}${why ? `: ${esc(why)}` : ""}</small></span></li>`;
  }).join("") : "";
  return `<div class="unfold">
    <section><h3>ETF move in R</h3>${row ? `<div class="chart" id="run-${s.ledger_id}" role="img"></div><p>${row.mae_r == null ? "No outcome yet." : `Went ${num(row.mae_r)} R against and ${num(row.mfe_r)} R in favour. ${cap(OUTCOME[row.status] || row.status)}${row.r_multiple == null ? "" : `, ${r(row.r_multiple)}`}${row.bars_held ? ` after ${plural(row.bars_held, "bar")}` : ""}.`} After the option price: ${row.premium_r == null ? "not known" : r(row.premium_r)}.</p>` : `<p>Not in the stored list of recent signals.</p>`}</section>
    <section><h3>Score ${row ? scoreCol(row.score) : "–"}, by condition</h3>${row && row.components ? `<div class="segments" aria-hidden="true">${parts.map(([key]) => `<i style="flex-grow:${row.components[key]}"></i>`).join("")}<u style="flex-grow:${Math.max(0, MOST - row.score)}"></u></div>
      <p>${parts.map(([key, name]) => `${name} ${score(row.components[key])}`).join(", ")}.</p>` : `<p>${none}</p>`}</section>
    <section><h3>Option quote when found</h3><dl class="facts grid">${fact("Bid / ask", s.option_bid == null ? none : `${num(s.option_bid)} / ${num(s.option_ask)}`)}${fact("Quote age", s.option_age_s == null ? none : `${num(s.option_age_s, 1)} s`)}${
      fact("Implied volatility", sent(s.option_iv, (v) => `${num(100 * v, 1)}%`))}${fact("Delta", sent(s.option_delta, (v) => num(v)))}${fact("ETF price", num(s.spot))}${fact("Price the options imply", num(s.implied_spot))}${
      trade ? `${fact("Paid / sold", `${num(trade.entry_ask)} / ${trade.exit_bid == null ? "–" : num(trade.exit_bid)}`)}${fact("Option return", trade.premium_return == null ? none : `<span class="${tone(trade.premium_return)}">${signed(100 * trade.premium_return, 1)}%</span>`)}${fact("ETF move while held", trade.move_r == null ? none : r(trade.move_r))}` : ""}</dl></section>
    ${tests ? `<section><h3>Side tests</h3><ul class="checks">${tests}</ul></section>` : ""}</div>`;
}

/* The signal's own ruler in R: stop at −1, entry at 0, the targets, how far it travelled. */
function drawSignalDetail(s, trade, row) {
  if (!row) return;
  const risk = Math.abs(row.entry - row.stop) || 1, targets = [row.tp1, row.tp2, row.tp3].map((v) => Math.abs(v - row.entry) / risk);
  put(`run-${s.ledger_id}`, 52, `Stop at −1 R, targets at ${targets.map((v) => num(v)).join(", ")} R`, (width) => {
    const low = Math.min(-1, -(row.mae_r || 0)) - 0.12, high = Math.max(targets[2], row.mfe_r || 0) + 0.12, x = (v) => width * (v - low) / (high - low), base = 26;
    let out = line(0, base, width, base, 'stroke="var(--control)"');
    if (row.mae_r != null && row.mfe_r != null) out += glide(`went-${row.id}`, "sx", 1, rect(x(-row.mae_r), base - 3, x(row.mfe_r) - x(-row.mae_r), 6, 'rx="1" fill="var(--other)"'), `${x(0).toFixed(1)}px 0`);
    out += line(x(-1), base - 9, x(-1), base + 9, 'stroke="var(--down)" stroke-width="1.5"') + text(x(-1), 11, "Stop", `${anchorAt(x(-1), width)} class="down"`);
    out += line(x(0), base - 9, x(0), base + 9, 'stroke="var(--text)" stroke-width="1.5"') + text(x(0), 11, "Entry", 'text-anchor="middle" class="ink"');
    targets.forEach((v, i) => { out += line(x(v), base - 9, x(v), base + 9, 'stroke="var(--up)" stroke-width="1.5"') + text(x(v), 11, String(i + 1), 'text-anchor="middle" class="up"'); });
    for (let v = Math.ceil(low); v <= high; v += 1) out += text(x(v), 50, v ? signed(v, 0) : "0", anchorAt(x(v), width));
    if (row.r_multiple != null) out += `<circle cx="${x(row.r_multiple).toFixed(1)}" cy="${base}" r="4.5" fill="var(--text)" stroke="var(--surface)" stroke-width="1.5"/>`;
    return out;
  });
}
