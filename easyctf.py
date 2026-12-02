#!/usr/bin/env python3
"""EasyCTF: guard your 4-digit code, crack everyone else's.

One script, several jobs (the Docker image links `play` and `scoreboard` to it):
  easyctf              run your flag server (the container's default)
  play [ip]            the game window: attack a flag, change your code
  scoreboard           the host's live scoreboard (also a web page on port 8080)
  easyctf selftest     quick sanity check
"""
import html
import math
import os
import re
import shutil
import socket
import socketserver
import sys
import tempfile
import textwrap
import threading
import time
from collections import Counter
from http.server import BaseHTTPRequestHandler

FLAG_PORT = 9000
BOARD_PORT = 9100
WEB_PORT = 8080  # the host's browser view of the scoreboard
SAVED = "/tmp/easyctf-player"  # answers from the setup questions, for `play`
ONLINE_FOR = 45  # seconds since last heartbeat that still counts as online
HEARTBEAT = 15
MAX_WRONG = 10  # wrong guesses per connection before the cooldown
COOLDOWN = 30
SECRET_FILE = os.path.join(tempfile.gettempdir(), "easyctf-secret")  # play's "change my code" rewrites it
CRACKED_FILE = os.path.join(tempfile.gettempdir(), "easyctf-cracked")  # "<code> <who cracked it>...", for play's menu
WIDTH = 64  # play's window

socketserver.ThreadingTCPServer.allow_reuse_address = True
socketserver.ThreadingTCPServer.daemon_threads = True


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


def read_words(path):
    try:
        with open(path) as f:
            return f.read().split()
    except OSError:
        return []


def read_secret():
    """The code of the flag server running here, or None if there isn't one."""
    s = " ".join(read_words(SECRET_FILE))
    return s if valid_secret(s) else None


def cracked_by(code):
    """Who has cracked this code. A list saved for an older code doesn't count."""
    words = read_words(CRACKED_FILE)
    return words[1:] if words[:1] == [code] else []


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

    def render(self, now, rows=24):
        """The screen, at most rows-1 lines so the top never scrolls off a small console."""
        with self.lock:
            ranked = sorted(self.players.items(), key=lambda kv: (-kv[1]["points"], kv[0]))
            online = sum(now - p["seen"] < ONLINE_FOR for p in self.players.values())
            feed = self.feed[-5:]
            room = max(1, rows - 6 - len(feed))  # minus title, blanks, header, LIVE, cursor line
            out = [f" EASYCTF SCOREBOARD{online:>24} online", ""]
            if not ranked:
                out.append(" Waiting for players... tell them this VM's IP address.")
            else:
                out.append(f" {'#':>2}  {'PLAYER':<12}  ONLINE  CAPTURES  CRACKED  POINTS")
                shown = ranked if len(ranked) <= room else ranked[:room - 1]
                for i, (name, p) in enumerate(shown, 1):
                    dot = "●" if now - p["seen"] < ONLINE_FOR else "○"
                    out.append(f" {i:>2}  {name:<12}    {dot}    {p['captures']:>8}  {p['cracked']:>7}  {p['points']:>6}")
                if len(shown) < len(ranked):
                    out.append(f" ... and {len(ranked) - len(shown)} more")
            out += ["", " LIVE"] + [f" {e}" for e in feed]
            return "\n".join(out)

    def html(self, now):
        """The web page's board: everyone ranked, newest captures first."""
        with self.lock:
            ranked = sorted(self.players.items(), key=lambda kv: (-kv[1]["points"], kv[0]))
            online = sum(now - p["seen"] < ONLINE_FOR for p in self.players.values())
            rows = "".join(
                f'<tr><td class="num">{i}</td><td>{html.escape(n)}</td>'
                f'<td class="{"on" if now - p["seen"] < ONLINE_FOR else "off"}">●</td>'
                f'<td class="num">{p["captures"]}</td><td class="num">{p["cracked"]}</td><td class="num pts">{p["points"]}</td></tr>'
                for i, (n, p) in enumerate(ranked, 1))
            feed = "".join(f"<li>{html.escape(e)}</li>" for e in reversed(self.feed[-8:]))
        table = ('<table><tr><th class="num">#</th><th>Player</th><th>Online</th><th class="num">Captures</th>'
                 f'<th class="num">Cracked</th><th class="num">Points</th></tr>{rows}</table>' if rows
                 else '<p class="dim">Waiting for players... tell them this VM\'s IP address.</p>')
        return (f'<header><h1>EASY<span>CTF</span></h1><div class="dim">{online} online</div></header>{table}'
                f'<h2>Live</h2><ul>{feed or "<li class=dim>No captures yet.</li>"}</ul>')


PAGE = """<!doctype html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>EasyCTF Scoreboard</title>
<style>
:root { color-scheme: dark; --bg: #0b0f14; --line: #1f2a37; --text: #e6edf3; --dim: #7d8b99; --accent: #3fb950; --gold: #f2cc60; }
body { margin: 0; background: var(--bg); color: var(--text); font: 20px/1.4 ui-monospace, SFMono-Regular, Menlo, Consolas, monospace; }
main { max-width: 960px; margin: 0 auto; padding: 32px 16px; }
header { display: flex; justify-content: space-between; align-items: baseline; flex-wrap: wrap; gap: 16px; }
h1 { margin: 0; font-size: clamp(32px, 6vw, 56px); letter-spacing: .08em; }
h1 span, .on { color: var(--accent); }
h2 { margin: 40px 0 8px; font-size: 14px; color: var(--dim); text-transform: uppercase; letter-spacing: .15em; }
.dim, .off { color: var(--dim); }
table { width: 100%; border-collapse: collapse; margin-top: 24px; font-variant-numeric: tabular-nums; }
th { padding: 8px; text-align: left; font-size: 14px; font-weight: normal; color: var(--dim); text-transform: uppercase; letter-spacing: .1em; }
td { padding: 12px 8px; border-top: 1px solid var(--line); }
.num { text-align: right; }
.pts { font-weight: bold; }
tr:nth-child(2) td { color: var(--gold); }
ul { margin: 0; padding: 0; list-style: none; }
li { padding: 6px 0; }
</style></head>
<body><main id="board" class="dim">Loading...</main>
<script>
async function tick() {
  try { document.getElementById("board").innerHTML = await (await fetch("board")).text(); } catch (e) {}
}
tick(); setInterval(tick, 2000);
</script></body></html>
"""


def connect(host, port):
    try:
        return socket.create_connection((host, port), timeout=5)
    except ValueError as e:  # a mangled address like 192.168..10 isn't an OSError
        raise OSError(f"bad address {host!r}") from e


def ask(host, line):
    """Send one request to the scoreboard and return its reply lines."""
    with connect(host, BOARD_PORT) as s:
        s.sendall(f"{line}\n".encode())
        s.shutdown(socket.SHUT_WR)
        return s.makefile(encoding="utf-8", errors="replace").read().splitlines()


def serve(port, handle, timeout):
    """Run handle(ip, rfile, wfile) for every connection, one thread each."""
    class Handler(socketserver.StreamRequestHandler):
        def handle(self):
            try:
                handle(self.client_address[0], self.rfile, self.wfile)
            except OSError:
                pass  # they hung up or went idle

    Handler.timeout = timeout
    socketserver.ThreadingTCPServer(("", port), Handler).serve_forever()


def scoreboard():
    board = Scoreboard()

    def handle(ip, rfile, wfile):
        words = rfile.readline(200).decode("utf-8", "replace").split()
        wfile.write((board.request(ip, words, time.time()) + "\n").encode())

    def draw():
        while True:
            print("\033[2J\033[H" + board.render(time.time(), shutil.get_terminal_size().lines), flush=True)
            time.sleep(2)

    class Web(BaseHTTPRequestHandler):
        def do_GET(self):
            body = (board.html(time.time()) if self.path == "/board" else PAGE).encode()
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, *_):
            pass  # would scribble over the terminal board

    threading.Thread(target=draw, daemon=True).start()
    # A plain TCP server, not HTTPServer: that one does a reverse-DNS lookup on startup that can take seconds.
    web = socketserver.ThreadingTCPServer(("", WEB_PORT), Web)  # bound before the board, so it's up first
    threading.Thread(target=web.serve_forever, daemon=True).start()
    serve(BOARD_PORT, handle, timeout=5)


def setting(key, question, ok, rule):
    """The -e value if it's good, else ask in the terminal (docker run -it) until it is."""
    value = os.environ.get(key, "").strip()
    while sys.stdin.isatty() and not ok(value):
        value = input(question).strip()
        if not ok(value):
            print(f"    {rule}")
    return value


def server():
    asking = sys.stdin.isatty()
    if asking:
        print("\n  EasyCTF - set up your flag\n")
    name = setting("NAME", "  Your player name: ", lambda s: valid_name(s.lower()), "1-12 characters: a-z, 0-9, _ or -").lower()
    secret = setting("SECRET", "  Your secret 4-digit code: ", valid_secret, "Exactly 4 digits, like 4213")
    board = setting("SCOREBOARD", "  Scoreboard IP (it's on the board): ", bool, "Type the host's IP, like 192.168.1.10")
    if not valid_name(name):
        return "NAME must be 1-12 characters: a-z, 0-9, _ or -    e.g.  -e NAME=alex"
    if not valid_secret(secret):
        return "SECRET must be exactly 4 digits    e.g.  -e SECRET=4213"
    with open(SECRET_FILE, "w") as f:  # from here on, play can change it
        f.write(secret)
    lock = threading.Lock()
    tries = Counter()  # attacker -> guesses so far (survives reconnects)
    captured = set()  # attackers who already have this flag
    cooldown = {}  # ip -> time they may reconnect

    def current():
        """The code right now (hold the lock). A new one from play starts everyone over."""
        nonlocal secret
        new = read_secret() or secret
        if new != secret:
            secret = new
            tries.clear()
            captured.clear()
        return secret

    def handle(ip, rfile, wfile):
        def say(text, end="\n"):
            wfile.write((text + end).encode())

        say(f"EasyCTF: you're attacking {name}'s flag. Crack the 4-digit code!")
        say("name> ", end="")
        attacker = rfile.readline(100).decode("utf-8", "replace").strip().lower()
        # Checked after reading the name: hanging up on unread input resets the
        # connection, and the client may never see this message.
        wait = cooldown.get(ip, 0) - time.time()
        if wait > 0:
            return say(f"Cooling down, try again in {math.ceil(wait)}s.")
        if not valid_name(attacker):
            return say("Names are 1-12 characters: a-z, 0-9, _ or -")
        if attacker == name:
            return say("You can't attack yourself!")
        with lock:
            current()
            if attacker in captured:
                return say("You already captured this flag.")
        wrong = 0
        while True:
            say("guess> ", end="")
            line = rfile.readline(100)
            if not line:
                return
            guess = line.decode("utf-8", "replace").strip()
            if not valid_secret(guess):
                say("  Enter exactly 4 digits.")
                continue
            with lock:
                code = current()
                if attacker in captured:  # cracked it on another connection meanwhile
                    return say("You already captured this flag.")
                tries[attacker] += 1
                n = tries[attacker]
                if guess == code:
                    captured.add(attacker)
                    with open(CRACKED_FILE, "w") as f:
                        f.write(" ".join([code, *sorted(captured)]))
            if guess == code:
                flag = f"EASYCTF{{{name}-{code}}}"
                say(f"  FLAG CAPTURED! {flag}  ({n} guesses, +{points(n)} points)")
                print(f"{attacker} cracked your flag in {n} guesses!", flush=True)
                if board:
                    try:
                        reply = ask(board, f"CAPTURE {attacker} {name} {n} {flag}")
                    except OSError:
                        reply = ["the scoreboard is unreachable"]
                    if reply != ["OK"]:
                        print(f"  (not scored: {' '.join(reply)})", flush=True)
                return
            right, spot = hint(code, guess)
            say(f"  {right} right digit(s), {spot} in the right spot")
            wrong += 1
            if wrong >= MAX_WRONG:
                cooldown[ip] = time.time() + COOLDOWN
                return say(f"Too many guesses - cooling down for {COOLDOWN}s.")

    def heartbeat():
        status = None
        while True:
            try:
                reply = ask(board, f"REGISTER {name}")
                if reply != ["OK"]:
                    print(f"The scoreboard said: {' '.join(reply) or 'nothing'}", flush=True)
                    os._exit(1)
                new = f"Registered with the scoreboard at {board}."
            except OSError:
                new = f"Can't reach the scoreboard at {board} - still trying. Is SCOREBOARD right?"
            if new != status:  # only log changes, not every heartbeat
                print(new, flush=True)
                status = new
            time.sleep(HEARTBEAT)

    if asking:
        with open(SAVED, "w") as f:  # `docker exec ... play` doesn't see what was typed here
            f.write(f"{name} {board}")
        print(f"\n  All set, {name}! To leave your flag running in the background,")
        print("  press Ctrl-P then Ctrl-Q. (Ctrl-C stops your flag.)\n")
    print(f"EasyCTF flag server for '{name}' listening on port {FLAG_PORT}.", flush=True)
    if board:
        threading.Thread(target=heartbeat, daemon=True).start()
    else:
        print("No SCOREBOARD set - playing without scores.", flush=True)
    serve(FLAG_PORT, handle, timeout=600)


def window(title, body, prompt, one_key=False):
    """Repaint the whole terminal as one fixed menu window, like a Windows batch script, and read the answer."""
    cols, rows = shutil.get_terminal_size()
    pad = " " * max(0, (cols - WIDTH) // 2)
    rule = "_" * WIDTH
    body = ["    " + line for line in body[-max(1, rows - 9):]]  # a long game keeps its newest lines
    screen = ["", rule, "", title.center(WIDTH).rstrip(), rule, "", *body, rule, ""]
    print("\033[2J\033[H" + "\n".join(pad + line for line in screen))
    if not one_key:
        return input(pad + prompt).strip()
    print(pad + prompt, end="", flush=True)
    if os.name == "nt" or not sys.stdin.isatty():
        return input().strip()[:1]  # tests pipe their keys in as lines
    import termios
    import tty
    fd = sys.stdin.fileno()
    old = termios.tcgetattr(fd)
    try:
        tty.setcbreak(fd)  # one keypress, no Enter
        return os.read(fd, 8).decode("utf-8", "replace")[:1]  # 8: an arrow key's escape code is one press
    finally:
        termios.tcsetattr(fd, termios.TCSADRAIN, old)


def play(ip=None, *_):  # ignores a port typed after the IP, as in `nc <ip> 9000`
    try:
        import readline  # noqa: F401  arrow keys and history for input()
    except ImportError:
        pass  # not on Windows
    saved = read_words(SAVED)  # what the setup questions were answered with
    saved_name, saved_board = saved if len(saved) == 2 else ("", "")
    me = (os.environ.get("NAME") or saved_name).strip().lower()
    board = (os.environ.get("SCOREBOARD") or saved_board).strip()
    title = f"EASYCTF  -  {me or 'no NAME set'}"

    def back(top, lines):
        window(top, lines, "Press any key to go back to the menu...", one_key=True)

    def relay(sock, top):
        """Play one game over sock, redrawing the window at every guess. Returns the transcript."""
        lines = []
        try:
            sock.sendall(f"{me}\n".encode())  # answers the name> prompt for you
            incoming = sock.makefile(encoding="utf-8", errors="replace", newline="")
            buf, waiting = "", False  # waiting = we sent a guess and heard nothing back yet
            while ch := incoming.read(1):
                buf, waiting = buf + ch, False
                if buf == "name> ":
                    buf = ""
                elif buf == "guess> ":
                    guess = window(top, lines, buf)
                    lines.append(buf + guess)
                    sock.sendall(f"{guess}\n".encode())
                    buf, waiting = "", True
                elif ch == "\n":
                    lines.append(buf.rstrip())
                    buf = ""
            if waiting:  # the server hung up on a guess instead of answering it
                raise ConnectionError
        except OSError:  # e.g. they replaced their container mid-game
            lines += ["", "Lost the connection - they may have restarted their flag."]
        except KeyboardInterrupt:  # Ctrl-C leaves the game, not the window
            lines += ["", "You left the game."]
        return lines

    def attack(ip, who=None):
        top = f"{title}  vs  {who or ip}"
        try:
            sock = connect(ip, FLAG_PORT)
        except OSError:
            return back(top, [f"Can't reach {ip}:{FLAG_PORT} - is their container running with -p 9000:9000?"])
        with sock:
            sock.settimeout(None)
            back(top, relay(sock, top))

    def pick():
        players, note = [], []
        if not board:
            note = ["No SCOREBOARD set, so there's no list of players."]
        else:
            try:
                players = [p for p in (line.split() for line in ask(board, "LIST")) if len(p) == 2 and p[0] != me]
            except OSError:
                note = [f"Can't reach the scoreboard at {board}."]
            if not players and not note:
                note = ["Nobody else is online yet - try again in a minute."]
        cells = [f"{f'[{i}]':>4} {who:<12}" for i, (who, _) in enumerate(players, 1)]
        body = note + [" ".join(cells[i:i + 3]) for i in range(0, len(cells), 3)]
        body += ["", "Type a number or an IP address, or just Enter to go back."]
        while choice := window(title, body, "Attack who? "):  # a number off the list asks again
            if not choice.isdigit():
                return attack(choice.split()[0])  # drops a port typed after it
            if 1 <= int(choice) <= len(players):
                who, addr = players[int(choice) - 1]
                return attack(addr, who)

    def change_code():
        if not (code := read_secret()):
            return back(title, ["No flag server runs here, so there's no code to change.",
                                "Open play inside your flag container:  docker exec -it easyctf play"])
        new = window(title, [f"Your code is {code}.", "", "Type a new 4-digit code, or just Enter to keep it."], "New code: ")
        if not new:
            return
        if not valid_secret(new):
            return back(title, ["That's not 4 digits, so your code is unchanged."])
        with open(SECRET_FILE, "w") as f:  # the flag server picks it up on the next guess
            f.write(new)
        back(title, [f"Your code is now {new}.", "Everyone can attack you again, even whoever cracked you."])

    print("\033[?1049h", end="")  # the terminal's spare full screen, like vim: the old one comes back on exit
    try:
        if ip:
            attack(ip)
        while True:
            code = read_secret()
            menu = [f"Your code:   {code or 'no flag server runs here'}"]
            if code:
                menu += textwrap.wrap(", ".join(cracked_by(code)) or "nobody yet", WIDTH - 4,
                                      initial_indent="Cracked by:  ", subsequent_indent=" " * 13)
            menu += ["", "[1] Attack a player", "[2] Change my code", "", "[0] Exit"]
            match window(title, menu, "Choose a menu option using your keyboard [1,2,0] : ", one_key=True):
                case "1":
                    pick()
                case "2":
                    change_code()
                case "0":
                    return
    finally:
        print("\033[?1049l", end="", flush=True)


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
    assert "alex cracked jordan&#x27;s flag in 6 guesses (+50)" in b.html(100) and "<td>jordan</td>" in b.html(100)
    big = Scoreboard()  # 30 players on a 24-row console: the title must not scroll away
    for i in range(30):
        big.request(f"10.1.0.{i}", ["REGISTER", f"p{i}"], 0)
    screen = big.render(0, rows=24).splitlines()
    assert len(screen) <= 23 and "SCOREBOARD" in screen[0] and " ... and 13 more" in screen, screen
    print("selftest OK")


COMMANDS = {"server": server, "play": play, "scoreboard": scoreboard, "selftest": selftest}


def main():
    cmd, args = os.path.basename(sys.argv[0]).removesuffix(".py"), sys.argv[1:]
    if cmd not in COMMANDS:  # called as `easyctf [command]`
        cmd, args = (args[0], args[1:]) if args else ("server", [])
    if cmd not in COMMANDS:
        sys.exit(__doc__)
    try:
        sys.exit(COMMANDS[cmd](*args))
    except (KeyboardInterrupt, EOFError):  # Ctrl-C / Ctrl-D
        print()


if __name__ == "__main__":
    main()
