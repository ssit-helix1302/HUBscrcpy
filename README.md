# HUBscrcpy

Desktop GUI controller and multi-instance launcher for [Genymobile/scrcpy](https://github.com/Genymobile/scrcpy), built with Python and `customtkinter`.

## Features
- **Read-Only Mode (`--no-control`):** Prevents PC input control and omits incompatible input and power flags automatically.
- **Video & Audio Encoder Scanners:** Parses `scrcpy --list-encoders` for both `--video-encoder` and `--audio-encoder`.
- **Automatic Recording Filenames:** Choose a recordings folder once; every recording session automatically generates a unique timestamped filename matching the selected format.
- **Full Control Across 5 Tabs:**
  1. **Video & Camera:** Resolution, FPS, bitrate, codec, hardware encoder, display selection (`--list-displays`), virtual display (`--new-display`, `--start-app`, `--list-apps`), crop, camera mirroring (`--video-source=camera`, `--list-cameras`), orientation locking, rotation angle, and video buffering.
  2. **Audio:** Audio forwarding (`--no-audio`), codec (`opus`, `aac`, `flac`, `raw`), bitrate, audio sources, custom `--audio-encoder`, `--audio-dup`, buffers, and `--require-audio`.
  3. **Input & Control:** Read-only mode, UHID/AOA/SDK keyboard, mouse, and gamepad forwarding, pure OTG mode (`--otg`), power/clipboard flags, and shortcut modifier.
  4. **Window & Recording:** Window geometry and render driver, `--no-window`, directory-based auto-named recording, format, record orientation, time limit, and local playback toggles.
  5. **Connection & Advanced:** Push target, port range, ADB forward/kill, pause-on-exit, verbosity, and extra flags.

## Running on Windows

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
```

## Building Standalone `HUBscrcpy.exe` (Offline)

HUBscrcpy embeds the entire `scrcpy` distribution (`scrcpy.exe`, `adb.exe`, `scrcpy-server`, and all `.dll` files) and app icon directly inside a single executable with no internet downloads. Once built, `HUBscrcpy.exe` can be copied anywhere (Desktop, USB drive, etc.) and run completely standalone without any extra folders.

1. Download the official `scrcpy` Windows release from [Genymobile/scrcpy](https://github.com/Genymobile/scrcpy/releases) and extract all of its files (`scrcpy.exe`, `adb.exe`, `scrcpy-server`, and all `.dll` files) into `python_app\scrcpy\`.

2. Build with PyInstaller (`--onefile`, no UPX, Windows version metadata):

```powershell
python -m pip install pyinstaller
.\build_exe.bat
```

Or run the Python build script directly:

```powershell
python build_exe.py
```

Output: `dist\HUBscrcpy.exe`.

3. Or build with Nuitka (`--onefile`, native C compilation without the PyInstaller bootloader):

```powershell
python -m pip install nuitka
.\build_nuitka.bat
```

Output: `dist_nuitka\HUBscrcpy.exe`.

Settings (`config.json`) and presets (`presets.json`) are stored in `%LOCALAPPDATA%\HUBscrcpy\`.

**Screenshots :**

<img width="1919" height="1030" alt="Screenshot 2026-11-30 213926" src="https://github.com/user-attachments/assets/39d2f143-3599-4d2c-b1a1-c4590a90e7b5" />
<img width="1919" height="1031" alt="Screenshot 2026-11-30 213920" src="https://github.com/user-attachments/assets/59840b19-0f99-4866-89a6-21c61cf1abc7" />
<img width="1919" height="1029" alt="Screenshot 2026-11-30 213915" src="https://github.com/user-attachments/assets/42543bb2-7b4a-4068-a6c6-44616f8e084f" />
<img width="1919" height="1030" alt="Screenshot 2026-11-30 213841" src="https://github.com/user-attachments/assets/f881fdaf-1108-4453-8b95-3a0428c282ce" />
<img width="1919" height="1031" alt="Screenshot 2026-11-30 213813" src="https://github.com/user-attachments/assets/85a41ac7-69b7-447a-b72f-379012d967f1" />
<img width="1919" height="1031" alt="Screenshot 2026-11-30 213802" src="https://github.com/user-attachments/assets/ca8434a7-4380-4ee1-a276-eae9c949cb2c" />


