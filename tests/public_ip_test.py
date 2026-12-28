#!/usr/bin/env python3
"""How WARHOST finds out its public address: which service counts, when it asks again, and what is no address.

No network. The services are a wget of the test's own.
"""
import os
import pathlib
import sys
import tempfile
import threading
import time
import unittest

REPO = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO))

from warhost import programs, public_ip  # noqa: E402

A, B, C = "203.0.113.10", "203.0.113.20", "203.0.113.30"


class Clock:
    time = 1000.0

    def steady(self):
        return self.time


class Test(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory(prefix="warhost-address-")
        self.addCleanup(folder.cleanup)
        self.folder, self.clock, self.said, self.woken = pathlib.Path(folder.name), Clock(), [], threading.Event()
        before = public_ip.say
        self.addCleanup(setattr, public_ip, "say", before)
        public_ip.say = self.said.append
        self.never = threading.Event()
        # Answers with the file named after the service, and notes the question. No file is no answer.
        self.wget("""for last; do :; done
echo "$last" >> "$HERE/calls"
name=${last#https://}
[ -f "$HERE/$name" ] || exit 4
cat "$HERE/$name"
""")
        self.ip = self.new()

    def wget(self, script):
        path = self.folder / "wget"
        path.write_text(f"#!/bin/sh\nHERE='{self.folder}'\n{script}")
        path.chmod(0o755)

    def new(self, typed="", **more):
        return public_ip.PublicIP(typed, {"PATH": f"{self.folder}:{os.environ['PATH']}", **more}, self.clock, self.woken.set)

    def services(self, amazon=None, cloudflare=None):
        for name, answer in (("checkip.amazonaws.com", amazon), ("ipv4.icanhazip.com", cloudflare)):
            path = self.folder / name
            path.unlink(missing_ok=True)
            if answer is not None:
                path.write_text(answer)

    def calls(self):
        """The services that were asked since the last call of this."""
        path = self.folder / "calls"
        found = path.read_text().split() if path.exists() else []
        path.unlink(missing_ok=True)
        return ["amazon" if "amazonaws" in line else "cloudflare" for line in found]

    def later(self, seconds=600):
        self.clock.time += seconds
        return self.ip.find(self.never)


class Finding(Test):
    def test_the_first_answer_is_enough_for_a_start(self):
        self.services(A + "\n", B)
        self.assertEqual((self.ip.find(self.never), self.calls()), (A, ["amazon"]))
        self.assertNotIn(A, "".join(self.said), "people post their logs")

    def test_the_second_one_is_there_when_the_first_is_not(self):
        self.services(None, A + "\n")
        self.assertEqual((self.ip.find(self.never), self.calls()), (A, ["amazon", "cloudflare"]))

    def test_nobody_answers(self):
        self.assertEqual((self.ip.find(self.never), self.said), ("", []))
        self.services(A)
        self.assertEqual(self.later(), A)
        self.services()
        self.assertEqual(self.later(), A, "what is known stays")

    def test_a_typed_address_asks_nobody(self):
        self.services(B, B)
        self.ip = self.new(A)
        self.assertEqual((self.ip.find(self.never), self.ip.found, self.ip.wait()), (A, "", 3600))
        self.ip.tick()
        self.assertEqual(self.calls(), [])

    def test_what_is_no_address_of_an_internet_connection(self):
        for answer in ("", "<html>Sign in to the hotel</html>", "10.0.1.5", "192.168.1.5", "100.64.1.1", "127.0.0.1", "0.0.0.0", "255.255.255.255", "224.0.0.1",
                       "2001:db8::1", "300.1.1.1", f"{A} -port=1", f"{A}\n{B}", "\xff", "1" * 5000):
            self.services(answer, answer)
            self.assertEqual(self.new().find(self.never), "", answer[:40])

    def test_a_new_address_counts_when_both_say_so_or_one_is_silent(self):
        self.services(A, A)
        self.ip.find(self.never)
        for amazon, cloudflare, wanted in ((B, B, B), (C, None, C), (None, A, A)):
            self.services(amazon, cloudflare)
            self.assertEqual(self.later(), wanted)

    def test_two_internet_connections_change_nothing(self):
        self.services(A, A)
        self.ip.find(self.never)
        for amazon, cloudflare in ((B, A), (A, B), (B, C)):
            self.services(amazon, cloudflare)
            self.assertEqual(self.later(), A)

    def test_five_servers_that_start_together_ask_once(self):
        self.services(A)
        found = []
        threads = [threading.Thread(target=lambda: found.append(self.ip.find(self.never))) for _ in range(5)]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join(10)
        self.assertEqual((found, self.calls()), ([A] * 5, ["amazon"]))

    def test_five_servers_that_start_together_wait_once_for_nobody(self):
        for _ in range(5):
            self.ip.find(self.never)
        self.assertEqual(self.calls(), ["amazon", "cloudflare"])

    def test_the_services_get_no_secrets(self):
        self.wget("""env > "$HERE/seen"; echo "$@" >> "$HERE/seen"; exit 4\n""")
        self.new(EUGEN_LOGIN="LOGINVALUE", EUGEN_DEDICATED_KEY="KEYVALUE", WEB_PASSWORD="WORDVALUE").find(self.never)
        seen = (self.folder / "seen").read_text()
        self.assertIn("https://", seen)
        for secret in ("LOGINVALUE", "KEYVALUE", "WORDVALUE"):
            self.assertNotIn(secret, seen)

    def test_the_answer_of_a_question_that_broke_off_does_not_count(self):
        # A connection that ends too early can leave the first half of the address, which is an address too.
        self.wget("echo 203.0.113.1; exit 4\n")
        self.assertEqual(self.ip.find(self.never), "")

    def asks(self, stop, ended):
        try:
            self.ip.find(stop)
        except programs.CalledOff:
            ended.append(True)

    def test_a_stop_ends_the_question(self):
        self.wget("echo $$ >> \"$HERE/calls\"; exec sleep 100\n")
        stop, ended = threading.Event(), []
        thread = threading.Thread(target=self.asks, args=(stop, ended), daemon=True)
        thread.start()
        end = time.monotonic() + 10
        while not (self.folder / "calls").exists() and time.monotonic() < end:
            time.sleep(0.01)
        stop.set()
        thread.join(5)
        self.assertEqual(ended, [True])

    def test_a_stop_ends_the_wait_for_another_server_s_question(self):
        self.ip.asking.acquire()
        self.addCleanup(self.ip.asking.release)
        stop, ended = threading.Event(), []
        thread = threading.Thread(target=self.asks, args=(stop, ended), daemon=True)
        thread.start()
        stop.set()
        thread.join(5)
        self.assertEqual(ended, [True])


class LookingAgain(Test):
    def looked(self):
        self.assertTrue(self.woken.wait(10), "the look has not ended")
        self.woken.clear()

    def test_it_looks_every_ten_minutes_and_says_so(self):
        self.services(A, A)
        self.assertEqual(self.ip.wait(), 3600, "nothing is due before the first start")
        self.ip.find(self.never)
        self.calls()
        self.assertEqual(self.ip.wait(), public_ip.EVERY)
        self.clock.time += public_ip.EVERY - 1
        self.ip.tick()
        self.assertEqual(self.calls(), [])
        self.services(B, B)
        self.clock.time += 1
        self.assertEqual(self.ip.wait(), 0)
        self.ip.tick()
        self.looked()
        self.assertEqual((self.ip.found, self.ip.wait()), (B, public_ip.EVERY))

    def test_a_server_that_waits_for_the_address_gets_it_the_next_time_it_asks(self):
        self.ip.find(self.never)
        self.clock.time += 30
        self.assertFalse(self.ip.turned_up())
        self.looked()
        self.services(A)
        self.clock.time += 30
        self.assertFalse(self.ip.turned_up())
        self.looked()
        self.assertTrue(self.ip.turned_up())

    def test_a_look_that_ends_at_once_does_not_block_the_next(self):
        self.ip = public_ip.PublicIP("", {"PATH": "/nowhere"}, self.clock, self.woken.set)
        for _ in range(20):
            self.clock.time += 30
            self.ip.look()
            self.looked()


if __name__ == "__main__":
    unittest.main()
