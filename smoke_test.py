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
                       env=dict(ENV, SCOREBOARD="127.0.0.1", **env), capture_output=True, text=True, encoding="utf-8", timeout=10)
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

board = start("scoreboard")
server = start("server", NAME="Jordan", SECRET="4213", SCOREBOARD="127.0.0.1")
try:
    wait_for(lambda: "jordan 127.0.0.1" in easyctf.ask("127.0.0.1", "LIST"))
    assert easyctf.ask("127.0.0.1", "REGISTER alex") == ["OK"]

    out = session("alex", "12", "1234", "4213")
    assert "Enter exactly 4 digits." in out, out
    assert "4 right digit(s), 1 in the right spot" in out, out
    assert "FLAG CAPTURED! EASYCTF{jordan-4213}  (2 guesses, +90 points)" in out, out
    wait_for(lambda: easyctf.ask("127.0.0.1", "CAPTURE alex jordan 2 EASYCTF{jordan-4213}") == ["ERR already counted"])

    assert "You already captured this flag." in session("alex")
    assert "You can't attack yourself" in session("jordan")
    assert "Names are" in session("Bad Name!")

    out = play("1\n1234\n4213\n", NAME="priya")  # list shows jordan, alex; pick jordan
    assert "1) jordan" in out and "2) alex" in out, out
    assert "FLAG CAPTURED! EASYCTF{jordan-4213}" in out and "name>" not in out, out

    out = session("sam", *["0000"] * 10)
    assert out.count("right digit(s)") == 10 and "cooling down for 30s" in out, out
    assert "Cooling down, try again in" in session("sam")
finally:
    board.terminate()
    server.terminate()

log = server.communicate()[0]
board.communicate()
assert "alex cracked your flag in 2 guesses!" in log, log

# A defender replacing their container mid-game resets the connection: play should say so, not crash.
fake = socket.create_server(("", easyctf.FLAG_PORT))


def reset_after_first_guess():
    conn, _ = fake.accept()
    conn.recv(100)  # name
    conn.sendall(b"guess> ")
    conn.recv(100)  # first guess
    conn.setsockopt(socket.SOL_SOCKET, socket.SO_LINGER, struct.pack("ii", 1, 0))
    conn.close()  # sends a reset, like a killed container


threading.Thread(target=reset_after_first_guess, daemon=True).start()
out = play("1234\n5678\n", "127.0.0.1", NAME="priya")
assert "Lost the connection" in out and "Traceback" not in out, out
fake.close()
print("smoke OK")
