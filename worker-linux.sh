#!/usr/bin/env bash
set -Eeuo pipefail

echo "=========================================="
echo "          EasyLearn Linux Worker"
echo "=========================================="

if ! command -v git >/dev/null 2>&1; then
  echo "Git is missing. Install it with your distribution package manager, then rerun."
  exit 1
fi

if ! command -v python3 >/dev/null 2>&1; then
  echo "Python 3 is missing. Install Python 3.11+ and python3-venv, then rerun."
  exit 1
fi

INSTALL_DIR="${HOME}/EasyLearn"
if [[ -d "${INSTALL_DIR}/.git" ]]; then
  git -C "${INSTALL_DIR}" pull --ff-only
else
  git clone https://github.com/LuraxxYT/easylearn.git "${INSTALL_DIR}"
fi
cd "${INSTALL_DIR}"

python3 -m venv .venv
.venv/bin/python -m pip install --upgrade pip
.venv/bin/python -m pip install -r requirements.txt

echo
echo "Checking KVM/libvirt prerequisites..."
if command -v virsh >/dev/null 2>&1; then
  virsh --version
else
  echo "libvirt/virsh not found. Install your distribution's KVM + libvirt packages."
fi
if [[ -e /dev/kvm ]]; then
  echo "/dev/kvm exists."
else
  echo "/dev/kvm is missing. Check CPU virtualization in BIOS and KVM host setup."
fi

read -r -p "Master URL (example http://100.93.177.6:8000): " EL_MASTER_URL
read -r -p "Node ID from Admin Panel: " EL_NODE_ID
read -r -s -p "One-time node token: " EL_NODE_TOKEN
echo
export EL_MASTER_URL EL_NODE_ID EL_NODE_TOKEN
export EL_VM_DRIVER=none

echo
echo "Driver remains 'none': EasyLearn's KVM VM provisioning adapter is not implemented yet."
echo "Starting worker telemetry agent. Press Ctrl+C to stop."
exec .venv/bin/python worker/agent.py
