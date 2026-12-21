# EasyLearn

Initial control-plane implementation for a mixed Windows/Linux Android-cloud cluster.

## Implemented in this repository
- Windows-compatible FastAPI master and browser UI.
- The master follows the same capacity rule as every worker when it runs a local worker agent and registers as a node.
- Per-node VM capacity: floor((physical RAM - reserved RAM) / RAM per VM).
- Defaults: 4 GiB host reserve, 4 GiB RAM per VM, 32 GiB virtual disk per VM.
- Random 16-character uppercase alphanumeric access codes stored as keyed hashes.
- Admin login with database-backed expiring sessions, user creation and disable/enable, master/worker registration, per-node VM storage settings, telemetry and queue.
- The master appears in the same node table and uses the fixed Windows directory `E:\\EasyLearn\\VMs`. Worker storage directories can be configured individually in the admin panel and are passed to the worker before a VM job is handled.
- No Google login is used. Users connect with their EasyLearn access code.
- Ten-minute idle deadline: sessions without activity are marked `stopping`; compatible workers receive a stop request. Linux `libvirt` and Windows `hyperv` stop hooks are included.
- Windows/Linux worker telemetry agent reports RAM, CPU and detected display adapter.
- Optional Git updater script for both master and workers. It fast-forwards from the configured GitHub branch and installs Python requirements.

## Current limitations (important)
This is a **control-plane MVP**, not a complete Android cloud gaming platform. The repository does not yet boot Android guests or stream their screens. A real deployment still needs:
1. a tested VM driver for Linux KVM/QEMU and a separate Windows Hyper-V/WHPX driver;
2. a selected Android guest image, verified SHA-256 checksum, and automated 32-GiB disk provisioning;
3. a WebRTC media gateway and Android input bridge supporting multi-touch;
4. full VM lifecycle integration. The current worker includes stop hooks only; it does not yet provision or boot Android guests.

The worker agent deliberately does not pretend a VM is running if no real driver is configured. The ten-minute idle scheduler is implemented, but actual guest shutdown requires an already provisioned VM with the matching `easylearn-<session-id>` name and a correctly configured worker driver. No ISO is silently installed from an unverified moving URL. GPU detection is telemetry only; GPU passthrough/virtualization is hardware-, driver- and hypervisor-dependent. 

## Master setup (Windows PowerShell)
Clone this repository to `C:\EasyLearn`, then:
```powershell
cd C:\EasyLearn
Set-ExecutionPolicy -Scope Process Bypass
.\setup.ps1
```
Before running, set secure environment variables:
```powershell
$env:EL_ADMIN_PASSWORD = "SET-A-NEW-STRONG-PASSWORD"
$env:EL_APP_SECRET = "GENERATE-A-UNIQUE-32-CHARACTER-OR-LONGER-SECRET"
```
For first local test open http://127.0.0.1:8000. Use HTTPS before exposing the service outside a trusted private network.

## Worker setup
Install Python 3.11+ and clone the same repository on each node. Install requirements:
```powershell
py -3.11 -m pip install -r requirements.txt
$env:EL_MASTER_URL = "http://100.93.177.6:8000"
$env:EL_NODE_ID = "ID-FROM-ADMIN-PANEL"
$env:EL_NODE_TOKEN = "TOKEN-FROM-ADMIN-PANEL"
$env:EL_VM_DRIVER = "none"
py worker/agent.py
```
Linux workers use the same environment variables and command. Set the node's OS correctly when creating it in the admin panel.

## Configuration template

See `.env.example` for the supported environment variables. Copy values into the process/service environment and replace every example secret. Do not commit real passwords, node tokens, OAuth credentials, or app secrets.

## Automatic updates
Run `python scripts/updater.py` as a separate background service on **both** master and every worker. It checks GitHub every 300 seconds by default, fast-forwards the local checkout from `origin/main`, installs requirements, and optionally restarts the OS service named by `EL_SERVICE_NAME`. Set `EL_UPDATE_BRANCH` and `EL_UPDATE_INTERVAL` if needed. Do not run the updater as Administrator/root unless the service installation requires it; protect the repository directory from untrusted write access.

## Automated checks

GitHub Actions runs Python compilation and the core capacity/idle-lifecycle tests on pushes and pull requests.

## Capacity examples
With 4 GiB reserve and 4 GiB per VM:
- 8 GiB node: 1 VM
- 16 GiB node: 3 VMs
- 32 GiB node: 7 VMs
- 64 GiB node: 15 VMs

The master is not special: it contributes capacity only after its local worker agent registers it as a node.

## One-click Windows launchers

- Run `master.bat` on the Windows master. It installs Git and Python 3.11 through winget if needed, clones/updates this repository, creates a virtual environment, installs Python requirements, checks the E: drive and Windows virtualization support, then starts the FastAPI master.
- In the admin panel, register the master node. Then run `worker.bat` on the master itself and enter the master URL, node ID and one-time node token. This starts its local telemetry agent.
- Run `worker.bat` on each Windows worker and enter that worker's credentials from the admin panel.
- Linux workers can run `bash worker-linux.sh` after installing Git, Python 3.11+, and the distribution's KVM/libvirt packages.

The launchers download/update source code from this repository and install Python dependencies. Windows package installation uses winget and may require confirmation or a new terminal session. They do not silently enable Hyper-V or install third-party kernel drivers. Hyper-V/KVM checks are diagnostic only. The VM provisioning adapter is not yet implemented, so the launchers deliberately keep `EL_VM_DRIVER=none`; they do not claim that Android guests can boot. Do not change that setting to `hyperv` or `libvirt` until a matching tested provisioning adapter exists.
