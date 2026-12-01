#!/usr/bin/env bash
# Steps 1 and 2 (Way A) of the README in one go: install Docker, let you use it
# without sudo, check it works, and build the easyctf image.
#   bash setup.sh     (or: curl -fsSL https://raw.githubusercontent.com/ikea48/EasyCTF/main/setup.sh | bash)
set -euo pipefail

echo "== Step 1: Install Docker =="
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
