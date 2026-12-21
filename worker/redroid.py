"""Persistent Redroid Android instances for Linux EasyLearn workers."""
from __future__ import annotations
import os, re, shutil, subprocess, time
from pathlib import Path

IMAGE = os.getenv("EL_REDROID_IMAGE", "redroid/redroid:14.0.0_64only-latest")
BASE_PORT = int(os.getenv("EL_REDROID_ADB_BASE_PORT", "15555"))
WIDTH = int(os.getenv("EL_ANDROID_WIDTH", "1080"))
HEIGHT = int(os.getenv("EL_ANDROID_HEIGHT", "1920"))
DPI = int(os.getenv("EL_ANDROID_DPI", "420"))
GPU_MODE = os.getenv("EL_REDROID_GPU_MODE", "auto")
NAME_RE = re.compile(r"^[0-9a-f]{32}$")

class RedroidError(RuntimeError): pass

def _run(args, timeout=120, check=True):
    result = subprocess.run(args, text=True, capture_output=True, timeout=timeout)
    if check and result.returncode:
        raise RedroidError((result.stderr or result.stdout or "Command failed").strip())
    return result.stdout.strip()

def _name(vm_id):
    if not NAME_RE.fullmatch(vm_id): raise RedroidError("Invalid persistent VM identity")
    return "easylearn-" + vm_id

def _port(vm_id): return BASE_PORT + (int(vm_id[:8], 16) % 20000)

def _adb(port, *args, timeout=30):
    if not shutil.which("adb"): raise RedroidError("Android platform-tools (adb) are required")
    return _run(["adb", "-s", f"127.0.0.1:{port}", *args], timeout=timeout)

def _wait_boot(port, timeout=240):
    deadline = time.monotonic() + timeout
    _run(["adb", "connect", f"127.0.0.1:{port}"], timeout=15, check=False)
    while time.monotonic() < deadline:
        state = _run(["adb", "-s", f"127.0.0.1:{port}", "get-state"], timeout=8, check=False)
        if state == "device":
            boot = _run(["adb", "-s", f"127.0.0.1:{port}", "shell", "getprop", "sys.boot_completed"], timeout=8, check=False)
            if boot == "1": return
        time.sleep(3)
    raise RedroidError("Android did not finish booting before timeout")

def start(vm_id, storage_path, ram_mb, disk_gb):
    """Create or start a persistent Android container; returns its loopback ADB endpoint."""
    if not shutil.which("docker"): raise RedroidError("Docker Engine is required on Linux Redroid workers")
    if not shutil.which("adb"): raise RedroidError("Install Android platform-tools (adb) on this worker")
    if ram_mb < 2048 or disk_gb < 8: raise RedroidError("Gaming profile requires at least 2048 MB RAM and 8 GB disk")
    name = _name(vm_id)
    root = Path(storage_path).expanduser()
    if not root.is_absolute(): raise RedroidError("VM storage path must be absolute")
    data_dir = root / name / "data"
    data_dir.mkdir(parents=True, exist_ok=True)
    port = _port(vm_id)
    exists = _run(["docker", "container", "inspect", name], check=False)
    if exists:
        state = _run(["docker", "inspect", "-f", "{{.State.Running}}", name], check=False)
        if state != "true":
            _run(["docker", "update", "--memory", f"{ram_mb}m", "--memory-swap", f"{ram_mb}m", name])
            _run(["docker", "start", name])
    else:
        _run(["docker", "pull", IMAGE], timeout=1800)
        args = ["docker", "run", "-d", "--name", name, "--restart", "unless-stopped",
                "--privileged", "--memory", f"{ram_mb}m", "--memory-swap", f"{ram_mb}m",
                "-p", f"127.0.0.1:{port}:5555", "-v", f"{data_dir}:/data", IMAGE,
                f"androidboot.redroid_width={WIDTH}", f"androidboot.redroid_height={HEIGHT}",
                f"androidboot.redroid_dpi={DPI}", f"androidboot.redroid_gpu_mode={GPU_MODE}"]
        if Path("/dev/dri").exists() and GPU_MODE != "guest": args[args.index("--privileged"):args.index("--privileged")] = ["--device", "/dev/dri"]
        _run(args, timeout=180)
    _wait_boot(port)
    _adb(port, "shell", "settings", "put", "system", "screen_off_timeout", "2147483647")
    return f"127.0.0.1:{port}"

def stop(vm_id):
    """Stop the container but preserve its /data directory."""
    if not shutil.which("docker"): raise RedroidError("Docker Engine is not installed")
    _run(["docker", "stop", "--time", "15", _name(vm_id)], timeout=45)

def status(vm_id):
    return _run(["docker", "inspect", "-f", "{{.State.Status}}", _name(vm_id)], check=False) or "missing"
