from __future__ import annotations

import queue
import sys
import tkinter as tk
from datetime import datetime
from pathlib import Path
from tkinter import filedialog, messagebox
from typing import Any, Optional

import customtkinter as ctk

from config import (
    AppConfig,
    default_recordings_dir,
    get_resource_path,
    load_config,
    migrate_legacy_data,
    resolve_binaries,
    save_config,
)
from presets import DEFAULT_SETTINGS, PresetManager
from scrcpy_runner import (
    AppEntry,
    CameraEntry,
    DeviceInfo,
    DisplayEntry,
    EncoderScanResult,
    ScrcpyRunner,
    build_scrcpy_command,
    format_command_for_display,
    generate_recording_path,
    normalize_adb_address,
    parse_pair_input,
    validate_settings,
)

# Explicit light/dark palettes prevent CustomTkinter scrollable frames from retaining stale dark boxes
WINDOW_BG = ("#F1F5F9", "#13161C")
SURFACE_BG = ("#FFFFFF", "#1B1F27")
TAB_BG = ("#F8FAFC", "#1B1F27")
SUBTLE_BG = ("#E2E8F0", "#232833")
BANNER_BG = ("#EFF6FF", "#222938")
TEXT_PRIMARY = ("#0F172A", "#F1F5F9")
TEXT_MUTED = ("#475569", "#94A3B8")
ACCENT_TEXT = ("#1D4ED8", "#60A5FA")
BTN_SECONDARY_BG = ("#E2E8F0", "#262D3A")
BTN_SECONDARY_HOVER = ("#CBD5E1", "#334155")
BTN_SECONDARY_TEXT = ("#0F172A", "#F1F5F9")
ENTRY_BG = ("#FFFFFF", "#0F131A")
ENTRY_BORDER = ("#CBD5E1", "#334155")
SCROLLBAR_COLOR = ("#CBD5E1", "#334155")
SCROLLBAR_HOVER = ("#94A3B8", "#475569")

RESOLUTION_OPTIONS = ["Original (0)", "2560", "1920", "1600", "1280", "1024", "800", "Custom"]
FPS_OPTIONS = ["Unlimited", "144", "120", "90", "60", "30", "24"]
VIDEO_CODEC_OPTIONS = ["h264", "h265", "av1"]
ORIENTATION_OPTIONS = ["0 (Natural)", "90", "180", "270", "flip0", "flip90", "flip180", "flip270"]
CAMERA_FACING_OPTIONS = ["Auto", "front", "back", "external"]

AUDIO_CODEC_OPTIONS = ["opus", "aac", "flac", "raw"]
AUDIO_BITRATE_OPTIONS = ["64K", "128K", "192K", "256K", "320K"]
AUDIO_SOURCE_OPTIONS = [
    "output",
    "playback",
    "mic",
    "mic-unprocessed",
    "mic-camcorder",
    "mic-voice-recognition",
    "mic-voice-communication",
    "voice-call",
    "voice-call-uplink",
    "voice-call-downlink",
    "voice-performance",
]

INPUT_MODE_OPTIONS = ["sdk", "uhid", "aoa", "disabled"]
GAMEPAD_MODE_OPTIONS = ["disabled", "uhid", "aoa"]
SHORTCUT_MOD_OPTIONS = [
    "Auto (lalt,lsuper)",
    "lalt",
    "ralt",
    "lctrl",
    "rctrl",
    "lsuper",
    "rsuper",
    "lctrl+lalt",
]

RENDER_DRIVER_OPTIONS = ["auto", "direct3d", "opengl", "opengles2", "software"]
RECORD_FORMAT_OPTIONS = ["Auto", "mp4", "mkv", "m4a", "mka", "opus", "aac", "flac", "wav"]
PAUSE_ON_EXIT_OPTIONS = ["false", "true", "if-error"]
VERBOSITY_OPTIONS = ["verbose", "debug", "info", "warn", "error"]


class HubScrcpyApp(ctk.CTk):
    def __init__(self) -> None:
        if sys.platform == "win32":
            try:
                import ctypes

                ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("HUBscrcpy.App")
            except Exception:
                pass

        super().__init__()

        migration_messages = migrate_legacy_data()

        self.config_data: AppConfig = load_config()
        self.preset_manager = PresetManager()
        self.log_queue: queue.Queue[str] = queue.Queue()
        self.runner = ScrcpyRunner(self.log_queue)

        for msg in migration_messages:
            self.runner.log("INIT", msg)

        initial_mode = self.config_data.appearance_mode if self.config_data.appearance_mode in ("Dark", "Light") else "Dark"
        ctk.set_appearance_mode(initial_mode)
        ctk.set_default_color_theme("blue")

        self.title("HUBscrcpy")
        self.geometry("1220x860")
        self.minsize(1020, 740)
        self.configure(fg_color=WINDOW_BG)
        self._apply_window_icon()
        # Re-apply after CTk's delayed default icon hook so the custom icon sticks on Windows
        self.after(250, self._apply_window_icon)

        self.devices: list[DeviceInfo] = []
        self.device_label_map: dict[str, DeviceInfo] = {}
        self._tcpip_active_serials: set[str] = set()
        self.scanned_encoders = EncoderScanResult()
        self.scanned_displays: list[DisplayEntry] = []
        self.scanned_cameras: list[CameraEntry] = []
        self.scanned_apps: list[AppEntry] = []
        self.console_visible: bool = self.config_data.console_open
        self._suppress_preview_update: bool = False
        self._preview_record_stamp: datetime = datetime.now()
        self._logged_bundled_notice: bool = False

        self._scroll_frames: list[tuple[ctk.CTkScrollableFrame, tuple[str, str]]] = []
        self._control_only_widgets: list[Any] = []
        self._video_widgets: list[Any] = []
        self._display_only_widgets: list[Any] = []
        self._camera_only_widgets: list[Any] = []
        self._window_only_widgets: list[Any] = []

        self._init_variables()
        self._build_layout()

        self._detect_and_apply_binaries()
        initial_preset = self.config_data.last_preset
        if initial_preset not in self.preset_manager.names():
            initial_preset = self.preset_manager.names()[0]
        self.preset_var.set(initial_preset)
        self._apply_preset(initial_preset)
        self._refresh_devices()

        self.after(100, self._poll_log_queue)
        self.after(1000, self._tick_sessions)
        self.protocol("WM_DELETE_WINDOW", self._on_close)

    def _apply_window_icon(self) -> None:
        if sys.platform != "win32":
            return
        icon_file = get_resource_path("assets/icon.ico")
        if not icon_file.is_file():
            return
        try:
            self.iconbitmap(str(icon_file))
        except tk.TclError:
            pass

    def _init_variables(self) -> None:
        self.device_var = tk.StringVar(value="No devices detected")
        self.ip_port_var = tk.StringVar(value="")
        self.pair_code_var = tk.StringVar(value="")
        self.preset_var = tk.StringVar(value="Balanced (8M, 60fps)")

        self.disable_video_var = tk.BooleanVar(value=DEFAULT_SETTINGS["disable_video"])
        self.video_source_var = tk.StringVar(value=DEFAULT_SETTINGS["video_source"])
        self.max_size_var = tk.StringVar(value=DEFAULT_SETTINGS["max_size"])
        self.custom_max_size_var = tk.StringVar(value=DEFAULT_SETTINGS["custom_max_size"])
        self.max_fps_var = tk.StringVar(value=DEFAULT_SETTINGS["max_fps"])
        self.video_bitrate_var = tk.IntVar(value=DEFAULT_SETTINGS["video_bit_rate"])
        self.video_bitrate_text_var = tk.StringVar(value=str(DEFAULT_SETTINGS["video_bit_rate"]))
        self.video_codec_var = tk.StringVar(value=DEFAULT_SETTINGS["video_codec"])
        self.video_encoder_var = tk.StringVar(value=DEFAULT_SETTINGS["video_encoder"])
        self.display_id_var = tk.StringVar(value=DEFAULT_SETTINGS["display_id"])
        self.new_display_enabled_var = tk.BooleanVar(value=DEFAULT_SETTINGS["new_display_enabled"])
        self.new_display_spec_var = tk.StringVar(value=DEFAULT_SETTINGS["new_display_spec"])
        self.start_app_var = tk.StringVar(value=DEFAULT_SETTINGS["start_app"])
        self.no_vd_destroy_var = tk.BooleanVar(value=DEFAULT_SETTINGS["no_vd_destroy_content"])
        self.no_vd_decor_var = tk.BooleanVar(value=DEFAULT_SETTINGS["no_vd_system_decorations"])
        self.crop_var = tk.StringVar(value=DEFAULT_SETTINGS["crop"])

        self.camera_id_var = tk.StringVar(value=DEFAULT_SETTINGS["camera_id"])
        self.camera_facing_var = tk.StringVar(value=DEFAULT_SETTINGS["camera_facing"])
        self.camera_size_var = tk.StringVar(value=DEFAULT_SETTINGS["camera_size"])
        self.camera_ar_var = tk.StringVar(value=DEFAULT_SETTINGS["camera_ar"])
        self.camera_fps_var = tk.StringVar(value=DEFAULT_SETTINGS["camera_fps"])
        self.camera_high_speed_var = tk.BooleanVar(value=DEFAULT_SETTINGS["camera_high_speed"])

        self.capture_ori_var = tk.StringVar(value=DEFAULT_SETTINGS["capture_orientation"])
        self.lock_capture_ori_var = tk.BooleanVar(value=DEFAULT_SETTINGS["lock_capture_orientation"])
        self.display_ori_var = tk.StringVar(value=DEFAULT_SETTINGS["display_orientation"])
        self.angle_var = tk.StringVar(value=DEFAULT_SETTINGS["angle"])
        self.video_buffer_var = tk.StringVar(value=DEFAULT_SETTINGS["video_buffer"])
        self.print_fps_var = tk.BooleanVar(value=DEFAULT_SETTINGS["print_fps"])
        self.no_downsize_var = tk.BooleanVar(value=DEFAULT_SETTINGS["no_downsize_on_error"])
        self.no_mipmaps_var = tk.BooleanVar(value=DEFAULT_SETTINGS["no_mipmaps"])

        self.enable_audio_var = tk.BooleanVar(value=DEFAULT_SETTINGS["enable_audio"])
        self.audio_codec_var = tk.StringVar(value=DEFAULT_SETTINGS["audio_codec"])
        self.audio_bitrate_var = tk.StringVar(value=DEFAULT_SETTINGS["audio_bit_rate"])
        self.audio_source_var = tk.StringVar(value=DEFAULT_SETTINGS["audio_source"])
        self.use_custom_audio_encoder_var = tk.BooleanVar(
            value=DEFAULT_SETTINGS["use_custom_audio_encoder"]
        )
        self.audio_encoder_var = tk.StringVar(value=DEFAULT_SETTINGS["audio_encoder"])
        self.audio_dup_var = tk.BooleanVar(value=DEFAULT_SETTINGS["audio_dup"])
        self.audio_buffer_var = tk.StringVar(value=DEFAULT_SETTINGS["audio_buffer"])
        self.audio_output_buffer_var = tk.StringVar(value=DEFAULT_SETTINGS["audio_output_buffer"])
        self.require_audio_var = tk.BooleanVar(value=DEFAULT_SETTINGS["require_audio"])

        self.no_control_var = tk.BooleanVar(value=DEFAULT_SETTINGS["no_control"])
        self.otg_mode_var = tk.BooleanVar(value=DEFAULT_SETTINGS["otg_mode"])
        self.keyboard_mode_var = tk.StringVar(value=DEFAULT_SETTINGS["keyboard_mode"])
        self.prefer_text_var = tk.BooleanVar(value=DEFAULT_SETTINGS["prefer_text"])
        self.raw_key_events_var = tk.BooleanVar(value=DEFAULT_SETTINGS["raw_key_events"])
        self.no_key_repeat_var = tk.BooleanVar(value=DEFAULT_SETTINGS["no_key_repeat"])
        self.mouse_mode_var = tk.StringVar(value=DEFAULT_SETTINGS["mouse_mode"])
        self.mouse_bind_var = tk.StringVar(value=DEFAULT_SETTINGS["mouse_bind"])
        self.no_mouse_hover_var = tk.BooleanVar(value=DEFAULT_SETTINGS["no_mouse_hover"])
        self.gamepad_mode_var = tk.StringVar(value=DEFAULT_SETTINGS["gamepad_mode"])
        self.stay_awake_var = tk.BooleanVar(value=DEFAULT_SETTINGS["stay_awake"])
        self.turn_screen_off_var = tk.BooleanVar(value=DEFAULT_SETTINGS["turn_screen_off"])
        self.show_touches_var = tk.BooleanVar(value=DEFAULT_SETTINGS["show_touches"])
        self.power_off_on_close_var = tk.BooleanVar(value=DEFAULT_SETTINGS["power_off_on_close"])
        self.no_power_on_var = tk.BooleanVar(value=DEFAULT_SETTINGS["no_power_on"])
        self.screen_off_timeout_var = tk.StringVar(value=DEFAULT_SETTINGS["screen_off_timeout"])
        self.no_clipboard_autosync_var = tk.BooleanVar(
            value=DEFAULT_SETTINGS["no_clipboard_autosync"]
        )
        self.legacy_paste_var = tk.BooleanVar(value=DEFAULT_SETTINGS["legacy_paste"])
        self.shortcut_mod_var = tk.StringVar(value=DEFAULT_SETTINGS["shortcut_mod"])

        self.always_on_top_var = tk.BooleanVar(value=DEFAULT_SETTINGS["always_on_top"])
        self.window_borderless_var = tk.BooleanVar(value=DEFAULT_SETTINGS["window_borderless"])
        self.fullscreen_var = tk.BooleanVar(value=DEFAULT_SETTINGS["fullscreen"])
        self.disable_screensaver_var = tk.BooleanVar(value=DEFAULT_SETTINGS["disable_screensaver"])
        self.no_window_var = tk.BooleanVar(value=DEFAULT_SETTINGS["no_window"])
        self.window_title_var = tk.StringVar(value=DEFAULT_SETTINGS["window_title"])
        self.window_x_var = tk.StringVar(value=DEFAULT_SETTINGS["window_x"])
        self.window_y_var = tk.StringVar(value=DEFAULT_SETTINGS["window_y"])
        self.window_width_var = tk.StringVar(value=DEFAULT_SETTINGS["window_width"])
        self.window_height_var = tk.StringVar(value=DEFAULT_SETTINGS["window_height"])
        self.render_driver_var = tk.StringVar(value=DEFAULT_SETTINGS["render_driver"])
        self.record_enabled_var = tk.BooleanVar(value=DEFAULT_SETTINGS["record_enabled"])
        self.record_dir_var = tk.StringVar(
            value=self.config_data.record_dir or default_recordings_dir()
        )
        self.record_format_var = tk.StringVar(value=DEFAULT_SETTINGS["record_format"])
        self.record_ori_var = tk.StringVar(value=DEFAULT_SETTINGS["record_orientation"])
        self.time_limit_var = tk.StringVar(value=DEFAULT_SETTINGS["time_limit"])
        self.no_playback_var = tk.BooleanVar(value=DEFAULT_SETTINGS["no_playback"])
        self.no_video_playback_var = tk.BooleanVar(value=DEFAULT_SETTINGS["no_video_playback"])
        self.no_audio_playback_var = tk.BooleanVar(value=DEFAULT_SETTINGS["no_audio_playback"])

        self.push_target_var = tk.StringVar(value=DEFAULT_SETTINGS["push_target"])
        self.port_range_var = tk.StringVar(value=DEFAULT_SETTINGS["port_range"])
        self.force_adb_forward_var = tk.BooleanVar(value=DEFAULT_SETTINGS["force_adb_forward"])
        self.kill_adb_on_close_var = tk.BooleanVar(value=DEFAULT_SETTINGS["kill_adb_on_close"])
        self.pause_on_exit_var = tk.StringVar(value=DEFAULT_SETTINGS["pause_on_exit"])
        self.verbosity_var = tk.StringVar(value=DEFAULT_SETTINGS["verbosity"])
        self.extra_flags_var = tk.StringVar(value=DEFAULT_SETTINGS["extra_flags"])

        for var in (
            self.device_var,
            self.disable_video_var,
            self.video_source_var,
            self.max_size_var,
            self.custom_max_size_var,
            self.max_fps_var,
            self.video_bitrate_var,
            self.video_codec_var,
            self.video_encoder_var,
            self.display_id_var,
            self.new_display_enabled_var,
            self.new_display_spec_var,
            self.start_app_var,
            self.no_vd_destroy_var,
            self.no_vd_decor_var,
            self.crop_var,
            self.camera_id_var,
            self.camera_facing_var,
            self.camera_size_var,
            self.camera_ar_var,
            self.camera_fps_var,
            self.camera_high_speed_var,
            self.capture_ori_var,
            self.lock_capture_ori_var,
            self.display_ori_var,
            self.angle_var,
            self.video_buffer_var,
            self.print_fps_var,
            self.no_downsize_var,
            self.no_mipmaps_var,
            self.enable_audio_var,
            self.audio_codec_var,
            self.audio_bitrate_var,
            self.audio_source_var,
            self.use_custom_audio_encoder_var,
            self.audio_encoder_var,
            self.audio_dup_var,
            self.audio_buffer_var,
            self.audio_output_buffer_var,
            self.require_audio_var,
            self.no_control_var,
            self.otg_mode_var,
            self.keyboard_mode_var,
            self.prefer_text_var,
            self.raw_key_events_var,
            self.no_key_repeat_var,
            self.mouse_mode_var,
            self.mouse_bind_var,
            self.no_mouse_hover_var,
            self.gamepad_mode_var,
            self.stay_awake_var,
            self.turn_screen_off_var,
            self.show_touches_var,
            self.power_off_on_close_var,
            self.no_power_on_var,
            self.screen_off_timeout_var,
            self.no_clipboard_autosync_var,
            self.legacy_paste_var,
            self.shortcut_mod_var,
            self.always_on_top_var,
            self.window_borderless_var,
            self.fullscreen_var,
            self.disable_screensaver_var,
            self.no_window_var,
            self.window_title_var,
            self.window_x_var,
            self.window_y_var,
            self.window_width_var,
            self.window_height_var,
            self.render_driver_var,
            self.record_enabled_var,
            self.record_dir_var,
            self.record_format_var,
            self.record_ori_var,
            self.time_limit_var,
            self.no_playback_var,
            self.no_video_playback_var,
            self.no_audio_playback_var,
            self.push_target_var,
            self.port_range_var,
            self.force_adb_forward_var,
            self.kill_adb_on_close_var,
            self.pause_on_exit_var,
            self.verbosity_var,
            self.extra_flags_var,
        ):
            var.trace_add("write", lambda *_: self._update_cli_preview())

    def _build_layout(self) -> None:
        self.grid_columnconfigure(0, weight=1)
        self.grid_rowconfigure(2, weight=1)

        self._build_settings_header()
        self._build_device_bar()
        self._build_center_workspace()
        self._build_bottom_action_bar()
        self._build_console_drawer()

    def _label(self, parent: Any, text: str, **kwargs: Any) -> ctk.CTkLabel:
        kwargs.setdefault("text_color", TEXT_PRIMARY)
        kwargs.setdefault("anchor", "w")
        return ctk.CTkLabel(parent, text=text, **kwargs)

    def _entry(self, parent: Any, **kwargs: Any) -> ctk.CTkEntry:
        kwargs.setdefault("fg_color", ENTRY_BG)
        kwargs.setdefault("border_color", ENTRY_BORDER)
        kwargs.setdefault("text_color", TEXT_PRIMARY)
        return ctk.CTkEntry(parent, **kwargs)

    def _checkbox(self, parent: Any, text: str, variable: tk.BooleanVar, **kwargs: Any) -> ctk.CTkCheckBox:
        kwargs.setdefault("text_color", TEXT_PRIMARY)
        return ctk.CTkCheckBox(parent, text=text, variable=variable, **kwargs)

    def _switch(self, parent: Any, text: str, variable: tk.BooleanVar, **kwargs: Any) -> ctk.CTkSwitch:
        kwargs.setdefault("text_color", TEXT_PRIMARY)
        return ctk.CTkSwitch(parent, text=text, variable=variable, **kwargs)

    def _secondary_btn(self, parent: Any, text: str, command: Any, **kwargs: Any) -> ctk.CTkButton:
        kwargs.setdefault("fg_color", BTN_SECONDARY_BG)
        kwargs.setdefault("hover_color", BTN_SECONDARY_HOVER)
        kwargs.setdefault("text_color", BTN_SECONDARY_TEXT)
        return ctk.CTkButton(parent, text=text, command=command, **kwargs)

    def _build_settings_header(self) -> None:
        header = ctk.CTkFrame(self, corner_radius=0, height=54, fg_color=SURFACE_BG)
        header.grid(row=0, column=0, sticky="ew")
        header.grid_columnconfigure(1, weight=1)

        self._label(
            header,
            "HUBscrcpy",
            font=ctk.CTkFont(size=18, weight="bold"),
        ).grid(row=0, column=0, padx=(18, 12), pady=12, sticky="w")

        self.binary_status_label = self._label(
            header,
            "",
            font=ctk.CTkFont(family="Consolas", size=12),
            text_color=TEXT_MUTED,
        )
        self.binary_status_label.grid(row=0, column=1, padx=8, pady=12, sticky="ew")

        self.browse_folder_btn = self._secondary_btn(
            header,
            "Browse scrcpy Folder",
            self._browse_scrcpy_folder,
            width=155,
            height=32,
        )
        self.browse_folder_btn.grid(row=0, column=2, padx=(8, 8), pady=10)

        self.theme_switch = ctk.CTkSegmentedButton(
            header,
            values=["Dark", "Light"],
            width=110,
            height=32,
            command=self._on_theme_change,
        )
        self.theme_switch.set(self.config_data.appearance_mode or "Dark")
        self.theme_switch.grid(row=0, column=3, padx=(0, 18), pady=10)

    def _build_device_bar(self) -> None:
        bar = ctk.CTkFrame(self, corner_radius=10, fg_color=SURFACE_BG)
        bar.grid(row=1, column=0, padx=16, pady=(10, 6), sticky="ew")
        bar.grid_columnconfigure(1, weight=1)

        self._label(
            bar,
            "Target Device",
            font=ctk.CTkFont(size=13, weight="bold"),
        ).grid(row=0, column=0, padx=(14, 8), pady=(10, 5), sticky="w")

        self.device_menu = ctk.CTkOptionMenu(
            bar,
            variable=self.device_var,
            values=["No devices detected"],
            dynamic_resizing=False,
            height=32,
            command=lambda _: self._on_device_selected(),
        )
        self.device_menu.grid(row=0, column=1, padx=6, pady=(10, 5), sticky="ew")

        self.tcpip_btn = self._secondary_btn(
            bar,
            "Switch to TCP/IP (5555)",
            self._toggle_tcpip_usb,
            width=165,
            height=32,
        )
        self.tcpip_btn.grid(row=0, column=2, padx=6, pady=(10, 5))

        self.refresh_devices_btn = ctk.CTkButton(
            bar,
            text="Refresh Devices",
            width=130,
            height=32,
            command=self._refresh_devices,
        )
        self.refresh_devices_btn.grid(row=0, column=3, padx=(6, 14), pady=(10, 5), sticky="e")

        self._label(
            bar,
            "Wireless ADB",
            font=ctk.CTkFont(size=13, weight="bold"),
        ).grid(row=1, column=0, padx=(14, 8), pady=(5, 10), sticky="w")

        wireless_inputs = ctk.CTkFrame(bar, fg_color="transparent")
        wireless_inputs.grid(row=1, column=1, padx=6, pady=(5, 10), sticky="ew")
        wireless_inputs.grid_columnconfigure(1, weight=3)
        wireless_inputs.grid_columnconfigure(3, weight=1)

        self._label(
            wireless_inputs,
            "IP Port:",
            font=ctk.CTkFont(size=12),
            text_color=TEXT_MUTED,
        ).grid(row=0, column=0, padx=(0, 6), sticky="w")

        self.ip_entry = self._entry(
            wireless_inputs,
            textvariable=self.ip_port_var,
            placeholder_text="192.168.1.42:5555",
            height=32,
            font=ctk.CTkFont(family="Consolas", size=12),
        )
        self.ip_entry.grid(row=0, column=1, padx=(0, 12), sticky="ew")
        self.ip_entry.bind("<Return>", lambda _event: self._connect_or_pair_wifi())

        self._label(
            wireless_inputs,
            "Pair Code:",
            font=ctk.CTkFont(size=12),
            text_color=TEXT_MUTED,
        ).grid(row=0, column=2, padx=(0, 6), sticky="w")

        self.pair_code_entry = self._entry(
            wireless_inputs,
            textvariable=self.pair_code_var,
            placeholder_text="Optional (e.g. 482910)",
            width=145,
            height=32,
            font=ctk.CTkFont(family="Consolas", size=12),
        )
        self.pair_code_entry.grid(row=0, column=3, sticky="ew")
        self.pair_code_entry.bind("<Return>", lambda _event: self._connect_or_pair_wifi())

        self.connect_wifi_btn = ctk.CTkButton(
            bar,
            text="Pair / Connect",
            width=165,
            height=32,
            command=self._connect_or_pair_wifi,
        )
        self.connect_wifi_btn.grid(row=1, column=2, padx=6, pady=(5, 10))

        self.disconnect_wifi_btn = self._secondary_btn(
            bar,
            "Disconnect",
            self._disconnect_wifi,
            width=130,
            height=32,
        )
        self.disconnect_wifi_btn.grid(row=1, column=3, padx=(6, 14), pady=(5, 10), sticky="e")

    def _build_center_workspace(self) -> None:
        workspace = ctk.CTkFrame(self, fg_color=WINDOW_BG)
        workspace.grid(row=2, column=0, padx=16, pady=4, sticky="nsew")
        workspace.grid_columnconfigure(0, weight=3)
        workspace.grid_columnconfigure(1, weight=1)
        workspace.grid_rowconfigure(0, weight=1)

        self.tabview = ctk.CTkTabview(
            workspace,
            corner_radius=10,
            fg_color=SURFACE_BG,
            segmented_button_fg_color=SUBTLE_BG,
            segmented_button_unselected_color=SUBTLE_BG,
            segmented_button_unselected_hover_color=BTN_SECONDARY_HOVER,
            text_color=TEXT_PRIMARY,
        )
        self.tabview.grid(row=0, column=0, padx=(0, 10), sticky="nsew")

        tab_video = self.tabview.add("Video & Camera")
        tab_audio = self.tabview.add("Audio")
        tab_input = self.tabview.add("Input & Control")
        tab_window = self.tabview.add("Window & Recording")
        tab_advanced = self.tabview.add("Connection & Advanced")

        self._build_video_tab(tab_video)
        self._build_audio_tab(tab_audio)
        self._build_input_tab(tab_input)
        self._build_window_tab(tab_window)
        self._build_advanced_tab(tab_advanced)

        sessions_panel = ctk.CTkFrame(workspace, corner_radius=10, fg_color=SURFACE_BG)
        sessions_panel.grid(row=0, column=1, sticky="nsew")
        sessions_panel.grid_columnconfigure(0, weight=1)
        sessions_panel.grid_rowconfigure(1, weight=1)

        header_row = ctk.CTkFrame(sessions_panel, fg_color=SURFACE_BG)
        header_row.grid(row=0, column=0, padx=12, pady=(12, 6), sticky="ew")
        header_row.grid_columnconfigure(0, weight=1)

        self.sessions_title = self._label(
            header_row,
            "Active Sessions (0)",
            font=ctk.CTkFont(size=14, weight="bold"),
        )
        self.sessions_title.grid(row=0, column=0, sticky="w")

        self.stop_all_btn = ctk.CTkButton(
            header_row,
            text="Stop All",
            width=76,
            height=28,
            fg_color="#B91C1C",
            hover_color="#991B1B",
            state="disabled",
            command=self._stop_all_sessions,
        )
        self.stop_all_btn.grid(row=0, column=1, sticky="e")

        self.sessions_scroll = ctk.CTkScrollableFrame(
            sessions_panel,
            fg_color=SURFACE_BG,
            scrollbar_button_color=SCROLLBAR_COLOR,
            scrollbar_button_hover_color=SCROLLBAR_HOVER,
        )
        self.sessions_scroll.grid(row=1, column=0, padx=8, pady=(0, 10), sticky="nsew")
        self.sessions_scroll.grid_columnconfigure(0, weight=1)
        self._scroll_frames.append((self.sessions_scroll, SURFACE_BG))

        self._render_sessions([])

    def _make_scroll_tab(self, parent: ctk.CTkFrame) -> ctk.CTkScrollableFrame:
        parent.configure(fg_color=SURFACE_BG)
        parent.grid_columnconfigure(0, weight=1)
        parent.grid_rowconfigure(0, weight=1)
        scroll = ctk.CTkScrollableFrame(
            parent,
            fg_color=TAB_BG,
            scrollbar_button_color=SCROLLBAR_COLOR,
            scrollbar_button_hover_color=SCROLLBAR_HOVER,
        )
        scroll.grid(row=0, column=0, padx=4, pady=4, sticky="nsew")
        scroll.grid_columnconfigure(1, weight=1)
        scroll.grid_columnconfigure(2, weight=1)
        self._scroll_frames.append((scroll, TAB_BG))
        return scroll

    def _section_label(self, parent: Any, row: int, text: str) -> None:
        self._label(
            parent,
            text,
            font=ctk.CTkFont(size=13, weight="bold"),
            text_color=ACCENT_TEXT,
        ).grid(row=row, column=0, columnspan=3, padx=10, pady=(12, 4), sticky="w")

    def _build_video_tab(self, tab: ctk.CTkFrame) -> None:
        p = self._make_scroll_tab(tab)

        self.disable_video_switch = self._switch(
            p,
            "Disable Video (--no-video)",
            self.disable_video_var,
            command=self._on_video_toggle,
        )
        self.disable_video_switch.grid(row=0, column=0, padx=10, pady=8, sticky="w")

        self.video_source_seg = ctk.CTkSegmentedButton(
            p,
            values=["display", "camera"],
            variable=self.video_source_var,
            command=lambda _: self._sync_all_control_states(),
        )
        self.video_source_seg.grid(row=0, column=1, columnspan=2, padx=10, pady=8, sticky="ew")
        self._video_widgets.append(self.video_source_seg)

        self._section_label(p, 1, "Stream Quality & Hardware Encoding")

        self._label(p, "Resolution (--max-size)").grid(row=2, column=0, padx=10, pady=6, sticky="w")
        self.max_size_menu = ctk.CTkOptionMenu(
            p,
            variable=self.max_size_var,
            values=RESOLUTION_OPTIONS,
            command=lambda _: self._sync_all_control_states(),
        )
        self.max_size_menu.grid(row=2, column=1, padx=6, pady=6, sticky="ew")

        self.custom_max_size_entry = self._entry(
            p, textvariable=self.custom_max_size_var, placeholder_text="Custom px (128–7680)"
        )
        self.custom_max_size_entry.grid(row=2, column=2, padx=(4, 10), pady=6, sticky="ew")
        self._display_only_widgets.extend([self.max_size_menu, self.custom_max_size_entry])

        self._label(p, "Frame Rate (--max-fps)").grid(row=3, column=0, padx=10, pady=6, sticky="w")
        self.max_fps_menu = ctk.CTkOptionMenu(p, variable=self.max_fps_var, values=FPS_OPTIONS)
        self.max_fps_menu.grid(row=3, column=1, columnspan=2, padx=(6, 10), pady=6, sticky="ew")
        self._video_widgets.append(self.max_fps_menu)

        self._label(p, "Video Bitrate (--video-bit-rate)").grid(
            row=4, column=0, padx=10, pady=6, sticky="w"
        )
        br_row = ctk.CTkFrame(p, fg_color=TAB_BG)
        br_row.grid(row=4, column=1, columnspan=2, padx=(6, 10), pady=6, sticky="ew")
        br_row.grid_columnconfigure(0, weight=1)

        self.bitrate_slider = ctk.CTkSlider(
            br_row, from_=1, to=50, number_of_steps=49, command=self._on_bitrate_slider_change
        )
        self.bitrate_slider.set(8)
        self.bitrate_slider.grid(row=0, column=0, padx=(0, 8), sticky="ew")

        self.bitrate_entry = self._entry(
            br_row,
            textvariable=self.video_bitrate_text_var,
            width=60,
            justify="center",
            font=ctk.CTkFont(family="Consolas", size=12),
        )
        self.bitrate_entry.grid(row=0, column=1, padx=(0, 4))
        self.bitrate_entry.bind("<KeyRelease>", self._on_bitrate_entry_change)
        self.bitrate_entry.bind("<FocusOut>", self._on_bitrate_entry_blur)
        self._label(br_row, "Mbps", font=ctk.CTkFont(family="Consolas", size=12)).grid(
            row=0, column=2
        )
        self._video_widgets.extend([self.bitrate_slider, self.bitrate_entry])

        self._label(p, "Video Codec (--video-codec)").grid(
            row=5, column=0, padx=10, pady=6, sticky="w"
        )
        self.video_codec_seg = ctk.CTkSegmentedButton(
            p,
            values=VIDEO_CODEC_OPTIONS,
            variable=self.video_codec_var,
            command=self._on_video_codec_change,
        )
        self.video_codec_seg.grid(row=5, column=1, columnspan=2, padx=(6, 10), pady=6, sticky="ew")
        self._video_widgets.append(self.video_codec_seg)

        self._label(p, "Hardware Encoder (--video-encoder)").grid(
            row=6, column=0, padx=10, pady=6, sticky="w"
        )
        self.encoder_menu = ctk.CTkOptionMenu(
            p, variable=self.video_encoder_var, values=["Auto"], dynamic_resizing=False
        )
        self.encoder_menu.grid(row=6, column=1, padx=6, pady=6, sticky="ew")

        self.scan_encoders_btn = self._secondary_btn(
            p, "Scan Device Encoders", self._scan_device_encoders
        )
        self.scan_encoders_btn.grid(row=6, column=2, padx=(4, 10), pady=6, sticky="ew")
        self._video_widgets.extend([self.encoder_menu, self.scan_encoders_btn])

        self._section_label(p, 7, "Display, Virtual Display & Crop")

        self._label(p, "Display ID (--display-id)").grid(
            row=8, column=0, padx=10, pady=6, sticky="w"
        )
        self.display_id_menu = ctk.CTkOptionMenu(
            p, variable=self.display_id_var, values=["Auto (Main)"], dynamic_resizing=False
        )
        self.display_id_menu.grid(row=8, column=1, padx=6, pady=6, sticky="ew")
        self.scan_displays_btn = self._secondary_btn(p, "Scan Displays", self._scan_device_displays)
        self.scan_displays_btn.grid(row=8, column=2, padx=(4, 10), pady=6, sticky="ew")
        self._display_only_widgets.extend([self.display_id_menu, self.scan_displays_btn])

        self.new_display_chk = self._checkbox(
            p,
            "Virtual Display (--new-display)",
            self.new_display_enabled_var,
            command=self._sync_all_control_states,
        )
        self.new_display_chk.grid(row=9, column=0, padx=10, pady=6, sticky="w")
        self.new_display_entry = self._entry(
            p,
            textvariable=self.new_display_spec_var,
            placeholder_text="Optional WxH/DPI (e.g. 1920x1080/240)",
            font=ctk.CTkFont(family="Consolas", size=12),
        )
        self.new_display_entry.grid(row=9, column=1, columnspan=2, padx=(6, 10), pady=6, sticky="ew")
        self._display_only_widgets.extend([self.new_display_chk, self.new_display_entry])

        self._label(p, "Launch App (--start-app)").grid(
            row=10, column=0, padx=10, pady=6, sticky="w"
        )
        self.start_app_combo = ctk.CTkComboBox(
            p,
            variable=self.start_app_var,
            values=[""],
            fg_color=ENTRY_BG,
            border_color=ENTRY_BORDER,
            text_color=TEXT_PRIMARY,
            font=ctk.CTkFont(family="Consolas", size=12),
        )
        self.start_app_combo.grid(row=10, column=1, padx=6, pady=6, sticky="ew")
        self.scan_apps_btn = self._secondary_btn(p, "Scan Apps", self._scan_device_apps)
        self.scan_apps_btn.grid(row=10, column=2, padx=(4, 10), pady=6, sticky="ew")
        self._display_only_widgets.extend([self.start_app_combo, self.scan_apps_btn])

        self.no_vd_destroy_chk = self._checkbox(
            p, "Keep VD Content (--no-vd-destroy-content)", self.no_vd_destroy_var
        )
        self.no_vd_destroy_chk.grid(row=11, column=0, columnspan=2, padx=10, pady=5, sticky="w")
        self.no_vd_decor_chk = self._checkbox(
            p, "No VD System Decor (--no-vd-system-decorations)", self.no_vd_decor_var
        )
        self.no_vd_decor_chk.grid(row=11, column=2, padx=(4, 10), pady=5, sticky="w")
        self._display_only_widgets.extend([self.no_vd_destroy_chk, self.no_vd_decor_chk])

        self._label(p, "Crop (--crop)").grid(row=12, column=0, padx=10, pady=6, sticky="w")
        self.crop_entry = self._entry(
            p,
            textvariable=self.crop_var,
            placeholder_text="width:height:x:y (e.g. 1224:1440:0:0)",
            font=ctk.CTkFont(family="Consolas", size=12),
        )
        self.crop_entry.grid(row=12, column=1, columnspan=2, padx=(6, 10), pady=6, sticky="ew")
        self._display_only_widgets.append(self.crop_entry)

        self._section_label(p, 13, "Camera Mirroring")

        self._label(p, "Camera ID (--camera-id)").grid(
            row=14, column=0, padx=10, pady=6, sticky="w"
        )
        self.camera_id_menu = ctk.CTkOptionMenu(
            p,
            variable=self.camera_id_var,
            values=["Auto"],
            dynamic_resizing=False,
            command=self._on_camera_id_selected,
        )
        self.camera_id_menu.grid(row=14, column=1, padx=6, pady=6, sticky="ew")
        self.scan_cameras_btn = self._secondary_btn(p, "Scan Cameras", self._scan_device_cameras)
        self.scan_cameras_btn.grid(row=14, column=2, padx=(4, 10), pady=6, sticky="ew")

        self._label(p, "Camera Facing (--camera-facing)").grid(
            row=15, column=0, padx=10, pady=6, sticky="w"
        )
        self.camera_facing_menu = ctk.CTkOptionMenu(
            p,
            variable=self.camera_facing_var,
            values=CAMERA_FACING_OPTIONS,
            command=self._on_camera_facing_selected,
        )
        self.camera_facing_menu.grid(row=15, column=1, padx=6, pady=6, sticky="ew")
        self.camera_hs_chk = self._checkbox(
            p, "High-Speed (--camera-high-speed)", self.camera_high_speed_var
        )
        self.camera_hs_chk.grid(row=15, column=2, padx=(4, 10), pady=6, sticky="w")

        self._label(p, "Camera Size / AR / FPS").grid(
            row=16, column=0, padx=10, pady=6, sticky="w"
        )
        cam_spec_row = ctk.CTkFrame(p, fg_color=TAB_BG)
        cam_spec_row.grid(row=16, column=1, columnspan=2, padx=(6, 10), pady=6, sticky="ew")
        cam_spec_row.grid_columnconfigure((0, 1, 2), weight=1)

        self.camera_size_entry = self._entry(
            cam_spec_row, textvariable=self.camera_size_var, placeholder_text="Size (1920x1080)"
        )
        self.camera_size_entry.grid(row=0, column=0, padx=(0, 6), sticky="ew")
        self.camera_ar_entry = self._entry(
            cam_spec_row, textvariable=self.camera_ar_var, placeholder_text="AR (16:9)"
        )
        self.camera_ar_entry.grid(row=0, column=1, padx=(0, 6), sticky="ew")
        self.camera_fps_entry = self._entry(
            cam_spec_row, textvariable=self.camera_fps_var, placeholder_text="FPS (30/60)"
        )
        self.camera_fps_entry.grid(row=0, column=2, sticky="ew")
        self._camera_only_widgets.extend(
            [
                self.camera_id_menu,
                self.scan_cameras_btn,
                self.camera_facing_menu,
                self.camera_hs_chk,
                self.camera_size_entry,
                self.camera_ar_entry,
                self.camera_fps_entry,
            ]
        )

        self._section_label(p, 17, "Orientation & Buffering")

        self._label(p, "Capture Orientation").grid(row=18, column=0, padx=10, pady=6, sticky="w")
        self.capture_ori_menu = ctk.CTkOptionMenu(
            p, variable=self.capture_ori_var, values=ORIENTATION_OPTIONS
        )
        self.capture_ori_menu.grid(row=18, column=1, padx=6, pady=6, sticky="ew")
        self.lock_capture_ori_chk = self._checkbox(
            p, "Lock Orientation (@ prefix)", self.lock_capture_ori_var
        )
        self.lock_capture_ori_chk.grid(row=18, column=2, padx=(4, 10), pady=6, sticky="w")

        self._label(p, "Display Orientation / Angle").grid(
            row=19, column=0, padx=10, pady=6, sticky="w"
        )
        self.display_ori_menu = ctk.CTkOptionMenu(
            p, variable=self.display_ori_var, values=ORIENTATION_OPTIONS
        )
        self.display_ori_menu.grid(row=19, column=1, padx=6, pady=6, sticky="ew")
        self.angle_entry = self._entry(
            p, textvariable=self.angle_var, placeholder_text="--angle (deg, e.g. 15)"
        )
        self.angle_entry.grid(row=19, column=2, padx=(4, 10), pady=6, sticky="ew")

        self._label(p, "Video Buffer (ms)").grid(row=20, column=0, padx=10, pady=6, sticky="w")
        self.video_buffer_entry = self._entry(
            p, textvariable=self.video_buffer_var, placeholder_text="--video-buffer (e.g. 50)"
        )
        self.video_buffer_entry.grid(row=20, column=1, padx=6, pady=6, sticky="ew")
        self.print_fps_chk = self._checkbox(p, "Print FPS (--print-fps)", self.print_fps_var)
        self.print_fps_chk.grid(row=20, column=2, padx=(4, 10), pady=6, sticky="w")

        self.no_downsize_chk = self._checkbox(
            p, "No Downsize on Error (--no-downsize-on-error)", self.no_downsize_var
        )
        self.no_downsize_chk.grid(row=21, column=0, columnspan=2, padx=10, pady=6, sticky="w")
        self.no_mipmaps_chk = self._checkbox(
            p, "No Mipmaps (--no-mipmaps)", self.no_mipmaps_var
        )
        self.no_mipmaps_chk.grid(row=21, column=2, padx=(4, 10), pady=6, sticky="w")

        self._video_widgets.extend(
            [
                self.capture_ori_menu,
                self.lock_capture_ori_chk,
                self.display_ori_menu,
                self.angle_entry,
                self.video_buffer_entry,
                self.print_fps_chk,
                self.no_downsize_chk,
                self.no_mipmaps_chk,
            ]
        )

    def _build_audio_tab(self, tab: ctk.CTkFrame) -> None:
        p = self._make_scroll_tab(tab)

        self.enable_audio_switch = self._switch(
            p,
            "Enable Audio Forwarding (uncheck to pass --no-audio)",
            self.enable_audio_var,
            command=self._sync_all_control_states,
        )
        self.enable_audio_switch.grid(row=0, column=0, columnspan=3, padx=10, pady=(12, 8), sticky="w")

        self._label(p, "Audio Codec (--audio-codec)").grid(
            row=1, column=0, padx=10, pady=7, sticky="w"
        )
        self.audio_codec_menu = ctk.CTkOptionMenu(
            p,
            variable=self.audio_codec_var,
            values=AUDIO_CODEC_OPTIONS,
            command=self._on_audio_codec_change,
        )
        self.audio_codec_menu.grid(row=1, column=1, columnspan=2, padx=(6, 10), pady=7, sticky="ew")

        self._label(p, "Audio Bitrate (--audio-bit-rate)").grid(
            row=2, column=0, padx=10, pady=7, sticky="w"
        )
        br_row = ctk.CTkFrame(p, fg_color=TAB_BG)
        br_row.grid(row=2, column=1, columnspan=2, padx=(6, 10), pady=7, sticky="ew")
        br_row.grid_columnconfigure(1, weight=1)

        self.audio_bitrate_menu = ctk.CTkOptionMenu(
            br_row,
            variable=self.audio_bitrate_var,
            values=AUDIO_BITRATE_OPTIONS,
            width=110,
            command=self._on_audio_bitrate_menu_change,
        )
        self.audio_bitrate_menu.grid(row=0, column=0, padx=(0, 10))
        self.audio_bitrate_slider = ctk.CTkSlider(
            br_row,
            from_=0,
            to=len(AUDIO_BITRATE_OPTIONS) - 1,
            number_of_steps=len(AUDIO_BITRATE_OPTIONS) - 1,
            command=self._on_audio_bitrate_slider_change,
        )
        self.audio_bitrate_slider.set(1)
        self.audio_bitrate_slider.grid(row=0, column=1, sticky="ew")

        self._label(p, "Audio Source (--audio-source)").grid(
            row=3, column=0, padx=10, pady=7, sticky="w"
        )
        self.audio_source_menu = ctk.CTkOptionMenu(
            p, variable=self.audio_source_var, values=AUDIO_SOURCE_OPTIONS
        )
        self.audio_source_menu.grid(row=3, column=1, columnspan=2, padx=(6, 10), pady=7, sticky="ew")

        self._section_label(p, 4, "Custom Audio Encoder (--audio-encoder)")

        self.custom_audio_encoder_switch = self._switch(
            p,
            "Use Custom Audio Encoder",
            self.use_custom_audio_encoder_var,
            command=self._sync_all_control_states,
        )
        self.custom_audio_encoder_switch.grid(
            row=5, column=0, columnspan=3, padx=10, pady=(6, 6), sticky="w"
        )

        self._label(p, "Audio Encoder").grid(row=6, column=0, padx=10, pady=6, sticky="w")
        self.audio_encoder_menu = ctk.CTkOptionMenu(
            p, variable=self.audio_encoder_var, values=["Auto"], dynamic_resizing=False
        )
        self.audio_encoder_menu.grid(row=6, column=1, padx=6, pady=6, sticky="ew")
        self.scan_audio_encoders_btn = self._secondary_btn(
            p, "Scan Audio Encoders", self._scan_device_encoders
        )
        self.scan_audio_encoders_btn.grid(row=6, column=2, padx=(4, 10), pady=6, sticky="ew")

        self._section_label(p, 7, "Duplication & Latency Buffers")

        self.audio_dup_switch = self._switch(
            p,
            "Duplicate Audio to Phone Speaker + PC (--audio-dup)",
            self.audio_dup_var,
            command=self._on_audio_dup_toggle,
        )
        self.audio_dup_switch.grid(row=8, column=0, columnspan=3, padx=10, pady=6, sticky="w")

        self._label(p, "Audio Buffer (ms)").grid(row=9, column=0, padx=10, pady=6, sticky="w")
        self.audio_buffer_entry = self._entry(
            p, textvariable=self.audio_buffer_var, placeholder_text="--audio-buffer (default 50)"
        )
        self.audio_buffer_entry.grid(row=9, column=1, padx=6, pady=6, sticky="ew")

        self.audio_output_buffer_entry = self._entry(
            p,
            textvariable=self.audio_output_buffer_var,
            placeholder_text="--audio-output-buffer (default 5)",
        )
        self.audio_output_buffer_entry.grid(row=9, column=2, padx=(4, 10), pady=6, sticky="ew")

        self.require_audio_chk = self._checkbox(
            p, "Fail if Audio Unavailable (--require-audio)", self.require_audio_var
        )
        self.require_audio_chk.grid(row=10, column=0, columnspan=3, padx=10, pady=8, sticky="w")

    def _build_input_tab(self, tab: ctk.CTkFrame) -> None:
        p = self._make_scroll_tab(tab)

        banner = ctk.CTkFrame(p, corner_radius=8, fg_color=BANNER_BG)
        banner.grid(row=0, column=0, columnspan=3, padx=10, pady=(10, 6), sticky="ew")
        banner.grid_columnconfigure(0, weight=1)

        self.no_control_switch = self._switch(
            banner,
            "Read-Only Mode — Prevent PC Control (--no-control / -n)",
            self.no_control_var,
            font=ctk.CTkFont(size=13, weight="bold"),
            command=self._sync_all_control_states,
        )
        self.no_control_switch.grid(row=0, column=0, padx=12, pady=(10, 2), sticky="w")

        self._label(
            banner,
            "Blocks PC keyboard, mouse, clipboard, and power actions. Incompatible control flags are automatically omitted.",
            font=ctk.CTkFont(size=11),
            text_color=TEXT_MUTED,
        ).grid(row=1, column=0, padx=12, pady=(0, 10), sticky="w")

        self.otg_switch = self._switch(
            p,
            "Pure OTG Mode (--otg — USB HID without USB debugging; disables video/audio)",
            self.otg_mode_var,
            command=self._sync_all_control_states,
        )
        self.otg_switch.grid(row=1, column=0, columnspan=3, padx=10, pady=(6, 6), sticky="w")

        self._section_label(p, 2, "Keyboard, Mouse & Gamepad Injection")

        self._label(p, "Keyboard Mode (--keyboard)").grid(
            row=3, column=0, padx=10, pady=6, sticky="w"
        )
        self.keyboard_mode_menu = ctk.CTkOptionMenu(
            p, variable=self.keyboard_mode_var, values=INPUT_MODE_OPTIONS
        )
        self.keyboard_mode_menu.grid(row=3, column=1, padx=6, pady=6, sticky="ew")
        self.prefer_text_chk = self._checkbox(
            p, "Prefer Text (--prefer-text)", self.prefer_text_var
        )
        self.prefer_text_chk.grid(row=3, column=2, padx=(4, 10), pady=6, sticky="w")

        self.raw_key_chk = self._checkbox(
            p, "Raw Key Events (--raw-key-events)", self.raw_key_events_var
        )
        self.raw_key_chk.grid(row=4, column=1, padx=6, pady=4, sticky="w")
        self.no_key_repeat_chk = self._checkbox(
            p, "No Key Repeat (--no-key-repeat)", self.no_key_repeat_var
        )
        self.no_key_repeat_chk.grid(row=4, column=2, padx=(4, 10), pady=4, sticky="w")

        self._label(p, "Mouse Mode (--mouse)").grid(row=5, column=0, padx=10, pady=6, sticky="w")
        self.mouse_mode_menu = ctk.CTkOptionMenu(
            p, variable=self.mouse_mode_var, values=INPUT_MODE_OPTIONS
        )
        self.mouse_mode_menu.grid(row=5, column=1, padx=6, pady=6, sticky="ew")
        self.mouse_bind_entry = self._entry(
            p, textvariable=self.mouse_bind_var, placeholder_text="--mouse-bind (e.g. bhsn:++++)"
        )
        self.mouse_bind_entry.grid(row=5, column=2, padx=(4, 10), pady=6, sticky="ew")

        self.no_mouse_hover_chk = self._checkbox(
            p, "Disable Mouse Hover (--no-mouse-hover)", self.no_mouse_hover_var
        )
        self.no_mouse_hover_chk.grid(row=6, column=1, columnspan=2, padx=6, pady=4, sticky="w")

        self._label(p, "Gamepad Mode (--gamepad)").grid(
            row=7, column=0, padx=10, pady=6, sticky="w"
        )
        self.gamepad_mode_menu = ctk.CTkOptionMenu(
            p, variable=self.gamepad_mode_var, values=GAMEPAD_MODE_OPTIONS
        )
        self.gamepad_mode_menu.grid(row=7, column=1, columnspan=2, padx=(6, 10), pady=6, sticky="ew")

        self._section_label(p, 8, "Power, Clipboard & Shortcuts")

        power_flags = [
            ("Stay Awake (--stay-awake)", self.stay_awake_var),
            ("Turn Screen Off (--turn-screen-off)", self.turn_screen_off_var),
            ("Show Touches (--show-touches)", self.show_touches_var),
            ("Power Off on Close (--power-off-on-close)", self.power_off_on_close_var),
            ("Don't Wake on Start (--no-power-on)", self.no_power_on_var),
            ("No Clipboard Auto-Sync (--no-clipboard-autosync)", self.no_clipboard_autosync_var),
            ("Legacy Paste (--legacy-paste)", self.legacy_paste_var),
        ]
        for idx, (label, var) in enumerate(power_flags):
            r = 9 + (idx // 2)
            c = 0 if (idx % 2 == 0) else 2
            span = 2 if c == 0 else 1
            chk = self._checkbox(p, label, var)
            chk.grid(row=r, column=c, columnspan=span, padx=10, pady=5, sticky="w")
            self._control_only_widgets.append(chk)

        self._label(p, "Screen Off Timeout (sec)").grid(
            row=13, column=0, padx=10, pady=6, sticky="w"
        )
        self.screen_off_timeout_entry = self._entry(
            p,
            textvariable=self.screen_off_timeout_var,
            placeholder_text="--screen-off-timeout (e.g. 300)",
        )
        self.screen_off_timeout_entry.grid(row=13, column=1, padx=6, pady=6, sticky="ew")

        self.shortcut_mod_menu = ctk.CTkOptionMenu(
            p, variable=self.shortcut_mod_var, values=SHORTCUT_MOD_OPTIONS
        )
        self.shortcut_mod_menu.grid(row=13, column=2, padx=(4, 10), pady=6, sticky="ew")

        self._control_only_widgets.extend(
            [
                self.keyboard_mode_menu,
                self.prefer_text_chk,
                self.raw_key_chk,
                self.no_key_repeat_chk,
                self.mouse_mode_menu,
                self.mouse_bind_entry,
                self.no_mouse_hover_chk,
                self.gamepad_mode_menu,
                self.screen_off_timeout_entry,
                self.shortcut_mod_menu,
            ]
        )

    def _build_window_tab(self, tab: ctk.CTkFrame) -> None:
        p = self._make_scroll_tab(tab)

        self._section_label(p, 0, "Window Behavior & Geometry")

        self.no_window_chk = self._checkbox(
            p,
            "Headless / No Window (--no-window)",
            self.no_window_var,
            command=self._sync_all_control_states,
        )
        self.no_window_chk.grid(row=1, column=0, columnspan=2, padx=10, pady=6, sticky="w")

        win_flags = [
            ("Always on Top (--always-on-top)", self.always_on_top_var),
            ("Borderless Window (--window-borderless)", self.window_borderless_var),
            ("Fullscreen (--fullscreen)", self.fullscreen_var),
            ("Disable Screensaver (--disable-screensaver)", self.disable_screensaver_var),
        ]
        for idx, (label, var) in enumerate(win_flags):
            r = 2 + (idx // 2)
            c = 0 if (idx % 2 == 0) else 2
            span = 2 if c == 0 else 1
            chk = self._checkbox(p, label, var)
            chk.grid(row=r, column=c, columnspan=span, padx=10, pady=5, sticky="w")
            self._window_only_widgets.append(chk)

        self._label(p, "Window Title (--window-title)").grid(
            row=4, column=0, padx=10, pady=6, sticky="w"
        )
        self.window_title_entry = self._entry(
            p, textvariable=self.window_title_var, placeholder_text="Custom window title"
        )
        self.window_title_entry.grid(row=4, column=1, padx=6, pady=6, sticky="ew")

        self.render_driver_menu = ctk.CTkOptionMenu(
            p, variable=self.render_driver_var, values=RENDER_DRIVER_OPTIONS
        )
        self.render_driver_menu.grid(row=4, column=2, padx=(4, 10), pady=6, sticky="ew")

        self._label(p, "Position / Size (X, Y, W, H)").grid(
            row=5, column=0, padx=10, pady=6, sticky="w"
        )
        geom_row = ctk.CTkFrame(p, fg_color=TAB_BG)
        geom_row.grid(row=5, column=1, columnspan=2, padx=(6, 10), pady=6, sticky="ew")
        geom_row.grid_columnconfigure((0, 1, 2, 3), weight=1)

        self.win_x_entry = self._entry(geom_row, textvariable=self.window_x_var, placeholder_text="X")
        self.win_x_entry.grid(row=0, column=0, padx=(0, 5), sticky="ew")
        self.win_y_entry = self._entry(geom_row, textvariable=self.window_y_var, placeholder_text="Y")
        self.win_y_entry.grid(row=0, column=1, padx=(0, 5), sticky="ew")
        self.win_w_entry = self._entry(
            geom_row, textvariable=self.window_width_var, placeholder_text="Width"
        )
        self.win_w_entry.grid(row=0, column=2, padx=(0, 5), sticky="ew")
        self.win_h_entry = self._entry(
            geom_row, textvariable=self.window_height_var, placeholder_text="Height"
        )
        self.win_h_entry.grid(row=0, column=3, sticky="ew")

        self._window_only_widgets.extend(
            [
                self.window_title_entry,
                self.render_driver_menu,
                self.win_x_entry,
                self.win_y_entry,
                self.win_w_entry,
                self.win_h_entry,
            ]
        )

        self._section_label(p, 6, "Screen & Audio Recording")

        self.record_chk = self._checkbox(
            p,
            "Record Stream (--record)",
            self.record_enabled_var,
            command=self._on_record_toggle,
        )
        self.record_chk.grid(row=7, column=0, padx=10, pady=6, sticky="w")

        self.record_dir_entry = self._entry(
            p,
            textvariable=self.record_dir_var,
            placeholder_text="Select recordings output folder...",
            font=ctk.CTkFont(family="Consolas", size=12),
        )
        self.record_dir_entry.grid(row=7, column=1, padx=6, pady=6, sticky="ew")

        self.record_browse_btn = self._secondary_btn(
            p, "Browse Folder...", self._browse_record_dir
        )
        self.record_browse_btn.grid(row=7, column=2, padx=(4, 10), pady=6, sticky="ew")

        self.record_preview_label = self._label(
            p,
            "Auto filename: generated automatically on each launch",
            font=ctk.CTkFont(family="Consolas", size=11),
            text_color=TEXT_MUTED,
        )
        self.record_preview_label.grid(
            row=8, column=0, columnspan=3, padx=10, pady=(0, 4), sticky="ew"
        )

        self._label(p, "Format / Record Orientation").grid(
            row=9, column=0, padx=10, pady=6, sticky="w"
        )
        self.record_format_menu = ctk.CTkOptionMenu(
            p,
            variable=self.record_format_var,
            values=RECORD_FORMAT_OPTIONS,
            command=lambda _: self._refresh_record_preview(),
        )
        self.record_format_menu.grid(row=9, column=1, padx=6, pady=6, sticky="ew")
        self.record_ori_menu = ctk.CTkOptionMenu(
            p, variable=self.record_ori_var, values=ORIENTATION_OPTIONS
        )
        self.record_ori_menu.grid(row=9, column=2, padx=(4, 10), pady=6, sticky="ew")

        self._label(p, "Time Limit (seconds)").grid(row=10, column=0, padx=10, pady=6, sticky="w")
        self.time_limit_entry = self._entry(
            p, textvariable=self.time_limit_var, placeholder_text="--time-limit (e.g. 120)"
        )
        self.time_limit_entry.grid(row=10, column=1, columnspan=2, padx=(6, 10), pady=6, sticky="ew")

        self.no_playback_chk = self._checkbox(
            p,
            "No Local Playback (--no-playback)",
            self.no_playback_var,
            command=self._sync_all_control_states,
        )
        self.no_playback_chk.grid(row=11, column=0, padx=10, pady=6, sticky="w")
        self.no_video_pb_chk = self._checkbox(
            p, "No Video Playback (--no-video-playback)", self.no_video_playback_var
        )
        self.no_video_pb_chk.grid(row=11, column=1, padx=6, pady=6, sticky="w")
        self.no_audio_pb_chk = self._checkbox(
            p, "No Audio Playback (--no-audio-playback)", self.no_audio_playback_var
        )
        self.no_audio_pb_chk.grid(row=11, column=2, padx=(4, 10), pady=6, sticky="w")

    def _build_advanced_tab(self, tab: ctk.CTkFrame) -> None:
        p = self._make_scroll_tab(tab)

        self._section_label(p, 0, "ADB Tunnel, File Push & Diagnostics")

        self._label(p, "Push Target (--push-target)").grid(
            row=1, column=0, padx=10, pady=7, sticky="w"
        )
        self._entry(
            p,
            textvariable=self.push_target_var,
            placeholder_text="/sdcard/Download/",
            font=ctk.CTkFont(family="Consolas", size=12),
        ).grid(row=1, column=1, columnspan=2, padx=(6, 10), pady=7, sticky="ew")

        self._label(p, "TCP Port Range (--port)").grid(
            row=2, column=0, padx=10, pady=7, sticky="w"
        )
        self._entry(
            p,
            textvariable=self.port_range_var,
            placeholder_text="27183:27199",
            font=ctk.CTkFont(family="Consolas", size=12),
        ).grid(row=2, column=1, columnspan=2, padx=(6, 10), pady=7, sticky="ew")

        self._checkbox(
            p, "Force ADB Forward (--force-adb-forward)", self.force_adb_forward_var
        ).grid(row=3, column=0, columnspan=2, padx=10, pady=6, sticky="w")
        self._checkbox(
            p, "Kill ADB on Close (--kill-adb-on-close)", self.kill_adb_on_close_var
        ).grid(row=3, column=2, padx=(4, 10), pady=6, sticky="w")

        self._label(p, "Pause on Exit (--pause-on-exit)").grid(
            row=4, column=0, padx=10, pady=7, sticky="w"
        )
        ctk.CTkOptionMenu(
            p, variable=self.pause_on_exit_var, values=PAUSE_ON_EXIT_OPTIONS
        ).grid(row=4, column=1, columnspan=2, padx=(6, 10), pady=7, sticky="ew")

        self._label(p, "Log Verbosity (--verbosity)").grid(
            row=5, column=0, padx=10, pady=7, sticky="w"
        )
        ctk.CTkOptionMenu(
            p, variable=self.verbosity_var, values=VERBOSITY_OPTIONS
        ).grid(row=5, column=1, columnspan=2, padx=(6, 10), pady=7, sticky="ew")

        self._label(p, "Custom Extra Flags").grid(row=6, column=0, padx=10, pady=7, sticky="w")
        self._entry(
            p,
            textvariable=self.extra_flags_var,
            placeholder_text="Any additional scrcpy flags appended verbatim...",
            font=ctk.CTkFont(family="Consolas", size=12),
        ).grid(row=6, column=1, columnspan=2, padx=(6, 10), pady=7, sticky="ew")

    def _build_bottom_action_bar(self) -> None:
        bottom = ctk.CTkFrame(self, corner_radius=10, fg_color=SURFACE_BG)
        bottom.grid(row=3, column=0, padx=16, pady=(6, 6), sticky="ew")
        bottom.grid_columnconfigure(1, weight=1)

        self._label(bottom, "Preset", font=ctk.CTkFont(size=13, weight="bold")).grid(
            row=0, column=0, padx=(14, 8), pady=(10, 5), sticky="w"
        )

        self.preset_menu = ctk.CTkOptionMenu(
            bottom,
            variable=self.preset_var,
            values=self.preset_manager.names(),
            command=self._apply_preset,
        )
        self.preset_menu.grid(row=0, column=1, padx=6, pady=(10, 5), sticky="ew")

        self.save_preset_btn = self._secondary_btn(
            bottom, "Save Preset", self._save_preset_dialog, width=110, height=32
        )
        self.save_preset_btn.grid(row=0, column=2, padx=6, pady=(10, 5))

        self.delete_preset_btn = self._secondary_btn(
            bottom,
            "Delete",
            self._delete_current_preset,
            width=82,
            height=32,
            hover_color="#991B1B",
        )
        self.delete_preset_btn.grid(row=0, column=3, padx=(0, 14), pady=(10, 5))

        self._label(bottom, "Live CLI", font=ctk.CTkFont(size=13, weight="bold")).grid(
            row=1, column=0, padx=(14, 8), pady=(5, 10), sticky="w"
        )

        self.cli_preview_box = ctk.CTkTextbox(
            bottom,
            height=46,
            fg_color=ENTRY_BG,
            border_width=1,
            border_color=ENTRY_BORDER,
            text_color=TEXT_PRIMARY,
            font=ctk.CTkFont(family="Consolas", size=12),
            wrap="word",
        )
        self.cli_preview_box.grid(row=1, column=1, padx=6, pady=(5, 10), sticky="ew")
        self.cli_preview_box.configure(state="disabled")

        self.copy_cmd_btn = self._secondary_btn(
            bottom, "Copy Command", self._copy_cli_command, width=120, height=46
        )
        self.copy_cmd_btn.grid(row=1, column=2, padx=6, pady=(5, 10))

        self.launch_btn = ctk.CTkButton(
            bottom,
            text="Launch scrcpy",
            width=165,
            height=46,
            font=ctk.CTkFont(size=15, weight="bold"),
            fg_color="#2563EB",
            hover_color="#1D4ED8",
            command=self._launch_scrcpy,
        )
        self.launch_btn.grid(row=1, column=3, padx=(6, 14), pady=(5, 10))

    def _build_console_drawer(self) -> None:
        drawer_container = ctk.CTkFrame(self, fg_color=WINDOW_BG)
        drawer_container.grid(row=4, column=0, padx=16, pady=(0, 12), sticky="ew")
        drawer_container.grid_columnconfigure(0, weight=1)

        toggle_bar = ctk.CTkFrame(drawer_container, fg_color=WINDOW_BG)
        toggle_bar.grid(row=0, column=0, sticky="ew")
        toggle_bar.grid_columnconfigure(0, weight=1)

        self.console_toggle_btn = self._secondary_btn(
            toggle_bar,
            "Show Console Logs",
            self._toggle_console_drawer,
            width=165,
            height=28,
            anchor="w",
        )
        self.console_toggle_btn.grid(row=0, column=0, sticky="w")

        self.clear_logs_btn = self._secondary_btn(
            toggle_bar, "Clear Logs", self._clear_logs, width=90, height=28
        )
        self.clear_logs_btn.grid(row=0, column=1, padx=(8, 0), sticky="e")

        self.console_box = ctk.CTkTextbox(
            drawer_container,
            height=145,
            fg_color=("#0F172A", "#0B0F17"),
            text_color="#E2E8F0",
            font=ctk.CTkFont(family="Consolas", size=11),
            wrap="none",
        )
        self.console_box.configure(state="disabled")

        if self.console_visible:
            self.console_box.grid(row=1, column=0, pady=(6, 0), sticky="ew")
            self.console_toggle_btn.configure(text="Hide Console Logs")

    def _sync_all_control_states(self) -> None:
        otg = self.otg_mode_var.get()
        no_control = self.no_control_var.get()
        video_active = (not otg) and (not self.disable_video_var.get())
        is_camera = self.video_source_var.get() == "camera"

        self.disable_video_switch.configure(state="disabled" if otg else "normal")
        for w in self._video_widgets:
            w.configure(state="normal" if video_active else "disabled")
        for w in self._display_only_widgets:
            w.configure(state="normal" if (video_active and not is_camera) else "disabled")
        for w in self._camera_only_widgets:
            w.configure(state="normal" if (video_active and is_camera) else "disabled")

        if video_active and not is_camera:
            self.custom_max_size_entry.configure(
                state="normal" if self.max_size_var.get() == "Custom" else "disabled"
            )
            vd_on = self.new_display_enabled_var.get()
            self.new_display_entry.configure(state="normal" if vd_on else "disabled")
            self.no_vd_destroy_chk.configure(state="normal" if vd_on else "disabled")
            self.no_vd_decor_chk.configure(state="normal" if vd_on else "disabled")
            self.display_id_menu.configure(state="disabled" if vd_on else "normal")

        audio_active = (not otg) and self.enable_audio_var.get()
        self.enable_audio_switch.configure(state="disabled" if otg else "normal")
        self.audio_codec_menu.configure(state="normal" if audio_active else "disabled")
        self.audio_source_menu.configure(
            state="normal" if (audio_active and not self.audio_dup_var.get()) else "disabled"
        )
        br_active = audio_active and self.audio_codec_var.get().lower() != "raw"
        self.audio_bitrate_menu.configure(state="normal" if br_active else "disabled")
        self.audio_bitrate_slider.configure(state="normal" if br_active else "disabled")
        self.custom_audio_encoder_switch.configure(
            state="normal" if (audio_active and self.audio_codec_var.get().lower() != "raw") else "disabled"
        )
        custom_enc_active = (
            audio_active
            and self.audio_codec_var.get().lower() != "raw"
            and self.use_custom_audio_encoder_var.get()
        )
        self.audio_encoder_menu.configure(state="normal" if custom_enc_active else "disabled")
        self.scan_audio_encoders_btn.configure(state="normal" if audio_active else "disabled")
        self.audio_dup_switch.configure(state="normal" if audio_active else "disabled")
        self.audio_buffer_entry.configure(state="normal" if audio_active else "disabled")
        self.audio_output_buffer_entry.configure(state="normal" if audio_active else "disabled")
        self.require_audio_chk.configure(state="normal" if audio_active else "disabled")

        self.no_control_switch.configure(state="disabled" if otg else "normal")
        control_enabled = (not no_control) and (not otg)
        for w in self._control_only_widgets:
            w.configure(state="normal" if control_enabled else "disabled")
        if otg:
            self.keyboard_mode_menu.configure(state="normal")
            self.mouse_mode_menu.configure(state="normal")
            self.gamepad_mode_menu.configure(state="normal")

        win_active = (not otg) and (not self.no_window_var.get())
        self.no_window_chk.configure(state="disabled" if otg else "normal")
        for w in self._window_only_widgets:
            w.configure(state="normal" if win_active else "disabled")

        rec_active = (not otg) and self.record_enabled_var.get()
        self.record_chk.configure(state="disabled" if otg else "normal")
        self.record_dir_entry.configure(state="normal" if rec_active else "disabled")
        self.record_browse_btn.configure(state="normal" if rec_active else "disabled")
        self.record_format_menu.configure(state="normal" if rec_active else "disabled")
        self.record_ori_menu.configure(state="normal" if rec_active else "disabled")

        no_pb = self.no_playback_var.get()
        self.no_video_pb_chk.configure(state="disabled" if (otg or no_pb) else "normal")
        self.no_audio_pb_chk.configure(state="disabled" if (otg or no_pb) else "normal")

        self._update_cli_preview()

    def _detect_and_apply_binaries(self) -> None:
        scrcpy_path, adb_path, source = resolve_binaries(self.config_data.scrcpy_folder)
        self.runner.set_binaries(scrcpy_path, adb_path)

        if scrcpy_path and adb_path:
            self.binary_status_label.configure(text="")
            if source == "Bundled" and not self._logged_bundled_notice:
                self.runner.log("INIT", "Using bundled scrcpy from scrcpy/")
                self._logged_bundled_notice = True
            self.runner.log("INIT", f"Found scrcpy: {scrcpy_path}")
            self.runner.log("INIT", f"Found adb: {adb_path}")
        else:
            missing = []
            if not scrcpy_path:
                missing.append("scrcpy.exe")
            if not adb_path:
                missing.append("adb.exe")
            self.binary_status_label.configure(
                text=f"Missing {', '.join(missing)} — click Browse scrcpy Folder",
                text_color=("#B45309", "#FBBF24"),
            )
            self.runner.log("INIT", f"Missing required binaries: {', '.join(missing)}")
        self._update_cli_preview()

    def _browse_scrcpy_folder(self) -> None:
        selected = filedialog.askdirectory(
            title="Select Folder Containing scrcpy.exe and adb.exe",
            initialdir=self.config_data.scrcpy_folder or str(Path.cwd()),
        )
        if not selected:
            return
        self.config_data.scrcpy_folder = selected
        save_config(self.config_data)
        self._detect_and_apply_binaries()
        self._refresh_devices()

    def _on_theme_change(self, mode: str) -> None:
        ctk.set_appearance_mode(mode)
        self.config_data.appearance_mode = mode
        save_config(self.config_data)

        # Force-repaint internal canvases inside CTkScrollableFrame on runtime theme switches
        idx = 0 if mode == "Light" else 1
        for sf, color_pair in self._scroll_frames:
            sf.configure(fg_color=color_pair)
            canvas = getattr(sf, "_parent_canvas", None)
            if canvas is not None:
                try:
                    canvas.configure(bg=color_pair[idx])
                except tk.TclError:
                    pass
        self._render_sessions(self.runner.get_sessions())
        self.update_idletasks()

    def _selected_device(self) -> Optional[DeviceInfo]:
        return self.device_label_map.get(self.device_var.get())

    def _refresh_devices(self) -> None:
        self.refresh_devices_btn.configure(state="disabled", text="Scanning...")

        def done(devices: list[DeviceInfo], err: Optional[str]) -> None:
            def ui_update() -> None:
                self.refresh_devices_btn.configure(state="normal", text="Refresh Devices")
                if err:
                    self.runner.log("ADB", f"Refresh error: {err}")
                self.devices = devices
                self.device_label_map = {d.display_label: d for d in devices}
                if devices:
                    labels = [d.display_label for d in devices]
                    current = self.device_var.get()
                    self.device_menu.configure(values=labels)
                    self.device_var.set(current if current in self.device_label_map else labels[0])
                else:
                    self.device_menu.configure(values=["No devices detected"])
                    self.device_var.set("No devices detected")
                self._sync_tcpip_button()
                self._update_cli_preview()

            self.after(0, ui_update)

        self.runner.list_devices(done)

    def _on_device_selected(self) -> None:
        self.scanned_encoders = EncoderScanResult()
        self.scanned_displays = []
        self.scanned_cameras = []
        self.scanned_apps = []
        self.encoder_menu.configure(values=["Auto"])
        self.video_encoder_var.set("Auto")
        self.audio_encoder_menu.configure(values=["Auto"])
        self.audio_encoder_var.set("Auto")
        self.display_id_menu.configure(values=["Auto (Main)"])
        self.display_id_var.set("Auto (Main)")
        self.camera_id_menu.configure(values=["Auto"])
        self.camera_id_var.set("Auto")
        self._sync_tcpip_button()
        self._refresh_record_preview()

    def _is_selected_in_tcpip_mode(self) -> bool:
        dev = self._selected_device()
        if not dev:
            return False
        return dev.is_wireless or (dev.serial in self._tcpip_active_serials)

    def _sync_tcpip_button(self) -> None:
        label = "Switch to USB" if self._is_selected_in_tcpip_mode() else "Switch to TCP/IP (5555)"
        self.tcpip_btn.configure(state="normal", text=label)

    def _toggle_tcpip_usb(self) -> None:
        dev = self._selected_device()
        if self._is_selected_in_tcpip_mode():
            serial = dev.serial if dev else None
            self.tcpip_btn.configure(state="disabled", text="Switching...")

            def done_usb(ok: bool, msg: str) -> None:
                def ui_update() -> None:
                    if ok:
                        if serial:
                            self._tcpip_active_serials.discard(serial)
                        if dev and dev.is_wireless:
                            self._tcpip_active_serials.clear()
                            if normalize_adb_address(self.ip_port_var.get()) == dev.serial:
                                self.ip_port_var.set("")
                        self._sync_tcpip_button()
                        self._refresh_devices()
                        self.after(800, self._refresh_devices)
                    else:
                        self._sync_tcpip_button()
                        messagebox.showwarning("USB Switch Failed", msg)

                self.after(0, ui_update)

            self.runner.switch_to_usb(serial, done_usb)
            return

        serial = dev.serial if dev and not dev.is_wireless else None
        self.tcpip_btn.configure(state="disabled", text="Switching...")

        def done_tcpip(ok: bool, msg: str, detected_ip: Optional[str]) -> None:
            def ui_update() -> None:
                if ok:
                    if serial:
                        self._tcpip_active_serials.add(serial)
                    if detected_ip:
                        self.ip_port_var.set(detected_ip)
                    self._sync_tcpip_button()
                    self._refresh_devices()
                else:
                    self._sync_tcpip_button()
                    messagebox.showwarning("TCP/IP Switch Failed", msg)

            self.after(0, ui_update)

        self.runner.switch_usb_to_tcpip(serial, 5555, done_tcpip)

    def _connect_or_pair_wifi(self) -> None:
        raw_addr = self.ip_port_var.get()
        raw_code = self.pair_code_var.get()
        parsed_addr, parsed_code = parse_pair_input(raw_addr, raw_code)

        if parsed_code:
            if not parsed_addr or ":" not in parsed_addr:
                messagebox.showwarning(
                    "Wireless ADB Pair",
                    "Enter the Pair IP:Port shown on your device (e.g. 192.168.1.42:37451).",
                )
                return
            self.ip_port_var.set(parsed_addr)
            self.pair_code_var.set(parsed_code)
            self.connect_wifi_btn.configure(state="disabled", text="Pairing...")

            def done_pair(
                pair_ok: bool,
                connect_ok: bool,
                resolved_connect: Optional[str],
                msg: str,
            ) -> None:
                def ui_update() -> None:
                    self.connect_wifi_btn.configure(state="normal", text="Pair / Connect")
                    if resolved_connect:
                        self.ip_port_var.set(resolved_connect)
                    if pair_ok:
                        self.pair_code_var.set("")
                    if not pair_ok:
                        messagebox.showwarning("Wireless Pairing Failed", msg)
                    elif not connect_ok:
                        messagebox.showinfo(
                            "Paired Successfully",
                            msg
                            if resolved_connect is None
                            else f"Paired, but auto-connect failed:\n{msg}",
                        )
                    self._refresh_devices()

                self.after(0, ui_update)

            self.runner.pair_and_connect_wifi(parsed_addr, parsed_code, "", done_pair)
            return

        address = normalize_adb_address(raw_addr, default_port=5555)
        if not address:
            messagebox.showwarning(
                "Wireless ADB",
                "Enter the device IP:Port (e.g. 192.168.1.42:5555).",
            )
            return
        self.ip_port_var.set(address)
        self.connect_wifi_btn.configure(state="disabled", text="Connecting...")

        def done_connect(ok: bool, msg: str) -> None:
            def ui_update() -> None:
                self.connect_wifi_btn.configure(state="normal", text="Pair / Connect")
                if not ok:
                    messagebox.showwarning("Wi-Fi Connection Failed", msg)
                self._refresh_devices()

            self.after(0, ui_update)

        self.runner.connect_wifi(address, done_connect)

    def _disconnect_wifi(self) -> None:
        address = normalize_adb_address(self.ip_port_var.get())
        self.disconnect_wifi_btn.configure(state="disabled")

        def done(_ok: bool, _msg: str) -> None:
            def ui_update() -> None:
                self.disconnect_wifi_btn.configure(state="normal")
                self.ip_port_var.set("")
                self._refresh_devices()

            self.after(0, ui_update)

        self.runner.disconnect_wifi(address, done)

    def _populate_video_encoder_dropdown(self) -> None:
        codec = self.video_codec_var.get().lower()
        entries = self.scanned_encoders.video.get(codec, [])
        values = ["Auto"] + [f"{e.name} ({e.kind})" for e in entries]
        self.encoder_menu.configure(values=values)
        if self.video_encoder_var.get() not in values:
            self.video_encoder_var.set("Auto")

    def _populate_audio_encoder_dropdown(self) -> None:
        codec = self.audio_codec_var.get().lower()
        entries = self.scanned_encoders.audio.get(codec, [])
        values = ["Auto"] + [f"{e.name} ({e.kind})" for e in entries]
        self.audio_encoder_menu.configure(values=values)
        if self.audio_encoder_var.get() not in values:
            self.audio_encoder_var.set("Auto")

    def _scan_device_encoders(self) -> None:
        dev = self._selected_device()
        if not dev:
            messagebox.showwarning("Encoder Scan", "Select a connected Android device first.")
            return

        self.scan_encoders_btn.configure(state="disabled", text="Scanning...")
        self.scan_audio_encoders_btn.configure(state="disabled", text="Scanning...")

        def done(parsed: EncoderScanResult, err: Optional[str]) -> None:
            def ui_update() -> None:
                self.scan_encoders_btn.configure(state="normal", text="Scan Device Encoders")
                self.scan_audio_encoders_btn.configure(state="normal", text="Scan Audio Encoders")
                if err:
                    messagebox.showwarning("Encoder Scan Error", err)
                    return
                self.scanned_encoders = parsed
                v_total = sum(len(v) for v in parsed.video.values())
                a_total = sum(len(v) for v in parsed.audio.values())
                self.runner.log(
                    "ENCODER",
                    f"Parsed {v_total} video and {a_total} audio encoder(s) for {dev.serial}.",
                )
                self._populate_video_encoder_dropdown()
                self._populate_audio_encoder_dropdown()

            self.after(0, ui_update)

        self.runner.scan_device_encoders(dev.serial, done)

    def _scan_device_displays(self) -> None:
        dev = self._selected_device()
        if not dev:
            messagebox.showwarning("Display Scan", "Select a connected Android device first.")
            return
        self.scan_displays_btn.configure(state="disabled", text="Scanning...")

        def done(displays: list[DisplayEntry], err: Optional[str]) -> None:
            def ui_update() -> None:
                self.scan_displays_btn.configure(state="normal", text="Scan Displays")
                if err:
                    messagebox.showwarning("Display Scan Error", err)
                    return
                self.scanned_displays = displays
                values = ["Auto (Main)"] + [d.label for d in displays]
                self.display_id_menu.configure(values=values)
                if self.display_id_var.get() not in values:
                    self.display_id_var.set("Auto (Main)")

            self.after(0, ui_update)

        self.runner.scan_device_displays(dev.serial, done)

    def _scan_device_cameras(self) -> None:
        dev = self._selected_device()
        if not dev:
            messagebox.showwarning("Camera Scan", "Select a connected Android device first.")
            return
        self.scan_cameras_btn.configure(state="disabled", text="Scanning...")

        def done(cameras: list[CameraEntry], err: Optional[str]) -> None:
            def ui_update() -> None:
                self.scan_cameras_btn.configure(state="normal", text="Scan Cameras")
                if err:
                    messagebox.showwarning("Camera Scan Error", err)
                    return
                self.scanned_cameras = cameras
                values = ["Auto"] + [c.label for c in cameras]
                self.camera_id_menu.configure(values=values)
                if self.camera_id_var.get() not in values:
                    self.camera_id_var.set("Auto")

            self.after(0, ui_update)

        self.runner.scan_device_cameras(dev.serial, done)

    def _scan_device_apps(self) -> None:
        dev = self._selected_device()
        if not dev:
            messagebox.showwarning("App Scan", "Select a connected Android device first.")
            return
        self.scan_apps_btn.configure(state="disabled", text="Scanning...")

        def done(apps: list[AppEntry], err: Optional[str]) -> None:
            def ui_update() -> None:
                self.scan_apps_btn.configure(state="normal", text="Scan Apps")
                if err:
                    messagebox.showwarning("App Scan Error", err)
                    return
                self.scanned_apps = apps
                values = [""] + [a.label for a in apps]
                self.start_app_combo.configure(values=values)
                self.runner.log("APPS", f"Loaded {len(apps)} app(s) for --start-app.")

            self.after(0, ui_update)

        self.runner.scan_device_apps(dev.serial, done)

    def _on_video_toggle(self) -> None:
        self._preview_record_stamp = datetime.now()
        self._sync_all_control_states()

    def _on_record_toggle(self) -> None:
        if self.record_enabled_var.get():
            if not self.record_dir_var.get().strip():
                self.record_dir_var.set(self.config_data.record_dir or default_recordings_dir())
            self._preview_record_stamp = datetime.now()
        self._sync_all_control_states()

    def _refresh_record_preview(self) -> None:
        self._preview_record_stamp = datetime.now()
        self._update_cli_preview()

    def _browse_record_dir(self) -> None:
        initial = self.record_dir_var.get().strip() or self.config_data.record_dir or str(Path.home())
        selected = filedialog.askdirectory(
            title="Select Folder for Recordings",
            initialdir=initial if Path(initial).exists() else str(Path.home()),
        )
        if not selected:
            return
        self.record_dir_var.set(selected)
        self.config_data.record_dir = selected
        save_config(self.config_data)
        self._refresh_record_preview()

    def _on_bitrate_slider_change(self, value: float) -> None:
        int_val = max(1, min(50, int(round(value))))
        self.video_bitrate_var.set(int_val)
        self.video_bitrate_text_var.set(str(int_val))

    def _on_bitrate_entry_change(self, _event: Any = None) -> None:
        raw = self.video_bitrate_text_var.get().strip()
        if raw.isdigit():
            val = max(1, min(50, int(raw)))
            self.video_bitrate_var.set(val)
            self.bitrate_slider.set(val)

    def _on_bitrate_entry_blur(self, _event: Any = None) -> None:
        raw = self.video_bitrate_text_var.get().strip()
        val = max(1, min(50, int(raw))) if raw.isdigit() else 8
        self.video_bitrate_var.set(val)
        self.video_bitrate_text_var.set(str(val))
        self.bitrate_slider.set(val)

    def _on_video_codec_change(self, _codec: str) -> None:
        self._populate_video_encoder_dropdown()
        self._update_cli_preview()

    def _on_audio_codec_change(self, _codec: str) -> None:
        self._populate_audio_encoder_dropdown()
        self._sync_all_control_states()

    def _on_audio_dup_toggle(self) -> None:
        if self.audio_dup_var.get():
            self.audio_source_var.set("playback")
        self._sync_all_control_states()

    def _on_camera_id_selected(self, choice: str) -> None:
        if choice != "Auto":
            self.camera_facing_var.set("Auto")
        self._update_cli_preview()

    def _on_camera_facing_selected(self, choice: str) -> None:
        if choice != "Auto":
            self.camera_id_var.set("Auto")
        self._update_cli_preview()

    def _on_audio_bitrate_menu_change(self, choice: str) -> None:
        if choice in AUDIO_BITRATE_OPTIONS:
            self.audio_bitrate_slider.set(AUDIO_BITRATE_OPTIONS.index(choice))

    def _on_audio_bitrate_slider_change(self, value: float) -> None:
        idx = max(0, min(len(AUDIO_BITRATE_OPTIONS) - 1, int(round(value))))
        self.audio_bitrate_var.set(AUDIO_BITRATE_OPTIONS[idx])

    def _collect_settings(self) -> dict[str, Any]:
        return {
            "disable_video": self.disable_video_var.get(),
            "video_source": self.video_source_var.get(),
            "max_size": self.max_size_var.get(),
            "custom_max_size": self.custom_max_size_var.get().strip(),
            "max_fps": self.max_fps_var.get(),
            "video_bit_rate": self.video_bitrate_var.get(),
            "video_codec": self.video_codec_var.get(),
            "video_encoder": self.video_encoder_var.get(),
            "display_id": self.display_id_var.get(),
            "new_display_enabled": self.new_display_enabled_var.get(),
            "new_display_spec": self.new_display_spec_var.get().strip(),
            "start_app": self.start_app_var.get().strip(),
            "no_vd_destroy_content": self.no_vd_destroy_var.get(),
            "no_vd_system_decorations": self.no_vd_decor_var.get(),
            "crop": self.crop_var.get().strip(),
            "camera_id": self.camera_id_var.get(),
            "camera_facing": self.camera_facing_var.get(),
            "camera_size": self.camera_size_var.get().strip(),
            "camera_ar": self.camera_ar_var.get().strip(),
            "camera_fps": self.camera_fps_var.get().strip(),
            "camera_high_speed": self.camera_high_speed_var.get(),
            "capture_orientation": self.capture_ori_var.get(),
            "lock_capture_orientation": self.lock_capture_ori_var.get(),
            "display_orientation": self.display_ori_var.get(),
            "angle": self.angle_var.get().strip(),
            "video_buffer": self.video_buffer_var.get().strip(),
            "print_fps": self.print_fps_var.get(),
            "no_downsize_on_error": self.no_downsize_var.get(),
            "no_mipmaps": self.no_mipmaps_var.get(),
            "enable_audio": self.enable_audio_var.get(),
            "audio_codec": self.audio_codec_var.get(),
            "audio_bit_rate": self.audio_bitrate_var.get(),
            "audio_source": self.audio_source_var.get(),
            "use_custom_audio_encoder": self.use_custom_audio_encoder_var.get(),
            "audio_encoder": self.audio_encoder_var.get(),
            "audio_dup": self.audio_dup_var.get(),
            "audio_buffer": self.audio_buffer_var.get().strip(),
            "audio_output_buffer": self.audio_output_buffer_var.get().strip(),
            "require_audio": self.require_audio_var.get(),
            "no_control": self.no_control_var.get(),
            "otg_mode": self.otg_mode_var.get(),
            "keyboard_mode": self.keyboard_mode_var.get(),
            "prefer_text": self.prefer_text_var.get(),
            "raw_key_events": self.raw_key_events_var.get(),
            "no_key_repeat": self.no_key_repeat_var.get(),
            "mouse_mode": self.mouse_mode_var.get(),
            "mouse_bind": self.mouse_bind_var.get().strip(),
            "no_mouse_hover": self.no_mouse_hover_var.get(),
            "gamepad_mode": self.gamepad_mode_var.get(),
            "stay_awake": self.stay_awake_var.get(),
            "turn_screen_off": self.turn_screen_off_var.get(),
            "show_touches": self.show_touches_var.get(),
            "power_off_on_close": self.power_off_on_close_var.get(),
            "no_power_on": self.no_power_on_var.get(),
            "screen_off_timeout": self.screen_off_timeout_var.get().strip(),
            "no_clipboard_autosync": self.no_clipboard_autosync_var.get(),
            "legacy_paste": self.legacy_paste_var.get(),
            "shortcut_mod": self.shortcut_mod_var.get(),
            "always_on_top": self.always_on_top_var.get(),
            "window_borderless": self.window_borderless_var.get(),
            "fullscreen": self.fullscreen_var.get(),
            "disable_screensaver": self.disable_screensaver_var.get(),
            "no_window": self.no_window_var.get(),
            "window_title": self.window_title_var.get().strip(),
            "window_x": self.window_x_var.get().strip(),
            "window_y": self.window_y_var.get().strip(),
            "window_width": self.window_width_var.get().strip(),
            "window_height": self.window_height_var.get().strip(),
            "render_driver": self.render_driver_var.get(),
            "record_enabled": self.record_enabled_var.get(),
            "record_dir": self.record_dir_var.get().strip(),
            "record_format": self.record_format_var.get(),
            "record_orientation": self.record_ori_var.get(),
            "time_limit": self.time_limit_var.get().strip(),
            "no_playback": self.no_playback_var.get(),
            "no_video_playback": self.no_video_playback_var.get(),
            "no_audio_playback": self.no_audio_playback_var.get(),
            "push_target": self.push_target_var.get().strip(),
            "port_range": self.port_range_var.get().strip(),
            "force_adb_forward": self.force_adb_forward_var.get(),
            "kill_adb_on_close": self.kill_adb_on_close_var.get(),
            "pause_on_exit": self.pause_on_exit_var.get(),
            "verbosity": self.verbosity_var.get(),
            "extra_flags": self.extra_flags_var.get().strip(),
        }

    def _apply_preset(self, preset_name: str) -> None:
        cfg = self.preset_manager.get(preset_name)
        self._suppress_preview_update = True
        try:
            self.disable_video_var.set(bool(cfg["disable_video"]))
            self.video_source_var.set(cfg["video_source"])
            self.video_source_seg.set(cfg["video_source"])
            self.max_size_var.set(cfg["max_size"])
            self.custom_max_size_var.set(cfg["custom_max_size"])
            self.max_fps_var.set(cfg["max_fps"])

            br = int(cfg["video_bit_rate"])
            self.video_bitrate_var.set(br)
            self.video_bitrate_text_var.set(str(br))
            self.bitrate_slider.set(br)

            self.video_codec_var.set(cfg["video_codec"])
            self.video_codec_seg.set(cfg["video_codec"])
            self._populate_video_encoder_dropdown()
            self.video_encoder_var.set(cfg["video_encoder"])

            self.display_id_var.set(cfg["display_id"])
            self.new_display_enabled_var.set(bool(cfg["new_display_enabled"]))
            self.new_display_spec_var.set(cfg["new_display_spec"])
            self.start_app_var.set(cfg["start_app"])
            self.no_vd_destroy_var.set(bool(cfg["no_vd_destroy_content"]))
            self.no_vd_decor_var.set(bool(cfg["no_vd_system_decorations"]))
            self.crop_var.set(cfg["crop"])

            self.camera_id_var.set(cfg["camera_id"])
            self.camera_facing_var.set(cfg["camera_facing"])
            self.camera_size_var.set(cfg["camera_size"])
            self.camera_ar_var.set(cfg["camera_ar"])
            self.camera_fps_var.set(cfg["camera_fps"])
            self.camera_high_speed_var.set(bool(cfg["camera_high_speed"]))

            self.capture_ori_var.set(cfg["capture_orientation"])
            self.lock_capture_ori_var.set(bool(cfg["lock_capture_orientation"]))
            self.display_ori_var.set(cfg["display_orientation"])
            self.angle_var.set(cfg["angle"])
            self.video_buffer_var.set(cfg["video_buffer"])
            self.print_fps_var.set(bool(cfg["print_fps"]))
            self.no_downsize_var.set(bool(cfg["no_downsize_on_error"]))
            self.no_mipmaps_var.set(bool(cfg["no_mipmaps"]))

            self.enable_audio_var.set(bool(cfg["enable_audio"]))
            self.audio_codec_var.set(cfg["audio_codec"])
            self._populate_audio_encoder_dropdown()
            self.audio_bitrate_var.set(cfg["audio_bit_rate"])
            if cfg["audio_bit_rate"] in AUDIO_BITRATE_OPTIONS:
                self.audio_bitrate_slider.set(AUDIO_BITRATE_OPTIONS.index(cfg["audio_bit_rate"]))
            self.audio_source_var.set(cfg["audio_source"])
            self.use_custom_audio_encoder_var.set(bool(cfg["use_custom_audio_encoder"]))
            self.audio_encoder_var.set(cfg["audio_encoder"])
            self.audio_dup_var.set(bool(cfg["audio_dup"]))
            self.audio_buffer_var.set(cfg["audio_buffer"])
            self.audio_output_buffer_var.set(cfg["audio_output_buffer"])
            self.require_audio_var.set(bool(cfg["require_audio"]))

            self.no_control_var.set(bool(cfg["no_control"]))
            self.otg_mode_var.set(bool(cfg["otg_mode"]))
            self.keyboard_mode_var.set(cfg["keyboard_mode"])
            self.prefer_text_var.set(bool(cfg["prefer_text"]))
            self.raw_key_events_var.set(bool(cfg["raw_key_events"]))
            self.no_key_repeat_var.set(bool(cfg["no_key_repeat"]))
            self.mouse_mode_var.set(cfg["mouse_mode"])
            self.mouse_bind_var.set(cfg["mouse_bind"])
            self.no_mouse_hover_var.set(bool(cfg["no_mouse_hover"]))
            self.gamepad_mode_var.set(cfg["gamepad_mode"])
            self.stay_awake_var.set(bool(cfg["stay_awake"]))
            self.turn_screen_off_var.set(bool(cfg["turn_screen_off"]))
            self.show_touches_var.set(bool(cfg["show_touches"]))
            self.power_off_on_close_var.set(bool(cfg["power_off_on_close"]))
            self.no_power_on_var.set(bool(cfg["no_power_on"]))
            self.screen_off_timeout_var.set(cfg["screen_off_timeout"])
            self.no_clipboard_autosync_var.set(bool(cfg["no_clipboard_autosync"]))
            self.legacy_paste_var.set(bool(cfg["legacy_paste"]))
            self.shortcut_mod_var.set(cfg["shortcut_mod"])

            self.always_on_top_var.set(bool(cfg["always_on_top"]))
            self.window_borderless_var.set(bool(cfg["window_borderless"]))
            self.fullscreen_var.set(bool(cfg["fullscreen"]))
            self.disable_screensaver_var.set(bool(cfg["disable_screensaver"]))
            self.no_window_var.set(bool(cfg["no_window"]))
            self.window_title_var.set(cfg["window_title"])
            self.window_x_var.set(cfg["window_x"])
            self.window_y_var.set(cfg["window_y"])
            self.window_width_var.set(cfg["window_width"])
            self.window_height_var.set(cfg["window_height"])
            self.render_driver_var.set(cfg["render_driver"])
            self.record_enabled_var.set(bool(cfg["record_enabled"]))
            preset_dir = str(cfg.get("record_dir", "")).strip()
            self.record_dir_var.set(
                preset_dir or self.config_data.record_dir or default_recordings_dir()
            )
            self.record_format_var.set(cfg["record_format"])
            self.record_ori_var.set(cfg["record_orientation"])
            self.time_limit_var.set(cfg["time_limit"])
            self.no_playback_var.set(bool(cfg["no_playback"]))
            self.no_video_playback_var.set(bool(cfg["no_video_playback"]))
            self.no_audio_playback_var.set(bool(cfg["no_audio_playback"]))

            self.push_target_var.set(cfg["push_target"])
            self.port_range_var.set(cfg["port_range"])
            self.force_adb_forward_var.set(bool(cfg["force_adb_forward"]))
            self.kill_adb_on_close_var.set(bool(cfg["kill_adb_on_close"]))
            self.pause_on_exit_var.set(cfg["pause_on_exit"])
            self.verbosity_var.set(cfg["verbosity"])
            self.extra_flags_var.set(cfg["extra_flags"])
        finally:
            self._suppress_preview_update = False

        self._preview_record_stamp = datetime.now()
        self._sync_all_control_states()

        self.config_data.last_preset = preset_name
        save_config(self.config_data)
        self.delete_preset_btn.configure(
            state="disabled" if self.preset_manager.is_builtin(preset_name) else "normal"
        )

    def _save_preset_dialog(self) -> None:
        dialog = ctk.CTkInputDialog(text="Enter a name for this preset:", title="Save Preset")
        name = dialog.get_input()
        if not name or not name.strip():
            return
        saved_name = self.preset_manager.save_preset(name.strip(), self._collect_settings())
        names = self.preset_manager.names()
        self.preset_menu.configure(values=names)
        self.preset_var.set(saved_name)
        self.delete_preset_btn.configure(
            state="disabled" if self.preset_manager.is_builtin(saved_name) else "normal"
        )
        self.runner.log("PRESET", f"Saved preset '{saved_name}' to presets.json")

    def _delete_current_preset(self) -> None:
        current = self.preset_var.get()
        if self.preset_manager.is_builtin(current):
            messagebox.showinfo("Protected Preset", "Built-in default presets cannot be deleted.")
            return
        if not messagebox.askyesno("Delete Preset", f"Delete custom preset '{current}'?"):
            return
        if self.preset_manager.delete_preset(current):
            names = self.preset_manager.names()
            self.preset_menu.configure(values=names)
            self.preset_var.set(names[0])
            self._apply_preset(names[0])
            self.runner.log("PRESET", f"Deleted preset '{current}'.")

    def _update_cli_preview(self) -> None:
        if self._suppress_preview_update:
            return
        dev = self._selected_device()
        serial = dev.serial if dev else None
        device_label = dev.clean_model if dev else "device"
        settings = self._collect_settings()

        preview_record_path: Optional[str] = None
        if settings["record_enabled"] and settings["record_dir"]:
            preview_record_path = generate_recording_path(
                settings["record_dir"],
                device_label,
                settings,
                when=self._preview_record_stamp,
            )
            self.record_preview_label.configure(
                text=f"Next file: {Path(preview_record_path).name}"
            )
        else:
            self.record_preview_label.configure(
                text="Auto filename: generated automatically on each launch"
            )

        cmd = build_scrcpy_command(
            scrcpy_path=self.runner.scrcpy_path or "scrcpy.exe",
            serial=serial,
            settings=settings,
            resolved_record_path=preview_record_path,
            device_label=device_label,
        )
        text = format_command_for_display(cmd)
        self.cli_preview_box.configure(state="normal")
        self.cli_preview_box.delete("1.0", "end")
        self.cli_preview_box.insert("1.0", text)
        self.cli_preview_box.configure(state="disabled")

    def _copy_cli_command(self) -> None:
        cmd_text = self.cli_preview_box.get("1.0", "end").strip()
        if not cmd_text:
            return
        self.clipboard_clear()
        self.clipboard_append(cmd_text)
        self.copy_cmd_btn.configure(text="Copied")
        self.after(1500, lambda: self.copy_cmd_btn.configure(text="Copy Command"))

    def _launch_scrcpy(self) -> None:
        dev = self._selected_device()
        serial = dev.serial if dev else None
        settings = self._collect_settings()
        errors = validate_settings(self.runner.scrcpy_path, serial, settings)
        if errors:
            messagebox.showerror("Cannot Launch scrcpy", "\n\n".join(errors))
            return

        if settings["record_dir"]:
            self.config_data.record_dir = settings["record_dir"]
            save_config(self.config_data)

        label = dev.clean_model if dev else "USB OTG Device"
        try:
            self.runner.launch_session(
                serial=serial,
                device_label=label,
                settings=settings,
                on_exit=lambda _sid, _rc: self.after(0, self._refresh_session_list),
            )
            self._preview_record_stamp = datetime.now()
            self._update_cli_preview()
            self._refresh_session_list()
        except OSError as exc:
            messagebox.showerror("Launch Failed", str(exc))

    def _tick_sessions(self) -> None:
        self._refresh_session_list()
        self.after(1000, self._tick_sessions)

    def _refresh_session_list(self) -> None:
        self._render_sessions(self.runner.get_sessions())

    def _render_sessions(self, sessions: list[Any]) -> None:
        for child in self.sessions_scroll.winfo_children():
            child.destroy()

        self.sessions_title.configure(text=f"Active Sessions ({len(sessions)})")
        self.stop_all_btn.configure(state="normal" if sessions else "disabled")

        if not sessions:
            self._label(
                self.sessions_scroll,
                "No running scrcpy windows.\n\nYou can launch multiple devices simultaneously.",
                font=ctk.CTkFont(size=12),
                text_color=TEXT_MUTED,
                justify="left",
                wraplength=210,
            ).grid(row=0, column=0, padx=8, pady=18, sticky="nw")
            return

        for idx, session in enumerate(sessions):
            card = ctk.CTkFrame(self.sessions_scroll, corner_radius=8, fg_color=SUBTLE_BG)
            card.grid(row=idx, column=0, padx=2, pady=(0, 8), sticky="ew")
            card.grid_columnconfigure(0, weight=1)

            self._label(
                card,
                session.device_label,
                font=ctk.CTkFont(size=13, weight="bold"),
            ).grid(row=0, column=0, padx=10, pady=(8, 0), sticky="ew")

            self._label(
                card,
                f"{session.serial}  ·  PID {session.pid}  ·  {session.elapsed_formatted}",
                font=ctk.CTkFont(family="Consolas", size=11),
                text_color=TEXT_MUTED,
            ).grid(row=1, column=0, padx=10, pady=(2, 8), sticky="ew")

            ctk.CTkButton(
                card,
                text="Stop / Kill Session",
                height=28,
                fg_color="#DC2626",
                hover_color="#B91C1C",
                command=lambda sid=session.session_id: self._stop_session(sid),
            ).grid(row=2, column=0, padx=10, pady=(0, 10), sticky="ew")

    def _stop_session(self, session_id: str) -> None:
        self.runner.stop_session(session_id)
        self._refresh_session_list()

    def _stop_all_sessions(self) -> None:
        self.runner.stop_all_sessions()
        self._refresh_session_list()

    def _toggle_console_drawer(self) -> None:
        self.console_visible = not self.console_visible
        if self.console_visible:
            self.console_box.grid(row=1, column=0, pady=(6, 0), sticky="ew")
            self.console_toggle_btn.configure(text="Hide Console Logs")
        else:
            self.console_box.grid_forget()
            self.console_toggle_btn.configure(text="Show Console Logs")
        self.config_data.console_open = self.console_visible
        save_config(self.config_data)

    def _clear_logs(self) -> None:
        self.console_box.configure(state="normal")
        self.console_box.delete("1.0", "end")
        self.console_box.configure(state="disabled")

    def _poll_log_queue(self) -> None:
        lines: list[str] = []
        while True:
            try:
                lines.append(self.log_queue.get_nowait())
            except queue.Empty:
                break

        if lines:
            self.console_box.configure(state="normal")
            self.console_box.insert("end", "\n".join(lines) + "\n")
            self.console_box.see("end")
            self.console_box.configure(state="disabled")

        self.after(100, self._poll_log_queue)

    def _on_close(self) -> None:
        sessions = self.runner.get_sessions()
        if sessions:
            if not messagebox.askyesno(
                "Active Sessions Running",
                f"There are {len(sessions)} active scrcpy session(s). Stop them and exit?",
            ):
                return
            self.runner.stop_all_sessions()
        self.destroy()


def main() -> None:
    app = HubScrcpyApp()
    app.mainloop()


if __name__ == "__main__":
    main()
