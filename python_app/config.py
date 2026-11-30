from __future__ import annotations

import json
import os
import shutil
import sys
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Optional


def _exe_dir() -> Path:
    nuitka_parent = os.environ.get("NUITKA_ONEFILE_PARENT")
    if nuitka_parent:
        return Path(nuitka_parent).resolve()
    if getattr(sys, "frozen", False):
        return Path(sys.executable).resolve().parent
    if "__compiled__" in globals():
        return Path(sys.argv[0]).resolve().parent
    return Path(__file__).resolve().parent


def get_bundle_dir() -> Path:
    meipass = getattr(sys, "_MEIPASS", None)
    if getattr(sys, "frozen", False) and meipass:
        return Path(meipass).resolve()
    if getattr(sys, "frozen", False):
        internal_dir = _exe_dir() / "_internal"
        if internal_dir.is_dir():
            return internal_dir.resolve()
        return _exe_dir()
    return Path(__file__).resolve().parent


def get_resource_path(relative_path: str) -> Path:
    raw_bases = (
        get_bundle_dir(),
        Path(__file__).resolve().parent,
        _exe_dir() / "_internal",
        _exe_dir(),
    )
    for base in raw_bases:
        candidate = base / relative_path
        if candidate.exists():
            return candidate
    return get_bundle_dir() / relative_path


def config_dir() -> Path:
    base = os.environ.get("LOCALAPPDATA") or str(Path.home())
    target = Path(base) / "HUBscrcpy"
    target.mkdir(parents=True, exist_ok=True)
    return target


def config_path() -> Path:
    return config_dir() / "config.json"


def default_recordings_dir() -> str:
    return str(Path.home() / "Videos" / "HUBscrcpy")


@dataclass
class AppConfig:
    scrcpy_folder: str = ""
    record_dir: str = field(default_factory=default_recordings_dir)
    appearance_mode: str = "Dark"
    last_ip_port: str = ""
    last_preset: str = "Balanced (8M, 60fps)"
    console_open: bool = False


def _exe_names(base_name: str) -> tuple[str, ...]:
    if os.name == "nt":
        return (f"{base_name}.exe", base_name)
    return (base_name, f"{base_name}.exe")


def _find_in_folder(folder: Path, base_name: str) -> Optional[str]:
    if not folder or not folder.is_dir():
        return None
    for name in _exe_names(base_name):
        candidate = folder / name
        if candidate.is_file():
            return str(candidate.resolve())
    return None


def _has_both_binaries(folder: Path) -> bool:
    return bool(_find_in_folder(folder, "scrcpy") and _find_in_folder(folder, "adb"))


def _has_bundled_scrcpy(folder: Path) -> bool:
    return _has_both_binaries(folder) and (folder / "scrcpy-server").is_file()


def _same_path(a: Path, b: Path) -> bool:
    try:
        return a.resolve() == b.resolve()
    except OSError:
        return str(a) == str(b)


def get_bundled_scrcpy_dir() -> Optional[Path]:
    raw_candidates = [
        get_bundle_dir() / "scrcpy",
        Path(__file__).resolve().parent / "scrcpy",
        _exe_dir() / "_internal" / "scrcpy",
        _exe_dir() / "scrcpy",
    ]
    candidates: list[Path] = []
    for folder in raw_candidates:
        if not any(_same_path(c, folder) for c in candidates):
            candidates.append(folder)

    for folder in candidates:
        if _has_bundled_scrcpy(folder):
            return folder.resolve()
    return None


def migrate_legacy_data() -> list[str]:
    messages: list[str] = []
    legacy_dir = _exe_dir()
    target_dir = config_dir()

    if _same_path(legacy_dir, target_dir):
        return messages

    for filename in ("config.json", "presets.json"):
        old_file = legacy_dir / filename
        new_file = target_dir / filename
        if old_file.is_file() and not new_file.exists():
            try:
                shutil.move(str(old_file), str(new_file))
                messages.append(f"Migrated {filename} from {legacy_dir} to {target_dir}")
            except OSError as exc:
                messages.append(f"Could not migrate {filename}: {exc}")

    return messages


def load_config() -> AppConfig:
    cfg = AppConfig()
    should_persist = False
    cfg_file = config_path()

    if cfg_file.exists():
        try:
            raw = json.loads(cfg_file.read_text(encoding="utf-8"))
            if isinstance(raw, dict):
                cfg = AppConfig(
                    scrcpy_folder=str(raw.get("scrcpy_folder", "")),
                    record_dir=str(raw.get("record_dir", "")).strip() or default_recordings_dir(),
                    appearance_mode=str(raw.get("appearance_mode", "Dark")),
                    last_ip_port=str(raw.get("last_ip_port", "")),
                    last_preset=str(raw.get("last_preset", "Balanced (8M, 60fps)")),
                    console_open=bool(raw.get("console_open", False)),
                )
        except (OSError, json.JSONDecodeError):
            pass

    # Clear stale or ephemeral bundled temp paths so standalone --onefile launches always resolve cleanly
    saved_folder = cfg.scrcpy_folder.strip()
    if saved_folder:
        saved_path = Path(saved_folder)
        bundled = get_bundled_scrcpy_dir()
        if not _has_both_binaries(saved_path) or (
            bundled is not None and _same_path(saved_path, bundled)
        ):
            cfg.scrcpy_folder = ""
            should_persist = True

    if should_persist:
        try:
            save_config(cfg)
        except OSError:
            pass

    return cfg


def save_config(config: AppConfig) -> None:
    cfg_file = config_path()
    cfg_file.parent.mkdir(parents=True, exist_ok=True)
    cfg_file.write_text(
        json.dumps(asdict(config), indent=2, ensure_ascii=False),
        encoding="utf-8",
    )


def resolve_binaries(custom_folder: str = "") -> tuple[Optional[str], Optional[str], str]:
    search_dirs: list[tuple[Path, str]] = []
    bundled = get_bundled_scrcpy_dir()

    custom_path = Path(custom_folder.strip()) if custom_folder.strip() else None
    if custom_path is not None and _has_both_binaries(custom_path):
        if bundled is not None and _same_path(custom_path, bundled):
            search_dirs.append((bundled, "Bundled"))
        else:
            search_dirs.append((custom_path, "Custom Folder"))

    if bundled is not None and not any(_same_path(p, bundled) for p, _ in search_dirs):
        search_dirs.append((bundled, "Bundled"))

    cwd = Path.cwd()
    exe_dir = _exe_dir()
    search_dirs.append((cwd, "Working Directory"))
    if not _same_path(exe_dir, cwd):
        search_dirs.append((exe_dir, "App Directory"))

    scrcpy_path: Optional[str] = None
    adb_path: Optional[str] = None
    source_label = "Not Found"

    for folder, label in search_dirs:
        if not scrcpy_path:
            found = _find_in_folder(folder, "scrcpy")
            if found:
                scrcpy_path = found
                source_label = label
        if not adb_path:
            found = _find_in_folder(folder, "adb")
            if found:
                adb_path = found
                if source_label == "Not Found":
                    source_label = label

    if not scrcpy_path:
        which_scrcpy = shutil.which("scrcpy")
        if which_scrcpy:
            scrcpy_path = str(Path(which_scrcpy).resolve())
            source_label = "System PATH"

    if not adb_path:
        which_adb = shutil.which("adb")
        if which_adb:
            adb_path = str(Path(which_adb).resolve())
            if source_label == "Not Found":
                source_label = "System PATH"

    return scrcpy_path, adb_path, source_label
