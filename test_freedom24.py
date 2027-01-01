import contextlib
import io
import json
import os
import re
import shutil
import subprocess
import tempfile
import unittest
import urllib.error
from datetime import datetime, timedelta
from unittest import mock

import freedom24 as f24
import live_paper as lp
from live_forward import ET

PUBLIC, SECRET = "a" * 32, "Z9+/=" * 8
TRIAL = datetime(2026, 12, 31, 10, 5, tzinfo=ET)


class Reply(io.BytesIO):
    pass


def side(status="live", etf=725.0, age=3.0, is_open=True):
    return {"market_open": is_open, "quotes": [
        {"symbol": s, "etf": etf, "status": status, "option_age_s": age}
        for s in lp.SYMBOLS]}


class Signing(unittest.TestCase):
    def test_known_signature(self):
        # RFC 4231 test case 2: the body and the time are signed joined
        self.assertEqual(
            f24.sign("Jefe", "what do ya want ", "for nothing?"),
            "5bdcc146bf60754e6a042426089575c75a003f089d2739839dec58b964ec3843")

    def test_request_carries_the_signature_but_never_the_secret(self):
        sent = []

        def answer(request, timeout):
            sent.append(request)
            return Reply(json.dumps({"result": {"q": [
                {"c": "SPY.US", "bbp": 1}]}}).encode())
        with mock.patch.object(f24, "_open", answer), \
                mock.patch.object(f24.time, "time", lambda: 1798728000.9):
            got = f24.fetch(f24.HOSTS[0], PUBLIC, SECRET,
                            ["SPY.US", "+SPY.04JAN2027.C725"])
        self.assertEqual(got, {"SPY.US": {"c": "SPY.US", "bbp": 1}})
        request, headers = sent[0], dict(sent[0].header_items())
        self.assertEqual(request.full_url,
                         "https://freedom24.com/api/getStockQuotesJson")
        self.assertEqual(request.data,
                         b'{"tickers":"SPY.US,+SPY.04JAN2027.C725"}')
        self.assertEqual(headers["X-ntapi-timestamp"], "1798728000")
        self.assertEqual(headers["X-ntapi-sig"], f24.sign(
            SECRET, request.data.decode(), "1798728000"))
        self.assertNotIn(SECRET, str(headers) + request.full_url
                         + request.data.decode())

    def test_other_addresses_and_redirects_are_refused(self):
        with self.assertRaises(ValueError):
            f24.fetch("https://example.com", PUBLIC, SECRET, ["SPY.US"])
        self.assertIsNone(f24._NoRedirect().redirect_request(
            None, None, 302, "", {}, "https://example.com"))

    def test_an_answer_without_quotes_is_an_error(self):
        for data in ({"error": "x", "code": 1}, {"result": None}, []):
            with mock.patch.object(f24, "_open", lambda *a, **k: Reply(
                    json.dumps(data).encode())), \
                    self.assertRaises(ValueError):
                f24.fetch(f24.HOSTS[0], PUBLIC, SECRET, ["SPY.US"])

    def test_only_the_quote_command_can_be_sent(self):
        with open(f24.__file__) as handle:
            code = handle.read()
        self.assertEqual(re.findall(r"/api/([^\"'\s]*)", code), ["{COMMAND}"])
        self.assertEqual(code.count("urllib.request.Request("), 1)
        self.assertEqual(f24.COMMAND, "getStockQuotesJson")


class Comparing(unittest.TestCase):
    def judge(self, public, mine):
        with mock.patch.object(f24.live_paper, "check",
                               side_effect=[public, mine]):
            return f24.compare(lambda: TRIAL, None)[:2]

    def test_live_only_when_every_quote_is_and_the_price_agrees(self):
        good = side()
        self.assertEqual(self.judge(good, side()), (True, True))
        self.assertEqual(self.judge(good, side("stale", age=903)),
                         (True, False))
        # delayed data with current time stamps agrees with itself only
        self.assertEqual(self.judge(good, side(etf=726.5)), (True, False))
        self.assertEqual(self.judge(side(etf=None, status="no_price"),
                                    side()), (True, False))
        self.assertEqual(self.judge(side(is_open=False),
                                    side(is_open=False)), (False, False))

    def test_quotes_without_times_never_count_as_live(self):
        # the documented answer lists no quote times
        quote = lp.parse_quote({"bbp": 1.0, "bap": 1.02}, TRIAL)
        self.assertFalse(lp._fresh(quote))


class Command(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.path = os.path.join(folder.name, "settings.env")
        with open(self.path, "w") as handle:
            handle.write("NTFY_TOPIC=keep-me\n")
        self.now, self.saved, self.asked = TRIAL, {}, []
        self.space = mock.Mock(settings=self.path, clock=lambda: self.now)
        self.result, self.hosts = (True, True, []), {f24.HOSTS[0]}
        for name, value in (
                ("save", lambda p, s: self.saved.update({p: s})),
                ("load", lambda p: self.saved[p]),
                ("forget", self.forget), ("fetch", self.fetch)):
            patch = mock.patch.object(f24, name, value)
            patch.start()
            self.addCleanup(patch.stop)
        env = mock.patch.dict(os.environ)
        env.start()
        self.addCleanup(env.stop)
        for key in f24.SETTINGS:
            os.environ.pop(key, None)

    def forget(self):
        count = len(self.saved)
        self.saved.clear()
        return count

    def fetch(self, host, public, secret, tickers):
        if host not in self.hosts:
            raise urllib.error.HTTPError(host, 403, "no", {}, None)
        return {"SPY.US": {"c": "SPY.US", "bbp": 725.0}}

    def connect(self, answer="n", secret=SECRET):
        def ask(text):
            self.asked.append(text)
            return PUBLIC if "Public" in text else answer
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            f24.connect(self.space, ask, lambda _: secret,
                        lambda *_: self.result)
        self.assertNotIn(SECRET, out.getvalue())
        return out.getvalue()

    def settings(self):
        with open(self.path) as handle:
            return handle.read()

    def test_key_is_saved_and_the_public_feed_stays_by_default(self):
        self.connect()
        self.assertEqual(self.saved, {PUBLIC: SECRET})
        self.assertEqual(self.settings(), (
            f"NTFY_TOPIC=keep-me\nFREEDOM24_KEY={PUBLIC}\n"
            "FREEDOM24_HOST=https://freedom24.com\n"))
        self.assertEqual(os.stat(self.path).st_mode & 0o777, 0o600)

    def test_owner_can_switch_and_go_back(self):
        self.connect("y")
        self.assertIn("QUOTES=account", self.settings())
        with contextlib.redirect_stdout(io.StringIO()):
            f24.disconnect(self.space)
        self.assertEqual(self.settings(), "NTFY_TOPIC=keep-me\n")
        self.assertEqual(self.saved, {})

    def test_the_question_is_asked_only_when_live_and_before_the_count(self):
        for result, now in (((True, False, []), TRIAL),
                            ((False, False, []), TRIAL),
                            ((True, True, []), TRIAL + timedelta(days=4))):
            self.result, self.now, self.asked = result, now, []
            self.connect("y")
            self.assertFalse([t for t in self.asked if "y/N" in t])
            self.assertNotIn("QUOTES", self.settings())

    def test_a_key_from_the_other_site_is_found(self):
        self.hosts = {f24.HOSTS[1]}
        self.assertIn("Accepted by tradernet.com", self.connect())

    def test_a_refused_or_malformed_key_saves_nothing(self):
        self.hosts = set()
        for secret in (SECRET, "two words", ""):
            with self.assertRaises(ValueError):
                self.connect(secret=secret)
        self.assertEqual((self.saved, self.settings()),
                         ({}, "NTFY_TOPIC=keep-me\n"))

    def test_a_demo_account_is_named(self):
        with mock.patch.object(f24, "fetch", lambda *_: {
                "SPY.US": {"c": "SPY.US"}}), \
                self.assertRaisesRegex(ValueError, "demo"):
            self.connect()

    def test_a_saved_key_is_not_asked_for_again(self):
        self.connect()
        self.asked = []
        self.connect()
        self.assertFalse([t for t in self.asked if "Public" in t])

    def test_only_a_person_at_a_terminal_can_enter_a_key(self):
        with mock.patch.object(f24.sys, "platform", "darwin"), \
                mock.patch.object(f24.sys, "stdin", io.StringIO()), \
                contextlib.redirect_stderr(io.StringIO()) as err:
            self.assertEqual(f24.main(self.space, "connect"), 1)
        self.assertIn("your own Terminal", err.getvalue())


@unittest.skipUnless(shutil.which("security"), "macOS only")
class Keychain(unittest.TestCase):
    def test_round_trip_in_a_throwaway_keychain(self):
        with tempfile.TemporaryDirectory() as folder:
            chain = os.path.join(folder, "test.keychain")
            subprocess.run(["security", "create-keychain", "-p", "x", chain],
                           check=True)
            try:
                f24.save(PUBLIC, SECRET, chain)
                self.assertEqual(f24.load(PUBLIC, chain), SECRET)
                f24.save("b" * 32, "another-secret", chain)
                with self.assertRaises(OSError):      # one key at a time
                    f24.load(PUBLIC, chain)
                self.assertEqual(f24.forget(chain), 1)
            finally:
                subprocess.run(["security", "delete-keychain", chain],
                               check=True)


if __name__ == "__main__":
    unittest.main()
