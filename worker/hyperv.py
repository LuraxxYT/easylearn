"""Windows Hyper-V provisioning adapter for EasyLearn.

Creates a Generation-1 VM from a locally supplied Android-compatible ISO.
The guest OS installation is intentionally not automated: ISO installers differ.
"""
from __future__ import annotations

import base64
import os
import re
import subprocess
from pathlib import Path

SESSION_RE = re.compile(r"^[0-9a-f]{32}$")


class HyperVError(RuntimeError):
    pass


def _ps(script: str, timeout: int = 180) -> str:
    encoded = base64.b64encode(script.encode("utf-16le")).decode("ascii")
    result = subprocess.run(
        ["powershell.exe", "-NoProfile", "-NonInteractive",
         "-ExecutionPolicy", "Bypass", "-EncodedCommand", encoded],
        text=True, capture_output=True, timeout=timeout,
    )
    if result.returncode:
        raise HyperVError((result.stderr or result.stdout or "PowerShell Hyper-V command failed").strip())
    return result.stdout.strip()


def _vm_name(session_id: str) -> str:
    if not SESSION_RE.fullmatch(session_id):
        raise HyperVError("Invalid EasyLearn session ID")
    return "easylearn-" + session_id


def create_and_start(session_id: str, storage_path: str, ram_mb: int, disk_gb: int) -> str:
    """Create and boot a Hyper-V VM; returns its VM name."""
    name = _vm_name(session_id)
    if os.name != "nt":
        raise HyperVError("Hyper-V adapter is Windows-only")
    if ram_mb < 512 or disk_gb < 8:
        raise HyperVError("Unsafe VM resource configuration")
    iso = Path(os.environ.get("EL_ANDROID_ISO", "")).expanduser()
    if not iso.is_absolute() or not iso.is_file() or iso.suffix.lower() != ".iso":
        raise HyperVError("Set EL_ANDROID_ISO to the full path of a locally available .iso file")
    root = Path(storage_path)
    if not root.is_absolute():
        raise HyperVError("VM storage path must be absolute")
    root.mkdir(parents=True, exist_ok=True)
    vm_dir = root / name
    vm_dir.mkdir(parents=True, exist_ok=True)
    vhd = vm_dir / (name + ".vhdx")
    switch = os.environ.get("EL_HYPERV_SWITCH", "").strip()
    q = lambda value: str(value).replace("'", "''")
    switch_line = f"Connect-VMNetworkAdapter -VMName '{q(name)}' -SwitchName '{q(switch)}'" if switch else ""
    script = f"""
$ErrorActionPreference = 'Stop'
Import-Module Hyper-V
if (Get-VM -Name '{q(name)}' -ErrorAction SilentlyContinue) {{ throw 'VM already exists: {q(name)}' }}
$iso = '{q(iso)}'
$vhd = '{q(vhd)}'
$vmPath = '{q(vm_dir)}'
New-VHD -Path $vhd -SizeBytes ({disk_gb}GB) -Dynamic | Out-Null
New-VM -Name '{q(name)}' -Generation 1 -MemoryStartupBytes ({ram_mb}MB) -VHDPath $vhd -Path $vmPath | Out-Null
Set-VMProcessor -VMName '{q(name)}' -Count 2
Set-VMMemory -VMName '{q(name)}' -DynamicMemoryEnabled $false
Set-VM -Name '{q(name)}' -AutomaticStopAction TurnOff -AutomaticCheckpointsEnabled $false
Add-VMDvdDrive -VMName '{q(name)}' -Path $iso | Out-Null
$dvd = Get-VMDvdDrive -VMName '{q(name)}'
$hdd = Get-VMHardDiskDrive -VMName '{q(name)}'
Set-VMBios -VMName '{q(name)}' -StartupOrder @($dvd, $hdd)
{switch_line}
Start-VM -Name '{q(name)}' | Out-Null
"""
    try:
        _ps(script, timeout=240)
    except Exception:
        cleanup = f"Import-Module Hyper-V; if (Get-VM -Name '{q(name)}' -ErrorAction SilentlyContinue) {{ Stop-VM -Name '{q(name)}' -TurnOff -Force -ErrorAction SilentlyContinue; Remove-VM -Name '{q(name)}' -Force }}; Remove-Item -LiteralPath '{q(vm_dir)}' -Recurse -Force -ErrorAction SilentlyContinue"
        try:
            _ps(cleanup, timeout=60)
        except Exception:
            pass
        raise
    return name


def stop(session_id: str) -> None:
    """Power off a guest after its idle timeout, preserving its virtual disk."""
    name = _vm_name(session_id)
    if os.name != "nt":
        raise HyperVError("Hyper-V adapter is Windows-only")
    _ps(f"""
$ErrorActionPreference = 'Stop'
Import-Module Hyper-V
$vm = Get-VM -Name '{name}' -ErrorAction SilentlyContinue
if ($vm -and $vm.State -ne 'Off') {{ Stop-VM -Name '{name}' -TurnOff -Force }}
""", timeout=90)


def status(session_id: str) -> str:
    name = _vm_name(session_id)
    output = _ps(f"Import-Module Hyper-V; $vm=Get-VM -Name '{name}' -ErrorAction Stop; $vm.State.ToString()")
    return output.splitlines()[-1].strip()
