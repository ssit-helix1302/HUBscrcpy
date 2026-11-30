from __future__ import annotations

import json
from copy import deepcopy
from pathlib import Path
from typing import Any, Optional

from config import config_dir


def presets_path() -> Path:
    return config_dir() / "presets.json"

DEFAULT_SETTINGS: dict[str, Any] = {
    "disable_video": False,
    "video_source": "display",
    "max_size": "Original (0)",
    "custom_max_size": "",
    "max_fps": "60",
    "video_bit_rate": 8,
    "video_codec": "h264",
    "video_encoder": "Auto",
    "display_id": "Auto (Main)",
    "new_display_enabled": False,
    "new_display_spec": "",
    "start_app": "",
    "no_vd_destroy_content": False,
    "no_vd_system_decorations": False,
    "crop": "",
    "camera_id": "Auto",
    "camera_facing": "Auto",
    "camera_size": "",
    "camera_ar": "",
    "camera_fps": "",
    "camera_high_speed": False,
    "capture_orientation": "0 (Natural)",
    "lock_capture_orientation": False,
    "display_orientation": "0 (Natural)",
    "angle": "",
    "video_buffer": "",
    "print_fps": False,
    "no_downsize_on_error": False,
    "no_mipmaps": False,
    "enable_audio": True,
    "audio_codec": "opus",
    "audio_bit_rate": "128K",
    "audio_source": "output",
    "use_custom_audio_encoder": False,
    "audio_encoder": "Auto",
    "audio_dup": False,
    "audio_buffer": "",
    "audio_output_buffer": "",
    "require_audio": False,
    "no_control": False,
    "otg_mode": False,
    "keyboard_mode": "sdk",
    "prefer_text": False,
    "raw_key_events": False,
    "no_key_repeat": False,
    "mouse_mode": "sdk",
    "mouse_bind": "",
    "no_mouse_hover": False,
    "gamepad_mode": "disabled",
    "stay_awake": True,
    "turn_screen_off": False,
    "show_touches": False,
    "power_off_on_close": False,
    "no_power_on": False,
    "screen_off_timeout": "",
    "no_clipboard_autosync": False,
    "legacy_paste": False,
    "shortcut_mod": "Auto (lalt,lsuper)",
    "always_on_top": False,
    "window_borderless": False,
    "fullscreen": False,
    "disable_screensaver": False,
    "no_window": False,
    "window_title": "",
    "window_x": "",
    "window_y": "",
    "window_width": "",
    "window_height": "",
    "render_driver": "auto",
    "record_enabled": False,
    "record_dir": "",
    "record_format": "Auto",
    "record_orientation": "0 (Natural)",
    "time_limit": "",
    "no_playback": False,
    "no_video_playback": False,
    "no_audio_playback": False,
    "push_target": "",
    "port_range": "",
    "force_adb_forward": False,
    "kill_adb_on_close": False,
    "pause_on_exit": "false",
    "verbosity": "info",
    "extra_flags": "",
}

BUILTIN_PRESETS: dict[str, dict[str, Any]] = {
    "Balanced (8M, 60fps)": {
        **DEFAULT_SETTINGS,
        "max_size": "Original (0)",
        "max_fps": "60",
        "video_bit_rate": 8,
        "video_codec": "h264",
        "enable_audio": True,
        "audio_codec": "opus",
        "audio_bit_rate": "128K",
        "audio_source": "output",
        "stay_awake": True,
    },
    "Low Latency Gaming (12M, 120fps, 1280p, UHID)": {
        **DEFAULT_SETTINGS,
        "max_size": "1280",
        "max_fps": "120",
        "video_bit_rate": 12,
        "video_codec": "h264",
        "enable_audio": True,
        "audio_codec": "opus",
        "audio_bit_rate": "128K",
        "audio_source": "output",
        "keyboard_mode": "uhid",
        "mouse_mode": "uhid",
        "gamepad_mode": "uhid",
        "stay_awake": True,
        "turn_screen_off": True,
        "disable_screensaver": True,
    },
    "Wi-Fi Saver (2M, 30fps, 1024p)": {
        **DEFAULT_SETTINGS,
        "max_size": "1024",
        "max_fps": "30",
        "video_bit_rate": 2,
        "video_codec": "h265",
        "enable_audio": True,
        "audio_codec": "opus",
        "audio_bit_rate": "64K",
        "audio_source": "output",
        "video_buffer": "50",
        "stay_awake": True,
    },
    "Read-Only Presentation (--no-control, 10M, 60fps)": {
        **DEFAULT_SETTINGS,
        "max_size": "1920",
        "max_fps": "60",
        "video_bit_rate": 10,
        "video_codec": "h264",
        "no_control": True,
        "stay_awake": False,
        "enable_audio": True,
        "audio_codec": "opus",
        "audio_bit_rate": "128K",
        "audio_source": "output",
        "disable_screensaver": True,
    },
    "Virtual Display App (1920x1080, --new-display)": {
        **DEFAULT_SETTINGS,
        "max_size": "Original (0)",
        "max_fps": "60",
        "video_bit_rate": 10,
        "video_codec": "h264",
        "new_display_enabled": True,
        "new_display_spec": "1920x1080/240",
        "enable_audio": True,
        "audio_codec": "opus",
        "audio_bit_rate": "128K",
        "audio_source": "output",
        "stay_awake": True,
    },
    "Phone as Webcam (--video-source=camera, 1080p)": {
        **DEFAULT_SETTINGS,
        "video_source": "camera",
        "camera_facing": "front",
        "camera_size": "1920x1080",
        "camera_fps": "30",
        "max_fps": "Unlimited",
        "video_bit_rate": 8,
        "video_codec": "h264",
        "no_control": True,
        "stay_awake": False,
        "enable_audio": True,
        "audio_source": "mic",
        "audio_codec": "opus",
        "audio_bit_rate": "128K",
    },
}


def normalize_settings(raw: dict[str, Any]) -> dict[str, Any]:
    merged = deepcopy(DEFAULT_SETTINGS)
    if not isinstance(raw, dict):
        return merged

    migrated = dict(raw)
    if "orientation" in migrated and "capture_orientation" not in migrated:
        migrated["capture_orientation"] = migrated["orientation"]
    if "lock_video_orientation" in migrated and "lock_capture_orientation" not in migrated:
        migrated["lock_capture_orientation"] = migrated["lock_video_orientation"]
    if "record_path" in migrated and "record_dir" not in migrated:
        old_path = str(migrated["record_path"]).strip()
        if old_path:
            migrated["record_dir"] = str(Path(old_path).parent)

    for key, default_val in DEFAULT_SETTINGS.items():
        if key not in migrated:
            continue
        val = migrated[key]
        if isinstance(default_val, bool):
            merged[key] = bool(val)
        elif isinstance(default_val, int):
            try:
                merged[key] = max(1, min(50, int(val)))
            except (TypeError, ValueError):
                merged[key] = default_val
        else:
            merged[key] = str(val)
    return merged


class PresetManager:
    def __init__(self, presets_file: Optional[Path] = None) -> None:
        self.presets_file = presets_file if presets_file is not None else presets_path()
        self._presets: dict[str, dict[str, Any]] = {}
        self.load()

    def load(self) -> dict[str, dict[str, Any]]:
        self._presets = {
            name: normalize_settings(cfg)
            for name, cfg in BUILTIN_PRESETS.items()
        }
        if self.presets_file.exists():
            try:
                raw = json.loads(self.presets_file.read_text(encoding="utf-8"))
                if isinstance(raw, dict):
                    for name, cfg in raw.items():
                        if (
                            isinstance(name, str)
                            and name.strip()
                            and isinstance(cfg, dict)
                            and name.strip() not in BUILTIN_PRESETS
                        ):
                            self._presets[name.strip()] = normalize_settings(cfg)
            except (OSError, json.JSONDecodeError):
                pass
        else:
            self.save_to_disk()
        return self._presets

    def save_to_disk(self) -> None:
        self.presets_file.parent.mkdir(parents=True, exist_ok=True)
        self.presets_file.write_text(
            json.dumps(self._presets, indent=2, ensure_ascii=False),
            encoding="utf-8",
        )

    def names(self) -> list[str]:
        builtin_order = [n for n in BUILTIN_PRESETS if n in self._presets]
        custom_names = sorted(n for n in self._presets if n not in BUILTIN_PRESETS)
        return builtin_order + custom_names

    def is_builtin(self, name: str) -> bool:
        return name in BUILTIN_PRESETS

    def get(self, name: str) -> dict[str, Any]:
        if name in self._presets:
            return deepcopy(self._presets[name])
        return deepcopy(DEFAULT_SETTINGS)

    def save_preset(self, name: str, settings: dict[str, Any]) -> str:
        clean_name = name.strip()
        if not clean_name:
            raise ValueError("Preset name cannot be empty.")
        self._presets[clean_name] = normalize_settings(settings)
        self.save_to_disk()
        return clean_name

    def delete_preset(self, name: str) -> bool:
        if name not in self._presets or self.is_builtin(name):
            return False
        del self._presets[name]
        self.save_to_disk()
        return True
