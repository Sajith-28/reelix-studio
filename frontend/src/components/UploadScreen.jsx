/**
 * REELIX — Upload Screen Component
 * Polished studio dropzone with target language selection, stage indicators, and backend connectivity manager
 */

import { useState, useEffect } from 'react';
import ProgressCard from './ProgressCard';
import BackendSettingsModal from './BackendSettingsModal';
import SavedProjects from './SavedProjects';
import StudioCode from './StudioCode';
import { apiFetch, connect, serverInfo } from '../lib/api';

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
  const [client, setClient] = useState(() => localStorage.getItem('reelix_client') || '');
  const [dragActive, setDragActive] = useState(false);
  const [isSettingsOpen, setIsSettingsOpen] = useState(false);
  const [hasSaved, setHasSaved] = useState(false);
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
      onUploadStart(selectedFile, spokenLang, targetLang, options, keyterms, clients.some((c) => c.id === client) ? client : '');
    }
  };

  return (
    <div className="h-screen overflow-y-auto bg-slate-950 text-slate-100 px-4 py-8 relative overflow-x-hidden">
      {/* Background Studio Cybernetic Gradients & Mesh */}
      <div className="absolute top-1/4 left-1/2 -translate-x-1/2 -translate-y-1/2 w-[700px] h-[700px] bg-emerald-500/10 rounded-full blur-[150px] pointer-events-none" />
      <div className="absolute bottom-10 right-10 w-[500px] h-[500px] bg-cyan-500/10 rounded-full blur-[140px] pointer-events-none" />
      <div className="absolute top-10 left-10 w-96 h-96 bg-purple-500/5 rounded-full blur-[130px] pointer-events-none" />

      {/* Brand Header */}
      <div className="text-center mb-6 relative z-10 max-w-3xl mx-auto">
        <div className="flex flex-wrap items-center justify-center gap-2 mb-3">
          <div className="inline-flex items-center gap-2 bg-emerald-500/10 border border-emerald-500/30 px-3.5 py-1.5 rounded-full text-emerald-400 text-xs font-extrabold tracking-wider uppercase shadow-lg shadow-emerald-500/10">
            <span className="w-2 h-2 rounded-full bg-emerald-400 animate-ping" />
            <span>REELIX STUDIO AI PIPELINE</span>
            <span className="text-[10px] px-2 py-0.5 rounded bg-emerald-500/20 text-emerald-300 font-mono font-bold border border-emerald-500/30">
              ROUGH CUT &bull; TANGLISH
            </span>
          </div>

          {/* Backend Connection Status Pill */}
          <button
            onClick={() => setIsSettingsOpen(true)}
            title="Configure Backend API Server (FastAPI / FFmpeg)"
            className={`inline-flex items-center gap-1.5 px-3 py-1.5 rounded-full text-xs font-semibold border transition-all cursor-pointer backdrop-blur-md ${
              backendStatus === 'online'
                ? 'bg-emerald-950/60 border-emerald-500/40 text-emerald-300 hover:bg-emerald-900/60'
                : 'bg-rose-950/60 border-rose-500/40 text-rose-300 hover:bg-rose-900/60 animate-pulse'
            }`}
          >
            <span
              className={`w-2 h-2 rounded-full ${
                backendStatus === 'online'
                  ? 'bg-emerald-400 animate-pulse'
                  : 'bg-rose-500'
              }`}
            />
            <span>
              {backendStatus === 'online'
                ? serverInfo().private ? 'Backend: Online (private studio)' : 'Backend: Online'
                : backendStatus === 'checking'
                ? 'Connecting, can take a minute...'
                : 'Backend Offline (Click to setup)'}
            </span>
            <span className="text-[10px] opacity-75">⚙️</span>
          </button>
        </div>

        <h1 className="text-4xl sm:text-5xl font-extrabold tracking-tight text-white font-['Satoshi'] drop-shadow-md">
          REELIX <span className="text-transparent bg-clip-text bg-gradient-to-r from-emerald-400 via-teal-300 to-cyan-400">STUDIO</span>
        </h1>
        <p className="text-slate-400 text-sm sm:text-base mt-2 max-w-lg mx-auto leading-relaxed">
          Drop a raw take. Silences, stammers and retakes are cut out, and Tanglish captions are written for you.
        </p>
      </div>

      {/* Main Upload / Processing Card, with the earlier projects beside it */}
      <div className={`relative z-10 mx-auto flex flex-col lg:flex-row items-center lg:items-start justify-center gap-6 ${hasSaved && !isProcessing ? 'max-w-5xl' : ''}`}>
      <div
        className={`w-full ${hasSaved && !isProcessing ? '' : 'mx-auto'} ${isProcessing ? 'max-w-2xl' : 'max-w-xl'
          } bg-slate-900/90 border border-slate-800/90 rounded-3xl p-6 sm:p-8 backdrop-blur-2xl shadow-[0_0_50px_rgba(0,0,0,0.5)] relative z-10 transition-all duration-500 ease-out`}
      >
        {/* Glow Border accents */}
        <div className="absolute -top-px left-10 right-10 h-px bg-gradient-to-r from-transparent via-emerald-500/50 to-transparent" />
        <div className="absolute -bottom-px left-10 right-10 h-px bg-gradient-to-r from-transparent via-cyan-500/50 to-transparent" />

        {!isProcessing ? (
          <>
            {/* Dropzone */}
            <div
              onDragOver={handleDragOver}
              onDragLeave={handleDragLeave}
              onDrop={handleDrop}
              className={`border-2 border-dashed rounded-2xl p-8 text-center transition-all cursor-pointer relative group ${dragActive
                ? 'border-emerald-400 bg-emerald-500/15 scale-[1.01] shadow-[0_0_25px_rgba(16,185,129,0.2)]'
                : selectedFile
                  ? 'border-emerald-500/50 bg-slate-850/80 shadow-[0_0_20px_rgba(16,185,129,0.1)]'
                  : 'border-slate-700/80 hover:border-emerald-500/50 bg-slate-950/60 hover:bg-slate-950/80'
                }`}
              onClick={() => document.getElementById('video-input').click()}
            >
              <input
                id="video-input"
                type="file"
                accept="video/*,.mkv,.mov,.mts"
                className="hidden"
                onChange={handleFileChange}
              />

              <div className="w-16 h-16 mx-auto rounded-2xl bg-gradient-to-br from-emerald-500/20 to-teal-500/10 border border-emerald-500/30 flex items-center justify-center text-emerald-400 mb-4 shadow-lg group-hover:scale-105 transition-transform duration-200">
                <svg className="w-8 h-8" fill="none" stroke="currentColor" viewBox="0 0 24 24">
                  <path strokeLinecap="round" strokeLinejoin="round" strokeWidth="2" d="M7 16a4 4 0 01-.88-7.903A5 5 0 1115.9 6L16 6a5 5 0 011 9.9M15 13l-3-3m0 0l-3 3m3-3v12" />
                </svg>
              </div>

              {selectedFile ? (
                <div>
                  <div className="text-base font-bold text-emerald-400 truncate max-w-md mx-auto flex items-center justify-center gap-2">
                    <span className="w-2 h-2 rounded-full bg-emerald-400" />
                    <span>{selectedFile.name}</span>
                  </div>
                  <div className="text-xs text-slate-400 mt-1">
                    {(selectedFile.size / (1024 * 1024)).toFixed(2)} MB &bull; Ready to process &bull; Click to replace
                  </div>
                </div>
              ) : (
                <div>
                  <div className="text-base font-bold text-slate-100 group-hover:text-emerald-400 transition-colors">
                    Drag & drop your video here
                  </div>
                  <div className="text-xs text-slate-400 mt-1.5">
                    MP4, MOV, WEBM or MKV, straight from your phone or camera
                  </div>
                </div>
              )}
            </div>

            {backendStatus === 'online' && <StudioCode info={serverInfo()} onOpen={refreshBackendHealth} />}

            {clients.length > 0 && (
              <label className="block mt-6">
                <span className="block text-xs font-bold uppercase tracking-wider text-slate-400 mb-2">Client style</span>
                <select value={clients.some((c) => c.id === client) ? client : ''}
                  onChange={(e) => { setClient(e.target.value); localStorage.setItem('reelix_client', e.target.value); }}
                  className="w-full bg-slate-950/80 border border-slate-700/80 rounded-xl px-3.5 py-3 text-sm text-slate-200 focus:outline-none focus:border-emerald-500 font-medium">
                  <option value="">No client: subtitles in my own style</option>
                  {clients.map((c) => <option key={c.id} value={c.id}>{c.name}</option>)}
                </select>
              </label>
            )}

            {/* Language Controls */}
            <div className="grid grid-cols-1 sm:grid-cols-2 gap-4 mt-6">
              <div>
                <label className="block text-xs font-bold uppercase tracking-wider text-slate-400 mb-2">
                  Spoken Language
                </label>
                <select
                  value={spokenLang}
                  onChange={(e) => setSpokenLang(e.target.value)}
                  className="w-full bg-slate-950/80 border border-slate-700/80 rounded-xl px-3.5 py-3 text-sm text-slate-200 focus:outline-none focus:border-emerald-500 focus:ring-1 focus:ring-emerald-500 transition-all font-medium"
                >
                  {SPOKEN_LANGUAGES.map((l) => (
                    <option key={l} value={l}>{l === 'Tamil' ? 'Tamil / Tanglish' : l}</option>
                  ))}
                  <option value="Auto Detect">Auto detect</option>
                </select>
              </div>

              <div>
                <label className="block text-xs font-bold uppercase tracking-wider text-slate-400 mb-2">
                  Caption Language
                </label>
                <select
                  value={targetLang}
                  onChange={(e) => setTargetLang(e.target.value)}
                  className="w-full bg-slate-950/80 border border-slate-700/80 rounded-xl px-3.5 py-3 text-sm text-slate-200 focus:outline-none focus:border-emerald-500 focus:ring-1 focus:ring-emerald-500 transition-all font-medium"
                >
                  {TARGET_LANGUAGES.map((l) => (
                    <option key={l} value={l}>{l}</option>
                  ))}
                </select>
              </div>
            </div>

            {/* Rough cut options */}
            <fieldset className="mt-5 rounded-xl border border-slate-800 bg-slate-950/50 p-4">
              <legend className="px-1.5 text-xs font-bold text-slate-300">Rough cut</legend>
              <div className="grid grid-cols-1 sm:grid-cols-3 gap-3 text-sm text-slate-200">
                {[['silence', 'Trim silences'], ['mistakes', 'Bloopers, retakes, stammers'], ['fillers', 'Umm, uh, அ…']].map(([key, label]) => (
                  <label key={key} className="flex items-center gap-2 cursor-pointer">
                    <input type="checkbox" className="accent-emerald-400 w-4 h-4" checked={options[key]}
                      onChange={(e) => setOptions({ ...options, [key]: e.target.checked })} />
                    {label}
                  </label>
                ))}
              </div>
              <div className="mt-3 flex flex-wrap items-center gap-x-6 gap-y-3 text-sm text-slate-300">
                <label className={`flex items-center gap-2 ${options.silence ? '' : 'opacity-40'}`}>
                  Cut pauses of
                  <input type="number" min="2" max="30" disabled={!options.silence} value={options.min_silence_frames}
                    onChange={(e) => setOptions({ ...options, min_silence_frames: e.target.value === '' ? '' : Number(e.target.value) })}
                    className="w-16 bg-slate-950 border border-slate-700 rounded-lg px-2 py-1 text-slate-100 tabular-nums focus:outline-none focus:border-emerald-500" />
                  frames or longer
                </label>
              </div>
              <input type="text" value={keyterms} onChange={(e) => setKeyterms(e.target.value)}
                aria-label="Names and brands in this video, comma separated"
                placeholder="Names and brands in this video, e.g. Sajith, Premiere Pro (optional)"
                className="mt-3 w-full bg-slate-950 border border-slate-700 rounded-lg px-3 py-2 text-sm text-slate-100 placeholder:text-slate-500 focus:outline-none focus:border-emerald-500" />
            </fieldset>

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

            {/* Submit Button */}
            <button
              onClick={handleSubmit}
              disabled={!selectedFile}
              className="w-full mt-6 py-4 bg-gradient-to-r from-emerald-500 via-teal-400 to-emerald-500 hover:from-emerald-400 hover:to-teal-300 disabled:from-slate-800 disabled:to-slate-800 disabled:text-slate-600 text-slate-950 font-black rounded-xl text-sm transition-all duration-200 cursor-pointer disabled:cursor-not-allowed shadow-[0_0_25px_rgba(16,185,129,0.3)] hover:shadow-[0_0_35px_rgba(16,185,129,0.5)] uppercase tracking-wider active:scale-[0.99]"
            >
              {clients.some((c) => c.id === client) ? `Make the ${clients.find((c) => c.id === client).name} edit` : 'Cut and caption'}
            </button>
          </>
        ) : (
          <ProgressCard title={title || selectedFile?.name || 'Your video'} stage={currentStage} progress={progress} onCancel={onCancel} />
        )}
      </div>
      {!isProcessing && <SavedProjects online={backendStatus === 'online'} clients={clients} onOpen={onOpenSaved} onCount={(n) => setHasSaved(n > 0)} />}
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
