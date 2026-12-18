# HUBscrcpy

Desktop GUI controller and multi-instance launcher for [Genymobile/scrcpy](https://github.com/Genymobile/scrcpy), built with Python and `customtkinter`.

## Features
- **Device Manager & Wireless ADB:**
  - Automatically lists connected/online USB and Wi-Fi devices and filters out stale `offline` wireless entries.
  - **USB / TCP/IP Toggle:** Click **Switch to TCP/IP (5555)** on a USB-connected device to enable TCP/IP mode and detect its Wi-Fi IP; once in TCP/IP mode, the button switches to **Switch to USB** (`adb usb`) to revert back to USB mode.
  - **Unified Pair / Connect:** Enter `IP Port` (`ip:port`) and optional `Pair Code` to run either `adb pair` + automatic mDNS connect (Android 11+ Wireless Debugging) or `adb connect` (standard Wi-Fi / Tailscale TCP/IP).
- **Read-Only Mode (`--no-control`):** Prevents PC input control and omits incompatible input and power flags automatically.
- **Video & Audio Encoder Scanners:** Parses `scrcpy --list-encoders` for both `--video-encoder` and `--audio-encoder`.
- **Automatic Recording Filenames:** Choose a recordings folder once; every recording session automatically generates a unique timestamped filename matching the selected format.
- **Full Control Across 5 Tabs:**
  1. **Video & Camera:** Resolution, FPS, bitrate, codec, hardware encoder, display selection (`--list-displays`), virtual display (`--new-display`, `--start-app`, `--list-apps`), crop, camera mirroring (`--video-source=camera`, `--list-cameras`), orientation locking, rotation angle, and video buffering.
  2. **Audio:** Audio forwarding (`--no-audio`), codec (`opus`, `aac`, `flac`, `raw`), bitrate, audio sources, custom `--audio-encoder`, `--audio-dup`, buffers, and `--require-audio`.
  3. **Input & Control:** Read-only mode, UHID/AOA/SDK keyboard, mouse, and gamepad forwarding, pure OTG mode (`--otg`), power/clipboard flags, and shortcut modifier.
  4. **Window & Recording:** Window geometry and render driver, `--no-window`, directory-based auto-named recording, format, record orientation, time limit, and local playback toggles.
  5. **Connection & Advanced:** Push target, port range, ADB forward/kill, pause-on-exit, verbosity, and extra flags.

## Wireless ADB Usage

### Option A: Android 11+ Wireless Debugging (No USB Cable)
1. Enable **Developer options → Wireless debugging** on your phone.
2. Tap **Pair device with pairing code** to get the pairing `IP:Port` and 6-digit pairing code.
3. Enter both in **Wireless ADB → IP Port** and **Pair Code**, then click **Pair / Connect**.
4. Once paired, enter the Wireless debugging `IP:Port` (with **Pair Code** empty) if not auto-connected, and click **Pair / Connect**.

### Option B: USB to TCP/IP (5555) (Works on Local Wi-Fi & Tailscale)
1. Connect your phone via USB with **USB debugging** enabled and click **Refresh Devices**.
2. Click **Switch to TCP/IP (5555)** next to **Target Device**.
3. Unplug the USB cable, confirm or enter the device IP (`<ip>:5555` or Tailscale `100.x.y.z:5555`) with **Pair Code** empty, and click **Pair / Connect**.
4. To switch the device back to USB mode later, click **Switch to USB**.

## Running on Windows

```powershell
cd python_app
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
python main.py
```

## Running on Linux

```bash
sudo apt-get install -y python3-tk
cd python_app
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
python main.py
```

On Linux, settings and presets are stored in `~/.config/HUBscrcpy/` (or `$XDG_CONFIG_HOME/HUBscrcpy/`).

## Building Standalone Binaries (Offline)

HUBscrcpy embeds the official `scrcpy` distribution (`scrcpy`, `adb`, `scrcpy-server`, and required libraries) and app assets directly inside a single executable.

1. Download the official `scrcpy` release for your OS from [Genymobile/scrcpy](https://github.com/Genymobile/scrcpy/releases) and extract all of its files into `python_app/scrcpy/`.

2. Build with PyInstaller (`python_app/build_exe.py` works on both Windows and Linux):

```powershell
cd python_app
python -m pip install pyinstaller
python build_exe.py
```

Output: `python_app/dist/HUBscrcpy.exe` (Windows) or `python_app/dist/HUBscrcpy` (Linux).

3. Automated CI & Releases:
   - `.github/workflows/ci.yml` runs Python syntax/unit/GUI smoke checks on `ubuntu-latest` and `windows-latest`, plus TypeScript/Vite build checks.
   - `.github/workflows/releases.yml` builds and publishes standalone and portable Windows + Linux release assets whenever a `v*` tag (e.g. `v2026.12.0`) is pushed or triggered via **Actions → Releases → Run workflow**.

Settings (`config.json`) and presets (`presets.json`) are stored in `%LOCALAPPDATA%\HUBscrcpy\`.

See [CHANGELOG.txt](CHANGELOG.txt) for recent changes.

**Screenshots :**

<img width="1919" height="1031" alt="Screenshot 2026-11-30 213802" src="https://github.com/user-attachments/assets/9d4cef1f-8774-4144-b558-3a0e2be67ad5" />
<img width="1919" height="1031" alt="Screenshot 2026-11-30 213813" src="https://github.com/user-attachments/assets/c880d3b1-afc2-4c5b-8482-17fe065de884" />
<img width="1919" height="1030" alt="Screenshot 2026-11-30 213841" src="https://github.com/user-attachments/assets/7384fdff-c55c-4c2c-b083-ca42deec1cea" />
<img width="1919" height="1029" alt="Screenshot 2026-11-30 213915" src="https://github.com/user-attachments/assets/29a34bb9-8476-456e-ae1d-7e6535aefa01" />
<img width="1919" height="1030" alt="Screenshot 2026-11-30 214458" src="https://github.com/user-attachments/assets/bfeefaff-043b-4109-821c-8559e9d48251" />
<img width="1919" height="1032" alt="Screenshot 2026-11-30 214504" src="https://github.com/user-attachments/assets/c68efc63-f36f-4aaa-b4df-847ac3feed91" />
