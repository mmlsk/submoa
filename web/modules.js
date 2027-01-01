"use strict";
/* The module ledger: each setup on its own. Draws stored figures only. */
(() => {
  const NAMES = { structure: "Market structure", bos_mss: "Break of structure", ema_cross: "EMA 9 / 20",
    vwap: "Side of VWAP", orb: "Opening range", momentum_flip: "Momentum", liquidity_sweep: "Liquidity sweep",
    fvg: "Fair value gap", supply_demand: "Supply and demand", volume_profile: "Volume profile",
    pdh_pdl: "Previous high / low", open_price: "Day's open", htf_mtf_bias: "15 min / 1 h trend",
    noise_area: "Trend-day label", rvol_orb: "First bar on high volume", all_agree: "All ETFs agree",
    event_orb: "First bar after a release" };
  const KNOWN = { "trend: with_trend": "With the trend label", "trend: against_trend": "Against it",
    "trend: range": "No trend", "trend: unknown": "Trend not known", "others: agree": "Other ETFs agree",
    "others: differ": "Other ETFs differ", "others: unknown": "Other ETFs not known",
    "day: event": "Release day", "day: ordinary": "Ordinary day", "day: unknown": "Calendar ends",
    "volume: busy": "Volume above usual", "volume: quiet": "Volume below usual", "volume: unknown": "Volume not known" };
  const MEASURES = [
    ["r", "Stop or target", "Stop / target", "R", 3],
    ["bp_60", "After 60 min", "After 60 min", "bp", 2],
    ["bp_close", "To the close", "To close", "bp", 2],
    ["bp_run", "Small stop", "Small stop", "bp", 2]
  ];
  const STAR = '<svg class="star" width="10" height="10" viewBox="0 0 12 12" aria-hidden="true"><path d="M6 1l1.5 3.1 3.5.5-2.5 2.4.6 3.5L6 8.8 2.9 10.5l.6-3.5L1 4.6l3.5-.5z" fill="currentColor"/></svg>';
  const $ = (id) => document.getElementById(id);
  const esc = (v) => String(v).replace(/[&<>"]/g, (c) => `&#${c.charCodeAt(0)};`);
  const signed = (v, d) => { const size = Math.abs(v).toFixed(d); return `${Number(size) === 0 ? "" : v < 0 ? "−" : "+"}${size}`; };
  const percent = (v) => (v == null ? "–" : `${(100 * v).toFixed(1)}%`);
  let told = null, minutes = 5;

  const figure = (row, [key, , shortLabel, unit, digits]) => {
    if (row[key] == null) {
      return `<span class="num measure" data-label="${esc(shortLabel)}"><span class="measure-val">–<span class="star-slot"></span></span><small></small></span>`;
    }
    const starred = row.marked.includes(key);
    const t = row[`${key}_t`];
    return `<span class="num measure${starred ? (row[key] > 0 ? " up" : " down") : ""}" data-label="${esc(shortLabel)}"${
      starred ? ' title="Survives the number of cells in this table"' : ""
    }><span class="measure-val">${signed(row[key], digits)} ${unit}<span class="star-slot">${starred ? STAR : ""}</span></span><small>${
      t == null ? "" : `t ${signed(t, 1)}`
    }</small></span>`;
  };
  const line = (label, row) => `<div class="row" role="row"><span role="rowheader">${NAMES[row.name] ? `<button class="plot-link" data-module="${esc(row.name)}" title="Show this setup on the chart">${esc(label)}</button>` : esc(label)}</span><span class="num stat-entries">${
    row.entries}</span><span class="num stat-wins" data-entries="${row.entries}">${
    percent(row.win_rate)}</span><span class="num wide">${percent(row.cautious_win_rate)}</span>${
    MEASURES.map((m) => figure(row, m)).join("")}</div>`;
  const head = (first) => `<div class="row top" role="row"><span role="columnheader">${first}</span><span class="num" role="columnheader">Entries</span><span class="num" role="columnheader">Wins</span><span class="num wide" role="columnheader" title="The win rate with 50 coin-flip trades mixed in">Cautious</span>${
    MEASURES.map(([, name]) => `<span class="num" role="columnheader">${name}</span>`).join("")}</div>`;

  function draw() {
    const box = $("modules");
    box.hidden = false;
    const seen = told.recorded || {};
    const all = Object.entries(seen).filter(([key]) => key !== "late").reduce((sum, [, n]) => sum + n, 0);
    $("modules-note").textContent = told.entries
      ? `${told.entries} entries in ${told.sessions} session${told.sessions === 1 ? "" : "s"} · running figures, not a verdict`
      : "Recording only";
    const frames = told.timeframes;
    if (!frames.length) {
      $("modules-frames").innerHTML = "";
      $("modules-table").innerHTML = `<p class="empty">No entry has been seen in time yet. They appear during a session, bar by bar.${
        all ? ` ${all} found after the fact are kept and not counted.` : ""}</p>`;
    } else {
      if (!frames.some((f) => f.minutes === minutes)) minutes = frames[0].minutes;
      $("modules-frames").innerHTML = frames.map((f) => `<button role="tab" aria-selected="${f.minutes === minutes}" tabindex="${
        f.minutes === minutes ? 0 : -1}" data-minutes="${f.minutes}">${f.minutes} min</button>`).join("");
      const frame = frames.find((f) => f.minutes === minutes);
      $("modules-table").innerHTML = `<div class="grid" role="table" aria-label="Results of each setup on ${minutes}-minute bars">${head("Setup")}${
        frame.modules.map((row) => line(NAMES[row.name] || row.name, row)).join("")}</div>${
        frame.known.length ? `<h3>The score's 13 setups together, by what was known at the entry</h3><div class="grid" role="table">${head("Known at the entry")}${
          frame.known.map((row) => line(KNOWN[row.name] || row.name, row)).join("")}</div>` : ""}`;
    }
    $("modules-watch").innerHTML = `<h3>Under watch</h3><ul>${told.watch.map((cell) => `<li><b>${esc(cell.name)}</b><span>${
      cell.value == null ? "No entries yet" : `${signed(cell.value, cell.measure === "r" ? 3 : 2)} ${cell.measure === "r" ? "R" : "bp"}${
        cell.t == null ? "" : `, t ${signed(cell.t, 1)}`} in ${cell.entries} entries, ${cell.sessions} sessions`}</span><small>Past sessions: ${
      esc(cell.past)}. Needs ${esc(cell.needs)}.</small></li>`).join("")}</ul>`;
    $("modules-key").textContent = "Before costs. Entry at the next bar's open, stop and target one ATR away, everything closed 10 minutes before the session ends. "
      + "Small stop, no target: the stop is half an ATR away and the rest is held to that same end; judge it by its average, not by how often it wins. "
      + "t is the result divided by its uncertainty, counting a session as one piece of news: below 2 is chance. "
      + "A star survives the number of cells in its table. None of this changes a signal or a paper trade.";
  }

  function selectFrame(nextMinutes) {
    const changed = minutes !== nextMinutes;
    minutes = nextMinutes;
    draw();
    /* The table of another bar length fades in, so the change is seen. */
    if (changed && $("modules-table").animate && !matchMedia("(prefers-reduced-motion: reduce)").matches) {
      $("modules-table").animate([{ opacity: 0 }, { opacity: 1 }], { duration: 220, easing: "cubic-bezier(0.22, 1, 0.36, 1)" });
    }
    const active = $("modules-frames").querySelector(`[data-minutes="${minutes}"]`);
    if (active) active.focus();
  }

  async function refresh() {
    try {
      const body = await snapshot("/modules.json", true);
      if (!body || body === told) return;
      told = body;
      draw();
    } catch (error) { /* the page's own alert already says the program is not answering */ }
  }

  $("modules-frames").addEventListener("click", (event) => {
    const button = event.target.closest("button[data-minutes]");
    if (!button || !told) return;
    selectFrame(Number(button.dataset.minutes));
  });
  $("modules-frames").addEventListener("keydown", (event) => {
    if (!told || !told.timeframes.length) return;
    const list = told.timeframes.map((f) => f.minutes);
    const idx = list.indexOf(minutes);
    const to = {
      ArrowRight: list[(idx + 1) % list.length],
      ArrowDown: list[(idx + 1) % list.length],
      ArrowLeft: list[(idx - 1 + list.length) % list.length],
      ArrowUp: list[(idx - 1 + list.length) % list.length],
      Home: list[0],
      End: list[list.length - 1]
    }[event.key];
    if (to == null) return;
    event.preventDefault();
    selectFrame(to);
  });
  $("modules-table").addEventListener("click", (event) => {
    const button = event.target.closest("button[data-module]");
    if (button && data) window.chartDesk?.module(button.dataset.module, minutes);
  });
  refresh();
  setInterval(refresh, 30000);
})();
