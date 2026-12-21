# EasyLearn Android gaming worker

## Windows Android runtime (default)

Windows workers use Google's Android Emulator with Windows Hypervisor Platform (WHPX). The worker creates one persistent Android Virtual Device per EasyLearn user and applies that user's configured RAM and Android data-partition size.

Run `worker.bat`. It downloads the official Android command-line tools, checks their SHA-256, installs platform-tools, Android Emulator, Build-Tools and the Android 35 Google APIs x86_64 image, then verifies WHPX acceleration. If WHPX must be enabled, run the setup as Administrator and restart Windows when prompted.

### First Android boot

EasyLearn installs exactly one additional Android application: **Aurora Store**. It downloads the URL configured in `worker/android_emulator.py` from Aurora OSS, verifies the APK signer against Aurora's published SHA-256 certificate fingerprint, installs package `com.aurora.store`, verifies it, and opens it. It does not sideload any other user application. Android system apps included in the base system image are unchanged.

Aurora Store supports anonymous sign-in or a personal account; some features may be limited with anonymous access. Aurora Store is not Google Play and does not guarantee every game's compatibility.

### Browser streaming and controls

The Windows worker downloads the pinned Scrmux v2.7.0 Windows binary from the Scrmux GitHub release and checks its SHA-256 before running it. Scrmux uses the local Android Debug Bridge and provides browser WebRTC video/audio, keyboard, mouse, gamepad and multi-touch controls. It runs as a separate Windows service; it does not install an additional Android app.

During worker setup, enter an HTTPS URL reachable from the browser, such as `https://192.168.178.35:8081`. The first visit opens Scrmux's account setup/login. Create one private Scrmux account. This account is separate from the EasyLearn 16-character access code. Scrmux uses TLS and WebRTC UDP ports 51200-51210. If Windows Firewall rules cannot be created automatically, allow TCP 8081 and UDP 51200-51210 on the trusted private network.

The EasyLearn page displays the stream link after the Android session is assigned. One Android Emulator is scheduled per Windows worker so the stream service has an unambiguous active device. Multi-touch is supported by Scrmux, but ten simultaneous contacts and each target game still need testing on the actual worker GPU and browser.

Scrmux is a separate AGPL-3.0 project: https://github.com/scrmux/scrmux

## Linux Android runtime (optional)

EasyLearn can use Redroid on a Linux worker. Each EasyLearn VM identity maps to a persistent Docker container and a private data directory. Docker enforces the requested RAM limit. ADB is bound to 127.0.0.1 only and must never be exposed publicly.

On a supported Ubuntu/Debian Linux host, run:
`sudo bash worker/setup-redroid.sh`

Configure the worker environment:
- `EL_VM_DRIVER=redroid`
- `EL_REDROID_IMAGE=redroid/redroid:14.0.0_64only-latest`
- `EL_REDROID_GPU_MODE=auto` (or guest to force software rendering)
- `EL_ANDROID_WIDTH=1080`, `EL_ANDROID_HEIGHT=1920`, `EL_ANDROID_DPI=420`

The per-user Android data directory is stored below the node's configured VM storage path.

## Limitations and security

- The Windows Android Emulator is not BlueStacks. GPU performance, Google APIs compatibility, ARM-only games, anti-cheat, DRM and individual game compatibility are not guaranteed.
- The configured AVD data-partition size is applied in the AVD configuration; strict host-side disk quota enforcement has not been independently validated.
- Multiple Android Emulators can run on one Windows worker. Scrmux shows the active devices; select the matching emulator in its device list. All devices on that worker are visible to the same private Scrmux account.
- The Scrmux login is separate from EasyLearn authentication. Anyone with access to that Scrmux account can see devices attached to that worker. Keep it private and do not expose the worker's streaming service to an untrusted network.
- The Scrmux TLS certificate may require an initial browser trust/confirmation step. For Internet access, use a properly configured trusted HTTPS domain and TURN service.
- Linux Redroid remains a separate optional runtime. Docker enforces RAM, but its configured disk size is currently an allocation target, not a hard filesystem quota.
- Android boots automatically from the Redroid image. This is not an unattended BlissOS ISO installation.
- GPU acceleration depends on the host driver and Android image. GPU detection alone does not prove acceleration.
