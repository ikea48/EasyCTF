# EasyCTF

A capture-the-flag game you play over the club network from your terminal.

Everyone runs the game in a **Docker container** on their own VM and picks a secret 4-digit code. That code is your flag. You defend it while you try to crack everyone else's. The host runs a live scoreboard.

The real point is learning Docker: installing it, getting an image, running containers, checking on them, and working inside them. Each step below explains what its commands do and why.

---

## How to play

- Every player guards a **4-digit code** (like `4213`).
- You attack someone by guessing their code. After each guess you get a hint:

  ```
  guess> 1234
    4 right digit(s), 1 in the right spot
  ```

  "Right digits" counts the digits that appear in their code at all. "In the right spot" counts the ones that are also in the correct position. Here all four digits are right, but only one is where it belongs.
- Crack it and you get their flag: `EASYCTF{jordan-4213}`.
- **Points:** fewer guesses means more points. 1 guess = 100, 6 guesses = 50, 10 or more = 10.
- **No spamming:** after 10 wrong guesses in a row you get kicked and have to wait 30 seconds before you can try that player again. Your guess count keeps going, so spamming only costs you points.
- **Got cracked?** Change your code from the game menu (see [Got cracked?](#got-cracked-change-your-code)). Everyone can then earn points from you again, including the person who just cracked you.

---

## Setup: run the script (every VM, Ubuntu 26.04)

Use `setup.sh` to get your VM ready. It installs Docker and builds the `easyctf` image, which is Step 1 and Way A of Step 2 below:

```bash
curl -fsSL https://raw.githubusercontent.com/ikea48/EasyCTF/main/setup.sh | bash
newgrp docker
```
It asks for your password for `sudo`. `newgrp docker` lets you use `docker` without `sudo` (or log out and back in instead). Then carry on from **Step 3** (host) or **Step 4** (players).

> **Steps 1 and 2 are for learning.** They walk through each command the script runs and what it does. Read them to see what happened on your VM. You don't need to type them as well.

---

## Step 1: Install Docker (every VM, Ubuntu 26.04)

```bash
sudo apt update
sudo apt install -y docker.io docker-buildx git util-linux-extra
```
Installs Docker, its image builder, git, and `util-linux-extra` (provides `newgrp`, used below).

```bash
sudo usermod -aG docker $USER
newgrp docker
```
Lets you run `docker` without typing `sudo` every time. If `docker` still says "permission denied" later, log out and back in.

```bash
docker run hello-world
```
Checks that Docker works. You should see "Hello from Docker!".

---

## Step 2: Get the EasyCTF image (pick ONE way)

An **image** is a packaged app: the code plus everything it needs to run. You can build it yourself or download one that's already built. Either way, you end up with an image called `easyctf`.

### Way A: Build it yourself

```bash
git clone https://github.com/ikea48/EasyCTF.git
cd EasyCTF
docker build -t easyctf .
```
`git clone` downloads this repo. `docker build` follows the instructions in the `Dockerfile` (open it and have a look) to make an image, and `-t easyctf` names it.

### Way B: Download it ready-made

```bash
docker pull ghcr.io/ikea48/easyctf
docker tag ghcr.io/ikea48/easyctf easyctf
```
`docker pull` downloads the image from GitHub. `docker tag` gives it the short name `easyctf` so the rest of the commands are the same for everyone.

Check it's there:

```bash
docker images
```

---

## Step 3 (host only): Start the scoreboard

The host runs the scoreboard on their own VM. **Don't also play from the scoreboard VM.** The scoreboard can't see that VM's real address, so other players couldn't reach your flag. To join in, play from a second VM.

Find your VM's IP address and write it on the board. Every player needs it:

```bash
hostname -I
```
The first address (something like `192.168.1.10`) is the one you want.

Start the scoreboard:

```bash
docker run -dit --name scoreboard -p 9100:9100 -p 127.0.0.1:8080:8080 easyctf scoreboard
```
`-p 9100:9100` lets players' flags report in. `-p 127.0.0.1:8080:8080` publishes the web page on this VM only, so players can't open it.

Open **http://localhost:8080** in a browser on the scoreboard VM and put it on the projector. It updates by itself every 2 seconds.

> No browser on that VM? From your own computer run `ssh -L 8080:localhost:8080 <user>@<scoreboard-ip>`, then open http://localhost:8080 there.

You can also watch it in the terminal:

```bash
docker attach scoreboard
```

> **To stop watching, press `Ctrl-P` then `Ctrl-Q`.**
> **Do NOT press `Ctrl-C`.** That stops the scoreboard and wipes the scores.
> If it happens: `docker start scoreboard`, then `docker attach scoreboard`. Players reconnect by themselves within 15 seconds, but their points start again from 0.

---

## Step 4 (players): Run your flag

```bash
docker run -it --name easyctf -p 9000:9000 easyctf
```

It asks you three questions:

```
  EasyCTF - set up your flag

  Your player name: alex
  Your secret 4-digit code: 4213
  Scoreboard IP (it's on the board): 192.168.1.10
```

- **Name:** 1–12 characters, made of `a-z`, `0-9`, `_` or `-`
- **Code:** exactly 4 digits. Keep it quiet!
- **Scoreboard IP:** the host's IP address from the board

If an answer isn't allowed, it tells you why and asks again.

When it says `All set`, **press `Ctrl-P` then `Ctrl-Q`**. Your flag keeps running in the background and you get your terminal back. **Don't press `Ctrl-C`.** That stops your flag.

| Part | What it does |
|---|---|
| `docker run` | Creates and starts a container from an image |
| `-it` | Interactive, with a terminal, so you can answer the questions |
| `--name easyctf` | Names the container so you can refer to it later |
| `-p 9000:9000` | Opens port 9000 on your VM and connects it to the container. Without this nobody can reach your flag. |
| `easyctf` | The image to run |

> **Skip the questions:** pass the answers as environment variables with `-e`, and use `-d` (detached) to start it straight in the background:
> `docker run -d --name easyctf -p 9000:9000 -e NAME=alex -e SECRET=4213 -e SCOREBOARD=192.168.1.10 easyctf`

Check it's running:

```bash
docker ps
docker logs easyctf
```
`docker ps` lists running containers. `docker logs` shows what your container has printed. You should see `Registered with the scoreboard`. Later on, this is also where you'll see who cracked you.

---

## Step 5: Attack!

```bash
docker exec -it easyctf play
```
`docker exec` runs a command *inside* a container that's already running. `-it` makes it interactive so you can type. `play` opens the game window, which fills your terminal:

```
  [1] Attack a player
  [2] Change my code

  [0] Exit
```

Press a number key to choose. **Attack a player** shows everyone who's online: type their number (or an IP address) and press Enter, then start guessing.

You can also go straight to attacking someone by their IP:

```bash
docker exec -it easyctf play 192.168.1.23
```

To give up on a game, press `Ctrl-C`. That takes you back to the menu. Press `0` to close the window.

Want to see what's really going on? The game is plain text, so you can connect with netcat too: `nc 192.168.1.23 9000`.

---

## Got cracked? Change your code

The game menu shows who has cracked your current code (so does `docker logs easyctf`). To pick a new code, open the game window, press `2` (**Change my code**), and type a new 4-digit code. Your container keeps running; the new code takes effect straight away.

Reusing an old code doesn't help you: anyone who cracked it before won't score again, but they already know it!

A restarted container forgets a code you changed from the menu, so change it again after a restart.

---

## Troubleshooting

| Problem | Fix |
|---|---|
| `apt update` says `'file:/cdrom ...' no longer has a Release file` | The VM still lists its install disc as a package source. `setup.sh` switches this off for you. By hand: `sudo sed -i '/cdrom/s/^deb/# deb/' /etc/apt/sources.list`, or add `Enabled: no` under the `URIs: file:/cdrom` block in the file under `/etc/apt/sources.list.d/` that `grep -l cdrom /etc/apt/sources.list.d/*` names. |
| `permission denied ... docker.sock` | Run `newgrp docker`, or log out and back in (Step 1). |
| Your container isn't in `docker ps` | It stopped. Run `docker ps -a` to see stopped ones too, then `docker logs easyctf` to see why (you pressed `Ctrl-C`, or your name is already taken). Then `docker rm easyctf` and run again. |
| It didn't ask any questions | You left out `-it`. Run `docker rm -f easyctf` and try again with `docker run -it ...`. |
| `The container name "/easyctf" is already in use` | You already have one. Run `docker rm -f easyctf` first. |
| `port is already allocated` | Something on your VM is already using port 9000, probably an old flag container. Check `docker ps`. |
| Logs say `Can't reach the scoreboard` | Wrong scoreboard IP, or the host hasn't started it yet. Your container keeps retrying, so no need to restart if the host just wasn't ready. |
| `play` says `Can't reach ... :9000` | That player forgot `-p 9000:9000`, or their container is stopped. |
| `play` says `Nobody else is online yet` | Wait a moment. Players show up within 15 seconds of starting their container. |

---

## Docker cheat sheet

| Command | What it does |
|---|---|
| `docker pull <image>` | Download an image |
| `docker build -t <name> .` | Build an image from the `Dockerfile` in this folder |
| `docker tag <image> <name>` | Give an image another name |
| `docker images` | List the images you have |
| `docker run -d --name <name> -p <port>:<port> -e KEY=value <image>` | Start a new container in the background |
| `docker ps` | List running containers |
| `docker ps -a` | List all containers, including stopped ones |
| `docker logs <container>` | See what a container printed |
| `docker exec -it <container> <command>` | Run a command inside a running container |
| `docker run -it ...` | Start a new container you can type into (`Ctrl-P`, `Ctrl-Q` to leave it running) |
| `docker attach <container>` | Connect your screen to a container (`Ctrl-P`, `Ctrl-Q` to leave) |
| `docker stop <container>` / `docker start <container>` | Stop / start a container |
| `docker rm -f <container>` | Stop and delete a container |

---

## For the maintainer

- Pushing to `main` runs the tests and publishes `ghcr.io/ikea48/easyctf:latest` (see `.github/workflows/publish.yml`). Pull requests run the same tests and build the image without publishing.
- **Before the first club night, do a real run on the VMs.** The automated tests run on one machine without Docker, so these steps are the only check of the real network:
  1. Start the scoreboard on VM 1.
  2. Start flags on VMs 2 and 3.
  3. Check both appear on the board with their real `192.168…` addresses, not `172.17…`. Start one with the questions (`-it`) and one with `-e`.
  4. Crack VM 3's flag from VM 2 with `play`, and check the web page at http://localhost:8080 gives the points. Check that http://<scoreboard-ip>:8080 does **not** open from a player VM.
  5. Type 10 wrong guesses and check you get the cooldown.
  6. On VM 3, open `play`, press `2` and change the code (this checks the menu keys on a real terminal). Crack the new code from VM 2 and check the board gives points again.
- The published image copies this repo's visibility, so while the repo is public, students can `docker pull` it without logging in. If `docker pull` ever says "denied", open your GitHub profile, go to **Packages** → **easyctf** → **Package settings** → **Change visibility**, and choose **Public**.
- Tests: `python3 easyctf.py selftest` checks the game rules. `python3 smoke_test.py` plays a real game over the network on one machine (needs ports 8080, 9000 and 9100 free).
- All the game code is in `easyctf.py`.
