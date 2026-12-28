/**
 * REELIX — Upload Screen Component
 * Polished studio dropzone with target language selection, stage indicators, and backend connectivity manager
 */

import { useState, useEffect, useRef } from 'react';
import ProgressCard from './ProgressCard';
import BackendSettingsModal from './BackendSettingsModal';
import SavedProjects from './SavedProjects';
import DropStage from './DropStage';
import Logo from './Logo';
import StyleChoice from './StyleChoice';
import LookChoice from './LookChoice';
import StudioCode from './StudioCode';
import VideosLeft from './VideosLeft';
import { goHome } from '../lib/route';
import { apiFetch, connect, serverInfo, signedIn, signOut, stayAwake, studioAgain, whoAmI } from '../lib/api';

const SPOKEN_LANGUAGES = ['Tamil', 'English', 'Hindi', 'Malayalam', 'Telugu', 'Kannada', 'Bengali'];
const TARGET_LANGUAGES = [
  'Tanglish',
  'Tamil',
  'English',
  'Hindi',
  'Malayalam',
  'Telugu',
  'Kannada',
  'Bengali',
  'Arabic',
  'French',
  'Spanish',
  'German',
  'Japanese',
  'Chinese',
];

export default function UploadScreen({ onUploadStart, onOpenSaved, onCancel, title, isProcessing, currentStage, progress, error }) {
  const [selectedFile, setSelectedFile] = useState(null);
  const [spokenLang, setSpokenLang] = useState('Tamil');
  const [targetLang, setTargetLang] = useState('Tanglish');
  const [options, setOptions] = useState({ silence: true, min_silence_frames: 5, fillers: true, mistakes: true });
  const [keyterms, setKeyterms] = useState('');
  const [engines, setEngines] = useState(null);
  const [clients, setClients] = useState([]);
  const [look, setLook] = useState(''); // of the client's titles; always starts with the client's own
  const [client, setClient] = useState(() => localStorage.getItem('reelix_client') || '');
  const [dragActive, setDragActive] = useState(false);
  const [isSettingsOpen, setIsSettingsOpen] = useState(false);
  const [backendStatus, setBackendStatus] = useState('checking'); // 'checking' | 'online' | 'offline'

  const refreshBackendHealth = async () => {
    setBackendStatus('checking');
    const online = await connect({ anew: true });
    setBackendStatus(online ? 'online' : 'offline');
    if (online) {
      apiFetch('/api/clients').then((r) => (r.ok ? r.json() : [])).then(setClients).catch(() => setClients([]));
      apiFetch('/api/engines').then((r) => (r.ok ? r.json() : null)).then(setEngines).catch(() => setEngines(null));
    }
  };

  useEffect(() => {
    refreshBackendHealth();
  }, []);

  // Awake while somebody is here, and woken at once when they come back to this page
  const atWork = useRef(isProcessing);
  useEffect(() => { atWork.current = isProcessing; });
  useEffect(() => stayAwake(() => { if (!atWork.current) refreshBackendHealth(); }), []); // a running job looks after itself
  // On the backup server only because the studio did not wake in time: change over as soon as it does
  useEffect(() => {
    if (backendStatus !== 'online' || isProcessing || serverInfo().private || !serverInfo().hasPass) return undefined;
    const timer = setInterval(async () => { if (!document.hidden && await studioAgain()) refreshBackendHealth(); }, 30000);
    return () => clearInterval(timer);
  }, [backendStatus, isProcessing]);

  // Never stay "offline": keep looking until the server is back.
  useEffect(() => {
    if (backendStatus !== 'offline') return undefined;
    const timer = setTimeout(refreshBackendHealth, 5000);
    return () => clearTimeout(timer);
  }, [backendStatus]);

  const handleFileChange = (e) => {
    if (e.target.files && e.target.files[0]) {
      setSelectedFile(e.target.files[0]);
    }
  };

  const handleDragOver = (e) => {
    e.preventDefault();
    setDragActive(true);
  };

  const handleDragLeave = () => {
    setDragActive(false);
  };

  const handleDrop = (e) => {
    e.preventDefault();
    setDragActive(false);
    if (e.dataTransfer.files && e.dataTransfer.files[0]) {
      setSelectedFile(e.dataTransfer.files[0]);
    }
  };

  const handleSubmit = () => {
    if (selectedFile) {
      onUploadStart(selectedFile, spokenLang, targetLang, chosen && look ? { ...options, title_look: look } : options, keyterms, clients.some((c) => c.id === client) ? client : '');
    }
  };

  const chosen = clients.find((c) => c.id === client);
  const field = 'w-full bg-slate-950 border border-slate-600 rounded-xl px-3.5 py-2.5 text-sm text-slate-100 font-semibold cursor-pointer disabled:opacity-50 disabled:cursor-not-allowed focus:outline-none focus:border-marigold';
  const cutting = [options.silence && 'silences', options.mistakes && 'bloopers and stammers', options.fillers && 'umms'].filter(Boolean);

  return (
    <div className="h-dvh overflow-y-auto overflow-x-hidden bg-slate-950 text-slate-100 relative">
      <div className="leaks" aria-hidden="true" />

      <header className="relative z-10 max-w-6xl mx-auto px-4 sm:px-6 pt-4 sm:pt-5 flex items-center justify-between gap-3">
        <button type="button" onClick={() => { if (!isProcessing) goHome(); }} disabled={isProcessing} aria-label="REELIX, to the first page" className="cursor-pointer disabled:cursor-default"><Logo /></button>
        <div className="flex items-center gap-2 min-w-0">
        {signedIn() && !isProcessing && <button type="button" onClick={signOut} title={whoAmI() === 'password' ? 'Signed in with the backup password' : `Signed in as ${whoAmI()}`} className="shrink-0 h-9 px-3.5 rounded-full border border-slate-600 bg-slate-900/70 hover:bg-slate-800 text-sm font-bold text-slate-100 cursor-pointer">Sign out</button>}
        <button
          onClick={() => setIsSettingsOpen(true)}
          title="Server connection and settings"
          className={`inline-flex items-center gap-2 px-3.5 py-2 rounded-full text-sm font-bold border cursor-pointer min-w-0 ${
            backendStatus === 'online' ? 'bg-emerald-950/70 border-emerald-500/50 text-emerald-200 hover:bg-emerald-900'
              : backendStatus === 'checking' ? 'bg-marigold/10 border-marigold/50 text-marigold'
                : 'bg-hotpink/15 border-hotpink/60 text-rose-200 hover:bg-hotpink/25'}`}
        >
          <span className={`shrink-0 w-2.5 h-2.5 rounded-full ${backendStatus === 'online' ? 'bg-emerald-400' : backendStatus === 'checking' ? 'bg-marigold animate-pulse' : 'bg-hotpink animate-pulse'}`} />
          <span className="truncate">
            {backendStatus === 'online'
              ? serverInfo().private ? 'Online (private studio)' : 'Online'
              : backendStatus === 'checking' ? serverInfo().hasPass ? 'Waking your studio…' : 'Connecting, can take a minute' : 'Offline, tap to set up'}
          </span>
        </button>
        </div>
      </header>

      <div className={`relative z-10 mx-auto px-4 sm:px-6 pt-3 sm:pt-4 pb-10 ${isProcessing ? 'max-w-3xl' : 'max-w-6xl'}`}>
      {!isProcessing && (
        <h1 className="font-display font-black text-slate-50 text-[clamp(1.35rem,3.1vw,2.3rem)] leading-[1.12] tracking-[-0.02em] text-balance mb-3 sm:mb-4">
          Drop a raw take. Get a finished reel.
        </h1>
      )}
      {!isProcessing && <VideosLeft online={backendStatus === 'online'} />}
      <div className={isProcessing ? '' : 'flex flex-col lg:flex-row items-stretch lg:items-start gap-5 lg:gap-6'}>
      <div className="flex-1 min-w-0 panel-3d rounded-[28px] p-4 sm:p-5 relative">
        {!isProcessing ? (
          <>
            <input id="video-input" type="file" accept="video/*,.mkv,.mov,.mts" className="hidden" onChange={handleFileChange} />
            <DropStage file={selectedFile} dragActive={dragActive} onPick={() => document.getElementById('video-input').click()}
              onDragOver={handleDragOver} onDragLeave={handleDragLeave} onDrop={handleDrop} />

            {backendStatus === 'online' && <StudioCode info={serverInfo()} onOpen={refreshBackendHealth} />}

            {clients.length > 0 && (
              <StyleChoice clients={clients} value={chosen ? client : ''} onChange={(id) => { setClient(id); localStorage.setItem('reelix_client', id); }} />
            )}
            {chosen && (
              <details className="mt-3 rounded-2xl border border-slate-700 bg-slate-950/40">
                <summary className="px-4 py-3 text-sm font-bold text-slate-200 cursor-pointer">Title style <span className="font-medium text-slate-400">for {chosen.name}. The usual one is chosen; open to pick another.</span></summary>
                <div className="px-3 pb-3"><LookChoice client={client} value={look} onChange={setLook} label="Title style" wide /></div>
              </details>
            )}

            <div className="grid grid-cols-1 sm:grid-cols-2 xl:grid-cols-[1fr_1fr_1.25fr] gap-3 mt-4">
              <label className="block">
                <span className="block text-sm font-bold text-slate-200 mb-1.5">Spoken language</span>
                <select value={spokenLang} disabled={Boolean(chosen)} onChange={(e) => setSpokenLang(e.target.value)} className={field}>
                  {SPOKEN_LANGUAGES.map((l) => (
                    <option key={l} value={l}>{l === 'Tamil' ? 'Tamil / Tanglish' : l}</option>
                  ))}
                  <option value="Auto Detect">Auto detect</option>
                </select>
              </label>
              <label className="block">
                <span className="block text-sm font-bold text-slate-200 mb-1.5">Caption language</span>
                <select value={targetLang} disabled={Boolean(chosen)} onChange={(e) => setTargetLang(e.target.value)} className={field}>
                  {TARGET_LANGUAGES.map((l) => (
                    <option key={l} value={l}>{l}</option>
                  ))}
                </select>
              </label>
              <label className="block sm:col-span-2 xl:col-span-1">
                <span className="block text-sm font-bold text-slate-200 mb-1.5">Names and brands <span className="font-medium text-slate-400">(optional)</span></span>
                <input type="text" value={keyterms} onChange={(e) => setKeyterms(e.target.value)} placeholder="Kaushik, Premiere Pro"
                  aria-label="Names and brands in this video, comma separated, so they are spelled right" title="So they are spelled right in the captions and titles"
                  className="w-full bg-slate-950 border border-slate-600 rounded-xl px-3.5 py-2.5 text-sm text-slate-100 placeholder:text-slate-500 focus:outline-none focus:border-marigold" />
              </label>
            </div>
            {chosen && <p className="mt-1.5 text-sm text-slate-400">{chosen.name} brings its own languages.</p>}

            {/* Rough cut options: the usual ones are set, so they stay folded */}
            <details className="group mt-3 rounded-xl border border-slate-700 bg-slate-950/50">
              <summary className="flex items-center justify-between gap-3 px-4 py-3 cursor-pointer list-none text-sm rounded-xl [&::-webkit-details-marker]:hidden">
                <span className="min-w-0"><b className="text-slate-100">Rough cut</b> <span className="text-slate-400">{cutting.length ? `removes ${cutting.join(', ')}` : 'removes nothing'}</span></span>
                <span className="shrink-0 font-bold text-emerald-300 group-open:hidden">Change</span>
                <span className="shrink-0 font-bold text-emerald-300 hidden group-open:inline">Close</span>
              </summary>
              <div className="px-4 pb-4 space-y-3 text-sm text-slate-200">
                <div className="flex flex-wrap gap-x-6 gap-y-3">
                  {[['silence', 'Trim silences'], ['mistakes', 'Bloopers, retakes, stammers'], ['fillers', 'Umm, uh, அ…']].map(([key, label]) => (
                    <label key={key} className="flex items-center gap-2 cursor-pointer py-1">
                      <input type="checkbox" className="accent-emerald-400 w-5 h-5" checked={options[key]}
                        onChange={(e) => setOptions({ ...options, [key]: e.target.checked })} />
                      {label}
                    </label>
                  ))}
                </div>
                <label className={`flex items-center gap-2 ${options.silence ? '' : 'opacity-40'}`}>
                  Cut pauses of
                  <input type="number" min="2" max="30" disabled={!options.silence} value={options.min_silence_frames}
                    onChange={(e) => setOptions({ ...options, min_silence_frames: e.target.value === '' ? '' : Number(e.target.value) })}
                    className="w-16 bg-slate-950 border border-slate-600 rounded-lg px-2 py-1 text-slate-100 tabular-nums focus:outline-none focus:border-marigold" />
                  frames or longer
                </label>
              </div>
            </details>

            {engines && !engines.gemini && (
              <p className="mt-4 text-sm text-amber-200 bg-amber-500/10 border border-amber-500/30 rounded-xl px-4 py-3 leading-relaxed">
                {!engines.speech_ready
                  ? 'No API key yet. Add a free GEMINI_API_KEY to the .env file to start.'
                  : !engines.ai_ready
                    ? 'Running without an AI reviewer: only clear stammers are cut and Tanglish uses built-in spelling. Add GEMINI_API_KEY to .env for better results.'
                    : 'Add a free GEMINI_API_KEY to .env so the AI can listen for retakes.'}
              </p>
            )}

            {/* Error Message with Contextual Fix Action */}
            {error && (
              <div className="mt-4 p-4 bg-red-500/10 border border-red-500/30 rounded-2xl text-xs text-red-400 space-y-2">
                <div className="flex items-start gap-2">
                  <span className="text-base leading-none">⚠</span>
                  <span className="flex-1 leading-relaxed font-medium">{error}</span>
                </div>
                {(error.includes('405') ||
                  error.includes('backend') ||
                  error.includes('Network') ||
                  error.includes('connect')) && (
                  <div className="pt-2 flex flex-wrap gap-2 border-t border-red-500/20">
                    <button
                      onClick={() => setIsSettingsOpen(true)}
                      className="px-3 py-1.5 bg-red-500/20 hover:bg-red-500/30 text-red-200 font-bold rounded-lg border border-red-500/40 text-xs transition-all cursor-pointer"
                    >
                      ⚙️ Configure Backend Server
                    </button>
                    <a
                      href="http://localhost:5173"
                      target="_blank"
                      rel="noreferrer"
                      className="px-3 py-1.5 bg-slate-800 hover:bg-slate-700 text-slate-200 font-bold rounded-lg text-xs transition-all flex items-center gap-1"
                    >
                      Launch Local Editor (http://localhost:5173) ↗
                    </a>
                  </div>
                )}
              </div>
            )}

            {/* Always in reach, however long the page is */}
            <div className="sticky bottom-0 -mx-4 sm:-mx-5 px-4 sm:px-5 pt-4 pb-3 -mb-4 sm:-mb-5 rounded-b-[28px] bg-[linear-gradient(0deg,var(--color-slate-900)_72%,transparent)] z-10">
              <button onClick={handleSubmit} disabled={!selectedFile} className="btn-film w-full py-3.5 rounded-2xl text-base font-black cursor-pointer disabled:cursor-not-allowed">
                {!selectedFile ? 'Choose a video to start' : chosen ? `Make the ${chosen.name} edit` : 'Cut and caption'}
              </button>
            </div>
          </>
        ) : (
          <ProgressCard title={title || selectedFile?.name || 'Your video'} stage={currentStage} progress={progress} onCancel={onCancel}
            steps={title ? null : chosen ? 'client' : 'own'} />
        )}
      </div>
      {!isProcessing && <SavedProjects online={backendStatus === 'online'} clients={clients} onOpen={onOpenSaved} />}
      </div>
      </div>

      {/* Backend Connection Modal */}
      <BackendSettingsModal
        isOpen={isSettingsOpen}
        onClose={() => setIsSettingsOpen(false)}
        onSave={() => refreshBackendHealth()}
      />
    </div>
  );
}
