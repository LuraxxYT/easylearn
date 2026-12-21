"""EasyLearn node telemetry and VM lifecycle agent."""
import os, time, platform, subprocess
from pathlib import Path
import psutil, httpx

from urllib.parse import urlsplit

_master_raw = os.environ["EL_MASTER_URL"].strip().rstrip("/")
if not _master_raw.startswith(("http://", "https://")):
    _master_raw = "http://" + _master_raw
_master_parts = urlsplit(_master_raw)
if not _master_parts.hostname:
    raise RuntimeError("EL_MASTER_URL ist ungültig. Beispiel: http://192.168.178.35:8000")
if _master_parts.port is None:
    _master_raw = f"{_master_parts.scheme}://{_master_parts.netloc}:8000{_master_parts.path}"
MASTER = _master_raw.rstrip("/")
NODE_ID=os.environ["EL_NODE_ID"]
NODE_TOKEN=os.environ["EL_NODE_TOKEN"]
NODE_VERSION=os.getenv("EL_VERSION","dev")
DRIVER=os.getenv("EL_VM_DRIVER","none").lower()
INTERVAL=int(os.getenv("EL_HEARTBEAT_SECONDS","15"))

def gpu_name():
    try:
        if platform.system()=="Windows":
            out=subprocess.check_output(["powershell","-NoProfile","-Command","(Get-CimInstance Win32_VideoController | Select-Object -ExpandProperty Name) -join '; '"],text=True,timeout=8)
            return out.strip()[:300]
        out=subprocess.check_output(["sh","-lc","lspci | grep -Ei 'vga|3d|display'"],text=True,timeout=8)
        return out.strip()[:300]
    except Exception: return "unknown"

def _status(client, session_id, value):
    r=client.post(f"{MASTER}/api/node/{NODE_ID}/session/{session_id}/status",
                  params={"status":value},headers={"X-Node-Token":NODE_TOKEN})
    r.raise_for_status()

def stop_guest(vm_id, session_id=None):
    session_id = session_id or vm_id
    if DRIVER == "redroid" and platform.system() == "Linux":
        from redroid import stop
        stop(vm_id)
    elif DRIVER == "android-emulator" and platform.system() == "Windows":
        from android_emulator import stop
        stop(vm_id)
    elif DRIVER == "hyperv" and platform.system() == "Windows":
        from hyperv import stop
        stop(session_id)
    elif DRIVER == "libvirt" and platform.system() == "Linux":
        if not session_id or any(ch not in "0123456789abcdef" for ch in session_id):
            raise ValueError("Invalid session ID")
        name="easylearn-"+session_id
        subprocess.run(["virsh","destroy",name],check=False,timeout=30,capture_output=True)
        subprocess.run(["virsh","undefine",name],check=False,timeout=30,capture_output=True)
    else:
        raise RuntimeError("No compatible hypervisor adapter configured for this OS/driver")

def start_guest(job, progress=None):
    session_id=job["id"]
    storage=job.get("storage_path","")
    if not storage:
        raise RuntimeError("No VM storage path configured for this node")
    target=Path(storage)
    if not target.is_absolute():
        raise RuntimeError("VM storage path must be absolute: "+storage)
    target.mkdir(parents=True,exist_ok=True)
    if DRIVER == "redroid" and platform.system() == "Linux":
        from redroid import start
        return start(job.get("vm_id", session_id),storage,int(job["ram_mb"]),int(job["disk_gb"]))
    if DRIVER == "android-emulator" and platform.system() == "Windows":
        from android_emulator import start
        return start(job.get("vm_id", session_id),storage,int(job["ram_mb"]),int(job["disk_gb"]),progress=progress)
    if DRIVER == "hyperv" and platform.system() == "Windows":
        from hyperv import create_and_start
        return create_and_start(session_id,storage,int(job["ram_mb"]),int(job["disk_gb"]))
    if DRIVER == "libvirt" and platform.system() == "Linux":
        raise RuntimeError("The libvirt provisioning adapter is not implemented yet")
    raise RuntimeError("No compatible VM provisioning adapter configured")

def main():
    headers={"X-Node-Token":NODE_TOKEN}
    stream_url = ""
    if DRIVER == "android-emulator" and platform.system() == "Windows":
        from streaming import ensure_stream_service
        stream_url = ensure_stream_service()
        print("EasyLearn browser streaming ready:", stream_url)
    with httpx.Client(timeout=20) as client:
        while True:
            vm=psutil.virtual_memory()
            body={"total_mb":vm.total//1048576,"available_mb":vm.available//1048576,
                  "cpu":psutil.cpu_percent(interval=1),"gpu_name":gpu_name(),
                  "gpu":"dedicated-or-integrated","driver":DRIVER,"version":NODE_VERSION,
                  "stream_url":stream_url}
            try:
                r=client.post(f"{MASTER}/api/node/{NODE_ID}/heartbeat",json=body,headers=headers)
                r.raise_for_status()
                work=client.get(f"{MASTER}/api/node/{NODE_ID}/work",headers=headers).json()
                for stop_job in work.get("stop_jobs", []):
                    try:
                        stop_guest(stop_job.get("vm_id", ""), stop_job.get("session_id", ""))
                        _status(client,stop_job.get("session_id", ""), "stopped")
                    except Exception as exc:
                        print("EasyLearn VM stop error:",exc)
                for job in work.get("jobs", []):
                    def report_progress(percent, stage, error=""):
                        try:
                            client.post(
                                f"{MASTER}/api/node/{NODE_ID}/session/{job['id']}/progress",
                                json={"progress":int(percent),"stage":str(stage)[:160],"error":str(error)[:1000]},
                                headers=headers,
                            ).raise_for_status()
                        except Exception as report_error:
                            print("Could not report VM progress:",report_error)
                    try:
                        report_progress(6,"Worker bereitet die Android-VM vor")
                        name=start_guest(job,progress=report_progress)
                        print("EasyLearn VM started:",name)
                        _status(client,job["id"],"running")
                    except Exception as exc:
                        print("EasyLearn VM start error:",exc)
                        try:
                            report_progress(0,"VM-Erstellung fehlgeschlagen",str(exc))
                            _status(client,job["id"],"failed")
                        except Exception as status_exc: print("Could not report failed job:",status_exc)
            except Exception as exc:
                print("EasyLearn heartbeat error:",exc)
            time.sleep(INTERVAL)

if __name__=="__main__": main()
