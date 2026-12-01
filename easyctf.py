#!/usr/bin/env python3
"""EasyCTF: guard your 4-digit code, crack everyone else's.

One script, several jobs (the Docker image links `play` and `scoreboard` to it):
  easyctf              run your flag server (the container's default)
  play [ip]            attack someone's flag
  scoreboard           the host's live scoreboard
  easyctf selftest     quick sanity check
"""
import os
import re
import sys
import threading
from collections import Counter

FLAG_PORT = 9000
BOARD_PORT = 9100
ONLINE_FOR = 45  # seconds since last heartbeat that still counts as online


def hint(secret, guess):
    """(digits in common, digits in the right spot), like Mastermind."""
    spot = sum(a == b for a, b in zip(secret, guess))
    right = sum((Counter(secret) & Counter(guess)).values())
    return right, spot


def points(guesses):
    return max(10, 110 - 10 * guesses)


def valid_name(s):
    return re.fullmatch(r"[a-z0-9_-]{1,12}", s) is not None


def valid_secret(s):
    return re.fullmatch(r"[0-9]{4}", s) is not None  # not \d: that accepts any Unicode digit


class Scoreboard:
    def __init__(self):
        self.players = {}  # name -> {ip, seen, points, captures, cracked}
        self.captured = set()  # (attacker, flag) already scored
        self.feed = []
        self.lock = threading.Lock()

    def request(self, ip, words, now):
        with self.lock:
            match words:
                case ["REGISTER", name] if valid_name(name):
                    p = self.players.get(name)
                    if p and p["ip"] != ip and now - p["seen"] < ONLINE_FOR:
                        return "ERR name taken: pick another NAME"
                    p = p or self.players.setdefault(name, dict(points=0, captures=0, cracked=0))
                    p.update(ip=ip, seen=now)
                    return "OK"
                case ["CAPTURE", attacker, defender, guesses, flag] if guesses.isdigit():
                    a, d = self.players.get(attacker), self.players.get(defender)
                    if not d or d["ip"] != ip:
                        return "ERR not your flag"
                    if not a or a is d:
                        return "ERR unknown attacker"
                    if (attacker, flag) in self.captured:
                        return "ERR already counted"
                    self.captured.add((attacker, flag))
                    pts = points(int(guesses))
                    a["points"] += pts
                    a["captures"] += 1
                    d["cracked"] += 1
                    self.feed.append(f"{attacker} cracked {defender}'s flag in {guesses} guesses (+{pts})")
                    return "OK"
                case ["LIST"]:
                    online = [f"{n} {p['ip']}" for n, p in self.players.items() if now - p["seen"] < ONLINE_FOR]
                    return "\n".join(online + ["END"])
            return "ERR bad request"

    def render(self, now):
        with self.lock:
            rows = sorted(self.players.items(), key=lambda kv: (-kv[1]["points"], kv[0]))
            online = sum(now - p["seen"] < ONLINE_FOR for p in self.players.values())
            out = [f" EASYCTF SCOREBOARD{online:>24} online", ""]
            if not rows:
                out.append(" Waiting for players... tell them this VM's IP for SCOREBOARD=")
            else:
                out.append(f" {'#':>2}  {'PLAYER':<12}  ONLINE  CAPTURES  CRACKED  POINTS")
                for i, (name, p) in enumerate(rows, 1):
                    dot = "●" if now - p["seen"] < ONLINE_FOR else "○"
                    out.append(f" {i:>2}  {name:<12}    {dot}    {p['captures']:>8}  {p['cracked']:>7}  {p['points']:>6}")
            out += ["", " LIVE"] + [f" {e}" for e in self.feed[-5:]]
            return "\n".join(out)


def selftest():
    assert hint("4213", "1234") == (4, 1)
    assert hint("1122", "1222") == (3, 3)
    assert hint("1122", "2211") == (4, 0)
    assert hint("1234", "5678") == (0, 0)
    assert [points(g) for g in (1, 6, 10, 15)] == [100, 50, 10, 10]
    assert valid_name("alex") and valid_name("a_b-9") and not valid_name("") and not valid_name("x" * 13) and not valid_name("Al ex")
    assert valid_secret("0420") and not valid_secret("123") and not valid_secret("12345") and not valid_secret("١٢٣٤")
    b = Scoreboard()
    assert b.request("10.0.0.1", ["REGISTER", "alex"], 0) == "OK"
    assert b.request("10.0.0.2", ["REGISTER", "jordan"], 0) == "OK"
    assert b.request("10.0.0.9", ["REGISTER", "alex"], 10).startswith("ERR")  # taken, still online
    assert b.request("10.0.0.2", ["CAPTURE", "alex", "jordan", "6", "EASYCTF{jordan-4213}"], 20) == "OK"
    assert b.request("10.0.0.2", ["CAPTURE", "alex", "jordan", "6", "EASYCTF{jordan-4213}"], 21).startswith("ERR")  # dupe
    assert b.request("10.0.0.1", ["CAPTURE", "jordan", "jordan", "1", "EASYCTF{jordan-0000}"], 22).startswith("ERR")  # wrong IP / self
    assert b.players["alex"]["points"] == 50 and b.players["jordan"]["cracked"] == 1
    assert b.request("10.0.0.2", ["LIST"], 30) == "alex 10.0.0.1\njordan 10.0.0.2\nEND"
    assert b.request("10.0.0.2", ["LIST"], 100) == "END"  # nobody heartbeated
    assert b.request("10.0.0.9", ["REGISTER", "alex"], 100) == "OK"  # stale name can be reclaimed
    assert b.request("10.0.0.9", ["BOGUS"], 100).startswith("ERR")
    assert "alex cracked jordan's flag in 6 guesses (+50)" in b.render(100)
    print("selftest OK")


COMMANDS = {"selftest": selftest}


def main():
    cmd, args = os.path.basename(sys.argv[0]).removesuffix(".py"), sys.argv[1:]
    if cmd not in COMMANDS:  # called as `easyctf [command]`
        cmd, args = (args[0], args[1:]) if args else ("server", [])
    if cmd not in COMMANDS:
        sys.exit(__doc__)
    sys.exit(COMMANDS[cmd](*args))


if __name__ == "__main__":
    main()
