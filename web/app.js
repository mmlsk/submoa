"use strict";
/* Draws what the program stored. It never scores or judges anything. */

const ETFS = ["SPY", "QQQ", "IWM"], TRADED = ["SPY", "QQQ"];
const NEEDED = 9, MOST = 13;
const TIMING = { on_time: "On time", late: "Late", target_hit: "Target already hit",
  stop_hit: "Stop already hit", no_price: "No ETF price" };
const DECISION = { opened: "Traded", position_open: "Skipped, one was already open", observe_only: "Recorded only",
  no_live_option: "Skipped, no live option quote" };
const PAUSE = { opening_range: "opening range", throttle: "15 min pause", chop: "choppy market" };
const GATE = { opening_range: "opening range", throttle: "15 min after a signal", chop: "choppy market" };
const EXIT = { TP1: "Target", SL: "Stop", TIME: "End of day" };
const PARTS = { structure: "Market structure", bos_mss: "Break of structure", ema_cross: "EMA 9 / 20",
  vwap: "Side of VWAP", orb: "Opening range", momentum_flip: "Momentum", liquidity_sweep: "Liquidity sweep",
  fvg: "Fair value gap", supply_demand: "Supply and demand", volume_profile: "Volume profile",
  pdh_pdl: "Previous high / low", open_price: "Day's open", htf_mtf_bias: "15 min / 1 h trend" };
const LEVELS = { pdh: "Prev. high", orb_high: "Range high", orb_low: "Range low", pdl: "Prev. low" };
const STATE = { ok: ["Working", "up"], problem: ["Problem", "down"], unknown: ["Not known yet", "faint"] };
const ROWS = 8;

const $ = (id) => document.getElementById(id);
const esc = (v) => String(v).replace(/[&<>"]/g, (c) => `&#${c.charCodeAt(0)};`);
const num = (v, d = 2) => (v == null ? "–" : Number(v).toFixed(d));
/* Scores keep their hundredths: 8.95 must not look like 9.
   score() is for inline prose; scoreCol() keeps fixed decimals for vertical alignment. */
const score = (v) => (v == null ? "–" : Number(v).toFixed(2).replace(/0$/, ""));
const scoreCol = (v) => (v == null ? "–" : Number(v).toFixed(2));
const signed = (v, d = 2) => `${v < 0 ? "−" : "+"}${Math.abs(v).toFixed(d)}`;
const tone = (v) => (v > 0 ? "up" : v < 0 ? "down" : "");
const money = (v) => `<span class="${tone(v)}">${v ? signed(v) : "0.00"}</span>`;
const plural = (n, word) => `${n} ${word}${n === 1 ? "" : "s"}`;
const warsaw = (iso, options) => new Date(iso).toLocaleString("en-GB", { timeZone: "Europe/Warsaw", ...options });
const clock = (iso) => warsaw(iso, { hour: "2-digit", minute: "2-digit" });
const date = (iso) => warsaw(iso, { day: "numeric", month: "short" });
const weekday = (iso) => warsaw(iso, { weekday: "long", day: "numeric", month: "long" }).replace(",", "");
const when = (iso) => `${date(iso)}, ${clock(iso)}`;
const day = (text) => date(`${text}T12:00:00Z`);
/* The New York date a moment belongs to, as 2027-01-04. */
const sessionDate = (iso) => new Date(iso).toLocaleDateString("en-CA", { timeZone: "America/New_York" });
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
/* +SPY.05JAN2027.C730 expires on 5 Jan. */
const expiry = (ticker) => {
  const m = /\.(\d+)([A-Z])([A-Z]+)\d+\./.exec(ticker || "");
  return m ? `${Number(m[1])} ${m[2]}${m[3].toLowerCase()}` : "–";
};
/* What all open positions are worth together; null if one has no quote yet. */
const openValue = (held) => (held.some((p) => p.usd_now == null) ? null : held.reduce((sum, p) => sum + p.usd_now, 0));

/* Until you pick an ETF, the chart follows the open position. */
let chosen = sessionStorage.getItem("etf"), selected = chosen || "SPY";
let data = null, cursor = null, received = "", all = false;
const unfolded = new Set();

/* ---- drawing helpers ---- */

const line = (x1, y1, x2, y2, extra = "") => `<line x1="${x1.toFixed(1)}" y1="${y1.toFixed(1)}" x2="${x2.toFixed(1)}" y2="${y2.toFixed(1)}" ${extra}/>`;
const text = (x, y, content, extra = "") => `<text x="${x.toFixed(1)}" y="${y.toFixed(1)}" ${extra}>${esc(content)}</text>`;
const rect = (x, y, w, h, extra = "") => `<rect x="${x.toFixed(1)}" y="${y.toFixed(1)}" width="${Math.max(w, 0).toFixed(1)}" height="${Math.max(h, 0).toFixed(1)}" ${extra}/>`;
const path = (points, extra) => `<path d="${points}" fill="none" stroke-linejoin="round" stroke-linecap="round" ${extra}/>`;
const arrow = (x, tip, up, extra) => `<path d="M${x.toFixed(1)},${tip.toFixed(1)}l-5.5,${9 * up}h11z" ${extra}/>`;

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

/* ---- motion: a mark glides from the value it had to the value it has ----
   Nothing waits for an animation: every mark is drawn in its final place first. */

const still = matchMedia("(prefers-reduced-motion: reduce)");
const EASE = "cubic-bezier(0.22, 1, 0.36, 1)";
const POSE = { x: (v) => `translateX(${v}px)`, y: (v) => `translateY(${v}px)`, sx: (v) => `scaleX(${v})`, sy: (v) => `scaleY(${v})` };
const was = new Map(), flight = new Map(), onScreen = new WeakSet();

/* Marks carry data-m (a stable name), data-to (the value) and data-kind (how it moves).
   A redraw in the middle of a move picks the move up where it was. */
function settle(root = document) {
  const now = performance.now();
  let order = 0;
  for (const el of root.querySelectorAll("[data-m]")) {
    const panel = el.closest(".panel");
    if (panel && !onScreen.has(panel)) continue;
    const key = el.dataset.m, kind = el.dataset.kind || "sx", to = Number(el.dataset.to);
    const first = !was.has(key), from = first ? Number(el.dataset.from ?? (kind[0] === "s" ? 0 : to)) : was.get(key);
    was.set(key, to);
    let run = flight.get(key);
    if (run && (run.to !== to || now > run.at + run.ms)) { flight.delete(key); run = null; }
    if (!run) {
      if (from === to) continue;
      run = { from, to, at: now + (first ? Math.min(order++, 16) * 18 : 0), ms: first ? 560 : 380 };
      flight.set(key, run);
    }
    if (still.matches || !el.animate) continue;
    el.animate([{ transform: POSE[kind](run.from) }, { transform: POSE[kind](run.to) }], { duration: run.ms, delay: run.at - now, easing: EASE, fill: "backwards" });
  }
}

/* A panel's marks move when it is first on screen, not while nobody is looking. */
const watcher = "IntersectionObserver" in window ? new IntersectionObserver((entries) => {
  for (const entry of entries) {
    if (!entry.isIntersecting) continue;
    watcher.unobserve(entry.target);
    onScreen.add(entry.target);
    settle(entry.target);
  }
}, { rootMargin: "0px 0px 120px 0px" }) : null;
function watch() {
  for (const panel of document.querySelectorAll("main .panel")) {
    if (onScreen.has(panel)) continue;
    if (!watcher || panel.getBoundingClientRect().top < innerHeight) onScreen.add(panel); else watcher.observe(panel);
  }
}

/* A short phase on one box: its class is on for a while, and --t says how far in it is,
   so parts drawn again in the middle carry on instead of starting over. */
const phases = new Map();
function phase(id, name, ms) {
  if (still.matches) return;
  phases.set(`${id} ${name}`, { id, name, at: performance.now(), ms });
  setTimeout(() => mark(id), ms + 30);
}
function mark(id) {
  const now = performance.now(), el = $(id);
  for (const [key, p] of phases) {
    if (p.id !== id) continue;
    const on = now < p.at + p.ms;
    if (el) { el.classList.toggle(p.name, on); el.style.setProperty("--t", `${Math.round(p.at - now)}ms`); }
    if (!on) phases.delete(key);
  }
}

/* A figure counts from what it showed to what it shows. */
const COUNT = { usd: (v) => signed(v), score: (v) => v.toFixed(2), price: (v) => v.toFixed(2) };
function count(el, from, to) {
  const show = COUNT[el.dataset.f], start = performance.now(), ms = 420;
  if (!show || still.matches || !Number.isFinite(from) || !Number.isFinite(to)) return;
  const step = (now) => {
    if (!el.isConnected) return;
    const p = Math.min(1, (now - start) / ms);
    el.textContent = show(p === 1 ? to : from + (to - from) * (1 - (1 - p) ** 3));
    if (p < 1) requestAnimationFrame(step);
  };
  step(start);
}
/* Run a drawing, then move what changed: figures count, marks glide. */
function moving(drawing) {
  const figures = () => new Map([...document.querySelectorAll("[data-live]")].map((el) => [el.dataset.live, el]));
  const before = new Map([...figures()].map(([key, el]) => [key, [el.textContent, el.dataset.n]]));
  drawing();
  for (const [key, el] of figures()) {
    if (!before.has(key) || before.get(key)[0] === el.textContent) continue;
    el.classList.add("fresh");
    if (el.dataset.n != null && before.get(key)[1] != null) count(el, Number(before.get(key)[1]), Number(el.dataset.n));
  }
  watch();
  settle();
}

/* A score from today's session. Before the first one, the stored score is yesterday's. */
const scoredToday = (s) => Boolean(s && s.evaluated_ts && !(s.gate_ts && s.gate_ts.slice(0, 10) !== s.evaluated_ts.slice(0, 10)));
const leading = (s) => (s.put_score > s.call_score ? "put" : "call");

/* ---- now: the open trade, or the day so far ---- */

function drawState() {
  const { open_positions: held, results = [], rule } = data.live;
  const box = $("state"), { open, from, now } = session();
  const chart = data.charts.SPY, shown = chart ? chart.date : sessionDate(Date.now());
  const trades = results.filter((r) => sessionDate(r.closed_at) === shown), total = trades.reduce((sum, r) => sum + r.pnl_usd, 0);
  const name = shown === sessionDate(Date.now()) ? "today" : `on ${day(shown)}`;
  const start = rule && rule.starts_at;
  const trial = start && Date.parse(start) > Date.now()
    ? `<p>${shown < sessionDate(start) && trades.length ? "Trial day, not counted. " : ""}Counting starts ${weekday(start)}, ${clock(start)}.</p>` : "";
  box.classList.toggle("held", held.length > 0);
  if (held.length) {
    const value = openValue(held), one = held.length === 1;
    const fact = (name, content) => `<div><dt>${name}</dt><dd>${content}</dd></div>`;
    box.innerHTML = `<div><h2>${one ? `${contract(held[0].option_ticker)} open since ${clock(held[0].opened_at)}` : `${held.length} positions open`}</h2>
      <div class="figure">${value == null ? "–" : `<span class="${tone(value)}" data-live="value" data-n="${value}" data-f="usd">${signed(value)}</span>`}<small>${value == null ? "no option quote yet" : "USD if sold now"}</small></div>
      <p>${trades.length ? `Closed ${name}: ${money(total)} USD, ${plural(trades.length, "trade")}.` : `Nothing closed ${name}.`}</p></div>${
      held.map((p) => `<section class="position">${one ? "" : `<h3>${contract(p.option_ticker)}<span>since ${clock(p.opened_at)}</span>${p.usd_now == null ? "" : `<b data-live="value-${p.symbol}">${money(p.usd_now)}</b>`}</h3>`}
        <div class="chart" id="scale-${p.symbol}" role="img"></div>
        <dl class="facts">${fact("Paid", num(p.entry_ask))}${fact("Bid now", `<span data-live="bid-${p.symbol}">${num(p.mark && p.mark.bid)}</span>`)}${fact("Best bid", num(p.best_bid))}${fact("Expires", expiry(p.option_ticker))}</dl></section>`).join("")}`;
    for (const p of held) drawScale(p);
    return;
  }
  const near = !open ? null : TRADED.map((etf) => [etf, data.state.symbols[etf]]).filter(([, s]) => scoredToday(s) && !s.gate)
    .map(([etf, s]) => ({ etf, side: leading(s), best: Math.max(s.call_score, s.put_score) })).sort((a, b) => b.best - a.best)[0];
  const words = !open ? (from > now ? `Opens ${weekday(from)}, ${clock(from)}.` : "")
    : near ? (near.best < NEEDED ? `${near.etf} ${near.side} is closest, ${score(NEEDED - near.best)} below a signal.` : `${near.etf} ${near.side} has reached a signal.`)
      : TRADED.some((etf) => scoredToday(data.state.symbols[etf])) ? "SPY and QQQ are paused. Scores return with the next bars."
        : data.live.coverage ? `First scores at ${clock(Date.parse(data.live.coverage.first_at) + 300000)}.` : "";
  box.innerHTML = `<h2>${open ? "No open position" : "Market closed"}</h2>
    <div class="figure"><span class="${tone(total)}" data-live="total"${trades.length ? ` data-n="${total}" data-f="usd"` : ""}>${trades.length ? signed(total) : "0.00"}</span><small>USD ${name}, ${trades.length ? plural(trades.length, "trade") : "no trades"}</small></div>
    ${words ? `<p>${words}</p>` : ""}${trial}`;
}

/* The stop-to-target ruler. The target is always on the right. */
function drawScale(p) {
  const up = p.direction === "CALL" ? 1 : -1, range = Math.abs(p.tp1 - p.stop);
  const spot = p.mark && p.mark.spot;
  put(`scale-${p.symbol}`, 70, `Stop ${num(p.stop)}, entry ${num(p.entry_spot)}, now ${num(spot)}, target ${num(p.tp1)}`, (width) => {
    const x = (v) => width * Math.max(0, Math.min(1, up * (v - p.stop) / range)), base = 34;
    let out = line(0, base, width, base, 'stroke="var(--control)"');
    for (const v of steps(Math.min(p.stop, p.tp1), Math.max(p.stop, p.tp1), 18)) out += line(x(v), base, x(v), base + 5, 'stroke="var(--control)"');
    const entry = x(p.entry_spot);
    if (spot != null) {
      const at = x(spot), good = up * (spot - p.entry_spot) >= 0;
      out += rect(Math.min(at, entry), base - 3, Math.abs(at - entry), 6, `fill="var(${good ? "--up" : "--down"})"`);
      out += rect(at - 1.5, base - 12, 3, 24, 'fill="var(--text)"');
      const half = 40, middle = Math.max(half, Math.min(width - half, at));
      out += text(middle, 13, `${p.symbol} ${num(spot)}`, 'text-anchor="middle" class="ink"');
    }
    out += line(entry, base - 7, entry, base + 9, 'stroke="var(--faint)"');
    out += line(0.5, base - 9, 0.5, base + 9, 'stroke="var(--down)"') + line(width - 0.5, base - 9, width - 0.5, base + 9, 'stroke="var(--up)"');
    if (entry > 110 && entry < width - 120) out += text(entry, 64, `Entry ${num(p.entry_spot)}`, 'text-anchor="middle"');
    return out + text(0, 64, `Stop ${num(p.stop)}`, 'class="muted"') + text(width, 64, `Target ${num(p.tp1)}`, 'text-anchor="end" class="muted"');
  });
}

/* ---- rulers: every ETF against the same 9-point line ---- */

function drawRulers() {
  const { open } = session();
  $("rulers").innerHTML = ETFS.map((etf) => {
    const chart = data.charts[etf], price = chart && chart.bars.length ? chart.bars[chart.bars.length - 1][4] : null;
    const change = price && chart.previous_close ? 100 * (price / chart.previous_close - 1) : null;
    const s = data.state.symbols[etf], scored = scoredToday(s), side = scored ? leading(s) : "";
    const best = scored ? s[`${side}_score`] : null, paused = Boolean(open && s && s.gate);
    const told = paused ? esc(PAUSE[s.gate] || s.gate) : !scored ? "not scored yet" : `${side === "put" ? "Put" : "Call"} ${scoreCol(best)}`;
    const parts = scored ? Object.entries(PARTS).filter(([key]) => s[`${side}_components`][key] > 0)
      .map(([key, name]) => `<i style="width:${100 * s[`${side}_components`][key] / MOST}%" title="${esc(name)} ${score(s[`${side}_components`][key])}"></i>`).join("") : "";
    if (etf === selected) $("view").setAttribute("aria-labelledby", `tab-${etf}`);
    return `<button role="tab" id="tab-${etf}" class="ruler${paused ? " paused" : best >= NEEDED ? " reached" : ""}" style="--i:${ETFS.indexOf(etf)}" aria-controls="view" data-etf="${etf}" data-key="${etf}" aria-selected="${etf === selected}" tabindex="${etf === selected ? 0 : -1}"><b>${etf}</b><span class="num price" data-live="price-${etf}"${price == null ? "" : ` data-n="${price}" data-f="price"`}>${num(price)}</span><span class="num">${change == null ? "" : `${signed(change)}%`}</span>${spark(s && s.closes)}<span class="track"><span class="fill" style="width:100%">${parts}</span></span><span class="told" data-live="told-${etf}">${told}</span></button>`;
  }).join("");
  mark("rulers");
  if ($("axis").childElementCount) return;
  let ticks = "";
  for (let v = 0; v <= MOST; v += 1) ticks += `<i class="${v === NEEDED ? "line" : v % 3 ? "" : "long"}" style="left:${100 * v / MOST}%"></i>`;
  for (const v of [0, 3, 6, NEEDED, MOST]) ticks += `<span class="${v === NEEDED ? "signal" : ""}" style="left:${100 * v / MOST}%">${v === NEEDED ? "9 signal" : v}</span>`;
  $("axis").innerHTML = `<em>last 48 bars</em><div>${ticks}</div>`;
}

/* The closes the scanner stored with the score, as one small line. */
function spark(closes) {
  if (!closes || closes.length < 2) return `<span class="spark"></span>`;
  const low = Math.min(...closes), high = Math.max(...closes), w = 64, h = 20;
  const at = (v, i) => `${(i * w / (closes.length - 1)).toFixed(1)},${(2 + (h - 4) * (high - v) / (high - low || 1)).toFixed(1)}`;
  return `<span class="spark"><svg width="${w}" height="${h}" viewBox="0 0 ${w} ${h}" aria-hidden="true"><path class="trace" pathLength="1" d="M${closes.map(at).join("L")}" fill="none" stroke="currentColor" stroke-width="1.25" stroke-linejoin="round" stroke-linecap="round"/></svg></span>`;
}

/* ---- the day on one time axis: price, score, VIX, bars received ---- */

function frame(chart, width) {
  const small = width < 560, right = small ? 56 : 64, plot = width - right, slot = plot / chart.slots;
  return { small, right, plot, slot, top: 8, price: (small ? 220 : 232) + room, half: small ? 42 : 46, x: (minute) => (minute - 570) / 5 * slot };
}

const minuteTime = (chart, minute) => clock(new Date(Date.parse(chart.opens_at) + (minute - 570) * 60000));
const minuteOf = (chart, iso) => 570 + (Date.parse(iso) - Date.parse(chart.opens_at)) / 60000;
const vixToday = (chart) => (data.live.vix_today || []).map((p) => [minuteOf(chart, p.quote_at), p.value])
  .filter(([minute]) => minute >= 570 && minute <= 570 + chart.slots * 5);
let slotWidth = 1, room = 0, drawn = "";

function drawPrice() {
  const chart = data.charts[selected];
  if (!chart || !chart.bars.length) {
    $("readout").innerHTML = "";
    $("price").innerHTML = `<div class="empty">No price bars yet. They arrive a few seconds after SubMOA starts.</div>`;
    return;
  }
  const { live } = data, held = live.open_positions.find((p) => p.symbol === selected);
  const signals = live.recent_signals.filter((s) => s.symbol === selected && s.signal_ts.slice(0, 10) === chart.date);
  const trades = live.recent_positions.filter((p) => p.symbol === selected && sessionDate(p.opened_at) === chart.date);
  const last = chart.bars[chart.bars.length - 1], vix = vixToday(chart);
  const cover = live.coverage && live.coverage.date === chart.date ? live.coverage : null;
  const under = (vix.length > 1 ? 84 : 0) + (cover ? 48 : 0) + 28;
  const g = frame(chart, $("price").clientWidth), half = g.half;
  slotWidth = g.slot;

  let low = Math.min(...chart.bars.map((b) => Math.min(b[3], b[5]))), high = Math.max(...chart.bars.map((b) => Math.max(b[2], b[5])));
  for (const t of trades) { low = Math.min(low, t.stop, t.tp1); high = Math.max(high, t.stop, t.tp1); }
  const span = high - low || 1;
  /* A level just outside the day's range is worth seeing; a distant one would flatten the bars. */
  for (const value of Object.values(chart.levels)) {
    if (value != null && value > high && value - high < span * 0.25) high = value;
    if (value != null && value < low && low - value < span * 0.25) low = value;
  }
  /* The first bars of a day would otherwise fill the whole height. */
  const extra = Math.max(0, last[4] * 0.004 - (high - low)) / 2;
  low -= extra; high += extra;
  const pad = (high - low) * 0.07 || 1;
  low -= pad; high += pad;
  const y = (v) => g.top + g.price * (high - v) / (high - low);
  const zero = g.top + g.price + 44 + half, s = (v) => zero - half * v / MOST;
  let bottom = zero + half;
  const height = bottom + under;

  /* A chart seen for the first time is drawn once, left to right. */
  if (drawn !== `${selected} ${chart.date}`) { drawn = `${selected} ${chart.date}`; phase("price", "enter", 760); }
  mark("price");
  put("price", height, `${selected} on ${day(chart.date)}: last price ${num(last[4])}, VWAP ${num(last[5])}, ${plural(signals.length, "signal")}, ${plural(trades.length, "paper trade")}. Use the arrow keys to read single bars.`, () => {
    let out = "";
    const tickX = g.plot + (g.small ? 8 : 10);
    for (const v of steps(low, high, g.small ? 4 : Math.round(g.price / 55))) {
      out += line(0, y(v), g.plot, y(v), 'class="grid"');
      if (Math.abs(y(v) - y(last[4])) > 18) out += text(tickX, y(v) + 4, num(v));
    }
    for (let m = 570; m <= 570 + chart.slots * 5; m += g.small ? 120 : 60) {
      if (m > 570) out += line(g.x(m), g.top, g.x(m), height - 24, 'class="grid"');
      out += text(g.x(m), height - 4, minuteTime(chart, m), m === 570 ? "" : m === 570 + chart.slots * 5 ? 'text-anchor="end"' : 'text-anchor="middle"');
    }

    /* Each paper trade as the box it was: entry to target, entry to stop, for as long as it ran. */
    let results = "";
    const placedLabels = [];
    for (const t of trades) {
      const from = g.x(minuteOf(chart, t.opened_at)), to = g.x(t.closed_at ? minuteOf(chart, t.closed_at) : last[0] + 5);
      const wide = Math.max(3, to - from), exit = t.exit_spot ?? (t.status === "open" && held && held.mark ? held.mark.spot : null);
      const edge = (v, colour) => rect(from, Math.min(y(v), y(t.entry_spot)), wide, Math.abs(y(v) - y(t.entry_spot)), `fill="var(${colour})" opacity=".22"`);
      out += edge(t.tp1, "--up") + edge(t.stop, "--down");
      if (t.pnl_usd != null) {
        const labelStr = signed(t.pnl_usd), halfW = Math.max(24, labelStr.length * 3.8 + 4);
        const free = t.pnl_usd > 0 ? t.stop : t.tp1, other = t.pnl_usd > 0 ? t.tp1 : t.stop;
        const below = free < t.entry_spot, middle = from + wide / 2;
        const clearOf = (cx, cy, anchor) => {
          const left = anchor === "start" ? cx : anchor === "end" ? cx - halfW * 2 : cx - halfW;
          const right = left + halfW * 2;
          if (left < 2 || right > g.plot - 4 || cy < g.top + 12 || cy > g.top + g.price - 4) return false;
          if (placedLabels.some((p) => !(right + 4 < p.left || left - 4 > p.right || Math.abs(cy - p.cy) > 14))) return false;
          const near = chart.bars.filter((b) => {
            const bx = g.x(b[0] + 2.5);
            return bx >= left - 6 && bx <= right + 6;
          });
          return !near.some((b) => Math.abs(y(b[5]) - (cy - 4)) < 13);
        };
        const candidates = [
          { x: middle, y: y(free) + (below ? 16 : -6), anchor: "middle" },
          { x: middle, y: y(other) + (below ? -6 : 16), anchor: "middle" },
          { x: from + wide + 6, y: y(free) + (below ? -4 : 13), anchor: "start" },
          { x: from - 6, y: y(free) + (below ? -4 : 13), anchor: "end" },
          { x: middle, y: y(free) + (below ? -4 : 13), anchor: "middle" }
        ];
        const pick = candidates.find((c) => clearOf(c.x, c.y, c.anchor)) || candidates[0];
        const left = pick.anchor === "start" ? pick.x : pick.anchor === "end" ? pick.x - halfW * 2 : pick.x - halfW;
        placedLabels.push({ left, right: left + halfW * 2, cy: pick.y });
        const anchorAttr = pick.anchor === "start" ? "" : `text-anchor="${pick.anchor}" `;
        results += text(pick.x, pick.y, labelStr, `${anchorAttr}class="halo ${tone(t.pnl_usd)}"`);
      }
      if (exit != null) results += line(from, y(t.entry_spot), from + wide, y(exit), 'stroke="var(--text)" stroke-width="1.5" stroke-dasharray="1 3" stroke-linecap="round"');
    }

    /* Names stand at the right, where the day's bars arrive last, and never on each other. */
    const used = [];
    let names = "";
    const level = (v, name, stroke, kind = "") => {
      out += line(0, y(v), g.plot, y(v), stroke);
      let at = y(v) - 5;
      while (used.some((u) => Math.abs(u - at) < 14)) at += 14;
      used.push(at);
      names += text(g.plot - 6, at, `${name} ${num(v)}`, `text-anchor="end" class="halo ${kind}"`);
    };
    if (held) {
      level(held.tp1, "Target", 'stroke="var(--up)"', "up");
      level(held.stop, "Stop", 'stroke="var(--down)"', "down");
    }
    for (const [key, name] of Object.entries(LEVELS)) {
      const v = chart.levels[key];
      if (v != null && v >= low && v <= high) level(v, name, 'stroke="var(--faint)" stroke-dasharray="1 4" stroke-linecap="round"');
    }

    const body = Math.max(2, Math.min(11, g.slot * 0.64)), at = (minute) => g.x(minute + 2.5);
    out += `<g class="sweep">`;
    for (const [minute, o, h, l, c] of chart.bars) {
      const colour = c >= o ? "var(--bar-up)" : "var(--bar-down)";
      out += line(at(minute), y(h), at(minute), y(l), `stroke="${colour}"`);
      out += rect(at(minute) - body / 2, y(Math.max(o, c)), body, Math.max(1, Math.abs(y(o) - y(c))), `fill="${colour}"`);
    }
    out += `</g>`;
    out += path(chart.bars.map((b, i) => `${i ? "L" : "M"}${at(b[0]).toFixed(1)},${y(b[5]).toFixed(1)}`).join(""), 'class="trace" pathLength="1" stroke="var(--vwap)" stroke-width="1.5"');
    out += results + names;
    for (const signal of signals) {
      const minute = Math.round(minuteOf(chart, signal.signal_ts)), bar = chart.bars.find((b) => b[0] === minute);
      if (!bar) continue;
      const up = signal.direction === "CALL" ? 1 : -1;
      out += arrow(at(minute), y(up > 0 ? bar[3] : bar[2]) + up * 6, up, signal.timing === "on_time" ? 'fill="var(--signal)"' : 'fill="var(--surface)" stroke="var(--faint)" stroke-width="1.5"');
    }

    /* Current price pill — centered inside the right lane so it never clips on 390px screens. */
    const pillX = g.plot + 4, pillW = g.right - 4;
    out += rect(pillX, y(last[4]) - 11, pillW, 22, 'rx="3" fill="var(--text)"');
    out += text(pillX + pillW / 2, y(last[4]) + 4, num(last[4]), 'text-anchor="middle" style="fill:var(--ground);font-weight:600"');

    /* Score: call grows up, put grows down. A bar that was not scored stays empty. */
    out += text(0, zero - half - 14, "Score", 'class="ink"') + text(tickX, s(NEEDED) + 4, "9 call", 'class="signal"') + text(tickX, s(-NEEDED) + 4, "9 put", 'class="signal"') + text(tickX, zero + 4, "0");
    out += `<g class="sweep">`;
    for (const b of chart.bars) {
      [b[6], b[7]].forEach((v, down) => {
        if (v) out += rect(at(b[0]) - body / 2, down ? zero + 1 : s(v), body, half * v / MOST - (down ? 1 : 0), `fill="var(${v >= NEEDED ? "--signal" : v >= Math.max(b[6], b[7]) ? "--bar-up" : "--bar-down"})"`);
      });
    }
    out += `</g>`;
    out += line(0, zero, g.plot, zero, 'stroke="var(--control)"');
    for (const v of [NEEDED, -NEEDED]) out += line(0, s(v), g.plot, s(v), 'stroke="var(--signal)" stroke-dasharray="1 4" stroke-linecap="round"');

    if (vix.length > 1) {
      const values = vix.map((p) => p[1]), least = Math.min(...values), most = Math.max(...values);
      const vy = (v) => bottom + 36 + 40 * (most - v) / (most - least || 1);
      out += text(0, bottom + 24, "VIX", 'class="ink"');
      out += line(0, bottom + 36, g.plot, bottom + 36, 'class="grid"') + line(0, bottom + 76, g.plot, bottom + 76, 'class="grid"');
      out += path(vix.map((p, i) => `${i ? "L" : "M"}${g.x(p[0]).toFixed(1)},${vy(p[1]).toFixed(1)}`).join(""), 'class="trace" pathLength="1" stroke="var(--muted)" stroke-width="1.5"');
      out += text(tickX, vy(most) + 4, num(most)) + (most - least > 0.005 ? text(tickX, vy(least) + 4, num(least)) : "");
      bottom += 84;
    }
    if (cover) {
      const got = cover.bars.filter((b) => b === "in_time").length, missed = cover.bars.filter((b) => b === "missed").length;
      const first = minuteOf(chart, cover.first_at), fill = { in_time: "var(--bar-down)", missed: "var(--down)", waiting: "var(--raised)" };
      out += text(0, bottom + 24, `Bars in time: ${got} of ${cover.bars.length}`, 'class="ink"');
      if (!g.small) out += text(g.plot, bottom + 24, missed ? `${missed} missed, ${Math.ceil(cover.needed * cover.bars.length)} needed for the day to count` : `${Math.ceil(cover.needed * cover.bars.length)} needed for the day to count`, 'text-anchor="end"');
      cover.bars.forEach((state, i) => { out += rect(g.x(first + i * 5) + 1, bottom + 34, g.slot - 2, 6, `rx="1" fill="${fill[state]}"`); });
    }
    const picked = chart.bars[cursor];
    if (picked) {
      const cx = at(picked[0]);
      out += line(cx, g.top, cx, height - 24, 'stroke="var(--text)" opacity=".45"');
      out += `<circle cx="${cx.toFixed(1)}" cy="${y(picked[4]).toFixed(1)}" r="3.5" fill="var(--text)" stroke="var(--surface)" stroke-width="1.5"/>`;
      out += `<circle cx="${cx.toFixed(1)}" cy="${y(picked[5]).toFixed(1)}" r="2.5" fill="var(--vwap)"/>`;
    }
    return out;
  });
  drawReadout(chart, vix, trades.length);
}

function drawReadout(chart, vix, trades) {
  const bar = chart.bars[cursor];
  const key = (mark, name) => `<span class="key"><svg width="14" height="12">${mark}</svg>${name}</span>`;
  const near = bar && vix.filter(([minute]) => minute <= bar[0] + 5).pop();
  $("readout").innerHTML = bar
    ? `<b>${minuteTime(chart, bar[0])}</b><span>Open ${num(bar[1])}</span><span>High ${num(bar[2])}</span><span>Low ${num(bar[3])}</span><span>Close ${num(bar[4])}</span><span>VWAP ${num(bar[5])}</span>${
      bar[6] == null ? `<span>Not scored: ${esc(GATE[bar[8]] || "waiting")}</span>` : `<span>Call ${scoreCol(bar[6])}</span><span>Put ${scoreCol(bar[7])}</span>`}${near ? `<span>VIX ${num(near[1])}</span>` : ""}`
    : `<b>${selected}, ${day(chart.date)}</b><span>5-minute bars</span>${key(line(0, 6, 14, 6, 'stroke="var(--vwap)" stroke-width="2"'), "VWAP")}${key(arrow(7, 10.5, -1, 'fill="var(--signal)"'), "Signal")}${
      trades ? key(rect(1, 0, 12, 6, 'fill="var(--down)" opacity=".45"') + rect(1, 6, 12, 6, 'fill="var(--up)" opacity=".45"'), "Paper trade, stop to target") : ""}`;
}

/* ---- score by condition ---- */

function drawComponents() {
  const state = data.state.symbols[selected], today = scoredToday(state);
  const first = data.live.coverage ? `first score at ${clock(Date.parse(data.live.coverage.first_at) + 300000)}` : "not scored yet";
  $("score-title").textContent = `${selected} score by condition`;
  $("score-at").textContent = today ? `${clock(state.evaluated_ts)} bar${state.evaluated_ts.slice(0, 10) === sessionDate(Date.now()) ? "" : `, ${date(state.evaluated_ts)}`}` : first;
  if (!state || !state.component_max) {
    $("components").innerHTML = `<div class="empty">The 13 conditions appear here after the first scan.</div>`;
    return;
  }
  const most = Math.max(...Object.values(state.component_max)), lead = today ? leading(state) : "";
  const part = (side, key) => (today ? state[`${side}_components`][key] : null);
  const track = (side, key, max) => {
    const share = Math.min(1, (part(side, key) || 0) / max);
    return `<div class="${side}${side === lead ? " lead" : ""}" style="width:${100 * max / most}%"><i data-m="part-${side}-${key}" data-to="${share.toFixed(4)}" style="transform:scaleX(${share.toFixed(4)})"></i></div>`;
  };
  const cell = (v) => `<b class="${v ? "" : "zero"}">${v ? scoreCol(v) : v == null ? "–" : "0"}</b>`;
  const total = (side, name) => {
    const v = today ? state[`${side}_score`] : null, figure = `<b data-live="${side}"${v == null ? "" : ` data-n="${v}" data-f="score"`}>${scoreCol(v)}</b>`;
    return `<div class="${v >= NEEDED ? "signal" : side === lead ? "" : "behind"}">${side === "call" ? `${name} ${figure}` : `${figure} ${name}`}</div>`;
  };
  /* The scanner stores by how much one side leads; equal scores lead nowhere. */
  const ahead = !today || state.edge == null ? "" : state.edge ? `${lead === "put" ? "Put" : "Call"} leads by ${score(state.edge)}` : "Level";
  const plan = today ? state.plan : null, name = plan && (plan.direction === "CALL" ? "call" : "put");
  const fact = (label, v) => `<div><dt>${label}</dt><dd>${num(v)}</dd></div>`;
  $("components").innerHTML = `<div class="sides">${total("call", "Call")}<span class="ahead" data-live="ahead">${ahead}</span>${total("put", "Put")}</div>${
    Object.entries(PARTS).map(([key, label]) => {
      const max = state.component_max[key];
      return `<div class="pair" title="${esc(label)}: at most ${score(max)}">${cell(part("call", key))}${track("call", key, max)}<span>${label}</span>${track("put", key, max)}${cell(part("put", key))}</div>`;
    }).join("")}<div class="plan"><div class="plan-head"><h3>${plan ? `Plan if ${name}` : "Plan"}</h3><span>${plan ? `Target 1 is ${num(plan.rr_tp1)} R away, ATR ${num(plan.atr)}` : "after the first score"}</span></div>
    <div class="chart" id="plan" role="img"></div>
    <dl class="facts five">${fact("Stop", plan && plan.stop)}${fact("Entry", plan && plan.entry)}${fact("Target 1", plan && plan.tp1)}${fact("Target 2", plan && plan.tp2)}${fact("Target 3", plan && plan.tp3)}</dl></div>`;
  drawPlan(plan);
}

/* The plan for the leading side: stop on the left, the three targets on the right,
   with the ATR as the unit under the line. */
function drawPlan(plan) {
  $("plan").hidden = !plan;
  if (!plan) return;
  const up = plan.direction === "CALL" ? 1 : -1, span = Math.abs(plan.tp3 - plan.stop) || 1;
  put("plan", 46, `Stop ${num(plan.stop)}, entry ${num(plan.entry)}, targets ${num(plan.tp1)}, ${num(plan.tp2)} and ${num(plan.tp3)}`, (width) => {
    const x = (v) => width * Math.max(0, Math.min(1, up * (v - plan.stop) / span)), base = 26, entry = x(plan.entry);
    let out = line(0, base, width, base, 'stroke="var(--control)"');
    out += `<g data-m="plan-risk" data-to="1" style="transform:scaleX(1);transform-origin:${entry.toFixed(1)}px 0">${rect(0, base - 3, entry, 6, 'fill="var(--down)" opacity=".42"')}</g>`;
    out += `<g data-m="plan-gain" data-to="1" style="transform:scaleX(1);transform-origin:${entry.toFixed(1)}px 0">${rect(entry, base - 3, x(plan.tp1) - entry, 6, 'fill="var(--up)" opacity=".55"')}${rect(x(plan.tp1), base - 3, width - x(plan.tp1), 6, 'fill="var(--up)" opacity=".22"')}</g>`;
    if (plan.atr > 0 && span / plan.atr < 40) {
      for (let v = plan.entry - up * plan.atr * Math.floor(up * (plan.entry - plan.stop) / plan.atr + 1e-6); up * (v - plan.tp3) <= 1e-6; v += up * plan.atr) out += line(x(v), base + 6, x(v), base + 11, 'stroke="var(--faint)"');
      out += text(width, base + 19, "1 mark is 1 ATR", 'text-anchor="end"');
    }
    out += line(0.5, base - 9, 0.5, base + 9, 'stroke="var(--down)" stroke-width="1.5"') + line(entry, base - 9, entry, base + 9, 'stroke="var(--text)" stroke-width="1.5"');
    [plan.tp1, plan.tp2, plan.tp3].forEach((v, i) => {
      const at = Math.min(width - 0.75, x(v));
      out += line(at, base - 9, at, base + 9, 'stroke="var(--up)" stroke-width="1.5"') + text(at, 11, String(i + 1), `text-anchor="${i === 2 ? "end" : "middle"}" class="up"`);
    });
    return out + text(0, 11, "Stop", 'class="down"') + (entry > 44 && x(plan.tp1) - entry > 26 ? text(entry, 11, "Entry", 'text-anchor="middle" class="ink"') : "");
  });
}

/* ---- signals and what became of them ---- */

function drawOutcomes() {
  const { timing, decisions, signals } = data.live;
  const left = ["late", "target_hit", "stop_hit", "no_price"].filter((key) => timing[key]);
  const rows = [["traded", decisions.opened, "traded"], ["skipped, one was already open", decisions.position_open, "skipped"],
    ["skipped, no live option quote", decisions.no_live_option, "skipped"], ["IWM, recorded only", decisions.observe_only, "watched"],
    ...left.map((key) => [`left out, ${{ late: "found late", target_hit: "target already hit", stop_hit: "stop already hit", no_price: "no ETF price" }[key]}`, timing[key], "left"])].filter((r) => r[1]);
  $("ledger-note").textContent = `${plural(signals, "signal")} since ${data.state.forward_start_utc ? date(data.state.forward_start_utc) : "the start"}`;
  $("outcomes").innerHTML = signals ? `<div class="outcomes" aria-hidden="true">${rows.map(([, n, kind]) => `<i class="${kind}" style="flex-grow:${n}"></i>`).join("")}</div>
    <div class="legend">${rows.map(([name, n, kind]) => `<span class="${kind}">${n} ${name}</span>`).join("")}${left.length ? "" : `<span class="none">0 left out</span>`}</div>` : "";
}

function drawSignals() {
  const { live, state } = data, rows = live.recent_signals.slice(0, all ? undefined : ROWS);
  if (!rows.length) {
    $("signals").innerHTML = `<div class="empty">No signals since recording started${state.forward_start_utc ? ` on ${when(state.forward_start_utc)}` : ""}. Earlier ones are not added. A signal needs a score of ${NEEDED} out of ${MOST}.</div>`;
    return;
  }
  const trades = Object.fromEntries(live.recent_positions.map((p) => [p.ledger_id, p]));
  const stored = Object.fromEntries((state.recent_signals || []).map((s) => [s.id, s]));
  const detail = typeof window.signalDetail === "function", unfold = [];
  const chartDate = (symbol) => (data.charts[symbol] || {}).date;
  let shown = "";
  const body = rows.map((s) => {
    const own = s.signal_ts.slice(0, 10), trade = s.decision === "opened" ? trades[s.ledger_id] : null, up = s.direction === "CALL" ? 1 : -1;
    const name = s.option_ticker ? contract(s.option_ticker) : `${s.symbol} ${s.direction.toLowerCase()}`;
    const what = trade ? (trade.status === "open" ? "Open now" : trade.status === "unpriced" ? "Closed, no exit price" : `${EXIT[trade.exit_reason]}, ${clock(trade.closed_at)}`)
      : s.timing !== "on_time" ? `Left out: ${TIMING[s.timing].toLowerCase()}` : DECISION[s.decision];
    const found = s.lag_minutes < 60 ? `${num(s.lag_minutes, 1)} min` : `${num(s.lag_minutes / 60, 1)} h`;
    const none = `<span class="faint">–</span>`, quote = s.option_bid == null ? none : `${num(s.option_bid)} / ${num(s.option_ask)}`, sold = trade && trade.exit_bid != null ? num(trade.exit_bid) : none;
    const value = trade && trade.pnl_usd != null ? money(trade.pnl_usd) : none;
    const ends = s.option_ticker && expiry(s.option_ticker) !== day(own) ? `<small title="Expires">${expiry(s.option_ticker)}</small>` : "";
    const icon = `<svg class="arrow" width="11" height="9" aria-hidden="true">${arrow(5.5, up > 0 ? 0 : 9, up, `fill="var(${s.timing === "on_time" ? "--signal" : "--other"})"`)}</svg>`;
    const mark = (stored[s.ledger_id] || {}).score, wide = detail && unfolded.has(s.ledger_id);
    if (wide) unfold.push([s, trade, stored[s.ledger_id]]);
    const fold = detail ? `<td class="fold"><button class="detail" data-key="detail-${s.ledger_id}" data-id="${s.ledger_id}" aria-expanded="${wide}" aria-controls="detail-${s.ledger_id}" title="${wide ? "Hide the details" : "Show the details"}"><svg width="12" height="12" viewBox="0 0 12 12" aria-hidden="true"><path d="M2.5 4.5 6 8l3.5-3.5" fill="none" stroke="currentColor" stroke-width="1.5" stroke-linecap="round" stroke-linejoin="round"/></svg><span>Details</span></button></td>` : "";
    let out = "";
    if (own !== shown) {
      const done = (live.results || []).filter((r) => sessionDate(r.closed_at) === own);
      out = `<tr class="date"><th colspan="10" scope="rowgroup">${weekday(`${own}T12:00:00Z`)}${done.length ? `<span>${plural(done.length, "trade")}, ${signed(done.reduce((sum, r) => sum + r.pnl_usd, 0))} USD</span>` : ""}</th></tr>`;
      shown = own;
    }
    return `${out}<tr><td class="wide">${clock(s.first_seen_at)}</td><td class="name">${icon}${own === chartDate(s.symbol)
      ? `<button class="find" data-key="find-${s.ledger_id}" data-etf="${s.symbol}" data-ts="${s.signal_ts}" title="Show in the chart">${name}</button>` : name}${ends}</td><td class="wide num">${scoreCol(mark)}</td><td class="wide num">${found}</td><td class="what">${what}</td><td class="wide num">${num(s.vix, 1)}</td><td class="quote num">${quote}${trade && trade.exit_bid != null ? `<span class="narrow">, sold ${sold}</span>` : ""}</td><td class="wide num">${sold}</td><td class="result num">${value}</td><td class="meta">${clock(s.first_seen_at)}, score ${scoreCol(mark)}, found after ${found}, VIX ${num(s.vix, 1)}</td>${fold}</tr>${
      wide ? `<tr class="unfolded" id="detail-${s.ledger_id}"><td colspan="10">${window.signalDetail(s, trade, stored[s.ledger_id])}</td></tr>` : ""}`;
  }).join("");
  const heads = [["Time"], ["Signal"], ["Score", 1], ["Found after", 1], ["What happened"], ["VIX", 1], ["Bid / ask", 1], ["Sold", 1], ["Result, USD", 1], ...(detail ? [["", 1]] : [])];
  const count = live.recent_signals.length;
  $("signals").innerHTML = `<table><thead><tr>${heads.map(([h, right]) => `<th scope="col"${right ? ' class="num"' : ""}>${h}</th>`).join("")}</tr></thead><tbody>${body}</tbody></table>${
    count > ROWS ? `<button class="more" data-key="more" aria-expanded="${all}">${all ? `Show the last ${ROWS}` : `Show all ${count}`}</button>` : ""}`;
  for (const row of unfold) window.drawSignalDetail(...row);
}

/* ---- paper results ---- */

function drawResults() {
  const rows = data.live.results || [], paper = data.live.paper, values = rows.map((r) => r.pnl_usd);
  const keyMark = `<span class="key"><svg width="14" height="10" aria-hidden="true">${line(0, 5, 14, 5, 'stroke="var(--text)" stroke-width="2"')}</svg>Running total</span>`;
  $("results-note").className = "meta-key";
  $("results-note").innerHTML = rows.length
    ? `${keyMark}<span>${plural(rows.length, "trade")}${paper.unpriced ? `, ${paper.unpriced} without an exit price` : ""}</span>`
    : "";
  $("results-facts").innerHTML = [["Total, USD", rows.length ? money(paper.total_usd_one_contract) : "–"], ["Won", rows.length ? `${values.filter((v) => v > 0).length} of ${rows.length}` : "–"],
    ["Average", rows.length ? signed(paper.total_usd_one_contract / rows.length) : "–"], ["Lowest", rows.length ? signed(Math.min(...values)) : "–"]].map(([k, v]) => `<div><dt>${k}</dt><dd>${v}</dd></div>`).join("");
  const pair = data.live.beside_same_day;
  $("beside").innerHTML = pair.pairs ? `The same ${plural(pair.pairs, "trade")} in the contract that expires the same day: ${money(pair.same_day_usd)}. In the next expiry: ${money(pair.next_day_usd)}.` : "";
  /* As tall as the panel beside it allows. */
  const own = $("results").parentElement, beside = [$("ledger"), $("conditions")].find((el) => el.offsetTop === own.offsetTop);
  const height = beside ? Math.max(196, Math.min(520, beside.offsetHeight - own.offsetHeight + $("results").offsetHeight)) : 220, topPad = 14, foot = 24;
  put("results", height, rows.length ? `Running paper result ${num(paper.total_usd_one_contract)} USD after ${plural(rows.length, "trade")}` : "No closed paper trades yet", (width) => {
    const plot = width - 48, every = rows.flatMap((r) => [r.pnl_usd, r.running_usd]);
    let low = Math.min(0, ...every), high = Math.max(0, ...every);
    if (!rows.length) { low = -100; high = 100; }
    const rawPad = (high - low) * 0.14 || 20;
    low -= low < 0 ? rawPad : 0;
    high += high > 0 ? rawPad : 0;
    const ticks = steps(low, high, Math.max(3, Math.round(height / 64)));
    if (ticks.length) {
      low = Math.min(low, ticks[0]);
      high = Math.max(high, ticks[ticks.length - 1]);
    }
    const y = (v) => topPad + (height - foot - topPad) * (high - v) / (high - low);
    const slot = plot / Math.max(rows.length, 6), x = (i) => (i + 0.5) * slot;
    let out = "";
    for (const v of ticks) out += line(0, y(v), plot, y(v), 'class="grid"') + text(plot + 8, y(v) + 4, Math.abs(v) < 1e-6 ? "0" : signed(v, 0));
    out += line(0, y(0), plot, y(0), 'stroke="var(--other)"');
    if (!rows.length) return out;
    const bar = Math.max(2, Math.min(22, slot * 0.48));
    rows.forEach((r, i) => { out += rect(x(i) - bar / 2, y(Math.max(r.pnl_usd, 0)), bar, Math.max(1, Math.abs(y(r.pnl_usd) - y(0))), `rx="1" fill="var(${r.pnl_usd >= 0 ? "--up" : "--down"})" opacity=".65"`); });
    out += path(rows.map((r, i) => `${i ? "L" : "M"}${x(i).toFixed(1)},${y(r.running_usd).toFixed(1)}`).join(""), 'stroke="var(--text)" stroke-width="2"');
    const end = rows.length - 1, ex = x(end), ey = y(rows[end].running_usd);
    out += `<circle cx="${ex.toFixed(1)}" cy="${ey.toFixed(1)}" r="3.5" fill="var(--text)" stroke="var(--surface)" stroke-width="1.5"/>`;
    let shown = "", edge = -99;
    rows.forEach((r, i) => {
      const label = date(r.closed_at);
      if (label !== shown && x(i) - edge > 60 && x(i) < plot - 36) { out += text(x(i) - bar / 2, height - 4, label); edge = x(i); }
      shown = label;
    });
    return out;
  }, rows.length ? "" : "The first result appears here when a paper trade closes.");
}

/* ---- the test, channels ---- */

function drawRule() {
  const rule = data.live.rule;
  if (!rule) { $("rule").innerHTML = `<div class="faint">Not available right now.</div>`; return; }
  const total = 240, done = rule.counted_sessions, looks = [40, 80, 160, 240];
  const results = Object.fromEntries(rule.looks.map((l) => [l.sessions, l.result]));
  const name = { COLLECTING: "Collecting", CONTINUE: "Continue", PASS: "Pass", STOP: "Stop", INCONCLUSIVE: "Inconclusive", INVALID: "Invalid" }[rule.verdict];
  const waiting = rule.starts_at && Date.parse(rule.starts_at) > Date.now();
  $("rule-note").textContent = waiting ? `Counting starts ${weekday(rule.starts_at)}, ${clock(rule.starts_at)}. Judged only at the four marks.`
    : `${name}. ${plural(done, "counted session")}${rule.not_counted.length ? `, ${rule.not_counted.length} not counted` : ""}. ${rule.meaning}`;
  put("rule", 86, `${done} of ${total} sessions counted`, (width) => {
    const slot = width / total, small = width < 640, narrow = width < 480, base = 56, bar = Math.max(1, Math.min(2, slot * 0.45));
    let out = "";
    for (let i = 1; i <= total; i += 1) {
      const tall = looks.includes(i) ? 0 : i % 10 ? 12 : 20;
      if (tall) out += rect(i * slot - bar, base - tall, bar, tall, `fill="var(${i <= done ? "--text" : "--control"})"`);
    }
    if (rule.starts_at && done < 12 && 40 * slot > 190) out += text(0, 13, "Start", 'class="ink"') + text(0, 76, `${date(rule.starts_at)} ${rule.starts_at.slice(0, 4)}`);
    let lastBottomEdge = -99;
    for (const look of looks) {
      const at = look * slot - 1;
      out += line(at, 22, at, base, `stroke="var(${results[look] || look > done ? "--muted" : "--text"})" stroke-width="2"`);
      const label = small ? `${look}` : look === 40 ? "40, can only stop" : `${look} sessions`;
      const due = rule.due[look], below = results[look] || (due ? `${small ? "" : "from "}${day(due)}${small ? "" : ` ${due.slice(0, 4)}`}` : "");
      const anchor = narrow && look < 240 ? "middle" : "end";
      const lx = narrow && look === 40 ? Math.max(24, at) : at;
      out += text(lx, 13, label, `text-anchor="${anchor}" class="ink"`);
      const estLeft = anchor === "middle" ? lx - below.length * 3.2 : lx - below.length * 6.4;
      if (!narrow || estLeft > lastBottomEdge + 6 || look === 240) {
        out += text(lx, 76, below, `text-anchor="${anchor}"`);
        lastBottomEdge = anchor === "middle" ? lx + below.length * 3.2 : lx;
      }
    }
    return done ? out + (looks.some((l) => Math.abs(l - done) * slot < 90) ? "" : text(done * slot, 76, `${done} counted`, 'text-anchor="middle" class="ink"')) : out;
  });
}

function drawChannels() {
  const channels = data.live.channels;
  $("channels-note").textContent = channels ? `checked ${clock(channels.at)}` : "";
  $("channels").innerHTML = channels ? channels.rows.map(([name, state, detail]) => `<li><b>${esc(name)}</b><span class="ch-state ${STATE[state][1]}">${STATE[state][0]}</span><small>${esc(detail)}</small></li>`).join("")
    : `<li class="faint">The first check runs right after the start.</li>`;
  if (typeof window.drawBars === "function") window.drawBars();
}

/* ---- page ---- */

function drawStatus() {
  const { live, state } = data, { open, from, to, now } = session(), quality = state.data_quality || {};
  const age = (Date.now() - Date.parse(live.updated_at)) / 1000;
  /* The first bar of the day is complete 5 minutes after the open; nothing is due before it. */
  const stopped = open && age > 150 && !(now < from + 420000);
  const next = !from ? "" : open ? `, closes ${clock(to)}` : from > now ? `, opens ${when(from)}` : "";
  const late = [...(quality.degraded_symbols || []), ...(quality.lagging_symbols || [])];
  $("status").innerHTML = `<span class="${open ? "open" : ""}">US market ${open ? "open" : "closed"}${next}</span>
    <span>VIX ${num(live.vix && live.vix.value)}</span><span class="${stopped ? "down" : ""}">Updated ${age > 43200 ? when(live.updated_at) : clock(live.updated_at)}</span>`;
  $("alert").textContent = stopped ? "No update for over two minutes. SubMOA may have stopped. Start it with: submoa start"
    : live.errors.length ? `Data problem: ${live.errors.join("; ")}`
      : late.length ? `Price bars are late or incomplete for ${late.join(", ")}. SubMOA asks again every minute.` : "";
  $("alert").classList.toggle("soft", !stopped && !live.errors.length);
  const held = live.open_positions, value = openValue(held);
  document.title = held.length ? `${value == null ? "Open" : signed(value)} · ${held.length === 1 ? contract(held[0].option_ticker) : `${held.length} open`} · SubMOA` : "SubMOA";
  $("notes-line").textContent = `Times are Warsaw time. Results are for one contract after 0.65 USD commission each way, bought at the ask and sold at the bid. Running figures are not a verdict. SubMOA ${live.version}.`;
  /* The notes the scanner and the paper trades store with their figures, word for word. */
  const notes = [...(live.note ? [live.note] : []), ...(state.notes || [])], list = notes.map((note) => `<li>${esc(note)}</li>`).join("");
  $("notes-more").hidden = !notes.length;
  $("notes-count").textContent = `Notes stored with the figures (${notes.length})`;
  if ($("notes-list").innerHTML !== list) $("notes-list").innerHTML = list;
  mark("status");
}

/* One panel that cannot be drawn must not take the others with it. */
const run = (parts) => { for (const part of parts) { try { part(); } catch (error) { console.error(part.name, error); } } };
/* The readings, the ledger in R and the side tests are drawn by instruments.js. */
const extra = (name) => (typeof window[name] === "function" ? [window[name]] : []);
const drawSelected = () => moving(() => run([drawRulers, drawComponents, drawPrice, ...extra("drawReadings")]));

function draw() {
  if ($("loading")) $("loading").hidden = true;
  if ($("main").hidden) { $("main").hidden = false; phase("rulers", "enter", 900); }
  moving(() => {
    room = 0;
    run([drawStatus, drawState, drawRulers, drawComponents, drawPrice, ...extra("drawReadings"), drawOutcomes, drawSignals, drawResults, ...extra("drawSideTests"), ...extra("drawLedger"), drawRule, drawChannels]);
    /* Two open positions make the left column taller; the chart takes up the rest. */
    room = Math.max(0, $("day").getBoundingClientRect().bottom - parseFloat(getComputedStyle($("day")).paddingBottom) - $("price").getBoundingClientRect().bottom);
    if (room > 8) run([drawPrice]); else room = 0;
  });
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
    if ($("loading")) $("loading").hidden = true;
    $("alert").classList.toggle("soft", error.message === "starting");
    $("alert").textContent = error.message === "starting" ? "SubMOA has just started. The first figures appear in a few seconds."
      : "SubMOA is not answering. Start it with: submoa start";
    if (!data) $("status").textContent = "";
    return;
  }
  /* Nothing new: leave the page alone, so selected text and the reading position stay. */
  if (files.join() === received) { drawStatus(); return; }
  received = files.join();
  const focused = document.activeElement && document.activeElement.dataset.key;
  const [state, live, charts] = files.map((file) => JSON.parse(file));
  data = { state, live, charts };
  if (session().open) phase("status", "beat", 900);
  if (!chosen && live.open_positions.length && !live.open_positions.some((p) => p.symbol === selected)) selected = live.open_positions[0].symbol;
  draw();
  if (focused) focusOn(ETFS.includes(focused) ? selected : focused);
}

const focusOn = (key) => { const el = document.querySelector(`[data-key="${key}"]`); if (el) el.focus({ preventScroll: true }); };

function choose(etf, focus) {
  chosen = selected = etf; cursor = null;
  sessionStorage.setItem("etf", etf);
  drawSelected();
  if (focus) focusOn(etf);
}

$("rulers").addEventListener("click", (event) => {
  const button = event.target.closest("button");
  if (button) choose(button.dataset.etf, true);
});
$("rulers").addEventListener("keydown", (event) => {
  const move = { ArrowDown: 1, ArrowRight: 1, ArrowUp: -1, ArrowLeft: -1 }[event.key];
  if (move) { event.preventDefault(); choose(ETFS[(ETFS.indexOf(selected) + move + ETFS.length) % ETFS.length], true); }
});
$("signals").addEventListener("click", (event) => {
  const button = event.target.closest("button");
  if (!button) return;
  if (button.dataset.key === "more") { all = !all; moving(() => run([drawSignals, drawResults])); focusOn("more"); return; }
  if (button.classList.contains("detail")) {
    const id = Number(button.dataset.id);
    const opened = !unfolded.delete(id);
    if (opened) unfolded.add(id);
    moving(() => run([drawSignals, drawResults]));
    const box = opened && document.querySelector(`#detail-${id} .unfold`);
    if (box) box.classList.add("just");
    focusOn(button.dataset.key);
    return;
  }
  choose(button.dataset.etf);
  const chart = data.charts[selected], minute = Math.round(minuteOf(chart, button.dataset.ts));
  point(chart.bars.findIndex((b) => b[0] === minute));
  $("day").scrollIntoView({ block: "nearest", behavior: matchMedia("(prefers-reduced-motion: reduce)").matches ? "auto" : "smooth" });
});

const bars = () => (data && data.charts[selected] ? data.charts[selected].bars : []);
const point = (index) => { if (index < 0) index = null; if (index !== cursor) { cursor = index; drawPrice(); } };
$("price").addEventListener("pointermove", (event) => {
  if (!bars().length) return;
  const minute = 570 + 5 * Math.floor((event.clientX - $("price").getBoundingClientRect().left) / slotWidth);
  point(bars().findIndex((b) => b[0] === minute));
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
/* The chart's height depends on the text around it, so draw again once the font is in. */
document.fonts.ready.then(() => { if (data) draw(); });
refresh();
setInterval(refresh, 10000);
addEventListener("visibilitychange", () => { if (!document.hidden) refresh(); });
