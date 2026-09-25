#!/usr/bin/env bash
#
# Installs Docker Engine + Compose plugin on Ubuntu (WSL2) using Docker's
# official apt repository. Idempotent enough to re-run safely.
#
set -euo pipefail

echo "==> [1/6] apt update + prerequisites"
sudo apt-get update
sudo apt-get install -y ca-certificates curl gnupg

echo "==> [2/6] Docker official GPG key"
sudo install -m 0755 -d /etc/apt/keyrings
sudo curl -fsSL https://download.docker.com/linux/ubuntu/gpg -o /etc/apt/keyrings/docker.asc
sudo chmod a+r /etc/apt/keyrings/docker.asc

echo "==> [3/6] Docker apt repository"
ARCH="$(dpkg --print-architecture)"
CODENAME="$(. /etc/os-release && echo "$VERSION_CODENAME")"
echo "deb [arch=${ARCH} signed-by=/etc/apt/keyrings/docker.asc] https://download.docker.com/linux/ubuntu ${CODENAME} stable" \
  | sudo tee /etc/apt/sources.list.d/docker.list > /dev/null

echo "==> [4/6] Install Docker Engine + Compose plugin"
sudo apt-get update
sudo apt-get install -y docker-ce docker-ce-cli containerd.io docker-buildx-plugin docker-compose-plugin

echo "==> [5/6] Enable + start Docker (systemd)"
sudo systemctl enable --now docker

echo "==> [6/6] Add user '${USER}' to docker group"
sudo usermod -aG docker "$USER"

echo
echo "==> Installed versions:"
sudo docker version
sudo docker compose version

echo
echo "DONE. Open a NEW Ubuntu shell (or run 'newgrp docker') to use docker without sudo."
