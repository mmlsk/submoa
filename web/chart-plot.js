"use strict";
/* One clock scale. SVG is redrawn only when the stream, framing or layers change. */
function lowerPanel(v) {
  const { frame, pane, paneName, compact, interval } = v;
  if (pane === "off") return null;
  const n = (frame.components || []).indexOf(pane);
  const paired = { pools: ["liq_bsl", "liq_ssl", "Above", "Below"], gaps: ["fvg_bull", "fvg_bear", "Bull", "Bear"],
    zones: ["zones_demand", "zones_supply", "Demand", "Supply"] }[pane];
  const scorePane = pane === "score", part = pane in PARTS;
  const names = paired ? paired.slice(2) : ["Call", "Put"];
  const values = (b, s) => scorePane ? [b[6], b[7]] : part ? [s.call?.[n], s.put?.[n]]
    : paired ? [s[paired[0]], s[paired[1]]] : pane === "trend" ? [s.htf_15m, s.htf_1h] : [s[pane]];
  const format = (x) => pane === "volume" ? compact(x) : num(x, paired || pane === "trend" ? 0 : pane === "macd_hist" ? 3 : 2);
  const pair = Boolean(scorePane || part || paired);
  const title = (part ? `${paneName} · ${interval === 5 ? "score" : "module"} points` : paneName);
  const reading = (b, s) => {
    const [a, d] = values(b, s);
    if (pair) return `${names[0]} ${format(a)} / ${names[1]} ${format(d)}`;
    return pane === "trend" ? `15m ${format(a)} / 1h ${format(d)}` : `${paneName} ${format(a)}`;
  };
  return { title, pair, names, values, format, reading };
}

function drawSession(v) {
  const { frame, study, base, interval, from, count, pane, layers, event, list, mode, risk, minute, time, preview, quote } = v;
  const number = Number.isFinite, within = (lo, x, hi) => Math.max(lo, Math.min(hi, x));
  const start = 570 + from * interval, end = start + count * interval;
  const visible = frame.bars.filter((b) => b[0] >= start && b[0] < end);
  const last = frame.bars.at(-1), lastEnd = last[0] + interval;
  const liveAt = quote ? minute(frame, quote.at) : null;
  const inView = (m) => number(m) && m >= start && m <= end;
  const to = (e) => e.end ?? (e.barrier || e.kind === "plan" || (e.kind === "signals" && e.status !== "open")
    ? e.start : Math.max(e.start, lastEnd, liveAt ?? 0));
  const spans = (e) => e.start <= end && to(e) >= start;
  const hasRisk = (e) => e && risk && [e.entry, e.stop, e.tp1].every(number) && spans(e);
  const focus = hasRisk(event) ? event : null;
  const paper = risk && (mode === "signals" || mode === "paper") ? v.trades.filter(spans) : [];
  const digits = (x) => x.toFixed(1);
  const dot = (x, y, r, c, more = "") => `<circle cx="${digits(x)}" cy="${digits(y)}" r="${r}" fill="${c}" ${more}/>`;
  const stroke = (c, weight = 1, dashed = "") => `stroke="${c}" stroke-width="${weight}"${dashed ? ` stroke-dasharray="${dashed}"` : ""}`;
  const ink = "var(--text)", graphite = "var(--surface)", steel = "var(--vwap)", muted = "var(--muted)";
  const up = "var(--up)", down = "var(--down)", signal = "var(--signal)", grid = 'class="grid"';
  const wick = ["var(--bar-up)", "var(--bar-down)"];
  const panel = lowerPanel(v), full = $("price").clientWidth, small = full < 560;
  const lane = focus ? (small ? 71 : 87) : (small ? 53 : 64);
  const width = full - lane, slot = width / count, body = within(0.6, slot * 0.62, 13);
  const x = (m) => width * (m - start) / (end - start), cx = (b) => x(b[0] + interval / 2);
  const values = (b) => study.get(b[0]) || {};
  const value = (b, k) => k === "vwap" ? b[5] : values(b)[k];
  const at = (m) => time(frame, m);
  const layersOn = [
    ["vwap", "vwap", "VWAP", steel, "", 1.7],
    ["ema9", "ema9", "EMA 9", "#e7d8b9", "", 1.25],
    ["ema20", "ema20", "EMA 20", "#b9b4ab", "4 3", 1.35],
    ["bands", "vwap_upper", "+1σ", steel, "2 3"], ["bands", "vwap_lower", "−1σ", steel, "2 3"],
    ["orb", "orb_high", "ORH", muted, "5 4"], ["orb", "orb_low", "ORL", muted, "5 4"],
    ["prior", "pdh", "PDH", "#bbb9ae", "8 5"], ["prior", "pdl", "PDL", "#bbb9ae", "8 5"],
    ["open", "open_price", "First close", "#bfb092", "2 4"], ["open", "prior_open_price", "Prev. first", "#9d998f", "2 4"],
    ["profile", "poc", "POC", "#d2c5a3", "7 2 1 2", 1.5], ["profile", "vah", "VAH", "#ada58f", "2 3"],
    ["profile", "val", "VAL", "#ada58f", "2 3"], ["swings", "swing_high", "Swing H", "#8cb8ae", "4 2"],
    ["swings", "swing_low", "Swing L", "#8cb8ae", "4 2"]
  ].filter(([key]) => layers.has(key));
  const layerInfo = layersOn.map(([, k, name, color, dashed]) => [k, name, color, dashed]);
  const coverage = layers.has("coverage") && v.coverage;
  const volatility = layers.has("vix") ? v.vix.filter(([m, price]) => inView(m) && number(price)) : [];
  const oscH = panel ? (small ? 82 : v.expanded ? 124 : 88) : 0;
  const foot = (panel ? oscH + 28 : 0) + (volatility.length > 1 ? 69 : 0) + (coverage ? 43 : 0) + 30;
  const top = 16;
  const mainH = v.expanded ? Math.max(245, innerHeight - $("price").offsetTop - foot - 91) : (small ? 248 : 292) + room;
  const bottom = top + mainH, height = bottom + foot;
  const clip = 'clip-path="url(#candle-clip)"';
  const highLow = visible.flatMap((b) => [b[2], b[3], ...layerInfo.map(([key]) => value(b, key))]).filter(number);
  if (inView(liveAt)) {
    highLow.push(quote.mid);
    if (preview) for (const k of ["ema9", "ema20"]) if (layers.has(k)) highLow.push(preview[k]);
  }
  for (const e of [...paper, ...(focus ? [focus] : [])]) highLow.push(...[e.stop, e.entry, e.tp1, e.tp2, e.tp3, e.exit].filter(number));
  if (!highLow.length) highLow.push(last[4]);
  let low = Math.min(...highLow), high = Math.max(...highLow);
  const reserve = Math.max(0, last[4] * 0.001 - (high - low)) / 2;
  low -= reserve;
  high += reserve;
  const pad = (high - low) * 0.1 || 0.01;
  low -= pad;
  high += pad;
  const y = (p) => top + (high - p) * mainH / (high - low);
  const ticks = steps(low, high, Math.max(4, Math.round(mainH / 50)));
  const places = ticks.length > 1 && ticks[1] - ticks[0] < 0.01 ? 3 : 2;

  // Break the path at missing candles or unavailable studies, including
  // gated score rows. Constant prior levels are never extended backwards.
  function trace(get, yAt, color, weight, dash, stepped = false) {
    let d = "", prev = null, lone = "", prevPoint = null, connected = false;
    const finish = () => {
      if (prevPoint && !connected) lone += dot(prevPoint[0], prevPoint[1], 1.7, color);
      prevPoint = null;
      connected = false;
    };
    for (const b of visible) {
      const n = get(b, values(b));
      if (!number(n)) { finish(); prev = null; continue; }
      if (prev == null || prev + interval !== b[0]) finish();
      const a = cx(b), r = yAt(n);
      if (prevPoint) {
        d += stepped ? `H${digits(a)}V${digits(r)}` : `L${digits(a)},${digits(r)}`;
        connected = true;
      } else d += `M${digits(a)},${digits(r)}`;
      prev = b[0];
      prevPoint = [a, r];
    }
    finish();
    return (d ? path(d, stroke(color, weight, dash)) : "") + lone;
  }

  let back = `<defs><clipPath id="candle-clip">${rect(0, 0, width, bottom + 1)}</clipPath></defs>`;
  const unit = [1, 2, 5, 10, 15, 30, 60, 90, 120, 180, 240, 390].find((n) => n / interval * slot >= (small ? 61 : 83)) || 390;
  for (let m = start; m < end; m += unit) {
    if (m > start) back += line(x(m), top, x(m), height - 24, grid);
    back += text(x(m), height - 5, at(m), m === start ? "" : 'text-anchor="middle"');
  }
  back += text(full - 1, height - 5, small || lane < 76 ? "Warsaw" : "Warsaw time", 'text-anchor="end"');
  for (const t of ticks) back += line(0, y(t), width, y(t), grid);
  let candles = "", overlay = "", levels = "", marker = "";
  const regions = (frame.zones || []).filter((z) => (["bull", "bear"].includes(z.kind) ? layers.has("gaps") : layers.has("zones"))
    && z.first < end && z.last + interval > start && z.bottom < high && z.top > low);
  for (const z of regions) {
    const a = Math.max(0, x(z.first)), span = Math.min(width, x(z.last + interval)) - a;
    const color = ["bull", "demand"].includes(z.kind) ? up : down;
    const label = ({ bull: "Bull FVG", bear: "Bear FVG", demand: "Demand", supply: "Supply" })[z.kind];
    overlay += `<g data-zone="${z.kind}"><title>${label} ${num(z.bottom)} to ${num(z.top)} · ${esc(when(z.born))}</title>`
      + rect(a, y(z.top), span, y(z.bottom) - y(z.top), `fill="${color}" fill-opacity=".075" stroke="${color}" stroke-opacity=".4" stroke-width=".7"`) + "</g>";
  }
  function shade(t, primary) {
    const a = x(t.start), b = x(to(t));
    if (b <= a || t.kind === "plan") return "";
    const edge = (price, color) => rect(a, Math.min(y(t.entry), y(price)), b - a, Math.abs(y(price) - y(t.entry)),
      `fill="${color}" fill-opacity="${primary ? ".19" : ".11"}"`);
    let box = edge(t.tp1, up) + edge(t.stop, down);
    if (number(t.exit)) box += line(a, y(t.entry), b, y(t.exit), stroke(ink, 1.3, "2 3"));
    if (number(t.money) && b - a > 49) box += text((a + b) / 2, y(t.entry) - 5, signed(t.money), `text-anchor="middle" class="halo ${tone(t.money)}"`);
    return box;
  }
  for (const t of paper) if (t.id !== focus?.id) overlay += shade(t, false);
  if (focus) overlay += shade(focus, true);
  for (const b of visible) {
    const [m, o, h, l, c] = b, a = cx(b), color = wick[c >= o ? 0 : 1];
    candles += line(a, y(h), a, y(l), stroke(color, Math.min(1.1, slot * 0.75)));
    candles += rect(a - body / 2, y(Math.max(o, c)), body, Math.max(1, Math.abs(y(o) - y(c))), `fill="${color}"`);
    const s = values(b);
    for (const [dir, name, shown, color] of [
      [1, "SSL", s.sweep_ssl && layers.has("sweeps"), "#9ccebf"], [-1, "BSL", s.sweep_bsl && layers.has("sweeps"), "#9ccebf"],
      [1, "BOS", s.bos_up && layers.has("bos"), "#d2c5a3"], [-1, "BOS", s.bos_down && layers.has("bos"), "#d2c5a3"]
    ]) {
      if (!shown) continue;
      const py = y(dir === 1 ? l : h) + dir * (name === "BOS" ? 7 : 14);
      const tip = `${name} · ${at(m)}`;
      marker += `<g><title>${tip}</title>${dot(a, py, 2.1, color)}${slot > 30 ? text(a, py + 4 + dir * 10, name, 'class="halo" text-anchor="middle"') : ""}</g>`;
    }
  }
  for (const [group, k, , color, dash, strokeWidth] of layersOn) {
    levels += `<g data-overlay="${k}">${trace((b) => value(b, k), y, color, strokeWidth || 1, dash, ["swings", "profile"].includes(group))}</g>`;
    if (preview && number(preview[k]) && inView(liveAt)) levels += dot(x(liveAt), y(preview[k]), 3, graphite, stroke(color, 1.5));
  }

  // The shaded duration is real. Dotted extensions only connect a price
  // with its tag. Never move the stop in order to fit the text.
  const tags = [];
  const tag = (price, name, color, filled = false) => {
    if (number(price)) tags.push({ price, name, color, pos: y(price), filled });
  };
  if (focus) {
    const a = Math.max(0, x(focus.start)), b = Math.min(width, x(to(focus)));
    for (const [key, title, color] of [["entry", "In", ink], ["stop", "SL", down], ["tp1", "TP1", up], ["tp2", "TP2", up], ["tp3", "TP3", up]]) {
      const n = focus[key];
      if (!number(n)) continue;
      const ref = key === "tp2" || key === "tp3";
      tag(n, title, color);
      levels += `<g data-price="${key}">`;
      if (focus.kind === "plan") levels += line(0, y(n), width, y(n), stroke(color, 1, "3 5") + ' opacity=".6"');
      else {
        if (b > a) levels += line(a, y(n), b, y(n), stroke(color, ref ? 1.2 : 1.8, ref ? "2 3" : key === "entry" ? "4 2" : ""));
        levels += line(b, y(n), width, y(n), stroke(color, 1, "1.5 4") + ' opacity=".65"');
      }
      if (inView(focus.start)) levels += dot(a, y(n), 2.5, color, stroke(graphite));
      levels += "</g>";
    }
    if (inView(focus.end)) {
      const endPrice = focus.exit ?? (["TP1", "TP"].includes(focus.status) || focus.barrier === "TP" ? focus.tp1 :
        focus.status === "SL" || focus.barrier === "SL" ? focus.stop : null);
      if (number(endPrice)) levels += dot(b, y(endPrice), 3.5, graphite, stroke(ink, 1.5));
    }
  }
  if (inView(liveAt)) {
    levels += line(x(liveAt), y(quote.mid), width, y(quote.mid), stroke(ink, 1, "2 2"));
    levels += dot(x(liveAt), y(quote.mid), 4, graphite, stroke(ink, 1.7));
    tag(quote.mid, "", ink, true);
  } else if (inView(lastEnd) && visible.length) tag(last[4], "", ink, true);

  const marked = mode === "plan" ? (event ? [event] : []) : list;
  for (const e of marked) {
    const slotStart = 570 + interval * Math.floor((e.start - 570 - (e.kind === "paper" ? 0 : 0.001)) / interval);
    const b = v.byMinute.get(slotStart);
    if (!b || slotStart < start || slotStart >= end) continue;
    const dir = e.direction === "CALL" ? 1 : -1, isSignal = e.kind === "signals", current = e.id === event?.id;
    const solid = isSignal ? e.timing === "on_time" : !e.late && e.status !== "no_entry";
    const color = !solid ? "var(--faint)" : isSignal ? signal : ink;
    const px = cx(b), py = y(dir > 0 ? b[3] : b[2]) + dir * 7;
    const title = `${e.direction} · ${at(e.start)}${e.late ? " · late" : ""}`;
    marker += `<g class="event-mark" data-event="${e.id}"><title>${esc(title)}</title>`
      + (current ? line(px, top, px, bottom, stroke(color, 1, "2 4") + ' opacity=".55"') : "")
      + rect(px - Math.min(10, slot / 2), py - 10, Math.min(slot, 20), 22, 'fill="transparent"')
      + arrow(px, py, dir, `fill="${solid ? color : graphite}" stroke="${color}" stroke-width="${current ? 1.8 : 1}"`) + "</g>";
  }

  // Optional, fixture-only ink. Never changes the price scale or the event list.
  if (window.submoaLab && document.body.classList.contains("fixture")) {
    try {
      marker += window.submoaLab.layer({ symbol: selected, date: frame.date,
        x, y, top, bottom, width, start, end, small });
    } catch { window.submoaLab.unavailable("Layer unavailable"); }
  }
  tags.sort((a, b) => a.pos - b.pos);
  const pitch = small ? 18 : 20;
  tags.forEach((t, i) => { t.pos = Math.max(t.pos, i ? tags[i - 1].pos + pitch : top); });
  for (let i = tags.length - 1; i >= 0; i--) tags[i].pos = Math.min(tags[i].pos, i < tags.length - 1 ? tags[i + 1].pos - pitch : bottom);
  let right = "";
  for (const t of tags) {
    const label = (t.name ? `${t.name} ` : "") + num(t.price, places);
    right += line(width, y(t.price), width + 5, t.pos, stroke(t.color));
    right += rect(width + 5, t.pos - pitch / 2 + 1, lane - 5, pitch - 2, `rx="3" fill="${t.color}" opacity="${t.filled ? 1 : 0.11}"`);
    right += text(full - (small ? 3 : 6), t.pos + 4, label, `class="axis-tag" text-anchor="end" style="fill:${t.filled ? graphite : t.color}"`);
  }
  for (const t of ticks) if (!tags.some((tag) => Math.abs(y(t) - tag.pos) < pitch)) right += text(full - 3, y(t) + 4, num(t, places), 'text-anchor="end"');
  let out = back + `<g ${clip}>${overlay}<g class="sweep">${candles}</g>${levels}${marker}</g>` + right;
  if (!visible.length) out += text(width / 2, top + mainH / 2, "No candles here", 'text-anchor="middle" class="ink"');
  if (event && !spans(event) && visible.length) out += text(2, top + 2, `Setup outside view · ${at(event.start)}`, 'class="halo"');
  let baseY = bottom;

  if (panel) {
    const { title, names, format, values: get, pair } = panel;
    const series = visible.map((b) => get(b, values(b))), samples = series.flat().filter(number);
    const showMid = ["rsi", "macd_hist"].includes(pane) && preview && inView(liveAt);
    if (showMid) samples.push(preview[pane]);
    const h = oscH, y1 = bottom + 28, zero = y1 + h / 2;
    const maxValue = Math.max(0.0001, ...samples.map(Math.abs));
    out += text(0, bottom + 17, title, 'class="ink"');
    if (!samples.length) {
      out += text(width / 2, zero + 4, "No reading in view", 'text-anchor="middle"');
    } else if (pair) {
      const cap = pane === "score" ? MOST : frame.maxima?.[pane] || maxValue;
      const py = (val) => zero - h / 2 * val / cap;
      out += line(0, zero, width, zero, stroke("var(--control)"));
      let cols = "";
      for (const [i, b] of visible.entries()) {
        series[i].forEach((n, side) => {
          if (!number(n) || n === 0) return;
          const color = pane === "score" && n >= NEEDED ? signal : wick[n >= series[i][1 - side] ? 0 : 1];
          cols += rect(cx(b) - body / 2, side ? zero + 0.5 : py(n), body, Math.max(0, zero - py(n) - 0.5), `fill="${color}"`);
        });
      }
      out += `<g class="sweep">${cols}</g>`;
      for (const [i, name] of names.entries()) {
        const guide = pane === "score" ? NEEDED : cap;
        const gy = py(i ? -guide : guide);
        out += line(0, gy, width, gy, pane === "score" ? stroke(signal, 1, "1 4") : grid);
        out += text(width + 6, gy + 4, `${guide} ${name.toLowerCase()}`, pane === "score" ? 'class="signal"' : "");
      }
    } else {
      const barPanel = ["macd_hist", "volume"].includes(pane);
      const limits = { rsi: [0, 100], trend: [-1, 1], efficiency_ratio: [0, 1],
        macd_hist: [-maxValue, maxValue], vwap_dist_atr: [0, Math.max(1.65, maxValue)] }[pane] || [0, maxValue];
      const sy = (n) => y1 + h * (limits[1] - n) / (limits[1] - limits[0]);
      const marks = { rsi: MARKS.rsi, trend: [-1, 0, 1], efficiency_ratio: [CHOP, 1], vwap_dist_atr: [MARKS.near, MARKS.far] }[pane]
        || (pane === "macd_hist" ? [-maxValue, 0, maxValue] : [0, maxValue]);
      let prevY = -1000;
      for (const n of marks) {
        out += line(0, sy(n), width, sy(n), stroke("var(--control)", 1, n === 0 ? "" : "2 4"));
        if (Math.abs(sy(n) - prevY) > 15) { out += text(width + 6, sy(n) + 4, format(n)); prevY = sy(n); }
      }
      if (barPanel) {
        visible.forEach((b, i) => {
          const a = series[i][0];
          if (number(a)) out += rect(cx(b) - body / 2, sy(Math.max(0, a)), body, Math.abs(sy(a) - sy(0)), `fill="${wick[(pane === "volume" ? b[4] < b[1] : a < 0) ? 1 : 0]}"`);
        });
      } else {
        out += trace((b, s) => get(b, s)[0], sy, ink, 1.55, "", pane === "trend");
        if (pane === "trend") {
          out += trace((b, s) => s.htf_1h, sy, "#bbaa84", 1.5, "4 4", true);
          out += text(width, bottom + 17, "1h dashed", 'text-anchor="end"');
        }
      }
      if (showMid) out += dot(x(liveAt), sy(preview[pane]), 3.5, graphite, stroke(ink, 1.5));
    }
    baseY = y1 + h;
  }
  if (volatility.length > 1) {
    const data = volatility.map(([, n]) => n), lo = Math.min(...data), hi = Math.max(...data);
    const vy = (n) => baseY + 68 - (n - lo) / (hi - lo || 1) * 37;
    out += text(0, baseY + 19, "VIX", 'class="ink"');
    out += line(0, baseY + 31, width, baseY + 31, grid) + line(0, baseY + 68, width, baseY + 68, grid);
    out += path(volatility.map(([m, n], i) => `${!i || m - volatility[i - 1][0] > 5 ? "M" : "L"}${digits(x(m))},${digits(vy(n))}`).join(""), stroke(muted, 1.4));
    out += text(width + 6, vy(hi) + 4, num(hi)) + (lo === hi ? "" : text(width + 6, vy(lo) + 4, num(lo)));
    baseY += 69;
  }
  if (coverage) {
    const { bars, needed } = coverage, first = minute(base, coverage.first_at);
    const got = bars.filter((b) => b === "in_time").length, missed = bars.filter((b) => b === "missed").length;
    out += text(0, baseY + 22, `5m in time: ${got}/${bars.length}`, 'class="ink"');
    out += text(full, baseY + 22, `${missed} missed${small ? "" : ` · ${Math.ceil(needed * bars.length)} needed`}`, 'text-anchor="end"');
    bars.forEach((status, i) => {
      const a = Math.max(0, x(first + 5 * i)), b = Math.min(width, x(first + 5 * (i + 1)));
      const fill = { in_time: "var(--bar-down)", missed: down, waiting: "var(--raised)" }[status];
      if (b > a) out += rect(a, baseY + 30, (b - a) * 0.8, 5, `fill="${fill}"`);
    });
  }
  const label = `${selected} ${day(frame.date)}, ${interval}-minute bars. Last close ${num(last[4])}, VWAP ${num(last[5])}. ${list.length} setups.`;
  put("price", height, label, () => `${out}<g id="chart-crosshair" pointer-events="none"></g>`);
  function cursor(b) {
    const group = $("chart-crosshair");
    if (!group || !b || !inView(b[0] + interval / 2)) { if (group) group.replaceChildren(); return; }
    const a = cx(b), mark = y(b[4]), labelX = within(0, a - 23, width - 46);
    let cross = line(a, top, a, height - 24, stroke(ink, 1, "3 3") + ' opacity=".7"')
      + line(0, mark, width, mark, stroke(ink, 1, "3 3") + ' opacity=".4"')
      + dot(a, mark, 3.6, ink, stroke(graphite, 1.5));
    for (const [key, , color] of layerInfo.slice(0, 4)) if (number(value(b, key))) cross += dot(a, y(value(b, key)), 2.3, color);
    cross += rect(labelX, height - 20, 46, 20, `fill="${ink}" rx="3"`) + text(labelX + 23, height - 5, at(b[0]), `text-anchor="middle" style="fill:${graphite};font-weight:600"`);
    group.innerHTML = cross;
  }
  return { visible, cursor, layerInfo, panel, slot, width };
}
