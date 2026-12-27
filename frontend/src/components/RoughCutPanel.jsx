/**
 * REELIX — Rough Cut panel
 * Every cut the engine made, switchable, plus the full transcript: click a word to remove or restore it.
 */

import { useState } from 'react';

const TYPES = {
  blooper: { label: 'Bloopers', dot: 'bg-red-500' },
  silence: { label: 'Silences', dot: 'bg-sky-400' },
  filler: { label: 'Fillers', dot: 'bg-amber-400' },
  stammer: { label: 'Stammers', dot: 'bg-rose-400' },
  retake: { label: 'Retakes', dot: 'bg-fuchsia-400' },
};

export default function RoughCutPanel({ project, draft, dirty, busy, onDraft, onApply, onAudition }) {
  const [view, setView] = useState('transcript');
  const cuts = project.cuts || [];
  const enabled = (c) => draft.enabled[c.id] ?? c.enabled;
  const settings = { ...project.settings, ...draft.settings };
  const saved = Math.max(0, project.source_duration - project.duration);
  const setCuts = (list, on) => onDraft({ enabled: { ...draft.enabled, ...Object.fromEntries(list.map((c) => [c.id, on])) } });
  const setSetting = (key, value) => onDraft({ settings: { ...draft.settings, [key]: value } });
  const spoken = cuts.filter((c) => c.type !== 'silence');
  const suggestions = spoken.filter((c) => !enabled(c));

  const wordState = (w) => {
    const manual = draft.overrides[w.i];
    if (manual) return manual === 'cut';
    const c = spoken.find((x) => x.from <= w.i && w.i <= x.to);
    // A pending toggle shows at once; otherwise trust what the last render really kept.
    return c && draft.enabled[c.id] !== undefined ? draft.enabled[c.id] : (project.overrides?.[w.i] ? Boolean(c && enabled(c)) : w.cut);
  };
  const toggleWord = (w) => {
    const next = { ...draft.overrides };
    if (next[w.i]) delete next[w.i];
    else next[w.i] = wordState(w) ? 'keep' : 'cut';
    onDraft({ overrides: next });
  };
  // One click for a whole sentence: cut it if anything in it is still in the edit, otherwise bring it back.
  const toggleLine = (line) => {
    const cut = line.some((w) => !wordState(w));
    const next = { ...draft.overrides };
    line.forEach((w) => { if (wordState(w) !== cut) next[w.i] = cut ? 'cut' : 'keep'; });
    onDraft({ overrides: next });
  };
  const lines = [];
  (project.transcript || []).forEach((w) => {
    if (w.line || !lines.length) lines.push([]);
    lines[lines.length - 1].push(w);
  });

  return (
    <div className="flex-1 flex flex-col min-h-0 max-lg:block max-lg:overflow-y-auto">
      <div className="p-3 border-b border-slate-800 space-y-2">
        <div className="flex items-baseline gap-2 tabular-nums">
          <span className="text-slate-400 text-xs line-through">{clock(project.source_duration)}</span>
          <span className="text-lg font-extrabold text-slate-100">{clock(project.duration)}</span>
          <span className="text-xs font-semibold text-emerald-400 ml-auto">{saved.toFixed(1)}s removed</span>
        </div>

        <div className="grid grid-cols-2 gap-x-3 gap-y-1">
          {Object.entries(TYPES).map(([type, t]) => {
            const list = cuts.filter((c) => c.type === type);
            const on = list.filter(enabled).length;
            return (
              <label key={type} className={`flex items-center gap-2 text-xs ${list.length ? 'text-slate-200 cursor-pointer' : 'text-slate-500'}`}>
                <input type="checkbox" className="accent-emerald-400" disabled={!list.length} checked={on > 0}
                  onChange={(e) => setCuts(list, e.target.checked)} />
                <span className={`w-2 h-2 rounded-full ${t.dot}`} />
                <span className="flex-1">{t.label}</span>
                <span className="tabular-nums text-slate-400">{on}/{list.length}</span>
              </label>
            );
          })}
        </div>

        <details>
        <summary className="text-xs font-semibold text-slate-400 hover:text-slate-200 cursor-pointer">How silences are cut</summary>
        <div className="mt-2 grid grid-cols-2 gap-3">
          <Frames label="Cut silence from" value={settings.min_silence_frames} min={2} max={30}
            onChange={(v) => setSetting('min_silence_frames', v)} />
          <Frames label="Leave each side" value={settings.pad_frames} min={0} max={10}
            onChange={(v) => setSetting('pad_frames', v)} />
        </div>
        </details>
      </div>

      <div className="flex border-b border-slate-800 text-xs font-bold" role="tablist">
        {[['transcript', 'Transcript'], ['cuts', `Cuts (${cuts.length})`]].map(([id, label]) => (
          <button key={id} role="tab" aria-selected={view === id} onClick={() => setView(id)}
            className={`flex-1 py-2 cursor-pointer border-b-2 ${view === id ? 'border-emerald-400 text-emerald-300' : 'border-transparent text-slate-400 hover:text-slate-200'}`}>
            {label}
          </button>
        ))}
      </div>

      <div className="flex-1 lg:overflow-y-auto p-3">
        {view === 'transcript' ? (
          <>
            <p className="text-xs text-slate-400 mb-2">Click a word to remove it or bring it back. Use the button on a line for the whole sentence.</p>
            <div className="leading-6 text-sm space-y-1">
              {lines.map((line) => {
                const allCut = line.every(wordState);
                return (
                <div key={line[0].i} className="flex gap-2 group rounded-md hover:bg-slate-800/50 -mx-1 px-1">
                  <button onClick={() => onAudition(line[0].at + 1)} title="Play from here"
                    className="shrink-0 w-9 text-left text-xs tabular-nums text-slate-500 hover:text-emerald-300 cursor-pointer">
                    {line[0].src != null ? clock(line[0].added ? line[0].at : line[0].src).split('.')[0] : ''}
                  </button>
                  <p className="flex-1 min-w-0">
              {line.map((w) => {
                const isCut = wordState(w);
                const pending = draft.overrides[w.i] !== project.overrides?.[w.i];
                return (
                  <span key={w.i}>
                    <button onClick={() => toggleWord(w)} aria-pressed={isCut}
                      className={`rounded px-0.5 cursor-pointer hover:bg-slate-700 ${isCut ? 'line-through text-rose-400/80' : 'text-slate-100'} ${pending ? 'bg-emerald-500/20' : ''}`}>
                      {w.text}
                    </button>{' '}
                  </span>
                );
              })}
                  </p>
                  <button onClick={() => toggleLine(line)}
                    className={`shrink-0 self-start text-xs font-semibold px-1.5 rounded cursor-pointer border ${allCut ? 'text-emerald-300 border-emerald-500/40' : 'text-slate-400 border-slate-700 hover:text-rose-300 hover:border-rose-400/50'}`}>
                    {allCut ? 'Restore' : 'Cut'}
                  </button>
                </div>
                );
              })}
            </div>
          </>
        ) : (
          <div className="space-y-1.5">
            {suggestions.length > 0 && (
              <p className="text-xs text-amber-300 pb-1">{suggestions.length} possible mistake{suggestions.length > 1 ? 's' : ''} left in. Check these.</p>
            )}
            {[...suggestions, ...spoken.filter(enabled), ...cuts.filter((c) => c.type === 'silence')].map((c) => (
              <div key={c.id} className={`flex items-center gap-2 p-2 rounded-lg border text-xs ${enabled(c) ? 'bg-slate-950/60 border-slate-800' : 'bg-transparent border-slate-800/60'}`}>
                <input type="checkbox" className="accent-emerald-400" checked={enabled(c)} aria-label={`Apply cut: ${c.reason}`}
                  onChange={(e) => setCuts([c], e.target.checked)} />
                <span className={`w-2 h-2 rounded-full shrink-0 ${TYPES[c.type]?.dot || 'bg-slate-400'}`} />
                <button onClick={() => onAudition(c.at)} title="Play this spot in the edit" className="flex-1 min-w-0 text-left cursor-pointer hover:text-emerald-300">
                  {c.text && <span className="block font-semibold text-slate-100 truncate">{c.text}</span>}
                  <span className="block text-slate-400 truncate">{c.reason}</span>
                </button>
                <span className="tabular-nums text-slate-400 shrink-0">{(c.end - c.start).toFixed(2)}s</span>
              </div>
            ))}
            {!cuts.length && <p className="text-xs text-slate-400">No silences or mistakes found in this take.</p>}
          </div>
        )}
      </div>

      <div className={`p-3 border-t border-slate-800 bg-slate-900 max-lg:sticky max-lg:bottom-0 ${dirty || busy ? '' : 'hidden'}`}>
        <button onClick={onApply} disabled={!dirty || busy}
          className="w-full py-2.5 rounded-lg text-sm font-bold bg-emerald-500 hover:bg-emerald-400 text-slate-950 cursor-pointer disabled:bg-slate-800 disabled:text-slate-500 disabled:cursor-not-allowed">
          {busy ? 'Cutting…' : dirty ? 'Apply changes' : 'Cut is up to date'}
        </button>
      </div>
    </div>
  );
}

function Frames({ label, value, min, max, onChange }) {
  return (
    <label className="text-xs text-slate-400">
      {label}
      <span className="mt-1 flex items-center gap-1.5">
        <input type="number" min={min} max={max} value={value ?? min}
          onChange={(e) => { const v = parseInt(e.target.value, 10); if (v >= min && v <= max) onChange(v); }}
          className="w-14 bg-slate-950 border border-slate-700 rounded-md px-2 py-1 text-slate-100 text-sm tabular-nums focus:outline-none focus:border-emerald-500" />
        frames
      </span>
    </label>
  );
}

function clock(sec) {
  const s = Math.max(0, sec || 0);
  return `${Math.floor(s / 60)}:${(s % 60).toFixed(1).padStart(4, '0')}`;
}
