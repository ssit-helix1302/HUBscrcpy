from __future__ import annotations

import os
import sys
from pathlib import Path
from typing import Optional

APP_DIR = Path(__file__).resolve().parent


def _verify_local_assets() -> tuple[Path, Path, Optional[Path]]:
    scrcpy_dir = APP_DIR / "scrcpy"
    is_win = sys.platform == "win32"
    required = ("scrcpy.exe", "adb.exe", "scrcpy-server") if is_win else ("scrcpy", "adb", "scrcpy-server")
    missing = [name for name in required if not (scrcpy_dir / name).is_file()]
    if missing:
        raise FileNotFoundError(
            f"Missing {', '.join(missing)} in {scrcpy_dir}. "
            "Extract the complete official scrcpy release into python_app/scrcpy/ before building."
        )

    if is_win and not any(scrcpy_dir.glob("*.dll")):
        raise FileNotFoundError(
            f"No .dll files found in {scrcpy_dir}. "
            "Copy all .dll files from the official scrcpy release into python_app/scrcpy/."
        )

    assets_dir = APP_DIR / "assets"
    icon_file = assets_dir / "icon.ico"
    if is_win and not icon_file.is_file():
        raise FileNotFoundError(f"Missing icon file: {icon_file}")

    return scrcpy_dir, assets_dir, icon_file if icon_file.is_file() else None


def build_executable() -> int:
    try:
        scrcpy_dir, assets_dir, icon_file = _verify_local_assets()
    except FileNotFoundError as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 1

    try:
        import PyInstaller.__main__ as pyinstaller_main
    except ImportError:
        print(
            "PyInstaller is not installed. Run: python -m pip install pyinstaller",
            file=sys.stderr,
        )
        return 1

    is_win = sys.platform == "win32"
    version_file = APP_DIR / "version_info.txt"

    args = [
        "--noconfirm",
        "--onefile",
        "--noupx",
        "--windowed",
        "--name",
        "HUBscrcpy",
    ]
    if is_win and icon_file is not None:
        args.append(f"--icon={icon_file}")
    if is_win and version_file.is_file():
        args.append(f"--version-file={version_file}")

    args.extend(
        [
            "--add-data",
            f"{assets_dir}{os.pathsep}assets",
            "--add-data",
            f"{scrcpy_dir}{os.pathsep}scrcpy",
            "--collect-all",
            "customtkinter",
            "--hidden-import",
            "darkdetect",
            "--hidden-import",
            "packaging",
            "--distpath",
            str(APP_DIR / "dist"),
            "--workpath",
            str(APP_DIR / "build"),
            "--specpath",
            str(APP_DIR),
            str(APP_DIR / "main.py"),
        ]
    )

    out_name = "HUBscrcpy.exe" if is_win else "HUBscrcpy"
    print(f"Building standalone single-file {out_name} with PyInstaller...")
    pyinstaller_main.run(args)
    print(f"Build complete: {APP_DIR / 'dist' / out_name}")
    return 0


def main() -> int:
    return build_executable()


if __name__ == "__main__":
    raise SystemExit(main())
