"""EasyLearn node telemetry agent. No fake VM starts: a real hypervisor driver is required."""
import os, time, platform, subprocess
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
                jobs=client.get(f"{MASTER}/api/node/{NODE_ID}/work",headers={"X-Node-Token":NODE_TOKEN}).json()["jobs"]
                if jobs and DRIVER=="none":
                    for job in jobs:
                        client.post(f"{MASTER}/api/node/{NODE_ID}/session/{job['id']}/status?status=failed",headers={"X-Node-Token":NODE_TOKEN})
                    print("Jobs rejected: EL_VM_DRIVER=none; configure a tested hypervisor adapter.")
            except Exception as exc: print("EasyLearn heartbeat error:",exc)
            time.sleep(INTERVAL)

if __name__=="__main__": main()
