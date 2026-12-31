"""Quotes through the owner's own Freedom24 account.

Reads quotes and nothing else: COMMAND is the only request this file can
send. The secret key is typed by the owner into `submoa connect` and kept
in the macOS Keychain, never in a file, a log, a command line or this
repository. How it signs: github.com/tradernet-api/TradernetNodeJsSDK.
"""
import getpass
import hashlib
import hmac
import json
import os
import re
import subprocess
import sys
import time
import urllib.error
import urllib.request

import live_paper
import live_rule
from live_forward import ET

COMMAND = "getStockQuotesJson"
HOSTS = ("https://freedom24.com", "https://tradernet.com")
KEYS_PAGE = "https://freedom24.com/tradernet-api/auth-api"
SERVICE = "SubMOA Freedom24"            # name of the Keychain entry
KEY = re.compile(r"[!-~]{8,256}")       # printable, no spaces
SETTINGS = ("FREEDOM24_KEY", "FREEDOM24_HOST", "QUOTES")


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *_):     # a signature goes to one host only
        return None


_open = urllib.request.build_opener(_NoRedirect).open


def sign(secret, body, stamp):
    return hmac.new(secret.encode(), (body + stamp).encode(),
                    hashlib.sha256).hexdigest()


def fetch(host, public, secret, tickers, timeout=15):
    """{ticker: raw quote}, the same shape as live_paper.fetch_quotes."""
    if host not in HOSTS:
        raise ValueError("not a Freedom24 address")
    body = json.dumps({"tickers": ",".join(tickers)}, separators=(",", ":"))
    stamp = str(int(time.time()))
    request = urllib.request.Request(
        f"{host}/api/{COMMAND}", body.encode(),
        {"Content-Type": "application/json", "User-Agent": "submoa/1.0",
         "X-NtApi-PublicKey": public, "X-NtApi-Timestamp": stamp,
         "X-NtApi-Sig": sign(secret, body, stamp)})
    with _open(request, timeout=timeout) as response:
        data = json.load(response)
    try:
        return {quote["c"]: quote for quote in data["result"]["q"]}
    except (KeyError, TypeError):
        raise ValueError("Freedom24 sent no quotes") from None


def quotes_from(env=os.environ):
    """Quote function for the live space. Reads the Keychain once."""
    kept = []

    def fetch_quotes(tickers):
        if not kept:
            kept.append(load(env["FREEDOM24_KEY"]))
        return fetch(env["FREEDOM24_HOST"], env["FREEDOM24_KEY"], kept[0],
                     tickers)
    return fetch_quotes


# --------------------------------------------------------------------------- #
# Keychain
# --------------------------------------------------------------------------- #

def _security(*args, typed=None):
    return subprocess.run(["security", *args], input=typed, text=True,
                          capture_output=True, timeout=30)


def load(public, *keychain):
    done = _security("find-generic-password", "-s", SERVICE, "-a", public,
                     "-w", *keychain)
    if done.returncode:
        raise OSError("no Freedom24 key in the Keychain; "
                      "run: submoa connect")
    return done.stdout.rstrip("\n")


def save(public, secret, *keychain):
    """Sent through standard input, so it never shows in a process list."""
    forget(*keychain)
    _security("-i", typed=" ".join((
        "add-generic-password", "-s", f'"{SERVICE}"', "-a", f'"{public}"',
        "-X", secret.encode().hex(), *keychain)) + "\n")
    if load(public, *keychain) != secret:
        raise OSError("the Keychain did not keep the key")


def forget(*keychain):
    """Remove every saved key. Returns how many there were."""
    count = 0
    while not _security("delete-generic-password", "-s", SERVICE,
                        *keychain).returncode:
        count += 1
    return count


def write_settings(path, **values):
    """Replace these lines, keep the rest; None removes a line."""
    try:
        with open(path) as handle:
            lines = handle.read().splitlines()
    except FileNotFoundError:
        lines = []
    lines = [line for line in lines
             if line.partition("=")[0].strip() not in values]
    lines += [f"{key}={value}" for key, value in values.items() if value]
    with open(os.open(path + ".new", os.O_WRONLY | os.O_CREAT | os.O_TRUNC,
                      0o600), "w") as handle:
        handle.write("".join(f"{line}\n" for line in lines))
    os.replace(path + ".new", path)
    for key, value in values.items():
        os.environ.pop(key, None)
        if value:
            os.environ[key] = value


# --------------------------------------------------------------------------- #
# submoa connect, submoa disconnect
# --------------------------------------------------------------------------- #

def find_host(public, secret):
    """The site that accepts this key: each knows only its own keys."""
    for host in HOSTS:
        try:
            quote = fetch(host, public, secret, ["SPY.US"]).get("SPY.US", {})
        except urllib.error.HTTPError as exc:
            if exc.code in (401, 403):
                continue
            raise
        if "bbp" not in quote:          # a demo account gets names only
            raise ValueError("this is a demo account, which gets no quotes")
        return host
    raise ValueError("Freedom24 did not accept this key pair")


def compare(clock, account, public=live_paper.fetch_quotes):
    """Both routes, one after the other. Records nothing.

    Freedom24 gives accounts 15-minute-old data unless they subscribe,
    so signing in may make quotes worse. Checking the ETF price against
    the public route also catches old data with new time stamps.
    """
    sides = [live_paper.check(clock, source) for source in (public, account)]
    is_open = all(side["market_open"] for side in sides)
    rows = list(zip(*(side["quotes"] for side in sides)))
    live = is_open and all(
        mine["status"] == "live" and shown["etf"]
        and abs(mine["etf"] - shown["etf"])
        <= live_paper.MAX_PARITY_GAP * shown["etf"]
        for shown, mine in rows)
    return is_open, live, rows


def _cell(row):
    price = f"{row['etf']:.2f}" if row["etf"] else "no price"
    age = row["option_age_s"]
    return f"{price}, options {row['status']}" + (
        "" if age is None else f" {age:.0f} s old")


def connect(space, ask=input, hidden=getpass.getpass, compare=compare):
    public = os.environ.get("FREEDOM24_KEY", "")
    if public:
        print("Using the key saved earlier. To change it, run "
              "submoa disconnect first.")
        load(public)
    else:
        print(f"Make a key pair at {KEYS_PAGE}\n"
              "Do not allow it to trade: SubMOA only reads quotes.\n")
        public = ask("Public key: ").strip()
        secret = hidden("Secret key (nothing shows while you paste): ") \
            .strip()
        if not (KEY.fullmatch(public) and '"' not in public
                and KEY.fullmatch(secret)):
            raise ValueError("that does not look like a key pair")
        host = find_host(public, secret)
        save(public, secret)
        write_settings(space.settings, FREEDOM24_KEY=public,
                       FREEDOM24_HOST=host)
        print(f"Accepted by {host.partition('//')[2]}. "
              "The secret key is in your Keychain.")

    is_open, live, rows = compare(space.clock, quotes_from())
    print(f"\n{'':5}{'Public feed':34}Your account")
    for shown, mine in rows:
        print(f"{shown['symbol']:5}{_cell(shown):34}{_cell(mine)}")
    using = os.environ.get("QUOTES") == "account"
    if not is_open:
        print("\nThe US market is closed, so this cannot show whether your "
              "account's quotes\nare live. Run submoa connect again while "
              "it is open.")
    elif not live:
        print("\nYour account's quotes are not live. "
              "Real-time data is a paid subscription in\nthe Freedom24 "
              "client portal." + (" SubMOA is set to use them; to go back "
              "to the\npublic feed: submoa disconnect" if using else
              " SubMOA stays on the public feed."))
    elif using:
        print("\nYour account's quotes are live, and SubMOA uses them.")
    elif space.clock().astimezone(ET).date() >= live_rule.START:
        print("\nYour account's quotes are live. SubMOA stays on the public "
              "feed, because a new\nquote source would end the count that "
              f"began on {live_rule.START}.")
    elif ask("\nYour account's quotes are live. Use them instead of the "
             "public feed? [y/N] ").strip().lower() in ("y", "yes"):
        write_settings(space.settings, QUOTES="account")
        print("Set. To apply it: submoa restart")
    else:
        print("SubMOA stays on the public feed.")
    return 0


def disconnect(space):
    count = forget()
    write_settings(space.settings, **dict.fromkeys(SETTINGS))
    print(("The key is off this Mac" if count else "No key was saved")
          + f". Delete it on Freedom24 too: {KEYS_PAGE}\n"
            "To go back to the public feed now: submoa restart")
    return 0


def main(space, command):
    if sys.platform != "darwin":
        print("The key is kept in the macOS Keychain, so this works only "
              "on a Mac", file=sys.stderr)
        return 1
    if command == "disconnect":
        return disconnect(space)
    if not sys.stdin.isatty():          # so no program types the key
        print("Run submoa connect in your own Terminal window",
              file=sys.stderr)
        return 1
    try:
        return connect(space)
    except (OSError, ValueError) as exc:
        print(f"Not connected: {exc}", file=sys.stderr)
        return 1
