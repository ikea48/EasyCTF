"""End-to-end check on one machine, no Docker: python smoke_test.py (needs ports 9000/9100 free)."""
import os
import socket
import struct
import subprocess
import sys
import threading
import time

import easyctf

HERE = os.path.dirname(os.path.abspath(__file__))
ENV = dict(os.environ, PYTHONUNBUFFERED="1", PYTHONIOENCODING="utf-8")


def start(cmd, **env):
    return subprocess.Popen([sys.executable, os.path.join(HERE, "easyctf.py"), cmd], env=dict(ENV, **env),
                            stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, encoding="utf-8")


def session(*lines):
    """Talk to the flag server like `nc` would; return everything it said until it hung up."""
    with socket.create_connection(("127.0.0.1", easyctf.FLAG_PORT), timeout=5) as s:
        s.sendall("".join(line + "\n" for line in lines).encode())
        out = b""
        while chunk := s.recv(4096):
            out += chunk
    return out.decode()


def play(stdin, *args, **env):
    r = subprocess.run([sys.executable, os.path.join(HERE, "easyctf.py"), "play", *args], input=stdin,
                       env={**ENV, "SCOREBOARD": "127.0.0.1", **env}, capture_output=True, text=True, encoding="utf-8", timeout=10)
    return r.stdout + r.stderr


def wait_for(check):
    for _ in range(50):
        try:
            if check():
                return
        except OSError:
            pass
        time.sleep(0.1)
    raise AssertionError("timed out")


bad = subprocess.run([sys.executable, os.path.join(HERE, "easyctf.py")], env=dict(ENV, NAME="jordan", SECRET="12"),
                     capture_output=True, text=True)
assert bad.returncode == 1 and "SECRET" in bad.stdout + bad.stderr, bad

# A typo in SCOREBOARD gets the friendly warning in `docker logs`, not a traceback.
typo = start("server", NAME="jordan", SECRET="4213", SCOREBOARD="192.168..10")
time.sleep(1)
typo.terminate()
log = typo.communicate()[0]
assert "Can't reach the scoreboard" in log and "Traceback" not in log, log

board = start("scoreboard")
server = start("server", NAME="Jordan", SECRET="4213", SCOREBOARD="127.0.0.1")
try:
    wait_for(lambda: "jordan 127.0.0.1" in easyctf.ask("127.0.0.1", "LIST"))
    assert easyctf.ask("127.0.0.1", "REGISTER alex") == ["OK"]

    out = session("alex", "12", "1234", "4213")
    assert "Enter exactly 4 digits." in out, out
    assert "4 right digit(s), 1 in the right spot" in out, out
    assert "FLAG CAPTURED! EASYCTF{jordan-4213}  (2 guesses, +90 points)" in out, out
    # session() returns once the server hangs up, which is after it reported the capture.
    assert easyctf.ask("127.0.0.1", "CAPTURE alex jordan 2 EASYCTF{jordan-4213}") == ["ERR already counted"]

    assert "You already captured this flag." in session("alex")
    assert "You can't attack yourself" in session("jordan")
    assert "Names are" in session("Bad Name!")

    out = play("1\n1\n1234\n4213\n", NAME="priya")  # menu: attack; list shows jordan, alex; pick jordan
    assert "[1] jordan" in out and "[2] alex" in out, out
    assert "FLAG CAPTURED! EASYCTF{jordan-4213}" in out and "name>" not in out, out

    # Beginner typos: a port copied from the nc example, a mangled IP. No tracebacks.
    out = play("1234\n4213\n", "127.0.0.1", "9000", NAME="lee")
    assert "FLAG CAPTURED!" in out and "Traceback" not in out, out
    out = play("", "192.168..23", NAME="lee")
    assert "Can't reach 192.168..23" in out and "Traceback" not in out, out
    out = play("1\n", NAME="lee", SCOREBOARD="192.168..10")
    assert "Can't reach the scoreboard" in out and "Traceback" not in out, out

    # Got cracked? Change the code from play's menu, same container: everyone can score again.
    out = play("2\n8051\n\n", NAME="jordan")  # change the code, then any key back to the menu
    assert "Cracked by:  alex, lee, priya" in out, out  # the menu before the change
    assert "Your code is now 8051." in out and "Cracked by:  nobody yet" in out, out
    out = session("alex", "4213", "8051")
    assert "FLAG CAPTURED! EASYCTF{jordan-8051}  (2 guesses, +90 points)" in out, out
    assert easyctf.ask("127.0.0.1", "CAPTURE alex jordan 2 EASYCTF{jordan-8051}") == ["ERR already counted"]

    out = session("sam", *["0000"] * 10)
    assert out.count("right digit(s)") == 10 and "cooling down for 30s" in out, out
    assert "Cooling down, try again in" in session("sam")
finally:
    board.terminate()
    server.terminate()

log = server.communicate()[0]
board.communicate()
assert "alex cracked your flag in 2 guesses!" in log, log

# The defender's flag vanishes mid-game (they replaced their container): play should say so.
fake = socket.create_server(("", easyctf.FLAG_PORT))


def hang_up_after_first_guess(reset):
    conn, _ = fake.accept()
    conn.recv(100)  # name
    conn.sendall(b"guess> ")
    conn.recv(100)  # first guess
    if reset:
        conn.setsockopt(socket.SOL_SOCKET, socket.SO_LINGER, struct.pack("ii", 1, 0))
    conn.close()


for reset in (False, True):  # a normal close, then a connection reset
    threading.Thread(target=hang_up_after_first_guess, args=(reset,), daemon=True).start()
    out = play("1234\n5678\n", "127.0.0.1", NAME="priya")
    assert "Lost the connection" in out and "Traceback" not in out, (reset, out)
fake.close()
print("smoke OK")
