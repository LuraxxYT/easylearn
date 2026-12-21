"""EasyLearn node telemetry agent. No fake VM starts: a real hypervisor driver is required."""
import os, time, platform, subprocess
from pathlib import Path
import psutil, httpx

MASTER=os.environ["EL_MASTER_URL"].rstrip("/")
NODE_ID=os.environ["EL_NODE_ID"]
NODE_TOKEN=os.environ["EL_NODE_TOKEN"]
NODE_VERSION=os.getenv("EL_VERSION","dev")
DRIVER=os.getenv("EL_VM_DRIVER","none")
INTERVAL=int(os.getenv("EL_HEARTBEAT_SECONDS","15"))

def gpu_name():
    try:
        if platform.system()=="Windows":
            out=subprocess.check_output(["powershell","-NoProfile","-Command","(Get-CimInstance Win32_VideoController | Select-Object -ExpandProperty Name) -join '; '"],text=True,timeout=8)
            return out.strip()[:300]
        out=subprocess.check_output(["sh","-lc","lspci | grep -Ei 'vga|3d|display'"],text=True,timeout=8)
        return out.strip()[:300]
    except Exception: return "unknown"

def stop_guest(session_id):
    # Session IDs are generated server-side hex strings; validate before using them in a VM name.
    if not session_id or any(ch not in "0123456789abcdef" for ch in session_id):
        raise ValueError("Invalid session ID")
    name = "easylearn-" + session_id
    if DRIVER == "libvirt" and platform.system() == "Linux":
        subprocess.run(["virsh", "destroy", name], check=False, timeout=30, capture_output=True)
        subprocess.run(["virsh", "undefine", name], check=False, timeout=30, capture_output=True)
    elif DRIVER == "hyperv" and platform.system() == "Windows":
        command = f"$vm = Get-VM -Name '{name}' -ErrorAction SilentlyContinue; if ($vm) {{ Stop-VM -Name '{name}' -TurnOff -Force -ErrorAction Stop }}"
        subprocess.run(["powershell", "-NoProfile", "-NonInteractive", "-Command", command], check=True, timeout=45, capture_output=True)
    else:
        raise RuntimeError("No compatible stop adapter configured for this OS/driver")

def main():
    with httpx.Client(timeout=10) as client:
        while True:
            vm=psutil.virtual_memory()
            body={"total_mb":vm.total//1048576,"available_mb":vm.available//1048576,
                  "cpu":psutil.cpu_percent(interval=1),"gpu_name":gpu_name(),
                  "gpu":"dedicated-or-integrated","driver":DRIVER,"version":NODE_VERSION}
            try:
                r=client.post(f"{MASTER}/api/node/{NODE_ID}/heartbeat",json=body,headers={"X-Node-Token":NODE_TOKEN})
                r.raise_for_status()
                work=client.get(f"{MASTER}/api/node/{NODE_ID}/work",headers={"X-Node-Token":NODE_TOKEN}).json()
                jobs=work.get("jobs", [])
                for session_id in work.get("stop_jobs", []):
                    try:
                        stop_guest(session_id)
                        client.post(f"{MASTER}/api/node/{NODE_ID}/session/{session_id}/status?status=stopped",headers={"X-Node-Token":NODE_TOKEN}).raise_for_status()
                    except Exception as stop_exc:
                        print("EasyLearn VM stop error:", stop_exc)
                for job in jobs:
                    storage = job.get("storage_path", "")
                    if not storage:
                        raise RuntimeError("No VM storage path configured for this node.")
                    target = Path(storage)
                    if not target.is_absolute():
                        raise RuntimeError("VM storage path must be absolute: " + storage)
                    target.mkdir(parents=True, exist_ok=True)
                    print("VM storage ready:", target)
                if jobs and DRIVER=="none":
                    for job in jobs:
                        client.post(f"{MASTER}/api/node/{NODE_ID}/session/{job['id']}/status?status=failed",headers={"X-Node-Token":NODE_TOKEN})
                    print("Jobs rejected: EL_VM_DRIVER=none; configure a tested hypervisor adapter.")
            except Exception as exc: print("EasyLearn heartbeat error:",exc)
            time.sleep(INTERVAL)

if __name__=="__main__": main()
