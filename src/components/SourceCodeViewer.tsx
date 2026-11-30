import React, { useMemo, useState } from 'react';
import { Check, Copy, Download, FileCode2, FileText } from 'lucide-react';
import { PYTHON_PROJECT_FILES, ProjectSourceFile } from '../data/projectFiles';
import { triggerFileDownload } from '../utils/zipBuilder';

export const SourceCodeViewer: React.FC = () => {
  const [selectedFilename, setSelectedFilename] = useState<string>(
    PYTHON_PROJECT_FILES[0].filename
  );
  const [copied, setCopied] = useState(false);

  const activeFile: ProjectSourceFile = useMemo(
    () =>
      PYTHON_PROJECT_FILES.find((f) => f.filename === selectedFilename) ||
      PYTHON_PROJECT_FILES[0],
    [selectedFilename]
  );

  const lines = useMemo(() => activeFile.content.split('\n'), [activeFile.content]);

  const handleCopyFile = async () => {
    try {
      await navigator.clipboard.writeText(activeFile.content);
      setCopied(true);
      window.setTimeout(() => setCopied(false), 1600);
    } catch {
      // ignore
    }
  };

  const handleDownloadSingle = () => {
    const blob = new Blob([activeFile.content], { type: 'text/plain;charset=utf-8' });
    triggerFileDownload(blob, activeFile.filename);
  };

  return (
    <div className="grid grid-cols-1 lg:grid-cols-12 gap-4 items-stretch">
      {/* Left File Explorer */}
      <aside className="lg:col-span-3 rounded-lg border border-slate-200 dark:border-slate-800 bg-white dark:bg-[#111827] overflow-hidden flex flex-col">
        <div className="px-4 py-3 border-b border-slate-200 dark:border-slate-800">
          <h2 className="text-sm font-semibold text-slate-900 dark:text-slate-100">
            Python Project Files
          </h2>
          <p className="text-xs text-slate-500 dark:text-slate-400 mt-0.5 tabular-nums">
            {PYTHON_PROJECT_FILES.length} files · Modular CustomTkinter app
          </p>
        </div>

        <nav className="p-2 space-y-1 flex-1" aria-label="Python source files">
          {PYTHON_PROJECT_FILES.map((file) => {
            const active = file.filename === activeFile.filename;
            const Icon = file.language === 'python' ? FileCode2 : FileText;
            return (
              <button
                key={file.filename}
                type="button"
                onClick={() => {
                  setSelectedFilename(file.filename);
                  setCopied(false);
                }}
                className={`w-full text-left px-3 py-2.5 rounded-md transition-colors flex items-start gap-2.5 ${
                  active
                    ? 'bg-blue-600 text-white'
                    : 'text-slate-700 dark:text-slate-300 hover:bg-slate-100 dark:hover:bg-[#161E2E]'
                }`}
              >
                <Icon className="w-4 h-4 mt-0.5 shrink-0" />
                <div className="min-w-0 flex-1">
                  <div className="font-mono text-xs font-semibold truncate">
                    {file.filename}
                  </div>
                  <div
                    className={`text-[11px] font-mono tabular-nums mt-0.5 ${
                      active ? 'text-blue-100' : 'text-slate-500 dark:text-slate-400'
                    }`}
                  >
                    {file.lines} lines · {(file.bytes / 1024).toFixed(1)} KB
                  </div>
                </div>
              </button>
            );
          })}
        </nav>
      </aside>

      {/* Right Code Panel */}
      <section className="lg:col-span-9 rounded-lg border border-slate-200 dark:border-slate-800 bg-white dark:bg-[#111827] overflow-hidden flex flex-col">
        <div className="px-4 py-3 border-b border-slate-200 dark:border-slate-800 flex flex-wrap items-center justify-between gap-3">
          <div className="min-w-0">
            <h3 className="font-mono text-sm font-semibold text-slate-900 dark:text-slate-100">
              {activeFile.filename}
            </h3>
            <p className="text-xs text-slate-500 dark:text-slate-400 mt-0.5">
              {activeFile.summary}
            </p>
          </div>

          <div className="flex items-center gap-2 shrink-0">
            <button
              type="button"
              onClick={handleCopyFile}
              className="inline-flex items-center gap-1.5 px-3 py-1.5 text-xs font-medium rounded-md border border-slate-200 dark:border-slate-700 bg-slate-50 dark:bg-[#161E2E] text-slate-800 dark:text-slate-200 hover:bg-slate-100 dark:hover:bg-slate-800 transition-colors whitespace-nowrap shrink-0"
            >
              {copied ? (
                <>
                  <Check className="w-3.5 h-3.5 text-emerald-600 dark:text-emerald-400" />
                  Copied
                </>
              ) : (
                <>
                  <Copy className="w-3.5 h-3.5" />
                  Copy File
                </>
              )}
            </button>
            <button
              type="button"
              onClick={handleDownloadSingle}
              className="inline-flex items-center gap-1.5 px-3 py-1.5 text-xs font-medium rounded-md bg-slate-900 dark:bg-slate-100 text-white dark:text-slate-950 hover:bg-slate-800 dark:hover:bg-white transition-colors whitespace-nowrap shrink-0"
            >
              <Download className="w-3.5 h-3.5" />
              Download {activeFile.filename}
            </button>
          </div>
        </div>

        <div className="bg-[#0B0F17] text-slate-200 overflow-auto max-h-[680px] flex-1">
          <table className="w-full border-collapse font-mono text-xs leading-6">
            <tbody>
              {lines.map((line, index) => (
                <tr key={index} className="hover:bg-slate-800/35">
                  <td className="select-none text-right pr-4 pl-4 text-slate-600 w-12 align-top tabular-nums border-r border-slate-800/70">
                    {index + 1}
                  </td>
                  <td className="pl-4 pr-6 whitespace-pre text-slate-200">{line || ' '}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </section>
    </div>
  );
};
