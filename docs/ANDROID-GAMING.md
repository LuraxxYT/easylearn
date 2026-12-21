# EasyLearn Android gaming worker

## Linux Android runtime
EasyLearn can use Redroid on a Linux worker. Each EasyLearn VM identity maps to a persistent Docker container and a private data directory. Docker enforces the requested RAM limit. ADB is bound to 127.0.0.1 only and must never be exposed publicly.

## Setup
On a supported Ubuntu/Debian Linux host, run:
sudo bash worker/setup-redroid.sh

Configure the worker environment:
- EL_VM_DRIVER=redroid
- EL_REDROID_IMAGE=redroid/redroid:14.0.0_64only-latest
- EL_REDROID_GPU_MODE=auto (or guest to force software rendering)
- EL_ANDROID_WIDTH=1080, EL_ANDROID_HEIGHT=1920, EL_ANDROID_DPI=420

The per-user Android data directory is stored below the node's configured VM storage path.

## Browser controls
The candidate browser client is NetrisTV/ws-scrcpy. Its documented feature set includes browser video playback, keyboard capture, mouse wheel, and multi-touch. It is not yet integrated with EasyLearn's login/session authorization or reverse-proxy routes. Do not expose its management port or ADB ports directly to the Internet. Production integration requires short-lived per-session stream tickets and a proxy that can reach only that user's ADB endpoint.

## Limitations
- Redroid is a Linux container runtime, not a Hyper-V VM.
- Docker enforces RAM. The configured disk size is currently an allocation target, not a hard filesystem quota; per-user data can grow beyond it until a quota backend is added.
- Android boots automatically from the Redroid image. This is not an unattended BlissOS ISO installation.
- GPU acceleration depends on kernel, Mesa/vendor driver, /dev/dri, and the Android image. GPU detection alone does not prove acceleration.
- Play Store certification, ARM-only games, anti-cheat, DRM, and game compatibility are not guaranteed.
- Browser streaming, authenticated multi-tenant routing, audio, and ten-finger input have not been end-to-end tested in EasyLearn.
