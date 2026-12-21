#!/usr/bin/env bash
set -euo pipefail
if [[ "$(id -u)" -ne 0 ]]; then echo "Run with sudo: sudo bash worker/setup-redroid.sh" >&2; exit 1; fi
apt-get update
apt-get install -y ca-certificates curl gnupg adb android-sdk-platform-tools linux-modules-extra-"$(uname -r)"
install -m 0755 -d /etc/apt/keyrings
if ! command -v docker >/dev/null 2>&1; then
  curl -fsSL https://download.docker.com/linux/ubuntu/gpg -o /etc/apt/keyrings/docker.asc
  chmod a+r /etc/apt/keyrings/docker.asc
  . /etc/os-release
  echo "deb [arch=$(dpkg --print-architecture) signed-by=/etc/apt/keyrings/docker.asc] https://download.docker.com/linux/ubuntu \${VERSION_CODENAME} stable" > /etc/apt/sources.list.d/docker.list
  apt-get update
  apt-get install -y docker-ce docker-ce-cli containerd.io docker-buildx-plugin docker-compose-plugin
fi
modprobe binder_linux devices="binder,hwbinder,vndbinder"
cat >/etc/modules-load.d/easylearn-redroid.conf <<'EOF'
binder_linux
EOF
cat >/etc/modprobe.d/easylearn-redroid.conf <<'EOF'
options binder_linux devices=binder,hwbinder,vndbinder
EOF
systemctl enable --now docker
docker pull redroid/redroid:14.0.0_64only-latest
echo "Redroid prerequisites installed. Configure EL_VM_DRIVER=redroid."
echo "GPU acceleration requires compatible /dev/dri and host graphics drivers."
