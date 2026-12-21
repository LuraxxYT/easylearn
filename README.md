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
- Ten-minute idle deadline: sessions without activity are marked `stopping`; Windows Hyper-V workers receive a stop request and preserve the guest disk.
- Windows workers now default to the native Google Android Emulator on Windows with WHPX acceleration. Each EasyLearn user receives a persistent Android Virtual Device (AVD), per-user RAM configuration, and a configured Android data partition size. The worker keeps AVD data under that node's storage path.
- Windows/Linux worker telemetry agent reports RAM, CPU and detected display adapter.
- Optional Git updater script for both master and workers. It fast-forwards from the configured GitHub branch and installs Python requirements.

## Current status and limitations

This is an early functional prototype. Windows workers now use the native Android Emulator with WHPX; Linux Redroid remains a separate optional path.

- **First Android boot:** EasyLearn creates a persistent Android 35 Google APIs x86_64 AVD. It downloads only the Aurora Store APK from the requested official Aurora OSS URL, verifies its APK signing certificate against Aurora's published SHA-256 fingerprint, installs it, verifies package `com.aurora.store`, and launches it. EasyLearn does not sideload any other user app. Android's own system apps remain part of the base image.
- **Per-user resources:** RAM and Android data-partition size are applied to each persistent AVD. Disk sizing is configured in the AVD; strict host-side storage quota enforcement has not been independently validated.
- **Browser streaming:** Windows workers download a pinned Scrmux v2.7.0 release, verify its SHA-256, and start it locally with HTTPS. Scrmux uses the worker's ADB server and provides browser WebRTC video/audio and remote input, including multi-touch, keyboard, mouse and gamepad. Multiple Android Emulators can run on one worker; Scrmux lists the active AVDs and the private owner selects the desired device.
- **First streaming login:** The first time the stream page opens, create a private Scrmux account at the linked service. This is a separate login from the 16-character EasyLearn code. Scrmux is a separate AGPL-3.0 component, not an Android app.
- **Network:** The worker setup asks for an HTTPS URL reachable from the browser. The service uses a local TLS certificate and WebRTC UDP ports 51200-51210. A browser may require accepting/trusting the certificate. The default STUN server is for direct connectivity; remote networks behind restrictive NAT may need a TURN server.
- **Touch count and games:** Scrmux supports multi-touch, but ten simultaneous contacts and individual game compatibility have not yet been validated on the target Windows hardware.
- **GPU:** Host GPU acceleration is requested by the Android Emulator, but game performance depends on the GPU, Windows driver and WHPX configuration. It is not equivalent to BlueStacks and is not guaranteed for every game.
- **Linux:** Linux KVM/libvirt provisioning is not implemented. Linux Redroid remains a separate optional driver.
- **Security:** Keep EasyLearn and Scrmux on a trusted private network or behind a properly configured HTTPS access boundary. The Scrmux account is separate from EasyLearn authentication; anyone with access to that account can see devices attached to that worker.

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
- Run `worker.bat` on each Windows worker and enter that worker's credentials from the admin panel. It downloads the Android command-line tools, installs the Android Emulator, ADB, Build-Tools and Android 35 Google APIs image, then asks for the HTTPS stream URL reachable from the browser.
- Linux workers can run `bash worker-linux.sh` after installing Git, Python 3.11+, and the distribution's KVM/libvirt packages.

The launchers download/update source code from this repository and install Python dependencies. Windows package installation uses winget and may require confirmation or a new terminal session. They do not silently enable Windows Hypervisor Platform. The master launcher stores its app secret in the ignored `data/app_secret.txt` file so user-code hashes remain valid after restarts. The Windows worker launcher selects the native Android Emulator adapter and automatically downloads the official Android command-line tools with SHA-256 verification. Enable Windows Hypervisor Platform (WHPX) in Windows Features and enable CPU virtualization in BIOS. The first boot installs only Aurora Store as an additional Android app; the browser stream is provided by the separate Scrmux Windows service.
