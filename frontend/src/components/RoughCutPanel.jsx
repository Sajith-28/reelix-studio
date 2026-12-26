/**
 * REELIX — Rough Cut panel
 * Review what the auto cutter removed: tune the rules, toggle each cut, add your own.
 */

import { useState } from 'react';
import { CUT_KINDS } from '../lib/roughCut';

export const DEFAULT_CUT_OPTIONS = { min_silence_frames: 5, pad_frames: 1, sensitivity_db: 0 };

const fmt = (t) => `${Math.floor(t / 60)}:${(t % 60).toFixed(2).padStart(5, '0')}`;

export default function RoughCutPanel({
  cuts = [], options, onOptionsChange, isUpdating, error,
  duration, newDuration, currentTime,
  onToggleCut, onToggleKind, onAddManualCut, onDeleteCut, onPreviewCut,
}) {
  const [filter, setFilter] = useState('speech');
  const [markIn, setMarkIn] = useState(null);
  const saved = Math.max(0, duration - newDuration);
  const kinds = Object.keys(CUT_KINDS).filter((k) => cuts.some((c) => c.kind === k));
  const shown = cuts.filter((c) => (filter === 'speech' ? c.kind !== 'silence' : c.kind === 'silence'));
  const speechCount = cuts.filter((c) => c.kind !== 'silence').length;

  return (
    <aside className="flex-1 min-h-0 flex flex-col overflow-hidden text-slate-200">
      <div className="p-3 border-b border-slate-800 space-y-3">
        <div className="flex items-baseline justify-between">
          <div className="text-sm font-bold">
            {duration.toFixed(1)}s <span className="text-slate-500">→</span>{' '}
            <span className="text-emerald-400" data-testid="edited-duration">{newDuration.toFixed(1)}s</span>
          </div>
          <div className="text-xs text-slate-400">{saved.toFixed(1)}s removed</div>
        </div>

        <div className="space-y-1">
          {kinds.map((k) => {
            const all = cuts.filter((c) => c.kind === k);
            const on = all.filter((c) => c.enabled !== false).length;
            return (
              <label key={k} className="flex items-center gap-2 text-xs cursor-pointer">
                <input
                  type="checkbox"
                  className="accent-emerald-400"
                  checked={on > 0}
                  ref={(el) => { if (el) el.indeterminate = on > 0 && on < all.length; }}
                  onChange={() => onToggleKind(k, on < all.length)}
                />
                <span className="w-2 h-2 rounded-full" style={{ backgroundColor: CUT_KINDS[k].color }} />
                <span className="flex-1">{CUT_KINDS[k].label}</span>
                <span className="text-slate-400 font-mono">{on}/{all.length}</span>
              </label>
            );
          })}
        </div>

        <div className="space-y-2 pt-1">
          <Slider label="Cut silence longer than" unit="frames" min={2} max={30} value={options.min_silence_frames}
            onChange={(v) => onOptionsChange({ ...options, min_silence_frames: v })} />
          <Slider label="Keep around speech" unit="frames" min={0} max={8} value={options.pad_frames}
            onChange={(v) => onOptionsChange({ ...options, pad_frames: v })} />
          <Slider label="Silence sensitivity" unit="dB" min={-10} max={10} value={options.sensitivity_db}
            onChange={(v) => onOptionsChange({ ...options, sensitivity_db: v })} />
          {isUpdating && <p className="text-[11px] text-slate-400">Updating cuts…</p>}
          {error && <p className="text-[11px] text-rose-400">{error}</p>}
        </div>
      </div>

      <div className="flex items-center gap-1 p-2 border-b border-slate-800">
        {[['speech', `Speech (${speechCount})`], ['silence', `Silence (${cuts.length - speechCount})`]].map(([id, label]) => (
          <button key={id} onClick={() => setFilter(id)}
            className={`px-2.5 py-1 rounded-md text-xs font-semibold cursor-pointer ${filter === id ? 'bg-slate-700 text-white' : 'text-slate-400 hover:text-slate-200'}`}>
            {label}
          </button>
        ))}
        <button
          className="ml-auto px-2.5 py-1 rounded-md text-xs font-semibold bg-slate-800 hover:bg-slate-700 cursor-pointer"
          title="Cut any part yourself: mark the start, move the playhead, then mark the end"
          onClick={() => {
            if (markIn == null) { setMarkIn(currentTime); return; }
            const [a, b] = [markIn, currentTime].sort((x, y) => x - y);
            if (b - a > 0.03) onAddManualCut(a, b);
            setMarkIn(null);
          }}
        >
          {markIn == null ? 'Start a cut here' : `Cut ${fmt(markIn)} to here`}
        </button>
      </div>

      <div className="flex-1 overflow-y-auto p-2 space-y-1.5">
        {!shown.length && (
          <p className="text-xs text-slate-400 p-3">
            {filter === 'speech' ? 'No stammers, retakes or fillers were found.' : 'No silence is longer than your limit.'}
          </p>
        )}
        {shown.map((c) => {
          const on = c.enabled !== false;
          return (
            <div key={c.id} className={`rounded-lg border p-2 text-xs ${on ? 'bg-slate-800/80 border-slate-700' : 'bg-slate-950/40 border-slate-800'}`}>
              <div className="flex items-center gap-2">
                <input type="checkbox" className="accent-emerald-400 cursor-pointer" checked={on} onChange={() => onToggleCut(c.id)}
                  aria-label={`${on ? 'Keep' : 'Cut'} ${CUT_KINDS[c.kind]?.label} at ${fmt(c.start)}`} />
                <span className="w-2 h-2 rounded-full shrink-0" style={{ backgroundColor: CUT_KINDS[c.kind]?.color }} />
                <button className="font-mono text-slate-300 hover:text-emerald-300 cursor-pointer" onClick={() => onPreviewCut(c)} title="Play from just before this cut">
                  {fmt(c.start)}
                </button>
                <span className="text-slate-500 font-mono">{(c.end - c.start).toFixed(2)}s</span>
                {c.kind === 'manual' && (
                  <button className="ml-auto text-slate-400 hover:text-rose-400 cursor-pointer" onClick={() => onDeleteCut(c.id)}>Delete</button>
                )}
                {!on && c.kind !== 'manual' && !c.touched && c.kind !== 'silence' && <span className="ml-auto text-[10px] text-amber-300">Check this</span>}
              </div>
              {c.kind !== 'silence' && <p className="mt-1 text-slate-300 break-words">{c.reason}</p>}
            </div>
          );
        })}
      </div>
    </aside>
  );
}

function Slider({ label, unit, value, onChange, ...range }) {
  return (
    <label className="block text-[11px] text-slate-300">
      <span className="flex justify-between"><span>{label}</span><span className="font-mono text-emerald-400">{value} {value === 1 ? unit.replace(/s$/, '') : unit}</span></span>
      <input type="range" {...range} value={value} onChange={(e) => onChange(Number(e.target.value))}
        className="w-full h-1.5 bg-slate-800 rounded-lg appearance-none cursor-pointer accent-emerald-400" />
    </label>
  );
}
