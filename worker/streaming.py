"""Secure browser streaming service for Windows Android Emulator workers.

Scrmux runs as a separate Windows process, uses the worker's ADB server,
and provides authenticated WebRTC screen/audio/input streaming.
"""
from __future__ import annotations

import hashlib
import os
import secrets
import socket
import subprocess
import time
import urllib.request
import psutil
from pathlib import Path
from urllib.parse import urlsplit

SCRMUX_VERSION = "v2.7.0"
SCRMUX_URL = f"https://github.com/scrmux/scrmux/releases/download/{SCRMUX_VERSION}/scrmux-windows-amd64.exe"
SCRMUX_SHA256 = "043ef8a9a026c5175d57f291a7d885977e41fed3aec1ca743992e1f1b1add602"
PORT = 8081


class StreamServiceError(RuntimeError):
    pass


def _root() -> Path:
    base = os.getenv("LOCALAPPDATA") or str(Path.home() / "AppData" / "Local")
    root = Path(base) / "EasyLearn" / "scrmux"
    root.mkdir(parents=True, exist_ok=True)
    return root


def _public_url() -> str:
    raw = os.getenv("EL_STREAM_PUBLIC_URL", "https://localhost:8081").strip().rstrip("/")
    parsed = urlsplit(raw)
    if parsed.scheme != "https" or not parsed.hostname or parsed.port not in (None, PORT):
        raise StreamServiceError("EL_STREAM_PUBLIC_URL muss eine HTTPS-URL auf Port 8081 sein.")
    host = parsed.hostname
    if any(ch not in "abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789.-:" for ch in host):
        raise StreamServiceError("Ungültiger Hostname in EL_STREAM_PUBLIC_URL.")
    return f"https://{host}:{PORT}"


def _download_binary(target: Path) -> None:
    if target.is_file() and hashlib.sha256(target.read_bytes()).hexdigest() == SCRMUX_SHA256:
        return
    request = urllib.request.Request(SCRMUX_URL, headers={"User-Agent": "EasyLearn-Worker/1.0"})
    temp = target.with_suffix(".download")
    digest = hashlib.sha256()
    total = 0
    try:
        with urllib.request.urlopen(request, timeout=180) as response, temp.open("wb") as output:
            from urllib.parse import urlparse
            final_url = urlparse(response.geturl())
            if final_url.scheme != "https" or not final_url.hostname:
                raise StreamServiceError("Scrmux download did not remain on HTTPS.")
            while True:
                chunk = response.read(1024 * 1024)
                if not chunk:
                    break
                total += len(chunk)
                if total > 100 * 1024 * 1024:
                    raise StreamServiceError("Scrmux download exceeds the 100 MiB safety limit.")
                digest.update(chunk)
                output.write(chunk)
        if digest.hexdigest() != SCRMUX_SHA256:
            raise StreamServiceError("Scrmux SHA-256 verification failed.")
        temp.replace(target)
    except Exception:
        temp.unlink(missing_ok=True)
        raise


def _write_config(data_dir: Path, domain: str) -> None:
    config = data_dir / "config.yml"
    if config.exists():
        text = config.read_text(encoding="utf-8")
        import re
        if re.search(r"(?m)^domain\s*:", text):
            text = re.sub(r"(?m)^domain\s*:.*$", f'domain: "{domain}"', text)
        else:
            text += f'\ndomain: "{domain}"\n'
        for key in ("jwt_secret", "mcp_secret"):
            line = re.search(rf"(?m)^{key}\s*:\s*(.*?)\s*$", text)
            value = line.group(1).strip().strip('"').strip("'") if line else ""
            if not line:
                text += f'\n{key}: "{secrets.token_urlsafe(48)}"\n'
            elif value in {"", "change_before_use"}:
                text = text[:line.start()] + f'{key}: "{secrets.token_urlsafe(48)}"' + text[line.end():]
        if re.search(r"(?m)^disable_mcp\s*:", text):
            text = re.sub(r"(?m)^disable_mcp\s*:.*$", "disable_mcp: true", text)
        else:
            text += "disable_mcp: true\n"
        config.write_text(text, encoding="utf-8")
        return
    jwt_secret = secrets.token_urlsafe(48)
    mcp_secret = secrets.token_urlsafe(48)
    config.write_text(
        "listen: 0.0.0.0:8081\n"
        "tls: true\n"
        f'domain: "{domain}"\n'
        f'jwt_secret: "{jwt_secret}"\n'
        f'mcp_secret: "{mcp_secret}"\n'
        "disable_mcp: true\n"
        "trusted_proxies: []\n"
        "trusted_ips: []\n"
        'pin: ""\n'
        "mtu: 1200\n"
        "udp_range_start: 51200\n"
        "udp_range_end: 51210\n"
        "ice_servers:\n"
        "  - stun:stun.l.google.com:19302\n",
        encoding="utf-8",
    )


def _port_open() -> bool:
    with socket.socket() as sock:
        sock.settimeout(1)
        return sock.connect_ex(("127.0.0.1", PORT)) == 0


def _scrmux_process_running() -> bool:
    for proc in psutil.process_iter(["name"]):
        try:
            if (proc.info.get("name") or "").lower() == "scrmux.exe":
                return True
        except (psutil.NoSuchProcess, psutil.AccessDenied):
            continue
    return False


def ensure_stream_service() -> str:
    if os.name != "nt":
        raise StreamServiceError("Scrmux streaming adapter is configured for Windows workers only.")
    public_url = _public_url()
    domain = urlsplit(public_url).hostname or "localhost"
    root = _root()
    binary = root / "scrmux.exe"
    data_dir = root / "data"
    data_dir.mkdir(parents=True, exist_ok=True)
    _download_binary(binary)
    _write_config(data_dir, domain)

    sdk = os.getenv("EL_ANDROID_SDK_ROOT") or os.getenv("ANDROID_SDK_ROOT") or os.getenv("ANDROID_HOME")
    if sdk:
        platform_tools = str(Path(sdk) / "platform-tools")
        os.environ["PATH"] = platform_tools + os.pathsep + os.environ.get("PATH", "")

    if _port_open() and not _scrmux_process_running():
        raise StreamServiceError("Port 8081 wird bereits von einem anderen Programm verwendet.")
    proc = None
    if not _port_open() and not _scrmux_process_running():
        log = root / "scrmux.log"
        with log.open("ab") as output:
            proc = subprocess.Popen(
                [str(binary), "-D", str(data_dir), "--listen", f"0.0.0.0:{PORT}", "--tls", "--domain", domain],
                cwd=str(root),
                stdout=output,
                stderr=subprocess.STDOUT,
                creationflags=getattr(subprocess, "DETACHED_PROCESS", 0) | getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0),
            )
    deadline = time.time() + 40
    while not _port_open() and time.time() < deadline:
        if proc is not None and proc.poll() is not None:
            tail = ""
            try:
                tail = log.read_text(encoding="utf-8", errors="replace")[-3000:]
            except Exception:
                pass
            raise StreamServiceError("Scrmux konnte nicht starten. " + tail)
        time.sleep(1)
    if not _port_open():
        raise StreamServiceError("Scrmux hat Port 8081 nicht geöffnet.")
    return public_url
