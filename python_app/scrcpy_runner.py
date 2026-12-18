from __future__ import annotations

import os
import queue
import re
import shlex
import subprocess
import threading
import time
import uuid
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Any, Callable, Optional


def _subprocess_creation_flags() -> int:
    if os.name == "nt":
        return subprocess.CREATE_NO_WINDOW
    return 0


def _timestamp() -> str:
    return datetime.now().strftime("%H:%M:%S")


def format_command_for_display(args: list[str]) -> str:
    if os.name == "nt":
        return subprocess.list2cmdline(args)
    return shlex.join(args)


def resolve_recording_extension(settings: dict[str, Any]) -> str:
    fmt = str(settings.get("record_format", "Auto")).strip().lower()
    if fmt and fmt != "auto":
        return fmt
    if bool(settings.get("disable_video", False)):
        return "opus"
    return "mp4"


def _slugify_device_name(name: str) -> str:
    cleaned = re.sub(r"[^A-Za-z0-9]+", "_", (name or "").strip()).strip("_")
    return cleaned[:32] if cleaned else "device"


def generate_recording_path(
    record_dir: str,
    device_label: str,
    settings: dict[str, Any],
    when: Optional[datetime] = None,
) -> str:
    folder = record_dir.strip()
    if not folder:
        return ""
    stamp = (when or datetime.now()).strftime("%Y-%m-%d_%H-%M-%S")
    ext = resolve_recording_extension(settings)
    slug = _slugify_device_name(device_label)
    filename = f"HUBscrcpy_{slug}_{stamp}.{ext}"
    return str(Path(folder) / filename)


@dataclass
class DeviceInfo:
    serial: str
    state: str
    model: str = ""
    device: str = ""
    product: str = ""
    transport_id: str = ""

    @property
    def is_wireless(self) -> bool:
        return ":" in self.serial

    @property
    def connection_type(self) -> str:
        return "Wi-Fi" if self.is_wireless else "USB"

    @property
    def clean_model(self) -> str:
        raw = self.model or self.device or "Android Device"
        return raw.replace("_", " ")

    @property
    def display_label(self) -> str:
        status_suffix = "" if self.state == "device" else f" [{self.state.upper()}]"
        return f"{self.clean_model} — {self.serial} ({self.connection_type}){status_suffix}"


@dataclass
class EncoderEntry:
    codec: str
    name: str
    kind: str = "hw"


@dataclass
class EncoderScanResult:
    video: dict[str, list[EncoderEntry]] = field(
        default_factory=lambda: {"h264": [], "h265": [], "av1": []}
    )
    audio: dict[str, list[EncoderEntry]] = field(
        default_factory=lambda: {"opus": [], "aac": [], "flac": []}
    )


@dataclass
class DisplayEntry:
    display_id: str
    resolution: str = ""

    @property
    def label(self) -> str:
        return f"{self.display_id} ({self.resolution})" if self.resolution else self.display_id


@dataclass
class CameraEntry:
    camera_id: str
    facing: str = ""
    size: str = ""
    fps: str = ""

    @property
    def label(self) -> str:
        parts = [f"ID {self.camera_id}"]
        if self.facing:
            parts.append(self.facing)
        if self.size:
            parts.append(self.size)
        return " — ".join(parts)


@dataclass
class AppEntry:
    name: str
    package: str
    kind: str = "user"

    @property
    def label(self) -> str:
        return f"{self.name} ({self.package})"


@dataclass
class ScrcpySession:
    session_id: str
    serial: str
    device_label: str
    command: list[str]
    process: subprocess.Popen[str]
    started_at: float = field(default_factory=time.time)

    @property
    def pid(self) -> int:
        return self.process.pid

    @property
    def elapsed_formatted(self) -> str:
        seconds = max(0, int(time.time() - self.started_at))
        mins, secs = divmod(seconds, 60)
        hrs, mins = divmod(mins, 60)
        if hrs > 0:
            return f"{hrs:02d}:{mins:02d}:{secs:02d}"
        return f"{mins:02d}:{secs:02d}"


def parse_adb_devices(output: str) -> list[DeviceInfo]:
    devices: list[DeviceInfo] = []
    for raw_line in output.splitlines():
        line = raw_line.strip()
        if not line or line.startswith("List of devices") or line.startswith("*"):
            continue
        parts = line.split()
        if len(parts) < 2:
            continue
        serial, state = parts[0], parts[1]
        meta: dict[str, str] = {}
        for token in parts[2:]:
            if ":" in token:
                key, value = token.split(":", 1)
                meta[key] = value
        devices.append(
            DeviceInfo(
                serial=serial,
                state=state,
                model=meta.get("model", ""),
                device=meta.get("device", ""),
                product=meta.get("product", ""),
                transport_id=meta.get("transport_id", ""),
            )
        )
    return devices


def normalize_adb_address(raw: str, default_port: Optional[int] = None) -> str:
    text = (raw or "").strip()
    if not text:
        return ""
    lowered = text.lower()
    for prefix in ("adb.exe connect ", "adb connect ", "adb.exe pair ", "adb pair "):
        if lowered.startswith(prefix):
            text = text[len(prefix) :].strip()
            break
    tokens = text.split()
    target = tokens[0] if tokens else ""
    if not target:
        return ""
    if default_port is not None and ":" not in target:
        target = f"{target}:{default_port}"
    return target


def parse_pair_input(raw_address: str, raw_code: str) -> tuple[str, str]:
    text = (raw_address or "").strip()
    lowered = text.lower()
    for prefix in ("adb.exe pair ", "adb pair "):
        if lowered.startswith(prefix):
            text = text[len(prefix) :].strip()
            break
    tokens = text.split()
    address = tokens[0] if tokens else ""
    code = (raw_code or "").strip()
    if not code and len(tokens) >= 2:
        code = tokens[1].strip()
    return address, code


def parse_adb_mdns_services(output: str) -> tuple[Optional[str], Optional[str]]:
    connect_endpoint: Optional[str] = None
    pair_endpoint: Optional[str] = None
    for raw_line in output.splitlines():
        line = raw_line.strip()
        if not line or line.startswith("mdns ") or line.startswith("List of "):
            continue
        parts = line.split()
        if len(parts) < 3:
            continue
        service_type = parts[1].lower()
        endpoint = parts[-1].strip()
        if ":" not in endpoint:
            continue
        if "_adb-tls-connect._tcp" in service_type and not connect_endpoint:
            connect_endpoint = endpoint
        elif "_adb-tls-pairing._tcp" in service_type and not pair_endpoint:
            pair_endpoint = endpoint
    return connect_endpoint, pair_endpoint


def _is_pair_success(rc: int, msg: str) -> bool:
    lowered = msg.lower()
    return (
        rc == 0
        and "failed" not in lowered
        and "error" not in lowered
        and ("successfully paired" in lowered or "paired" in lowered or bool(msg))
    )


def _is_connect_success(rc: int, msg: str) -> bool:
    lowered = msg.lower()
    return rc == 0 and "connected to" in lowered and "cannot connect" not in lowered


def parse_scrcpy_encoders(output: str) -> EncoderScanResult:
    result = EncoderScanResult()
    seen_video: set[tuple[str, str]] = set()
    seen_audio: set[tuple[str, str]] = set()

    video_re = re.compile(
        r"--video-codec=(?P<codec>h264|h265|av1)\s+--video-encoder=['\"]?(?P<encoder>[^'\"\s]+)['\"]?(?:.*?\((?P<kind>hw|sw|hybrid)\))?",
        re.IGNORECASE,
    )
    audio_re = re.compile(
        r"--audio-codec=(?P<codec>opus|aac|flac)\s+--audio-encoder=['\"]?(?P<encoder>[^'\"\s]+)['\"]?(?:.*?\((?P<kind>hw|sw|hybrid)\))?",
        re.IGNORECASE,
    )

    for line in output.splitlines():
        vm = video_re.search(line)
        if vm:
            codec = vm.group("codec").lower()
            name = vm.group("encoder").strip()
            kind = (vm.group("kind") or "hw").lower()
            if (codec, name) not in seen_video:
                seen_video.add((codec, name))
                result.video.setdefault(codec, []).append(EncoderEntry(codec, name, kind))
            continue

        am = audio_re.search(line)
        if am:
            codec = am.group("codec").lower()
            name = am.group("encoder").strip()
            kind = (am.group("kind") or "sw").lower()
            if (codec, name) not in seen_audio:
                seen_audio.add((codec, name))
                result.audio.setdefault(codec, []).append(EncoderEntry(codec, name, kind))

    return result


def parse_scrcpy_displays(output: str) -> list[DisplayEntry]:
    displays: list[DisplayEntry] = []
    seen: set[str] = set()
    pattern = re.compile(r"--display-id=(\d+)(?:\s+\(([^)]+)\))?")
    for line in output.splitlines():
        match = pattern.search(line)
        if not match:
            continue
        did = match.group(1)
        if did in seen:
            continue
        seen.add(did)
        displays.append(DisplayEntry(display_id=did, resolution=(match.group(2) or "").strip()))
    return displays


def parse_scrcpy_cameras(output: str) -> list[CameraEntry]:
    cameras: list[CameraEntry] = []
    seen: set[str] = set()
    pattern = re.compile(r"--camera-id=([^\s]+)\s+\(([^)]+)\)")
    for line in output.splitlines():
        match = pattern.search(line)
        if not match:
            continue
        cid = match.group(1).strip()
        if cid in seen:
            continue
        seen.add(cid)
        details = match.group(2)
        facing_m = re.search(r"facing=([a-zA-Z]+)", details)
        size_m = re.search(r"(\d+x\d+)", details)
        fps_m = re.search(r"fps=\[([^\]]+)\]", details)
        cameras.append(
            CameraEntry(
                camera_id=cid,
                facing=facing_m.group(1) if facing_m else "",
                size=size_m.group(1) if size_m else "",
                fps=fps_m.group(1) if fps_m else "",
            )
        )
    return cameras


def parse_scrcpy_apps(output: str) -> list[AppEntry]:
    apps: list[AppEntry] = []
    seen: set[str] = set()
    pattern = re.compile(r"^\s*([*\-])\s+(.+?)\s{2,}([a-zA-Z0-9_]+(?:\.[a-zA-Z0-9_]+)+)\s*$")
    for line in output.splitlines():
        match = pattern.match(line)
        if not match:
            continue
        kind = "system" if match.group(1) == "*" else "user"
        name = match.group(2).strip()
        pkg = match.group(3).strip()
        if pkg not in seen:
            seen.add(pkg)
            apps.append(AppEntry(name=name, package=pkg, kind=kind))
    return apps


def extract_device_wifi_ip(route_output: str) -> Optional[str]:
    match = re.search(r"\bsrc\s+(\d{1,3}(?:\.\d{1,3}){3})\b", route_output)
    return match.group(1) if match else None


def validate_settings(
    scrcpy_path: Optional[str],
    serial: Optional[str],
    settings: dict[str, Any],
) -> list[str]:
    errors: list[str] = []
    if not scrcpy_path or not os.path.isfile(scrcpy_path):
        errors.append("scrcpy.exe was not found. Use 'Browse scrcpy Folder' to locate it.")

    otg_mode = bool(settings.get("otg_mode", False))
    if not serial and not otg_mode:
        errors.append("No Android device selected. Connect a device and click Refresh Devices.")

    if otg_mode:
        if (
            str(settings.get("keyboard_mode", "sdk")) == "disabled"
            and str(settings.get("mouse_mode", "sdk")) == "disabled"
            and str(settings.get("gamepad_mode", "disabled")) == "disabled"
        ):
            errors.append("Pure OTG mode requires at least keyboard, mouse, or gamepad enabled.")
        return errors

    disable_video = bool(settings.get("disable_video", False))
    enable_audio = bool(settings.get("enable_audio", True))
    no_control = bool(settings.get("no_control", False))

    if disable_video and not enable_audio and no_control:
        errors.append(
            "Cannot combine --no-video, --no-audio, and --no-control at the same time."
        )

    if not disable_video:
        video_source = str(settings.get("video_source", "display"))
        if video_source == "display":
            max_size_choice = str(settings.get("max_size", "Original (0)"))
            if max_size_choice == "Custom":
                raw_custom = str(settings.get("custom_max_size", "")).strip()
                if not raw_custom.isdigit() or int(raw_custom) < 128 or int(raw_custom) > 7680:
                    errors.append("Custom resolution must be a number between 128 and 7680.")

            crop = str(settings.get("crop", "")).strip()
            if crop and not re.match(r"^\d+:\d+:\d+:\d+$", crop):
                errors.append("Crop must use width:height:x:y format (e.g. 1224:1440:0:0).")

            if bool(settings.get("new_display_enabled", False)):
                spec = str(settings.get("new_display_spec", "")).strip()
                if spec and not re.match(r"^(\d+x\d+)?(/\d+)?$", spec):
                    errors.append("Virtual display spec must be WxH, /DPI, or WxH/DPI.")
        else:
            cam_id = str(settings.get("camera_id", "Auto")).strip()
            cam_facing = str(settings.get("camera_facing", "Auto")).strip()
            if cam_id != "Auto" and cam_facing != "Auto":
                errors.append("--camera-id and --camera-facing cannot be used together.")

            cam_size = str(settings.get("camera_size", "")).strip()
            if cam_size and not re.match(r"^\d+x\d+$", cam_size):
                errors.append("Camera size must use WxH format (e.g. 1920x1080).")

            cam_fps = str(settings.get("camera_fps", "")).strip()
            if cam_fps and not cam_fps.isdigit():
                errors.append("Camera FPS must be a whole number.")

        try:
            bitrate = int(settings.get("video_bit_rate", 8))
            if bitrate < 1 or bitrate > 50:
                errors.append("Video bitrate must be between 1M and 50M.")
        except (TypeError, ValueError):
            errors.append("Video bitrate must be a whole number between 1 and 50.")

        angle = str(settings.get("angle", "")).strip()
        if angle:
            try:
                float(angle)
            except ValueError:
                errors.append("Rotation angle (--angle) must be numeric degrees.")

        vbuf = str(settings.get("video_buffer", "")).strip()
        if vbuf and not vbuf.isdigit():
            errors.append("Video buffer (--video-buffer) must be a non-negative integer in ms.")

    if enable_audio:
        for field_key, label in (
            ("audio_buffer", "Audio buffer"),
            ("audio_output_buffer", "Audio output buffer"),
        ):
            raw_b = str(settings.get(field_key, "")).strip()
            if raw_b and not raw_b.isdigit():
                errors.append(f"{label} must be a non-negative integer in ms.")

    if not no_control:
        sot = str(settings.get("screen_off_timeout", "")).strip()
        if sot and not sot.isdigit():
            errors.append("Screen off timeout must be a whole number of seconds.")

    if bool(settings.get("record_enabled", False)):
        record_dir = str(settings.get("record_dir", "")).strip()
        if not record_dir:
            errors.append("Recording is enabled, but no recordings folder is selected.")

    tl = str(settings.get("time_limit", "")).strip()
    if tl and (not tl.isdigit() or int(tl) <= 0):
        errors.append("Time limit (--time-limit) must be a positive number of seconds.")

    for coord_key, label in (
        ("window_x", "Window X"),
        ("window_y", "Window Y"),
        ("window_width", "Window Width"),
        ("window_height", "Window Height"),
    ):
        raw_c = str(settings.get(coord_key, "")).strip()
        if raw_c and not re.match(r"^-?\d+$", raw_c):
            errors.append(f"{label} must be an integer value.")

    extra = str(settings.get("extra_flags", "")).strip()
    if extra:
        try:
            shlex.split(extra)
        except ValueError as exc:
            errors.append(f"Invalid syntax in Custom Extra Flags: {exc}")

    return errors


def build_scrcpy_command(
    scrcpy_path: str,
    serial: Optional[str],
    settings: dict[str, Any],
    default_window_title: Optional[str] = None,
    resolved_record_path: Optional[str] = None,
    device_label: str = "device",
) -> list[str]:
    cmd: list[str] = [scrcpy_path or "scrcpy.exe"]

    if serial:
        cmd.extend(["-s", serial])

    if bool(settings.get("otg_mode", False)):
        cmd.append("--otg")
        if str(settings.get("keyboard_mode", "sdk")).lower() == "disabled":
            cmd.append("--keyboard=disabled")
        if str(settings.get("mouse_mode", "sdk")).lower() == "disabled":
            cmd.append("--mouse=disabled")
        if str(settings.get("gamepad_mode", "disabled")).lower() != "disabled":
            cmd.append("--gamepad=aoa")
        verbosity = str(settings.get("verbosity", "info")).lower()
        if verbosity and verbosity != "info":
            cmd.append(f"--verbosity={verbosity}")
        extra = str(settings.get("extra_flags", "")).strip()
        if extra:
            try:
                cmd.extend(shlex.split(extra))
            except ValueError:
                pass
        return cmd

    disable_video = bool(settings.get("disable_video", False))
    video_source = str(settings.get("video_source", "display")).lower()

    if disable_video:
        cmd.append("--no-video")
    else:
        if video_source == "camera":
            cmd.append("--video-source=camera")
            cam_id = str(settings.get("camera_id", "Auto")).strip()
            cam_facing = str(settings.get("camera_facing", "Auto")).strip()
            if cam_id and cam_id != "Auto":
                clean_cid = cam_id.replace("ID ", "").split(" — ")[0].strip()
                cmd.append(f"--camera-id={clean_cid}")
            elif cam_facing and cam_facing != "Auto":
                cmd.append(f"--camera-facing={cam_facing}")

            for key, flag in (
                ("camera_size", "--camera-size"),
                ("camera_ar", "--camera-ar"),
                ("camera_fps", "--camera-fps"),
            ):
                val = str(settings.get(key, "")).strip()
                if val:
                    cmd.append(f"{flag}={val}")
            if bool(settings.get("camera_high_speed", False)):
                cmd.append("--camera-high-speed")
        else:
            if bool(settings.get("new_display_enabled", False)):
                spec = str(settings.get("new_display_spec", "")).strip()
                cmd.append(f"--new-display={spec}" if spec else "--new-display")
                if bool(settings.get("no_vd_destroy_content", False)):
                    cmd.append("--no-vd-destroy-content")
                if bool(settings.get("no_vd_system_decorations", False)):
                    cmd.append("--no-vd-system-decorations")
            else:
                display_id = str(settings.get("display_id", "Auto (Main)")).strip()
                if display_id and display_id != "Auto (Main)":
                    cmd.append(f"--display-id={display_id.split(' ')[0].strip()}")

            start_app = str(settings.get("start_app", "")).strip()
            if start_app:
                pkg_match = re.search(r"\(([a-zA-Z0-9_]+(?:\.[a-zA-Z0-9_]+)+)\)$", start_app)
                cmd.append(f"--start-app={pkg_match.group(1) if pkg_match else start_app}")

            crop = str(settings.get("crop", "")).strip()
            if crop:
                cmd.append(f"--crop={crop}")

            max_size_choice = str(settings.get("max_size", "Original (0)"))
            if max_size_choice == "Custom":
                custom_val = str(settings.get("custom_max_size", "")).strip()
                if custom_val.isdigit() and int(custom_val) > 0:
                    cmd.append(f"--max-size={int(custom_val)}")
            elif max_size_choice != "Original (0)" and max_size_choice.isdigit():
                cmd.append(f"--max-size={max_size_choice}")

        max_fps = str(settings.get("max_fps", "Unlimited"))
        if max_fps != "Unlimited" and max_fps.isdigit():
            cmd.append(f"--max-fps={max_fps}")

        try:
            bitrate = max(1, min(50, int(settings.get("video_bit_rate", 8))))
        except (TypeError, ValueError):
            bitrate = 8
        cmd.append(f"--video-bit-rate={bitrate}M")

        video_codec = str(settings.get("video_codec", "h264")).lower()
        if video_codec in ("h264", "h265", "av1"):
            cmd.append(f"--video-codec={video_codec}")

        video_encoder = str(settings.get("video_encoder", "Auto")).strip()
        if video_encoder and video_encoder != "Auto":
            cmd.append(f"--video-encoder={video_encoder.split(' ')[0].strip()}")

        cap_ori = str(settings.get("capture_orientation", "0 (Natural)"))
        lock_ori = bool(settings.get("lock_capture_orientation", False))
        if lock_ori:
            val = "0" if cap_ori == "0 (Natural)" else cap_ori
            cmd.append(f"--capture-orientation=@{val}")
        elif cap_ori != "0 (Natural)":
            cmd.append(f"--capture-orientation={cap_ori}")

        disp_ori = str(settings.get("display_orientation", "0 (Natural)"))
        if disp_ori != "0 (Natural)":
            cmd.append(f"--display-orientation={disp_ori}")

        angle = str(settings.get("angle", "")).strip()
        if angle:
            cmd.append(f"--angle={angle}")

        vbuf = str(settings.get("video_buffer", "")).strip()
        if vbuf:
            cmd.append(f"--video-buffer={vbuf}")

        if bool(settings.get("print_fps", False)):
            cmd.append("--print-fps")
        if bool(settings.get("no_downsize_on_error", False)):
            cmd.append("--no-downsize-on-error")
        if bool(settings.get("no_mipmaps", False)):
            cmd.append("--no-mipmaps")

    if not bool(settings.get("enable_audio", True)):
        cmd.append("--no-audio")
    else:
        audio_codec = str(settings.get("audio_codec", "opus")).lower()
        audio_bitrate = str(settings.get("audio_bit_rate", "128K")).upper()
        audio_dup = bool(settings.get("audio_dup", False))
        audio_source = "playback" if audio_dup else str(settings.get("audio_source", "output")).lower()

        if audio_codec in ("opus", "aac", "flac", "raw"):
            cmd.append(f"--audio-codec={audio_codec}")
        if audio_codec != "raw" and audio_bitrate:
            cmd.append(f"--audio-bit-rate={audio_bitrate}")
        if audio_source:
            cmd.append(f"--audio-source={audio_source}")
        if audio_dup:
            cmd.append("--audio-dup")

        if bool(settings.get("use_custom_audio_encoder", False)) and audio_codec != "raw":
            audio_encoder = str(settings.get("audio_encoder", "Auto")).strip()
            if audio_encoder and audio_encoder != "Auto":
                cmd.append(f"--audio-encoder={audio_encoder.split(' ')[0].strip()}")

        abuf = str(settings.get("audio_buffer", "")).strip()
        if abuf:
            cmd.append(f"--audio-buffer={abuf}")
        aobuf = str(settings.get("audio_output_buffer", "")).strip()
        if aobuf:
            cmd.append(f"--audio-output-buffer={aobuf}")
        if bool(settings.get("require_audio", False)):
            cmd.append("--require-audio")

    if bool(settings.get("no_control", False)):
        cmd.append("--no-control")
    else:
        kb = str(settings.get("keyboard_mode", "sdk")).lower()
        if kb != "sdk":
            cmd.append(f"--keyboard={kb}")
        if bool(settings.get("prefer_text", False)):
            cmd.append("--prefer-text")
        if bool(settings.get("raw_key_events", False)):
            cmd.append("--raw-key-events")
        if bool(settings.get("no_key_repeat", False)):
            cmd.append("--no-key-repeat")

        ms = str(settings.get("mouse_mode", "sdk")).lower()
        if ms != "sdk":
            cmd.append(f"--mouse={ms}")
        mbind = str(settings.get("mouse_bind", "")).strip()
        if mbind:
            cmd.append(f"--mouse-bind={mbind}")
        if bool(settings.get("no_mouse_hover", False)):
            cmd.append("--no-mouse-hover")

        gp = str(settings.get("gamepad_mode", "disabled")).lower()
        if gp != "disabled":
            cmd.append(f"--gamepad={gp}")

        if bool(settings.get("stay_awake", False)):
            cmd.append("--stay-awake")
        if bool(settings.get("turn_screen_off", False)):
            cmd.append("--turn-screen-off")
        if bool(settings.get("show_touches", False)):
            cmd.append("--show-touches")
        if bool(settings.get("power_off_on_close", False)):
            cmd.append("--power-off-on-close")
        if bool(settings.get("no_power_on", False)):
            cmd.append("--no-power-on")

        sot = str(settings.get("screen_off_timeout", "")).strip()
        if sot:
            cmd.append(f"--screen-off-timeout={sot}")

        if bool(settings.get("no_clipboard_autosync", False)):
            cmd.append("--no-clipboard-autosync")
        if bool(settings.get("legacy_paste", False)):
            cmd.append("--legacy-paste")

        smod = str(settings.get("shortcut_mod", "Auto (lalt,lsuper)")).strip()
        if smod and not smod.startswith("Auto"):
            cmd.append(f"--shortcut-mod={smod}")

    if bool(settings.get("no_window", False)):
        cmd.append("--no-window")
    else:
        if bool(settings.get("always_on_top", False)):
            cmd.append("--always-on-top")
        if bool(settings.get("window_borderless", False)):
            cmd.append("--window-borderless")
        if bool(settings.get("fullscreen", False)):
            cmd.append("--fullscreen")
        if bool(settings.get("disable_screensaver", False)):
            cmd.append("--disable-screensaver")

        custom_title = str(settings.get("window_title", "")).strip()
        title_to_use = custom_title or default_window_title
        if title_to_use:
            cmd.append(f"--window-title={title_to_use}")

        for key, flag in (
            ("window_x", "--window-x"),
            ("window_y", "--window-y"),
            ("window_width", "--window-width"),
            ("window_height", "--window-height"),
        ):
            val = str(settings.get(key, "")).strip()
            if val:
                cmd.append(f"{flag}={val}")

        rdriver = str(settings.get("render_driver", "auto")).lower()
        if rdriver and rdriver != "auto":
            cmd.append(f"--render-driver={rdriver}")

    if bool(settings.get("record_enabled", False)):
        target_path = resolved_record_path or generate_recording_path(
            str(settings.get("record_dir", "")),
            device_label,
            settings,
        )
        if target_path:
            cmd.append(f"--record={target_path}")
        rec_fmt = str(settings.get("record_format", "Auto")).lower()
        if rec_fmt and rec_fmt != "auto":
            cmd.append(f"--record-format={rec_fmt}")
        rec_ori = str(settings.get("record_orientation", "0 (Natural)"))
        if rec_ori != "0 (Natural)":
            cmd.append(f"--record-orientation={rec_ori}")

    tl = str(settings.get("time_limit", "")).strip()
    if tl:
        cmd.append(f"--time-limit={tl}")

    if bool(settings.get("no_playback", False)):
        cmd.append("--no-playback")
    else:
        if bool(settings.get("no_video_playback", False)):
            cmd.append("--no-video-playback")
        if bool(settings.get("no_audio_playback", False)):
            cmd.append("--no-audio-playback")

    push_target = str(settings.get("push_target", "")).strip()
    if push_target:
        cmd.append(f"--push-target={push_target}")
    port_range = str(settings.get("port_range", "")).strip()
    if port_range:
        cmd.append(f"--port={port_range}")
    if bool(settings.get("force_adb_forward", False)):
        cmd.append("--force-adb-forward")
    if bool(settings.get("kill_adb_on_close", False)):
        cmd.append("--kill-adb-on-close")

    pause_on_exit = str(settings.get("pause_on_exit", "false")).lower()
    if pause_on_exit in ("true", "if-error"):
        cmd.append(f"--pause-on-exit={pause_on_exit}")

    verbosity = str(settings.get("verbosity", "info")).lower()
    if verbosity and verbosity != "info":
        cmd.append(f"--verbosity={verbosity}")

    extra = str(settings.get("extra_flags", "")).strip()
    if extra:
        try:
            cmd.extend(shlex.split(extra))
        except ValueError:
            pass

    return cmd


class ScrcpyRunner:
    def __init__(self, log_queue: queue.Queue[str]) -> None:
        self.log_queue = log_queue
        self.scrcpy_path: Optional[str] = None
        self.adb_path: Optional[str] = None
        self._sessions: dict[str, ScrcpySession] = {}
        self._lock = threading.Lock()

    def set_binaries(self, scrcpy_path: Optional[str], adb_path: Optional[str]) -> None:
        self.scrcpy_path = scrcpy_path
        self.adb_path = adb_path

    def log(self, source: str, message: str) -> None:
        clean = message.rstrip()
        if clean:
            self.log_queue.put(f"[{_timestamp()}] [{source}] {clean}")

    def _subprocess_env_and_cwd(
        self, executable_path: Optional[str] = None
    ) -> tuple[dict[str, str], Optional[str]]:
        env = os.environ.copy()
        if self.adb_path:
            env["ADB"] = self.adb_path

        bin_dir: Optional[Path] = None
        for candidate in (executable_path, self.scrcpy_path, self.adb_path):
            if candidate:
                parent = Path(candidate).resolve().parent
                if parent.is_dir():
                    bin_dir = parent
                    break

        if self.scrcpy_path:
            server_path = Path(self.scrcpy_path).resolve().parent / "scrcpy-server"
            if server_path.is_file():
                env["SCRCPY_SERVER_PATH"] = str(server_path)

        if bin_dir is not None:
            existing_path = env.get("PATH", "")
            env["PATH"] = f"{bin_dir}{os.pathsep}{existing_path}" if existing_path else str(bin_dir)
            return env, str(bin_dir)
        return env, None

    def _run_capture_async(
        self,
        args: list[str],
        source: str,
        callback: Callable[[int, str, str], None],
        timeout: int = 25,
    ) -> None:
        def worker() -> None:
            self.log(source, f"$ {format_command_for_display(args)}")
            try:
                env, cwd = self._subprocess_env_and_cwd(args[0] if args else None)
                proc = subprocess.Popen(
                    args,
                    stdout=subprocess.PIPE,
                    stderr=subprocess.PIPE,
                    text=True,
                    encoding="utf-8",
                    errors="replace",
                    cwd=cwd,
                    env=env,
                    creationflags=_subprocess_creation_flags(),
                )
                stdout, stderr = proc.communicate(timeout=timeout)
                rc = proc.returncode or 0
                for line in stdout.splitlines():
                    if line.strip():
                        self.log(source, line)
                for line in stderr.splitlines():
                    if line.strip():
                        self.log(source, f"STDERR: {line}")
                callback(rc, stdout, stderr)
            except subprocess.TimeoutExpired:
                self.log(source, f"Command timed out after {timeout}s.")
                callback(-1, "", f"Command timed out after {timeout}s.")
            except OSError as exc:
                self.log(source, f"Execution error: {exc}")
                callback(-1, "", str(exc))

        threading.Thread(target=worker, daemon=True).start()

    def list_devices(
        self,
        on_complete: Callable[[list[DeviceInfo], Optional[str]], None],
    ) -> None:
        if not self.adb_path:
            on_complete([], "adb.exe not found. Configure the scrcpy folder path.")
            return

        def handle(rc: int, stdout: str, stderr: str) -> None:
            if rc != 0:
                on_complete([], stderr.strip() or f"adb exited with code {rc}")
                return
            all_devices = parse_adb_devices(stdout)
            offline_wireless = [
                d.serial for d in all_devices if d.is_wireless and d.state.lower() == "offline"
            ]
            if offline_wireless and self.adb_path:
                self._prune_offline_wireless(offline_wireless)
            visible = [d for d in all_devices if d.state.lower() != "offline"]
            on_complete(visible, None)

        self._run_capture_async([self.adb_path, "devices", "-l"], "ADB", handle)

    def _prune_offline_wireless(self, serials: list[str]) -> None:
        if not self.adb_path:
            return
        adb_exe = self.adb_path

        def worker() -> None:
            env, cwd = self._subprocess_env_and_cwd(adb_exe)
            for serial in serials:
                try:
                    proc = subprocess.Popen(
                        [adb_exe, "disconnect", serial],
                        stdout=subprocess.PIPE,
                        stderr=subprocess.PIPE,
                        text=True,
                        encoding="utf-8",
                        errors="replace",
                        cwd=cwd,
                        env=env,
                        creationflags=_subprocess_creation_flags(),
                    )
                    proc.communicate(timeout=5)
                except (OSError, subprocess.TimeoutExpired):
                    pass

        threading.Thread(target=worker, daemon=True).start()

    def switch_usb_to_tcpip(
        self,
        serial: Optional[str],
        port: int,
        on_complete: Callable[[bool, str, Optional[str]], None],
    ) -> None:
        if not self.adb_path:
            on_complete(False, "adb.exe not found.", None)
            return

        def worker() -> None:
            base = [self.adb_path]
            if serial:
                base.extend(["-s", serial])

            tcpip_cmd = [*base, "tcpip", str(port)]
            self.log("ADB", f"$ {format_command_for_display(tcpip_cmd)}")
            try:
                env, cwd = self._subprocess_env_and_cwd(self.adb_path)
                proc = subprocess.Popen(
                    tcpip_cmd,
                    stdout=subprocess.PIPE,
                    stderr=subprocess.PIPE,
                    text=True,
                    encoding="utf-8",
                    errors="replace",
                    cwd=cwd,
                    env=env,
                    creationflags=_subprocess_creation_flags(),
                )
                stdout, stderr = proc.communicate(timeout=15)
                combined = (stdout + "\n" + stderr).strip()
                if combined:
                    for line in combined.splitlines():
                        self.log("ADB", line)
                if proc.returncode != 0:
                    on_complete(False, combined or "Failed to enable TCP/IP mode.", None)
                    return

                detected_ip: Optional[str] = None
                ip_cmd = [*base, "shell", "ip", "route"]
                ip_proc = subprocess.Popen(
                    ip_cmd,
                    stdout=subprocess.PIPE,
                    stderr=subprocess.PIPE,
                    text=True,
                    encoding="utf-8",
                    errors="replace",
                    cwd=cwd,
                    env=env,
                    creationflags=_subprocess_creation_flags(),
                )
                ip_out, _ = ip_proc.communicate(timeout=10)
                ip_addr = extract_device_wifi_ip(ip_out)
                if ip_addr:
                    detected_ip = f"{ip_addr}:{port}"
                    self.log("ADB", f"Detected device Wi-Fi endpoint: {detected_ip}")

                on_complete(True, combined or f"Restarting in TCP mode port: {port}", detected_ip)
            except (OSError, subprocess.TimeoutExpired) as exc:
                self.log("ADB", f"TCP/IP switch error: {exc}")
                on_complete(False, str(exc), None)

        threading.Thread(target=worker, daemon=True).start()

    def switch_to_usb(
        self,
        serial: Optional[str],
        on_complete: Callable[[bool, str], None],
    ) -> None:
        if not self.adb_path:
            on_complete(False, "adb.exe not found.")
            return

        args = [self.adb_path]
        if serial:
            args.extend(["-s", serial])
        args.append("usb")

        def handle(rc: int, stdout: str, stderr: str) -> None:
            msg = (stdout + "\n" + stderr).strip()
            lowered = msg.lower()
            ok = rc == 0 and "error:" not in lowered and "failed" not in lowered
            on_complete(ok, msg or ("Restarting in USB mode" if ok else "Failed to switch to USB mode."))

        self._run_capture_async(args, "ADB", handle)

    def connect_wifi(
        self,
        address: str,
        on_complete: Callable[[bool, str], None],
    ) -> None:
        if not self.adb_path:
            on_complete(False, "adb.exe not found.")
            return

        target = normalize_adb_address(address, default_port=5555)
        if not target:
            on_complete(False, "Enter an IP:Port (e.g. 192.168.1.42:5555).")
            return

        def handle(rc: int, stdout: str, stderr: str) -> None:
            msg = (stdout + "\n" + stderr).strip()
            ok = _is_connect_success(rc, msg)
            on_complete(ok, msg or ("Connected" if ok else "Connection failed"))

        self._run_capture_async([self.adb_path, "connect", target], "ADB", handle)

    def pair_and_connect_wifi(
        self,
        pair_address: str,
        pair_code: str,
        connect_address: str,
        on_complete: Callable[[bool, bool, Optional[str], str], None],
    ) -> None:
        if not self.adb_path:
            on_complete(False, False, None, "adb.exe not found.")
            return

        pair_target, code = parse_pair_input(pair_address, pair_code)
        if not pair_target or ":" not in pair_target:
            on_complete(False, False, None, "Enter the Pair IP:Port (e.g. 192.168.1.42:37451).")
            return
        if not code:
            on_complete(False, False, None, "Enter the Wi-Fi pairing code shown on your device.")
            return

        connect_target = normalize_adb_address(connect_address, default_port=5555)

        def worker() -> None:
            env, cwd = self._subprocess_env_and_cwd(self.adb_path)

            def run_adb(args: list[str], timeout: int = 25) -> tuple[int, str]:
                cmd = [self.adb_path or "adb", *args]
                self.log("ADB", f"$ {format_command_for_display(cmd)}")
                proc = subprocess.Popen(
                    cmd,
                    stdout=subprocess.PIPE,
                    stderr=subprocess.PIPE,
                    text=True,
                    encoding="utf-8",
                    errors="replace",
                    cwd=cwd,
                    env=env,
                    creationflags=_subprocess_creation_flags(),
                )
                stdout, stderr = proc.communicate(timeout=timeout)
                rc = proc.returncode or 0
                for line in stdout.splitlines():
                    if line.strip():
                        self.log("ADB", line)
                for line in stderr.splitlines():
                    if line.strip():
                        self.log("ADB", f"STDERR: {line}")
                return rc, (stdout + "\n" + stderr).strip()

            try:
                pair_rc, pair_msg = run_adb(["pair", pair_target, code])
                if not _is_pair_success(pair_rc, pair_msg):
                    on_complete(False, False, None, pair_msg or "Pairing failed.")
                    return

                resolved_connect = connect_target
                if not resolved_connect:
                    mdns_rc, mdns_out = run_adb(["mdns", "services"], timeout=10)
                    if mdns_rc == 0:
                        mdns_connect, _ = parse_adb_mdns_services(mdns_out)
                        if mdns_connect:
                            resolved_connect = mdns_connect

                if not resolved_connect:
                    on_complete(
                        True,
                        False,
                        None,
                        f"{pair_msg or 'Paired successfully.'}\n\nEnter the Connect IP:Port under Wireless ADB and click Connect Wi-Fi.",
                    )
                    return

                time.sleep(0.35)
                conn_rc, conn_msg = run_adb(["connect", resolved_connect])
                conn_ok = _is_connect_success(conn_rc, conn_msg)
                combined_msg = f"{pair_msg}\n{conn_msg}".strip()
                on_complete(True, conn_ok, resolved_connect, combined_msg)
            except (OSError, subprocess.TimeoutExpired) as exc:
                self.log("ADB", f"Pair & Connect error: {exc}")
                on_complete(False, False, None, str(exc))

        threading.Thread(target=worker, daemon=True).start()

    def disconnect_wifi(
        self,
        address: str,
        on_complete: Callable[[bool, str], None],
    ) -> None:
        if not self.adb_path:
            on_complete(False, "adb.exe not found.")
            return
        args = [self.adb_path, "disconnect"]
        if address.strip():
            args.append(address.strip())

        def handle(rc: int, stdout: str, stderr: str) -> None:
            msg = (stdout + "\n" + stderr).strip()
            on_complete(rc == 0, msg or "Disconnected.")

        self._run_capture_async(args, "ADB", handle)

    def scan_device_encoders(
        self,
        serial: str,
        on_complete: Callable[[EncoderScanResult, Optional[str]], None],
    ) -> None:
        if not self.scrcpy_path:
            on_complete(EncoderScanResult(), "scrcpy.exe not found.")
            return
        if not serial:
            on_complete(EncoderScanResult(), "Select a connected device first.")
            return

        def handle(rc: int, stdout: str, stderr: str) -> None:
            parsed = parse_scrcpy_encoders(stdout + "\n" + stderr)
            total = sum(len(v) for v in parsed.video.values()) + sum(
                len(v) for v in parsed.audio.values()
            )
            if total == 0 and rc != 0:
                on_complete(parsed, stderr.strip() or f"Encoder scan failed (exit code {rc}).")
                return
            on_complete(parsed, None)

        self._run_capture_async([self.scrcpy_path, "-s", serial, "--list-encoders"], "ENCODER", handle)

    def scan_device_displays(
        self,
        serial: str,
        on_complete: Callable[[list[DisplayEntry], Optional[str]], None],
    ) -> None:
        if not self.scrcpy_path or not serial:
            on_complete([], "Configure scrcpy.exe and select a device first.")
            return

        def handle(rc: int, stdout: str, stderr: str) -> None:
            displays = parse_scrcpy_displays(stdout + "\n" + stderr)
            if not displays and rc != 0:
                on_complete([], stderr.strip() or f"Display scan failed (exit code {rc}).")
                return
            on_complete(displays, None)

        self._run_capture_async([self.scrcpy_path, "-s", serial, "--list-displays"], "DISPLAY", handle)

    def scan_device_cameras(
        self,
        serial: str,
        on_complete: Callable[[list[CameraEntry], Optional[str]], None],
    ) -> None:
        if not self.scrcpy_path or not serial:
            on_complete([], "Configure scrcpy.exe and select a device first.")
            return

        def handle(rc: int, stdout: str, stderr: str) -> None:
            cameras = parse_scrcpy_cameras(stdout + "\n" + stderr)
            if not cameras and rc != 0:
                on_complete([], stderr.strip() or f"Camera scan failed (exit code {rc}).")
                return
            on_complete(cameras, None)

        self._run_capture_async([self.scrcpy_path, "-s", serial, "--list-cameras"], "CAMERA", handle)

    def scan_device_apps(
        self,
        serial: str,
        on_complete: Callable[[list[AppEntry], Optional[str]], None],
    ) -> None:
        if not self.scrcpy_path or not serial:
            on_complete([], "Configure scrcpy.exe and select a device first.")
            return

        def handle(rc: int, stdout: str, stderr: str) -> None:
            apps = parse_scrcpy_apps(stdout + "\n" + stderr)
            if not apps and rc != 0:
                on_complete([], stderr.strip() or f"App scan failed (exit code {rc}).")
                return
            on_complete(apps, None)

        self._run_capture_async([self.scrcpy_path, "-s", serial, "--list-apps"], "APPS", handle)

    def launch_session(
        self,
        serial: Optional[str],
        device_label: str,
        settings: dict[str, Any],
        on_exit: Callable[[str, int], None],
    ) -> ScrcpySession:
        if not self.scrcpy_path:
            raise FileNotFoundError("scrcpy.exe path is not configured.")

        resolved_record_path: Optional[str] = None
        if bool(settings.get("record_enabled", False)) and not bool(settings.get("otg_mode", False)):
            record_dir = str(settings.get("record_dir", "")).strip()
            if record_dir:
                Path(record_dir).mkdir(parents=True, exist_ok=True)
                resolved_record_path = generate_recording_path(record_dir, device_label, settings)

        cmd = build_scrcpy_command(
            scrcpy_path=self.scrcpy_path,
            serial=serial,
            settings=settings,
            default_window_title=f"HUBscrcpy — {device_label}",
            resolved_record_path=resolved_record_path,
            device_label=device_label,
        )
        session_id = uuid.uuid4().hex[:8]
        self.log(f"SCRCPY:{session_id}", f"Launching: {format_command_for_display(cmd)}")
        if resolved_record_path:
            self.log(f"SCRCPY:{session_id}", f"Recording to: {resolved_record_path}")

        env, cwd = self._subprocess_env_and_cwd(self.scrcpy_path)

        proc = subprocess.Popen(
            cmd,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
            encoding="utf-8",
            errors="replace",
            cwd=cwd,
            env=env,
            creationflags=_subprocess_creation_flags(),
        )

        session = ScrcpySession(
            session_id=session_id,
            serial=serial or "USB-OTG",
            device_label=device_label,
            command=cmd,
            process=proc,
        )
        with self._lock:
            self._sessions[session_id] = session

        def stream_reader() -> None:
            try:
                if proc.stdout:
                    for line in proc.stdout:
                        if line.strip():
                            self.log(f"SCRCPY:{session_id}", line)
            finally:
                rc = proc.wait()
                self.log(f"SCRCPY:{session_id}", f"Session ended (exit code {rc}).")
                with self._lock:
                    self._sessions.pop(session_id, None)
                on_exit(session_id, rc)

        threading.Thread(target=stream_reader, daemon=True).start()
        return session

    def get_sessions(self) -> list[ScrcpySession]:
        with self._lock:
            return list(self._sessions.values())

    def stop_session(self, session_id: str) -> bool:
        with self._lock:
            session = self._sessions.get(session_id)
        if not session:
            return False

        self.log(f"SCRCPY:{session_id}", f"Stopping PID {session.pid}...")
        try:
            session.process.terminate()
            try:
                session.process.wait(timeout=3)
            except subprocess.TimeoutExpired:
                session.process.kill()
                self.log(f"SCRCPY:{session_id}", f"Force-killed PID {session.pid}.")
        except OSError as exc:
            self.log(f"SCRCPY:{session_id}", f"Stop error: {exc}")
        return True

    def stop_all_sessions(self) -> None:
        for session in self.get_sessions():
            self.stop_session(session.session_id)
