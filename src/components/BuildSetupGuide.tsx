import React, { useState } from 'react';
import { Check, Copy, Download } from 'lucide-react';
import { PYINSTALLER_COMMAND } from '../utils/scrcpyConfig';

interface BuildSetupGuideProps {
  onDownloadZip: () => void;
}

const FLAG_MATRIX = [
  {
    control: 'Read-Only Mode',
    flag: '--no-control (-n)',
    notes: 'Blocks PC keyboard, mouse, clipboard, and power injection; auto-omits incompatible control flags.',
  },
  {
    control: 'Custom Audio Encoder',
    flag: '--audio-encoder=<name>',
    notes: 'Toggled explicitly; populated dynamically from scrcpy --list-encoders for opus, aac, and flac.',
  },
  {
    control: 'Audio Forwarding & Dup',
    flag: '--no-audio, --audio-dup, --audio-buffer',
    notes: 'Supports Android audio sources; --audio-dup automatically selects --audio-source=playback.',
  },
  {
    control: 'Video Quality & Encoder',
    flag: '--no-video, --max-size, --max-fps, --video-bit-rate, --video-encoder',
    notes: 'Supports H.264, H.265, AV1, custom resolutions, 1M–50M bitrate, and hardware encoder scanning.',
  },
  {
    control: 'Virtual Display & Apps',
    flag: '--new-display[=WxH/DPI], --start-app, --display-id',
    notes: 'Creates an independent secondary display with --list-displays & --list-apps scanners.',
  },
  {
    control: 'Camera Mirroring',
    flag: '--video-source=camera, --camera-id / --camera-facing',
    notes: 'Device camera streaming with --list-cameras scanner, size/AR/FPS, and high-speed capture.',
  },
  {
    control: 'Orientation & Buffering',
    flag: '--capture-orientation=[@]<val>, --display-orientation, --angle, --video-buffer',
    notes: 'Capture orientation locking with @ prefix, arbitrary angle rotation, and jitter buffering.',
  },
  {
    control: 'HID Input & Pure OTG',
    flag: '--keyboard, --mouse, --gamepad, --otg',
    notes: 'Supports sdk/uhid/aoa modes for gaming & physical input simulation; --otg runs over USB without ADB.',
  },
  {
    control: 'Window & Recording',
    flag: '--no-window, --record, --record-format, --time-limit, --no-playback',
    notes: 'Full geometry/render-driver controls plus folder-based recording with automatic timestamped filenames.',
  },
  {
    control: 'Connection & Advanced',
    flag: '--push-target, --port, --force-adb-forward, --verbosity',
    notes: 'Controls drag-and-drop push path, tunnel ports, ADB lifecycle, and verbatim custom extra flags.',
  },
];

export const BuildSetupGuide: React.FC<BuildSetupGuideProps> = ({ onDownloadZip }) => {
  const [copiedKey, setCopiedKey] = useState<string | null>(null);

  const copySnippet = async (key: string, text: string) => {
    try {
      await navigator.clipboard.writeText(text);
      setCopiedKey(key);
      window.setTimeout(() => setCopiedKey(null), 1600);
    } catch {
      // ignore
    }
  };

  const venvCommands = [
    'python -m venv .venv',
    '.\\.venv\\Scripts\\Activate.ps1',
    'python -m pip install -r requirements.txt',
    'python main.py',
  ].join('\n');

  const requirementsContent = [
    'customtkinter>=5.2.2',
    'packaging>=24.0',
    'darkdetect>=0.8.0',
  ].join('\n');

  return (
    <div className="space-y-6">
      <div className="grid grid-cols-1 lg:grid-cols-2 gap-4 items-stretch">
        <section className="rounded-lg border border-slate-200 dark:border-slate-800 bg-white dark:bg-[#111827] p-5 flex flex-col justify-between space-y-4">
          <div className="space-y-3">
            <h2 className="text-base font-semibold text-slate-900 dark:text-slate-100">
              1. Install Python Dependencies (Windows)
            </h2>
            <p className="text-sm text-slate-600 dark:text-slate-400 leading-relaxed">
              Extract the downloaded project archive on Windows, activate a virtual environment, and install with{' '}
              <code className="font-mono text-xs text-slate-900 dark:text-slate-200">
                python -m pip
              </code>{' '}
              so packages install cleanly inside <code className="font-mono text-xs">.venv</code>.
            </p>

            <div>
              <div className="flex items-center justify-between mb-1.5">
                <span className="font-mono text-xs text-slate-500 dark:text-slate-400">
                  requirements.txt
                </span>
                <button
                  type="button"
                  onClick={() => copySnippet('req', requirementsContent)}
                  className="inline-flex items-center gap-1 text-xs font-medium text-blue-600 dark:text-blue-400 hover:underline"
                >
                  {copiedKey === 'req' ? <Check className="w-3.5 h-3.5" /> : <Copy className="w-3.5 h-3.5" />}
                  {copiedKey === 'req' ? 'Copied' : 'Copy'}
                </button>
              </div>
              <pre className="rounded-md bg-[#0B0F17] text-slate-200 p-3.5 font-mono text-xs overflow-x-auto leading-6">
                {requirementsContent}
              </pre>
            </div>

            <div>
              <div className="flex items-center justify-between mb-1.5">
                <span className="font-mono text-xs text-slate-500 dark:text-slate-400">
                  PowerShell Quick Start
                </span>
                <button
                  type="button"
                  onClick={() => copySnippet('venv', venvCommands)}
                  className="inline-flex items-center gap-1 text-xs font-medium text-blue-600 dark:text-blue-400 hover:underline"
                >
                  {copiedKey === 'venv' ? <Check className="w-3.5 h-3.5" /> : <Copy className="w-3.5 h-3.5" />}
                  {copiedKey === 'venv' ? 'Copied' : 'Copy'}
                </button>
              </div>
              <pre className="rounded-md bg-[#0B0F17] text-slate-200 p-3.5 font-mono text-xs overflow-x-auto leading-6">
                {venvCommands}
              </pre>
            </div>
          </div>

          <div className="pt-2">
            <button
              type="button"
              onClick={onDownloadZip}
              className="inline-flex items-center gap-2 px-4 py-2 text-xs font-semibold rounded-md bg-blue-600 text-white hover:bg-blue-700 transition-colors whitespace-nowrap"
            >
              <Download className="w-3.5 h-3.5" />
              Download Complete Python Project (.zip)
            </button>
          </div>
        </section>

        <section className="rounded-lg border border-slate-200 dark:border-slate-800 bg-white dark:bg-[#111827] p-5 space-y-4">
          <div className="space-y-2">
            <h2 className="text-base font-semibold text-slate-900 dark:text-slate-100">
              2. Compile Standalone Windows .exe (No Console Popup)
            </h2>
            <p className="text-sm text-slate-600 dark:text-slate-400 leading-relaxed">
              Install PyInstaller (<code className="font-mono text-xs">python -m pip install pyinstaller</code>) and run the command below (or{' '}
              <code className="font-mono text-xs">.\build_exe.bat</code>) to build{' '}
              <code className="font-mono text-xs">dist\HUBscrcpy.exe</code>.
            </p>
          </div>

          <div>
            <div className="flex items-center justify-between mb-1.5">
              <span className="font-mono text-xs text-slate-500 dark:text-slate-400">
                PyInstaller Command
              </span>
              <button
                type="button"
                onClick={() => copySnippet('pyi', PYINSTALLER_COMMAND)}
                className="inline-flex items-center gap-1 text-xs font-medium text-blue-600 dark:text-blue-400 hover:underline"
              >
                {copiedKey === 'pyi' ? <Check className="w-3.5 h-3.5" /> : <Copy className="w-3.5 h-3.5" />}
                {copiedKey === 'pyi' ? 'Copied' : 'Copy Command'}
              </button>
            </div>
            <pre className="rounded-md bg-[#0B0F17] text-sky-300 p-3.5 font-mono text-xs overflow-x-auto whitespace-pre-wrap break-all leading-6">
              {PYINSTALLER_COMMAND}
            </pre>
          </div>

          <dl className="divide-y divide-slate-100 dark:divide-slate-800 text-xs">
            <div className="py-2 flex items-start justify-between gap-4">
              <dt className="font-mono text-slate-900 dark:text-slate-100 shrink-0">--onefile</dt>
              <dd className="text-slate-600 dark:text-slate-400 text-right">
                Packages the Python runtime and all 4 modules into one portable .exe.
              </dd>
            </div>
            <div className="py-2 flex items-start justify-between gap-4">
              <dt className="font-mono text-slate-900 dark:text-slate-100 shrink-0">--windowed</dt>
              <dd className="text-slate-600 dark:text-slate-400 text-right">
                Suppresses the Windows console window; subprocesses also pass CREATE_NO_WINDOW.
              </dd>
            </div>
            <div className="py-2 flex items-start justify-between gap-4">
              <dt className="font-mono text-slate-900 dark:text-slate-100 shrink-0">
                --collect-all customtkinter
              </dt>
              <dd className="text-slate-600 dark:text-slate-400 text-right">
                Bundles CustomTkinter JSON theme files and font assets required at runtime.
              </dd>
            </div>
            <div className="py-2 flex items-start justify-between gap-4">
              <dt className="font-mono text-slate-900 dark:text-slate-100 shrink-0">
                config.json &amp; presets.json
              </dt>
              <dd className="text-slate-600 dark:text-slate-400 text-right">
                Stored beside the .exe using sys.frozen detection with backward-compatible schema migration.
              </dd>
            </div>
          </dl>
        </section>
      </div>

      <section className="rounded-lg border border-slate-200 dark:border-slate-800 bg-white dark:bg-[#111827] overflow-hidden">
        <div className="px-5 py-3.5 border-b border-slate-200 dark:border-slate-800">
          <h2 className="text-sm font-semibold text-slate-900 dark:text-slate-100">
            3. scrcpy CLI Flag Reference
          </h2>
          <p className="text-xs text-slate-500 dark:text-slate-400 mt-0.5">
            Exact flags constructed and validated by <code className="font-mono">scrcpy_runner.py</code> during launch.
          </p>
        </div>

        <div className="overflow-x-auto">
          <table className="w-full text-left border-collapse text-xs">
            <thead>
              <tr className="border-b border-slate-200 dark:border-slate-800 bg-slate-50 dark:bg-[#161E2E] text-slate-600 dark:text-slate-400">
                <th className="py-2.5 px-5 font-semibold">Feature Group</th>
                <th className="py-2.5 px-5 font-semibold">Generated Flags</th>
                <th className="py-2.5 px-5 font-semibold">Behavior &amp; Conflict Handling</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-100 dark:divide-slate-800">
              {FLAG_MATRIX.map((row) => (
                <tr
                  key={row.control}
                  className="hover:bg-slate-50 dark:hover:bg-[#161E2E]/60 transition-colors"
                >
                  <td className="py-2.5 px-5 font-medium text-slate-900 dark:text-slate-100 whitespace-nowrap">
                    {row.control}
                  </td>
                  <td className="py-2.5 px-5 font-mono text-blue-700 dark:text-blue-400 whitespace-nowrap">
                    {row.flag}
                  </td>
                  <td className="py-2.5 px-5 text-slate-600 dark:text-slate-400">
                    {row.notes}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </section>
    </div>
  );
};
