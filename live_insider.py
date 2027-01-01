"""The insider paper ledger's three New York appointments.

The live space lends it less than a minute between ticks at night.
The queue, the filings already read and the price batches all survive
a restart. No call into the scanner and no access to its databases.
"""

import contextlib
import fcntl
import json
import os
import shutil
import signal
import tempfile
import time
from collections import defaultdict
from datetime import date, time as at, timedelta
from decimal import Decimal
from types import SimpleNamespace

import insider_rule as rule
import live_forward as lf

NOT_SET = "Insider buying not set up: set SEC_CONTACT in settings.env"
DAY = timedelta(days=1)
KEY = "live_insider"
AUDIT_PREFIX = ".insider-audit-"


def services():
    import insider_edgar as edgar
    import insider_ledger as ledger
    import insider_prices as prices
    import insider_sources as sources
    import insider_universe as universe
    return SimpleNamespace(edgar=edgar, ledger=ledger, prices=prices,
                           sources=sources, universe=universe)


def outside(now):
    """Leave a full minute clear before the opening bell."""
    local = now.astimezone(lf.ET)
    return not (lf.market_open(local) or (
        lf._is_session_day(local.date()) and
        at(9, 28) <= local.time() < at(9, 30)))


def due(now, state):
    """New appointments only. Unfinished work has its own queue."""
    local = now.astimezone(lf.ET)
    if not outside(local):
        return []
    day = local.date()
    slots = [("catch_up", at(6, 30))]
    if rule.is_session(day):
        slots.append(("prices", at(16, 40)))
    slots.append(("detect", at(22, 20)))
    return [key for key, when in slots if local.time() >= when
            and state.get(key) != day.isoformat()]


def _quarter(first):
    return first.year, (first.month - 1) // 3 + 1


def _next(first):
    year, q = _quarter(first)
    return date(year + (q == 4), (q % 4) * 3 + 1, 1)


def _audit_due(state, today):
    first = date.fromisoformat(state.get("audit_from", str(rule.START)))
    year, q = _quarter(first)
    if today >= _next(first) + 14 * DAY:
        return date(year, 3 * q - 2, 1)


def _amounts(rows, signals=False):
    """At signal level, a different joint filer's name is not a miss."""
    sums = defaultdict(Decimal)
    for row in rows:
        key = _key(row)
        sums[key[:2] if signals else key] += Decimal(str(row["usd"]))
    return sums


def _key(row):
    return (str(row["filed"]), str(row["issuer_cik"]).zfill(10),
            str(row["owner_cik"]).zfill(10))


def _price_names(rows):
    for row in rows:
        symbol = row.get("pricing_symbol") or row["symbol"]
        if symbol:
            yield symbol


def _different(value, reference):
    # The quarterly tables round prices more coarsely than the XML.
    return value is None or abs(value - reference) * 200 > reference


def _difference(ours, theirs):
    same = sum(not _different(ours.get(k), v) for k, v in theirs.items())
    return {"agree": same, "missing_here": len(theirs.keys() - ours.keys()),
            "missing_there": len(ours.keys() - theirs.keys()),
            "different": len(ours.keys() & theirs.keys()) - same}


def schedule(now, state, backfill_from=None):
    """Queue every missed filing date, including holes behind a good day."""
    today = now.astimezone(lf.ET).date()
    start = backfill_from or rule.START
    jobs = state.setdefault("jobs", [])
    for slot in due(now, state):
        state[slot] = str(today)
        state.pop("price_pause", None)
        if slot == "prices":
            jobs.append({"kind": slot, "day": str(today)})
            continue
        state.pop("paused", None)
        state.pop("unavailable", None)
        state["strikes"] = 0
        days = set()
        if slot == "catch_up":
            days.update(state.get("holes", []))
            last = state.get("complete")
            # Recheck the last session even across weekends and holidays.
            previous = today - DAY
            if rule.is_session(today):
                previous = rule.session_on(previous)
            day = min(previous, date.fromisoformat(last) + DAY) \
                if last else start
            while day < today:
                if day >= start and day.weekday() < 5:
                    days.add(str(day))
                day += DAY
        elif today.weekday() < 5:
            days.add(str(today))
        for day in sorted(days):
            if not any(j["kind"] != "prices" and j["day"] == day
                       for j in jobs):
                jobs.append({"kind": slot, "day": day})
        audit = _audit_due(state, today)
        if not backfill_from and slot == "catch_up" and audit and not any(
                j["kind"] == "audit" for j in jobs):
            jobs.append({"kind": "audit", "day": str(audit)})


class _Yield(BaseException):
    """Leave the queue in place, even inside a provider's except clause."""


def _stop(*args):
    raise _Yield


class Batch:
    def __init__(self, conn, api, now, env, clock, seconds, result,
                 backfill_from, home):
        self.home = home
        self.conn, self.api, self.db = conn, api, api.ledger
        self.now, self.env, self.result = now, env, result
        self.clock = clock or (lambda: now)
        self.end = time.monotonic() + min(45, seconds)
        self.backfill_from = backfill_from
        self.key = "trial" if backfill_from else KEY
        self.state = self.db.state(conn, self.key)
        self.sec = api.edgar.Sec(env["SEC_CONTACT"].strip())
        self.tickers = None

    def request(self, fn, *args, **kwargs):
        """Bound even a provider retry loop. Never interrupt a DB write."""
        left = self.end - time.monotonic()
        if left < 1 or not outside(self.clock()):
            raise _Yield
        old = signal.signal(signal.SIGALRM, _stop)
        try:
            signal.setitimer(signal.ITIMER_REAL, left)
            return fn(*args, **kwargs)
        except _Yield:
            if left >= 40:
                raise TimeoutError("provider did not answer") from None
            raise
        finally:
            signal.setitimer(signal.ITIMER_REAL, 0)
            signal.signal(signal.SIGALRM, old)

    def problem(self, name, reason):
        # A provider exception can contain a URL with credentials.
        detail = reason if isinstance(reason, str) else type(reason).__name__
        text = f"{name}: {detail}"
        self.result["errors"].append(text)
        return text

    def scan(self, name, rows, errors=()):
        self.db.record_scan(self.conn, self.day, name, rows, list(errors),
                            self.clock())

    def tickers_for_sec(self):
        if self.tickers is None:
            if self.state.get("paused"):
                return {}
            try:
                self.tickers = self.request(
                    self.api.edgar.company_tickers, self.sec)
            except self.api.edgar.Paused:
                raise
            except Exception as exc:
                self.problem("SEC tickers", exc)
                self.tickers = {}
        return self.tickers

    def holdings(self):
        if not self.job.get("holdings"):
            try:
                snapshot = self.request(self.api.universe.snapshot,
                                        tickers=self.tickers_for_sec())
                if snapshot["as_of"] <= self.now.date():
                    self.db.store(self.conn, {}, snapshot, self.clock())
            except self.api.edgar.Paused:
                raise
            except Exception as exc:
                self.problem("holdings", exc)
            self.job["holdings"] = True
        snapshot = self.dated_holdings(rule.session_on(self.day))
        if not snapshot:
            self.problem("holdings", f"unknown for {self.day}")
        return snapshot

    def dated_holdings(self, day):
        snapshot = self.db.snapshot(self.conn, day)
        if snapshot and snapshot["as_of"] >= rule.session_on(day - DAY):
            return snapshot

    def listing(self, name, fn, *args):
        """A feed or a company search can add rows but cannot close a day."""
        try:
            rows = self.request(fn, self.sec, *args)
            if rows is None:
                self.scan(name, [], ["not posted"])
                return
            rows = [r for r in rows if r["form"] == "4" and
                    r.get("filed", self.day) == self.day]
        except self.api.edgar.Paused:
            raise
        except Exception as exc:
            self.scan(name, [], [self.problem(name, exc)])
            return
        self.db.listed(self.conn, self.day, name, rows, self.clock(),
                       complete=name in ("daily_index", "full_text"))
        self.scan(name, rows)

    def agreement(self):
        """Cumulative accession coverage, not a vote on any transaction."""
        seen = self.db.sightings(self.conn, self.day)
        union = set().union(*seen.values())
        for source, rows in seen.items():
            self.db.check(self.conn, self.day, source, {
                "agree": len(rows),
                "missing_there": len(union.difference(rows)),
                "reference": "union of SEC accessions",
            }, self.clock())

    def filings(self, members):
        edgar = self.api.edgar
        ciks = {str(v["cik"]).zfill(10) for v in members.values()
                if v.get("cik")}
        while rows := self.db.waiting(self.conn, self.day):
            rows.sort(key=lambda r: str(r["cik"]).zfill(10) not in ciks)
            for row in rows:
                parsed, error = None, None
                try:
                    text = self.request(edgar.filing, self.sec, row)
                    parsed = edgar.parse(text)
                    if not parsed:
                        error = "unreadable Form 4"
                    elif parsed["accession"] != row["accession"] or \
                            parsed["filed"] != self.day:
                        parsed, error = None, "wrong accession or date"
                    else:
                        rule.purchases(parsed)  # validate before committing
                except edgar.Paused:
                    raise
                except Exception as exc:
                    parsed, error = None, type(exc).__name__
                new = self.db.fetched(self.conn, self.day, row, parsed,
                                      error, self.clock(), self.mode)
                if new:
                    self.job.setdefault("new_ids", []).extend(
                        r["id"] for r in new)
                self.result["fetched"] += 1

    def signals(self, snapshot):
        data = self.db.progress(self.conn, self.day)
        found = rule.signals(data["purchases"])
        for row in found:
            row["symbol"], _, _ = self.db.resolve(
                snapshot, row["symbol"], row["issuer_cik"])
        return found

    def compare(self, snapshot):
        members = (snapshot or {}).get("members", {})
        sources = self.api.sources
        seen = self.job.setdefault("checked", [])
        unavailable = self.state.setdefault("unavailable", [])
        missing = self.job.setdefault("missing", [])
        found = self.signals(snapshot)
        symbols = [r["symbol"] for r in found if r["symbol"]]
        symbols.extend(sorted(filter(None, members)))
        for name in sources.active(self.env):
            if name in seen or name in unavailable:
                continue
            try:
                check = self.request(sources.check, name, self.day,
                                     found, env=self.env, symbols=symbols,
                                     budget_s=25)
            except Exception as exc:
                check = {"status": "unavailable", "reason": type(exc).__name__}
            if check["status"] == "paused":
                unavailable.append(name)
            if name == "execbuys":
                check["credit"] = sources.SOURCES[name]["attribution"]
            # The underlying records already live in the ledger.
            check["missing_there"] = [
                {k: r.get(k) for k in ("filed", "symbol", "issuer_cik")}
                for r in check.get("missing_there", [])]
            self.db.check(self.conn, self.day, name, check, self.clock())
            if check["status"] == "ok":
                missed = check["missing_here"]
                self.scan(name, check["agree"] + len(missed))
                missing.extend(dict(symbol=r.get("symbol"),
                                    issuer_cik=r.get("issuer_cik"))
                               for r in missed)
            else:
                self.scan(name, [], [self.problem(name, check["status"])])
            seen.append(name)
        while missing:
            item = missing[0]
            # Older checkpoints kept only the ticker.
            row = item if isinstance(item, dict) else {"symbol": item}
            issuer = row.get("issuer_cik")
            symbol, _, _ = self.db.resolve(snapshot, row["symbol"], issuer)
            cik = members.get(symbol, {}).get("cik") or issuer
            if not cik and symbol:
                cik = self.tickers_for_sec().get(symbol)
            if cik:
                self.listing("recent_for", self.api.edgar.recent_for,
                             cik, self.day)
            else:
                self.problem("recent_for", "no CIK for " + (symbol or "row"))
            missing[:] = [s for s in missing if s != item]

    def bars(self, symbols, first, last):
        """Fetch in small pieces. Ledger functions reuse the stored bars."""
        bulk = self.env.get("ALPACA_KEY") and self.env.get("ALPACA_SECRET")
        source = "alpaca" if bulk else "yahoo"
        errors = self.job.setdefault("errors", {})
        done = self.job.setdefault("priced", [])
        remaining = set(symbols) - set(done) - set(errors) - {"", None}
        # The reference bars also set the clock for missing entry prices.
        todo = sorted(remaining, key=lambda s: (s not in ("IJR", "IWM"), s))
        width = 100 if bulk else 1
        if last >= date(2026, 10, 1):
            first = max(date(2026, 10, 1), first)
        while todo:
            if self.state.get("price_pause"):
                errors.update(dict.fromkeys(todo, "rate limited"))
                break
            group = todo[:width]
            try:
                data = self.request(self.api.prices.daily, group, first,
                                    last, env=self.env, now=self.clock())
            except Exception as exc:
                data = {"errors": {s: type(exc).__name__ for s in group},
                        "bars": {}, "source": source}
            self.db.store(self.conn, data, now=self.clock())
            if data.get("paused"):
                self.state["price_pause"] = True
                self.problem(source, "rate limited until next pass")
            source = data["source"]
            for symbol, message in data["errors"].items():
                errors[symbol] = "no bars" if message == "no bars" \
                    else "unavailable"
            for symbol in group:
                if symbol not in errors:
                    if symbol in data["bars"]:
                        done.append(symbol)
                    else:
                        errors[symbol] = "unavailable"
            del todo[:width]
        self.scan("prices", len(done), [
            f"{s}: {reason}" for s, reason in errors.items()])
        if errors:
            self.problem("prices", f"{len(errors)} unavailable")
        return {"source": source, "bars": dict.fromkeys(done, []),
                "errors": errors}

    def prices(self):
        rows = self.db.pending(self.conn, delayed=True)
        symbols = {"IWM", "IJR"} | set(_price_names(rows))
        first = min([self.day] + [date.fromisoformat(str(r["filed"]))
                                  for r in rows])
        if self.env.get("ALPACA_KEY") and self.env.get("ALPACA_SECRET"):
            symbols.update((self.holdings() or {}).get("members", {}))
            for when in {r["as_of"] for r in rows if r.get("as_of")}:
                past = self.db.snapshot(self.conn, date.fromisoformat(when))
                if past:
                    symbols.update(past["members"])
        bars = self.bars(symbols, first - 36 * DAY, self.day)
        for name in ("enter", "close"):
            fn = getattr(self.db, name)
            self.result[name] = len(fn(self.conn, bars, self.day,
                                       self.clock()))
        self.db.benchmark(self.conn, bars, now=self.clock())

    def detect(self):
        edgar = self.api.edgar
        listed = self.job.setdefault("listed", [])
        for name in ("daily_index", "latest_feed", "full_text"):
            if name not in listed:
                args = () if name == "latest_feed" else (self.day,)
                self.listing(name, getattr(edgar, name), *args)
                listed.append(name)
        snapshot = self.holdings()
        members = (snapshot or {}).get("members", {})
        self.filings(members)
        self.compare(snapshot)
        self.filings(members)
        self.agreement()
        progress = self.db.progress(self.conn, self.day)
        day = str(self.day)
        holes = self.state.setdefault("holes", [])
        if not progress["complete"]:
            if day not in holes:
                holes.append(day)
            self.problem("SEC", f"no full listing for {day}")
            return
        if progress["failed"]:
            self.problem("SEC", f"{progress['failed']} filings unreadable")
            self.state.setdefault("unparsed", {})[day] = progress["failed"]
        bars = {}
        morning = set(self.job.get("new_ids", []))
        if morning or not progress["formed"]:
            if progress["formed"]:
                candidates = [r for r in progress["signals"]
                              if r["id"] in morning]
            else:
                candidates = self.signals(snapshot)
            bars = self.bars(_price_names(candidates), self.day - 36 * DAY,
                             self.day)
        new = self.db.form(self.conn, self.day, snapshot, bars,
                           self.clock(), self.mode)
        # A morning discovery can precede its first price download.
        # Read its screen after form(), even if this batch was interrupted.
        fresh = {r["id"]: r for r in new}
        if morning:
            for row in self.db.progress(self.conn, self.day)["signals"]:
                if row["id"] in morning:
                    fresh[row["id"]] = row
        self.state.setdefault("alerts", []).extend(
            {k: r[k] for k in ("symbol", "buyer", "usd", "entry_day")}
            for r in fresh.values() if r["mode"] == "forward"
            and r["late"] == 0
            and r["eligible"] == 1 and r["in_universe"] == 1)
        if day in holes:
            holes.remove(day)
        self.state["complete"] = max(day, self.state.get("complete", ""))

    def compare_quarter(self, rows, name):
        """Compare before any repairs. Keep the gaps for the verdict."""
        first, end = max(self.day, rule.START), _next(self.day)
        rows = [r for r in rows if first <= r["filed"] < end]
        actual, frozen = [], []
        day = first
        while day < end:
            data = self.db.progress(self.conn, day)
            actual.extend(data["purchases"])
            frozen.extend(data["signals"])
            day += DAY
        # One aggregate per buying person, not one per transaction.
        purchases = [dict(r, line=i, price=str(r["usd"]), shares="1",
                          accepted=None, indirect=None, plan=None)
                     for i, r in enumerate(rows)]
        expected = rule.signals(purchases)
        own, sec = _amounts(actual), _amounts(rows)
        recorded = _amounts(frozen, True)
        crossings = {k for k in own.keys() & sec.keys()
                     if (own[k] >= rule.MIN_USD) != (sec[k] >= rule.MIN_USD)}
        self.job["rows"] = len(rows)
        self.job["checks"] = {
            "quarter": name, "purchases": _difference(own, sec),
            "signals": _difference(recorded, _amounts(expected, True)),
            "would_count": [], "unknown": [],
            "crossings": [dict(filed=k[0], issuer_cik=k[1], owner_cik=k[2],
                               xml=float(own[k]), quarterly=float(sec[k]))
                          for k in sorted(crossings)]}
        self.job["screen"] = [
            dict(filed=str(r["filed"]), issuer_cik=r["issuer_cik"],
                 symbol=r["symbol"]) for r in expected
            if _key(r)[:2] not in recorded]
        missing = defaultdict(list)
        for row in rows:
            key = _key(row)
            if _different(own.get(key), sec[key]) or key in crossings:
                base = row["url"].rsplit("/", 1)[0]
                for acc in row["accessions"]:
                    missing[row["filed"]].append(dict(
                        row, accession=acc, url=f"{base}/{acc}.txt"))
        for day, items in missing.items():
            self.db.listed(self.conn, day, "quarterly_audit", items,
                           self.clock(), complete=False)
            self.state["jobs"].append({"kind": "repair", "day": str(day)})

    def would_count(self, row):
        """Use only dated holdings and bars through the filing session."""
        day = rule.session_on(date.fromisoformat(row["filed"]))
        snapshot = self.dated_holdings(day)
        if not snapshot:
            return None
        symbol, member, _ = self.db.resolve(
            snapshot, row["symbol"], row["issuer_cik"])
        if not member:
            return member
        if not symbol:
            return None
        answer = self.db.eligibility(self.conn, symbol, day, self.clock())
        if answer is not None or self.state.get("price_pause"):
            return answer
        try:
            # This is an audit, not a new mark for an open trade.
            data = self.request(self.api.prices.daily, [symbol],
                                day - 36 * DAY, day, env=self.env,
                                now=self.clock())
            if data.get("paused"):
                self.state["price_pause"] = True
            if symbol not in data["errors"]:
                return rule.eligible(data["bars"][symbol], day)[0]
        except Exception as exc:
            self.problem("audit prices", exc)
        return None

    def audit(self):
        """One attempt a day until the SEC posts the quarter."""
        year, quarter = _quarter(self.day)
        name = f"{year} Q{quarter}"
        source = "quarterly_audit"
        self.state["audit"] = {"name": name, "problem": "not completed"}
        if "checks" not in self.job:
            try:
                # A crash can leave a partial zip. The ledger lock is held.
                with os.scandir(self.home) as entries:
                    for entry in entries:
                        if (entry.name.startswith(AUDIT_PREFIX)
                                and entry.is_dir(follow_symlinks=False)):
                            shutil.rmtree(entry.path)
                with tempfile.TemporaryDirectory(
                        dir=self.home, prefix=AUDIT_PREFIX) as folder:
                    rows = self.request(self.api.edgar.quarterly_audit,
                                        self.sec, year, quarter, folder)
                if rows is None:
                    raise FileNotFoundError
                self.compare_quarter(rows, name)
            except self.api.edgar.Paused:
                raise
            except Exception as exc:
                reason = "not posted" if isinstance(exc, FileNotFoundError) \
                    else type(exc).__name__
                self.state["audit"]["problem"] = reason
                self.scan(source, [], [self.problem(name, reason)])
                return
        checks, waiting = self.job["checks"], self.job["screen"]
        while waiting:
            flag = self.would_count(waiting[-1])
            row = waiting.pop()
            if flag is not False:
                key = "unknown" if flag is None else "would_count"
                checks[key].append(row)
        self.db.check(self.conn, self.day, source, checks, self.clock())
        issues = []
        for kind in ("purchases", "signals"):
            changed = sum(v for k, v in checks[kind].items() if k != "agree")
            if changed:
                issues.append(f"{changed} {kind} differ")
        if checks["crossings"]:
            issues.append(f"{len(checks['crossings'])} threshold crossings")
        self.scan(source, self.job["rows"], issues)
        self.state["audit"] = {"name": name, "problem": "; ".join(issues)}
        self.state["audit_from"] = str(_next(self.day))

    def run(self):
        schedule(self.now, self.state, self.backfill_from)
        self.sec.strikes = self.state.get("strikes", 0)
        jobs = self.state["jobs"]
        job = next((j for j in jobs if j["kind"] == "prices" or
                    not self.state.get("paused")), None)
        if job is None:
            return
        self.job, self.day = job, date.fromisoformat(job["day"])
        trial = self.backfill_from or self.day < rule.START
        self.mode = "backfill" if trial else "forward"
        self.result["did"].append(job["kind"] + " " + str(self.day))
        try:
            if job["kind"] == "prices":
                self.prices()
            elif job["kind"] == "audit":
                self.audit()
            elif job["kind"] == "repair":
                self.filings({})
            else:
                self.detect()
        except self.api.edgar.Paused:
            raise
        except Exception as exc:
            # A bad batch must not keep a different appointment waiting.
            self.problem(self.result["did"][-1], exc)
            jobs.remove(job)
            jobs.append(job)
            return
        jobs.remove(job)

    def finish(self):
        self.state["strikes"] = self.sec.strikes
        queue = self.state.get("alerts", [])
        if queue and outside(self.clock()):
            self.result["alerts"].append(queue.pop(0))
        if self.state != self.db.state(self.conn, self.key):
            self.db.save(self.conn, self.key, self.state)
        for key in HEALTH:
            self.result[key] = self.state.get(key)


def step(path, now, software="test", env=os.environ, clock=None, api=None,
         seconds=45, backfill_from=None):
    """One restartable main-thread batch. Trials use a separate temp home."""
    result = {"did": [], "errors": [], "alerts": [], "fetched": 0}
    try:
        if not env.get("SEC_CONTACT", "").strip():
            result["idle"] = NOT_SET
            return result
        local = now.astimezone(lf.ET)
        if backfill_from and not backfill_from <= local.date() < date(
                2024, 1, 1):
            result["errors"].append("trial outside development dates")
            return result
        if local.date() < (backfill_from or rule.START) or not outside(local):
            return result
        api = api or services()
        with contextlib.ExitStack() as stack:
            lock = stack.enter_context(open(f"{path}.lock", "a"))
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
            conn = stack.enter_context(contextlib.closing(
                api.ledger.connect(path)))
            batch = Batch(conn, api, local, env, clock, seconds, result,
                          backfill_from, os.path.dirname(path) or ".")
            batch.state["software"] = software
            try:
                batch.run()
            except _Yield:
                result["unfinished"] = True
            except api.edgar.Paused:
                batch.state["paused"] = True
                batch.problem("SEC", "rate limited until next scan")
            finally:
                batch.finish()
    except Exception as exc:
        result["errors"].append("insider: " + type(exc).__name__)
    return result


HEALTH = ("complete", "holes", "paused", "audit", "audit_from", "unparsed")


def page(path, now, result):
    """Publish only the ledger's display rows and non-secret status."""
    if result.get("idle") or not os.path.exists(path):
        return {"idle": result.get("idle", "Waiting for the first scan.")}
    import insider_ledger
    data = insider_ledger.page(path, now)
    for key in HEALTH:
        data[key] = result.get(key)
    if not data["complete"] and data.get("last_complete"):
        data["complete"] = max(data["last_complete"].values())
    data["problems"] = list(dict.fromkeys(data["problems"] + result["errors"]))
    if data["paused"]:
        data["problems"].append("SEC rate limited until next scan")
    if data["holes"]:
        data["problems"].append("Missing listings: " + ", ".join(
            data["holes"]))
    if data["audit"] and data["audit"]["problem"]:
        audit = data["audit"]
        data["problems"].append(f"{audit['name']}: {audit['problem']}")
    return data


def health(path, now, env=os.environ):
    """Read the last observation. Never contact EDGAR during a session."""
    if not env.get("SEC_CONTACT", "").strip():
        return [("unknown", NOT_SET)] * 3
    try:
        with open(path) as handle:
            data = json.load(handle)
    except FileNotFoundError:
        data = {}
    last = data.get("complete")
    sec = ("unknown", "no full listing yet")
    scan = ("unknown", "waiting for the first complete scan")
    today = now.astimezone(lf.ET).date()
    if last:
        sec = "ok", "last full listing " + last
        old = today - date.fromisoformat(last) > 3 * DAY
        scan = ("problem" if old or data.get("holes") else "ok",
                "last complete " + last)
    if data.get("paused"):
        sec = "problem", "rate limited until next scan"
    if data.get("holes"):
        scan = "problem", "missing listings: " + ", ".join(data["holes"])
    audit = data.get("audit")
    if data.get("unparsed"):
        n = sum(data["unparsed"].values())
        sec = "problem", f"{n} filings unreadable after retries"
    if _audit_due(data if data.get("audit_from") else {}, today) and not (
            audit and audit["problem"]):
        check = "problem", "quarterly check due"
    elif not audit:
        check = "unknown", "no quarterly check yet"
    else:
        check = ("problem" if audit["problem"] else "ok",
                 audit["name"] + ": " + (audit["problem"] or "agrees"))
    return sec, scan, check
