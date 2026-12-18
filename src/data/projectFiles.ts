import mainPy from '../../python_app/main.py?raw';
import scrcpyRunnerPy from '../../python_app/scrcpy_runner.py?raw';
import presetsPy from '../../python_app/presets.py?raw';
import configPy from '../../python_app/config.py?raw';
import requirementsTxt from '../../python_app/requirements.txt?raw';
import buildExeBat from '../../python_app/build_exe.bat?raw';
import readmeMd from '../../README.md?raw';
import changelogTxt from '../../CHANGELOG.txt?raw';

export interface ProjectSourceFile {
  filename: string;
  language: 'python' | 'text' | 'batch' | 'markdown';
  summary: string;
  content: string;
  lines: number;
  bytes: number;
}

function makeFile(
  filename: string,
  language: ProjectSourceFile['language'],
  summary: string,
  content: string
): ProjectSourceFile {
  const normalized = content.replace(/\r\n/g, '\n');
  return {
    filename,
    language,
    summary,
    content: normalized,
    lines: normalized.trimEnd().split('\n').length,
    bytes: new TextEncoder().encode(normalized).length,
  };
}

export const PYTHON_PROJECT_FILES: ProjectSourceFile[] = [
  makeFile(
    'main.py',
    'python',
    'CustomTkinter desktop GUI with Device Manager, 5 configuration tabs, Presets, Live CLI, Active Sessions, and Console Drawer.',
    mainPy
  ),
  makeFile(
    'scrcpy_runner.py',
    'python',
    'Subprocess runner, ADB parser, Wireless ADB helpers, encoder/display/camera/app scanners, auto-filename recorder, and session manager.',
    scrcpyRunnerPy
  ),
  makeFile(
    'presets.py',
    'python',
    'Preset schema, 6 built-in profiles, and presets.json persistence.',
    presetsPy
  ),
  makeFile(
    'config.py',
    'python',
    'Auto-detection of scrcpy.exe & adb.exe in CWD or PATH, recordings folder default, and config.json storage.',
    configPy
  ),
  makeFile(
    'requirements.txt',
    'text',
    'Python package dependencies: customtkinter, packaging, and darkdetect.',
    requirementsTxt
  ),
  makeFile(
    'build_exe.bat',
    'batch',
    'Windows PyInstaller build script producing dist\\HUBscrcpy.exe with bundled CustomTkinter assets.',
    buildExeBat
  ),
  makeFile(
    'README.md',
    'markdown',
    'Setup instructions, wireless ADB usage, virtual environment commands, and standalone build guide.',
    readmeMd
  ),
  makeFile(
    'CHANGELOG.txt',
    'text',
    'Release notes and recent changes for HUBscrcpy.',
    changelogTxt
  ),
];
