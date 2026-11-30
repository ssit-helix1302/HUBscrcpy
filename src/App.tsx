import { useEffect, useState } from 'react';
import { Download } from 'lucide-react';
import { BuildSetupGuide } from './components/BuildSetupGuide';
import { LauncherWorkbench } from './components/LauncherWorkbench';
import { SourceCodeViewer } from './components/SourceCodeViewer';
import { PYTHON_PROJECT_FILES } from './data/projectFiles';
import { createZipBlob, triggerFileDownload } from './utils/zipBuilder';

type WorkspaceView = 'launcher' | 'source' | 'build';

export default function App() {
  const [view, setView] = useState<WorkspaceView>('launcher');
  const [isDark, setIsDark] = useState(true);

  useEffect(() => {
    const root = document.documentElement;
    if (isDark) {
      root.classList.add('dark');
    } else {
      root.classList.remove('dark');
    }
  }, [isDark]);

  const handleDownloadProjectZip = () => {
    const entries = PYTHON_PROJECT_FILES.map((file) => ({
      name: `HUBscrcpy/${file.filename}`,
      content: file.content,
    }));
    const blob = createZipBlob(entries);
    triggerFileDownload(blob, 'HUBscrcpy.zip');
  };

  return (
    <div className="min-h-screen bg-[#F8FAFC] dark:bg-[#0B0F17] text-[#0F172A] dark:text-[#F1F5F9] flex flex-col">
      <header className="sticky top-0 z-20 border-b border-slate-200 dark:border-slate-800 bg-white/95 dark:bg-[#0B0F17]/95 backdrop-blur-sm">
        <div className="max-w-[1380px] mx-auto px-4 sm:px-6 h-14 flex items-center justify-between gap-8">
          <button
            type="button"
            onClick={() => setView('launcher')}
            className="text-base font-bold tracking-tight text-slate-900 dark:text-slate-100 whitespace-nowrap shrink-0"
          >
            HUBscrcpy
          </button>

          <nav className="flex items-center gap-6 text-sm font-medium" aria-label="Primary">
            {(
              [
                { id: 'launcher', label: 'Launcher' },
                { id: 'source', label: 'Python Source' },
                { id: 'build', label: 'Build & Setup' },
              ] as const
            ).map((item) => {
              const active = view === item.id;
              return (
                <button
                  key={item.id}
                  type="button"
                  onClick={() => setView(item.id)}
                  className={`py-1 border-b-2 transition-colors whitespace-nowrap shrink-0 ${
                    active
                      ? 'border-blue-600 text-slate-900 dark:text-white font-semibold'
                      : 'border-transparent text-slate-600 dark:text-slate-400 hover:text-slate-900 dark:hover:text-slate-200'
                  }`}
                >
                  {item.label}
                </button>
              );
            })}
          </nav>

          <div className="flex items-center shrink-0">
            <button
              type="button"
              onClick={handleDownloadProjectZip}
              className="inline-flex items-center gap-2 px-4 py-2 text-xs font-semibold rounded-md bg-blue-600 text-white hover:bg-blue-700 transition-colors whitespace-nowrap shrink-0"
            >
              <Download className="w-3.5 h-3.5" />
              Download Project (.zip)
            </button>
          </div>
        </div>
      </header>

      <main className="flex-1 max-w-[1380px] w-full mx-auto px-4 sm:px-6 py-5">
        {view === 'launcher' && (
          <LauncherWorkbench
            isDark={isDark}
            onToggleTheme={() => setIsDark((prev) => !prev)}
          />
        )}
        {view === 'source' && <SourceCodeViewer />}
        {view === 'build' && (
          <BuildSetupGuide onDownloadZip={handleDownloadProjectZip} />
        )}
      </main>
    </div>
  );
}
