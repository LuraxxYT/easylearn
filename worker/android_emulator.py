"""Windows-native Android Emulator adapter for EasyLearn.

Uses Google's Android Emulator with Windows Hypervisor Platform (WHPX).
Each EasyLearn account gets a persistent AVD/data partition.
"""
from __future__ import annotations

import hashlib
import os
import shutil
import socket
import subprocess
import time
from pathlib import Path

VM_RE = __import__("re").compile(r"^[0-9a-f]{32}$")
SYSTEM_IMAGE = "system-images;android-35;google_apis_playstore;x86_64"


class AndroidEmulatorError(RuntimeError):
    pass


def _sdk_root() -> Path:
    raw = os.getenv("EL_ANDROID_SDK_ROOT") or os.getenv("ANDROID_SDK_ROOT") or os.getenv("ANDROID_HOME")
    if not raw:
        raise AndroidEmulatorError("Set EL_ANDROID_SDK_ROOT to the Android SDK directory.")
    root = Path(raw).expanduser().resolve()
    if not root.is_dir():
        raise AndroidEmulatorError(f"Android SDK directory not found: {root}")
    return root


def _tool(name: str) -> Path:
    root = _sdk_root()
    suffix = ".bat" if os.name == "nt" and name in ("sdkmanager", "avdmanager") else (".exe" if os.name == "nt" else "")
    candidates = [
        root / "cmdline-tools" / "latest" / "bin" / (name + suffix),
        root / "tools" / "bin" / (name + suffix),
        root / "emulator" / ("emulator.exe" if name == "emulator" else name + suffix),
        root / "platform-tools" / (name + suffix),
    ]
    for item in candidates:
        if item.is_file():
            return item
    raise AndroidEmulatorError(f"Android SDK tool '{name}' not found. Install Android command-line tools, emulator and platform-tools.")


def _run(args: list[str], timeout: int = 900) -> str:
    if os.name == "nt" and str(args[0]).lower().endswith((".bat", ".cmd")):
        args = ["cmd.exe", "/d", "/c", *args]
    p = subprocess.run(args, text=True, capture_output=True, timeout=timeout)
    if p.returncode:
        raise AndroidEmulatorError((p.stderr or p.stdout or "Android SDK command failed").strip()[-4000:])
    return p.stdout.strip()


def _paths(vm_id: str, storage_path: str) -> tuple[str, Path, Path]:
    if not VM_RE.fullmatch(vm_id):
        raise AndroidEmulatorError("Invalid persistent VM ID.")
    root = Path(storage_path).expanduser()
    if not root.is_absolute():
        raise AndroidEmulatorError("VM storage path must be absolute.")
    root.mkdir(parents=True, exist_ok=True)
    avd_home = root / "avd"
    avd_home.mkdir(parents=True, exist_ok=True)
    name = "easylearn_" + vm_id
    return name, avd_home, avd_home / (name + ".avd")


def _port(vm_id: str) -> int:
    # Emulator console ports must be even. Check for collisions before launch.
    slot = int(hashlib.sha256(vm_id.encode()).hexdigest()[:8], 16) % 900
    return 5554 + slot * 2


def _free(port: int) -> bool:
    with socket.socket() as sock:
        try:
            sock.bind(("127.0.0.1", port))
            return True
        except OSError:
            return False


def _adb(serial: str, *args: str, timeout: int = 60) -> str:
    return _run([str(_tool("adb")), "-s", serial, *args], timeout=timeout)


def start(vm_id: str, storage_path: str, ram_mb: int, disk_gb: int) -> str:
    if os.name != "nt":
        raise AndroidEmulatorError("The Android Emulator adapter is Windows-only.")
    if ram_mb < 2048 or ram_mb > 65536 or disk_gb < 8 or disk_gb > 512:
        raise AndroidEmulatorError("Android VM resources must be 2048-65536 MB RAM and 8-512 GB disk.")
    name, avd_home, avd_dir = _paths(vm_id, storage_path)
    os.environ["ANDROID_AVD_HOME"] = str(avd_home)
    avdmanager, sdkmanager, emulator = _tool("avdmanager"), _tool("sdkmanager"), _tool("emulator")
    sdkmanager_cmd = str(sdkmanager)
    _run([sdkmanager_cmd, "--licenses"], timeout=300) if os.getenv("EL_ACCEPT_ANDROID_LICENSES") == "1" else None
    # Fail with a useful message rather than silently downloading packages on every boot.
    image_dir = _sdk_root() / "system-images" / "android-35" / "google_apis_playstore" / "x86_64"
    if not image_dir.is_dir() or not ( _sdk_root() / "emulator" / "emulator.exe").is_file():
        raise AndroidEmulatorError("Android SDK packages missing. Run the EasyLearn Windows Android setup to install emulator, platform-tools and Android 35 Play Store x86_64 image.")
    if not avd_dir.is_dir():
        _run([str(avdmanager), "create", "avd", "--name", name, "--package", SYSTEM_IMAGE, "--device", "pixel_6", "--force"], timeout=300)
    config = avd_dir / "config.ini"
    if not config.is_file():
        raise AndroidEmulatorError("AVD config.ini was not created.")
    lines = [line for line in config.read_text(encoding="utf-8").splitlines() if not line.startswith(("hw.ramSize=", "disk.dataPartition.size=", "hw.gpu.enabled=", "hw.gpu.mode="))]
    lines += [f"hw.ramSize={ram_mb}", f"disk.dataPartition.size={disk_gb}G", "hw.gpu.enabled=yes", "hw.gpu.mode=host"]
    config.write_text("\n".join(lines) + "\n", encoding="utf-8")
    pid_file = avd_dir / "easylearn.pid"
    if pid_file.exists():
        try:
            pid = int(pid_file.read_text().strip())
            if subprocess.run(["tasklist", "/FI", f"PID eq {pid}"], capture_output=True, text=True).stdout.find(str(pid)) >= 0:
                return name
        except Exception:
            pass
    port = _port(vm_id)
    if not _free(port) or not _free(port + 1):
        raise AndroidEmulatorError(f"Android Emulator port conflict for {name} (ports {port}/{port+1}).")
    log = avd_dir / "emulator.log"
    with log.open("ab") as output:
        proc = subprocess.Popen(
            [str(emulator), "-avd", name, "-port", str(port), "-memory", str(ram_mb),
             "-gpu", "host", "-no-window", "-no-boot-anim", "-no-snapshot-save",
             "-grpc", f"127.0.0.1:{port+1}", "-grpc-use-token"],
            cwd=str(_sdk_root() / "emulator"), stdout=output, stderr=subprocess.STDOUT,
            creationflags=getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0),
        )
    pid_file.write_text(str(proc.pid), encoding="ascii")
    serial = f"emulator-{port}"
    try:
        _run([str(_tool("adb")), "start-server"], timeout=30)
        _run([str(_tool("adb")), "-s", serial, "wait-for-device"], timeout=180)
        deadline = time.time() + 300
        while time.time() < deadline:
            try:
                if _adb(serial, "shell", "getprop", "sys.boot_completed", timeout=10).strip() == "1":
                    _adb(serial, "shell", "settings", "put", "system", "screen_off_timeout", "2147483647")
                    return name
            except Exception:
                pass
            if proc.poll() is not None:
                raise AndroidEmulatorError(f"Android Emulator exited during boot. See {log}.")
            time.sleep(3)
        raise AndroidEmulatorError(f"Android boot timed out. See {log}.")
    except Exception:
        try:
            subprocess.run(["taskkill", "/PID", str(proc.pid), "/T", "/F"], capture_output=True, timeout=20)
        except Exception:
            pass
        raise


def stop(vm_id: str) -> None:
    if os.name != "nt":
        raise AndroidEmulatorError("The Android Emulator adapter is Windows-only.")
    # Find this account's emulator by its AVD command line, then stop only that process tree.
    name = "easylearn_" + vm_id if VM_RE.fullmatch(vm_id) else ""
    if not name:
        raise AndroidEmulatorError("Invalid persistent VM ID.")
    try:
        out = subprocess.run(
            ["powershell.exe", "-NoProfile", "-NonInteractive", "-Command",
             f"$p=Get-CimInstance Win32_Process | Where-Object {{$_.Name -eq 'emulator.exe' -and $_.CommandLine -like '*-avd {name}*'}}; $p | ForEach-Object {{ Stop-Process -Id $_.ProcessId -Force }}"],
            capture_output=True, text=True, timeout=30,
        )
        if out.returncode:
            raise AndroidEmulatorError(out.stderr.strip() or "Could not stop Android Emulator.")
    finally:
        # Keep the AVD directory and userdata intact for the next login.
        pass
