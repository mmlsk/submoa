"use strict";
/* Session controls and time-aligned readings. No scoring or outcome simulator. */
(() => {
  const overlays = {
    vwap: "Session VWAP", bands: "VWAP bands", ema9: "EMA 9", ema20: "EMA 20",
    orb: "Opening range", prior: "Prior high / low", open: "First closes", profile: "POC / VAH / VAL",
    swings: "Confirmed swings", bos: "Structure breaks", sweeps: "Liquidity sweeps",
    gaps: "Fair value gaps", zones: "Supply / demand", vix: "VIX", coverage: "Bar coverage"
  };
  const panes = {
    score: "Call / put score", rsi: "RSI 14", macd_hist: "MACD histogram", volume: "Volume",
    atr: "ATR 14", efficiency_ratio: "Efficiency", vwap_dist_atr: "VWAP distance · ATR",
    trend: "15 min / 1 h trend", pools: "Liquidity pools", gaps: "Open gaps", zones: "Demand / supply",
    off: "Price only"
  };
  const modes = { signals: "5m signals", paper: "Paper positions", plan: "What-if plans · 5m" };
  const context = { noise_area: "Trend-day label", rvol_orb: "First bar on high volume",
    all_agree: "All ETFs agree", event_orb: "First bar after a release" };
  const defaults = ["vwap", "ema9", "ema20", "orb", "vix", "coverage"];
  const storage = "submoa.chart.v1", root = $("view"), plot = $("price"), valid = Number.isFinite;
  const clipped = (v, lo, hi) => Math.min(hi, Math.max(lo, v));
  const minute = (chart, iso) => 570 + (Date.parse(iso) - Date.parse(chart.opens_at)) / 60000;
  const stamp = (chart, m) => Date.parse(chart.opens_at) + (m - 570) * 60000;
  const time = (chart, m) => clock(stamp(chart, m));
  const seconds = (iso) => warsaw(iso, { hour: "2-digit", minute: "2-digit", second: "2-digit" });
  const sameDay = (chart, iso) => iso && sessionDate(iso) === chart.date;
  const safeHtml = (id, html) => { if ($(id).innerHTML !== html) $(id).innerHTML = html; };
  const choice = (k, label) => `<option value="${k}">${esc(label)}</option>`;
  let saved;
  try { saved = JSON.parse(localStorage.getItem(storage)); } catch { /* private mode */ }
  let interval = [1, 5, 15].includes(saved?.minutes) ? saved.minutes : 5;
  let mode = Object.hasOwn({ ...modes, ...PARTS, ...context }, saved?.mode) ? saved.mode : "signals";
  let pane = Object.hasOwn({ ...panes, ...PARTS }, saved?.pane) ? saved.pane : "score";
  const layers = new Set(Array.isArray(saved?.layers) ? saved.layers.filter((k) => Object.hasOwn(overlays, k)) : defaults);
  let risk = saved?.risk !== false, active = null, pin = null, hover = null, view = null;
  let range = null, identity = "", drag = null, seriesKey = "", studyKey = "";
  let tape = null, polling = false, expireTimer = null;

  function remember() {
    try { localStorage.setItem(storage, JSON.stringify({ minutes: interval, mode, pane, layers: [...layers], risk })); }
    catch { /* All controls work without persistent storage. */ }
  }

  // Never turn a midpoint into an OHLC bar, a signal or a paper fill.
  function quote(symbol) {
    const q = tape?.quotes?.[symbol], age = q && Date.now() - Date.parse(q.at);
    if (!q || !session().open || !(age >= 0 && age <= 1000 * Math.min(30, tape.max_age_s))) return null;
    return q;
  }

  function scheduleExpiry() {
    clearTimeout(expireTimer);
    const now = Date.now();
    const deadlines = Object.values(tape?.quotes || {}).map((q) => Date.parse(q.at) + 30001);
    if (session().to) deadlines.push(session().to);
    const next = deadlines.filter((time) => time > now);
    if (next.length && !document.hidden && tape) {
      expireTimer = setTimeout(() => { run([draw]); scheduleExpiry(); }, Math.min(...next) - now);
    }
  }

  async function poll() {
    if (document.hidden || polling || !data) return;
    polling = true;
    try {
      if (!session().open) { if (!tape) return; tape = null; }
      else {
        const response = await fetch("/quotes.json", { cache: "no-store", signal: AbortSignal.timeout(6500) });
        tape = response.ok ? await response.json() : null;
      }
    } catch { tape = null; }
    finally { polling = false; }
    if (document.hidden) return;
    run([draw]);
    scheduleExpiry();
  }

  function records(base) {
    const owned = (e) => e.symbol === selected && sameDay(base, e.signal_ts);
    const trades = (data.live.recent_positions || []).filter((e) => e.symbol === selected && sameDay(base, e.opened_at))
      .map((p) => ({ kind: "paper", id: `paper-${p.id}`, start: minute(base, p.opened_at),
        end: p.closed_at ? minute(base, p.closed_at) : null, entry: p.entry_spot, exit: p.exit_spot,
        stop: p.stop, tp1: p.tp1, status: p.status === "closed" ? p.exit_reason : p.status, direction: p.direction,
        money: p.pnl_usd, ticker: p.option_ticker })).sort((a, b) => a.start - b.start);
    const timing = new Map((data.live.recent_signals || []).filter(owned).map((r) => [r.ledger_id, r]));
    const signals = (base.signals || [...timing.values()]).map((s) => {
      const note = timing.get(s.id ?? s.ledger_id);
      return { ...s, kind: "signals", id: `signal-${s.id ?? s.ledger_id}`, start: minute(base, s.signal_ts) + 5,
        end: s.outcome_ts ? minute(base, s.outcome_ts) + 5 : null,
        timing: note?.timing, decision: note?.decision };
    });
    const events = { signals, paper: trades, plan: [] };
    (base.studies || []).forEach((s, i) => {
      if (s.plan) events.plan.push({ ...s.plan, id: `plan-${base.bars[i][0]}`, kind: "plan", start: base.bars[i][0] + 5 });
    });
    for (const s of base.setups || []) {
      if (s.timeframe !== interval || !Object.hasOwn({ ...PARTS, ...context }, s.module)) continue;
      (events[s.module] ||= []).push({ ...s, kind: "module", id: `module-${s.id}`,
        start: s.entry_minute ?? (minute(base, s.signal_ts) + interval), end: s.exit_minute, tp1: s.target });
    }
    return events;
  }

  // The last four modules run only on five-minute bars. A chart with
  // another time base can still show the five-minute signal by its time.
  function controls(base, events) {
    if (interval !== 5 && Object.hasOwn(context, mode)) mode = "signals";
    if (interval !== 5 && pane === "score") pane = "volume";
    for (const el of $("chart-frames").children) {
      const tf = Number(el.dataset.frame);
      el.hidden = tf === 1 && base?.minute_enabled === false;
      el.setAttribute("aria-pressed", tf === interval);
      el.title = tf === 5 ? "Scanner candles" : tf === 1 ? "One-minute candles, collected in five-minute batches" : "Three completed five-minute candles";
    }
    const group = (name, body) => `<optgroup label="${name}">${body}</optgroup>`;
    const options = (items) => Object.entries(items).map(([k, name]) => {
      const unknown = (k === "signals" && base?.signals === null) || (!modes[k] && base?.setups == null);
      return choice(k, `${name} · ${unknown ? "?" : (events?.[k]?.length || 0)}`);
    }).join("");
    const series = group("Ledger and plans", options(modes)) + group(`Modules · ${interval}m`, options(PARTS))
      + (interval === 5 ? group("Context · 5m", options(context)) : "");
    if (series !== seriesKey) { $("strategy").innerHTML = series; seriesKey = series; }
    $("strategy").value = mode;
    const choices = Object.entries(panes).filter(([k]) => k !== "score" || interval === 5)
      .map(([k, name]) => choice(k, name)).join("")
      + group(`${interval === 5 ? "Score" : "Module"} contributions`, Object.entries(PARTS).map(([k, name]) => choice(k, `${name} · points`)).join(""));
    for (const id of ["chart-study", "quick-study"]) {
      if (choices !== studyKey) $(id).innerHTML = choices;
      $(id).value = pane;
    }
    studyKey = choices;
    $("risk-toggle").setAttribute("aria-pressed", risk);
    for (const item of document.querySelectorAll("[data-part]")) {
      item.setAttribute("aria-pressed", item.dataset.part === pane && interval === 5);
    }
    for (const box of $("layers").querySelectorAll("input")) box.checked = layers.has(box.value);
    $("open-tv").href = `https://www.tradingview.com/chart/?symbol=${selected === "QQQ" ? "NASDAQ" : "AMEX"}%3A${selected}&interval=${interval}`;
    $("open-tv").textContent = `Open ${selected} ${interval}m in TradingView`;
    $("open-minute").hidden = base?.minute_enabled !== false;
    $("open-minute").href = $("open-tv").href.replace(/interval=\d+$/, "interval=1");
  }

  function header(base, frame, q, preview) {
    const open = session().open, last = frame?.bars.at(-1);
    const dateLabel = base ? ` · ${day(base.date)}` : "";
    const close = last ? stamp(frame, last[0] + interval) : null;
    const old = open && base && base.date !== sessionDate(Date.now());
    const behind = close && open && Date.now() - close > (Math.max(interval, 5) + 2) * 60000;
    const label = !open ? "Market closed" : old ? "Prior session" : behind ? "Bars delayed" : "US session";
    const caption = close ? `Last close ${clock(close)}` : "No completed bar";
    const batch = interval === 1 ? " · 5m batches" : interval === 15 ? " · complete groups" : "";
    safeHtml("chart-header", `<b>${selected}${dateLabel}</b><span>${caption}${batch}</span><span class="${old || behind ? "down" : ""}">${label}</span>`);
    $("quote-line").hidden = !open;
    let message = tape?.state === "paused" ? "Quotes paused by provider" : "No fresh midpoint";
    if (q) {
      message = `<b>Mid ${num(q.mid, 3)}</b><span>Bid ${num(q.bid)} / Ask ${num(q.ask)}</span><span>Freedom24 · ${seconds(q.at)}</span>`;
      if (preview) message += `<span>Provisional · EMA 9 ${num(preview.ema9)} / 20 ${num(preview.ema20)} · RSI ${num(preview.rsi, 1)} · MACD ${num(preview.macd_hist, 3)}</span>`;
      else message += `<span>Quote only · waiting for adjacent candles</span>`;
    } else message = `<span>${message}. Showing completed bars only.</span>`;
    safeHtml("quote-line", message);
  }

  function describe(e) {
    if (e.kind === "plan") return "What-if · not a signal";
    if (e.kind === "paper") return `Paper · ${contract(e.ticker)} · ${e.status === "open" ? "Open" : e.status}${e.money == null ? "" : ` · ${signed(e.money)} USD`}`;
    if (e.kind === "module") {
      const state = e.barrier || (e.status === "no_entry" ? "No entry" : e.entry == null ? "Awaiting next bar" : "Open");
      return `Module · ${e.late ? "Late, not counted · " : ""}${state}`;
    }
    const state = e.status === "open" ? "Open" : e.status || "Outcome unavailable";
    return `Signal · ${TIMING[e.timing] || "Timing unknown"} · ${state}`;
  }

  function bracket(base, list, event) {
    const index = list.indexOf(event);
    $("prev-setup").disabled = index < 1;
    $("next-setup").disabled = index < 0 || index === list.length - 1;
    if (!event) {
      const unknown = (!modes[mode] && base?.setups == null) || (mode === "signals" && base?.signals === null);
      const label = unknown ? "Records unavailable" : mode === "paper" ? "No paper position" : mode === "plan" ? "No scored bar" :
        mode === "signals" ? "No recorded signal" : "No recorded setup";
      safeHtml("setup", `<span>${label} for this session.</span>${mode !== "plan" && base?.studies?.some((s) => s.plan) ? '<button data-study="plan" class="plot-link">Inspect a what-if plan</button>' : ""}`);
      return;
    }
    const reason = describe(event);
    const end = valid(event.end) ? ` to ${time(base, event.end)}` : "";
    const levels = [["In", "entry", ""], ["SL", "stop", "down"], ["TP1", "tp1", "up"], ["TP2", "tp2", ""], ["TP3", "tp3", ""]]
      .filter(([, key]) => risk && valid(event[key]))
      .map(([name, key, tone]) => `<span class="${tone}">${name} <b>${num(event[key])}</b></span>`).join("");
    const title = event.decision ? DECISION[event.decision] || "Not traded" : "ETF prices. Only the first target resolves a signal.";
    safeHtml("setup", `<span>${index + 1}/${list.length}</span><b class="${event.kind === "signals" && event.timing === "on_time" ? "signal" : ""}">${esc(event.direction)} ${time(base, event.start)}${end}</b><span title="${esc(title)}">${esc(reason)}</span>${levels}`);
  }

  const compact = (n) => !valid(n) ? "–" : n >= 1e6 ? `${num(n / 1e6, 2)}M` : n >= 1e3 ? `${num(n / 1e3, 1)}k` : num(n, 0);
  function readout(bar) {
    const { frame, study, panel, layerInfo } = view;
    const row = study.get(bar[0]) || {};
    const value = (name, amount, style = "") => `<span ${style}>${name} <b>${amount}</b></span>`;
    const first = `<b>${pin != null ? "Pinned " : ""}${time(frame, bar[0])}</b>`
      + ["O", "H", "L", "C"].map((x, i) => value(x, num(bar[i + 1]))).join("") + value("Vol", compact(row.volume));
    const key = layerInfo.map(([k, name, color, dotted]) => value(name, num(k === "vwap" ? bar[5] : row[k]),
      `class="series-key${dotted ? " dashed" : ""}" style="--series:${color}"`)).join("");
    const reason = bar[8] && GATE[bar[8]] ? `Not scored: ${GATE[bar[8]]}` : "";
    const read = reason && (pane === "score" || panel?.pair) ? "" : panel?.reading(bar, row);
    safeHtml("readout", `<div>${first}</div><div>${key}${read ? `<span>${esc(read)}</span>` : ""}${reason ? `<span>${esc(reason)}</span>` : ""}</div>`);
    $("bar-detail").hidden = pin == null;
    $("follow").hidden = pin == null && !range && !active;
    if (pin == null) return;
    const stat = (label, amount) => `<div><dt>${esc(label)}</dt><dd>${esc(amount)}</dd></div>`;
    const swing = [row.hh && "HH", row.hl && "HL", row.lh && "LH", row.ll && "LL"].filter(Boolean);
    const tech = [["Volume", valid(row.volume) ? row.volume.toLocaleString("en-GB") : "–"],
      ["Open range H / L", `${num(row.orb_high)} / ${num(row.orb_low)}`],
      ["Prior high / low", `${num(row.pdh)} / ${num(row.pdl)}`],
      ["First close / prior", `${num(row.open_price)} / ${num(row.prior_open_price)}`],
      ["EMA 9 / 20", `${num(row.ema9)} / ${num(row.ema20)}`], ["VWAP", num(bar[5])],
      ["RSI / MACD", `${num(row.rsi)} / ${num(row.macd_hist, 3)}`], ["ATR / efficiency", `${num(row.atr)} / ${num(row.efficiency_ratio)}`],
      ["VWAP ±1σ", `${num(row.vwap_lower)} / ${num(row.vwap_upper)}`], ["Trend 15m / 1h", [row.htf_15m, row.htf_1h].map((n) => n == null ? "–" : n ? n > 0 ? "Up" : "Down" : "Flat").join(" / ")],
      ["High / low swing", `${num(row.swing_high)} / ${num(row.swing_low)}`], ["POC / VAH / VAL", `${num(row.poc)} / ${num(row.vah)} / ${num(row.val)}`],
      ["High / low pools", `${num(row.liq_bsl, 0)} / ${num(row.liq_ssl, 0)}`], ["Swept", row.sweep_bsl == null ? "–" : [row.sweep_bsl && "High", row.sweep_ssl && "Low"].filter(Boolean).join(" / ") || "Neither"],
      ["Break of structure", row.bos_up == null ? "–" : row.bos_up ? "Up" : row.bos_down ? "Down" : "None"],
      ["FVG up / down", `${num(row.fvg_bull, 0)} / ${num(row.fvg_bear, 0)}`],
      ["Demand / supply", `${num(row.zones_demand, 0)} / ${num(row.zones_supply, 0)}`],
      ["Structure", row.hh == null ? "–" : swing.join(" / ") || "No new swing"],
      ["Distance in ATR", num(row.vwap_dist_atr)], ["VWAP side", bar[5] == null ? "–" : bar[4] === bar[5] ? "At VWAP" : bar[4] > bar[5] ? "Above" : "Below"]];
    const points = (frame.components || []).map((k, i) => stat(PARTS[k] || k, `${scoreCol(row.call?.[i])} / ${scoreCol(row.put?.[i])}`)).join("");
    safeHtml("bar-detail", `<div class="desk-heading"><b>${selected} · ${interval}m · ${time(frame, pin)} to ${time(frame, pin + interval)}</b>${row.plan ? '<button class="plot-link" data-study="plan">Plot what-if levels</button>' : ""}</div>
      <dl>${tech.map(([name, amount]) => stat(name, amount)).join("")}</dl>${row.call ? `<b>${interval === 5 ? "Scanner" : "Module"} points · call / put</b><dl>${points}</dl>` : esc(reason || "Contributions unavailable for this bar.")}`);
    $("chart-announce").textContent = $("readout").textContent;
  }

  function inspect() {
    if (!view) return;
    const { frame, byMinute, cursor, visible } = view;
    const m = pin ?? hover;
    const b = byMinute.get(m);
    cursor(b);
    readout(b || visible.at(-1) || frame.bars.at(-1));
  }

  function draw() {
    if (!data) return;
    const base = data.charts[selected], q = quote(selected);
    if (interval === 1 && base?.minute_enabled === false) interval = 5;
    const frame = interval === 5 ? base : base?.frames?.[interval];
    const key = `${selected}:${base?.date}:${interval}`;
    if (key !== identity) {
      active = pin = hover = range = null;
      identity = key;
      phase("price", "enter", 720);
    }
    mark("price");
    const events = base?.bars?.length ? records(base) : {};
    controls(base, events);
    if (!frame?.bars?.length || !plot.clientWidth) {
      view = null;
      header(base, null, q);
      for (const el of ["price", "readout", "setup", "bar-detail"]) $(el).replaceChildren();
      plot.removeAttribute("aria-label");
      $("bracket").hidden = $("bar-detail").hidden = $("follow").hidden = true;
      for (const id of ["zoom-in", "zoom-out", "fit"]) $(id).disabled = true;
      const missing = interval === 1 ? "No 1-minute candles available for this session. These are collected in batches at each scan."
        : interval === 15 ? "Waiting for three complete 5-minute candles in the same quarter-hour." : "No completed candles available yet.";
      plot.innerHTML = `<p class="empty">${data.chartError ? "Chart feed unavailable. Other panels still update. Retrying automatically." : missing}</p>`;
      return;
    }
    $("bracket").hidden = false;
    const list = events[mode] || [], event = list.find((e) => e.id === active) || list.at(-1);
    if (active !== event?.id) active = null;
    const current = sameDay(frame, q?.at) ? q : null, partial = current?.preview?.[interval];
    const preview = partial && minute(frame, partial.after) === frame.bars.at(-1)[0] ? partial : null;
    header(base, frame, q, preview);
    bracket(base, list, event);
    const byMinute = new Map(frame.bars.map((b) => [b[0], b]));
    const study = new Map(frame.bars.map((b, i) => [b[0], frame.studies?.[i] || {}]));
    if (!byMinute.has(pin)) pin = null;
    if (!byMinute.has(hover)) hover = null;
    const last = (frame.bars.at(-1)[0] - 570) / interval + 1;
    const readable = Math.max(28, Math.floor((plot.clientWidth - 74) / 4));
    const count = range?.count ?? Math.min(frame.slots, Math.max(24, last + 3), interval === 1 ? readable : frame.slots);
    const from = clipped(range?.from ?? Math.max(0, last + 3 - count), 0, frame.slots - count);
    $("zoom-in").disabled = count <= 8;
    $("zoom-out").disabled = count >= frame.slots;
    $("fit").disabled = count >= frame.slots;
    const vix = (data.live.vix_today || []).filter((d) => sameDay(frame, d.quote_at))
      .map((d) => [minute(frame, d.quote_at), d.value]).sort((a, b) => a[0] - b[0]);
    const cover = data.live.coverage;
    view = { frame, base, study, byMinute, event, list, from, count, risk, layers, interval, mode, pane,
      paneName: panes[pane] || PARTS[pane], quote: current, preview, time, minute, compact, vix, trades: events.paper || [],
      coverage: cover?.date === frame.date ? cover : null, expanded: root.classList.contains("expanded") };
    Object.assign(view, drawSession(view));
    inspect();
  }

  function fit() {
    if (!view) return;
    pin = hover = null;
    range = { from: 0, count: view.frame.slots };
    draw();
  }

  function zoom(factor, ratio) {
    if (!view) return;
    const { frame, from, count } = view;
    const next = clipped(Math.round(count * factor), 8, frame.slots);
    const slot = ((pin ?? hover ?? frame.bars.at(-1)[0]) - 570) / interval + 0.5;
    const pivot = clipped(ratio ?? (slot - from) / count, 0, 1);
    range = { from: clipped(Math.round(from + pivot * (count - next)), 0, frame.slots - next), count: next };
    hover = null;
    draw();
  }

  function reveal(m) {
    const slot = Math.floor((m - 570) / interval);
    if (slot < view.from || slot >= view.from + view.count)
      range = { from: clipped(slot - Math.floor(view.count / 2), 0, view.frame.slots - view.count), count: view.count };
  }

  function selectEvent(e, focus = false) {
    if (!e || !view) return;
    active = e.id;
    pin = hover = null;
    reveal(e.start - 0.001);
    draw();
    if (focus) show();
  }

  function show() {
    plot.focus({ preventScroll: true });
    if (!root.classList.contains("expanded")) root.scrollIntoView({ block: "nearest", behavior: still.matches ? "auto" : "smooth" });
  }

  function selectFrame(n) {
    if (n === interval) return;
    if (interval !== 5 && n === 5 && pane === "volume") pane = "score";
    interval = n;
    draw();
    remember();
  }

  function switchMode(k) {
    mode = k;
    active = pin = hover = null;
    range = null;
    risk = true;
    draw();
    remember();
  }

  function changePane(k) {
    pane = k;
    draw();
    remember();
  }

  function bring(k, name, fromBar) {
    if (!data) return;
    const ref = pin, from = interval, oldMode = mode;
    interval = 5;
    if (name) {
      const layer = { structure: "swings", bos_mss: "bos", vwap: "vwap", orb: "orb", liquidity_sweep: "sweeps",
        fvg: "gaps", supply_demand: "zones", volume_profile: "profile", pdh_pdl: "prior", open_price: "open" }[name];
      if (layer) layers.add(layer);
      if (name === "ema_cross") { layers.add("ema9"); layers.add("ema20"); }
      changePane(name);
    } else if (k === "plan" || k === "last") {
      switchMode(k === "plan" ? "plan" : "signals");
      const source = fromBar && k === "plan" && from === 5 && ref != null ? view?.list.find((e) => e.start === ref + 5) : null;
      if (source) selectEvent(source);
    } else {
      const extra = { ema: ["ema9", "ema20"], structure: ["swings"], break: ["bos"], sweep: ["sweeps"], vwap: ["vwap", "bands"],
        fvg: ["gaps"], zones: ["zones"], levels: ["orb", "profile", "prior", "open", "bands"] };
      (extra[k] || []).forEach((item) => layers.add(item));
      changePane(({ macd: "macd_hist", vwap: "vwap_dist_atr", efficiency: "efficiency_ratio", ema: "ema_cross", break: "bos_mss",
        sweep: "liquidity_sweep", fvg: "gaps", gate: "score", lead: "score", levels: "score" })[k] || k);
    }
    if ((oldMode !== mode || k === "last") && view?.event && !active) selectEvent(view.event);
    show();
  }

  function expand() {
    const on = root.classList.toggle("expanded");
    const label = on ? "Exit expanded chart (Esc)" : "Expand chart";
    $("expand").setAttribute("aria-label", label);
    $("expand").setAttribute("aria-pressed", on);
    $("expand").title = label;
    document.body.classList.toggle("chart-open", on);
    for (const el of document.querySelectorAll("body > header, main > :not(#day), #day > :not(#view), body > footer")) el.inert = on;
    if (on) root.scrollTop = 0;
    room = 0;
    draw();
    $("expand").focus({ preventScroll: true });
  }

  $("layers").innerHTML = Object.entries(overlays).map(([id, name]) => `<label><input type="checkbox" value="${id}">${name}</label>`).join("");
  $("layers").addEventListener("change", (e) => {
    const { value, checked } = e.target;
    if (checked) layers.add(value); else layers.delete(value);
    remember();
    draw();
  });
  $("layers-reset").onclick = () => { layers.clear(); defaults.forEach((k) => layers.add(k)); changePane(interval === 5 ? "score" : "volume"); };
  $("chart-frames").onclick = (e) => { if (e.target.dataset.frame) selectFrame(Number(e.target.dataset.frame)); };
  $("chart-study").onchange = $("quick-study").onchange = (e) => changePane(e.target.value);
  $("strategy").onchange = (e) => switchMode(e.target.value);
  $("risk-toggle").onclick = () => { risk = !risk; remember(); draw(); };
  $("zoom-in").onclick = () => zoom(0.7);
  $("zoom-out").onclick = () => zoom(1.45);
  $("fit").onclick = fit;
  $("expand").onclick = expand;
  $("follow").onclick = () => { pin = hover = range = active = null; draw(); };
  for (const [id, delta] of [["prev-setup", -1], ["next-setup", 1]]) {
    $(id).onclick = () => { if (view) selectEvent(view.list[view.list.indexOf(view.event) + delta]); };
  }
  const menus = [$("indicators"), $("pine")];
  document.addEventListener("click", (e) => {
    for (const item of menus) if (!item.contains(e.target)) item.open = false;
    const link = e.target.closest("[data-part],[data-study]");
    if (link) bring(link.dataset.study, link.dataset.part, $("bar-detail").contains(link));
  });
  document.addEventListener("keydown", (e) => {
    if (e.key !== "Escape" || e.defaultPrevented) return;
    const menu = menus.find((m) => m.open);
    if (menu) { menu.open = false; menu.querySelector("summary").focus(); }
    else if (root.classList.contains("expanded")) expand();
    else if (pin != null) { pin = hover = null; inspect(); }
  });
  $("copy-pine").onclick = async () => {
    const source = $("pine-text"), result = $("pine-result");
    try {
      const response = await fetch("/submoa.pine", { cache: "no-store" });
      if (!response.ok) throw new Error();
      source.value = await response.text();
      try {
        await navigator.clipboard.writeText(source.value);
        result.textContent = "Copied. Replace the starter code in Pine Editor.";
        source.hidden = true;
      } catch {
        source.hidden = false;
        source.select();
        result.textContent = "Code selected. Use your keyboard’s Copy command.";
      }
    } catch { result.textContent = "Could not load Pine. Check the server connection."; }
  };

  // Crosshair moves update one SVG group and the reading, not the candles.
  function locate(e) {
    const x = e.clientX - plot.getBoundingClientRect().left;
    const m = 570 + interval * Math.floor(view.from + x / view.slot);
    return x >= 0 && x < view.width && view.byMinute.has(m) ? m : null;
  }
  plot.addEventListener("pointerdown", (e) => {
    if (!view || !e.isPrimary || e.button !== 0) return;
    drag = { id: e.pointerId, x: e.clientX, y: e.clientY, from: view.from, moved: false, target: e.target.closest("[data-event]")?.dataset.event };
    plot.setPointerCapture(e.pointerId);
  });
  plot.addEventListener("pointermove", (e) => {
    if (!view) return;
    if (drag && drag.id === e.pointerId) {
      const dx = e.clientX - drag.x;
      if (Math.abs(dx) > 5 || Math.abs(e.clientY - drag.y) > 7) drag.moved = true;
      if (!drag.moved) return;
      const from = clipped(drag.from - Math.round(dx / view.slot), 0, view.frame.slots - view.count);
      if (from !== view.from) {
        range = { from, count: view.count };
        pin = hover = null;
        draw();
      }
    } else if (pin == null && e.pointerType !== "touch") {
      const m = locate(e);
      if (m !== hover) { hover = m; inspect(); }
    }
  });
  plot.addEventListener("pointerup", (e) => {
    if (!drag || drag.id !== e.pointerId) return;
    const { moved, target } = drag;
    drag = null;
    if (moved || !view) return;
    if (target) { selectEvent(view.list.find((item) => item.id === target)); return; }
    const m = locate(e);
    pin = pin === m ? null : m;
    hover = null;
    inspect();
  });
  plot.onlostpointercapture = plot.onpointercancel = () => { drag = null; };
  plot.onpointerleave = () => { if (hover != null && !drag) { hover = null; inspect(); } };
  plot.addEventListener("wheel", (e) => {
    if (!view || !(e.ctrlKey || e.metaKey)) return;
    e.preventDefault();
    zoom(e.deltaY < 0 ? 0.85 : 1.18, (e.clientX - plot.getBoundingClientRect().left) / view.width);
  }, { passive: false });
  plot.addEventListener("keydown", (e) => {
    if (!view) return;
    const bars = view.frame.bars, last = bars.length - 1;
    const at = pin == null ? last + 1 : bars.findIndex((b) => b[0] === pin);
    const to = { ArrowLeft: at - 1, ArrowRight: at + 1, Home: 0, End: last }[e.key];
    if (to != null) {
      e.preventDefault();
      pin = bars[clipped(to, 0, last)][0];
      hover = null;
      const before = range;
      reveal(pin);
      if (range !== before) draw(); else inspect();
    } else if (["+", "=", "-", "0"].includes(e.key) && !e.ctrlKey && !e.metaKey) {
      e.preventDefault();
      if (e.key === "0") fit(); else zoom(e.key === "-" ? 1.45 : 0.7);
    }
  });

  window.chartDesk = { draw,
    signal(iso) {
      interval = 5;
      switchMode("signals");
      const at = view && minute(view.frame, iso);
      const found = view?.list.find((e) => e.start === at + 5);
      if (found) selectEvent(found);
      if (view?.byMinute.has(at)) { pin = at; inspect(); }
      show();
    },
    module(name, n) { interval = n; switchMode(name); show(); }
  };
  setInterval(poll, 10000);
  document.addEventListener("visibilitychange", () => {
    if (document.hidden) { tape = null; clearTimeout(expireTimer); }
    else { if (data) draw(); poll(); }
  });
  addEventListener("resize", () => { if (data && root.classList.contains("expanded")) draw(); });
  addEventListener("DOMContentLoaded", () => {
    if (data) poll(); else document.addEventListener("chart-ready", poll, { once: true });
  });
})();
