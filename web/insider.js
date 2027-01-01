"use strict";
/* Draw the paper ledger as recorded. No prices or tests in the page. */
(() => {
  const money = (n) => n == null ? "unknown" : n.toLocaleString("en-US", {
    style: "currency", currency: "USD"
  });
  const points = new Intl.NumberFormat("en-US", {
    minimumFractionDigits: 1, maximumFractionDigits: 1
  });
  const bp = (n) => n == null ? "unknown" :
    points.format(n).replace("-", "−") + " bp";
  const pct = (n) => (100 * n).toFixed(1) + "%";
  const names = {
    daily_index: "SEC daily index", latest_feed: "SEC recent filings",
    full_text: "SEC full-text search", recent_for: "SEC issuer filings",
    quarterly_audit: "SEC quarterly audit", prices: "Daily prices",
    execbuys: "ExecBuys", finnhub: "Finnhub", fmp: "Financial Modeling Prep",
    secapi: "SEC-API.io"
  };
  const stamp = (iso) => new Date(iso).toLocaleString("en-GB", {
    timeZone: "Europe/Warsaw", dateStyle: "medium", timeStyle: "short"
  });
  function basket(r) {
    let text = " · Equal weight " + bp(r.ew_bp);
    if (r.ew_coverage != null && r.ew_screened != null) {
      text += " (" + pct(r.ew_screened) + " screened, " +
        pct(r.ew_coverage) + " of eligible stocks priced)";
    }
    return text;
  }
  function ticker(r) {
    const filed = r.symbol || "Ticker unknown";
    return r.pricing_symbol && r.pricing_symbol !== r.symbol ?
      filed + " (priced as " + r.pricing_symbol + ")" : filed;
  }
  function standing(r) {
    if (r.late) return "Late";
    if (r.in_universe === false) return "Outside universe";
    if (r.eligible === false) return "Not eligible";
    if (r.in_universe == null || r.eligible == null) return "Screen unknown";
    return r.counted ? "Counted" : "Waiting for entry price";
  }
  const reasons = {
    bars_stopped: "Prices stopped · Last available close",
    bad_price: "Invalid exit price · Last usable close",
    no_price: "No entry price available",
    no_entry: "No entry"
  };
  function add(parent, tag, text) {
    const node = document.createElement(tag);
    if (text != null) node.textContent = text;
    parent.append(node);
    return node;
  }

  function draw(data) {
    const body = document.createDocumentFragment();
    function list(title, rows, describe, empty) {
      add(body, "h3", title);
      if (!rows.length) {
        add(body, "p", empty).className = "empty";
        return;
      }
      let ul = add(body, "ul");
      for (const [index, row] of rows.entries()) {
        if (index === 6) {
          const more = add(body, "details");
          more.id = "insider-" + title.split(" ")[0].toLowerCase();
          more.open = document.getElementById(more.id)?.open || false;
          add(more, "summary", "Show " + (rows.length - index) + " more");
          ul = add(more, "ul");
        }
        const li = add(ul, "li");
        const [name, value, detail] = describe(row);
        add(li, "b", name);
        add(li, "span", value);
        if (detail) add(li, "small", detail);
      }
    }
    if (data.idle) {
      add(body, "p", data.idle).className = "empty";
    } else {
      const c = data.counts;
      add(body, "p", `${c.counted} counted · ${c.late} late · ` +
        (c.no_entry ? `${c.no_entry} without an entry price · ` : "") +
        `${data.months} counted months · Mean monthly excess over IWM: ` +
        bp(data.mean_excess_bp)).className = "empty";
      list("Monthly figures", data.monthly.slice().reverse(), (r) => [
        r.month + " · " + (r.warmup ? "Warm-up" : !r.complete ?
          "Incomplete" : r.counted ? "Counted" : "Too few positions"),
        bp(r.port_bp) + " · IWM " + bp(r.iwm_bp) +
          " · Excess " + bp(r.excess_bp),
        r.mean_positions.toFixed(1) + " positions open on an average day"
      ], "January to March 2027 are warm-up months and do not count.");
      list("Open positions", data.open.slice().reverse(), (r) => [
        ticker(r) + " · " + (r.buyer || "Buyer unknown"),
        r.entry_price == null ? "Due at the open on " + r.entry_day :
          "Entered " + r.entry_day + " at " + money(r.entry_price),
        standing(r) + " · Filed " + r.filed + " · " + money(r.usd) +
          (r.mark_day ? " · " + r.mark_day + " close " + money(r.mark) : "")
      ], "No open positions.");
      const closed = c.closed > data.closed.length ?
        `Closed trades · latest ${data.closed.length} of ${c.closed}` :
        "Closed trades";
      list(closed, data.closed, (r) => [
        ticker(r) + " · " + r.entry_day + " to " + r.exit_day,
        money(r.entry_price) + " to " + money(r.exit_price) +
          " · Net " + bp(r.net_bp) + " (" + money(r.pnl_usd) + ")",
        standing(r) + (reasons[r.reason] ? " · " + reasons[r.reason] : "") +
          " · IWM " + bp(r.iwm_bp) + " · Excess " + bp(r.excess_bp) +
          " · IJR " + bp(r.ijr_bp) + basket(r)
      ], "No closed trades yet.");
      list("Last scan by detector", data.scans, (r) => [
        names[r.source] || r.source, r.day + " · " + r.rows + " rows",
        stamp(r.recorded_at) + " Warsaw" + (r.errors ? " · " + r.errors : "")
      ], "Waiting for the first scan.");
      if (data.problems.length) {
        add(body, "h3", "Problems");
        for (const p of data.problems) add(body, "p", p).className = "empty";
      }
      add(body, "p", "Paper only. $1,000 per trade, held for 60 sessions. " +
        "A filing found the next morning before the open still counts; " +
        "one found after the open is recorded but never counted. " +
        "The usual screens apply. Backfill does not count. " +
        "One basis point (bp) is 0.01%.").className = "key";
      if (data.scans.some((r) => r.source === "execbuys")) {
        const credit = add(body, "p", "Cross-check (CC BY 4.0): ");
        credit.className = "empty";
        const link = add(credit, "a", "ExecBuys.com");
        link.href = "https://execbuys.com/datasets/";
        link.rel = "noreferrer";
      }
    }
    document.getElementById("insider-record").replaceChildren(body);
    document.getElementById("insider").hidden = false;
  }
  let received = "";
  async function refresh() {
    try {
      const answer = await fetch("/insider.json", { cache: "no-store" });
      if (!answer.ok) return;
      const body = await answer.text();
      if (body === received) return;
      draw(JSON.parse(body));
      received = body;
    } catch (error) { /* The page already reports a lost connection. */ }
  }
  refresh();
  setInterval(refresh, 30000);
})();
