import { useState, useRef, useEffect } from 'react';
import { apiUrl } from '../lib/api';
import { LogoMark, Wordmark } from './Logo';

const RESOLUTION_OPTIONS = [
  { id: 'original', label: '🏆 Full quality (up to 1080×1920)', badge: 'Best Quality' },
  { id: '720p', label: '🌟 720p HD (Fast & High Quality)', badge: 'Recommended' },
  { id: '480p', label: '⚡ 480p SD (Standard Quality)', badge: 'Balanced' },
  { id: '360p', label: '📱 360p Mobile (Fast Share)', badge: 'Compact' },
  { id: '240p', label: '💾 240p Ultra Compact', badge: 'Smallest File' },
];

const ICON = 'w-8 h-8 grid place-items-center text-slate-200 disabled:text-slate-600 hover:bg-slate-800 disabled:hover:bg-transparent rounded-lg cursor-pointer disabled:cursor-not-allowed';
const PLAIN = 'shrink-0 inline-flex items-center gap-1.5 px-3 h-9 bg-slate-800 hover:bg-slate-700 text-slate-100 text-sm font-semibold rounded-xl border border-slate-700 whitespace-nowrap cursor-pointer';
const ITEM = 'w-full flex items-center justify-between gap-3 px-3 py-2.5 rounded-xl text-left font-semibold text-slate-100 hover:bg-slate-800 cursor-pointer';

export default function EditorHeader({
  projectName,
  onProjectNameChange,
  canUndo,
  canRedo,
  onUndo,
  onRedo,
  onExportSrt,
  onExportVideo,
  exportOptions = RESOLUTION_OPTIONS,
  onExportPremiere,
  isExportingVideo,
  onNewProject,
  onSaveProject,
  saveStatus,
  autoSaveEnabled,
  onToggleAutoSave,
  lastSavedTime,
}) {
  const [pickedRes, setSelectedRes] = useState('original');
  const selectedRes = exportOptions.some((o) => o.id === pickedRes) ? pickedRes : exportOptions[0].id;
  const [showDropdown, setShowDropdown] = useState(false);
  const dropdownRef = useRef(null);
  const [showMenu, setShowMenu] = useState(false);
  const menuRef = useRef(null);

  // Close dropdown on outside click
  useEffect(() => {
    const handleClickOutside = (e) => {
      if (dropdownRef.current && !dropdownRef.current.contains(e.target)) {
        setShowDropdown(false);
      }
      if (menuRef.current && !menuRef.current.contains(e.target)) setShowMenu(false);
    };
    document.addEventListener('mousedown', handleClickOutside);
    return () => document.removeEventListener('mousedown', handleClickOutside);
  }, []);

  return (
    <header className="h-14 bg-slate-900 border-b border-slate-700 px-2 sm:px-3 flex items-center gap-1.5 sm:gap-2.5 shrink-0 select-none z-30 relative">
      <button onClick={onNewProject} title="Back to your videos" aria-label="Back to your videos"
        className="shrink-0 w-9 h-9 rounded-xl bg-slate-800 hover:bg-slate-700 text-slate-200 flex items-center justify-center cursor-pointer border border-slate-700">
        <svg className="w-4 h-4" fill="none" stroke="currentColor" viewBox="0 0 24 24"><path strokeLinecap="round" strokeLinejoin="round" strokeWidth="2.5" d="M15 19l-7-7 7-7" /></svg>
      </button>
      <button onClick={onNewProject} title="REELIX, back to your videos" aria-label="REELIX, back to your videos" className="shrink-0 hidden sm:flex items-center gap-2 cursor-pointer hover:brightness-110">
        <LogoMark className="w-8 h-8" />
        <span className="hidden xl:inline-flex"><Wordmark className="text-base" /></span>
      </button>

      <input type="text" value={projectName} onChange={(e) => onProjectNameChange(e.target.value)} aria-label="Project name"
        className="min-w-0 flex-1 max-w-64 bg-transparent text-sm font-bold text-slate-100 focus:bg-slate-800/60 hover:bg-slate-800/50 px-2 py-1.5 rounded-lg border border-transparent focus:border-slate-600 outline-none truncate" />

      <div className="shrink-0 flex items-center bg-slate-950/60 border border-slate-700 rounded-xl p-0.5">
        <button onClick={onUndo} disabled={!canUndo} title="Undo (Ctrl+Z)" aria-label="Undo" className={ICON}>
          <svg className="w-4 h-4" fill="none" stroke="currentColor" viewBox="0 0 24 24"><path strokeLinecap="round" strokeLinejoin="round" strokeWidth="2.2" d="M3 10h10a8 8 0 018 8v2M3 10l6 6m-6-6l6-6" /></svg>
        </button>
        <button onClick={onRedo} disabled={!canRedo} title="Redo (Ctrl+Shift+Z)" aria-label="Redo" className={ICON}>
          <svg className="w-4 h-4" fill="none" stroke="currentColor" viewBox="0 0 24 24"><path strokeLinecap="round" strokeLinejoin="round" strokeWidth="2.2" d="M21 10H11a8 8 0 00-8 8v2m18-10l-6 6m6-6l-6-6" /></svg>
        </button>
      </div>

      <span aria-live="polite" className="hidden lg:block text-xs text-slate-400 whitespace-nowrap">
        {saveStatus === 'saving' ? 'Saving…' : lastSavedTime ? `Saved ${lastSavedTime}` : ''}
      </span>
      <div className="flex-1 hidden lg:block" />

      {/* Wide screens show these, narrower ones keep them in the menu */}
      <button onClick={onExportPremiere} title="The same cuts on your original footage, for Premiere Pro (File > Import) or DaVinci Resolve" className={`${PLAIN} max-xl:hidden`}>Premiere XML</button>
      <button onClick={onExportSrt} title="Captions as a subtitle file" className={`${PLAIN} max-xl:hidden`}>Download SRT</button>

      <div className="relative shrink-0" ref={menuRef}>
        <button onClick={() => setShowMenu(!showMenu)} aria-expanded={showMenu} aria-haspopup="menu" title="Save and more" aria-label="More" className={PLAIN}>
          <span className="max-sm:hidden">More</span>
          <span className="sm:hidden text-lg leading-none" aria-hidden="true">⋯</span>
          <svg className="w-3.5 h-3.5 max-sm:hidden" fill="none" stroke="currentColor" viewBox="0 0 24 24"><path strokeLinecap="round" strokeLinejoin="round" strokeWidth="2.5" d="M19 9l-7 7-7-7" /></svg>
        </button>
        {showMenu && (
          <div role="menu" className="absolute right-0 top-full mt-2 w-64 panel-3d rounded-2xl p-2 z-50 text-sm">
            <button role="menuitem" className={ITEM} title="Save Project to Supabase Cloud & Local Backup" onClick={() => { setShowMenu(false); onSaveProject?.(false); }}>Save project</button>
            <button role="menuitemcheckbox" aria-checked={autoSaveEnabled} className={ITEM} onClick={onToggleAutoSave}>
              Auto save
              <span className={`w-10 h-6 rounded-full p-0.5 transition-colors ${autoSaveEnabled ? 'bg-emerald-400' : 'bg-slate-600'}`}><span className={`block w-5 h-5 rounded-full bg-slate-950 transition-transform ${autoSaveEnabled ? 'translate-x-4' : ''}`} /></span>
            </button>
            <button role="menuitem" className={`${ITEM} xl:hidden`} onClick={() => { setShowMenu(false); onExportPremiere(); }}>Premiere XML</button>
            <button role="menuitem" className={`${ITEM} xl:hidden`} onClick={() => { setShowMenu(false); onExportSrt(); }}>Download SRT</button>
            <button role="menuitem" className={ITEM} title="Supabase Cloud Sync Status" onClick={async () => {
            try {
              const res = await fetch(apiUrl('/api/supabase/status'));
              const data = await res.json();
              if (data.configured) {
                alert(`⚡ Supabase Connection Status:\n\n${data.status}`);
              } else {
                alert(`⚡ Supabase Connection Setup:\n\n1. Open your .env file\n2. Add your SUPABASE_URL and SUPABASE_ANON_KEY\n3. Run the backend SQL script from backend/data/supabase_schema.sql`);
              }
            } catch (err) {
              alert('Could not connect to backend Supabase status API.');
            }
            }}>Supabase status</button>
          </div>
        )}
      </div>

        {/* Multi-Resolution Export Button & Dropdown */}
        <div className="relative shrink-0" ref={dropdownRef}>
          <div className="flex items-center rounded-xl btn-film btn-film-sm">
            {/* Primary Action Button */}
            <button
              onClick={() => onExportVideo(selectedRes)}
              disabled={isExportingVideo}
              className="pl-3 pr-2 sm:pr-2.5 h-9 text-sm font-black flex items-center gap-1.5 cursor-pointer whitespace-nowrap disabled:opacity-60"
            >
              {isExportingVideo ? (
                <>
                  <div className="w-3.5 h-3.5 border-2 border-slate-950 border-t-transparent rounded-full animate-spin" />
                  Exporting<span className="hidden sm:inline"> {selectedRes}</span>…
                </>
              ) : (
                <>
                  <svg className="w-3.5 h-3.5" fill="none" stroke="currentColor" viewBox="0 0 24 24">
                    <path strokeLinecap="round" strokeLinejoin="round" strokeWidth="2.5" d="M15 10l4.553-2.276A1 1 0 0121 8.618v6.764a1 1 0 01-1.447.894L15 14M5 18h8a2 2 0 002-2V8a2 2 0 00-2-2H5a2 2 0 00-2 2v8a2 2 0 002 2z" />
                  </svg>
                  Export<span className="hidden sm:inline"> {selectedRes === 'original' ? 'full quality' : selectedRes}</span>
                </>
              )}
            </button>

            {/* Resolution Selector Dropdown Trigger */}
            <button
              onClick={() => setShowDropdown(!showDropdown)}
              disabled={isExportingVideo}
              title="Choose another size" aria-label="Choose another size"
              className="px-2 h-9 border-l border-[#96233f]/40 cursor-pointer disabled:opacity-60"
            >
              <svg className="w-3.5 h-3.5" fill="none" stroke="currentColor" viewBox="0 0 24 24">
                <path strokeLinecap="round" strokeLinejoin="round" strokeWidth="2.5" d="M19 9l-7 7-7-7" />
              </svg>
            </button>
          </div>

          {/* Resolution Options Popover Menu */}
          {showDropdown && (
            <div className="absolute right-0 top-full mt-2 w-72 max-w-[calc(100vw-1rem)] panel-3d rounded-2xl p-2 z-50 space-y-1">
              <div className="px-2 py-1 text-sm font-bold text-slate-300">
                Export size
              </div>
              {exportOptions.map((opt) => (
                <button
                  key={opt.id}
                  onClick={() => {
                    setSelectedRes(opt.id);
                    setShowDropdown(false);
                    onExportVideo(opt.id);
                  }}
                  className={`w-full text-left px-2.5 py-2 rounded-lg text-xs font-semibold flex items-center justify-between transition-all cursor-pointer ${
                    selectedRes === opt.id
                      ? 'bg-emerald-500/20 text-emerald-300 border border-emerald-500/40'
                      : 'text-slate-300 hover:bg-slate-800 hover:text-slate-100'
                  }`}
                >
                  <span className="truncate">{opt.label}</span>
                  <span className={`text-[10px] px-1.5 py-0.5 rounded font-mono font-bold shrink-0 ${
                    selectedRes === opt.id ? 'bg-emerald-500 text-slate-950' : 'bg-slate-800 text-slate-400'
                  }`}>
                    {opt.badge}
                  </span>
                </button>
              ))}
            </div>
          )}
        </div>
    </header>
  );
}

