# EasyCTF — Design

## Intent

A tech club runs Linux VMs on Proxmox. Each member installs Docker on their VM, gets the
EasyCTF image, runs it as a container, and then plays a terminal game against the other
members over the LAN: guard your own 4-digit code, crack everyone else's.

**The game is the excuse; the Docker workflow is the lesson.** Every design choice should push
students through real Docker commands: `apt install`, `build`/`pull`, `tag`, `run -d -p -e --name`,
`ps`, `logs`, `exec -it`, `rm -f`, `attach`. The audience is beginners: low patience for setup,
no security background, unlikely to script anything.

## Goals

- A student with a fresh Ubuntu/Debian VM goes from nothing to playing by copy-pasting
  commands from the README.
- Two ways to get the image, both taught: build from the repo, or pull a prebuilt image.
- Play happens entirely in the terminal — no browser.
- The host (club leader) runs a live scoreboard container that can go on a projector.
- The game loop itself forces repeat Docker use (getting cracked → recreate your container
  with a new secret).

## Non-goals

- Real anti-cheat. The protocol is plain text and unauthenticated; anyone with `nc` could
  forge things. Accepted — the audience won't.
- Persisting scores across a scoreboard restart (in memory only).
- Custom ports, multiple players per VM, ARM images, a web UI, a game timer.
- A player flag on the scoreboard's own VM. *(Found while planning:)* a container reaching a
  published port on its own host arrives from a Docker-internal address, so the scoreboard
  would list that player at an IP nobody else can reach. The host referees; the README says
  "play from a second VM if you want to join in."

## Anti-goals (would make this a failure even if it works)

- Students needing to install anything besides Docker (and git for the build path).
- Students editing config files.
- Setup eating most of the club session.
- Any step that needs security knowledge.

## Constraints and assumptions

- VMs run **Ubuntu 26.04**, x86_64. README install uses Ubuntu's `docker.io` apt package.
- The GitHub repo is public, so Path A (`git clone`) works without logging in.
- VMs share one bridged LAN (e.g. Proxmox `vmbr0`) and have internet access for `apt` and
  `docker pull`.
- Repo: `github.com/ikea48/EasyCTF`. Image: `ghcr.io/ikea48/easyctf:latest`.
- Ports are fixed: **9000** = each player's flag server, **9100** = scoreboard.
- Python 3 standard library only — no pip installs.

## Approaches considered

**Game mechanic** — picked *guard your flag*: each player picks a secret, others guess it with
hints. Rejected: hidden-flag puzzles (more classic CTF, but teaches less Docker); attack/defend
with vulnerable services (most to build, needs security background).

**How players interact** — picked *a `play` command inside the image*, run with
`docker exec -it easyctf play`. Teaches `exec -it`, needs nothing extra on the VM, and since the
server speaks plain text, `nc <ip> 9000` also works for the curious. Rejected: netcat only
(may need installing, clunky, less Docker); `docker run -it --rm` client (same thing, longer).

**Scoring** — picked *a live scoreboard container the host runs*. Rejected: each container
just printing who cracked it (no shared view, no projector moment).

**Build stack** — picked *Python stdlib, one script, one image*. Rejected: Go (tiny image and
multi-stage build lesson, but harder for students to read); shell + netcat (fragile, messy
concurrency).

**Image distribution** — both: `git clone` + `docker build`, and `docker pull` from GHCR
(published by a GitHub Actions workflow).

## The design

### Repo contents

```
easyctf.py                      # everything: flag server, play client, scoreboard
Dockerfile
README.md                       # host guide, player guide, command cheat sheet
.github/workflows/publish.yml   # build + push to GHCR on push to main
```

### Image

- Base: a slim official Python 3 image (alpine or slim — builder's call; must include
  `readline` so `play` has line editing).
- `easyctf.py` installed as `/usr/local/bin/easyctf`, with symlinks `play` and `scoreboard`;
  the script dispatches on `argv[0]` (or a subcommand).
- Default `CMD` runs the flag server. `PYTHONUNBUFFERED=1` so `docker logs` is live.
  `EXPOSE 9000 9100`.

### Player's flag server (`docker run ... easyctf`)

Environment:

| Var | Rule | If invalid |
|---|---|---|
| `NAME` | 1–12 chars, `[a-z0-9_-]` (lowercase it) | print a clear error, exit 1 |
| `SECRET` | exactly 4 digits, `0000`–`9999`, repeats allowed | print a clear error, exit 1 |
| `SCOREBOARD` | host VM's IP | if unset: warn, run anyway (no scoring, `play` can't list) |

Exiting with a clear message on bad input is deliberate: the container disappears from
`docker ps`, and students learn `docker ps -a` and `docker logs easyctf` to find out why.

Listens on TCP 9000. Line-based UTF-8 text, `\n`-terminated. One thread per connection.

Session:

```
EasyCTF — you're attacking jordan's flag. Crack the 4-digit code!
name> alex
guess> 1234
  2 right digit(s), 1 in the right spot
guess> ...
  FLAG CAPTURED! EASYCTF{jordan-4213}  (6 guesses, +50 points)
<server closes>
```

Rules:

- **Hint** (Mastermind style): "right digits" = digits in common between guess and secret,
  counted with multiplicity, *including* those in the right spot; "in the right spot" = exact
  position matches. Secret `4213`, guess `1234` → 4 right digits, 1 in the right spot.
- Input that isn't exactly 4 digits → "Enter exactly 4 digits." Doesn't count as a guess.
- Attacker name equal to the defender's own `NAME` → refuse ("You can't attack yourself").
- **Guess count** is tracked per attacker *name* for the life of the container and survives
  reconnects; it's what scoring uses.
- **Spam guard**: 10 wrong guesses in one connection → "Too many guesses — cooling down for
  30s", disconnect, and that attacker's *source IP* is refused for 30 s ("Cooling down, try
  again in N s"). Docker NAT means the source IP seen is the attacker's VM IP.
- An attacker who already captured this flag reconnects → "You already captured this flag."
  and close.
- On a crack: send the flag `EASYCTF{<defender>-<secret>}`, log `alex cracked your flag in 6
  guesses!` to stdout (visible in `docker logs`), and report the capture to the scoreboard.
- All state is in memory, so `docker rm -f` + `docker run` with a new `SECRET` is a clean new
  round. That's the intended "you got cracked, change your code" loop.

Scoreboard registration: on start and every 15 s, send `REGISTER <name>`. `OK` → carry on.
`ERR <reason>` (e.g. name taken) → print it and exit 1. Scoreboard unreachable → log a warning,
keep retrying, keep serving the game.

### Play client (`docker exec -it easyctf play [ip]`)

- With an IP: connect to `<ip>:9000`.
- Without: ask the scoreboard (`LIST`) for online players, show a numbered list (excluding
  yourself), let the player pick one.
- Sends the container's own `NAME` as the first line automatically, so the player goes straight
  to guessing. Then relays lines between the terminal and the server until the server closes.
- Connection refused / timeout → friendly message ("jordan's flag isn't reachable — are they
  running with `-p 9000:9000`?").

### Scoreboard (`docker run -dit -p 9100:9100 --name scoreboard easyctf scoreboard`)

Listens on TCP 9100, one line per request, one reply, then close:

| Request | Behavior |
|---|---|
| `REGISTER <name>` | Record name → source IP, last-seen = now. If the name is held by a different IP seen in the last 45 s → `ERR name taken`. Else `OK`. |
| `CAPTURE <attacker> <defender> <guesses> <flag>` | Accept only if the source IP matches the defender's registered IP and the attacker is a registered name. Dedupe on (attacker, flag) — a new secret means a new flag, so it's worth points again; reusing a secret isn't. Award points, add a feed event. Reply `OK`/`ERR`. |
| `LIST` | One `<name> <ip>` line per player seen in the last 45 s, then `END`. |

**Points** = `max(10, 110 − 10 × guesses)` → 1 guess = 100, 6 guesses = 50, 10+ guesses = 10.
(The 5-guesses-+70 example shown earlier in the chat was wrong; this formula is the rule.)

**Display**: clear the screen and redraw every 2 s (ANSI), sorted by points:

```
 EASYCTF SCOREBOARD                       12 players online
 #  PLAYER        ONLINE  CAPTURES  CRACKED  POINTS
 1  alex            ●        4         1       310
 2  matt            ●        3         0       280
 3  jordan          ○        1         3        60

 LIVE
 alex cracked jordan's flag in 6 guesses (+50)
 matt cracked priya's flag in 4 guesses (+70)
```

Last 5 events in the feed. "Cracked" = how many times this player's flags have been captured.
Host watches with `docker attach scoreboard` (detach with Ctrl-P Ctrl-Q, *not* Ctrl-C, which
would stop it — the README must say this loudly).

### Publish workflow

`.github/workflows/publish.yml`: on push to `main`, log in to GHCR with `GITHUB_TOKEN`, build
the Dockerfile, push `ghcr.io/ikea48/easyctf:latest`. Single platform (`linux/amd64`).
**One-time manual step** for the repo owner: make the GHCR package public so students can
pull without logging in. The README's maintainer note must say this.

### README

Three sections, all copy-paste commands with a one-line "what this does" under each:

1. **Install Docker** (every VM, Ubuntu 26.04): `sudo apt update && sudo apt install -y docker.io git`,
   `sudo usermod -aG docker $USER`, log out and back in, `docker run hello-world`.
2. **Host guide**: find your IP (`hostname -I`), write it on the board, get the image, start
   the scoreboard, `docker attach`, detach safely.
3. **Player guide**:
   - Get the image — *Path A*: `git clone`, `cd`, `docker build -t easyctf .` ·
     *Path B*: `docker pull ghcr.io/ikea48/easyctf` then `docker tag ghcr.io/ikea48/easyctf easyctf`
     (so both paths end with an image called `easyctf` and every later command is the same).
   - Run your flag: `docker run -d -p 9000:9000 -e NAME=... -e SECRET=... -e SCOREBOARD=... --name easyctf easyctf`
   - Check it: `docker ps`, `docker logs easyctf`.
   - Attack: `docker exec -it easyctf play`.
   - Got cracked? `docker rm -f easyctf`, then `docker run` again with a new `SECRET`.
   - Troubleshooting: container not in `docker ps` → `docker ps -a` + `docker logs easyctf`.
4. **Cheat sheet**: table of every Docker command used and what it does.

### Checks

- An assert-based self-check in `easyctf.py` (e.g. `easyctf selftest`) covering the hint
  function (including repeated digits) and the points formula.
- Manual smoke before club night: scoreboard + two player containers, one crack end to end,
  scoreboard shows it, spam guard trips after 10 wrong guesses.

## Left to the builder

- Alpine vs slim base image (needs `readline`).
- Exact wording of messages, colors in the scoreboard (keep it readable on a projector).
- How `play` suppresses the echoed `name>` prompt.
- How to run the two-player smoke test on one machine (different host ports or container IPs).
