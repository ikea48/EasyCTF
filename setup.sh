#!/usr/bin/env bash
# Steps 1 and 2 (Way A) of the README in one go: install Docker, let you use it
# without sudo, check it works, and build the easyctf image.
#   bash setup.sh     (or: curl -fsSL https://raw.githubusercontent.com/ikea48/EasyCTF/main/setup.sh | bash)
set -euo pipefail

echo "== Step 1: Install Docker =="
# VMs installed from an ISO still list the install disc as a package source.
# The disc is gone now, so `apt update` fails on it: switch it off.
for f in $(grep -lis cdrom /etc/apt/sources.list /etc/apt/sources.list.d/*); do
  echo "Turning off the install-disc source in $f"
  case "$f" in
    *.sources)  # stanzas separated by blank lines: add "Enabled: no" to the cdrom one
      tmp=$(mktemp)
      awk 'BEGIN { RS = ""; ORS = "\n\n" }
           { n = split($0, line, "\n"); off = 0
             for (i = 1; i <= n; i++) if (line[i] ~ /^URIs:.*cdrom/) off = 1
             if (off && $0 !~ /Enabled:/) $0 = $0 "\nEnabled: no" }
           1' "$f" > "$tmp"
      sudo cp "$tmp" "$f"
      rm "$tmp" ;;
    *)  # one source per line: comment out the cdrom lines
      sudo sed -i -E 's/^([[:space:]]*deb(-src)?[[:space:]].*cdrom.*)/# \1/' "$f" ;;
  esac
done
sudo apt update
sudo apt install -y docker.io docker-buildx git util-linux-extra
sudo usermod -aG docker "$USER"
# `newgrp docker` would open a new shell and pause this script, so the rest
# uses sudo. Your new docker group takes effect once you log out and back in.
sudo docker run --rm hello-world

echo "== Step 2: Build the EasyCTF image =="
if [ -d EasyCTF ]; then
  git -C EasyCTF pull
else
  git clone https://github.com/ikea48/EasyCTF.git
fi
sudo docker build -t easyctf EasyCTF
sudo docker images easyctf

echo
echo "Done! Run 'newgrp docker' (or log out and back in) so docker works without sudo."
