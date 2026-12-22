"""Browser streaming adapter for the externally managed ws-scrcpy-web panel.

EasyLearn does not install, download, or launch a second streaming server.
The panel must already be running on the worker and share the host ADB server.
"""
from __future__ import annotations

import os
import socket
import time
from urllib.parse import urlsplit


class StreamServiceError(RuntimeError):
    pass


def _public_url() -> str:
    raw = os.getenv("EL_STREAM_PUBLIC_URL", "http://localhost:8001").strip().rstrip("/")
    try:
        parsed = urlsplit(raw)
        port = parsed.port or (443 if parsed.scheme == "https" else 80)
    except ValueError as exc:
        raise StreamServiceError("Ungültiger Port in EL_STREAM_PUBLIC_URL.") from exc
    if parsed.scheme not in {"http", "https"} or not parsed.hostname:
        raise StreamServiceError(
            "EL_STREAM_PUBLIC_URL muss auf das ws-scrcpy-web-Panel zeigen, "
            "zum Beispiel http://localhost:8001."
        )
    if parsed.username or parsed.password or parsed.query or parsed.fragment:
        raise StreamServiceError("EL_STREAM_PUBLIC_URL darf keine Zugangsdaten, Query oder Fragmente enthalten.")
    return raw


def _port_open(host: str, port: int) -> bool:
    # Probe loopback because this service is installed on the same Windows worker.
    probe_host = "127.0.0.1" if host.lower() in {"localhost", "127.0.0.1", "::1"} else host
    try:
        with socket.create_connection((probe_host, port), timeout=2):
            return True
    except OSError:
        return False


def ensure_stream_service() -> str:
    """Wait for the separately installed ws-scrcpy-web panel; never launch Scrmux."""
    if os.name != "nt":
        raise StreamServiceError("ws-scrcpy-web ist in diesem Worker-Setup für Windows vorgesehen.")
    public_url = _public_url()
    parsed = urlsplit(public_url)
    port = parsed.port or (443 if parsed.scheme == "https" else 80)
    deadline = time.time() + 45
    while time.time() < deadline:
        if _port_open(parsed.hostname or "localhost", port):
            print("ws-scrcpy-web panel detected:", public_url)
            return public_url
        time.sleep(1)
    raise StreamServiceError(
        f"ws-scrcpy-web wurde unter {public_url} nicht gefunden. "
        "Starte das Panel und prüfe EL_STREAM_PUBLIC_URL."
    )
